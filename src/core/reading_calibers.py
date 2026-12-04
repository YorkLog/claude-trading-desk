"""证据包机械读数的口径单一真相(台账治本轮 A4 · `#585` `#610` `#618` `#619` `#632` `#576` · 2026-09-17).

## 为什么要这个模块

同一个卡面词在证据包里有 2~3 份算式,而列名不带口径 —— 同一晚同一只票,F0 行、D0 读数行、方向内点火榜
各印一个数,读的人无从分辨是「数据错了」还是「问的不是一件事」:

| 卡面词(旧) | 实际是什么 | 现在的名字 |
|---|---|---|
| 量比 | 近 20 日日均**成交额** ÷ 前 20 日(交易所「量比」是当日量 ÷ 前 5 日均量,两个量)| `20d额比` |
| 量比(价格段)| 交易所口径:当日**成交量** ÷ 前 5 个有成交日均量(`daily_basic_daily.volume_ratio`)| `交易所量比`(2026-10-31)|
| 量比5(日线表)| 当日**成交额** ÷ 前 5 日均额(`evidence_tape` 日线表一列 · 量的是额不是量)| `额比5`(2026-10-31)|
| 超大单5d | 5 日 **超大 + 大** 净额(主力口径 · `capital_flow.MAIN_NET_INFLOW_SQL`)| `主力5d` |
| 资金z(F0)| `redflag.swing_fund_leg_mkt`:20 行主力窗和相对**该票全历史**分布 | `资金z20d/全史` |
| 资金z(点火榜)| `direction_ignition.flow_z_of`:5 日合计相对 **60 日** | `资金z5d/60d` |
| 宽 | F0 曾用 70% 区间,D0 / 榜用 90% 区间 | 只留一份(`CHIP_RANGE_PCT_SQL` · 2026-11-06 换源起 = (95−5)÷50 分位 · tushare 筹码)|
| 户数 | 八处都是相邻两快照的**单步差**(同月可有 3 个快照 ⇒ 单步差与长窗方向相反)| `holders_trend_sql`:基档 = 间隔 ≥30 天里离 60 天最近的一档,印两端日期与跨度 |
| 炸N | D0 = 14 日内炸板**日数**;榜 = **当日**开板**次数** | `14d炸板N日` / `当日开板N次` |

实证:`#585` 002299 圣农发展 D0 印「户数 N@08-26」(= 08-26 对 08-25 单步),而 06-30 → 08-26 是 **+11.2%**
(派发脚印被读成吸筹脚印);`#618` 603267 F0「量比 0.51」而交易所量比 2.54;`#619` 同票同晚 F0「资金z −1.00」vs 榜「资金z+1.2」。
户数快照间隔现查(2026-09-17 · 38,538 行):相邻两档 ≤7 天 4,039 对、8~29 天 6,544 对 —— 三成的「环比」量的是几天的噪声。

🔴 **只收口径与标签,不改任何判据、不加任何闸**:这些都是摆给庭读的读数(DEC-218 D0 · DEC-227「证据不设闸」)。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

# ── 标签(卡面词 · 带窗口 / 口径后缀)────────────────────────────────────────
LABEL_AMT_RATIO_20D = "20d额比"
#: 2026-10-31 · 同名异物分开:价格段那个是交易所口径的**量**比(当日量 ÷ 前 5 个有成交日均量),日线表那个是**额**比(当日额 ÷ 前 5 日均额)。
#: 两者都曾叫「量比」,同一只票同一晚读到两个不同的「量比」而无从分辨是数据错了还是问的不是一件事(2026-10-30 数据彻查 T8)
LABEL_VOL_RATIO_EXCHANGE = "交易所量比"
LABEL_AMT_RATIO_5D = "额比5"
LABEL_MAIN_NET_5D = "主力5d"
LABEL_FUND_Z_F0 = "资金z20d/全史"
LABEL_FUND_Z_BOARD = "资金z5d/60d"
LABEL_PACK_UNIVERSE = "包宇宙"


def blowup_days_label(n: int) -> str:
    """D0:14 个日历日内炸板(`limit_status='Z'`)的**日数**."""
    return f"14d炸板{int(n)}日"


def open_times_label(n: int) -> str:
    """点火榜:**当日**开板次数(`limit_list_daily.open_times`)· 0 ⇒ 未开板."""
    return f"当日开板{int(n)}次" if int(n) else "未开板"


# ── 筹码宽度:(95 分位 − 5 分位)÷ 50 分位(中位成本)────────────────────────────
#: **单一真相**(2026-09-08 从 `t1_fast_lane` 提出 · `#474`;2026-09-17 迁到本模块 · A4)。
#: 基因表 / 点火榜 / D0 / F0 / 证据包 / 深页 import 同一个字符串 —— 「在第二处照抄一遍公式」= 同一个概念两份定义,
#: F0 就是这样长出了一份 70% 区间的「宽」(`#632`)。
#: 🔴 2026-11-06 筹码换源(用户11-06 拍板 · 合入日起生效 · 审计 AUDIT-2026-11-06 §3.3 / §四 A1~A2):筹码表 = tushare `cyq_perf`
#:    单写的 `chip_cost_tushare_daily`(iFinD 问财 `chip_distribution_daily` 18:40 / 21:40 两班停用)⇒ 有中位成本了,
#:    分母回到 50 分位(原 DEC-230 D7「iFinD 不给中位成本 ⇒ 分母用九成区间中点」随之退役)。两家宽度同日相关只有 0.52
#:    (10-09 ~ 11-06 · 116,922 对)⇒ **不是同一个量**:分位类读数(证据包 250 日宽度分位)只在 tushare 自己的序列里算;
#:    `t1_gene_daily.chip_range_pct` 历史行是旧式子(行里 `gene_note` 写明口径分界日)。
#: 返回**比值**(0.38 = 38%);要百分数的地方 × 100(`t1_gene_daily.chip_range_pct` 存的就是比值)。中位成本缺 / ≤0 ⇒ NULL。
CHIP_RANGE_PCT_SQL = "CASE WHEN cost_50pct > 0 THEN (cost_95pct - cost_5pct) / cost_50pct END"
#: 筹码「≤ as_of 最近一行」的回看窗(自然日)· 超窗 ⇒ 该票当缺位(不把一个多月前的获利盘印成今天的)。
#: 2026-11-06 换源时立(判据五件登记 `constant_registry` `reading_calibers.CHIP_READ_LOOKBACK_DAYS`):
#: 初值 = W5 起证据包分位句 / 做T 卡筹码锚已用的 20 天(覆盖国庆 7 天长假 + 两个周末);现查 @2026-11-06
#: 全市场最新行 5,573 只当日 · 5 只 ≤20 天 · 4 只 21~60 天 · 21 只 >60 天(停牌 / 退市)⇒ 这一窗只影响那 25 只。
CHIP_READ_LOOKBACK_DAYS = 20
#: 筹码表只认 `chip_cost_tushare_daily` 一张(SQL 里写表名字面量 · 让表级消费方索引看得见;
#: 守卫 `tests/unit/fetch/test_chip_source_tushare.py` 扫 `src/` 不许再读 `chip_distribution_daily`)


# ── 缩量箱体:近 20 日箱宽 ÷ 均价 · 近 20 日日均成交额 ÷ 前 20 日 ──────────────────
#: 窗口不满不给数(半截窗口算出来的「窄箱」只是数据少)
BOX_MIN_BARS = 15
#: 读 `daily_quotes_qfq`(跨日比价 · DEC-212 §1.6:除权日会让 high/low 跨两个坐标系);
#: 额比读 `amount` 不读 `volume`(送转让股数凭空翻倍,金额不受影响)。参数 `codes` / `d`。
SQL_BOX_20V20 = """
WITH b AS (
    SELECT code, high, low, close, amount,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
    FROM daily_quotes_qfq
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
)
SELECT code,
       max(high) FILTER (WHERE rn <= 20) AS hi20,
       min(low) FILTER (WHERE rn <= 20) AS lo20,
       avg(close) FILTER (WHERE rn <= 20) AS avg20,
       count(close) FILTER (WHERE rn <= 20) AS n20,
       avg(amount) FILTER (WHERE rn <= 20) AS amt20,
       avg(amount) FILTER (WHERE rn > 20) AS amt_prev20,
       count(amount) FILTER (WHERE rn > 20) AS n_prev20
