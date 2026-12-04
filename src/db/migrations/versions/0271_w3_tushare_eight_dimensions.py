"""0271 · expand:W3 八项 tushare 新维度落表(拍板 5 · DEC-246 · 2026-09-26)

## 为什么(PLAN-2026-09-25 §2.A W3 · 数据层拍板 5(略)· 交接件 batch6 段二)

八项都是 **tushare 独有维度**(iFinD 没有同一个量),不与 iFinD 表争写(DEC-230 单写方原则不动);
**新表新列**,不往既有表塞同名列(`daily_quotes.pe_static` 曾同名装过两家口径 · DEC-230 模块头实证)。
首版一律「直接上线 + 否决留痕 + 日报校准」三件套(铁律 42/44):进红旗 / 持仓法庭的先 advisory 只印,不进三道动作闸。

真调(2026-09-24 · 本会话):`moneyflow` 5,569 行 · `stk_shock` 22 / `stk_high_shock` 0 / `stk_alert` 275(在榜清单)· `bak_daily` 5,577 ·
`tdx_daily` 616 · `tdx_index(trade_date)` 613 · `limit_list_ths` 51(iFinD 涨停池 52 · 封单额 51/51 一致)· `hm_detail` 244(iFinD 派系表同日 28 行)·
`etf_sh_cons(510300)` 300 · `stk_seasoned(ann_date)` 9。

## 九张表(一项一表 · 序 4 多一张板块名录)

| 序 | 表 | 写方(yaml 条目) | 唯一读方(首版) |
|---|---|---|---|
| 1 | `moneyflow_l2_daily` | `moneyflow_l2_daily` | 证据包资金段(对倒比 / 特大单派发日数)· 红旗 advisory 候选(只印) |
| 2 | `exchange_alert_daily` | `exchange_shock` / `exchange_high_shock` / `exchange_alert`(三条目一表 · `kind` 区分) | 红旗 advisory `exchange_alert`(上桌必答 · 不闸)· 证据包价格段一句 |
| 3 | `tdx_stock_daily` | `tdx_stock_daily` | 证据包价格段 D0 读数(内外盘比 · 攻击波 · 强弱度) |
| 4 | `tdx_board_daily` + `tdx_board_index` | `tdx_board_daily` / `tdx_board_index` | 证据包市场主线页「通达信板块横截面」旁证(不进簇判据) |
| 5 | `limit_list_ths_daily` | `limit_list_ths_daily` | 只作核对不替换:18:20 日报「W3 校准」段印与 iFinD 涨停池的差异 |
| 6 | `hot_money_detail_ts` | `hot_money_detail_ts`(+ 一次性回补 2023 起) | 派系胜率复算脚本 `scripts/skill_recompute/b10_hm_pg_ts_winrate.py` · 日报与 iFinD 派系表交集核对 |
| 7 | `etf_basket_daily` | `etf_basket_sh` / `etf_basket_sz`(只取旗舰 ETF) | `chip_persona` nt:Δ份额 × 篮子权重 = 个股被动买入(元 · 只印进 etf_heat 读数) |
| 8 | `seasoned_offering` | `seasoned_offering`(ann_date 回看 5 天) | 证据包价格段「定增价锚」 |

expand-only(铁律 35):只建表;downgrade drop 九表。单位:资金类一律 **元**(tushare 万元 ×1e4 · 与 iFinD 表同单位);
通达信原单位列(手 / 万元 / 亿)列名带后缀或注释标明,不与 iFinD 同名列混读。

Revision ID: 0271
Revises: 0270
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0271"
down_revision: str | Sequence[str] | None = "0270"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES: tuple[str, ...] = (
    "moneyflow_l2_daily",
    "exchange_alert_daily",
    "tdx_stock_daily",
    "tdx_board_daily",
    "tdx_board_index",
    "limit_list_ths_daily",
    "hot_money_detail_ts",
    "etf_basket_daily",
    "seasoned_offering",
)


def _vendor_cols() -> list[sa.Column]:
    return [
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="tushare"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
    ]


def _num(name: str, p: int = 20, s: int = 2, comment: str | None = None) -> sa.Column:
    return sa.Column(name, sa.Numeric(p, s), nullable=True, comment=comment)


def upgrade() -> None:
    # ── 1 · 沪深 L2 主动买卖四档毛额(买卖分开 · iFinD 只给净额)──────────────────────
    l2_cols: list[Any] = [
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
    ]
    for tier, cn in (("sm", "小单"), ("md", "中单"), ("lg", "大单"), ("elg", "特大单")):
        for side, sc in (("buy", "买"), ("sell", "卖")):
            l2_cols.append(
                sa.Column(
                    f"{side}_{tier}_vol", sa.BigInteger(), nullable=True, comment=f"{cn}{sc}量(手)"
                )
            )
            l2_cols.append(
                _num(f"{side}_{tier}_amount", 20, 2, f"{cn}{sc}额(元 · tushare 万元 ×1e4)")
            )
    l2_cols += [
        sa.Column("net_mf_vol", sa.BigInteger(), nullable=True, comment="净流入量(手)"),
        _num("net_mf_amount", 20, 2, "净流入额(元)"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code", name="pk_moneyflow_l2_daily"),
    ]
    op.create_table("moneyflow_l2_daily", *l2_cols)
    op.execute(
        "COMMENT ON TABLE moneyflow_l2_daily IS "
        "'W3-1 拍板 5 · tushare moneyflow 沪深 L2 主动买卖四档毛额(2010 起 · 买卖分开)· 独立量:阈值不可与 iFinD 资金流互换 · "
        "对倒比 = min(特大买, 特大卖) ÷ max(…) · 派发读数 = 特大卖 > 买 连续 N 日 · 读方 = 证据包资金段 / 红旗 advisory 候选(只印)'"
    )

    # ── 2 · 交易所异动 / 严重异动 / 重点监控(三源一表 · kind 区分)──────────────────
    op.create_table(
        "exchange_alert_daily",
        sa.Column(
            "trade_date",
            sa.Date(),
            nullable=False,
            comment="shock = 公告日 · alert = 重点监控起始日",
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False, comment="shock / high_shock / alert"),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("market", sa.Text(), nullable=True, comment="交易所(shock 类)"),
        sa.Column("reason", sa.Text(), nullable=True, comment="异常说明(shock 类)"),
        sa.Column("period", sa.Text(), nullable=True, comment="异常期间原文(shock 类)"),
        sa.Column("period_end", sa.Date(), nullable=True, comment="重点监控截止日(alert 类)"),
        sa.Column("alert_type", sa.Text(), nullable=True, comment="重点监控类别(alert 类)"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code", "kind", name="pk_exchange_alert_daily"),
    )
    op.create_index("ix_exchange_alert_code_date", "exchange_alert_daily", ["code", "trade_date"])
    op.execute(
        "COMMENT ON TABLE exchange_alert_daily IS "
        "'W3-2 拍板 5 · 交易所异常波动(stk_shock)/ 严重异常波动(stk_high_shock)/ 重点监控证券(stk_alert · 在榜窗 trade_date..period_end)· "
        "监管介入 = 派发段最硬的官方事实 · 读方 = 红旗 advisory exchange_alert(上桌必答 · 20 庭日后再议 hard)/ 证据包价格段'"
    )

    # ── 3 · 通达信个股口径:强弱度 / 活跃度 / 攻击波 / 内外盘 / 笔换手 ────────────────
    op.create_table(
        "tdx_stock_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        _num("close", 14, 4, "收盘(通达信 · 自核用 · 不替 daily_quotes)"),
        _num("pct_change", 8, 3),
        _num("vol_ratio", 10, 3, "量比"),
        _num("turnover_pct", 8, 3, "换手率 %"),
        _num("swing_pct", 8, 3, "振幅 %"),
        _num("vol_lots", 18, 2, "成交量(手)"),
        _num("amount_wan", 18, 2, "成交额(万元 · 通达信原单位)"),
        _num("inner_vol_lots", 18, 2, "内盘 = 主动卖(手)"),
        _num("outer_vol_lots", 18, 2, "外盘 = 主动买(手)"),
        _num("avg_price", 14, 4, "均价"),
        _num("strength", 10, 3, "强弱度 %"),
        _num("activity", 12, 2, "活跃度"),
        _num("avg_turnover", 10, 4, "笔换手"),
        _num("attack", 10, 3, "攻击波 %"),
        _num("interval_3", 10, 3, "近 3 月涨幅 %"),
        _num("interval_6", 10, 3, "近 6 月涨幅 %"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code", name="pk_tdx_stock_daily"),
    )
    op.execute(
        "COMMENT ON TABLE tdx_stock_daily IS "
        "'W3-3 拍板 5 · tushare bak_daily 通达信口径(2018 起)· 内外盘比 = 外盘 ÷ 内盘 · 攻击波 / 强弱度 / 活跃度 · "
        "读方 = 证据包价格段 D0 读数(只印 · 分位在自身历史内算)'"
    )

    # ── 4 · 通达信板块日线 38 列 + 名录 ────────────────────────────────────────────
    op.create_table(
        "tdx_board_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column(
            "board_code", sa.Text(), nullable=False, comment="通达信板块码(全码 · 如 881115.TDX)"
        ),
        _num("close", 14, 4),
        _num("open", 14, 4),
        _num("high", 14, 4),
        _num("low", 14, 4),
        _num("pre_close", 14, 4),
        _num("change", 14, 4),
        _num("pct_change", 8, 3),
        _num("vol", 18, 2, "成交量(手)"),
        _num("amount", 18, 2, "成交额(万元)"),
        _num("rise", 8, 3, "收盘涨速 %"),
        _num("vol_ratio", 10, 3),
        _num("turnover_rate", 8, 3),
        _num("swing", 8, 3),
        sa.Column("up_num", sa.Integer(), nullable=True, comment="上涨家数"),
        sa.Column("down_num", sa.Integer(), nullable=True, comment="下跌家数"),
        sa.Column("limit_up_num", sa.Integer(), nullable=True, comment="涨停家数"),
        sa.Column("limit_down_num", sa.Integer(), nullable=True, comment="跌停家数"),
        sa.Column("lu_days", sa.Integer(), nullable=True, comment="连涨天数"),
        _num("ret_3d", 8, 3),
        _num("ret_5d", 8, 3),
        _num("ret_10d", 8, 3),
        _num("ret_20d", 8, 3),
        _num("ret_60d", 8, 3),
        _num("mtd", 8, 3),
        _num("ytd", 8, 3),
        _num("ret_1y", 8, 3),
        _num("pe", 12, 3),
        _num("pb", 12, 3),
        _num("float_mv", 18, 2, "流通市值(亿)"),
        _num("ab_total_mv", 18, 2, "AB 股总市值(亿)"),
        _num("float_share", 18, 2, "流通股本(亿)"),
        _num("total_share", 18, 2, "总股本(亿)"),
        _num("bm_buy_net", 20, 2, "主买净额(tushare 文档:元 · 供应商口径)"),
        _num("bm_buy_ratio", 8, 3, "主买占比 %"),
        _num("bm_net", 20, 2, "主力净额(tushare 未标单位 · 只作同日横截面排序)"),
        _num("bm_ratio", 8, 3, "主力占比 %"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "board_code", name="pk_tdx_board_daily"),
    )
    op.execute(
        "COMMENT ON TABLE tdx_board_daily IS "
        "'W3-4 拍板 5 · tushare tdx_daily 通达信板块日线(616 板块 · 涨停家数 / 连涨天数 / 大单净买 一表齐)· "
        "读方 = 证据包市场主线页「通达信板块横截面」旁证(不进簇判据 · 板块名从 tdx_board_index 取)'"
    )
    op.create_table(
        "tdx_board_index",
        sa.Column("board_code", sa.Text(), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=True, comment="最近一次名录刷新日"),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column(
            "idx_type",
            sa.Text(),
            nullable=True,
            comment="概念板块 / 行业板块 / 风格板块 / 地区板块",
        ),
        sa.Column("idx_count", sa.Integer(), nullable=True, comment="成分数"),
        _num("total_mv", 18, 2, "亿"),
        _num("float_mv", 18, 2, "亿"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("board_code", name="pk_tdx_board_index"),
    )
    op.execute(
        "COMMENT ON TABLE tdx_board_index IS "
        "'W3-4 · tushare tdx_index 通达信板块名录(2026-09-24 真调 tdx_index(trade_date=20260924) 613 行 · 按 trade_date 每日全量覆盖 · 一码一行 · 读方 = tdx_board_daily 印名 · 取法依据见 DEC-246 / 回执 §1)'"
    )

    # ── 5 · 同花顺涨停榜(只作核对不替换 iFinD 涨停池)────────────────────────────────
    op.create_table(
        "limit_list_ths_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column(
            "limit_type",
            sa.Text(),
            nullable=False,
            comment="涨停池 / 连扳池 / 冲刺涨停 / 炸板池 / 跌停池",
        ),
        sa.Column("name", sa.Text(), nullable=True),
        _num("price", 14, 4),
        _num("pct_chg", 8, 3),
        sa.Column(
            "open_num",
            sa.Integer(),
            nullable=True,
            comment="开板次数(同花顺口径 · 与 iFinD 开板次数 09-24 只 23/51 一致 · 不互换)",
        ),
        sa.Column("lu_desc", sa.Text(), nullable=True, comment="涨停原因"),
        sa.Column("tag", sa.Text(), nullable=True, comment="涨停标签(首板 / N天M板)"),
        sa.Column("status", sa.Text(), nullable=True, comment="涨停状态(换手板 / 一字板 / T字板)"),
        _num("limit_order", 20, 2, "封单量"),
        _num("limit_amount", 20, 2, "封单额(元 · 与 iFinD fd_amount 09-24 51/51 一致)"),
        _num("turnover_rate", 8, 3),
        _num("free_float", 20, 2, "实际流通(元)"),
        _num("lu_limit_order", 20, 2, "最大封单"),
        _num("limit_up_suc_rate", 8, 4, "近一年涨停封板率(0~1)"),
        _num("turnover", 20, 2, "成交额"),
        sa.Column("market_type", sa.Text(), nullable=True, comment="HS / GEM / STAR / …"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code", "limit_type", name="pk_limit_list_ths_daily"),
    )
    op.execute(
        "COMMENT ON TABLE limit_list_ths_daily IS "
        "'W3-5 拍板 5 · tushare limit_list_ths 同花顺涨停榜(2023-11 起 · 16 点更新)· **只作核对不替换** iFinD 涨停池 limit_list_daily(W4 不换清单第一条)· "
        "封板成功率 / 板单类别 是 iFinD 池没有的两列 · 读方 = 18:20 日报「W3 校准」段(封单额 / 连板数 / 池差集)'"
    )

    # ── 6 · 游资每日明细(tushare 口径 · 独立于 iFinD 派系表)─────────────────────────
    op.create_table(
        "hot_money_detail_ts",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column(
            "hm_name",
            sa.Text(),
            nullable=False,
            comment="游资名(tushare 派系名 · 与 iFinD hot_money_detail.hm_name 09-24 交集 15/28)",
        ),
        sa.Column(
            "seq",
            sa.SmallInteger(),
            nullable=False,
            server_default="1",
            comment="同 (日, 码, 游资) 多营业部行序号(写方合成)",
        ),
        sa.Column("stock_name", sa.Text(), nullable=True),
        _num("buy_amount", 20, 2, "元"),
        _num("sell_amount", 20, 2, "元"),
        _num("net_amount", 20, 2, "元"),
        sa.Column("hm_orgs", sa.Text(), nullable=True, comment="关联营业部"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint(
            "trade_date", "code", "hm_name", "seq", name="pk_hot_money_detail_ts"
        ),
    )
    op.create_index("ix_hot_money_detail_ts_hm", "hot_money_detail_ts", ["hm_name", "trade_date"])
    op.execute(
        "COMMENT ON TABLE hot_money_detail_ts IS "
        "'W3-6 拍板 5 · tushare hm_detail 游资每日明细(2023-01 起 · 一次性回补)· 独立于 iFinD 派系表 hot_money_detail(那张不动)· "
        "读方 = 派系胜率复算脚本 scripts/skill_recompute/b10_hm_pg_ts_winrate.py(T+1 / T+5 / T+20)· 日报交集核对'"
    )

    # ── 7 · ETF 申赎篮子(只取旗舰 ETF)──────────────────────────────────────────────
    op.create_table(
        "etf_basket_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("etf_code", sa.Text(), nullable=False, comment="6 位 ETF 码"),
        sa.Column("con_code", sa.Text(), nullable=False, comment="6 位成分股码"),
        sa.Column("con_name", sa.Text(), nullable=True),
        sa.Column("qty", sa.Integer(), nullable=True, comment="每篮子股票数量(股)"),
        sa.Column("sub_flag", sa.Text(), nullable=True, comment="现金替代标志(允许 / 必须 / 禁止)"),
        _num("cpr", 10, 3, "申购现金替代溢价比率 %"),
        _num("rdr", 10, 3, "赎回现金替代折价比率 %"),
        _num("sca", 20, 3, "替代金额(元 · 沪)"),
        _num("sub_cc", 20, 3, "申购现金(深)"),
        _num("red_cc", 20, 3, "赎回现金(深)"),
        sa.Column("exchange", sa.Text(), nullable=True),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "etf_code", "con_code", name="pk_etf_basket_daily"),
    )
    op.create_index("ix_etf_basket_con", "etf_basket_daily", ["con_code", "trade_date"])
    op.execute(
        "COMMENT ON TABLE etf_basket_daily IS "
        "'W3-7 拍板 5 · tushare etf_sh_cons / etf_sz_cons 每日申赎篮子(只取 chip_persona 旗舰 ETF 码表 · 全市场 >6 万行/日不取)· "
        "读方 = chip_persona nt:Δ份额 × 篮子权重(qty × 收盘 ÷ Σ)= 个股被动买入(元 · 只印进 etf_heat 读数 · 不改权重)'"
    )

    # ── 8 · 增发 / 定增(定价基准 · 发行价 · 发行对象)─────────────────────────────────
    op.create_table(
        "seasoned_offering",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("first_ann_date", sa.Date(), nullable=False, comment="首次公告日(= 项目键)"),
        sa.Column("ann_date", sa.Date(), nullable=False, comment="最新公告日"),
        sa.Column("fo_type", sa.Text(), nullable=True, comment="公开 / 非公开"),
        sa.Column("fo_stock_type", sa.Text(), nullable=True),
        sa.Column(
            "cur_stage",
            sa.Text(),
            nullable=True,
            comment="意向 / 董事会预案 / 监管审批 / 实施 / 终止",
        ),
        sa.Column("plan_chg_type", sa.Text(), nullable=True),
        sa.Column("pricing_method", sa.Text(), nullable=True),
        sa.Column("pricing_base_dt", sa.Date(), nullable=True, comment="定价基准日"),
        sa.Column("price_basis", sa.Text(), nullable=True, comment="定价依据原文"),
        _num("fo_price_low", 14, 4, "预计发行价下限(元)"),
        _num("fo_price_high", 14, 4, "预计发行价上限(元)"),
        _num("fo_price_ratio", 8, 3, "相对基准价比例 %"),
        _num("fo_raise_total", 20, 2, "预计募集总额(元)"),
        sa.Column("fo_purpose", sa.Text(), nullable=True),
        sa.Column("fo_investor", sa.Text(), nullable=True, comment="发行对象"),
        sa.Column("sub_method", sa.Text(), nullable=True),
        sa.Column("issue_obj_type", sa.Text(), nullable=True),
        _num("fo_price_act", 14, 4, "实际发行价(元)"),
        _num("fo_vol_act", 20, 2, "实际发行量"),
        _num("fo_raise_total_act", 20, 2, "实际募集总额(元)"),
        _num("fo_raise_net_act", 20, 2),
        sa.Column("new_share_list_dt", sa.Date(), nullable=True, comment="新股上市日"),
        sa.Column("ex_right_dt", sa.Date(), nullable=True),
        sa.Column("valid_end_dt", sa.Date(), nullable=True, comment="决议有效期止"),
        sa.Column("update_flag", sa.Text(), nullable=True),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("code", "first_ann_date", "ann_date", name="pk_seasoned_offering"),
    )
    op.create_index("ix_seasoned_offering_code_ann", "seasoned_offering", ["code", "ann_date"])
    op.execute(
        "COMMENT ON TABLE seasoned_offering IS "
        "'W3-8 拍板 5 · tushare stk_seasoned 增发(按 ann_date 回看 5 天 · 稀疏)· 定增发行价 = 最硬的机构成本线 · "
        "读方 = 证据包价格段「定增价锚」(实际发行价 > 预计下限 · 现价 / 锚)· 吸筹段判据只印'"
    )


def downgrade() -> None:
    for t in reversed(TABLES):
        op.drop_table(t)
