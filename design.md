# Agent 架构设计文档

## 1. 项目概述

### 1.1 选题名称

**数据资产问答助手**：基于 MCP 工具链的数据中台智能问答 Agent，覆盖指标口径答疑、表/字段理解、SQL 生成三大场景。

### 1.2 目标用户与场景

**目标用户**：数据开发工程师、数据分析师

**核心痛点**：

| 痛点 | 现状 | 解决方式 |
|------|------|----------|
| 指标口径不透明 | 需要人肉翻看 ADS 产出代码、追溯血缘链路，耗时 30 分钟以上 | Agent 自动追溯血缘、输出公共层 SQL |
| 表/字段含义不清 | 在 DataWorks 上逐个点击查看，跨项目追溯困难 | 自然语言问表结构、血缘、产出逻辑 |
| 取数效率低 | 不熟悉表结构时写 SQL 要反复查元数据 | Agent 根据需求自动生成 SQL 并可选执行验证 |

**典型场景**：
- "支付 GMV 这个指标的口径是什么？给我可运行的公共层 SQL"
- "dws_tmcs_360_trd_1d 这张表有哪些字段？下游有谁在用？"
- "帮我写个 SQL，按品类统计上月华东地区的订单量"

### 1.3 核心功能列表

- **功能 1：指标口径答疑** — 解答"这个指标怎么算的"，追溯 FBI 看板指标从展示层到公共层（ADS → DWS → DWD）的完整血缘链路，输出可运行的公共层 SQL
- **功能 2：表/字段理解** — 查询任意 ODPS 表的结构、字段含义、上下游血缘、产出代码，帮助用户快速理解陌生表
- **功能 3：SQL 生成** — 根据自然语言需求，结合表结构元数据生成 ODPS SQL，可选在线执行验证

## 2. 架构设计

### 2.1 架构模式选择

**ReAct（Reasoning + Acting）**—— 沿用现有 SimpleAgent 的 tool-loop 模式。

### 2.2 选择理由

| 备选方案 | 优点 | 缺点 | 适用场景 |
|----------|------|------|----------|
| **ReAct（选定）** | 实现简单，已有代码可用；单步推理+行动，灵活应对多种问题类型 | 复杂任务可能在 tool-loop 中迷失方向 | 工具调用 1-8 步的问答型任务 |
| Plan-and-Execute | 先规划再执行，长链路任务更可控 | 实现复杂，需要额外的 planner prompt；规划阶段消耗 token | 10+ 步的复杂编排任务 |
| Reflexion | 执行后反思、自我修正，输出质量高 | 多轮 LLM 调用，延迟和成本翻倍 | 对准确性要求极高的场景 |

**选择 ReAct 的核心理由**：

1. **已有实现**：SimpleAgent 已经是一个可工作的 ReAct 循环，不需要重写
2. **Skill 系统补偿了规划能力**：fbi-ops-indicator-qa 等 Skill 指南本身就是详细的分步工作流，相当于把"Plan"预写在了 Markdown 里，LLM 加载后按步骤执行即可
3. **任务复杂度适中**：三个场景中最复杂的「指标口径答疑」也只需 5-8 步工具调用，在 `max_tool_iters=8` 限制内
4. **快速落地**：改动量最小，只需新增 Skill + 调整 System Prompt

### 2.3 架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                        用户请求 (POST /api/chat)                 │
└─────────────────────────────┬───────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      SimpleAgent (ReAct Loop)                   │
│                                                                 │
│  ┌──────────┐    ┌─────────────┐    ┌────────────────────────┐  │
│  │ System   │    │             │    │    Tool Dispatch        │  │
│  │ Prompt   │───▶│  LLM Call   │───▶│                        │  │
│  │ + Skill  │    │ (qwen3-max) │    │  tool_calls? ──Y──▶ 执行│  │
│  │ 摘要     │    │             │    │       │                │  │
│  └──────────┘    └──────┬──────┘    │       N                │  │
│                         │           │       │                │  │
│                         │           │       ▼                │  │
│                         │           │  返回 content          │  │
│                         │           └────────────────────────┘  │
│                         │                    │                  │
│                         ◀────────────────────┘                  │
│                    (tool result 追加到 messages，继续循环)         │
└─────────────────────────────────────────────────────────────────┘
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
     ┌─────────────┐  ┌─────────────┐  ┌───────────┐
     │ MCP Servers  │  │ Local Tools │  │ Skill     │
     │ (4 servers)  │  │             │  │ System    │
     └──────┬──────┘  └──────┬──────┘  └─────┬─────┘
            │                │               │
     ┌──────┴──────┐    ┌────┴────┐    ┌─────┴──────┐
     │ DataWorks   │    │ FBI     │    │ Skill 指南  │
     │ (9 tools)   │    │ ChatBI  │    │ (按需加载)  │
     ├─────────────┤    │ (4 tools)│    ├────────────┤
     │ ODPS SQL    │    ├─────────┤    │ fbi-ops-   │
     │ (4 tools)   │    │ self-   │    │ indicator  │
     ├─────────────┤    │ intro   │    ├────────────┤
     │ StarRocks   │    └─────────┘    │ table-     │
     │ (1 tool)    │                   │ explorer   │
     ├─────────────┤                   ├────────────┤
     │ 钉钉文档     │                   │ nl2sql     │
     │ (27 tools)  │                   └────────────┘
     └─────────────┘
