"""数据完整性仪表 · L1 全表逐列基线 + L2 值域(AUDIT-2026-10-30 T9 · 0-LLM · 只读源表 · 写自己的三张账)

## 它治什么(分母病,不是判据病)

审计 T9:系统 203 表 / 约 3,000 列,读「列」的检查器只有 `intel_jobs.CRITICAL_COLUMN_FILL`(3 列);15 条数据缺陷里
**在分母内、判据对、却没响的 0 条**,约 10 条根本不在任何检查器分母里(申万 `close` 烧穿日全空 · `tdx_stock_daily` 10-26 全表零值占位 ·
`capital_flow_dc_daily` 缺 1,877 只 ……)。本模块不是「一条缺陷一个检查器」,而是**整类覆盖**:

* **L1 填充 / 行数 / 缺日**:带日期的表(`DATE_COLS` 里任一 `date` 型列)× **全部列**,每个交易日 **18:35 与 21:50** 各拍一次
  (表 · 列 · 数据日 · 行数 · 非空率 · 零值率 · 均值 · distinct → `column_fill_snapshot`)。
  基线 = **自身近 20 个同钟点快照**(新表新列自动覆盖 · T+1 回填列在同钟点基线里同样是空 ⇒ 不假红)。
* **L2 值域**:数值列 distinct 坍缩 · 整日零值占位 · 量级跳变(均值 ×8 / ÷8)。非 NULL 的坏值空值检查看不见。
* **按表自己的历史节奏判「该不该有今天的行」**(期货 · 分红 · 事件表不按 A 股日历):缺日判据是「这一拍的到数滞后(交易日)
  超过该表同钟点历史最大滞后」(同钟点快照不足时,只在收盘后那一拍用表自己的日期间隔:滞后 ≥ 历史最大间隔 ∧ 间隔 ≤ 10 才判)。

## 只报新增 · 连续 3 日升级 · 恢复即关

每次越线写 `data_vitals_finding`(`run_day + slot + finding_key` 唯一)。日报【数据完整性】:
最近一天(以当天最后一拍为准)里 **红(整列塌掉 ≥ 50 个百分点 · 行数腰斩 · 零值占位 · distinct 坍缩 · 整日缺席)与连续 ≥ 3 日的 → 🔴 处置段**;
**首日越线的黄项 → ⚠️ 观察段**;第 2 日的黄项只在摘要里计数(不重复刷);恢复的从下一天起消失。🔴 项另自动转 `pending_work` 机器待办
(`file_machine_defect` · `machine:data_vitals` · 与 18:20 日报段连红出口同一个口)。

## 基线怎么来(没有同钟点历史时)

首次见到一张表 / 一列,从**表自己的历史日**回填种子(`slot='seed'` · 近 25 个数据日 · 一次分组查询)。种子是**事后终值**,不是当晚那一拍的值 ⇒
**只在收盘后那一拍(21:50)当基线用**(18:35 时晚间批的表当日列本来就是空的,拿终值比必假红);同钟点快照攒够 `BASELINE_MIN` 个就弃用种子。
种子口径下 T+1 回填类列名(`LAG_COLUMN_PATTERNS`)不判 —— 那一类在同钟点基线里天然正确,在终值基线里天然假红。

## 按类行数(2026-11-01 · 治「总数够 · 某一类掉空」)

两融 09-17 起缺深市 ETF 约 250 只(总行数 6%),L1 行数门看总数恒绿。收盘后那拍对带代码列的全宇宙表按七类数逐日行数(`judge_class_rows`)。
无法区分:某类真的整体退市或停写 · 一类从没有过(参照本身是 0)· 缺口持续超过一个窗口后参照也会变 0。
🔴 **某类代码显著偏少**(2026-11-23 · 清台账第二轮 E2):东财资金流 11-23 17:00 北交所 195 / 356 —— 没掉到 0、也没跌破近期最大的一半,
两档都看不见。加一档 `class_short`:该类当日行数 < 该类近期中位 × `CLASS_SHORT_RATIO`(只判该类自己稳定的)⇒ ⚠️,
连续 `CLASS_SHORT_ESCALATE_DAYS` 个运行日仍在 ⇒ 升 🔴(进处置段 + 转待办)。

## 回看(2026-11-23 · 清台账第二轮 E1 · 治「最新一天换了,洞就消失」)

只判最新数据日 ⇒ 某天留下半截(技术因子 11-18 创业板 0 · 申万 11-20 三级收盘全空),第二天这张表的「最新一天」一换,
那个洞就从仪表里消失,看起来像自愈,而写方并没有补(台账 #1260 ~ #1262 · #1270)。收盘后那拍对日频的稳定全宇宙表**另核最新数据日之前的
`LOOKBACK_TD` 个交易日**的终值:行数骤降 / 某类代码掉空 · 偏少 / 非空率塌陷。基线 = 被回看那天**之前**的表自己的终值(种子口径 · 中位 ·
T+1 回填列不判)—— 不拿同钟点快照当基准:快照记的是当晚那一刻(含当晚的半截),拿去比现在的终值会把「刚补齐的那天」比成正常、
把晚到的列比成塌陷;用之前各日的终值、取中位,一两天半截拉不歪。被回看日的越线项单独成行(键带 `@日期`、`detail.lookback_day`),
连续天数 / 升级 / 转待办 / 日报入口与最新一天同一套;月度表 / 按需写表不回看;回看日的红不触发自动补数(补数口按「当天」登记)。
窗与取数侧回看同一个数:tushare 技术因子 / 筹码分位成本 yaml `lookback_days: 3` · 申万日线 `ifind_sw_index.SW_KLINE_HEAL_TD`(用例钉相等)——
写方在窗里补得上的,补上了就不再报;补不上的(源端一直没给 / 写方没回看)在窗里连报 3 个运行日,红的首日、黄的第 3 日转待办。
分不开的:窗外的洞(停机超过 3 个交易日)不回看到;表的日期列语义是「公告日」类而非交易日的,按日频判会把没有公告的日子当缺(⇒ 只回看间隔规律为 1 个交易日的表)。

## 判据无法区分的情况(如实 · 铁律 42.2)

* 「列真的从此不再填」与「列本来就该在某天起变空」(口径改版)分不开 —— 越线 3 日升级后交人判;
* 整张表同日换了口径 / 换了供应商(分布整体平移)时,同钟点基线要 10 个快照才跟上,期间每天报一次;
* 稀疏事件表(公告 · 解禁)与「universe 不稳」的表(中位行数 < 200 或每日行数波动 > 10%)不判填充 / 行数,只判缺日(且仅限间隔规律的表);
* 量级跳变用均值,对重尾列有噪声 ⇒ 只在「基线均值近 20 拍稳定」的列上判,且只给黄不给红;🔴 **2026-11-11 加中位数复核**
  (台账 #1121 ①):均值越线后现查源表该列当日与基线各日的中位数,中位数没越线 ⇒ 撤(写方剔掉一批离群值 / 重尾变化,
  不是单位错 · `t1_gene_daily.holders_chg_pct` 均值 577 → 2.05 而中位数一直在 −2.7 ~ −0.3),撤掉的进回执 `scale_suppressed`;
  中位数在 0 附近 / 复核查询失败 ⇒ 保留原发现。分不开的:一小撮行被写坏(中位数不动)会因此不报 —— 那是离群值问题,不是本项要抓的单位错。
* 按需写的表(列字典 `cadence: on_demand` · 台账 #1121 ②)不判整日缺席(没写 = 那天没有要写的事)。
* 🔴 **月度快照表**(列字典 `cadence: monthly` · 台账 #1266 / #1269 · 2026-11-23)不拿同钟点滞后史判缺日:同钟点窗只有 20 拍(约一个月),
  比月度表一个周期短 ⇒ 窗里的「历史最大滞后」就是同一段空档前一天的滞后,每天必报「滞后 N vs 历史最大 N−1」(实控人 / 微盘代理集
  11-16 起天天报、3 天后转待办)。改判**距上一份超过 `MONTHLY_MAX_AGE_DAYS` 个自然日**,且不按 `DORMANT_DAYS` 判休眠
  (月度表两个月没有新的一份 = 写方停了,不是冻结)。分不开的:月中改了口径 / 换了写方日期列的语义 —— 只看数据日新旧。

⚠️ 快照 SQL 每表单独事务 + `statement_timeout`(`PER_TABLE_TIMEOUT_MS`),整轮另有墙钟预算(`RUN_BUDGET_S`):超预算的表本轮跳过并在回执里点名,
不拖慢夜里作业。判据五件登记 `scripts/seed_constant_registry.py` 的 `data_vitals.*`(铁律 50)。
"""

from __future__ import annotations

import argparse
import json
import math
import statistics as st
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from src.core.logging import get_logger
from src.fetch.stopped_writers import stopped_writer_tables, task_stopped_products
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_BJ = timezone(timedelta(hours=8))

# ════════════════════════════════════════════════════════════════
# 判据常量(登记 `constant_registry:data_vitals.*` · 铁律 50 判据五件)
# ════════════════════════════════════════════════════════════════

SLOT_EARLY = "1835"
SLOT_FINAL = "2150"
SLOT_SEED = "seed"
SLOTS_RUN = (SLOT_EARLY, SLOT_FINAL)

#: 基线窗:自身近 K 个同钟点快照 · 少于 BASELINE_MIN 个不判(学习中)
BASELINE_K = 20
BASELINE_MIN = 10
#: 种子:首次见到表 / 列时回填的数据日个数
SEED_DATES = 25
#: 非空率比基线低 FILL_DROP 以上且基线 ≥ FILL_BASE_MIN ⇒ 越线;低 FILL_RED_DROP 以上 ⇒ 红(整列塌掉一半以上)
FILL_DROP = 0.25
FILL_BASE_MIN = 0.30
FILL_RED_DROP = 0.50
#: 基线窗内非空率四分位距 > FILL_NOISY_IQR 的列本来就不稳 · 不判
FILL_NOISY_IQR = 0.15
#: 行数 < ROWS_RATIO × 基线中位 ⇒ 越线;< ROWS_RED_RATIO × 中位 ⇒ 红
ROWS_RATIO = 0.70
ROWS_RED_RATIO = 0.50
#: L1 按类行数:某类代码(深主板 / 创业板 / 沪主板 / 科创 / 北交所 / 沪市 ETF / 深市 ETF)当日行数 < 该类近期最大值 × 本值 ⇒ 越线;0 行 ⇒ 红
CLASS_ROWS_RATIO = 0.50
#: L1 按类行数:该类近期最大值不到这么多行就不判(小类自然波动大)
CLASS_ROWS_MIN = 20
#: L1 某类代码显著偏少(E2):该类当日行数 < 该类近期中位 × 本值(该类自己稳定才判)⇒ ⚠️ · 连续 CLASS_SHORT_ESCALATE_DAYS 个运行日 ⇒ 🔴
CLASS_SHORT_RATIO = 0.90
CLASS_SHORT_ESCALATE_DAYS = 2
#: 「该类自己稳定」对这一档要更严:近期四分位距 ≤ 中位 × 本值 —— 全宇宙表各类常态 最小 ÷ 中位 ≥ 0.971(生产只读 · 20 个数据日);
#: 按条件筛的表(`t1_qualifier_daily` 四分位距 10 ~ 13%)一天少一成是常态,用行数门的 10% 稳定线会天天报黄、两天升红
CLASS_SHORT_STABLE_IQR = 0.03
#: 回看(E1):收盘后那拍另核最新数据日之前这么多个交易日的终值 · 与取数侧回看同一个窗(见模块头「回看」)
#: 关系(用例钉):仪表回看窗 ≥ 写方补缺窗 —— 申万 `ifind_sw_index.SW_KLINE_HEAL_TD`(3 个交易日)· tushare 技术因子 / 筹码分位成本
#: yaml `lookback_days: 3`(自然日 · 至少跨到上一交易日 ⇒ ≤ 3 个交易日)。写方窗里补上的这里看得到它好了;补不上的这里还在窗里、照报
LOOKBACK_TD = 3
#: 回看日判哪几类(行数骤降 · 非空率塌陷 · 某类代码掉空 / 偏少)
LOOKBACK_KINDS = frozenset({"rows", "fill_drop", "class_rows", "class_short"})
#: 稳定全宇宙表:基线中位行数 ≥ UNIVERSE_MIN_N ∧ 行数四分位距 ≤ UNIVERSE_N_IQR × 中位 ⇒ 才判填充 / 行数
UNIVERSE_MIN_N = 200
UNIVERSE_N_IQR = 0.10
#: L2 · distinct 坍缩:当拍 distinct ≤ DISTINCT_COLLAPSE_MAX 而基线中位 ≥ DISTINCT_BASE_MIN(且当拍非空行 ≥ MIN_NONNULL_FOR_L2)
DISTINCT_COLLAPSE_MAX = 2
DISTINCT_BASE_MIN = 20
MIN_NONNULL_FOR_L2 = 100
#: L2 · distinct 占非空行比例 < DISTINCT_DROP_RATIO × 基线比例(基线比例 ≥ 0.3)⇒ 黄
DISTINCT_DROP_RATIO = 0.25
#: L2 · 整日零值占位:当拍零值率 ≥ ZERO_SURGE_CUR 而基线中位零值率 ≤ ZERO_SURGE_BASE_MAX
ZERO_SURGE_CUR = 0.95
ZERO_SURGE_BASE_MAX = 0.50
#: L2 · 「0 才健康」的计数列:数的是缺口 / 判不了的东西,归 0 = 改进不是占位 ⇒ 不判整日零值、distinct 坍缩与往下的量级跳变(非空率塌陷 · 往上跳照判)。
#:   每一项写清这列数的是什么(`#1093` · 2026-11-02:`acc_unknown` = 板块里资金窗覆盖不足、判不了吸筹的成员数,
#:   资金流覆盖补齐后非零行 431 → 6,基线中位零值率还停在补齐前 ⇒ 天天误报红)· 单测钉每一项的列在写方里还在(不许过期)
ZERO_IS_HEALTHY: dict[tuple[str, str], str] = {
    (
        "sector_accumulation_daily",
        "acc_unknown",
    ): "判不了吸筹的成员数(资金窗覆盖 < 门槛或当日快照未落)",
}
#: L2 · 互补计数列(台账 #1426 · 2026-12-03 · 路 E E-5):「连跌天数 / 连涨天数」「距新低天数 / 距新高天数」是事件型状态列 ——
#:   今天没跌的票连跌天数就是 0,普涨日(11-27 九成七的票收红)连跌天数零值率 97%,与基线 30% 比被判「整日零值占位」。
#:   它们的零值率跟当天的涨跌家数走,不是写方占位;**不变量**:一对互补列的零值率之和 ≈ 1 + 平盘占比
#:   (2026-03-01 ~ 12-02 共 187 个交易日现查:连跌 + 连涨 1.001 ~ 1.040 · 距低 + 距高 1.003 ~ 1.153)。
#:   之和 ≤ ZERO_COMPLEMENT_MAX_SUM ⇒ 是行情不是占位,不判整日零值;写方真占位(两列都写 0 ⇒ 之和 ≈ 2)照判。
#:   键 = (表, 列) → 互补列(单测钉每一对都在迁移与写方的列清单里)
ZERO_COMPLEMENT: dict[tuple[str, str], str] = {
    ("tech_factor_daily", "downdays"): "updays",
    ("tech_factor_daily", "updays"): "downdays",
    ("tech_factor_daily", "lowdays"): "topdays",
    ("tech_factor_daily", "topdays"): "lowdays",
}
#: 一对互补列零值率之和的上限(实测最大 1.153 · 留到 1.3 · 真占位 ≈ 2.0)
ZERO_COMPLEMENT_MAX_SUM = 1.3


