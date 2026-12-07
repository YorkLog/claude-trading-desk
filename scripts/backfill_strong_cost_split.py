"""历史回算:`stock_game_state_daily` 强手成本带 ‖ 筹码均价带拆开(用户 2026-10-30 拍板 · 数据彻查 C1 · 迁移 0322 之后跑)

    uv run python scripts/backfill_strong_cost_split.py --start 2026-09-29 --end 2026-10-30 --dry-run
    uv run python scripts/backfill_strong_cost_split.py --start 2026-09-29 --end 2026-10-30

## 算什么(全部从行里已有的 JSON 还原 · 零取数 · 零配额)

旧行 `strong_cost_sources` 里七个键都在 ⇒ 按 `game_state.split_cost_sources` 拆:

| 列 | 怎么算 |
|---|---|
| `strong_cost_mid/lo/hi` · `px_vs_strong_cost_pct` · `strong_cost_sources` | 只留五家真来源重算 · 没有 ⇒ NULL |
| `chip_cost_mid/lo/hi` · `px_vs_chip_cost_pct` | `chip_weight_avg` / `chip_cost50` 算 |
| `pullback_support` / `_kind` / `_parts` | `strong_cost_hi` 候选换成真上沿(没有就去掉)后重选最近一档 |
| `sig_basis.distribute.above_strong_cost_1board` · `distribute_sig` | 第一条按真强手重判(没有 ⇒ None)· 签名按 `game_state.signature` 重算 |
| `stock_structure_price` 夜价行(同日同票)| `supports` 的 `strong_cost` 档换真下沿或去掉 · `stop_anchors` · `inputs_presence.stop_anchor_pref` 重算(`--skip-structure` 可不动)|

`close` 取 `pullback_support_parts.close`(写入时的收盘),缺则 `daily_quotes`;都没有 ⇒ `px_vs_*` 写 NULL。

## 幂等 · 安全(铁律 46 ②)

- 🔴 **重跑不毁筹码带**:第二遍旧 JSON 里已没有筹码键 ⇒ 筹码四列保持原值(`recompute_row` 单测钉)
- 不删行,只 UPDATE 这些列 · 每个交易日一个事务 · 单日失败只跳过那一天并在回执标 `failed`
- `--dry-run` 只读:逐日印会变多少行(强手转 NULL · 回踩支撑换档 · 派发签名翻面)与样例,不写任何东西
- 不重算 `retail_absorb` 等其余列;`computed_at` 不动(这不是重跑 19:57 job)
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from psycopg.rows import dict_row  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

from src.analytics.structure_price import _stop_rows, preferred_stop_anchor  # noqa: E402
from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.game_state import (  # noqa: E402
    CHIP_COST_SOURCES,
    board_pct,
    pullback_support,
    px_vs_cost_pct,
    signature,
    split_cost_sources,
    strong_cost_band,
)

logger = get_logger("fetch")

#: `pullback_support_parts` 里不是候选价的键(`compute_stock_rows` 同一份)
_PARTS_NOT_CAND = frozenset({"close", "ret_20d_pct", "vol5_over_vol20"})


def _jobj(v: Any) -> dict[str, Any]:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return {}
    return dict(v) if isinstance(v, dict) else {}


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def recompute_row(row: dict[str, Any], close_fallback: float | None = None) -> dict[str, Any]:
    """一行旧值 → 要写回的列(纯函数)· 见模块头表.

    `row` 要带:code · strong_cost_sources · chip_cost_mid/lo/hi · px_vs_chip_cost_pct · pullback_support_parts · sig_basis ·
    distribute_sig · pullback_support · pullback_support_kind。
    """
    src = {k: _f(v) for k, v in _jobj(row.get("strong_cost_sources")).items()}
    parts = _jobj(row.get("pullback_support_parts"))
    close = _f(parts.get("close")) or close_fallback
    strong_src, chip_src = split_cost_sources(src)
    mid, lo, hi = strong_cost_band(strong_src)
    out: dict[str, Any] = {
        "strong_cost_mid": mid,
        "strong_cost_lo": lo,
        "strong_cost_hi": hi,
        "strong_cost_sources": {k: v for k, v in strong_src.items() if v is not None},
        "px_vs_strong_cost_pct": px_vs_cost_pct(close, mid),
    }
    # 🔴 幂等:第二遍旧 JSON 已没有筹码键 ⇒ 筹码四列保持原值(不拿空值覆盖)
    if any(k in src for k in CHIP_COST_SOURCES):
        c_mid, c_lo, c_hi = strong_cost_band(chip_src)
        out.update(
            chip_cost_mid=c_mid,
            chip_cost_lo=c_lo,
            chip_cost_hi=c_hi,
            px_vs_chip_cost_pct=px_vs_cost_pct(close, c_mid),
        )
    else:
        for k in ("chip_cost_mid", "chip_cost_lo", "chip_cost_hi", "px_vs_chip_cost_pct"):
            out[k] = _f(row.get(k))
    # 回踩支撑:强手带上沿候选只认真来源
    cands = {
        k: _f(v)
        for k, v in parts.items()
        if k not in _PARTS_NOT_CAND and k != "strong_cost_hi" and v is not None
    }
    if hi is not None:
        cands["strong_cost_hi"] = hi
    if parts:
        sup_px, sup_kind = pullback_support(close, cands)
        out["pullback_support"] = sup_px
        out["pullback_support_kind"] = sup_kind
        out["pullback_support_parts"] = {
            **{k: v for k, v in parts.items() if k in _PARTS_NOT_CAND},
            **cands,
        }
    else:
        out["pullback_support"] = _f(row.get("pullback_support"))
        out["pullback_support_kind"] = row.get("pullback_support_kind")
        out["pullback_support_parts"] = parts
    # 派发签名第一条
    basis = _jobj(row.get("sig_basis"))
    d_conds = dict(basis.get("distribute") or {})
    if "above_strong_cost_1board" in d_conds or basis:
        board = _f(basis.get("board_pct")) or board_pct(str(row.get("code") or ""))
        pv = out["px_vs_strong_cost_pct"]
        d_conds["above_strong_cost_1board"] = None if pv is None else pv > board
        basis["distribute"] = d_conds
        out["sig_basis"] = basis
        out["distribute_sig"] = signature(d_conds)
    else:
        out["sig_basis"] = basis
        out["distribute_sig"] = row.get("distribute_sig")
    return out


def recompute_night_structure(
    row: dict[str, Any], strong_lo: float | None, close: float | None
) -> dict[str, Any]:
    """夜价行 → 新 `supports` / `stop_anchors` / `inputs_presence`(纯函数):`strong_cost` 档换真下沿或去掉."""
    raw = row.get("supports")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    sup = [dict(s) for s in (raw or []) if str(s.get("kind")) != "strong_cost"]
    if strong_lo is not None:
        sup.append({"kind": "strong_cost", "price": round(strong_lo, 3)})
    inp = _jobj(row.get("inputs_presence"))
    inp["strong_cost_lo"] = strong_lo is not None
    inp["stop_anchor_pref"] = preferred_stop_anchor(close, sup)
    return {
        "supports": sup,
        "stop_anchors": _stop_rows(close, sup, _f(row.get("atr20_pct"))),
        "inputs_presence": inp,
    }


_SQL_GAME = """
SELECT g.code, g.strong_cost_mid, g.strong_cost_lo, g.strong_cost_hi, g.strong_cost_sources, g.px_vs_strong_cost_pct,
       g.chip_cost_mid, g.chip_cost_lo, g.chip_cost_hi, g.px_vs_chip_cost_pct,
       g.pullback_support, g.pullback_support_kind, g.pullback_support_parts, g.sig_basis, g.distribute_sig,
       q.close AS q_close
  FROM stock_game_state_daily g
  LEFT JOIN daily_quotes q ON q.code = g.code AND q.trade_date = g.trade_date
 WHERE g.trade_date = %s
