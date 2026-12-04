"""0340 · expand:数据底座三张事实表 + 事件日历机器行 + 一致预期相对年列(重大修复 W1a · W0-SPEC §1.10 ~ §1.12 · 2026-11-23)

## 病(`docs/audits/major-fix/inventory/B2-data-foundation.md` §6 ~ §10 · 现查 @2026-11-22)

- 「之后涨了多少」16 处各算各的(基价 7 种 · 复权 4 种 · 停牌顺延与否各异)⇒ 没有一张表给出唯一口径(§6);
- 硬事实靠对公告标题与散文做关键词匹配,词表三份(§7);没有「这只票有哪些发生了的事」的表;
- 没有任何一张表记「哪个作业几点跑完、写了几行、覆盖哪一天」⇒「没跑」与「跑了零发现」分不开(§9);
- `event_calendar` 21 行全是研判场写的,写方集合里没有机器取值(§8);
- 年份进了列名(`consensus_history.year_2026/2027/2028` · `stocks.consensus_eps_2026/2027`)⇒ 2027 年起读到的是旧年份(§10)。

## 改什么

| 对象 | 改动 |
|---|---|
| `job_run_receipts`(新) | 作业回执:每个调度作业结束写一行(起止 · 状态 ok / soft_fail / fail / skipped · 行数 · 覆盖日 · 降级 · 来源 · 明细)· 写方 `src/scheduler/registry.py` 装饰器 + `src/db/job_receipts.py` 助手 |
| `forward_returns_daily`(新) | 前向收益:一票一日一行 · 复权只用 `adj_factor` 比值 · 第 N 日按交易日历 · 写方 `src/fetch/forward_returns_job.py`(构建 `src/db/forward_returns.py`) |
| `hard_facts`(新) | 硬事实:一行一件发生了的事(17 类闭集 · 14 类 + 补 1 的减值 / 诉讼仲裁 / 冻结)· 原料只用库里现成的表 · 写方 `src/fetch/hard_facts_job.py`(构建 `src/db/hard_facts.py`) |
| `event_calendar` | kind 加 `derivatives_expiry`(股指期货 / 期权交割日)· `ipo_subscription`(新股申购日)两个**机器专用**值;strength 只许机器写方(`recorded_by='machine_calendar'`)为空(机器不判强度);表注释改写 |
| `consensus_history` | 加相对年列 `base_year` · `eps_fy1/fy2/fy3` · `min_eps_fy1` · `max_eps_fy1`(fy1 = base_year 年度 · 与 `src/db/consensus_forward.py` 的 fy1 同义);旧年份列留着不删、写方双写 |
| `stocks` | 加 `consensus_base_year` · `consensus_eps_fy1/fy2/fy3`;旧 `consensus_eps_2026/2027` 留着不删 |

存量回填(同迁移 · 只改新列):`consensus_history` 与 `stocks` 的旧年份列按「列名年份 = 2026 起」原样搬进相对年列(base_year = 2026)——
那些行写的本来就是 2026 / 2027 / 2028 三个年度,搬过来不改任何读数。

铁律 33:`consensus_history` · `stocks` · `event_calendar` 三张加列 / 改约束的表现查 `pg_depend` 无任何 view 引用(@2026-11-23 测试库)⇒ 配套 refresh 0 个 view。
铁律 35:expand-only(只加表、加列、放宽约束,不删列、不删值);downgrade 逆序删新表新列、把机器行删掉再收回约束(机器行可由 `event_calendar_machine` 重生)。
🔴 部署顺序:迁移先于新代码生效(新代码写新列 / 新 kind · 约束没放宽 ⇒ 写不进)。

Revision ID: 0340
Revises: 0339
Create Date: 2026-11-23
"""

from __future__ import annotations

from alembic import op

revision = "0340"
down_revision = "0339"
branch_labels = None
depends_on = None

