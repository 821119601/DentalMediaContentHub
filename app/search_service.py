import hashlib
import re
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from difflib import SequenceMatcher
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from zoneinfo import ZoneInfo
import httpx
from .config import get_settings


class SearchNotConfigured(RuntimeError):
    pass


class SearchBudgetExceeded(RuntimeError):
    pass


class SearchProviderError(RuntimeError):
    pass


def normalize_url(url: str) -> str:
    try:
        parts = urlsplit(url.strip())
        scheme = parts.scheme.lower() or "https"
        host = (parts.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        port = parts.port
        if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            netloc = f"{host}:{port}"
        else:
            netloc = host
        path = re.sub(r"/{2,}", "/", parts.path or "/").rstrip("/") or "/"
        ignored = {"spm", "from", "scene", "clicktime", "enterid", "chksm", "ref", "source", "share", "sharefrom", "isappinstalled", "gclid", "fbclid", "igshid", "mc_cid", "mc_eid"}
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith(("utm_", "mc_", "pk_")) and k.lower() not in ignored]
        return urlunsplit((scheme, netloc, path, urlencode(sorted(query)), ""))
    except Exception:
        return url.strip().split("#", 1)[0]


def _clean_domain(domain: str) -> str:
    return (domain or "").strip().lower().lstrip(".")