def zero_is_market_driven(t: str, col: str, cols: dict[str, Any]) -> bool:
    """这一列今天的高零值率是不是行情(互补列的零值率之和没超上限)· 不是互补列 / 互补列读不到 ⇒ False(照判)."""
    partner = ZERO_COMPLEMENT.get((t, col))
    if partner is None:
        return False
    a, b = cols.get(col), cols.get(partner)
    za = getattr(a, "zero_rate", None)
    zb = getattr(b, "zero_rate", None)
    if za is None or zb is None:
        return False
    return za + zb <= ZERO_COMPLEMENT_MAX_SUM


#: L2 · 量级跳变:当拍均值 / 基线均值中位 ≥ SCALE_RATIO 或 ≤ 1 / SCALE_RATIO(基线窗内均值稳定的列才判)
SCALE_RATIO = 8.0
SCALE_STABLE_SPREAD = 3.0
#: 缺日:间隔规律的表才判(种子口径下最大间隔 ≤ GAP_REGULAR_MAX_TD 个交易日)· 数据日距今超过 DORMANT_DAYS 个自然日 = 休眠表(冻结表是设计 · 不报)
GAP_REGULAR_MAX_TD = 10
#: 种子口径缺日:至少几个历史间隔 · 众数间隔占比 ≥ GAP_REGULAR_SHARE 才算规律表
GAP_MIN_GAPS = 9
GAP_REGULAR_SHARE = 0.80
DORMANT_DAYS = 45
#: 月度快照表(列字典 `cadence: monthly`)距上一份超过这么多自然日 ⇒ 整日缺席(🔴)· 不按 DORMANT_DAYS 判休眠
#: 初值来源(2026-11-23 现查):微盘代理集 09-01 → 10-08 = 37 天(国庆)· 宽基成分 as_of 月末 + 发布 + 周一取 ≈ 38 天 ·
#: 实控人每月 1 号 ≤ 31 天 ⇒ 45 = 一个月 + 两周发布 / 长假余量
MONTHLY_MAX_AGE_DAYS = 45
#: 连续几个运行日仍越线 ⇒ 升级进处置段(日报 🔴)+ 自动转待办
ESCALATE_DAYS = 3
#: 快照 / 发现的保留天数
RETENTION_DAYS = 120
#: 单表快照 SQL 的语句超时 · 整轮墙钟预算(秒)
PER_TABLE_TIMEOUT_MS = 30_000
#: 种子回填(一次分组查询扫近 25 个数据日)的语句超时 · 失败的巨表退回「同钟点快照攒够 10 个」(实测 2026-10-31:132 表里只有 intraday_bars_daily 超 30 秒)
SEED_TIMEOUT_MS = 20_000
RUN_BUDGET_S = 420

#: 日期列候选(按优先序取表里第一个 `date` 型的)· 与审计原型 `fillhist.py` 同一把尺(132 张日表)
DATE_COLS = (
    "trade_date",
    "date",
    "as_of_date",
    "as_of",
    "snapshot_date",
    "data_date",
    "biz_date",
    "ann_date",
    "for_trade_date",
    "plan_date",
)
#: 不拍的表:本模块自己的三张账 + 逐条留痕类(行就是日志,没有「当日填充」可言)
#: ⚠️ 「写方在册但已停用」的表**不用在这里加行**:`discover_tables` 另读共用停写口径
#: `src.fetch.stopped_writers.stopped_writer_tables()`(与 08:50 夜链状态卡同一份 · 台账 #1225 ① · 11-06 筹码换源停写 ⇒
#: `chip_distribution_daily` 曾报整日缺席);这里只放「写方已**删**、注册表认不出」的表与自己的账。
EXCLUDED_TABLES = frozenset(
    {
        "column_fill_snapshot",
        "data_vitals_finding",
        "vendor_call_failure_daily",
        "alembic_version",
        # 有意停写的表(不是缺陷 · 2026-10-31 真库试跑误报):写方按拍板停用,基线还记得它每天有数 ⇒ 不排除就天天红
        "futures_position_rank_archive",  # DEC-287 G-2 · futures_position_rank_daily 停写 2026-10-13
        "option_contract_daily",  # DEC-287 G-2 / D.11 · fetch_option_chain_daily 停写 2026-10-14
        "swine_spot_archive",  # DEC-287 §6 L-7 · swine_spot_archive_daily 停写 2026-10-13 · 作业 2026-11-16 删(注册表认不出)
        "adj_factor_bridge_backup",  # DEC-230 切换一次性备份 · 2026-09-17 之后不再写
        # 重大修复 W5j(2026-11-23):`outcome_review` 里给庭买入推荐记分、写本表的那一段随夜里 executable 买腿退场删掉 ·
        # 全仓再无写方(存量只读:失败反思补充臂 · MCP query_decisions t1 读口)· 最后一行 11-17 ⇒ 不排除就从此天天整日缺席(台账 E3)
        "recommendation_outcomes",
        # 收尾 A ⑫(台账 #1447):「用没用」账作业 2026-11-23 退役(DEC-338 · W3 · `design_usage_ledger.run_design_usage_ledger` 已是空壳、
        #   作业 `enabled=False`)· 接替者 `reading_usage_ledger` 另有写方 · 存量只读 ⇒ 不排除就从 11-24 起天天整日缺席
        "design_usage_ledger",
        # 收尾 A ⑫(台账 #1450):线级竞价确认表写方随 DEC-338 竞价确认门退场删(src 里已无 INSERT · 最后一行 11-23)·
        #   竞价那一拍的读数改进线表竞价行(`line_tick_5min` 竞价三列 · `line_facts` · 不出确认结论)· 存量只读 ⇒ 不排除就天天整日缺席
        "line_auction_confirm_daily",
    }
)
#: 🔴 数据日跟外盘交易日历走的表 → 定义它交易日的那只指数(`benchmark_quotes.code`)· 回看时那只指数这天没有日线
#:   (而它之后有)⇒ 那一天是外盘休市,不当 0 行判(台账 #1436 · 2026-12-03:`us_daily_archive` 11-26 感恩节 0 行被判行数骤降)。
#:   **加一行必须写为什么**(用例钉表名还在写方里、指数码在 `benchmark_jobs.BENCHMARK_INDICES` 里)
FOREIGN_CALENDAR: dict[str, str] = {
    "us_daily_archive": "^GSPC",  # 美股日线存档 · 数据日 = 美股交易日(标普 500 日线同一套日历)
}
#: 🔴 早一拍(18:35)时按设计还没写全的表:表 → 为什么(最后一批几点落)。这一拍不判行数骤降 —— 收盘后那拍(21:50)与回看照判,
#:   所以「晚班也没补齐」仍然会报。台账 #1343(11-25 18:35 报红 · 上一条 #1268 同形):两融 09:20 早班只取到已公布的那家交易所
#:   (2,035 / 4,492 行),19:40 晚班补齐;同钟点基线里多数日子早班就全了 ⇒ 哪天早班只到一半就红一次、当晚自愈、次日销账、再复发。
#:   **加一行必须写最后一批几点落**(用例钉表名还在写方里)
SETTLES_AFTER_EARLY_SLOT: dict[str, str] = {
    "margin_detail_daily": "两融明细 · 09:20 早班取已公布的交易所 · 19:40 晚班补齐(`ifind_margin`)",
    "margin_summary_daily": "两融汇总 · 与明细同一作业同一批(明细不全时汇总按设计扣发)",
}
#: 🔴 按设计要过 N 个交易日才填得上的列:(表, 列)→ N(数据日 D 的这一列要等 D+N 的收盘数据进来才有值)·
#:   数据日距「此刻」(回看时 = 表的最新数据日)不超过 N 个交易日 ⇒ 这一列不判非空率塌陷(那是还没到期,不是塌了);
#:   过了成熟期照判 —— 成熟期长过回看窗的列,回看时另核「刚过成熟期」的那一天(`judge_lookback`)。
#:   台账 #1327 ~ #1330 / #1345(2026-11-24 ~ 25):`forward_returns_daily` 上线第二天起天天报「非空率塌陷」8 列 + 回看 3 天各 2 ~ 4 列,
#:   全是没到期的前向收益。**加一行必须核写方**(用例钉每一列在写方的列清单里 · 不许过期)
MATURE_AFTER_TD: dict[tuple[str, str], int] = {
    ("forward_returns_daily", "ret_c0_o1"): 1,
    ("forward_returns_daily", "ret_c0_c1"): 1,
    ("forward_returns_daily", "ret_o1_c1"): 1,
    ("forward_returns_daily", "o1_buyable"): 1,
    ("forward_returns_daily", "ret_c0_c3"): 3,
    ("forward_returns_daily", "ret_o1_c3"): 3,
    ("forward_returns_daily", "ret_c0_c5"): 5,
    ("forward_returns_daily", "ret_o1_c5"): 5,
}
#: 种子口径下不判的列名片段:T+1 / T+5 回填 · 结算 · 出场类列在终值里天然高填充,在「当晚那一拍」天然低填充
LAG_COLUMN_PATTERNS = (
    "t1_",
    "t3_",
    "t5_",
    "t10_",
    "t20_",
    "_t1",
    "_t5",
    "ret_t",
    "outcome",
    "filled_at",
    "entry_",
    "settle",
    "realized",
    "court_ruling",
)

_NUM_TYPES = frozenset(
    {"smallint", "integer", "bigint", "numeric", "double precision", "real", "decimal"}
)
_DISTINCT_TYPES = frozenset(
    {
        "text",
        "character varying",
        "character",
        "boolean",
        "date",
        "timestamp without time zone",
        "timestamp with time zone",
    }
)

#: 日报里一个发现的类型 → 展示用短名(顺序 = 同一列多类型命中时的优先级)
KIND_PRIORITY = (
    "zero_surge",
    "distinct_collapse",
    "fill_drop",
    "distinct_drop",
    "scale_shift",
    "rows",
    "class_rows",
    "class_short",
    "missing_day",
)
KIND_LABEL = {
    "zero_surge": "整日零值占位",
    "distinct_collapse": "取值坍缩成常量",
    "fill_drop": "非空率塌陷",
    "distinct_drop": "取值种类骤减",
    "scale_shift": "量级跳变",
    "rows": "行数骤降",
    "class_rows": "某类代码掉空",
    "class_short": "某类代码显著偏少",
    "missing_day": "整日缺席",
}
#: 黄项连续几个运行日升级(缺省 ESCALATE_DAYS · 某类代码显著偏少更快:2 日)
ESCALATE_DAYS_BY_KIND: dict[str, int] = {"class_short": CLASS_SHORT_ESCALATE_DAYS}


def escalate_days_for(kind: str) -> int:
    return ESCALATE_DAYS_BY_KIND.get(kind, ESCALATE_DAYS)


# ════════════════════════════════════════════════════════════════
# 数据结构(纯 · 不碰库)
# ════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class ColStat:
    nonnull_rate: float
    zero_rate: float | None = None
    mean: float | None = None
    distinct: int | None = None


@dataclass
class TableSnap:
    """一张表在某一拍(或某个种子数据日)的逐列统计."""

    table: str
    snap_date: date  # 同钟点快照 = 拍照日;种子 = 数据日
    data_date: date
    n: int
    cols: dict[str, ColStat] = field(default_factory=dict)


@dataclass(frozen=True)
class Finding:
    key: str  # `层:表.列:类型` / `层:表:类型`
    layer: str  # L1 / L2
    table: str
    column: str | None
    kind: str
    severity: str  # red / amber
    detail: dict[str, Any]
    data_date: date | None = None
    #: 量级跳变用的基线数据日(只给中位数复核用 · 不落账 · 不参与相等比较)
    base_dates: tuple[date, ...] = field(default=(), compare=False)


