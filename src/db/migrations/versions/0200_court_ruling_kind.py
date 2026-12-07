"""0200 · `trigger_ledger` 加 `court_ruling_kind` —— 把庭的「三选一」从散文变成可判据

## 病:决议必达终态,但「达到了没有」只有人读得出来

`daily_council` 开场必办①对 fired 未成交的腿写死了三选一:
① 按原腿重新武装 / ② 价格已走高改突破腿·竞价腿追入 / ③ `court_dispose` 终态。

庭确实每次都裁了,`court_ruling` 里写得清清楚楚。**但那是散文。**
机械层无法回答「这次裁的是哪一条」,于是也就无法回答「裁完之后落地了没有」。

**实证(AUDIT-2026-08-31 A-16)**:2026-08-30 庭 seg0 裁 XXXXXX `#1586` 甜点腿
「①按原腿重新武装」(`court_ruling_at` = 08-31 02:23),而 PG 现查 `#1586` 仍
`fired/disposed`、**无任何接续腿**;plan `918654a2` 的 sweet 腿仍指向这条死腿
⇒ 08-31 全天 34.10 区间**无腿承接**,而台账与卡面都还印着「甜点腿」。
盘前作战会靠人读出来了(冲突②),**机器一声没吭**。

## 为什么不去解析 `court_ruling` 文本

三选一在散文里的写法五花八门(实测:「选①按原腿语义维持不动」/「选②价格已走高时改
突破腿追入」/「选③给终态(销账,不重新武装)」/「①按原腿重新武装」),而**判错的代价是
双向的**:漏判 = A-16 继续发作;误判 = 给一条已经正确销账的腿天天报假故障,
而「假故障是训练人忽略告警最快的方式」(`ops_digest` 原话)。
⇒ **不猜,改成写入侧结构化。** 判据零文本解析。

## 为什么不复用已有的列

- `disposed_action` = **机械章**(`eod_sweep` 写),DEC-173 ISSUE-21 明令与人裁章正交并存,
  不许互相覆盖 —— 往里塞人裁的分类是同一个错的反向。
- `status` = 腿自己的生命周期,答不了「庭希望接下来发生什么」。
- `court_ruling` 保持散文不动:**理由必须还是人话**,本列只加一个分类维,不取代它。

## 四个枚举值 = 庭的三选一 + 一个如实项

- `rearm_same`    ① 按原腿重新武装(期望:出现新的活腿)
- `rearm_changed` ② 改腿型/改价追入(期望:出现新的活腿,腿型可以不同)
- `dispose`       ③ 销账终态(期望:不再有腿,**本项不进队列**)
- `hold_as_is`    ④ 按原腿语义维持不动、不产生新腿(如 advisory 信息腿)——
  它在 spec 的三选一里没有名字,但实测庭用过(`#1476` XXXXXX),
  **如实给它一个值,好过逼庭在三个都不对的选项里挑一个**

🔴 **旧行留 NULL,判据只认非空** —— 不回填、不猜。
`court_ruling` 是每日动作,存量几天内自然轮空;
**用文本解析去回填历史,正是上面刚论证过不该做的那件事。**

Revision ID: 0200
Revises: 0199
"""

from __future__ import annotations

from alembic import op

revision = "0200"
down_revision = "0199"
branch_labels = None
depends_on = None

_KINDS = ("rearm_same", "rearm_changed", "dispose", "hold_as_is")


def upgrade() -> None:
    op.execute("ALTER TABLE trigger_ledger ADD COLUMN IF NOT EXISTS court_ruling_kind text")
    op.execute("ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS ck_trigger_court_ruling_kind")
    op.execute(
        "ALTER TABLE trigger_ledger ADD CONSTRAINT ck_trigger_court_ruling_kind "
        f"CHECK (court_ruling_kind IS NULL OR court_ruling_kind IN {_KINDS!r})"
    )
    op.execute(
        "COMMENT ON COLUMN trigger_ledger.court_ruling_kind IS "
        "'庭对这条腿裁的是三选一里的哪一条(rearm_same / rearm_changed / dispose / hold_as_is)· "
        "🔴 它存在的唯一理由 = 让「裁完落地了没有」变成机械可判:"
        "rearm_* 之后若不出现活腿,就是决议停在文字上(AUDIT-2026-08-31 A-16 · 601899 #1586)· "
        "NULL = 本列上线前的旧行,判据一律跳过(不回填、不用文本猜)'"
    )
    # 判据按「rearm_* 且时间在 X 之后」反查 ⇒ 只索引非空行
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_trigger_court_ruling_kind "
        "ON trigger_ledger (code, court_ruling_kind, court_ruling_at) "
        "WHERE court_ruling_kind IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_trigger_court_ruling_kind")
    op.execute("ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS ck_trigger_court_ruling_kind")
    op.execute("ALTER TABLE trigger_ledger DROP COLUMN IF EXISTS court_ruling_kind")
