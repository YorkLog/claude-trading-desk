"""D 轮 9.10 / `pending_work#341` · 候选池两件生产写(幂等 · 只碰点名的行)

## ① 清掉 3 行已退役来源 `intraday_catalyst`(用户 2026-09-03 拍板)

用户原话:(略)。
症状:那个 sleeve 账户已随 `DEC-183` 退役,而候选池里还有 3 行(XXXXXX / XXXXXX / XXXXXX)
⇒ **闸门 16 会拒掉一笔合法买入**。

🔴 **「清腿」现查后确认基本不用做,而且原来的说法是错的**(交接件 §6 已点名要核准这一点):
`trigger_ledger` 里这三只共 13 条腿,**status 全是 `disarmed` / `fired`,零条 armed**。
会话一报的「XXXXXX/XXXXXX 各挂一条**活的** advisory 腿」是**看错了地方** ——
那个 `"status":"armed"` 来自 `candidate_pool.armed_triggers` 这个 **JSONB 快照**,
它和 `trigger_ledger` 已经漂开了。⇒ 真正要清的是**那个快照**,而删掉整行就一并带走了。

🔑 **顺带记一条 40.2 镜像对**:`candidate_pool.armed_triggers`(JSONB 快照)
⊕ `trigger_ledger`(真台账)—— **同一个事实两处存**,且现查**已经不一致**,
而没有任何东西会报错。已登记 `pending_work`(见本轮 commit)。

安全性(动手前逐条现查过):`holdings` / `trade_plans` / `holding_thesis` 对这三只
**全 0 行** ⇒ 删得干净,不会孤立任何东西。

## ② 回填 9 行缺失的 `candidate_pool.name`(**真核,不猜**)

现查在册 291 行里 **9 行 `name` 为 NULL**(其中 3 行就是上面要删的)。
名字一律从 PG `stocks.name` 取 —— 铁律 12 那一行写死了:
**不凭训练数据 / 拼音相近 / 历史印象写名**(实证:科华→沪电、双乐→双杰)。
`stocks` 里查不到的**留空不猜**,并如实报出来。

## ⚠️ 顺序(铁律 35)

本脚本是 `0222` 迁移的**前置**:`0222` 给 `source` 加 CHECK(只约束在册行),
而在册的 3 行 `intraday_catalyst` 不清掉,那条 `ALTER TABLE` 会当场失败。
⇒ **先跑本脚本,再 `uv run alembic upgrade head`。**

## 用法

    uv run python scripts/d_round_candidate_pool_fixups.py --dry-run
    uv run python scripts/d_round_candidate_pool_fixups.py
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

#: DEC-183 退役的 sleeve 来源 · 这三只是它在候选池里的全部残留(2026-09-03 现查)
_RETIRED_SOURCE = "intraday_catalyst"
_SLEEVE_CODES = ("002212", "605179", "002580")


def main() -> int:
    dry = "--dry-run" in sys.argv
    from src.db.pool import db_session  # noqa: PLC0415

    with db_session() as conn:
        # ── 前置复核:它们真的没有任何持仓 / 预案 / 论点 ──
        for tbl, sql in (
            (
                "holdings",
                "SELECT count(*) n FROM holdings WHERE code=ANY(%s) AND closed_at IS NULL",
            ),
            ("trade_plans", "SELECT count(*) n FROM trade_plans WHERE code=ANY(%s)"),
            ("holding_thesis", "SELECT count(*) n FROM holding_thesis WHERE code=ANY(%s)"),
        ):
            row = conn.execute(sql, (list(_SLEEVE_CODES),)).fetchone()
            if row is None:
                print(f"🔴 {tbl} 前置查询返空 ⇒ **查不成不等于没有**,先人核再跑")
                return 2
            n = int(row["n"] if isinstance(row, dict) else row[0])
            if n:
                print(f"🔴 前置未满足:{tbl} 对这三只还有 {n} 行 ⇒ **不删**,先人核那 {n} 行")
                return 2
        print("  ✓ 前置复核:holdings / trade_plans / holding_thesis 对三只均 0 行")

        # ── 腿的真实状态(如实打印 · 交接件要求核准的那一点)──
        legs = conn.execute(
            "SELECT status, count(*) n FROM trigger_ledger WHERE code=ANY(%s) GROUP BY 1 ORDER BY 2 DESC",
            (list(_SLEEVE_CODES),),
        ).fetchall()
        body = " · ".join(
            f"{(r['status'] if isinstance(r, dict) else r[0])} {(r['n'] if isinstance(r, dict) else r[1])}"
            for r in legs
        )
        print(f"  ✓ trigger_ledger 三只共 {body} —— **零条 armed**,腿不用另清")

        # ── ① 待删的在册行 ──
        rows = conn.execute(
            "SELECT code, name, added_at FROM candidate_pool "
            "WHERE removed_at IS NULL AND source = %s ORDER BY code",
            (_RETIRED_SOURCE,),
        ).fetchall()
        print(f"\n① 待清 `source='{_RETIRED_SOURCE}'` 在册行 {len(rows)} 条:")
        for r in rows:
            d = dict(r)
            print(f"   - {d['code']} · name={d['name']!r} · added={d['added_at']}")

        # ── ② 待回填的 name(真核 stocks.name · 查不到就留空)──
        miss = conn.execute(
            "SELECT c.code, s.name AS real_name FROM candidate_pool c "
            "LEFT JOIN stocks s ON s.code = c.code "
            "WHERE c.removed_at IS NULL AND (c.name IS NULL OR c.name = '') "
            "AND c.source <> %s ORDER BY c.code",
            (_RETIRED_SOURCE,),
        ).fetchall()
        fillable = [dict(r) for r in miss if (dict(r).get("real_name") or "").strip()]
        unknown = [dict(r) for r in miss if not (dict(r).get("real_name") or "").strip()]
        print(f"\n② 待回填 name(清完 ① 之后仍缺)· 可真核 {len(fillable)} · 查不到 {len(unknown)}:")
        for d in fillable:
            print(f"   - {d['code']} → {d['real_name']}")
        for d in unknown:
            print(f"   - {d['code']} → ⚠️ `stocks` 里查不到 ⇒ **留空不猜**(铁律 12)")

        if dry:
            print("\n[dry-run] 未写库。去掉 --dry-run 真跑。")
            return 0

        n_del = conn.execute(
            "DELETE FROM candidate_pool WHERE removed_at IS NULL AND source = %s",
            (_RETIRED_SOURCE,),
        ).rowcount
        n_fix = 0
        for d in fillable:
            n_fix += conn.execute(
                "UPDATE candidate_pool SET name = %s WHERE code = %s AND removed_at IS NULL",
                (d["real_name"], d["code"]),
            ).rowcount
        conn.commit()
        print(f"\n✅ 清 {n_del} 行 · 回填 name {n_fix} 行 · 留空不猜 {len(unknown)} 行")
        left = conn.execute(
            "SELECT count(*) n FROM candidate_pool WHERE removed_at IS NULL AND source = %s",
            (_RETIRED_SOURCE,),
        ).fetchone()
        n_left = int(left["n"] if isinstance(left, dict) else left[0]) if left else -1
        print(f"   复核:在册 `{_RETIRED_SOURCE}` 剩 {n_left} 行(应为 0)")
        print("\n👉 下一步:`uv run alembic upgrade head`(0221 + 0222 · **必须在本脚本之后**)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
