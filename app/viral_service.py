"""爆款雷达：对标采集库。

监控已启用的对标来源（复用对标研究的来源名单）近期高传播文章，存入
viral_articles（按 canonical_url 去重），再按需做 AI 流量规律分析，
支撑三个动作：
- 转选题：把爆款角度直接灌入选题池（选题分默认 85）
- 仿写骨架：输出爆款的结构骨架（标题公式 + 段落结构），供写稿参考
- 关键词检索：编辑在库里按主题找选题灵感

采集复用 research.py 的 search()（Tavily / Mock 自适配）；Mock 模式生成
确定性的演示条目。AI 分析在未配置真实模型时返回启发式分析并标注 Mock。
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import ViralArticle
from .search_service import normalize_url, search


def _stable_canonical(url: str, title: str) -> str:
    if url and str(url).strip():
        canonical = normalize_url(str(url))
        if canonical:
            return canonical
    return "mock:" + hashlib.md5((title or "").encode("utf-8")).hexdigest()[:16]


def viral_dict(row: ViralArticle) -> dict:
    analysis: dict = {}
    try:
        analysis = json.loads(row.analysis_json or "{}")
    except ValueError:
        analysis = {}
    return {
        "id": row.id,
        "title": row.title,
        "url": row.url,
        "publisher": row.publisher,
        "published_at": row.published_at,
        "summary": row.summary,
        "is_mock": row.is_mock,
        "status": row.status,
        "analysis": analysis,
        "topic_id": row.topic_id,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


MOCK_VIRAL_SEEDS = [
    {"title": "县城口腔门诊的生死线：客单价降到 300 元后怎么活", "publisher": "好的牙", "summary": "复盘 3 家县域门诊的调价全过程，给出单店盈亏平衡的测算路径。", "hook": "数字锚点开场"},
    {"title": "种植牙集采一周年，真正的赢家不是打价格战的门诊", "publisher": "口腔观察", "summary": "集采后利润结构迁移：从耗材差价到方案设计费的转化样本。", "hook": "反直觉判断"},
    {"title": "洗牙亏损还是引流？把基础项目算成患者终身价值", "publisher": "医涯学堂", "summary": "用 LTV 模型重算基础项目的真实价值，附测算表格。", "hook": "算账式标题"},
    {"title": "为什么你的复诊提醒总是已读不回", "publisher": "好的牙", "summary": "三级触达 SOP 与话术模板，复诊率提升的可复制路径。", "hook": "共鸣式提问"},
    {"title": "二手 CBCT 的水有多深：一份验机清单", "publisher": "口腔观察", "summary": "球管寿命、维保合同、前任机主档案，二手影像设备的三个隐藏变量。", "hook": "清单体"},
    {"title": "儿牙早筛做成固定栏目后，这家门诊的转介绍翻了一倍", "publisher": "医涯学堂", "summary": "患教内容栏目化的运营样本：选题节奏、话术与转化链路。", "hook": "结果前置"},
]


def _mock_sync(db: Session, max_items: int) -> dict:
    now = datetime.now(timezone.utc)
    created = 0
    for seed in MOCK_VIRAL_SEEDS[: max(3, min(max_items, len(MOCK_VIRAL_SEEDS)))]:
        canonical = _stable_canonical("", seed["title"])
        exists = db.scalar(select(ViralArticle).where(ViralArticle.canonical_url == canonical))
        if exists:
            continue
        db.add(
            ViralArticle(
                title=seed["title"],
                url="",
                canonical_url=canonical,
                publisher=seed["publisher"],
                published_at=now.strftime("%Y-%m-%d"),
                summary=seed["summary"],
                is_mock=True,
                status="待分析",
            )
        )
        created += 1
    db.commit()
    return {"mode": "mock", "created": created}


async def sync_viral(db: Session, max_items: int | None = None) -> dict:
    """采集对标来源近期文章入库（Tavily / Mock 自适配），按 canonical_url 去重。"""
    settings = get_settings()
    limit = int(settings.viral_sync_max_items if max_items is None else max_items)
    limit = max(1, min(30, limit))
    if settings.search_mode != "tavily" or not settings.search_api_key:
        return _mock_sync(db, limit)

    from .models import SourceRegistry
    from .research import registry_dict, seed_sources

    seed_sources(db)
    sources = [registry_dict(r) for r in db.scalars(select(SourceRegistry).where(SourceRegistry.enabled.is_(True))).all()]
    aliases = " ".join(alias for s in sources for alias in s.get("aliases", [])[:1])
    queries = [f"口腔 诊所 {aliases} 热门 文章".strip(), f"牙科 门诊 经营 分析 {datetime.now().year}"]
    created, mode_used, errors = 0, "tavily", []
    for query in queries:
        if created >= limit:
            break
        try:
            found, actual_mode, _credits = await search(query, query, sources, mode="tavily", scope="web")
        except Exception as exc:
            errors.append(f"「{query}」检索失败：{exc}")
            continue
        mode_used = actual_mode
        for item in found[: limit - created]:
            canonical = _stable_canonical(item.get("url", ""), item.get("title", ""))
            if db.scalar(select(ViralArticle).where(ViralArticle.canonical_url == canonical)):
                continue
            db.add(
                ViralArticle(
                    title=(item.get("title") or "")[:290],
                    url=(item.get("url") or "")[:490],
                    canonical_url=canonical,
                    publisher=(item.get("publisher") or "全网")[:110],
                    published_at=str(item.get("published_at") or "")[:38],
                    summary=(item.get("summary") or "")[:1200],
                    is_mock=bool(item.get("is_mock", False)),
                    status="待分析",
                )
            )
            created += 1
    db.commit()
    return {"mode": mode_used, "created": created, "errors": errors}


HEURISTIC_ANALYSIS = {
    "hook_pattern": "数字锚点/反直觉判断开场，首句给结论",
    "title_formula": "具体对象 + 反差结果 + 数字或悬念（如「XX 后，真正的赢家不是 X」）",
    "structure_outline": ["结论/悬念开场（1 段）", "案例或数据摆事实（2-3 段）", "拆解机制/算账过程（2-3 段）", "给出可执行动作清单（收尾）"],
    "why_hot": "切中经营者的钱袋子焦虑，且给了能直接抄的动作",
    "angle_for_dental": "把同款结构落到自己的选题：先算账、再拆原因、最后给动作清单",
}


def _heuristic_analysis(title: str, summary: str) -> dict:
    analysis = dict(HEURISTIC_ANALYSIS)
    analysis["title_formula"] = f"参考标题结构：{title[:40]}（对象 + 反差 + 数字/悬念）"
    return analysis


async def analyze_viral(db: Session, item: ViralArticle) -> dict:
    """AI 分析一篇爆款：钩子模式、标题公式、结构骨架、为什么火、可借鉴角度。"""
    settings = get_settings()
    if settings.ai_mode.lower() != "openai" or not settings.ai_api_key:
        analysis = _heuristic_analysis(item.title, item.summary)
        analysis["mode"] = "mock"
    else:
        from .ai import _active_model, _extract_json_object, _json_output_options

        prompt = f"""你在给一家牙科行业媒体的编辑部拆解一篇传播较好的行业文章，目的是「借结构，不抄内容」。

