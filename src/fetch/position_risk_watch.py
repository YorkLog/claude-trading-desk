"""DEC-109 Phase 4 · 持仓风险/时间止损 EOD 扫描(漏斗3 双闸砍仓兜底 · 代码层 enforce · 0 LLM)

北极星纪律硬化:防「轻仓变重仓套牢」(头号死法)。
🔴 2026-10-18(审计 E-4 ·用户拍板):分支① 持有 60 天由(略)降为**持有天数读数**(DEC-289 P5「持有不挂日历」)——
照算照落 `data_layer.ambush_age_hits`,证据包单印一行「持有天数读数 · 不是风险触发」,不进命中码、不当风险旗。
机器每个交易日 EOD 真扫 3 条触发 → 写 intraday_analysis → 早盘 evening 07:30 读出折进当日卡。
**代码层 enforce = 机器兜底不靠 LLM 自觉**(DEC-107 血泪:evening 被 token 截断会漏查)。

## 范式

missed_opportunity_watch(intel_jobs.py:5910 · EOD 22:30 纯 SQL → intraday_analysis → evening Phase 0.5 读)
完全同构。本 job EOD 22:45 · category='anomaly' · 送达=只进早盘卡(用户2026-06-02 拍板)。

## 3 触发分支(用户2026-06-02 锁定)

- ① 持仓 60 天兜底(age-based · catalysts 6/417 太稀疏 + position_role 当时 0 写方(2026-11-24 写口入参已退役 · DEC-340)→ 退用持有天数)
  · 语义=**重审 thesis/催化 提醒 · 非自动卖 · 人在环中**(哲学1)· 对所有 active 持仓
- ② 方向时间止损到期(active_directions.time_stop_date < today AND status='active')
  · 当前表空 → 优雅降级 0 报 · 首个周日 weekly_review 写 time_stop_date 后真生效(L7)
- ③ 收盘跌破止损位(生效止损 = 在场卖出侧 below 保护腿 · 没有才退最近决策 stop_loss_trigger · 10-18 审计 E-3 附 · close < 生效止损)
  · target_prices freeform 不机械(决策2-B)→ target 完全留 LLM 估值尺子 · 本 job 只比 stop_loss

## 红线/降级(L6 诚实)

- 红线 7:0 anthropic/openai · 纯 SQL + 纯算术 · 红线 9:不静默(无催化兜底 ping 提醒)
- L6:某持仓缺 EOD 报价 → 跳过该股价格止损 + 计入 degraded.missing_quote_codes(诚实标·不静默假阴性)
  · active_directions 空 = 合法 0 方向(不抛错)· DB 错传播(scheduler 记 job_fail · 不裸吞)
- 名称走 stocks.name(铁律12 · holdings.name 可能 NULL · 不凭训练数据)

⚠️ DEC-109 Phase 4 钦定(2026-06-02 ·用户拍板 60天/target留LLM/只进早盘卡)
详见 docs/decisions/DEC-109-*.md + docs/proposals/PHASE4_DISCIPLINE_HARDENING_DESIGN_2026-06-02.md
"""

from __future__ import annotations

from datetime import date as date_type
from decimal import Decimal
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.holdings import exposure_map as _exposure_map  # DEC-215 §1.3 · 真占比一处收口
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("rule_engine")

# DEC-109 Phase 4 ·用户钦定 60 自然日(2月无催化兜底 age ping · 实现层阈值可调)
AMBUSH_AGE_THRESHOLD_DAYS = 60