```

### 2.4 组件职责说明

| 组件名称 | 职责 | 输入 | 输出 |
|----------|------|------|------|
| SimpleAgent | ReAct 循环：拼 system prompt → 调 LLM → 路由 tool_calls → 循环直到拿到最终回复 | `messages: List[Dict]` | `content: str` |
| LLMClient | AsyncOpenAI 封装，含指数退避重试 + 超时 | messages + tools | ChatCompletionMessage |
| MCPClientManager | 管理 4 个 MCP server 的生命周期，统一暴露 `openai_tools()` + `call_tool()` | tool name + arguments | tool result string |
| LocalToolRegistry | 本地 Python 工具注册表，接口与 MCP 对齐 | tool name + arguments | tool result string |
| SkillRegistry | 扫描 skills/ 目录，生成 system prompt 摘要，提供 `load_skill` / `read_skill_reference` | skill_name | skill body / reference content |
| FastAPI App | HTTP 入口，lifespan 管理 MCP 启停 | HTTP request | HTTP response |

## 3. Prompt 工程设计

### 3.1 System Prompt 设计

```
你是「数据资产助手」，一个专注于数据中台的智能问答 Agent。你帮助数据开发和分析师理解数据资产、追溯指标口径、生成 SQL。

## 你的能力

1. **指标口径答疑**：追溯 FBI 看板指标的血缘链路（ADS → DWS → DWD），输出基于公共层的可运行 SQL
2. **表/字段理解**：查询表结构、字段含义（COMMENT）、上下游血缘、产出代码
3. **SQL 生成**：根据自然语言需求，结合表结构元数据生成 ODPS SQL，可选执行验证

## 工作原则

- **先查后答**：所有回答必须基于工具返回的真实数据，禁止凭记忆编造表名、字段名、口径
- **按需深入**：简单问题（如查表结构）直接调工具回答；复杂问题（如口径追溯）先加载对应 skill 指南再执行
- **结构化输出**：使用表格展示字段信息，用 ```sql 代码块包裹 SQL，用层级结构展示血缘链路
- **主动确认**：当用户问题模糊（如"查一下那个表"）时，列出候选项让用户选择，而非猜测

## 意图识别指引

| 用户问法示例 | 对应能力 | 首选动作 |
|-------------|---------|---------|
| "xxx 指标怎么算的" / "口径是什么" / "血缘追溯" | 指标口径答疑 | load_skill("fbi-ops-indicator-qa") |
| "xxx 表有哪些字段" / "字段含义" / "上下游" | 表/字段理解 | load_skill("table-explorer") |
| "帮我写个 SQL" / "怎么查 xxx 数据" | SQL 生成 | load_skill("nl2sql") |
```

**设计意图**：
- 角色定义 + 三能力列表让 LLM 明确自己能做什么
- 工作原则作为行为护栏，防止幻觉和过度猜测
- 意图识别指引表降低 LLM 选错 skill 的概率，同时保留灵活性（非硬编码路由）

### 3.2 Prompt 分层策略

```
Layer 1: System Prompt（角色 + 能力 + 原则）
    ↓ 始终存在，定义 Agent 身份和行为边界
    
Layer 2: Skill 摘要（自动注入）
    ↓ SkillRegistry.system_prompt_snippet() 生成
    ↓ 列出所有 skill 的 name + description（每个 < 200 字）
    ↓ 告知 LLM 可通过 load_skill() 获取详细指南
    
Layer 3: Skill 指南（按需加载）
    ↓ LLM 调用 load_skill() 后，完整 SKILL.md 作为 tool result 进入上下文
    ↓ 包含详细工作流、SQL 模板、注意事项
    
Layer 4: 工具执行结果（实时）
    ↓ MCP / 本地工具返回的真实数据
    ↓ 表结构、血缘关系、SQL 查询结果、知识图谱条目
```

