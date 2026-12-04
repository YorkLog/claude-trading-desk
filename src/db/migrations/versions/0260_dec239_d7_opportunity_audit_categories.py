"""0260 · expand:`opportunity_audit_daily.miss_category` CHECK 放宽到新旧两套归因名(DEC-239 D7 · 2026-09-25)

## 为什么改名(AUDIT-2026-09-25 §1 / §2.1 / §8 G1 · `pending_work #757`)

`gate_blocked`(卡面「闸拦了」)的判据是「在视野内 ∧ 零决策零腿」—— 它不点名任何一道闸。DEC-233 把涨停池放进视野池之后,
09-16 起每天 9~15 只掉进这一类,09-24 那 12 只 detail 全部 `in_market_mainline=true · court=[] · redflag_hard_n=0`:
**没有任何闸拦过它们,是上桌了没人裁**。名字错在方向上:「闸拦了」把治法带向「放宽闸」,而真治法是「裁完 top-N」(D1)。
`radar_blind`(「雷达没看见」)同理:视野面早已不止雷达(候选池 / 主线页 / key_stocks),真名是「不在视野」。

新名:`gate_blocked` → **`unruled_on_table`**(上桌未裁)· `radar_blind` → **`not_in_view`**(不在视野)。
`court_rejected` / `execution_missed` / `radar_flip_no_bet` 不动。

## expand-only(铁律 35)

只放宽 CHECK 让新旧五 + 两个名字都能落;**旧行一个字不改写**(归因名随 `computed_at` 分段,读方按 `canon_category()` 折算);
写方 `opportunity_audit_job.classify` 自本迁移起只落新名。downgrade = 把新名行改回旧名后收回旧 CHECK(contract · 可回滚)。

## 部署

`alembic upgrade head`(生产库需 `$env:CHINA_INVEST_ALLOW_PROD_MIGRATION="1"`)→ `pm2 restart china-invest-scheduler`(禁重启窗外)。
未跑 ① 就重启 ②:17:35 那班每只 miss 行 INSERT 被 CHECK 拒 ⇒ 当日对账整批失败(registry `job_fail` · 不静默)。

Revision ID: 0260
Revises: 0259
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0260"
down_revision: str | Sequence[str] | None = "0259"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "opportunity_audit_daily"
_CK = "ck_opp_audit_miss_category"

_OLD = ("radar_blind", "court_rejected", "gate_blocked", "execution_missed", "radar_flip_no_bet")
_NEW_ONLY = ("unruled_on_table", "not_in_view")
_BOTH = (*_OLD, *_NEW_ONLY)


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute(f"ALTER TABLE {_TABLE} DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(
        f"ALTER TABLE {_TABLE} ADD CONSTRAINT {_CK} "
        f"CHECK (miss_category IS NULL OR miss_category IN ({_in(_BOTH)}))"
    )
    op.execute(
        f"COMMENT ON COLUMN {_TABLE}.miss_category IS "
        # ⚠️ 字面 SQL 里 `:word` 会被 SQLAlchemy 当 bind 参数(首跑 09-25 就栽在「起写新名):unruled」上)⇒ 不用冒号接单词
        "'四类归因(DEC-239 D7 · 2026-09-25 起写新名)· unruled_on_table 上桌未裁(旧 gate_blocked)· court_rejected 研判否了 · "
        "not_in_view 不在视野(旧 radar_blind)· radar_flip_no_bet 雷达翻转但没立项 · execution_missed 执行没成。"
        "旧名行不改写,读方按 opportunity_audit_job.canon_category() 折算'"
    )


def downgrade() -> None:
    # contract:新名行改回旧名,再收回旧 CHECK(回滚后写方也得回旧版,否则 INSERT 被拒)
    op.execute(
        f"UPDATE {_TABLE} SET miss_category = 'gate_blocked' WHERE miss_category = 'unruled_on_table'"
    )
    op.execute(
        f"UPDATE {_TABLE} SET miss_category = 'radar_blind' WHERE miss_category = 'not_in_view'"
    )
    op.execute(f"ALTER TABLE {_TABLE} DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(
        f"ALTER TABLE {_TABLE} ADD CONSTRAINT {_CK} "
        f"CHECK (miss_category IS NULL OR miss_category IN ({_in(_OLD)}))"
    )
    op.execute(f"COMMENT ON COLUMN {_TABLE}.miss_category IS NULL")
