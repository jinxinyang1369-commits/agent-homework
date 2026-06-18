# FBI 元数据表结构

## 背景知识

- **FBI** 是公司内部的 BI 可视化平台，通过配置数据集（SQL）+ 拖拽组件来展示数据
- 数仓分层：DWD/DWS（公共层）→ ADS（应用层）→ FBI 数据集（SQL 查询）→ FBI 看板展示
- 指标数据不一致的根因通常在于：不同数据集引用了不同的 ADS 表，或相同 ADS 表但 SQL 逻辑（过滤条件、聚合方式、JOIN 关系）不同
- **关键经验**: 即使两张表中存在同名字段（如 `pay_ord_amt`），其业务口径也可能不同。必须查看字段注释（COMMENT）来确认口径差异

## 核心元数据表

`s_fbi_catalog_oneday`（按日分区），已同步到湖表，**优先使用 StarRocks 查询**：

| 查询方式 | 表名 | 最新分区写法 | MCP 工具 |
|---------|------|------------|----------|
| **StarRocks（优先）** | `mc_alake.s_fbi_catalog_oneday` | `ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)` | `execute_starrocks_query` |
| **ODPS（兜底）** | `txcs_ods.s_fbi_catalog_oneday` | `ds = MAX_PT('txcs_ods.s_fbi_catalog_oneday')` | `execute_query_sql` |

### 字段清单

| 字段 | 类型 | 说明 |
|------|------|------|
| pro_id | STRING | 产品/站点 ID |
| pro_name | STRING | 产品/站点名称 |
| pro_lv1_menu | STRING | 站点/产品 一级菜单 |
| pro_lv2_menu | STRING | 站点/产品 二级菜单 |
| pro_lv3_menu | STRING | 站点/产品 三级菜单 |
| pro_lv4_menu | STRING | 站点/产品 四级菜单 |
| pro_leaf_menu | STRING | 叶子菜单名称，**报表名匹配首选字段** |
| report_id | STRING | 报表 ID（数字字符串） |
| report_name | STRING | 报表真实定义名称 |
| report_type | STRING | 报表类型（page / f2report） |
| report_url | STRING | 报表访问 URL |
| creator_nick | STRING | 创建者花名 |
| creator_id | STRING | 创建者 ID |
| widget_name | STRING | 组件名称（看板上的模块名） |
| dataset_id | STRING | 数据集 ID（数字字符串） |
| indicator | STRING | 指标，格式 `看板显示名:数据集字段名` |
| indicator_type | STRING | 指标类型：`normal`（普通）/ `extend`（扩展） |
| extend_expr | STRING | 扩展指标表达式，仅 `indicator_type='extend'` 时有值 |
| dim_list | STRING | 维度列表，格式 `看板维度名:数据集维度名,维度2:维度2` |
| dataset_type | STRING | 数据集类型：`simple`（普通）/ `composite`（复合） |
| sql_code | STRING | 数据集完整 SQL 代码 |
| sub_datasets_json | STRING | 子数据集 JSON 列表，仅 `dataset_type='composite'` 时有值，含子数据集 id/名称/代码信息 |
| uv_value | STRING | UV 值分层 |
| 30d_uv | STRING | 近 30 天 UV |
| ds | STRING | 分区字段（yyyyMMdd） |

### 菜单层级说明

菜单字段描述了报表在数据产品中的位置层级：

```
pro_lv1_menu（最粗，如"天猫超市"）
  └─ pro_lv2_menu
      └─ pro_lv3_menu
          └─ pro_lv4_menu
              └─ pro_leaf_menu（最细，接近用户口中的"报表名"）
```

用户提问时说的"XX 报表"往往对应的是 `pro_leaf_menu`（叶子菜单名称），而非 `report_name`（报表定义名称）。

### indicator 字段格式

格式：`"看板显示名:数据集字段名"`

```
示例：成交件数:当日成交件数
```

- 冒号前为**看板上展示的名称**（用户提问时通常使用这个名称）
- 冒号后为**数据集中实际的字段名**
- 匹配用户输入时，**优先匹配冒号前的看板显示名**
- 若冒号前未命中，再尝试匹配冒号后的数据集字段名，最后模糊兜底

### dim_list 字段格式

格式：`"看板维度名:数据集维度名,看板维度名2:数据集维度名2"`

```
示例：创建人:创建人,创建人ID:创建人id,券ID:券id,券名称:券名称
```

- 按逗号分割得到多个维度对
- 每个维度对按冒号分割：`[看板维度名, 数据集维度名]`
- 用户提问时使用的是看板维度名（冒号前）

### indicator_type 与 extend_expr

- `indicator_type = 'normal'`：普通指标，计算逻辑在数据集 SQL（sql_code）中
- `indicator_type = 'extend'`：扩展指标，由 FBI 页面配置的表达式计算（如 `field_a / field_b * 100`），不在 sql_code 中体现
- 扩展指标需先获取 `extend_expr` 了解计算逻辑，再对表达式中引用的基础字段分别追溯

### sql_code 字段

直接从元数据表获取数据集的完整 SQL 代码，无需通过浏览器抓取。若 sql_code 为空，可从同 dataset_id 的其他记录查找。

### dataset_type 与 sub_datasets_json（复合数据集）

