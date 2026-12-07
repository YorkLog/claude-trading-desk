"""历史重建:用 `lhb_inst`(逐席位已核对全对)重建 `actions` 的席位归属(用户 2026-10-30 拍板 · 数据彻查 C3)

    uv run python scripts/rebuild_actions_from_lhb_inst.py --start 2026-06-05 --end 2026-10-30 --dry-run
    uv run python scripts/rebuild_actions_from_lhb_inst.py --start 2026-06-05 --end 2026-10-30

## 为什么

`lhb_writer.match_seat_to_seat_id` 原第 3 层前 8 字 ILIKE + LIMIT 1 把 95.5% 的营业部名落到「同券商那一个」(10-26~30 共 755 个名字),
`seats_for_actions` 又把同日同票「机构专用」多家并成一行。`lhb_inst` 从 2026-06-05 起有(早于它的 `actions` 不在重建面内 · 行不动)。

## 怎么重建(一天一个事务)

1. `lhb_inst` 当日行 → `lhb_writer.seats_from_inst_rows`(只留单日榜 · 三日累计额不进「席位 × 日」· `merge_seat_amounts` · 与 19:00 tushare 写入同一份)
2. 席位名 → `seat_id`:三层严格匹配(原名 · 别名 · `seat_key` 归一相等),认不出新建 `lhb_auto_*`(`--dry-run` 不建 · 只数)
3. **派生列保留**:`t1/t5/t20_return` 与 `*_status` 是**票 × 日**的值(现查 @10-20 同票 10 席同一个值)⇒ 按 (trade_date, stock_code) 从旧行带过来;
   `stage` / `theme` / `cohort_seat_ids` 同样按票日带(现查 @2026-10-30 全库 0 行有值 · 照带不丢)
4. 归因按新席位重算(`classify_attribution`);(票, 席位) 已存在的行就地 UPDATE(`action_id` 不变),多余的旧行 DELETE
   —— `actions` 无外键被引用(`lhb_writer` 头注)

## 破坏性操作的边界(铁律 46 ②)

- 🔴 **删除面 = 真处理过的票**:某票当日在 `lhb_inst` 没有单日榜席位 ⇒ 它的旧行**一行不动**,只在回执里计 `untouched_codes`
- 当日 `lhb_inst` 0 行 ⇒ 整日跳过;单日失败回滚那一天,其余照跑,回执标 `failed`
- `--dry-run` 只读:逐日印 新行数 / 就地更新 / 新增 / 待删 / 席位改挂 / 待新建席位 与样例
- 重建后 `refresh_tn_returns` 照常回填还没成熟的 T+N · `refresh_traders_l1_profile` 下次跑自然按新归属聚合
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from psycopg.rows import dict_row  # noqa: E402

from src.core.logging import get_logger  # noqa: E402
from src.db import actions as actions_db  # noqa: E402
from src.db.lhb_writer import (  # noqa: E402
    create_unknown_seat,
    load_seat_key_index,
    match_seat_to_seat_id,
    resolve_trader_id,
    seats_from_inst_rows,
)
from src.db.pool import db_session  # noqa: E402

logger = get_logger("fetch")

#: 票 × 日的派生列(换席位不变 · 从旧行带过来)
CARRY_COLS: tuple[str, ...] = (
    "stage",
    "theme",
    "t1_return",
    "t5_return",
    "t20_return",
    "t1_status",
    "t5_status",
    "t20_status",
)


def carry_fields(old_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """同一票日旧行 → 派生列(纯函数 · 每列取第一个非空 · T+N 是票 × 日的值 · `cohort_seat_ids` 取第一个非空数组)."""
    out: dict[str, Any] = dict.fromkeys(CARRY_COLS)
    out["cohort_seat_ids"] = []
    for r in old_rows:
        for k in CARRY_COLS:
            if out[k] is None and r.get(k) is not None:
                out[k] = r[k]
        if not out["cohort_seat_ids"] and r.get("cohort_seat_ids"):
            out["cohort_seat_ids"] = list(r["cohort_seat_ids"])
    return out


_SQL_UPSERT = """
INSERT INTO actions (trade_date, stock_code, seat_id, net_amount, buy_amount, sell_amount, trader_id,
    attribution_type, stage, theme, cohort_seat_ids, t1_return, t5_return, t20_return, t1_status, t5_status, t20_status)
VALUES (%(trade_date)s, %(stock_code)s, %(seat_id)s, %(net_amount)s, %(buy_amount)s, %(sell_amount)s, %(trader_id)s,
    %(attribution_type)s, %(stage)s, %(theme)s, %(cohort_seat_ids)s, %(t1_return)s, %(t5_return)s, %(t20_return)s,
    %(t1_status)s, %(t5_status)s, %(t20_status)s)
ON CONFLICT (trade_date, stock_code, seat_id) DO UPDATE SET
    net_amount = EXCLUDED.net_amount, buy_amount = EXCLUDED.buy_amount, sell_amount = EXCLUDED.sell_amount,
    trader_id = EXCLUDED.trader_id, attribution_type = EXCLUDED.attribution_type,
    stage = COALESCE(EXCLUDED.stage, actions.stage), theme = COALESCE(EXCLUDED.theme, actions.theme),
    t1_return = COALESCE(EXCLUDED.t1_return, actions.t1_return), t5_return = COALESCE(EXCLUDED.t5_return, actions.t5_return),
    t20_return = COALESCE(EXCLUDED.t20_return, actions.t20_return), t1_status = COALESCE(EXCLUDED.t1_status, actions.t1_status),
    t5_status = COALESCE(EXCLUDED.t5_status, actions.t5_status), t20_status = COALESCE(EXCLUDED.t20_status, actions.t20_status)
