"""D0 「拥挤与派发读数」行(DEC-218 D0 · 2026-09-04)—— **机器摆读数,不打分,不判段**.

## 它答什么

决策立场 = 主力周期段(`cycle_phase`:accumulate / early_markup / distribute / unknown)。
段是 **LLM 判断**(段位只在票级:庭每票 / 持仓法庭每仓各答一格 + 依据 ≥2 条读数 · 方向答它和市场线的关系 · DEC-313);
本模块只负责把那「≥2 条读数」的**原料**逐票拼成一行,印在方向内点火榜、F0 行、持仓页、方向页。

读数清单照 DEC-218 D0 原文(**全部已在库,不新采**):人气榜位次 · 融资 5 日变动与 60 日分位 ·
连板高度与炸板 · 龙虎榜游资出口席位 · 主力(超大+大)5 日净额与派发天数 · 股东户数趋势 ·
获利盘 / 筹码宽度 / 缩量箱体 · 卖方研报 30 日密度突变 · 调研热度突变 · 距点火天数与 pre5 / pre20。

🔴 **口径与标签的单一真相在 `src.core.reading_calibers`**(A4 · 2026-09-17):F0「兑现线索」的 `筹` 格
直接吃本模块的读数(不再自己取数),点火榜与基因表 import 同一个筹码宽度式 —— 同一个量只算一次、只一个名字。

## 三条纪律(与证据包其余机械面同源)

1. **缺项不印**,不填 0 不填「—」占位:「没被拉过板」与「拉板 0 次」是两件事(0203 迁移 docstring)。
2. **不设阈值、不上色、不给结论**:与 DEC-212 §1.5 边界同款 —— 这里是票级读数 + LLM 判断,
   不是相位机、不是乘数。若将来记分卡显示某几个读数单独就能分段,再议机械面(那时是升档)。
3. **批量取数**(每源一次 `code = ANY`),不逐票查;任一源读失败只丢该源(降级可见 · 日志留 token)。

## 口径要点(踩过的坑写在这里)

- 人气榜走 `hot_rank_daily(market='ths', data_type='热股')`,`ts_code` 带后缀要 `split_part`。
- 🆕 东财人气(DEC-287 F-3 · W2-5)走独立表 `hot_rank_em_daily`(迁移 0307)·**可选源**(表未建整源跳过,见 `_OPTIONAL_SOURCE_TABLES`)·
  与同花顺是两套榜(东财 5574 只 / 同花顺 5000 只)**并排印、不互换不相减**;行只存在于「榜单前 100 ∪ 证据包宇宙」,
  无行 = 未采(不印)而不是榜外;`近N日最好` 数的是有行的采样日。**拥挤读数 · 只进仓位与止损 · 不定段**(DEC-253 · 哲学 7)。
- 融资:`rzye` 最新 vs 5 行前(交易日口径,不是日历日);分位 = 最新余额在 60 行内的 `PERCENT_RANK`。
- 涨停结构走 `limit_list_daily`(iFinD 问财 · DEC-230 D4):`limit_status` U 涨停 / D 跌停 / Z 炸板;
  `limit_times` = 连板数。「炸板」数的是 14 个日历日内 Z 行**日数**,印 `14d炸板N日`
  (点火榜那一格是**当日开板次数**,印 `当日开板N次` —— 两个量,`#576` ①)。
- 主力净额走 `ifind_individual_capital_flow_daily` 的 iFinD 行(DEC-230 D2 起单一来源)
  + iFinD 断供日的东财补位行(DEC-254 · 窗口里有就印「含东财替代N日」),
  5 行内 `超大+大`(`capital_flow.MAIN_NET_INFLOW_SQL`)求和 + 负值天数,印 `主力5d`
  —— 原标签「超大单5d」装的就是这个和,真超大单差 12 倍(`#610` / `#632` 300659)。
- 股东户数:`reading_calibers.holders_trend_sql`(基档 = 间隔 ≥30 天里离 60 天最近的一档),
  印 `户数+11.2%(06-30→08-26·57d)`;户均持股用**同一个基档**。🔴 不用相邻两档单步差(`#585`)。
- 箱体:近 20 日箱宽 ÷ 均价 + `20d额比`(近 20 日日均成交额 ÷ 前 20 日)—— 不是交易所「量比」(`#618`)。
- 游资出口:`hot_money_detail` 近 7 日历日**净卖**且 `trader_stats_weekly.matured_n ≥ 10`(G-2 判据 ·
  锁仓型高溢价好手在卖比匿名席位卖更有信息 · 禁反向读成跟随信号)。
- 研报 / 调研密度:近 30 日 vs 前 30 日两个窗**并排印**(突变是两个数的关系,不是一个数)。
- 距点火 / pre5 / pre20 来自 `src.db.ignition.EntryContext`(调用方已为 F0 批量加载,传进来复用;
  没有就不印那一段)。
"""

from __future__ import annotations

import contextlib
import statistics
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date as date_type
from typing import Any

from src.core.capital_flow import (
    DC_FILL_COUNT_SQL,
    FLOW_READ_VENDORS_SQL,
    MAIN_NET_INFLOW_SQL,
    dc_fill_note,
)
from src.core.logging import get_logger
from src.core.reading_calibers import (
    CHIP_RANGE_PCT_SQL,
    CHIP_READ_LOOKBACK_DAYS,
    LABEL_AMT_RATIO_20D,
    LABEL_MAIN_NET_5D,
    SQL_BOX_20V20,
    blowup_days_label,
    box_readings,
    format_holders_trend,
    holders_trend,
    holders_trend_sql,
)
from src.db.lhb_pg import HM_NON_HOT_SQL, HM_SEAT_SQL, seat_sql

logger = get_logger("fetch")

# ── SQL(每源一次批量 · 全部 `code = ANY(%(codes)s)` + `%(d)s` 两个参数)──────────

_SQL_HOT = """
WITH h AS (
    SELECT split_part(ts_code, '.', 1) AS code, trade_date, hot_rank,
           ROW_NUMBER() OVER (PARTITION BY split_part(ts_code, '.', 1)
                              ORDER BY trade_date DESC) AS rn
    FROM hot_rank_daily
    WHERE market = 'ths' AND data_type = '热股'
      AND split_part(ts_code, '.', 1) = ANY(%(codes)s)
      AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '45 days'
),
best AS (
    SELECT code, MIN(hot_rank) AS best_rank FROM h WHERE rn <= 20 GROUP BY code
)
SELECT h.code, h.trade_date AS hot_date, h.hot_rank, b.best_rank
FROM h LEFT JOIN best b ON b.code = h.code
WHERE h.rn = 1
"""