标题：{item.title}
来源：{item.publisher}（{item.published_at or "时间未知"}）
摘要：{item.summary}

请输出标准 JSON：
{{
  "hook_pattern": "开头钩子属于哪类（数字锚点/反直觉/共鸣提问/结果前置…），一句话",
  "title_formula": "这个标题的公式，可直接套用",
  "structure_outline": ["按顺序列出文章结构骨架，每步一短句"],
  "why_hot": "为什么会有流量：踩中了目标读者（牙科门诊经营者/医生）的什么情绪或利益，一句话",
  "angle_for_dental": "我们公众号怎么借鉴：给出 1 个可直接使用的选题角度"
}}"""
        url = settings.ai_base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {settings.ai_api_key}"}
        body = {
            "model": _active_model(pro=False),
            "temperature": 0.3,
            "max_tokens": 1200,
            "messages": [
                {"role": "system", "content": "你是牙科行业媒体的内容策略编辑，拆解爆款只讲结构与情绪，不评价文笔。"},
                {"role": "user", "content": prompt},
            ],
        }
        body.update(_json_output_options())
        async with httpx.AsyncClient(timeout=90) as client:
            resp = await client.post(url, headers=headers, json=body)
            resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"]
        parsed = _extract_json_object(raw, "爆款分析", required_keys=("hook_pattern",))
        analysis = {
            "mode": _active_model(pro=False),
            "hook_pattern": str(parsed.get("hook_pattern") or "")[:200],
            "title_formula": str(parsed.get("title_formula") or "")[:200],
            "structure_outline": [str(x)[:120] for x in (parsed.get("structure_outline") or [])[:8]],
            "why_hot": str(parsed.get("why_hot") or "")[:300],
            "angle_for_dental": str(parsed.get("angle_for_dental") or "")[:300],
        }

    item.analysis_json = json.dumps(analysis, ensure_ascii=False)
    item.status = "已分析"
    db.commit()
    return analysis


async def viral_skeleton(db: Session, item: ViralArticle) -> dict:
    """输出仿写骨架：结构大纲 + 用法说明（内容全新，只借结构）。"""
    analysis = viral_dict(item)["analysis"]
    if not analysis:
        analysis = await analyze_viral(db, item)
    outline = analysis.get("structure_outline") or HEURISTIC_ANALYSIS["structure_outline"]
    skeleton_lines = [f"{idx}. {step}" for idx, step in enumerate(outline, 1)]
    return {
        "title_formula": analysis.get("title_formula") or "",
        "hook_pattern": analysis.get("hook_pattern") or "",
        "skeleton_markdown": "\n".join(skeleton_lines),
        "usage_note": "只借结构与钩子模式，所有事实与结论必须来自你自己的素材与研究卡；在「新建选题」或选题生成时把骨架贴进「文章切入角度」即可。",
    }


def viral_to_topic(db: Session, item: ViralArticle, category: str = "诊所经营管理") -> dict:
    """把爆款角度灌入选题池（选题分默认 85，标注来源）。"""
    from .models import Topic

    analysis = viral_dict(item)["analysis"]
    angle_parts = []
    if analysis.get("angle_for_dental"):
        angle_parts.append(f"借鉴角度：{analysis['angle_for_dental']}")
    if analysis.get("structure_outline"):
        angle_parts.append("结构骨架：" + " → ".join(str(s) for s in analysis["structure_outline"][:5]))
    if analysis.get("why_hot"):
        angle_parts.append("热度来源：" + analysis["why_hot"])
    angle = "\n".join(angle_parts) or (item.summary or "")
    clean_title = re.sub(r"^\[\d+月\d+日\]\s*", "", item.title or "").split("｜")[0].strip() or item.title
    topic = Topic(title=clean_title[:180], category=category, score=85, status="待选择", angle=angle[:1500])
    db.add(topic)
    db.flush()
    item.status = "已转选题"
    item.topic_id = topic.id
    db.commit()
    return {"topic_id": topic.id, "title": topic.title}
