import json
import re
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import bleach
from markdown import markdown

# 外置 JSON 主题目录（元素级内联样式主题，启动时加载一次）
THEMES_JSON_DIR = Path(__file__).resolve().parent / "themes"

LAYOUT_THEMES: dict[str, dict[str, str]] = {
    "dental_teal": {
        "id": "dental_teal",
        "name": "商业青绿",
        "subtitle": "医疗行业内参专业感",
        "accent": "#0f6a5d",
        "accent_soft": "#edf7f4",
        "accent_border": "#2d9282",
        "ink": "#22302d",
        "muted": "#6a7975",
        "surface": "#f7fbf9",
        "line": "#dce9e4",
        "badge_bg": "#0f6a5d",
        "badge_ink": "#ffffff",
        "table_head_bg": "#edf7f4",
    },
    "biz_obsidian": {
        "id": "biz_obsidian",
        "name": "36氪黑金",
        "subtitle": "硬核商业评论风",
        "accent": "#182230",
        "accent_soft": "#f5f7fa",
        "accent_border": "#c98b2e",
        "ink": "#1f2630",
        "muted": "#6c7582",
        "surface": "#f8f9fb",
        "line": "#e2e6ec",
        "badge_bg": "#182230",
        "badge_ink": "#f5d08a",
        "table_head_bg": "#f1f4f8",
    },
    "editorial_minimal": {
        "id": "editorial_minimal",
        "name": "杂志极简",
        "subtitle": "克制暖灰深度阅读风",
        "accent": "#8f3f31",
        "accent_soft": "#faf6f3",
        "accent_border": "#b56352",
        "ink": "#262626",
        "muted": "#75716d",
        "surface": "#fbf9f6",
        "line": "#e8e2dc",
        "badge_bg": "#8f3f31",
        "badge_ink": "#ffffff",
        "table_head_bg": "#f5efe9",
    },
}

ALLOWED_TAGS = {
    "p", "br", "hr", "h1", "h2", "h3", "h4", "strong", "em",
    "blockquote", "ul", "ol", "li", "a", "code", "pre",
    "table", "thead", "tbody", "tr", "th", "td",
}


def normalize_theme(theme_id: str | None) -> str:
    key = (theme_id or "dental_teal").strip()
    if key in LAYOUT_THEMES or key in JSON_THEMES:
        return key
    return "dental_teal"


def _extract_style_color(style: str, props: tuple[str, ...], fallback: str = "") -> str:
    """从内联样式中提取一个颜色值（hex 或 rgb/rgba）。"""
    for prop in props:
        match = re.search(rf"(?:^|;)\s*{prop}\s*:\s*([^;]+)", style or "", flags=re.IGNORECASE)
        if match:
            color = re.search(r"(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))", match.group(1))
            if color:
                return color.group(1)
    return fallback


def _is_dark_color(color: str) -> bool:
    hex_match = re.fullmatch(r"#([0-9a-fA-F]{6})", color or "")
    if not hex_match:
        return False
    value = hex_match.group(1)
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def _derive_json_tokens(theme_id: str, styles: dict) -> dict:
    """把元素级样式主题映射为传统 token 字典，供设备合集等复用 token 的渲染器使用。"""
    container_bg = _extract_style_color(styles.get("container"), ("background-color", "background"))
    accent = _extract_style_color(styles.get("h2") or styles.get("h4") or styles.get("strong"), ("color",), "#0f6a5d")
    ink = _extract_style_color(styles.get("h1") or styles.get("p"), ("color",), "#262626")
    return {
        "id": theme_id,
        "name": "",
        "subtitle": "",
        "accent": accent,
        "accent_soft": _extract_style_color(styles.get("blockquote"), ("background", "background-color"), "#f7fbf9"),
        "accent_border": _extract_style_color(styles.get("blockquote"), ("border-left",), accent),
        "ink": ink,
        "muted": _extract_style_color(styles.get("em"), ("color",), ink),
        "surface": _extract_style_color(styles.get("pre"), ("background", "background-color"), "#f7fbf9"),
        "line": _extract_style_color(styles.get("td"), ("border-bottom", "border"), "#dce9e4"),
        "badge_bg": accent,
        "badge_ink": container_bg if (container_bg and _is_dark_color(container_bg)) else "#ffffff",
        "table_head_bg": _extract_style_color(styles.get("th"), ("background", "background-color"), "#f1f4f8"),
    }