# ── Branch ③ · 收盘跌破止损位(name 走 stocks 铁律12)──
_STOP_LOSS_SQL = """
    WITH latest_dec AS (
        SELECT DISTINCT ON (stock_code) stock_code, stop_loss_trigger, decision_date
        FROM decisions
        WHERE stop_loss_trigger IS NOT NULL
        ORDER BY stock_code, decision_date DESC
    ),
    eod AS (
        -- 仅取新鲜报价(≤7 天)· 停牌/漏抓的旧价不参与止损比对(防 stale 假阳性 · code-review HIGH 治本)
        SELECT DISTINCT ON (code) code, close, trade_date
        FROM daily_quotes
        WHERE trade_date >= %(today)s::date - INTERVAL '7 days'
        ORDER BY code, trade_date DESC
    ),
    -- 🔴 2026-10-18(审计 E-3 附):生效止损 = 在场卖出侧 below 保护腿(最先响的那条 = 价最高)· 没有才退决策止损。
    --    DEC-291 起(写口改写那一半 DEC-338 已退役)庭 / 执行官写的止损窄于 A 类下限会被改写成下限价落腿,而决策行仍是原值(10-18 现查 XXXXXX 决策 7.89 vs
    --    保护腿 7.58 · XXXXXX 284.69 vs 279.67)⇒ 拿决策值比收盘会在两价之间报「止损位命中」而保护腿根本没响
    guard AS (
        SELECT code, max(value) AS leg_stop
        FROM trigger_ledger
        WHERE arm_side = 'sell' AND trigger_type = 'below' AND status IN ('armed', 'pending_arm')
        GROUP BY code
    )
    SELECT h.code,
           COALESCE(s.name, h.name, h.code) AS name,
           COALESCE(g.leg_stop, ld.stop_loss_trigger) AS stop_loss_trigger,
           ld.stop_loss_trigger AS decision_stop,
           g.leg_stop,
           e.close,
           h.cost_price,
           e.trade_date,
           CASE WHEN h.cost_price > 0
                THEN ROUND(((e.close / h.cost_price) - 1) * 100, 2)
                ELSE NULL END AS pnl_pct
    FROM holdings h
    JOIN latest_dec ld ON ld.stock_code = h.code  -- INNER:无止损决策的持仓不做价格止损(设计·age 兜底仍覆盖)
    JOIN eod e ON e.code = h.code                 -- INNER:无新鲜报价 → 不比对 · 落 missing_quote 诚实标(L6)
    LEFT JOIN guard g ON g.code = h.code
    LEFT JOIN stocks s ON s.code = h.code
    WHERE h.closed_at IS NULL
      -- DEC-132 Phase 1.5 · 止损只扫系统建议仓(is_system_managed=true · 不骚扰外部/自主账户)
      AND h.account_id IN (SELECT account_id FROM accounts WHERE is_system_managed = true)
      AND e.close < COALESCE(g.leg_stop, ld.stop_loss_trigger)
    ORDER BY h.code
"""

# ── Branch ② · 方向时间止损到期 ──
_TIME_STOP_SQL = """
    SELECT direction_key, direction_name, time_stop_date, thesis, weight
    FROM active_directions
    -- DEC-132 Phase 1.5 · active_directions 是 board-level 方向(无 account_id 列)· 故意不按账户过滤
    WHERE status = 'active'
      AND time_stop_date IS NOT NULL
      AND time_stop_date < %(today)s
    ORDER BY time_stop_date
"""

_AMBUSH_AGE_SQL = """
    SELECT h.code,
           COALESCE(s.name, h.name, h.code) AS name,
           COALESCE(h.cycle_opened_at, h.first_added_at) AS first_added_at,
           (%(today)s::date - COALESCE(h.cycle_opened_at, h.first_added_at)::date) AS held_days,
           -- 🔴 DEC-215 §1.3 / PLAN 6.6:**不再直接读 raw 意图列当占比**。
           --   真占比由 `holdings.exposure_map()` 在 python 侧补(派生只在 `active_exposure` 一处)。
           h.last_buy_date
    FROM holdings h
    LEFT JOIN stocks s ON s.code = h.code
    WHERE h.closed_at IS NULL
      -- DEC-132 Phase 1.5 · 仅系统建议仓(is_system_managed=true)
      AND h.account_id IN (SELECT account_id FROM accounts WHERE is_system_managed = true)
      AND (%(today)s::date - COALESCE(h.cycle_opened_at, h.first_added_at)::date) >= %(threshold)s
    ORDER BY held_days DESC
"""

_T1_HARD_STOP_PCT = -4.0
_T1_DISPOSITION_DAYS = 3

