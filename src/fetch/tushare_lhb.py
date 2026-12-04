"""tushare 龙虎榜单写方 · `lhb_list` / `lhb_inst` / `actions`(2026-11-06用户拍板换源 · 取代 DEC-230 D4 问财单写)

⚠️ 2026-11-06用户拍板((略)):龙虎榜由 tushare `top_list` / `top_inst` 单写,
iFinD 问财那一路停掉 —— 现查 11-02 ~ 11-04 每晚 19:00 两次问财实扣行情池 490 ~ 670 万点(台账按「免费」记 · 审计
`docs/audits/AUDIT-2026-11-06-data-fetch-inventory.md` §3.1 ② / §3.4)。重大变更需用户当场拍板 · DEC 档案由总控补写。

## 写什么(19:00 一次 + 21:05 同源复取)

| 表 | 本模块写法 |
|---|---|
| `lhb_list`(个股上榜事实) | `top_list` 全市场一次调用 · 同票的**单日榜**原因合并成一行(见下)· 窗口累计榜各自一行 |
| `lhb_inst`(营业部席位明细) | `top_inst` 全市场一次调用(11-06 实测 790 行一次返全)· `side` 0 / 1 → `buy` / `sell` · 原因跟着 `lhb_list` 合并 |
| `actions`(席位 × 票 × 日净额 · 游资库) | 从本次写入的 `lhb_inst` 行派生(`lhb_writer.seats_from_inst_rows` · 与 `scripts/rebuild_actions_from_lhb_inst.py` 同一份)· **只用单日榜** |

历史行(2026-06-05 ~ 2026-11-06)是问财写的(`source_vendor='ifind'`),不回写、不改;同一天只有一家(整日替换)。

## 口径(2026-11-06 用 11-05 / 11-06 两天 tushare 试调 × 本库问财同日行逐只对过)

- **上榜原因文本按 tushare 原文**(「日涨幅偏离值达到7%的前5只证券」;问财是「日涨幅偏离值达7%的证券」)。
  🔴 **tushare 一个原因一行,问财把同一只票的几个单日原因并成一行**(「日换手率达20%的证券;日涨幅偏离值达7%的证券」):
  同票同日的单日榜席位只有一份(交易所只公布一张买卖前 5),tushare 却按原因各给一份一模一样的(11-06 002086 两个单日原因
  ⇒ `top_list` 两行同额 · `top_inst` 20 行 = 同一组 10 席 × 2)。原样落库会让「同日相加」「按行数席位」的读方
  (证据包 `_SQL_LHB_AGG` 末日净额求和 · 周期读数游资 / 机构席位数)全部翻倍 ⇒ **单日榜按 (买额, 卖额, 净额) 相同合并成一行,
  原因用「;」拼接(排序后 · 两次写入结果相同)**,与问财时代的行粒度一致。窗口累计榜(原因含「累计」· 三日 / 严重异常期间)
  金额与席位都不同,各自一行不合并。合并后 11-05 / 11-06 两天上榜只数、席位行数与问财同日行逐只相等(问财多出的只有转债 / B 股:不收)。
- 只收 A 股码(`lhb_writer._is_a_share_code` · 沪深京 · 转债 `12xxxx` / 沪 B `900xxx` 不收 —— 问财本来也不给)。
- `lhb_inst.dept_type`(问财「营业部类型」)**tushare 不给,新行一律 NULL**;席位身份按两家游资派系表的派系名判
  (`lhb_pg.seat_identity` · 2026-11-06 起新旧行同一判法,读方不再看 `dept_type`)。「机构专用」「沪股通专用 / 深股通专用」
  在 tushare 里就是营业部名原文。
- **行情五列**(close / pct_change / turnover_rate / amount / float_values)先取本库同日行(`daily_quotes` +
  `daily_basic_daily.circ_mv_yi` · 2026-09-18 拍板(略)不变);本库那一列缺 ⇒ 用 tushare 同日值
  (tushare 给的是那一天的值,不是问财那种查询日假值),**唯独窗口累计榜的 `amount` 不回退** —— tushare 那一格是区间累计成交
  (11-06 002086 三日榜 54.95 亿 vs 当日 25.76 亿 · 10-30 002724 严重异常期 126 亿 vs 18 亿),`lhb_list.amount` 恒为当日成交。
- **两个占比**:单日榜 = 净额(或龙虎榜成交)÷ 上面那个当日 `amount` × 100(与 tushare 定义逐位一致);
  **窗口累计榜直接取 tushare 的 `net_rate` / `amount_rate`**(分母是区间成交 · 2026-10-30 起的口径:本地分子窗口、分母一天会高估约 2 倍,
  窗口两天 / 三天都有、本地推算只对 81% ⇒ 不推算)。原 20:20 `fix_window_rates` 修补随之退役(主写方自己就写对)。
- `actions` 只用单日榜(三日榜金额是窗口累计,混进「席位 × 日」净额就是重复计);同席位买卖两榜去重不相加;
  「机构专用」同名多家按金额编号各一行(用户2026-10-30)。

## 时刻与同源复取

- 19:00 `fetch_eod_lhb`:tushare 实测 11-06 18:26 已出(79 行)、18:53 再调同样 79 行 ⇒ 19:00 首写。
- 21:05 `fetch_eod_lhb_recheck`:**同源再取一次、整日幂等重写**,并把它与 19:00 那次写进库的「上榜只数 · 席位行数 · 净额合计 ·
  净额对不上的票」差记下来(日志 + `tushare_backup_daily` 的 `lhb_recheck` 行 → 18:20 运维日报 W4 段)——「19:00 是否已发全」
  每天自动有读数,不靠换源头三天人工对照。

## 失败语义

tushare 调用失败 / 当日 0 行 ⇒ 任务结果带 `error`(registry 软失败告警 + 19:47 `evening_backfill` 重跑 · 次晨 06:30
`morning_backfill` 按 `actions` 判缺再补);**没有备用源**(问财那一路已停,不作回退)。个股有上榜而席位 0 行(或反过来)⇒ 不写
(整日替换会把另一张表清空)。
"""

