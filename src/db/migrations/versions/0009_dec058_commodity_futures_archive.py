"""DEC-058 · 商品期货扩展 · 4 张归档表(2026-05-07)

Revision ID: 0009
Revises: 0008
Create Date: 2026-05-07

⚠️ DEC-058 钦定(2026-05-07)· 商品期货扩展 4 张归档表 + dedup 防重
   重大变更需用户当场拍板 · 不允许凭感觉删除任一字段
   详见 docs/decisions/DEC-058-commodity-futures-extension.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案 + git blame

4 新表(期货扩展跟 cls_telegraph 同款 · DB 层 + 推送层 双层 dedup):

**新表 1 · `futures_quotes_archive`**(期货分钟级行情存档)
- 数据源 ak.futures_main_sina + futures_zh_minute_sina · routine 5 min 写库 + 1 min 交易时段
- 主键 (symbol, timestamp) UNIQUE · INSERT IGNORE 防重
- 索引 (symbol) + (timestamp) GIN

**新表 2 · `futures_news_archive`**(期货新闻舆情存档)
- 数据源 ak.futures_news_baidu + news_cctv + WebSearch 兜底 · routine 5 min(交易时段 1 min)
- news_hash sha256 前 16 位 · UNIQUE INDEX 防重
- matched_keywords ARRAY · Hook 关键词扫描

**新表 3 · `futures_position_rank_archive`**(三大所持仓榜 daily 18:30)
- 数据源 ak.get_dce_rank_table + get_czce_rank_table + get_shfe_rank_table
- 主键 (date, exchange, symbol, member_rank) UNIQUE
- 索引 (symbol, date) + (member_name)

**新表 4 · `swine_spot_archive`**(生猪现货价 daily 17:00)
- 数据源 ak.spot_hog_* 9 接口聚合 · routine daily 17:00 写库
- 主键 (date, source, indicator) UNIQUE
- 索引 (date) + (indicator)

合计:**+4 表 + +8 索引**(GIN + B-tree)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ===== 新表 1 · futures_quotes_archive(期货分钟级行情) =====
    op.create_table(
        "futures_quotes_archive",
        sa.Column("symbol", sa.Text, nullable=False, comment="期货合约 LH2509 等"),
        sa.Column(
            "timestamp",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            comment="分钟级时间戳 · 真核索引",
        ),
        sa.Column("open", sa.Numeric(12, 4), comment="开盘价"),
        sa.Column("high", sa.Numeric(12, 4), comment="最高价"),
        sa.Column("low", sa.Numeric(12, 4), comment="最低价"),
        sa.Column("close", sa.Numeric(12, 4), comment="收盘价"),
        sa.Column("volume", sa.BigInteger, comment="成交量(手)"),
        sa.Column("open_interest", sa.BigInteger, comment="持仓量(手)"),
        sa.Column("change_pct", sa.Numeric(8, 4), comment="涨跌幅 %"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("symbol", "timestamp"),
        comment=(
            "DEC-058 · 期货分钟级行情存档 · ak.futures_main_sina + futures_zh_minute_sina · "
            "routine 5 min(交易时段 1 min)写入 · skill-104 D6 技术面历史回看"
        ),
    )
    op.create_index(
        "ix_futures_quotes_symbol_ts",
        "futures_quotes_archive",
        ["symbol", "timestamp"],
    )

    # ===== 新表 2 · futures_news_archive(期货新闻舆情存档) =====
    op.create_table(
        "futures_news_archive",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "publish_ts",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            comment="发布时间(分钟级)",
        ),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("content", sa.Text),
        sa.Column(
            "source",
            sa.Text,
            comment="ak.futures_news_baidu / news_cctv / WebSearch",
        ),
        sa.Column(
            "matched_keywords",
            postgresql.ARRAY(sa.Text),
            comment="Hook 关键词命中列表(如 ['生猪', '母猪', '收储'])",
        ),
        sa.Column(
            "matched_codes",
            postgresql.ARRAY(sa.Text),
            comment="期货品种代码列表(如 ['LH', 'm'])",
        ),
        sa.Column(
            "news_hash",
            sa.Text,
            nullable=False,
            comment="title+url sha256 前 16 位 · 防重复入库",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("news_hash", "publish_ts", name="uq_futures_news_hash"),
        comment=(
            "DEC-058 · 期货新闻舆情存档 · 跟 cls_telegraph 同款 dedup · "
            "Hook_206 生猪关键词监控 + skill-104 D2/D4 + skill-105 P0/P1 催化剂跟踪"
        ),
    )
    op.create_index("ix_futures_news_publish_ts", "futures_news_archive", ["publish_ts"])
    op.create_index(
        "ix_futures_news_matched_keywords_gin",
        "futures_news_archive",
        ["matched_keywords"],
        postgresql_using="gin",
    )

    # ===== 新表 3 · futures_position_rank_archive(三大所持仓榜) =====
    op.create_table(
        "futures_position_rank_archive",
        sa.Column("date", sa.Date, nullable=False, comment="持仓榜日期"),
        sa.Column(
            "exchange",
            sa.Text,
            nullable=False,
            comment="DCE / CZCE / SHFE",
        ),
        sa.Column("symbol", sa.Text, nullable=False, comment="期货品种代码 LH/m/c/cu 等"),
        sa.Column(
            "member_rank",
            sa.Integer,
            nullable=False,
            comment="排名 1-20",
        ),
        sa.Column("member_name", sa.Text, nullable=False, comment="期货公司名"),
        sa.Column("long_position", sa.BigInteger, comment="多头持仓(手)"),
        sa.Column("long_change", sa.BigInteger, comment="多头单日变动"),
        sa.Column("short_position", sa.BigInteger, comment="空头持仓(手)"),
        sa.Column("short_change", sa.BigInteger, comment="空头单日变动"),
        sa.Column("net_position", sa.BigInteger, comment="净持仓(多-空)"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("date", "exchange", "symbol", "member_rank"),
        comment=(
            "DEC-058 · 三大商品所持仓榜存档 · DCE/CZCE/SHFE 每日 18:30 后真发 · "
            "skill-106 解读 + skill-104 D5 资金面 + D10 持仓结构"
        ),
    )
    op.create_index(
        "ix_futures_position_symbol_date",
        "futures_position_rank_archive",
        ["symbol", "date"],
    )
    op.create_index(
        "ix_futures_position_member_name",
        "futures_position_rank_archive",
        ["member_name"],
    )

    # ===== 新表 4 · swine_spot_archive(生猪现货价 daily 17:00) =====
    op.create_table(
        "swine_spot_archive",
        sa.Column("date", sa.Date, nullable=False, comment="数据日期"),
        sa.Column(
            "source",
            sa.Text,
            nullable=False,
            comment="ak.spot_hog_soozhu / spot_hog_year_trend_soozhu / spot_hog_zhuzhi_jingxi 等",
        ),
        sa.Column(
            "indicator",
            sa.Text,
            nullable=False,
            comment="全国均价 / 北京 / 河南 / 广州 等",
        ),
        sa.Column("price", sa.Numeric(8, 2), comment="价格(元/公斤)"),
        sa.Column(
            "yoy_pct",
            sa.Numeric(8, 4),
            comment="同比变化 %",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("date", "source", "indicator"),
        comment=(
            "DEC-058 · 生猪现货价存档 · ak.spot_hog_* 9 接口 · "
            "daily 17:00 写入 · skill-105 阶段 6 现货价 + skill-104 D1 供需基本面"
        ),
    )
    op.create_index("ix_swine_spot_date", "swine_spot_archive", ["date"])
    op.create_index(
        "ix_swine_spot_indicator",
        "swine_spot_archive",
        ["indicator"],
    )


def downgrade() -> None:
    # 严格逆操作 · 防回归铁律 11
    op.drop_index("ix_swine_spot_indicator", table_name="swine_spot_archive")
    op.drop_index("ix_swine_spot_date", table_name="swine_spot_archive")
    op.drop_table("swine_spot_archive")

    op.drop_index("ix_futures_position_member_name", table_name="futures_position_rank_archive")
    op.drop_index("ix_futures_position_symbol_date", table_name="futures_position_rank_archive")
    op.drop_table("futures_position_rank_archive")

    op.drop_index("ix_futures_news_matched_keywords_gin", table_name="futures_news_archive")
    op.drop_index("ix_futures_news_publish_ts", table_name="futures_news_archive")
    op.drop_table("futures_news_archive")

    op.drop_index("ix_futures_quotes_symbol_ts", table_name="futures_quotes_archive")
    op.drop_table("futures_quotes_archive")
