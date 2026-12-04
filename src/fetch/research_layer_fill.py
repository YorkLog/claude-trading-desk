"""研究层机械补位 `research_layer_fill`(DEC-263 批 6 · E1 四价拆两层 + E3 资金主体画像 · 2026-10-03 · 0-LLM · 每交易日 20:03)

## 干什么(对每条 active 方向的每只 key_stock)

1. **腿价层兜底**(E1):`forward_sweet_price` / `breakout_confirm_price` 为空、或上次就是机器写的(`*_price_source='mechanical'`)⇒ 按
   `analytics.research_layer.sweet_fallback / confirm_fallback` 重算并写回,来源标 `mechanical`、依据句落 `leg_price_basis[价名]`。
   研究层写过的(`research`)一律不动 —— 研判场只在结构变了时覆盖机器值并写依据(PLAN §3.4)。
2. **研究目标层三源并排**(E1):`target_price_sources = {system_eps_pe, sell_side_median, geometric}` 每晚重算(机器读数 · 不改 `target_price`);
   `target_price` 存在时按现价标 `below_price`(目标低于现价 = 已透支 · 是读数不是倒挂 · 全序闸对它放行目标侧)。
3. **画像格**(E3):方向级 `capital_sponsor`(行业公募超配 · 票级公募占流通中位 · 建仓签名成员 · 供给日历 · 宽基篮子占比)。

写法:只 UPDATE `key_stocks` / `capital_sponsor` 两列,**不碰 `updated_at`**(机器补位不是研究维护 · 方向页「停 N 天」要看研究层有没有动)。
每只票写前过 `_validate_key_stocks_struct_prices` + `_assert_price_ordering`;机械腿价若与研究目标倒挂 ⇒ 该价不填并把原因写进依据句(不硬写)。

## 时刻

19:57 博弈表 → **20:03 本 job** → 20:08 证据包(方向页印三源 / 覆盖格 / 画像行)· 06:30 `ignition_watch_materialize` 读方向图四价挂观察腿。

## 产物

`var/outputs/research_layer_fill-<YYYYMMDD>.json`(回执 · 每方向填了几只 / 覆盖格 / 画像)+ 日志一行。
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.analytics.four_price_readings import system_base_for_fy
from src.analytics.research_layer import (
    DEEP_SUPPORT_EXCLUDE_RECENT_TD,
    DEEP_SUPPORT_WINDOW_TD,
    PRIOR_HIGH_WINDOW_TD,
    SELL_SIDE_TP_WINDOW_DAYS,
    capital_sponsor_aggregate,
    confirm_fallback,
    eps_coverage,
    reverse_dcf_check,
    sweet_fallback,
    target_sources,
)
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.active_directions import (
    LEG_PRICE_BASIS_KEY,
    LEG_PRICE_KEYS,
    _assert_price_ordering,
    _validate_key_stocks_struct_prices,
)
from src.db.fund_portfolio import latest_complete_period, list_report_periods
from src.db.game_state import stock_state_map_leq
from src.db.ignition import load_entry_contexts
from src.db.pool import db_session
from src.fetch.fund_sector_allocation import latest_allocation
from src.fetch.research_window import data_day_on_or_before
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

OUT_DIR = Path("var/outputs")

_SQL_DIRECTIONS = (
    "SELECT direction_key, key_stocks FROM active_directions WHERE status = 'active' "
    "ORDER BY direction_key"
)
_SQL_PX = (
    "SELECT code, trade_date, close, high, low, pe_ttm FROM daily_quotes "
    "WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s ORDER BY code, trade_date"
)
_SQL_CHIP = (
    "SELECT DISTINCT ON (code) code, cost_15pct, cost_5pct FROM chip_cost_tushare_daily "
    "WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s ORDER BY code, trade_date DESC"
)
# 🔴 口径陷阱(2026-10-03 干跑抓到 · 铁律 46 ③):`consensus_report_rc.tp` 是 tushare report_rc 的 **利润总额(万元)**,不是目标价
#    (000733 一行 tp=151,500 vs np=128,700 · 列注释原写「目标价」已改);券商目标价在 `max_price` / `min_price`(近 90 日 38,362 份里 9,144 份有)
#    ⇒ 每份取两者中点(只有一边就用那一边),再跨份取中位。
_SQL_TP = (
    "SELECT substring(ts_code, 1, 6) AS code, "
    "CASE WHEN max_price IS NOT NULL AND min_price IS NOT NULL THEN (max_price + min_price) / 2.0 "
    "     ELSE COALESCE(max_price, min_price) END AS tp "
    "FROM consensus_report_rc WHERE substring(ts_code, 1, 6) = ANY(%(codes)s) "
    "AND report_date > %(d0)s AND report_date <= %(d)s AND (max_price IS NOT NULL OR min_price IS NOT NULL)"
)
_SQL_SW = (
    "SELECT code, l1_name FROM sw_industry_member WHERE code = ANY(%(codes)s) AND out_date IS NULL"
)
#: 票级公募占流通:只取**最新入齐的全持仓期**(半年报 / 年报)—— 与同一格的行业超配倍数(`latest_allocation` 优先 full)同口径;
#: 原写 `MAX(end_date)`,三季报 10-16 起陆续入库后取到一成样本的前十大期,方向页一夜从 15.4% 掉到 0.2%(2026-10-28 · #1021 ⑤)
_SQL_FUND_FLOAT = (
    "SELECT code, SUM(stk_float_ratio) AS float_pct FROM fund_portfolio_quarterly "
    "WHERE end_date = %(ed)s AND code = ANY(%(codes)s) GROUP BY code"
)


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _load_inputs(conn: Any, codes: list[str], as_of: date) -> dict[str, Any]:
    """一次把所有码的输入取齐(禁逐票查库)."""
    b: dict[str, Any] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PX, {"codes": codes, "d": as_of})
        px: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in cur.fetchall():
            px[str(r["code"])].append(dict(r))
        b["px"] = px
        cur.execute(_SQL_CHIP, {"codes": codes, "d": as_of})
        _chip_rows = cur.fetchall()
        b["chip_lo70"] = {str(r["code"]): _f(r["cost_15pct"]) for r in _chip_rows}
        b["chip_lo90"] = {
            str(r["code"]): _f(r["cost_5pct"]) for r in _chip_rows
        }  # 更深一档(2026-10-03)
        cur.execute(
            _SQL_TP,
            {"codes": codes, "d0": as_of - timedelta(days=SELL_SIDE_TP_WINDOW_DAYS), "d": as_of},
        )
        tps: dict[str, list[float]] = defaultdict(list)
        for r in cur.fetchall():
            v = _f(r["tp"])
            if v is not None:
                tps[str(r["code"])].append(v)
        b["tps"] = tps
        cur.execute(_SQL_SW, {"codes": codes})
        b["sw"] = {str(r["code"]): str(r["l1_name"]) for r in cur.fetchall()}
        fund_ed = latest_complete_period(list_report_periods(limit=8), scope="full")
        b["fund_float_end_date"] = fund_ed
        b["fund_float"] = {}
        if fund_ed:
            cur.execute(_SQL_FUND_FLOAT, {"codes": codes, "ed": fund_ed})
            b["fund_float"] = {
                str(r["code"]): float(r["float_pct"])
                for r in cur.fetchall()
                if r["float_pct"] is not None
            }
    b["ctx"] = load_entry_contexts(conn, [(c, as_of) for c in codes])
    b["game"] = stock_state_map_leq(as_of, codes)
    try:
        b["alloc"] = latest_allocation(conn)
    except Exception as e:  # noqa: BLE001 · 配置表缺 ⇒ 画像格超配一列空,不拖垮腿价兜底
        logger.warning(f"research_layer_fill · 公募配置表读取失败 · {type(e).__name__}: {e!s:.120}")
        b["alloc"] = {}
    return b


def _px_readings(hist: list[dict[str, Any]], ignition_date: date | None) -> dict[str, Any]:
    closes: list[float] = [c for r in hist if (c := _f(r["close"])) is not None and c > 0]
    highs: list[tuple[date, float]] = [
        (r["trade_date"], h) for r in hist if (h := _f(r["high"])) is not None and h > 0
    ]
    out: dict[str, Any] = {
        "close": closes[-1] if closes else None,
        "ma20": round(sum(closes[-20:]) / 20, 4) if len(closes) >= 20 else None,
        "prior_high": max(h for _d, h in highs[-PRIOR_HIGH_WINDOW_TD:]) if highs else None,
        "round_high": None,
        "pe_hist": [p for p in (_f(r.get("pe_ttm")) for r in hist) if p is not None],
        "pe_ttm_latest": _f(hist[-1].get("pe_ttm"))
        if hist
        else None,  # G2 reverse-DCF 的 TTM EPS 分母
    }
    if ignition_date is not None:
        rh = [h for d_, h in highs if d_ >= ignition_date]
        out["round_high"] = max(rh) if rh else None
    # 更深一档支撑「前低」(2026-10-03用户拍板):近 DEEP_SUPPORT_WINDOW_TD 根里去掉最近 DEEP_SUPPORT_EXCLUDE_RECENT_TD 根的最低价
    lows = [lo for r in hist if (lo := _f(r.get("low"))) is not None and lo > 0]
    win = (
        lows[-DEEP_SUPPORT_WINDOW_TD:-DEEP_SUPPORT_EXCLUDE_RECENT_TD]
        if len(lows) > DEEP_SUPPORT_EXCLUDE_RECENT_TD
        else []
    )
    out["prior_low"] = min(win) if win else None
    return out


def fill_key_stock(
    item: dict[str, Any],
    *,
    code: str,
    direction_key: str,
    px: dict[str, Any],
    ctx: Any,
    chip_lo70: float | None,
    tps: list[float],
    as_of: date,
    chip_lo90: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """一只 key_stock 的机械补位(纯函数 · 不碰入参)· 返 (新 item, 本票留痕)."""
    new = dict(item)
    basis = (
        dict(new.get(LEG_PRICE_BASIS_KEY) or {})
        if isinstance(new.get(LEG_PRICE_BASIS_KEY), dict)
        else {}
    )
    note: dict[str, Any] = {"code": code, "filled": [], "skipped": []}
    ign_px = ctx.ignition.ref_price_raw if ctx is not None else None
    limit_pct = ctx.limit_pct if ctx is not None else None
    close = px.get("close")
    # ① 腿价层:空或机器写的 ⇒ 重算
    for key in LEG_PRICE_KEYS:
        cur = new.get(key)
        src = new.get(f"{key}_source")
        if cur is not None and src != "mechanical":
            continue  # 研究写的不动
        if key == "forward_sweet_price":
            val, why = sweet_fallback(
                close,
                ignition_px=ign_px,
                chip_lo70=chip_lo70,
                ma20=px.get("ma20"),
                chip_lo90=chip_lo90,
                prior_low=px.get("prior_low"),
            )
        else:
            val, why = confirm_fallback(
                round_high=px.get("round_high"), prior_high=px.get("prior_high")
            )
        if val is None:
            new[key] = None
            new.pop(f"{key}_source", None)
            basis[key] = f"skipped:{why}"
            note["skipped"].append(f"{key}:{why}")
            continue
        trial = {**new, key: val, f"{key}_source": "mechanical"}
        try:
            _validate_key_stocks_struct_prices([trial])
            _assert_price_ordering(trial, code=code, direction_key=direction_key)
        except ValueError as e:
            new[key] = None
            new.pop(f"{key}_source", None)
            basis[key] = f"skipped:ordering({str(e)[:100]})"
            note["skipped"].append(f"{key}:ordering")
            continue
        new[key] = val
        new[f"{key}_source"] = "mechanical"
        basis[key] = why
        note["filled"].append(key)
    if basis:
        new[LEG_PRICE_BASIS_KEY] = basis
    else:
        new.pop(LEG_PRICE_BASIS_KEY, None)
    # ② 目标三源(读数 · 不改 target_price)
    sef = new.get("system_eps_forward") if isinstance(new.get("system_eps_forward"), dict) else None
    fy = sef.get("fy") if sef else None
    eps_base = system_base_for_fy(sef, fy) if sef else None
    new["target_price_sources"] = target_sources(
        close=close,
        eps_base=eps_base,
        fy=fy,
        pe_hist=px.get("pe_hist") or [],
        sell_side_tps=tps,
        ignition_px=ign_px,
        limit_pct=limit_pct,
        prior_high=px.get("prior_high"),
        as_of=as_of,
    )
    # ③ 2026-10-07 G2 · reverse-DCF 乐观体检(EPS_DUAL_COLUMN_SPEC §4.1 · 机器算 · ICR 读它不自算)
    new["reverse_dcf"] = reverse_dcf_check(
        close=close,
        pe_ttm_latest=px.get("pe_ttm_latest"),
        pe_hist=px.get("pe_hist") or [],
        eps_fy=eps_base,
        fy=fy,
        as_of=as_of,
    )
    tgt = _f(new.get("target_price"))
    if tgt is not None and close:
        new["below_price"] = bool(tgt < close)
    elif tgt is None:
        new.pop("below_price", None)
    note["below_price"] = new.get("below_price")
    return new, note


def run_research_layer_fill(today: date | None = None) -> dict[str, Any]:
    t = today or today_cn()
    out: dict[str, Any] = {"date": t.isoformat(), "directions": {}, "capital_sponsor": {}}
    with db_session() as conn:
        as_of = data_day_on_or_before(conn, t)
        if as_of is None:
            out["status"] = "no_data_day"
            _write_receipt(t, out)
            return out
        out["as_of"] = as_of.isoformat()
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_DIRECTIONS)
            dirs = [dict(r) for r in cur.fetchall()]
        codes = sorted(
            {
                str(k.get("code"))[:6]
                for d in dirs
                for k in (d.get("key_stocks") or [])
                if isinstance(k, dict) and k.get("code")
            }
        )
        if not codes:
            out["status"] = "no_key_stocks"
            _write_receipt(t, out)
            return out
        b = _load_inputs(conn, codes, as_of)
        n_sweet = n_confirm = n_below = 0
        for d in dirs:
            dk = str(d["direction_key"])
            ks = d.get("key_stocks") or []
            new_ks: list[Any] = []
            notes: list[dict[str, Any]] = []
            for item in ks:
                if not isinstance(item, dict) or not item.get("code"):
                    new_ks.append(item)
                    continue
                code = str(item["code"])[:6]
                ctx = b["ctx"].get((code, as_of))
                px = _px_readings(
                    b["px"].get(code) or [], ctx.ignition.ignition_date if ctx else None
                )
                new_item, note = fill_key_stock(
                    item,
                    code=code,
                    direction_key=dk,
                    px=px,
                    ctx=ctx,
                    chip_lo70=b["chip_lo70"].get(code),
                    tps=b["tps"].get(code) or [],
                    as_of=as_of,
                    chip_lo90=b["chip_lo90"].get(code),
                )
                n_sweet += "forward_sweet_price" in note["filled"]
                n_confirm += "breakout_confirm_price" in note["filled"]
                n_below += note.get("below_price") is True
                new_ks.append(new_item)
                notes.append(note)
            member_codes = [
                str(k.get("code"))[:6] for k in new_ks if isinstance(k, dict) and k.get("code")
            ]
            cs = capital_sponsor_aggregate(
                member_codes=member_codes,
                sw_l1_by_code=b["sw"],
                overweight_by_l1=b["alloc"],
                fund_float_pct_by_code=b["fund_float"],
                game_by_code=b["game"],
                as_of=as_of,
            )
            cov = eps_coverage(new_ks)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE active_directions SET key_stocks = %(ks)s, capital_sponsor = %(cs)s WHERE direction_key = %(k)s",
                    {"ks": Jsonb(new_ks), "cs": Jsonb(cs), "k": dk},
                )
            out["directions"][dk] = {
                "n_ks": len(member_codes),
                "sweet_filled": sum(1 for n in notes if "forward_sweet_price" in n["filled"]),
                "confirm_filled": sum(1 for n in notes if "breakout_confirm_price" in n["filled"]),
                "skipped": [s for n in notes for s in n["skipped"]],
                "below_price": [n["code"] for n in notes if n.get("below_price") is True],
                "eps_coverage": cov,
            }
            out["capital_sponsor"][dk] = cs
        out.update(
            {
                "status": "ok",
                "n_directions": len(dirs),
                "n_codes": len(codes),
                "sweet_filled": n_sweet,
                "confirm_filled": n_confirm,
                "below_price_n": n_below,
            }
        )
    _write_receipt(t, out)
    logger.info(
        f"research_layer_fill · {t} · 数据日 {out.get('as_of')} · 方向 {out.get('n_directions')} · 票 {out.get('n_codes')} · "
        f"甜点兜底 {n_sweet} · 确认兜底 {n_confirm} · below_price {n_below} · 画像 {len(out['capital_sponsor'])}"
    )
    return out


def _write_receipt(t: date, rec: dict[str, Any]) -> None:
    try:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / f"research_layer_fill-{t.strftime('%Y%m%d')}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
        )
    except Exception as e:  # noqa: BLE001 · 回执写盘失败不拖垮主流程
        logger.warning(f"research_layer_fill · 回执写盘失败 · {type(e).__name__}: {e!s:.120}")


def coverage_summary(directions: dict[str, Any]) -> str:
    """一句:n 条方向里 k 条系统 EPS 覆盖 <80%(回执 / 日志用)."""
    bad = [k for k, v in directions.items() if (v.get("eps_coverage") or {}).get("ok") is False]
    pcts = [
        v.get("eps_coverage", {}).get("pct")
        for v in directions.values()
        if v.get("eps_coverage", {}).get("pct") is not None
    ]
    med = statistics.median(pcts) if pcts else None
    return f"系统 EPS 覆盖格:{len(directions)} 条方向 · 中位 {med if med is not None else '—'}% · <80% 的 {len(bad)} 条 {bad}"


@scheduled_job(
    trigger="cron",
    operation="research_layer_fill",
    # 🔴 2026-10-03 复审改口:原 `trading_day_only=True` + mon-fri ⇒ 10-07(假日)开庭夜整夜没有机械腿价 / 目标三源 /
    #    画像格 —— 开庭夜 = 次日是交易日(DEC-240),它可以落在假日;与 19:57 博弈表 / 20:08 证据包同样每晚跑,
    #    按最近数据日幂等重算(研究写的价一个字不动)。
    trading_day_only=False,
    day_of_week="*",
    hour=20,
    minute=3,
)
def job_research_layer_fill() -> dict[str, Any]:
    """每晚 20:03(含假日 · 开庭夜可落在假日)· 19:57 博弈表之后、20:08 证据包之前 · 腿价兜底 + 目标三源 + 画像格."""
    rec = run_research_layer_fill()
    if rec.get("directions"):
        logger.info("research_layer_fill · " + coverage_summary(rec["directions"]))
    return rec


__all__ = [
    "coverage_summary",
    "fill_key_stock",
    "job_research_layer_fill",
    "run_research_layer_fill",
]
