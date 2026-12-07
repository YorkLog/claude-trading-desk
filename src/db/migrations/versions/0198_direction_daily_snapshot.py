"""0198 · 主线名单逐日快照 —— `direction_stage_daily` 加 `key_stocks` / `weight` / `status`

## 病:V6 的「当日唯一候选面」没有任何东西记录它自己选得对不对

用户 2026-08-30 拍板(略)(见 `f0_nomination.py` 文件头)
⇒ `active_directions.key_stocks` 就是 V6 的**当日候选面**,是整条链的输入端。

而现查它的反馈腿是**断的**,断法很具体:

1. `active_directions` 是**当前态表**(`UPDATE` 覆盖)—— 名单一改,昨天的名单就没了;
2. `direction_stage_daily`(0168 建)只存 `lifecycle_stage` / `dominant_force`,
   **不存名单**,所以就算它有行也答不了「那天名单里有谁」;
3. 而它现查 **0 行** —— 因为写口挂在 `record_active_direction` 的
   `if lifecycle_stage is not None` 分支上,**由 LLM 写、随夜链走**;
   夜链 08-28 起停用 ⇒ 一行没有。

⇒ 于是 `#246` 那个问题结构上问不了:「**研判场选的名单**好不好」与
「**庭从名单里挑**得好不好」——两者的修法完全不同(改研究 vs 改选股),而现在分不开。
`#246` 只能退而测 `decisions.direction_key`,那测的是**庭做了什么**,不是名单本身。

## 为什么现在就要做(不是攒需求)

**这是一扇单向门。** `key_stocks` 不快照,过去的名单**永久不可回补** ——
不像 RR、红旗、alpha 那些可以事后重算的量。成本是一张宽表加三列 + 一个 0-LLM job;
代价不对称到不需要权衡。

⚠️ **本迁移只建账,不建任何判断**:不打分、不排名、不推卡、不进任何闸。
读方是**日后的预注册检验**(条件已登记进 `pending_work`),不是今天的哪张卡。
—— 明知没有当日读方还建它,理由只有「单向门」这一条;换成任何可回补的量,这就是造孤儿。

## 三列

- `key_stocks` jsonb —— 当日名单原样(对象数组 `[{code,name,link_role},…]`),
  ⚠️ 存**原样**不存 code 数组:`link_role` 是研判场对该票在链上位置的判断,
  丢了它就只剩「谁在名单里」,答不了「什么角色的票表现更好」。
- `weight` numeric —— 当日方向权重(组合层面的分配意图)。
- `status` text —— active / retired,**退役那天也要有一行**:
  「这条链是什么时候被判死的」和「它死之前名单是什么」是同一个问题的两半。

Revision ID: 0198
Revises: 0197
"""

from __future__ import annotations

from alembic import op

revision = "0198"
down_revision = "0197"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 🔴 `lifecycle_stage` 解除 NOT NULL —— 施工时被生产数据当场证伪的一条隐含假设。
    #
    # 0168 建表时 `lifecycle_stage NOT NULL` 是合理的:那张表当时**只**记 stage 序列,
    # 没有 stage 就没有行。0198 之后它的语义变宽了(还要记名单/权重/状态),
    # 而 0-LLM 快照**天然可能没有 stage** —— stage 是研判场的判断,机器不替它编。
    #
    # 而且这不是理论可能:现查 `active_directions` **12 条 active 全部 `lifecycle_stage IS NULL`**
    # ⇒ 不解这个约束,快照一行都写不进去。
    # ⚠️ 顺带查清了那张表为什么 0 行:写口条件是 `if lifecycle_stage is not None`
    #    (`active_directions.py:581`)—— 12 条全 NULL ⇒ **该分支从来没成立过**。
    #    「表建了、通道也建了、而条件永不成立」比「没建通道」更难发现,因为代码看起来是通的。
    # 🔴 用 NULL 而不是填 'unknown' 之类哨兵值:机器判不了的东西就诚实留空,
    #    编一个值会让日后的检验把「没人判过」读成「判过是 unknown」(缺失语义不许混)。
    op.execute("ALTER TABLE direction_stage_daily ALTER COLUMN lifecycle_stage DROP NOT NULL")
    op.execute("ALTER TABLE direction_stage_daily ADD COLUMN IF NOT EXISTS key_stocks jsonb")
    op.execute("ALTER TABLE direction_stage_daily ADD COLUMN IF NOT EXISTS weight numeric")
    op.execute("ALTER TABLE direction_stage_daily ADD COLUMN IF NOT EXISTS status text")
    op.execute(
        "COMMENT ON COLUMN direction_stage_daily.key_stocks IS "
        "'当日主线名单原样(对象数组 · 含 link_role)· 0-LLM 快照 job 每交易日写 · "
        "🔴 不可回补:active_directions 是当前态表,名单一改历史即永久丢失。"
        "读方 = 日后预注册检验「主线名单 vs 基准」(与 decisions.direction_key 那条线互补 —— "
        "本列答「研判场选得好不好」,那条答「庭挑得好不好」)'"
    )
    op.execute(
        "COMMENT ON COLUMN direction_stage_daily.status IS "
        "'当日该链状态 active/retired · 退役当天同样落一行(「何时被判死」与「死前名单」是同一问题的两半)'"
    )
    # 名单查询按 code 反查(「XXXXXX 在多少天里进过主线名单」)⇒ GIN
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_direction_stage_daily_key_stocks "
        "ON direction_stage_daily USING gin (key_stocks) "
        "WHERE key_stocks IS NOT NULL"
    )


def downgrade() -> None:
    from sqlalchemy import text

    conn = op.get_bind()
    n = int(
        conn.execute(
            text("SELECT count(*) FROM direction_stage_daily WHERE lifecycle_stage IS NULL")
        ).scalar()
        or 0
    )
    if n:
        raise RuntimeError(
            f"[0198 downgrade 已中止] `direction_stage_daily` 有 {n} 行 0-LLM 快照"
            "(lifecycle_stage IS NULL)。回滚会**永久删除**它们 —— 这些名单不可事后重算"
            "(active_directions 是当前态表)。\n"
            "确需回滚请先自行归档,再重跑 downgrade:\n"
            "  CREATE TABLE direction_stage_daily_archive_0198 AS\n"
            "    SELECT * FROM direction_stage_daily WHERE lifecycle_stage IS NULL;\n"
            "  DELETE FROM direction_stage_daily WHERE lifecycle_stage IS NULL;"
        )
    op.execute("DROP INDEX IF EXISTS ix_direction_stage_daily_key_stocks")
    op.execute("ALTER TABLE direction_stage_daily DROP COLUMN IF EXISTS status")
    op.execute("ALTER TABLE direction_stage_daily DROP COLUMN IF EXISTS weight")
    op.execute("ALTER TABLE direction_stage_daily DROP COLUMN IF EXISTS key_stocks")
    op.execute("ALTER TABLE direction_stage_daily ALTER COLUMN lifecycle_stage SET NOT NULL")