"""

_SQL_UPDATE_GAME = """
UPDATE stock_game_state_daily SET
    strong_cost_mid = %(strong_cost_mid)s, strong_cost_lo = %(strong_cost_lo)s, strong_cost_hi = %(strong_cost_hi)s,
    strong_cost_sources = %(strong_cost_sources)s, px_vs_strong_cost_pct = %(px_vs_strong_cost_pct)s,
    chip_cost_mid = %(chip_cost_mid)s, chip_cost_lo = %(chip_cost_lo)s, chip_cost_hi = %(chip_cost_hi)s,
    px_vs_chip_cost_pct = %(px_vs_chip_cost_pct)s,
    pullback_support = %(pullback_support)s, pullback_support_kind = %(pullback_support_kind)s,
    pullback_support_parts = %(pullback_support_parts)s, sig_basis = %(sig_basis)s, distribute_sig = %(distribute_sig)s
 WHERE trade_date = %(trade_date)s AND code = %(code)s
"""


def run_day(conn: Any, d: _dt.date, *, dry_run: bool, skip_structure: bool) -> dict[str, Any]:
    """一个交易日(调用方给事务)→ 回执."""
    res: dict[str, Any] = {
        "trade_date": d.isoformat(),
        "rows": 0,
        "strong_to_null": 0,
        "strong_real": 0,
        "support_changed": 0,
        "dist_sig_flip": 0,
        "structure_rows": 0,
        "structure_changed": 0,
        "samples": [],
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_GAME, (d,))
        rows = [dict(r) for r in cur.fetchall()]
    new_lo: dict[str, float | None] = {}
    closes: dict[str, float | None] = {}
    for r in rows:
        code = str(r["code"])
        close_q = _f(r.get("q_close"))
        out = recompute_row(r, close_fallback=close_q)
        res["rows"] += 1
        new_lo[code] = out["strong_cost_lo"]
        closes[code] = _f(_jobj(r.get("pullback_support_parts")).get("close")) or close_q
        if out["strong_cost_mid"] is None and r.get("strong_cost_mid") is not None:
            res["strong_to_null"] += 1
            if len(res["samples"]) < 3:
                res["samples"].append(
                    f"{code} 强手中 {r.get('strong_cost_mid')} → NULL · 筹码中 {out['chip_cost_mid']}"
                )
        if out["strong_cost_mid"] is not None:
            res["strong_real"] += 1
        if out["pullback_support_kind"] != r.get("pullback_support_kind"):
            res["support_changed"] += 1
        if out["distribute_sig"] != r.get("distribute_sig"):
            res["dist_sig_flip"] += 1
        if not dry_run:
            conn.execute(
                _SQL_UPDATE_GAME,
                {
                    **out,
                    "trade_date": d,
                    "code": code,
                    "strong_cost_sources": Jsonb(out["strong_cost_sources"]),
                    "pullback_support_parts": Jsonb(out["pullback_support_parts"]),
                    "sig_basis": Jsonb(out["sig_basis"]),
                },
            )
    if skip_structure or not rows:
        return res
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date, code, asof, supports, atr20_pct, inputs_presence FROM stock_structure_price "
            "WHERE trade_date = %s AND asof_kind = 'night'",
            (d,),
        )
        nights = [dict(r) for r in cur.fetchall()]
    for ng in nights:
        code = str(ng["code"])
        if code not in new_lo:
            continue  # 这只这天没有博弈行 ⇒ 不知道真来源 · 不动
        res["structure_rows"] += 1
        s = recompute_night_structure(ng, new_lo[code], closes.get(code))
        if s["supports"] != (ng.get("supports") or []):
            res["structure_changed"] += 1
        if not dry_run:
            conn.execute(
                "UPDATE stock_structure_price SET supports = %s, stop_anchors = %s, inputs_presence = %s "
                "WHERE trade_date = %s AND code = %s AND asof = %s",
                (
                    Jsonb(s["supports"]),
                    Jsonb(s["stop_anchors"]),
                    Jsonb(s["inputs_presence"]),
                    d,
                    code,
                    ng["asof"],
                ),
            )
    return res


def run(
    start: _dt.date, end: _dt.date, *, dry_run: bool, skip_structure: bool = False
) -> dict[str, Any]:
    total: dict[str, Any] = {"dry_run": dry_run, "days": [], "failed": []}
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT DISTINCT trade_date FROM stock_game_state_daily WHERE trade_date BETWEEN %s AND %s ORDER BY 1",
                (start, end),
            )
            days = [r["trade_date"] for r in cur.fetchall()]
        conn.commit()  # 收掉上面 SELECT 开的事务 ⇒ 下面每个 transaction() 才是真事务,不是保存点
        for d in days:
            try:
                with conn.transaction():
                    res = run_day(conn, d, dry_run=dry_run, skip_structure=skip_structure)
                total["days"].append(res)
                print(json.dumps(res, ensure_ascii=False))
            except Exception as e:  # noqa: BLE001 · 单日失败只跳过那一天(如实记)
                logger.warning(
                    f"backfill_strong_cost_split · {d} 失败 · {type(e).__name__}: {e!s:.200}"
                )
                total["failed"].append(f"{d}:{type(e).__name__}")
        conn.commit()
    return total


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", required=True, type=_dt.date.fromisoformat)
    ap.add_argument("--end", required=True, type=_dt.date.fromisoformat)
    ap.add_argument("--dry-run", action="store_true", help="只读 · 逐日印会变多少行 · 不写")
    ap.add_argument(
        "--skip-structure", action="store_true", help="不动 stock_structure_price 夜价行"
    )
    a = ap.parse_args()
    t = run(a.start, a.end, dry_run=a.dry_run, skip_structure=a.skip_structure)
    days = t["days"]
    print(
        f"合计 {len(days)} 日 · 行 {sum(x['rows'] for x in days)} · 真强手 {sum(x['strong_real'] for x in days)} · "
        f"转 NULL {sum(x['strong_to_null'] for x in days)} · 回踩支撑换档 {sum(x['support_changed'] for x in days)} · "
        f"派发签名翻面 {sum(x['dist_sig_flip'] for x in days)} · 夜价行改 {sum(x['structure_changed'] for x in days)} · "
        f"失败 {t['failed']} · dry_run={t['dry_run']}"
    )
    return 1 if t["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
