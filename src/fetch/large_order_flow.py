"""主动买卖差(内外盘)全天序列 · 5 分钟槽(原名「DEC-026 大单」· DEC-283 第二档 G10 · 2026-10-12 · 迁移 0296)· 0-LLM · **读数不是开关**

🔴 **它不是大单**(用户2026-10-30 拍板改名 · 表名 / 字段名不动 · 规则 `reading.active_diff_not_big_order` · rule:reading.active_diff_not_big_order):
3 秒档额 ≥50 万对活跃票几乎档档过线 ⇒ 现查 10-28(n=512)占成交额中位 75%、与 iFinD 主力净额符号一致 56%,量的是全盘主动买卖差。
**主力方向**读现成三家(`ifind_individual_capital_flow_daily` · `moneyflow_l2_daily` · `capital_flow_dc_daily`),不拿它当主力。

## 2026-11-06 换源后它管什么(用户11-06(略)「就这样」· 审计 `AUDIT-2026-11-06-data-fetch-inventory.md` §3.2 / C1)

唯一决策读方 = 就绪包「昨主动买卖差(内外盘)」一格(`readiness_packs_job.money_t1_cell` · 读口 `t1_active_diff`),两半分开取:
- **全天那一半**读 tushare 已在取的内外盘 `tdx_stock_daily`(19:40 `bak_daily` 全市场 · 零新增取数):
  (外盘 − 内盘)手 × 100 × 均价 `avg_price`(元/股 · 现查 @2026-11-06:`vol_lots × 100 × avg_price ÷ amount_wan` = 0.9998~1.0001 · 含北交所 · 不含 ETF)。
  同日对照 11-03 / 04 / 05:秩相关 0.76 / 0.80 / 0.63 · 方向一致 82% / 83% / 77% · 量级比中位 0.94 / 0.89 / 0.98(差的是本表 50 万档线截掉的部分)。
- **尾盘 30 分那一半**仍读本表(14:30 起的槽):取数面 = 盯盘面(`large_orders_job.print_universe` = 持仓 ∪ 活的卖出腿 ∪ 持仓剧本 ∪ `watch_surface` 的面 · 2026-11-09 起 · 面取不到只取前三样 · W5j 起原退路的两路已随 DEC-338 退役),
  iFinD 3 秒快照 · iFinD 断(行情池烧穿)⇒ 腾讯 3 秒窗自动兜底(行标 `tx_tick_emergency` · 北交所无应急源如实缺)。
  T 日 16:30 不知道 T+1 作战计划 ⇒ T+1 开盘前补跑(08:30 / 09:05 `fetch_large_orders_preopen*`)补 T+1 要印而 T 日没取的票(源只给最近一个交易日 ⇒ 开盘前还能取 T)。

## 为什么要落

16:30 `fetch_large_orders_eod`(`large_orders_job.py` · 2026-11-06 前宇宙 = 持仓 ∪ 候选池 ~600 只 · 之后见上)每天对每只票拉一遍 iFinD
`snap_shot` 3 秒档,按 DEC-026 线筛出大单档,此前**只落汇总**(`intraday_analysis(task_id='fetch_large_orders_eod')`
的 `per_stock` 全天买 / 卖 / 中性额与档数),档序列丢掉。而 iFinD 只对**最近一个交易日**给主动买卖分类
(`IfindAdapter.fetch_large_orders` 边界 ①:历史日 buyVolume / sellVolume 全空)⇒ **当日不存就永久丢**。
本模块复用 job 已经取到的行按 5 分钟槽聚合落 `large_order_flow_5m`,**不新增一次取数**。

## 口径(DEC-026 · 单一真相 = `config/hot_money_thresholds.yaml` + `IfindAdapter.fetch_large_orders`)

- **一行大单 = 一个 L1 3 秒快照档**,该档成交额 ≥ `single_order_amount`(50 万元)∨ 成交量 ≥ `single_order_shares`
  (N 股)—— 取数端已筛;本模块按同一谓词 `is_dec026_large` **再核一遍**,不满足的行不进槽(只计数 `dropped_non_dec026`)
- `side` = 该档主动买量 vs 主动卖量取大者(相等 / 都为 0 ⇒ neutral)· **整档金额归 side**(与 16:30 汇总
  `_aggregate_by_side` 同一归法 ⇒ 两边能逐票对账)
- `buy_shares` / `sell_shares` = 该槽大单档的主动买 / 主动卖股数**精确拆分**(不按 side 归类)—— 与上一条是两套读数,
  并存不互换:活跃票多数档两侧都有成交,按 side 归类会把卖方那部分也算成「买」
- **槽** = 档时刻向下取整到 5 分钟(档时刻 = 3 秒快照时刻 = 该档成交窗口的右端)· 09:25 槽 = 开盘集合竞价撮合 ·
  15:00 槽 = 收盘集合竞价 · 没有大单档的槽不落行
- 🔴 **三套口径,不互相校验**:本表(主动买卖差 · DEC-026 50 万线 · 按档)· S0 盘中主动大单 `s0.lb / ls`(iFinD 固定分档 ·
  实时累计 · `intraday_s0.FIELD_DOC`)· 问财 `dde大单净额`(主力 = 特大 + 大 · 按单笔金额分档 · 读数表 `big_net_*`)

## 对账(能为假)

每只写入的票:Σ槽 `buy_amt` / `sell_amt` / `neutral_amt` ≡ 同日汇总行 `per_stock[].buy_amount / sell_amount /
neutral_amount`(同一批行 · 浮点舍入内)。不等 ⇒ 取数端筛线与本模块谓词漂了(`dropped_non_dec026 > 0`)。

## 写法

整票整日替换(同一事务:删掉该票该日本轮没有的槽 + `INSERT … ON CONFLICT DO UPDATE`)⇒ 重跑幂等;
某票有一行时刻解析不了 ⇒ **该票整票不写**(部分写会让对账断,如实记 `skipped`);
写失败只进返回值与汇总行 `analysis_layer.flow_5m`,**不拖垮 16:30 汇总**(`write_flow_5m_safe` 不抛)。

## 读方

- MCP `query_individual_capital_flow(stock_code, large_order_5m_days=N)`(`attach_flow_5m`):最近 N 个交易日每日行带
  `large_order_5m`(槽序列 + 全天合计 + 尾盘 14:30 起大单额占比 `tail_share`);缺 ⇒ `large_order_5m=None` +
  `large_order_5m_missing` 原因(`MISSING_REASONS`);资金流日表没有行而本表有的日子另回 `large_order_5m_only=true` 行
- 读法(怎么读 / 和什么一起读 / 不能拿它干什么)住技能簇 `microstructure-comprehensive`(skill-27 大单段)

## 🔴 红线 8

只落读数:不产判断、不武装、不推卡、不进任何乘数。DEC-026 Hook 63 的复合阈值(尾盘集中度 50% 等)**不在这里判**。
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Iterable, Mapping
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

TABLE = "large_order_flow_5m"
#: 汇总行的 task_id(缺位原因从它的 `stock_codes` / `per_stock` / `failed` 读)
EOD_TASK_ID = "fetch_large_orders_eod"
#: 开盘前补跑的汇总行(date = 被补的那个交易日 · 与 16:30 那行合并读 · `merge_summaries`)
PREOPEN_TASK_ID = "fetch_large_orders_preopen"
SUMMARY_TASK_IDS: tuple[str, ...] = (EOD_TASK_ID, PREOPEN_TASK_ID)
SLOT_MINUTES = 5
#: 尾盘段起点(DEC-026「14:30-15:00 大单成交集中度」的时段 · 只印占比读数,不判阈值)
TAIL_FROM = _dt.time(14, 30)
#: 读口一次最多带几个交易日的槽序列(一日 ≤ 50 槽)
MAX_READ_DAYS = 10

#: 槽格列名(写口行 dict 键 · 读口 `columns`)
SLOT_COLUMNS: tuple[str, ...] = (
    "slot",
    "buy_amt",
    "sell_amt",
    "neutral_amt",
    "buy_n",
    "sell_n",
    "neutral_n",
    "buy_shares",
    "sell_shares",
)

#: 读口缺位原因(`large_order_5m_missing`)· 「没有行」有五种成因,处置各不相同 —— 不许混成一个「无数据」
MISSING_REASONS: dict[str, str] = {
    "zero_large_orders": "16:30 取到了,当日没有一档过 DEC-026 线(真零 · 不是缺数)",
    "not_in_universe": "不在当日取数面(2026-11-09 起 = 盯盘面 · 持仓 ∪ armed 腿 ∪ 作战计划 ∪ watch_surface 的面 · 16:30 与次日开盘前补跑都没取)⇒ 没取",
    "fetch_failed": "在取数面里但取数失败(汇总行 failed 逐只写了原因 · 烧穿日北交所 = 腾讯不覆盖)",
    "not_written": "汇总说有大单档而本表没有行(0296 上线前的日子 / 当晚写本表失败 · 看汇总行 flow_5m)",
    "no_eod_run": "当日没有 16:30 / 开盘前补跑汇总行(job 没跑 / 非交易日)",
}


# ══ 纯函数 ═════════════════════════════════════════════════════════════════


def _num(v: Any) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if f == f else 0.0


def is_dec026_large(row: Mapping[str, Any], min_amount: float, min_shares: float) -> bool:
    """DEC-026 大单谓词(纯函数 · 与 `IfindAdapter.fetch_large_orders` 同式:额 ≥ 线 ∨ 量 ≥ 线 · 含等号)."""
    return _num(row.get("amount")) >= float(min_amount) or _num(row.get("shares")) >= float(
        min_shares
    )


def slot_of(ts: Any, trade_date: _dt.date) -> _dt.time | None:
    """档时刻 `YYYY-MM-DD HH:MM:SS` → 5 分钟槽起点(纯函数)· 解析不了 / 日期 ≠ trade_date ⇒ None."""
    try:
        t = _dt.datetime.strptime(str(ts or "")[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    if t.date() != trade_date:
        return None
    return _dt.time(t.hour, t.minute - t.minute % SLOT_MINUTES)


def _empty_slot() -> dict[str, Any]:
    return {
        "buy_amt": 0.0,
        "sell_amt": 0.0,
        "neutral_amt": 0.0,
        "buy_n": 0,
        "sell_n": 0,
        "neutral_n": 0,
        "buy_shares": 0,
        "sell_shares": 0,
    }


def aggregate_5m(
    rows: Iterable[Mapping[str, Any]],
    trade_date: _dt.date,
    *,
    min_amount: float,
    min_shares: float,
) -> dict[str, Any]:
    """一只票当日大单档行(`LargeOrderRow`)→ `{slots: {time: 槽格}, dropped_non_dec026: n, bad_time: n}`(纯函数).

    `bad_time > 0` ⇒ 调用方整票不写(部分写会让「Σ槽 = 汇总」对账断)。
    """
    slots: dict[_dt.time, dict[str, Any]] = {}
    dropped = 0
    bad = 0
    for r in rows:
        if not is_dec026_large(r, min_amount, min_shares):
            dropped += 1
            continue
        s = slot_of(r.get("datetime"), trade_date)
        if s is None:
            bad += 1
            continue
        cell = slots.setdefault(s, _empty_slot())
        side = str(r.get("side") or "")
        side = side if side in ("buy", "sell") else "neutral"
        cell[f"{side}_amt"] += _num(r.get("amount"))
        cell[f"{side}_n"] += 1
        cell["buy_shares"] += int(round(_num(r.get("buy_shares"))))
        cell["sell_shares"] += int(round(_num(r.get("sell_shares"))))
    return {"slots": slots, "dropped_non_dec026": dropped, "bad_time": bad}


def day_totals(slots: dict[_dt.time, dict[str, Any]]) -> dict[str, float]:
    """槽 → 全天三额合计(纯函数 · 对账用:应等于汇总行 per_stock 三额)."""
    return {
        k: round(sum(_num(c.get(k)) for c in slots.values()), 2)
        for k in ("buy_amt", "sell_amt", "neutral_amt")
    }


def parity_ok(
    slots: dict[_dt.time, dict[str, Any]], summary: Mapping[str, Any], tol: float = 0.5
) -> bool:
    """Σ槽三额 ≡ 汇总 `per_stock` 三额(纯函数 · 浮点舍入内 · 单位元)."""
    t = day_totals(slots)
    return all(
        abs(t[a] - _num(summary.get(b))) <= tol
        for a, b in (
            ("buy_amt", "buy_amount"),
            ("sell_amt", "sell_amount"),
            ("neutral_amt", "neutral_amount"),
        )
    )


def pack_day(cells: list[dict[str, Any]], *, min_amount: Any, min_shares: Any) -> dict[str, Any]:
    """一票一日的落库行(按槽升序)→ 读口格(纯函数)· 尾盘占比 = 14:30 起大单额 ÷ 全天大单额(全天 0 ⇒ None)."""
    rows = sorted(cells, key=lambda c: str(c.get("slot_start")))
    out_slots: list[list[Any]] = []
    tot = dict.fromkeys(("buy_amt", "sell_amt", "neutral_amt"), 0.0)
    n = 0
    tail_amt = 0.0
    vendors: list[str] = []
    for c in rows:
        v = str(c.get("source_vendor") or "")
        if v and v not in vendors:
            vendors.append(v)
        st = c.get("slot_start")
        hhmm = st.strftime("%H:%M") if isinstance(st, _dt.time) else str(st)[:5]
        amts = [_num(c.get(k)) for k in ("buy_amt", "sell_amt", "neutral_amt")]
        cnts = [int(_num(c.get(k))) for k in ("buy_n", "sell_n", "neutral_n")]
        out_slots.append(
            [
                hhmm,
                *(round(a, 2) for a in amts),
                *cnts,
                int(_num(c.get("buy_shares"))),
                int(_num(c.get("sell_shares"))),
            ]
        )
        for k, a in zip(("buy_amt", "sell_amt", "neutral_amt"), amts, strict=True):
            tot[k] += a
        n += sum(cnts)
        if hhmm >= TAIL_FROM.strftime("%H:%M"):
            tail_amt += sum(amts)
    total = sum(tot.values())
    return {
        "columns": list(SLOT_COLUMNS),
        "slots": out_slots,
        "day": {
            **{k: round(v, 2) for k, v in tot.items()},
            "net_amt": round(tot["buy_amt"] - tot["sell_amt"], 2),
            "n": n,
            "tail_share": round(tail_amt / total, 4) if total > 0 else None,
        },
        "dec026": {"min_amount": _num(min_amount), "min_shares": _num(min_shares)},
        # 供数源(2026-11-06 审计 B3:烧穿日腾讯顶上的日子 = tx_tick_emergency · 旧行一律写 ifind,11-06 那天的 ifind 实为腾讯)
        "source": "+".join(vendors) or None,
        "unit": "额 元 · 股数 股 · n 档(3 秒快照窗口)",
    }


def merge_summaries(rows: Iterable[Mapping[str, Any]]) -> dict[_dt.date, dict[str, Any]]:
    """同一数据日的 16:30 汇总行 + 开盘前补跑行 → 一份(纯函数 · 按 `created_at` 升序给,后来的覆盖先来的同票).

    行键:`date` · `stock_codes`(取数面)· `per_stock`(取到的票)· `failed`(`{码: 原因}`)·
    `universe_source` / `surface_notes`(这一班取数面是不是盯盘面全量 · `large_orders_job.print_universe` · 集成评审 2026-11-10)。
    合并:取数面取并集;某票后一班取到了 ⇒ 从 failed 里去掉;哪一班面变窄 ⇒ `universe_notes` 记一句(读方印在「不在取数面」后面)。
    """
    out: dict[_dt.date, dict[str, Any]] = {}
    for r in rows:
        d = _as_date(r.get("date"))
        if d is None:
            continue
        m = out.setdefault(
            d, {"stock_codes": [], "per_stock": [], "failed": {}, "universe_notes": []}
        )
        note = universe_narrow_note(r.get("universe_source"), r.get("surface_notes"))
        if note and note not in m["universe_notes"]:
            m["universe_notes"].append(note)
        seen = set(m["stock_codes"])
        m["stock_codes"] += [str(c) for c in (r.get("stock_codes") or []) if str(c) not in seen]
        per = {str(p.get("code")): p for p in m["per_stock"] if isinstance(p, dict)}
        for p in r.get("per_stock") or []:
            if isinstance(p, dict):
                per[str(p.get("code"))] = p
                m["failed"].pop(str(p.get("code")), None)
        m["per_stock"] = list(per.values())
        for c, why in dict(r.get("failed") or {}).items():
            if str(c) not in per:
                m["failed"][str(c)] = str(why)
    return out


def universe_narrow_note(source: Any, notes: Any) -> str | None:
    """一班汇总行的取数面窄没窄(纯函数):盯盘面取不到(`fallback_sql`)⇒「当班盯盘面取不到 ⇒ 退回基础宇宙」· 面缺来源 ⇒「当班盯盘面缺 N 类来源」· 全量 ⇒ None."""
    if str(source or "") == "fallback_sql":
        return "当班盯盘面取不到 ⇒ 退回基础宇宙(持仓 ∪ 活的卖出腿 ∪ 持仓剧本)"
    ns = [str(n) for n in (notes or []) if n]
    if ns:
        return f"当班盯盘面缺 {len(ns)} 类来源"
    return None


def prev_trading_day_of(d: _dt.date) -> _dt.date:
    """`d` 之前最近一个交易日(日历读不到 ⇒ 加载一次再试 ⇒ 仍不行退「前一个工作日」· 节假日后首日会错一天 · 只读口用)."""
    try:
        from src.calendar.trade_calendar import load_calendar_into_memory, prev_trading_day

        try:
            return prev_trading_day(d)
        except Exception:  # noqa: BLE001 · 手动入口 / 读口进程里日历可能没加载
            load_calendar_into_memory([d.year, d.year - 1])
            return prev_trading_day(d)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"large_order_flow · 交易日历读不到 ⇒ 按前一个工作日 · {type(e).__name__}: {e!s:.80}"
        )
        x = d - _dt.timedelta(days=1)
        while x.weekday() >= 5:
            x -= _dt.timedelta(days=1)
        return x


def missing_reason(code: str, summary_row: dict[str, Any] | None) -> str:
    """本表某日某票没有行 → 原因(纯函数 · 读汇总行的 `stock_codes` 与 `per_stock`)."""
    if not summary_row:
        return "no_eod_run"
    per = {
        str(p.get("code")): p for p in (summary_row.get("per_stock") or []) if isinstance(p, dict)
    }
    if code in per:
        return "zero_large_orders" if int(_num(per[code].get("count"))) == 0 else "not_written"
    universe = {str(c) for c in (summary_row.get("stock_codes") or [])}
    return "fetch_failed" if code in universe else "not_in_universe"


# ══ 写口 ═══════════════════════════════════════════════════════════════════

_SQL_DEL_STALE = f"""
DELETE FROM {TABLE}
WHERE trade_date = %(d)s AND code = %(c)s AND slot_start <> ALL(%(slots)s::time[])
"""
_SQL_UPSERT = f"""
INSERT INTO {TABLE}
    (trade_date, code, slot_start, buy_amt, sell_amt, neutral_amt, buy_n, sell_n, neutral_n,
     buy_shares, sell_shares, min_amount, min_shares, source_vendor)
