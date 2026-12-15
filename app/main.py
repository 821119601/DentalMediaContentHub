from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import json
import re
from fastapi import Body, Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from .ai import (
    SPEAKER_ROLE_GUIDES,
    WRITING_STYLES,
    extract_editorial_preferences,
    generate_article,
    generate_clinic_content,
    humanize_text,
    normalize_writing_style,
    revise_article_with_feedback,
    run_hybrid_compliance_check,
)
from .compliance import scan_compliance
from .config import get_settings
from .database import Base, SessionLocal, engine, get_db
from .equipment_service import (
    DEFAULT_CONTACT_TEXT,
    DEFAULT_TRUST_BAR,
    EQUIPMENT_STATUSES,
    PRESET_PRODUCTS,
    normalize_equipment_item,
    polish_equipment_catalog,
    render_equipment_wechat_document,
    render_equipment_wechat_fragment,
    resolve_equipment_image_path,
    save_pasted_image,
)
from .hotlist_service import (
    HotlistError,
    hotlist_status,
    sync_hot_topics,
)
from .image_service import (
    GENERATED_IMAGES_DIR,
    ImageAPINotConfigured,
    ImageServiceError,
    build_visual_cards_plan,
    generate_ai_cover_image,
    list_article_ai_images,
)
from .migrations import migrate_database
from .models import (
    Article,
    ArticleAudit,
    ArticleRevision,
    ClinicDraft,
    ClinicProfile,
    EditorialProfile,
    EquipmentCatalog,
    JobRun,
    KnowledgeItem,
    ResearchCard,
    ResearchResult,
    ResearchRun,
    Review,
    SkillExample,
    Source,
    SourceRegistry,
    Topic,
    ViralArticle,
)
from .quality_service import quality_fix, review_quality
from .viral_service import analyze_viral, sync_viral, viral_dict, viral_skeleton, viral_to_topic
from .zhuque_service import detect_zhuque, rewrite_for_zhuque
from .runtime_settings import (
    ConfigValidationError,
    adopt_current_provider,
    apply_saved_config_to_settings,
    build_config_view,
    fetch_provider_models,
    load_overrides,
    save_overrides,
)
from .research import (
    _monthly_credits,
    card_dict,
    generate_from_card,
    recover_stale_runs,
    registry_dict,
    result_dict,
    run_dict,
    run_research_cycle,
    seed_sources,
)
from .search_service import normalize_url
from .schemas import (
    ArticleGenerate,
    ArticleReviseRequest,
    ArticleUpdate,
    CardGenerateRequest,
    ClinicDraftUpdate,
    ClinicGenerateRequest,
    ClinicProfileUpdate,
    EditorialProfileUpdate,
    EquipmentCatalogCreate,
    EquipmentCatalogUpdate,
    EquipmentImagePasteRequest,
    EquipmentPolishRequest,
    EquipmentPreviewRequest,
    FactCheckUpdate,
    KnowledgeItemCreate,
    KnowledgeItemUpdate,
    ManualResearchSource,
    ResearchResultUpdate,
    ResearchRunCreate,
    ReviewCreate,
    SkillCreate,
    SkillExampleCreate,
    SkillImport,
    SkillUpdate,
    SourceCreate,
    SourceRegistryCreate,
    SourceRegistryUpdate,
    TextActionRequest,
    TopicCreate,
    VisualAICoverRequest,
    WeChatDraftPushRequest,
)
from .skills_service import delete_skill, get_skill, import_skill_markdown, list_skills, revert_skill, save_skill
from .style_advisor import recommend_style
from .svg_card_service import generate_svg_card, list_svg_styles
from .wechat_formatter import list_themes, normalize_flavor, normalize_theme, render_wechat_document, render_wechat_fragment, theme_flavor
from .wechat_service import WeChatAPIError, WeChatNotConfigured, push_article_to_draft

settings = get_settings()
scheduler = BackgroundScheduler(timezone=settings.timezone)
BASE_DIR = Path(__file__).resolve().parent


