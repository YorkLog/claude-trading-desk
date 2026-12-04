"""市场十维读数(派工单 E1 · DEC-341 · 规则 `state.two_layer` · 给打法表当输入)

## 它回答什么(市场逻辑一句话)

「今天这个市场在十个维度上各处在自己近期分布的什么位置」—— 指数趋势与位置 · 流动性 · 短线情绪 · 风格 ·
资金主体(游资 / 机构 / 托底 / 量化 / 散户)· 波动与避险 · 主线结构 · 跷跷板 · 外部与日历 · 日内结构。
每条读数印 **今天的值 · 在自己近 20 日与近 120 日分布里的分位 · 两窗差**,**不出结论词**(「存量市」「量化主导」是研判场的判断)。

## 谁读 · 怎么读

研判场全景席读证据包「十维市场读数」页写状态句与打法表(`playbook.table` 的 `top3_readings` 从这里挑);
读函数 `latest(conn, d)` 给别的包(打法表写口核读数 · 记分侧)用。只印读数,**不进任何闸、不进任何叫醒条件**。

## 口径(每条读数标一个)

- `eod`:当日收盘后才有(龙虎榜 · 席位净额 · ETF 成交)· 次日盘中读 = **昨收口径**
- `t1`:交易所 T+1 才公布(两融)· 截至数据日只有前一日的数 · 卡上印两融数据日
- `intraday_proxy`:盘中数据聚合的代理读数(小市值票的量化活跃度中位 · 尾盘效应 · 竞价强度可靠度)
- `existing`:系统里已有的读数(市场全景页 · 情绪五相 · 隐波 · 基差 · 风格面)只收进同一处,**不重算**

## 分位怎么算

近 N 个交易日(含今天 · N = 20 / 120)里有值的那些天的中位秩分位 0~1(`pct_rank`);两窗差 = q20 − q120;
有值的天数 n20 / n120 照印(n 小就印 n 小 · 不藏)。今天缺值 ⇒ 分位也空,缺失语义写在 `missing`(**NULL 不是 0**)。

## 不能判什么

分位高低说的是「相对自己近期」,不说好坏、不说该不该买;同一读数在不同市况里含义不同 —— 那是研判场的判断。
"""

from __future__ import annotations

import datetime as _dt
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 短窗 / 长窗(交易日 · `meta.rolling_thresholds` 的 20 / 120 并排)
SHORT_WINDOW_TD = 20
LONG_WINDOW_TD = 120
#: 取数回看(交易日 · 长窗 120 + 滚动 20 日频率类读数自己要的 20 日 + 余量)
FETCH_LOOKBACK_TD = 160
#: 小市值票的市值上限(亿 · 「小市值票量化活跃度中位」的对象 · 取数分母 · 见回执判据五件)
SMALLCAP_MCAP_MAX_YI = 50.0
#: 竞价强的门槛(竞价涨幅 % · 「竞价强度可靠度」的对象 = 竞价涨幅 ≥ 它且开盘没封死的票 · 见回执判据五件)
AUCTION_STRONG_GAP_PCT = 3.0
#: 尾盘效应的起点(北京时刻 · 指数代理 ETF 1 分钟线 14:30 那一分钟收盘 → 15:00 收盘)
TAIL_FROM = _dt.time(14, 30)
#: 线名次日间留存率看前几条线(主线页 rank 前 N)
RETENTION_TOP_N = 5
#: 指数日内结构看哪几只(中证1000 · 沪深300)
INTRADAY_INDEXES: tuple[str, ...] = ("000852", "000300")
#: 尾盘效应的指数代理(宽基 ETF 1 分钟线 · 库里指数本身没有分钟线)
TAIL_PROXIES: dict[str, str] = {"510300": "沪深300", "512100": "中证1000"}

DIM_NAMES: dict[int, str] = {
    1: "指数趋势与位置",
    2: "流动性",
    3: "短线情绪周期",
    4: "风格",
    5: "资金主体",
    6: "波动与避险需求",
    7: "主线结构",
    8: "跷跷板",
    9: "外部与日历",
    10: "日内结构",
}

BASIS_CN: dict[str, str] = {
    "eod": "收盘后才有 · 次日读 = 昨收口径",
    "t1": "T+1 公布 · 截至数据日只有前一日",
    "intraday_proxy": "盘中代理",
    "existing": "已有读数收进来",
}


@dataclass(frozen=True)
class Reading:
    key: str
    dim: int
    label: str
    unit: str
    basis: str
    source: str
    text: bool = False  # 文字类读数(不算分位)


#: 一天一个值的序列:{日: (值, 缺失语义, 说明)}
Series = dict[date, tuple[Any, str | None, str | None]]


# ── 纯函数:分位 ──────────────────────────────────────────────────────


def pct_rank(values: Sequence[float], v: float | None) -> float | None:
    """v 在 values 里的中位秩分位 0~1(纯函数 · values 空或 v 缺 ⇒ None · 非数字的值丢掉)."""
    if v is None:
        return None
    vals = [float(x) for x in values if isinstance(x, (int, float)) and x == x]
    if not vals:
        return None
    below = sum(1 for x in vals if x < v)
    equal = sum(1 for x in vals if x == v)
    return round((below + 0.5 * equal) / len(vals), 4)


# rule:meta.rolling_thresholds
def window_stats(series: Mapping[date, Any], days_desc: Sequence[date], d: date) -> dict[str, Any]:
    """今天的值在近 20 / 120 个交易日(含今天 · 截到 d 为止)的分位 · 两窗差 · 中位 · 样本数(纯函数).

    `days_desc` = 截到 d(含)的交易日新到旧;d 之后的日子一律不读(不偷看未来)。
    """
    days = [x for x in days_desc if x <= d]
    v = series.get(d)
    out: dict[str, Any] = {}
    for w, tag in ((SHORT_WINDOW_TD, "20"), (LONG_WINDOW_TD, "120")):
        vals = [
            float(series[x])
            for x in days[:w]
            if isinstance(series.get(x), (int, float)) and series[x] == series[x]
        ]
        out[f"n{tag}"] = len(vals)
        out[f"q{tag}"] = pct_rank(vals, v) if isinstance(v, (int, float)) else None
        out[f"med{tag}"] = round(statistics.median(vals), 6) if vals else None
    q20, q120 = out["q20"], out["q120"]
    out["q_gap"] = round(q20 - q120, 4) if q20 is not None and q120 is not None else None
    return out


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


# ── 交易日 ──────────────────────────────────────────────────────────


def trading_days_desc(conn: Any, d: date, n: int) -> list[date]:
    rows = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date <= %s AND is_trading_day "
        "ORDER BY trade_date DESC LIMIT %s",
        (d, n),
    ).fetchall()
    return [r["trade_date"] for r in rows]


# ── 已有读数:市场全景页(market_panorama_daily · 不重算)──────────────

#: (读数键, 维, 人话名, 全景页中文键, 单位, 乘数, 口径)
PANORAMA_READINGS: tuple[tuple[str, int, str, str, str, float, str], ...] = (
    ("hs300_20d_pct", 1, "沪深300 20 日涨跌", "沪深300_20日", "pct_0_100", 100.0, "existing"),
    ("hs300_vs_ma60_pct", 1, "沪深300 距 MA60", "沪深300距MA60", "pct_0_100", 100.0, "existing"),
    ("above_ma20_share", 1, "站上 MA20 占比", "站上MA20占比", "pct_0_1", 1.0, "existing"),
    (
        "new_high60_share_5d",
        1,
        "60 日新高占比 5 日均",
        "60日新高占比5日均",
        "pct_0_1",
        1.0,
        "existing",
    ),
    ("amount_yi", 2, "全 A 成交额", "成交额_亿", "yuan_yi", 1.0, "existing"),
    ("amount_ratio_20_60", 2, "成交额 20/60", "成交额20/60", "ratio", 1.0, "existing"),
    ("margin_20d_chg_pct", 2, "融资余额 20 日变化", "融资余额20日变化%", "pct_0_100", 1.0, "t1"),
    (
        "broad_etf_net_20d_yi",
        2,
        "宽基 ETF 20 日净申购",
        "宽基ETF20日净申购_亿",
        "yuan_yi",
        1.0,
        "existing",
    ),
    (
        "broad_etf_net_1d_yi",
        5,
        "宽基 ETF 当日净申购(托底资金)",
        "宽基ETF净申购_亿",
        "yuan_yi",
        1.0,
        "existing",
    ),
    ("limit_up_n", 3, "涨停家数", "涨停家数", "count", 1.0, "existing"),
    ("limit_down_n", 3, "跌停家数", "跌停家数", "count", 1.0, "existing"),
    ("blowup_rate", 3, "炸板率", "炸板率", "pct_0_1", 1.0, "existing"),
    ("premium_pct", 3, "昨停溢价", "昨停溢价", "pct_0_100", 1.0, "existing"),
    ("promote_rate", 3, "1→2 晋级率", "1→2晋级率", "pct_0_1", 1.0, "existing"),
    ("max_board", 3, "最高板", "最高板", "count", 1.0, "existing"),
    ("high_loss_n", 3, "高位大面数", "高位大面数", "count", 1.0, "existing"),
    (
        "zz2000_minus_hs300_20d_pct",
        4,
        "中证2000 − 沪深300 20 日",
        "中证2000−沪深300_20日",
        "pct_0_100",
        100.0,
        "existing",
    ),
    (
        "tech_minus_hs300_20d_pct",
        4,
        "科技 − 沪深300 20 日",
        "科技−沪深300_20日",
        "pct_0_100",
        100.0,
        "existing",
    ),
)


