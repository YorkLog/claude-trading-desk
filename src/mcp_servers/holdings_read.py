"""holdings-read-mcp · DEC-067 Phase 1.3 持仓读取 MCP Server(2026-05-11 ship)

钦定真核(防回归铁律 11):
- DEC-067 钦定 Phase 1.3 真治本(audit 漏洞 #6 · skill-40/41/43/62/61 真触发缺位)
- master_plan_v2.md 第 16.1 节 钦定 stdio MCP(系统侧 · 跟既有 14 同款)
- holdings + candidate_pool schema:0002_holdings_candidate(2026-04-26 ship)
- 真核读 only · 写真核走 业务侧脚本(不在本 MCP 范围)

真核功能:
- list_active_holdings() → list[dict] · 当前活跃持仓(closed_at IS NULL)
- get_holding(code) → dict | None · 单股持仓详情(含 cost_basis_history JSONB)
- list_candidate_pool(source?) → list[dict] · 候选池(removed_at IS NULL · 可按 source filter)
- list_early_candidates() → list[dict] · 早期标候选(直读 v_candidate_pool_early view · DEC-109 Phase 0)
- get_holdings_summary() → dict · 总仓位 + 平均盈亏% + 持仓家数 + 行业分布(简单统计)

DEC-109 Phase 0 接通断链(2026-06-02):
- v8 alembic 0025 建了 candidate_pool.entry_stage/early_signals + v_candidate_pool_early view,
  r1_early_discovery 每工作日 19:30 真写早期候选(真库 43 行),但读路径全断:
  ① list_candidate_pool SELECT 不暴露 entry_stage/early_signals(写得进查不出)
  ② 全仓 0 MCP 读 v_candidate_pool_early(11 处 SKILL spec "扫 view" 是死指令 · Cowork LLM 无裸 SQL)
- 治本:扩 list_candidate_pool 返早期字段 + 新建 list_early_candidates 直读 view(1:1 暴露)。
- 不碰 schema/migration(列与 view 0025 已建)· 铁律 33 不触发(零 ADD COLUMN)。

跟既有 14 MCP server 同款风格:
- src.mcp_shared.make_mcp_server / wrap_data_source_error
- @server.tool 注册业务 + health_ping
- src.core.exceptions.MCPServerError 错误标准化
- src.core.secrets.get_secret 读 pg_password(env.py 同款)

错误处理(DEC-008):
- pydantic ValidationError → MCPServerError("validation_error" component)
- psycopg Error → MCPServerError("pg_query_error" component)
"""

from __future__ import annotations

import decimal as _decimal
import json
import os
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

import psycopg
from mcp.server.fastmcp import FastMCP
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, ValidationError

# `#768` · 出场质量门槛与「新周期」起点印进 MCP description(数字只住在 winrate_verdict 一处 · 铁律 40.3 #4)
from src.analytics.winrate_verdict import (
    EXIT_QUALITY_MIN_NEW_CYCLES,
    EXIT_QUALITY_NEW_CYCLE_SINCE,
)
from src.core.exceptions import MCPServerError, SecretMissingError
from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.db.accounts import MAIN_ACCOUNT, apply_derived_position_size

# DEC-215 §1.4 · 来源标签的文案与口径生效日走 holdings 单一生成口(五个读方不许各拼一份)
from src.db.holdings import ORIGIN_BASIS_SINCE, origin_label

# v6-C(2026-08-27):STALLED_DOSSIER_SQL / URGENT_* / IN_PROGRESS_TIMEOUT_HOURS 随
# dossier_stalled 检测退役不再 import(dossier_queue 恒空 · watchdog 接管)
from src.db.pending_rulings import (
    DEAD_LEG_LEDGER_SQL,
    DEAD_LEG_PLANS_SQL,
    JUDGE_ONLY_KEYS,
    LEDGER_CHECKS,
    PENDING_RULINGS_SQL,
    PLAN_NON_TERMINAL_STATUS,
    PLAN_SELL_SIDES,
    QUEUED_LEDGER_CHECKS,
    SELL_SIDE_ACTIONS,
    STUCK_PLANS_SQL,
    is_ruling_discharged,
    ledger_check_sql,
)
from src.mcp_servers._code_param import Code, CodeList, OptCode, OptCodeList
from src.mcp_shared import make_mcp_server

logger = get_logger("mcp")


# ────────────────────────────────────────────────────────────
# 1 · enum 钦定(对齐 candidate_pool.source schema)
# ────────────────────────────────────────────────────────────

CandidateSourceLiteral = Literal[
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    # DEC-085 v8 P1-4(2026-05-29 上线后审计修)· 对齐 candidate_pool._VALID_SOURCES + record_decision.py
    # 真因:DEC-085 §5.5 #4 修了 record_decision + candidate_pool 到 8 值 · 漏改本 read 路径 Literal
    # → list_candidate_pool(source='user_self'/'r1_early'/...) pydantic 拒(库里真有 user_self)
    "r1_early",
    "sunday_briefing",
    "narrative_radar",  # 历史 source 枚举(任务已退役 · 库里真有行 · 读侧合法性保留)
    "earnings_pivot",
    # DEC-112 批5.5(2026-06-03)· 产业方向扫链(历史欠账补登 2026-06-12 · 库里真有此 source)
    "industry_chain",
    # DEC-128 A3(2026-06-12)· r1_leader 龙头通道(五层对齐 0075)
    "leader_channel",
    # DEC-150(2026-06-24)· 盘中催化打板 sleeve 来源(五层对齐 0087)
    "intraday_catalyst",
    # DEC-158 C4(2026-07-04)· 池外脚印高分自动发现通道(五层对齐 0091)
    "footprint_discovery",
    # DEC-233(2026-09-19)候选面第一项 = 市场主线龙头 / 卡位 / 强候选 · `#749` ① 五层对齐 0256(2026-09-23)
    "market_mainline",
]


# ────────────────────────────────────────────────────────────
# 2 · pydantic 输入校验
# ────────────────────────────────────────────────────────────


class GetHoldingInput(BaseModel):
    """get_holding 真核输入."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        description="股票代码 6 位纯数字(如 600519)",
    )


class ListCandidateInput(BaseModel):
    """list_candidate_pool 真核输入."""

    model_config = ConfigDict(extra="forbid")

    source: CandidateSourceLiteral | None = Field(
        None,
        description=(
            # 🔴 别在这里再抄一份 source 名单(`pending_work #538`)· 合法值的单一真相 =
            #    `CandidateSourceLiteral`,pydantic 直接按它校验。旧文案抄的那一份里
            #    `证据包异动筛` **根本不在 Literal 中** ⇒ 传它不是返空,是**校验失败报错**。
            "filter source · 合法值以 `CandidateSourceLiteral` 为准(pydantic 按它校验)· "
            "仍在写入的四个 = system / footprint_discovery / industry_chain / user_self · "
            "其余为历史 source(读侧合法性保留 · 不会有新增)· None 真核全部"
        ),
    )
    exclude_sources: list[CandidateSourceLiteral] | None = Field(
        None,
        description=(
            "排除指定 source(代码层 SQL 排除 · DEC-150 N1)· 如 ['intraday_catalyst'] 把打板 sleeve "
            "候选挡在主仓读外 · 与 source 可并用(AND)· None/空=不排除"
        ),
    )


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
            component="mcp/holdings-read",
            operation="build_pg_conn",
            root_cause=f"pg_password 真核 keyring/env 缺失: {e}",
        ) from e

    return f"host={pg_host} port={pg_port} dbname={pg_db} user={pg_user} password={pg_password}"


def _desk_block_meta(build: Any) -> dict[str, Any]:
    """W1b(2026-11-23):三个白天高频读口的块级元信息 —— `build(now)` 算一份;算不出只回一句原因,不拖垮读口."""
    from src.core.time_utils import now_cn

    try:
        return dict(build(now_cn()))
    except Exception as e:  # noqa: BLE001 · 元信息是附加读数 · 失败如实标、读口照返
        logger.warning(f"holdings_read · 块级元信息算不出 · {type(e).__name__}: {e!s:.120}")
        return {"_error": f"块级元信息算不出({type(e).__name__})· 各块数据照返,陈旧与否未判"}


def _row_to_dict(row: tuple, columns: list[str]) -> dict[str, Any]:
    """psycopg row → dict · 含 datetime ISO 序列化 + Numeric → float."""
    out: dict[str, Any] = {}
    for col, val in zip(columns, row, strict=False):
        if isinstance(val, datetime) or hasattr(val, "isoformat"):
            out[col] = val.isoformat()
        elif hasattr(val, "real") and not isinstance(val, (int, bool)):
            # Decimal → float(用于 JSON 序列化兼容性)
            out[col] = float(val)
        else:
            out[col] = val
    return out


def _derive_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """DEC-132 Phase 2 C2b(2026-06-15)· position_size 读时派生(市值÷账户权益)。

    用 SELECT 带出的 account_cash(每行同账户同值)按账户派生真占比 ·
    cash 为 NULL(当前生产态)→ 全 fallback(position_size 保持列里 quantity_pct · 零行为变化)。
    派生后去掉内部 account_cash 字段(不外泄给 LLM · 只留 position_size_basis 标记派生/回退)。
    rows 必须是同一次查询的完整账户集合(apply_derived 按账户 Σ 市值算权益 · 单账户全集才准)。
    """
    cash_by_account: dict[str, Any] = {}
    for r in rows:
        cash_by_account.setdefault(str(r.get("account_id") or MAIN_ACCOUNT), r.get("account_cash"))
    derived = apply_derived_position_size(rows, cash_by_account)
    for r in derived:
        r.pop("account_cash", None)  # 内部派生用 · 不外泄
        _apply_t1_share_quota(r)
    return derived


def _apply_t1_share_quota(r: dict[str, Any]) -> None:
    """`#752`(2026-09-23)· T+1 读侧改**份额口径**,与 `close_trigger` / `trigger_scan` 的 `t1_sell_quota` 同一判据.

    旧 SQL 口径 `last_buy_date = today ⇒ BLOCKED_SAME_DAY_BUY` 是整仓级:今日加仓 N 股会让 XXXXXX 全部
    N 股在读侧标「今日不可卖」,而执行卡按份额放行 N 股 —— 同一只票两张面孔。
    判据本体 = `holdings.locked_shares_today`(不在这里另写一份);股数缺 ⇒ 保留 SQL 的整仓口径兜底并标注。
    新增键:`t1_sellable_shares` / `t1_locked_shares` / `t1_basis`('shares' | 'position_fallback')。
    """
    from src.db.holdings import locked_shares_today

    held = r.get("quantity_shares")
    entries = r.get("cost_basis_history")
    if isinstance(entries, str):
        try:
            entries = json.loads(entries)
        except (TypeError, ValueError):
            entries = None
    try:
        locked = locked_shares_today(list(entries or []))
    except Exception:  # noqa: BLE001 · 判不出 ⇒ 整仓口径兜底
        locked = None
    if held is None or locked is None:
        r["t1_basis"] = "position_fallback"
        r["t1_sellable_shares"] = None
        r["t1_locked_shares"] = (
            None if locked is None else (None if locked == float("inf") else locked)
        )
        return
    held_f = float(held)
    sellable = 0.0 if locked == float("inf") else max(0.0, held_f - float(locked))
    r["t1_basis"] = "shares"
    r["t1_sellable_shares"] = sellable
    r["t1_locked_shares"] = None if locked == float("inf") else float(locked)
    if sellable <= 0:
        r["t1_status"] = "BLOCKED_SAME_DAY_BUY"
    elif locked and locked > 0:
        r["t1_status"] = "PARTIAL_SELLABLE"
    else:
        r["t1_status"] = "CAN_SELL_TODAY"


# ⚠️ DEC-173(2026-08-08)· 展示层口径注记 · **凡返回三口径的地方必须原样带上**
_PNL_BASIS_NOTE = (
    "口径:pnl_pct/pnl_pct_wac=**未实现浮动盈亏**(当前持仓 WAC 对现价 · 反死扛/反贪婪四档"
    "与 kill 价位比对**仍读这一个**,「浮亏/浮盈」按定义就是未实现)· "
    "pnl_pct_net=**本周期累计**((市值+已回笼−已投入)÷已投入 · 含已实现)· "
    "lifetime_realized_pnl=跨全部周期已实现累计。"
    "⚠️ 三者均**不含手续费/印花税/分红/滑点**(用户2026-08-08 授权简化 · 与券商实际有"
    "已知小偏差 · A 股双边约 0.1-0.3%)—— 不是精确账,不得当对账依据。"
)


def _guard_view(row_dict: dict[str, Any]) -> dict[str, Any]:
    """⚠️ DEC-173 §4.3 连带必办项 · 「保护位已击穿 · 无腿在位」主动上报的真值来源.

    hard ratchet(击穿后不再重挂)让「无保护」成为**常态分支**,而无保护是看不见的 ——
    ISSUE-15(某股 14% 仓零保护)正是这么漏掉的。故读侧必须把它变成一个字段:

    - `not_applicable` · core / t1 轨(拍板17 边界:core 动态估值退出不提损 · t1 走打板 ebb)
    - `armed`          · 有 armed 保护腿(value = guard_armed_value)
    - `breached_no_leg`· ⚠️ **保护位被击穿且未重挂**(hard ratchet 生效态)→ 段1 必办
    - `never_armed`    · 本周期从未武装过(新建仓当日 / 数据缺 · 19:05 后仍为此值才异常)
    """
    horizon = row_dict.get("holding_horizon")
    armed = row_dict.get("guard_armed_value")
    floor = row_dict.get("guard_ratchet_floor")
    fired_at = row_dict.get("guard_last_fired_at")
    if horizon in ("core", "t1"):
        status = "not_applicable"
    elif armed is not None:
        status = "armed"
    elif floor is not None:
        status = "breached_no_leg"
    else:
        status = "never_armed"
    return {
        "status": status,
        "armed_value": armed,
        "ratchet_floor": floor,
        "last_fired_at": fired_at,
        "note": (
            "⚠️ **position_guard 动态保护位**已击穿且按 hard ratchet 不再重挂(DEC-173 §4.3)"
            "—— 该仓的 **A 层机器 trailing 腿**缺位,风控责任整段落在当晚夜链庭段 A(持仓法庭):"
            "本轮必须出终态(重挂更低位需显式裁决 / 减仓 / 认定不需保护)。"
            "🔴 **本字段只描述 A 层,不是整仓结论** —— B 层(庭裁 kill 线 / court 条件退出腿)"
            "是否在位请读 `trigger_ledger`;整仓有没有保护由 `query_pending_rulings` 的 "
            "`guard_breached_no_leg` 判(它 2026-08-30 起查全 armer 面)。"
            "上一轮正是把这一行当整仓结论读,写出「裸奔 9 个交易日」而实际两仓都有 armed 保护腿。"
            if status == "breached_no_leg"
            else (
                "core 轨不适用动态保护(拍板17:动态估值退出 · 绝不因涨多提损砍仓);t1 走打板 ebb 监控"
                if status == "not_applicable"
                else None
            )
        ),
    }


# ⚠️ DEC-215 §1.4 钦定(2026-09-03 · PLAN 6.9)· 持仓来源标签 —— 重大变更需用户当场拍板
# 病灶:一只持仓是**系统建议的**还是 **用户自己买的**,此前没有任何地方答得出来 ⇒
#   证据包「真实赔率」把 26 个周期(100% 自主成交)当系统赔率印。
# 🔴 **kill / guard / 信封对 origin 盲,origin 只进归因面**(DEC-215 §1.4 spec 硬句):
#   标签一出现,「那是用户自己买的」会成为**不裁的理由** —— 这几个字段只许上卡面与归因,
#   任何闸的输入里出现它们都是违约。
# 详见 docs/decisions/DEC-215-denominator-and-holding-origin-2026-09-03.md
_ORIGIN_SQL = """
SELECT account_id, code, origin, system_share, user_share, n_entries, unlinked_n, weight_basis
FROM v_holding_origin
"""


def _attach_origin(conn: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给每行挂 `origin` / `system_share` / `origin_label`(读 `v_holding_origin`).

    🔴 **独立一条查询,不并进主 SELECT** —— 并进去就意味着「视图缺位 ⇒ 整个持仓读方 500」。
    来源标签缺位只该让卡面少一个标(退化成 `[来源未算]`),不该让法庭读不到持仓(红线 9)。
    """
    if not rows:
        return rows
    origin_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    try:
        with conn.cursor() as cur:
            cur.execute(_ORIGIN_SQL)
            cols = [d[0] for d in cur.description]
            for raw in cur.fetchall():
                d = _row_to_dict(raw, cols)
                origin_by_key[(str(d.get("account_id")), str(d.get("code")))] = d
    except Exception as e:  # noqa: BLE001 · 见 docstring 红线 9
        logger.warning(
            f"holdings_read · v_holding_origin 读取失败 · {type(e).__name__}: {e} · "
            "本次持仓行标 [来源未算](缺位如实,不猜成自主)"
        )
    for r in rows:
        key = (str(r.get("account_id") or MAIN_ACCOUNT), str(r.get("code")))
        o = origin_by_key.get(key) or {}
        r["origin"] = o.get("origin")
        r["system_share"] = o.get("system_share")
        r["user_share"] = o.get("user_share")
        r["origin_unlinked_n"] = o.get("unlinked_n")
        r["origin_weight_basis"] = o.get("weight_basis")
        r["origin_basis_since"] = ORIGIN_BASIS_SINCE
        r["origin_label"] = origin_label(o.get("origin"), o.get("system_share"))
    return rows


def _holding_with_pnl(row_dict: dict[str, Any]) -> dict[str, Any]:
    """加 pnl 三口径 + 保护腿状态 · DEC-078(2026-05-23)+ **DEC-173 ISSUE-D/G**(2026-08-08).

    `pnl_pct`(旧字段 · 语义不变 · 下游零改动):按 direction 分长短的**未实现**浮动盈亏
    - long  · (current/cost - 1) * 100 · 价格涨 = 多头浮盈
    - short · (cost/current - 1) * 100 · 价格跌 = 空头浮盈(反向)

    ⚠️ DEC-173 新增三口径(ISSUE-D):WAC 卖出不回流成本池 ⇒ 已实现亏损被从成本池抹掉
    (XXXXXX 某股:系统 N / 真实 N / 差 N 元 = 历次减仓已实现亏损总额)。
    - `pnl_pct_wac`  = `pnl_pct` 别名(**未实现**口径 · 保留)
    - `pnl_pct_net`  = (市值 − 净投入) ÷ 净投入 × 100(净投入 = 已投入 − 已回笼 · **本周期累计**)
    - `realized_pnl` / `unrealized_pnl` 绝对额 · `lifetime_realized_pnl` 跨周期累计(ISSUE-G)

    ⚠️ **口径归属钦定(DEC-173 · 防上线当天一轮假警报)**:反死扛四档(−10/−15/−20/−25%)、
    反贪婪四档(+20/+50/+100/+200%)、各仓 kill 价位比对 **一律仍读未实现口径**(`pnl_pct`),
    **不改档不改值**。理由不是怕麻烦:「浮亏 / 浮盈」按定义就是**未实现**,把已实现亏损塞进
    「浮亏」是类别错误 —— 某股换口径当天就会从 N 跳到 N 直接穿 −25% 档,
    而那 28.7 万早在 7 月就已发生、不是新回撤。`pnl_pct_net` 回答的是另一个问题
    (「这一轮我到底赚了亏了多少」),它是**展示层默认数**与复盘输入,**不是任何闸门的输入**。

    `ledger_gap_n > 0` ⇒ 本周期有成交缺股数/价无法入账 → `pnl_pct_net` 置 None 并标注
    (诚实缺省 · 绝不用反推值冒充真值 —— 反推正是 ISSUE-D 的病根)。
    """
    cost = row_dict.get("cost_price")
    current = row_dict.get("current_price")
    direction = row_dict.get("direction") or "long"
    if cost is not None and current is not None and cost > 0 and current > 0:
        if direction == "short":
            row_dict["pnl_pct"] = round((cost / current - 1) * 100, 2)
        else:
            row_dict["pnl_pct"] = round((current / cost - 1) * 100, 2)
    else:
        row_dict["pnl_pct"] = None
    row_dict["pnl_pct_wac"] = row_dict["pnl_pct"]

    invested = float(row_dict.get("total_invested") or 0.0)
    recovered = float(row_dict.get("total_recovered") or 0.0)
    realized = float(row_dict.get("realized_pnl") or 0.0)
    gap_n = int(row_dict.get("ledger_gap_n") or 0)
    shares = row_dict.get("quantity_shares")
    mkt = (
        float(current) * float(shares)
        if (current is not None and shares is not None and current > 0)
        else None
    )
    net_invested = invested - recovered
    row_dict["market_value"] = round(mkt, 2) if mkt is not None else None
    row_dict["net_invested"] = round(net_invested, 2) if invested > 0 else None
    row_dict["unrealized_pnl"] = (
        round(mkt - (float(cost) * float(shares)), 2)
        if (mkt is not None and cost is not None and shares is not None)
        else None
    )
    if invested > 0 and mkt is not None and gap_n == 0 and net_invested > 0:
        row_dict["pnl_pct_net"] = round((mkt - net_invested) / net_invested * 100, 2)
    else:
        row_dict["pnl_pct_net"] = None
    archived = float(row_dict.get("archived_realized_pnl") or 0.0)
    row_dict["lifetime_realized_pnl"] = round(realized + archived, 2)
    cycle_seq = int(row_dict.get("cycle_seq") or 1)
    archived_n = int(row_dict.get("archived_cycles") or 0)
    row_dict["cross_cycle"] = bool(cycle_seq > 1 or abs(archived) > 0.005)
    if not row_dict["cross_cycle"]:
        row_dict["lifetime_note"] = None
        row_dict["lifetime_complete"] = True
    else:
        cur_txt = (
            f"{row_dict['pnl_pct']:+.2f}%" if row_dict.get("pnl_pct") is not None else "不可用"
        )
        archived_gap = int(row_dict.get("archived_gap_n") or 0)
        complete = archived_n >= cycle_seq - 1 and archived_gap == 0
        row_dict["lifetime_complete"] = complete
        if complete:
            row_dict["lifetime_note"] = (
                f"⚠️ 跨周期票(第 {cycle_seq} 个持仓周期 · 前序周期已归档已实现 {archived:+,.0f} 元)"
                f":**本周期浮亏 {cur_txt} / 全周期累计已实现 "
                f"{row_dict['lifetime_realized_pnl']:+,.0f} 元** —— 两个数必须并列念。"
                f"本周期成本是上次全清后重建的,浮亏档已被重置,只念本周期会系统性低估"
                f"这只票的真实累计损益(ISSUE-24)。"
            )
        else:
            row_dict["lifetime_note"] = (
                f"⚠️ 跨周期票(第 {cycle_seq} 个持仓周期)但**前序周期账不全**"
                f"(应有 {cycle_seq - 1} 个归档周期 · 实有 {archived_n} 个 · "
                f"归档周期缺账笔数 {archived_gap})⇒ "
                f"**全周期累计不可用,禁把 {row_dict['lifetime_realized_pnl']:+,.0f} 当累计真值念**"
                f"(缺的那几段是未知不是 0)。本周期浮亏 {cur_txt} 可用;"
                f"要「这只票总共亏多少」请人工翻 decisions + cost_basis_history(ISSUE-24 / ISSUE-G)。"
            )
    row_dict["ledger_complete"] = bool(invested > 0 and gap_n == 0)
    row_dict["pnl_basis_note"] = _PNL_BASIS_NOTE + (
        f" ⚠️ 本仓 ledger_gap_n={gap_n}(有成交无法入账)⇒ pnl_pct_net 不可用,只看未实现口径。"
        if gap_n > 0
        else (
            " ⚠️ 本仓 total_invested=0(0115 前建仓且未回填)⇒ 累计口径不可用。"
            if invested <= 0
            else (
                " ⚠️ 净投入 ≤0(已回笼超过投入 = 在用赚来的钱持有)⇒ 累计比率无意义,看绝对额。"
                if net_invested <= 0
                else ""
            )
        )
    )
    row_dict["guard"] = _guard_view(row_dict)
    return row_dict


def _guard_laterals_sql(h: str) -> str:
    """A 层保护腿汇总的两段 LATERAL(`win` 周期窗 + `guard` 汇总)· 本文件三个读口共用一份(`h` = holdings 表别名).

    ⚠️ 棘轮地板窗口起点必须与 `src/fetch/position_guard.py` **逐字同口径**:
       max(本周期建仓日, 持有期内最近除权日)。两处给出不同的地板 = 「同一个数两处权威定义」
       (工具说 268.51 / job 说 205.43,法庭无从判断哪个是尺子)。
    🔴 2026-10-27(`#1018`):原来三个读口各抄一份,`_guard_downgraded_rows` 那份漏了窗 ⇒
       XXXXXX 报 A 层 N(07-04 上一持仓周期的腿 #137)而 `list_active_holdings` 报 N
       (本周期 07-28 起最高 #1380),庭段 A 不知该引哪个 ⇒ 收成一份,三处都调它。
    """
    return f"""
LEFT JOIN LATERAL (
    SELECT GREATEST(
        COALESCE({h}.cycle_opened_at, {h}.first_added_at),
        COALESCE((
            SELECT to_timestamp(max(de.ex_date), 'YYYYMMDD')
            FROM dividend_events de
            WHERE de.code = {h}.code AND de.ex_date IS NOT NULL
              AND to_timestamp(de.ex_date, 'YYYYMMDD')
                  BETWEEN COALESCE({h}.cycle_opened_at, {h}.first_added_at) AND now()
        ), COALESCE({h}.cycle_opened_at, {h}.first_added_at))
    ) AS since
) win ON TRUE
LEFT JOIN LATERAL (
    SELECT
        MAX(tl.value) FILTER (WHERE tl.status = 'armed') AS armed_value,
        MAX(tl.fired_at) FILTER (WHERE tl.status = 'fired') AS last_fired_at,
        MAX(tl.value) FILTER (WHERE tl.status <> 'disarmed') AS ratchet_floor
    FROM trigger_ledger tl
    WHERE tl.code = {h}.code
      AND tl.armed_by = 'position_guard'
      AND tl.value IS NOT NULL
      AND tl.armed_at >= win.since
) guard ON TRUE
"""


_V8_HOLDINGS_SELECT_BASE = """
SELECT
    holdings.code,
    holdings.cost_price,
    holdings.current_price,
    holdings.high_price,
    -- DEC-215 §1.3 · 列改名 `position_size` → `intent_pct`。这里读的是**派生的输入**
    -- (cash/股数缺时的 fallback 意图值),`_derive_rows` 随后把它派生成真占比;
    -- 保留 python 侧键名 `position_size` 是因为 `accounts.apply_derived_position_size`
    -- 的接口就叫这个 —— 键名统一改属另一步,不在本单文件集内。
    holdings.intent_pct AS position_size,
    holdings.account_id,
    holdings.cost_basis_history,
    holdings.first_added_at,
    holdings.last_updated_at,
    holdings.closed_at,
    holdings.direction,
    holdings.short_notional,
    holdings.last_buy_date,
    holdings.holding_horizon,
    CASE
        WHEN holdings.last_buy_date IS NULL THEN 'UNKNOWN'
        WHEN holdings.last_buy_date < CURRENT_DATE THEN 'CAN_SELL_TODAY'
        WHEN holdings.last_buy_date = CURRENT_DATE THEN 'BLOCKED_SAME_DAY_BUY'
        ELSE 'UNKNOWN'
    END AS t1_status,
    COALESCE(stocks.name, holdings.name) AS name,
    holdings.name AS holdings_name,
    dq_latest.pe_ttm AS latest_pe_ttm,
    dq_latest.mcap_yi AS latest_mcap_yi,
    -- ⚠️ DEC-085 v8 Step 25 审计(P2):自然日(含周末/节假日)· 非交易日 · 仅作 reconcile 提醒粗粒度
    EXTRACT(DAY FROM (NOW() - holdings.last_updated_at))::int AS reconcile_stale_days,
    -- DEC-132 Phase 2 C2b(2026-06-15)· 真实持股数 + 账户现金底(读时派生 position_size 用 · 见下方 _derive_rows)
    holdings.quantity_shares,
    acc.cash AS account_cash,
    -- ⚠️ DEC-173 ISSUE-D/G(2026-08-08)· 账本三口径原料(本周期)+ 周期序 + 跨周期归档
    holdings.realized_pnl,
    holdings.total_invested,
    holdings.total_recovered,
    holdings.ledger_gap_n,
    holdings.cycle_seq,
    holdings.cycle_opened_at,
    COALESCE(cyc.archived_realized, 0) AS archived_realized_pnl,
    COALESCE(cyc.archived_cycles, 0) AS archived_cycles,
    COALESCE(cyc.archived_gap_n, 0) AS archived_gap_n,
    -- ⚠️ DEC-173 §4.3 hard ratchet **连带必办项** · 保护腿在位性:「无保护」原本是看不见的,
    -- ISSUE-15(先河环保 14pct 仓零保护)就是这么漏的;击穿后不再重挂 ⇒ 必须让它一眼可见。
    -- (注释里不写 pct 符号:本 SQL 走 psycopg 参数化,裸 pct 符号会被当占位符前缀而报
    --  incomplete placeholder —— 首跑实测踩到,留此一行防复发)
    guard.armed_value AS guard_armed_value,
    guard.last_fired_at AS guard_last_fired_at,
    guard.ratchet_floor AS guard_ratchet_floor
FROM holdings
LEFT JOIN stocks ON stocks.code = holdings.code
LEFT JOIN accounts acc ON acc.account_id = holdings.account_id
LEFT JOIN LATERAL (
    SELECT pe_ttm, mcap_yi
    FROM daily_quotes
    WHERE daily_quotes.code = holdings.code
    ORDER BY trade_date DESC
    LIMIT 1
) dq_latest ON TRUE
LEFT JOIN LATERAL (
    SELECT SUM(hc.realized_pnl) AS archived_realized, COUNT(*) AS archived_cycles,
           -- ⚠️ DEC-173 A5(ISSUE-24)· 归档周期自己的账缺不缺 —— 缺则它的 realized_pnl=0
           --   是**未知**不是打平。300502 真核:cycle#1 ledger_gap_n=1、回笼 102 万而投入 0
           --   (ISSUE-G 历史截断),累计报 +0 元会被读成「前一轮打平」= 编造。
           SUM(COALESCE(hc.ledger_gap_n, 0)) AS archived_gap_n
    FROM holding_cycles hc
    WHERE hc.code = holdings.code AND hc.account_id = holdings.account_id
) cyc ON TRUE
""" + _guard_laterals_sql("holdings")

_V8_HOLDINGS_COLUMNS = [
    "code",
    "cost_price",
    "current_price",
    "high_price",
    "position_size",
    "account_id",
    "cost_basis_history",
    "first_added_at",
    "last_updated_at",
    "closed_at",
    "direction",
    "short_notional",
    "last_buy_date",
    "holding_horizon",
    "t1_status",
    "name",
    "holdings_name",
    "latest_pe_ttm",
    "latest_mcap_yi",
    "reconcile_stale_days",
    # DEC-132 Phase 2 C2b(2026-06-15)· 末尾追加(不动既有 ordinal · account_id 仍 @5)
    "quantity_shares",
    "account_cash",
    # DEC-173(2026-08-08)· 末尾追加(同上纪律)
    "realized_pnl",
    "total_invested",
    "total_recovered",
    "ledger_gap_n",
    "cycle_seq",
    "cycle_opened_at",
    "archived_realized_pnl",
    "archived_cycles",
    "archived_gap_n",
    "guard_armed_value",
    "guard_last_fired_at",
    "guard_ratchet_floor",
]


def list_active_holdings_pg(account_id: str | None = "main") -> list[dict[str, Any]]:
    """查询活跃持仓 · closed_at IS NULL.

    DEC-132 Phase 1.5(2026-06-15)· account_id 维度(持仓监控读 MCP):
    - account_id='main'(默认)→ 仅系统建议仓(风控/建议/skill-40/41/43 监控用 · D3)
    - account_id='broker_b' 等 → 仅该账户(Phase 2 自主/外部仓单独看时)
    - account_id=None → 全账户(system 跨账户用 · 工具层不暴露 · 见 list_active_holdings_tool 'all')
    建第 2 账户前默认 main 保证不混账(单账户期行为不变 · 现持仓全 main)。

    DEC-078 NEW(2026-05-23)· 返回 direction + short_notional 字段
    · pnl_pct 按 direction 分长短(long current/cost-1 · short cost/current-1)

    DEC-085 v8 NEW(2026-05-28)· Step 6 加 5 新字段:
    - last_buy_date(DATE · alembic 0019 已有列 · 之前不返)
    - t1_status(computed · CAN_SELL_TODAY/BLOCKED_SAME_DAY_BUY/UNKNOWN)
    - name(stocks.name latest 真权威 · 不再用 holdings.name stale 名)
    - holdings_name(holdings.name legacy · 仅 backwards compat)
    - latest_pe_ttm + latest_mcap_yi(LATERAL JOIN daily_quotes 最新交易日)
    - reconcile_stale_days(NOW - last_updated_at · 天数)
    """
    sql = _V8_HOLDINGS_SELECT_BASE + "WHERE holdings.closed_at IS NULL "
    params: dict[str, Any] = {}
    if account_id is not None:
        sql += "AND holdings.account_id = %(account_id)s "
        params["account_id"] = account_id
    # DEC-215 §1.3:SQL 侧只给稳定序,真正的排序在下方按**派生后**的真占比做(:560)
    sql += "ORDER BY holdings.code"

    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e

    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        # DEC-132 Phase 2 C2b · 先转 dict → 按账户派生 position_size → 加 pnl_pct
        dicts = [_row_to_dict(row, _V8_HOLDINGS_COLUMNS) for row in rows]
        derived = _derive_rows(dicts)
        # DEC-132 F5(对抗审查)· 派生后按真占比重排(SQL ORDER BY 是 stored fallback · 派生态失真)
        derived.sort(key=lambda h: h.get("position_size") or 0.0, reverse=True)
        # DEC-215 §1.4 · 来源标签(**只进归因面 / 卡面** · kill / guard / 信封对它盲)
        return _attach_origin(conn, [_holding_with_pnl(r) for r in derived])
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_query_holdings",
            root_cause=f"SELECT holdings failed: {e}",
        ) from e
    finally:
        conn.close()


def get_holding_pg(code: str, account_id: str = "main") -> dict[str, Any] | None:
    """查询单股持仓 · 不存在或已 closed 真核返回 None.

    DEC-132 Phase 1.5(2026-06-15)· account_id 维度(默认 main · 多账户同 code 独立行 · 按账户查)。
    ⚠️ 若该 code 仅存在于别的账户 · 默认 main 查会返 None · 需显式传 account_id
    (或走 list_active_holdings_pg(None) 跨账户)。
    DEC-078 NEW(2026-05-23)· 返回 direction + short_notional 字段
    DEC-085 v8 NEW(2026-05-28)· Step 6 · 跟 list_active_holdings_pg 共用 SELECT base
    DEC-132 Phase 2 C2b(2026-06-15)· 走 list_active_holdings_pg(account_id) + 按 code 过滤:
    复用同一派生路径(position_size 真占比分母 = 该账户全持仓权益 · 单行查不出全账户市值会算错占比)。
    """
    for h in list_active_holdings_pg(account_id):
        if h.get("code") == code:
            return h
    return None


def list_candidate_pool_pg(
    source: str | None = None,
    exclude_sources: Sequence[str] | None = None,
    limit: int | None = 100,
    include_signals: bool = False,
) -> list[dict[str, Any]]:
    """查询候选池 · removed_at IS NULL · 可按 source filter / exclude_sources 排除.

    ⚠️ DEC-154 钦定(2026-06-25 ·用户拍板)· 有界扫描三件套:
    - limit → 默认 top-100(added_at DESC 截断 · clamp [1,500])· None = 不限(逃生门)
    - include_signals → False(默认)精瘦:砍 early_signals + notes;**armed_triggers 必须留**
      (DEC-128 A4 · 读方要 fired_at / 到期 / 触发价 · 研究观察腿到价且形态成立叫醒执行官 · 夜里不出买单 DEC-338)·
      True 返完整证据包(单码取全包的 MCP 工具 get_early_candidate 已于 2026-10 退役 · 函数 get_early_candidate_pg 仍在)。
    重大变更需用户当场拍板 · 不允许凭感觉改回默认全量 · 详见 docs/decisions/DEC-154-*.md。

    ⚠️ DEC-150 N1 治本(2026-06-24)· exclude_sources = 代码层排除指定 source(SQL 层 · 不靠 LLM 自觉):
    主仓 evening 等读候选传 exclude_sources=['intraday_catalyst'] → 打板 sleeve 候选(带 armed_triggers)
    不混进主仓候选与研究观察腿(无此排除会被当成主仓的武装标的 · 跨账户污染)。
    source 与 exclude_sources 可并用(AND 组合)· exclude_sources 空/None = 不排除(向后兼容)。

    DEC-109 Phase 0 NEW(2026-06-02)· SELECT 加 entry_stage + early_signals(接通"写得进查不出"死链):
    - entry_stage(TEXT · 题材生命周期 6 stage 之一 或 NULL · alembic 0025)
    - early_signals(JSONB · 早期信号证据包 · psycopg3 返 dict · 或 NULL)
    → LLM 扫 source='r1_early' 等时终于看得到每只票 stage + 证据包(早期标 bypass soft signal 才可执行)。
    找早期标(stage_1/2)优先用 list_early_candidates(直读 v_candidate_pool_early view)。

    DEC-128 NEW(2026-06-12)· SELECT 加 armed_triggers(JSONB · 触发条件数组 · A4 武装观察 ·
    盘中 trigger_scan 机器扫 · fired_at 非空 = 已到价 · 买入侧到价只推信息卡、形态成立才叫醒执行官 · `arrival.ai_first`)。

    DEC-158 C2 NEW(2026-07-04)· SELECT 加 tracking_tier(active/dormant 分层 · 0091):
    dormant = 30 天无催化降档(结构性无武装触发器 · 不进武装观察腿那一面)· 异动自动唤醒。
    """
    # DEC-154:精瘦默认砍 early_signals + notes;armed_triggers 保留(决策必读)
    if include_signals:
        select_cols = (
            "code, name, industry, source, entry_stage, early_signals, "
            "armed_triggers, tracking_tier, added_at, notes"
        )
    else:
        select_cols = (
            "code, name, industry, source, entry_stage, armed_triggers, tracking_tier, added_at"
        )
    where_clauses = ["removed_at IS NULL"]
    params: dict[str, Any] = {}
    if source:
        where_clauses.append("source = %(source)s")
        params["source"] = source
    if exclude_sources:
        # DEC-150 N1:代码层排除 sleeve 候选(打板 intraday_catalyst)· source != ALL(array · psycopg3 适配 list)
        where_clauses.append("source != ALL(%(exclude_sources)s)")
        params["exclude_sources"] = list(exclude_sources)
    where_sql = " AND ".join(where_clauses)
    sql = f"SELECT {select_cols} FROM candidate_pool WHERE {where_sql} ORDER BY added_at DESC"
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 500))
    columns = [c.strip() for c in select_cols.split(",")]

    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e

    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            return _current_names(cur, [_row_to_dict(row, columns) for row in rows])
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_query_candidate_pool",
            root_cause=f"SELECT candidate_pool failed: {e}",
        ) from e
    finally:
        conn.close()


def _current_names(cur: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """候选池行的 `name` 换成 `stocks` 现名(`#1078` ④ · 2026-11-02):`candidate_pool.name` 是入池时抄的一份,
    现查有空的、有旧名的(「ST德豪」现叫「德豪润达」· 300223 旧名)⇒ 读口一律以 `stocks` 为准,池里那份只作退路."""
    codes = sorted({str(r.get("code")) for r in rows if r.get("code")})
    if not codes:
        return rows
    try:
        cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": codes})
        now = {str(x[0]): x[1] for x in cur.fetchall() if len(x) == 2 and x[1]}
    except (psycopg.Error, TypeError, ValueError, IndexError):  # 换名失败 ⇒ 照返池里那份,不拖垮读口
        return rows
    for r in rows:
        n = now.get(str(r.get("code")))
        if n:
            r["name"] = n
    return rows


def list_early_candidates_pg(
    limit: int | None = 50,
    include_signals: bool = False,
) -> list[dict[str, Any]]:
    """查询早期标候选 · 直读 v_candidate_pool_early view(DEC-109 Phase 0 NEW · 2026-06-02).

    view(alembic 0025)已内置过滤:entry_stage IN ('stage_1_germination', 'stage_2_diffusion')
    + removed_at IS NULL + ORDER BY added_at DESC。本工具 1:1 暴露 view · 让 11 处 SKILL spec
    "扫 v_candidate_pool_early"的死指令有真工具可调(Cowork LLM 无裸 SQL · 只能调 MCP 工具)。

    以 view 为单一真相:"什么算早期"只在 v_candidate_pool_early(0025)定义一处 · 本函数不重抄
    entry_stage 过滤逻辑(防漂移)。外层 ORDER BY added_at DESC 仅保证确定性排序(presentation · 非语义)。

    ⚠️ DEC-154 钦定(2026-06-25 ·用户拍板)· 有界扫描三件套:
    - limit → 默认 top-50(added_at DESC 截断 · clamp [1,200])· None = 不限(逃生门)
    - include_signals → False(默认)精瘦:砍 early_signals + notes,只返 code/name/industry/source/
      entry_stage/added_at(排序锚 + 决策锚 entry_stage,字段依赖证据:0 处流程解析 early_signals 子字段)·
      True 返完整证据包(单码取全包的 MCP 工具 get_early_candidate 已于 2026-10 退役 · 函数 get_early_candidate_pg 仍在)。
    重大变更需用户当场拍板 · 不允许凭感觉改回默认全量 · 详见 docs/decisions/DEC-154-*.md。

    降级诚实(L6):PG 失败抛 MCPServerError(ToolError)· 绝不裸返 [] 伪造"无早期机会"。
    """
    if include_signals:
        select_cols = "code, name, industry, source, entry_stage, early_signals, added_at, notes"
    else:
        select_cols = "code, name, industry, source, entry_stage, added_at"
    sql = f"SELECT {select_cols} FROM v_candidate_pool_early ORDER BY added_at DESC"
    params: dict[str, Any] = {}
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 200))
    columns = [c.strip() for c in select_cols.split(",")]

    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e

    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            return _current_names(cur, [_row_to_dict(row, columns) for row in rows])
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_query_early_candidates",
            root_cause=f"SELECT v_candidate_pool_early failed: {e}",
        ) from e
    finally:
        conn.close()


def get_early_candidate_pg(code: str) -> dict[str, Any] | None:
    """DEC-154 detail-on-demand · 单码取候选完整证据包(含 early_signals + armed_triggers + notes).

    配套 list_early_candidates / list_candidate_pool 精瘦默认:扫描拿名单 → 对深研标的逐只取全包
    (避免一次性把全部候选的 JSONB 证据包 dump 灌主上下文 · API 错误体积治本)。
    不存在(或已 removed)自然返 None(非故障)· DB 错传播 ToolError(L6)。
    """
    select_cols = (
        "code, name, industry, source, entry_stage, early_signals, armed_triggers, "
        "tracking_tier, added_at, notes"
    )
    sql = (
        f"SELECT {select_cols} FROM candidate_pool "
        "WHERE code = %(code)s AND removed_at IS NULL ORDER BY added_at DESC LIMIT 1"
    )
    columns = [c.strip() for c in select_cols.split(",")]

    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e

    try:
        with conn.cursor() as cur:
            cur.execute(sql, {"code": code})
            row = cur.fetchone()
            return _current_names(cur, [_row_to_dict(row, columns)])[0] if row else None
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_get_early_candidate",
            root_cause=f"SELECT candidate_pool (single) failed: {e}",
        ) from e
    finally:
        conn.close()


def get_holdings_summary_pg(account_id: str | None = "main") -> dict[str, Any]:
    """组合摘要统计 · DEC-078 NEW(2026-05-23)· 拆 long/short/net/gross + 长短分 P&L.

    DEC-132 Phase 1.5(2026-06-15)· account_id 维度:默认 main(系统建议仓摘要 · 不混外部账户)·
    None = 全账户聚合(工具层不暴露)。建第 2 账户前默认 main 保证摘要不混账。

    返回:
    - holdings_count(long + short 总家数)/ long_count / short_count
    - total_position(long_total + short_total · 旧字段保持兼容)
    - long_total / short_total · 各方向仓位之和(0-1.0)
    - net_exposure = long_total - short_total · 净敞口(负数=净空头)
    - gross_exposure = long_total + short_total · 总敞口
    - avg_pnl_pct(全部 holdings 按 direction 分别算后平均 · 兼容旧调用方)
    - avg_pnl_pct_long / avg_pnl_pct_short · 长短各算
    - max_position / min_position · 旧字段保持兼容
    - short_notional_sum · 融券负债总额(broker 维保比例外算)

    DEC-132 Phase 2 C2b(2026-06-15)· 从 list_active_holdings_pg(account_id) 派生行聚合(Python)·
    保证摘要 position_size 口径与逐行视图一致(都用市值÷账户权益真占比 · cash NULL 时全 fallback 与旧 SQL 等价)。
    long_total / short_total / max / min 用派生后 position_size · avg_pnl_pct 沿旧「逐行 pnl 简单平均」语义。
    """

    def _empty() -> dict[str, Any]:
        return {
            "holdings_count": 0,
            "long_count": 0,
            "short_count": 0,
            "total_position": 0.0,
            "long_total": 0.0,
            "short_total": 0.0,
            "net_exposure": 0.0,
            "gross_exposure": 0.0,
            "avg_pnl_pct": None,
            "avg_pnl_pct_long": None,
            "avg_pnl_pct_short": None,
            "max_position": None,
            "min_position": None,
            "short_notional_sum": 0.0,
        }

    rows = list_active_holdings_pg(account_id)
    if not rows:
        return _empty()

    def _size(r: dict[str, Any]) -> float:
        v = r.get("position_size")
        return float(v) if v is not None else 0.0

    def _avg(vals: list[float]) -> float | None:
        return sum(vals) / len(vals) if vals else None

    long_rows = [r for r in rows if (r.get("direction") or "long") != "short"]
    short_rows = [r for r in rows if r.get("direction") == "short"]
    long_total = sum(_size(r) for r in long_rows)
    short_total = sum(_size(r) for r in short_rows)
    all_sizes = [_size(r) for r in rows]
    pnl_long = _avg([r["pnl_pct"] for r in long_rows if r.get("pnl_pct") is not None])
    pnl_short = _avg([r["pnl_pct"] for r in short_rows if r.get("pnl_pct") is not None])
    # avg_pnl_pct 兼容旧调用方:long+short 都有取算术平均 · 任一缺为另一个
    if pnl_long is not None and pnl_short is not None:
        avg_pnl: float | None = (pnl_long + pnl_short) / 2
    elif pnl_long is not None:
        avg_pnl = pnl_long
    elif pnl_short is not None:
        avg_pnl = pnl_short
    else:
        avg_pnl = None
    short_notional_sum = sum(
        float(r["short_notional"]) for r in rows if r.get("short_notional") is not None
    )
    return {
        "holdings_count": len(rows),
        "long_count": len(long_rows),
        "short_count": len(short_rows),
        "total_position": round(long_total + short_total, 6),
        "long_total": round(long_total, 6),
        "short_total": round(short_total, 6),
        "net_exposure": round(long_total - short_total, 6),
        "gross_exposure": round(long_total + short_total, 6),
        "avg_pnl_pct": round(avg_pnl, 2) if avg_pnl is not None else None,
        "avg_pnl_pct_long": round(pnl_long, 2) if pnl_long is not None else None,
        "avg_pnl_pct_short": round(pnl_short, 2) if pnl_short is not None else None,
        "max_position": round(max(all_sizes), 6) if all_sizes else None,
        "min_position": round(min(all_sizes), 6) if all_sizes else None,
        "short_notional_sum": round(short_notional_sum, 2),
    }


# ────────────────────────────────────────────────────────────
# 4 · MCP server 真核构建
# ────────────────────────────────────────────────────────────


# DEC-158 B3 · trigger_ledger 读列(tuple row → dict 映射 · 顺序与 SELECT 严格一致)
# DEC-163 批 3 · 补 tier + 执行包 6 列(0093 建列后读侧一直缺 = executable 语义黑箱 · 交接 §2.1)
_TRIGGER_LEDGER_COLUMNS = (
    "trigger_id",
    "code",
    "name",
    "trigger_type",
    "value",
    "confirm",
    "expiry",
    "action_on_fire",
    "armed_by",
    "armed_at",
    "status",
    "fired_at",
    "fired_price",
    "disposed_at",
    "disposed_action",
    "disarm_reason",
    "source_decision_id",
    "tier",
    "suggested_position_pct",
    "stop_price",
    "valid_window",
    "mechanical_checks",
    "track",
    # ⚠️ DEC-173(2026-08-08)· 读侧两列(SQL 列序必须与本表严格一致)
    "days_to_expiry",  # 治「硬止损静默到期」:到期不报错不告警,收盘后无人值守即失守
    "arm_side",  # 幂等键第 4 维:同 type 的进场腿 vs 离场腿,读方必须能分辨
    # ⚠️ DEC-173 批2 · ISSUE-21:人裁终态与机械章 disposed_action **正交并存**
    # (eod_sweep 15:25 抢先自动销账后,当晚裁决庭的人裁理由原本无字段可落)
    "court_ruling",
    "court_ruling_at",
    # ⭐ AUDIT-2026-08-31 A-16(migration 0200)· 庭的三选一分类(散文归 court_ruling)
    # 读侧必须看得见:裁了 rearm_* 却没有活腿 = `court_rearm_unfilled` 会进必办队列
    "court_ruling_kind",
    # 🔴 W1-2(2026-09-11 · AUDIT-2026-09-11 §3 #573 / N18):三列升到顶层 ——
    #    `stop_basis` 此前埋在 mechanical_checks 里,卡面 / 就绪包 / 两槽 spec 无一处提到它;
    #    `last_check_at/result` 建表即有、trigger_scan 09-08 起在写,但读口不返 ⇒ 「查过没命中」
    #    「收盘口径闸挡住」「根本没查」在 LLM 眼里长得一样。close 腿盘中不响是设计,不是缺陷。
    "stop_basis",
    "last_check_at",
    "last_check_result",
)


_TRIGGER_TEXT_CAP = 160


def list_trigger_ledger_pg(
    status: str | None = None,
    code: OptCode = None,
    limit: int = 30,
    full_text: bool = False,
) -> list[dict[str, Any]]:
    """触发器台账读取(DEC-158 B3)· fired 未处置排最前(红区)· LEFT JOIN stocks 真名(闸门12).

    日期/时间戳转 ISO 字符串 · Decimal 转 float(LLM 消费友好 · 同 list_candidate_pool 范式)。

    ⚠️ DEC-168 钦定(2026-07-24 ·用户拍板)· 有界输出三件套(DEC-154 精神在本工具的补全):
    - limit → 默认 top-30(红区 fired-未处置排最前 · clamp [1,200])· 需更多显式传 limit
    - full_text=False(默认)→ confirm / disarm_reason / disposed_action 超 160 字符截断加「…」标
    - full_text=True → 逃生门取全文(单票处置场景配 code 过滤用)
    """
    clamped = max(1, min(int(limit), 200))
    clauses = ["1=1"]
    params: dict[str, Any] = {"limit": clamped}
    if status:
        clauses.append("tl.status = %(status)s")
        params["status"] = status
    if code:
        clauses.append("tl.code = %(code)s")
        params["code"] = code
    sql = (
        "SELECT tl.trigger_id, tl.code, s.name, tl.trigger_type, tl.value, tl.confirm, "
        "tl.expiry, tl.action_on_fire, tl.armed_by, tl.armed_at, tl.status, tl.fired_at, "
        "tl.fired_price, tl.disposed_at, tl.disposed_action, tl.disarm_reason, "
        "tl.source_decision_id, "
        # DEC-163 批 3 · tier + 执行包 6 列(与 _TRIGGER_LEDGER_COLUMNS 顺序严格一致)
        "tl.tier, tl.suggested_position_pct, tl.stop_price, tl.valid_window, "
        "tl.mechanical_checks, tl.track, "
        # DEC-173 · 临期可见 + 方向可见(顺序与 _TRIGGER_LEDGER_COLUMNS 严格一致)
        "(tl.expiry - CURRENT_DATE) AS days_to_expiry, tl.arm_side, "
        # DEC-173 批2 · ISSUE-21 人裁终态(与机械章并存)
        "tl.court_ruling, tl.court_ruling_at, tl.court_ruling_kind, "
        # W1-2 · 顶层口径与最近一次核对(顺序与 _TRIGGER_LEDGER_COLUMNS 严格一致)
        "tl.mechanical_checks->>'stop_basis' AS stop_basis, tl.last_check_at, tl.last_check_result "
        "FROM trigger_ledger tl LEFT JOIN stocks s ON s.code = tl.code "
        f"WHERE {' AND '.join(clauses)} "
        # DEC-173 · 红区二级:fired-未处置 > 临期(≤2 日)的 executable 卖腿 > 其余
        "ORDER BY (tl.status = 'fired' AND tl.disposed_at IS NULL) DESC, "
        "(tl.status = 'armed' AND tl.tier = 'executable' AND tl.arm_side = 'sell' "
        " AND tl.expiry IS NOT NULL AND tl.expiry - CURRENT_DATE <= 2) DESC, "
        "tl.armed_at DESC, tl.trigger_id DESC LIMIT %(limit)s"
    )
    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(zip(_TRIGGER_LEDGER_COLUMNS, row, strict=True))
            # DEC-163 批 3 · 执行包数值列一并 float 化(LLM 消费友好)
            for k in ("value", "fired_price", "suggested_position_pct", "stop_price"):
                if d.get(k) is not None:
                    d[k] = float(d[k])
            for k in ("expiry", "armed_at", "fired_at", "disposed_at", "last_check_at"):
                if d.get(k) is not None:
                    d[k] = d[k].isoformat()
            if d.get("source_decision_id") is not None:
                d["source_decision_id"] = str(d["source_decision_id"])
            # DEC-168 · 长文本字段默认截断(confirm 长中文 JSON 转义 ×6 膨胀是 82KB 主因;
            # disposed_action 07-24 重启后实测为最大残余项[单条可达 1.2KB]· 收尾补强并入)
            if not full_text:
                for k in ("confirm", "disarm_reason", "disposed_action", "court_ruling"):
                    v = d.get(k)
                    if isinstance(v, str) and len(v) > _TRIGGER_TEXT_CAP:
                        d[k] = v[:_TRIGGER_TEXT_CAP] + "…[截断·full_text=True取全文]"
            out.append(d)
        # 🔴 PLAN 7.8 / ISSUE-0823P(2026-09-03)· **截断不许静默**。
        #   `limit` 默认 30 / clamp ≤200,取满时读方拿到的是一个**看起来完整的列表**,
        #   而「台账里只有 30 条」与「台账里有 300 条我只给了你 30 条」长得一模一样 ——
        #   周会据此算「建议采纳率」会得到一个分母被悄悄截过的比例。
        #   取满即回查一次总数,并**追加一行**不可能被误读成台账行的标记
        #   (`code='__TRUNCATED__'` · `trigger_id=None`)。只在真截断时出现。
        if len(out) >= clamped:
            with conn.cursor() as cur2:
                cur2.execute(
                    f"SELECT count(*) FROM trigger_ledger tl WHERE {' AND '.join(clauses)}",
                    {k: v for k, v in params.items() if k != "limit"},
                )
                total = int((cur2.fetchone() or [0])[0])
            if total > len(out):
                out.append(
                    {
                        "trigger_id": None,
                        "code": "__TRUNCATED__",
                        "name": f"⚠️ 结果被截断:台账共 {total} 条,本次只返 {len(out)} 条",
                        "_truncated": True,
                        "total_matching": total,
                        "returned": len(out),
                        "note": (
                            "计数/算比例前请剔除本行,并显式传 limit(上限 200)重取;"
                            "仍被截断则本期只报趋势不报比例(ISSUE-0823P)"
                        ),
                    }
                )
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="list_trigger_ledger",
            root_cause=f"SELECT trigger_ledger failed: {e}",
        ) from e
    finally:
        conn.close()


# DEC-163 批 2(2026-07-12)· holding_thesis 读列(0095 · 论点状态机 · morning 每日核 kill)
_HOLDING_THESIS_COLUMNS = [
    "account_id",
    "code",
    "name",
    "thesis_text",
    "kill_conditions",
    "status",
    "source_decision_id",
    "created_at",
    "updated_at",
    "divergence",  # DEC-236 · 人机分歧态 {state, opened_at, reason, …}
]


def list_holding_theses_pg(
    account_id: str | None = "main",
    status: str | None = "active",
    include_satisfied: bool = False,
    code: str | None = None,
) -> list[dict[str, Any]]:
    from src.core.time_utils import today_cn as _today_cn
    from src.db.holding_thesis import annotate_due_state as _annotate_due_state

    """持仓论点状态机读取(DEC-163 批 2 · 0095)· LEFT JOIN stocks 真名(闸门12 对偶).

    ⚠️ DEC-172(2026-08-04)· 读方订正(旧名 morning_position_review 已退役)。
    现役:**daily_council 持仓法庭**每晚读 active 论点逐条核 kill 条件;status=None 看全部状态。

    ⚠️ DEC-173 批3 A6(08-04 组 ISSUE-E · 2026-08-08)· **默认只返 `status='pending'` 的条款**:
    一次性条款(兑现纪律/减仓目标/转轨证伪时点)办完后带 `status='satisfied'`,
    再摆进巡检视图就是「14 天前就结清的事又当待办报一遍」(XXXXXX kill② 实证)。
    每行附 `kill_conditions_satisfied_n` / `kill_conditions_total_n` 让「藏了几条」可见
    —— 藏而不报会变成另一种失明,所以计数必出。`include_satisfied=True` 看全量(复盘用)。
    """
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if account_id:
        clauses.append("ht.account_id = %(acct)s")
        params["acct"] = account_id
    if status:
        clauses.append("ht.status = %(status)s")
        params["status"] = status
    if code:
        clauses.append("ht.code = %(code)s")
        params["code"] = str(code).strip()[:6]
    sql = (
        "SELECT ht.account_id, ht.code, s.name, ht.thesis_text, ht.kill_conditions, "
        "ht.status, ht.source_decision_id, ht.created_at, ht.updated_at, ht.divergence "
        "FROM holding_thesis ht LEFT JOIN stocks s ON s.code = ht.code "
        f"WHERE {' AND '.join(clauses)} ORDER BY ht.updated_at DESC"
    )
    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(zip(_HOLDING_THESIS_COLUMNS, row, strict=True))
            for k in ("created_at", "updated_at"):
                if d.get(k) is not None:
                    d[k] = d[k].isoformat()
            if d.get("source_decision_id") is not None:
                d["source_decision_id"] = str(d["source_decision_id"])
            # DEC-173 A6 · 条款状态位过滤(默认只给待办)+ 藏了几条必须可见
            kcs = [k for k in (d.get("kill_conditions") or []) if isinstance(k, dict)]
            done_n = sum(1 for k in kcs if str(k.get("status") or "pending") != "pending")
            d["kill_conditions_total_n"] = len(kcs)
            d["kill_conditions_satisfied_n"] = done_n
            # ISSUE-0902D · 到期读数:待办 one_shot 到期未办 ⇒ 条款上多一个 `overdue_days`;没日期 ⇒ `undated_one_shot`
            #   (没到期的不造 0 —— 「未到期」与「到期未办」在读口必须长得不一样,这正是本条的病)
            kcs = _annotate_due_state(kcs, _today_cn())
            d["kill_conditions_overdue_n"] = sum(1 for k in kcs if k.get("overdue_days"))
            d["kill_conditions_undated_one_shot_n"] = sum(
                1 for k in kcs if k.get("undated_one_shot")
            )
            if not include_satisfied:
                d["kill_conditions"] = [
                    k for k in kcs if str(k.get("status") or "pending") == "pending"
                ]
            else:
                d["kill_conditions"] = kcs
            out.append(d)
        # DEC-215 §1.4 · 论点行也带来源标签(seg1 逐条核 kill 时看得见「这仓是谁买的」)·
        # 🔴 但 **kill 条款本身对 origin 盲** —— 标签只是背景,不是「这条 kill 可以不办」的理由。
        return _attach_origin(conn, out)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="list_holding_theses",
            root_cause=f"SELECT holding_thesis failed: {e}",
        ) from e
    finally:
        conn.close()


# ⚠️ DEC-172 钦定(2026-08-04)· v4 首日缺口 ISSUE-01/07 治本 · 重大变更需用户当场拍板
# 根因:0108 建了 event_inbox / playbook_outcomes 两表并接通写方(event_sentinel /
# close_trigger),但**读方全无 MCP 通道**,而 spec 把「消化 event_inbox」写成 endgame_plan
# 硬职责、把「未执行成本引 playbook_outcomes 行(禁自算)」写成复盘官硬职责 —— 两条硬职责
# 从开通那天起就无法履行(沙箱无 PG 路由 · 无 psql)。这是「写得进查不出」的 DEC-109 Phase 0
# 同型断链,治法照旧:补读侧 MCP 1:1 暴露。
# 详见 docs/decisions/DEC-172-v4-firstday-gaps.md
_EVENT_INBOX_COLUMNS = [
    "event_id",
    "trade_date",
    "detected_at",
    "event_type",
    "code",
    "name",
    "sector",
    "direction",
    "payload",
    "card_sent",
    "consumed_by",
    "consumed_at",
]


def query_event_inbox_pg(
    trade_date: str | None = None,
    only_unconsumed: bool = True,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """盘中机械事件信箱读取(DEC-172 · 0108 event_inbox · 22 小时盲区的读侧).

    写方 = event_sentinel 本地 job(盘中 5 分钟 0-LLM · 持仓/预案票急动 + cls 加急)。
    读方 = endgame_plan 14:00 强制消化 + daily_council 段0 读当日未消化行。
    trade_date 省略 = 今日(北京)· only_unconsumed=True 只返 consumed_by IS NULL。
    LEFT JOIN stocks 补真名(闸门12 对偶 · code 为 NULL 的 cls_urgent 行 name 也为 NULL)。
    """
    from src.core.time_utils import today_cn

    clamped = max(1, min(int(limit), 200))
    day = trade_date or today_cn().isoformat()
    clauses = ["ei.trade_date = %(day)s"]
    params: dict[str, Any] = {"day": day, "limit": clamped}
    if only_unconsumed:
        clauses.append("ei.consumed_by IS NULL")
    sql = (
        "SELECT ei.event_id, ei.trade_date, ei.detected_at, ei.event_type, ei.code, s.name, "
        "ei.sector, ei.direction, ei.payload, ei.card_sent, ei.consumed_by, ei.consumed_at "
        "FROM event_inbox ei LEFT JOIN stocks s ON s.code = ei.code "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY ei.detected_at DESC, ei.event_id DESC LIMIT %(limit)s"
    )
    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(zip(_EVENT_INBOX_COLUMNS, row, strict=True))
            for k in ("trade_date", "detected_at", "consumed_at"):
                if d.get(k) is not None:
                    d[k] = d[k].isoformat()
            out.append(d)
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_event_inbox",
            root_cause=f"SELECT event_inbox failed: {e}",
        ) from e
    finally:
        conn.close()


_LEG_SUMMARY_KEYS = (
    "leg",
    "position_split_pct",
    "valid_window",
    "stop_price",
    "price_band",
    "trigger_id",
    "template_id",
)


def _fmt_checks(mc: Any) -> str | None:
    """mechanical_checks → 一行可读条件串(摘要用 · 全文走 review_trade_plan).

    真实形态:{"all":[{metric,op,value},...], "exclude_announcement":true}
    """
    if not isinstance(mc, dict):
        return None
    parts: list[str] = []
    for item in mc.get("all") or []:
        if isinstance(item, dict) and item.get("metric") is not None:
            parts.append(f"{item.get('metric')}{item.get('op', '?')}{item.get('value')}")
    if mc.get("exclude_announcement"):
        parts.append("排除公告")
    return " & ".join(parts)[:200] if parts else None


def _leg_summary(leg: dict[str, Any]) -> dict[str, Any]:
    """单腿摘要 · 按真实键取(见 list_trade_plans_pg 内注释)· 条件串单独渲染."""
    out = {k: leg.get(k) for k in _LEG_SUMMARY_KEYS if leg.get(k) is not None}
    checks = _fmt_checks(leg.get("mechanical_checks"))
    if checks:
        out["checks"] = checks  # 这才是「触发条件」的落点
    note = leg.get("note")
    if note:
        out["note"] = str(note)[:120]  # 有界(DEC-168)
    return out


# ⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/decisions/DEC-173-post-v4-week1-fixes.md
def list_trade_plans_pg(
    trade_date: str | None = None,
    status: str | None = None,
    code: OptCode = None,
    side: str | None = None,
    limit: int = 50,
    pipeline: str | None = None,
) -> list[dict[str, Any]]:
    """预案读侧(trade_plans)· 治「写工具齐、读工具缺」在预案层的表现.

    此前 trade_plans 只有 `record_trade_plan` / `review_trade_plan` 两支**写侧**工具,零读侧。
    三处硬后果(全部实发):
    1. **哨兵五个动作里的四个打不出去**(放行 / provisional 机械核 / 白名单否决 / 锚价平移
       全部要求填完整 plan_id UUID),而全链**没有任何地方能读到它** —— 研究会产物只记 8 位
       前缀,台账只回 trigger_id。08-04 两张该放行的买入观察单因此卡在 born。
    2. `list_trigger_ledger` 只镜像盘中价格腿;**竞价腿与尾盘腿住在 `trade_plans.legs` 里**,
       endgame_plan 判定1「复核存量尾盘卖预案」因此实质无法执行,只能盲推。
    3. 08-05 endgame_plan 据单一视角误判「XXXXXX 减半决议零载体」并**已写进落库决策
       `4e82ccd5` 的理由④** —— 结论没错但一条推理是瞎猜的,且已污染 PG lineage。
    """
    clamped = max(1, min(int(limit), 200))
    clauses = ["1=1"]
    params: dict[str, Any] = {"limit": clamped}
    if trade_date:
        clauses.append("tp.trade_date = %(day)s")
        params["day"] = trade_date
    if status:
        clauses.append("tp.status = %(status)s")
        params["status"] = status
    if code:
        clauses.append("tp.code = %(code)s")
        params["code"] = code
    if side:
        clauses.append("tp.side = %(side)s")
        params["side"] = side
    if pipeline:
        clauses.append("tp.pipeline = %(pipeline)s")
        params["pipeline"] = pipeline
    sql = (
        "SELECT tp.plan_id, tp.trade_date, tp.account_id, tp.code, s.name, tp.side, tp.origin, "
        # ISSUE-0823O:`pipeline` 表里一直有,工具面没透 ⇒ weekly §2.95① 写的
        #   「取 trade_plans 里 pipeline='intraday_t'」在工具层**取不到数**,
        #   做T 两个安全阀(超配核 / 当日必平核)结构上够不着自己的数据。
        #   `origin` 五值里没有任何一个等价于做T ⇒ 不能用它替代。
        "tp.pipeline, "
        "tp.source_decision_id, tp.track, tp.target_position_pct, tp.status, tp.veto_rule, "
        "tp.legs, tp.expiry, (tp.expiry - CURRENT_DATE) AS days_to_expiry, "
        # DEC-235:下单夜证伪条件 + 存活核最近一次求值 + 人裁章时刻(周会「庭改尺撤单」判据要它)
        "tp.falsifier, tp.falsifier_check, tp.court_ruling_at, "
        "tp.created_at, tp.updated_at "
        "FROM trade_plans tp LEFT JOIN stocks s ON s.code = tp.code "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY tp.trade_date DESC, tp.created_at DESC LIMIT %(limit)s"
    )
    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            rows = [dict(r) for r in cur.fetchall()]
        for d in rows:
            d["plan_id"] = str(d["plan_id"])  # UUID → str(哨兵五动作要的就是完整 UUID)
            if d.get("source_decision_id") is not None:
                d["source_decision_id"] = str(d["source_decision_id"])
            for k in ("trade_date", "expiry", "created_at", "updated_at", "court_ruling_at"):
                if d.get(k) is not None:
                    d[k] = d[k].isoformat()
            if d.get("target_position_pct") is not None:
                d["target_position_pct"] = float(d["target_position_pct"])
            # legs 只回摘要 · 全文走 review_trade_plan(有界输出 DEC-168)
            # ⚠️ 键名取自 trade_plans.legs 真实结构(2026-08-08 真核 12 张预案统计,
            #    **不是凭印象猜**:真键 = leg / position_split_pct / valid_window /
            #    mechanical_checks / stop_price / trigger_id / price_band / note / template_id;
            #    **没有** trigger_price / status / tier —— 猜这三个会让摘要几乎全空,
            #    等于 description 承诺了触发条件却什么都不给)
            legs = d.get("legs")
            if isinstance(legs, list):
                d["legs_summary"] = [_leg_summary(leg) for leg in legs if isinstance(leg, dict)]
                d["legs_n"] = len(legs)
            d.pop("legs", None)
        return rows
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="list_trade_plans",
            root_cause=f"SELECT trade_plans failed: {e}",
        ) from e
    finally:
        conn.close()


# ⚠️ DEC-173 · 「决议必达终态」的可度量化(CLAUDE.md 真不动清单 · DEC-171 契约级疫苗)
# 判据本体 = src/db/pending_rulings.py(**单一真相**)· 本地 0-LLM 体检 job
# `ledger_health.ruling_orphaned` 与本工具共用同一份 SQL —— 两处各写一套迟早出现
# 「工具说有、体检说没有」,那正是本 DEC 全批在治的病(同概念两处权威定义)。


_STUCK_WHY = {
    "stuck_born": (
        "🪦 **历史类 · DEC-338 起夜里不再出买入预案,这一类不再新增**(预案写口初始态只剩 `armed` · "
        "`src/db/trade_plans.py` `_VALID_INITIAL_STATUS`,2026-11-23 现查;买入只剩执行官白天的指令一条路)。"
        "旧行读法:这张买入单跨日了还没被放行(`born` · 执行日已过、单还没到期)—— "
        "它名下的腿全是 `pending_arm`,对每一个读方都等于「不存在」,在其余体检面上长得像「有活腿的健康单」(L3 F-02 / Q3)。"
        "处置:`court_dispose` 收口(写明「买入预案退场 · DEC-338」)。"
        "⚠️ 禁「让它自己挂到过期」—— 那是把一次判断悄悄变成不判断(DEC-171「决议必达终态」)。"
    ),
    "guard_downgraded_no_ruling": (
        "**A 层保护位被击穿,B 层虽有腿但位更低,而庭没有显式认过这个更低的位**"
        "(B2-1 · 2026-09-08)。`guard_breached_no_leg` 的绿判据是「B 层**有腿**即判绿」——"
        "而**有腿 ≠ 接住了**:真核三只持仓,B 层最优腿比 A 层线低 3.8% / 9.9% / 8.1% ⇒ "
        "A 层一击穿,保护位就被**静默放松**了那么多,而队列上一行都不会有。"
        "⚠️ 本类**不是**说 B 位不对 —— 更低的位完全可能是对的,"
        "问题是它**没有被裁过**就替换了原来的保护。"
        "处置三选一:① 重挂到 A 层同级或更高的位(走 `record_trade_plan` / `manage_trigger`)"
        "② 减仓到这个更低的位撑得住的规模 "
        "③ **显式认定「就用这个更低的位」⇒ 写 `holding_thesis.guard_waived_at`**(migration 0199 已有的终态口)。"
        "⚠️ 禁「知道了但不写」—— 那正是本类要治的静默放松本身。"
    ),
    "superseded_pending_court": (
        "**同标同向存在多条活预案**(跨 trade_date · 老单未达终态而庭又出了新单)—— "
        "两套机械载体会各响各的,同一决议两张单直接违反「同标同向唯一 · 决议必达终态」"
        "(DEC-171 契约疫苗 · DEC-199 §4.6 机械化)。15:25 清扫已给老单活腿打了"
        " `superseded_pending_court` 机械标记(只标不动 · dispose 权在庭)。"
        "处置 = **本轮必对老单 `review_trade_plan(action='court_dispose', "
        "ruling='superseded by <新单id>')`**;若老单才是对的(新单挂错),dispose 新单并写明。"
        "⚠️ 禁「两张都留着观察」—— 那就是 XXXXXX sell×2 挂四天的形态。"
    ),
    "holding_bet_ineligible": (
        "**这只票你还持着,而机械红旗门 hard 旗命中**(v6-C 2026-08-27:判据从档案"
        " bet_eligible 换 redflag_daily severity='hard' AND state='flag';**只 flag 不含"
        " no_data** —— 持仓票数据缺位≠踩雷,600276 四旗全中而庭正确判 eligible 是反证标杆,"
        "缺维走证据包标注面)。"
        "🔴 **这不是卖出信号** —— hard 旗只裁**新下注资格**,不裁买卖,不构成对现有仓位的"
        "卖出指令,**处置权在持仓法庭**。它端到这里,是因为「持仓与排雷面的公开矛盾」"
        "此前没有承接对象(与 ISSUE-47 同型),球被踢过来却没人接。"
        "处置 = 本轮给一个**显式终态**三选一:① 继续持有(须逐旗回应并引用 thesis 仍成立的支柱)"
        "② 减仓(须引用结构破坏/逻辑证伪/估值过热之一并附数据 · 哲学第7条③)③ 清仓。"
        "⚠️ 禁「今天先这样」—— 那正是让这类矛盾挂很久的那句话(XXXXXX 教训)。"
    ),
    # v6-C 0826B(2026-08-27)· 保护腿击穿必裁终态
    "guard_breached_no_leg": (
        "**position_guard 保护位已被击穿且按 hard ratchet 不再重挂,而全 armer 面也查不到"
        "任何活的下行保护腿(below ∧ armed ∧ 未过期)⇒ 该仓当前真的无机器保护腿**。"
        "`breached_no_leg` 此前是**静默终态**(XXXXXX 实证:08-18 击穿后 6 个交易日裸奔,"
        "既不重挂、不升级待办、不进任何清单 —— 这个仓靠人记得住在扛)。"
        "处置 = 本轮必须出终态三选一:① 重挂新保护位(显式裁决新价位 —— 走 `record_trade_plan`,"
        "或把新价位写进 `holding_thesis` 的 close_price kill 由 `kill_materialize` 每日物化)"
        "② 减仓 ③ 显式认定该仓当前不需保护(写明理由)。"
        "⚠️ 禁「什么都不裁」—— 无保护必须是一个被裁决过的状态,不是一个没人注意的状态。"
        "✅ **三条路各有机械终态,裁完即消行**:"
        "①挂上活的下行**卖出侧**腿(`arm_side='sell'` ∧ `below` ∧ armed ∧ 未过期 · 任何 armer 均可 · "
        "advisory 也算[用户2026-08-31 拍板:advisory 触发时推信息卡给庭,那就是本仓的保护机制])"
        "⇒ 排除面命中;"
        "②③ 走 `upsert_holding_thesis(guard_waived_reason=...)` 写下豁免(migration 0199)⇒ 排除面命中。"
        "⚠️ **豁免只对本次击穿有效**:判据是 `guard_waived_at >= 击穿时刻`,"
        "日后再次击穿时旧豁免自动失效,庭必须重新裁一次。"
        "🔴 两次订正留档:此前判据只看 `armed_by='position_guard'`(hard ratchet 下恒 NULL)"
        "⇒ 庭 08-23/08-24 两次裁完仍每天照报,并据此推出「38.1% 裸奔 9 个交易日」的假读数"
        "(真值 30.29% 且两仓均有 armed 保护腿);随后的修法又漏了 `arm_side`,"
        "而 `below` 在本仓的规范语义**就是买入侧** ⇒ 一条「跌到 X 就重新研究要不要买」的观察腿"
        "会被当成保护腿把真裸奔的仓抹掉(2026-08-31 补 `arm_side='sell'` 治本)。"
    ),
    "stale_commitment": (
        "**设计权威里带日期的承诺到期了**(来源 `pending_work` · 批5)。"
        "处置口 = `set_status(id, 'resolved'|'dropped', resolution='…')`:办掉写 resolved,"
        "评审判定不必办写 dropped **并写清理由** —— 两者都要留字,静默放着就是这套机制存在的理由。"
        "⚠️ 只端 `confirmed` 的(周会批量确认过「确实还欠着」);机器扫出来的 `detected` 原始堆"
        "**刻意不进每日必办** —— 一次端 292 条 = 第一天就被忽略"
    ),
    # ⚠️ `trigger_no_reason` 已于 2026-08-31(DEC-209)整项退役 —— 键与产它的行一并删除。
    #    完整理由见 `query_pending_rulings_pg` 里原「第九种」那段留痕(搜 `DEC-209`)。
    "stuck_triggered": (
        "🔴 **它是「15:25 日终复位没生效」的探针,不是「你该处置一张单」**"
        "(语义 2026-08-31 · DEC-209 定;口径 2026-09-09 · `pending_work #506` 订正)。"
        "原语义:扳机响了 ≥1 交易日仍未 executed ⇒ 催庭给终态。"
        "现在 15:25 那一趟做的是 **`triggered → armed` 日终复位**(DEC-211 §1.2 撤了"
        "DEC-187 §④「当日判死转 expired」· ⚠️ 本行 09-09 前一直写着旧的那句,"
        "照它排障会去查一个已经不存在的行为),复位时**清 `triggered_at`** ⇒ 本判据"
        "(`status='triggered'` ∧ `triggered_at < today`)在正常运转下仍**恒空**,"
        "但恒空的理由变了。"
        "⇒ **一旦有行,查的是复位这条链**:① 15:25 那趟没跑(scheduler 挂 / 机器没开)"
        "② 单 `expiry` 已到而 §② 段漏收 ③ `transition_plan(armed, eod_sweep)` 被白名单拒。"
        "并且按用户2026-08-31 拍板(略),**触发未成交本身不需要任何人处置** ——"
        "「响了很多次都没成交」由 `trade_plans.ring_count >= 3` 单独推进庭必办卡,不走本项。"
    ),
    "premise_gone": (
        "**卖出侧**预案挂在一只已无持仓的票上 —— 客观不可执行(不是判断,是事实)。"
        "它还会让该 code 一直留在机械事件哨兵的监控集里(ISS-A 的真因)。"
        "同样走 court_dispose 收口"
    ),
    "dead_leg": (
        "这条腿的机械条件写了**不在扳机枚举里的 metric 名** ⇒ 每次核对返 data_missing ⇒ "
        "**该腿永远不会触发**,而台账上看着「有保护 / 有兑现带」。两侧都不报错,所以只能靠"
        "机器数出来。处置:用 `review_trade_plan` 按 details 给的真名重挂该腿"
        "(写入侧 `reject_dead_metric_legs` 已剥离新的[批2 B-1 起降级留痕不拒单],存量得裁决庭点头改)"
    ),
    # 批2 C-4(2026-08-09)· 又一种反向:**系统建议 A、人做了 −A**
    "hm_divergence": (
        "同一只票、同一天,系统建议的方向与你实际的操作相反(**本队列只端这一档** —— "
        "另两档 ±3 日反向 / **同向但幅度差 ≥10pp** 归周会 scorecard,量大不进每日必办)。"
        "**这不是要你解释**"
        "(决策权永远在人 · 哲学1),是系统此前既不记录这件事、也不度量最后谁对 —— "
        "而「我的建议在什么情况下会被推翻、推翻得对不对」正是校准里缺的那一块。"
        "处置:段1 看一眼 `verdict`(t20 alpha 机械判定)——"
        "连续被推翻且**你对** ⇒ 该类建议的判据要重估;连续被推翻而**系统对** ⇒ 该类建议要说得更硬。"
        "⚠️ 本行**不进胜率分母**(winrate_strata 只喂 scheduled_task,那道硬过滤不动)"
    ),
    # 批2 A-2(2026-08-09)· 反向的一种:**落地了,账上却对不上号**
    "execution_unlinked": (
        "这笔成交已落库,但同向预案仍停在 armed/triggered ⇒ **没连回任何一张预案** ⇒ "
        "该预案永远到不了 executed,会一路被体检报成 `stuck_triggered`,而真相是它已经成交了。"
        "处置:确认是这张预案成交了就调 `review_trade_plan(action='court_dispose', ruling='已成交,"
        "决策 <decision_id>')`;确实是计划外成交则照实写明。"
        "**手工更正走 record_execution 时,把卡上的「裁决凭据 决策 xxxxxxxx」(直接成交期 = 指令行的决策号)传进去就会自动连上**"
    ),
    "execution_unlinked_ambiguous": (
        "一笔成交同时落在**多张**同向预案的窗口里 ⇒ 系统**一张都没标 executed**(刻意):"
        "盲标等于用一笔成交声称多张预案都执行了,而这张账的下游是反事实台账与转化率 KPI —— "
        "往那里写假话比留一条待办更贵。处置:认领其中真正对应的那张走 court_dispose,"
        "其余按未执行处置(它们会照常进反事实台账,这是对的)"
    ),
    # 🔴 "dossier_stalled" 键已随 v6-C 退役删除(2026-08-27 · E 组方案 C 执行):
    #   判据源 dossier_queue 随切换清账全 superseded 后恒空(队列制废除 · 拍板 #2);
    #   停滞检测由 memo_batch watchdog 判死窗接管。**不是标记退役,是删除**(DEC-183 疫苗)。
}


def _stale_commitment_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """第八种(批5 · 2026-08-10)· 设计权威里**带日期的承诺到期了没人办**.

    ⚠️ 判据不在这里,在 `src/db/pending_work.py::due_items`(单一真相 · 周会与本处同源)。
    只端 `status='confirmed'` 且 `due_date <= today` 的日期型条目 —— `detected` 的原始堆
    (首灌 37 条 + 机器扫)走周会批量确认,**刻意不进每日必办**:
    一次端 292 条上桌 = 第一天就被忽略 = 又造一个没人看的东西。

    取数失败 → 返空(本种降级不阻断整张必办队列 · 与其余八种同纪律)。
    """
    from src.core.time_utils import today_cn
    from src.db.pending_work import due_items

    try:
        items = due_items(conn, today_cn(), limit=limit)
    except Exception as e:  # noqa: BLE001 · 本种降级不阻断队列
        logger.warning(
            f"query_pending_rulings · stale_commitment 取数失败 · {type(e).__name__}: {e}"
        )
        return []
    return [
        {
            "decision_id": None,
            "code": None,
            "name": None,
            "pending_work_id": it["id"],
            "trade_date": it["due_date"].isoformat() if it.get("due_date") else None,
            "source": it.get("source_doc"),
            # category 必须上卡面:一条到期的 `calendar`(如 2027-01-31 激进期回滚)与一条到期的
            # `defect`,读法完全不同,而它们在这个队列里此前长得一模一样。
            "details": (
                f"[{it.get('category') or '未定类'}] 逾期 {it.get('overdue_days')} 天 · {it['item']}"
                f"({it.get('source_doc') or '?'} {it.get('source_section') or ''})"
            ),
            "pending_kind": "stale_commitment",
            "why_pending": _STUCK_WHY["stale_commitment"],
        }
        for it in items
    ]




def _dead_leg_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """空转腿 · 同一张必办队列的第三种(DEC-173 收尾批 · 2026-08-09).

    ⚠️ 为什么必须进 `query_pending_rulings` 而不是只留在 19:15 体检:
    `ledger_health.leg_never_fires` 只写日志与 job 回执 —— **没有任何裁决路径读它**。
    检出了但没人看见 = 跟没检出一个样(这正是本批一直在治的那类病)。
    进这张队列 = 裁决庭段1 现成的「必办」流程直接捞到,**规则文本零新增**(铁律36 零和)。
    """
    from src.fetch.plan_triggers import lint_tail_metrics

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(DEAD_LEG_PLANS_SQL, {"non_terminal": PLAN_NON_TERMINAL_STATUS, "limit": 500})
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in rows:
        for leg in r.get("legs") or []:
            problems = lint_tail_metrics(leg.get("mechanical_checks"), leg.get("leg"))
            if not problems:
                continue
            out.append(
                {
                    "plan_id": str(r["plan_id"]),
                    "code": r["code"],
                    "name": r.get("name"),
                    "side": r["side"],
                    "status": r["status"],
                    "track": r.get("track"),
                    "trade_date": r["trade_date"].isoformat() if r.get("trade_date") else None,
                    "expiry": r["expiry"].isoformat() if r.get("expiry") else None,
                    "leg": leg.get("leg"),
                    "details": "; ".join(problems),
                    "pending_kind": "dead_leg",
                    "why_pending": _STUCK_WHY["dead_leg"],
                }
            )
            if len(out) >= limit:
                return out
    # ⚠️ 批2 B-3(2026-08-09)· 补 ledger 腿 —— 与 `ledger_health` 同一份探测面(两处 import 同两条 SQL)。
    #   P0-1 分流后盘中价格腿的条件住 trigger_ledger,plan.legs 里只剩 trigger_id 引用,
    #   上面那段**从设计上看不见它们**。只扫 armed:终态腿不是「永远不会响」,报了也无事可做。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(DEAD_LEG_LEDGER_SQL, {"limit": 500})
        grows = [dict(r) for r in cur.fetchall()]
    for g in grows:
        leg_kind = "auction" if str(g.get("valid_window") or "") == "t+1_auction" else g.get("leg")
        problems = lint_tail_metrics(g.get("mechanical_checks"), leg_kind)
        if not problems:
            continue
        out.append(
            {
                "plan_id": str(g["playbook_id"]) if g.get("playbook_id") else None,
                "trigger_id": g.get("trigger_id"),
                "code": g["code"],
                "name": g.get("name"),
                "side": g.get("side"),
                "status": g["status"],
                "track": g.get("track"),
                "trade_date": g["trade_date"].isoformat() if g.get("trade_date") else None,
                "expiry": g["expiry"].isoformat() if g.get("expiry") else None,
                "leg": g.get("leg") or g.get("valid_window"),
                "details": "; ".join(problems),
                "pending_kind": "dead_leg",
                "why_pending": _STUCK_WHY["dead_leg"],
            }
        )
        if len(out) >= limit:
            return out
    return out


_UNLINKED_FILL_SQL = """
SELECT d.decision_id, d.stock_code AS code, s.name, d.action_type::text AS action_type,
       d.decision_date::date AS fill_date, d.source
FROM decisions d
LEFT JOIN stocks s ON s.code = d.stock_code
WHERE d.decision_class = 'execution' AND d.actually_executed
  AND d.domain = 'stocks' AND d.stock_code IS NOT NULL
  AND d.decision_date >= now() - make_interval(days => %(days)s)
ORDER BY d.decision_date DESC
LIMIT %(limit)s
"""


def _unlinked_fill_rows(conn: Any, *, limit: int, days: int = 7) -> list[dict[str, Any]]:
    """成交连不回预案 · 同一张必办队列的第六种(批2 A-2 · 2026-08-09).

    ⚠️ **判据是派生的,不新建表**:连线成功的成交会把那张预案转 `executed`,
    于是它就不再落在候选状态集里 ⇒ 「今天成交了、而同向预案仍在 armed/triggered」
    本身就是「没连上」的充分证据。零 migration、零回填、旧行自动可查。

    ⚠️ 回看窗 = `max(days_back, 7)`(**刻意有下限**):调用方默认 `days_back=3`,
    而「没连上」是**状态**不是**事件** —— 一笔周五的成交挂到周一才被看见是常态,
    按 3 天截会让积压静默消失(和 `dead_leg`/`dossier_stalled` 那几种按状态扫是同一道理)。

    两种形态 why_pending 不同(处置动作不一样,合并成一句话会两边都办不了):
      - 候选 **>1**:一笔成交同时落在多张预案窗口里 ⇒ **系统故意一张都没标**
        (盲标 = 用一笔成交声称多张预案都执行了,而这张账的下游是反事实台账与转化率 KPI)
      - 候选 **=1**:该连没连上(批2 A-2 之前的存量,或成交回报没带 decision_id)
    """
    from src.db.trade_plans import unlinked_fill_candidates

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_UNLINKED_FILL_SQL, {"days": days, "limit": 200})
        fills = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for f in fills:
        side_group = "buy" if str(f["action_type"]) in ("buy", "conditional_buy") else "sell"
        cands = unlinked_fill_candidates(
            conn, code=str(f["code"]), side_group=side_group, fill_date=f["fill_date"]
        )
        if not cands:
            continue  # 计划外成交 —— 属人机分歧范畴(批2 C-4),不在这里重复报
        ambiguous = len(cands) > 1
        out.append(
            {
                "decision_id": str(f["decision_id"]),
                "code": f["code"],
                "name": f.get("name"),
                "action_type": f["action_type"],
                "trade_date": f["fill_date"].isoformat() if f.get("fill_date") else None,
                "source": f.get("source"),
                "candidate_plan_ids": [str(c["plan_id"]) for c in cands],
                "details": (
                    f"{f['action_type']} @{f['fill_date']} · 同向候选预案 {len(cands)} 张 · "
                    + " | ".join(f"{str(c['plan_id'])[:8]}:{c['status']}" for c in cands)
                ),
                "pending_kind": "execution_unlinked",
                "why_pending": (
                    _STUCK_WHY["execution_unlinked_ambiguous"]
                    if ambiguous
                    else _STUCK_WHY["execution_unlinked"]
                ),
            }
        )
        if len(out) >= limit:
            break
    return out


def _divergence_rows(conn: Any, *, limit: int, days: int = 7) -> list[dict[str, Any]]:
    """人机分歧 · 同一张必办队列的第七种(批2 C-4 · 2026-08-09).

    ⚠️ 判据 + 事后归因都在 `src/db/human_machine_divergence.py`(单一真相 · 周会 scorecard 同源)。
    **只端同日反向档(`registered`)** —— 另两档(`candidate` ±3 日反向 / `magnitude` 同向
    幅度分歧)量大得多,进每日必办等于第一天就被忽略(FIXPLAN §0 纪律)。
    它们的读口是周会的 `query_divergence_scorecard`(PLAN 7.9 新增)。
    ⚠️ 原 docstring 写死「±3 交易日窗真核 79 对」—— 那是 2026-08-09 的快照,
    2026-09-03 现查是 33 对。**当期真值走 scorecard 现查,别在这里抄数。**
    """
    from src.db.human_machine_divergence import divergence_rows

    rows = divergence_rows(conn, days=days, grade="registered", limit=limit)
    for r in rows:
        r["pending_kind"] = "hm_divergence"
        r["details"] = (
            f"{r['sys_date']} 系统 {r['sys_action']} ← 你 {r['human_action']}"
            f"({r['human_source']})· 事后:{r['verdict']}"
            + (f" t20α={r['t20_alpha']:+.2f}" if r.get("t20_alpha") is not None else " (未熟)")
        )
        r["why_pending"] = _STUCK_WHY["hm_divergence"]
    return rows


def _ledger_health_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """账本体检 ④⑤⑥ · 同一张必办队列的第五种(批0 0.2 · 2026-08-09).

    ⚠️ 为什么必须进这里:`ledger_health` 每交易日 19:15 老实跑完全部项,而**它的产出没有读方**
    —— APScheduler 丢弃 job 返回值,PG 无结果表,docstring 说的「job 回执」这个载体不存在,
    正常命中时连日志都不写。每一项都如此(⑦⑧⑨ 只是判据被 MCP 另跑一遍复用)。

    🔴 **只端 `queue=True` 的那几项** —— ①②③ 是 0115 前存量的历史欠账,
    天天端进必办队列 = 队列第三天就没人看了。
    判据、路由与**哪几项进队列**都在 `src/db/pending_rulings.LEDGER_CHECKS`(单一真相),
    此处只端出。
    ⚠️ 2026-08-19:本段原来硬写着「跑完**九项**」+「只端**三项**(轨道漂移/论点缺行/触发器写反)」,
    加第 11 项 `orphan_leg`(queue=True)时两个数**同时漂了**。已改引用式 ——
    铁律 40.3 #1「能引用就不要复制数字」,而这里复制的是**别处结构自己就能答的数**。
    """
    out: list[dict[str, Any]] = []
    for key in QUEUED_LEDGER_CHECKS:
        meta = LEDGER_CHECKS[key]
        try:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(ledger_check_sql(key))
                rows = [dict(r) for r in cur.fetchall()]
        except Exception as e:  # noqa: BLE001 · 单条体检失败隔离(一条挂不拖垮其余 · 同 job 侧纪律)
            logger.warning(f"query_pending_rulings · 体检 {key} 失败 · {type(e).__name__}: {e}")
            conn.rollback()
            continue
        for r in rows:
            out.append(
                {
                    "code": str(r.get("code") or ""),
                    "details": f"{key} · {r.get('details') or ''}",
                    "check_key": key,
                    "pending_kind": "ledger_health",
                    "why_pending": f"{meta['desc']} —— {meta['why']}",
                }
            )
            if len(out) >= limit:
                return out
    return out


# 🔴 `_stalled_dossier_rows`(第四种 · 加急覆盖工单停滞)已随 v6-C 退役删除(2026-08-27):
#   判据源 dossier_queue 随切换清账全 superseded 后恒空(队列制废除);停滞检测由
#   memo_batch watchdog 判死窗接管。**不是标记退役,是删除**(DEC-183 疫苗)。


def _holding_bet_ineligible_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """持仓票 hard 红旗命中 · 同一张必办队列的第十种(2026-08-16 立 · v6-C 2026-08-27 换判据).

    ## 治什么(DESIGN-C §N 那行「XXXXXX 冲突」· 教训段保留)

    真核 @2026-08-16:`XXXXXX` 持仓 **N**、`holding_horizon='core'`,
    而它的覆盖档案判「不够格下注」——那句话**没有承接对象**,球被踢过去没人接
    (与 ISSUE-47「veto_rule 里的求裁问题无人承接」同型)。排雷面能否决**新**下注,
    却对**已在手上**的同一只票只能留一句话 ⇒ 必办队列必须有这一项。

    ## v6-C 换判据(E 组方案 · C 执行)

    档案 bet_eligible 随闸门 18 翻转退役 ⇒ 判据换 **redflag_daily hard 旗**:
    `severity='hard' AND state='flag'` · **只 flag 不含 no_data** —— 持仓票数据缺位
    ≠ 踩雷(600276 四面机械旗全命中而庭以完整证据正确判 eligible = 反证标杆;
    no_data 走证据包缺维标注面,不进必办队列)。pending_kind 名保留(读方兼容)。

    ## 🔴 它**不是**卖出信号(这一句别删)

    hard 旗只裁**新下注资格**,不裁买卖。端上来是让法庭**给一个显式终态**
    (继续持有[逐旗回应] / 减 / 清),禁「今天先这样」;**不是**让机器替人判卖。
    """
    # 🔴 DEC-215 §1.3 / PLAN 6.6:SQL 只管**分组关系**(哪只票挂哪几面 hard 旗),
    #    占比一律由 `holdings.exposure_map()` 的派生真占比在 python 侧补 —— 原实现
    #    直接读 raw 意图列并按它排序,而那个数**永不随行情变**(生产实测高估 9.12pp)。
    from src.db.holdings import exposure_map

    expo = exposure_map()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT h.code, h.name, h.holding_horizon,
                   array_agg(r.flag_id ORDER BY r.flag_id) AS hard_flags,
                   max(r.as_of) AS flag_as_of
            FROM holdings h
            JOIN redflag_daily r ON r.code = h.code
                AND r.as_of = (SELECT max(as_of) FROM redflag_daily)
            WHERE h.closed_at IS NULL
              AND r.severity = 'hard' AND r.state = 'flag'
            GROUP BY h.code, h.name, h.holding_horizon
            ORDER BY h.code
            LIMIT %(limit)s
            """,
            {"limit": limit},
        )
        rows = [dict(r) for r in cur.fetchall()]
    rows.sort(key=lambda r: -float((expo.get(str(r["code"])) or {}).get("exposure_pct") or 0.0))
    out: list[dict[str, Any]] = []
    for r in rows:
        _e = expo.get(str(r["code"])) or {}
        _pv = _e.get("exposure_pct")
        pct = float(_pv or 0.0) * 100.0
        r["exposure_pct"] = float(_pv) if _pv is not None else None
        r["exposure_basis"] = _e.get("basis")
        flags = [str(f) for f in (r.get("hard_flags") or [])]
        r["hard_flags"] = flags
        if r.get("flag_as_of") is not None:
            r["flag_as_of"] = r["flag_as_of"].isoformat()
        r["pending_kind"] = "holding_bet_ineligible"
        # DEC-215 §1.3:算不出真占比的行显 `?`(缺位明标 · 不冒充真值)
        _pct_txt = f"{pct:.2f}%" if _e.get("basis") == "derived" else f"{pct:.2f}%?"
        r["details"] = (
            f"持仓 {_pct_txt} · hard 红旗 {len(flags)} 项 "
            f"[{','.join(flags)}] · as_of {r['flag_as_of']}"
        )
        r["why_pending"] = _STUCK_WHY["holding_bet_ineligible"]
        out.append(r)
    return out


def _guard_breached_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """第十二种(v6-C 0826B · 2026-08-27)· **保护位击穿后无腿在位,必须被裁一次**.

    `breached_no_leg` 此前是静默终态(XXXXXX 实证:08-18 ratchet_floor N 被击穿起
    6 个交易日该仓无任何机器保护腿 —— 既不重挂、不升级待办、不进任何清单)。
    判据与 `_guard_view` 同源(全部未清仓持仓 · W1-16 起不按已退役的 holding_horizon 过滤 ∧
    armed_value 空 ∧ ratchet_floor 非空)——
    guard_* 是 **LATERAL 派生**(position_guard 腿聚合 · 窗口=max(本周期建仓, 最近除权),
    与 `_V8_HOLDINGS_SQL` 逐字同口径,不是 holdings 表列 —— 首版直查表列被测试当场抓红)。
    挂腿权归持仓法庭(dossier/机器不越权)—— 本行只保证**这件事必须被裁一次**。

    🔴 **2026-09-03 · DEC-213 §1.3 / PLAN 4.8 · 本行的语义变了(判据没变)**:
    hard ratchet「击穿不重挂」已被拍板 DEC-210 B-1 **改判**,`position_guard` 现在击穿后
    照常重挂(退让留痕 `retreat_log`)。⇒ `guard.armed_value IS NULL` **不再是设计常态**,
    它现在只可能来自**数据面的洞**(峰值/ATR/成本全缺 · fired 未处置 · 撤防后未重挂)。
    命中数应从「每天都有」掉到「基本为 0」;仍然命中 = 真的有洞,值得当天查,
    不能再用「hard ratchet 就是这样」解释掉。
    ⚠️ 写入侧 `position_guard.run_position_guard` 的 `unprotected` 也已同批加上
    下面那条「其它 armer 活保护腿」排除面 —— 此前只有本面有,两面对同一只票各说各话。

    ## 🔴 2026-08-30 治本:本行此前**结构上不可销**(用户拍板轮实测)

    病灶有两层,而且第二层把第一层放大成了假故障:

    1. **判据只看 `armed_by='position_guard'`,文案却写整仓结论**。
       hard ratchet 的设计就是「击穿后 position_guard 层**永远**不再武装」⇒
       `guard.armed_value` 恒 NULL ⇒ **这个条件一旦成立就再也不会不成立**。
       而 `why_pending` 写的是「该仓当前无任何机器保护腿」——
       一个 **armer 范围内**的事实被写成了 **position 范围**的结论。
    2. 于是**庭裁过了也销不掉**。实测:持仓法庭 2026-08-23 对 XXXXXX 裁「以 kill⑤ N
       补位」、2026-08-24 对 XXXXXX 裁「硬止损 178 升格为本仓唯一机器保护位」,
       两条都写进了 `holding_thesis` 且 `kill_materialize` 每交易日真物化成 armed 腿
       —— **而本行一天都没少报**。上一轮据此写出「合计 38.1% 仓位裸奔 9 个交易日」
       并接进 18:20 运维日报的 **urgent** 卡 ⇒ **每天一张 urgent 卡说一件已经裁过的事**,
       正是 `read_pool_composition` 里那句「假故障是训练人忽略告警最快的方式」。

    ⇒ 治法:**加一条「其它 armer 的活保护腿」排除面**。庭一旦以任何形式挂上
    下行价格腿(kill_materialize / research_court / user_adhoc …),这个仓就**有保护**,
    本行必须消失 —— 那才是「被裁过了」的可观测证据。
    ⚠️ 只认 `trigger_type='below'` 且 `status='armed'` 且**未过期**的腿:
    上行兑现腿(above 520 那种)不是保护,`fired`/`disarmed` 的腿更不是
    (那正是 `dead_leg_live_plan` 在治的假可执行性,不能在这里反过来当保护认)。

    ⚠️ **`position_size` 改读派生真占比**。原查 `h.position_size` 是 holdings 表原始列
    (= 建仓时的**意图**比例),与 `list_active_holdings` 的 v8 派生真占比不是一个数:
    实测 XXXXXX 表列 N vs 派生 N · XXXXXX 表列 N vs 派生 N
    —— 上一轮那句「合计 38.1%」就是这么来的,真值是 30.29%。
    同一个数两处口径 = 本项目病史第一复发点,这里收口到 `_V8_HOLDINGS_SQL` 同源派生式。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            -- DEC-215 §1.3 · raw 意图列改名 `intent_pct`(这里是**派生取不到时的回落值**,
            --   取到派生就用派生 · 见下方 `derived_pct` 与 basis 标注)
            SELECT h.code, h.account_id, h.name, h.intent_pct AS position_size,
                   h.holding_horizon,
                   guard.ratchet_floor AS guard_ratchet_floor,
                   guard.last_fired_at AS guard_last_fired_at,
                   -- 🔴 B2-1(2026-09-08)· B 层**最优承接位**带出来 ——
                   --    下面那条 NOT EXISTS 把「B 层有腿」整仓判绿,而**有腿 ≠ 接住了**:
                   --    真核三只持仓,B 层最优腿分别比 A 层线低 3.8pct / 9.9pct / 8.1pct
                   --    (300137 10.70 vs 11.13 · 300502 372.30 vs 413.03 · 688008 178.00 vs 193.69)。
                   --    ⚠️ **不能改成「B 必须 ≥ ratchet_floor 才算承接」** —— A 层线是被击穿的,
                   --    价格已经跌到它下面,任何还活着的 B 腿必然更低 ⇒ 那条判据会**恒红**
                   --    (正是本文件上一轮踩过的「加 tier 判据把刚治好的病带回来」同型)。
                   --    ⇒ 正解:**不改绿判据,把承接位印出来**,让庭看得见保护被放松了多少。
                   (SELECT max(p.value) FROM trigger_ledger p
                     WHERE p.code = h.code AND p.armed_by <> 'position_guard'
                       AND p.status = 'armed' AND p.arm_side = 'sell'
                       AND p.trigger_type = 'below' AND p.value IS NOT NULL
                       AND (p.expiry IS NULL OR p.expiry >= CURRENT_DATE)) AS b_layer_value
            FROM holdings h
            """
            + _guard_laterals_sql("h")
            + """
            WHERE h.closed_at IS NULL
              -- 🔴 W1-16(2026-09-11 · AUDIT-2026-09-11 N15):原来这里按 holding_horizon 排除 core / t1 的整句删除。
              --    DEC-218 D5 三轨退役后新仓写 NULL,`NULL NOT IN (…)` = NULL ⇒ 下一笔新买入永远进不了必办。
              AND guard.armed_value IS NULL
              AND guard.ratchet_floor IS NOT NULL
              -- 🔴 2026-08-30 治本(见 docstring):庭一旦以**任何 armer** 挂上活的下行价格腿,
              --    这个仓就有保护 ⇒ 本行必须消失。没有这条,hard ratchet 让上面那个
              --    `guard.armed_value IS NULL` 永远成立 = 结构上不可销的行。
              --    ⚠️ 只认 below ∧ armed ∧ 未过期:上行兑现腿不是保护;
              --    fired/disarmed 的腿更不是(那正是 dead_leg_live_plan 在治的假可执行性)。
              --
              -- 🔴 2026-08-31 补 `arm_side='sell'` —— 首版漏了它,而漏掉的后果是**反向的**:
              --    `below` 在本仓的规范语义**就是买入侧**(`trigger_dashboard.py` 把它渲染成
              --    「⬇ 回调买点」· `plan_card_blocks` 默认 `side='buy' if ttype=='below'`),
              --    而 `arm_side` 由 `action_on_fire` 的中文关键词猜出来、**缺省是 'buy'**
              --    (`trigger_ledger.arm_side_of` → `_is_buy_side`)。
              --    实例:`dossier_gate_materialize` 每日 08:35 挂的 advisory 观察腿
              --    (`_TYPE_MAP={'price_below':'below'}` · `action_on_fire` 里只有「买」没有「卖」
              --     ⇒ `arm_side='buy'`),而它的取数面是 `coverage_dossier WHERE status='active'`
              --    **不排除持仓票** ⇒ 一条「跌到 X 就重新研究要不要买」的腿会被当成保护腿,
              --    把一个真正没有下行保护的仓从队列和 18:20 urgent 卡上一起抹掉。
              --    ⚠️ **刻意不加 `tier='executable'`**:真库实测 300502 唯一的保护腿
              --    `#1594`(kill① 硬止损 372.30 · kill_materialize)是 `tier='advisory'`,
              --    加 tier 判据会让它当天退回「结构上不可销」= 把刚治好的病带回来。
              --    「advisory 也算保护」是用户2026-08-31 当场拍板的口径:
              --    advisory 腿触发时推信息卡给持仓法庭,那就是这个仓的保护机制。
              AND NOT EXISTS (
                  SELECT 1 FROM trigger_ledger p
                  WHERE p.code = h.code
                    AND p.armed_by <> 'position_guard'
                    AND p.status = 'armed'
                    AND p.arm_side = 'sell'
                    AND p.trigger_type = 'below'
                    AND p.value IS NOT NULL
                    AND (p.expiry IS NULL OR p.expiry >= CURRENT_DATE)
              )
              -- 🔴 2026-08-31 · 处置②③ 的机械终态(migration 0199)。
              --    上面那条 NOT EXISTS 只给了处置①(重挂保护位)一个出口;
              --    ② 减仓(非清仓)与 ③ 显式认定不需保护 **裁完照报**,而本行现在会把
              --    18:20 运维日报整卡拉 urgent ⇒ 「每天一张 urgent 卡说一件已经裁过的事」。
              --    ⚠️ 判据比的是**时刻不是 bool**:豁免必须晚于本次击穿才算数,
              --    否则一次旧豁免会把日后一次全新的击穿一起消音(见 0199 docstring)。
              AND NOT EXISTS (
                  SELECT 1 FROM holding_thesis ht
                  WHERE ht.account_id = h.account_id
                    AND ht.code = h.code
                    AND ht.guard_waived_at IS NOT NULL
                    AND (guard.last_fired_at IS NULL OR ht.guard_waived_at >= guard.last_fired_at)
              )
            -- DEC-215 §1.3:SQL 只给稳定序,按真占比排在 python 侧(派生优先)
            ORDER BY h.code
            LIMIT %(limit)s
            """,
            {"limit": limit},
        )
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return []
    derived_pct = _derived_position_size_by_key(conn)
    out: list[dict[str, Any]] = []
    for r in rows:
        # 🔴 口径收口(见 docstring):`h.position_size` 是**意图**比例,与 list_active_holdings
        #    的派生真占比不是一个数。取不到派生值时如实回落表列并在文案里标 basis。
        # 🔴 2026-08-31 · 键必须是 `(account_id, code)` 不是 `code`:`holdings` 主键就是这个二元组
        #    (migration 0078),`apply_derived_position_size` 也是**按账户**算权益分母 ⇒
        #    同一只票在两个账户里有两个不同的真占比。按 code 单键收口会让后迭代的那个账户
        #    覆盖前一个,于是「击穿的那个仓」可能印着另一个账户的占比。
        code = str(r["code"])
        key = (str(r.get("account_id") or MAIN_ACCOUNT), code)
        basis = "derived" if key in derived_pct else "fallback"
        size = derived_pct.get(key, float(r["position_size"] or 0.0))
        pct = size * 100.0
        r["position_size"] = size
        r["position_size_basis"] = basis
        if r.get("guard_ratchet_floor") is not None:
            r["guard_ratchet_floor"] = float(r["guard_ratchet_floor"])
        if r.get("guard_last_fired_at") is not None:
            r["guard_last_fired_at"] = r["guard_last_fired_at"].isoformat()
        r["pending_kind"] = "guard_breached_no_leg"
        r["details"] = (
            f"持仓 {pct:.2f}%({basis})· ratchet_floor "
            f"{r['guard_ratchet_floor']} 已击穿 · 击穿时刻 {r['guard_last_fired_at'] or '未记录'} · "
            "position_guard 层无腿,且**全 armer 面也查不到活的下行保护腿**"
        )
        r["why_pending"] = _STUCK_WHY["guard_breached_no_leg"]
        out.append(r)
    # DEC-215 §1.3:排序键换成**派生后**的真占比(原 SQL 按 raw 意图列排 ⇒ 次序停在建仓当天)
    out.sort(key=lambda x: -float(x.get("position_size") or 0.0))
    return out


def _derived_position_size_by_key(conn: Any) -> dict[tuple[str, str], float]:
    """{(account_id, code): 派生真占比} · 装配走 `_derive_rows` 单一实现(不在此另写一份).

    🔴 为什么要**整账户全集**:派生式是 市值 ÷ 账户权益,而权益 = cash + Σ 全部持仓市值。
    只取「击穿的那几只」算不出分母 —— 那会得到一个看着像真占比、其实分母残缺的数,
    正是 DEC-132 F5 已经抓过一次的形状。
    ⚠️ 拿不到(cash 为空 / 缺股数现价)时**返回空 dict 而不是编一个** ——
    调用方据此回落表列并如实标 `fallback`(缺失语义不许混,铁律)。

    🔴 **键是 `(account_id, code)`(2026-08-31 治本)**:`holdings` 主键就是这个二元组
    (migration 0078 · 种子 `main` / `intraday_catalyst` 等),而 `apply_derived_position_size`
    **按 account 分组算权益** ⇒ 同票在两个账户里是两个不同的真占比。首版按 `code` 单键收口,
    后迭代的账户会静默覆盖前一个,于是击穿的那个仓可能印着另一个账户的数 ——
    与它要治的「38.1% 假读数」是同一个形状,只是低了一维。

    🔴 **装配复用 `_derive_rows`(本文件 :183)**:取数 SQL + cash_by_account 归集 +
    `apply_derived_position_size` 这三步在本仓已有三份实现,首版又抄了第四份。
    这里只保留取数,装配交回单一实现 —— 「同一概念两份实现」是本项目病史第一复发点。
    """
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT h.code, h.account_id, h.direction, h.quantity_shares,"
                "       h.current_price, h.intent_pct AS position_size, a.cash AS account_cash"
                "  FROM holdings h"
                "  LEFT JOIN accounts a ON a.account_id = h.account_id"
                " WHERE h.closed_at IS NULL"
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 派生拿不到不毁整条队列(降级只朝 fallback)
        # 🔴 必须 rollback:psycopg 里一条 SQL 失败会把**整个事务**打成 aborted,
        #    后续任何 execute 都会抛 InFailedSqlTransaction。本函数虽然目前排在最后一个
        #    行生成器里,但「靠调用顺序保证正确」不是设计 —— 同文件 `_ledger_health_rows`
        #    的异常分支就是这么做的(:1688),这里对齐。
        conn.rollback()
        logger.warning(f"query_pending_rulings · 派生占比读取失败 · {type(e).__name__}: {e}")
        return {}
    return {
        (str(r.get("account_id") or MAIN_ACCOUNT), str(r["code"])): float(r["position_size"])
        for r in _derive_rows(rows)
        if r.get("position_size_basis") == "derived" and r.get("position_size") is not None
    }


def _superseded_plan_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """第十一种(DEC-199 §4.6)· 同 (code,side,pipeline) 跨日多条 born/armed → 老单出行.

    读侧**无状态真查**(不依赖 15:25 标记 —— 标记是审计尾,检测每次现算,盘中新挂的
    重复单也逮得住)。老单 = 组内 created_at 非最新的全部。
    """
    # 🔴 分区必须含 account_id(08-21 复核轮 MAJOR-1 · 与 close_trigger 写侧同口径):
    # DEC-150 sleeve 隔离下跨账户同票同向是合法并存,不是重复。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            WITH dup AS (
                SELECT plan_id, account_id, code, side, pipeline, trade_date, status, origin,
                       created_at,
                       max(created_at) OVER (PARTITION BY account_id, code, side, pipeline)
                           AS newest,
                       count(*) OVER (PARTITION BY account_id, code, side, pipeline) AS n
                FROM trade_plans WHERE status IN ('born','armed')
            )
            SELECT d.plan_id, d.account_id, d.code, s.name, d.side, d.pipeline, d.trade_date,
                   d.status, d.origin,
                   (SELECT d2.plan_id FROM dup d2
                     WHERE d2.account_id=d.account_id AND d2.code=d.code
                       AND d2.side=d.side AND d2.pipeline=d.pipeline
                       AND d2.created_at=d.newest LIMIT 1) AS newer_plan
            FROM dup d LEFT JOIN stocks s ON s.code = d.code
            WHERE d.n > 1 AND d.created_at < d.newest
            ORDER BY d.code, d.created_at
            LIMIT %(limit)s
            """,
            {"limit": limit},
        )
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in rows:
        r["plan_id"] = str(r["plan_id"])
        r["newer_plan"] = str(r["newer_plan"]) if r.get("newer_plan") else None
        if r.get("trade_date") is not None:
            r["trade_date"] = r["trade_date"].isoformat()
        r["pending_kind"] = "superseded_pending_court"
        r["details"] = (
            f"老单 {r['plan_id']}({r['trade_date']} · {r['status']} · {r.get('origin')} · "
            f"账户 {r.get('account_id')})与新单 {r['newer_plan']} 同账户同标同向并存"
        )
        r["why_pending"] = _STUCK_WHY["superseded_pending_court"]
        out.append(r)
    return out


def _stuck_plan_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """悬空**预案**(载体有但卡住)· 与 query_pending_rulings 同一张必办队列"""
    from src.core.time_utils import today_cn

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            STUCK_PLANS_SQL,
            {
                "today": today_cn(),
                "sell_sides": PLAN_SELL_SIDES,
                "non_terminal": PLAN_NON_TERMINAL_STATUS,
                "limit": limit,
            },
        )
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in rows:
        r["plan_id"] = str(r["plan_id"])
        if r.get("source_decision_id") is not None:
            r["source_decision_id"] = str(r["source_decision_id"])
        for k in ("trade_date", "expiry", "triggered_at"):
            if r.get(k) is not None:
                r[k] = r[k].isoformat()
        if r.get("target_position_pct") is not None:
            r["target_position_pct"] = float(r["target_position_pct"])
        r["pending_kind"] = r.pop("stuck_kind")
        r["stuck_days"] = int(r["stuck_days"] or 0)
        r["why_pending"] = _STUCK_WHY[r["pending_kind"]]
        out.append(r)
    return out


def _guard_downgraded_rows(conn: Any, *, limit: int) -> list[dict[str, Any]]:
    """🔴 **B2-1(2026-09-08)· A 层断 且 B 层未显式承接** —— `guard_breached_no_leg` 的另一半。

    ## 它补的是哪个洞

    `_guard_breached_rows` 的绿判据是「**B 层有任何一条活的下行卖腿 ⇒ 整仓判绿**」。
    2026-08-30 加这条排除面是对的(没有它,hard ratchet 让那一行结构上不可销),
    但它把「**有腿**」当成了「**接住了**」—— 而这两件事差一个价位。

    **真核三只持仓(2026-09-08)**:B 层最优腿分别比 A 层线低 **3.8% / 9.9% / 8.1%**
    (300137 N vs N · 300502 N vs N · 688008 N vs N)。
    ⇒ A 层一旦击穿,这个仓的保护位就**被静默放松了 8~10%**,而队列上一行都不会有。

    ## 为什么不是「把绿判据改严」

    最直觉的写法是「B 必须 ≥ `ratchet_floor` 才算承接」—— **那条判据会恒红**:
    `ratchet_floor` 是**被击穿的**那条线,价格已经跌到它下面,任何还活着的 B 腿必然更低。
    恒红 = 没有检查器(`DEC-196` 的死法),正是本文件上一轮踩过的
    「加 `tier` 判据把刚治好的病带回来」同型。

    ⇒ 正解 = **另开一类**:不动原来那条绿判据(它防的是常态红),
    而把「A 断 ∧ B 比 A 低 ∧ **庭没有显式认过这个更低的位**」单独端上桌。

    ## 终态(不是又一条只会滚的行)

    复用 **`holding_thesis.guard_waived_at`**(migration 0199 已有):
    庭显式认定「就用这个更低的位」⇒ 写豁免 ⇒ 本行消失。
    ⚠️ 判据比的是**时刻**:豁免必须晚于本次击穿才算数(同 0199 的口径,不另造)。

    ## 🔴 如果这道闸是错的,会长什么样(§0.2 新闸三件之三)

    · **错在太松**:某仓 A 断、B 低很多,而本闸没报 ⇒ 事后看该仓在 B 位之上一路阴跌无人问;
    · **错在太紧**:天天报同一批仓而庭每次都判「B 位就够」⇒ 说明「低于 A 层」这个判据
      本身不是庭在意的东西,那时应改成「低于 A 层**且**低于某个真实风险口径」,而不是加豁免。
    留痕:本类每次出现都带 `b_layer_value` / `gap_pct`,进 18:20 日报可逐日回看。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT h.code, h.account_id, h.name, h.intent_pct AS position_size,
                   h.holding_horizon,
                   guard.ratchet_floor AS guard_ratchet_floor,
                   guard.last_fired_at AS guard_last_fired_at,
                   b.best AS b_layer_value
            FROM holdings h
            """
            # 🔴 #1018(2026-10-27):此处原是一份**不带周期窗**的 guard 汇总 ⇒ 上一持仓周期的旧腿抬高 A 层位
            + _guard_laterals_sql("h")
            + """
            LEFT JOIN LATERAL (
                SELECT MAX(p.value) AS best FROM trigger_ledger p
                WHERE p.code = h.code AND p.armed_by <> 'position_guard'
                  AND p.status = 'armed' AND p.arm_side = 'sell'
                  AND p.trigger_type = 'below' AND p.value IS NOT NULL
                  AND (p.expiry IS NULL OR p.expiry >= CURRENT_DATE)
            ) b ON TRUE
            WHERE h.closed_at IS NULL
              -- 🔴 W1-16(2026-09-11 · AUDIT-2026-09-11 N15):原来这里按 holding_horizon 排除 core / t1 的整句删除。
              --    DEC-218 D5 三轨退役后新仓写 NULL,`NULL NOT IN (…)` = NULL ⇒ 下一笔新买入永远进不了必办。
              AND guard.armed_value IS NULL            -- A 层断
              AND guard.ratchet_floor IS NOT NULL
              AND b.best IS NOT NULL                   -- B 层有腿(否则归 guard_breached_no_leg)
              AND b.best < guard.ratchet_floor         -- 但比 A 层线低 = 保护被放松
              AND NOT EXISTS (                         -- 且庭没有显式认过(复用 0199 豁免)
                  SELECT 1 FROM holding_thesis ht
                  WHERE ht.account_id = h.account_id AND ht.code = h.code
                    AND ht.guard_waived_at IS NOT NULL
                    AND (guard.last_fired_at IS NULL OR ht.guard_waived_at >= guard.last_fired_at)
              )
            ORDER BY h.code
            LIMIT %(limit)s
            """,
            {"limit": limit},
        )
        rows = [dict(r) for r in cur.fetchall()]
    derived_pct = _derived_position_size_by_key(conn) if rows else {}
    out: list[dict[str, Any]] = []
    for r in rows:
        _key = (str(r.get("account_id") or MAIN_ACCOUNT), str(r["code"]))
        r["position_size"] = derived_pct.get(_key, float(r["position_size"] or 0.0))
        r["position_size_basis"] = "derived" if _key in derived_pct else "fallback"
        floor = float(r["guard_ratchet_floor"])
        b = float(r["b_layer_value"])
        gap = (floor - b) / floor * 100.0 if floor else 0.0
        r["b_layer_value"] = b
        r["gap_pct"] = round(gap, 2)
        r["guard_ratchet_floor"] = floor
        if r.get("guard_last_fired_at") is not None:
            r["guard_last_fired_at"] = r["guard_last_fired_at"].isoformat()
        r["pending_kind"] = "guard_downgraded_no_ruling"
        r["details"] = (
            f"A 层保护位 {floor} 已击穿(击穿时刻 {r['guard_last_fired_at'] or '未记录'})· "
            f"B 层最优承接位 **{b}**,比 A 层低 **{gap:.1f}%** · 庭未显式认过这个更低的位"
        )
        r["why_pending"] = _STUCK_WHY["guard_downgraded_no_ruling"]
        out.append(r)
    return out


def _missing_carrier_buy_rows(conn: Any, *, limit: int, days: int) -> list[dict[str, Any]]:
    """悬空**买入**裁决(🔴 DEC-211 §1.1 / PLAN 2.11 · 2026-09-02).

    与 `PENDING_RULINGS_SQL`(卖出侧)是同一条契约的两面,判据走
    `pending_rulings.is_ruling_discharged` **同一个函数** —— 两处各写一份门槛
    正是本文件抬头那条纪律禁止的事(2026-08-30 加 `settled_*` 时已经栽过一次)。

    🔴 **为什么现在才有**:PLAN 2.2 把闸门 15 对庭的 `conditional_buy` 松掉之前,
    「庭裁了却没有任何载体」在买入侧会被**写口 raise** 挡住;松掉之后,
    如果没有本项,那一态**没有任何人会看见**。
    (PLAN 2.2 / DEC-211 §1.1 原文写的「由 `missing_carrier` 承接」施工时现查不成立 ——
    那一面只数卖出侧。总控 2026-09-02 裁定新增本项,DEC 与 PLAN 同批订正。)
    """
    from src.db.pending_rulings import MISSING_CARRIER_BUY_SQL

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(MISSING_CARRIER_BUY_SQL, {"days": days, "limit": limit})
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for d in rows:
        discharged = is_ruling_discharged(d)
        for _k in JUDGE_ONLY_KEYS:
            d.pop(_k, None)  # 判据用的中间量不外泄给 LLM(清单与卖出侧共用同一份)
        if discharged:
            continue
        d["decision_id"] = str(d["decision_id"])
        if d.get("created_at") is not None:
            d["created_at"] = d["created_at"].isoformat()
        for k in ("target_position_pct", "position_before", "intent_pct"):
            if d.get(k) is not None:
                d[k] = float(d[k])
        d["carrier_n"] = 0
        d["pending_kind"] = "missing_carrier_buy"
        d["still_held"] = d.get("quantity_shares") is not None
        d["why_pending"] = (
            "**买入侧裁决已落库,但既无买入预案、也无任何买侧腿(含 advisory 观察腿),"
            "之后也没有买入成交** —— 一条裁决零载体零终态。"
            "🔴 载体唯一(DEC-211 §1.1)之后,庭的载体是 `record_trade_plan` 预案腿;"
            "闸门 15 不再逼庭直挂触发器,于是这一态只剩本项能看见。"
            "处置三选一:① 现在仍要这个机会 ⇒ 补 `record_trade_plan`(执行档)或"
            " `record_decision(armed_triggers)` 的 advisory 观察腿(只观察不预授权)"
            "② 已经不要了 ⇒ 本轮显式改判(`record_decision` 出 observe/reject 并写明证据)"
            "③ 已经在券商端买了 ⇒ 补一条 `decision_class='execution'` 成交回报(它同时销账)。"
            "⚠️ 禁「先放着」—— 那正是 DEC-171「决议必达终态」立的那条疫苗。"
        )
        out.append(d)
    return out


def _plan_review_rows(conn: Any, *, limit: int, days: int) -> list[dict[str, Any]]:
    """存活核判不出的那几类 ⇒ 进庭必办(🔴 DEC-211 §1.3 · `event_inbox` 通道).

    0-LLM 存活核(`src/fetch/plan_survival.py` · W2-B)只按**三类硬事实**撤单;
    「key_stocks 昨在今不在(资金轮出)」「论点证伪」这种**要判断**的,它一个字都不裁,
    改写一条 `event_inbox(event_type='plan_review')`。本函数是那条写入的**读方** ——
    「写进容器 ≠ 有人消费」(铁律 36.2)是本轮全批在治的病,写口与读口必须同批到齐。
    """
    from src.db.pending_rulings import PLAN_REVIEW_SQL

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(PLAN_REVIEW_SQL, {"days": days, "limit": limit})
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in rows:
        payload = r.get("payload") or {}
        out.append(
            {
                "event_id": int(r["event_id"]),
                "code": str(r.get("code") or ""),
                "name": str(r.get("name") or r.get("code") or ""),
                "direction": str(r.get("direction") or ""),
                "trade_date": r["trade_date"].isoformat() if r.get("trade_date") else None,
                "detected_at": r["detected_at"].isoformat() if r.get("detected_at") else None,
                "plan_id": str(payload.get("plan_id") or "") or None,
                "reason": str(payload.get("reason") or ""),
                "payload": payload,
                "pending_kind": "plan_review",
                "why_pending": (
                    "**存活核发现这张预案的前提可能已经变了,但那不是硬事实** —— "
                    "0-LLM 只撤三类硬事实(买入侧硬红旗 / 方向 retired / 前提消失),"
                    "资金轮出、论点证伪这种要判断的一律进庭(哲学 1:AI 永不替你决策)。"
                    "处置三选一:① 论点仍成立 ⇒ 显式留单并写明为什么(证据,不是「再看看」)"
                    "② 论点已破 ⇒ `court_dispose` 收口 ③ 只是价不对了 ⇒ 改价重挂。"
                    "销账 = `consume_event_inbox`(处置后必销,否则明天照报)。"
                ),
            }
        )
    return out


#: 按卡号取正文一次最多几张(正文单张可到 1 万字 · 防灌爆上下文)
PUSHED_CARD_BODY_MAX_IDS = 10


def query_pushed_cards_pg(
    *,
    date: str | None = None,
    limit: int = 60,
    key_prefix: str | None = None,
    ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """系统某一日推给用户的飞书卡清单(读 `alert_history` · 2026-08-31 DEC-209 建).

    🔴 **为什么它必须存在**:`alert_history` 此前**在全部 MCP server 里零读口**
    ⇒ Cowork 里的 LLM 任务结构上看不见「系统自己今天说过什么」,只能读 PG 台账,
    而台账在 15:25 `eod_sweep` 刚被改写过。2026-08-31 的 `eod_log` 因此把一次
    **真实的执行缺口**(09:26/14:48 各推过一张 XXXXXX 卖出激活卡)写成了
    **系统缺口**(「没有任何机制会提醒你」)——两者的修法完全相反。

    ⚠️ **清单模式刻意不返 `body`**:整日 40+ 张卡的正文会直接灌爆调用方上下文
    (2026-08-31 实测单日 46 张 · 正文合计 60KB+)。
    🔴 2026-10-30 · `ids` 模式:给卡号(作战台事件流的 `alert#<id>` · 清单模式返回的 `id`)⇒ 只返这几张、**带 `body`**
    (一次 ≤ `PUSHED_CARD_BODY_MAX_IDS` 张 · 忽略 date / key_prefix)。此前执行官 spec 写「读卡正文(本工具)」而本工具不返正文,
    10-30 上午场改用 `adhoc_readonly_sql` 逐张 `SELECT body` 读(一场 97 次临时查询)。
    """
    from src.core.time_utils import today_cn

    d = (date or "").strip() or today_cn().isoformat()
    clamped = max(1, min(int(limit), 200))
    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        if ids:
            want = sorted({int(x) for x in ids})[:PUSHED_CARD_BODY_MAX_IDS]
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id, to_char(created_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS') AS pushed_at, "
                    "alert_key, title, template, urgency, delivery_status, body "
                    "FROM alert_history WHERE id = ANY(%(ids)s::bigint[]) ORDER BY id",
                    {"ids": want},
                )
                return [dict(r) for r in cur.fetchall()]
        sql = """
            SELECT id, to_char(created_at AT TIME ZONE 'Asia/Shanghai', 'HH24:MI:SS') AS pushed_at,
                   alert_key, title, template, urgency, delivery_status
            FROM alert_history
            WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = %(d)s::date
              AND (%(kp)s::text IS NULL OR alert_key LIKE %(kp)s || '{pct}')
            ORDER BY created_at
            LIMIT %(lim)s
        """.replace("{pct}", "%%")
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, {"d": d, "kp": key_prefix, "lim": clamped})
            return [dict(r) for r in cur.fetchall()]
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_pushed_cards",
            root_cause=f"SELECT alert_history failed: {e}",
        ) from e
    finally:
        conn.close()


def query_pending_rulings_pg(days_back: int = 3, limit: int = 60) -> list[dict[str, Any]]:
    """悬空卖出裁决(判了要卖 · 但没载体也没成交)· 每日开场必扫.

    ⚠️ DEC-173 · 治的是 CLAUDE.md「真不动」里那条契约级疫苗的**再次失效**:
    - 08-03 daily_council 对 XXXXXX / XXXXXX 各裁 reduce_50,**至今零终态**:无 executable
      卖腿、无 cash_ledger 流水、quantity_shares 仍是建仓原值 —— 决议躺在档案里没人问一句。
    - 08-06 晚会拍板 XXXXXX 从 N 减到 N,08-07 又复核确认(略),**逐腿台账近三天
      12 行里一行 XXXXXX 都没有**;当天下午实际发生的是反方向连买三笔 N 股,
      仓位不降反升到 14.16%。判断全对,错在**命令下了没人派单,而且系统全程零提示**。
    根因:`record_decision`(裁决归档)与 `record_trade_plan`(真正生成腿并进 playbook_outcomes)
    是两个**互不校验**的独立写入;19:10 逐腿结算 job 只结算**存在的腿**,不存在的腿不会被报缺失。
    本工具把「有裁决 ∧ 无载体 ∧ 持仓未动」这个组合变成可 SQL 查询的对象。
    """
    clamped = max(1, min(int(limit), 200))
    days = max(1, min(int(days_back), 30))
    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                PENDING_RULINGS_SQL,
                {"days": days, "limit": clamped, "sell_actions": SELL_SIDE_ACTIONS},
            )
            rows = [dict(r) for r in cur.fetchall()]
        out: list[dict[str, Any]] = []
        for d in rows:
            # 🔴 2026-08-31 · 终态判据走 `pending_rulings.is_ruling_discharged` **单一实现**。
            #    此前「有载体」判据写在这里、`ledger_health.ruling_orphaned` 另写一份;
            #    2026-08-30 加 settled 时只改了这一处 ⇒ 同一条已被券商端成交了结的裁决
            #    「工具说没有、体检说有」,而 :1291 那段注释正是为防这个写的。
            discharged = is_ruling_discharged(d)
            # 🔴 2026-09-08:此处与买入侧那面**各手抄过一份**键名元组,内容还不一样 ⇒
            #    加第三面判据列(`restated_carrier_n`)时必漏一处,而漏的表现是判据中间量
            #    静默出现在给庭看的行里。清单已收进 `pending_rulings.JUDGE_ONLY_KEYS`。
            for _k in JUDGE_ONLY_KEYS:
                d.pop(_k, None)  # 判据用的中间量不外泄给 LLM
            if discharged:
                continue
            d["decision_id"] = str(d["decision_id"])
            for k in ("created_at",):
                if d.get(k) is not None:
                    d[k] = d[k].isoformat()
            for k in ("target_position_pct", "position_before", "intent_pct"):
                if d.get(k) is not None:
                    d[k] = float(d[k])
            d["carrier_n"] = 0
            d["pending_kind"] = "missing_carrier"
            d["still_held"] = d.get("quantity_shares") is not None
            d["why_pending"] = (
                "卖出侧裁决已落库,但既无 trade_plan 也无卖出侧 trigger_ledger 腿 —— "
                "无任何载体承接,无人销账(违 DEC-171「决议必达终态」)"
            )
            out.append(d)
        # ⚠️ DEC-173 批4 E 组:上面扫的是「载体缺失」,下面扫的是**载体有、但卡住了**。
        # 两者是同一条契约(「决议必达终态」)的两面,故走同一个工具、同一张必办队列 ——
        # 分成两个工具 = 裁决庭要记得多调一次,而「要记得」正是这批一直在治的病。
        # 行形状用 pending_kind 区分(missing_carrier / stuck_triggered / premise_gone / dead_leg)。
        out.extend(_stuck_plan_rows(conn, limit=clamped))
        # 第三种(2026-08-09):载体在、状态也正常,**但那条腿的条件永远核不中**。
        out.extend(_dead_leg_rows(conn, limit=clamped))
        # (原第四种 dossier_stalled 已随 v6-C 退役删除:dossier_queue 恒空 · watchdog 接管)
        # 第五种(批0 0.2 · 2026-08-09):账本体检 ④⑤⑥ —— 19:15 每天数出来但**零读方**
        # (①②③ 是 0115 前存量历史欠账,刻意不进每日必办 · 见 LEDGER_CHECKS 注释)。
        out.extend(_ledger_health_rows(conn, limit=clamped))
        # 第六种(批2 A-2 · 2026-08-09):**成交了,但没连回任何一张预案**。
        # 前五种都是「判了没落地」的各种形态,这一种是反向的:**落地了,账上却对不上号**。
        out.extend(_unlinked_fill_rows(conn, limit=clamped, days=max(days, 7)))
        # 第七种(批2 C-4 · 2026-08-09):**系统建议 A、人做了 −A** —— 系统此前既不记录也不度量。
        # 只端**同日反向档**(另两档 ±3 日反向 / 同向幅度分歧进周会 scorecard,不进每日必办 ——
        # 量大得多,进必办等于第一天就被忽略;当期真值走 `query_divergence_scorecard` 现查,别抄数)。
        # 同样 `max(days_back, 7)`:分歧是**看得见的事实**,不该因为默认窗只有 3 天就漏报上周的。
        out.extend(_divergence_rows(conn, limit=clamped, days=max(days, 7)))
        # 第八种(批5 · 2026-08-10):**设计权威里带日期的承诺到期了没人办**。
        # 前七种治的都是「这一笔交易的账」,这一种治「这套系统答应过自己的事」——
        # 标本:CAL-03 条文自写「4-6 周复评」,第 7 周才被人肉撞见,而它一直在压制
        # core/北极星最需要的 t20 证据。**只端 confirmed 且已到期的**(detected 的原始堆走周会)。
        out.extend(_stale_commitment_rows(conn, limit=clamped))
        out.extend(_holding_bet_ineligible_rows(conn, limit=clamped))
        # 第十一种(DEC-199 §4.6 · #231):**同标同向多条活预案** —— 老单未达终态而新单已挂,
        # 两套机械载体并存。15:25 清扫打机械标记(审计尾),这里读侧无状态真查端上必办队列。
        out.extend(_superseded_plan_rows(conn, limit=clamped))
        out.extend(_guard_breached_rows(conn, limit=clamped))
        # B2-1(2026-09-08)· A 层断 ∧ B 层承接位更低 ∧ 庭未显式认过 —— 另一半,不与上一类重叠
        out.extend(_guard_downgraded_rows(conn, limit=clamped))
        # 🔴 第十三种(DEC-211 §1.1 / PLAN 2.11 · 2026-09-02):**买入侧**悬空裁决 ——
        #    上面第一种(`missing_carrier`)是卖出侧专用,而 PLAN 2.2 松掉闸门 15 之后,
        #    「庭裁了 conditional_buy 却零载体」在买入侧没有任何探针会报。
        out.extend(_missing_carrier_buy_rows(conn, limit=clamped, days=max(days, 7)))
        # 🔴 第十四种(DEC-211 §1.3):存活核判不出的那几类(资金轮出 / 论点证伪)进庭必办。
        out.extend(_plan_review_rows(conn, limit=clamped, days=max(days, 7)))
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_pending_rulings",
            root_cause=f"SELECT pending rulings failed: {e}",
        ) from e
    finally:
        conn.close()


_PLAYBOOK_OUTCOME_COLUMNS = [
    "outcome_id",
    "trigger_id",
    "plan_id",
    "code",
    "name",
    "leg",
    "template_id",
    "track",
    "outcome",
    "basis_price",
    "basis_kind",
    "basis_date",
    "t1_ret",
    "t3_ret",
    "t5_ret",
    "near_miss",
    "min_gap_pct",
    "source_decision_id",
    "created_at",
    # 🔴 `#770` ④(2026-09-28)· 突破腿机械资格判决 `trigger_ledger.mechanical_checks.breakout_quality.verdict` 🪦 已退役(夜里不再挂买入执行腿 · 只剩历史行)
    #    (qualified / unqualified / unknown · DEC-212 §1.4 / PLAN 3.9 · 只有 above 买腿有)+ 武装身份 `armed_by`
    #    —— 周会 §4 ② 要把「突破资格」三桶对着腿级 t1 / t5 念,此前读口不返这两列 ⇒ 只能 DEP_MISSING。
    #    ⚠️ 排在 side / tier **之前**:守卫 `test_dec239_batch0_instruments` 钉「尾两列 = side, tier」(zip strict)。
    "breakout_verdict",
    "armed_by",
    # 🔴 DEC-213 §1.1 / PLAN 4.6(0213)· 腿方向 buy/sell · NULL = 上线前旧行(无 side 口径);
    #    DEC-239 G6 起 COALESCE 台账 `arm_side` 回填(plan 腿没有台账行的仍 NULL · 不猜)
    "side",
    # DEC-239 G6 · `trigger_ledger.tier`(executable / advisory)· 无台账行(plan 腿)⇒ NULL
    "tier",
]


def query_playbook_outcomes_pg(
    days_back: int = 7,
    code: OptCode = None,
    outcome: str | None = None,
    limit: int = 60,
) -> list[dict[str, Any]]:
    """逐腿反事实台账读取(DEC-172 · 0104/0108 playbook_outcomes · 复盘官「未执行成本」唯一真源).

    每条腿的终态与其后 t1/t3/t5 收益率 —— **未执行的代价必须引本表行,禁自算**
    (daily_council 段4 硬纪律)。outcome 过滤:'executed' / 'expired' / 'vetoed' /
    'unchecked'(扳机没跑 = 系统故障,与条件未满足语义区分)。
    near_miss / min_gap_pct = 差一点触发的腿(踏空归因用)。

    🔴 **`side`(DEC-213 §1.1 / PLAN 4.6 · 2026-09-03)· 读 tN 之前先看它**:
    `buy` / `sell` / `NULL`(= 上线前旧行,无 side 口径 —— 按旧口径归类,**不猜**)。
    t1/t3/t5 存的一律是**价格涨跌幅**,不是「对我们有利的幅度」:
    买入腿 +5% = 买对了,**卖出腿 +5% = 卖早了**。混在一起取平均,读出来的
    「真实赔率」两向互相抵消 —— 这正是 lane-L2 F-05 抓到的形态(反事实台账
    给信息腿记「卖出滑点」)。⇒ 任何按 tN 聚合的读方**必须先按 side 分号**
    (卖出腿取反号或单独分桶),不许一把平均。

    `#770` ④(2026-09-28):多返 `breakout_verdict`(台账 `mechanical_checks.breakout_quality.verdict`)与
    `armed_by` —— 周会「突破资格三桶 × 腿级 t1/t5」此前没有读口(DEP_MISSING);null = 没判过,不是判为合格。
    """
    clamped = max(1, min(int(limit), 300))
    clauses = [
        "po.created_at >= (now() - make_interval(days => %(dback)s))",
        # DEC-283 D7 三段账行(section 非空 · outcome 是本段语义)只经 `query_three_section_ledger` 读,不混进逐腿反事实
        "po.section IS NULL",
    ]
    params: dict[str, Any] = {"dback": max(1, min(int(days_back), 180)), "limit": clamped}
    if code:
        clauses.append("po.code = %(code)s")
        params["code"] = code
    if outcome:
        clauses.append("po.outcome = %(outcome)s")
        params["outcome"] = outcome
    sql = (
        "SELECT po.outcome_id, po.trigger_id, po.plan_id, po.code, s.name, po.leg, "
        "po.template_id, po.track, po.outcome, po.basis_price, po.basis_kind, po.basis_date, "
        "po.t1_ret, po.t3_ret, po.t5_ret, po.near_miss, po.min_gap_pct, "
        "po.source_decision_id, po.created_at, "
        # `#770` ④ · 突破资格判决 + 武装身份(无台账行 / 非 above 买腿 ⇒ NULL · 不猜)
        "t.mechanical_checks->'breakout_quality'->>'verdict' AS breakout_verdict, t.armed_by, "
        "COALESCE(po.side, t.arm_side) AS side, t.tier "
        "FROM playbook_outcomes po LEFT JOIN stocks s ON s.code = po.code "
        "LEFT JOIN trigger_ledger t ON t.trigger_id = po.trigger_id "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY po.created_at DESC, po.outcome_id DESC LIMIT %(limit)s"
    )
    try:
        conn = psycopg.connect(_build_pg_conn_str())
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(zip(_PLAYBOOK_OUTCOME_COLUMNS, row, strict=True))
            for k in ("basis_price", "t1_ret", "t3_ret", "t5_ret", "min_gap_pct"):
                if d.get(k) is not None:
                    d[k] = float(d[k])
            for k in ("basis_date", "created_at"):
                if d.get(k) is not None:
                    d[k] = d[k].isoformat()
            for k in ("plan_id", "source_decision_id"):
                if d.get(k) is not None:
                    d[k] = str(d[k])
            out.append(d)
        return out
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_playbook_outcomes",
            root_cause=f"SELECT playbook_outcomes failed: {e}",
        ) from e
    finally:
        conn.close()


#: `account_id` 必须在列里:它是周期身份键 (account_id, code, cycle_seq) 的一段(`#768` 按周期去重)
_EXIT_QUALITY_COLS = (
    "as_of, account_id, code, cycle_seq, cycle_state, opened_on, closed_on, entry_vwap, exit_vwap, "
    "mfe_high, mfe_close, mfe_on, mae, capture_ratio, giveback_pct, days_mfe_to_exit, "
    "post_exit_t5, post_exit_t10, post_exit_t20, realize_target, target_touched, "
    "origin, measurable, unmeasurable_reason, price_basis"
)

#: 🔴 `#768`(2026-09-28 · 周会登记 · 真缺陷)· 每个周期只取窗内**最新一行快照**,读数全部在这个集合上算。
#:    `exit_quality_daily` 每交易日给每个周期落一行(已平仓周期 tN 回填期内每天重写)⇒ 原读法
#:    `ORDER BY as_of DESC LIMIT` 后直接聚合,数的是**快照天数**:生产 118 行 = 9 个周期,
#:    limit 5 / 30 / 200 读出 unmeasurable/open = 2/3 · 16/14 · 70/48(真值 6/3)· 一个新周期平仓
#:    20 个交易日就能独自把 n 推到 20、verdict 翻 `comparable`。house pattern 同 `evidence_pack._SQL_EXIT_QUALITY` /
#:    `exit_quality.latest_exit_quality_rows`(DISTINCT ON … ORDER BY …, as_of DESC)。
#:    ⚠️ `origin` 过滤必须在**去重之后**:同一周期早期快照的 origin 可能与最新快照不同,先滤后去重会把
#:    「现在归 owner 的周期」按它某天的旧 origin 捞进 system 桶。`snapshot_n` = 该周期窗内快照行数(展示用)。
_EXIT_QUALITY_LATEST_PER_CYCLE_SQL = (
    "SELECT * FROM ("
    f"  SELECT DISTINCT ON (eq.account_id, eq.code, eq.cycle_seq) {_EXIT_QUALITY_COLS}, "
    "    count(*) OVER (PARTITION BY eq.account_id, eq.code, eq.cycle_seq) AS snapshot_n "
    "  FROM exit_quality_daily eq "
    "  WHERE eq.as_of >= (CURRENT_DATE - make_interval(days => %(dback)s)) "
    "  ORDER BY eq.account_id, eq.code, eq.cycle_seq, eq.as_of DESC"
    ") latest "
    "WHERE (%(origin)s::text IS NULL OR latest.origin = %(origin)s::text) "
    "ORDER BY latest.as_of DESC, latest.code, latest.cycle_seq"
)

_HOLDING_CYCLE_COLS = (
    "cycle_id, account_id, code, cycle_seq, opened_at, closed_at, total_invested, "
    # 🔴 `cost_basis_history` 是 `fill_cycle_origin` 现算 origin 的**输入**,必须 SELECT 出来
    #    (漏了它,该函数会逐行 WARNING 并把 26 个周期全判 `legacy` ⇒ system/owner 两行永远空)。
    #    它是大 JSONB,**用完在返回前剥掉**,不进 LLM 上下文。
    "total_recovered, realized_pnl, ledger_gap_n, origin, cost_basis_history"
)


#: 冻基线规则版本 —— 与 `src/fetch/baseline_job.BASELINE_RULE_VERSION` 同值(守卫
#: `tests/unit/fetch/test_job_audit_0925_followups.py` 钉两边相等)。刻意不 import 那个模块:
#: MCP 进程不该为一个常量拉起 scheduler registry。
_FROZEN_BASELINE_RULE_VERSION = "v1"

#: 已满 t5 行少于这个数 ⇒ `trend_only`(与周会「n<10 只报趋势」同口径)
_FROZEN_BASELINE_TREND_ONLY_N = 10

_FROZEN_BASELINE_SQL = """
SELECT rule_key,
       count(*)                                                                AS picks_n,
       count(DISTINCT trade_date)                                              AS pick_days_n,
       count(t1_alpha)                                                         AS t1_n,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t1_alpha)                   AS t1_alpha_median,
       count(t5_ret)                                                           AS t5_n,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t5_ret)                     AS t5_ret_median,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t5_alpha)                   AS t5_alpha_median,
       100.0 * avg((t5_alpha > 0)::int) FILTER (WHERE t5_alpha IS NOT NULL)    AS t5_alpha_win_pct,
       count(t20_ret)                                                          AS t20_n,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t20_ret)                    AS t20_ret_median,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t20_alpha)                  AS t20_alpha_median,
       100.0 * avg((t20_alpha > 0)::int) FILTER (WHERE t20_alpha IS NOT NULL)  AS t20_alpha_win_pct
FROM baseline_picks_daily
WHERE rule_version = %(ver)s
  AND rank <= %(rank_le)s
  AND trade_date >  %(as_of)s::date - make_interval(days => %(dback)s)
  AND trade_date <= %(as_of)s::date
GROUP BY rule_key
ORDER BY rule_key
"""


def _fb_num(v: Any) -> float | None:
    """Decimal / int / None → float / None(中位与占比统一成 float · 保留 4 位)."""
    if v is None:
        return None
    return round(float(v), 4)


def query_frozen_baseline_pg(
    days_back: int = 28,
    rank_le: int = 20,
    as_of: str | None = None,
) -> dict[str, Any]:
    """跨纪元 0-LLM 冻基线(`baseline_picks_daily`)的**唯一沙箱读口** · 按规则聚合中位与胜率.

    2026-09-25 job 全量审计 §4:这把尺(DEC-203 第 4 步④ · 2026-08-29 建)**建成至今零读方** ——
    spec / MCP / 日报 grep 皆无。尺子没人拿等于没有尺子;本函数 + 周会 §2「跨纪元冻基线」一行是它的
    第一个读方。聚合口径刻意简单(中位 + alpha>0 占比 · 未满窗的 NULL 不入分母),不做任何会演进的
    加工 —— 尺子本身要跟四条规则一样不变。
    """
    from datetime import date as _date
    from datetime import timedelta as _td

    from src.core.time_utils import today_cn

    dback = max(1, min(int(days_back), 400))
    rk = max(1, min(int(rank_le), 50))
    try:
        as_of_d = _date.fromisoformat(as_of) if as_of else today_cn()
    except ValueError as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_frozen_baseline_input",
            root_cause=f"as_of parse failed (need YYYY-MM-DD): {e}",
        ) from e
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(
                _FROZEN_BASELINE_SQL,
                {
                    "ver": _FROZEN_BASELINE_RULE_VERSION,
                    "rank_le": rk,
                    "as_of": as_of_d,
                    "dback": dback,
                },
            )
            rows = [dict(r) for r in cur.fetchall()]
            cur.execute(
                "SELECT max(trade_date) AS latest_pick_date, "
                "max(trade_date) FILTER (WHERE t5_ret IS NOT NULL) AS latest_t5_filled_date "
                "FROM baseline_picks_daily WHERE rule_version = %(ver)s",
                {"ver": _FROZEN_BASELINE_RULE_VERSION},
            )
            meta = dict(cur.fetchone() or {})
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_query_frozen_baseline",
            root_cause=f"SELECT baseline_picks_daily failed: {e}",
        ) from e
    finally:
        conn.close()

    by_rule: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = str(r["rule_key"])
        by_rule[key] = {
            "picks_n": int(r["picks_n"] or 0),
            "pick_days_n": int(r["pick_days_n"] or 0),
            "t1_n": int(r["t1_n"] or 0),
            "t1_alpha_median": _fb_num(r["t1_alpha_median"]),
            "t5_n": int(r["t5_n"] or 0),
            "t5_ret_median": _fb_num(r["t5_ret_median"]),
            "t5_alpha_median": _fb_num(r["t5_alpha_median"]),
            "t5_alpha_win_pct": _fb_num(r["t5_alpha_win_pct"]),
            "t20_n": int(r["t20_n"] or 0),
            "t20_ret_median": _fb_num(r["t20_ret_median"]),
            "t20_alpha_median": _fb_num(r["t20_alpha_median"]),
            "t20_alpha_win_pct": _fb_num(r["t20_alpha_win_pct"]),
        }
    trend_only = (not by_rule) or any(
        v["t5_n"] < _FROZEN_BASELINE_TREND_ONLY_N for v in by_rule.values()
    )
    latest_pick = meta.get("latest_pick_date")
    latest_t5 = meta.get("latest_t5_filled_date")
    return {
        "as_of": as_of_d.isoformat(),
        "days_back": dback,
        "rank_le": rk,
        "rule_version": _FROZEN_BASELINE_RULE_VERSION,
        "benchmark": "000300",
        "window": {
            "from_exclusive": (as_of_d - _td(days=dback)).isoformat(),
            "to": as_of_d.isoformat(),
        },
        "latest_pick_date": latest_pick.isoformat() if latest_pick else None,
        "latest_t5_filled_date": latest_t5.isoformat() if latest_t5 else None,
        "by_rule": by_rule,
        "trend_only": trend_only,
        "trend_only_rule": f"任一规则已满 t5 行 < {_FROZEN_BASELINE_TREND_ONLY_N}",
        "reading_protocol": (
            "把同窗系统买入的 t5 / t20 alpha 中位放在这四行旁边念:跑不赢 random_seeded = 选票在做负功;"
            "最接近哪一条(amount_top / gain_top / loss_top)= 系统当前偏流动性 / 动量 / 反转。"
            "尺子 v1 永不改 —— 跑输的结论落点是改系统,不是改规则。"
        ),
        "caveats": [
            "未满窗的行 NULL 不入中位与胜率(t5_n / t20_n 是各自分母);days_back 小于 20 个交易日时 t20 全空是正常",
            "入场 = 选票日次一有行日开盘;t1/t5/t20 = 到第 N 个有行日收盘(停牌顺延)· alpha 对 000300",
            "它不下注、不进闸、不喂判断;规则输入只有 daily_quotes(价 + 成交额)",
        ],
    }


#: `query_member_ledger` · 主线成员账 tN 列(单位 = 百分数 · 与 tn_returns_backfill 同源)
_MEMBER_LEDGER_TN = ("t1", "t5", "t20")


def _med(vals: list[float]) -> float | None:
    if not vals:
        return None
    v = sorted(vals)
    m = len(v) // 2
    return round(v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2.0, 3)


def aggregate_member_ledger(rows: list[dict[str, Any]], tn: str = "t5") -> dict[str, Any]:
    """纯函数:主线成员账行 → 按方向 / 按日 / 按环节角色 三张表(alpha 中位 · 胜率 · 下注与否并排).

    未熟(该 tN alpha 为 NULL)的行不进中位与胜率,`matured_n` 是分母;`rows_n` 是全部快照行。
    """
    col = f"{tn}_alpha"

    def _cell(rs: list[dict[str, Any]]) -> dict[str, Any]:
        al = [float(r[col]) for r in rs if r.get(col) is not None]
        bet = [float(r[col]) for r in rs if r.get(col) is not None and r.get("is_bet")]
        nonbet = [float(r[col]) for r in rs if r.get(col) is not None and not r.get("is_bet")]
        return {
            "rows_n": len(rs),
            "matured_n": len(al),
            "alpha_median": _med(al),
            "alpha_mean": round(sum(al) / len(al), 3) if al else None,
            "win_pct": round(100.0 * sum(1 for a in al if a > 0) / len(al), 1) if al else None,
            "bet_matured_n": len(bet),
            "bet_alpha_median": _med(bet),
            "nonbet_alpha_median": _med(nonbet),
        }

    def _group(key: str) -> dict[str, dict[str, Any]]:
        g: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            g.setdefault(str(r.get(key) or "—"), []).append(r)
        return {k: _cell(v) for k, v in sorted(g.items())}

    return {
        "tn": tn,
        "overall": _cell(rows),
        "by_direction": _group("direction_key"),
        "by_day": _group("trade_date"),
        "by_link_role": _group("link_role"),
    }


def member_ledger_alpha_basis(rows: list[dict[str, Any]], tn: str = "t5") -> dict[str, Any]:
    """纯函数:主线成员账本次读数用的超额口径(`#872` · 计算不变,只把「用的哪把尺」说清).

    读口取 `COALESCE(tN_alpha_sm, tN_alpha)`:市值匹配列(按行日总市值分档减指数 · 分档单一真相
    `src.core.size_benchmark`)优先,回填前的行退回旧列(减沪深300)。行上的 `tN_alpha_fallback` 由 SQL 标出。
    """
    from src.core.size_benchmark import BENCH_LARGE, BENCH_MID, BENCH_SMALL

    col = f"{tn}_alpha"
    matured = [r for r in rows if r.get(col) is not None]
    fb = [r for r in matured if r.get(f"{tn}_alpha_fallback")]
    sm = [r for r in matured if not r.get(f"{tn}_alpha_fallback")]
    dist: dict[str, int] = {}
    for r in sm:
        k = str(r.get("bench_code_sm") or "unknown")
        dist[k] = dist.get(k, 0) + 1
    return {
        "column": f"COALESCE({tn}_alpha_sm, {tn}_alpha)",
        "primary": f"{tn}_alpha_sm = 市值匹配超额(按行日总市值分档:{BENCH_LARGE} 沪深300 / "
        f"{BENCH_MID} 中证500 / {BENCH_SMALL} 中证1000 · 分档线见 src.core.size_benchmark)",
        "fallback": f"{tn}_alpha = 减沪深300({BENCH_LARGE})· 只在市值匹配列未回填的行上用",
        "matured_n": len(matured),
        "size_matched_n": len(sm),
        "fallback_hs300_n": len(fb),
        "bench_code_sm_dist": dict(sorted(dist.items())),
        "mixed": bool(sm) and bool(fb),
    }


def query_member_ledger_pg(
    days_back: int = 30,
    tn: str = "t5",
    direction_key: str | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """主线成员账(`mainline_member_ledger`)的**唯一沙箱读口**(2026-10-07 周会 `#831` 补).

    0-LLM `payoff_ledger` 每交易日 16:05 给 active 方向的全部 key_stocks 建一行(研究层已看见的票 · 标 is_bet /
    is_holding),事后回填 t1 / t5 / t20 ret 与 alpha。此前全仓零 MCP 读口,周会 spec §1「成员 alpha」照
    `query_intraday(task_id='mainline_member_ledger')` 读的是 intraday_analysis,恒返 [] —— 10-07 周会靠 PG 旁路
    才读出成员 t5 alpha 从 09-14 的 +2.59 一路降到 09-22 的 −3.47。
    """
    from datetime import date as _date
    from datetime import timedelta as _td

    from src.core.time_utils import today_cn

    if tn not in _MEMBER_LEDGER_TN:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_member_ledger_input",
            root_cause=f"tn 只能是 {_MEMBER_LEDGER_TN},收到 {tn!r}",
        )
    dback = max(1, min(int(days_back), 400))
    try:
        as_of_d = _date.fromisoformat(as_of) if as_of else today_cn()
    except ValueError as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_member_ledger_input",
            root_cause=f"as_of parse failed (need YYYY-MM-DD): {e}",
        ) from e
    params: dict[str, Any] = {"d0": as_of_d - _td(days=dback), "d1": as_of_d, "k": direction_key}
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT trade_date, direction_key, code, link_role, is_bet, is_holding, "
                # DEC-272 ④(0288):超额读市值匹配列(别名沿用旧键 · 回填前的行退回旧列)
                "COALESCE(t1_alpha_sm, t1_alpha) AS t1_alpha, COALESCE(t5_alpha_sm, t5_alpha) AS t5_alpha, "
                "COALESCE(t20_alpha_sm, t20_alpha) AS t20_alpha, bench_code_sm, "
                # `#872`:逐行标出这一格是否退回了旧列(沪深300)—— 计算不变,只让返回体说清本次用的是哪把尺
                "(t1_alpha_sm IS NULL AND t1_alpha IS NOT NULL) AS t1_alpha_fallback, "
                "(t5_alpha_sm IS NULL AND t5_alpha IS NOT NULL) AS t5_alpha_fallback, "
                "(t20_alpha_sm IS NULL AND t20_alpha IS NOT NULL) AS t20_alpha_fallback "
                "FROM mainline_member_ledger "
                "WHERE trade_date > %(d0)s AND trade_date <= %(d1)s "
                "AND (%(k)s::text IS NULL OR direction_key = %(k)s) "
                "ORDER BY trade_date, direction_key, code",
                params,
            )
            rows = [dict(r) for r in cur.fetchall()]
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_member_ledger",
            root_cause=f"SELECT mainline_member_ledger failed: {e}",
        ) from e
    finally:
        conn.close()
    for r in rows:
        r["trade_date"] = r["trade_date"].isoformat()
    agg = aggregate_member_ledger(rows, tn)
    latest_mat = max(
        (r["trade_date"] for r in rows if r.get(f"{tn}_alpha") is not None), default=None
    )
    return {
        "as_of": as_of_d.isoformat(),
        "days_back": dback,
        "direction_key": direction_key,
        "latest_matured_date": latest_mat,
        # `#872`:本次 alpha 实际用的是哪一列 / 哪几个基准(读数格的口径)
        "alpha_basis": member_ledger_alpha_basis(rows, tn),
        **agg,
        "caveats": [
            "单位 = 百分数 · alpha = 个股 ret − **市值匹配指数** ret(`alpha_basis` 印本次实际用的列与基准分布)· "
            "基准 = 快照日收盘(16:05 落行时收盘已定 · 无前视)",
            "🔴 2026-10-07(DEC-272 ④ · 0288)之前的周会读数是「减沪深300」的旧尺 —— 跨这个日期的 by_day 中位不可直接比"
            "(10-11 周会实测同一快照日两把尺的均值明显不同 · `#872`);要对旧尺只能走 PG 旧列 `tN_alpha`",
            f"`{tn}` 未熟(NULL)的行不进中位与胜率 · matured_n 是分母;快照日越近越可能未熟",
            "成员 ≠ 下注:is_bet 只标当日有下注腿 / 买单;bet 与 nonbet 两列并排念,别合并成一个胜率",
            "同一只票每个快照日各一行(10 日窗同票重复 10 次)⇒ 名义 n 远大于独立样本,只报方向",
        ],
    }


#: `query_volume_surge` · 结果账逐行列(`volume_surge_daily` · 0261)
_VOLUME_SURGE_ROW_SQL = """
SELECT trade_date, code, name, first_hit_at, cum_amt_ratio, cum_amount_yi, avg20_amount_yi,
       price_at_hit, change_pct_at_hit, box, chase, redflag_hard, dist_td, early,
       t1_ret, t3_ret, t5_ret, backfilled_at
FROM volume_surge_daily
WHERE trade_date >= %(since)s AND trade_date <= %(d)s
ORDER BY trade_date DESC, first_hit_at, code
"""


def query_volume_surge_pg(
    days_td: int = 7, as_of: str | None = None, limit: int = 100
) -> dict[str, Any]:
    """放量 T1 卡结果账(`volume_surge_daily`)的 MCP 读口(`#863` · 2026-10-12 · 周会 §3).

    窗口与分桶**直接复用** 19:10 读方表 `var/outputs/volume_surge-latest.md` 的同一组函数
    (`close_trigger._window_since` 交易日历取窗 · `volume_surge_buckets` 箱底 / 其余 × 早盘 / 非早盘 + 追高 / 红旗单列 + 细表)
    ⇒ MCP 读数与读方表同源,不另立一套口径。只读,不判、不改阈值(阈值住 `src/analytics/volume_surge.py`)。
    """
    from datetime import date as _date

    from src.core.time_utils import today_cn
    from src.fetch.close_trigger import _window_since, volume_surge_buckets
    from src.fetch.volume_surge_watch import BACKTEST_ODDS_LINE

    k = max(1, min(int(days_td), 60))
    lim = max(0, min(int(limit), 300))
    try:
        as_of_d = _date.fromisoformat(as_of) if as_of else today_cn()
    except ValueError as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_volume_surge_input",
            root_cause=f"as_of parse failed (need YYYY-MM-DD): {e}",
        ) from e
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        since, by_calendar = _window_since(conn, as_of_d, k)
        with conn.cursor() as cur:
            cur.execute(_VOLUME_SURGE_ROW_SQL, {"since": since, "d": as_of_d})
            rows = [dict(r) for r in cur.fetchall()]
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_volume_surge",
            root_cause=f"SELECT volume_surge_daily failed: {e}",
        ) from e
    finally:
        conn.close()
    for r in rows:
        for key, v in list(r.items()):
            if isinstance(v, _decimal.Decimal):
                r[key] = float(v)
            elif hasattr(v, "isoformat"):
                r[key] = v.isoformat()
    buckets = [{"bucket": label, **stats} for label, stats in volume_surge_buckets(rows)]
    return {
        "as_of": as_of_d.isoformat(),
        "days_td": k,
        "window_since": since.isoformat(),
        "window_by_trade_calendar": by_calendar,
        "rows_n": len(rows),
        "t1_matured_n": sum(1 for r in rows if r.get("t1_ret") is not None),
        "t5_matured_n": sum(1 for r in rows if r.get("t5_ret") is not None),
        "buckets": buckets,
        "rows": rows[:lim],
        "rows_note": (
            f"读数(buckets / *_matured_n)按窗内全部 {len(rows)} 行算,与 limit 无关;"
            f"rows 只展示前 {min(lim, len(rows))}/{len(rows)} 行(trade_date 倒序)"
        ),
        "units": {
            "t1_ret|t3_ret|t5_ret|t1_med|t5_med": "百分数(+0.44 = +0.44%)· basis = 首次命中现价 price_at_hit",
            "t1_pos|t5_pos": "占比小数(0.52 = 52%)· 只在已熟行里算",
            "n|n_t1|n_t5": "命中只数 / t1 已熟只数 / t5 已熟只数(一票一日一行)",
        },
        "backtest_baseline": BACKTEST_ODDS_LINE,
        "caveats": [
            "一票一日一行 = 当日**首次**命中那一刻的读数;tN 由 19:10 回填(与 playbook_outcomes 同一班同一算式)",
            "未满 1 / 5 个交易日的行不进 n_t1 / n_t5(None 不是 0)· 窗口越近 t5 越可能全空",
            "追高 / 红旗 hard 两桶与主表重叠(单列念 · 不与主表相加)· 「其余」含未分桶行",
            "只念趋势与 n,不裁、不改阈值;rows_n=0 = 那几天放量卡没命中或写方 / 回填没跑,如实一行",
            *(
                []
                if by_calendar
                else ["⚠️ 交易日历读不到 ⇒ 窗口起点按自然日近似(不是严格的近 N 个交易日)"]
            ),
        ],
    }


#: `query_evidence_kind_ledger` · 证据类别(DEC-227 三种 + 合并 + 同侪)
_EVIDENCE_TN = ("t1", "t5", "t10", "t20")
EVIDENCE_CATEGORIES = ("fund_z", "new_high", "accum", "any_evidence", "no_evidence")


def _evidence_cats(r: dict[str, Any]) -> list[str]:
    kinds = [str(k) for k in (r.get("kinds") or [])]
    cats: list[str] = []
    if any(k.startswith("资金z") for k in kinds):
        cats.append("fund_z")
    if r.get("new_high"):
        cats.append("new_high")
    if r.get("accum_days") is not None:
        cats.append("accum")
    cats.append("any_evidence" if r.get("has_evidence") else "no_evidence")
    return cats


def aggregate_evidence_kind_ledger(rows: list[dict[str, Any]], tn: str = "t5") -> dict[str, Any]:
    """纯函数:证据账行 → 每类证据的已熟样本 · 收益 / 超额中位 · 胜率 · 与同方向同晚无证据同侪的配对差.

    - 类别统计按 (数据日, 票) 去重(同一只票同晚挂在两条方向下只算一次);
    - 配对差 = 每个 (数据日, 方向) 组内「该类 alpha 中位 − 无证据同侪 alpha 中位」,再取各组中位(两边都要有已熟行)。
    """
    a_col, r_col = f"{tn}_alpha", f"{tn}_ret"
    out: dict[str, Any] = {"tn": tn, "by_category": {}, "paired_vs_peers": {}}
    for cat in EVIDENCE_CATEGORIES:
        seen: dict[tuple[str, str], dict[str, Any]] = {}
        for r in rows:
            if cat in _evidence_cats(r):
                seen.setdefault((str(r["trade_date"]), str(r["code"])), r)
        uniq = list(seen.values())
        al = [float(r[a_col]) for r in uniq if r.get(a_col) is not None]
        rt = [float(r[r_col]) for r in uniq if r.get(r_col) is not None]
        out["by_category"][cat] = {
            "rows_n": len(uniq),
            "matured_n": len(al),
            "ret_median": _med(rt),
            "alpha_median": _med(al),
            "win_pct": round(100.0 * sum(1 for a in al if a > 0) / len(al), 1) if al else None,
        }
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((str(r["trade_date"]), str(r["direction_key"])), []).append(r)
    for cat in ("fund_z", "new_high", "accum", "any_evidence"):
        diffs: list[float] = []
        for g in groups.values():
            mine = [
                float(r[a_col]) for r in g if r.get(a_col) is not None and cat in _evidence_cats(r)
            ]
            peer = [
                float(r[a_col])
                for r in g
                if r.get(a_col) is not None and "no_evidence" in _evidence_cats(r)
            ]
            if mine and peer:
                m1, m2 = _med(mine), _med(peer)
                if m1 is not None and m2 is not None:
                    diffs.append(m1 - m2)
        out["paired_vs_peers"][cat] = {
            "groups_n": len(diffs),
            "diff_median": _med(diffs),
            "diff_pos_pct": round(100.0 * sum(1 for x in diffs if x > 0) / len(diffs), 1)
            if diffs
            else None,
        }
    return out


def query_evidence_kind_ledger_pg(
    days_back: int = 30, tn: str = "t5", as_of: str | None = None
) -> dict[str, Any]:
    """DEC-227 点火榜证据 kind 前向收益账(`ignition_evidence_ledger`)唯一沙箱读口(`#827` · 2026-10-07)."""
    from datetime import date as _date
    from datetime import timedelta as _td

    from src.core.time_utils import today_cn

    if tn not in _EVIDENCE_TN:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_evidence_kind_input",
            root_cause=f"tn 只能是 {_EVIDENCE_TN},收到 {tn!r}",
        )
    dback = max(1, min(int(days_back), 400))
    try:
        as_of_d = _date.fromisoformat(as_of) if as_of else today_cn()
    except ValueError as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_evidence_kind_input",
            root_cause=f"as_of parse failed (need YYYY-MM-DD): {e}",
        ) from e
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT trade_date, direction_key, code, kinds, new_high, accum_days, has_evidence, "
                f"{tn}_ret, {tn}_alpha FROM ignition_evidence_ledger "
                "WHERE trade_date > %(d0)s AND trade_date <= %(d1)s ORDER BY trade_date, direction_key, code",
                {"d0": as_of_d - _td(days=dback), "d1": as_of_d},
            )
            rows = [dict(r) for r in cur.fetchall()]
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_evidence_kind_ledger",
            root_cause=f"SELECT ignition_evidence_ledger failed: {e}",
        ) from e
    finally:
        conn.close()
    for r in rows:
        r["trade_date"] = r["trade_date"].isoformat()
    agg = aggregate_evidence_kind_ledger(rows, tn)
    return {
        "as_of": as_of_d.isoformat(),
        "days_back": dback,
        "data_days": sorted({r["trade_date"] for r in rows}),
        **agg,
        "caveats": [
            "数据日 = 点火榜实际用的交易日 · 收益基准 = 该日收盘 · alpha 对 000300 · 百分数",
            "no_evidence = 同方向研究面里当晚无三种证据的成员(同侪基线);类别统计按 (数据日, 票) 去重",
            "写方 2026-10-07 起每晚落(无历史回灌)⇒ 首个 t5 读数约在上线后第 5 个交易日;同票每晚一行,名义 n 偏大,只报方向",
        ],
    }


def query_exit_quality_pg(
    days_back: int = 365,
    origin: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """出场质量 × 真实赔率(`exit_quality_daily` + `holding_cycles` 的**唯一沙箱读口**).

    🔴 **2026-09-08 `pending_work #433` 补** —— 两张表此前**零 MCP 读口**(全仓 grep 表名 0 命中,
    沙箱无 psql,PG 直连 refused)⇒ 周会 §2 ⑥「真实赔率 × 出场质量」四列 × 四行
    **一个数都取不到**,只能写「量尺积累中」。而这把尺是 DEC-213 §1.4 为治
    「卖侧胜率不许单独念」(某股 XXXXXX 到过 135 卖在 110、账上记 win、峰→卖回吐 18pp)
    专门建的 —— **它取不到,那个病就重新隐身了**。

    🔑 **聚合口径不在这里算** —— 复用两个既有纯函数
    (`winrate_verdict.derive_exit_quality` / `realized_odds.realized_odds_by_origin`),
    否则周会与证据包会各推一份口径(本项目最常见的分裂起点)。

    🔴 **`#768`(2026-09-28)· 读数恒按窗内全部周期算,`limit` 只截展示行**:
    ① `exit_quality_daily` 先按周期去重(`_EXIT_QUALITY_LATEST_PER_CYCLE_SQL` · 每周期取最新快照)
       再交 `derive_exit_quality`;原读法在 `LIMIT` 截断后聚合快照行,读数随 `limit` 变、且一个周期
       每天 +1 行就能凑满 n=20 的门槛。
    ② `holding_cycles` 同理取窗内全部周期(本就一周期一行)算真实赔率,展示行才截 `limit`。
    ③ `origin` 过滤对 `holding_cycles` 放在 `fill_cycle_origin` **之后**做:0216 之前归档的周期
       `origin` 列全空(生产现查 26/26),原先在 SQL 里 `hc.origin = %(origin)s` ⇒ 传了 origin 就
       一个周期都捞不到,真实赔率那一行被读成「没有样本」(与 ① 同族:参数悄悄改了分母)。
    """
    dback = max(1, min(int(days_back), 1200))
    lim = max(1, min(int(limit), 500))
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        params: dict[str, Any] = {"dback": dback, "origin": origin or None}
        with conn.cursor() as cur:
            cur.execute(_EXIT_QUALITY_LATEST_PER_CYCLE_SQL, params)
            eq_rows = [dict(r) for r in cur.fetchall()]
            cur.execute(
                f"SELECT {_HOLDING_CYCLE_COLS} FROM holding_cycles hc "
                "WHERE hc.opened_at >= (now() - make_interval(days => %(dback)s)) "
                "ORDER BY hc.opened_at DESC",
                params,
            )
            cyc_rows = [dict(r) for r in cur.fetchall()]
        # 🔴 **这一步不能省**(`realized_odds_by_origin` docstring 明写):0216 之前归档的周期
        #    没有 `origin` 快照,不现算就会**全部落进 `legacy` 单列** ⇒ system / owner 两行
        #    永远是空的。而「要治的病正好全在 0216 之前」—— 把能算出来的答案说成算不出,
        #    正是这条读口存在的理由的反面。只在**读时**补,不写库。
        from src.db.holdings import fill_cycle_origin

        cyc_rows = fill_cycle_origin(conn, cyc_rows)
        # 🔴 `#838` ①(2026-10-07):按批次出场尺 —— 与周期尺并排(周期只在股数归零才关 ⇒ 09-04 起 n=0)
        try:
            from src.fetch.exit_quality import sell_batch_rows, summarize_sell_batches

            batch_rows = sell_batch_rows(conn, days_back=dback)
            batch_block: dict[str, Any] = {
                "summary": summarize_sell_batches(batch_rows),
                "rows": batch_rows[:lim],
            }
        except Exception as e:  # noqa: BLE001 · 新尺读失败只少这一块,周期尺照返
            batch_block = {"error": f"{type(e).__name__}: {e!s:.160}"}
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_exit_quality",
            root_cause=f"SELECT exit_quality_daily / holding_cycles failed: {e}",
        ) from e
    finally:
        conn.close()
    if origin:
        # ③ 现算 origin 之后再滤(见 docstring)· 快照 origin 与现算 origin 同一判据(0216 视图)
        cyc_rows = [c for c in cyc_rows if c.get("origin") == origin]

    from src.analytics.realized_odds import realized_odds_by_origin
    from src.analytics.winrate_verdict import derive_exit_quality

    readout = derive_exit_quality(eq_rows)
    odds = {k: v.as_dict() for k, v in realized_odds_by_origin(cyc_rows).items()}
    snapshot_rows_n = sum(int(r.get("snapshot_n") or 0) for r in eq_rows)

    def _jsonable(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d.pop("cost_basis_history", None)  # 只作 origin 现算的输入,不回传
            for k, v in list(d.items()):
                if isinstance(v, _decimal.Decimal):
                    d[k] = float(v)
                elif hasattr(v, "isoformat"):
                    d[k] = v.isoformat()
                elif k == "cycle_id" and v is not None:
                    d[k] = str(v)
            out.append(d)
        return out

    return {
        "window_days": dback,
        "origin_filter": origin,
        "exit_quality": readout,
        "realized_odds_by_origin": odds,
        # 展示行:每周期一行(窗内最新快照 · `snapshot_n` = 该周期窗内快照行数)· 只有这里受 `limit` 截断
        "exit_quality_rows": _jsonable(eq_rows[:lim]),
        "holding_cycles_rows": _jsonable(cyc_rows[:lim]),
        # `#838` ①:每笔卖出一行(不需要股数 · 卖价按卖出日 qfq_ratio 换前复权 · 峰 = 本周期开仓 → 卖出日 close 峰)
        "sell_batches": batch_block,
        "rows_note": (
            f"读数按窗内全部周期算,与 limit 无关:exit_quality_daily 原始快照 {snapshot_rows_n} 行"
            f" → 按 (account_id, code, cycle_seq) 取最新一行 = {len(eq_rows)} 个周期;"
            f"holding_cycles {len(cyc_rows)} 个周期。limit={lim} 只截展示行"
            f"(exit_quality_rows 展示 {min(lim, len(eq_rows))}/{len(eq_rows)} · "
            f"holding_cycles_rows 展示 {min(lim, len(cyc_rows))}/{len(cyc_rows)})"
        ),
    }


#: `query_three_section_ledger` · 三段账逐行(DEC-283 D7 · `playbook_outcomes.section` 非空)× 当日有效档(读时连作战计划)
#: 🔴 W8 第 7 组:`night_plan`(夜里清单照做)段删 ⇒ 读口只认现存两段(历史行留在表里 · 不再出读数)
_THREE_SECTION_ROW_SQL = """
SELECT po.section, po.side, po.template_id AS tactic, b.gear_effective AS gear, po.code, s.name,
       po.basis_date, po.outcome, po.basis_kind, po.basis_price, po.t1_ret, po.t3_ret, po.t5_ret,
       po.near_miss, po.min_gap_pct, po.leg, po.decision_id::text AS decision_id,
       po.source_decision_id::text AS source_decision_id
FROM playbook_outcomes po
LEFT JOIN battle_plan_daily b ON b.plan_date = po.basis_date
LEFT JOIN stocks s ON s.code = po.code
WHERE po.section = ANY(%(sections)s) AND po.trigger_id IS NULL AND po.plan_id IS NULL
  AND po.basis_date >= %(since)s AND po.basis_date <= %(d)s
ORDER BY po.basis_date DESC, po.section, po.code
"""


def query_three_section_ledger_pg(
    days_td: int = 5, side: str = "buy", as_of: str | None = None, limit: int = 60
) -> dict[str, Any]:
    """三段账「战法 × 环境档」读口(DEC-283 D7 · 2026-10-12 · `#886` 第二档 · 周会 §3).

    写方 = 19:10 `close_trigger` ③c → `src/fetch/three_section_ledger.py`(三段定义 · 回连 · 日线近似口径全在其模块头);
    分桶函数同在那里(`bucket_rows` / `section_totals`)⇒ 本读口只取行、连当日有效档、调分桶,不另立口径。
    返回本窗(近 N 个交易日)与上线以来两套桶;`rows` 只展示本窗前 `limit` 行(读数恒按全部行算)。
    """
    from datetime import date as _date

    from src.core.time_utils import today_cn
    from src.fetch.close_trigger import _window_since
    from src.fetch.three_section_ledger import (
        LEDGER_START,
        SECTION_LABELS,
        SECTIONS,
        TACTIC_EXTRA_LABELS,
        TREND_ONLY_N,
        bucket_rows,
        section_totals,
    )

    if side not in ("buy", "sell", "all"):
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_three_section_input",
            root_cause=f"side 须 ∈ buy / sell / all · 收到 {side!r}",
        )
    k = max(1, min(int(days_td), 60))
    lim = max(0, min(int(limit), 300))
    try:
        as_of_d = _date.fromisoformat(as_of) if as_of else today_cn()
    except ValueError as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="validate_three_section_input",
            root_cause=f"as_of parse failed (need YYYY-MM-DD): {e}",
        ) from e
    try:
        conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="pg_connect",
            root_cause=f"PG connect failed: {e}",
        ) from e
    try:
        since, by_calendar = _window_since(conn, as_of_d, k)
        with conn.cursor() as cur:
            cur.execute(
                _THREE_SECTION_ROW_SQL,
                {"since": LEDGER_START, "d": as_of_d, "sections": list(SECTIONS)},
            )
            all_rows = [dict(r) for r in cur.fetchall()]
        # 🔴 W8 第 4 组:买入成交按入场类别分开记分(指令账 `price_trace.entry_class` · 十五类 + 三种入口 × 前一日是否涨停 ·
        #    换尺日起 · 不回落到夜里剧本的战法 · 成交价经成交正口 · 之后表现经前向收益助手)
        # rule:score.data_era(直接成交期才有 · 与之前不相加)
        from src.db.fill_facts import SCORE_RULER_SINCE as _R0
        from src.fetch.desk_selfcheck import entry_point_stats, fetch_entry_rows

        _entry = entry_point_stats(fetch_entry_rows(conn, _R0, as_of_d))
    except psycopg.Error as e:
        raise MCPServerError(
            component="mcp/holdings-read",
            operation="query_three_section_ledger",
            root_cause=f"SELECT playbook_outcomes(三段账)failed: {e}",
        ) from e
    finally:
        conn.close()
    for r in all_rows:
        for key, v in list(r.items()):
            if isinstance(v, _decimal.Decimal):
                r[key] = float(v)
    if side != "all":
        all_rows = [r for r in all_rows if r.get("side") == side]
    win_rows = [r for r in all_rows if r["basis_date"] >= since]
    from src.core.exec_era import exec_era_of_trade_date

    def _era_of(r: dict[str, Any]) -> str | None:
        bd = r.get("basis_date")
        return exec_era_of_trade_date(bd if isinstance(bd, _date) else None)

    def _iso(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {kk: (vv.isoformat() if hasattr(vv, "isoformat") else vv) for kk, vv in r.items()}
            for r in rows
        ]

    return {
        "as_of": as_of_d.isoformat(),
        "side": side,
        "ledger_start": LEDGER_START.isoformat(),
        "sections": SECTION_LABELS,
        "tactic_extra_labels": TACTIC_EXTRA_LABELS,
        "trend_only_n": TREND_ONLY_N,
        "window": {
            "days_td": k,
            "since": since.isoformat(),
            "by_trade_calendar": by_calendar,
            "rows_n": len(win_rows),
            "totals": section_totals(win_rows),
            "buckets": bucket_rows(win_rows),
        },
        "since_launch": {
            "since": LEDGER_START.isoformat(),
            "rows_n": len(all_rows),
            "totals": section_totals(all_rows),
            "buckets": bucket_rows(all_rows),
        },
        # DEC-332 ⑤ · 三段账按执行纪元分段不相加(人执行期 / 直接成交期 · `src/core/exec_era.py`)
        "by_era": {
            era: section_totals([r for r in all_rows if _era_of(r) == era])
            for era in ("user_exec", "auto_fill")
        },
        "entry_points": {
            "since": _R0.isoformat(),
            **_entry,
            "note": (
                "买入成交相对成交价的当日收盘 / 次日 / 5 日(均 / 中位 · n · 只经前向收益助手)· classes = 入场类别(及 × 前一日是否涨停)·"
                " doors = 三种入口(当天买 / 次日分歧后的确认 / 买线不买票)· 没带入场类别的(加仓 / 换仓 / 恐慌腿)计 no_class_n ·用户坚持单列 · 读数不是闸"
            ),
        },
        "rows": _iso(win_rows[:lim]),
        "rows_note": (
            f"读数(totals / buckets)按全部行算,与 limit 无关;rows 只展示本窗前 {min(lim, len(win_rows))}"
            f"/{len(win_rows)} 行(basis_date 倒序)"
        ),
        "units": {
            "t1_ret|t3_ret|t5_ret|t1_med|t5_med": "百分数(+0.44 = +0.44%)· 价格涨跌幅,不是「对我们有利的幅度」",
            "t1_pos|t5_pos": "占比小数 · 只在已熟行里算",
            "filled_n": "有基准价的行(照做可成交 / 真成交)· tN 只在这些行里算",
            "unfillable_n": "照做也成交不了(指令区间 / 指令价当日没到)· outcome=expired",
            "unpriced_n": "照做价取不到(指令无价)或成交回报没写价 · 不进 tN",
        },
        "caveats": [
            "两段同一套 tN(19:10 ④ / ④a)· 🔴 基准日 ≥ 换尺日(fill_facts.SCORE_RULER_SINCE)起只经前向收益助手(复权比值 · 交易日历数日 · "
            "停牌那一格空不顺延),之前的行照旧未复权收盘、这只票自己的行序 · 未满 1 / 5 个交易日的行不进 n_t1 / n_t5(None 不是 0)",
            "日线近似:指令段只按「指令价 / 指令区间当日成交过没有」,不看到价时刻,不模拟卖出计划;🪦 夜里清单照做一段随夜里买单退场(W8 · 历史行不再出)",
            "买入侧的桶 = 指令账 price_trace.entry_class(十五类 · 入场类别 · 入口)· 没带入场类别的买入归 holding(当天持仓剧本里有)/ unlisted;"
            "卖出侧回连本账最近一笔同码买入的桶 · 没有 ⇒ holding · 历史行里的六种买法名只在换尺之前",
            "环境档 = 当日 battle_plan_daily.gear_effective(夜定 + 盘中改档后的终值)· 无计划日单列「无作战计划」",
            f"trend_only=true(n_t1 或 n_t5 < {TREND_ONLY_N})⇒ 只念趋势与 n,不裁、不改底线与剧本模板(只提案 · DEC-226)",
            "卖出侧 +5% = 卖早了;side='all' 时两向分桶各念,不许一把平均",
        ],
    }


def register_holdings_read_tools(server: FastMCP) -> None:
    """构建 holdings-read-mcp · 注册 read tools + health_ping."""

    @server.tool(
        name="list_active_holdings",
        description=(
            "查询所有活跃持仓 · closed_at IS NULL · 按 position_size 倒序。 "
            "真用:position-health-comprehensive(持仓健康 / 相关性 reference)+ 哨兵 / 作战台两场(执行官)/ 投研对话的持仓核对。 返回 "
            "list[dict] · 含字段: code / cost_price(WAC 加权 · DEC-078)/ current_price / high_price / "
            "position_size(DEC-132 派生真占比小数 · =市值÷账户权益 · 0.1559=15.59% · **>1.0 = 数据问题**(账户全现金 · 杠杆已随 DEC-214 C-3b 移除)· 看 "
            "position_size_basis 辨来源)/ **position_size_basis**(DEC-132 · 'derived'=真占比[账户 cash + "
            "真股数齐全]/ 'fallback'=意图比例 quantity_pct[cash 或股数缺]· 2026-07-19 P3-10 注:capital-aware "
            "激活后生产态已 derived · 逐行读本字段辨来源勿凭印象)/ **quantity_shares**(DEC-132 · 真实持股数 · NULL=未录入真股数 → "
            "position_size 走 fallback)/ pnl_pct(衍生 · 按 direction 长短分算)/ cost_basis_history(JSONB)/ "
            "first_added_at / last_updated_at / closed_at / **direction**(DEC-078 · 'long'/'short')/ "
            "**short_notional**(DEC-078 · 融券负债 · long 时 NULL)/ **last_buy_date**(DEC-074 · 最近一次 "
            "buy/add 日期 · NULL 表示老持仓)/ **t1_status**(份额口径 · 2026-09-23 `#752` 与执行卡同判据 · "
            "'CAN_SELL_TODAY'/'PARTIAL_SELLABLE'(今日加仓锁定一部分 · 昨仓可卖)/'BLOCKED_SAME_DAY_BUY'(整仓锁定)/'UNKNOWN';"
            "配 **t1_sellable_shares** / **t1_locked_shares** / **t1_basis**('shares' | 'position_fallback' 股数缺时整仓兜底))/ **name**(DEC-085 v8 · stocks.name "
            "latest 真权威 · 不再用 holdings.name stale 名)/ holdings_name(legacy · 仅 backwards compat · "
            "2026-07-19 P3-10 注:可能为 NULL[新券/北交所等未回填 · 如 XXXXXX]· 引用名一律用 name 字段[stocks 表 fallback]· "
            "以 get_realtime_quote_extended 真核为准 · DEC-085 闸门 12 对偶)/ **latest_pe_ttm**(DEC-085 v8 · "
            "daily_quotes 最新交易日 PE_TTM trailing)/ **latest_mcap_yi**(DEC-085 v8 · daily_quotes 最新交易日 "
            "总市值 亿 · DEC-117 口径治本=总市值)/ **reconcile_stale_days**(DEC-085 v8 · NOW - last_updated_at "
            "天数 · ≥7 提醒 reconcile)/ **holding_horizon**(⚠️ 历史标签 · DEC-218 D5 三轨退役 · 新仓写 NULL · "
            "不再是任何分组 / 过滤键 · W1-16; 原 DEC-128 三轨道标签 core/swing/t1 · 退出铁律互相隔离: core "
            "动态估值退出[绝不因近期没翻倍砍仓]/ swing 结构失效/目标位 / t1 T+1 纪律[达标+3~7%走 · 止损-3~4%走 · T+3 强制处置 · "
            "禁'再等等'展期] —— 三轨时代的持仓监控按此列分轨;**现已不按它分组**,退出纪律跟 `realize_basis` 走)。 ⚠️ T+1 判断:你直接读返字段 t1_status · 'CAN_SELL_TODAY' 时你出 sell · "
            "'BLOCKED_SAME_DAY_BUY' 时你改 action='hold'/'trim' (A 股 T+1:你今天买的票 · 明天交易日就可以卖 · 不需等满 24 "
            "小时)。 ⚠️ stock_name 引用:你的 name 来自此字段(stocks.name verified)· 不凭训练数据 / 反向推 name。 ⚠️ "
            "mcap/PE 引用:你的估值走 latest_mcap_yi + latest_pe_ttm · 不凭印象 anchor 训练数据 mcap。 ⚠️ stress-test "
            "真核:看到 direction='short' 时 overnight_sentinel 推 long 同股 reject(反向冲突)。 "
            "**account_id**(DEC-132 Phase 1.5 NEW · 可选 · 默认 'main' 主账户 = 持仓监控 / 风控只看这个 · 全部持仓由系统管 · DEC-332)· 传具体账户名(如 "
            "'broker_b')看该账户 · 传 'all' 看全账户。返回每行含 account_id 字段。 ⭐⭐ **DEC-173 NEW · 盈亏三口径(ISSUE-D 治本)"
            "**:WAC 卖出不回流成本池 ⇒ 已实现亏损被从成本池抹掉(XXXXXX 某股:系统 N / 真实 N / 差 N 万 = 历次减仓已实现亏损)"
            "。 返回体现同时给三个数,**别只看一个**: ① `pnl_pct` = `pnl_pct_wac` = **未实现浮动盈亏**(现价 vs 当前持仓 WAC); ② "
            "`pnl_pct_net` = **本周期累计**((市值 − 净投入) ÷ 净投入,净投入=已投入−已回笼 · 含已实现) —— "
            "**报告/卡片/持仓法庭的默认展示数**,回答「这一轮我到底赚了亏了」; ③ `realized_pnl` / `unrealized_pnl` / "
            "`net_invested` / `market_value` 绝对额, `lifetime_realized_pnl` 跨全部持仓周期累计(ISSUE-G · 含 "
            "holding_cycles 归档周期)。 ⭐ **DEC-173 A5 · 跨周期票必须并列念两个数(ISSUE-24)**:全仓进出会开新持仓周期,新周期成本 = 新买价 "
            "⇒ **浮亏归零重算**,「这只票总共亏了多少」被周期切碎。行内 `cross_cycle=true` 时 `lifetime_note` "
            "会给现成表述,**持仓法庭/卡片/报告必须原样并列**「本周期浮亏 X% / 全周期累计已实现 Y 元」;只念本周期 = 系统性低估这只票的真实累计损益。"
            "`cross_cycle=false` 的票该字段为 null(不产生噪声)。 ⚠️ **闸门口径不变**:反死扛四档(−10/−15/−20/−25%)"
            "、反贪婪四档(+20/+50/+100/+200%)、各仓 kill 价位比对 **一律仍读 ①未实现口径**。「浮亏/浮盈」按定义就是未实现,把已实现亏损塞进「浮亏」"
            "是类别错误(某股换口径当天就会假穿 −25% 档,而那 N 万是 7 月就发生的旧事不是新回撤)。②只进展示与复盘,**不是任何闸门的输入**。 ⚠️ "
            "`ledger_complete=false` / `ledger_gap_n>0` ⇒ 本周期有成交缺股数或价无法入账,`pnl_pct_net` 返 None(诚实缺省 ·"
            " 不用反推值冒充真值)· 逐行读 `pnl_basis_note`。 ⚠️ **三口径均不含手续费/印花税/分红/滑点**(用户2026-08-08 授权简化)⇒ "
            "与券商实际有已知系统性小偏差(A 股双边约 0.1-0.3%)· **引用时必须原样标注「不含费用与分红」**,不得当对账依据。 ⭐ **DEC-173 NEW · "
            "`guard`(保护腿在位性 · §4.3 hard ratchet 连带必办项)**:`{status, armed_value, ratchet_floor, "
            "last_fired_at, note}`。`status='breached_no_leg'` = **`position_guard` 这一层(A 层机器 "
            "trailing 腿)被击穿且按 hard ratchet 不再重挂**。🔴 **本字段只描述 A 层,不是整仓结论** —— B 层(庭裁 kill 线 / court "
            "条件退出腿)是否在位请读 `trigger_ledger`;**整仓到底有没有保护,唯一权威判据是 `query_pending_rulings` 的 "
            "`guard_breached_no_leg`**(它查全 armer 面的 `arm_side='sell' ∧ below ∧ armed ∧ "
            "未过期`,并扣除庭已显式豁免的仓)。把本字段当整仓结论读,正是「两仓合计 38.1% 裸奔 9 个交易日」那次假读数的来源(真值 30.29%,且两仓当时都有 armed "
            "卖出侧保护腿)。⇒ 它出现时:若 `query_pending_rulings` 同时报了该仓,持仓法庭段1 **必须**当轮出终态(重挂更低位需显式裁决 / 减仓 / "
            "认定不需保护);若队列没报,说明 B 层有腿或已被显式豁免,**不需要重复裁**;`not_applicable` = 旧 core/t1 轨历史仓(拍板17 边界);"
            "`never_armed` = 本周期从未武装(19:05 后仍此值即异常)。"
        ),
    )
    def list_active_holdings_tool(account_id: str = "main") -> list[dict[str, Any]]:
        # DEC-132 Phase 1.5 · 默认 main(系统建议仓)· 'all'/'*' = 全账户 · 其余=指定账户
        acct = None if account_id.lower() in ("all", "*") else account_id
        return list_active_holdings_pg(acct)

    @server.tool(
        name="get_holding",
        description=(
            "查询单股持仓详情 · 不存在或已 closed 真核返回 None。 code 6 位股票代码(如 XXXXXX)。 "
            "用途:position-health-comprehensive(反死扛 / 反贪婪)+ sell-strategy-comprehensive(卖出评估)单股触发时。 返回 "
            "dict · 字段跟 list_active_holdings 完全一致(含 DEC-085 v8 5 新字段: t1_status / verified name / "
            "latest_pe_ttm / latest_mcap_yi / reconcile_stale_days · + holding_horizon(历史标签 · "
            "DEC-218 D5 三轨退役 · 新仓 NULL · 只回不判) + DEC-132 position_size 派生真占比[>1.0 = 数据问题 · 账户全现金无杠杆]/ "
            "position_size_basis / quantity_shares + **DEC-173 盈亏三口径**[pnl_pct_wac 未实现 / pnl_pct_net "
            "本周期累计 / realized_pnl+unrealized_pnl+lifetime_realized_pnl 绝对额]与 **guard 保护腿状态**)· 或 "
            "None。 ⚠️ 反死扛/反贪婪四档与 kill 价位比对**读未实现口径 pnl_pct**(不改档);pnl_pct_net 只作展示与复盘。 ⚠️ "
            "三口径**不含手续费/分红/滑点**,引用必须原样标注(详见 pnl_basis_note 字段)。 **account_id**(DEC-132 Phase 1.5 NEW "
            "· 可选 · 默认 'main' · 多账户同 code 独立行 · 按账户查)。"
        ),
    )
    def get_holding_tool(code: Code, account_id: str = "main") -> dict[str, Any] | None:
        try:
            input_data = GetHoldingInput(code=code)
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_input",
                root_cause=f"GetHoldingInput validation failed: {e}",
            ) from e
        return get_holding_pg(input_data.code, account_id)

    @server.tool(
        name="list_candidate_pool",
        description=(
            "查询候选股池 · removed_at IS NULL · 按 added_at 倒序。 🔴 **source 分两档(2026-09-10 全量现查 · "
            "`pending_work #538`;`weekly_screen` / `证据包异动筛` / `earnings_pivot` 库里从来没有过任何一行,传它们必得空列表 "
            "—— 而空列表读起来像「今天没有」不像「这个来源不存在」)**: **仍在写入** = `system` / `footprint_discovery` / "
            "`industry_chain` / `user_self`; **已停写**(历史行仍可查 · 写方已停)= `r1_early`(写方末次 "
            "2026-08-28 · ⚠️ 被移出池的旧行若被 `mark_fast_track` 复活,10-18 前会带着旧来源以新入池时间出现〔002134 10-16 · 603906 10-09〕· 10-18 起复活时来源改记 `system`)/ `leader_channel`(末次 2026-08-17 · 它的产出方 r1_leader 已随 DEC-171 v4 退役)/ "
            "`intraday_catalyst` · `narrative_radar` · `sunday_briefing`(末次 2026-07-3x = v4 切换日)/ "
            "`user_friend`(末次 2026-05-12)。可选 · 不指定全部。 真用:研判场 / 投研对话的候选池核对 + "
            "启动覆盖(company-fundamentals-comprehensive 启动覆盖 reference)。 返回 list[dict] · 含 code / name "
            "/ industry / source / **entry_stage**(DEC-109 Phase 0 NEW · 题材生命周期 6 stage 之一 或 NULL)/ "
            "**early_signals**(DEC-109 Phase 0 NEW · 早期信号证据包 JSONB · net_profit_yoy_pct / "
            "revenue_yoy_pct / mcap_yi / pe_ttm / pct_30d / report_period 等 · 或 NULL)/ "
            "**armed_triggers**(DEC-128 A4 NEW · 触发条件数组 JSONB [{type:above/below/event, value, "
            "confirm, expiry, action_on_fire, fired_at}] · 盘中 trigger_scan 5 分钟机器扫 · fired_at "
            "非空=已触发待处置[S8 disposition 对账]· NULL=未武装[observe 应武装 · A4])/ added_at / notes。 ⚠️ "
            "找早期标(stage_1/2)优先用 list_early_candidates(直读 v_candidate_pool_early view · 只返早期标 · 跨 "
            "source)· 本工具适合按 source 全量扫(仍在写入的那四个)。 🔒 exclude_sources(DEC-150 N1):排除指定来源。**当前无需排除任何 "
            "source**(打板线 2026-09-03 由用户拍板退役,`intraday_catalyst` 自 2026-07-31 零写入,传它是空转);"
            "本参数留给将来真出现需隔离的 sleeve。 🟢 DEC-154 有界扫描:limit 默认 100(added_at DESC · clamp≤500)· "
            "include_signals=False(默认)精瘦只返标量 + armed_triggers(保留 · 处置裁决用)· 砍 early_signals/notes;"
            "需早期证据包传 include_signals=True(单码取全包的 get_early_candidate 已于 2026-10 退役)。"
        ),
    )
    def list_candidate_pool_tool(
        source: str | None = None,
        exclude_sources: list[str] | None = None,
        limit: int = 100,
        include_signals: bool = False,
    ) -> list[dict[str, Any]]:
        try:
            input_data = ListCandidateInput(
                source=source,  # type: ignore[arg-type]  # pydantic 真核校验 Literal
                exclude_sources=exclude_sources,  # type: ignore[arg-type]
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_input",
                root_cause=f"ListCandidateInput validation failed: {e}",
            ) from e
        return list_candidate_pool_pg(
            input_data.source,
            input_data.exclude_sources,
            limit=limit,
            include_signals=include_signals,
        )

    @server.tool(
        name="list_early_candidates",
        description=(
            "查询早期标候选股 · 直读 v_candidate_pool_early view(DEC-109 Phase 0 NEW · 2026-06-02)。 view "
            "已内置过滤:entry_stage ∈ stage_1_germination(萌芽)/ stage_2_diffusion(扩散) + removed_at IS NULL "
            "+ 按 added_at 倒序 · 跨全部 source(无 source 参数)。 entry_stage 由写入方入池时标注(现役 / 已停写 source 见 "
            "list_candidate_pool · `#538`;r1_early / sunday_briefing 已停写,历史行仍可查)。 用途:weekly_review "
            "周末扫底早期粗筛(与 query_game_state 的建仓签名并用 · DEC-263 起 query_early_footprint 池内停写 · 有新浮现 → `record_decision(action='watch_add')` 入池)+ "
            "研判场 / 裁决庭按需核对;「主推必含 ≥1 早期标」的硬凑名额已随 R4 退役(DEC-218 ⑨ 判断不硬凑)。 返回 list[dict] · 含 code / "
            "name / industry / source / **entry_stage**(stage_1_germination / stage_2_diffusion)/ "
            "**early_signals**(JSONB 证据包 · net_profit_yoy_pct / revenue_yoy_pct / mcap_yi / pe_ttm / "
            "pct_30d / report_period 等)/ added_at / notes。 ⚠️ 早期标技术系统通常未到位:基本面拐点 + 资金悄悄买即可 conf 5 "
            "起步(段位是必答判断不是买入闸 · 吸筹段下注须写清为什么现在就是买点 · 只有派发段禁新买 · DEC-287 E-1)。空 list 时是真没早期候选(不是故障)。 🟢 DEC-154 "
            "有界扫描:limit 默认 50(added_at DESC · clamp≤200)· include_signals=False(默认)精瘦只返 "
            "code/name/industry/source/entry_stage/added_at(砍 early_signals/notes)· "
            "需早期证据包传 include_signals=True(单码取全包的 get_early_candidate 已于 2026-10 退役)。"
        ),
    )
    def list_early_candidates_tool(
        limit: int = 50, include_signals: bool = False
    ) -> list[dict[str, Any]]:
        return list_early_candidates_pg(limit=limit, include_signals=include_signals)

    @server.tool(
        name="query_pushed_cards",
        description=(
            "🔴 **系统当日/指定日推给用户的飞书卡**(读 `alert_history`)· 2026-08-31 DEC-209 建。 **用途 = "
            "让任务知道系统今天已经说过什么**(不然只能读被 15:25 eod_sweep 改写过的 PG 台账)。 实证(2026-08-31):`eod_log` "
            "据台账断言「XXXXXX 减仓裁决**在系统里没有任何载体承接**,今天没有任何机制会提醒你 —— 这是系统的问题不是你的」,而当天 **09:26 与 14:48 "
            "各推过一张「🔴 卖出激活 XXXXXX 减到 N」**。⇒ 一次真实的执行缺口被写成了系统缺口,**方向正好反了**。 参数:date('YYYY-MM-DD' · "
            "默认今天 CN)· limit(默认 60 · clamp≤200)· key_prefix(可选 · 按 alert_key 前缀过滤,如 'trigger_' 只看扳机类)"
            " · ids(可选 · 卡号列表 = 作战台事件流 `alert#<id>` / 本工具返回的 id ⇒ 只返这几张并**带正文 body** · 一次 ≤10 张 · "
            "给了就忽略 date / key_prefix)。 返 list[dict]:id / pushed_at(HH:MM:SS)/ alert_key / title / template / urgency / "
            "delivery_status('sent' / 'digest_only' / 失败态)。**清单模式不返正文 body**(整日正文会灌爆上下文);要读某张卡的正文 ⇒ "
            "`ids=[卡号]`。 ⚠️ `delivery_status='digest_only'` = 并入日度汇总卡不单独推(DEC-171 决议7),**不是没送达**。"
        ),
    )
    def query_pushed_cards_tool(
        date: str | None = None,
        limit: int = 60,
        key_prefix: str | None = None,
        ids: list[int] | None = None,
    ) -> list[dict[str, Any]]:
        return query_pushed_cards_pg(date=date, limit=limit, key_prefix=key_prefix, ids=ids)

    @server.tool(
        name="get_holdings_summary",
        description=(
            "组合摘要统计 · DEC-078 NEW(2026-05-23)· 拆 long/short 长短两侧。 真用:position-health-comprehensive "
            "相关性分析 + position-health-comprehensive 资金曲线守护 + review-attribution-comprehensive 月度审计 "
            "整体快照。 返回 dict · 含 holdings_count(总家数)/ **long_count** / **short_count** / "
            "total_position(全部 · 兼容旧调用方)/ **long_total** / **short_total** / "
            "**net_exposure**(=long_total-short_total · 负数=净空头)/ "
            "**gross_exposure**(=long_total+short_total · 总敞口)/ avg_pnl_pct(算术平均 · 兼容)/ "
            "**avg_pnl_pct_long**(long 侧)/ **avg_pnl_pct_short**(short 侧 · 价格跌=空头浮盈)/ max_position / "
            "min_position / **short_notional_sum**(融券负债总额 · 元)。 **account_id**(DEC-132 Phase 1.5 NEW "
            "· 可选 · 默认 'main' 主账户摘要〔全部持仓由系统管 · DEC-332〕· 'all' 全账户聚合)。"
        ),
    )
    def get_holdings_summary_tool(account_id: str = "main") -> dict[str, Any]:
        # DEC-132 Phase 1.5 · 默认 main(系统建议仓摘要)· 'all'/'*' = 全账户聚合
        acct = None if account_id.lower() in ("all", "*") else account_id
        return get_holdings_summary_pg(acct)

    @server.tool(
        name="list_trigger_ledger",
        description=(
            "DEC-158 · 触发器台账读取(trigger_ledger 全生命周期单一真相 · armed_triggers JSONB 是它的镜像)。status "
            "过滤:'armed'(待触发)/ 'fired'(已触发 · disposed_at NULL = ⚠️ 待处置 · evening/morning 必须逐个处置)/ "
            "**'pending_arm'(已建腿待放行 · 数腿时别只数 armed/fired —— 漏掉这一档与「没有待放行的腿」长得一模一样)** / 'expired' / "
            "'disarmed' / 'replaced' / 省略=全部。code 过滤单票。 🟢 DEC-168 有界输出(2026-07-24 · 治 82KB 上下文炸弹)"
            ":limit 默认 30(红区 fired-未处置排最前 · clamp≤200)· 🔴 **截断不静默**:取满且台账更多时,列表**末尾追加一行** "
            "`code='__TRUNCATED__'` / `_truncated=True` /`total_matching`(台账总数)—— **计数或算比例前必须剔除该行**;"
            "看到它就显式传 limit=200 重取,仍截断则本期只报趋势不报比例。没有这一行 = 没有被截断。· full_text=False(默认)"
            "confirm/disarm_reason/disposed_action 超 160 字符截断加「…[截断]」标 · 单票处置需全文 → full_text=True + "
            "code 过滤。 🔴 **三个顶层键(W1-2)**:`stop_basis`(close / intraday / NULL=未声明 ⇒ 卖出侧下穿腿默认盘中 · DEC-328 ①;买入腿默认 close · DEC-175 "
            "§6.4)· `last_check_at` / `last_check_result`(trigger_scan 每 5 分钟写:`match@价` / "
            "`no_match@价` / **`band_hold@价` = 现价已到线但腿上的现价护栏(如「≤30.40 才买」)不满足,按设计不触发、腿不消耗,价格回到区间再响**(2026-10-04)/ **`close_basis_hold@价` = 现价已到线但该腿是收盘口径,盘中按设计不触发,由 14:48 尾盘扳机按收盘价核**"
            " / **`no_quote@—` = 本轮没拿到行情(不是「没到」· 下轮重试)** / **`auction0926_<结论>:<原因>@价`、"
            "`tail1448_<结论>:<原因>@价` = 09:26 竞价 / 14:48 尾盘扳机核过这条腿(没响也留痕)**"
            " / **`fill:executed(decision …)` = 人按腿价先成交、这条腿被成交消耗**(2026-10-09 · 矩阵 G13 / G14 / G15))。"
            "处置章 `disposed_action` 以 `fill:` 开头 = 这条腿已被一笔成交逐腿记账(分批单的那一份已买到 / 卖掉,不复位)。⚠️ "
            "**明写** `stop_basis=close` 的卖出腿盘中不响**是设计不是缺陷**(XXXXXX #2066 曾被三份报告登成「到价未 fire」,实为 14:48 fired "
            "@10.20);要判它有没有被核,读 `last_check_result`,不要读 status。 返回 "
            "list[dict]:trigger_id(manage_trigger 操作用)/ code / name(stocks 真名 · 闸门12)/ "
            "trigger_type(above/below/event)/ value(触发价)/ confirm(确认条件)/ expiry / action_on_fire / "
            "armed_by(武装方 task)/ armed_at / status / fired_at / fired_price / disposed_at / "
            "disposed_action(**机械章**:eod_sweep 等 job 自动写的那句)/ ⭐ **court_ruling + "
            "court_ruling_at**(DEC-173 ISSUE-21 · **人裁章**:裁决庭对这条腿的终态结论 —— 为什么不重新挂 / 改挂哪里 / 为何销账;"
            "与机械章**正交并存互不覆盖**,写它走 `manage_trigger(operation='court_ruling')`)/ ⭐ "
            "**court_ruling_kind**(AUDIT-2026-08-31 A-16 · 那次裁决属于三选一里的哪条:`rearm_same` ①按原腿重挂 / "
            "`rearm_changed` ②改腿型追入 / `dispose` ③销账 / `hold_as_is` ④维持不动不产新腿;**写口必填**,散文仍归 "
            "court_ruling。裁 `rearm_*` 之后若该票始终没有活腿,`court_rearm_unfilled` 会把它拉进必办队列 —— 治「决议停在文字上」· "
            "NULL = 本列上线前旧行)/ disarm_reason / source_decision_id / **tier(executable=fired 机械核对→照做卡 ·"
            " advisory=信息卡 · DEC-163 批 3 补读侧)**/ suggested_position_pct / stop_price(入场初始止损)/ "
            "valid_window / mechanical_checks / track(执行包六字段 · 0093;ISSUE-42 2026-08-19 起:executable "
            "四个不可推导字段[仓位/止损/track/source_decision_id]缺任一才降 advisory,valid_window/mechanical_checks "
            "缺省自动补默认 today/{} 并在 mechanical_checks.exec_defaults 留痕)。 真用:evening/morning 触发器对账(fired "
            "待处置红区)· 周度 armed 对账 · 撤防前查 id · 下注单标的 executable 武装核对(daily_council 自检)。"
        ),
    )
    def list_trigger_ledger_tool(
        status: str | None = None,
        code: OptCode = None,
        limit: int = 30,
        full_text: bool = False,
    ) -> list[dict[str, Any]]:
        from src.mcp_shared.output_budget import fit_rows

        # DEC-252:status='fired' / 'armed' 全量 54K / 70K 字符曾被宿主整条拦下(09-22 两槽 / 哨兵)
        return fit_rows(
            list_trigger_ledger_pg(status=status, code=code, limit=limit, full_text=full_text),
            hint="传 code 分票查,或 limit 更小;计数读 __TRUNCATED__ 行的 total_matching",
        )

    @server.tool(
        name="list_holding_theses",
        description=(
            "DEC-163 批 2 · 持仓论点状态机读取(holding_thesis 0095 · 裁决一次成庭)。"
            " 🧑 **DEC-236(2026-09-24)**:行带 `divergence`"
            "(人机分歧态 `{state: open|closed, opened_at, reason, user_decision_id, court_decision_id, release}` · null = 从未开过)与 "
            "`thesis_text` 末尾的「🧑用户论点(日期 · id8 · action)」段(人侧判断 / 成交的理由自动追加 · 滚动 3 条)—— 持仓法庭段 A"
            "「人机分歧」必答格读这两处:分歧 open 或有比上次庭裁更新的用户论点 ⇒ 必须复述 + 反证 + 终态三选一(接受改裁 / 部分接受改权重 / "
            "不接受则收口卖出预案并 `set_holding_divergence(open)`)。"
            " 持仓法庭(daily_council 段1) 每日必读:对每只 active 持仓读其论点(thesis_text)与"
            " kill 条件清单(kill_conditions JSONB 数组 [{condition, metric, threshold, note}])·"
            " **每日仅核对 kill 条件命中与否**:命中 → 出议案(reduce/sell 带 evidence_tag 闸门14)·"
            " 无信号 → 维持(默认输出行 · 不重评不重定价 · 裁决权在 daily_council)。"
            " status 过滤:'active'(默认 · 论点有效)/ 'killed'(kill 已命中)/ 'closed'(持仓已平)/"
            " 传 'all' 看全部。account_id 默认 'main'。"
            " 返回 list[dict]:account_id / code / name(stocks 真名)/ thesis_text /"
            " kill_conditions / status / source_decision_id(建立论点的下注单 UUID)/ created_at / updated_at。"
            " ⭐ **DEC-173 A6 · 条款状态位(08-04 组 ISSUE-E 治本)**:每条 kill 条款现带三字段 ——"
            " `kind`('persistent' 一直有效 / 'one_shot' 一次性:兑现纪律、减仓目标、转轨证伪时点)、"
            " `status`('pending' 待办 / 'satisfied' 已办完 / 'void' 前提消失)、`satisfied_by`(结案的 decision_id)。"
            " **本工具默认只返 `status='pending'` 的条款** —— 办完的不再进待办视图"
            "(XXXXXX 某股 kill②「站上 195 减仓」07-21 已在 211 执行完毕,却因无状态位被 08-04 当待办重报)。"
            " 行内 `kill_conditions_satisfied_n` / `kill_conditions_total_n` 告诉你藏了几条(藏而不报=另一种失明);"
            " `include_satisfied=true` 看全量(复盘/审计用)。"
            " ⚠️ **写一次性条款时必须显式带 `kind:'one_shot'`** —— 不带默认 persistent,那就还是会被反复念。"
            " 🔴 **ISSUE-0902D(2026-09-18)· 待办 one_shot 必带 `due_date`(ISO 日期 · 写口拒收没日期的)**:到期未办的条款"
            "本工具在该条上并出 `overdue_days`(到期未办才有这个键;没到期不造 0),没日期的并出 `undated_one_shot: true`;"
            "行内 `kill_conditions_overdue_n` / `kill_conditions_undated_one_shot_n` 计数。"
            "这两类同时由 `query_pending_rulings` 的 `one_shot_overdue` / `one_shot_undated` 行(`LEDGER_CHECKS` · queue=True)"
            "端进持仓法庭必办队列 —— 办掉(`update_holding_kill_condition` → satisfied / void + note)或改期(`due_date` + reason)。"
            " 🔴 **比值条款(ISSUE-0823C2 · 2026-09-18)**:带 `metric_ref`(如 `close/weight_avg`)+ `direction` + 无量纲 `threshold`"
            " 的条款 = 「相对某个当日动态量」的 kill,阈值不随时间漂;20:14 预核以 `kill_ratio` 行按当日分母求值(分母缺 ⇒ no_data,"
            " 不是 clear),`kill_materialize` 不为它物化价格腿。没带 `metric_ref` 而原文里有筹码成本 / WAC / 均线的价格型条款 ="
            " 冻结价(会漂),以 `query_pending_rulings` 的 `kill_frozen_dynamic_ref` 行进必办队列,处置 = 改写成比值条款。"
            " 卖出成交回报(record_execution)会自动给「价格型 metric + 数值阈值 + 成交价已越过」的 one_shot 打勾;"
            " 非价格型(公告/仓位/质押/日期/方向权重)机器核不了,**留持仓法庭人裁**(别指望自动)。"
            " 🔧 **`code`(6 位 · 可选)只读这一只** —— 全部持仓一次返回时,长论点 + 条款会超出工具回执长度被截断"
            "(10-08 夜庭因此没法无损重写 XXXXXX 正文);要改写或核对一只的全文就带 `code`;只想补一句正文用"
            " upsert_holding_thesis 的 `thesis_append`。"
            " ⚠️ 持仓在 holdings 但无论点行 = 状态机缺口 → 用 record-decision 的 upsert_holding_thesis 补建"
            "(论点来自建仓那笔买入的决策行 —— DEC-338 起是执行官的买入五行,历史行是庭的下注单 thesis —— + kill 清单 · 不许 morning 现场新编论点)。"
        ),
    )
    def list_holding_theses_tool(
        account_id: str = "main",
        status: str = "active",
        include_satisfied: bool = False,
        code: OptCode = None,
    ) -> list[dict[str, Any]]:
        st = None if status.lower() in ("all", "*") else status
        acct = None if account_id.lower() in ("all", "*") else account_id
        return list_holding_theses_pg(
            account_id=acct, status=st, include_satisfied=include_satisfied, code=code
        )

    @server.tool(
        name="query_cash_ledger",
        description=(
            "DEC-158 E3⑤ · cash_ledger 现金流水读取(LLM 对账「这笔成交扣没扣钱」)。"
            " 行语义:delta 有符号(买 <0 / 卖·减仓 >0 · 忽略费用)· decision_id 非空 = 成交自动记账"
            "(DEC-157 幂等键)· decision_id NULL = 冲正/回补/true-up 行(reason 前缀:void:<id> /"
            " phantom_purge_reversal:<id> / true_up:旧→新)。"
            " 参数:account_id(默认 main)· days_back(默认 30)· limit(默认 100 clamp 500)。"
            " 真用:eod_log 对账 · void_execution 冲正后核对反向行 · weekly 现金流审计。"
        ),
    )
    def query_cash_ledger_tool(
        account_id: str = "main", days_back: int = 30, limit: int = 100
    ) -> list[dict[str, Any]]:
        from src.db.accounts import list_cash_ledger

        try:
            return list_cash_ledger(account_id, days_back=days_back, limit=limit)
        except Exception as e:  # noqa: BLE001 · L6 诚实抛 ToolError 不裸返 []
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="query_cash_ledger",
                root_cause=f"SELECT cash_ledger failed · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="query_event_inbox",
        description=(
            "DEC-172 · 盘中机械事件信箱读取(event_inbox 0108 · 22 小时盲区修复的读侧)。"
            " 写方 = event_sentinel 本地 job(盘中每 5 分钟 0-LLM · 持仓/预案票急动 + 财联社加急);"
            " **读方 = endgame_plan 14:00 强制消化(硬职责)+ daily_council 段0 读当日未消化行**。"
            " 参数:trade_date(YYYY-MM-DD · 省略=今日北京)· only_unconsumed(默认 True 只返未消化)"
            " · limit(默认 50 · clamp≤200)。"
            " 返回 {events, backlog}:events = 行列表,每行 event_id(消化时回传)/ trade_date / detected_at / event_type"
            "(position_move 持仓急动 / plan_move 预案票急动 / sector_spike 板块异动 / cls_urgent 快讯加急 / policy_urgent 政策急件)"
            " / code / name(stocks 真名 · 闸门12)/ sector / direction(up/down)/ payload(明细 JSON:"
            "价格·涨跌幅·标题·命中词)/ card_sent / consumed_by / consumed_at;"
            " backlog = {n 今天之前还没消化的条数, earliest 最早日期, by_type 按类型几条, expired_today 今天机器记过期几条, expire_td}"
            "(台账 #1332 · 积压看得见):超过 expire_td 个交易日没人消化的行由机器每天第一拍记终态 consumed_by='expired'"
            "(不删行 · payload.disposition 写明),不再出现在未消化面里。"
            " ⚠️ 读完必须调 record-decision 的 consume_event_inbox 标记消化,否则次日重复出现;"
            "跳过消化 = 22 小时盲区复发 = 失职。"
        ),
    )
    def query_event_inbox_tool(
        trade_date: str | None = None,
        only_unconsumed: bool = True,
        limit: int = 50,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from psycopg.rows import dict_row as _dict_row

        from src.core.time_utils import today_cn
        from src.fetch.event_sentinel import inbox_backlog

        events = query_event_inbox_pg(
            trade_date=trade_date, only_unconsumed=only_unconsumed, limit=limit
        )
        day = _date.fromisoformat(trade_date) if trade_date else today_cn()
        try:
            with psycopg.connect(_build_pg_conn_str(), row_factory=_dict_row) as conn:
                backlog: dict[str, Any] = inbox_backlog(conn, day)
        except psycopg.Error as e:
            backlog = {"n": None, "missing": "unknown", "note": f"积压读失败 · {type(e).__name__}"}
        return {"events": events, "backlog": json.loads(json.dumps(backlog, default=str))}

    @server.tool(
        name="query_playbook_outcomes",
        description=(
            "DEC-172 · 逐腿反事实台账读取(playbook_outcomes · **复盘官「未执行成本」唯一真源**)。 daily_council 段4 "
            "硬纪律:未执行的代价必须引用本表行,**禁止自算**。 参数:days_back(默认 7 · clamp≤180)· code(单票过滤)· limit(默认 60)· "
            "outcome 过滤 **6 值**(与 DB CHECK 一致 · 别记半套):**'not_executed' = 触发了但没落成交(15:25 eod_sweep "
            "自动入账)—— 「未执行成本」找的就是它,别拿 'expired' 当它用**;'executed' 已成交(晚录成交会把 not_executed 修正回 executed)"
            ";'expired' 条件到期未满足(压根没触发 · 不是没执行);'vetoed' 哨兵白名单否决;'disarmed' 人工/机械撤防;'unchecked' "
            "扳机根本没跑(**系统故障** · 与 expired 严格分开,否则把故障算成条件不成立会污染调参)。 返回 list[dict]:outcome_id / "
            "trigger_id / plan_id / code / name / leg(腿型)/ template_id / track(core/swing/t1)/ "
            "outcome / basis_price + basis_kind + basis_date(反事实基准价及其口径)/ t1_ret / t3_ret / "
            "t5_ret(基准之后 1/3/5 日收益率 · 🪦 W8(DEC-338):夜里不再挂买入执行腿,买入侧的行只剩历史行;advisory "
            "腿逐字写着「不预授权任何买卖」⇒ 它响了背后没有任何单子在等成交,那几个点**不是代价**· PLAN 7.2 · 2026-09-03)/ near_miss + "
            "min_gap_pct(差一点触发 · 踏空归因)/ source_decision_id / **breakout_verdict** / **armed_by** / **side** / **tier**。"
            " ⭐ **breakout_verdict**(`#770` ④ · 2026-09-28)= 台账 `trigger_ledger.mechanical_checks.breakout_quality.verdict`:"
            "'qualified' / 'unqualified'(不合格 ⇒ 武装时 executable 已降 advisory)/ 'unknown'(判不出资格 · 不降级)/ null(非 above 买腿 · "
            "无台账行的 plan 腿 · 判据上线[2026-09-03]前武装的腿 —— 没判过,不是判为合格)· DEC-212 §1.4 / PLAN 3.9;"
            "周会「突破资格三桶」拿它对着本行 t1 / t5 念"
            "(只念不裁 · 先按 side 与 tier 分号再分桶);**armed_by** = 台账武装身份(谁挂的这条腿 · 无台账行 ⇒ null)。"
            " 🔴 **side(DEC-213 §1.1 · 2026-09-03)· 读 tN 之前先看它**:'buy' / 'sell' / null。"
            "t1/t3/t5 存的一律是**价格涨跌幅**,不是「对我们有利的幅度」——买入腿 +5% 是买对了,**卖出腿 +5% 是卖早了**。"
            "混在一起取平均会让两向互相抵消(lane-L2 F-05 实证:反事实台账给信息腿记「卖出滑点」)⇒ 任何按 tN 聚合的读法**必须先按 side "
            "分号**(卖出腿取反号或单独分桶),不许一把平均。 ⚠️ 返回的 `side` 已是 `COALESCE(本表 side, trigger_ledger.arm_side)`"
            "(DEC-239 G6 读口回填 · 本表 side 列只在 0213 之后的新行有值);**无台账行的 plan 腿仍可能为 null** —— "
            "按 side 分号时 null 单列,**别按 `side='buy'` 过滤掉它们**(漏掉与「没有这类行」长得一模一样)。"
            " `tier` = 台账 executable / advisory(无台账行 ⇒ null)。"
            " DEC-283 三段账行(盘中指令照做 / 实际成交 · 原「夜里清单照做」一段随夜里买单退场)不在本工具,读 `query_three_section_ledger`。"
        ),
    )
    def query_playbook_outcomes_tool(
        days_back: int = 7,
        code: OptCode = None,
        outcome: str | None = None,
        limit: int = 60,
    ) -> list[dict[str, Any]]:
        return query_playbook_outcomes_pg(
            days_back=days_back, code=code, outcome=outcome, limit=limit
        )

    @server.tool(
        name="list_trade_plans",
        description=(
            "DEC-173 · 预案只读查询(trade_plans)· **哨兵 / 作战台执行官拿完整 plan_id 的唯一通道**(哨兵白名单否决 · 锚价平移 · 作战台 tighten "
            "都要填完整 UUID,而产物只记 8 位前缀、台账只回 trigger_id ⇒ 只能从本工具取)。**竞价腿与尾盘腿住在 legs 里,list_trigger_ledger 看不到,只能用本工具。** "
            "DEC-338 起预案只剩卖出侧(买入侧新行拒收 · born / provisional 起始态拒收);历史上的 born 买入单要看请不带 `trade_date` 查。 "
            "参数:trade_date(YYYY-MM-DD · **查 born 时别传**)· status(born/armed/triggered/**partial**/executed/expired"
            "/vetoed · 🔴 **partial = 分批单成交了一份、余腿还在等**(买单的下一份 / 卖单护余仓的止损与时间腿 · 2026-10-09 矩阵 G13)"
            "—— 它是**活单**,别当已执行处理;它被否决 / 到期 / 处置时收为 executed,已成交那份是结局) · code · side(buy/add/sell/trim…)· "
            "limit(默认 50 · clamp≤200) · "
            "**pipeline**(`main` 主线 / `intraday_t` 做T 历史单 —— 做T 线已随 DEC-218 D9 退役,新单只有 main;`origin` "
            "五值(opportunity_court/position_court/user_adhoc/endgame_plan/sentinel_fallback)与 "
            "pipeline 正交,不能互相替代)。 返回 list[dict]:**plan_id(完整 UUID)** / trade_date / account_id / "
            "code / name(stocks 真名 · 闸门12)/ side / origin / **pipeline** / source_decision_id / "
            "track / target_position_pct / status / veto_rule / expiry / **days_to_expiry** / "
            "**falsifier**(DEC-235 · 下单夜庭写死的唯一证伪条件 {kind, text, …} · 买入侧 theme_ignition 庭单必有)/ "
            "**falsifier_check**(存活核最近一次求值 {verdict: hit|clear|no_data|not_yet, detail, data_date, checked_at} · "
            "🔴 次晚庭对带证伪的在途单只答「命中否」= 读这一格,不重裁)/ **court_ruling_at** / "
            "legs_summary / legs_n。 legs_summary 每腿含:leg(腿型 auction/sweet/pullback_entry/conditional_"
            "exit/close…) · **checks(机械触发条件一行串**,如 `auction_price<=112.5 & auction_price>=105`) · "
            "position_split_pct(该腿分仓%)· valid_window · stop_price · price_band · trigger_id(已落台账的腿)· "
            "note(截 120 字)。 ⚠️ legs 全文走 review_trade_plan(有界输出 DEC-168 · 本工具只回摘要防上下文膨胀)。"
        ),
    )
    def list_trade_plans_tool(
        trade_date: str | None = None,
        status: str | None = None,
        code: OptCode = None,
        side: str | None = None,
        limit: int = 50,
        pipeline: str | None = None,
    ) -> list[dict[str, Any]]:
        return list_trade_plans_pg(
            trade_date=trade_date,
            status=status,
            code=code,
            side=side,
            limit=limit,
            pipeline=pipeline,
        )

    @server.tool(
        name="query_falsifier_scorecard",
        description=(
            "DEC-235 · **下单夜证伪条件记分卡**(周会 §2 唯一读口 · 2026-09-24用户拍板 a+c)。买入侧近 `days` 天预案:"
            "`with_falsifier_n`(带证伪的单)/ `hit_n` + `hit_rate_pct`(存活核判命中被撤 · `veto_rule` 前缀 "
            "`survival_falsifier`)· 🔴 **分母 = `evaluated_n`(真求值:最近一次判词 hit / clear 或已证伪撤单)**;"
            "`not_yet`(执行日尚无收盘)/ `no_data`(表没写)/ 从没轮到求值的单进 `unevaluated_n`,分项在 `unevaluated_by_reason`"
            "(`#877` ① · 此前 not_yet 也进分母,命中率被稀释)/ **`court_recut_n`**(带证伪却被庭在到期前以人裁章收口且证伪未命中 = 庭改尺撤单 · 系统切换收口与建单同一夜开盘前的写口并线收口不计 · "
            "**目标 0** · 非 0 按行内 `court_recut=true` 逐张点名 plan_id + court_ruling_at)/ **`required_missing_n`**(该带而没带的 theme_ignition 庭单 · 写口拒收后应恒 0 · 非 0 = "
            "写口被绕过)/ `by_kind` / `rows`(逐张:kind · text · status · veto_rule · last_check · **`evaluated`(进没进分母)· "
            "`court_recut`(算不算庭改尺)** · expiry · court_ruling_at)。"
            "🔴 三个读数各念各的**不合并**:命中率校准的是庭写证伪的质量(次晚就命中 = 条件写得太近或下单夜已可算),"
            "不是撤单的勇气;`with_falsifier_n < 10` 只报趋势。数字 echo 返回值,不自算。参数 days(默认 28 · clamp≤180)。"
        ),
    )
    def query_falsifier_scorecard_tool(days: int = 28) -> dict[str, Any]:
        from src.db.plan_falsifier import falsifier_scorecard

        try:
            conn = psycopg.connect(_build_pg_conn_str())
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            return falsifier_scorecard(conn, days=days)
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="query_falsifier_scorecard",
                root_cause=f"SELECT trade_plans failed: {e}",
            ) from e
        finally:
            conn.close()

    # ⚠️ 批5(2026-08-10)· 周会的**批量确认面** —— 与 daily_council 段1 的必办队列刻意分开:
    # 段1 只看 `confirmed` 且已到期的(`query_pending_rulings` 第八种);
    # 这里看 `detected` 原始堆(首灌 39 条 + 机器扫)。**一次端 292 条上桌 = 第一天就被忽略**。
    @server.tool(
        name="query_pending_work",
        description=(
            "悬空承诺总账(批5 · `pending_work` 表)· **weekly_review 批量确认面**。 这些是「设计权威在某个日期/条件下答应要做、而没有任何机制去捞」"
            "的事 ——活体标本:CAL-03 条文自写「4-6 周复评」,第 7 周才被人肉撞见,而那条过期前提一直在压制 core/北极星最需要的 t20 证据。"
            "🔴 **`categories` 默认 `['defect']`(2026-08-29用户拍板 · migration 0181)** —— 这不是省事,是治病。"
            "此前一张表把**五种性质完全不同**的东西混装,于是「45 条未清」这个数**永远清不完**,而其中只有约四分之一是真欠账:"
            "　· `defect` **系统当前行为是错的** ⇒ ✅ **必须清零**,带着它下单是错的"
            "　· `calendar` 靠一个日期或阈值结束 ⇒ 🔴 **不能清零**(清零 = 删掉到期提醒本身 · `due_items` 只取 confirmed)。⚠️ "
            "**例外**:该条目若**另有专职提醒 job**(窗口期日频 dispatcher + 幂等 + 自愈 · 跑本地 scheduler 不随夜链停摆)"
            ",台账条目就是弱化重复,销掉更干净 —— 2026-08-31 `#38`/`#39` 正是这么销的。**先查有没有别的承接方,没有才叫不能清零。**"
            "　· `research`用户明确委托的一次检验 · 或等一个外部事实 ⇒ ⚠️ **永远清不完**,要求它清零 = 永远不能下单"
            "(🔴 不登记「攒样本 / 到期裁定」类 · DEC-226)"
            "　· `conclusion` 已经结束了只是没销 ⇒ 搬进地图留指针后销"
            "　· `project` 靠一次专项工时结束 ⇒ 消 = **做掉**,不是删掉"
            " ⇒ 默认只看 `defect` 时,「台账清零」= 「缺陷清零」= **一个能达成且有意义的目标**。要看全部传 "
            "`categories=['defect','calendar','research','conclusion','project']`;"
            "**尚未定类的条目在任何过滤下都会返回** —— 否则新欠账可以靠「没定类」永久隐身。 statuses 默认 ['detected','confirmed'] · "
            "kinds ∈ {date,condition,manual,none} · limit 默认 200。 返 list[dict]:id / item / "
            "source_doc / source_section / trigger_kind / trigger_value / due_date / owner / status "
            "/ **category**(**detected 排最前 = 待你批量确认的**)。 🔴 周会动作:逐条判「这条还欠不欠」→ 欠 = "
            "`manage_pending_work(id,'confirmed', category='<五类之一>')`(**date 型必须同时给 "
            "due_date**,否则到期提醒永远不会响;**confirmed 必须有 category**,DB 侧 `ck_pw_confirmed_needs_category` "
            "压着);已办 = `'resolved'`;判定不必办 = `'dropped'` **并写清理由**。 ⚠️ 机器扫出来的条目**不带 due_date 也不带 "
            "category**(正则抓日期曾 6 错 5:历史参照日被当成到期日)—— 定日期与定类都是**你的活**,分类那一刻是唯一有上下文的时候。"
        ),
    )
    def query_pending_work_tool(
        statuses: list[str] | None = None,
        kinds: list[str] | None = None,
        categories: list[str] | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        from src.db.pending_work import review_items

        conn = psycopg.connect(_build_pg_conn_str())
        try:
            rows = review_items(
                conn,
                kinds=kinds,
                statuses=statuses or ["detected", "confirmed"],
                # 🔴 默认视图 = 只看 defect(见 description)。要全量必须**显式**传五类 ——
                #    默认给全量就等于什么都没治:那个数还是 45,人看到的还是「永远清不完」。
                categories=categories or ["defect"],
                limit=limit,
            )
        finally:
            conn.close()
        for r in rows:
            if r.get("due_date") is not None:
                r["due_date"] = r["due_date"].isoformat()
        return rows

    @server.tool(
        name="query_t1_qualifier",
        description=(
            "DEC-199 · **当日点火资格单只读查询**(t1_qualifier_daily · 盘中每 5min 由事件"
            "哨兵机械物化 + 15:35 终版)。🔴 DEC-218 D2/D5:t1 轨已退役,本表是**当日点火资格单** —— "
            "它是读数:执行官买入前可查这只票今天的点火资格与类别(DEC-338 起执行官买入不过这张资格单 · 距点火进五行的 `distance`);"
            "裁决庭经证据包「方向内点火榜」读同源事实(D6)。"
            " 参数:trade_date(默认今日 · ISO)· only_qualified(默认 true;false = 连观察名单"
            "[theme_news 未共振/负面未过]一起返)· limit(默认 80 · clamp≤300)· "
            "**ignition_kind(可选 · 五值之一 · 只回该类,分母行仍数全部)**。"
            " 🔴 行按 kind 固定序(ladder → catalyst_direct → mainline_member_surge → limit_wave → theme_news)"
            "再截 limit,前两类就能占满默认 80(09-24 实证 12+66=78 ⇒ 第五类 45 行只露 2 行)"
            " ⇒ **要看第五类必传 `ignition_kind='mainline_member_surge'`**,不要靠加大 limit。"
            " 返回 list[dict]:code / name / ignition_kind(ladder 高标晋级 / limit_wave 涨停潮"
            "成员 / catalyst_direct 财联社 high-tier 有码催化 / theme_news 题材反查成员 / **mainline_member_surge 昨日主线页簇内未涨停强候选 · 今日仍在 MA20 上且未涨停 · DEC-237 ② 两槽 §4 唯一有价位面的候选支**)/ boards /"
            " first_limit_time(4.3c② 上午封板优先的判读输入)/ seal_ratio(采集缺位恒 null ·"
            "如实)/ theme_key / catalyst_keywords / gene_date / phase_rt(盘中相位三档粗估"
            " hot/normal/ice · **不是五相**,rt 槽无炸板率与昨停溢价 · null=今日粗估未产)/"
            " negative_pass / qualified。"
            " ⚠️ **资格 ≠ 推荐**:qualified 只说明「今日点火 + 负面清单干净 + 基因可查」;"
            "谁值得买是判断(基因事实 + 六条判读要点),归庭/endgame,不归本表。"
            " ⚠️ theme_news 行 qualified 需当日资金共振(自身在涨停池或题材涨停成员≥2)——"
            "negative_pass=true 而 qualified=false 的 theme_news = 未共振观察名单。"
            " 🔴 **返回的第 0 行是「分母行」(`_row_kind='counts'`),不是一只票**"
            "(2026-09-08 `pending_work #422` 补):它带 `by_ignition_kind_all`(当日全部行)与"
            " `by_ignition_kind_qualified`(过闸的),外加 `n_after_filter` / `limit_applied`。"
            " 🔴 **`group_by='theme_key'`(DEC-252 · 2026-09-27)**:不返逐票行,返「题材频次表」—— 每个 theme_key 一行"
            " `{theme_key, n, n_qualified, by_kind, sample_codes≤5}`(按 n 倒序 · 受 only_qualified / ignition_kind 过滤 · limit 截题材数),"
            "第 0 行仍是分母行。**做「近 N 日点火题材聚类」逐日调它**,不要拉 300 行再自己数(ICR 09-27 七日原始行全部超返回上限 ⇒ 只能落盘手数约数)。"
            " ⚠️ **某类在 all 里有几千行而在 qualified 里是 0,意思是「都没过闸」,不是「今天没有」** ——"
            "两者在旧返回上长得完全一样,2026-09-05 那轮审计正是据此把「theme_news 五日 0 命中 ·"
            " theme_key 全 null」登记成缺陷,而现查那三天各有 3,900+ 行且 theme_key 全有值。"
        ),
    )
    def query_t1_qualifier_tool(
        trade_date: str | None = None,
        only_qualified: bool = True,
        limit: int = 80,
        ignition_kind: str | None = None,
        group_by: str | None = None,
    ) -> list[dict[str, Any]]:
        import datetime as _dtmod

        from src.core.time_utils import today_cn
        from src.db.t1_fast_lane import IGNITION_KINDS, read_today_qualifier_rows

        td = _dtmod.date.fromisoformat(trade_date) if trade_date else today_cn()
        clamped = max(1, min(int(limit), 300))
        kind_filter = (ignition_kind or "").strip() or None
        if group_by not in (None, "", "theme_key"):
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="query_t1_qualifier",
                root_cause=f"group_by 只支持 'theme_key' · got {group_by!r}",
            )
        if kind_filter is not None and kind_filter not in IGNITION_KINDS:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="query_t1_qualifier",
                root_cause=f"ignition_kind 未知:{kind_filter!r} · 合法值 {list(IGNITION_KINDS)}",
            )
        try:
            conn = psycopg.connect(_build_pg_conn_str())
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            rows = read_today_qualifier_rows(conn, td)
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="query_t1_qualifier",
                root_cause=f"SELECT t1_qualifier_daily failed: {e}",
            ) from e
        finally:
            conn.close()
        from collections import Counter as _Counter

        _kinds_all = _Counter(str(r.get("ignition_kind") or "?") for r in rows)
        _kinds_q = _Counter(str(r.get("ignition_kind") or "?") for r in rows if r.get("qualified"))
        if only_qualified:
            rows = [r for r in rows if r.get("qualified")]
        if kind_filter is not None:
            rows = [r for r in rows if str(r.get("ignition_kind") or "") == kind_filter]
        _total_after_filter = len(rows)
        out: list[dict[str, Any]] = []
        if group_by == "theme_key":
            _grp: dict[str, dict[str, Any]] = {}
            for r in rows:
                tk = str(r.get("theme_key") or "∅")
                g = _grp.setdefault(
                    tk,
                    {
                        "theme_key": tk,
                        "n": 0,
                        "n_qualified": 0,
                        "by_kind": _Counter(),
                        "sample_codes": [],
                    },
                )
                g["n"] += 1
                g["n_qualified"] += 1 if r.get("qualified") else 0
                g["by_kind"][str(r.get("ignition_kind") or "?")] += 1
                if len(g["sample_codes"]) < 5:
                    g["sample_codes"].append(r.get("code"))
            ranked = sorted(_grp.values(), key=lambda g: (-g["n"], g["theme_key"]))[:clamped]
            for g in ranked:
                g["by_kind"] = dict(g["by_kind"])
            out = ranked
            rows = []
        for r in rows[:clamped]:
            for k in ("trade_date", "gene_date"):
                if r.get(k) is not None:
                    r[k] = r[k].isoformat()
            if r.get("seal_ratio") is not None:
                r["seal_ratio"] = float(r["seal_ratio"])
            out.append(r)
        # 分母行(第 0 行 · 不是一只票)——「返回 N 行」这个数**永远不许被当成当日命中数**
        out.insert(
            0,
            {
                "_row_kind": "counts",
                "trade_date": td.isoformat(),
                "only_qualified": bool(only_qualified),
                "ignition_kind_filter": kind_filter,
                "limit_applied": clamped,
                "n_returned_rows": len(out),
                "n_after_filter": _total_after_filter,
                "by_ignition_kind_all": dict(_kinds_all),
                "by_ignition_kind_qualified": dict(_kinds_q),
                "note": (
                    "🔴 本行是**分母**不是票。`by_ignition_kind_all` = 当日全部资格单行(未过滤),"
                    "`by_ignition_kind_qualified` = 过了 qualified 的。某类在 all 里有数而在 "
                    "qualified 里是 0 ⇒ **那不是「今天没有」,是「都没过闸」**"
                    "(theme_news 的闸 = 当日资金共振)· 要看它们传 only_qualified=false。"
                    f"截断:n_after_filter {_total_after_filter} > limit {clamped} 时本次只回了前 "
                    f"{len(out)} 行,**别把截断当样本少**。"
                ),
            },
        )
        return out

    @server.tool(
        name="query_pending_rulings",
        description=(
            "DEC-173 · **悬空卖出裁决扫描**(判了要卖 · 但没有任何载体承接 · 也没人销账)。 直接服务 CLAUDE.md 真不动清单里的「**决议必达终态**」"
            "(DEC-171 契约级疫苗)——把「有裁决 ∧ 无 trade_plan ∧ 无卖出侧 trigger 腿」这个组合变成可查询对象。 **作战台两场与 overnight_sentinel "
            "开场必调**:逐条与今日实况比对 ——前提仍成立 → 提示执行窗;前提被当日行情推翻 → 提请当晚销账。 "
            "参数:days_back(默认 3 · clamp≤30)· limit(默认 60 · clamp≤200)。 返回 list[dict]:decision_id / "
            "created_at / code / name / action_type / task_id / target_position_pct / "
            "position_before / quantity_shares / position_size / holding_horizon / still_held(是否仍在持仓)"
            "/ carrier_n(恒 0 · 有载体的不返回)/ why_pending。 ⭐ **本工具还返回悬空「预案」行**(DEC-173 批4):每行带 "
            "`pending_kind` 区分 ——`missing_carrier`(上面那类 · **卖出侧** · 带 decision_id ⇒ 🔴 **处置三选一**:① "
            "补载体(`record_trade_plan` / `manage_trigger` 武装腿,advisory 观察腿亦可;**持仓分歧态 open 时卖出侧预案被 DEC-236 "
            "闸拒收 ⇒ 当夜作战计划该仓 `holdings_scripts[].sell_plan` 非空即算载体**,本面自动销 · `#897`)② 已在券商端成交/清仓 ⇒ 本面自动销 ③ "
            "**判定「这条指令不要了」⇒ `record_decision(parent_decision_id=<该裁决 id>, action_type='reject')` "
            "显式撤回**(`#483` · 不撤回就只能靠 `days_back` 熬出窗口 = 靠遗忘不是靠销账,违 DEC-171「决议必达终态」)。⚠️ 不带 "
            "`parent_decision_id` 的 `reject` 是「这个候选我不做」,**不销任何裁决**)/ 🔴 "
            "**`missing_carrier_buy`**(DEC-211 §1.1 · 买入侧同形:`conditional_buy` 裁了却**无买入预案 ∧ 无买侧腿(含 "
            "advisory 观察腿)∧ 之后无买入成交** —— 闸门 15 自 2026-09-02 起不再逼庭直挂触发器[载体唯一],这一态只剩本项能看见;处置三选一见行内 "
            "why_pending)/ 🪦 **`stuck_born`**(历史类:买入单跨日仍未放行且未到期 —— DEC-338 起夜里不再出买入预案,这一类不再新增;"
            "旧行 `court_dispose` 收口)/ 🔴 **`plan_review`**(DEC-211 "
            "§1.3:0-LLM 存活核只撤三类硬事实,资金轮出 / 论点证伪这种要判断的进庭必办 · 走 `event_inbox(event_type='plan_review')` "
            "· 处置后必 `consume_event_inbox` 销账,否则明天照报)/ `stuck_triggered`(扳机响过 ≥1 交易日未成交且 expiry 未到 · "
            "机械层不碰、同标同向唯一又挡新单 = 数据层死局)/`premise_gone`(**卖出侧**预案挂在已无持仓的票上 · 客观不可执行,且会让该 "
            "code一直赖在机械事件哨兵监控集里)/ `dead_leg`(腿的机械条件写了不在扳机枚举里的 metric 名 ⇒ 每次核对返 data_missing ⇒ "
            "**该腿永远不会触发**,而台账上看着「有保护」;行带 leg / details[真名建议],按真名重挂即可)/ **`ledger_health`**(批0 · "
            "19:15 账本体检里 `queue=True` 的那几项 —— 此前只在 job 里数出来、无任何读方;行带 check_key 与 why_pending —— 🔴 "
            "**哪几项进队列、每项的判据与处置指引,以 `src/db/pending_rulings.LEDGER_CHECKS`(`queue=True`)"
            "为单一真相**:每行返回时都自带该项 `desc + why` 全文,故本 description **不再抄一份清单**(铁律 40.3 #4:枚举与项数别硬写进 MCP "
            "description —— 08-19 加 `orphan_leg`、08-28 加 `dead_leg_live_plan`、08-31 加 "
            "`court_rearm_unfilled`、09-02 加 `dup_carrier_same_source`,四次里三次漏改此处,而这是裁决庭每次调本工具都会读的那一处)。"
            "⚠️ 体检另有几项(`queue=False`)是 0115 前存量的历史欠账,**刻意不进本队列**,走周会批量结清)/ "
            "**`execution_unlinked`**(批2 · **成交了但没连回任何一张预案** ⇒ 那张预案永远到不了 executed、会一路被报成 "
            "stuck_triggered,而真相是它已经成交了;行带 candidate_plan_ids ——**候选 >1 张时系统一张都不标**[盲标 = "
            "用一笔成交声称多张预案都执行了],认领真正对应的那张走 court_dispose;直接成交期成交由机器按指令记,手工更正走 `record_execution` 时带上指令行的决策号即可连上)/**`hm_divergence`**(批2 · 同一只票同一天**系统建议的方向与你的实际操作相反**;行带 "
            "sys_action / human_action / verdict[t20 机械判定谁对]。⚠️ **不是要你解释**[决策权永远在人 · "
            "哲学1],也**不进胜率分母**[winrate_strata 硬过滤不动]——它回答的是「系统的哪一类建议会被推翻、推翻得对不对」,那是校准里缺的一块)/ "
            "**`superseded_pending_court`**(DEC-199 · **同账户同标同向多条活预案跨日并存**[账户维必判:sleeve 隔离下 main 与 "
            "intraday_catalyst 同票同向是合法并存,不报] ——老单未达终态而庭又出了新单,两套机械载体各响各的;15:25 清扫已给老单活腿打机械标记[只标不动],本行 "
            "= 读侧真查端上必办;行带 newer_plan/account_id,**本轮必对老单 court_dispose(ruling='superseded by "
            "<新单id>')**,若新单才是错的则反向处置并写明)/ **`holding_bet_ineligible`**(2026-08-16 立 · v6-C 换判据:**持仓票 "
            "hard 红旗命中**[redflag_daily severity='hard'∧state='flag' · 只 flag 不含 no_data —— "
            "持仓票缺数≠踩雷,600276 反证标杆]· 行带 hard_flags/flag_as_of · 🔴 "
            "**不是卖出信号**,处置=显式终态三选一:持有[逐旗回应]/减[附证据]/清)/ **`guard_breached_no_leg`**(v6-C 0826B · "
            "**保护位击穿后无腿在位** —— hard ratchet击穿不重挂是设计,但「无保护」必须被裁一次而不是静默态[XXXXXX 六交易日裸奔实证]·行带 "
            "guard_ratchet_floor/guard_last_fired_at · 处置=重挂新位/减仓/显式认定不需保护)。预案行字段:plan_id / code / "
            "name / side / status / stuck_days / triggered_at / expiry / still_held。 ⚠️ "
            "**买入侧预案挂在无持仓票上是正常的**(那是候选票的进场腿),本工具不报它 ——把「清仓就除名」一刀切会砍掉买入侧监控 = 直接漏机会。 "
            "处置口:`review_trade_plan(action='court_dispose', plan_id=…, ruling='≥10 字理由')`(人裁章与机械 "
            "status 正交并存 · 同 trigger_ledger.court_ruling 形制)。 ⚠️ 空集 = 本窗口内无悬空裁决(好事);"
            "**非空即当日必须处置**,拖过一个交易日就是 08-03 那两张 reduce_50 四天零终态、和 08-07 某股「判了减仓却反向买进 N 万股」的复发。"
        ),
    )
    def query_pending_rulings_tool(
        days_back: int = 3,
        limit: int = 60,
    ) -> list[dict[str, Any]]:
        return query_pending_rulings_pg(days_back=days_back, limit=limit)

    @server.tool(
        name="query_divergence_scorecard",
        description=(
            "**人机分歧记分卡三档**(周会 §2.9 唯一读口 · PLAN 7.9 · 2026-09-03 新增)。 返回 "
            "dict:`registered_n/_codes/_tally`(同日反向)· `candidate_n/_codes/_tally`(±3 交易日窗反向)· "
            "**`magnitude_n/_codes/_tally`(同向但目标权重差 ≥10pp 或时点不同)** + `magnitude_conclusive` / "
            "`magnitude_note` / `by_code` / `note`。 🔴 **三档并印,禁合并成一个数** —— 同日档与 ±3 日档的结论历史上是相反的(±3 "
            "日窗天然一对多、且把非对应的操作也配上了);合并会得到一个两边都不成立的数。 🔴 **magnitude 档的尺是「距峰回吐率」不是 "
            "alpha**:该档双方**方向一致**,alpha 符号对两边一样,答不出谁对。加这一档的来历 = 某股 XXXXXX(系统 `hold`×24 + "
            "`reduce_50`×3、用户全清 —— `reduce_50` 与 `clear` 同在卖出侧词表里,跨方向判据**永不命中**,那一轮最贵的分歧在表里根本不存在,"
            "而它事后回吐 18pp)。 ⚠️ 量不出(`exit_quality_daily` 无行)记 **`unmeasurable`**,**不记 0 也不记 "
            "`system_right`** —— 量不出与「没有分歧」是两件事,把量不出记成 0 会让这档指标恒绿。 ⚠️ "
            "`magnitude_conclusive=false`(n<20)⇒ **照印但只报趋势不下结论**(与周会表⑥ 同口径:giveback 基线 n=20 · "
            "MDE≈5.6pp)。 ⚠️ **本记分卡不进胜率分母**(`winrate_strata` 只喂 `scheduled_task`,那道硬过滤不动)· 决策权永远在人(哲学 "
            "1):它回答的是「系统的建议在什么情况下会被推翻、推翻得对不对」,不是「为什么你没照做」。"
        ),
    )
    def query_divergence_scorecard_tool(
        days: int = 90,
        window_days: int = 3,
    ) -> dict[str, Any]:
        from src.db.human_machine_divergence import divergence_scorecard

        try:
            conn = psycopg.connect(_build_pg_conn_str())
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            return divergence_scorecard(
                conn,
                days=max(7, min(int(days), 400)),
                window_days=max(0, min(int(window_days), 10)),
            )
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="query_divergence_scorecard",
                root_cause=f"divergence_scorecard failed: {e}",
            ) from e
        finally:
            conn.close()

    @server.tool(
        name="query_scout_ledger",
        description=(
            "**R6 新主线侦察台账读口**(`mainline_scout_ledger` · DEC-201 跨档棘轮的读侧)。 每个 `concept_key` "
            "返最新一行:`concept_key` / `eval_date` / `source_task` / **`streak_evals`(同一概念连续被评估了几档)** / "
            "`verdict`(promote/exclude/watch)/ `verdict_reason` / `metrics`。 ⭐ **DEC-201 "
            "棘轮规则**:同一概念**连续第 2 档仍不升格**时,本档的排除/观察理由**必须比上一档更强**(防「缺纵深」这类话被逐字复制粘贴)。 ⇒ 写 "
            "`record_scout_eval` 之前**先调本工具看它上一档说了什么**;`streak_evals ≥ 2 且 verdict != 'promote'` "
            "的概念,写入侧会要求更强理由。 参数:`active_only_days`(默认 45 · 只看近 N 日有评估的)· `limit`(默认 100)·"
            " 🔴 **`compact`(默认 True · 2026-09-16 `#641`)**:全量档 45 日曾返 52K 字符超工具上限(理由均 900 字 + metrics),"
            "compact 只截 `verdict_reason` 前 200 字(`verdict_reason_truncated` 标记)并把 `metrics` 换成 `metrics_keys`,**另原样露出 `forced_disposition`(bool · 周会判「连续 2 周在榜」而 streak 仍为 1 的行 · 与 streak ≥2 同等强制处置 · `#837`)** ——"
            " **判互斥(DEC-227 新簇立项位必答)读这一档就够**;要逐字看某概念上一档理由(写棘轮更强理由前)传"
            " `concept_prefix='<concept_key>'` + `compact=False`(单概念全文不超限)。"
            " `concept_prefix`(concept_key 前缀过滤)· `verdict`(只看最新档为 promote / exclude / watch 的概念)。"
            " 🔴 `code`(#1139 ① · 2026-11-11):按**概念代码**反查 —— 最新档主码 `concept_code` 或伞键覆盖面 `covered_codes` 含它的键都返"
            "(行带 `code_match` = primary / covered)⇒ 新开键写 watch 之前先用代码查一遍,同族概念被伞键排除过的不许绕开。"
            " ⚠️ 幂等键已含 `source_task`(`#609`):同一天两个任务各一档,本工具每概念仍只返**最新一档**(同日按写入序)。"
        ),
    )
    def query_scout_ledger_tool(
        active_only_days: int = 45,
        limit: int = 100,
        compact: bool = True,
        concept_prefix: str | None = None,
        verdict: str | None = None,
        code: OptCode = None,
    ) -> list[dict[str, Any]]:
        from src.db.mainline_scout import VERDICTS, read_scout_state

        if verdict is not None and verdict not in VERDICTS:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_scout_ledger_input",
                root_cause=f"verdict 必须 ∈ {VERDICTS} 或省略 · 收到 {verdict!r}",
            )
        days = max(1, min(int(active_only_days), 365))
        lim = max(1, min(int(limit), 300))
        try:
            conn = psycopg.connect(_build_pg_conn_str())
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            # ⚠️ cursor 级 row_factory(铁律 26 对偶条款):本 server 走 `psycopg.connect`
            #    = tuple row factory,而 `read_scout_state` 按 dict 读。
            with conn.cursor(row_factory=dict_row) as cur:
                rows = read_scout_state(
                    cur,
                    active_only_days=days,
                    limit=lim,
                    concept_prefix=concept_prefix,
                    verdict=verdict,
                    compact=compact,
                    code=code,
                )
        finally:
            conn.close()
        for r in rows:
            if r.get("eval_date") is not None:
                r["eval_date"] = r["eval_date"].isoformat()
            # 棘轮状态直接算给读者,别让每个消费方各推一遍(口径分裂的常见起点)
            r["needs_stronger_reason"] = bool(
                int(r.get("streak_evals") or 0) >= 2 and r.get("verdict") != "promote"
            )
        return rows

    @server.tool(
        name="query_exit_quality",
        description=(
            "**出场质量 × 真实赔率**(`exit_quality_daily` + `holding_cycles` 的唯一沙箱读口 ·"
            " DEC-213 §1.4 · 周会 §2 ⑥ 那张表就读它)。"
            " 参数:`days_back`(默认 365 · exit_quality_daily 按快照日 as_of、holding_cycles 按 opened_at 取窗)·"
            " `origin`(system / owner / mixed / unlinked · None=全部 · holding_cycles 按**现算** origin 过滤,"
            "0216 前 origin 列为空的周期照样捞得到)·"
            " `limit`(默认 200 · **只截展示行** ③ ④;读数 ① ② 恒按窗内全部周期算,与 limit 无关 · `#768`)。"
            " 🔴 **计数单位 = 周期,不是快照行**:`exit_quality_daily` 每交易日给每个周期落一行快照"
            "(已平仓周期回填期内每天重写)⇒ 本读口先按 (account_id, code, cycle_seq) 取窗内最新一行再算;"
            "返回里所有 `n` / `unmeasurable_n` / `open_n` 都是周期数(本读口已在 SQL 里按周期去重 ⇒ `input_rows_n` = `cycles_n`;"
            "去重前的原始快照行数印在 `rows_note` 与每行 `snapshot_n`)。"
            " 返回 dict 五块:"
            " ① **`exit_quality`** = `derive_exit_quality` 的读数 —— `overall`(全部可算已平仓周期)/"
            " **`new_cycles`**(计门那一群 · closed_on ≥ `new_cycle_since`)/ `by_origin`"
            "(system / owner / mixed / unlinked / unknown=origin 空)"
            " 各含 `n` / `new_cycle_n` / `capture_ratio_median` / `giveback_pct_median` / `post_exit_t5|t10|t20_median` /"
            " **`win_rate_direction_only_pct`** / `days_mfe_to_exit_median` / `spike_gap_pp_median` /"
            " `short_hold_n`,外带 `verdict`(`trend_only` / `comparable`)、`baseline`、`mde_pp`、"
            " `vs_baseline_pp`(新周期回吐中位 − 基线中位)、`unmeasurable_n`、`open_n`;"
            " ② **`realized_odds_by_origin`** = 按仓位来源分桶的真实赔率"
            "(`trusted_n` / `excluded_n` / `win_rate` / `win_avg_pct` / `loss_avg_pct` / `conclusive`);"
            " ③ ④ 两张表的展示行(每周期一行 · `snapshot_n` = 该周期窗内快照数 · 要自己复核时用)。"
            " ⑤ 🔴 **`sell_batches`**(`#838` ① · 2026-10-07)= **按批次出场尺**,与周期尺并排念、不混比:每笔卖出一行"
            "(不需要股数 · 卖价按卖出日 qfq_ratio 换前复权 · 峰 = 本周期开仓 → 卖出日 close 峰)· `summary` 给 `n` / "
            "`giveback_median|mean` / `post_exit_t5|t10|t20_median` 与 `_up_share`(卖后还涨的占比 =「卖早了」)· "
            "周期尺只在股数归零才关(残仓周期如 XXXXXX 卖掉约 98% 仍 open)时就念这一块;新尺无历史基线,只报读数。"
            " 🔴 **`win_rate_direction_only_pct` 永远不许单独念** —— 它只判方向:"
            "「到过 135 卖在 110」在它眼里是 win(某股 XXXXXX · 峰→卖回吐 18pp)。"
            "必须与 `capture_ratio` / `giveback_pct` **并列念**,返回里的 `direction_only_win_caveat` 是原话。"
            f" 🔴 **`verdict='trend_only'`(计门的新周期 < {EXIT_QUALITY_MIN_NEW_CYCLES})⇒ 只报趋势,"
            "不与基线比、不下「变好/变坏」的结论**(MDE 5.6pp · 铁律 42.1);"
            f"**新周期 = closed_on ≥ {EXIT_QUALITY_NEW_CYCLE_SINCE.isoformat()}**"
            "(用户2026-09-07 拍板 H · `pending_work #370`:历史已平仓周期不回补卖出流水,只求新周期可测)"
            "—— 老周期照常进 `overall` / `by_origin`,但不计门、不进 `vs_baseline_pp`(基线就是老周期算的)。"
            " ⚠️ **`post_exit_t5|t10|t20` 是卖出之后的价格走势 ⇒ 负数 = 卖对了**,别按 alpha 的符号习惯读。"
            " ⚠️ **`unmeasurable_n` 不是 0** —— 账本缺口周期的均价不可信,如实分开报,"
            "**不许把量不出当成 0 混进均值**(与 `query_divergence_scorecard` 的 `unmeasurable` 同口径)。"
            " ⚠️ `realized_odds` 的桶键**不做任何归并**:`mixed` 不许摊进 system/owner"
            "(它的意思正是「摊不开」),`unlinked` 不许当成 owner。"
        ),
    )
    def query_exit_quality_tool(
        days_back: int = 365,
        origin: str | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        return query_exit_quality_pg(days_back=days_back, origin=origin, limit=limit)

    @server.tool(
        name="query_frozen_baseline",
        description=(
            "**跨纪元 0-LLM 冻基线(尺子)**(`baseline_picks_daily` 唯一沙箱读口 · DEC-203 第 4 步④ ·"
            " 2026-09-25 job 审计 §4 补读方:建成至今零读方 · 周会 §2「跨纪元冻基线」那一行就读它)。"
            " 四条**永不改**的机械规则每交易日各选 rank 1~50(输入只有 daily_quotes 的价 + 成交额):"
            " `random_seeded`(零假设 · md5 确定性伪随机)/ `amount_top`(流动性)/ `gain_top`(动量)/ `loss_top`(反转);"
            " D 日收盘选、D+1 开盘入,t1/t5/t20 = 到第 N 个有行日收盘,alpha 对 000300。"
            " 参数:`days_back`(默认 28 · 选票日窗)· `rank_le`(默认 20 · 只算前 N 名)· `as_of`(ISO 日 · None=今天)。"
            " 返回 `by_rule`:每条规则 `picks_n` / `t1_n` / `t1_alpha_median` / `t5_n` / `t5_ret_median` /"
            " `t5_alpha_median` / `t5_alpha_win_pct` / t20 同名四列;`trend_only`(任一规则已满 t5 行 <10 ⇒ 只报趋势);"
            " `latest_pick_date` / `latest_t5_filled_date`(尺子有没有在长)。"
            " 🔴 **读法**:把同窗系统买入的 t5 / t20 alpha 中位(`query_winrate_strata` · `query_playbook_outcomes` 买腿)"
            "放在这四行旁边念 —— 跑不赢 `random_seeded` = 系统选票在做负功;最接近哪一条 = 系统当前偏流动性 / 动量 / 反转。"
            " 🔴 **它不下注、不进闸、不喂判断;规则 v1 永不改**(要改就加 v2 两版并行)—— 跑输它的正确反应是改系统,不是改尺子。"
            " ⚠️ 未满窗的行 NULL 不入中位与胜率(`t5_n` / `t20_n` 是各自分母);`days_back` 小于 20 个交易日时 t20 全空是正常。"
        ),
    )
    def query_frozen_baseline_tool(
        days_back: int = 28,
        rank_le: int = 20,
        as_of: str | None = None,
    ) -> dict[str, Any]:
        return query_frozen_baseline_pg(days_back=days_back, rank_le=rank_le, as_of=as_of)

    @server.tool(
        name="query_member_ledger",
        description=(
            "**主线成员账**(`mainline_member_ledger` 唯一沙箱读口 · 2026-10-07 周会 `#831` 补 · 0-LLM `payoff_ledger` 16:05 写)。"
            " 每交易日给 active 方向的全部 key_stocks 建一行(研究层**已看见**的票 · 标 `is_bet` / `is_holding`),"
            "事后回填 t1 / t5 / t20 的 ret 与 alpha(百分数)—— **未下注票的结果从此有账**。"
            " 🔴 **alpha 口径 = 市值匹配超额**(`tN_alpha_sm` · 按行日总市值分档减对应指数 · 分档单一真相 `src.core.size_benchmark` · "
            "DEC-272 ④),**不是**「对沪深300」;该列未回填的行退回旧列 `tN_alpha`(减沪深300)。"
            "返回体 `alpha_basis` 印本次实际用的列、市值匹配 / 退旧列各几行与基准指数分布(`#872`)—— 跨 2026-10-07 与旧周会读数不可直接比。"
            " 参数:`days_back`(默认 30 · 快照日窗)· `tn` ∈ t1 / t5 / t20(默认 t5)· `direction_key`(None=全部)· `as_of`(ISO · None=今天)。"
            " 返回:`alpha_basis` + `overall` / `by_direction` / `by_day` / `by_link_role` 分组表,每格 `rows_n` / `matured_n` / `alpha_median` /"
            " `alpha_mean` / `win_pct` / `bet_matured_n` / `bet_alpha_median` / `nonbet_alpha_median`;`latest_matured_date`。"
            " 🔴 **读法**:周会 §1「成员 alpha」念 `by_day` 的 alpha 中位走势(研究面整体在变好还是变坏)与 `by_direction`(哪条方向的成员在跑赢);"
            "`bet_alpha_median` 与 `nonbet_alpha_median` **并排念** —— 下注票跑输未下注成员 = 庭在方向内挑错票。"
            " ⚠️ 同票每个快照日各一行,名义 n 远大于独立样本 ⇒ 只报方向不判显著;未熟行不入分母。"
        ),
    )
    def query_member_ledger_tool(
        days_back: int = 30,
        tn: str = "t5",
        direction_key: str | None = None,
        as_of: str | None = None,
    ) -> dict[str, Any]:
        return query_member_ledger_pg(
            days_back=days_back, tn=tn, direction_key=direction_key, as_of=as_of
        )

    @server.tool(
        name="query_evidence_kind_ledger",
        description=(
            "**DEC-227 点火榜三种证据 kind 的前向收益账**(`ignition_evidence_ledger` 唯一沙箱读口 · 2026-10-07 `#827` 补 ·"
            " 0-LLM 20:17 写 · tN 由 16:05 `payoff_ledger` 回填)。每晚把方向内**研究面全部成员**(key_stocks ∪ 链图)落一行:"
            "三种拉升早段证据(`资金z5d/60d` · `60日新高` · `吸筹N日`)拆成列,**无证据成员 = 同方向同晚同侪基线**。"
            " 参数:`days_back`(默认 30 · 数据日窗)· `tn` ∈ t1 / t5 / t10 / t20(默认 t5)· `as_of`(ISO · None=今天)。"
            " 返回:`by_category`(fund_z / new_high / accum / any_evidence / no_evidence 各 rows_n · matured_n · ret / alpha 中位 · 胜率 ·"
            " 按 (数据日, 票) 去重)+ **`paired_vs_peers`**(每个 (数据日, 方向) 组内「该类 alpha 中位 − 无证据同侪中位」的组中位与为正占比)。"
            " 🔴 **读法**:周会 §4 ⑥b 念 `paired_vs_peers.<kind>.diff_median` 与 `groups_n`(该证据相对方向内其他票有没有多赚)·"
            " 只念不裁、不改阈值(DEC-226);n 小只报方向。⚠️ 无历史回灌:10-07 起每晚落,首个 t5 约在上线后第 5 个交易日成熟。"
        ),
    )
    def query_evidence_kind_ledger_tool(
        days_back: int = 30,
        tn: str = "t5",
        as_of: str | None = None,
    ) -> dict[str, Any]:
        return query_evidence_kind_ledger_pg(days_back=days_back, tn=tn, as_of=as_of)

    @server.tool(
        name="query_volume_surge",
        description=(
            "**放量 T1 卡结果账**(`volume_surge_daily` 唯一 MCP 读口 · DEC-239 G12 · `#863` 2026-10-12 补 · "
            "写方 `volume_surge_watch` 盘中首次命中落行 · tN 由 19:10 回填)· 周会 §3「放量 T1 卡结果账」就读它。"
            " 参数:`days_td`(近 N 个**交易日** · 默认 7 · 按 trade_calendar 取窗)· `as_of`(ISO · None=今天)·"
            " `limit`(只截 `rows` 展示行 · 读数恒按窗内全部行算)。"
            " 返回:`buckets`(与 19:10 读方表 `var/outputs/volume_surge-latest.md` **同一个分桶函数**:"
            "箱底 / 其余 × 早盘 / 非早盘 主表 + 🔴追高 / 🚩红旗 hard 单列 + 细表(`src/analytics/volume_surge.BOX_BUCKETS` 各桶 × 早盘)· 每桶 `n` / `n_t1` / `t1_med` / `t1_pos` /"
            " `n_t5` / `t5_med` / `t5_pos`)· `rows_n` / `t1_matured_n` / `t5_matured_n` · `window_since` / "
            "`window_by_trade_calendar` · `rows`(逐行首次命中读数:时刻 / 累计额比 / 现价 / 涨幅 / box / chase / redflag_hard / "
            "距点火 / early / t1·t3·t5_ret)· `units` · `backtest_baseline`(卡面同一份回测基线原句)。"
            " 🔴 **单位**:`*_ret` / `*_med` = 百分数(basis = 首次命中现价);`*_pos` = 占比小数。"
            " 🔴 **读法**:只念趋势与 n,不裁、不改阈值(阈值住 `src/analytics/volume_surge.py`);追高 / 红旗两桶与主表重叠,别相加;"
            "未满 5 个交易日的行不进 `n_t5`(None 不是 0);`rows_n=0` = 那几天放量卡没命中或写方 / 回填没跑,如实一行。"
        ),
    )
    def query_volume_surge_tool(
        days_td: int = 7,
        as_of: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        return query_volume_surge_pg(days_td=days_td, as_of=as_of, limit=limit)

    @server.tool(
        name="query_direction_stage",
        description=(
            "**主线名单逐日快照 + D8 退役判据的可读形态**(`direction_stage_daily` 唯一读口 ·"
            " 0-LLM `direction_snapshot` 16:10 写)。"
            " 参数:`as_of`(ISO 日 · 🔴 **None = 庭日 `court_day()`**:北京时 <18:00 取昨天 · DEC-218 D1;"
            "`#630` 2026-09-16 改:此前默认会话当日,夜链跨午夜后指向尚无 16:10 快照的 D+1,缺行算断 ⇒ 假 0)· "
            "`stage`(默认 `ebb_tail`)· `direction_key`(None=全部)· `days_back`(默认 30 · 控快照行数)。"
            " 返回 dict:`as_of_used`(实际用的日)· `snapshot_row_date`(≤ as_of 最近一个有快照的日 · 与 as_of 不等 = 那天没快照)·"
            " **`streaks`**(每条方向在该 stage 上的当前连续**交易日**数 · `unit='trade_days'` · 周末快照行只判断没断、不计数 · `#668`)"
            "+ `rows`(逐日快照行 · 含周末行)+ `threshold` / `total_snapshot_days`(快照表共几个日历日)。"
            " 🔴 每条 streak 另带 `latest_row_missing` / **`streak_unknown`**:最新快照日缺这条链的行**而它现为 active** = "
            "那天的快照没写全(不是离场)⇒ `streak_days=null` + `streak_days_prior_day`(截至上一个有行的日) —— 别把它读成 0;"
            "`calendar_covered=false`(交易日历没覆盖到 as_of)同样 `streak_unknown=true`。"
            " 🔴 **DEC-218 D8 退役硬判据 =「`lifecycle_stage='ebb_tail'` 连续 10 个交易日」**,"
            "机械落 `active_directions.retire_review_due` 的是 `mark_retire_review_due`(**直接读本工具同一函数 `stage_streaks`,两边口径是同一处**);"
            "**本工具给的是那条判据的过程量** —— 连了几天(`streak_days`)、还差几天(`days_to_threshold`)。"
            " 🔴 **`meets_threshold=false` 必须与 `streak_capped_by_data` 并读**:后者为真时,"
            "「不达阈」只说明**快照表还不够长**(该表 2026-08-30 才开张),**不是这条链的态度变了** ——"
            "两种情形在 `streak_days` 上长得一模一样(铁律 42.2)。"
            " 🔴 **`lifecycle_stage` 列是 16:10 `direction_snapshot` 从 `active_directions` 抄来的快照,不是当日重算**(#627):"
            "`streak_days` 量的是研判场判它处于该态的连续交易日,不是市场连续多少天处于该态;"
            "🔴 DEC-313(0318)起只数**新鲜日**(`stage_fresh`:那天的标签 3 个交易日内重判过)—— 过期没重判的日子不计也不断"
            "(`stale_days_skipped` 印跳过了几天 · 过期标签不参与任何规则);0318 前的旧行 `stage_fresh=null` 照旧计。"
            " ⚠️ **缺行算断,不算延续**:某条链某天没进快照 ⇒ streak 归零。"
            "把缺行当延续会给一条早已离场的链造出一个不断增长的假 streak。"
            " ⚠️ `retire_review_due` 这一列**有两个写方**:0-LLM 写的是「硬判据今天命中」,"
            "研判场写的是「我打算那天复核」。要判是哪一个,把本工具的 `streak_days` 与那个日期对一下。"
        ),
    )
    def query_direction_stage_tool(
        as_of: str | None = None,
        stage: str = "ebb_tail",
        direction_key: str | None = None,
        days_back: int = 30,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import court_day
        from src.fetch.direction_snapshot import (
            EBB_TAIL_STREAK_DAYS,
            latest_snapshot_date,
            stage_streaks,
        )

        try:
            # 🔴 `#630`:默认庭日,不是会话当日 —— 夜链 00:30 时 today_cn()=D+1,而 D+1 的 16:10 快照要
            #    到下午才写,`stage_streaks` 满格后 D+1 全是缺行(= 断)⇒ 每条链都返 0/10。
            d = _date.fromisoformat(as_of) if as_of else court_day()
        except ValueError as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_direction_stage_input",
                root_cause=f"as_of 必须 ISO YYYY-MM-DD: {e}",
            ) from e
        dback = max(1, min(int(days_back), 400))
        try:
            conn = psycopg.connect(_build_pg_conn_str(), row_factory=dict_row)
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            streaks = stage_streaks(conn, d, stage=stage)
            snap_date = latest_snapshot_date(conn, d)
            clauses = ["trade_date <= %(d)s", "trade_date > (%(d)s - make_interval(days => %(n)s))"]
            params: dict[str, Any] = {"d": d, "n": dback}
            if direction_key:
                clauses.append("direction_key = %(k)s")
                params["k"] = direction_key
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT trade_date, direction_key, lifecycle_stage, dominant_force, "
                    "status, tier, line_relations, relations_as_of, stage_fresh, weight, note "
                    "FROM direction_stage_daily "
                    f"WHERE {' AND '.join(clauses)} ORDER BY trade_date DESC, direction_key",
                    params,
                )
                rows = [dict(r) for r in cur.fetchall()]
                cur.execute(
                    "SELECT count(DISTINCT trade_date) AS n FROM direction_stage_daily "
                    "WHERE trade_date <= %(d)s",
                    {"d": d},
                )
                total_days = int((cur.fetchone() or {}).get("n") or 0)
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="query_direction_stage",
                root_cause=f"SELECT direction_stage_daily failed: {e}",
            ) from e
        finally:
            conn.close()
        for r in rows:
            if r.get("trade_date") is not None:
                r["trade_date"] = r["trade_date"].isoformat()
            if r.get("relations_as_of") is not None:
                r["relations_as_of"] = r["relations_as_of"].isoformat()
            # DEC-313 · 逐日行只留关系的点名级(簇号 + 关系)· 依据全文走 query_active_directions(fields=['line_relations'])
            r["line_relations"] = [
                {k: x.get(k) for k in ("cluster_id", "relation") if x.get(k) is not None}
                for x in (r.get("line_relations") or [])
                if isinstance(x, dict)
            ]
            if isinstance(r.get("weight"), _decimal.Decimal):
                r["weight"] = float(r["weight"])
        if direction_key:
            streaks = [s for s in streaks if s["direction_key"] == direction_key]
        return {
            "as_of": d.isoformat(),
            "as_of_used": d.isoformat(),
            "as_of_default": "court_day" if not as_of else "explicit",
            "snapshot_row_date": snap_date.isoformat() if snap_date else None,
            "stage": stage,
            "threshold": EBB_TAIL_STREAK_DAYS,
            "total_snapshot_days": total_days,
            "streaks": streaks,
            "rows": rows,
        }

    @server.tool(
        name="query_battle_plan",
        description=(
            "**当日作战计划读口**(夜庭 `record_battle_plan` 写 · 盘中执行官 / 哨兵 / 投研对话读)。夜里不出买单:计划行装环境档 · "
            "持仓剧本 · 账户回撤格;打法表另住 `playbook_versions`(研判场写 · 哨兵与执行官修 · 本读口 `playbook` 块)(规则键 `plan.night_strategy_day_execute`)。"
            "参数:`plan_date`(ISO · 默认今天北京)· `quick_check_codes`(可选 · 对这些票按一笔普通买入意图〔1 手〕试算本地快核,先知道哪条底线会拦;"
            "撞上持仓数 / 档位 / 停手线 ⇒ 再按今天可配对的换仓卖单试一遍,结果在每行 `rotation_trial` · `desk.rotation_exempt`)。"
            "返回:`has_plan` · `court_day` / `updated_at` / `version`(计划行是哪一晚的庭写的 · 最后写入时刻 · 第几版)· "
            "`gear`(机器锚 machine · 夜里定档 night · 盘中有效档 effective + 总仓位上限 cap_pct · 改档日志 · 环境档信号命中 · "
            "`machine_for_today=false` = 服务今天的锚缺、machine 是更早一行)· "
            "`holdings_scripts`(每只持仓明日剧本:止损 · 竞价两档 · 卖出纪律 sell_plan · 资金假设 · 研究链格)· "
            "`panic_legs`(恐慌格那晚的恐慌腿 [{code, name, decision_id, why, target_pct, stop, sell_plan, falsification}] · 没有 = [] · `etf.beta_rebound`)· "
            "`portfolio_line`(段 A 第 0 格账户回撤格原文 · null = 庭没传)· "
            "`market_state`(数据日的市场两层状态标签与研判场的同意 / 反驳 · 只作背景 · `state.two_layer`)· "
            "`floors`(当下权益 · 当日盈亏对停手线 · 周停手 · 市场亏钱闸〔开盘锁 `ice_lock_active` · 盘中锁 `quick_gate_hit` · 一句人话 `loss_gate_text`〕· `env.loss_gate`)· "
            "`auction`(09:25:40 竞价全景汇总)· "
            "`arrivals`(当日到价 · status ∈ awaiting_ai 待裁 / watching 看窗中 / ai_resolved 已裁 / timeout_pushed / expired)· "
            "`directives`(当日指令账:送达时刻 · 快核行 · 依据类 basis_kind + basis_readings ·用户回应 · `superseded` 被改挂取代 · "
            "`withdrawn` 执行官撤回 · 成交状态 fill_status / filled_at / fill_price)· "
            "`rejections`(当日被本地快核拒掉的买入指令留痕 · reasons = 快核 fails [{key, msg}] · 被拒的指令不在 directives 里)· `quick_check_trial`。"
            "🔴 DEC-341 新块:`playbook`(打法表当前版 · 字段平铺 market_line / top3_readings / books / stock_type / prefer_entries / avoid_entries / "
            "when_to_buy / paths / pools / switch_if + has_playbook · version · written_by · written_at · no_night_version(执行官自写简版)· "
            "revisions(这一天每版谁何时改了哪几行)· rows_same_as_prev(与前一天逐字相同的行)· settlement(夜里对账:路径预案与换表条件 成立 / 不成立 / 判不出)· "
            "scorecard(上一个服务日的表逐行对了几成)· 没有 ⇒ has_playbook=false + missing · `playbook.table`)· "
            "`conditions`(你今天登记的条件:对象 · 读数键 · 比较 · 值 · 有效到 · 状态 active / met / expired / cancelled · 成立时刻与那一拍的值 · "
            "`desk.registered_conditions`)· `initiative`(主动出手时点的答法:时点 · 三本账各一条 · 自动登记的条件 · `desk.initiative_points`)· "
            "`catalyst_disposals`(哨兵落对象表:items 逐条〔fact_ref · 级别 · 新鲜度 · 正负面 · 四选一 · 本账 · 对象 · 指向的票 · 竞价后资金确认没有 · "
            "正负面改写记录〕· n_list 清单条数 · missing_refs 清单里哨兵漏写的 · late_refs 哨兵之后才进清单的 · `sentinel.catalyst_disposal`)· "
            "`user_hints`(今天用户点过的对象 · 原话 · 时刻 · `hint.user_as_input`)· `fact_disputes`(今天登记的「这个数取错了」)。"
            "`block_meta`:`gear` / `gear.plan` / `floors` / `floors.loss_gate` / `market_state` 每块 "
            "{data_date, as_of, source, stale, missing, note?} —— stale=true = 旧数照印、别当今天的读;stale=null = 陈旧与否判不出;"
            "missing 非空 = 这块没取到,不是 0、不是「没有」。"
        ),
    )
    def query_battle_plan_tool(
        plan_date: str | None = None, quick_check_codes: OptCodeList = None
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn
        from src.db.battle_plan import battle_plan_snapshot
        from src.mcp_shared.desk_read_meta import battle_plan_block_meta, battle_plan_meta_inputs

        d = _date.fromisoformat(plan_date) if plan_date else today_cn()
        conn = psycopg.connect(_build_pg_conn_str())
        try:
            snap = battle_plan_snapshot(conn, d, quick_check_codes=quick_check_codes)
            # 🔴 W1b(2026-11-23 · W0-SPEC §1.1):gear / floors / market_state 每块的数据日 · 截点 · 来源 · 是否陈旧 ·
            #    缺失语义(只加顶层键 block_meta · 已有键一个不动)· 元信息算不出不拖垮读口
            snap["block_meta"] = _desk_block_meta(
                lambda now: battle_plan_block_meta(
                    snap, plan_date=d, now=now, **battle_plan_meta_inputs(conn, d)
                )
            )
            return json.loads(json.dumps(snap, ensure_ascii=False, default=str))
        finally:
            conn.close()

    # ── 派工单 D 补 8 · 包 E1 的四个读口(读函数在 E1 的模块里 · 这里只包一层 · 只读)──────────────────────
    @server.tool(
        name="query_market_dims",
        description=(
            "**市场十维读数**(DEC-341 · 机器 · 只印读数不出结论词 · 不是闸)—— 指数趋势与位置 · 流动性 · 短线情绪 · 风格 · "
            "资金主体(游资 / 机构 / 托底 / 量化 / 散户 · 产业资本)· 波动与避险 · 主线结构(涨停集中度 · 线名次留存率)· "
            "跷跷板(风格面三对)· 外部与日历(隔夜美股 · 解禁 · 财报与预告窗口 · 重要会议与数据日 · 长假 · 月末季末)· "
            "日内结构(高开低走 / 低开高走频率 · 竞价强度可靠度 · 尾盘效应)。参数:`trade_date`(ISO · 缺省今天 · 取截至它最近一个数据日)· "
            "`dim`(1~10 · 缺省全部)。返回 {data_date, dims:{维号:{name, readings:[{reading_key, label, value, value_text, unit, basis, "
            "q20, q120, q_gap, n20, n120, med20, med120, missing, source, note}]}}, by_key, missing}。读法:`basis` = eod 收盘后才有"
            "(次日读 = 昨收口径)/ t1 交易所 T+1 公布(两融 · note 里印两融数据日)/ intraday_proxy 盘中代理 / existing 已有读数收进来;"
            "分位 = 相对自己近 20 ‖ 120 日(n = 有值的天数 · n 小照印);`missing` 非空时 value 为空 = 缺不是 0;"
            "页上「缺 · 无源」两条(新发基金 · 回购增持贷款)库里没有源。每交易日 22:10 落。"
        ),
    )
    def query_market_dims_tool(
        trade_date: str | None = None, dim: int | None = None
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn
        from src.fetch import market_dims

        d = _date.fromisoformat(trade_date) if trade_date else today_cn()
        with psycopg.connect(_build_pg_conn_str(), row_factory=dict_row) as conn:
            out = market_dims.latest(conn, d)
        if dim is not None:
            out = {
                **out,
                "dims": {k: v for k, v in (out.get("dims") or {}).items() if int(k) == int(dim)},
            }
            keep = {r["reading_key"] for v in out["dims"].values() for r in v.get("readings") or []}
            out["by_key"] = {k: v for k, v in (out.get("by_key") or {}).items() if k in keep}
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))

    @server.tool(
        name="query_path_base_rate",
        description=(
            "**路径基率**(DEC-341 · 群体基率只作背景 · 不单独构成买或不买)—— 明天按哪种开法开,历史上这种日子指数当天常怎么走:"
            "冲高回落概率 · 收盘低于开盘概率 · 收盘较最高回吐的 p25 / p50 / p75 · 开盘到收盘中位 · 日内高点 / 低点常在哪个时段 · "
            "尾盘走强概率(后两样来自宽基 ETF 1 分钟线代理)。参数:`open_bucket` ∈ gap_up_big 高开超 1% / gap_up 小高开 / flat 平开 / "
            "gap_down 小低开 / gap_down_big 低开超 1%(必填)· `trade_date`(= 昨收那天 · 表里取截至它最近一份 · 缺省 = 今天之前最近一个交易日)· "
            "`index_code` ∈ 000852 / 000300 / 399006 / 932000。返回 {calc_date, subject, open_bucket, dims(明天已知的量能 / 情绪 / 昨天形状), "
            "group(选中的那一组 · stats 带 n · merged = 并过档的记录 · small_sample), open_only(只按开法那一组), "
            "windows{window=20, window=120}(无条件频率), missing}。执行官 09:26 竞价出来后修路径预案用;样本不够 20 天自动并档,n 照印。"
            "每交易日 21:25 落。"
        ),
    )
    def query_path_base_rate_tool(
        open_bucket: str, trade_date: str | None = None, index_code: Code = "000852"
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn
        from src.fetch import path_base_rate
        from src.mcp_shared.trading_session import prev_trading_day

        if trade_date:
            d = _date.fromisoformat(trade_date)
        else:
            d = prev_trading_day(today_cn()) or today_cn()
        try:
            with psycopg.connect(_build_pg_conn_str(), row_factory=dict_row) as conn:
                out = path_base_rate.for_open(conn, d, open_bucket, code=index_code)
        except ValueError as e:
            raise MCPServerError(
                component="mcp/holdings-read", operation="query_path_base_rate", root_cause=str(e)
            ) from e
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))

    @server.tool(
        name="query_reg_line",
        description=(
            "**控线证据单**(DEC-341 · 事件账 · 读法 playbook-21 · 机器只备证据不判)—— 每条严重异常波动线(三日普通异动 · "
            "十日累计 +100% · 三十日累计 +200% · 十日次数)的当前值 · 线 · 今天上限价(收盘达到即触发 · 最高不触发的收盘价是它下一分)· "
            "明天上限价(指数走平)· 未来 5 个交易日窗口日历(哪天滚出哪一根 · 腾出多少)· 五条指纹(贴线 · 指数跌它就让 · 腾出多少用掉多少 · "
            "盘中摸线收盘压回 · 同时管几条线)· 谁在里面 · 口径标记(aligned 已对准 / approx 近似 = 不作买入依据)。"
            "参数:`code`(6 位 · 查一只)· `when`(tail 尾盘名单 / open 开盘名单 · 只交名单不叫醒 · 近似的不在名单里)· "
            "`trade_date`(缺省今天)。偏离值 = 个股涨跌幅 − 对应分类指数(深市主板 399107 深证 A 指 · 创业板 399102 创业板综 · "
            "沪市两板暂用 000001 / 000688 = 近似);累计 = 区间口径。收盘版 21:45 · 尾盘版 14:37(分类指数按昨收走平)。"
            "判「主动控 / 碰巧 / 判不出」是你的事。"
        ),
    )
    def query_reg_line_tool(
        trade_date: str | None = None, code: OptCode = None, when: str | None = None
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn
        from src.fetch import reg_line

        d = _date.fromisoformat(trade_date) if trade_date else today_cn()
        try:
            with psycopg.connect(_build_pg_conn_str(), row_factory=dict_row) as conn:
                if code:
                    out: dict[str, Any] = {
                        "evidence": reg_line.evidence(conn, d, str(code).zfill(6))
                    }
                elif when:
                    out = {"candidates": reg_line.wake_candidates(conn, d, when)}
                else:
                    rows = conn.execute(
                        "SELECT code, name, board, alignment, max_ratio, near_lines FROM reg_line_evidence "
                        "WHERE trade_date = %s AND edition = 'close' ORDER BY max_ratio DESC NULLS LAST",
                        (d,),
                    ).fetchall()
                    out = {"trade_date": d.isoformat(), "rows": [dict(r) for r in rows]}
        except (ValueError, psycopg.Error) as e:
            raise MCPServerError(
                component="mcp/holdings-read", operation="query_reg_line", root_cause=str(e)
            ) from e
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))

    @server.tool(
        name="query_external_map",
        description=(
            "**外盘映射底图**(DEC-341 · 只出联动读数与名单 · 不出买卖)—— A 股 `trade_date` 开盘前,隔夜(美国交易日)动过的外盘项"
            "(标普 · 纳指 · 费城半导体 · 金 / 银 / 铜 / 原油 ETF · 美元指数 ETF 代理汇率 …)与 A 股同花顺二级行业板块近 20 个配对日的联动:"
            "日收益相关与弹性 · 超额开盘缺口(减去当天全部行业开盘缺口中位)相关与弹性并排;隔夜动得大(|涨跌| 在自身近 120 天分位 ≥ 0.9)的项"
            "列出联动强(相关 ≥ 0.5)的板块与成交额靠前的成分。参数:`trade_date`(A 股交易日 · 缺省今天)· `big_only`(缺省只回动得大的)。"
            "返回 {lines:[一行一项], rows:[{ext_key, ext_name, us_date, ret_pct, move_q, big, calc_date, boards:[{board_code, board_name, "
            "corr20, beta20, gap_corr20, gap_beta20, n20, corr120, n120, strong, members:[{code, name, amount_yi}]}], n_links}]}。"
            "🔴 美股行业 / 商品 ETF 在库里只有约 12 个美国交易日(翻页补数不全)⇒ n 小、读数噪声大;库里没有 USD/CNY。"
            "联动表每交易日 21:30 落,读的是 `trade_date` 之前最近一份(不偷看当天)。"
        ),
    )
    def query_external_map_tool(
        trade_date: str | None = None, big_only: bool = True
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn
        from src.fetch import external_map

        d = _date.fromisoformat(trade_date) if trade_date else today_cn()
        with psycopg.connect(_build_pg_conn_str(), row_factory=dict_row) as conn:
            out = {
                "lines": external_map.overnight_lines(conn, d),
                "rows": [r for r in external_map.rows(conn, d) if r.get("big") or not big_only],
            }
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))

    @server.tool(
        name="query_event_calendar",
        description=(
            "🔴 **整链 1.7(DEC-331 · 2026-11-09)· 事件日历读口**(只读)—— 已知的未来日程 + 研判场写的当晚重大消息分级(`record_event_calendar` 写)。"
            "参数:`start` / `end`(ISO · 默认今天 ~ 今天 +7 天)· `kinds`(可选 · ⊆ meeting / data_release / policy_window / industry_event / "
            "earnings_season / index_rebalance / overseas / news)。返回 {start, end, n, events:[{event_date, kind, title, scope, strength, source, recorded_by}]}。"
            "**读法**:研判场线卡判断栏与市场卡 / 线卡「未来几日」格的输入(写依据时带来源)· 不加权、不进排序键(DEC-287 L-4)· "
            "机器行由 18:27 `event_calendar_machine` 并表(没有 ≠ 没事)。"
            "🔴 `block_meta.events`(W1b 2026-11-23 · 只加键):data_date = 日历最后一次写入的北京日 · 早于上一交易日 ⇒ stale=true(研判场那晚没写)· "
            "窗口内一条都没有 ⇒ missing='not_collected'(没有 ≠ 没事)。"
        ),
    )
    def query_event_calendar_tool(
        start: str | None = None, end: str | None = None, kinds: list[str] | None = None
    ) -> dict[str, Any]:
        from datetime import date as _date
        from datetime import timedelta as _td

        from psycopg.rows import dict_row as _dict_row

        from src.core.time_utils import today_cn
        from src.db.event_calendar import read_events
        from src.mcp_shared.desk_read_meta import (
            event_calendar_block_meta,
            event_calendar_meta_inputs,
        )

        s0 = _date.fromisoformat(start) if start else today_cn()
        e0 = _date.fromisoformat(end) if end else s0 + _td(days=7)
        conn = psycopg.connect(_build_pg_conn_str())
        try:
            with conn.cursor(row_factory=_dict_row) as cur:
                evs = read_events(cur, start=s0, end=e0, kinds=kinds)
            # 🔴 W1b(2026-11-23):events 块的数据日(日历最后一次写入)· 陈旧 · 缺失语义(只加顶层键 block_meta)
            meta = _desk_block_meta(
                lambda now: event_calendar_block_meta(
                    evs, now=now, **event_calendar_meta_inputs(conn, today_cn())
                )
            )
        finally:
            conn.close()
        return json.loads(
            json.dumps(
                {
                    "start": s0.isoformat(),
                    "end": e0.isoformat(),
                    "n": len(evs),
                    "events": evs,
                    "block_meta": meta,
                },
                ensure_ascii=False,
                default=str,
            )
        )

    @server.tool(
        name="query_quick_review",
        description=(
            "🔴 DEC-289 P8 / W18 · **执行官快审包**(只读 · 一次调用看全一只票能不能买、买在哪、买多少 · 盘中一条线突然拉升时用)。"
            "参数:`codes`(≤12 只 · 6 位码)· `as_of`(ISO · 默认今天北京)。"
            "每只返回:`floors`(红旗 hard · 「买 1 手」快核试算 fails —— 钱 / 持仓数 / 档位 / 停手线 / 冰点锁 / 涨停价附近不追;撞上持仓数 / 档位 / 停手线时 `quick_check_trial.rotation_trial` = 配今天可配对换仓卖单再试的结果〔via · full_exit · funding · ok〕· DEC-303 M1)· "
            "`plan`(机器线 key 与并线依据〔缝合主线 ∪ 主驱动〕· 这只票在当日作战计划里有没有持仓剧本 / 恐慌腿;"
            "夜里的买单那一半 DEC-338 起已退役,只剩历史日的行)· "
            "`clock`(点火日 · 距点火 · 价离点火位 · 突破腿资格 —— **B 类默认先验 · 读数**,推翻走 override_of + ≥2 类结构读数)· "
            "`money`(20 日买方 / 卖方 · 强手成本带 · 散户接盘度〔带 `retail_absorb_freshness` 覆盖与户数分项日期〕· **`quant_participation` 盘中量化活跃度 + `quant_universe_pctile` 当日全宇宙分位** · 20 日身份净额五路 `identity_net_yuan` · 被动盘当日 / 20 日 · 有效换手 60 日分位 · 融资买入占比与分位 · **`persona` 主体画像 + `t5_badge` 同类前瞻校准**(2026-10-20 · #983)· 一致看多形态 lock / absorb / diverge / distribute + 失效信号 ⓐ~ⓔ · `notes` 读法注:两个「量化」不是一回事 / 按单子大小分档的净额两侧镜像只算一条证据)· "
            "`driver`(主驱动板块 · ρ / β)· `line_state`(🔴 DEC-292 机器读数:缝合主线簇相位 + 主驱动板块双轴态〔下行 / 退潮 / 沉寂 = 弱〕"
            " ⇒ `not_fading` / `fading` / `unknown` · 推翻协议的 line_state 引这一句 · 与你写的冲突照收、周会单列)· "
            "`price`(夜价 ‖ 现价:甜点 · 确认 · 支撑 · 止损锚候选〔几个 ATR · 是否窄于 A 类下限〕)· "
            "`elastic`(板幅 · 流通市值 · 换手 · ATR20 · 对主驱动 β)· `sizing`(按最近几档止损锚各算一次以损定仓上限 · "
            "窄于 2 × ATR 的锚按下限宽度算股数、生效止损仍是指令里写的那条 · `stop.floor_atr` · 写口重算)· "
            "`research`(🔴 2026-10-18 研究层视图:在哪条研究链〔active ∪ parked 方向的 key_stocks 口径〕· 档位 / 生命周期 · 角色 · 研究四价 · "
            "**该线研判场最强票**〔`strongest_picks` · `is_strongest`〕· 最近分链文件指针 · 未消化便签数 · 研判场写给它的持仓提示 `holding_notes`;"
            "`covered=false` = 研究层无覆盖)· `missing`(哪段没读成)。"
            "🔴 **只摆事实不出结论**:买不买、买在哪、止损放哪归你(DEC-289 P8 · DEC-338);看完要买走 `record_decision(reason_class='desk_entry')`,`basis_readings` 写五行必答(entry_class · line · stock · risk · counter · distance · 首封另带 first_seal · 规则 desk.buy_five_lines)。"
            "🔴 每只的 `block_meta`(W1b 2026-11-23 · 只加键):`money.game` / `money.persona` / `money.consensus` / `driver` / `price.night` / `price.live` / `elastic` / `line_state` 每块 "
            "{data_date, as_of, source, stale, missing} —— 夜版块数据日早于请求日的上一交易日 ⇒ stale=true;`price.live` 按保鲜 15 分钟(午休 · 收盘后不计);"
            "stale=null + stale_missing='unknown' = 判不出(上一交易日取不到);missing 非空 = 这块没读到。"
            "`elastic.data_date` = 流通市值 / 换手那一行的数据日;`line_state.as_of` = 主线页与主驱动板块态里较旧的数据日 · **两头都没读到 ⇒ null**(请求日另在 `as_of_requested`)。"
        ),
    )
    def query_quick_review_tool(codes: CodeList, as_of: str | None = None) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn
        from src.db.desk_quick_review import quick_review
        from src.mcp_shared.desk_read_meta import prev_trading_day, quick_review_block_meta

        d = _date.fromisoformat(as_of) if as_of else today_cn()
        conn = psycopg.connect(_build_pg_conn_str())
        try:
            qr = quick_review(conn, list(codes or []), d)
            # 🔴 W1b(2026-11-23 · W0-SPEC §1.1):每只票 money 三块 · driver · price.night · elastic · line_state 的数据日与陈旧标
            #    (只加每只的 block_meta 键 · 已有键一个不动)· 夜版块数据日早于请求日的上一交易日 ⇒ stale
            prev, basis = prev_trading_day(d)
            for one in qr.get("codes") or []:
                one["block_meta"] = _desk_block_meta(
                    lambda now, one=one: quick_review_block_meta(
                        one, as_of_date=d, now=now, prev_td=prev, prev_td_basis=basis
                    )
                )
            return json.loads(json.dumps(qr, ensure_ascii=False, default=str))
        finally:
            conn.close()

    @server.tool(
        name="query_object_card",
        description=(
            "🔴 重大修复 W3(DEC-338 · W0-SPEC §1.5)· **四张对象卡读口**(只读 · 夜里备的底图 + 此刻现拼 · 同一个形状)。"
            "参数:`kind` ∈ account 账户卡 / market 市场卡 / line 线卡 / stock 票卡 / cluster 簇卡 / board 板块卡(DEC-341)· `key`(线卡 = 规范线键 `reason:<题材词>` · 票卡 = 6 位代码 · "
            "簇卡 = `cluster:<簇码>` · 板块卡 = `board:<板块名>` · 账户 / 市场卡不用)· `when` ∈ `now` 此刻(默认 · 读口现拼:账户卡读持仓 · 现金 · 指令账 · 档位与两把锁;市场卡读盘中状态与快照聚合;"
            "线卡读线 × 时刻最新一拍;票卡读成员表最新一拍 + 硬事实 + 未来几个交易日的事件)/ `night` 夜版(收盘后机器链尾出的那一份 · 夜链跑不跑都有)· "
            "`trade_date`(ISO · = 这张卡服务的交易日 · 缺省:`when='now'` 取今天北京;`when='night'` 取庭日之后第一个交易日 —— "
            "傍晚换庭之前 = 今天这个交易日的夜版,换庭之后 = 今晚为下一个交易日备的那一份(分界同 `court_day`);要读别的日子(例:上一夜的结算)显式传)· "
            "`as_of`(可选 · ISO 时刻 · 回放用:截至那一刻)。"
            "返回 {kind, key, when, service_date, as_of, cells: {格名: 读数格}, judgement, judgement_missing, stale_cells, missing_cards, missing_note, inputs}:"
            "格名 = 读数字典的键(`config/reading_dictionary.yaml`);一仓一行 / 一天一格写 `<键>:<代码或日期>`(冒号前仍是字典键,容差与单位照字典);"
            "每格 {v 值, unit 单位, data_date 数据日, as_of 截点, source 来源, missing 缺失语义, stale 是否陈旧, basis? 口径, note? 说明}。"
            "🔴 **读法**:`v=null` 时看 `missing`(not_collected 没采到 · not_applicable 不适用 · no_event 没发生 · unknown 判不出)—— **null 不是 0**、不许当 0 加总;"
            "`stale=true` 照印照标、不当 0、不当否定;`judgement` = 夜里写的判断栏(线卡:明天怎样算强 / 怎样算坏 · 线内角色 · 最强反方 · 明日主攻;"
            "票卡:一句论点与论点死线;市场卡:研判场的市场状态句)—— 是参考不是买单;没写 ⇒ `judgement=null` + `judgement_missing='夜里判断缺'`(今晚没有线判断 ⇒ 以盘面认线);"
            "账户卡每仓 `account.pos_script_date:<代码>` = 持仓剧本是哪一天写的(服务日没写 ⇒ 回退最近一份 · 说明里写日期);"
            "账户卡每仓「我的篮子」(买入那一拍冻结的成员篮子 · 夜版 = 数据日那一晚 · 此刻版 = 截至今天最近一晚):"
            "`stock.basket_state` 状态 · `stock.basket_eq_pct` 篮子等权涨幅 · `stock.stock_minus_basket` 票对篮子差 · "
            "`stock.weak_vs_basket_days` 连续弱于篮子天数(格名 `<键>:<代码>`);此刻版另有那一拍的 `stock.basket_eq_pct_now` 篮子此刻等权涨幅 · "
            "`stock.basket_minus_median_pct` 票对篮子成员中位差;「这一笔 vs 篮子 vs 中证1000」= 第一把尺在持那一行 "
            "`stock.ruler_ret_pct` · `stock.ruler_basket_ret_pct` · `stock.ruler_bench_ret_pct`(截至最近一晚收盘 · 未扣费);"
            "读不到的格 `v=null` 且说明以「读不到 · 记缺」开头(没冻篮子的旧仓 · 那一晚没有日读数 · 第一把尺还没有在持行),不当 0;"
            "`account.gear_effective.basis` = court 庭定 / machine_anchor 机器锚(作战计划行缺时);`account.panic_half` = 恐慌仓(尾盘先买了一半的宽基);"
            "🔴 **市场卡三行**(全盘复盘收尾):① 主线度 `market.mainline_tier` 三档(读数不是开关)· `market.widest_line_width`(说明里写最宽的是哪条 · 涨停几家)· "
            "`market.widest_share` · 最宽那条连续在前三天数 · 前三名次留存 · `market.board_trend_list`(夜版 = 数据日收盘行 · 此刻版 = 截至此刻最后一拍 · 竞价拍 = 昨收)"
            "② 赚亏效应 `market.loss_hits` / `market.win_hits` · `market.loss_two_counts`(起步值下亮几个 · 滚动值下亮几个)· `market.loss_gate_text`(亏钱闸锁没锁 · 怎么放)"
            "③ 多周市道(中证一千 / 全 A 等权 / 沪深三百的多周涨跌 · 站上均线占比 · 新高占比 · 上一交易日那一版 · 滞后 · 只作背景 · 键见读数字典市场卡第三行);"
            "行情走应急口那一拍,出自盘中读数的格 `source` 带应急口来源名、`note` 写明;"
            "🔴 **票卡**另有成员表的找票三列 `stock.rel_obj_now_pct`(此刻相对所属对象强多少)· `stock.dist_wave_start_pct`(离这一波起点多远)· `stock.buyability`(能不能买)"
            "与跨日相对强度 · 新高标 · 站上上行均线 · 距均线 · 位阶 · 弹性标 · `stock.sealed_recent`(近几日封过板)· `stock.entry_fit`(能走的入场类别)"
            "(跨日那几格夜版读数据日当晚那一版;不在盯盘面的票此刻版退到最近一晚);线卡 / 簇卡 / 板块卡另有 `line.width` 宽度 · 等权多日涨幅 · "
            "`line.board_rank` 榜名次(说明里写哪张榜);"
            "`missing_cards` 非空 = 机器底图缺这几张(整天一张都没有 ⇒ 四类全列 · `inputs.night_jobs` 带夜版作业的回执)—— 档位读不到时买入照旧拒,可用读口现查;"
            "`missing_note` = 判断栏点到了这只票(线卡 roles 或票卡)而它还没有夜版票卡时的一句 · 线卡同样:研判场写了这条线的判断栏而它还没有夜版线卡"
            "(截至 `as_of` 判 · 本地作业 object_cards_backfill 补 · 线卡在前):"
            "整份夜版还没建 ⇒ 要等下一次整份建卡 · 补建失败 ⇒ 连败拍数与原因 · 补建作业此刻不补它(作业窗外 / 服务日已不在补建面)⇒ 当它没有这张卡 · "
            "否则在补建队列里(大约多久);每句都带「硬事实先查红旗与近期公告」· 其余情形为 null;"
            "`inputs.jobs` = 每个上游作业截至此刻最近一条回执(`no_receipt` = 没跑过,不是跑了零发现)。"
            "🔴 **簇卡 / 板块卡**(DEC-341)另带 `object`:`state` = {state 生效状态, source model 模型裁定 / machine 机器初判, machine_state 机器初判, machine_basis 依据读数, "
            "ruled_by, ruled_at, valid_until, rejudge_due} —— 机器初判与模型裁定并排;簇卡 `member_lines`(成员线逐条读数)· `pool`(核心池逐只:角色 · 来源 · 涨幅 · 可买性 · 形态)· "
            "`ruling`(认定人 · 认定日 · 到期日 · 机器提议原值);板块卡 `members`(成分里成交额与强度靠前的 · 逐只带找票三列与近几日封过板 / `entry_fit`)· "
            "`front`(前排 · 按此刻涨幅排的码)· `etf`(对应行业 ETF 强弱与放量)· `rank` / `on_board_now`;"
            "`cells` 用的是线读数同一套键(`line.*` · 三类对象一视同仁 · 写进条件句与五行同样可核)。"
        ),
    )
    def query_object_card_tool(
        kind: str,
        key: OptCode = None,
        when: str = "now",
        trade_date: str | None = None,
        as_of: str | None = None,
    ) -> dict[str, Any]:
        from datetime import date as _date
        from datetime import datetime as _datetime

        from src.core.time_utils import now_cn, today_cn
        from src.fetch.object_cards import read_object_card
        from src.mcp_shared.trading_session import night_service_date

        # 台账 #1295:票卡键是 6 位代码 —— 调用方发成数字(`300006` · `2771`)由 OptCode 先归一成串,
        # 不足 6 位的数字串在这里补零(`2771` ⇒ `002771`);线卡键 `reason:<词>` 不是数字串,原样不动
        if key is not None and str(key).strip().isdigit():
            key = str(key).strip().zfill(6)
        try:
            if trade_date:
                d = _date.fromisoformat(trade_date)
            else:
                # 夜版缺省跟判断栏写口同一个日子(夜链跨午夜 · 23:40 建卡后、00:00 前读也读到今晚那一份)
                d = night_service_date() if when == "night" else today_cn()
            ao = _datetime.fromisoformat(as_of) if as_of else now_cn()
        except ValueError as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_object_card_input",
                root_cause=f"trade_date / as_of 解析失败(trade_date=YYYY-MM-DD · as_of=ISO 时刻): {e}",
            ) from e
        if ao.tzinfo is None:
            from src.core.time_utils import _CN_TZ

            ao = ao.replace(tzinfo=_CN_TZ)
        try:
            conn = psycopg.connect(_build_pg_conn_str())
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            out = read_object_card(conn, kind, key, when, d, ao)
        except ValueError as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_object_card_input",
                root_cause=str(e),
            ) from e
        finally:
            conn.rollback()
            conn.close()
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))

    @server.tool(
        name="query_research_scorecard",
        description=(
            "🔴 2026-10-18 · **研究预判机器账读口**(`research_call_ledger` 唯一读口 · 写方 = 每日 19:06 0-LLM 收件 + 结算 · 迁移 0310)。"
            "回答「研究层的判断跑赢对照了吗」:四类判断 —— `strongest_pick` 研判场最强票(🔴 DEC-330 B1 起 `tag` 分三类:`research` 研究方向席 · 对照 = 同链 key_stocks 其余成员等权;`main` 主攻线 / `line` 线席 · 对照 = 全 A 中位;旧行无 tag 按主体现场认类)· "
            "`main_line` 作战计划主攻线(🪦 DEC-338 起作战计划不再写主攻线与清单 / 梯队 ⇒ 不再收件、只有历史行 · 旧行照读照结算:篮子 = 清单票 ∪ 梯队 · 对照 = 全 A 中位)· "
            "`predict` 研判场 / ICR 的 `PREDICT:` 行(up / down 看绝对方向 · beat 看指定篮子或全 A 中位)· "
            "`court_bet` 庭买入类裁决(🪦 W8 起已退役、不再收件 · 旧行照读:`tag` = research_linked 挂研究链 / non_research 不挂 · 对照 = 全 A 中位)。"
            "入场 = 判断日当日或之前最近一个交易日收盘 · 复权收盘 · T+1 与 T+w(默认 5 · PREDICT 自带窗口)结算。"
            " 参数:`days_back`(按判断日回看的日历日 · 默认 60)· `as_of`(ISO · 默认今天)· `rows`(true 时附逐行明细 · 默认 false)。"
            " 返回:`groups`(每组 kind × 来源 × tag:n · settled · hits · hit_rate · void · ex_tw / ex_t1 = 平均超额百分点)· `line`(一行人话)· `rows`。"
            " 🔴 **「看对」vs「买得到」两套超额并排**(台账 #1136 ③ · 迁移 0333 · 未迁则没有这几键):收盘尺(上面 ex_t1 / ex_tw · 判断日收盘入场 ·"
            " `sealed_at_entry` = 入场日收盘封死只数 · 按收盘买不到)= 看对没有;`ex_t1_open` / `ex_tw_open`(次日**开盘**入场 → 同一终点收盘 ·"
            " 开盘即在涨停价的买不进不计 · `unbuyable_open` 只数 · `settled_t1_open` / `settled_tw_open` 为 n)= 买得到的那一部分赚没赚。"
            " 🔴 **读法**:这是量尺不是闸 —— 读数天天念,不自动改任何权重(DEC-226);n 小时只念方向;"
            "要据它改研究层的用法(例:主攻线长期跑输随机 ⇒ 庭对主攻线授权打折)写成提案交用户拍板。"
        ),
    )
    def query_research_scorecard_tool(
        days_back: int = 60, as_of: str | None = None, rows: bool = False
    ) -> dict[str, Any]:
        from datetime import date as _date
        from datetime import timedelta as _td

        from psycopg.rows import dict_row as _dict_row

        from src.core.time_utils import today_cn
        from src.fetch.research_call_ledger import scorecard, scorecard_line

        d = _date.fromisoformat(as_of) if as_of else today_cn()
        conn = psycopg.connect(_build_pg_conn_str())
        try:
            card = scorecard(conn, d, days_back=int(days_back))
            card["line"] = scorecard_line(card)
            if rows:
                with conn.cursor(row_factory=_dict_row) as cur:
                    cur.execute(
                        "SELECT call_date, kind, source_task, subject, tag, codes, direction, bench_kind, bench_codes, "
                        "window_td, basis, entry_date, ret_t1, bench_t1, ret_tw, bench_tw, verdict, source_ref "
                        "FROM research_call_ledger WHERE call_date >= %s ORDER BY call_date DESC, kind, subject LIMIT 300",
                        (d - _td(days=int(days_back)),),
                    )
                    card["rows"] = [dict(r) for r in cur.fetchall()]
            return json.loads(json.dumps(card, ensure_ascii=False, default=str))
        finally:
            conn.close()

    @server.tool(
        name="query_three_section_ledger",
        description=(
            "**三段账「入场类别 × 环境档」读口**(`playbook_outcomes.section` 非空行唯一读口 · 写方 = 19:10 结果账回填 · 0-LLM)· 周会就读它。"
            "两段 = `intraday_directive` 盘中指令照做(执行官每条指令若照做的反事实)· `actual_fill` 实际成交(真成交价 · 成交正口);"
            "🪦 原第一段「夜里清单照做」随夜里买单退场(DEC-338 · W8 · 写方不落 · 历史行不再出读数)。"
            "两段同一套 t1 / t3 / t5(19:10 ④ · 换尺日起只经前向收益助手 · 之前的行照旧原算式)。"
            " 参数:`days_td`(本窗 = 近 N 个**交易日** · 默认 5)· `side`(`buy` 默认 / `sell` / `all`)· `as_of`(ISO · None=今天)·"
            " `limit`(只截 `rows` 展示行 · 读数恒按全部行算)。"
            " 返回:`window` 与 `since_launch` 两套,各含 `totals`(两段各一格)与 `buckets`(每桶 = side × `tactic` 桶"
            "〔买入侧 = 指令账入场类别 entry_class · 没带的归 holding 持仓侧 / unlisted · 卖出侧回连最近一笔同码买入的桶〕× `gear` 当日有效环境档"
            "〔读时连 `battle_plan_daily` · 无计划日 = 「无作战计划」〕· **两段并排**);`entry_points` 买入成交按入场类别与三种入口;"
            "每格 `rows_n` / `filled_n`(有基准价)/ `unfillable_n`(照做也成交不了)/"
            " `unpriced_n` / `n_t1` · `t1_med` · `t1_pos` / `n_t5` · `t5_med` · `t5_pos` / **`trend_only`**;`rows` 逐行(段 · 战法 · 档 ·"
            " 基准价与口径 · tN · decision_id = 指令 / 成交决策 · source_decision_id = 回连的上游决策)· `units` · `caveats`。"
            " **读法**:同一桶两段并排念「照做 vs 实际」;`trend_only=true`(n<20)只念趋势与 n,不裁、不改底线(只提案);"
            "单位 `*_ret` / `*_med` = 百分数,`*_pos` = 占比小数;卖出侧 +5% 是卖早了,两向不许一把平均;"
            "反事实是日线近似(只看指令价当日到没到,不看到价时刻、不模拟卖出计划)。"
            " 逐腿反事实(旧口径)仍读 `query_playbook_outcomes`,两者不混读。"
        ),
    )
    def query_three_section_ledger_tool(
        days_td: int = 5,
        side: str = "buy",
        as_of: str | None = None,
        limit: int = 60,
    ) -> dict[str, Any]:
        return query_three_section_ledger_pg(days_td=days_td, side=side, as_of=as_of, limit=limit)

    from src.db import weekly_readings as _wr
    from src.db.fill_facts import SCORE_RULER_SINCE as _RULER

    @server.tool(
        name="query_weekly_readings",
        description=(
            "🔴 台账 #1164 · **周会读数正式读口**(只读 · 0-LLM · 周会 `weekly_review` §2b / §3 读它,取代照抄 `adhoc_readonly_sql` 现算)。"
            "一个工具按 `kind` 分读哪一张表:"
            + "".join(f" `{k}` = {v};" for k, v in _wr.KIND_BASIS.items())
            + " 参数:`kind`(必填 · 上面各 kind 选一)· `as_of`(ISO · 默认今天北京)· `days_back`(日历日 · trade_date ∈ (as_of − N, as_of] ·"
            f" 默认 {_wr.DEFAULT_DAYS_BACK} = 一周;`ice_fast_lane` 默认 {_wr.ICE_FAST_LANE_DAYS_BACK};`gear_check` 不用它,窗固定为近"
            f" {' / '.join(str(w) for w in _wr.GEAR_CHECK_WINDOWS)} 个有作战计划的交易日)。"
            " 🔴 **基价是哪一刻**(DEC-334 教训:按判断当晚收盘价看结果会把次日开盘跳空算成优势 ⇒ 一律按买得到 / 卖得到的价):"
            "有成交 = **实际成交价**(成交正口 `fill_facts` · 执行条目 > 指令账镜像);没成交的暂不卖 = **事件那一分钟的价**(1 分钟线 ≤ 事件时刻最后一根收盘);"
            "当日收盘 / 次日 / 持有窗(第 5 个交易日)只经前向收益助手(复权比值 · 交易日历数日 · 停牌那一格空不顺延 · 次日一字 / 停牌 `o1_buyable=false` · "
            f"助手的 `gaps` 原样带出 · {_RULER} 起换尺,原为未复权收盘;ETF 读场内日线 `etf_daily_quotes`、未复权 · `gaps` 带 `adj: etf_unadjusted`);"
            "环境档两表是中证1000 指数收盘口径(量那天的市场,不是成交)。"
            " 单位:涨跌全是百分数(+0.44 = +0.44%)· 金额元 · `up_share` 占比小数。"
            " 返回:每张表带 `kind` · `basis`(口径一句)· `n`(样本量)· 分组读数(均值 / 中位 + 各自 n)· 明细 `rows`(≤120 行 · 读数按全部行算)·"
            " `why`(读不到的格是 None 且这里写原因 —— **None 不是 0**,别念成 0)。"
            " 🔴 读法:读数不是闸,只念不裁(DEC-226);n 小只念方向;要改规则写成提案交用户。"
        ),
    )
    def query_weekly_readings_tool(
        kind: str, as_of: str | None = None, days_back: int | None = None
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn

        if kind not in _wr.KINDS:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_weekly_readings_input",
                root_cause=f"kind 须 ∈ {' / '.join(_wr.KINDS)} · 收到 {kind!r}",
            )
        try:
            d = _date.fromisoformat(as_of) if as_of else today_cn()
        except ValueError as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_weekly_readings_input",
                root_cause=f"as_of parse failed (need YYYY-MM-DD): {e}",
            ) from e
        try:
            conn = psycopg.connect(_build_pg_conn_str())
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            conn.read_only = True
            out = _wr.read_weekly(conn, kind, as_of=d, days_back=days_back)
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation=f"query_weekly_readings[{kind}]",
                root_cause=f"SELECT failed: {e}",
            ) from e
        finally:
            conn.close()
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))

    from src.fetch import scorecards_cards as _scc

    @server.tool(
        name="query_scorecards",
        description=(
            "**记分读数读口**(派工单 E2 · DEC-341 · 只读 · 0-LLM)—— 🔴 **只是读数,不是开关**:这里的任何一格都不被任何闸 / 档位 / 仓位公式读;"
            "样本少就印 n 少;每个比率带分子分母与交易日数;没到期的格不是 0。周会 / 庭 / 执行官要「这把尺最近准不准」「哪本账赚没赚」读它。"
            " 块(`block` 选一 · 缺省全部):"
            + "".join(f" `{k}` = {v};" for k, v in _scc.SCORE_BLOCKS.items())
            + " 参数:`trade_date`(ISO · 缺省今天北京 · 取截至它最近一次算的那一版)· `block`(上面各块选一 · 缺省全部)·"
            " `window_td`(两窗 20 / 120 个交易日 · 缺省 20 · 滚动门槛不分窗)· `code`(6 位代码 · 只过滤三本账的买入笔与改写判定行)。"
            " 返回:`{trade_date, window_td, code, note, blocks:{块:{calc_date, rows, missing?, passes_by_book?, judgements?}}}` ——"
            " `missing` 非空 = 那一块还没有 / 读不到(写明原因 · 不是 0);`rows` 每行 = 表里一行(cells / horizons 是 JSON 原样)。"
            " 写方 = 作业 scorecards_eod(交易日 18:05)· 滚动门槛 20:30 · 读的是截到 trade_date 最近一版。"
        ),
    )
    # rule:score.four_scorecards
    def query_scorecards_tool(
        trade_date: str | None = None,
        block: str | None = None,
        window_td: int = 20,
        code: OptCode = None,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn

        if block is not None and block not in _scc.SCORE_BLOCKS:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_scorecards_input",
                root_cause=f"block 须 ∈ {' / '.join(_scc.SCORE_BLOCKS)} · 收到 {block!r}",
            )
        try:
            d = _date.fromisoformat(trade_date) if trade_date else today_cn()
        except ValueError as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="validate_scorecards_input",
                root_cause=f"trade_date parse failed (need YYYY-MM-DD): {e}",
            ) from e
        try:
            conn = psycopg.connect(_build_pg_conn_str())
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/holdings-read",
                operation="pg_connect",
                root_cause=f"PG connect failed: {e}",
            ) from e
        try:
            conn.read_only = True
            out = _scc.read_scorecards(conn, d, block=block, window_td=int(window_td), code=code)
        finally:
            conn.close()
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))

    # 🔴 `query_dossier_queue` MCP 注册已随 v6-C 退役摘除(2026-08-27 · AUDIT §8 B2):
    #   dossier_queue 队列制废除(存量切换清账 cancel · 拍板 #2),读口留着会让 LLM
    #   把恒空队列当活机制排班。**不是标记退役,是删除**(DEC-183 疫苗)。
    #   清账对账走 E 组脚本 SQL 直连;impl 暂留 dossier_tools.py 供其收尾用。


def build_holdings_read_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_holdings_read_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="holdings-read-mcp",
        instructions=(
            "DEC-067 Phase 1.3 持仓 + 候选池读取 MCP · LLM 在 Claude Code 会话内做 "
            "position-health-comprehensive 持仓监控时调用。 真核读 PG holdings + candidate_pool 表(0002 ship 真权威 "
            "schema)。 错误返回 ToolError 含三字段 [component] operation → root_cause(DEC-008)。"
        ),
    )
    register_holdings_read_tools(server)
    return server


def main() -> None:
    """stdio CLI entry · 跟既有 14 server 同款."""
    build_holdings_read_server().run("stdio")


if __name__ == "__main__":
    main()
