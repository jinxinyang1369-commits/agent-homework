# mcp/

MCP（Model Context Protocol）Server 占位目录。后续用 `fastmcp` 注册各场景 server，在 `app/main.py` 中通过 `combine_lifespans` 合并生命周期，并 `app.mount("/mcp/<name>", ...)` 挂载到 HTTP 路由。
