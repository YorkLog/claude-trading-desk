"""`decision_winrate_strata` 换有效独立样本数口径 → **真实翻转清单**(不是外推)

## 它回答什么

`pending_work#143` 待用户拍板:卡面那格(略)(DEC-171 用来替代
confidence 的唯一载体)要不要也按**有效独立样本数**判 `insufficient`?

2026-08-16 首次登记时给的是**外推**(按轨道折算比例 2x/3x/5x ⇒ 28/42/55 格)。
用户拍板(略)⇒ 本脚本逐格真算,不外推。

## 口径(与 DEC-193 P4 同一套 · `src.analytics.sample_uniqueness`)

每个 (tn_field, stratum_dim, stratum_value) 格 → 取它对应的 `decisions` 行 →
两级折减(时间维 LdP 平均唯一性**按标的分组** + 横截面 Kish 设计效应)→ `n_eff`。
判据仍是 `winrate_strata.MIN_SAMPLE`(=5),**只换 n 的口径,不动阈值** ——
同时改两个就分不清哪个造成了变化。

⚠️ **本脚本不写库**,只出清单。按需跑:
    uv run python scripts/probe_strata_effective_flip.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from src.analytics.sample_uniqueness import Label, effective_sample_size  # noqa: E402
from src.db.action_semantics import NO_DIRECTION_SQL_IN  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.winrate_strata import MIN_SAMPLE  # noqa: E402

#: tn_field → 标签窗交易日数(与 `_TN_ALPHA_COL` 同源)· 真核 tn_field 只有 t1/t5/t20
_TN_BARS = {"t1": 1, "t5": 5, "t20": 20}

#: strata 维 → `decisions` 上对应的列。真核 2026-08-16:10 个维里 **6 个在 decisions 上直接有列**,
#: 另 4 个(`confidence_bucket` 派生 / `entry_stage` `link_role` 来自档案 / `regime` 来自 daily_regime)
#: 需要 join 或分桶才算得出 ⇒ 本版**如实跳过并计数**,不拿近似值冒充。
_DIM_COL = {
    "action_type": "action_type",
    "candidate_source": "candidate_source",
    "direction_key": "direction_key",
    "holding_horizon": "holding_horizon",
    "position_role": "position_role",
    "task_id": "task_id",
}

# 仅信任常量拼入(NO_DIRECTION_SQL_IN 是模块级字面量 · 无用户输入)· 铁律 38③:内无裸 `%`
_SQL = f"""
    SELECT decision_date::date AS d, stock_code, holding_horizon, action_type,
           confidence, candidate_source, direction_key, position_role, task_id,
           t1_alpha, t5_alpha, t20_alpha,
           target_position_pct, position_before
    FROM decision_observations
    WHERE decision_date >= CURRENT_DATE - 180
      AND domain = 'stocks' AND voided_at IS NULL
      AND source = 'scheduled_task'
      AND decision_class IS DISTINCT FROM 'execution'
      AND action_type NOT IN {NO_DIRECTION_SQL_IN}
"""

_SQL_STRATA = """
    SELECT tn_field, stratum_dim, stratum_value, matured_n, win_rate_pct, insufficient
    FROM decision_winrate_strata
    WHERE score_date = (SELECT max(score_date) FROM decision_winrate_strata)
    ORDER BY tn_field, stratum_dim, stratum_value
"""

_SQL_CAL = (
    "SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date >= CURRENT_DATE - 200 ORDER BY 1"
)


def main() -> int:
    with db_session() as c:
        with c.execute(_SQL_STRATA) as cur:
            cells = [dict(r) for r in cur.fetchall()]
        with c.execute(_SQL) as cur:
            decs = [dict(r) for r in cur.fetchall()]
        with c.execute(_SQL_CAL) as cur:
            cal = {dict(r)["trade_date"]: i for i, r in enumerate(cur.fetchall())}

    last = max(cal.values()) if cal else 0

    def _bar(d: Any) -> int | None:
        if d in cal:
            return cal[d]
        later = [i for dd, i in cal.items() if dd > d]
        return min(later) if later else None

    print(
        f"最新 score_date 的格 {len(cells)} 个 · decisions 近 180 天 {len(decs)} 行 · MIN_SAMPLE={MIN_SAMPLE}\n"
    )

    have = [c_ for c_ in cells if not c_["insufficient"]]
    flips: list[dict[str, Any]] = []
    unmapped = 0
    for cell in have:
        dim = str(cell["stratum_dim"])
        col = _DIM_COL.get(dim, "__missing__")
        if col is None or col == "__missing__":
            unmapped += 1
            continue
        val = str(cell["stratum_value"])
        tn = str(cell["tn_field"])
        bars = _TN_BARS.get(tn, 1)
        alpha_col = f"{tn}_alpha"
        sub = [r for r in decs if str(r.get(col)) == val and r.get(alpha_col) is not None]
        labels = []
        for r in sub:
            i = _bar(r["d"])
            if i is None:
                continue
            labels.append(
                Label(
                    key=str(r.get("stock_code") or "?"),
                    start=i,
                    end=min(i + bars, last),
                    cluster=str(r["d"]),
                    outcome=1.0 if float(r[alpha_col]) > 0 else 0.0,
                )
            )
        if not labels:
            continue
        ess = effective_sample_size(labels)
        would_flip = ess.n_eff < MIN_SAMPLE
        flips.append(
            {
                "tn": tn,
                "dim": dim,
                "val": val,
                "nominal": int(cell["matured_n"]),
                "n_eff": round(ess.n_eff, 2),
                "uniq": round(ess.mean_uniqueness, 3),
                "deff": round(ess.design_effect, 2),
                "win_rate_pct": cell["win_rate_pct"],
                "flip": would_flip,
            }
        )

    flipped = [f for f in flips if f["flip"]]
    print(f"可映射并真算的格:{len(flips)} 个(维映射不到跳过 {unmapped} 个 —— 见 `_DIM_COL`)")
    print(f"🔴 **会从「有数」翻成「样本不足」的:{len(flipped)} 个**\n")
    if flips:
        print(
            f"{'tn':>4} {'维':18} {'值':16} {'名义n':>6} {'有效n':>7} {'唯一性':>7} {'DEFF':>5} {'现显示胜率':>10}  翻?"
        )
        print("-" * 92)
        for f in sorted(flips, key=lambda x: (not x["flip"], x["n_eff"])):
            print(
                f"{f['tn']:>4} {f['dim']:18} {str(f['val'])[:16]:16} {f['nominal']:>6} "
                f"{f['n_eff']:>7} {f['uniq']:>7} {f['deff']:>5} {str(f['win_rate_pct']):>10}  "
                f"{'🔴 翻' if f['flip'] else ''}"
            )
    print()
    print("⚠️ 只换 n 的口径,阈值仍是 MIN_SAMPLE=5(同时改两个就分不清哪个造成了变化)")
    print(
        "⚠️ 跳过的 4 个维:confidence_bucket(派生分桶)· entry_stage / link_role(来自档案)"
        "· regime(来自 daily_regime)—— 需 join 或分桶才算得出,**不拿近似值冒充**"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