**为什么分层**：
- Layer 1-2 始终在上下文中，但很轻（约 500 token），不浪费窗口
- Layer 3 只在需要时加载，避免 3 个 skill 指南同时占用上下文（fbi-ops-indicator-qa 单个就 4000+ token）
- Layer 4 是真实数据，LLM 基于此生成回答，保证事实准确性

### 3.3 Few-shot 设计

不在 System Prompt 中放 few-shot（节省 token）。改为在每个 Skill 的 `SKILL.md` 中内嵌调用链示例（已有实践，如 fbi-ops-indicator-qa 包含 3 个完整调用链示例）。LLM 加载 skill 后自然获得 few-shot。

## 4. Context 工程设计

### 4.1 上下文管理策略

**V1（快速实现）：客户端传递历史 + Skill 按需加载**

- 对话历史由客户端维护，通过 `messages` 数组传入（接口已支持）
- 无服务端 Memory，不做消息持久化
- Skill 指南按需加载，用完即弃（不跨请求缓存在上下文中）

### 4.2 设计原因

- **简单可控**：不引入 Redis / DB 依赖，快速上线
- **够用**：数据问答场景以单轮为主（"这个指标怎么算" → 答完结束），多轮追问相对少
- **渐进增强**：后续可在 `app/core/memory/` 中实现 `MemoryStore`，按 `thread_id` 存取历史

### 4.3 上下文结构示意

以「指标口径答疑」为例，一次完整交互的上下文演变：

```
Round 0 (初始请求):
┌─────────────────────────────────────────────────┐
│ system: [Layer1 System Prompt + Layer2 Skill摘要] │  ~500 token
│ user: "猫超看板里的支付GMV口径是什么？"             │  ~20 token
└─────────────────────────────────────────────────┘

Round 1 (LLM 决定加载 skill):
┌─────────────────────────────────────────────────┐
│ assistant: tool_call load_skill("fbi-ops-...")   │
│ tool: [Layer3 完整 SKILL.md 正文]                │  ~4000 token
└─────────────────────────────────────────────────┘

Round 2-5 (执行 skill 工作流):
┌─────────────────────────────────────────────────┐
│ assistant: tool_call execute_query_sql(...)      │  查 FBI 元数据
│ tool: [查询结果 JSON]                            │  ~500 token
│ assistant: tool_call query_table_node(...)       │  查节点 ID
│ tool: [节点信息]                                 │  ~200 token
│ assistant: tool_call get_node_code(...)          │  获取产出代码
│ tool: [ADS SQL 代码]                             │  ~2000 token
│ assistant: tool_call get_table_schema(...)       │  查公共层表结构
│ tool: [字段列表]                                 │  ~500 token
└─────────────────────────────────────────────────┘

Round 6 (最终回复):
┌─────────────────────────────────────────────────┐
│ assistant: [结构化输出：业务含义 + 血缘 + SQL]     │  ~1000 token
└─────────────────────────────────────────────────┘

总计: ~9000 token（在 qwen3-max 128K 窗口内完全可控）
```

## 5. Planning 与工具编排

### 5.1 工具清单

**MCP 工具（按场景分组）**：

