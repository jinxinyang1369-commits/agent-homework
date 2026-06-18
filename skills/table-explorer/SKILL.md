---
name: table-explorer
description: 表/字段理解。当用户问"xxx表有哪些字段"、"字段含义"、"上下游血缘"、"这张表是干什么的"、"产出逻辑"、"谁在用这张表"等表元数据相关问题时使用。
---

# 表/字段理解

帮助用户快速理解 ODPS 表的结构、字段含义、血缘关系和产出逻辑。

## 可用工具

| 工具 | 何时调 | 入参 | 出参 |
|------|--------|------|------|
| `dataworks-service__get_table_schema` | 查表结构（列名、类型、COMMENT） | `project_name`, `table_name` | 字段列表 |
| `dataworks-service__get_table_ddl` | 查完整 DDL 建表语句 | `project_name`, `table_name` | DDL SQL |
| `dataworks-service__get_meta_table_basic_info` | 查表基本信息（环境、是否视图、创建时间） | `project_name`, `table_name` | 基本信息 |
| `dataworks-service__get_meta_table_lineage` | 查表级血缘（上游/下游） | `project_name`, `table_name`, `direction`(up/down) | 血缘列表 |
| `dataworks-service__get_meta_column_lineage` | 查字段级血缘 | `project_name`, `table_name`, `column_name`, `direction` | 字段血缘 |
| `dataworks-service__query_table_node` | 查表的生产节点 ID | `project_name`, `table_name` | node_id |
| `dataworks-service__get_node_code` | 通过节点 ID 查产出 SQL 代码 | `node_id` | SQL 代码 |

## 表名与项目推断

用户可能只给表名不给项目名。根据表名前缀推断所属项目：

| 表名前缀 | 所属项目 | 数据层级 |
|----------|---------|---------|
| `dws_` | `txcs_cdm` | DWS 汇总层 |
| `dwd_` | `txcs_cdm` | DWD 明细层 |
| `dim_` | `txcs_cdm` | DIM 维表 |
| `ads_` | `txcs_ads` | ADS 应用层 |
| `s_`、`ods_` | `txcs_ods` | ODS 贴源层 |

无法推断时，直接问用户确认项目名。

## 工作流

### 基本查询（用户问表结构 / 字段含义）

1. 从用户输入中提取表名，推断 `project_name`
2. 调 `get_table_schema(project_name, table_name)` → 获取字段列表和 COMMENT
3. 整理输出：表格格式展示字段名、类型、含义

### 深度理解（用户问"这张表是干什么的" / "产出逻辑"）

1. 从用户输入中提取表名，推断 `project_name`
2. 调 `get_table_schema(project_name, table_name)` → 字段列表
3. 调 `get_meta_table_lineage(project_name, table_name, direction="up")` → 上游依赖
4. （可选）调 `query_table_node(project_name, table_name)` → 拿到 `node_id`，再调 `get_node_code(node_id)` → 查看产出 SQL
5. 整理输出：表用途总结 + 字段说明表格 + 上游血缘链路

### 血缘查询（用户问上下游）

1. 从用户输入中提取表名，推断 `project_name`
2. 根据用户意图确定 `direction`：
   - "上游" / "数据来源" / "从哪来" → `direction="up"`
   - "下游" / "谁在用" / "影响哪些" → `direction="down"`
   - 未指定 → 默认查上游
3. 调 `get_meta_table_lineage(project_name, table_name, direction=...)` → 血缘列表
4. （可选）若用户问字段级血缘，调 `get_meta_column_lineage(...)`
5. 整理输出：按项目分组展示血缘关系

## 输出格式

### 表结构查询

```
## 表结构：{project}.{table}

| 字段名 | 类型 | 含义 |
|--------|------|------|
| field_a | STRING | xxx |
| field_b | BIGINT | yyy |

分区字段：`ds` (STRING)
生命周期：N 天
```

### 血缘查询

```
目标表: project.table_name
  上游:
  ├── project_a.table_1
  ├── project_a.table_2
  └── project_b.table_3
```

## 注意事项

1. `project_name` 和 `table_name` 是所有工具的必填参数，务必先确认
2. 字段 COMMENT 是理解字段含义的主要依据，没有 COMMENT 的字段如实标注"无注释"
3. 血缘查询结果按 `direction` 返回单向血缘，需要双向时调用两次
4. 若 `query_table_node` 返回空，说明该表无调度节点（可能是手动建表或外部导入）