"""


def run_day(
    conn: Any, d: _dt.date, *, dry_run: bool, key_index: dict[str, tuple[str, bool]]
) -> dict[str, Any]:
    """一个交易日(调用方给事务)→ 回执."""
    res: dict[str, Any] = {
        "trade_date": d.isoformat(),
        "inst_rows": 0,
        "new_rows": 0,
        "updated": 0,
        "inserted": 0,
        "to_delete": 0,
        "seats_to_create": 0,
        "untouched_codes": 0,
        "samples": [],
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, exalter, buy, sell, reason FROM lhb_inst WHERE trade_date = %s", (d,)
        )
        inst = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT a.action_id, a.stock_code, a.seat_id, s.seat_name, a.stage, a.theme, a.cohort_seat_ids, "
            "a.t1_return, a.t5_return, a.t20_return, a.t1_status, a.t5_status, a.t20_status "
            "FROM actions a LEFT JOIN seats s ON s.seat_id = a.seat_id WHERE a.trade_date = %s",
            (d,),
        )
        old = [dict(r) for r in cur.fetchall()]
    res["inst_rows"] = len(inst)
    if not inst:
        res["skipped"] = "lhb_inst 当日 0 行"
        return res
    seats_by_code = seats_from_inst_rows(inst)
    old_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in old:
        old_by_code[str(r["stock_code"])].append(r)
    res["untouched_codes"] = len(set(old_by_code) - set(seats_by_code))
    with conn.cursor(row_factory=dict_row) as cur:
        for code, seats in seats_by_code.items():
            carry = carry_fields(old_by_code.get(code) or [])
            old_ids = {str(r["seat_id"]): r for r in old_by_code.get(code) or []}
            kept: set[str] = set()
            for seat in seats:
                name = str(seat["seat_name"])
                seat_id, gathering = match_seat_to_seat_id(conn, name, key_index)
                if seat_id is None:
                    res["seats_to_create"] += 1
                    if dry_run:
                        res["new_rows"] += 1
                        res["inserted"] += 1
                        continue
                    seat_id = create_unknown_seat(name)
                    gathering = False
                    key_index_key = _seat_key(name)
                    key_index[key_index_key] = (str(seat_id), False)
                seat_id = str(seat_id)
                kept.add(seat_id)
                res["new_rows"] += 1
                res["updated" if seat_id in old_ids else "inserted"] += 1
                if dry_run:
                    continue
                trader_id = resolve_trader_id(conn, seat_id)
                buy, sell = float(seat["buy"]), float(seat["sell"])
                cur.execute(
                    _SQL_UPSERT,
                    {
                        **carry,
                        "trade_date": d,
                        "stock_code": code,
                        "seat_id": seat_id,
                        "net_amount": buy - sell,
                        "buy_amount": buy if buy > 0 else None,
                        "sell_amount": sell if sell > 0 else None,
                        "trader_id": trader_id,
                        "attribution_type": actions_db.classify_attribution(
                            trader_id=trader_id, is_gathering_place=gathering
                        ),
                    },
                )
            stale = [r for sid, r in old_ids.items() if sid not in kept]
            res["to_delete"] += len(stale)
            if stale and len(res["samples"]) < 3:
                res["samples"].append(
                    f"{code}:旧挂 {str(stale[0].get('seat_name'))[:24]} · 新 {[s['seat_name'][:24] for s in seats][:2]}"
                )
            if stale and not dry_run:
                cur.execute(
                    "DELETE FROM actions WHERE action_id = ANY(%s)",
                    ([r["action_id"] for r in stale],),
                )
    return res


def _seat_key(name: str) -> str:
    from src.db.lhb_pg import seat_key

    return seat_key(name)


def run(start: _dt.date, end: _dt.date, *, dry_run: bool) -> dict[str, Any]:
    total: dict[str, Any] = {"dry_run": dry_run, "days": [], "failed": []}
    with db_session() as conn:
        key_index = load_seat_key_index(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT DISTINCT trade_date FROM lhb_inst WHERE trade_date BETWEEN %s AND %s ORDER BY 1",
                (start, end),
            )
            days = [r["trade_date"] for r in cur.fetchall()]
        conn.commit()  # 收掉上面 SELECT 开的事务 ⇒ 下面每个 transaction() 才是真事务,不是保存点
        for d in days:
            try:
                with conn.transaction():
                    res = run_day(conn, d, dry_run=dry_run, key_index=key_index)
                total["days"].append(res)
                print(json.dumps(res, ensure_ascii=False))
            except Exception as e:  # noqa: BLE001 · 单日失败回滚那一天(如实记)
                logger.warning(f"rebuild_actions · {d} 失败 · {type(e).__name__}: {e!s:.200}")
                total["failed"].append(f"{d}:{type(e).__name__}")
        conn.commit()
    return total


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", required=True, type=_dt.date.fromisoformat)
    ap.add_argument("--end", required=True, type=_dt.date.fromisoformat)
    ap.add_argument("--dry-run", action="store_true", help="只读 · 逐日印变化 · 不写 · 不建席位")
    a = ap.parse_args()
    t = run(a.start, a.end, dry_run=a.dry_run)
    days = t["days"]
    print(
        f"合计 {len(days)} 日 · 新行 {sum(x['new_rows'] for x in days)} · 就地更新 {sum(x['updated'] for x in days)} · "
        f"新增 {sum(x['inserted'] for x in days)} · 删 {sum(x['to_delete'] for x in days)} · "
        f"新建席位 {sum(x['seats_to_create'] for x in days)} · 失败 {t['failed']} · dry_run={t['dry_run']}"
    )
    return 1 if t["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
