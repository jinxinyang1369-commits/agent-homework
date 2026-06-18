# ai-agent-framework

最小化、可扩展的 AI Agent 框架，支持通过 MCP 协议接入外部工具。

## 项目定位

- 一个 FastAPI 服务，对外暴露 `POST /api/chat`
- 内部用 `AsyncOpenAI` 调用 LLM，加薄薄一层重试 + 超时
- 业务逻辑收敛在 `SimpleAgent` 一个类里，自带 MCP tool-loop；memory / cache / 流式 后续从这里扩

## 当前能力 (v0.1.0)

- 单接口 `POST /api/chat`：messages → LLM → content（非流式）
- 配置走 `.env`
- 指数退避重试 + 超时
- **MCP Client**：通过 `mcp_servers.json` 接入外部 MCP server（stdio / streamable_http），Agent 自动 tool-loop
- 预留扩展点：memory / cache / 流式

## 目录结构

```
ai-agent-framework/
├── README.md
├── pyproject.toml
├── .env.example
├── mcp_servers.example.json       # MCP server 配置样例（按需复制为 mcp_servers.json）
├── start.sh
└── app/
    ├── main.py                    # FastAPI 入口 + lifespan（启停 MCP）
    ├── api/
    │   ├── main.py                # 路由聚合
    │   └── routes/chat.py         # POST /api/chat
    ├── config/settings.py         # 环境变量读取
    ├── core/
    │   ├── agent/simple_agent.py  # Agent + MCP tool-loop
    │   ├── mcp/
    │   │   ├── config.py          # mcp_servers.json 解析
    │   │   └── client.py          # MCPClientManager
    │   ├── tools/                 # 占位
    │   ├── memory/                # 占位
    │   └── cache/                 # 占位
    └── utils/llm_client.py        # AsyncOpenAI 封装（含 achat_raw）
```

## 快速开始

```bash
# 1. 装依赖
uv pip install -e .

# 2. 配置 .env（首次执行 start.sh 会自动从 .env.example 拷一份）
cp .env.example .env
# 编辑 .env，填入 OPENAI_API_KEY / OPENAI_API_BASE / OPENAI_MODEL

# 3. 启动
./start.sh
```

## 访问地址

| 地址 | 说明 |
|------|------|
| `http://30.4.176.143:8000` | 聊天接口（POST） |
| `http://30.4.176.143:8000` | Swagger UI |
| `http://30.4.176.143:8000/health` | 健康检查 |

> 本机也可用 `http://localhost:8000` 访问。

## API 示例

```bash
curl -X POST http://30.4.176.143:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [
      {"role": "user", "content": "用一句话介绍 FastAPI"}
    ]
  }'
# => {"content": "FastAPI 是一个基于 Python 类型提示的现代异步 Web 框架..."}
```

## MCP Client 用法

1. 在项目根目录建 `mcp_servers.json`（参考 `mcp_servers.example.json`）：

```json
{
  "mcpServers": {
    "fs": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]
    }
  }
}
```

支持两种 transport：
- **stdio**：写 `command` + `args`（+可选 `env`），本地子进程
- **streamable_http**：写 `url` + 可选 `headers`，远程 server

2. 启动后端，`POST /api/chat` 即可让 LLM 使用这些工具：

```bash
curl -X POST http://30.4.176.143:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"列出 /tmp 下的前 5 个文件"}]}'
```

启动日志会打印 `MCPClientManager started: N server(s), M tool(s)`；单个 server 启动失败会记日志但不影响其他 server。

工具命名空间：`<server>__<tool>`（防多 server 同名冲突），LLM 看到的是带前缀的名字。

3. 不创建 `mcp_servers.json` 时，MCP 静默禁用，行为退化为原始单轮聊天。

## Skills (按需加载的指南)

`skills/` 目录承载 markdown 形式的 skill。每个 skill 一个子目录,内含 `SKILL.md`(必需)和可选的 `references/`、`examples/`。`SKILL.md` 顶部用 YAML frontmatter 声明:

```markdown
---
name: my-skill
description: 一句话说明什么场景下使用,LLM 据此判断是否调用
---

# 正文(指南内容)
...
```

启动时框架会:
1. 扫描 `skills/*/SKILL.md`,把 `name + description` 注入 SimpleAgent 的 system prompt
2. 注册两个工具供 LLM 按需加载:
   - `load_skill(skill_name)` —— 拿 SKILL.md 正文
   - `read_skill_reference(skill_name, reference_path)` —— 读 `references/xxx.md` 等(路径已沙箱化,拒绝 `..` 与绝对路径)

LLM 看到描述命中用户问题时,才会真正把 skill 内容拉进上下文,无关问题不受影响。

内置 skill:
- `fbi-ops-indicator-qa` —— FBI 看板指标口径答疑,追溯血缘并输出基于 DWS/DWD 公共层的可运行 SQL
- `fbi-ask-data` —— FBI ChatBI 问数,查询销售额/订单量/UV/GMV 等指标值（含同环比、TopN、维度筛选聚合）,支持关联报表/数据集

通过环境变量 `SKILLS_DIR` 可改 skill 根目录(默认 `./skills`)。

## 扩展点路线

| 扩展 | 目录 | 接入方式 |
|------|------|---------|
| 多轮记忆 | `app/core/memory/` | 定义 `MemoryStore` 协议；`arun(messages, thread_id)` 先 load 历史再拼接，回包后 save |
| 响应缓存 | `app/core/cache/` | 按 `(model, messages hash)` 做 KV 缓存，包在 `LLMClient.achat_raw` 外层 |
| 流式输出 | `app/api/routes/` | 新增 `POST /api/chat/stream`，把 `LLMClient.chat` 换成 `astream` 走 SSE |
