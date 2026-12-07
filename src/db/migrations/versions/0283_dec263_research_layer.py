"""0283 · DEC-263 批 6 · 研究层 E1 / E2 / E3 的 schema 面(纯 expand · 铁律 35 · 无 view 受影响)

| 项 | 改什么 | 为什么 |
|---|---|---|
| E2 ① 卖方覆盖阶段 | `stock_game_state_daily` + `sellside_cov_90d` / `sellside_cov_30d_delta` / `sellside_first_org` / `sellside_first_tier` / `sellside_stage` / `sellside_stale_ratio` / `sellside_parts` | 研报 / 一致预期改作「叙事已公开到什么程度」的温度计(本库检验:首家上修后 20 日 −1.27% vs 基准 −0.53% · n=N,367 · round3 §1.4);过度共识进拥挤读数(C8 同一条减档路);停更率进持仓 kill 预核 |
| E2 ③ 机构关注度 | + `survey_orgs_90d` / `survey_orgs_30d_delta` / `survey_type_mix` / `inst_attention_stage` | 调研与投关比研报早 4~12 周且是机构自己去的 ⇒ 研究层排序与博弈四问 Q3 的读数 |
| E2 ② 机构脚印 | + `block_inst_takeover_20d_yuan` | 大宗机构接盘 20 日 Σ · 建仓签名第六条(与 调研升 / 机构席位净买 并排)· `early_footprint` consensus 源的替代 |
| E3 资金主体画像 | `active_directions.capital_sponsor jsonb` | 方向级:所在行业公募超配倍数 · 票级公募占流通比 · 建仓签名成员 · 供给日历 · 险资 / 国家队相关度(权重链)· 超配 ≥1.5 进拥挤 · 低配 ≤0.4 进补配空间 · 20:03 `research_layer_fill` 机器写 |
| E3 公募配置表 | 新表 `fund_sector_allocation_quarterly`(end_date × 申万一级:公募持仓占比 · 市值占比 · 超配倍数 · scope full/top10) | 2026-06-30 全持仓截面:电子 1.65 / 通信 1.74 / 银行 0.25(round3 §3)· 周日 09:30 job 重算 |
| E2 ② kill 信号源 | `mechanical_precheck_daily` scope CHECK + `sellside_abandon` | 覆盖券商 60 日无新报告占比 ≥0.5(p90)= 卖方弃守 · 20:14 与 kill 预核同班 |

Revision ID: 0283
Revises: 0282
Create Date: 2026-10-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0283"
down_revision = "0282"
branch_labels = None
depends_on = None

_SCOPE_OLD = ("sentinel_am", "kill_evening", "verdict_falsifier")
_SCOPE_NEW = (*_SCOPE_OLD, "sellside_abandon")

#: 本迁移给 `stock_game_state_daily` 加的列(测试钉它 ⊆ `STOCK_COLS`)
GAME_NEW_COLUMNS: tuple[str, ...] = (
    "sellside_cov_90d",
    "sellside_cov_30d_delta",
    "sellside_first_org",
    "sellside_first_tier",
    "sellside_stage",
    "sellside_stale_ratio",
    "sellside_parts",
    "survey_orgs_90d",
    "survey_orgs_30d_delta",
    "survey_type_mix",
    "inst_attention_stage",
    "block_inst_takeover_20d_yuan",
)

_GAME_COLS: tuple[sa.Column, ...] = (
    sa.Column(
        "sellside_cov_90d",
        sa.Integer(),
        nullable=True,
        comment="DEC-263 E2 ① · 近 90 日 stock 类研报的不同券商家数(research_reports.org DISTINCT · publish_date ≤ 数据日)",
    ),
    sa.Column(
        "sellside_cov_30d_delta",
        sa.Integer(),
        nullable=True,
        comment="DEC-263 E2 ① · 近 30 日券商家数 − 前 30 日(30~60 日)券商家数 · 正 = 覆盖在加速",
    ),
    sa.Column(
        "sellside_first_org",
        sa.Text(),
        nullable=True,
        comment="DEC-263 E2 ① · 近 90 日内最早一份 stock 研报的券商(90~270 日零覆盖时才算「首发」· parts.first_cover)",
    ),
    sa.Column(
        "sellside_first_tier",
        sa.Text(),
        nullable=True,
        comment="DEC-263 E2 ① · 首发券商层级 tier1(头部 · config/sellside_tiers.yaml)/ tier2 · 龙头券商首发小票 = 买方已问过",
    ),
    sa.Column(
        "sellside_stage",
        sa.Text(),
        nullable=True,
        comment="DEC-263 E2 ① · 卖方覆盖阶段 undiscovered / just_discovered / consensus / over_consensus(90 日家数分档 × 30 日增速 · 阈值常量 SELLSIDE_* · 过度共识进拥挤读数)· NULL = 研报表落后 >10 日判不出",
    ),
    sa.Column(
        "sellside_stale_ratio",
        sa.Numeric(6, 4),
        nullable=True,
        comment="DEC-263 E2 ② · 覆盖停更率 = 近 180 日有报告的券商里最近一份已 >60 日的占比 0~1 · 覆盖 <3 家不算 · ≥SELLSIDE_ABANDON_RATIO = 卖方弃守(kill 预核 scope sellside_abandon)",
    ),
    sa.Column(
        "sellside_parts",
        pg.JSONB(),
        nullable=True,
        comment="DEC-263 E2 · 明细 {cov30, cov_prev30, cov180, stale_n, first_cover, table_as_of, table_lag_days}",
    ),
    sa.Column(
        "survey_orgs_90d",
        sa.Integer(),
        nullable=True,
        comment="DEC-263 E2 ③ · 近 90 日机构调研的不同机构家数(institution_survey.org_name DISTINCT)",
    ),
    sa.Column(
        "survey_orgs_30d_delta",
        sa.Integer(),
        nullable=True,
        comment="DEC-263 E2 ③ · 近 30 日调研家数 − 前 30 日 · 正 = 调研升温",
    ),
    sa.Column(
        "survey_type_mix",
        pg.JSONB(),
        nullable=True,
        comment="DEC-263 E2 ③ · 90 日调研机构类型计数 {fund, broker, insurance, private, other} + fund_share(基金+保险 ÷ 全部)+ rising · 博弈四问 Q3「谁与我同向」的读数",
    ),
    sa.Column(
        "inst_attention_stage",
        sa.Text(),
        nullable=True,
        comment="DEC-263 E2 ③ · 机构关注度 none / light / warm / heavy(90 日家数分档 · 阈值 INST_ATT_* 来自截面 p80 / p90)",
    ),
    sa.Column(
        "block_inst_takeover_20d_yuan",
        sa.Numeric(20, 2),
        nullable=True,
        comment="DEC-263 E2 ② · 大宗交易买方 = 机构专用 的 20 日成交额 Σ(元)· >0 = 建仓签名第六条「大宗机构接盘」· 窗内无大宗 = NULL",
    ),
)


def _set_scope(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_mprecheck_scope", "mechanical_precheck_daily", type_="check")
    vals = ",".join(f"'{v}'" for v in values)
    op.create_check_constraint(
        "ck_mprecheck_scope", "mechanical_precheck_daily", f"scope IN ({vals})"
    )


def upgrade() -> None:
    for col in _GAME_COLS:
        op.add_column("stock_game_state_daily", col)
    op.add_column(
        "active_directions",
        sa.Column(
            "capital_sponsor",
            pg.JSONB(),
            nullable=True,
            comment="DEC-263 E3 · 方向级资金主体画像(20:03 research_layer_fill 机器写 · 不是研判场写):{sw_l1, fund_overweight_x, fund_alloc_end_date, fund_alloc_scope, fund_float_share_pct_median, members_accumulate_sig, supply_calendar_max_pct, supply_calendar_max_code, nt_relevance, crowded, rebalance_room, as_of}",
        ),
    )
    op.create_table(
        "fund_sector_allocation_quarterly",
        sa.Column(
            "end_date",
            sa.Text(),
            nullable=False,
            comment="报告期 YYYYMMDD(fund_portfolio_quarterly.end_date 同口径)",
        ),
        sa.Column(
            "l1_code", sa.Text(), nullable=False, comment="申万一级代码(sw_industry_member.l1_code)"
        ),
        sa.Column("l1_name", sa.Text(), nullable=False),
        sa.Column(
            "fund_mkv_yi",
            sa.Numeric(18, 4),
            nullable=True,
            comment="公募持有该行业股票市值合计(亿元 · 全部披露持仓 · 含被动)",
        ),
        sa.Column(
            "fund_ratio",
            sa.Numeric(8, 6),
            nullable=True,
            comment="该行业 ÷ 公募全部披露持股市值 · 0~1",
        ),
        sa.Column(
            "mcap_yi",
            sa.Numeric(18, 4),
            nullable=True,
            comment="该行业全 A 总市值合计(亿元 · daily_quotes.mcap_yi ≤ 报告期最近交易日)",
        ),
        sa.Column(
            "mcap_ratio", sa.Numeric(8, 6), nullable=True, comment="该行业 ÷ 全 A 总市值 · 0~1"
        ),
        sa.Column(
            "overweight_x",
            sa.Numeric(8, 4),
            nullable=True,
            comment="超配倍数 = fund_ratio ÷ mcap_ratio · ≥FUND_OVERWEIGHT_CROWD_X 进拥挤 · ≤FUND_UNDERWEIGHT_ROOM_X 进补配空间",
        ),
        sa.Column("n_funds", sa.Integer(), nullable=True),
        sa.Column("n_stocks", sa.Integer(), nullable=True),
        sa.Column(
            "scope",
            sa.Text(),
            nullable=False,
            comment="full(半年报 / 年报全持仓)/ top10(季报前十大 · 只作方向参考 · 口径不可与 full 比)",
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("end_date", "l1_code", name="pk_fund_sector_allocation_quarterly"),
        comment="DEC-263 E3 · 公募行业配置(申万一级 × 报告期)· 周日 09:30 fund_sector_allocation 重算 · 读方 research_layer_fill / query_fund_crowding(sector_allocation=True)",
    )
    _set_scope(_SCOPE_NEW)


def downgrade() -> None:
    _set_scope(_SCOPE_OLD)
    op.drop_table("fund_sector_allocation_quarterly")
    op.drop_column("active_directions", "capital_sponsor")
    for col in reversed(GAME_NEW_COLUMNS):
        op.drop_column("stock_game_state_daily", col)