def _finite(x: Any) -> float | None:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _iqr(xs: list[float]) -> float:
    s = sorted(xs)
    if len(s) < 4:
        return max(s) - min(s) if s else 0.0
    return s[(3 * len(s)) // 4] - s[len(s) // 4]


def is_lag_column(col: str) -> bool:
    c = col.lower()
    return any(p in c for p in LAG_COLUMN_PATTERNS)


def universe_ok(hist: list[TableSnap]) -> bool:
    """稳定的全宇宙 / 板块日表:基线行数中位 ≥ 200 且逐拍几乎不变(四分位距 ≤ 10%)· 样本不足不算."""
    if len(hist) < BASELINE_MIN:
        return False
    ns = [h.n for h in hist]
    med = st.median(ns)
    return med >= UNIVERSE_MIN_N and _iqr([float(x) for x in ns]) <= UNIVERSE_N_IQR * med


def _window(hist: list[TableSnap]) -> list[TableSnap]:
    return sorted(hist, key=lambda h: h.snap_date)[-BASELINE_K:]


def make_td_lag(is_trading_day: Callable[[date], bool]) -> Callable[[date, date], int]:
    """`td_lag(a, b)` = (a, b] 里的交易日数(a ≥ b ⇒ 0)· 逐日走 · 间隔一般 < 60 天."""

    def _lag(a: date, b: date) -> int:
        if a >= b:
            return 0
        n, d = 0, a
        while d < b and n < 400:
            d += timedelta(days=1)
            if is_trading_day(d):
                n += 1
        return n

    return _lag


# ════════════════════════════════════════════════════════════════
# 判据(纯函数 · 输入历史快照 + 当拍 · 输出越线项)
# ════════════════════════════════════════════════════════════════


def _col_series(hist: list[TableSnap], col: str, attr: str) -> list[float]:
    out: list[float] = []
    for h in hist:
        c = h.cols.get(col)
        if c is None:
            continue
        v = getattr(c, attr)
        if v is not None:
            out.append(float(v))
    return out


def _pick_hist(
    same: list[TableSnap], seed: list[TableSnap], slot: str, cur: TableSnap, snap_day: date
) -> tuple[str, list[TableSnap]]:
    """表级基线选择:同钟点快照 ≥ BASELINE_MIN 用同钟点;否则收盘后那一拍用种子;否则学习中."""
    s = _window([h for h in same if h.snap_date < snap_day])
    if len(s) >= BASELINE_MIN:
        return "same_slot", s
    if slot == SLOT_FINAL:
        sd = _window([h for h in seed if h.data_date < cur.data_date])
        if len(sd) >= BASELINE_MIN:
            return "seed", sd
    return "learning", []


def judge_table(
    cur: TableSnap,
    same: list[TableSnap],
    seed: list[TableSnap],
    *,
    slot: str,
    snap_day: date,
    td_lag: Callable[[date, date], int],
    on_demand: bool = False,
    monthly: bool = False,
    mature_as_of: date | None = None,
) -> tuple[str, list[Finding]]:
    """一张表一拍的全部判据 → (基线口径, 越线项).

    `mature_as_of`:判「这一列到期没有」用的此刻(缺省 = `snap_day`;回看时传表的最新数据日)· 见 `MATURE_AFTER_TD`。

    列级再单独选基线(新加的列同钟点快照不够 ⇒ 收盘后那一拍退回种子 · 否则该列学习中)。
    `on_demand`:按需写的表(列字典 `cadence: on_demand` · 台账 #1121 ②)⇒ 不判整日缺席(没写 = 那天没有要写的事)。
    `monthly`:月度快照表(列字典 `cadence: monthly` · 台账 #1266 / #1269)⇒ 缺日改判「距上一份 > MONTHLY_MAX_AGE_DAYS 个自然日」。
    """
    mode, hist = _pick_hist(same, seed, slot, cur, snap_day)
    out: list[Finding] = []
    t = cur.table
    same_w = _window([h for h in same if h.snap_date < snap_day])
    seed_w = _window([h for h in seed if h.data_date < cur.data_date]) if slot == SLOT_FINAL else []

    # ── 缺日 · 月度快照表:只看距上一份几天(同钟点窗比一个周期短 · 滞后史判不了它的节奏)──
    age_days = (snap_day - cur.data_date).days
    if monthly and not on_demand and age_days > MONTHLY_MAX_AGE_DAYS:
        out.append(
            Finding(
                f"L1:{t}:missing_day",
                "L1",
                t,
                None,
                "missing_day",
                "red",
                {
                    "age_days": age_days,
                    "max_age_days": MONTHLY_MAX_AGE_DAYS,
                    "basis": "月度表 · 距上一份的自然日",
                },
                cur.data_date,
            )
        )
    # ── 缺日(表级 · 按表自己的历史节奏 · 按需写的表 / 月度表不走这条)──
    if not on_demand and not monthly and age_days <= DORMANT_DAYS:
        cur_lag = td_lag(cur.data_date, snap_day)
        if mode == "same_slot":
            lags = [td_lag(h.data_date, h.snap_date) for h in hist]
            mx = max(lags)
            if cur_lag > mx:
                sev = "red" if (cur_lag >= mx + 2 or (mx == 0 and universe_ok(hist))) else "amber"
                out.append(
                    Finding(
                        f"L1:{t}:missing_day",
                        "L1",
                        t,
                        None,
                        "missing_day",
                        sev,
                        {"lag_td": cur_lag, "hist_max_lag_td": mx, "basis": "同钟点滞后史"},
                        cur.data_date,
                    )
                )
        elif mode == "seed":
            dates = sorted({h.data_date for h in hist} | {cur.data_date})
            gaps = [td_lag(a, b) for a, b in zip(dates, dates[1:], strict=False)][
                -(SEED_DATES - 1) :
            ]
            if len(gaps) >= GAP_MIN_GAPS:
                g, g_n = Counter(gaps).most_common(1)[0]
                regular = 1 <= g <= GAP_REGULAR_MAX_TD and g_n / len(gaps) >= GAP_REGULAR_SHARE
                if regular and cur_lag >= g + 1:
                    out.append(
                        Finding(
                            f"L1:{t}:missing_day",
                            "L1",
                            t,
                            None,
                            "missing_day",
                            "red" if cur_lag >= g + 2 else "amber",
                            {
                                "lag_td": cur_lag,
                                "hist_max_gap_td": g,
                                "basis": "表自己的日期间隔(众数)",
                            },
                            cur.data_date,
                        )
                    )

    # ── 行数(稳定全宇宙表)──
    if mode != "learning" and universe_ok(hist):
        med = st.median([h.n for h in hist])
        if cur.n < ROWS_RATIO * med:
            out.append(
                Finding(
                    f"L1:{t}:rows",
                    "L1",
                    t,
                    None,
                    "rows",
                    "red" if cur.n < ROWS_RED_RATIO * med else "amber",
                    {"n": cur.n, "median": round(med), "basis": mode},
                    cur.data_date,
                )
            )

    # ── 列级:先选每列自己的基线(同钟点 → 种子 → 学习中)──
    for col, c in cur.cols.items():
        use, col_mode = same_w, "same_slot"
        if len(_col_series(same_w, col, "nonnull_rate")) < BASELINE_MIN:
            use, col_mode = seed_w, "seed"
            if len(_col_series(seed_w, col, "nonnull_rate")) < BASELINE_MIN:
                continue  # 学习中:新表 / 新列攒基线
        if not universe_ok(use):
            continue
        fs = _col_series(use, col, "nonnull_rate")
        base = st.median(fs)
        noisy = _iqr(fs) > FILL_NOISY_IQR
        nn_cur = c.nonnull_rate * cur.n
        # ── L1 非空率塌陷 ──
        skip_lag = col_mode == "seed" and is_lag_column(col)
        need_td = MATURE_AFTER_TD.get((t, col))
        immature = (
            need_td is not None and td_lag(cur.data_date, mature_as_of or snap_day) <= need_td
        )
        if (
            not noisy
            and not skip_lag
            and not immature
            and base >= FILL_BASE_MIN
            and c.nonnull_rate <= base - FILL_DROP
        ):
            out.append(
                Finding(
                    f"L1:{t}.{col}:fill_drop",
                    "L1",
                    t,
                    col,
                    "fill_drop",
                    "red" if base - c.nonnull_rate >= FILL_RED_DROP else "amber",
                    {
                        "fill": round(c.nonnull_rate, 3),
                        "base": round(base, 3),
                        "n": cur.n,
                        "basis": col_mode,
                    },
                    cur.data_date,
                )
            )
        # ── L2 值域(只数值列有 mean / zero_rate · distinct 在文本 / 布尔 / 日期列也有 · 坍缩判据只看数值列)──
        if c.mean is None and c.zero_rate is None:
            continue
        if nn_cur < MIN_NONNULL_FOR_L2:
            continue
        zero_ok = (t, col) in ZERO_IS_HEALTHY
        ds = _col_series(use, col, "distinct")
        if len(ds) >= BASELINE_MIN and c.distinct is not None and not zero_ok:
            base_d = st.median(ds)
            if c.distinct <= DISTINCT_COLLAPSE_MAX and base_d >= DISTINCT_BASE_MIN:
                out.append(
                    Finding(
                        f"L2:{t}.{col}:distinct_collapse",
                        "L2",
                        t,
                        col,
                        "distinct_collapse",
                        "red",
                        {"distinct": c.distinct, "base_distinct": round(base_d), "basis": col_mode},
                        cur.data_date,
                    )
                )
            else:
                ratios = [
                    (h.cols[col].distinct or 0) / max(h.cols[col].nonnull_rate * h.n, 1.0)
                    for h in use
                    if col in h.cols and h.cols[col].distinct is not None
                ]
                if len(ratios) >= BASELINE_MIN:
                    br = st.median(ratios)
                    cr = c.distinct / max(nn_cur, 1.0)
                    if br >= 0.3 and cr < DISTINCT_DROP_RATIO * br:
                        out.append(
                            Finding(
                                f"L2:{t}.{col}:distinct_drop",
                                "L2",
                                t,
                                col,
                                "distinct_drop",
                                "amber",
                                {
                                    "ratio": round(cr, 3),
                                    "base_ratio": round(br, 3),
                                    "basis": col_mode,
                                },
                                cur.data_date,
                            )
                        )
        zs = _col_series(use, col, "zero_rate")
        if (
            not zero_ok
            and not zero_is_market_driven(t, col, cur.cols)
            and c.zero_rate is not None
            and len(zs) >= BASELINE_MIN
            and c.zero_rate >= ZERO_SURGE_CUR
            and st.median(zs) <= ZERO_SURGE_BASE_MAX
        ):
            out.append(
                Finding(
                    f"L2:{t}.{col}:zero_surge",
                    "L2",
                    t,
                    col,
                    "zero_surge",
                    "red",
                    {
                        "zero_rate": round(c.zero_rate, 3),
                        "base_zero_rate": round(st.median(zs), 3),
                        "basis": col_mode,
                    },
                    cur.data_date,
                )
            )
        ms = [m for m in _col_series(use, col, "mean") if abs(m) > 1e-12]
        if c.mean is not None and abs(c.mean) > 1e-12 and len(ms) >= BASELINE_MIN:
            am = sorted(abs(m) for m in ms)
            # 基线均值与当拍均值同号才判:带正负号的收益 / 超额类列均值会围着 0 来回摆(回放:t5_alpha / ret_5d 符号翻转被判 ×0.03),
            # 那是行情不是单位错;单位错(×100 / ÷100)不会翻符号
            same_sign = all(m * c.mean > 0 for m in ms)
            if same_sign and am[-3] <= SCALE_STABLE_SPREAD * max(am[2], 1e-12):
                bm = st.median([abs(m) for m in ms])
                ratio = abs(c.mean) / bm
                # 「0 才健康」的计数列往 0 缩是改进 ⇒ 只判往上跳(缺口数暴增照报)
                # 互补计数列(台账 #1426)普涨 / 普跌日往 0 缩是行情 ⇒ 同样只判往上跳(之和不变量不成立照判)
                shrink_ok = zero_ok or zero_is_market_driven(t, col, cur.cols)
                if ratio >= SCALE_RATIO or (ratio <= 1.0 / SCALE_RATIO and not shrink_ok):
                    out.append(
                        Finding(
                            f"L2:{t}.{col}:scale_shift",
                            "L2",
                            t,
                            col,
                            "scale_shift",
                            "amber",
                            {
                                "mean": round(c.mean, 6),
                                "base_mean": round(bm, 6),
                                "ratio": round(ratio, 4),
                                "basis": col_mode,
                            },
                            cur.data_date,
                            tuple(sorted({h.data_date for h in use if col in h.cols})),
                        )
                    )
    return mode, dedupe_findings(out)


def median_scale_ratio(cur_med: float | None, base_meds: Iterable[float | None]) -> float | None:
    """量级跳变的中位数复核(纯函数 · 台账 #1121 ①):当拍中位数 / 基线逐日中位数(取绝对值)的中位 · 判不了 ⇒ None.

    均值对重尾列敏感:`t1_gene_daily.holders_chg_pct` 10-30 写方剔掉「户数 < 200 名册口径」那批极端值后均值 577 → 2.05,
    均值比判成 ÷280 的量级跳变连报 4 天,而逐日中位数始终在 −2.7 ~ −0.3 之间(表的主体没变 = 不是单位错)。
    单位错(×100 / ÷100)会把整列连同中位数一起平移 ⇒ 中位数也越线才保留这一项。
    """
    bs = [abs(float(m)) for m in base_meds if m is not None and math.isfinite(float(m))]
    if cur_med is None or not math.isfinite(cur_med) or len(bs) < BASELINE_MIN:
        return None
    bm = st.median(bs)
    if bm <= 1e-12 or abs(cur_med) <= 1e-12:
        return None  # 中位数在 0 附近(计数 / 涨跌类)⇒ 比值没意义 · 交回均值判据(不吞)
    return abs(cur_med) / bm


def keep_scale_shift(median_ratio: float | None) -> bool:
    """中位数复核结论:判不了(None)⇒ 保留(宁可报);中位数也越线 ⇒ 保留;中位数没动 ⇒ 撤(重尾 / 离群值变化)."""
    if median_ratio is None:
        return True
    return median_ratio >= SCALE_RATIO or median_ratio <= 1.0 / SCALE_RATIO


def column_medians(
    conn: Any,
    spec: TableSpec,
    col: str,
    dates: Iterable[date],
    *,
    timeout_ms: int = SEED_TIMEOUT_MS,
) -> dict[date, float | None]:
    """源表该列在给定数据日的逐日中位数(只给量级跳变复核用 · 每拍通常 0~3 列)."""
    ds = sorted(set(dates))
    if not ds:
        return {}
    q, t, dc = _qi(col), _qi(spec.table), _qi(spec.date_col)
    out: dict[date, float | None] = {}
    with _stmt_timeout(conn, timeout_ms):
        for r in conn.execute(
            f"SELECT {dc} AS d, percentile_cont(0.5) WITHIN GROUP (ORDER BY "  # noqa: S608 · 标识符来自 information_schema
            f"CASE WHEN {q}::float8 BETWEEN -1e300 AND 1e300 THEN {q}::float8 END) AS med "
            f"FROM {t} WHERE {dc} = ANY(%s) GROUP BY 1",
            (ds,),
        ).fetchall():
            d, med = (r["d"], r["med"]) if isinstance(r, dict) else (r[0], r[1])
            out[d] = _finite(med)
    return out


def confirm_scale_shifts(
    conn: Any, spec: TableSpec, cur: TableSnap, findings: list[Finding], res: dict[str, Any]
) -> list[Finding]:
    """量级跳变逐项过中位数复核 · 撤掉的记进回执 `scale_suppressed` · 复核查询失败 ⇒ 保留并记 `errors`."""
    out: list[Finding] = []
    for f in findings:
        if f.kind != "scale_shift" or not f.column or not f.base_dates:
            out.append(f)
            continue
        try:
            meds = column_medians(conn, spec, f.column, (cur.data_date, *f.base_dates))
        except Exception as e:  # noqa: BLE001 · 复核失败不吞原发现
            res["errors"][f"{spec.table}.{f.column}(median)"] = f"{type(e).__name__}: {e!s:.100}"
            out.append(f)
            continue
        ratio = median_scale_ratio(meds.get(cur.data_date), (meds.get(d) for d in f.base_dates))
        if keep_scale_shift(ratio):
            out.append(
                f
                if ratio is None
                else Finding(
                    f.key,
                    f.layer,
                    f.table,
                    f.column,
                    f.kind,
                    f.severity,
                    {**f.detail, "median_ratio": round(ratio, 4)},
                    f.data_date,
                    f.base_dates,
                )
            )
        else:
            res.setdefault("scale_suppressed", []).append(
                f"{f.key} · 均值比 {f.detail.get('ratio')} · 中位数比 {ratio:.3f}"
            )
    return out


def dedupe_findings(fs: Iterable[Finding]) -> list[Finding]:
    """同一列多类型命中只留优先级最高的一条(填充塌陷已说明问题时,不再叠一条「取值坍缩」);表级项保留."""
    best: dict[tuple[str, str | None], Finding] = {}
    for f in fs:
        if f.column is None:
            best[(f.key, None)] = f
            continue
        k = (f.table, f.column)
        cur = best.get(k)
        if cur is None or KIND_PRIORITY.index(f.kind) < KIND_PRIORITY.index(cur.kind):
            best[k] = f
    return sorted(best.values(), key=lambda x: (x.table, x.column or "", x.kind))


# ════════════════════════════════════════════════════════════════
# 连续天数 / 新增 / 升级(纯函数)
# ════════════════════════════════════════════════════════════════


def compute_streaks(present: dict[date, set[str]], run_days: list[date]) -> dict[str, int]:
    """`present[运行日]` = 该日**最后一拍**里越线的 finding_key 集合;`run_days` = 有过拍照的运行日(升序).

    返回 `{key: 截至最近运行日连续越线的运行日数}`(最近运行日里不在的键不返回 = 已恢复)。
    运行日只含交易日(job 只在交易日跑)⇒ 周末 / 假期不会打断连续。
    """
    if not run_days:
        return {}
    days = sorted(run_days)
    out: dict[str, int] = {}
    for k in present.get(days[-1], set()):
        n = 0
        for d in reversed(days):
            if k in present.get(d, set()):
                n += 1
            else:
                break
        out[k] = n
    return out


def classify_for_digest(
    findings: dict[str, Finding], streaks: dict[str, int]
) -> dict[str, list[tuple[Finding, int]]]:
    """最近一天的越线项 → 日报三类:`red`(处置)· `new`(⚠️ 观察 · 首日黄项)· `continuing`(只计数 · 黄项第 2 日)."""
    red: list[tuple[Finding, int]] = []
    new: list[tuple[Finding, int]] = []
    cont: list[tuple[Finding, int]] = []
    for k, f in findings.items():
        n = streaks.get(k, 1)
        if f.severity == "red" or n >= escalate_days_for(f.kind):
            red.append((f, n))
        elif n <= 1:
            new.append((f, n))
        else:
            cont.append((f, n))
    return {"red": red, "new": new, "continuing": cont}


# ════════════════════════════════════════════════════════════════
# 取数(只读源表 · 每表单独事务 + 语句超时)
# ════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class TableSpec:
    table: str
    date_col: str
    cols: tuple[tuple[str, str], ...]  # (列名, 类别 num / dist / plain)


def _col_class(data_type: str) -> str:
    if data_type in _NUM_TYPES:
        return "num"
    if data_type in _DISTINCT_TYPES:
        return "dist"
    return "plain"


def discover_tables(conn: Any) -> dict[str, TableSpec]:
    """public 下的基表里带 `DATE_COLS` 日期列(`date` 型)的全部表 · 列 = 除日期列外全部."""
    rows = conn.execute(
        "SELECT c.table_name, c.column_name, c.data_type FROM information_schema.columns c "
        "JOIN information_schema.tables t ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
        "WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE' "
        "ORDER BY c.table_name, c.ordinal_position"
    ).fetchall()
    by_tab: dict[str, list[tuple[str, str]]] = {}
    for r in rows:
        n, c, ty = (
            (r["table_name"], r["column_name"], r["data_type"])
            if isinstance(r, dict)
            else (r[0], r[1], r[2])
        )
        by_tab.setdefault(n, []).append((c, ty))
    out: dict[str, TableSpec] = {}
    # 写方在册且停用的表一并免判(查不成 ⇒ 空集 ⇒ 照常判 · 宁红勿漏)
    try:
        stopped = set(stopped_writer_tables())
    except Exception as e:  # noqa: BLE001 · 注册表读不成不许拖垮整轮仪表
        logger.warning(f"data_vitals · 停写表口径读取失败 · {type(e).__name__}: {e!s:.80}")
        stopped = set()
    # 台账 M052:产它的 LLM 定时任务全部停用 ⇒ 不判(只认表级键 · 启用后自动回到对账面 · 读不成 ⇒ 照常判)
    try:
        stopped |= {k for k in task_stopped_products() if "." not in k and ":" not in k}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"data_vitals · 任务停用口径读取失败 · {type(e).__name__}: {e!s:.80}")
    for n, cols in by_tab.items():
        if n in EXCLUDED_TABLES or n in stopped:
            continue
        names = dict(cols)
        dc = next((d for d in DATE_COLS if names.get(d) == "date"), None)
        if dc is None:
            continue
        spec_cols = tuple((c, _col_class(ty)) for c, ty in cols if c != dc)
        if spec_cols:
            out[n] = TableSpec(n, dc, spec_cols)
    return out


