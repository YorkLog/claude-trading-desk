"""人机分歧登记 + 事后归因(批2 C-4 · 2026-08-09)· 纯 SQL 判据 · 0 LLM

⚠️ 批2 钦定(2026-08-09 ·用户拍板(略))· 重大变更需当场拍板
   施工单 = docs/BATCH2-2026-08-09.md C-4 · 上游 = HANDOFF §18.3 T-1'

## 治的病:系统建议 A、人做了 −A,而系统既不记录也不度量最后谁对

生产真核 @2026-08-09 17:28(`decisions` 表 · 近 90 天):

    XXXXXX  07-07  系统 reduce_30  ← 用户buy
    XXXXXX  07-09  系统 reduce_30  ← 用户buy
    XXXXXX  07-10  系统 reduce_30  ← 用户buy ×2
    XXXXXX  07-17  系统 reduce_30  ← 用户buy
    XXXXXX  07-17  系统 reduce_50  ← 用户buy
    XXXXXX  05-25  系统 reduce_30 / reduce_50  ← 用户buy
    XXXXXX  05-25  系统 sell        ← 用户buy
    ⇒ 两档结论相反,故**不合并成一个数**(±3 日窗天然一对多、且把非对应的操作也配上了)

🔴 **上面那几个数是 2026-08-09 的快照,别再抄进任何地方**(铁律 40.3 #1)。
   2026-09-03 现查:同日 90 天 = **6 对 / 1 只**;±3 窗 90 天 = **33 对 / 8 只** ——
   与原文的 14 对 / 79 对偏离 2~2.4 倍。**当期真值走 `divergence_scorecard()` 现查**,
   本 docstring 只留形状不留数。

`design_E` 的「未执行成本 / override 成本」度量的是「**系统建议了没做**」;
这里是「**系统建议 A、人做了 −A**」,方向相反,口径不覆盖。
`playbook_outcomes` 也只记预案腿的终态,不记「人做了系统没建议的事」。

## ⚠️ 这不是给用户加约束

哲学 1「人在环中 · 决策权永远在人」不变。本模块的用途是让**系统**学到
「我的建议在什么情况下会被推翻、推翻得对不对」—— 这是校准的缺失部分。
连带纪律:`winrate_strata.py:145` 的硬过滤(只喂 `scheduled_task`)**一个字都不动** ——
分歧表是**旁路观测**,不进胜率分母(否则等于把用户的交易算进系统胜率,
正是 T-1 撤回时确认过「隔离机制存在且在跑」的那条线)。

## 为什么不建表(与 FIXPLAN 的「新建 human_machine_divergence 表 + 每日 job」不同)

判据的每一个输入都在 `decisions` 里,**结论可以任何时刻重算**:
谁建议的看 `source`、做没做看 `actually_executed`、事后谁对看 `t5_alpha/t20_alpha`
(回填 job 本来就在跑)。建表 = 把一个派生量物化成状态,然后要额外一个 job 去维护它,
还要处理「回填晚到时表里的旧结论怎么办」。零 migration、零回填、旧数据自动可查。
(同批 A-2 的 `execution_unlinked` 用的是同一手法,不是两套。)

## 两档读方(刻意分档 · 防「又造一个没人看的东西」)

| 档 | 判据 | 读方 | 为什么 |
|---|---|---|---|
| `registered` | **同日**反向 | `query_pending_rulings(kind='hm_divergence')` · 近 7 天窗 | 同日反向是无歧义的分歧,量小(近 7 天现为 0),进每日必办不制造噪声 |
| `candidate` | ±3 交易日窗反向 | 周会 scorecard | 几十对进每日必办 = 第一天就被忽略(FIXPLAN §0 已定这条纪律) |
| **`magnitude`** | **同向** · 目标权重差 ≥10pp(或时点不同) | 周会 scorecard(PLAN N) | 🔴 **加它的来历 = 某股 XXXXXX**:系统 `hold`×24 + `reduce_50`×3、用户全清 —— `reduce_50` 与 `clear` **同在卖出侧词表里** ⇒ 跨方向判据**永不命中**,那一轮最贵的分歧在表里根本不存在(事后回吐 18pp)。尺 = **回吐率**不是 alpha:方向一致时 alpha 符号对两边一样,答不出谁对 |
"""

from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

#: 回吐率判「谁对」的分界(%)· 复用 `reflections.GIVEBACK_FAILURE_PCT` 单一真相 ——
#: 在这里另写一个数,下次调它就会出现「反思说是失败、分歧说系统对」这种两边都不报错的分裂。
from src.db.reflections import GIVEBACK_FAILURE_PCT as GIVEBACK_RIGHT_PCT

