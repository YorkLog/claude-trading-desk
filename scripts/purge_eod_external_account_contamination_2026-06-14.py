"""一次性止血脚本 · 清除 2026-06-14 eod_log Cowork 误录入的「另一账户持仓」污染

背景(详见随后 DEC):
    Cowork eod_log 把用户(略)的 3 只持仓,误用 record_decision
    录成了 3 条买入决策(decisions 表),并 dispatch 进了 holdings 单一真相表。
    主账户 6/14 实际为空仓(Cowork 自己 list_active_holdings 当时 = 0 持仓),
    污染导致系统以为主账户重仓 N;某股那条还把结构化 position_size
    写成假值 0.30(真实 32.8% · 为绕闸门 15 core≤30%)。

用户授权(2026-06-14 AskUserQuestion):(略)。

本脚本(原子事务 · 先存档后删 · 带防误删 abort):
    1. 快照 active holdings 全表 → 若出现非目标 code 的 active 持仓 → ABORT(保护未知持仓)
    2. 存档 3 条 decisions + 3 个 code 的 holdings 行 → logs/ JSON(审计留痕)
    3. DELETE 3 个 code 的 holdings 行(PK=code · 单行/股)
    4. DELETE 3 条 decisions(按 decision_id · 仅这 3 个 UUID · 某股其它合法决策保留)
       FK parent_decision_id ON DELETE SET NULL · reflections/recommendation_outcomes 软引用且无新行
    5. 验证:active holdings 归 0 · 3 个 decision_id 不再存在

运行:uv run python scripts/purge_eod_external_account_contamination_2026-06-14.py
"""

from __future__ import annotations

import json
import sys

from src.db.pool import db_session

# Windows 控制台默认 GBK · 强制 UTF-8 防中文/符号 print 抛 UnicodeEncodeError
# (上一版 ✅ emoji 在事务块内抛错 → psycopg 回滚 → 删除被撤销 · 故治本)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

TARGET_CODES = ["300467", "300776", "301308"]
TARGET_DECISIONS = [
    "8f90a20d-bbd7-49bd-81d4-c6df83f733a9",
    "240df99e-3a8e-41b2-bd84-fc22867fb2ce",  # 300776 帝尔激光 buy 0.269
    "c82ab017-df82-4817-9f8a-8088403e6b37",
]
ARCHIVE_PATH = r"C:\trading-desk\logs\cowork_eod_external_account_purge_2026-06-14.json"


def main() -> None:
    # 决策档案写入级隔离(DEC-010 · SERIALIZABLE)· 单事务原子
    with db_session(isolation="SERIALIZABLE") as conn:
        # ---------- 1. 快照 + 防误删 ----------
        active = conn.execute("SELECT * FROM holdings WHERE closed_at IS NULL").fetchall()
        active_codes = {r["code"] for r in active}
        unexpected = active_codes - set(TARGET_CODES)
        if unexpected:
            raise SystemExit(
                f"ABORT · 出现非目标 active 持仓 {sorted(unexpected)} · "
                f"为保护未知持仓不执行任何删除 · 请人工核对"
            )

        all_holdings = conn.execute(
            "SELECT * FROM holdings WHERE code = ANY(%s)", (TARGET_CODES,)
        ).fetchall()
        decisions = conn.execute(
            "SELECT * FROM decisions WHERE decision_id = ANY(%s)", (TARGET_DECISIONS,)
        ).fetchall()

        print("=== 删除前快照 ===")
        print(f"active holdings ({len(active)}): {sorted(active_codes)}")
        print(f"目标 code 的 holdings 行: {len(all_holdings)}")
        for r in all_holdings:
            print(f"  - {r['code']} pos={r['position_size']} closed_at={r['closed_at']}")
        print(f"目标 decisions: {len(decisions)}")
        for r in decisions:
            print(f"  - {r['decision_id']} {r['stock_code']} {r['action_type']}")

        # ---------- 2. 存档(审计留痕)----------
        archive = {
            "purpose": "2026-06-14 eod_log 另一账户持仓误录入污染止血",
            "authorized_by": "用户(AskUserQuestion 2026-06-14)",
            "target_codes": TARGET_CODES,
            "target_decision_ids": TARGET_DECISIONS,
            "holdings_rows": all_holdings,
            "decision_rows": decisions,
        }
        with open(ARCHIVE_PATH, "w", encoding="utf-8") as f:
            json.dump(archive, f, ensure_ascii=False, indent=2, default=str)
        print(f"\n已存档 → {ARCHIVE_PATH}")

        # ---------- 3. DELETE holdings ----------
        cur_h = conn.execute("DELETE FROM holdings WHERE code = ANY(%s)", (TARGET_CODES,))
        h_deleted = cur_h.rowcount

        # ---------- 4. DELETE decisions ----------
        cur_d = conn.execute(
            "DELETE FROM decisions WHERE decision_id = ANY(%s)", (TARGET_DECISIONS,)
        )
        d_deleted = cur_d.rowcount

        print("\n=== 执行结果(事务内)===")
        print(f"holdings 删除行数: {h_deleted}")
        print(f"decisions 删除行数: {d_deleted}")
        # 事务块在此干净退出 → psycopg 自动 commit
        # (任何 print 都不再放在块内 · 防 UnicodeEncodeError 触发回滚)

    # ---------- 5. 验证(commit 后 · 新事务读真相)----------
    with db_session() as conn:
        post_active = conn.execute("SELECT code FROM holdings WHERE closed_at IS NULL").fetchall()
        post_decs = conn.execute(
            "SELECT decision_id FROM decisions WHERE decision_id = ANY(%s)",
            (TARGET_DECISIONS,),
        ).fetchall()

    print("\n=== 验证(commit 后)===")
    print(f"删除后 active holdings: {[r['code'] for r in post_active]}")
    print(f"删除后残留目标 decisions: {[r['decision_id'] for r in post_decs]}")

    if post_active or post_decs:
        raise SystemExit("FAIL · commit 后仍有残留 · 请人工核对")

    print("\n[OK] 止血完成 · 主账户 holdings 恢复空仓 · 3 条污染 decisions 已作废")


if __name__ == "__main__":
    main()
