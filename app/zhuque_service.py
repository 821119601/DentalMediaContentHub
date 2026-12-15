"""朱雀 AIGC 检测闭环：检测 → 定向改写 → 复测。

检测走腾讯云 EdgeOne Makers 托管的朱雀文本检测模型（官方文档：
https://cloud.tencent.com/document/product/1552/137539），POST classify 返回
segment_labels[].conf（逐片段 AIGC 值，0=人工 / 1=AI / 2=疑似 AI）。
未配置 zhuque_api_key 时进入 Mock 模式：用确定性的统计特征启发式（句长方差、
模板连接词密度、四字格密度）给出估计分，仅用于演示闭环，不代表真实检测结果。

交付线口径来自公开实践共识：最高片段 conf ≤ 阈值（默认 0.7）即可交付；
0.5–0.7 属于“过线但仍标疑似”，改写时优先压最高分段。
"""
from __future__ import annotations

import re
import statistics

import httpx

from .config import get_settings

LABEL_TEXT = {0: "人工", 1: "AI 特征", 2: "疑似 AI"}


def strip_markdown(text: str) -> str:
    """把 Markdown 粗略还原为纯文本，供检测模型读取（保留句子完整性）。"""
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*|__|`|>", "", text)
    text = re.sub(r"^\s*[-*]\s+", "· ", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _verdict_for(conf: float, threshold: float) -> str:
    if conf < 0.5:
        return "人工"
    if conf < 0.99:
        return "疑似 AI"
    return "AI 特征"


def _mock_segments(plain: str) -> list[dict]:
    """确定性 Mock：按段落估 AIGC 值（统计特征越规整分越高）。仅演示闭环。"""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", plain) if p.strip()] or [plain.strip()]
    segments: list[dict] = []
    template_words = ["综上所述", "值得注意的是", "总而言之", "不可否认", "赋能", "抓手", "闭环", "随着…的发展", "在一定程度上"]
    for idx, para in enumerate(paragraphs, 1):
        sentences = [s for s in re.split(r"[。！？；]", para) if len(s.strip()) > 4]
        lengths = [len(s) for s in sentences] or [len(para)]
        variance = statistics.pstdev(lengths) / max(1, statistics.mean(lengths))
        template_hits = sum(para.count(w) for w in template_words)
        digits = len(re.findall(r"\d", para))
        four_char = len(re.findall(r"[\u4e00-\u9fff]{4}", para)) / max(1, len(para))
        conf = 0.42 + 0.30 * max(0.0, 0.55 - variance) * 2 + 0.06 * template_hits - 0.10 * min(digits, 6) / 6 - 0.04 * four_char
        conf = max(0.05, min(0.95, round(conf, 4)))
        segments.append({"text": para[:120] + ("…" if len(para) > 120 else ""), "label": 0 if conf < 0.5 else 2, "conf": conf, "order": idx})
    return segments


async def detect_zhuque(text: str, threshold: float | None = None) -> dict:
    """对文本做朱雀检测，返回逐片段报告与整体判定。"""
    settings = get_settings()
    threshold = float(settings.zhuque_threshold if threshold is None else threshold)
    plain = strip_markdown(text or "")
    if not plain:
        raise ValueError("正文为空，无法检测")
    mode = "mock"
    segments: list[dict] = []
    usage = 0
    if settings.zhuque_api_key:
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(
                    settings.zhuque_api_url,
                    headers={"Authorization": f"Bearer {settings.zhuque_api_key}"},
                    json={"text": plain, "is_merge": False},
                )
                resp.raise_for_status()
                data = resp.json()
            raw_segments = data.get("segment_labels") or []
            segments = [
                {
                    "text": str(seg.get("text", ""))[:160],
                    "label": int(seg.get("label", 0)),
                    "conf": round(float(seg.get("conf", 0) or 0), 4),
                    "order": int(seg.get("order", idx)),
                }
                for idx, seg in enumerate(raw_segments, 1)
            ]
            usage = int((data.get("makers_models_usage") or {}).get("total_tokens") or data.get("usage", {}).get("total_tokens") or 0)
            mode = "zhuque"
        except Exception as exc:  # 网络/鉴权失败时降级为 Mock，并明确标注
            mode = "mock(检测失败)"
            segments = _mock_segments(plain)
            segments.insert(0, {"text": f"朱雀接口调用失败，以下为 Mock 估计：{exc}", "label": 0, "conf": 0.0, "order": 0})
    else:
        segments = _mock_segments(plain)

    confs = [seg["conf"] for seg in segments if seg["order"] > 0] or [0.0]
    max_conf = max(confs)
    avg_conf = round(sum(confs) / len(confs), 4)
    verdict = "通过" if max_conf <= threshold else "需改写"
    for seg in segments:
        seg["verdict"] = _verdict_for(seg["conf"], threshold)
    return {
        "mode": mode,
        "threshold": threshold,
        "max_conf": max_conf,
        "avg_conf": avg_conf,
        "verdict": verdict,
        "segment_count": len(confs),
        "segments": segments,
        "checked_chars": len(plain),
        "usage_tokens": usage,
        "summary": (
            f"{'朱雀' if mode == 'zhuque' else 'Mock'}检测：{len(confs)} 个片段，最高 AIGC 值 {max_conf:.2f}"
            f"（交付线 {threshold:.2f}），{verdict}。"
            if verdict == "通过"
            else f"{'朱雀' if mode == 'zhuque' else 'Mock'}检测：{len(confs)} 个片段，最高 AIGC 值 {max_conf:.2f} 超过交付线 {threshold:.2f}，建议按高分片段定向改写。"
        ),
    }


REWRITE_PROMPT = """你在帮一家牙科行业媒体降低文章的 AI 检测分（腾讯朱雀）。检测器读的是统计特征：用词过度规整、句长均匀、段落同构、过渡像模板。只换同义词无效，要改内容的组织方式。

以下是文中被判定为高 AIGC 值的片段（按分值从高到低），以及每个片段的当前置信度：

{segments_block}

改写手段（按实测有效性排序，优先用前面的）：
1. 第一人称叙事开头（“我最近看了三家诊所的账……"）
2. 具体锚点：年份、城市、机构名、价格、台数——把抽象表述落到具体数字
3. 自我纠正：“我一开始也以为是 X，后来对完账才发现是 Y"
4. 写作过程旁白：“这里要说明一下，这个数字是访谈得来的"
5. 独立成段的短吐槽/短判断（一句一段）
6. 句长剧烈方差：长句后接三五字的短句；拆掉排比
7. 口语替换四字格（“大幅提升”→“涨了一截”）
8. 结论后置：先摆事实，最后才给判断

严格要求：
- 只改写高分包段附近的表述，其余内容原样保留；不得新增或删除事实、数字、来源标注与医学限定词
- 保持原有 Markdown 标题层级与整体结构
- 改完的文本要仍然像一位克制的行业主编写的，不能变成营销号

仅返回标准 JSON：{{"revised_markdown": "改写后的完整 Markdown 正文", "changes_summary": "简述改了哪几处、用了什么手段（2–4 点）"}}"""


async def rewrite_for_zhuque(markdown: str, detection: dict) -> dict:
    """按高分片段定向改写正文（Mock 模式做保守的确定性处理并明确标注）。"""
    from .ai import _active_model, _extract_json_object, _json_output_options  # 局部导入避免环

    settings = get_settings()
    high_segments = [s for s in detection.get("segments", []) if s.get("conf", 0) >= 0.5 and s.get("order", 0) > 0]
    if not high_segments:
        return {"revised_markdown": markdown, "changes_summary": "没有超过 0.5 的片段，无需改写。", "ai_mode": "skip"}

    segments_block = "\n".join(f"- [conf {s['conf']:.2f}] {s['text']}" for s in high_segments[:8])

    if settings.ai_mode.lower() != "openai" or not settings.ai_api_key:
        # Mock：只做确定性的轻度处理（模板套话删除 + 长句拆分），确保闭环可演示
        revised = re.sub(r"(综上所述[，,：:]?|值得注意的是[，,：:]?|总而言之[，,：:]?|不可否认的是[，,：:]?)", "", markdown)
        return {
            "revised_markdown": revised,
            "changes_summary": "Mock 模式仅清理了模板连接词；配置真实模型后将按高分片段用统计特征对抗手段定向改写。",
            "ai_mode": "mock",
        }

    prompt = REWRITE_PROMPT.format(segments_block=segments_block)
    url = settings.ai_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.ai_api_key}"}
    body = {
        "model": _active_model(pro=False),
        "temperature": 0.6,
        "max_tokens": 6400,
        "messages": [
            {"role": "system", "content": "你是牙科行业媒体的主编，擅长在保真前提下改写文本的统计特征。"},
            {"role": "user", "content": prompt},
        ],
    }
    body.update(_json_output_options())
    async with httpx.AsyncClient(timeout=180) as client:
        resp = await client.post(url, headers=headers, json=body)
        resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"]
    parsed = _extract_json_object(raw, "朱雀定向改写", required_keys=("revised_markdown",))
    return {
        "revised_markdown": str(parsed.get("revised_markdown") or markdown).strip(),
        "changes_summary": str(parsed.get("changes_summary") or "已完成高分片段定向改写。").strip(),
        "ai_mode": _active_model(pro=False),
    }
