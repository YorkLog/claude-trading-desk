"""持仓侧终态路径(DEC-239 D6 · DEC-244 §6 · 2026-09-25)· 纯函数 + 读口 · 0-LLM.

## 病(审计件 09-25 §5 · 2026-09-25 现查)

近 14 日庭 `hold` 行 XXXXXX ×9 · XXXXXX ×9 · XXXXXX ×5:每晚一条,每条在观察视图里都是一个新样本(视图按
账户 · 票 · 日 · 方向 · 人机 成笔 · DEC-232);反死扛 / 反贪婪四档只住在 skill-61 / skill-62 的 LLM 散文里
(hold 行 `reasons` 0/23 提及 · `update_log` 无分数)⇒ 机器守不了「连续 2 庭命中必出议案」。

## 两条机制(写口 `record_decision` 调本模块 · 都只对 `task_id='daily_council'` ∧ stocks ∧ `action='hold'`)

1. **unchanged 标记(6.1)**:hold ∧ 昨夜同码庭行段位相同 ∧ 目标权重未降 ∧ kill 预核无 `hit` / `no_data`
   ⇒ `update_log` 追加 `{"audit": "dec244_unchanged", "unchanged": true, …}`;观察视图(0269)排除 unchanged=true 的行
   —— 隔夜复述不是新样本,原行仍在 `decisions`(与 DEC-232「同日多版留 rows_n」不冲突:那是同一笔的版本,这是隔夜的重申)。
   **能由写口判的不让 LLM 传**:段位读昨夜行、kill 读 `mechanical_precheck_daily(scope='kill_evening')`、hold 读动作与目标权重。
2. **必出议案闸(6.2 · 闸门 22)**:hold 行带 `stubborn_grade`(skill-61 四档)/ `greed_grade`(skill-62 四档)/ `stubborn_score`
   (5 偏见综合 0~10);**命中** = `stubborn_grade ∈ {中, 重}` ∨ `stubborn_score ≥ HOLD_MOTION_SCORE_MIN` ∨ `greed_grade ∈ {强烈贪婪, 顶部贪婪}`;
   今夜命中 ∧ 昨夜同码庭行也命中 ⇒ 今夜必须已有议案载体 —— `trade_plans(origin='position_court', side ∈ 卖出侧)` 今夜新建,
   或 `holding_thesis.divergence.state='open'`;两者都没有 ⇒ **拒收**(不许只登记 · DEC-239 D6「必出议案」)。议案归用户拍(哲学 1),
   机器只保证「必出议案」不保证「必减仓」。

## 纪律

- 红线 8:本模块不写任何表、不推卡、不产生判断;判定全是机械比对。
- 缺读数不猜:昨夜无同码庭行 ⇒ unchanged=false(首夜)且 streak 从 1 起;预核缺 ⇒ `kill_state='no_data'` ⇒ unchanged=false。
"""

from __future__ import annotations

import datetime as _dt
import json
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

_CN = ZoneInfo("Asia/Shanghai")

UNCHANGED_AUDIT = "dec244_unchanged"
MOTION_AUDIT = "dec244_hold_motion"

STUBBORN_GRADES: tuple[str, ...] = ("无死扛", "轻", "中", "重")
GREED_GRADES: tuple[str, ...] = ("轻度贪婪", "中等贪婪", "强烈贪婪", "顶部贪婪")
STUBBORN_HIT_GRADES: frozenset[str] = frozenset({"中", "重"})
GREED_HIT_GRADES: frozenset[str] = frozenset({"强烈贪婪", "顶部贪婪"})
#: 5 偏见综合(skill-61 · 0~10)命中线(DEC-239 D6「≥5 分」· 注册表 `hold_terminal.HOLD_MOTION_SCORE_MIN`)
HOLD_MOTION_SCORE_MIN = 5.0
#: 连续几庭命中才必须出议案(DEC-239 D6「连续 2 庭」)
HOLD_MOTION_STREAK_MIN = 2
#: 议案载体 = 段 A 的卖出侧预案(origin 同 `trade_plan_tools._ORIGIN_ARMER` 里庭的那个)
MOTION_PLAN_ORIGIN = "position_court"
MOTION_PLAN_SIDES: tuple[str, ...] = ("sell", "reduce", "trim")
# 🪦 DEC-245 8.3「保护线本周期击穿 ≥N 次必有终态」队列 `guard_breach_terminal`(`GUARD_BREACH_TERMINAL_MIN` 3 ·
#    `GUARD_BREACH_COUNTED_ARMERS` · `GUARD_BREACH_TERMINAL_SQL`)整条删(DEC-342 · 12-03 死件确认 · 普查第 9 项):
#    12-03 B-8 ② 起残仓保护腿改「成本线读数」、不进计数 ⇒ 计数的武装方集合为空、队列恒 0 行
#    (规则 `holding.cost_line_reading`)。闸门 22 的议案载体常量 `MOTION_PLAN_*` 照留。
#: SQL 内联片段(体检 SQL 无参执行 · 与上面两常量同源派生 · 不手抄第二份)
MOTION_PLAN_SIDES_SQL_IN = ", ".join(f"'{s}'" for s in MOTION_PLAN_SIDES)
_SQL_LAST_COURT_ROW = """
SELECT decision_id, action_type::text AS action_type, cycle_phase, target_position_pct, decision_date, created_at, update_log
FROM decisions
WHERE stock_code = %(code)s AND domain = 'stocks' AND task_id = 'daily_council'
  AND voided_at IS NULL AND COALESCE(source, '') <> 'mechanical'
  AND created_at >= %(since)s AND created_at < %(before)s
ORDER BY created_at DESC LIMIT 1
"""
_SQL_MOTION_TONIGHT = """
SELECT plan_id, side, status, created_at FROM trade_plans
WHERE code = %(code)s AND origin = %(origin)s AND side = ANY(%(sides)s)
  AND created_at >= %(since)s AND status <> 'vetoed'
ORDER BY created_at DESC LIMIT 1
"""


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def court_night_start(court_day: _dt.date) -> _dt.datetime:
    """庭夜起点 = 庭日 18:00 北京(`time_utils.court_day` 的翻转时刻)· 「今夜的议案」= 此刻之后建的."""
    return _dt.datetime.combine(court_day, _dt.time(18, 0), tzinfo=_CN)


