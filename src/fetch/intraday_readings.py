"""盘中 5 分钟读数表 `intraday_readings_5min` · 纯函数 + 读写口(DEC-218 追加拍板 ⑧-3 · 阶段 2 步 10b · 2026-09-05).

## 它在链里的位置(⑧ 三层修法的数据面)

夜庭(段 A)给每仓的卖出腿挂**读数腿**(`{"all":[{"metric":"big_net_5m","op":"<","value":0}]}` · 条件语言不新造)
→ 本表每 5 分钟落三类票(持仓 ∪ 当日 armed 预案票 ∪ 方向内当日点火票)的最新读数
→ `trigger_scan` 求值时把本表**最新行**并进 `quote_facts`(`_SCAN_EVALUABLE_METRICS` 扩到 `READING_METRICS`)
→ 09:55 / 13:55 就绪包按三类票分页印最新行(am / pm 两槽 LLM **只读不算**)。

## 纪律

- **写方唯一** = `intraday_readings_job`(0-LLM);本模块只放纯函数与读写 SQL,不排程。
- **缺则 NULL,不猜**:每组取不到就留 NULL 并在 `sources` 里写 `missing`,就绪包印「未取」。
  十档(book)组 2026-09-08 起已接(`fetch_order_book` · `ths_rq` 十档 · `sources.book='ok:ifind_rq10'` · 派生 `ask_pressure` / `bid_support`);
  取不到时 `sources` 写 `missing`,仍不是配额限制(当初「L2 配额闸后」占位措辞让人把「没写代码」读成「配额不够」· 2026-09-08 订正)。
- 词表 `READING_METRICS` 是 ⑧-4 的九个读数腿名 —— `trigger_scan._SCAN_EVALUABLE_METRICS` 镜像它(测试钉两处相等)。
- 涨停池口径 = `fetch_limit_up_15min` 最新槽(`ladder_2plus ∪ leaders_top10` · **部分覆盖**,不是全池);
  `limit_list_daily` 是盘后表,盘中不可读 —— 方向内计数(`dir_limit_cnt`)按池口径,就绪包标明。
  🔴 G14(2026-10-12):**点火桶与涨停结构组**另并上全池源(`intraday_limit_watch` 快照 st='U' ∪ 本轮全 A 快照封板态 ·
  `late_seal_pool`)—— 原池漏掉 10 点后才封的首板;`dir_limit_cnt` 同批改按合并池口径(用户2026-10-12 拍板 · 与点火桶同口径)。
- S0 其余读数(板块强度 / 相对强度 / 资金与主动大单序列)住 `intraday_s0`(`intraday_analysis(task_id='s0_readings_5min')`),
  本模块就绪包段每票印一行「↳ S0」+ 段尾板块强度。
"""

from __future__ import annotations

import datetime as _dt
import json
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")
_CN = ZoneInfo("Asia/Shanghai")


def _hhmm(ts: Any) -> str | None:
    """timestamptz → 北京时刻 HH:MM(卡面 / 快照一律北京时刻 · 不随会话 tz 漂)."""
    if ts is None:
        return None
    if getattr(ts, "tzinfo", None) is not None:
        ts = ts.astimezone(_CN)
    return ts.strftime("%H:%M")


#: ⑧-4 读数腿词表(九个)· `trigger_scan._SCAN_EVALUABLE_METRICS` 镜像本表
READING_METRICS: tuple[str, ...] = (
    "vwap_rel",
    "big_net_5m",
    "big_net_day",
    "buy_sell_ratio",
    "up_min_share_slope",
    "seal_ratio",
    "blowup_cnt",
    "dir_limit_cnt",
    "mkt_blowup_rate",
)

#: 四类票桶名
BUCKET_HOLDING = "holding"
BUCKET_ARMED = "armed"
BUCKET_IGNITION = "ignition"
#: 🔴 W2a 组 5(W0-SPEC §1.4 末条 · DEC-338):`line` 桶 = 这一拍的**盯盘面**(当下最强线成员 ∪ 持仓线成员 ∪ 执行官点名 ·
#: `member_facts.build_member_ticks` 落的成员表)· 原「授权线确认事件的扩容名单」(门槛读梯队转正条件)随梯队 DEC-338 退役
BUCKET_LINE = "line"
#: W2a 回修 4:执行官当天点名的票(`desk_watch_names`)自己一个桶
BUCKET_NAMED = "named"
BUCKETS: tuple[str, ...] = (
    BUCKET_HOLDING,
    BUCKET_ARMED,
    BUCKET_IGNITION,
    BUCKET_LINE,
    BUCKET_NAMED,
)
_BUCKET_CN = {
    BUCKET_HOLDING: "持仓",
    BUCKET_ARMED: "卖出腿 armed 的预案票(持仓保护腿 · 买入腿已退)",
    BUCKET_IGNITION: "当日点火票(ignition 桶 = 涨停池 ∩ 方向成员 · 方向内 / 概念映射方向外逐行标)",
    BUCKET_LINE: "当下最强 10 条线的前排(每条线按角色序前 8 只 · 每拍随成员表)",
    BUCKET_NAMED: "执行官点名的票",
}
#: 每行的方向归属(写方 `intraday_readings_job` 落在 `sources.direction_face` · 判据 = D6 单一真相
#: `key_stocks ∪ 链图` = `direction_ignition.RESEARCH_FACE_SRCS`,与 `query_redflags.in_direction` 同一口径)
DIRECTION_FACE_IN = "in_direction"
DIRECTION_FACE_CONCEPT = "concept_only"
DIRECTION_FACE_OUTSIDE = "outside"
_FACE_TAG = {
    DIRECTION_FACE_IN: "🎯方向内",
    DIRECTION_FACE_CONCEPT: "〔概念映射 · 方向外〕",
    DIRECTION_FACE_OUTSIDE: "〔方向外〕",
}


def direction_face_tag(row: dict[str, Any]) -> str:
    """一行的方向归属标签(点火桶用)· 写方没落 `direction_face` 的旧行印「未记」,不猜."""
    src = row.get("sources")
    face = src.get("direction_face") if isinstance(src, dict) else None
    return _FACE_TAG.get(str(face), "〔方向归属未记 · 现查 query_redflags〕")


