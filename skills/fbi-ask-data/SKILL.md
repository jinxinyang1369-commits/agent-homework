---
name: fbi-ask-data
description: ChatBI 问数技能。当用户要查询销售额/订单量/UV/GMV/支付用户数等具体指标值（含同环比、TopN、按地区/品类/渠道/时间维度筛选聚合），或提供 fbi.alibaba-inc.com 的报表/数据集 URL 要在指定资源里问数时使用。不适用于复杂洞察分析、归因分析、报表解读、生成网页报告/PPT/数字文档。
---

# FBI ChatBI 问数

通过 ChatBI 开放 API 完成「指标快速问数」。流程：可选解析资源 URL → 提交问题拿到 answer_message_id → 反复短轮询直到 finished=true → 把结果整理给用户。

## 可用工具

| 工具 | 何时调 | 入参 | 出参（JSON 字符串） |
|------|--------|------|---------------------|
| `local__fbi_parse_resource_url` | 用户提供 FBI URL，先拿 resource_id | `url: str` | `{resource_id, resource_type, source_url}` |
| `local__fbi_get_or_create_session` | 一般不主动调；create_chat 内部已自动处理 | `session_name?: str` | `{session_id}` |
| `local__fbi_create_chat` | 提交问题，立即返回任务 ID | `question: str`, `resource_info?: {resourceId, resourceType}` | `{answer_message_id, question_message_id}` |
| `local__fbi_query_chat_result` | 拿到 answer_message_id 后**反复调**直到 finished=true | `answer_message_id: str` | `{finished, think, summary, final_answer?, data?}` |

任一工具失败会返回 `{"error": "..."}` 字符串，请把错误原因明确告诉用户。

## 工作流

按用户输入的形态选分支。**禁止凭空编 URL** —— 用户没给 URL 时,绝不允许自己拼一个 `/fbi/site/page.htm?id=...` 之类的字符串去调 `parse_resource_url`,因为 FBI 接口会以错误的 siteId/menuId 语义解析,导致整个流程失败。

### 分支 A：用户**原文**给了完整 FBI URL（以 `http://` / `https://` 开头）

1. 调 `local__fbi_parse_resource_url(url=...)` → 拿 `{resource_id, resource_type}`
2. 调 `local__fbi_create_chat(question="...", resource_info={"resourceId": ..., "resourceType": ...})` → 拿 `answer_message_id`
3. 反复调 `local__fbi_query_chat_result(answer_message_id=...)`，直到 `finished == true`
4. 把 `final_answer` / `summary` / `data` 整理后回给用户

### 分支 B：用户给了**资源 ID + 明确的资源类型**（无 URL，常见如「id 是 1673453 的报表」）

**跳过 `parse_resource_url`**（你没有 URL 可解析，编一个只会得到错误）。直接：

1. 根据用户措辞判断 `resourceType`：
   - 「报表 / 看板 / 页面 / page」→ `report`
   - 「数据集 / dataset」→ `dataset`
2. 调 `local__fbi_create_chat(question="...", resource_info={"resourceId": "<用户给的 ID>", "resourceType": "report"|"dataset"})`
3. 反复轮询直到 `finished == true`

### 分支 C：纯自然语言问数（无 URL 也无 ID）

1. 直接调 `local__fbi_create_chat(question="...")`
2. 反复轮询

### 分支 D：续聊

会话由 `local__fbi_create_chat` 内部按 1 小时过期自动管理，无需关心，直接走 A / B / C。

## 关于组件 / 看板内子模块

API 只支持 `report` / `dataset` 两级 attachment，**没有 widget / 组件级别的 resource_info**。
如果用户指定了组件名（如「组件是行业概览」），**把它写进 `question` 文本**，不要尝试塞 resource_info。

**示例改写：**

> 用户原话：「查看 id=1673453 的报表中，组件=行业概览，查询 2026 年 3 至 5 月内数码家电的支付 GMV」

应组织成：
- `resource_info = {"resourceId": "1673453", "resourceType": "report"}`
- `question = "在『行业概览』组件中，查询 2026 年 3 月至 5 月内，行业=数码家电下，支付 GMV 按求和统计"`

## 提问范式（决定问数命中率的关键）

把用户问题按以下范式重组后再传给 `local__fbi_create_chat`：

> **【时间范围】内，【筛选条件】下，【指标】按【聚合方式】统计，按【分组维度】展示，【对比方式】，【排序/TopN】**

各部分按需组合，不必全部包含。

**示例：**

1. **查总量**：「查询本月内，地区=华东下，销售额按求和统计。」
2. **加筛选**：「查询上月内，地区=华东、渠道=APP下，订单量按求和统计。」
3. **加分组**：「查询最近 30 天内，地区=华东下，销售额按求和统计，按城市展示。」
4. **加同环比**：「查询本季度内，渠道=电商下，支付用户数按去重计数统计，按月展示，显示同比和环比。」
5. **完整组合**：「查询 2024 年 3 月内，地区=华南、品类=家电下，销售额按求和统计，按品牌展示，显示同比，按销售额降序，返回前 10 名。」

## 调用链示例

### 例 1：纯关键词问数

```
local__fbi_create_chat(question="查询本月内，地区=华东下，销售额按求和统计")
→ {"answer_message_id": "xxx", "question_message_id": "yyy"}

local__fbi_query_chat_result(answer_message_id="xxx")
→ {"finished": false, "think": "..."}     # 还在跑，再调一次

local__fbi_query_chat_result(answer_message_id="xxx")
→ {"finished": true, "summary": "...", "final_answer": "...", "data": {...}}
```

### 例 2：关联报表问数

```
local__fbi_parse_resource_url(url="https://fbi.alibaba-inc.com/fbi/site/page.htm?id=1659642&menuId=3")
→ {"resource_id": "1659642", "resource_type": "report", ...}

local__fbi_create_chat(
  question="查询上月内，地区=华东、渠道=APP下，订单量按求和统计",
  resource_info={"resourceId": "1659642", "resourceType": "report"}
)
→ {"answer_message_id": "...", ...}

# 反复调 local__fbi_query_chat_result 直到 finished=true
```

### 例 3：关联数据集问数

```
local__fbi_parse_resource_url(url="https://fbi.alibaba-inc.com/fbi/dataset/71959005/edit.htm")
→ {"resource_id": "71959005", "resource_type": "dataset", ...}

local__fbi_create_chat(
  question="查询最近 7 天的 DAU 指标值",
  resource_info={"resourceId": "71959005", "resourceType": "dataset"}
)
```

## 重要规则

1. **不要重复 create_chat**：拿到 `answer_message_id` 后只调 `query_chat_result` 轮询，不要再次提交问题。
2. **轮询次数控制**：单次轮询最多 30 秒，正常问数 30 秒~3 分钟，预期调用 1~6 次。**连续 30 次仍未 finished（≈15 分钟），向用户报告超时并停止**。
3. **资源关联**：能拿到 `resource_id` 时**必须**用 `resource_info` 关联，命中率显著高于裸问。
4. **结果展示**：把 `summary`（含「详细执行过程 url」）原样展示给用户，便于排查；`data.queries[].columns + data` 适合渲染表格。

## 不适用场景（请改用其他能力）

- 复杂数据洞察分析、归因分析、异动分析
- 趋势深度解读、报表解读
- 生成网页报告 / PPT / 数字文档 / Excel 报告
- 指标口径答疑、血缘追溯、公共层 SQL 输出（请使用 fbi-ops-indicator-qa）
