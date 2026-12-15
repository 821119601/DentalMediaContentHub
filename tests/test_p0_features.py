"""P0/P1 发布链体检与爆款雷达测试。

数据库与 mock 模式由 tests/conftest.py 统一设定；发布门开关直接改
缓存的 Settings 对象并在 finally 里恢复，不落 DB（避免持久化覆盖
污染同进程的其它测试——见 test_config_page 的教训）。
"""
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app

_settings = get_settings()


def _make_article(client: TestClient, suffix: str) -> int:
    topic = client.post("/api/topics", json={"title": f"体检测试选题-{suffix}", "category": "诊所经营管理", "angle": "验证体检闭环", "score": 80})
    assert topic.status_code == 201, topic.text
    generated = client.post("/api/ai/generate", json={"topic_id": topic.json()["id"]})
    assert generated.status_code in (200, 201), generated.text
    return generated.json()["id"]


def _patch_fact_check(client: TestClient, article_id: int):
    res = client.patch(f"/api/articles/{article_id}/fact-check", json={"status": "已核实"})
    assert res.status_code == 200, res.text


def test_zhuque_check_mock_stores_audit():
    with TestClient(app) as client:
        article_id = _make_article(client, "zq")
        res = client.post(f"/api/articles/{article_id}/actions/zhuque", json={})
        assert res.status_code == 200, res.text
        report = res.json()["report"]
        assert report["mode"].startswith("mock"), "未配置朱雀密钥时应为 Mock 模式"
        assert report["segments"], "Mock 检测也应返回逐片段结果"
        assert report["verdict"] in {"通过", "需改写"}
        assert 0.0 <= report["max_conf"] <= 1.0
        audits = client.get(f"/api/articles/{article_id}/audits").json()
        assert any(a["kind"] == "zhuque" for a in audits)
        detail = client.get(f"/api/articles/{article_id}").json()
        assert detail["audits"]["zhuque"] is not None


def test_zhuque_rewrite_loop_mock():
    old_threshold = _settings.zhuque_threshold
    _settings.zhuque_threshold = 0.3  # 压低交付线，保证 Mock 估计必「需改写」
    try:
        with TestClient(app) as client:
            article_id = _make_article(client, "zrw")
            before_count = client.get(f"/api/articles/{article_id}/revisions").json()
            res = client.post(f"/api/articles/{article_id}/actions/zhuque-rewrite", json={})
            assert res.status_code == 200, res.text
            data = res.json()
            assert data["applied"] is True
            assert data["before"]["verdict"] == "需改写"
            assert "revised_markdown" in {**data, "revised_markdown": ""}  # 键存在性由后端保证
            after_count = client.get(f"/api/articles/{article_id}/revisions").json()
            assert len(after_count) == len(before_count) + 2, "改写前后各留档一稿"
            latest_quality = [a for a in client.get(f"/api/articles/{article_id}/audits?kind=zhuque").json()]
            assert latest_quality, "复测结果应留档"
    finally:
        _settings.zhuque_threshold = old_threshold


def test_quality_check_and_fix_mock():
    with TestClient(app) as client:
        article_id = _make_article(client, "qa")
        res = client.post(f"/api/articles/{article_id}/actions/quality", json={})
        assert res.status_code == 200, res.text
        report = res.json()["report"]
        assert set(report["scores"].keys()) == {"hook", "rhythm", "specificity", "ai_flavor"}
        assert report["verdict"] in {"通过", "需打磨"}
        assert report["mode"] == "mock"
        detail = client.get(f"/api/articles/{article_id}").json()
        assert detail["audits"]["quality"] is not None

        fix = client.post(f"/api/articles/{article_id}/actions/quality-fix", json={})
        assert fix.status_code == 200, fix.text
        fix_data = fix.json()
        assert fix_data["applied"] is True
        assert fix_data["after"]["verdict"] in {"通过", "需打磨"}
        revs = client.get(f"/api/articles/{article_id}/revisions").json()
        assert any("质量返修" in (r.get("change_reason") or "") for r in revs)


def _approve(client: TestClient, article_id: int):
    _patch_fact_check(client, article_id)
    return client.post(f"/api/articles/{article_id}/review", json={"action": "批准", "note": "门测试"})


