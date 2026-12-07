"""record-intraday-analysis-mcp · DEC-065 盘中密集分析素材包写入 MCP Server(2026-05-11 第一波 ship)

钦定真核(防回归铁律 11):
- DEC-065 钦定 system_redesign · Cowork-Native 架构(Day 1 ship · alembic 0010)
- master_plan_v2.md 第 16.1 节 钦定 record_intraday_analysis = stdio MCP(系统侧 · 跟既有 12 同款)
- master_plan_v2.md 第 21 章 钦定盘中 30+ task 全天积累三层素材包到 PG intraday_analysis ·
  漏斗 R1 启动时读
  🔴 **口径订正 2026-08-17(pending_work#73)· 上面这句是 v3 时代的,照它找链会找不到**:
  「30+ 盘中 task」与「漏斗 R1」都已随 DEC-171 v4 退役(v4 那批 LLM task 最后写入停在 2026-07-31)。
  真核近 45 天写入面(不是猜,是 `GROUP BY task_id` 数出来的):
    · **本地 0-LLM job 23 个 · 7,634 行 = 绝大多数** —— fetch_anomaly_5min / fetch_holdings_5min /
      intraday_catalyst_feed / fetch_limit_up_15min / fetch_endgame_5min / trigger_scan …
      ⚠️ 它们**走 PG 直 INSERT 不走本 MCP**(`intel_jobs.py` 注释在案 · schema 同款而已)
      ⇒ **本 server 的闸门根本管不到它们**,别把它们的行数算成本 MCP 的流量。
    · **真正走本 MCP 的 Cowork LLM 任务只剩 4 个**:`industry_chain_research`(08-16)/
      `eod_log`(08-14)/ `weekly_review`(08-09)/ `user_dialogue`(08-03);
      其余 10 个(r4_* / narrative_radar / lhb_eod_decode / endgame_strategy / morning_position_review …)
      **全部停在 07-31 = v4 切换日**,不是坏了,是退役了。
  ⇒ 读侧仍在(证据包 / query_intraday),写侧口径以上为准。
- 0010 alembic 真跑 intraday_analysis 表 12 业务列 + 1 created_at(13 列 · 跟 0010 PG schema 1:1)

5 道闸门 hard-code(跟 record_decision 同款投资版反偷懒理念):
- 闸门 1 反偷懒五件套**内容门**(🔴 口径变更日期 2026-10-14 · DEC-287 E-2 · 与 record_decision 同一把尺)·
  meta_layer 必含 reasoning + falsification(一句 · ≥`FALSIFICATION_MIN_CHARS` 字)+ citations(非空 dict);
  training_data_pct 可选(照存不核 · 给了只核是 0~1 的数)—— 原「证伪 ≥50 字 · training_data_pct <0.10」数量格随 E-2 退役
- 闸门 2 数据源分级 · data_layer.source ∈ {mcp_real / llm_generated / manual}
- 闸门 3 三层素材包结构完整 · data_layer + analysis_layer + meta_layer 三层非空 dict
  · ⚠️ DEC-161(2026-07-11)· mode='sentinel' 分级校验:R123 盘中三轮降格轻量哨兵只产
    事实包 · 闸门 1 反偷懒深校验放行 meta_layer 一行式占位(data_layer 全量事实 + 闸门
    2/4/5 仍强制 · 三层结构不缺)· mode='full'(默认)5 闸门原样 · 升级轮回归 full
- 闸门 4 数据时效栈分级 · data_freshness ∈ 9 档 {L1 / L2_recent / L3_today / L4_yesterday /
                              L5_week / L6_month / L7_quarter / L8_year / L9_historical}(DEC-068)
- 闸门 5 跨域 query 拒绝 · scope ∈ 4 enum / category ∈ 13 enum(2026-07-19 +holdings)

INSERT PG intraday_analysis 11 业务字段(id + created_at PG auto · 跟 0010 schema 1:1):
- date / task_id / category / scope / themes / stock_codes
- data_layer / analysis_layer / meta_layer / confidence / data_freshness

跟既有 12 MCP server 同款风格(record_decision 同模板):
- src.mcp_shared.make_mcp_server(自动注册 health_ping)
- @server.tool 注册业务
- src.core.exceptions.MCPServerError 错误标准化
- src.core.secrets.get_secret 读 pg_password

错误处理(DEC-008):
- pydantic ValidationError → MCPServerError("validate_input" operation)
- psycopg Error → MCPServerError("pg_insert" operation)
- SecretMissingError → MCPServerError("pg_connect" operation)
"""