def _agg_exprs(
    cols: Iterable[tuple[str, str]], offset: int
) -> tuple[str, list[tuple[int, str, str]]]:
    """逐列聚合表达式 · 返 (SELECT 片段, [(下标, 列, 类别)])."""
    parts: list[str] = []
    meta: list[tuple[int, str, str]] = []
    for i, (c, cls) in enumerate(cols, start=offset):
        q = '"' + c.replace('"', '""') + '"'
        parts.append(f"count({q}) AS nn{i}")
        if cls == "num":
            parts.append(f"count(*) FILTER (WHERE {q} = 0) AS z{i}")
            parts.append(
                f"avg(CASE WHEN {q}::float8 BETWEEN -1e300 AND 1e300 THEN {q}::float8 END) AS m{i}"
            )
        if cls in ("num", "dist"):
            parts.append(f"count(DISTINCT {q}) AS d{i}")
        meta.append((i, c, cls))
    return ", ".join(parts), meta


_CHUNK_COLS = 60


def _row_to_cols(r: dict[str, Any], n: int, meta: list[tuple[int, str, str]]) -> dict[str, ColStat]:
    out: dict[str, ColStat] = {}
    for i, c, cls in meta:
        nn = int(r[f"nn{i}"] or 0)
        rate = nn / n if n else 0.0
        if cls == "num":
            zero = (int(r[f"z{i}"] or 0) / nn) if nn else None
            out[c] = ColStat(rate, zero, _finite(r[f"m{i}"]), int(r[f"d{i}"] or 0))
        elif cls == "dist":
            out[c] = ColStat(rate, None, None, int(r[f"d{i}"] or 0))
        else:
            out[c] = ColStat(rate)
    return out


#: 按类行数:代码列候选(按优先序)· 与读口「同义列速查」同一组
CODE_COLS = ("code", "stock_code", "fund_code", "ts_code")
_CLASS_CASE = (
    "CASE WHEN {c} ~ '^(00|20)' THEN 'sz_main' WHEN {c} ~ '^30' THEN 'chinext' "
    "WHEN {c} ~ '^(60|90)' THEN 'sh_main' WHEN {c} ~ '^68' THEN 'star' "
    "WHEN {c} ~ '^(92|43|83|87)' THEN 'bse' WHEN {c} ~ '^(15|16)' THEN 'etf_sz' "
    "WHEN {c} ~ '^(51|56|58)' THEN 'etf_sh' END"
)


def judge_class_rows(
    table: str, counts: dict[date, dict[str, int]], data_date: date
) -> list[Finding]:
    """总行数看着正常、某一类代码掉空(纯函数)· `counts[数据日][类] = 行数`.

    两融 09-17 起深市 ETF 约 250 只天天缺,只占总行数 6%,行数门(70%)与「发全」门(90%)都放行。
    参照取该类近期**最大值**而不是中位:缺口持续超过半个窗口时中位已经是 0,照中位比就看不见了(10-29 的两融 25 天里 21 天缺)。
    只判总行数稳定的全宇宙表(与行数门同一把尺)。0 行直接红;没掉到 0 的,该类自己也要稳定才判
    (回放:龙虎榜类的科创票一天 5 ~ 37 行是常态 · 总行数稳定也不算掉空)。
    """
    hist = [counts[d] for d in sorted(counts) if d < data_date][-SEED_DATES:]
    cur = counts.get(data_date)
    if cur is None or len(hist) < BASELINE_MIN:
        return []
    totals = [float(sum(h.values())) for h in hist]
    med = st.median(totals)
    if med < UNIVERSE_MIN_N or _iqr(totals) > UNIVERSE_N_IQR * med:
        return []
    out: list[Finding] = []
    for cls in sorted({k for h in hist for k in h}):
        xs = [float(h.get(cls) or 0) for h in hist]
        ref = int(max(xs))
        n = int(cur.get(cls) or 0)
        stable = _iqr(xs) <= UNIVERSE_N_IQR * st.median(xs) if st.median(xs) > 0 else False
        if ref >= CLASS_ROWS_MIN and n < CLASS_ROWS_RATIO * ref and (n == 0 or stable):
            out.append(
                Finding(
                    f"L1:{table}:class_rows:{cls}",
                    "L1",
                    table,
                    cls,
                    "class_rows",
                    "red" if n == 0 else "amber",
                    {"class": cls, "n": n, "ref_max": ref},
                    data_date,
                )
            )
            continue
        # E2 · 没跌破近期最大的一半、但明显少于该类自己的常态(东财资金流 11-23 北交所 195 / 356)· 只判该类自己很稳的 · 先黄
        base = st.median(xs)
        tight = base > 0 and _iqr(xs) <= CLASS_SHORT_STABLE_IQR * base
        if tight and base >= CLASS_ROWS_MIN and n < CLASS_SHORT_RATIO * base:
            out.append(
                Finding(
                    f"L1:{table}:class_short:{cls}",
                    "L1",
                    table,
                    cls,
                    "class_short",
                    "amber",
                    {"class": cls, "n": n, "base_median": round(base), "ratio": round(n / base, 3)},
                    data_date,
                )
            )
    return out


# ════════════════════════════════════════════════════════════════
# 回看(E1 · 纯函数):最新数据日之前的 LOOKBACK_TD 个交易日逐日再核一遍终值
# ════════════════════════════════════════════════════════════════


def drop_early_unsettled(table: str, slot: str, fs: list[Finding]) -> list[Finding]:
    """早一拍(18:35)· 按设计这时还没写全的表(`SETTLES_AFTER_EARLY_SLOT`)不报行数骤降;收盘后那拍与回看照判(纯函数)."""
    if slot == SLOT_EARLY and table in SETTLES_AFTER_EARLY_SLOT:
        return [f for f in fs if f.kind != "rows"]
    return fs


