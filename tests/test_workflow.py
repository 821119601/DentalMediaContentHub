import atexit
import os
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient

_TEST_DB_PATH = Path(f"./data/test_{uuid4().hex}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH.as_posix()}"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["AI_MODE"] = "mock"
os.environ["SEARCH_MODE"] = "mock"

from app.config import get_settings
from app.main import app

_settings = get_settings()
_settings.scheduler_enabled = False
_settings.ai_mode = "mock"
_settings.search_mode = "mock"


def _cleanup_test_db():
    from app.database import engine
    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(_TEST_DB_PATH) + suffix)
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass


atexit.register(_cleanup_test_db)


def _clear_all_workflow_rows(db):
    from app.models import Article, ResearchRun, Topic
    for item in db.query(Article).all():
        db.delete(item)
    db.flush()
    for item in db.query(ResearchRun).all():
        db.delete(item)
    db.flush()
    for item in db.query(Topic).all():
        db.delete(item)
    db.commit()


def test_content_workflow_and_exports():
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        topic = client.post("/api/topics", json={"title": f"测试选题-{suffix}", "category": "诊所经营管理", "angle": "验证工作流", "score": 93})
        assert topic.status_code == 201
        topic_id = topic.json()["id"]

        generated = client.post("/api/ai/generate", json={"topic_id": topic_id})
        assert generated.status_code == 200
        article = generated.json()
        article_id = article["id"]
        assert article["status"] == "待审核"
        assert article["fact_check_status"] == "待核查"
        assert "Mock" in article["markdown"]

        blocked = client.post(f"/api/articles/{article_id}/review", json={"action": "批准"})
        assert blocked.status_code == 409

        source = client.post(f"/api/articles/{article_id}/sources", json={"title": f"参考资料-{suffix}", "url": "https://example.org/source", "publisher": "测试发布机构", "note": "来源核查备注"})
        assert source.status_code == 201
        assert source.json()["verification_status"] == "待核实"

        checked = client.patch(f"/api/articles/{article_id}/fact-check", json={"status": "已核实"})
        assert checked.json()["fact_check_status"] == "已核实"
        approved = client.post(f"/api/articles/{article_id}/review", json={"action": "批准", "note": "通过"})
        assert approved.json()["status"] == "已批准"

        md = client.get(f"/api/articles/{article_id}/export.md")
        html = client.get(f"/api/articles/{article_id}/export.html")
        assert md.status_code == html.status_code == 200
        assert "事实核查：** 已核实" in md.text
        assert "参考来源" in html.text and "example.org/source" in html.text

        assert client.delete(f"/api/topics/{topic_id}").status_code == 409
        before_job_ids = {a["id"] for a in client.get("/api/articles").json()}
        first_daily = client.post("/api/jobs/daily/run").json()
        assert first_daily["ok"] is True and first_daily["status"] in {"成功", "部分完成"}
        after_first_job = client.get("/api/articles").json()
        added_by_job = [a for a in after_first_job if a["id"] not in before_job_ids]
        assert len(added_by_job) == 2  # manual drafts do not consume the daily automatic quota
        assert all(a["generation_origin"] == "daily_auto" for a in added_by_job)
        second_daily = client.post("/api/jobs/daily/run").json()
        assert second_daily["ok"] is True and second_daily["status"] == "跳过"
        assert len(client.get("/api/articles").json()) == len(after_first_job)  # idempotent for the day
        # Keep the test database clean through the public API lifecycle.
        client.post(f"/api/articles/{article_id}/review", json={"action": "撤回批准"})
        from app.database import SessionLocal
        from app.models import Article, ResearchRun, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            for added in added_by_job:
                db.delete(db.get(Article, added["id"]))
            db.flush()
            for research_run in db.query(ResearchRun).all():
                db.delete(research_run)
            db.flush()
            db.delete(db.get(Topic, topic_id))
            for added in added_by_job:
                db.delete(db.get(Topic, added["topic_id"]))
            db.commit()


def test_health_and_report():
    with TestClient(app) as client:
        home = client.get("/")
        frontend = client.get("/static/app.js")
        page_source = client.get("/")
        health = client.get("/api/health")
        report = client.get("/api/reports/operations")
        assert home.status_code == 200 and "牙科经营者内参" in home.text
        assert frontend.status_code == 200 and "loadAll" in frontend.text and "aria-busy" in frontend.text
        assert "withProgress(this" in page_source.text
        assert health.json()["ok"] is True
        assert health.json()["ai_mode"] in {"mock", "openai"}
        assert "pending_review" in report.json()


