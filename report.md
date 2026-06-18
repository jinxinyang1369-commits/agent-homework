# 总结报告

## 1. 最大的技术挑战

### 挑战：让 LLM 在 41 个工具中精准选择、按正确顺序编排长链路工具调用

整个项目中最难的问题不是某一个技术点，而是一个系统性挑战：**如何让 LLM 在 41 个 MCP 工具面前，不迷路、不幻觉、不浪费调用次数地完成任务**。

具体表现为三个子问题：

**子问题 1：工具选择爆炸**

4 个 MCP Server 暴露了 41 个工具（DataWorks 9 个、ODPS SQL 4 个、StarRocks 1 个、钉钉文档 27 个）。LLM 需要从 41 个工具描述中判断该调哪个，而且很多工具功能相似（比如 DataWorks 和 ODPS 都有 `get_table_schema`），选错工具不会报错但会浪费一轮调用。

**子问题 2：长链路编排容易断裂**

最复杂的「指标口径答疑」需要 8-15 步串行工具调用（加载 Skill → 查 FBI 元数据 → 解析数据集 → 定位 ADS 表 → 获取节点 ID → 读取产出代码 → 查公共层表结构 → 生成 SQL）。任何一步选错工具或传错参数，整条链路就断了。初期测试中经常在第 5-6 步开始"跑偏"——LLM 忘记了自己在做什么。

**子问题 3：`max_tool_iters` 的天花板**

ReAct 模式下每个工具调用消耗一轮迭代。初始设置 `max_tool_iters=8`，简单场景（查表结构）1-2 轮就够了，但复杂场景（指标口径）轻松突破 15 轮。设太高则增加失控风险和成本，设太低则无法完成复杂任务。

### 解决方法：Skill 系统 —— 把"规划"预写在 Markdown 里

采用的核心方法论是**将 Plan-and-Execute 的规划阶段"固化"为可按需加载的 Skill 指南**，本质上是一种 **Prompt 分层 + 延迟注入** 策略：

```
Layer 1: System Prompt（角色 + 意图路由表）       — 始终存在，~500 token
Layer 2: Skill 摘要（4 个 skill 的 name + 简介）  — 始终存在，~200 token  
Layer 3: Skill 指南（完整的分步工作流）            — 按需加载，~4000 token/个
Layer 4: 工具返回的真实数据                        — 实时产生
```

这套方案的巧妙之处：

1. **System Prompt 里的意图路由表**（"用户说 xxx → 调 load_skill(yyy)"）解决了"选哪个 skill"的问题，相当于一个轻量级的意图分类器，但不需要额外的模型调用
2. **Skill 指南里的分步工作流**（Step 1 → Step 2 → ...）解决了"按什么顺序调工具"的问题，LLM 加载指南后变成了一个"按步骤执行的 executor"，大幅降低了跑偏概率
3. **按需加载**解决了上下文膨胀问题——如果 4 个 skill 同时注入 system prompt，光指南就 16000+ token，而 90% 的请求只需要 1 个 skill

最终 `max_tool_iters` 调整为 25，在测试中最复杂的场景（指标口径）实际使用了约 15-20 轮，留有余量又不会过度放纵。

### 方法论总结

这个挑战本质上是**如何在 Agent 的自由度和可控性之间找到平衡**。纯 ReAct（LLM 完全自主决策）自由度太高导致不可控；硬编码路由（if-else 判断意图后执行固定流程）可控但不灵活。Skill 系统是一种中间态：**用结构化的知识注入来约束 LLM 的行为空间，同时保留 LLM 在每一步内的灵活判断能力**。

---

## 2. 学习与成长

### 2.1 真正用上的核心知识

**ReAct 模式的工程实践**

课程中学到 ReAct 是 "Reasoning + Acting" 的交替循环。在实际落地中，深刻理解了 ReAct 的工程边界：

