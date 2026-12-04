"""0273 · expand:W7 技术因子风险读数表 `tech_factor_daily`(数据层拍板 9 · DEC-248 · 2026-09-26)

## 为什么(PLAN-2026-09-25 §2.A W7 · 拍板 9(略)· 依据 RESULT-2026-09-24-tushare-factor-ic-tech.md)

23 个月末截面(2024-09 ~ 2026-07 · 全市场 ≈5,620 只)过线(|IC20| ≥ 0.03 ∧ |ICIR| ≥ 0.5)的 11 个因子 **IC 全为负**
(amount / brar_ar / dmi_pdi / mtm / dpo / vol / macd_dif / dfma_dif / cci / bias2 / kdj):因子值越高、未来 20 日收益越低
⇒ 它们是**追高的风险读数**,不是入场信号。W7 把 tushare `stk_factor_pro`(与通达信公式逐位一致 · 单次 10,000 行 · `fields` 只取 40 列)
日更一调落表,读方三处只印:证据包价格段「技术因子分位」一行 · 红旗 advisory `tech_chase`(RSI24 / MTM / BRAR-AR 当日截面高分位 = 追高减分 · 只印不闸)·
D1 预裁排序键的**减分项** `risk_penalty`(不否决 · 与 D2 机械段位读数并排印)。

## 表(独立量 · 通达信原单位 · 不复权 `_bfq` 列 · 列名去 `_bfq` 后缀)

PK (trade_date, code)。价格 / 量额 / 市值几列(close / pct_chg / amount / vol / turnover_rate / turnover_rate_f / total_mv / circ_mv)
只作自核与横截面分位的伴随量,**不替代 iFinD 主源**(`daily_quotes` / `daily_basic_daily` 那边不动)。

expand-only(铁律 35);downgrade drop。

Revision ID: 0273
Revises: 0272
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0273"
down_revision: str | Sequence[str] | None = "0272"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (列名, 精度, 标度, 注释)· 顺序 = tushare fields 顺序(ts_code / trade_date 之外)
COLUMNS: tuple[tuple[str, int, int, str], ...] = (
    ("close", 14, 4, "收盘(自核 · 不替 daily_quotes)"),
    ("pct_chg", 10, 4, "涨跌幅 %"),
    ("amount", 20, 3, "成交额(tushare 原单位 · 千元)"),
    ("vol", 20, 2, "成交量(手)"),
    ("turnover_rate", 10, 4, "换手率 %"),
    ("turnover_rate_f", 10, 4, "自由流通换手率 %"),
    ("total_mv", 20, 4, "总市值(万元)"),
    ("circ_mv", 20, 4, "流通市值(万元)"),
    ("rsi_6", 10, 3, "RSI 6(不复权)"),
    ("rsi_12", 10, 3, "RSI 12"),
    ("rsi_24", 10, 3, "RSI 24 · IC20 −0.085(高 = 追高减分)"),
    ("mtm", 14, 4, "MTM 动量(价差 · 原单位)· IC20 −0.095"),
    ("mtmma", 14, 4, "MTM 均线"),
    ("brar_ar", 12, 5, "BRAR AR · IC20 −0.099"),
    ("brar_br", 12, 5, "BRAR BR"),
    ("cci", 12, 5, "CCI · IC20 −0.075"),
    ("bias1", 10, 3, "BIAS 1"),
    ("bias2", 10, 3, "BIAS 2 · IC20 −0.069"),
    ("bias3", 10, 3, "BIAS 3"),
    ("dmi_pdi", 12, 5, "DMI PDI · IC20 −0.096"),
    ("dmi_mdi", 12, 5, "DMI MDI"),
    ("dmi_adx", 12, 5, "DMI ADX"),
    ("macd_dif", 12, 4, "MACD DIF · IC20 −0.081"),
    ("macd_dea", 12, 4, "MACD DEA"),
    ("macd", 12, 4, "MACD 柱"),
    ("kdj_k", 12, 5, "KDJ K"),
    ("kdj_d", 12, 5, "KDJ D"),
    ("kdj_j", 12, 5, "KDJ J(tushare `kdj_bfq`)· IC20 −0.053"),
    ("dpo", 12, 4, "DPO · IC20 −0.084"),
    ("roc", 12, 5, "ROC"),
    ("trix", 12, 5, "TRIX"),
    ("mfi", 12, 5, "MFI"),
    ("cr", 12, 5, "CR"),
    ("psy", 10, 3, "PSY"),
    ("updays", 6, 1, "连涨天数"),
    ("downdays", 6, 1, "连跌天数"),
    ("topdays", 6, 1, "距新高天数"),
    ("lowdays", 6, 1, "距新低天数"),
)


def upgrade() -> None:
    cols: list[Any] = [
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        *[sa.Column(n, sa.Numeric(p, s), nullable=True, comment=c) for n, p, s, c in COLUMNS],
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="tushare"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", "code", name="pk_tech_factor_daily"),
    ]
    op.create_table("tech_factor_daily", *cols)
    op.execute(
        "COMMENT ON TABLE tech_factor_daily IS "
        "'W7 拍板 9 · tushare stk_factor_pro 技术因子(不复权 · 通达信公式 · 40 列 fields)· 风险读数不是入场信号(23 月末截面 11 个过线因子 IC 全负)· "
        "读方 = 证据包价格段「技术因子分位」/ 红旗 advisory tech_chase(只印)/ D1 预裁 risk_penalty 减分项(不否决)'"
    )


def downgrade() -> None:
    op.drop_table("tech_factor_daily")
