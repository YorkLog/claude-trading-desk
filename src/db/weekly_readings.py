"""周会读数的正式读口(台账 #1164 · DEC-334 §6 第 1 / 3 / 5 / 6 项 + 周会 §2b 账户归因 / 环境档检验 · 0-LLM · 纯读).

## 为什么

DEC-334 为新机制在周会规格(`weekly_review`)里加了记分行,但读口没造 —— 周会每周用 `adhoc_readonly_sql` 照抄长 SQL 现算
(§2b ① 账户归因两张表 · ② 环境档检验 · §3 机器代卖与暂不卖再交 · 清单票两组〔🪦 W8 已删〕· 宽线 ETF 腿)。现写 SQL 的毛病:
口径散在规格散文里、每次抄一遍会漂;读不到的格被 inner join 静默丢掉(没有价的持仓进了「交易残差」· 没有成交的组念成 0)。
本模块把每一张表定成一个读函数:**同一口径只此一处**,返回体带样本量 n 与口径一句话,读不到的格返回 None 并写原因,不落成 0。

## 口径(读数不是闸 · 只念不裁 · DEC-226)

- **基价 = 买得到 / 卖得到的那一刻的价**(DEC-334 证据 ①:按判断当晚收盘价看结果会把次日开盘跳空算成优势):
  有成交的用**实际成交价**(成交正口 `src/db/fill_facts.fill_facts` · 执行条目 > 指令账镜像 · W8 第 2 组);没有成交的「放过 / 暂不卖」用**事件那一分钟的价**
  (`intraday_bars_daily` 1 分钟线 ≤ 事件时刻的最后一根收盘 · 与执行官自评页 `src/fetch/desk_selfcheck.py` 同口径);
  事件那一分钟在涨停价(`stk_limit_daily.up_limit` · 容差同 `research_call_ledger.OPEN_LIMIT_TOL`)= 买不进,单列只数、不进收益。
- **当日收盘 / 次日 / 持有窗(第 5 个交易日)** = 只经前向收益助手 `fill_facts.after_returns`(`forward_returns.forward_from_price` ·
  复权只用 adj_factor 比值 · 「第 N 日」按交易日历数 · 停牌那一格空、不顺延 · 次日一字 / 停牌 `o1_buyable=false` · 助手的 `gaps` 原样带上)·
  百分数(+0.44 = +0.44%)。🔴 W8 第 3 组换尺(`fill_facts.SCORE_RULER_SINCE` 起 · 读时现算 ⇒ 历史窗也按新口径念):原为未复权收盘、
  这只票自己的行序;ETF 由助手读场内日线 `etf_daily_quotes`(场内成交收盘 · 不用 `etf_fund_daily` 单位净值 · 那张表没有复权因子 ⇒
  未复权 · `gaps` 带 `adj: etf_unadjusted` · W8 回修 H2;回修前助手只读 `daily_quotes`,ETF 那几格空)。
  账户归因里的「当日收盘」是给持仓估值(不是之后表现),照旧读 `daily_quotes` / `etf_daily_quotes`。
- **之后 30 分钟** = 成交那一分钟(`filled_at` 北京时刻)+ 30 分钟内最后一根 1 分钟线收盘(自评页「+15 分钟」同一取法 ·
  跨午休取 11:30 那根 · 越过收盘取 15:00 那根)。
- 环境档两张表量的是那天的市场(指数收盘口径 · `benchmark_quotes` 中证1000),不是成交。

读方:MCP `query_weekly_readings(kind=…)`(ledger-read)→ 周会 `weekly_review` §2b / §3。

## 🔴 W8 换尺(重大修复 · DEC-338 · 设计稿 §14.6 H4 · `fill_facts.SCORE_RULER_SINCE` 起)

🪦 已删依赖夜里名单的尺:清单票两组(`list_buy_groups`)、方向外机械点火簇上桌 × 庭裁(`cluster_seats` · 庭不再对候选裁买)整段已删
(敢买率 / 转正账 / 冒头槽不在本模块:敢买率只在周会规格里、转正账随梯队已退役 · W8 第 5 组);换上当天盘面这把尺:
- `opportunity` 机会账周汇总(执行官四格各几次 · 各格之后表现 · 四条基线 · 读 `opportunity_ledger_daily` / `opportunity_baseline_daily`);
- `entry_classes` 入场类别各自结果(指令账 `price_trace.entry_class` · 十五类与三种入口 · 成交价为基);
- `reading_usage` 读数用没用账(`reading_usage_ledger` · 近 N 周没人引的读数 = 死件候选 · 只提议);
- `base_map` 底图覆盖率(当天最强的线昨夜有没有线卡 · 夜里写的龙头认没认对 · 线卡判断逐条对次日的结算 · `night_settlement.base_map_coverage` ·
  `card_judgement.settlement`)。
账户归因与环境档检验两张表留(环境档检验的分母 = 有作战计划行的日子;夜链缺席、只有机器锚的日子另列一组 `absent_plan`,不进各档的分母)。
记分各表注一句「未扣费,是上界」。执行官与夜庭分开:本模块按任务聚合的只有 `base_map`(夜里线卡 · 研判场),其余都是执行官的指令 / 成交,不混。
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.size_benchmark import BENCH_SMALL
from src.db.fill_facts import AFTER_BASIS, after_returns

logger = get_logger("db")
_BJ = timezone(timedelta(hours=8))

#: 中证1000(周会环境档检验的市场尺 · 与 `size_benchmark.BENCH_SMALL` 同一只)
CSI1000 = BENCH_SMALL
#: 环境档检验的两个窗(近 N 个**有作战计划**的交易日 · 周会 §2b ②)
GEAR_CHECK_WINDOWS: tuple[int, ...] = (20, 60)
#: 周会默认回看(日历日 · trade_date ∈ (as_of − N, as_of])
DEFAULT_DAYS_BACK = 7
#: 冰点修复快通道逐日明细的默认回看(日历日 · 快通道日子少 · 一周窗常为 0)
ICE_FAST_LANE_DAYS_BACK = 90
#: 明细行上限(读数恒按全部行算 · 只截展示)
ROWS_CAP = 120
#: 机器代卖那一路(`desk_fill.UNRULED_SELL_TASK_ID` 的镜像 · 测试钉同值)
UNRULED_SELL_TASK = "desk_unruled_auto_sell"
#: 记分各表的一句(四条朴素基线 · 之后表现都没扣交易成本)
UNCHARGED_NOTE = "未扣费,是上界"
#: 读数用没用账「近 N 周没人引」的缺省(与 `reading_usage.UNUSED_WEEKS` 同值 · 测试钉相等)
READING_UNUSED_WEEKS = 4

KIND_BASIS: dict[str, str] = {
    "attribution": (
        "账户归因(周会 §2b ①):逐仓本周对权益的贡献 = 昨收持股(`account_equity_daily.detail` 前一行)× (当日收盘 − 昨日记账价)"
        " · 当日买卖的成交价与收盘之差进逐日「交易残差」= 权益变化 − 出入金 − 持仓贡献;单位元,占比 = ÷ 周初权益 ×100;"
        "收盘读不到的持仓那一格 None 并点名(残差同日也 None,不把它吞进残差)"
    ),
    "gear_check": (
        "环境档检验(周会 §2b ②):近 20 / 60 个有作战计划的交易日按当日有效档(`battle_plan_daily.gear_effective` · 缺则夜定档)分组 ×"
        " 中证1000 当天涨跌(前一交易日收盘 → 当天收盘)/ 后 3 日(当天收盘 → 第 3 个交易日收盘)/ 当天昨停溢价(`env_gear_daily`"
        " 数据日 = 当天那一行 · 收盘口径);另两行:快闸日次日(服务当天的锚 `quick_gate_close`)· 被冰点修复快通道抬档的日子;均值 · 百分数 ·"
        " 🔴 分母 = 有作战计划行的日子;同一段里**夜链缺席**(没有作战计划行 · 当天只有机器锚 `env_gear_daily.machine_gear`)的交易日另列 `absent_plan`"
        "(按机器锚分组 · 不进各档的分母 · W8)"
    ),
    "auto_sell": (
        "机器代卖与暂不卖后再交(DEC-334 A-1 / A-3 · 周会 §3):代卖 = 到价行带 `facts.auto_sell` 或有 `desk_unruled_auto_sell`"
        " 机器指令的卖出腿,按腿类 / 成交状态计数;已成交的按实际成交价对之后 30 分钟(1 分钟线)与当日收盘(+ = 卖后涨 = 卖早了);"
        "再交 = `facts.rehanded_to` 顺链到最后一条,念再交次数与最后是卖是留,留下的按最后一次暂不卖那一分钟的价对当日 / 次日 / 第 5 日收盘"
        "(+ = 留对了);那一刻封在跌停价(`stk_limit_daily.down_limit`)= 本来卖不出 ⇒ 记「留 · 跌停卖不出」单列 `unsellable_n`、不进均值;"
        "最后一次暂不卖之后被别的路卖空(再交扫描标「没有持仓」)⇒ 记「已被他路卖出」、不进留下那组 · 成交价经成交正口 `fill_facts` · "
        + AFTER_BASIS
    ),
    "ice_fast_lane": (
        "被冰点修复快通道抬档的日子(DEC-334 E · 周会 §2b ②):`env_gear_daily.readings` 带「冰点修复快通道」键的 `for_trade_date`"
        " = 机器锚被抬过的交易日,逐日念 慢档 → 机器锚 · 当天有效档 · 中证1000 当天 / 后 3 日 · 当天昨停溢价(口径同 gear_check)"
    ),
    "etf_line": (
        "宽线 ETF 腿结果(三种入口表「买线不买票」· 周会 §3):`desk_directives.price_trace ? 'etf_line'`(执行官盘中下的宽线 ETF 腿"
        " · 写口三道机械前提留的读数)且已成交的买入 · 基价 = 实际成交价(成交正口 `fill_facts`)· 对当日 / 次日 / 持有窗(第 5 个交易日)· "
        + AFTER_BASIS
        + " · 🔴 ETF 收益按场内日线(`etf_daily_quotes` 收盘 · 未复权)· 那一天没有行那一格空、`gaps` 写原因(不是 0)· "
        + UNCHARGED_NOTE
    ),
    "opportunity": (
        "机会账周汇总(W8 · 设计稿 §14.6 H1 / H4):当天最强的线 × 线内前排 × 买得到的时刻(`opportunity_ledger_daily`)按执行官那一栏四格"
        "(买了 · 判断不买〔放过 · 带读数〕· 底线拦〔按底线键再数〕· 没看见)各几只 / 几刻 · 各格那一刻的价 → 当日收盘 / 次日开盘 / 次日收盘 / 第 3 日收盘"
        "(只经前向收益助手 · 百分数 · 全天买不到的不算收益)· 并排四条朴素基线(尾盘等权买线内前两只 · 尾盘买线 ETF · 龙头首次回封 · 不做)·"
        " `by_day` 逐日一行 · 🔴 名单按收盘后口径选(读它不能当成盘中可知)· " + UNCHARGED_NOTE
    ),
    "entry_classes": (
        "入场类别各自结果(W8 · H4「三类入场各自结果」):换尺日起执行官的买入成交按指令账 `price_trace.entry_class`(十五类)与三种入口"
        "(当天买 / 次日分歧后的确认 / 买线不买票)分组 × 前一日是否涨停 · 基价 = 实际成交价(成交正口)· "
        + AFTER_BASIS
        + " · 没带入场类别的(加仓 / 换仓买腿 / 恐慌腿)计 `no_class_n` · 用户坚持单列 · "
        + UNCHARGED_NOTE
    ),
    "reading_usage": (
        "读数用没用账(W8 · 设计稿 §14.6 F11):`reading_usage_ledger` 窗内每个读数键被引作支持 / 反对 · 所引与事实不符 · 被写成缺位的次数合计;"
        f"`unused` = 近 {READING_UNUSED_WEEKS} 周读数字典里有、账里一次都没出现的键(死件候选 · 只提议 · 铁律 53);账里一行都没有 ⇒ 如实写「还没有记录」(不是「全都没人用」)"
    ),
    "base_map": (
        "底图覆盖率(W8 · 设计稿 §14.6 H2 · 夜里结算 `night_settlement`):窗内每个交易日当天最强的线(与机会账同一口径)昨夜有没有线卡 ·"
        " 夜里写的龙头对收盘那一拍的龙头认对没有(`base_map_coverage`)· 线卡 / 票卡的「怎样算强 / 怎样算坏 / 论点死线」逐条对次日的结算分布"
        "(`card_judgement.settlement`:成立 / 不成立 / 判不出)· 只念读数 · 分母为 0 ⇒ None(不是 0)· 这是夜里研判场 / 庭的尺,不与执行官的混"
    ),
}


# ── 小工具(纯函数) ───────────────────────────────────────────────────


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _ret(base: Any, x: Any) -> float | None:
    """相对 base 的涨跌(百分数)· 任一缺 / base ≤ 0 ⇒ None(与 `desk_selfcheck._ret` 同式)."""
    a, b = _f(base), _f(x)
    if a is None or b is None or a <= 0:
        return None
    return (b / a - 1.0) * 100.0


def _r2(v: float | None) -> float | None:
    return None if v is None else round(v, 2)


def _stats(vals: Iterable[float | None]) -> dict[str, Any]:
    """{n, mean, median}(只算有值的 · 一个都没有 ⇒ n=0 与两个 None · 不是 0)."""
    xs = [v for v in vals if v is not None]
    if not xs:
        return {"n": 0, "mean": None, "median": None}
    return {
        "n": len(xs),
        "mean": round(statistics.fmean(xs), 2),
        "median": round(statistics.median(xs), 2),
    }


def _bj_time(ts: Any) -> time | None:
    return ts.astimezone(_BJ).time() if isinstance(ts, datetime) else None


def _iso(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.astimezone(_BJ).isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    return v


def _window(as_of: date, days_back: int) -> tuple[date, date]:
    """(lo, hi):trade_date ∈ (lo, hi] · days_back 夹到 1 ~ 400."""
    k = max(1, min(int(days_back), 400))
    return as_of - timedelta(days=k), as_of


def _base(kind: str, as_of: date, lo: date | None) -> dict[str, Any]:
    return {
        "kind": kind,
        "basis": KIND_BASIS[kind],
        "as_of": as_of.isoformat(),
        "since_exclusive": lo.isoformat() if lo else None,
    }


# ── 价格(读库 · 同一口径给所有读函数) ─────────────────────────────────

#: 先个股日线、读不到再 ETF 场内日线(ETF 不进 `daily_quotes` · `src/fetch/etf_daily_quotes.py` 头注)
_SQL_CLOSES_STOCK = (
    "SELECT trade_date, close FROM daily_quotes WHERE code = %s AND trade_date >= %s "
    "ORDER BY trade_date LIMIT 6"
)
_SQL_CLOSES_ETF = (
    "SELECT trade_date, close FROM etf_daily_quotes WHERE code = %s AND trade_date >= %s "
    "ORDER BY trade_date LIMIT 6"
)
_SQL_CLOSES: tuple[tuple[str, str], ...] = (
    ("daily_quotes", _SQL_CLOSES_STOCK),
    ("etf_daily_quotes", _SQL_CLOSES_ETF),
)
_SQL_BAR_CLOSE = (
    "SELECT close FROM intraday_bars_daily WHERE code = %s AND trade_date = %s AND granularity = '1min' "
    "AND bar_time <= %s ORDER BY bar_time DESC LIMIT 1"
)
_SQL_BAR_OPEN = (
    "SELECT open FROM intraday_bars_daily WHERE code = %s AND trade_date = %s AND granularity = '1min' "
    "ORDER BY bar_time LIMIT 1"
)
_SQL_LIMITS = "SELECT up_limit, down_limit FROM stk_limit_daily WHERE code = %s AND trade_date = %s"


def day_closes(cur: Any, code: str, d: date) -> dict[str, Any]:
    """d 当日收盘 + 之后第 1 / 第 5 个交易日收盘(该码自己的行情行序 · 停牌日不计)· 个股 `daily_quotes` · ETF `etf_daily_quotes`."""
    for table, sql in _SQL_CLOSES:
        cur.execute(sql, (code, d))
        rows = cur.fetchall()
        if rows:
            after = [r for r in rows if r["trade_date"] > d]
            return {
                "c0": _f(rows[0]["close"]) if rows[0]["trade_date"] == d else None,
                "c1": _f(after[0]["close"]) if len(after) >= 1 else None,
                "c5": _f(after[4]["close"]) if len(after) >= 5 else None,
                "src": table,
            }
    return {"c0": None, "c1": None, "c5": None, "src": None}


def bar_close_at(
    cur: Any, code: str, d: date, hm: time | None, *, open_fallback: bool = False
) -> float | None:
    """1 分钟线 ≤ hm 的最后一根收盘(盘前事件 + open_fallback ⇒ 当日第一根开盘)· 没有分钟线 ⇒ None."""
    if hm is None:
        return None
    cur.execute(_SQL_BAR_CLOSE, (code, d, hm))
    row = cur.fetchone()
    if row and row.get("close") is not None:
        return _f(row["close"])
    if open_fallback:
        cur.execute(_SQL_BAR_OPEN, (code, d))
        row = cur.fetchone()
        if row and row.get("open") is not None:
            return _f(row["open"])
    return None


def _plus_min(hm: time | None, minutes: int) -> time | None:
    if hm is None:
        return None
    return (datetime.combine(date(2000, 1, 3), hm) + timedelta(minutes=minutes)).time()


def _limits(cur: Any, code: str, d: date) -> tuple[float | None, float | None]:
    """(涨停价, 跌停价)· `stk_limit_daily` 没有这一行 ⇒ (None, None)(判不了 ⇒ 不剔)."""
    cur.execute(_SQL_LIMITS, (code, d))
    row = cur.fetchone() or {}
    return _f(row.get("up_limit")), _f(row.get("down_limit"))


def _limit_tol() -> float:
    """在涨停 / 跌停价上的容差(与 `research_call_ledger` 开盘封板判法同一个常量)."""
    from src.fetch.research_call_ledger import OPEN_LIMIT_TOL

    return float(OPEN_LIMIT_TOL)


def _buy_actions() -> list[str]:
    from src.db.desk_act import _BUY_ACTIONS

    return sorted(_BUY_ACTIONS)


# ── ① 账户归因(周会 §2b ①) ──────────────────────────────────────────

_SQL_EQUITY = (
    "SELECT trade_date, equity, capital_flow, detail FROM account_equity_daily "
    "WHERE account_id = %s AND trade_date <= %s AND trade_date >= %s ORDER BY trade_date"
)
_SQL_ORIGIN = (
    "SELECT code, max(origin) AS origin FROM ("
    "SELECT code, origin FROM v_holding_origin WHERE account_id = %(a)s "
    "UNION ALL (SELECT DISTINCT ON (code) code, origin FROM holding_cycles WHERE account_id = %(a)s ORDER BY code, origin)"
    ") u GROUP BY code"
)


def _positions(detail: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in detail or []:
        if isinstance(p, dict) and p.get("code"):
            out.append(
                {"code": str(p["code"]), "shares": _f(p.get("shares")), "price": _f(p.get("price"))}
            )
    return out


_SQL_NAMES_STOCK = "SELECT code, name FROM stocks WHERE code = ANY(%s)"
_SQL_NAMES_ETF = (
    "SELECT DISTINCT ON (fund_code) fund_code, fund_name FROM etf_fund_daily WHERE fund_code = ANY(%s) "
    "ORDER BY fund_code, snapshot_date DESC"
)


def _names(cur: Any, codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    cur.execute(_SQL_NAMES_STOCK, (codes,))
    out = {str(r["code"]): str(r["name"]) for r in cur.fetchall() if r.get("name")}
    rest = [c for c in codes if c not in out]
    if rest:
        cur.execute(_SQL_NAMES_ETF, (rest,))
        out.update({str(r["fund_code"]): str(r["fund_name"]) for r in cur.fetchall()})
    return out


def account_attribution(
    conn: Any, *, as_of: date, days_back: int = DEFAULT_DAYS_BACK, account_id: str = "main"
) -> dict[str, Any]:
    """账户归因:按仓(本周贡献 · 占周初权益 · 最差一天)+ 逐日(权益变化 · 扣出入金收益率 · 持仓贡献 · 交易残差 · 当天拖累最大)."""
    lo, hi = _window(as_of, days_back)
    out = _base("attribution", as_of, lo)
    out["account_id"] = account_id
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_EQUITY, (account_id, hi, lo - timedelta(days=30)))
        eq = [dict(r) for r in cur.fetchall()]
        pairs = [(p, c) for p, c in zip(eq, eq[1:], strict=False) if c["trade_date"] > lo]
        if not pairs:
            return {
                **out,
                "n_days": 0,
                "week_start_equity": None,
                "by_position": None,
                "by_day": None,
                "totals": None,
                "why": (
                    "窗内没有日终权益行(account_equity_daily)或缺窗前一行做基 ⇒ 归因算不了"
                    if not eq
                    else "窗内日终权益不足两行(要前一行持仓做基)⇒ 归因算不了"
                ),
            }
        pos_contrib: dict[str, list[tuple[date, float]]] = defaultdict(list)
        unpriced: list[dict[str, Any]] = []
        by_day: list[dict[str, Any]] = []
        for prev, cur_row in pairs:
            d = cur_row["trade_date"]
            peq, eqv, flow = (
                _f(prev["equity"]),
                _f(cur_row["equity"]),
                _f(cur_row["capital_flow"]) or 0.0,
            )
            held = 0.0
            day_unpriced: list[str] = []
            day_contrib: list[tuple[str, float]] = []
            for p in _positions(prev.get("detail")):
                c0 = day_closes(cur, p["code"], d)["c0"]
                if c0 is None or p["shares"] is None or p["price"] is None:
                    day_unpriced.append(p["code"])
                    unpriced.append(
                        {
                            "trade_date": d.isoformat(),
                            "code": p["code"],
                            "why": "当日收盘读不到(daily_quotes / etf_daily_quotes)"
                            if c0 is None
                            else "前一日持仓行缺股数或记账价",
                        }
                    )
                    continue
                v = p["shares"] * (c0 - p["price"])
                held += v
                day_contrib.append((p["code"], v))
                pos_contrib[p["code"]].append((d, v))
            chg = None if peq is None or eqv is None else eqv - peq
            worst = min(day_contrib, key=lambda x: x[1]) if day_contrib else None
            by_day.append(
                {
                    "trade_date": d.isoformat(),
                    "equity": _r2(eqv),
                    "equity_chg": _r2(chg),
                    "flow": _r2(flow),
                    "ret_pct": _r2((chg - flow) / peq * 100) if chg is not None and peq else None,
                    "held_contrib": round(held, 2),
                    "trade_residual": (
                        round(chg - flow - held, 2)
                        if chg is not None and not day_unpriced
                        else None
                    ),
                    "residual_why": (
                        f"持仓 {'/'.join(day_unpriced)} 当日收盘读不到 ⇒ 残差不算(不把它吞进残差)"
                        if day_unpriced
                        else None
                    ),
                    "worst_position": (
                        {"code": worst[0], "contrib": round(worst[1], 2)} if worst else None
                    ),
                }
            )
        week_start = _f(pairs[0][0]["equity"])
        codes = sorted(pos_contrib)
        names = _names(cur, codes)
    origins: dict[str, str] = {}
    origin_why = None
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur2:
            cur2.execute(_SQL_ORIGIN, {"a": account_id})
            origins = {str(r["code"]): str(r["origin"]) for r in cur2.fetchall() if r.get("origin")}
    except Exception as e:  # noqa: BLE001 · 来源标签只是历史口径一句 · 读不到不毁整张表
        logger.warning(f"weekly_readings · 账户归因来源标签读不到 · {type(e).__name__}: {e!s:.120}")
        origin_why = f"来源标签读不到({type(e).__name__})"
    rows: list[dict[str, Any]] = []
    for c in codes:
        vs = pos_contrib[c]
        tot = sum(v for _, v in vs)
        wd, wv = min(vs, key=lambda x: x[1])
        rows.append(
            {
                "code": c,
                "name": names.get(c),
                "origin": origins.get(c),
                "contrib_yuan": round(tot, 2),
                "pct_of_week_start_equity": _r2(tot / week_start * 100) if week_start else None,
                "worst_day": wd.isoformat(),
                "worst_day_yuan": round(wv, 2),
                "days_n": len(vs),
            }
        )
    rows.sort(key=lambda r: r["contrib_yuan"])
    held_sum = sum(r["contrib_yuan"] for r in rows)
    res = [x["trade_residual"] for x in by_day]
    return {
        **out,
        "n_days": len(by_day),
        "n_positions": len(rows),
        "week_start_equity": _r2(week_start),
        "by_position": rows,
        "by_day": by_day,
        "totals": {
            "held_contrib": round(held_sum, 2),
            "pct_of_week_start_equity": _r2(held_sum / week_start * 100) if week_start else None,
            "trade_residual": round(sum(x for x in res if x is not None), 2)
            if all(x is not None for x in res)
            else None,
            "flow": round(sum(_f(x["flow"]) or 0.0 for x in by_day), 2),
        },
        "unpriced": unpriced,
        "origin_note": origin_why
        or "origin 只在跨 2026-11-12 的周念一句历史口径(之前 owner 自主仓 vs 之后全部系统管 · DEC-332)",
        "why": None,
    }


# ── ② 环境档检验 + ⑤ 冰点修复快通道抬档的日子(周会 §2b ②) ──────────────


_SQL_BENCH = (
    "SELECT trade_date, close FROM benchmark_quotes WHERE code = %s AND trade_date >= %s AND close > 0 "
    "ORDER BY trade_date"
)
_SQL_ENV_SERVE = (
    "SELECT DISTINCT ON (for_trade_date) for_trade_date, as_of_date, machine_gear, quick_gate_close, readings "
    "FROM env_gear_daily WHERE for_trade_date = ANY(%s) ORDER BY for_trade_date, as_of_date DESC"
)
_SQL_PLANS = (
    "SELECT plan_date, COALESCE(gear_effective, gear) AS gear FROM battle_plan_daily "
    "WHERE plan_date <= %s ORDER BY plan_date DESC LIMIT %s"
)
_SQL_PLAN_GEAR = "SELECT plan_date, COALESCE(gear_effective, gear) AS gear FROM battle_plan_daily WHERE plan_date = ANY(%s)"
_SQL_FAST_LANE = (
    "SELECT DISTINCT ON (for_trade_date) for_trade_date, as_of_date, machine_gear, readings FROM env_gear_daily "
    "WHERE readings ? %s AND for_trade_date > %s AND for_trade_date <= %s "
    "ORDER BY for_trade_date, as_of_date DESC"
)


def _bench(cur: Any, lo: date) -> list[tuple[date, float]]:
    cur.execute(_SQL_BENCH, (CSI1000, lo))
    return [(r["trade_date"], float(r["close"])) for r in cur.fetchall()]


def _index_moves(bench: list[tuple[date, float]]) -> dict[date, tuple[float | None, float | None]]:
    """{交易日: (当天涨跌 · 后 3 日涨跌)} · 当天 = 前一行收盘 → 当天收盘;后 3 日 = 当天收盘 → 第 3 行收盘(行情行序)."""
    out: dict[date, tuple[float | None, float | None]] = {}
    for i, (d, c) in enumerate(bench):
        r0 = _ret(bench[i - 1][1], c) if i >= 1 else None
        r3 = _ret(c, bench[i + 3][1]) if i + 3 < len(bench) else None
        out[d] = (r0, r3)
    return out


def _env_rows(cur: Any, days: list[date]) -> tuple[dict[date, dict[str, Any]], dict[date, Any]]:
    """(服务日 → 那一行锚〔快闸 · 快通道 · 慢档〕, 数据日 → 昨停溢价)."""
    from src.analytics.env_gear import K_PREMIUM
    from src.db.env_gear_store import READ_FAST_LANE, READ_SLOW_GEAR

    if not days:
        return {}, {}
    cur.execute(_SQL_ENV_SERVE, (days,))
    serve: dict[date, dict[str, Any]] = {}
    for r in cur.fetchall():
        rd = r.get("readings") or {}
        serve[r["for_trade_date"]] = {
            "as_of_date": r["as_of_date"],
            "machine_gear": r.get("machine_gear"),
            "quick_gate_close": bool(r.get("quick_gate_close")),
            "fast_lane": rd.get(READ_FAST_LANE) if isinstance(rd, dict) else None,
            "slow_gear": rd.get(READ_SLOW_GEAR) if isinstance(rd, dict) else None,
        }
    # 🔴 全盘复盘 12-03 续做一:档位(上面)读当时服务版;那天的昨停溢价是市场事实读数 ⇒ 读最新重算版(B 类读口 · 补数后的数)
    from src.db.env_gear_store import recomputed_latest

    prem: dict[date, Any] = {}
    for d in days:
        env = recomputed_latest(cur.connection, d)
        if env is None:
            continue
        rd = env.get("readings") or {}
        prem[d] = _f(rd.get(K_PREMIUM)) if isinstance(rd, dict) else None
    return serve, prem


def _group_row(
    win: int, grp: str, label: str, xs: list[dict[str, Any]], cols: tuple[str, ...]
) -> dict[str, Any]:
    r0 = [x["r0"] for x in xs if x["r0"] is not None]
    r3 = [x["r3"] for x in xs if x["r3"] is not None]
    pm = [x["prem"] for x in xs if x["prem"] is not None]
    return {
        "win": win,
        "grp": grp,
        "label": label,
        "n": len(xs),
        cols[0]: _r2(statistics.fmean(r0)) if r0 else None,
        "up_share": round(sum(1 for v in r0 if v > 0) / len(r0), 2) if r0 else None,
        cols[1]: _r2(statistics.fmean(r3)) if r3 else None,
        "n3": len(r3),
        cols[2]: _r2(statistics.fmean(pm)) if pm else None,
        "n_prem": len(pm),
    }


_GEAR_COLS = ("csi1000_same_day", "csi1000_next3", "prev_limit_premium")


def gear_check(
    conn: Any, *, as_of: date, windows: tuple[int, ...] = GEAR_CHECK_WINDOWS
) -> dict[str, Any]:
    """环境档检验:近 N 个有作战计划的交易日(有中证1000 当天与前一日收盘的才算)按有效档分组 + 快闸日次日 + 快通道抬档日."""
    from src.analytics.env_gear import GEAR_ORDER, gear_label

    out = _base("gear_check", as_of, None)
    wins = tuple(sorted({max(1, int(w)) for w in windows})) or GEAR_CHECK_WINDOWS
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PLANS, (as_of, max(wins) * 2 + 20))
        plans = [dict(r) for r in cur.fetchall()]
        if not plans:
            return {
                **out,
                "windows": list(wins),
                "plan_days_n": 0,
                "groups": None,
                "why": "没有作战计划日(battle_plan_daily ≤ as_of)",
            }
        bench = _bench(cur, plans[-1]["plan_date"] - timedelta(days=15))
        moves = _index_moves(bench)
        days = [p["plan_date"] for p in plans]
        serve, prem = _env_rows(cur, days)
    xs: list[dict[str, Any]] = []
    for p in plans:  # 已按日期倒序
        d = p["plan_date"]
        mv = moves.get(d)
        if mv is None or mv[0] is None:
            continue  # 当天没有中证1000 收盘或缺前一日(与原现算 SQL 的 inner join 同)
        sv = serve.get(d) or {}
        xs.append(
            {
                "d": d,
                "gear": p.get("gear"),
                "r0": mv[0],
                "r3": mv[1],
                "prem": prem.get(d),
                "ice": bool(sv.get("quick_gate_close")),
                "fast": bool(sv.get("fast_lane")),
            }
        )
    if not xs:
        return {
            **out,
            "windows": list(wins),
            "plan_days_n": len(plans),
            "groups": None,
            "why": f"作战计划日都没有中证1000({CSI1000})当天与前一日收盘(benchmark_quotes)",
        }
    groups: list[dict[str, Any]] = []
    for w in wins:
        sub = xs[:w]
        for g in GEAR_ORDER:
            gx = [x for x in sub if x["gear"] == g]
            if gx:
                groups.append(_group_row(w, g, gear_label(g), gx, _GEAR_COLS))
        other = [x for x in sub if x["gear"] not in GEAR_ORDER]
        if other:
            groups.append(_group_row(w, "unknown", "档位缺", other, _GEAR_COLS))
        groups.append(
            _group_row(w, "ice_next_day", "快闸日次日", [x for x in sub if x["ice"]], _GEAR_COLS)
        )
        groups.append(
            _group_row(
                w,
                "ice_fast_lane",
                "被冰点修复快通道抬档的日子",
                [x for x in sub if x["fast"]],
                _GEAR_COLS,
            )
        )
    absent = _absent_plan_days(conn, xs[-1]["d"], as_of, {p["plan_date"] for p in plans}, moves)
    return {
        **out,
        "windows": list(wins),
        "plan_days_n": len(xs),
        "denominator": "有作战计划行的交易日(battle_plan_daily)· 夜链缺席、只有机器锚的日子在 absent_plan,不进各档的分母",
        "first_day": xs[-1]["d"].isoformat(),
        "last_day": xs[0]["d"].isoformat(),
        "groups": groups,
        "absent_plan": absent,
        "window_note": (
            f"有作战计划且有指数读数的交易日共 {len(xs)} 个 ⇒ 窗长超过它的那几个窗读数相同(不是重复计)"
            if len(xs) < max(wins)
            else None
        ),
        "why": None,
    }


_SQL_TD_SPAN = "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date >= %s AND trade_date <= %s ORDER BY trade_date"


# rule:lookback.append_only
def _absent_plan_days(
    conn: Any,
    lo: date,
    hi: date,
    plan_days: set[date],
    moves: Mapping[date, tuple[float | None, float | None]],
) -> dict[str, Any]:
    """同一段交易日里没有作战计划行的日子(夜链缺席 · 当天只有机器锚)· 按机器锚分组 · 中证1000 当天 / 后 3 日(读失败 ⇒ why).

    🔴 全盘复盘 12-03 C-3(M045):机器锚读**当时服务的那一版**(`env_gear_store.served_gear`),不读 `env_gear_daily` 现表
    (现表历史行被每晚整窗重算覆盖过 · 27 个计划日里 13 天对不上);服务版缺 ⇒ 那一天的锚记 `recomputed` 并另列(不冒充当时)。
    """
    from src.analytics.env_gear import GEAR_ORDER, gear_label
    from src.db.env_gear_store import served_gear

    recomputed: list[str] = []
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_TD_SPAN, (lo, hi))
            days = [r["trade_date"] for r in cur.fetchall() if r["trade_date"] not in plan_days]
        anchor: dict[date, Any] = {}
        for d in days:
            with conn.transaction():
                sg = served_gear(conn, d)
            if sg.get("machine_basis") == "recomputed":
                recomputed.append(d.isoformat())
                anchor[d] = None
            else:
                anchor[d] = sg.get("machine_gear")
    except Exception as e:  # noqa: BLE001 · 这一块读不到不毁环境档检验本体
        logger.warning(
            f"weekly_readings · 环境档检验夜链缺席日读不到 · {type(e).__name__}: {e!s:.120}"
        )
        return {"n": None, "groups": None, "days": [], "why": f"读不到({type(e).__name__})"}
    xs = []
    for d in days:
        mv = moves.get(d) or (None, None)
        xs.append({"d": d, "gear": anchor.get(d), "r0": mv[0], "r3": mv[1], "prem": None})
    groups = []
    for g in (*GEAR_ORDER, None):
        gx = [x for x in xs if x["gear"] == g]
        if gx:
            groups.append(
                _group_row(
                    0,
                    str(g or "unknown"),
                    gear_label(g) if g else "当时服务的机器锚缺(只有重算版 · 不冒充)",
                    gx,
                    _GEAR_COLS,
                )
            )
    return {
        "n": len(xs),
        "days": [x["d"].isoformat() for x in xs],
        "groups": groups,
        "anchor_basis": "served",
        "recomputed_days": recomputed,
        "why": None if xs else "这一段每个交易日都有作战计划行",
    }


def ice_fast_lane_days(
    conn: Any, *, as_of: date, days_back: int = ICE_FAST_LANE_DAYS_BACK
) -> dict[str, Any]:
    """被冰点修复快通道抬档的日子(逐日):服务日 · 慢档 → 机器锚 · 当天有效档 · 中证1000 当天 / 后 3 日 · 当天昨停溢价."""
    from src.analytics.env_gear import gear_label
    from src.db.env_gear_store import READ_FAST_LANE, READ_SLOW_GEAR

    lo, hi = _window(as_of, days_back)
    out = _base("ice_fast_lane", as_of, lo)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_FAST_LANE, (READ_FAST_LANE, lo, hi))
        rows = [dict(r) for r in cur.fetchall()]
        if not rows:
            return {
                **out,
                "n": 0,
                "rows": None,
                "summary": None,
                "why": "窗内没有被冰点修复快通道抬档的日子(env_gear_daily.readings 无「冰点修复快通道」键)",
            }
        days = [r["for_trade_date"] for r in rows]
        moves = _index_moves(_bench(cur, min(days) - timedelta(days=15)))
        _, prem = _env_rows(cur, days)
        cur.execute(_SQL_PLAN_GEAR, (days,))
        eff = {r["plan_date"]: r["gear"] for r in cur.fetchall()}
    detail: list[dict[str, Any]] = []
    raw: list[
        tuple[float | None, float | None, float | None]
    ] = []  # 汇总按未取整的值算(与 gear_check 同数)
    for r in rows:
        d = r["for_trade_date"]
        rd = r.get("readings") or {}
        r0, r3 = moves.get(d, (None, None))
        raw.append((r0, r3, prem.get(d)))
        detail.append(
            {
                "for_trade_date": d.isoformat(),
                "as_of_date": _iso(r["as_of_date"]),
                "slow_gear": rd.get(READ_SLOW_GEAR),
                "machine_gear": r.get("machine_gear"),
                "machine_gear_label": gear_label(r.get("machine_gear")),
                "effective_gear": eff.get(d),
                "note": rd.get(READ_FAST_LANE),
                "csi1000_same_day": _r2(r0),
                "csi1000_next3": _r2(r3),
                "prev_limit_premium": _r2(prem.get(d)),
            }
        )
    return {
        **out,
        "n": len(detail),
        "rows": detail,
        "summary": {
            "csi1000_same_day": _stats(x[0] for x in raw),
            "csi1000_next3": _stats(x[1] for x in raw),
            "prev_limit_premium": _stats(x[2] for x in raw),
        },
        "why": None,
    }


# ── ③ 机器代卖与暂不卖后再交(DEC-334 A-1 / A-3) ───────────────────────

_SQL_AUTO_SELL = """
SELECT a.arrival_id, a.trade_date, a.code, a.leg_kind, a.leg, a.fired_at, a.fired_price, a.status, a.verdict,
       a.facts -> 'auto_sell' AS auto_sell,
       dd.decision_id::text AS did, dd.fill_status, dd.filled_at
  FROM desk_arrival_pending a
  LEFT JOIN desk_directives dd ON dd.arrival_id = a.arrival_id AND dd.task_id = %(task)s
 WHERE a.side = 'sell' AND a.trade_date > %(lo)s AND a.trade_date <= %(hi)s
   AND (a.facts ? 'auto_sell' OR dd.decision_id IS NOT NULL)
 ORDER BY a.trade_date, a.arrival_id
