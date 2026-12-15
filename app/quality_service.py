"""质量体检门：钩子强度 / 行文节奏 / 细节具体度 / AI 味 四维评分。

参照同类成熟实践（AIWriteX 的「成品体检，不达标自动修正」模式）：
每篇成品由快模型按四维打分并给出可执行的问题清单，verdict = 通过 / 需打磨；
「按体检意见返修」复用定向返修链路，把问题清单作为修改意见传给模型。
Mock 模式使用确定性启发式（首段钩子特征、数字密度、段落节奏、模板套话计数），
分数仅用于演示闭环流程。
"""
from __future__ import annotations

import re
import statistics

import httpx

from .config import get_settings

DIMENSIONS = ("hook", "rhythm", "specificity", "ai_flavor")
DIMENSION_LABELS = {"hook": "开头钩子", "rhythm": "行文节奏", "specificity": "细节具体度", "ai_flavor": "AI 味"}
PASS_LINE = 6.0  # 任一维度低于 6 分即「需打磨」


def _heuristic_scores(title: str, digest: str, markdown: str) -> tuple[dict, list[dict]]:
    body = re.sub(r"[#*>\n ]", "", markdown)
    paragraphs = [p.strip() for p in markdown.split("\n\n") if p.strip() and not p.strip().startswith("#")]
    first = paragraphs[0] if paragraphs else ""

    # 钩子：首段是否有问题/数字/判断句，是否直给结论
    hook = 5.5
    if first:
        if re.search(r"[？?]", first):
            hook += 1.2
        if re.search(r"\d", first):
            hook += 1.0
        if len(first) < 90:
            hook += 0.8
        if re.search(r"(先说结论|结论是|答案是|别再|不要再|真正的)", first):
            hook += 1.0
    hook = min(9.5, hook)

    # 节奏：段落长度方差 + 是否存在短段
    lengths = [len(p) for p in paragraphs] or [100]
    variance = statistics.pstdev(lengths) / max(1, statistics.mean(lengths))
    rhythm = min(9.5, 4.5 + variance * 6 + (1.0 if any(len(p) < 40 for p in paragraphs) else 0))

    # 具体度：数字/金额/年份/设备名密度
    digits = len(re.findall(r"\d", markdown))
    specificity = min(9.5, 3.5 + min(digits, 40) / 40 * 5 + (0.8 if re.search(r"(万元|元|台|家|%|年)", markdown) else 0))

    # AI 味：模板套话计数（反向计分）
    template_words = ["综上所述", "值得注意的是", "总而言之", "不可否认的是", "赋能", "抓手", "闭环思维", "在一定程度上", "随着…的发展"]
    hits = sum(body.count(w) for w in template_words if w != "随着…的发展")
    parallel = len(re.findall(r"(首先|其次|再次|最后)[，,]", markdown))
    ai_flavor = max(2.0, 9.0 - hits * 1.1 - parallel * 0.7)

    scores = {"hook": round(hook, 1), "rhythm": round(rhythm, 1), "specificity": round(specificity, 1), "ai_flavor": round(ai_flavor, 1)}
    issues: list[dict] = []
    if scores["hook"] < 6.5:
        issues.append({"dimension": "hook", "severity": "中", "quote": first[:60], "fix": "首段直接亮判断或抛出读者关心的具体问题，加入至少一个具体数字锚点，删除背景铺垫。"})
    if scores["rhythm"] < 6.0:
        issues.append({"dimension": "rhythm", "severity": "低", "quote": "", "fix": "拉大段落长度差：把一个长论证段拆成「长段 + 一句独立成段的短判断」，拆掉连续排比。"})
    if scores["specificity"] < 6.0:
        issues.append({"dimension": "specificity", "severity": "中", "quote": "", "fix": "把抽象表述落到具体锚点：金额、台数、年份、城市、机构名；每段至少一个可核对的数字。"})
    if hits:
        issues.append({"dimension": "ai_flavor", "severity": "高" if hits >= 3 else "中", "quote": "、".join(w for w in template_words if w != "随着…的发展" and w in body)[:80], "fix": "删除模板套话与「首先/其次」式机械排比，改用自然过渡或直接删掉连接词。"})
    return scores, issues


