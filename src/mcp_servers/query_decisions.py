"""query-decisions-mcp · DEC-067 Phase 1.3 决策档案读取 MCP Server(2026-05-11 ship)

钦定真核(防回归铁律 11):
- DEC-067 钦定 Phase N 真治本(audit 漏洞 #1 · LLM 测试 XXXXXX stress-test 真证)
- master_plan_v2.md 第 16.1 节 钦定 stdio MCP(系统侧 · 跟既有 14 同款)
- master_plan_v2.md 第 18.2.2 节 钦定 D8.4 历史决策档案对照(各 cluster 的历史对照步真用)
- decisions 表 schema:0001_initial_schema(基础)+ 0006(reasons/lineage)+ 0010(source/domain/cowork_output_link)+ 0011(stock_code nullable for futures)
- view_stocks_decisions / view_futures_decisions / view_lh_decisions(0010 ship 真权威 view)

真核功能:
- query_decisions(stock_code/symbol/domain/action_type/days_back/min_confidence/limit) → list[dict]
  · 单股查询(DN 单股历史对照):stock_code='XXXXXX' + days_back=90
  · 跨域查询(skill-47 月度审计真用):domain='stocks' + days_back=30 + min_confidence=8
  · 期货代码查询:domain='commodity_futures' + symbol='LH2511'
- query_decision_aggregates(domain/days_back) → dict
  · 决策类型分布(buy/sell/hold/reduce_30/reduce_50/clear)
  · 平均 confidence + 中位 confidence
  · 真用:skill-50 alpha 归因 + skill-47 月度审计

跟既有 11 MCP server 同款风格:
- src.mcp_shared.make_mcp_server / wrap_data_source_error
- @server.tool 注册业务 + health_ping
- src.core.exceptions.MCPServerError 错误标准化
- src.core.secrets.get_secret 读 pg_password(env.py 同款)

错误处理(DEC-008):
- pydantic ValidationError → MCPServerError("validation_error" component)
- psycopg Error → MCPServerError("pg_query_error" component)
- 跨域 enum 违反 → MCPServerError("domain_invalid" component)
"""

from __future__ import annotations

import decimal as _decimal
import os
import statistics
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

import psycopg
from mcp.server.fastmcp import FastMCP
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from src.analytics.winrate_verdict import derive_edge_verdicts
from src.core.exceptions import MCPServerError, SecretMissingError
from src.core.logging import get_logger
from src.core.sample_size import SMALL_SAMPLE_N_EFF
from src.core.secrets import get_secret
from src.core.time_utils import today_cn
from src.db.action_semantics import SELL_SIDE_ACTION_SET
from src.db.decision_winrate_strata import ERA_BOUNDARY_COURT_DAY
from src.db.decisions import (
    ACTOR_ATTRIBUTION_NOTE,
    HUMAN_ACTOR_SOURCES,
    SYSTEM_ACTOR_SOURCES,
    actor_sql,
)
from src.funnel import SIGMA_THRESHOLD, UNANIMITY_THRESHOLD
from src.mcp_servers._code_param import OptCode
from src.mcp_shared import annotate_window, make_mcp_server
from src.mcp_shared.output_budget import OUTPUT_CHAR_BUDGET

logger = get_logger("mcp")


# ────────────────────────────────────────────────────────────
# 1 · enum 钦定(对齐 record_decision MCP)
# ────────────────────────────────────────────────────────────

DomainLiteral = Literal["stocks", "commodity_futures", "lh_pig"]

PgActionLiteral = Literal[
    "buy",
    "sell",
    "reduce_30",
    "reduce_50",
    "residual",
    "clear",
    "hold",
    "switch",
    # DEC-078(0023 · 历史欠账补登 2026-06-12)· 融券/幽灵清理
    "short_sell",
    "cover_short",
    "phantom_purge",
    # DEC-128 N4(0074 · 2026-06-12)· 条件买独立落库(不再折叠 buy · filter 可单查条件买建议)
    "conditional_buy",
    # 2026-07-23 拍板② 案A(0101)· verdict 观察/拒绝真枚举(不再折叠 hold · filter 可单查)
    "observe",
    "reject",
]

# domain → view 真核映射(0010 ship 真权威)
_DOMAIN_TO_VIEW: dict[str, str] = {
    "stocks": "view_stocks_decisions",
    "commodity_futures": "view_futures_decisions",
    "lh_pig": "view_lh_decisions",
}


# ────────────────────────────────────────────────────────────
# 2 · pydantic QueryInput(reasonable defaults · LLM 友好)
# ────────────────────────────────────────────────────────────


#: 决策类 filter 值域(与 `record_decision.DecisionClassLiteral` 同源 · forecast = 裁决庭猜测行 2026-09-07)
DecisionClassFilterLiteral = Literal[
    "candidate_verdict", "portfolio_action", "execution", "forecast"
]


class QueryInput(BaseModel):
    """query_decisions 真核输入校验.

    所有字段都可选 · 至少给 1 个真核 filter(stock_code OR symbol OR domain)。
    """

    model_config = ConfigDict(extra="forbid")

    stock_code: str | None = Field(
        None,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        description="股票代码 6 位纯数字(如 600519)· stocks domain 真核 filter",
    )
    symbol: str | None = Field(
        None,
        min_length=2,
        max_length=20,
        description="期货代码(如 LH2511 / IF2509 / cu2509)· commodity_futures/lh_pig domain 真核 filter",
    )
    domain: DomainLiteral | None = Field(
        None,
        description="跨域 filter · stocks/commodity_futures/lh_pig",
    )
    action_type: PgActionLiteral | None = Field(
        None,
        description=(
            "决策类型 filter · PG action_type_enum 12 值(buy/sell/reduce_30/reduce_50/clear/"
            "hold/switch/residual/short_sell/cover_short/phantom_purge/"
            "conditional_buy[DEC-128 N4 · 条件买独立])"
        ),
    )
    # DEC-128 NEW(2026-06-12)· 三轨道 filter(alembic 0074 列)
    holding_horizon: Literal["core", "swing", "t1"] | None = Field(
        None,
        description=(
            "历史标签 filter(DEC-128 三轨 core/swing/t1 · 已随 DEC-218 D5 退役 · 新行 NULL)· "
            "None 不过滤 · 只用于过滤旧行"
        ),
    )
    # pending_work #432 + forecast(2026-09-07)· 按类过滤(周会「猜测行记分卡」读 forecast · 按段读裁决类)
    decision_class: DecisionClassFilterLiteral | None = Field(
        None,
        description=(
            "决策类 filter · candidate_verdict / portfolio_action / execution / forecast"
            "(裁决庭猜测行 · 2026-09-07)· None 不过滤"
        ),
    )
    # 批0 0.1 NEW(2026-08-09)· 决策主体 filter(派生自 source · 白名单见 src/db/decisions.py)
    actor: Literal["system", "owner", "unknown"] | None = Field(
        None,
        description=(
            "决策主体 filter · **评估系统表现时必传 'system'** —— 本表混装两类主体:"
            "'system'(source=scheduled_task · 系统的建议)/ 'owner'(user_dialogue / live_trading / "
            "project_dialogue / artifact_recorder · **用户本人的操作,不算系统的判断**)/ "
            "'unknown'(出现了未登记的 source · 如实报不猜)· None 不过滤但每行仍带 actor 列"
        ),
    )
    days_back: int = Field(
        90,
        ge=1,
        le=730,
        description="回溯天数 · 默认 90 天 · 最大 730(2 年)",
    )
    # DEC-252(2026-09-27)· 产业方向 filter(decisions.direction_key · 09-22 研判场传了没有这个参数只能逐码查)
    direction_key: str | None = Field(
        None,
        min_length=2,
        max_length=80,
        description="产业方向 filter(decisions.direction_key · 如 'ai_compute_chain')· None 不过滤",
    )
    # 🔴 DEC-243 D1(2026-09-25)· 庭前机械预裁行(source='mechanical' · task_id='court_prerank' · 每夜 100~200 行 observe)
    #   不是判断,默认**排除**;要读它显式传 True 或 task_id='court_prerank'(周会 / 庭核裁完率走 `court_face_check`)
    include_mechanical: bool = Field(
        False,
        description=(
            "DEC-243 · False(默认)排除庭前机械预裁行(source='mechanical' · task_id='court_prerank' · "
            "它们是名单不是判断,每夜 100~200 行 observe);True 或 task_id='court_prerank' 才返它们"
        ),
    )
    # 🔴 `#878`(2026-10-12 · 周会 2026-10-11 S2b):留席行在一夜一两百行预裁里只占个位数,
    #   `task_id='court_prerank'` 全量读被字符预算截断后留席行几乎读不到 ⇒ 读口层按 update_log 过滤
    # ⚠️ `default=` 关键字写法:mypy 的 dataclass_transform 只认关键字默认值(位置参数默认会被当成必填 ·
    #    backtest_aggregator 构造 QueryInput 时就不必补传这两个新参数)
    seat_only: bool = Field(
        default=False,
        description=(
            "DEC-270 ④ · True 只返**主线龙头留席行**(预裁行 `update_log.dec243_prerank.seat` 非空 · "
            "隐含 task_id='court_prerank' 且放行机械行);每行带 `prerank`(seat 依据 / promoted / 自然名次 / 名次)"
        ),
    )
    displaced_only: bool = Field(
        default=False,
        description=(
            "DEC-270 ④ · True 只返**被留席顶出 top-N 的自然名次行**(自然名次 ≤ top_n ∧ 未进 top-N ∧ 无红旗否决)· "
            "与 seat_only 互斥 · 周会把它与留席行的 t5 并排念"
        ),
    )
    min_confidence: int | None = Field(
        None,
        ge=1,
        le=10,
        description="最低 confidence filter(1-10)· None 不过滤",
    )
    limit: int = Field(
        20,
        ge=1,
        le=200,
        description="返回条数 · 默认 20 · 最大 200(防 token 爆炸)",
    )
    # DEC-154 NEW(2026-06-25 ·用户拍板)· 有界扫描精瘦投影开关
    include_full_reasoning: bool = Field(
        False,
        description=(
            "DEC-154 · False(默认)精瘦:砍 reasons/source_chain/target_prices/catalysts 大 JSONB + "
            "falsification,thesis_statement 截 120 字 · 只返标量决策锚(action/confidence/收益/轨道/仓位列)· "
            "True 返完整 reasoning · 单条全文走 get_decision(decision_id)。"
        ),
    )
    # DEC-075 NEW(2026-05-21)· lineage chain filter(走 alembic 0020 加的 decisions.task_id 列)
    task_id: str | None = Field(
        None,
        max_length=100,
        description=(
            "DEC-075 NEW(2026-05-21)· cron task 标识 filter · "
            "如 'daily_council' / 'endgame_plan_am' / 'endgame_plan' / 'overnight_sentinel' / 'phantom_reconcile' 等 "
            "(现役名单以 docs/generated/TASKS.md 为准 · 旧 'daily_council 段2_round_N' / 'morning_strategy' 只在历史行里)"
        ),
    )

    @model_validator(mode="after")
    def _prerank_filters_exclusive(self) -> QueryInput:
        if self.seat_only and self.displaced_only:
            raise ValueError("seat_only 与 displaced_only 互斥:各调一次再并排念")
        return self


class AggregatesInput(BaseModel):
    """query_decision_aggregates 真核输入."""

    model_config = ConfigDict(extra="forbid")

    domain: DomainLiteral | None = Field(
        None,
        description="跨域 filter · None 真核全 domain 聚合",
    )
    days_back: int = Field(
        30,
        ge=1,
        le=730,
        description="聚合窗口天数 · 默认 30 天",
    )


class PriorInput(BaseModel):
    """query_decision_prior 真核输入(1c 真贝叶斯先验 · DEC-089)."""

    model_config = ConfigDict(extra="forbid")

    domain: DomainLiteral | None = Field(None, description="domain filter · None 跨 domain")
    group_by: Literal["action_type", "domain", "confidence_bucket", "source"] = Field(
        "action_type", description="GROUP BY 维度 · 默认 action_type"
    )
    days_back: int = Field(180, ge=1, le=730, description="回溯窗口 · 默认 180 天(6 个月)")
    min_sample_size: int = Field(
        SMALL_SAMPLE_N_EFF,
        ge=1,
        le=100,
        description=(
            "单 group 最小 **t20 已成熟**样本数 · 低于 prior=None(防小样本误导)· "
            "默认 = `src/core/sample_size.SMALL_SAMPLE_N_EFF`(DEC-272 全仓唯一小样本线)"
        ),
    )


# 1d 失败反思枚举(DEC-090)· 对齐 DB CHECK + src/db/reflections.FAILURE_PATTERNS
ReflectionFailureLiteral = Literal[
    "entry_stage_weight_error",
    "fundamental_signal_miss",
    "technical_overfit",
    "sentiment_trap",
    "liquidity_trap",
    "external_shock",
    "missed_opportunity",
    "execution_gap",  # DEC-172(0111)· 执行断层(kill 命中未卖 / 预案有终态无 / fired 未处置)
    # DEC-213 §1.4(0214 · 2026-09-03)· 卖出侧与进场位置四值 · 与 src/db/reflections.FAILURE_PATTERNS 同批
    "exit_too_early",
    "profit_giveback",
    "capitulation_exit",
    "chase_entry",
]


#: query_reflections 返回条数:默认 / 上限(上限也是「给了 days_back 没给 limit」时的取值 · `#883` ①)
_REFLECTIONS_LIMIT_DEFAULT = 10
_REFLECTIONS_LIMIT_MAX = 50


class ReflectionsQueryInput(BaseModel):
    """query_reflections 真核输入(1d 失败反思 · DEC-090)."""

    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(None, max_length=20, description="标的代码 · applicable_setup @> 匹配")
    stage: str | None = Field(None, max_length=50, description="入场阶段(LLM 概念化)· @> 匹配")
    theme: str | None = Field(None, max_length=100, description="题材(LLM 概念化)· @> 匹配")
    domain: DomainLiteral | None = Field(None, description="stocks/commodity_futures/lh_pig")
    failure_pattern: ReflectionFailureLiteral | None = Field(
        None,
        description=(
            "失败模式列 filter · 全集见 `src/db/reflections.FAILURE_PATTERNS`(单一真相)· "
            "entry_stage_weight_error / fundamental_signal_miss / technical_overfit / sentiment_trap / liquidity_trap / external_shock / missed_opportunity / execution_gap / **exit_too_early / profit_giveback / capitulation_exit / chase_entry**"
        ),
    )
    limit: int = Field(
        _REFLECTIONS_LIMIT_DEFAULT,
        ge=1,
        le=_REFLECTIONS_LIMIT_MAX,
        description=(
            f"返回条数 · 默认 {_REFLECTIONS_LIMIT_DEFAULT}(MCP 工具给了 days_back 而没给 limit 时取上限)"
            f" · 最大 {_REFLECTIONS_LIMIT_MAX}"
        ),
    )
    # `#883` ①(2026-10-12 · 周会 2026-10-11 S2R):周会 / 月末档按时间窗回读反思,此前无此参数且按 confidence 排序取前 N
    #   ⇒ 近期低信心反思永远排不进来。给了 days_back ⇒ 只取窗内 + 按时间倒序;不给 = 旧行为(兼容)。
    days_back: int | None = Field(
        default=None,
        ge=1,
        le=730,
        description=(
            "回溯天数(按 created_at)· None(默认)= 不限窗、按 confidence 倒序(旧行为);"
            "给了 ⇒ 只返窗内且按 created_at 倒序(周会 / 月末档「全量过一遍」用)"
        ),
    )
    # DEC-154 NEW(2026-06-25)· lesson_text 精瘦开关
    include_lesson_text: bool = Field(
        False,
        description=(
            "DEC-154 · False(默认)精瘦:lesson_text 截 120 字 + lesson_truncated 标记 · "
            "True 返完整教训全文(列表浏览用精瘦 · 深读单条用 True)。"
        ),
    )
    # DEC-173 收尾批 E(2026-08-09 · 0118)· 教训 vs 机器观察分离
    include_observations: bool = Field(
        False,
        description=(
            "False(默认)只返**真教训**(status='active');True additionally 返机器观察"
            "(踏空自动反思模板条 · status='observation')。"
            "⚠️ 已被 t20 证伪的(status='falsified')**任何情况都不返**。"
            "背景:2026-08-09 逐条排查 234 条 —— 187 条是模板填空且固定 confidence=7,"
            "在 confidence DESC 排序里压过人写的机制级教训,其中 48 条已被 t20 推翻。"
        ),
    )


class UnreflectedFailuresInput(BaseModel):
    """query_unreflected_failures 真核输入(失败决策清单 · part C LLM 概念化 · DEC-090)."""

    model_config = ConfigDict(extra="forbid")

    domain: DomainLiteral = Field(
        "stocks", description="stocks/commodity_futures/lh_pig · 默认 stocks"
    )
    days_back: int = Field(120, ge=1, le=365, description="回溯天数 · 默认 120 · 最大 365")
    limit: int = Field(50, ge=1, le=200, description="返回条数 · 默认 50 · 最大 200")
    # DEC-173 收尾批 E(2026-08-09)· 簇视图 = 消化节奏的载体
    group_by_cluster: bool = Field(
        False,
        description=(
            "True → 按**(票 × 自然周)簇**聚合并按簇内 alpha 损失降序返回"
            "(每簇含 n_decisions/loss_sum/avg_alpha/worst_decision_id)。"
            "⭐ 消化积压请用这个:2026-08-09 真核 717 条未反思失败去重后只有 **215 个簇**,"
            "逐笔写 = 同票同周 32 笔写出 32 条几乎一样的教训;而**前 20% 簇(43 个)"
            "承担 58% 的损失** —— 按簇降序吃头部是个做得完的项目,逐条清空不是。"
        ),
    )


