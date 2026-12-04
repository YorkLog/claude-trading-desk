"""回放博弈状态表(DEC-261 批 3 后半 · 2026-10-02)· 市场级 / 票级 · 按交易日逐日重算(幂等 upsert · 只写本表).

    uv run python scripts/replay_game_state.py --level market --start 2026-09-10 --end 2026-09-30
    uv run python scripts/replay_game_state.py --level stock  --start 2026-09-29 --end 2026-09-30
    uv run python scripts/replay_game_state.py --level both   --start 2026-09-29 --end 2026-09-30 --json

交易日历取 `daily_quotes` 的 DISTINCT trade_date(与 job 的 `resolve_trade_date` 同源)。
票级回放的宇宙按**各日**现查(`load_universe(td)`:候选面 ∪ 持仓 ∪ 方向 key_stocks ∪ 主线页成员),所以
历史日的宇宙是「那天的桌面」而不是今天的 —— 验收数(002487 09-29 有效换手)要那天它在桌上才算得出。
市场级回放顺带印国家队格(nt_flow / nt_return)逐日,供「该窗口应为无回归」核。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.db.pool import db_session  # noqa: E402
from src.fetch.game_state import run_market_game_state, run_stock_game_state  # noqa: E402


def trade_days(start: date, end: date) -> list[date]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date BETWEEN %s AND %s ORDER BY 1",
            (start, end),
        ).fetchall()
    return [r["trade_date"] for r in rows]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", choices=("market", "stock", "both"), default="market")
    ap.add_argument("--start", required=True, type=date.fromisoformat)
    ap.add_argument("--end", required=True, type=date.fromisoformat)
    ap.add_argument("--json", action="store_true", help="每日结果打 JSON 行(默认一行摘要)")
    args = ap.parse_args()
    days = trade_days(args.start, args.end)
    if not days:
        print(f"[replay] {args.start}~{args.end} 无交易日")
        return 1
    for td in days:
        out: dict[str, object] = {"trade_date": td.isoformat()}
        if args.level in ("market", "both"):
            m = run_market_game_state(td)
            out["market"] = m
            if not args.json:
                print(
                    f"{td} 市场级 {m.get('regime_label') or '不定段'} · "
                    f"换手分位 {m.get('eff_turnover_pctile_60d')} · 机构接盘 {m.get('block_inst_take_ratio')} · "
                    f"宽基 ETF {m.get('passive_broad_yuan')} · 国家队 {m.get('nt_flow_yuan')} 回归={m.get('nt_return')}"
                    + (f" · ⚠ {m['error']}" if m.get("error") else "")
                )
        if args.level in ("stock", "both"):
            s = run_stock_game_state(td)
            out["stock"] = s
            if not args.json:
                print(
                    f"{td} 票级 宇宙 {s.get('universe')} 写 {s.get('rows')} · basis {s.get('eff_float_basis')} · "
                    f"签名 {s.get('signatures')}" + (f" · ⚠ {s['error']}" if s.get("error") else "")
                )
        if args.json:
            print(json.dumps(out, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(main())
