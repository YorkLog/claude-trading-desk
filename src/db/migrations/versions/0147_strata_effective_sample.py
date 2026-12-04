"""pending_work#143 · `decision_winrate_strata` 加 `n_eff`(有效独立样本数)

## 真病:卡面那个「同源同轨历史胜率区间」在数行数,不是在数独立样本

DEC-171 把**卡面 confidence 撤掉**,换成 `decision_winrate_strata` 的历史胜率区间 ——
它是那个替代物的**唯一载体**。而它判「够不够格显示」用的是 `matured_n < 5`,数的是**行数**。

真实翻转清单(`scripts/probe_strata_effective_sample.py` @2026-08-16 · **实跑不外推**):
195 格有成熟样本、172 格现行判「有数」,改按有效独立样本数后 **16 格翻成样本不足(9.3%)**。
⚠️ 原登记按轨道折算比例外推的是「28/42/55 格(16%/24%/31%)」—— **高估 1.75~3.4 倍**,
这正是 `pending_work#143` 触发条件写死「不要凭外推」的原因。

最刺眼的一格:`task_id=weekly_review` 名义 **17 条 → 有效 1.00**。
weekly_review 每周跑一次、一次产多条决策,全部同日同簇 ⇒ 那 17 条的胜率读数
**实际上只是一周里的一次判断**。而 weekly_review 现在仍在跑(cron 周日)。

## 为什么加列而不是直接改 `insufficient` 就完事

直接翻 = **卡面信息减少**:一格从「17 条 · 胜率 X%」变成「样本不足」,读者只知道少了,
不知道少在哪。而真相不是「样本太少」,是「**样本没有它看上去那么独立**」。
两个数一起给才说得清:`名义 17 / 有效 1.0` 一眼就能看懂这格为什么不能用。

⇒ `matured_n` 一个字不动(它仍是「有多少行」的真值),新增 `n_eff`;
`insufficient` 改由 `n_eff` 判 —— **判据换了,信息没少反而多了一列。**

⚠️ 纯 expand(只加可空列 · 铁律 35)· `decision_winrate_strata` 无 view(已核 pg_views ·
铁律 33 不适用)· 历史行 `n_eff` 留 NULL(**不回填**:回填要重放当时的标签窗与交易日历,
算出来的是「今天重算的值」不是「当时的值」,那是假精确)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0147"
down_revision = "0146"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "decision_winrate_strata",
        sa.Column(
            "n_eff",
            sa.Numeric(10, 2),
            nullable=True,
            comment="有效独立样本数(LdP 时间唯一性 ÷ 聚簇设计效应)· "
            "`insufficient` 由它判,不由 matured_n 判 —— 后者数的是行数,"
            "同日同批产的多行在它眼里是多个样本,实际只是一个判断。"
            "NULL = 该行早于 0147 或拿不到交易日历(诚实缺省,不编造)",
        ),
    )


def downgrade() -> None:
    op.drop_column("decision_winrate_strata", "n_eff")