logger = get_logger("db")

__all__ = [
    "DIVERGENCE_GRADES",
    "DIVERGENCE_MAGNITUDE_SQL",
    "DIVERGENCE_SAME_DAY_SQL",
    "DIVERGENCE_WINDOW_SQL",
    "GIVEBACK_RIGHT_PCT",
    "HUMAN_SOURCES",
    "MAGNITUDE_MIN_DELTA",
    "MAGNITUDE_MIN_N",
    "divergence_rows",
    "divergence_scorecard",
    "verdict_by_giveback",
    "verdict_of",
]

# ⚠️ 人工侧 source 逐值取自 `winrate_strata.py:145` 注释的同一份清单(那里是硬过滤的权威)
#   —— 两处各写一份必然漂移,而「哪些 source 算人」正是本轮三方同时踩错的那件事。
HUMAN_SOURCES: tuple[str, ...] = (
    "user_dialogue",
    "live_trading",
    "project_dialogue",
    "artifact_recorder",
)

# 方向判据:用正则而不是枚举列表 —— `action_type_enum` 真值含 reduce_30/reduce_50/residual/clear,
# 逐个列举会在下次加枚举值时静默漏掉(而漏掉的表现是「分歧变少了」,看起来像好消息)。
_SELL_RE = r"^(sell|reduce_30|reduce_50|residual|clear)$"
_BUY_RE = r"^(buy|conditional_buy)$"

_SELECT = """
    sys.stock_code AS code, s.name,
    sys.decision_date::date AS sys_date, sys.action_type::text AS sys_action,
    sys.decision_id AS sys_decision_id, sys.task_id,
    man.decision_date::date AS human_date, man.action_type::text AS human_action,
    man.decision_id AS human_decision_id, man.source AS human_source,
    (man.decision_date::date - sys.decision_date::date) AS lag_days,
    -- DEC-272 ④⑤(0288):事后谁对读新尺(开盘入场 · 市值匹配),新尺未回填的格退回旧尺(决策日收盘 · 沪深300)
    COALESCE(sys.t5_alpha_x, sys.t5_alpha) AS t5_alpha, COALESCE(sys.t20_alpha_x, sys.t20_alpha) AS t20_alpha
"""

_HUMAN_SIDE = """
  (SELECT d.stock_code, d.decision_date, d.action_type, d.decision_id, d.source, d.target_position_pct
     FROM decisions d
    WHERE d.voided_at IS NULL
      AND d.source = ANY(%(human_sources)s)
      AND (d.decision_class = 'execution' OR d.actually_executed IS TRUE)) man
"""

_FROM = f"""
FROM decision_observations sys
JOIN {_HUMAN_SIDE}
  ON man.stock_code = sys.stock_code
LEFT JOIN stocks s ON s.code = sys.stock_code
WHERE sys.source = 'scheduled_task'
  AND sys.decision_date >= now() - make_interval(days => %(days)s)
  AND (
        (sys.action_type::text ~ '{_SELL_RE}' AND man.action_type::text ~ '{_BUY_RE}')
     OR (sys.action_type::text ~ '{_BUY_RE}'  AND man.action_type::text ~ '{_SELL_RE}')
      )
"""

# 同日反向(registered 档)
DIVERGENCE_SAME_DAY_SQL = f"""
SELECT {_SELECT}
{_FROM}
  AND man.decision_date::date = sys.decision_date::date
ORDER BY sys.decision_date DESC
LIMIT %(limit)s
"""

#: ±N **交易日**窗(🔴 2026-10-09 长假普查 A13:原 `± N 自然日`,注释写的是交易日 ⇒ 跨国庆 / 春节的人机两次决策配不上对)·
#: 上下沿按 `trade_calendar` 数 N 个交易日,与 N 自然日取更宽者(日历缺行时退回自然日 · 平常周与原口径相同)
_TD_WINDOW = """man.decision_date::date BETWEEN
        LEAST(sys.decision_date::date - %(window_days)s,
              COALESCE((SELECT min(c.trade_date) FROM (SELECT trade_date FROM trade_calendar
                         WHERE is_trading_day AND trade_date < sys.decision_date::date
                         ORDER BY trade_date DESC LIMIT %(window_days)s) c),
                       sys.decision_date::date - %(window_days)s))
    AND GREATEST(sys.decision_date::date + %(window_days)s,
              COALESCE((SELECT max(c.trade_date) FROM (SELECT trade_date FROM trade_calendar
                         WHERE is_trading_day AND trade_date > sys.decision_date::date
                         ORDER BY trade_date ASC LIMIT %(window_days)s) c),
                       sys.decision_date::date + %(window_days)s))"""

