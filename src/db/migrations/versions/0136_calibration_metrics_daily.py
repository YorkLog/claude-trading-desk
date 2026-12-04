"""0136 · `calibration_metrics_daily`(阶段 0 G·L1 · 2026-08-16)· ECE + Brier 三分解落库

## 为什么要单开一张表,而不是往 `model_calibration` 加列

`model_calibration` 是 **EV 闸的读路径**(`query_calibration` → 裁决庭概率项)。
阶段 0 有一条贯穿全程的硬约束:

> 遥测代码不得插进任何现有读路径的 SQL。**观测层若自己成为新故障源,阶段 0 就是负收益。**

⇒ 独立表 + 独立 job + 只读上游,写坏了也只坏自己这一张。

## 它度量什么(以及为什么「胜率 59.72%」不够)

胜率只说明概率项**平均**对不对(校准),不说明它**分不分得开**(分辨率)。
一个恒输出 0.50 的模型可以是完美校准的,而它一点用都没有 ——
而这正是当前的实际风险:近 44 天 × 3 轨里 `calibrated_prob` 有 62 个不同取值,
但 **0.50 中性先验占 38 次(29%)**(DEC-134 先验态第 3 档 `matured_n<10`)。

Brier 三分解(Murphy 1973)把两件事拆开:
`BS = 可靠度 − 分辨率 + 不确定度`,配 `BSS = 1 − BS/不确定度`(>0 才强于永远报基率)。

## 🔴 第一版数字会很难看 —— 那是交付物,不是缺陷

方案原文:「ECE 第一版会显示分辨率≈0 · **那是正确读数,不是 bug,不许调好看**」。
本表刻意**整表存分箱明细**(`bins` jsonb),就是为了让「预测全挤在 0.5 附近」这件事
**在数据里看得见**,而不是被一个标量平均掉。

⚠️ 0136 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0136"
down_revision = "0135"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "calibration_metrics_daily",
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("account_id", sa.Text, nullable=False),
        sa.Column(
            "track", sa.Text, nullable=False, comment="轨道 core/swing/t1 · '__all__'=全轨合计"
        ),
        sa.Column("lookback_days", sa.Integer, nullable=False),
        sa.Column("sample_n", sa.Integer, nullable=False, comment="可配对样本数(p, win)"),
        sa.Column("base_rate", sa.Numeric(8, 6), comment="实际 win 基率 ȳ"),
        sa.Column("brier", sa.Numeric(8, 6)),
        sa.Column("reliability", sa.Numeric(8, 6), comment="越小越好 · 0=完美校准"),
        sa.Column("resolution", sa.Numeric(8, 6), comment="越大越好 · 0=概率项不区分标的"),
        sa.Column("uncertainty", sa.Numeric(8, 6), comment="ȳ(1-ȳ) · 与模型无关的样本难度上限"),
        sa.Column(
            "bss",
            sa.Numeric(8, 6),
            comment="1-BS/不确定度 · >0 才强于「永远报基率」· 全赢/全输时 NULL",
        ),
        sa.Column("ece", sa.Numeric(8, 6)),
        sa.Column("mce", sa.Numeric(8, 6), comment="最大单桶偏差"),
        sa.Column("distinct_preds", sa.Integer, comment="不同预测值个数 · 少 = 概率项取值坍缩"),
        sa.Column("bins", sa.JSON, comment="分箱明细 · 让「预测全挤在 0.5 附近」在数据里看得见"),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("date", "account_id", "track", name="pk_calibration_metrics_daily"),
    )


def downgrade() -> None:
    op.drop_table("calibration_metrics_daily")