from __future__ import annotations

import os
from datetime import date as date_type
from typing import Any, Literal

import psycopg
from mcp.server.fastmcp import FastMCP
from psycopg.types.json import Jsonb
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)

from src.core.exceptions import MCPServerError, SecretMissingError
from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.mcp_servers._code_param import OptCodeList
from src.mcp_shared import make_mcp_server

#: 证伪一句的最短字数(DEC-287 E-2 · 与 `record_decision.FALSIFICATION_MIN_CHARS` 同值 · 测试钉两处相等;
#: 不 import 那边是为了不把 record_decision 整个 server 模块拉进本进程)
FALSIFICATION_MIN_CHARS = 8

logger = get_logger("mcp")


# ────────────────────────────────────────────────────────────
# 1 · enum 钦定(0010 PG schema 真权威源 · 1:1 对齐)
# ────────────────────────────────────────────────────────────

CategoryLiteral = Literal[
    "auction",  # 集合竞价(9:15-9:30)
    "open",  # 开盘 30 分钟(9:30-10:00)
    "theme",  # 主线题材跟踪
    "capital_flow",  # 主力资金流向
    "limit_up",  # 涨停板梯队
    "anomaly",  # 异动(突发)
    "lhb",  # 龙虎榜(18:00 后)
    "endgame",  # 尾盘 15 分钟(14:45-15:00)
    "news",  # 新闻 / 政策
    "research",  # 研报 / 调研
    "overseas",  # 海外联动(夜盘 + 早盘)
    "summary",  # 当日复盘
    "holdings",  # 持仓状态机记录(morning_position_review · 读侧过滤词对齐)
]

ScopeLiteral = Literal[
    "global",  # 全市场视角(涨停板分布 / 主力资金 / 题材 sentiment)
    "individual",  # 单股视角(stock_codes 长度 1)
    "sector",  # 板块视角(多个 stock_codes)
    "cross",  # 跨域(A+H / 跨市场 / 跨题材)
]

DataFreshnessLiteral = Literal[
    "L1",  # 实时(分钟级 · 当日生效)· DEC-068 钦定 9 档
    "L2_recent",  # 近期(小时级 · 最近 1-3 日)
    "L3_today",  # 今日(日级)
    "L4_yesterday",  # 昨日
    "L5_week",  # 本周
    "L6_month",  # 本月
    "L7_quarter",  # 本季
    "L8_year",  # 本年
    "L9_historical",  # 历史(跨年 · 已结束)
]

DataSourceLiteral = Literal[
    "mcp_real",  # MCP 真实拉取(优先)
    "llm_generated",  # LLM 生成(降级标识)
    "manual",  # 用户手动(对话粘贴)
]

_DATA_SOURCE_VALUES: frozenset[str] = frozenset({"mcp_real", "llm_generated", "manual"})

# ⚠️ DEC-161 钦定(2026-07-11)· D1 R123 降格哨兵 · mode 分级校验
# 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §5 D1
ModeLiteral = Literal[
    "full",  # 默认 · 现有 5 闸门原样(向后兼容 · 现有 30+ task 不传 mode 行为不变)
    "sentinel",  # R123 盘中三轮轻量哨兵 · 只产事实包 · meta_layer 允许一行式占位
]


# ────────────────────────────────────────────────────────────
# 2 · pydantic IntradayAnalysisInput(5 道闸门 hard-code)
# ────────────────────────────────────────────────────────────