# ±N 交易日窗(candidate 档 · 周会用)
DIVERGENCE_WINDOW_SQL = f"""
SELECT {_SELECT}
{_FROM}
  AND {_TD_WINDOW}
ORDER BY sys.decision_date DESC
LIMIT %(limit)s
"""

_SAME_SIDE_PAIRS = (
    f"(sys.action_type::text ~ '{_SELL_RE}' AND man.action_type::text ~ '{_SELL_RE}')"
    f" OR (sys.action_type::text ~ '{_BUY_RE}' AND man.action_type::text ~ '{_BUY_RE}')"
    " OR (sys.action_type::text = 'hold' AND man.action_type::text IS NOT NULL)"
)

#: 目标权重差额入集门(0–1 小数)· 0.10 = 十个百分点的仓位差。
#: 取值理由:比它更小的差在 `target_position_pct` 的实际取值粒度(0.03/0.05/0.10)下
#: 分不出「真分歧」与「同一个判断的两种表述」。**不是统计阈值** —— 统计那一层由
#: `MAGNITUDE_MIN_N` 与 giveback MDE 管(见 `divergence_scorecard`)。
MAGNITUDE_MIN_DELTA = 0.10

#: 幅度档要出结论所需的最小样本 —— 与周会表⑥ 同口径(giveback 基线 n=20 · MDE≈5.6pp)。
#: 不足则**印出来但标「量尺积累中」**,不下结论(不是不印 —— 不印等于把分歧藏起来)。
MAGNITUDE_MIN_N = 20

DIVERGENCE_MAGNITUDE_SQL = f"""
SELECT {_SELECT},
       sys.target_position_pct AS sys_target_pct,
       man.target_position_pct AS human_target_pct,
       abs(COALESCE(man.target_position_pct, 0) - COALESCE(sys.target_position_pct, 0))
           AS target_delta
FROM decision_observations sys
JOIN {_HUMAN_SIDE}
  ON man.stock_code = sys.stock_code
 AND man.decision_id <> sys.decision_id
LEFT JOIN stocks s ON s.code = sys.stock_code
WHERE sys.source = 'scheduled_task'
  AND sys.decision_date >= now() - make_interval(days => %(days)s)
  AND {_TD_WINDOW}
  AND ({_SAME_SIDE_PAIRS})
  -- 幅度分歧:目标权重差额过门(两侧至少一侧非空 —— 两侧全空是「没写目标权重」不是「幅度一致」)
  AND (sys.target_position_pct IS NOT NULL OR man.target_position_pct IS NOT NULL)
  AND abs(COALESCE(man.target_position_pct, 0) - COALESCE(sys.target_position_pct, 0))
      >= %(min_delta)s
ORDER BY sys.decision_date DESC
LIMIT %(limit)s
"""


def _giveback_by_code(conn: Any, codes: list[str]) -> dict[str, float | None]:
    """按 code 取最新一条已平仓周期的距峰回吐率 · 取不到返 None(**不返 0**).

    0 的含义是「一分没回吐」,而取不到的含义是「量不出来」—— 两者相差一个结论。
    """
    if not codes:
        return {}
    out: dict[str, float | None] = {}
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT DISTINCT ON (code) code, giveback_pct FROM exit_quality_daily "
                "WHERE code = ANY(%(codes)s) AND cycle_state = 'closed' "
                "ORDER BY code, closed_on DESC NULLS LAST",
                {"codes": sorted(set(codes))},
            )
            for r in cur.fetchall():
                v = dict(r).get("giveback_pct")
                out[str(dict(r)["code"])] = float(v) if v is not None else None
    except Exception as e:  # noqa: BLE001 · 量尺缺位不阻塞分歧登记(会判 unmeasurable)
        logger.warning(f"hm_divergence · exit_quality 取数失败 · {type(e).__name__}: {e}")
        return {}
    return out


