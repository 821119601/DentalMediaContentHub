import base64
import json
import math
import re
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from uuid import uuid4
import httpx
from .config import get_settings
from .wechat_formatter import normalize_theme, resolve_theme_on_light

EQUIPMENT_IMAGES_DIR = Path(__file__).resolve().parent.parent / "data" / "equipment_images"

PRESET_PRODUCTS = [
    "CBCT",
    "牙片宝",
    "拍片机",
    "数字化口扫",
    "种植机",
    "牙科治疗台",
    "灭菌锅",
    "工具盒",
    "美学尾货",
]

EQUIPMENT_STATUSES = [
    "现货直出",
    "整店清退",
    "特价尾货",
    "已出(背书)",
]

CATEGORY_RULES: list[tuple[int, str, tuple[str, ...]]] = [
    (10, "影像大设备（CBCT）", ("cbct", "三合一", "大视野", "中视野", "ct")),
    (20, "牙片宝与拍片机", ("牙片宝", "拍片机", "牙片机", "全景", "影像板", "传感器", "dr")),
    (30, "数字化口扫与椅旁", ("口扫", "数字化", "3d打印", "切削", "椅旁", "scanner")),
    (40, "种植与外科设备", ("种植机", "骨刀", "超声骨刀", "离心机", "cgf", "外科")),
    (50, "牙科治疗台 / 牙椅", ("治疗台", "牙椅", "综合治疗", "椅位")),
    (60, "感控与常规器械", ("灭菌", "消毒", "空压机", "负压", "工具盒", "热牙胶", "根测", "机扩", "洁牙", "手机", "光固化")),
    (70, "美学尾货与耗材", ("尾货", "美学", "耗材", "正畸", "材料", "附件")),
]

DEFAULT_TRUST_BAR = "一手源头实拍 | 支持工程师远程验机 | 全国物流与移机对接"
DEFAULT_CONTACT_TEXT = "添加企微发编号（如 YY-01）看高清验机视频 ｜ 全国设备报修移机 ｜ 高价收倒闭/升级诊所设备·免费估残值·原店代清"


def _clean_text(val: object, max_len: int = 300) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip()[:max_len]


def classify_product(product: str) -> tuple[int, str]:
    p = (product or "").strip().lower()
    for rank, label, keywords in CATEGORY_RULES:
        if any(kw in p for kw in keywords):
            return rank, label
    return 75, "其他口腔设备"


