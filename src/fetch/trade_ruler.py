"""第一把尺 —— 每笔从买到卖按实际成交价赚了多少,并排它的篮子与中证1000(全盘复盘 12-03 · 批 2 路 C · 行为表 C-1 · 0-LLM · 只出读数).

## 它治的病(设计稿第 0 层定稿 · 第 6 层 5.1 · M036 · M017)

原第一把尺 =「买入的票当天封没封」:量的是买入那一天,不量持有期;一笔拿几天赚的钱、卖早少赚的钱都不进任何一格(9c §2)。
第 0 层已拍板:顺势账赚(略),第一把尺 = 每笔从买到卖按实际成交价赚了多少,并排同期所属对象与中证1000;
「当天封没封」「买时已涨多少」留作读数。

## 口径(行为表 C-1 逐格)

| 列 | 怎么算 |
|---|---|
| 一笔 | 一个持仓周期(`holding_cycles` 已了结 ∪ `holdings` 在持 · 同一组 `cost_basis_history` 配对)· 首笔买入成交到最后一笔卖出成交 · 中间加减按成交价计成本 |
| 收益 `ret_pct` | (卖出金额 + 在持股数 × 当晚收盘 − 买入金额)÷ 买入金额 · **按实际成交价 · 未扣费**;除权按复权因子换算(成交价 × 当日因子)|
| 篮子 `basket_ret_pct` | 冻结篮子(路 A `holding_basket`)的成员:首笔买入那一刻的价(5 分钟全市场快照 `market_snapshot_5min` 那一拍之前最近一拍)→ 最后一笔卖出那一刻(同上 · 在持 = 当晚收盘)· 等权 · 停牌不计 · 有效 <3 ⇒ 空并写原因 · 篮子没冻(历史周期)⇒ 按首笔买入那一拍对象成员现取(`basket_source='reconstructed'`)|
| 中证1000 `bench_ret_pct` | 首笔买入那一分钟(1 分钟线 `000852.SH`)→ 最后一笔卖出那一分钟(在持 = 当晚收盘)· 分钟线缺 ⇒ 起点退到昨收、终点退到收盘并标 `bench_basis` |
| 右尾捕获 `capture` | 篮子期内最大等权涨幅(起点同上 · 逐日收盘与终点取最高)≥ `RIGHT_TAIL_R_PCT` 的那些笔:票收益 ÷ 篮子期内最大涨幅 |
| 卖早了多少 | 卖出后第 `POST_EXIT_TD` 个交易日补一行 `post_exit`:票 = 最后一笔卖出价 → 那天收盘 · 篮子 = 卖出那一刻 → 那天收盘(只作读数)|
| 读数 | 当天封没封(首笔买入那天)· 买时已涨多少(首笔成交价 ÷ 昨收)· 第 3 日收盘(首笔成交价 → 第 3 个交易日收盘)|
| 买入那一刻的主线度档 | `market_mainline_degree` 首笔买入那一拍(之前最近一拍 · 路 A)· 没有行 ⇒ 空并写原因 |

- **在持每晚一行**(`row_kind='open'` · 不覆盖前一晚)· **了结那晚写终行**(`closed`)· 卖出后第 5 个交易日补 `post_exit`。
- **同晚重跑另起一行**(读口取最新 `computed_at`)· 历史永不改写。
- **成交价缺 ⇒ 这笔不进**(`status='incomplete'` · 列「账不全」· 不用反推价冒充)。
- 宽基(篮子 `broad`)⇒ 只并排中证1000。

## 分组读口(`subtotals`)

按三本账 · 买入那一刻的主线度档 · 入场类别三种分组出小计(笔数 · 均值 · 中位 · 胜率 · 对篮子 / 对中证1000 的差);
样本 < `SMALL_SAMPLE_N` 笔印「样本不足 · 不下结论」(规则 `meta.readings_not_verdicts`)。**只是读数,不当开关、不自动缩放**。

⚠️ 本模块永不产生判断、永不下单(红线 8)。作业挂在 `scorecards_eod` 18:05(`scorecards_job.run_scorecards`)。
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

_CN_TZ = timezone(timedelta(hours=8))
TABLE = "trade_ruler_daily"

#: 第一把尺从哪天起算(DEC-332 执行官直接成交期起点 · 11-12 权益重置为 示例金额 · `score.data_era` 执行轴同一天)
#: 判据五件:定义 = 首笔买入在这天及以后的周期才进尺 · 口径 = 北京日期 · 初值来源 = DEC-332 直接成交期起点 2026-11-12 ·
#: 修正触发 = 账户纪元换了(再重置权益)· A 类
RULER_ERA_START = date(2026, 11, 12)
#: 右尾捕获的门槛:篮子期内最大等权涨幅 ≥ 它(%)的那些笔才算捕获率
#: 判据五件:定义 = 「篮子在持有期内最高涨过 R」的 R · 口径 = 篮子等权涨幅(%)· 初值来源 = 行为表 C-1 起步值 +10%(第 0 层
#: L0-CHECKS 强线首板 10 日 90 分位约 +20% 的一半)· 修正触发 = 满 20 笔后看 R 以上笔数占比 · B 类起步值(不进闸)
RIGHT_TAIL_R_PCT = 10.0
#: 卖出后几个交易日补「卖早了多少」(行为表 C-1)· A 类
POST_EXIT_TD = 5
#: 读数「第 3 日收盘」(第 0 层留作读数 · 原第一把尺读数列)· A 类
C3_TD = 3
#: 样本少于它 ⇒ 小计印「样本不足 · 不下结论」(规则 `score.four_scorecards` / `meta.readings_not_verdicts`「样本不足不下结论」· 起步值 5 · A 类)
SMALL_SAMPLE_N = 5
#: 篮子有效成员少于它 ⇒ 篮子列空(与路 A `holding_basket.BASKET_MIN_VALID` 同一个数)
BASKET_MIN_VALID = 3
#: 中证1000(日线 / 1 分钟线两套写法 · SEG2-L6 §0.3)
BENCH_DAILY = "000852"
BENCH_MINUTE = "000852.SH"

ROW_KINDS: tuple[str, ...] = ("open", "closed", "post_exit")
STATUSES: tuple[str, ...] = ("ok", "incomplete")
BASKET_SOURCES: tuple[str, ...] = ("frozen", "reconstructed", "none")
BOOKS: tuple[str, ...] = ("trend", "contra", "event", "unbooked")
GROUP_BYS: tuple[str, ...] = ("book", "tier_at_buy", "entry_class")
BUY_ACTIONS: tuple[str, ...] = ("buy", "add", "add_50", "add_100", "conditional_buy")
FEE_BASIS = "未扣费"


# ══ 纯函数 ════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Fill:
    """一笔成交(账本 `cost_basis_history` 一项 + 指令账的时刻)."""

    decision_id: str | None
    side: str  # buy / sell
    day: date
    at: datetime | None
    price: float | None
    shares: float | None
    #: 这一笔账面价 / 股数按哪一天的坐标记(🔴 评审建议 6 处置 · 12-03):送转除权那天 `exright_shift.rescale_history` 把这之前的
    #:   流水整段换到新坐标(股数 ×、价 ÷)并追加 `corporate_action` 元事件 ⇒ 被换过的成交坐标 = 它之后最后一次平移的除权日;
    #:   没被换过 ⇒ None(= 成交日)
    coord_day: date | None = None


@dataclass
class Cycle:
    account_id: str
    code: str
    cycle_seq: int
    opened_at: datetime | None
    fills: list[Fill] = field(default_factory=list)
    #: 指令账(decision_id → 那一行)· 首笔买入的五行第 ① 行对象 / 入场类别 / 哪本账从这里取
    desk: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.account_id}:{self.code}:{self.cycle_seq}"


def side_of(action: Any) -> str | None:
    """`cost_basis_history.action` / 指令动作 ⇒ buy / sell / None(纯函数)."""
    a = str(action or "").lower().split(":")[-1]
    if not a:
        return None
    if a in BUY_ACTIONS or a.startswith(("buy", "add")):
        return "buy"
    if a.startswith(("sell", "reduce", "trim", "clear", "exit")):
        return "sell"
    return None


def ticket_result(
    fills: Sequence[Fill],
    *,
    mark_close: float | None,
    adj_of: Callable[[date], float | None] | None = None,
    mark_day: date | None = None,
) -> dict[str, Any]:
    """一笔按实际成交价的盈亏(纯函数 · 未扣费)⇒ {invested, recovered, shares_open, pnl, ret_pct, closed, why}.

    除权:每笔股数 ÷ 坐标日复权因子(坐标日 = `coord_day`〔被除权平移换过坐标的流水〕或成交日 · 金额不变)·
    在持部分按 `mark_close × 因子(mark_day)` 计价;因子缺 ⇒ 当 1。
    成交价或股数缺 ⇒ `why` 写账不全、数值全空(不用反推价冒充)。

    🔴 评审建议 6 处置(12-03):「了结」照旧按**账面股数**判 —— 账本在送转那天把整段流水换到新坐标(`exright_shift`)⇒ 同一周期的
    账面股数本来就在同一坐标里;改按复权股数判反而会让只派现金的周期(股数不变、因子变)永远「在持」。卖出股数多于买入
    (账面为负 · 除权平移没记 / 过卖)⇒ 账不全,不拿负股数按收盘冒充一个数。
    """
    bad = [f for f in fills if f.price is None or f.shares is None or float(f.price) <= 0]
    if bad:
        ids = ", ".join(str(f.decision_id or f.day) for f in bad)
        return {
            "invested": None,
            "recovered": None,
            "shares_open": None,
            "pnl": None,
            "ret_pct": None,
            "closed": None,
            "why": f"账不全:{ids} 成交价 / 股数缺",
        }

    def _a(d: date) -> float:
        v = adj_of(d) if adj_of else None
        return float(v) if v else 1.0

    # 上面已排掉价 / 股数缺的笔 ⇒ 这里都是数
    px = {id(f): float(f.price or 0.0) for f in fills}
    sh = {id(f): float(f.shares or 0.0) for f in fills}
    buys = [f for f in fills if f.side == "buy"]
    sells = [f for f in fills if f.side == "sell"]
    invested = sum(sh[id(f)] * px[id(f)] for f in buys)
    recovered = sum(sh[id(f)] * px[id(f)] for f in sells)
    sh_raw = sum(sh[id(f)] for f in buys) - sum(sh[id(f)] for f in sells)
    sh_adj = sum(sh[id(f)] / _a(f.coord_day or f.day) for f in buys) - sum(
        sh[id(f)] / _a(f.coord_day or f.day) for f in sells
    )
    closed = abs(sh_raw) < 1e-9 and any(f.side == "sell" for f in fills)
    if invested <= 0:
        return {
            "invested": invested,
            "recovered": recovered,
            "shares_open": sh_raw,
            "pnl": None,
            "ret_pct": None,
            "closed": closed,
            "why": "没有买入成交",
        }
    if sh_raw < -1e-9:
        return {
            "invested": round(invested, 2),
            "recovered": round(recovered, 2),
            "shares_open": round(sh_raw, 4),
            "pnl": None,
            "ret_pct": None,
            "closed": False,
            "why": f"账不全:卖出股数比买入多 {-sh_raw:g} 股(除权平移没记 / 过卖)",
        }
    if closed:
        mark_val = 0.0
    elif mark_close is None:
        return {
            "invested": round(invested, 2),
            "recovered": round(recovered, 2),
            "shares_open": sh_raw,
            "pnl": None,
            "ret_pct": None,
            "closed": False,
            "why": "在持部分当晚收盘缺",
        }
    else:
        mark_val = sh_adj * float(mark_close) * (_a(mark_day) if mark_day else 1.0)
    pnl = recovered + mark_val - invested
    return {
        "invested": round(invested, 2),
        "recovered": round(recovered, 2),
        "shares_open": round(sh_raw, 4),
        "pnl": round(pnl, 2),
        "ret_pct": round(pnl / invested * 100.0, 4),
        "closed": closed,
        "why": None,
    }


def basket_window(
    start: Mapping[str, float],
    end: Mapping[str, float],
    path: Sequence[Mapping[str, float]] = (),
) -> dict[str, Any]:
    """篮子同窗等权涨幅与期内最大等权涨幅(纯函数 · 价都已按复权换算)⇒ {ret_pct, max_pct, n_valid}.

    有效成员 = 起点与终点都有价的;期内最大 = 每个路径点(逐日收盘)与终点各算一次「有起点也有该点价的成员」等权涨幅,取最高。
    """
    valid = [c for c in start if c in end and start[c] and end[c]]
    if not valid:
        return {"ret_pct": None, "max_pct": None, "n_valid": 0}
    ret = statistics.fmean(end[c] / start[c] - 1.0 for c in valid) * 100.0
    best = ret
    for pt in path:
        xs = [pt[c] / start[c] - 1.0 for c in valid if pt.get(c)]
        if xs:
            best = max(best, statistics.fmean(xs) * 100.0)
    return {"ret_pct": round(ret, 4), "max_pct": round(best, 4), "n_valid": len(valid)}


def capture_of(ret_pct: float | None, basket_max_pct: float | None) -> float | None:
    """右尾捕获(纯函数):篮子期内最大涨幅 ≥ R 才算 · 票收益 ÷ 篮子期内最大涨幅."""
    if ret_pct is None or basket_max_pct is None or basket_max_pct < RIGHT_TAIL_R_PCT:
        return None
    return round(ret_pct / basket_max_pct, 4)


def _pct(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or not b:
        return None
    return round((a / b - 1.0) * 100.0, 4)


def subtotals(rows: Iterable[Mapping[str, Any]], by: str) -> list[dict[str, Any]]:
    """按 `by`(book / tier_at_buy / entry_class)分组小计(纯函数 · 只认 status='ok' 且收益算得出的笔)⇒
    [{key, n, mean, median, win_rate, vs_basket, vs_basket_n, vs_bench, vs_bench_n, verdict}](按笔数降序)."""
    if by not in GROUP_BYS:
        raise ValueError(f"by 只收 {GROUP_BYS} · 收到 {by!r}")
    g: dict[str, list[Mapping[str, Any]]] = {}
    for r in rows:
        if r.get("status") != "ok" or r.get("ret_pct") is None:
            continue
        g.setdefault(str(r.get(by) or "缺"), []).append(r)
    out = []
    for k, xs in g.items():
        rets = [float(x["ret_pct"]) for x in xs]
        eb = [float(x["excess_vs_basket"]) for x in xs if x.get("excess_vs_basket") is not None]
        en = [float(x["excess_vs_bench"]) for x in xs if x.get("excess_vs_bench") is not None]
        out.append(
            {
                "key": k,
                "n": len(rets),
                "mean": round(statistics.fmean(rets), 4),
                "median": round(statistics.median(rets), 4),
                "win_rate": round(sum(1 for v in rets if v > 0) / len(rets), 4),
                "vs_basket": round(statistics.fmean(eb), 4) if eb else None,
                "vs_basket_n": len(eb),
                "vs_bench": round(statistics.fmean(en), 4) if en else None,
                "vs_bench_n": len(en),
                "verdict": "样本不足 · 不下结论" if len(rets) < SMALL_SAMPLE_N else None,
            }
        )
    return sorted(out, key=lambda x: (-int(x["n"]), str(x["key"])))


# ══ 取数 ══════════════════════════════════════════════════════════════════════════


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _cn(t: datetime) -> datetime:
    return t.astimezone(_CN_TZ) if t.tzinfo else t.replace(tzinfo=_CN_TZ)


def _jl(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return None
    return v


_SQL_CYCLES = """
SELECT 'archived' AS src, account_id, code, cycle_seq, opened_at, closed_at, cost_basis_history
  FROM holding_cycles WHERE opened_at >= %(era)s
