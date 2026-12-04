"""0195 · `pending_work#290` · `intraday_t_card_log.hypo_basis` —— 让列自报口径

## 病:一列里混着两个方向相反的口径

`hypo_pnl_bp` 现在同时装着两种反事实:

| 腿 | 口径 | 进不进分布 |
|---|---|---|
| 正T(`zheng_t`) | **下界** —— 要求日内最低 ≤ 参考买入线才算触发,收盘平掉 | 实测 26 行里只有 **2** 行触发 ⇒ **92% 根本不进分布** |
| 倒T(`dao_t`) | **乐观上界** —— `hypo_note` 原文「参考价取当日最高,属乐观上界」,且**无触发条件必然成交** | **9/9 = 100% 进分布**,含 +398.6 / +384.6 / **+704.3 bp** |

⇒ 把上界和下界池化成一个分布,等于**用倒T 的最优情形去标定一个同时管正T 与倒T 的阈值**
(铁律 44:同一列里混了两个「用来干什么」不同的量)。
而 `#106`(`INTRADAY_BAND_ATR` 阈值重定)到期时**正要按这一列的分布定阈值**。

## 🔴 为什么加列而不是只改 `#106` 的判据

`#290` 自己写着:「**别只改判据不改列**:两个口径共用一个列名,下一个人照样会池化」。
只写一句「统计时按 `advice_side` 分组」是**约定**,而本项目反复栽在「约定不是契约」上。
⇒ 让**列自己报口径**:任何消费方看到 `hypo_basis` 就知道这一行不能和另一档直接平均。

值域(闭集 CHECK):
- `lower_bound` —— 正T:有触发条件、收盘平掉,是**保守下界**
- `optimistic_upper` —— 倒T:参考价取当日最高、必然成交,是**乐观上界**
- `not_applicable` —— `advice_side='none'` 对照组(设计上无 hypo)

⚠️ **不改 `hypo_pnl_bp` 的算法**:那属于口径变更,会让历史值不可比;本迁移只做**标注**。
存量按 `advice_side` 回填(两者是一一对应的,回填不引入新信息)。

Revision ID: 0195
Revises: 0194
"""

from __future__ import annotations

from alembic import op

revision = "0195"
down_revision = "0194"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE intraday_t_card_log
          ADD COLUMN IF NOT EXISTS hypo_basis text
            CHECK (hypo_basis IN ('lower_bound', 'optimistic_upper', 'not_applicable'))
        """
    )
    op.execute(
        "COMMENT ON COLUMN intraday_t_card_log.hypo_basis IS "
        "'#290 · hypo_pnl_bp 这一行是哪种口径 · lower_bound(正T 保守下界)/ "
        "optimistic_upper(倒T 乐观上界)/ not_applicable(对照组)· "
        "🔴 禁跨 basis 池化统计(上界与下界平均 = 用最优情形定阈值)'"
    )
    # 存量回填:与 advice_side 一一对应,不引入新信息
    op.execute(
        """
        UPDATE intraday_t_card_log SET hypo_basis = CASE advice_side
                 WHEN 'zheng_t' THEN 'lower_bound'
                 WHEN 'dao_t'   THEN 'optimistic_upper'
                 ELSE 'not_applicable'
               END
         WHERE hypo_basis IS NULL
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE intraday_t_card_log DROP COLUMN IF EXISTS hypo_basis")
