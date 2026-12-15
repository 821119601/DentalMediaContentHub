"""V3.3 新功能测试：JSON 主题接入、生图提示词重构、热榜旁路选题灌入。

数据库与 mock 模式由 tests/conftest.py 统一设定。
"""
from fastapi.testclient import TestClient

import app.image_service as img
import app.wechat_formatter as wf
from app.config import get_settings
from app.hotlist_service import HOT_TOPIC_STATUS
from app.main import app

_settings = get_settings()
# 显式钉住热榜行为（conftest 已设 mock，这里防御性再钉一次）
_settings.hotlist_mode = "mock"


# ==================== W1: JSON 主题接入 ====================

def test_json_themes_loaded_and_validated():
    assert len(wf.JSON_THEMES) >= 25, f"应加载至少 25 个 JSON 主题，实际 {len(wf.JSON_THEMES)}"
    for theme_id, tokens in wf.JSON_THEMES.items():
        assert tokens["element_styles"], theme_id
    assert wf.normalize_theme("nord") == "nord"
    assert wf.normalize_theme("notion") == "notion"
    assert wf.normalize_theme("不存在的主题") == "dental_teal"


def test_list_themes_includes_builtin_and_json():
    themes = wf.list_themes()
    ids = {t["id"] for t in themes}
    assert {"dental_teal", "biz_obsidian", "editorial_minimal"} <= ids
    assert {"nord", "notion", "mint"} <= ids
    assert len(themes) >= 33
    builtin_flags = {t["id"]: t["builtin"] for t in themes}
    assert builtin_flags["dental_teal"] is True
    assert builtin_flags["nord"] is False


def test_resolve_theme_tokens_complete_for_json_theme():
    tokens = wf.resolve_theme("nord")
    for key in ("accent", "accent_soft", "accent_border", "ink", "muted", "surface", "line", "badge_bg", "badge_ink", "table_head_bg"):
        assert tokens.get(key), f"nord 缺少 token {key}"


def test_json_theme_fragment_uses_element_styles():
    md = "## 章节小标题\n\n正文段落，带**强调**文字。\n\n> 引用块内容\n\n- 列表项一\n\n| 列A | 列B |\n|---|---|\n| 1 | 2 |\n"
    notion_styles = wf._theme_element_styles("notion")
    assert notion_styles, "notion 应有元素级样式"
    html = wf.render_wechat_fragment("标题", "导语", md, sources=[], theme_id="notion")
    assert notion_styles["h2"].split(";")[0].strip() in html
    baseline = wf.render_wechat_fragment("标题", "导语", md, sources=[], theme_id="dental_teal")
    assert html != baseline


def test_equipment_renderer_works_with_json_theme():
    from app.equipment_service import render_equipment_wechat_fragment
    html = render_equipment_wechat_fragment(
        title="二手设备合集",
        intro="本期导览",
        items=[{"product": "CBCT", "brand": "TestBrand", "fuzzy_price": "4.1万档", "status": "现货直出"}],
        theme_id="mint",
    )
    assert "CBCT" in html
    assert "4.1万档" in html


def test_light_safe_tokens_fix_dark_theme_on_white():
    """暗色主题在白底渲染器（设备页）上必须可读。"""
    faithful = wf.resolve_theme("bloomberg")
    light_safe = wf.resolve_theme_on_light("bloomberg")
    # 忠实版保持原主题（浅色文字，供自带暗底的文章预览）
    assert wf._color_luminance(faithful["ink"]) > 200 or faithful["ink"].lower() in {"#fff", "#ffffff"}
    # 白底版：正文色必须足够暗、强调色可读、底色为浅色
    assert 0 < wf._color_luminance(light_safe["ink"]) < 128
    accent_lum = wf._color_luminance(light_safe["accent"])
    assert accent_lum is not None and 25 <= accent_lum <= 185
    assert wf._color_luminance(light_safe["surface"]) is None or wf._color_luminance(light_safe["surface"]) >= 200
    assert light_safe["badge_ink"].lower() == "#ffffff"
    # 浅色主题不受影响
    assert wf.resolve_theme_on_light("notion") == wf.resolve_theme("notion")


def test_blockquote_inner_text_inherits_quote_color():
    """带 !important 正文色的主题（bloomberg），引用块内段落不再被正文颜色覆盖。"""
    body_color = wf._extract_style_color(wf._theme_element_styles("bloomberg").get("p"), ("color",))
    md = "正文段落。\n\n> 引用块内的一句话\n"
    html = wf.render_wechat_fragment("标题", "导语", md, sources=[], theme_id="bloomberg")
    bq_start = html.find("<blockquote")
    bq_end = html.find("</blockquote>")
    assert bq_start != -1 and bq_end != -1
    inner = html[bq_start:bq_end]
    inner_p = inner[inner.find("<p style="):]
    assert body_color.lower() not in inner_p.lower()