_T1_DISCIPLINE_SQL = """
    WITH eod AS (
        SELECT DISTINCT ON (code) code, close, trade_date
        FROM daily_quotes
        WHERE trade_date >= %(today)s::date - INTERVAL '7 days'
        ORDER BY code, trade_date DESC
    )
    SELECT h.code,
           COALESCE(s.name, h.name, h.code) AS name,
           h.holding_horizon,
           COALESCE(h.cycle_opened_at, h.first_added_at) AS first_added_at,
           (%(today)s::date - COALESCE(h.cycle_opened_at, h.first_added_at)::date) AS held_days,
           h.cost_price,
           e.close,
           CASE WHEN h.cost_price > 0
                THEN ROUND(((e.close / h.cost_price) - 1) * 100, 2)
                ELSE NULL END AS pnl_pct,
           ((%(today)s::date - COALESCE(h.cycle_opened_at, h.first_added_at)::date) >= %(t3_days)s) AS t3_due,
           (h.cost_price > 0 AND e.close IS NOT NULL
            AND ((e.close / h.cost_price) - 1) * 100 <= %(hard_stop)s) AS hard_stop_hit
    FROM holdings h
    LEFT JOIN stocks s ON s.code = h.code
    LEFT JOIN eod e ON e.code = h.code
    WHERE h.closed_at IS NULL
      -- DEC-132 Phase 1.5 · 仅系统建议仓(is_system_managed=true)
      AND h.account_id IN (SELECT account_id FROM accounts WHERE is_system_managed = true)
      AND h.holding_horizon = 't1'
      AND (
          (%(today)s::date - COALESCE(h.cycle_opened_at, h.first_added_at)::date) >= %(t3_days)s
          OR (h.cost_price > 0 AND e.close IS NOT NULL
              AND ((e.close / h.cost_price) - 1) * 100 <= %(hard_stop)s)
      )
    ORDER BY h.code
"""

# ── 降级诚实:有止损参考但缺【新鲜】EOD 报价的持仓(无法核对价格止损 · L6 不静默假阴性)──
# 新鲜 = ≤7 天(与 _STOP_LOSS_SQL eod 同窗)· 停牌/漏抓的 stale 价也归此(诚实"无法核对"非伪造无风险)
_MISSING_QUOTE_SQL = """
    WITH latest_dec AS (
        SELECT DISTINCT ON (stock_code) stock_code
        FROM decisions
        WHERE stop_loss_trigger IS NOT NULL
        ORDER BY stock_code, decision_date DESC
    ),
    eod AS (
        SELECT DISTINCT ON (code) code FROM daily_quotes
        WHERE trade_date >= %(today)s::date - INTERVAL '7 days'
        ORDER BY code, trade_date DESC
    )
    SELECT h.code
    FROM holdings h
    JOIN latest_dec ld ON ld.stock_code = h.code
    LEFT JOIN eod e ON e.code = h.code
    WHERE h.closed_at IS NULL AND e.code IS NULL
      -- DEC-132 Phase 1.5 · 仅系统建议仓(is_system_managed=true)
      AND h.account_id IN (SELECT account_id FROM accounts WHERE is_system_managed = true)
    ORDER BY h.code
"""


def _json_safe(value: Any) -> Any:
    """Decimal → float · date → isoformat · 其余原样(Jsonb json.dumps 不识 Decimal/date)"""
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):  # date / datetime
        return value.isoformat()
    return value


def _rows_json_safe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: _json_safe(v) for k, v in row.items()} for row in rows]