def _is_safe_http_url(url: str) -> bool:
    parsed = urlsplit((url or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _get_or_create_clinic_profile(db: Session) -> ClinicProfile:
    profile = db.scalar(select(ClinicProfile).order_by(ClinicProfile.id.asc()))
    if not profile:
        profile = ClinicProfile(
            name="示例口腔门诊（请在「门诊档案」中替换为你的真实信息）",
            city="",
            specialties="种植、隐形正畸、儿童齿科、舒适洁牙与牙周维护",
            advantages="独立私密诊室、数字化口扫与影像检查、术前透明报价、严格一人一机一消毒",
            doctor_personas="主治口腔医生（温和耐心、注重把方案讲透再治疗）",
            tone_notes="真诚、克制、像朋友一样说人话，不夸大疗效，不用硬广腔",
            is_default=True,
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def _get_or_create_editorial_profile(db: Session) -> EditorialProfile:
    ep = db.scalar(select(EditorialProfile).order_by(EditorialProfile.id.asc()))
    if not ep:
        ep = EditorialProfile(
            editor_name="牙科经营者内参主编",
            focus_lens="重点关注口腔单店与区域连锁的真实盈利模型、椅位效率、集采后的客单与复购结构、临床与管理的协同。",
            preferred_tone="克制锋利、观点前置、短段落高密度；开头直接用反常识问题或诊所经营切片破题，绝不铺垫宏大背景。",
            banned_phrases="综上所述、值得注意的是、赋能、抓手、全面提升、高质量发展、未来可期、欢迎留言讨论",
            evidence_standard="严格区分对标媒体热度与一手事实；不编造数据、政策条文或虚构案例；区分可行性研究与已落地临床效果。",
            learned_rules="",
        )
        db.add(ep)
        db.commit()
        db.refresh(ep)
    return ep


def _seed_knowledge_items(db: Session) -> None:
    if db.scalar(select(func.count(KnowledgeItem.id))) == 0:
        seeds = [
            KnowledgeItem(
                title="种植牙集采“技耗分离”口径区分",
                category="政策集采",
                keywords="集采,种植牙,种植体,医疗服务费,调控目标,技耗分离",
                content="分析口腔种植集采时，必须严格区分“种植体系统集采中选价”“牙冠竞价挂网价”与“单颗常规种植牙医疗服务价格全流程调控目标”，不可把耗材中选价混同于患者最终支付的总费用。",
                source_note="国家医保局口腔种植医疗服务收费与耗材专项治理口径",
            ),
            KnowledgeItem(
                title="口腔诊所单店核心经营算账维度",
                category="经营口径",
                keywords="算账,经营,成本,利润,椅位,周转,复诊,转化,现金流",
                content="拆解诊所盈利时优先围绕 4 个可核对维度：椅均产值与有效接诊时长、初诊到方案成交漏斗、老客复诊/洁牙维护留存率、以及医生人力+耗材+获客投流占比；无公开数据时只给计算框架，不编造行业均值。",
                source_note="牙科经营者内参内部编辑口径",
            ),
            KnowledgeItem(
                title="口腔医疗广告与内容合规红线",
                category="合规红线",
                keywords="合规,广告,营销,获客,小红书,抖音,宣传,推广",
                content="口腔内容严禁使用绝对化极限词（第一/最佳/顶级）与绝对疗效承诺（根治/永不复发/完全无痛/零风险），涉及临床方案必须说明个体差异与面诊评估前提。",
                source_note="《医疗广告管理办法》与平台审核规范",
            ),
            KnowledgeItem(
                title="临床新技术与设备采购评估边界",
                category="设备与供应链",
                keywords="设备,CBCT,口扫,数字化,采购,AI,机器人,激光,供应链",
                content="报道牙科新设备或新技术时，必须区分“体外/动物实验或可行性演示”与“真实诊所高频落地后的回本周期与维护成本”，重点核查耗材绑定、售后响应与医生学习曲线。",
                source_note="牙科经营者内参内部编辑口径",
            ),
        ]
        db.add_all(seeds)
        db.commit()


def _retrieve_knowledge(db: Session, query_text: str, limit: int = 3) -> list[dict]:
    q = (query_text or "").strip()
    rows = db.scalars(select(KnowledgeItem).where(KnowledgeItem.enabled == True).order_by(KnowledgeItem.id.asc())).all()
    if not rows:
        return []
    scored = []
    for k in rows:
        tokens = [w.strip() for w in re.split(r"[,，/|、\s]+", k.keywords or "") if w.strip()] + [k.title]
        hits = sum(1 for tok in tokens if tok and tok in q)
        if hits > 0:
            scored.append((hits, k))
    scored.sort(key=lambda x: x[0], reverse=True)
    picked = [x[1] for x in scored[:limit]]
    return [{"id": k.id, "title": k.title, "category": k.category, "content": k.content, "source_note": k.source_note} for k in picked]


def _editorial_profile_dict(ep: EditorialProfile) -> dict:
    return {
        "id": ep.id,
        "editor_name": ep.editor_name,
        "focus_lens": ep.focus_lens,
        "preferred_tone": ep.preferred_tone,
        "banned_phrases": ep.banned_phrases,
        "evidence_standard": ep.evidence_standard,
        "learned_rules": ep.learned_rules,
        "updated_at": ep.updated_at.isoformat() if ep.updated_at else "",
    }


def _save_article_revision(db: Session, article: Article, reason: str, review_note_ref: str = "") -> ArticleRevision:
    max_ver = db.scalar(select(func.max(ArticleRevision.version_no)).where(ArticleRevision.article_id == article.id)) or 0
    rev = ArticleRevision(
        article_id=article.id,
        version_no=max_ver + 1,
        title=article.title,
        digest=article.digest,
        markdown=article.markdown,
        change_reason=reason[:120],
        review_note_ref=(review_note_ref or "")[:1000],
    )
    db.add(rev)
    db.flush()
    return rev


def _skill_examples_for(db: Session, skill_slug: str, limit: int = 2) -> list[dict]:
    rows = db.scalars(
        select(SkillExample)
        .where(SkillExample.skill_slug == skill_slug, SkillExample.enabled == True)
        .order_by(SkillExample.created_at.desc())
        .limit(limit)
    ).all()
    return [{"id": e.id, "title": e.title, "sample_text": e.sample_text, "note": e.note} for e in rows]


def ensure_seed_data():
    Base.metadata.create_all(bind=engine)
    migrate_database(engine)
    with SessionLocal() as db:
        apply_saved_config_to_settings(db)
        recover_stale_runs(db, force_all=True)
        if db.scalar(select(func.count(Topic.id))) == 0:
            seeds = [
                Topic(title="诊所员工忙碌，为什么患者等待时间仍然很长？", category="诊所经营管理", angle="从流程、排班和交接拆解等待体验", score=88),
                Topic(title="口腔诊所做患者回访，哪些指标值得持续记录？", category="患者运营", angle="建立适合小团队的回访记录框架", score=84),
                Topic(title="采购牙科设备前，管理者需要问清哪些问题？", category="设备与供应链", angle="围绕使用场景、服务和全周期成本", score=81),
                Topic(title="诊所新人培训如何从一次性讲解变成持续带教？", category="人才与团队", angle="拆分岗位能力、反馈和复盘", score=79),
            ]
            db.add_all(seeds)
            db.commit()
        seed_sources(db)
        _get_or_create_clinic_profile(db)
        _get_or_create_editorial_profile(db)
        _seed_knowledge_items(db)


def daily_content_job():
    db = SessionLocal()
    job = JobRun(job_name="每日两篇研究与起稿", status="运行中", details="")
    db.add(job)
    db.commit()
    try:
        research_run = run_research_cycle(db, trigger_type="daily")
        job.status = research_run.status
        job.details = research_run.details
    except Exception as exc:
        job.status = "失败"
        job.details = str(exc)[:1000]
    finally:
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        result = {"status": job.status, "details": job.details}
        db.close()
    return result


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_seed_data()
    if settings.scheduler_enabled:
        scheduler.add_job(daily_content_job, CronTrigger(hour=settings.daily_run_hour, minute=settings.daily_run_minute), id="daily_content", replace_existing=True)
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(title=settings.app_name, version="3.2.1", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.middleware("http")
async def disable_static_cache(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


def revision_dict(r: ArticleRevision) -> dict:
    return {
        "id": r.id,
        "article_id": r.article_id,
        "version_no": r.version_no,
        "title": r.title,
        "digest": r.digest,
        "markdown": r.markdown,
        "change_reason": r.change_reason,
        "review_note_ref": r.review_note_ref,
        "created_at": r.created_at.isoformat() if r.created_at else "",
    }


def article_dict(a: Article):
    try:
        candidates = json.loads(a.title_candidates_json or "[]")
        if not isinstance(candidates, list):
            candidates = []
    except Exception:
        candidates = []
    revs = sorted(a.revisions, key=lambda x: x.version_no, reverse=True) if getattr(a, "revisions", None) else []
    return {
        "id": a.id,
        "topic_id": a.topic_id,
        "research_card_id": a.research_card_id,
        "research_mode": a.research_mode,
        "generation_origin": a.generation_origin,
        "title": a.title,
        "title_candidates": candidates,
        "writing_style": a.writing_style or "industry_deep",
        "layout_theme": normalize_theme(a.layout_theme),
        "layout_flavor": a.layout_flavor or "",
        "digest": a.digest,
        "markdown": a.markdown,
        "status": a.status,
        "fact_check_status": a.fact_check_status,
        "review_note": a.review_note,
        "ai_mode": a.ai_mode,
        "wechat_media_id": a.wechat_media_id or "",
        "wechat_push_status": a.wechat_push_status or "未推送",
        "wechat_pushed_at": a.wechat_pushed_at.isoformat() if a.wechat_pushed_at else "",
        "created_at": a.created_at.isoformat() if a.created_at else "",
        "sources": [source_dict(s) for s in a.sources],
        "reviews": [{"id": r.id, "action": r.action, "note": r.note, "reviewer": r.reviewer, "created_at": r.created_at.isoformat() if r.created_at else ""} for r in a.reviews],
        "revisions_count": len(revs),
        "revisions": [revision_dict(r) for r in revs[:12]],
    }


def source_dict(s: Source):
    return {"id": s.id, "title": s.title, "url": s.url, "publisher": s.publisher, "published_at": s.published_at, "note": s.note, "verification_status": s.verification_status}


def topic_dict(t: Topic):
    return {"id": t.id, "title": t.title, "category": t.category, "angle": t.angle, "audience": t.audience, "score": t.score, "status": t.status, "created_at": t.created_at.isoformat() if t.created_at else ""}


def clinic_profile_dict(p: ClinicProfile) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "city": p.city,
        "specialties": p.specialties,
        "advantages": p.advantages,
        "doctor_personas": p.doctor_personas,
        "tone_notes": p.tone_notes,
        "updated_at": p.updated_at.isoformat() if p.updated_at else "",
    }


def clinic_draft_dict(d: ClinicDraft) -> dict:
    try:
        report = json.loads(d.compliance_report_json or "{}")
        if not isinstance(report, dict):
            report = {}
    except Exception:
        report = {}
    return {
        "id": d.id,
        "profile_id": d.profile_id,
        "skill_slug": d.skill_slug,
        "speaker_role": d.speaker_role,
        "scene_label": d.scene_label,
        "user_input": d.user_input,
        "extra_context": d.extra_context,
        "title": d.title,
        "content": d.content,
        "compliance_status": d.compliance_status,
        "compliance_report": report,
        "ai_mode": d.ai_mode,
        "created_at": d.created_at.isoformat() if d.created_at else "",
        "updated_at": d.updated_at.isoformat() if d.updated_at else "",
    }


def knowledge_dict(k: KnowledgeItem) -> dict:
    return {
        "id": k.id,
        "title": k.title,
        "category": k.category,
        "keywords": k.keywords,
        "content": k.content,
        "source_note": k.source_note,
        "enabled": k.enabled,
        "created_at": k.created_at.isoformat() if k.created_at else "",
    }


def _enrich_skill(db: Session, skill: dict) -> dict:
    ex_rows = db.scalars(
        select(SkillExample)
        .where(SkillExample.skill_slug == skill["slug"])
        .order_by(SkillExample.created_at.desc())
    ).all()
    out = dict(skill)
    out["examples"] = [
        {
            "id": e.id,
            "skill_slug": e.skill_slug,
            "title": e.title,
            "sample_text": e.sample_text,
            "note": e.note,
            "enabled": e.enabled,
            "created_at": e.created_at.isoformat() if e.created_at else "",
        }
        for e in ex_rows
    ]
    out["examples_count"] = len(ex_rows)
    return out


@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/health")
def health():
    cur = get_settings()
    with SessionLocal() as db:
        used = _monthly_credits(db)
        needs_rev = db.scalar(select(func.count(Article.id)).where(Article.status == "需修改")) or 0
        knowledge_cnt = db.scalar(select(func.count(KnowledgeItem.id)).where(KnowledgeItem.enabled == True)) or 0
    tob_skills = list_skills(workspace="tob", category="create", enabled_only=True)
    writing_styles = [{"id": s["slug"], "label": s["title"]} for s in tob_skills] or [
        {"id": k, "label": v["label"]} for k, v in WRITING_STYLES.items()
    ]
    all_skills = list_skills()
    return {
        "ok": True,
        "app_version": cur.app_version,
        "ai_mode": "openai" if cur.ai_mode.lower() == "openai" and cur.ai_api_key else "mock",
        "ai_model": cur.ai_model,
        "ai_model_pro": cur.ai_model_pro or cur.ai_model,
        "image_api_enabled": cur.image_api_enabled,
        "image_api_configured": bool(cur.image_api_enabled and cur.image_api_key),
        "scheduler_enabled": cur.scheduler_enabled,
        "search_mode": cur.search_mode,
        "search_configured": bool(cur.search_api_key),
        "search_monthly_credits_used": used,
        "search_monthly_credit_limit": cur.search_monthly_credit_limit,
        "wechat_enabled": cur.wechat_enabled,
        "wechat_configured": bool(cur.wechat_enabled and cur.wechat_app_id and cur.wechat_app_secret and cur.wechat_default_thumb_media_id),
        "default_layout_theme": normalize_theme(cur.default_layout_theme),
        "default_writing_style": normalize_writing_style(cur.default_writing_style),
        "themes": list_themes(),
        "writing_styles": writing_styles,
        "speaker_roles": list(SPEAKER_ROLE_GUIDES.keys()),
        "skills_count": len(all_skills),
        "skills_enabled_count": sum(1 for s in all_skills if s["enabled"]),
        "needs_revision_count": needs_rev,
        "knowledge_enabled_count": knowledge_cnt,
        "hotlist": hotlist_status(),
        "themes_count": len(list_themes()),
    }


# ==================== Research Routes (To B) ====================

@app.post("/api/research/runs", status_code=201)
def create_research_run(payload: ResearchRunCreate, db: Session = Depends(get_db)):
    if payload.mode not in (None, "mock", "tavily"):
        raise HTTPException(422, "检索模式只能是 mock 或 tavily")
    run = run_research_cycle(db, mode=payload.mode, trigger_type="manual")
    return run_dict(run)


@app.get("/api/research/runs")
def list_research_runs(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    runs = db.scalars(select(ResearchRun).order_by(ResearchRun.started_at.desc()).limit(limit)).all()
    return [run_dict(run) for run in runs]


@app.get("/api/research/cards")
def list_research_cards(status: str | None = None, db: Session = Depends(get_db)):
    query = select(ResearchCard).order_by(ResearchCard.created_at.desc())
    if status:
        query = query.where(ResearchCard.status == status)
    return [card_dict(card) for card in db.scalars(query).all()]


@app.get("/api/research/cards/{card_id}")
def get_research_card(card_id: int, db: Session = Depends(get_db)):
    card = db.get(ResearchCard, card_id)
    if not card:
        raise HTTPException(404, "研究卡片不存在")
    return card_dict(card)


@app.post("/api/research/cards/{card_id}/generate", status_code=201)
def generate_card_article(card_id: int, payload: CardGenerateRequest | None = Body(default=None), db: Session = Depends(get_db)):
    card = db.get(ResearchCard, card_id)
    if not card:
        raise HTTPException(404, "研究卡片不存在")
    try:
        article = generate_from_card(db, card, writing_style=payload.writing_style if payload else None)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"文章生成失败：{exc}")
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article.id).execution_options(populate_existing=True))
    return article_dict(a)


@app.patch("/api/research/results/{result_id}")
def update_research_result(result_id: int, payload: ResearchResultUpdate, db: Session = Depends(get_db)):
    allowed = {"相关", "不相关", "重复", "需核实", "手动补充"}
    if payload.result_status not in allowed:
        raise HTTPException(422, "结果状态无效")
    row = db.get(ResearchResult, result_id)
    if not row:
        raise HTTPException(404, "检索结果不存在")
    row.result_status = payload.result_status
    row.note = payload.note
    db.commit()
    return result_dict(row)


@app.post("/api/research/cards/{card_id}/sources", status_code=201)
def add_manual_research_source(card_id: int, payload: ManualResearchSource, db: Session = Depends(get_db)):
    card = db.get(ResearchCard, card_id)
    if not card:
        raise HTTPException(404, "研究卡片不存在")
    if not _is_safe_http_url(payload.url):
        raise HTTPException(422, "来源链接必须是公开的 http 或 https 网页")
    canonical = normalize_url(payload.url)
    duplicate = db.scalar(select(ResearchResult).where(ResearchResult.canonical_url == canonical))
    if duplicate:
        if duplicate.result_status not in {"相关", "手动补充"}:
            duplicate.result_status = "手动补充"
        if payload.note:
            duplicate.note = payload.note
        if duplicate not in card.results:
            card.results.append(duplicate)
        db.commit()
        db.refresh(duplicate)
        return result_dict(duplicate)
    row = ResearchResult(run_id=card.run_id, title=payload.title, url=payload.url, canonical_url=canonical, publisher=payload.publisher, published_at=payload.published_at, summary=payload.summary[:1800], query="运营者手动补充", source_scope=payload.source_scope, result_status="手动补充", note=payload.note, is_mock=False)
    db.add(row)
    card.results.append(row)
    db.commit()
    db.refresh(row)
    return result_dict(row)


@app.get("/api/research/sources")
def list_research_sources(db: Session = Depends(get_db)):
    seed_sources(db)
    return [registry_dict(row) for row in db.scalars(select(SourceRegistry).order_by(SourceRegistry.id)).all()]


@app.post("/api/research/sources", status_code=201)
def create_research_source(payload: SourceRegistryCreate, db: Session = Depends(get_db)):
    if payload.official_url and not _is_safe_http_url(payload.official_url):
        raise HTTPException(422, "官网链接必须是 http 或 https 地址")
    row = SourceRegistry(name=payload.name, platform=payload.platform, domains_json=json.dumps(payload.domains, ensure_ascii=False), aliases_json=json.dumps(payload.aliases, ensure_ascii=False), official_url=payload.official_url, enabled=payload.enabled)
    db.add(row)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(409, f"来源名称已存在或保存失败：{exc}")
    db.refresh(row)
    return registry_dict(row)


@app.patch("/api/research/sources/{source_id}")
def update_research_source(source_id: int, payload: SourceRegistryUpdate, db: Session = Depends(get_db)):
    row = db.get(SourceRegistry, source_id)
    if not row:
        raise HTTPException(404, "来源不存在")
    data = payload.model_dump(exclude_unset=True)
    for key in ("domains", "aliases"):
        if key in data:
            setattr(row, f"{key}_json", json.dumps(data.pop(key), ensure_ascii=False))
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    return registry_dict(row)


# ==================== System Config Routes (V3.3) ====================

@app.get("/api/config")
def api_get_config(db: Session = Depends(get_db)):
    return build_config_view(db)


@app.put("/api/config")
def api_update_config(payload: dict = Body(...), db: Session = Depends(get_db)):
    try:
        save_overrides(db, payload)
    except ConfigValidationError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"保存配置失败：{exc}")
    return build_config_view(db)


@app.post("/api/config/models")
async def api_fetch_provider_models(payload: dict = Body(default=None)):
    base_url = str((payload or {}).get("base_url") or "").strip()
    api_key = str((payload or {}).get("api_key") or "").strip()
    if not base_url:
        base_url = get_settings().ai_base_url
    if not _is_safe_http_url(base_url):
        raise HTTPException(422, "Base URL 必须是 http/https 地址")
    if not api_key:
        api_key = get_settings().ai_api_key
    try:
        models = await fetch_provider_models(base_url, api_key)
    except Exception as exc:
        raise HTTPException(502, f"拉取模型列表失败：{exc}")
    return {"base_url": base_url, "models": models}


@app.post("/api/config/providers/adopt-current")
def api_adopt_current_provider(db: Session = Depends(get_db)):
    try:
        adopt_current_provider(db)
    except ConfigValidationError as exc:
        raise HTTPException(422, str(exc))
    return build_config_view(db)


@app.post("/api/config/providers/{provider_id}/activate")
def api_activate_provider(provider_id: str, db: Session = Depends(get_db)):
    overrides = load_overrides(db)
    provider = next((p for p in (overrides.get("ai_providers") or []) if p.get("id") == provider_id), None)
    if not provider:
        raise HTTPException(404, "供应商不存在")
    if not provider.get("base_url"):
        raise HTTPException(422, "该供应商尚未填写 Base URL，请先保存")
    payload = {
        "ai_active_provider": provider_id,
        "ai_base_url": provider["base_url"],
        "ai_api_key": provider.get("api_key") or "",
        "ai_mode": "openai",
    }
    if provider.get("model"):
        payload["ai_model"] = provider["model"]
    if provider.get("api_key"):
        save_overrides(db, payload)
    else:
        # 供应商未配置密钥：保留当前生效 Key，只切换地址与模式
        payload.pop("ai_api_key")
        save_overrides(db, payload)
        payload["ai_api_key"] = ""
    return build_config_view(db)


# ==================== Hotlist Sidecar Routes (V3.3) ====================

@app.get("/api/hotlist/status")
def api_hotlist_status():
    return hotlist_status()


@app.post("/api/hotlist/sync")
async def api_sync_hotlist(source: str | None = Query(None), db: Session = Depends(get_db)):
    try:
        return await sync_hot_topics(db, source=source)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except HotlistError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"热榜拉取失败：{exc}")