def panorama_series(conn: Any, days: Sequence[date]) -> dict[str, Series]:
    rows = conn.execute(
        "SELECT date AS d, data_layer->'readings' AS r FROM intraday_analysis "
        "WHERE task_id = 'market_panorama_daily' AND date = ANY(%s) ORDER BY created_at",
        (list(days),),
    ).fetchall()
    by_day: dict[date, dict[str, Any]] = {}
    for r in rows:
        by_day[r["d"]] = r["r"] or {}  # 同日多行取最后落的那一行
    out: dict[str, Series] = {}
    for key, _dim, _lab, cn, _unit, mul, _basis in PANORAMA_READINGS:
        s: Series = {}
        for x in days:
            rd = by_day.get(x)
            if rd is None:
                s[x] = (None, "not_collected", "市场全景页这天没有行(market_panorama 作业没落)")
                continue
            v = _f(rd.get(cn))
            s[x] = (
                (round(v * mul, 6), None, None)
                if v is not None
                else (None, "not_collected", f"全景页「{cn}」这天为空")
            )
        out[key] = s
    return out


# ── ⑤ 资金主体(新算)────────────────────────────────────────────────


def lhb_series(conn: Any, days: Sequence[date]) -> dict[str, Series]:
    """龙虎榜活跃度 · 游资派系净额 · 机构专用席位净额(当日收盘后公布 ⇒ eod · 次日读 = 昨收口径).

    上榜家数这天 0 行 ⇒ 缺(每个交易日都有上榜票 · 0 行 = 没采到,不写 0)。
    机构专用席位:同一只票同一席位同一方向在多个上榜理由下重复出现 ⇒ 去重后求和(DISTINCT ON)。
    """
    ds = list(days)
    n_rows = conn.execute(
        "SELECT trade_date AS d, count(DISTINCT code) AS n FROM lhb_list "
        "WHERE trade_date = ANY(%s) GROUP BY trade_date",
        (ds,),
    ).fetchall()
    hm_rows = conn.execute(
        "SELECT trade_date AS d, count(*) AS n, sum(net_amount) AS net FROM hot_money_detail "
        "WHERE trade_date = ANY(%s) GROUP BY trade_date",
        (ds,),
    ).fetchall()
    inst_rows = conn.execute(
        """
        SELECT d, count(*) AS n_rows, sum(net) FILTER (WHERE inst) AS net,
               count(*) FILTER (WHERE inst) AS n_inst
        FROM (
            SELECT DISTINCT ON (trade_date, code, exalter, side)
                   trade_date AS d, net_buy AS net, starts_with(exalter, '机构专用') AS inst
            FROM lhb_inst WHERE trade_date = ANY(%s)
            ORDER BY trade_date, code, exalter, side, net_buy DESC NULLS LAST
        ) z GROUP BY d
        """,
        (ds,),
    ).fetchall()
    n_by = {r["d"]: int(r["n"]) for r in n_rows}
    hm_by = {r["d"]: r for r in hm_rows}
    inst_by = {r["d"]: r for r in inst_rows}
    lhb_n: Series = {}
    hm_net: Series = {}
    hm_n: Series = {}
    inst_net: Series = {}
    for x in ds:
        n = n_by.get(x)
        lhb_n[x] = (
            (n, None, None) if n else (None, "not_collected", "lhb_list 这天 0 行(没采到 ≠ 0)")
        )
        h = hm_by.get(x)
        if h and int(h["n"]):
            hm_net[x] = (round(float(h["net"] or 0) / 1e8, 4), None, None)
            hm_n[x] = (int(h["n"]), None, None)
        else:
            miss = "hot_money_detail 这天 0 行(游资派系口径没采到 ≠ 0)"
            hm_net[x] = (None, "not_collected", miss)
            hm_n[x] = (None, "not_collected", miss)
        i = inst_by.get(x)
        if i and int(i["n_rows"]):
            inst_net[x] = (round(float(i["net"] or 0) / 1e8, 4), None, None)
        else:
            inst_net[x] = (None, "not_collected", "lhb_inst 这天 0 行(席位明细没采到 ≠ 0)")
    return {
        "lhb_list_n": lhb_n,
        "lhb_hot_money_net_yi": hm_net,
        "lhb_hot_money_seat_n": hm_n,
        "lhb_inst_net_yi": inst_net,
    }


# ── 宽基 ETF 净申购两条(台账 M026 · 2026-12-03 · 路 E E-1)─────────────────────────────────────
#
# 原来这两条从全景页收(20:01 落 · `existing`),而九只宽基的份额 19:50 ~ 23:20 才陆续到 ⇒ 22:10 读到的当天值恒空,
# 11-26 ~ 12-02 五天缺五天,且 20 日那条是「少了今天」的 19 日和(滚动 min_periods=15 照算 · 不报缺)。
# 现在直接从 `etf_fund_daily` 按全景页同一口径现算(份额 = 规模 ÷ 净值 · 当日流入 = 份额差 × 当日净值 · 九只求和):
# 当天九只没到齐 ⇒ `pending`(印 pending 不印缺 · 20 日那条同样 pending);份额到齐后由 ETF 那几班顺手补算(`fill_pending_etf`)。

#: 两条宽基 ETF 净申购读数的键
ETF_NET_KEYS: tuple[str, str] = ("broad_etf_net_1d_yi", "broad_etf_net_20d_yi")
#: 缺失语义是闭集五值(W0-SPEC §1.1 · 表上 CHECK 约束)⇒ 「还没到齐」= `not_collected` + 说明以这个前缀开头
#:   (同 `forward_returns` 的 `_why=not_yet` 印「待补」那一套)· 卡面认前缀印 pending 不印缺
PENDING_NOTE = "pending · "
#: 港股休市那天恒指那条 = `not_applicable`(不适用)+ 说明以这个前缀开头 · 卡面印「休市」
HK_CLOSED_NOTE = "港股休市 · "
#: 20 日和至少要几天有值(与全景页 `rolling(20, min_periods=15)` 同口径)
ETF_20D_MIN_DAYS = 15
#: 份额到齐后补算往回看几个交易日(ETF 早班刷新最近 5 个交易日 · 同窗)
ETF_FILL_LOOKBACK_TD = 5
#: 说明前缀 → 卡面字样(认不出的照印「缺(缺失语义)」)
_NOTE_TEXT: tuple[tuple[str, str], ...] = (
    (PENDING_NOTE, "pending(份额未到齐 · 到齐后补算)"),
    (HK_CLOSED_NOTE, "休市(港股)"),
)


def broad_etf_codes() -> tuple[str, ...]:
    """九只宽基 ETF(`config/etf_index_map.yaml` manual 里 category=broad · 全景页同一张名单)."""
    import yaml

    from src.core.etf_index_map import MAP_PATH

    m = yaml.safe_load(Path(MAP_PATH).read_text(encoding="utf-8")) or {}
    return tuple(
        sorted(
            str(k)
            for k, v in (m.get("manual") or {}).items()
            if isinstance(v, dict) and v.get("category") == "broad"
        )
    )


def etf_flow_by_day(rows: Sequence[Mapping[str, Any]]) -> dict[date, list[float]]:
    """`etf_fund_daily` 行(fund_code · d · nav · sc)→ {日: [各只当日流入(元)]}(纯函数 · 全景页同口径:份额差 × 当日净值).

    份额 = 规模 ÷ 净值;同一只相邻两行都有份额才算这一天的流入(缺一行 ⇒ 那一天与下一天都算不出 · 与 `diff()` 同)。
    """
    out: dict[date, list[float]] = {}
    by_fund: dict[str, list[Mapping[str, Any]]] = {}
    for r in rows:
        by_fund.setdefault(str(r["fund_code"]), []).append(r)
    for fr in by_fund.values():
        prev: float | None = None
        for r in sorted(fr, key=lambda x: x["d"]):
            nav, sc = _f(r.get("nav")), _f(r.get("sc"))
            sh = sc / nav if (nav and sc is not None) else None
            if sh is not None and prev is not None and nav is not None:
                out.setdefault(r["d"], []).append((sh - prev) * nav)
            prev = sh
    return out


def etf_net_series_from_flows(
    flows: Mapping[date, list[float]], days: Sequence[date], d: date, n_codes: int
) -> dict[str, Series]:
    """{日: 流入列表} → 两条读数的序列(纯函数)· 当天不足 n_codes 只 ⇒ pending;往日不足 ⇒ not_collected."""
    asc = sorted(x for x in days if x <= d)
    one: Series = {}
    for x in asc:
        got = flows.get(x) or []
        if len(got) >= n_codes:
            one[x] = (round(sum(got) / 1e8, 6), None, None)
        elif x == d:
            one[x] = (
                None,
                "not_collected",
                f"{PENDING_NOTE}九只宽基份额今天到了 {len(got)} 只(19:50 ~ 23:20 陆续到 · 到齐后补算)",
            )
        else:
            one[x] = (None, "not_collected", f"九只宽基份额这天只有 {len(got)} 只")
    twenty: Series = {}
    for i, x in enumerate(asc):
        v1, miss, note = one[x]
        if v1 is None:
            twenty[x] = (None, miss, note)
            continue
        win = [one[y][0] for y in asc[max(0, i - 19) : i + 1] if one[y][0] is not None]
        twenty[x] = (
            (round(sum(win), 6), None, None)
            if len(win) >= ETF_20D_MIN_DAYS
            else (
                None,
                "not_collected",
                f"近 20 个交易日只有 {len(win)} 天有值(< {ETF_20D_MIN_DAYS})",
            )
        )
    return {ETF_NET_KEYS[0]: one, ETF_NET_KEYS[1]: twenty}


def broad_etf_net_series(conn: Any, days: Sequence[date], d: date) -> dict[str, Series]:
    """宽基 ETF 当日 / 20 日净申购(亿 · 现读 `etf_fund_daily` · 截到 d)."""
    codes = broad_etf_codes()
    rows = conn.execute(
        "SELECT fund_code, snapshot_date AS d, unit_nav::float8 AS nav, fund_scale_yuan::float8 AS sc "
        "FROM etf_fund_daily WHERE fund_code = ANY(%s) AND snapshot_date BETWEEN %s AND %s "
        "ORDER BY fund_code, snapshot_date",
        (list(codes), min(days) - timedelta(days=10), d),
    ).fetchall()
    return etf_net_series_from_flows(etf_flow_by_day(rows), days, d, len(codes))


