# SQL 查询模板集

> FBI 元数据查询**优先使用 `execute_starrocks_query`** 查询湖表 `mc_alake.s_fbi_catalog_oneday`；若 StarRocks 出错/超时，回退到 `execute_query_sql` 查询 ODPS 表 `txcs_ods.s_fbi_catalog_oneday`。
>
> **StarRocks 与 ODPS 分区写法对照**：
> - StarRocks: `ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)`
> - ODPS 兜底: `ds = MAX_PT('txcs_ods.s_fbi_catalog_oneday')`

## 报表匹配模板

### 按 URL 中的 pageId 匹配

用户提供了包含 `pageId=xxx` 的 FBI 链接时直接匹配：

```sql
-- StarRocks（优先）
SELECT DISTINCT report_name, report_id, pro_leaf_menu,
       pro_lv1_menu, pro_lv2_menu, widget_name, dataset_id
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND report_id = '{pageId}';
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

### 按报表名匹配（优先叶子菜单）

用户说"XX报表"但未给链接时，优先匹配 `pro_leaf_menu`：

```sql
-- StarRocks（优先）
SELECT DISTINCT report_name, report_id, pro_leaf_menu,
       pro_lv1_menu, pro_lv2_menu, widget_name, dataset_id
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND (
    pro_leaf_menu LIKE '%{报表名关键词}%'   -- 优先级1: 叶子菜单
    OR report_name LIKE '%{报表名关键词}%'  -- 优先级2: 报表定义名称
  );
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

### 按菜单层级缩小范围

用户提到了产品线/站点时，用菜单层级辅助定位：

```sql
-- StarRocks（优先）
SELECT DISTINCT report_name, report_id, pro_leaf_menu, widget_name, dataset_id
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND pro_lv1_menu LIKE '%{站点关键词}%'
  AND pro_leaf_menu LIKE '%{报表名关键词}%';
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

## 指标搜索模板

### 按指标名三级匹配

```sql
-- StarRocks（优先）
SELECT report_name, report_id, widget_name, dataset_id,
       indicator, indicator_type, extend_expr, dim_list,
       dataset_type, sql_code, sub_datasets_json
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND (
    indicator LIKE '{指标关键词}:%'        -- 优先级1: 匹配看板显示名（冒号前）
    OR indicator LIKE '%:{指标关键词}'      -- 优先级2: 匹配数据集字段名（冒号后）
    OR indicator LIKE '%{指标关键词}%'      -- 优先级3: 模糊兜底
  );
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

### 按报表 ID + 指标联合查询

```sql
-- StarRocks（优先）
SELECT report_name, widget_name, dataset_id,
       indicator, indicator_type, extend_expr, dim_list,
       dataset_type, sql_code, sub_datasets_json
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND report_id = '{report_id}'
  AND indicator LIKE '{指标关键词}:%';
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

### 按报表名/ID 查看全部组件

```sql
-- StarRocks（优先）

-- 按报表 ID
SELECT widget_name, dataset_id, indicator, indicator_type, dim_list
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND report_id = '{report_id}';

-- 按报表名（叶子菜单优先）
SELECT widget_name, dataset_id, indicator, indicator_type, dim_list
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND (pro_leaf_menu LIKE '%{报表关键词}%' OR report_name LIKE '%{报表关键词}%');
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

## 扩展指标查询模板

查询指标时同时获取指标类型、扩展表达式和数据集类型：

```sql
-- StarRocks（优先）
SELECT indicator, indicator_type, extend_expr, dataset_id,
       dataset_type, sql_code, sub_datasets_json
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND report_id = '{report_id}'
  AND indicator LIKE '{指标关键词}:%';
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

- `indicator_type = 'normal'` → 直接分析 sql_code
- `indicator_type = 'extend'` → 先解析 extend_expr，再对其中引用的基础字段分别分析 sql_code
- `dataset_type = 'composite'` → 复合数据集，需进一步查看子数据集 SQL（见下方模板）

## 复合数据集子数据集查询模板

当 `dataset_type = 'composite'` 时，sql_code 中通过 `create table xxx from {子数据集ID}` 引用子数据集。
需从 `sub_datasets_json` 获取子数据集的实际 SQL 代码。

### 推荐：逐索引查询法（简单高效）

复合数据集最多嵌套三四个子数据集，用索引逐个查询即可，无需复杂的 EXPLODE 操作。

**先查 $[0]**：

```sql
-- StarRocks（优先）
SELECT
    GET_JSON_OBJECT(sub_datasets_json, '$[0].sub_dataset_id')       AS sub_dataset_id,
    GET_JSON_OBJECT(sub_datasets_json, '$[0].sub_dataset_name')     AS sub_dataset_name,
    GET_JSON_OBJECT(sub_datasets_json, '$[0].sub_dataset_sql_code') AS sub_dataset_sql_code,
    sub_datasets_json
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND report_id = '{已定位到的看板id}'
  AND indicator = '{已定位到的指标名称}'
  AND widget_name = '{已定位到的组件}'
  AND dataset_id = '{已定位到的数据集id}'
  AND GET_JSON_OBJECT(sub_datasets_json, '$[0].sub_dataset_id') = '{想要查询的子数据集id}';
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

**若 $[0] 未命中，继续查 $[1]、$[2]...**：

```sql
-- StarRocks（优先），将 $[0] 替换为 $[1]
SELECT
    GET_JSON_OBJECT(sub_datasets_json, '$[1].sub_dataset_id')       AS sub_dataset_id,
    GET_JSON_OBJECT(sub_datasets_json, '$[1].sub_dataset_name')     AS sub_dataset_name,
    GET_JSON_OBJECT(sub_datasets_json, '$[1].sub_dataset_sql_code') AS sub_dataset_sql_code
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND report_id = '{已定位到的看板id}'
  AND indicator = '{已定位到的指标名称}'
  AND widget_name = '{已定位到的组件}'
  AND dataset_id = '{已定位到的数据集id}'
  AND GET_JSON_OBJECT(sub_datasets_json, '$[1].sub_dataset_id') = '{想要查询的子数据集id}';
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

> 最多查 3~4 次就能找到目标子数据集。如果第一次查到就是目标 ID，无需继续。

## 数据集 SQL 获取模板

```sql
-- StarRocks（优先）
SELECT DISTINCT dataset_id, sql_code
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND dataset_id = '{dataset_id}'
  AND sql_code IS NOT NULL AND sql_code != '';
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

## 报表搜索模板（用于 fbi-ops-report-search）

### 按指标搜索看板

```sql
-- StarRocks（优先）
SELECT report_name, report_id, report_url, widget_name,
       indicator, dim_list, `30d_uv`,
       pro_lv1_menu, pro_leaf_menu
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND (
    indicator LIKE '{指标关键词}:%'
    OR indicator LIKE '%:{指标关键词}'
    OR indicator LIKE '%{指标关键词}%'
  )
ORDER BY `30d_uv` DESC;
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

### 按维度搜索看板

```sql
-- StarRocks（优先）
SELECT report_name, report_id, report_url, widget_name,
       indicator, dim_list, `30d_uv`,
       pro_lv1_menu, pro_leaf_menu
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND dim_list LIKE '%{维度关键词}:%'
ORDER BY `30d_uv` DESC;
-- ODPS 兜底：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

## 数据验证模板（用于差异分析）

```sql
SELECT SUM({metric_field}) AS value
FROM {project}.{table_name}
WHERE ds = '{date}'
  AND {dimension_filters};
```