# ==================== 爆款雷达（对标采集库） ====================

VIRAL_CATEGORIES = ["诊所经营管理", "行业资讯与趋势", "患者运营", "医疗质量管理", "设备与供应链", "人才与团队", "经营管理工具"]


@app.get("/api/viral/categories")
def list_viral_categories():
    return VIRAL_CATEGORIES


@app.get("/api/viral")
def list_viral(keyword: str | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    query = select(ViralArticle)
    if status:
        query = query.where(ViralArticle.status == status)
    rows = db.scalars(query.order_by(ViralArticle.id.desc()).limit(200)).all()
    if keyword:
        kw = keyword.strip().lower()
        rows = [r for r in rows if kw in (r.title or "").lower() or kw in (r.summary or "").lower() or kw in (r.analysis_json or "").lower()]
    return [viral_dict(r) for r in rows[:limit]]


@app.post("/api/viral/sync")
async def api_sync_viral(db: Session = Depends(get_db)):
    try:
        result = await sync_viral(db)
    except Exception as exc:
        raise HTTPException(502, f"爆款雷达采集失败：{exc}")
    return result


@app.post("/api/viral/{item_id}/analyze")
async def api_analyze_viral(item_id: int, db: Session = Depends(get_db)):
    item = db.get(ViralArticle, item_id)
    if not item:
        raise HTTPException(404, "采集条目不存在")
    try:
        await analyze_viral(db, item)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"爆款分析失败：{exc}")
    return viral_dict(item)


