"""0202 · `shortlist_daily` 加 `px_basis` —— 现价从哪来,必须看得见

## 病:F0 的几何输入绑在富信息包上,而包够不到当晚新研究出来的票

`build_shortlist` 里 `ma5` / `atr20` / `ret5p` **三个量都直接读 `daily_quotes`**
(全市场任何票都有),偏偏 `close`(→ `entry_ref` → RR → 仓位)绕道去
`pack.seg1_price` 取 —— 而证据包宇宙受 **200 硬顶**、且第三源是
**研判场跑之前**的 `key_stocks`(包 20:08 建,研判场 ≥20:30 才产新 `key_stocks`)。

⇒ 研判场当晚新深研出来的票结构上拿不到包 ⇒ `entry_ref=None` ⇒ `rr=None`
⇒ `compute_position_size` 走 `_fail("rr_unavailable")`(size/solo_size 全 None)
⇒ **庭在 F0 表上看到一行「只有目标价、没有现价、没有 RR、没有仓位」的票,裁不了。**

**实证(2026-08-30 全量 · 反例 0 个)**:主线 `key_stocks` 66 只 →
有包 54 只**全部**有 `entry_ref`;无包 12 只**全部**无 `entry_ref`。
缺包率 08-27 **16/66(24%)** / 08-28 8/66(12%) / 08-30 12/66(18%)
⇒ **每晚 12~24% 的最新研究结论在这里蒸发**,而且蒸发的恰好是**最新**的那一批。
2026-08-31用户点名的四只里,301035 润丰股份 / 600547 山东黄金正是这样消失的
(四价齐 · 无 hard 旗 · `link_role='leader'` 有研究背书,只是 20:08 建包时还不在
`key_stocks` 里 —— 那晚的深研 00:25~02:13 才写库)。

## 本列 = 「降级可见」的落库形态

解耦后 `close` 缺包时回落 `daily_quotes`(与 ATR20 **同一次取数**,不可能日期错位)。
但**回落必须留痕**,否则「这只票的现价是从深页来的」与「是从行情表兜底来的」
在库里长得一模一样 —— 而这两者对庭的意义不同(后者意味着该票**没有七段深页**,
判断素材少一半)。

三态:
- `pack`   —— 现价取自证据包 `seg1_price`(有完整七段深页)
- `quotes` —— 包缺位,回落 `daily_quotes`(**几何齐全 · 深页缺** · 庭据此权衡)
- `none`   —— 两处都取不到(真·无行情,如新股/长停牌)⇒ 仍是 `rr_unavailable`,但原因不同

🔴 **不给默认值、不写 `'pack'` 兜底**:留白≠中性,「没记」与「取自包」必须分得开
(本项目三态铁规;`no_data` 折叠成 `pass` 是 RM2 自我复刻)。

## 它同时是防复发自检的判据源

`SYSTEM_SELF_CHECKS` 新增一条:**当晚 F0 表里主线 `key_stocks` 有几只
`entry_ref IS NULL`**(健康值恒 0),配 `px_basis='quotes'` 计数看**包缺了多少**。
判据 = 本次病的**形状本身**,不是间接代理。

DEC-208 · 2026-08-31用户拍板
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0202"
down_revision = "0201"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shortlist_daily",
        sa.Column(
            "px_basis",
            sa.Text,
            nullable=True,
            comment=(
                "entry_ref 的来源三态:pack(证据包 seg1_price · 有七段深页)/ "
                "quotes(包缺位回落 daily_quotes · 几何齐全但深页缺)/ "
                "none(两处都取不到)。NULL = 该行由旧口径写入(口径切换日之前)"
            ),
        ),
    )
    # 🔴 不加 CHECK 约束:历史行 NULL、且值域可能随降级路径增加(例如未来的轻包源)。
    #    值域收敛靠写入端单一真相(`build_shortlist` 一处产),不靠 DB 兜底 ——
    #    DB CHECK 会在加新降级态时变成一次迁移,而那正是让人「干脆写个默认值」的诱因。


def downgrade() -> None:
    op.drop_column("shortlist_daily", "px_basis")