class R4DivergenceInput(BaseModel):
    """query_r4_divergence 输入(R4 3 round σ/分歧门 · 4d · DEC-092 · 拍板-2)."""

    model_config = ConfigDict(extra="forbid")

    date: str | None = Field(None, description="ISO YYYY-MM-DD · None 走 today_cn()")
    # DEC-161 C3.4 · 跨日同票翻转计数回溯窗(治仪器盲区 · 翻烙饼度量)· 日历日
    lookback_days: int = Field(
        30, ge=1, le=180, description="跨日翻转计数回溯窗(日历日 · C3.4 · 默认 30)"
    )

    @field_validator("date")
    @classmethod
    def _validate_date(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            date.fromisoformat(v)
        except ValueError as e:
            raise ValueError(f"date 必须 ISO YYYY-MM-DD: {e}") from e
        return v


class WinrateStrataInput(BaseModel):
    """query_winrate_strata 输入(学习闭环证伪仪器 · DEC-109 Phase 5)."""

    model_config = ConfigDict(extra="forbid")

    # 🔴 **本 Literal 必须逐字等于 `src.db.decision_winrate_strata.STRATUM_DIMS`**
    #    (镜像对 · 铁律 40.2 · 守卫 `tests/unit/test_winrate_strata_read_port_mirror.py`)。
    #    2026-09-08 `pending_work #428` 治本:此处原只有前 8 值,而写侧 15 维每日在落行
    #    ⇒ 后 7 维(holding_horizon / regime / realize_basis / campaign_role /
    #    pre5_bucket / pre20_bucket / dist_ignition_bucket)传入即 `literal_error` 拒收,
    #    **库内 1,326 行结构性读不到**(现查 regime 531 / holding_horizon 501 / campaign_role 210 /
    #    realize_basis 12 / 三个点火桶各 36)。
    #    ⚠️ 条目原文写「欠三维」,真值 **7 维** —— 「判据没错、分母少一项」的又一次发作,
    #    所以治法是**给镜像加守卫**,不是把那三个名字补上就算完。
    stratum_dim: (
        Literal[
            "entry_stage",
            "link_role",
            "position_role",
            "confidence_bucket",
            "action_type",
            "direction_key",  # DEC-111 U3 · 产业方向血缘(lead-lag edge)
            "candidate_source",  # DEC-111 U3 · 推荐来源(漏斗 vs ad-hoc)
            "task_id",  # DEC-111 U3 · 产出任务(漏斗推荐 alpha vs ad-hoc)
            "holding_horizon",  # DEC-128 第 9 维 · 三轨退役后为 report-only 历史键
            "regime",  # DEC-128 第 10 维 · composite_stance point-in-time
            "realize_basis",  # DEC-203 第 11 维 · 兑现依据(退出纪律跟它走)
            "campaign_role",  # DEC-208 第 12 维 · 读 tn='t1' 那一档
            "pre5_bucket",  # DEC-212 §1.4 第 13 维 · 追高闸常驻量尺(PREREG-D1)
            "pre20_bucket",  # DEC-212 §1.4 第 14 维 · 同上
            "dist_ignition_bucket",  # DEC-212 §1.4 第 15 维 · 点火资格(PREREG-D5)
            "ignition_source",  # 2026-09-23 周会 §5.6 ② 第 16 维 · F0 来源串切词(一票多源各计一次 · 桶间不相加)
            "ignition_kind",  # 2026-09-23 周会 §5.6 ② 第 17 维 · t1_qualifier_daily.ignition_kind
            "prerank_rank_bucket",  # DEC-243 D1.3 第 18 维 · 庭前机械预裁名次桶(1~N / N+1~30 / >30)
            "eff_turnover_bucket",  # DEC-261 第 20 维 · 买前有效换手桶(<2 / 2~5 / 5~10 / 10~20 / >20 %)· 博弈状态表
            "buyer_20d",  # DEC-261 第 21 维 · 买前 20 日边际买方身份(inst / hotmoney / foreign / passive / margin_retail / none / unknown)
            "ignition_driver",  # `#860` 第 22 维 · 点火驱动源(first_board / volume_breakout / relay / anchor_reached / mainline_member_surge)· 迁移 0295
        ]
        | None
    ) = Field(None, description="分层维度 filter · None=全维度(返回所有 strata)")
    # 🔴 同上镜像:必须逐字等于 `TN_FIELDS`。`promise` 不是固定窗(逐笔按自报窗口算),
    #    但它**有行**(现查 3 行)且是 DEC-119 §100「没有自报窗口就没有可被证伪的承诺」的唯一读数面
    #    ⇒ 读口漏掉它 = 那条承诺永远查不到。
    tn_field: Literal["t1", "t5", "t20", "promise"] = Field(
        "t1",
        description=(
            "回报窗口 · 默认 t1(t20 数据成熟前多 insufficient)· "
            "`promise` = 自报兑现窗口内是否到目标(窗长逐笔不同,**不是固定 tN 窗**)"
        ),
    )
    score_date: str | None = Field(None, description="ISO YYYY-MM-DD · None=最新一批快照")
    # 🔴 人群面(0229 · `pending_work #369` ·用户2026-09-08 拍板 A+B)· 镜像
    #    `src.db.decision_winrate_strata.POPULATIONS`(守卫见 test_strata_population.py)。
    #    默认 'all' = **向后兼容**(加维前表里只有这一个人群),**不是「默认就对」** ——
    #    读追高 / 突破 / 点火资格的校准(周会)必须显式传 'buy_side'(它们的立闸依据是 97 笔系统买入,
    #    而 'all' 面把 hold / sell 等其他**有方向**动作也算进去(observe 等无方向行两面都不入 · `#836`)⇒ 2026-09-08 实测两面结论相反)。
    population: Literal["all", "buy_side", "mechanical_prerank"] = Field(
        "all",
        description=(
            "人群面 · 'all'=全部决策类型(历史语义 · 默认)/ "
            "'buy_side'=action_type ∈ (buy, conditional_buy, add) / "
            "'mechanical_prerank'=庭前机械预裁行(DEC-243 · source='mechanical' · 不在前两个人群里 · "
            "配 stratum_dim='prerank_rank_bucket' 念「预裁名次桶 × tN」· 只念趋势不裁)"
        ),
    )
    # 🔴 数据纪元(DEC-259 · 0279 · 2026-10-02 批 2 B1)· 镜像 `src.db.decision_winrate_strata.DATA_ERAS`
    #    (守卫 `tests/unit/test_dec259_criteria_five_pieces.py`)。**默认 `post_0917`,与 population 的「默认向后兼容」相反**:
    #    DEC-230 09-17 晚切 iFinD 单一主源,之前是缺陷期(很多数据 09-08 才第一次接通),拿它当判据依据被 DEC-226 / DEC-233 Q4 否过
    #    ⇒ 记分默认只读 post 段;要看老序列显式传 'all',要单看缺陷期传 'pre_0917'。
    # rule:score.data_era(DEC-332 ⑤ · auto_fill 第四段 · 段与段不相加)
    data_era: Literal["post_0917", "pre_0917", "auto_fill", "all"] = Field(
        "post_0917",
        description=(
            "数据纪元(按**庭日**切 · 18:00 北京翻转)· 'post_0917'=庭日 ≥ 2026-09-17(iFinD 单一主源 · **默认 · 记分读这段**)/ "
            "'pre_0917'=庭日 < 2026-09-17(缺陷期 · 单独看不混算)/ 'auto_fill'=庭日 ≥ 2026-11-11(执行轴 · 执行官直接成交期 · "
            "DEC-332 · 与 post_0917 重叠:那之后的行两段都进)/ 'all'=全部(历史语义 · 老序列)。两条轴(数据源 / 执行)· 段可重叠 · 不相加"
        ),
    )

    @field_validator("score_date")
    @classmethod
    def _validate_score_date(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            date.fromisoformat(v)
        except ValueError as e:
            raise ValueError(f"score_date 必须 ISO YYYY-MM-DD: {e}") from e
        return v


# ────────────────────────────────────────────────────────────
# 3 · PG 连接 + 查询 helpers
# ────────────────────────────────────────────────────────────


def _build_pg_conn_str() -> str:
    """读 PG 连接配置 · 跟 record_decision MCP 同款."""
    pg_host = os.environ.get("PG_HOST", "localhost")
    pg_port = os.environ.get("PG_PORT", "5432")
    pg_user = os.environ.get("PG_USER", "china_invest")
    # A20(2026-10-29):库名走唯一读口(`CHINA_INVEST_DB_NAME` 为准 · `PG_DB` 旧名兼容读)
    from src.db.db_safety import db_name_from_env

    pg_db = db_name_from_env()

    # ⚠️ DEC-132 Phase A 防呆(2026-06-15)· pytest 运行期拒连生产库 · 详见 src/db/db_safety.py
    from src.db.db_safety import guard_not_prod_during_pytest

    guard_not_prod_during_pytest(pg_db)

    try:
        pg_password = get_secret("pg_password")
    except SecretMissingError as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="build_pg_conn",
            root_cause=f"pg_password 真核 keyring/env 缺失: {e}",
        ) from e

    return f"host={pg_host} port={pg_port} dbname={pg_db} user={pg_user} password={pg_password}"


def _row_to_dict(row: tuple, columns: list[str]) -> dict[str, Any]:
    """psycopg row → dict · 含 datetime ISO 序列化."""
    out: dict[str, Any] = {}
    for col, val in zip(columns, row, strict=False):
        if isinstance(val, datetime) or hasattr(val, "isoformat"):
            out[col] = val.isoformat()
        else:
            out[col] = val
    return out


#: `update_log`(jsonb 数组 · 可能 NULL)逐项展开 · 与 reason_class 投影同一写法
_UPDATE_LOG_ELEMS = (
    "jsonb_array_elements(CASE WHEN update_log IS NULL THEN '[]'::jsonb ELSE update_log END)"
)


def query_decisions_pg(input_data: QueryInput, *, unlimited: bool = False) -> list[dict[str, Any]]:
    """从 PG decisions 表(走 view)真核查询.

    `unlimited=True`(DEC-272 · 只给**聚合**用 · MCP 工具面不暴露):不加 `LIMIT`,返回窗内全部合格行。
    先验聚合(`backtest_aggregator`)此前沿用 `limit=200` ⇒ 只看最近 200 行就出「历史基率」,
    更早的同类决策被静默丢掉;展示行的上限(`limit` · 最大 200)只管 LLM 读到几行,不该管聚合的分母。
    """
    # 决定查 view(domain 钦定)还是查全表
    if input_data.domain:
        view_name = _DOMAIN_TO_VIEW[input_data.domain]
        from_clause = view_name
    else:
        from_clause = "decisions"

    where_clauses: list[str] = []
    params: dict[str, Any] = {}

    # decision_date 真核范围 filter
    cutoff = datetime.now(UTC) - timedelta(days=input_data.days_back)
    where_clauses.append("decision_date >= %(cutoff)s")
    params["cutoff"] = cutoff
    # 2026-07-05 统一修改批:已冲正决策默认排除(错误成交 void 后不得再进历史查询/D8.4 对照/归因)
    where_clauses.append("voided_at IS NULL")

    if input_data.stock_code:
        where_clauses.append("stock_code = %(stock_code)s")
        params["stock_code"] = input_data.stock_code

    if input_data.symbol:
        # 期货代码真核走 source_chain JSONB
        where_clauses.append("source_chain->>'symbol' = %(symbol)s")
        params["symbol"] = input_data.symbol

    if input_data.action_type:
        where_clauses.append("action_type = %(action_type)s")
        params["action_type"] = input_data.action_type

    if input_data.min_confidence is not None:
        where_clauses.append("confidence >= %(min_confidence)s")
        params["min_confidence"] = input_data.min_confidence

    # DEC-075 NEW(2026-05-21)· task_id filter(走 decisions.task_id 列 · alembic 0020)
    if input_data.task_id:
        where_clauses.append("task_id = %(task_id)s")
        params["task_id"] = input_data.task_id
    if input_data.direction_key:
        where_clauses.append("direction_key = %(direction_key)s")
        params["direction_key"] = input_data.direction_key

    # DEC-128 NEW(2026-06-12)· 三轨道 filter(decisions.holding_horizon 列 · alembic 0074)
    if input_data.holding_horizon:
        where_clauses.append("holding_horizon = %(holding_horizon)s")
        params["holding_horizon"] = input_data.holding_horizon

    if input_data.decision_class:
        where_clauses.append("decision_class = %(decision_class)s")
        params["decision_class"] = input_data.decision_class
    else:
        # 🔴 猜测行(forecast)不是裁决:不传类时默认**排除**,免得它混进胜率 / 回测 / 周会按段读数;
        #    要读它必须显式传 decision_class='forecast'(2026-09-07用户拍板 ⑤ 的边界)
        where_clauses.append("COALESCE(decision_class, '') <> 'forecast'")

    # 批0 0.1(2026-08-09)· 主体 filter · 评估系统表现时传 actor='system' 一次性排干净人工侧
    if input_data.actor:
        if input_data.actor == "system":
            where_clauses.append("source = ANY(%(actor_sources)s)")
            params["actor_sources"] = list(SYSTEM_ACTOR_SOURCES)
        elif input_data.actor == "owner":
            where_clauses.append("source = ANY(%(actor_sources)s)")
            params["actor_sources"] = list(HUMAN_ACTOR_SOURCES)
        else:  # unknown:两张白名单都不认的 source(新增 source 忘登记时靠它显形)
            where_clauses.append("NOT (source = ANY(%(actor_sources)s))")
            params["actor_sources"] = list(SYSTEM_ACTOR_SOURCES) + list(HUMAN_ACTOR_SOURCES)

    # 🔴 `#878`(2026-10-12)· 留席 / 被顶出过滤 —— 判据住在预裁行自己的审计项里(`court_prerank.AUDIT`)。
    #   预裁行一夜一两百行,留席只有个位数:全量读被字符预算截断后留席行几乎读不到,读口层先筛。
    prerank_filter = bool(input_data.seat_only or input_data.displaced_only)
    want_prerank_col = (
        prerank_filter or input_data.include_mechanical or input_data.task_id == "court_prerank"
    )
    if want_prerank_col:
        from src.fetch.court_prerank import AUDIT as _PRERANK_AUDIT
        from src.fetch.court_prerank import TASK_ID as _PRERANK_TASK_ID

        params["prerank_audit"] = _PRERANK_AUDIT
        if prerank_filter and not input_data.task_id:
            where_clauses.append("task_id = %(prerank_task_id)s")
            params["prerank_task_id"] = _PRERANK_TASK_ID
        if input_data.seat_only:
            where_clauses.append(
                f"EXISTS (SELECT 1 FROM {_UPDATE_LOG_ELEMS} e WHERE e->>'audit' = %(prerank_audit)s "
                "AND jsonb_typeof(e->'seat') = 'object')"
            )
        elif input_data.displaced_only:
            # 被顶出 = 自然名次在 top-N 内 ∧ 没进 top-N ∧ 不是红旗否决(否决行本来就不进 top-N)∧ 自己不是留席
            where_clauses.append(
                f"EXISTS (SELECT 1 FROM {_UPDATE_LOG_ELEMS} e WHERE e->>'audit' = %(prerank_audit)s "
                "AND jsonb_typeof(e->'seat') IS DISTINCT FROM 'object' "
                "AND jsonb_typeof(e->'natural_rank') = 'number' AND jsonb_typeof(e->'top_n') = 'number' "
                "AND (e->>'natural_rank')::int <= (e->>'top_n')::int "
                "AND e->>'in_top_n' = 'false' AND COALESCE(e->>'veto', '') = '')"
            )

    # DEC-243 · 机械预裁行默认不进列表(它们不是「系统说过什么」· 是「上桌名单」)
    if (
        not input_data.include_mechanical
        and input_data.task_id != "court_prerank"
        and not prerank_filter
    ):
        where_clauses.append("COALESCE(source, '') <> 'mechanical'")

    where_sql = " AND ".join(where_clauses)
    # DEC-154:标量决策锚(精瘦默认 + full 共用)
    _scalar_cols = (
        "decision_id, decision_date, stock_code, action_type, confidence, "
        "source, domain, cowork_output_link, calibrated_by_history, "
        "t1_return, t5_return, t20_return, t1_alpha, t5_alpha, t20_alpha, created_at, "
        # 🔴 DEC-272 ④⑤(2026-10-07 · 0288):**主读数 = `*_x`**(下一个可成交开盘入场 → 第 N 日收盘 · 减市值匹配指数);
        #   上面 t{N}_return / t{N}_alpha 是旧尺(决策日收盘起算 · 减沪深300)只作并排参照
        "entry_date_x, bench_code_x, t1_alpha_x, t5_alpha_x, t10_alpha_x, t20_alpha_x, t5_return_x, realize_alpha_x, "
        # DEC-075 lineage 三列 + DEC-111 U3 direction_key + DEC-122 entry_stage_at_decision
        "task_id, candidate_source, parent_decision_id, direction_key, entry_stage_at_decision, "
        # 两列冻结的历史列照返(新行为空):三轨标签 `holding_horizon`(DEC-218 D5)· 确信梯队 `position_role`(DEC-340)
        "holding_horizon, position_role, "
        # pending_work #432(周会 2026-09-06):D0 的 cycle_phase 与兑现两问 / 类在读口层取不到 ⇒ 按段记分卡与闸门 20 核不了
        "decision_class, cycle_phase, realize_window_td, realize_basis, "
        # `#677`(2026-09-17):到期日只认机器算的这一列(DEC-203「`1` = 次日」· `trading_days.realize_deadline`)
        #   —— 读口此前不返它,哨兵 spec 只好让 LLM 自己数,数成含买入日 ⇒ 601208 印 09-23(真 09-24)
        "realize_deadline, "
        # DEC-173 批3 A1(ISSUE-23)· target_position_pct 必随 position_before 一起出:
        # 二者合起来才判得出「这条 hold 其实是被 T+1 推迟的减仓」(backtest_aggregator 胜负方向必读)
        "position_before, position_after, target_position_pct, stop_loss_trigger, "
        # `#711`(2026-09-21):两槽盘中动作的 reason_class 只落 `update_log` jsonb(DEC-218 ⑧-2 · 不加列),
        #   读口此前不投影 ⇒ 周会「盘中动作记分卡」只能按文本猜桶。从 update_log 里派生出来(最新一条审计项)。
        #   表达式里刻意不用逗号:`get_decision_pg` 仍按 split(',') 取列名。
        "(SELECT e->>'reason_class' FROM jsonb_array_elements(CASE WHEN update_log IS NULL THEN '[]'::jsonb ELSE update_log END) e WHERE e->>'audit' = 'dec218_reason_class' ORDER BY e->>'at' DESC LIMIT 1) AS reason_class, "
        # ⚠️ 批0 0.1(2026-08-09)· 派生列 `actor` —— 让「按主体分流」**不依赖 LLM 记得**。
        # 判据单一真相 = src/db/decisions.actor_sql(与 winrate_strata 的 source 硬过滤同源白名单)。
        # 治的病:decisions 混装系统建议与用户本人操作,读工具此前只返 source 不提醒,
        # 2026-08-09 三方(审计 agent / 深研报告 / 主会话)同时把用户的交易算成系统的决策。
        f"{actor_sql()} AS actor"
    )
    if want_prerank_col:
        # `#878`:预裁行的名次 / 留席读数只住在 update_log 里(两档投影此前都不带)⇒ 抽成一个精简对象;
        #   seat 的快读数(`fast`)去掉控体积,全文走 get_decision(update_log 全量)。非预裁行恒 NULL。
        _scalar_cols += (
            ", (SELECT jsonb_build_object("
            "'court_day', e->'court_day', 'rank', e->'rank', 'n', e->'n', 'top_n', e->'top_n', "
            "'natural_rank', e->'natural_rank', 'in_top_n', e->'in_top_n', 'veto', e->'veto', "
            "'machine_phase', e->'machine_phase', "
            "'seat', CASE WHEN jsonb_typeof(e->'seat') = 'object' THEN (e->'seat') - 'fast' END) "
            f"FROM {_UPDATE_LOG_ELEMS} e WHERE e->>'audit' = %(prerank_audit)s "
            "ORDER BY e->>'at' DESC LIMIT 1) AS prerank"
        )
    if input_data.include_full_reasoning:
        # full:拼回大 JSONB/TEXT 证据包(reasons/source_chain/target_prices/catalysts + falsification + thesis 全文)
        select_cols = (
            _scalar_cols + ", reasons, falsification, source_chain, "
            "target_prices, thesis_statement, catalysts"
        )
    else:
        # lean(默认):砍大证据包 · thesis_statement 截 120 字(决策一句话锚)· 全文走 get_decision
        select_cols = _scalar_cols + ", LEFT(thesis_statement, 120) AS thesis_statement"
    limit_sql = "" if unlimited else " LIMIT %(limit)s"
    sql = (
        f"SELECT {select_cols} FROM {from_clause} "
        f"WHERE {where_sql} "
        f"ORDER BY decision_date DESC, created_at DESC"
        f"{limit_sql}"
    )
    if not unlimited:
        params["limit"] = input_data.limit

    # ⚠️ DEC-161 G7②(2026-07-11)· 列名以 cursor.description 为准(见下 result_columns)·
    # 不再 split(select_cols):lean 档 `LEFT(thesis_statement, 120) AS thesis_statement` 内含逗号,
    # 被 split(',') 拆成畸形键 `LEFT(thesis_statement` / `120) AS thesis_statement` →
    # 下游按正常键 thesis_statement 取必 miss(query_decisions lean 末字段键名畸形 · 体检 G7)。

    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e

    # DEC-076 P11 NEW(2026-05-22)· view→table fallback 防御(铁律 33)
    # ⚠️ 历史教训:alembic 0020 给 table 加 task_id 等 3 列 · 漏 refresh view ·
    # query_decisions(domain=...) 路由到 view 真核命中 UndefinedColumn(2026-05-22 03:39 R4 Round 1 真实遇到)
    # ⚠️ 治本:0022 已 refresh view · 但本 fallback 真核未来 schema drift 时仍能保住业务连续
    # ⚠️ 防御逻辑:view query 命中 UndefinedColumn → 自动重试 from_clause='decisions'(底表)
    # · 因为业务语义"domain=X"等同于"WHERE domain='X'"· table 同款语义可重写
    try:
        with conn.cursor() as cur:
            try:
                cur.execute(sql, params)
                rows = cur.fetchall()
            except psycopg.errors.UndefinedColumn as e:
                # view schema drift · fallback 直查 table + 加 domain WHERE
                conn.rollback()
                if input_data.domain:
                    logger.warning(
                        "query_decisions view schema drift detected · fallback to base "
                        "table query · view={} error={}",
                        from_clause,
                        str(e)[:200],
                    )
                    where_clauses.append("domain = %(domain_fallback)s")
                    params["domain_fallback"] = input_data.domain
                    where_sql_fb = " AND ".join(where_clauses)
                    sql_fb = (
                        f"SELECT {select_cols} FROM decisions "
                        f"WHERE {where_sql_fb} "
                        f"ORDER BY decision_date DESC, created_at DESC"
                        f"{limit_sql}"
                    )
                    cur.execute(sql_fb, params)
                    rows = cur.fetchall()
                else:
                    # 没 domain 还 UndefinedColumn · table 本身真核问题 · 抛出
                    raise
            # ⚠️ DEC-161 G7② · 结果列名以 cursor.description 为准(别名已解析 · 含 LEFT(...) AS x)·
            # 两条 execute 路径(view / fallback table)description 都反映最后一次执行 · 键名正确。
            result_columns = [c.name for c in (cur.description or [])]
        out = [_row_to_dict(row, result_columns) for row in rows]
        meta = annotate_window(
            out, requested_days=input_data.days_back, limit=0 if unlimited else input_data.limit
        )
        for r in out:
            r.update(meta)
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_query",
            root_cause=f"SELECT decisions failed: {e}",
        ) from e
    finally:
        conn.close()


