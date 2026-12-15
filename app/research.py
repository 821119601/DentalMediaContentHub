import asyncio
import json
import re
import threading
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from .ai import analyze_research, generate_article, normalize_writing_style
from .config import get_settings
from .models import Article, ArticleRevision, EditorialProfile, JobRun, KnowledgeItem, ResearchCard, ResearchResult, ResearchRun, SkillExample, Source, SourceRegistry, Topic
from .search_service import SearchBudgetExceeded, SearchNotConfigured, SearchProviderError, is_near_duplicate, normalize_url, search
from .wechat_formatter import normalize_theme

_DAILY_LOCK = threading.Lock()
STALE_RUN_TIMEOUT = timedelta(minutes=20)

DEFAULT_SOURCES = [
    {"name": "好的牙", "platform": "牙科行业媒体", "domains": ["dentalgoodnews.cn", "m.dentalgoodnews.cn", "dentalgoodnews.com", "m.dentalgoodnews.com", "mp.weixin.qq.com"], "aliases": ["好的牙", "DentalGoodNews", "haodeya_DX"], "official_url": "https://www.dentalgoodnews.cn/"},
    {"name": "医涯", "platform": "牙科行业媒体/公众号", "domains": ["51yiya.com", "www.51yiya.com", "mp.weixin.qq.com"], "aliases": ["医涯", "医涯学识", "医涯DSO", "51医涯"], "official_url": "https://www.51yiya.com/"},
]

DAILY_TOPICS = [
    ("诊所经营管理", "诊所每月复盘经营数据，先看哪几项更容易发现问题？", "建立适合小团队的经营复盘提问清单"),
    ("患者运营", "患者预约后未到诊，诊所可以怎样复盘预约流程？", "从预约提醒、改约和记录方式检查流程"),
    ("人才与团队", "诊所如何把新人带教任务拆成每周可执行的步骤？", "围绕岗位任务、反馈节奏和能力记录"),
    ("行业资讯与趋势", "牙科行业媒体近期关注哪些口腔诊所经营变化？", "从同业报道中识别问题，再回到诊所经营影响"),
    ("设备与供应链", "采购牙科设备时，如何比较报价以外的长期使用成本？", "从使用场景、维护、耗材和培训核对"),
    ("医疗质量管理", "诊所怎样用例行复盘发现服务流程中的质量风险？", "围绕记录、交接和改进闭环梳理"),
    ("经营管理工具", "周例会如何从信息传达变成推动问题解决？", "提供简短议程和责任追踪方式"),
]


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def recover_stale_runs(db: Session, force_all: bool = False) -> int:
    """Mark leftover '运行中' research/job runs as failed after restart or timeout."""
    now = datetime.now(timezone.utc)
    cutoff = now - STALE_RUN_TIMEOUT
    recovered = 0
    for run in db.scalars(select(ResearchRun).where(ResearchRun.status == "运行中")).all():
        if force_all or not run.started_at or _ensure_utc(run.started_at) < cutoff:
            run.status = "失败"
            run.details = (run.details + "；" if run.details else "") + "任务执行超时或服务重启中断，已自动恢复状态"
            run.finished_at = now
            recovered += 1
    for job in db.scalars(select(JobRun).where(JobRun.status == "运行中")).all():
        if force_all or not job.started_at or _ensure_utc(job.started_at) < cutoff:
            job.status = "失败"
            job.details = (job.details + "；" if job.details else "") + "任务执行超时或服务重启中断，已自动恢复状态"
            job.finished_at = now
            recovered += 1
    if recovered:
        db.commit()
    return recovered


def seed_sources(db: Session) -> None:
    existing = {row.name for row in db.scalars(select(SourceRegistry)).all()}
    for item in DEFAULT_SOURCES:
        if item["name"] not in existing:
            db.add(SourceRegistry(name=item["name"], platform=item["platform"], domains_json=json.dumps(item["domains"], ensure_ascii=False), aliases_json=json.dumps(item["aliases"], ensure_ascii=False), official_url=item["official_url"], enabled=True))
    db.commit()


def registry_dict(row: SourceRegistry) -> dict:
    return {"id": row.id, "name": row.name, "platform": row.platform, "domains": json.loads(row.domains_json or "[]"), "aliases": json.loads(row.aliases_json or "[]"), "official_url": row.official_url, "enabled": row.enabled}