def detect_position_risk(
    today: date_type,
    threshold_days: int = AMBUSH_AGE_THRESHOLD_DAYS,
) -> dict[str, Any]:
    """扫 3 条触发 + 降级证据 · 纯 SQL · 1 事务取齐(L6:DB 错传播不裸吞)"""
    # REPEATABLE READ:5 个只读查询取一致快照(防跨查询漂移 · code-review MEDIUM)· EOD 静默窗本就低风险
    with db_session(isolation="REPEATABLE READ") as conn:
        # DEC-132 Phase 1.5 · total_active 仅计系统建议仓(与各分支扫描口径一致)
        _ha = conn.execute(
            "SELECT COUNT(*) AS n FROM holdings h WHERE h.closed_at IS NULL "
            "AND h.account_id IN (SELECT account_id FROM accounts WHERE is_system_managed = true)"
        ).fetchone()
        total_active = int(_ha["n"]) if _ha else 0
        _da = conn.execute(
            "SELECT COUNT(*) AS n FROM active_directions WHERE status='active'"
        ).fetchone()
        active_dir_total = int(_da["n"]) if _da else 0
        stop_loss_hits = [
            dict(r) for r in conn.execute(_STOP_LOSS_SQL, {"today": today}).fetchall()
        ]
        time_stop_hits = [
            dict(r) for r in conn.execute(_TIME_STOP_SQL, {"today": today}).fetchall()
        ]
        ambush_age_hits = [
            dict(r)
            for r in conn.execute(
                _AMBUSH_AGE_SQL, {"today": today, "threshold": threshold_days}
            ).fetchall()
        ]
        # DEC-215 §1.3 / PLAN 6.6 · 补真占比(派生)· 逐行带 `basis`,算不出的行显 `?` 不冒充真值
        _expo = _exposure_map()
        for _r in ambush_age_hits:
            _e = _expo.get(str(_r["code"])) or {}
            _r["exposure_pct"] = _e.get("exposure_pct")
            _r["exposure_basis"] = _e.get("basis")
        # DEC-128 L1 · Branch ④ t1 轨纪律(T+3 强制处置 + 硬止损兜底 · 分轨止损核心)
        t1_discipline_hits = [
            dict(r)
            for r in conn.execute(
                _T1_DISCIPLINE_SQL,
                {
                    "today": today,
                    "t3_days": _T1_DISPOSITION_DAYS,
                    "hard_stop": _T1_HARD_STOP_PCT,
                },
            ).fetchall()
        ]
        missing_quote_codes = [
            r["code"] for r in conn.execute(_MISSING_QUOTE_SQL, {"today": today}).fetchall()
        ]

    return {
        "scan_date": today.isoformat(),
        "ambush_age_threshold_days": threshold_days,
        "total_active_holdings": int(total_active),
        "stop_loss_hits": _rows_json_safe(stop_loss_hits),
        "time_stop_hits": _rows_json_safe(time_stop_hits),
        "ambush_age_hits": _rows_json_safe(ambush_age_hits),
        "t1_discipline_hits": _rows_json_safe(t1_discipline_hits),
        "stop_loss_count": len(stop_loss_hits),
        "time_stop_count": len(time_stop_hits),
        "ambush_age_count": len(ambush_age_hits),
        "t1_discipline_count": len(t1_discipline_hits),
        "degraded": {
            "missing_quote_codes": missing_quote_codes,
            "active_directions_total": int(active_dir_total),
            "active_directions_empty": active_dir_total == 0,
        },
    }


