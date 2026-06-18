# 口径答疑详细工作流

## 通用血缘查询流程

当用户想了解某个指标的完整计算链路时执行此流程。

### Step 1: 理解用户意图

提取关键信息：
- 指标名称（用户通常使用看板上显示的名称）
- 报表名称或报表 ID（从用户输入中提取，或通过 FBI URL 的 pageId 获取）
- 数据集 ID（如果用户直接提供）
- 用户角色判断（业务 vs 技术）

### Step 2: 查询 FBI 元数据

使用 `execute_starrocks_query`（优先）或 `execute_query_sql`（兜底）查询 `s_fbi_catalog_oneday` 定位指标所在的数据集。

**指标匹配策略**（按优先级）：

```sql
-- StarRocks（优先），使用 execute_starrocks_query
SELECT report_name, report_id, widget_name, dataset_id,
       indicator, indicator_type, extend_expr, dim_list,
       dataset_type, sql_code, sub_datasets_json
FROM mc_alake.s_fbi_catalog_oneday
WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
  AND report_id = '{report_id}'  -- 若有 report_id
  AND (
    indicator LIKE '{用户输入}:%'        -- 优先级1: 匹配看板显示名（冒号前）
    OR indicator LIKE '%:{用户输入}'      -- 优先级2: 匹配数据集字段名（冒号后）
    OR indicator LIKE '%{用户输入}%'      -- 优先级3: 模糊兜底
  );
-- 若 StarRocks 出错/超时，回退 ODPS：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

若未提供 report_id，去掉 report_id 条件，用报表名匹配（pro_leaf_menu 优先）。

### Step 3: 指标类型判断

检查查询结果中的 `indicator_type` 字段：

**normal（普通指标）**：
- 计算逻辑在 sql_code 中 → 直接进入 Step 4

**extend（扩展指标）**：
1. 获取 `extend_expr`（如 `field_a / field_b * 100`）
2. 解析表达式中引用的各个基础字段名
3. 在同 dataset_id 的 normal 指标记录中，匹配每个基础字段
4. 对每个基础字段分别执行 Step 4 ~ Step 7
5. 在最终输出中说明：指标 = extend_expr(基础指标A, 基础指标B, ...)

> 若 extend_expr 为空，退化为普通指标流程，并提示用户该指标标记为扩展但缺少表达式。

### Step 4: 获取数据集 SQL

首先检查 `dataset_type` 字段判断数据集类型。

#### 4A: 普通数据集（dataset_type = 'simple' 或空）

直接从查询结果的 `sql_code` 字段获取数据集 SQL。

若 `sql_code` 为空：
1. 用 `execute_starrocks_query`（优先）从同一表其他记录中查找该 dataset_id 的 sql_code：
   ```sql
   -- StarRocks（优先）
   SELECT DISTINCT sql_code FROM mc_alake.s_fbi_catalog_oneday
   WHERE ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)
     AND dataset_id = '{dataset_id}'
     AND sql_code IS NOT NULL AND sql_code != '';
   -- 若 StarRocks 出错/超时，回退 ODPS：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
   ```
2. 若仍无结果，提示用户手动提供数据集 SQL

#### 4B: 复合数据集（dataset_type = 'composite'）⚠️ 特殊处理

复合数据集的 sql_code 不直接引用 ADS 表，而是通过 `create table xxx from {子数据集ID}` 引用子数据集。
需要额外步骤获取子数据集的实际 SQL。

**Step 4B.1: 解析别名映射**

从 sql_code 中提取所有 `create table {别名} from {子数据集ID}` 的映射关系：

```
示例 sql_code:
  create table cur from 46111006;
  create table monCom from 46111006 where statDate = '$lastDate';
  create table com from 46111006 where statDate = '$lastYear';
  select cur.点击pv as 点击pv, ...

解析结果:
  cur    → 子数据集 46111006（当期）
  monCom → 子数据集 46111006（上月）
  com    → 子数据集 46111006（去年同期）
```

**Step 4B.2: 定位目标字段的来源别名**

在 SELECT 子句中找到目标指标字段引用了哪个别名：
- `cur.点击pv as 点击pv` → 字段"点击pv"来自别名 `cur`
- `safe_div(cur.点击pv, monCom.点击pv) - 1 as 点击pv_月环比` → "点击pv_月环比"基于 `cur` 和 `monCom` 计算

**Step 4B.3: 确定子数据集 ID**

通过别名映射找到子数据集 ID：`cur` → `46111006`

**Step 4B.4: 获取子数据集 SQL**

从 `sub_datasets_json` 中查询目标子数据集的 SQL 代码，使用逐索引查询法（简单高效）：

```sql
-- StarRocks（优先）：先查 $[0]，如果 sub_dataset_id 匹配目标子数据集，直接使用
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
  AND GET_JSON_OBJECT(sub_datasets_json, '$[0].sub_dataset_id') = '{目标子数据集id}';
