---
name: fbi-ops-indicator-qa
description: FBI看板指标口径答疑。追溯指标血缘并输出基于DWS/DWD公共层的完整可运行SQL代码。必须获取ADS产出代码，从中提取目标字段逻辑，改写为公共层SQL。当用户问"这个指标怎么算的"、"口径是什么"、"血缘追溯"、"指标含义"、"计算逻辑"等问题时使用。
---

# FBI 指标口径答疑

本 skill 的**首要目标**是输出基于公共层（DWS/DWD）的完整可运行 SQL 代码，让数据研发可以直接复制使用。血缘链路和业务含义是辅助信息。

## ⚠️ 唯一元数据表（必须使用，禁止猜测其他表名）

FBI 看板的所有元数据（报表、组件、指标、数据集、SQL 代码等）**全部**存储在这张表中，已同步到湖表以提升查询效率：

| 查询方式 | 表名 | 最新分区写法 | MCP 工具 | 优先级 |
|---------|------|------------|----------|-------|
| **StarRocks（优先）** | `mc_alake.s_fbi_catalog_oneday` | `(SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)` | `execute_starrocks_query` | ⭐ 首选 |
| **ODPS（兜底）** | `txcs_ods.s_fbi_catalog_oneday` | `MAX_PT('txcs_ods.s_fbi_catalog_oneday')` | `execute_query_sql` | 当 StarRocks 出错/超时时 |

- **优先使用 StarRocks 查询**：调用 `execute_starrocks_query`，表名 `mc_alake.s_fbi_catalog_oneday`，最新分区用 `ds = (SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)`
- **StarRocks 查询失败或超时时**：回退到 ODPS 查询，调用 `execute_query_sql`，表名 `txcs_ods.s_fbi_catalog_oneday`，最新分区用 `ds = MAX_PT('txcs_ods.s_fbi_catalog_oneday')`
- **禁止**使用任何其他表名查询 FBI 元数据（如 `pro_report_indicator`、`fbi_dev.xxx` 等都是不存在的表）

## 报表识别

### 情况 A：用户提供了 FBI URL

从 URL 中提取 `pageId` 参数，直接作为 `report_id`：

```
URL 示例：https://xxx.alibaba-inc.com/fbi/pro/6886/view.htm?menuId=2b6e08hkm0g&pageId=1667637
提取：pageId=1667637 → report_id='1667637'
```

### 情况 B：用户给出报表名称（无 URL）

匹配优先级：
1. `pro_leaf_menu LIKE '%{报表名}%'` — 叶子菜单（首选，最接近用户认知）
2. `report_name LIKE '%{报表名}%'` — 报表定义名称（兜底）

若用户提到了产品线/站点（如"猫超"），用 `pro_lv1_menu` 缩小搜索范围。

## ⚠️ 必须执行的操作（不可跳过）

以下操作是本 skill 的**硬性要求**，跳过任何一步都会导致输出不合格：

1. **必须获取 ADS 产出代码**：
   ```
   # 两步操作：先获取节点 ID，再获取代码
   query_table_node(project_name="txcs_ads", table_name="ads_tmcs_xxx")
   → 返回 node_id

   query_table_node_code(node_id=返回的node_id)
   → 返回完整 SQL 代码
   ```
2. **必须从 ADS 产出代码中定位目标字段的 SELECT 表达式**：在返回的 SQL 代码中找到目标字段的计算逻辑（聚合函数、CASE WHEN、JOIN 等），以及该字段引用了哪些上游表
3. **必须将 ADS 代码改写为公共层 SQL**：用代码中出现的 DWS/DWD 表名（txcs_cdm.dws_xxx / txcs_cdm.dwd_xxx）替换 ADS 引用，保留计算逻辑、过滤条件、GROUP BY，生成一段完整的可运行 SQL
4. **必须在最终输出中包含完整的 SQL 代码块**：用 ```sql ... ``` 包裹，包含真实的表名、字段名、WHERE 条件

> **仅输出血缘关系和文字说明而不输出公共层 SQL 代码 = 任务未完成。**
> **追溯到上游 DWS/DWD 表名和字段名后就停下 = 任务未完成。必须继续获取 ADS 产出代码并构建 SQL。**

