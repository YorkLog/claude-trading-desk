"""0281 · DEC-261 批 3 后半(2026-10-02)· `stock_game_state_daily` 第二批列(纯 expand · 读方缺位印「—」不猜)

第二批列组(方案 §3.1「第二批列」· DISCUSSION 博弈层稿 §4 第 6 / 9 / 10 / 11 / 12 列):

| 列组 | 列 | 回答什么 |
|---|---|---|
| ⑥ 量化参与度 | `quant_participation` 0~100 · `quant_parts` | 这只票今天的盘中噪声是不是量化 / T0 的(上影线频率 · VWAP 回归半衰期 · 尾盘 15 分钟占比 · 分钟成交额变异系数)⇒ 腿型用收盘还是盘中 |
| ⑦ 上方 / 下方筹码密度 | `overhead_chip_pct_5` / `overhead_chip_pct_10` / `below_chip_pct_5` | 突破位上面有多厚的供给(C5 突破腿否决读数 · 初值 ≤15%)· 下方 5% 内有多少承接 |
| ⑧ 回踩支撑方 | `pullback_support` · `pullback_support_kind` · `pullback_support_parts` · `margin_liq_price` | 回踩会落到谁的买区(下方筹码峰 / MA5 / MA10 / MA20 / VWAP −1σ / 融资强平带 / 强手成本带上沿)⇒ C5 ③ 回踩限价由它定 |
| ⑨ 供给日历 | `supply_calendar_30d_pct` · `supply_calendar_parts` | 未来 30 日解禁 ÷ 有效流通(减持预披露无源 · 如实标 data_gap) |
| ⑩ 派发 / 建仓签名 | `distribute_sig` · `accumulate_sig` · `sig_basis` | D0 派发三判据的参与方版 / `accumulate` 的参与方版(与 DEC-253 三判据并排 · 不替代 · C6 直接作段位依据) |

全部是读数不进闸(DEC-227);签名三值 true / false / unknown,少于 3 条可算就写 unknown(哲学第 7 条「答不出写 unknown」)。
写方 = `src/fetch/game_state.py::compute_stock_rows`(同一 19:57 job · 同行写入)。列字典 `config/data_dictionary.yaml` 同批登全部列。

Revision ID: 0281
Revises: 0280
Create Date: 2026-10-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0281"
down_revision = "0280"
branch_labels = None
depends_on = None

_TABLE = "stock_game_state_daily"

#: 本迁移新增的列(downgrade 按此逆序删 · 测试钉它与 `src.db.game_state.STOCK_COLS` 的子集关系)
NEW_COLUMNS: tuple[str, ...] = (
    "quant_participation",
    "quant_parts",
    "overhead_chip_pct_5",
    "overhead_chip_pct_10",
    "below_chip_pct_5",
    "pullback_support",
    "pullback_support_kind",
    "pullback_support_parts",
    "margin_liq_price",
    "supply_calendar_30d_pct",
    "supply_calendar_parts",
    "distribute_sig",
    "accumulate_sig",
    "sig_basis",
)


def upgrade() -> None:
    # ⑥ 量化参与度
    op.add_column(
        _TABLE,
        sa.Column(
            "quant_participation",
            sa.Numeric(6, 2),
            nullable=True,
            comment="量化 / T0 参与度 0~100(上影线频率 · VWAP 回归半衰期 · 尾盘 15 分钟成交占比 · 分钟成交额变异系数 四件归一取均 · 高 = 盘中噪声是量化的 ⇒ 盘中腿只作提醒)",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "quant_parts",
            pg.JSONB(),
            nullable=True,
            comment="四件原值与归一 {upper_shadow_freq, vwap_halflife_min, last15_amt_share, minute_amt_cv, bars_n, coverage}",
        ),
    )
    # ⑦ 上方 / 下方筹码密度
    op.add_column(
        _TABLE,
        sa.Column(
            "overhead_chip_pct_5",
            sa.Numeric(6, 2),
            nullable=True,
            comment="现价 (0%, +5%] 区间内筹码占比 %(chip_dist_tushare_daily · 突破腿供给读数 · C5 初值 ≤15%)",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "overhead_chip_pct_10",
            sa.Numeric(6, 2),
            nullable=True,
            comment="现价 (0%, +10%] 区间内筹码占比 %",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "below_chip_pct_5",
            sa.Numeric(6, 2),
            nullable=True,
            comment="现价 [−5%, 0%) 区间内筹码占比 %(回踩承接读数)",
        ),
    )
    # ⑧ 回踩支撑方
    op.add_column(
        _TABLE,
        sa.Column(
            "pullback_support",
            sa.Numeric(14, 4),
            nullable=True,
            comment="回踩支撑价(元)= 现价下方各候选里最近的一档;候选全缺 = NULL(C5 ③ 此时才退 −3%)",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "pullback_support_kind",
            sa.Text(),
            nullable=True,
            comment="最近一档是谁的买区 ∈ chip_dense / ma5 / ma10 / ma20 / vwap_1sigma / margin_liq / strong_cost_hi",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "pullback_support_parts",
            pg.JSONB(),
            nullable=True,
            comment="各候选价 {chip_dense, ma5, ma10, ma20, vwap_1sigma, margin_liq, strong_cost_hi}(缺 = 没这源)",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "margin_liq_price",
            sa.Numeric(14, 4),
            nullable=True,
            comment="融资强平带(元)= 融资盘估算成本(60 日按融资买入额加权 VWAP)× MARGIN_LIQ_RATIO(维持担保 130% · 初始保证金 50% 假设 ⇒ 0.65)· 跌到附近 = 被迫卖出带",
        ),
    )
    # ⑨ 供给日历
    op.add_column(
        _TABLE,
        sa.Column(
            "supply_calendar_30d_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="未来 30 自然日解禁股 ÷ 有效流通股 × 100(%)(share_float_unlock)· 0 = 查了没有 · NULL = 有效流通缺",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "supply_calendar_parts",
            pg.JSONB(),
            nullable=True,
            comment="{unlock_shares, events: [{date, shares, type}], holder_sell_plan: 'data_gap'}(减持预披露无源 · 如实标)",
        ),
    )
    # ⑩ 派发 / 建仓签名
    op.add_column(
        _TABLE,
        sa.Column(
            "distribute_sig",
            sa.Text(),
            nullable=True,
            comment="派发签名 ∈ true / false / unknown:现价高于强手成本 >1 板幅 ∧ 卖方 = 强手 ∧ 弱手接盘度高 ∧ 超大单 20 日净卖 ∧ 20 日价涨;可算 <3 条 = unknown(与 DEC-253 三判据并排 · 不替代)",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "accumulate_sig",
            sa.Text(),
            nullable=True,
            comment="建仓签名 ∈ true / false / unknown:买方 = 机构 ∧ 户数降 ∧ 价横盘或缩量回踩 ∧ 筹码峰收敛下移 ∧ 调研升;可算 <3 条 = unknown",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "sig_basis",
            pg.JSONB(),
            nullable=True,
            comment="两签名逐条判据的值 {distribute: {...}, accumulate: {...}} · true / false / null(null = 算不出)",
        ),
    )


def downgrade() -> None:
    for col in reversed(NEW_COLUMNS):
        op.drop_column(_TABLE, col)