FROM b WHERE rn <= 40 GROUP BY code
"""


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def box_readings(row: dict[str, Any]) -> tuple[float | None, float | None]:
    """`SQL_BOX_20V20` 一行 → (箱体宽度 %, 20d额比) · 样本不满 `BOX_MIN_BARS` 的那一项给 None."""
    hi, lo, avg20 = _num(row.get("hi20")), _num(row.get("lo20")), _num(row.get("avg20"))
    box_w: float | None = None
    if hi is not None and lo is not None and avg20 and int(row.get("n20") or 0) >= BOX_MIN_BARS:
        box_w = (hi - lo) / avg20 * 100.0
    a20, ap = _num(row.get("amt20")), _num(row.get("amt_prev20"))
    ratio: float | None = None
    if a20 is not None and ap and int(row.get("n_prev20") or 0) >= BOX_MIN_BARS:
        ratio = a20 / ap
    return box_w, ratio


# ── 股东户数趋势 ─────────────────────────────────────────────────────────
#: 基档 = 当前快照之前、**间隔 ≥ 30 天**的快照里离 **60 天**最近的一档(同距取较近的);
#: 一档间隔 ≥30 天的都没有 ⇒ 退到最早的那一档,跨度照实印(`·5d` 读的人自己看得见窗短)。
#: 🔴 不许再用 LAG 单步差:`shareholders_history` 同月内可有 3 个快照,相邻两档的差可以和长窗方向相反
#: (`#585` 002299:单步 −4.5%@08-26,长窗 +11.2%(06-30→08-26·57d))。
#: ⚠️ 「60 天窗内最早一档」看着等价,实则在「窗内只剩相邻一档」时又退回单步差 —— 所以最小间隔是必需的。
HOLDERS_TARGET_SPAN_DAYS = 60
HOLDERS_MIN_SPAN_DAYS = 30

MIN_PLAUSIBLE_HOLDERS = 200


def plausible_holder_count(raw: Any) -> bool:
    """股东户数是不是「户数」而不是「名册人数」(纯函数)· None 也算不可信(写方不写 NULL 行)."""
    try:
        return raw is not None and int(raw) >= MIN_PLAUSIBLE_HOLDERS
    except (TypeError, ValueError):
        return False


def holders_trend_sql(*, date_param: str = "d", codes_param: str | None = "codes") -> str:
    """每码一行 · 纯 SQL 构造器(无 `%` 字面量 · 可嵌进 CTE).

    列:`code, cur_date, cur_count, cur_avg, cur_conc, base_date, base_count, base_avg, base_conc`
    (`*_conc` = `top10_concentration_pct` · 同一基档,不另找)。
    `codes_param=None` = 全市场(`t1_gene_daily` / 红旗 / 早期足迹这类批量读方用);`date_param` = 截止日参数名。
    """
    code_filter = f"code = ANY(%({codes_param})s) AND " if codes_param else ""
    target, min_span = HOLDERS_TARGET_SPAN_DAYS, HOLDERS_MIN_SPAN_DAYS
    return f"""