"""
_SQL_SELL_ARRIVALS = """
SELECT a.arrival_id, a.trade_date, a.code, a.leg_kind, a.leg, a.fired_at, a.fired_price, a.status, a.verdict,
       a.verdict_at, a.verdict_reason, a.decision_id::text AS verdict_did,
       a.facts ->> 'rehanded_to' AS rehanded_to, a.facts ->> 'rehand_of' AS rehand_of,
       a.facts ->> 'rehand_stop' AS rehand_stop, a.facts -> 'auto_sell' AS auto_sell,
       (SELECT dd.fill_status FROM desk_directives dd WHERE dd.arrival_id = a.arrival_id AND dd.task_id = %(task)s
         LIMIT 1) AS auto_fill_status,
       (SELECT dd.fill_status FROM desk_directives dd WHERE dd.decision_id = a.decision_id LIMIT 1) AS verdict_fill_status
  FROM desk_arrival_pending a
 WHERE a.side = 'sell' AND a.trade_date > %(lo)s AND a.trade_date <= %(hi)s
   AND (a.facts ? 'rehanded_to' OR a.facts ? 'rehand_of')
 ORDER BY a.arrival_id
"""


def _auto_status(r: Mapping[str, Any]) -> str:
    a = r.get("auto_sell") if isinstance(r.get("auto_sell"), dict) else {}
    return str(r.get("fill_status") or (a or {}).get("status") or "未知")


#: 再交扫描给「已经没有持仓」的行打的停止标记里的那半句(`arrival_router.rehand_held_protects` 写
#: 「HH:MM 没有持仓了 ⇒ 不再交」)—— 另一种停止「不是向下的线 ⇒ 不再交」仍是真留着
REHAND_STOP_NO_HOLDING = "没有持仓"
OUTCOME_HELD = "留"
OUTCOME_SOLD_ELSEWHERE = "已被他路卖出"
OUTCOME_HELD_LIMIT_DOWN = "留 · 跌停卖不出"


def chain_outcome(last: Mapping[str, Any]) -> str:
    """再交链最后一条 ⇒ 卖 / 留 / 已被他路卖出 / 未结(纯函数)."""
    a = last.get("auto_sell") if isinstance(last.get("auto_sell"), dict) else None
    if a:
        st = str(last.get("auto_fill_status") or a.get("status") or "未知")
        return "机器代卖 · 成交" if st == "filled" else f"机器代卖 · {st}"
    v = str(last.get("verdict") or "")
    if v == "sell":
        fs = last.get("verdict_fill_status")
        return "执行官卖" + (f"({fs})" if fs and fs != "filled" else "")
    if v == "hold":
        # 最后一次暂不卖之后这只被别的路卖空(再交扫描标「没有持仓了 ⇒ 不再交」)⇒ 不是「留」,不算留对没留对
        if REHAND_STOP_NO_HOLDING in str(last.get("rehand_stop") or ""):
            return OUTCOME_SOLD_ELSEWHERE
        return OUTCOME_HELD
    if str(last.get("status") or "") in ("awaiting_ai", "watching"):
        return "未结"
    return f"其它({last.get('status')} / {v or '无裁定'})"


def build_chains(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """顺 `rehanded_to` 把再交行串成链(纯函数 · 根 = 有 rehanded_to 而无 rehand_of 的行 · 防环)."""
    by_id = {int(r["arrival_id"]): r for r in rows}
    chains: list[list[dict[str, Any]]] = []
    for r in rows:
        if not r.get("rehanded_to") or r.get("rehand_of"):
            continue
        chain = [r]
        seen = {int(r["arrival_id"])}
        nxt = r.get("rehanded_to")
        while nxt is not None and str(nxt).lstrip("-").isdigit():
            n = by_id.get(int(nxt))
            if n is None or int(n["arrival_id"]) in seen:
                break
            chain.append(n)
            seen.add(int(n["arrival_id"]))
            nxt = n.get("rehanded_to")
        chains.append(chain)
    return chains


def auto_sell_readings(
    conn: Any, *, as_of: date, days_back: int = DEFAULT_DAYS_BACK
) -> dict[str, Any]:
    """机器代卖(按腿类 / 状态 · 成交的对之后 30 分钟与当日收盘)+ 暂不卖后再交(链 · 最后卖还是留 · 留下的之后)."""
    lo, hi = _window(as_of, days_back)
    out = _base("auto_sell", as_of, lo)
    from src.db.fill_facts import fill_facts, price_of

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_AUTO_SELL, {"task": UNRULED_SELL_TASK, "lo": lo, "hi": hi})
        rows = [dict(r) for r in cur.fetchall()]
        # 成交价一律经成交正口(W8 第 2 组 · `src/db/fill_facts.py`)· 指令账那一列只是它的镜像
        facts = fill_facts(conn, [r["did"] for r in rows if r.get("did")])
        for r in rows:
            if r.get("did"):
                r["fill_price"] = price_of(facts, r["did"])
        sells: list[dict[str, Any]] = []
        for r in rows:
            st = _auto_status(r)
            item: dict[str, Any] = {
                "trade_date": r["trade_date"].isoformat(),
                "code": r["code"],
                "arrival_id": r["arrival_id"],
                "leg_kind": r.get("leg_kind"),
                "leg": r.get("leg"),
                "fired_at": _iso(r.get("fired_at")),
                "fired_price": _f(r.get("fired_price")),
                "status": st,
                "fill_price": _f(r.get("fill_price")),
                "filled_at": _iso(r.get("filled_at")),
                "r30": None,
                "rc": None,
            }
            if st == "filled" and r.get("fill_price") is not None:
                hm = _bj_time(r.get("filled_at"))
                p30 = bar_close_at(cur, r["code"], r["trade_date"], _plus_min(hm, 30))
                item["r30"] = _r2(_ret(r["fill_price"], p30))
                fw = after_returns(conn, r["code"], r["trade_date"], r["fill_price"])
                item["rc"] = _r2(fw["rc"])
                item["gaps"] = fw["gaps"]
            sells.append(item)
        cur.execute(_SQL_SELL_ARRIVALS, {"task": UNRULED_SELL_TASK, "lo": lo, "hi": hi})
        arr = [dict(r) for r in cur.fetchall()]
        chains = build_chains(arr)
        chain_rows: list[dict[str, Any]] = []
        for ch in chains:
            last = ch[-1]
            oc = chain_outcome(last)
            row: dict[str, Any] = {
                "trade_date": ch[0]["trade_date"].isoformat(),
                "code": ch[0]["code"],
                "root_arrival_id": ch[0]["arrival_id"],
                "last_arrival_id": last["arrival_id"],
                "rehands_n": len(ch) - 1,
                "outcome": oc,
                "base_price": None,
                "base_kind": None,
                "rc": None,
                "t1": None,
                "t5": None,
            }
            if oc == OUTCOME_HELD:
                d = last["trade_date"]
                p0 = bar_close_at(cur, last["code"], d, _bj_time(last.get("verdict_at")))
                kind = "暂不卖那一分钟"
                if p0 is None:
                    p0, kind = _f(last.get("fired_price")), "到价价(该票无分钟线)"
                row.update(base_price=p0, base_kind=kind)
                _, down = _limits(cur, last["code"], d)
                if p0 is not None and down is not None and p0 <= down + _limit_tol():
                    # 暂不卖那一刻封在跌停价 = 本来就卖不出 ⇒ 单列,不算「留对了」(同买入侧封涨停买不进单列的道理)
                    row["outcome"] = OUTCOME_HELD_LIMIT_DOWN
                else:
                    fw = after_returns(conn, last["code"], d, p0)
                    row.update(
                        rc=_r2(fw["rc"]),
                        t1=_r2(fw["t1"]),
                        t5=_r2(fw["t5"]),
                        gaps=fw["gaps"],
                    )
            chain_rows.append(row)
    filled = [x for x in sells if x["status"] == "filled"]
    by_leg: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "filled_n": 0})
    by_status: dict[str, int] = defaultdict(int)
    for x in sells:
        k = str(x["leg_kind"] or "未知")
        by_leg[k]["n"] += 1
        by_leg[k]["filled_n"] += x["status"] == "filled"
        by_status[x["status"]] += 1
    outcomes: dict[str, int] = defaultdict(int)
    for c in chain_rows:
        outcomes[c["outcome"]] += 1
    held = [c for c in chain_rows if c["outcome"] == OUTCOME_HELD]
    unsellable_n = sum(1 for c in chain_rows if c["outcome"] == OUTCOME_HELD_LIMIT_DOWN)
    return {
        **out,
        "n": len(sells),
        "auto_sell": (
            {
                "n": len(sells),
                "by_leg_kind": dict(by_leg),
                "by_status": dict(by_status),
                "filled": {
                    "n": len(filled),
                    "r30": _stats(x["r30"] for x in filled),
                    "rc": _stats(x["rc"] for x in filled),
                },
                "rows": sells[:ROWS_CAP],
                "why": None,
            }
            if sells
            else {
                "n": 0,
                "by_leg_kind": None,
                "by_status": None,
                "filled": None,
                "rows": [],
                "why": "窗内没有机器代卖(到价行无 facts.auto_sell · 无 desk_unruled_auto_sell 指令)· 直接成交期 2026-11-12 起",
            }
        ),
        "rehand": (
            {
                "chains_n": len(chain_rows),
                "rehands_n": sum(c["rehands_n"] for c in chain_rows),
                "outcomes": dict(outcomes),
                "held": {
                    "n": len(held),
                    "rc": _stats(c["rc"] for c in held),
                    "t1": _stats(c["t1"] for c in held),
                    "t5": _stats(c["t5"] for c in held),
                    "unsellable_n": unsellable_n,
                },
                "rows": chain_rows[:ROWS_CAP],
                "why": None,
            }
            if chain_rows
            else {
                "chains_n": 0,
                "rehands_n": 0,
                "outcomes": None,
                "held": None,
                "rows": [],
                "why": "窗内没有暂不卖后再交(卖出到价行无 facts.rehanded_to)",
            }
        ),
        "units": {
            "r30|rc": "相对实际成交价 · 百分数 · + = 卖后涨(卖早了)",
            "held.rc|t1|t5": "相对最后一次暂不卖那一分钟的价 · 百分数 · + = 留对了",
            "held.unsellable_n": "最后一次暂不卖那一刻封在跌停价(本来就卖不出)的链 · 结局记「留 · 跌停卖不出」· 不进 held 的 n 与均值",
            "outcomes": "「已被他路卖出」= 最后一次暂不卖之后这只被别的路卖空(再交扫描标没有持仓)· 不进 held",
        },
        "why": None if sells or chain_rows else "窗内没有机器代卖,也没有暂不卖后再交",
    }


# ── ⑥ 宽线 ETF 腿结果 ─────────────────────────────────────────────────


def _grp(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "n": len(rows),
        "rc": _stats(x["rc"] for x in rows),
        "t1": _stats(x["t1"] for x in rows),
        "t5": _stats(x["t5"] for x in rows),
    }


_SQL_ETF_LINE = """
SELECT dd.trade_date, dd.code, dd.decision_id::text AS did, dd.filled_at, dd.price_trace -> 'etf_line' AS etf_line
  FROM desk_directives dd
 WHERE dd.price_trace ? 'etf_line' AND dd.fill_status = 'filled' AND dd.action = ANY(%(buy)s)
   AND dd.trade_date > %(lo)s AND dd.trade_date <= %(hi)s
 ORDER BY dd.trade_date, dd.filled_at