def result_dict(row: ResearchResult) -> dict:
    return {"id": row.id, "title": row.title, "url": row.url, "canonical_url": row.canonical_url, "publisher": row.publisher, "published_at": row.published_at, "summary": row.summary, "relevance_score": row.relevance_score, "query": row.query, "source_scope": row.source_scope, "result_status": row.result_status, "note": row.note, "is_mock": row.is_mock, "retrieved_at": row.retrieved_at.isoformat() if row.retrieved_at else ""}


def card_dict(card: ResearchCard) -> dict:
    topic = card.topic
    article = topic.article if topic else None
    return {
        "id": card.id,
        "topic_id": card.topic_id,
        "run_id": card.run_id,
        "article_id": article.id if article else None,
        "title": card.title,
        "category": topic.category if topic else "未分类",
        "angle": topic.angle if topic else "",
        "audience": topic.audience if topic else "口腔诊所老板和管理者",
        "why_now": card.why_now,
        "peer_coverage": card.peer_coverage,
        "gap_angle": card.gap_angle,
        "original_value": card.original_value,
        "fact_check_notes": card.fact_check_notes,
        "status": card.status,
        "score": card.score,
        "results": [result_dict(r) for r in card.results],
    }


def run_dict(run: ResearchRun) -> dict:
    return {"id": run.id, "provider": run.provider, "trigger_type": run.trigger_type, "status": run.status, "query_count": run.query_count, "result_count": run.result_count, "credits_used": run.credits_used, "details": run.details, "queries": json.loads(run.queries_json or "[]"), "started_at": run.started_at.isoformat() if run.started_at else "", "finished_at": run.finished_at.isoformat() if run.finished_at else "", "cards": [card_dict(c) for c in run.cards]}


def _local_date(dt: datetime, timezone_name: str):
    return _ensure_utc(dt).astimezone(ZoneInfo(timezone_name)).date()


def _monthly_credits(db: Session) -> int:
    settings = get_settings()
    now = datetime.now(ZoneInfo(settings.timezone))
    runs = db.scalars(select(ResearchRun).where(ResearchRun.provider == "tavily")).all()
    return sum(r.credits_used for r in runs if r.started_at and _local_date(r.started_at, settings.timezone).year == now.year and _local_date(r.started_at, settings.timezone).month == now.month)


def _daily_topics(db: Session, count: int) -> list[Topic]:
    settings = get_settings()
    today = datetime.now(ZoneInfo(settings.timezone)).date()
    used = set(db.scalars(select(ResearchCard.topic_id)).all())
    queued = db.scalars(select(Topic).where(Topic.status == "待选择").order_by(Topic.score.desc(), Topic.id)).all()
    queued = [topic for topic in queued if topic.id not in used and not topic.article]
    existing_titles = set(db.scalars(select(Topic.title)).all())
    while len(queued) < count:
        chosen = None
        for offset in range(len(DAILY_TOPICS)):
            base_category, base_title, base_angle = DAILY_TOPICS[(today.weekday() + len(queued) + offset) % len(DAILY_TOPICS)]
            candidate_title = f"[{today.month}月{today.day}日] {base_title}｜对标研究"
            if candidate_title not in existing_titles:
                chosen = (base_category, candidate_title, base_angle)
                break
        if chosen is None:
            base_category, base_title, base_angle = DAILY_TOPICS[(today.weekday() + len(queued)) % len(DAILY_TOPICS)]
            seq = 2
            while True:
                candidate_title = f"[{today.month}月{today.day}日] {base_title}｜对标研究 #{seq}"
                if candidate_title not in existing_titles:
                    chosen = (base_category, candidate_title, base_angle)
                    break
                seq += 1
        base_category, title, base_angle = chosen
        existing_titles.add(title)
        topic = Topic(title=title, category=base_category, angle=base_angle, score=75)
        db.add(topic)
        db.flush()
        queued.append(topic)
    return queued[:count]


def _cached_results(db: Session, query: str, scope: str, now: datetime, is_mock: bool) -> list[ResearchResult]:
    rows = db.scalars(
        select(ResearchResult)
        .where(
            ResearchResult.query == query,
            ResearchResult.source_scope == scope,
            ResearchResult.is_mock.is_(is_mock),
        )
        .order_by(ResearchResult.retrieved_at.desc())
    ).all()
    result = []
    for row in rows:
        retrieved = _ensure_utc(row.retrieved_at)
        if retrieved >= now - timedelta(hours=24) and row.result_status == "相关":
            result.append(row)
    return result


