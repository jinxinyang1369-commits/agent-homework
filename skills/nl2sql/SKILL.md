---
name: nl2sql
description: SQL生成。当用户要求写SQL、生成SQL、查某类数据、统计某个指标值时使用。根据自然语言需求结合表结构元数据生成ODPS SQL并可选执行验证。不适用于指标口径追溯（请用fbi-ops-indicator-qa）。
---

# SQL 生成

根据用户的自然语言需求，结合表结构元数据生成可运行的 ODPS SQL。

## 可用工具

| 工具 | 何时调 | 入参 | 出参 |
|------|--------|------|------|
| `dataworks-service__get_table_schema` | 确认表字段名和类型 | `project_name`, `table_name` | 字段列表 |
| `dataworks-service__get_table_ddl` | 查完整建表语句（含分区、生命周期） | `project_name`, `table_name` | DDL |
| `execute-odps-query-sql__execute_query_sql` | 执行 SQL 并返回结果 | `sql`, `project`(可选) | 查询结果 |
| `execute-odps-query-sql__submit_odps_sql` | 提交长时间 SQL 任务（立即返回 logview） | `sql`, `project`(可选) | instance_id + logview |
| `execute-odps-query-sql__fetch_odps_result` | 获取异步 SQL 结果 | `instance_id` | 查询结果 |

## 工作流

### Step 1：理解需求

从用户输入中提取：
- **目标指标**：要查什么（如"订单量"、"GMV"、"UV"）
- **维度**：按什么分组（如"按品类"、"按地区"）
- **筛选条件**：过滤什么（如"华东地区"、"线上渠道"）
- **时间范围**：什么时段（如"上个月"、"最近 7 天"）
- **排序/限制**：TopN、排序方式

### Step 2：确定数据表

- 用户提供了表名 → 直接使用
- 用户未提供表名 → **必须询问用户**使用哪张表，不要猜测

表名前缀与项目映射：

| 表名前缀 | 所属项目 |
|----------|---------|
| `dws_`、`dwd_`、`dim_` | `txcs_cdm` |
| `ads_` | `txcs_ads` |
| `s_`、`ods_` | `txcs_ods` |

### Step 3：查询表结构

调 `get_table_schema(project_name, table_name)` 获取字段列表，确认：
- 目标指标对应的字段名
- 维度字段名
- 筛选字段的名称和类型
- 分区字段（通常是 `ds`）

### Step 4：生成 SQL

根据表结构和用户需求生成 ODPS SQL，遵循下方生成规范。

### Step 5：展示并可选执行

将生成的 SQL 展示给用户。若用户要求执行：
- 短查询：用 `execute_query_sql` 直接执行
- 长查询：用 `submit_odps_sql` 提交，再用 `fetch_odps_result` 取结果

## SQL 生成规范

### 分区处理

```sql
-- 指定日期
WHERE ds = '20260601'

-- 日期范围
WHERE ds >= '20260601' AND ds <= '20260630'

-- 最新分区
WHERE ds = MAX_PT('project_name.table_name')
```

### 常用时间表达式

| 用户说法 | ODPS 写法 |
|---------|----------|
| 今天 | `TO_CHAR(GETDATE(), 'yyyymmdd')` |
| 昨天 | `TO_CHAR(DATEADD(GETDATE(), -1, 'dd'), 'yyyymmdd')` |
| 上个月 | `ds >= TO_CHAR(DATEADD(GETDATE(), -1, 'mm'), 'yyyymm01') AND ds < TO_CHAR(GETDATE(), 'yyyymm01')` |
| 最近 N 天 | `ds >= TO_CHAR(DATEADD(GETDATE(), -N, 'dd'), 'yyyymmdd')` |

### 安全规则

1. **只生成 SELECT 语句**，拒绝 INSERT / UPDATE / DELETE / DROP / ALTER / TRUNCATE
2. **必须包含分区条件**（WHERE ds = ...），避免全表扫描
3. **结果集加 LIMIT**：默认 LIMIT 100，用户明确要求全量时可去掉
4. **不要用 SELECT \***：明确列出需要的字段

## 输出格式

```sql
-- 需求：{一句话概括}
-- 数据表：{project.table}
SELECT
    {字段}
FROM {project.table}
WHERE ds = {分区条件}
  AND {筛选条件}
GROUP BY {分组字段}
ORDER BY {排序字段} DESC
LIMIT 100
;
```

输出 SQL 后简要说明关键字段的含义（来自 COMMENT），帮助用户理解结果。

## 注意事项

1. 用户未提供表名时**必须询问**，不要凭想象编造表名
2. 先用 `get_table_schema` 确认字段名再生成 SQL，避免字段名错误
3. ODPS SQL 字符串用单引号，表名/字段名不需要反引号
4. ODPS 不支持在子查询中使用 LIMIT
5. 聚合函数：`SUM()`、`COUNT()`、`COUNT(DISTINCT ...)`、`AVG()`、`MAX()`、`MIN()`