"""


def etf_line_legs(conn: Any, *, as_of: date, days_back: int = DEFAULT_DAYS_BACK) -> dict[str, Any]:
    """宽线 ETF 腿:已成交的买入按实际成交价对当日 / 次日 / 持有窗(只经前向收益助手 · ETF 读场内日线、未复权 · 缺的格空 + gaps)."""
    lo, hi = _window(as_of, days_back)
    out = _base("etf_line", as_of, lo)
    from src.db.fill_facts import fill_facts, price_of

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_ETF_LINE, {"buy": _buy_actions(), "lo": lo, "hi": hi})
        raw = [dict(r) for r in cur.fetchall()]
        facts = fill_facts(conn, [r["did"] for r in raw])
        rows: list[dict[str, Any]] = []
        for r in raw:
            px = price_of(facts, r["did"])
            fw = after_returns(conn, r["code"], r["trade_date"], px)
            rows.append(
                {
                    "trade_date": r["trade_date"].isoformat(),
                    "code": r["code"],
                    "fill_price": _f(px),
                    "filled_at": _iso(r.get("filled_at")),
                    "etf_line": r.get("etf_line"),
                    "rc": _r2(fw["rc"]),
                    "t1": _r2(fw["t1"]),
                    "t5": _r2(fw["t5"]),
                    "o1_buyable": fw["o1_buyable"],
                    "gaps": fw["gaps"],
                }
            )
    if not rows:
        return {
            **out,
            "n": 0,
            "rc": None,
            "t1": None,
            "t5": None,
            "rows": [],
            "why": "窗内没有已成交的宽线 ETF 腿(desk_directives price_trace ? 'etf_line' ∧ fill_status='filled')",
        }
    return {**out, **_grp(rows), "rows": rows[:ROWS_CAP], "why": None}


# ── ⑦ 底图覆盖率(W8 · 夜里结算的读数 · 替掉「簇上桌 × 庭裁」) ─────────────────────

_SQL_SETTLEMENT = (
    "SELECT service_date, kind, object_key, by_task, settlement FROM card_judgement "
    "WHERE service_date > %s AND service_date <= %s ORDER BY service_date, kind, object_key"
)
_SQL_TRADING_DAYS = "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date > %s AND trade_date <= %s ORDER BY trade_date"


def settlement_counts(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """纯函数:判断栏行 ⇒ 结算分布 {线卡 / 票卡: {strong_if / weak_if / dead_line: {met, not_met, unknown}}} · 没结算的行另计."""
    out: dict[str, dict[str, dict[str, int]]] = {}
    unsettled = 0
    for r in rows:
        st = r.get("settlement")
        if not isinstance(st, Mapping) or not st:
            unsettled += 1
            continue
        kind = str(r.get("kind") or "?")
        for name in ("strong_if", "weak_if", "dead_line"):
            for e in st.get(name) or []:
                res = (
                    str((e or {}).get("result") or "unknown")
                    if isinstance(e, Mapping)
                    else "unknown"
                )
                cell = out.setdefault(kind, {}).setdefault(
                    name, {"met": 0, "not_met": 0, "unknown": 0}
                )
                cell[res if res in cell else "unknown"] += 1
    return {"by_kind": out, "unsettled_n": unsettled}


def base_map_readings(
    conn: Any, *, as_of: date, days_back: int = DEFAULT_DAYS_BACK
) -> dict[str, Any]:
    """底图覆盖率:逐交易日「最强的线昨夜有没有线卡 · 龙头认对没有」+ 窗内判断栏逐条结算分布."""
    from src.fetch.night_settlement import base_map_coverage

    lo, hi = _window(as_of, days_back)
    out = _base("base_map", as_of, lo)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_TRADING_DAYS, (lo, hi))
        days = [r["trade_date"] for r in cur.fetchall()]
        cur.execute(_SQL_SETTLEMENT, (lo, hi))
        cards = [dict(r) for r in cur.fetchall()]
    by_day: list[dict[str, Any]] = []
    for d in days:
        try:
            with conn.transaction():
                bm = base_map_coverage(conn, d, datetime.combine(d, time(23, 59), tzinfo=_BJ))
        except Exception as e:  # noqa: BLE001 · 一天读失败只少那一天(W2 的最强线读口缺 / 线表缺)
            by_day.append(
                {"trade_date": d.isoformat(), "why": f"读失败 {type(e).__name__}: {e!s:.80}"}
            )
            continue
        by_day.append(
            {
                "trade_date": d.isoformat(),
                "n_strongest": bm["n_strongest"],
                "n_covered": bm["n_covered"],
                "n_role_judged": bm["n_role_judged"],
                "n_role_hit": bm["n_role_hit"],
                "why": None if bm["n_strongest"] else "这一天线表没有常规拍 / 没有最强的线",
            }
        )
    ok = [x for x in by_day if x.get("n_strongest") is not None]
    ns = sum(int(x["n_strongest"]) for x in ok)
    nc = sum(int(x["n_covered"]) for x in ok)
    nj = sum(int(x["n_role_judged"]) for x in ok)
    nh = sum(int(x["n_role_hit"]) for x in ok)
    sc = settlement_counts(cards)
    sc["cards_n"] = len(cards)
    return {
        **out,
        "n": len(days),
        "by_day": by_day,
        "coverage": {"strongest_n": ns, "covered_n": nc, "rate": round(nc / ns, 4) if ns else None},
        "leader_hit": {"judged_n": nj, "hit_n": nh, "rate": round(nh / nj, 4) if nj else None},
        "settlement": sc,
        "units": {
            "rate": "占比小数 · 分母为 0 ⇒ None(不是 0)",
            "settlement": "{线卡 line / 票卡 stock: {strong_if / weak_if / dead_line: {met 成立 · not_met 不成立 · unknown 判不出}}}",
        },
        "why": None if days else "窗内没有交易日(trade_calendar)",
    }


# ── ⑨ 入场类别各自结果(W8 · 换尺日起的执行官买入成交) ─────────────────────────────


def entry_class_readings(
    conn: Any, *, as_of: date, days_back: int = DEFAULT_DAYS_BACK
) -> dict[str, Any]:
    """入场类别 · 三种入口 × 前一日是否涨停(只念读数)· 判法与自评页同一个函数(`desk_selfcheck.entry_point_stats`)."""
    from src.db.fill_facts import SCORE_RULER_SINCE
    from src.fetch.desk_selfcheck import entry_point_stats, fetch_entry_rows

    lo, hi = _window(as_of, days_back)
    out = _base("entry_classes", as_of, lo)
    rows = fetch_entry_rows(conn, lo + timedelta(days=1), hi)
    st = entry_point_stats(rows)
    return {
        **out,
        "since": SCORE_RULER_SINCE.isoformat(),
        "n": len(rows),
        **st,
        "note": UNCHARGED_NOTE,
        "why": None
        if rows
        else f"窗内没有买入成交({SCORE_RULER_SINCE} 起 · 停产的清单 / 梯队类不进)",
    }


# ── ⑩ 读数用没用账(W3 表 `reading_usage_ledger`) ─────────────────────────────

_SQL_USAGE = (
    "SELECT reading_key, sum(n_support) AS n_support, sum(n_against) AS n_against, sum(n_mismatch) AS n_mismatch, "
    "sum(n_gap) AS n_gap, sum(COALESCE((detail ->> 'n_cited')::int, 0)) AS n_cited, count(*) AS days_n "
    "FROM reading_usage_ledger WHERE trade_date > %s AND trade_date <= %s GROUP BY reading_key ORDER BY reading_key"
)


def reading_usage_readings(
    conn: Any, *, as_of: date, days_back: int = DEFAULT_DAYS_BACK, weeks: int = READING_UNUSED_WEEKS
) -> dict[str, Any]:
    """读数用没用账:窗内每键四种计数 · 近 `weeks` 周没人引的读数(账里一行都没有 ⇒ 还没有记录 · 不列全字典)."""
    from src.fetch.reading_usage import unused_readings

    lo, hi = _window(as_of, days_back)
    out = _base("reading_usage", as_of, lo)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_USAGE, (lo, hi))
        rows = [
            {
                k: (int(v) if isinstance(v, (int, float)) and k != "reading_key" else v)
                for k, v in dict(r).items()
            }
            for r in cur.fetchall()
        ]
        cur.execute(
            "SELECT count(*) AS n, min(trade_date) AS first_day FROM reading_usage_ledger WHERE trade_date <= %s",
            (hi,),
        )
        meta = dict(cur.fetchone() or {})
    if not int(meta.get("n") or 0):
        return {
            **out,
            "n": 0,
            "keys": [],
            "unused": None,
            "why": "读数用没用账还没有记录(reading_usage_ledger 一行都没有 · 作业交易日 18:15)⇒ 不列「没人引」(不是全都没人用)",
        }
    return {
        **out,
        "n": len(rows),
        "keys": rows[:ROWS_CAP],
        "unused": unused_readings(conn, hi, weeks),
        "unused_weeks": weeks,
        "ledger_since": _iso(meta.get("first_day")),
        "units": {
            "n_*": "次数(整数)",
            "unused": "近 N 周没人引的读数键(死件候选 · 只提议 · 铁律 53)",
        },
        "why": None,
    }


# ── ⑧ 机会账(W3 表 · W8 第 4 / 6 组读方 · 「漏」的新尺)─────────────────────────────────

#: 执行官那一栏四格的中文(与 `opportunity_ledger.OUTCOMES` 同序 · 测试钉相等)
OPP_OUTCOME_CN: dict[str, str] = {
    "bought": "买了",
    "passed": "判断不买(放过 · 带读数)",
    "blocked": "底线拦",
    "unseen": "没看见",
    # 🔴 全盘复盘 12-03 C-2(M121):那一场执行官不在场 ⇒ 无人值守(不记「没看见」· 不归因成叫醒面没盖住)
    "unattended": "无人值守",
}
#: 四条朴素基线的中文(与 `opportunity_ledger.BASELINES` 同序)
OPP_BASELINE_CN: dict[str, str] = {
    "tail_two": "尾盘等权买线内还开着的前两只",
    "tail_etf": "尾盘买线 ETF",
    "leader_reseal": "龙头首次回封买",
    "none": "不做(= 0)",
}
#: 机会账收益格(表里是小数)⇒ 读口格(百分数)
OPP_RET_COLS: dict[str, str] = {
    "ret_to_close": "rc",
    "ret_to_o1": "o1",
    "ret_to_c1": "t1",
    "ret_to_c3": "t3",
}
_SQL_OPP_ROWS = (
    "SELECT trade_date, line_key, code, moment, line_rank, role, moment_price, ret_to_close, ret_to_o1, ret_to_c1, "
    "ret_to_c3, o1_buyable, desk_outcome, desk_ref, entry_class, source_class, "
    "to_jsonb(opportunity_ledger_daily) -> 'line_pass_n' AS line_pass_n FROM opportunity_ledger_daily "
    "WHERE trade_date >= %s AND trade_date <= %s ORDER BY trade_date, line_key, code, moment"
)
_SQL_OPP_BASE = (
    "SELECT trade_date, line_key, baseline, codes, ret_to_close, ret_to_o1, ret_to_c1, ret_to_c3, applicable, note "
    "FROM opportunity_baseline_daily WHERE trade_date >= %s AND trade_date <= %s ORDER BY trade_date, line_key, baseline"
)


def _pct100(v: Any) -> float | None:
    f = _f(v)
    return None if f is None else f * 100.0


def _ret_cells(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {k: _stats(_pct100(r.get(c)) for r in rows) for c, k in OPP_RET_COLS.items()}


def by_source_class(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """机会账七类各自(纯函数):去重的(日, 票)几只 · 执行官四格各几只(一只票一天一个答案 · 买了 > 被拦 > 放过 > 没看见)."""
    order = ("bought", "blocked", "passed", "unseen", "unattended")
    out: dict[str, Any] = {}
    by: dict[str, dict[tuple[Any, Any], set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in rows:
        by[str(r.get("source_class") or "core_pool")][(r.get("trade_date"), r.get("code"))].add(
            str(r.get("desk_outcome") or "unseen")
        )
    for cls, stocks in sorted(by.items()):
        cnt = dict.fromkeys(order, 0)
        for outs in stocks.values():
            cnt[next((o for o in order if o in outs), "unseen")] += 1
        out[cls] = {"stocks_n": len(stocks), **{f"{k}_n": v for k, v in cnt.items()}}
    return out


def opportunity_summary(
    rows: Iterable[Mapping[str, Any]], bases: Iterable[Mapping[str, Any]]
) -> dict[str, Any]:
    """纯函数:机会账行 + 基线行 ⇒ 四格各几次 · 各格之后表现(百分数 · 只算买得到的那几刻 · `none` 行不算收益)· 四条基线并排.

    `stocks_n` = 去重的(日, 票)· `moments_n` = 买得到的时刻行(一只票一天至多三类)· `none_n` = 全天买不到的票;
    底线拦再按拦它的底线键数(`desk_ref.floor_keys`)。空 ⇒ 每格 n=0、读数 None(不是 0)。
    """
    rs_all = [dict(r) for r in rows]
    # 🔴 DEC-341 派工单 E2:机会账从迁移 0351 起名单七类(`source_class`)⇒ 四格与之后表现只数第 ① 类(当天最强的对象 × 前排 ·
    #    旧口径同一个数)· 七类各几只另列 `by_class`(按行数混着数会把实际买入 / 板块前列那几类重复数进来)
    rs = [r for r in rs_all if str(r.get("source_class") or "core_pool") == "core_pool"]
    bs = [dict(b) for b in bases]
    cells: dict[str, Any] = {}
    for oc, cn in OPP_OUTCOME_CN.items():
        sub = (
            [
                r
                for r in rs_all
                if r.get("desk_outcome") == oc
                and str(r.get("source_class") or "core_pool") in ("core_pool", "bought")
            ]
            if oc == "bought"
            else [r for r in rs if r.get("desk_outcome") == oc]
        )
        if oc == "bought":  # 同一只票两类都有行 ⇒ 收益只取实际买入那一行(成交价)
            own = {
                (r.get("trade_date"), r.get("code"))
                for r in sub
                if r.get("source_class") == "bought"
            }
            sub = [
                r
                for r in sub
                if r.get("source_class") == "bought"
                or (r.get("trade_date"), r.get("code")) not in own
            ]
        buyable = [r for r in sub if r.get("moment") != "none"]
        floor_keys: dict[str, int] = defaultdict(int)
        if oc == "blocked":
            seen: set[tuple[Any, Any]] = set()
            for r in sub:
                k = (r.get("trade_date"), r.get("code"))
                if k in seen:
                    continue
                seen.add(k)
                ref = r.get("desk_ref") if isinstance(r.get("desk_ref"), Mapping) else {}
                for fk in (ref or {}).get("floor_keys") or ["(没有底线键)"]:
                    floor_keys[str(fk)] += 1
        cells[oc] = {
            "label": cn,
            "stocks_n": len({(r.get("trade_date"), r.get("code")) for r in sub}),
            "moments_n": len(buyable),
            "none_n": len(
                {(r.get("trade_date"), r.get("code")) for r in sub if r.get("moment") == "none"}
            ),
            **_ret_cells(buyable),
            **({"floor_keys": dict(floor_keys)} if oc == "blocked" else {}),
        }
    baselines: dict[str, Any] = {}
    for b, cn in OPP_BASELINE_CN.items():
        sub = [x for x in bs if x.get("baseline") == b]
        app = [x for x in sub if x.get("applicable")]
        baselines[b] = {
            "label": cn,
            "lines_n": len(sub),
            "applicable_n": len(app),
            **_ret_cells(app),
        }
    return {
        "days": sorted(
            {str(r.get("trade_date")) for r in rs} | {str(b.get("trade_date")) for b in bs}
        ),
        "lines_n": len({(r.get("trade_date"), r.get("line_key")) for r in rs}),
        "rows_n": len(rs),
        "cells": cells,
        # 🔴 全盘复盘 12-03 续做二:线级放过(那一行没点任何票)按线计 · 不算到成员头上(不进上面四格)
        "line_passed": {
            "lines_n": len(
                {
                    (r.get("trade_date"), r.get("line_key"))
                    for r in rs_all
                    if int(_f(r.get("line_pass_n")) or 0) > 0
                }
            ),
            "passes_n": sum(
                int(_f(v) or 0)
                for v in {
                    (r.get("trade_date"), r.get("line_key")): r.get("line_pass_n") for r in rs_all
                }.values()
            ),
        },
        "by_class": by_source_class(rs_all),
        "baselines": baselines,
        "note": UNCHARGED_NOTE,
    }


def load_opportunity(
    conn: Any, lo: date, hi: date
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """机会账两张表 trade_date ∈ [lo, hi] 的行(只读)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_OPP_ROWS, (lo, hi))
        rows = [dict(r) for r in cur.fetchall()]
        cur.execute(_SQL_OPP_BASE, (lo, hi))
        bases = [dict(r) for r in cur.fetchall()]
    return rows, bases