- ReAct 适合 1-8 步的短链路任务，但超过 10 步后 LLM 容易"忘记初始目标"
- Skill 系统本质上是在 ReAct 框架里嵌入了 Plan-and-Execute 的思想——Skill 指南就是预制的 Plan，ReAct 循环是 Execute
- `max_tool_iters` 不仅是安全阀，也是架构约束——它迫使你思考"这个任务真的需要这么多步吗"

**Prompt 工程的分层策略**

课程中的 prompt engineering 技巧在这里得到了系统性应用。4 层 Prompt 策略（角色 → 摘要 → 完整指南 → 实时数据）不是一开始就设计好的，而是在解决实际问题中逐步演化出来的：

- 第一版把所有 skill 内容塞进 system prompt → token 爆炸
- 第二版只放 skill 名字 → LLM 不知道什么时候该加载 skill
- 第三版加了意图路由表 + 按需加载 → 效果最优

**Context Engineering > Prompt Engineering**

最大的认知升级是：在 Agent 场景下，**上下文工程（Context Engineering）比提示词工程（Prompt Engineering）更重要**。不仅仅是写好一段 prompt，而是要设计信息在整个对话生命周期中如何流动：什么时候注入什么信息、tool result 如何影响下一步决策、如何避免上下文窗口被无用信息填满。

### 2.2 新学到的技术点

**MCP（Model Context Protocol）的工程实践**

之前只知道 MCP 是一个标准化的工具协议，实际集成后学到了：

- `stdio` 传输适合本地进程（DataWorks、ODPS），`streamable_http` 适合远程服务
- MCP 工具的 `inputSchema` 可以直接转换为 OpenAI function calling 格式，这是协议设计的精妙之处
- 多 Server 的工具名冲突需要加前缀（`server_name__tool_name`），MCPClientManager 的 `NAME_SEP` 设计解决了这个问题

**SSE 流式输出的前端工程**

为了实现"思考过程可视化"，学到了：

- `fetch()` + `ReadableStream` 可以处理 POST 请求的 SSE（标准 `EventSource` 只支持 GET）
- 前端只需要处理 3 种事件类型（`tool_call` → 显示步骤、`tool_result` → 标记完成、`content` → 渲染答案），协议设计越简单越好
- `AsyncGenerator` 是 Python 实现流式 ReAct 循环的最佳抽象——`yield` 中间事件，`return` 终止循环

---

## 3. 如果重来一次

### 3.1 会做不同的决策

**决策 1：先做评测框架，再做功能实现**

实际过程中是先实现了 3 个 skill 的完整功能，最后才补评测。如果重来，会先定义好 16 个评测用例（包括预期的工具调用链），再开始实现。这样可以：

- 每实现一步就能跑评测看效果，避免"写完才发现方向偏了"
- 评测用例本身就是对需求的精确定义，比自然语言描述更清晰
- 先写测试再写代码——这不就是 TDD 在 Agent 领域的翻版吗

**决策 2：引入 Tool Result 压缩机制**

当前实现中，工具返回的结果（如完整的表结构 JSON、产出 SQL 代码）原样放入上下文。在指标口径场景中，一段产出代码可能有 2000+ token，而 LLM 只需要其中 200 token 的关键逻辑。如果重来，会在 `arun_stream()` 中加一层 tool result 压缩：

- 对于 `get_table_schema` 返回的 JSON，只保留字段名 + 类型 + COMMENT
- 对于 `get_node_code` 返回的 SQL 代码，用正则提取 INSERT/SELECT 核心逻辑，裁掉 SET 参数
- 这能把复杂场景的总 token 从 ~9000 降到 ~5000，降低成本和延迟

**决策 3：为每个业务线维护独立的 project_name 映射表**

测试中发现的最大瑕疵是"无项目名时的推断效率低"（用例 6 试了 4 次才命中 ascp_cdm）。根因是 table-explorer skill 里的映射规则只覆盖了 txcs 业务线。如果重来，会：