#: 表列(写口按此序 · 与 0224 迁移一致)
COLUMNS: tuple[str, ...] = (
    "code",
    "ts",
    "trade_date",
    "buckets",
    "price",
    "pct_change",
    "vwap",
    "vwap_rel",
    "vwap_slope",
    "new_high_cnt",
    "up_min_share",
    "up_min_share_slope",
    "big_net_5m",
    "big_net_day",
    "buy_sell_ratio",
    "ask_pressure",
    "bid_support",
    "seal_ratio",
    "blowup_cnt",
    "boards",
    "first_seal_time",
    "dir_limit_cnt",
    "dir_blowup_cnt",
    "mkt_limit_up_cnt",
    "mkt_limit_down_cnt",
    "mkt_blowup_rate",
    "mkt_up_cnt",
    "mkt_down_cnt",
    # ⑩-5 结构位(0225)· 卖出锚 = 压力位下方(前高 / 昨高 / 日内高)· 接回锚 = 承接位上方(VWAP / 开盘 / 昨收 / 前低)
    "lvl_prev_high",
    "lvl_yday_high",
    "lvl_day_high",
    "lvl_open",
    "lvl_prev_close",
    "lvl_prev_low",
    "amt_30m",
    "amt_prev_30m",
    "breakout_no_t",
    "position",
    "sources",
)
_JSON_COLS = frozenset({"position", "sources"})
#: 🔴 DEC-287 F-2 V1(迁移 0303 · expand):库里有这几列才写 —— 代码先部署、迁移未跑时 INSERT 不因 UndefinedColumn
#:    整轮失败(铁律 35 的错位窗 · 0078 事故同型)· 读法见数据字典 intraday_readings_5min.columns
OPTIONAL_COLUMNS: tuple[str, ...] = ("committee_native", "total_bid_vol", "total_ask_vol")

#: 结构位六列(⑩-5)· 顺序 = 卡面印法
LEVEL_COLUMNS: tuple[str, ...] = (
    "lvl_prev_high",
    "lvl_yday_high",
    "lvl_day_high",
    "lvl_open",
    "lvl_prev_close",
    "lvl_prev_low",
)
_LEVEL_CN = {
    "lvl_prev_high": "前高",
    "lvl_yday_high": "昨高",
    "lvl_day_high": "日内高",
    "lvl_open": "开盘",
    "lvl_prev_close": "昨收",
    "lvl_prev_low": "前低",
}
BREAKOUT_AMT_RATIO = 1.5
#: 炸板判据:触及涨停价后收盘跌破 涨停价 × (1 − 本值)(与 `eval_intraday_t_rules` D 腿同口径 0.995)
BLOWUP_BELOW_PCT = 0.005
#: 前高 / 前低回看交易日数
LEVEL_LOOKBACK_TD = 20


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


# ══ 纯函数 · 每组一个 ═══════════════════════════════════════════════════════


def _valid_px(v: Any) -> bool:
    """这根 bar 的收盘价能不能当真价用:空值 · 0 · 负数都不算(台账 #1306 · #1342).

    行情口偶尔对一根 bar 回 0(11-24 上午 2,813 行里 34 行 · 11-26 至少 8 次),旧代码只滤空值 ⇒
    把 0 当真价写进读数表,下游印出「−100% · 现价 0」并记成方向翻转、面板拿它盖持仓现价。
    股票与 ETF 的价不会是 0:这种 bar 当缺位丢掉,读数取上一根有效 bar(不猜、不补 0)。
    """
    x = _f(v)
    return x is not None and x > 0


def compute_bar_readings(
    bars: list[dict[str, Any]], *, prev_close: float | None = None, window: int = 6
) -> dict[str, Any]:
    """5 分钟 bar 序列(ASC)→ 买盘旺衰读数(⑧-3 第一组).

    - `vwap` = Σ(close·volume) / Σvolume(单位无关 · 成交额/成交量的单位在各源不一致,不用它们相除)
    - `vwap_rel` = price / vwap − 1(%)· `vwap_slope` = 最近 `window` 根内 vwap 的变化(%)
    - `new_high_cnt` = 创日内新高的 bar 数 · `up_min_share` = 最近 `window` 根里收涨 bar 占比
    - `up_min_share_slope` = 本窗占比 − 上一窗占比(买盘枯竭 = 新高 ∧ 占比与主动买入衰减 · D5 步①同源)
    空序列 ⇒ 全 None(不猜)。
    """
    out: dict[str, Any] = {
        "price": None,
        "pct_change": None,
        "vwap": None,
        "vwap_rel": None,
        "vwap_slope": None,
        "new_high_cnt": None,
        "up_min_share": None,
        "up_min_share_slope": None,
    }
    rows = [b for b in bars or [] if _valid_px(b.get("close"))]
    if not rows:
        return out
    cum_pv = 0.0
    cum_v = 0.0
    vwaps: list[float | None] = []
    day_high = float("-inf")
    new_high = 0
    ups: list[int] = []
    prev_c: float | None = None
    for b in rows:
        c = float(b["close"])
        v = _f(b.get("volume")) or 0.0
        h = _f(b.get("high"))
        cum_pv += c * v
        cum_v += v
        vwaps.append(cum_pv / cum_v if cum_v > 0 else None)
        if h is not None and h > day_high:
            day_high = h
            new_high += 1
        o = _f(b.get("open"))
        ref = prev_c if prev_c is not None else o
        ups.append(1 if (ref is not None and c > ref) else 0)
        prev_c = c
    price = float(rows[-1]["close"])
    out["price"] = price
    if prev_close:
        out["pct_change"] = round((price / prev_close - 1.0) * 100.0, 4)
    vw = vwaps[-1]
    out["vwap"] = round(vw, 6) if vw is not None else None
    if vw:
        out["vwap_rel"] = round((price / vw - 1.0) * 100.0, 4)
    vw_prev = vwaps[-1 - window] if len(vwaps) > window else None
    if vw_prev and vw:
        out["vwap_slope"] = round((vw / vw_prev - 1.0) * 100.0, 4)
    out["new_high_cnt"] = new_high
    cur = ups[-window:]
    out["up_min_share"] = round(sum(cur) / len(cur), 4)
    prev = ups[-2 * window : -window]
    if prev:
        out["up_min_share_slope"] = round(out["up_min_share"] - sum(prev) / len(prev), 4)
    return out


