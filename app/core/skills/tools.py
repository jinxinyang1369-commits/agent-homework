import logging

from app.core.skills.registry import default_skill_registry
from app.core.tools.registry import default_registry

logger = logging.getLogger(__name__)


@default_registry.register(
    name="load_skill",
    description=(
        "加载指定 skill 的完整指南内容(SKILL.md 正文)。当用户问题命中可用 skill "
        "列表里的某个描述时调用。参数: skill_name(skill 名,如 'fbi-ops-indicator-qa')。"
    ),
    schema={
        "type": "object",
        "properties": {
            "skill_name": {"type": "string", "description": "skill 名称"},
        },
        "required": ["skill_name"],
    },
)
def load_skill(skill_name: str) -> str:
    logger.info("skill invoked: load_skill(%s)", skill_name)
    body = default_skill_registry.get_body(skill_name)
    if body is None:
        available = ", ".join(n for n, _ in default_skill_registry.list_skills()) or "(none)"
        return f"[error] skill '{skill_name}' not found. Available: {available}"
    return body


@default_registry.register(
    name="read_skill_reference",
    description=(
        "读取指定 skill 目录下的引用文件(references/、examples/ 等)。当 SKILL.md 正文中"
        "引用了 `[xxx](references/yyy.md)` 这类相对路径时调用。参数: skill_name, "
        "reference_path(相对路径,如 'references/qa_workflow.md')。"
    ),
    schema={
        "type": "object",
        "properties": {
            "skill_name": {"type": "string", "description": "skill 名称"},
            "reference_path": {
                "type": "string",
                "description": "相对 skill 目录的文件路径,如 'references/qa_workflow.md'",
            },
        },
        "required": ["skill_name", "reference_path"],
    },
)
def read_skill_reference(skill_name: str, reference_path: str) -> str:
    logger.info("skill invoked: read_skill_reference(%s, %s)", skill_name, reference_path)
    return default_skill_registry.read_reference(skill_name, reference_path)
