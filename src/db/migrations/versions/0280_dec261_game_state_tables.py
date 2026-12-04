"""0280 · DEC-261(批 3 · 数据加工层 · F1 / D1 / F3 / 雪球热词):票级博弈状态表 · 市场级七格表 · 热搜词表 · strata 加两维(纯 expand)

## ① `stock_game_state_daily`(每晚 19:57 一行 · 幂等键 (trade_date, code) · 宇宙 = 候选面 ∪ 持仓 ∪ 方向 key_stocks ∪ 主线页成员)

前五列组(F1 拍板(略)):
| 列组 | 列 | 尺度 | 算法一句 |
|---|---|---|---|
| 有效流通 | `eff_float_shares` `eff_float_basis` `locked_shares` `locked_detail` `eff_turnover_pct` | d | 流通股 − 锁定类持股(控股及一致行动人 + 国家队系 + 社保 / 养老 / 年金 + 保险 / 公募 / QFII 连续 ≥2 季末不变)· 换手 = 成交量 ÷ 有效流通;前十大持股缺 ⇒ 退 iFinD `free_share` 并标 basis |
| 强手成本带 | `strong_cost_mid` `strong_cost_lo` `strong_cost_hi` `strong_cost_sources` `px_vs_strong_cost_pct` | w | 多源锚:大宗机构接盘价 · 机构席 LHB 买入日 VWAP · 定增价 · 增持均价 · 回购均价 · 筹码 `weight_avg` / `cost_50pct`;mid = 中位 |
| 20 日身份 | `buyer_20d` `seller_20d` `identity_net_yuan` | d | 机构(LHB 机构专用 + 大宗机构)/ 游资(LHB 游资席 + 游资库)/ 外资(股通席)/ 被动(宽基 ETF Δ × 权重)/ 融资盘(融资净买)五路 20 日净额 · 最大正 = 买方 · 最小负 = 卖方 |
| 被动盘 | `passive_flow_yuan` `passive_flow_20d_yuan` `passive_flow_basis` | d | Σ(宽基 ETF 份额 Δ × 净值 × 该票在篮子里的权重)· 篮子 = `etf_basket_daily` 五只宽基 |
| 弱手接盘度 | `retail_absorb_score` `retail_absorb_parts` | d | 户数 Δ ÷ 有效流通 · 融资买入 ÷ 成交 · 人气榜名次 Δ · 热搜概念热度 四件归一取均(缺件如实 · `parts` 标覆盖) |

`as_of` = 每个源用到的最新日期(jsonb);`scale` = 列组尺度字母(d/w/m/q · DEC 证据尺度闸 C2 的输入)。
**先作读数印出来、不进闸**(DEC-227)。

## ② `market_game_state_daily`(每晚 19:54 一行 · 幂等键 trade_date · D1 七格 ⇒ 标签 ⇒ 仓位分档)

七格:全市场有效换手 60 日分位 · 两融 5 日 Δ ÷ 自由流通市值 · (LHB 游资 − 机构)净额 ÷ 涨停池成交 · 大宗机构接盘占比 ·
被动盘 ETF Δ(宽基 / 行业分列)· top1 簇集中度 · 国家队(七只旗舰份额 Δ × 净值 · 大跌日 ≥50 亿连 2 日 = 回归)· IM / IC 年化基差。
`regime_label` ∈ {机构主导, 游资接力, 存量博弈, 增量普涨}(规则与阈值 = `game_state.classify_regime` · 常量登记 `constant_registry`)·
`risk_budget_factor` = D1 四档(1.0 / 0.7 / 0.8 / 1.0 · 国家队回归 +1 档)—— 直接接 `position_sizing`(B1:带五件直接上线)。

## ③ `hot_keywords_daily`(东财个股热搜概念热度 · 19:52 · 幂等键 (trade_date, code, concept_code))

AKShare `stock_hot_keyword_em(symbol)` 真调形状(2026-10-02):时间 / 股票代码 / 概念名称 / 概念代码 / 热度 · 每票 ≤ 若干行。
只对宇宙取(持仓 + 候选面优先 · 上限 `hot_keywords.MAX_CODES`)。弱手接盘度第 ④ 件读它。

## ④ `decision_winrate_strata` CHECK 加两维(「每个派生量上线即配一张可为假的分层」· 方案 §9.3 原则 ③)
`eff_turnover_bucket`(买前有效换手桶)· `buyer_20d`(买前 20 日边际买方身份)—— 四份镜像:本 CHECK ↔ `STRATUM_DIMS` ↔ 写侧 `_stratum_values_for_row` ↔ MCP Literal。

部署(铁律 35):两库 upgrade → scheduler 重启(19:52 / 19:54 / 19:57 三班)→ MCP 读口 `query_game_state` 下一场即新。回滚:downgrade 删三表、收回 CHECK。

Revision ID: 0280
Revises: 0279
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0280"
down_revision = "0279"
branch_labels = None
depends_on = None

_DIMS_OLD = (
    "entry_stage",
    "link_role",
    "position_role",
    "confidence_bucket",
    "action_type",
    "direction_key",
    "candidate_source",
    "task_id",
    "holding_horizon",
    "regime",
    "realize_basis",
    "campaign_role",
    "pre5_bucket",
    "pre20_bucket",
    "dist_ignition_bucket",
    "ignition_source",
    "ignition_kind",
    "prerank_rank_bucket",
    "challenge_delta_bucket",
)
_DIMS_NEW = (*_DIMS_OLD, "eff_turnover_bucket", "buyer_20d")


def _dim_check(dims: tuple[str, ...]) -> str:
    return "stratum_dim IN (" + ", ".join(f"'{d}'" for d in dims) + ")"


def upgrade() -> None:
    op.create_table(
        "stock_game_state_daily",
        sa.Column("trade_date", sa.Date(), nullable=False, comment="数据日(北京交易日)"),
        sa.Column("code", sa.Text(), nullable=False, comment="6 位 A 股代码"),
        sa.Column(
            "universe_src",
            sa.Text(),
            nullable=True,
            comment="进宇宙的理由:holding / F0 / direction:<key> / mainline:<cluster>",
        ),
        # ① 有效流通
        sa.Column(
            "eff_float_shares",
            sa.Numeric(20, 0),
            nullable=True,
            comment="有效流通股(股)= 流通股 − 锁定类持股;basis=free_share_fallback 时 = iFinD 自由流通股",
        ),
        sa.Column(
            "eff_float_basis",
            sa.Text(),
            nullable=True,
            comment="top10_locked(前十大流通股东扣减)/ free_share_fallback(无前十大数据 · 退 iFinD free_share)/ float_share_only",
        ),
        sa.Column(
            "locked_shares", sa.Numeric(20, 0), nullable=True, comment="扣减的锁定类持股合计(股)"
        ),
        sa.Column(
            "locked_detail",
            pg.JSONB(),
            nullable=True,
            comment="逐类明细 {controller, national_team, pension, conditional_locked, hk_free, holders_quarter}",
        ),
        sa.Column(
            "eff_turnover_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="有效换手 % = 当日成交量 ÷ 有效流通股 × 100",
        ),
        # ② 强手成本带
        sa.Column(
            "strong_cost_mid",
            sa.Numeric(14, 4),
            nullable=True,
            comment="强手成本带中枢(元)= 各源锚价中位",
        ),
        sa.Column("strong_cost_lo", sa.Numeric(14, 4), nullable=True, comment="带下沿(元)"),
        sa.Column("strong_cost_hi", sa.Numeric(14, 4), nullable=True, comment="带上沿(元)"),
        sa.Column(
            "strong_cost_sources",
            pg.JSONB(),
            nullable=True,
            comment="各源锚价 {block_inst, lhb_inst_vwap, placement, holder_increase, repurchase, chip_weight_avg, chip_cost50}(缺 = 没这源)",
        ),
        sa.Column(
            "px_vs_strong_cost_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="现价 ÷ 中枢 − 1(%)· 正 = 在强手成本之上",
        ),
        # ③ 20 日身份
        sa.Column(
            "buyer_20d",
            sa.Text(),
            nullable=True,
            comment="20 日边际买方身份 ∈ inst / hotmoney / foreign / passive / margin_retail / unknown",
        ),
        sa.Column(
            "seller_20d",
            sa.Text(),
            nullable=True,
            comment="20 日边际卖方身份(同词表)· 无负净额 = none",
        ),
        sa.Column(
            "identity_net_yuan",
            pg.JSONB(),
            nullable=True,
            comment="五路 20 日净额(元){inst, hotmoney, foreign, passive, margin_retail} · 缺源 = null",
        ),
        # ④ 被动盘
        sa.Column(
            "passive_flow_yuan",
            sa.Numeric(20, 2),
            nullable=True,
            comment="当日被动盘净流(元)= Σ 宽基 ETF 份额 Δ × 净值 × 票在篮子权重",
        ),
        sa.Column(
            "passive_flow_20d_yuan", sa.Numeric(20, 2), nullable=True, comment="20 日被动盘净流(元)"
        ),
        sa.Column(
            "passive_flow_basis",
            sa.Text(),
            nullable=True,
            comment="basket5(在五只宽基篮子里)/ not_in_broad_basket(不在任何宽基篮子 · 0 不是没算)",
        ),
        # ⑤ 弱手接盘度
        sa.Column(
            "retail_absorb_score",
            sa.Numeric(6, 2),
            nullable=True,
            comment="弱手接盘度 0~100(四件归一取均 · 高 = 散户在接)",
        ),
        sa.Column(
            "retail_absorb_parts",
            pg.JSONB(),
            nullable=True,
            comment="四件原值与归一 {holders_delta_pct, margin_buy_share, hot_rank_delta, hot_keyword_heat, coverage}",
        ),
        sa.Column(
            "as_of",
            pg.JSONB(),
            nullable=True,
            comment="各源用到的最新日期(holders / block / lhb / etf / margin / chip / hot_rank / hot_kw)",
        ),
        sa.Column(
            "scale",
            pg.JSONB(),
            nullable=True,
            comment="列组尺度字母 {eff_float: d, strong_cost: w, identity: d, passive: d, retail: d}",
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("trade_date", "code", name="stock_game_state_daily_pkey"),
        comment="票级博弈状态表(DEC-261 · 0280 · 19:57 · 前五列组 · 读数不进闸 DEC-227)",
    )
    op.create_index(
        "ix_stock_game_state_code_date", "stock_game_state_daily", ["code", "trade_date"]
    )

    op.create_table(
        "market_game_state_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column(
            "eff_turnover_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="全市场有效换手 % = Σ成交额 ÷ Σ(自由流通股 × 收盘)× 100(iFinD free_share 口径)",
        ),
        sa.Column(
            "eff_turnover_pctile_60d",
            sa.Numeric(6, 4),
            nullable=True,
            comment="上式在近 60 个交易日里的分位(0~1)",
        ),
        sa.Column(
            "margin_delta5_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="两融余额 5 日 Δ ÷ 自由流通市值(%)",
        ),
        sa.Column(
            "lhb_hot_minus_inst_ratio",
            sa.Numeric(10, 4),
            nullable=True,
            comment="(LHB 游资席净买 − 机构专用净买)÷ 涨停池成交额",
        ),
        sa.Column(
            "block_inst_take_ratio",
            sa.Numeric(6, 4),
            nullable=True,
            comment="大宗成交里买方 = 机构专用的金额占比",
        ),
        sa.Column(
            "passive_broad_yuan",
            sa.Numeric(20, 2),
            nullable=True,
            comment="宽基 ETF 当日份额 Δ × 净值 合计(元)",
        ),
        sa.Column(
            "passive_sector_yuan",
            sa.Numeric(20, 2),
            nullable=True,
            comment="行业 / 主题 ETF 当日份额 Δ × 净值 合计(元)",
        ),
        sa.Column(
            "top1_cluster_concentration",
            sa.Numeric(6, 4),
            nullable=True,
            comment="涨停池 top1 簇家数占比(n_up ÷ 涨停池家数)· 主线页 rank 1",
        ),
        sa.Column(
            "nt_flow_yuan",
            sa.Numeric(20, 2),
            nullable=True,
            comment="国家队七只旗舰 ETF 当日份额 Δ × 净值 合计(元)",
        ),
        sa.Column(
            "nt_return",
            sa.Boolean(),
            nullable=True,
            comment="国家队回归:沪深300 跌 ≥ NT_BIG_DROP_PCT 的日子 nt_flow ≥ NT_RETURN_YUAN 连续 2 日",
        ),
        sa.Column(
            "im_basis_annualized_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="IM 主力年化基差 %(负 = 贴水)",
        ),
        sa.Column(
            "ic_basis_annualized_pct", sa.Numeric(10, 4), nullable=True, comment="IC 主力年化基差 %"
        ),
        sa.Column(
            "regime_label",
            sa.Text(),
            nullable=True,
            comment="机构主导 / 游资接力 / 存量博弈 / 增量普涨(game_state.classify_regime · 规则与阈值在 constant_registry)",
        ),
        sa.Column(
            "label_basis", pg.JSONB(), nullable=True, comment="命中了哪条规则 · 各格读数与阈值并排"
        ),
        sa.Column(
            "risk_budget_factor",
            sa.Numeric(4, 2),
            nullable=True,
            comment="D1 仓位分档系数(机构主导 1.0 / 增量普涨 1.0 / 存量博弈 0.8 / 游资接力 0.7 · 国家队回归 +1 档)",
        ),
        sa.Column("as_of", pg.JSONB(), nullable=True),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("trade_date", name="market_game_state_daily_pkey"),
        comment="市场级资金主导方日读数七格 + 标签 + 仓位系数(DEC-261 · D1 · 19:54)",
    )

    op.create_table(
        "hot_keywords_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("concept_code", sa.Text(), nullable=False, comment="东财概念板块代码 BKxxxx"),
        sa.Column("concept_name", sa.Text(), nullable=True),
        sa.Column("hot", sa.Numeric(10, 2), nullable=True, comment="热度(东财原值)"),
        sa.Column("snapshot_ts", sa.Text(), nullable=True, comment="接口返回的「时间」原文"),
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="akshare_em"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "trade_date", "code", "concept_code", name="hot_keywords_daily_pkey"
        ),
        comment="东财个股热搜概念热度(AKShare stock_hot_keyword_em · 19:52 · 宇宙限额 · DEC-261)",
    )

    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim", "decision_winrate_strata", _dim_check(_DIMS_NEW)
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM decision_winrate_strata WHERE stratum_dim IN ('eff_turnover_bucket', 'buyer_20d')"
    )
    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim", "decision_winrate_strata", _dim_check(_DIMS_OLD)
    )
    op.drop_table("hot_keywords_daily")
    op.drop_table("market_game_state_daily")
    op.drop_index("ix_stock_game_state_code_date", table_name="stock_game_state_daily")
    op.drop_table("stock_game_state_daily")
