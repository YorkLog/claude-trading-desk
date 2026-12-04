"""复权因子接缝重定基 —— DEC-230 切换提前于历史回补留下的桥(2026-09-19 · 一次性 · 周一真回补后自然消失)

## 病(2026-09-19 现查)

09-17 晚用户拍板提前切换后,09-18 起 `daily_quotes.adj_factor` 由 iFinD 写(= 后复权收盘 ÷ 原价收盘),
而 09-17 及之前的历史行仍是 tushare 基数;两者**按码差一个常数倍**(600018 ×9.84 · 北交所多只 ×0.001~0.05)。
`daily_quotes_qfq` 以「该码最新一行的因子」做分母 ⇒ 基数不同的码,**全部历史前复权价整段错倍**:
5,561 只里 **1,376 只** `|f(09-18)/f(09-17) − 1| > 0.5%`,其中「像真除权」(原价大跳 ∧ 前复权连续)**0 只**;
`issue_verify` 09-18 起把已结 `ISSUE-0831D` 报成「疑似回归」—— 判据没错,是接缝真的裂了。
DEC-230 §6 原话(略);切换提前了,回补(`ifind_eod.backfill_adj_factor`)
要等周一 00:00 行情池配额 ⇒ 这中间的周日夜链 / 周一盘前会拿错倍的前复权价算 MA20 / pre5 / 追高档。

## 桥(零 API · 纯算术)

接缝日 D = 该码第一条 `source_vendor='ifind'` 行;P = D 之前最近一条非 ifind 且有因子的行。
ratio = f(D) / f(P)。只对 **|ratio − 1| > 0.5% ∧ 不像真除权**(真除权 = 原价跳 >12% ∧ ratio×原价比 ≈ 1)的码,
把 **D 之前的全部非 ifind 历史行** `adj_factor *= ratio`(先整码备份到 `adj_factor_bridge_backup`)。
数学上等价于把历史链的基数换成 iFinD 的:qfq(hist) = close × f_old×ratio / f_ifind(D) = close × f_old / f(P),
与切换前的前复权价逐位一致,接缝处连续。周一 `backfill_adj_factor` 用真 iFinD 因子覆盖全史后本桥自然消失;
备份表留着,`--rollback` 可整段还原。

用法:
    uv run python scripts/rebase_adj_factor_seam.py              # dry-run:列码数 / 行数 / 样例,不写
    uv run python scripts/rebase_adj_factor_seam.py --apply      # 备份 + 写 + 写后复核(接缝码应归 0)
    uv run python scripts/rebase_adj_factor_seam.py --rollback   # 按备份表还原(只还原本桥改过的行)
退出码:0 = 完成 · 1 = 库面前提不成立(没有 ifind 行 / 备份表已有未回滚记录却又 --apply 等)
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.db.pool import db_session  # noqa: E402


def _one(conn: Any, sql: str, params: Any = None) -> dict[str, Any]:
    """单行查询 → dict(查不到就抛,不让 None 静默流下去)."""
    row = (
        conn.execute(sql, params).fetchone() if params is not None else conn.execute(sql).fetchone()
    )
    if row is None:
        raise RuntimeError(f"expected one row: {sql[:60]}")
    return dict(row)


#: 基数差多少才算接缝(tushare 与 iFinD 同基数的码,因子差在浮点尾数级)
RATIO_TOL = 0.005
#: 「像真除权」= 原价跳超过这个幅度 ∧ 乘上 ratio 后前复权仍连续 —— 那是真事件,不是基数
REAL_EVENT_RAW_MOVE = 0.12
REAL_EVENT_QFQ_GAP = 0.12
BACKUP_TABLE = "adj_factor_bridge_backup"

_SQL_SEAM = """
WITH d AS (
    SELECT code, min(trade_date) AS seam_day
      FROM daily_quotes WHERE source_vendor = 'ifind' AND adj_factor IS NOT NULL
     GROUP BY code
), p AS (
    SELECT d.code, d.seam_day, max(q.trade_date) AS prev_day
      FROM d JOIN daily_quotes q ON q.code = d.code AND q.trade_date < d.seam_day
     WHERE q.adj_factor IS NOT NULL AND q.source_vendor IS DISTINCT FROM 'ifind'
     GROUP BY d.code, d.seam_day
)
SELECT p.code, p.seam_day, p.prev_day,
       a.adj_factor AS f_seam, b.adj_factor AS f_prev, a.close AS c_seam, b.close AS c_prev,
       a.adj_factor / NULLIF(b.adj_factor, 0) AS ratio
  FROM p
  JOIN daily_quotes a ON a.code = p.code AND a.trade_date = p.seam_day
  JOIN daily_quotes b ON b.code = p.code AND b.trade_date = p.prev_day
 WHERE b.adj_factor > 0 AND a.close > 0 AND b.close > 0
