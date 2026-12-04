"""0344 · expand:`opportunity_audit_daily.miss_category` CHECK 放宽到「执行官那一栏」三格(DEC-340 · 2026-11-24)

## 为什么

机会对账原来的两类 `court_rejected`(研判否了)/ `unruled_on_table`(上桌未裁)都以「夜里庭对候选票的裁决行」为依据。
DEC-338 起庭不裁候选票(上线后第一夜庭写了 0 行候选裁决),白天的判断记在执行官的三本账里
(成交 `desk_directives` · 快核拒单 `desk_quick_check_rejections` · 放过账 `desk_pass_ledger`),对账作业不读它们 ⇒
执行官看过并放过的票也落进「上桌未裁」,名字还指着「庭裁得不够多」这个已经不存在的治法。

换成与机会账(`opportunity_ledger_daily.desk_outcome`)同一套说法:

| 新名 | 卡面 | 取代 |
|---|---|---|
| `passed` | 看过并放过 | `court_rejected` |
| `blocked` | 被底线拦 | (新 · 原来没有这一格) |
| `unseen` | 在视野里没人答 | `unruled_on_table`(更早的旧名 `gate_blocked`) |

## expand-only(铁律 35)

只放宽 CHECK 让新旧名字都能落;旧行一个字不改写(读方按 `opportunity_audit_job.canon_category()` 折算);
写方 `opportunity_audit_job.classify` 自本迁移起只落新名。没有视图引用这一列 · 幂等。

downgrade = 新名行改回旧名(`blocked` 没有旧名 ⇒ 按旧判据它是「在视野内却零决策」= `unruled_on_table`)后收回旧 CHECK。

## 部署

迁移 → 立即重启调度器(未迁移就重启:17:35 那班每只新名行 INSERT 被 CHECK 拒 ⇒ 当日对账整批失败 · 不静默)。

Revision ID: 0344
Revises: 0343
Create Date: 2026-11-24
"""

from __future__ import annotations

from alembic import op

revision = "0344"
down_revision = "0343"
branch_labels = None
depends_on = None

_TABLE = "opportunity_audit_daily"
_CK = "ck_opp_audit_miss_category"

#: 0260 之后在用的七个名字(五个老名 + DEC-239 D7 的两个)
_PREV = (
    "radar_blind",
    "court_rejected",
    "gate_blocked",
    "execution_missed",
    "radar_flip_no_bet",
    "unruled_on_table",
    "not_in_view",
)
#: DEC-340 新增的三格(与 `opportunity_ledger.OUTCOMES` 去掉 bought 同名)
_NEW_ONLY = ("passed", "blocked", "unseen")

_COMMENT_NEW = (
    # ⚠️ 字面 SQL 里冒号后紧跟单词会被 SQLAlchemy 当绑定参数(0260 首跑栽过)⇒ 不用冒号接单词
    "漏票归因(DEC-340 · 2026-11-24 起写新名 · 与机会账 desk_outcome 同一套说法)· "
    "passed 看过并放过(旧 court_rejected)· blocked 被底线拦 · unseen 在视野里没人答(旧 unruled_on_table / gate_blocked)· "
    "not_in_view 不在视野(旧 radar_blind)· radar_flip_no_bet 雷达翻转但没立项 · execution_missed 执行没成(旧类 · 不再判)。"
    "旧名行不改写,读方按 opportunity_audit_job.canon_category() 折算"
)
_COMMENT_PREV = (
    "四类归因(DEC-239 D7 · 2026-09-25 起写新名)· unruled_on_table 上桌未裁(旧 gate_blocked)· court_rejected 研判否了 · "
    "not_in_view 不在视野(旧 radar_blind)· radar_flip_no_bet 雷达翻转但没立项 · execution_missed 执行没成。"
    "旧名行不改写,读方按 opportunity_audit_job.canon_category() 折算"
)


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _set_check(vals: tuple[str, ...]) -> None:
    op.execute(f"ALTER TABLE {_TABLE} DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(
        f"ALTER TABLE {_TABLE} ADD CONSTRAINT {_CK} "
        f"CHECK (miss_category IS NULL OR miss_category IN ({_in(vals)}))"
    )


def upgrade() -> None:
    _set_check((*_PREV, *_NEW_ONLY))
    op.execute(f"COMMENT ON COLUMN {_TABLE}.miss_category IS '{_COMMENT_NEW}'")


def downgrade() -> None:
    # contract:新名行改回旧名,再收回旧 CHECK(回滚后写方也得回旧版,否则 INSERT 被拒)
    op.execute(
        f"UPDATE {_TABLE} SET miss_category = 'court_rejected' WHERE miss_category = 'passed'"
    )
    op.execute(
        f"UPDATE {_TABLE} SET miss_category = 'unruled_on_table' "
        "WHERE miss_category IN ('unseen', 'blocked')"
    )
    _set_check(_PREV)
    op.execute(f"COMMENT ON COLUMN {_TABLE}.miss_category IS '{_COMMENT_PREV}'")