-- 若 StarRocks 出错/超时，回退 ODPS：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
```

- 若 `$[0]` 未命中（结果为空），将 `$[0]` 改为 `$[1]` 再查
- 复合数据集最多嵌套三四个子数据集，最多查 3~4 次即可找到
- 找到后 `sub_dataset_sql_code` 就是该子数据集的实际 SQL

**Step 4B.5: 切换分析对象**

将后续 Step 5~8 的分析对象从复合数据集的 sql_code 切换为子数据集的 SQL 代码。
子数据集的 SQL 通常是标准的 `SELECT ... FROM txcs_ads.ads_xxx` 格式，可以按正常流程分析。

**Step 4B.6: 记录复合数据集层面的额外计算**

如果目标指标涉及环比/同比等计算（如 `safe_div(cur.xx, monCom.xx) - 1`），在最终输出中说明：
- 基础指标值来自子数据集 SQL（公共层 SQL 输出这部分）
- 环比/同比计算发生在 FBI 复合数据集的 SQL 层面（文字说明即可）

### Step 5: 解析 SQL

使用推理能力识别 SQL 中引用的表名：
- FROM 子句后的表名
- JOIN 子句后的表名
- 子查询和 CTE 中引用的表名
- 注意区分临时表（无 project 前缀）和实际 ODPS 表（带 project 前缀如 txcs_ads.xxx）

### Step 6: 追溯血缘

对识别出的 ADS 表，调用 `query_table_lineage` 获取上游：

```
query_table_lineage(project_name, table_name, direction='up')
```

常见项目名映射：
- `txcs_ads` — 应用层 ADS 表
- `txcs_cdm` — 公共层 DWD/DWS/DIM 表
- `txcs_ods` — 原始层 ODS 表

默认追溯 3 层（ADS → DWS → DWD），最多 5 层。

> **⚠️ 关键检查点：不要在这里停下！**
> 完成血缘追溯后，你已经知道了上游的 DWS/DWD 表名。但这只是中间结果。
> **你必须继续执行 Step 7（获取 ADS 产出代码）和 Step 8（构建公共层 SQL）。**
> 如果跳过这两步直接输出，用户将只看到血缘关系而没有可运行的 SQL，这是不合格的输出。

### Step 7: 获取 ADS 产出代码（⚠️ 必须执行，不可跳过）

对关键节点获取 ETL 逻辑（**两步操作，必须执行**）：

```
# 必须执行 Step 1: 获取节点 ID
query_table_node(project_name, table_name)
# → 返回 node_id

# 必须执行 Step 2: 获取代码
query_table_node_code(node_id)
# → 返回 SQL 代码
```

**如果 query_table_node 或 query_table_node_code 未被调用，则 Step 8 无法执行，最终输出将缺少公共层 SQL。**

重点关注：
- 目标指标字段是如何从上游表计算得到的
- 是否有特殊的过滤条件或聚合方式
- 字段引用的上游表别名与实际表名的映射关系（如 `t2` 实际是 `txcs_cdm.dws_xxx`）

### Step 8: 构建公共层计算 SQL（核心步骤）

这是本 skill 最重要的输出环节。目标是从 ADS 产出代码中提取目标字段的计算逻辑，改写为直接基于 DWS/DWD 的可运行 SQL。

#### 8.1 定位目标字段在 ADS 代码中的计算逻辑

在 ADS 产出代码中找到目标字段的 SELECT 表达式：
- 直接字段引用（如 `t2.pay_amt AS pay_ord_amt`）
- 聚合表达式（如 `COUNT(DISTINCT CASE WHEN t2.is_ad = 1 THEN t2.visitor_id END) AS pay_byr_cnt_ad`）
- CASE WHEN 条件计算
- 窗口函数

同时记录：
- 该字段引用了哪些上游表的哪些字段
- 上游表的别名与真实表名映射（从 FROM/JOIN 子句获取）
- 相关的 WHERE 过滤条件
- 相关的 GROUP BY 粒度

#### 8.2 识别可直接使用的公共层表

从 Step 6 的血缘结果和 Step 7 的代码分析中确认：
- 哪些上游表属于 DWS/DWD/DIM 层（项目空间为 `txcs_cdm`）
- 目标字段的计算是否可以完全用公共层表表达
- 是否需要多张公共层表 JOIN

#### 8.3 改写 SQL

将 ADS 代码中与目标字段相关的逻辑提取出来，改写为基于公共层的独立 SQL：

**改写规则**：
1. **替换表名**：将 ADS 代码中的表别名替换为完整的公共层表名（带项目空间前缀 `txcs_cdm.`）
2. **保留计算表达式**：聚合函数、CASE WHEN、数学运算原样保留
3. **保留过滤条件**：ADS 代码中与目标字段相关的 WHERE 条件必须保留（如 `channel_name = '公域'`、`is_ad = 1`）
4. **保留 JOIN 逻辑**：如果目标字段计算涉及多表 JOIN，保留 JOIN 条件
5. **保留 GROUP BY**：保留原始粒度的 GROUP BY 字段
6. **添加分区条件**：所有表的分区条件统一使用 `ds = '${bizdate}'`
7. **添加注释**：每个字段和表都添加注释说明来源和含义

**改写模板**：
```sql
-- {指标中文名}：基于公共层（DWS/DWD）直接计算
-- 口径说明: {一句话说明该指标的统计口径}
-- 来源 ADS: {原始 ADS 表名}（仅供参考，SQL 不引用 ADS）
SELECT
    ds,
    {维度字段（如需要）},
    -- {指标中文名}
    {从 ADS 代码提取的计算表达式，表别名替换为公共层表名} AS {指标字段名}
