"""DEC-173 批2 · 持仓账本三列 + 周期归档表 + 触发器人裁终态两列

Revision ID: 0115
Revises: 0114
Create Date: 2026-08-08

⚠️ DEC-173 §4「三条拍板」+ §5 转下批(2026-08-08用户拍板)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §4 / §4.5

## 本 migration 解决三件事(一次迁移 · 一次重启 · 铁律 35)

### ① ISSUE-D(08-04 组)· 已实现盈亏无落点 ⇒ 亏损凭空消失
`holdings.cost_price` 走标准移动加权平均(WAC),**卖出不回流成本池、无 realized_pnl 承接**。
XXXXXX 某股实测:系统报 N,真实 N,差 **N 元** = 历次减仓已实现亏损总额。
抄底加仓会一次性拉低 WAC(07-17 @N 买 N 股把 WAC 从 N 拉到 N,账面瞬间
"减亏"N),**越做 T、越逢低摊薄,账面越好看,与真实越背离**。
→ 加三列:`realized_pnl` / `total_invested` / `total_recovered`(当前周期口径)。

⚠️ **记账口径(用户2026-08-08 明确授权的简化)**:按买入/卖出的**价×量**加减,
**手续费 / 印花税 / 分红 / 滑点一律忽略**,允许系统账与券商实际账有**已知系统性小偏差**
(A 股双边约 0.1-0.3%,分红另计)。展示层必须标注「不含费用与分红」,
**不得让后续 session 误以为是精确账**。

`ledger_gap_n` = 本周期内「有成交但缺股数/价格、无法入账」的笔数。>0 ⇒ 三口径不完整,
读侧据此把 `pnl_pct_net` 标为不可靠(诚实缺省,不用推导值冒充真值)。

### ② ISSUE-G(08-04 组)· 清仓重建把账本擦掉重写 ⇒ 跨周期盈亏不可见
`holdings` 行 `closed_at` 后重开时 `cost_basis_history` 被**重置而非追加**,而 `first_added_at`
保留旧值 —— XXXXXX first_added 06-22 但账本只剩 07-28 一行,中间 36 天(6 次减仓 + 07-09
@545 清仓)整段蒸发。
→ 新表 `holding_cycles`(清仓时**归档**整个周期)+ `holdings.cycle_seq` / `cycle_opened_at`。

⚠️ **cycle_opened_at 还有第二个消费者(本批新增 · 不是顺手加的)**:
DEC-173 §4.3 hard ratchet 的**棘轮地板窗口起点**。实测若沿用 `first_added_at`,
XXXXXX 的地板 = **N**(取自清仓前那一轮 ~690→545 的高价期),而本周期建仓价只有 438
—— 地板比建仓价还高 19%,**永远够不着 ⇒ 该仓从此永久无保护腿**。改用本周期起点后
地板 = **443.52**(同周期真实峰值),棘轮才是「本轮的棘轮」。
(XXXXXX / XXXXXX 两只单周期,两种取法同值 ⇒ 本列只对跨周期票产生差异。)

### ③ ISSUE-21(08-06 后追加)· 触发器被机器自动销账后,人裁理由无处可写
15:25 `eod_sweep` 抢先写 `disposed_action='eod_sweep:not_executed'`,20:30 裁决庭当晚
对同一条腿的人裁结论(为什么不重挂 / 改挂哪里 / 销账理由)**没有字段可落** ——
只能覆写机械章(丢失「机器怎么判的」)或不落(违「决议必达终态」)。
→ 加 `court_ruling` / `court_ruling_at` 两列,**与机械章 `disposed_action` 正交并存**。

## 铁律 33:pg_views 实查 `holdings` / `trigger_ledger` **均无挂 view**(2026-08-08)⇒ 无需 refresh。
## 铁律 35:纯 expand(只加列 / 只加表 · 零 drop · 零改键)⇒ 旧代码在新 schema 下照常工作;
   但读侧新字段要生效仍需 ① migration ② `pm2 restart china-invest-scheduler`
   ③ **Cowork app 重启**(红线 8 · 只有用户能做)。选非交易日窗口执行。

## 真测验证
```sql
SELECT code, realized_pnl, total_invested, total_recovered, cycle_seq, cycle_opened_at,
       ledger_gap_n FROM holdings WHERE closed_at IS NULL;
SELECT * FROM holding_cycles ORDER BY code, cycle_seq;
SELECT count(*) FROM trigger_ledger WHERE court_ruling IS NOT NULL;
-- 金标准(存量回填脚本跑完后):
-- 688008 → realized_pnl ≈ -287570 / total_invested ≈ 5949091 / total_recovered ≈ 4362819
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0115"
down_revision = "0114"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── ① 账本三列 + 缺口计数(当前周期口径 · 清仓归档后随重建归零)────────────
    op.add_column(
        "holdings",
        sa.Column(
            "realized_pnl",
            sa.Numeric(),
            nullable=False,
            server_default="0",
            comment="本周期已实现盈亏(卖出价−卖出时WAC)×卖出股数累加 · ⚠️不含手续费/分红/滑点(DEC-173)",
        ),
    )
    op.add_column(
        "holdings",
        sa.Column(
            "total_invested",
            sa.Numeric(),
            nullable=False,
            server_default="0",
            comment="本周期累计投入 Σ(买入价×股数)· ⚠️不含费用(DEC-173)",
        ),
    )
    op.add_column(
        "holdings",
        sa.Column(
            "total_recovered",
            sa.Numeric(),
            nullable=False,
            server_default="0",
            comment="本周期累计回笼 Σ(卖出价×股数)· ⚠️不含费用与分红(DEC-173)",
        ),
    )
    op.add_column(
        "holdings",
        sa.Column(
            "ledger_gap_n",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="本周期无法入账笔数(缺股数/价格)· >0 ⇒ 净投入口径不可靠 · 读侧须标(DEC-173)",
        ),
    )
    # ── ② 周期序 + 本周期起点(棘轮地板窗口 + 账本归档共用)────────────────────
    op.add_column(
        "holdings",
        sa.Column(
            "cycle_seq",
            sa.Integer(),
            nullable=False,
            server_default="1",
            comment="持仓周期序(清仓重建 +1 · 归档进 holding_cycles · DEC-173 ISSUE-G)",
        ),
    )
    op.add_column(
        "holdings",
        sa.Column(
            "cycle_opened_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="本周期建仓时点(≠first_added_at:后者跨周期不变)· 棘轮地板窗口起点(DEC-173)",
        ),
    )
    # 存量回填 cycle_opened_at:优先本行 cost_basis_history 里最早一笔(重建时被重置 ⇒
    # 它恰好标记「本周期起点」· 这正是 ISSUE-G 那个 bug 留下的、唯一可用的周期指纹),
    # 空账本回落 first_added_at。⚠️ 一次性:0115 之后新周期由 _upsert_raw 显式写。
    op.execute(
        """
        UPDATE holdings SET cycle_opened_at = COALESCE(
            (SELECT min((x->>'date')::timestamptz)
             FROM jsonb_array_elements(cost_basis_history) x
             WHERE x ? 'date'),
            first_added_at
        )
        """
    )
    # ── ③ 周期归档表(清仓时写 · 只增不改)──────────────────────────────────
    op.create_table(
        "holding_cycles",
        sa.Column("cycle_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Text, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("cycle_seq", sa.Integer, nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("total_invested", sa.Numeric(), nullable=False, server_default="0"),
        sa.Column("total_recovered", sa.Numeric(), nullable=False, server_default="0"),
        sa.Column("realized_pnl", sa.Numeric(), nullable=False, server_default="0"),
        sa.Column("ledger_gap_n", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cost_basis_history",
            JSONB,
            nullable=False,
            server_default="[]",
            comment="该周期成本流水快照(归档而非擦写 · ISSUE-G 治本)",
        ),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "archived_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        comment="持仓周期归档(DEC-173 ISSUE-G)· 清仓即归档 · 跨周期累计盈亏唯一真相",
    )
    op.create_unique_constraint(
        "uq_holding_cycles_identity", "holding_cycles", ["account_id", "code", "cycle_seq"]
    )
    op.create_index("ix_holding_cycles_code", "holding_cycles", ["code"])
    # ── ④ 触发器人裁终态(与机械章正交并存 · ISSUE-21)────────────────────────
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "court_ruling",
            sa.Text(),
            nullable=True,
            comment="人裁终态(20:30 裁决庭)· 与机械 disposed_action 正交并存 · DEC-173 ISSUE-21",
        ),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "court_ruling_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="人裁终态时点 · DEC-173 ISSUE-21",
        ),
    )


def downgrade() -> None:
    op.drop_column("trigger_ledger", "court_ruling_at")
    op.drop_column("trigger_ledger", "court_ruling")
    op.drop_index("ix_holding_cycles_code", table_name="holding_cycles")
    op.drop_constraint("uq_holding_cycles_identity", "holding_cycles", type_="unique")
    op.drop_table("holding_cycles")
    op.drop_column("holdings", "cycle_opened_at")
    op.drop_column("holdings", "cycle_seq")
    op.drop_column("holdings", "ledger_gap_n")
    op.drop_column("holdings", "total_recovered")
    op.drop_column("holdings", "total_invested")
    op.drop_column("holdings", "realized_pnl")
