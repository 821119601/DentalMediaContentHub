import time
import httpx
from .config import get_settings

_TOKEN_CACHE: dict[str, object] = {"token": "", "expires_at": 0.0, "app_id": ""}

WECHAT_ERROR_HINTS = {
    40001: "AppSecret 无效或 access_token 已失效，请核对 .env 中的 WECHAT_APP_ID / WECHAT_APP_SECRET。",
    40007: "封面图 thumb_media_id 无效，请先上传封面图到公众号永久素材库并配置 WECHAT_DEFAULT_THUMB_MEDIA_ID。",
    40125: "WECHAT_APP_SECRET 格式错误，请检查 .env 配置。",
    40164: "当前服务器出口 IP 未加入公众号后台「IP 白名单」，请先到微信公众平台添加该 IP。",
    48001: "当前公众号无草稿箱 API 权限（个人未认证订阅号默认不开放该接口；请改用后台「一键复制公众号排版」手动粘贴，或切换已认证主体账号）。",
}


class WeChatNotConfigured(RuntimeError):
    pass


class WeChatAPIError(RuntimeError):
    pass


def _format_wechat_error(data: dict, fallback: str) -> str:
    code = data.get("errcode")
    msg = data.get("errmsg") or fallback
    hint = WECHAT_ERROR_HINTS.get(code)
    if hint:
        return f"微信接口返回 {code}：{hint}（原始信息：{msg}）"
    return f"微信接口返回 {code}：{msg}"


async def get_access_token(client: httpx.AsyncClient) -> str:
    settings = get_settings()
    if not settings.wechat_enabled:
        raise WeChatNotConfigured("微信公众号草稿箱推送未启用（WECHAT_ENABLED=false）。个人未认证账号可直接使用「一键复制公众号排版」粘贴至公众号后台。")
    if not settings.wechat_app_id or not settings.wechat_app_secret:
        raise WeChatNotConfigured("尚未配置 WECHAT_APP_ID 或 WECHAT_APP_SECRET，请在 .env 中补全后重启服务。")
    now = time.time()
    if _TOKEN_CACHE["token"] and _TOKEN_CACHE["app_id"] == settings.wechat_app_id and now < float(_TOKEN_CACHE["expires_at"]):
        return str(_TOKEN_CACHE["token"])

    url = settings.wechat_api_base.rstrip("/") + "/cgi-bin/token"
    response = await client.get(
        url,
        params={"grant_type": "client_credential", "appid": settings.wechat_app_id, "secret": settings.wechat_app_secret},
    )
    response.raise_for_status()
    data = response.json()
    if data.get("errcode"):
        raise WeChatAPIError(_format_wechat_error(data, "获取 access_token 失败"))
    token = data.get("access_token")
    if not token:
        raise WeChatAPIError("微信接口未返回有效的 access_token")
    expires_in = int(data.get("expires_in") or 7200)
    _TOKEN_CACHE.update(token=token, app_id=settings.wechat_app_id, expires_at=now + max(60, expires_in - 300))
    return str(token)


async def push_article_to_draft(
    title: str,
    digest: str,
    html_content: str,
    existing_media_id: str = "",
    thumb_media_id: str | None = None,
    author: str | None = None,
) -> tuple[str, str]:
    """Push an approved article to the WeChat Official Account draft box (create or update)."""
    settings = get_settings()
    resolved_thumb = (thumb_media_id or settings.wechat_default_thumb_media_id or "").strip()
    if not settings.wechat_enabled:
        raise WeChatNotConfigured("微信公众号草稿箱推送未启用（WECHAT_ENABLED=false）。个人未认证账号请直接使用「一键复制公众号排版」。")
    if not resolved_thumb:
        raise WeChatNotConfigured("微信草稿箱接口要求必填封面图素材 ID（WECHAT_DEFAULT_THUMB_MEDIA_ID）。")

    article_payload = {
        "title": (title or "")[:64],
        "author": (author or settings.wechat_author or "牙科经营者内参")[:16],
        "digest": (digest or "")[:120],
        "content": html_content,
        "thumb_media_id": resolved_thumb,
        "need_open_comment": 1,
        "only_fans_can_comment": 0,
    }

    async with httpx.AsyncClient(timeout=30) as client:
        token = await get_access_token(client)
        base = settings.wechat_api_base.rstrip("/")
        if existing_media_id:
            url = f"{base}/cgi-bin/draft/update"
            body = {"media_id": existing_media_id, "index": 0, "articles": article_payload}
            response = await client.post(url, params={"access_token": token}, json=body)
            response.raise_for_status()
            data = response.json()
            if data.get("errcode"):
                raise WeChatAPIError(_format_wechat_error(data, "更新公众号草稿失败"))
            return existing_media_id, "updated"

        url = f"{base}/cgi-bin/draft/add"
        response = await client.post(url, params={"access_token": token}, json={"articles": [article_payload]})
        response.raise_for_status()
        data = response.json()
        if data.get("errcode"):
            raise WeChatAPIError(_format_wechat_error(data, "创建公众号草稿失败"))
        media_id = str(data.get("media_id") or "")
        if not media_id:
            raise WeChatAPIError("微信草稿箱接口未返回 media_id")
        return media_id, "created"