#: 作业回执状态闭集(与 `src/db/job_receipts.STATUSES` 同一份 · 测试钉相等)
_RECEIPT_STATUSES = ("ok", "soft_fail", "fail", "skipped")
#: 硬事实类闭集(W0-SPEC §1.10 · 与 `src/db/hard_facts.FACT_KINDS` 同一份 · 测试钉相等)
_FACT_KINDS = (
    "regulatory_letter",
    "investigation",
    "reduction_plan",
    "unlock",
    "earnings_date",
    "exchange_alert",
    "audit_opinion",
    "pledge_high",
    "st_risk",
    "suspension",
    "restructuring",
    "major_contract",
    "earnings_preannounce",
    "control_transfer",
    # W1a 补 1(2026-11-23 · 主会话拍板):全史命中清单里闭集外的高频三类 · 都是负面
    "impairment",
    "litigation",
    "asset_freeze",
)
_POLARITIES = ("negative", "positive", "neutral")
#: 0330 建表时的 kind 八值(LLM 写方)+ 本迁移加的两个机器专用值(与 `src/db/event_calendar.KINDS + MACHINE_KINDS` 同一份)
_EC_KINDS_0330 = (
    "meeting",
    "data_release",
    "policy_window",
    "industry_event",
    "earnings_season",
    "index_rebalance",
    "overseas",
    "news",
)
_EC_MACHINE_KINDS = ("derivatives_expiry", "ipo_subscription")
_EC_MACHINE_WRITER = "machine_calendar"


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _comment(table: str, col: str | None, text: str) -> None:
    target = f"{table}.{col}" if col else table
    kind = "COLUMN" if col else "TABLE"
    # 半角冒号后接字会被 SQLAlchemy text() 当绑定参数(「§1.12):调度…」⇒ 要 `:调度…` 的值)⇒ 转义
    safe = text.replace(":", "\\:")
    op.execute(f"COMMENT ON {kind} {target} IS '{safe}'")