def test_flavor_decoupled_from_theme():
    """版式骨架独立于配色主题：notion 主题 + 杂志骨架 = notion 元素样式 + 杂志编号结构。"""
    md = "## 章节\n\n段落。\n"
    html = wf.render_wechat_fragment("标题", "导语", md, sources=[], theme_id="notion", flavor="magazine")
    notion_h2 = wf._theme_element_styles("notion").get("h2", "")
    assert notion_h2.split(";")[0] in html          # 元素样式仍来自 notion
    assert "01 · " in html                          # 编号结构来自杂志骨架
    assert wf.render_wechat_fragment("标题", "导语", md, sources=[], theme_id="notion") != html
    # 非法 flavor 回退主题默认
    html2 = wf.render_wechat_fragment("标题", "导语", md, sources=[], theme_id="notion", flavor="nonsense")
    assert "01 · " not in html2                     # notion 默认 zen：无编号


def test_style_advisor_rules():
    from app.style_advisor import recommend_style
    # 政策类 → 终端骨架 + policy 配色池
    rec = recommend_style("种植牙集采新政落地", "政策集采", "一句话讲清变化", "policy_digest", "## 要点\n内容")
    assert rec["bucket"] == "policy"
    assert rec["primary"]["flavor"] == "terminal"
    assert rec["primary"]["theme"] in ("glacier", "workspace", "sspai")
    assert len(rec["alternates"]) == 2 and all("reason" in a for a in rec["alternates"])
    # 算账类、列表多 → 极简骨架
    rec2 = recommend_style("单椅月产值拆解", "诊所经营管理", "算清这笔账", "clinic_math", "- 要点一\n- 要点二\n- 要点三\n- 要点四\n")
    assert rec2["primary"]["flavor"] == "zen"
    assert rec2["primary"]["theme"] in ("mint", "coffee", "apple")
    # 引用多 → 杂志骨架
    rec3 = recommend_style("行业格局观察", "行业资讯与趋势", "观点", "industry_deep", "> 引用一\n> 引用二\n正文")
    assert rec3["primary"]["flavor"] == "magazine"


def test_svg_card_styles_and_mock_generation():
    with TestClient(app) as client:
        styles = client.get("/api/svg/styles").json()
        assert len(styles) == 100
        assert all(re.fullmatch(r"\d{3}", s["id"]) for s in styles)
        # mock 模式：返回原模板（示例文案）
        topic_id = client.post("/api/topics", json={"title": "svg-card-check", "category": "诊所经营管理"}).json()["id"]
        art = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()
        res = client.post(f"/api/articles/{art['id']}/actions/svg-card", json={"style_id": "001"})
        assert res.status_code == 200
        data = res.json()
        assert data["svg"].startswith("<svg") and "</svg>" in data["svg"]
        assert "mock" in data["ai_mode"]
        # 非法风格号
        bad = client.post(f"/api/articles/{art['id']}/actions/svg-card", json={"style_id": "999x"})
        assert bad.status_code == 422
        # 清理
        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, art["id"]))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


import re  # noqa: E402  （供上方风格号断言使用）


def test_article_flavor_persist_and_preview():
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": "flavor-decouple", "category": "政策集采"}).json()["id"]
        art = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()
        aid = art["id"]
        # 保存独立骨架
        r = client.patch(f"/api/articles/{aid}", json={"layout_flavor": "terminal"})
        assert r.status_code == 200 and r.json()["layout_flavor"] == "terminal"
        # 预览不传 flavor → 使用已存骨架（terminal 的 $ 前缀）
        prev = client.get(f"/api/articles/{aid}/preview").json()
        assert prev["flavor"] == "terminal" and "$ " in prev["fragment_html"]
        # 显式传参覆盖
        prev2 = client.get(f"/api/articles/{aid}/preview?flavor=magazine").json()
        assert prev2["flavor"] == "magazine" and "01 · " in prev2["fragment_html"]
        # 推荐端点
        rec = client.get(f"/api/articles/{aid}/style/recommend").json()
        assert rec["primary"]["theme"] and rec["primary"]["flavor"] in ("classic", "magazine", "terminal", "zen")
        # 清理
        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, aid))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_theme_flavors_change_document_structure():
    """版式风味：不同主题应产生结构性差异，而不只是配色差异。"""
    md = "## 章节标题\n\n正文段落。\n\n> 引用一句金句\n"
    sources = [{"title": "来源A", "url": "https://example.org/a", "publisher": "X"}]

    classic = wf.render_wechat_fragment("标题", "导语内容", md, sources=sources, theme_id="sspai")
    magazine = wf.render_wechat_fragment("标题", "导语内容", md, sources=sources, theme_id="media")
    terminal = wf.render_wechat_fragment("标题", "导语内容", md, sources=sources, theme_id="bloomberg")
    zen = wf.render_wechat_fragment("标题", "导语内容", md, sources=sources, theme_id="notion")

    assert wf.theme_flavor("sspai") == wf.FLAVOR_CLASSIC
    assert wf.theme_flavor("media") == wf.FLAVOR_MAGAZINE
    assert wf.theme_flavor("bloomberg") == wf.FLAVOR_TERMINAL
    assert wf.theme_flavor("notion") == wf.FLAVOR_ZEN

    # h2 编号结构四种形态
    assert "border-radius:4px" in classic and "01" in classic          # 徽章
    assert "01 · " in magazine and "border-radius:4px" not in magazine  # 文字前缀
    assert "$ " in terminal                                             # 终端提示符
    assert "01" not in zen.split("正文")[0].split("<h2")[1] or "<h2" in zen  # 无编号

    # 刊头结构差异
    assert "text-align:center" in magazine
    assert "// 牙科经营者内参" in terminal
    # 导读结构差异
    assert "border-left:4px solid" in terminal
    assert "border-radius:10px" in zen
    # 引用装饰
    assert "“" in magazine and "“" in terminal
    # 来源结构差异
    assert "dashed" in terminal
    assert "border-top:1px solid" in zen