## 输出前检查清单

在生成最终输出之前，逐项检查：

- [ ] 是否已获取 ADS 表的产出代码？
- [ ] 是否已在 ADS 产出代码中找到了目标字段的 SELECT 表达式？
- [ ] 是否已识别出目标字段引用的 DWS/DWD 公共层表？
- [ ] 是否已将 ADS 逻辑改写为基于公共层的 SQL？
- [ ] 最终输出中是否包含了完整的 SQL 代码块（不是伪代码、不是占位符）？

**如果有任何一项为否，请返回执行对应步骤，不要直接输出。**

## 快速工作流

```
Step 1~2: 报表识别 + 查询 FBI 元数据（同时获取 dataset_type）
  ↓
Step 3: 判断指标类型
  ├─ normal → 直接从 sql_code 解析
  └─ extend → 解析 extend_expr → 拆解基础指标 → 各自追溯
  ↓
Step 4: 获取数据集 SQL
  ├─ dataset_type = 'simple' → 直接使用 sql_code
  └─ dataset_type = 'composite' → ⚠️ 复合数据集！
       ├─ 先解析 sql_code 中 `create table xxx from {子数据集ID}` 的映射关系
       ├─ 找到目标指标字段引用了哪个别名（如 cur.点击pv → cur → 子数据集 46111006）
       └─ 从 sub_datasets_json 获取该子数据集的 SQL 代码，以此作为实际的数据集 SQL 继续分析
  ↓
Step 5: 解析 SQL，识别引用的表
  ├─ 引用 ODPS 表（txcs_ads.ads_xxx）→ 直接用 query_table_node 查节点
  └─ 引用湖表（mc_alake.xxx）→ 去掉 mc_alake. 前缀，找同名 ODPS 表的节点代码
  ↓
Step 6: 逐层追溯血缘（ADS → DWS → DWD）
  ↓
  ⚠️ 不要在这里停下！血缘只是中间结果，不是最终输出。继续执行 ↓
  ↓
Step 7: 【必须】获取 ADS 表的产出代码（query_table_node + query_table_node_code）
  ↓
Step 8: 【必须】从 ADS 产出代码中提取目标字段的计算逻辑，改写为基于 DWS/DWD 的公共层 SQL
  ↓
Step 9: 结构化输出（业务含义 + 计算公式 + 血缘链路 + ★公共层 SQL★ + 稳定性评估）
```

详细流程见 [references/qa_workflow.md](references/qa_workflow.md)

## 公共层 SQL 构建方法（关键）

这是本 skill 的**核心差异化输出**。血缘链路和业务含义只是辅助信息，**可运行的公共层 SQL** 才是数据研发人员最需要的交付物。

### 构建流程

1. **获取 ADS 产出代码**：通过 `query_table_node` + `query_table_node_code` 获取 ADS 表的 ETL SQL
2. **定位目标字段逻辑**：在 ADS 产出代码中找到目标指标字段的 SELECT 表达式（包括聚合函数、CASE WHEN、JOIN 条件等）
3. **识别上游公共层表**：通过血缘或代码中的 FROM/JOIN 识别该字段依赖的 DWS/DWD 表
4. **提取并改写 SQL**：将 ADS 代码中与目标字段相关的部分提取出来，改写为直接基于 DWS/DWD 的 SELECT 查询
5. **补全过滤和分组条件**：保留原 SQL 中的 WHERE 过滤条件（尤其是维度筛选、channel_name 等业务条件），保留 GROUP BY 粒度
6. **添加分区条件**：使用 `ds = '${bizdate}'` 作为分区条件（占位符形式，便于用户替换）

### 构建原则

