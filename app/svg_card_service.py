"""公众号 SVG 互动卡片生成：基于 vendored wechat-mp-svg 模板库（MIT）。

流程：选风格模板（styles/NNN.svg）→ AI 只替换文案层（title/digest/要点），
保持全部几何、配色与 SMIL 动画不变 → 白名单校验（无 script/style/id/class）。
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .config import get_settings

SKILL_DIR = Path(__file__).resolve().parent.parent / "skills" / "wechat-mp-svg"
STYLES_DIR = SKILL_DIR / "styles"
SVG_CARDS_DIR = Path(__file__).resolve().parent.parent / "data" / "svg_cards"

_FORBIDDEN = ("<script", "<style", " id=", "class=", "<image", "<foreignobject")


def list_svg_styles() -> list[dict]:
    catalog = json.loads((STYLES_DIR / "catalog.json").read_text(encoding="utf-8"))
    return [
        {
            "id": item.get("id", ""),
            "name": item.get("name", ""),
            "family": item.get("familyName", ""),
            "tagline": item.get("tagline", ""),
            "accent": item.get("accent", ""),
        }
        for item in catalog.get("items", [])
        if isinstance(item, dict) and re.fullmatch(r"\d{3}", str(item.get("id", "")))
    ]


def _load_template(style_id: str) -> str:
    if not re.fullmatch(r"\d{3}", style_id or ""):
        raise ValueError("风格编号必须是 3 位数字（如 042）")
    path = STYLES_DIR / f"{style_id}.svg"
    if not path.is_file():
        raise ValueError(f"风格 {style_id} 不存在")
    return path.read_text(encoding="utf-8")


def validate_svg(svg: str) -> str:
    text = (svg or "").strip()
    if not text.startswith("<svg") or "</svg>" not in text:
        raise ValueError("AI 输出不是有效的 SVG")
    lowered = text.lower()
    for token in _FORBIDDEN:
        if token in lowered:
            raise ValueError(f"SVG 含公众号白名单外元素：{token.strip()}")
    return text


def _content_brief(title: str, digest: str, markdown: str) -> str:
    lines: list[str] = [f"标题：{title}"]
    if (digest or "").strip():
        lines.append(f"导语：{digest.strip()[:80]}")
    points: list[str] = []
    for m in re.finditer(r"^#{2,3}\s+(.+)$", markdown or "", flags=re.MULTILINE):
        clean = re.sub(r"[`*_#>~]", "", m.group(1)).strip()
        if 4 <= len(clean) <= 20 and clean not in points:
            points.append(clean)
    for m in re.finditer(r"^\s*[-*]\s+(.+)$", markdown or "", flags=re.MULTILINE):
        clean = re.sub(r"[`*_#>~]", "", m.group(1)).strip()
        if 6 <= len(clean) <= 24 and clean not in points:
            points.append(clean)
    for idx, p in enumerate(points[:6], 1):
        lines.append(f"要点{idx}：{p}")
    return "\n".join(lines)


_FILL_RULES = """替换规则（严格遵守）：
1. 只允许修改 <text> / <tspan> 标签内的文案文字，逐条对应替换为下方材料；
2. 严禁改动任何坐标、尺寸、颜色、字体、路径、动画（animate/animateTransform 等）与标签结构；
3. 文案超长时精简到原占位文案相近的长度，不改结构；
4. 输出必须以 <svg 开头、以 </svg> 结束，不要任何解释文字或代码块标记。"""


async def generate_svg_card(title: str, digest: str, markdown: str, style_id: str) -> tuple[str, str]:
    settings = get_settings()
    template = _load_template(style_id)
    if settings.ai_mode.lower() != "openai" or not settings.ai_api_key:
        return template, "mock（示例文案，配置 AI 后按文章内容替换）"

    prompt = (
        "你是排版执行器。下面是一个微信公众号可用的 SVG 卡片模板（白名单合规）。\n"
        f"{_FILL_RULES}\n\n【模板 SVG】：\n{template}\n\n【替换材料】：\n{_content_brief(title, digest, markdown)}\n\n仅输出替换文案后的完整 SVG。"
    )
    url = settings.ai_base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": settings.ai_model,
        "temperature": 0.2,
        "max_tokens": 3000,
        "messages": [
            {"role": "system", "content": "你是精确的 SVG 文案替换器，绝不改动结构、样式与动画。"},
            {"role": "user", "content": prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(url, headers={"Authorization": f"Bearer {settings.ai_api_key}"}, json=body)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"] or ""
    start = content.find("<svg")
    end = content.rfind("</svg>")
    if start == -1 or end == -1:
        raise ValueError("AI 未返回 SVG 内容")
    svg = validate_svg(content[start : end + 6])

    SVG_CARDS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    (SVG_CARDS_DIR / f"card_{style_id}_{ts}.svg").write_text(svg, encoding="utf-8")
    return svg, settings.ai_model