class IntradayAnalysisInput(BaseModel):
    """record_intraday_analysis MCP 输入契约 · 5 道闸门 hard-code.

    DEC-008 严格性钦定:extra='forbid' 防 LLM 拼写错字段静默丢失
    (跟 record_decision 同款 · 审计 Agent 4 真核 P0 钦定 · 2026-05-11 真核加固)
    """

    model_config = ConfigDict(extra="forbid")

    # 基础字段(0010 PG schema 1:1)
    date: date_type
    task_id: str = Field(..., min_length=1, max_length=100)
    category: CategoryLiteral
    scope: ScopeLiteral

    # JSONB 字段(0010 nullable)
    themes: list[str] | None = None
    stock_codes: list[str] | None = None

    # ⚠️ DEC-161 钦定(2026-07-11)· D1 R123 降格哨兵 · mode 分级校验(非持久化 · 仅写入期分级)
    # 'full'(默认)= 现有 5 闸门原样 · 'sentinel' = R123 盘中三轮只产事实包 ·
    # 闸门 1 反偷懒五件套深校验放行 meta_layer 一行式占位(data_layer 全量事实 + 闸门 2/4/5 仍强制)。
    # ⚠️ 必须声明于 data_layer/analysis_layer/meta_layer 三层之前 ·
    # 保证 meta_layer field_validator 校验时 info.data 已含 mode(pydantic v2 按字段定义顺序校验)。
    # PG intraday_analysis 表无 mode 列 · mode 不进 INSERT(见 insert_intraday_analysis)。
    # 重大变更需用户当场拍板 · 不允许凭感觉删除
    # 详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §5 D1
    mode: ModeLiteral = "full"

    # 闸门 3 · 三层素材包结构完整(0010 NOT NULL · 三层非空)
    data_layer: dict[str, Any] = Field(..., min_length=1)
    analysis_layer: dict[str, Any] = Field(..., min_length=1)
    meta_layer: dict[str, Any] = Field(..., min_length=1)

    # 闸门 4 · 数据时效栈分级(PG nullable · 真核 hard-code 必填反偷懒)
    data_freshness: DataFreshnessLiteral

    # confidence 真核 nullable(global scope 真核可不填 · individual scope 强烈建议填)
    confidence: int | None = Field(None, ge=1, le=10)

    # ⚠️ DEC-161 F4 NEW(2026-07-11)· skill 加载可验证化(轻量机器闸)· LLM 自报本轮真实加载的
    # skill 名单(治 §13.1 声明层双向失真:低报=实调 cluster 声明 0 / 虚报=stub 步骤标题被照抄进
    # citations)· 可选 · 默认 None 向后兼容(现有 30+ task 不传行为不变)· 与 mode='sentinel' 兼容。
    # 非新 PG 列:insert 时归并进 meta_layer JSONB 持久化(无 migration · 11 业务列 1:1 不变)·
    # postflight 侧读回 vs 任务应调集合软核对(src/scheduler/skills_manifest.py)。
    # 重大变更需用户当场拍板 · 不允许凭感觉删除 · 详见 DEC-161-PLAN §13.1 F4
    skills_invoked: list[str] | None = None

    @field_validator("skills_invoked")
    @classmethod
    def _normalize_skills_invoked(cls, v: list[str] | None) -> list[str] | None:
        """DEC-161 F4 · 自报 skill 名单归一(strip + 去空 + 去重 + 界)· 非法元素报错(防拼错静默).

        每元素:非空 string · length ≤64(skill 名上界)· 列表 ≤50(单轮 skill 数上界)· 保序去重。
        None / 空列表规整为 None(向后兼容 · 不写 meta_layer)。
        """
        if v is None:
            return None
        if len(v) > 50:
            raise ValueError("skills_invoked 元素数 ≤50(单轮 skill 数上界)")
        cleaned: list[str] = []
        seen: set[str] = set()
        for s in v:
            if not isinstance(s, str):
                raise ValueError(f"skills_invoked 元素须 string · 收到 {s!r}")
            name = s.strip()
            if not name:
                continue
            if len(name) > 64:
                raise ValueError(f"skills_invoked 元素 length ≤64 · 收到 {name!r}(len={len(name)})")
            if name not in seen:
                seen.add(name)
                cleaned.append(name)
        return cleaned or None

    @field_validator("stock_codes")
    @classmethod
    def _validate_stock_codes(cls, v: list[str] | None) -> list[str] | None:
        """真核标识符放宽(2026-05-13 cross-cutting bug 修复):

        - **stocks**:6 位纯数字(如 XXXXXX)
        - **commodity_futures / lh_pig**:期货代码(如 LH2511 / IF2509 / cu2509 / m2509 / SR2509 ·
          含期权 cu2509C70000)· length 2-20 + ASCII alphanumeric(支持大小写字母 + 数字)

        真核**不分 domain 强制**(intraday_analysis 真核 scope=global/individual/sector/cross
        + category=12 enum · domain 真核没字段 · 跟 record_decision 不同 · 故 validator 真核
        放宽支持两类 identifier · 实际 task SKILL.md 真核已隔离 stocks vs futures 调度)。

        真核 ASCII-only 强制(防 Python str.isalnum() 真核接受中文 unicode 字符)·
        regex `^[A-Za-z0-9]+$` 真核精确匹配 stocks + 期货代码格式。
        """
        import re

        pattern = re.compile(r"^[A-Za-z0-9]+$")
        if v is None:
            return v
        for code in v:
            if not code or len(code) < 2 or len(code) > 20:
                raise ValueError(
                    f"stock_codes 元素真核 length 2-20 · 收到 {code!r}(len={len(code)})"
                )
            if not pattern.match(code):
                raise ValueError(
                    f"stock_codes 元素真核必须是 ASCII alphanumeric(stocks 6 位数字"
                    f" OR 期货代码 LH2511/cu2509/SR2509 等)· 收到 {code!r}"
                )
        return v

    @field_validator("data_layer")
    @classmethod
    def _gate_2_data_source(cls, v: dict[str, Any]) -> dict[str, Any]:
        """闸门 2 · data_layer 必含 source 字段 ∈ {mcp_real, llm_generated, manual}."""
        if "source" not in v:
            raise ValueError(
                "闸门 2 · data_layer 必含 'source' 字段(mcp_real / llm_generated / manual)"
                " · 真核反偷懒数据源分级"
            )
        if v["source"] not in _DATA_SOURCE_VALUES:
            raise ValueError(
                f"闸门 2 · data_layer.source 真核 enum {{mcp_real, llm_generated, manual}}"
                f" · 收到 {v['source']!r}"
            )
        return v

    # rule:content.five_piece_gate
    @field_validator("meta_layer")
    @classmethod
    def _gate_1_anti_lazy(cls, v: dict[str, Any], info: ValidationInfo) -> dict[str, Any]:
        """闸门 1 · meta_layer 反偷懒五件套(mode='full')/ 哨兵放行(mode='sentinel').

        mode='full'(默认)· 反偷懒五件套内容门(DEC-287 E-2 · 2026-10-14 与 record_decision 对齐):
        - reasoning(非空 string · 真核推理过程)
        - falsification(一句机器可判 · string ≥ FALSIFICATION_MIN_CHARS 字 · 原 ≥50 字数量格退役)
        - citations(非空 dict · 真核数据源 → 引用计数)
        - training_data_pct 可选(照存不核 · 给了只核是 0~1 的数 · DEC-219 零训练数据不动,由 A2 机器计数而非自报)

        ⚠️ DEC-161 钦定(2026-07-11)· D1 R123 降格哨兵 · mode 分级校验:
        mode='sentinel' 时 R123 盘中三轮只产事实包(data_layer 全量事实 · 闸门 2
        source 分级仍强制)· meta_layer 允许一行式占位(如 "哨兵模式:无完整分析,
        升级轮回归")· 反偷懒五件套深校验放行。哨兵仍非免检:meta_layer 仍须非空 dict
        (Field min_length=1 保证 · 三层结构仍在)· data_layer 全量事实 + source 分级
        (闸门 2)+ 时效栈(闸门 4)+ 跨域 enum(闸门 5)全部保持;升级轮回归 full 完整五件套。
        详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §5 D1
        """
        # ⚠️ DEC-161 · mode='sentinel' 放行 meta_layer 反偷懒深校验(只产事实包 · 升级轮回归 full)·
        # meta_layer 一行式占位即可(非空 dict 由 Field min_length=1 硬门 · 哨兵三层结构不缺)。
        if info.data.get("mode", "full") == "sentinel":
            return v

        # mode='full'(默认)· 五件套内容门(DEC-287 E-2)
        reasoning = v.get("reasoning")
        if not isinstance(reasoning, str) or not reasoning.strip():
            raise ValueError(
                "闸门 1 · meta_layer 必含 'reasoning' 字段(非空 string · 真核推理过程)"
            )
        falsification = v.get("falsification")
        if (
            not isinstance(falsification, str)
            or len(falsification.strip()) < FALSIFICATION_MIN_CHARS
        ):
            raise ValueError(
                f"闸门 1 · meta_layer.falsification 必填一句机器可判的证伪(≥{FALSIFICATION_MIN_CHARS} 字 · DEC-287 E-2)"
            )
        citations = v.get("citations")
        if not isinstance(citations, dict) or len(citations) < 1:
            raise ValueError(
                "闸门 1 · meta_layer.citations 必填 dict 至少 1 key(数据源 → 引用计数)"
                " · 真核反偷懒五件套硬门"
            )
        # training_data_pct 可选(DEC-287 E-2 · 照存不核):给了只核是 0~1 的数(不再用 <0.10 拦)
        if "training_data_pct" in v and v["training_data_pct"] is not None:
            tdp = v["training_data_pct"]
            if not isinstance(tdp, (int, float)) or isinstance(tdp, bool) or not 0 <= tdp <= 1:
                raise ValueError(
                    "闸门 1 · meta_layer.training_data_pct 可选 · 给了须是 0~1 的数(DEC-287 E-2 · 照存不核)"
                )
        return v


