"""decisions 表 PG 访问层(B-3 第 3 批 · alembic 0005)

⚠️ DEC-023 钦定(2026-04-24)· 决策档案写入流程
- 真生产写入 = 用户在 Claude Desktop 跑 Skill 38/59 输出 → /save-decision → CLI → PG
- pydantic 验证 + Round 2 F2 硬门(confidence 1-10 / reasons ≥3 / falsification ≥50)
- 本模块 insert 是脚手架(B-3 第 3 批)· 真校验现走 record_decision MCP 5 闸门(DEC-065 · src/mcp_servers/record_decision.py)
- 改动需 RFC · 详见 docs/decisions/DEC-023-decision-archive-write.md

⚠️ DEC-046 D8.4 钦定 · 历史决策档案对照
- list_recent_by_code 是 D8.4 query_decisions_history 的真数据源
- 缺历史对照 = 用户直接打回(每个 Project Instructions hard-code D8.4)

模块定位:
- L-A9-08 解:Hook_10 连续盈利 helper 真 SQL(load_hook_10_consecutive_wins)
- DEC-046 D8.4 数据基础:近 6 月某 Project 决策摘要
- refresh_tn_returns.py(t1/t5/t20 + alpha 回填)
- 跟 src/db/actions.py / holdings.py / candidate_pool.py / traders.py 范式一致

设计取舍(防"凭感觉" · 防"提前抽象"):
- 单表 decisions + JSONB target_prices/benchmark_snapshot/sell_dimension_scores · 红线 2 不抽象
- 不加 UNIQUE(同股同日多决策合理 · 实盘买卖切换)
  ⚠️ **DEC-232(2026-09-18)**:同股同日多行**不是多笔观察** —— 胜率 / alpha / 校准 / 反思一律读视图
  `decision_observations`(`src/db/decision_observations.py`:五元键末版代表 + `rows_n`),本表按行读只用于
  「系统说过什么」的列表与按 id 取单条;守卫 `tests/unit/test_dec232_decision_observations.py`
- T+N alpha 字段 = decisions T+N alpha · 跟 actions T+N return 概念分离
- 数据 0 时所有 helper 返 [] / None · 不抛 · 不写时段判断(红线 9 + 哲学层第 8 条)

红线落实:
- 红线 9 · 数据 0 helper 返 [] · 真用后激活
- 红线 7 · 无 anthropic / openai · 纯 SQL
- 红线 2 · 不抽象 · 单表 + helper
"""

from __future__ import annotations

import datetime as _dt
import json
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session, transactional

logger = get_logger("db")


SYSTEM_ACTOR_SOURCES: tuple[str, ...] = ("scheduled_task",)
HUMAN_ACTOR_SOURCES: tuple[str, ...] = (
    "user_dialogue",
    "live_trading",
    "project_dialogue",
    "artifact_recorder",
)

# 归因纪律一句话(读工具 description 与报表页脚共用 · 改这里两处一起变)
ACTOR_ATTRIBUTION_NOTE = (
    "⚠️ **归因纪律**:本表混装两类主体。`actor='system'`(source=scheduled_task)= 系统的建议;"
    "`actor='owner'`(user_dialogue / live_trading / project_dialogue / artifact_recorder)"
    "= **用户本人的操作,不得计入系统表现评估**(胜率/校准/执行率/归因一律先按 actor 分流再统计)。"
    "`actor='unknown'` = 出现了未登记的 source,如实报出不要猜。"
)


def actor_sql(source_expr: str = "source") -> str:
    """渲染 `actor` 派生列 SQL(system / owner / unknown)· 与上方白名单同源.

    做成派生列而不是「让 LLM 自己看 source」是刻意的:**分流不能依赖记得**。
    """
    sys_vals = ", ".join(f"'{s}'" for s in SYSTEM_ACTOR_SOURCES)
    human_vals = ", ".join(f"'{s}'" for s in HUMAN_ACTOR_SOURCES)
    return (
        f"CASE WHEN {source_expr} IN ({sys_vals}) THEN 'system' "
        f"WHEN {source_expr} IN ({human_vals}) THEN 'owner' "
        f"ELSE 'unknown' END"
    )