#: 东财人气(DEC-287 F-3 · W2-5 · 2026-10-14)—— 另一套榜,与上面同花顺并排印;**可选源**:`hot_rank_em_daily`(迁移 0307)未建 ⇒ 整源跳过。
#: 行只存在于「榜单前 100 ∪ 证据包宇宙」,无行 = 未采(不印),**不是**榜外;窗口数的是有行的采样日(上线初期不满 20)。
_SQL_HOT_EM = """
WITH h AS (
    SELECT code, trade_date, hot_rank, endpoint,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM hot_rank_em_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '45 days'
),
best AS (
    SELECT code, MIN(hot_rank) AS best_rank, COUNT(*) AS n,
           COUNT(*) FILTER (WHERE endpoint = 'history_by_symbol') AS hist_n
    FROM h WHERE rn <= 20 GROUP BY code
)
SELECT h.code, h.trade_date AS em_date, h.hot_rank AS em_rank, b.best_rank AS em_best, b.n AS em_n,
       b.hist_n AS em_hist_n
FROM h LEFT JOIN best b ON b.code = h.code
WHERE h.rn = 1
"""

_SQL_MARGIN = """
WITH m AS (
    SELECT code, trade_date, rzye,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM margin_detail_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '120 days'
),
lat AS (SELECT code, trade_date, rzye FROM m WHERE rn = 1),
ago AS (SELECT code, rzye AS rzye5 FROM m WHERE rn = 6),
pr AS (
    SELECT code, rn,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY rzye) AS pr,
           COUNT(*) OVER (PARTITION BY code) AS n
    FROM m WHERE rn <= 60 AND rzye IS NOT NULL
)
SELECT lat.code, lat.trade_date AS margin_date, lat.rzye, ago.rzye5,
       pr.pr AS margin_pctile, pr.n AS margin_n
FROM lat
LEFT JOIN ago ON ago.code = lat.code
LEFT JOIN pr ON pr.code = lat.code AND pr.rn = 1
"""

_SQL_LIMIT = """
WITH l AS (
    SELECT code, trade_date, limit_times, open_times, limit_status,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM limit_list_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(lo14)s
),
agg AS (
    SELECT code,
           COUNT(*) FILTER (WHERE limit_status = 'U') AS up_days14,
           COUNT(*) FILTER (WHERE limit_status = 'Z') AS blowup_days14
    FROM l GROUP BY code
),
lastu AS (
    SELECT DISTINCT ON (code) code, trade_date AS up_date, limit_times
    FROM l WHERE limit_status = 'U' ORDER BY code, trade_date DESC
)
SELECT a.code, a.up_days14, a.blowup_days14, u.up_date, u.limit_times,
       (SELECT limit_status FROM l WHERE l.code = a.code AND l.rn = 1) AS last_status,
       (SELECT trade_date FROM l WHERE l.code = a.code AND l.rn = 1) AS last_date
FROM agg a LEFT JOIN lastu u ON u.code = a.code
"""

# 🔴 2026-10-08(DEC-273 L1):iFinD ∪ tushare 两家派系表叠加 · 剔非游资派系名(境外机构 / 量化 / 机构专用 / 股通)——
#    旧版只读 iFinD 且不剔:境外机构(iFinD 最多的「派系」)与量化基金正是样本最足、最容易过 matured_n≥10 的两个,
#    外资 / 量化净卖会被印成「游资出口」。同一席位同日两家都有只取一行(iFinD 优先 · 席位归一 = `lhb_pg.HM_SEAT_SQL`),
#    再按 (票, 日, 派系) 合成一个事件。名单 / 归一式单一出处 = `lhb_pg`。
# 🔴 2026-11-23(台账 #1250 第三轮 · 主会话定案):派系表**只用来认人**,金额一律取龙虎榜明细里按单一判法算数的那些行
#    (`lhb_pg.counted_lhb_rows` · `_fold_hm_exit`)—— 派系表一席一日一行、没有榜别列,两榜同在的日子它的净额可能是三日累计那一份
#    (000595 @11-16 国泰海通上海江苏路「章盟主」派系表 +1,899 万 · 单日榜实为 −4,062 万 · 方向相反 ⇒ 旧式漏判游资出口)。
#    本 SQL 只返派系表认出的席位行(+ 画像样本数);派系表有、明细没有那一席 ⇒ 不拿派系表金额兜底 · 记缺位印在读数里。
_SQL_HM_EXIT = f"""
WITH h AS (
    SELECT code, trade_date, hm_name, 0 AS pri, {HM_SEAT_SQL} AS seat FROM hot_money_detail
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(lo7)s
    UNION ALL
    SELECT code, trade_date, hm_name, 1 AS pri, {HM_SEAT_SQL} AS seat FROM hot_money_detail_ts
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(lo7)s
), d AS (
    SELECT DISTINCT ON (code, trade_date, seat) code, trade_date, hm_name, seat
    FROM h WHERE hm_name NOT IN ({HM_NON_HOT_SQL})
    ORDER BY code, trade_date, seat, pri
)
SELECT d.code, d.trade_date, d.hm_name, d.seat, ts.matured_n
FROM d
LEFT JOIN LATERAL (
    SELECT t.matured_n FROM trader_stats_weekly t
    WHERE t.hm_name = d.hm_name ORDER BY t.week_start DESC LIMIT 1
) ts ON TRUE
"""
#: 游资出口要求派系画像的成熟样本数 ≥ 此(原 SQL 内的字面 10 · 值不变)
HM_EXIT_MATURED_MIN = 10
#: 龙虎榜明细(给派系表认出的席位取金额 · 起点由读方往前多取覆盖期)
_SQL_HM_EXIT_INST = """
SELECT code, trade_date, exalter, side, buy, sell, net_buy, reason FROM lhb_inst
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(lo)s AND %(d)s
"""

_SQL_BIGNET = f"""
WITH f0 AS (
    SELECT code, trade_date, source_vendor,
           {MAIN_NET_INFLOW_SQL} AS main2,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM ifind_individual_capital_flow_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '30 days'
      AND {FLOW_READ_VENDORS_SQL}
)
SELECT code,
       SUM(main2) AS main_net5,
       COUNT(*) FILTER (WHERE main2 < 0) AS distribute_days5,
       COUNT(*) AS n5,
       {DC_FILL_COUNT_SQL} AS dc_days5,
       MAX(trade_date) AS flow_date
FROM f0
WHERE rn <= 5
GROUP BY code
"""

_SQL_HOLDERS = holders_trend_sql()

# ── B5-3 · 近 5 个交易日涨幅(与 `big_net5` 同窗)——「价升钱走」要的是**这两个数的符号关系**
#    ⚠️ 不能拿 `pre5_pct`:那是**点火前** 5 日,窗口锚在点火日,不是「最近 5 日」。
#    两个名字很像的量,锚不同 ⇒ 背离会算反。
_SQL_RET5 = """
WITH q AS (
    SELECT code, trade_date, close,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_quotes
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '30 days'
)
SELECT n.code,
       CASE WHEN o.close > 0 THEN (n.close / o.close - 1.0) * 100.0 END AS ret5_pct,
       n.trade_date AS ret_date
FROM (SELECT * FROM q WHERE rn = 1) n
JOIN (SELECT * FROM q WHERE rn = 6) o ON o.code = n.code
"""