def compute_limit_readings(bars: list[dict[str, Any]], *, limit_px: float | None) -> dict[str, Any]:
    """5 分钟 bar 序列(ASC)→ 涨停结构里能从 bar 现算的两项(⑩-6 · 原判「盘中无源」是错的).

    - `blowup_cnt` = 炸板次数:bar 最高价触及涨停价 ⇒ 记「封住」;之后某根 bar **收盘** < 涨停价 × (1 − `BLOWUP_BELOW_PCT`)
      ⇒ 炸板 +1 并清「封住」态(再触及再算一次 · 回封后再炸计第二次)
    - `sealed_now` = 最后一根 bar 仍在封住态(收盘 ≥ 阈值且触及过)
    `limit_px` 认不出(板别 None / 昨收缺)⇒ `blowup_cnt` None(不猜)。
    """
    out: dict[str, Any] = {"blowup_cnt": None, "sealed_now": None, "touched_limit": None}
    rows = [b for b in bars or [] if _valid_px(b.get("close"))]
    if not rows or not limit_px or limit_px <= 0:
        return out
    thresh = limit_px * (1.0 - BLOWUP_BELOW_PCT)
    touched = False
    ever = False
    blowups = 0
    for b in rows:
        h = _f(b.get("high"))
        c = float(b["close"])
        if h is not None and h >= limit_px - 1e-9:
            touched = True
            ever = True
        if touched and c < thresh:
            blowups += 1
            touched = False
    out["blowup_cnt"] = blowups
    out["touched_limit"] = ever
    out["sealed_now"] = bool(touched)
    return out


def compute_structure_readings(
    bars: list[dict[str, Any]],
    *,
    prev_close: float | None,
    prev_high: float | None,
    prev_low: float | None,
    yday_high: float | None,
    up_min_share_slope: float | None,
    window: int = 6,
) -> dict[str, Any]:
    """结构位六列 + 量能两列 + 突破禁做标志(⑩-5 · 从分钟线与日线现算 · 印在卡上).

    - 压力位 = 前高(前 `LEVEL_LOOKBACK_TD` 交易日最高)/ 昨高 / 日内高;承接位 = VWAP / 开盘 / 昨收 / 前低
    - `amt_30m` / `amt_prev_30m` = 最近 `window` 根 / 再前 `window` 根的成交额之和(5 分钟 bar ⇒ 30 分钟)
    - `breakout_no_t` = 价 > max(前高, 昨高) ∧ `amt_30m ≥ BREAKOUT_AMT_RATIO × amt_prev_30m` ∧ `up_min_share_slope > 0`
      (三者任一读数缺 ⇒ None,不猜「不是突破」也不猜「是」)
    """
    out: dict[str, Any] = {
        "lvl_prev_high": prev_high,
        "lvl_yday_high": yday_high,
        "lvl_day_high": None,
        "lvl_open": None,
        "lvl_prev_close": prev_close,
        "lvl_prev_low": prev_low,
        "amt_30m": None,
        "amt_prev_30m": None,
        "breakout_no_t": None,
    }
    rows = [b for b in bars or [] if _f(b.get("close")) is not None]
    if not rows:
        return out
    highs = [_f(b.get("high")) for b in rows]
    highs_ok = [h for h in highs if h is not None]
    out["lvl_day_high"] = max(highs_ok) if highs_ok else None
    out["lvl_open"] = _f(rows[0].get("open"))
    amts = [_f(b.get("amount")) or 0.0 for b in rows]
    cur = amts[-window:]
    out["amt_30m"] = round(sum(cur), 2)
    prev = amts[-2 * window : -window]
    out["amt_prev_30m"] = round(sum(prev), 2) if prev else None
    pressure = [p for p in (prev_high, yday_high) if p is not None and p > 0]
    price = float(rows[-1]["close"])
    if pressure and out["amt_prev_30m"] and up_min_share_slope is not None:
        out["breakout_no_t"] = bool(
            price > max(pressure)
            and out["amt_30m"] >= BREAKOUT_AMT_RATIO * out["amt_prev_30m"]
            and up_min_share_slope > 0
        )
    return out


def level_lines(row: dict[str, Any]) -> str:
    """一行结构位(卡面 / 就绪包同一印法):压力位三项 · 承接位四项(含 VWAP)· 突破勿T 标志."""
    press = " / ".join(
        f"{_LEVEL_CN[c]} {_cell(row.get(c), '{:.2f}')}"
        for c in ("lvl_prev_high", "lvl_yday_high", "lvl_day_high")
    )
    supp = " / ".join(
        [f"VWAP {_cell(row.get('vwap'), '{:.2f}')}"]
        + [
            f"{_LEVEL_CN[c]} {_cell(row.get(c), '{:.2f}')}"
            for c in ("lvl_open", "lvl_prev_close", "lvl_prev_low")
        ]
    )
    flag = row.get("breakout_no_t")
    tag = "🚫突破中·勿做T" if flag else ("突破:否" if flag is False else "突破:未取")
    return f"压力位 {press} · 承接位 {supp} · {tag}"


def _order_ts(o: dict[str, Any]) -> _dt.datetime | None:
    raw = str(o.get("datetime") or "")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return _dt.datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def compute_order_readings(
    orders: list[dict[str, Any]], *, now: _dt.datetime, window_min: int = 5
) -> dict[str, Any]:
    """大单流水(`LargeOrderRow` · side ∈ buy/sell/neutral · amount 元)→ 大单组读数(亿).

    - `big_net_5m` = 最近 `window_min` 分钟 主买 − 主卖 · `big_net_day` = 当日累计
    - `buy_sell_ratio` = 当日主买额 / 主卖额(主卖为 0 ⇒ None,不写无穷)
    无流水 ⇒ 全 None。
    """
    out: dict[str, Any] = {"big_net_5m": None, "big_net_day": None, "buy_sell_ratio": None}
    if not orders:
        return out
    cutoff = now.replace(tzinfo=None) - _dt.timedelta(minutes=window_min)
    buy = sell = net5 = 0.0
    for o in orders:
        amt = _f(o.get("amount")) or 0.0
        side = str(o.get("side") or "")
        signed = amt if side == "buy" else (-amt if side == "sell" else 0.0)
        if side == "buy":
            buy += amt
        elif side == "sell":
            sell += amt
        ts = _order_ts(o)
        if ts is not None and ts >= cutoff:
            net5 += signed
    yi = 1e8
    out["big_net_5m"] = round(net5 / yi, 4)
    out["big_net_day"] = round((buy - sell) / yi, 4)
    out["buy_sell_ratio"] = round(buy / sell, 4) if sell > 0 else None
    return out