def upgrade() -> None:
    # ── §1.12 · 作业回执 ─────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS job_run_receipts (
            id            BIGSERIAL PRIMARY KEY,
            job_id        TEXT NOT NULL,
            started_at    TIMESTAMPTZ NOT NULL,
            ended_at      TIMESTAMPTZ NOT NULL,
            status        TEXT NOT NULL CHECK (status IN ({_in(_RECEIPT_STATUSES)})),
            rows_written  INTEGER CHECK (rows_written IS NULL OR rows_written >= 0),
            covers_date   DATE,
            degraded      BOOLEAN,
            source        TEXT,
            detail        JSONB NOT NULL DEFAULT '{{}}'::jsonb
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_job_run_receipts_job_ended ON job_run_receipts (job_id, ended_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_job_run_receipts_covers ON job_run_receipts (covers_date)"
    )
    _comment(
        "job_run_receipts",
        None,
        "作业回执(W1a · W0-SPEC §1.12):调度作业每跑一次写一行(起止与状态)· 写方 src/scheduler/registry.py 装饰器 + "
        "src/db/job_receipts.note_receipt(作业自己补行数 / 覆盖日 / 降级)· 写回执失败不连累作业 · 读方 latest_receipt"
        "(读数格陈旧判定 · 对象卡 inputs · 18:20 运维日报「没跑」与「跑了零发现」)",
    )
    for col, text in (
        ("id", "行号"),
        ("job_id", "作业 id = @scheduled_job 的 operation"),
        ("started_at", "开始时刻(带时区 · 被跳过的那一拍 = 判跳过的时刻)"),
        ("ended_at", "结束时刻(带时区 · 被跳过的那一拍 = started_at)"),
        (
            "status",
            "ok 正常结束 · soft_fail 返回值带显式错误标记(registry._detect_soft_fail 同一判据)· fail 抛异常 · "
            "skipped 没跑(非交易日 / 休市段停机窗 · 原因在 detail.skip_reason)",
        ),
        (
            "rows_written",
            "这一跑写了几行(作业经 note_receipt 自报 · NULL = 作业没报,不是 0 行)",
        ),
        ("covers_date", "这一跑覆盖的数据日(作业自报 · NULL = 没报)"),
        ("degraded", "这一跑走了降级路径(作业自报 · NULL = 没报)"),
        ("source", "这一跑的数据来源(作业自报 · 例 ifind / tushare / 应急口名)"),
        (
            "detail",
            "明细:took_ms · soft_fail_reason · error · skip_reason · 作业经 note_receipt 补的其它键",
        ),
    ):
        _comment("job_run_receipts", col, text)

    # ── §1.11 · 前向收益 ─────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS forward_returns_daily (
            trade_date        DATE NOT NULL,
            code              TEXT NOT NULL,
            ret_c0_o1         NUMERIC,
            ret_c0_c1         NUMERIC,
            ret_c0_c3         NUMERIC,
            ret_c0_c5         NUMERIC,
            ret_o1_c1         NUMERIC,
            ret_o1_c3         NUMERIC,
            ret_o1_c5         NUMERIC,
            c0_sealed         BOOLEAN,
            o1_buyable        BOOLEAN,
            o1_unbuyable_why  TEXT,
            next_trade_date   DATE,
            gaps              JSONB NOT NULL DEFAULT '{}'::jsonb,
            built_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, code),
            CONSTRAINT ck_frd_unbuyable_why CHECK (
                o1_unbuyable_why IS NULL OR o1_unbuyable_why IN ('one_word_limit_up', 'suspended')
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_forward_returns_daily_code ON forward_returns_daily (code, trade_date DESC)"
    )
    _comment(
        "forward_returns_daily",
        None,
        "前向收益(W1a · W0-SPEC §1.11):一票一日一行 · 收益一律小数(0.05 = 涨 5 个百分点)· 复权只用 daily_quotes.adj_factor 比值 · "
        "第 N 日按交易日历数(停牌那天那一格空并记进 gaps · 不顺延)· 写方 src/fetch/forward_returns_job.py 交易日 20:35"
        "(当日 + 补近 10 个交易日因未到日子空着的格)· 盘中某价起算走助手 src/db/forward_returns.forward_from_price",
    )
    for col, text in (
        ("trade_date", "D = 基准日(当日收盘那一天)"),
        ("code", "6 位代码"),
        ("ret_c0_o1", "D 收盘 → D+1 开盘(复权比值 · 小数)"),
        ("ret_c0_c1", "D 收盘 → D+1 收盘(复权比值 · 小数)"),
        ("ret_c0_c3", "D 收盘 → D+3 收盘(第 3 个交易日 · 复权比值 · 小数)"),
        ("ret_c0_c5", "D 收盘 → D+5 收盘(第 5 个交易日 · 复权比值 · 小数)"),
        (
            "ret_o1_c1",
            "D+1 开盘 → D+1 收盘(小数 · 次日开盘一字涨停照算数 · 买不买得到看 o1_buyable)",
        ),
        ("ret_o1_c3", "D+1 开盘 → D+3 收盘(复权比值 · 小数)"),
        ("ret_o1_c5", "D+1 开盘 → D+5 收盘(复权比值 · 小数)"),
        (
            "c0_sealed",
            "D 收盘封死涨停(收盘价 ≥ stk_limit_daily.up_limit · 收盘价买不到)· NULL = 当日涨停价缺",
        ),
        (
            "o1_buyable",
            "D+1 开盘买得到:不是一字涨停(开 = 高 = 低 且 ≥ 涨停价)也没停牌 · NULL = D+1 还没到",
        ),
        ("o1_unbuyable_why", "o1_buyable=false 的原因:one_word_limit_up 一字涨停 · suspended 停牌"),
        ("next_trade_date", "D+1(交易日历的下一个交易日)"),
        (
            "gaps",
            "空格说明 {列名: suspended 那天停牌 | not_yet 还没到日子 | no_limit_price 涨停价缺}· 空对象 = 全部算出",
        ),
        ("built_at", "这一行最近一次构建时刻"),
    ):
        _comment("forward_returns_daily", col, text)

    # ── §1.10 · 硬事实 ───────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS hard_facts (
            id            BIGSERIAL PRIMARY KEY,
            code          TEXT NOT NULL,
            fact_kind     TEXT NOT NULL CHECK (fact_kind IN ({_in(_FACT_KINDS)})),
            polarity      TEXT NOT NULL CHECK (polarity IN ({_in(_POLARITIES)})),
            event_date    DATE NOT NULL,
            announced_at  TIMESTAMPTZ,
            title         TEXT NOT NULL,
            excerpt       TEXT,
            source        TEXT NOT NULL,
            source_ref    TEXT NOT NULL,
            valid_until   DATE,
            detected_by   TEXT NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_hard_facts UNIQUE (code, fact_kind, event_date, source_ref)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_hard_facts_code_date ON hard_facts (code, event_date DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_hard_facts_kind_date ON hard_facts (fact_kind, event_date DESC)"
    )
    _comment(
        "hard_facts",
        None,
        "硬事实(W1a · W0-SPEC §1.10):一行一件发生了的事 · 17 类闭集(14 类 + 补 1 的减值 / 诉讼仲裁 / 冻结) · 原料只用库里现成的表(公告标题 · 交易所异动 · 解禁 · "
        "披露日 · 质押 · 控股权转让 · 审计意见)· 公告标题词表唯一真相 src/core/veto_class.hard_fact_title_terms · "
        "写方 src/fetch/hard_facts_job.py 每晚 23:05 与次晨 07:10 · 读方 票卡 · 首封硬催化核 first_seal.hard_fact_id · 写口硬事实门 · 红旗公告腿",
    )
    for col, text in (
        ("id", "行号(买入写口 first_seal.hard_fact_id 引它)"),
        ("code", "6 位代码"),
        (
            "fact_kind",
            "regulatory_letter 监管函问询函关注函与监管措施 · investigation 立案 · reduction_plan 减持计划 · unlock 解禁 · "
            "earnings_date 财报披露日 · exchange_alert 交易所异动 · audit_opinion 非标审计意见 · pledge_high 高比例质押 · "
            "st_risk ST 与退市风险 · suspension 停牌 · restructuring 重组收购 · major_contract 重大合同订单 · "
            "earnings_preannounce 业绩预告快报 · control_transfer 控股权转让 · impairment 减值 · litigation 诉讼与仲裁 · "
            "asset_freeze 资产 / 股份冻结",
        ),
        (
            "polarity",
            "negative 利空 · positive 利好(restructuring / major_contract / earnings_preannounce / control_transfer 的正面行 = 硬催化)· neutral 中性",
        ),
        (
            "event_date",
            "这件事公开的那一天(公告日 / 数据日);解禁排的那一天在 valid_until;earnings_date 源里没有公告日 ⇒ = 预约披露日",
        ),
        ("announced_at", "公开时刻(公告发布时刻 · 无时刻的源取入库时刻 · NULL = 源里没有)"),
        ("title", "一句话:原公告标题(去掉简称前缀)或机器拼的事实句"),
        ("excerpt", "要点(数字 · 口径 · 缺的格写 not_collected)"),
        ("source", "来源表名"),
        ("source_ref", "来源表里那一行的键(无单列主键的表 = 主键各列以竖线拼)"),
        (
            "valid_until",
            "有效到哪天:unlock = 解禁日 · earnings_date = 预约 / 实际披露日 · exchange_alert = 监控期末 · 其余 NULL = 源里没有终点",
        ),
        ("detected_by", "哪条识别规则(hard_facts.RULES 的规则名或 表名:判据)"),
        ("created_at", "首次入表时刻"),
    ):
        _comment("hard_facts", col, text)

    # ── 事件日历机器行 ────────────────────────────────────────────────────
    op.execute("ALTER TABLE event_calendar DROP CONSTRAINT IF EXISTS event_calendar_kind_check")
    op.execute(
        "ALTER TABLE event_calendar ADD CONSTRAINT event_calendar_kind_check "
        f"CHECK (kind IN ({_in(_EC_KINDS_0330 + _EC_MACHINE_KINDS)}))"
    )
    op.execute("ALTER TABLE event_calendar ALTER COLUMN strength DROP NOT NULL")
    op.execute("ALTER TABLE event_calendar DROP CONSTRAINT IF EXISTS event_calendar_strength_check")
    op.execute(
        "ALTER TABLE event_calendar ADD CONSTRAINT event_calendar_strength_check CHECK ("
        # 🔴 NULL 进 IN 得 NULL、CHECK 把 NULL 当过 ⇒ 研判场行要显式写 IS NOT NULL(测试钉 · 造研判场空强度行必拒)
        "(strength IS NOT NULL AND strength IN ('strong', 'mid', 'weak')) "
        f"OR (strength IS NULL AND recorded_by = '{_EC_MACHINE_WRITER}'))"
    )
    _comment(
        "event_calendar",
        None,
        "已知未来事件 + 当晚新增重大消息分级(整链 1.7 · DEC-331)· source 必填 · 写方两类:研判场等 LLM 写方经 MCP record_event_calendar"
        "(strength 必填 · 研判场判断);机器写方 recorded_by=machine_calendar(src/fetch/event_calendar_machine.py · 交割日 · 新股申购 · "
        "财报披露计数 · 指数调样按规则推算 · strength 为空 = 机器不判强度 · 不覆盖 LLM 写的同键行)· 读方 query_event_calendar / 证据包「未来 1~5 日」",
    )
    _comment(
        "event_calendar",
        "kind",
        "meeting / data_release / policy_window / industry_event / earnings_season / index_rebalance / overseas / news(LLM 与机器共用)"
        " · derivatives_expiry 股指期货与期权交割日 · ipo_subscription 新股申购日(这两个只由机器写 · 迁移 0340)",
    )
    _comment(
        "event_calendar",
        "strength",
        "strong / mid / weak = 研判场判断(不加权);NULL 只许 recorded_by=machine_calendar(机器行不判强度 · 迁移 0340)",
    )

    # ── 一致预期相对年列 ──────────────────────────────────────────────────
    for col, typ in (
        ("base_year", "SMALLINT"),
        ("eps_fy1", "NUMERIC"),
        ("eps_fy2", "NUMERIC"),
        ("eps_fy3", "NUMERIC"),
        ("min_eps_fy1", "NUMERIC"),
        ("max_eps_fy1", "NUMERIC"),
    ):
        op.execute(f"ALTER TABLE consensus_history ADD COLUMN IF NOT EXISTS {col} {typ}")
    for col, text in (
        (
            "base_year",
            "相对年列的基年:eps_fy1 = 这一年度的一致预期(写方 = 快照日所在年 · 迁移 0340 前的存量行回填为 2026)",
        ),
        ("eps_fy1", "基年(当年)预测每股收益平均值(元)· 与旧列 year_<基年> 同值"),
        ("eps_fy2", "基年 +1(次年)预测每股收益平均值(元)"),
        ("eps_fy3", "基年 +2(再次年)预测每股收益平均值(元)"),
        ("min_eps_fy1", "基年预测每股收益最小值(元)"),
        ("max_eps_fy1", "基年预测每股收益最大值(元)"),
    ):
        _comment("consensus_history", col, text)
    op.execute(
        "UPDATE consensus_history SET base_year = 2026, eps_fy1 = year_2026, eps_fy2 = year_2027, "
        "eps_fy3 = year_2028, min_eps_fy1 = min_eps_2026, max_eps_fy1 = max_eps_2026 "
        "WHERE base_year IS NULL"
    )
    for col, typ in (
        ("consensus_base_year", "SMALLINT"),
        ("consensus_eps_fy1", "NUMERIC"),
        ("consensus_eps_fy2", "NUMERIC"),
        ("consensus_eps_fy3", "NUMERIC"),
    ):
        op.execute(f"ALTER TABLE stocks ADD COLUMN IF NOT EXISTS {col} {typ}")
    for col, text in (
        (
            "consensus_base_year",
            "相对年列的基年(consensus_eps_fy1 = 这一年度 · 写方 update_consensus_tracking 按当前年推 · 迁移 0340 存量回填 2026)",
        ),
        ("consensus_eps_fy1", "基年(当年)一致预期每股收益(元)· 同花顺聚合口 · 不参与 forward_pe"),
        ("consensus_eps_fy2", "基年 +1(次年)一致预期每股收益(元)· 同花顺聚合口"),
        ("consensus_eps_fy3", "基年 +2(再次年)一致预期每股收益(元)· 同花顺聚合口"),
    ):
        _comment("stocks", col, text)
    op.execute(
        "UPDATE stocks SET consensus_base_year = 2026, consensus_eps_fy1 = consensus_eps_2026, "
        "consensus_eps_fy2 = consensus_eps_2027 "
        "WHERE consensus_base_year IS NULL AND (consensus_eps_2026 IS NOT NULL OR consensus_eps_2027 IS NOT NULL)"
    )