def opportunity_readings(
    conn: Any, *, as_of: date, days_back: int = DEFAULT_DAYS_BACK
) -> dict[str, Any]:
    """机会账周汇总:整窗四格 + 四条基线 + 逐日一行(空账 ⇒ 每段如实写空 · 不报错)."""
    lo, hi = _window(as_of, days_back)
    out = _base("opportunity", as_of, lo)
    rows, bases = load_opportunity(conn, lo + timedelta(days=1), hi)
    if not rows and not bases:
        return {
            **out,
            "n": 0,
            "week": None,
            "by_day": [],
            "note": UNCHARGED_NOTE,
            "why": "窗内机会账还没有行(opportunity_ledger_daily · 收盘后 15:10 才建 · 上线头几天是空的)",
        }
    days = sorted({r["trade_date"] for r in rows} | {b["trade_date"] for b in bases})
    by_day = []
    for d in days:
        s = opportunity_summary(
            [r for r in rows if r["trade_date"] == d], [b for b in bases if b["trade_date"] == d]
        )
        by_day.append(
            {
                "trade_date": d.isoformat(),
                "lines_n": s["lines_n"],
                **{f"{k}_stocks_n": v["stocks_n"] for k, v in s["cells"].items()},
            }
        )
    return {
        **out,
        "n": len(rows),
        "week": opportunity_summary(rows, bases),
        "by_day": by_day,
        "note": UNCHARGED_NOTE,
        "why": None,
    }