def hold_hit(
    *, stubborn_grade: str | None, greed_grade: str | None, stubborn_score: float | None
) -> bool:
    """反死扛 / 反贪婪命中(纯函数)· 三条任一为真即命中;都缺 ⇒ False(不猜)."""
    if stubborn_grade in STUBBORN_HIT_GRADES:
        return True
    if greed_grade in GREED_HIT_GRADES:
        return True
    s = _f(stubborn_score)
    return s is not None and s >= HOLD_MOTION_SCORE_MIN


def audit_entries(update_log: Any, audit: str) -> list[dict[str, Any]]:
    """从一行的 update_log 里取某个 audit 的全部条目(JSONB 可能是 list / str / None)."""
    log = update_log
    if isinstance(log, str):
        try:
            log = json.loads(log)
        except ValueError:
            return []
    if not isinstance(log, list):
        return []
    return [e for e in log if isinstance(e, dict) and e.get("audit") == audit]


def prev_hit_streak(prev_row: dict[str, Any] | None) -> int:
    """昨夜同码庭行的命中连击数(读它的 `dec244_hold_motion` 条目 · 无 ⇒ 0)."""
    if not prev_row:
        return 0
    ents = audit_entries(prev_row.get("update_log"), MOTION_AUDIT)
    if not ents:
        return 0
    e = ents[-1]
    try:
        return int(e.get("streak") or 0) if e.get("hit") else 0
    except (TypeError, ValueError):
        return 0


def kill_state(precheck_rows: list[dict[str, Any]]) -> str:
    """一票的 kill 预核汇总:hit > no_data > (clear ∪ llm_required ⇒ clear);无行 ⇒ no_data.

    `llm_required` 计作 clear 的理由:若庭把它判成命中,当夜动作就不会是 hold(会是 reduce / sell 带 evidence_tag)。
    """
    if not precheck_rows:
        return "no_data"
    verdicts = {str(r.get("verdict") or "") for r in precheck_rows}
    if "hit" in verdicts:
        return "hit"
    if "no_data" in verdicts:
        return "no_data"
    return "clear"


def unchanged_verdict(
    *,
    prev_row: dict[str, Any] | None,
    cur_phase: str | None,
    cur_tp: float | None,
    kill: str,
) -> dict[str, Any]:
    """6.1:hold ∧ 段位不变 ∧ 目标权重未降 ∧ kill clear ⇒ unchanged(纯函数 · 每条不满足都写进 reasons)."""
    reasons: list[str] = []
    if not prev_row:
        reasons.append("no_prev_court_row")
    else:
        if str(prev_row.get("action_type") or "") != "hold":
            reasons.append(f"prev_action={prev_row.get('action_type')}")
        pp = prev_row.get("cycle_phase")
        if pp is None or cur_phase is None or str(pp) != str(cur_phase):
            reasons.append(f"phase {pp} -> {cur_phase}")
        ptp, ctp = _f(prev_row.get("target_position_pct")), _f(cur_tp)
        if ptp is not None and ctp is not None and ctp < ptp - 1e-9:
            reasons.append(f"target_position_pct {ptp:.4f} -> {ctp:.4f}(降)")
        elif ptp is None and ctp is not None:
            reasons.append(f"target_position_pct None -> {ctp:.4f}(首次给目标)")
    if kill != "clear":
        reasons.append(f"kill_precheck={kill}")
    return {
        "unchanged": not reasons,
        "reasons": reasons,
        "kill_precheck": kill,
        "prev_decision_id": str(prev_row["decision_id"]) if prev_row else None,
        "prev_phase": (prev_row or {}).get("cycle_phase"),
        "prev_target_position_pct": _f((prev_row or {}).get("target_position_pct")),
    }


