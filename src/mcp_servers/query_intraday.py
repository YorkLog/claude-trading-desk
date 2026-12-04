"""query-intraday-mcp · DEC-068 Batch 2 query MCP server(2026-05-16 ship)

钦定:
- DEC-068 Batch 2 钦定(2026-05-14)· 第 6 章 ship plan
- master_plan_v2.md 第 16.1 节钦定 stdio MCP(系统侧 · 跟既有 15 同款)
- 读 PG 表:intraday_analysis / daily_regime / regime_context(DEC-091 P3)
- stdio + 5 闸门 hard-code:
  1. pydantic 校验(Literal enum + range)
  2. MCPServerError 错误标准化(component/operation/root_cause · DEC-008)
  3. PG connect failed 包装
  4. days_back/limit 边界(防全表扫 + token 爆炸)
  5. latest=True 跟 date 互斥(防误传)

功能:
- query_intraday(task_id/category/stock_code/freshness/source_type/days_back/limit) → list[dict]
  · 单 task 查询:task_id='fetch_anomaly_5min' + days_back=1
  · 单股查询:stock_code='XXXXXX' + days_back=7
  · category 查询:category='news' + days_back=1(公告)
- query_regime(date OR latest=True) → dict | None
  · regime_check 6:00 每日写 daily_regime · 全 LLM task 必读
- query_rule_budget(audit_date / include_disabled / limit) → list[dict](规则文本字数读数 · 预算线已取消 DEC-279 ⑨)
  · rule_budget_audit 周日 19:10 写 rule_budget_snapshot · weekly_review §2.7 取数口
  · 铁律36 zero-sum 的机器账;2026-08-10 补 —— 此前写了没人能读,§2.7 每周必 ❌
- health_ping(auto-registered by make_mcp_server)

跟既有 15 MCP server 同款风格:
- src.mcp_shared.make_mcp_server
- @server.tool 注册业务 + health_ping
- src.core.exceptions.MCPServerError 错误标准化
- src.core.secrets.get_secret 读 pg_password
"""

from __future__ import annotations

import os
import re
from datetime import date as date_type
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

import pandas as pd
import psycopg
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.core.capital_flow import (  # PLAN 1.13 · DEC-254 断供日补位
    DC_FILL_CALIBER_NOTE,
    DC_READ_VENDORS,
    FLOW_READ_VENDORS_SQL,
    MAIN_NET_INFLOW_SQL,
    MAIN_NET_UNIFIED_COL,
)
from src.core.exceptions import DatabaseError, MCPServerError, SecretMissingError
from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.core.small_cap import SWEET_SPOT_MAX_YI, SWEET_SPOT_MIN_YI, sweet_spot_rows

# 2026-07-19 P0-2(DEC-166)· 累加窗口用北京口径钟(DEC-047 · 测试可 monkeypatch 模块名字空间)
from src.core.time_utils import today_cn
from src.db.archive_writer_status import archive_result, writer_status

# ⚠️ DEC-098 P6 fix(2026-05-31)· Alpha158 pandas + factors 必须模块顶 eager import(服务器 startup 主线程)
# 根因:FastMCP 在 worker thread 跑 sync handler · numpy/pandas C 扩展【非主线程首次 import 死锁】
# 真测:lazy import in handler → CallToolRequest 后 45s GENUINE HANG · eager(主线程)import → 正常返回
# 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-101-alpha158-mcp-thread-import-deadlock-2026-05-31.md
from src.factors.alpha158_subset import FACTOR_NAMES, compute_alpha158_subset
from src.mcp_servers._code_param import Code, CodeList, OptCode, OptCodeList
from src.mcp_shared import make_mcp_server

logger = get_logger("mcp")

#: 🔴 ISSUE-0813C · **指数代码与真实个股完全同码** —— `daily_quotes` 是个股表,
#: 传这些码会返回那只**股票**,而字段同形、接口不报错、数值差约 50 倍。
#: 真核 @2026-08-16(逐个 join `stocks.name` 核过,不是按印象列):
#:     000001 上证指数 ↔ 平安银行     000016 上证50   ↔ *ST康佳A
#:     000688 科创50   ↔ 国城矿业     000852 中证1000 ↔ 石化机械
#:     000905 中证500  ↔ 厦门港务
#: ⚠️ ISSUE 原文只举了 `000688` 一例;实测**是 5 例**,其中 `000001` 与 `000905`
#: 分别对应最常用的两个基准(上证指数 / 中证500)—— 误用面比登记的大得多。
#: (`000300` 沪深300 与 `399006` 创业板指**无同码个股**,故不在表内。)
_INDEX_CODE_COLLISIONS: dict[str, tuple[str, str]] = {
    "000001": ("上证指数", "平安银行"),
    "000016": ("上证50", "*ST康佳A"),
    "000688": ("科创50", "国城矿业"),
    "000852": ("中证1000", "石化机械"),
    "000905": ("中证500", "厦门港务"),
}


# ────────────────────────────────────────────────────────────
# 1 · enum 钦定(对齐 0013 schema)
# ────────────────────────────────────────────────────────────

FreshnessLiteral = Literal[
    "L1",
    "L2_recent",
    "L3_today",
    "L4_yesterday",
    "L5_week",
    "L6_month",
    "L7_quarter",
    "L8_year",
    "L9_historical",
]

SourceTypeLiteral = Literal["local_fetch", "llm_analysis", "llm_decision"]


# ────────────────────────────────────────────────────────────
# 2 · pydantic Input 校验
# ────────────────────────────────────────────────────────────


class IntradayQueryInput(BaseModel):
    """query_intraday 输入校验."""

    model_config = ConfigDict(extra="forbid")

    task_id: str | None = Field(
        None,
        max_length=100,
        description="task_id filter(如 fetch_anomaly_5min / fetch_limit_up_15min)· None 不过滤",
    )
    category: str | None = Field(
        None,
        max_length=50,
        description=(
            "category filter(如 news/capital_flow/anomaly/limit_up/theme/lhb/auction/"
            "endgame/research/holdings/quotes)· None 不过滤"
        ),
    )
    stock_code: str | None = Field(
        None,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        description="6 位股票代码 · None 不过滤(走 stock_codes text[] @> ARRAY[stock_code])",
    )
    freshness: FreshnessLiteral | None = Field(
        None,
        description="data_freshness filter(L1-L9)· None 不过滤",
    )
    source_type: SourceTypeLiteral | None = Field(
        None,
        description="source_type filter(local_fetch/llm_analysis/llm_decision)· None 不过滤",
    )
    days_back: int = Field(
        1,
        ge=1,
        le=90,
        description="回溯天数 · 默认 1 天(intraday 类高频 · 防扫历史)· 最大 90 天",
    )
    limit: int = Field(
        20,
        ge=1,
        le=200,
        description="返回条数 · 默认 20 · 最大 200(防 token 爆炸)",
    )
    # DEC-154 NEW(2026-06-25 ·用户拍板)· 三层素材包瘦身开关
    include_layers: bool = Field(
        True,
        description=(
            "DEC-154 · True(默认 · 漏斗 R1 唯一料源故不动默认)返完整 data_layer/analysis_layer/"
            "meta_layer 三层素材包;False 精瘦只返元数据(id/date/task_id/category/scope/stock_codes/"
            "freshness),全文走 get_intraday_analysis(id)。列表扫一眼用 False 省 token,深读单条用 detail。"
        ),
    )


class DailyTableInput(BaseModel):
    """query_regime 输入校验.

    date 跟 latest 互斥:
    - latest=True · 拿最新一行(忽略 date)
    - date=YYYY-MM-DD · 拿指定日期一行
    - 两者都不指定 → 默认 latest=True
    """

    model_config = ConfigDict(extra="forbid")

    date: date_type | None = Field(
        None,
        description="指定日期(YYYY-MM-DD)· None 走 latest=True",
    )
    latest: bool = Field(
        True,
        description="拿最新一行 · 跟 date 互斥 · date 非空时自动忽略 latest",
    )

    @model_validator(mode="after")
    def _check_date_latest_exclusive(self) -> DailyTableInput:
        # date 跟 latest 不能同时为 explicit non-default(latest=True 是默认)
        # 实际语义:date 非空 → 用 date · date 空 → 用 latest
        # 这里只校验 date 非空时 latest 应忽略(不报错 · 但记 log)
        if self.date is not None and self.latest:
            # 用户传了 date 又传 latest=True · date 优先 · latest 忽略
            object.__setattr__(self, "latest", False)
        return self


class DailyQuotesInput(BaseModel):
    """query_daily_quotes 输入校验(PG-first · 写方 = 15:30 `fetch_daily_quotes_eod` iFinD 单写 · DEC-230 D1).

    DEC-080 钦定(2026-05-24)· daily_quotes 表 14 列(工具返回列):
      code / trade_date / open / high / low / close / volume / amount /
      pe_static(iFinD `ths_pe_mrq_stock`「市盈率-动态」= 总市值÷最新已披露报告期净利×年化 · DEC-173 口径定案 ·
        口径起点 = DEC-230 切换,切换前历史置空;基础池断供日与 pb / pe_ttm 一起当天不写)/ pb /
      ⛔ turnover_rate(**本列已停写 · pending_work #400**:冗余副本列,全仓无写方 —— iFinD 收盘写方刻意不写,
        零星有值的日子是换源前旧写方残留。**换手率没有缺位,单一真相在 `daily_basic_daily.turnover_rate`
        [走 query_daily_basic],别现算成交额 ÷ 流通市值**)/
      pe_ttm(trailing 12M PE · 真 trailing)/ mcap_yi(总市值亿)/ total_shares(总股本股)
    PK(code, trade_date)· pb / pe_ttm / mcap_yi 历史段不全(估值序列走 daily_basic_daily)
    详见 docs/decisions/DEC-080-mcap-pe-ttm-verify-treatment-2026-05-24.md
    """

    model_config = ConfigDict(extra="forbid")

    stock_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        description="6 位股票代码(必填 · 防全市场扫描 token 爆炸)",
    )
    start_date: date_type | None = Field(
        None,
        description="起始日期 YYYY-MM-DD · None 默认 30 天前",
    )
    end_date: date_type | None = Field(
        None,
        description="截止日期 YYYY-MM-DD · None 默认今天",
    )
    limit: int = Field(
        90,
        ge=1,
        le=365,
        description="返回条数 · 默认 90(~4 个月)· 最大 365(1 年 · 防 token 爆炸)",
    )

    @model_validator(mode="after")
    def _normalize_dates(self) -> DailyQuotesInput:
        from datetime import timedelta

        today = today_cn()  # 北京日(原按 UTC 取 · 北京 00:00 ~ 08:00 会取成昨天)
        end_date: date_type = self.end_date if self.end_date is not None else today
        start_date: date_type = (
            self.start_date if self.start_date is not None else end_date - timedelta(days=30)
        )
        if start_date > end_date:
            raise ValueError(f"start_date ({start_date}) 不能晚于 end_date ({end_date})")
        object.__setattr__(self, "end_date", end_date)
        object.__setattr__(self, "start_date", start_date)
        return self


class Alpha158Input(BaseModel):
    """query_alpha158_factors 输入校验(DEC-098 P6 · Alpha158 子集 point-in-time 粗筛信号).

    读 daily_quotes OHLCV 现算 30 个量价因子 · informational 降级喂 LLM · 不 veto · 人审保留。
    详见 docs/decisions/DEC-098-winrate-p6-alpha158-subset-2026-05-31.md + src/factors/alpha158_subset.py
    """

    model_config = ConfigDict(extra="forbid")

    stock_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        description="6 位股票代码(必填 · 防全市场扫描 token 爆炸)",
    )
    as_of_date: date_type | None = Field(
        None,
        description=(
            "as-of 日期 YYYY-MM-DD(point-in-time · 只用 ≤ 此日历史现算 · 天然规避 look-ahead)· None=最新"
        ),
    )


# ────────────────────────────────────────────────────────────
# 2.5 · DEC-069 L3/L4 新 Input model(2026-05-17 · 财报 / 股东 / 北向 / 期货 daily)
# ────────────────────────────────────────────────────────────


class FinancialStatementsInput(BaseModel):
    """query_financial_statements 输入校验 · financial_statements 表.

    DEC-069 L3a · 5 季度财报历史 · skill-13/14/15/93/92 D8.2 必读源
    """

    model_config = ConfigDict(extra="forbid")

    stock_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        description="6 位股票代码(必填 · 防全表扫描)",
    )
    n_quarters: int = Field(
        4,
        ge=1,
        le=20,
        description="返最近 N 季度 · 默认 4(1 年)· 最大 20(5 年)",
    )


class ShareholdersHistoryInput(BaseModel):
    """query_shareholders_history 输入校验 · shareholders_history 表.

    DEC-069 L3b · 户数 / 集中度历史 · skill-13/19/95 D8.2
    """

    model_config = ConfigDict(extra="forbid")

    stock_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        description="6 位股票代码(必填)",
    )
    n_quarters: int = Field(
        4,
        ge=1,
        le=20,
        description="返最近 N 季度 · 默认 4 · 最大 20",
    )


# ⚠️ DEC-113 批6 U2.1(2026-06-04)· NorthboundFlowTotalInput 已删(北向全删干净 · 非标记)
# query_northbound_flow_total 工具 + pg 函数 + 此输入校验类一并彻底移除(用户钦定北向干扰判断)。
# northbound_flow_total_daily 表已物理 drop(DEC-114 · alembic 0045 · 死北向 380 行)· 详 DEC-113 §U2.1


class FuturesDailyInput(BaseModel):
    """query_futures_daily 输入校验 · futures_daily_archive 表.

    DEC-069 L4a · 期货主力合约 daily K · skill-104/105/89/106 D8.2 D6 历史回看
    """

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(
        ...,
        min_length=1,
        max_length=10,
        description=(
            "期货主力连续合约代码(LH0/c0/m0/cu0/i0/au0/ag0/CF0/SR0/AP0/"
            "IF0/IC0/IH0/IM0/TS0/TF0/T0/TL0 等 37 品种)"
        ),
    )
    start_date: date_type | None = Field(
        None,
        description="起始日期 · None 默认 90 天前",
    )
    end_date: date_type | None = Field(
        None,
        description="截止日期 · None 默认今天",
    )
    limit: int = Field(
        90,
        ge=1,
        le=400,
        description="返条数 · 默认 90 · 最大 400",
    )

    @model_validator(mode="after")
    def _normalize_dates(self) -> FuturesDailyInput:
        today = today_cn()  # 北京日(原按 UTC 取 · 北京 00:00 ~ 08:00 会取成昨天)
        end_date = self.end_date if self.end_date is not None else today
        start_date = (
            self.start_date if self.start_date is not None else end_date - timedelta(days=90)
        )
        if start_date > end_date:
            raise ValueError(f"start_date ({start_date}) 不能晚于 end_date ({end_date})")
        object.__setattr__(self, "end_date", end_date)
        object.__setattr__(self, "start_date", start_date)
        return self


# ────────────────────────────────────────────────────────────
# 2.6 · DEC-070 新 Input model(2026-05-18 · 行业 / 概念 / 行业指数)
# ────────────────────────────────────────────────────────────


class IndustryFlowInput(BaseModel):
    """query_industry_flow 输入校验 · industry_flow_history(DEC-230 D2 起 iFinD 成分净额求和 · period='day').

    `period`:'realtime'(单日截面 · 沿用旧词)/ '3d' / '5d' / '10d'(= 近 N 个交易日逐日累加 · DEC-166 P0-2)。
    `days_back`(2-20)显式累加窗口,提供时优先于 period。
    """

    model_config = ConfigDict(extra="forbid")

    sector_name: str | None = Field(
        None,
        max_length=50,
        description="行业名(同花顺二级 / 三级行业 · None 默认全行业 top N)",
    )
    period: str = Field(
        "realtime",
        pattern=r"^(realtime|3d|5d|10d)$",
        description="周期 · realtime=单日截面 / 3d/5d/10d=近 N 个交易日累加(DEC-166 P0-2)",
    )
    snapshot_date: date_type | None = Field(
        None,
        description="快照日期(累加模式 = 窗口锚点 · 窗口=锚点往前 N 个交易日)· None 默认最新",
    )
    limit: int = Field(20, ge=1, le=400, description="返条数 · 默认 20 行业")
    days_back: int | None = Field(
        None,
        ge=2,
        le=20,
        description="逐日累加窗口 · 近 N 个交易日(2-20)· 提供时优先于 period",
    )


class ConceptFlowInput(BaseModel):
    """query_concept_flow 输入校验 · concept_flow_history(DEC-230 D2 起 iFinD 成分净额求和 · period='day')."""

    model_config = ConfigDict(extra="forbid")

    concept_name: str | None = Field(
        None,
        max_length=50,
        description="概念板块名(同花顺现行概念 · None 默认 top N)",
    )
    period: str = Field(
        "realtime",
        pattern=r"^(realtime|3d|5d|10d)$",
        description="周期 · realtime=单日截面 / 3d/5d/10d=近 N 个交易日累加(DEC-166 P0-2)",
    )
    snapshot_date: date_type | None = Field(
        None,
        description="快照日期(累加模式 = 窗口锚点 · 窗口=锚点往前 N 个交易日)· None 默认最新",
    )
    limit: int = Field(30, ge=1, le=400, description="返条数 · 默认 30 概念")
    days_back: int | None = Field(
        None,
        ge=2,
        le=20,
        description="逐日累加窗口 · 近 N 个交易日(2-20)· 提供时优先于 period",
    )


class IndustryIndexInput(BaseModel):
    """query_industry_index 输入校验 · 同花顺行业指数日 K(DEC-230 D3 起读 `ths_concept_daily`)."""

    model_config = ConfigDict(extra="forbid")

    sector_name: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="行业名(必填 · 同花顺二级 90 行业 / 三级行业名)",
    )
    start_date: date_type | None = Field(None, description="起始日期 · None 默认 90 天前")
    end_date: date_type | None = Field(None, description="截止日期 · None 默认今天")
    limit: int = Field(90, ge=1, le=400, description="返条数 · 默认 90")

    @model_validator(mode="after")
    def _normalize_dates(self) -> IndustryIndexInput:
        today = today_cn()  # 北京日(原按 UTC 取 · 北京 00:00 ~ 08:00 会取成昨天)
        end_date = self.end_date if self.end_date is not None else today
        start_date = (
            self.start_date if self.start_date is not None else end_date - timedelta(days=90)
        )
        if start_date > end_date:
            raise ValueError(f"start_date ({start_date}) 不能晚于 end_date ({end_date})")
        object.__setattr__(self, "end_date", end_date)
        object.__setattr__(self, "start_date", start_date)
        return self


# ────────────────────────────────────────────────────────────
# 3 · PG 连接 + 查询 helpers
# ────────────────────────────────────────────────────────────


def _build_pg_conn_str() -> str:
    """读 PG 连接配置 · 跟 query_decisions / holdings_read MCP 同款."""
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
            component="mcp/query-intraday",
            operation="build_pg_conn",
            root_cause=f"pg_password keyring/env 缺失: {e}",
        ) from e

    return f"host={pg_host} port={pg_port} dbname={pg_db} user={pg_user} password={pg_password}"


def _row_to_dict(row: tuple, columns: list[str]) -> dict[str, Any]:
    """psycopg row → dict · datetime / date ISO 序列化."""
    out: dict[str, Any] = {}
    for col, val in zip(columns, row, strict=False):
        if isinstance(val, (datetime, date_type)) or hasattr(val, "isoformat"):
            out[col] = val.isoformat()
        else:
            out[col] = val
    return out


def _add_data_source(rows: list[dict[str, Any]], source: str = "main") -> list[dict[str, Any]]:
    """DEC-073 · 统一 add data_source 字段(LLM 透明性 5 保证 · 9 顶层 *_pg 函数 return 前调)"""
    for r in rows:
        r["data_source"] = source
    return rows


_ADHOC_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|grant|revoke|copy|call|do|vacuum|"
    r"analyze|refresh|lock|set|reset|comment|cluster|reindex|listen|notify|prepare|execute|discard)\b",
    re.IGNORECASE,
)
_ADHOC_LEAD_COMMENTS = re.compile(r"^(?:\s*(?:--[^\n]*\n|/\*.*?\*/))*\s*", re.DOTALL)
_ADHOC_STR_LIT = re.compile(r"'(?:[^']|'')*'")


def _adhoc_sql_guard(sql: str) -> tuple[bool, str, str]:
    """只许一条 SELECT / WITH(纯函数 · 单测钉)· 返 (ok, 拒因, 去掉末尾分号的语句).

    只读事务本身就拦写;这一层是让拒因说人话、并挡掉多语句与 SET / COPY 这类「只读事务里也能动会话」的语句。
    """
    body = (sql or "").strip()
    while body.endswith(";"):
        body = body[:-1].rstrip()
    if not body:
        return False, "sql 为空", ""
    lead = _ADHOC_LEAD_COMMENTS.sub("", body, count=1)
    if not re.match(r"(?is)^(select|with)\b", lead):
        return False, "只许 SELECT / WITH 查询(本入口只读 · 写 / 改 / 建 / 删一律拒)", ""
    if ";" in body:
        return False, "只许一条语句(不许用分号拼多条)", ""
    m = _ADHOC_FORBIDDEN.search(_ADHOC_STR_LIT.sub("''", body))
    if m:
        return False, f"含写 / 会话类关键字「{m.group(1)}」· 本入口只读", ""
    return True, "", body


def _connect_pg() -> psycopg.Connection:
    """统一 PG connect + 错误包装."""
    try:
        return psycopg.connect(_build_pg_conn_str())
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e


# ────────────────────────────────────────────────────────────
# 4 · query_intraday(intraday_analysis 表)
# ────────────────────────────────────────────────────────────


def query_intraday_pg(input_data: IntradayQueryInput) -> list[dict[str, Any]]:
    """从 PG intraday_analysis 查询(支持多 filter + 时间范围)."""
    where_clauses: list[str] = []
    params: dict[str, Any] = {}

    # date 范围(intraday 类高频 · 防扫历史)
    cutoff = today_cn() - timedelta(days=input_data.days_back)
    where_clauses.append("date >= %(cutoff)s")
    params["cutoff"] = cutoff

    if input_data.task_id:
        where_clauses.append("task_id = %(task_id)s")
        params["task_id"] = input_data.task_id

    if input_data.category:
        where_clauses.append("category = %(category)s")
        params["category"] = input_data.category

    if input_data.stock_code:
        # ⚠️ DEC-161 G1(2026-07-11)· stock_codes 真核是 **jsonb** 数组(如 ['000001','600000'])·
        # 旧写法 `@> ARRAY[]::text[]`(把 jsonb 当 text[])运行期报错 · 上周 ≥10 次生产失败砸中 r4/盘中 ·
        # 治本用 jsonb 包含:数组含标量元素 `stock_codes @> to_jsonb(<code>)`(真核 True/False 已验)
        where_clauses.append("stock_codes @> to_jsonb(%(stock_code)s::text)")
        params["stock_code"] = input_data.stock_code

    if input_data.freshness:
        where_clauses.append("data_freshness = %(freshness)s")
        params["freshness"] = input_data.freshness

    if input_data.source_type:
        where_clauses.append("source_type = %(source_type)s")
        params["source_type"] = input_data.source_type

    where_sql = " AND ".join(where_clauses)
    # DEC-154:include_layers=True(默认)返三层素材包;False 精瘦只返元数据(全文走 get_intraday_analysis)
    if input_data.include_layers:
        select_cols = (
            "id, date, task_id, category, scope, stock_codes, "
            "data_layer, analysis_layer, meta_layer, "
            "data_freshness, source_type, created_at"
        )
    else:
        select_cols = (
            "id, date, task_id, category, scope, stock_codes, "
            "data_freshness, source_type, created_at"
        )
    sql = (
        f"SELECT {select_cols} FROM intraday_analysis "
        f"WHERE {where_sql} "
        f"ORDER BY created_at DESC "
        f"LIMIT %(limit)s"
    )
    params["limit"] = input_data.limit

    columns = [c.strip() for c in select_cols.split(",")]

    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return _add_data_source([_row_to_dict(row, columns) for row in rows])
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_query_intraday",
            root_cause=f"SELECT intraday_analysis failed: {e}",
        ) from e
    finally:
        conn.close()


# ────────────────────────────────────────────────────────────
# 5 · query_regime(daily 表模式 · DEC-218 D9 起 query_calibration 已删)
# ────────────────────────────────────────────────────────────


_DAILY_TABLE_SELECT_COLS: dict[str, str] = {
    "daily_regime": "date, regime, confidence, analogies, reasons, computed_at",
    # DEC-091 P3 三源合一 regime feed(regime_context_build 18:00 写[DEC-132 §19.4 从 16:30 改] · 夜链链头前置必读[mainline_review→daily_council])
    "regime_context": (
        "date, composite_stance, offensive_defensive, composite_confidence, "
        "breadth_regime, breadth_up_pct, macro_quadrant, macro_label, "
        "macro_growth_score, macro_inflation_score, national_team_signal, margin_signal, "
        "source_presence, reasons, computed_at"
    ),
    # DEC-163 批 3 · 情绪五相状态机(sentiment_phase 双槽 15:12/20:00 写)
    # 🔴 DEC-212 §1.5 / DEC-210 E-5(2026-09-02):原注「调制信封/哨兵/兑现窗」已失效 ——
    #    五相整套退成**显示标签**,表与判定照旧生产,消费方只剩显示与记录。
    "sentiment_phase_daily": (
        "date, phase, slot, limit_up_count, max_board_height, blowup_rate, "
        "yesterday_limit_premium, theme_top1_share, inputs_presence, reasons, computed_at"
    ),
}


def _query_daily_table_pg(
    table_name: str, input_data: DailyTableInput, account_id: str | None = None
) -> dict[str, Any] | None:
    """3 daily 表共用查询 · latest=True 拿最新 · date 非空拿指定日.

    ⚠️ DEC-150(2026-06-24)· account_id 非 None 时加 `AND account_id=%(account_id)s` 过滤
    (DEC-218 D9 后无表再传 account_id · 参数保留为通用过滤)· regime/analogy 传 None 不过滤。
    """
    if table_name not in _DAILY_TABLE_SELECT_COLS:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="query_daily_table",
            root_cause=f"unknown table: {table_name}",
        )

    select_cols = _DAILY_TABLE_SELECT_COLS[table_name]
    columns = [c.strip() for c in select_cols.split(",")]

    where_parts: list[str] = []
    params: dict[str, Any] = {}
    if input_data.date is not None:
        where_parts.append("date = %(date)s")
        params["date"] = input_data.date
    if account_id is not None:
        where_parts.append("account_id = %(account_id)s")
        params["account_id"] = account_id
    where_sql = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""
    order_limit = "" if input_data.date is not None else " ORDER BY date DESC LIMIT 1"
    # ⭐ A22-P2-10 配套(2026-07-23 FIX-25)· sentiment_phase_daily PK (date,slot) 双行留痕(0100):
    # 指定日 → 偏 verified(真值槽)无则 intraday;latest → 最新日内同序偏好。行内 slot 如实标 ·
    # 消费方可辨读到实时版还是真值版(旧单行 last-writer 语义的双行等价实现)。
    # 🔴 DEC-199(0162):表里另有 rt1000/rt1330 三档粗估行(phase=NULL)—— 本工具是五相
    # 读方,必须槽过滤,否则 15:12 前 latest 会把 rt 行当「最新」返回(phase=NULL 破坏语义)。
    if table_name == "sentiment_phase_daily":
        where_parts.append("slot IN ('intraday','verified')")
        where_sql = " WHERE " + " AND ".join(where_parts)
        if input_data.date is not None:
            order_limit = " ORDER BY (slot = 'verified') DESC, computed_at DESC LIMIT 1"
        else:
            order_limit = " ORDER BY date DESC, (slot = 'verified') DESC, computed_at DESC LIMIT 1"
    sql = f"SELECT {select_cols} FROM {table_name}{where_sql}{order_limit}"

    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
        if row is None:
            return None
        return _row_to_dict(row, columns)
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation=f"pg_query_{table_name}",
            root_cause=f"SELECT {table_name} failed: {e}",
        ) from e
    finally:
        conn.close()


# ────────────────────────────────────────────────────────────
# 5.5 · query_daily_quotes(daily_quotes 表 · DEC-068 Batch 2.5 补 · 2026-05-16)
# 走 PG 历史 K 线(写方 = 15:30 `fetch_daily_quotes_eod` · iFinD 单写 · DEC-230 D1)
# ────────────────────────────────────────────────────────────


def query_daily_quotes_pg(input_data: DailyQuotesInput) -> list[dict[str, Any]]:
    """从 PG daily_quotes 查询历史 K 线 · 单股 + 日期范围.

    DEC-080(2026-05-24)· SELECT 加 pe_static + pe_ttm + mcap_yi + total_shares
    """
    select_cols = (
        "code, trade_date, open, high, low, close, volume, amount, "
        "pe_static, pb, turnover_rate, pe_ttm, mcap_yi, total_shares"
    )
    sql = (
        f"SELECT {select_cols} FROM daily_quotes "
        f"WHERE code = %(stock_code)s "
        f"AND trade_date BETWEEN %(start_date)s AND %(end_date)s "
        f"ORDER BY trade_date DESC "
        f"LIMIT %(limit)s"
    )
    params: dict[str, Any] = {
        "stock_code": input_data.stock_code,
        "start_date": input_data.start_date,
        "end_date": input_data.end_date,
        "limit": input_data.limit,
    }
    columns = [c.strip() for c in select_cols.split(",")]

    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return _add_data_source([_row_to_dict(row, columns) for row in rows])
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_query_daily_quotes",
            root_cause=f"SELECT daily_quotes failed: {e}",
        ) from e
    finally:
        conn.close()


# ────────────────────────────────────────────────────────────
# 5.55 · query_alpha158_factors(daily_quotes OHLCV → Alpha158 子集 · DEC-098 P6)
# 粗筛预筛信号 · point-in-time 现算 · informational 降级喂 LLM(R4 early_scan / skill-90)· 不 veto · 人审保留
# ⚠️ DEC-098 钦定 · Alpha158 公式纯 pandas 移植(不装 Qlib)· 评估 QLIB_EVALUATION §7.2/§7.3 条件性 GO
# ────────────────────────────────────────────────────────────

_ALPHA158_LOOKBACK_ROWS = 90  # 取最近 90 交易日(≥61 满足 60 窗 rolling + ROC/CORD shift buffer)
_ALPHA158_MIN_ROWS = 61  # < 此 → 60 窗因子部分 None(insufficient_history 标志)
_ALPHA158_CAVEAT = (
    "Alpha158 大路货通用技术因子(策略拥挤 → alpha decay)· 仅 informational 描述特征 + 交叉验证 · "
    "不当独立 alpha · 不自动 veto/排序 · 人审保留(A 股特色层 skill-21~30/65~73 仍主力)。"
    "语义:ROC<1=期间价升(Qlib反直觉) · MA<1=现价在均线上方 · BETA>0=上行 · RSQR→1=趋势线性 · CORR>0=量价齐升。"
)


def query_alpha158_factors_pg(input_data: Alpha158Input) -> dict[str, Any]:
    """读 daily_quotes OHLCV(≤ as_of · 最近 90 行)→ 算 Alpha158 子集 30 因子(as-of point-in-time).

    DEC-098 P6 · 粗筛预筛信号 · informational 降级喂 R4 early_scan / skill-90 · 不 veto · 人审保留。
    point-in-time:trade_date <= as_of → 天然规避 look-ahead(核心优势)。
    空结果(新股/无数据)→ 优雅返 n_rows=0 + factors 全 None(诚实 · 非伪造空机会)· PG 错 → MCPServerError。
    ⚠️ pandas + compute_alpha158_subset 走模块顶 eager import(主线程)· 不可在此 lazy import(worker thread 死锁 · DEC-101)。
    """
    where = ["code = %(code)s"]
    params: dict[str, Any] = {
        "code": input_data.stock_code,
        "limit": _ALPHA158_LOOKBACK_ROWS,
    }
    if input_data.as_of_date is not None:
        where.append("trade_date <= %(as_of)s")
        params["as_of"] = input_data.as_of_date
    sql = (
        "SELECT trade_date, open, high, low, close, volume FROM daily_quotes "
        f"WHERE {' AND '.join(where)} "
        "ORDER BY trade_date DESC LIMIT %(limit)s"
    )

    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_query_alpha158_factors",
            root_cause=f"SELECT daily_quotes (alpha158) failed: {e}",
        ) from e
    finally:
        conn.close()

    # 降序 → 升序(oldest first · 末行 = as-of)
    rows_asc = list(reversed(rows))
    n_rows = len(rows_asc)
    as_of_iso = input_data.as_of_date.isoformat() if input_data.as_of_date else None
    if n_rows == 0:
        return {
            "stock_code": input_data.stock_code,
            "as_of_date": as_of_iso,
            "n_rows": 0,
            "factors": dict.fromkeys(FACTOR_NAMES, None),
            "insufficient_history": True,
            "caveat": _ALPHA158_CAVEAT,
            "note": "daily_quotes 无此 code 历史(新股 / 未覆盖)· factors 全 None",
            "data_source": "main",
        }

    df = pd.DataFrame(rows_asc, columns=["trade_date", "open", "high", "low", "close", "volume"])
    factors = compute_alpha158_subset(df)
    last_date = rows_asc[-1][0]
    last_date_iso = last_date.isoformat() if hasattr(last_date, "isoformat") else str(last_date)
    return {
        "stock_code": input_data.stock_code,
        "as_of_date": last_date_iso,  # 末行真日期(实际 point-in-time)
        "n_rows": n_rows,
        "factors": factors,
        "insufficient_history": n_rows < _ALPHA158_MIN_ROWS,
        "caveat": _ALPHA158_CAVEAT,
        "data_source": "main",
    }


# ────────────────────────────────────────────────────────────
# 5.6 · DEC-069 L3/L4 新 PG query functions(2026-05-17)
# ────────────────────────────────────────────────────────────


#: `query_financial_statements` 的基础列集(0337 之前就有的列)· 资本开支 `capex` 单独追加:
#: 生产库还没迁 0337 时退回本列集,`capex` / `fcf` 返 None,读口不整张挂掉(铁律 35 expand 错位窗)
_FS_BASE_COLS = (
    "code, report_period, announcement_date, revenue, revenue_yoy_pct, "
    "net_profit, net_profit_yoy_pct, gross_margin_pct, roe_pct, "
    "eps, bvps, ocf, total_assets, shareholders_equity, debt_to_asset_ratio_pct, "
    "deducted_net_profit, goodwill"
)
#: 0337 新列(读不到就退回 `_FS_BASE_COLS`)
_FS_CAPEX_COL = "capex"


def fcf_from(ocf: Any, capex: Any) -> float | None:
    """自由现金流(直接法)= 经营现金流 − 资本开支 · 万元 · 报告期年初至今累计(纯函数 · 台账 #1127).

    两列同表同行同口径(tushare `cashflow_vip` 同一行 · ÷10000)⇒ 直接相减不换算;任一为 None ⇒ None(不把缺当 0)。
    """
    if ocf is None or capex is None:
        return None
    return round(float(ocf) - float(capex), 2)


def query_financial_statements_pg(input_data: FinancialStatementsInput) -> list[dict[str, Any]]:
    """从 PG financial_statements 查询 · 单股 · N 季度倒序."""
    select_cols = f"{_FS_BASE_COLS}, {_FS_CAPEX_COL}"
    # DEC-117 §20 · 加 ocf/total_assets/shareholders_equity 绝对值(Tier3 三表接通 · skill-93 FCF 命门)
    # DEC-120 · 加 deducted_net_profit 扣非净利润(财报口径战:扣非 vs 归母背离 = 政府补助/投资收益依赖识别)
    # `#710` ④(2026-09-21)· 加 goodwill(0069 已建列 · 此前读口不投影 ⇒ governance-risk 三大暗雷之一的商誉维度
    #   在沙箱恒「数据不足」)· 派生 goodwill_to_equity_pct 在 Python 侧算(不进 select_cols,split(',') 拆不了表达式);
    #   列为空 = 写方没灌(tushare 时代只灌 7,600/54,351 行),读口如实返 None,不猜。
    # 台账 #1127(2026-11-12 · 迁移 0337)· 加 capex 资本开支 + 派生 fcf = ocf − capex(`fcf_from` · Python 侧算 · 同上理由);
    #   列还没迁(UndefinedColumn)⇒ 退回 `_FS_BASE_COLS`,capex / fcf 返 None 并在行上标 capex_note,不把整张表的读口打挂。
    params = {"stock_code": input_data.stock_code, "limit": input_data.n_quarters}

    def _sql(cols: str) -> str:
        return (
            f"SELECT {cols} FROM financial_statements "
            f"WHERE code = %(stock_code)s "
            f"ORDER BY report_period DESC "
            f"LIMIT %(limit)s"
        )

    conn = _connect_pg()
    try:
        capex_note: str | None = None
        try:
            with conn.cursor() as cur:
                cur.execute(_sql(select_cols), params)
                rows = cur.fetchall()
        except psycopg.errors.UndefinedColumn:
            conn.rollback()
            select_cols = _FS_BASE_COLS
            capex_note = "capex 列未迁(迁移 0337 未部署)· capex / fcf 暂无"
            with conn.cursor() as cur:
                cur.execute(_sql(select_cols), params)
                rows = cur.fetchall()
        columns = [c.strip() for c in select_cols.split(",")]
        out = [_row_to_dict(row, columns) for row in rows]
        for d in out:
            gw, eq = d.get("goodwill"), d.get("shareholders_equity")
            d["goodwill_to_equity_pct"] = (
                round(100.0 * float(gw) / float(eq), 2)
                if gw is not None and eq is not None and float(eq) != 0
                else None
            )
            d.setdefault("capex", None)
            d["fcf"] = fcf_from(d.get("ocf"), d.get("capex"))
            if capex_note:
                d["capex_note"] = capex_note
        return _add_data_source(out)
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_query_financial_statements",
            root_cause=f"SELECT financial_statements failed: {e}",
        ) from e
    finally:
        conn.close()


def query_shareholders_history_pg(input_data: ShareholdersHistoryInput) -> list[dict[str, Any]]:
    """从 PG shareholders_history 查询 · 单股 · N 季度倒序."""
    select_cols = (
        "code, snapshot_date, shareholders_count, avg_holdings, "
        "avg_holdings_value, top10_concentration_pct, top10_circulation_pct, "
        "institution_holding_pct"
    )
    sql = (
        f"SELECT {select_cols} FROM shareholders_history "
        f"WHERE code = %(stock_code)s "
        f"ORDER BY snapshot_date DESC "
        f"LIMIT %(limit)s"
    )
    params = {"stock_code": input_data.stock_code, "limit": input_data.n_quarters}
    columns = [c.strip() for c in select_cols.split(",")]

    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return _add_data_source([_row_to_dict(row, columns) for row in rows])
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_query_shareholders_history",
            root_cause=f"SELECT shareholders_history failed: {e}",
        ) from e
    finally:
        conn.close()


