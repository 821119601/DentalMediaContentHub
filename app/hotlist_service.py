import re
import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from .config import get_settings
from .models import Topic

# 热榜来源 → 中台栏目映射（未匹配的默认归入行业资讯与趋势）
SOURCE_CATEGORY_MAP: dict[str, str] = {
    "36kr": "行业资讯与趋势",
    "jin10": "行业资讯与趋势",
    "gelonghui": "行业资讯与趋势",
    "fastbull": "行业资讯与趋势",
    "mktnews": "行业资讯与趋势",
    "thepaper": "行业资讯与趋势",
    "tencent": "行业资讯与趋势",
    "ifeng": "行业资讯与趋势",
    "baidu": "行业资讯与趋势",
    "douyin": "行业资讯与趋势",
    "weibo": "行业资讯与趋势",
    "zhihu": "行业资讯与趋势",
    "tieba": "行业资讯与趋势",
    "ithome": "行业资讯与趋势",
    "sspai": "经营管理工具",
    "producthunt": "经营管理工具",
    "juejin": "经营管理工具",
    "linuxdo": "经营管理工具",
    "hupu": "行业资讯与趋势",
    "douban": "行业资讯与趋势",
}

HOT_TOPIC_STATUS = "热点待选"  # 与"待选择"区分：不进入每日自动起稿，由运营者手动提升


class HotlistError(RuntimeError):
    pass


def configured_sources() -> list[str]:
    raw = get_settings().hotlist_sources or ""
    return [s.strip() for s in raw.split(",") if s.strip()]


def _clean_item(raw: dict) -> dict | None:
    title = str(raw.get("title") or "").strip()
    url = str(raw.get("url") or "").strip()
    if not title or len(title) < 6:
        return None
    return {"title": title[:280], "url": url}


async def _fetch_dailyhot(base_url: str, source: str) -> list[dict]:
    url = f"{base_url.rstrip('/')}/{source}"
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        payload = resp.json()
    if payload.get("code") != 200:
        raise HotlistError(f"DailyHotApi 返回异常 code={payload.get('code')}")
    return [item for item in (_clean_item(raw) for raw in payload.get("data") or []) if item]


async def _fetch_newsnow(base_url: str, source: str) -> list[dict]:
    url = f"{base_url.rstrip('/')}/api/s?id={source}"
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        payload = resp.json()
    if payload.get("status") != "success":
        raise HotlistError(f"newsnow 返回异常 status={payload.get('status')}")
    return [item for item in (_clean_item(raw) for raw in payload.get("items") or []) if item]


def mock_hotlist(source: str) -> list[dict]:
    return [
        {"title": f"Mock 热点（{source}）：口腔护理消费市场出现新变化，值得关注", "url": "https://example.invalid/hot/1"},
        {"title": f"Mock 热点（{source}）：多地发布医疗服务价格调整通知", "url": "https://example.invalid/hot/2"},
        {"title": f"Mock 热点（{source}）：消费医疗行业融资动态汇总", "url": "https://example.invalid/hot/3"},
    ]


async def fetch_hotlist(source: str, provider: str | None = None) -> list[dict]:
    settings = get_settings()
    provider_key = (provider or settings.hotlist_provider).lower()
    if settings.hotlist_mode == "mock":
        return mock_hotlist(source)
    if settings.hotlist_mode != "api":
        raise HotlistError("热榜旁路未启用（HOTLIST_MODE=off），可在 .env 中设置 mock/api 模式")
    base = (settings.hotlist_api_base_url or "").strip()
    if not base:
        raise HotlistError("尚未配置 HOTLIST_API_BASE_URL")
    if provider_key == "newsnow":
        return await _fetch_newsnow(base, source)
    if provider_key == "dailyhot":
        return await _fetch_dailyhot(base, source)
    raise HotlistError(f"不支持的热榜服务：{provider_key}")


def _safe_source(source: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", source or ""):
        raise ValueError("热榜来源标识不合法")
    return source


async def sync_hot_topics(db: Session, source: str | None = None) -> dict:
    """拉取指定热榜来源并灌入选题池（热点待选状态，不占每日自动名额）。"""
    settings = get_settings()
    src = _safe_source(source or (configured_sources() or ["36kr"])[0])
    limit = max(1, min(settings.hotlist_sync_max_items, 20))
    items = await fetch_hotlist(src)
    existing = set(db.scalars(select(Topic.title)).all())
    total = db.scalar(select(func.count(Topic.id))) or 0
    created: list[dict] = []
    skipped = 0
    for idx, item in enumerate(items):
        if len(created) >= limit:
            break
        title = item["title"]
        if title in existing:
            skipped += 1
            continue
        topic = Topic(
            title=title,
            category=SOURCE_CATEGORY_MAP.get(src, "行业资讯与趋势"),
            angle=f"判断这条热点与口腔诊所经营是否相关；相关则给出经营者视角的独立解读角度",
            audience="口腔诊所老板和管理者",
            score=max(60, 90 - idx),
            status=HOT_TOPIC_STATUS,
        )
        db.add(topic)
        db.flush()
        existing.add(title)
        total += 1
        created.append({"id": topic.id, "title": title, "url": item["url"], "rank": idx + 1})
    db.commit()
    return {
        "source": src,
        "provider": settings.hotlist_provider,
        "mode": settings.hotlist_mode,
        "fetched": len(items),
        "created": len(created),
        "skipped_duplicates": skipped,
        "topics_total": total,
        "topics": created,
        "note": "热榜选题默认「热点待选」，不会进入每日自动起稿；请先在选题管理中评估并手动改为「待选择」。",
    }


def hotlist_status() -> dict:
    settings = get_settings()
    return {
        "mode": settings.hotlist_mode,
        "provider": settings.hotlist_provider,
        "api_base_url": settings.hotlist_api_base_url,
        "sources": configured_sources(),
        "max_items": settings.hotlist_sync_max_items,
    }
