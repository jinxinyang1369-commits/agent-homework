# 口径答疑案例

## 案例 1：普通指标口径查询

**用户输入**：
> 918876 看板"成交概况"模块的成交金额是怎么算的？

**分析链路**：
1. 查询元数据 → report_id=918876, widget_name 包含"成交概况"
2. 匹配指标 → indicator="成交金额:pay_ord_amt", indicator_type='normal'
3. 获取 sql_code → 数据集 33564102 底层为 `txcs_ads.ads_tmcs_360_trd_overall_d_v2`
4. 追溯血缘 → ADS 表上游包含 DWS 表
5. 获取 ADS 产出代码 → 查看 pay_ord_amt 字段 COMMENT："支付金额"
6. **从 ADS 代码中提取 pay_ord_amt 的计算逻辑，改写为公共层 SQL**

**输出示例**：

```
## 指标口径说明

### 业务含义
成交金额统计的是指定日期的支付金额（标准口径），包含所有业态的支付订单金额。

### 计算公式
成交金额 = SUM(pay_ord_amt)，从 DWS 交易汇总表直接取值

### 血缘链路
指标: 成交金额（数据集字段: pay_ord_amt）
报表: 918876 > 成交概况
数据集: 33564102
指标类型: normal

FBI 数据集 (dataset_id: 33564102)
  └── SQL: SELECT pay_ord_amt FROM txcs_ads.ads_tmcs_360_trd_overall_d_v2
      └── ADS: txcs_ads.ads_tmcs_360_trd_overall_d_v2
          ├── 字段: pay_ord_amt — "支付金额"
          └── 上游: txcs_cdm.dws_trd_xxx_1d

### 公共层计算 SQL（核心输出）

​```sql
-- 成交金额：基于 DWS 公共层直接计算
-- 来源: txcs_cdm.dws_trd_xxx_1d
-- 口径: 指定日期的支付订单金额合计
SELECT
    ds,
    -- 成交金额（支付金额）
    SUM(pay_ord_amt) AS pay_ord_amt
FROM txcs_cdm.dws_trd_xxx_1d
WHERE ds = '${bizdate}'
GROUP BY ds
;
​```

### 指标稳定性评估
该指标直接基于 DWS 公共层交易汇总表，口径稳定，可直接复用到其他看板。
```

---

## 案例 2：扩展指标查询（基础字段来自同一表）

**用户输入**：
> 店播矩阵流量概览看板，onepage 模块，公域广告访购率的口径是什么？

**分析链路**：
1. 查询元数据 → 匹配 pro_leaf_menu="店播矩阵流量概览", widget_name="onepage"
2. 匹配指标 → indicator="公域广告访购率:xxx"
3. 发现 indicator_type='extend', extend_expr='pay_byr_cnt_ad / uv_ad'
4. 解析 extend_expr → 涉及两个基础字段: pay_byr_cnt_ad, uv_ad
5. 分别查找这两个基础字段 → 均为 normal 类型
6. 获取数据集 SQL → 底层为 `txcs_ads.ads_tmcs_ctlive_db_matrix_lg_onepage_1d`
7. 获取 ADS 产出代码 → 提取两个字段的计算逻辑
8. **从 ADS 代码中提取 pay_byr_cnt_ad 和 uv_ad 的 SELECT 表达式，发现都来自相同的 DWS 表，合并构建公共层 SQL**

**输出示例**：