from __future__ import annotations

import datetime as _dt
import json
from collections import defaultdict
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.lhb_pg import THREE_DAY_REASON_PATTERN, is_three_day_reason
from src.db.lhb_writer import _is_a_share_code, seats_from_inst_rows
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

VENDOR = "tushare"
#: 同票多个单日原因合并时的分隔符(与问财时代的历史行同一写法)
REASON_SEP = ";"
#: 同源复取:净额差在这以内算一致(元 · 两次都是 tushare 同一字段 · 只挡浮点尾数)
RECHECK_NET_TOL = 1.0


def _num(v: Any) -> float | None:
    if v is None or v == "" or v == "--":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _code(v: Any) -> str:
    raw = str(v or "").split(".")[0].strip()
    return raw if len(raw) == 6 and raw.isdigit() else ""


#: 行情五列(按本库同日行取 · 见模块头)
QUOTE_COLUMNS: tuple[str, ...] = ("close", "pct_change", "turnover_rate", "amount", "float_values")

#: 本库当日行情 · `pct_change` 用前一交易日 close 算 · 流通市值 = `circ_mv_yi` × 1e8
SQL_LOCAL_QUOTES = """
SELECT q.code, q.close, q.amount,
       -- 换手率:`daily_quotes.turnover_rate` 2026-06 前后大量为空(37k/431k 行有值),基础池 `daily_basic_daily` 才是它的家 ⇒ 先基础池后收盘表
       COALESCE(b.turnover_rate, q.turnover_rate) AS turnover_rate, b.circ_mv_yi,
       (SELECT p.close FROM daily_quotes p
         WHERE p.code = q.code AND p.trade_date < q.trade_date AND p.close IS NOT NULL
         ORDER BY p.trade_date DESC LIMIT 1) AS prev_close
FROM daily_quotes q
LEFT JOIN daily_basic_daily b ON b.code = q.code AND b.trade_date = q.trade_date
WHERE q.trade_date = %(d)s AND q.code = ANY(%(codes)s)
"""


def quote_columns_from_local(lq: dict[str, Any] | None) -> dict[str, Any]:
    """本库一行 → 行情五列(纯函数)· 缺行 ⇒ 五列全 None."""
    if not lq:
        return dict.fromkeys(QUOTE_COLUMNS)
    close = _num(lq.get("close"))
    prev = _num(lq.get("prev_close"))
    circ = _num(lq.get("circ_mv_yi"))
    return {
        "close": close,
        "pct_change": round((close / prev - 1.0) * 100.0, 4)
        if (close is not None and prev is not None and prev > 0)
        else None,
        "turnover_rate": _num(lq.get("turnover_rate")),
        "amount": _num(lq.get("amount")),
        "float_values": round(circ * 1e8, 2) if circ is not None else None,
    }


def load_local_quotes(
    conn: Any, trade_date: _dt.date, codes: list[str]
) -> dict[str, dict[str, Any]]:
    """`{code: {close, amount, turnover_rate, circ_mv_yi, prev_close}}`(本库当日行)."""
    if not codes:
        return {}
    with conn.execute(SQL_LOCAL_QUOTES, {"d": trade_date, "codes": sorted(set(codes))}) as cur:
        return {str(r["code"]): dict(r) for r in cur.fetchall()}