# ────────────────────────────────────────────────────────────
# 3 · PG INSERT(11 业务字段直接映射)
# ────────────────────────────────────────────────────────────


def _build_pg_conn_str() -> str:
    """构建 PG 连接字符串 · 跟 record_decision 同款 keyring + 环境变量."""
    pw = get_secret("pg_password")
    host = os.environ.get("CHINA_INVEST_DB_HOST", "127.0.0.1")
    port = os.environ.get("CHINA_INVEST_DB_PORT", "5432")
    user = os.environ.get("CHINA_INVEST_DB_USER", "china_invest")
    from src.db.db_safety import db_name_from_env  # A20 · 库名唯一读口

    dbname = db_name_from_env()
    # ⚠️ DEC-132 Phase A 防呆(2026-06-15)· pytest 运行期拒连生产库 · 详见 src/db/db_safety.py
    from src.db.db_safety import guard_not_prod_during_pytest

    guard_not_prod_during_pytest(dbname)
    return f"host={host} port={port} user={user} password={pw} dbname={dbname}"


def insert_intraday_analysis(input_data: IntradayAnalysisInput, conn: psycopg.Connection) -> int:
    """INSERT intraday_analysis 表 · 返回新插入 id.

    钦定 11 PG 业务字段直接映射(0010 schema 1:1):
    - date / task_id / category / scope / themes / stock_codes
    - data_layer / analysis_layer / meta_layer / confidence / data_freshness
    - id 自增 · created_at PG NOW() default(timestamp 无 tz · 跟 0010 同款)

    跟 record_decision 同款 manual-commit 模式(commit 移到 with cursor 块外
    防 cursor cleanup 异常时 commit 顺序错位 · psycopg3 manual-commit · with conn
    上下文管理器异常时自动 rollback)。
    """
    sql = """
        INSERT INTO intraday_analysis (
            date,
            task_id,
            category,
            scope,
            themes,
            stock_codes,
            data_layer,
            analysis_layer,
            meta_layer,
            confidence,
            data_freshness
        )
        VALUES (
            %(date)s,
            %(task_id)s,
            %(category)s,
            %(scope)s,
            %(themes)s,
            %(stock_codes)s,
            %(data_layer)s,
            %(analysis_layer)s,
            %(meta_layer)s,
            %(confidence)s,
            %(data_freshness)s
        )
        RETURNING id
    """

    themes_jsonb = Jsonb(input_data.themes) if input_data.themes is not None else None
    stock_codes_jsonb = (
        Jsonb(input_data.stock_codes) if input_data.stock_codes is not None else None
    )
    # ⚠️ DEC-161 F4 · skills_invoked 归并进 meta_layer JSONB 持久化(无 PG 新列 · 11 业务列 1:1 不变)·
    # 提供时才注入(向后兼容 · 现有调用 meta_layer 不变)· postflight 读回 meta_layer.skills_invoked 核对。
    meta_layer_out = input_data.meta_layer
    if input_data.skills_invoked is not None:
        meta_layer_out = {**input_data.meta_layer, "skills_invoked": input_data.skills_invoked}

    with conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "date": input_data.date,
                "task_id": input_data.task_id,
                "category": input_data.category,
                "scope": input_data.scope,
                "themes": themes_jsonb,
                "stock_codes": stock_codes_jsonb,
                "data_layer": Jsonb(input_data.data_layer),
                "analysis_layer": Jsonb(input_data.analysis_layer),
                "meta_layer": Jsonb(meta_layer_out),  # DEC-161 F4 · 含 skills_invoked(提供时)
                "confidence": input_data.confidence,
                "data_freshness": input_data.data_freshness,
            },
        )
        row = cur.fetchone()
        if row is None:
            raise MCPServerError(
                component="mcp/record-intraday-analysis",
                operation="insert_intraday_analysis",
                root_cause="INSERT intraday_analysis RETURNING id 真核空 · PG 异常",
            )
        new_id: int = row[0]
    conn.commit()
    return new_id