- `dataset_type = 'simple'`（或空）：普通数据集，sql_code 中直接包含完整的 SQL 逻辑（SELECT ... FROM ADS 表）
- `dataset_type = 'composite'`：**复合数据集**，由多个子数据集组合而成

**复合数据集的 sql_code 特征**：不直接引用 ADS 表，而是通过 `create table xxx from {子数据集ID};` 语法引用子数据集，然后对子数据集做 JOIN/计算。

示例：
```sql
#set($lastDate = @FWVGF.grv_month($statDate,-1,'yyyyMMdd'))
create table cur from 46111006;           -- 引用子数据集 46111006
create table monCom from 46111006 where statDate = '$lastDate';
select cur.点击pv as 点击pv, safe_div(cur.点击pv, monCom.点击pv) - 1 as 点击pv_月环比
from cur left join monCom on ...
```

**当遇到复合数据集时**：
1. sql_code 中的 `create table xxx from {id}` 只是引用子数据集，指标的真正 SQL 逻辑在子数据集的代码中
2. 需要通过 `sub_datasets_json` 字段获取子数据集的 SQL 代码
3. 先在 sql_code 中找到目标指标字段引用了哪个子数据集（如 `cur.点击pv`，cur 来自 `46111006`），再去 sub_datasets_json 中查该子数据集的 SQL

**sub_datasets_json 字段格式**：

JSON 数组，每个元素包含子数据集的 id、名称和 SQL 代码：
```json
[
  {
    "sub_dataset_id": "46111006",
    "sub_dataset_name": "xxx子数据集",
    "sub_dataset_sql_code": "SELECT ... FROM txcs_ads.ads_xxx ..."
  },
  {
    "sub_dataset_id": "46111007",
    "sub_dataset_name": "yyy子数据集",
    "sub_dataset_sql_code": "SELECT ... FROM txcs_ads.ads_yyy ..."
  }
]
```

**解析方式**：

推荐使用逐索引查询法（简单高效，复合数据集最多嵌套三四个子数据集）：
```sql
-- StarRocks（优先）：先查 $[0]，如果不是目标子数据集，改为 $[1]、$[2]... 最多查 3~4 次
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
  AND dataset_id = '{dataset_id}'
  AND GET_JSON_OBJECT(sub_datasets_json, '$[0].sub_dataset_id') = '{想要查询的子数据集id}';
-- 若 $[0] 未命中，将 $[0] 改为 $[1] 再查，以此类推
-- 若 StarRocks 出错/超时，回退 ODPS：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

备选方案（仅 ODPS 兜底时使用，LATERAL VIEW + EXPLODE 是 ODPS 语法，StarRocks 不支持）：

使用 LATERAL VIEW + EXPLODE 遍历 JSON 数组中的所有子数据集：
```sql
-- ODPS 专用语法
SELECT
    GET_JSON_OBJECT(sub_item, '$.sub_dataset_id')       AS sub_dataset_id,
    GET_JSON_OBJECT(sub_item, '$.sub_dataset_name')     AS sub_dataset_name,
    GET_JSON_OBJECT(sub_item, '$.sub_dataset_sql_code') AS sub_dataset_sql_code
FROM txcs_ods.s_fbi_catalog_oneday
LATERAL VIEW EXPLODE(
    SPLIT(
        REGEXP_REPLACE(
            REGEXP_REPLACE(sub_datasets_json, '^\\[|\\]$', ''),
            '\\}\\s*,\\s*\\{', '}|||{'
        ),
        '\\|\\|\\|'
    )
) t AS sub_item
WHERE ds = MAX_PT('txcs_ods.s_fbi_catalog_oneday')
  AND dataset_id = '{dataset_id}'
  AND dataset_type = 'composite'
  AND sub_datasets_json IS NOT NULL AND sub_datasets_json != '';
```

或使用索引遍历（ODPS 专用，一次性获取所有，较复杂，不推荐）：
```sql
-- ODPS 专用语法
SELECT
    GET_JSON_OBJECT(sub_datasets_json, CONCAT('$[', idx, '].sub_dataset_id'))       AS sub_dataset_id,
    GET_JSON_OBJECT(sub_datasets_json, CONCAT('$[', idx, '].sub_dataset_name'))     AS sub_dataset_name,
    GET_JSON_OBJECT(sub_datasets_json, CONCAT('$[', idx, '].sub_dataset_sql_code')) AS sub_dataset_sql_code
FROM txcs_ods.s_fbi_catalog_oneday
LATERAL VIEW EXPLODE(ARRAY(0,1,2,3,4,5,6,7,8,9)) t AS idx
WHERE ds = MAX_PT('txcs_ods.s_fbi_catalog_oneday')
  AND dataset_id = '{dataset_id}'
  AND GET_JSON_OBJECT(sub_datasets_json, CONCAT('$[', idx, '].sub_dataset_id')) IS NOT NULL;
```

## 常见 ODPS 项目名

| 项目 | 层级 | 表名示例 |
|------|------|----------|
| `txcs_ads` | 应用层 ADS | ads_tmcs_360_xxx, ads_tmcs_byrm_xxx |
| `txcs_cdm` | 公共层 DWD/DWS/DIM | dim_tmcs_itm, dws_trd_xxx |
| `txcs_ods` | 原始层 + FBI 元数据 | s_fbi_catalog_oneday |
