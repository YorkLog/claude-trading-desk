"""A22-P2-10(REPAIR-PLAN-2026-07-23 FIX-11b)· sentiment_phase_daily 双槽双行留痕(2026-07-23)

Revision ID: 0100
Revises: 0099
Create Date: 2026-07-23

⚠️ REPAIR-PLAN-2026-07-23 拍板③ 案A 配套(用户拍板(略))· 铁律 11:
   重大变更需用户当场拍板 · 不允许凭感觉删除。

## 为什么
   0096 建表 PK=(date) 单行 · 20:00 verified ON CONFLICT 整行覆盖 15:12 intraday →
   intraday 判定值不留痕(修正率 2/4 天仅日志可见)· ebb 误判自动降档(trigger_scan 读
   15:12 实时相位)事后无从审计(A22-P2-10)。改 PK=(date,slot):每日 intraday/verified
   两行并存 · 同槽重跑仍幂等。

## 改动(纯 expand · 铁律 35)
   1. PK (date) → (date, slot)(slot 列 0096 起即存在 NOT NULL + CHECK · 无需加列)
   2. 零数据迁移:存量 9 行真核(2026-07-23)= 8 行 verified + 1 行 intraday(当日 15:12 行 ·
      当晚 verified 槽自然补双行)→ 计划句「存量行 slot='verified' 回填」按数据实况为 no-op
      (历史行已全 verified · 今日 intraday 行如实保留 provenance · 不改标)。
   3. 铁律 33 不适用:0 view 依赖(pg_views 真核 2026-07-23)。

## 配套代码(同批 FIX-11c · 部署=migration → pm2 restart 一次)
   写方 src/db/sentiment_phase.py ON CONFLICT (date)→(date,slot);读方三函数双行适配
   (latest=computed_at 最后写入者 · get=偏 verified · recent=DISTINCT ON (date) 偏 verified);
   MCP 读方 query_sentiment_phase 批3 FIX-25(Cowork app 重启激活)。
   ⚠️ 旧写方代码对新 PK 的 ON CONFLICT (date) 会报错 → migration 与 pm2 restart 同窗执行
   (下一写入时点 = 北京 20:00 verify 槽 · 部署窗在其前)。

## 真测验证(post-upgrade · 双库)
```sql
SELECT pg_get_constraintdef(oid) FROM pg_constraint
WHERE conrelid='sentiment_phase_daily'::regclass AND contype='p';
-- 期望:PRIMARY KEY (date, slot)
```
"""

from __future__ import annotations

from alembic import op

revision = "0100"
down_revision = "0099"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("sentiment_phase_daily_pkey", "sentiment_phase_daily", type_="primary")
    op.create_primary_key("sentiment_phase_daily_pkey", "sentiment_phase_daily", ["date", "slot"])


def downgrade() -> None:
    # 回滚前提:同日双行需先人工收敛回单行(保留 verified 无则 intraday)· 否则 PK(date) 冲突
    op.execute(
        """
        DELETE FROM sentiment_phase_daily a
        USING sentiment_phase_daily b
        WHERE a.date = b.date AND a.slot = 'intraday' AND b.slot = 'verified'
        """
    )
    op.drop_constraint("sentiment_phase_daily_pkey", "sentiment_phase_daily", type_="primary")
    op.create_primary_key("sentiment_phase_daily_pkey", "sentiment_phase_daily", ["date"])