def _quote_columns(
    ts_row: dict[str, Any], lq: dict[str, Any] | None, *, window: bool
) -> tuple[dict[str, Any], int]:
    """行情五列(纯函数):本库同日行优先,本库那一列缺 ⇒ tushare 同日值;窗口累计榜的 `amount` 不回退(区间累计)· 返 (五列, 回退列数)."""
    quote = quote_columns_from_local(lq)
    fell = 0
    for col in QUOTE_COLUMNS:
        if quote[col] is not None:
            continue
        if col == "amount" and window:
            continue
        v = _num(ts_row.get(col))
        if v is not None:
            quote[col] = v
            fell += 1
    return quote, fell


def build_list_rows(
    ts_rows: list[dict[str, Any]],
    trade_date: _dt.date,
    local_quotes: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], str], dict[str, int]]:
    """tushare `top_list` → `lhb_list` 行(纯函数).

    返 (行, 原因映射 {(code, tushare 原文原因): 落库原因}, 统计):
    - 单日榜同票按 (买额, 卖额, 净额) 相同合并成一行,原因排序后用「;」拼接(模块头「一个原因一行」);
    - 窗口累计榜(`lhb_pg.is_three_day_reason`)各自一行,占比取 tushare;
    - 非 A 股码不收(转债 / B 股)。
    """
    lq_all = local_quotes or {}
    stats = {"non_a_share": 0, "merged_reasons": 0, "quote_fallback_cols": 0}
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for r in ts_rows:
        code = _code(r.get("ts_code"))
        reason = str(r.get("reason") or "").strip()
        if not code or not reason:
            continue
        if not _is_a_share_code(code):
            stats["non_a_share"] += 1
            continue
        if is_three_day_reason(reason):
            key: tuple[Any, ...] = (code, "window", reason)
        else:
            key = (
                code,
                "day",
                _num(r.get("l_buy")),
                _num(r.get("l_sell")),
                _num(r.get("net_amount")),
            )
        groups.setdefault(key, []).append(r)
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    reason_map: dict[tuple[str, str], str] = {}
    for key, members in groups.items():
        code, kind = key[0], key[1]
        window = kind == "window"
        reasons = sorted({str(m.get("reason") or "").strip() for m in members})
        reason = REASON_SEP.join(reasons)
        stats["merged_reasons"] += len(reasons) - 1
        for rs in reasons:
            reason_map[(code, rs)] = reason
        first = members[0]
        quote, fell = _quote_columns(first, lq_all.get(code), window=window)
        stats["quote_fallback_cols"] += fell
        l_buy, l_sell = _num(first.get("l_buy")), _num(first.get("l_sell"))
        l_amount = _num(first.get("l_amount"))
        if l_amount is None and (l_buy is not None or l_sell is not None):
            l_amount = (l_buy or 0.0) + (l_sell or 0.0)
        net = _num(first.get("net_amount"))
        amount = quote["amount"]
        if window:
            net_rate, amount_rate = _num(first.get("net_rate")), _num(first.get("amount_rate"))
        elif amount:
            net_rate = (net / amount * 100.0) if net is not None else None
            amount_rate = (l_amount / amount * 100.0) if l_amount is not None else None
        else:
            net_rate, amount_rate = _num(first.get("net_rate")), _num(first.get("amount_rate"))
        rows[(code, reason)] = {
            "code": code,
            "trade_date": trade_date,
            "stock_name": str(first.get("name") or ""),
            **quote,
            "l_sell": l_sell,
            "l_buy": l_buy,
            "l_amount": l_amount,
            "net_amount": net,
            "net_rate": net_rate,
            "amount_rate": amount_rate,
            "reason": reason,
            "source_vendor": VENDOR,
        }
    return list(rows.values()), reason_map, stats


