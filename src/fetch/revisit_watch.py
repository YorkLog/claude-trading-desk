"""高确信断档回访 job(DEC-158 C1 · 0 LLM 纯 SQL · 每日 22:15)

⚠️ DEC-158 钦定(2026-07-04 · 用户拍板)· 重大变更需用户当场拍板
详见 docs/proposals/DEC-158-PLAN-execution-chain-overhaul-2026-07-04.md §4 Batch C(C1)

## 为什么(根因 · 审计 §1)

69 只曾 buy/conf≥6 的票 >10 天零跟进(15 只期间涨幅 >20%:太极实业 +133% / 风华高科 +84.9%);
雷赛智能 06-04 observe 后 30 天零输出 · 5 日 +34.7% 时系统失明。研究成果一次性输出后无人回访。

## 职责

每日 22:15(early_footprint 22:00 出分 + candidate_tier 22:05 分层之后)扫:
- 曾 buy/conditional_buy 或任一决策 conf≥6
- ≥10 天无该 code 任何后续决策
- 非活跃持仓(closed_at IS NULL 之外)
→ 按(建仓签名[DEC-263 起替代 early_footprint composite] + 5 日异动)排序取 top5 写 intraday_analysis
(task_id='revisit_watch')→ 次日 evening Phase 0.52 必读 · 每日至少显式处置 3 只。

0 待回访也写行(诚实零 · 区分「没跑」vs「没断档」)。范式镜像 position_risk_watch。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# 断档窗(施工单 C1 钦定 ≥10 天)+ 名单上限 top5
_SILENT_DAYS = 10
_TOP_N = 5

# 排序:脚印分 [0,1] + 5 日异动归一 [0,1](|涨幅| 封顶 20% 计满分 · 启发值首跑校准)
# 5 日异动用日历 7 天近似 5 交易日(missed_opportunity_watch 同款近似 · intel_jobs 范式)
_ELIGIBLE_SQL = """
WITH last_touch AS (
    SELECT stock_code AS code,
           MAX(decision_date) AS last_decision_at,
           BOOL_OR(action_type IN ('buy', 'conditional_buy')) AS had_buy,
           MAX(confidence) AS max_conf
    FROM decisions
    WHERE domain = 'stocks' AND stock_code IS NOT NULL
      AND COALESCE(source, '') <> 'mechanical'  -- DEC-243:机械预裁行不是「系统最后一次判断」
    GROUP BY stock_code
),
eligible AS (
    SELECT lt.code, lt.last_decision_at, lt.had_buy, lt.max_conf
    FROM last_touch lt
    WHERE (lt.had_buy OR lt.max_conf >= 6)
      AND lt.last_decision_at < now() - make_interval(days => %(silent_days)s)
      AND lt.code NOT IN (SELECT code FROM holdings WHERE closed_at IS NULL)
),
recent_quote AS (
    SELECT DISTINCT ON (code) code, close
    FROM daily_quotes
    WHERE code IN (SELECT code FROM eligible)
      AND trade_date >= %(recent_lo)s
    ORDER BY code, trade_date DESC
),
-- 🔴 2026-10-09(长假普查):「5 日前」按交易日(`old_hi` = 往前第 5 个交易日)· 原 `≤ 今天 − 7 自然日` 在国庆后首日
--    取到的是 09-30 ⇒ pct_5d 实为 1 日涨幅 · 平常周与原口径相同(7 自然日 ≡ 5 交易日)
old_quote AS (
    SELECT DISTINCT ON (code) code, close AS close_old
    FROM daily_quotes
    WHERE code IN (SELECT code FROM eligible)
      AND trade_date <= %(old_hi)s
      AND trade_date >= %(old_lo)s
    ORDER BY code, trade_date DESC
),
-- DEC-263 E2 ②(2026-10-03 复审改读):脚印分池内停写 ⇒ 排序改用博弈表建仓签名(true=1 / false=0 / unknown=0)
latest_ef AS (
    SELECT DISTINCT ON (code) code,
           CASE accumulate_sig WHEN 'true' THEN 1.0 WHEN 'false' THEN 0.0 ELSE NULL END AS composite_score
    FROM stock_game_state_daily
    WHERE code IN (SELECT code FROM eligible)
    ORDER BY code, trade_date DESC
)
SELECT e.code,
       s.name,
       e.last_decision_at,
       EXTRACT(DAY FROM now() - e.last_decision_at)::int AS days_silent,
       e.had_buy,
       e.max_conf,
       ROUND(COALESCE(ef.composite_score, 0)::numeric, 4) AS composite_score,
       CASE WHEN oq.close_old > 0
            THEN ROUND(((rq.close / oq.close_old) - 1) * 100, 2) END AS pct_5d,
       (cp.code IS NOT NULL) AS in_pool,
       cp.tracking_tier,
       ROUND((COALESCE(ef.composite_score, 0)
              + LEAST(ABS(COALESCE(
                    CASE WHEN oq.close_old > 0
                         THEN ((rq.close / oq.close_old) - 1) * 100 END, 0)), 20) / 20.0
             )::numeric, 4) AS rank_score,
       COUNT(*) OVER () AS total_eligible