def test_mock_research_creates_cards_and_researched_drafts():
    with TestClient(app) as client:
        response = client.post("/api/research/runs", json={"mode": "mock"})
        assert response.status_code == 201
        run = response.json()
        assert run["provider"] == "mock"
        assert run["query_count"] <= 4
        assert run["queries"] and all("query" in q and "status" in q for q in run["queries"])
        assert {q["scope"] for q in run["queries"]} == {"benchmark", "web"}
        assert run["cards"]
        assert all(card["article_id"] for card in run["cards"])
        assert all(card["results"] for card in run["cards"])
        assert all(result["is_mock"] for card in run["cards"] for result in card["results"])
        articles = client.get("/api/articles").json()
        researched = [article for article in articles if article["research_card_id"]]
        assert researched
        assert all(article["research_mode"] == "mock" for article in researched)
        # A manual batch does not consume the daily automatic quota.
        before = len(articles)
        daily = client.post("/api/jobs/daily/run").json()
        after_daily = client.get("/api/articles").json()
        assert daily["status"] in {"成功", "部分完成"}
        assert len(after_daily) == before + 2
        assert sum(article["generation_origin"] == "daily_auto" for article in after_daily) == 2
        from app.database import SessionLocal
        with SessionLocal() as db:
            _clear_all_workflow_rows(db)


def test_unconfigured_tavily_reports_failure_and_keeps_mock_available(monkeypatch):
    import app.search_service as search_service
    from app.config import get_settings
    monkeypatch.setattr(search_service, "get_settings", lambda: get_settings().model_copy(update={"search_api_key": ""}))
    with TestClient(app) as client:
        response = client.post("/api/research/runs", json={"mode": "tavily"})
        assert response.status_code == 201
        run = response.json()
        assert run["status"] != "成功"
        assert "SEARCH_API_KEY" in run["details"]
        assert client.post("/api/research/runs", json={"mode": "mock"}).status_code == 201


def test_search_normalizes_tracking_parameters_and_near_duplicate_titles():
    from app.search_service import is_near_duplicate, normalize_url
    first = "https://www.dentalgoodnews.cn/report?id=42&utm_source=wechat&from=timeline#section"
    second = "https://dentalgoodnews.cn/report?source=feed&id=42&utm_campaign=spring"
    assert normalize_url(first) == normalize_url(second)
    assert is_near_duplicate("Dental clinic management update", ["Dental clinic management update!"])


def test_tavily_adapter_sends_restricted_request_and_filters_results(monkeypatch):
    import asyncio
    import app.search_service as search_service
    from app.config import get_settings

    calls = {}
    settings = get_settings().model_copy(update={"search_api_key": "test-key", "search_mode": "tavily"})
    monkeypatch.setattr(search_service, "get_settings", lambda: settings)

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"results": [
                {"title": "Dental media report", "url": "https://dentalgoodnews.cn/article/1", "content": "A short public snippet", "published_date": "2026-12-05", "score": 0.91},
                {"title": "Wrong domain", "url": "https://example.org/article", "content": "Not on the source list", "score": 0.99},
                {"title": "Public account: 好的牙", "url": "https://mp.weixin.qq.com/s/abc", "content": "Short snippet", "published_date": "2026-12-04", "score": 0.8},
            ], "usage": {"credits": 1}}

    class FakeClient:
        def __init__(self, **kwargs):
            calls["timeout"] = kwargs["timeout"]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, headers, json):
            calls.update(url=url, headers=headers, body=json)
            return FakeResponse()

    monkeypatch.setattr(search_service.httpx, "AsyncClient", FakeClient)
    sources = [{"name": "Dental Media", "domains": ["dentalgoodnews.cn", "mp.weixin.qq.com"], "aliases": ["好的牙"]}]
    results, provider, credits = asyncio.run(search_service.search("dental clinic management", "topic", sources, mode="tavily"))
    assert provider == "tavily" and credits == 1
    assert len(results) == 2 and all(not row["is_mock"] for row in results)
    assert calls["headers"]["Authorization"] == "Bearer test-key"
    assert calls["body"]["include_domains_mode"] == "restrict"
    assert calls["body"]["include_raw_content"] is False


def test_tavily_web_scope_searches_outside_benchmark_domains(monkeypatch):
    import asyncio
    import app.search_service as search_service
    from app.config import get_settings
    calls = {}
    monkeypatch.setattr(search_service, "get_settings", lambda: get_settings().model_copy(update={"search_api_key": "test-key"}))

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"results": [
                {"title": "Dental public research", "url": "https://www.example.org/dental-study", "content": "Context for independent verification.", "score": 0.88},
                {"title": "Stock market rise", "url": "https://www.youtube.com/watch?v=stock", "content": "An unrelated market video.", "score": 0.99},
            ], "usage": {"credits": 1}}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, headers, json):
            calls["body"] = json
            return FakeResponse()

    monkeypatch.setattr(search_service.httpx, "AsyncClient", FakeClient)
    results, provider, credits = asyncio.run(search_service.search("dental clinic policy", "topic", [{"name": "Benchmark Media", "domains": ["dentalgoodnews.cn"], "aliases": []}], mode="tavily", scope="web"))
    assert provider == "tavily" and credits == 1
    assert len(results) == 1
    assert results[0]["source_scope"] == "web" and results[0]["publisher"] == "example.org"
    assert "include_domains" not in calls["body"]


