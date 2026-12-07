"""结构价 job(DEC-289 P9 · W21 · 2026-10-16 · 0-LLM)· 夜价 20:06 + 盘中现价每 5 分钟 → `stock_structure_price`.

⚠️ DEC-289 钦定(2026-10-16)· 结构价机器盘中按同一公式重算 · 夜价 ‖ 现价并排 · 详见 docs/decisions/DEC-289-*.md

## 夜价 `structure_price_night`(每晚 20:06 · 含假日 · 开庭夜可落在假日)

- 数据日 = ≤ 今天最近一个有日线的交易日;宇宙 = 证据包宇宙(`chip_persona.select_persona_universe` · 持仓 ∪ armed 腿 ∪ 方向图 key_stocks ∪
  市场主线成员 ∪ 候选池)∪ 当日涨停池 —— **新主线的票夜里也有价**(`research_layer_fill` 只算 key_stocks)。
  🪦 W5j(2026-11-23 · 重大修复「夜里不再出买单」):「最新作战计划清单 / 梯队」那一路摘掉(清单与梯队不再是夜里的买单面)。
- 输入与 `research_layer_fill` 同源同口径(`_SQL_PX` 日线 · `_SQL_CHIP` 筹码 70% / 90% 下沿 · `load_entry_contexts` 点火 · 博弈行真强手成本下沿〔筹码模型不算 · 用户 2026-10-30〕·
  `volatility.atr_pct`);公式在 `analytics.structure_price.night_structure`。
- 幂等:同数据日同票先删夜价行再写(保存点 · 一只坏不毁整批)。

## 盘中现价 `structure_price_live`(交易日 09:3x ~ 14:5x · 每 5 分钟 · 分钟盯盘之后)

- 宇宙 = `minute_watch` 最新一拍的 per_code(持仓 ∪ 清单 ∪ 梯队);每只 = 最新夜价 ⊕ 当日读数(`analytics.structure_price.live_overlay`)。
- 读方:执行官快审包 · 写口价位留痕(`desk_directives.price_trace.live`)· 作战面「夜价 ‖ 现价」。

## 时刻与依赖

19:57 博弈表 → 20:03 `research_layer_fill` → **20:06 本 job 夜价** → 20:08 证据包;盘中:`minute_watch` 每分钟 → **本 job 现价每 5 分钟(:40 秒)**。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.analytics.structure_price import live_overlay, night_structure
from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_NIGHT = "structure_price_night"
TASK_LIVE = "structure_price_live"

_SQL_INSERT = """
INSERT INTO stock_structure_price (trade_date, code, asof, asof_kind, sweet_price, sweet_anchor_kind, confirm_price,
    confirm_anchor_kind, ignition_price, ignition_date, supports, stop_anchors, atr20_pct, inputs_presence)
VALUES (%(d)s, %(code)s, %(asof)s, %(kind)s, %(sweet)s, %(sweet_k)s, %(confirm)s, %(confirm_k)s, %(ign)s, %(ign_d)s,
    %(sup)s, %(stops)s, %(atr)s, %(inp)s)
