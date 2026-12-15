import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = BASE_DIR / "skills"

VALID_WORKSPACES = {"tob", "toc", "shared"}
VALID_CATEGORIES = {"create", "action"}


def _slugify(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw or "").strip().lower()).strip("_-")
    return cleaned[:48]


def _parse_frontmatter(raw_text: str) -> tuple[dict, str]:
    text = (raw_text or "").lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text.strip()
    match = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n?(.*)$", text, flags=re.DOTALL)
    if not match:
        return {}, text.strip()
    meta_block, body = match.group(1), match.group(2)
    meta: dict[str, str] = {}
    for line in meta_block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        k = key.strip().lower()
        v = value.strip()
        if len(v) >= 2 and ((v[0] == v[-1] == '"') or (v[0] == v[-1] == "'")):
            v = v[1:-1]
        meta[k] = v
    return meta, body.strip()


def _render_skill_md(meta: dict, body: str) -> str:
    lines = ["---"]
    ordered_keys = [
        "name",
        "title",
        "description",
        "workspace",
        "category",
        "roles",
        "enabled",
        "builtin",
        "source_ref",
    ]
    for key in ordered_keys:
        val = meta.get(key)
        if val is None:
            continue
        if isinstance(val, bool):
            val_str = "true" if val else "false"
        elif isinstance(val, list):
            val_str = ",".join(str(x).strip() for x in val if str(x).strip())
        else:
            val_str = str(val).replace("\n", " ").strip()
        lines.append(f"{key}: {val_str}")
    lines.append("---")
    lines.append("")
    lines.append((body or "").strip())
    lines.append("")
    return "\n".join(lines)


def _skill_from_file(skill_file: Path) -> dict | None:
    if not skill_file.exists():
        return None
    raw = skill_file.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw)
    slug = _slugify(meta.get("name") or skill_file.parent.name)
    if not slug:
        return None
    workspace = meta.get("workspace", "shared").lower()
    if workspace not in VALID_WORKSPACES:
        workspace = "shared"
    category = meta.get("category", "create").lower()
    if category not in VALID_CATEGORIES:
        category = "create"
    roles_raw = meta.get("roles", "")
    roles = [r.strip() for r in re.split(r"[,，/|]+", roles_raw) if r.strip()]
    enabled = meta.get("enabled", "true").lower() not in {"false", "0", "no", "off"}
    builtin = meta.get("builtin", "false").lower() in {"true", "1", "yes"}
    backup_file = skill_file.parent / "SKILL.md.bak"
    return {
        "slug": slug,
        "title": meta.get("title") or slug,
        "description": meta.get("description") or "",
        "workspace": workspace,
        "category": category,
        "roles": roles,
        "enabled": enabled,
        "builtin": builtin,
        "source_ref": meta.get("source_ref") or "",
        "body": body,
        "raw_markdown": raw,
        "has_backup": backup_file.exists(),
    }


def list_skills(
    workspace: str | None = None,
    category: str | None = None,
    enabled_only: bool = False,
) -> list[dict]:
    SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict] = []
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        skill = _skill_from_file(path)
        if not skill:
            continue
        if workspace and workspace in VALID_WORKSPACES:
            if skill["workspace"] != workspace and not (workspace != "shared" and skill["workspace"] == "shared"):
                continue
        if category and category in VALID_CATEGORIES and skill["category"] != category:
            continue
        if enabled_only and not skill["enabled"]:
            continue
        items.append(skill)
    order = {"tob": 0, "toc": 1, "shared": 2}
    cat_order = {"create": 0, "action": 1}
    items.sort(key=lambda s: (order.get(s["workspace"], 9), cat_order.get(s["category"], 9), not s["builtin"], s["slug"]))
    return items


def get_skill(slug: str) -> dict | None:
    safe_slug = _slugify(slug)
    if not safe_slug:
        return None
    path = SKILLS_DIR / safe_slug / "SKILL.md"
    return _skill_from_file(path)


