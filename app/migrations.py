from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def migrate_database(engine: Engine) -> None:
    """Apply small, additive SQLite migrations without replacing existing data."""
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"))
        if inspect(conn).has_table("articles"):
            columns = {column["name"] for column in inspect(conn).get_columns("articles")}
            if "research_card_id" not in columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN research_card_id INTEGER REFERENCES research_cards(id)"))
            if "research_mode" not in columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN research_mode VARCHAR(32) NOT NULL DEFAULT 'manual'"))
            if "generation_origin" not in columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN generation_origin VARCHAR(32) NOT NULL DEFAULT 'manual'"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_articles_research_card_id ON articles(research_card_id)"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (1)"))
        if inspect(conn).has_table("research_results"):
            result_columns = {column["name"] for column in inspect(conn).get_columns("research_results")}
            if "relevance_score" not in result_columns:
                conn.execute(text("ALTER TABLE research_results ADD COLUMN relevance_score FLOAT NOT NULL DEFAULT 0"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (2)"))
        if inspect(conn).has_table("research_runs"):
            run_columns = {column["name"] for column in inspect(conn).get_columns("research_runs")}
            if "queries_json" not in run_columns:
                conn.execute(text("ALTER TABLE research_runs ADD COLUMN queries_json TEXT NOT NULL DEFAULT '[]'"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (3)"))
        if inspect(conn).has_table("research_results"):
            result_columns = {column["name"] for column in inspect(conn).get_columns("research_results")}
            if "source_scope" not in result_columns:
                conn.execute(text("ALTER TABLE research_results ADD COLUMN source_scope VARCHAR(32) NOT NULL DEFAULT 'benchmark'"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (4)"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (5)"))
        if inspect(conn).has_table("articles"):
            article_columns = {column["name"] for column in inspect(conn).get_columns("articles")}
            if "title_candidates_json" not in article_columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN title_candidates_json TEXT NOT NULL DEFAULT '[]'"))
            if "writing_style" not in article_columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN writing_style VARCHAR(32) NOT NULL DEFAULT 'industry_deep'"))
            if "layout_theme" not in article_columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN layout_theme VARCHAR(32) NOT NULL DEFAULT 'dental_teal'"))
            if "wechat_media_id" not in article_columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN wechat_media_id VARCHAR(200) NOT NULL DEFAULT ''"))
            if "wechat_push_status" not in article_columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN wechat_push_status VARCHAR(32) NOT NULL DEFAULT '未推送'"))
            if "wechat_pushed_at" not in article_columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN wechat_pushed_at DATETIME"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (6)"))
        # V3.0 additive tables
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS clinic_profiles (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(200) NOT NULL DEFAULT '我的口腔门诊',
                    city VARCHAR(120) NOT NULL DEFAULT '',
                    specialties TEXT NOT NULL DEFAULT '',
                    advantages TEXT NOT NULL DEFAULT '',
                    doctor_personas TEXT NOT NULL DEFAULT '',
                    tone_notes TEXT NOT NULL DEFAULT '',
                    is_default BOOLEAN NOT NULL DEFAULT 1,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS clinic_drafts (
                    id INTEGER PRIMARY KEY,
                    profile_id INTEGER REFERENCES clinic_profiles(id) ON DELETE SET NULL,
                    skill_slug VARCHAR(64) NOT NULL,
                    speaker_role VARCHAR(32) NOT NULL DEFAULT '医生本人',
                    scene_label VARCHAR(80) NOT NULL DEFAULT '',
                    user_input TEXT NOT NULL DEFAULT '',
                    extra_context TEXT NOT NULL DEFAULT '',
                    title VARCHAR(300) NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    compliance_status VARCHAR(32) NOT NULL DEFAULT '未检查',
                    compliance_report_json TEXT NOT NULL DEFAULT '{}',
                    ai_mode VARCHAR(32) NOT NULL DEFAULT 'mock',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS skill_examples (
                    id INTEGER PRIMARY KEY,
                    skill_slug VARCHAR(64) NOT NULL,
                    title VARCHAR(200) NOT NULL,
                    sample_text TEXT NOT NULL,
                    note VARCHAR(300) NOT NULL DEFAULT '',
                    enabled BOOLEAN NOT NULL DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_clinic_drafts_skill_slug ON clinic_drafts(skill_slug)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_skill_examples_skill_slug ON skill_examples(skill_slug)"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (7)"))
        # V3.1 additive tables (ArticleRevision, EditorialProfile, KnowledgeItem)
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS article_revisions (
                    id INTEGER PRIMARY KEY,
                    article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
                    version_no INTEGER NOT NULL DEFAULT 1,
                    title VARCHAR(300) NOT NULL DEFAULT '',
                    digest TEXT NOT NULL DEFAULT '',
                    markdown TEXT NOT NULL DEFAULT '',
                    change_reason VARCHAR(120) NOT NULL DEFAULT '初稿存档',
                    review_note_ref TEXT NOT NULL DEFAULT '',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS editorial_profiles (
                    id INTEGER PRIMARY KEY,
                    editor_name VARCHAR(120) NOT NULL DEFAULT '牙科经营者内参主编',
                    focus_lens TEXT NOT NULL DEFAULT '',
                    preferred_tone TEXT NOT NULL DEFAULT '',
                    banned_phrases TEXT NOT NULL DEFAULT '',
                    evidence_standard TEXT NOT NULL DEFAULT '',
                    learned_rules TEXT NOT NULL DEFAULT '',
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS knowledge_items (
                    id INTEGER PRIMARY KEY,
                    title VARCHAR(200) NOT NULL,
                    category VARCHAR(60) NOT NULL DEFAULT '经营口径',
                    keywords VARCHAR(300) NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    source_note VARCHAR(200) NOT NULL DEFAULT '',
                    enabled BOOLEAN NOT NULL DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_article_revisions_article_id ON article_revisions(article_id)"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (8)"))
        # V3.2.0 additive table (EquipmentCatalog)
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS equipment_catalogs (
                    id INTEGER PRIMARY KEY,
                    title VARCHAR(300) NOT NULL DEFAULT '二手设备合集',
                    intro TEXT NOT NULL DEFAULT '',
                    layout_theme VARCHAR(32) NOT NULL DEFAULT 'dental_teal',
                    show_summary_table BOOLEAN NOT NULL DEFAULT 1,
                    group_by_category BOOLEAN NOT NULL DEFAULT 1,
                    trust_bar VARCHAR(300) NOT NULL DEFAULT '一手源头实拍 | 支持工程师远程验机 | 全国物流与移机对接',
                    contact_text TEXT NOT NULL DEFAULT '',
                    qr_image_url VARCHAR(300) NOT NULL DEFAULT '',
                    items_json TEXT NOT NULL DEFAULT '[]',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (9)"))
        # V3.3 runtime config table (system settings page)
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS app_settings (
                    key VARCHAR(100) PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (10)"))
        # V3.3 layout flavor: 版式骨架独立于配色主题（'' = 跟随主题默认）
        if inspect(conn).has_table("articles"):
            article_columns = {column["name"] for column in inspect(conn).get_columns("articles")}
            if "layout_flavor" not in article_columns:
                conn.execute(text("ALTER TABLE articles ADD COLUMN layout_flavor VARCHAR(16) NOT NULL DEFAULT ''"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (11)"))
        # P0 发布链体检：朱雀 AI 味检测 + 质量四维评分的留档表
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS article_audits (
                    id INTEGER PRIMARY KEY,
                    article_id INTEGER NOT NULL,
                    kind VARCHAR(20) NOT NULL DEFAULT 'zhuque',
                    mode VARCHAR(30) NOT NULL DEFAULT 'mock',
                    verdict VARCHAR(20) NOT NULL DEFAULT '通过',
                    max_conf FLOAT NOT NULL DEFAULT 0,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_article_audits_article ON article_audits(article_id)"))
        # P1 爆款雷达：对标采集库
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS viral_articles (
                    id INTEGER PRIMARY KEY,
                    title VARCHAR(300) NOT NULL,
                    url VARCHAR(500) NOT NULL DEFAULT '',
                    canonical_url VARCHAR(500) NOT NULL DEFAULT '',
                    publisher VARCHAR(120) NOT NULL DEFAULT '',
                    published_at VARCHAR(40) NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    is_mock BOOLEAN NOT NULL DEFAULT 0,
                    status VARCHAR(20) NOT NULL DEFAULT '待分析',
                    analysis_json TEXT NOT NULL DEFAULT '',
                    topic_id INTEGER,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )"""
            )
        )
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_viral_canonical ON viral_articles(canonical_url)"))
        conn.execute(text("INSERT OR IGNORE INTO schema_migrations(version) VALUES (12)"))