def lookback_days(
    latest: date, td_lag: Callable[[date, date], int], n: int = LOOKBACK_TD
) -> list[date]:
    """最新数据日之前的 n 个交易日(升序)· 交易日 ⇔ (d−1, d] 里有一个交易日 · 最多往前走 30 个自然日(长假)."""
    out: list[date] = []
    d = latest
    for _ in range(30):
        if len(out) >= n:
            break
        d -= timedelta(days=1)
        if td_lag(d - timedelta(days=1), d) == 1:
            out.append(d)
    return sorted(out)


def is_daily_table(dates: Iterable[date], td_lag: Callable[[date, date], int]) -> bool:
    """表自己的数据日间隔众数 = 1 个交易日且占比 ≥ GAP_REGULAR_SHARE(与种子口径缺日同一把尺)· 只有这类表回看时缺一天才当 0 行."""
    ds = sorted(set(dates))
    gaps = [td_lag(a, b) for a, b in zip(ds, ds[1:], strict=False)]
    if len(gaps) < GAP_MIN_GAPS:
        return False
    g, g_n = Counter(gaps).most_common(1)[0]
    return g == 1 and g_n / len(gaps) >= GAP_REGULAR_SHARE


def tag_lookback(f: Finding, day: date) -> Finding:
    """回看日的越线项:键带 `@日期`(与最新一天同类项分开计连续天数)· `detail.lookback_day` · 数据日 = 那一天."""
    return Finding(
        f"{f.key}@{day.isoformat()}",
        f.layer,
        f.table,
        f.column,
        f.kind,
        f.severity,
        {**f.detail, "lookback_day": day.isoformat()},
        day,
        f.base_dates,
    )


def foreign_market_days(conn: Any, table: str, latest: date) -> set[date] | None:
    """`FOREIGN_CALENDAR` 里的表 ⇒ 那只指数近 60 天有日线的日子;别的表 / 读不成 ⇒ None(照 A 股日历判)."""
    code = FOREIGN_CALENDAR.get(table)
    if code is None:
        return None
    if code == "^GSPC":
        # 🔴 批 1 评审建议 1:美股交易日按 NYSE 规则日历判(`src/core/us_calendar`)· 不拿「当天有没有标普日线」反推
        #    —— 反推会把同源断供(标普那天也没落)当成休市而静默跳过;日历判的是真休市,断供照红
        from src.core.us_calendar import is_us_trading_day

        lo, hi = latest - timedelta(days=60), latest + timedelta(days=7)
        return {
            lo + timedelta(days=i)
            for i in range((hi - lo).days + 1)
            if is_us_trading_day(lo + timedelta(days=i))
        }
    try:
        rows = conn.execute(
            "SELECT trade_date FROM benchmark_quotes WHERE code = %s AND trade_date BETWEEN %s AND %s "
            "AND close IS NOT NULL",
            (code, latest - timedelta(days=60), latest + timedelta(days=7)),
        ).fetchall()
    except Exception as e:  # noqa: BLE001 · 读不成 ⇒ 照 A 股日历判(宁红勿漏)
        logger.warning(f"data_vitals · {table} 外盘日历读不成 · {type(e).__name__}: {e!s:.80}")
        return None
    out = {(r["trade_date"] if isinstance(r, dict) else r[0]) for r in rows}
    return out or None


def lookback_eligible(same: list[TableSnap], seed: list[TableSnap], snap_day: date) -> bool:
    """值不值得回看(省一次历史查询):行数 / 非空率两类判据只在稳定全宇宙表上判 ⇒ 同钟点快照或种子里它是稳定全宇宙表才回看."""
    return universe_ok(_window([h for h in same if h.snap_date < snap_day])) or universe_ok(
        _window(seed)
    )


def judge_lookback(
    table: str,
    hist: list[TableSnap],
    latest: date,
    *,
    td_lag: Callable[[date, date], int],
    class_counts: dict[date, dict[str, int]] | None = None,
    market_days: set[date] | None = None,
) -> list[Finding]:
    """回看(纯函数)· `hist` = 表自己近期各数据日的**终值**(`history_by_date` · snap_date = data_date).

    `market_days`(`FOREIGN_CALENDAR` 的表才给 · 外盘那只指数有日线的日子):回看日不在里面、而它之后有日线 ⇒ 外盘休市,跳过不判
    (台账 #1436);那只指数自己还没到这天(拿不准)⇒ 照判。

    对最新数据日之前的 LOOKBACK_TD 个交易日逐日:当拍 = 那天的终值(日频表那天一行没有 ⇒ 0 行);基线 = 那天**之前**的终值
    (种子口径 · 近 BASELINE_K 个数据日中位 · T+1 回填列不判)· 只留 LOOKBACK_KINDS · 再按类行数(两档)。
    不是日频的表(间隔众数 ≠ 1 个交易日)不回看:缺一天对它不是洞。
    """
    by_day = {h.data_date: h for h in hist}
    if not is_daily_table([d for d in by_day if d <= latest], td_lag):
        return []
    out: list[Finding] = []
    days = lookback_days(latest, td_lag)
    if market_days:
        last_known = max(market_days)
        days = [p for p in days if p in market_days or p >= last_known]
    for p in days:
        prior = [h for h in hist if h.data_date < p]
        cur = by_day.get(p) or TableSnap(table, p, p, 0, {})
        _m, fs = judge_table(
            cur,
            [],
            prior,
            slot=SLOT_FINAL,
            snap_day=p,
            td_lag=td_lag,
            on_demand=True,
            mature_as_of=latest,
        )
        picked = [f for f in fs if f.kind in LOOKBACK_KINDS]
        if class_counts:
            picked += judge_class_rows(table, class_counts, p)
        out.extend(tag_lookback(f, p) for f in picked)
    # 成熟期长过回看窗的列:另核「刚过成熟期」的那一天(距最新数据日 N+1 个交易日)· 只取这几列的非空率塌陷
    for need in sorted({n for (tb, _c), n in MATURE_AFTER_TD.items() if tb == table}):
        p2 = next((d for d in sorted(by_day) if d < latest and td_lag(d, latest) == need + 1), None)
        if p2 is None or p2 in days:
            continue
        _m, fs = judge_table(
            by_day[p2],
            [],
            [h for h in hist if h.data_date < p2],
            slot=SLOT_FINAL,
            snap_day=p2,
            td_lag=td_lag,
            on_demand=True,
            mature_as_of=latest,
        )
        out.extend(
            tag_lookback(f, p2)
            for f in fs
            if f.kind == "fill_drop" and MATURE_AFTER_TD.get((table, f.column or "")) == need
        )
    return out


def class_row_counts(
    conn: Any, spec: TableSpec, today: date, *, timeout_ms: int = SEED_TIMEOUT_MS
) -> dict[date, dict[str, int]] | None:
    """表自己最近约 70 个自然日按类的逐日**代码数**(不是行数 · 台账 #1346)· 表没有代码列 ⇒ None."""
    names = {c for c, _ in spec.cols}
    code = next((c for c in CODE_COLS if c in names), None)
    if code is None:
        return None
    k = _CLASS_CASE.format(c=_qi(code))
    dc = _qi(spec.date_col)
    out: dict[date, dict[str, int]] = {}
    with _stmt_timeout(conn, timeout_ms):
        for r in conn.execute(
            # 🔴 台账 #1346(2026-11-26):数**代码数**不数行数 —— 一只票一天多行的表(红旗表:代码 × 红旗种类)种类一变,
            #    各类行数同比例变(11-24 红旗 18 种 → 14 种 ⇒ 五类行数齐降到 0.778,代码 5,587 只一只没少),
            #    「某类代码偏少」报的却是行。一只票一天一行的表两种数法相等。
            f"SELECT {dc} AS d, {k} AS k, count(DISTINCT {_qi(code)}) AS n FROM {_qi(spec.table)} "  # noqa: S608 · 标识符来自 information_schema
            f"WHERE {dc} <= %s::date AND {dc} >= %s::date - 70 GROUP BY 1, 2",
            (today, today),
        ).fetchall():
            d, cls, n = (r["d"], r["k"], r["n"]) if isinstance(r, dict) else r
            day = out.setdefault(d, {})
            if cls is not None:
                day[cls] = int(n)
    return out