def get_decision_pg(decision_id: str) -> dict[str, Any] | None:
    """DEC-154 detail-on-demand · 单条决策完整 reasoning(含 reasons/source_chain/target_prices/
    catalysts/falsification/thesis_statement 全文).

    配套 query_decisions 精瘦默认:列表拿 decision_id → 对要深看的决策单条取完整证据链
    (避免一次性把多条决策的大 JSONB/TEXT 全量 dump 灌主上下文 · API 错误体积治本)。
    不存在自然返 None(非故障)· DB 错传播 ToolError(L6)。
    """
    select_cols = (
        "decision_id, decision_date, stock_code, action_type, confidence, "
        "source, domain, cowork_output_link, calibrated_by_history, "
        "t1_return, t5_return, t20_return, t1_alpha, t5_alpha, t20_alpha, created_at, "
        # DEC-272 ④⑤ · 主读数 `*_x`(开盘入场 · 市值匹配)· 旧尺并排
        "entry_date_x, bench_code_x, t1_alpha_x, t5_alpha_x, t10_alpha_x, t20_alpha_x, t5_return_x, realize_alpha_x, "
        "task_id, candidate_source, parent_decision_id, direction_key, entry_stage_at_decision, "
        "holding_horizon, position_role, "
        # pending_work #432(周会 2026-09-06):D0 的 cycle_phase 与兑现两问 / 类在读口层取不到 ⇒ 按段记分卡与闸门 20 核不了
        "decision_class, cycle_phase, realize_window_td, realize_basis, "
        # `#677`(2026-09-17):到期日只认机器算的这一列(DEC-203「`1` = 次日」· `trading_days.realize_deadline`)
        #   —— 读口此前不返它,哨兵 spec 只好让 LLM 自己数,数成含买入日 ⇒ 601208 印 09-23(真 09-24)
        "realize_deadline, "
        # DEC-173 批3 A1(ISSUE-23)· target_position_pct 必随 position_before 一起出:
        # 二者合起来才判得出「这条 hold 其实是被 T+1 推迟的减仓」(backtest_aggregator 胜负方向必读)
        "position_before, position_after, target_position_pct, stop_loss_trigger, "
        # `#711` · reason_class(派生自 update_log)+ update_log 全文(evidence_tag / chase_gate / cycle_phase_basis 都在里面)
        "(SELECT e->>'reason_class' FROM jsonb_array_elements(CASE WHEN update_log IS NULL THEN '[]'::jsonb ELSE update_log END) e WHERE e->>'audit' = 'dec218_reason_class' ORDER BY e->>'at' DESC LIMIT 1) AS reason_class, update_log, "
        "reasons, falsification, source_chain, target_prices, thesis_statement, catalysts"
    )
    sql = f"SELECT {select_cols} FROM decisions WHERE decision_id = %(did)s LIMIT 1"
    # 表达式列(`… AS reason_class`)取别名;其余原样
    columns = [
        (c.strip().rsplit(" AS ", 1)[-1] if " AS " in c else c.strip())
        for c in select_cols.split(",")
    ]

    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e

    try:
        with conn.cursor() as cur:
            cur.execute(sql, {"did": decision_id})
            row = cur.fetchone()
        return _row_to_dict(row, columns) if row else None
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_get_decision",
            root_cause=f"SELECT decision (single) failed: {e}",
        ) from e
    finally:
        conn.close()


#: 追高闸(DEC-212 §1.4 · 闸门 20)记进 `decisions.update_log` 的审计键 —— **与
#: `record_decision.CHASE_AUDIT_KEY` 同值**(守卫 `tests/unit/test_pw773_decision_aggregates.py` 钉两边相等)。
#: 刻意不 import 那个模块:本 MCP 进程不该为一个常量拉起写口 server 的全部依赖
#: (同 `holdings_read._FROZEN_BASELINE_RULE_VERSION` 先例)。
CHASE_AUDIT_KEY = "dec212_chase_gate"

#: 🔴 W8(重大修复 · DEC-338 · 设计稿 §14.6 H4):作战台两场(执行官 · 盘中按当天盘面下指令)—— 与 `trade_plan_tools.DESK_ACTORS` ·
#: `night_chain_status.DAY_TASKS` 同一份(刻意不 import:本 MCP 进程不为一个常量拉起写口 server)。
#: 聚合读口按它把执行官与夜里场次分成两个分母(`by_side`)· 混合的那几段照旧返回(老读方不受影响)。
DESK_TASKS: tuple[str, ...] = ("endgame_plan_am", "endgame_plan")
#: `by_side` 的口径句(随返回体走)
_BY_SIDE_NOTE = (
    "desk = 作战台两场(endgame_plan_am / endgame_plan · 执行官按当天盘面下的指令与裁决);"
    "night = 其余定时任务场次(夜链研判场 / 庭 / 哨兵 / 周会 …);other = 非定时任务来源(人工 · 机械预裁 · 其它)。"
    "三个分母互不相加进同一个比例 —— 执行官与夜庭不混算(W8 · DEC-338);上面混合的 action_distribution / confidence_stats 照旧是全体。"
)

#: `chase_gate` 读数的口径说明(随返回体走 · 读方别各自解释)
_CHASE_GATE_NOTE = (
    "fired_n = 窗内未冲正决策 update_log 里本审计键的条目数(一笔决策触发一次记一条);"
    "no_rebuttal_n = 其中 rebuttal_len=0(追高却没附 disconfirming_evidence)的条数;"
    "rebuttal_unknown_n = rebuttal_len 缺 / 非数的条数(不猜有没有附反证)。"
    "⚠️ 写方口径有过变化:旧写方只在「追高 ∧ 缺反证」时记一条(rebuttal_len 恒 0,有反证的触发不留账);"
    "改为每次触发都记、rebuttal_len 如实之后,fired_n 才是全部触发次数 ⇒ 窗口跨越改版日时 "
    "fired_n − no_rebuttal_n(附了反证的触发)只含改版之后的那一段。"
    "fired_n=0 ⇒ 窗内没有被记账的追高触发 —— 是读数,不是闸坏了的证据(闸坏看 trigger_ledger 的 chase_leg_downgraded)。"
    "DEC-253 高潮龙头通道的追高豁免记在另一个审计键(dec253_channel_chase),不在本计数里。"
)


