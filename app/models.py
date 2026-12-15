from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Table, Column, Index, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base

research_card_results = Table(
    "research_card_results",
    Base.metadata,
    Column("research_card_id", ForeignKey("research_cards.id", ondelete="CASCADE"), primary_key=True),
    Column("research_result_id", ForeignKey("research_results.id", ondelete="CASCADE"), primary_key=True),
)


def now_utc():
    return datetime.now(timezone.utc)


class Topic(Base):
    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="诊所经营管理")
    angle: Mapped[str] = mapped_column(Text, default="")
    audience: Mapped[str] = mapped_column(String(160), default="口腔诊所老板和管理者")
    score: Mapped[int] = mapped_column(Integer, default=70)
    status: Mapped[str] = mapped_column(String(32), default="待选择")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    article: Mapped["Article | None"] = relationship(back_populates="topic", uselist=False)


class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id"), unique=True)
    research_card_id: Mapped[int | None] = mapped_column(ForeignKey("research_cards.id"), unique=True, nullable=True)
    research_mode: Mapped[str] = mapped_column(String(32), default="manual")
    generation_origin: Mapped[str] = mapped_column(String(32), default="manual")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    title_candidates_json: Mapped[str] = mapped_column(Text, default="[]")
    writing_style: Mapped[str] = mapped_column(String(32), default="industry_deep")
    layout_theme: Mapped[str] = mapped_column(String(32), default="dental_teal")
    layout_flavor: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    digest: Mapped[str] = mapped_column(Text, default="")
    markdown: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="待审核")
    fact_check_status: Mapped[str] = mapped_column(String(32), default="待核查")
    review_note: Mapped[str] = mapped_column(Text, default="")
    ai_mode: Mapped[str] = mapped_column(String(32), default="mock")
    wechat_media_id: Mapped[str] = mapped_column(String(200), default="")
    wechat_push_status: Mapped[str] = mapped_column(String(32), default="未推送")
    wechat_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    topic: Mapped[Topic | None] = relationship(back_populates="article")
    sources: Mapped[list["Source"]] = relationship(back_populates="article", cascade="all, delete-orphan")
    reviews: Mapped[list["Review"]] = relationship(back_populates="article", cascade="all, delete-orphan")
    revisions: Mapped[list["ArticleRevision"]] = relationship(back_populates="article", cascade="all, delete-orphan")


