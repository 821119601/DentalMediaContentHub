from pydantic import BaseModel, Field


class TopicCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    category: str = "诊所经营管理"
    angle: str = ""
    audience: str = "口腔诊所老板和管理者"
    score: int = Field(default=70, ge=0, le=100)


class ArticleGenerate(BaseModel):
    topic_id: int
    writing_style: str | None = None


class CardGenerateRequest(BaseModel):
    writing_style: str | None = None


class ArticleUpdate(BaseModel):
    title: str | None = None
    digest: str | None = None
    markdown: str | None = None
    layout_theme: str | None = None
    layout_flavor: str | None = None
    writing_style: str | None = None


class WeChatDraftPushRequest(BaseModel):
    theme: str | None = None
    thumb_media_id: str | None = None
    author: str | None = None


class SourceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    url: str = ""
    publisher: str = ""
    published_at: str = ""
    note: str = ""
    verification_status: str = "待核实"


class ReviewCreate(BaseModel):
    action: str
    note: str = ""
    reviewer: str = "运营者"


class FactCheckUpdate(BaseModel):
    status: str


class ResearchRunCreate(BaseModel):
    mode: str | None = None


class ResearchResultUpdate(BaseModel):
    result_status: str
    note: str = ""


class ManualResearchSource(BaseModel):
    title: str = Field(min_length=2, max_length=500)
    url: str = Field(min_length=8, max_length=1500)
    publisher: str = Field(min_length=1, max_length=200)
    published_at: str = ""
    summary: str = Field(default="", max_length=1800)
    note: str = "运营者手动补充"
    source_scope: str = Field(default="web", pattern="^(benchmark|web)$")


class SourceRegistryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    platform: str = "行业媒体"
    domains: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    official_url: str = ""
    enabled: bool = True


class SourceRegistryUpdate(BaseModel):
    enabled: bool | None = None
    domains: list[str] | None = None
    aliases: list[str] | None = None


# === V3.0 Skills / Clinic Profile / To C Studio / Post-processing ===

class SkillCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=48)
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=240)
    workspace: str = Field(default="toc", pattern="^(tob|toc|shared)$")
    category: str = Field(default="create", pattern="^(create|action)$")
    roles: list[str] = Field(default_factory=list)
    body: str = Field(min_length=10)
    enabled: bool = True
    source_ref: str = ""


class SkillUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    workspace: str | None = None
    category: str | None = None
    roles: list[str] | None = None
    body: str | None = None
    enabled: bool | None = None
    source_ref: str | None = None


class SkillImport(BaseModel):
    raw_markdown: str = Field(min_length=10)
    slug: str | None = None
    workspace: str | None = None
    category: str | None = None


class SkillExampleCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    sample_text: str = Field(min_length=20, max_length=6000)
    note: str = Field(default="", max_length=300)
    enabled: bool = True


class ClinicProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    city: str = Field(default="", max_length=120)
    specialties: str = Field(default="", max_length=1000)
    advantages: str = Field(default="", max_length=1500)
    doctor_personas: str = Field(default="", max_length=1000)
    tone_notes: str = Field(default="", max_length=1000)


class ClinicGenerateRequest(BaseModel):
    skill_slug: str = Field(min_length=2, max_length=64)
    speaker_role: str = Field(default="医生本人", max_length=32)
    user_input: str = Field(min_length=2, max_length=3000)
    extra_context: str = Field(default="", max_length=1500)


class ClinicDraftUpdate(BaseModel):
    title: str | None = None
    content: str | None = None
    speaker_role: str | None = None


class TextActionRequest(BaseModel):
    text: str | None = None
    skill_slug: str | None = None


# === V3.1 Editorial Profile / Knowledge Base / Revision Loop / Visuals ===

class EditorialProfileUpdate(BaseModel):
    editor_name: str = Field(min_length=1, max_length=120)
    focus_lens: str = Field(default="", max_length=1500)
    preferred_tone: str = Field(default="", max_length=1500)
    banned_phrases: str = Field(default="", max_length=1000)
    evidence_standard: str = Field(default="", max_length=1500)
    learned_rules: str = Field(default="", max_length=2500)


class KnowledgeItemCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    category: str = Field(default="经营口径", max_length=60)
    keywords: str = Field(default="", max_length=300)
    content: str = Field(min_length=10, max_length=3000)
    source_note: str = Field(default="", max_length=200)
    enabled: bool = True


class KnowledgeItemUpdate(BaseModel):
    title: str | None = None
    category: str | None = None
    keywords: str | None = None
    content: str | None = None
    source_note: str | None = None
    enabled: bool | None = None


class ArticleReviseRequest(BaseModel):
    feedback: str = Field(default="", max_length=2000)
    apply: bool = False


class VisualAICoverRequest(BaseModel):
    custom_prompt: str = Field(default="", max_length=1200)
    theme: str | None = None


# === V3.2.0 Second-Hand Equipment Catalog ===

class EquipmentImagePasteRequest(BaseModel):
    data_url: str = Field(min_length=20)


class EquipmentItemSchema(BaseModel):
    code: str = Field(default="", max_length=24)
    product: str = Field(default="口腔设备", max_length=80)
    brand: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=80)
    year_condition: str = Field(default="", max_length=80)
    status: str = Field(default="现货直出", max_length=30)
    fuzzy_price: str = Field(default="私信询底价", max_length=60)
    comment: str = Field(default="", max_length=400)
    image_url: str = Field(default="", max_length=300)


class EquipmentCatalogCreate(BaseModel):
    title: str = Field(default="", max_length=300)
    intro: str = Field(default="", max_length=2000)
    layout_theme: str = Field(default="dental_teal", max_length=32)
    show_summary_table: bool = True
    group_by_category: bool = True
    trust_bar: str = Field(default="一手源头实拍 | 支持工程师远程验机 | 全国物流与移机对接", max_length=300)
    contact_text: str = Field(default="", max_length=1000)
    qr_image_url: str = Field(default="", max_length=300)
    items: list[EquipmentItemSchema] = Field(default_factory=list)


class EquipmentCatalogUpdate(BaseModel):
    title: str | None = None
    intro: str | None = None
    layout_theme: str | None = None
    show_summary_table: bool | None = None
    group_by_category: bool | None = None
    trust_bar: str | None = None
    contact_text: str | None = None
    qr_image_url: str | None = None
    items: list[EquipmentItemSchema] | None = None


class EquipmentPolishRequest(BaseModel):
    title: str = Field(default="", max_length=300)
    intro: str = Field(default="", max_length=2000)
    items: list[EquipmentItemSchema] = Field(default_factory=list)


class EquipmentPreviewRequest(BaseModel):
    title: str = Field(default="", max_length=300)
    intro: str = Field(default="", max_length=2000)
    layout_theme: str = Field(default="dental_teal", max_length=32)
    show_summary_table: bool = True
    group_by_category: bool = True
    trust_bar: str = Field(default="一手源头实拍 | 支持工程师远程验机 | 全国物流与移机对接", max_length=300)
    contact_text: str = Field(default="", max_length=1000)
    qr_image_url: str = Field(default="", max_length=300)
    items: list[EquipmentItemSchema] = Field(default_factory=list)
    include_copy_html: bool = True