def build_inst_rows(
    ts_rows: list[dict[str, Any]],
    trade_date: _dt.date,
    reason_map: dict[tuple[str, str], str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """tushare `top_inst` → `lhb_inst` 行(纯函数 · 主键 (trade_date, code, exalter, side, reason, net_buy)).

    原因按 `build_list_rows` 的映射改成落库原因(合并后的单日榜原因)⇒ 同一组席位在几个单日原因下的重复行收成一行。
    `side`:tushare `0` = 买入前 5 · `1` = 卖出前 5(其他值不写)。返 (行, 主键相同而金额不同被丢掉的行数)。
    """
    rmap = reason_map or {}
    out: dict[tuple[Any, ...], dict[str, Any]] = {}
    dropped = 0
    for r in ts_rows:
        code = _code(r.get("ts_code"))
        exalter = str(r.get("exalter") or "").strip()
        side_raw = str(r.get("side") or "").strip()
        side = {"0": "buy", "1": "sell"}.get(side_raw)
        raw_reason = str(r.get("reason") or "").strip()
        net = _num(r.get("net_buy"))
        if not code or not _is_a_share_code(code) or not exalter or side is None:
            continue
        if not raw_reason or net is None:
            continue
        reason = rmap.get((code, raw_reason), raw_reason)
        row = {
            "code": code,
            "trade_date": trade_date,
            "exalter": exalter,
            "side": side,
            "buy": _num(r.get("buy")),
            "buy_rate": _num(r.get("buy_rate")),
            "sell": _num(r.get("sell")),
            "sell_rate": _num(r.get("sell_rate")),
            "net_buy": net,
            "reason": reason,
            "source_vendor": VENDOR,
        }
        key = (code, exalter, side, net, reason)
        prev = out.get(key)
        if prev is None:
            out[key] = row
        elif (prev["buy"], prev["sell"]) != (row["buy"], row["sell"]):
            # 同名同侧同净额而买卖额不同(两家「机构专用」恰好净额相等)⇒ 主键装不下,留第一家并计数(不让整日写入失败)
            dropped += 1
    return list(out.values()), dropped


def _records(df: Any) -> list[dict[str, Any]]:
    return list(df.to_dict("records")) if df is not None and len(df) else []


def _pro() -> Any:
    from src.fetch.tushare_supplement import _ensure_pro

    return _ensure_pro()


def fetch(trade_date: _dt.date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """tushare 两次全市场调用(`top_list` + `top_inst`)· 行自带日期 ≠ 请求日 ⇒ 不采纳(不把别的日子写成今天).

    `top_inst` 行数撞上分页上限 ⇒ 用 `tushare_supplement._probe_truncation` 证实是否截断,截断 ⇒ 抛错(不写半截席位)。
    """
    from src.fetch.tushare_supplement import _probe_truncation

    ymd = trade_date.strftime("%Y%m%d")
    pro = _pro()
    list_rows = _records(pro.top_list(trade_date=ymd))
    inst_rows = _records(pro.top_inst(trade_date=ymd))
    if _probe_truncation(pro.top_inst, {"trade_date": ymd}, len(inst_rows), "lhb_inst"):
        raise RuntimeError(f"tushare top_inst {ymd} 返 {len(inst_rows)} 行疑似分页截断(探针证实)")

    def _same_day(rows: list[dict[str, Any]], label: str) -> list[dict[str, Any]]:
        bad = [r for r in rows if r.get("trade_date") and str(r["trade_date"]) != ymd]
        if bad:
            logger.warning(f"tushare_lhb · {label} 有 {len(bad)} 行日期 ≠ 请求 {ymd} · 不采纳")
        return [r for r in rows if not (r.get("trade_date") and str(r["trade_date"]) != ymd)]

    return _same_day(list_rows, "top_list"), _same_day(inst_rows, "top_inst")


def _replace_day(conn: Any, table: str, trade_date: _dt.date, rows: list[dict[str, Any]]) -> int:
    """整日替换(先删后插 · 同一天只保留一家写的行)."""
    conn.execute(f"DELETE FROM {table} WHERE trade_date = %s", (trade_date,))  # noqa: S608 · 常量表名
    if not rows:
        return 0
    cols = list(rows[0].keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(f'%({c})s' for c in cols)})"  # noqa: S608
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    return len(rows)


def day_snapshot(
    list_rows: list[dict[str, Any]], inst_rows: int | list[dict[str, Any]]
) -> dict[str, Any]:
    """一日龙虎榜的对账读数(纯函数):上榜只数 · 席位行数 · 净额合计(元)· 每只票净额合计."""
    per_code: dict[str, float] = defaultdict(float)
    for r in list_rows:
        per_code[str(r["code"])] += _num(r.get("net_amount")) or 0.0
    n_inst = inst_rows if isinstance(inst_rows, int) else len(inst_rows)
    return {
        "codes": len(per_code),
        "list_rows": len(list_rows),
        "inst_rows": n_inst,
        "net_sum": round(sum(per_code.values()), 2),
        "per_code": dict(per_code),
    }


def recheck_diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """19:00 首写 vs 21:05 同源复取的差(纯函数)· `complete` = 两次一模一样(19:00 已发全)."""
    b, a = before.get("per_code") or {}, after.get("per_code") or {}
    added = sorted(set(a) - set(b))
    removed = sorted(set(b) - set(a))
    common = set(a) & set(b)
    changed = sorted(c for c in common if abs(a[c] - b[c]) > RECHECK_NET_TOL)
    return {
        "codes": [before.get("codes"), after.get("codes")],
        "list_rows": [before.get("list_rows"), after.get("list_rows")],
        "inst_rows": [before.get("inst_rows"), after.get("inst_rows")],
        "net_sum": [before.get("net_sum"), after.get("net_sum")],
        "common_codes": len(common),
        "codes_added": added,
        "codes_removed": removed,
        "net_changed": changed,
        "complete": not added
        and not removed
        and not changed
        and before.get("inst_rows") == after.get("inst_rows")
        and before.get("list_rows") == after.get("list_rows"),
    }


def read_day_snapshot(conn: Any, trade_date: _dt.date) -> dict[str, Any]:
    """库里当日已写的行 → `day_snapshot`(复取前读 · 只读)."""
    lst = [
        dict(r)
        for r in conn.execute(
            "SELECT code, net_amount FROM lhb_list WHERE trade_date = %s", (trade_date,)
        ).fetchall()
    ]
    row = conn.execute(
        "SELECT count(*) AS n FROM lhb_inst WHERE trade_date = %s", (trade_date,)
    ).fetchone()
    n = int((row or {}).get("n") or 0) if isinstance(row, dict) else int(row[0])
    return day_snapshot(lst, n)


def prepare_day(trade_date: _dt.date) -> dict[str, Any]:
    """取数 + 映射(不写库)· 返 {res 摘要, lst, inst, seats}."""
    raw_list, raw_inst = fetch(trade_date)
    codes = sorted({c for c in (_code(r.get("ts_code")) for r in raw_list) if c})
    local_quotes: dict[str, dict[str, Any]] = {}
    if codes:
        with db_session() as conn:
            local_quotes = load_local_quotes(conn, trade_date, codes)
    lst, reason_map, stats = build_list_rows(raw_list, trade_date, local_quotes)
    inst, dropped = build_inst_rows(raw_inst, trade_date, reason_map)
    seats = seats_from_inst_rows(inst)
    snap = day_snapshot(lst, inst)
    res: dict[str, Any] = {
        "trade_date": trade_date.isoformat(),
        "fetched_list_rows": len(raw_list),
        "fetched_inst_rows": len(raw_inst),
        "lhb_list": len(lst),
        "lhb_inst": len(inst),
        "codes": snap["codes"],
        "net_sum": snap["net_sum"],
        "action_codes": len(seats),
        "merged_reasons": stats["merged_reasons"],
        "non_a_share_skipped": stats["non_a_share"],
        "inst_pk_dropped": dropped,
        # 行情列本库缺、回退 tushare 同日值的格数(窗口榜 amount 不回退)
        "quote_fallback_cols": stats["quote_fallback_cols"],
        "quote_local_missing": sum(1 for r in lst if r["code"] not in local_quotes),
        "snapshot": snap,
    }
    if dropped:
        logger.warning(f"tushare_lhb · {trade_date} 席位主键相同而金额不同 {dropped} 行 · 留第一家")
    return {"res": res, "lst": lst, "inst": inst, "seats": seats}


def write_day(
    trade_date: _dt.date, *, with_actions: bool = True, dry_run: bool = False
) -> dict[str, Any]:
    """取一日龙虎榜并整日替换写 `lhb_list` / `lhb_inst`,再写 `actions`(单日榜席位)."""
    return commit_day(
        trade_date, prepare_day(trade_date), with_actions=with_actions, dry_run=dry_run
    )


def commit_day(
    trade_date: _dt.date,
    bundle: dict[str, Any],
    *,
    with_actions: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """`prepare_day` 的结果整日替换写库(两道半截闸 · `actions` 单日榜)."""
    res, lst, inst, seats = bundle["res"], bundle["lst"], bundle["inst"], bundle["seats"]
    if dry_run:
        res["dry_run"] = True
        return res
    if lst and not inst:
        res["error"] = f"个股上榜 {len(lst)} 行而席位明细 0 行 · 不写(整日替换会把席位表清空)"
        return res
    if inst and not lst:
        res["error"] = f"席位明细 {len(inst)} 行而个股上榜 0 行 · 不写(整日替换会把上榜表清空)"
        return res
    if lst or inst:
        with db_session() as conn, conn.transaction():
            res["lhb_list"] = _replace_day(conn, "lhb_list", trade_date, lst)
            res["lhb_inst"] = _replace_day(conn, "lhb_inst", trade_date, inst)
    if with_actions and seats:
        from src.db.lhb_writer import write_seat_actions

        names = {r["code"]: r["stock_name"] for r in lst}
        res["actions"] = write_seat_actions(
            trade_date, seats, name_lookup=names, force_overwrite=True, prune=True
        )
    return res


#: 存量重算(2026-09-18 一次性 · 之后任何时候都可重跑 · 幂等):行情五列 + 单日榜两个占比按本库当日行重写;
#: 本库没有那天那只票 ⇒ 五列与单日榜占比写 NULL;🔴 窗口累计榜的占比不动(分母是区间成交 · 取自 tushare · 2026-10-30)
SQL_REPAIR_QUOTES = """
WITH src AS (
    SELECT l.trade_date, l.code, l.reason,
           q.close, q.amount, COALESCE(b.turnover_rate, q.turnover_rate) AS turnover_rate, b.circ_mv_yi,
           (SELECT p.close FROM daily_quotes p
             WHERE p.code = l.code AND p.trade_date < l.trade_date AND p.close IS NOT NULL
             ORDER BY p.trade_date DESC LIMIT 1) AS prev_close
    FROM lhb_list l
    LEFT JOIN daily_quotes q ON q.code = l.code AND q.trade_date = l.trade_date
    LEFT JOIN daily_basic_daily b ON b.code = l.code AND b.trade_date = l.trade_date
    WHERE l.trade_date >= %(start)s AND l.trade_date <= %(end)s
)
UPDATE lhb_list l SET
    close         = src.close,
    amount        = src.amount,
    turnover_rate = src.turnover_rate,
    pct_change    = CASE WHEN src.prev_close > 0 AND src.close IS NOT NULL
                         THEN round((src.close / src.prev_close - 1) * 100, 4) END,
    float_values  = CASE WHEN src.circ_mv_yi IS NOT NULL THEN round(src.circ_mv_yi * 1e8, 2) END,
    net_rate      = CASE WHEN l.reason ~ %(window_re)s THEN l.net_rate
                         WHEN src.amount > 0 THEN l.net_amount / src.amount * 100 END,
    amount_rate   = CASE WHEN l.reason ~ %(window_re)s THEN l.amount_rate
                         WHEN src.amount > 0 THEN l.l_amount / src.amount * 100 END
FROM src
WHERE src.trade_date = l.trade_date AND src.code = l.code AND src.reason = l.reason
"""

#: 对账:同日 `amount` 与 daily_quotes 差 >1% 的行(判据为 0 = 正常;台账存档条目 verify 同款)
SQL_QUOTE_MISMATCH = """
SELECT count(*) AS n
FROM lhb_list l JOIN daily_quotes q ON q.code = l.code AND q.trade_date = l.trade_date
WHERE l.trade_date >= %(start)s AND l.trade_date <= %(end)s
  AND q.amount > 0 AND l.amount IS NOT NULL AND abs(l.amount - q.amount) > 0.01 * q.amount
"""


def repair_quote_columns(conn: Any, start: _dt.date, end: _dt.date) -> dict[str, Any]:
    """按本库当日行重写 `lhb_list` 行情五列与单日榜两个占比(幂等 · 窗口榜占比不动)· 返 {updated, mismatch_after}."""
    with conn.cursor() as cur:
        cur.execute(
            SQL_REPAIR_QUOTES, {"start": start, "end": end, "window_re": THREE_DAY_REASON_PATTERN}
        )
        updated = cur.rowcount
    with conn.execute(SQL_QUOTE_MISMATCH, {"start": start, "end": end}) as cur:
        row = cur.fetchone()
    mismatch = int((row or {}).get("n") or 0) if isinstance(row, dict) else int(row[0])
    return {"updated": int(updated), "mismatch_after": mismatch}


def recheck_target_day(today: _dt.date) -> _dt.date:
    """复取对象 = 今天(交易日)或今天之前最近一个交易日(停机窗 DEFER 到次一开机日补跑时仍对着最后交易日)."""
    from src.calendar import is_trading_day, prev_trading_day

    return today if is_trading_day(today) else prev_trading_day(today)


def recheck(trade_date: _dt.date) -> dict[str, Any]:
    """同源复取:读库里 19:00 那次写的读数 → 再取一次 → 记两次的差(日志 + `tushare_backup_daily` 的 `lhb_recheck` 行)→ 整日幂等重写.

    🔴 复取比库里**少了票**(源回撤 / 半截返回)⇒ 不覆盖、留 19:00 那份,差照记并带 `error`(软失败告警 · 人看一眼);
    复取 0 行 / 半截闸拦下同样不动库。只多不少或完全一致 ⇒ 重写(多出来的就是 19:00 时还没发全的)。
    """
    with db_session() as conn:
        before = read_day_snapshot(conn, trade_date)
    bundle = prepare_day(trade_date)
    after = bundle["res"]["snapshot"]
    diff = recheck_diff(before, after)
    failed: str | None = None
    if not bundle["lst"]:
        failed = "复取 0 行"
        res = bundle["res"]
    elif diff["codes_removed"] and before.get("codes"):
        failed = f"复取比 19:00 少 {len(diff['codes_removed'])} 只 · 未覆盖(留 19:00 那份)"
        res = bundle["res"]
    else:
        res = commit_day(trade_date, bundle)
        if "error" in res:
            failed = str(res["error"])
    res["recheck"] = diff
    if failed:
        res.setdefault("error", f"同源复取 · {failed}")
    level = logger.info if diff["complete"] else logger.warning
    level(
        f"fetch_eod_lhb_recheck · {trade_date} · 19:00 首写 vs 复取:"
        f"上榜 {diff['codes'][0]}→{diff['codes'][1]} 只 · 席位 {diff['inst_rows'][0]}→{diff['inst_rows'][1]} 行 · "
        f"净额 {diff['net_sum'][0]}→{diff['net_sum'][1]} 元 · 新增 {diff['codes_added']} · 消失 {diff['codes_removed']} · "
        f"净额变 {diff['net_changed']}"
    )
    try:
        _write_recheck_ledger(trade_date, diff, failed=failed)
    except Exception as e:  # noqa: BLE001 · 只少日报那一行(日志已有)
        logger.warning(f"tushare_lhb · 复取对账写账失败 · {type(e).__name__}: {e!s:.120}")
        res["recheck_ledger_error"] = f"{type(e).__name__}: {e!s:.120}"
    return res


def recheck_ledger_row(
    trade_date: _dt.date, diff: dict[str, Any], *, failed: str | None
) -> dict[str, Any]:
    """`tushare_backup_daily`(item=`lhb_recheck`)一行(纯函数)· 借列的含义见 `tushare_backup.LHB_RECHECK_ITEM` 注释."""
    from src.fetch.tushare_backup import LHB_RECHECK_ITEM

    first_n, now_n = diff["codes"]
    note_parts = []
    if failed:
        note_parts.append(failed)
    if diff["codes_added"]:
        note_parts.append(f"19:00 后才有 {','.join(diff['codes_added'][:10])}")
    if diff["codes_removed"]:
        note_parts.append(f"复取没有 {','.join(diff['codes_removed'][:10])}")
    if diff["net_changed"]:
        note_parts.append(f"净额变 {','.join(diff['net_changed'][:10])}")
    if diff["inst_rows"][0] != diff["inst_rows"][1]:
        note_parts.append(f"席位 {diff['inst_rows'][0]}→{diff['inst_rows'][1]} 行")
    return {
        "trade_date": trade_date,
        "item": LHB_RECHECK_ITEM,
        "ifind_rows": first_n,  # 借列:19:00 首写上榜只数
        "tushare_rows": None
        if failed
        else now_n,  # 借列:21:05 复取上榜只数(失败 = NULL · 与 0 分开)
        "compared_rows": diff["common_codes"],  # 两次都有的票
        "mismatch_rows": len(diff["net_changed"]),  # 其中净额对不上的
        "missing_in_ifind": len(
            diff["codes_added"]
        ),  # 借列:19:00 时还没有、复取才有的票(= 19:00 没发全)
        "filled_rows": None,
        "note": " · ".join(note_parts) or None,
        "sample": {
            "inst_rows": diff["inst_rows"],
            "net_sum": diff["net_sum"],
            "codes_added": diff["codes_added"],
            "codes_removed": diff["codes_removed"],
            "net_changed": diff["net_changed"],
        },
    }


def _write_recheck_ledger(
    trade_date: _dt.date, diff: dict[str, Any], *, failed: str | None
) -> None:
    from src.fetch.tushare_backup import write_rows

    with db_session() as conn:
        write_rows(conn, [recheck_ledger_row(trade_date, diff, failed=failed)])


@scheduled_job(
    trigger="cron",
    operation="fetch_eod_lhb",
    trading_day_only=True,
    hour=19,
    minute=0,
    day_of_week="mon-fri",
)
def job_eod_lhb() -> dict[str, Any]:
    """每交易日 19:00 · tushare `top_list` / `top_inst` → `lhb_list` / `lhb_inst` / `actions`(11-06 实测 18:26 已出).

    当日一行都没有 ⇒ `error`(软失败告警 + 19:47 `evening_backfill` 重跑);龙虎榜「当日无个股上榜」在 A 股交易日不会发生。
    """
    today = today_cn()
    try:
        res = write_day(today)
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ 软失败告警
        logger.error(f"fetch_eod_lhb · tushare 龙虎榜失败 · {type(e).__name__}: {e!s:.200}")
        return {"fetched": 0, "error": f"{type(e).__name__}: {e!s:.200}", "source": VENDOR}
    res.pop("snapshot", None)
    res["fetched"] = res.get("fetched_inst_rows", 0)
    res["source"] = VENDOR
    if not res.get("lhb_list") and "error" not in res:
        res["error"] = "tushare 当日龙虎榜 0 行(交易日必有上榜股)· 发布未完成或接口失效"
    logger.info(f"fetch_eod_lhb done · {res}")
    return res


@scheduled_job(
    trigger="cron",
    operation="fetch_eod_lhb_recheck",
    trading_day_only=True,
    hour=21,
    minute=5,
    day_of_week="mon-fri",
)
def job_eod_lhb_recheck() -> dict[str, Any]:
    """每交易日 21:05 · tushare 同源复取 + 整日幂等重写 + 记与 19:00 首写的差(「19:00 是否已发全」每日读数)· 排在 23:35 证据包之前."""
    d = recheck_target_day(today_cn())
    try:
        res = recheck(d)
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ 软失败告警(库里 19:00 那份不动)
        logger.error(f"fetch_eod_lhb_recheck · 失败 · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}", "source": VENDOR}
    res.pop("snapshot", None)
    res["source"] = VENDOR
    return res


def main(argv: list[str] | None = None) -> int:
    """回补 / 重跑:uv run python -m src.fetch.tushare_lhb --date 2026-11-06 [--dry-run] · --prev-trading-day · --recheck."""
    import argparse

    from src.calendar import is_trading_day, load_calendar_into_memory, prev_trading_day

    p = argparse.ArgumentParser(description="tushare 龙虎榜单写方 · 指定日 / 区间整日替换")
    p.add_argument("--date", type=_dt.date.fromisoformat)
    p.add_argument("--start", type=_dt.date.fromisoformat)
    p.add_argument("--end", type=_dt.date.fromisoformat)
    p.add_argument("--no-actions", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument(
        "--recheck",
        action="store_true",
        help="同源复取:记与库里已写那份的差再整日重写(配 --date · 默认最近交易日)",
    )
    p.add_argument(
        "--repair-quotes",
        action="store_true",
        help="不取数:按本库 daily_quotes / daily_basic_daily 当日行重写区间内 lhb_list 行情五列与单日榜两个占比(幂等)",
    )
    p.add_argument(
        "--prev-trading-day",
        action="store_true",
        help="今天之前最近一个交易日(次晨 morning_backfill 用)",
    )
    args = p.parse_args(argv)
    load_calendar_into_memory()
    if args.recheck:
        d = args.date or recheck_target_day(today_cn())
        out = recheck(d)
        out.pop("snapshot", None)
        print(json.dumps(out, ensure_ascii=False, default=str))
        return 1 if "error" in out else 0
    if args.repair_quotes:
        start = args.start or args.date or _dt.date(2026, 6, 5)
        end = args.end or args.date or today_cn()
        with db_session() as conn, conn.transaction():
            res = repair_quote_columns(conn, start, end)
        print(
            json.dumps(
                {"repair_quotes": res, "start": start.isoformat(), "end": end.isoformat()},
                ensure_ascii=False,
            )
        )
        return 0
    if args.prev_trading_day:
        days = [prev_trading_day(today_cn())]
    elif args.date:
        days = [args.date]
    else:
        start = args.start or today_cn()
        end = args.end or today_cn()
        days = []
        d = start
        while d <= end:
            if is_trading_day(d):
                days.append(d)
            d += _dt.timedelta(days=1)
    bad = 0
    for d in days:
        r = write_day(d, with_actions=not args.no_actions, dry_run=args.dry_run)
        r.pop("snapshot", None)
        print(json.dumps(r, ensure_ascii=False, default=str))
        bad += 1 if "error" in r else 0
    return 1 if bad else 0


__all__ = [
    "build_inst_rows",
    "build_list_rows",
    "day_snapshot",
    "fetch",
    "job_eod_lhb",
    "job_eod_lhb_recheck",
    "main",
    "recheck",
    "recheck_diff",
    "write_day",
]


if __name__ == "__main__":
    raise SystemExit(main())
