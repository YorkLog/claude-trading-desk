"""0305 · 三套分类对照表 `sector_taxonomy_map` + 板块吸筹日表 `sector_accumulation_daily`(DEC-287 §6.1 M-2 / M-3 · W1-F F.2 / F.3 · 纯 expand · 铁律 35)

## M-2 · `sector_taxonomy_map`(一行 = 一个同花顺板块 · 行锚 `anchor_code` = 881 / 884 行业 · 885 / 886 概念 · 当前状态表 · 按锚 upsert)

病:雷达(`sector_state_daily.sector_name` = 同花顺名)· 主线表(`cluster_key` = 同花顺概念码)· 方向图(`parallel_sectors[].sector` 人话名 + `concept_code`)
三处各叫各的,公募超配(申万一级)/ 通达信横截面又是另两套名字 ⇒ 同一个板块在证据包里以四个名字出现、互相对不上。
本表按**成员重叠**(锚板块成员落在对侧的比例 ≥ `sector_taxonomy.OVERLAP_MIN`)自动对一版:申万一级 / 二级(`sw_industry_member`)·
同花顺概念 ↔ 行业对照(`ths_concept_member`)· 通达信板块按**名字归一化**对(通达信无成员表 · `tdx_board_index`);方向图引用它的
`direction_key` / 人话名(`active_directions.parallel_sectors[].concept_code`)反查进 `direction_refs`,`display_name` = 人话名(方向图有且不冲突)否则同花顺名去尾缀。
`source='auto'` 行每日重算(17:20 `sector_taxonomy_map` · 板块目录 17:10 刷完之后);`source='ruled'` 行(研判场裁的)不被自动覆盖。
读方:证据包主线页「裁对照」块 + 板块吸筹页(F.3)的人话名列 + 公募超配(经 `sw_l1_code`)。写口 `src/db/sector_taxonomy.py`。

## M-3 · `sector_accumulation_daily`(一行 = 一个同花顺板块 × 一个交易日 · 按 `trade_date` 整日重写 · 幂等)

每个同花顺概念 / 行业一行:雷达四态 + 连续天数 · 成员 `accumulate_sig` 占比 · 主力净流入 vs 板块涨幅(当日 / 5 / 10 / 20 日 · 自己按
`snapshot_date` 累加 · 不信 vendor 的 3d/5d/10d 字段)· 成员融资余额变化 · 户数季变 · 名匹 ETF 规模变化 · 公募超配 · 大宗折溢价 · 热词 / 人气;
吸筹态判据与排序见 `src/fetch/sector_accumulation.py` 模块头(判据五件 · 回放 `docs/audits/evidence/2026-10-14-w1f/m3_replay.md`)。
写方 `src/fetch/sector_accumulation.py`(20:06 · 雷达 20:04 之后 · 证据包 20:08 之前);读方:证据包「板块吸筹页」· 作战台就绪包一段 ·
研判场结论首屏卡机械骨架 · 周日 ICR Phase 0(spec 句归总控)。

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ 两张页印「未建」不毁包、job 只 warning;迁移先跑而代码未上 ⇒ 表空。
两表都无 view 依赖(新表)。⚠️ 注释里只用「· 」/ 全角冒号(SQLAlchemy text() 把 ASCII 冒号当 bind 参数 · 0304 同款)。

Revision ID: 0305
Revises: 0304
Create Date: 2026-10-14
"""

from __future__ import annotations

from alembic import op