def compute_flow_readings(
    flow: dict[str, Any] | None,
    *,
    prev_big_net_day: float | None = None,
) -> dict[str, Any]:
    """资金流**聚合快照** → 大单组读数(亿)· 2026-09-08 换源(PLAN B4-1).

    ## 为什么换掉逐笔算法(`compute_order_readings`)

    旧算法从 `LargeOrderRow` 逐笔累加,而它的主源 mootdx **结构上给不出当日盘中逐笔**(`fetch_large_orders(code, today)` 返空非报错 · 结构性边界:通达信逐笔当日收盘后才落历史口)
    (2026-09-08 盘中真调:当日 0 行 / T-1 800 行)⇒ 盘中这三列**从来就没有真值**。
    实测 `logs/fetch-20260908.log` 217/217 次 rows=0。

    ## 口径变更登记(§0.1 步 4:切换点必须记一行,否则后续复算会拿新公式算旧历史)

    | 列 | 旧口径(~2026-09-08) | 新口径(2026-09-08 起) |
    |---|---|---|
    | `big_net_day` | 逐笔大单(≥50 万 ∨ ≥N 股)主买额 − 主卖额 | 问财 `dde大单净额` = **特大单+大单** = `p02026.f007`(与 PG `main_net_inflow` 同口径) |
    | `big_net_5m` | 最近 5 分钟逐笔净额 | **相邻两次快照的差分**(job 每 5 分钟跑一次 ⇒ 这是精确差分,不是代理) |
    | `buy_sell_ratio` | 逐笔大单 主买额/主卖额 | 问财 `主力买入金额 / 主力卖出金额`(**DDE 主力口径**) |

    🔴 **`buy_sell_ratio` 与另两列不是同一套口径** —— 实测 `main_buy − main_sell`
       与 `main_net` **符号可以相反**(XXXXXX 09-08 收盘:主力 N 亿 vs dde大单 N 亿)。
       两者都对,但答的是不同的问题:前者是 DDE 主力买卖分离,后者是按金额分档的大档净额。
       ⇒ **不许把 `buy_sell_ratio` 与 `big_net_day` 交叉校验**(「一个正一个负所以有一个错了」
       是错误的推理)。spec 侧「主买/主卖」这个说法与新口径一致,语义没变。

    ## 差分的前提已验证,不是假设

    2026-09-08 盘中相隔 3 分钟两次快照:**5,549 行里 2,519 行(45.4%)变化**,
    持仓三票各自有真实增量(XXXXXX N 亿 / XXXXXX N / XXXXXX N)
    ⇒ 问财快照确实在盘中滚动更新,差分有意义。

    Args:
        flow: `CapitalFlowRow` 或 None(取不到 ⇒ 三列全 None,**不写 0**)
        prev_big_net_day: 本票上一行的 `big_net_day`(亿)· None ⇒ `big_net_5m` 为 None
                          —— 当日第一根本来就没有前值,写 0 会把「首根」谎报成「零变化」
    """
    out: dict[str, Any] = {"big_net_5m": None, "big_net_day": None, "buy_sell_ratio": None}
    if not flow:
        return out
    yi = 1e8
    main_net = _f(flow.get("main_net"))
    if main_net is not None:
        cur_day = round(main_net / yi, 4)
        out["big_net_day"] = cur_day
        if prev_big_net_day is not None:
            out["big_net_5m"] = round(cur_day - float(prev_big_net_day), 4)
    buy, sell = _f(flow.get("main_buy")), _f(flow.get("main_sell"))
    if buy is not None and sell is not None and buy > 0 and sell > 0:
        out["buy_sell_ratio"] = round(buy / sell, 4)
    return out


#: 一个交易日的连续竞价分钟数(9:30-11:30 + 13:00-15:00)· 用于把日成交量摊成分钟量
TRADING_MINUTES_PER_DAY = 240
#: A 股一手 = 100 股(`daily_quotes.volume` 是**股**,十档委托量是**手** —— 换算靠它)
LOT_SIZE = 100


def compute_book_readings(
    book: dict[str, Any] | None,
    *,
    avg_min_volume_lots: float | None,
) -> dict[str, Any]:
    """买卖十档 → 上方压力 / 下方承接(单位:**分钟**)· PLAN B4-2.

    ## 这两列是什么

    - `ask_pressure` = 上方 10 档累计委卖量 ÷ 近 5 日日均每分钟成交量
      = **「以近期常态速度,吃掉上方全部挂单要几分钟」**
    - `bid_support` = 同理向下 = 「下方承接能扛几分钟的抛压」

    ⇒ 它们直接答裁决庭段 B 的「**止损宽度能不能真执行**」:
      `bid_support` 很小 = 下方没人接 = 止损会滑价,以损定仓的那个「损」不成立。

    🔴 0224 迁移就建好了这两列(2026-02),**到 2026-09-08 一行都没写过** ——
       写方那句 `sources["book"]` 是无条件写死的占位符,措辞还写着「L2 配额闸后」,
       而那个闸不存在。一条 TODO 被三处文档当成「已知设计态」引用了一个多月。

    ## 单位(2026-09-08 实测 · 不是照搬同类 API)

    | 量 | 判据 | 单位 |
    |---|---|---|
    | `bidSize` / `askSize` | 11 个样本 **0 个**是 100 的倍数(43/384/584/615/1915/2199/3427)· A 股买入必须 100 股整数倍 | **手** |
    | `ths_rq.volume` | `amount / avgPrice / volume = 100.00` 四票逐位精确 | **手** |
    | `daily_quotes.volume` | XXXXXX 09-07 = N · 对应 N 亿 ÷ N | **股** |

    ⇒ 分母要从「股/日」换成「手/分钟」:`日成交量(股) ÷ 240 ÷ 100`。
    ⚠️ 同一个仓里刚抓到 mootdx `volume` 被当成股(真值是手)导致金额少算 **100 倍**
       的活标本 —— 单位一律实测,不照搬。

    ## 判据用**不变量**,不用「看起来像坏数据」

    连续竞价里 `bid1 < ask1` 恒成立(买一价高于等于卖一价 = 交叉盘,撮合会立刻成交)。
    ⇒ 两边都 >0 而 `bid1 >= ask1` ⇒ 这一份快照不是有效盘口,整组返 None。

    🔴 **不要把「一侧为空」当成坏数据** —— 那正是涨停封板的样子:
    2026-09-08 实测 000978 卖十档**全 0**、买一 = 最新价 8.01、买一量 **206,195 手**
    ⇒ `ask_pressure` 为 None 是**正确读数**(上方根本没有卖单),
      而 `bid_support = 158 分钟` 是一个**很强的封单读数**,不是异常值。
    把它当坏数据滤掉,等于把最有信息量的那一类形态删掉了。

    ⚠️ 本函数不做「现在是不是盘中」的判断 —— 生产里 job 有 `in_window` 守卫;
       加时段判断会让回补与调试没法跑(而那正是上一轮 mootdx 死链没被发现的条件之一)。

    Args:
        book: `fetch_order_book` 的一行,或 None
        avg_min_volume_lots: 近 5 日日均**每分钟**成交量(**手**)· None/≤0 ⇒ 两列 None
    """
    out: dict[str, Any] = {"ask_pressure": None, "bid_support": None}
    if not book:
        return out
    # 🔴 DEC-287 F-2 V1:原生委比 + 全量委买委卖(同一次十档调用多带 · 不依赖日均分母 · 交叉盘照样不落)
    _cm, _tb, _ts = (
        _f(book.get("committee")),
        _f(book.get("totalBuyVolume")),
        _f(book.get("totalSellVolume")),
    )
    bid1, ask1 = _f(book.get("bid1")), _f(book.get("ask1"))
    # 不变量:连续竞价里买一价 < 卖一价。交叉/锁定盘 ⇒ 这份快照无效(见 docstring)。
    # ⚠️ 一侧为 0 = 涨停/跌停封板,是**合法形态**,不走这一条。
    if bid1 and ask1 and bid1 >= ask1:
        logger.warning(
            f"compute_book_readings · code={book.get('code')} 交叉盘 bid1={bid1} >= ask1={ask1}"
            f" ⇒ 快照无效,整组返 None(不落假读数)"
        )
        return out
    out["committee_native"] = _cm
    out["total_bid_vol"] = _tb
    out["total_ask_vol"] = _ts
    if not avg_min_volume_lots or avg_min_volume_lots <= 0:
        return out
    ask_total = sum(v for i in range(1, 11) if (v := _f(book.get(f"askSize{i}"))) is not None)
    bid_total = sum(v for i in range(1, 11) if (v := _f(book.get(f"bidSize{i}"))) is not None)
    if ask_total > 0:
        out["ask_pressure"] = round(ask_total / avg_min_volume_lots, 4)
    if bid_total > 0:
        out["bid_support"] = round(bid_total / avg_min_volume_lots, 4)
    return out