def _load_json_themes() -> dict[str, dict]:
    if not THEMES_JSON_DIR.is_dir():
        return {}
    loaded: dict[str, dict] = {}
    for path in sorted(THEMES_JSON_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        styles = data.get("styles") if isinstance(data, dict) else None
        theme_id = str(data.get("id") or path.stem).strip() if isinstance(data, dict) else ""
        if not isinstance(styles, dict) or not theme_id:
            continue
        tokens = _derive_json_tokens(theme_id, styles)
        tokens["name"] = str(data.get("name") or theme_id)
        tokens["subtitle"] = str(data.get("description") or "")
        tokens["category"] = str(data.get("category") or "")
        tokens["element_styles"] = {k: v for k, v in styles.items() if isinstance(v, str)}
        # 容器暗色底的公众号不可用（贴进去是黑块），标记后由前端折叠展示
        container_bg = _extract_style_color(tokens["element_styles"].get("container"), ("background-color", "background"))
        tokens["dark"] = bool(container_bg and _is_dark_color(container_bg))
        loaded[theme_id] = tokens
    return loaded


JSON_THEMES = _load_json_themes()

# ---- 版式风味：让文档骨架（头部/编号/导读/来源）随主题变化，而不只是配色 ----
FLAVOR_CLASSIC = "classic"    # 眉题 + 大标题 + 数字徽章 + 导读卡（内置主题的既有骨架）
FLAVOR_MAGAZINE = "magazine"  # 居中刊头 + “01 ·”文字编号 + 细线导读 + 装饰引号
FLAVOR_TERMINAL = "terminal"  # “// 注释”刊头 + “$ ”提示符编号 + 竖条导读 + 等宽来源框
FLAVOR_ZEN = "zen"            # 无编号纯元素样式 + 浅底圆角导读 + 无框来源列表

_FLAVOR_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (FLAVOR_TERMINAL, ("terminal", "mono", "code", "cyber", "编辑器", "终端", "赛博", "代码", "极客", "暗夜")),
    (FLAVOR_MAGAZINE, ("magazine", "news", "报纸", "新闻纸", "杂志", "人文", "历史", "文学", "哲思", "商务", "先锋", "现代主义", "金属")),
    (FLAVOR_ZEN, ("zen", "minimal", "notion", "medium", "留白", "极简", "随笔", "生活", "温柔", "浪漫", "诗意", "清新", "水墨", "冰川", "海洋", "樱花", "日落", "薰衣草", "薄荷", "马卡龙", "咖啡", "护眼", "克制的黑白灰", "无干扰")),
)
_FLAVOR_OVERRIDES = {"stripe": FLAVOR_MAGAZINE, "bauhaus": FLAVOR_MAGAZINE, "ink": FLAVOR_ZEN}


FLAVOR_SET = {FLAVOR_CLASSIC, FLAVOR_MAGAZINE, FLAVOR_TERMINAL, FLAVOR_ZEN}


def normalize_flavor(flavor: str | None) -> str:
    """'' / None = 跟随主题默认风味；其余必须是四种已知风味之一。"""
    candidate = (flavor or "").strip().lower()
    return candidate if candidate in FLAVOR_SET else ""


def theme_flavor(theme_id: str | None) -> str:
    key = normalize_theme(theme_id)
    if key in LAYOUT_THEMES or key not in JSON_THEMES:
        return FLAVOR_CLASSIC
    if key in _FLAVOR_OVERRIDES:
        return _FLAVOR_OVERRIDES[key]
    tokens = JSON_THEMES[key]
    haystack = f'{key} {tokens.get("name", "")} {tokens.get("subtitle", "")} {tokens.get("category", "")}'.lower()
    for flavor, words in _FLAVOR_KEYWORDS:
        if any(word in haystack for word in words):
            return flavor
    return FLAVOR_CLASSIC