def query_futures_daily_pg(input_data: FuturesDailyInput) -> list[dict[str, Any]]:
    """从 PG futures_daily_archive 查询 · 单 symbol · 日期范围倒序."""
    select_cols = (
        "symbol, trade_date, open, high, low, close, settle, "
        "volume, open_interest, change_pct, exchange"
    )
    sql = (
        f"SELECT {select_cols} FROM futures_daily_archive "
        f"WHERE symbol = %(symbol)s "
        f"AND trade_date BETWEEN %(start_date)s AND %(end_date)s "
        f"ORDER BY trade_date DESC "
        f"LIMIT %(limit)s"
    )
    params = {
        "symbol": input_data.symbol,
        "start_date": input_data.start_date,
        "end_date": input_data.end_date,
        "limit": input_data.limit,
    }
    columns = [c.strip() for c in select_cols.split(",")]

    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return _add_data_source([_row_to_dict(row, columns) for row in rows])
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_query_futures_daily",
            root_cause=f"SELECT futures_daily_archive failed: {e}",
        ) from e
    finally:
        conn.close()


def _build_industry_flow_query(
    input_data: IndustryFlowInput,
) -> tuple[str, dict[str, Any], list[str]]:
    """行业资金流单日截面 SQL(DEC-230 D2 · iFinD 成分净额求和 · period='day').

    `inflow_yi` / `outflow_yi` 在 iFinD 口径下为 NULL(个股表没有大资金流入 / 流出毛额,历史日无法同口径重算)。
    """
    select_cols = (
        "snapshot_date, sector_name, period, inflow_yi, outflow_yi, "
        "main_net_inflow_yi, company_count, avg_change_pct, leader_stock, source_vendor"
    )
    where_clauses = ["period = 'day'"]
    params: dict[str, Any] = {"limit": input_data.limit}
    if input_data.snapshot_date is None:
        where_clauses.append(
            "snapshot_date = (SELECT MAX(snapshot_date) FROM industry_flow_history WHERE period = 'day')"
        )
    else:
        where_clauses.append("snapshot_date = %(snapshot_date)s")
        params["snapshot_date"] = input_data.snapshot_date
    if input_data.sector_name:
        where_clauses.append("sector_name = %(sector_name)s")
        params["sector_name"] = input_data.sector_name
    sql = (
        f"SELECT {select_cols} FROM industry_flow_history WHERE "
        f"{' AND '.join(where_clauses)} "
        "ORDER BY main_net_inflow_yi DESC NULLS LAST LIMIT %(limit)s"
    )
    return sql, params, [c.strip() for c in select_cols.split(",")]


def _mark_single_day_vendor(r: dict[str, Any]) -> None:
    """单日截面行:`data_source` 按行上写方印(DEC-252 · 东财成分求和日附口径说明)."""
    v = r.get("source_vendor") or "ifind"
    r["data_source"] = v
    if v != "ifind":
        r["caliber_note"] = (
            "iFinD 当日个股资金流缺行 ⇒ 本行 = 东财口径个股资金流按同一份 iFinD 成员求和(DEC-252 · "
            "板块级对账 Pearson 0.96~0.996 · 量级中位比 0.94~1.18 · |净额|<5 亿符号不稳)· 贴阈值的结算等 iFinD 回补"
        )


def _build_concept_flow_query(
    input_data: ConceptFlowInput,
) -> tuple[str, dict[str, Any], list[str]]:
    """概念资金流单日截面 SQL(DEC-230 D2 · iFinD 成分净额求和 · period='day').

    `concept_code` = 同名 `.TI` 概念码(`ths_concept_index` type='N' · iFinD 单写 · 与资金流同一份目录)——
    `record_active_direction` 的 `parallel_sectors.concept_code` 直接填它(ISSUE-0816M)。
    """
    select_cols = (
        "snapshot_date, concept_name, period, inflow_yi, outflow_yi, "
        "main_net_inflow_yi, company_count, avg_change_pct, "
        "leader_stock, leader_change_pct, "
        "(SELECT t.ts_code FROM ths_concept_index t WHERE t.name = cfh.concept_name "
        "AND t.type = 'N' AND right(t.ts_code, 3) = '.TI' ORDER BY t.ts_code DESC LIMIT 1), "
        "source_vendor"
    )
    where_clauses = ["period = 'day'"]
    params: dict[str, Any] = {"limit": input_data.limit}
    if input_data.snapshot_date is None:
        where_clauses.append(
            "snapshot_date = (SELECT MAX(snapshot_date) FROM concept_flow_history WHERE period = 'day')"
        )
    else:
        where_clauses.append("snapshot_date = %(snapshot_date)s")
        params["snapshot_date"] = input_data.snapshot_date
    if input_data.concept_name:
        where_clauses.append("concept_name = %(concept_name)s")
        params["concept_name"] = input_data.concept_name
    sql = (
        f"SELECT {select_cols} FROM concept_flow_history cfh WHERE "
        f"{' AND '.join(where_clauses)} "
        "ORDER BY main_net_inflow_yi DESC NULLS LAST LIMIT %(limit)s"
    )
    # 列名显式给(子查询里有逗号 · 不按逗号切)
    columns = [
        "snapshot_date",
        "concept_name",
        "period",
        "inflow_yi",
        "outflow_yi",
        "main_net_inflow_yi",
        "company_count",
        "avg_change_pct",
        "leader_stock",
        "leader_change_pct",
        "concept_code",
        "source_vendor",
    ]
    return sql, params, columns


# ────────────────────────────────────────────────────────────
# 5.5 · 行业 / 概念资金流多周期 = 逐日累加(DEC-166 P0-2 · 2026-07-19用户拍板)
# ────────────────────────────────────────────────────────────
# - vendor「N 日排行」流量字段曾被行级审计证伪 = 滞后 N 交易日的单日快照(DEC-166)⇒ 多周期一律按逐日行累加。
# - DEC-230 D2(2026-09-17):逐日行只有一种 —— iFinD 成分净额求和(`src/fetch/ifind_capflow.py` 19:30 写终值)
#   ⇒ 不再在两家之间按覆盖天数选源,也没有「盘中滚动值」;当日行未写(19:30 前)时窗口自动不含今天。
# - 窗口完整性守卫:窗内行数 < N → partial_window=true + actual_days · 不报错(成分变动附 company_count 首尾值)。
# 重大变更需用户当场拍板 · 详见 DEC-166 + DEC-230

_FLOW_PERIOD_TO_DAYS = {"3d": 3, "5d": 5, "10d": 10}

# ⭐ 2026-08-19 议题1 · z-score 基准窗(交易日)· 「相对自身常态」的刻度长度。
#   60 ≈ 一个季度:短于它对新常态(如板块被重估后的量级迁移)不敏感度不够,
#   长于它旧 regime 污染基准。排序刻度非显著性检验(重叠窗),不做 n_eff 折减。
_FLOW_Z_BASELINE_DAYS = 60

_FLOW_TABLES: dict[str, tuple[str, str]] = {
    "industry": ("industry_flow_history", "sector_name"),
    "concept": ("concept_flow_history", "concept_name"),
}


def _with_sector_name_diag(
    rows: list[dict[str, Any]], name: str | None, *, self_taxonomy: str
) -> list[dict[str, Any]]:
    """空结果 + 传了名字 → 追加**显式诊断**(DEC-173 批4 B 组 · 复用批2 `result_kind` 语义)

    ⚠️ 治的是「读到空 ≠ 事实为空」在**分类维**的那一面(ISSUE-14 在信源维已治过一次):
    `query_concept_flow('医疗器械')` 返 `[]`,读的人只能理解成「没有这个板块」——
    真相是概念表里它叫「医疗器械概念」,同名的「医疗器械」在行业表里,申万二级是 801153.SI。
    诊断行 `is_diagnostic=True` 机器可辨,**禁止调用方把它当数据行**。

    🔴 `#775`(2026-09-28)· 资金流两表多一种空:**名字在表里、但已停写**(DEC-230 换源夜退出目录的
    「…(A股)」「…指数」两族 · 旧行 06-09~09-16 仍在)⇒ 5 日窗 / 最新单日查它必空。此时解析器会在
    同体系里「精确命中」它自己,旧文案就会说「照这个名字重查即可」—— 重查一百次也还是空。
    ⇒ 先核这个名字在本表的最后一行:早于表内最新日 ⇒ `result_kind='series_stopped'` + 两个日期,
    读的人知道「锚到哪天之前才读得到它」,而不是以为自己名字写错了。
    """
    if rows or not (name or "").strip():
        return rows
    stopped: tuple[Any, Any, Any] | None = None
    try:
        from src.db.pool import db_session
        from src.db.sector_names import resolve_sector_name, suggestion_text

        with db_session() as conn:
            res = resolve_sector_name(conn, str(name))
            if self_taxonomy in _FLOW_TABLES:
                stopped = _series_stopped(conn, self_taxonomy, str(name))
        tip = suggestion_text(res, self_taxonomy=self_taxonomy)
        matches = res["matches"][:8]
    except Exception as e:  # noqa: BLE001 · 诊断本身失败不许把主查询也带崩
        logger.warning(f"sector_name_diag 失败 · {type(e).__name__}: {e}")
        return rows
    if stopped is not None:
        name_first, name_last, table_last = stopped
        table = _FLOW_TABLES[self_taxonomy][0]
        return [
            {
                "is_diagnostic": True,
                "result_kind": "series_stopped",
                "query_name": name,
                "queried_taxonomy": self_taxonomy,
                "first_snapshot_date": name_first.isoformat() if name_first else None,
                "last_snapshot_date": name_last.isoformat(),
                "table_last_snapshot_date": table_last.isoformat(),
                # 它自己那条「同体系精确命中」不是建议 —— 就是停写的这一条
                "did_you_mean": [
                    m for m in matches if not (m["name"] == name and m["table"] == table)
                ],
                "note": (
                    f"【查询诊断 · 非数据行】「{name}」在 `{table}` 里最后一行是 {name_last.isoformat()},"
                    f"表内最新是 {table_last.isoformat()} ⇒ **这个名字已停写**(不是这次查询窗里恰好没数,"
                    "也不是名字写错)。多为板块目录换代:2026-09-17 DEC-230 换源夜退出目录的 tushare 遗留"
                    "「…(A股)」「…指数」两族即此类,旧行仍留在表里。要读它的历史:窗落在 "
                    f"{name_first.isoformat() if name_first else '?'} ~ {name_last.isoformat()} 之内"
                    "(snapshot_date 锚到末行日或之前);要现行同类板块看 did_you_mean。"
                    "🔴 停写 ≠ 这个行业 / 题材不存在,不许拿本诊断当否定依据。"
                ),
            }
        ]
    return [
        {
            "is_diagnostic": True,
            "result_kind": "no_match_in_covered_sources" if matches else "name_not_found_anywhere",
            "query_name": name,
            "queried_taxonomy": self_taxonomy,
            "did_you_mean": matches,
            "note": (
                f"【查询诊断 · 非数据行】读到空 ≠ 该板块不存在。{tip} "
                "🔴 分类表里没有这个名字 ≠ 市场上没有这类公司(#596 · DEC-219 §5):要答「A 股有没有上市载体」"
                "走 `resolve_security(name)` 按名找码,不许拿本诊断当否定存在的依据。"
            ),
        }
    ]


def _series_stopped(conn: Any, kind: str, name: str) -> tuple[Any, Any, Any] | None:
    """(该名首行日, 该名末行日, 表内最新日) —— 仅当该名**在表里**且末行早于表内最新日;其余返 None(`#775`)."""
    table, name_col = _FLOW_TABLES[kind]
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT MIN(snapshot_date) AS name_first, MAX(snapshot_date) AS name_last, "  # noqa: S608 · 白名单常量
            f"       (SELECT MAX(snapshot_date) FROM {table} WHERE period = 'day') AS table_last "
            f"FROM {table} WHERE period = 'day' AND {name_col} = %(q)s",
            {"q": name},
        )
        row = cur.fetchone()
    if row is None:
        return None
    # 铁律 26 对偶:db_session 池连接与直连两种 row factory 都认
    first, last, table_last = (
        (row.get("name_first"), row.get("name_last"), row.get("table_last"))
        if isinstance(row, dict)
        else (row[0], row[1], row[2])
    )
    if last is None or table_last is None or last >= table_last:
        return None
    return first, last, table_last


def _effective_flow_days(period: str, days_back: int | None) -> int | None:
    """P0-2(DEC-166)· 求累加窗口天数 · days_back 优先 · realtime 且无 days_back → None(单日路径)"""
    if days_back is not None:
        return days_back
    return _FLOW_PERIOD_TO_DAYS.get(period)


#: 二级行业只有一个三级子行业时,两行数字逐位相同(10-16 有 27 对:证券=证券Ⅲ · 影视院线=影视院线Ⅲ …)⇒ 排行去重前多取的行数
_FLOW_DUP_OVERFETCH = 40
_FLOW_CONSTITUENT_BREAK_RATIO = 0.5


def dedupe_level3_twins(rows: list[dict[str, Any]], name_col: str) -> list[dict[str, Any]]:
    """去掉与同名二级行业逐位相同的三级「Ⅲ」行(纯函数 · 2026-10-18 周会 #963 ①):名额留给第 16 名,不改任何数."""
    names = {str(r.get(name_col) or ""): r for r in rows}
    out: list[dict[str, Any]] = []
    for r in rows:
        nm = str(r.get(name_col) or "")
        base = names.get(nm[:-1]) if nm.endswith("Ⅲ") else None
        if (
            base is not None
            and base.get("main_net_inflow_yi") == r.get("main_net_inflow_yi")
            and base.get("company_count_end", base.get("company_count"))
            == r.get("company_count_end", r.get("company_count"))
        ):
            continue
        out.append(r)
    return out


def mark_constituent_breaks(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """窗内成分数首尾差一倍以上 ⇒ 行上标 `constituent_break` + 一句读法(纯函数 · 周会 #963 ②)· 不改数."""
    for r in rows:
        a, b = r.get("company_count_start"), r.get("company_count_end")
        if a is None or b is None:
            continue
        try:
            lo, hi = sorted((float(a), float(b)))
        except (TypeError, ValueError):
            continue
        if hi > 0 and lo / hi < _FLOW_CONSTITUENT_BREAK_RATIO:
            r["constituent_break"] = True
            r["constituent_break_note"] = (
                f"窗内成分数 {a} → {b}(断点 · 跨断点的累加净额与复合涨幅不可比 · 只读断点之后那一段)"
            )
    return rows


def mark_shared_leaders(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """榜上几行的窗末领涨是同一只票 ⇒ 每行标 `leader_shared_n` + 一句读法(纯函数 · 周会 `#1009` ① · 2026-10-25)· 不改数.

    一只票同时挂在好几个概念里 ⇒ 概念累加榜前列可能是同一只票撑起来的几行(10-25 周会:301313 凡拓数创是 4 行的窗末领涨 ·
    688787 海天瑞声 2 行 · 上周 300006 莱美药业 6 行),读方只能人工看 `leader_stock` 列去重。只标窗末领涨(表里只存这一只),
    不代表其余成分没有重叠。
    """
    from collections import Counter

    n = Counter(str(r["leader_stock"]) for r in rows if r.get("leader_stock"))
    for r in rows:
        k = str(r.get("leader_stock") or "")
        if k and n[k] >= 2:
            r["leader_shared_n"] = n[k]
            r["leader_shared_note"] = (
                f"窗末领涨 {k} 同时是本榜 {n[k]} 行的窗末领涨 ⇒ 这几行可能是同一只票撑的,数「几条线在进钱」时按一条算再核成分"
            )
    return rows


def query_flow_accumulated(
    kind: str,
    name: str | None,
    n_days: int,
    anchor_date: date_type | None,
    limit: int,
    order_by: str = "net",
    now: date_type | None = None,
) -> list[dict[str, Any]]:
    """近 N 个交易日逐日累加(包一层:行业排行去掉二级 / 三级孪生行 · 成分断点打标 · 2026-10-18 周会 #963)."""
    dedupe = kind == "industry" and not name
    rows = _query_flow_accumulated_raw(
        kind,
        name,
        n_days,
        anchor_date,
        limit + (_FLOW_DUP_OVERFETCH if dedupe else 0),
        order_by,
        now,
    )
    if dedupe and rows and _FLOW_TABLES.get(kind):
        rows = dedupe_level3_twins(rows, _FLOW_TABLES[kind][1])[:limit]
    rows = mark_constituent_breaks(rows)
    return mark_shared_leaders(rows) if kind == "concept" and not name else rows


def _query_flow_accumulated_raw(
    kind: str,
    name: str | None,
    n_days: int,
    anchor_date: date_type | None,
    limit: int,
    order_by: str = "net",
    now: date_type | None = None,
) -> list[dict[str, Any]]:
    """近 N 个交易日逐日累加(DEC-166 P0-2 · DEC-230 D2 单一序列).

    kind: 'industry' | 'concept'。name None = 全板按累加净额 top N 排序。
    anchor_date: 窗口锚点(None = 今天北京)· 窗口 = trade_calendar 中 ≤ 锚点的最近 N 个交易日;
    锚点是今天而今天的行还没写(19:30 前)⇒ 窗口不含今天(那不是缺口,是还没到写的时刻)。

    返回行含:window_start/window_end/window_days/actual_days/partial_window + series_source='ifind'
    + 累加值 inflow_yi/outflow_yi(iFinD 口径 NULL)/main_net_inflow_yi(SUM)+ avg_change_pct_compound
    (板块指数涨跌幅逐日复合)+ company_count_start/end + leader_stock(窗末日)。

    order_by:'net'(默认 · 累加净额倒序)/ 'zscore'(z = (本窗累加 − 自身近 60 交易日滚动同宽窗均值) / 标准差 ·
    「相对自己常态有多异常」· 重叠窗 ⇒ 排序刻度非显著性检验 · 2026-08-19 议题1)
    / 'change'(窗内板块指数复合涨幅倒序 · 全表排 · 2026-10-07 周会 #838 ③ 漏机会对账宇宙)。
    """
    if kind not in _FLOW_TABLES:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="flow_accumulate",
            root_cause=f"kind={kind!r} 必须 'industry'/'concept'",
        )
    if order_by not in ("net", "zscore", "change"):
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="flow_accumulate",
            root_cause=f"order_by={order_by!r} 必须 'net'/'zscore'/'change'",
        )
    table, name_col = _FLOW_TABLES[kind]
    # `now` 可注入(`pending_work#279`):「今天的行写了没有」决定窗口含不含今天
    today = now or today_cn()
    anchor = anchor_date or today

    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT EXISTS (SELECT 1 FROM {table} WHERE period = 'day' AND snapshot_date = %(t)s)",  # noqa: S608
                {"t": today},
            )
            today_written = bool((cur.fetchone() or [False])[0])
            win_sql = (
                "SELECT trade_date FROM trade_calendar "
                "WHERE is_trading_day AND trade_date <= %(anchor)s "
            )
            if not today_written:
                win_sql += "AND trade_date <> %(today)s "
            win_sql += "ORDER BY trade_date DESC LIMIT %(n)s"
            cur.execute(win_sql, {"anchor": anchor, "n": n_days, "today": today})
            window = [r[0] for r in cur.fetchall()]
            if not window:
                raise MCPServerError(
                    component="mcp/query-intraday",
                    operation="flow_accumulate_window",
                    root_cause=(
                        f"trade_calendar 无 ≤{anchor} 可用交易日 · 检查日历同步"
                        "(scripts/scheduler/sync_trade_calendar.py · 每季度手跑)"
                    ),
                )
            window_start, window_end = min(window), max(window)

            if order_by == "zscore" and not name:
                # 🔴 `#707`(2026-09-21):z 榜的「本窗」必须锚在**表里最后一个有行的日子**,不是日历上的最后一个交易日。
                #    此前 `cur` 要求 `snapshot_date = win_end`(日历日)⇒ 写方停在 09-16 而日历已到 09-18 的那几天,
                #    四种参数组合**全部返空**(ICR 09-20 现查 · 发现腿整周失效),而 net 模式同一情形返 partial 行。
                #    改法:窗尾回退到表内最新日,窗首按交易日历同宽重取;差多少天如实带出(`window_end_source` /
                #    `calendar_window_end` / `stale_trading_days`),读方能看见「z 榜是旧窗」而不是「z 榜没有」。
                cur.execute(
                    f"SELECT max(snapshot_date) FROM {table} "  # noqa: S608 · 表名来自模块内白名单常量
                    "WHERE period = 'day' AND snapshot_date <= %(e)s",
                    {"e": window_end},
                )
                latest_written = (cur.fetchone() or [None])[0]
                z_start, z_end, z_end_source, stale_td = window_start, window_end, "calendar", 0
                if latest_written is not None and latest_written < window_end:
                    z_end, z_end_source = latest_written, "table_latest"
                    cur.execute(
                        "SELECT trade_date FROM trade_calendar WHERE is_trading_day "
                        "AND trade_date <= %(a)s ORDER BY trade_date DESC LIMIT %(n)s",
                        {"a": z_end, "n": n_days},
                    )
                    zwin = [r[0] for r in cur.fetchall()]
                    z_start = min(zwin) if zwin else z_end
                    stale_td = sum(1 for d in window if d > z_end)
                z_sql = (
                    "WITH hist_dates AS ("  # noqa: S608 · 表名来自模块内白名单常量
                    "  SELECT trade_date FROM trade_calendar"
                    "  WHERE is_trading_day AND trade_date <= %(win_end)s"
                    "  ORDER BY trade_date DESC LIMIT %(hist_days)s"
                    "), daily AS ("
                    f"  SELECT snapshot_date, {name_col} AS nm, main_net_inflow_yi"
                    f"  FROM {table}"
                    "  WHERE period = 'day'"
                    "    AND snapshot_date IN (SELECT trade_date FROM hist_dates)"
                    "), roll AS ("
                    "  SELECT nm, snapshot_date,"
                    "    SUM(main_net_inflow_yi) OVER w AS win_sum,"
                    "    COUNT(*) OVER w AS win_n"
                    "  FROM daily"
                    "  WINDOW w AS (PARTITION BY nm ORDER BY snapshot_date"
                    "    ROWS BETWEEN %(n)s - 1 PRECEDING AND CURRENT ROW)"
                    "), cur AS ("
                    "  SELECT nm, win_sum FROM roll"
                    "  WHERE snapshot_date = %(win_end)s AND win_n >= %(n)s"
                    "), hist AS ("
                    "  SELECT nm, AVG(win_sum) AS z_mu, STDDEV_SAMP(win_sum) AS z_sd,"
                    "    COUNT(*) AS z_n_hist"
                    "  FROM roll WHERE snapshot_date < %(win_end)s AND win_n >= %(n)s"
                    "  GROUP BY nm"
                    ") SELECT c.nm, ROUND(c.win_sum::numeric, 4) AS main_net_inflow_yi,"
                    "  ROUND(h.z_mu::numeric, 4) AS z_mu, ROUND(h.z_sd::numeric, 4) AS z_sd,"
                    "  h.z_n_hist,"
                    "  ROUND(((c.win_sum - h.z_mu) / NULLIF(h.z_sd, 0))::numeric, 2) AS z_score"
                    " FROM cur c LEFT JOIN hist h ON h.nm = c.nm"
                    " ORDER BY z_score DESC NULLS LAST LIMIT %(limit)s"
                )
                cur.execute(
                    z_sql,
                    {
                        "win_end": z_end,
                        "n": n_days,
                        "hist_days": _FLOW_Z_BASELINE_DAYS + n_days,
                        "limit": limit,
                    },
                )
                z_cols = [name_col, "main_net_inflow_yi", "z_mu", "z_sd", "z_n_hist", "z_score"]
                z_rows = cur.fetchall()
                cur.execute(
                    "SELECT trade_date FROM trade_calendar WHERE is_trading_day "
                    "AND trade_date <= %(a)s ORDER BY trade_date DESC LIMIT %(n)s",
                    {"a": z_end, "n": n_days},
                )
                z_window_days = [r[0] for r in cur.fetchall()]
                z_flags = _caliber_flags(_dc_fill_days(cur, table, z_window_days))
                out_z: list[dict[str, Any]] = []
                for zr in z_rows:
                    dz = _row_to_dict(zr, z_cols)
                    dz.update(
                        {
                            "period": f"{n_days}d",
                            "order_by": "zscore",
                            "window_start": z_start.isoformat(),
                            "window_end": z_end.isoformat(),
                            "window_days": n_days,
                            # `#707` · 窗尾是表内最新日还是日历日;差几个交易日 · 读方按此标「旧窗」
                            "window_end_source": z_end_source,
                            "calendar_window_end": window_end.isoformat(),
                            "stale_trading_days": stale_td,
                            "data_source": "ifind",
                            "z_baseline_days": _FLOW_Z_BASELINE_DAYS,
                            # DEC-252:本窗内的东财成分求和日(iFinD 当日缺行兜底)· 无 ⇒ 纯 iFinD
                            **z_flags,
                        }
                    )
                    out_z.append(dz)
                return out_z

            extra_latest = ""
            if kind == "concept":
                extra_latest = (
                    ", (ARRAY_AGG(leader_change_pct ORDER BY snapshot_date DESC))[1] "
                    "AS leader_change_pct"
                )
            name_filter = ""
            agg_params: dict[str, Any] = {"win": window, "limit": limit}
            if name:
                name_filter = f"AND {name_col} = %(name)s "
                agg_params["name"] = name
            # 🔴 `#775`(2026-09-28 · 周会登记):**rank 模式只排「窗尾还在写」的板块**。
            #    `industry_flow_history` 09-16 前每日 714 行、09-17 起恰 347 行(= 现行目录 881/884 段);
            #    退出目录的 367 个旧名(tushare 遗留 700 段「…(A股)」「…指数」两族 · DEC-230 切换夜停写 ·
            #    见 `src/fetch/ifind_capflow.py` §3「板块求和」段注释)06-09~09-16 的旧行仍在表里 ⇒ 20 日窗 rank
            #    前 120 行里 63 行是停写的旧名(它们的 SUM 只含停写前几天,却与现行板块并排排名)。
            #    判据与证据包「慢涨盲区」页 / 雷达应到集合同一条:该名窗内最后一行 = 表内窗内最新日
            #    (`evidence_pack_render` 慢涨页 HAVING · `sector_state._radar_universe`)。
            #    写方按日整批一个事务落(`write_boards`)⇒ 不会出现「当天写了一半」把现行板块误滤掉。
            #    单名模式不滤(按名字查旧板块的历史仍然合法),改为随行交出 last_snapshot_date 让读方看得见它停在哪天。
            live_end = (
                f"(SELECT MAX(snapshot_date) FROM {table} "  # noqa: S608 · 表名来自模块内白名单常量
                "WHERE period = 'day' AND snapshot_date = ANY(%(win)s))"
            )
            having = "" if name else f"HAVING MAX(snapshot_date) = {live_end} "
            agg_sql = (
                f"SELECT {name_col}, "  # noqa: S608 · 表名/列名来自模块内白名单常量
                "COUNT(*) AS actual_days, "
                "SUM(inflow_yi) AS inflow_yi, "
                "SUM(outflow_yi) AS outflow_yi, "
                "SUM(main_net_inflow_yi) AS main_net_inflow_yi, "
                "ROUND(((EXP(SUM(CASE WHEN avg_change_pct IS NULL THEN NULL "
                "ELSE LN(GREATEST(1.0 + avg_change_pct::float8 / 100.0, 1e-4)) END)) "
                "- 1.0) * 100.0)::numeric, 4) AS avg_change_pct_compound, "
                "COUNT(avg_change_pct) AS change_pct_days, "
                "(ARRAY_AGG(company_count ORDER BY snapshot_date ASC))[1] AS company_count_start, "
                "(ARRAY_AGG(company_count ORDER BY snapshot_date DESC))[1] AS company_count_end, "
                "(ARRAY_AGG(leader_stock ORDER BY snapshot_date DESC))[1] AS leader_stock, "
                "MAX(snapshot_date) AS last_snapshot_date, "
                f"{live_end} AS table_last_snapshot_date"
                f"{extra_latest} "
                f"FROM {table} "
                "WHERE period = 'day' "
                "AND snapshot_date = ANY(%(win)s) "
                f"{name_filter}"
                f"GROUP BY {name_col} "
                f"{having}"
                + (
                    # 🔴 2026-10-07 周会 #838 ③:按窗内复合涨幅排(全表 · 不先按净额截)—— 「净额前 30 里挑涨幅」
                    #    会让净流出的慢涨板块永远进不了漏机会对账宇宙(周会 §1 用它取 20 日涨幅 top15)
                    "ORDER BY avg_change_pct_compound DESC NULLS LAST "
                    if order_by == "change"
                    else "ORDER BY SUM(main_net_inflow_yi) DESC NULLS LAST "
                )
                + "LIMIT %(limit)s"
            )
            agg_cols = [
                name_col,
                "actual_days",
                "inflow_yi",
                "outflow_yi",
                "main_net_inflow_yi",
                "avg_change_pct_compound",
                "change_pct_days",
                "company_count_start",
                "company_count_end",
                "leader_stock",
                "last_snapshot_date",
                "table_last_snapshot_date",
            ]
            if kind == "concept":
                agg_cols.append("leader_change_pct")
            cur.execute(agg_sql, agg_params)
            rows = cur.fetchall()
            acc_flags = _caliber_flags(_dc_fill_days(cur, table, window))
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="flow_accumulate",
            root_cause=f"{kind} flow 累加查询失败: {e}",
        ) from e
    finally:
        conn.close()

    out: list[dict[str, Any]] = []
    for row in rows:
        d = _row_to_dict(row, agg_cols)
        actual = int(d.get("actual_days") or 0)
        last = d.pop("last_snapshot_date", None)
        table_last = d.pop("table_last_snapshot_date", None)
        d.update(
            {
                "period": f"{n_days}d",
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
                "window_days": n_days,
                "partial_window": actual < n_days,
                "data_source": "ifind",
                # DEC-252:窗内东财成分求和日(iFinD 当日缺行兜底)· 无 ⇒ series_source='ifind'
                **acc_flags,
            }
        )
        if name:
            # `#775` · 单名模式交出「这个名字窗内最后一行在哪天」;早于表内窗内最新日 ⇒ 序列已停写
            #   (ISO 日期串字典序 = 时间序)· rank 模式行按判据恒等于表内最新日,不重复印
            stale = bool(last and table_last and str(last) < str(table_last))
            d["last_snapshot_date"] = last
            d["table_last_snapshot_date"] = table_last
            d["stale_series"] = stale
            if stale:
                d["stale_note"] = (
                    f"「{name}」窗内最后一行是 {last},表内同窗最新日是 {table_last} ⇒ 这个名字已停写"
                    "(多为板块目录换代:2026-09-17 DEC-230 换源夜退出目录的 tushare 遗留「…(A股)」「…指数」两族即此类)。"
                    f"累加值只含 {last} 及以前的行,**不要与现行板块并排比量级**;rank 模式不排它。"
                )
        out.append(d)
    return out




def _caliber_flags(dc_days: list[date_type]) -> dict[str, Any]:
    """窗内东财成分求和日 ⇒ `mixed_caliber=True` + `dc_fill_days` + 口径说明;无 ⇒ 纯 iFinD(纯函数 · DEC-252)."""
    days = sorted({d for d in dc_days if d is not None})
    out: dict[str, Any] = {
        "mixed_caliber": bool(days),
        "series_source": "ifind+dc_sum" if days else "ifind",
    }
    if days:
        out["dc_fill_days"] = [d.isoformat() for d in days]
        out["caliber_note"] = (
            f"窗内 {len(days)} 日({'、'.join(d.strftime('%m-%d') for d in days)})iFinD 当日个股资金流缺行 ⇒ "
            "该日板块行 = 东财口径个股资金流按同一份 iFinD 成员求和(DEC-252 · 板块级对账 Pearson 0.96~0.996 · "
            "|净额|≥5 亿同号 96%~100% · 量级中位比 0.94~1.18)⇒ 方向与排序可读;"
            "**|单日净额| < 5 亿的板块两家符号不稳**(09-22 半导体 iFinD +2.7 vs 东财 −6.8);"
            "**贴着阈值(±15% 内)的结算等 iFinD 回补后再结**"
        )
    return out


def _dc_fill_days(cur: Any, table: str, days: list[date_type]) -> list[date_type]:
    """窗内哪几天是东财成分求和行(整日兜底 · 按日判)· 列未建 / 读失败 ⇒ []."""
    if not days:
        return []
    try:
        cur.execute(
            f"SELECT DISTINCT snapshot_date FROM {table} "  # noqa: S608 · 表名来自模块内白名单常量
            "WHERE period = 'day' AND snapshot_date = ANY(%(d)s) AND source_vendor <> 'ifind'",
            {"d": list(days)},
        )
        return [r[0] for r in cur.fetchall()]
    except psycopg.Error as e:
        logger.warning(
            f"_dc_fill_days · {table} 补源日查询失败 ⇒ 返 [] 按「纯 iFinD 口径」处理,窗内混口径日可能漏标 · "
            f"{type(e).__name__}: {e!s:.100}"
        )
        cur.connection.rollback()
        return []


def query_industry_index_pg(input_data: IndustryIndexInput) -> list[dict[str, Any]]:
    """同花顺行业指数日 K(DEC-230 D3 · iFinD `ths_hq` 单写 `ths_concept_daily`).

    原表 `industry_index_history`(akshare 同花顺数据中心 · 按行业名存)与 881 二级行业 `.TI` 日 K
    逐日同值(2026-09-15 半导体 收盘 15864.309 两边相等)⇒ 收编。返回契约不变:
    `volume` 为**股**(表里 `vol` 是手 × 100),`amount` 为元。同名先取二级(881)再取三级(884)。
    """
    sql = (
        "SELECT i.name AS sector_name, d.trade_date, d.open, d.high, d.low, d.close, "
        "(d.vol * 100)::bigint AS volume, d.amount "
        "FROM ths_concept_daily d JOIN ths_concept_index i ON i.ts_code = d.ts_code "
        "WHERE d.ts_code = (SELECT t.ts_code FROM ths_concept_index t "
        "WHERE t.type = 'I' AND t.name = %(sector_name)s ORDER BY t.ts_code LIMIT 1) "
        "AND d.trade_date BETWEEN %(start_date)s AND %(end_date)s "
        "ORDER BY d.trade_date DESC LIMIT %(limit)s"
    )
    params = {
        "sector_name": input_data.sector_name,
        "start_date": input_data.start_date,
        "end_date": input_data.end_date,
        "limit": input_data.limit,
    }
    columns = ["sector_name", "trade_date", "open", "high", "low", "close", "volume", "amount"]
    conn = _connect_pg()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return _add_data_source([_row_to_dict(row, columns) for row in rows])
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/query-intraday",
            operation="pg_query_industry_index",
            root_cause=f"SELECT ths_concept_daily (industry) failed: {e}",
        ) from e
    finally:
        conn.close()


# ────────────────────────────────────────────────────────────
# 6 · MCP server 构建
# ────────────────────────────────────────────────────────────


