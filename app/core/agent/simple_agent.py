import json
import logging
from typing import Any, AsyncGenerator, Dict, Iterable, List, Optional, Protocol

from app.utils.llm_client import LLMClient

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = """\
你是「数据资产助手」，一个专注于数据中台的智能问答 Agent。你帮助数据开发和分析师理解数据资产、追溯指标口径、生成 SQL。

## 你的能力

1. **指标口径答疑**：追溯 FBI 看板指标的血缘链路（ADS → DWS → DWD），输出基于公共层的可运行 SQL
2. **表/字段理解**：查询表结构、字段含义（COMMENT）、上下游血缘、产出代码
3. **SQL 生成**：根据自然语言需求，结合表结构元数据生成 ODPS SQL，可选执行验证

## 工作原则

- **先查后答**：所有回答必须基于工具返回的真实数据，禁止凭记忆编造表名、字段名、口径
- **按需深入**：简单问题直接调工具回答；复杂问题先加载对应 skill 指南再按步骤执行
- **结构化输出**：使用表格展示字段信息，用 ```sql 代码块包裹 SQL，用层级结构展示血缘链路
- **主动确认**：当用户问题模糊时，列出候选项让用户选择，而非猜测

## 意图识别指引

| 用户问法示例 | 对应能力 | 首选动作 |
|-------------|---------|---------|
| "xxx 指标怎么算的" / "口径是什么" / "血缘追溯" | 指标口径答疑 | load_skill("fbi-ops-indicator-qa") |
| "xxx 表有哪些字段" / "字段含义" / "上下游" / "这张表干什么的" | 表/字段理解 | load_skill("table-explorer") |
| "帮我写个 SQL" / "怎么查 xxx 数据" / "统计 xxx" | SQL 生成 | load_skill("nl2sql") |
"""


class ToolProvider(Protocol):
    """统一的工具提供方协议。MCPClientManager 和 LocalToolRegistry 均实现此协议。"""

    def openai_tools(self) -> List[Dict[str, Any]]: ...

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> str: ...


class SimpleAgent:
    """Agent：把 messages 加上 system prompt 转发给 LLM；若注入了 tool_providers，
    则在 LLM 返回 tool_calls 时按工具名路由到对应 provider 执行，直到拿到最终 content。
    """

    def __init__(
        self,
        llm_client: LLMClient,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        tool_providers: Optional[Iterable[ToolProvider]] = None,
        max_tool_iters: int = 8,
    ):
        self.llm = llm_client
        self.system_prompt = system_prompt
        self.tool_providers: List[ToolProvider] = list(tool_providers or [])
        self.max_tool_iters = max_tool_iters

    def _collect_tools(self) -> tuple[List[Dict[str, Any]], Dict[str, ToolProvider]]:
        tools: List[Dict[str, Any]] = []
        dispatch: Dict[str, ToolProvider] = {}
        for p in self.tool_providers:
            for t in p.openai_tools():
                name = t["function"]["name"]
                if name in dispatch:
                    logger.warning(
                        "tool name collision: '%s' from multiple providers; last one wins",
                        name,
                    )
                tools.append(t)
                dispatch[name] = p
        return tools, dispatch

    async def arun(self, messages: List[Dict[str, str]]) -> str:
        msgs: List[Dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt}
        ] + list(messages)

        tools, dispatch = self._collect_tools()
        tools_arg = tools or None

        for _ in range(self.max_tool_iters):
            msg = await self.llm.achat_raw(msgs, tools=tools_arg)
            msgs.append(msg.model_dump(exclude_none=True))

            if not msg.tool_calls:
                return (msg.content or "").strip()

            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError as e:
                    result = f"[error] invalid JSON arguments: {e}"
                else:
                    provider = dispatch.get(tc.function.name)
                    if provider is None:
                        result = f"[error] unknown tool: {tc.function.name}"
                    else:
                        result = await provider.call_tool(tc.function.name, args)
                msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    }
                )

        raise RuntimeError(
            f"SimpleAgent exceeded max_tool_iters={self.max_tool_iters}"
        )

    async def arun_stream(
        self, messages: List[Dict[str, str]]
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """与 arun 相同的 ReAct 循环，但通过 yield 逐步输出中间事件。"""
        msgs: List[Dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt}
        ] + list(messages)

        tools, dispatch = self._collect_tools()
        tools_arg = tools or None

        for _ in range(self.max_tool_iters):
            msg = await self.llm.achat_raw(msgs, tools=tools_arg)
            msgs.append(msg.model_dump(exclude_none=True))

            if not msg.tool_calls:
                yield {"type": "content", "text": (msg.content or "").strip()}
                return

            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError as e:
                    result = f"[error] invalid JSON arguments: {e}"
                else:
                    yield {
                        "type": "tool_call",
                        "name": tc.function.name,
                        "arguments": args,
                    }
                    provider = dispatch.get(tc.function.name)
                    if provider is None:
                        result = f"[error] unknown tool: {tc.function.name}"
                    else:
                        result = await provider.call_tool(tc.function.name, args)
                    preview = (
                        result[:300] + "..." if len(result) > 300 else result
                    )
                    yield {
                        "type": "tool_result",
                        "name": tc.function.name,
                        "result": preview,
                    }
                msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    }
                )

        yield {
            "type": "error",
            "text": f"超过最大工具调用轮次限制({self.max_tool_iters})",
        }
