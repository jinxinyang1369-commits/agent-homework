import asyncio
import logging
from contextlib import AsyncExitStack
from typing import Any, Dict, List, Tuple

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamablehttp_client
from mcp.types import Tool

from app.core.mcp.config import HttpServerConfig, ServerConfig, StdioServerConfig

logger = logging.getLogger(__name__)

NAME_SEP = "__"


class MCPClientManager:
    """聚合多个 MCP server 的 client 管理器。

    使用方式：在 FastAPI lifespan 中 start()，shutdown 时 stop()。
    单个 server 启动失败不阻断整体；tool 执行错误透传给 LLM。
    """

    def __init__(self, servers: Dict[str, ServerConfig]):
        self._configs = servers
        self._server_stacks: Dict[str, AsyncExitStack] = {}
        self._sessions: Dict[str, ClientSession] = {}
        self._tools: Dict[str, Tuple[str, Tool]] = {}

    async def start(self) -> None:
        if not self._configs:
            logger.info("MCPClientManager: no servers configured")
            return
        results = await asyncio.gather(
            *(self._add_server(name, cfg) for name, cfg in self._configs.items()),
            return_exceptions=True,
        )
        for (name, _), r in zip(self._configs.items(), results):
            if isinstance(r, BaseException):
                logger.error("MCP server '%s' failed to start: %s", name, r)
        logger.info(
            "MCPClientManager started: %d server(s), %d tool(s)",
            len(self._sessions),
            len(self._tools),
        )

    async def stop(self) -> None:
        for name, stack in list(self._server_stacks.items()):
            try:
                await stack.aclose()
            except Exception as e:
                logger.warning("error closing MCP server '%s': %s", name, e)
        self._server_stacks.clear()
        self._sessions.clear()
        self._tools.clear()

    async def _add_server(self, name: str, cfg: ServerConfig) -> None:
        stack = AsyncExitStack()
        await stack.__aenter__()
        try:
            if isinstance(cfg, StdioServerConfig):
                params = StdioServerParameters(
                    command=cfg.command,
                    args=cfg.args,
                    env=cfg.env if cfg.env else None,
                )
                read, write = await stack.enter_async_context(stdio_client(params))
            elif isinstance(cfg, HttpServerConfig):
                read, write, _ = await stack.enter_async_context(
                    streamablehttp_client(cfg.url, headers=cfg.headers or None)
                )
            else:
                raise TypeError(f"unsupported server config: {type(cfg).__name__}")

            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            tools = (await session.list_tools()).tools

            self._sessions[name] = session
            self._server_stacks[name] = stack
            for t in tools:
                key = f"{name}{NAME_SEP}{t.name}"
                self._tools[key] = (name, t)
            logger.info(
                "MCP server '%s' loaded with %d tool(s)", name, len(tools)
            )
        except BaseException:
            await stack.aclose()
            raise

    def openai_tools(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for key, (_, tool) in self._tools.items():
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": key,
                        "description": tool.description or "",
                        "parameters": tool.inputSchema
                        or {"type": "object", "properties": {}},
                    },
                }
            )
        return out

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        entry = self._tools.get(name)
        if entry is None:
            return f"[mcp error] unknown tool: {name}"
        server_name, _ = entry
        session = self._sessions[server_name]
        try:
            result = await session.call_tool(
                name.split(NAME_SEP, 1)[1], arguments=arguments
            )
        except Exception as e:
            logger.exception("MCP call_tool '%s' raised", name)
            return f"[mcp error] {type(e).__name__}: {e}"

        parts: List[str] = []
        for c in result.content:
            ctype = getattr(c, "type", "")
            if ctype == "text":
                parts.append(getattr(c, "text", ""))
            elif ctype == "image":
                parts.append("[image omitted]")
            elif ctype == "resource":
                parts.append(f"[resource: {getattr(c, 'uri', '?')}]")
            else:
                parts.append(f"[{ctype or 'unknown'} content]")
        body = "\n".join(p for p in parts if p)
        if result.isError:
            return f"[tool error] {body or 'no detail'}"
        return body or "[empty result]"