_SQL_AVG_MIN_VOL = """
SELECT code, avg(volume)::float AS avg_vol
FROM (
    SELECT code, volume,
           row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_quotes
    WHERE trade_date < %(d)s AND code = ANY(%(codes)s::text[]) AND volume > 0
) t
WHERE rn <= %(n)s
GROUP BY code
"""


def avg_min_volume_lots(
    conn: Any, d: _dt.date, codes: list[str], lookback_td: int = 5
) -> dict[str, float]:
    """近 `lookback_td` 个交易日的日均**每分钟**成交量(**手**)· `compute_book_readings` 的分母.

    `daily_quotes.volume` 是**股** ⇒ `÷ 240 分钟 ÷ 100 股/手`。
    ⚠️ `trade_date < d` —— 当日那根还没走完,拿它当「常态速度」会随时间漂。
    """
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_AVG_MIN_VOL, {"d": d, "codes": codes, "n": lookback_td})
        out: dict[str, float] = {}
        for r in cur.fetchall():
            v = _f(r.get("avg_vol"))
            if v and v > 0:
                out[str(r["code"])] = v / TRADING_MINUTES_PER_DAY / LOT_SIZE
        return out


def limit_pool_codes(limit_layer: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """`fetch_limit_up_15min` 最新槽 → {code: {boards, first_seal_time}}(ladder_2plus ∪ leaders_top10)."""
    out: dict[str, dict[str, Any]] = {}
    lay = limit_layer or {}
    for src in ("leaders_top10", "ladder_2plus"):
        items = lay.get(src)
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict) or not it.get("code"):
                continue
            try:
                boards = int(it.get("consecutive_boards") or 0) or None
            except (TypeError, ValueError):
                boards = None
            _sr = it.get("seal_ratio")
            out[str(it["code"])] = {
                "boards": boards,
                "first_seal_time": str(it.get("first_limit_time") or "") or None,
                "seal_ratio": float(_sr) if isinstance(_sr, (int, float)) else None,  # `#730`
            }
    return out


# ── G14(DEC-283 第二档 · 2026-10-12)· 点火桶漏「方向内晚封的首板」────────────────────────────
#
# 病:`limit_pool_codes` 的池 = 15 分钟槽 `leaders_top10`(首封**最早** 10 只)∪ `ladder_2plus`(2 板以上)
#    ⇒ 10 点以后才封住的首板永远进不了池,也就进不了点火桶(读数表没有行 · 执行官 `query_intraday_readings` 读空)。
#    现查(intraday_limit_watch 全天快照 ∩ 当前方向成员〔含概念映射〕vs 读数表当日有行的票):
#    09-29 漏 16(首板 15)· 09-30 漏 15(首板 13)· 10-08 漏 19(首板 17)· 10-09 漏 16(首板 14);
#    10-09 末槽 15 分钟池 count_total 72,点火桶只看得见 top10 + ladder 12。
# 治:池并上两个全池源 —— ① 盘中事实卡宿主每 5 分钟落的 `intraday_limit_watch` 快照(问财今日池 · st='U' · 带板数)
#    ② 本轮全 A 快照的封涨停态(`ifind_realtime.limit_state == 'up_sealed'` · 交易所涨停价判,不是涨幅阈值)。
#    原池的行优先(首封时间 / 封单比只有它有);补进来的行首封时间 / 封单比 None(不猜)。
# ⚠️ 扩**点火桶 · 涨停结构组 · 方向内涨停家数 `dir_limit_cnt`**(`dir_limit_cnt` 是扳机词表列 · 改它 = 口径变更 ⇒用户2026-10-12 拍板同批改,晚封首板也计)。

_SQL_LIMIT_WATCH = """
SELECT data_layer->'snapshot'->'codes' AS codes FROM intraday_analysis
WHERE date = %(d)s AND task_id = 'intraday_limit_watch'
ORDER BY id DESC LIMIT 1
"""