- **只引用公共层表**：SQL 中只能出现 DWS/DWD/DIM 层的表（txcs_cdm 项目空间），不能引用 ADS 层
- **保持语义等价**：改写后的 SQL 计算结果必须与 ADS 字段语义一致
- **包含完整上下文**：JOIN 条件、WHERE 过滤、GROUP BY 粒度缺一不可
- **可直接运行**：SQL 应该是完整的、可直接在 ODPS 中执行的（分区用 `'${bizdate}'` 占位）
- **标注来源映射**：用 SQL 注释标注每个字段的来源表和含义
- **严格保留 JOIN 类型**：ADS 产出代码中的维表 JOIN 多为 LEFT OUTER JOIN（仅挂维度属性，不过滤主表记录）。改写公共层 SQL 时，**禁止将 LEFT JOIN 改为 INNER JOIN**——这会引入多余过滤条件。对于「整体/ALL」级别的聚合，未匹配维表的记录也应被统计在内
- **验证聚合方式**：UV 类指标在 ADS 层可能从 visitor 粒度直接 GROUPING SETS 聚合（`COUNT(DISTINCT visitor_id)` 全局去重），而非 SUM(商品粒度UV)。两种结果不同（全局去重 ≤ 商品粒度求和），**必须查看 ADS 产出代码的实际聚合逻辑**

### 构建示例

假设 ADS 表 `ads_tmcs_xxx_1d` 的产出代码中，`pay_byr_cnt_ad` 字段的逻辑为：
```sql
COUNT(DISTINCT CASE WHEN t2.is_ad = 1 THEN t2.visitor_id END) AS pay_byr_cnt_ad
-- 其中 t2 来自 txcs_cdm.dws_xxx_leadpay_1d
```

则构建的公共层 SQL 为：
```sql
-- 公域广告成交UV：基于 DWS 公共层直接计算
-- 来源表: txcs_cdm.dws_xxx_leadpay_1d
SELECT
    ds,
    -- 公域广告成交UV
    COUNT(DISTINCT CASE WHEN is_ad = 1 THEN visitor_id END) AS pay_byr_cnt_ad
FROM txcs_cdm.dws_xxx_leadpay_1d
WHERE ds = '${bizdate}'
  AND channel_name = '公域'  -- 保留业务过滤条件
GROUP BY ds
;
```

### 扩展指标的 SQL 构建

对于扩展指标（extend），需要：
1. 将每个基础字段各自构建为公共层 SQL（可能来自不同的 DWS 表）
2. 如果基础字段来自同一张表，合并为一条 SQL
3. 如果基础字段来自不同的表，分别给出 SQL 并附上最终的组合计算表达式
4. 在最终输出中明确标注 `最终指标 = extend_expr`

## 扩展指标处理

FBI 支持在页面直接配置扩展字段，由数据集 SQL 中的基础字段加减乘除得到，**不会写在 sql_code 里**。

### 识别方式

查询元数据时检查 `indicator_type` 字段：
- `'normal'` → 标准流程，直接分析 sql_code
- `'extend'` → 扩展指标流程：

### 扩展指标分析步骤

1. 获取 `extend_expr`（如 `field_a / field_b * 100`）
2. 解析表达式中引用的各个基础字段名
3. 在同 dataset_id 的记录中查找每个基础字段（它们是 normal 类型的指标）
4. 对每个基础字段走标准血缘追溯流程
5. 输出时说明：**最终指标 = extend_expr(基础指标A, 基础指标B, ...)**，并展示各基础指标的独立血缘链路

> 若 `extend_expr` 为空但 `indicator_type='extend'`，退化为普通指标处理并提示用户。

## 复合数据集处理

FBI 支持复合数据集（`dataset_type = 'composite'`），由多个子数据集组合而成。

### 识别方式

查询元数据时同时获取 `dataset_type` 字段：
- `'simple'`（或空）→ 普通数据集，sql_code 直接包含 SQL 逻辑
- `'composite'` → 复合数据集，sql_code 通过 `create table xxx from {子数据集ID}` 引用子数据集

### 复合数据集分析步骤

1. **解析别名映射**：从 sql_code 中提取所有 `create table {别名} from {子数据集ID}` 的映射关系
2. **定位目标字段的来源别名**：在 SELECT 中找到目标指标字段引用了哪个别名（如 `cur.点击pv` → 别名 `cur`）
3. **确定子数据集 ID**：通过别名映射找到对应的子数据集 ID（如 `cur` → `46111006`）
4. **获取子数据集 SQL**：从 `sub_datasets_json` 中查询该子数据集的 `sub_dataset_sql_code`，使用逐索引查询法（简单高效，复合数据集最多嵌套三四个子数据集）：
   ```sql
   -- StarRocks（优先）：先查 $[0]，如果 sub_dataset_id 不匹配，再查 $[1]、$[2]...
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
   -- 若未命中，将 $[0] 改为 $[1] 再查，最多查 3~4 次
   -- 若 StarRocks 出错/超时，回退 ODPS：表名改 txcs_ods.s_fbi_catalog_oneday，分区改 MAX_PT(...)
   ```