def verdict_of(row: dict[str, Any]) -> str:
    """事后谁对(纯机械 · 同一只票同一段行情,一个 alpha 就定得下来).

    人是买入侧 → alpha > 0 人对;人是卖出侧 → alpha < 0 人对。
    t20 优先 t5 兜底;两个都没熟 → `pending`(**不猜**,不熟就是不熟)。

    🔴 **本函数只判方向档**(`registered` / `candidate`)。幅度档走 `verdict_by_giveback`
    —— 两档量的**不是同一件事**,不能共用一把尺:
    方向档问「往哪边动是对的」(alpha 的符号就够);
    幅度档双方**方向一致**,alpha 符号对两边一样,它答不出「谁卖得对」。
    幅度档真正的问题是「**谁把这一段行情落进口袋的比例更高**」⇒ 尺是回吐率。
    """
    a = row.get("t20_alpha")
    if a is None:
        a = row.get("t5_alpha")
    if a is None:
        return "pending"
    human_is_buy = str(row.get("human_action") or "") in ("buy", "conditional_buy")
    human_right = float(a) > 0 if human_is_buy else float(a) < 0
    return "human_right" if human_right else "system_right"


def verdict_by_giveback(row: dict[str, Any], giveback_pct: float | None) -> str:
    """幅度档事后谁对 —— **尺是距峰回吐率,不是 alpha**(PLAN 7.9 · 2026-09-03).

    某股 XXXXXX 是这条判据的来历:系统 `hold`×24 + `reduce_50`×3、用户全清,
    方向一致而幅度天差地别。按 alpha 判,两边符号一样 ⇒ 判不出任何东西;
    按回吐判,「到过 135 卖在 110、回吐 18pp」立刻可读。

    - `giveback_pct` 缺(`exit_quality_daily` 无行 / `measurable=false`)⇒ **`unmeasurable`**,
      🔴 **不是 `system_right`,也不是 0** —— 量不出与「没有分歧」是两件事,
      而把量不出记成 0 会让这档指标恒绿。
    - 回吐 ≥ 门槛 ⇒ 人的更早离场是对的(`human_right`);低于门槛 ⇒ 系统的持有是对的。
    """
    if giveback_pct is None:
        return "unmeasurable"
    human_is_sell_side = str(row.get("human_action") or "") not in ("buy", "conditional_buy")
    # 回吐大 = 拿太久没兑现 ⇒ 更早减/清的那一侧对
    heavy_giveback = float(giveback_pct) >= GIVEBACK_RIGHT_PCT
    if heavy_giveback:
        return "human_right" if human_is_sell_side else "system_right"
    return "system_right" if human_is_sell_side else "human_right"


#: 三档 · `grade` 的取值全集(读方按它分桶 · 加档必须同批加到这里)
DIVERGENCE_GRADES: tuple[str, ...] = ("registered", "candidate", "magnitude")


def divergence_rows(
    conn: Any,
    *,
    days: int = 7,
    same_day_only: bool = True,
    window_days: int = 3,
    limit: int = 100,
    grade: str | None = None,
) -> list[dict[str, Any]]:
    """分歧明细(带事后归因)· 判据在 SQL,裁判在 `verdict_of` —— 两边都不含 LLM.

    `grade` 显式给档时以它为准(`registered` / `candidate` / `magnitude`);
    不给则沿用 `same_day_only` 的老语义(**默认行集一个字不变** —— 这一路进
    `query_pending_rulings` 的每日必办队列,扩档不许把 33 对 candidate 灌进去)。
    """
    if grade is None:
        grade = "registered" if same_day_only else "candidate"
    if grade not in DIVERGENCE_GRADES:
        raise ValueError(f"grade 必须是 {DIVERGENCE_GRADES} 之一,收到 {grade!r}")
    sql = {
        "registered": DIVERGENCE_SAME_DAY_SQL,
        "candidate": DIVERGENCE_WINDOW_SQL,
        "magnitude": DIVERGENCE_MAGNITUDE_SQL,
    }[grade]
    params: dict[str, Any] = {
        "human_sources": list(HUMAN_SOURCES),
        "days": days,
        "limit": limit,
    }
    if grade != "registered":
        params["window_days"] = window_days
    if grade == "magnitude":
        params["min_delta"] = MAGNITUDE_MIN_DELTA
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
    giveback = (
        _giveback_by_code(conn, [str(r["code"]) for r in rows]) if grade == "magnitude" else {}
    )
    for r in rows:
        r["grade"] = grade
        if grade == "magnitude":
            gb = giveback.get(str(r["code"]))
            r["giveback_pct"] = gb
            r["verdict"] = verdict_by_giveback(r, gb)
            for k in ("sys_target_pct", "human_target_pct", "target_delta"):
                if r.get(k) is not None:
                    r[k] = float(r[k])
        else:
            r["verdict"] = verdict_of(r)
        for k in ("sys_decision_id", "human_decision_id"):
            if r.get(k) is not None:
                r[k] = str(r[k])
        for k in ("sys_date", "human_date"):
            if r.get(k) is not None:
                r[k] = r[k].isoformat()
        for k in ("t5_alpha", "t20_alpha"):
            if r.get(k) is not None:
                r[k] = float(r[k])
    return rows


