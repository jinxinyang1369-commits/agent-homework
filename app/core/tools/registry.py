import asyncio
import inspect
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class LocalToolRegistry:
    """本地 Python 工具注册表。

    鸭子接口与 ``MCPClientManager`` 对齐（``openai_tools`` + ``async call_tool``），
    使 ``SimpleAgent`` 可以把本地工具和 MCP 工具同样当作 ``ToolProvider`` 处理。
    """

    def __init__(self) -> None:
        self._tools: Dict[str, Tuple[str, Dict[str, Any], Callable[..., Any]]] = {}

    def register(
        self,
        name: str,
        description: str,
        schema: Optional[Dict[str, Any]] = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if schema is None:
            schema = {"type": "object", "properties": {}}

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            if name in self._tools:
                logger.warning("local tool '%s' re-registered", name)
            self._tools[name] = (description, schema, fn)
            logger.info("local tool registered: %s", name)
            return fn

        return deco

    def openai_tools(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": desc,
                    "parameters": schema,
                },
            }
            for name, (desc, schema, _) in self._tools.items()
        ]

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        entry = self._tools.get(name)
        if entry is None:
            return f"[local tool error] unknown tool: {name}"
        _, _, fn = entry
        try:
            if inspect.iscoroutinefunction(fn):
                result = await fn(**arguments)
            else:
                result = await asyncio.to_thread(fn, **arguments)
        except Exception as e:
            logger.exception("local tool '%s' raised", name)
            return f"[local tool error] {type(e).__name__}: {e}"
        if result is None:
            return "[empty result]"
        return result if isinstance(result, str) else str(result)


default_registry = LocalToolRegistry()