def broad_etf_amount_series(conn: Any, days_desc: Sequence[date]) -> Series:
    """国家队口径宽基 ETF 当日成交额 ÷ 前 20 个交易日均值(托底资金放量 · eod · etf_daily_quotes)."""
    from src.core.etf_index_map import national_team_codes

    codes = list(national_team_codes())
    rows = conn.execute(
        "SELECT trade_date AS d, sum(amount_yuan) AS amt, count(*) AS n FROM etf_daily_quotes "
        "WHERE code = ANY(%s) AND trade_date = ANY(%s) GROUP BY trade_date",
        (codes, list(days_desc)),
    ).fetchall()
    amt = {r["d"]: _f(r["amt"]) for r in rows if int(r["n"]) >= max(1, len(codes) - 1)}
    asc = sorted(days_desc)
    out: Series = {}
    for i, x in enumerate(asc):
        prev = [float(a) for y in asc[max(0, i - SHORT_WINDOW_TD) : i] if (a := amt.get(y))]
        v = amt.get(x)
        if v is None:
            out[x] = (None, "not_collected", "etf_daily_quotes 这天国家队宽基 ETF 不齐")
        elif len(prev) < SHORT_WINDOW_TD // 2:
            out[x] = (None, "unknown", f"前 20 日只有 {len(prev)} 天成交额 · 判不出放量")
        else:
            out[x] = (
                round(v / (sum(prev) / len(prev)), 4),
                None,
                f"n={len(prev)} · {len(codes)} 只",
            )
    return out


def smallcap_quant_series(conn: Any, days: Sequence[date]) -> Series:
    """小市值票(总市值 < SMALLCAP_MCAP_MAX_YI 亿)量化活跃度中位(stock_game_state_daily · 盘中代理)."""
    rows = conn.execute(
        """
        SELECT g.trade_date AS d,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY g.quant_participation) AS med,
               count(*) AS n
        FROM stock_game_state_daily g
        JOIN daily_quotes q ON q.code = g.code AND q.trade_date = g.trade_date
        WHERE g.trade_date = ANY(%s) AND g.quant_participation IS NOT NULL
          AND q.mcap_yi IS NOT NULL AND q.mcap_yi < %s
        GROUP BY g.trade_date
        """,
        (list(days), SMALLCAP_MCAP_MAX_YI),
    ).fetchall()
    by = {r["d"]: r for r in rows}
    out: Series = {}
    for x in days:
        r = by.get(x)
        if r and int(r["n"]):
            out[x] = (round(float(r["med"]), 4), None, f"n={int(r['n'])} 只(画像宇宙内的小市值票)")
        else:
            out[x] = (None, "not_collected", "stock_game_state_daily 这天没有小市值票的量化活跃度")
    return out


def margin_series(conn: Any, days: Sequence[date]) -> Series:
    """两融余额(三所合计)日变化 %(T+1 公布 ⇒ 数据日 d 读到的是 d 之前最近一个两融数据日 · 说明里印两融数据日)."""
    lo = min(days) - timedelta(days=15)
    rows = conn.execute(
        "SELECT trade_date AS d, sum(rzrqye) AS bal, count(*) AS n FROM margin_summary_daily "
        "WHERE trade_date BETWEEN %s AND %s GROUP BY trade_date ORDER BY trade_date",
        (lo, max(days)),
    ).fetchall()
    pts = [(r["d"], _f(r["bal"])) for r in rows if _f(r["bal"]) and int(r["n"]) >= 2]
    chg: dict[date, float] = {}
    for (_d0, b0), (d1, b1) in zip(pts, pts[1:], strict=False):
        if b0 and b1:
            chg[d1] = round((b1 / b0 - 1) * 100, 4)
    out: Series = {}
    for x in days:
        avail = [k for k in chg if k <= x]
        if not avail:
            out[x] = (None, "not_collected", "两融余额这天之前没有可比的两天")
            continue
        k = max(avail)
        out[x] = (chg[k], None, f"两融数据日 {k}")
    return out


# ── ⑦ 主线结构(新算)────────────────────────────────────────────────


def mainline_series(conn: Any, days: Sequence[date]) -> dict[str, Series]:
    ds = list(days)
    page = conn.execute(
        "SELECT trade_date AS d, rank, cluster_key, cluster_name, n_up, streak_days, "
        "jsonb_array_length(COALESCE(first_boards, '[]'::jsonb)) AS t1, "
        "jsonb_array_length(COALESCE(second_boards, '[]'::jsonb)) AS t2, "
        "jsonb_array_length(COALESCE(high_boards, '[]'::jsonb)) AS t3 "
        "FROM market_mainline_daily WHERE trade_date = ANY(%s) ORDER BY trade_date, rank",
        (ds,),
    ).fetchall()
    total = conn.execute(
        "SELECT trade_date AS d, count(*) FILTER (WHERE limit_status = 'U') AS n_up "
        "FROM limit_list_daily WHERE trade_date = ANY(%s) GROUP BY trade_date",
        (ds,),
    ).fetchall()
    tot = {r["d"]: int(r["n_up"] or 0) for r in total}
    by: dict[date, list[dict[str, Any]]] = {}
    for r in page:
        by.setdefault(r["d"], []).append(dict(r))
    share: Series = {}
    streak: Series = {}
    retain: Series = {}
    tiers: Series = {}
    name: Series = {}
    asc = sorted(ds)
    for i, x in enumerate(asc):
        rows = [r for r in by.get(x, []) if r.get("rank") is not None]
        if not rows:
            miss = "主线页这天没有行"
            for s in (share, streak, retain, tiers, name):
                s[x] = (None, "not_collected", miss)
            continue
        top = min(rows, key=lambda r: int(r["rank"]))
        n_tot = tot.get(x)
        share[x] = (
            (round(100.0 * int(top["n_up"] or 0) / n_tot, 2), None, f"{top['n_up']}/{n_tot}")
            if n_tot
            else (None, "not_collected", "limit_list_daily 这天没有涨停行")
        )
        streak[x] = (
            int(top["streak_days"]) if top.get("streak_days") is not None else None,
            None if top.get("streak_days") is not None else "not_collected",
            None,
        )
        t = [int(top.get(k) or 0) for k in ("t1", "t2", "t3")]
        tiers[x] = (
            sum(1 for v in t if v > 0),
            None,
            f"首板 {t[0]} · 二板 {t[1]} · 高位 {t[2]}" + (" · 梯队完整" if all(t) else " · 有断层"),
        )
        name[x] = (str(top.get("cluster_name") or top.get("cluster_key")), None, None)
        prev = asc[i - 1] if i > 0 else None
        prow = [r for r in by.get(prev, []) if r.get("rank") is not None] if prev else []
        if not prow:
            retain[x] = (None, "not_collected", "前一交易日主线页没有行")
        else:
            a = {
                r["cluster_key"]
                for r in sorted(rows, key=lambda r: int(r["rank"]))[:RETENTION_TOP_N]
            }
            b = {
                r["cluster_key"]
                for r in sorted(prow, key=lambda r: int(r["rank"]))[:RETENTION_TOP_N]
            }
            retain[x] = (
                round(len(a & b) / RETENTION_TOP_N, 4),
                None,
                f"前 {RETENTION_TOP_N} 条重合 {len(a & b)}",
            )
    return {
        "top_line_limit_share_pct": share,
        "top_line_streak_days": streak,
        "line_rank_retention_top5": retain,
        "top_line_tier_count": tiers,
        "top_line_name": name,
    }


# ── ⑩ 日内结构(新算)· ②④ 小盘对大盘 · ⑧ 风格面 · ⑨ 外盘 ──────────────


def _index_bars(
    conn: Any, codes: Sequence[str], lo: date, hi: date
) -> dict[str, list[dict[str, Any]]]:
    rows = conn.execute(
        "SELECT code, trade_date AS d, open, high, low, close FROM benchmark_quotes "
        "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s AND close IS NOT NULL ORDER BY trade_date",
        (list(codes), lo, hi),
    ).fetchall()
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(str(r["code"]), []).append(
            {k: (_f(r[k]) if k != "d" else r[k]) for k in ("d", "open", "high", "low", "close")}
        )
    return out


def intraday_freq_series(
    bars: Sequence[Mapping[str, Any]], days: Sequence[date]
) -> dict[str, Series]:
    """近 20 日高开低走 / 低开高走 / 收盘低于开盘的频率(纯函数 · 指数日线 · 截到当天为止)."""
    ordered = sorted(bars, key=lambda b: b["d"])
    flags: dict[date, tuple[bool, bool, bool]] = {}
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        o, c, pc = cur.get("open"), cur.get("close"), prev.get("close")
        if not (o and c and pc):
            continue
        flags[cur["d"]] = (o > pc and c < o, o < pc and c > o, c < o)
    seq = sorted(flags)
    res: dict[str, Series] = {"gap_up_fade": {}, "gap_down_recover": {}, "close_below_open": {}}
    for x in days:
        win = [k for k in seq if k <= x][-SHORT_WINDOW_TD:]
        if len(win) < SHORT_WINDOW_TD or x not in flags:
            for s in res.values():
                s[x] = (None, "unknown", f"近 20 日只有 {len(win)} 天日线")
            continue
        for j, k in enumerate(("gap_up_fade", "gap_down_recover", "close_below_open")):
            hit = sum(1 for z in win if flags[z][j])
            res[k][x] = (round(hit / len(win), 4), None, f"{hit}/{len(win)}")
    return res


def relative_series(
    bars: Mapping[str, Sequence[Mapping[str, Any]]], a: str, b: str, n: int, days: Sequence[date]
) -> Series:
    """指数 a 对 b 的近 n 日相对收益(百分点 · 纯函数 · 截到当天为止)."""
    ca = {x["d"]: x["close"] for x in bars.get(a, []) if x.get("close")}
    cb = {x["d"]: x["close"] for x in bars.get(b, []) if x.get("close")}
    common = sorted(set(ca) & set(cb))
    out: Series = {}
    for x in days:
        win = [k for k in common if k <= x]
        if len(win) <= n or win[-1] != x:
            out[x] = (None, "not_collected", f"{a} / {b} 这天日线不齐")
            continue
        s0, s1 = win[-1 - n], win[-1]
        out[x] = (round((ca[s1] / ca[s0] - cb[s1] / cb[s0]) * 100.0, 4), None, None)
    return out


