"""0140 · 预案三不变量的载体层(2026-08-16 · 阶段 2 线A · 机器⑤ 预案状态机是补丁堆)

## 病因量化(开工先量化 · 关联口径错了一次,已订正)

⚠️ **第一版我按 `trigger_ledger.source_decision_id = trade_plans.plan_id` 关联,读出「0 命中」。
   那是错的** —— 真正的关联列是 `trigger_ledger.playbook_id`。
   `source_decision_id` 两张表**各自都有**,指向的是 `decisions`,不是彼此。
   🔑 本轮第二次「先怀疑口径,而怀疑对象是自己的查询」(第一次见 DEC-186)。

按正确关联重测(真核 @2026-08-16):

| 不变量 | 当前真值 |
|---|---|
| ① 载体单不得死在活腿之前 | 全窗 34 对关联里 16 对不一致,但**活腿那 5 条全部是合法的**(见下)⇒ 真正的病灶面 = ISSUE-46 那一半,当前 **0 条**(已被 08-12 daily_council 手工根治),本批是**把手工变成机械** |
| ② 配对腿原子性 | `pipeline='intraday_t'` 仅 1 行(做T 卡 08-17 才 live 首跑)⇒ **载体先建,数据在路上** |
| ③ 终态释放唯一键 | `2df4b809`(expired)正占着 `(2026-08-17, main, XXXXXX, reduce, main)`,新单只能改 `side=sell` 绕过 ⇒ **台账语义标错** |

## 🔴 ① 的方向:我的第一版设计在 ship 前被实测推翻

第一版写的是 `plan.expiry := max(活腿 expiry)`(**双向对齐**),依据是「活腿里有 5 条不一致」。
再核那 5 条:**全部 `tier='executable'`**,`#1357/#1362/#1365` armed **08-12** → expiry **08-19**,
`#1377/#1379` armed **08-14** → **08-21** —— 正好是 `_cap_executable_expiry` 的
`min(武装方给的, 武装日 + 5 交易日)`(`EXECUTABLE_EXPIRY_TRADING_DAYS = 5`)。

⇒ **那不是漂移,是刻意的武装上限。** 两个 `expiry` 是**两个不同的概念共用了一个词**:
- `trigger.expiry`(executable)= **这条扳机武装多久**(5 交易日后须按新数据重武装)
- `plan.expiry` = **这个预案 / thesis 有效多久**(法庭定 · 可以是三周后)

双向对齐会把 5 天武装上限**传播成预案寿命** ⇒ 法庭定到 09-11 的单在 08-19 死掉。
**那不是修复,是把一个正确的设计毁掉。**

⇒ 改成**单向:只抬不降** —— 正是 ISSUE-46 建议① 的原文
「任一 leg 所生成 trigger 的 expiry 不得晚于 plan 的 expiry(晚则拒收或**自动抬 plan expiry**)」。
由 plan 让步而不是拒收腿:法庭改腿是**已经作出的裁决**,拒收等于让载体层否决裁决庭。

🔑 **这是本轮第 11 次「病因描述被实测订正」,也是第一次订正的是我自己刚写的方案。**
教训与前 10 次同形:**「有 N 条不一致」是现象,「它们为什么不一致」必须逐条看过再定方向。**

## 本迁移做两件(其余在代码层)

### ① `pair_id` —— 配对腿显式关联(不变量② · ISSUE-47 建议③)

做T 是「卖了再买回来」两条腿配对,现在**靠 `side` 分居两张 plan**,
哨兵否掉买回腿、卖腿继续 armed ⇒ 自平衡方案被切成**裸减仓单**(08-11 实测,
没造成损失纯属用户当日全执行侧主动暂缓)。加显式配对 id,让(略)有 SQL 抓手。

### ② 唯一键改 **partial** —— 终态不占键(不变量③ · 挂起项 C)

🔴 **这不是放宽 DEC-171 的「预案同标同向唯一」,是把它读对**:
那条契约的病灶是 XXXXXX「25 条卖出令全部没有结局」= **25 张活单**。
终态单是历史记录,不是活单。挂起项 C 自己也写着「**『已终态单仍占唯一键』本身是载体层缺陷**…
唯一键的粒度设计,把互不冲突的事强行变成互斥」。

🔑 **改完之后两条契约互相加强而不是互相打架**:此前「达到终态」不释放任何东西,
系统没有任何机械理由去驱动决议走向终态;现在终态**释放席位**,
「决议必达终态」第一次有了正向激励。

⚠️ 终态集 = `expired / executed / vetoed / unchecked`(单一真相 =
`trade_plans.TERMINAL_STATUS`,本迁移的谓词与它同源,`test_terminal_set_matches_index` 钉住)。

## 铁律核对

- **33**:`trade_plans` **无 view** 依赖(`pg_views` 真核只有 decisions 三个 view)⇒ 不适用
- **35**:纯 expand(加列 + 换索引,零 drop 列)· 部署后 scheduler 重启
- **41.5**(拿改动语义核已拍板清单):本改动业务语义 =「让已经结案的预案不再占位 +
  给配对腿一个 id」。逐条核 —— DEC-171「同标同向唯一 / 决议必达终态」(**读对不是放宽**,见上)·
  挂起项 C(**正是本条的处置建议**)· ISSUE-47 建议③(同)· §6.2 已拍板不做清单未触碰。

⚠️ 阶段 2 线A · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-187-plan-invariants-2026-08-16.md
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0140"
down_revision = "0139"
branch_labels = None
depends_on = None

_OLD_UQ = "uq_trade_plans_date_account_code_side_pipeline"
_NEW_UQ = "uq_trade_plans_live_identity"
#: ⚠️ 与 `src.db.trade_plans.TERMINAL_STATUS` 同源(单测钉住两者一致)
_TERMINAL = ("expired", "executed", "vetoed", "unchecked")
_PRED = "status NOT IN (" + ", ".join(f"'{s}'" for s in _TERMINAL) + ")"


def upgrade() -> None:
    op.add_column(
        "trade_plans",
        sa.Column(
            "pair_id",
            sa.Uuid,
            comment="配对腿组 id(ISSUE-47)· 做T 卖腿/买回腿同 pair_id ⇒ 否决一条必须同时处置另一条。"
            "NULL = 非配对单(绝大多数)",
        ),
    )
    op.create_index(
        "ix_trade_plans_pair",
        "trade_plans",
        ["pair_id"],
        postgresql_where=sa.text("pair_id IS NOT NULL"),
    )

    # 唯一键:全表 → **只约束活单**(终态行是历史,不占席位)
    op.drop_constraint(_OLD_UQ, "trade_plans", type_="unique")
    op.execute(
        f"CREATE UNIQUE INDEX {_NEW_UQ} ON trade_plans "
        f"(trade_date, account_id, code, side, pipeline) WHERE {_PRED}"
    )


def downgrade() -> None:
    # 🔴 回滚前提:必须先确认没有「同键多活单 + 同键终态单」并存的行,
    #    否则重建全表唯一约束会失败。这是**有意的**:降级本就该在有冲突时停下来,
    #    而不是替人选一条删掉。
    op.execute(f"DROP INDEX IF EXISTS {_NEW_UQ}")
    op.create_unique_constraint(
        _OLD_UQ, "trade_plans", ["trade_date", "account_id", "code", "side", "pipeline"]
    )
    op.drop_index("ix_trade_plans_pair", table_name="trade_plans")
    op.drop_column("trade_plans", "pair_id")