def resolve_theme(theme_id: str | None) -> dict[str, str]:
    """返回主题 token 字典：内置主题原样返回，JSON 主题返回推导 token（不含 element_styles）。

    注意：暗色主题返回的是“忠实原主题”的 token（浅色文字），只适合自带暗色容器底的文章预览；
    白底渲染器（设备合集、导出页）请使用 resolve_theme_on_light。
    """
    key = normalize_theme(theme_id)
    if key in LAYOUT_THEMES:
        return LAYOUT_THEMES[key]
    return {k: v for k, v in JSON_THEMES[key].items() if k != "element_styles"}


def _color_luminance(color: str) -> float | None:
    hex_match = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", color or "")
    if not hex_match:
        return None
    value = hex_match.group(1)
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b


def _pick_readable_color(styles: dict, keys: tuple[str, ...], lo: float = 25.0, hi: float = 185.0, fallback: str = "#0f6a5d") -> str:
    """在若干元素的 color 里挑一个白底上可读的颜色（亮度在 [lo, hi] 区间）。"""
    for key in keys:
        color = _extract_style_color(styles.get(key), ("color",))
        lum = _color_luminance(color)
        if color and lum is not None and lo <= lum <= hi:
            return color
    return fallback


def _pick_dark_color(styles: dict, keys: tuple[str, ...], fallback: str = "#262626") -> str:
    for key in keys:
        color = _extract_style_color(styles.get(key), ("color",))
        lum = _color_luminance(color)
        if color and lum is not None and lum < 128:
            return color
    return fallback


def _is_light_bg(color: str) -> bool:
    lum = _color_luminance(color)
    return lum is None or lum >= 200


def resolve_theme_on_light(theme_id: str | None) -> dict[str, str]:
    """白底渲染器专用 token：暗色主题自动替换为白底可读的等价配色；浅色主题原样返回。"""
    key = normalize_theme(theme_id)
    if key in LAYOUT_THEMES:
        return LAYOUT_THEMES[key]
    tokens = resolve_theme(key)
    if not tokens.get("dark"):
        return tokens
    styles = JSON_THEMES[key].get("element_styles") or {}
    accent = _pick_readable_color(styles, ("h4", "strong", "a", "h3", "h2"))
    blockquote_bg = _extract_style_color(styles.get("blockquote"), ("background", "background-color"))
    pre_bg = _extract_style_color(styles.get("pre"), ("background", "background-color"))
    th_bg = _extract_style_color(styles.get("th"), ("background", "background-color"))
    em_color = _extract_style_color(styles.get("em"), ("color",))
    em_lum = _color_luminance(em_color)
    sanitized = dict(tokens)
    sanitized.update(
        {
            "accent": accent,
            "ink": _pick_dark_color(styles, ("strong", "p", "h4")),
            "muted": em_color if (em_lum is not None and em_lum < 180) else "#6a7975",
            "accent_soft": blockquote_bg if _is_light_bg(blockquote_bg) else "#f5f6f7",
            "accent_border": accent,
            "surface": pre_bg if _is_light_bg(pre_bg) else "#f8f9fa",
            "table_head_bg": th_bg if _is_light_bg(th_bg) else "#f1f4f8",
            "badge_bg": accent,
            "badge_ink": "#ffffff",
        }
    )
    return sanitized


def _strip_color_decls(style: str) -> str:
    """剥掉内联样式中的 color 声明（保留其余），让文字继承父容器（如引用块）配色。"""
    cleaned = re.sub(r"(?:^|;)\s*color\s*:[^;]+", "", style or "", flags=re.IGNORECASE)
    return cleaned.strip().lstrip(";").strip()


def _theme_element_styles(theme_id: str | None) -> dict[str, str]:
    key = normalize_theme(theme_id)
    if key in LAYOUT_THEMES or key not in JSON_THEMES:
        return {}
    return JSON_THEMES[key].get("element_styles") or {}


def list_themes() -> list[dict[str, str]]:
    items = [
        {"id": t["id"], "name": t["name"], "subtitle": t["subtitle"], "accent": t["accent"], "builtin": True, "dark": False}
        for t in LAYOUT_THEMES.values()
    ]
    json_items = [
        {"id": t["id"], "name": t["name"], "subtitle": t["subtitle"], "accent": t["accent"], "builtin": False, "dark": bool(t.get("dark"))}
        for t in JSON_THEMES.values()
    ]
    # 浅色（公众号可用）在前，暗色沉底
    items += sorted(json_items, key=lambda x: x["dark"])
    return items


