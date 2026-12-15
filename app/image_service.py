import base64
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
import httpx
from .config import get_settings
from .wechat_formatter import normalize_theme

GENERATED_IMAGES_DIR = Path(__file__).resolve().parent.parent / "data" / "generated_images"
PROMPT_TEMPLATES_PATH = Path(__file__).resolve().parent / "prompts" / "image_cover_prompts.json"

# 栏目/文体 → 视觉母题（让封面图与文章主题强相关，而不是通用配图）
STYLE_MOTIFS: dict[str, dict[str, str]] = {
    "industry_deep": {
        "motif": "a modern dental clinic rendered as a layered cross-section inside a city block, translucent panels revealing the business mechanics underneath",
        "zh": "行业格局剖面",
    },
    "clinic_math": {
        "motif": "a dental chair beside a rising cash-flow chart, a ledger book and calculator on the desk, hourglass marking chair turnover time",
        "zh": "经营账本",
    },
    "decision_pitfalls": {
        "motif": "two diverging paths at a crossroads, one blocked by warning signs and tangled wires, the other clear and lit",
        "zh": "决策岔路",
    },
    "policy_digest": {
        "motif": "an official document with a seal, a folded newspaper and a checklist floating above a desk, policy lines being highlighted",
        "zh": "政策文件",
    },
}
DEFAULT_MOTIF = {
    "motif": "a clean dental clinic scene with professional equipment and a calm business atmosphere",
    "zh": "口腔诊所商业场景",
}


class ImageServiceError(RuntimeError):
    pass


class ImageAPINotConfigured(ImageServiceError):
    pass


def load_prompt_templates() -> list[dict]:
    try:
        data = json.loads(PROMPT_TEMPLATES_PATH.read_text(encoding="utf-8"))
        templates = data.get("templates") or []
        return [t for t in templates if isinstance(t, dict) and t.get("scaffold")]
    except (OSError, ValueError):
        return []


def _strip_md(text: str) -> str:
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text or "")
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"[`*_#>~]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _content_keywords(markdown: str, fallbacks: list[str], limit: int = 3) -> list[str]:
    """从正文结构（标题/要点）提取中文关键词，用于让生图 prompt 贴合内容。"""
    candidates: list[str] = []
    for source in [fallbacks, [m.group(1) for m in re.finditer(r"^#{2,3}\s+(.+)$", markdown or "", flags=re.MULTILINE)]]:
        for item in source:
            text = _strip_md(item)[:24]
            if text and text not in candidates and len(text) >= 4:
                candidates.append(text)
            if len(candidates) >= limit:
                return candidates
    return candidates


def build_ai_cover_prompt(
    title: str,
    digest: str,
    markdown: str,
    writing_style: str | None = None,
) -> dict:
    """按文体母题 + 内容关键词 + 模板库合成封面生图提示词，返回 prompt 与所用模板信息。"""
    style_key = (writing_style or "").strip()
    motif_info = STYLE_MOTIFS.get(style_key, DEFAULT_MOTIF)
    keywords = _content_keywords(markdown, [digest, title])
    keyword_line = "、".join(keywords) if keywords else motif_info["zh"]

    style_candidates = [t for t in load_prompt_templates() if style_key in (t.get("styles") or [])]
    if not style_candidates:
        style_candidates = [t for t in load_prompt_templates() if "any" in (t.get("styles") or [])]
    if not style_candidates:
        style_candidates = load_prompt_templates()
    template = style_candidates[int(hashlib.sha256((title or "").encode("utf-8")).hexdigest()[:8], 16) % len(style_candidates)] if style_candidates else None

    scaffold = (template or {}).get("scaffold") or (
        "Minimalist high-end business magazine editorial cover illustration for a dental clinic management article, "
        "clean architectural geometry, warm studio lighting, subtle teal and warm ivory palette."
    )
    constraints = (template or {}).get("constraints") or "no text, no watermark, no clutter, 16:9 widescreen composition"

    prompt = (
        f"{scaffold} "
        f"Main subject: {motif_info['motif']}. "
        f"The image should evoke the article's themes: {keyword_line} "
        f"(abstract symbolic representation only). "
        f"{constraints}."
    )
    return {
        "prompt": prompt,
        "template_id": (template or {}).get("id", "builtin_fallback"),
        "template_label": (template or {}).get("label", "内置兜底"),
        "motif": motif_info["zh"],
        "keywords": keywords,
    }