- 在 `skills/table-explorer/references/` 下维护一个 `project_mapping.json`，覆盖所有已知业务线的前缀映射
- 或者直接做一个 `search_table` 本地工具，支持模糊表名搜索并返回所在项目——一步到位，不再靠猜

### 3.2 架构层面的反思

**ReAct vs Plan-and-Execute 的选择**

当前选择 ReAct 是因为"已有实现 + 改动最小"。但如果重来，会认真考虑对指标口径场景引入 Plan-and-Execute：

- 先让 LLM 读完 skill 指南后输出一个 plan（"我将按以下 5 步完成"）
- 然后逐步执行 plan，每步执行后检查是否需要修正
- 这样做的好处是 plan 本身可以展示给用户确认，增加透明度和可控性

但 tradeoff 是实现复杂度显著增加（需要 planner prompt、plan parser、step executor），且当前 ReAct + Skill 的组合已经能解决问题。所以这更像是 V2 的优化方向。

---

## 4. 创新点自述

### 4.1 核心创新：Skill 作为"可热加载的隐式 Plan"

这个方案中最有创意的设计是 **Skill 系统的定位——不是知识库，而是"可按需注入上下文的预制执行计划"**。

传统的 RAG 方案把知识切成 chunk 检索后注入上下文，解决的是"LLM 不知道的事实"。Skill 系统解决的是不同层面的问题：**"LLM 知道每个工具怎么用，但不知道该以什么顺序、什么策略组合使用它们"**。

Skill 指南包含的不是事实性知识，而是：
- **工具清单**：这个场景下需要哪些工具（从 41 个中筛选出 5-7 个）
- **编排逻辑**：先调什么、后调什么、什么情况走哪个分支
- **领域约束**：表名前缀怎么映射到项目名、SQL 生成的安全规则

这使得 ReAct Agent 获得了 Plan-and-Execute 的可控性，同时保持了 ReAct 的实现简洁性。换句话说：**Plan 不是 LLM 实时生成的，而是领域专家预写好的，LLM 的工作从"规划+执行"简化为"加载计划+执行"**。

### 4.2 设计巧妙之处：三层意图路由

意图识别没有用独立的分类模型，也没有用 embedding 相似度，而是设计了三层渐进式路由：

```
Layer 1: System Prompt 意图表（轻量级，~100 token）
  → LLM 看到 "xxx表有哪些字段" 就知道该调 load_skill("table-explorer")
  
Layer 2: Skill 摘要（中量级，~200 token）  
  → 每个 skill 的 name + description 始终在上下文中
  → LLM 可以在不确定时比较 4 个 skill 的描述再决策
  
Layer 3: Skill 指南的工作流（重量级，~4000 token/个）
  → 只在 LLM 确定意图后才加载
  → 加载后 LLM 变成精确的步骤执行器
```

这个设计的优雅之处在于：**信息密度随确定性递增**。LLM 初步判断意图时只需要 100 token 的路由表；确认意图后才加载 4000 token 的完整指南。既不浪费上下文窗口，又保证了充足的指导信息。

### 4.3 前端创新：思考过程细致化

前端的"思考过程可视化"不只是技术实现，更是一种用户体验设计：

- **蓝色脉冲点 → 绿色实心点**的状态变化，让用户感受到 Agent 正在"一步步思考"
- 工具名称翻译为中文（`get_table_schema` → "查询表结构"），降低非技术用户的认知负担
- 回答出现后思考区域自动折叠，聚焦最终结果；但用户随时可以展开查看推理过程

这种设计理念的核心是：**把 Agent 的黑箱变成半透明箱——不是把所有 JSON 原文丢给用户，而是用恰到好处的信息密度展示"我在做什么"**。用户信任 Agent 不是因为看到了每个 API 的返回值，而是因为看到了 Agent 的行动序列是合理的——先查表结构，再查血缘，最后生成 SQL，这个过程本身就建立了信任。