```
## 指标口径说明

### 业务含义
公域广告访购率 = 通过公域广告渠道进入直播间并产生成交的用户数 / 通过公域广告渠道浏览直播间的用户数，
反映公域广告流量的购买转化效率。

### 计算公式
公域广告访购率 = 公域广告成交UV(pay_byr_cnt_ad) / 公域广告浏览UV(uv_ad)
（扩展指标，由 FBI 页面配置的表达式计算）

### 血缘链路
指标: 公域广告访购率
报表: 店播矩阵流量概览 > onepage
指标类型: extend
扩展表达式: pay_byr_cnt_ad / uv_ad

基础指标 1: 公域广告成交UV (pay_byr_cnt_ad)
  └── ADS: txcs_ads.ads_tmcs_ctlive_db_matrix_lg_onepage_1d
      ├── 字段: pay_byr_cnt_ad — "广告成交用户数"
      └── 上游:
          └── DWS: txcs_cdm.dws_tb_log_ctlive_vst_chl_leadpay_1d_v25_adex_35_9100_view
              └── 字段: is_ad（是否广告）, visitor_id（访客ID）

基础指标 2: 公域广告浏览UV (uv_ad)
  └── ADS: txcs_ads.ads_tmcs_ctlive_db_matrix_lg_onepage_1d
      ├── 字段: uv_ad — "广告浏览uv"
      └── 上游:
          └── DWS: txcs_cdm.dws_tb_log_ctlive_vst_chl_pv_1d_v26_adex_35_9100_view
              └── 字段: is_ad（是否广告）, visitor_id（访客ID）

### 公共层计算 SQL（核心输出）

基础字段来自不同 DWS 表，分别给出 SQL 后组合计算：

​```sql
-- SQL 1: 公域广告成交UV (pay_byr_cnt_ad)
-- 来源: txcs_cdm.dws_tb_log_ctlive_vst_chl_leadpay_1d_v25_adex_35_9100_view
-- 口径: 公域渠道下，广告标记为1的去重访客数（成交维度）
SELECT
    ds,
    -- 公域广告成交UV
    COUNT(DISTINCT CASE WHEN is_ad = 1 THEN visitor_id END) AS pay_byr_cnt_ad
FROM txcs_cdm.dws_tb_log_ctlive_vst_chl_leadpay_1d_v25_adex_35_9100_view
WHERE ds = '${bizdate}'
  AND channel_name = '公域'
GROUP BY ds
;

-- SQL 2: 公域广告浏览UV (uv_ad)
-- 来源: txcs_cdm.dws_tb_log_ctlive_vst_chl_pv_1d_v26_adex_35_9100_view
-- 口径: 公域渠道下，广告标记为1的去重访客数（浏览维度）
SELECT
    ds,
    -- 公域广告浏览UV
    COUNT(DISTINCT CASE WHEN is_ad = 1 THEN visitor_id END) AS uv_ad
FROM txcs_cdm.dws_tb_log_ctlive_vst_chl_pv_1d_v26_adex_35_9100_view
WHERE ds = '${bizdate}'
  AND channel_name = '公域'
GROUP BY ds
;

-- 最终组合: 公域广告访购率 = pay_byr_cnt_ad / uv_ad
-- 可在应用层通过以下方式组合：
SELECT
    t1.ds,
    t1.pay_byr_cnt_ad,
    t2.uv_ad,
    t1.pay_byr_cnt_ad * 1.0 / NULLIF(t2.uv_ad, 0) AS ad_purchase_rate
FROM (
    -- SQL 1
    SELECT ds,
           COUNT(DISTINCT CASE WHEN is_ad = 1 THEN visitor_id END) AS pay_byr_cnt_ad
    FROM txcs_cdm.dws_tb_log_ctlive_vst_chl_leadpay_1d_v25_adex_35_9100_view
    WHERE ds = '${bizdate}' AND channel_name = '公域'
    GROUP BY ds
) t1
JOIN (
    -- SQL 2
    SELECT ds,
           COUNT(DISTINCT CASE WHEN is_ad = 1 THEN visitor_id END) AS uv_ad
    FROM txcs_cdm.dws_tb_log_ctlive_vst_chl_pv_1d_v26_adex_35_9100_view
    WHERE ds = '${bizdate}' AND channel_name = '公域'
    GROUP BY ds
) t2
ON t1.ds = t2.ds
;
​```

### 指标稳定性评估
两个基础指标分别基于 DWS 公共层浏览和成交表，口径稳定。
可直接使用上述 SQL 迁移到其他看板的数据集中。
```

---

## 案例 3：复合数据集指标查询

**用户输入**：
> 广告投放概览看板，流量趋势模块，点击pv 是怎么算的？

**分析链路**：
1. 查询元数据 → 匹配报表和组件
2. 匹配指标 → indicator="点击pv:click_pv", indicator_type='normal'
3. 检查 dataset_type → 发现 `dataset_type = 'composite'`，是复合数据集
4. 解析 sql_code → 发现别名映射关系：
   ```
   create table cur from 46111006;                                    -- cur → 子数据集 46111006（当期）
   create table monCom from 46111006 where statDate = '$lastDate';    -- monCom → 同一子数据集（上月）
   select cur.点击pv as 点击pv, safe_div(cur.点击pv, monCom.点击pv) - 1 as 点击pv_月环比
   from cur left join monCom on ...
   ```