"""

_SQL_NON_IFIND_AFTER_SEAM = """
SELECT count(*) FROM daily_quotes q
 WHERE q.code = %(code)s AND q.trade_date >= %(seam)s AND q.source_vendor IS DISTINCT FROM 'ifind'
"""


def classify(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """→ (要重定基的码, 像真除权而跳过的码)· 纯函数,便于测试."""
    todo: list[dict[str, Any]] = []
    real: list[dict[str, Any]] = []
    for r in rows:
        ratio = float(r["ratio"])
        if abs(ratio - 1.0) <= RATIO_TOL:
            continue
        raw_move = float(r["c_seam"]) / float(r["c_prev"]) - 1.0
        qfq_gap = abs(ratio * float(r["c_seam"]) / float(r["c_prev"]) - 1.0)
        rec = {**r, "ratio": ratio, "raw_move": raw_move, "qfq_gap": qfq_gap}
        if abs(raw_move) > REAL_EVENT_RAW_MOVE and qfq_gap < REAL_EVENT_QFQ_GAP:
            real.append(rec)
        else:
            todo.append(rec)
    return todo, real


def _ensure_backup_table(conn: Any) -> None:
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {BACKUP_TABLE} ("
        " code text NOT NULL, trade_date date NOT NULL, adj_factor_old numeric NOT NULL,"
        " ratio numeric NOT NULL, applied_at timestamptz NOT NULL DEFAULT now(),"
        " rolled_back_at timestamptz, PRIMARY KEY (code, trade_date))"
    )
    conn.execute(
        f"COMMENT ON TABLE {BACKUP_TABLE} IS "
        "'2026-09-19 复权因子接缝桥备份(scripts/rebase_adj_factor_seam.py)· 周一 iFinD 全史回补后可 DROP'"
    )


def run(*, apply: bool) -> int:
    with db_session() as conn:
        rows = [dict(r) for r in conn.execute(_SQL_SEAM).fetchall()]
    if not rows:
        print("库里没有 ifind 因子行 ⇒ 没有接缝,无事可做")
        return 1
    todo, real = classify(rows)
    seam_days = sorted({str(r["seam_day"]) for r in rows})
    print(
        f"有 ifind 因子的码 {len(rows)} · 接缝日 {seam_days} · 基数不同 {len(todo)} · 像真除权跳过 {len(real)}"
    )
    for r in real[:10]:
        print(f"  ⏭ 真除权样 {r['code']} ratio={r['ratio']:.4f} 原价 {r['c_prev']}→{r['c_seam']}")
    if not todo:
        print("接缝已连续(ratio 全在容差内)⇒ 无需重定基")
        return 0
    todo.sort(key=lambda r: abs(r["ratio"] - 1.0), reverse=True)
    for r in todo[:8]:
        print(
            f"  • {r['code']} ratio={r['ratio']:.4f} f_prev={r['f_prev']} f_seam={r['f_seam']} "
            f"原价 {r['c_prev']}→{r['c_seam']}({r['raw_move'] * 100:+.1f}%)"
        )

    with db_session() as conn:
        codes = [r["code"] for r in todo]
        n_rows = _one(
            conn,
            "SELECT count(*) AS n FROM daily_quotes WHERE code = ANY(%s) AND adj_factor IS NOT NULL "
            "AND source_vendor IS DISTINCT FROM 'ifind' AND trade_date < %s",
            (codes, min(r["seam_day"] for r in todo)),
        )
        print(f"将重定基的历史行 ≈ {n_rows['n']:,}(码 {len(codes)})")
        # 前提:接缝之后不能再有非 ifind 行(否则「历史链」的边界不清)
        mixed = [
            r["code"]
            for r in todo
            if _one(conn, _SQL_NON_IFIND_AFTER_SEAM, {"code": r["code"], "seam": r["seam_day"]})[
                "count"
            ]
            > 0
        ]
        if mixed:
            print(
                f"🔴 {len(mixed)} 只码在接缝之后仍有非 ifind 行(链边界不清)⇒ 跳过它们:{mixed[:10]}"
            )
            todo = [r for r in todo if r["code"] not in set(mixed)]
        if not apply:
            print("dry-run 结束(未写库)· 要写:--apply")
            return 0
        _ensure_backup_table(conn)
        already = _one(
            conn,
            f"SELECT count(DISTINCT code) AS n FROM {BACKUP_TABLE} WHERE rolled_back_at IS NULL",
        )["n"]
        if already:
            print(f"🔴 备份表已有 {already} 只码未回滚的记录 —— 先 --rollback 再 --apply,不叠加")
            return 1
        updated = 0
        for r in todo:
            conn.execute(
                f"INSERT INTO {BACKUP_TABLE} (code, trade_date, adj_factor_old, ratio) "
                "SELECT code, trade_date, adj_factor, %(ratio)s::numeric FROM daily_quotes "
                "WHERE code = %(code)s AND trade_date < %(seam)s AND adj_factor IS NOT NULL "
                "AND source_vendor IS DISTINCT FROM 'ifind'",
                {"code": r["code"], "seam": r["seam_day"], "ratio": r["ratio"]},
            )
            cur = conn.execute(
                "UPDATE daily_quotes SET adj_factor = round(adj_factor * %(ratio)s::numeric, 10) "
                "WHERE code = %(code)s AND trade_date < %(seam)s AND adj_factor IS NOT NULL "
                "AND source_vendor IS DISTINCT FROM 'ifind'",
                {"code": r["code"], "seam": r["seam_day"], "ratio": r["ratio"]},
            )
            updated += max(cur.rowcount or 0, 0)
        print(f"已写 {updated:,} 行(备份在 {BACKUP_TABLE})")

    # 写后复核:接缝码应归 0,ISSUE-0831D 判据应回真
    with db_session() as conn:
        rows2 = [dict(r) for r in conn.execute(_SQL_SEAM).fetchall()]
        todo2, _ = classify(rows2)
        ok_0831d = _one(
            conn,
            "SELECT count(*)=0 AS ok FROM (WITH r AS (SELECT code, close, LAG(close) OVER (PARTITION BY code "
            "ORDER BY trade_date) AS pc FROM daily_quotes_qfq WHERE trade_date >= CURRENT_DATE - 60 AND close IS NOT NULL) "
            "SELECT 1 FROM r WHERE pc > 0 AND abs(close/pc - 1) > 0.31 AND code NOT IN (SELECT code FROM stocks WHERE "
            "list_date >= CURRENT_DATE - 90 OR delist_date IS NOT NULL OR name LIKE '%%退%%' OR name ~ '^[NC]')) x",
        )["ok"]
        print(
            f"写后复核:基数不同的码 {len(todo2)}(应 0)· ISSUE-0831D 判据 {'✅ 真' if ok_0831d else '🔴 仍假'}"
        )
        return 0 if (not todo2 and ok_0831d) else 1


def rollback() -> int:
    with db_session() as conn:
        exists = _one(conn, "SELECT to_regclass(%s) IS NOT NULL AS ok", (BACKUP_TABLE,))["ok"]
        if not exists:
            print("没有备份表,无可回滚")
            return 1
        cur = conn.execute(
            f"UPDATE daily_quotes q SET adj_factor = b.adj_factor_old FROM {BACKUP_TABLE} b "
            "WHERE b.code = q.code AND b.trade_date = q.trade_date AND b.rolled_back_at IS NULL"
        )
        n = max(cur.rowcount or 0, 0)
        conn.execute(
            f"UPDATE {BACKUP_TABLE} SET rolled_back_at = now() WHERE rolled_back_at IS NULL"
        )
        print(f"已按备份还原 {n:,} 行")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="写库(默认 dry-run)")
    ap.add_argument("--rollback", action="store_true", help="按备份表还原")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.rollback:
        return rollback()
    return run(apply=args.apply)


if __name__ == "__main__":
    _ = date  # 保留类型引用(dict 行里的 date 值直接打印)
    raise SystemExit(main())
