"""0126 · `etf_quote_daily` + `fd_share`(ETF 份额 → 申赎方向)

## 治的是什么(DEC-177 收尾 · 2026-08-11)

`chip_persona.score_nt` 的信号② 现在是「旗舰 ETF **成交额** 60d 分位」= **方向盲**:
只知道旗舰 ETF 今天活跃,**不知道是申购还是赎回**。
DEC-176 §6.7 ② 已经如实登记过这个后果:2026 是 ETF 净减持年
(总规模 2025 年末 6.02 万亿 → 2026-02 5.43 万亿)⇒ **高分位在 2026 可能正是在卖**,
所以卡面被禁止写「国家队在买」,只能写「活跃度分位(方向未知)」。

## 化石前提

`etf_quote_fetch.py` 模块头写「ETF 份额/申赎四路实测**全不可得**(BATCH1-LOG preflight ①)」
—— 那是 2026-08-01 的探测结论。**2026-08-11 真调推翻**:

    pro.fund_share(ts_code='510300.SH', start_date='20260701', end_date='20260811') → 29 行
    列 = ts_code / trade_date / fd_share / fund_type / market
    真值:08-06 2,570,538.77 → 08-07 2,512,848.77 → 08-10 2,486,118.77(**连续净赎回**)

⇒ 份额日度可得 ⇒ **申赎方向可算**(Δ份额 > 0 = 净申购 / < 0 = 净赎回),
不必再用成交额当降级代理。这是本项目第 N 次撞上「『拿不到』这类结论有保质期」。

## 谁写 / 谁读 / 怎么用

- 写 = `etf_quote_fetch.run_etf_quote_fetch`(19:45 · 与成交额同一次抓取,同一张表)
- 读 = `chip_persona.score_nt` 信号②(方向盲 → 有方向)· `market_fuse` 护盘 B
- 用 = 「旗舰 ETF 近 5 日净申购/净赎回」⇒ 护盘资金**在进还是在出**,
       而不只是「今天热闹」。⚠️ 仍不等于「国家队」——宽基 ETF 的申赎方是全体持有人。

铁律 33 N/A(该表无 view)· 铁律 35:纯 expand(加可空列 · 零存量影响)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0126"
down_revision = "0125"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "etf_quote_daily",
        sa.Column(
            "fd_share",
            sa.Numeric(20, 4),
            nullable=True,
            comment=(
                "ETF 当日份额(万份 · tushare fund_share 原单位)· Δ份额 = 申赎方向 · "
                "DEC-177:治 nt 信号② 方向盲(原只有成交额分位)"
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column("etf_quote_daily", "fd_share")