5. 定位目标字段 → `cur.点击pv` → 别名 `cur` → 子数据集 ID `46111006`
6. 从 sub_datasets_json 获取子数据集 46111006 的 SQL 代码 → 底层为 `txcs_ads.ads_tmcs_ad_traffic_detail_1d`
7. 以子数据集 SQL 作为分析对象 → 追溯血缘 → 获取 ADS 产出代码
8. **从 ADS 代码中提取 click_pv 的计算逻辑，改写为公共层 SQL**

**输出示例**：

```
## 指标口径说明

### 业务含义
点击pv 统计的是广告投放场景下，用户点击广告的总次数（PV 口径，不去重）。

### 计算公式
点击pv = SUM(click_pv)，从 DWS 广告效果汇总表直接取值

### 血缘链路
指标: 点击pv（数据集字段: click_pv）
报表: 广告投放概览 > 流量趋势
数据集: {composite_dataset_id}（复合数据集）
  └── 子数据集: 46111006
指标类型: normal

FBI 复合数据集
  └── create table cur from 46111006
      └── 子数据集 46111006
          └── SQL: SELECT click_pv FROM txcs_ads.ads_tmcs_ad_traffic_detail_1d
              └── ADS: txcs_ads.ads_tmcs_ad_traffic_detail_1d
                  ├── 字段: click_pv — "广告点击PV"
                  └── 上游: txcs_cdm.dws_mkt_ad_effect_1d

> 注：复合数据集中还包含月环比计算（`safe_div(cur.点击pv, monCom.点击pv) - 1`），
> 这是 FBI 数据集层面的行为，公共层 SQL 只输出单期基础指标值。

### 公共层计算 SQL（核心输出）

​```sql
-- 点击pv：基于 DWS 公共层直接计算
-- 来源: txcs_cdm.dws_mkt_ad_effect_1d
-- 口径: 指定日期的广告点击PV合计
SELECT
    ds,
    -- 广告点击PV
    SUM(click_pv) AS click_pv
FROM txcs_cdm.dws_mkt_ad_effect_1d
WHERE ds = '${bizdate}'
GROUP BY ds
;
​```

> 注：月环比等衍生指标在 FBI 复合数据集层面通过 `safe_div(当期值, 上期值) - 1` 计算，
> 如需在公共层实现，可将上述 SQL 的 ds 条件分别替换为当期和上期日期后做除法。

### 指标稳定性评估
基础指标 click_pv 直接基于 DWS 广告效果汇总表，口径稳定。
月环比计算依赖 FBI 复合数据集配置，属于展示层逻辑。
```

---

## 案例 4：面向不同角色的输出差异

### 业务运营提问
> "成交件数是什么意思？"

**输出重点**：
- 业务含义用通俗语言解释
- 说明统计口径（如"下单并支付的订单数，不含退款"）
- 公共层 SQL 仍然输出（简化注释）
- 技术细节可简化

### 数据开发提问
> "成交件数的血缘链路是什么？我要迁移到新看板"

**输出重点**：
- 完整血缘链路（每层表名、字段名、COMMENT）
- **完整的公共层 SQL 代码**（这是数据开发最需要的）
- 依赖的表和字段清单
- SQL 中包含详细注释标注口径和来源

---

## 输出格式模板

### 血缘链路

```
指标: {指标名}
报表: {报表名} > {组件名}
数据集: {dataset_id}
指标类型: {normal / extend}

FBI 数据集 (dataset_id: xxx)
  └── SQL: SELECT ... FROM {ads_table}
      └── ADS: {project}.{ads_table}
          ├── 字段: {字段名} — {COMMENT}
          ├── 产出代码: ...
          └── 上游:
              ├── DWS: {project}.{dws_table}
              │   └── 字段: {字段名} — {COMMENT}
              └── DWD: {project}.{dwd_table}
                  └── 字段: {字段名} — {COMMENT}
```