5. **以子数据集 SQL 作为实际的数据集 SQL**：后续分析对象从复合数据集的 sql_code 切换为子数据集的 SQL
6. **复合数据集层面的额外计算**（如环比 `safe_div(cur.xx, monCom.xx) - 1`）在最终输出中说明

> **注意**：复合数据集中的别名可能指向同一个子数据集（不同时间筛选），环比/同比计算是 FBI 数据集层面的行为，公共层 SQL 只需提供单期基础指标值的计算逻辑。

## 输出格式

```
## 指标口径说明

### 业务含义
{通俗语言解释指标的业务含义，说明统计口径}

### 计算公式
{指标 = 字段A / 字段B 等，说明指标的计算表达式}

### 血缘链路
指标: {看板显示名}（数据集字段: {数据集字段名}）
报表: {报表名} > {组件名}
数据集: {dataset_id}
指标类型: {normal / extend}

FBI 数据集 (dataset_id: xxx)
  └── SQL: SELECT {字段} FROM {ads_table}
      └── ADS: {project}.{ads_table}
          ├── 字段: {字段名} — {COMMENT}
          └── 上游:
              ├── DWS: {project}.{dws_table}
              │   └── 字段: {字段名} — {COMMENT}
              └── DWD: {project}.{dwd_table}

### 公共层计算 SQL（核心输出）
​```sql
-- {指标名}：基于公共层计算
-- 来源: {公共层表名}
-- 口径: {口径说明}
SELECT
    ds,
    {完整的指标计算表达式，含聚合函数、CASE WHEN 等}
FROM {txcs_cdm.dws_xxx / txcs_cdm.dwd_xxx}
WHERE ds = '${bizdate}'
  AND {业务过滤条件}
GROUP BY {分组粒度}
;
​```

### 指标稳定性评估
{说明该指标引用的是公共层还是应用层，稳定性如何}
```

## 注意事项

1. **先查元数据再追血缘**: 始终先通过 FBI 元数据表确认指标和数据集的对应关系
2. **指标匹配优先级**: 用户输入 → 冒号前的看板显示名 → 冒号后的数据集字段名 → 模糊兜底
3. **血缘深度控制**: 默认 3 层，最多 5 层，超过需提醒用户确认
4. **并行调用**: 多个表的血缘查询可以并行执行
5. **SQL 解析**: 使用推理能力解析 SQL 中引用的表名（FROM/JOIN），不依赖正则
6. **分区感知**: 查询元数据表时 StarRocks 用 `(SELECT MAX(ds) FROM mc_alake.s_fbi_catalog_oneday)` 获取最新分区；ODPS 兜底时用 `MAX_PT('txcs_ods.s_fbi_catalog_oneday')`
7. **字段口径验证**: 不要假设同名字段口径相同，必须通过 `query_table_structure` 查看字段 COMMENT
8. **sql_code 为唯一 SQL 来源**: 无 browser-use 可用，若 sql_code 为空则从同 dataset_id 其他记录查找
9. **湖表追溯**：数据集 SQL 引用湖表（`mc_alake.xxx`）时，去掉前缀找同名 ODPS 表，用 `query_table_node` + `query_table_node_code` 获取产出代码
10. **LEFT JOIN 不是过滤**：ADS 产出代码中维表 LEFT JOIN 仅挂维度属性，改写公共层 SQL 时不能改成 INNER JOIN

## 参考文档

- 详细工作流程: [references/qa_workflow.md](references/qa_workflow.md)
- 口径答疑案例: [examples/qa_examples.md](examples/qa_examples.md)
- 元数据表结构: [references/metadata_schema.md](references/metadata_schema.md)
- MCP 工具指南: [references/mcp_tools.md](references/mcp_tools.md)
- SQL 查询模板: [references/sql_templates.md](references/sql_templates.md)
