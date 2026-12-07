"""0173 · `wiring_registry` 接线契约层(治本件 · 用户 2026-08-29 拍板)

## 它治什么

本轮审计查出的三个病灶 —— F0 赋轨断线 / 档案被整体扔掉 / 孤儿队列每天空转 ——
**是同一个病**,49 条台账里至少 17 条也是它:

> **系统里每一条「连接」都是单边声明的。** 有人建了字段 / 建了表 /
> 在 DEC 里承诺了一步接线 / 在 spec 里写了一条规则,另一端要么从来没建、
> 要么后来死了。**没有任何机制强制「两边都在、两边都在动」。**

台账原文自己就把病写出来了:`#267`「表建了**零写方**」· `#260`「11 个 MCP 工具**零读方**」·
`#112`「只有卡面文字,**没有机器闸**」· `#266`「检出了**只写日志没人看**」·
`#209`「**靠 spec 文本防漏派已经失败过一次**」。

## 为什么已有的三个部分解药没治住

| 已有 | 覆盖 | 为什么没治住 |
|---|---|---|
| `docs/generated/TABLES.md` 写方×消费方矩阵 | 表级 | 静态文本 · 🔴 自带免责声明「不等于该修」⇒ 没人动 |
| `constant_registry` 探针+状态 | 常量 | **它自己 52.5% 是 `no_probe`** —— 解药自身断线 |
| `orphan_output_patrol` | 产出文件 | 不覆盖字段 / 规则 / DEC 承诺 |
| `CHECKERS.md` ORPHAN | 自检器 | 只核**文件在不在**,不核**在不在动** |

⇒ 治本 = 把「接线」变成**一等对象**:有 ID、有探针、有状态、每天跑、上卡面、CI 卡得住。

## 三条硬约束**落在 DB 层**(不靠代码自觉 · 这是本迁移存在的理由)

1. **`status='active'` 必须 `counterproof_ok=true`** ——
   每条 active wire 必须先证明「探针在连接真断时会返假」。
   本项目已两次栽在「永远绿的守卫」上(点火席 verify / ISSUE-0818A),
   而**一个永远绿的守卫和没有守卫在 CI 上长得一模一样,前者更坏**。
2. **`status='grandfathered'` 必须有 `waiver_until` + `waiver_reason`** ——
   存量断线允许分期,但**不许无到期日**(用户 2026-08-29:新增零容忍,存量必须带期限)。
   `waiver_until` 只允许 grandfathered 用,防别的状态偷挂豁免。
3. **`status='retired'` 必须在 `status_detail` 里写 `retired_reason`** ——
   用户 2026-08-29 原话:(略)。
   ⇒ 退役必须**说得出它服务的东西也退了**,不许「标退役了事」。

## `liveness_sql` 契约

必须返回**恰好一行三列**:`producer_alive boolean, consumer_alive boolean, detail jsonb`。
四种判定由审计 job 机械得出(不由人写):

| producer | consumer | status |
|---|---|---|
| false | false | `never_wired` |
| false | true | `dead_producer` |
| true | false | `dead_consumer` |
| true | true | `active` |

⚠️ **纯新建表,不动任何既有对象** ⇒ 回滚安全(down 直接 drop)。
"""

from __future__ import annotations

from alembic import op

revision = "0173"
down_revision = "0172"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS wiring_registry (
            wire_id           text PRIMARY KEY,
            kind              text        NOT NULL,
            producer_ref      text        NOT NULL,
            consumer_ref      text        NOT NULL,
            liveness_sql      text        NOT NULL,
            counterproof_sql  text        NOT NULL,
            counterproof_ok   boolean     NOT NULL DEFAULT false,
            counterproof_at   timestamptz,
            declared_by       text        NOT NULL,
            status            text        NOT NULL,
            status_detail     jsonb       NOT NULL DEFAULT '{}'::jsonb,
            waiver_until      date,
            waiver_reason     text,
            last_checked_at   timestamptz,
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT ck_wiring_kind CHECK (
                kind IN ('table', 'field', 'rule', 'promise')
            ),
            CONSTRAINT ck_wiring_status CHECK (
                status IN ('active', 'never_wired', 'dead_producer',
                           'dead_consumer', 'retired', 'grandfathered')
            ),
            -- 🔴 硬约束 1:active 必须先跑通反向自测(治「永远绿的守卫」)
            CONSTRAINT ck_wiring_active_needs_counterproof CHECK (
                status <> 'active' OR counterproof_ok IS TRUE
            ),
            -- 🔴 硬约束 2:grandfathered 必须带到期日 + 理由(存量分期,不许无期)
            CONSTRAINT ck_wiring_waiver_complete CHECK (
                status <> 'grandfathered'
                OR (waiver_until IS NOT NULL AND waiver_reason IS NOT NULL)
            ),
            -- 🔴 硬约束 2b:waiver 只归 grandfathered 用(防别的状态偷挂豁免)
            CONSTRAINT ck_wiring_waiver_scope CHECK (
                waiver_until IS NULL OR status = 'grandfathered'
            ),
            -- 🔴 硬约束 3:retired 必须写清依据(不许「标退役了事」· 用户 08-29 点名)
            CONSTRAINT ck_wiring_retired_needs_reason CHECK (
                status <> 'retired' OR (status_detail ? 'retired_reason')
            )
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_wiring_registry_status ON wiring_registry (status)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_wiring_registry_waiver "
        "ON wiring_registry (waiver_until) WHERE waiver_until IS NOT NULL"
    )
    op.execute(
        "COMMENT ON TABLE wiring_registry IS "
        "'接线契约层 · 每条 wire = 一个被声明过的连接(生产方↔消费方)· "
        "每日 run_wiring_audit 跑 liveness_sql 机械定状态 · CI 硬闸读它'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wiring_registry")