async def _write_article_for_card(
    db: Session,
    card: ResearchCard,
    generation_origin: str = "manual",
    writing_style: str | None = None,
) -> Article:
    settings = get_settings()
    topic = card.topic
    if not topic:
        raise ValueError("研究卡片未关联有效选题")
    if topic.article:
        raise ValueError("该选题已经生成文章")
    materials = [r for r in card.results if r.result_status in {"相关", "手动补充"}]
    real_count = sum(not r.is_mock for r in materials)
    mock_count = sum(r.is_mock for r in materials)
    if real_count < 2 and mock_count < 2:
        card.status = "检索不足"
        raise ValueError("研究卡片至少需要 2 条同类型可用来源（真实来源至少 2 条）；请手动补充来源后再生成")
    ai_sources = [{"id": r.id, "title": r.title, "url": r.url, "publisher": r.publisher, "published_at": r.published_at, "source_scope": r.source_scope, "note": r.summary} for r in materials]
    research = {"why_now": card.why_now, "peer_coverage": card.peer_coverage, "gap_angle": card.gap_angle, "original_value": card.original_value, "fact_check_notes": card.fact_check_notes}
    style_key = normalize_writing_style(writing_style)
    ex_rows = db.scalars(select(SkillExample).where(SkillExample.skill_slug == style_key, SkillExample.enabled == True).order_by(SkillExample.created_at.desc()).limit(2)).all()
    examples = [{'title': e.title, 'sample_text': e.sample_text, 'note': e.note} for e in ex_rows]
    ep = db.scalar(select(EditorialProfile).order_by(EditorialProfile.id.asc()))
    ed_profile = {'focus_lens': ep.focus_lens, 'preferred_tone': ep.preferred_tone, 'banned_phrases': ep.banned_phrases, 'evidence_standard': ep.evidence_standard, 'learned_rules': ep.learned_rules} if ep else None
    q_text = f'{topic.title} {topic.category} {topic.angle}'
    k_rows = db.scalars(select(KnowledgeItem).where(KnowledgeItem.enabled == True)).all()
    scored_k = []
    for k in k_rows:
        tokens = [w.strip() for w in (k.keywords or '').replace('，', ',').split(',') if w.strip()] + [k.title]
        hits = sum(1 for tok in tokens if tok and tok in q_text)
        if hits > 0:
            scored_k.append((hits, {'title': k.title, 'category': k.category, 'content': k.content, 'source_note': k.source_note}))
    scored_k.sort(key=lambda x: x[0], reverse=True)
    knowledge_items = [x[1] for x in scored_k[:3]]
    data, ai_mode = await generate_article(topic.title, topic.category, topic.angle, ai_sources, research, topic.audience, writing_style=style_key, examples=examples, editorial_profile=ed_profile, knowledge_items=knowledge_items)
    used_source_ids = data.get("_used_source_ids")
    if used_source_ids is not None:
        used_source_ids = set(used_source_ids)
        if real_count and not used_source_ids:
            raise ValueError("检索材料与选题相关性不足，模型没有选出可引用来源；请补充或更换来源后再生成")
        materials = [r for r in materials if r.is_mock or r.id in used_source_ids]
    is_mock = bool(materials) and all(r.is_mock for r in materials)
    candidates = data.get("title_candidates") or [data["title"]]
    article = Article(
        topic_id=topic.id,
        research_card_id=card.id,
        research_mode="mock" if is_mock else card.run.provider,
        generation_origin=generation_origin,
        title=data["title"],
        title_candidates_json=json.dumps(candidates, ensure_ascii=False),
        writing_style=data.get("writing_style") or style_key,
        layout_theme=normalize_theme(settings.default_layout_theme),
        digest=data["digest"],
        markdown=data["markdown"],
        status="待审核",
        fact_check_status="待核查",
        ai_mode=ai_mode,
    )
    db.add(article)
    db.flush()
    db.add(ArticleRevision(article_id=article.id, version_no=1, title=article.title, digest=article.digest, markdown=article.markdown, change_reason='研究卡片初稿存档'))
    for r in materials:
        if r.is_mock:
            continue
        scope_name = "对标媒体" if r.source_scope == "benchmark" else "全网补充/交叉验证"
        db.add(Source(article_id=article.id, title=r.title, url=r.url, publisher=r.publisher, published_at=r.published_at, note=f"研究来源编号：{r.id}；来源类型：{scope_name}；公开搜索摘要仅作线索，发布前请打开原文核实。", verification_status="待核实"))
    card.status = "已生成草稿"
    topic.status = "已生成"
    return article


