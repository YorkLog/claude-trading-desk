"""DEC-172 · accounts 补种子 'shadow_plan'(治 v4 影子净值自上线日起每日 FK 崩)

Revision ID: 0113
Revises: 0112
Create Date: 2026-08-04

⚠️ DEC-172 钦定(2026-08-04)· 重大变更需用户当场拍板 · 不允许凭感觉删除

## 现场(2026-08-04 日志真核 · 本次自审复查抓出 · Cowork 没报)

```
2026-08-04 00:54:00 | ERROR | job_fail id=shadow_nav_eod op=shadow_nav_eod
  err=ForeignKeyViolation: insert or update on table "nav_eod_snapshot" ...
  DETAIL:  Key (account_id)=(shadow_plan) is not present in table "accounts".
```

`job_shadow_nav_eod`(每交易日 22:54 本地)**自 v4 上线日起每天崩**,`shadow_plan` 纪元
的影子净值**一行没写过** ⇒ DEC-163 KPI③「影子净值 vs 实际净值差」(= 系统建议与实际执行的
偏差可视化 · 周会驾驶舱表②)在 v4 下**恒空**,而 KPI 空跟 KPI 好看长得一模一样。

## 真因(expand 只做了一半)

- `0098`(DEC-163)建旧纪元时**同时**做了两件:种子 `accounts('shadow_r4')` + 建 shadow_positions;
- `0110`(DEC-171 批2)加 `shadow_positions.epoch` 引入新纪元 `shadow_plan`,
  切换 runbook 又把 `SHADOW_PLAN_START_DATE` 设成 2026-08-03 激活它 ——
  **但没人补 `accounts('shadow_plan')` 种子行**。`nav_eod_snapshot.account_id` 有 FK 到 accounts,
  于是新纪元每次落 NAV 必炸。

「加了新纪元的列与开关,却没加它的账户行」= expand 只做了一半;`0098` 的两件套是正确范式,
本 migration 把漏掉的那件补上。

## 关键约束:is_system_managed=FALSE

与 `shadow_r4` 完全同款 —— 不进 `list_system_managed_account_ids`,故 NAV/止损/holdings 快照/
intel_jobs 等 per-account 生产逻辑**全部天然跳过**;它的存在**只**为满足 FK 并让
`query_nav_eod_snapshot(account_id='shadow_plan')` 用同一个工具读第二条曲线。
影子持仓仍住 `shadow_positions`(不落 holdings 表 · 影子账本与真实账本隔离)。

## 铁律 33:accounts 无挂 view(pg_views 实查)⇒ N/A。铁律 35:纯 expand(仅 INSERT 种子行)。

## 真测验证
```sql
SELECT account_id, is_system_managed FROM accounts WHERE account_id LIKE 'shadow%';
SELECT account_id, count(*) FROM nav_eod_snapshot GROUP BY account_id;  -- shadow_plan 应开始有行
```
"""

from __future__ import annotations

from alembic import op

revision = "0113"
down_revision = "0112"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO accounts (account_id, name, is_system_managed) "
        "VALUES ('shadow_plan', "
        "'影子组合 v4(机械跟随 daily_council/endgame_plan 下注单 · DEC-163 KPI③ 新纪元)', FALSE) "
        "ON CONFLICT (account_id) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM nav_eod_snapshot WHERE account_id = 'shadow_plan'")
    op.execute("DELETE FROM accounts WHERE account_id = 'shadow_plan'")