FROM eligible e
LEFT JOIN stocks s ON s.code = e.code
LEFT JOIN recent_quote rq ON rq.code = e.code
LEFT JOIN old_quote oq ON oq.code = e.code
LEFT JOIN latest_ef ef ON ef.code = e.code
LEFT JOIN candidate_pool cp ON cp.code = e.code AND cp.removed_at IS NULL
ORDER BY rank_score DESC, e.last_decision_at ASC
LIMIT %(top_n)s
"""


def _rows_json_safe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decimal/datetime → JSON 可序列化(position_risk_watch 同款前置转换)."""
    out = []
    for r in rows:
        item: dict[str, Any] = {}
        for k, v in r.items():
            if hasattr(v, "isoformat"):
                item[k] = v.isoformat()
            elif hasattr(v, "quantize"):  # Decimal
                item[k] = float(v)
            else:
                item[k] = v
        out.append(item)
    return out


def _window_params() -> dict[str, Any]:
    from src.calendar.trade_calendar import lookback_floor
    from src.core.time_utils import today_cn

    t = today_cn()
    return {
        "silent_days": _SILENT_DAYS,
        "top_n": _TOP_N,
        "recent_lo": lookback_floor(t, 7),
        "old_hi": lookback_floor(t, 7),
        "old_lo": lookback_floor(t, 21),
    }


def scan_revisit_candidates() -> list[dict[str, Any]]:
    """断档回访扫描(只读)· DB 错传播(L6 scheduler 记 fail)."""
    with (
        db_session() as conn,
        conn.execute(_ELIGIBLE_SQL, _window_params()) as cur,
    ):
        return [dict(r) for r in cur.fetchall()]


def run_revisit_watch(today: date_type | None = None) -> dict[str, Any]:
    """主流程:扫描 → 写 intraday_analysis(task_id='revisit_watch')· 0 待回访也写行(诚实零)."""
    scan_date = today or today_cn()
    rows = scan_revisit_candidates()
    total_eligible = int(rows[0]["total_eligible"]) if rows else 0
    items = _rows_json_safe(rows)
    for item in items:
        item.pop("total_eligible", None)
    codes = [r["code"] for r in items]
    data_layer = {"items": items}
    analysis_layer = {
        "total_eligible": total_eligible,
        "listed": len(items),
        "silent_days_threshold": _SILENT_DAYS,
        "instruction": (
            # 🔴 2026-10-18(审计 E-1):原「evening Phase 0.52 必读 · 至少显式处置 3 只」—— 宿主 evening 随 DEC-171 v4 停用,
            #    现读方 = 20:08 证据包「观察面」页 → 庭;庭 spec 不承接条数配额 ⇒ 只留读法,不留配额(信心只作读数 · DEC-218 ⑨)
            "证据包「观察面」页:庭见到可在段 B 顺带判一只是否复研(重激活 = record_decision 真落库)· "
            "不强制条数 · 入选里的信心只作读数 · 0 待回访如实标"
        ),
    }
    meta_layer = {
        "version": "dec158_c1_v1",
        "dec": "DEC-158 C1",
        "purpose": "高确信断档回访(治 69 只断档 · 雷赛 30 天失明)",
    }
    with db_session() as conn:
        # 同日幂等:先删当日旧行再插(job 重跑不堆积)
        conn.execute(
            "DELETE FROM intraday_analysis WHERE date = %(d)s AND task_id = 'revisit_watch'",
            {"d": scan_date},
        )
        conn.execute(
            """
            INSERT INTO intraday_analysis
                (date, task_id, category, scope, themes, stock_codes,
                 data_layer, analysis_layer, meta_layer, confidence,
                 data_freshness, source_type)
            VALUES (%(date)s, 'revisit_watch', 'anomaly', 'global',
                    NULL, %(codes)s,
                    %(data)s, %(analysis)s, %(meta)s,
                    10, 'L1', 'local_fetch')
            """,
            {
                "date": scan_date,
                "codes": Jsonb(codes),
                "data": Jsonb(data_layer),
                "analysis": Jsonb(analysis_layer),
                "meta": Jsonb(meta_layer),
            },
        )
    return {
        "scan_date": scan_date.isoformat(),
        "total_eligible": total_eligible,
        "listed": len(items),
        "codes": codes,
    }


@scheduled_job(
    trigger="cron",
    operation="revisit_watch",
    trading_day_only=True,
    # ⚠️ DEC-171 批1⑤(2026-08-01)· 22:15→19:59 前移(preflight_I §3.2 · 保序:footprint
    # 19:55 footprint → 本 job 19:59(candidate_tier 已随 DEC-202 #16 停用 · 不再有 19:58 那一班);footprint 1-3min 尾部小竞态
    # 可容忍[断档回访读 latest 行 · 日频自愈])
    hour=19,
    minute=59,
    day_of_week="mon-fri",
)
def job_revisit_watch() -> dict[str, Any]:
    """每日 19:59 断档回访扫描(early_footprint 19:55 / candidate_tier 19:58 之后 · DEC-171 前移)."""
    result = run_revisit_watch(today_cn())
    logger.info(
        f"revisit_watch · date={result['scan_date']} eligible={result['total_eligible']} "
        f"listed={result['listed']} codes={result['codes']}"
    )
    return result