def _write_position_risk_pg(today: date_type, detection: dict[str, Any]) -> int:
    """写 intraday_analysis 一行 · task_id='position_risk_watch' · category='anomaly' · 三层 JSONB

    送达=只进早盘卡(用户拍板)· evening 07:30 Phase 0.x 经 query_intraday(task_id='position_risk_watch') 读。
    intraday_analysis 即代码层审计留痕(每 EOD 一行 · 不走 alert_history · 那是 _safe_send 独立告警的表)。

    前置契约(code-review MEDIUM):detection 必须是 detect_position_risk 的返回(各 hit 行已过
    _rows_json_safe · Decimal/date 已转 JSON 安全)· 否则 Jsonb json.dumps 遇 Decimal/date 会 TypeError。
    """
    data_layer = {
        "stop_loss_hits": detection["stop_loss_hits"],
        "time_stop_hits": detection["time_stop_hits"],
        "ambush_age_hits": detection["ambush_age_hits"],
        # DEC-128 L1 · t1 轨纪律命中(T+3 强制处置/硬止损 -4% · morning 分轨执行卡读)
        "t1_discipline_hits": detection["t1_discipline_hits"],
    }
    analysis_layer = {
        "stop_loss_count": detection["stop_loss_count"],
        "time_stop_count": detection["time_stop_count"],
        "ambush_age_count": detection["ambush_age_count"],
        "t1_discipline_count": detection["t1_discipline_count"],
        "total_active_holdings": detection["total_active_holdings"],
        "ambush_age_threshold_days": detection["ambush_age_threshold_days"],
        "track_rules": {
            "core": "60天兜底 + stop_loss_trigger + 方向时间止损(现行不变)",
            "swing": "stop_loss_trigger(分支③通用)· 结构破坏判断 = LLM 域(spec 层)",
            "t1": f"T+{_T1_DISPOSITION_DAYS} 强制处置 + 硬止损 {_T1_HARD_STOP_PCT}% 兜底(分支④)",
        },
        "degraded": detection["degraded"],
    }
    meta_layer = {
        "version": "v9.1",
        "dec": "DEC-109 Phase 4 + DEC-128 L1 分轨止损",
        "purpose": "漏斗3 双闸砍仓兜底 · 分轨退出铁律代码层 enforce · 机器兜底不靠 LLM 自觉",
        "semantics": "重审 thesis/催化 提醒 · 非自动卖 · 人在环中(哲学1)· 你最终决定",
    }
    # 2026-10-18(审计 E-4):持有天数只作读数(DEC-289 P5)⇒ 不再进命中码(stock_codes 是「被标的票」)
    all_codes = sorted(
        {h["code"] for h in detection["stop_loss_hits"]}
        | {h["code"] for h in detection["t1_discipline_hits"]}
    )
    sql = """
        INSERT INTO intraday_analysis
            (date, task_id, category, scope, themes, stock_codes,
             data_layer, analysis_layer, meta_layer, confidence,
             data_freshness, source_type)
        VALUES (%(date)s, 'position_risk_watch', 'anomaly', 'global',
                NULL, %(codes)s,
                %(data)s, %(analysis)s, %(meta)s,
                10, 'L1', 'local_fetch')
    """
    with db_session() as conn:
        conn.execute(
            sql,
            {
                "date": today,
                "codes": Jsonb(all_codes),
                "data": Jsonb(data_layer),
                "analysis": Jsonb(analysis_layer),
                "meta": Jsonb(meta_layer),
            },
        )
    return 1


@scheduled_job(
    trigger="cron",
    operation="position_risk_watch",
    trading_day_only=True,
    # ⚠️ DEC-171 批1⑤(2026-08-01)· 22:45→19:30 前移(preflight_I §3.2 无条件项:持仓侧
    # 不容 D+1;输入=EOD 15:30 收盘+17:00 tushare 已齐 · 20:30 研究会持仓法庭当晚即读)
    hour=19,
    minute=30,
    day_of_week="mon-fri",
)
def job_position_risk_watch() -> dict[str, object]:
    """持仓风险/时间止损 EOD 扫描 · 工作日 22:45(EOD 收盘 + fetch 之后 · 次晨 evening 07:30 读)

    DEC-109 Phase 4 · 漏斗3 双闸砍仓兜底 · 代码层 enforce(机器兜底不靠 LLM 自觉)。
    """
    today = today_cn()
    detection = detect_position_risk(today)
    inserted = _write_position_risk_pg(today, detection)
    logger.info(
        f"position_risk_watch · date={detection['scan_date']} "
        f"active_holdings={detection['total_active_holdings']} "
        f"stop_loss={detection['stop_loss_count']} "
        f"time_stop={detection['time_stop_count']} "
        f"ambush_age={detection['ambush_age_count']} "
        f"t1_discipline={detection['t1_discipline_count']} "
        f"missing_quote={len(detection['degraded']['missing_quote_codes'])} "
        f"inserted={inserted}"
    )
    return {
        "scan_date": detection["scan_date"],
        "stop_loss_count": detection["stop_loss_count"],
        "time_stop_count": detection["time_stop_count"],
        "ambush_age_count": detection["ambush_age_count"],
        "t1_discipline_count": detection["t1_discipline_count"],
        "inserted": inserted,
    }


__all__ = [
    "AMBUSH_AGE_THRESHOLD_DAYS",
    "detect_position_risk",
    "job_position_risk_watch",
]