def ret_series(
    bars: Sequence[Mapping[str, Any]], days: Sequence[date], *, latest_before: bool
) -> Series:
    """单日涨跌 %(纯函数)· `latest_before=True`:取严格早于 d 的最近一个交易日(隔夜美股对次日 A 股)."""
    ordered = sorted((b for b in bars if b.get("close")), key=lambda b: b["d"])
    rets: dict[date, float] = {}
    for p, c in zip(ordered, ordered[1:], strict=False):
        rets[c["d"]] = round((c["close"] / p["close"] - 1) * 100, 4)
    out: Series = {}
    for x in days:
        keys = [k for k in rets if (k < x if latest_before else k <= x)]
        if not keys or (not latest_before and x not in rets):
            out[x] = (None, "not_collected", "这天没有日线")
            continue
        k = max(keys)
        out[x] = (rets[k], None, f"数据日 {k}" if k != x else None)
    return out


def auction_follow_series(conn: Any, days: Sequence[date]) -> Series:
    """竞价强(竞价涨幅 ≥ AUCTION_STRONG_GAP_PCT 且开盘没封死)的票开盘后延续(收盘 > 开盘)的比例 · 盘中代理."""
    rows = conn.execute(
        """
        SELECT a.trade_date AS d, count(*) AS n, count(*) FILTER (WHERE q.close > q.open) AS hit
        FROM auction_snapshot_daily a
        JOIN daily_quotes q ON q.code = a.code AND q.trade_date = a.trade_date
        LEFT JOIN stk_limit_daily s ON s.code = a.code AND s.trade_date = a.trade_date
        WHERE a.trade_date = ANY(%s) AND a.gap_pct >= %s
          AND q.open IS NOT NULL AND q.close IS NOT NULL
          AND (s.up_limit IS NULL OR q.open < s.up_limit)
        GROUP BY a.trade_date
        """,
        (list(days), AUCTION_STRONG_GAP_PCT),
    ).fetchall()
    by = {r["d"]: r for r in rows}
    out: Series = {}
    for x in days:
        r = by.get(x)
        if r and int(r["n"]):
            out[x] = (round(int(r["hit"]) / int(r["n"]), 4), None, f"{r['hit']}/{r['n']} 只")
        else:
            out[x] = (None, "not_collected", "auction_snapshot_daily 这天没有竞价强的票(或没存档)")
    return out


def tail_effect_series(conn: Any, code: str, days: Sequence[date]) -> Series:
    """尾盘效应:指数代理 ETF 1 分钟线 14:30 收盘 → 当天最后一分钟收盘的涨跌 %(盘中代理)."""
    ds = list(days)
    a_rows = conn.execute(
        "SELECT DISTINCT ON (trade_date) trade_date AS d, close FROM intraday_bars_daily "
        "WHERE code = %s AND granularity = '1min' AND trade_date = ANY(%s) AND bar_time <= %s "
        "ORDER BY trade_date, bar_time DESC",
        (code, ds, TAIL_FROM),
    ).fetchall()
    b_rows = conn.execute(
        "SELECT DISTINCT ON (trade_date) trade_date AS d, close FROM intraday_bars_daily "
        "WHERE code = %s AND granularity = '1min' AND trade_date = ANY(%s) "
        "ORDER BY trade_date, bar_time DESC",
        (code, ds),
    ).fetchall()
    a_by = {r["d"]: _f(r["close"]) for r in a_rows}
    rows = [{"d": r["d"], "p1430": a_by.get(r["d"]), "p_close": r["close"]} for r in b_rows]
    by = {r["d"]: (_f(r["p1430"]), _f(r["p_close"])) for r in rows}
    out: Series = {}
    for x in days:
        a, b = by.get(x, (None, None))
        out[x] = (
            (round((b / a - 1) * 100, 4), None, None)
            if a and b
            else (None, "not_collected", f"{code} 这天没有 1 分钟线")
        )
    return out


def existing_misc_series(conn: Any, days: Sequence[date]) -> dict[str, Series]:
    """已有读数收进来:情绪五相 · 中证1000 隐波(IM)· IM 年化基差 · 未来 5 个交易日事件数."""
    ds = list(days)
    ph = conn.execute(
        "SELECT date AS d, phase, slot FROM sentiment_phase_daily WHERE date = ANY(%s) "
        "AND phase IS NOT NULL ORDER BY date, (slot = 'verified')",
        (ds,),
    ).fetchall()
    iv = conn.execute(
        "SELECT trade_date AS d, iv_atm, iv_z FROM index_option_iv_daily WHERE variety = 'IM' "
        "AND trade_date = ANY(%s)",
        (ds,),
    ).fetchall()
    bs = conn.execute(
        "SELECT DISTINCT ON (trade_date) trade_date AS d, annualized_pct FROM index_futures_basis_daily "
        "WHERE variety = 'IM' AND trade_date = ANY(%s) ORDER BY trade_date, days_to_expiry",
        (ds,),
    ).fetchall()
    ph_by: dict[date, str] = {}
    for r in ph:
        ph_by[r["d"]] = str(r["phase"])  # verified 排在最后 ⇒ 有 verified 取 verified
    iv_by = {r["d"]: r for r in iv}
    bs_by = {r["d"]: _f(r["annualized_pct"]) for r in bs}
    phase: Series = {}
    iv_atm: Series = {}
    iv_z: Series = {}
    basis: Series = {}
    for x in ds:
        phase[x] = (
            (ph_by[x], None, None) if x in ph_by else (None, "not_collected", "情绪五相这天没有行")
        )
        r = iv_by.get(x)
        iv_atm[x] = (
            (_f(r["iv_atm"]), None, None)
            if r and _f(r["iv_atm"]) is not None
            else (None, "not_collected", "IM 隐波这天没有行(结算价晚到下一班补)")
        )
        iv_z[x] = (
            (_f(r["iv_z"]), None, None)
            if r and _f(r["iv_z"]) is not None
            else (None, "not_collected", "IM 隐波 z 这天没有")
        )
        b = bs_by.get(x)
        basis[x] = (
            (b, None, None) if b is not None else (None, "not_collected", "IM 基差这天没有行")
        )
    return {
        "sentiment_phase": phase,
        "im_iv_atm": iv_atm,
        "im_iv_z": iv_z,
        "im_basis_annualized_pct": basis,
    }


def events_ahead(conn: Any, d: date) -> tuple[Any, str | None, str | None]:
    """未来 5 个交易日事件日历条数(已有 · event_calendar · 只对今天算)."""
    nxt = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date > %s AND is_trading_day "
        "ORDER BY trade_date LIMIT 5",
        (d,),
    ).fetchall()
    if not nxt:
        return (None, "not_collected", "交易日历里没有之后的交易日")
    hi = nxt[-1]["trade_date"]
    r = conn.execute(
        "SELECT count(*) AS n FROM event_calendar WHERE event_date > %s AND event_date <= %s",
        (d, hi),
    ).fetchone()
    return (int(r["n"]), None, f"{nxt[0]['trade_date']} ~ {hi}")


# ── 读数清单(顺序 = 页上的顺序)──────────────────────────────────────

