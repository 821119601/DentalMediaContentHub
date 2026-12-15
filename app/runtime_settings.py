"""系统配置页后端：运行时配置存 SQLite（app_settings 表），优先级高于 .env。

设计要点：
- get_settings() 返回的是全局缓存的同一个 Settings 对象；保存配置后原地更新其属性，
  所有服务（ai/search/image/hotlist/wechat）立即生效，无需重启。
- 密钥字段完整值只进数据库；API 返回仅带 key_set / key_tail 掩码。
- 多供应商列表存 ai_providers（JSON 数组），启用某个供应商 = 把它的 base_url/key/model
  写入生效字段。
"""
import json
import re
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .models import AppSetting

RUNTIME_KEY = "runtime"

STRING_FIELDS = {
    "ai_base_url",
    "ai_api_key",
    "ai_model",
    "ai_model_pro",
    "ai_active_provider",
    "image_api_base_url",
    "image_api_key",
    "image_model",
    "image_size",
    "search_api_url",
    "search_api_key",
    "hotlist_api_base_url",
    "hotlist_sources",
    "zhuque_api_url",
    "zhuque_api_key",
}
BOOL_FIELDS = {"image_api_enabled", "zhuque_gate", "quality_gate"}
INT_FIELDS = {"hotlist_sync_max_items", "viral_sync_max_items"}
FLOAT_FIELDS = {"zhuque_threshold"}
ENUM_FIELDS = {
    "ai_mode": {"mock", "openai"},
    "search_mode": {"mock", "tavily"},
    "hotlist_mode": {"off", "mock", "api"},
    "hotlist_provider": {"dailyhot", "newsnow"},
}

PROVIDER_MAX = 8


class ConfigValidationError(ValueError):
    pass