SELECT c.code, c.snapshot_date AS cur_date, c.shareholders_count AS cur_count,
       c.avg_holdings AS cur_avg, c.top10_concentration_pct AS cur_conc,
       b.snapshot_date AS base_date, b.shareholders_count AS base_count,
       b.avg_holdings AS base_avg, b.top10_concentration_pct AS base_conc
FROM (
    SELECT DISTINCT ON (code) code, snapshot_date, shareholders_count, avg_holdings,
           top10_concentration_pct
    FROM shareholders_history
    WHERE {code_filter}snapshot_date <= %({date_param})s AND shareholders_count IS NOT NULL
      AND shareholders_count >= {MIN_PLAUSIBLE_HOLDERS}
    ORDER BY code, snapshot_date DESC
) c
LEFT JOIN LATERAL (
    SELECT h.snapshot_date, h.shareholders_count, h.avg_holdings, h.top10_concentration_pct
    FROM shareholders_history h
    WHERE h.code = c.code AND h.snapshot_date < c.snapshot_date
      AND h.shareholders_count IS NOT NULL
      AND h.shareholders_count >= {MIN_PLAUSIBLE_HOLDERS}
    ORDER BY ((c.snapshot_date - h.snapshot_date) >= {min_span}) DESC,
             abs((c.snapshot_date - h.snapshot_date) - {target}) ASC,
             h.snapshot_date DESC
    LIMIT 1
) b ON TRUE
"""


def holders_trend(row: dict[str, Any]) -> dict[str, Any]:
    """`holders_trend_sql` 一行 → `{chg_pct, avg_chg_pct, cur_date, base_date, span_days}`(缺基档 ⇒ chg None)."""
    cur_d, base_d = row.get("cur_date"), row.get("base_date")
    cur_n, base_n = _num(row.get("cur_count")), _num(row.get("base_count"))
    cur_a, base_a = _num(row.get("cur_avg")), _num(row.get("base_avg"))
    # 不合理户数(名册口径)任一端 ⇒ 不算变化率:`holders_trend_sql` 已在 SQL 里滤掉,这里兜住别处拼的行(纯函数独立成立)
    sane = plausible_holder_count(cur_n) and plausible_holder_count(base_n)
    return {
        "chg_pct": (cur_n / base_n - 1.0) * 100.0
        if sane and cur_n is not None and base_n
        else None,
        # 户均持股与户数**同一个基档**:基档那一行户均缺 ⇒ 不给(换一档算 = 两个量两个窗)
        "avg_chg_pct": (cur_a / base_a - 1.0) * 100.0 if cur_a is not None and base_a else None,
        "cur_date": cur_d,
        "base_date": base_d,
        "span_days": (
            (cur_d - base_d).days
            if isinstance(cur_d, date_type) and isinstance(base_d, date_type)
            else None
        ),
    }


def format_holders_trend(
    chg_pct: float | None,
    base_date: date_type | None,
    cur_date: date_type | None,
    span_days: int | None,
    *,
    prefix: str = "户数",
) -> str | None:
    """`户数+11.2%(06-30→08-26·57d)` · 缺变化率 ⇒ None(不印)."""
    if chg_pct is None:
        return None
    s = f"{prefix}{chg_pct:+.1f}%"
    if isinstance(base_date, date_type) and isinstance(cur_date, date_type):
        s += f"({base_date:%m-%d}→{cur_date:%m-%d}"
        s += f"·{span_days}d)" if span_days is not None else ")"
    return s


__all__ = [
    "BOX_MIN_BARS",
    "CHIP_RANGE_PCT_SQL",
    "CHIP_READ_LOOKBACK_DAYS",
    "HOLDERS_MIN_SPAN_DAYS",
    "HOLDERS_TARGET_SPAN_DAYS",
    "LABEL_AMT_RATIO_20D",
    "LABEL_AMT_RATIO_5D",
    "LABEL_FUND_Z_BOARD",
    "LABEL_FUND_Z_F0",
    "LABEL_MAIN_NET_5D",
    "LABEL_PACK_UNIVERSE",
    "LABEL_VOL_RATIO_EXCHANGE",
    "MIN_PLAUSIBLE_HOLDERS",
    "SQL_BOX_20V20",
    "blowup_days_label",
    "box_readings",
    "format_holders_trend",
    "holders_trend",
    "holders_trend_sql",
    "open_times_label",
    "plausible_holder_count",
]