def query_aggregates_pg(input_data: AggregatesInput) -> dict[str, Any]:
    """聚合查询 · 决策类型分布 + confidence 统计.

    🔴 `#773`(2026-09-28)· 全部分布与统计同一人群 = **未冲正行**(`voided_at IS NULL`)。
    🪦 DEC-316(2026-10-29):已退役的前后信心段 `challenge_stance`(`#631` / DEC-243 D9.2)撤出返回体 ——
    历史行的那个 source_chain 键已退役但原样留在库里(要回看走 `adhoc_readonly_sql`)。
    🪦 DEC-340(2026-11-24):确信梯队分布段 `position_role_distribution` 随写口入参退役撤出返回体 ——
    `decisions.position_role` 冻结为历史列(新行为空),历史分布要回看走 `adhoc_readonly_sql`。
    `#770` ③:`chase_gate` = 追高闸通电账(`update_log` 审计键 `CHASE_AUDIT_KEY` 的条目)。
    """
    if input_data.domain:
        view_name = _DOMAIN_TO_VIEW[input_data.domain]
        from_clause = view_name
    else:
        from_clause = "decisions"

    cutoff = datetime.now(UTC) - timedelta(days=input_data.days_back)

    sql_action_dist = (
        f"SELECT action_type, COUNT(*) AS n, "
        f"AVG(confidence)::numeric(4,2) AS avg_conf "
        f"FROM {from_clause} WHERE decision_date >= %(cutoff)s AND voided_at IS NULL "
        f"GROUP BY action_type ORDER BY n DESC"
    )
    sql_confidence_stats = (
        f"SELECT COUNT(*) AS total, "
        f"AVG(confidence)::numeric(4,2) AS avg_conf, "
        f"PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY confidence) AS median_conf, "
        f"MIN(confidence) AS min_conf, MAX(confidence) AS max_conf "
        f"FROM {from_clause} WHERE decision_date >= %(cutoff)s AND voided_at IS NULL"
    )
    # 🔴 `#773` ①(2026-09-28):下面的 source 分布与 action / confidence 两段**同一人群**(未冲正行)。
    #    2026-07-05 统一修改批(11981c76)给 action_dist / confidence_stats 加了 `voided_at IS NULL`,
    #    漏了分布段 ⇒ 周会读到「两个分布合计不一致(367 vs 630)」:28 天窗 368 行在册 vs 636 行含冲正,
    #    差的 268 行全是 source='mechanical' 的已冲正机械预裁 —— 已冲正决策不进任何统计(同批原意)。
    sql_source_dist = (
        f"SELECT source, COUNT(*) AS n FROM {from_clause} "
        f"WHERE decision_date >= %(cutoff)s AND voided_at IS NULL GROUP BY source ORDER BY n DESC"
    )
    # 🔴 2026-10-03 升级质量复核 · 庭判段 × 当夜机械预裁段(DEC-243 D2.1 默认行 · DEC-262 C6)交叉计数 —— 只念不裁。
    #    此前冲突只能解析 `update_log` JSON + 幂等键拼出来,没有任何读数端上桌;09-24~09-30 现查 21 条有机械段的庭裁里
    #    13 条不一致且**全是庭 → unknown**(机械 early_markup 12)= 哲学 7「达标却缩手」要看的形状。
    #    庭日:庭行 = 落库北京时刻 −18h 的日历日(01:30 落库 ⇒ 前一日 · 与 `court_day()` 同口径);机械行 = 幂等键第二段。
    #    🔴 DEC-272(2026-10-07 量尺体检):机械侧原来**不滤冲正**(庭侧滤了)⇒ 同票同庭日取「最新一行」时可能取到
    #    已冲正的那版机械段(`#773` 实测窗内已冲正的 mechanical 预裁 268 行),拿作废的段位去和庭比 = 假冲突 / 假一致。
    #    现两侧同一人群 = 未冲正行。
    sql_phase_vs_machine = (
        "WITH m AS ("
        "  SELECT DISTINCT ON (stock_code, split_part(idempotency_key, ':', 2)) stock_code, "
        "         split_part(idempotency_key, ':', 2) AS cd, "
        "         (SELECT e->>'machine_phase' FROM jsonb_array_elements(COALESCE(update_log, '[]'::jsonb)) e "
        "           WHERE e->>'audit' = 'dec243_prerank' LIMIT 1) AS mp "
        "  FROM decisions WHERE task_id = 'court_prerank' AND voided_at IS NULL "
        "    AND decision_date >= %(cutoff)s "
        "  ORDER BY stock_code, split_part(idempotency_key, ':', 2), created_at DESC"
        "), c AS ("
        "  SELECT stock_code, cycle_phase, "
        "         (((decision_date AT TIME ZONE 'Asia/Shanghai') - interval '18 hours')::date)::text AS cd "
        "  FROM decisions WHERE task_id = 'daily_council' AND decision_class = 'candidate_verdict' "
        "    AND voided_at IS NULL AND cycle_phase IS NOT NULL AND decision_date >= %(cutoff)s"
        ") SELECT m.mp, c.cycle_phase, COUNT(*) FROM c JOIN m USING (stock_code, cd) "
        "WHERE m.mp IS NOT NULL GROUP BY 1, 2 ORDER BY 3 DESC"
    )
    # 🔴 W8(DEC-338 · 设计稿 H4)· 执行官与夜庭分开:同一人群(未冲正行)按场次分三个分母 —— 只加这一段,混合段不动
    sql_by_side = (
        f"SELECT CASE WHEN task_id = ANY(%(desk)s) THEN 'desk' "
        f"WHEN source = 'scheduled_task' THEN 'night' ELSE 'other' END AS side, "
        f"action_type, COUNT(*) AS n, AVG(confidence)::numeric(4,2) AS avg_conf "
        f"FROM {from_clause} WHERE decision_date >= %(cutoff)s AND voided_at IS NULL "
        f"GROUP BY 1, 2 ORDER BY 1, 3 DESC"
    )
    # `#770` ③(2026-09-28)· 追高闸通电账读方:`update_log` 里审计键 = CHASE_AUDIT_KEY 的条目。
    #   旧写方只在「追高 ∧ 缺反证」时记一条(rebuttal_len 恒 0);写方改为每次触发都记、`rebuttal_len` 如实
    #   (另一工单同期施工)⇒ 本读方两种行都吃:fired_n = 条目数 · no_rebuttal_n = rebuttal_len 为 0 的条目数 ·
    #   rebuttal_len 缺 / 非数的单列 rebuttal_unknown_n(不猜它有没有附反证)。update_log 非数组的行按空数组读。
    sql_chase_gate = (
        "SELECT COUNT(*) AS fired_n, "
        "COUNT(*) FILTER (WHERE e->>'rebuttal_len' ~ '^[0-9]+$' "
        "  AND (e->>'rebuttal_len')::int = 0) AS no_rebuttal_n, "
        "COUNT(*) FILTER (WHERE COALESCE(e->>'rebuttal_len', '') !~ '^[0-9]+$') AS rebuttal_unknown_n, "
        "COUNT(DISTINCT d.decision_id) AS decisions_n "
        f"FROM {from_clause} d, jsonb_array_elements(CASE WHEN jsonb_typeof(d.update_log) = 'array' "
        "  THEN d.update_log ELSE '[]'::jsonb END) e "
        "WHERE d.decision_date >= %(cutoff)s AND d.voided_at IS NULL "
        "  AND e->>'audit' = %(chase_key)s"
    )
    # DEC-243 D2.2 · `unknown` 两义分桶(kind 取 update_log 最新一条 dec243_unknown_kind · 09-25 前的行 kind=<unset>)+ 各桶 t5
    sql_unknown_kinds = (
        "SELECT COALESCE(x.kind, '<unset>') AS kind, COUNT(*) AS n, COUNT(d.t5_alpha_x) AS t5_n, "  # DEC-272 ④⑤
        "AVG(d.t5_alpha_x)::numeric(8,4) AS t5_avg "
        "FROM decision_observations d LEFT JOIN LATERAL ("
        "  SELECT e->>'kind' AS kind FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
        "  WHERE e->>'audit' = 'dec243_unknown_kind' ORDER BY e->>'at' DESC LIMIT 1) x ON TRUE "
        "WHERE d.cycle_phase = 'unknown' AND d.domain = 'stocks' AND d.decision_date >= %(cutoff)s "
        "GROUP BY 1 ORDER BY 2 DESC"
    )
    sql_unknown_gap_sources = (
        "SELECT src, COUNT(*) AS n FROM decision_observations d, "
        "jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e, "
        "jsonb_array_elements_text(COALESCE(e->'gap_sources', '[]'::jsonb)) src "
        "WHERE e->>'audit' = 'dec243_unknown_kind' AND e->>'kind' = 'data_gap' "
        "  AND d.domain = 'stocks' AND d.decision_date >= %(cutoff)s "
        "GROUP BY 1 ORDER BY 2 DESC LIMIT 20"
    )

    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e

    try:
        result: dict[str, Any] = {
            "domain_filter": input_data.domain or "all",
            "days_back": input_data.days_back,
            "action_distribution": [],
            "confidence_stats": {},
            "source_distribution": [],
            # DEC-243 D2.2 · unknown 两义(kind 分桶 + data_gap 点名的源分布)· 只念不裁
            "unknown_kinds": [],
            "unknown_gap_sources": [],
            # 2026-10-03 升级质量复核 · 庭判段 × 当夜机械段(只念不裁 · 读失败 ⇒ {"error": …})
            "phase_vs_machine": {"rows": [], "n": 0, "conflict_n": 0, "to_unknown_n": 0},
            # `#770` ③ · 追高闸通电账(窗内 · 未冲正行)· 读失败 ⇒ {"error": …}(不反噬整个聚合)
            "chase_gate": {
                "audit_key": CHASE_AUDIT_KEY,
                "fired_n": 0,
                "no_rebuttal_n": 0,
                "rebuttal_unknown_n": 0,
                "decisions_n": 0,
                "note": _CHASE_GATE_NOTE,
            },
            # W8 · 执行官与夜庭分开(三个分母 · 读失败 ⇒ {"error": …} · 不反噬整个聚合)
            "by_side": {
                "desk_tasks": list(DESK_TASKS),
                "desk": {"action_distribution": [], "total": 0},
                "night": {"action_distribution": [], "total": 0},
                "other": {"action_distribution": [], "total": 0},
                "note": _BY_SIDE_NOTE,
            },
        }
        with conn.cursor() as cur:
            cur.execute(sql_action_dist, {"cutoff": cutoff})
            for row in cur.fetchall():
                result["action_distribution"].append(
                    {
                        "action_type": row[0],
                        "count": row[1],
                        "avg_confidence": float(row[2]) if row[2] is not None else None,
                    }
                )

            cur.execute(sql_confidence_stats, {"cutoff": cutoff})
            stats_row = cur.fetchone()
            if stats_row:
                result["confidence_stats"] = {
                    "total": stats_row[0],
                    "avg": float(stats_row[1]) if stats_row[1] is not None else None,
                    "median": int(stats_row[2]) if stats_row[2] is not None else None,
                    "min": stats_row[3],
                    "max": stats_row[4],
                }

            cur.execute(sql_source_dist, {"cutoff": cutoff})
            for row in cur.fetchall():
                result["source_distribution"].append({"source": row[0], "count": row[1]})

            # DEC-243 D2.2 · 两段读数格(t5 读观察视图)· 单段失败只让那一格空着(不拖垮整个聚合)
            for key, sql_, shape in (
                ("unknown_kinds", sql_unknown_kinds, ("kind", "n", "t5_n", "t5_avg")),
                ("unknown_gap_sources", sql_unknown_gap_sources, ("source", "n")),
            ):
                try:
                    cur.execute(sql_, {"cutoff": cutoff})
                    rows_ = [
                        {
                            k: (
                                round(float(v), 4)
                                if k == "t5_avg" and v is not None
                                else (int(v) if k in ("n", "obs_n", "t5_n", "t5_pos_n") else v)
                            )
                            for k, v in zip(shape, r, strict=False)
                        }
                        for r in cur.fetchall()
                    ]
                except Exception as _e:  # noqa: BLE001 · 读数格失败不反噬整个聚合(含 mock / 视图缺列)
                    conn.rollback()
                    rows_ = [{"error": f"{type(_e).__name__}: {_e!s:.80}"}]
                result[key] = rows_

            # 2026-10-03 升级质量复核 · 庭判段 × 当夜机械段(单格失败只让这一格报错)
            try:
                cur.execute(sql_phase_vs_machine, {"cutoff": cutoff})
                pv = [
                    {"machine_phase": r[0], "court_phase": r[1], "n": int(r[2] or 0)}
                    for r in cur.fetchall()
                ]
                result["phase_vs_machine"] = {
                    "rows": pv,
                    "n": sum(x["n"] for x in pv),
                    "conflict_n": sum(x["n"] for x in pv if x["machine_phase"] != x["court_phase"]),
                    "to_unknown_n": sum(
                        x["n"]
                        for x in pv
                        if x["machine_phase"] != x["court_phase"] and x["court_phase"] == "unknown"
                    ),
                }
            except Exception as _e:  # noqa: BLE001 · 读数格失败不反噬整个聚合
                conn.rollback()
                result["phase_vs_machine"] = {"error": f"{type(_e).__name__}: {_e!s:.80}"}

            # W8 · 执行官与夜庭分开(单格失败只让这一格报错)
            try:
                cur.execute(sql_by_side, {"cutoff": cutoff, "desk": list(DESK_TASKS)})
                for side, act, n, avg in cur.fetchall():
                    cell = result["by_side"].get(str(side))
                    if not isinstance(cell, dict):
                        continue
                    cell["action_distribution"].append(
                        {
                            "action_type": act,
                            "count": int(n or 0),
                            "avg_confidence": float(avg) if avg is not None else None,
                        }
                    )
                    cell["total"] += int(n or 0)
            except Exception as _e:  # noqa: BLE001 · 读数格失败不反噬整个聚合
                conn.rollback()
                result["by_side"] = {
                    "desk_tasks": list(DESK_TASKS),
                    "error": f"{type(_e).__name__}: {_e!s:.80}",
                    "note": _BY_SIDE_NOTE,
                }

            # `#770` ③ · 追高闸通电账 · 读数格(单格失败只让这一格报错,不拖垮整个聚合)
            try:
                cur.execute(sql_chase_gate, {"cutoff": cutoff, "chase_key": CHASE_AUDIT_KEY})
                cg = cur.fetchone()
                if cg:
                    result["chase_gate"].update(
                        {
                            "fired_n": int(cg[0] or 0),
                            "no_rebuttal_n": int(cg[1] or 0),
                            "rebuttal_unknown_n": int(cg[2] or 0),
                            "decisions_n": int(cg[3] or 0),
                        }
                    )
            except Exception as _e:  # noqa: BLE001 · 读数格失败不反噬整个聚合
                conn.rollback()
                result["chase_gate"] = {
                    "audit_key": CHASE_AUDIT_KEY,
                    "error": f"{type(_e).__name__}: {_e!s:.80}",
                }
        return result
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_query_aggregates",
            root_cause=f"SELECT aggregates failed: {e}",
        ) from e
    finally:
        conn.close()


def query_decision_prior_pg(input_data: PriorInput) -> dict[str, Any]:
    """实时聚合历史同类 setup 基率(真贝叶斯先验 · 1c · DEC-089).

    skill-81 用此替代"confidence/10 循环论证"作 prior(真 outside-view 历史基率)·
    样本不足 group 的 prior=None(skill 端 fallback confidence/10)。

    ⚠️ 延迟 import 打破循环:backtest_aggregator 顶部 import 本模块 query_decisions_pg ·
    本函数若顶部 import backtest_aggregator 会形成循环 · 故函数内延迟 import。
    """
    from src.dec067_phase2.backtest_aggregator import AggregateInput, aggregate

    try:
        result = aggregate(
            AggregateInput(
                domain=input_data.domain,
                group_by=input_data.group_by,
                days_back=input_data.days_back,
                min_sample_size=input_data.min_sample_size,
                # 批0 0.1:系统先验只能由系统侧决策构成 · group_by='source' 时放开做主体对照
                actor=None if input_data.group_by == "source" else "system",
            )
        )
    except MCPServerError:
        raise  # query_decisions_pg 内部已标准化 · 直接冒泡
    except Exception as e:  # noqa: BLE001
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="query_decision_prior",
            root_cause=f"backtest aggregate failed: {type(e).__name__}: {e}",
        ) from e
    return result.model_dump()


def query_reflections_pg(input_data: ReflectionsQueryInput) -> list[dict[str, Any]]:
    """查 reflections 表同类失败教训(1d · DEC-090).

    applicable_setup @> {非 None code/stage/theme/domain} containment(GIN)· failure_pattern 列 filter ·
    confidence_1_10 DESC / created_at DESC。镜像 src/db/reflections.query_reflections_by_setup ·
    此处 own-connect bubble error(批 4 降级契约:出错抛 MCPServerError · 不伪造空 [])。
    """
    setup_filter: dict[str, Any] = {}
    for key, val in (
        ("code", input_data.code),
        ("stage", input_data.stage),
        ("theme", input_data.theme),
        ("domain", input_data.domain),
    ):
        if val is not None:
            setup_filter[key] = val

    where = ["applicable_setup @> %(setup)s"]
    params: dict[str, Any] = {"setup": Jsonb(setup_filter), "limit": input_data.limit}
    if input_data.failure_pattern is not None:
        where.append("failure_pattern = %(failure_pattern)s")
        params["failure_pattern"] = input_data.failure_pattern
    # ⚠️ DEC-173 收尾批 E(0118)· 默认只出真教训 —— 详见 db/reflections 同名函数 docstring。
    # `falsified` 永不返回(已被 t20 推翻的东西没有服役理由)。
    where.append(
        "status IN ('active','observation')"
        if getattr(input_data, "include_observations", False)
        else "status = 'active'"
    )
    # `#883` ①:给了时间窗 ⇒ 窗内按时间倒序(近期低信心的也排得进来);没给 = 旧行为(confidence 倒序)
    days_back = getattr(input_data, "days_back", None)
    if days_back is not None:
        where.append("created_at >= now() - make_interval(days => %(days_back)s)")
        params["days_back"] = int(days_back)
        order_sql = "created_at DESC, confidence_1_10 DESC"
    else:
        order_sql = "confidence_1_10 DESC, created_at DESC"
    where_sql = " AND ".join(where)

    sql = (
        "SELECT id, decision_id, failure_pattern, lesson_text, applicable_setup, "
        "confidence_1_10, created_by, created_at, status, status_note FROM reflections "
        f"WHERE {where_sql} "
        f"ORDER BY {order_sql} LIMIT %(limit)s"
    )

    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            total_in_window: int | None = None
            if days_back is not None and len(rows) >= input_data.limit:
                # 时间窗模式要「全量过一遍」:被 limit 截了必须说出来(窗口静默截断同族 · 批0 0.8)
                cur.execute(f"SELECT count(*) AS n FROM reflections WHERE {where_sql}", params)
                cnt = cur.fetchone() or {}
                total_in_window = int(cnt.get("n") or 0)

        def _lesson(raw: Any) -> tuple[Any, bool]:
            # DEC-154:精瘦默认截 120 字(全文走 include_lesson_text=True)
            if not input_data.include_lesson_text and isinstance(raw, str) and len(raw) > 120:
                return raw[:120], True
            return raw, False

        out: list[dict[str, Any]] = []
        for r in rows:
            lesson_val, lesson_truncated = _lesson(r.get("lesson_text"))
            out.append(
                {
                    "id": str(r["id"]) if r.get("id") is not None else None,
                    "decision_id": (
                        str(r["decision_id"]) if r.get("decision_id") is not None else None
                    ),
                    "failure_pattern": r.get("failure_pattern"),
                    "lesson_text": lesson_val,
                    "lesson_truncated": lesson_truncated,
                    "applicable_setup": r.get("applicable_setup"),
                    "confidence_1_10": r.get("confidence_1_10"),
                    "created_by": r.get("created_by"),
                    "created_at": (
                        r["created_at"].isoformat() if r.get("created_at") is not None else None
                    ),
                    # 0118:身份随行 —— 消费侧要能一眼看出是「真教训」还是「机器观察」
                    "status": r.get("status"),
                    "status_note": r.get("status_note"),
                }
            )
        if total_in_window is not None and total_in_window > len(out):
            out.append(
                {
                    "_row_kind": "truncated_by_limit",
                    "days_back": int(days_back or 0),
                    "rows_total": total_in_window,
                    "rows_returned": len(out),
                    "note": (
                        f"🔴 本行不是反思:窗内共 {total_in_window} 条,limit 只返最近 {len(out)} 条(created_at 倒序)。"
                        "**计数前剔除本行**;要看全量缩 days_back,或按 failure_pattern / domain / code 分批读。"
                    ),
                }
            )
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_query_reflections",
            root_cause=f"SELECT reflections failed: {e}",
        ) from e
    finally:
        conn.close()


def _unreflected_clusters(
    clusters_sql: str,
    count_sql: str,
    *,
    domain: str,
    cutoff: Any,
    limit: int,
) -> list[dict[str, Any]]:
    """(票×周)簇视图 · 按簇内 alpha 损失降序(DEC-173 收尾批 E · 消化节奏做进数据形状).

    每行附 `queue_total_decisions`(逐笔口径总量)与 `cluster_rank`,让调用方一眼看出
    「我在吃第几个簇 / 头部占多少」—— 不给这两个数,簇视图会被当成又一份长清单。
    """
    conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    try:
        with conn.cursor() as cur:
            cur.execute(clusters_sql, {"domain": domain, "cutoff": cutoff, "limit": limit})
            rows = [dict(r) for r in cur.fetchall()]
            total: int | None = None
            try:
                cur.execute(count_sql, {"domain": domain, "cutoff": cutoff})
                crow = cur.fetchone()
                total = int(crow["n"]) if crow else None
            except psycopg.Error:
                total = None
        out: list[dict[str, Any]] = []
        for i, r in enumerate(rows, 1):
            out.append(
                {
                    "cluster_rank": i,
                    "stock_code": r.get("stock_code"),
                    "stock_name": r.get("stock_name"),
                    "cluster_week": r.get("cluster_week"),
                    "n_decisions": int(r["n_decisions"]) if r.get("n_decisions") else 0,
                    "first_date": str(r["first_date"]) if r.get("first_date") else None,
                    "last_date": str(r["last_date"]) if r.get("last_date") else None,
                    "loss_sum": float(r["loss_sum"]) if r.get("loss_sum") is not None else None,
                    "avg_alpha": float(r["avg_alpha"]) if r.get("avg_alpha") is not None else None,
                    "worst_decision_id": (
                        str(r["worst_decision_id"]) if r.get("worst_decision_id") else None
                    ),
                    "queue_total_decisions": total,
                }
            )
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_query_unreflected_clusters",
            root_cause=f"SELECT unreflected clusters failed: {e}",
        ) from e
    finally:
        conn.close()


_T1_BASIS_KEYS: dict[str, str] = {
    # 🔴 `#1075` ②(2026-11-02):失败队列取的是 COALESCE(开盘入场尺 _x, 旧尺) —— 原句只写了旧尺,600178 −1.72 vs 旧尺 −7.81
    "t1_alpha_basis": (
        "decisions:先取开盘入场尺 t1_alpha_x(入场日开盘→入场日收盘 − 市值匹配基准);"
        "没有才退旧尺 t1_alpha(决策日收盘→T+1收盘 − 沪深300)"
    ),
    "t1_return_pct_basis": (
        "recommendation_outcomes:入场成交价(条件单=触发价)→入场后首个收盘 · 原始涨跌不减指数"
    ),
}