UNION ALL
SELECT 'holding' AS src, account_id, code, cycle_seq, cycle_opened_at AS opened_at, closed_at, cost_basis_history
  FROM holdings WHERE cycle_opened_at >= %(era)s AND closed_at IS NULL
"""
_SQL_FILLS = """
SELECT decision_id::text AS decision_id, trade_date, code, action, fill_price, filled_at, book, book_effective,
       basis_readings, fill_status
  FROM desk_directives WHERE decision_id = ANY(%s::uuid[])
"""


def load_cycles(conn: Any, as_of: date) -> list[Cycle]:
    """截到 `as_of` 收盘的持仓周期(纪元起 · 已了结 ∪ 在持 · 同一周期两处都有时取归档那份)· 每笔成交补指令账的时刻."""
    era = datetime.combine(RULER_ERA_START, time(0, 0), tzinfo=_CN_TZ)
    with conn.cursor(row_factory=dict_row) as cur:
        raw = _all(cur, _SQL_CYCLES, {"era": era})
        by: dict[tuple[str, str, int], dict[str, Any]] = {}
        for r in raw:
            k = (str(r["account_id"]), str(r["code"]), int(r["cycle_seq"]))
            if k in by and by[k]["src"] == "archived":
                continue
            by[k] = r
        ids = sorted(
            {
                str(e.get("decision_id"))
                for r in by.values()
                for e in (_jl(r.get("cost_basis_history")) or [])
                if isinstance(e, dict) and e.get("decision_id")
            }
        )
        desk = {str(x["decision_id"]): x for x in _all(cur, _SQL_FILLS, (ids,))} if ids else {}
    out: list[Cycle] = []
    for (acct, code, seq), r in sorted(by.items()):
        fills: list[Fill] = []
        hist = [e for e in (_jl(r.get("cost_basis_history")) or []) if isinstance(e, dict)]
        # 🔴 评审建议 6 处置(12-03):送转除权平移(`exright_shift`)把它之前的流水整段换到新坐标(股数 ×、价 ÷ (1+送转))并在末尾
        #    追加 `corporate_action` 元事件 ⇒ 每一笔的坐标日 = 它之后最后一次平移的除权日(没有 ⇒ 成交日)· 指令账的成交价是原坐标
        #    ⇒ 账本价缺而退指令账价时按其后各次送转折到同一坐标(与账本股数配对)
        metas = [
            (i, e)
            for i, e in enumerate(hist)
            if str(e.get("action") or "") == "corporate_action" and e.get("ex_date")
        ]
        for i, e in enumerate(hist):
            did = str(e["decision_id"]) if e.get("decision_id") else None
            dd = desk.get(did or "")
            side = side_of((dd or {}).get("action")) or side_of(e.get("action"))
            if side is None:
                continue
            day = (dd or {}).get("trade_date") or (
                date.fromisoformat(str(e["date"])[:10]) if e.get("date") else None
            )
            if day is None or day > as_of:
                continue
            later = [m for j, m in metas if j > i]
            coord = (
                max(date.fromisoformat(str(m["ex_date"])[:10]) for m in later) if later else None
            )
            if e.get("price") is not None:
                px = _f(e.get("price"))
            else:
                px0 = _f((dd or {}).get("fill_price"))
                cum = 1.0
                for m in later:
                    cum *= 1.0 + (_f(m.get("stk_div")) or 0.0)
                px = None if px0 is None else round(px0 / cum, 4)
            at = (dd or {}).get("filled_at")
            fills.append(
                Fill(
                    decision_id=did,
                    side=side,
                    day=day,
                    at=_cn(at) if at else None,
                    price=px,
                    shares=_f(e.get("quantity_shares")),
                    coord_day=coord if (coord is not None and coord > day) else None,
                )
            )
        fills.sort(key=lambda f: (f.day, f.at or datetime.combine(f.day, time(0), tzinfo=_CN_TZ)))
        if not any(f.side == "buy" for f in fills):
            continue
        out.append(
            Cycle(
                account_id=acct,
                code=code,
                cycle_seq=seq,
                opened_at=_cn(r["opened_at"]) if r.get("opened_at") else None,
                fills=fills,
                desk={k: v for k, v in desk.items() if any(f.decision_id == k for f in fills)},
            )
        )
    return out


def _trading_days(cur: Any, lo: date, hi: date) -> list[date]:
    return [
        r["trade_date"]
        for r in _all(
            cur,
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date BETWEEN %s AND %s ORDER BY trade_date",
            (lo, hi),
        )
    ]


def _prev_td(cur: Any, d: date) -> date | None:
    r = _all(
        cur,
        "SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date < %s",
        (d,),
    )
    return r[0]["d"] if r else None


def _nth_td_after(cur: Any, d: date, n: int) -> date | None:
    r = _all(
        cur,
        "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date > %s ORDER BY trade_date "
        "LIMIT 1 OFFSET %s",
        (d, n - 1),
    )
    return r[0]["trade_date"] if r else None


#: ETF 场内日线(ETF 不进 `daily_quotes` · `board_rules.is_etf_code` / `quote_table` 同一判法)· 行的形状与
#:   `forward_returns._load_etf` 同一口径:成交量 = `vol_shou` · 复权因子恒 1(这张表没有因子 ⇒ 未复权 · 调用方在 window_basis 写明)
_SQL_DAILY_ETF = (
    "SELECT code, trade_date, close, 1.0::numeric AS adj_factor, vol_shou AS volume FROM etf_daily_quotes "
    "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s"
)
_SQL_DAILY_STOCK = (
    "SELECT code, trade_date, close, adj_factor, volume FROM daily_quotes WHERE code = ANY(%s) "
    "AND trade_date BETWEEN %s AND %s"
)


def _daily(
    cur: Any, codes: Sequence[str], lo: date, hi: date
) -> dict[tuple[str, date], dict[str, Any]]:
    """这几只码 [lo, hi] 的日线(收盘 · 复权因子 · 成交量)· 🔴 评审必改 2(12-03):ETF 读 `etf_daily_quotes`
    (原来只查 `daily_quotes` ⇒ 恐慌日宽基 / 行业 ETF 在持每晚「在持部分当晚收盘缺」· 生产 ETF 日线只在后一张表)."""
    if not codes:
        return {}
    from src.core.board_rules import is_etf_code

    etf = [str(c) for c in codes if is_etf_code(str(c))]
    stock = [str(c) for c in codes if not is_etf_code(str(c))]
    out: dict[tuple[str, date], dict[str, Any]] = {}
    for sql, cs in ((_SQL_DAILY_STOCK, stock), (_SQL_DAILY_ETF, etf)):
        if cs:
            for r in _all(cur, sql, (cs, lo, hi)):
                out[(str(r["code"]), r["trade_date"])] = r
    return out


def _snap_px(cur: Any, codes: Sequence[str], d: date, at: datetime) -> dict[str, float]:
    """5 分钟全市场快照:`at` 之前最近一拍的价(正常拍)."""
    if not codes:
        return {}
    return {
        str(r["code"]): float(r["price"])
        for r in _all(
            cur,
            "SELECT DISTINCT ON (code) code, price FROM market_snapshot_5min WHERE trade_date = %s AND tick_ts <= %s "
            "AND tick_kind = 'regular' AND code = ANY(%s) AND price > 0 ORDER BY code, tick_ts DESC",
            (d, at, list(codes)),
        )
        if r.get("price") is not None
    }


def _bench_minute(cur: Any, d: date, at: datetime) -> float | None:
    r = _all(
        cur,
        "SELECT close FROM intraday_bars_daily WHERE code = %s AND trade_date = %s AND granularity = '1min' "
        "AND bar_time <= %s ORDER BY bar_time DESC LIMIT 1",
        (BENCH_MINUTE, d, _cn(at).time()),
    )
    return _f(r[0]["close"]) if r else None


def _bench_close(cur: Any, d: date | None) -> float | None:
    if d is None:
        return None
    r = _all(
        cur,
        "SELECT close FROM benchmark_quotes WHERE code = %s AND trade_date = %s AND close > 0",
        (BENCH_DAILY, d),
    )
    return _f(r[0]["close"]) if r else None


def _tier_at(
    cur: Any, d: date, at: datetime | None
) -> tuple[str | None, datetime | None, str | None]:
    if at is None:
        return None, None, "首笔买入成交时刻缺"
    try:
        r = _all(
            cur,
            "SELECT tier, tick_ts FROM market_mainline_degree WHERE trade_date = %s AND kind = 'tick' AND tick_ts <= %s "
            "ORDER BY tick_ts DESC LIMIT 1",
            (d, at),
        )
    except Exception as e:  # noqa: BLE001 · 表还没建(路 A 迁移前)⇒ 空并写原因
        return None, None, f"主线度表读不到({type(e).__name__})"
    if not r:
        return None, None, "主线度表没有首笔买入那一拍之前的行"
    return str(r[0]["tier"]), r[0]["tick_ts"], None


def _basket_of(
    conn: Any, cyc: Cycle, first: Fill, object_key: str | None
) -> tuple[list[str], str, str | None, int | None, dict[str, Any]]:
    """篮子成员 ⇒ (成员, basket_source, kind, basket_id, 依据):冻结篮子 ⇒ 现取(路 A `basket_members_for`)⇒ 成员表那一拍 ⇒ 没有."""
    with conn.cursor(row_factory=dict_row) as cur:
        try:
            with conn.transaction():
                r = _all(
                    cur,
                    "SELECT basket_id, object_kind, members, member_source, object_key, frozen_at FROM holding_basket "
                    "WHERE account_id = %s AND code = %s AND cycle_seq = %s",
                    (cyc.account_id, cyc.code, cyc.cycle_seq),
                )
        except Exception as e:  # noqa: BLE001 · 篮子表读不到 ⇒ 现取
            r = []
            logger.warning(f"trade_ruler · holding_basket 读不到 · {type(e).__name__}")
    if r:
        b = r[0]
        kind = str(b.get("object_kind") or "")
        mem = [str(x) for x in (b.get("members") or [])]
        return (
            mem,
            "frozen",
            kind,
            int(b["basket_id"]),
            {"member_source": b.get("member_source"), "object_key": b.get("object_key")},
        )
    at = first.at or datetime.combine(first.day, time(9, 30), tzinfo=_CN_TZ)
    try:
        from src.fetch.holding_basket import basket_members_for

        mem, kind, src, basis = basket_members_for(
            conn, code=cyc.code, object_key=object_key, at=at
        )
        if mem and kind != "broad":
            return (
                list(mem),
                "reconstructed",
                kind,
                None,
                {"member_source": src, **dict(basis or {})},
            )
    except Exception as e:  # noqa: BLE001 · 路 A 的现取读不到 ⇒ 退成员表那一拍
        logger.warning(f"trade_ruler · basket_members_for 失败 · {type(e).__name__}: {e!s:.100}")
    if object_key and object_key.startswith(("reason:", "cluster:")):
        col = "cluster_key" if object_key.startswith("cluster:") else "line_key"
        with conn.cursor(row_factory=dict_row) as cur:
            t = _all(
                cur,
                f"SELECT max(tick_ts) AS ts FROM line_member_tick WHERE trade_date = %s AND {col} = %s AND tick_ts <= %s",
                (first.day, object_key, at),
            )
            ts = t[0]["ts"] if t else None
            if ts is not None:
                mem = [
                    str(x["code"])
                    for x in _all(
                        cur,
                        f"SELECT DISTINCT code FROM line_member_tick WHERE trade_date = %s AND {col} = %s AND tick_ts = %s",
                        (first.day, object_key, ts),
                    )
                ]
                if mem:
                    kind = "cluster" if col == "cluster_key" else "line"
                    return (
                        sorted(mem),
                        "reconstructed",
                        kind,
                        None,
                        {"member_source": "line_member_tick", "member_tick_ts": ts.isoformat()},
                    )
    return (
        [],
        "none",
        None,
        None,
        {"why": "没有冻结篮子 · 对象成员取不到(宽基 / 首笔买入那一拍成员表没有这个对象)"},
    )


def basket_from_moment(
    conn: Any,
    object_key: str,
    d: date,
    at: datetime,
    end: date,
    *,
    min_valid: int = BASKET_MIN_VALID,
) -> dict[str, Any]:
    """一个对象在 `at` 那一拍的全部成员(成员表那一拍 · 簇按 cluster_key)从那一刻(5 分钟快照)到 `end` 收盘的等权涨幅(%)
    ⇒ {ret_pct, n_members, n_valid, member_tick, why}(机会账「被放过的主线龙头前排之后 5 日」的篮子那一格 · C-2)."""
    col = "cluster_key" if str(object_key).startswith("cluster:") else "line_key"
    with conn.cursor(row_factory=dict_row) as cur:
        t = _all(
            cur,
            f"SELECT max(tick_ts) AS ts FROM line_member_tick WHERE trade_date = %s AND {col} = %s AND tick_ts <= %s",
            (d, object_key, at),
        )
        mts = t[0]["ts"] if t else None
        mem = (
            sorted(
                str(x["code"])
                for x in _all(
                    cur,
                    f"SELECT DISTINCT code FROM line_member_tick WHERE trade_date = %s AND {col} = %s AND tick_ts = %s",
                    (d, object_key, mts),
                )
            )
            if mts
            else []
        )
        start = _snap_px(cur, mem, d, at)
        q = _daily(cur, mem, d, end)
    s0 = {
        c: v * (_f((q.get((c, d)) or {}).get("adj_factor")) or 1.0)
        for c, v in start.items()
        if _f((q.get((c, d)) or {}).get("volume"))
    }
    e1 = {
        c: float(q[(c, end)]["close"]) * (_f(q[(c, end)].get("adj_factor")) or 1.0)
        for c in s0
        if (c, end) in q and _f(q[(c, end)].get("close")) and _f(q[(c, end)].get("volume"))
    }
    w = basket_window(s0, e1)
    ok = w["n_valid"] >= min_valid
    return {
        "ret_pct": w["ret_pct"] if ok else None,
        "n_members": len(mem),
        "n_valid": w["n_valid"],
        "member_tick": mts.isoformat() if mts else None,
        "why": None
        if ok
        else (f"有效成员 {w['n_valid']} < {min_valid}" if mem else "那一拍成员表没有这个对象"),
    }


# ══ 一笔 ══════════════════════════════════════════════════════════════════════════


def compute_cycle(conn: Any, cyc: Cycle, d: date, *, row_kind: str) -> dict[str, Any]:
    """一个周期截到 `d` 收盘的一行(不写库)."""
    from src.db.forward_returns import forward_from_price

    fills = [f for f in cyc.fills if f.day <= d]
    buys = [f for f in fills if f.side == "buy"]
    sells = [f for f in fills if f.side == "sell"]
    first = buys[0]
    fd = cyc.desk.get(first.decision_id or "") or {}
    br = _jl(fd.get("basis_readings"))
    br = br if isinstance(br, dict) else {}
    line = br.get("line") if isinstance(br.get("line"), dict) else {}
    object_key = line.get("line_key") if line else None
    book = fd.get("book_effective") or fd.get("book") or "unbooked"
    miss: dict[str, Any] = {}
    end_day = sells[-1].day if (row_kind != "open" and sells) else d
    eod = datetime.combine(d, time(23, 59), tzinfo=_CN_TZ)
    coord_days = [f.coord_day for f in fills if f.coord_day is not None]
    with conn.cursor(row_factory=dict_row) as cur:
        prev0 = _prev_td(cur, first.day)
        post_day = _nth_td_after(cur, end_day, POST_EXIT_TD) if row_kind == "post_exit" else None
        hi = max(x for x in (d, end_day, post_day, *coord_days) if x is not None)
        tds = _trading_days(cur, first.day, end_day)
        own = _daily(cur, [cyc.code], prev0 or first.day, hi)
        tier, tier_ts, tier_why = _tier_at(cur, first.day, first.at)
    if tier_why:
        miss["tier_at_buy"] = tier_why

    def adj_own(day: date) -> float | None:
        return _f((own.get((cyc.code, day)) or {}).get("adj_factor"))

    def px_on_own_day(f: Fill) -> float | None:
        """这一笔成交价折回成交日坐标(被送转平移换过坐标的流水 × 因子(坐标日)÷ 因子(成交日))· 因子缺 ⇒ 原价."""
        if f.price is None or f.coord_day is None:
            return f.price
        a_c, a_d = adj_own(f.coord_day), adj_own(f.day)
        return f.price * a_c / a_d if (a_c and a_d) else f.price

    mark = None if row_kind != "open" else _f((own.get((cyc.code, d)) or {}).get("close"))
    tr = ticket_result(fills, mark_close=mark, adj_of=adj_own, mark_day=d)
    status = "ok" if tr["why"] is None else "incomplete"
    if tr["why"]:
        miss["ret_pct"] = tr["why"]
    # ── 读数:当天封没封 · 买时已涨多少 · 第 3 日收盘 ──
    sealed_day0: bool | None = None
    try:
        from src.fetch.opportunity_ledger_classes import sealed_close_map

        with conn.cursor(row_factory=dict_row) as cur:
            sealed_day0 = sealed_close_map(cur, first.day, [cyc.code], eod).get(
                cyc.code, (None, "none")
            )[0]
    except Exception as e:  # noqa: BLE001
        miss["sealed_day0"] = f"读不到({type(e).__name__})"
    pc0 = _f((own.get((cyc.code, prev0)) or {}).get("close")) if prev0 else None
    gain_at_buy = None
    first_px = px_on_own_day(first)
    last_sell_px = px_on_own_day(sells[-1]) if sells else None
    if first_px and pc0:
        a_prev, a0 = adj_own(prev0) if prev0 else None, adj_own(first.day)  # type: ignore[arg-type]
        ratio = (a0 / a_prev) if (a0 and a_prev) else 1.0
        gain_at_buy = round((first_px * ratio / pc0 - 1.0) * 100.0, 4)
    ret_c3 = post5_stock = None
    try:
        if first_px:
            fw = forward_from_price(conn, cyc.code, first.day, first_px, as_of=eod)
            ret_c3 = (
                None if fw.get("ret_px_c3") is None else round(float(fw["ret_px_c3"]) * 100.0, 4)
            )
        if row_kind == "post_exit" and sells and last_sell_px:
            fw5 = forward_from_price(conn, cyc.code, sells[-1].day, last_sell_px, as_of=eod)
            post5_stock = (
                None if fw5.get("ret_px_c5") is None else round(float(fw5["ret_px_c5"]) * 100.0, 4)
            )
            if post5_stock is None:
                miss["post5_stock_pct"] = (fw5.get("gaps") or {}).get("ret_px_c5") or "缺"
    except ValueError as e:
        miss["ret_c3_pct"] = f"前向收益算不了({e!s:.60})"
    # ── 篮子 ──
    members, b_src, b_kind, b_id, b_basis = _basket_of(conn, cyc, first, object_key)
    basket: dict[str, Any] = {"ret_pct": None, "max_pct": None, "n_valid": 0}
    post5_basket = None
    b_missing = None
    win: dict[str, Any] = {
        "start_at": first.at.isoformat() if first.at else None,
        "end_at": (
            sells[-1].at.isoformat() if (row_kind != "open" and sells and sells[-1].at) else None
        ),
        "end_day": end_day.isoformat(),
        "basket": b_basis,
    }
    from src.core.board_rules import is_etf_code

    if is_etf_code(cyc.code):
        # 评审必改 2:ETF 收盘读场内日线、未复权(与 forward_returns 的 ETF 口径同 · gaps 写 etf_unadjusted)
        win["own_quotes"] = "etf_daily_quotes"
        win["own_adj"] = "etf_unadjusted"
    if coord_days:
        win["exright_coord"] = sorted({x.isoformat() for x in coord_days})
    if b_kind == "broad":
        b_missing = "宽基 ⇒ 只并排中证1000"
    elif not members:
        b_missing = str(b_basis.get("why") or "篮子成员空")
    else:
        with conn.cursor(row_factory=dict_row) as cur:
            md = _daily(cur, members, prev0 or first.day, hi)
            start = _snap_px(cur, members, first.day, first.at) if first.at else {}
            start_basis = "snapshot"
            if not start:
                start_basis = "prev_close"
                start = {
                    c: float(md[(c, prev0)]["close"])
                    for c in members
                    if prev0 and (c, prev0) in md and _f(md[(c, prev0)].get("close"))
                }
            # 停牌不计:起点那天没成交的成员剔掉
            start = {
                c: v for c, v in start.items() if _f((md.get((c, first.day)) or {}).get("volume"))
            }
            if row_kind != "open" and sells and sells[-1].at:
                end = _snap_px(cur, members, end_day, sells[-1].at)
                end_basis = "snapshot"
                if not end:
                    end_basis = "close"
            else:
                end, end_basis = {}, "close"
            if not end:
                end = {
                    c: float(md[(c, end_day)]["close"])
                    for c in members
                    if (c, end_day) in md and _f(md[(c, end_day)].get("close"))
                }
            end = {c: v for c, v in end.items() if _f((md.get((c, end_day)) or {}).get("volume"))}

            def adj(c: str, day: date | None) -> float:
                v = _f((md.get((c, day)) or {}).get("adj_factor")) if day else None
                return v or 1.0

            s_day = prev0 if start_basis == "prev_close" else first.day
            start_adj = {c: v * adj(c, s_day) for c, v in start.items()}
            end_adj = {c: v * adj(c, end_day) for c, v in end.items()}
            path = [
                {
                    c: float(md[(c, td)]["close"]) * adj(c, td)
                    for c in members
                    if (c, td) in md
                    and _f(md[(c, td)].get("close"))
                    and _f(md[(c, td)].get("volume"))
                }
                for td in tds
                if td
                < end_day  # 终点那天只认终点本身(了结 = 卖出那一刻 · 在持 = 当晚收盘)· 卖出之后的收盘不进期内最大
            ]
            basket = basket_window(start_adj, end_adj, path)
            win.update(
                {
                    "basket_start": start_basis,
                    "basket_end": end_basis,
                    "basket_start_day": str(s_day),
                }
            )
            if basket["n_valid"] < BASKET_MIN_VALID:
                b_missing = f"篮子有效成员不足({basket['n_valid']} < {BASKET_MIN_VALID})"
                basket = {"ret_pct": None, "max_pct": None, "n_valid": basket["n_valid"]}
            elif row_kind == "post_exit" and post_day is not None:
                p5 = {
                    c: float(md[(c, post_day)]["close"]) * adj(c, post_day)
                    for c in end_adj
                    if (c, post_day) in md and _f(md[(c, post_day)].get("close"))
                }
                pb = basket_window(end_adj, p5)
                post5_basket = pb["ret_pct"] if pb["n_valid"] >= BASKET_MIN_VALID else None
                if post5_basket is None:
                    miss["post5_basket_pct"] = f"第 {POST_EXIT_TD} 日收盘有效成员不足"
    if b_missing:
        miss["basket_ret_pct"] = b_missing
    # ── 中证1000 ──
    with conn.cursor(row_factory=dict_row) as cur:
        b0 = _bench_minute(cur, first.day, first.at) if first.at else None
        bench_basis = "minute"
        if b0 is None:
            b0 = _bench_close(cur, prev0)
            bench_basis = "prev_close"
        if row_kind != "open" and sells and sells[-1].at:
            b1 = _bench_minute(cur, end_day, sells[-1].at)
            if b1 is None:
                b1 = _bench_close(cur, end_day)
                bench_basis += "→close"
            else:
                bench_basis += "→minute"
        else:
            b1 = _bench_close(cur, end_day)
            bench_basis += "→close"
    bench = _pct(b1, b0)
    if bench is None:
        miss["bench_ret_pct"] = "中证1000 起点或终点缺"
    ret = tr["ret_pct"]
    return {
        "cycle_key": cyc.key,
        "account_id": cyc.account_id,
        "code": cyc.code,
        "cycle_seq": cyc.cycle_seq,
        "as_of_date": post_day if (row_kind == "post_exit" and post_day) else d,
        "row_kind": row_kind,
        "status": status,
        "incomplete_reason": tr["why"] if status == "incomplete" else None,
        "book": book if book in BOOKS else "unbooked",
        "entry_class": br.get("entry_class"),
        "object_key": object_key,
        "tier_at_buy": tier,
        "tier_tick_ts": tier_ts,
        "opened_at": cyc.opened_at,
        "closed_at": (sells[-1].at if (tr.get("closed") and sells) else None),
        "first_buy_decision_id": first.decision_id,
        "n_buys": len(buys),
        "n_sells": len(sells),
        "invested": tr["invested"],
        "recovered": tr["recovered"],
        "shares_open": tr["shares_open"],
        "mark_price": mark,
        "pnl": tr["pnl"],
        "ret_pct": ret,
        "basket_id": b_id,
        "basket_source": b_src,
        "basket_kind": b_kind,
        "basket_n": len(members),
        "basket_n_valid": basket["n_valid"],
        "basket_ret_pct": basket["ret_pct"],
        "basket_max_pct": basket["max_pct"],
        "basket_missing": b_missing,
        "bench_ret_pct": bench,
        "bench_basis": bench_basis,
        "excess_vs_basket": (
            None if ret is None or basket["ret_pct"] is None else round(ret - basket["ret_pct"], 4)
        ),
        "excess_vs_bench": None if ret is None or bench is None else round(ret - bench, 4),
        "capture": capture_of(ret, basket["max_pct"]),
        "sealed_day0": sealed_day0,
        "gain_at_buy_pct": gain_at_buy,
        "ret_c3_pct": ret_c3,
        "post5_stock_pct": post5_stock,
        "post5_basket_pct": post5_basket,
        "fills": [
            {
                "decision_id": f.decision_id,
                "side": f.side,
                "day": f.day.isoformat(),
                "at": f.at.isoformat() if f.at else None,
                "price": f.price,
                "shares": f.shares,
            }
            for f in fills
        ],
        "window_basis": win,
        "cell_missing": miss,
    }


def expected_for_day(conn: Any, d: date) -> list[tuple[Cycle, str]]:
    """截到 `d` 收盘**应有**的 (周期, 行种类)(不算数 · 不写库):在持 ⇒ open · 当天了结 ⇒ closed ·
    了结后第 POST_EXIT_TD 个交易日 = d ⇒ post_exit."""
    out: list[tuple[Cycle, str]] = []
    for cyc in load_cycles(conn, d):
        fills = [f for f in cyc.fills if f.day <= d]
        if not any(f.side == "buy" for f in fills):
            continue
        bal = sum(float(f.shares or 0) for f in fills if f.side == "buy") - sum(
            float(f.shares or 0) for f in fills if f.side == "sell"
        )
        sells = [f for f in fills if f.side == "sell"]
        closed = abs(bal) < 1e-9 and bool(sells)
        if not closed:
            out.append((cyc, "open"))
        elif sells[-1].day == d:
            out.append((cyc, "closed"))
        else:
            with conn.cursor(row_factory=dict_row) as cur:
                if _nth_td_after(cur, sells[-1].day, POST_EXIT_TD) == d:
                    out.append((cyc, "post_exit"))
    return out


def rows_present(conn: Any, d: date) -> dict[tuple[str, str], str]:
    """`d` 那一晚已经写了的 (cycle_key, row_kind) ⇒ 状态(同键多版有一版 ok 即 ok)."""
    with conn.cursor(row_factory=dict_row) as cur:
        rows = _all(
            cur,
            f"SELECT cycle_key, row_kind, bool_or(status = 'ok') AS any_ok FROM {TABLE} "
            "WHERE as_of_date = %s GROUP BY cycle_key, row_kind",
            (d,),
        )
    return {
        (str(r["cycle_key"]), str(r["row_kind"])): ("ok" if r["any_ok"] else "incomplete")
        for r in rows
    }


def rows_for_day(
    conn: Any, d: date, *, have: Mapping[tuple[str, str], str] | None = None
) -> list[dict[str, Any]]:
    """截到 `d` 收盘该写的行(不写库)· 应有集合见 `expected_for_day`.

    🔴 评审必改 3(12-03):`have`(补算班 · `rows_present` 的结果)给了 ⇒ **逐个 (cycle_key, row_kind) 核缺补缺**:已有 ok 行的跳过;
    只有账不全行的重算、算出 ok 才写(还是账不全不另起一行);一行都没有的照算照写。原来按「这一天有没有任何一行」整天跳过 ⇒
    某笔了结那晚单笔算错(别的在持行都写了)次日起永远补不上、`latest_rows` 永远显示它「在持 · 前一晚浮盈」。"""
    out: list[dict[str, Any]] = []
    for cyc, k in expected_for_day(conn, d):
        prior = have.get((cyc.key, k)) if have is not None else None
        if prior == "ok":
            continue
        try:
            with conn.transaction():
                row = compute_cycle(conn, cyc, d, row_kind=k)
        except Exception as e:  # noqa: BLE001 · 一笔算不了不连累别的(回执报 · 次晚补算班按键重试)
            logger.error(f"trade_ruler · {cyc.key} {k} {d} · {type(e).__name__}: {e!s:.160}")
            out.append(
                {
                    "cycle_key": cyc.key,
                    "row_kind": k,
                    "error": f"{type(e).__name__}: {e!s:.160}",
                }
            )
            continue
        if prior == "incomplete" and row.get("status") != "ok":
            continue
        out.append(row)
    return out


_COLS: tuple[str, ...] = (
    "cycle_key",
    "account_id",
    "code",
    "cycle_seq",
    "as_of_date",
    "row_kind",
    "status",
    "incomplete_reason",
    "book",
    "entry_class",
    "object_key",
    "tier_at_buy",
    "tier_tick_ts",
    "opened_at",
    "closed_at",
    "first_buy_decision_id",
    "n_buys",
    "n_sells",
    "invested",
    "recovered",
    "shares_open",
    "mark_price",
    "pnl",
    "ret_pct",
    "basket_id",
    "basket_source",
    "basket_kind",
    "basket_n",
    "basket_n_valid",
    "basket_ret_pct",
    "basket_max_pct",
    "basket_missing",
    "bench_ret_pct",
    "bench_basis",
    "excess_vs_basket",
    "excess_vs_bench",
    "capture",
    "sealed_day0",
    "gain_at_buy_pct",
    "ret_c3_pct",
    "post5_stock_pct",
    "post5_basket_pct",
    "fills",
    "window_basis",
    "cell_missing",
)
_JSON_COLS = frozenset({"fills", "window_basis", "cell_missing"})


def _jd(v: Any) -> str:
    def _d(x: Any) -> Any:
        if isinstance(x, Decimal):
            return float(x)
        if isinstance(x, datetime | date):
            return x.isoformat()
        return str(x)

    return json.dumps(v, ensure_ascii=False, default=_d)


def write_rows(conn: Any, rows: Sequence[Mapping[str, Any]]) -> int:
    """追加写(同晚重跑另起一行 · 不覆盖)· 不提交."""
    n = 0
    sql = (
        f"INSERT INTO {TABLE} ({', '.join(_COLS)}, fee_basis) VALUES ("
        + ", ".join("%s::jsonb" if c in _JSON_COLS else "%s" for c in _COLS)
        + ", %s)"
    )
    for r in rows:
        if "error" in r:
            continue
        conn.execute(sql, [*(_jd(r[c]) if c in _JSON_COLS else r[c] for c in _COLS), FEE_BASIS])
        n += 1
    return n


# rule:weekly.core_rulers
# rule:score.four_scorecards
def build_ruler(conn: Any, d: date, *, only_missing: bool = False) -> dict[str, Any]:
    """截到 `d` 收盘算一遍并追加落库(不提交)⇒ 回执 {as_of, rows, open, closed, post_exit, incomplete, errors, present}.

    `only_missing`(补算班 · 评审必改 3):逐个 (cycle_key, row_kind) 核缺补缺(已有 ok 行的不重算 · 历史永不改写);
    False(今天那一晚)⇒ 全部重算追加(同晚重跑另起一行)。`errors` 非空 = 这一晚有笔没算成(作业回执标降级 · 次晚按键重试)。"""
    have = rows_present(conn, d) if only_missing else None
    rows = rows_for_day(conn, d, have=have)
    n = write_rows(conn, rows)
    kinds = [r.get("row_kind") for r in rows if "error" not in r]
    return {
        "as_of": d.isoformat(),
        "present": sum(1 for v in (have or {}).values() if v == "ok"),
        "rows": n,
        "open": kinds.count("open"),
        "closed": kinds.count("closed"),
        "post_exit": kinds.count("post_exit"),
        "incomplete": sum(1 for r in rows if r.get("status") == "incomplete"),
        "errors": {r["cycle_key"]: r["error"] for r in rows if "error" in r},
    }


# ══ 读口 ══════════════════════════════════════════════════════════════════════════

_SQL_LATEST = f"""
SELECT DISTINCT ON (cycle_key, row_kind) * FROM {TABLE}
 WHERE as_of_date <= %(d)s AND (%(t)s::timestamptz IS NULL OR computed_at <= %(t)s)
 ORDER BY cycle_key, row_kind, as_of_date DESC, computed_at DESC, id DESC