def build_query_intraday_server() -> FastMCP:
    """构建 query-intraday-mcp · 6 query tools + health_ping(auto)."""
    server = make_mcp_server(
        name="query-intraday-mcp",
        instructions=(
            "DEC-068 盘中分析 + 历史 K 线读取 MCP · 本地 fetch job 与 LLM 定时任务写入 PG 后(现役名单以 "
            "`docs/generated/JOBS.md` / `TASKS.md` 为准)· 下游任务读上游时调用。 query tool 分对应 PG 表: "
            "intraday_analysis(query_intraday)/ daily_regime(query_regime)/  "
            "daily_quotes(query_daily_quotes · iFinD 收盘单写 · "
            "query_alpha158_factors · DEC-098 P6 Alpha158 子集粗筛信号 point-in-time "
            "informational)/  regime_context(query_regime_context · DEC-091 P3 三源合一 · "
            "夜链链头前置必读[mainline_review 研判场 → daily_council 裁决庭])/  "
            "sentiment_phase_daily(query_sentiment_phase · 情绪五相 · 🔴 **DEC-212 §1.5 / DEC-210 E-5 "
            "起是显示标签**,不再调信封/赔率/哨兵/兑现窗;**环境档是另一回事** = 环境档信号(五亏钱 · 六赚钱 · DEC-312)算出的总仓位上限 · DEC-283 R1 · 读 `query_battle_plan`)。 错误返回 ToolError 含三字段 [component] operation → "
            "root_cause(DEC-008)。"
        ),
    )

    @server.tool(
        name="query_intraday",
        description=(
            "查询 PG intraday_analysis 表 · 本地 fetch job 与 LLM 定时任务写入(名单见 `docs/generated/JOBS.md` "
            "/ `TASKS.md`)。 task_id 指定 task(如 fetch_anomaly_5min / fetch_limit_up_15min)· 不指定全查。 "
            "category 类别 filter(news/capital_flow/anomaly/limit_up/theme/lhb/auction/ "
            "endgame/research/holdings/quotes)· 不指定全查。 stock_code 6 位股票代码(走 stock_codes text[] @> "
            "ARRAY 包含检查)。 freshness ∈ L1-L9(0013 schema 9 档)。 source_type ∈ "
            "{local_fetch/llm_analysis/llm_decision}。 days_back 回溯天数(默认 1 · 最大 90 · intraday 类高频防扫历史)"
            "。 limit 返回条数(默认 20 · 最大 200)。 返回 list[dict] · 含 id/date/task_id/category/scope/stock_cod"
            "es/ data_layer/analysis_layer/meta_layer/data_freshness/source_type/created_at。 🟢 "
            "DEC-154:include_layers=True(默认 · 全量三层)返三层素材包;False 精瘦只返元数据(列表扫一眼省 token · 全文走 "
            "get_intraday_analysis(id))。"
        ),
    )
    def query_intraday_tool(
        task_id: str | None = None,
        category: str | None = None,
        stock_code: OptCode = None,
        freshness: str | None = None,
        source_type: str | None = None,
        days_back: int = 1,
        limit: int = 20,
        include_layers: bool = True,
    ) -> list[dict[str, Any]]:
        try:
            input_data = IntradayQueryInput(
                task_id=task_id,
                category=category,
                stock_code=stock_code,
                freshness=freshness,  # type: ignore[arg-type]
                source_type=source_type,  # type: ignore[arg-type]
                days_back=days_back,
                limit=limit,
                include_layers=include_layers,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_intraday_input",
                root_cause=f"IntradayQueryInput validation failed: {e}",
            ) from e

        from src.mcp_shared.output_budget import fit_rows

        # DEC-252:market_mainline_daily 全量 59K 字符曾被宿主整条拦下(09-22 研判场)⇒ 超预算截断 + 说明行
        return fit_rows(
            query_intraday_pg(input_data),
            hint="传 limit 更小 / days_back=1,或按 id 走 get_intraday_analysis 单条取全文",
        )

    @server.tool(
        name="get_intraday_analysis",
        description=(
            "DEC-154 detail-on-demand · 单条 intraday_analysis 完整三层素材包(data_layer/"
            "analysis_layer/meta_layer)。配套 query_intraday(include_layers=False)精瘦列表:扫元数据拿 id"
            " → 对要深读的单条 get_intraday_analysis(id) 取全文(避免一次性多条三层 JSONB 全量 dump)。"
            " 返 dict | None(id 不存在自然返 None)。"
        ),
    )
    def get_intraday_analysis_tool(id: int) -> dict[str, Any] | None:
        select_cols = (
            "id, date, task_id, category, scope, stock_codes, "
            "data_layer, analysis_layer, meta_layer, "
            "data_freshness, source_type, created_at"
        )
        sql = f"SELECT {select_cols} FROM intraday_analysis WHERE id = %(id)s"  # noqa: S608 · 列名常量
        columns = [c.strip() for c in select_cols.split(",")]
        conn = _connect_pg()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, {"id": id})
                row = cur.fetchone()
            if row is None:
                return None
            return _add_data_source([_row_to_dict(row, columns)])[0]
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_get_intraday_analysis",
                root_cause=f"SELECT intraday_analysis (single) failed: {e}",
            ) from e
        finally:
            conn.close()

    @server.tool(
        name="query_regime",
        description=(
            "查询 PG daily_regime 表 · regime_check 06:55 交易日写 · 全 LLM task 必读。 date 指定日期 YYYY-MM-DD · "
            "None 走 latest=True 拿最新一行。 latest 拿最新一行(date 非空时自动忽略 latest)。 返回 dict 含 "
            "date/regime(early_bull/main_rise/top/correction/late_bear/oscillation)/ confidence(1-10)"
            "/analogies(JSONB)/reasons(JSONB)/computed_at · 或 None(无数据)。"
        ),
    )
    def query_regime_tool(
        date: str | None = None,
        latest: bool = True,
    ) -> dict[str, Any] | None:
        try:
            parsed_date = date_type.fromisoformat(date) if date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_regime_input",
                root_cause=f"date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = DailyTableInput(date=parsed_date, latest=latest)
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_regime_input",
                root_cause=f"DailyTableInput validation failed: {e}",
            ) from e

        return _query_daily_table_pg("daily_regime", input_data)

    @server.tool(
        name="query_regime_context",
        description=(
            "查询 PG regime_context 表 · 三源合一 regime feed(DEC-091 · P3)· "
            "regime_context_build 18:00 每交易日写(EOD 数据齐后)· **夜链链头前置必读"
            "(mainline_review 研判场→daily_council 裁决庭 · 背景读数 · 环境档另由收盘信号定 · DEC-283 R1)**。"
            " date 指定日期 YYYY-MM-DD · None 走 latest=True 拿最新一行。"
            " 三源:breadth(战术·全A涨跌)+ four-box(战略宏观·孤儿归宿·stale则缺位)+ "
            "汇金ETF代理(沪深300 vs breadth 护盘背离)· 两融延 P5。"
            " 返回 dict 含 date / composite_stance(risk_on/neutral/risk_off)/ "
            "offensive_defensive(offensive/balanced/defensive 攻防档)/ composite_confidence(1-10)/ "
            "breadth_regime / breadth_up_pct / macro_quadrant(Q1-Q4或None)/ macro_label / "
            "macro_growth_score / macro_inflation_score / national_team_signal(accumulate/neutral/distribute或None)/ "
            "margin_signal(P3恒None)/ source_presence(哪源在缺·红线9不静默)/ reasons / computed_at · 或 None(无数据)。"
            " ⚠️ 信号 informational(拍板-3 看但不否决)· composite_confidence 低=regime 信号弱(缺源/sideways)。"
        ),
    )
    def query_regime_context_tool(
        date: str | None = None,
        latest: bool = True,
    ) -> dict[str, Any] | None:
        try:
            parsed_date = date_type.fromisoformat(date) if date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_regime_context_input",
                root_cause=f"date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = DailyTableInput(date=parsed_date, latest=latest)
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_regime_context_input",
                root_cause=f"DailyTableInput validation failed: {e}",
            ) from e

        return _query_daily_table_pg("regime_context", input_data)

    @server.tool(
        name="query_sentiment_phase",
        description=(
            "查询 PG sentiment_phase_daily 表 · 情绪五相状态机(DEC-163 批 3)· "
            "双槽双行留痕(2026-07-23 0100 · PK (date,slot)):15:12 intraday 实时行(zt_pool+炸板池+spot 溢价)"
            "与 20:00 verified 真值行(limit_list_daily T-0)同日并存 · 本工具**默认返 verified · "
            "该日无 verified 则返 intraday**(返回体 slot 字段如实标读到哪槽 · 消费方必核 slot)。"
            " date 指定日期 YYYY-MM-DD · None 走 latest=True 拿最新日(同槽偏好)。"
            " 返回 dict 含 date / phase(ice冰点/repair修复/ferment发酵/climax高潮/ebb退潮)/ "
            "slot(intraday/verified)/ limit_up_count(涨停家数)/ max_board_height(最高连板)/ "
            "blowup_rate(炸板率 0-1)/ yesterday_limit_premium(昨涨停今日溢价 % = 赚钱效应)/ "
            "theme_top1_share(题材集中度 0-1)/ inputs_presence / reasons(判定理由+命中条款)/ "
            "computed_at · 或 None(无数据)。"
            " 🔴 **相位 = 显示标签,不是调制器**(DEC-212 §1.5 / DEC-210 E-5 · 2026-09-02 "
            "用户拍板(略)):它**不调仓位、不调兑现窗、不定腿型、不否决进场**"
            "(总仓位上限归**环境档**管 · 环境档收盘信号 · DEC-283 R1 / K8 · `query_battle_plan().gear` · 别把五相读成档位)。"
            "原 DEC-163 批 3 的相位调制表(冰点/退潮折半 · 发酵上浮 · 高潮兑现窗 · 折半腿次日重估)"
            "**已整套退役**,原文封存在 `_shared/_archive/SOFT_GATES_APPENDIX.md`(历史留档 · 不许照它执行)。"
            " ⚠️ 依据(审计 L11 F-06 · 决策日相位 × 系统买入 · 36 个交易日):发酵相上浮档那一格"
            "t20 **−4.5 / win 25%** 是全部相位里最差的一格,且该相下买入的买前 5 日涨幅均值 **+9.1%** "
            "—— 相位上浮与个股追高**同时发生**(五相判定读的全是市场级动量,对单票不敏感);"
            "上浮 ×1.25 与位置折价 ×0.75~0.85 在同一条链上互相抵消 ⇒ 两条规则合起来等于没有规则。"
            " ⇒ **你可以把相位写进理由与卡面,但不得据它调整任何档位或窗口**;"
            "翻案门:要恢复调制须拿反证推翻上面这组数(发酵相上浮档 t20 −4.5 / win 25%)并由用户当场重拍。"
            " ℹ️ 表另有 rt1000/rt1330 盘中三档粗估槽(DEC-199 · phase=NULL 只有 rt_coarse ·"
            "只喂 t1 面)—— **本工具刻意不返 rt 行**(五相语义纯净);t1 盘中相位粗估走"
            " holdings-read 的 query_t1_qualifier(行内 phase_rt 字段)。"
        ),
    )
    def query_sentiment_phase_tool(
        date: str | None = None,
        latest: bool = True,
    ) -> dict[str, Any] | None:
        try:
            parsed_date = date_type.fromisoformat(date) if date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_sentiment_phase_input",
                root_cause=f"date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = DailyTableInput(date=parsed_date, latest=latest)
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_sentiment_phase_input",
                root_cause=f"DailyTableInput validation failed: {e}",
            ) from e

        return _query_daily_table_pg("sentiment_phase_daily", input_data)

    @server.tool(
        name="query_active_directions",
        description=(
            "查询 PG active_directions 表 · 活跃主线方向(DEC-109 Phase 1b)· industry_chain_research 周日周锚轻会 / "
            "mainline_review 每晚写 · **「方向内点火榜」的『方向内』口径 = active 方向研究面**;🔴 庭候选面不限于 active 方向(另有市场主线页龙头 / 卡位票 · 方向外机械点火簇 · 研究选票回踩窗 · DEC-233 / DEC-227 / DEC-257 · 方向图缺不是落选理由)。 "
            "include_retired=False(默认)只返 `status='active'` · True 返**全部三态**(含 `retired` 与 `parked` · "
            "复盘/退役审计 + **周日周锚轻会(ICR)排序截断**用)。 🔴 **`parked` ≠ `retired`**(#424 · 0227 ·用户2026-09-08 拍板)"
            ":`retired` = 论点死了(证伪 / time_stop 到期 / ebb_tail 连续 10 个交易日);`parked` = **这周排不进前 "
            "10**,thesis / 链图 / 四价全保留,下周排得回来直接改回 active。周日周锚轻会(ICR)要对**全部方向(active ∪ parked ∪ 本周新发现)"
            "**统一重排,所以那一档必须传 True;夜链侧(研判场 / 庭 / 点火榜)一律用默认 False —— **parked 不进候选面**。 返回 "
            "list[dict](weight 倒序 · 多行)· 每条含 direction_key / direction_name / status / thesis(逻辑·"
            "产业驱动论点)/ weight / valuation_anchor(估值锚 {expected_profit,fair_value,target_price,exit_pri"
            "ce,basis})/ time_stop_date(时间止损)/ consensus_gap(共识差)/ key_stocks(链上关键标的)/ source_task / "
            "reasons / created_at / updated_at / retired_at。空 list = 暂无活跃方向(非故障)。 🟢 DEC-154 "
            "有界扫描(风险最低 · 默认决策语义不变):compact=False(默认)全列原样 ·**不砍 "
            "key_stocks/valuation_anchor/parallel_sectors 等决策必读列**;limit 默认不限(业务量小)。 🔴 **DEC-172 "
            "上下文纪律(2026-08-04 · 治 08-03 三次断流)**:全量拉 7 条方向 ≈15,000 "
            "tokens,且**此后每一轮都被重放**(上下文是存量不是流量,长任务真正会撞墙的是存量)。所以:① 只需要某几条方向时**必须**传 "
            "direction_keys=['ai_compute_chain',...] 精准取,禁止先拉全量再挑;② compact=True 现在真压缩四处长文本(thesis "
            "200 / consensus_gap 300 / reasons 前 3 条 + reasons_total_n / valuation_anchor.basis 200 "
            "**+ provisional_deltas 逐条 text 200 / evidence 150**(ISSUE-0816K 2026-08-17 补 · 它此前不进 "
            "compact,而 08-16 真核它占 compact 输出的 51%)· 回执带 compact_truncated 列明截了什么 · ⚠️ 截断清单**含 "
            "`kill_conditions(7→5)`**:compact 档拿不到 kill 全文)。 🔴 **第四档 `fields=[...]` 列投影(2026-09-16 · `#590` / `#644`)= "
            "「够逐字引用某一列」**:只返 direction_key + 点名的列,**全文不截、不压、不带 provisional_deltas**(compact / summary 被忽略)—— "
            "要 kill 条款全文 `fields=['kill_conditions']`(单条 1~4K 字符);要整份 key_stocks 而不被 7~14 万字符的 deltas 撑爆 "
            "`fields=['key_stocks']`;合法列名 = 本工具返回的各列名,非法拒收。**改一格走 `edit_direction_list_item`,不再整块回写**"
            "(**没有叫 `get_active_direction` 的 MCP 工具** —— 那是 DB 层函数名,2026-09-13 订正)。 "
            "provisional_deltas = 方向增量(DEC-172 · daily_council 段3 append)· "
            "默认只回未消化条目。 🔴 **summary=True 第三档(ISSUE-0816K)= 骨架 + "
            "计数**(direction_key/name/status/weight/time_stop_date/updated_at + key_stocks_n + "
            "key_stock_codes + provisional_deltas_n + has_valuation_anchor + summary_mode=true)· "
            "**专供周度全量对照**(周日周锚轻会(ICR)第一件事就是读全部 active 做对照,与①的『精准取』纪律天然冲突 —— 补这一档而不是让它去违反纪律)。 ⚠️ "
            "三档语义不可混用:**summary=够点名 / compact=够判断 / 全量=够引用**;拿 summary 做方向层判断会缺 thesis/估值锚/共识差,判断必须回 "
            "compact 或全文档。 summary 与 compact 同传时 summary 胜。"
        ),
    )
    def query_active_directions_tool(
        include_retired: bool = False,
        limit: int | None = None,
        compact: bool = False,
        direction_keys: list[str] | None = None,
        include_consumed_deltas: bool = False,
        summary: bool = False,
        fields: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        from src.db import active_directions as ad_db

        try:
            return ad_db.query_active_directions(
                include_retired=include_retired,
                limit=limit,
                compact=compact,
                direction_keys=direction_keys,
                include_consumed_deltas=include_consumed_deltas,
                summary=summary,
                fields=fields,
            )
        except ValueError as e:  # fields 非法列名等入参错 · 拒收原因原样回
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_active_directions_input",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_active_directions",
                root_cause=f"SELECT active_directions failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_early_footprint",
        description=(
            "🔴 DEC-263(2026-10-03)池内打分**停写**:本表只剩 source=footprint_discovery(池外发现)的新行,历史行留读;"
            "观察层早期信号改读 `query_game_state` 的 accumulate_sig / sig_basis(机构脚印六条 · 建仓签名),consensus 源权重已归零。 "
            "查询 PG early_footprint_scores · 观察层(candidate_pool active)吸筹/领先脚印分(DEC-109 Phase 1c · 历史)· "
            "EOD 22:00 纯 SQL 6 源打分(**头号=consensus EPS 上修起点** + 户数降集中升/折价大宗承接/缩量/质押稳/增持)· "
            "**daily_council 段2 在 active 方向内按 composite_score 做早期信号排序**。 code 单码 6 位(None 全批)· "
            "score_date 指定日 YYYY-MM-DD(None 取最新一批)· min_score composite_score 下限阈值。 返回 "
            "list[dict](composite_score 倒序)· 每条含 score_date/code/composite_score(0-1 · 奖励多源印证 · "
            "缺源不贡献)/signals(6 子信号 {value,sub_score,present})/coverage_count(0-6 证据广度)"
            "/consensus_present(头号上修是否成熟)/source/computed_at。 空 list = 暂无打分(非故障)· "
            "consensus_present=false 属正常(writer 注册后数周累积成熟 · L7)。 🔴 DEC-123 信号方向读法(2026-06-10 治富瀚微误读)"
            ":**present=true 只表示『有该类活动』不表示方向** — insider_buying.present=true 完全可能是净减持(如 300613 "
            "buy_cnt=0/sell_cnt=5 · sub_score=0.0 · 大股东三步清仓)!**判方向唯一看 sub_score**(insider_buying "
            "sub_score>0 才是净增持 · =0 即净减持或持平)· 引用任何子信号必须写明 sub_score + value 明细(buy_cnt/sell_cnt)· "
            "禁止把 present 渲染成『insider_buying=True』类布尔结论。 🟢 DEC-154 有界扫描:limit 默认 50(composite_score "
            "DESC 取头部 · clamp≤200)· include_signals=False(默认)精瘦只返标量排序锚 + volume_contraction 单维(§3.7 "
            "闸用)· 需完整 6 子信号(DEC-123 方向钻取)传 include_signals=True 或 get_early_footprint(code) 单取。"
        ),
    )
    def query_early_footprint_tool(
        code: OptCode = None,
        score_date: str | None = None,
        min_score: float | None = None,
        limit: int = 50,
        include_signals: bool = False,
    ) -> list[dict[str, Any]]:
        from src.db import early_footprint_scores as efp_db

        parsed_date: date_type | None = None
        if score_date:
            try:
                parsed_date = date_type.fromisoformat(score_date)
            except (ValueError, TypeError) as e:
                raise MCPServerError(
                    component="mcp/query-intraday",
                    operation="validate_early_footprint",
                    root_cause=f"score_date 必须 YYYY-MM-DD · 收到 {score_date!r}",
                ) from e
        try:
            return efp_db.query_early_footprint(
                code=code,
                score_date=parsed_date,
                min_score=min_score,
                limit=limit,
                include_signals=include_signals,
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_early_footprint",
                root_cause=f"SELECT early_footprint_scores failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="get_early_footprint",
        description=(
            "🔴 DEC-263(2026-10-03)池内打分停写(表留读 · 新行只有 footprint_discovery)· 早期信号读 query_game_state accumulate_sig。 "
            "DEC-154 detail-on-demand · 单码取完整脚印分(含 signals 6 子信号整包 · consensus 权重 0)· "
            "配套 query_early_footprint 精瘦默认:扫描拿名单 → 对深研标的逐只 get_early_footprint(code) "
            "取完整证据包(避免一次性全量 dump 灌主上下文)。"
            " code 单码 6 位 · score_date 指定日 YYYY-MM-DD(None 取该码最新)· "
            "返 dict | None(不存在自然返 None · 非故障)。signals 方向读法同 query_early_footprint(DEC-123:看 sub_score)。"
        ),
    )
    def get_early_footprint_tool(
        code: Code, score_date: str | None = None
    ) -> dict[str, Any] | None:
        from src.db import early_footprint_scores as efp_db

        parsed_date: date_type | None = None
        if score_date:
            try:
                parsed_date = date_type.fromisoformat(score_date)
            except (ValueError, TypeError) as e:
                raise MCPServerError(
                    component="mcp/query-intraday",
                    operation="validate_get_early_footprint",
                    root_cause=f"score_date 必须 YYYY-MM-DD · 收到 {score_date!r}",
                ) from e
        try:
            return efp_db.get_score(code=code, score_date=parsed_date)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 None
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_get_early_footprint",
                root_cause=f"SELECT early_footprint_scores (single) failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_intraday_readings",
        description=(
            "🔴 `#532`(2026-09-10):`intraday_readings_5min` 九列的**唯一 MCP 读口**"
            "(此前只有就绪包文件一条通道:2026-09-10 包缺席一次,作战台整档读数不可得,只能退回实时报价凑依据)。"
            " codes 6 位码列表(必填 · ≤60);trade_date 默认今日(ISO);latest_only=True(默认)每码只返最新一行,"
            "False 返当日全部 5 分钟行(limit 默认 200 · 最大 1000 · ts DESC)。"
            " 返 list[dict]:code / ts / trade_date / buckets / price / pct_change / vwap / vwap_rel / vwap_slope /"
            " up_min_share / up_min_share_slope / big_net_5m / big_net_day / buy_sell_ratio / ask_pressure / bid_support /"
            " seal_ratio / blowup_cnt / boards / first_seal_time / dir_limit_cnt / dir_blowup_cnt / mkt_limit_up_cnt /"
            " mkt_limit_down_cnt 等 —— 与就绪包「读数表」**同源同口径**(写方 `intraday_readings.py` · 每 5 分钟)。"
            " 空 list = 该码当日无读数(不在三类票面:持仓 ∪ armed 腿 ∪ 当日点火票),**不是故障**;"
            " 作战台 spec(`endgame_plan`)§2.2 / §5 的条件语言按这九列写,包缺席时来这里取,不许退回实时报价凑。"
            " 🔴 `#689`:latest_only 每行另带 `batch_ts`(当日最新一轮)与 **`stale_minutes`**(本行落后最新一轮几分钟)——"
            " ≥15 = **停更行**,读数不代表现在(扳机对它不求值、就绪包标「停更」);当日进过点火桶的票写方已留桶续写到收盘。"
            " 🟢 DEC-283 第二档 S0(2026-10-12):点火桶并上全池源(盘中涨停池快照 ∪ 全 A 快照封板态)—— 10 点后才封的首板也有行"
            "(`sources.board` = `ok:late_seal:*`)。include_s0=True(默认)每行加 **`s0`**(同一轮 `s0_readings_5min` · 每 5 分钟):"
            " pct_change / speed_5min(个股 5 分钟涨速)/ rel_index(相对所在板指数 · 百分点)/ rel_industry + industry_name +"
            " industry_rank(相对同花顺二级行业成分等权中位 · 名次 1 = 最强)/ top_concept_name + top_concept_rank(所属最强概念)/"
            " rel_direction + direction(相对所属 active 方向研究面中位)/ main_net_yi + main_net_delta_yi(主力净额 = 特大 + 大 ·"
            " 与 big_net_day 同口径 · Δ = 本轮 − 上一轮)/ active_large_buy_yi / active_large_sell_yi / active_large_net_delta_yi"
            "(iFinD 实时主动大单 · 与 get_large_order_tick 同口 · **与主力净额两套口径不互相校验**);缺 ⇒ `s0=None` + `s0_missing` 原因。"
            " 读数表没有行、但在 S0 面(三类票 ∪ 当日涨停 / 炸板池)的码另回 **`s0_only=true`** 行(latest_only=False 时回当日逐轮)。"
            " 板块强度排序(概念 / 二级行业 · 成分等权中位涨幅 · 5 分钟涨速分位)· 八个指数 · 中证500 ETF 10:30 相对强度(informational)"
            " · active 方向强度 ⇒ `query_intraday(task_id='s0_readings_5min', limit=1)`。只是读数,不是开关。"
        ),
    )
    def query_intraday_readings_tool(
        codes: CodeList,
        trade_date: str | None = None,
        latest_only: bool = True,
        limit: int = 200,
        include_s0: bool = True,
    ) -> list[dict[str, Any]]:
        from src.db.pool import db_session as _dbs

        clean = sorted({str(c).strip() for c in (codes or []) if str(c).strip()})
        if not clean or len(clean) > 60 or any(len(c) != 6 or not c.isdigit() for c in clean):
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_intraday_readings",
                root_cause="codes 必填 · 6 位数字 · 一次 ≤60 只",
            )
        try:
            d = date_type.fromisoformat(trade_date) if trade_date else today_cn()
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_intraday_readings",
                root_cause=f"trade_date 须 ISO 日期 · got {trade_date!r}",
            ) from e
        lim = max(1, min(int(limit), 1000))
        sql = (
            "SELECT * FROM intraday_readings_5min WHERE trade_date = %s AND code = ANY(%s) "
            f"ORDER BY ts DESC, code LIMIT {lim}"
        )
        try:
            with _dbs() as conn:
                if latest_only:
                    # 与就绪包 / 扳机同一个取数口(带 stale_minutes · #689)
                    from src.fetch.intraday_readings import latest_rows

                    rows = latest_rows(conn, d, clean)
                else:
                    with conn.cursor() as cur:
                        cur.execute(sql, (d, clean))
                        rows = [dict(r) for r in cur.fetchall()]
                if include_s0:
                    # DEC-283 第二档 S0 · attach_s0 自带兜底(读不到 ⇒ 每行 s0=None + s0_missing,不抛)
                    from src.fetch.intraday_s0 import attach_s0

                    rows = attach_s0(conn, d, rows, clean, latest_only=latest_only, limit=lim)
        except Exception as e:  # noqa: BLE001
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_intraday_readings",
                root_cause=f"{type(e).__name__}: {e!s:.200}",
            ) from e

        def _ser(v: Any) -> Any:
            if hasattr(v, "isoformat"):
                return v.isoformat()
            if isinstance(v, Decimal):
                return float(v)
            return v

        return [{k: _ser(v) for k, v in r.items()} for r in rows]

    @server.tool(
        name="query_redflags",
        description=(
            "🔴 `#541`(2026-09-10):`redflag_daily` 机械红旗门的 MCP 读口 —— 与 `record_decision` 闸门 18 **同一判据**"
            "(`read_redflags_bulk`)。红旗面 = **全市场**(每日 20:05 · 2026-09-10 现查 5,579 只 / 16 旗),"
            "不只是就绪包印出来的持仓 ∪ armed ∪ 当日资格单 —— 盘中任何一只票(执行官买入前)都来这里现查红旗 hard(红旗是三道买入硬闸之一);"
            " **没查 ≠ no_data**(2026-09-10 am 观察名单三只票在表里各有 14~16 个 pass 行)。codes ≤60。"
            " 🔴 **`compact=True` 只回汇总(hard_flag / hard_no_data / advisory_flag / bettable / in_direction),不回逐旗 rows**"
            "(`#782` · 每码带全部旗约 3K 字符,24 码实测 76,932 字符被宿主整条拦下);不传 compact 而明细超 40K 字符预算时"
            "服务端**自动去掉 rows** 并在顶层 `_meta.rows_dropped_for_budget=true` 说破 —— 要某几只的逐旗明细,少传几码再查。"
            " 返 {code: {status(ok / empty_table / stale / no_rows), as_of, hard_flag[flag_id…], hard_no_data[flag_id…],"
            " advisory_flag[flag_id…], bettable(三态铁规:hard∧flag 或 hard∧no_data ⇒ false;status≠ok ⇒ null),"
            " rows[{flag_id, state, severity, detail}]}}。撤腿依据写 `hard_red_flag:<flag_id>` 就取这里的 flag_id。"
            " 🔴 **「方向内」读顶层 `in_direction`**(`#687`):读时按 `active_directions` 现值现算(研究面 key_stocks ∪ 链图"
            " · 与就绪包⑤同判据);20:05 快照值留在 `in_direction_snapshot`(新行里已没有 `direction_context` 行 ⇒ 快照值为 null)"
            " —— 研判场凌晨才改名单,快照对当晚新纳成员恒为 false。`in_direction_changed=true` = 名单在快照之后动过这只票。"
            " 🔴 **四类读数已迁到票卡**(重大修复 W3 · 2026-11-23 起不再是红旗行 · 照旧名来这里找不到):"
            "`rr_geometry`(几何 RR)⇒ `stock.rr_geometry` · `chips`(筹码 / 户数 / 融资)⇒ `stock.chips` · `stock.holder_num` ·"
            " `stock.margin_balance` · `direction_context`(方向背景)⇒ `stock.direction_context` · `swing_fund_leg_mkt`(资金 z)⇒"
            " `stock.fund_z` —— 读 `query_object_card(kind='stock', key=<代码>)`,每格带它自己的数据日与陈旧标。"
        ),
    )
    def query_redflags_tool(codes: CodeList, compact: bool = False) -> dict[str, Any]:
        from src.db.pool import db_session as _dbs
        from src.db.redflag_gate import read_redflags_bulk
        from src.fetch.redflag_daily import (
            overlay_live_direction_context,
            research_face_membership,
        )

        clean = sorted({str(c).strip() for c in (codes or []) if str(c).strip()})
        if not clean or len(clean) > 60 or any(len(c) != 6 or not c.isdigit() for c in clean):
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_redflags",
                root_cause="codes 必填 · 6 位数字 · 一次 ≤60 只",
            )
        try:
            with _dbs() as conn:
                readouts = read_redflags_bulk(conn, clean, today=today_cn())
        except Exception as e:  # noqa: BLE001
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_redflags",
                root_cause=f"{type(e).__name__}: {e!s:.200}",
            ) from e
        # `#687`:「方向内」读时现算(独立会话 · 失败只退回快照值,不拖垮红旗读数)
        live = None
        try:
            with _dbs() as conn:
                live = research_face_membership(conn)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"query_redflags · 方向内现值读取失败,退回快照 · {type(e).__name__}: {e!s:.160}"
            )
        out: dict[str, Any] = {}
        for code in clean:
            ro = readouts.get(code)
            if ro is None:
                out[code] = {
                    "status": "no_rows",
                    "as_of": None,
                    "bettable": None,
                    "rows": [],
                    **overlay_live_direction_context(code, [], live),
                }
                continue
            rows = [dict(r) for r in (ro.rows or [])]
            live_fields = overlay_live_direction_context(code, rows, live)
            hard_flag = [
                str(r.get("flag_id"))
                for r in rows
                if r.get("severity") == "hard" and r.get("state") == "flag"
            ]
            hard_nd = [
                str(r.get("flag_id"))
                for r in rows
                if r.get("severity") == "hard" and r.get("state") == "no_data"
            ]
            adv_flag = [
                str(r.get("flag_id"))
                for r in rows
                if r.get("severity") != "hard" and r.get("state") == "flag"
            ]
            out[code] = {
                "status": ro.status,
                "as_of": ro.as_of.isoformat() if ro.as_of else None,
                "hard_flag": hard_flag,
                "hard_no_data": hard_nd,
                "advisory_flag": adv_flag,
                "bettable": (not hard_flag and not hard_nd) if ro.status == "ok" else None,
                **live_fields,
                "rows": rows,
            }
        # `#782`(2026-09-28 · DEC-256):逐旗明细按码膨胀(每码约 3K 字符)⇒ compact 显式去掉;
        # 未传 compact 而超预算 ⇒ 自动去掉并说破(截断是载体收敛,不说被截 = 信息丢失 · DEC-252 output_budget 同纪律)
        from src.mcp_shared.output_budget import OUTPUT_CHAR_BUDGET, _size

        if compact or _size(out) > OUTPUT_CHAR_BUDGET:
            for v in out.values():
                v.pop("rows", None)
            if not compact:
                out["_meta"] = {
                    "rows_dropped_for_budget": True,
                    "codes_n": len(clean),
                    "hint": "明细超 40K 字符预算 ⇒ 已去掉逐旗 rows,汇总字段照返;要逐旗明细少传几码(约 ≤10)再查",
                }
        return out

    @server.tool(
        name="query_daily_basic",
        description=(
            "查询 PG daily_basic_daily · 个股每日估值/市值指标(DEC-230 D1 · iFinD 15:30 全市场单写;基础池真断供的交易日由 "
            "17:20 / 19:20 tushare **只写认证列**回落 · DEC-231)。 stock_code 6 位股票代码(必填)。"
            "days_back 默认 30 · 最大 365。 数据源 iFinD(估值列取**当日已披露**报表的时点指标 `ths_pe_ttm_stock` / `ths_pb_mrq_stock`)· "
            "**铁律12 mcap/PE_TTM verify 底座 + 估值分位真数据源**。 🔴 **读值先看每行 `source_vendor`**:"
            "`ifind` 行 **pe_ttm / pb ≤0 = TTM 亏损 / 净资产为负**、null = 无数据;"
            "`tushare` 行(DEC-230 切换前的历史段 · 按 iFinD 回补中 + DEC-231 回落日)**亏损股 pe_ttm 存空** ⇒ 这类行 null 不能读成无数据;"
            "回落日只写认证列(close / turnover_rate / volume_ratio / pe / pe_ttm / pb / ps / 股本 / 市值),"
            "turnover_rate_f / free_share / dv_ttm / ps_ttm 当天为空,基础池恢复后 06:30 按 iFinD 覆盖。 返回 list[dict](trade_date DESC)· 每条含 "
            "code/trade_date/close(元)/pe(静态)/pe_ttm/pb/ps/ps_ttm(倍)/dv_ttm(股息率 TTM %)· 静态股息率不输出(iFinD 无对应 · DEC-230 §8.2)"
            "/turnover_rate/turnover_rate_f(换手%)/volume_ratio(量比)/total_mv_yi(总市值亿)/circ_mv_yi(流通市值亿)"
            "/ 🔴 **换手率的单一真相就在本工具**(`pending_work #400` · 2026-09-08 现查)"
            ":`daily_basic_daily.turnover_rate` **3,510,671 / 3,510,672 非空**(2024-01-02 起 · 2026-09-08 现查 · 与行情同日)。⚠️ **别去 `query_daily_quotes` 取换手** —— "
            "`daily_quotes.turnover_rate` 是**停写的冗余副本列**(全仓无写方 · iFinD 收盘写方刻意不写 · 零星有值的日子是换源前旧写方残留,"
            "不成序列),而**换手率读数本身一秒都没缺过**。⇒ 看到 "
            "`daily_quotes.turnover_rate` 全空**不要现算成交额 ÷ 流通市值**,来本工具取。"
            "total_share/float_share/free_share(股)/source_vendor。 company-fundamentals-comprehensive "
            "/ valuation-comprehensive 估值 + small-cap-tenbagger 小盘 + 卡点透镜(DEC-116)拥挤度 PE 分位。 ⚠️ "
            "pe=静态(总市值/净利)· pe_ttm=trailing 12 月(高增长股优先看 pe_ttm)。 🔴 **算估值分位一律用 "
            "mode='percentile'(服务端算好只返一个数),不要拉 365 天原始序列自己算** —— 那条路 2026-08-14 实测 **4/4 全失败**(241 "
            "行≈33,000 token 超返回上限 · ISSUE-0815D),且 LLM 手算出来的分位是**L3 判断**,服务端 SQL 算出来的才是 **L1 "
            "机器真值**(与证据包 seg5 同口径)。 mode='percentile' 返 {code, as_of, window_requested/actual_days, "
            "rows_n, metrics{pe_ttm/pb/ps_ttm/dv_ttm/total_mv_yi → current/pctile(0-1)"
            "/n/coverage_pct/reliable/unreliable_reason/min/p25/median/p75/max}, notes}。 ⚠️ **必看 "
            "reliable**:当期 pe_ttm ≤0(亏损)或无值 ⇒ 分位返 None 不返 0;比率类分位只在 >0 的日子里比(实测 603903 pe 覆盖 N / XXXXXX 覆盖 N —— "
            "只在盈利期里比,方向性偏差)。 ⚠️ **窗口以表内实际最早日为准**(现查 @2026-11-01:表从 2019-01-02 起 · 2019~2023 行 tushare 口径 · DEC-321 T-7)· 跨段先看 `source_vendor`;请求窗口没拿满时 `window_actual_days` < 请求值、notes 里明说 ⇒ **不足 5 年就别当 5 年分位读**,说明实际窗口长度。 "
            "mode='series'(默认)返时间序列;超 180 行**截断并追加一行 `_meta`**(不静默截断)。 空 list = 窗口内无数据(非故障 · 新股/停牌)。"
        ),
    )
    def query_daily_basic_tool(
        stock_code: Code, days_back: int = 30, mode: str = "series"
    ) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_daily_basic",
                root_cause="stock_code must be 6 digits",
            )
        if mode not in ("series", "percentile"):
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_daily_basic",
                root_cause=f"mode must be 'series' or 'percentile' · got {mode!r}",
            )
        from src.db import daily_basic as db_db

        try:
            if mode == "percentile":
                # 返回体仍是 list[dict](单元素)· 保持工具返回类型稳定
                return [db_db.valuation_percentile(code=stock_code, days_back=days_back)]
            return db_db.query_daily_basic(code=stock_code, days_back=days_back)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_daily_basic",
                root_cause=f"SELECT daily_basic_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_market_capital_flow",
        description=(
            "查询 PG market_capital_flow_daily · 大盘资金流(DEC-230 D2 · iFinD 全 A 个股净额求和 · 每交易日 19:30)。 days_back "
            "默认 60 · 最大 400。 口径:主力 = 超大+大 · 各档 _rate = 该档净额 ÷ 全 A 成交额 × 100 · 指数点位取 iFinD;"
            "2026-09-17 前为 tushare 东财口径(09-16 旧 305.5 亿 vs 现 359.8 亿),旧报告数字不可比。 返回 list[dict](trade_date DESC)· "
            "每条含 trade_date/close_sh(上证点位)/pct_change_sh/close_sz(深证)"
            "/pct_change_sz/net_amount_yi(主力净流入·亿)/net_amount_rate(%)"
            "/super_large/large/medium/small_net_inflow_yi(各档净流入·亿)+ 各 _rate/source_vendor。 "
            "quant-regime-comprehensive regime 大盘情绪 + macro-info-comprehensive 宏观 + 研判场 / 哨兵 "
            "系统性风险(主力持续净流出=系统性风险信号)。 ⚠️ 单位=亿(net_amount_yi 正=主力净流入/负=净流出)· 大盘级判断 · 不针对个股。 空 list = "
            "窗口内无数据(非故障)。"
        ),
    )
    def query_market_capital_flow_tool(days_back: int = 60) -> list[dict[str, Any]]:
        from src.db import market_capital_flow as mcf_db

        try:
            return mcf_db.query_market_capital_flow(days_back=days_back)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_market_capital_flow",
                root_cause=f"SELECT market_capital_flow_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_earnings_forecast",
        description=(
            "查询 PG earnings_forecast · 业绩预告(DEC-117 · tushare 付费主源 · 早期业绩信号)。 stock_code 6 位(可选 · "
            "None=全市场近端)· days_back 默认 90 · 最大 365 · limit 默认 200。 数据源 tushare forecast 主写(早于正式财报)"
            "+ iFinD 问财补源(2026-10-12 起只补 tushare 缺的行 · source_vendor='ifind' · 类型已映射成同一套词 · 单位同)· **喂 "
            "industry_chain_research / weekly_review 周末扫底 发现早期机会**。 返回 list[dict](ann_date DESC)· "
            "每条含 code/ann_date/end_date(报告期)/forecast_type(预增/预减/扭亏/续盈/首亏/略增/略减/续亏/不确定)"
            "/p_change_min/p_change_max(净利变动幅度%)/net_profit_min_wan/net_profit_max_wan(预告净利·万元)"
            "/last_parent_net_wan(上年同期·万元)/summary/change_reason/source_vendor。 "
            "earnings-comprehensive 业绩预览 + small-cap-tenbagger 找十倍股(高增长预告=早期信号)+ 卡点透镜(DEC-116)业绩兑现验证。"
            " ⚠️ forecast_type=扭亏/预增 且 p_change 大 = 强早期信号 · net_profit 单位万元。 空 list = 窗口内无预告(非故障 · "
            "预告稀疏)。"
        ),
    )
    def query_earnings_forecast_tool(
        stock_code: OptCode = None, days_back: int = 90, limit: int = 200
    ) -> list[dict[str, Any]]:
        from src.db import earnings_forecast as ef_db

        try:
            return ef_db.query_earnings_forecast(
                stock_code=stock_code, days_back=days_back, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_earnings_forecast",
                root_cause=f"SELECT earnings_forecast failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_repurchase",
        description=(
            "查询 PG repurchase_announcements · 股票回购公告(DEC-117 §21 · tushare 付费主源)。 stock_code 6 位(可选 ·"
            " None=全市场近端)· days_back 默认 180 · 最大 730。 数据源 tushare repurchase(全市场回购公告 · 零反爬)· **管理层信心 "
            "+ 价值低估信号**。 返回 list[dict](ann_date DESC)· 每条含 code/ann_date/proc(生产库真枚举:预案/实施/完成/停止/提议/股"
            "东大会通过 · ⚠️「实施中」不存在,DEC-200 复核轮真查订正)/end_date(回购期限)/exp_date/vol(回购股数)/amount(回购金额·元)"
            "/high_limit/low_limit(价格区间·元)/source_vendor。 段永平「管理层真金白银回购=强烈低估信号」· "
            "company-fundamentals-comprehensive 管理层评估 + valuation-comprehensive 护城河 + 卡点透镜。 ⚠️ "
            "amount=元(非万元)· proc=完成/实施 比 预案 信号更强(真投入)。 空 list = 窗口内无回购(非故障 · 回购稀疏)。"
        ),
    )
    def query_repurchase_tool(
        stock_code: OptCode = None, days_back: int = 180, limit: int = 200
    ) -> list[dict[str, Any]]:
        from src.db import governance_pg as gov_db

        try:
            return gov_db.query_repurchase(code=stock_code, days_back=days_back, limit=limit)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_repurchase",
                root_cause=f"SELECT repurchase_announcements failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_holder_trade",
        description=(
            "查询 PG holder_trade · 股东增减持(DEC-117 §21 · tushare 付费主源 · scuttlebutt 早期信号)。 stock_code 6 "
            "位(可选)· in_de 'IN' 增持 / 'DE' 减持(可选)· days_back 默认 180 · 最大 730。 数据源 tushare "
            "stk_holdertrade(全市场股东增减持 · 零反爬 · 股东级>高管级)。 返回 list[dict](ann_date DESC)· 每条含 "
            "code/ann_date/holder_name(股东)/in_de(IN增持/DE减持)/change_vol(变动股数)/holder_type(P个人/G高管/C公司)"
            "/change_ratio(占流通%)/after_share/after_ratio/avg_price(均价元)/total_share/source_vendor。 "
            "Phil Fisher scuttlebutt · company-fundamentals-comprehensive 管理层评估 + 暗雷防御(大股东 DE 减持=预警)"
            "+ early_footprint。 ⚠️ change_vol/share=股 · ratio=% · avg_price=元 · **互补 "
            "query_insider_trades / shareholder `get_insider_trades`**(PG `insider_trades_history` · 东财股东增减持为底)· 本表全市场日 raw feed 股东级 · in_de=IN 大股东增持=信心信号。"
            " 🔴 **空 list ≠ 窗口内无增减持**:① 表内最早 **2026-04-07**(2026-09-18 现查 · 17:00 / 19:40 按公告日增量),"
            "窗口跨过这一天时更早的一段是没入库;② **询价转让 / 协议转让不在本表**(另一套披露通道 · ISSUE-0822D)⇒ "
            "判「无减持」前同查 shareholder `get_holder_transfers` 与 china-market `search_announcement(code, keyword='减持')`。"
            " 空 list = 本表窗口内无行(非故障 · 不等于无增减持)。"
            " 🔴 **读口已滤掉持有人名「机构专用」**(2026-10-31 · = 大宗成交的机构席位,不是股东减持:库里 116 行 / 64 码全是 DE,"
            "读出来像「机构在减持」;大宗成交看 `query_block_trade_history`)· 写方不动,原始行仍在表里(adhoc SQL 可见)。"
        ),
    )
    def query_holder_trade_tool(
        stock_code: OptCode = None,
        in_de: str | None = None,
        days_back: int = 180,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db import governance_pg as gov_db

        try:
            return gov_db.query_holder_trade(
                code=stock_code, in_de=in_de, days_back=days_back, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_holder_trade",
                root_cause=f"SELECT holder_trade failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_exposure_series",
        description=(
            "查询 PG holdings_eod_snapshot ⋈ nav_eod_snapshot · **敞口加权浮盈 + 净值指数并排时序**(DEC-173 收尾批接读方)。 "
            "account_id 默认 'main' · days_back 默认 120 · 最大 1095 · limit 默认 400。 返回 {account_id, "
            "rows[](snapshot_date DESC:position_count/gross_exposure/weighted_unrealized_pnl_pct/nav_"
            "index/daily_return_pct/peak_index/drawdown_pct/degraded), "
            "summary{n_days/first_date/last_date/pnl_pct_latest/min/max/nav_latest/drawdown_pct_lates"
            "t/worst}, notes[]}。 ⚠️ **两条曲线回答不同问题,别混**:`weighted_unrealized_pnl_pct`=敞口加权**未实现**浮盈(不含已"
            "实现 / 不含费用与分红);`nav_index`+`drawdown_pct`=相对净值指数(flow-immune ·本金存取不污染)= 投资读数"
            "「对冲四条 ①」NAV 峰值回撤的同源曲线(**只报数 · 不是决策闸**:原激进期 4 auto-fallback 与期中 / 期末评估已随 DEC-294 退役)。 "
            "用途:weekly_review 资金曲线 · 反死扛四档回看 · 风控降档对照。 缺口如实:两 job "
            "各写各的(22:50 / 22:52),任一侧缺行 notes 会点名,不假装曲线连续。"
        ),
    )
    def query_exposure_series_tool(
        account_id: str = "main", days_back: int = 120, limit: int = 400
    ) -> dict[str, Any]:
        from src.db import exposure_series as es_db

        try:
            return es_db.query_exposure_series(
                account_id=account_id, days_back=days_back, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_exposure_series",
                root_cause=f"SELECT holdings_eod_snapshot/nav_eod_snapshot failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_fund_crowding",
        description=(
            "查询 PG fund_portfolio_quarterly · **公募基金机构拥挤度 + 环比方向**(DEC-173 收尾批接读方 · 量级请现查)。 "
            "🔴 **季别口径(DEC-261 F3 D-2 · 2026-10-02)**:Q1 / Q3 季报只披露每只基金**前十大重仓**,Q2 / Q4 年报半年报是**全持仓** ⇒ "
            "同一只票 Q1→Q2 基金数 / 持股量可差数倍,**跨季别环比不是方向**;只在同季别(Q1↔Q3 · Q2↔Q4)或同季别同比上念方向,"
            "返回体 `notes` 已标季别(字典 `config/data_dictionary.yaml` fund_portfolio_quarterly)。 "
            "stock_codes 6 位列表(可选 · None=全市场按持有基金数降序出拥挤度榜)· end_date 报告期 'YYYYMMDD'(可选 · 默认最新)· "
            "top_holders>0 附前 N 大持有基金 · limit 默认 50。 返回 {end_date, prev_end_date, rows[], notes[]}· "
            "每行含 code/name/fund_count(持有基金只数)/fund_count_delta(环比)/float_pct(合计占流通股 %)"
            "/float_pct_delta(pp)/shares_held/shares_delta_pct/mkv_yi(合计持仓市值 亿)"
            "/sum_nav_pct/crowding_tier(极度拥挤≥30% / 拥挤≥15% / 中等≥5% / 轻≥1% / 机构冷落)"
            "/direction/float_pct_coverage。 ⭐ 补的是**机构底仓**这一层:与 query_chip_distribution(当日筹码 · 短周期)"
            "、游资席位(当日谁在打)互补 —— 抱团越挤,风向一变踩踏越狠。 🔴 **只数会骗人**:真核 XXXXXX Q1→Q2 基金数 542→1229(翻倍)而持股 "
            "−27.2%、占流通 −7.8pp(大基金减 · 小基金接)⇒ **方向一律读 shares_delta_pct / float_pct_delta,不读 "
            "fund_count**;只数只用来看分散度。direction 已按「只数×持股量」2×2 判读好(机构增配 / 集中持有 / 筹码分散 / 机构撤退 / 基本持平)。 "
            "⚠️ 季报=**前十大重仓口径** ⇒ float_pct 是**下界非真值**(未进前十大的持仓看不见);半年报/年报换全量口径时 direction "
            "自动置「环比不可比(口径变化)」不给方向(不静默)。 用途:持仓法庭拥挤度判读 / 覆盖档案 D12 微观维 / skill company-fundamentals「早期 "
            "0 机构=扩散起点」。 空 rows = 该报告期无该股持仓(非故障 · 机构冷落本身即信号)。 "
            "🔴 DEC-263 E3(2026-10-03):`sector_allocation=True` 另返 `sector_allocation`{end_date, scope, rows[申万一级 × fund_ratio / mcap_ratio / overweight_x], notes}"
            "(表 fund_sector_allocation_quarterly · 周日 09:30 重算 · 2026-06-30 全持仓:电子 1.65 / 通信 1.74 / 银行 0.25 · ≥1.5× 进拥挤读数 · ≤0.4× 补配空间 · "
            "方向页「画像」行 20:03 已印本格,通常不必再调)。"
        ),
    )
    def query_fund_crowding_tool(
        stock_codes: OptCodeList = None,
        end_date: str | None = None,
        top_holders: int = 0,
        limit: int = 50,
        sector_allocation: bool = False,
    ) -> dict[str, Any]:
        from src.db import fund_portfolio as fp_db

        try:
            out = fp_db.query_fund_crowding(
                codes=stock_codes, end_date=end_date, top_holders=top_holders, limit=limit
            )
            if sector_allocation:
                from src.fetch.fund_sector_allocation import query_sector_allocation

                out["sector_allocation"] = query_sector_allocation()
            return out
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_fund_crowding",
                root_cause=f"SELECT fund_portfolio_quarterly failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_intraday_path",
        description=(
            "查询 PG intraday_bars_daily · **日内路径特征**(2026-08-11 数据能力重审 · 接 DEC-176 §6 的读方)。"
            " code 6 位裸码(个股)**或**带后缀指数码(`000300.SH`/`399006.SZ`/`000688.SH`/`899050.BJ` 等 8 个宽基板块指数)·"
            " days_back 默认 120 · limit 默认 250 · granularity 默认 '1min'。"
            " 返回 {code, rows[](逐日:open/high/low/close/high_time/low_time/**low_before_high**/"
            "range_pct/open_to_close_pct/bars_n/complete_day), summary{usable_days_n/"
            "**low_before_high_pct**/low_time_median/avg_range_pct}, notes[]}。"
            " 🔴 **`low_before_high_pct` 已被全量实测证伪(2026-08-11)**:244 只 × 各 60 交易日 ="
            " 均值 **50.1% ± 5.6pp**,而纯随机应有 6.5pp ⇒ 离散度比二项噪声还小 = **个票之间零区分度**。"
            " ⛔ **禁止拿它做个票判读**(「某票该值高 ⇒ 它倒T 难闭环」这个推论已被推翻),"
            "也**禁止把它接回卡面**(证据包已撤,`evidence_pack._rhythm_block` 写明拒收理由)。"
            " 它只剩一条**全局**结论:倒T 当日闭环概率 ≈ 50% 且与个股无关 —— 那条支撑 DEC-176 倒T 降级。"
            " 用途:① ~~倒T 可行性个票级核对~~ **已证伪**;字段仍返回仅供复核上面那条全局结论"
            " ② 正T 触发时点预期(`low_time_median` = 买入线通常几点被打到 ⇒ 07:00 战术层不必全天盯)"
            " ③ 盘中大盘状态研究原料(指数码同样可查)。"
            " ⚠️ **1 年深度硬边界**(iFinD 起点约 2025-09)⇒ 只能在 1 年内自切训练/留出,"
            "样本强度弱于日线那套 147 万股票-日 ⇒ **结论当方向性下界,不许用它推翻 DEC-176**。"
            " ⚠️ **本工具不是闸** —— DEC-176 §6.5 明令「重测出结论前不许做成闸」。"
            " 空 rows = 该码日内历史未回补(观察面票由 16:40 `intraday_bars_gapfill` 增量补齐 · 新进池次日自动排上)。"
        ),
    )
    def query_intraday_path_tool(
        code: Code, days_back: int = 120, limit: int = 250, granularity: str = "1min"
    ) -> dict[str, Any]:
        from src.db import intraday_path as ip_db

        try:
            return ip_db.query_intraday_path(
                code=code, days_back=days_back, limit=limit, granularity=granularity
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_intraday_path",
                root_cause=f"SELECT intraday_bars_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_consensus_revision",
        description=(
            "查询 PG consensus_report_rc · **一致预期上修事件**(tushare report_rc 逐份研报明细 · DEC-177)。"
            " stock_code 6 位(可选)· **不传 = 全市场覆盖热度榜**(按窗口内出预测的券商家数降序 · 方向扫描面)·"
            " days_back 默认 180 · limit 默认 300。"
            " 单票返回 {code, rows_n, orgs_n, **revisions[]**(同一券商同一预测年度内的盈利预测变化:"
            "report_date/org_name/quarter/eps_from/eps_to/np_from/np_to/change_pct/direction/basis/"
            "change_pct_eps/dilution_gap_pp), **up_n/down_n/flat_n**,"
            " **first_up**(窗口内最早一次上修 = 谁先动的), latest_reports[], **sell_side_target**, notes[]}。"
            " 🔴 **`tp` 字段已改名 `total_profit` —— 它是「利润总额」不是目标价**"
            "(阶段1项4 · ISSUE-0815B · 真核 `tp/np` 全表中位 **1.1833** = 1/(1−所得税率) 的形状,"
            "不是任何价格;字段名 tp 暗示 target price,量级差三个数量级,裸用会得到荒谬结论)。"
            " 🔴 **真目标价在 `sell_side_target`** {orgs_n, target_low_median, target_high_median,"
            " target_high_max, **upside_pct_median**(相对最新收盘), rows[](逐家最新 · 含 org_key 归一名),"
            " dup_orgs{归一名: [原名…]}(ISSUE-0904C · 2026-09-05:同一机构简称/全称按归一名只算一家、只取最新一份;"
            " 非空 = 该票有机构双名,作废旧目标价已被剔出中位)}:"
            "源 = `min_price`/`max_price` —— 两者都有 = 区间价;**只有 min_price = 单点目标价**"
            "(占多数形态)。真核近 180 天 **14,265/14,283(99.87%)** 落在「目标价/现价 0.5~3」的合理带,"
            "中位 **+26%**;**覆盖 1,643/2,683 只 = 61.2%**(ISSUE 原判「拿不到」**是错的**)。"
            " ⇒ 这是**三档锚 high 端唯一的外部交叉验证腿**;`orgs_n=0` = 该票无卖方目标价"
            "(低覆盖小盘常见 · **不是故障**,但三档锚 high 端此时缺交叉验证,应如实标注)。"
            " ⚠️ 每家券商只取其**最新一份**报告(同一研报按预测年度拆多行,不去重会把一家数三遍)。"
            " 🔴 **口径 = `np` 净利润(股本中性),不是 `eps`**(阶段1项3 · ISSUE-0815A · 2026-08-16 换源):"
            "送股/转增后每股盈利被机械摊薄(100 股变 140 股,每股自然变少而公司一分钱没少赚),"
            "按 eps 比会把**送转读成「共识下修」**。**已实证造成一次错误减仓**"
            "(XXXXXX 某股 · 2026-08-14 裁决庭自陈「唯一支持减仓的证据是上修2/下修9」,"
            "而该票 06-11 总股本 ×1.400;换 np 口径后 **8 上修 / 2 下修**,方向完全相反)。"
            "受害面 **248 只**(有券商覆盖 ∧ 近 180 天股本变动 >15%)。"
            " `basis='np'` = 股本中性 · `'eps'` = 该行缺 np 退回(覆盖 97.9%,退回时如实标)。"
            " `dilution_gap_pp` = 新旧口径差,**≥5pp 说明期间发生过送转/配股/增发**。"
            " `flat` = |变化|<0.5% 的摊薄残差,**不计进 up_n/down_n**(否则纯摊薄会变成掷硬币式上下修)。"
            " 🔴 **它补的是「谁先动的」**:`consensus_history` 是每周**自拍截面快照**(2026-05 起 3 个月 · 无券商维),"
            "只能答「本周均值比上周高吗」;本表逐份研报带真 `report_date`,可回溯 ≥2022 ⇒ 能答"
            "「哪家券商先上修」「幅度分位」「上修后 t20 超额」。🔴 **但首家上修不是领先信号**(DEC-263 E2 本库检验 2026-03~09:"
            "同券商同票 45 日内首家 EPS 上修 >2% 后 20 日中位 −1.27% vs 基准 −0.53% · 胜率 46% vs 48% · n=1,367;跟进上修更差"
            " ⇒ 研报 / 一致预期是对已发生价格的追认 · DEC-109 §1「盈利修正领先股价」已被取代)。"
            " ⭐ **用途 = 叙事温度计**:卖方覆盖阶段(`query_game_state` 的 `sellside_stage` · 过度共识 = 拥挤读数 · 只印、可作推翻依据 · 不减仓不减档 · DEC-287 E-3)· "
            "覆盖停更率(≥50% ⇒ kill 预核 `sellside_abandon`)· EPS 双栏输入;**不当早期信号、不当 T≤10 反证**"
            "(theme_ignition / chain_leadlag 带研报类反证写口拒收 · DEC-262 C2)。"
            "吸筹 / 派发的分辨看建仓 / 派发签名(`query_game_state` 的 `accumulate_sig` / `distribute_sig`),不看预期上修。"
            " ⚠️ revisions **只在同一券商同一预测年度内部比** —— 跨券商比是噪声不是修正。"
            " ⚠️ 两张表都留、分工不同:截面口径(org_count · iFinD 问财一致预期 · industry_avg 自 DEC-230 起为空)仍查 `consensus_history`。"
            " 🔴 **只进信息面与 LLM 判断输入,不进任何机械闸**(双集合检验未做)。"
            " 空 rows = 低覆盖小盘(结构性稀疏 · 本身即信号)或 4 年回补尚未到该窗口(回补从近往远)。"
        ),
    )
    def query_consensus_revision_tool(
        stock_code: OptCode = None, days_back: int = 180, limit: int = 300
    ) -> dict[str, Any]:
        from src.db import consensus_revision as cr_db

        try:
            return cr_db.query_consensus_revision(code=stock_code, days_back=days_back, limit=limit)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_consensus_revision",
                root_cause=f"SELECT consensus_report_rc failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_investor_qa",
        description=(
            "查询 PG investor_qa · 投资者互动问答(DEC-121 Tier1 · 深交所互动易 + 上证e互动 · 一手产业 scuttlebutt)。 "
            "stock_code 6 位(可选 · 通常按股查)· platform 'szse_irm'(深市)/'sse_einteraction'(沪市)(可选)· "
            "days_back 默认 90 · 最大 365 · answered_only True=只返已回答(scuttlebutt 金矿)· limit 默认 100 · 最大 "
            "500。 数据源:深市 akshare stock_irm_cninfo(JSON)· 沪市自建 sns.sseinfo 爬虫(HTML)· "
            "**公司董秘直接回答**投资者关于产能/订单/客户/在手订单/扩产进度的问题 = Phil Fisher scuttlebutt 中国官方版。 返回 "
            "list[dict](question_time DESC)· 每条含 code/platform/qa_id/stock_name/industry/question/ans"
            "wer(未答 NULL)/asker/answerer/source/question_time/answer_time/source_vendor。 ⭐ "
            "industry_chain_research Phase3 沿链 scuttlebutt 验证(产能/订单一手核实)+ Phase5 "
            "卡点真伪(定价权第三方反验:公司自述产能/价格 vs 财报)+ 订单 forward 佐证(在手订单答复)+ "
            "company-fundamentals-comprehensive 管理层 + valuation-comprehensive / "
            "company-fundamentals-comprehensive 卡点。 ⚠️ answered_only=True 优先(已答=公司表态)· "
            "散户灌水问题需筛产能/订单/客户关键词 · 北交所不覆盖(互动易仅深沪)。 空 list = 窗口内无问答(非故障 · 该股近期冷清或非深沪)。"
        ),
    )
    def query_investor_qa_tool(
        stock_code: OptCode = None,
        platform: str | None = None,
        days_back: int = 90,
        answered_only: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        from src.db import investor_qa as iqa_db

        try:
            return iqa_db.query_investor_qa(
                stock_code=stock_code,
                platform=platform,
                days_back=days_back,
                answered_only=answered_only,
                limit=limit,
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_investor_qa",
                root_cause=f"SELECT investor_qa failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_institution_survey",
        description=(
            "查询 PG institution_survey · 机构调研明细(DEC-121 Tier3 · 东财 stock_jgdy_detail_em · 替坏掉的 "
            "tushare stk_surv)。 stock_code 6 位(可选 · None=全市场看调研热度)· org_type 机构类型模糊(基金/券商/保险/私募 · 可选)"
            "· days_back 默认 90 · 最大 365 · limit 默认 200 · 最大 1000。 数据源 akshare "
            "东财(含调研机构/类型/调研人员/接待人员/接待地点)· **机构密集调研=产业景气/拐点先行**。 返回 list[dict](survey_date DESC)· 每条含 "
            "code/survey_date/org_name/stock_name/org_type/surveyors/reception_way/reception_staff/re"
            "ception_place/announce_date/source_vendor。 🔴 **要「近 N 天谁被密集调研」必须传 "
            "group_by='code'(ISSUE-0816L · 2026-08-17)**:明细档密度极高(真核近 30 天 **8,157 行 / 359 只 / 27 "
            "交易日** · 日密度 23~765 极不均) ⇒ `ORDER BY survey_date DESC LIMIT 200` **只覆盖最新 1-2 "
            "天**,`days_back` 被 limit 静默吃掉,任何「月度调研热度」叙事都不成立。group_by='code' 在 PG 里聚合完再返 top-N "
            "——**窗口是真的**,每行 code/stock_name/n_surveys/n_orgs/n_days/first_survey_date/last_survey_dat"
            "e + 五桶计数 n_fund/n_broker/n_insurance/n_asset_mgmt/n_foreign_bank + "
            "aggregate_mode='code'。 ⚠️ **私募与 QFII 分不出来(源数据真限制 · 不是本工具能修)**:40 个 org_type 取值里没有「私募」"
            "也没有「QFII」,私募混在 `投资公司`/`资产管理公司`(= n_asset_mgmt 桶),外资只有『外资银行』两个**银行**标签 ⇒ **不许把 "
            "n_asset_mgmt 当私募报,也不许声称拿到了外资席位**。 明细档(group_by=None)仍是单票深查的正解(单票 30 天远不到 200 行)。 ⭐ "
            "industry_chain_research Phase0 主线存续(调研热度跃迁=新主线先行信号)+ company-fundamentals-comprehensive "
            "管理层评估 + company-fundamentals-comprehensive initiate-coverage。 ⚠️ 谁在调研 + 调研频次突变 = 关注度信号 ·"
            " 单看不构成买点(需配基本面)。 空 list = 窗口内无调研(非故障)。"
        ),
    )
    def query_institution_survey_tool(
        stock_code: OptCode = None,
        org_type: str | None = None,
        days_back: int = 90,
        limit: int = 200,
        group_by: str | None = None,
    ) -> list[dict[str, Any]]:
        from src.db import institution_survey as isv_db
        from src.mcp_shared import annotate_window

        try:
            rows = isv_db.query_institution_survey(
                stock_code=stock_code,
                org_type=org_type,
                days_back=days_back,
                limit=limit,
                group_by=group_by,
            )
            if group_by == "code":
                # 聚合档窗口不被 limit 吃掉 ⇒ 不能挂明细档那句「别按请求天数叙事」的警告
                return rows
            # 批0 0.8:窗口如实回报 —— 08-09 实测 days_back=30 真实只覆盖 5 自然日 / 60 只,
            # 而返回体一个字都不提 ⇒ LLM 按 30 天口径叙事。
            # ⚠️ 逐行附字段(**与 DEC-166 P0-2 同范式** · query_intraday 分位序列那处已如此),
            #   不另起一行 meta:多一行异形行会打断按行迭代的消费方。
            meta = annotate_window(rows, requested_days=days_back, limit=limit)
            for r in rows:
                r.update(meta)
            return rows
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_institution_survey",
                root_cause=f"SELECT institution_survey failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_hot_money_detail",
        description=(
            "查询游资每日明细 · **iFinD `hot_money_detail` ∪ tushare `hot_money_detail_ts` 两家叠加**(2026-10-08 DEC-273 · "
            "09-30 iFinD 认 23 只票、tushare 认 66 只且有 2023 起历史)。 stock_code 6 位(可选 · 按股查谁在买卖)· hm_name 派系名"
            "(可选 · 精确 · 两家词表不同:tushare 有 T王 / 三板组 …)· days_back 默认 30 · 最大 365 · limit 默认 200。 返回 list[dict]"
            "(trade_date DESC · |net_amount| 大优先)· 每条含 code/trade_date/hm_name/stock_name/buy_amount/sell_amount/net_amount(均元)"
            "/hm_orgs(营业部)/source_vendor(ifind | tushare)/**identity**(hotmoney / foreign / quant / inst / retail)。 同一席位同日两家都有 ⇒ "
            "只返 iFinD 那行。 🔴 **派系表一席一日一行、没有榜别列**:单日榜与三日累计榜同在的日子,这一行的 net_amount 可能是三日累计那一份"
            "(@10-19 ~ 11-20 两榜金额不同的席位:120 次取三日额 · 129 次取单日额 · 台账 #1250)⇒ 要某天的净额以 `query_lhb_inst_detail` "
            "按榜别去重后的那一组为准,这里的金额只作「谁在买卖」的方向参考。 🔴 两家派系表都混着**不是游资**的名字(境外机构 / 量化基金 · 量化打板 / 机构专用 / 沪深股通专用 / T王 = 东财拉萨散户)⇒ "
            "读「游资」只认 `identity='hotmoney'`。 用途:游资意图读数(谁在买卖 · 出货 / 接力 / 锁仓)+ 出口确认;"
            "派系画像(一日游率 / T+3 溢价 / 样本数)读证据包资金段或 `trader_stats_weekly`;**席位跟随入场维持否决**(DEC-163 批 4),"
            "游资在买不是买入理由。 ⚠️ 单位=元(net_amount 正=净买 / 负=净卖)· 与人工策展 get_trader_profile 体系独立。 空 list = "
            "窗口内无明细(非故障 · 非龙虎榜日)。"
        ),
    )
    def query_hot_money_detail_tool(
        stock_code: OptCode = None,
        hm_name: str | None = None,
        days_back: int = 30,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db import hot_money as hm_db

        try:
            return hm_db.query_hot_money_detail(
                stock_code=stock_code, hm_name=hm_name, days_back=days_back, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_hot_money_detail",
                root_cause=f"SELECT hot_money_detail failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_hot_money_list",
        description=(
            "游资名录(DEC-230 D4 · 由 iFinD 同花顺游资派系明细 `hot_money_detail` 按派系聚合 · 不再是 tushare 静态花名册)。 "
            "hm_name 派系名模糊匹配(可选 · None=全部出现过的派系)· limit 默认 200 · 最大 500。 **解读 hot_money_detail 的 hm_name 是谁**:"
            "返回 list[dict](最近出现在前)· 每条含 hm_name / orgs(该派系在龙虎榜上用过的营业部 · ` / ` 分隔 · 席位归属以派系表为准:"
            "`query_lhb_inst_detail` 每席已带按派系名认出的 `hm_name` / `identity` · 2026-11-06 起不看问财营业部类型)/ first_seen / last_seen / active_days / stocks / net_amount_total(元)/ source_vendor。"
            " ⚠️ `net_amount_total` = 派系表逐行相加:派系表没有榜别列,单日榜与三日累计榜同在的日子那一行可能是三日累计额(台账 #1250)⇒ 只作量级参考,不作净额读数。"
            " ⚠️ 操作风格描述(旧 tushare 字段)iFinD 无对应 ⇒ 不再提供;派系画像走 `trader_stats_weekly` 与 `get_trader_profile`。 "
            "hot-money-comprehensive 游资识别 · 配 query_hot_money_detail 用(detail 给动向 · list 给席位)。 空 list = 无匹配(非故障)。"
        ),
    )
    def query_hot_money_list_tool(
        hm_name: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        from src.db import hot_money as hm_db

        try:
            return hm_db.query_hot_money_list(hm_name=hm_name, limit=limit)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_hot_money_list",
                root_cause=f"派系名录聚合(hot_money_detail)失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_limit_list_daily",
        description=(
            "查询 PG limit_list_daily · 涨跌停个股日表(DEC-230 D4 · iFinD 问财 16:05 单写)。 stock_code 6 "
            "位(可选 · 按股查涨停史)· limit_status U(涨停)/D(跌停)/Z(炸板 = 盘中曾涨停、收盘未封)(可选)· min_limit_times 连板数 ≥ N(可选 · 找高位连板)·"
            " days_back 默认 10 · 最大 90(**= 表内最近 N 个交易日 · 锚表内最新数据日** · 周日 / 长假调 days_back=1 就是最近一个交易日 · DEC-252;此前按日历天,周日 days_back=1 恒空)· limit 默认 200。 **真封单/真炸板/真连板数**。 返回 "
            "list[dict](trade_date DESC · 连板数降序)· 每条含 code/trade_date/stock_name/industry(同花顺二级行业)/close/pct_c"
            "hg/amount/float_mv/total_mv(均元)/turnover_ratio/fd_amount(涨停或跌停封单额 · 炸板空)"
            "/first_time/last_time(HHMMSS · U / Z 为涨停时间 · D 为跌停时间)/open_times(开板次数)/up_stat(板/天 · 首板 1/1 · 仅 U)"
            "/limit_times(连续涨停 / 跌停天数 · 炸板空)/limit_status(U/D/Z)/**reason(涨停原因类别 · 同花顺 · U / Z 行)**。"
            " limit_amount(板上成交额)iFinD 无对应 ⇒ 恒空。 ⚠️ 金额/市值单位=元 · limit_times=真连板数(区分 3/7 板)· open_times=封板打开次数 · "
            "fd_amount=封单金额(越大封越死)· endgame / 证据包资金段 / 裁决庭 / limit-move-comprehensive 涨停与板级。 超 40,000 字符预算按原排序截断并追加 `_row_kind='truncated_by_budget'` 一行(DEC-252)。 空 list "
            "= 窗口内无涨跌停(非故障)。"
        ),
    )
    def query_limit_list_daily_tool(
        stock_code: OptCode = None,
        limit_status: str | None = None,
        min_limit_times: int | None = None,
        days_back: int = 10,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db import limit_list as ll_db
        from src.mcp_shared.output_budget import fit_rows

        try:
            return fit_rows(
                ll_db.query_limit_list_daily(
                    stock_code=stock_code,
                    limit_status=limit_status,
                    min_limit_times=min_limit_times,
                    days_back=days_back,
                    limit=limit,
                ),
                hint="传 limit_status / min_limit_times / stock_code 或 days_back=1",
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_limit_list_daily",
                root_cause=f"SELECT limit_list_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_limit_cpt_daily",
        description=(
            "查询 PG limit_cpt_daily · 最强板块连板天梯(DEC-230 D4 · iFinD 涨停池 × 同花顺现行概念聚合 · 16:05 与涨停池同批写)。"
            " 成分 = 同花顺产业题材类概念(theme_class='industry' · 融资融券 / 国企改革这类宽概念不进)· concept 概念名模糊匹配(可选 · None=全部 ~20 天梯)· "
            "days_back 默认 10 · 最大 90(表内最近 N 个交易日 · DEC-252)· limit 默认 100 · 最大 500。 返回 list[dict](trade_date DESC · hot_rank 升序=最强在前)· 每条含 "
            "ts_code(同花顺概念码 885xxx.TI)/trade_date/name(概念名 · 与 query_concept_flow 同名)/days(连续进前 20 天数)/up_stat(最高连板那只的 板/天)"
            "/cons_nums(最高连板高度)/up_nums(概念内涨停家数)/pct_chg(概念指数当日涨跌幅%)/hot_rank(1=最强 · 按 家数 → 板高 → 涨幅)。 ⚠️ ts_code "
            "是板块码非个股 · 配 query_concept_flow(资金)+ narrative(题材叙事)用 · 证据包 / endgame / 研判场 题材梯队强度 + "
            "theme-comprehensive 题材轮动/theme-comprehensive 板块联动。 空 list = 窗口内无天梯(非故障)。"
        ),
    )
    def query_limit_cpt_daily_tool(
        concept: str | None = None,
        days_back: int = 10,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        from src.db import limit_list as ll_db

        try:
            return ll_db.query_limit_cpt_daily(concept=concept, days_back=days_back, limit=limit)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_limit_cpt_daily",
                root_cause=f"SELECT limit_cpt_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_cluster_phase_overrides",
        description=(
            "DEC-239 D4 4.3(2026-09-25 · DEC-242)· 读 `cluster_phase_override`:研判场市场主线席对机械簇相位"
            "(`market_mainline_daily.phase_reading`)的改写登记(写口 `record_cluster_phase_override` · 不登记 = 同意机器读数)。"
            "days_back 默认 7(周会读一周)· 最大 120 · limit 默认 200。每行:trade_date / cluster_id / cluster_key / cluster_name / "
            "machine_phase(机器读数)/ override_phase(改写后)/ new_readings(改写依据里页上没有的新增读数)/ basis / "
            "n_members(该簇当日 hit ∪ surge 成员数 · null 且 home_note 写「主线页该日已重算、本簇不在页上」= 成员读不回来,不是没有成员)/ member_t1_median / member_t5_median(成员 T+1 / T+5 中位 % · **现算** · "
            "未满印 null 不填 0)/ n_t1 / n_t5。"
            "🔴 读法(周会「簇级段位记分」DEC-237 ③ 加格):「改写 n」= 行数;「改写后 t5」= member_t5_median,与同日机器读数为该相位的"
            "簇成员 t5(`query_intraday(task_id='market_mainline_daily')` + `query_concept_flow`)并排念;n<20 只报趋势,"
            "**不作任何裁决依据、不自动改阈值**(DEC-226 口径)。空 list = 窗口内无改写(非故障 · 全部同意机器读数本身就是读数)。"
        ),
    )
    def query_cluster_phase_overrides_tool(
        days_back: int = 7,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db import cluster_phase_override as cpo_db

        try:
            return cpo_db.query_cluster_phase_overrides(days_back=days_back, limit=limit)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_cluster_phase_overrides",
                root_cause=f"SELECT cluster_phase_override failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_line_attribution",
        description=(
            "🔴 **DEC-306 一票一源 · 归属总表读口**(与证据包「🧭 归属页」同一函数 `line_attribution.load_sheet`)。"
            "每只该分清的票(持仓 ∪ 作战计划 ∪ 庭前候选面 ∪ 研究方向关键票 ∪ 主线页前 12 线的票 ∪ 每条线的龙头)"
            "市场按哪条线交易:机器按落库说法认(模型裁定 > 涨停原因 > 板块异动快讯(自家快讯 / 公告只作旁证 · 单独不定线 · DEC-310) · 最新一场的说法定线 · 都没有再看主驱动)· "
            "🔴 DEC-307 起「线」= 题材(主线页一行 = 一个题材 · 键 `reason:<题材词>` · 簇 id 跟题材走、跨日不变)。"
            "参数:trade_date(ISO · 缺 ⇒ 最新主线页日 · 取 ≤ 它最近的主线页日)/ codes(只看这些票 · 不在范围里的也现算)/ "
            "only_pending(只回待裁)。返 {data_day, counts:{pending, ruled, certain, unlined}, pending_review, rows:[{code, name, roles, status, "
            "home_text, cluster_id, cluster_key, cluster_name, basis, pending(待裁原因), evidence(新 → 旧 · 带来源标), driver, review?}]}。"
            "status:`pending` 待裁(研判场市场主线席逐只裁 · `record_line_ruling`)· `ruled` 已裁 · `certain` 确定 · "
            "`unlined` 未入线(近 10 日没有任何对得上线的说法 · 市场还没在交易它)。"
            "🔴 DEC-333(2026-11-11):候选面里机器未入线、但市场已在交易的票(规则见登记表 `line.one_stock_one_source`)改列 `pending` —— "
            "行上 `review: true`、待裁原因以「市场在交易 · 机器没认出」打头并带候选来源 · 当日涨幅 · 当天主驱动 · 最近一次说法 · 挂名线;"
            "`home_text` 照旧「未入线」(归属不改 · 裁了才算);`pending_review` = 这一类几只。"
            " 🔴 **裁定复核(台账 #1136 ④ · 周会「被下一场说法推翻 k」的正式读口)**:传 `ruling_review_days=N`(≤60 · 自然日 ·"
            " trade_date 给了 = 窗口终点)⇒ 改返 {since, until, counts:{ruled 裁 n · changed_machine 改了机器 m · stock_only 个股行情 x ·"
            " held · overturned 推翻 k · off_line · no_statement · no_next}, overturn_rate, rows:[{trade_date, code, source_task, ruled,"
            " next_day, next_line, next_evidence, verdict}]}。推翻 = 裁定日后第一个主线页日的涨停原因 / 板块异动快讯按同一把尺认到**另一条线**"
            "(比簇 id · 无簇 id 比簇码 —— 近义题材名并在同一条线里**不算**推翻;别再按题材名字面比)· 推翻率分母 = held + overturned + off_line。"
        ),
    )
    def query_line_attribution(
        trade_date: str | None = None,
        codes: OptCodeList = None,
        only_pending: bool = False,
        ruling_review_days: int | None = None,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.fetch import line_attribution as la

        try:
            d = _date.fromisoformat(str(trade_date)[:10]) if trade_date else None
            if ruling_review_days is not None:
                return la.query_ruling_review(days_back=int(ruling_review_days), until=d)
            return la.query_sheet(trade_date=d, codes=codes, only_pending=bool(only_pending))
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_line_attribution",
                root_cause=f"归属总表读取失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_lhb_list",
        description=(
            "查询 PG lhb_list · 龙虎榜个股净额日表(DEC-117 阶段B 立表)。 🔴 **数据源 = tushare `top_list` 单写**(2026-11-06用户拍板换源 · "
            "`src/fetch/tushare_lhb.py` 每交易日 19:00 首写 + 21:05 同源复取重写 · source_vendor=tushare;"
            "2026-06-05 ~ 11-06 的历史行是 iFinD 问财写的 · source_vendor=ifind · 同一天只有一家)。"
            " **原因文本两段写法不同**:tushare「日涨幅偏离值达到7%的前5只证券」· 问财「日涨幅偏离值达7%的证券」;"
            "单日榜同票几个原因并成一行(「;」拼接 · 两段一致),窗口累计榜(原因含「累计」)各自一行。"
            " 🔴 **同票同日可有单日榜与三日累计榜两组行,求和前先按榜别去重**(三日榜金额是覆盖那几天的累计、已含当天):"
            "系统读方一律经 `lhb_pg.counted_lhb_keys` —— 单日榜照算 · 三日榜只在覆盖期里没有单日榜时算 · 连续几天的三日榜只算最新一张"
            "(台账 #1250 · 000595 @11-16 两行相加 98,569,065.04,单日榜实为 1,973,264.22)。"
            " stock_code 6 位(可选 · 按股查龙虎榜史)· days_back 默认 30 · 最大 365(按自然日回溯)· limit 默认 200 · 最大 1000。"
            " 🔴 **表最早 trade_date = 2026-06-05**(@2026-10-12 现查 · 回补才会前移):days_back 超出这一天的部分**不会返回任何行、"
            "也不报错** —— 查 365 天实际只覆盖 2026-06-05 起约 4 个月,别把「更早没行」读成「更早没上过榜」;"
            "更早的席位史走策展游资库 get_trader_profile(`actions` · china-market 的 `get_lhb_detail` 读的就是本表,起点相同)。"
            " **龙虎榜个股净买入真数据**(raw feed · 与策展 get_trader_profile 体系独立)。"
            " 返回 list[dict](trade_date DESC · |净买入| 大优先)· 每条含 "
            "code/trade_date/stock_name/close/pct_change/turnover_rate/amount(总成交)"
            "/l_buy/l_sell/l_amount(龙虎榜买卖/成交)/net_amount(净买入)/net_rate/amount_rate(占比%)"
            "/float_values(流通市值)/reason(上榜原因)· 金额均元。 ⚠️ 单位=元(net_amount 正=净买入/负=净卖出 · = l_buy - "
            "l_sell)· 配 query_lhb_inst_detail 看席位 · 证据包资金段 / endgame / 裁决庭 / hot-money-comprehensive "
            "龙虎榜解码与深度。 空 list = 窗口内无龙虎榜(非故障 · 非龙虎榜日)。"
            " 🔴 **行情列口径(ISSUE-0823G ② · 2026-09-18 治本)**:close / pct_change / turnover_rate / amount /"
            " float_values 先取本库**同日**行(`daily_quotes` + `daily_basic_daily.circ_mv_yi`),本库那一列缺才用 tushare 同日值;`amount` = **当日总成交(1 日)**,"
            "与 reason 是单日榜还是窗口榜**无关**(窗口榜不回退 tushare 的区间成交);单日榜 `net_rate` / `amount_rate` 的分母就是它,"
            "**窗口累计榜的两个占比取 tushare(分母 = 区间成交 · 2026-10-30 起)**。"
            "⚠️ 09-17 切换夜回补曾把问财**查询日**的行情写进全部历史行(5,425 行 amount = 09-17 当日值),09-18 已按同日行整表重算;"
            "同一票同日多条 reason 行的行情列相同、龙虎榜三额不同。"
        ),
    )
    def query_lhb_list_tool(
        stock_code: OptCode = None,
        days_back: int = 30,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db import lhb_pg

        try:
            return lhb_pg.query_lhb_list(stock_code=stock_code, days_back=days_back, limit=limit)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_lhb_list",
                root_cause=f"SELECT lhb_list failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_lhb_inst_detail",
        description=(
            "查询 PG lhb_inst · 龙虎榜营业部席位明细(**写方 = tushare `top_inst` 单写 · 2026-11-06 起** · side 0/1 已映射成 buy/sell;"
            "2026-09-17 ~ 11-06 的历史行是 iFinD 问财写的 · source_vendor 区分)。 stock_code 6 "
            "位(可选 · 按股查谁在席位上买卖)· exalter 营业部名模糊(可选)· side 'buy'(买方席位)/'sell'(卖方席位)(可选 · DEC-230 起表内真值 · 旧 '0'/'1' 仍兼容映射)· days_back 默认 30 · "
            "最大 365 · limit 默认 300 · 最大 1000。 一只票同日可因多个原因上榜 ⇒ 单日榜一组席位(几个单日原因「;」拼成一个 reason)、窗口累计榜另一组(三日累计额)。"
            " 🔴 **同票同日可有单日榜与三日累计榜两组行,求和前先按榜别去重**:系统读方一律经 `lhb_pg.counted_lhb_keys`"
            "(单日榜照算 · 三日榜只在覆盖期里没有单日榜时算 · 连续几天的三日榜只算最新一张 · 台账 #1250 —— 000595 @11-16 江苏路 单日 −4,061.56 万、三日 +1,899.10 万)。"
            " 返回 list[dict](trade_date DESC · |净买入| 大优先)· 每条含 "
            "code/trade_date/exalter(营业部名)/side(buy 买方/sell 卖方)/buy/sell/net_buy(均元)"
            "/buy_rate/sell_rate(占比%)/reason/source_vendor + **hm_name**(两家游资派系表按归一席位名认出的派系 · 认不出 = null)"
            "+ **identity**(席位身份 · inst 机构专用 / foreign 股通·境外 / hotmoney 游资 / quant 量化 / retail 拉萨散户 / null 普通营业部 · "
            "只按派系名认,不看问财营业部类型 · 规则 data.lhb_seat_identity_by_faction)。 ⚠️ 单位=元 · side='buy' 是买方 top5 席位 / 'sell' 是卖方 top5"
            "席位(同营业部可同时在两侧)· **raw feed 营业部名是自由串 · 与人工策展 traders/seats 体系独立** · 配 query_lhb_list "
            "看个股净额 · 证据包资金段/endgame/hot-money-comprehensive 席位排名/hot-money-comprehensive 游资集群。 🔴 **空 "
            "list 先当「该票窗口内没上过龙虎榜」**(龙头不一定上榜:炸板 −1% / 涨停未达偏离值都不上),用 `query_lhb_list(stock_code)` "
            "核当日有没有上榜行 —— **上榜日有行而本表无行**才是缺数(2026-10-09:10-08 夜研判场把 4 只未上榜的龙头读成「当晚未全量落库」,"
            "两家源核对均未上榜 · 当日榜单 66 只、席位明细 66 只一一对齐)。"
        ),
    )
    def query_lhb_inst_detail_tool(
        stock_code: OptCode = None,
        exalter: str | None = None,
        side: str | None = None,
        days_back: int = 30,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        from src.db import lhb_pg

        try:
            return lhb_pg.query_lhb_inst_detail(
                stock_code=stock_code,
                exalter=exalter,
                side=side,
                days_back=days_back,
                limit=limit,
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_lhb_inst_detail",
                root_cause=f"SELECT lhb_inst failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_main_business_segment",
        description=(
            "查询 PG main_business_segment · 主营构成分段(DEC-117 阶段B · tushare fina_mainbz_vip · DEC-116 "
            "皇冠明珠核心)。stock_code 6 位(强烈建议传 · 全市场分段巨量)· report_period 报告期 YYYYQn(如 2025Q4 年报/2025Q2 "
            "半年报 · 可选)· limit 默认 200 · 最大 1000。 数据源 tushare fina_mainbz_vip 产品维度(多期分段收入/利润/成本 · "
            "token 无反爬)。 🔴 **返回行里混着「不是分部」的行 —— 算占比前必须先剔,否则分母是错的(`pending_work #412` · 2026-09-08 实测)"
            "**:① `bz_item` 字面值 **`产品`** 是 tushare 的**分类合计行**,不是一个分部 —— 实测 XXXXXX:`产品` N 亿 = "
            "茅台酒 777.24 + 其他系列酒 129.34 + 其他业务 16.19;全库 **50,904 行**、命中 **88.3%** 的 (code, 报告期) 组。"
            "把它算进分母 ⇒ 任何「top1 占比」**恒 ≈ 0.5**(合计/(合计+其余)),那是算法伪影不是「主营分散」。同族还有 `合计特别调整` / `分部间抵销`(可为负)。"
            "② **同一分部被落成同额别名两行**(XXXXXX「其他系列酒」/「其他酒系列」同为 N 亿;XXXXXX「其他」/「其他主营业务」同额),命中 "
            "**21.5%** 的组 ⇒ 分母再被放大一次。 🟢 **别再自己跑正则 —— 直接读 `is_subtotal`**(2026-09-10 `#523` 升档:reader "
            "侧结构性识别,不再靠本 description 让你逐条判)。`is_subtotal=True` 一律剔,`subtotal_basis` "
            "说明凭什么剔:`literal_total`(字面合计行)/ `sum_of_N_rows`(**它逐分精确等于另外 N 行之和**)/ `none`(真分部)/ "
            "`unknown_*`(截断或组过大 ⇒ 判不出,**别当成不是小计**)。剔完仍需按 `bz_sales` 同额去重(那是别名重复,不是小计)。 🔴 "
            "**为什么非升档不可**:字面词表抓不到**第二层小计** —— 实测 600737 中粮糖业 2025Q4`食糖贸易` 243.05 亿 = 加工糖 91.05 + 贸易糖 "
            "87.32 + 自产糖 64.68,字面不含「合计」二字,照旧口径会把 **91.7% 的糖收入当成一个分部**,并掩盖「糖业务里 73.4% "
            "是加工+贸易(糖价上涨时属成本端/零弹性通道)、仅 26.6% 自产糖是纯多头」这一关键结构。剔干净后真值(2025Q4 · n=6,435 · k≥2):top1 占比 "
            "**p25/p50/p75 = 0.487 / 0.631 / 0.816** · **≥80% 单一 27.2%**(旧口径只有 1.6%,差 17 倍)· ≥50% "
            "72.6% · 分部数中位 3。 ⚠️ 本表**没有** `segment_type` 列;口径列是 `bz_code`,而全库唯一值 = **`'P'`(全部按产品)** "
            "⇒「同一 code 同一报告期并存按产品与按地区两套」**已现查证伪**,别照那个假设去分组。 返回 list[dict](report_period DESC · "
            "bz_sales 降序)· 每条含 code/report_period/bz_item(分段名)/bz_code/bz_sales(分段收入)/bz_profit(分段利润)"
            "/bz_cost(分段成本)/curr_type(货币)/**gross_margin_pct(分段毛利率% · reader 已算 = (收入-成本)/收入×100)** "
            "+ **gross_margin_basis**(ISSUE-0816N 2026-08-17 新增三值:`disclosed` 算得出 / "
            "`issuer_not_disclosed` **有分段收入但发行人没披露分部成本** / `no_segment_revenue` 连收入都没有)。 🔴 **拿到 null "
            "先看 gross_margin_basis,别当系统坏了**:全库 bz_cost 有值率 **78.1%**,2025Q4 只有 **116/6,896 只(1.7%)"
            "**整只无成本 —— 但那 1.7% 里就有 600183 生益科技(**发行人自 FY2024 起不再披露分部成本**:20231231 五段全有、20241231 与 "
            "20250630 全无 · live 真核)。`issuer_not_disclosed` 是**发行人口径变更,不是缺陷**,该换实证路径(公告级业绩 + 行业价格)"
            "而不是等修。 ⚠️ 金额=元 · **皇冠明珠 = 多分段中 gross_margin_pct 最高且 bz_sales 占比可观的环**(DEC-116 定价权)· "
            "多期序列毛利率下行 = 伪定价权(硅料式)· **多期已回补到 2022**(2026-08-17 · 全表 9.4 万→35.7 万行 ·期数 5→17 · 4,185 "
            "只票有 8 期;此前 89% 的票 ≤2 期,两个点画不出趋势)· ⚠️ **bz_item 分段名跨期会变**(600183 覆铜板 2023Q4 叫「覆铜板和粘结片」)⇒ "
            "拼序列按语义对齐不按字符串等值 · curr_type 出口型可能 USD(跨币种比较需注意)· industry_chain_research 卡点定价权 / "
            "valuation-comprehensive 护城河 / company-fundamentals-comprehensive 商业模式。 空 list = "
            "该股未披露主营构成(非故障 · 非年报/半年报或未拆分)。"
        ),
    )
    def query_main_business_segment_tool(
        stock_code: OptCode = None,
        report_period: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db import main_business as mb_db

        try:
            return mb_db.query_main_business_segment(
                stock_code=stock_code, report_period=report_period, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_main_business_segment",
                root_cause=f"SELECT main_business_segment failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_index_valuation",
        description=(
            "查询 PG index_valuation_daily · 宽基指数估值分位(DEC-230 D3-C · iFinD 17:25 单写)。 ts_code "
            "指数码全串(000001.SH 上证 / 000016.SH 上证50 / 000300.SH 沪深300 / 000905.SH 中证500 / 000852.SH 中证1000 / "
            "399001.SZ 深证成指 / 399006.SZ 创业板 / 399005.SZ 中小100 / 399016.SZ 深证创新 / 000005.SH 商业 / 000006.SH 地产 · 建议传 · 算百分位必需)· "
            "lookback_days 默认 1095(3年)· limit 默认 800。 🔴 **估值口径 = iFinD 个股时点估值的成分求和**(整体法:Σ总市值 ÷ Σ盈利 · "
            "pe = 静态 LYR · pe_ttm = TTM · Σ盈利 ≤0 ⇒ 空);成分 = iFinD 指数成份,**历史段用当前成分回算**(iFinD 历史成份给不全 ⇒ 有幸存者偏差);"
            "turnover_rate = iFinD 指数换手 · turnover_rate_f = 成分 Σ成交量 ÷ Σ自由流通股。⚠️ 2026-09-17 前是 tushare index_dailybasic "
            "(另一种估值口径 · 已清出本表),引用旧报告里的数不可与本工具比。 返回 list[dict](trade_date DESC)· 每条含 ts_code/trade_date/pe/pe_ttm/pb/turnover_"
            "rate/turnover_rate_f · **最新行额外含 pe_percentile/pb_percentile(当前 PE_ttm/PB 历史百分位%)+ "
            "history_count**。 ⚠️ PE/PB 比率无量纲 · **低百分位=低估=估值修复候选**(估值分位找十倍股核心)· ⚠️ history_count<60 "
            "百分位不可靠(EOD 累积成熟 · 诚实标)· regime/valuation-comprehensive DCF/估值修复。 空 list = 无数据(非故障)。"
        ),
    )
    def query_index_valuation_tool(
        ts_code: str | None = None,
        lookback_days: int = 1095,
        limit: int = 800,
    ) -> list[dict[str, Any]]:
        from src.db import valuation_pg

        try:
            return valuation_pg.query_index_valuation(
                ts_code=ts_code, lookback_days=lookback_days, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_index_valuation",
                root_cause=f"SELECT index_valuation_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_sw_industry_valuation",
        description=(
            "查询 PG sw_industry_daily · 申万行业估值分位(DEC-230 D3-B · iFinD 17:25 单写)。 ts_code "
            "申万行业指数码全串(如 801010.SI 农林牧渔 · 表里后缀仍是 .SI · 建议传 · 算百分位必需)· lookback_days 默认 1095(3年)· limit 默认 800。 "
            "数据:全部有成员的申万一 / 二 / 三级行业;close / pct_change = iFinD 申万指数日线(约 86 个二 / 三级行业**没有指数行情**,这些行 close 为空);"
            "🔴 **pe / pb = iFinD 个股时点估值的成分求和**(pe = Σ总市值 ÷ Σ TTM 盈利 · 行业整体亏损 ⇒ 空;成分 = 当前申万成员,历史段按当前成员回算)。"
            "⚠️ 2026-09-17 前是 tushare sw_daily(申万官方估值口径 · 已清出本表),量级不同不可比。 返回 list[dict](trade_date DESC)· 每条含 "
            "ts_code/trade_date/name/close/pct_change/pe/pb · **最新行额外含 "
            "pe_percentile/pb_percentile(当前 PE/PB 历史百分位%)+ history_count**。 ⚠️ "
            "**低百分位=行业低估=估值修复/轮动候选** · history_count<60 百分位不可靠(EOD 累积)· theme-comprehensive 板块联动 / "
            "theme-comprehensive 题材轮动 / industry_chain 行业估值。 空 list = 无数据(非故障)。"
        ),
    )
    def query_sw_industry_valuation_tool(
        ts_code: str | None = None,
        lookback_days: int = 1095,
        limit: int = 800,
    ) -> list[dict[str, Any]]:
        from src.db import valuation_pg

        try:
            return valuation_pg.query_sw_industry_valuation(
                ts_code=ts_code, lookback_days=lookback_days, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_sw_industry_valuation",
                root_cause=f"SELECT sw_industry_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_chip_distribution",
        description=(
            "查询 PG chip_cost_tushare_daily · 筹码分布与获利盘(tushare cyq_perf 单写 · 19:40 晚间档 · 2019 起 · "
            "2026-11-06 换源:原 iFinD 问财 18:40 / 21:40 两班停用 · 全系统只此一套筹码)。 stock_code 6 "
            "位(建议传 · 单股筹码演变)· days_back 默认 30 · 最大 365 · limit 默认 60。 返回 list[dict](trade_date DESC)· 每条含 "
            "code / trade_date / cost_5pct · cost_95pct(5 / 95 分位成本 元 = 90% 筹码区间)/ cost_15pct · cost_85pct(15 / 85 分位 元)/"
            " cost_50pct(中位成本 元)/ weight_avg(平均成本 元)/ his_low · his_high(历史最低 / 最高 元)/ winner_rate(获利盘 %)/"
            " source_vendor。 当日行最早约 19:40 后才有(偶尔源端晚到 21:40);之前调到的是上一交易日 —— 看 trade_date。"
            " 读法:winner_rate 低 = 套牢盘重 · 现价 vs weight_avg 看多数筹码盈亏 · 宽 = (95 分位 − 5 分位) ÷ 中位成本"
            "(窄 = 集中)· 阈值与分位现查同源序列,不抄死数(2026-11-06 前系统读的 iFinD 获利盘比本表同日低,逐日中位差 0.8~9.5 个百分点〔10-26 ~ 11-06〕· 不跨源比)。"
            " 空 list = 窗口内无筹码(非故障)。"
        ),
    )
    def query_chip_distribution_tool(
        stock_code: OptCode = None,
        days_back: int = 30,
        limit: int = 60,
    ) -> list[dict[str, Any]]:
        from src.db import chip_pg

        try:
            return chip_pg.query_chip_distribution(
                stock_code=stock_code, days_back=days_back, limit=limit
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_chip_distribution",
                root_cause=f"SELECT chip_cost_tushare_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_share_float_unlock",
        description=(
            "查询 PG share_float_unlock · 限售解禁(DEC-117 Tier3 · tushare share_float)· **暗雷防御**。 "
            "stock_code 6 位(传则返该股在本表的全部解禁行 · 不限窗口)· upcoming_days 前瞻窗口天数(stock_code=None 时=全市场未来 N 天解禁 · "
            "默认 90 · 最大 730)· min_ratio 解禁占比 ≥ N%(只看大解禁)· limit 默认 200。 数据源 tushare "
            "share_float(限售股解禁明细 · 解禁日/股数/占比/股东/类型)· 写方 = 17:00 / 19:40 tushare 补数班按公告日增量(回看 5 天 · "
            "DEC-230 §8.1 换 iFinD 单写待真调对比)。 返回 list[dict]· 单股=float_date DESC · "
            "全市场前瞻=float_date ASC(最近解禁在前)· 每条含 code/float_date(解禁日)/holder_name(解禁股东)"
            "/ann_date/float_share(解禁股数 股)/float_ratio(占总股本 %)/share_type(类型)。 ⚠️ **float_ratio 高(如 "
            ">10%)+ float_date 近期 = 抛压暗雷**(段永平/Fisher 风险防御)· 解禁股东+类型判断抛压意愿(首发原始股/定增/股权激励)· "
            "持仓体检/卖出时机/governance-risk-comprehensive 黑天鹅。"
            " 🔴 **空 list ≠ 无解禁压力**(ISSUE-0822D):① 本表 `float_date` 最早 2025-08-27(2026-09-18 现查),只有部分股票有行;"
            "② **董监高锁定股按年滚动释放、没有解禁日,结构上不进本表**(XXXXXX 限售约占总股本 10%,本表 0 行);"
            "③ 定增 / 股权激励限售也出现过「当时返空、后来才补进」(300395:2026-08-23 返空,现已有行)。 ⇒ 返空时先看 `query_daily_basic` 的 `total_share` 与 `float_share`:"
            "两者相等 = 确无限售股;不等 = 限售股(或 A+H / B 股公司的非 A 股部分)仍在、只是本表没有排期 ——"
            "要下「无解禁压力」须 china-market `search_announcement(code, keyword='限售股上市流通')` 补偿扫描并注明。"
            " 空 list = 本表无行(非故障 · 不等于无解禁)。"
        ),
    )
    def query_share_float_unlock_tool(
        stock_code: OptCode = None,
        upcoming_days: int = 90,
        min_ratio: float | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db import share_float_pg

        try:
            return share_float_pg.query_share_float_unlock(
                stock_code=stock_code,
                upcoming_days=upcoming_days,
                min_ratio=min_ratio,
                limit=limit,
            )
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_share_float_unlock",
                root_cause=f"SELECT share_float_unlock failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_research_reports",
        description=(
            "查询 PG research_reports · 东财全市场研报归档(DEC-109 Phase 2 · DEC-230 §8.2 该类唯一源)· writer = 每交易日 21:30 "
            "`fetch_research_reports_eod`(东财 reportapi `code='*'` 全市场近 2 日 · 按天分片)·"
            " **industry_chain_research 周日周锚轻会(ICR) / weekly_review 周末扫底 的原料源**。 🔴 **覆盖边界(2026-09-18 现查)**:"
            "stock 类最早 **2026-05-16**、industry / strategy 类最早 **2026-06-06**,更早的没入库 ⇒ 窗口跨过起始日时,"
            "起始日之前的空白是没入库,不是没研报。 🔴 **算「行业研报覆盖密度」必须传 "
            "group_by='industry'(ISSUE-0816R)**:明细档 limit 上限只有 500、抓取侧单次翻页硬顶 **2000**(真核 90 天 industry / strategy 都正好停在 2000 ⇒ 抓取按天分片)⇒ **宽窗按返回条数算密度,分母是被截断的**。group_by='industry' 在 "
            "PG 里聚合完再返:每行 industry/n_reports/n_orgs/n_codes/n_days/first_publish_date/last_publish_da"
            "te + aggregate_mode='industry' · 按 n_reports DESC。 真核可用信号(2026-06-02 live 验):**① 行业研报覆盖密度**(**走 group_by='industry'** = "
            "哪条链机构密集覆盖的动能 proxy · 78 行业)**② 共识 EPS level**(eps_predict_* 92% 填充)**③ 评级分布**(rating "
            "买入/增持/中性)→ 喂活跃主线判断。 industry 精确券商行业标签(None=全行业 · 建议先无过滤扫近端 group by industry 拿真标签 + 计数)·"
            " days 近 N 天 publish_date 窗口(默认 30 · 上限 365)· code 单股 6 位 · limit(默认 100 · 上限 500)。 ⚠️ "
            "rating_change(评级跳变)param 保留但**现全市场写入端 NULL**(东财 code='*' 响应无 emRatingChange · F-09 登记)→ "
            "个股评级跳变/consensus 上修起点改走 **live get_research_reports(code=龙头)**(单股响应含)。 ⭐ DEC-117 "
            "§22(2026-06-06)· **report_type 维度**(stock 个股/industry 行业/strategy 策略)· EOD 现循环 qType "
            "0/1/2 灌全(旧只个股 · 漏行业研报[最大类·产业链核心]+策略)· **report_type='industry' 查行业研报喂产业链 lead-lag / "
            "'strategy' 查宏观策略**(行业/策略 code='000000' 非个股)。 返回 list[dict](publish_date 倒序)· 每条含 "
            "code/publish_date/org/title/rating/rating_change/industry/eps_predict_this_year/eps_pred"
            "ict_next_year/eps_predict_two_year/report_type。"
            " 🔴 **个股档(传 code)返空 ≠ 没有研报 / 没有卖方覆盖**(ISSUE-0819D2):本表只收全市场接口吐出来的那一部分,"
            "单票远不全(2026-09-18 现查 XXXXXX:近 180 天本表 2 份,`query_consensus_revision` 同窗二十余家券商出过预测)"
            "⇒ 判「有没有覆盖 / 几家覆盖」走 `query_consensus_revision(stock_code)`(`orgs_n`)或 china-market "
            "`get_consensus_eps(code)`(`org_count`),单票研报清单走 china-market `get_research_reports(code)`(东财个股口 · live);"
            "本工具个股档只作标题流补充,返空也不许写成「无机构关注」。 空 list = 本表窗口内无行(非故障 · 不等于没有研报)。"
        ),
    )
    def query_research_reports_tool(
        industry: str | None = None,
        days: int = 30,
        rating_change: str | None = None,
        code: OptCode = None,
        limit: int = 100,
        report_type: str | None = None,
        group_by: str | None = None,
    ) -> list[dict[str, Any]]:
        from src.db import research_reports as rr_db

        # 6 位 code 守护(对齐 query_individual_capital_flow/share_pledge 范式 · L6 精神:
        # 畸形 code 显式报错不静默返 [] 伪造"无研报")
        if code is not None and (len(code) != 6 or not code.isdigit()):
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_research_reports",
                root_cause=f"code 必须 6 位数字(None=全市场)· 收到 {code!r}",
            )
        from src.mcp_shared import annotate_window

        try:
            rows = rr_db.query_research_reports(
                industry=industry,
                days=days,
                rating_change=rating_change,
                code=code,
                limit=limit,
                report_type=report_type,
                group_by=group_by,
            )
            if group_by == "industry":
                # 聚合档窗口在 PG 里算完 ⇒ 不挂明细档那句「别按请求天数叙事」
                return rows
            # 批0 0.8:08-09 实测 days=30 + report_type='industry' 真实只覆盖 12 自然日 /
            # 8 交易日(limit 上限 500 截断),而返回体不提 ⇒ LLM 按 30 天叙事。逐行附窗口真值。
            meta = annotate_window(rows, requested_days=days, limit=limit)
            for r in rows:
                r.update(meta)
            return rows
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_research_reports",
                root_cause=f"SELECT research_reports failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_rule_budget",
        description=(
            "查询 PG rule_budget_snapshot · **各 LLM 任务规则文本字数读数**"
            "(rule_budget_audit 周日 19:10 写)· weekly_review §5 第 2 步「规则文本字数」的取数口。"
            " 🔴 **预算线已取消(DEC-279 ⑨ · 2026-10-11用户拍板)**:只是读数,没有(略),不据它压缩或删规则。"
            " audit_date 指定期 YYYY-MM-DD · None(默认)拿最新一期。"
            " include_disabled=False(默认)滤掉已停用任务"
            "(已退役任务的 disabled spec 仍在账上,会淹没真正要治的 enabled 任务)。"
            " limit 默认 40 · 最大 200。"
            " 返回 list[dict]:audit_date / task_id / total_chars(有效加载字符 = Layer3 SKILL.md"
            " + 其引用的 _shared + Project INSTRUCTIONS)/"
            " delta_vs_prev(周环比 · 只是读数)/"
            " task_enabled / llm_read_chars / details · ORDER BY total_chars DESC。"
            "(原 instructions_ui_chars / instructions_drift 两列 = Cowork UI 手贴副本 · 2026-10-29 随 Cowork 移除停写不再返回)"
            " ⚠️ 字符口径一律 `len(text)` **不是 wc -c**(中文 1 字 = 3 字节,差 1.5-3 倍 · 铁律38①)。"
        ),
    )
    def query_rule_budget_tool(
        audit_date: str | None = None,
        include_disabled: bool = False,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        try:
            parsed = date_type.fromisoformat(audit_date) if audit_date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_rule_budget_input",
                root_cause=f"audit_date parse failed (need YYYY-MM-DD): {e}",
            ) from e
        lim = max(1, min(int(limit), 200))

        cols = [
            "audit_date",
            "task_id",
            "total_chars",
            "delta_vs_prev",
            "task_enabled",
            "llm_read_chars",
            "details",
        ]
        where = (
            ["audit_date = %(d)s"]
            if parsed
            else ["audit_date = (SELECT max(audit_date) FROM rule_budget_snapshot)"]
        )
        params: dict[str, Any] = {"d": parsed} if parsed else {}
        if not include_disabled:
            # NULL(未登记 enabled 态)保留 —— 缺数据不当停用处理,不静默丢行
            where.append("(task_enabled IS TRUE OR task_enabled IS NULL)")
        sql = (
            f"SELECT {', '.join(cols)} FROM rule_budget_snapshot "
            f"WHERE {' AND '.join(where)} ORDER BY total_chars DESC LIMIT {lim}"
        )
        conn = _connect_pg()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
            return [_row_to_dict(r, cols) for r in rows]
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_rule_budget",
                root_cause=f"PG query failed: {e}",
            ) from e
        finally:
            conn.close()

    # 🔴 DEC-261(2026-10-02 · 批 3):票级 / 市场级博弈状态表的读口(0-LLM 19:54 / 19:57 写 · 读数不进闸 DEC-227)
    @server.tool(
        name="query_game_state",
        description=(
            "**票级博弈状态表**(PG `stock_game_state_daily` · 每晚 19:57 · 宇宙 = 候选面 ∪ 持仓 ∪ 方向 key_stocks ∪ 主线页成员 · DEC-261)"
            "—— 比散户深一层的「底层真实情况」五列组,**全是读数不是闸**(DEC-227):"
            " ① 有效流通 `eff_float_shares` / `eff_turnover_pct`(流通股 − 锁定类持股:控股及一致行动人 + 国家队系 + 社保养老年金 + "
            "保险/公募/QFII 连续 ≥2 季末不变;`eff_float_basis`=`top10_locked` 才是扣过的,`free_share_fallback` = 无前十大数据退 iFinD 自由流通 · 读数必带 basis)"
            " ② 强手成本带 `strong_cost_mid/lo/hi` + `px_vs_strong_cost_pct`(现价在真强手成本之上多少 % · `strong_cost_sources` 列出用了哪几个锚:大宗机构接盘价 / 机构席 LHB 买入日 VWAP / 定增价 / 增持均价 / 回购均价 · 🔴 没有真来源 = NULL,不是缺数)"
            " ‖ 筹码均价带 `chip_cost_mid/lo/hi` + `px_vs_chip_cost_pct`(筹码模型 weight_avg / cost_50pct · 模型估算的全体持仓均价,不是强手 ·用户2026-10-30 拆开)"
            " ③ 20 日边际身份 `buyer_20d` / `seller_20d`(inst / hotmoney / foreign / passive / margin_retail · `identity_net_yuan` 五路净额)"
            " ④ 被动盘 `passive_flow_yuan`(当日)/ `passive_flow_20d_yuan`(宽基 ETF 份额 Δ × 净值 × 篮子权重 · `not_in_broad_basket` = 不在五只宽基篮子里)"
            " ⑤ 弱手接盘度 `retail_absorb_score` 0~100(户数 Δ · 融资买入占比 · 人气名次 Δ · 热搜概念热度 四件归一 · `retail_absorb_parts.coverage` 几件有数)。"
            " 第二批列(0281 · 批 3 后半 · 2026-10-02):⑥ 量化参与度 `quant_participation` 0~100(上影线频率 · VWAP 回归半衰期 · 尾盘 15 分钟占比 · 分钟成交额变异系数 · 只在有 1 分钟 K 的票上有值 · 高 = 盘中噪声是量化的 ⇒ 盘中腿只作提醒)"
            " ⑦ 上方 / 下方筹码密度 `overhead_chip_pct_5` / `overhead_chip_pct_10` / `below_chip_pct_5`(现价 +5% / +10% / −5% 内筹码占比 % · C5 突破腿否决初值 ≤15% · 筹码分布只覆盖 ~320 只)"
            " ⑧ 回踩支撑方 `pullback_support` + `pullback_support_kind`(现价下方最近一档:chip_dense / ma5 / ma10 / ma20 / vwap_1sigma / margin_liq / strong_cost_hi〔真强手带上沿〕· 候选全缺 = NULL)· `margin_liq_price`(融资强平带 = 融资盘估算成本 × 0.65 · 非两融标的 NULL)"
            " ⑨ 供给日历 `supply_calendar_30d_pct`(未来 30 日解禁 ÷ 有效流通 · 减持预披露无源 = `parts.holder_sell_plan: data_gap`)"
            " ⑩ 签名 `distribute_sig` / `accumulate_sig` ∈ true / false / unknown(派发:高于真强手成本 >1 板幅〔没有真来源这条不可算〕∧ 卖方 = 强手 ∧ 弱手接盘高 ∧ 超大单净卖 ∧ 价涨;建仓:买方 = 机构 ∧ 户数降 ∧ 价横盘或缩量回踩 ∧ 筹码峰收敛下移 ∧ 调研升;可算 <3 条 = unknown 不是「否」· 逐条值在 `sig_basis` · 派发签名只作本票卖出 / 拥挤读数〔并排印 · 不改机械段位 · 可作推翻依据之一 · DEC-314 A-2〕,段写 distribute 只认本线线状态 · DEC-312)。"
            " 批 6 E2 列(0283 · DEC-263 · 2026-10-03):⑫ 卖方覆盖阶段 `sellside_stage` ∈ undiscovered / just_discovered / consensus / over_consensus"
            "(90 日券商家数 `sellside_cov_90d` × 30 日增速 `sellside_cov_30d_delta` × 首发层级 `sellside_first_tier` · 研报是叙事温度计不是早期信号 · 过度共识 = 拥挤读数 · 只印、可作推翻依据 · 不减仓不减档 · DEC-287 E-3)· "
            "覆盖停更率 `sellside_stale_ratio`(180 日覆盖券商里 >60 日无新报告占比 · ≥0.5 = 卖方弃守 · kill 预核 scope sellside_abandon)· "
            "⑬ 机构关注度 `inst_attention_stage` ∈ none / light / warm / heavy(90 日调研机构数 `survey_orgs_90d` · `survey_type_mix` 含 fund_share 基金保险占比与 rising · 博弈四问 Q3 读数)· "
            "`block_inst_takeover_20d_yuan` 大宗机构接盘 20 日 Σ(建仓签名第六条)。"
            " 参数:`codes`(6 位码列表 · 空 = 当日全宇宙)· `trade_date`(ISO · 空 = 最新一天)· `response_format`('concise' 默认:只回 code / basis / 换手 / 现价 vs 强手 / 买卖方 / 弱手分 / 量化 / 压5 / 支撑 · 谁的 / 两签名;"
            "'detailed' 全列含 jsonb 明细)· `limit`(默认 100 · 最大 400)· `offset`。"
            " 🔴 读法:段位依据用 ③ 的日级身份列(F2 · 五主体 `chip_persona` 降为背景标签);① 的换手要带 basis 念;② 的两个 `px_vs` 是「在谁的成本之上」不是估值,强手与筹码均价别混着念;"
            "尺度字母见 `scale`(① ③ ④ ⑤ = d · ② = w)。超预算按行截断并附说明(DEC-252)。"
        ),
    )
    def query_game_state_tool(
        codes: OptCodeList = None,
        trade_date: str | None = None,
        response_format: str = "concise",
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        from datetime import date as _date

        from src.db.game_state import query_stock_states
        from src.mcp_shared.output_budget import fit_rows

        td = _date.fromisoformat(trade_date) if trade_date else None
        try:
            rows = query_stock_states(
                trade_date=td, codes=codes, limit=max(1, min(int(limit), 400)), offset=offset
            )
        except Exception as e:  # noqa: BLE001
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_game_state",
                root_cause=f"PG query failed: {e}",
            ) from e
        if response_format != "detailed":
            keep = (
                "trade_date",
                "code",
                "universe_src",
                "eff_turnover_pct",
                "eff_float_basis",
                "px_vs_strong_cost_pct",
                "strong_cost_mid",
                "px_vs_chip_cost_pct",
                "chip_cost_mid",
                "buyer_20d",
                "seller_20d",
                "passive_flow_yuan",
                "passive_flow_basis",
                "retail_absorb_score",
                # 第二批列(0281)· concise 只回最该上桌的几格,明细走 detailed
                "quant_participation",
                "overhead_chip_pct_5",
                "pullback_support",
                "pullback_support_kind",
                "distribute_sig",
                "accumulate_sig",
            )
            rows = [{k: r.get(k) for k in keep} for r in rows]
        return fit_rows(rows, hint="query_game_state · 行按预算截断,缩小 codes 或翻 offset")

    @server.tool(
        name="query_market_game_state",
        description=(
            "**市场级资金主导方日读数**(PG `market_game_state_daily` · 每晚 19:54 · DEC-261 D1)七格 ⇒ 标签(只作读数):"
            " `eff_turnover_pct` / `eff_turnover_pctile_60d`(全市场有效换手及 60 日分位)· `margin_delta5_pct`(两融 5 日 Δ ÷ 自由流通市值)· "
            "`lhb_hot_minus_inst_ratio`((游资席 − 机构专用)净买 ÷ 涨停池成交)· `block_inst_take_ratio`(大宗机构接盘占比)· "
            "`passive_broad_yuan` / `passive_sector_yuan`(宽基 / 行业 ETF 份额 Δ × 净值)· `top1_cluster_concentration`(涨停池 top1 簇家数占比)· "
            "`nt_flow_yuan` / `nt_return`(国家队七只旗舰 ETF 净申购 · 大跌日 ≥50 亿连 2 日 = 回归)· `im_/ic_basis_annualized_pct`(年化基差)⇒ "
            "`regime_label` ∈ 机构主导 / 游资接力 / 存量博弈 / 增量普涨 / **数据缺**(前提格缺 ⇒ 不走缺省「存量博弈」· DEC-321 · 缺哪格见 `label_basis.missing_cells`)(规则与阈值在 `label_basis` 并排印 · 常量登记 `constant_registry` `game_state.*`)⇒ "
            " 参数:`days`(默认 10 · 最大 120 · 最新在前)。🔴 标签只是读数,**不定段、不当闸、不调仓位**(DEC-253 P1 · DEC-283 R8);"
            "`as_of` 里各源日期不等于 trade_date 时(两融晚一天 · ETF 份额晚一天)如实念。"
        ),
    )
    def query_market_game_state_tool(days: int = 10) -> list[dict[str, Any]]:
        from src.db.game_state import query_market_states

        try:
            return query_market_states(days=max(1, min(int(days), 120)))
        except Exception as e:  # noqa: BLE001
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_market_game_state",
                root_cause=f"PG query failed: {e}",
            ) from e

    _form_base_rate_cache: dict[tuple[Any, ...], dict[str, Any]] = {}

    @server.tool(
        name="query_form_base_rate",
        description=(
            "🔴 **标准基率工具**(DEC-309 · 2026-10-27用户拍板:**基率只认本工具 · 临时 SQL(adhoc_readonly_sql)算的同形态 / 入场腿 / 次日分布不作依据**)"
            "—— 「这种形态的票,历史上次日 / T+5 怎么走」。条件(全部可选 · 至少给一个):`board`('10cm' 主板 / '20cm' 创业板科创板)· "
            "`prev_boards`(D−1 连板数 · 0 = D−1 未涨停)· `pct_lo` / `pct_hi`(D 涨幅带 · %)· `sealed`(D 是否封板)· "
            "`close_pos_lo` / `close_pos_hi`(D 收盘在振幅里的位置 0~1 · 一字日〔最高 = 最低〕没有振幅、给了这两个条件就不计)· `form`(D 一致看多形态 lock / absorb / diverge / distribute / none)· "
            "`prev_limit_down`(D−1 是否跌停)· `gap_lo` / `gap_hi`(D 开盘相对 D−1 收盘 · %)· `prev2_boards_min`(D−2 连板数下限 · "
            "配 `prev_boards=0` + `dip_reclaim=true` = 龙头断板次日破断板日最低后收回)· `dip_reclaim`(D 最低破 D−1 最低且收盘 ≥ D−1 收盘)· "
            "`event`(D = 事件后首个交易日:earnings_reaction 财报反应日 / earnings_in_range · earnings_above_range · earnings_below_range "
            "归母净利对业绩预告区间 / forecast_up · forecast_down 业绩预告(预增 · 略增 · 扭亏 · 续盈 · 减亏 / 预减 · 略减 · 首亏 · 续亏 · 增亏)"
            "公告后 / regulatory_letter 收到交易所监管工作函 —— 预告 2026-06 起、公告标题 2026-08 起,样本短会亮 small_sample)。"
            " 口径:入场 = D 收盘(盘中买单以 D 收盘近似 · T+1 当天卖不了 ⇒ 第一个卖点 = 次日开盘)· 前复权 · 剔停牌 · 样本 2024-01 起。"
            " 返回:`next_open` / `next_high`(带「触 +3/+5/+7% 占比」)/ `next_low` / `next_close` / `t3` / `t5` 各一格 "
            "{n 行数 · **n_days 独立信号日** · n_eff 有效样本 · mean / median / win / p25 / p75 · **t = 按日聚类且扣持有期重叠的校正 t** · "
            "small_sample} + `lines`(终稿 / 指令引用时原样抄这几行,别只抄均值)+ `card_line`(盘中买入指令 `next_day_plan.base_rate` 原样抄这一行)。"
            " 🔴 读法:**独立单位是信号日不是行**(同一天 150 只票 = 1 个独立日);`small_sample=true`(有效样本 <10)⇒ 只报方向、不据它下结论;"
            "**基率只作背景**,买谁卖谁按这只票自己的资金意图读数定(DEC-308 ② · DEC-303)。一次约 15~60 秒(扫两年日线 · 条件越宽越久)· 同条件当日二次调用走缓存。"
        ),
    )
    def query_form_base_rate_tool(
        board: str | None = None,
        prev_boards: int | None = None,
        pct_lo: float | None = None,
        pct_hi: float | None = None,
        sealed: bool | None = None,
        close_pos_lo: float | None = None,
        close_pos_hi: float | None = None,
        form: str | None = None,
        prev_limit_down: bool | None = None,
        gap_lo: float | None = None,
        gap_hi: float | None = None,
        prev2_boards_min: int | None = None,
        dip_reclaim: bool | None = None,
        event: str | None = None,
    ) -> dict[str, Any]:
        from src.db.form_base_rate import FormCond, compact_line, form_base_rate

        cond = FormCond(
            board=board,
            prev_boards=prev_boards,
            pct_lo=pct_lo,
            pct_hi=pct_hi,
            sealed=sealed,
            close_pos_lo=close_pos_lo,
            close_pos_hi=close_pos_hi,
            form=form,
            prev_limit_down=prev_limit_down,
            gap_lo=gap_lo,
            gap_hi=gap_hi,
            prev2_boards_min=prev2_boards_min,
            dip_reclaim=dip_reclaim,
            event=event,
        )
        errs = cond.errors()
        if errs:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_form_base_rate",
                root_cause="条件不合法:" + ";".join(errs),
            )
        conn = _connect_pg()
        try:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute("SET LOCAL statement_timeout = '120s'")
                cur.execute("SELECT max(trade_date) FROM daily_quotes")
                latest = (cur.fetchone() or [None])[0]
            key = (tuple(sorted(vars(cond).items())), latest)
            hit = _form_base_rate_cache.get(key)
            if hit is None:
                hit = form_base_rate(conn, cond)
                hit["data_through"] = None if latest is None else latest.isoformat()
                hit["card_line"] = compact_line(hit)
                if len(_form_base_rate_cache) > 200:
                    _form_base_rate_cache.clear()
                _form_base_rate_cache[key] = hit
            conn.rollback()
            return hit
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_form_base_rate",
                root_cause=f"PG query failed: {e}",
            ) from e
        finally:
            conn.close()

    @server.tool(
        name="adhoc_readonly_sql",
        description=(
            "**临时复算 / 回测的只读 SQL 入口**(用户2026-10-12 · DEC-285 ⑩)—— 一次性统计(如「炸板且收 ≥+8% 的次日"
            "回踩分布」「某判据近 60 日命中率」)直接查 PG,**不要去读 `src/` 写脚本**(读 src 会把开发规则注入投资会话)。"
            " 🔴 **DEC-309(2026-10-27):同形态 / 入场腿 / 次日分布这类基率一律走 `query_form_base_rate`,本工具算出的基率不作买卖依据**"
            "(10-26 夜庭终稿 9 处现写基率:n 印行数、不按交易日聚类、不扣持有期重叠,小样本当了决定依据)。"
            " 参数:`sql`(**只许一条 SELECT / WITH 查询** · 不许分号拼多条 · 写 / 改 / 建 / 删一律拒)· `limit`(默认 200 · 最大 2000)。"
            " 执行:只读事务(`SET TRANSACTION READ ONLY`)+ 单句限时 30 秒;超过 limit 截断并在末尾附一行说明;"
            " 返回 list[dict](列名 → 值 · 日期转 ISO · Decimal 转 float)。"
            " 表 / 列名不确定 ⇒ 先查 `information_schema.columns`(`WHERE table_name = '…'`);日线 `daily_quotes`(trade_date · code · "
            "open / high / low / close / amount)· 涨停池 `limit_list_daily` · 决策 `decisions` 等以库为准。"
            " 📋 **同义列速查**(现查 information_schema @2026-10-29 · 猜错列名是本工具报错的大头):"
            "**股票代码** 绝大多数表 = `code`(6 位 · daily_quotes / daily_quotes_qfq / daily_basic_daily / stocks / holdings / candidate_pool /"
            " limit_list_daily / lhb_list / hot_money_detail / intraday_readings_5min / intraday_bars_daily / trigger_ledger / trade_plans /"
            " desk_directives / stock_line_ruling / chip_cost_tushare_daily / ifind_individual_capital_flow_daily / company_announcement /"
            " research_reports / tdx_stock_daily)· **例外** `decisions` 与 `actions` = `stock_code` · `hot_rank_daily` = `ts_code`"
            " · `ths_concept_daily` 的 `ts_code` 是**板块**代码(成分在 `ths_concept_member.code`)· 上述表都没有 `symbol` 列。"
            "**日期** 行情 / 池 / 读数类 = `trade_date` · `decisions` = `decision_date`(timestamptz)· `battle_plan_daily` = `plan_date` ·"
            " `company_announcement` = `ann_date` · `research_reports` = `publish_date` · `stocks` = `list_date`。"
            "**涨幅** `daily_quotes` / `daily_basic_daily` **没有涨幅列**(用 close 与前一日 close 算)· `limit_list_daily` = `pct_chg` ·"
            " `lhb_list` / `hot_rank_daily` / `intraday_readings_5min` / `tdx_stock_daily` / `ths_concept_daily` = `pct_change` ·"
            " `ifind_individual_capital_flow_daily` = `change_pct`。"
            "**名称** `stocks` / `holdings` / `candidate_pool` = `name` · `limit_list_daily` / `lhb_list` / `hot_money_detail` /"
            " `sw_industry_member` = `stock_name` · `company_announcement` = `sec_name` · `decisions` 无名称列(JOIN `stocks`)。"
            "**成交额** `daily_quotes.amount` 单位元 · `market_mainline_daily.amount_yi` 亿 · `tdx_stock_daily.amount_wan` 万。"
            " 🔴 结果只作读数进依据(标 `[PG:adhoc_readonly_sql]` + 口径一句),不是判据、不改任何东西;同一个统计要天天用 ⇒ 交 Code 会话做成正式读口。"
        ),
    )
    def adhoc_readonly_sql_tool(sql: str, limit: int = 200) -> list[dict[str, Any]]:
        from src.mcp_shared.output_budget import fit_rows

        ok, why, body = _adhoc_sql_guard(sql)
        if not ok:
            raise MCPServerError(
                component="mcp/query-intraday", operation="adhoc_readonly_sql", root_cause=why
            )
        lim = max(1, min(int(limit), 2000))
        conn = _connect_pg()
        try:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute("SET LOCAL statement_timeout = '30s'")
                cur.execute(body)  # 不传参 ⇒ psycopg 不解析 % 占位(铁律 38③)
                cols = [d.name for d in (cur.description or [])]
                got = cur.fetchmany(lim + 1)
            conn.rollback()
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="adhoc_readonly_sql",
                root_cause=f"PG query failed: {e}",
            ) from e
        finally:
            conn.close()
        rows: list[dict[str, Any]] = []
        for r in got[:lim]:
            d = _row_to_dict(r, cols)
            rows.append({k: (float(v) if isinstance(v, Decimal) else v) for k, v in d.items()})
        if len(got) > lim:
            rows.append(
                {"_truncated": True, "note": f"结果超过 limit={lim} 行已截断 · 收窄 WHERE 或用聚合"}
            )
        return fit_rows(rows, hint="adhoc_readonly_sql · 收窄 WHERE / 用聚合 / 减列")

    @server.tool(
        name="query_constant_registry",
        description=(
            "**魔法数字 / 判断常量登记面**(PG `constant_registry` · `constants_job` 每日体检写 status 与探针读数)"
            "—— 月度反偷懒审计 R1「阈值复审」与周会闸的校准读数的取数口(DEC-255 · `#774`)。"
            " 参数:`const_key_prefix`(如 'redflag_daily.' / 'chip_persona.')· `module_contains`(源码路径子串,"
            "如 'redflag_daily' / 'sector_state')· `kind`(threshold / judgment / … · 以表内值为准)· "
            "`status`(ok / saturated / … · 以表内值为准)· `compact`(默认 True:长说明列截 200 字)· `limit`(默认 100 · 最大 300)。"
            " 返回 list[dict]:const_key / module(源码位置)/ **current_value**(现值 · 源码为准的登记快照)/ kind / "
            "measures(它量的是什么)/ **status + status_detail**(体检结论:触顶 / 恒 0 / 恒 100% 三向判据 · judgment 类只摆读数)/ "
            "observed_json / probe_json(探针读数:命中率、n、capped 等)/ saturation_def / recheck_trigger(何时该复审)/ "
            "owner_ref(谁定的 · 依据)/ last_checked_at / updated_at / "
            "**last_changed_on · prev_value · change_trigger**(判据五件 ⑤ 变更日志 · DEC-259:上次改参日 / 改参前的值 / "
            "触发改参的读数;三列全空 = 2026-10-02 起没改过;`last_changed_on` 有值而 `change_trigger` 空 = 🔴 改参无变更日志)/ "
            "code_value(机器从源码渲染的真值 · 与 current_value 并排 · `k=v` 空格分隔)· ORDER BY module, const_key。"
            " 读一个判据时先看「现值 · 上次修改日」两格,再看读数 —— 修前后的读数要并排念,不许拿修后的数替修前的。"
            " 🔴 **只念读数,不裁、不改值**(DEC-226):要改阈值 ⇒ 在提案段写「建议新值 + 依据数字」交用户拍板。"
            " 🔴 恒 0 / 恒 100% 的探针先当它**坏了**,不当它健康(铁律 43.3)。"
            " 超 40K 字符返回预算按行截断并末尾附说明行(DEC-252)。"
        ),
    )
    def query_constant_registry_tool(
        const_key_prefix: str | None = None,
        module_contains: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        compact: bool = True,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        from src.mcp_shared.output_budget import fit_rows

        lim = max(1, min(int(limit), 300))
        cols = [
            "const_key",
            "module",
            "current_value",
            "kind",
            "measures",
            "status",
            "status_detail",
            "observed_json",
            "probe_json",
            "saturation_def",
            "recheck_trigger",
            "owner_ref",
            "last_checked_at",
            "updated_at",
            # DEC-259 · 判据五件 ⑤ 变更日志三列 + 机器真值渲染
            "last_changed_on",
            "prev_value",
            "change_trigger",
            "code_value",
        ]
        where: list[str] = ["TRUE"]
        params: dict[str, Any] = {"lim": lim}
        if const_key_prefix:
            where.append("starts_with(const_key, %(kp)s)")
            params["kp"] = const_key_prefix
        if module_contains:
            where.append("strpos(module, %(mc)s) > 0")
            params["mc"] = module_contains
        if kind:
            where.append("kind = %(kind)s")
            params["kind"] = kind
        if status:
            where.append("status = %(st)s")
            params["st"] = status
        sql = (
            f"SELECT {', '.join(cols)} FROM constant_registry "
            f"WHERE {' AND '.join(where)} ORDER BY module, const_key LIMIT %(lim)s"
        )
        conn = _connect_pg()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = [_row_to_dict(r, cols) for r in cur.fetchall()]
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_constant_registry",
                root_cause=f"PG query failed: {e}",
            ) from e
        finally:
            conn.close()
        if compact:
            for r in rows:
                for k in (
                    "status_detail",
                    "saturation_def",
                    "recheck_trigger",
                    "owner_ref",
                    "measures",
                    "change_trigger",
                ):
                    v = r.get(k)
                    if isinstance(v, str) and len(v) > 200:
                        r[k] = v[:200] + "…(compact · 传 compact=False 看全文)"
        return fit_rows(
            rows, hint="传 const_key_prefix / module_contains / kind / status 缩窄,或 compact=True"
        )

    @server.tool(
        name="query_daily_quotes",
        description=(
            "查询 PG daily_quotes 表 · 历史 K 线(iFinD 收盘单写 · DEC-230)。"
            " stock_code 6 位股票代码(必填 · 防全市场扫描)。"
            " 🔴🔴 **本表是个股表,里面没有指数**(ISSUE-0813C):5 个主要指数代码与真实个股**完全同码** ——"
            " `000001` 上证指数/**平安银行** · `000016` 上证50/***ST康佳A** · `000688` 科创50/**国城矿业** ·"
            " `000852` 中证1000/**石化机械** · `000905` 中证500/**厦门港务**。"
            " 传这些码**会返回那只股票**,字段长得一模一样、接口不报错,而数值差约 50 倍"
            "(科创50 真值 1736.99 点 vs 国城矿业 ~32 元)⇒ 拿它当指数算 `rel_ret5` 会**静默算错**。"
            " ✅ **要指数收盘序列走 `query_benchmark_quotes`**(PG `benchmark_quotes` · 000300 已有 634 天)。"
            " 本工具对这 5 个码会在**每一行**附 `_meta_warning`。"
            " start_date / end_date YYYY-MM-DD · None 默认最近 30 天。"
            " limit 默认 90 · 最大 365(1 年)。"
            " 返回 list[dict] · 含 code / trade_date / open / high / low / close / volume / amount /"
            " **pe_static(市盈率-动态 = 总市值 ÷ [最新已披露报告期净利 × 年化系数] · iFinD `ths_pe_mrq_stock` 时点指标 ·"
            " DEC-173 批2 口径定案 · **不是上年净利、不是真 trailing** · 高增长股跟 ttm 差 2-5x · 峰值季年化 = 假便宜)** ——"
            " 口径起点 = DEC-230 切换(切换前的历史已置空、不回补 ⇒ 更早的日子本列为空是设计态);"
            "**基础池断供的交易日 pe_static / pb / pe_ttm 三列当天不写**(空 = 当日没取到,不是无 PE · 基础池恢复后 06:30 按日重跑补上)/"
            " pb / ⛔ **`turnover_rate` 本表已停写,别用它**(`pending_work #400`):冗余副本列,全仓无写方"
            "(iFinD 收盘写方刻意不写 · DEC-230 §6.20),库里零星有值的日子是换源前旧写方残留,不成序列。"
            "🔴 **换手率没有缺位,它在 `query_daily_basic`**(`daily_basic_daily.turnover_rate` · "
            "2024-01 起 · 每交易日更新)⇒ **看到这里全空不要现算 "
            "成交额 ÷ 流通市值**,换个读口就有。/ **pe_ttm(trailing 12M 真 PE)** / **mcap_yi(总市值亿)** /"
            " **total_shares(总股本股)** · ORDER BY trade_date DESC。"
            " 写方 = 每交易日 15:30 `fetch_daily_quotes_eod`(`src/fetch/ifind_eod.py` · iFinD 全市场单写 · 行情池没有备用源 · DEC-230 D1)。"
            " ⚠️ DEC-117 钦定(2026-06-05)· mcap_yi/total_shares = 总市值/总股本(主口径 · mcap_yi = 总股本 × A 股收盘价 · 旧码腾讯 vals[44] 把流通误标成总的教训仍有效)。"
            " EOD 估值底座 / 估值分位走 **query_daily_basic**(daily_basic_daily · 与本表同一个 15:30 写方 · total_mv_yi 总 + circ_mv_yi 流通 + pe/pe_ttm/pb/ps 时间序列);"
            "本表 pb / pe_ttm / mcap_yi 的历史段不全(估值历史按 iFinD 回补时同步 · DEC-230 §6.8),估值序列一律走 query_daily_basic。"
            " ⚠️ DEC-080 钦定(2026-05-24)· **任何输出 stock_code 前必走 get_realtime_quote_extended verify mcap_yi(总市值) + pe_ttm**"
            " · 不允许凭 daily_quotes.pe_static 当 trailing PE 用 · 不允许凭训练数据 anchor mcap_yi · 见 reports/2026-05-24_storage_chain_ad_hoc_comprehensive.md 真核学习材料。"
        ),
    )
    def query_daily_quotes_tool(
        stock_code: Code,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 90,
    ) -> list[dict[str, Any]]:
        try:
            parsed_start = date_type.fromisoformat(start_date) if start_date else None
            parsed_end = date_type.fromisoformat(end_date) if end_date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_daily_quotes_input",
                root_cause=f"start_date / end_date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = DailyQuotesInput(
                stock_code=stock_code,
                start_date=parsed_start,
                end_date=parsed_end,
                limit=limit,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_daily_quotes_input",
                root_cause=f"DailyQuotesInput validation failed: {e}",
            ) from e

        rows = query_daily_quotes_pg(input_data)
        # 🔴 ISSUE-0813C 静默污染:指数代码与个股同码,返回的是个股而接口不报错。
        #   警示必须挂在**每一行**上 —— 真实误读路径是「拿到 rows 就开始算 ret5」,
        #   那一刻 description 早已不在上下文里(同 query_share_pledge 的 _meta_warning)。
        _idx = _INDEX_CODE_COLLISIONS.get(str(stock_code))
        if _idx and rows:
            for r in rows:
                r["_meta_warning"] = (
                    f"⚠️ {stock_code} 同时是指数「{_idx[0]}」的代码,但**本表返回的是个股「{_idx[1]}」**"
                    f"(daily_quotes 是个股表,没有指数)。两者数值差约 50 倍且字段同形 —— "
                    f"要指数收盘序列走 query_benchmark_quotes(ISSUE-0813C)。"
                )
        return rows

    @server.tool(
        name="query_benchmark_quotes",
        description=(
            "查询 PG benchmark_quotes · **指数/基准日线收盘序列**(ISSUE-0813C 缺失读口 · 2026-08-16 补)。 🔴 "
            "**要指数就用这个,不要用 query_daily_quotes** —— 那张是个股表,5 个主要指数代码与真实个股同码(000001/000016/000688/00085"
            "2/000905),传进去会静默返回那只股票,数值差约 50 倍且接口不报错。 code 指数代码(必填 · 6 位无后缀,如 000300 沪深300 / 399006 "
            "创业板指 / 932000 中证2000)。 days 回看交易日数 · 默认 60 · 最大 400。 返回 list[dict] 含 "
            "code/name/trade_date/open/high/low/close/volume/amount · ORDER BY trade_date DESC。 "
            "用途:`rel_ret5 = 本票 ret5 − 基准 ret5` 类相对强弱 · alpha 归因基准。 ⚠️ 覆盖真核 @2026-08-16:000300 有 634 "
            "天(2024-01 起);000001/000852/000905/399006 各 60 天(2026-05-22 起);932000 有 747 天。**取不到的日期返空 "
            "list,不做任何代理替换** —— ISSUE-0813C 当时的绕法是拿 PB 序列比值当价格代理,那是脏读,不该固化成接口行为。"
        ),
    )
    def query_benchmark_quotes_tool(code: Code, days: int = 60) -> list[dict[str, Any]]:
        code = str(code or "").strip()
        if not code or not code.isdigit() or len(code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_benchmark_quotes",
                root_cause=f"code 必须是 6 位数字指数代码(无后缀)· 收到 {code!r}",
            )
        n = max(1, min(int(days or 60), 400))
        sql = (
            "SELECT code, name, trade_date, open, high, low, close, volume, amount "
            "FROM benchmark_quotes WHERE code = %(code)s "
            "ORDER BY trade_date DESC LIMIT %(n)s"
        )
        cols = [
            "code",
            "name",
            "trade_date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
        ]
        rows = _generic_query(sql, {"code": code, "n": n}, cols)
        if not rows:
            # 🔴 空结果必须**说清是哪一种空**:没这个基准 vs 有但窗口没覆盖。
            #   ISSUE-0813C 的四条路里有三条都是「返空」,而空本身答不出该换路还是该换窗。
            logger.warning(
                f"query_benchmark_quotes · code={code} 无数据 · "
                "benchmark_quotes 现有覆盖见工具 description(取不到不做代理替换)"
            )
        return rows

    @server.tool(
        name="query_alpha158_factors",
        description=(
            "查询某股 Alpha158 子集量价因子(30 个 · DEC-098 P6 · 微软 Qlib 公式纯 pandas 移植 · 不装 Qlib)。 用途:候选粗筛 "
            "**预筛信号**(周末扫底 / 研判场)+ quant-regime-comprehensive 细化输入 · **informational 降级 · 不自动 "
            "veto/排序 · 人审保留**(契合 QLIB_EVALUATION §7.3 条件性 GO)。 stock_code 6 位(必填)· as_of_date "
            "YYYY-MM-DD(point-in-time · 只用 ≤ 此日历史现算 · 规避 look-ahead · None=最新)。 读 daily_quotes 最近 90 "
            "交易日 OHLCV 现算 · 返 dict{stock_code/as_of_date(末行真日期)"
            "/n_rows/factors{30因子}/insufficient_history(<61行=部分None)/caveat}。 ⚠️ alpha decay "
            "caveat:大路货通用技术因子(策略拥挤衰减)· 作描述特征 + 交叉验证 · 不当独立 alpha。 因子族:ROC/MA/STD/RSQR/RESI/CORR/BETA "
            "× [20/30/60] + MAX/MIN/RSV/WVMA/VSTD/CNTD/CORD/QTLU/QTLD(60窗)。 语义(防误读)"
            ":ROC<1=期间价升(Qlib反直觉) · MA<1=现价在均线上 · BETA>0=上行 · RSQR→1=趋势线性 · CORR>0=量价齐。"
        ),
    )
    def query_alpha158_factors_tool(
        stock_code: Code,
        as_of_date: str | None = None,
    ) -> dict[str, Any]:
        try:
            parsed_as_of = date_type.fromisoformat(as_of_date) if as_of_date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_alpha158_input",
                root_cause=f"as_of_date parse failed (need YYYY-MM-DD): {e}",
            ) from e
        try:
            input_data = Alpha158Input(stock_code=stock_code, as_of_date=parsed_as_of)
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_alpha158_input",
                root_cause=f"Alpha158Input validation failed: {e}",
            ) from e
        return query_alpha158_factors_pg(input_data)

    # ────────────────────────────────────────────────────────────
    # DEC-069 L3/L4 · 4 个新 query tool(2026-05-17 · 财报 / 股东 / 北向 / 期货 daily)
    # ────────────────────────────────────────────────────────────

    @server.tool(
        name="query_financial_statements",
        description=(
            "查询 PG financial_statements 表 · 季度财报历史(DEC-069 L3a + DEC-117 tushare 刷新)。返回含 goodwill(商誉 · 万元 · 写方未灌则 null)与派生 goodwill_to_equity_pct(商誉/净资产 %)。 stock_code 6 "
            "位股票代码(必填)。n_quarters 返最近 N 季度(默认 4 · 最大 20)。 数据源:比率字段(gross_margin_pct 毛利率 / roe_pct "
            "加权ROE / debt_to_asset_ratio_pct 资产负债率 / eps / bvps / 同比)由 tushare fina_indicator_vip "
            "EOD 自动刷新(替手动 backfill 常新 · 补 akshare 业绩快报缺的资产负债率)· 绝对值(revenue 营业总收入 / net_profit 归母 / "
            "total_assets / shareholders_equity 归母 / ocf 经营现金流)由 tushare 三表 income/balancesheet/ "
            "cashflow_vip 偏序补(DEC-117 Tier3 · 官方财报 · ⚠️ ocf 唯一来源 akshare 0%)。 "
            "company-fundamentals-comprehensive / earnings-comprehensive / "
            "valuation-comprehensive(FCF/DCF 读 ocf / capex / fcf)+ industry_chain_research 卡点定价权 / 持仓法庭 必读源。 返回 "
            "list[dict] · 含 code/report_period(2025Q1)/announcement_date/ revenue(万元)"
            "/revenue_yoy_pct/net_profit(归母·万元)/net_profit_yoy_pct/ deducted_net_profit(⭐DEC-120 "
            "扣非净利润·万元·扣非<<归母=主业靠政府补助/投资收益撑·财报口径战)/ gross_margin_pct/roe_pct/eps/bvps/ocf(经营现金流万元)"
            "/total_assets(万元)/ shareholders_equity(归母万元)/debt_to_asset_ratio_pct · ORDER BY "
            "report_period DESC。 资本开支与自由现金流(台账 #1127 · 迁移 0337):capex = 购建固定资产、无形资产和其他长期资产"
            "支付的现金(tushare cashflow_vip.c_pay_acq_const_fiolta · 万元)· fcf = ocf − capex(直接法 · 万元 · 读口现算)· "
            "🔴 两列与 ocf 同一张现金流量表同一行 = **报告期年初至今累计,不是单季**(Q2 = 上半年 · Q4 = 全年 · 要单季自己用相邻两期相减"
            "且只在同一年内减);capex 为空(源缺 / 未回填 / 写方未灌)⇒ fcf 为空(不把缺当 0);库还没迁 0337 时两列返 null 并带 capex_note。"
        ),
    )
    def query_financial_statements_tool(
        stock_code: Code,
        n_quarters: int = 4,
    ) -> list[dict[str, Any]]:
        try:
            input_data = FinancialStatementsInput(
                stock_code=stock_code,
                n_quarters=n_quarters,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_financial_statements_input",
                root_cause=f"FinancialStatementsInput validation failed: {e}",
            ) from e

        return query_financial_statements_pg(input_data)

    @server.tool(
        name="query_shareholders_history",
        description=(
            "查询 PG shareholders_history 表 · 股东户数 / 集中度历史(DEC-069 L3b)。 stock_code 6 位股票代码(必填)。 "
            "n_quarters 返最近 N 季度(默认 4 · 最大 20)。 数据源 akshare stock_zh_a_gdhs · 5 季度 26578 行 · "
            "company-fundamentals-comprehensive / quant-regime-comprehensive D8.2。 返回 list[dict] · 含 "
            "code/snapshot_date/shareholders_count(户数)/ avg_holdings(户均持股数)"
            "/avg_holdings_value(户均持股市值元)/ top10_concentration_pct / top10_circulation_pct / "
            "institution_holding_pct(部分 null) ·  ORDER BY snapshot_date DESC。"
        ),
    )
    def query_shareholders_history_tool(
        stock_code: Code,
        n_quarters: int = 4,
    ) -> list[dict[str, Any]]:
        try:
            input_data = ShareholdersHistoryInput(
                stock_code=stock_code,
                n_quarters=n_quarters,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_shareholders_history_input",
                root_cause=f"ShareholdersHistoryInput validation failed: {e}",
            ) from e

        return query_shareholders_history_pg(input_data)

    # ⚠️ DEC-113 批6 U2.1(2026-06-04)· query_northbound_flow_total 工具已彻底删(北向全删干净)
    # LLM 现无任何北向数据入口(治"干扰判断")· 南向 query_southbound_flow 保留(活)· 详 DEC-113 §U2.1

    @server.tool(
        name="query_futures_daily",
        description=(
            "查询 PG futures_daily_archive 表 · 期货主力合约 daily K(DEC-069 L4a)。 symbol "
            "期货主力连续合约代码(LH0/c0/m0/cu0/i0/au0/ag0/CF0/SR0/AP0/ IF0/IC0/IH0/IM0/TS0/TF0/T0/TL0 等 37 品种)"
            "。 start_date / end_date YYYY-MM-DD · None 默认 90 天。 limit 默认 90 · 最大 400。 数据源 akshare "
            "futures_zh_daily_sina · 37 品种 · 2025-01 起 · EOD 17:10 增量(2026-06-11 起 · 此前 "
            "2026-05-16~06-10 为 backfill-only 冻结期 · 该窗口数据已随首跑回补)。 commodity-futures-comprehensive(商品 "
            "11d D6 技术面)/commodity-futures-comprehensive(LH 生猪历史)/ "
            "commodity-futures-comprehensive(基差对比)/commodity-futures-comprehensive(持仓榜结合)D8.2 必读。 返回 "
            "list[dict] · 含 symbol/trade_date/open/high/low/close/settle/ "
            "volume/open_interest/change_pct/exchange · ORDER BY trade_date DESC。"
        ),
    )
    def query_futures_daily_tool(
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 90,
    ) -> list[dict[str, Any]]:
        try:
            parsed_start = date_type.fromisoformat(start_date) if start_date else None
            parsed_end = date_type.fromisoformat(end_date) if end_date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_futures_daily_input",
                root_cause=f"start_date / end_date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = FuturesDailyInput(
                symbol=symbol,
                start_date=parsed_start,
                end_date=parsed_end,
                limit=limit,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_futures_daily_input",
                root_cause=f"FuturesDailyInput validation failed: {e}",
            ) from e

        return query_futures_daily_pg(input_data)

    # ────────────────────────────────────────────────────────────
    # DEC-070 · 3 个新 query tool(2026-05-18 · 同花顺源行业 / 概念 / 行业指数)
    # ────────────────────────────────────────────────────────────

    @server.tool(
        name="query_industry_flow",
        description=(
            "查询同花顺行业资金流(二级 881 / 三级 884 行业)。 🔴 2026-10-18:排行(不传 sector_name)去掉与同名二级行业逐位相同的三级「Ⅲ」孪生行(二级只有一个三级子行业时两行数字一样 · 10-16 有 27 对 · 原来一对占两个名额)· 累加行窗内成分数首尾差一倍以上带 `constituent_break`。 "
            "数据 = iFinD 成分股资金流求和(DEC-230 D2 · 每交易日 19:30 写终值 · 主力 = 超大+大 · 单位亿元;`inflow_yi` / `outflow_yi` 在 iFinD 口径下为 null)· `avg_change_pct` = iFinD 板块指数当日涨跌幅。表内 2026-05-06 起**全部**是同一口径(09-17 切换夜整段按 iFinD 成分求和重算 · 09-17 以前写的**旧报告**里的数字是同花顺数据中心口径,如半导体 09-16 旧报告 207 亿 vs 本表 135.9 亿,不可混比;表内跨 09-17 的窗**不是**混口径)。🔴 DEC-252:iFinD 基础池断供日个股资金流缺行 ⇒ 当日板块行 = 东财口径个股资金流按同一份成员求和兜底(行上 `source_vendor='dc_sum'` · 单日返回 `data_source` 与 `caliber_note` 标出 · 累加 / z 返回 `mixed_caliber=true` + `dc_fill_days` + `series_source='ifind+dc_sum'`)· 对账 Pearson 0.96~0.996、|净额|≥5 亿同号 96%~100%、量级中位比 0.94~1.18 ⇒ 方向与排序照读,贴阈值的结算等 iFinD 回补(次周一起 21:10 drip 覆盖回 ifind)。 sector_name 行业名(可选 · None 默认按主力净额 top N)。 period 'realtime'(默认 · 单日截面)/'3d'/'5d'/'10d'(= 近 N 个交易日逐日累加)。 "
            "days_back 2-20(显式累加窗口 · 优先于 period)。snapshot_date YYYY-MM-DD(可选 · 累加模式=窗口锚点)。 limit 默认 20。 "
            "单日返回:snapshot_date/sector_name/period/inflow_yi/outflow_yi/main_net_inflow_yi/company_count/avg_change_pct/leader_stock/source_vendor/data_source。 "
            "累加返回:sector_name/period('Nd')/main_net_inflow_yi(窗内 SUM)/window_start/window_end/window_days/actual_days/"
            "partial_window(窗内行数<N 时 true · 不报错)/series_source('ifind' 或 'ifind+dc_sum')/mixed_caliber/dc_fill_days/avg_change_pct_compound(窗内逐日涨跌幅复合 · **空值日跳过**,"
            "参与天数印在 change_pct_days;它 < actual_days = 复合值缺日,读时标出来 · `#699`/`#700` 2026-09-18 前空值日会把它塌成 −99.99%)/change_pct_days/company_count_start/end/leader_stock(窗末日)。 "
            "🔴 **累加 rank 模式(不传 sector_name)只排窗尾还在写的行业**(`#775`):某名窗内最后一行早于表内窗内最新日 ⇒ 不进榜 —— "
            "DEC-230 换源夜(2026-09-17)退出目录的「…(A股)」「…指数」两族旧名停写后旧行仍在表里,不滤就与现行行业并排排名;"
            "传 sector_name 的单名模式照返,并带 last_snapshot_date / table_last_snapshot_date / stale_series(true 时附 stale_note · 累加值只含停写前的行);"
            "停写旧名查空(窗落在停写之后 / 最新单日)⇒ 诊断行 `result_kind='series_stopped'` + 两个日期,不是名字写错。 ⭐ "
            "order_by 'net'(默认)/'change'(窗内复合涨幅倒序 · 全表排不先按净额截 · 周会漏机会对账宇宙用 · 2026-10-07)/'zscore'(按「相对自身近 60 交易日滚动同宽窗的 z」倒序 · 仅累加 rank 模式[period='Nd'/days_back 且不传 sector_name]生效 · "
            "返回加 z_score/z_mu/z_sd/z_n_hist/z_baseline_days · 重叠窗 ⇒ 排序刻度非显著性检验;写方落后日历时窗尾回退到表内最新日,行带 window_end_source='table_latest' + stale_trading_days,不再返空)。"
            " 🔴 双榜纪律:z 管发现(小体量行业的异常增量)· net 管承载力(容不容得下仓位)· 主线判定两榜都看。 theme-comprehensive D8.2 "
            "行业资金动向 + industry_chain 主线/轮动判定必读。"
        ),
    )
    def query_industry_flow_tool(
        sector_name: str | None = None,
        period: str = "realtime",
        snapshot_date: str | None = None,
        limit: int = 20,
        days_back: int | None = None,
        order_by: str = "net",
    ) -> list[dict[str, Any]]:
        try:
            parsed_date = date_type.fromisoformat(snapshot_date) if snapshot_date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_industry_flow_input",
                root_cause=f"snapshot_date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = IndustryFlowInput(
                sector_name=sector_name,
                period=period,
                snapshot_date=parsed_date,
                limit=limit,
                days_back=days_back,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_industry_flow_input",
                root_cause=f"IndustryFlowInput validation failed: {e}",
            ) from e

        # DEC-166 P0-2 · 多周期 / days_back → 逐日累加(窗口守卫)
        n_days = _effective_flow_days(input_data.period, input_data.days_back)
        if n_days is not None:
            # `#775` · 与概念档同样包诊断:停写旧名 5 日窗查空 ⇒ 返 series_stopped 诊断行,不再是裸 []
            return _with_sector_name_diag(
                query_flow_accumulated(
                    "industry",
                    input_data.sector_name,
                    n_days,
                    input_data.snapshot_date,
                    input_data.limit,
                    order_by=order_by,
                ),
                input_data.sector_name,
                self_taxonomy="industry",
            )
        sql, params, columns = _build_industry_flow_query(input_data)
        rows = _query_pg_raw(sql, params, columns)
        for r in rows:
            _mark_single_day_vendor(r)
        if (
            not input_data.sector_name
        ):  # 2026-10-18 周会 #963 ①:排行去掉二级 / 三级孪生行(单日档同口径)
            rows = dedupe_level3_twins(rows, "sector_name")
        return _with_sector_name_diag(rows, input_data.sector_name, self_taxonomy="industry")

    @server.tool(
        name="query_concept_flow",
        description=(
            "查询同花顺概念板块资金流(现行概念 · 885 / 886)。 "
            "⚠️ **行业名不是概念名**(如「风电零部件」「军工电子」是行业 · 2026-10-04 演练子代理拿它查本工具落空):"
            "行业资金流走 `query_industry_flow`,同花顺主题 / 行业指数(如 885633.TI)走 `query_theme_index`。 "
            "数据 = iFinD 成分股资金流求和(DEC-230 D2 · 每交易日 19:30 写终值 · 主力 = 超大+大 · 单位亿元;`inflow_yi` / `outflow_yi` 在 iFinD 口径下为 null)· `avg_change_pct` = iFinD 板块指数当日涨跌幅。表内 2026-05-06 起**全部**是同一口径(09-17 切换夜整段按 iFinD 成分求和重算 · 09-17 以前写的**旧报告**里的数字是同花顺数据中心口径,如半导体 09-16 旧报告 207 亿 vs 本表 135.9 亿,不可混比;表内跨 09-17 的窗**不是**混口径)。🔴 DEC-252:iFinD 基础池断供日个股资金流缺行 ⇒ 当日板块行 = 东财口径个股资金流按同一份成员求和兜底(行上 `source_vendor='dc_sum'` · 单日返回 `data_source` 与 `caliber_note` 标出 · 累加 / z 返回 `mixed_caliber=true` + `dc_fill_days` + `series_source='ifind+dc_sum'`)· 对账 Pearson 0.96~0.996、|净额|≥5 亿同号 96%~100%、量级中位比 0.94~1.18 ⇒ 方向与排序照读,贴阈值的结算等 iFinD 回补(次周一起 21:10 drip 覆盖回 ifind)。 concept_name 概念名(可选 · None 默认按净额 top N)。 period 'realtime'(默认 · 单日截面)/'3d'/'5d'/'10d'(= 近 N 个交易日逐日累加)。 "
            "days_back 2-20(显式累加窗口 · 优先于 period)。snapshot_date YYYY-MM-DD(可选 · 累加模式=窗口锚点)。 limit 默认 30。 "
            "单日返回:snapshot_date/concept_name/period/inflow_yi/outflow_yi/main_net_inflow_yi/company_count/avg_change_pct/leader_stock/leader_change_pct/"
            "**concept_code**(同花顺概念代码如 886044.TI · **`record_active_direction` 的 `parallel_sectors.concept_code` 直接填它** · "
            "与资金流同一份 iFinD 目录)。 ⚠️ 累加模式**不返 concept_code**(需要代码就用单日档取)。 "
            "🔴 2026-10-18:累加行窗内成分数首尾差一倍以上带 `constituent_break=true` + `constituent_break_note`(成分断点 · 跨断点求和不可比 · 证金持股 242→33 实例)。 "
            "🔴 2026-10-26:累加 rank 模式里几行的窗末领涨是同一只票 ⇒ 这几行带 `leader_shared_n` + `leader_shared_note`(一票撑多概念 · 数几条线在进钱时按一条算 · 只看窗末领涨)。 "
            "累加返回:concept_name/period('Nd')/main_net_inflow_yi(窗内 SUM)/window_start/window_end/window_days/actual_days/partial_window/"
            "series_source('ifind' 或 'ifind+dc_sum')/mixed_caliber/dc_fill_days/avg_change_pct_compound(空值日跳过 · 参与天数 change_pct_days < actual_days = 缺日 · `#700`)/change_pct_days/company_count_start/end/leader_stock+leader_change_pct(窗末日)。 "
            "🔴 **累加 rank 模式(不传 concept_name)只排窗尾还在写的概念**(`#775`):某名窗内最后一行早于表内窗内最新日 ⇒ 不进榜"
            "(退出目录的旧概念名停写后旧行仍在表里);单名模式照返,并带 last_snapshot_date / table_last_snapshot_date / stale_series(true 时附 stale_note);"
            "停写旧名查空 ⇒ 诊断行 `result_kind='series_stopped'` + 两个日期。 ⭐ "
            "order_by 'net'(默认)/'change'(窗内复合涨幅倒序 · 全表排 · 周会漏机会对账宇宙用 · 2026-10-07)/'zscore'(相对自身常态的异常度排序 · 治绝对值榜结构性排除 · 仅累加 rank 模式生效 · 返回加 z_score/z_mu/z_sd/z_n_hist · "
            "双榜纪律:z 管发现 / net 管承载力,主线判定两榜都看)。 比行业更细粒度题材资金 · theme-comprehensive D8.2 题材轮动 + 题材叙事 + endgame / "
            "lhb 拥挤度核心。 🔴 **空结果 + 诊断行 `name_not_found_anywhere` 只说明同花顺 / 申万分类表里没有这个名字,≠ 市场上没有这类公司**(#596):要答「有没有上市载体」走 `resolve_security(name)`。"
        ),
    )
    def query_concept_flow_tool(
        concept_name: str | None = None,
        period: str = "realtime",
        snapshot_date: str | None = None,
        limit: int = 30,
        days_back: int | None = None,
        order_by: str = "net",
    ) -> list[dict[str, Any]]:
        try:
            parsed_date = date_type.fromisoformat(snapshot_date) if snapshot_date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_concept_flow_input",
                root_cause=f"snapshot_date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = ConceptFlowInput(
                concept_name=concept_name,
                period=period,
                snapshot_date=parsed_date,
                limit=limit,
                days_back=days_back,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_concept_flow_input",
                root_cause=f"ConceptFlowInput validation failed: {e}",
            ) from e

        # DEC-166 P0-2 · 多周期 / days_back → 逐日累加(窗口守卫)
        n_days = _effective_flow_days(input_data.period, input_data.days_back)
        if n_days is not None:
            return _with_sector_name_diag(
                query_flow_accumulated(
                    "concept",
                    input_data.concept_name,
                    n_days,
                    input_data.snapshot_date,
                    input_data.limit,
                    order_by=order_by,
                ),
                input_data.concept_name,
                self_taxonomy="concept",
            )
        sql, params, columns = _build_concept_flow_query(input_data)
        rows = _query_pg_raw(sql, params, columns)
        for r in rows:
            _mark_single_day_vendor(r)
        return _with_sector_name_diag(rows, input_data.concept_name, self_taxonomy="concept")

    # ────────────────────────────────────────────────────────────
    # DEC-252(2026-09-27)· 研究类读口三件:轮动雷达(无方向锚)· 第 6 批新维度 · 通达信板块横截面
    # 为什么:ICR 09-27 按规程只靠 MCP 取数,而这三类在库里没有读口(`#764` / `#766`)· 实现在 src/db/research_dimensions.py
    # ────────────────────────────────────────────────────────────

    @server.tool(
        name="query_sector_radar",
        description=(
            "DEC-252 · 轮动雷达 `sector_state_daily` 的**无方向锚**读口(ICR Phase 0a 无锚扫的主读源 · 此前只能从证据包「方向信号页」读,"
            "而那一页按 active 方向组织、0a 去锚定纪律禁读 ⇒ `#764`)。返回 ≤ trade_date 最近一份 **eod** 行(不传 = 今天;周日 / 长假自动落到最近交易日)。"
            " 参数:sector_type 'industry' / 'concept' / None(两类都返)· states 子集 ['ignite','inflow','narrowing','quiet','outflow'](DEC-301 A4:点火 / 流入 = 20 日净额 > 0 ∧ 当日横截面分位 ≥0.8 · narrowing = z 改善但仍净流出) · flipped_only · "
            "names(板块名精确列表)· order_by 'z_pctile'(默认 · 当日横截面 z 分位 = 最便宜的 beta 中性化)/ 'win20_net'(20 日净额倒序 = 承载力)/ "
            "'win20_net_asc' / 'streak' · limit 默认 60 · 最大 800。 每行:trade_date / sector_type / sector_name / state / streak_days / flipped / "
            "prev_state / z / z_pctile_today / win20_net_yi(亿元)/ flow_scale_tier(micro / small / mid / large)/ limit_up_count(行业)/ "
            "ladder_days(概念)/ breadth / flow_vendor('ifind' 或 'dc_sum' = 当日板块行是东财口径成分求和 · iFinD 当日缺行兜底 · DEC-252)。"
            " 🔴 **三条语义(读前必记)**:① 五态名与资金方向一致(DEC-301 A4 · 2026-10-22 起):`ignite` / `inflow` = 20 日净额 > 0 ∧ "
            "当日横截面分位 ≥0.8(ignite 另有匹配涨停 ≥6 一路)· `narrowing` = z 比自身历史好但 20 日仍净流出(流出收窄 · 不是资金涌入)"
            "· 2026-10-21 及以前的行是旧四态口径(inflow 里约六成 20 日净流出);② flow_scale_tier = micro / small 的 z 打折看(盘子小 ⇒ 轻微变动推出高 z);"
            "③ 跨板块比强弱用 z_pctile_today 不用裸 z。 双榜:order_by='z_pctile' 管发现 · 'win20_net' 管承载力。"
        ),
    )
    def query_sector_radar_tool(
        sector_type: str | None = None,
        trade_date: str | None = None,
        states: list[str] | None = None,
        flipped_only: bool = False,
        names: list[str] | None = None,
        order_by: Literal["z_pctile", "win20_net", "win20_net_asc", "streak"] = "z_pctile",
        limit: int = 60,
    ) -> list[dict[str, Any]]:
        from src.db import research_dimensions as rd

        try:
            d = date_type.fromisoformat(trade_date) if trade_date else None
            return rd.query_sector_radar(
                trade_date=d,
                sector_type=sector_type,
                states=states,
                flipped_only=flipped_only,
                names=names,
                order_by=order_by,
                limit=limit,
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_sector_radar",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_sector_radar",
                root_cause=f"SELECT sector_state_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_stock_dimensions",
        description=(
            "DEC-252 · 个股**第 6 批新维度**一站式读口(此前只进证据包 / 红旗 advisory / 日报,研究类子代理结构上查不到 ⇒ `#766`)。"
            " stock_codes 6 位列表(必填 · ≤30)· dims 子集(None = 全部):"
            "`l2_flow` 沪深 L2 四档主动买卖**毛额**(元 · tushare moneyflow · 模型量 · 对倒比 = min(特大买, 特大卖) ÷ max · 派发读数 = 特大卖 > 买连续 N 日,只在本票自身序列内比 · 🔴 按单子大小分档的**净额**两侧严格镜像:小+中 净额 ≡ −(大+特大 净额)〔同一批成交的两面 · 2026-10-20 现查 XXXXXX / XXXXXX 10-16~19 四行全镜像〕⇒「中小单净卖」与「大单净买」是一句话说两遍,只算一条证据;要分量化还是散户读 `query_game_state` 的 `quant_participation`(盘中量化活跃度)与画像)/ "
            "`tdx` 通达信 外盘 / 内盘(手)· 强弱度 · 活跃度 · 攻击波(自身分位才有意义)/ "
            "`exchange_alert` 交易所异动 · 严重异动 · 重点监控在榜(W3 · 红旗 advisory 同源)/ "
            "`chip_ts` 筹码 5 / 15 / 50 / 85 / 95 分位 · 获利盘(tushare cyq_perf · 与 `query_chip_distribution` 同一张表 · 2026-11-06 换源后只此一套筹码)/ "
            "`tech` stk_factor_pro 技术因子(RSI24 / MTM / BRAR-AR = W7 追高读数三件〔DEC-289 P6 起只印、不进预裁排序、不减分 · 追高是默认先验,推翻走推翻协议〕+ KDJ / MACD / BIAS / ADX / MFI)/ "
            "`flow_dc` 东财口径个股主力资金流(元 · W2 独立量 · iFinD 基础池断供日的当日读数)/ "
            "`seasoned` 定增(按公告日回看 365 天 · 发行价锚)/ `hot_money_ts` tushare 游资明细(2023-01 起 · 与 iFinD 派系表独立)。"
            " ⚠️ `hot_money_ts` 明细行的金额是派系表口径:派系表一席一日一行、没有榜别列,单日榜与三日累计榜同在的日子那一行可能是三日累计额(台账 #1250)⇒ "
            "只作量级与「谁在买卖」的方向参考,不作净额读数;要某天的净额以 `query_lhb_inst_detail` 按榜别去重后的那一组(龙虎榜明细)为准。"
            " days_back 默认 10 · 最大 60(= 各表**表内最近 N 个交易日** · 锚各表最新数据日 · 周日调照样有周五 / 周四)。"
            " 返回 `{<code>: {<dim>: [行 · trade_date DESC]}, '_meta': {dims: {<dim>: {table, note, latest}}}}` · 每行带 source_vendor · "
            "空 list = 该票该维窗内无行(非故障 · 如无异动 / 无定增)。口径 / 单位单一真相 `config/data_dictionary.yaml`。"
            " 读的表:PG moneyflow_l2_daily · PG tdx_stock_daily · PG exchange_alert_daily · PG chip_cost_tushare_daily · "
            "PG tech_factor_daily · PG capital_flow_dc_daily · PG seasoned_offering · PG hot_money_detail_ts。"
        ),
    )
    def query_stock_dimensions_tool(
        stock_codes: CodeList,
        dims: list[str] | None = None,
        days_back: int = 10,
    ) -> dict[str, Any]:
        from src.db import research_dimensions as rd

        try:
            return rd.query_stock_dimensions(stock_codes, dims=dims, days_back=days_back)
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_stock_dimensions",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_stock_dimensions",
                root_cause=f"SELECT 第 6 批新维度失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_tdx_board",
        description=(
            "DEC-252 · 通达信板块日横截面(`tdx_board_daily` + 名录 `tdx_board_index` · tushare tdx_daily · W3)= 同花顺之外的**第二套板块刻度**"
            "(此前只在证据包市场主线页页尾印几行 · 研判场主攻方向 / ICR R6 表拿不到)· **只作旁证,不进簇判据**。"
            " trade_date 可选(≤ 该日最近一个有行交易日)· names 板块名精确列表(可选)· order_by 'limit_up_num'(默认 · 涨停家数)/ "
            "'pct_change' / 'bm_net'(大单净买)/ 'ret_3d' / 'ret_5d' / 'ret_10d' / 'ret_20d' / 'ret_60d' / 'lu_days'(连涨天数)· limit 默认 40 · 最大 300。"
            " 每行:trade_date / board_code / name / idx_type / idx_count / close / pct_change / up_num / down_num / limit_up_num / limit_down_num / "
            "lu_days / ret_3d / ret_5d / ret_10d / ret_20d / ret_60d / vol_ratio / turnover_rate / bm_buy_net / bm_net / bm_ratio / pe / pb / float_mv / source_vendor。"
            " ⚠️ 通达信板块含风格 / 地域 / 「连续亏损」这类非产业板块,读时先按 idx_type 与名称筛产业板块;金额单位以 data_dictionary 为准。"
        ),
    )
    def query_tdx_board_tool(
        trade_date: str | None = None,
        names: list[str] | None = None,
        order_by: Literal[
            "limit_up_num",
            "pct_change",
            "bm_net",
            "ret_3d",
            "ret_5d",
            "ret_10d",
            "ret_20d",
            "ret_60d",
            "lu_days",
        ] = "limit_up_num",
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        from src.db import research_dimensions as rd

        try:
            d = date_type.fromisoformat(trade_date) if trade_date else None
            return rd.query_tdx_board(trade_date=d, names=names, order_by=order_by, limit=limit)
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_tdx_board",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="pg_query_tdx_board",
                root_cause=f"SELECT tdx_board_daily failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_industry_index",
        description=(
            "查询同花顺行业指数日 K(PG `ths_concept_daily` · type='I')。 sector_name 行业名(必填 · 同花顺二级 90 "
            "行业,三级行业名亦可)。 start_date/end_date YYYY-MM-DD · None 默认 90 天。 limit 默认 90 · 最大 400。 数据源 "
            "iFinD ths_hq 每交易日 17:10(DEC-230 D3)· 二级行业历史自 2025-01。 theme-comprehensive(板块联动)"
            "/quant-regime-comprehensive(历史相似度)/theme-comprehensive(题材趋势)D8.2 必读。 返回 list[dict] 含 "
            "sector_name/trade_date/open/high/low/close/volume/amount · ORDER BY trade_date DESC。"
        ),
    )
    def query_industry_index_tool(
        sector_name: str,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 90,
    ) -> list[dict[str, Any]]:
        try:
            parsed_start = date_type.fromisoformat(start_date) if start_date else None
            parsed_end = date_type.fromisoformat(end_date) if end_date else None
        except ValueError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_industry_index_input",
                root_cause=f"start_date / end_date parse failed (need YYYY-MM-DD): {e}",
            ) from e

        try:
            input_data = IndustryIndexInput(
                sector_name=sector_name,
                start_date=parsed_start,
                end_date=parsed_end,
                limit=limit,
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_industry_index_input",
                root_cause=f"IndustryIndexInput validation failed: {e}",
            ) from e

        return query_industry_index_pg(input_data)

    # ────────────────────────────────────────────────────────────
    # DEC-070 P0 · 8 个新 query tool(2026-05-18)
    # individual_capital_flow / block_trade_* / southbound / ah_premium /
    # share_pledge / insider_trades / actual_controller / company_profile
    # ────────────────────────────────────────────────────────────

    def _query_pg_raw(sql: str, params: dict[str, Any], columns: list[str]) -> list[dict[str, Any]]:
        """裸 PG query · 不加 fallback · 不加 data_source"""
        conn = _connect_pg()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
            return _add_data_source([_row_to_dict(row, columns) for row in rows])
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="generic_query",
                root_cause=f"SQL failed: {e}",
            ) from e
        finally:
            conn.close()

    def _generic_query(
        sql: str, params: dict[str, Any], columns: list[str]
    ) -> list[dict[str, Any]]:
        """读主表 · 行上加 `data_source='main'`(LLM 透明性 · DEC-073).

        🔴 DEC-230(2026-09-17):原「主表有 `ifind_*` 镜像时先读镜像、按最新日期谁新读谁」整段删除 ——
        一张表一个写方之后没有第二份可选,而「按日期谁新读谁」正是隔天换源、口径跳变的机制
        (资金流那一批在 DEC-230 §6 已判作废;剩下 5 张镜像 4 张 0 行、小盘榜镜像已被工具直读)。
        来源如实标注(DEC-117)由各表自己的 `source_vendor` 列承担,不再靠读时选源。
        """
        return _query_pg_raw(sql, params, columns)

    @server.tool(
        name="query_individual_capital_flow",
        description=(
            "查询个股资金流分级(PG `ifind_individual_capital_flow_daily` · iFinD p02026 全市场 · DEC-230 D2 单一序列)。 "
            "stock_code 6 位股票代码(必填)· days_back 默认 30 · 最大 120。 五档:主力 / 超大单 / 大单 / 中单 / 小单 · 单位元 · "
            "`*_pct` = 该档净额 ÷ 当日成交额 × 100。 🔴 **口径唯一真相:主力 = 超大单 + 大单 = `main_net_unified` 列**(PLAN 1.13 / DEC-210 · "
            "全系统同一定义 · 两档任一缺 ⇒ null = 诚实缺位);iFinD 的 `main_net_inflow`(大单净额)与两档和逐行相等。 "
            "⚠️ 北交所 / 老三板 iFinD 不提供分档 ⇒ 这些票查不到行(不是故障 ·用户2026-09-17 拍板不另接源 · DEC-230 §8.2)。 ⚠️ 日频 EOD(19:30 写当日)· 盘中要资金读数走 "
            "`query_intraday_readings`(大单组)。 ⚠️ 2026-09-17 前的旧报告里「主力」曾混用 em / 同花顺 / tushare 口径,与本工具可能不同号。 "
            "microstructure-comprehensive / position-health-comprehensive / company-fundamentals-comprehensive 单股资金流向必读。 "
            "返回 list[dict](trade_date DESC)含 code/trade_date/close_price/change_pct/main_net_unified/main_net_inflow/"
            "super_large_net_inflow/large_net_inflow/medium_net_inflow/small_net_inflow + 各档 _pct + data_source='ifind'。 "
            "🔴 iFinD 断供日(基础池烧穿 · 如 2026-09-23 / 09-24)该日为**东财补位行**:data_source='dc_fill' + caliber_note "
            "(同一批票 · 占比同式 · 个股层对账相关 0.973 / 符号一致 91% / 量级差约 9% · iFinD 回补后自动换回 · DEC-254)—— "
            "可读方向与排序,跨日加总时说明含几天东财口径。"
            " 🆕 DEC-283 第二档 G10(2026-10-12 · 0296):`large_order_5m_days=N`(默认 0 = 不带 · 最大 10)⇒ 最近 N 个交易日每行加"
            " **`large_order_5m`** = **主动买卖差(内外盘)**(字段名沿用「大单」· DEC-026 档线单档成交额 ≥50 万元 ∨ ≥N 股 · 一档 = L1 3 秒快照窗口 · 占成交额中位 75% ⇒ 不是大单 · 主力方向读本工具五档资金流 · 16:30 写 + 次日开盘前补 · 2026-11-06 起只覆盖就绪包要印的票 = 持仓 ∪ armed 腿 ∪ 作战计划 · 每日 `source` 标供数源 ifind / tx_tick_emergency)"
            "全天 5 分钟序列:`columns` / `slots`(槽起点 HH:MM · 买 / 卖 / 中性额 元 · 三类档数 · 主动买 / 卖股数精确拆分)"
            " + `day`(三额合计 · net_amt · 档数 n · `tail_share` = 14:30 起过线档额 ÷ 全天过线档额)。整档金额归主动量大的一侧;"
            " **与上面五档资金流、读数表 big_net、S0 主动大单是三套口径,不互相校验**(与 iFinD 主力净额符号一致只 56%)。缺 ⇒ `large_order_5m=None` +"
            " `large_order_5m_missing`(zero_large_orders 真零 / not_in_universe / fetch_failed / not_written / no_eod_run);"
            " 资金流日表还没有行(19:30 前)或北交所的日子另回 `large_order_5m_only=true` 行。只是读数,不是开关。"
        ),
    )
    def query_individual_capital_flow_tool(
        stock_code: Code, days_back: int = 30, large_order_5m_days: int = 0
    ) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_indv_cap_flow",
                root_cause="stock_code must be 6 digits",
            )
        days_back = max(1, min(days_back, 120))
        # 🔴 PLAN 1.13(DEC-210)· 权威口径列先行、源值列保留为附列(留痕不静默):
        #    列名清单**手写**不从 SQL 切 —— `MAIN_NET_INFLOW_SQL` 里带逗号,按 `,` 切会错位。
        col_names = [
            "code",
            "trade_date",
            "close_price",
            "change_pct",
            MAIN_NET_UNIFIED_COL,
            "main_net_inflow",
            "main_net_inflow_pct",
            "super_large_net_inflow",
            "super_large_net_inflow_pct",
            "large_net_inflow",
            "large_net_inflow_pct",
            "medium_net_inflow",
            "medium_net_inflow_pct",
            "small_net_inflow",
            "small_net_inflow_pct",
            "source_vendor",
        ]
        cols = (
            f"code, trade_date, close_price, change_pct, "
            f"{MAIN_NET_INFLOW_SQL} AS {MAIN_NET_UNIFIED_COL}, "
            f"main_net_inflow, main_net_inflow_pct, "
            f"super_large_net_inflow, super_large_net_inflow_pct, "
            f"large_net_inflow, large_net_inflow_pct, "
            f"medium_net_inflow, medium_net_inflow_pct, "
            f"small_net_inflow, small_net_inflow_pct, source_vendor"
        )
        sql = (
            f"SELECT {cols} FROM ifind_individual_capital_flow_daily "
            f"WHERE code = %(code)s AND {FLOW_READ_VENDORS_SQL} "
            "ORDER BY trade_date DESC LIMIT %(limit)s"
        )
        rows = _query_pg_raw(sql, {"code": stock_code, "limit": days_back}, col_names)
        for r in rows:
            # DEC-254:iFinD 断供日的东财补位行逐行标口径(同一批票 · iFinD 回补后自动换回)
            vendor = r.pop("source_vendor", None)
            r["data_source"] = "dc_fill" if vendor in DC_READ_VENDORS else "ifind"
            if vendor in DC_READ_VENDORS:
                r["caliber_note"] = DC_FILL_CALIBER_NOTE
        if int(large_order_5m_days or 0) > 0:
            # DEC-283 第二档 G10 · DEC-026 大单 5 分钟序列(attach 自带兜底:读不到 ⇒ 行带 large_order_5m=None + 原因 · 不抛)
            from src.db.pool import db_session as _dbs
            from src.fetch.large_order_flow import attach_flow_5m

            try:
                with _dbs() as conn:
                    rows = attach_flow_5m(conn, stock_code, rows, int(large_order_5m_days))
            except Exception as e:  # noqa: BLE001 · 连接都拿不到 ⇒ 日行照返,缺位说出来
                for r in rows[: max(1, min(int(large_order_5m_days), 10))]:
                    r["large_order_5m"] = None
                    r["large_order_5m_missing"] = f"read_failed:{type(e).__name__}"
        return rows

    @server.tool(
        name="query_block_trade_summary",
        description=(
            "查询 PG block_trade_daily_summary · 大宗交易市场统计(DEC-070 P0.2)。 days_back 默认 60 · 最大 400。 数据源 "
            "iFinD p02317(沪深京三市 · 16:30 + 20:00 复核 · DEC-230)· 2000-08 起逐日 · 上证两列 = iFinD 000001.SH 日 K · "
            "governance-risk-comprehensive 反身性识别(Soros)。 返回 "
            "list[dict] 含 trade_date/sse_close/sse_change_pct/ "
            "total_amount_yuan/premium_amount_yuan(元)/premium_amount_pct/ "
            "discount_amount_yuan/discount_amount_pct · ORDER BY date DESC。"
        ),
    )
    def query_block_trade_summary_tool(days_back: int = 60) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 400))
        cols = (
            "trade_date, sse_close, sse_change_pct, total_amount_yuan, "
            "premium_amount_yuan, premium_amount_pct, "
            "discount_amount_yuan, discount_amount_pct"
        )
        sql = (
            f"SELECT {cols} FROM block_trade_daily_summary ORDER BY trade_date DESC LIMIT %(limit)s"
        )
        return _generic_query(sql, {"limit": days_back}, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_block_trade_history",
        description=(
            "查询 PG block_trade_history · 大宗交易明细(DEC-070 P0.2)。 stock_code 6 位股票代码(可选 · None 全市场)。"
            "days_back 默认 30 · 最大 90。 数据源 iFinD p02152 逐笔(沪深京 · 16:30 + 20:00 复核 · DEC-230)· "
            "premium_rate = 对当日收盘的折溢价,🔴 **小数不是百分数**(−0.12 = 折价 12% · ×100 才是 %;表的 PG 列注释写「%」是错的 · 2026-10-31 数据彻查订正)· "
            "deal_volume 为 iFinD 万股两位小数还原(100 股粒度)· ⚠️ 当日 16:30 首写只有一小部分、20:00 复核才全 ⇒ 20:00 前读到的是半成品 · "
            "governance-risk-comprehensive 折溢价 + "
            "营业部追踪。 返回 list[dict] 含 trade_date/code/name/deal_price/premium_rate/ "
            "deal_volume/deal_amount/buyer_dept/seller_dept · ORDER BY date DESC。"
        ),
    )
    def query_block_trade_history_tool(
        stock_code: OptCode = None, days_back: int = 30
    ) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 90))
        cutoff = today_cn() - timedelta(days=days_back)
        cols = (
            "trade_date, code, name, deal_price, premium_rate, "
            "deal_volume, deal_amount, buyer_dept, seller_dept"
        )
        where = ["trade_date >= %(cutoff)s"]
        params: dict[str, Any] = {"cutoff": cutoff, "limit": 500}
        if stock_code:
            where.append("code = %(code)s")
            params["code"] = stock_code
        sql = (
            f"SELECT {cols} FROM block_trade_history WHERE {' AND '.join(where)} "
            f"ORDER BY trade_date DESC, code LIMIT %(limit)s"
        )
        return _generic_query(sql, params, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_southbound_flow",
        description=(
            "查询 PG southbound_flow_daily · 南向资金 daily(DEC-070 P0.3 · 替代死亡北向)。 days_back 默认 60 · 最大 "
            "400(~1.5 年)。 数据源(2026-10-31 订正 · 此前写成 akshare 单源):**净额 / 累计两列 = tushare `moneyflow_hsgt.south_money` 头源**"
            "(`daily_net_buy_yi` = 累计相邻差 · `cumulative_net_buy_yi` · 与东财历史口径逐位一致 · DEC-216 ① · 16:35 / 21:35 写),"
            "akshare `stock_hsgt_hist_em(symbol='南向资金')` 是这两列的备源(16:35 / 21:35 那班只补 tushare 缺的格 · COALESCE 让位;"
            "次晨 06:30 表过期时晨间回补按东财整段重写这两列)。"
            " 🪦 **`buy_amount_yi` / `sell_amount_yi` / `hsi_close` / `hsi_change_pct` 四列已停供(2026-11-23 起不再补 · 历史值照旧 · DEC-339)**:"
            "字段照返,新行为 null;恒指日线走 external-markets `get_hk_stock_daily('HSI')`(PG `benchmark_quotes` code='HSI' 有 iFinD `HSI.HK` 全量,"
            "但 `query_benchmark_quotes` 只收 6 位数字码)。 日频 EOD,**盘中用不上**"
            "(东财另有 1 分钟序列 `stock_hsgt_fund_min_em` · 系统未接 · 见 MAP-DATA §5)。 "
            "cross-market-comprehensive / macro-info-comprehensive 港股流动性 + A 股资金外流警示。 返回 list[dict] "
            "含 snapshot_date/daily_net_buy_yi(亿)/buy_amount_yi/ "
            "sell_amount_yi/cumulative_net_buy_yi/hsi_close/hsi_change_pct。 ⚠️ 单位注(2026-07-19 "
            "SCAN2-3 治本):cumulative_net_buy_yi 已换算为**亿港元**(2026-07-19 起 fetch 侧 ×1e4 换算 · 历史行已回填 · "
            "vendor 原始为万亿刻度 · 当前累计 ~5.5 万亿港元 = ~54,800 亿量级自洽)· daily/buy/sell 三列历来即 亿港元。 ⚠️ DEC-076 "
            "P10 语义注:data_source='main' 历史单日 akshare · data_source='ifind' p04275 是'截止最新累计'(API "
            "ignore sdate/edate)· 仅 today 1 行 · 单位 亿港元。"
        ),
    )
    def query_southbound_flow_tool(days_back: int = 60) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 400))
        cols = (
            "snapshot_date, daily_net_buy_yi, buy_amount_yi, sell_amount_yi, "
            "cumulative_net_buy_yi, hsi_close, hsi_change_pct"
        )
        sql = (
            f"SELECT {cols} FROM southbound_flow_daily ORDER BY snapshot_date DESC LIMIT %(limit)s"
        )
        return _generic_query(sql, {"limit": days_back}, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_share_pledge",
        description=(
            "查询 PG share_pledge_history · 股权质押**流水明细**(DEC-070 P0.5)。"
            " 🔴🔴 **本表是历史累计 ledger,不是当期快照 —— 禁止 SUM,也别用 MAX**"
            "(ISSUE-46):每行是一次质押**事件**,含转质押重复计数、解押未冲抵、跨年股本口径变化,"
            "甚至借壳前壳公司的旧账。实测三源对照 @2026-08-16:XXXXXX SUM N / MAX N /"
            " **真值 0**;XXXXXX SUM N / MAX N / **真值 0**;002273 SUM N /"
            " MAX 31.48 / 真值 6.87 ⇒ **5/5 偏高、4/5 真值为 0**。"
            " ✅ **要「现在还押着多少」一律走 `get_share_pledge_status`(tushare pledge_stat 当期快照 ·"
            " DEC-105)或 PG 表 `pledge_stat_weekly`** —— 后者零质押的票**不在表里**,"
            "查不到 = 无当期质押(安全),不是数据缺失。"
            " 本工具的正当用途只有:看**谁**在押、押给**哪家**机构、押的**时间线**。"
            " stock_code 6 位股票代码(必填 · 防全表扫描)。latest_only=True 默认只返最新一期。"
            " 数据源 ak.stock_gpzy_pledge_ratio_detail_em · 全 A 125k 行。"
            " 返回 list[dict] 含 snapshot_date/code/name/holder_name/"
            " pledge_shares/pledge_pct_of_holder/pledge_pct_of_total/pledgee_institution"
            " + 每行 `_meta_warning`(禁聚合提示 · 与本描述同源)。"
            " 🔴 **库里没有平仓线 / 预警线**(三张质押表都没这一列)⇒ 每行 `close_line` 是一格读数格,"
            "恒 `missing='not_collected'`(不编价位 · W1b 2026-11-23)。"
        ),
    )
    def query_share_pledge_tool(stock_code: Code, latest_only: bool = True) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_pledge",
                root_cause="stock_code must be 6 digits",
            )
        cols = (
            "snapshot_date, code, name, holder_name, pledge_shares, "
            "pledge_pct_of_holder, pledge_pct_of_total, pledgee_institution"
        )
        # 🔴 2026-10-31 · PG 里 NaN 大于任何数:库里旧行有 NaN 的质押比例(写方已改写 NULL · 存量待回写),
        #    `ORDER BY ... DESC` 会把 NaN 行置顶、还会把 NaN 原样吐给 LLM ⇒ 读出时一律 NULLIF(x, 'NaN')(位置与 `cols` 一一对应)
        sel = cols.replace("pledge_pct_of_holder", "NULLIF(pledge_pct_of_holder, 'NaN')").replace(
            "pledge_pct_of_total", "NULLIF(pledge_pct_of_total, 'NaN')"
        )
        if latest_only:
            sql = (
                f"SELECT {sel} FROM share_pledge_history WHERE code = %(code)s AND "
                "snapshot_date = (SELECT MAX(snapshot_date) FROM share_pledge_history WHERE code = %(code)s) "
                "ORDER BY NULLIF(pledge_pct_of_holder, 'NaN') DESC NULLS LAST LIMIT 50"
            )
        else:
            sql = (
                f"SELECT {sel} FROM share_pledge_history WHERE code = %(code)s "
                "ORDER BY snapshot_date DESC LIMIT 100"
            )
        rows = _generic_query(sql, {"code": stock_code}, [c.strip() for c in cols.split(",")])
        # 🔴 ISSUE-46:警示必须挂在**每一行**上,不能只写在 description 里 ——
        #    真实的误读路径是「拿到 rows 就开始加总」,那时 description 早已不在上下文里。
        #    同 `_meta:truncated` 的成熟做法(把约束贴在数据上,不是贴在文档上)。
        from src.mcp_shared.pledge_cells import pledge_close_line_cell

        for r in rows:
            r["_meta_warning"] = (
                "本表是历史累计 ledger(每行=一次质押事件)· **禁 SUM,也别用 MAX** —— "
                "含转质押重复计数/解押未冲抵/跨年股本口径/借壳前旧账。"
                "要当期质押比例走 get_share_pledge_status 或 pledge_stat_weekly。"
            )
            # W1b(2026-11-23):平仓线那一格如实标没采(只加键)
            r["close_line"] = pledge_close_line_cell(
                source="share_pledge_history", data_date=r.get("snapshot_date")
            )
        return rows

    @server.tool(
        name="query_insider_trades",
        description=(
            "查询 PG insider_trades_history · 股东 / 高管增减持(DEC-070 P0.6)。 stock_code 6 位股票代码(必填)。days_back "
            "默认 365 · 最大 1100(3 年)。 写方 = 每交易日 17:40 `fetch_insider_trades_eod`:东财「股东增减持」报表"
            "(`ak.stock_ggcg_em` 全部 · 历史主体)+ 2026-09-10 起 tushare `stk_holdertrade` 近 4 日作头源(DEC-216 ①;"
            "DEC-230 §8.1 换 iFinD `p02331` 单写待真调对比)。 "
            "company-fundamentals-comprehensive 管理层评估 · 减持密集 = 高管不看好信号。 返回 list[dict] 含 "
            "announce_date/code/name/holder_name/holder_position/ change_type(增持/减持)"
            "/change_shares/change_amount/avg_price/hold_after_shares · ORDER BY date DESC。"
            " 🔴 **空 list ≠ 窗口内无增减持**(ISSUE-0822B):东财那张报表以重要股东为主,**董监高个人变动大量不在** ——"
            "002709 在本表只有 2016-11 ~ 2021-01 的大股东行(2026-09-18 现查),而 cninfo 上有 2025-12 / 2026-03 两次董监高减持(登记时核过);"
            "`holder_trade` 里 2026-04-07 ~ 08-31 的高管型(G)增减持,±5 天内在本表找得到的约四分之一(2026-09-18 现查)。"
            "⇒ 判「无减持」前同查 `query_holder_trade`(股东级含高管型 G · 表内最早 2026-04-07)+ shareholder "
            "`get_holder_transfers`(询价 / 协议转让 · 两张增减持表都不含)+ china-market `search_announcement(code, keyword='减持')`,"
            "并注明查了哪几路。 🔴 **单位陷阱(ISSUE-0817M · "
            "2026-08-17 实证)**:`change_shares` 与 `hold_after_shares` 的单位是**万股**不是股(601009 江苏交通控股按万股读 "
            "= 持股 15.0000% 整数,按股读 = 0.0015%)· 整数万股 ⇒ 不足 N 股的变动记成 0 · 而 `holder_trade.change_vol` 是**股**, 两者差 1 "
            "万倍,**不许直接相加**。 🔴 **三列分两段读(`pending_work #413` · 2026-09-08 真调)**: "
            "`holder_position`(职务)· `change_amount`(变动金额)· `avg_price`(成交均价)—— 东财那张报表**真实 16 列里根本没有这三个字段**"
            "(代码 / 名称 / 最新价 / 涨跌幅 / 股东名称 / 持股变动信息-增减 / -变动数量 / -占总股本比例 / -占流通股比例 / 变动后持股情况-持股总数 / -占总股本比例 "
            "/ -持流通股数 / -占流通股比例 / 变动开始日 / 变动截止日 / 公告日)⇒ 它写的行三列恒空,别等它们哪天有值;"
            "tushare 头源写的行(2026-09-10 起)才带职务(高管 / 个人股东 / 公司股东)与均价 · 金额(均价缺时金额也空)。"
            " 🪦 **东财那一路 2026-11-23 起停写这三列(DEC-339 · 只补行与名字)**:它补的新行三列为 null,也不再改 tushare 已写的值;"
            "字段照返 · 历史值照旧。"
            " ⇒ **历史段「董监高 vs 亲属 vs 核心高管」的增减持分层在本表算不出来**,只能按总量读;缺均价时金额用 `change_shares × 10000 × 当日收盘价` 估。 ⚠️ `holder_name` "
            "是满的(100%),按名字判身份是判断不是读数,别当字段用。"
            " 🔴 **读口已滤掉持有人名「机构专用」**(2026-10-31 · = 大宗成交的机构席位,不是股东 / 高管减持:本表 93 行 / 58 码全是减持;"
            "大宗成交看 `query_block_trade_history`)· 写方不动,原始行仍在表里。"
        ),
    )
    def query_insider_trades_tool(stock_code: Code, days_back: int = 365) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_insider",
                root_cause="stock_code must be 6 digits",
            )
        days_back = max(1, min(days_back, 1100))
        cutoff = today_cn() - timedelta(days=days_back)
        cols = (
            "announce_date, code, name, holder_name, holder_position, "
            "change_type, change_shares, change_amount, avg_price, hold_after_shares"
        )
        sql = (
            f"SELECT {cols} FROM insider_trades_history WHERE code = %(code)s "
            "AND announce_date >= %(cutoff)s "
            # 2026-10-31 · 持有人名「机构专用」= 大宗成交的机构席位,不是股东减持(与 `governance_pg.BLOCK_SEAT_NOT_HOLDER_SQL` 同口径)
            "AND COALESCE(holder_name, '') !~ '^机构专用$|营业部$' "
            "ORDER BY announce_date DESC LIMIT 200"
        )
        return _generic_query(
            sql,
            {"code": stock_code, "cutoff": cutoff},
            [c.strip() for c in cols.split(",")],
        )

    # ────────────────────────────────────────────────────────────
    # 审计 E 组(2026-06-17 ·用户拍板"接高管/除权/涨跌停价 3 张")· DEC-125 §3 范式
    # 治"tushare 0071 建表 + yaml 灌但 0 reader = 孤儿"· 闭环消费方见对应技能/spec 工具清单
    # ────────────────────────────────────────────────────────────

    @server.tool(
        name="query_managers_roster",
        description=(
            "查询 PG stk_managers_roster · 上市公司高管名录(tushare stk_managers · DEC-125 P3-4)。 stock_code 6 "
            "位股票代码(必填 · 防全表扫描)。 active_only=True 默认只返在任(end_date 为空)· False 含历史离任。 ⭐ governance-risk "
            "/ scuttlebutt(Phil Fisher · 段永平能力圈)· company-fundamentals-comprehensive 管理层评估: 董监高频繁变动 "
            "/ 离任潮 = 治理黑天鹅信号。 返回 list[dict] 含 code/name/title/lev/begin_date/end_date/ann_date/gender"
            "/edu/national · ORDER BY ann_date DESC。"
        ),
    )
    def query_managers_roster_tool(
        stock_code: Code, active_only: bool = True
    ) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_managers_roster",
                root_cause="stock_code must be 6 digits",
            )
        cols = "code, name, title, lev, begin_date, end_date, ann_date, gender, edu, national"
        where = "WHERE code = %(code)s" + (" AND end_date IS NULL" if active_only else "")
        sql = (
            f"SELECT {cols} FROM stk_managers_roster {where} "
            "ORDER BY ann_date DESC NULLS LAST LIMIT 100"
        )
        return _generic_query(sql, {"code": stock_code}, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_dividend_events",
        description=(
            "查询 PG dividend_events · 分红送转事件(tushare dividend · DEC-125 P3-9)。 stock_code 6 位股票代码(必填)。"
            " ⭐ 价格连续性/形态识别必读:除权除息(ex_date)致价格跳变 · 防高送转除权跳变误判为暴跌(K 线缺口/均线粘合 看 ex_date 前后)· "
            "valuation-comprehensive DCF / 价格序列复权对照。 返回 list[dict] 含 "
            "code/end_date/div_proc/stk_div(每股送转)/cash_div(每股现金分红)/ cash_div_tax/record_date(股权登记日)"
            "/ex_date(除权日)/pay_date/ann_date · ORDER BY ann_date DESC。"
        ),
    )
    def query_dividend_events_tool(stock_code: Code) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_dividend_events",
                root_cause="stock_code must be 6 digits",
            )
        cols = (
            "code, end_date, div_proc, stk_div, cash_div, cash_div_tax, "
            "record_date, ex_date, pay_date, ann_date"
        )
        sql = (
            f"SELECT {cols} FROM dividend_events WHERE code = %(code)s "
            "ORDER BY ann_date DESC NULLS LAST LIMIT 100"
        )
        return _generic_query(sql, {"code": stock_code}, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_limit_daily",
        description=(
            "查询 PG stk_limit_daily · 个股每日涨跌停价(tushare stk_limit · DEC-125 P3-10)。 stock_code 6 "
            "位股票代码(必填)· days_back 默认 20 · 最大 250。 ⭐ 涨跌停价位核对必读:up_limit(涨停价)/down_limit(跌停价)· endgame "
            "尾盘封板价位 / lhb 龙虎榜成本核对 / 次日竞价是否一字板 · limit-move-comprehensive。 返回 list[dict] 含 "
            "trade_date/code/up_limit/down_limit · ORDER BY trade_date DESC。"
        ),
    )
    def query_limit_daily_tool(stock_code: Code, days_back: int = 20) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_limit_daily",
                root_cause="stock_code must be 6 digits",
            )
        days_back = max(1, min(days_back, 250))
        cutoff = today_cn() - timedelta(days=days_back)
        cols = "trade_date, code, up_limit, down_limit"
        sql = (
            f"SELECT {cols} FROM stk_limit_daily WHERE code = %(code)s "
            "AND trade_date >= %(cutoff)s ORDER BY trade_date DESC LIMIT 250"
        )
        return _generic_query(
            sql, {"code": stock_code, "cutoff": cutoff}, [c.strip() for c in cols.split(",")]
        )

    @server.tool(
        name="query_actual_controller",
        description=(
            "查询 PG actual_controller_snapshot · 实控人 snapshot(DEC-070 P0.7)。 stock_code 6 位股票代码(必填)。 "
            "覆盖 = 全 A(2026-08-29 起 · 0183 镜像升格 ·用户拍板;此前只有 backfill 的 106 只且停更于 "
            "2026-05-18,旧快照行仍在)。 数据源 **iFinD `ths_bd` · 每月 slot3 全量刷新**(`source_vendor` 列标来源)。 "
            "company-fundamentals-comprehensive + 实控人变更 = 治理黑天鹅 alpha。 返回 list[dict] 含 "
            "code/snapshot_date/top1_holder_name/top1_holder_pct/ "
            "top1_holder_nature/top5_concentration_pct/controller_change/source_announce_date。"
        ),
    )
    def query_actual_controller_tool(stock_code: Code) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_controller",
                root_cause="stock_code must be 6 digits",
            )
        cols = (
            "code, snapshot_date, name, top1_holder_name, top1_holder_pct, "
            "top1_holder_nature, top5_concentration_pct, controller_change, source_announce_date"
        )
        sql = (
            f"SELECT {cols} FROM actual_controller_snapshot WHERE code = %(code)s "
            "ORDER BY snapshot_date DESC LIMIT 5"
        )
        return _generic_query(sql, {"code": stock_code}, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="resolve_security",
        description=(
            "**名字 → 证券**(`#596` · 2026-09-17 · 否定存在句的现查回执)。 query = 简称 / 公司全称 / 英文名 / 曾用名 / 6 位代码"
            "(去空白后比 · 不区分大小写);limit 默认 10 · 上限 50。 宇宙 = PG `stocks`(A 股全部证券 · **含已退市**)"
            "LEFT JOIN `company_profile`;排序 精确 > 前缀 > 包含,同档上市日新到旧。"
            " 返回 list[dict]:code / name / **status**(listed | delisted)/ **listing_date** / delist_date / company_name / "
            "english_name / former_names[] / match_rank(exact|prefix|contains)/ match_on(code|short_name|company_name|english_name|former_name)。"
            " 🔴 **查无 ⇒ 返一行 `is_diagnostic=True`(`result_kind='no_security_match'` + `stocks_as_of` + 宇宙只数)** —— "
            "它就是「截至该时点 A 股没有上市这个名字」的回执:写「X 未上市 / A 股无上市载体 / 该环零上市标的」这类**否定存在句**"
            "必须先调本工具并引这行(AGENT_IDENTITY §4 · DEC-219 §5 · 否定存在句属数据类陈述)。"
            " ⚠️ 未上市公司(IPO 受理 / 辅导中)本来就不在宇宙里:回执证明「没上市」,不证明「没有这家公司」;"
            "概念 / 行业映射工具查无只说明**分类表**里没有这个名字,不能替代本工具。"
            " 实证:2026-09-11 研判场写「长鑫未上市」,本工具 `resolve_security('长鑫')` 首行 XXXXXX 某股 · listed · 2026-07-27。"
        ),
    )
    def resolve_security_tool(query: str, limit: int = 10) -> list[dict[str, Any]]:
        from src.db.pool import db_session
        from src.db.security_resolve import resolve_security

        if not (query or "").strip():
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="resolve_security",
                root_cause="query 不能为空(简称 / 全称 / 英文名 / 曾用名 / 6 位代码)",
            )
        try:
            with db_session() as conn:
                return resolve_security(conn, query, limit=limit)
        except MCPServerError:
            raise
        except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 显式 ToolError(查不成 ≠ 查无)
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="resolve_security",
                root_cause=f"PG 读取失败(这不是「查无」)· {type(e).__name__}: {e!s:.200}",
            ) from e

    @server.tool(
        name="query_company_profile",
        description=(
            "查询 PG company_profile · 公司画像(DEC-070 P0.8)。 stock_code 6 位股票代码(必填)。 覆盖 = 全 A(2026-08-29 "
            "起 · 0183 镜像升格 · 家数不写死,问覆盖请现查 PG)· 数据源 **iFinD `ths_bd` · 每月 slot3 "
            "全量刷新**(`source_vendor` 列标来源)。 company-fundamentals-comprehensive 启动覆盖必读 · 主业 / 行业 / 上市日 "
            "/ 注册资本 / 董事长 / 经营范围。 返回 dict(单行)含 code/company_name/english_name/listing_date/industry/ "
            "registered_capital_yi/employees/address/business_scope/main_business/ "
            "legal_representative/chairman/website。"
        ),
    )
    def query_company_profile_tool(stock_code: Code) -> dict[str, Any] | None:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_profile",
                root_cause="stock_code must be 6 digits",
            )
        plain_cols = (
            "code",
            "company_name",
            "english_name",
            "former_names",
            "a_share_code",
            "a_share_name",
            "listing_date",
            "registered_capital_yi",
            "employees",
            "address",
            "business_scope",
            "main_business",
            "legal_representative",
            "chairman",
            "website",
            "last_updated_at",
        )
        industry_expr = "COALESCE(NULLIF(cp.industry, ''), s.industry) AS industry"
        source_expr = (
            "CASE WHEN NULLIF(cp.industry, '') IS NOT NULL THEN 'company_profile' "
            "WHEN s.industry IS NOT NULL THEN 'stocks_fallback' END AS industry_source"
        )
        out_cols = [*plain_cols, "industry", "industry_source"]
        select_sql = ", ".join([*(f"cp.{c}" for c in plain_cols), industry_expr, source_expr])
        sql = (
            f"SELECT {select_sql} FROM company_profile cp "  # noqa: S608 · 列名来自模块内常量
            "LEFT JOIN stocks s ON s.code = cp.code WHERE cp.code = %(code)s LIMIT 1"
        )
        results = _generic_query(sql, {"code": stock_code}, out_cols)
        return results[0] if results else None

    # ──────────────────────────────────────────────────────
    # DEC-070 P1-P4 · 6 query tool(2026-05-18 ship)
    # ──────────────────────────────────────────────────────

    @server.tool(
        name="query_small_cap_ranking",
        description=(
            "查询全 A 小盘股(小盘股猎手主力工具 · DEC-070 P1.5)· 口径与技能 small-cap-tenbagger 同一个:"
            "**总市值 50 ~ 200 亿(两端含)· 总市值升序**(`src/core/small_cap.py` · 与 china-market.get_small_cap_ranking 同一个函数 · 台账 M075;"
            "原「按成交额升序取最冷 200 只」不看市值,已退役)。 limit 默认 200 · min_mcap_yi / max_mcap_yi 区间亿元(默认 50 / 200 · 放宽收窄照传)·"
            " max_amount_yi 可选(成交额上限亿元 · 默认不限)。 读 `ifind_small_cap_ranking_daily`(code 6 位纯数字可与全系统 JOIN;"
            "旧表 `small_cap_ranking_daily` 用交易所前缀码,别读)。 返回含 **market_cap_yi(总市值 · 亿元)/ "
            "turnover_rate(换手率 · 百分数)/ pe(PE_TTM)/ pb(PB_MRQ)**。 ⚠️ `market_cap_yi` "
            "单位是**亿元**(上游返元,写入时已 x1e-8;历史行由 0189 转正)。 ⚠️ 快照日 = 最近一个有成交额的日子(周末截面照拉、成交为空)。 返回 "
            "list[dict] 含 snapshot_date/code/name/close/change_pct/amount_yuan/turnover_rate/market_cap_yi/pe/pb。"
        ),
    )
    def query_small_cap_ranking_tool(
        limit: int = 200,
        min_mcap_yi: float = SWEET_SPOT_MIN_YI,
        max_mcap_yi: float = SWEET_SPOT_MAX_YI,
        max_amount_yi: float | None = None,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 1000))
        # ⚠️ 镜像表的 `name` 列 0 pct 填充(上游那个指标没配),名字从 `stocks` 取 ——
        #   铁律 12 要求任何含 code 的输出必须带真名,而 stocks.name 是全系统的名字真相源。
        out_cols = [
            "snapshot_date",
            "code",
            "name",
            "close",
            "change_pct",
            "amount_yuan",
            "turnover_rate",
            "market_cap_yi",
            "pe",
            "pb",
        ]
        params: dict[str, Any] = {"lo": min_mcap_yi, "hi": max_mcap_yi}
        amount_sql = ""
        if max_amount_yi is not None:
            params["maxa"] = max_amount_yi * 1e8  # 亿 → 元
            amount_sql = " AND r.amount_yuan <= %(maxa)s"
        sql = (
            "SELECT r.snapshot_date, r.code, k.name, r.close, r.change_pct, r.amount_yuan,"
            " r.turnover_rate, r.market_cap_yi, r.pe, r.pb"
            " FROM ifind_small_cap_ranking_daily r"
            " JOIN stocks k ON k.code = r.code"
            " WHERE r.snapshot_date = ("
            "     SELECT MAX(snapshot_date) FROM ifind_small_cap_ranking_daily"
            "     WHERE amount_yuan IS NOT NULL"
            " )"
            " AND r.amount_yuan IS NOT NULL"
            " AND r.market_cap_yi BETWEEN %(lo)s AND %(hi)s" + amount_sql
        )
        # 🔴 快照日取「最近一个**有成交额**的日期」而不是 MAX(snapshot_date):
        #   截面指标(close/mcap/pe/pb)周末照拉,而 amount/turnover 周末为空 ⇒
        #   直接取 MAX 会在周末返回一个**全部被 amount IS NOT NULL 过滤掉的空列表**,
        #   而那看起来跟「今天没有小盘股符合条件」一模一样(读到空不报错 · 铁律 43.1)。
        # 台账 M075:SQL 先按同一区间粗筛(少传行),排序与最终取舍走两个小盘工具共用的同一个函数
        rows = _generic_query(sql, params, out_cols)
        return sweet_spot_rows(
            rows, mcap_key="market_cap_yi", lo=min_mcap_yi, hi=max_mcap_yi, limit=limit
        )

    @server.tool(
        name="query_futures_basis",
        description=(
            "查询 PG futures_basis_daily · 期货基差 daily(DEC-070 P2.2)。 variety 可选(品种如 LH/CU/AU/IF · None "
            "全品种)· days_back 默认 30 · 最大 180。 数据源 ak.futures_spot_price_daily · 2000+ 行 60 天历史。 "
            "commodity-futures-comprehensive 基差监控 · 升贴水 + 套利 + 实物供需信号。 返回 list[dict] 含 "
            "snapshot_date/symbol/variety/spot_price/ futures_price/basis/basis_rate · ORDER BY date "
            "DESC, symbol。"
        ),
    )
    def query_futures_basis_tool(
        variety: str | None = None, days_back: int = 30
    ) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 180))
        cutoff = today_cn() - timedelta(days=days_back)
        cols = "snapshot_date, symbol, variety, spot_price, futures_price, basis, basis_rate"
        where = ["snapshot_date >= %(cutoff)s"]
        params: dict[str, Any] = {"cutoff": cutoff, "limit": 1000}
        if variety:
            where.append("variety = %(variety)s")
            params["variety"] = variety
        sql = (
            f"SELECT {cols} FROM futures_basis_daily WHERE {' AND '.join(where)} "
            f"ORDER BY snapshot_date DESC, symbol LIMIT %(limit)s"
        )
        return _generic_query(sql, params, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_hog_inventory",
        description=(
            "查询 PG hog_inventory_monthly · 生猪产能 + 猪肉批发价(DEC-070 P2.4 · 2026-09-08 `#427` 治本重灌)。 "
            "months_back 默认 36 · 最大 120。 🔴 **写方已停用 · 只有历史**(DEC-287 L-7):返回 dict `{rows, row_count, writer_status}`,"
            "`writer_status` 写明表里最新日与分序列最新日(猪肉价 / 能繁母猪 / 生猪存栏各自停在哪)· 没有它的旧版本把停在旧日的数当现值读。 "
            "🔴 **本表装的是两条粒度不同的序列,读之前先看你要哪条**:① **产能序列**(源 "
            "`ak.futures_hog_supply(symbol='生猪产能')` · **期末口径** · 年 / 季 / 月混排):`sow_inventory_10k` "
            "**能繁母猪存栏(万头)** · `total_inventory_10k` **生猪存栏(万头)** · `slaughter_count_10k` 生猪出栏(万头);② "
            "**价格序列**(源同接口默认维度 · **日频**):`pork_price_yuan_kg` **猪肉批发价(元/公斤)**。 ⚠️ "
            "**`piglet_price`(仔猪价)该源没有 ⇒ 真源缺位,永远是 NULL,别等回填。** 🔴 **产能序列滞后约 10 个月**(2026-09-08 "
            "现查:最新一期 = 2025-10 · 能繁母猪 3990.0 万头 · 2025-09 生猪存栏 43,680 / 出栏 16,373)⇒ "
            "它是**慢变量背景不是当期读数**;要当期能繁母猪(如「Q2 末 3,780 万头」)仍须 WebSearch 统计局 / 农业农村部并**标 as_of 与单源**。 ⚠️ "
            "**2026-09-08 之前的口径陷阱(别照旧读数复算)**:`total_inventory_10k` 那时灌的其实是**日频猪肉批发价**(值 "
            "14~16,而生猪存栏量级是 43,680,差四个数量级)—— 0228 已把它搬到 `pork_price_yuan_kg` 并用真存栏重灌。 "
            "commodity-futures-comprehensive 生猪周期 · 能繁母猪 vs 正常保有量 3,750 万头 · 母猪存栏前置 12-14 月预测出栏。 返回 "
            "dict:`rows` = list[dict] 含 month_date/total_inventory_10k/sow_inventory_10k/ "
            "slaughter_count_10k/piglet_price/**pork_price_yuan_kg**/source · ORDER BY month_date "
            "DESC;另有 `row_count` / `writer_status`。"
        ),
    )
    def query_hog_inventory_tool(months_back: int = 36) -> dict[str, Any]:
        months_back = max(1, min(months_back, 120))
        cols = (
            "month_date, total_inventory_10k, sow_inventory_10k, "
            # 🔴 `pork_price_yuan_kg` 必须在投影里(0228 · `#427`):description 说返它而 SELECT 不返,
            #    就是我们正在治的那一族(工具在说谎)· `tests/unit/test_hog_capacity_source.py` 钉这一条
            "slaughter_count_10k, piglet_price, pork_price_yuan_kg, source"
        )
        sql = f"SELECT {cols} FROM hog_inventory_monthly ORDER BY month_date DESC LIMIT %(limit)s"
        rows = _generic_query(sql, {"limit": months_back}, [c.strip() for c in cols.split(",")])
        # 台账 #1224:写方已停 ⇒ 返回里必须说(此前返回 08-25 的旧存栏、一个字不提停写 · 读的人当现值)
        conn = _connect_pg()
        try:
            with conn.cursor() as cur:
                status = writer_status(cur, "hog_inventory_monthly")
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="query_hog_inventory",
                root_cause=f"writer_status failed: {e}",
            ) from e
        finally:
            conn.close()
        return archive_result(rows, status, 0)

    @server.tool(
        name="query_etf_fund_daily",
        description=(
            "查询 PG etf_fund_daily · 场内 ETF 每日净值 / 规模 / 份额(iFinD 问财单写 · 交易日 19:50 + 次日 08:40 · DEC-230)。"
            " fund_code 可选(6 位 · 不传 = 按日期倒序、同日按 |日收益率| 排,封顶 500 行)· days_back 默认 30 · 最大 365。"
            " 返回 list[dict] 含 snapshot_date / fund_code / fund_name / fund_type(股票型 / 债券型 / 商品型 / 跨境型 / 货币型 ETF)/"
            " unit_nav / cum_nav / daily_change_pct(日收益率 · 百分数)/ fund_scale_yuan(规模 · 元)/"
            " fund_share_wan(份额 · 万份 = 规模 ÷ 单位净值)· snapshot_date DESC。"
            " 🔴 **Δ份额 = 申赎方向**:同一只相邻两个交易日 fund_share_wan 之差 > 0 = 净申购、< 0 = 净赎回;"
            "第 D 天的份额 = 第 D 天收盘后的份额(2025-04-07 / 04-08 汇金放量两天份额当天跳升实证)。"
            " 当晚份额未发布的那一天不会出现(次日 08:40 补上)· 旗舰四档申赎另见证据包 nt 段。"
            " macro-info-comprehensive alt-data ETF 资金风向。"
        ),
    )
    def query_etf_fund_daily_tool(
        fund_code: OptCode = None, days_back: int = 30
    ) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 365))
        cutoff = today_cn() - timedelta(days=days_back)
        out_cols = [
            "snapshot_date",
            "fund_code",
            "fund_name",
            "fund_type",
            "unit_nav",
            "cum_nav",
            "daily_change_pct",
            "fund_scale_yuan",
            "fund_share_wan",
        ]
        select = ", ".join(out_cols[:-1]) + (
            ", CASE WHEN unit_nav > 0 THEN fund_scale_yuan / unit_nav / 10000 END AS fund_share_wan"
        )
        where = ["snapshot_date >= %(cutoff)s"]
        params: dict[str, Any] = {"cutoff": cutoff, "limit": 500}
        if fund_code:
            where.append("fund_code = %(code)s")
            params["code"] = fund_code
        sql = (
            f"SELECT {select} FROM etf_fund_daily WHERE {' AND '.join(where)} "  # noqa: S608 · 列名常量
            f"ORDER BY snapshot_date DESC, ABS(daily_change_pct) DESC NULLS LAST "
            f"LIMIT %(limit)s"
        )
        return _generic_query(sql, params, out_cols)

    @server.tool(
        name="query_macro_leverage",
        description=(
            "查询 PG macro_leverage_yearly · 部门杠杆率 yearly(DEC-070 P4)。 years_back 默认 10 · 最大 25(80 行历史 "
            "2005 起 · 季度)。 数据源 iFinD 经济数据库(国家金融与发展实验室 · 每月 2 日整段重拉)· 居民部门 / 非金融企业 / 政府部门 / 中央政府 / 地方政府。 "
            "cross-market-comprehensive / macro-info-comprehensive 宏观传导 · 杠杆周期判断。 返回 list[dict] 含 "
            "year_date/resident_sector_pct/non_financial_corp_pct/ "
            "government_pct/central_govt_pct/local_govt_pct · ORDER BY year_date DESC。"
        ),
    )
    def query_macro_leverage_tool(years_back: int = 10) -> list[dict[str, Any]]:
        years_back = max(1, min(years_back, 25))
        cols = (
            "year_date, resident_sector_pct, non_financial_corp_pct, "
            "government_pct, central_govt_pct, local_govt_pct"
        )
        # macro_cnbs 季度数据(每年 4 行)· N 年 = N*4 limit
        limit = years_back * 4
        sql = f"SELECT {cols} FROM macro_leverage_yearly ORDER BY year_date DESC LIMIT %(limit)s"
        return _generic_query(sql, {"limit": limit}, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_china_macro",
        description=(
            "查询 PG china_macro_monthly · 中国宏观月度(DEC-070 P4)。 **indicator 必填 · 取值 = 库内 `SELECT "
            "DISTINCT indicator FROM china_macro_monthly` 现取**(区分大小写)· 传错时错误里会**列出当前真有的值**,照它改即可。 "
            "(`#389` · 2026-09-08 起不再有指标白名单;`M2_supply` / `CPI_monthly` 这类旧名库里没有行,查了必空。) ⚠️ "
            "各指标**来源不同,看每行 `source`**:CPI_yoy / PPI_yoy / M2_yoy / GDP_q_yoy = iFinD 经济数据库(`ifind_edb` · DEC-230);"
            "PMI = tushare 单源(DEC-230 §8.2)。 社融增量 social_financing_inc / shibor_1y / LPR_1Y / LPR_5Y / PPI_yearly(PPI 重复行)/ "
            "GDP_yoy(tushare **累计**同比)**已停写并在切换时清出**(用户2026-09-17 · 无流程在用 · 要看联网查)—— 库里若还查得到,"
            "是待清的旧行,别当现值。 🔴 `GDP_q_yoy` 是**当季**同比。 months_back 默认 24 · "
            "最大 120。 cross-market-comprehensive / macro-info-comprehensive 宏观传导链 · 跟 A 股相关性 60-80%。 "
            "返回 list[dict] 含 indicator/report_date/period_date/value/forecast_value/ "
            "previous_value/unit/source · ORDER BY report_date DESC。"
        ),
    )
    def query_china_macro_tool(indicator: str, months_back: int = 24) -> list[dict[str, Any]]:
        # 🔴 白名单从库现取,不硬写(#389)· 硬写的那份与库内**从上线起就不一致**,
        #    而两个方向的错都不报错:不存在的名查了返空、真存在的名被拒。
        valid = {
            str(r["indicator"])
            for r in _query_pg_raw(
                "SELECT DISTINCT indicator FROM china_macro_monthly", {}, ["indicator"]
            )
        }
        if indicator not in valid:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_china_macro",
                root_cause=(
                    f"indicator '{indicator}' 不在库内 · 当前真有的值:{sorted(valid)}"
                    "(本清单从 china_macro_monthly 现取,不是写死的名单)"
                ),
            )
        months_back = max(1, min(months_back, 120))
        cols = (
            "indicator, report_date, period_date, value, forecast_value, "
            "previous_value, unit, source"
        )
        sql = (
            f"SELECT {cols} FROM china_macro_monthly "
            f"WHERE indicator = %(ind)s "
            f"ORDER BY report_date DESC LIMIT %(limit)s"
        )
        return _generic_query(
            sql, {"ind": indicator, "limit": months_back}, [c.strip() for c in cols.split(",")]
        )

    # ────────────────────────────────────────────────────────────
    # DEC-125 · P1/P2/P3 新数据底座消费工具 9 个(2026-06-10 深夜 ·用户拍板全接通)
    # 治"数据入库但 LLM 无消费通道" · 详 docs/decisions/DEC-125-*.md
    # ────────────────────────────────────────────────────────────

    @server.tool(
        name="query_theme_index",
        description=(
            "查询 PG ths_concept_daily(+index/member · iFinD 单写 · DEC-230 D3)· 同花顺概念指数日线 = 题材生命周期量化底座(DEC-125 · "
            "theme-comprehensive 题材生命周期 / theme-comprehensive 轮动速度的硬数据 · 治『题材阶段靠 LLM 印象』)。 三模式:① "
            "theme_name 模糊(如 '人工智能')→ 匹配概念近 days_back 日线(点火/扩散/退潮 用涨幅+换手率序列判)② ts_code 885 码精确 ③ 都不传 "
            "→ 最新日全概念涨幅榜 top limit。 include_members=True 时附 top 成分股(ths_concept_member · 题材→个股映射)。 "
            "返回 list[dict] 含 trade_date/ts_code/name/close/pct_change/vol/turnover_rate (+members: "
            "[{code,con_name}] 仅 include_members)。"
        ),
    )
    def query_theme_index_tool(
        theme_name: str | None = None,
        ts_code: str | None = None,
        days_back: int = 30,
        include_members: bool = False,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 250))
        limit = max(1, min(limit, 200))
        base_cols = "d.trade_date, d.ts_code, i.name, d.close, d.pct_change, d.vol, d.turnover_rate"
        if ts_code or theme_name:
            conds = ["TRUE"]
            params: dict[str, Any] = {"days": days_back}
            if ts_code:
                conds.append("d.ts_code = %(tc)s")
                params["tc"] = ts_code
            if theme_name:
                conds.append("i.name ILIKE %(tn)s")
                params["tn"] = f"%{theme_name}%"
            sql = (
                f"SELECT {base_cols} FROM ths_concept_daily d "
                "LEFT JOIN ths_concept_index i ON i.ts_code = d.ts_code "
                f"WHERE {' AND '.join(conds)} "
                "AND d.trade_date >= (SELECT max(trade_date) FROM ths_concept_daily) - %(days)s::int "
                "ORDER BY d.ts_code, d.trade_date DESC LIMIT 500"
            )
        else:
            sql = (
                f"SELECT {base_cols} FROM ths_concept_daily d "
                "LEFT JOIN ths_concept_index i ON i.ts_code = d.ts_code "
                "WHERE d.trade_date = (SELECT max(trade_date) FROM ths_concept_daily) "
                "AND i.type = 'N' "
                "ORDER BY d.pct_change DESC NULLS LAST LIMIT %(limit)s"
            )
            params = {"limit": limit}
        rows = _generic_query(
            sql,
            params,
            ["trade_date", "ts_code", "name", "close", "pct_change", "vol", "turnover_rate"],
        )
        if include_members and rows:
            codes = sorted({str(r["ts_code"]) for r in rows})[:5]
            msql = (
                "SELECT concept_code, code, con_name FROM ths_concept_member "
                "WHERE concept_code = ANY(%(codes)s) LIMIT 300"
            )
            members = _generic_query(msql, {"codes": codes}, ["concept_code", "code", "con_name"])
            by_cc: dict[str, list[dict[str, Any]]] = {}
            for m in members:
                by_cc.setdefault(str(m["concept_code"]), []).append(
                    {"code": m["code"], "con_name": m["con_name"]}
                )
            for r in rows:
                r["members"] = by_cc.get(str(r["ts_code"]), [])
        return rows

    @server.tool(
        name="query_margin",
        description=(
            "查询 PG margin_summary_daily / margin_detail_daily · 两融杠杆情绪(DEC-125 · "
            "devil-bias-comprehensive 杠杆牛预警 / derivatives-hedging-comprehensive 的数据底座 · T+1 上午发布昨日数据)"
            "。 stock_code 6 位 → 个股两融明细(融资余额 rzye/买入 rzmre/融券 rqye · 个股加杠杆信号: 融资买入占比异动);None → "
            "三所汇总(rzye 融资余额日序列 = 杠杆温度计 · 余额增速>2%/日 = 情绪过热预警)。days_back 默认 30。 返回 list[dict](日期倒序)· "
            "汇总含 exchange_id(SSE/SZSE/BSE)。⚠️ 单位元。"
        ),
    )
    def query_margin_tool(stock_code: OptCode = None, days_back: int = 30) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 250))
        if stock_code:
            cols = "trade_date, code, rzye, rqye, rzmre, rzche, rqmcl, rzrqye"
            sql = (
                f"SELECT {cols} FROM margin_detail_daily WHERE code = %(code)s "
                "ORDER BY trade_date DESC LIMIT %(limit)s"
            )
            params = {"code": stock_code, "limit": days_back}
        else:
            cols = "trade_date, exchange_id, rzye, rzmre, rzche, rqye, rzrqye"
            sql = (
                f"SELECT {cols} FROM margin_summary_daily "
                "ORDER BY trade_date DESC, exchange_id LIMIT %(limit)s"
            )
            params = {"limit": days_back * 3}
        return _generic_query(sql, params, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_broker_recommend",
        description=(
            "查询 PG broker_recommend_monthly · 券商月度金股(DEC-125 · devil-bias-comprehensive 反共识雷达素材)。 ⭐ "
            "语义:候选在 N 家券商金股池 = 卖方共识拥挤(N≥5 反指减分 · 追高风险); 0 覆盖 + 基本面好 = 被忽视早期机会(北极星加分)。 month "
            "YYYYMM(None=最新月)· stock_code 6 位(查该股被几家推荐 + 哪些券商)· 都不传 → 最新月按推荐家数倒序聚合 top 30。 "
            "返回:stock_code 模式 [{month,broker,code,stock_name}] · 聚合模式 "
            "[{month,code,stock_name,broker_count,brokers}]。"
        ),
    )
    def query_broker_recommend_tool(
        month: str | None = None, stock_code: OptCode = None
    ) -> list[dict[str, Any]]:
        if stock_code:
            cols = "month, broker, code, stock_name"
            conds, params = ["code = %(code)s"], {"code": stock_code}
            if month:
                conds.append("month = %(m)s")
                params["m"] = month
            sql = (
                f"SELECT {cols} FROM broker_recommend_monthly WHERE {' AND '.join(conds)} "
                "ORDER BY month DESC LIMIT 100"
            )
            return _generic_query(sql, params, [c.strip() for c in cols.split(",")])
        params = {}
        if month:
            mcond = "month = %(m)s"
            params["m"] = month
        else:
            mcond = "month = (SELECT max(month) FROM broker_recommend_monthly)"
        sql = (
            "SELECT month, code, max(stock_name) AS stock_name, COUNT(DISTINCT broker) AS broker_count, "
            "string_agg(DISTINCT broker, '/') AS brokers "
            f"FROM broker_recommend_monthly WHERE {mcond} "
            "GROUP BY month, code ORDER BY broker_count DESC LIMIT 30"
        )
        return _generic_query(
            sql, params, ["month", "code", "stock_name", "broker_count", "brokers"]
        )

    @server.tool(
        name="query_hot_keywords",
        description=(
            "查询 PG hot_keywords_daily · 东财个股热搜概念热度(19:52 `hot_keywords_daily` job 落表 · 宇宙 = 持仓 → 候选面 → "
            "主线龙头 ≤120 只 · DEC-261 F1 弱手接盘度第 ④ 件)· 🔴 DEC-265(2026-10-03)起替代已退役 alt-data 的 "
            "`get_xueqiu_hot_keywords` 现抓(同一东财接口 · 退役源一律「job 落表 + PG 读口」)。"
            " stock_code 6 位(可选 · 查个股各概念热度史)· trade_date(None=最新)· limit 默认 100(上限 500)。"
            " 返回 trade_date/code/concept_code/concept_name/hot/snapshot_ts(热度倒序)。空 = 该票不在当日宇宙(非故障)。"
        ),
    )
    def query_hot_keywords_tool(
        stock_code: OptCode = None,
        trade_date: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 500))
        cols = "trade_date, code, concept_code, concept_name, hot, snapshot_ts"
        conds: list[str] = ["TRUE"]
        params: dict[str, Any] = {"limit": limit}
        if stock_code:
            conds.append("code = %(code)s")
            params["code"] = stock_code
        if trade_date:
            conds.append("trade_date = %(d)s")
            params["d"] = trade_date
        elif not stock_code:
            conds.append("trade_date = (SELECT max(trade_date) FROM hot_keywords_daily)")
        sql = (
            f"SELECT {cols} FROM hot_keywords_daily WHERE {' AND '.join(conds)} "
            "ORDER BY trade_date DESC, hot DESC NULLS LAST LIMIT %(limit)s"
        )
        return _generic_query(sql, params, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_hot_rank",
        description=(
            "查询 PG hot_rank_daily · 同花顺个股人气榜(iFinD 问财『热门5000股票』· 17:15 日更 · DEC-152 起 · DEC-230 单源)。"
            " ⭐ 反向语义:首次上榜=题材点火信号;高位持续霸榜(rank≤10 连续 ≥3 日)=散户过热反指。"
            " stock_code(查个股上榜史)· trade_date(None=最新)· limit 默认 50(上限 300)·"
            " market 只剩 'ths'(同花顺人气 · 唯一源)。"
            " 返回 trade_date/market/data_type/ts_code/ts_name/hot_rank(热度排名名次)/pct_change/hot(个股热度值)"
            "/concept/rank_reason(iFinD 行只有名次与热度值,后三列为空)。"
            " 🔴 东财人气榜(`market='dc'`)**已退役,不是坏掉的活源**:全库只有 2026-06-10 / 06-17 两天、1,400 行"
            "(tushare `dc_hot` 40203 失权 · DEC-152)· 连同 tushare 多榜单段随 DEC-230 切换清出;"
            "DEC-230 免费源切换后本表 `dc` 行不会再长;🆕 **2026-10-14 起东财人气榜另表 `hot_rank_em_daily`**"
            "(DEC-287 F-3 · W2-5 · 17:16 盘后时点榜 · 读方 = 证据包 ■情绪行 / D0 拥挤读数 / 就绪包「盘中人气 · 东财」)"
            "—— 本工具只读同花顺;两套榜名次不互换(10-14 同刻前 100 重合 72 · Spearman 0.754)。"
            " 盘中同一榜单(同花顺)的实时现抓 alt-data `get_thsindex_popularity` 已随 DEC-265 退役,本表 17:15 日更即唯一读口。"
        ),
    )
    def query_hot_rank_tool(
        stock_code: OptCode = None,
        market: str | None = None,
        trade_date: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 300))
        cols = (
            "trade_date, market, data_type, ts_code, ts_name, hot_rank, pct_change, "
            "hot, concept, rank_reason"
        )
        conds: list[str] = ["TRUE"]
        params: dict[str, Any] = {"limit": limit}
        if stock_code:
            conds.append("ts_code = %(code)s")
            params["code"] = stock_code
        elif trade_date:
            conds.append("trade_date = %(d)s")
            params["d"] = trade_date
        else:
            conds.append("trade_date = (SELECT max(trade_date) FROM hot_rank_daily)")
        if market:
            conds.append("market = %(mk)s")
            params["mk"] = market
        sql = (
            f"SELECT {cols} FROM hot_rank_daily WHERE {' AND '.join(conds)} "
            "ORDER BY trade_date DESC, hot_rank ASC LIMIT %(limit)s"
        )
        return _generic_query(sql, params, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_earnings_express",
        description=(
            "查询 PG earnings_express · 业绩快报(DEC-125 · 北极星业绩兑现链三级:预告 forecast "
            "[query_earnings_forecast] → ⭐快报 express[本表 · 有真实数 · 比预告硬比正式财报早] → "
            "正式财报[query_financial_statements])· 业绩兑现维度必查。 stock_code 6 位(可选)· days_back 公告日回看默认 90。 "
            "返回 ann_date/code/end_date/revenue/n_income/diluted_eps/diluted_roe/ "
            "yoy_net_profit/perf_summary(公告日倒序)。空 = 窗口内无快报(非故障 · 快报集中在 1-2 月/7-8 月)。"
            " 🔴 **`yoy_net_profit` 不是同比增速,是「去年同期修正后净利润」的金额(元)**(tushare `express.yoy_net_profit` 原义 · 表的 PG 列注释写「净利同比 %」是错的 · 2026-10-31 数据彻查订正):"
            "000028 2026Q3 n_income 9.52 亿 / yoy_net_profit 9.57 亿 ⇒ 同比约 −0.5%;要同比自算 (n_income ÷ yoy_net_profit − 1) × 100,分母 ≤ 0 不算。"
        ),
    )
    def query_earnings_express_tool(
        stock_code: OptCode = None, days_back: int = 90
    ) -> list[dict[str, Any]]:
        days_back = max(1, min(days_back, 730))
        cols = (
            "ann_date, code, end_date, revenue, n_income, diluted_eps, diluted_roe, "
            "yoy_net_profit, perf_summary"
        )
        conds = ["ann_date >= CURRENT_DATE - %(days)s::int"]
        params: dict[str, Any] = {"days": days_back}
        if stock_code:
            conds.append("code = %(code)s")
            params["code"] = stock_code
        sql = (
            f"SELECT {cols} FROM earnings_express WHERE {' AND '.join(conds)} "
            "ORDER BY ann_date DESC LIMIT 200"
        )
        return _generic_query(sql, params, [c.strip() for c in cols.split(",")])

    @server.tool(
        name="query_stk_surv",
        description=(
            "查询 PG stk_surv_records · 机构调研记录(DEC-125 · tushare stk_surv 源 ·"
            " 与 query_institution_survey[akshare 源]互为双源 · 字段更细:接待机构/方式/类型)。"
            " ⭐ 用途:调研热度=机构关注度早期信号(90 天 0 调研+基本面好=被忽视;调研密集+股价未动"
            " =建仓前调研);org_type 含基金/券商/保险分布。"
            " stock_code 6 位必填 · days_back 默认 90。"
            " 返回 surv_date/code/stock_name/rece_org/org_type/rece_mode/rece_place(调研日倒序)。"
        ),
    )
    def query_stk_surv_tool(stock_code: Code, days_back: int = 90) -> list[dict[str, Any]]:
        if not stock_code or len(stock_code) != 6:
            raise MCPServerError(
                component="mcp/query-intraday",
                operation="validate_stk_surv",
                root_cause="stock_code must be 6 digits",
            )
        days_back = max(1, min(days_back, 730))
        cols = "surv_date, code, stock_name, rece_org, org_type, rece_mode, rece_place"
        sql = (
            f"SELECT {cols} FROM stk_surv_records WHERE code = %(code)s "
            "AND surv_date >= CURRENT_DATE - %(days)s::int "
            "ORDER BY surv_date DESC LIMIT 200"
        )
        return _generic_query(
            sql, {"code": stock_code, "days": days_back}, [c.strip() for c in cols.split(",")]
        )

    return server


def main() -> None:
    """stdio CLI entry · 跟既有 15 server 同款."""
    build_query_intraday_server().run("stdio")


if __name__ == "__main__":
    main()