def query_unreflected_failures_pg(input_data: UnreflectedFailuresInput) -> list[dict[str, Any]]:
    """未反思失败决策清单 · 给 part C decision_learning_task LLM 概念化(1d · DEC-090).

    失败判据 = DEC-122 批3-4 方向分臂(SQL 走 reflections.UNREFLECTED_FAILED_SELECT_SQL
    单一真相 · DEC-110 C2 同手法 · 2026-06-11 治 MCP 旧判据漂移[失败宇宙 1 行 vs 176 行]):
    买入/持有臂 t5_alpha<-3 OR t20_alpha<0 · 卖出/减仓臂 t5_alpha>3 OR t20_alpha>0(卖飞)·
    补充臂 ro.win=false(LEFT JOIN · evening 口径保留)· phantom_purge 排除 ·
    NULL 未熟诚实跳过 · 排除已反思 · 按方向折算最差优先。

    ⚠️ DEC-213 §1.4(2026-09-03 · W4-B)· **卖出臂第二判据 = 回吐**:
    DEC-123 的卖侧 win 只判方向 ⇒ 「到过 135 卖在 110」在账上是 win(某股 XXXXXX ·
    峰→卖回吐 18pp · L7 F-01),旧卖出臂(卖飞)结构上永远捞不到它。现加:同周期
    `exit_quality_daily.giveback_pct >= reflections.GIVEBACK_FAILURE_PCT`(= 基线均值 12.7)
    也算失败并入队,排序键与簇 loss_sum 同批也看回吐(否则它进得来却永远排队尾)。
    返回体多一键 `exit_giveback_pct`(进队理由 · NULL = 对不上周期或没算出)。
    own-connect bubble error(连接/错误契约与 db 层 pool 版相反 · 各守各的)。纯 SQL 无 LLM(红线 8)。
    """
    # SQL 单一真相 · 函数内 import(镜像 record_decision.py REFLECTION_INSERT_SQL 先例)
    from src.db.reflections import (
        UNREFLECTED_FAILED_CLUSTERS_SQL,
        UNREFLECTED_FAILED_COUNT_SQL,
        UNREFLECTED_FAILED_SELECT_SQL,
    )

    cutoff = datetime.now(UTC) - timedelta(days=input_data.days_back)
    if input_data.group_by_cluster:
        return _unreflected_clusters(
            UNREFLECTED_FAILED_CLUSTERS_SQL,
            UNREFLECTED_FAILED_COUNT_SQL,
            domain=input_data.domain,
            cutoff=cutoff,
            limit=input_data.limit,
        )

    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            # ⚠️ 必须原样传常量(勿 f-string/format 包装)· 单测以对象同一性 is 断言防漂移
            cur.execute(
                UNREFLECTED_FAILED_SELECT_SQL,
                {
                    "domain": input_data.domain,
                    "cutoff": cutoff,
                    "limit": input_data.limit,
                },
            )
            rows = cur.fetchall()
            # DEC-173 批4 F2:队列真实总量(LIMIT 之外)· 同 WHERE 单一真相
            total: int | None = None
            try:
                cur.execute(
                    UNREFLECTED_FAILED_COUNT_SQL,
                    {"domain": input_data.domain, "cutoff": cutoff},
                )
                crow = cur.fetchone()
                total = int(crow["n"]) if crow else None
            except psycopg.Error:  # 计数失败不许把主清单带崩(如实不报总量)
                total = None
        out = [
            {
                "decision_id": (
                    str(r["decision_id"]) if r.get("decision_id") is not None else None
                ),
                "stock_code": r.get("stock_code"),
                "stock_name": r.get("stock_name"),
                "decision_date": (
                    r["decision_date"].isoformat() if r.get("decision_date") is not None else None
                ),
                "confidence": r.get("confidence"),
                "domain": r.get("domain"),
                "candidate_source": r.get("candidate_source"),
                "win": r.get("win"),
                # DEC-122 批3-4 · 主臂 alpha 三键(失败原因可见 · LLM 反思素材)
                "t1_alpha": (float(r["t1_alpha"]) if r.get("t1_alpha") is not None else None),
                "t5_alpha": (float(r["t5_alpha"]) if r.get("t5_alpha") is not None else None),
                "t20_alpha": (float(r["t20_alpha"]) if r.get("t20_alpha") is not None else None),
                "t1_return_pct": (
                    float(r["t1_return_pct"]) if r.get("t1_return_pct") is not None else None
                ),
                "t20_return_pct": (
                    float(r["t20_return_pct"]) if r.get("t20_return_pct") is not None else None
                ),
                "outcome_date": (
                    r["outcome_date"].isoformat() if r.get("outcome_date") is not None else None
                ),
                # ⚠️ DEC-213 §1.4(2026-09-03 · W4-B)· 卖出臂第二判据的读数 = **进队理由**。
                # 没有它,LLM 看到的是一条「方向判对」的卖出,不知道自己为什么被叫来写教训。
                # 🔴 本 dict 是**显式建的** ⇒ SQL 多返一列不会自动到这里(铁律 36.2)。
                "exit_giveback_pct": (
                    float(r["exit_giveback_pct"])
                    if r.get("exit_giveback_pct") is not None
                    else None
                ),
                # `#1075` ②:腿被庭 court_dispose 撤过(没成交过 · 教训归判断)
                "legs_court_disposed": bool(r.get("legs_court_disposed")),
                # 🔴 `#773` ③ · t1_return_pct 非空的行随行声明两个 t1 的口径(只有这时两数会被并排念)
                **(_T1_BASIS_KEYS if r.get("t1_return_pct") is not None else {}),
            }
            for r in rows
        ]
        # ⚠️ DEC-173 批4 F2(2026-08-08)· **禁止静默截断**:队列真实 717 条,limit 上限只有 200,
        # 旧返回体里没有任何字段说得出「后面还有多少」⇒ 拿到 200 条的人会当成全部,
        # 积压永远看不见(ISSUE-M 那两条就是这么沉底的)。诊断行 is_diagnostic=True 机器可辨。
        if total is not None and total > len(out):
            out.append(
                {
                    "is_diagnostic": True,
                    "result_kind": "truncated_by_limit",
                    "unreflected_total": total,
                    "shown_n": len(out),
                    "note": (
                        f"【队列诊断 · 非决策行】窗内未反思失败共 **{total}** 条,本次只返 {len(out)} 条"
                        f"(limit={input_data.limit})。排序 = 方向折算后 t5/t20 **取更差的那个**"
                        "(DEC-173 批4:旧排序只看 t5,「当时看着对、后来死掉」那类会被系统性排到队尾 ——"
                        "600877 电科芯片 t5 +8.07 / t20 −23.64 曾排 701/717)。"
                    ),
                }
            )
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_query_unreflected_failures",
            root_cause=f"SELECT unreflected failures failed: {e}",
        ) from e
    finally:
        conn.close()


# ────────────────────────────────────────────────────────────
# query_r4_divergence · 判断链翻转检测(工具名为历史契约 · DEC-092 立 · v6-C N1 语义治本)
# ────────────────────────────────────────────────────────────
#
# 现役语义(2026-08-27 v6-C N1):对系统判断链行(source='scheduled_task' · 非 execution)做
# ① 同日段间翻转(时间序 · 任务名无关)② 跨日同票翻烙饼计数 ③ 拍板⑤止损单向下移隐性翻转。
# 「R4 三阶段」概念随 v3 退役——工具名 query_r4_divergence 保留是对外契约(spec/skill 引用面),
# 内部不再按 task_id 名单过滤(那正是恒零病根:名单钉死 4 个 07-31 退役名近月假绿)。
# σ/一致性阈值复用 src.funnel 权威常量(SIGMA_THRESHOLD=2.5 / UNANIMITY_THRESHOLD=0.6)·
# DEC-065 钦定单一源 · "不允许凭感觉降阈值" · 不私有复制防漂移(code-review MEDIUM-1 治本)