# ── B5-1 ③ · 前十大流通股东持股变动(`hold_change` 在库、此前**零读方**)
#    正数 = 前十大在增持 ⇒ 吸筹侧证据;负数 = 在减 ⇒ 派发侧
#    ⚠️ 季频(最新报告期),不是日频 —— 印的时候必须带 `end_date`,否则会被当成当日事实
_SQL_TOP10 = """
WITH latest AS (
    SELECT code, max(end_date) AS end_date FROM top10_floatholders_periodic
    WHERE code = ANY(%(codes)s) AND end_date <= to_char(%(d)s::date, 'YYYYMMDD')
    GROUP BY code
)
SELECT t.code, l.end_date,
       sum(t.hold_change)                                        AS top10_chg_shares,
       count(*) FILTER (WHERE t.hold_change > 0)                 AS top10_add_n,
       count(*) FILTER (WHERE t.hold_change < 0)                 AS top10_cut_n,
       sum(t.hold_float_ratio)                                   AS top10_float_pct
FROM top10_floatholders_periodic t
JOIN latest l ON l.code = t.code AND l.end_date = t.end_date
GROUP BY t.code, l.end_date
"""

# ── B5-2 · 大宗折溢价 × 接盘方身份(`block_trade_history` 三列在库、零读方)
#    「机构深折接盘」与「游资溢价接盘」含义相反 ⇒ 折溢价单独看是**读不出方向的**
_SQL_BLOCK = """
SELECT code,
       count(*)                                                        AS block_n30,
       round(avg(premium_rate)::numeric * 100, 2)                      AS block_premium_avg_pct,
       count(*) FILTER (WHERE buyer_dept LIKE '%%机构专用%%')            AS block_inst_buy_n,
       count(*) FILTER (WHERE seller_dept LIKE '%%机构专用%%')           AS block_inst_sell_n,
       max(trade_date)                                                 AS block_last_date
FROM block_trade_history
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(d)s::date - INTERVAL '30 days'
GROUP BY code
"""

# ── B5-2 · 龙虎榜席位身份计数(游资 / 机构 / 未归类 · 两侧分开数)
#    🔴 2026-11-06 口径变更(龙虎榜换 tushare 单写 · 规则 `data.lhb_seat_identity_by_faction`):游资席位**只按两家游资派系表
#      的派系名认**(iFinD `hot_money_detail` ∪ tushare `hot_money_detail_ts` · 按 `seat_sql` 归一席位名对上 · iFinD 优先 ·
#      境外机构 / 量化 / T王 / 机构专用 / 股通专用 不算游资 · 与 `lhb_pg.seat_identity` 同一判序),不再数问财「营业部类型」
#      `dept_type` 非空 —— tushare 行这一列恒空,照旧数换源当天游资席位就归零;而它本来就宽(10-20 ~ 11-06 问财行标「游资营业部」
#      的非股通 / 非机构席位 2,638 行,派系名判游资 762 行)⇒ 新旧行同一判法,「游资买N卖M」整体比 11-06 以前印的小(同一把尺,不是游资变少)。
#    机构仍按席位名字面「机构专用」判;股通不进游资计数(2026-10-30 T8);「未归类」= 认不出派系名的普通营业部(不是机构)。
# rule:data.lhb_seat_identity_by_faction
_SQL_LHB_DEPT = f"""
WITH s AS (
    SELECT i.code, i.trade_date, i.side, i.reason, COALESCE(i.exalter, '') AS exalter,
           {seat_sql("i.exalter")} AS seat
    FROM lhb_inst i
    WHERE i.code = ANY(%(codes)s) AND i.trade_date <= %(d)s
      AND i.trade_date >= %(lo14)s
), hm AS (
    SELECT code, trade_date, hm_name, {HM_SEAT_SQL} AS seat, 0 AS pri FROM hot_money_detail
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(lo14)s
    UNION ALL
    SELECT code, trade_date, hm_name, {HM_SEAT_SQL} AS seat, 1 AS pri FROM hot_money_detail_ts
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(lo14)s
), k AS (
    SELECT s.*, (SELECT h.hm_name FROM hm h
                  WHERE h.code = s.code AND h.trade_date = s.trade_date AND h.seat = s.seat
                  ORDER BY h.pri LIMIT 1) AS hm_name
    FROM s
), t AS (
    SELECT k.*,
           (k.exalter NOT LIKE '%%机构专用%%' AND k.exalter NOT LIKE '%%股通%%'
            AND k.hm_name IS NOT NULL AND k.hm_name NOT IN ({HM_NON_HOT_SQL})) AS is_hot
    FROM k
)
SELECT code, trade_date, side, reason, exalter, hm_name, is_hot FROM t
"""
#: 🔴 2026-11-23(台账 #1250 ①):上面两源改返原始行,计数 / 末日净额在 `_fold_lhb` 里只按**算数的榜**算
#:    (`lhb_pg.counted_lhb_rows` · 同一天的买卖额只算一次)—— 原式同日两榜同在时席位数两遍、三日榜独有那天净额恒空
_RAW_ROW_SOURCES: frozenset[str] = frozenset({"lhbdept", "lhblist"})

_SQL_LHB_LIST = """
SELECT code, trade_date, net_amount, reason
FROM lhb_list
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(lo14)s
"""

#: 筹码(2026-11-06 换源 ·用户11-06 拍板):tushare `chip_cost_tushare_daily` 单写 · 宽 = (95−5)÷50 分位 ·
#:   窗口收在 as_of 前 `CHIP_READ_LOOKBACK_DAYS` 个自然日(那张表 2019 起 900 万行;超窗 ⇒ 该票无筹码读数,如实缺)
_SQL_CHIP = f"""
SELECT DISTINCT ON (code) code, trade_date AS chip_date, winner_rate,
       {CHIP_RANGE_PCT_SQL} * 100.0 AS chip_width_pct
FROM chip_cost_tushare_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(d)s::date - {CHIP_READ_LOOKBACK_DAYS}
ORDER BY code, trade_date DESC
"""

#: 箱体 + 20d额比 —— F0 曾各抄一份同文 SQL(`#618`),现只此一份
_SQL_BOX = SQL_BOX_20V20

_SQL_REPORTS = """
SELECT code,
       COUNT(*) FILTER (WHERE publish_date > %(d)s::date - INTERVAL '30 days') AS n30,
       COUNT(*) FILTER (WHERE publish_date <= %(d)s::date - INTERVAL '30 days') AS n_prev30
FROM research_reports
WHERE code = ANY(%(codes)s) AND publish_date <= %(d)s
  AND publish_date > %(d)s::date - INTERVAL '60 days'
GROUP BY code
"""