"""


def latest_rows(
    conn: Any, *, as_of: date | None = None, as_of_ts: datetime | None = None
) -> list[dict[str, Any]]:
    """每个周期截到 `as_of` 的最新一行(了结的取终行 · 在持的取最后一晚 · 卖出后 5 日那一行的两列并进来)· 同晚多版取最新 computed_at;
    `as_of_ts` 给了 ⇒ 只认那一刻之前算出来的行(回看「当时那一版」)."""
    from src.core.time_utils import today_cn

    d = as_of or today_cn()
    with conn.cursor(row_factory=dict_row) as cur:
        rows = _all(cur, _SQL_LATEST, {"d": d, "t": as_of_ts})
    by: dict[str, dict[str, dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(str(r["cycle_key"]), {})[str(r["row_kind"])] = r
    out = []
    for _k, kinds in by.items():
        base = kinds.get("closed") or kinds.get("open")
        if base is None:
            continue
        x = dict(base)
        pe = kinds.get("post_exit")
        if pe is not None and kinds.get("closed") is not None:
            x["post5_stock_pct"] = pe.get("post5_stock_pct")
            x["post5_basket_pct"] = pe.get("post5_basket_pct")
            x["post5_as_of"] = pe.get("as_of_date")
            # 🔴 评审建议 7(12-03):≤2 个交易日了结的周期,终行写入那晚第 3 日收盘还没到 ⇒ 从卖后第 5 日那一行补(读数 · 不进小计)
            if x.get("ret_c3_pct") is None and pe.get("ret_c3_pct") is not None:
                x["ret_c3_pct"] = pe.get("ret_c3_pct")
                x["ret_c3_from"] = "post_exit"
        out.append(x)
    return sorted(out, key=lambda r: (str(r.get("opened_at") or ""), str(r["cycle_key"])))


def recent_closed(conn: Any, n: int = 10, *, as_of: date | None = None) -> list[dict[str, Any]]:
    """最近 n 笔已了结的(按了结时刻倒序)."""
    rows = [r for r in latest_rows(conn, as_of=as_of) if r.get("row_kind") == "closed"]
    rows.sort(key=lambda r: str(r.get("closed_at") or r.get("as_of_date") or ""), reverse=True)
    return rows[:n]


def _p(v: Any) -> str:
    return "—" if v is None else f"{float(v):+.2f}%"


def row_line(r: Mapping[str, Any], name: str | None = None) -> str:
    """一笔一行人话(自评页 · 日报共用 · 纯函数)."""
    who = f"{r.get('code')}{(' ' + name) if name else ''}"
    state = "在持" if r.get("row_kind") == "open" else "了结"
    basket = (
        _p(r.get("basket_ret_pct"))
        if r.get("basket_ret_pct") is not None
        else (f"—({r.get('basket_missing') or '篮子缺'})")
    )
    tail = ""
    if r.get("capture") is not None:
        tail += f" · 拿到篮子最大涨幅的 {float(r['capture']):.0%}"
    if r.get("post5_stock_pct") is not None or r.get("post5_basket_pct") is not None:
        tail += f" · 卖后 {POST_EXIT_TD} 日 票 {_p(r.get('post5_stock_pct'))} / 篮子 {_p(r.get('post5_basket_pct'))}"
    if r.get("status") != "ok":
        return f"{who} · {state} · 账不全({r.get('incomplete_reason') or '—'})"
    return (
        f"{who} · {state} · 这一笔 {_p(r.get('ret_pct'))}(未扣费)· 篮子同期 {basket} · 中证1000 {_p(r.get('bench_ret_pct'))}"
        f" · 档 {r.get('tier_at_buy') or '缺'} · {r.get('book') or '—'} · {r.get('entry_class') or '—'}{tail}"
    )


def subtotal_line(s: Mapping[str, Any], label: str) -> str:
    v = f"({s['verdict']})" if s.get("verdict") else ""
    return (
        f"{label} {s['key']}:{s['n']} 笔 · 均 {_p(s['mean'])} · 中位 {_p(s['median'])} · 赚的占 {float(s['win_rate']):.0%}"
        f" · 对篮子 {_p(s.get('vs_basket'))}(n{s.get('vs_basket_n')})· 对中证1000 {_p(s.get('vs_bench'))}{v}"
    )


def digest_line(conn: Any, d: date) -> str:
    """18:20 日报记分段第一把尺小计一行(读 `trade_ruler_daily` · 读不到如实说)."""
    try:
        rows = latest_rows(conn, as_of=d)
    except Exception as e:  # noqa: BLE001
        return f"🔴 第一把尺读不到({type(e).__name__})"
    ok = [r for r in rows if r.get("status") == "ok" and r.get("ret_pct") is not None]
    if not ok:
        return "第一把尺:纪元起还没有一笔(或都账不全)"
    total = subtotals(ok, "book")
    n = sum(int(s["n"]) for s in total)
    closed = [r for r in ok if r.get("row_kind") == "closed"]
    mean = statistics.fmean(float(r["ret_pct"]) for r in ok)
    eb = [float(r["excess_vs_basket"]) for r in ok if r.get("excess_vs_basket") is not None]
    en = [float(r["excess_vs_bench"]) for r in ok if r.get("excess_vs_bench") is not None]
    tag = "(样本不足 · 不下结论)" if n < SMALL_SAMPLE_N else ""
    return (
        f"第一把尺(纪元 {RULER_ERA_START} 起 · 按实际成交价 · 未扣费):{n} 笔(了结 {len(closed)} · 在持 {n - len(closed)})"
        f" · 均 {_p(mean)} · 对篮子 {_p(statistics.fmean(eb) if eb else None)}(n{len(eb)})"
        f" · 对中证1000 {_p(statistics.fmean(en) if en else None)}(n{len(en)}){tag}"
    )


__all__ = [
    "BASKET_MIN_VALID",
    "C3_TD",
    "GROUP_BYS",
    "POST_EXIT_TD",
    "RIGHT_TAIL_R_PCT",
    "ROW_KINDS",
    "RULER_ERA_START",
    "SMALL_SAMPLE_N",
    "Cycle",
    "Fill",
    "basket_from_moment",
    "basket_window",
    "build_ruler",
    "capture_of",
    "compute_cycle",
    "digest_line",
    "expected_for_day",
    "latest_rows",
    "load_cycles",
    "recent_closed",
    "row_line",
    "rows_for_day",
    "rows_present",
    "side_of",
    "subtotal_line",
    "subtotals",
    "ticket_result",
    "write_rows",
]