async def review_quality(title: str, digest: str, markdown: str, writing_style: str = "", editorial_profile: dict | None = None) -> dict:
    """四维评分 + 问题清单。返回 {scores, issues, verdict, summary, mode}。"""
    settings = get_settings()
    if settings.ai_mode.lower() != "openai" or not settings.ai_api_key:
        scores, issues = _heuristic_scores(title, digest, markdown)
        verdict = "通过" if all(scores[d] >= PASS_LINE for d in DIMENSIONS) else "需打磨"
        summary = "Mock 启发式体检：" + "、".join(f"{DIMENSION_LABELS[d]} {scores[d]}" for d in DIMENSIONS) + ("；各维度过线。" if verdict == "通过" else "；存在低于 6 分的维度，请按问题清单返修。")
        return {"mode": "mock", "scores": scores, "issues": issues, "verdict": verdict, "summary": summary, "low_score": min(scores.values())}

    from .ai import _active_model, _extract_json_object, _json_output_options  # 局部导入避免环

    profile_block = ""
    if editorial_profile:
        focus = (editorial_profile.get("focus_lens") or "").strip()
        tone = (editorial_profile.get("preferred_tone") or "").strip()
        banned = (editorial_profile.get("banned_phrases") or "").strip()
        rules = (editorial_profile.get("learned_rules") or "").strip()
        parts = [p for p in (f"主编关注视角：{focus}", f"偏好节奏：{tone}", f"禁用词：{banned}", f"沉淀规则：{rules}") if p.split("：", 1)[-1]]
        profile_block = "\n".join(parts)
    profile_section = f"\n主编偏好（评分时遵循）：\n{profile_block}\n" if profile_block else ""

    prompt = f"""请以牙科行业媒体主编的标准，对下面这篇稿子做发布前质量体检。四个维度各打 0–10 分：
- hook 开头钩子：前 3 句能否让「牙科诊所老板/医生」停下手指；是否首段直给判断
- rhythm 行文节奏：段落长短是否有变化、有没有长排比与均质段落
- specificity 细节具体度：金额、台数、年份、城市、机构名等可核对锚点的密度
- ai_flavor AI 味：模板套话、机械排比、空洞总结的多少（分高=味淡）

{profile_section}
标题：{title}
风格：{writing_style or "industry_deep"}

正文：
{markdown}

仅返回标准 JSON：{{"scores": {{"hook": 0, "rhythm": 0, "specificity": 0, "ai_flavor": 0}}, "issues": [{{"dimension": "hook", "severity": "高|中|低", "quote": "原文片段", "fix": "一句可执行的修改指令"}}], "summary": "一段话总评"}}"""

    url = settings.ai_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.ai_api_key}"}
    body = {
        "model": _active_model(pro=False),
        "temperature": 0.2,
        "max_tokens": 2400,
        "messages": [
            {"role": "system", "content": "你是严苛但具体的中文名刊主编，评稿只给可执行的修改指令，不写空话。"},
            {"role": "user", "content": prompt},
        ],
    }
    body.update(_json_output_options())
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(url, headers=headers, json=body)
        resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"]
    parsed = _extract_json_object(raw, "质量体检", required_keys=("scores",))

    raw_scores = parsed.get("scores") or {}
    scores = {}
    for dim in DIMENSIONS:
        try:
            scores[dim] = round(max(0.0, min(10.0, float(raw_scores.get(dim, 6)))), 1)
        except (TypeError, ValueError):
            scores[dim] = 6.0
    issues = []
    for item in parsed.get("issues") or []:
        if not isinstance(item, dict):
            continue
        dim = str(item.get("dimension") or "hook")
        if dim not in DIMENSIONS:
            dim = "hook"
        issues.append({"dimension": dim, "severity": str(item.get("severity") or "中"), "quote": str(item.get("quote") or "")[:120], "fix": str(item.get("fix") or "")[:300]})
    verdict = "通过" if all(scores[d] >= PASS_LINE for d in DIMENSIONS) else "需打磨"
    summary = str(parsed.get("summary") or "").strip() or "、".join(f"{DIMENSION_LABELS[d]} {scores[d]}" for d in DIMENSIONS)
    return {"mode": _active_model(pro=False), "scores": scores, "issues": issues[:8], "verdict": verdict, "summary": summary, "low_score": min(scores.values())}


async def quality_fix(title: str, digest: str, markdown: str, issues: list[dict], editorial_profile: dict | None = None) -> dict:
    """按体检问题清单定向返修（结构与 revise_article_with_feedback 一致）。"""
    settings = get_settings()
    fixes = "\n".join(f"- [{DIMENSION_LABELS.get(i.get('dimension'), i.get('dimension'))}|{i.get('severity')}] {i.get('fix')}" for i in issues) or "- 整体打磨：压缩模板表达，补具体锚点。"
    if settings.ai_mode.lower() != "openai" or not settings.ai_api_key:
        cleaned = re.sub(r"(综上所述[，,：:]?|值得注意的是[，,：:]?|总而言之[，,：:]?|不可否认的是[，,：:]?)", "", markdown)
        return {"revised_markdown": cleaned, "changes_summary": "Mock 模式仅清理了模板套话；配置真实模型后将按体检问题清单逐条定向返修。", "ai_mode": "mock"}

    from .ai import _active_model, _extract_json_object, _json_output_options

    profile_block = ""
    if editorial_profile:
        rules = (editorial_profile.get("learned_rules") or "").strip()
        if rules:
            profile_block = f"\n主编沉淀的改稿规则（必须遵守）：\n{rules}"

    prompt = f"""请按下面这份发布前体检的问题清单，对文章做定向返修。只改问题涉及的表述：
{fixes}{profile_block}

标题：{title}
正文：
{markdown}

严格要求：保留全部事实、数字、来源标注、医学限定词与 Markdown 结构；逐条回应问题清单。
仅返回标准 JSON：{{"revised_markdown": "返修后的完整 Markdown", "changes_summary": "逐条说明如何回应了体检问题"}}"""

    url = settings.ai_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.ai_api_key}"}
    body = {
        "model": _active_model(pro=True),
        "temperature": 0.4,
        "max_tokens": 6400,
        "messages": [
            {"role": "system", "content": "你是牙科行业媒体的克制的文字编辑，按问题清单精准返修，绝不越界改写。"},
            {"role": "user", "content": prompt},
        ],
    }
    body.update(_json_output_options())
    async with httpx.AsyncClient(timeout=180) as client:
        resp = await client.post(url, headers=headers, json=body)
        resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"]
    parsed = _extract_json_object(raw, "质量返修", required_keys=("revised_markdown",))
    return {
        "revised_markdown": str(parsed.get("revised_markdown") or markdown).strip(),
        "changes_summary": str(parsed.get("changes_summary") or "已按体检意见完成返修。").strip(),
        "ai_mode": _active_model(pro=True),
    }