VALUES (%(d)s, %(c)s, %(slot)s, %(buy_amt)s, %(sell_amt)s, %(neutral_amt)s, %(buy_n)s, %(sell_n)s,
        %(neutral_n)s, %(buy_shares)s, %(sell_shares)s, %(min_amount)s, %(min_shares)s, %(vendor)s)
ON CONFLICT (trade_date, code, slot_start) DO UPDATE SET
    buy_amt = EXCLUDED.buy_amt, sell_amt = EXCLUDED.sell_amt, neutral_amt = EXCLUDED.neutral_amt,
    buy_n = EXCLUDED.buy_n, sell_n = EXCLUDED.sell_n, neutral_n = EXCLUDED.neutral_n,
    buy_shares = EXCLUDED.buy_shares, sell_shares = EXCLUDED.sell_shares,
    min_amount = EXCLUDED.min_amount, min_shares = EXCLUDED.min_shares,
    source_vendor = EXCLUDED.source_vendor, created_at = now()
"""


def write_flow_5m(
    conn: Any,
    trade_date: _dt.date,
    per_code: dict[str, dict[_dt.time, dict[str, Any]]],
    *,
    min_amount: int,
    min_shares: int,
    vendor: str = "ifind",
    vendor_by_code: Mapping[str, str] | None = None,
) -> dict[str, int]:
    """整票整日替换(一个事务)· `per_code` 里的票 = 本轮取数成功且时刻可解析的票(空槽 dict = 当日真零 ⇒ 删光旧行).

    `source_vendor` 逐票照 `vendor_by_code`(实际供数源 · 烧穿日 = `tx_tick_emergency`)· 没给的票用 `vendor`(审计 B3 · 2026-11-06:
    11-06 腾讯来的 28,687 行全被标成 ifind)。
    """
    n_rows = 0
    with conn.transaction(), conn.cursor() as cur:
        for code in sorted(per_code):
            slots = per_code[code]
            cur.execute(_SQL_DEL_STALE, {"d": trade_date, "c": code, "slots": sorted(slots)})
            params = [
                {
                    "d": trade_date,
                    "c": code,
                    "slot": s,
                    **{k: (round(v, 2) if k.endswith("_amt") else v) for k, v in cell.items()},
                    "min_amount": int(min_amount),
                    "min_shares": int(min_shares),
                    "vendor": (vendor_by_code or {}).get(code) or vendor,
                }
                for s, cell in sorted(slots.items())
            ]
            if params:
                cur.executemany(_SQL_UPSERT, params)
                n_rows += len(params)
    return {"codes": len(per_code), "rows": n_rows}


def write_flow_5m_safe(
    trade_date: _dt.date,
    per_code: dict[str, dict[_dt.time, dict[str, Any]]],
    *,
    min_amount: int,
    min_shares: int,
    vendor_by_code: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """16:30 / 开盘前补跑用:自开连接写 · **任何失败只进返回值**(不拖垮汇总 · 不抛)."""
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            return write_flow_5m(
                conn,
                trade_date,
                per_code,
                min_amount=min_amount,
                min_shares=min_shares,
                vendor_by_code=vendor_by_code,
            )
    except Exception as e:  # noqa: BLE001 · 本表写失败不许拖垮原汇总
        logger.error(f"large_order_flow_5m · 写失败(汇总照写)· {type(e).__name__}: {e!s:.160}")
        return {"codes": 0, "rows": 0, "error": f"{type(e).__name__}: {e!s:.160}"}


# ══ 读口 ═══════════════════════════════════════════════════════════════════

_SQL_RECENT_DATES = f"""
SELECT DISTINCT trade_date FROM {TABLE} WHERE code = %(c)s ORDER BY trade_date DESC LIMIT %(n)s
"""
_SQL_READ = f"""
SELECT trade_date, slot_start, buy_amt, sell_amt, neutral_amt, buy_n, sell_n, neutral_n,
       buy_shares, sell_shares, min_amount, min_shares, source_vendor