def test_manual_research_runs_even_when_two_daily_drafts_already_exist():
    from app.database import SessionLocal
    from app.models import Article, Topic, now_utc
    with SessionLocal() as db:
        _clear_all_workflow_rows(db)
        for n in range(2):
            topic = Topic(title=f"cap-test-{uuid4().hex[:8]}-{n}", category="clinic", angle="research test")
            db.add(topic)
            db.flush()
            db.add(Article(topic_id=topic.id, title=f"cap-test-article-{n}", digest="", markdown="", status="pending", fact_check_status="pending", generation_origin="daily_auto", created_at=now_utc()))
        db.commit()
    with TestClient(app) as client:
        response = client.post("/api/research/runs", json={"mode": "mock"})
        assert response.status_code == 201
        run = response.json()
        assert run["status"] == "成功"
        assert run["query_count"] > 0
        assert run["cards"]
        assert all(card["article_id"] for card in run["cards"])
        articles = client.get("/api/articles").json()
        assert len(articles) == 4
        assert sum(article["generation_origin"] == "manual_batch" for article in articles) == 2
    with SessionLocal() as db:
        _clear_all_workflow_rows(db)


def test_article_prompt_uses_editorial_skill_and_filters_source_ids(monkeypatch):
    import asyncio
    import app.ai as ai
    settings = get_settings().model_copy(update={"ai_mode": "openai", "ai_api_key": "test-key", "ai_base_url": "https://example.invalid/v1", "ai_model": "test-model"})
    monkeypatch.setattr(ai, "settings", settings)
    request = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": 'Result: ```json\n{"title":"标题","digest":"摘要","markdown":"正文〔来源：研究论文〕","source_ids_used":[7,999]}\n```'}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, headers, json):
            request.update(url=url, headers=headers, body=json)
            return FakeResponse()

    monkeypatch.setattr(ai.httpx, "AsyncClient", FakeClient)
    article, mode = asyncio.run(ai.generate_article(
        "研究话题", "行业资讯", "解释牙科经营影响", [{"id": 7, "title": "研究论文", "url": "https://example.org/paper", "publisher": "期刊", "published_at": "2026-12-01", "source_scope": "web", "note": "研究摘要"}],
        {"gap_angle": "独立分析角度"}, audience="诊所经营者"
    ))
    prompt = request["body"]["messages"][1]["content"]
    assert mode == "test-model"
    assert article["_used_source_ids"] == [7]
    assert "distinguish animal or feasibility findings from demonstrated clinical efficacy" in prompt
    assert "source_id=7" in prompt and "诊所经营者" in prompt
    assert request["body"]["max_tokens"] == 5000


def test_deepseek_requests_enforced_json_output(monkeypatch):
    import app.ai as ai
    settings = get_settings().model_copy(update={"ai_base_url": "https://api.deepseek.com"})
    monkeypatch.setattr(ai, "settings", settings)
    assert ai._json_output_options() == {"response_format": {"type": "json_object"}, "thinking": {"type": "disabled"}}
    settings.ai_base_url = "https://example.invalid/v1"
    assert ai._json_output_options() == {}


def test_additive_migration_preserves_existing_articles_and_adds_origin():
    from sqlalchemy import create_engine, text, inspect
    from app.migrations import migrate_database
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE articles (id INTEGER PRIMARY KEY, title VARCHAR(300) NOT NULL)"))
        connection.execute(text("INSERT INTO articles (id, title) VALUES (41, 'keep-me')"))
    migrate_database(engine)
    with engine.connect() as connection:
        row = connection.execute(text("SELECT id, title, generation_origin FROM articles WHERE id = 41")).one()
        versions = connection.execute(text("SELECT version FROM schema_migrations ORDER BY version")).scalars().all()
    assert row == (41, "keep-me", "manual")
    assert 5 in versions
    assert "generation_origin" in {column["name"] for column in inspect(engine).get_columns("articles")}


def test_daily_endpoint_returns_failure_instead_of_false_success(monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "daily_content_job", lambda: {"status": "失败", "details": "test failure"})
    with TestClient(app) as client:
        response = client.post("/api/jobs/daily/run")
    assert response.status_code == 200
    assert response.json() == {"ok": False, "status": "失败", "details": "test failure"}


