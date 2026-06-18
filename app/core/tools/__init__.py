from app.core.tools.registry import LocalToolRegistry, default_registry

# 导入各 skill 模块以触发 @default_registry.register 注册
from app.core.tools import self_intro  # noqa: F401
from app.core.tools import fbi_ask_data  # noqa: F401
from app.core.skills import tools as _skill_tools  # noqa: F401

__all__ = ["LocalToolRegistry", "default_registry"]
