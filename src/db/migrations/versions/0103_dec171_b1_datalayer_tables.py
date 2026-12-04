"""DEC-171 批1 ③ · 数据层新表 8 张(证据包/筹码标签/保险丝/微盘代理/席位标签/竞价存档/ETF行情/包manifest)

Revision ID: 0103
Revises: 0102
Create Date: 2026-08-01

⚠️ DEC-171 钦定(2026-08-01 · v4 全链重构批1 地基)· 重大变更需用户当场拍板
   施工权威 = docs/redesign-2026-08/PROPOSAL.md + modules/design_D_datalayer.md
   清单权威 = review_R3_migration.md §1.1(PROPOSAL「6 张」已勘误 15 张)

## 表清单(全新表 · 0 view 依赖 · 铁律 33 不适用;铁律 35 纯 expand)
   1. evidence_pack_daily      证据包七段(design_D §1 · pack_ver additive-only 契约 R1 §4-1)
   2. evidence_pack_manifest   日级 manifest RUNNING/READY(R1 §1.1 P1-6 · 研究会段0 三态判定读方)
   3. chip_persona_daily       五主体筹码性格标签(design_D §2)
   4. market_fuse_daily        大盘保险丝双槽(design_D §3)
   5. micro_proxy_snapshot     微盘代理集月快照(design_D §3.1 · 市值最小 400 只自建 proxy)
   6. seat_tags                席位标签维表 + 量化席位 6 条种子(design_D §2.4 · B级已授权推荐值)
   7. auction_snapshot_daily   竞价快照存档(design_C §2.1 · 批1 提前攒量比基线)
   8. etf_quote_daily          4 旗舰 ETF 日行情(批1 preflight ETF 实测降级配套 · tushare fund_daily)
      消费方先落名:chip_persona nt 信号2 + market_fuse 护盘B(BATCH1-LOG preflight ①)

## 真测验证(post-upgrade · 双库)
```sql
SELECT table_name FROM information_schema.tables WHERE table_name IN
 ('evidence_pack_daily','evidence_pack_manifest','chip_persona_daily','market_fuse_daily',
  'micro_proxy_snapshot','seat_tags','auction_snapshot_daily','etf_quote_daily');
SELECT count(*) FROM seat_tags WHERE tag='quant';  -- 期望 6
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0103"
down_revision = "0102"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1 · 证据包七段(PK (trade_date, code) · 同日重跑 ON CONFLICT 覆盖幂等)
    op.create_table(
        "evidence_pack_daily",
        sa.Column("trade_date", sa.Date, primary_key=True, comment="交易日"),
        sa.Column("code", sa.String(10), primary_key=True, comment="股票代码"),
        sa.Column(
            "pack", postgresql.JSONB, nullable=False, comment="七段结构化(design_D §1.1-1.7)"
        ),
        sa.Column(
            "pack_ver",
            sa.Integer,
            nullable=False,
            server_default="1",
            comment="schema 版本 · additive-only 契约(R1 §4-1)· 结构变更 +1 只增不改不删",
        ),
        sa.Column("rendered_md", sa.Text, comment="渲染版 ~800 字(缺失渲染「—(源缺)」防 LLM 脑补)"),
        sa.Column(
            "persona", postgresql.JSONB, comment="五主体分冗余快照(chip_persona_daily 当日行)"
        ),
        sa.Column("coverage", postgresql.JSONB, comment="每段 present/degraded 旗"),
        sa.Column(
            "fuse_state", sa.Text, comment="当日保险丝状态快照(market_fuse_daily verified 槽)"
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        comment="DEC-171 批1 · 证据包七段(20:08 本地 job 产 · 全带分位 · LLM 只判断不搬运)",
    )
    op.create_index(
        "ix_evidence_pack_code_date",
        "evidence_pack_daily",
        ["code", sa.text("trade_date DESC")],
    )

    # 2 · 日级 manifest(job 开跑写 RUNNING · 收尾改 READY · 研究会段0 三态判定 DEC-168 范式)
    op.create_table(
        "evidence_pack_manifest",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column(
            "status",
            sa.Text,
            nullable=False,
            comment="RUNNING/READY/FAILED(骨标 · 研究会段0 读 · 20:15 watchdog 重跑判据)",
        ),
        sa.Column("total", sa.Integer, comment="覆盖集票数"),
        sa.Column("degraded_n", sa.Integer, comment="降级票数(>30% 推质量闸告警卡)"),
        sa.Column("built_at", sa.DateTime(timezone=True), comment="READY 时刻"),
        sa.Column("note", sa.Text, comment="降级/失败摘要"),
        sa.CheckConstraint(
            "status IN ('RUNNING','READY','FAILED')", name="ck_pack_manifest_status"
        ),
        comment="DEC-171 批1 · 证据包日级 manifest(R1 P1-6 · 静默半坏治理)",
    )

    # 3 · 五主体筹码性格标签(分 NULL=该主体不可算 · low_conf 细节在 signals JSONB)
    op.create_table(
        "chip_persona_daily",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column("code", sa.String(10), primary_key=True),
        sa.Column("retail", sa.SmallInteger, comment="散户拥挤分 0-100"),
        sa.Column("hotmoney", sa.SmallInteger, comment="游资活跃分 0-100"),
        sa.Column("inst", sa.SmallInteger, comment="机构参与分 0-100"),
        sa.Column("quant", sa.SmallInteger, comment="量化控盘分 0-100(design_D §2.4 四信号)"),
        sa.Column("nt", sa.SmallInteger, comment="国家队相关分 0-100(ETF 信号=成交额分位降级版)"),
        sa.Column("label", sa.Text, comment="主导标签(§2.6 规则 · 双主导/无主导·冷门/低覆盖后缀)"),
        sa.Column(
            "signals",
            postgresql.JSONB,
            comment="逐信号 value+sub_score+present(early_footprint 透明结构)",
        ),
        sa.Column("coverage_n", sa.SmallInteger, comment="有效主体数(<3 标签带低覆盖后缀)"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        comment="DEC-171 批1 · 五主体筹码性格标签(20:03 本地 job · 慢变量盘中不重算)",
    )
    op.create_index(
        "ix_chip_persona_code_date",
        "chip_persona_daily",
        ["code", sa.text("trade_date DESC")],
    )

    # 4 · 大盘保险丝双槽(镜像 sentiment_phase 0096 双槽范式)
    op.create_table(
        "market_fuse_daily",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column("slot", sa.Text, primary_key=True, comment="intraday_1433 / verified_2005"),
        sa.Column(
            "stampede_state",
            sa.Text,
            nullable=False,
            server_default="normal",
            comment="normal/L1_warning/L2_stampede(量化踩踏 · design_D §3.1)",
        ),
        sa.Column(
            "rescue_state",
            sa.Text,
            nullable=False,
            server_default="none",
            comment="none/rescue/strong_rescue(国家队护盘 A∧B / A∧B∧C · §3.2)",
        ),
        sa.Column("metrics", postgresql.JSONB, comment="判定输入指标快照(可回放)"),
        sa.Column("action_taken", sa.Text, comment="触发动作记录(推卡/专题入队/无)"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint("slot IN ('intraday_1433','verified_2005')", name="ck_fuse_slot"),
        sa.CheckConstraint(
            "stampede_state IN ('normal','L1_warning','L2_stampede')", name="ck_fuse_stampede"
        ),
        sa.CheckConstraint(
            "rescue_state IN ('none','rescue','strong_rescue')", name="ck_fuse_rescue"
        ),
        comment="DEC-171 批1 · 大盘保险丝(量化踩踏×国家队护盘 · 不自动砍仓人在环中)",
    )

    # 5 · 微盘代理集月快照(自建 · 免费可复算 · 包内标 proxy)
    op.create_table(
        "micro_proxy_snapshot",
        sa.Column("snapshot_date", sa.Date, primary_key=True, comment="每月首交易日"),
        sa.Column("code", sa.String(10), primary_key=True),
        sa.Column("circ_mv_yi", sa.Numeric(12, 2), comment="流通市值(亿)快照"),
        sa.Column("rank_n", sa.SmallInteger, comment="市值升序名次 1-400"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        comment="DEC-171 批1 · 微盘代理集(全市场流通市值最小 400 只 · 剔 ST/上市<60d)",
    )

    # 6 · 席位标签维表(persona 信号1 / lhb_seat_mix / block_buyer_type 读方 · 周会人工增补)
    op.create_table(
        "seat_tags",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "pattern", sa.Text, nullable=False, comment="营业部名匹配子串(job 层 ILIKE %pattern%)"
        ),
        sa.Column("tag", sa.Text, nullable=False, comment="quant/institution/hot_money/other"),
        sa.Column(
            "weight",
            sa.Numeric(3, 2),
            nullable=False,
            server_default="1.0",
            comment="标签权重(自营/量化混合席 0.5)",
        ),
        sa.Column("evidence", sa.Text, comment="收录依据"),
        sa.Column("added_by", sa.Text, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint(
            "tag IN ('quant','institution','hot_money','other')", name="ck_seat_tag"
        ),
        sa.UniqueConstraint("pattern", "tag", name="uq_seat_tags_pattern_tag"),
        comment="DEC-171 批1 · 席位标签维表(量化席位初版 6 条种子 · 周会规则审计段人工增补)",
    )
    # 种子:量化席位初版清单(design_D §2.4 推荐值 · PROPOSAL B级已授权 · 周会人工审定)
    seat_seed = sa.table(
        "seat_tags",
        sa.column("pattern", sa.Text),
        sa.column("tag", sa.Text),
        sa.column("weight", sa.Numeric),
        sa.column("evidence", sa.Text),
        sa.column("added_by", sa.Text),
    )
    op.bulk_insert(
        seat_seed,
        [
            {
                "pattern": "华鑫证券上海分公司",
                "tag": "quant",
                "weight": 1.0,
                "evidence": "design_D §2.4 · 量化 T0 通道公开共识",
                "added_by": "DEC-171_batch1_seed",
            },
            {
                "pattern": "华鑫证券总部",
                "tag": "quant",
                "weight": 1.0,
                "evidence": "design_D §2.4",
                "added_by": "DEC-171_batch1_seed",
            },
            {
                "pattern": "国泰君安证券总部",
                "tag": "quant",
                "weight": 1.0,
                "evidence": "design_D §2.4",
                "added_by": "DEC-171_batch1_seed",
            },
            {
                "pattern": "华泰证券总部",
                "tag": "quant",
                "weight": 1.0,
                "evidence": "design_D §2.4",
                "added_by": "DEC-171_batch1_seed",
            },
            {
                "pattern": "中国国际金融上海分公司",
                "tag": "quant",
                "weight": 1.0,
                "evidence": "design_D §N · traders 种子库 institution.py alias「中金上海=量化席位代表」实证复用",
                "added_by": "DEC-171_batch1_seed",
            },
            {
                "pattern": "中信证券总部",
                "tag": "quant",
                "weight": 0.5,
                "evidence": "design_D §2.4 · 自营/量化混合标 0.5 权",
                "added_by": "DEC-171_batch1_seed",
            },
        ],
    )

    # 7 · 竞价快照存档(09:26 archiver 只落库 · 批1 提前开跑攒真量比基线 · 批2 扳机/回放读方)
    op.create_table(
        "auction_snapshot_daily",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column("code", sa.String(10), primary_key=True),
        sa.Column("auction_price", sa.Numeric(12, 4), comment="竞价撮合价(=今开)"),
        sa.Column("auction_volume", sa.BigInteger, comment="竞价成交量(股)"),
        sa.Column("auction_amount", sa.Numeric(20, 2), comment="竞价成交额(元)"),
        sa.Column("cancel_rate", sa.Numeric(6, 4), comment="撤单率 0-1(iFinD 增强源 · 可空)"),
        sa.Column("prev_close", sa.Numeric(12, 4), comment="昨收(gap 与占板比计算锚)"),
        sa.Column("gap_pct", sa.Numeric(8, 4), comment="竞价高开 %(冗余存 · 回放直读)"),
        sa.Column("amt_ratio", sa.Numeric(10, 6), comment="竞价额/昨日全天成交额(冷启动量比口径)"),
        sa.Column("source", sa.Text, comment="tencent/akshare"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        comment="DEC-171 批1 · 竞价快照存档(design_C §2.1 · 不落库就永远无法回放调参)",
    )

    # 8 · 4 旗舰 ETF 日行情(preflight ETF 实测降级配套 · 消费方=persona nt 信号2 + fuse 护盘B)
    op.create_table(
        "etf_quote_daily",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column("code", sa.String(10), primary_key=True, comment="510300/510050/510500/159919"),
        sa.Column("close", sa.Numeric(12, 4)),
        sa.Column("pct_chg", sa.Numeric(8, 4)),
        sa.Column("vol_hand", sa.Numeric(20, 2), comment="成交量(手 · tushare fund_daily vol)"),
        sa.Column("amount_yuan", sa.Numeric(20, 2), comment="成交额(元 · tushare 千元×1000)"),
        sa.Column(
            "source_vendor",
            sa.Text,
            nullable=False,
            server_default="tushare_fund_daily",
            comment="同源纪律:分位只在同 vendor 序列内算",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        comment="DEC-171 批1 · 旗舰 ETF 日行情(份额/申赎四路实测不可得 · 降级成交额分位 · BATCH1-LOG)",
    )


def downgrade() -> None:
    op.drop_table("etf_quote_daily")
    op.drop_table("auction_snapshot_daily")
    op.drop_table("seat_tags")
    op.drop_table("micro_proxy_snapshot")
    op.drop_table("market_fuse_daily")
    op.drop_index("ix_chip_persona_code_date", table_name="chip_persona_daily")
    op.drop_table("chip_persona_daily")
    op.drop_table("evidence_pack_manifest")
    op.drop_index("ix_evidence_pack_code_date", table_name="evidence_pack_daily")
    op.drop_table("evidence_pack_daily")