def test_delete_topic_with_research_card_is_blocked():
    from app.database import SessionLocal
    from app.models import ResearchCard, ResearchRun, Topic
    with TestClient(app) as client:
        with SessionLocal() as db:
            topic = Topic(title=f"card-guard-{uuid4().hex[:8]}", category="诊所经营管理", angle="防删测试")
            run = ResearchRun(provider="mock", trigger_type="manual", status="成功")
            db.add_all([topic, run])
            db.flush()
            card = ResearchCard(topic_id=topic.id, run_id=run.id, title=topic.title, status="检索不足")
            db.add(card)
            db.commit()
            topic_id, card_id, run_id = topic.id, card.id, run.id
        blocked = client.delete(f"/api/topics/{topic_id}")
        assert blocked.status_code == 409
        cards = client.get("/api/research/cards")
        assert cards.status_code == 200
        with SessionLocal() as db:
            db.delete(db.get(ResearchCard, card_id))
            db.flush()
            db.delete(db.get(ResearchRun, run_id))
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_add_duplicate_manual_research_source_is_idempotent():
    from app.database import SessionLocal
    from app.models import ResearchCard, ResearchResult, ResearchRun, Topic
    url = f"https://example.org/manual-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        with SessionLocal() as db:
            topic = Topic(title=f"dup-src-{uuid4().hex[:8]}", category="患者运营", angle="重复来源测试")
            run = ResearchRun(provider="tavily", trigger_type="manual", status="失败")
            db.add_all([topic, run])
            db.flush()
            card = ResearchCard(topic_id=topic.id, run_id=run.id, title=topic.title, status="检索不足")
            db.add(card)
            db.commit()
            card_id, topic_id, run_id = card.id, topic.id, run.id
        payload = {"title": "手动来源", "url": url, "publisher": "测试媒体", "summary": "简短摘要"}
        first = client.post(f"/api/research/cards/{card_id}/sources", json=payload)
        second = client.post(f"/api/research/cards/{card_id}/sources", json=payload)
        assert first.status_code == 201 and second.status_code == 201
        assert first.json()["id"] == second.json()["id"]
        with SessionLocal() as db:
            card_obj = db.get(ResearchCard, card_id)
            card_obj.results.clear()
            db.flush()
            db.delete(card_obj)
            db.delete(db.get(ResearchResult, first.json()["id"]))
            db.delete(db.get(ResearchRun, run_id))
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_article_source_rejects_javascript_url_and_exports_sources():
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": f"xss-test-{suffix}", "category": "诊所经营管理"}).json()["id"]
        article_id = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()["id"]
        bad = client.post(f"/api/articles/{article_id}/sources", json={"title": "恶意链接", "url": "javascript:alert(1)"})
        assert bad.status_code == 422
        empty_url = client.post(f"/api/articles/{article_id}/sources", json={"title": "线下内部访谈", "url": "", "publisher": "诊所内部"})
        assert empty_url.status_code == 201
        good_url = client.post(f"/api/articles/{article_id}/sources", json={"title": "公开行业报告", "url": "https://example.org/report", "publisher": "行业机构"})
        assert good_url.status_code == 201
        html = client.get(f"/api/articles/{article_id}/export.html").text
        md = client.get(f"/api/articles/{article_id}/export.md").text
        assert 'href=""' not in html
        assert "线下内部访谈（诊所内部）</li>" in html
        assert "https://example.org/report" in html
        assert "## 参考来源" in md and "https://example.org/report" in md
        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_mock_and_tavily_caches_do_not_cross_contaminate():
    from datetime import datetime, timezone
    from app.database import SessionLocal
    from app.models import ResearchResult
    from app.research import _cached_results
    q = f"cache-isolation-{uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        mock_row = ResearchResult(title="Mock条目", url=f"https://example.invalid/{q}", canonical_url=f"https://example.invalid/{q}", publisher="Mock", query=q, source_scope="benchmark", result_status="相关", is_mock=True, retrieved_at=now)
        db.add(mock_row)
        db.commit()
        assert len(_cached_results(db, q, "benchmark", now, is_mock=True)) == 1
        assert len(_cached_results(db, q, "benchmark", now, is_mock=False)) == 0
        db.delete(mock_row)
        db.commit()


def test_extract_json_object_skips_stray_braces_and_parses_score_safely():
    from app.ai import _extract_json_object, _parse_score
    text = '注意：请按 {"a": 1} 格式返回。\n```json\n{"title":"真实标题","digest":"真实摘要","markdown":"正文"}\n```'
    parsed = _extract_json_object(text, "文章", required_keys=("title", "digest", "markdown"))
    assert parsed["title"] == "真实标题"
    assert _parse_score("85分") == 85
    assert _parse_score(None) == 60
    assert _parse_score(120) == 100


def test_normalize_url_preserves_port_and_mock_search_is_deterministic():
    from app.search_service import mock_search, normalize_url
    assert normalize_url("http://example.com:8080/a?utm_source=x") == "http://example.com:8080/a"
    assert normalize_url("https://www.example.com:443/a") == "https://example.com/a"
    first = mock_search("same-query", "same-topic", "benchmark")
    second = mock_search("same-query", "same-topic", "benchmark")
    assert [x["url"] for x in first] == [x["url"] for x in second]