# ── 分派(MCP 读口用) ──────────────────────────────────────────────────

KINDS: tuple[str, ...] = tuple(KIND_BASIS)


def read_weekly(
    conn: Any, kind: str, *, as_of: date, days_back: int | None = None
) -> dict[str, Any]:
    """按 kind 读一张表 · kind 不认识 ⇒ ValueError(调用方转成工具错误)."""
    if kind == "attribution":
        return account_attribution(conn, as_of=as_of, days_back=days_back or DEFAULT_DAYS_BACK)
    if kind == "gear_check":
        return gear_check(conn, as_of=as_of)
    if kind == "auto_sell":
        return auto_sell_readings(conn, as_of=as_of, days_back=days_back or DEFAULT_DAYS_BACK)
    if kind == "ice_fast_lane":
        return ice_fast_lane_days(conn, as_of=as_of, days_back=days_back or ICE_FAST_LANE_DAYS_BACK)
    if kind == "etf_line":
        return etf_line_legs(conn, as_of=as_of, days_back=days_back or DEFAULT_DAYS_BACK)
    if kind == "opportunity":
        return opportunity_readings(conn, as_of=as_of, days_back=days_back or DEFAULT_DAYS_BACK)
    if kind == "entry_classes":
        return entry_class_readings(conn, as_of=as_of, days_back=days_back or DEFAULT_DAYS_BACK)
    if kind == "reading_usage":
        return reading_usage_readings(conn, as_of=as_of, days_back=days_back or DEFAULT_DAYS_BACK)
    if kind == "base_map":
        return base_map_readings(conn, as_of=as_of, days_back=days_back or DEFAULT_DAYS_BACK)
    raise ValueError(f"kind 须 ∈ {' / '.join(KINDS)} · 收到 {kind!r}")


__all__ = [
    "CSI1000",
    "GEAR_CHECK_WINDOWS",
    "KINDS",
    "KIND_BASIS",
    "account_attribution",
    "auto_sell_readings",
    "bar_close_at",
    "base_map_readings",
    "build_chains",
    "chain_outcome",
    "day_closes",
    "entry_class_readings",
    "etf_line_legs",
    "gear_check",
    "ice_fast_lane_days",
    "load_opportunity",
    "opportunity_readings",
    "opportunity_summary",
    "read_weekly",
    "reading_usage_readings",
    "settlement_counts",
]