def _is_safe_http_url(url: str) -> bool:
    parsed = urlsplit((url or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


class _WeChatInlineStyler(HTMLParser):
    """Converts sanitized Markdown HTML into WeChat-compatible inline-styled HTML."""

    def __init__(self, theme: dict[str, str], element_styles: dict[str, str] | None = None, flavor: str = FLAVOR_CLASSIC):
        super().__init__(convert_charrefs=False)
        self.t = theme
        self.element_styles = element_styles or {}
        self.flavor = flavor
        self.out: list[str] = []
        self.h2_index = 0
        self.in_blockquote = False
        self.in_pre = False
        self.in_h1 = False
        self.h1_skipped = False

    def _tag_style(self, tag: str) -> str:
        # JSON 主题：直接使用元素级完整样式，保证原设计观感
        override = self.element_styles.get(tag)
        if override:
            if self.in_blockquote and tag in {"p", "strong", "em", "li"}:
                # 引用块内：剥离原主题 !important 颜色，让文字继承引用块自身配色，
                # 避免“正文亮色 !important”在引用底色上不可读
                return _strip_color_decls(override)
            return override
        t = self.t
        if tag == "p":
            if self.in_blockquote:
                return f"margin:0 0 8px 0;font-size:15px;line-height:1.8;color:{t['ink']};letter-spacing:0.02em;"
            return f"margin:0 0 16px 0;font-size:15.5px;line-height:1.85;color:{t['ink']};letter-spacing:0.02em;text-align:justify;"
        if tag == "h2":
            return f"margin:30px 0 14px 0;padding:0 0 8px 0;border-bottom:1px solid {t['line']};font-size:18px;font-weight:700;line-height:1.45;color:{t['accent']};letter-spacing:0.01em;"
        if tag == "h3":
            return f"margin:22px 0 10px 0;padding-left:10px;border-left:3px solid {t['accent_border']};font-size:16px;font-weight:700;line-height:1.5;color:{t['ink']};"
        if tag == "h4":
            return f"margin:18px 0 8px 0;font-size:15px;font-weight:700;line-height:1.5;color:{t['accent']};"
        if tag == "blockquote":
            return f"margin:20px 0;padding:14px 16px;background:{t['accent_soft']};border-left:4px solid {t['accent_border']};border-radius:0 8px 8px 0;color:{t['ink']};"
        if tag == "ul":
            return f"margin:12px 0 18px 0;padding-left:20px;color:{t['ink']};"
        if tag == "ol":
            return f"margin:12px 0 18px 0;padding-left:22px;color:{t['ink']};"
        if tag == "li":
            return f"margin:0 0 9px 0;font-size:15px;line-height:1.8;color:{t['ink']};"
        if tag == "strong":
            return f"font-weight:700;color:{t['ink']};"
        if tag == "em":
            return f"font-style:italic;color:{t['muted']};"
        if tag == "a":
            return f"color:{t['accent']};text-decoration:none;border-bottom:1px solid {t['accent_border']};word-break:break-all;"
        if tag == "hr":
            return f"border:0;border-top:1px solid {t['line']};margin:26px 0;"
        if tag == "code":
            if self.in_pre:
                return "font-family:Menlo,Consolas,monospace;font-size:13px;line-height:1.65;color:#24302d;"
            return f"font-family:Menlo,Consolas,monospace;font-size:13.5px;background:{t['accent_soft']};color:{t['accent']};padding:2px 6px;border-radius:4px;"
        if tag == "pre":
            return f"margin:16px 0;padding:14px;background:{t['surface']};border:1px solid {t['line']};border-radius:8px;overflow-x:auto;"
        if tag == "table":
            return f"width:100%;border-collapse:collapse;margin:18px 0;font-size:13.5px;line-height:1.6;border:1px solid {t['line']};"
        if tag == "th":
            return f"background:{t['table_head_bg']};color:{t['accent']};font-weight:700;text-align:left;padding:9px 10px;border:1px solid {t['line']};"
        if tag == "td":
            return f"padding:9px 10px;border:1px solid {t['line']};color:{t['ink']};vertical-align:top;"
        return ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        # Skip duplicate leading H1 since header already renders article title
        if tag == "h1" and not self.h1_skipped:
            self.in_h1 = True
            return
        if tag == "blockquote":
            self.in_blockquote = True
        elif tag == "pre":
            self.in_pre = True

        attr_parts = []
        for k, v in attrs:
            if tag == "a" and k == "href":
                if not _is_safe_http_url(v or ""):
                    continue
                attr_parts.append(f'href="{escape(v or "", quote=True)}"')
            elif tag == "a" and k == "title" and v:
                attr_parts.append(f'title="{escape(v, quote=True)}"')
        style = self._tag_style(tag)
        if style:
            attr_parts.append(f'style="{style}"')
        attr_str = (" " + " ".join(attr_parts)) if attr_parts else ""

        if tag == "h2":
            self.h2_index += 1
            num = f"{self.h2_index:02d}"
            if self.flavor == FLAVOR_MAGAZINE:
                prefix = (
                    f'<span style="color:{self.t["accent"]};font-weight:700;'
                    f'letter-spacing:0.08em;">{num} · </span>'
                )
                self.out.append(f"<h2{attr_str}>{prefix}")
                return
            if self.flavor == FLAVOR_TERMINAL:
                prefix = (
                    f'<span style="color:{self.t["accent"]};font-weight:700;'
                    f'font-family:Menlo,Consolas,monospace;">$ </span>'
                )
                self.out.append(f"<h2{attr_str}>{prefix}")
                return
            if self.flavor == FLAVOR_ZEN:
                self.out.append(f"<h2{attr_str}>")
                return
            badge = (
                f'<span style="display:inline-block;margin-right:8px;padding:1px 7px;border-radius:4px;'
                f'background:{self.t["badge_bg"]};color:{self.t["badge_ink"]};font-size:12px;'
                f'font-weight:700;vertical-align:1px;letter-spacing:0.04em;">{num}</span>'
            )
            self.out.append(f"<h2{attr_str}>{badge}")
            return

        if tag == "blockquote" and self.flavor in (FLAVOR_MAGAZINE, FLAVOR_TERMINAL):
            # 杂志/终端风味：给引用块加装饰引号，增强版式识别度
            self.out.append(f'<span style="color:{self.t["accent"]};font-size:18px;font-weight:700;">“ </span>')

        if tag in {"br", "hr"}:
            self.out.append(f"<{tag}{attr_str} />")
            return
        self.out.append(f"<{tag}{attr_str}>")

    def handle_endtag(self, tag: str):
        if tag == "h1" and self.in_h1:
            self.in_h1 = False
            self.h1_skipped = True
            return
        if tag == "blockquote":
            self.in_blockquote = False
        elif tag == "pre":
            self.in_pre = False
        if tag not in {"br", "hr"}:
            self.out.append(f"</{tag}>")

    def handle_data(self, data: str):
        if self.in_h1:
            return
        self.out.append(data)

    def handle_entityref(self, name: str):
        if not self.in_h1:
            self.out.append(f"&{name};")

    def handle_charref(self, name: str):
        if not self.in_h1:
            self.out.append(f"&#{name};")


def render_wechat_fragment(
    title: str,
    digest: str,
    markdown_text: str,
    sources: list[dict] | None = None,
    theme_id: str | None = None,
    include_title_block: bool = True,
    flavor: str | None = None,
) -> str:
    """Return a pure WeChat-ready inline-CSS HTML fragment (<section>...</section>)."""
    t = resolve_theme(theme_id)
    raw_html = markdown(markdown_text or "", extensions=["extra", "sane_lists"])
    cleaned = bleach.clean(
        raw_html,
        tags=ALLOWED_TAGS,
        attributes={"a": ["href", "title"]},
        protocols={"http", "https", "mailto"},
        strip=True,
    )
    flavor_key = normalize_flavor(flavor) or theme_flavor(theme_id)
    styler = _WeChatInlineStyler(t, element_styles=_theme_element_styles(theme_id), flavor=flavor_key)
    styler.feed(cleaned)
    body_html = "".join(styler.out)
    flavor = styler.flavor

    header_html = ""
    if include_title_block:
        if flavor == FLAVOR_MAGAZINE:
            header_html = (
                f'<section style="margin:0 0 20px 0;text-align:center;">'
                f'<p style="margin:0 0 10px 0;font-size:11px;font-weight:700;letter-spacing:0.3em;color:{t["muted"]};text-transform:uppercase;">牙科经营者内参 · 商业观察</p>'
                f'<h1 style="margin:0;font-size:22px;font-weight:700;line-height:1.5;color:{t["ink"]};">{escape(title or "")}</h1>'
                f'<p style="margin:14px auto 0 auto;width:56px;border-top:2px solid {t["accent"]};"></p>'
                f"</section>"
            )
        elif flavor == FLAVOR_TERMINAL:
            header_html = (
                f'<section style="margin:0 0 20px 0;">'
                f'<p style="margin:0 0 8px 0;font-size:12px;color:{t["muted"]};font-family:Menlo,Consolas,monospace;">// 牙科经营者内参 · 商业观察</p>'
                f'<h1 style="margin:0;font-size:22px;font-weight:700;line-height:1.4;color:{t["ink"]};">{escape(title or "")}</h1>'
                f"</section>"
            )
        elif flavor == FLAVOR_ZEN:
            header_html = (
                f'<section style="margin:0 0 22px 0;">'
                f'<p style="margin:0 0 10px 0;font-size:10.5px;font-weight:400;letter-spacing:0.22em;color:{t["muted"]};text-transform:uppercase;">牙科经营者内参 · 商业观察</p>'
                f'<h1 style="margin:0;font-size:21px;font-weight:600;line-height:1.5;color:{t["ink"]};">{escape(title or "")}</h1>'
                f"</section>"
            )
        else:
            header_html = (
                f'<section style="margin:0 0 20px 0;">'
                f'<p style="margin:0 0 8px 0;font-size:11px;font-weight:700;letter-spacing:0.14em;color:{t["accent"]};text-transform:uppercase;">牙科经营者内参 · 商业观察</p>'
                f'<h1 style="margin:0;font-size:22px;font-weight:700;line-height:1.4;color:{t["ink"]};">{escape(title or "")}</h1>'
                f"</section>"
            )

    digest_html = ""
    if (digest or "").strip():
        digest_text = escape(digest.strip())
        if flavor == FLAVOR_MAGAZINE:
            digest_html = (
                f'<section style="margin:0 0 24px 0;padding:14px 4px;border-top:1px solid {t["line"]};border-bottom:1px solid {t["line"]};text-align:center;">'
                f'<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.2em;color:{t["accent"]};">核 心 导 读</p>'
                f'<p style="margin:0;font-size:14px;line-height:1.8;color:{t["ink"]};">{digest_text}</p>'
                f"</section>"
            )
        elif flavor == FLAVOR_TERMINAL:
            digest_html = (
                f'<section style="margin:0 0 24px 0;padding:10px 14px;border-left:4px solid {t["accent"]};background:{t["surface"]};">'
                f'<p style="margin:0 0 4px 0;font-size:11px;font-weight:700;color:{t["accent"]};font-family:Menlo,Consolas,monospace;">&gt;&gt; 核心导读</p>'
                f'<p style="margin:0;font-size:13.5px;line-height:1.75;color:{t["ink"]};">{digest_text}</p>'
                f"</section>"
            )
        elif flavor == FLAVOR_ZEN:
            digest_html = (
                f'<section style="margin:0 0 24px 0;padding:14px 16px;background:{t["accent_soft"]};border-radius:10px;">'
                f'<p style="margin:0 0 6px 0;font-size:11px;letter-spacing:0.12em;color:{t["muted"]};">核心导读</p>'
                f'<p style="margin:0;font-size:14px;line-height:1.8;color:{t["ink"]};">{digest_text}</p>'
                f"</section>"
            )
        else:
            digest_html = (
                f'<section style="margin:0 0 24px 0;padding:15px 16px;background:{t["surface"]};'
                f'border:1px solid {t["line"]};border-top:3px solid {t["accent_border"]};border-radius:8px;">'
                f'<p style="margin:0 0 6px 0;font-size:12px;font-weight:700;color:{t["accent"]};letter-spacing:0.06em;">核心导读</p>'
                f'<p style="margin:0;font-size:14.5px;line-height:1.75;color:{t["muted"]};">{digest_text}</p>'
                f"</section>"
            )

    ref_items = []
    for idx, s in enumerate(sources or [], 1):
        s_title = escape(str(s.get("title") or ""))
        s_pub = str(s.get("publisher") or "").strip()
        pub_part = f"（{escape(s_pub)}）" if s_pub else ""
        s_url = str(s.get("url") or "").strip()
        if _is_safe_http_url(s_url):
            ref_items.append(
                f'<li style="margin:0 0 7px 0;font-size:13px;line-height:1.7;color:{t["muted"]};">'
                f'<a href="{escape(s_url, quote=True)}" style="color:{t["accent"]};text-decoration:none;border-bottom:1px solid {t["line"]};">{s_title}</a>{pub_part}</li>'
            )
        else:
            ref_items.append(
                f'<li style="margin:0 0 7px 0;font-size:13px;line-height:1.7;color:{t["muted"]};">{s_title}{pub_part}</li>'
            )

    if ref_items:
        if flavor == FLAVOR_TERMINAL:
            refs_html = (
                f'<section style="margin:30px 0 0 0;padding:12px 14px;border:1px dashed {t["line"]};border-radius:6px;font-family:Menlo,Consolas,monospace;">'
                f'<p style="margin:0 0 8px 0;font-size:12px;font-weight:700;color:{t["accent"]};">## 参考来源</p>'
                f'<ol style="margin:0;padding-left:18px;">{"".join(ref_items)}</ol>'
                f"</section>"
            )
        elif flavor == FLAVOR_ZEN:
            refs_html = (
                f'<section style="margin:28px 0 0 0;padding:14px 2px 0 2px;border-top:1px solid {t["line"]};">'
                f'<p style="margin:0 0 8px 0;font-size:11px;letter-spacing:0.12em;color:{t["muted"]};">参考来源</p>'
                f'<ol style="margin:0;padding-left:18px;">{"".join(ref_items)}</ol>'
                f"</section>"
            )
        else:
            refs_html = (
                f'<section style="margin:30px 0 0 0;padding:16px;background:{t["surface"]};border:1px solid {t["line"]};border-radius:8px;">'
                f'<p style="margin:0 0 10px 0;font-size:13px;font-weight:700;color:{t["accent"]};letter-spacing:0.04em;">参考来源</p>'
                f'<ol style="margin:0;padding-left:18px;">{"".join(ref_items)}</ol>'
                f"</section>"
            )
    else:
        refs_html = (
            f'<section style="margin:28px 0 0 0;padding:12px 14px;background:{t["surface"]};border:1px dashed {t["line"]};border-radius:8px;">'
            f'<p style="margin:0;font-size:12.5px;line-height:1.7;color:{t["muted"]};"><em>编辑提示：尚未添加来源，请补充并核实后再发布。</em></p>'
            f"</section>"
        )

    return (
        f'<section style="max-width:680px;margin:0 auto;padding:8px 4px;'
        f"font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;"
        f'color:{t["ink"]};box-sizing:border-box;">'
        f"{header_html}{digest_html}{body_html}{refs_html}"
        f"</section>"
    )


def render_wechat_document(
    title: str,
    digest: str,
    markdown_text: str,
    sources: list[dict] | None = None,
    theme_id: str | None = None,
    flavor: str | None = None,
) -> str:
    """Return a standalone HTML document wrapping the WeChat inline-CSS fragment."""
    fragment = render_wechat_fragment(title, digest, markdown_text, sources, theme_id=theme_id, include_title_block=True, flavor=flavor)
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title or '')}</title></head>"
        '<body style="margin:0;padding:24px 16px;background:#ffffff;">'
        f"{fragment}</body></html>"
    )
