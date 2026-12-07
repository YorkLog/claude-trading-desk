"""0135 · `event_inbox` 加 `policy_urgent` 事件类(2026-08-16 · 用户拍板新闻筛选口径)

## 为什么要新开一类

2026-08-15 实测:机械哨兵近 30 天推的 15 条快讯卡里,**0 条对我们可执行** ——
韩国涉毒犯罪 / 日本家庭消费 / OpenAI 安全评估 / 纳指ETF停牌 / 玉禾转债停牌。
命中的是「调查/停牌/逮捕」这些词在**完全无关语境**里的出现。
根因:`_scan_cls_urgent` **从来没有按持仓/预案过滤**(隔壁 `_scan_moves` 有,快讯这条没有)。

同时反过来:18 个加急词里**一个宏观/政策词都没有** ⇒ 近 7 天 1,054 条政策类快讯
**一条都进不来**。⇒ 个股侧噪声 100%,宏观侧覆盖 0%,两头都错。

用户 2026-08-16 拍板:
- **个股侧**收到「持仓 + 活跃预案票」(叠加加急词后实测 **0.0 条/天** —— 平时完全静默,
  只有我们真正持有或已挂预案的票出事才响。哨兵本该如此:没消息就是没消息)
- **宏观侧**全量落进研究会/哨兵材料面,**只有极硬的即时弹卡**(硬政策词 18.6 条/天里
  大半是加美关税、印度出口税这类国际新闻,按词全推一周就会被忽略)

## 为什么用 `sector` 承载政策主题

`event_inbox` 去重键 = `(trade_date, event_type, COALESCE(code,''), COALESCE(sector,''), direction)`。
政策事件没有 `code`,若 `sector` 也空,则**一天只能记一条政策事件**(降准和降息同日发生时
第二条会被静默去重掉)。把政策主题写进 `sector`(如 `降准`)⇒ 去重键天然变成
**「一天一个主题一张卡」**,既防重复刷屏又不吞掉不同主题。
同时满足既有 `ck_event_inbox_subject`(code 或 sector 非空)⇒ 不必放宽那条约束。

⚠️ 0135 · DEC-172(event_inbox)相关 · 重大变更需用户当场拍板
"""

from __future__ import annotations

from alembic import op

revision = "0135"
down_revision = "0134"
branch_labels = None
depends_on = None

_OLD = "event_type = ANY (ARRAY['position_move','plan_move','sector_spike','cls_urgent'])"
_NEW = (
    "event_type = ANY (ARRAY['position_move','plan_move','sector_spike',"
    "'cls_urgent','policy_urgent'])"
)


def upgrade() -> None:
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT ck_event_inbox_type")
    op.execute(f"ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type CHECK ({_NEW})")


def downgrade() -> None:
    # 回滚前先清掉新类型行,否则加约束会失败(诚实删,不静默改成别的类型冒充历史)
    op.execute("DELETE FROM event_inbox WHERE event_type = 'policy_urgent'")
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT ck_event_inbox_type")
    op.execute(f"ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type CHECK ({_OLD})")
