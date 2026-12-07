"""0181 · 承诺总账分类列(`pending_work.category`)· 用户 2026-08-29 拍板

## 它治什么:**一张表把五种性质完全不同的东西混装,于是「永远清不完」**

用户 2026-08-29 原话:(略)

前半句是真的,后半句只对了一部分 —— 真正的病**不是条数多,是混装**:

| 性质 | 例 | 「清零」对它意味着什么 |
|---|---|---|
| **缺陷** defect | #279 挂钟依赖测试普查 | 系统做坏了的事 ⇒ **必须清零**,带着它下单是错的 |
| **日历** calendar | #39 2027-01-31 激进期期满回滚 | 「没做完」不是问题,**是还没到** ⇒ 清零它 = 把 DEC-165 钦定事项删掉 |
| **研究议程** research | #244/#245/#246 预注册研究 | 「我们还不知道的事」⇒ **永远清不完**,要求它清零 = 永远不能下单 |
| **已裁定结论** conclusion | #200 南向不接 | 是**结论**不是欠账 ⇒ 搬进地图后销 |
| **专项工作量** project | #221 skill 全审 | 消 = **做掉**,不是删掉 |

五种混在一起 ⇒ 用户看到的永远是(略),而其中只有 ~7 条是真的欠他。
**这就是「永远消不完」的机制** —— 不是条数,是分母里混了四种本来就不该清零的东西。

## 加列之后「台账清零」变成一个能达成且有意义的目标

默认视图(`query_pending_work` / 18:20 运维日报)**只看 `defect`**;
日历、研究议程、结论、专项各自待在自己的视图里,**照常有 due_date 到期提醒**
(日历条目的价值全在到期那一天响,过滤掉它们才是真的删)。

## 🔴 约束落在 `confirmed` 那一格,不落在 `detected`

- `detected` = 机器扫出来的原始堆 ⇒ **允许 category 为空**(机器分不了类,硬填就是编)
- `confirmed` = 周会人裁「这条确实还欠着」⇒ **必须已定类**(CHECK 约束)

⇒ 定类发生在唯一有上下文的那一刻,与「date 型必须给 due_date」同一道理:
**入账前先说清它是哪种账**,而不是入账三周后再来猜。

## 存量回填由 `scripts/seed_pending_work_category.py` 做(逐条,不批量猜)

45 条 confirmed 逐条定类是一次**有价值的逐条裁定**,不是数据搬运 ——
所以它写成幂等脚本 + 显式清单,不写在本迁移里(迁移只管结构)。
已 resolved/dropped 的 187 条**不回填**:销掉的账不需要分类,留 NULL 是诚实的。
"""

from __future__ import annotations

from alembic import op

revision = "0181"
down_revision = "0180"
branch_labels = None
depends_on = None

#: 五类 · 与 `src.db.pending_work.CATEGORIES` 单一真相同源(那边导入本值的字面量)
_CATEGORIES = ("defect", "calendar", "research", "conclusion", "project")


def upgrade() -> None:
    op.execute("ALTER TABLE pending_work ADD COLUMN IF NOT EXISTS category text")
    op.execute("ALTER TABLE pending_work DROP CONSTRAINT IF EXISTS ck_pw_category")
    op.execute(
        "ALTER TABLE pending_work ADD CONSTRAINT ck_pw_category CHECK ("
        "category IS NULL OR category IN (" + ", ".join(f"'{c}'" for c in _CATEGORIES) + "))"
    )
    # 🔴 约束只压 confirmed —— detected 是机器原始堆,逼它分类等于逼机器编
    op.execute("ALTER TABLE pending_work DROP CONSTRAINT IF EXISTS ck_pw_confirmed_needs_category")
    op.execute(
        "ALTER TABLE pending_work ADD CONSTRAINT ck_pw_confirmed_needs_category CHECK ("
        "status <> 'confirmed' OR category IS NOT NULL) NOT VALID"
    )
    # NOT VALID = 建约束时不回扫存量(存量 45 条由 seed 脚本逐条定类后再 VALIDATE)。
    # 新写入从这一刻起就被压住 —— 先立规矩再补存量,顺序反过来会有一个无约束窗口。
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_pending_work_category_status "
        "ON pending_work (category, status)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_pending_work_category_status")
    op.execute("ALTER TABLE pending_work DROP CONSTRAINT IF EXISTS ck_pw_confirmed_needs_category")
    op.execute("ALTER TABLE pending_work DROP CONSTRAINT IF EXISTS ck_pw_category")
    op.execute("ALTER TABLE pending_work DROP COLUMN IF EXISTS category")
