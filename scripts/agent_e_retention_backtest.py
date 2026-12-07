"""Agent E / 魔鬼代言链留任回测(DEC-163 批 5 · 2026-07-12 建 · 复查日重跑)

⚠️ DEC-163 钦定(批 5):被压降票 vs 未压票后续 α → 数据定 Agent E 0.6 权重去留。

## 2026-07-12 首跑结论(登记于主档 §5 批 5)
90 天历史数据**不支持**本回测:改革前 r4 各阶段 top-1 采样 → 上游看多 × r4_final
同日同 code 配对仅 6 对(suppressed 5 / survived 0 / absent 1)。n=5 压降组
t5_alpha +2.08 · 胜率 80% = 弱方向证据(指向"压错"),不足以行动。
**裁定:0.6 权重维持现状** · 改革后 r4_final 逐候选全量 verdict(批 1)积累 ≥4 周
(预计 ≥40 配对)后重跑本脚本 → 数据定去留(与 KPI 复查日合并 · 2026-08-09±)。

## 预注册判定规则(防 HARKing · 复查日照此判 · 不得看数据后改规则)
配对口径:上游(r4_early_scan/r4_consensus)看多(buy 侧 action 或 confidence≥7)
的 code-day,与 r4_final 同日同 code verdict 配对:
- survived  = r4_final 给 buy/conditional_buy
- suppressed = r4_final 有行但给 hold/observe 侧(裁决庭压降 = Agent E 0.6 +
  stress-test 链级综合效应 · 无法归因单 agent · 故名"魔鬼代言链"回测)
- absent_in_final = r4_final 无行(改革后全量 verdict 应≈0 · 若仍多 = verdict 记录漏)
判定(两组 with_alpha 各 ≥15 才判 · 否则 insufficient_data 维持现状):
1. suppressed avg_t5_alpha < 0 且 < survived → 压对 → 0.6 保留
2. suppressed avg_t5_alpha > +1.0 且 > survived → 系统性错杀 → 提案:Agent E 输出
   降 informational(不再压 action/信心)· 用户拍板
3. 其余(方向不清)→ 0.6 保留 + 下一复查周期再看

用法:uv run python scripts/agent_e_retention_backtest.py [--days 90]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.db.pool import db_session  # noqa: E402

_SQL = """
WITH upstream AS (
    SELECT DISTINCT ON (stock_code, (decision_date AT TIME ZONE 'Asia/Shanghai')::date)
           stock_code, (decision_date AT TIME ZONE 'Asia/Shanghai')::date AS cn_day,
           action_type AS up_action, confidence AS up_conf, task_id AS up_task,
           decision_date AS up_ts
    FROM decisions
    WHERE task_id IN ('r4_early_scan', 'r4_consensus') AND source = 'scheduled_task'
      AND domain = 'stocks' AND voided_at IS NULL
      AND decision_date >= CURRENT_DATE - %(days)s
      AND (action_type IN ('buy', 'conditional_buy') OR confidence >= 7)
    ORDER BY stock_code, cn_day, decision_date DESC
),
final AS (
    SELECT stock_code, (decision_date AT TIME ZONE 'Asia/Shanghai')::date AS cn_day,
           action_type AS fin_action, t5_alpha
    FROM decisions
    WHERE task_id = 'r4_final' AND source = 'scheduled_task' AND voided_at IS NULL
      AND decision_date >= CURRENT_DATE - %(days)s
),
paired AS (
    SELECT u.stock_code, u.cn_day, u.up_action, u.up_conf,
           f.fin_action, COALESCE(f.t5_alpha, u2.t5_alpha) AS t5_alpha,
           CASE WHEN f.stock_code IS NULL THEN 'absent_in_final'
                WHEN f.fin_action IN ('buy', 'conditional_buy') THEN 'survived'
                ELSE 'suppressed' END AS grp
    FROM upstream u
    LEFT JOIN final f ON f.stock_code = u.stock_code AND f.cn_day = u.cn_day
    LEFT JOIN LATERAL (
        SELECT t5_alpha FROM decisions d2
        WHERE d2.stock_code = u.stock_code AND d2.task_id = u.up_task
          AND (d2.decision_date AT TIME ZONE 'Asia/Shanghai')::date = u.cn_day
        ORDER BY d2.decision_date DESC LIMIT 1
    ) u2 ON TRUE
)
SELECT grp, COUNT(*) AS n,
       COUNT(t5_alpha) AS with_alpha,
       ROUND(AVG(t5_alpha)::numeric, 2) AS avg_t5_alpha,
       ROUND((COUNT(*) FILTER (WHERE t5_alpha > 0))::numeric
             / NULLIF(COUNT(t5_alpha), 0), 3) AS win_rate
FROM paired GROUP BY grp ORDER BY grp
"""

_MIN_N_PER_GROUP = 15  # 预注册:两组 with_alpha 各 ≥15 才判


def run(days: int = 90) -> dict[str, dict]:
    with db_session() as conn, conn.execute(_SQL, {"days": days}) as cur:
        rows = {str(r["grp"]): dict(r) for r in cur.fetchall()}

    print(f"=== Agent E/魔鬼代言链留任回测(近 {days} 天 · 预注册规则见 docstring)===")
    for grp in ("survived", "suppressed", "absent_in_final"):
        r = rows.get(grp)
        if r:
            print(
                f"  {grp:16s} n={r['n']:3d} with_alpha={r['with_alpha']:3d} "
                f"avg_t5_alpha={r['avg_t5_alpha']} win_rate={r['win_rate']}"
            )
        else:
            print(f"  {grp:16s} n=  0")

    sup = rows.get("suppressed", {})
    sur = rows.get("survived", {})
    sup_n = int(sup.get("with_alpha") or 0)
    sur_n = int(sur.get("with_alpha") or 0)
    if sup_n < _MIN_N_PER_GROUP or sur_n < _MIN_N_PER_GROUP:
        verdict = (
            f"insufficient_data(suppressed={sup_n}/survived={sur_n} · 各需 ≥{_MIN_N_PER_GROUP})"
            " → 0.6 权重维持现状 · 下一复查周期再跑"
        )
    else:
        sup_a = float(sup["avg_t5_alpha"])
        sur_a = float(sur["avg_t5_alpha"])
        if sup_a < 0 and sup_a < sur_a:
            verdict = "压对(suppressed α<0 且 <survived)→ 0.6 保留"
        elif sup_a > 1.0 and sup_a > sur_a:
            verdict = (
                "系统性错杀(suppressed α>+1.0 且 >survived)→ 提案:Agent E 输出降"
                " informational · 用户拍板"
            )
        else:
            verdict = "方向不清 → 0.6 保留 + 下一复查周期再看"
    print(f"\n判定:{verdict}")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Agent E 留任回测(DEC-163 批 5)")
    parser.add_argument("--days", type=int, default=90)
    run(parser.parse_args().days)