def host_allowed(url: str, domains: list[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return False
    cleaned = [_clean_domain(d) for d in domains]
    return any(d and (host == d or host.endswith("." + d)) for d in cleaned)


def publisher_for_result(url: str, text: str, sources: list[dict]) -> str | None:
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return None
    searchable = text.casefold()
    for source in sources:
        domains = [_clean_domain(d) for d in source.get("domains", [])]
        aliases = [a.strip() for a in source.get("aliases", []) if a and a.strip()]
        if any(d and d != "mp.weixin.qq.com" and (host == d or host.endswith("." + d)) for d in domains):
            return source["name"]
        if host == "mp.weixin.qq.com" and any(alias.casefold() in searchable for alias in aliases):
            return source["name"]
    return None


def is_near_duplicate(title: str, existing: list[str]) -> bool:
    normalized = re.sub(r"[\W_]+", "", title.casefold())
    return any(SequenceMatcher(None, normalized, re.sub(r"[\W_]+", "", item.casefold())).ratio() >= 0.9 for item in existing if item)


def is_dental_relevant(url: str, title: str, snippet: str) -> bool:
    searchable = f"{url} {title} {snippet}".casefold()
    terms = ("口腔", "牙科", "齿科", "牙医", "牙齿", "种植牙", "正畸", "dental", "dentistry", "odontology", "oral health", "oral care")
    return any(term in searchable for term in terms)


def _stable_mock_id(seed: str) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def mock_search(query: str, topic: str, scope: str = "benchmark") -> list[dict]:
    scope_label = "对标媒体" if scope == "benchmark" else "全网补充"
    return [
        {"title": f"Mock 搜索演示：{topic}｜行业报道角度示例", "url": f"https://example.invalid/mock/{_stable_mock_id(query + ':' + scope)}", "published_at": "", "summary": "模拟搜索结果，仅用于验证研究卡片和文章工作流，不代表真实媒体报道或事实来源。", "publisher": "Mock 模拟来源", "query": query, "source_scope": scope, "scope_label": scope_label, "is_mock": True},
        {"title": f"Mock 检索样例：{topic}｜经营者关注点示例", "url": f"https://example.invalid/mock/{_stable_mock_id(query + ':' + scope + ':alt')}", "published_at": "", "summary": "Mock 模式样例片段；配置真实搜索服务并核对原始页面后，才能作为行业资讯依据。", "publisher": "Mock 模拟来源", "query": query, "source_scope": scope, "scope_label": scope_label, "is_mock": True},
    ]


async def search(query: str, topic: str, sources: list[dict], mode: str | None = None, scope: str = "benchmark") -> tuple[list[dict], str, int]:
    settings = get_settings()
    mode = (mode or settings.search_mode).lower()
    if scope not in {"benchmark", "web"}:
        raise SearchProviderError(f"不支持的检索范围：{scope}")
    if mode == "mock":
        return mock_search(query, topic, scope), "mock", 0
    if mode != "tavily":
        raise SearchProviderError(f"不支持的搜索服务：{mode}")
    if not settings.search_api_key:
        raise SearchNotConfigured("已选择 Tavily，但尚未配置 SEARCH_API_KEY。可在 .env 中添加密钥，或选择 Mock 模式体验流程。")
    domains = sorted({_clean_domain(d) for source in sources if source.get("enabled", True) for d in source.get("domains", []) if _clean_domain(d)})
    if scope == "benchmark" and not domains:
        raise SearchProviderError("没有启用的牙科媒体或公众号来源域名")
    today = datetime.now(ZoneInfo(settings.timezone)).date() if settings.timezone else date.today()
    start_date = (today - timedelta(days=max(1, settings.search_window_days))).isoformat()
    try:
        request_body = {
            "query": query,
            "search_depth": "basic",
            "topic": "general",
            "max_results": max(1, min(settings.search_max_results, 10)),
            "language": "zh",
            "include_published_date": True,
            "start_date": start_date,
            "end_date": today.isoformat(),
            "filter_by_published_date": False,
            "include_raw_content": False,
            "include_answer": False,
            "include_usage": True,
        }
        if scope == "benchmark":
            request_body["include_domains"] = domains
            request_body["include_domains_mode"] = "restrict"
        async with httpx.AsyncClient(timeout=max(5, min(settings.search_timeout_seconds, 180))) as client:
            response = await client.post(settings.search_api_url, headers={"Authorization": f"Bearer {settings.search_api_key}"}, json=request_body)
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise SearchProviderError(f"Tavily 返回 HTTP {exc.response.status_code}") from exc
    except (httpx.RequestError, ValueError) as exc:
        raise SearchProviderError(f"无法连接或解析 Tavily 搜索结果：{exc}") from exc
    if not isinstance(payload, dict):
        raise SearchProviderError("Tavily 返回了无法识别的数据结构")
    raw_results = payload.get("results", [])
    if not isinstance(raw_results, list):
        raise SearchProviderError("Tavily 的 results 字段格式无效")
    results = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        url = item.get("url", "")
        title = item.get("title", "").strip()
        snippet = item.get("content", "").strip()
        parsed_url = urlsplit(url)
        if not title or parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            continue
        if scope == "benchmark":
            publisher = publisher_for_result(url, f"{title} {snippet}", sources)
            if not host_allowed(url, domains) or not publisher:
                continue
        else:
            if not is_dental_relevant(url, title, snippet):
                continue
            publisher = publisher_for_result(url, f"{title} {snippet}", sources) or (parsed_url.hostname.removeprefix("www.").lower())
        try:
            relevance_score = float(item.get("score") or 0)
        except (TypeError, ValueError):
            relevance_score = 0.0
        results.append({"title": title, "url": url, "published_at": item.get("published_date") or "", "summary": snippet[:1800], "publisher": publisher, "query": query, "source_scope": scope, "scope_label": "对标媒体" if scope == "benchmark" else "全网补充", "relevance_score": relevance_score, "is_mock": False})
    usage = payload.get("usage", {})
    if not isinstance(usage, dict):
        usage = {}
    try:
        credits = int(usage.get("credits", 1) or 1)
    except (TypeError, ValueError):
        credits = 1

    def sort_key(result: dict):
        try:
            published = parsedate_to_datetime(result["published_at"]).timestamp()
        except (TypeError, ValueError, OverflowError):
            try:
                published = date.fromisoformat(result["published_at"][:10]).toordinal() * 86400
            except (TypeError, ValueError):
                published = 0
        return (result["relevance_score"], published)

    results.sort(key=sort_key, reverse=True)
    return results, "tavily", credits