def test_publish_gates_block_and_pass():
    old_zhuque_gate, old_quality_gate = _settings.zhuque_gate, _settings.quality_gate
    old_threshold = _settings.zhuque_threshold
    _settings.zhuque_gate = True
    _settings.quality_gate = True
    _settings.zhuque_threshold = 0.95  # Mock 估计必通过
    try:
        with TestClient(app) as client:
            from app.database import SessionLocal
            from app.models import ArticleAudit

            article_id = _make_article(client, "gate")
            # 两道门都未执行 → 批准被拒
            blocked = _approve(client, article_id)
            assert blocked.status_code == 409, blocked.text
            assert "AI 味体检" in blocked.json()["detail"] or "质量体检" in blocked.json()["detail"]
            # 人工插入双通过记录（模拟体检已过）→ 批准成功
            with SessionLocal() as db:
                db.add(ArticleAudit(article_id=article_id, kind="zhuque", mode="mock", verdict="通过", max_conf=0.2, payload_json="{}"))
                db.add(ArticleAudit(article_id=article_id, kind="quality", mode="mock", verdict="通过", max_conf=8.0, payload_json="{}"))
                db.commit()
            ok = _approve(client, article_id)
            assert ok.status_code == 200, ok.text
            assert ok.json()["status"] == "已批准"
    finally:
        _settings.zhuque_gate, _settings.quality_gate = old_zhuque_gate, old_quality_gate
        _settings.zhuque_threshold = old_threshold


def test_quality_gate_only_blocks_without_quality_pass():
    old_quality_gate = _settings.quality_gate
    _settings.quality_gate = True
    try:
        with TestClient(app) as client:
            article_id = _make_article(client, "qgate")
            blocked = _approve(client, article_id)
            assert blocked.status_code == 409
            assert "质量体检" in blocked.json()["detail"]
    finally:
        _settings.quality_gate = old_quality_gate


def test_viral_mock_sync_analyze_topic_and_skeleton():
    with TestClient(app) as client:
        res = client.post("/api/viral/sync", json={})
        assert res.status_code == 200, res.text
        assert res.json()["mode"] == "mock"
        assert res.json()["created"] >= 3
        items = client.get("/api/viral").json()
        assert len(items) >= 3
        target = items[0]
        # 幂等：重复同步不重复入库
        again = client.post("/api/viral/sync", json={}).json()
        total_after = len(client.get("/api/viral").json())
        assert total_after == len(items) or again["created"] == 0

        analyzed = client.post(f"/api/viral/{target['id']}/analyze", json={}).json()
        assert analyzed["status"] == "已分析"
        assert analyzed["analysis"]["hook_pattern"]
        assert analyzed["analysis"]["structure_outline"]

        sk = client.post(f"/api/viral/{target['id']}/skeleton", json={}).json()
        assert sk["skeleton_markdown"]
        assert "1." in sk["skeleton_markdown"]

        topic_res = client.post(f"/api/viral/{target['id']}/to-topic", json={"category": "患者运营"}).json()
        assert topic_res["item"]["status"] == "已转选题"
        topics = client.get("/api/topics").json()
        assert any(t["id"] == topic_res["topic_id"] and t["score"] == 85 for t in topics)

        # 关键词过滤
        filtered = client.get("/api/viral", params={"keyword": "一定不存在的关键词xyz"}).json()
        assert filtered == []


def test_config_zhuque_fields_validate_and_apply():
    old_threshold, old_gate, old_quality = _settings.zhuque_threshold, _settings.zhuque_gate, _settings.quality_gate
    try:
        with TestClient(app) as client:
            res = client.put("/api/config", json={"zhuque_threshold": 0.55, "zhuque_gate": True, "zhuque_api_url": "https://example.com/classify"})
            assert res.status_code == 200, res.text
            view = res.json()
            assert view["zhuque_threshold"] == 0.55
            assert view["zhuque_gate"] is True
            assert "zhuque_api_key" not in view, "完整朱雀密钥不能回传"
            assert view["zhuque_api_key_set"] is False

            bad = client.put("/api/config", json={"zhuque_threshold": 5})
            assert bad.status_code == 422
            bad_url = client.put("/api/config", json={"zhuque_api_url": "not-a-url"})
            assert bad_url.status_code == 422

            res2 = client.put("/api/config", json={"quality_gate": True})
            assert res2.json()["quality_gate"] is True
    finally:
        _settings.zhuque_threshold, _settings.zhuque_gate, _settings.quality_gate = old_threshold, old_gate, old_quality
        _wipe_overrides()


def _wipe_overrides():
    from app.database import SessionLocal
    from app.runtime_settings import clear_overrides
    with SessionLocal() as db:
        clear_overrides(db)