NEW_READINGS: tuple[Reading, ...] = (
    Reading(
        "smallcap_vs_large_1d_pct",
        4,
        "中证2000 − 沪深300 当日(微盘代理)",
        "pct_0_100",
        "eod",
        "benchmark_quotes(932000 · 000300)",
    ),
    Reading(
        "smallcap_vs_large_5d_pct",
        4,
        "中证2000 − 沪深300 5 日",
        "pct_0_100",
        "eod",
        "benchmark_quotes(932000 · 000300)",
    ),
    Reading(
        "gz2000_vs_large_1d_pct",
        4,
        "国证2000 − 沪深300 当日",
        "pct_0_100",
        "eod",
        "benchmark_quotes(399303 · 000300)",
    ),
    Reading("lhb_list_n", 5, "龙虎榜上榜家数", "count", "eod", "lhb_list"),
    Reading("lhb_hot_money_seat_n", 5, "游资派系上榜席位次数", "count", "eod", "hot_money_detail"),
    Reading(
        "lhb_hot_money_net_yi", 5, "游资派系净买额", "yuan_yi", "eod", "hot_money_detail.net_amount"
    ),
    Reading(
        "lhb_inst_net_yi",
        5,
        "机构专用席位净买额",
        "yuan_yi",
        "eod",
        "lhb_inst.net_buy(机构专用 · 去重)",
    ),
    Reading(
        "broad_etf_amount_ratio",
        5,
        "宽基 ETF 成交额 ÷ 前 20 日均(托底放量)",
        "ratio",
        "eod",
        "etf_daily_quotes(国家队口径)",
    ),
    Reading(
        "smallcap_quant_median",
        5,
        "小市值票量化活跃度中位",
        "pct_0_100",
        "intraday_proxy",
        "stock_game_state_daily.quant_participation",
    ),
    Reading(
        "margin_balance_chg_1d_pct",
        5,
        "两融余额日变化(散户杠杆)",
        "pct_0_100",
        "t1",
        "margin_summary_daily.rzrqye",
    ),
    Reading(
        "sentiment_phase",
        3,
        "情绪五相",
        "n/a",
        "existing",
        "sentiment_phase_daily.phase",
        text=True,
    ),
    Reading(
        "im_iv_atm",
        6,
        "中证1000 平值隐波(IM)",
        "pct_0_100",
        "existing",
        "index_option_iv_daily.iv_atm",
    ),
    Reading("im_iv_z", 6, "IM 隐波 60 日 z", "ratio", "existing", "index_option_iv_daily.iv_z"),
    Reading(
        "im_basis_annualized_pct",
        6,
        "IM 近月年化基差",
        "pct_0_100",
        "existing",
        "index_futures_basis_daily.annualized_pct",
    ),
    Reading(
        "top_line_limit_share_pct",
        7,
        "涨停集中度(第一条线占全市场涨停)",
        "pct_0_100",
        "eod",
        "market_mainline_daily ∪ limit_list_daily",
    ),
    Reading(
        "top_line_streak_days",
        7,
        "主线持续天数(第一条线)",
        "days",
        "eod",
        "market_mainline_daily.streak_days",
    ),
    Reading(
        "line_rank_retention_top5",
        7,
        "线名次日间留存率(前 5 条)",
        "pct_0_1",
        "eod",
        "market_mainline_daily.rank",
    ),
    Reading(
        "top_line_tier_count",
        7,
        "第一条线梯队层数(首板 / 二板 / 高位 有几层)",
        "count",
        "eod",
        "market_mainline_daily",
    ),
    Reading(
        "top_line_name",
        7,
        "第一条线",
        "n/a",
        "eod",
        "market_mainline_daily.cluster_name",
        text=True,
    ),
    Reading(
        "style_small_vs_large_20d_pct",
        8,
        "跷跷板 · 小盘 vs 大盘 20 日",
        "pct_0_100",
        "existing",
        "fn:src.fetch.benchmark_style_indices.relative_return_pp",
    ),
    Reading(
        "style_growth_vs_value_20d_pct",
        8,
        "跷跷板 · 成长 vs 价值 20 日",
        "pct_0_100",
        "existing",
        "fn:src.fetch.benchmark_style_indices.relative_return_pp",
    ),
    Reading(
        "style_bj50_vs_a500_20d_pct",
        8,
        "跷跷板 · 北证50 vs A500 20 日",
        "pct_0_100",
        "existing",
        "fn:src.fetch.benchmark_style_indices.relative_return_pp",
    ),
    Reading(
        "us_spx_overnight_pct",
        9,
        "标普500 隔夜",
        "pct_0_100",
        "existing",
        "benchmark_quotes(^GSPC)",
    ),
    Reading(
        "us_ixic_overnight_pct",
        9,
        "纳斯达克 隔夜",
        "pct_0_100",
        "existing",
        "benchmark_quotes(^IXIC)",
    ),
    Reading("hsi_1d_pct", 9, "恒生指数 当日", "pct_0_100", "existing", "benchmark_quotes(HSI)"),
    Reading(
        "events_5td_n", 9, "未来 5 个交易日事件日历条数", "count", "existing", "event_calendar"
    ),
    Reading(
        "zz1000_gap_up_fade_freq20",
        10,
        "中证1000 近 20 日高开低走频率",
        "pct_0_1",
        "eod",
        "benchmark_quotes(000852)",
    ),
    Reading(
        "zz1000_gap_down_recover_freq20",
        10,
        "中证1000 近 20 日低开高走频率",
        "pct_0_1",
        "eod",
        "benchmark_quotes(000852)",
    ),
    Reading(
        "zz1000_close_below_open_freq20",
        10,
        "中证1000 近 20 日收盘低于开盘的频率",
        "pct_0_1",
        "eod",
        "benchmark_quotes(000852)",
    ),
    Reading(
        "hs300_gap_up_fade_freq20",
        10,
        "沪深300 近 20 日高开低走频率",
        "pct_0_1",
        "eod",
        "benchmark_quotes(000300)",
    ),
    Reading(
        "hs300_gap_down_recover_freq20",
        10,
        "沪深300 近 20 日低开高走频率",
        "pct_0_1",
        "eod",
        "benchmark_quotes(000300)",
    ),
    Reading(
        "hs300_close_below_open_freq20",
        10,
        "沪深300 近 20 日收盘低于开盘的频率",
        "pct_0_1",
        "eod",
        "benchmark_quotes(000300)",
    ),
    Reading(
        "auction_strong_follow_rate",
        10,
        "竞价强度可靠度(竞价强的票收盘高于开盘的比例)",
        "pct_0_1",
        "intraday_proxy",
        "auction_snapshot_daily ⋈ daily_quotes",
    ),
    Reading(
        "tail_effect_hs300_pct",
        10,
        "尾盘效应 · 沪深300(510300 代理 · 14:30→收盘)",
        "pct_0_100",
        "intraday_proxy",
        "intraday_bars_daily(510300 1min)",
    ),
    Reading(
        "tail_effect_zz1000_pct",
        10,
        "尾盘效应 · 中证1000(512100 代理 · 14:30→收盘)",
        "pct_0_100",
        "intraday_proxy",
        "intraday_bars_daily(512100 1min)",
    ),
)


# ── 补做:⑤ 产业资本 · ② 增量资金(无源)· ⑨ 日历(主稿 §5 L386 / L389 / L393)────

#: 产业资本与公告类的回看(交易日 · 含今天)· 日历前看窗(交易日)
CAPITAL_WINDOW_TD = 5
CAL_AHEAD_SHORT_TD = 5
CAL_AHEAD_LONG_TD = 20
#: 长假:相邻两个交易日相隔 ≥ 这么多个自然日(周末 = 3)
LONG_HOLIDAY_GAP_DAYS = 4
#: 重要会议与数据日:事件日历里认这几类
MAJOR_EVENT_KINDS: tuple[str, ...] = ("meeting", "data_release", "policy_window")
#: 库里没有源的那几条(页上照印「缺 · 无源」· 回执列缺哪个源)
NO_SOURCE: dict[str, str] = {
    "new_fund_issuance_yi": "新发基金规模:库里没有基金发行表(要接 tushare fund_basic 发行日 · 或东财新发基金)",
    "buyback_loan_yi": "回购增持专项贷款:库里没有这类公告的结构化表(公告标题里有 · 金额在正文)",
}


def _windows(
    cal: Sequence[date], days: Sequence[date], back: int, ahead: int
) -> dict[date, tuple[date, date, date]]:
    """交易日 x → (往回第 back 个交易日 · x 之后第 ahead 个交易日 · x)(纯函数 · 日历不够就到头)."""
    idx = {x: i for i, x in enumerate(cal)}
    out: dict[date, tuple[date, date, date]] = {}
    for x in days:
        i = idx.get(x)
        if i is None:
            continue
        out[x] = (cal[max(0, i - back + 1)], cal[min(len(cal) - 1, i + ahead)], x)
    return out


