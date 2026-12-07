"""0226 · expand:`decisions.decision_class` CHECK 加 'forecast'(裁决庭「猜测行」· 用户 2026-09-07 拍板)

## 为什么

首夜回执 `docs/audits/receipts/DEC-218-first-night.md` §4 ⑤:用户担心「前置条件(T≤10 / early_markup)
若错了,买入裁决会一直错而无人发现」。拍板:裁决庭每晚答一行**猜测**——「若不受这些约束,我猜明天最大概率
大涨的是谁」,随飞书卡一起推、记进档案、周会按 T+1 / T+5 对照。它**不进扳机 / 下注单 / 候选面**,
是给前置条件的一把尺,不是给票的尺。

## 改什么(expand · 铁律 35 · 只放宽 CHECK · 不动列 · 不动 view)

`ck_decisions_decision_class`:IN ('candidate_verdict','portfolio_action','execution')
→ IN ('candidate_verdict','portfolio_action','execution','forecast')。

写方 `record_decision.DecisionClassLiteral` 同批加 'forecast'(MCP · Cowork 重启后生效);
读方 `query_decisions` 加 `decision_class` filter + 投影四列(#432)。
contract 不需要:没有旧列要删。

## 部署顺序(铁律 35 ②)

① `alembic upgrade head`(生产库 · 用户 apply)→ ② Cowork 重启(record_decision / query_decisions 新描述与字面量生效)。
① 未做时 MCP 传 'forecast' 会被 DB CHECK 拒 ⇒ 庭 spec 写了回退:十秒摘要 + ckpt 各写一行 `FORECAST: …`,不改类硬凑。
"""

from __future__ import annotations

from alembic import op

revision = "0226"
down_revision = "0225"
branch_labels = None
depends_on = None

_OLD = (
    "decision_class IS NULL OR decision_class IN "
    "('candidate_verdict', 'portfolio_action', 'execution')"
)
_NEW = (
    "decision_class IS NULL OR decision_class IN "
    "('candidate_verdict', 'portfolio_action', 'execution', 'forecast')"
)


def upgrade() -> None:
    op.drop_constraint("ck_decisions_decision_class", "decisions", type_="check")
    op.create_check_constraint("ck_decisions_decision_class", "decisions", _NEW)


def downgrade() -> None:
    # 可逆:先把 forecast 行清掉再收窄(否则 CHECK 建不起来)· 猜测行不是裁决,删了不伤账
    op.execute("DELETE FROM decisions WHERE decision_class = 'forecast'")
    op.drop_constraint("ck_decisions_decision_class", "decisions", type_="check")
    op.create_check_constraint("ck_decisions_decision_class", "decisions", _OLD)