def limit_watch_codes(conn: Any, d: _dt.date) -> dict[str, dict[str, Any]]:
    """当日最新一份 `intraday_limit_watch` 快照的 `{code: {st, boards, name}}`(无行 ⇒ {})."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LIMIT_WATCH, {"d": d})
        r = cur.fetchone()
    codes = (r or {}).get("codes") if r else None
    return (
        {str(k): v for k, v in codes.items() if isinstance(v, dict)}
        if isinstance(codes, dict)
        else {}
    )


def sealed_codes(snap: dict[str, dict[str, Any]] | None) -> set[str]:
    """全 A 快照里此刻封涨停的票(`limit_state == 'up_sealed'` · 停牌 / 认不出 ⇒ 不算)."""
    if not snap:
        return set()
    from src.fetch.ifind_realtime import limit_state

    return {
        str(c) for c, q in snap.items() if isinstance(q, dict) and limit_state(q) == "up_sealed"
    }


def late_seal_pool(
    watch_codes: dict[str, dict[str, Any]] | None, sealed_now: set[str] | None
) -> dict[str, dict[str, Any]]:
    """G14 · 全池源 → 与 `limit_pool_codes` 同形的池格(纯函数)· 只收封住的(`st='U'` / 快照封板),炸板 Z 不算点火.

    每格 `{boards, first_seal_time: None, seal_ratio: None, src}` · `src` ∈ `limit_watch` / `snapshot_sealed`。
    """
    out: dict[str, dict[str, Any]] = {}
    for c, v in (watch_codes or {}).items():
        if not isinstance(v, dict) or v.get("st") != "U":
            continue
        try:
            boards = int(v.get("boards") or 0) or None
        except (TypeError, ValueError):
            boards = None
        out[str(c)] = {
            "boards": boards,
            "first_seal_time": None,
            "seal_ratio": None,
            "src": "limit_watch",
        }
    for c in sorted(sealed_now or set()):
        out.setdefault(
            str(c),
            {"boards": None, "first_seal_time": None, "seal_ratio": None, "src": "snapshot_sealed"},
        )
    return out


def merge_pools(
    pool: dict[str, dict[str, Any]], late: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """原 15 分钟槽池 ∪ 全池补位(纯函数)· 同码原池那格优先(它带首封时间 / 封单比)."""
    return {**late, **pool}


def board_readings(
    code: str, pool: dict[str, dict[str, Any]], *, blowup_cnt: int | None = None
) -> dict[str, Any]:
    """涨停结构组 · 盘中池给板数 / 首封时间 / **封单比**(`#730` · 池层 15 分钟槽 `seal_ratio` = 封单额 ÷ 流通市值 ·
    2026-09-23 前池层不带 ⇒ 恒 NULL);炸板次数由 `compute_limit_readings` 从 bar 现算(⑩-6)。缺则 NULL 不猜."""
    cell = pool.get(code) or {}
    return {
        "seal_ratio": cell.get("seal_ratio"),
        "blowup_cnt": blowup_cnt,
        "boards": cell.get("boards"),
        "first_seal_time": cell.get("first_seal_time"),
    }


def direction_readings(
    code: str, members_by_direction: dict[str, set[str]], pool_codes: set[str]
) -> dict[str, Any]:
    """方向组 · 本票所属各方向内**当日涨停池**家数(取所属方向中的最大值 · 池 = 15 分钟槽 ∪ 涨停池快照 st=U ∪ 快照封板态 · 2026-10-12 起晚封首板也计)."""
    dirs = [k for k, m in members_by_direction.items() if code in m]
    if not dirs:
        return {"dir_limit_cnt": None, "dir_blowup_cnt": None, "directions": []}
    cnt = max(len(members_by_direction[k] & pool_codes) for k in dirs)
    return {"dir_limit_cnt": cnt, "dir_blowup_cnt": None, "directions": dirs}


def market_readings(
    limit_layer: dict[str, Any] | None,
    limit_down_cnt: int | None,
    *,
    up_cnt: int | None = None,
    down_cnt: int | None = None,
    blowup_rate: float | None = None,
    limit_up_cnt: int | None = None,
) -> dict[str, Any]:
    """市场组读数 · 🔴 DEC-283 S0 起涨跌家数 / 炸板率盘中有源(全 A 快照 · 最新涨停池槽)—— 不再写死 NULL.

    这些读数在盘中也喂环境档快闸(`env_gear_live` · 风险上限,不是预测 · 与情绪五相无关);本函数只是把它们落进读数表。
    取不到 ⇒ None(未知 · 不当 0)。

    🔴 2026-10-12:涨停家数优先用本轮全 A 快照的封涨停数(`limit_up_cnt` · 与跌停家数 / 快闸同一快照同一时刻),
    取不到才退回 15 分钟涨停池槽的 `count_total`。实证:09:35 / 09:40 / 09:45 三轮都印 9(09:30 槽),09:50 新槽到了才跳 24,
    同一行的跌停家数却是实时的 —— 同一张表两种新鲜度,执行官 09:37 据此写「涨停 9」。
    """
    lay = limit_layer or {}
    lu: int | None = limit_up_cnt
    if lu is None:
        try:
            raw_lu = lay.get("count_total")
            lu = int(raw_lu) if isinstance(raw_lu, (int, float, str)) else None
        except (TypeError, ValueError):
            lu = None
    return {
        "mkt_limit_up_cnt": lu,
        "mkt_limit_down_cnt": limit_down_cnt,
        "mkt_blowup_rate": blowup_rate,
        "mkt_up_cnt": up_cnt,
        "mkt_down_cnt": down_cnt,
    }


def market_label(row: dict[str, Any] | None) -> str:
    """一句话市场标签(只上卡面 · 不进任何乘数)."""
    if not row:
        return "市场:读数缺位"
    lu, ld = row.get("mkt_limit_up_cnt"), row.get("mkt_limit_down_cnt")
    if lu is None and ld is None:
        return "市场:读数缺位"
    tag = "—"
    if lu is not None and ld is not None:
        tag = "高潮" if lu >= 80 and ld <= 5 else ("冰点" if ld >= 20 and lu <= 30 else "中性")
    # 🔴 G8(2026-10-12):DEC-283 S0 起 mkt_blowup_rate 盘中有值,原句写死「炸板率未取」= 卡面说假话
    br = row.get("mkt_blowup_rate")
    blow = f"炸板率 {float(br):.0%}" if br is not None else "炸板率未取"
    return f"市场:{tag}(涨停 {lu if lu is not None else '未取'} · 跌停 {ld if ld is not None else '未取'} · {blow})"


# ══ 读写口 ═════════════════════════════════════════════════════════════════

_SQL_UPSERT = (
    f"INSERT INTO intraday_readings_5min ({', '.join(COLUMNS)}) VALUES ("
    + ", ".join(f"%({c})s" for c in COLUMNS)
    + ") ON CONFLICT (code, ts) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS if c not in ("code", "ts"))
)


def _present_optional(conn: Any) -> tuple[str, ...]:
    try:
        got = conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'intraday_readings_5min' AND column_name = ANY(%s)",
            (list(OPTIONAL_COLUMNS),),
        ).fetchall()
    except Exception:  # noqa: BLE001 · 查不到 ⇒ 不写可选列(主列照写)
        return ()
    names = {str(r["column_name"] if isinstance(r, dict) else r[0]) for r in got}
    return tuple(c for c in OPTIONAL_COLUMNS if c in names)


def _upsert_sql(cols: tuple[str, ...]) -> str:
    return (
        f"INSERT INTO intraday_readings_5min ({', '.join(cols)}) VALUES ("
        + ", ".join(f"%({c})s" for c in cols)
        + ") ON CONFLICT (code, ts) DO UPDATE SET "
        + ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("code", "ts"))
    )


def upsert_rows(conn: Any, rows: list[dict[str, Any]]) -> int:
    """按 (code, ts) 幂等写入;jsonb 列自动 dumps;缺键补 None · 可选列(0303)库里有才写."""
    n = 0
    cols = (*COLUMNS, *_present_optional(conn)) if rows else COLUMNS
    sql = _SQL_UPSERT if cols == COLUMNS else _upsert_sql(cols)
    with conn.cursor() as cur:
        for r in rows:
            params = {c: r.get(c) for c in cols}
            for c in _JSON_COLS:
                params[c] = (
                    json.dumps(params[c], ensure_ascii=False, default=str)
                    if params[c] is not None
                    else None
                )
            params["buckets"] = list(params.get("buckets") or [])
            cur.execute(sql, params)
            n += 1
    return n


#: 最新行比当日最新一轮落后 ≥ 这么多分钟 = **停更**(3 个 5 分钟周期 · `pending_work #689`)。
#: 相对的是**全表当日最新一轮**而不是墙钟:午休 11:30~13:00 整表一起停,不算停更。
STALE_READING_MIN = 15

_SQL_LATEST = """
WITH last AS (
    SELECT max(ts) AS batch_ts FROM intraday_readings_5min WHERE trade_date = %(d)s
)
SELECT DISTINCT ON (r.code) r.*, last.batch_ts,
       (extract(epoch FROM (last.batch_ts - r.ts)) / 60)::int AS stale_minutes