def calendar_countdowns(cal: Sequence[date], x: date) -> dict[str, int | None]:
    """日历读数(纯函数):距长假前最后一个交易日 · 长假后第几个交易日 · 距月末 / 季末最后一个交易日(0 = 就是今天)."""
    if x not in cal:
        return {
            "to_holiday": None,
            "since_holiday": None,
            "to_month_end": None,
            "to_quarter_end": None,
        }
    i = cal.index(x)
    to_h = None
    for j in range(i, len(cal) - 1):
        if (cal[j + 1] - cal[j]).days >= LONG_HOLIDAY_GAP_DAYS:
            to_h = j - i
            break
    since = None
    for j in range(i, 0, -1):
        if (cal[j] - cal[j - 1]).days >= LONG_HOLIDAY_GAP_DAYS:
            since = i - j
            break
    to_m: int | None = sum(1 for y in cal[i + 1 :] if y.year == x.year and y.month == x.month)
    q = (x.month - 1) // 3
    to_q = sum(1 for y in cal[i + 1 :] if y.year == x.year and (y.month - 1) // 3 == q)
    last_in_cal = cal[-1]
    if last_in_cal.year == x.year and last_in_cal.month == x.month:
        to_m = None  # 日历没覆盖到月底 ⇒ 判不出
    return {
        "to_holiday": to_h,
        "since_holiday": since,
        "to_month_end": to_m,
        "to_quarter_end": to_q,
    }


def _trade_yi(rows: Sequence[Mapping[str, Any]]) -> float:
    """股东增减持金额(亿 · 股数 × 均价 · 均价缺按 0 · 纯函数)."""
    return round(sum((_f(r["change_vol"]) or 0) * (_f(r["avg_price"]) or 0) for r in rows) / 1e8, 4)


def capital_calendar_series(conn: Any, days: Sequence[date]) -> dict[str, Series]:
    """产业资本(回购预案 / 实施 · 股东增减持)· 日历(解禁 · 财报预约披露 · 业绩预告 · 重要会议 · 长假 · 月末季末)."""
    ds = sorted(days)
    lo, hi = ds[0] - timedelta(days=20), ds[-1]
    cal = [
        r["trade_date"]
        for r in conn.execute(
            "SELECT trade_date FROM trade_calendar WHERE trade_date BETWEEN %s AND %s AND is_trading_day ORDER BY trade_date",
            (lo - timedelta(days=200), hi + timedelta(days=200)),
        ).fetchall()
    ]
    win = _windows(cal, ds, CAPITAL_WINDOW_TD, CAL_AHEAD_LONG_TD)
    win5 = _windows(cal, ds, CAPITAL_WINDOW_TD, CAL_AHEAD_SHORT_TD)
    rep = conn.execute(
        "SELECT ann_date, proc FROM repurchase_announcements WHERE ann_date BETWEEN %s AND %s",
        (lo, hi),
    ).fetchall()
    ht = conn.execute(
        "SELECT ann_date, in_de, change_vol, avg_price FROM holder_trade WHERE ann_date BETWEEN %s AND %s",
        (lo, hi),
    ).fetchall()
    fc = conn.execute(
        "SELECT ann_date FROM earnings_forecast WHERE ann_date BETWEEN %s AND %s", (lo, hi)
    ).fetchall()
    any_rep = conn.execute("SELECT max(ann_date) AS m FROM repurchase_announcements").fetchone()[
        "m"
    ]
    any_ht = conn.execute("SELECT max(ann_date) AS m FROM holder_trade").fetchone()["m"]
    unl = conn.execute(
        """
        SELECT c.x, count(DISTINCT u.code) FILTER (WHERE u.float_date <= c.x5) AS n5,
               sum(u.float_share * q.close) FILTER (WHERE u.float_date <= c.x5) AS mv5,
               sum(u.float_share * q.close) AS mv20
        FROM (SELECT unnest(%(xs)s::date[]) AS x, unnest(%(x5)s::date[]) AS x5, unnest(%(x20)s::date[]) AS x20) c
        JOIN share_float_unlock u ON u.float_date > c.x AND u.float_date <= c.x20 AND (u.ann_date IS NULL OR u.ann_date <= c.x)
        LEFT JOIN daily_quotes q ON q.code = u.code AND q.trade_date = c.x
        GROUP BY c.x
        """,
        {"xs": ds, "x5": [win5[x][1] for x in ds], "x20": [win[x][1] for x in ds]},
    ).fetchall()
    unl_by = {r["x"]: r for r in unl}
    disc = conn.execute(
        """
        SELECT c.x, count(DISTINCT d.code) AS n
        FROM (SELECT unnest(%(xs)s::date[]) AS x, unnest(%(x20)s::date[]) AS x20) c
        JOIN disclosure_date d ON d.pre_date > c.x AND d.pre_date <= c.x20
        GROUP BY c.x
        """,
        {"xs": ds, "x20": [win[x][1] for x in ds]},
    ).fetchall()
    disc_by = {r["x"]: int(r["n"]) for r in disc}
    disc_max = conn.execute("SELECT max(pre_date) AS m FROM disclosure_date").fetchone()["m"]
    ev = conn.execute(
        "SELECT event_date, kind, title, created_at FROM event_calendar WHERE kind = ANY(%s) AND event_date BETWEEN %s AND %s",
        (list(MAJOR_EVENT_KINDS), lo, hi + timedelta(days=40)),
    ).fetchall()
    out: dict[str, Series] = {
        k: {}
        for k in (
            "buyback_plan_n_5d",
            "buyback_exec_n_5d",
            "holder_reduce_n_5d",
            "holder_reduce_yi_5d",
            "holder_increase_yi_5d",
            "unlock_n_next5",
            "unlock_mv_yi_next5",
            "unlock_mv_yi_next20",
            "disclosure_n_next20",
            "forecast_ann_n_5d",
            "major_events_next5",
            "td_to_long_holiday",
            "td_since_long_holiday",
            "td_to_month_end",
            "td_to_quarter_end",
            *NO_SOURCE,
        )
    }
    for x in ds:
        if x not in win:
            for s in out.values():
                s[x] = (None, "not_collected", "交易日历里没有这天")
            continue
        start, x20, _ = win[x]
        x5 = win5[x][1]

        def in_win(dt: Any, a: date = start, b: date = x) -> bool:
            return dt is not None and a <= dt <= b

        if any_rep is None or any_rep < x - timedelta(days=7):
            for k in ("buyback_plan_n_5d", "buyback_exec_n_5d"):
                out[k][x] = (
                    None,
                    "not_collected",
                    f"repurchase_announcements 最新 {any_rep}(没跟上)",
                )
        else:
            out["buyback_plan_n_5d"][x] = (
                sum(1 for r in rep if in_win(r["ann_date"]) and r["proc"] == "预案"),
                None,
                "回购预案(近 5 个交易日公告)",
            )
            out["buyback_exec_n_5d"][x] = (
                sum(1 for r in rep if in_win(r["ann_date"]) and r["proc"] in ("实施", "完成")),
                None,
                "回购实施 / 完成",
            )
        if any_ht is None or any_ht < x - timedelta(days=7):
            for k in ("holder_reduce_n_5d", "holder_reduce_yi_5d", "holder_increase_yi_5d"):
                out[k][x] = (None, "not_collected", f"holder_trade 最新 {any_ht}(没跟上)")
        else:
            de = [r for r in ht if in_win(r["ann_date"]) and r["in_de"] == "DE"]
            inc = [r for r in ht if in_win(r["ann_date"]) and r["in_de"] == "IN"]
            out["holder_reduce_n_5d"][x] = (len(de), None, "股东减持公告(近 5 个交易日)")
            out["holder_reduce_yi_5d"][x] = (
                _trade_yi(de),
                None,
                "减持股数 × 均价(均价缺的行按 0 计)",
            )
            out["holder_increase_yi_5d"][x] = (_trade_yi(inc), None, "增持股数 × 均价")
        u = unl_by.get(x)
        out["unlock_n_next5"][x] = (int(u["n5"]) if u else 0, None, f"{x} 之后 5 个交易日(到 {x5})")
        out["unlock_mv_yi_next5"][x] = (
            round(float(u["mv5"] or 0) / 1e8, 2) if u else 0.0,
            None,
            "解禁股数 × 当天收盘",
        )
        out["unlock_mv_yi_next20"][x] = (
            round(float(u["mv20"] or 0) / 1e8, 2) if u else 0.0,
            None,
            f"到 {x20}",
        )
        if disc_max is None or disc_max <= x:
            out["disclosure_n_next20"][x] = (
                None,
                "not_collected",
                f"预约披露日表最晚排到 {disc_max} ⇒ 下一期还没公布",
            )
        else:
            out["disclosure_n_next20"][x] = (
                disc_by.get(x, 0),
                None,
                f"预约披露日在 {x} 之后 20 个交易日内的票",
            )
        out["forecast_ann_n_5d"][x] = (
            sum(1 for r in fc if in_win(r["ann_date"])),
            None,
            "业绩预告公告(近 5 个交易日)",
        )
        evs = [r for r in ev if x < r["event_date"] <= x5]
        out["major_events_next5"][x] = (
            len(evs),
            None,
            " · ".join(
                f"{r['event_date']:%m-%d} {str(r['title'])[:16]}"
                for r in sorted(evs, key=lambda r: r["event_date"])[:3]
            )
            or "未来 5 个交易日事件日历里没有会议 / 数据 / 政策窗",
        )
        cd = calendar_countdowns(cal, x)
        for k, ck in (
            ("td_to_long_holiday", "to_holiday"),
            ("td_since_long_holiday", "since_holiday"),
            ("td_to_month_end", "to_month_end"),
            ("td_to_quarter_end", "to_quarter_end"),
        ):
            v = cd[ck]
            out[k][x] = (v, None, None) if v is not None else (None, "unknown", "交易日历覆盖不到")
        for k, why in NO_SOURCE.items():
            out[k][x] = (None, "not_collected", f"缺 · 无源 · {why}")
    return out


SUPP_READINGS: tuple[Reading, ...] = (
    Reading("new_fund_issuance_yi", 2, "新发基金规模(增量资金)", "yuan_yi", "eod", "—(无源)"),
    Reading("buyback_loan_yi", 2, "回购增持专项贷款(增量资金)", "yuan_yi", "eod", "—(无源)"),
    Reading(
        "buyback_plan_n_5d",
        5,
        "产业资本 · 回购预案家数(近 5 日)",
        "count",
        "eod",
        "repurchase_announcements.proc",
    ),
    Reading(
        "buyback_exec_n_5d",
        5,
        "产业资本 · 回购实施 / 完成公告(近 5 日)",
        "count",
        "eod",
        "repurchase_announcements.proc",
    ),
    Reading(
        "holder_reduce_n_5d",
        5,
        "产业资本 · 股东减持公告(近 5 日)",
        "count",
        "eod",
        "holder_trade.in_de",
    ),
    Reading(
        "holder_reduce_yi_5d",
        5,
        "产业资本 · 减持额(近 5 日)",
        "yuan_yi",
        "eod",
        "holder_trade.change_vol × avg_price",
    ),
    Reading(
        "holder_increase_yi_5d",
        5,
        "产业资本 · 增持额(近 5 日)",
        "yuan_yi",
        "eod",
        "holder_trade.change_vol × avg_price",
    ),
    Reading(
        "unlock_n_next5", 9, "解禁 · 未来 5 个交易日解禁家数", "count", "eod", "share_float_unlock"
    ),
    Reading(
        "unlock_mv_yi_next5",
        9,
        "解禁 · 未来 5 个交易日解禁市值",
        "yuan_yi",
        "eod",
        "share_float_unlock × daily_quotes.close",
    ),
    Reading(
        "unlock_mv_yi_next20",
        9,
        "解禁 · 未来 20 个交易日解禁市值",
        "yuan_yi",
        "eod",
        "share_float_unlock × daily_quotes.close",
    ),
    Reading(
        "disclosure_n_next20",
        9,
        "财报窗口 · 未来 20 个交易日预约披露家数",
        "count",
        "eod",
        "disclosure_date.pre_date",
    ),
    Reading(
        "forecast_ann_n_5d",
        9,
        "预告窗口 · 业绩预告公告(近 5 日)",
        "count",
        "eod",
        "earnings_forecast.ann_date",
    ),
    Reading(
        "major_events_next5",
        9,
        "重要会议与数据日(未来 5 个交易日)",
        "count",
        "existing",
        "event_calendar(meeting · data_release · policy_window)",
    ),
    Reading(
        "td_to_long_holiday",
        9,
        "距长假前最后一个交易日(0 = 今天)",
        "days",
        "existing",
        "trade_calendar",
    ),
    Reading(
        "td_since_long_holiday",
        9,
        "长假后第几个交易日(0 = 今天是节后第一天)",
        "days",
        "existing",
        "trade_calendar",
    ),
    Reading("td_to_month_end", 9, "距月末最后一个交易日", "days", "existing", "trade_calendar"),
    Reading("td_to_quarter_end", 9, "距季末最后一个交易日", "days", "existing", "trade_calendar"),
)


def readings_catalogue() -> tuple[Reading, ...]:
    """全部读数(全景页已有那几条 + 新算 · 按维排)."""
    pano = tuple(
        Reading(
            k,
            dim,
            lab,
            unit,
            basis,
            "etf_fund_daily(九只宽基 · 份额差 × 当日净值 · 全景页同口径 · 份额到齐后补算)"
            if k in ETF_NET_KEYS
            else f"intraday_analysis(market_panorama_daily).readings.{cn}",
        )
        for k, dim, lab, cn, unit, _m, basis in PANORAMA_READINGS
    )
    return tuple(sorted(pano + NEW_READINGS + SUPP_READINGS, key=lambda r: r.dim))


def collect_series(conn: Any, d: date) -> tuple[list[date], dict[str, Series]]:
    """截到 d 为止的全部序列(d 之后的数一律不读)· 单段失败只缺那几条(写进说明 · 不毁整页)."""
    from src.fetch.benchmark_style_indices import STYLE_PAIRS

    days_desc = trading_days_desc(conn, d, FETCH_LOOKBACK_TD)
    if not days_desc or days_desc[0] != d:
        raise ValueError(f"{d} 不是交易日(或交易日历缺)")
    days = list(days_desc)
    series: dict[str, Series] = {}
    lo, hi = min(days) - timedelta(days=10), d

    def _try(name: str, fn: Callable[[], dict[str, Series]]) -> None:
        try:
            with conn.transaction():
                series.update(fn())
        except Exception as e:  # noqa: BLE001 · 单段隔离
            logger.warning(f"market_dims · {name} 失败 · {type(e).__name__}: {e!s:.160}")
            series[f"__error__{name}"] = {d: (None, "unknown", f"{type(e).__name__}: {e!s:.120}")}

    _try("全景页", lambda: panorama_series(conn, days))
    # 台账 M026:宽基 ETF 两条改现读份额表(全景页 20:01 落时份额还没到)· 这一段读失败 ⇒ 留全景页的值
    _try("宽基净申购", lambda: broad_etf_net_series(conn, days, d))
    _try("龙虎榜", lambda: lhb_series(conn, days))
    _try("宽基放量", lambda: {"broad_etf_amount_ratio": broad_etf_amount_series(conn, days_desc)})
    _try("量化活跃度", lambda: {"smallcap_quant_median": smallcap_quant_series(conn, days)})
    _try("两融", lambda: {"margin_balance_chg_1d_pct": margin_series(conn, days)})
    _try("主线结构", lambda: mainline_series(conn, days))
    _try("已有杂项", lambda: existing_misc_series(conn, days))
    _try("竞价可靠度", lambda: {"auction_strong_follow_rate": auction_follow_series(conn, days)})
    _try(
        "尾盘效应",
        lambda: {
            "tail_effect_hs300_pct": tail_effect_series(conn, "510300", days),
            "tail_effect_zz1000_pct": tail_effect_series(conn, "512100", days),
        },
    )

    def _index_part() -> dict[str, Series]:
        codes = {"000852", "000300", "932000", "399303", "^GSPC", "^IXIC", "HSI"}
        codes |= {c for _n, x, y in STYLE_PAIRS for c in (x, y)}
        bars = _index_bars(conn, sorted(codes), lo - timedelta(days=60), hi)
        out: dict[str, Series] = {}
        for code, tag in (("000852", "zz1000"), ("000300", "hs300")):
            f = intraday_freq_series(bars.get(code, []), days)
            out[f"{tag}_gap_up_fade_freq20"] = f["gap_up_fade"]
            out[f"{tag}_gap_down_recover_freq20"] = f["gap_down_recover"]
            out[f"{tag}_close_below_open_freq20"] = f["close_below_open"]
        out["smallcap_vs_large_1d_pct"] = relative_series(bars, "932000", "000300", 1, days)
        out["smallcap_vs_large_5d_pct"] = relative_series(bars, "932000", "000300", 5, days)
        out["gz2000_vs_large_1d_pct"] = relative_series(bars, "399303", "000300", 1, days)
        keys = (
            "style_small_vs_large_20d_pct",
            "style_growth_vs_value_20d_pct",
            "style_bj50_vs_a500_20d_pct",
        )
        for key, (_name, x, y) in zip(keys, STYLE_PAIRS, strict=True):
            out[key] = relative_series(bars, x, y, 20, days)
        out["us_spx_overnight_pct"] = ret_series(bars.get("^GSPC", []), days, latest_before=True)
        out["us_ixic_overnight_pct"] = ret_series(bars.get("^IXIC", []), days, latest_before=True)
        out["hsi_1d_pct"] = ret_series(bars.get("HSI", []), days, latest_before=False)
        return out

    _try("指数", _index_part)
    _try("产业资本与日历", lambda: capital_calendar_series(conn, days))
    try:
        series["events_5td_n"] = {d: events_ahead(conn, d)}
    except Exception as e:  # noqa: BLE001
        series["events_5td_n"] = {d: (None, "unknown", f"{type(e).__name__}: {e!s:.120}")}
    return days_desc, series


def _reading_row(
    rdg: Reading,
    s: Series | None,
    days_desc: Sequence[date],
    d: date,
    errors: Mapping[str, str | None],
) -> dict[str, Any]:
    """一条读数今天那一行(纯函数 · `compute` 与份额到齐后补算共用)."""
    miss: str | None
    note: str | None
    if s is None:
        seg = next(iter(errors.items()), None)
        val, miss, note = None, "unknown", f"这一段读失败({seg[1] if seg else '没算到'})"
    else:
        val, miss, note = s.get(d, (None, "not_collected", "这天没有值"))
    num = {x: v[0] for x, v in (s or {}).items() if isinstance(v[0], (int, float))}
    stats = (
        window_stats(num, days_desc, d)
        if not rdg.text
        else {
            "q20": None,
            "q120": None,
            "q_gap": None,
            "n20": None,
            "n120": None,
            "med20": None,
            "med120": None,
        }
    )
    return {
        "trade_date": d,
        "reading_key": rdg.key,
        "dim": rdg.dim,
        "label": rdg.label,
        "value": val if (not rdg.text and isinstance(val, (int, float))) else None,
        "value_text": str(val) if (rdg.text and val is not None) else None,
        "unit": rdg.unit,
        "basis": rdg.basis,
        **stats,
        "missing": None if val is not None else (miss or "not_collected"),
        "source": rdg.source,
        "note": note,
    }


# rule:state.two_layer
def compute(
    conn: Any, d: date, *, hk_open: Callable[[date], bool | None] | None = None
) -> list[dict[str, Any]]:
    """今天的全部读数行(不写库 · 截到 d 为止).

    `hk_open`(可选 · 作业传港股开市探针 `ifind_ah_premium.hk_traded_on`):恒指那条今天没有日线时问一次 ——
    港股休市(A 股照开)⇒ 印「休市」不印缺(台账 M026);判不了 ⇒ 照印缺。
    """
    days_desc, series = collect_series(conn, d)
    errors = {
        k[len("__error__") :]: v[d][2] for k, v in series.items() if k.startswith("__error__")
    }
    rows = [
        _reading_row(rdg, series.get(rdg.key), days_desc, d, errors) for rdg in readings_catalogue()
    ]
    if hk_open is not None:
        for r in rows:
            if r["reading_key"] == "hsi_1d_pct" and r["value"] is None:
                try:
                    opened = hk_open(d)
                except Exception as e:  # noqa: BLE001 · 探针失败 ⇒ 照印缺
                    logger.warning(
                        f"market_dims · 港股开市探针失败 · {type(e).__name__}: {e!s:.80}"
                    )
                    opened = None
                if opened is False:
                    r["missing"], r["note"] = (
                        "not_applicable",
                        f"{HK_CLOSED_NOTE}A 股照开 · 不是缺数",
                    )
    return rows


_SQL_UPSERT = """
INSERT INTO market_dims_daily (trade_date, reading_key, dim, label, value, value_text, unit, basis,
    q20, q120, q_gap, n20, n120, med20, med120, missing, source, note, built_at)
VALUES (%(trade_date)s, %(reading_key)s, %(dim)s, %(label)s, %(value)s, %(value_text)s, %(unit)s, %(basis)s,
    %(q20)s, %(q120)s, %(q_gap)s, %(n20)s, %(n120)s, %(med20)s, %(med120)s, %(missing)s, %(source)s, %(note)s, now())
ON CONFLICT (trade_date, reading_key) DO UPDATE SET
    dim = EXCLUDED.dim, label = EXCLUDED.label, value = EXCLUDED.value, value_text = EXCLUDED.value_text,
    unit = EXCLUDED.unit, basis = EXCLUDED.basis, q20 = EXCLUDED.q20, q120 = EXCLUDED.q120,
    q_gap = EXCLUDED.q_gap, n20 = EXCLUDED.n20, n120 = EXCLUDED.n120, med20 = EXCLUDED.med20,
    med120 = EXCLUDED.med120, missing = EXCLUDED.missing, source = EXCLUDED.source, note = EXCLUDED.note,
    built_at = now()
"""


def write(conn: Any, d: date, rows: Sequence[Mapping[str, Any]]) -> int:
    conn.execute("DELETE FROM market_dims_daily WHERE trade_date = %s", (d,))
    for r in rows:
        conn.execute(_SQL_UPSERT, dict(r))
    return len(rows)


def run_market_dims(d: date | None = None) -> dict[str, Any]:
    from src.db.pool import db_session
    from src.fetch.ifind_ah_premium import hk_traded_on

    d = d or today_cn()
    with db_session() as conn:
        rows = compute(conn, d, hk_open=hk_traded_on)
        n = write(conn, d, rows)
        conn.commit()
    miss = [r["reading_key"] for r in rows if r["missing"]]
    return {"date": str(d), "rows": n, "missing": miss}


@scheduled_job(
    trigger="cron",
    operation="market_dims",
    trading_day_only=True,
    hour=22,
    minute=10,
    day_of_week="mon-fri",
)
def job_market_dims() -> dict[str, Any]:
    """交易日 22:10 · 市场十维读数(龙虎榜复核 21:05 · 资金身份重算 22:00 之后 · 小市值量化活跃度要读当天那一版 · 0-LLM · 只印读数)."""
    from src.db.job_receipts import note_receipt

    out = run_market_dims()
    note_receipt(
        rows_written=out["rows"],
        covers_date=_dt.date.fromisoformat(out["date"]),
        degraded=bool(out["missing"]),
        source="market_dims_daily ← 全景页 · 龙虎榜 · 席位 · ETF · 两融 · 主线页 · 指数日线 · 竞价存档 · 1 分钟线",
    )
    return out


# ── 份额到齐后补算(台账 M026 · ETF 那几班顺手调 · 不另排程)────────────────────────────────────


#: 晚到的读数(22:10 那一版常空 · 原料到了之后只填空值):宽基 ETF 两条(份额 19:50 ~ 23:20)· 恒指当日(港股 16:10 收 · 原 15:40 那班恒缺)
LATE_KEYS: tuple[str, ...] = (*ETF_NET_KEYS, "hsi_1d_pct")


def etf_rows(conn: Any, d: date) -> list[dict[str, Any]]:
    """d 那天晚到的几条读数行(`LATE_KEYS` · 与 `compute` 同一个行构造 · 截到 d)."""
    days_desc = trading_days_desc(conn, d, FETCH_LOOKBACK_TD)
    days = list(days_desc)
    series = broad_etf_net_series(conn, days, d)
    bars = _index_bars(conn, ["HSI"], min(days) - timedelta(days=10), d)
    series["hsi_1d_pct"] = ret_series(bars.get("HSI", []), days, latest_before=False)
    cat = {r.key: r for r in readings_catalogue()}
    return [_reading_row(cat[k], series.get(k), days_desc, d, {}) for k in LATE_KEYS]


_SQL_FILL = """
UPDATE market_dims_daily SET value = %(value)s, q20 = %(q20)s, q120 = %(q120)s, q_gap = %(q_gap)s,
    n20 = %(n20)s, n120 = %(n120)s, med20 = %(med20)s, med120 = %(med120)s, missing = NULL,
    source = %(source)s, note = %(note)s, built_at = now()
WHERE trade_date = %(trade_date)s AND reading_key = %(reading_key)s AND value IS NULL
"""


def fill_pending_etf_conn(
    conn: Any, today: date, *, lookback_td: int = ETF_FILL_LOOKBACK_TD
) -> dict[str, Any]:
    """近 `lookback_td` 个交易日里晚到的几条(`LATE_KEYS`)还空着的行 ⇒ 原料到了就补上(只填空值 · 已有值的行不动 · 调用方提交).

    一行只补一次(`value IS NULL` 才写)· 补上的行 `built_at` = 补算时刻 · `note` 记下补之前那一版的缺失语义。
    """
    days = sorted(trading_days_desc(conn, today, lookback_td))
    empty = conn.execute(
        "SELECT trade_date, reading_key, missing, note FROM market_dims_daily "
        "WHERE reading_key = ANY(%s) AND value IS NULL AND trade_date = ANY(%s)",
        (list(LATE_KEYS), days),
    ).fetchall()
    want: dict[date, dict[str, Mapping[str, Any]]] = {}
    for r in empty:
        want.setdefault(r["trade_date"], {})[r["reading_key"]] = r
    filled: list[str] = []
    still: list[str] = []
    stamp = now_cn().strftime("%m-%d %H:%M")
    for d in sorted(want):
        for row in etf_rows(conn, d):
            old = want[d].get(row["reading_key"])
            if old is None:
                continue
            tag = f"{d} {row['reading_key']}"
            if row["value"] is None:
                still.append(f"{tag}({row['missing']})")
                continue
            row["note"] = (
                f"原版 {old['missing'] or '空'}({str(old['note'] or '')[:40]})· 原料到齐后补算 @{stamp}"
            )
            conn.execute(_SQL_FILL, dict(row))
            filled.append(tag)
    return {"filled": filled, "still_empty": still}


def fill_pending_etf(today: date | None = None) -> dict[str, Any]:
    """ETF 份额那几班(23:20 · 次晨 08:40 …)写完后顺手调:空着的宽基 ETF 两条补上(读不成抛给调用方)."""
    from src.db.pool import db_session

    with db_session() as conn:
        out = fill_pending_etf_conn(conn, today or today_cn())
        conn.commit()
    return out


# ── 读函数 · 证据包页 ────────────────────────────────────────────────


def latest(conn: Any, d: date) -> dict[str, Any]:
    """截至 d 最近一个数据日的十维读数(读函数 · 给别的包)· 返 {data_date, dims:{维号:{name, readings:[行]}}, by_key:{键:行}}.

    游标级 dict_row(收尾 A ① · 铁律 26:市场对象卡经 `mainline_degree.multiweek` 用 MCP 的元组行连接读它 ⇒ 不靠连接的 row_factory)."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM market_dims_daily WHERE trade_date <= %s", (d,)
        )
        r = cur.fetchone()
        dd = r["d"] if r else None
        if dd is None:
            return {"data_date": None, "dims": {}, "by_key": {}, "missing": "not_collected"}
        cur.execute(
            "SELECT * FROM market_dims_daily WHERE trade_date = %s ORDER BY dim, reading_key",
            (dd,),
        )
        rows = cur.fetchall()
    dims: dict[int, dict[str, Any]] = {}
    by_key: dict[str, dict[str, Any]] = {}
    order = {rd.key: i for i, rd in enumerate(readings_catalogue())}
    for row in sorted(rows, key=lambda x: (x["dim"], order.get(x["reading_key"], 999))):
        item = {k: (float(v) if hasattr(v, "is_finite") else v) for k, v in dict(row).items()}
        by_key[row["reading_key"]] = item
        dims.setdefault(int(row["dim"]), {"name": DIM_NAMES[int(row["dim"])], "readings": []})[
            "readings"
        ].append(item)
    return {"data_date": dd, "dims": dims, "by_key": by_key, "missing": None}


def _fmt_v(r: Mapping[str, Any]) -> str:
    if r.get("value_text"):
        return str(r["value_text"])
    v = r.get("value")
    if v is None:
        note = str(r.get("note") or "")
        for prefix, text in _NOTE_TEXT:
            if note.startswith(prefix):
                return text
        return f"缺({r.get('missing') or 'not_collected'})"
    u = r.get("unit")
    if u == "pct_0_1":
        return f"{float(v) * 100:.1f}%"
    if u == "pct_0_100":
        return f"{float(v):+.2f}%"
    if u in ("count", "days"):
        return f"{int(float(v))}"
    return f"{float(v):.2f}"


def _fmt_q(r: Mapping[str, Any]) -> str:
    q20, q120, gap = r.get("q20"), r.get("q120"), r.get("q_gap")
    if q20 is None and q120 is None:
        return "分位 —"
    a = f"{float(q20):.2f}(n{r.get('n20')})" if q20 is not None else "—"
    b = f"{float(q120):.2f}(n{r.get('n120')})" if q120 is not None else "—"
    g = f" · 差 {float(gap):+.2f}" if gap is not None else ""
    return f"20 日分位 {a} ‖ 120 日分位 {b}{g}"


# rule:state.two_layer
def render_page(conn: Any, d: date) -> list[str]:
    """证据包「十维市场读数」页(研判场全景席读它写状态句与打法表 · 只印读数不出结论词)."""
    head = (
        "## 📐 十维市场读数(DEC-341 · 机器 · 规则 `state.two_layer` · 只印读数不出结论词 · 不是闸)"
    )
    lat = latest(conn, d)
    if lat["data_date"] is None:
        return [
            head,
            "- 🔴 `market_dims_daily` 截至今天没有行(作业 market_dims 没跑)—— 十维读数缺,不等于市场没状态",
            "",
        ]
    out = [
        head,
        f"- 数据日 {lat['data_date']} · 每行:今天的值 · 在自己近 20 日 ‖ 近 120 日分布里的分位(n = 有值的天数)· 两窗差 = 20 日分位 − 120 日分位 · 口径标在括号里",
        "- 读法:分位说的是「相对自己近期」,不说好坏、不说该不该买;状态句与打法表是你的判断(`top3_readings` 从这里挑)",
    ]
    if lat["data_date"] != d:
        out.append(f"- ⚠ 今天({d})没有行,印的是 {lat['data_date']} 的")
    for dim in sorted(lat["dims"]):
        blk = lat["dims"][dim]
        out.append(f"### {'①②③④⑤⑥⑦⑧⑨⑩'[dim - 1]} {blk['name']}")
        for r in blk["readings"]:
            note = f" · {r['note']}" if r.get("note") else ""
            out.append(
                f"- {r['label']}:**{_fmt_v(r)}**({BASIS_CN.get(str(r['basis']), r['basis'])})· {_fmt_q(r)}{note}"
            )
        if dim == 8:
            out.append(
                "- (簇级跷跷板对归包 B1 的 `seesaw_pairs_daily` · 并入后同页印 · 这里只有风格面三对)"
            )
        if dim == 9:
            out.append(
                "- 外盘映射底图:隔夜大动的项与联动最强的板块见哨兵预核包「外盘映射」段(`external_map.overnight_lines`)"
            )
    out.append("")
    return out


def render_page_standalone(d: date) -> list[str]:
    """证据包装配用(自开连接 · 读失败一行说明不毁包)."""
    from src.db.pool import db_session

    try:
        with db_session() as conn:
            return render_page(conn, d)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"十维读数页 · 读失败 · {type(e).__name__}: {e!s:.120}")
        return [f"## 📐 十维市场读数:读取失败({type(e).__name__})· 不等于市场没状态", ""]


def main(argv: list[str] | None = None) -> int:
    """手动入口:`python -m src.fetch.market_dims --fill-late [--lookback N]`(只填空值 · 补数用)."""
    import argparse

    from src.db.pool import db_session

    ap = argparse.ArgumentParser(description="市场十维读数 · 晚到读数补算(只填空值)")
    ap.add_argument("--fill-late", action="store_true", help="补近 N 个交易日里晚到读数的空值")
    ap.add_argument("--lookback", type=int, default=ETF_FILL_LOOKBACK_TD)
    a = ap.parse_args(argv)
    if not a.fill_late:
        ap.print_help()
        return 2
    with db_session() as conn:
        print(fill_pending_etf_conn(conn, today_cn(), lookback_td=a.lookback))
        conn.commit()
    return 0


__all__ = [
    "AUCTION_STRONG_GAP_PCT",
    "DIM_NAMES",
    "ETF_NET_KEYS",
    "HK_CLOSED_NOTE",
    "LATE_KEYS",
    "LONG_WINDOW_TD",
    "PENDING_NOTE",
    "SHORT_WINDOW_TD",
    "SMALLCAP_MCAP_MAX_YI",
    "Reading",
    "collect_series",
    "broad_etf_net_series",
    "compute",
    "etf_flow_by_day",
    "etf_net_series_from_flows",
    "etf_rows",
    "fill_pending_etf",
    "fill_pending_etf_conn",
    "intraday_freq_series",
    "job_market_dims",
    "latest",
    "pct_rank",
    "readings_catalogue",
    "relative_series",
    "render_page",
    "render_page_standalone",
    "ret_series",
    "run_market_dims",
    "window_stats",
    "write",
]


if __name__ == "__main__":
    raise SystemExit(main())