def test_wechat_inline_formatter_themes_and_preview_endpoint():
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": f"layout-test-{suffix}", "category": "诊所经营管理"}).json()["id"]
        art = client.post("/api/ai/generate", json={"topic_id": topic_id, "writing_style": "clinic_math"}).json()
        article_id = art["id"]
        assert art["writing_style"] == "clinic_math"
        assert len(art["title_candidates"]) >= 2

        preview = client.get(f"/api/articles/{article_id}/preview?theme=biz_obsidian")
        assert preview.status_code == 200
        pdata = preview.json()
        assert pdata["theme"] == "biz_obsidian"
        assert "<style" not in pdata["fragment_html"].lower()
        assert "style=" in pdata["fragment_html"]
        assert ">01<" in pdata["fragment_html"]

        updated = client.patch(f"/api/articles/{article_id}", json={"layout_theme": "editorial_minimal"})
        assert updated.status_code == 200
        assert updated.json()["layout_theme"] == "editorial_minimal"

        exported = client.get(f"/api/articles/{article_id}/export.html")
        assert exported.status_code == 200
        assert "#8f3f31" in exported.text

        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_wechat_draft_push_enforces_approval_and_supports_create_and_update(monkeypatch):
    import app.wechat_service as wechat_service
    from app.config import get_settings

    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": f"wx-push-{suffix}", "category": "诊所经营管理"}).json()["id"]
        article_id = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()["id"]

        # Unapproved article cannot be pushed
        blocked = client.post(f"/api/articles/{article_id}/wechat/draft", json={})
        assert blocked.status_code == 409

        # Approve first
        client.patch(f"/api/articles/{article_id}/fact-check", json={"status": "已核实"})
        client.post(f"/api/articles/{article_id}/review", json={"action": "批准"})

        # Disabled by default -> 400 with friendly guidance
        disabled = client.post(f"/api/articles/{article_id}/wechat/draft", json={})
        assert disabled.status_code == 400
        assert "WECHAT_ENABLED=false" in disabled.json()["detail"]

        # Enable with fake WeChat HTTP client -> create then update
        calls = []
        wx_settings = get_settings().model_copy(update={
            "wechat_enabled": True,
            "wechat_app_id": "wx-test-app",
            "wechat_app_secret": "wx-test-secret",
            "wechat_default_thumb_media_id": "thumb-123",
        })
        monkeypatch.setattr(wechat_service, "get_settings", lambda: wx_settings)
        wechat_service._TOKEN_CACHE.update(token="", expires_at=0.0, app_id="")

        class FakeResp:
            def __init__(self, data):
                self._data = data
            def raise_for_status(self):
                return None
            def json(self):
                return self._data

        class FakeClient:
            def __init__(self, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def get(self, url, params=None):
                calls.append(("GET", url))
                return FakeResp({"access_token": "tok-abc", "expires_in": 7200})
            async def post(self, url, params=None, json=None):
                calls.append(("POST", url, json))
                if url.endswith("/draft/add"):
                    return FakeResp({"media_id": "draft-media-001"})
                return FakeResp({"errcode": 0, "errmsg": "ok"})

        monkeypatch.setattr(wechat_service.httpx, "AsyncClient", FakeClient)

        first = client.post(f"/api/articles/{article_id}/wechat/draft", json={"theme": "dental_teal"})
        assert first.status_code == 200
        assert first.json()["action"] == "created"
        assert first.json()["wechat_media_id"] == "draft-media-001"
        assert first.json()["article"]["wechat_push_status"] == "已推送草稿箱"

        second = client.post(f"/api/articles/{article_id}/wechat/draft", json={"theme": "biz_obsidian"})
        assert second.status_code == 200
        assert second.json()["action"] == "updated"
        assert second.json()["article"]["wechat_push_status"] == "已更新草稿"

        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_v6_migration_adds_v2_editorial_and_wechat_columns():
    from sqlalchemy import create_engine, inspect, text
    from app.migrations import migrate_database
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE articles (id INTEGER PRIMARY KEY, title VARCHAR(300) NOT NULL)"))
    migrate_database(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("articles")}
    for expected in ("title_candidates_json", "writing_style", "layout_theme", "wechat_media_id", "wechat_push_status", "wechat_pushed_at"):
        assert expected in cols


def test_v3_health_and_builtin_skills_loaded():
    with TestClient(app) as client:
        h = client.get("/api/health").json()
        assert h["app_version"] == "V3.2.1"
        assert h["skills_count"] >= 11
        skills = client.get("/api/skills").json()
        slugs = {s["slug"] for s in skills}
        for expected in (
            "industry_deep",
            "policy_digest",
            "toc_moments_leads",
            "toc_clinic_strength",
            "toc_patient_edu",
            "toc_public_script",
            "toc_review_pr",
            "action_humanize",
            "action_compliance",
        ):
            assert expected in slugs


def test_v3_skill_import_crud_and_fewshot_examples():
    slug = f"custom_test_{uuid4().hex[:6]}"
    raw_md = f"""---
name: {slug}
title: 测试自定义技能
description: 用于回归测试导入与范文管理
workspace: toc
category: create
---

# 测试指令
用温和克制的口吻解答患者提问。
"""
    with TestClient(app) as client:
        imported = client.post("/api/skills/import", json={"raw_markdown": raw_md})
        assert imported.status_code == 201
        assert imported.json()["slug"] == slug

        patched = client.patch(f"/api/skills/{slug}", json={"enabled": False, "title": "测试技能已修改"})
        assert patched.status_code == 200
        assert patched.json()["enabled"] is False
        assert patched.json()["title"] == "测试技能已修改"

        ex = client.post(
            f"/api/skills/{slug}/examples",
            json={"title": "标杆样本1", "sample_text": "这是一段用于测试标杆范文功能的标准中文口腔科普示范文本。", "note": "学习短句节奏"},
        )
        assert ex.status_code == 201
        ex_id = ex.json()["id"]

        detail = client.get(f"/api/skills/{slug}").json()
        assert detail["examples_count"] == 1

        del_ex = client.delete(f"/api/skills/{slug}/examples/{ex_id}")
        assert del_ex.status_code == 204

        del_skill = client.delete(f"/api/skills/{slug}")
        assert del_skill.status_code == 204

        blocked_builtin = client.delete("/api/skills/industry_deep")
        assert blocked_builtin.status_code == 409


def test_v3_clinic_profile_and_toc_generate_and_compliance():
    with TestClient(app) as client:
        prof = client.put(
            "/api/clinic/profile",
            json={
                "name": "测试微笑口腔门诊",
                "city": "成都高新区",
                "specialties": "数字化种植、隐形正畸",
                "advantages": "独立单间诊室、术前透明报价",
                "doctor_personas": "李院长（温和细致）",
                "tone_notes": "说人话，不夸大疗效",
            },
        )
        assert prof.status_code == 200
        assert prof.json()["name"] == "测试微笑口腔门诊"

        gen = client.post(
            "/api/clinic/generate",
            json={
                "skill_slug": "toc_review_pr",
                "speaker_role": "店长·客服",
                "user_input": "预约了三点洗牙等了二十分钟，体验一般",
                "extra_context": "前一位患者拔牙出血耽误了时间",
            },
        )
        assert gen.status_code == 201
        draft = gen.json()
        draft_id = draft["id"]
        assert "测试微笑口腔门诊" in draft["content"]
        assert draft["compliance_status"] == "通过"

        # Inject forbidden terms to verify deterministic hard compliance scanner
        patched = client.patch(
            f"/api/clinic/drafts/{draft_id}",
            json={"content": "我们是本地第一的诊所，保证根治牙周炎且全程无痛！"},
        )
        assert patched.status_code == 200
        assert patched.json()["compliance_status"] == "有红线词"
        assert patched.json()["compliance_report"]["high_count"] >= 2

        humanized = client.post(
            f"/api/clinic/drafts/{draft_id}/actions/humanize",
            json={"text": "综上所述，值得注意的是，洗牙不会让牙缝变大。"},
        )
        assert humanized.status_code == 200
        assert "综上所述" not in humanized.json()["polished"]
        assert "洗牙不会让牙缝变大" in humanized.json()["polished"]

        deleted = client.delete(f"/api/clinic/drafts/{draft_id}")
        assert deleted.status_code == 204


def test_v3_article_humanize_and_compliance_actions():
    suffix = uuid4().hex[:6]
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": f"v3-act-{suffix}", "category": "诊所经营管理"}).json()["id"]
        article_id = client.post("/api/ai/generate", json={"topic_id": topic_id, "writing_style": "policy_digest"}).json()["id"]

        hum = client.post(f"/api/articles/{article_id}/actions/humanize", json={"text": "综上所述，2026年集采落地后单颗种植体费用下降。"})
        assert hum.status_code == 200
        assert "2026" in hum.json()["polished"]

        comp = client.post(f"/api/articles/{article_id}/actions/compliance", json={"text": "该技术可彻底治愈并100%安全。"})
        assert comp.status_code == 200
        assert comp.json()["status"] == "有红线词"

        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_v7_migration_creates_v3_tables_idempotently(tmp_path):
    from sqlalchemy import create_engine, inspect
    from app.migrations import migrate_database
    db_file = tmp_path / "v2_upgrade.db"
    eng = create_engine(f"sqlite:///{db_file}")
    migrate_database(eng)
    migrate_database(eng)
    tables = set(inspect(eng).get_table_names())
    assert {"clinic_profiles", "clinic_drafts", "skill_examples"}.issubset(tables)
    eng.dispose()


def test_v31_editorial_profile_and_knowledge_crud():
    with TestClient(app) as client:
        ep = client.get("/api/editorial/profile")
        assert ep.status_code == 200
        assert "editor_name" in ep.json()

        updated = client.put(
            "/api/editorial/profile",
            json={
                "editor_name": "测试口腔主编",
                "focus_lens": "看重单椅坪效与复诊率",
                "preferred_tone": "犀利克制、观点前置",
                "banned_phrases": "赋能、抓手、闭环",
                "evidence_standard": "必须标明数据口径",
                "learned_rules": "1. 首段直接亮结论",
            },
        )
        assert updated.status_code == 200
        assert updated.json()["editor_name"] == "测试口腔主编"

        created = client.post(
            "/api/knowledge",
            json={
                "title": "正畸客单价参考口径",
                "category": "经营模型",
                "keywords": "正畸,隐形,客单价",
                "content": "隐形正畸需重点关注复诊椅位占用与重启成本，不能只看首付收款。",
                "source_note": "一线门诊调研",
            },
        )
        assert created.status_code == 201
        kid = created.json()["id"]

        patched = client.patch(f"/api/knowledge/{kid}", json={"enabled": False})
        assert patched.status_code == 200
        assert patched.json()["enabled"] is False

        deleted = client.delete(f"/api/knowledge/{kid}")
        assert deleted.status_code == 204


def test_v31_article_revision_loop_and_rollback():
    suffix = uuid4().hex[:6]
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": f"rev-loop-{suffix}", "category": "诊所经营管理"}).json()["id"]
        art = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()
        article_id = art["id"]
        initial_md = art["markdown"]
        assert art["revisions_count"] >= 1
        v1_id = art["revisions"][-1]["id"]

        # Reject with feedback
        rej = client.post(
            f"/api/articles/{article_id}/review",
            json={"action": "退回", "note": "请补充单椅月产值测算并删减铺垫"},
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "需修改"

        # Directed AI revision with apply=True -> transitions back to 待审核
        rev = client.post(
            f"/api/articles/{article_id}/actions/revise",
            json={"feedback": "请补充单椅月产值测算并删减铺垫", "apply": True},
        )
        assert rev.status_code == 200
        rdata = rev.json()
        assert rdata["applied"] is True
        assert rdata["article"]["status"] == "待审核"
        assert rdata["article"]["revisions_count"] >= 3
        assert "单椅月产值" in rdata["article"]["markdown"]

        # Restore back to version 1
        restored = client.post(f"/api/articles/{article_id}/revisions/{v1_id}/restore")
        assert restored.status_code == 200
        assert restored.json()["markdown"] == initial_md

        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_v31_extract_editorial_preferences():
    suffix = uuid4().hex[:6]
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": f"pref-ext-{suffix}", "category": "诊所经营管理"}).json()["id"]
        art = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()
        article_id = art["id"]

        # Unchanged draft should return 422
        same = client.post(f"/api/articles/{article_id}/actions/extract-preferences")
        assert same.status_code == 422

        # Edit article then extract preferences
        client.patch(f"/api/articles/{article_id}", json={"markdown": "核心结论：删掉所有铺垫，直接看单椅现金流。"})
        ext = client.post(f"/api/articles/{article_id}/actions/extract-preferences")
        assert ext.status_code == 200
        assert len(ext.json()["rules"]) >= 1

        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_v31_visuals_plan_and_file_security():
    suffix = uuid4().hex[:6]
    with TestClient(app) as client:
        topic_id = client.post("/api/topics", json={"title": f"vis-plan-{suffix}", "category": "诊所经营管理"}).json()["id"]
        art = client.post("/api/ai/generate", json={"topic_id": topic_id}).json()
        article_id = art["id"]

        plan = client.post(f"/api/articles/{article_id}/visuals/plan?theme=biz_obsidian")
        assert plan.status_code == 200
        pdata = plan.json()
        assert pdata["theme"] == "biz_obsidian"
        assert len(pdata["cards"]) == 3
        assert {c["id"] for c in pdata["cards"]} == {"cover", "takeaways", "quote"}

        # External image API disabled by default -> 400 with helpful message
        ai_cover = client.post(f"/api/articles/{article_id}/visuals/ai-cover", json={})
        assert ai_cover.status_code == 400
        assert "IMAGE_API_ENABLED" in ai_cover.json()["detail"]

        # Reject path traversal or non-png filenames
        bad_file = client.get("/api/visuals/files/..secret.txt")
        assert bad_file.status_code == 400

        from app.database import SessionLocal
        from app.models import Article, Topic
        with SessionLocal() as db:
            db.delete(db.get(Article, article_id))
            db.flush()
            db.delete(db.get(Topic, topic_id))
            db.commit()


def test_v31_skill_backup_and_revert():
    slug = f"rev_skill_{uuid4().hex[:6]}"
    with TestClient(app) as client:
        created = client.post(
            "/api/skills",
            json={
                "slug": slug,
                "title": "回滚测试技能 V1",
                "description": "初始版",
                "workspace": "toc",
                "category": "create",
                "body": "# V1 指令\n原始正文内容。",
            },
        )
        assert created.status_code == 201
        assert created.json()["has_backup"] is False

        updated = client.patch(f"/api/skills/{slug}", json={"title": "回滚测试技能 V2", "body": "# V2 指令\n修改后正文。"})
        assert updated.status_code == 200
        assert updated.json()["has_backup"] is True
        assert updated.json()["title"] == "回滚测试技能 V2"

        reverted = client.post(f"/api/skills/{slug}/revert")
        assert reverted.status_code == 200
        assert reverted.json()["title"] == "回滚测试技能 V1"
        assert "原始正文内容" in reverted.json()["body"]

        assert client.delete(f"/api/skills/{slug}").status_code == 204


def test_v8_migration_creates_v31_tables_idempotently(tmp_path):
    from sqlalchemy import create_engine, inspect
    from app.migrations import migrate_database
    db_file = tmp_path / "v3_upgrade.db"
    eng = create_engine(f"sqlite:///{db_file}")
    migrate_database(eng)
    migrate_database(eng)
    tables = set(inspect(eng).get_table_names())
    assert {"article_revisions", "editorial_profiles", "knowledge_items"}.issubset(tables)
    eng.dispose()


def test_v32_equipment_image_paste_and_security():
    # Minimal 1x1 transparent PNG
    tiny_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    with TestClient(app) as client:
        res = client.post("/api/equipment/images/paste", json={"data_url": tiny_png})
        assert res.status_code == 201
        data = res.json()
        assert data["url"].startswith("/api/equipment/images/")
        assert data["filename"].endswith(".png")

        fetched = client.get(data["url"])
        assert fetched.status_code == 200
        assert fetched.headers["content-type"].startswith("image/png")

        bad = client.get("/api/equipment/images/..evil.txt")
        assert bad.status_code == 400

        # Cleanup uploaded test file
        from app.equipment_service import EQUIPMENT_IMAGES_DIR
        target = EQUIPMENT_IMAGES_DIR / data["filename"]
        if target.exists():
            target.unlink()


def test_v32_equipment_price_fuzzing_and_polish_sorting():
    from app.equipment_service import fuzz_price
    assert fuzz_price("41500") == "4.1万档"
    assert fuzz_price("3400") == "3千多"
    assert fuzz_price("3000") == "3000+档"
    assert fuzz_price("4.X万") == "4.X万"
    assert fuzz_price("") == "私信询底价"

    with TestClient(app) as client:
        res = client.post(
            "/api/equipment/polish",
            json={
                "title": "",
                "intro": "",
                "items": [
                    {"product": "灭菌锅", "brand": "新华", "model": "23L", "year_condition": "2023年", "status": "现货直出", "fuzzy_price": "3千多"},
                    {"product": "CBCT", "brand": "怡友", "model": "Smart", "year_condition": "2021年", "status": "已出(背书)", "fuzzy_price": "6.X万"},
                    {"product": "CBCT", "brand": "菲森", "model": "Large", "year_condition": "2023年", "status": "现货直出", "fuzzy_price": "8.X万"},
                    {"product": "数字化口扫", "brand": "美迪特", "model": "i600", "year_condition": "2024年", "status": "整店清退", "fuzzy_price": "4.X万"},
                ],
            },
        )
        assert res.status_code == 200
        polished = res.json()
        assert polished["title"] and polished["intro"]
        items = polished["items"]
        assert [it["code"] for it in items] == ["YY-01", "YY-02", "YY-03", "YY-04"]
        # High-value CBCT first, and within CBCT sold item sinks below in-stock
        assert items[0]["product"] == "CBCT" and items[0]["status"] == "现货直出"
        assert items[1]["product"] == "CBCT" and items[1]["status"] == "已出(背书)"
        assert items[2]["product"] == "数字化口扫"
        assert items[3]["product"] == "灭菌锅"
        assert all(it["comment"] for it in items)


def test_v32_equipment_catalog_crud_preview_and_export():
    tiny_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    with TestClient(app) as client:
        img = client.post("/api/equipment/images/paste", json={"data_url": tiny_png}).json()
        qr = client.post("/api/equipment/images/paste", json={"data_url": tiny_png}).json()

        created = client.post(
            "/api/equipment/catalogs",
            json={
                "title": "测试二手设备第1期",
                "intro": "本期测试导览",
                "layout_theme": "biz_obsidian",
                "show_summary_table": True,
                "group_by_category": True,
                "qr_image_url": qr["url"],
                "items": [
                    {
                        "code": "YY-01",
                        "product": "数字化口扫",
                        "brand": "美迪特",
                        "model": "i600",
                        "year_condition": "2024年 · 准新",
                        "status": "现货直出",
                        "fuzzy_price": "4.1万档",
                        "comment": "扫描流畅，支持远程验机。",
                        "image_url": img["url"],
                    }
                ],
            },
        )
        assert created.status_code == 201
        cid = created.json()["id"]
        assert created.json()["items_count"] == 1

        listed = client.get("/api/equipment/catalogs")
        assert listed.status_code == 200
        assert any(c["id"] == cid for c in listed.json())

        patched = client.patch(f"/api/equipment/catalogs/{cid}", json={"title": "测试二手设备第1期(改)"})
        assert patched.status_code == 200
        assert patched.json()["title"] == "测试二手设备第1期(改)"

        preview = client.post(
            "/api/equipment/preview",
            json={
                "title": "测试二手设备第1期(改)",
                "intro": "本期测试导览",
                "layout_theme": "biz_obsidian",
                "qr_image_url": qr["url"],
                "items": created.json()["items"],
                "include_copy_html": True,
            },
        )
        assert preview.status_code == 200
        pdata = preview.json()
        assert "<style" not in pdata["fragment_html"].lower()
        assert img["url"] in pdata["fragment_html"]
        assert "data:image/png;base64," in pdata["copy_html"]
        assert "本期现货速览" in pdata["copy_html"]

        exported = client.get(f"/api/equipment/catalogs/{cid}/export.html")
        assert exported.status_code == 200
        assert "data:image/png;base64," in exported.text

        assert client.delete(f"/api/equipment/catalogs/{cid}").status_code == 204

        from app.equipment_service import EQUIPMENT_IMAGES_DIR
        for fname in (img["filename"], qr["filename"]):
            f = EQUIPMENT_IMAGES_DIR / fname
            if f.exists():
                f.unlink()


def test_v9_migration_creates_equipment_catalogs_idempotently(tmp_path):
    from sqlalchemy import create_engine, inspect
    from app.migrations import migrate_database
    db_file = tmp_path / "v31_upgrade.db"
    eng = create_engine(f"sqlite:///{db_file}")
    migrate_database(eng)
    migrate_database(eng)
    tables = set(inspect(eng).get_table_names())
    assert "equipment_catalogs" in tables
    eng.dispose()