# ────────────────────────────────────────────────────────────
# 4 · MCP server 真核构建
# ────────────────────────────────────────────────────────────


def register_record_intraday_analysis_tools(server: FastMCP) -> None:
    """构建 record-intraday-analysis-mcp · 注册 record_intraday_analysis + health_ping."""

    @server.tool(
        name="record_intraday_analysis",
        description=(
            "DEC-065 盘中密集分析素材包写入 PG intraday_analysis 表 · 5 道闸门 hard-code 校验。 category ∈ "
            "{auction/open/theme/capital_flow/limit_up/anomaly/lhb/endgame/news/research/overseas/sum"
            "mary/holdings}(13 enum · 2026-07-19 +holdings 对齐读侧过滤词)。 scope ∈ "
            "{global/individual/sector/cross}(4 enum)。 data_freshness ∈ 9 档 "
            "{L1/L2_recent/L3_today/L4_yesterday/L5_week/L6_month/L7_quarter/L8_year/L9_historical}(D"
            "EC-068)。 data_layer 必含 source ∈ {mcp_real/llm_generated/manual}。 mode='full' 时 "
            "meta_layer 必含 reasoning + falsification(一句机器可判 · ≥8 字) + citations(非空 dict);"
            "training_data_pct 可选(照存不核 · DEC-287 E-2 五件套内容门 · 与 record_decision 同一把尺)。 mode ∈ {full(默认)"
            "/sentinel}(DEC-161 · R123 盘中三轮降格哨兵): sentinel 只产事实包 · data_layer 仍须全量事实 + source 分级 · "
            "meta_layer 允许一行式占位(反偷懒五件套深校验放行)· 升级轮回归 full 完整五件套。 confidence 1-10(nullable · global "
            "scope 真核可省)。 skills_invoked(可选 · DEC-161 F4)· **本轮 model-invoke 的 Agent Skill "
            "名**(list[str]) —— 即 Skill(skill=…) 显式调用、或按 description 自动触发的技能(如 "
            "'devil-bias-comprehensive' / 'theme-comprehensive-opportunity')。 ⛔ **禁填本任务自己的 spec 文件名 "
            "/ _shared 文件 / 文档路径 / 表名** —— 那些是「读过的文件」,不是「调过的 skill」。**没调 skill 就整个省略本字段**,别填占位。 ⚠️ "
            "2026-08 实证:eod_log 连续 5 天填 ['eod_log_v9_SKILL','AGENT_IDENTITY'], 被 "
            "skills_transcript_audit 判成虚报、连报 5 天假告警(DEC-178 治本)。 归并进 meta_layer 持久化 · postflight vs "
            "应调集合软核对(治声明层双向失真)。 返回 dict {id: int, status: 'recorded'}."
        ),
    )
    def record_intraday_analysis(
        date: str,
        task_id: str,
        category: str,
        scope: str,
        data_layer: dict[str, Any],
        analysis_layer: dict[str, Any],
        meta_layer: dict[str, Any],
        data_freshness: str,
        themes: list[str] | None = None,
        stock_codes: OptCodeList = None,
        confidence: int | None = None,
        mode: str = "full",
        skills_invoked: list[str] | None = None,  # DEC-161 F4 · 自报本轮加载 skill 名单(可选)
    ) -> dict[str, Any]:
        """5 道闸门 hard-code 校验 + INSERT PG intraday_analysis 表.

        mode='full'(默认)· 5 闸门原样;mode='sentinel'(DEC-161 · R123 降格哨兵)·
        闸门 1 反偷懒深校验放行 meta_layer 一行式占位 · data_layer 全量事实 + 闸门 2/4/5 仍强制。
        """
        try:
            input_data = IntradayAnalysisInput(
                date=date,  # type: ignore[arg-type]
                task_id=task_id,
                category=category,  # type: ignore[arg-type]
                scope=scope,  # type: ignore[arg-type]
                themes=themes,
                stock_codes=stock_codes,
                mode=mode,  # type: ignore[arg-type]
                skills_invoked=skills_invoked,  # DEC-161 F4 · 自报加载 skill 名单
                data_layer=data_layer,
                analysis_layer=analysis_layer,
                meta_layer=meta_layer,
                data_freshness=data_freshness,  # type: ignore[arg-type]
                confidence=confidence,
            )
        except ValidationError as e:
            logger.warning(f"record_intraday_analysis_validation_failed · {e}")
            raise MCPServerError(
                component="mcp/record-intraday-analysis",
                operation="validate_input",
                root_cause=f"5 闸门校验失败 · {e}",
            ) from e

        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                new_id = insert_intraday_analysis(input_data, conn)
        except MCPServerError:
            raise
        except SecretMissingError as e:
            logger.warning(f"record_intraday_analysis_keyring_missing · {e}")
            raise MCPServerError(
                component="mcp/record-intraday-analysis",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except psycopg.Error as e:
            logger.warning(f"record_intraday_analysis_pg_insert_failed · {type(e).__name__}: {e}")
            raise MCPServerError(
                component="mcp/record-intraday-analysis",
                operation="pg_insert",
                root_cause=f"PG INSERT 失败 · {type(e).__name__}: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · 2026-07-19 NEW-4 · 程序性异常尾兜(DEC-008 三字段)
            # TypeError/AttributeError 等逃逸 → MCP 框架裸 traceback 串不可读(P0-1 全周 153 次
            # 盲重试同型教训)· with 上下文已净回滚 · 本层纯诊断(范本=record_decision 四工具尾兜)。
            logger.warning(f"record_intraday_analysis_internal_error · {type(e).__name__}: {e}")
            raise MCPServerError(
                component="mcp/record-intraday-analysis",
                operation="internal_error",
                root_cause=f"内部程序异常(素材包未落库 · 已回滚)· {type(e).__name__}: {e}",
            ) from e

        logger.info(
            f"record_intraday_analysis_recorded · id={new_id} "
            f"date={input_data.date} task_id={input_data.task_id} "
            f"category={input_data.category} scope={input_data.scope} "
            f"freshness={input_data.data_freshness} mode={input_data.mode}"
        )

        return {"id": new_id, "status": "recorded"}


# ────────────────────────────────────────────────────────────
# 5 · CLI entry(stdio MCP 启动)
# ────────────────────────────────────────────────────────────


def build_record_intraday_analysis_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_record_intraday_analysis_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="record-intraday-analysis-mcp",
        instructions=(
            "DEC-065 盘中密集分析素材包写入 PG intraday_analysis。 写入方 = LLM 定时任务(现役名单以 "
            "`docs/generated/TASKS.md` 为准;v4 切换前的任务写入停在 2026-07-31,是退役不是坏);本地 0-LLM job(fetch_*_5min "
            "/ trigger_scan 等)走 PG 直 INSERT 不经本 MCP ⇒ **本 server 的写口闸门管不到它们**(历史见 pending_work #73 "
            "/ DEC-171)。 写口闸门 hard-code(反偷懒五件套 · 数据源分级 · 三层素材包结构完整 · 数据时效栈分级 · 跨域 query 拒绝 · 全集以本文件闸门函数为准)。 输入 "
            "schema 以本 server 各工具 description 为准(master_plan_v2 已归档 · 非现状)· 错误返回 ToolError 含三字段 "
            "[component] operation → root_cause(DEC-008)。"
        ),
    )
    register_record_intraday_analysis_tools(server)
    return server


def main() -> None:
    """stdio MCP entry · 跟既有 12 server 同款.

    显式 transport='stdio'(跟 record-decision-mcp + china-market-mcp 等
    既有 12 wrapper 完全一致)。
    """
    server = build_record_intraday_analysis_server()
    server.run("stdio")


if __name__ == "__main__":
    main()
