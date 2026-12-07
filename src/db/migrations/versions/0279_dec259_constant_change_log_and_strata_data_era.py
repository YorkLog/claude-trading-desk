"""0279 · DEC-259(批 2 · 判据五件 · B1):`constant_registry` 加变更日志三列 · `decision_winrate_strata` 加 `data_era` 维(纯 expand)

## ① `constant_registry` 三列 = 判据五件的第 ⑤ 件「变更日志」(用户 2026-10-02 拍板:台账 = 常量注册表加三列,不新建表)

| 列 | 语义 | 谁写 |
|---|---|---|
| `last_changed_on` | 上次改参日(北京日) | `constants_job` 17:50 对比代码真值与 `current_value` 发现变化时自动写;或 `scripts/register_constant_change.py` |
| `prev_value` | 改参前的值 | 同上 |
| `change_trigger` | 触发这次改参的读数 / 依据(人写 · 一句话 · 带数字) | **只能人写**(`register_constant_change.py` 或登记迁移);机器发现改参而此列为空 ⇒ 18:20 日报 🔴「改参无变更日志」 |
| `code_value`(第四列 · 机器基线) | 机器从源码 AST 渲染的真值(`k=v` 空格分隔)· 上一次渲染 = 下一次比对的基线 | 只有 `constants_job` 写。**为什么要它**:改参检测比的必须是机器 ↔ 机器,不能比机器 ↔ 人写的 `current_value`(`'core=1.5 / swing=1.0'` · `'0.15 / 0.50'` 格式五花八门,否则第一天就一片假「改参」)|

存量 48 行三列全 NULL = 「0279 之后没改过」,不是缺陷(验收口径:`last_changed_on` 非空的行 `change_trigger` 非空率 = 100%)。

## ② `decision_winrate_strata.data_era`(B1:记分默认只读 post 段)

DEC-230 2026-09-17 晚切换 iFinD 单一主源,此前的数据是「缺陷期」(很多数据 09-08 才第一次接通);
拿缺陷期样本当判据依据被 DEC-226 / DEC-233 Q4 否过。本列把分层胜率按**决策所属庭日**切成两段:
`pre_0917`(庭日 < 2026-09-17)· `post_0917`(庭日 ≥ 2026-09-17 · 09-17 夜链已读 iFinD)· `all`(历史语义 · 存量行全落这里)。
读口 `query_winrate_strata` 默认 `data_era='post_0917'`;周会读方表标注 era。
PK 扩到 (score_date, stratum_dim, stratum_value, tn_field, population, data_era)。无 view 引用(铁律 33 N/A)。

部署(铁律 35):① 两库 upgrade → ② scheduler 重启(16:15 写三段)→ ③ MCP 读口下一场定时会话即新。
回滚:`downgrade` 删非 'all' 的 era 行、收回 PK、删列;注册表三列直接删。

Revision ID: 0279
Revises: 0278
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0279"
down_revision = "0278"
branch_labels = None
depends_on = None

_PK = "decision_winrate_strata_pkey"
_ERA = ("all", "pre_0917", "post_0917")


def upgrade() -> None:
    # ① constant_registry · 变更日志三列
    op.add_column(
        "constant_registry",
        sa.Column(
            "last_changed_on",
            sa.Date(),
            nullable=True,
            comment="上次改参日(北京)· 判据五件 ⑤ 变更日志(DEC-259 0279)· constants_job 发现 current_value 变化时自动写",
        ),
    )
    op.add_column(
        "constant_registry",
        sa.Column(
            "prev_value",
            sa.Text(),
            nullable=True,
            comment="改参前的值(与 current_value 同口径文本)· DEC-259 0279",
        ),
    )
    op.add_column(
        "constant_registry",
        sa.Column(
            "change_trigger",
            sa.Text(),
            nullable=True,
            comment="触发这次改参的读数 / 依据(人写 · scripts/register_constant_change.py)· 机器发现改参而此列为空 ⇒ 18:20 日报红 · DEC-259",
        ),
    )
    op.add_column(
        "constant_registry",
        sa.Column(
            "code_value",
            sa.Text(),
            nullable=True,
            comment="机器从源码 AST 渲染的真值(k=v 空格分隔)· constants_job 每日写 · 改参检测的基线(机器 ↔ 机器)· DEC-259 0279",
        ),
    )
    # ② decision_winrate_strata · data_era
    op.add_column(
        "decision_winrate_strata",
        sa.Column(
            "data_era",
            sa.Text(),
            nullable=False,
            server_default="all",
            comment=(
                "数据纪元(DEC-259 0279):'all' = 历史语义(存量行)· 'pre_0917' = 庭日 < 2026-09-17(缺陷期)· "
                "'post_0917' = 庭日 ≥ 2026-09-17(iFinD 单一主源 · DEC-230)。记分默认读 post_0917"
            ),
        ),
    )
    op.create_check_constraint(
        "ck_winrate_strata_data_era",
        "decision_winrate_strata",
        "data_era IN (" + ", ".join(f"'{e}'" for e in _ERA) + ")",
    )
    op.drop_constraint(_PK, "decision_winrate_strata", type_="primary")
    op.create_primary_key(
        _PK,
        "decision_winrate_strata",
        ["score_date", "stratum_dim", "stratum_value", "tn_field", "population", "data_era"],
    )


def downgrade() -> None:
    op.execute("DELETE FROM decision_winrate_strata WHERE data_era <> 'all'")
    op.drop_constraint(_PK, "decision_winrate_strata", type_="primary")
    op.create_primary_key(
        _PK,
        "decision_winrate_strata",
        ["score_date", "stratum_dim", "stratum_value", "tn_field", "population"],
    )
    op.drop_constraint("ck_winrate_strata_data_era", "decision_winrate_strata", type_="check")
    op.drop_column("decision_winrate_strata", "data_era")
    op.drop_column("constant_registry", "code_value")
    op.drop_column("constant_registry", "change_trigger")
    op.drop_column("constant_registry", "prev_value")
    op.drop_column("constant_registry", "last_changed_on")