# === enum 取值(0001 migration 钦定 · DEC-078 0023 加 4 · DEC-128 0074 加 conditional_buy)===
VALID_ACTION_TYPES_V1: tuple[str, ...] = (
    "buy",
    "sell",
    "reduce_30",
    "reduce_50",
    "residual",
    "clear",
    "hold",
    "switch",
    # DEC-078(0023 · 2026-05-23)· 融券/幽灵清理(历史欠账补齐 2026-06-12)
    "short_sell",
    "cover_short",
    "phantom_purge",
    # DEC-128 N4(0074 · 2026-06-12)· 条件买独立落库(不再折叠 buy)
    "conditional_buy",
)

# 跟 actions.VALID_TN_STATUSES_V1 一致
VALID_TN_STATUSES_V1: tuple[str, ...] = (
    "normal",
    "suspended",
    "limit_up",
    "limit_down",
    "delisted",
)


# ---------- 共享 helpers ----------


def _to_str(v: Any) -> str:
    return str(v) if v is not None else ""


def _to_iso(v: Any) -> str:
    if isinstance(v, _dt.datetime):
        return v.isoformat()
    if isinstance(v, _dt.date):
        return v.isoformat()
    if v is None:
        return ""
    return str(v)


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row_to_decision(row: dict) -> dict[str, Any]:
    """decisions 表一行 → dict"""
    return {
        "decision_id": _to_str(row.get("decision_id")),
        "decision_date": _to_iso(row.get("decision_date")),
        "stock_code": str(row.get("stock_code") or ""),
        "stock_name": str(row.get("stock_name") or ""),
        "action_type": str(row.get("action_type") or ""),
        "confidence": (int(c) if (c := row.get("confidence")) is not None else None),
        "reasons": [str(x) for x in (row.get("reasons") or [])],
        "falsification": str(row.get("falsification") or ""),
        "annualized_expected_return": _to_float(row.get("annualized_expected_return")),
        "target_prices": row.get("target_prices") or [],
        "benchmark_snapshot": row.get("benchmark_snapshot") or {},
        "sell_dimension_scores": row.get("sell_dimension_scores") or {},
        "decision_score": _to_float(row.get("decision_score")),
        "financing_net_return": _to_float(row.get("financing_net_return")),
        "position_before": _to_float(row.get("position_before")),
        "position_after": _to_float(row.get("position_after")),
        "account_snapshot": _to_float(row.get("account_snapshot")),
        "t1_return": _to_float(row.get("t1_return")),
        "t5_return": _to_float(row.get("t5_return")),
        "t20_return": _to_float(row.get("t20_return")),
        "t1_alpha": _to_float(row.get("t1_alpha")),
        "t5_alpha": _to_float(row.get("t5_alpha")),
        "t20_alpha": _to_float(row.get("t20_alpha")),
        "created_at": _to_iso(row.get("created_at")),
    }


# ---------- 只读查询 ----------