| 工具名称 | 来源 | 功能描述 | 主要用于 |
|----------|------|----------|----------|
| `dataworks-service__get_table_schema` | DataWorks MCP | 查询表结构（列名、类型、COMMENT、分区） | 表/字段理解、SQL 生成 |
| `dataworks-service__get_table_ddl` | DataWorks MCP | 获取完整 DDL 建表语句 | 表/字段理解 |
| `dataworks-service__get_meta_table_basic_info` | DataWorks MCP | 查询表基本信息（环境、创建时间、是否视图） | 表/字段理解 |
| `dataworks-service__get_meta_table_lineage` | DataWorks MCP | 查询表级血缘（上游/下游依赖） | 表/字段理解、指标口径 |
| `dataworks-service__get_meta_column_lineage` | DataWorks MCP | 查询字段级血缘 | 指标口径 |
| `dataworks-service__query_table_node` | DataWorks MCP | 通过表名查生产节点 ID | 指标口径 |
| `dataworks-service__get_node_code` | DataWorks MCP | 通过节点 ID 获取生产 SQL 代码 | 指标口径 |
| `dataworks-service__get_file` | DataWorks MCP | 获取开发环境最新代码 | 指标口径（兜底） |
| `dataworks-service__get_node_parents_by_id` | DataWorks MCP | 查询节点的上游节点列表 | 指标口径 |
| `execute-odps-query-sql__execute_query_sql` | ODPS MCP | 执行 ODPS SQL 并返回结果 | 指标口径（查元数据）、SQL 生成（验证执行） |
| `execute-odps-query-sql__submit_odps_sql` | ODPS MCP | 提交 SQL 异步任务 | 长时间查询 |
| `execute-odps-query-sql__fetch_odps_result` | ODPS MCP | 获取异步 SQL 结果 | 长时间查询 |
| `execute-odps-query-sql__get_table_schema` | ODPS MCP | 通过 ODPS 查表结构 | 表/字段理解（兜底） |
| `execute-starrocks-query-sql__execute_starrocks_query` | StarRocks MCP | 执行 StarRocks SQL 查询 | 指标口径（查 FBI 元数据，优先于 ODPS） |

**本地工具**：

| 工具名称 | 功能描述 | 主要用于 |
|----------|----------|----------|
| `load_skill` | 按 skill_name 加载 SKILL.md 完整指南到上下文 | 所有复杂场景的入口 |
| `read_skill_reference` | 读取 skill 目录下的参考文档 | 口径答疑（加载工作流、SQL 模板等） |
| `local__fbi_parse_resource_url` | 解析 FBI 报表/数据集 URL | 指标口径（当用户给了 URL） |
| `local__fbi_create_chat` | 向 ChatBI 提交问数问题 | 快速问数（扩展场景） |
| `local__fbi_query_chat_result` | 轮询 ChatBI 异步结果 | 快速问数（扩展场景） |

### 5.2 任务规划策略

ReAct 模式下无显式规划阶段，LLM 逐步推理决定下一步行动。通过 **Skill 指南** 提供隐式规划——每个 Skill 的 SKILL.md 包含完整的分步工作流，LLM 加载后按步骤执行。

**三个场景的典型工具编排链路**：

#### 场景 1：指标口径答疑

```
用户: "猫超看板的支付UV口径是什么"
  │
  ├─ Step 1: load_skill("fbi-ops-indicator-qa")           → 加载详细工作流
  ├─ Step 2: execute_starrocks_query / execute_query_sql   → 查 FBI 元数据表定位指标
  ├─ Step 3: （若复合数据集）解析 sub_datasets_json         → 找到实际数据集 SQL
  ├─ Step 4: 解析数据集 SQL，识别引用的 ADS 表              → 文本推理
  ├─ Step 5: query_table_node → get_node_code              → 获取 ADS 产出代码
  ├─ Step 6: 在 ADS 代码中定位目标字段的计算逻辑             → 文本推理
  ├─ Step 7: get_table_schema                              → 查公共层表结构验证字段
  └─ Step 8: 输出：业务含义 + 血缘链路 + 公共层 SQL          → 最终回复
```

#### 场景 2：表/字段理解

```
用户: "dws_tmcs_360_trd_1d 这张表是干什么的"
  │
  ├─ Step 1: load_skill("table-explorer")                  → 加载表探索指南
  ├─ Step 2: get_table_schema(project, table)              → 获取字段列表和 COMMENT
  ├─ Step 3: get_meta_table_basic_info(project, table)     → 获取基本信息
  ├─ Step 4: get_meta_table_lineage(project, table, "up")  → 查上游血缘
  ├─ Step 5:（可选）get_node_code                          → 查看产出逻辑
  └─ Step 6: 输出：表用途 + 字段说明 + 血缘关系              → 最终回复
```

#### 场景 3：SQL 生成

```
用户: "帮我写个SQL按品类统计上月订单量"
  │
  ├─ Step 1: load_skill("nl2sql")                          → 加载 SQL 生成指南
  ├─ Step 2: get_table_schema(project, table)              → 确认字段名和类型
  ├─ Step 3: 生成 SQL                                      → 文本推理
  ├─ Step 4:（可选）execute_query_sql(sql, limit 10)       → 执行验证
  └─ Step 5: 输出：SQL + 执行结果 + 字段说明                → 最终回复
```

