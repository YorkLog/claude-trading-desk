"""0229 · expand:`decision_winrate_strata` 加 `population` 维(#369 ·用户2026-09-08 拍板 A+B)

## 为什么

`pending_work #369`:**一把尺子量错了东西,而它 2026-12-04 要拿来判一道现行的闸该不该拆。**

- **闸** = 追高闸(DEC-212 §1.4 / DEC-210 E-4 · 现行 · 每天在跑):买 5 日已涨 >15% 的票
  必须写 `disconfirming_evidence`。
- **尺子** = `decision_winrate_strata`(D9 五把尺之一 · 现役)。
- **错位** = 立闸依据是 lane-L11 F-01 的 **97 笔系统买入**(pre5>+15 桶 t20 跑输 **26.6pp**),
  而本表的人群是**全部决策类型**(observe / hold / sell 全在内)。
- **后果** = 2026-09-03 现查全样本(每桶 n=220~323 · n_eff 54~176):
  pre5 >+15% 桶 t20 win 48.08% / alpha +1.36 · <−5% 桶 50.64% / +2.96 ⇒ **桶间差约 1.6pp**,
  远低于 PREREG-D1 的 MDE **17.1** ⇒ 到期照原文读**几乎必然裁 NOT_SUPPORTED**,
  而那个结论**测的不是立闸时的那个现象** —— 两个总体在比。
- **为什么现在改而不是到期前改**:铁律 44.3 禁「验证窗内**事后**调口径」。
  本条改的是**人群口径不是阈值**,且必须在到期**之前**改完并留痕,否则就变成事后挑口径。

## 为什么必须加一维,而不是用现有的 `action_type` 维

本表是**单维**分层:PK = (score_date, stratum_dim, stratum_value, tn_field)。
`action_type` 本身是一个 `stratum_dim`,但它**答不了「买入类里的 pre5 桶长什么样」**
—— 那要 `pre5_bucket × action_type` 的交叉,现有 schema 结构上做不到。
⇒ 加一个**正交的人群维** `population`,让同一套 dim × value 在两个人群上各存一行。

## 改什么(expand · 铁律 35)

1. 加 `population TEXT NOT NULL DEFAULT 'all'` + CHECK ∈ ('all', 'buy_side')。
   - `all` = 现有语义(全部决策类型)· 存量 8,000+ 行**自动落 'all'**,读旧数据不变;
   - `buy_side` = `action_type ∈ ('buy','conditional_buy','add')` 的子样本
     —— 与 `winrate_strata._SQL` 里既有的「系统买入」口径同源(那条 SQL 第 558 行
     已经在用 `d.action_type IN ('buy','conditional_buy')`,本轮**不发明第二个口径**,
     只多收一个 `add`:加仓也是买入侧下注,立闸那 97 笔的口径含它)。
2. PK 扩到 (score_date, stratum_dim, stratum_value, tn_field, **population**)。
3. 无 view 引用本表(0038 / 0212 两份 migration 都已核过 `pg_views.definition` 零命中)
   ⇒ 铁律 33 N/A,不需要 refresh view。

## 部署顺序(铁律 35 ②)

① `alembic upgrade head` → ② `pm2 restart china-invest-scheduler`(16:15 `winrate_strata` job
写两个人群)→ ③ Cowork 重启(`query_winrate_strata` 加 `population` 入参与描述)。
①未做时写 `population` 会被 DB 拒;②未做时新列恒 'all'(旧行为),不产生错数据。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0229"
down_revision = "0228"
branch_labels = None
depends_on = None

_PK = "decision_winrate_strata_pkey"


def upgrade() -> None:
    op.add_column(
        "decision_winrate_strata",
        sa.Column(
            "population",
            sa.Text,
            nullable=False,
            server_default="all",
            comment=(
                "人群面(#369 · 0229):'all' = 全部决策类型(历史语义 · 存量行全落这里)· "
                "'buy_side' = action_type ∈ (buy, conditional_buy, add)。"
                "PREREG-D1 / D2 / D5 到期复核**必须读 buy_side** —— 立闸依据是 97 笔系统买入"
            ),
        ),
    )
    op.create_check_constraint(
        "ck_winrate_strata_population",
        "decision_winrate_strata",
        "population IN ('all', 'buy_side')",
    )
    op.drop_constraint(_PK, "decision_winrate_strata", type_="primary")
    op.create_primary_key(
        _PK,
        "decision_winrate_strata",
        ["score_date", "stratum_dim", "stratum_value", "tn_field", "population"],
    )


def downgrade() -> None:
    # 可逆:先删掉子样本行(它们在旧 PK 下会与 'all' 行撞键),再收回 PK 与列
    op.execute("DELETE FROM decision_winrate_strata WHERE population <> 'all'")
    op.drop_constraint(_PK, "decision_winrate_strata", type_="primary")
    op.create_primary_key(
        _PK,
        "decision_winrate_strata",
        ["score_date", "stratum_dim", "stratum_value", "tn_field"],
    )
    op.drop_constraint("ck_winrate_strata_population", "decision_winrate_strata", type_="check")
    op.drop_column("decision_winrate_strata", "population")