def list_recent_by_code(code: str, days: int = 180) -> list[dict[str, Any]]:
    """近 N 天某股的决策档案 · DEC-046 D8.4 历史决策对照 数据源

    给 MCP query_decisions_history(C-2 阶段)+ 周复盘 + 月度反偷懒审计用
    数据 0 时返 [] · 红线 9 + feedback_no_tail_observe_in_production
    """
    if not code:
        return []
    days = max(1, min(int(days), 730))  # 上限 2 年
    cutoff = _dt.datetime.now(_dt.UTC) - _dt.timedelta(days=days)
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
                SELECT
                    d.decision_id, d.decision_date, d.stock_code,
                    d.action_type, d.confidence, d.reasons, d.falsification,
                    d.annualized_expected_return, d.target_prices, d.benchmark_snapshot,
                    d.sell_dimension_scores, d.decision_score, d.financing_net_return,
                    d.position_before, d.position_after, d.account_snapshot,
                    d.t1_return, d.t5_return, d.t20_return,
                    d.t1_alpha, d.t5_alpha, d.t20_alpha, d.created_at,
                    s.name AS stock_name
                FROM decisions d
                LEFT JOIN stocks s ON d.stock_code = s.code
                WHERE d.stock_code = %s AND d.decision_date >= %s
                ORDER BY d.decision_date DESC
                """,
                (code, cutoff),
            ) as cur,
        ):
            return [_row_to_decision(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"decisions.list_recent_by_code failed · {type(e).__name__}: {e}")
        return []


def list_recent_by_action_type(
    action_type: str,
    days: int = 90,
) -> list[dict[str, Any]]:
    """近 N 天某 action_type 的所有决策 · 给 Skill 50 月度反偷懒审计用"""
    if action_type not in VALID_ACTION_TYPES_V1:
        return []
    days = max(1, min(int(days), 730))
    cutoff = _dt.datetime.now(_dt.UTC) - _dt.timedelta(days=days)
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
                SELECT
                    d.decision_id, d.decision_date, d.stock_code,
                    d.action_type, d.confidence, d.reasons, d.falsification,
                    d.annualized_expected_return, d.target_prices, d.benchmark_snapshot,
                    d.sell_dimension_scores, d.decision_score, d.financing_net_return,
                    d.position_before, d.position_after, d.account_snapshot,
                    d.t1_return, d.t5_return, d.t20_return,
                    d.t1_alpha, d.t5_alpha, d.t20_alpha, d.created_at,
                    s.name AS stock_name
                FROM decisions d
                LEFT JOIN stocks s ON d.stock_code = s.code
                WHERE d.action_type = %s AND d.decision_date >= %s
                ORDER BY d.decision_date DESC
                """,
                (action_type, cutoff),
            ) as cur,
        ):
            return [_row_to_decision(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"decisions.list_recent_by_action_type failed · {type(e).__name__}: {e}")
        return []


def list_at_t_offsets(
    offsets: tuple[int, ...] = (1, 3, 10, 30),
) -> list[dict[str, Any]]:
    """Hook_32 交易后复盘 · 找 decision_date 距今 N 天的决策(主方案 line 1016 钦定 T+1/T+3/T+10/T+30)

    主方案 line 1018 钦定:T+1 是 A 股小盘股 + 游资打法的关键反馈点(首板/二板/业绩追买)

    返回每条 decision 加 days_since 字段(1 / 3 / 10 / 30)· 给 Hook_32 推阶段复盘提醒
    数据 0 时返 [] · L-B3-13 等用户真用 Skill 38/59 后激活
    """
    if not offsets:
        return []
    today = today_cn()  # DEC-065 砍 Hook · UTC+8 工具沿用 src/core/time_utils.py(原 DEC-047 D-5)· 北京交易日(原 UTC date 凌晨 0-7:59 会偏 1 天)
    target_dates = [today - _dt.timedelta(days=int(n)) for n in offsets]
    offset_by_date = {today - _dt.timedelta(days=int(n)): int(n) for n in offsets}
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
                SELECT
                    d.decision_id, d.decision_date, d.stock_code,
                    d.action_type, d.confidence, d.reasons, d.falsification,
                    d.annualized_expected_return, d.target_prices, d.benchmark_snapshot,
                    d.sell_dimension_scores, d.decision_score, d.financing_net_return,
                    d.position_before, d.position_after, d.account_snapshot,
                    d.t1_return, d.t5_return, d.t20_return,
                    d.t1_alpha, d.t5_alpha, d.t20_alpha, d.created_at,
                    s.name AS stock_name
                FROM decisions d
                LEFT JOIN stocks s ON d.stock_code = s.code
                WHERE d.decision_date::date = ANY(%s)
                ORDER BY d.decision_date DESC
                """,
                (target_dates,),
            ) as cur,
        ):
            rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"decisions.list_at_t_offsets failed · {type(e).__name__}: {e}")
        return []

    out: list[dict[str, Any]] = []
    for row in rows:
        rec = _row_to_decision(cast(dict, row))
        # 把 decision_date 字符串拆 → date 算 days_since
        try:
            d_iso = str(rec.get("decision_date") or "")
            d_obj = _dt.datetime.fromisoformat(d_iso).date() if d_iso else None
        except (ValueError, TypeError):
            d_obj = None
        if d_obj is not None and d_obj in offset_by_date:
            rec["days_since"] = offset_by_date[d_obj]
        else:
            # 兜底:date 解析失败 · 跳过(防 hook 误推)
            continue
        out.append(rec)
    return out


def find_unfilled_tn_pending(
    tn_field: str,
    lookback_days: int = 30,
) -> list[dict[str, Any]]:
    """T+N 待回填 decisions · 给 refresh_tn_returns.py 用

    decisions T+N 算法跟 actions 略不同:
    - decisions.t1_return / t5_return / t20_return 是 decision_date 后 N 个交易日的回报
    - decisions.t1_alpha / t5_alpha / t20_alpha 是相对 benchmark(沪深300)的超额回报

    tn_field: 't1' / 't5' / 't20'
    返回 list[dict] · 含 decision_id / decision_date / stock_code
    """
    if tn_field not in ("t1", "t5", "t20"):
        raise ValueError(f"tn_field 必须 in ('t1','t5','t20') · got {tn_field!r}")
    lookback_days = max(1, min(int(lookback_days), 365))
    cutoff = _dt.datetime.now(_dt.UTC) - _dt.timedelta(days=lookback_days)
    return_col = f"{tn_field}_return"
    alpha_col = f"{tn_field}_alpha"
    try:
        with db_session() as conn:
            sql = f"""
                SELECT decision_id, decision_date, stock_code
                FROM decisions
                WHERE decision_date >= %s
                  AND ({return_col} IS NULL OR {alpha_col} IS NULL)
                ORDER BY decision_date DESC
            """  # noqa: S608  -- return_col/alpha_col 走白名单 tn_field
            with conn.execute(sql, (cutoff,)) as cur:
                return [
                    {
                        "decision_id": _to_str(cast(dict, r).get("decision_id")),
                        "decision_date": _to_iso(cast(dict, r).get("decision_date")),
                        "stock_code": str(cast(dict, r).get("stock_code") or ""),
                    }
                    for r in cur.fetchall()
                ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"decisions.find_unfilled_tn_pending failed · {type(e).__name__}: {e}")
        return []


def find_unfilled_realize_pending(lookback_days: int = 60) -> list[dict[str, Any]]:
    """到期日 alpha 待回填 decisions · 给 `tn_returns_backfill` 用(PLAN 7.1 · 迁移 0220).

    ## 为什么不塞进 `find_unfilled_tn_pending` 的白名单

    `t1/t5/t20` 是**固定窗**:窗长写在 `TN_FIELD_DAYS` 这个 dict 里,全表同一个数。
    `realize_alpha` 是**逐笔窗**:窗长是每一行自己的 `realize_window_td`
    (DEC-203 起买入必填 · DEC-214 起 ≤10 · DEC-289 P6 起是默认先验 · 可按推翻协议推翻)。
    ⇒ 它进不了那个 dict 循环,硬塞会让「按窗取列名」的白名单机制失去意义。

    ## 两个筛选条件都是必要的,而且第二个容易被当成缺陷

    · `realize_window_td IS NOT NULL` —— DEC-203 之前的历史行没有承诺窗,
      **对它们本列恒 NULL 是预期不是缺陷**(0220 列注释里也写了这一句)。
    · `realize_return IS NULL OR realize_alpha IS NULL` —— 与 tn 侧同款「成对判空」,
      支撑「先填 ret、benchmark 到位后自愈补 alpha」那套解耦(`tn_returns_backfill:126-135`)。

    ⚠️ **本函数不判到期**:是否已过 `realize_window_td` 个交易日要查交易日历,
    留给回填侧(它本来就持有 `daily_quotes` 的交易日序列)。这里多返一个 `realize_window_td`
    就是为了让调用方能判。

    返回 list[dict] · 含 decision_id / decision_date / stock_code / realize_window_td。
    """
    lookback_days = max(1, min(int(lookback_days), 365))
    cutoff = _dt.datetime.now(_dt.UTC) - _dt.timedelta(days=lookback_days)
    try:
        with db_session() as conn:
            sql = """
                SELECT decision_id, decision_date, stock_code, realize_window_td
                FROM decisions
                WHERE decision_date >= %s
                  AND realize_window_td IS NOT NULL
                  AND (realize_return IS NULL OR realize_alpha IS NULL)
                ORDER BY decision_date DESC
            """
            with conn.execute(sql, (cutoff,)) as cur:
                return [
                    {
                        "decision_id": _to_str(cast(dict, r).get("decision_id")),
                        "decision_date": _to_iso(cast(dict, r).get("decision_date")),
                        "stock_code": str(cast(dict, r).get("stock_code") or ""),
                        "realize_window_td": int(cast(dict, r).get("realize_window_td") or 0),
                    }
                    for r in cur.fetchall()
                ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"decisions.find_unfilled_realize_pending failed · {type(e).__name__}: {e}")
        return []


def get(decision_id: str) -> dict[str, Any] | None:
    """单 decision 查询(给 D8.4 个案对照用)"""
    if not decision_id or not decision_id.strip():
        return None
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
                SELECT
                    d.decision_id, d.decision_date, d.stock_code,
                    d.action_type, d.confidence, d.reasons, d.falsification,
                    d.annualized_expected_return, d.target_prices, d.benchmark_snapshot,
                    d.sell_dimension_scores, d.decision_score, d.financing_net_return,
                    d.position_before, d.position_after, d.account_snapshot,
                    d.t1_return, d.t5_return, d.t20_return,
                    d.t1_alpha, d.t5_alpha, d.t20_alpha, d.created_at,
                    s.name AS stock_name
                FROM decisions d
                LEFT JOIN stocks s ON d.stock_code = s.code
                WHERE d.decision_id = %s
                """,
                (decision_id,),
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _row_to_decision(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"decisions.get({decision_id}) failed · {type(e).__name__}: {e}")
        return None


# ---------- 写入(脚手架 · 真校验现走 record_decision MCP 5 闸门 · DEC-065)----------


# DEC-075 NEW(2026-05-21)· candidate_source 真核 enum · 跟 candidate_pool.source 对齐
# ⚠️ DEC-085 v8 扩 4→8(2026-05-30 审计治本)· DEC-112 批5.5 扩 8→9 加 industry_chain(2026-06-03)
#    与 record_decision.CandidateSourceLiteral + candidate_pool._VALID_SOURCES +
#    holdings_read.CandidateSourceLiteral + PG ck_decisions_candidate_source(0028→0044→0075→0087)
#    五层对齐(test_candidate_source_alignment 守护 · N3 治本 2026-06-24 文案五层化)
VALID_CANDIDATE_SOURCES_V1: tuple[str, ...] = (
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    # DEC-085 v8 4 早期发现 source
    "r1_early",
    "sunday_briefing",
    "narrative_radar",
    "earnings_pivot",
    # DEC-112 批5.5 · 产业方向扫链(五层对齐 + migration 0044)
    "industry_chain",
    # DEC-128 A3 · r1_leader 龙头通道(五层对齐 + migration 0075)
    "leader_channel",
    # DEC-150 · 盘中催化打板候选/决策来源(五层对齐 + migration 0087)
    "intraday_catalyst",
    # DEC-158 C4 · 池外脚印高分自动发现通道(五层对齐 + migration 0091)
    "footprint_discovery",
    # DEC-233 · 市场主线龙头与卡位票 = 候选面第一项(五层对齐 + migration 0256 · `#749` ① · 2026-09-23 全量 pytest 抓到本层漏改)
    "market_mainline",
)


@transactional(operation="decisions_insert")
def insert(
    conn: psycopg.Connection[Any],
    *,
    stock_code: str,
    action_type: str,
    decision_date: _dt.datetime | None = None,
    confidence: int | None = None,
    reasons: list[str] | None = None,
    falsification: str | None = None,
    annualized_expected_return: float | None = None,
    target_prices: list[dict[str, Any]] | None = None,
    benchmark_snapshot: dict[str, Any] | None = None,
    sell_dimension_scores: dict[str, Any] | None = None,
    decision_score: float | None = None,
    financing_net_return: float | None = None,
    position_before: float | None = None,
    position_after: float | None = None,
    account_snapshot: float | None = None,
    # DEC-075 NEW(2026-05-21)· lineage 三列(alembic 0020 加)
    task_id: str | None = None,
    candidate_source: str | None = None,
    parent_decision_id: str | None = None,
) -> str:
    """decisions 写入(脚手架)· 真校验现走 record_decision MCP 5 闸门(DEC-065 · 取代 DEC-023 save.py)

    本批不强校验 confidence/reasons/falsification(等 C-2 Skill + DEC-023 真用)
    但保留基础校验:stock_code 不空 + action_type ∈ enum + confidence 1-10(若给)

    DEC-075 P0-5b NEW 2026-05-21:
    - task_id 可选(如 'r4_consensus_round_1' / 'morning_strategy' · lineage query 走此列)
    - candidate_source 可选(4 enum · 跟 candidate_pool 对齐)
    - parent_decision_id 可选(UUID 字符串 · FK self · 上游决策追溯)

    返回:decision_id(UUID 字符串)
    """
    if not stock_code:
        raise ValueError("stock_code 不允许空")
    if action_type not in VALID_ACTION_TYPES_V1:
        raise ValueError(f"action_type 必须 in {VALID_ACTION_TYPES_V1} · got {action_type!r}")
    if confidence is not None and not 1 <= confidence <= 10:
        raise ValueError(f"confidence 必须 1-10 · got {confidence}")
    # DEC-075 candidate_source enum check(NULL allowed · 否则必 4 类之一)
    if candidate_source is not None and candidate_source not in VALID_CANDIDATE_SOURCES_V1:
        raise ValueError(
            f"candidate_source 必须 in {VALID_CANDIDATE_SOURCES_V1} or None · "
            f"got {candidate_source!r}"
        )

    decision_date = decision_date or _dt.datetime.now(_dt.UTC)

    # JSONB 字段:None → NULL · 否则 dump
    target_prices_json = json.dumps(target_prices, ensure_ascii=False) if target_prices else None
    benchmark_json = (
        json.dumps(benchmark_snapshot, ensure_ascii=False) if benchmark_snapshot else None
    )
    sell_dim_json = (
        json.dumps(sell_dimension_scores, ensure_ascii=False) if sell_dimension_scores else None
    )

    sql = """
        INSERT INTO decisions (
            decision_date, stock_code, action_type, confidence,
            reasons, falsification, annualized_expected_return,
            target_prices, benchmark_snapshot,
            sell_dimension_scores, decision_score, financing_net_return,
            position_before, position_after, account_snapshot,
            task_id, candidate_source, parent_decision_id
        ) VALUES (
            %(decision_date)s, %(stock_code)s, %(action_type)s, %(confidence)s,
            %(reasons)s, %(falsification)s, %(annualized_expected_return)s,
            %(target_prices)s::jsonb, %(benchmark_snapshot)s::jsonb,
            %(sell_dimension_scores)s::jsonb, %(decision_score)s,
            %(financing_net_return)s,
            %(position_before)s, %(position_after)s, %(account_snapshot)s,
            %(task_id)s, %(candidate_source)s, %(parent_decision_id)s::uuid
        )
        RETURNING decision_id
    """
    params = {
        "decision_date": decision_date,
        "stock_code": stock_code,
        "action_type": action_type,
        "confidence": confidence,
        "reasons": reasons or [],
        "falsification": falsification,
        "annualized_expected_return": annualized_expected_return,
        "target_prices": target_prices_json,
        "benchmark_snapshot": benchmark_json,
        "sell_dimension_scores": sell_dim_json,
        "decision_score": decision_score,
        "financing_net_return": financing_net_return,
        "position_before": position_before,
        "position_after": position_after,
        "account_snapshot": account_snapshot,
        # DEC-075 NEW(2026-05-21)
        "task_id": task_id,
        "candidate_source": candidate_source,
        "parent_decision_id": parent_decision_id,
    }
    with conn.execute(sql, params) as cur:
        row = cur.fetchone()
        if row is None:
            raise RuntimeError("decisions.insert · INSERT RETURNING 未返回 decision_id")
        return _to_str(cast(dict, row).get("decision_id"))


@transactional(operation="decisions_update_tn")
def update_tn(
    conn: psycopg.Connection[Any],
    decision_id: str,
    *,
    tn_field: str,
    tn_return: float | None,
    tn_alpha: float | None,
) -> int:
    """更新单条 decisions 的 T+N 字段 · 给 refresh_tn_returns.py 用

    decisions 没有 tn_status 字段(0001 schema)· 只有 tn_return + tn_alpha
    返回:UPDATE 影响行数
    """
    if tn_field not in ("t1", "t5", "t20"):
        raise ValueError(f"tn_field 必须 in ('t1','t5','t20') · got {tn_field!r}")
    return_col = f"{tn_field}_return"
    alpha_col = f"{tn_field}_alpha"
    sql = f"""
        UPDATE decisions
        SET {return_col} = %s, {alpha_col} = %s
        WHERE decision_id = %s
    """  # noqa: S608  -- 列名走白名单
    cur = conn.execute(sql, (tn_return, tn_alpha, decision_id))
    return cur.rowcount


@transactional(operation="decisions_update_realize_alpha")
def update_realize_alpha(
    conn: psycopg.Connection[Any],
    decision_id: str,
    *,
    realize_return: float | None,
    realize_alpha: float | None,
) -> int:
    """更新单条 decisions 的到期日尺(PLAN 7.1 · 迁移 0220)· 返 UPDATE 影响行数.

    与 `update_tn` 的区别只有一个:**列名是固定的,不用白名单拼接** ——
    因为逐笔窗体现在 `realize_window_td` 的值上,不体现在列名上。
    (`update_tn` 要拼 `f"{tn_field}_return"`,所以才需要那道白名单防注入。)
    """
    cur = conn.execute(
        "UPDATE decisions SET realize_return = %s, realize_alpha = %s WHERE decision_id = %s",
        (realize_return, realize_alpha, decision_id),
    )
    return cur.rowcount


def update_similar_win_rate(
    conn: psycopg.Connection[Any],
    decision_id: str,
    similar_win_rate: float | None,
    *,
    overwrite: bool = False,
) -> int:
    """回填 decisions.similar_win_rate · 学习闭环证伪仪器确定性写(DEC-109 Phase 5 · F-01)

    similar_win_rate = 该决策所属分层【决策日之前】的历史胜率(概率 [0,1] · point-in-time
    防 look-ahead)· 由 winrate_strata EOD job 回填(闭环权威 · 一致性)。

    overwrite=False(默认):仅当列为 NULL 时写(COALESCE · 不覆盖 LLM via record_decision 已传值
    或上次回填值 · 幂等)· overwrite=True:强制覆盖(重算口径变更时用)。
    similar_win_rate=None → 不写(返 0)· 范围 [0,1] 校验(超界抛 ValueError)。
    返回:UPDATE 影响行数
    """
    if similar_win_rate is None:
        return 0
    if not 0.0 <= float(similar_win_rate) <= 1.0:
        raise ValueError(f"similar_win_rate 必须 ∈ [0,1] 概率 · got {similar_win_rate!r}")
    if overwrite:
        sql = "UPDATE decisions SET similar_win_rate = %s WHERE decision_id = %s"
        cur = conn.execute(sql, (float(similar_win_rate), decision_id))
    else:
        sql = (
            "UPDATE decisions SET similar_win_rate = %s "
            "WHERE decision_id = %s AND similar_win_rate IS NULL"
        )
        cur = conn.execute(sql, (float(similar_win_rate), decision_id))
    return cur.rowcount


__all__ = [
    "VALID_ACTION_TYPES_V1",
    "VALID_CANDIDATE_SOURCES_V1",
    "VALID_TN_STATUSES_V1",
    "_row_to_decision",
    "find_unfilled_realize_pending",  # PLAN 7.1 · 到期日尺(逐笔窗)
    "find_unfilled_tn_pending",
    "get",
    "insert",
    "list_at_t_offsets",
    "list_recent_by_action_type",
    "list_recent_by_code",
    "update_realize_alpha",  # PLAN 7.1 · 到期日尺(逐笔窗)
    "update_similar_win_rate",
    "update_tn",
]