FROM {TABLE} WHERE code = %(c)s AND trade_date = ANY(%(ds)s::date[])
ORDER BY trade_date, slot_start
"""
_SQL_EOD_ROWS = """
SELECT date, stock_codes, analysis_layer->'per_stock' AS per_stock, analysis_layer->'failed' AS failed,
       analysis_layer->>'universe_source' AS universe_source, analysis_layer->'surface_notes' AS surface_notes
FROM intraday_analysis
WHERE task_id = ANY(%(ts)s::text[]) AND date = ANY(%(ds)s::date[])
ORDER BY date, created_at
"""


def _as_date(v: Any) -> _dt.date | None:
    if isinstance(v, _dt.datetime):
        return v.date()
    if isinstance(v, _dt.date):
        return v
    try:
        return _dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def attach_flow_5m(
    conn: Any, code: str, rows: list[dict[str, Any]], n_days: int
) -> list[dict[str, Any]]:
    """读口(MCP `query_individual_capital_flow`)· 最近 `n_days` 个交易日的日行加 `large_order_5m`.

    目标日 = (资金流日行的日子 ∪ 本表该票的日子)取最近 `n_days` 个;日行没有而本表有的日子另回
    `large_order_5m_only=true` 行(16:30 已写 · 19:30 资金流日表还没写的那段时间 / 北交所没有分档资金流)。
    不改入参(返新 list · trade_date DESC)· 任何失败 ⇒ 目标日行 `large_order_5m=None` + `large_order_5m_missing`(不抛)。
    """
    n = max(1, min(int(n_days), MAX_READ_DAYS))
    out = [dict(r) for r in rows]
    by_day: dict[_dt.date, dict[str, Any]] = {}
    for r in out:
        d = _as_date(r.get("trade_date"))
        if d is not None:
            by_day.setdefault(d, r)
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_RECENT_DATES, {"c": code, "n": n})
            flow_days = {r["trade_date"] for r in cur.fetchall()}
            targets = sorted(set(by_day) | flow_days, reverse=True)[:n]
            cur.execute(_SQL_READ, {"c": code, "ds": targets})
            cells: dict[_dt.date, list[dict[str, Any]]] = {}
            for r in cur.fetchall():
                cells.setdefault(r["trade_date"], []).append(dict(r))
            missing_days = [d for d in targets if d not in cells]
            eod: dict[_dt.date, dict[str, Any]] = {}
            if missing_days:
                cur.execute(_SQL_EOD_ROWS, {"ts": list(SUMMARY_TASK_IDS), "ds": missing_days})
                eod = merge_summaries(dict(r) for r in cur.fetchall())
    except Exception as e:  # noqa: BLE001 · 缺位说出来,不静默、不拖垮日行
        why = f"read_failed:{type(e).__name__}"
        for d in sorted(by_day, reverse=True)[:n]:
            by_day[d]["large_order_5m"] = None
            by_day[d]["large_order_5m_missing"] = why
        return out
    for d in targets:
        day_cells = cells.get(d)
        payload = (
            pack_day(
                day_cells,
                min_amount=day_cells[0].get("min_amount"),
                min_shares=day_cells[0].get("min_shares"),
            )
            if day_cells
            else None
        )
        row = by_day.get(d)
        if row is None:
            if payload is None:
                continue
            row = {"code": code, "trade_date": d.isoformat(), "large_order_5m_only": True}
            out.append(row)
        row["large_order_5m"] = payload
        if payload is None:
            row["large_order_5m_missing"] = missing_reason(code, eod.get(d))
    out.sort(key=lambda r: str(r.get("trade_date") or ""), reverse=True)
    return out


# ══ 读口 · 就绪包「昨主动买卖差(内外盘)」两半(2026-11-06 换源)══════════════════

#: 两半的来源标签(印进格里 · 读的人一眼看出哪一半是谁供的)
FULL_DAY_SOURCE = "tushare 内外盘"
TAIL_SOURCE_LABELS: dict[str, str] = {
    "ifind": "iFinD 3 秒档",
    "tx_tick_emergency": "腾讯 3 秒窗 · 应急",
    # #1148(2026-11-09):开盘前补跑对 iFinD 上一交易日方向全空 / 返 0 行的非北交所票退腾讯(`large_orders_job.wants_tx_fallback`)
    "tx_tick_preopen": "腾讯 3 秒窗 · 开盘前补",
}
#: 尾盘缺位原因 → 格里那句人话(`missing_reason` 五因 + 读失败)
TAIL_MISSING_TEXT: dict[str, str] = {
    "not_in_universe": "不在昨日取数面",
    "fetch_failed": "取数失败",
    "not_written": "写表失败",
    "no_eod_run": "16:30 没跑",
}

_SQL_TDX_DAY = """
SELECT outer_vol_lots, inner_vol_lots, avg_price FROM tdx_stock_daily WHERE code = %(c)s AND trade_date = %(d)s
"""
_SQL_FLOW_DAY = f"""
SELECT slot_start, buy_amt, sell_amt, source_vendor FROM {TABLE}
WHERE code = %(c)s AND trade_date = %(d)s ORDER BY slot_start
"""


def full_day_active_diff(outer_lots: Any, inner_lots: Any, avg_price: Any) -> float | None:
    """全天主动买卖差(元)=(外盘 − 内盘)手 × 100 × 均价(纯函数)· 任一缺 ⇒ None(不写 0)."""
    try:
        o, i, a = float(outer_lots), float(inner_lots), float(avg_price)
    except (TypeError, ValueError):
        return None
    if a != a or o != o or i != i or a <= 0:
        return None
    return (o - i) * 100.0 * a


def tail_from_slots(slots: Iterable[Mapping[str, Any]]) -> tuple[float, list[str]]:
    """本表某票某日的槽 → (14:30 起 Σ(买额 − 卖额) 元, 供数源列表)(纯函数)."""
    tail = 0.0
    vendors: list[str] = []
    cut = TAIL_FROM.strftime("%H:%M")
    for r in slots:
        st = r.get("slot_start")
        hhmm = st.strftime("%H:%M") if isinstance(st, _dt.time) else str(st or "")[:5]
        v = str(r.get("source_vendor") or "")
        if v and v not in vendors:
            vendors.append(v)
        if hhmm >= cut:
            tail += _num(r.get("buy_amt")) - _num(r.get("sell_amt"))
    return tail, vendors


def t1_active_diff(conn: Any, code: str, d: _dt.date) -> dict[str, Any]:
    """就绪包要印的「昨(= `d` 之前最近一个交易日)主动买卖差(内外盘)」两半 · 读口 · **不抛**(读失败如实写进缺位原因).

    返 `{day, full, full_src, full_missing, tail, tail_src, tail_missing}`(额 = 元 · 缺 ⇒ None + 一句原因)。
    两半**同一天**:各自缺各自说,不拿更早的一天顶(旧读法按「这只票本表最近一天」取,票掉出取数面后会把几天前的数当昨天印)。
    """
    day = prev_trading_day_of(d)
    out: dict[str, Any] = {
        "day": day,
        "full": None,
        "full_src": FULL_DAY_SOURCE,
        "full_missing": None,
        "tail": None,
        "tail_src": None,
        "tail_missing": None,
    }
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_TDX_DAY, {"c": code, "d": day})
            row = cur.fetchone()
            if row is None:
                out["full_missing"] = (
                    f"{FULL_DAY_SOURCE} @{day:%m-%d} 无此票 · 不含 ETF 或 19:40 未落"
                )
            else:
                out["full"] = full_day_active_diff(
                    row.get("outer_vol_lots"), row.get("inner_vol_lots"), row.get("avg_price")
                )
                if out["full"] is None:
                    out["full_missing"] = f"{FULL_DAY_SOURCE} @{day:%m-%d} 外盘 / 内盘 / 均价缺"
            cur.execute(_SQL_FLOW_DAY, {"c": code, "d": day})
            slots = [dict(r) for r in cur.fetchall()]
            if slots:
                tail, vendors = tail_from_slots(slots)
                out["tail"] = tail
                out["tail_src"] = " + ".join(TAIL_SOURCE_LABELS.get(v, v) for v in vendors) or None
            else:
                cur.execute(_SQL_EOD_ROWS, {"ts": list(SUMMARY_TASK_IDS), "ds": [day]})
                summ = merge_summaries(dict(r) for r in cur.fetchall()).get(day)
                why = missing_reason(code, summ)
                if why == "zero_large_orders":
                    out["tail"] = 0.0  # 取到了 · 当日一档都没过线 = 真零
                    per = {str(p.get("code")): p for p in (summ or {}).get("per_stock") or []}
                    v = str((per.get(code) or {}).get("vendor") or "")
                    out["tail_src"] = TAIL_SOURCE_LABELS.get(v, v) or None
                else:
                    txt = TAIL_MISSING_TEXT.get(why, why)
                    detail = (
                        ((summ or {}).get("failed") or {}).get(code)
                        if why == "fetch_failed"
                        else None
                    )
                    if why == "not_in_universe" and (summ or {}).get("universe_notes"):
                        # 集成评审:不在取数面的票,当班面若变窄(退回 SQL / 缺来源)要看得见
                        detail = " / ".join((summ or {}).get("universe_notes") or [])
                    out["tail_missing"] = f"{txt}{' · ' + str(detail)[:60] if detail else ''}"
    except Exception as e:  # noqa: BLE001 · 读口不抛:缺位说出来
        why = f"读失败 {type(e).__name__}"
        if out["full"] is None and out["full_missing"] is None:
            out["full_missing"] = why
        if out["tail"] is None and out["tail_missing"] is None:
            out["tail_missing"] = why
    return out


__all__ = [
    "EOD_TASK_ID",
    "FULL_DAY_SOURCE",
    "PREOPEN_TASK_ID",
    "SUMMARY_TASK_IDS",
    "TAIL_SOURCE_LABELS",
    "MAX_READ_DAYS",
    "MISSING_REASONS",
    "SLOT_COLUMNS",
    "TABLE",
    "TAIL_FROM",
    "aggregate_5m",
    "attach_flow_5m",
    "day_totals",
    "full_day_active_diff",
    "is_dec026_large",
    "merge_summaries",
    "missing_reason",
    "prev_trading_day_of",
    "pack_day",
    "parity_ok",
    "slot_of",
    "t1_active_diff",
    "tail_from_slots",
    "write_flow_5m",
    "write_flow_5m_safe",
]