revision = "0305"
down_revision = "0304"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE sector_taxonomy_map (
            anchor_code       text PRIMARY KEY,
            anchor_kind       text NOT NULL,
            ths_name          text NOT NULL,
            display_name      text NOT NULL,
            direction_key     text,
            direction_refs    jsonb NOT NULL DEFAULT '[]'::jsonb,
            ths_concept_code  text,
            ths_concept_name  text,
            ths_industry_code text,
            ths_industry_name text,
            peer_overlap_pct  numeric,
            tdx_board_code    text,
            tdx_board_name    text,
            sw_l1_code        text,
            sw_l1_name        text,
            sw_l2_code        text,
            sw_l2_name        text,
            overlap_pct       numeric,
            n_members         integer,
            candidates        jsonb NOT NULL DEFAULT '[]'::jsonb,
            pending_reasons   jsonb NOT NULL DEFAULT '[]'::jsonb,
            status            text NOT NULL,
            source            text NOT NULL DEFAULT 'auto',
            ruled_at          timestamptz,
            ruled_by          text,
            ruled_note        text,
            computed_at       timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_sector_taxonomy_map_kind CHECK (anchor_kind IN ('industry', 'concept')),
            CONSTRAINT ck_sector_taxonomy_map_status CHECK (status IN ('matched', 'pending', 'ruled')),
            CONSTRAINT ck_sector_taxonomy_map_source CHECK (source IN ('auto', 'ruled'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_sector_taxonomy_map_status ON sector_taxonomy_map (status, anchor_kind)"
    )
    op.execute(
        "COMMENT ON TABLE sector_taxonomy_map IS 'DEC-287 M-2 · W1-F F.2 · 三套分类对照表 · 一行一个同花顺板块(881/884 行业 · 885/886 概念)· "
        "申万一级 / 二级与同花顺概念↔行业按成员重叠 ≥ OVERLAP_MIN 自动对 · 通达信按名字归一化对 · 方向图人话名反查进 direction_refs · "
        "写方 src/db/sector_taxonomy.py(17:20 auto 重算 · ruled 行不覆盖)· 读方 证据包主线页「裁对照」块 / 板块吸筹页 / 公募超配'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_taxonomy_map.display_name IS '三处印同一个名字的依据 · 方向图 parallel_sectors[].sector 人话名(有且各方向不冲突)否则同花顺名去「概念 / 指数」尾缀'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_taxonomy_map.overlap_pct IS '自动对照用的最佳申万二级重叠 · 锚板块成员落在该二级的比例(0~1)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_taxonomy_map.peer_overlap_pct IS '同花顺概念↔行业对照的重叠(0~1)· 概念锚对最佳 884/881 行业 · 行业锚对最佳 885/886 概念'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_taxonomy_map.candidates IS '候选 [{taxonomy, code, name, overlap_pct}] · 待裁清单与一对多印它(申万二级前 3 · 同花顺对侧前 3 · 方向图叫法冲突)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_taxonomy_map.status IS 'matched 申万二级对上 · pending 待裁(申万二级没一个 ≥ OVERLAP_MIN 或方向图叫法冲突)· ruled 研判场裁过'"
    )
    op.execute(
        """
        CREATE TABLE sector_accumulation_daily (
            trade_date            date NOT NULL,
            sector_code           text NOT NULL,
            sector_name           text NOT NULL,
            sector_type           text NOT NULL,
            display_name          text,
            radar_state           text,
            radar_streak          integer,
            n_members             integer,
            n_game_covered        integer,
            acc_true              integer,
            acc_false             integer,
            acc_unknown           integer,
            acc_true_pct          numeric,
            flow_d0_yi            numeric,
            flow_5d_yi            numeric,
            flow_10d_yi           numeric,
            flow_20d_yi           numeric,
            flow_days             integer,
            chg_d0_pct            numeric,
            chg_5d_pct            numeric,
            chg_10d_pct           numeric,
            chg_20d_pct           numeric,
            flow_20d_pctl         numeric,
            chg_20d_pctl          numeric,
            margin_d0_chg_yi      numeric,
            margin_5d_chg_yi      numeric,
            margin_10d_chg_yi     numeric,
            margin_20d_chg_yi     numeric,
            margin_asof           date,
            holders_chg_pct_med   numeric,
            holders_n             integer,
            etf_n                 integer,
            etf_scale_5d_pct      numeric,
            etf_scale_10d_pct     numeric,
            etf_scale_20d_pct     numeric,
            fund_overweight_x     numeric,
            fund_quarter          text,
            block_n_20d           integer,
            block_premium_avg_20d numeric,
            hot_keyword_hot       numeric,
            hot_rank_top100_n     integer,
            accumulate_state      text NOT NULL,
            accumulate_basis      jsonb NOT NULL DEFAULT '[]'::jsonb,
            score                 numeric,
            rank                  integer,
            computed_at           timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, sector_code),
            CONSTRAINT ck_sector_accumulation_type CHECK (sector_type IN ('industry', 'concept')),
            CONSTRAINT ck_sector_accumulation_state CHECK (accumulate_state IN ('accumulate', 'none', 'unknown'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_sector_accumulation_daily_rank ON sector_accumulation_daily (trade_date, rank)"
    )
    op.execute(
        "COMMENT ON TABLE sector_accumulation_daily IS 'DEC-287 M-3 · W1-F F.3 · 板块吸筹日表 · 一行一个同花顺板块 × 交易日 · 按 trade_date 整日重写 · "
        "雷达四态 / 吸筹签名占比 / 主力净流入 vs 涨幅(当日 · 5 · 10 · 20 日 自算)/ 融资 / 户数 / ETF / 公募 / 大宗 / 热词 / 人气 · "
        "吸筹态与排序判据见 src/fetch/sector_accumulation.py 模块头 · 写方同模块 20:06 · 读方 证据包板块吸筹页 / 就绪包 / 首屏卡 / ICR Phase 0'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.accumulate_state IS 'accumulate 吸筹态(钱进价不动且雷达不在 ignite/outflow · 判据 ACC_*)· none 不是 · unknown 读数窗覆盖不足(flow_days < ACC_MIN_FLOW_DAYS)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.score IS '「安静但有钱进」分 = 20 日净流入横截面分位 − 20 日涨幅横截面分位(同类板块内)· 排序只决定呈现顺序'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.rank IS '页上名次 · RANK_BY_SCORE 为真按 score 降序 · 否则按名称(回放过不了基率 ⇒ 只印不排)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.flow_20d_yi IS '20 个快照日主力净流入之和(亿元 · concept_flow_history / industry_flow_history period=day 自己累加)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.chg_20d_pct IS '20 个快照日 avg_change_pct 逐日复利的板块涨幅(%)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.margin_20d_chg_yi IS '成员融资余额(rzye)之和 20 个交易日变化(亿元 · margin_detail_daily T-1 · margin_asof 标数据日)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.holders_chg_pct_med IS '成员股东户数最近两档变化的中位(% · reading_calibers.holders_trend 口径 · holders_n = 有读数的成员数)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.etf_scale_20d_pct IS '名字匹配到的 ETF(etf_fund_daily.fund_name 含板块名)规模之和 20 日变化(% · etf_n = 匹配只数)'"
    )
    op.execute(
        "COMMENT ON COLUMN sector_accumulation_daily.fund_overweight_x IS '公募超配倍数(fund_sector_allocation_quarterly scope=full 最新季 · 经对照表 sw_l1_code)'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sector_accumulation_daily")
    op.execute("DROP TABLE IF EXISTS sector_taxonomy_map")