_SQL_SURVEY = """
SELECT code,
       COUNT(*) FILTER (WHERE sd > %(d)s::date - INTERVAL '30 days') AS n30,
       COUNT(*) FILTER (WHERE sd <= %(d)s::date - INTERVAL '30 days') AS n_prev30
FROM (
    SELECT code, survey_date AS sd FROM institution_survey
    WHERE code = ANY(%(codes)s) AND survey_date <= %(d)s
      AND survey_date > %(d)s::date - INTERVAL '60 days'
    UNION
    SELECT code, surv_date FROM stk_surv_records
    WHERE code = ANY(%(codes)s) AND surv_date <= %(d)s
      AND surv_date > %(d)s::date - INTERVAL '60 days'
) u GROUP BY code
"""

#: 源名 → SQL(读失败逐源降级 · 日志 token `cycle_readings_source_failed:<源>`)
_SOURCES: tuple[tuple[str, str], ...] = (
    ("hot", _SQL_HOT),
    ("hot_em", _SQL_HOT_EM),  # DEC-287 F-3 · 可选源(表未建整源跳过 · 见 `_OPTIONAL_SOURCE_TABLES`)
    ("margin", _SQL_MARGIN),
    ("limit", _SQL_LIMIT),
    ("hm_exit", _SQL_HM_EXIT),
    ("bignet", _SQL_BIGNET),
    ("holders", _SQL_HOLDERS),
    ("chip", _SQL_CHIP),
    ("box", _SQL_BOX),
    ("reports", _SQL_REPORTS),
    ("survey", _SQL_SURVEY),
    # B5-1 / B5-2 / B5-3(2026-09-08)· 三个必答格此前没有机械读数的那几条腿
    ("ret5", _SQL_RET5),  # B5-3 价升钱走背离(与 bignet 同窗)
    ("top10", _SQL_TOP10),  # B5-1 前十大流通股东变动(在库零读方)
    ("block", _SQL_BLOCK),  # B5-2 大宗折溢价 × 接盘方身份
    ("lhbdept", _SQL_LHB_DEPT),  # B5-2 龙虎榜席位身份计数(派系名认游资 · 2026-11-06)
    ("lhblist", _SQL_LHB_LIST),  # `#517` 原始上榜事实(与席位标签无关 · 标签缺时不许印成 0)
)


#: 可选源 → 依赖的表:表未建 ⇒ 整源跳过(不记 `failed_sources` · 不 rollback 调用方事务)——
#: 否则迁移未批的窗口里每一行 F0 都印「源缺:hot_em」,并且逐源 rollback 会连带丢掉调用方事务里别的未提交状态。
_OPTIONAL_SOURCE_TABLES: dict[str, str] = {"hot_em": "hot_rank_em_daily"}