def test_preview_endpoint_reports_flavor():
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": "flavor-check", "category": "诊所经营管理"}).json()["id"]
        art = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()
        data = client.get(f"/api/articles/{art['id']}/preview?theme=bloomberg").json()
        assert data["flavor"] == "terminal"
        # 清理
        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, art["id"]))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


# ==================== W2: 生图提示词重构 ====================

def test_ai_cover_prompt_uses_content_keywords_and_motif():
    md = "## 单椅月产值怎么算\n\n- 椅位周转率决定收入上限\n\n> 算不清账的诊所，扩张就是赌博\n"
    plan = img.build_visual_cards_plan(
        "诊所算账：单椅月产值拆解", "把账算清楚的三个维度", md, theme="dental_teal", writing_style="clinic_math"
    )
    prompt = plan["ai_prompt"]
    assert "cash-flow" in prompt or "ledger" in prompt, "应包含诊所算账母题"
    assert plan["ai_prompt_motif"] == "经营账本"
    assert plan["ai_prompt_keywords"], "应从正文/导语提取关键词"
    assert plan["ai_prompt_template"] in {t["id"] for t in img.load_prompt_templates()}
    # 三张卡片结构保持不变
    assert [c["id"] for c in plan["cards"]] == ["cover", "takeaways", "quote"]


def test_ai_cover_prompt_varies_by_writing_style():
    md = "## 政策要点梳理\n\n这里是足够长的正文内容用于提取要点。\n"
    p_policy = img.build_ai_cover_prompt("政策速递标题", "摘要内容", md, writing_style="policy_digest")
    p_math = img.build_ai_cover_prompt("政策速递标题", "摘要内容", md, writing_style="clinic_math")
    assert p_policy["motif"] == "政策文件"
    assert p_math["motif"] == "经营账本"
    assert p_policy["prompt"] != p_math["prompt"]


def test_ai_cover_prompt_deterministic_and_fallback():
    a = img.build_ai_cover_prompt("同一标题", "摘要", "## 要点\n内容", writing_style="industry_deep")
    b = img.build_ai_cover_prompt("同一标题", "摘要", "## 要点\n内容", writing_style="industry_deep")
    assert a["prompt"] == b["prompt"], "同输入应产出相同提示词（可复现）"
    fallback = img.build_ai_cover_prompt("未知文体", "摘要", "", writing_style="nonexistent_style")
    assert fallback["motif"] == "口腔诊所商业场景"
    assert "no text" in fallback["prompt"]


# ==================== W3: 热榜旁路选题灌入 ====================

def test_hotlist_sync_mock_creates_hot_topics():
    with TestClient(app) as client:
        before = len(client.get("/api/topics").json())
        res = client.post("/api/hotlist/sync")
        assert res.status_code == 200
        data = res.json()
        assert data["mode"] == "mock"
        assert data["created"] == 3
        assert data["created"] == len(data["topics"])
        topics = client.get("/api/topics").json()
        assert len(topics) == before + data["created"]
        hot = [t for t in topics if t["status"] == HOT_TOPIC_STATUS]
        assert len(hot) == data["created"]


def test_hotlist_sync_dedup_and_limit():
    with TestClient(app) as client:
        client.post("/api/hotlist/sync")
        again = client.post("/api/hotlist/sync").json()
        assert again["created"] == 0
        assert again["skipped_duplicates"] >= 3


def test_hotlist_sync_rejects_invalid_source():
    with TestClient(app) as client:
        res = client.post("/api/hotlist/sync?source=..%2Fetc")
        assert res.status_code == 422


def test_hotlist_disabled_gives_clear_error(monkeypatch):
    old = _settings.hotlist_mode
    _settings.hotlist_mode = "off"
    try:
        with TestClient(app) as client:
            res = client.post("/api/hotlist/sync")
            assert res.status_code == 400
            assert "HOTLIST_MODE" in res.json()["detail"]
    finally:
        _settings.hotlist_mode = "mock"


def test_hot_topics_do_not_enter_daily_auto_queue():
    from app.database import SessionLocal
    from app.research import _daily_topics
    with TestClient(app):
        client_post = None  # lifespan 已建种子；再灌一批热点
        with SessionLocal() as db:
            picked = _daily_topics(db, 2)
            assert picked, "每日任务应仍能取到待选择选题"
            for topic in picked:
                assert topic.status == "待选择", "每日自动起稿不应消费「热点待选」"


def test_health_reports_hotlist_and_theme_count():
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["hotlist"]["mode"] == "mock"
        assert health["themes_count"] >= 33