FROM intraday_readings_5min r, last
WHERE r.trade_date = %(d)s AND (%(codes)s::text[] IS NULL OR r.code = ANY(%(codes)s::text[]))
ORDER BY r.code, r.ts DESC
"""


def latest_rows(conn: Any, d: _dt.date, codes: list[str] | None = None) -> list[dict[str, Any]]:
    """当日每票最新一行(可按 codes 过滤)· 每行带 `batch_ts`(当日最新一轮)与 `stale_minutes`.

    🔴 `#689`(2026-09-17 pm 实证):002080 炸板回落掉出点火桶,读数停在 11:15,14:00 读方拿到的「最新行」
    已是 2 小时 45 分之前,而返回体里没有任何东西说它停更了 —— 越是「涨停后炸板回落」这种最需要盯的形状,
    越容易掉出桶停更。写方已让当日进过点火桶的票留桶(`intraday_readings_job`);本字段是读方的机械判据。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LATEST, {"d": d, "codes": codes})
        return [dict(r) for r in cur.fetchall()]


def is_stale(row: dict[str, Any]) -> bool:
    """这一行是不是停更行(`stale_minutes ≥ STALE_READING_MIN`)· 没有该字段 ⇒ 不判停更."""
    try:
        return int(row.get("stale_minutes") or 0) >= STALE_READING_MIN
    except (TypeError, ValueError):
        return False


_SQL_PREV_BIG_NET = """
SELECT DISTINCT ON (code) code, big_net_day
FROM intraday_readings_5min
WHERE trade_date = %(d)s AND ts < %(before_ts)s
  AND (%(codes)s::text[] IS NULL OR code = ANY(%(codes)s::text[]))
  AND big_net_day IS NOT NULL
ORDER BY code, ts DESC
"""