# ── 读口(写口调用 · 只 SELECT)──


def last_court_since(before: _dt.datetime) -> _dt.datetime:
    """「昨庭」起点 = 上一个开庭夜 18:00 北京(交易日历 · `time_utils.prev_council_night`)· 日历不可用退回 before − 4 天.

    🔴 2026-09-28 首个交易日核对:原先固定 `now() - interval '4 days'` ⇒ 中秋 + 周末隔了 4 天 4 小时,
    09-28 06:56 本庭读不到 09-24 02:45 的上一庭行 ⇒ 三仓 `dec244_unchanged` 全落 `no_prev_court_row`,
    XXXXXX 连 2 庭命中被当成首夜放过闸门 22;10-07 夜(隔 8 天)必再犯。
    """
    from src.core.time_utils import court_day, prev_council_night

    prev = prev_council_night(court_day(before))
    if prev is None:
        return before - _dt.timedelta(days=4)
    return court_night_start(prev)


_SQL_LAST_HELD_COURT_AT = """
SELECT max(created_at) AS at FROM decisions
WHERE task_id = 'daily_council' AND domain = 'stocks' AND voided_at IS NULL
  AND created_at < %(before)s AND created_at >= %(floor)s
"""


def last_held_court_since(conn: Any, before: _dt.datetime) -> _dt.datetime:
    """「昨庭」起点按**真开过庭**的夜认:日历上的上一开庭夜没有庭行 ⇒ 取 `before` 之前最后一条庭行那夜的 18:00.

    🔴 `#1104 ②` 同根(2026-11-06):11-03 夜主干没开庭 ⇒ 11-04 庭按日历只回看 11-03 18:00 起 ⇒ 11-02 那一庭的
    hold 行读不到 ⇒ 闸门 22「昨庭同码行」落 `no_prev_court_row`,被当首夜。取两者更早的那个(日历那夜开过庭时两者相等)。
    回看下限 14 天;查不到 ⇒ 退回日历起点(`last_court_since`)。
    """
    from src.core.time_utils import court_day

    cal = last_court_since(before)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_LAST_HELD_COURT_AT, {"before": before, "floor": before - _dt.timedelta(days=14)}
        )
        r = cur.fetchone()
    at = (r or {}).get("at")
    if at is None:
        return cal
    return min(cal, court_night_start(court_day(at.astimezone(_CN))))


def read_last_court_row(conn: Any, code: str, *, before: _dt.datetime) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_LAST_COURT_ROW,
            {"code": code, "before": before, "since": last_held_court_since(conn, before)},
        )
        r = cur.fetchone()
        return dict(r) if r else None


def read_kill_state(conn: Any, code: str, trade_date: _dt.date) -> str:
    from src.db.mechanical_precheck import read_precheck

    rows = [
        r
        for r in read_precheck(conn, trade_date=trade_date, scope="kill_evening")
        if str(r.get("code")) == code
    ]
    return kill_state(rows)


def motion_tonight(conn: Any, code: str, *, since: _dt.datetime) -> dict[str, Any] | None:
    """今夜为本仓建的议案载体:卖出侧庭预案(未否决)· 或分歧态 open · 都没有 ⇒ None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_MOTION_TONIGHT,
            {
                "code": code,
                "origin": MOTION_PLAN_ORIGIN,
                "sides": list(MOTION_PLAN_SIDES),
                "since": since,
            },
        )
        r = cur.fetchone()
    if r:
        return {
            "kind": "trade_plan",
            "plan_id": str(r["plan_id"]),
            "side": r["side"],
            "status": r["status"],
        }
    from src.db.holding_divergence import is_open, read_divergence

    div = read_divergence(conn, code)
    if is_open(div):
        return {"kind": "divergence_open", "opened_at": str((div or {}).get("opened_at") or "")}
    return None


__all__ = [
    "GREED_GRADES",
    "GREED_HIT_GRADES",
    "HOLD_MOTION_SCORE_MIN",
    "HOLD_MOTION_STREAK_MIN",
    "MOTION_AUDIT",
    "MOTION_PLAN_ORIGIN",
    "MOTION_PLAN_SIDES",
    "MOTION_PLAN_SIDES_SQL_IN",
    "STUBBORN_GRADES",
    "STUBBORN_HIT_GRADES",
    "UNCHANGED_AUDIT",
    "audit_entries",
    "court_night_start",
    "hold_hit",
    "kill_state",
    "motion_tonight",
    "prev_hit_streak",
    "read_kill_state",
    "last_court_since",
    "read_last_court_row",
    "unchanged_verdict",
]