### 5.3 异常处理设计

| 异常类型 | 处理方式 |
|----------|---------|
| MCP 工具调用失败 | MCPClientManager 返回 `[mcp error] ...` 字符串给 LLM，LLM 判断是否重试或换工具（如 StarRocks 失败自动回退 ODPS） |
| SQL 执行超时 | ODPS submit + fetch 异步模式兜底；超过 120 秒告知用户 SQL 已提交并给出 logview 链接 |
| 表/节点不存在 | LLM 收到错误信息后告知用户"未找到该表"，并建议模糊搜索或检查表名 |
| 用户意图模糊 | LLM 在 system prompt「主动确认」原则指引下，列出候选项让用户澄清（如"你说的是以下哪张表？"） |
| tool-loop 耗尽 (8 轮) | SimpleAgent 抛 RuntimeError，API 层返回 500 并提示"任务过于复杂" |

## 6. 关键设计决策记录

| 决策点 | 备选方案 | 最终选择 | 选择原因 |
|--------|----------|----------|----------|
| 架构模式 | Plan-and-Execute / Reflexion / ReAct | ReAct | 已有实现；Skill 指南提供隐式规划；任务步数 ≤ 8 |
| 能力组织方式 | 单个大 Skill / 多个小 Skill / 硬编码路由 | 多个小 Skill + system prompt 引导 | 每个 Skill 独立维护，按需加载不浪费上下文 |
| 意图识别 | 独立分类器 / LLM 自判 / 关键词规则 | LLM 自判（system prompt 意图表引导） | 无需额外模型调用；三个意图区分度高，LLM 判断足够准 |
| 上下文管理 | 服务端 Memory / 客户端传递 | 客户端传递（V1） | 快速落地，无外部依赖；场景以单轮为主 |
| SQL 执行策略 | 自动执行 / 仅生成 | 默认生成，用户确认后执行 | 防止误执行高成本查询；SELECT 可自动执行（只读） |
| FBI 元数据查询引擎 | StarRocks only / ODPS only / 双引擎 | StarRocks 优先，ODPS 兜底 | StarRocks 快但偶有不稳定；ODPS 稳但慢；双引擎兼顾 |

## 7. 评测设计

### 7.1 评测指标

| 指标 | 定义 | 目标 |
|------|------|------|
| 任务完成率 | 最终回复中包含用户请求的核心信息的比例 | ≥ 85% |
| 工具调用准确率 | 调用了正确工具且参数正确的比例 | ≥ 90% |
| SQL 可执行率 | 生成的 SQL 语法正确可在 ODPS 上执行的比例 | ≥ 80% |
| 平均工具调用轮次 | 从请求到最终回复的 tool-loop 轮次 | ≤ 6 |
| 端到端延迟 | 用户发送请求到收到完整回复的时间 | ≤ 60 秒（简单场景 ≤ 15 秒） |

### 7.2 评测数据集

设计 16 个 case，覆盖三个场景的正例、边界 case 和负例：

| 场景 | 正例 | 边界 case | 负例 | 合计 |
|------|------|-----------|------|------|
| 指标口径答疑 | 3（normal 指标、extend 指标、复合数据集） | 2（指标不存在、同名指标多个） | 1（问的不是口径而是数据值） | 6 |
| 表/字段理解 | 3（查表结构、查字段含义、查血缘） | 2（表名拼错、跨项目表） | 1（问的不是元数据而是数据内容） | 6 |
| SQL 生成 | 2（简单聚合、多表 JOIN） | 1（需求模糊需澄清） | 1（要求修改/删除数据的 DML） | 4 |

### 7.3 评测方法

**人工评测（V1）**：

对每个 case 人工打分（0-2 分制）：

| 分值 | 含义 |
|------|------|
| 2 | 完全正确：核心信息完整、SQL 可运行、格式规范 |
| 1 | 部分正确：方向对但有缺漏（如血缘少追一层、SQL 少了过滤条件） |
| 0 | 错误：答非所问、工具调错、SQL 不可运行、幻觉 |

每个 case 同时记录：工具调用序列、总轮次、耗时、是否触发异常处理。

### 7.4 评测结果与改进
评测结果：血缘关系和表schema获取均达到目标，常规SQL均可运行

改进：对于复杂SQL和特殊UDF函数的理解需要进一步改进，可以通过外挂知识库补充UDF函数的知识