def build_visual_cards_plan(
    title: str,
    digest: str,
    markdown: str,
    theme: str | None = None,
    writing_style: str | None = None,
) -> dict:
    """Extract clean, publication-ready structured copy for 3 HD WeChat visual cards."""
    theme_id = normalize_theme(theme)
    clean_title = _strip_md(title)[:44] or "牙科经营者内参"
    clean_digest = _strip_md(digest)[:110]

    headings = [
        _strip_md(m.group(1))[:36]
        for m in re.finditer(r"^#{2,3}\s+(.+)$", markdown or "", flags=re.MULTILINE)
        if _strip_md(m.group(1))
    ]
    bullets = [
        _strip_md(m.group(1))[:48]
        for m in re.finditer(r"^\s*[-*•]\s+(.+)$", markdown or "", flags=re.MULTILINE)
        if _strip_md(m.group(1)) and "来源" not in m.group(1)
    ]
    quotes = [
        _strip_md(m.group(1))[:88]
        for m in re.finditer(r"^>\s+(.+)$", markdown or "", flags=re.MULTILINE)
        if _strip_md(m.group(1)) and "Mock" not in m.group(1)
    ]

    points: list[str] = []
    for item in headings + bullets:
        if item and item not in points:
            points.append(item)
        if len(points) >= 4:
            break
    if not points:
        sentences = [s.strip() for s in re.split(r"[。！？\n]+", _strip_md(markdown)) if len(s.strip()) >= 10]
        points = [s[:44] for s in sentences[:4]] or ["请完善正文后再生成核心要点卡"]

    sharp_quote = quotes[0] if quotes else (clean_digest or points[0])
    prompt_plan = build_ai_cover_prompt(title, digest, markdown, writing_style=writing_style)
    return {
        "theme": theme_id,
        "ai_prompt": prompt_plan["prompt"],
        "ai_prompt_template": prompt_plan["template_id"],
        "ai_prompt_template_label": prompt_plan["template_label"],
        "ai_prompt_motif": prompt_plan["motif"],
        "ai_prompt_keywords": prompt_plan["keywords"],
        "cards": [
            {
                "id": "cover",
                "label": "公众号封面头图卡（2.35:1）",
                "width": 900,
                "height": 383,
                "eyebrow": "牙科经营者内参 · 深度专栏",
                "headline": clean_title,
                "subtitle": clean_digest[:68] if clean_digest else points[0],
                "footer": "DENTAL BUSINESS INSIGHT",
            },
            {
                "id": "takeaways",
                "label": "正文核心判断信息卡（16:10）",
                "width": 900,
                "height": 560,
                "eyebrow": "一图看懂 · 核心经营判断",
                "headline": clean_title[:28],
                "points": points[:4],
                "footer": "牙科经营者内参 · 可直接复制粘贴至公众号正文",
            },
            {
                "id": "quote",
                "label": "商业金句卡片（4:3）",
                "width": 900,
                "height": 675,
                "eyebrow": "本期锐评",
                "quote": sharp_quote[:90],
                "source": f"摘自《{clean_title[:24]}》",
                "footer": "牙科经营者内参",
            },
        ],
        "ai_cover_prompt": prompt_plan["prompt"],
    }


async def generate_ai_cover_image(
    article_id: int,
    title: str,
    digest: str,
    custom_prompt: str = "",
    theme: str | None = None,
    markdown: str = "",
    writing_style: str | None = None,
) -> dict:
    """Call OpenAI-compatible /images/generations endpoint and save PNG locally."""
    cur = get_settings()
    if not cur.image_api_enabled or not cur.image_api_key:
        raise ImageAPINotConfigured(
            "未启用外部 AI 生图接口。你可以直接使用上方免费的「本地高清商业信息卡」（一键复制图片贴公众号）；"
            "如需 AI 生成插画封面，请在 .env 中配置 IMAGE_API_ENABLED=true 与 IMAGE_API_KEY。"
        )
    prompt_plan = build_ai_cover_prompt(title, digest, markdown, writing_style=writing_style)
    prompt = (custom_prompt or "").strip() or prompt_plan["prompt"]
    url = cur.image_api_base_url.rstrip("/") + "/images/generations"
    headers = {"Authorization": f"Bearer {cur.image_api_key}", "Content-Type": "application/json"}
    body = {
        "model": cur.image_model,
        "prompt": prompt,
        "n": 1,
        "size": cur.image_size or "1792x1024",
    }
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(url, headers=headers, json=body)
        if resp.status_code >= 400:
            raise ImageServiceError(f"生图接口返回 {resp.status_code}：{resp.text[:300]}")
        payload = resp.json()
        data_list = payload.get("data") or []
        if not data_list or not isinstance(data_list[0], dict):
            raise ImageServiceError("生图接口未返回有效图片数据")
        item = data_list[0]
        img_bytes = b""
        if item.get("b64_json"):
            img_bytes = base64.b64decode(item["b64_json"])
        elif item.get("url"):
            dl = await client.get(item["url"])
            dl.raise_for_status()
            img_bytes = dl.content
        if not img_bytes:
            raise ImageServiceError("生图接口返回的图片内容为空")

    GENERATED_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    filename = f"article_{article_id}_{ts}.png"
    target = GENERATED_IMAGES_DIR / filename
    target.write_bytes(img_bytes)
    return {
        "filename": filename,
        "url": f"/api/visuals/files/{filename}",
        "prompt": prompt,
        "model": cur.image_model,
    }


def list_article_ai_images(article_id: int) -> list[dict]:
    if not GENERATED_IMAGES_DIR.exists():
        return []
    prefix = f"article_{article_id}_"
    files = sorted(
        [p for p in GENERATED_IMAGES_DIR.glob(f"{prefix}*.png") if p.is_file()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [{"filename": f.name, "url": f"/api/visuals/files/{f.name}"} for f in files[:6]]
