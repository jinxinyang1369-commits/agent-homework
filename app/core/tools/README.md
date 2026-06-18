# tools/

工具占位目录。未来在此放 `@tool` 装饰的函数（参考 `langchain_core.tools.tool` 或自实现的 schema），并在 `app/core/agent/simple_agent.py` 中 `bind_tools` 给 LLM；LLM 返回 `tool_calls` 时由 Agent 派发到对应工具执行后再回环。