def save_skill(
    slug: str,
    title: str,
    description: str,
    body: str,
    workspace: str = "toc",
    category: str = "create",
    roles: list[str] | None = None,
    enabled: bool = True,
    builtin: bool = False,
    source_ref: str = "",
) -> dict:
    safe_slug = _slugify(slug)
    if not safe_slug:
        raise ValueError("Skill 标识（slug）只能包含英文字母、数字、下划线或短横线")
    ws = workspace if workspace in VALID_WORKSPACES else "toc"
    cat = category if category in VALID_CATEGORIES else "create"
    if not (body or "").strip():
        raise ValueError("Skill 指令正文不能为空")
    meta = {
        "name": safe_slug,
        "title": (title or safe_slug).strip()[:80],
        "description": (description or "").strip()[:240],
        "workspace": ws,
        "category": cat,
        "roles": roles or [],
        "enabled": bool(enabled),
        "builtin": bool(builtin),
        "source_ref": (source_ref or "").strip()[:120],
    }
    target_dir = SKILLS_DIR / safe_slug
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / "SKILL.md"
    new_content = _render_skill_md(meta, body)
    if target_file.exists():
        prev_content = target_file.read_text(encoding="utf-8")
        if prev_content != new_content:
            (target_dir / "SKILL.md.bak").write_text(prev_content, encoding="utf-8")
    target_file.write_text(new_content, encoding="utf-8")
    result = _skill_from_file(target_file)
    if not result:
        raise ValueError("保存 Skill 失败")
    return result


def revert_skill(slug: str) -> dict:
    """Restore SKILL.md from SKILL.md.bak (swapping backup so revert itself is reversible)."""
    safe_slug = _slugify(slug)
    if not safe_slug:
        raise FileNotFoundError("Skill 不存在")
    target_dir = SKILLS_DIR / safe_slug
    target_file = target_dir / "SKILL.md"
    backup_file = target_dir / "SKILL.md.bak"
    if not target_file.exists():
        raise FileNotFoundError("Skill 不存在")
    if not backup_file.exists():
        raise ValueError("该 Skill 暂无可还原的上一版本备份")
    prev_backup = backup_file.read_text(encoding="utf-8")
    current = target_file.read_text(encoding="utf-8")
    target_file.write_text(prev_backup, encoding="utf-8")
    backup_file.write_text(current, encoding="utf-8")
    restored = _skill_from_file(target_file)
    if not restored:
        raise ValueError("还原 Skill 失败")
    return restored


def import_skill_markdown(
    raw_markdown: str,
    override_slug: str | None = None,
    override_workspace: str | None = None,
    override_category: str | None = None,
) -> dict:
    """Import a standard GitHub SKILL.md (YAML frontmatter + Markdown body)."""
    meta, body = _parse_frontmatter(raw_markdown)
    if not body:
        raise ValueError("导入的 SKILL.md 正文不能为空")
    raw_name = override_slug or meta.get("name") or meta.get("title") or "custom_skill"
    slug = _slugify(raw_name)
    if not slug:
        slug = "custom_skill"
    existing = get_skill(slug)
    if existing and existing.get("builtin"):
        raise ValueError(f"标识 {slug} 为系统内置 Skill，请更换一个新标识再导入")
    title = meta.get("title") or meta.get("name") or slug
    description = meta.get("description") or "外部导入的自定义 Skill"
    ws = override_workspace or meta.get("workspace") or "shared"
    cat = override_category or meta.get("category") or "create"
    roles_raw = meta.get("roles", "")
    roles = [r.strip() for r in re.split(r"[,，/|]+", roles_raw) if r.strip()]
    return save_skill(
        slug=slug,
        title=title,
        description=description,
        body=body,
        workspace=ws,
        category=cat,
        roles=roles,
        enabled=True,
        builtin=False,
        source_ref=meta.get("source_ref") or "外部 SKILL.md 导入",
    )


def delete_skill(slug: str) -> None:
    existing = get_skill(slug)
    if not existing:
        raise FileNotFoundError("Skill 不存在")
    if existing.get("builtin"):
        raise ValueError("系统内置 Skill 不可删除，可在列表里设为“停用”")
    target_dir = SKILLS_DIR / existing["slug"]
    for name in ("SKILL.md", "SKILL.md.bak"):
        f = target_dir / name
        if f.exists():
            f.unlink()
    try:
        target_dir.rmdir()
    except OSError:
        pass