def divergence_scorecard(conn: Any, *, days: int = 90, window_days: int = 3) -> dict[str, Any]:
    """周会用:本期分歧 N 笔 · 事后谁对(批2 C-4 · `weekly_review` 读方).

    ⚠️ 这张记分卡**不进胜率分母**(见模块 docstring)· 它回答的是
    「系统的建议在什么情况下会被推翻,而推翻得对不对」——
    连续被推翻且人对 = 系统那一类建议该重估;连续被推翻而系统对 = 那一类建议该说得更硬。
    """
    same = divergence_rows(conn, days=days, grade="registered", limit=500)
    near = divergence_rows(conn, days=days, grade="candidate", window_days=window_days, limit=500)
    # PLAN 7.9 · 第三档:同向 · 幅度/时点分歧(尺 = 回吐率)
    mag = divergence_rows(conn, days=days, grade="magnitude", window_days=window_days, limit=500)

    def _tally(rows: list[dict[str, Any]]) -> dict[str, int]:
        out = {"human_right": 0, "system_right": 0, "pending": 0, "unmeasurable": 0}
        for r in rows:
            out[r["verdict"]] = out.get(r["verdict"], 0) + 1
        return out

    by_code: dict[str, dict[str, int]] = {}
    for r in same:
        by_code.setdefault(str(r["code"]), {"n": 0, "human_right": 0, "system_right": 0})
        by_code[str(r["code"])]["n"] += 1
        if r["verdict"] in ("human_right", "system_right"):
            by_code[str(r["code"])][r["verdict"]] += 1
    return {
        "days": days,
        "registered_n": len(same),
        "registered_codes": sorted({str(r["code"]) for r in same}),
        "registered_tally": _tally(same),
        "candidate_n": len(near),
        "candidate_codes": sorted({str(r["code"]) for r in near}),
        "candidate_tally": _tally(near),
        # ── PLAN 7.9 · magnitude 档(同向 · 幅度/时点)────────────────────────
        "magnitude_n": len(mag),
        "magnitude_codes": sorted({str(r["code"]) for r in mag}),
        "magnitude_tally": _tally(mag),
        "magnitude_min_delta": MAGNITUDE_MIN_DELTA,
        "magnitude_min_n": MAGNITUDE_MIN_N,
        # 🔴 样本不足时**照印但不下结论** —— 不印等于把分歧藏起来,而下结论等于凭个位数改行为
        "magnitude_conclusive": len(mag) >= MAGNITUDE_MIN_N,
        "magnitude_note": (
            f"同向分歧:方向一致而**目标权重差 ≥{MAGNITUDE_MIN_DELTA:.0%}**(或时点不同)。"
            f"尺 = **距峰回吐率**不是 alpha —— 双方方向一致时 alpha 符号对两边一样,答不出谁对;"
            f"回吐 ≥{GIVEBACK_RIGHT_PCT} 判更早离场的那一侧对。"
            f"量不出(`exit_quality_daily` 无行)记 `unmeasurable`,**不记 0 也不记 system_right**。"
            + (
                ""
                if len(mag) >= MAGNITUDE_MIN_N
                else f" ⚠️ 本期 n={len(mag)} < {MAGNITUDE_MIN_N} ⇒ **量尺积累中,只报趋势不下结论**"
                f"(与周会表⑥ 同口径:giveback 基线 n=20 · MDE≈5.6pp)"
            )
        ),
        "by_code": by_code,
        "note": (
            "分歧三档:`registered` 同日反向 / `candidate` ±3 日反向 / "
            "**`magnitude` 同向但幅度或时点不同**(PLAN 7.9 · 2026-09-03 新增)。"
            "🔴 加第三档的来历 = 某股 XXXXXX:系统 `hold`×24 + `reduce_50`×3、用户全清 —— "
            "`reduce_50` 与 `clear` 同在卖出侧词表里 ⇒ **跨方向判据永不命中**,"
            "那一轮最贵的一次分歧在表里根本不存在,而它事后回吐 18pp。"
            "**不进胜率分母**(winrate_strata 只喂 scheduled_task,该硬过滤不动)· "
            "决策权永远在人(哲学1)· 本表用途是让系统学到自己的建议在什么情况下被推翻、推翻得对不对"
        ),
    }