def _compute_r4_divergence(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    """R4 round 投票 σ/分歧(纯算法 · 镜像 funnel_jobs._aggregate_consensus 钦定阈值).

    rounds: [{judgment, confidence}] · len ≥ 2(caller 保证)。
    high = σ≥2.5 OR 一致性<0.6(master_plan 20.4.2 R9 例外段阈值)· evening informational 用(拍板-2)。
    """
    if len(rounds) < 2:
        raise ValueError(f"rounds 数量不足算 σ:{len(rounds)} < 2")
    judgments = [str(r["judgment"]) for r in rounds]
    confidences = [float(r["confidence"]) for r in rounds]
    judgment_vote = max(set(judgments), key=judgments.count)
    unanimity = judgments.count(judgment_vote) / len(judgments)
    sigma = statistics.stdev(confidences) if len(confidences) > 1 else 0.0
    mean_conf = statistics.mean(confidences)
    high = sigma >= SIGMA_THRESHOLD or unanimity < UNANIMITY_THRESHOLD
    note = (
        f"高分歧(σ={sigma:.1f}≥{SIGMA_THRESHOLD} 或 一致性={unanimity:.0%}<{UNANIMITY_THRESHOLD:.0%})· "
        "evening 综合时谨慎/降信心 · 不自动 skip(informational · 你最终拍板)"
        if high
        else f"低分歧(σ={sigma:.1f} · 一致性={unanimity:.0%})· 3 round 收敛 · evening 正常综合"
    )
    return {
        "judgment_vote": judgment_vote,
        "judgment_unanimity": round(unanimity, 2),
        "sigma": round(sigma, 2),
        "mean_confidence": round(mean_conf, 2),
        "divergence_level": "high" if high else "low",
        "divergence_note": note,
    }


# 🔴 v6-C N1(2026-08-27)· 恒零病根治:旧版此处钉死 4 个 07-31 退役 task_id
#   (r4_early_scan/r4_consensus/r4_final/evening_recommendation)⇒ 切换后 SQL 恒空、
#   拍板⑤止损下移/跨日翻转检测器恒零、哨兵每天收假绿近一月(@08-27 实测:窗内
#   daily_council 135 行被滤光)。治本 = **不再按 task_id 名单过滤**——判断链行走语义
#   口径(source='scheduled_task' ∧ confidence 非空 ∧ 非 execution),任务改名/增删不再杀死检测器。
#   同日链尾/阶段序一律按 created_at 时间序(任务名无关);任务名仅剩两处 legacy 判据:
#   `_FINAL_RULING_TASK_IDS`(dropped_before_final 用 · daily_council 名 v6 沿用,决策链
#   task_id 历史连续)与历史早段名(递进链概念随 v3 退役,仅历史窗口有效)。
_FINAL_RULING_TASK_IDS = ("daily_council", "r4_final")  # r4_final = 07-31 前历史窗兼容
_LEGACY_EARLY_STAGE_TASK_IDS = ("r4_early_scan", "r4_consensus")  # 仅历史行有 dropped 语义
# ⚠️ DEC-146(2026-06-21)· 退出臂 = 卖侧单一真相 src.db.action_semantics(6 项含 residual ·
#   跨管线收敛 · 翻转检测买入臂↔exit臂 · 不再本文件硬写字面量 · 详 DEC-146)
_R4_EXIT_JUDGMENTS = SELL_SIDE_ACTION_SET


def _row_time_key(r: dict[str, Any], fallback_idx: int) -> tuple[int, Any]:
    """行时间序 key(created_at 优先 · 缺则按输入序 · SQL 按 created_at DESC 入 ⇒ idx 小=晚写).

    v6-C N1:阶段序/链尾从「task_id 硬序表」改「写入时间序」——任务改名不再破序。
    返回 (0, created_at) 或 (1, -idx):有 created_at 的行之间按时间比,缺失行按输入序比
    (mock/旧契约兼容 · 两类混排时带时间戳的行排前——实际 SQL 行恒有 created_at,混排只在 mock)。
    """
    ca = r.get("created_at")
    if ca is not None:
        return (0, ca)
    return (1, -fallback_idx)


def _compute_r4_per_candidate(all_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 stock_code 分组算同日段间翻转(纯函数可单测 · 红线 8 · DEC-122 STEP3-F1 立)

    翻转判定(批6-6 钦定语义不变):同股在同日 ≥2 段出现且 ① 判断方向反转(买入臂↔exit臂)
    或 ② confidence 变动 ≥3。

    v6-C N1(2026-08-27)语义治本:段序从「r4 三阶段硬序表」改 **created_at 时间序**
    (任务名无关 · v6 同日链 = sentinel 06:15 → endgame_plan 14:00 → daily_council 23:00+,
    任何现役/未来任务自动入序)。dropped_before_final = **递进链 legacy 概念**(早段 top 在
    final 缺席 = 降级信号):仅当行含 v3 早段任务名时有意义,v6 行结构性恒 False
    (v6 无候选递进链 · 消费方兼容保留字段,勿当活信号读)。
    """
    by_code: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for idx, r in enumerate(all_rows):
        code = r.get("stock_code")
        if code:
            by_code.setdefault(str(code), []).append((idx, r))
    out: list[dict[str, Any]] = []
    for code, idx_rows in sorted(by_code.items()):
        ordered = sorted(idx_rows, key=lambda p: _row_time_key(p[1], p[0]))
        rows = [r for _, r in ordered]
        stages = [str(r["task_id"]) for r in rows]
        judgments = [str(r["judgment"]) for r in rows]
        confs = [float(r["confidence"]) for r in rows]
        flip = False
        flip_reasons: list[str] = []
        if len(rows) >= 2:
            arms = [j in _R4_EXIT_JUDGMENTS for j in judgments]
            if len(set(arms)) > 1:
                flip = True
                flip_reasons.append(f"方向反转:{'→'.join(judgments)}")
            if max(confs) - min(confs) >= 3:
                flip = True
                flip_reasons.append(f"conf 变动 ≥3:{'→'.join(str(c) for c in confs)}")
        # dropped = legacy 递进链判据:v3 早段名出现但终裁缺席(v6 行两个条件都不含早段名 ⇒ 恒 False)
        dropped = not any(s in _FINAL_RULING_TASK_IDS for s in stages) and any(
            s in _LEGACY_EARLY_STAGE_TASK_IDS for s in stages
        )
        out.append(
            {
                "stock_code": code,
                "stock_name": next(
                    (str(r["stock_name"]) for r in rows if r.get("stock_name")), None
                ),
                "stages_seen": stages,
                "judgments": judgments,
                "confidences": confs,
                "flip": flip,
                "flip_reasons": flip_reasons,
                "dropped_before_final": dropped,
            }
        )
    return out


def _row_decision_date(r: dict[str, Any], fallback: date) -> date:
    """行 decision_date → date(向后兼容:无该键[旧 mock/契约]→ fallback · 归当日)."""
    dd = r.get("decision_date")
    if dd is None:
        return fallback
    if isinstance(dd, date) and not isinstance(dd, datetime):
        return dd
    if isinstance(dd, datetime):
        return dd.date()
    try:
        return date.fromisoformat(str(dd)[:10])
    except ValueError:
        return fallback


def _compute_cross_day_flips(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """DEC-161 C3.4 · 跨日同票方向翻转计数(纯函数可单测 · 治翻烙饼/仪器盲区).

    rows:判断链决策行(含 decision_date/stock_code/judgment)· 多日回溯窗。
    每 code 每日取『链尾结论』——v6-C N1(2026-08-27):链尾从 task_id 硬序表改
    **created_at 时间序**(当日最后写入的判断 = 当日结论;任务名无关,改名/增删不破序)·
    相邻出现日买入臂↔exit臂反转计 1 次翻转。仅返回 flip_count ≥1 的 code(翻烙饼者)。
    返回 [{stock_code, stock_name, days_seen, daily_judgments, flip_count, flip_dates}]。
    """
    by_code: dict[str, dict[str, tuple[tuple[int, Any], str]]] = {}
    names: dict[str, str] = {}
    for idx, r in enumerate(rows):
        code = r.get("stock_code")
        dd = r.get("decision_date")
        if not code or dd is None:
            continue
        code = str(code)
        d_iso = dd.isoformat() if hasattr(dd, "isoformat") else str(dd)[:10]
        tk = _row_time_key(r, idx)
        day_map = by_code.setdefault(code, {})
        prev = day_map.get(d_iso)
        if prev is None or tk >= prev[0]:  # 同日取链尾(时间序最大 = 最后写入)
            day_map[d_iso] = (tk, str(r.get("judgment")))
        if r.get("stock_name"):
            names.setdefault(code, str(r["stock_name"]))
    out: list[dict[str, Any]] = []
    for code, day_map in sorted(by_code.items()):
        dates = sorted(day_map.keys())
        if len(dates) < 2:
            continue
        flip_count = 0
        flip_dates: list[str] = []
        prev_arm: bool | None = None
        for d_iso in dates:
            arm = day_map[d_iso][1] in _R4_EXIT_JUDGMENTS
            if prev_arm is not None and arm != prev_arm:
                flip_count += 1
                flip_dates.append(d_iso)
            prev_arm = arm
        if flip_count >= 1:
            out.append(
                {
                    "stock_code": code,
                    "stock_name": names.get(code),
                    "days_seen": dates,
                    "daily_judgments": [day_map[d][1] for d in dates],
                    "flip_count": flip_count,
                    "flip_dates": flip_dates,
                }
            )
    return out


_STOP_EROSION_PCT = 0.10  # 拍板⑤(2026-07-23)· 同码连续下注单 stop 自峰值单向下移 ≥10% = 隐性翻转


def _compute_stop_erosion(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """拍板⑤(2026-07-23 FIX-22 · A22-P2-4)· 同码连续下注单止损单向下移计分(纯函数可单测).

    背景:600183 三张连续下注单 stop 143.9→132.29→117(累计 −18.69%)· 方向标签「稳定」
    假象下认输线连续下挪不受任何闸约束(Agent E 已抓「未计分隐性翻转」)。
    判据:同 code 的 buy/conditional_buy 行按日排序 · stop 相对**窗内运行峰值**回落 ≥10%
    (累计口径 · 抓慢性阴跌型下修;单步 ≥10% 天然被累计覆盖)→ 记隐性翻转一次。
    返回 [{stock_code, stock_name, stop_path, peak_stop, low_stop, drop_pct, dates}]。
    """
    bet_rows = [
        r
        for r in rows
        if str(r.get("judgment")) in ("buy", "conditional_buy")
        and r.get("stop_loss_trigger") is not None
        and r.get("stock_code")
    ]
    by_code: dict[str, list[tuple[str, float]]] = {}
    names: dict[str, str] = {}
    for r in bet_rows:
        code = str(r["stock_code"])
        dd = r.get("decision_date")
        if dd is None:
            continue
        d_iso = dd.isoformat() if hasattr(dd, "isoformat") else str(dd)[:10]
        try:
            stop = float(r["stop_loss_trigger"])
        except (TypeError, ValueError):
            continue
        by_code.setdefault(code, []).append((d_iso, stop))
        if r.get("stock_name"):
            names.setdefault(code, str(r["stock_name"]))
    out: list[dict[str, Any]] = []
    for code, pairs in sorted(by_code.items()):
        # 同日多张取当日最后一张(列表按 created_at DESC 入 · 反转成时间正序后同日后写覆盖)
        day_last: dict[str, float] = {}
        for d_iso, stop in reversed(pairs):
            day_last[d_iso] = stop
        dates = sorted(day_last.keys())
        if len(dates) < 2:
            continue
        peak = None
        low_after_peak = None
        for d_iso in dates:
            s = day_last[d_iso]
            if peak is None or s > peak:
                peak = s
                low_after_peak = s
            elif low_after_peak is None or s < low_after_peak:
                low_after_peak = s
        if not peak or low_after_peak is None or peak <= 0:
            continue
        drop = (peak - low_after_peak) / peak
        if drop >= _STOP_EROSION_PCT:
            out.append(
                {
                    "stock_code": code,
                    "stock_name": names.get(code),
                    "stop_path": [day_last[d] for d in dates],
                    "peak_stop": peak,
                    "low_stop": low_after_peak,
                    "drop_pct": round(drop * 100, 2),
                    "dates": dates,
                }
            )
    return out


def query_r4_divergence_pg(input_data: R4DivergenceInput) -> dict[str, Any]:
    """读 PG decisions 判断链行 → 同日段间翻转 + 跨日翻烙饼 + 止损下移计分(v6-C N1 语义).

    own-connect bubble error(批 4 契约)· <2 段 → available=False(单段日常态 ·
    cross_day_flips/stop_erosion 照返)· 纯读无 LLM(红线 8)。
    v6-C N1(2026-08-27)恒零病根治:行选取从「task_id 硬名单」改语义口径
    (source='scheduled_task' ∧ confidence 非空 ∧ 非 execution),段序/链尾按 created_at
    时间序——任务改名/增删不再杀死检测器(旧名单钉死 4 个 07-31 退役名 ⇒ 假绿近一月)。
    ⚠️ DEC-122 复审 STEP3-F1(2026-06-10)结构保留:返回当日全部判断行(含 stock_code)
    + per_candidate 分组翻转标记(per-候选翻转可执行)。
    数据边界(诚实声明):R4 各轮通常只 record top 候选(R4_CONSENSUS_BODY §4.2)→
    per_candidate 覆盖 = 进过 record_decision 的候选;全候选细粒度对照走 query_intraday
    三阶段素材卡。rounds(每轮最新 1 行)+ σ 保留向后兼容(对递进链 ≈ 恒一致 · 口径已降级)。
    """
    target = date.fromisoformat(input_data.date) if input_data.date else today_cn()
    window_start = target - timedelta(days=input_data.lookback_days)
    # ⚠️ decisions 表无 stock_name 列(复审后真调 MCP 抓到 · mock 单测拦不住列名)·
    # name 走 stocks LEFT JOIN(铁律12 name 真核同源)
    # 🔴 v6-C N1(2026-08-27)恒零病根治:旧 SQL `task_id IN (4 个 07-31 退役名)` ⇒ 切换后
    #   恒空、拍板⑤检测器假绿近一月。改**语义口径**不点名单:系统判断链行 =
    #   source='scheduled_task'(人工侧 user_dialogue/live_trading 不进翻转检测 · 原语义不变)
    #   ∧ confidence 非空(execution 豁免行五件套落 NULL · DEC-163 Q2b)
    #   ∧ decision_class 非 execution(防御双保险 · 成交事实回报不是判断)。
    #   任务改名/增删自动纳入,检测器不再随任务拓扑死亡。
    # 2026-07-23 FIX-22(拍板⑤)· +stop_loss_trigger(止损单向下移隐性翻转计分输入)
    sql = (
        "SELECT d.task_id, d.stock_code, s.name AS stock_name, "
        "       d.action_type::text AS judgment, d.confidence, d.created_at, "
        "       d.stop_loss_trigger, "
        "       d.decision_date::date AS decision_date "
        "FROM decisions d "
        "LEFT JOIN stocks s ON s.code = d.stock_code "
        "WHERE d.source = 'scheduled_task' "
        "  AND COALESCE(d.decision_class, '') <> 'execution' "
        "  AND d.voided_at IS NULL "
        "  AND d.decision_date::date >= %(window_start)s "
        "  AND d.decision_date::date <= %(date)s "
        "  AND d.confidence IS NOT NULL "
        "ORDER BY d.task_id, d.created_at DESC"
    )
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(sql, {"date": target, "window_start": window_start})
            all_rows = cur.fetchall()
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_query_r4_divergence",
            root_cause=f"SELECT r4 rounds failed: {e}",
        ) from e
    finally:
        conn.close()

    all_rows = [
        r for r in all_rows if r.get("judgment") is not None and r.get("confidence") is not None
    ]
    # 当日行(向后兼容:无 decision_date 键的旧 mock/契约 → 归当日)· per_candidate 同日翻转 + σ 用
    today_rows = [r for r in all_rows if _row_decision_date(r, target) == target]
    # rounds = 当日各判断任务链尾行(每 task 最新 1 行 · SQL 序 task_id, created_at DESC ⇒
    #   每 task 首行即链尾)· v6-C N1:不再限 R4 三阶段名——v6 同日链(sentinel 06:15 /
    #   endgame_plan 14:00 / daily_council 23:00+)任何 ≥2 段成立即算段间 σ · 展示按时间正序
    seen_tasks: set[str] = set()
    round_rows: list[tuple[int, dict[str, Any]]] = []
    for idx, r in enumerate(today_rows):
        t = str(r["task_id"])
        if t in seen_tasks:
            continue
        seen_tasks.add(t)
        round_rows.append((idx, r))
    round_rows.sort(key=lambda p: _row_time_key(p[1], p[0]))
    rounds: list[dict[str, Any]] = [
        {
            "task_id": str(r["task_id"]),
            "stock_code": str(r["stock_code"]) if r.get("stock_code") else None,
            "judgment": str(r["judgment"]),
            "confidence": float(r["confidence"]),
        }
        for _, r in round_rows
    ]
    per_candidate = _compute_r4_per_candidate(today_rows)  # 同日段间翻转(时间序)
    flips = [c for c in per_candidate if c["flip"] or c["dropped_before_final"]]
    cross_day_flips = _compute_cross_day_flips(all_rows)  # 回溯窗跨日同票翻转计数
    # ⭐ 拍板⑤(2026-07-23 FIX-22 · A22-P2-4)· 止损单向下移 ≥10% = 隐性翻转 · 并入跨日计分
    stop_erosion = _compute_stop_erosion(all_rows)
    if stop_erosion:
        by_code_flip = {str(c["stock_code"]): c for c in cross_day_flips}
        for er in stop_erosion:
            note = (
                f"隐性翻转:止损自峰值单向下移 {er['drop_pct']}%"
                f"({er['peak_stop']}→{er['low_stop']})≥10% · "
                "下一张同码下注单强制附 disconfirming_evidence(拍板⑤ · 认输线下挪必显式重裁决)"
            )
            hit = by_code_flip.get(str(er["stock_code"]))
            if hit is not None:
                hit["flip_count"] = int(hit.get("flip_count", 0)) + 1
                hit["stop_erosion"] = er
                hit["stop_erosion_note"] = note
            else:
                cross_day_flips.append(
                    {
                        "stock_code": er["stock_code"],
                        "stock_name": er.get("stock_name"),
                        "days_seen": er["dates"],
                        "daily_judgments": [],
                        "flip_count": 1,
                        "flip_dates": [er["dates"][-1]],
                        "stop_erosion": er,
                        "stop_erosion_note": note,
                    }
                )
    cross_day_note = (
        f"{len(cross_day_flips)} 只近 {input_data.lookback_days} 日跨日翻烙饼(方向反复"
        f"{' · 含 ' + str(len(stop_erosion)) + ' 只止损单向下移隐性翻转[拍板⑤]' if stop_erosion else ''}) · "
        "重复翻转 = 摆动/无锚证据 · 校准与仓位应折价"
        if cross_day_flips
        else f"近 {input_data.lookback_days} 日无跨日同票方向翻转(结构稳定 · 含止损下移计分[拍板⑤]零命中)"
    )
    if len(rounds) < 2:
        return {
            "available": False,
            "rounds_found": len(rounds),
            "date": target.isoformat(),
            "rounds": rounds,
            "per_candidate": per_candidate,
            "cross_day_flips": cross_day_flips,
            "cross_day_flip_note": cross_day_note,
            "reason": (
                f"当日判断链仅 {len(rounds)} 段有决策(段间 σ 需 ≥2 段:如 endgame_plan 尾盘 + "
                "daily_council 晚庭)· 单段日属常态,跨日翻转/止损下移计分(cross_day_flips)不受影响"
            ),
        }
    result = _compute_r4_divergence(rounds)
    return {
        "available": True,
        "rounds_found": len(rounds),
        "date": target.isoformat(),
        "rounds": rounds,
        "per_candidate": per_candidate,
        "stage_flips": flips,
        "stage_flip_note": (
            "翻转/降级候选需显式审视理由(新证据?反方挑战?数据修正?)· "
            "无翻转 = 递进正常(结构性一致非加分信息 · 批6-6)"
            if flips
            else "无阶段间翻转/降级(递进正常 · 非加分信息)"
        ),
        "cross_day_flips": cross_day_flips,
        "cross_day_flip_note": cross_day_note,
        **result,
    }


#: 分层胜率 tN 窗 → 交易日数(只给成熟日提示用 · `promise` 逐笔窗长不同 ⇒ 不给)
_STRATA_TN_DAYS: dict[str, int] = {"t1": 1, "t5": 5, "t20": 20}

_WINRATE_STRATA_COLS = (
    "score_date, stratum_dim, stratum_value, tn_field, sample_n, matured_n, "
    # 🔴 `population` 必须在投影里(0229 · #369):不返它,'all' 与 'buy_side' 两面的行
    #    在返回体里长得一模一样,而 2026-09-08 实测它们的结论**相反**
    #    (pre5 桶差:all 1.87pp ⇒ NOT_SUPPORTED · buy_side 23.62pp ⇒ SUPPORTED)。
    # 2026-09-23 周会 §5.6 ②:`n_eff`(有效独立样本 · 同日同簇折减)必须随行返回 —— 周会 §4 ① 幅度可信度靠它
    # DEC-259 · `data_era` 同理必须随行返回:默认 post_0917,但读的人要能一眼看出这一行是哪一段的
    "win_n, win_rate_pct, avg_alpha, best_alpha, worst_alpha, insufficient, population, n_eff, data_era, "
    # 🔴 DEC-272 ④⑤(0288):新尺八列(开盘入场 · 市值匹配)—— 有值即为本行主读数,旧尺挪进 `legacy`
    "matured_n_x, win_n_x, win_rate_pct_x, avg_alpha_x, best_alpha_x, worst_alpha_x, n_eff_x, insufficient_x"
)
#: 主读数 ← 新尺 的键映射(DEC-272 ④⑤);0288 前的快照没有新尺 ⇒ 整行退回旧尺并标 `yardstick`
_STRATA_X_MAP: dict[str, str] = {
    "matured_n": "matured_n_x",
    "win_n": "win_n_x",
    "win_rate_pct": "win_rate_pct_x",
    "avg_alpha": "avg_alpha_x",
    "best_alpha": "best_alpha_x",
    "worst_alpha": "worst_alpha_x",
    "n_eff": "n_eff_x",
    "insufficient": "insufficient_x",
}
STRATA_YARDSTICK_X = "开盘入场 · 市值匹配超额(DEC-272 ④⑤)"
STRATA_YARDSTICK_LEGACY = "决策日收盘起算 · 减沪深300(旧尺 · 0288 前的快照只有它)"


def strata_primary(row: dict[str, Any]) -> dict[str, Any]:
    """把一行分层读数换成主口径:新尺有值(`matured_n_x` 非空)⇒ 主键取新尺、旧尺进 `legacy`;否则原样 + 标旧尺."""
    d = dict(row)
    if d.get("matured_n_x") is None:
        d["yardstick"] = STRATA_YARDSTICK_LEGACY
        for k in _STRATA_X_MAP.values():
            d.pop(k, None)
        return d
    d["legacy"] = {k: d.get(k) for k in _STRATA_X_MAP}
    for k, kx in _STRATA_X_MAP.items():
        d[k] = d.pop(kx)
    d["yardstick"] = STRATA_YARDSTICK_X
    return d


def _strata_maturity_hint(
    tn: str, first_x: Any, first_legacy: Any, score_date: str | None, asked: str
) -> str:
    """默认纪元某 tN 一格都没成熟时的一句读法(纯函数 · `#1009` ④ · 评审 ①②)· 判「过期」按较早的新尺日期."""
    head = (
        f"本纪元(庭日 ≥ {ERA_BOUNDARY_COURT_DAY.isoformat()}){tn} 一格都还没成熟:首批 T+{_STRATA_TN_DAYS[tn]} 收盘"
        f" 新尺 {first_x.isoformat()}"
        + (f" / 旧尺 {first_legacy.isoformat()}" if first_legacy else "")
    )
    if score_date is None:
        if asked >= first_x.isoformat():
            return (
                head
                + f" · ⚠️ 已过首批成熟日({asked})仍无分层行 ⇒ 不是到期问题,查写侧(16:15 分层作业 / 纪元分段)"
            )
        return head + " · 当天 16:15 那批分层胜率起才有数 —— 空表不是没数据源"
    if score_date >= first_x.isoformat():
        return (
            head
            + f" · ⚠️ 计算日 {score_date} 已过首批成熟日仍全 0 ⇒ 不是到期问题,查回填(16:00 T+N)/ 分层作业"
        )
    return (
        head + " · 当天 16:15 那批分层胜率起才有数 —— 空表不是没数据源;要看老序列传 data_era='all'"
    )


def query_winrate_strata_pg(input_data: WinrateStrataInput) -> dict[str, Any]:
    """读 decision_winrate_strata 分层胜率 + 派生 edge 证伪判决(DEC-109 Phase 5).

    own-connect bubble error(L6 抛 ToolError 不裸返 [])· 始终取全维度算 verdict
    (跨维度需要)· stratum_dim 过滤只作用于返回的 strata 列表。
    数值列 Decimal → float(LLM 友好)· 空表 → strata=[] + verdict insufficient_data(诚实非伪造)。
    """
    target = date.fromisoformat(input_data.score_date) if input_data.score_date else None
    sql = (
        f"SELECT {_WINRATE_STRATA_COLS} FROM decision_winrate_strata "
        "WHERE tn_field = %(tn)s "
        "  AND population = %(pop)s "
        "  AND data_era = %(era)s "
        "  AND score_date = COALESCE("
        "      %(sd)s, (SELECT MAX(score_date) FROM decision_winrate_strata)) "
        "ORDER BY stratum_dim, stratum_value"
    )
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                {
                    "tn": input_data.tn_field,
                    "sd": target,
                    "pop": input_data.population,
                    "era": input_data.data_era,
                },
            )
            raw = cur.fetchall()
            first_mature = first_mature_legacy = None
            n_days = _STRATA_TN_DAYS.get(input_data.tn_field)
            if (
                input_data.data_era == "post_0917"
                and n_days
                and not any(
                    (r.get("matured_n") or 0) > 0 or (r.get("matured_n_x") or 0) > 0 for r in raw
                )
            ):
                # 庭日 ≥ 起点的夜里决策北京次日凌晨落档 ⇒ 基准 = 起点后首个交易日收盘 · T+N = 其后第 N 个交易日
                cur.execute(
                    "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date > %(b)s "
                    "ORDER BY trade_date LIMIT %(n)s",
                    {"b": ERA_BOUNDARY_COURT_DAY, "n": n_days + 1},
                )
                cal = [r["trade_date"] for r in cur.fetchall()]
                # 新尺(主读数 · `open_entry` 入场日算第 1 根)= 基准后第 N 个交易日;旧尺 = 基准收盘后第 N 个交易日(晚一天)
                first_mature = cal[n_days - 1] if len(cal) >= n_days else None
                first_mature_legacy = cal[n_days] if len(cal) > n_days else None
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/query-decisions",
            operation="pg_query_winrate_strata",
            root_cause=f"SELECT winrate_strata failed: {e}",
        ) from e
    finally:
        conn.close()

    def _num(v: Any) -> Any:
        return float(v) if isinstance(v, _decimal.Decimal) else v

    all_rows: list[dict[str, Any]] = []
    legacy_rows: list[dict[str, Any]] = []
    for r in raw:
        d = dict(r)
        for k in (
            "win_rate_pct",
            "avg_alpha",
            "best_alpha",
            "worst_alpha",
            "n_eff",
            "win_rate_pct_x",
            "avg_alpha_x",
            "best_alpha_x",
            "worst_alpha_x",
            "n_eff_x",
        ):
            d[k] = _num(d.get(k))
        if isinstance(d.get("score_date"), (date, datetime)) or hasattr(
            d.get("score_date"), "isoformat"
        ):
            d["score_date"] = d["score_date"].isoformat()
        legacy_rows.append({k: v for k, v in d.items() if not k.endswith("_x")})
        all_rows.append(strata_primary(d))

    verdicts = derive_edge_verdicts(all_rows)
    verdicts_legacy = derive_edge_verdicts(legacy_rows)
    shown = (
        [r for r in all_rows if r["stratum_dim"] == input_data.stratum_dim]
        if input_data.stratum_dim
        else all_rows
    )
    return {
        "tn_field": input_data.tn_field,
        "score_date": all_rows[0]["score_date"] if all_rows else None,
        "strata_count": len(shown),
        "strata": shown,
        "verdicts": verdicts,
        # DEC-272 ④⑤:主读数 = 新尺(行级 `yardstick` 标明本行用的哪把尺);旧尺判决并排,修前修后一起念(DEC-259)
        "verdicts_legacy": verdicts_legacy,
        "yardstick": (
            STRATA_YARDSTICK_X
            if any(r.get("yardstick") == STRATA_YARDSTICK_X for r in all_rows)
            else STRATA_YARDSTICK_LEGACY
        ),
        # `#714`(2026-09-21):人群面口径写进返回体 —— 09-18 起分母是 DEC-232「观察」(账户×票×沪日×方向×系统/人工
        #   末版代表),此前按行;两期 sample_n / matured_n 因此不可直接相减(101→83 那 18 行是被折叠的改判行,
        #   不是被裁掉的输家)。读方看到这一行就不会把口径切换念成「证据加强」。
        "population_basis": (
            "DEC-232 decision_observations(末版代表 · 分母=观察)· 2026-09-18 起;"
            "score_date < 2026-09-18 的快照按行 ⇒ 跨 09-18 的 sample_n / matured_n 不同比"
        ),
        "maturity_note": (
            "证伪判决需 4-6 周数据成熟(t20 尤甚)· insufficient=True 的层胜率=NULL 诚实标 · "
            "edge_falsified 表示早期/龙头早期当前并不更高(如实记录 · 非系统 bug)"
        ),
        # 周会 `#1009` ④(2026-10-25):默认纪元某 tN 全 0 时读方把空表当「没数据源」⇒ 说清是还没到期、哪天起有;
        #   评审 2026-10-26 ①②:新尺(主读数)比旧尺早一天成熟 · 已过首批成熟日仍全 0 / 仍无行 ⇒ 改说「不是到期问题」
        **(
            {
                "maturity_hint": _strata_maturity_hint(
                    input_data.tn_field,
                    first_mature,
                    first_mature_legacy,
                    str(all_rows[0]["score_date"]) if all_rows else None,
                    (target or today_cn()).isoformat(),
                )
            }
            if first_mature
            else {}
        ),
    }


# ────────────────────────────────────────────────────────────
# 4 · MCP server 真核构建
# ────────────────────────────────────────────────────────────


def register_query_decisions_tools(server: FastMCP) -> None:
    """构建 query-decisions-mcp · 注册 query_decisions + query_decision_aggregates + health_ping."""

    @server.tool(
        name="query_decisions",
        description=(
            "查询 PG decisions 表 · D8.4 历史决策对照 · 各 cluster 历史对照步 + review-attribution 月度审计真用。"
            " ⭐ DEC-243(2026-09-25):庭前机械预裁行(source='mechanical' · task_id='court_prerank' · 每夜 100~200 行 observe ·"
            " 是上桌名单不是判断)默认**排除**;要读传 include_mechanical=true 或 task_id='court_prerank'。"
            " stock_code 6 位股票代码(stocks domain · 走 stock_code 字段)。"
            " symbol 期货代码(commodity_futures/lh_pig domain · 走 source_chain.symbol JSONB)。"
            " domain ∈ {stocks/commodity_futures/lh_pig} · 不指定真核全表查。"
            " action_type ∈ {buy/sell/reduce_30/reduce_50/residual/clear/hold/switch/short_sell/"
            "cover_short/phantom_purge/conditional_buy[DEC-128 N4 条件买独立]} · PG enum 12 值。"
            " days_back 回溯天数(默认 90 · 最大 730)。"
            " min_confidence 最低 confidence(1-10 · None 不过滤)。"
            " limit 返回条数(默认 20 · 最大 200)。"
            " task_id(可选 · DEC-075 NEW 2026-05-21)· cron task 标识 filter ·"
            " 现役如 'daily_council' / 'overnight_sentinel' / 'endgame_plan' / 'weekly_review' / "
            " 'user_dialogue';历史行含 v3/v4 退役名(r4_final 等)· lineage chain 走此参数追溯上游 reasoning。"
            " holding_horizon(可选 · 历史标签 · DEC-218 D5 三轨退役后只用于过滤旧行 · 新行 NULL)。"
            " 返回 list[dict] · 含 decision_id / decision_date / stock_code / action_type / confidence /"
            " reasons / falsification / source / domain / cowork_output_link / calibrated_by_history /"
            " source_chain / t1_return / t5_return / t20_return / t1_alpha / t5_alpha / t20_alpha / created_at /"
            " task_id / candidate_source / parent_decision_id(DEC-075)/ direction_key(DEC-111 U3 产业方向血缘)/"
            " **holding_horizon**(历史标签 · 三轨退役 · 新行 NULL)/"
            " **position_role**(历史列 · 2026-11-24 起新行为空 · DEC-340)/"
            " **position_before** / **position_after** /"
            " **stop_loss_trigger** / **target_prices** / **thesis_statement** / **catalysts**(DEC-109 Phase 1a · 真写过的决策列 · R2 接通)。"
            " 🟢 DEC-154 有界扫描:include_full_reasoning=False(默认)精瘦只返标量决策锚 + thesis 截 120 字 ·"
            "砍 reasons/source_chain/target_prices/catalysts/falsification 大证据包;需完整证据链传"
            "include_full_reasoning=True 或对单条 get_decision(decision_id) 取全文。"
            # ⚠️ 批0 0.1(2026-08-09)· 归因纪律必须住在 description 里 ——
            # 它是 LLM 调用前唯一会读到的地方,写在 docstring/DEC 里等于没写。
            " " + ACTOR_ATTRIBUTION_NOTE + " 每行恒带派生列 **`actor`**;"
            "要一次性排干净人工侧传 `actor='system'`。"
            " **decision_class**(2026-09-07)· candidate_verdict / portfolio_action / execution / "
            "forecast(裁决庭猜测行 · 周会 T+1/T+5 对照)· 每行恒带 `decision_class` / `cycle_phase` / "
            "`realize_window_td` / `realize_basis` / **`realize_deadline`**(#432:D0 段与兑现两问从此读得到 ·"
            " 到期日只认 `realize_deadline` —— 机器按交易日历算好的,`realize_window_td=1` = 买入次日;别自己数,含买入日数会早一天 · #677)。"
            "**反例(2026-08-09 真实发生)**:XXXXXX 某股近 90 天 41 行 = system 29 + owner 12,"
            "系统侧 07-07/07-09/07-10 连续三次建议 reduce_30,人工侧同期反向买入;"
            "不分流直接读会得出「系统一路加仓」的相反结论 —— 当天有三方同时踩中。"
            " 🔴 **DEC-252(2026-09-27)**:① 新参数 `direction_key`(按产业方向过滤);② 返回体超 "
            f"{OUTPUT_CHAR_BUDGET:,} 字符预算(`src.mcp_shared.output_budget.OUTPUT_CHAR_BUDGET`)时服务端按原排序截断,"
            "末尾追加一行 `_row_kind='truncated_by_budget'`(总行数 / 返回行数 / 怎么缩窄)—— **计数前剔除它**;此前超上限的返回会被宿主整条拦下(一行都拿不到)。"
            " 🔴 **主线龙头留席(DEC-270 ④ · `#878` 2026-10-12)**:`seat_only=true` 只返留席行"
            "(预裁行 `update_log.dec243_prerank.seat` 非空)· `displaced_only=true` 只返被留席顶出 top-N 的自然名次行"
            "(自然名次 ≤ top_n ∧ 未进 top-N ∧ 无红旗否决)· 两者互斥,都隐含 task_id='court_prerank' 且放行机械行 ——"
            "**别再用 task_id='court_prerank' 全量读再自己筛**(一夜一两百行,被字符预算截断后留席行几乎读不到)。"
            "凡读到预裁行(task_id='court_prerank' / include_mechanical / 上面两个过滤),每行带派生列 **`prerank`**"
            "(court_day / rank / n / top_n / natural_rank / in_top_n / veto / machine_phase / seat{basis, natural_rank, promoted};"
            "seat 的快读数与 update_log 全文走 get_decision),非预裁行该列为 null。"
        ),
    )
    def query_decisions_tool(
        stock_code: OptCode = None,
        symbol: str | None = None,
        domain: str | None = None,
        action_type: str | None = None,
        days_back: int = 90,
        min_confidence: int | None = None,
        limit: int = 20,
        # DEC-075 NEW(2026-05-21)· lineage chain filter
        task_id: str | None = None,
        # DEC-128 NEW(2026-06-12)· 三轨道 filter
        holding_horizon: str | None = None,
        # 批0 0.1 NEW(2026-08-09)· 决策主体 filter · 评估系统表现必传 'system'
        actor: str | None = None,
        # DEC-154 NEW(2026-06-25)· 精瘦默认 · 完整 reasoning 走 True 或 get_decision(id)
        include_full_reasoning: bool = False,
        # 2026-09-07(#432 + 裁决庭猜测行)· 决策类 filter · forecast = 猜测行(周会记分卡读它)
        decision_class: str | None = None,
        # DEC-243(2026-09-25)· 机械预裁行默认排除
        include_mechanical: bool = False,
        # DEC-252(2026-09-27)· 产业方向 filter
        direction_key: str | None = None,
        # `#878`(2026-10-12)· 主线龙头留席 / 被顶出 过滤(DEC-270 ④)
        seat_only: bool = False,
        displaced_only: bool = False,
    ) -> list[dict[str, Any]]:
        try:
            input_data = QueryInput(
                stock_code=stock_code,
                symbol=symbol,
                domain=domain,  # type: ignore[arg-type]  # pydantic 真核校验 Literal · LLM 真核传 str
                action_type=action_type,  # type: ignore[arg-type]
                days_back=days_back,
                min_confidence=min_confidence,
                limit=limit,
                task_id=task_id,
                holding_horizon=holding_horizon,  # type: ignore[arg-type]
                actor=actor,  # type: ignore[arg-type]
                include_full_reasoning=include_full_reasoning,
                decision_class=decision_class,  # type: ignore[arg-type]
                include_mechanical=include_mechanical,
                direction_key=direction_key,
                seat_only=seat_only,
                displaced_only=displaced_only,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-decisions",
                operation="validate_input",
                root_cause=f"QueryInput validation failed: {e}",
            ) from e

        from src.mcp_shared.output_budget import fit_rows

        return fit_rows(
            query_decisions_pg(input_data),
            hint=(
                "传 stock_code / direction_key / task_id / decision_class 或缩 days_back"
                "(预裁留席传 seat_only / displaced_only)· 单条全文走 get_decision(decision_id)"
            ),
        )

    @server.tool(
        name="get_decision",
        description=(
            "DEC-154 detail-on-demand · 单条决策完整证据链(含 reasons/source_chain/target_prices/"
            "catalysts/falsification/thesis_statement 全文)。配套 query_decisions 精瘦默认:列表拿"
            " decision_id → 对要深看的决策单条取完整 reasoning(避免多条大 JSONB/TEXT 全量 dump 灌主上下文)。"
            " 返 dict | None(decision_id 不存在自然返 None · 非故障)。"
        ),
    )
    def get_decision_tool(decision_id: str) -> dict[str, Any] | None:
        return get_decision_pg(decision_id)

    @server.tool(
        name="query_decision_aggregates",
        description=(
            "聚合查询 PG decisions · review-attribution-comprehensive alpha 归因 + "
            "review-attribution-comprehensive 月度审计真用。 domain ∈ {stocks/commodity_futures/lh_pig} · "
            "不指定真核全 domain。 days_back 聚合窗口(默认 30 · 最大 730)。 返回 dict · 含 action_distribution(每 "
            "action_type 真核 count + avg_confidence)、 confidence_stats(total + avg + median + min + "
            "max)、 source_distribution(每 source 真核 count)。 🔴 这三段**同一人群 = 窗内未冲正行**(`#773`:分布段"
            "此前漏了 voided 过滤 ⇒ 与另两段合计对不上 · 差额全是已冲正的 mechanical 预裁)⇒ 各分布 count 之和 = "
            "confidence_stats.total。"
            " ⭐ **unknown_kinds / unknown_gap_sources**(DEC-243 D2.2):`cycle_phase='unknown'` 按 `unknown_kind` 分桶(data_gap / judgment / 09-25 前的 <unset>)各自 n 与 t5;data_gap 桶点名的缺源分布(键 = 证据包覆盖表键)—— W2 落地后 data_gap 应下降,周会念它不裁。"
            " ⭐ **phase_vs_machine**(2026-10-03 · DEC-243 D2.1 / DEC-262 C6):庭的票级裁决段位 × 当夜机械预裁段位交叉计数 "
            "`{rows[{machine_phase, court_phase, n}], n, conflict_n, to_unknown_n}` —— 冲突全朝一个方向(如机械 early_markup → 庭 unknown)"
            "= 系统性缩手 / 系统性放手的形状;只念趋势与 n,不裁。"
            " ⭐ **chase_gate**(`#770` ③ · 追高闸通电账 · DEC-212 §1.4 闸门 20):`{audit_key, fired_n, no_rebuttal_n, "
            "rebuttal_unknown_n, decisions_n, note}` = 窗内未冲正决策 `update_log` 里审计键 `dec212_chase_gate` 的条目数 / "
            "其中 rebuttal_len=0(追高没附反证)的条数 / rebuttal_len 缺或非数的条数 / 涉及决策数。"
            "⚠️ 旧写方只记「追高 ∧ 缺反证」那一笔(有反证的触发不留账),改为每次触发都记之后 fired_n 才是全部触发;"
            "口径原话在 `note`。周会(略)念它,只念不裁。"
            " ⭐ **by_side**(W8 · DEC-338 · 执行官与夜庭分开):同一人群按场次分三个分母 `{desk_tasks, desk, night, other, note}` ——"
            " desk = 作战台两场(endgame_plan_am / endgame_plan)· night = 其余定时任务场次 · other = 人工 / 机械 / 其它来源;"
            "每格 `{action_distribution[{action_type, count, avg_confidence}], total}`。要比执行官与夜庭,用这一段,别拿混合的 action_distribution 当一个分母。"
            " 上面带 t5 的读数格(unknown_kinds)同属系统历史胜率面。"
            " 🔴 **判断任务不引用**(用户2026-10-07 · DEC-272):裁决庭 daily_council / 研判场 mainline_review / "
            "作战台两场(执行官 endgame_plan_am / endgame_plan)/ 哨兵 overnight_sentinel / 投研对话 **不得**把本工具返回的系统自身历史胜率 / 实现赔率 / "
            "先验当论据 —— 样本横跨策略变更与缺陷期;它们给周会评估系统用。"
        ),
    )
    def query_aggregates_tool(
        domain: str | None = None,
        days_back: int = 30,
    ) -> dict[str, Any]:
        try:
            input_data = AggregatesInput(
                domain=domain,  # type: ignore[arg-type]
                days_back=days_back,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-decisions",
                operation="validate_aggregates_input",
                root_cause=f"AggregatesInput validation failed: {e}",
            ) from e

        return query_aggregates_pg(input_data)

    @server.tool(
        name="query_decision_prior",
        description=(
            "查询历史同类 setup 的真贝叶斯先验(1c · devil-bias-comprehensive 真用 · DEC-089)· 实时聚合 decisions 表 "
            "t20_alpha 算 per-group 基率 · 替代 LLM 自评 confidence/10 循环论证(真 outside-view)。 domain ∈ "
            "{stocks/commodity_futures/lh_pig} · None 跨 domain。 group_by ∈ "
            "{action_type/domain/confidence_bucket/source} · 默认 action_type。 days_back 回溯(默认 180)· "
            "min_sample_size 单组最小样本(默认 5 · 低于 prior=None)。 返回 dict(DEC-098 P6 task B 拆名防误用)· 含 "
            "**winrate_priors{group_key: t20_win_rate|None}** = 概率基率 · **真贝叶斯 "
            "prior**(devil-bias-comprehensive 用 · P∈[0,1])、 **alpha_edges{group_key: "
            "t20_alpha_avg|None}** = 历史超额收益 · **informational 非概率 · 不当 prior**、 groups(每组 "
            "sample_size/t20_matured_n/t20_alpha_avg/t20_win_rate/insufficient_sample)、overall、summary。 ⚠️ "
            "样本不足(数据成熟前)winrate_prior 多为 None · devil-bias-comprehensive 端 fallback confidence/10。"
            f" 门槛按 **t20 已成熟**行数判(默认 = 小样本线 {SMALL_SAMPLE_N_EFF} · `src/core/sample_size.SMALL_SAMPLE_N_EFF`);"
            "聚合分母 = 窗内**全部**合格行(DEC-272 · 此前只聚合最近 200 行)。"
            " 🔴 **判断任务不引用**(用户2026-10-07 · DEC-272):裁决庭 daily_council / 研判场 mainline_review / "
            "作战台两场(执行官 endgame_plan_am / endgame_plan)/ 哨兵 overnight_sentinel / 投研对话 **不得**把本工具返回的系统自身历史胜率 / 实现赔率 / "
            "先验当论据 —— 样本横跨策略变更与缺陷期;它们给周会评估系统用。"
        ),
    )
    def query_decision_prior_tool(
        domain: str | None = None,
        group_by: str = "action_type",
        days_back: int = 180,
        min_sample_size: int = SMALL_SAMPLE_N_EFF,
    ) -> dict[str, Any]:
        try:
            input_data = PriorInput(
                domain=domain,  # type: ignore[arg-type]
                group_by=group_by,  # type: ignore[arg-type]
                days_back=days_back,
                min_sample_size=min_sample_size,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-decisions",
                operation="validate_prior_input",
                root_cause=f"PriorInput validation failed: {e}",
            ) from e
        return query_decision_prior_pg(input_data)

    @server.tool(
        name="query_reflections",
        description=(
            "查询同类失败反思教训(1d · devil-bias-comprehensive 决策前真用 · DEC-090)· 走 reflections 表 "
            "applicable_setup JSONB @> containment 匹配。"
            " code 标的代码 · stage 入场阶段 · theme 题材 · domain ∈ {stocks/commodity_futures/lh_pig} ·"
            " 以上非 None 组成 setup filter(全 None 返最近高置信通用教训)。"
            " failure_pattern 可选列 filter · 全集 = "
            + "entry_stage_weight_error / fundamental_signal_miss / technical_overfit / sentiment_trap / liquidity_trap / external_shock / missed_opportunity / execution_gap / **exit_too_early / profit_giveback / capitulation_exit / chase_entry**"
            + "。"
            " 出场类四值判读指引(DEC-213 §1.4 / 0214 · 与 `exit_quality_daily` 列一一对应):`exit_too_early` 卖了以后又涨(post_exit_t5/t10/t20 显著为正)· `profit_giveback` 到过目标/峰值没兑现,回吐了(giveback_pct 高 · capture_ratio 低)· `capitulation_exit` 谷底割肉(出场点 ≈ mae 且出场后反弹)· `chase_entry` 追高进场(🔴 DEC-298 / 303 起只指没有资金意图依据的追价 · 原「栏杆外追价」那一半随买区栏杆 DEC-338 已退役;pre5 > 该板幅追高线〔主板 +13 / 20 板 +19 / 30 板 +25 · `ignition.BOARD_STRUCTURE` p90〕/ 距点火 0~3 日本身不算 —— 五行写明资金意图的强势买入失败按真实原因归类,这两个数写进 lesson_text 当读数)。🔴 **这四类禁止再塞进 `fundamental_signal_miss`(认知类)或 `execution_gap`(执行类)** —— 此前它们没有自己的格子,卖错全被迫归到那两格,归因统计因此查不出真因(lane-L7 F-06)。"
            f" limit 默认 {_REFLECTIONS_LIMIT_DEFAULT} 最大 {_REFLECTIONS_LIMIT_MAX}。"
            " 🔴 **days_back(`#883` · 2026-10-12)**:不传 = 旧行为(不限窗 · confidence DESC, created_at DESC 取前 limit);"
            "传了 ⇒ 只返 created_at 在窗内的、**按 created_at 倒序**(近期低信心反思不再被高信心旧条压掉),"
            "且没传 limit 时取上限;窗内条数超过 limit 时末尾追加一行 `_row_kind='truncated_by_limit'`(窗内总数 / 返回数)"
            "—— **计数前剔除它**。周会 / 月末档「全量过一遍」用 `query_reflections(days_back=30)`。"
            " 返回 list[dict] · 含 id/decision_id/failure_pattern/lesson_text/applicable_setup/"
            "confidence_1_10/created_by/created_at/**status/status_note**。"
            " ⭐ **默认只返真教训**(status='active')· 机器观察(踏空自动反思模板条)需显式传"
            " `include_observations=True` · **已被 t20 证伪的(falsified)任何情况都不返**。"
            " 背景(2026-08-09 逐条排查 234 条):187 条是模板填空且固定 confidence=7,"
            "在 confidence DESC 排序里稳定压过人写的机制级教训,其中 48 条已被 t20 推翻"
            "(典型:某票 t5 N 判「踏空」而 t20 N)—— 那是朝买入侧的偏置注入,"
            "与反怯懦是两回事(反怯懦=达标别缩手,不是凡涨过的都该买)。"
            " ⚠️ 数据成熟前 reflections 稀疏(随失败样本+t20 成熟变密)。"
        ),
    )
    def query_reflections_tool(
        code: OptCode = None,
        stage: str | None = None,
        theme: str | None = None,
        domain: str | None = None,
        failure_pattern: str | None = None,
        limit: int | None = None,
        include_lesson_text: bool = False,
        include_observations: bool = False,
        days_back: int | None = None,
    ) -> list[dict[str, Any]]:
        # `#883` ①:不传 limit 时 —— 旧用法(无时间窗)沿用 10;时间窗模式是「全量过一遍」,取模型上限
        if limit is None:
            limit = _REFLECTIONS_LIMIT_MAX if days_back is not None else _REFLECTIONS_LIMIT_DEFAULT
        try:
            input_data = ReflectionsQueryInput(
                code=code,
                stage=stage,
                theme=theme,
                domain=domain,  # type: ignore[arg-type]
                failure_pattern=failure_pattern,  # type: ignore[arg-type]
                limit=limit,
                include_lesson_text=include_lesson_text,
                include_observations=include_observations,
                days_back=days_back,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-decisions",
                operation="validate_reflections_input",
                root_cause=f"ReflectionsQueryInput validation failed: {e}",
            ) from e
        return query_reflections_pg(input_data)

    @server.tool(
        name="query_unreflected_failures",
        description=(
            "查询未反思的失败决策清单(1d 数据准备 · part C decision_learning_task LLM 概念化真用 · DEC-090)。"
            " 失败判据 = DEC-122 方向分臂(SQL 与 db 层共用单一真相常量):买入/持有臂 t5_alpha<-3 OR"
            " t20_alpha<0(追高毁 alpha/中期跑输)· 卖出/减仓臂 t5_alpha>3 OR t20_alpha>0(卖飞)·"
            " 补充臂 recommendation_outcomes.win=false(LEFT JOIN)· phantom_purge 排除 ·"
            " NULL 未熟诚实跳过 · 排除已反思 · 按方向折算最差优先。"
            " ⭐ **卖出臂第二判据 = 回吐(DEC-213 §1.4)**:卖侧 win 只判方向 ⇒「到过 135 卖在 110」"
            "在账上是 win(某股 XXXXXX 峰→卖回吐 18pp),卖飞臂捞不到它;现同周期"
            " exit_quality_daily.giveback_pct >= 12.7(基线均值)也入队,排序同批看回吐。"
            " 🔴 2026-11-11(台账 #1136 ②):**未平仓周期里的减仓**另按批次出场尺算这一笔自己的回吐(开仓日 → 卖出日前复权收盘峰"
            " vs 卖价 · 与 `query_exit_quality` 的 sell_batches 同一把尺)· 两把取大 —— 原先只认已平仓周期,XXXXXX 11-04 减仓(回吐 N)进不来;"
            " 🔴 决策时**没有在场持仓**的候选侧 `hold`(观察 /用户(略)· 300776 10-27)不是多头仓位,整行不进(台账 #1136 ①)。"
            " 🔴 2026-11-16(台账 #1240 · 口径变更):**窗口 alpha 那两臂接周期终态**——① 买入 / 持有臂:**按这张单自己判** —— 这张单自己有成交"
            "(已归档持仓周期 `holding_cycles` 的周期条目里带它的 decision_id 的买入条目 · 成交价取这些条目的加权均价)∧ 同周期里这笔成交之后各笔卖出的加权均价 ≥ 它的成交价"
            " ⇒ 不按 t5 / t20 判败(XXXXXX 某股 458f25e4 买 N · 次日卖 N · 清仓之后的回落不是这张买单的账);**从没成交的单**(条件单没触发)· **自己亏的加仓单**"
            "(净盈利长周期里中途追高加仓、之后卖得比它低)· **没有自己成交条目的持有裁决**(没有成交价可比)⇒ 照旧;② 卖出臂的「卖飞」(t5>3 或 t20>0):"
            "决策时周期正开着、之后清完,且决策日**之后**各笔卖出的成交均价**不高于**这张单的入场开盘价 `entry_open_x` ⇒ 方向对,窗尾落在反弹日不算卖飞"
            "(XXXXXX 某股 11-05 减 50% · 之后 N 清 · 入场开盘 N);没有决策日之后的卖出(自己就是最后一笔)⇒ 判不出终态 ⇒ 照旧。"
            "回吐判据与补充臂 win=false 不变。🔴 同日同票**两张都已成交**的卖单是两笔成交不是同一判断的两个版本 ⇒ 都进队列"
            "(此前按 `decision_observations` 的同日折叠只留最后一张 · XXXXXX 11-09 `3dc43f37` 批次回吐 N 进不来);"
            "同日多版本只有一版成交 ⇒ 折叠口径不变。"
            " domain ∈ {stocks/commodity_futures/lh_pig}(默认 stocks)· days_back 默认 120 最大 365 ·"
            " limit 默认 50 最大 200。"
            " 返回 list[dict] · 含 decision_id/stock_code/stock_name/decision_date/confidence/domain/"
            "candidate_source/win/t1_alpha/t5_alpha/t20_alpha/t1_return_pct/t20_return_pct/outcome_date/"
            "**exit_giveback_pct**(该卖出对应周期的距峰回吐 · NULL=对不上周期或没算出)。"
            " 🔴 **同一行里两个 t1 不同源、不同基,符号相反是信息不是错**(`#773` ③):"
            "`t1_alpha` / `t5_alpha` / `t20_alpha`(decisions)= **先取开盘入场尺 `*_x`(入场日开盘起 · 减市值匹配基准),"
            "没有才退旧尺(决策日收盘 → T+1 收盘,减沪深300 同期)**(`#1075` ② · 两尺同一笔可异号);"
            "`legs_court_disposed=true` = 这张买单的腿被庭 `court_dispose` 撤了(多是同夜被 observe 覆盖 / 不续列),"
            "没成交过 —— 教训写「判断」不写「执行」;"
            "`t1_return_pct` / `win`(recommendation_outcomes)= **入场成交价 → 入场后首个收盘,原始涨跌不减指数**"
            "(条件单入场价 = 触发价、终点 = 触发日次一交易日收盘;普通买开盘 ≤ 决策日收盘时入场价 = 次日开盘)。"
            "⇒ 例:XXXXXX 09-22 条件单 t1_return_pct N(触发价 ≈251 → 次日收盘 N)vs t1_alpha N"
            "(决策日收盘基 · 原始 +0.91 再减指数):两个原始口径差 ≈3.6pt = 触发价高出决策日收盘的追价成本。"
            "写教训时把它当「执行 / 入场形态」的证据,不要当数据矛盾;t1_return_pct 非空的行随行带 "
            "`t1_alpha_basis` / `t1_return_pct_basis` 两句口径原话。"
            " ⚠️ 纯 SQL 无 LLM(红线 8 数据准备)· 提炼教训由 task LLM 做。"
            " ⭐ **消化积压请传 `group_by_cluster=True`**:返 (票×周) 簇 · 按簇内 alpha 损失降序 ·"
            "每行含 cluster_rank/n_decisions/loss_sum/avg_alpha/worst_decision_id/queue_total_decisions。"
            "2026-08-09 真核 717 条去重后只有 **215 个簇**,而**前 20% 簇(43 个)承担 58% 的损失** ——"
            "逐笔写会得到同票同周 32 条几乎一样的教训;按簇吃头部才是做得完的项目。"
        ),
    )
    def query_unreflected_failures_tool(
        domain: str = "stocks",
        days_back: int = 120,
        limit: int = 50,
        group_by_cluster: bool = False,
    ) -> list[dict[str, Any]]:
        try:
            input_data = UnreflectedFailuresInput(
                domain=domain,  # type: ignore[arg-type]
                days_back=days_back,
                limit=limit,
                group_by_cluster=group_by_cluster,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-decisions",
                operation="validate_unreflected_input",
                root_cause=f"UnreflectedFailuresInput validation failed: {e}",
            ) from e
        return query_unreflected_failures_pg(input_data)

    @server.tool(
        name="query_winrate_strata",
        description=(
            "学习闭环证伪仪器(DEC-109 Phase 5)· 读分层胜率 + 派生 edge 证伪判决 ·"
            " 检验「吃透产业链发现早期机会」edge 真假。"
            " stratum_dim ∈ `STRATUM_DIMS` 全集(维数以 `src/db/decision_winrate_strata.py` 为准 · 不在这里写数)· None=全维度:"
            " entry_stage / link_role / position_role(DEC-340 退役后为历史键 · 止于 2026-11-18)/ confidence_bucket / action_type /"
            " direction_key / candidate_source / task_id(DEC-111 U3 血缘维 · 漏斗推荐 alpha vs ad-hoc)/"
            " holding_horizon(DEC-128 · 三轨退役后为 report-only 历史键)/ regime(DEC-128)/"
            " realize_basis(DEC-203 · 退出纪律跟它走)/ campaign_role(DEC-208 · **读 tn='t1' 那一档**,"
            "打板吃 T+1~T+3,拿 t20 评价是指标与玩法错配)/"
            " **pre5_bucket / pre20_bucket / dist_ignition_bucket**(DEC-212 §1.4 追高闸与点火资格的常驻量尺 ·"
            " 周会念追高 / 点火资格的校准读数就读这三维(「买入 alpha 按 pre5 桶」· 只报趋势与 n · DEC-226 起不再有到期复核)· 🔴 2026-09-23 起桶名是"
            "**结构分位位置**(`>p90` / `p75~p90` / `p10~p75` / `<p10` · pre20 下两桶为 `-p75~p75` / `<-p75`),边界按该票板幅查"
            " `ignition.BOARD_STRUCTURE`(主板 −9/+6/+13 · 20 板 −9/+10/+19 · 30 板 −8/+13/+25 ·用户拍板 A 各板幅自己算分位);"
            " 09-23 之前 score_date 行是旧字面桶名(`>+15%` 等),跨日比较先对齐)/"
            " **ignition_source / ignition_kind**(2026-09-23 周会 §5.6 ② · F0 来源串切词与 t1 点火 kind;"
            " ignition_source 一票多源各计一次 ⇒ 桶间不独立、读时并排不相加)。每行随行返回 **n_eff**(有效独立样本 ·"
            " 同日同簇折减 · `insufficient` 的判据来源),幅度结论按 n_eff 不按 n 念。"
            " tn_field ∈ {t1/t5/t20/promise} 默认 t1(t20 数据成熟前多 insufficient);"
            "**`promise` 不是固定窗** —— 它问「自报兑现窗口内价格到没到目标」,窗长逐笔不同。"
            " score_date ISO · None=最新快照。"
            " 🔴 **`population` 人群面(0229 · `pending_work #369` ·用户2026-09-08 拍板)**:"
            "`'all'`(默认 · 全部**有方向**的决策类型 buy / hold / sell / reduce 等 · **加维前的历史语义**;⚠️ `observe` / `phantom_purge` 等无方向动作**不入任何分层**(win 无定义 · DEC-123 · `winrate_strata.py` 行级方向判不出即丢)⇒ 读信心分布时这个总体**不含观察行** · 2026-10-07 `#836` 订正)/ "
            "`'buy_side'`(`action_type ∈ buy, conditional_buy, add`)。"
            "⚠️ **默认 `'all'` 是向后兼容,不是「默认就对」** —— 读之前先答「我这次问的是哪一批决策」。"
            "**读追高 / 突破 / 点火资格的校准必须显式传 `'buy_side'`**:它们的立闸依据是"
            "**97 笔系统买入**(pre5>+15 桶 t20 跑输 26.6pp),而 `'all'` 面把别的动作也算进去。"
            "2026-09-08 同日同批实测**两面结论相反**:`all` 的 pre5 >+15% vs <−5% 差 **1.87pp**"
            "(会把闸读成没用);`buy_side` 差 **23.62pp**"
            "(win 14.29% / alpha −13.08 vs win 75% / alpha +10.54)。"
            "⚠️ `buy_side` 面样本天然小(2026-09-08 各桶 n_eff ≈ 11)⇒ 引用必给 matured_n 与 n_eff。"
            " 返回 dict:strata(各层 win_rate_pct/avg_alpha/matured_n/insufficient)+ **verdicts**:"
            " ① early_vs_mainstream(早期 vs 主流 · edge_pct 负=证伪)② lead_vs_lag(龙头早期 vs 跟随)"
            " ③ confidence_calibration(信心校准 gap)。"
            " ⚠️ 数据成熟需 4-6 周 · insufficient/insufficient_data = 诚实标不下结论 · "
            " edge_falsified = 早期/龙头早期当前并不更高(如实记录 · 红队精神 · 非 bug)。"
            " ⚠️ DEC-122 批3-2:edge 判决带 Wilson 95% 显著性守卫 — verdict='inconclusive' = "
            "差值 95% CI 含 0 = 样本不足以显著区分 = **非边际信息 · 不应作为加减仓证据进决策叙事**"
            "(只有 edge_confirmed/edge_falsified 是显著结论 · edge_ci95_pp 字段给区间)。"
            " ⚠️ DEC-123 win 方向语义(2026-06-10):win 已方向感知 — 多头侧(buy/hold 等)"
            "alpha>0=win;**卖出侧(sell/reduce_30/reduce_50/clear/short_sell)alpha<0=win**"
            "(卖/减后标的跑输基准=卖对了);phantom_purge 整体排除。"
            "卖出侧格子的 avg_alpha 仍是原始超额(负 = 卖对 · 勿当亏损读)。"
            "引用任何 win_rate 必须同时给 matured_n 与 n_eff;"
            f"**n_eff < {SMALL_SAMPLE_N_EFF} = 样本不足 · 只报方向**(`insufficient=True` · win_rate=NULL · "
            "全仓唯一小样本线 `src/core/sample_size.SMALL_SAMPLE_N_EFF` · DEC-272)。"
            "verdicts 的 Newcombe-Wilson 区间按 n_eff(取整)算,`edge_ci_basis` 标口径。"
            " 🔴 **分母是「观察」不是「行」(DEC-232 · 2026-09-18 起)**:同账户 × 同票 × 同沪日 × 同方向 × 系统/人工"
            "只算一次(末版代表 · 视图 `decision_observations`);庭一晚改三版 / 多任务各记一条不再被数 2~4 次。"
            "切换日起各层 sample_n / matured_n 比旧快照小是口径变了,不是样本丢了。"
            " 🔴 **`data_era` 数据纪元(DEC-259 · 2026-10-02 起 · 默认 `'post_0917'`)**:按**庭日**切(18:00 北京翻转),"
            "`'post_0917'` = 庭日 ≥ 2026-09-17(iFinD 单一主源 · DEC-230 · **记分默认读这段**)/ `'pre_0917'` = 缺陷期(单独看)/"
            " `'all'` = 全部(老序列 · 加维前语义)。三段不相加;每行随行返回 `data_era`,周会读方表按它标注纪元。"
            " 09-30 及之前 score_date 的快照只有 `all` 段(0279 之前写的)—— 传 post_0917 读老快照会得到空表,这是口径起点不是丢数。"
            " 🔴 **判断任务不引用**(用户2026-10-07 · DEC-272):裁决庭 daily_council / 研判场 mainline_review / "
            "作战台两场(执行官 endgame_plan_am / endgame_plan)/ 哨兵 overnight_sentinel / 投研对话 **不得**把本工具返回的系统自身历史胜率 / 实现赔率 / "
            "先验当论据 —— 样本横跨策略变更与缺陷期;它们给周会评估系统用。"
        ),
    )
    def query_winrate_strata_tool(
        stratum_dim: str | None = None,
        tn_field: str = "t1",
        score_date: str | None = None,
        population: str = "all",
        data_era: str = "post_0917",
    ) -> dict[str, Any]:
        try:
            input_data = WinrateStrataInput(
                stratum_dim=stratum_dim,  # type: ignore[arg-type]
                tn_field=tn_field,  # type: ignore[arg-type]
                score_date=score_date,
                population=population,  # type: ignore[arg-type]
                data_era=data_era,  # type: ignore[arg-type]
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-decisions",
                operation="validate_winrate_strata_input",
                root_cause=f"WinrateStrataInput validation failed: {e}",
            ) from e
        return query_winrate_strata_pg(input_data)


def build_query_decisions_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_query_decisions_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="query-decisions-mcp",
        instructions=(
            "DEC-067 Phase 1.3 决策档案读取 MCP · LLM 在 Claude Code 会话内做 D8.4 历史决策对照时调用。"
            " 真核走 view_stocks_decisions / view_futures_decisions / view_lh_decisions"
            " (0010 ship 真权威 · 自动按 domain 分流)。"
            " 错误返回 ToolError 含三字段 [component] operation → root_cause(DEC-008)。"
        ),
    )
    register_query_decisions_tools(server)
    return server


def main() -> None:
    """stdio CLI entry · 跟既有 14 server 同款."""
    build_query_decisions_server().run("stdio")


if __name__ == "__main__":
    main()