def _valid_http_url(url: str) -> bool:
    parsed = urlsplit((url or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _validate_payload(data: dict) -> dict:
    cleaned: dict = {}
    for key, value in data.items():
        if key == "ai_providers":
            if not isinstance(value, list):
                raise ConfigValidationError("ai_providers 必须是数组")
            if len(value) > PROVIDER_MAX:
                raise ConfigValidationError(f"供应商最多 {PROVIDER_MAX} 个")
            providers = []
            for item in value:
                if not isinstance(item, dict):
                    raise ConfigValidationError("供应商条目格式有误")
                base_url = str(item.get("base_url") or "").strip()
                if base_url and not _valid_http_url(base_url):
                    raise ConfigValidationError(f"供应商 {item.get('name') or ''} 的 Base URL 必须是 http/https 地址")
                providers.append(
                    {
                        "id": re.sub(r"[^a-zA-Z0-9_-]", "", str(item.get("id") or ""))[:40] or f"p_{len(providers) + 1}",
                        "name": str(item.get("name") or "").strip()[:60] or "未命名供应商",
                        "base_url": base_url[:300],
                        "api_key": str(item.get("api_key") or ""),
                        "models": [str(m)[:120] for m in (item.get("models") or []) if str(m).strip()][:60],
                        "model": str(item.get("model") or "").strip()[:120],
                    }
                )
            cleaned["ai_providers"] = providers
            continue
        if key in ENUM_FIELDS:
            if value not in ENUM_FIELDS[key]:
                raise ConfigValidationError(f"{key} 只能是：{' / '.join(ENUM_FIELDS[key])}")
            cleaned[key] = value
        elif key in INT_FIELDS:
            try:
                cleaned[key] = max(1, min(50, int(value)))
            except (TypeError, ValueError):
                raise ConfigValidationError(f"{key} 必须是数字")
        elif key in FLOAT_FIELDS:
            try:
                float_value = float(value)
            except (TypeError, ValueError):
                raise ConfigValidationError(f"{key} 必须是 0.05–0.95 之间的小数")
            if not 0.05 <= float_value <= 0.95:
                raise ConfigValidationError(f"{key} 必须在 0.05–0.95 之间")
            cleaned[key] = float_value
        elif key in BOOL_FIELDS:
            cleaned[key] = bool(value)
        elif key in STRING_FIELDS:
            text_value = str(value or "")
            if key.endswith(("base_url", "api_url")) and text_value and not _valid_http_url(text_value):
                raise ConfigValidationError(f"{key} 必须是 http/https 地址")
            if key == "hotlist_sources":
                bad = [s for s in text_value.split(",") if s.strip() and not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", s.strip())]
                if bad:
                    raise ConfigValidationError("热榜来源标识只能包含字母数字下划线短横线")
            if key in ("ai_model", "ai_model_pro", "image_model"):
                text_value = text_value.strip()[:120]
            cleaned[key] = text_value
    return cleaned


def _merge_provider_secrets(new_providers: list[dict], old_providers: list[dict]) -> list[dict]:
    """前端对已配置密钥回传空串表示“保持不变”，按 id 继承旧密钥。"""
    old_by_id = {p.get("id"): p for p in old_providers if isinstance(p, dict)}
    for provider in new_providers:
        if not provider.get("api_key"):
            provider["api_key"] = (old_by_id.get(provider.get("id")) or {}).get("api_key", "")
    return new_providers


def load_overrides(db: Session) -> dict:
    row = db.get(AppSetting, RUNTIME_KEY)
    if not row:
        return {}
    try:
        data = json.loads(row.value or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def save_overrides(db: Session, data: dict) -> dict:
    cleaned = _validate_payload(data)
    old = load_overrides(db)
    if "ai_providers" in cleaned:
        cleaned["ai_providers"] = _merge_provider_secrets(cleaned["ai_providers"], old.get("ai_providers") or [])
    for key in ("ai_api_key", "image_api_key", "search_api_key", "zhuque_api_key"):
        if key in cleaned and cleaned[key] == "":
            cleaned.pop(key)  # 空串 = 保持现有密钥不变（清空请置 null）
        elif key in cleaned and cleaned[key] is None:
            cleaned[key] = ""
    merged = {**old, **cleaned}
    merged = {k: v for k, v in merged.items() if v is not None}
    row = db.get(AppSetting, RUNTIME_KEY)
    if not row:
        row = AppSetting(key=RUNTIME_KEY, value=json.dumps(merged, ensure_ascii=False))
        db.add(row)
    else:
        row.value = json.dumps(merged, ensure_ascii=False)
    db.commit()
    apply_overrides(merged)
    return merged


def apply_overrides(overrides: dict) -> None:
    """把 DB 配置原地应用到全局缓存的 Settings 对象（立即生效）。"""
    settings = get_settings()
    known_fields = set(type(settings).model_fields)
    for key, value in overrides.items():
        if key == "ai_providers" or key not in known_fields:
            continue
        if key in STRING_FIELDS or key in ENUM_FIELDS:
            setattr(settings, key, str(value))
        elif key in BOOL_FIELDS:
            setattr(settings, key, bool(value))
        elif key in FLOAT_FIELDS:
            try:
                setattr(settings, key, float(value))
            except (TypeError, ValueError):
                pass
        elif key in INT_FIELDS:
            try:
                setattr(settings, key, int(value))
            except (TypeError, ValueError):
                pass


def apply_saved_config_to_settings(db: Session) -> None:
    apply_overrides(load_overrides(db))


def clear_overrides(db: Session) -> None:
    """清空运行时配置（恢复 .env 默认）。测试与“重置”场景使用。"""
    row = db.get(AppSetting, RUNTIME_KEY)
    if row:
        db.delete(row)
        db.commit()


def adopt_current_provider(db: Session) -> dict:
    """把当前生效的 AI 配置（Base URL/Key/模型）收编为一张供应商卡片。

    密钥在服务端从生效配置复制，绝不回传前端。同 Base URL 的已有供应商会被更新。
    """
    from urllib.parse import urlsplit

    settings = get_settings()
    base_url = (settings.ai_base_url or "").strip()
    if not base_url or not _valid_http_url(base_url):
        raise ConfigValidationError("当前生效 Base URL 为空或无效，请先在上方保存 AI 配置")
    overrides = load_overrides(db)
    providers = [p for p in (overrides.get("ai_providers") or []) if isinstance(p, dict)]
    host = (urlsplit(base_url).hostname or "provider").replace(".", "-")
    pid = f"p_{host}"[:40]
    entry = {
        "id": pid,
        "name": host,
        "base_url": base_url,
        "api_key": settings.ai_api_key or "",
        "models": [],
        "model": (settings.ai_model or "").strip(),
    }
    for idx, p in enumerate(providers):
        if p.get("id") == pid or (p.get("base_url") or "").rstrip("/") == base_url.rstrip("/"):
            providers[idx] = {**p, **entry, "api_key": settings.ai_api_key or p.get("api_key", "")}
            break
    else:
        providers.append(entry)
    save_overrides(db, {"ai_providers": providers, "ai_active_provider": pid})
    return load_overrides(db)


def _mask(secret: str) -> dict:
    return {"set": bool(secret), "tail": (secret or "")[-4:] if secret else ""}


def build_config_view(db: Session) -> dict:
    settings = get_settings()
    overrides = load_overrides(db)
    providers = []
    active_id = overrides.get("ai_active_provider") or ""
    for p in overrides.get("ai_providers") or []:
        masked = _mask(p.get("api_key", ""))
        providers.append(
            {
                "id": p.get("id", ""),
                "name": p.get("name", ""),
                "base_url": p.get("base_url", ""),
                "models": p.get("models", []),
                "model": p.get("model", ""),
                "active": p.get("id") == active_id,
                "key_set": masked["set"],
                "key_tail": masked["tail"],
            }
        )
    return {
        "ai_mode": settings.ai_mode,
        "ai_base_url": settings.ai_base_url,
        "ai_model": settings.ai_model,
        "ai_model_pro": settings.ai_model_pro,
        "ai_providers": providers,
        **{f"ai_api_key_{k}": v for k, v in _mask(settings.ai_api_key).items()},
        "image_api_enabled": settings.image_api_enabled,
        "image_api_base_url": settings.image_api_base_url,
        "image_model": settings.image_model,
        "image_size": settings.image_size,
        **{f"image_api_key_{k}": v for k, v in _mask(settings.image_api_key).items()},
        "search_mode": settings.search_mode,
        "search_api_url": settings.search_api_url,
        **{f"search_api_key_{k}": v for k, v in _mask(settings.search_api_key).items()},
        "hotlist_mode": settings.hotlist_mode,
        "hotlist_provider": settings.hotlist_provider,
        "hotlist_api_base_url": settings.hotlist_api_base_url,
        "hotlist_sources": settings.hotlist_sources,
        "hotlist_sync_max_items": settings.hotlist_sync_max_items,
        "zhuque_api_url": settings.zhuque_api_url,
        "zhuque_threshold": settings.zhuque_threshold,
        "zhuque_gate": settings.zhuque_gate,
        "quality_gate": settings.quality_gate,
        "viral_sync_max_items": settings.viral_sync_max_items,
        **{f"zhuque_api_key_{k}": v for k, v in _mask(settings.zhuque_api_key).items()},
    }


async def fetch_provider_models(base_url: str, api_key: str) -> list[str]:
    url = base_url.rstrip("/") + "/models"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url, headers=headers)
        if resp.status_code >= 400:
            raise RuntimeError(f"模型列表接口返回 {resp.status_code}：{resp.text[:200]}")
        payload = resp.json()
    if isinstance(payload, dict):
        items = payload.get("data") or payload.get("models") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []
    models = []
    for item in items:
        model_id = item.get("id") if isinstance(item, dict) else str(item)
        if model_id and model_id not in models:
            models.append(str(model_id))
    return sorted(models)[:200]