def run_research_cycle(db: Session, mode: str | None = None, trigger_type: str = "manual") -> ResearchRun:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    local_today = now.astimezone(ZoneInfo(settings.timezone)).date()
    run_mode = (mode or settings.search_mode).lower()
    provider = "mock" if run_mode == "mock" else "tavily"
    is_mock_mode = provider == "mock"

    if trigger_type == "daily":
        with _DAILY_LOCK:
            recover_stale_runs(db, force_all=False)
            today_articles = db.scalars(select(Article)).all()
            daily_auto_count = sum(1 for article in today_articles if article.generation_origin == "daily_auto" and article.created_at and _local_date(article.created_at, settings.timezone) == local_today)
            daily_slots = max(0, 2 - daily_auto_count)
            draft_limit = daily_slots
            research_target = draft_limit
            daily_runs = db.scalars(select(ResearchRun).where(ResearchRun.trigger_type == "daily").order_by(ResearchRun.started_at.desc())).all()
            active_run = next((item for item in daily_runs if item.status == "运行中" and item.started_at and _local_date(item.started_at, settings.timezone) == local_today), None)
            if active_run:
                skipped = ResearchRun(provider=provider, trigger_type="daily", status="跳过", details=f"自动任务 #{active_run.id} 仍在运行，本次未重复启动。", finished_at=datetime.now(timezone.utc))
                db.add(skipped)
                db.commit()
                return skipped
            if draft_limit == 0:
                skipped = ResearchRun(provider=provider, trigger_type="daily", status="跳过", details="今天的两篇自动稿已完成；手动研究和手动起稿仍可继续。", finished_at=datetime.now(timezone.utc))
                db.add(skipped)
                db.commit()
                return skipped
            run = ResearchRun(provider=provider, trigger_type=trigger_type, status="运行中")
            db.add(run)
            db.commit()
    else:
        draft_limit = 2
        research_target = 2
        run = ResearchRun(provider=provider, trigger_type=trigger_type, status="运行中")
        db.add(run)
        db.commit()

    seed_sources(db)
    source_rows = db.scalars(select(SourceRegistry).where(SourceRegistry.enabled.is_(True))).all()
    sources = [registry_dict(row) for row in source_rows]
    topics = _daily_topics(db, research_target)
    db.commit()
    query_limit = max(1, min(settings.search_max_queries_per_run, research_target * 2))
    unique_urls: set[str] = set()
    titles: list[str] = []
    errors = []
    query_log: list[dict] = []
    query_index = 0
    drafts_created = 0
    try:
        for topic in topics:
            clean_title = re.sub(r"^\[\d+月\d+日\]\s*", "", topic.title or "").split("｜")[0].strip() or topic.title
            aliases = " ".join(alias for source in sources for alias in source["aliases"][:2])
            queries = [
                (f"{clean_title} {aliases}".strip(), "benchmark"),
                (f"口腔诊所 {clean_title} 行业 经营", "web"),
            ]
            all_materials: list[dict] = []
            result_rows: list[ResearchResult] = []
            for query, scope in queries:
                if query_index >= query_limit:
                    break
                query_index += 1
                cached = _cached_results(db, query, scope, now, is_mock=is_mock_mode)
                if cached:
                    materials = [{"title": x.title, "url": x.url, "published_at": x.published_at, "summary": x.summary, "publisher": x.publisher, "query": query, "source_scope": scope, "is_mock": x.is_mock, "cached": True} for x in cached]
                    all_materials.extend(materials)
                    result_rows.extend(cached)
                    run.result_count += len(cached)
                    query_log.append({"query": query, "scope": scope, "status": "缓存", "result_count": len(cached), "credits": 0, "error": ""})
                    continue
                if provider == "tavily" and _monthly_credits(db) + 1 > settings.search_monthly_credit_limit:
                    errors.append("已达到本月本地搜索额度上限")
                    query_log.append({"query": query, "scope": scope, "status": "额度上限", "result_count": 0, "credits": 0, "error": errors[-1]})
                    break
                try:
                    run.query_count += 1
                    found, actual_provider, credits = asyncio.run(search(query, topic.title, sources, mode=run_mode, scope=scope))
                    run.provider = actual_provider
                    run.credits_used += credits
                    accepted_titles = [r["title"] for r in all_materials]
                    for item in found:
                        canonical = normalize_url(item["url"])
                        duplicate = canonical in unique_urls or is_near_duplicate(item["title"], accepted_titles)
                        unique_urls.add(canonical)
                        result = ResearchResult(run_id=run.id, title=item["title"], url=item["url"], canonical_url=canonical, publisher=item["publisher"], published_at=item.get("published_at", ""), summary=item.get("summary", "")[:1800], relevance_score=float(item.get("relevance_score", 0) or 0), query=query, source_scope=item.get("source_scope", scope), result_status="重复" if duplicate else "相关", is_mock=item.get("is_mock", False))
                        db.add(result)
                        db.flush()
                        if not duplicate:
                            all_materials.append(item)
                            result_rows.append(result)
                            accepted_titles.append(item["title"])
                            run.result_count += 1
                    db.commit()
                    query_log.append({"query": query, "scope": scope, "status": "成功" if found else "无结果", "result_count": len(found), "credits": credits, "error": ""})
                except (SearchNotConfigured, SearchBudgetExceeded, SearchProviderError) as exc:
                    errors.append(str(exc))
                    query_log.append({"query": query, "scope": scope, "status": "失败", "result_count": 0, "credits": 0, "error": str(exc)[:500]})
                    if isinstance(exc, SearchNotConfigured):
                        break
                except Exception as exc:
                    errors.append(f"搜索/研究失败：{exc}")
                    query_log.append({"query": query, "scope": scope, "status": "失败", "result_count": 0, "credits": 0, "error": str(exc)[:500]})
            if not all_materials:
                card = ResearchCard(topic_id=topic.id, run_id=run.id, title=topic.title, why_now="本次没有检索到足够的对标材料。", peer_coverage="未取得结果，不能判断同类媒体覆盖。", gap_angle=topic.angle, original_value="请先补充来源再生成。", fact_check_notes="系统未把本次内容标记为最新资讯。", status="检索不足", score=0)
                db.add(card)
                continue
            analysis = asyncio.run(analyze_research(topic.title, topic.category, topic.angle, all_materials))
            card = ResearchCard(topic_id=topic.id, run_id=run.id, title=topic.title, why_now=analysis.get("why_now", ""), peer_coverage=analysis.get("peer_coverage", ""), gap_angle=analysis.get("gap_angle", topic.angle), original_value=analysis.get("original_value", ""), fact_check_notes=analysis.get("fact_check_notes", ""), status="待选择", score=analysis.get("score", 60))
            db.add(card)
            db.flush()
            for row in result_rows:
                if row not in card.results:
                    card.results.append(row)
            db.flush()
            if drafts_created < draft_limit:
                try:
                    origin = "daily_auto" if trigger_type == "daily" else "manual_batch"
                    asyncio.run(_write_article_for_card(db, card, generation_origin=origin))
                    drafts_created += 1
                    titles.append(card.title)
                except Exception as exc:
                    card.status = "检索不足" if not card.results else "生成失败"
                    errors.append(f"{card.title}：{exc}")
        if errors and titles:
            run.status = "部分完成"
        elif errors:
            run.status = "失败"
        else:
            run.status = "成功"
        run.details = ("自动起稿：" + ("；".join(titles) if titles else "无"))
        run.details += (("；问题：" + "；".join(errors)) if errors else "")
    except SearchNotConfigured as exc:
        run.status = "失败"
        run.details = str(exc)
    except Exception as exc:
        run.status = "失败"
        run.details = str(exc)[:1000]
    finally:
        run.queries_json = json.dumps(query_log, ensure_ascii=False)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
    return run


def generate_from_card(db: Session, card: ResearchCard, writing_style: str | None = None) -> Article:
    if card.status == "已生成草稿" or (card.topic and card.topic.article):
        raise ValueError("该研究卡片或对应选题已经生成文章")
    try:
        article = asyncio.run(_write_article_for_card(db, card, writing_style=writing_style))
    except ValueError:
        db.commit()
        raise
    db.commit()
    db.refresh(article)
    return article
