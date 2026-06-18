# MCP 工具使用指南

## 可用工具一览

| 用途 | 工具名 | MCP Server | 关键参数 |
|------|--------|-----------|----------|
| **执行 StarRocks SQL（优先）** | `execute_starrocks_query` | execute-starrocks-query | sql |
| 执行 ODPS SQL（兜底） | `execute_query_sql` | execute-query-sql | sql |
| 查询表生产节点 ID | `query_table_node` | query_table_node | project_name, table_name |
| 查询节点 SQL 代码 | `query_table_node_code` | query_table_node_code | node_id |
| 表级血缘 | `query_table_lineage` | query_table_lineage | project_name, table_name, direction(up/down) |
| 字段级血缘 | `query_table_column_lineage` | query_table_column_lineage | project_name, table_name, column_name, direction |
| 表基本信息 | `query_table_meta_basic_info` | query_table_meta_basic_info | project_name, table_name |
| 表结构（字段+注释） | `query_table_structure` | query_table_structure | project_name, table_name |
| 知识图谱语义搜索 | `search_tables_and_columns` | db-kg-tools | query |

## FBI 元数据查询策略

查询 FBI 元数据表 `s_fbi_catalog_oneday` 时，**优先使用 StarRocks，ODPS 兜底**：

| 查询方式 | 工具 | 表名 | 最新分区写法 |
|---------|------|------|------------|
| **StarRocks（优先）** | `execute_starrocks_query` | `mc_alake.s_fbi_catalog_oneday` | `ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)` |
| **ODPS（兜底）** | `execute_query_sql` | `txcs_ods.s_fbi_catalog_oneday` | `ds = MAX_PT('txcs_ods.s_fbi_catalog_oneday')` |

- 先用 `execute_starrocks_query` 查询湖表，查询效率更高
- 若 StarRocks 查询**出错或超时**，自动回退到 `execute_query_sql` 查询 ODPS 表
- 注意：StarRocks SQL 使用 MySQL 兼容语法，**禁止**使用 ODPS 特有函数（如 `MAX_PT`、`GETDATE` 等）

## 工具使用详解

### execute_starrocks_query（FBI 元数据查询首选）

执行 StarRocks SQL 查询，用于查询已同步到湖表的 FBI 元数据。查询效率高于 ODPS。

```
参数: sql (string) — StarRocks SQL 语句（MySQL 兼容语法）
用途: 查询 FBI 元数据表（mc_alake.s_fbi_catalog_oneday）
注意: 最新分区用 (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)，禁止使用 MAX_PT()
```

### execute_query_sql（FBI 元数据查询兜底）

执行 ODPS SQL 查询，返回结果集。当 StarRocks 查询失败时作为兜底方案。

```
参数: sql (string) — ODPS SQL 语句
用途: 查询元数据表（txcs_ods.s_fbi_catalog_oneday）、数据验证
注意: 最新分区用 MAX_PT('txcs_ods.s_fbi_catalog_oneday')
```

### query_table_node — 查询表的生产节点 ID

通过表名查询该表的生产任务节点 ID，后续可用 `query_table_node_code` 获取节点代码。

```
参数: project_name, table_name
用途: 获取表的生产任务节点 ID
示例: query_table_node(project_name="txcs_ads", table_name="ads_tmcs_360_trd_overall_d_v2")
返回: node_id
```

### query_table_node_code — 查询节点 SQL 代码

通过节点 ID 获取该节点的 SQL 代码。通常与 `query_table_node` 配合使用。

```
参数: node_id, project_env (可选，默认 PROD)
用途: 获取指定节点的 SQL 代码
示例: query_table_node_code(node_id="143106825")
```

### query_table_lineage — 表级血缘

```
参数: project_name, table_name, direction (up/down)
用途: 获取上游或下游表列表
示例: query_table_lineage(project_name="txcs_ads", table_name="ads_tmcs_360_trd_overall_d_v2", direction="up")
```

### query_table_column_lineage — 字段级血缘

```
参数: project_name, table_name, column_name, direction (up/down)
用途: 追溯某个字段的来源
```

### query_table_meta_basic_info — 表基本信息

```
参数: project_name, table_name
用途: 获取表的基本描述、Owner、生命周期等
```

### query_table_structure — 表结构

获取表的完整字段结构，含字段名、类型、注释（COMMENT）。

```
参数: project_name, table_name
用途: 查看字段注释确认口径定义
示例: query_table_structure(project_name="txcs_ads", table_name="ads_tmcs_360_trd_overall_d_v2")
```

### search_tables_and_columns — 知识图谱

```
参数: query (string)
用途: 搜索与问题相关的表和字段信息（语义搜索）
示例: search_tables_and_columns(query="猫超成交金额")
```

## 常用工具组合

### 获取 ADS 产出代码（最常用）

```
# 两步操作：先获取节点 ID，再获取代码
query_table_node(project_name="txcs_ads", table_name="ads_xxx")
→ 返回 node_id

query_table_node_code(node_id=返回的node_id)
→ 返回 SQL 代码
```

### 确认字段口径

```
query_table_structure(project_name="txcs_ads", table_name="ads_xxx")
→ 查看目标字段的 COMMENT 注释
```

### 逐层血缘追溯

```
query_table_lineage(project_name="txcs_ads", table_name="ads_xxx", direction="up")
→ 获取上游表列表
→ 对每个上游表继续调用 query_table_node + query_table_node_code 获取代码
→ 从代码中分析目标字段的计算逻辑
```