class ArticleRevision(Base):
    __tablename__ = "article_revisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(300), default="")
    digest: Mapped[str] = mapped_column(Text, default="")
    markdown: Mapped[str] = mapped_column(Text, default="")
    change_reason: Mapped[str] = mapped_column(String(120), default="初稿存档")
    review_note_ref: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    article: Mapped[Article] = relationship(back_populates="revisions")


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    url: Mapped[str] = mapped_column(String(1000), default="")
    publisher: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[str] = mapped_column(String(80), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(32), default="待核实")
    article: Mapped[Article] = relationship(back_populates="sources")


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="")
    reviewer: Mapped[str] = mapped_column(String(100), default="运营者")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    article: Mapped[Article] = relationship(back_populates="reviews")


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SourceRegistry(Base):
    __tablename__ = "source_registry"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(40), default="行业媒体")
    domains_json: Mapped[str] = mapped_column(Text, default="[]")
    aliases_json: Mapped[str] = mapped_column(Text, default="[]")
    official_url: Mapped[str] = mapped_column(String(1000), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ResearchRun(Base):
    __tablename__ = "research_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(40), default="mock")
    trigger_type: Mapped[str] = mapped_column(String(32), default="manual")
    status: Mapped[str] = mapped_column(String(32), default="queued")
    query_count: Mapped[int] = mapped_column(Integer, default=0)
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    credits_used: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[str] = mapped_column(Text, default="")
    queries_json: Mapped[str] = mapped_column(Text, default="[]")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cards: Mapped[list["ResearchCard"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    results: Mapped[list["ResearchResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    __table_args__ = (Index("ix_research_runs_started_at", "started_at"),)


class ResearchResult(Base):
    __tablename__ = "research_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("research_runs.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    url: Mapped[str] = mapped_column(String(1500), default="")
    canonical_url: Mapped[str] = mapped_column(String(1500), default="", index=True)
    publisher: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[str] = mapped_column(String(80), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    relevance_score: Mapped[float] = mapped_column(Float, default=0)
    query: Mapped[str] = mapped_column(String(500), default="")
    source_scope: Mapped[str] = mapped_column(String(32), default="benchmark")
    result_status: Mapped[str] = mapped_column(String(32), default="相关")
    note: Mapped[str] = mapped_column(Text, default="")
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    run: Mapped[ResearchRun | None] = relationship(back_populates="results")
    cards: Mapped[list["ResearchCard"]] = relationship(secondary=research_card_results, back_populates="results")


class ResearchCard(Base):
    __tablename__ = "research_cards"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), unique=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("research_runs.id"), index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    why_now: Mapped[str] = mapped_column(Text, default="")
    peer_coverage: Mapped[str] = mapped_column(Text, default="")
    gap_angle: Mapped[str] = mapped_column(Text, default="")
    original_value: Mapped[str] = mapped_column(Text, default="")
    fact_check_notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="待选择")
    score: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    topic: Mapped[Topic] = relationship()
    run: Mapped[ResearchRun] = relationship(back_populates="cards")
    results: Mapped[list[ResearchResult]] = relationship(secondary=research_card_results, back_populates="cards")


class ClinicProfile(Base):
    __tablename__ = "clinic_profiles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="我的口腔门诊")
    city: Mapped[str] = mapped_column(String(120), default="")
    specialties: Mapped[str] = mapped_column(Text, default="")
    advantages: Mapped[str] = mapped_column(Text, default="")
    doctor_personas: Mapped[str] = mapped_column(Text, default="")
    tone_notes: Mapped[str] = mapped_column(Text, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ClinicDraft(Base):
    __tablename__ = "clinic_drafts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("clinic_profiles.id", ondelete="SET NULL"), nullable=True)
    skill_slug: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    speaker_role: Mapped[str] = mapped_column(String(32), default="医生本人")
    scene_label: Mapped[str] = mapped_column(String(80), default="")
    user_input: Mapped[str] = mapped_column(Text, default="")
    extra_context: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(String(300), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    compliance_status: Mapped[str] = mapped_column(String(32), default="未检查")
    compliance_report_json: Mapped[str] = mapped_column(Text, default="{}")
    ai_mode: Mapped[str] = mapped_column(String(32), default="mock")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class SkillExample(Base):
    __tablename__ = "skill_examples"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    skill_slug: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    sample_text: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str] = mapped_column(String(300), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class EditorialProfile(Base):
    __tablename__ = "editorial_profiles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    editor_name: Mapped[str] = mapped_column(String(120), default="牙科经营者内参主编")
    focus_lens: Mapped[str] = mapped_column(Text, default="")
    preferred_tone: Mapped[str] = mapped_column(Text, default="")
    banned_phrases: Mapped[str] = mapped_column(Text, default="")
    evidence_standard: Mapped[str] = mapped_column(Text, default="")
    learned_rules: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class KnowledgeItem(Base):
    __tablename__ = "knowledge_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="经营口径")
    keywords: Mapped[str] = mapped_column(String(300), default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_note: Mapped[str] = mapped_column(String(200), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AppSetting(Base):
    """运行时可编辑配置（配置页保存），优先级高于 .env。"""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class EquipmentCatalog(Base):
    __tablename__ = "equipment_catalogs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300), default="二手设备合集")
    intro: Mapped[str] = mapped_column(Text, default="")
    layout_theme: Mapped[str] = mapped_column(String(32), default="dental_teal")
    show_summary_table: Mapped[bool] = mapped_column(Boolean, default=True)
    group_by_category: Mapped[bool] = mapped_column(Boolean, default=True)
    trust_bar: Mapped[str] = mapped_column(String(300), default="一手源头实拍 | 支持工程师远程验机 | 全国物流与移机对接")
    contact_text: Mapped[str] = mapped_column(Text, default="添加企微发编号（如 YY-01）看高清验机视频 ｜ 全国设备报修移机 ｜ 高价收倒闭/升级诊所设备·免费估残值·原店代清")
    qr_image_url: Mapped[str] = mapped_column(String(300), default="")
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ArticleAudit(Base):
    """文章发布链体检记录：kind = zhuque（AI 味）| quality（质量四维）。"""

    __tablename__ = "article_audits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="zhuque")  # zhuque | quality
    mode: Mapped[str] = mapped_column(String(30), default="mock")  # mock | 模型名/official
    verdict: Mapped[str] = mapped_column(String(20), default="通过")  # 通过 | 需改写 | 需打磨
    max_conf: Mapped[float] = mapped_column(Float, default=0.0)  # 朱雀：最高片段 AIGC 值；质量：最低分
    payload_json: Mapped[str] = mapped_column(Text, default="{}")  # 完整报告（分段/评分/问题）
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ViralArticle(Base):
    """爆款雷达采集的对标文章：监控来源新文 + 热度分析 + 转选题/仿写骨架。"""

    __tablename__ = "viral_articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    url: Mapped[str] = mapped_column(String(500), default="")
    canonical_url: Mapped[str] = mapped_column(String(500), default="", index=True)
    publisher: Mapped[str] = mapped_column(String(120), default="")
    published_at: Mapped[str] = mapped_column(String(40), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="待分析")  # 待分析 | 已分析 | 已转选题
    analysis_json: Mapped[str] = mapped_column(Text, default="")  # AI 流量规律/结构分析
    topic_id: Mapped[int] = mapped_column(Integer, nullable=True)  # 转出的选题
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