def _table_exists(real: Any, table: str) -> bool:
    """`to_regclass` 探表 · 探针自己挂 ⇒ 按未建(少一个可选源,不炸整行)."""
    try:
        row = real.execute("SELECT to_regclass(%s) AS t", (f"public.{table}",)).fetchone()
        return bool(row and (row["t"] if isinstance(row, dict) else row[0]))
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"cycle_readings · 探表 {table} 失败 ⇒ 当未建,该可选源(东财人气)整源跳过 · "
            f"{type(e).__name__}: {e!s:.100}"
        )
        with contextlib.suppress(Exception):
            real.rollback()
        return False


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _i(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class CrowdingReading:
    """一只票在 as_of 上的拥挤与派发读数 · 缺项 = None(**不印**,不填 0)."""

    code: str
    as_of: date_type
    hot_rank: int | None = None
    hot_best20: int | None = None
    hot_date: date_type | None = None
    #: 东财人气(DEC-287 F-3 · 另一套榜 · 并排印 · 缺 = 未采 = None)· `hot_em_n` = 窗内有行的采样日数
    hot_em_rank: int | None = None
    hot_em_best: int | None = None
    hot_em_n: int | None = None
    #: 窗里历史补数行(`history_by_symbol` · 东财日值)几天 —— 与 17:16 时点值不同口径(2026-10-15 对账 · 相对差中位 18.9%)
    hot_em_hist_n: int | None = None
    hot_em_date: date_type | None = None
    margin_chg5_pct: float | None = None
    margin_pctile60: float | None = None
    margin_date: date_type | None = None
    limit_times: int | None = None  # 最近一个涨停日的连板数
    up_days14: int | None = None
    blowup_days14: int | None = None
    last_limit_status: str | None = None
    hm_exit_n: int | None = None
    hm_exit_names: str | None = None
    #: 派系表认出、龙虎榜明细里没有那一席的个数(不拿派系表金额兜底 · 台账 #1250 第三轮)· 0 / None = 没有缺位
    hm_exit_gap_n: int | None = None
    hm_exit_gap_names: str | None = None
    #: 主力(超大+大)5 日净额(亿)· 🔴 不是真超大单(`#610`)
    main_net5_yi: float | None = None
    distribute_days5: int | None = None
    flow_n5: int | None = None
    #: 5 行窗里 iFinD 断供日的东财补位天数(DEC-254)· >0 ⇒ 读数后印「含东财替代N日」
    flow_dc_days5: int | None = None
    #: 户数趋势(%)· 基档规则见 `reading_calibers.holders_trend_sql` · 两端日期与跨度一起印
    holders_trend_pct: float | None = None
    holders_date: date_type | None = None
    holders_base_date: date_type | None = None
    holders_span_days: int | None = None
    winner_rate: float | None = None
    #: 筹码宽度 (95−5)÷50 分位(%)· 与点火榜 / 基因表同一式 `CHIP_RANGE_PCT_SQL`(tushare 筹码 · 2026-11-06 换源)
    chip_width_pct: float | None = None
    #: 筹码两列取自哪一天(≤ as_of 最近一行 · 包内自洽核拿它对点火榜的钉日值)
    chip_date: date_type | None = None
    box_width_pct: float | None = None
    #: 近 20 日日均成交额 ÷ 前 20 日 —— 🔴 不是交易所「量比」(`#618`)
    amt_ratio20: float | None = None
    report_n30: int | None = None
    report_n_prev30: int | None = None
    survey_n30: int | None = None
    survey_n_prev30: int | None = None
    dist_ignition_td: int | None = None
    pre5_pct: float | None = None
    pre20_pct: float | None = None
    # ── B5-3 价升钱走背离(近 5 日 · 与 big_net5 同窗)──────────────
    ret5_pct: float | None = None
    #: `up_money_out` = 价升钱走(派发侧)· `down_money_in` = 价跌钱进(吸筹侧)· None = 不背离或缺数
    price_money_diverge: str | None = None
    # ── B5-1 吸筹侧两条腿 ──────────────────────────────────────
    avg_hold_chg_pct: float | None = None  # 户均持股变化(与户数同一基档 · 户数↓∧户均↑ = 筹码在集中)
    top10_chg_shares: float | None = None  # 前十大流通股东持股变动合计(股)
    top10_add_n: int | None = None
    top10_cut_n: int | None = None
    top10_float_pct: float | None = None
    top10_end_date: str | None = None  # ⚠️ 季频:必须带期,不能当当日事实
    # ── B5-2 派发侧两条腿 ──────────────────────────────────────
    block_n30: int | None = None
    block_premium_avg_pct: float | None = None  # 折溢价率(负 = 折价)
    block_inst_buy_n: int | None = None  # 机构专用**接盘**笔数
    block_inst_sell_n: int | None = None
    lhb_hm_buy_n: int | None = (
        None  # 龙虎榜按派系名认出的游资席位数(买侧 · 2026-11-06 起不数问财标签)
    )
    lhb_hm_sell_n: int | None = None
    lhb_inst_buy_n: int | None = None  # 「机构专用」字面席位数(买侧)
    lhb_inst_sell_n: int | None = None
    #: `#517`:认不出派系名、也非「机构专用」/ 股通的席位数(普通营业部 · 不是机构)
    lhb_untagged_n: int | None = None
    #: `#517`:原始榜单(`lhb_list`)14 天上榜日数 / 末个上榜日 / 该日单日口径净额(元)
    lhb_list_days: int | None = None
    lhb_list_last: date_type | None = None
    lhb_list_last_net: float | None = None
    #: 末日净额是哪种榜的数(单日净 / 三日累计净 / 三日累计榜已由单日榜算过 · 台账 #1250 ①)· 旧调用不带 ⇒ 按单日净印
    lhb_list_last_kind: str | None = None
    #: 哪些源本次读失败(降级可见 · 卡面印「源缺:…」)
    failed_sources: tuple[str, ...] = field(default_factory=tuple)

    def bits(self) -> list[str]:
        """逐项文案(缺项跳过)· 纯函数,单测钉住每一项的格式."""
        out: list[str] = []
        if self.hot_rank is not None:
            s = f"人气#{self.hot_rank}"
            if self.hot_best20 is not None:
                s += f"(20d最好#{self.hot_best20})"
            out.append(s)
        if self.hot_em_rank is not None:
            # 拥挤读数 · 只进仓位与止损 · 不定段;两套榜不互换(东财 5574 只 / 同花顺 5000 只)
            s = f"东财人气#{self.hot_em_rank}"
            if self.hot_em_best is not None and (self.hot_em_n or 0) >= 2:
                s += (
                    f"(近{self.hot_em_n}日最好#{self.hot_em_best}"
                    + (f"·其中{self.hot_em_hist_n}日历史日值口径" if self.hot_em_hist_n else "")
                    + ")"
                )
            if self.hot_em_date is not None and self.hot_em_date != self.as_of:
                s += f"@{self.hot_em_date:%m-%d}"
            out.append(s)
        if self.margin_chg5_pct is not None:
            s = f"融资5d{self.margin_chg5_pct:+.1f}%"
            if self.margin_pctile60 is not None:
                # 🔴 #443:这是**余额**在 60 日里的分位;深页印的是 5 日**变动**的分位,两者不是一个量
                s += f"(余额60d分位{self.margin_pctile60 * 100:.0f})"
            out.append(s)
        if self.limit_times is not None or (self.blowup_days14 or 0) > 0:
            parts = []
            if self.limit_times is not None:
                parts.append(f"{self.limit_times}板")
            if self.blowup_days14:
                parts.append(blowup_days_label(self.blowup_days14))
            if self.up_days14:
                parts.append(f"14d涨停{self.up_days14}日")
            out.append("/".join(parts))
        if self.hm_exit_n:
            s = f"游资出口{self.hm_exit_n}席"
            if self.hm_exit_names:
                s += f"({self.hm_exit_names})"
            out.append(s)
        if self.hm_exit_gap_n:
            out.append(
                f"游资席位明细缺{self.hm_exit_gap_n}席"
                + (f"({self.hm_exit_gap_names})" if self.hm_exit_gap_names else "")
                + "(派系表有、龙虎榜明细无 · 不拿派系表金额兜底 · 出口判不了)"
            )
        if self.main_net5_yi is not None:
            s = f"{LABEL_MAIN_NET_5D}{self.main_net5_yi:+.2f}亿"
            if self.distribute_days5 is not None and self.flow_n5:
                s += f"/派发{self.distribute_days5}日于{self.flow_n5}"
            if dc_fill_note(self.flow_dc_days5):
                s += f"({dc_fill_note(self.flow_dc_days5)})"
            out.append(s)
        _ht = format_holders_trend(
            self.holders_trend_pct,
            self.holders_base_date,
            self.holders_date,
            self.holders_span_days,
        )
        if _ht:
            out.append(_ht)
        chip = []
        if self.winner_rate is not None:
            chip.append(f"获利{self.winner_rate:.0f}%")
        if self.chip_width_pct is not None:
            chip.append(f"宽{self.chip_width_pct:.0f}%")
        if chip:
            out.append("/".join(chip))
        box = []
        if self.box_width_pct is not None:
            box.append(f"箱体{self.box_width_pct:.0f}%")
        if self.amt_ratio20 is not None:
            box.append(f"{LABEL_AMT_RATIO_20D}{self.amt_ratio20:.2f}")
        if box:
            out.append("/".join(box))
        if self.report_n30 is not None or self.report_n_prev30 is not None:
            out.append(f"研报30d {self.report_n_prev30 or 0}→{self.report_n30 or 0}")
        if self.survey_n30 is not None or self.survey_n_prev30 is not None:
            out.append(f"调研30d {self.survey_n_prev30 or 0}→{self.survey_n30 or 0}")
        ign = []
        if self.dist_ignition_td is not None:
            ign.append(f"距点火{self.dist_ignition_td}td")
        if self.pre5_pct is not None:
            ign.append(f"pre5{self.pre5_pct:+.0f}%")
        if self.pre20_pct is not None:
            ign.append(f"pre20{self.pre20_pct:+.0f}%")
        if ign:
            out.append(" ".join(ign))
        # ── B5-3 价升钱走背离(2026-09-08)· 只在真背离时印,不背离不占版面
        if self.price_money_diverge == "up_money_out":
            out.append(f"⚠️价升钱走(5d {self.ret5_pct:+.1f}% / 主力{self.main_net5_yi:+.2f}亿)")
        elif self.price_money_diverge == "down_money_in":
            out.append(f"价跌钱进(5d {self.ret5_pct:+.1f}% / 主力{self.main_net5_yi:+.2f}亿)")
        # ── B5-1 吸筹侧两条腿
        if self.avg_hold_chg_pct is not None:
            out.append(f"户均持股{self.avg_hold_chg_pct:+.0f}%")
        if self.top10_chg_shares is not None:
            # ⚠️ 季频:必须带期,否则会被当成当日事实
            out.append(
                f"前十大流通{self.top10_chg_shares / 1e4:+.0f}万股"
                f"(增{self.top10_add_n or 0}/减{self.top10_cut_n or 0}@{self.top10_end_date})"
            )
        # ── B5-2 派发侧两条腿
        if self.block_n30:
            blk = f"大宗30d {self.block_n30}笔"
            if self.block_premium_avg_pct is not None:
                blk += f"/均{self.block_premium_avg_pct:+.2f}%"
            if self.block_inst_buy_n or self.block_inst_sell_n:
                blk += f"/机构接{self.block_inst_buy_n or 0}出{self.block_inst_sell_n or 0}"
            out.append(blk)
        if self.lhb_list_days or self.lhb_hm_buy_n is not None or self.lhb_inst_buy_n is not None:
            # ⚠️ 认不出派系名(「未归类」)**不可读成「这是机构」** ⇒ 游资 / 机构两侧分开印,不做二分
            # 🔴 `#517`:先印原始上榜事实,再印席位标签;没标签的席位单列「未归类」——
            #    否则「游资买0卖0」在「真没有游资」与「还没标到」两种情况下长得一模一样
            lhb_parts: list[str] = []
            if self.lhb_list_days:
                lst = f"上榜{self.lhb_list_days}日"
                kind = self.lhb_list_last_kind or LHB_LAST_KIND_SINGLE
                if self.lhb_list_last is not None and self.lhb_list_last_net is not None:
                    lst += (
                        f"(末{self.lhb_list_last:%m-%d}{kind}{self.lhb_list_last_net / 1e8:+.2f}亿)"
                    )
                elif self.lhb_list_last is not None and kind == LHB_LAST_KIND_UNCOUNTED:
                    lst += f"(末{self.lhb_list_last:%m-%d}{kind})"
                lhb_parts.append(lst)
            if self.lhb_hm_buy_n is None and self.lhb_inst_buy_n is None:
                lhb_parts.append("席位明细缺(lhb_inst 无行)")
            else:
                seats = (
                    f"游资买{self.lhb_hm_buy_n or 0}卖{self.lhb_hm_sell_n or 0}"
                    f"/机构买{self.lhb_inst_buy_n or 0}卖{self.lhb_inst_sell_n or 0}"
                )
                if self.lhb_untagged_n:
                    seats += f"/未归类{self.lhb_untagged_n}席"
                lhb_parts.append(seats)
            out.append("龙虎榜14d " + " · ".join(lhb_parts))
        if self.failed_sources:
            out.append("源缺:" + ",".join(self.failed_sources))
        return out

    def line(self) -> str:
        """一行文案 · 全缺 ⇒ `读数缺位`(不是空串:空串会被读成「没什么可说」)."""
        b = self.bits()
        return " · ".join(b) if b else "读数缺位"


#: 末个上榜日净额是哪种榜的数(读数行里印)
LHB_LAST_KIND_SINGLE = "单日净"
LHB_LAST_KIND_WINDOW = "三日累计净"
LHB_LAST_KIND_UNCOUNTED = "三日累计榜已由单日榜算过"


def _fold_hm_exit(
    real: Any, raw: dict[str, dict[str, Any]], as_of: date_type, lo: date_type
) -> None:
    """游资出口(就地改 `raw['hm_exit']` · 台账 #1250 第三轮):派系表认人 · 金额取龙虎榜明细算数行(`lhb_pg.faction_seat_amounts`).

    事件 = (票, 日, 派系) 合成;净额 < 0 ∧ 派系画像成熟样本 ≥ `HM_EXIT_MATURED_MIN` ⇒ 一个出口派系。
    派系表有、明细没有那一席 ⇒ 不拿派系表金额兜底,记缺位(`hm_exit_gap_n` · 读数里写明)。
    """
    from src.db.lhb_pg import faction_seat_amounts, lhb_trade_days

    seats = raw.get("hm_exit") or {}
    codes = sorted(seats)
    days = lhb_trade_days(real, lo, as_of)
    inst = [
        dict(r) if not isinstance(r, dict) else r
        for r in real.execute(
            _SQL_HM_EXIT_INST, {"codes": codes, "lo": days[0] if days else lo, "d": as_of}
        ).fetchall()
    ]
    for code in codes:
        rows = seats[code]
        amt, gaps = faction_seat_amounts(
            rows, [r for r in inst if str(r.get("code")) == code], days, as_of=as_of
        )
        ev: dict[tuple[Any, str], float] = {}
        matured: dict[str, int] = {}
        for r in rows:
            a = amt.get((code, r["trade_date"], str(r.get("seat") or "")))
            if a is None:
                continue
            k = (r["trade_date"], str(r["hm_name"]))
            ev[k] = ev.get(k, 0.0) + a["net"]
            matured[str(r["hm_name"])] = int(r.get("matured_n") or 0)
        names = sorted(
            {n for (_d, n), v in ev.items() if v < 0 and matured.get(n, 0) >= HM_EXIT_MATURED_MIN}
        )
        seats[code] = {
            "hm_exit_n": len(names),
            "hm_names": "/".join(names) or None,
            "hm_exit_gap_n": len(gaps),
            "hm_exit_gap_names": "/".join(
                sorted(
                    {
                        str(r["hm_name"])
                        for r in rows
                        if (code, r["trade_date"], str(r.get("seat") or "")) in gaps
                    }
                )
            )
            or None,
        }


def _fold_lhb(real: Any, raw: dict[str, dict[str, Any]], as_of: date_type, lo: date_type) -> None:
    """两个龙虎榜原始行源 ⇒ 每票一行读数(就地改 `raw` · 只认算数的榜 · 台账 #1250 ①).

    哪几张榜算数只经 `lhb_pg.load_counted_lhb` / `counted_lhb_rows`;上榜日数 / 末个上榜日 / 席位最近日按全部行(上没上过榜是事实)。
    """
    from src.db.lhb_pg import counted_lhb_rows, is_three_day_reason, load_counted_lhb

    codes = sorted({c for n in _RAW_ROW_SOURCES for c in (raw.get(n) or {})})
    keys, days = load_counted_lhb(real, codes, lo, as_of)
    dept = raw.get("lhbdept") or {}
    for code, rows in list(dept.items()):
        kept = counted_lhb_rows(rows, days, as_of=as_of, keys=keys)[0]

        def _n(pred: Any, rs: list[dict[str, Any]] = kept) -> int:
            return sum(1 for r in rs if pred(r))

        dept[code] = {
            "lhb_hm_buy_n": _n(lambda r: r.get("is_hot") and r.get("side") == "buy"),
            "lhb_hm_sell_n": _n(lambda r: r.get("is_hot") and r.get("side") == "sell"),
            "lhb_inst_buy_n": _n(
                lambda r: "机构专用" in str(r.get("exalter")) and r.get("side") == "buy"
            ),
            "lhb_inst_sell_n": _n(
                lambda r: "机构专用" in str(r.get("exalter")) and r.get("side") == "sell"
            ),
            "lhb_untagged_n": _n(
                lambda r: (
                    r.get("hm_name") is None
                    and "机构专用" not in str(r.get("exalter"))
                    and "股通" not in str(r.get("exalter"))
                )
            ),
            "lhb_last_date": max((r["trade_date"] for r in rows), default=None),
        }
    lst = raw.get("lhblist") or {}
    for code, rows in list(lst.items()):
        last = max((r["trade_date"] for r in rows), default=None)
        kept = [
            r
            for r in counted_lhb_rows(rows, days, as_of=as_of, keys=keys)[0]
            if r["trade_date"] == last
        ]
        nets = [v for v in (_f(r.get("net_amount")) for r in kept) if v is not None]
        if not kept:
            kind = LHB_LAST_KIND_UNCOUNTED
        elif all(is_three_day_reason(r.get("reason")) for r in kept):
            kind = LHB_LAST_KIND_WINDOW
        else:
            kind = LHB_LAST_KIND_SINGLE
        lst[code] = {
            "lhb_list_days": len({r["trade_date"] for r in rows}),
            "lhb_list_last": last,
            "lhb_list_last_net": sum(nets) if nets else None,
            "lhb_list_last_kind": kind,
        }


def load_crowding_readings(
    conn: Any,
    codes: Iterable[str],
    as_of: date_type,
    *,
    entry_ctx: dict[tuple[str, date_type], Any] | None = None,
) -> dict[str, CrowdingReading]:
    """批量:codes → {code: CrowdingReading}(每源一次 SQL · 任一源失败只丢该源 · DB 连接错传播).

    `entry_ctx`(`src.db.ignition.load_entry_contexts` 的返回)可选传入复用 —— 距点火 / pre5 / pre20
    三项只从它取,**不在这里再算一遍点火**(点火判据单一真相在 `src.db.ignition`)。
    """
    code_list = sorted({str(c) for c in codes if c})
    if not code_list:
        return {}
    # 🔴 2026-10-09(长假普查):「近 14 天涨停 / 炸板 / 上榜」「近 7 日游资出口」按交易日下沿(`lookback_floor`)——
    #    平常周 14 自然日 ≡ 10 交易日、7 ≡ 5,与原口径相同;原纯自然日在国庆后只剩一半交易日 ⇒ 节后首几日少报拥挤
    from src.calendar.trade_calendar import lookback_floor

    lo14 = lookback_floor(as_of, 14)
    lo7 = lookback_floor(as_of, 7)
    params = {
        "codes": code_list,
        "d": as_of,
        "lo14": lo14,
        "lo7": lo7,
    }
    #: {源: {码: 一行}} · `_RAW_ROW_SOURCES` 两源先是 {码: [原始行]},`_fold_lhb` 折成一行
    raw: dict[str, dict[str, Any]] = {}
    failed: list[str] = []
    # conn-or-cursor 归一(psycopg3 Cursor.connection 回指真连接 · 与证据包渲染同款)
    real = getattr(conn, "connection", conn)
    skip_sources = {n for n, t in _OPTIONAL_SOURCE_TABLES.items() if not _table_exists(real, t)}
    for name, sql in _SOURCES:
        if name in skip_sources:
            continue
        try:
            rows = real.execute(sql, params).fetchall()
        except Exception as e:  # noqa: BLE001 · 逐源降级可见,不拖垮整行
            failed.append(name)
            logger.warning(f"cycle_readings_source_failed:{name} · {type(e).__name__}: {e!s:.150}")
            with contextlib.suppress(Exception):  # cursor 没有 rollback 时忽略
                real.rollback()
            continue
        m = raw.setdefault(name, {})
        for r in rows:
            row = dict(r) if not isinstance(r, dict) else r
            if name in _RAW_ROW_SOURCES or name == "hm_exit":
                m.setdefault(str(row.get("code")), []).append(row)
            else:
                m[str(row.get("code"))] = row
    if raw.get("hm_exit"):
        try:
            _fold_hm_exit(real, raw, as_of, lo7)
        except Exception as e:  # noqa: BLE001 · 明细取不到 ⇒ 整源缺(不退回派系表金额)
            raw.pop("hm_exit", None)
            failed.append("hm_exit")
            logger.warning(
                f"cycle_readings_source_failed:hm_exit_amounts · {type(e).__name__}: {e!s:.150}"
            )
            with contextlib.suppress(Exception):
                real.rollback()
    if any(raw.get(n) for n in _RAW_ROW_SOURCES):
        try:
            _fold_lhb(real, raw, as_of, lo14)
        except Exception as e:  # noqa: BLE001 · 判不了哪几张榜算数 ⇒ 两源整源缺(不退回各榜相加的旧数)
            for n in _RAW_ROW_SOURCES:
                if raw.pop(n, None) is not None:
                    failed.append(n)
            logger.warning(
                f"cycle_readings_source_failed:lhb_counted · {type(e).__name__}: {e!s:.150}"
            )
            with contextlib.suppress(Exception):
                real.rollback()
    out: dict[str, CrowdingReading] = {}
    for code in code_list:
        hot = raw.get("hot", {}).get(code) or {}
        hem = raw.get("hot_em", {}).get(code) or {}
        mg = raw.get("margin", {}).get(code) or {}
        lim = raw.get("limit", {}).get(code) or {}
        hm = raw.get("hm_exit", {}).get(code) or {}
        bn = raw.get("bignet", {}).get(code) or {}
        ho = raw.get("holders", {}).get(code) or {}
        ch = raw.get("chip", {}).get(code) or {}
        bx = raw.get("box", {}).get(code) or {}
        rp = raw.get("reports", {}).get(code) or {}
        sv = raw.get("survey", {}).get(code) or {}
        ctx = (entry_ctx or {}).get((code, as_of))

        rzye, rzye5 = _f(mg.get("rzye")), _f(mg.get("rzye5"))
        margin_chg: float | None = None
        if rzye is not None and rzye5 is not None and rzye5 != 0:
            margin_chg = (rzye / rzye5 - 1.0) * 100.0
        ht: dict[str, Any] = holders_trend(ho) if ho else {}
        box_w, amt_ratio = box_readings(bx) if bx else (None, None)
        big5 = _f(bn.get("main_net5"))
        # ── B5-3 价升钱走背离 ──
        # 🔴 只在**两边都有数**时判:一边缺 ⇒ None(不背离 ≠ 判不出背离,
        #    而把「判不出」印成「不背离」正是本轮在治的机器①)
        r5 = _f(raw.get("ret5", {}).get(code, {}).get("ret5_pct"))
        diverge: str | None = None
        if r5 is not None and big5 is not None:
            if r5 > 0 and big5 < 0:
                diverge = "up_money_out"  # 价在涨而主力资金在出 ⇒ 派发侧证据
            elif r5 < 0 and big5 > 0:
                diverge = "down_money_in"  # 价在跌而主力资金在进 ⇒ 吸筹侧证据
        t10 = raw.get("top10", {}).get(code) or {}
        blk = raw.get("block", {}).get(code) or {}
        lhd = raw.get("lhbdept", {}).get(code) or {}
        lhl = raw.get("lhblist", {}).get(code) or {}
        out[code] = CrowdingReading(
            code=code,
            as_of=as_of,
            hot_rank=_i(hot.get("hot_rank")),
            hot_best20=_i(hot.get("best_rank")),
            hot_date=hot.get("hot_date"),
            hot_em_rank=_i(hem.get("em_rank")),
            hot_em_best=_i(hem.get("em_best")),
            hot_em_n=_i(hem.get("em_n")),
            hot_em_hist_n=_i(hem.get("em_hist_n")),
            hot_em_date=hem.get("em_date"),
            margin_chg5_pct=margin_chg,
            margin_pctile60=_f(mg.get("margin_pctile")),
            margin_date=mg.get("margin_date"),
            limit_times=_i(lim.get("limit_times")),
            up_days14=_i(lim.get("up_days14")),
            blowup_days14=_i(lim.get("blowup_days14")),
            last_limit_status=lim.get("last_status"),
            hm_exit_n=_i(hm.get("hm_exit_n")),
            hm_exit_names=hm.get("hm_names"),
            hm_exit_gap_n=_i(hm.get("hm_exit_gap_n")),
            hm_exit_gap_names=hm.get("hm_exit_gap_names"),
            main_net5_yi=(big5 / 1e8) if big5 is not None else None,
            distribute_days5=_i(bn.get("distribute_days5")),
            flow_n5=_i(bn.get("n5")),
            flow_dc_days5=_i(bn.get("dc_days5")),
            holders_trend_pct=ht.get("chg_pct"),
            holders_date=ht.get("cur_date"),
            holders_base_date=ht.get("base_date"),
            holders_span_days=ht.get("span_days"),
            winner_rate=_f(ch.get("winner_rate")),
            chip_width_pct=_f(ch.get("chip_width_pct")),
            chip_date=ch.get("chip_date"),
            box_width_pct=box_w,
            amt_ratio20=amt_ratio,
            report_n30=_i(rp.get("n30")),
            report_n_prev30=_i(rp.get("n_prev30")),
            survey_n30=_i(sv.get("n30")),
            survey_n_prev30=_i(sv.get("n_prev30")),
            dist_ignition_td=(None if ctx is None else getattr(ctx, "dist_ignition_td", None)),
            pre5_pct=(None if ctx is None else getattr(ctx, "pre5_pct", None)),
            pre20_pct=(None if ctx is None else getattr(ctx, "pre20_pct", None)),
            ret5_pct=r5,
            price_money_diverge=diverge,
            avg_hold_chg_pct=ht.get("avg_chg_pct"),
            top10_chg_shares=_f(t10.get("top10_chg_shares")),
            top10_add_n=_i(t10.get("top10_add_n")),
            top10_cut_n=_i(t10.get("top10_cut_n")),
            top10_float_pct=_f(t10.get("top10_float_pct")),
            top10_end_date=(str(t10["end_date"]) if t10.get("end_date") else None),
            block_n30=_i(blk.get("block_n30")),
            block_premium_avg_pct=_f(blk.get("block_premium_avg_pct")),
            block_inst_buy_n=_i(blk.get("block_inst_buy_n")),
            block_inst_sell_n=_i(blk.get("block_inst_sell_n")),
            lhb_hm_buy_n=_i(lhd.get("lhb_hm_buy_n")),
            lhb_hm_sell_n=_i(lhd.get("lhb_hm_sell_n")),
            lhb_inst_buy_n=_i(lhd.get("lhb_inst_buy_n")),
            lhb_inst_sell_n=_i(lhd.get("lhb_inst_sell_n")),
            lhb_untagged_n=_i(lhd.get("lhb_untagged_n")),
            lhb_list_days=_i(lhl.get("lhb_list_days")),
            lhb_list_last=lhl.get("lhb_list_last"),
            lhb_list_last_net=_f(lhl.get("lhb_list_last_net")),
            lhb_list_last_kind=lhl.get("lhb_list_last_kind"),
            failed_sources=tuple(failed),
        )
    return out


def direction_aggregate(readings: Iterable[CrowdingReading]) -> dict[str, Any]:
    """方向级读数(成员人气均值与融资变化中位 · 关系依据与研究判断用 · 方向不判段位 · DEC-313)· 纯函数.

    只对有读数的成员算;一个成员都没有 ⇒ 该项 None(**不是 0**)。
    """
    rs = list(readings)
    hot = [r.hot_rank for r in rs if r.hot_rank is not None]
    mg = [r.margin_chg5_pct for r in rs if r.margin_chg5_pct is not None]
    dist = [r.distribute_days5 for r in rs if r.distribute_days5 is not None]
    return {
        "n": len(rs),
        "hot_rank_mean": (sum(hot) / len(hot)) if hot else None,
        "hot_n": len(hot),
        "margin_chg5_median": statistics.median(mg) if mg else None,
        "margin_n": len(mg),
        "distribute_days5_mean": (sum(dist) / len(dist)) if dist else None,
        "limit_members": sum(1 for r in rs if (r.up_days14 or 0) > 0),
        "blowup_members": sum(1 for r in rs if (r.blowup_days14 or 0) > 0),
    }


def format_direction_aggregate(agg: dict[str, Any]) -> str:
    """方向级一句(缺项不印)."""
    bits: list[str] = []
    if agg.get("hot_rank_mean") is not None:
        bits.append(f"成员人气均#{agg['hot_rank_mean']:.0f}(n={agg.get('hot_n')})")
    if agg.get("margin_chg5_median") is not None:
        bits.append(f"融资5d中位{agg['margin_chg5_median']:+.1f}%(n={agg.get('margin_n')})")
    if agg.get("distribute_days5_mean") is not None:
        bits.append(f"派发日均{agg['distribute_days5_mean']:.1f}/5")
    if agg.get("limit_members"):
        bits.append(f"14d涨停成员{agg['limit_members']}")
    if agg.get("blowup_members"):
        bits.append(f"炸板成员{agg['blowup_members']}")
    return " · ".join(bits) if bits else "方向级读数缺位"


__all__ = [
    "CrowdingReading",
    "direction_aggregate",
    "format_direction_aggregate",
    "load_crowding_readings",
]