def prev_big_net_day(
    conn: Any, d: _dt.date, codes: list[str] | None, before_ts: _dt.datetime
) -> dict[str, float]:
    """`before_ts` **之前**最近一根的 `big_net_day`(亿)· 供 `big_net_5m` 差分.

    🔴 `ts <` 而不是 `<=` 是有意的:本 job 按 `(code, ts)` 幂等 upsert,
       同一 `ts` 重跑会读到**自己刚写的那一行** ⇒ 差分恒 0,
       而 0 会被读成「五分钟没有资金动作」这个**确定的判断**,
       而真相是「这一轮没有可比的前值」。**又是一次把缺位渲染成零。**

    ⚠️ 同时要求 `big_net_day IS NOT NULL` —— 换源前的历史行那一列全是 NULL,
       拿它当前值会算出一个假的巨额差分。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PREV_BIG_NET, {"d": d, "codes": codes, "before_ts": before_ts})
        out: dict[str, float] = {}
        for r in cur.fetchall():
            v = _f(r.get("big_net_day"))
            if v is not None:
                out[str(r["code"])] = v
        return out


def latest_facts(conn: Any, code: str, d: _dt.date) -> dict[str, float | None]:
    """`trigger_scan` 求值用:本票最新行里 `READING_METRICS` 那几列(缺行 ⇒ 空 dict = 条件 `unchecked`).

    停更行(`#689`)同缺行处理:拿几小时前的读数去判一条执行腿 = 臆断,不求值。
    """
    rows = latest_rows(conn, d, [code])
    if not rows or is_stale(rows[0]):
        return {}
    r = rows[0]
    return {k: _f(r.get(k)) for k in READING_METRICS}


def snapshot_for_anomaly(conn: Any, d: _dt.date) -> dict[str, Any] | None:
    """`fetch_anomaly_5min` 的上游快照(接替已退役 `fetch_holdings_5min` 的 `snapshot.per_stock` 形状).

    返 `{"snapshot_time": "HH:MM", "per_stock": [{code, time, close, pct_change}]}`;当日无行 ⇒ None。
    """
    rows = latest_rows(conn, d)
    if not rows:
        return None
    per_stock = []
    latest_ts = None
    for r in rows:
        ts = r.get("ts")
        if ts is not None and (latest_ts is None or ts > latest_ts):
            latest_ts = ts
        if is_stale(r):
            continue  # `#689`:停更行不是「现在」的快照,不喂异动检测
        per_stock.append(
            {
                "code": str(r["code"]),
                "time": _hhmm(ts),
                "close": _f(r.get("price")),
                "pct_change": _f(r.get("pct_change")),
                "buckets": list(r.get("buckets") or []),
            }
        )
    return {
        "snapshot_time": _hhmm(latest_ts),
        "per_stock": per_stock,
    }


def _cell(v: Any, fmt: str = "{:+.2f}") -> str:
    fv = _f(v)
    return "未取" if fv is None else fmt.format(fv)


#: 公开别名 —— 卡面渲染的**唯一**数值格式化口(None ⇒「未取」· 否则按 fmt)。
#: 🔴 别再在别的模块里手写 `f"{r.get('x')}"` 插原值:那正是 `pending_work #478` 的成因
#: (影子做T卡把 Python 的 None 与 4 位生浮点直接印到用户眼前)。跨模块一律用本名。
cell = _cell


def render_readings_lines(
    conn: Any, d: _dt.date, *, names: dict[str, str] | None = None
) -> list[str]:
    """就绪包段:最新行按三类票分页(每票一行 · 缺列印「未取」)· 末尾覆盖率一句."""
    rows = latest_rows(conn, d)
    names = names or {}
    lines: list[str] = []
    if not rows:
        return ["(当日无读数行 · intraday_readings_job 尚未落或已退)"]
    by_bucket: dict[str, list[dict[str, Any]]] = {b: [] for b in BUCKETS}
    for r in rows:
        for b in r.get("buckets") or []:
            if b in by_bucket:
                by_bucket[b].append(r)
    # DEC-283 第二档 S0(G1 / G6 / G7 / G10)· 每票一行「↳ S0」+ 段尾板块强度 · 读不到 ⇒ 段尾如实一句,不拖垮本段
    from src.fetch import intraday_s0 as _s0

    s0_ts, s0_row = _s0.latest_row_safe(conn, d)
    for b in BUCKETS:
        rs = by_bucket[b]
        if b == BUCKET_IGNITION:
            # `#705` · 标题印真值:几只方向内 / 几只方向外 / 几只写方没落归属(旧行 · 不猜),候选面(∩ 方向内)只数第一类
            _faces = [direction_face_tag(r) for r in rs]
            n_in = sum(1 for t in _faces if t == _FACE_TAG[DIRECTION_FACE_IN])
            n_out = sum(
                1
                for t in _faces
                if t in (_FACE_TAG[DIRECTION_FACE_CONCEPT], _FACE_TAG[DIRECTION_FACE_OUTSIDE])
            )
            n_unk = len(rs) - n_in - n_out
            lines.append(
                f"**{_BUCKET_CN[b]}({len(rs)} · 🎯方向内 {n_in} · 方向外 {n_out}"
                + (f" · 归属未记 {n_unk}" if n_unk else "")
                + ")**"
            )
        else:
            lines.append(f"**{_BUCKET_CN[b]}({len(rs)})**")
        for r in rs:
            _p = r.get("position")
            pos: dict[str, Any] = _p if isinstance(_p, dict) else {}
            ts = r.get("ts")
            stale = (
                f"⚠️**停更 {r.get('stale_minutes')} 分钟**(本行不是现在的读数 · 用前先现查)· "
                if is_stale(r)
                else ""
            )
            face = f"{direction_face_tag(r)} " if b == BUCKET_IGNITION else ""
            lines.append(
                f"- {r['code']} {names.get(str(r['code']), '')} {face}@{_hhmm(ts) or '?'} {stale}"
                f"价 {_cell(r.get('price'), '{:.2f}')}({_cell(r.get('pct_change'))}%)· "
                f"vs均价 {_cell(r.get('vwap_rel'))}% 斜率 {_cell(r.get('vwap_slope'))}% · "
                f"新高 {r.get('new_high_cnt') if r.get('new_high_cnt') is not None else '未取'} 次 · "
                f"涨分钟占比 {_cell(r.get('up_min_share'), '{:.2f}')}(Δ{_cell(r.get('up_min_share_slope'))})· "
                f"大单5m {_cell(r.get('big_net_5m'))}亿 / 日 {_cell(r.get('big_net_day'))}亿 · "
                f"主买/主卖 {_cell(r.get('buy_sell_ratio'), '{:.2f}')} · "
                f"板 {r.get('boards') if r.get('boards') is not None else '—'} 首封 {r.get('first_seal_time') or '—'} · "
                f"方向内涨停 {r.get('dir_limit_cnt') if r.get('dir_limit_cnt') is not None else '未取'} · "
                f"距armed {pos.get('days_since_arm', '—')}d 止损 {pos.get('stop', '—')} 目标 {pos.get('target', '—')}"
                + (" · 🔒T+1 今日不可卖" if pos.get("t1_locked") else "")
            )
            lines.append(
                f"  ↳ {level_lines(r)} · 炸板 {r.get('blowup_cnt') if r.get('blowup_cnt') is not None else '未取'} 次"
            )
            _s0_line = _s0.code_line(str(r["code"]), s0_row)
            if _s0_line:
                lines.append(_s0_line)
        if not rs:
            lines.append("- (无)")
    # 市场组取**最新一轮**的行(原取按代码排序的第一行 ⇒ 它若停更,整段印的是几小时前的市场数 · `#689`)
    lines.append(
        market_label(
            max(rows, key=lambda x: x.get("ts") or _dt.datetime.min.replace(tzinfo=_dt.UTC))
        )
    )
    lines += coverage_lines(rows)
    lines += _s0.pack_lines(s0_row, s0_ts)
    return lines


def coverage_lines(rows: list[dict[str, Any]]) -> list[str]:
    """输入覆盖一句:每组「取到 / 应取」(与夜链 manifest 覆盖表同义 · 缺则如实)."""
    if not rows:
        return []
    groups = {
        "买盘旺衰": ("vwap_rel",),
        "大单": ("big_net_day",),
        "挂单(L2)": ("ask_pressure",),
        "涨停结构": ("boards",),
        "炸板": ("blowup_cnt",),
        "结构位": ("lvl_prev_high", "lvl_yday_high"),
        "方向": ("dir_limit_cnt",),
        "市场": ("mkt_limit_up_cnt",),
    }
    parts = []
    for g, cols in groups.items():
        ok = sum(1 for r in rows if any(r.get(c) is not None for c in cols))
        parts.append(f"{g} {ok}/{len(rows)}")
    return ["读数覆盖:" + " · ".join(parts) + "(缺 = 未取,不猜 · 十档组缺 ≠ 配额限制)"]