@app.post("/api/viral/{item_id}/skeleton")
async def api_viral_skeleton(item_id: int, db: Session = Depends(get_db)):
    item = db.get(ViralArticle, item_id)
    if not item:
        raise HTTPException(404, "采集条目不存在")
    try:
        return await viral_skeleton(db, item)
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"生成仿写骨架失败：{exc}")


@app.post("/api/viral/{item_id}/to-topic")
def api_viral_to_topic(item_id: int, payload: dict | None = Body(default=None), db: Session = Depends(get_db)):
    item = db.get(ViralArticle, item_id)
    if not item:
        raise HTTPException(404, "采集条目不存在")
    category = (payload or {}).get("category") or "诊所经营管理"
    if category not in VIRAL_CATEGORIES:
        raise HTTPException(422, f"栏目必须是以下之一：{', '.join(VIRAL_CATEGORIES)}")
    result = viral_to_topic(db, item, category)
    return {**result, "item": viral_dict(item)}


# ==================== Topics & Articles Routes (To B) ====================

@app.get("/api/topics")
def list_topics(db: Session = Depends(get_db)):
    return [topic_dict(t) for t in db.scalars(select(Topic).order_by(Topic.created_at.desc())).all()]


@app.post("/api/topics", status_code=201)
def create_topic(payload: TopicCreate, db: Session = Depends(get_db)):
    topic = Topic(**payload.model_dump())
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic_dict(topic)


@app.delete("/api/topics/{topic_id}", status_code=204)
def delete_topic(topic_id: int, db: Session = Depends(get_db)):
    topic = db.get(Topic, topic_id)
    if not topic:
        raise HTTPException(404, "选题不存在")
    if topic.article:
        raise HTTPException(409, "该选题已有关联文章，不能删除")
    if db.scalar(select(ResearchCard.id).where(ResearchCard.topic_id == topic.id)):
        raise HTTPException(409, "该选题已有关联研究卡片，不能删除")
    db.delete(topic)
    db.commit()
    return Response(status_code=204)


@app.post("/api/ai/generate")
async def generate(payload: ArticleGenerate, db: Session = Depends(get_db)):
    topic = db.get(Topic, payload.topic_id)
    if not topic:
        raise HTTPException(404, "选题不存在")
    if topic.article:
        raise HTTPException(409, "该选题已生成文章")
    style_key = normalize_writing_style(payload.writing_style)
    examples = _skill_examples_for(db, style_key)
    ep = _editorial_profile_dict(_get_or_create_editorial_profile(db))
    k_items = _retrieve_knowledge(db, f"{topic.title} {topic.category} {topic.angle}")
    try:
        data, mode = await generate_article(
            topic.title,
            topic.category,
            topic.angle,
            [],
            audience=topic.audience,
            writing_style=style_key,
            examples=examples,
            editorial_profile=ep,
            knowledge_items=k_items,
        )
    except Exception as exc:
        raise HTTPException(502, f"AI 生成失败：{exc}")
    candidates = data.get("title_candidates") or [data["title"]]
    article = Article(
        topic_id=topic.id,
        title=data["title"],
        title_candidates_json=json.dumps(candidates, ensure_ascii=False),
        writing_style=data.get("writing_style") or style_key,
        layout_theme=normalize_theme(get_settings().default_layout_theme),
        digest=data["digest"],
        markdown=data["markdown"],
        status="待审核",
        fact_check_status="待核查",
        ai_mode=mode,
        generation_origin="manual",
    )
    topic.status = "已生成"
    db.add(article)
    db.flush()
    _save_article_revision(db, article, "初稿存档")
    db.commit()
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article.id).execution_options(populate_existing=True))
    return article_dict(a)


@app.get("/api/articles")
def list_articles(status: str | None = None, db: Session = Depends(get_db)):
    query = select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).order_by(Article.created_at.desc())
    if status:
        query = query.where(Article.status == status)
    return [article_dict(a) for a in db.scalars(query).unique().all()]


@app.patch("/api/articles/{article_id}")
def update_article(article_id: int, payload: ArticleUpdate, db: Session = Depends(get_db)):
    article = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    updates = payload.model_dump(exclude_unset=True)
    if "layout_theme" in updates:
        updates["layout_theme"] = normalize_theme(updates["layout_theme"])
    if "layout_flavor" in updates:
        updates["layout_flavor"] = normalize_flavor(updates["layout_flavor"])
    if "writing_style" in updates:
        updates["writing_style"] = normalize_writing_style(updates["writing_style"])
    content_changed = any(k in updates and updates[k] != getattr(article, k) for k in ("title", "digest", "markdown"))
    if content_changed:
        # Ensure we always have a pre-edit snapshot to restore to
        _save_article_revision(db, article, "手动修改前存档")
    for key, value in updates.items():
        setattr(article, key, value)
    db.commit()
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id).execution_options(populate_existing=True))
    return article_dict(a)


@app.post("/api/articles/{article_id}/sources", status_code=201)
def add_source(article_id: int, payload: SourceCreate, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    url = payload.url.strip()
    if url and not _is_safe_http_url(url):
        raise HTTPException(422, "来源链接必须是 http 或 https 地址")
    source_data = payload.model_dump()
    source_data["url"] = url
    source = Source(article_id=article_id, **source_data)
    db.add(source)
    db.commit()
    db.refresh(source)
    return source_dict(source)


@app.patch("/api/articles/{article_id}/fact-check")
def update_fact_check(article_id: int, payload: FactCheckUpdate, db: Session = Depends(get_db)):
    allowed = {"待核查", "核查中", "已核实", "需修订"}
    if payload.status not in allowed:
        raise HTTPException(422, f"状态必须是以下之一：{', '.join(allowed)}")
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    article.fact_check_status = payload.status
    db.commit()
    return {"id": article.id, "fact_check_status": article.fact_check_status}


@app.post("/api/articles/{article_id}/review")
def review_article(article_id: int, payload: ReviewCreate, db: Session = Depends(get_db)):
    transitions = {"批准": "已批准", "退回": "需修改", "撤回批准": "待审核"}
    if payload.action not in transitions:
        raise HTTPException(422, "操作仅支持：批准、退回、撤回批准")
    article = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    if payload.action == "批准" and article.fact_check_status != "已核实":
        raise HTTPException(409, "事实核查状态为“已核实”后才能批准")
    if payload.action == "批准":
        settings = get_settings()
        if settings.zhuque_gate:
            latest = db.scalar(select(ArticleAudit).where(ArticleAudit.article_id == article.id, ArticleAudit.kind == "zhuque").order_by(ArticleAudit.id.desc()))
            if not latest or latest.verdict != "通过":
                raise HTTPException(409, "发布门未通过：请先在文章工作室完成「AI 味体检（朱雀）」，最高片段 AIGC 值达标后再批准")
        if settings.quality_gate:
            latest = db.scalar(select(ArticleAudit).where(ArticleAudit.article_id == article.id, ArticleAudit.kind == "quality").order_by(ArticleAudit.id.desc()))
            if not latest or latest.verdict != "通过":
                raise HTTPException(409, "发布门未通过：请先完成「质量体检」并让四个维度全部过线，再批准")
    article.status = transitions[payload.action]
    article.review_note = payload.note
    db.add(Review(article_id=article.id, action=payload.action, note=payload.note, reviewer=payload.reviewer))
    db.commit()
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id).execution_options(populate_existing=True))
    return article_dict(a)


# ==================== V3.1 Revision Loop, Restore, Preference Learning & Visuals ====================

@app.get("/api/articles/{article_id}/revisions")
def list_article_revisions(article_id: int, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    rows = db.scalars(select(ArticleRevision).where(ArticleRevision.article_id == article_id).order_by(ArticleRevision.version_no.desc())).all()
    return [revision_dict(r) for r in rows]


@app.post("/api/articles/{article_id}/actions/revise")
async def revise_article_action(article_id: int, payload: ArticleReviseRequest | None = Body(default=None), db: Session = Depends(get_db)):
    article = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    feedback = ((payload.feedback if payload else "") or article.review_note or "").strip()
    if not feedback:
        raise HTTPException(422, "请先填写退回修改意见，再触发定向 AI 返修")
    ep = _editorial_profile_dict(_get_or_create_editorial_profile(db))
    k_items = _retrieve_knowledge(db, f"{article.title} {feedback}")
    sources = [source_dict(s) for s in article.sources]
    try:
        revised = await revise_article_with_feedback(
            title=article.title,
            digest=article.digest,
            markdown=article.markdown,
            feedback=feedback,
            sources=sources,
            editorial_profile=ep,
            knowledge_items=k_items,
            writing_style=article.writing_style or "industry_deep",
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"定向返修失败：{exc}")

    if payload and payload.apply:
        _save_article_revision(db, article, "AI 返修前存档", review_note_ref=feedback)
        article.title = revised["title"]
        article.digest = revised["digest"]
        article.markdown = revised["markdown"]
        article.review_note = feedback
        if article.status == "需修改":
            article.status = "待审核"
        _save_article_revision(db, article, "按退回意见 AI 返修", review_note_ref=feedback)
        db.add(Review(article_id=article.id, action="AI 返修回流", note=f"{feedback} ｜ {revised['revision_summary']}", reviewer="AI 主编"))
        db.commit()
        a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id).execution_options(populate_existing=True))
        return {**revised, "applied": True, "article": article_dict(a)}
    return {**revised, "applied": False}


