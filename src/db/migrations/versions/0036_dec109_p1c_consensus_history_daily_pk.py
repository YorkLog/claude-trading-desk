"""DEC-109 Phase 1c · consensus_history 主键改每日(治"上修起点"时序源)(2026-06-02 ship)

Revision ID: 0036
Revises: 0035
Create Date: 2026-06-02

⚠️ DEC-109 Phase 1c 钦定(2026-06-02 · 用户拍板"每天拍快照不每周")· 重大变更需用户当场拍板
详见 docs/decisions/DEC-109-*.md

## 为什么改主键

consensus_history(DEC-056 0008 建)= "分析师一致预期 EPS 上修起点"(头号早期信号)的唯一时序源。
**头号命门 = 双断**:writer 从没注册(只手跑 1 次 · 真库 6 行 / 1 个 week_iso / 2026-05-06 冻结)+ 0 reader。

源 `ak.stock_profit_forecast_ths` 真测(2026-06-02)只返【当下聚合快照】(年度/均值/机构数 · 无任何日期字段)→
想看出"上修"只能我们自己定期拍快照对比。原 PK (code, week_iso) 每周只能存 1 行 →
**每天拍快照(用户钦定 · 第一时间发现上修不错过窗口期)必须把 PK 改成 (code, snapshot_date)**。

## 铁律 33(view-table parity)不适用

consensus_history **无任何 view 引用**(全仓 grep 仅 migration 0008 / writer / inventory 脚本命中 · 0 view)·
故改 PK 无需配套 refresh view。

## 改动

1. DROP 旧 PK consensus_history_pkey (code, week_iso)
2. DROP 冗余索引 ix_consensus_history_code_snapshot(新 PK on (code, snapshot_date) 覆盖)
3. CREATE 新 PK consensus_history_pkey (code, snapshot_date)· 每日一行

week_iso 列保留(NOT NULL · writer 仍计算填入 · 信息列 · 可按周 group)。
现有 6 行(snapshot_date=2026-05-06 · code 各异)在新 PK 下无冲突。
"""

from __future__ import annotations

from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1 · 删旧 PK (code, week_iso)
    op.drop_constraint("consensus_history_pkey", "consensus_history", type_="primary")
    # 2 · 删冗余索引(新 PK on (code, snapshot_date) 已覆盖 · 防重复索引)
    op.drop_index("ix_consensus_history_code_snapshot", table_name="consensus_history")
    # 3 · 新 PK (code, snapshot_date) · 每日一行(daily 拍快照 · 上修 revision 时序)
    op.create_primary_key(
        "consensus_history_pkey",
        "consensus_history",
        ["code", "snapshot_date"],
    )


def downgrade() -> None:
    # 严格逆操作 0036 自身改动(防回归铁律 11)· GIN ix_consensus_history_rating_dist_gin(0008 建)两向不动。
    # ⚠️ break-glass 警告:每日 writer 上线后 consensus_history 同 (code, week_iso) 会有多 snapshot_date 行
    # (周一~五 5 张/周)· 回退到 (code, week_iso) PK 前必须先 dedup(每周保留 MAX(snapshot_date) 一行)·
    # 否则 create_primary_key 撞 UniqueViolation。回退非常规路径 · 真要回退先手动 dedup。
    op.drop_constraint("consensus_history_pkey", "consensus_history", type_="primary")
    op.create_index(
        "ix_consensus_history_code_snapshot",
        "consensus_history",
        ["code", "snapshot_date"],
    )
    op.create_primary_key(
        "consensus_history_pkey",
        "consensus_history",
        ["code", "week_iso"],
    )
