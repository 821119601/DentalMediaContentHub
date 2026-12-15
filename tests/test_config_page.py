"""V3.3 系统配置页测试：运行时配置读写、密钥掩码、多供应商、模型拉取。

数据库与 mock 模式由 tests/conftest.py 统一设定；本文件只补充自身需要的初始密钥。
"""
import os

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app

_settings = get_settings()
_settings.ai_api_key = "env-key-9876"  # 密钥掩码断言的确定初始值


def _wipe_overrides():
    """清掉持久化覆盖，避免污染同进程后续测试的 lifespan 应用。"""
    from app.database import SessionLocal
    from app.runtime_settings import clear_overrides
    with SessionLocal() as db:
        clear_overrides(db)




def test_config_view_masks_secrets():
    with TestClient(app) as client:
        data = client.get("/api/config").json()
        assert "ai_api_key" not in data, "完整密钥不能出现在配置视图里"
        assert data["ai_api_key_set"] is True
        assert data["ai_api_key_tail"] == "9876"
        for key in ("ai_mode", "ai_base_url", "ai_model", "search_mode", "hotlist_mode"):
            assert key in data


def test_config_put_applies_and_persists():
    old_model = _settings.ai_model
    try:
        with TestClient(app) as client:
            res = client.put("/api/config", json={"ai_model": "deepseek-chat", "hotlist_sync_max_items": 7})
            assert res.status_code == 200
            assert res.json()["ai_model"] == "deepseek-chat"
            assert _settings.ai_model == "deepseek-chat", "保存后应立即生效"
            assert _settings.hotlist_sync_max_items == 7
            # 持久化验证：重新读取
            again = client.get("/api/config").json()
            assert again["ai_model"] == "deepseek-chat"
    finally:
        _settings.ai_model = old_model
        _settings.hotlist_sync_max_items = 10
        _wipe_overrides()


def test_config_put_rejects_bad_values():
    with TestClient(app) as client:
        assert client.put("/api/config", json={"ai_mode": "wrong"}).status_code == 422
        assert client.put("/api/config", json={"ai_base_url": "ftp://x"}).status_code == 422
        assert client.put("/api/config", json={"hotlist_sources": "bad source!"}).status_code == 422
        assert client.put("/api/config", json={"hotlist_sync_max_items": "abc"}).status_code == 422


def test_provider_secret_inheritance_and_activate():
    old = {k: getattr(_settings, k) for k in ("ai_mode", "ai_base_url", "ai_api_key", "ai_model")}
    try:
        with TestClient(app) as client:
            res = client.put("/api/config", json={"ai_providers": [
                {"id": "prov1", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "api_key": "sk-abc123", "model": "deepseek-chat", "models": ["deepseek-chat", "deepseek-reasoner"]},
            ]})
            assert res.status_code == 200
            assert res.json()["ai_providers"][0]["key_set"] is True

            # 第二次保存：Key 留空 → 继承原值（不能被清空）
            res2 = client.put("/api/config", json={"ai_providers": [
                {"id": "prov1", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "api_key": "", "model": "deepseek-chat", "models": ["deepseek-chat"]},
            ]})
            assert res2.status_code == 200

            from app.database import SessionLocal
            from app.runtime_settings import load_overrides
            with SessionLocal() as db:
                stored = load_overrides(db)
            assert stored["ai_providers"][0]["api_key"] == "sk-abc123", "空 Key 应继承旧密钥"

            act = client.post("/api/config/providers/prov1/activate")
            assert act.status_code == 200
            assert act.json()["ai_mode"] == "openai"
            assert _settings.ai_base_url == "https://api.deepseek.com/v1"
            assert _settings.ai_api_key == "sk-abc123"
            assert _settings.ai_model == "deepseek-chat"
    finally:
        for key, value in old.items():
            setattr(_settings, key, value)
        _wipe_overrides()


def test_fetch_models_with_mocked_upstream(monkeypatch):
    import app.runtime_settings as rs

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"id": "m-b"}, {"id": "m-a"}, {"id": "m-a"}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers=None):
            assert url.endswith("/models")
            return FakeResponse()

    monkeypatch.setattr(rs.httpx, "AsyncClient", FakeClient)

    import asyncio
    models = asyncio.run(rs.fetch_provider_models("https://example.invalid/v1", "sk-test"))
    assert models == ["m-a", "m-b"], "应去重并排序"

    with TestClient(app) as client:
        res = client.post("/api/config/models", json={"base_url": "https://example.invalid/v1", "api_key": "k"})
        assert res.status_code == 200
        assert res.json()["models"] == ["m-a", "m-b"]


def test_adopt_current_provider_creates_card():
    old = {k: getattr(_settings, k) for k in ("ai_mode", "ai_base_url", "ai_api_key", "ai_model")}
    try:
        with TestClient(app) as client:
            client.put("/api/config", json={
                "ai_mode": "openai",
                "ai_base_url": "https://api.example-adopt.test/v1",
                "ai_api_key": "sk-adopt-key",
                "ai_model": "adopt-model",
            })
            res = client.post("/api/config/providers/adopt-current")
            assert res.status_code == 200
            providers = res.json()["ai_providers"]
            match = [p for p in providers if p["base_url"] == "https://api.example-adopt.test/v1"]
            assert match, "应生成一张供应商卡片"
            assert match[0]["key_set"] is True
            assert match[0]["model"] == "adopt-model"
            # 幂等：再收编一次不产生重复卡片
            res2 = client.post("/api/config/providers/adopt-current")
            again = [p for p in res2.json()["ai_providers"] if p["base_url"] == "https://api.example-adopt.test/v1"]
            assert len(again) == 1
    finally:
        for key, value in old.items():
            setattr(_settings, key, value)
        _wipe_overrides()


def test_fetch_models_rejects_bad_url():
    with TestClient(app) as client:
        res = client.post("/api/config/models", json={"base_url": "javascript:alert(1)"})
        assert res.status_code == 422