def fuzz_price(raw_price: str) -> str:
    """Convert exact prices into inquiry-friendly fuzzy prices (e.g. 41500 -> 4.1万档, 3400 -> 3千多)."""
    s = (raw_price or "").strip()
    if not s:
        return "私信询底价"
    # Already explicitly fuzzy
    if any(tok in s for tok in ("X", "x", "档", "多", "私信", "询价", "面议", "+", "左右", "以内", "起")):
        return s

    cleaned = s.replace(",", "").replace("，", "").replace("¥", "").replace("￥", "").replace("元", "").strip()
    m_wan = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[万wW]", cleaned)
    if m_wan:
        val = float(m_wan.group(1))
        if val <= 0:
            return "私信询底价"
        if val >= 10:
            return f"{int(val)}万+档"
        floored = math.floor(val * 10) / 10
        return f"{int(floored)}万档" if floored.is_integer() else f"{floored:.1f}万档"

    m_num = re.fullmatch(r"(\d+(?:\.\d+)?)", cleaned)
    if not m_num:
        return s

    val = float(m_num.group(1))
    if val <= 0:
        return "私信询底价"
    if val >= 10000:
        wan = math.floor(val / 1000) / 10
        if wan >= 10:
            return f"{int(wan)}万+档"
        return f"{int(wan)}万档" if wan.is_integer() else f"{wan:.1f}万档"
    if val >= 1000:
        thousands = int(val // 1000)
        rem = val % 1000
        return f"{thousands}千多" if rem >= 150 else f"{thousands * 1000}+档"
    if val >= 100:
        hundreds = int(val // 100) * 100
        return f"{hundreds}+档"
    return "百元内"


def _default_comment(product: str, status: str) -> str:
    if status == "已出(背书)":
        return "本台已交付同行门诊，留作行情参考；有同型号需求可发编号预约优先排单。"
    rank, _ = classify_product(product)
    if rank == 10:
        return "支持工程师远程/现场实机测试成像，可协助对接全国专业拆装、物流与校准。"
    if rank == 20:
        return "功能自检正常，成像清晰稳定，发编号可看实拍测试视频与配件清单。"
    if rank == 30:
        return "扫描流畅、校准正常，可提供实测扫描视频，适合门诊低成本升级数字化接诊。"
    if rank == 40:
        return "马达与脚踏测试正常，机况维护良好，性价比突出，发编号看通电实测视频。"
    if rank == 50:
        return "整机气路水路测试正常，成色见实拍，支持全国物流及当地工程师上门安装对接。"
    if rank == 60:
        return "实机功能完好，常规易损件已核查，适合新开诊所控预算或老店备机补充。"
    return "现货实拍，数量有限，发编号给企微确认库存明细与实时底价。"


def normalize_equipment_item(raw: dict, idx: int) -> dict:
    status = _clean_text(raw.get("status"), 30)
    if status not in EQUIPMENT_STATUSES:
        status = "现货直出"
    code = _clean_text(raw.get("code"), 24) or f"YY-{idx:02d}"
    return {
        "code": code,
        "product": _clean_text(raw.get("product"), 80) or "口腔设备",
        "brand": _clean_text(raw.get("brand"), 80),
        "model": _clean_text(raw.get("model"), 80),
        "year_condition": _clean_text(raw.get("year_condition"), 80),
        "status": status,
        "fuzzy_price": _clean_text(raw.get("fuzzy_price"), 60) or "私信询底价",
        "comment": _clean_text(raw.get("comment"), 400),
        "image_url": _clean_text(raw.get("image_url"), 300),
    }


def save_pasted_image(data_url: str) -> dict:
    """Save a frontend Canvas-compressed Base64 image Data URL into data/equipment_images/."""
    raw_str = (data_url or "").strip()
    if not raw_str:
        raise ValueError("图片数据不能为空")
    ext = "jpg"
    b64_payload = raw_str
    match = re.match(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", raw_str, flags=re.DOTALL)
    if match:
        mime_sub = match.group(1).lower()
        b64_payload = match.group(2)
        if mime_sub in {"jpeg", "jpg"}:
            ext = "jpg"
        elif mime_sub == "png":
            ext = "png"
        elif mime_sub == "webp":
            ext = "webp"
        else:
            raise ValueError(f"不支持的图片格式：{mime_sub}，请使用 JPG/PNG/WEBP")
    try:
        img_bytes = base64.b64decode(b64_payload, validate=True)
    except Exception as exc:
        raise ValueError("图片 Base64 编码无效") from exc
    if not img_bytes:
        raise ValueError("图片内容为空")
    if len(img_bytes) > 8 * 1024 * 1024:
        raise ValueError("单张图片体积不能超过 8MB")

    EQUIPMENT_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    filename = f"eq_{ts}_{uuid4().hex[:8]}.{ext}"
    target = EQUIPMENT_IMAGES_DIR / filename
    target.write_bytes(img_bytes)
    return {
        "filename": filename,
        "url": f"/api/equipment/images/{filename}",
        "size": len(img_bytes),
    }


def resolve_equipment_image_path(filename: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.(jpg|jpeg|png|webp)", filename or ""):
        raise ValueError("非法图片文件名")
    target = (EQUIPMENT_IMAGES_DIR / filename).resolve()
    base = EQUIPMENT_IMAGES_DIR.resolve()
    if not str(target).startswith(str(base)):
        raise ValueError("非法图片路径")
    if not target.is_file():
        raise FileNotFoundError("图片不存在")
    return target


def image_url_to_data_uri(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    if clean.startswith("data:image/"):
        return clean
    prefix = "/api/equipment/images/"
    if clean.startswith(prefix):
        fname = clean[len(prefix):].split("?", 1)[0]
        try:
            path = resolve_equipment_image_path(fname)
        except (ValueError, FileNotFoundError):
            return ""
        ext = path.suffix.lower().lstrip(".")
        mime = "jpeg" if ext in {"jpg", "jpeg"} else ext
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:image/{mime};base64,{encoded}"
    return ""


async def polish_equipment_catalog(
    title: str,
    intro: str,
    items: list[dict],
) -> dict:
    """Sort equipment by high-value category, sink sold items, renumber YY-01+, and optionally polish copy via AI."""
    indexed = [(idx, normalize_equipment_item(item, idx + 1)) for idx, item in enumerate(items or [])]
    indexed.sort(
        key=lambda pair: (
            classify_product(pair[1]["product"])[0],
            1 if pair[1]["status"] == "已出(背书)" else 0,
            pair[0],
        )
    )
    sorted_items: list[dict] = []
    for pos, (_, item) in enumerate(indexed, 1):
        item["code"] = f"YY-{pos:02d}"
        # 一键模糊报价：纯数字价格自动转为询价友好档位（已是模糊形式的不动）
        if item["fuzzy_price"] and item["fuzzy_price"] != "私信询底价":
            item["fuzzy_price"] = fuzz_price(item["fuzzy_price"]) or item["fuzzy_price"]
        if not item["comment"]:
            item["comment"] = _default_comment(item["product"], item["status"])
        sorted_items.append(item)

    now = datetime.now()
    top_names = []
    for it in sorted_items:
        if it["product"] not in top_names:
            top_names.append(it["product"])
        if len(top_names) >= 3:
            break
    summary_names = "、".join(top_names) if top_names else "牙科精选设备"
    in_stock = sum(1 for it in sorted_items if it["status"] != "已出(背书)")

    final_title = (title or "").strip() or f"【二手设备合集 · {now.month}月{now.day}日】{summary_names}等 {len(sorted_items)} 台现货实拍"
    final_intro = (intro or "").strip() or (
        f"本期整理 {len(sorted_items)} 台口腔诊所二手精选设备（当前现货 {in_stock} 台），涵盖{summary_names}等高频刚需品类。"
        "所有设备均为一手源头实拍，支持工程师远程验机与全国物流移机对接，看中哪台直接发编号给企微获取实拍视频与详细报价。"
    )
    ai_mode = "rule"

    settings = get_settings()
    if settings.ai_mode.lower() == "openai" and settings.ai_api_key and sorted_items:
        try:
            brief_items = [
                {
                    "code": it["code"],
                    "product": it["product"],
                    "brand": it["brand"],
                    "model": it["model"],
                    "year_condition": it["year_condition"],
                    "status": it["status"],
                    "fuzzy_price": it["fuzzy_price"],
                    "comment": it["comment"],
                }
                for it in sorted_items
            ]
            prompt = (
                "你是资深口腔设备供应链与行业媒体编辑。请根据下方已排好序的二手牙科设备列表，"
                "润色本期导语（intro，60-110字）以及每台设备的实盘一句话点评（comment，20-45字，克制专业、侧重验机/成色/适用场景）。\n"
                "硬性规则：\n"
                "1. 严禁修改设备编号、品牌、型号、年份成色和价格；\n"
                "2. 严禁出现医疗广告违禁词（如第一、最佳、顶级、根治、100%安全、全网最低等）；\n"
                "3. 仅返回标准 JSON：{\"title\": \"...\", \"intro\": \"...\", \"comments\": {\"YY-01\": \"...\"}}。\n\n"
                f"当前标题：{final_title}\n"
                f"当前导语：{final_intro}\n"
                f"设备列表：{json.dumps(brief_items, ensure_ascii=False)}"
            )
            url = settings.ai_base_url.rstrip("/") + "/chat/completions"
            headers = {"Authorization": f"Bearer {settings.ai_api_key}"}
            body = {
                "model": settings.ai_model,
                "temperature": 0.4,
                "max_tokens": 1600,
                "messages": [
                    {"role": "system", "content": "你是克制务实的口腔设备流通行业编辑，只输出合法 JSON。"},
                    {"role": "user", "content": prompt},
                ],
            }
            if "deepseek" in settings.ai_base_url.lower():
                body["response_format"] = {"type": "json_object"}
            async with httpx.AsyncClient(timeout=45) as client:
                resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()
            raw = resp.json()["choices"][0]["message"]["content"]
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end > start:
                parsed = json.loads(raw[start : end + 1])
                if not (title or "").strip() and parsed.get("title"):
                    final_title = _clean_text(parsed["title"], 120)
                if parsed.get("intro"):
                    final_intro = _clean_text(parsed["intro"], 400)
                c_map = parsed.get("comments") or {}
                if isinstance(c_map, dict):
                    for it in sorted_items:
                        if it["code"] in c_map and _clean_text(c_map[it["code"]]):
                            it["comment"] = _clean_text(c_map[it["code"]], 300)
                ai_mode = settings.ai_model
        except Exception:
            ai_mode = "rule"

    return {
        "title": final_title,
        "intro": final_intro,
        "items": sorted_items,
        "ai_mode": ai_mode,
    }


def _status_badge_style(status: str, t: dict[str, str]) -> str:
    if status == "已出(背书)":
        return "background:#eef1f3;color:#6c7782;border:1px solid #d7dde3;"
    if status == "整店清退":
        return "background:#fef4e4;color:#a56213;border:1px solid #f0d29c;"
    if status == "特价尾货":
        return "background:#fdeceb;color:#b8372e;border:1px solid #f1bbb6;"
    return f"background:{t['accent_soft']};color:{t['accent']};border:1px solid {t['line']};"


def _resolve_img_src(url: str, embed_images: bool) -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    if embed_images:
        return image_url_to_data_uri(clean)
    if clean.startswith("/api/equipment/images/") or clean.startswith("data:image/"):
        return clean
    return ""


def render_equipment_wechat_fragment(
    title: str,
    intro: str,
    items: list[dict],
    theme_id: str | None = None,
    show_summary_table: bool = True,
    group_by_category: bool = True,
    trust_bar: str = DEFAULT_TRUST_BAR,
    contact_text: str = DEFAULT_CONTACT_TEXT,
    qr_image_url: str = "",
    embed_images: bool = False,
) -> str:
    """Render WeChat-ready inline-CSS HTML for a second-hand dental equipment catalog."""
    t = resolve_theme_on_light(theme_id)
    norm_items = [normalize_equipment_item(it, idx + 1) for idx, it in enumerate(items or [])]
    parts: list[str] = []

    # 1. Top Trust Bar
    trust_val = (trust_bar or DEFAULT_TRUST_BAR).strip()
    parts.append(
        f'<section style="margin:0 0 18px 0;padding:10px 14px;background:{t["badge_bg"]};border-radius:8px;text-align:center;">'
        f'<p style="margin:0;font-size:12px;font-weight:700;letter-spacing:0.04em;color:{t["badge_ink"]};line-height:1.6;">{escape(trust_val)}</p>'
        "</section>"
    )

    # Title & Intro
    if (title or "").strip():
        parts.append(
            f'<h1 style="margin:0 0 12px 0;font-size:21px;font-weight:700;line-height:1.42;color:{t["ink"]};">{escape(title.strip())}</h1>'
        )
    if (intro or "").strip():
        parts.append(
            f'<section style="margin:0 0 20px 0;padding:14px 16px;background:{t["accent_soft"]};border-left:4px solid {t["accent_border"]};border-radius:0 8px 8px 0;">'
            f'<p style="margin:0 0 4px 0;font-size:11px;font-weight:700;letter-spacing:0.08em;color:{t["accent"]};">本期导览</p>'
            f'<p style="margin:0;font-size:14.5px;line-height:1.78;color:{t["ink"]};">{escape(intro.strip())}</p>'
            "</section>"
        )

    # 2. Summary Quick-Scan Table
    if show_summary_table and norm_items:
        rows_html = []
        for it in norm_items:
            name_desc = " ".join(x for x in [it["product"], it["brand"], it["model"]] if x)
            st_style = _status_badge_style(it["status"], t)
            rows_html.append(
                "<tr>"
                f'<td style="padding:8px 6px;border-bottom:1px solid {t["line"]};font-size:12.5px;font-weight:700;color:{t["accent"]};white-space:nowrap;">{escape(it["code"])}</td>'
                f'<td style="padding:8px 6px;border-bottom:1px solid {t["line"]};font-size:13px;color:{t["ink"]};line-height:1.45;">{escape(name_desc)}</td>'
                f'<td style="padding:8px 6px;border-bottom:1px solid {t["line"]};font-size:13px;font-weight:700;color:{t["accent"]};white-space:nowrap;">{escape(it["fuzzy_price"])}</td>'
                f'<td style="padding:8px 6px;border-bottom:1px solid {t["line"]};text-align:right;white-space:nowrap;"><span style="display:inline-block;padding:2px 6px;border-radius:4px;font-size:11px;font-weight:700;{st_style}">{escape(it["status"])}</span></td>'
                "</tr>"
            )
        parts.append(
            f'<section style="margin:0 0 24px 0;">'
            f'<p style="margin:0 0 10px 0;font-size:15px;font-weight:700;color:{t["accent"]};padding-left:10px;border-left:3px solid {t["accent_border"]};">本期现货速览（3秒看清单）</p>'
            f'<table style="width:100%;border-collapse:collapse;border:1px solid {t["line"]};background:#ffffff;">'
            f'<thead><tr style="background:{t["table_head_bg"]};">'
            f'<th style="padding:8px 6px;border-bottom:1px solid {t["line"]};font-size:12px;color:{t["accent"]};text-align:left;">编号</th>'
            f'<th style="padding:8px 6px;border-bottom:1px solid {t["line"]};font-size:12px;color:{t["accent"]};text-align:left;">品类 / 品牌型号</th>'
            f'<th style="padding:8px 6px;border-bottom:1px solid {t["line"]};font-size:12px;color:{t["accent"]};text-align:left;">参考价</th>'
            f'<th style="padding:8px 6px;border-bottom:1px solid {t["line"]};font-size:12px;color:{t["accent"]};text-align:right;">状态</th>'
            "</tr></thead>"
            f'<tbody>{"".join(rows_html)}</tbody></table></section>'
        )

    # 3. Equipment Cards (Grouped or Flat)
    if not norm_items:
        parts.append(
            f'<section style="margin:18px 0;padding:24px 16px;border:1px dashed {t["line"]};border-radius:10px;text-align:center;color:{t["muted"]};font-size:14px;">'
            "暂无设备卡片。请在左侧粘贴微信产品实拍图（Ctrl+V）快速建卡。"
            "</section>"
        )
    else:
        groups: list[tuple[str, list[dict]]] = []
        if group_by_category:
            buckets: dict[str, list[dict]] = {}
            order: list[str] = []
            for it in norm_items:
                _, cat_label = classify_product(it["product"])
                if cat_label not in buckets:
                    buckets[cat_label] = []
                    order.append(cat_label)
                buckets[cat_label].append(it)
            groups = [(cat, buckets[cat]) for cat in order]
        else:
            groups = [("", norm_items)]

        sec_idx = 0
        for cat_label, grp_items in groups:
            if cat_label:
                sec_idx += 1
                parts.append(
                    f'<section style="margin:26px 0 14px 0;padding:0 0 8px 0;border-bottom:1px solid {t["line"]};">'
                    f'<span style="display:inline-block;padding:2px 8px;margin-right:8px;border-radius:4px;background:{t["badge_bg"]};color:{t["badge_ink"]};font-size:12px;font-weight:700;vertical-align:middle;">0{sec_idx}</span>'
                    f'<span style="font-size:17px;font-weight:700;color:{t["accent"]};vertical-align:middle;">{escape(cat_label)}</span>'
                    "</section>"
                )
            for it in grp_items:
                st_style = _status_badge_style(it["status"], t)
                brand_model = " ".join(x for x in [it["brand"], it["model"]] if x)
                card_heading = f"{it['product']} · {brand_model}" if brand_model else it["product"]
                img_src = _resolve_img_src(it["image_url"], embed_images=embed_images)
                img_html = (
                    f'<p style="margin:10px 0 12px 0;text-align:center;">'
                    f'<img src="{escape(img_src)}" alt="{escape(card_heading)}" style="width:100%;max-width:100%;height:auto;display:block;border-radius:8px;border:1px solid {t["line"]};">'
                    "</p>"
                    if img_src
                    else ""
                )
                year_html = (
                    f'<span style="display:inline-block;margin-left:8px;font-size:12px;color:{t["muted"]};">{escape(it["year_condition"])}</span>'
                    if it["year_condition"]
                    else ""
                )
                comment_html = (
                    f'<p style="margin:10px 0 0 0;font-size:13.5px;line-height:1.72;color:{t["ink"]};">'
                    f'<strong style="color:{t["accent"]};">实盘点评：</strong>{escape(it["comment"])}</p>'
                    if it["comment"]
                    else ""
                )
                parts.append(
                    f'<section style="margin:0 0 18px 0;padding:14px 14px 16px 14px;background:#ffffff;border:1px solid {t["line"]};border-radius:10px;">'
                    f'<p style="margin:0 0 8px 0;line-height:1.5;">'
                    f'<span style="display:inline-block;padding:2px 8px;border-radius:4px;background:{t["badge_bg"]};color:{t["badge_ink"]};font-size:12px;font-weight:700;margin-right:6px;">{escape(it["code"])}</span>'
                    f'<span style="display:inline-block;padding:2px 8px;border-radius:4px;font-size:11.5px;font-weight:700;{st_style}">{escape(it["status"])}</span>'
                    f"{year_html}</p>"
                    f'<p style="margin:0 0 8px 0;font-size:16.5px;font-weight:700;line-height:1.45;color:{t["ink"]};">{escape(card_heading)}</p>'
                    f"{img_html}"
                    f'<section style="margin:8px 0 0 0;padding:8px 12px;background:{t["surface"]};border-radius:6px;border-left:3px solid {t["accent_border"]};">'
                    f'<span style="font-size:12.5px;color:{t["muted"]};">参考价：</span>'
                    f'<strong style="font-size:16px;color:{t["accent"]};">{escape(it["fuzzy_price"])}</strong>'
                    f'<span style="font-size:12px;color:{t["muted"]};margin-left:8px;">（发编号 {escape(it["code"])} 询底价）</span>'
                    "</section>"
                    f"{comment_html}"
                    "</section>"
                )

    # 4. Bottom Conversion Business Card + WeCom QR
    qr_src = _resolve_img_src(qr_image_url, embed_images=embed_images)
    qr_html = (
        f'<p style="margin:14px 0 6px 0;text-align:center;">'
        f'<img src="{escape(qr_src)}" alt="企微二维码" style="width:170px;max-width:60%;height:auto;display:inline-block;border-radius:8px;border:1px solid {t["line"]};padding:4px;background:#ffffff;">'
        "</p>"
        f'<p style="margin:0;text-align:center;font-size:12px;color:{t["muted"]};">长按识别添加企微 · 发设备编号（如 YY-01）优先发验机视频</p>'
        if qr_src
        else f'<p style="margin:10px 0 0 0;font-size:12px;color:{t["muted"]};">（提示：可在左侧点击二维码框 Ctrl+V 粘贴您的企微二维码）</p>'
    )
    parts.append(
        f'<section style="margin:26px 0 0 0;padding:18px 16px;background:{t["accent_soft"]};border:1px solid {t["line"]};border-top:3px solid {t["accent"]};border-radius:10px;">'
        f'<p style="margin:0 0 10px 0;font-size:15.5px;font-weight:700;color:{t["accent"]};">看中哪台？发编号看高清验机视频</p>'
        f'<p style="margin:0 0 6px 0;font-size:13.5px;line-height:1.7;color:{t["ink"]};">• <strong>发编号查现货</strong>：发送设备编号获取实拍验机视频、年份配置单与实时底价</p>'
        f'<p style="margin:0 0 6px 0;font-size:13.5px;line-height:1.7;color:{t["ink"]};">• <strong>全国报修与移机</strong>：对接全国口腔设备工程师，提供拆机、物流、装机校准服务</p>'
        f'<p style="margin:0 0 10px 0;font-size:13.5px;line-height:1.7;color:{t["ink"]};">• <strong>高价收倒闭/升级诊所</strong>：免费估残值 · 支持原店代清 · 快速回笼现金流</p>'
        f'<p style="margin:0;padding-top:10px;border-top:1px dashed {t["line"]};font-size:13px;line-height:1.65;color:{t["ink"]};font-weight:600;">{escape((contact_text or DEFAULT_CONTACT_TEXT).strip())}</p>'
        f"{qr_html}"
        "</section>"
    )

    wrapper_style = (
        f"font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;"
        f"color:{t['ink']};font-size:15px;line-height:1.75;word-break:break-word;"
    )
    return f'<section style="{wrapper_style}">{"".join(parts)}</section>'


def render_equipment_wechat_document(
    title: str,
    intro: str,
    items: list[dict],
    theme_id: str | None = None,
    show_summary_table: bool = True,
    group_by_category: bool = True,
    trust_bar: str = DEFAULT_TRUST_BAR,
    contact_text: str = DEFAULT_CONTACT_TEXT,
    qr_image_url: str = "",
) -> str:
    t = resolve_theme_on_light(theme_id)
    frag = render_equipment_wechat_fragment(
        title=title,
        intro=intro,
        items=items,
        theme_id=theme_id,
        show_summary_table=show_summary_table,
        group_by_category=group_by_category,
        trust_bar=trust_bar,
        contact_text=contact_text,
        qr_image_url=qr_image_url,
        embed_images=True,
    )
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{escape(title or '二手设备合集')}</title></head>"
        f"<body style='margin:0;padding:24px 14px;background:{t['surface']};'>"
        f"<main style='max-width:680px;margin:0 auto;padding:24px 20px;background:#ffffff;border:1px solid {t['line']};border-radius:12px;'>"
        f"{frag}</main></body></html>"
    )
