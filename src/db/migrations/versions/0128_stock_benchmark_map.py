"""0128 · `stock_benchmark_map` 个股→行业对照物 权威映射表(2026-08-15)

## 为什么建这张表(用户 2026-08-15 点破:(略))

「个股 vs 行业」的相对强弱是多处判据的地基:
DEC-176 Z5「个股独跌 ⇒ 禁做正T」(留出 −324.6bp)· 板块齐跌(留出 +126.7bp)·
做T 参考卡 · 覆盖档案行业维 · `winrate_strata` 行业分层。
**行业归错 ⇒ 上面全部静默出错**(不报错,只给错建议)。

## 真核出的两件事(2026-08-15)

1. 🔴 **`stocks.industry` 是证监会门类,对此用途不可用**:
   沪电(PCB)/ 胜宏(PCB)/ 中际旭创(光模块)/ 某股(光模块)/ 某股(内存接口芯片)
   **五只全归「计算机、通信和其他电子设备制造业」** —— 三条不同产业链压成一个"行业"。
2. 🟢 **申万三级可用**:同产业链落同一 L3(沪电+胜宏=印制电路板 · 旭创+某股=通信网络设备及器件),
   不同产业链分开。

## 设计:三层 · 绕开「哪个分类对」这个无解争论

| 层 | 作用 |
|---|---|
| ① 候选组 | 申万 L3 / L2(同组 ≥3 只有分钟线)—— **分类表只定候选,不定采用** |
| ② 实证校验 | 该股 vs **组内其余等权**(不含自己 · 防自相关)的日内收益相关 —— **数据定采用** |
| ③ 双源抬旗 | iFinD dp 第二份分类与 tushare 不一致 ⇒ 抬旗给人看,**不自动改** |

🔑 **②消解了"分类源分歧"这个问题**:归错 ⇒ 相关低 ⇒ 自动降级为 `none` ⇒ **看得见**,
而不是硬配一个错的对照物然后静默给错建议。

⚠️ 必须保留 `none` 这一档:实测 XXXXXX 某股 同 L3 伴 0 · 同 L2 也 0 ⇒ **本就无对照物**。
硬配 = 制造错误判据。

⚠️ DEC-181 之后的新表 · 重大变更需用户当场拍板
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0128"
down_revision = "0127"
branch_labels = None
depends_on = None

_LEVELS = ("L3", "L2", "none")


def upgrade() -> None:
    levels = ", ".join(f"'{x}'" for x in _LEVELS)
    op.create_table(
        "stock_benchmark_map",
        sa.Column("code", sa.Text, primary_key=True),
        sa.Column("bench_level", sa.Text, nullable=False, comment="L3 / L2 / none(无合适对照物)"),
        sa.Column("bench_group", sa.Text, comment="申万 L3 或 L2 组名 · none 时为 NULL"),
        sa.Column("peer_codes", sa.ARRAY(sa.Text), comment="组内其余股(不含自己)"),
        sa.Column("peers_n", sa.Integer, nullable=False, server_default="0"),
        sa.Column("corr_30m", sa.Numeric(6, 4), comment="该股 vs 组内等权 的 30min 收益相关"),
        sa.Column("beta_30m", sa.Numeric(8, 4)),
        sa.Column("n_obs", sa.Integer, comment="算相关用的观测数"),
        sa.Column(
            "corr_null_p95",
            sa.Numeric(6, 4),
            comment="随机组对照的 p95(阈值锚 · 非拍脑袋 · 机器②)",
        ),
        sa.Column("degrade_reason", sa.Text, comment="bench_level='none' 的原因"),
        sa.Column("sw_l1", sa.Text),
        sa.Column("sw_l2", sa.Text),
        sa.Column("sw_l3", sa.Text),
        sa.Column(
            "sw_source_conflict",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="tushare 与 iFinD 申万分类不一致 ⇒ 抬旗(不自动改 · 人裁)",
        ),
        sa.Column("sw_conflict_detail", sa.JSON),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(f"bench_level IN ({levels})", name="ck_sbm_bench_level"),
        sa.CheckConstraint(
            "(bench_level = 'none') = (bench_group IS NULL)", name="ck_sbm_none_no_group"
        ),
        comment=(
            "个股→行业对照物权威映射(0128 · 2026-08-15)· 分类表定候选 / 相关性定采用 / "
            "双源不一致抬旗 · 全系统共用:做T 卡 · DEC-176 Z5 · 覆盖档案行业维 · winrate_strata"
        ),
    )
    op.create_index("ix_sbm_level", "stock_benchmark_map", ["bench_level"])
    op.create_index("ix_sbm_group", "stock_benchmark_map", ["bench_group"])
    op.create_index(
        "ix_sbm_conflict",
        "stock_benchmark_map",
        ["sw_source_conflict"],
        postgresql_where=sa.text("sw_source_conflict"),
    )


def downgrade() -> None:
    op.drop_index("ix_sbm_conflict", table_name="stock_benchmark_map")
    op.drop_index("ix_sbm_group", table_name="stock_benchmark_map")
    op.drop_index("ix_sbm_level", table_name="stock_benchmark_map")
    op.drop_table("stock_benchmark_map")
