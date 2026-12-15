"""内容 → 版式搭配推荐引擎。

根据文章的栏目、写作文体与正文结构特征（引用块/列表/代码块/关键词），
推荐「配色主题 + 版式风味」组合与理由。全部确定性规则，可解释、可复现。
"""
import re

from .wechat_formatter import (
    FLAVOR_CLASSIC,
    FLAVOR_MAGAZINE,
    FLAVOR_TERMINAL,
    FLAVOR_ZEN,
)

# 浅色主题候选池（公众号可用），按内容气质分组
THEME_POOLS: dict[str, list[str]] = {
    "policy": ["glacier", "workspace", "sspai"],
    "trend": ["media", "claude", "github"],
    "math": ["mint", "coffee", "apple"],
    "pitfall": ["dental_teal", "apple", "medium"],
    "ops": ["medium", "sakura", "notion"],
    "default": ["dental_teal", "apple", "notion"],
}

_FLAVOR_REASONS = {
    FLAVOR_TERMINAL: "终端风编号与等宽细节提升政策/技术内容的信息密度",
    FLAVOR_MAGAZINE: "居中刊头与细线导读适合深度长文的严肃阅读节奏",
    FLAVOR_ZEN: "极简无编号骨架留白多，适合数据拆解与生活化表达",
    FLAVOR_CLASSIC: "色块徽章编号醒目，适合清单式与观点先行的内容",
}

_THEME_REASONS = {
    "policy": "冷静理性的配色贴合政策解读的专业感",
    "trend": "报刊/杂志气质呼应行业观察的媒体属性",
    "math": "清爽低饱和配色不干扰数字与表格阅读",
    "pitfall": "行业品牌色直接明确，要点一目了然",
    "ops": "柔和温暖的书卷气适合患者运营与团队话题",
    "default": "内参品牌默认色，稳托各类内容",
}


def _content_bucket(title: str, category: str, digest: str, writing_style: str) -> str:
    text = f"{title} {category} {digest}"
    if writing_style == "policy_digest" or any(k in text for k in ("政策", "集采", "新规", "通报", "法规", "医保", "速递")):
        return "policy"
    if writing_style == "clinic_math" or any(k in text for k in ("算账", "成本", "产值", "利润", "现金流", "客单", "薪酬")):
        return "math"
    if writing_style == "decision_pitfalls" or any(k in text for k in ("误区", "避坑", "踩坑", "决策")):
        return "pitfall"
    if writing_style == "industry_deep" or any(k in text for k in ("趋势", "行业", "对标", "资讯", "格局", "资本")):
        return "trend"
    if any(k in text for k in ("患者", "人才", "团队", "服务", "质量", "运营", "客情")):
        return "ops"
    return "default"


def _pick_flavor(bucket: str, writing_style: str, markdown: str) -> str:
    body = markdown or ""
    quotes = len(re.findall(r"^\s*>\s?", body, flags=re.MULTILINE))
    lists = len(re.findall(r"^\s*[-*]\s+", body, flags=re.MULTILINE))
    code_blocks = body.count("```")
    if code_blocks >= 1:
        return FLAVOR_TERMINAL
    if writing_style == "policy_digest" or bucket == "policy":
        return FLAVOR_TERMINAL
    if writing_style == "clinic_math" or bucket == "math":
        return FLAVOR_ZEN if lists >= 3 else FLAVOR_MAGAZINE
    if quotes >= 2 or writing_style == "industry_deep":
        return FLAVOR_MAGAZINE
    if lists >= 4:
        return FLAVOR_ZEN
    if writing_style == "decision_pitfalls" or bucket == "pitfall":
        return FLAVOR_CLASSIC
    return FLAVOR_CLASSIC


def recommend_style(title: str, category: str, digest: str, writing_style: str, markdown: str) -> dict:
    """返回主推荐 + 两个备选，每个含 theme/flavor/中文理由。"""
    bucket = _content_bucket(title, category, digest or "", writing_style or "")
    flavor = _pick_flavor(bucket, writing_style or "", markdown or "")
    pool = THEME_POOLS.get(bucket, THEME_POOLS["default"])

    primary = {
        "theme": pool[0],
        "flavor": flavor,
        "reason": f"识别为「{bucket}」类内容：{_FLAVOR_REASONS[flavor]}；{_THEME_REASONS[bucket]}。",
    }
    alternates = []
    for theme in pool[1:3]:
        alt_flavor = flavor
        if theme in ("github", "workspace") and flavor != FLAVOR_TERMINAL:
            alt_flavor = FLAVOR_TERMINAL if bucket == "policy" else flavor
        alternates.append(
            {
                "theme": theme,
                "flavor": alt_flavor,
                "reason": f"同气质备选：{_THEME_REASONS[bucket]}，版式与主推荐一致。",
            }
        )
    return {"primary": primary, "alternates": alternates, "bucket": bucket}