@app.post("/api/articles/{article_id}/revisions/{rev_id}/restore")
def restore_article_revision(article_id: int, rev_id: int, db: Session = Depends(get_db)):
    article = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    target = db.get(ArticleRevision, rev_id)
    if not target or target.article_id != article.id:
        raise HTTPException(404, "历史版本不存在")
    _save_article_revision(db, article, f"恢复第 {target.version_no} 稿前存档")
    article.title = target.title
    article.digest = target.digest
    article.markdown = target.markdown
    db.add(Review(article_id=article.id, action="恢复历史版本", note=f"已恢复至第 {target.version_no} 稿（{target.change_reason}）", reviewer="运营者"))
    db.commit()
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id).execution_options(populate_existing=True))
    return article_dict(a)


@app.post("/api/articles/{article_id}/actions/extract-preferences")
async def extract_article_preferences(article_id: int, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    first_rev = db.scalar(
        select(ArticleRevision)
        .where(ArticleRevision.article_id == article_id)
        .order_by(ArticleRevision.version_no.asc())
        .limit(1)
    )
    if not first_rev:
        raise HTTPException(409, "该文章暂无初稿快照，请先修改并保存一次后再提炼偏好")
    try:
        return await extract_editorial_preferences(first_rev.markdown, article.markdown)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"改稿偏好提炼失败：{exc}")


@app.get("/api/svg/styles")
def api_list_svg_styles():
    return list_svg_styles()