FROM txcs_cdm.{dws/dwd 表名} t1
{如有 JOIN}
LEFT JOIN txcs_cdm.{另一张公共层表} t2
    ON t1.{join_key} = t2.{join_key}
    AND t2.ds = '${bizdate}'
WHERE t1.ds = '${bizdate}'
  AND {从 ADS 代码保留的业务过滤条件}
GROUP BY ds {, 维度字段}
;
```

#### 8.4 处理特殊情况

**情况 A：ADS 字段直接透传自公共层**
- 如 `t1.pay_amt AS pay_ord_amt`，且 `t1` 是 DWS 表
- 直接写 `SELECT pay_amt FROM txcs_cdm.dws_xxx WHERE ds = '${bizdate}'`

**情况 B：ADS 有二次聚合**
- 如 ADS 先从 DWS 取明细再做聚合
- 公共层 SQL 需要包含完整的聚合逻辑

**情况 C：ADS 引用了其他 ADS 表（非公共层）**
- 需要递归追溯，直到找到公共层表
- 如果链路过长（超过 3 层 ADS 嵌套），告知用户并给出已追溯到的最深公共层 SQL

**情况 D：无法完全用公共层表达**
- 如 ADS 中有自定义 UDF、临时表逻辑等
- 给出最接近的公共层 SQL，并用注释标注无法自动改写的部分
- 明确说明：`-- TODO: 以下部分需要人工确认/补充`

#### 8.5 扩展指标的 SQL 合并

对于扩展指标（extend_expr 如 `field_a / field_b`）：

**基础字段来自同一张 DWS 表**：合并为一条 SQL
```sql
SELECT
    ds,
    COUNT(DISTINCT CASE WHEN is_ad = 1 THEN visitor_id END) AS field_a,  -- 广告成交UV
    COUNT(DISTINCT visitor_id) AS field_b,  -- 广告浏览UV
    -- 最终指标: field_a / field_b（在应用层计算）
    COUNT(DISTINCT CASE WHEN is_ad = 1 THEN visitor_id END) * 1.0
      / NULLIF(COUNT(DISTINCT visitor_id), 0) AS final_rate
FROM txcs_cdm.dws_xxx
WHERE ds = '${bizdate}'
GROUP BY ds
;
```

**基础字段来自不同 DWS 表**：分别给出 SQL 并附组合说明
```sql
-- SQL 1: field_a（广告成交UV）
SELECT ... FROM txcs_cdm.dws_table_a WHERE ...;

-- SQL 2: field_b（广告浏览UV）
SELECT ... FROM txcs_cdm.dws_table_b WHERE ...;

-- 最终组合: 公域广告访购率 = SQL1.field_a / SQL2.field_b
```

### Step 9: 结构化输出

按用户角色和输出格式模板展示：

**业务含义**（所有用户）：
- 一句话概括指标的业务含义
- 说明统计口径（如"近30天支付金额，不含退款"）

**血缘链路**（所有用户，技术用户展开更多细节）：
- 完整的 FBI → ADS → DWS → DWD 链路树

**公共层计算 SQL**（所有用户）：
- 基于 DWD/DWS 层的稳定计算代码
- 标注用到的公共表和字段

**指标稳定性评估**：
- 引用的是公共层还是应用层
- 是否有稳定的公共层口径可直接复用

---

## 指标复制迁移流程

当用户想将一个看板的指标复用到另一个看板时执行此流程。

### Step 1: 解析源指标

完整追溯源指标的计算逻辑：
- 数据集 SQL
- 引用的 ADS 表和字段
- 过滤条件和聚合方式
- 上游依赖链路
- 公共层计算 SQL

### Step 2: 分析目标看板

查询目标看板当前使用的数据集：
- 已有的 ADS 表引用
- 已有的维度和指标

### Step 3: 兼容性评估

判断能否直接添加：
- 目标数据集是否已引用了相同的 ADS 表
- 维度粒度是否兼容
- 是否需要新增 JOIN 或子查询

### Step 4: 生成方案

根据评估结果输出：
- 若兼容：给出 SQL 修改建议（添加字段/修改 SELECT）
- 若不兼容：给出基于公共层的独立计算 SQL 方案
