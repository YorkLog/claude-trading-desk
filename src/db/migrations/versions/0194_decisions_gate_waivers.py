"""0194 · DEC-204 / `pending_work#299` · `decisions.gate_waivers` —— 让 fail-open 可查

## 病:一道闸可以连续 100 pct fail-open,而所有读数都完全正常

2026-08-30 按「查判据结构不查计数」逐条过完 19 道闸,**判据输入侧没有一道结构性惰性**。
真缺口在另一侧:**闸门 18**(`redflag_daily` / `t1_qualifier_daily`)与 **闸门 19**
(减仓资金腿)三处都是「读失败 / 数据不足 ⇒ **放行**」——
这个设计本身是对的(「闸坏不阻塞主链」· 与「漏机会比骚扰严重 100 倍」自洽),
问题是**放行时只写一行 `logger.warning`**,而:

- `ops_digest` 的 errors 面**只收 ERROR/CRITICAL**(现查近 7 日 75 条全是 CRITICAL/ERROR);
- `advisory_notes` **不落 `decisions` 表**(它只回贴给 LLM 调用方,一次性)。

⇒ **一道闸可以连续 100 pct fail-open,而所有读数、所有卡面、所有检查器都完全正常。**
🔑 这是「有闸 ≠ 拦得住」的第三种形态(前两种:判据恒真 / 判据输入恒空),
而且是最难发现的一种 —— 前两种至少在数据里看得出来,这一种**连痕迹都不留**。

顺带一个覆盖数:闸门 19 的判据源 `individual_capital_flow_daily` 近 10 日只覆盖
**237 / 5,570(4.3 pct)** ⇒ 对 96 pct 的票它结构上不可能拦,而这件事此前没有任何地方写着。

## 为什么是落列而不是「计数进日报」

日报计数只回答「上周放行了几次」,而复盘要问的是「**这一笔**当时哪几道闸没拦、为什么」——
后者要能按 `decision_id` 回查。落列同时给了分母:
`count(*) FILTER (WHERE gate_waivers ? 'gate18_redflag') / count(*)` 就是那道闸的 fail-open 率。

结构:`{"<gate_key>": {"reason": "...", "at": "ISO"}}` · 无豁免时为 NULL(不写 `{}`,
NULL 与「空对象」在读方眼里语义不同:前者=没记过,后者=记过且为空)。

Revision ID: 0194
Revises: 0193
"""

from __future__ import annotations

from alembic import op

revision = "0194"
down_revision = "0193"
branch_labels = None
depends_on = None


_VIEWS: tuple[tuple[str, str], ...] = (
    ("view_stocks_decisions", "stocks"),
    ("view_futures_decisions", "commodity_futures"),
    ("view_lh_decisions", "lh_pig"),
)


def _recreate_views() -> None:
    """三个 domain 视图 DROP+CREATE(`SELECT *` ⇒ 列集跟着表走)."""
    for view, dom in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view}")
        op.execute(f"CREATE VIEW {view} AS SELECT * FROM decisions WHERE domain = '{dom}'")


def upgrade() -> None:
    op.execute("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS gate_waivers jsonb")
    op.execute(
        "COMMENT ON COLUMN decisions.gate_waivers IS "
        "'DEC-204/#299 · 本笔决策时哪几道闸因读失败或缺数据而 fail-open 放行 · "
        "{gate_key: {reason, at}} · NULL=没记过(≠ 空对象)'"
    )
    # 只给非空行建索引 —— 绝大多数决策没有豁免,全表索引是浪费
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_decisions_gate_waivers ON decisions "
        "USING gin (gate_waivers) WHERE gate_waivers IS NOT NULL"
    )
    _recreate_views()


#: 三个 domain 视图 · upgrade/downgrade 两侧都要动(见 `_recreate_views` 抬头)
def downgrade() -> None:
    # 🔴 **必须先拆视图再删列** —— 视图是 `SELECT *`,建视图时列集就被物化进依赖图,
    #    直接 DROP COLUMN 会被 PG 拒:
    #    `DependentObjectsStillExist: cannot drop column gate_waivers ... other objects depend on it`
    #    ⚠️ 这条是本迁移第二次被现成守卫抓到:第一次是 upgrade 漏刷视图
    #    (`test_decisions_view_table_parity` 3 failed),这一次是 downgrade 漏拆视图
    #    (`test_migration_0013_integration` 21 errors —— 那组测试会真的 downgrade 到 0012 再回来)。
    #    🔑 **加列的配套义务是「两侧都要动」,不是「upgrade 记得刷」** —— 只补一侧
    #    在正向跑里完全看不出来,只有真做一次回退才炸。
    for view, _ in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view}")
    op.execute("DROP INDEX IF EXISTS ix_decisions_gate_waivers")
    op.execute("ALTER TABLE decisions DROP COLUMN IF EXISTS gate_waivers")
    _recreate_views()