@app.post("/api/articles/{article_id}/actions/svg-card")
async def api_generate_svg_card(article_id: int, payload: dict = Body(...), db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    style_id = str((payload or {}).get("style_id") or "")
    try:
        svg, ai_mode = await generate_svg_card(article.title, article.digest, article.markdown, style_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"SVG 卡片生成失败：{exc}")
    return {"svg": svg, "style_id": style_id, "ai_mode": ai_mode}


@app.get("/api/articles/{article_id}/style/recommend")
def recommend_article_style(article_id: int, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    return recommend_style(
        title=article.title,
        category=article.topic.category if article.topic else "",
        digest=article.digest,
        writing_style=article.writing_style or "",
        markdown=article.markdown,
    )


@app.post("/api/articles/{article_id}/visuals/plan")
def plan_article_visuals(article_id: int, theme: str | None = None, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    plan = build_visual_cards_plan(
        article.title,
        article.digest,
        article.markdown,
        theme=theme or article.layout_theme,
        writing_style=article.writing_style,
    )
    cur = get_settings()
    plan["ai_images"] = list_article_ai_images(article.id)
    plan["image_api_configured"] = bool(cur.image_api_enabled and cur.image_api_key)
    return plan


@app.post("/api/articles/{article_id}/visuals/ai-cover", status_code=201)
async def create_article_ai_cover(article_id: int, payload: VisualAICoverRequest | None = Body(default=None), db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    try:
        return await generate_ai_cover_image(
            article_id=article.id,
            title=article.title,
            digest=article.digest,
            custom_prompt=(payload.custom_prompt if payload else ""),
            theme=(payload.theme if payload else None) or article.layout_theme,
            markdown=article.markdown,
            writing_style=article.writing_style,
        )
    except ImageAPINotConfigured as exc:
        raise HTTPException(400, str(exc))
    except ImageServiceError as exc:
        raise HTTPException(502, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"外部 AI 生图失败：{exc}")


@app.get("/api/visuals/files/{filename}")
def serve_generated_visual(filename: str):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.png", filename or ""):
        raise HTTPException(400, "非法图片文件名")
    target = (GENERATED_IMAGES_DIR / filename).resolve()
    if not str(target).startswith(str(GENERATED_IMAGES_DIR.resolve())) or not target.is_file():
        raise HTTPException(404, "图片不存在")
    return FileResponse(target, media_type="image/png")


@app.post("/api/articles/{article_id}/actions/humanize")
async def humanize_article(article_id: int, payload: TextActionRequest | None = Body(default=None), db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    target_text = (payload.text if payload and payload.text is not None else article.markdown) or ""
    examples = _skill_examples_for(db, "action_humanize")
    try:
        return await humanize_text(target_text, workspace="tob", examples=examples)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"去 AI 味精修失败：{exc}")


@app.post("/api/articles/{article_id}/actions/compliance")
async def compliance_check_article(article_id: int, payload: TextActionRequest | None = Body(default=None), db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    target_text = (payload.text if payload and payload.text is not None else f"{article.title}\n{article.digest}\n{article.markdown}")
    return await run_hybrid_compliance_check(target_text, workspace="tob")


# ==================== P0 发布链体检：朱雀 AI 味 + 质量四维 ====================

def _audit_dict(row: ArticleAudit) -> dict:
    try:
        report = json.loads(row.payload_json or "{}")
    except ValueError:
        report = {}
    return {
        "id": row.id,
        "kind": row.kind,
        "mode": row.mode,
        "verdict": row.verdict,
        "max_conf": row.max_conf,
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "report": report,
    }


def _latest_audits(db: Session, article_id: int) -> dict:
    out: dict = {"zhuque": None, "quality": None}
    rows = db.scalars(select(ArticleAudit).where(ArticleAudit.article_id == article_id).order_by(ArticleAudit.id.desc())).all()
    for row in rows:
        if row.kind in out and out[row.kind] is None:
            out[row.kind] = _audit_dict(row)
    return out


@app.get("/api/articles/{article_id}/audits")
def list_article_audits(article_id: int, kind: str | None = None, limit: int = Query(30, ge=1, le=100), db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    query = select(ArticleAudit).where(ArticleAudit.article_id == article_id)
    if kind:
        query = query.where(ArticleAudit.kind == kind)
    rows = db.scalars(query.order_by(ArticleAudit.id.desc()).limit(limit)).all()
    return [_audit_dict(r) for r in rows]


@app.get("/api/articles/{article_id}")
def get_article_detail(article_id: int, db: Session = Depends(get_db)):
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id))
    if not a:
        raise HTTPException(404, "文章不存在")
    return {**article_dict(a), "audits": _latest_audits(db, a.id)}


@app.post("/api/articles/{article_id}/actions/zhuque")
async def zhuque_check_action(article_id: int, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    if not (article.markdown or "").strip():
        raise HTTPException(422, "文章正文为空，无法检测")
    try:
        report = await detect_zhuque(article.markdown)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"朱雀检测失败：{exc}")
    db.add(ArticleAudit(article_id=article.id, kind="zhuque", mode=report["mode"], verdict=report["verdict"], max_conf=report["max_conf"], payload_json=json.dumps(report, ensure_ascii=False)))
    db.commit()
    return {"report": report, "audits": _latest_audits(db, article.id)}


@app.post("/api/articles/{article_id}/actions/zhuque-rewrite")
async def zhuque_rewrite_action(article_id: int, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    try:
        before = await detect_zhuque(article.markdown)
        if before["verdict"] == "通过":
            return {"applied": False, "message": before["summary"] + " 无需改写。", "before": before, "audits": _latest_audits(db, article.id)}
        result = await rewrite_for_zhuque(article.markdown, before)
        after = await detect_zhuque(result["revised_markdown"])
        after_payload_json = json.dumps(after, ensure_ascii=False)
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"朱雀定向改写失败：{exc}")
    _save_article_revision(db, article, "朱雀改写前存档", review_note_ref=before["summary"])
    article.markdown = result["revised_markdown"]
    _save_article_revision(db, article, "朱雀定向改写", review_note_ref=after["summary"])
    db.add(ArticleAudit(article_id=article.id, kind="zhuque", mode=after["mode"], verdict=after["verdict"], max_conf=after["max_conf"], payload_json=after_payload_json))
    db.commit()
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id).execution_options(populate_existing=True))
    return {"applied": True, "changes_summary": result["changes_summary"], "before": before, "after": after, "article": article_dict(a), "audits": _latest_audits(db, article.id)}


@app.post("/api/articles/{article_id}/actions/quality")
async def quality_check_action(article_id: int, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    if not (article.markdown or "").strip():
        raise HTTPException(422, "文章正文为空，无法体检")
    ep = _editorial_profile_dict(_get_or_create_editorial_profile(db))
    try:
        report = await review_quality(article.title, article.digest or "", article.markdown, article.writing_style or "", ep)
    except Exception as exc:
        raise HTTPException(502, f"质量体检失败：{exc}")
    db.add(ArticleAudit(article_id=article.id, kind="quality", mode=report["mode"], verdict=report["verdict"], max_conf=report.get("low_score", 0), payload_json=json.dumps(report, ensure_ascii=False)))
    db.commit()
    return {"report": report, "audits": _latest_audits(db, article.id)}


@app.post("/api/articles/{article_id}/actions/quality-fix")
async def quality_fix_action(article_id: int, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(404, "文章不存在")
    latest = db.scalar(select(ArticleAudit).where(ArticleAudit.article_id == article.id, ArticleAudit.kind == "quality").order_by(ArticleAudit.id.desc()))
    if not latest:
        raise HTTPException(422, "请先执行「质量体检」，再按体检意见返修")
    try:
        report = json.loads(latest.payload_json or "{}")
    except ValueError:
        report = {}
    issues = report.get("issues") or []
    if not issues:
        raise HTTPException(422, "最新一次质量体检没有待修复的问题，无需返修")
    ep = _editorial_profile_dict(_get_or_create_editorial_profile(db))
    try:
        result = await quality_fix(article.title, article.digest or "", article.markdown, issues, ep)
        after = await review_quality(article.title, article.digest or "", result["revised_markdown"], article.writing_style or "", ep)
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"质量返修失败：{exc}")
    _save_article_revision(db, article, "质量返修前存档", review_note_ref="按体检问题清单返修")
    article.markdown = result["revised_markdown"]
    _save_article_revision(db, article, "按体检意见质量返修", review_note_ref=result["changes_summary"][:200])
    db.add(ArticleAudit(article_id=article.id, kind="quality", mode=after["mode"], verdict=after["verdict"], max_conf=after.get("low_score", 0), payload_json=json.dumps(after, ensure_ascii=False)))
    db.commit()
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id).execution_options(populate_existing=True))
    return {"applied": True, "changes_summary": result["changes_summary"], "before": {"verdict": latest.verdict, "max_conf": latest.max_conf}, "after": after, "article": article_dict(a), "audits": _latest_audits(db, article.id)}


@app.get("/api/articles/{article_id}/preview")
def preview_article_html(article_id: int, theme: str | None = None, flavor: str | None = None, db: Session = Depends(get_db)):
    article = db.scalar(select(Article).options(joinedload(Article.sources)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    theme_id = normalize_theme(theme or article.layout_theme)
    flavor_id = normalize_flavor(flavor if flavor is not None else (article.layout_flavor or ""))
    sources = [source_dict(s) for s in article.sources]
    fragment_html = render_wechat_fragment(article.title, article.digest, article.markdown, sources, theme_id=theme_id, include_title_block=True, flavor=flavor_id)
    copy_html = render_wechat_fragment(article.title, article.digest, article.markdown, sources, theme_id=theme_id, include_title_block=False, flavor=flavor_id)
    return {"id": article.id, "theme": theme_id, "flavor": flavor_id or theme_flavor(theme_id), "flavor_locked": bool(flavor_id), "themes": list_themes(), "fragment_html": fragment_html, "copy_html": copy_html}


@app.post("/api/articles/{article_id}/wechat/draft")
async def push_to_wechat_draft(article_id: int, payload: WeChatDraftPushRequest | None = Body(default=None), db: Session = Depends(get_db)):
    article = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    if article.status != "已批准":
        raise HTTPException(409, "文章须先经过事实核查并“批准”后，才能推送至公众号草稿箱")
    theme_id = normalize_theme((payload.theme if payload else None) or article.layout_theme)
    flavor_id = normalize_flavor(article.layout_flavor or "")
    sources = [source_dict(s) for s in article.sources]
    wechat_html = render_wechat_fragment(article.title, article.digest, article.markdown, sources, theme_id=theme_id, include_title_block=False, flavor=flavor_id)
    try:
        media_id, action = await push_article_to_draft(
            title=article.title,
            digest=article.digest,
            html_content=wechat_html,
            existing_media_id=article.wechat_media_id or "",
            thumb_media_id=payload.thumb_media_id if payload else None,
            author=payload.author if payload else None,
        )
    except WeChatNotConfigured as exc:
        raise HTTPException(400, str(exc))
    except WeChatAPIError as exc:
        article.wechat_push_status = "推送失败"
        db.commit()
        raise HTTPException(502, str(exc))
    except Exception as exc:
        article.wechat_push_status = "推送失败"
        db.commit()
        raise HTTPException(502, f"推送公众号草稿箱失败：{exc}")
    article.layout_theme = theme_id
    article.wechat_media_id = media_id
    article.wechat_push_status = "已更新草稿" if action == "updated" else "已推送草稿箱"
    article.wechat_pushed_at = datetime.now(timezone.utc)
    db.commit()
    a = db.scalar(select(Article).options(joinedload(Article.sources), joinedload(Article.reviews), joinedload(Article.revisions)).where(Article.id == article_id).execution_options(populate_existing=True))
    return {"ok": True, "action": action, "wechat_media_id": media_id, "article": article_dict(a)}


@app.get("/api/articles/{article_id}/export.md")
def export_markdown(article_id: int, db: Session = Depends(get_db)):
    article = db.scalar(select(Article).options(joinedload(Article.sources)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    if article.sources:
        ref_lines = []
        for idx, s in enumerate(article.sources, 1):
            pub = f"（{s.publisher}）" if s.publisher else ""
            if _is_safe_http_url(s.url):
                ref_lines.append(f"{idx}. [{s.title}]({s.url}){pub}")
            else:
                ref_lines.append(f"{idx}. {s.title}{pub}")
        refs_md = "\n\n## 参考来源\n\n" + "\n".join(ref_lines)
    else:
        refs_md = "\n\n*编辑提示：尚未添加来源，请补充并核实后再发布。*"
    body = f"# {article.title}\n\n> {article.digest}\n\n{article.markdown}{refs_md}\n\n---\n**事实核查：** {article.fact_check_status}　**审核：** {article.status}\n"
    return Response(body, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="article-{article_id}.md"'})


@app.get("/api/articles/{article_id}/export.html", response_class=HTMLResponse)
def export_html(article_id: int, theme: str | None = None, flavor: str | None = None, db: Session = Depends(get_db)):
    article = db.scalar(select(Article).options(joinedload(Article.sources)).where(Article.id == article_id))
    if not article:
        raise HTTPException(404, "文章不存在")
    theme_id = normalize_theme(theme or article.layout_theme)
    flavor_id = normalize_flavor(flavor if flavor is not None else (article.layout_flavor or ""))
    sources = [source_dict(s) for s in article.sources]
    html = render_wechat_document(article.title, article.digest, article.markdown, sources, theme_id=theme_id, flavor=flavor_id)
    return HTMLResponse(html, headers={"Content-Disposition": f'attachment; filename="article-{article_id}-{theme_id}-{flavor_id or "auto"}.html"'})


# ==================== Editorial Profile & Knowledge Base API (V3.1) ====================

@app.get("/api/editorial/profile")
def api_get_editorial_profile(db: Session = Depends(get_db)):
    return _editorial_profile_dict(_get_or_create_editorial_profile(db))


@app.put("/api/editorial/profile")
def api_update_editorial_profile(payload: EditorialProfileUpdate, db: Session = Depends(get_db)):
    ep = _get_or_create_editorial_profile(db)
    for key, value in payload.model_dump().items():
        setattr(ep, key, value.strip() if isinstance(value, str) else value)
    db.commit()
    db.refresh(ep)
    return _editorial_profile_dict(ep)


@app.get("/api/knowledge")
def api_list_knowledge(category: str | None = None, db: Session = Depends(get_db)):
    query = select(KnowledgeItem).order_by(KnowledgeItem.id.desc())
    if category:
        query = query.where(KnowledgeItem.category == category)
    return [knowledge_dict(k) for k in db.scalars(query).all()]


@app.post("/api/knowledge", status_code=201)
def api_create_knowledge(payload: KnowledgeItemCreate, db: Session = Depends(get_db)):
    row = KnowledgeItem(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return knowledge_dict(row)


@app.patch("/api/knowledge/{item_id}")
def api_update_knowledge(item_id: int, payload: KnowledgeItemUpdate, db: Session = Depends(get_db)):
    row = db.get(KnowledgeItem, item_id)
    if not row:
        raise HTTPException(404, "知识条目不存在")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value.strip() if isinstance(value, str) else value)
    db.commit()
    db.refresh(row)
    return knowledge_dict(row)


@app.delete("/api/knowledge/{item_id}", status_code=204)
def api_delete_knowledge(item_id: int, db: Session = Depends(get_db)):
    row = db.get(KnowledgeItem, item_id)
    if not row:
        raise HTTPException(404, "知识条目不存在")
    db.delete(row)
    db.commit()
    return Response(status_code=204)


# ==================== Skills Management API (V3.0 + V3.1 Revert) ====================

@app.get("/api/skills")
def api_list_skills(
    workspace: str | None = None,
    category: str | None = None,
    enabled_only: bool = False,
    db: Session = Depends(get_db),
):
    items = list_skills(workspace=workspace, category=category, enabled_only=enabled_only)
    return [_enrich_skill(db, s) for s in items]


@app.get("/api/skills/{slug}")
def api_get_skill(slug: str, db: Session = Depends(get_db)):
    skill = get_skill(slug)
    if not skill:
        raise HTTPException(404, "Skill 不存在")
    return _enrich_skill(db, skill)


@app.post("/api/skills", status_code=201)
def api_create_skill(payload: SkillCreate, db: Session = Depends(get_db)):
    if get_skill(payload.slug):
        raise HTTPException(409, f"Skill 标识 {payload.slug} 已存在")
    try:
        created = save_skill(
            slug=payload.slug,
            title=payload.title,
            description=payload.description,
            body=payload.body,
            workspace=payload.workspace,
            category=payload.category,
            roles=payload.roles,
            enabled=payload.enabled,
            builtin=False,
            source_ref=payload.source_ref,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return _enrich_skill(db, created)


@app.post("/api/skills/import", status_code=201)
def api_import_skill(payload: SkillImport, db: Session = Depends(get_db)):
    try:
        created = import_skill_markdown(
            raw_markdown=payload.raw_markdown,
            override_slug=payload.slug,
            override_workspace=payload.workspace,
            override_category=payload.category,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return _enrich_skill(db, created)


@app.patch("/api/skills/{slug}")
def api_update_skill(slug: str, payload: SkillUpdate, db: Session = Depends(get_db)):
    existing = get_skill(slug)
    if not existing:
        raise HTTPException(404, "Skill 不存在")
    updates = payload.model_dump(exclude_unset=True)
    try:
        updated = save_skill(
            slug=existing["slug"],
            title=updates.get("title", existing["title"]),
            description=updates.get("description", existing["description"]),
            body=updates.get("body", existing["body"]),
            workspace=updates.get("workspace", existing["workspace"]),
            category=updates.get("category", existing["category"]),
            roles=updates.get("roles", existing["roles"]),
            enabled=updates.get("enabled", existing["enabled"]),
            builtin=existing["builtin"],
            source_ref=updates.get("source_ref", existing["source_ref"]),
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return _enrich_skill(db, updated)


@app.post("/api/skills/{slug}/revert")
def api_revert_skill(slug: str, db: Session = Depends(get_db)):
    try:
        restored = revert_skill(slug)
    except FileNotFoundError:
        raise HTTPException(404, "Skill 不存在")
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    return _enrich_skill(db, restored)


@app.delete("/api/skills/{slug}", status_code=204)
def api_delete_skill(slug: str, db: Session = Depends(get_db)):
    try:
        delete_skill(slug)
    except FileNotFoundError:
        raise HTTPException(404, "Skill 不存在")
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    rows = db.scalars(select(SkillExample).where(SkillExample.skill_slug == slug)).all()
    for row in rows:
        db.delete(row)
    db.commit()
    return Response(status_code=204)


@app.post("/api/skills/{slug}/examples", status_code=201)
def api_add_skill_example(slug: str, payload: SkillExampleCreate, db: Session = Depends(get_db)):
    skill = get_skill(slug)
    if not skill:
        raise HTTPException(404, "Skill 不存在")
    row = SkillExample(
        skill_slug=skill["slug"],
        title=payload.title.strip(),
        sample_text=payload.sample_text.strip(),
        note=payload.note.strip(),
        enabled=payload.enabled,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "skill_slug": row.skill_slug,
        "title": row.title,
        "sample_text": row.sample_text,
        "note": row.note,
        "enabled": row.enabled,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


@app.delete("/api/skills/{slug}/examples/{example_id}", status_code=204)
def api_delete_skill_example(slug: str, example_id: int, db: Session = Depends(get_db)):
    row = db.get(SkillExample, example_id)
    if not row or row.skill_slug != slug:
        raise HTTPException(404, "标杆范文不存在")
    db.delete(row)
    db.commit()
    return Response(status_code=204)


# ==================== Clinic Profile & To C Content Studio API (V3.0) ====================

@app.get("/api/clinic/profile")
def api_get_clinic_profile(db: Session = Depends(get_db)):
    return clinic_profile_dict(_get_or_create_clinic_profile(db))


@app.put("/api/clinic/profile")
def api_update_clinic_profile(payload: ClinicProfileUpdate, db: Session = Depends(get_db)):
    profile = _get_or_create_clinic_profile(db)
    for key, value in payload.model_dump().items():
        setattr(profile, key, value.strip() if isinstance(value, str) else value)
    db.commit()
    db.refresh(profile)
    return clinic_profile_dict(profile)


@app.post("/api/clinic/generate", status_code=201)
async def api_clinic_generate(payload: ClinicGenerateRequest, db: Session = Depends(get_db)):
    skill = get_skill(payload.skill_slug)
    if not skill or not skill["enabled"]:
        raise HTTPException(404, "所选 Skill 不存在或已停用")
    if skill["workspace"] == "tob":
        raise HTTPException(422, "该 Skill 属于 To B 行业内参，请在 To C 门诊工坊中选择患者向 Skill")
    profile = _get_or_create_clinic_profile(db)
    examples = _skill_examples_for(db, skill["slug"])
    try:
        result, ai_mode = await generate_clinic_content(
            skill=skill,
            clinic_profile=clinic_profile_dict(profile),
            speaker_role=payload.speaker_role,
            user_input=payload.user_input.strip(),
            extra_context=payload.extra_context.strip(),
            examples=examples,
        )
    except Exception as exc:
        raise HTTPException(502, f"门诊内容生成失败：{exc}")
    hard_report = scan_compliance(result["content"])
    draft = ClinicDraft(
        profile_id=profile.id,
        skill_slug=skill["slug"],
        speaker_role=payload.speaker_role if payload.speaker_role in SPEAKER_ROLE_GUIDES else "医生本人",
        scene_label=skill["title"],
        user_input=payload.user_input.strip(),
        extra_context=payload.extra_context.strip(),
        title=result["title"],
        content=result["content"],
        compliance_status=hard_report["status"],
        compliance_report_json=json.dumps(hard_report, ensure_ascii=False),
        ai_mode=ai_mode,
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return clinic_draft_dict(draft)


@app.get("/api/clinic/drafts")
def api_list_clinic_drafts(
    skill_slug: str | None = None,
    speaker_role: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = select(ClinicDraft).order_by(ClinicDraft.created_at.desc()).limit(limit)
    if skill_slug:
        query = query.where(ClinicDraft.skill_slug == skill_slug)
    if speaker_role:
        query = query.where(ClinicDraft.speaker_role == speaker_role)
    return [clinic_draft_dict(d) for d in db.scalars(query).all()]


@app.get("/api/clinic/drafts/{draft_id}")
def api_get_clinic_draft(draft_id: int, db: Session = Depends(get_db)):
    draft = db.get(ClinicDraft, draft_id)
    if not draft:
        raise HTTPException(404, "门诊文案不存在")
    return clinic_draft_dict(draft)


@app.patch("/api/clinic/drafts/{draft_id}")
def api_update_clinic_draft(draft_id: int, payload: ClinicDraftUpdate, db: Session = Depends(get_db)):
    draft = db.get(ClinicDraft, draft_id)
    if not draft:
        raise HTTPException(404, "门诊文案不存在")
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(draft, key, value)
    if "content" in updates:
        report = scan_compliance(draft.content)
        draft.compliance_status = report["status"]
        draft.compliance_report_json = json.dumps(report, ensure_ascii=False)
    db.commit()
    db.refresh(draft)
    return clinic_draft_dict(draft)


@app.delete("/api/clinic/drafts/{draft_id}", status_code=204)
def api_delete_clinic_draft(draft_id: int, db: Session = Depends(get_db)):
    draft = db.get(ClinicDraft, draft_id)
    if not draft:
        raise HTTPException(404, "门诊文案不存在")
    db.delete(draft)
    db.commit()
    return Response(status_code=204)


@app.post("/api/clinic/drafts/{draft_id}/actions/humanize")
async def api_humanize_clinic_draft(draft_id: int, payload: TextActionRequest | None = Body(default=None), db: Session = Depends(get_db)):
    draft = db.get(ClinicDraft, draft_id)
    if not draft:
        raise HTTPException(404, "门诊文案不存在")
    target_text = (payload.text if payload and payload.text is not None else draft.content) or ""
    examples = _skill_examples_for(db, "action_humanize")
    try:
        return await humanize_text(target_text, workspace="toc", examples=examples)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"去 AI 味精修失败：{exc}")


@app.post("/api/clinic/drafts/{draft_id}/actions/compliance")
async def api_compliance_clinic_draft(draft_id: int, payload: TextActionRequest | None = Body(default=None), db: Session = Depends(get_db)):
    draft = db.get(ClinicDraft, draft_id)
    if not draft:
        raise HTTPException(404, "门诊文案不存在")
    target_text = (payload.text if payload and payload.text is not None else draft.content) or ""
    report = await run_hybrid_compliance_check(target_text, workspace="toc")
    draft.compliance_status = report["status"]
    draft.compliance_report_json = json.dumps(report, ensure_ascii=False)
    db.commit()
    return report


# ==================== Jobs & Operations Report ====================

@app.post("/api/jobs/daily/run")
def run_daily_job():
    result = daily_content_job()
    return {"ok": result["status"] in {"成功", "部分完成", "跳过"}, **result}


@app.get("/api/jobs")
def list_jobs(db: Session = Depends(get_db)):
    return [{"id": j.id, "job_name": j.job_name, "status": j.status, "details": j.details, "started_at": j.started_at.isoformat() if j.started_at else "", "finished_at": j.finished_at.isoformat() if j.finished_at else ""} for j in db.scalars(select(JobRun).order_by(JobRun.started_at.desc()).limit(20)).all()]


@app.get("/api/reports/operations")
def operations_report(db: Session = Depends(get_db)):
    articles = db.scalars(select(Article)).all()
    topics_total = db.scalar(select(func.count(Topic.id))) or 0
    clinic_drafts_total = db.scalar(select(func.count(ClinicDraft.id))) or 0
    pending = sum(a.status == "待审核" for a in articles)
    needs_rev = sum(a.status == "需修改" for a in articles)
    approved = sum(a.status == "已批准" for a in articles)
    unchecked = sum(a.fact_check_status != "已核实" for a in articles)
    research_runs = db.scalars(select(ResearchRun)).all()
    settings_ = get_settings()
    current_month_credits = _monthly_credits(db)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "topics_total": topics_total,
        "articles_total": len(articles),
        "clinic_drafts_total": clinic_drafts_total,
        "pending_review": pending,
        "needs_revision": needs_rev,
        "approved": approved,
        "fact_check_incomplete": unchecked,
        "research_runs": len(research_runs),
        "research_cards": db.scalar(select(func.count(ResearchCard.id))) or 0,
        "search_credits_used": current_month_credits,
        "search_credit_limit": settings_.search_monthly_credit_limit,
        "ai_modes": {"mock": sum(a.ai_mode == "mock" for a in articles), "configured_model": sum(a.ai_mode != "mock" for a in articles)},
        "recommendations": [
            f"当前有 {needs_rev} 篇被打回的「需修改」文章，建议打开后点击「按意见一键 AI 返修」形成闭环。" if needs_rev else "当前没有积压的退回文章，审稿流转健康。",
            "优先处理待审核文章，并在批准前把事实核查更新为“已核实”。" if pending else "目前没有待审核文章；补充高质量选题并运行每日研究任务。",
            "将满意的定稿提炼进「主编偏好档案」或设为「标杆范文」，让模型越来越懂口腔行业与你的笔法。",
        ],
    }


# ==================== V3.2.0 Second-Hand Equipment Catalog API ====================

def equipment_catalog_dict(row: EquipmentCatalog) -> dict:
    try:
        raw_items = json.loads(row.items_json or "[]")
        if not isinstance(raw_items, list):
            raw_items = []
    except Exception:
        raw_items = []
    items = [normalize_equipment_item(it, idx + 1) for idx, it in enumerate(raw_items) if isinstance(it, dict)]
    return {
        "id": row.id,
        "title": row.title,
        "intro": row.intro,
        "layout_theme": normalize_theme(row.layout_theme),
        "show_summary_table": bool(row.show_summary_table),
        "group_by_category": bool(row.group_by_category),
        "trust_bar": row.trust_bar or DEFAULT_TRUST_BAR,
        "contact_text": row.contact_text or DEFAULT_CONTACT_TEXT,
        "qr_image_url": row.qr_image_url or "",
        "items": items,
        "items_count": len(items),
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }


@app.post("/api/equipment/images/paste", status_code=201)
def api_paste_equipment_image(payload: EquipmentImagePasteRequest):
    try:
        return save_pasted_image(payload.data_url)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get("/api/equipment/images/{filename}")
def api_get_equipment_image(filename: str):
    try:
        target = resolve_equipment_image_path(filename)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except FileNotFoundError:
        raise HTTPException(404, "图片不存在")
    ext = target.suffix.lower().lstrip(".")
    media = "image/jpeg" if ext in {"jpg", "jpeg"} else f"image/{ext}"
    return FileResponse(target, media_type=media)


@app.get("/api/equipment/catalogs")
def api_list_equipment_catalogs(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    rows = db.scalars(select(EquipmentCatalog).order_by(EquipmentCatalog.updated_at.desc(), EquipmentCatalog.id.desc()).limit(limit)).all()
    return [equipment_catalog_dict(r) for r in rows]


@app.post("/api/equipment/catalogs", status_code=201)
def api_create_equipment_catalog(payload: EquipmentCatalogCreate, db: Session = Depends(get_db)):
    norm_items = [normalize_equipment_item(it.model_dump(), idx + 1) for idx, it in enumerate(payload.items)]
    row = EquipmentCatalog(
        title=(payload.title or "").strip() or f"二手设备合集 · {datetime.now().strftime('%m月%d日')}",
        intro=(payload.intro or "").strip(),
        layout_theme=normalize_theme(payload.layout_theme),
        show_summary_table=payload.show_summary_table,
        group_by_category=payload.group_by_category,
        trust_bar=(payload.trust_bar or DEFAULT_TRUST_BAR).strip(),
        contact_text=(payload.contact_text or DEFAULT_CONTACT_TEXT).strip(),
        qr_image_url=(payload.qr_image_url or "").strip(),
        items_json=json.dumps(norm_items, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return equipment_catalog_dict(row)


@app.get("/api/equipment/catalogs/{catalog_id}")
def api_get_equipment_catalog(catalog_id: int, db: Session = Depends(get_db)):
    row = db.get(EquipmentCatalog, catalog_id)
    if not row:
        raise HTTPException(404, "二手设备合集不存在")
    return equipment_catalog_dict(row)


@app.patch("/api/equipment/catalogs/{catalog_id}")
def api_update_equipment_catalog(catalog_id: int, payload: EquipmentCatalogUpdate, db: Session = Depends(get_db)):
    row = db.get(EquipmentCatalog, catalog_id)
    if not row:
        raise HTTPException(404, "二手设备合集不存在")
    updates = payload.model_dump(exclude_unset=True)
    if "items" in updates and updates["items"] is not None:
        norm_items = [normalize_equipment_item(it, idx + 1) for idx, it in enumerate(updates.pop("items"))]
        row.items_json = json.dumps(norm_items, ensure_ascii=False)
    if "layout_theme" in updates and updates["layout_theme"] is not None:
        updates["layout_theme"] = normalize_theme(updates["layout_theme"])
    for key, value in updates.items():
        if isinstance(value, str):
            setattr(row, key, value.strip())
        elif value is not None:
            setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return equipment_catalog_dict(row)


@app.delete("/api/equipment/catalogs/{catalog_id}", status_code=204)
def api_delete_equipment_catalog(catalog_id: int, db: Session = Depends(get_db)):
    row = db.get(EquipmentCatalog, catalog_id)
    if not row:
        raise HTTPException(404, "二手设备合集不存在")
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@app.post("/api/equipment/polish")
async def api_polish_equipment_catalog(payload: EquipmentPolishRequest):
    raw_items = [it.model_dump() for it in payload.items]
    return await polish_equipment_catalog(payload.title, payload.intro, raw_items)


@app.post("/api/equipment/preview")
def api_preview_equipment_catalog(payload: EquipmentPreviewRequest):
    theme_id = normalize_theme(payload.layout_theme)
    raw_items = [it.model_dump() for it in payload.items]
    fragment_html = render_equipment_wechat_fragment(
        title=payload.title,
        intro=payload.intro,
        items=raw_items,
        theme_id=theme_id,
        show_summary_table=payload.show_summary_table,
        group_by_category=payload.group_by_category,
        trust_bar=payload.trust_bar,
        contact_text=payload.contact_text,
        qr_image_url=payload.qr_image_url,
        embed_images=False,
    )
    copy_html = (
        render_equipment_wechat_fragment(
            title=payload.title,
            intro=payload.intro,
            items=raw_items,
            theme_id=theme_id,
            show_summary_table=payload.show_summary_table,
            group_by_category=payload.group_by_category,
            trust_bar=payload.trust_bar,
            contact_text=payload.contact_text,
            qr_image_url=payload.qr_image_url,
            embed_images=True,
        )
        if payload.include_copy_html
        else ""
    )
    return {
        "theme": theme_id,
        "fragment_html": fragment_html,
        "copy_html": copy_html,
        "preset_products": PRESET_PRODUCTS,
        "statuses": EQUIPMENT_STATUSES,
    }


@app.get("/api/equipment/catalogs/{catalog_id}/export.html", response_class=HTMLResponse)
def api_export_equipment_catalog_html(catalog_id: int, theme: str | None = None, db: Session = Depends(get_db)):
    row = db.get(EquipmentCatalog, catalog_id)
    if not row:
        raise HTTPException(404, "二手设备合集不存在")
    data = equipment_catalog_dict(row)
    theme_id = normalize_theme(theme or data["layout_theme"])
    html = render_equipment_wechat_document(
        title=data["title"],
        intro=data["intro"],
        items=data["items"],
        theme_id=theme_id,
        show_summary_table=data["show_summary_table"],
        group_by_category=data["group_by_category"],
        trust_bar=data["trust_bar"],
        contact_text=data["contact_text"],
        qr_image_url=data["qr_image_url"],
    )
    return HTMLResponse(
        html,
        headers={"Content-Disposition": f'attachment; filename="equipment-catalog-{catalog_id}-{theme_id}.html"'},
    )
