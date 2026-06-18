import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.config.settings import settings

logger = logging.getLogger(__name__)

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)


@dataclass
class Skill:
    name: str
    description: str
    body: str
    skill_dir: Path


def _parse_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    fm_block, body = m.group(1), m.group(2)
    meta: Dict[str, str] = {}
    for line in fm_block.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, body


class SkillRegistry:
    """扫描 skills_dir/<name>/SKILL.md,解析 frontmatter,持有 name → Skill 索引。"""

    def __init__(self, skills_dir: Path) -> None:
        self.skills_dir = skills_dir
        self._skills: Dict[str, Skill] = {}
        self._load_all()

    def _load_all(self) -> None:
        if not self.skills_dir.exists() or not self.skills_dir.is_dir():
            logger.info("skills dir not found, skipping: %s", self.skills_dir)
            return
        for skill_md in sorted(self.skills_dir.glob("*/SKILL.md")):
            try:
                text = skill_md.read_text(encoding="utf-8")
            except OSError as e:
                logger.warning("cannot read %s: %s", skill_md, e)
                continue
            meta, body = _parse_frontmatter(text)
            name = meta.get("name") or skill_md.parent.name
            description = meta.get("description", "").strip()
            if not description:
                logger.warning("skill '%s' missing description, skipping", name)
                continue
            if name in self._skills:
                logger.warning("skill name collision: '%s', last one wins", name)
            self._skills[name] = Skill(
                name=name,
                description=description,
                body=body,
                skill_dir=skill_md.parent.resolve(),
            )
            logger.info("skill registered: %s", name)

    def list_skills(self) -> List[Tuple[str, str]]:
        return [(s.name, s.description) for s in self._skills.values()]

    def get_body(self, name: str) -> Optional[str]:
        skill = self._skills.get(name)
        return skill.body if skill else None

    def read_reference(self, name: str, reference_path: str) -> str:
        skill = self._skills.get(name)
        if skill is None:
            available = ", ".join(self._skills) or "(none)"
            return f"[error] skill '{name}' not found. Available: {available}"
        if not reference_path or reference_path.startswith("/"):
            return f"[error] reference_path must be a relative path, got: {reference_path!r}"
        target = (skill.skill_dir / reference_path).resolve()
        try:
            target.relative_to(skill.skill_dir)
        except ValueError:
            return f"[error] reference_path escapes skill dir: {reference_path!r}"
        if not target.is_file():
            return f"[error] reference file not found: {reference_path!r}"
        try:
            return target.read_text(encoding="utf-8")
        except OSError as e:
            return f"[error] cannot read {reference_path!r}: {e}"

    def system_prompt_snippet(self) -> str:
        if not self._skills:
            return ""
        lines = ["你拥有以下 skill 可调用:"]
        for s in self._skills.values():
            desc = s.description if len(s.description) <= 200 else s.description[:200] + "..."
            lines.append(f"- {s.name}: {desc}")
        lines.append("")
        lines.append("使用方式:")
        lines.append(
            "- 当用户问题与某个 skill 描述相关时,调用 `load_skill(skill_name=\"...\")` 获取完整指南再行动"
        )
        lines.append(
            "- skill 指南中如有引用 references/、examples/ 下的文件,通过 "
            "`read_skill_reference(skill_name=\"...\", reference_path=\"references/xxx.md\")` 加载"
        )
        lines.append("- 严格按 skill 指南的工作流执行,不要凭直觉跳步")
        return "\n".join(lines)


default_skill_registry = SkillRegistry(Path(settings.SKILLS_DIR))