def _qi(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@contextmanager
def _stmt_timeout(conn: Any, timeout_ms: int) -> Iterator[None]:
    """一个保存点 + 语句超时:块内任何一句超过 `timeout_ms` ⇒ QueryCanceled 抛出、保存点回滚,外层事务仍可用;
    正常退出时把超时设置**还原**(`SET LOCAL` 在保存点释放后仍留在外层事务里 ⇒ 不还原会把这一表的 30 秒线泄漏给后面所有语句)."""
    with conn.transaction():
        r = conn.execute("SELECT current_setting('statement_timeout') AS v").fetchone()
        prev = r["v"] if isinstance(r, dict) else r[0]
        conn.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
        yield
        conn.execute("SELECT set_config('statement_timeout', %s, true)", (prev,))


def snapshot_table(
    conn: Any, spec: TableSpec, today: date, *, timeout_ms: int = PER_TABLE_TIMEOUT_MS
) -> TableSnap | None:
    """这张表**最新数据日**(不晚于 today)的逐列统计 · 表空 / 无不晚于 today 的行 ⇒ None."""
    t, dc = _qi(spec.table), _qi(spec.date_col)
    with _stmt_timeout(conn, timeout_ms):
        r = conn.execute(
            f"SELECT max({dc}) AS d FROM {t} WHERE {dc} <= %s::date", (today,)
        ).fetchone()
        d = (r["d"] if isinstance(r, dict) else r[0]) if r else None
        if d is None:
            return None
        cols: dict[str, ColStat] = {}
        n = 0
        for k in range(0, len(spec.cols), _CHUNK_COLS):
            chunk = spec.cols[k : k + _CHUNK_COLS]
            sel, meta = _agg_exprs(chunk, k)
            row = conn.execute(
                f"SELECT count(*) AS n, {sel} FROM {t} WHERE {dc} = %s::date",  # noqa: S608 · 标识符来自 information_schema
                (d,),
            ).fetchone()
            row = dict(row) if isinstance(row, dict) else row
            n = int(row["n"])
            cols.update(_row_to_cols(row, n, meta))
    return TableSnap(spec.table, today, d, n, cols)


def history_by_date(
    conn: Any,
    spec: TableSpec,
    cols: tuple[tuple[str, str], ...],
    today: date,
    *,
    n_dates: int = SEED_DATES,
    window_days: int = 70,
    timeout_ms: int = PER_TABLE_TIMEOUT_MS,
) -> list[TableSnap]:
    """表自己最近 `n_dates` 个数据日的逐列统计(一次分组查询)· 种子与回放共用 · `snap_date = data_date`."""
    t, dc = _qi(spec.table), _qi(spec.date_col)
    out: dict[date, TableSnap] = {}
    with _stmt_timeout(conn, timeout_ms):
        ds = [
            (r["d"] if isinstance(r, dict) else r[0])
            for r in conn.execute(
                f"SELECT {dc} AS d FROM {t} WHERE {dc} <= %s::date AND {dc} >= %s::date - %s "  # noqa: S608
                f"GROUP BY 1 ORDER BY 1 DESC LIMIT %s",
                (today, today, window_days, n_dates),
            ).fetchall()
        ]
        if not ds:
            return []
        for k in range(0, len(cols), _CHUNK_COLS):
            chunk = cols[k : k + _CHUNK_COLS]
            sel, meta = _agg_exprs(chunk, k)
            for row in conn.execute(
                f"SELECT {dc} AS d, count(*) AS n, {sel} FROM {t} WHERE {dc} = ANY(%s) GROUP BY 1",  # noqa: S608
                (ds,),
            ).fetchall():
                row = dict(row) if isinstance(row, dict) else row
                d = row["d"]
                snap = out.setdefault(d, TableSnap(spec.table, d, d, int(row["n"])))
                snap.cols.update(_row_to_cols(row, int(row["n"]), meta))
    return sorted(out.values(), key=lambda s: s.snap_date)


def fill_history_by_date(
    conn: Any,
    spec: TableSpec,
    latest: date,
    *,
    n_dates: int,
    window_days: int = 70,
    timeout_ms: int = SEED_TIMEOUT_MS,
) -> list[TableSnap]:
    """回看用的轻量终值史:最近 `n_dates` 个数据日(不晚于 `latest`)的逐日行数 + 逐列非空数 · 一次分组查询.

    只要行数与非空率(回看只判行数骤降 / 非空率塌陷 / 按类行数),不算 distinct / 均值 / 零值 —— `count(DISTINCT …)` 是种子查询的大头
    (生产只读实测 2026-11-23:全量种子口径 34 个数据日 124 表 219 秒,`redflag_daily` 一张 44 秒);ColStat 只填 nonnull_rate ⇒ L2 判据自然跳过。
    """
    t, dc = _qi(spec.table), _qi(spec.date_col)
    cols = list(spec.cols)
    out: dict[date, TableSnap] = {}
    with _stmt_timeout(conn, timeout_ms):
        ds = [
            (r["d"] if isinstance(r, dict) else r[0])
            for r in conn.execute(
                f"SELECT {dc} AS d FROM {t} WHERE {dc} <= %s::date AND {dc} >= %s::date - %s "  # noqa: S608 · 标识符来自 information_schema
                f"GROUP BY 1 ORDER BY 1 DESC LIMIT %s",
                (latest, latest, window_days, n_dates),
            ).fetchall()
        ]
        if not ds:
            return []
        for k in range(0, len(cols), _CHUNK_COLS * 3):
            chunk = cols[k : k + _CHUNK_COLS * 3]
            sel = ", ".join(f"count({_qi(c)}) AS nn{i}" for i, (c, _cls) in enumerate(chunk))
            for row in conn.execute(
                f"SELECT {dc} AS d, count(*) AS n, {sel} FROM {t} WHERE {dc} = ANY(%s) GROUP BY 1",  # noqa: S608
                (ds,),
            ).fetchall():
                vals = (
                    list(row.values()) if isinstance(row, dict) else list(row)
                )  # d, n, nn0, nn1, …
                d, n = vals[0], int(vals[1])
                snap = out.setdefault(d, TableSnap(spec.table, d, d, n))
                for i, (c, _cls) in enumerate(chunk):
                    snap.cols[c] = ColStat(int(vals[2 + i] or 0) / n if n else 0.0)
    return sorted(out.values(), key=lambda s: s.snap_date)


# ════════════════════════════════════════════════════════════════
# 落账读写
# ════════════════════════════════════════════════════════════════

_INSERT_SNAP = """
INSERT INTO column_fill_snapshot
  (table_name, column_name, slot, snap_date, data_date, n_rows, nonnull_rate, zero_rate, mean_val, n_distinct)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (table_name, column_name, slot, snap_date) DO UPDATE SET
  data_date = EXCLUDED.data_date, snapped_at = now(), n_rows = EXCLUDED.n_rows,
  nonnull_rate = EXCLUDED.nonnull_rate, zero_rate = EXCLUDED.zero_rate,
  mean_val = EXCLUDED.mean_val, n_distinct = EXCLUDED.n_distinct
"""

_INSERT_FINDING = """
INSERT INTO data_vitals_finding
  (run_day, slot, finding_key, layer, table_name, column_name, kind, severity, data_date, detail)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
ON CONFLICT (run_day, slot, finding_key) DO UPDATE SET
  severity = EXCLUDED.severity, data_date = EXCLUDED.data_date, detail = EXCLUDED.detail, created_at = now()
"""


def snap_rows(snap: TableSnap, slot: str) -> list[tuple[Any, ...]]:
    return [
        (
            snap.table,
            c,
            slot,
            snap.snap_date,
            snap.data_date,
            snap.n,
            cs.nonnull_rate,
            cs.zero_rate,
            cs.mean,
            cs.distinct,
        )
        for c, cs in snap.cols.items()
    ]


def write_snaps(conn: Any, snaps: Iterable[TableSnap], slot: str) -> int:
    rows = [r for s in snaps for r in snap_rows(s, slot)]
    if rows:
        with conn.cursor() as cur:
            cur.executemany(_INSERT_SNAP, rows)
    return len(rows)


def write_findings(conn: Any, run_day: date, slot: str, findings: Iterable[Finding]) -> int:
    rows = [
        (
            run_day,
            slot,
            f.key,
            f.layer,
            f.table,
            f.column,
            f.kind,
            f.severity,
            f.data_date,
            json.dumps(f.detail, ensure_ascii=False, default=str),
        )
        for f in findings
    ]
    if rows:
        with conn.cursor() as cur:
            cur.executemany(_INSERT_FINDING, rows)
    return len(rows)


def load_history(
    conn: Any, slot: str, today: date, *, days_back: int = 110
) -> tuple[dict[str, list[TableSnap]], dict[str, list[TableSnap]]]:
    """同钟点快照与种子 → `({表: [TableSnap…]}, {表: [TableSnap…]})` · 一次查询."""
    rows = conn.execute(
        "SELECT table_name, column_name, slot, snap_date, data_date, n_rows, nonnull_rate, zero_rate, mean_val, n_distinct "
        "FROM column_fill_snapshot WHERE slot IN (%s, %s) AND snap_date >= %s::date - %s AND snap_date <= %s::date",
        (slot, SLOT_SEED, today, days_back, today),
    ).fetchall()
    same: dict[tuple[str, date], TableSnap] = {}
    seed: dict[tuple[str, date], TableSnap] = {}
    for r in rows:
        r = (
            r
            if isinstance(r, dict)
            else dict(
                zip(
                    (
                        "table_name",
                        "column_name",
                        "slot",
                        "snap_date",
                        "data_date",
                        "n_rows",
                        "nonnull_rate",
                        "zero_rate",
                        "mean_val",
                        "n_distinct",
                    ),
                    r,
                    strict=False,
                )
            )
        )
        bucket = seed if r["slot"] == SLOT_SEED else same
        k = (r["table_name"], r["snap_date"])
        snap = bucket.setdefault(
            k, TableSnap(r["table_name"], r["snap_date"], r["data_date"], int(r["n_rows"]))
        )
        snap.cols[r["column_name"]] = ColStat(
            float(r["nonnull_rate"]),
            _finite(r["zero_rate"]),
            _finite(r["mean_val"]),
            None if r["n_distinct"] is None else int(r["n_distinct"]),
        )
    by_same: dict[str, list[TableSnap]] = {}
    by_seed: dict[str, list[TableSnap]] = {}
    for (t, _d), s in same.items():
        by_same.setdefault(t, []).append(s)
    for (t, _d), s in seed.items():
        by_seed.setdefault(t, []).append(s)
    return by_same, by_seed


def load_recent_findings(
    conn: Any, upto_day: date, *, days_back: int = 14
) -> tuple[dict[date, dict[str, set[str]]], dict[date, list[str]]]:
    """最近运行日的越线项 → (`{运行日: {slot: {finding_key}}}`, `{运行日: [有拍照的 slot]}`)."""
    fr = conn.execute(
        "SELECT run_day, slot, finding_key FROM data_vitals_finding WHERE run_day <= %s::date AND run_day >= %s::date - %s",
        (upto_day, upto_day, days_back),
    ).fetchall()
    rr = conn.execute(
        "SELECT DISTINCT snap_date, slot FROM column_fill_snapshot "
        "WHERE slot IN ('1835','2150') AND snap_date <= %s::date AND snap_date >= %s::date - %s",
        (upto_day, upto_day, days_back),
    ).fetchall()
    findings: dict[date, dict[str, set[str]]] = {}
    for r in fr:
        d, s, k = (r["run_day"], r["slot"], r["finding_key"]) if isinstance(r, dict) else r
        findings.setdefault(d, {}).setdefault(s, set()).add(k)
    runs: dict[date, list[str]] = {}
    for r in rr:
        d, s = (r["snap_date"], r["slot"]) if isinstance(r, dict) else r
        runs.setdefault(d, []).append(s)
    return findings, runs


def last_slot_present(
    findings: dict[date, dict[str, set[str]]], runs: dict[date, list[str]]
) -> tuple[dict[date, set[str]], list[date]]:
    """每个运行日取**最后一拍**(21:50 优先 · 否则 18:35)的越线键集合 → `compute_streaks` 的输入."""
    present: dict[date, set[str]] = {}
    days = sorted(runs)
    for d in days:
        slot = SLOT_FINAL if SLOT_FINAL in runs[d] else SLOT_EARLY
        present[d] = set(findings.get(d, {}).get(slot, set()))
    return present, days


# ════════════════════════════════════════════════════════════════
# 一轮运行
# ════════════════════════════════════════════════════════════════


def on_demand_tables() -> frozenset[str]:
    """列字典里 `cadence: on_demand` 的表(按需写 · 不判整日缺席 · 台账 #1121 ②)· 读不成 ⇒ 空集 + 日志(照旧判,不静默豁免)."""
    try:
        from src.core.data_dictionary import on_demand_tables as _odt

        return _odt()
    except Exception as e:  # noqa: BLE001 · 字典读坏不拖整轮
        logger.warning(f"data_vitals · 读列字典 cadence 失败(本轮不豁免按需写表)· {e!s:.120}")
        return frozenset()


def monthly_tables() -> frozenset[str]:
    """列字典里 `cadence: monthly` 的表(月度快照 · 按距上一份自然日判缺席 · 台账 #1266 / #1269)· 读不成 ⇒ 空集 + 日志(照旧判)."""
    try:
        from src.core.data_dictionary import monthly_tables as _mt

        return _mt()
    except Exception as e:  # noqa: BLE001 · 字典读坏不拖整轮
        logger.warning(f"data_vitals · 读列字典 cadence 失败(本轮月度表照日表判)· {e!s:.120}")
        return frozenset()


def _default_td_lag() -> Callable[[date, date], int]:
    from src.calendar import trade_calendar as tc

    def _is_td(d: date) -> bool:
        try:
            if not tc._CALENDAR_IN_MEMORY:
                tc.load_calendar_into_memory([d.year, d.year - 1])
            return bool(tc.is_trading_day(d))
        except Exception:  # noqa: BLE001 · 日历读不到 ⇒ 按周历(宁可多算一天滞后也不让探测器停摆)
            return d.weekday() < 5

    return make_td_lag(_is_td)


def run_data_vitals(
    slot: str,
    today: date | None = None,
    *,
    write: bool = True,
    file_pending: bool = True,
    tables: Iterable[str] | None = None,
    budget_s: float = RUN_BUDGET_S,
    td_lag: Callable[[date, date], int] | None = None,
) -> dict[str, Any]:
    """拍一拍 → 判 → 落账 → 升级项转待办 · 返回回执(进 job 返回值 / 日志)."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    d0 = today or today_cn()
    td = td_lag or _default_td_lag()
    t_start = time.monotonic()
    res: dict[str, Any] = {
        "slot": slot,
        "date": d0.isoformat(),
        "tables": 0,
        "cols": 0,
        "learning_tables": 0,
        "dormant_tables": 0,
        "empty_tables": 0,
        "seeded_cols": 0,
        "findings": 0,
        "red": 0,
        "skipped_budget": [],
        "errors": {},
    }
    snaps: list[TableSnap] = []
    seeds_all: list[TableSnap] = []
    findings: list[Finding] = []
    on_demand = on_demand_tables()
    monthly = monthly_tables()
    lb_queue: list[tuple[str, TableSpec, date, dict[date, dict[str, int]] | None]] = []
    with db_session() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        specs = discover_tables(conn)
        if tables is not None:
            want = set(tables)
            specs = {k: v for k, v in specs.items() if k in want}
        by_same, by_seed = load_history(conn, slot, d0)
        for name, spec in sorted(specs.items()):
            if time.monotonic() - t_start > budget_s:
                res["skipped_budget"].append(name)
                continue
            try:
                cur = snapshot_table(conn, spec, d0)
            except Exception as e:  # noqa: BLE001 · 单表超时 / 报错不拖整轮
                res["errors"][name] = f"{type(e).__name__}: {e!s:.100}"
                continue
            if cur is None:
                res["empty_tables"] += 1
                continue
            res["tables"] += 1
            res["cols"] += len(cur.cols)
            # 月度表不判休眠:两个月没有新的一份 = 写方停了(judge_table 按距上一份判红)
            if (d0 - cur.data_date).days > DORMANT_DAYS and name not in monthly:
                res["dormant_tables"] += 1
                snaps.append(cur)
                continue
            snaps.append(cur)
            same = by_same.get(name, [])
            seed = by_seed.get(name, [])
            # 缺基线的列 ⇒ 从表自己的历史日回填种子(同钟点快照不足 ∧ 种子不足)· 种子只在收盘后那拍当基线用 ⇒ 只在 21:50 那拍回填
            # (18:35 拍没有种子也只是学习中 · 不为它白扫一遍历史)
            need = tuple(
                (c, k)
                for c, k in spec.cols
                if slot == SLOT_FINAL
                and len([1 for h in same if c in h.cols and h.snap_date < d0]) < BASELINE_MIN
                and len([1 for h in seed if c in h.cols]) < BASELINE_MIN
            )
            if need:
                try:
                    got = history_by_date(conn, spec, need, d0, timeout_ms=SEED_TIMEOUT_MS)
                except Exception as e:  # noqa: BLE001 · 巨表(实测 `intraday_bars_daily` 30 秒超时)种子失败 ⇒ 学习 10 拍同钟点快照后自然有基线
                    res["errors"][f"{name}(seed)"] = f"{type(e).__name__}: {e!s:.100}"
                    got = []
                seeds_all.extend(got)
                res["seeded_cols"] += len(need) if got else 0
                merged: dict[date, TableSnap] = {h.snap_date: h for h in seed}
                for g in got:
                    m = merged.setdefault(
                        g.snap_date, TableSnap(g.table, g.snap_date, g.data_date, g.n)
                    )
                    m.cols.update(g.cols)
                seed = sorted(merged.values(), key=lambda s: s.snap_date)
            mode, fs = judge_table(
                cur,
                same,
                seed,
                slot=slot,
                snap_day=d0,
                td_lag=td,
                on_demand=name in on_demand,
                monthly=name in monthly,
            )
            fs = drop_early_unsettled(name, slot, fs)
            if mode == "learning":
                res["learning_tables"] += 1
            if any(f.kind == "scale_shift" for f in fs):
                fs = confirm_scale_shifts(conn, spec, cur, fs, res)
            findings.extend(fs)
            # 按类行数只在收盘后那拍判(18:35 晚间批的表当日还没写全 · 读的是源表终值 · 不占同钟点基线)
            cc: dict[date, dict[str, int]] | None = None
            if slot == SLOT_FINAL and cur.n >= UNIVERSE_MIN_N:
                try:
                    cc = class_row_counts(conn, spec, d0)
                except Exception as e:  # noqa: BLE001 · 单表超时不拖整轮
                    res["errors"][f"{name}(class)"] = f"{type(e).__name__}: {e!s:.100}"
                    cc = None
                if cc:
                    findings.extend(judge_class_rows(name, cc, cur.data_date))
            # E1 回看:收盘后那拍 · 稳定全宇宙的日频表 · 月度 / 按需写表不回看 · 排到主判据全部跑完之后(不挤占主判据的墙钟预算)
            if (
                slot == SLOT_FINAL
                and name not in monthly
                and name not in on_demand
                and lookback_eligible(same, seed, d0)
            ):
                lb_queue.append((name, spec, cur.data_date, cc))
        res["lookback_tables"] = 0
        for name, spec, latest, cc in lb_queue:
            if time.monotonic() - t_start > budget_s:
                res.setdefault("lookback_skipped_budget", []).append(name)
                continue
            try:
                lb_hist = fill_history_by_date(
                    conn, spec, latest, n_dates=BASELINE_K + LOOKBACK_TD + 1
                )
            except Exception as e:  # noqa: BLE001 · 巨表超时 ⇒ 本轮这张表不回看(回执点名)
                res["errors"][f"{name}(lookback)"] = f"{type(e).__name__}: {e!s:.100}"
                continue
            if lb_hist:
                res["lookback_tables"] += 1
                findings.extend(
                    judge_lookback(
                        name,
                        lb_hist,
                        latest,
                        td_lag=td,
                        class_counts=cc,
                        market_days=foreign_market_days(conn, name, latest),
                    )
                )
        conn.rollback()
    res["findings"] = len(findings)
    res["red"] = sum(1 for f in findings if f.severity == "red")
    res["elapsed_s"] = round(time.monotonic() - t_start, 1)
    res["_findings"] = findings  # 手动跑与当晚自动补数都读它(`_job` 返回前剔掉)
    if not write:
        return res
    with db_session() as conn:
        write_snaps(conn, snaps, slot)
        write_snaps(conn, seeds_all, SLOT_SEED)
        # 同一运行日同一拍重跑:先清这一拍旧的越线项再写(修好的项不留尸)
        conn.execute("DELETE FROM data_vitals_finding WHERE run_day = %s AND slot = %s", (d0, slot))
        write_findings(conn, d0, slot, findings)
        conn.execute(
            "DELETE FROM column_fill_snapshot WHERE snap_date < %s::date - %s", (d0, RETENTION_DAYS)
        )
        conn.execute(
            "DELETE FROM data_vitals_finding WHERE run_day < %s::date - %s", (d0, RETENTION_DAYS)
        )
        escalated = _escalated_items(conn, d0, slot, findings)
    res["escalated"] = len(escalated)
    # 第三轮评审低 1:被中位数复核撤掉的量级跳变不进发现账 ⇒ 落一个小状态文件给 18:20 日报印个数(让人知道有这一类被撤)
    save_scale_suppressed(d0, slot, list(res.get("scale_suppressed") or []))
    # 🔴 台账 #1387(2026-12-03 · 路 E E-4):只有收盘后那拍(21:50)转待办 —— 18:35 早拍按设计不当基线,晚到的表
    #   (19:25 本地估值复算 · 19:47 晚间补跑)在早拍那一刻本来就没写全;周五 / 停机前一天 21:50 落停机窗时早拍成了当天唯一一拍,
    #   11-06 / 11-13 / 11-27 三个周五各登了一批「塌陷」。早拍的越线照记发现账、照进日报(观察),那一天的数据由
    #   复市日收盘后那拍的回看(`judge_lookback` · 带 @日期)再判、再转待办。
    if file_pending and escalated and slot == SLOT_FINAL:
        res["filed"] = file_escalations(escalated, d0)
    elif escalated:
        res["filed"] = 0
        res["early_slot_not_filed"] = len(escalated)
    logger.info(
        f"data_vitals · { ({k: v for k, v in res.items() if k not in ('errors', 'skipped_budget')}) }"
    )
    return res


def _escalated_items(
    conn: Any, d0: date, slot: str, findings: list[Finding]
) -> list[tuple[Finding, int]]:
    """本拍越线项里要进处置的(红 ∨ 连续 ≥ 3 日)· 连续天数按「每个运行日最后一拍」数(本拍是当日最后一拍才算数)."""
    if not findings:
        return []
    fr, runs = load_recent_findings(conn, d0)
    present, days = last_slot_present(fr, runs)
    streaks = compute_streaks(present, days)
    by_key = {f.key: f for f in findings}
    cls = classify_for_digest(by_key, {k: streaks.get(k, 1) for k in by_key})
    return [(f, n) for f, n in cls["red"] if worth_filing(f, n)]


def lookback_of(f: Finding) -> str:
    """回看日越线项 ⇒ 被回看的那一天(ISO)· 最新一天的项 ⇒ ''."""
    return str(f.detail.get("lookback_day") or "")


def worth_filing(f: Finding, streak: int) -> bool:
    """红项里哪些自动转待办:填充 / 行数 / 零值 / 取值坍缩这类强信号首日就转;**整日缺席**靠间隔众数推断节奏、
    冻结的备份 / 归档表(`adj_factor_bridge_backup` 滞后 25 个交易日 · 首夜实测)会误红 ⇒ 连续 ≥ ESCALATE_DAYS 个运行日才转(日报照红)."""
    return f.kind != "missing_day" or streak >= ESCALATE_DAYS


def file_escalations(items: list[tuple[Finding, int]], d0: date) -> int:
    """升级项 ⇒ 自动转 `pending_work` 机器待办(同一表同一类型一条 · 回看日另起一条 · 幂等 · 人判 dropped 不再登)."""
    groups: dict[tuple[str, str, str], list[tuple[Finding, int]]] = {}
    for f, n in items:
        groups.setdefault((f.table, f.kind, lookback_of(f)), []).append((f, n))
    filed = 0
    try:
        from src.db.pending_work import file_machine_defect
        from src.db.pool import db_session

        with db_session() as conn:
            for (t, kind, lb), grp in sorted(groups.items()):
                cols = [f.column for f, _ in grp if f.column]
                mx = max(n for _, n in grp)
                title = (
                    f"数据完整性 · `{t}` "
                    + (f"回看 {lb} 那一天 · " if lb else "")
                    + KIND_LABEL.get(kind, kind)
                    + (f"({len(cols)} 列:{', '.join(cols[:8])})" if cols else "")
                    + f" · 已连续 {mx} 个运行日"
                )
                evidence = f"{d0} · " + " | ".join(
                    f"{f.column or '(表级)'} {_detail_text(f)}" for f, _ in grp[:12]
                )
                got = file_machine_defect(
                    conn,
                    job="data_vitals",
                    key=f"{t}:{kind}" + (f"@{lb}" if lb else ""),
                    title=title,
                    evidence=evidence,
                    first_seen=d0,
                )
                if got.get("action") in ("created", "reopened"):
                    filed += 1
    except Exception as e:  # noqa: BLE001 · 出口失败 ⇒ 日报照印 + 日志留痕
        logger.warning(f"data_vitals · 转待办失败 · {type(e).__name__}: {e!s:.120}")
    return filed


def _detail_text(f: Finding) -> str:
    d = f.detail
    if f.kind == "fill_drop":
        return f"非空率 {d.get('fill', 0):.0%} vs 基线 {d.get('base', 0):.0%}"
    if f.kind == "rows":
        return f"行数 {d.get('n')} vs 中位 {d.get('median')}"
    if f.kind == "class_rows":
        return f"{d.get('class')} 当日 {d.get('n')} 行 vs 近期最大 {d.get('ref_max')} 行"
    if f.kind == "class_short":
        return f"{d.get('class')} 当日 {d.get('n')} 行 vs 近期中位 {d.get('base_median')} 行(×{d.get('ratio')})"
    if f.kind == "missing_day":
        if d.get("age_days") is not None:
            return f"月度表距上一份 {d.get('age_days')} 天(上限 {d.get('max_age_days')} 天)"
        return f"到数滞后 {d.get('lag_td')} 个交易日(历史最大 {d.get('hist_max_lag_td', d.get('hist_max_gap_td'))})"
    if f.kind == "distinct_collapse":
        return f"取值只剩 {d.get('distinct')} 种(基线 {d.get('base_distinct')})"
    if f.kind == "distinct_drop":
        return f"取值种类占比 {d.get('ratio')} vs {d.get('base_ratio')}"
    if f.kind == "zero_surge":
        return f"零值占 {d.get('zero_rate', 0):.0%}(基线 {d.get('base_zero_rate', 0):.0%})"
    if f.kind == "scale_shift":
        return f"均值 {d.get('mean')} vs 基线 {d.get('base_mean')}(×{d.get('ratio')})"
    return json.dumps(d, ensure_ascii=False, default=str)


# ════════════════════════════════════════════════════════════════
# 回放(只读 · 不落账):用表自己的历史日当「那一晚」的快照,逐日走一遍判据
# ════════════════════════════════════════════════════════════════


def replay_days(
    conn: Any,
    days: list[date],
    *,
    tables: Iterable[str] | None = None,
    td_lag: Callable[[date, date], int],
    n_dates: int = 45,
) -> dict[date, list[Finding]]:
    """对每个回放日:当拍 = 该日的表数据 · 基线 = 此前 20 个数据日(种子口径 · 21:50 拍)· 全程只读.

    ⚠️ 用的是**现在的库**(事后终值),不是当晚 18:30 的库:当时已补回的列测不到、T+1 回填列在最新两天会假红
    ⇒ 种子口径下 `LAG_COLUMN_PATTERNS` 不判(与线上同一规则)。
    """
    top = max(days)
    out: dict[date, list[Finding]] = {d: [] for d in days}
    specs = discover_tables(conn)
    if tables is not None:
        want = set(tables)
        specs = {k: v for k, v in specs.items() if k in want}
    for name, spec in sorted(specs.items()):
        try:
            hist = history_by_date(conn, spec, spec.cols, top, n_dates=n_dates, window_days=120)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"replay · {name} 取数失败 · {type(e).__name__}: {e!s:.80}")
            continue
        if len(hist) < BASELINE_MIN + 1:
            continue
        for d in days:
            prior = [h for h in hist if h.data_date <= d]
            if len(prior) < BASELINE_MIN + 1:
                continue
            last = prior[
                -1
            ]  # 当天有数据 = 当天;当天没有(整日缺席)= 最近一个更早的数据日,由缺日判据抓
            cur = TableSnap(name, d, last.data_date, last.n, dict(last.cols))
            seed = [h for h in prior if h.data_date < last.data_date]
            _mode, fs = judge_table(cur, [], seed, slot=SLOT_FINAL, snap_day=d, td_lag=td_lag)
            out[d].extend(fs)
    return out


# ════════════════════════════════════════════════════════════════
# 自检(「0 条 = 探测器活着还是坏了」· 铁律 47.2 第 3 条)
# ════════════════════════════════════════════════════════════════


def _synthetic_hist(n_days: int = 20, n: int = 5000) -> list[TableSnap]:
    base = date(2026, 9, 1)
    out: list[TableSnap] = []
    for i in range(n_days):
        d = base + timedelta(days=i)
        out.append(
            TableSnap(
                "selftest_t",
                d,
                d,
                n,
                {
                    "close": ColStat(1.0, 0.0, 12.5, n - 100),
                    "vol": ColStat(1.0, 0.02, 1.0e6, n - 300),
                    "tag": ColStat(0.9),
                },
            )
        )
    return out


def mutate(cur: TableSnap, how: str) -> TableSnap:
    """造四种变异(整日置 NULL · ×100 · 行数砍半 · 全设常量)· 纯函数 · 不碰库."""
    cols = dict(cur.cols)
    n = cur.n
    if how == "null":
        cols["close"] = ColStat(0.0, None, None, 0)
    elif how == "x100":
        c = cols["close"]
        cols["close"] = ColStat(c.nonnull_rate, c.zero_rate, (c.mean or 0) * 100, c.distinct)
    elif how == "halve_rows":
        n = cur.n // 2
    elif how == "const":
        cols["vol"] = ColStat(1.0, 1.0, 0.0, 1)
    else:  # pragma: no cover
        raise ValueError(how)
    return TableSnap(cur.table, cur.snap_date, cur.data_date, n, cols)


def selftest() -> dict[str, Any]:
    """合成历史 + 四种变异,断言 L1 / L2 逐一变红;对照(未变异)必须零命中.返回 `{ok, detail}`."""
    hist = _synthetic_hist()
    last = hist[-1]
    snap_day = last.snap_date + timedelta(days=1)
    cur0 = TableSnap(last.table, snap_day, snap_day, last.n, dict(last.cols))

    def td(a: date, b: date) -> int:
        return max((b - a).days, 0)

    detail: dict[str, Any] = {}
    _m, base = judge_table(cur0, hist, [], slot=SLOT_FINAL, snap_day=snap_day, td_lag=td)
    detail["control"] = [f.key for f in base]
    ok = not base
    want = {
        "null": "fill_drop",
        "x100": "scale_shift",
        "halve_rows": "rows",
        "const": ("zero_surge", "distinct_collapse"),
    }
    for how, kinds in want.items():
        _m, fs = judge_table(
            mutate(cur0, how), hist, [], slot=SLOT_FINAL, snap_day=snap_day, td_lag=td
        )
        got = {f.kind for f in fs}
        hit = bool(got & ({kinds} if isinstance(kinds, str) else set(kinds)))
        detail[how] = sorted(got)
        ok = ok and hit
    detail["alive"] = ok
    return {"ok": ok, "detail": detail}


# ════════════════════════════════════════════════════════════════
# 日报段
# ════════════════════════════════════════════════════════════════

_SEG_HEAD = "──────────\n【数据完整性 · 全表逐列基线】"


def _group_lines(items: list[tuple[Finding, int]], mark: str, *, with_streak: bool) -> list[str]:
    """同一表同一类型的多列并成一行(列名全列 · 不截断)· 回看日的项按那一天单独成行(「回看 MM-DD」)."""
    groups: dict[tuple[str, str, str], list[tuple[Finding, int]]] = {}
    for f, n in items:
        groups.setdefault((f.table, f.kind, lookback_of(f)), []).append((f, n))
    out: list[str] = []
    for (t, kind, lb), grp in sorted(groups.items()):
        mx = max(n for _, n in grp)
        streak = f" · 已连续 {mx} 个运行日" if (with_streak and mx > 1) else ""
        tag = f"回看 {lb[5:]} 那一天 · " if lb else ""
        if grp[0][0].column is None:
            out.append(
                f"　{mark} `{t}` {tag}{KIND_LABEL.get(kind, kind)}:{_detail_text(grp[0][0])}{streak}"
            )
        else:
            cols = "、".join(f"`{f.column}`" for f, _ in grp)
            out.append(
                f"　{mark} `{t}` {tag}{len(grp)} 列{KIND_LABEL.get(kind, kind)}:{cols} —— "
                f"{_detail_text(grp[0][0])}{streak}"
                + (f"(同类另 {len(grp) - 1} 列读数相近)" if len(grp) > 1 else "")
            )
    return out


#: 被中位数复核撤掉的量级跳变 · 状态文件(`.state/` · `CHINA_INVEST_STATE_DIR` 可覆盖 · 留最近 `_SUPPRESSED_KEEP` 拍)
SUPPRESSED_STATE_FILE = "data_vitals_scale_suppressed.json"
_SUPPRESSED_KEEP = 20


def _suppressed_path() -> Any:
    import os
    from pathlib import Path

    base = os.environ.get("CHINA_INVEST_STATE_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[2] / ".state"
    return root / SUPPRESSED_STATE_FILE


def save_scale_suppressed(run_day: date, slot: str, items: list[str]) -> None:
    """记这一拍被撤掉的量级跳变(个数 + 前 20 条)· 写不进只 warning(日报那句就印「没读成」)."""
    p = _suppressed_path()
    try:
        raw = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        raw = raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        raw = {}
    raw[f"{run_day.isoformat()}|{slot}"] = {"n": len(items), "items": items[:20]}
    keep = dict(sorted(raw.items())[-_SUPPRESSED_KEEP:])
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logger.warning(f"data_vitals · 中位数撤销记录写失败 · {e!s:.120}")


def load_scale_suppressed(run_day: date, slot: str) -> int | None:
    """那一拍被撤掉几条 · 没有记录(旧拍 / 写失败)⇒ None."""
    try:
        raw = json.loads(_suppressed_path().read_text(encoding="utf-8"))
        rec = raw.get(f"{run_day.isoformat()}|{slot}") if isinstance(raw, dict) else None
        return int(rec["n"]) if isinstance(rec, dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def render_digest_section(
    now: datetime, since: datetime | None = None
) -> tuple[list[str], int | None]:
    """18:20 日报【数据完整性】段 · 返 (行, 红项数)· 读不到如实说 · 只读.

    🔴 红(处置段):整列塌陷 ≥ 50 个百分点 / 行数腰斩 / 零值占位 / 取值坍缩 / 连续 ≥ 3 运行日仍越线;
    ⚠️ 黄(观察段):首个运行日越线的其余项;第 2 日的黄项只计数;恢复的不再出现。
    """
    from src.db.pool import db_session

    try:
        with db_session() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            upto = now.astimezone(_BJ).date()
            fr, runs = load_recent_findings(conn, upto)
            meta: dict[str, Finding] = {}
            if runs:
                last_run = max(runs)
                for r in conn.execute(
                    "SELECT finding_key, layer, table_name, column_name, kind, severity, data_date, detail "
                    "FROM data_vitals_finding WHERE run_day = %s AND slot = %s",
                    (last_run, SLOT_FINAL if SLOT_FINAL in runs[last_run] else SLOT_EARLY),
                ).fetchall():
                    r = (
                        r
                        if isinstance(r, dict)
                        else dict(
                            zip(
                                (
                                    "finding_key",
                                    "layer",
                                    "table_name",
                                    "column_name",
                                    "kind",
                                    "severity",
                                    "data_date",
                                    "detail",
                                ),
                                r,
                                strict=False,
                            )
                        )
                    )
                    det = (
                        r["detail"]
                        if isinstance(r["detail"], dict)
                        else json.loads(r["detail"] or "{}")
                    )
                    meta[r["finding_key"]] = Finding(
                        r["finding_key"],
                        r["layer"],
                        r["table_name"],
                        r["column_name"],
                        r["kind"],
                        r["severity"],
                        det,
                        r["data_date"],
                    )
            last_snap = None
            if runs:
                r = conn.execute(
                    "SELECT count(DISTINCT table_name) AS t, count(*) AS c, max(snapped_at) AS at "
                    "FROM column_fill_snapshot WHERE snap_date = %s AND slot = %s",
                    (max(runs), SLOT_FINAL if SLOT_FINAL in runs[max(runs)] else SLOT_EARLY),
                ).fetchone()
                if r is None:
                    last_snap = None
                else:
                    last_snap = (
                        dict(r) if isinstance(r, dict) else {"t": r[0], "c": r[1], "at": r[2]}
                    )
            conn.rollback()
    except Exception as e:  # noqa: BLE001 · 本段降级不毁整卡
        logger.warning(f"data_vitals · 日报段读取失败 · {type(e).__name__}: {e!s:.120}")
        return [f"{_SEG_HEAD}⚠️ 读取失败 —— {type(e).__name__}(不等于「数据都完整」)"], None
    sup = None
    if runs:
        _lr = max(runs)
        sup = load_scale_suppressed(_lr, SLOT_FINAL if SLOT_FINAL in runs[_lr] else SLOT_EARLY)
    return build_digest_lines(upto, fr, runs, meta, last_snap, suppressed_n=sup)


def build_digest_lines(
    upto: date,
    fr: dict[date, dict[str, set[str]]],
    runs: dict[date, list[str]],
    meta: dict[str, Finding],
    last_snap: dict[str, Any] | None,
    *,
    alive: dict[str, Any] | None = None,
    suppressed_n: int | None = None,
) -> tuple[list[str], int | None]:
    """日报段的纯渲染(不碰库 · 可测):输入 = 最近运行日的越线项 / 运行日 / 最近一拍的元信息.

    `suppressed_n` = 那一拍被中位数复核撤掉的量级跳变条数(> 0 才印一行 · 台账 #1121 ① · 第三轮评审低 1)。
    """
    alive = alive or selftest()
    selftest_txt = (
        "探测器自检 ✓" if alive["ok"] else "🔴 探测器自检未通过(合成变异没被抓到 · 下面的 0 不可信)"
    )
    if not runs:
        return (
            [
                f"{_SEG_HEAD}⚠️ 还没有任何一拍快照(两个 job 18:35 / 21:50 未跑过或表未建)—— 不等于「数据都完整」 · {selftest_txt}"
            ],
            None,
        )
    last_run = max(runs)
    stale_days = (upto - last_run).days
    present, days = last_slot_present(fr, runs)
    streaks = compute_streaks(present, days)
    cur_findings = {k: meta[k] for k in present.get(last_run, set()) if k in meta}
    cls = classify_for_digest(cur_findings, {k: streaks.get(k, 1) for k in cur_findings})
    # 🔴 台账 #1387:这一天只有 18:35 早拍(收盘后那拍落停机窗 / 没跑)⇒ 早拍的越线只作观察(不判塌陷 · 不转待办 · 不拉红),
    #   复市日收盘后那拍回看那一天再判
    early_only = SLOT_FINAL not in runs[last_run]
    if early_only and cls["red"]:
        cls = {**cls, "new": [*cls["red"], *cls["new"]], "red": []}
    n_red = len(cls["red"])
    head_mark = "🔴" if n_red else ("⚠️" if cls["new"] else "✅")
    at = (
        last_snap["at"].astimezone(_BJ).strftime("%m-%d %H:%M")
        if last_snap and last_snap.get("at")
        else "?"
    )
    summary = (
        f"{head_mark} 最近一拍 {last_run}(拍于 {at})· 扫 {last_snap['t'] if last_snap else '?'} 表 / "
        f"{last_snap['c'] if last_snap else '?'} 列 · 处置 {n_red} 项 · 新增观察 {len(cls['new'])} 项 · "
        f"延续 {len(cls['continuing'])} 项(第 2 日不重复列)· {selftest_txt}"
    )
    lines = [f"{_SEG_HEAD}{summary}"]
    if early_only:
        lines.append(
            f"　⚠️ {last_run} 只有 18:35 早拍(收盘后那拍落停机窗或没跑)· 早拍时晚到的表本来没写全 ⇒ 越线只作观察、不转待办 ·"
            " 那一天由复市日收盘后那拍回看再判"
        )
    if stale_days >= 3:
        lines.append(
            f"　⚠️ 最近一拍是 {stale_days} 天前 —— 两个 job(18:35 / 21:50)可能没在跑;下面的读数是旧的"
        )
    lines.extend(_group_lines(cls["red"], "🔴", with_streak=True))
    lines.extend(_group_lines(cls["new"], "⚠️", with_streak=False))
    if not cls["red"] and not cls["new"]:
        lines.append(
            "　✅ 最近一拍没有新增越线项 —— 判据 = 自身近 20 个同钟点快照 · 只报新增 · 连续 3 日升级"
        )
    if suppressed_n:
        lines.append(
            f"　· 量级跳变经中位数复核撤掉 {suppressed_n} 条(均值越线、逐日中位数没越线 ⇒ 离群值 / 重尾变化,不是单位错 ·"
            f" 明细在作业回执 `scale_suppressed` 与 `.state/{SUPPRESSED_STATE_FILE}`)"
        )
    return lines, n_red


# ════════════════════════════════════════════════════════════════
# 两个排班 job
# ════════════════════════════════════════════════════════════════


def _job(slot: str) -> dict[str, Any]:
    """一拍 = L1 / L2 拍照判据 + L3 tushare 日志失败账 + L3 连续失败转待办 · 三件互不拖累;任何一件失败都带 `error` 键回
    ⇒ registry 软失败检测出飞书卡(部署首日迁移未跑 / 库不可达时不会静默)."""
    res: dict[str, Any]
    try:
        res = run_data_vitals(slot)
    except Exception as e:  # noqa: BLE001 · L1 / L2 失败不丢 L3
        logger.error(f"data_vitals · L1/L2 拍照失败 · {type(e).__name__}: {e!s:.160}")
        res = {"slot": slot, "error": f"L1/L2 {type(e).__name__}: {e!s:.160}"}
    try:
        from src.fetch.vendor_fail_ledger import (
            file_vendor_escalations,
            record_tushare_log_failures,
        )

        res["tushare_log_fail"] = record_tushare_log_failures()
        res["vendor_filed"] = file_vendor_escalations()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"data_vitals · L3 失败账失败 · {type(e).__name__}: {e!s:.120}")
        res.setdefault("error", f"L3 {type(e).__name__}: {e!s:.160}")
    if res.get("errors") and not res.get("tables") and "error" not in res:
        res["error"] = f"全部表取数失败:{list(res['errors'].items())[:2]}"
    if slot == SLOT_FINAL:
        # 当天最后一拍:判红的表自动重取一次 + 重算下游(设计稿 A8 · 每表每日最多一次)
        try:
            from src.core.time_utils import today_cn
            from src.fetch.auto_refill import run_refills

            # 回看日的红不触发:补数口按「当天」登记(`auto_refill` 状态按数据日记 · 每表每日一次),回看日的洞走待办出口
            red = {
                f.table
                for f in res.get("_findings", [])
                if f.severity == "red" and "lookback_day" not in f.detail
            }
            res["auto_refill"] = run_refills(red, today_cn())
        except Exception as e:  # noqa: BLE001 · 补数失败不影响拍照结果
            logger.warning(f"data_vitals · 自动补数失败 · {type(e).__name__}: {e!s:.120}")
    return {k: v for k, v in res.items() if not k.startswith("_")}


@scheduled_job(
    trigger="cron",
    operation="data_vitals_1835",
    trading_day_only=True,
    hour=18,
    minute=35,
    day_of_week="mon-fri",
)
def job_data_vitals_1835() -> dict[str, Any]:
    """每交易日 18:35(`daily_fetch_health` 18:30 之后)· 全表逐列拍照 + 同钟点基线判据(L1 / L2)· 0-LLM · 只读源表."""
    return _job(SLOT_EARLY)


@scheduled_job(
    trigger="cron",
    operation="data_vitals_2150",
    trading_day_only=True,
    hour=21,
    minute=50,
    day_of_week="mon-fri",
)
def job_data_vitals_2150() -> dict[str, Any]:
    """每交易日 21:50(晚间批与 21:40 完整性重试之后)· 同上 · 当天最后一拍 = 连续天数与日报的口径."""
    return _job(SLOT_FINAL)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="全表逐列基线(L1 / L2)· 手动跑 / 自检")
    ap.add_argument("--selftest", action="store_true", help="合成变异自检(0 条时先证明探测器活着)")
    ap.add_argument("--slot", choices=[SLOT_EARLY, SLOT_FINAL], default=SLOT_FINAL)
    ap.add_argument("--dry-run", action="store_true", help="只判不落账(源表只读)")
    ap.add_argument("--table", action="append", help="只跑指定表(可重复)")
    a = ap.parse_args(argv)
    if a.selftest:
        r = selftest()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r["ok"] else 1
    res = run_data_vitals(a.slot, write=not a.dry_run, file_pending=False, tables=a.table)
    fs: list[Finding] = res.pop("_findings", [])
    print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    for f in fs:
        print(f"  [{f.severity}] {f.key} · {_detail_text(f)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

__all__ = [
    "ColStat",
    "Finding",
    "TableSnap",
    "TableSpec",
    "classify_for_digest",
    "compute_streaks",
    "discover_tables",
    "is_daily_table",
    "judge_class_rows",
    "judge_lookback",
    "judge_table",
    "lookback_days",
    "make_td_lag",
    "monthly_tables",
    "mutate",
    "render_digest_section",
    "replay_days",
    "run_data_vitals",
    "selftest",
    "snapshot_table",
]
