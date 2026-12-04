"""0197 · 拍板 #12(略)的账 —— `decisions.redflag_advisory`

## 病:「入账」那半个字从来没有实现

DEC-202 拍板 #12 原文:(略)。
现查(2026-08-30 全量对账)代码只做了**提示**那一半:

```python
notes.append("… 照常下注即视为推翻,reasons/falsification 必须逐旗回应并附反证数据(拍板 #12)")
```

而 `advisory_notes` 自己的字段定义写着 **`exclude=True` 不入 INSERT · 只回贴 response**
⇒ **`decisions` 表里没有任何一列记录「这一笔当时命中了哪几面 advisory 旗、推翻了没有」**。

后果是双重的:
1. **事后查不出** —— 复盘问「这笔买入当时商誉旗是亮的吗」,答不上来;
2. 它是 v6 施工纪律 3 明令禁止的形态 —— **「要求 LLM 记得做 X」一律改机械后置步**
   (`00-PLAN §4.3`,D 组写 spec 时的第一红线)。一条只存在于提示文案里的规则,
   跟没有这条规则在数据上**长得一模一样**。

## 治法:照抄 `gate_waivers`(0194)的成功形态

0194 治的是同型病(「一道闸可以 100% fail-open 而所有读数正常」),做法 = **落列**。
本列同构:

```json
{"as_of": "2026-08-28",
 "hits": ["goodwill", "pledge"],        // advisory ∧ flag —— 上桌必答的那几面
 "no_data": ["ocf_triangle"],           // advisory ∧ no_data —— 如实标缺维
 "rebuttal_len": 138}                   // 提交时 disconfirming_evidence 的长度(0 = 没附)
```

给出的两个读数:
- 按 `decision_id` 回查「**这一笔**当时哪几面旗是亮的」;
- `count(*) FILTER (WHERE redflag_advisory->>'rebuttal_len' = '0'
   AND jsonb_array_length(redflag_advisory->'hits') > 0)` = **无反证推翻率**,
  即「拍板 #12 被违反了多少次」——**这个数此前不可计算**。

🔴 **本迁移只建账,不建闸**:是否把「advisory 命中 ∧ 买入 ∧ 无反证」升成硬拦,
是哲学层动作(它与反向证据门对称,但反向证据门管的是「达标却缩手」,
这一道管的是「有雷却照买」),须用户单独拍板。先让它**可计量**——
不可计量的违规,讨论要不要拦是空谈。

Revision ID: 0197
Revises: 0196
"""

from __future__ import annotations

from alembic import op

revision = "0197"
down_revision = "0196"
branch_labels = None
depends_on = None

#: 三个 domain 视图(`SELECT *` ⇒ 列集在 CREATE 时被物化,加列**不会**传播)
_VIEWS: tuple[tuple[str, str], ...] = (
    ("view_stocks_decisions", "stocks"),
    ("view_futures_decisions", "commodity_futures"),
    ("view_lh_decisions", "lh_pig"),
)


def _recreate_views() -> None:
    for view, dom in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view}")
        op.execute(f"CREATE VIEW {view} AS SELECT * FROM decisions WHERE domain = '{dom}'")


def upgrade() -> None:
    op.execute("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS redflag_advisory jsonb")
    op.execute(
        "COMMENT ON COLUMN decisions.redflag_advisory IS "
        "'拍板 #12 的账 · 下注当时的 advisory 旗面 + 是否附了反证。"
        "键 = as_of / hits(advisory∧flag · 上桌必答)/ no_data(advisory∧no_data · 如实标缺维)/ "
        "rebuttal_len(提交时 disconfirming_evidence 长度 · 0 = 没附)。"
        "NULL = 该笔未过闸门18(非买入类 / 闸读失败 —— 后者另见 gate_waivers)。"
        "🔴 只建账不建闸:升硬拦须用户拍板'"
    )
    # 部分索引 —— 只索引真有旗的行(绝大多数行是 NULL,全索引是浪费)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_decisions_redflag_advisory "
        "ON decisions USING gin (redflag_advisory) "
        "WHERE redflag_advisory IS NOT NULL"
    )
    # 🔴 **加列的配套义务:三个 domain 视图必须同刷**(铁律 33 · 0022 立的先例 · 0194 复述)
    #    ⚠️ 本迁移**又一次被那道守卫当场抓到**(`test_decisions_view_table_parity` 3 failed)——
    #    我在写 0197 时读了 0194 的代码却没读它的注释,而那段注释第一句就是这条义务。
    #    0194 自己写着「它不是装饰」;这是它第二次证明这句话。
    _recreate_views()


def downgrade() -> None:
    # 🔴 先拆视图再删列 —— 视图是 `SELECT *`,列集已进依赖图,直接 DROP COLUMN 会被 PG 拒
    #    (`DependentObjectsStillExist`)。**两侧都要动**,只补 upgrade 一侧在正向跑里看不出来。
    for view, _ in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view}")
    op.execute("DROP INDEX IF EXISTS ix_decisions_redflag_advisory")
    op.execute("ALTER TABLE decisions DROP COLUMN IF EXISTS redflag_advisory")
    _recreate_views()