def downgrade() -> None:
    for col in (
        "consensus_eps_fy3",
        "consensus_eps_fy2",
        "consensus_eps_fy1",
        "consensus_base_year",
    ):
        op.execute(f"ALTER TABLE stocks DROP COLUMN IF EXISTS {col}")
    for col in ("max_eps_fy1", "min_eps_fy1", "eps_fy3", "eps_fy2", "eps_fy1", "base_year"):
        op.execute(f"ALTER TABLE consensus_history DROP COLUMN IF EXISTS {col}")
    # 机器行可由 event_calendar_machine 重生 ⇒ 收回约束前删掉(否则旧约束加不上)
    op.execute(f"DELETE FROM event_calendar WHERE recorded_by = '{_EC_MACHINE_WRITER}'")
    op.execute("ALTER TABLE event_calendar DROP CONSTRAINT IF EXISTS event_calendar_strength_check")
    op.execute(
        "ALTER TABLE event_calendar ADD CONSTRAINT event_calendar_strength_check "
        "CHECK (strength IN ('strong', 'mid', 'weak'))"
    )
    op.execute("ALTER TABLE event_calendar ALTER COLUMN strength SET NOT NULL")
    op.execute("ALTER TABLE event_calendar DROP CONSTRAINT IF EXISTS event_calendar_kind_check")
    op.execute(
        "ALTER TABLE event_calendar ADD CONSTRAINT event_calendar_kind_check "
        f"CHECK (kind IN ({_in(_EC_KINDS_0330)}))"
    )
    op.execute("DROP TABLE IF EXISTS hard_facts")
    op.execute("DROP TABLE IF EXISTS forward_returns_daily")
    op.execute("DROP TABLE IF EXISTS job_run_receipts")
