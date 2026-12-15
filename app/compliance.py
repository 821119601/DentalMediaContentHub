import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ComplianceRule:
    category: str
    severity: str  # "high" | "medium"
    pattern: str
    suggestion: str


# 确定性口腔医疗广告与平台限流高危词库（硬扫描层，不依赖大模型概率判断）
DENTAL_COMPLIANCE_RULES: tuple[ComplianceRule, ...] = (
    ComplianceRule(
        category="医疗疗效绝对化承诺",
        severity="high",
        pattern=r"(根治|彻底治愈|永不复发|一劳永逸|包治|包好|保证效果|保证成功|立竿见影|一次解决|一次性解决|永久有效|终生质保|终身质保)",
        suggestion="改为客观临床表述，如“帮助改善”“长期维护”“临床常见方案”，并注明因个体口腔条件而异",
    ),
    ComplianceRule(
        category="无痛/零风险绝对化表述",
        severity="high",
        pattern=r"(绝对安全|零风险|0风险|零痛苦|0痛苦|完全无痛|全程无痛|无任何副作用|没有任何副作用|百分百安全|100%安全|100%成功)",
        suggestion="改为“舒适化诊疗体验”“在规范麻醉下尽量减轻不适”“降低常见风险”，避免“绝对/零/100%”",
    ),
    ComplianceRule(
        category="广告法极限词与排他用语",
        severity="high",
        pattern=r"(全网第一|行业第一|全国第一|全市第一|本地第一|最佳方案|最好医院|最好诊所|最权威|顶级专家|国家级专家|独家秘方|独一无二|无可替代|全城最低|全网最低)",
        suggestion="删除“第一/最佳/最权威/顶级/全城最低”等极限词，改为可核实的客观事实（如设备型号、执业年限、透明价目）",
    ),
    ComplianceRule(
        category="诱导性低价/医疗促销高危词",
        severity="medium",
        pattern=r"(无效退款|不满意全额退|免费种牙|0元种牙|免费矫正|0元矫正|限时秒杀|错过再等一年|闭眼冲)",
        suggestion="医疗项目慎用强诱导促销词，改为透明说明检查/方案费用与适用条件，避免平台限流或合规风险",
    ),
    ComplianceRule(
        category="公关对抗/情绪化禁区词",
        severity="medium",
        pattern=r"(恶意差评|纯属造谣|胡说八道|职业差评师|你根本不懂|我们绝无问题|你自己没配合)",
        suggestion="差评公关切忌公开指责患者，先共情体验，再用客观记录温柔澄清并给出私下跟进方式",
    ),
)


def _extract_snippet(text: str, start: int, end: int, radius: int = 18) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return f"{prefix}{text[left:right].replace(chr(10), ' ')}{suffix}"


def scan_compliance(text: str) -> dict:
    """Deterministic hard scan for dental medical advertising & platform compliance."""
    raw = text or ""
    hits: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for rule in DENTAL_COMPLIANCE_RULES:
        for match in re.finditer(rule.pattern, raw, flags=re.IGNORECASE):
            term = match.group(0)
            key = (rule.category, term)
            if key in seen:
                continue
            seen.add(key)
            hits.append(
                {
                    "term": term,
                    "category": rule.category,
                    "severity": rule.severity,
                    "snippet": _extract_snippet(raw, match.start(), match.end()),
                    "suggestion": rule.suggestion,
                }
            )
    high_count = sum(1 for h in hits if h["severity"] == "high")
    medium_count = sum(1 for h in hits if h["severity"] == "medium")
    if high_count > 0:
        status = "有红线词"
        summary = f"硬扫描发现 {high_count} 处高危医疗/广告法红线词、{medium_count} 处中风险提示，建议修改后再发布。"
    elif medium_count > 0:
        status = "需关注"
        summary = f"硬扫描未发现高危红线词，但有 {medium_count} 处中风险营销或情绪表述，建议微调。"
    else:
        status = "通过"
        summary = "硬扫描未命中高频医疗广告违禁词与极限词；发布前仍建议人工复核具体数据与临床限定语。"
    return {
        "status": status,
        "summary": summary,
        "high_count": high_count,
        "medium_count": medium_count,
        "hits": hits,
    }