ON CONFLICT (trade_date, code, asof) DO NOTHING
"""


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _row_params(d: date, code: str, asof: datetime, kind: str, s: dict[str, Any]) -> dict[str, Any]:
    ign_d = s.get("ignition_date")
    return {
        "d": d,
        "code": code,
        "asof": asof,
        "kind": kind,
        "sweet": s.get("sweet_price"),
        "sweet_k": s.get("sweet_anchor_kind"),
        "confirm": s.get("confirm_price"),
        "confirm_k": s.get("confirm_anchor_kind"),
        "ign": s.get("ignition_price"),
        "ign_d": ign_d
        if isinstance(ign_d, date)
        else (date.fromisoformat(str(ign_d)[:10]) if ign_d else None),
        "sup": Jsonb(s.get("supports") or []),
        "stops": Jsonb(s.get("stop_anchors") or []),
        "atr": s.get("atr20_pct"),
        "inp": Jsonb(
            {
                **(s.get("inputs_presence") or {}),
                "round_high": s.get("round_high"),
                "prior_high": s.get("prior_high"),
                # 用户 2026-10-30 · 机器首选止损锚与回退原因(留痕 · 写口拒 strong_cost 时照它指路)
                "stop_anchor_pref": s.get("stop_anchor_pref"),
            }
        ),
    }


def _universe(conn: Any, as_of: date) -> list[str]:
    from src.fetch.chip_persona import select_persona_universe

    codes: set[str] = set()
    try:
        with conn.transaction():
            codes |= {str(r["code"]) for r in select_persona_universe(conn)}
    except Exception as e:  # noqa: BLE001 · 宇宙一路读失败只少这一路
        logger.warning(f"{TASK_NIGHT} · 证据包宇宙读失败 · {type(e).__name__}: {e!s:.100}")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code FROM limit_list_daily WHERE trade_date = %s AND limit_status = 'U'",
            (as_of,),
        )
        codes |= {str(r["code"]) for r in cur.fetchall()}
    # 🪦 W5j:最新作战计划的清单 items / 每条线的梯队 bench 那一路删(取数面只剩证据包宇宙 ∪ 当日涨停池)
    return sorted(c for c in codes if c)


def run_structure_night(today: date | None = None) -> dict[str, Any]:
    """夜价全量(幂等)· 返回执 {as_of, n, written, skipped}."""
    from src.analytics.volatility import atr_pct
    from src.db.game_state import stock_state_map_leq
    from src.db.ignition import load_entry_contexts
    from src.fetch.research_layer_fill import _SQL_CHIP, _SQL_PX, _px_readings

    t = today or today_cn()
    asof = now_cn()
    rec: dict[str, Any] = {"task": TASK_NIGHT, "written": 0, "skipped": []}
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT max(trade_date) AS d FROM daily_quotes WHERE trade_date <= %s", (t,)
            )
            as_of = (cur.fetchone() or {}).get("d")
        if as_of is None:
            rec["error"] = "daily_quotes 无行"
            return rec
        rec["as_of"] = as_of.isoformat()
        codes = _universe(conn, as_of)
        rec["n"] = len(codes)
        if not codes:
            return rec
        px: dict[str, list[dict[str, Any]]] = defaultdict(list)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_PX, {"codes": codes, "d": as_of})
            for r in cur.fetchall():
                px[str(r["code"])].append(dict(r))
            cur.execute(_SQL_CHIP, {"codes": codes, "d": as_of})
            chip = {str(r["code"]): dict(r) for r in cur.fetchall()}
        ctxs = load_entry_contexts(conn, [(c, as_of) for c in codes])
        game = stock_state_map_leq(as_of, codes)
        for code in codes:
            hist = px.get(code) or []  # 旧 → 新
            if not hist:
                rec["skipped"].append(f"{code}:no_bars")
                continue
            ctx = ctxs.get((code, as_of))
            ig = ctx.ignition if ctx is not None else None
            pr = _px_readings(hist[-120:], ig.ignition_date if ig is not None else None)
            atr = atr_pct(list(reversed(hist[-22:])))
            ch = chip.get(code) or {}
            s = night_structure(
                close=pr.get("close"),
                ignition_px=ig.ref_price_raw if ig is not None else None,
                ignition_date=ig.ignition_date if ig is not None else None,
                chip_lo70=_f(ch.get("cost_15pct")),
                chip_lo90=_f(ch.get("cost_5pct")),
                ma20=pr.get("ma20"),
                prior_low=pr.get("prior_low"),
                prior_high=pr.get("prior_high"),
                round_high=pr.get("round_high"),
                # rule:desk.stop_anchor_strong_cost · 只来自真强手来源(没有 ⇒ None ⇒ 支撑清单没有这一档 · 机器按序回退)
                strong_cost_lo=_f((game.get(code) or {}).get("strong_cost_lo")),
                atr20_pct=atr,
            )
            try:
                with conn.transaction():
                    conn.execute(
                        "DELETE FROM stock_structure_price WHERE trade_date = %s AND code = %s AND asof_kind = 'night'",
                        (as_of, code),
                    )
                    conn.execute(_SQL_INSERT, _row_params(as_of, code, asof, "night", s))
                rec["written"] += 1
            except Exception as e:  # noqa: BLE001 · 一只坏不毁整批
                rec["skipped"].append(f"{code}:{type(e).__name__}")
                logger.warning(f"{TASK_NIGHT} · {code} 写失败 · {type(e).__name__}: {e!s:.120}")
        conn.commit()
    logger.info(
        f"{TASK_NIGHT} · {rec.get('as_of')} · 宇宙 {rec.get('n')} · 写 {rec['written']} · 跳过 {len(rec['skipped'])}"
    )
    return rec


def run_structure_live(now: datetime | None = None) -> dict[str, Any]:
    """盘中现价:minute_watch 最新一拍 ⊕ 最新夜价 · 返回执 {n, written}."""
    from src.fetch.minute_watch import in_run_window

    n = now or now_cn()
    rec: dict[str, Any] = {"task": TASK_LIVE, "written": 0}
    if not in_run_window(n.time()):
        rec["skipped"] = "not_in_window"
        return rec
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT data_layer FROM intraday_analysis WHERE task_id = 'minute_watch' AND category = 'summary' "
                "AND created_at::date = %s ORDER BY created_at DESC LIMIT 1",
                (n.date(),),
            )
            row = cur.fetchone() or {}
        per = ((row.get("data_layer") or {}).get("per_code")) or {}
        codes = sorted(per)
        rec["n"] = len(codes)
        if not codes:
            return rec
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT DISTINCT ON (code) code, sweet_price, confirm_price, ignition_price, ignition_date, supports, "
                "atr20_pct, inputs_presence FROM stock_structure_price WHERE code = ANY(%s) AND asof_kind = 'night' "
                "ORDER BY code, asof DESC",
                (codes,),
            )
            nights = {str(r["code"]): dict(r) for r in cur.fetchall()}
        for code in codes:
            ng = nights.get(code)
            night = None
            if ng is not None:
                inp = ng.get("inputs_presence") or {}
                night = {
                    **ng,
                    "round_high": inp.get("round_high"),
                    "prior_high": inp.get("prior_high"),
                    "atr20_pct": _f(ng.get("atr20_pct")),
                }
            s = live_overlay(night, per[code] or {})
            try:
                with conn.transaction():
                    conn.execute(_SQL_INSERT, _row_params(n.date(), code, n, "live", s))
                rec["written"] += 1
            except Exception as e:  # noqa: BLE001
                logger.warning(f"{TASK_LIVE} · {code} 写失败 · {type(e).__name__}: {e!s:.120}")
        conn.commit()
    return rec


@scheduled_job(
    trigger="cron",
    operation="structure_price_night",
    trading_day_only=False,  # 开庭夜可落在假日(周日夜链给周一出计划)· 按最近数据日幂等重算
    day_of_week="*",
    hour=20,
    minute=6,
)
def job_structure_price_night() -> dict[str, Any]:
    """每晚 20:06 · 20:03 research_layer_fill 之后、20:08 证据包之前 · 夜价(DEC-289 W21)."""
    return run_structure_night()


@scheduled_job(
    trigger="cron",
    operation="structure_price_live",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-14",
    minute="*/5",
    second=40,
)
def job_structure_price_live() -> dict[str, Any]:
    """交易时段每 5 分钟(:40 秒 · 分钟盯盘那一拍之后)· 现结构价(DEC-289 W21)."""
    return run_structure_live()


__all__ = [
    "job_structure_price_live",
    "job_structure_price_night",
    "run_structure_live",
    "run_structure_night",
]
