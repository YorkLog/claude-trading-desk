"""实验① 机械锚翻转率(v6 组B · 2026-08-27)· 预注册 = PREREG-2026-08-27-exp1-mech-anchor-flip.md

⚠️ 跑完不许改判据(铁律 42/44 · 预注册模板反向条款)。

机械锚口径(用户 2026-08-27 已裁 · #145):
    同行业 forward PE 中位数 × 2027E 共识 EPS(下一完整财年滚动)
    弃权三条:亏损(eps≤0)/ 无共识 / 行业分类可疑(industry NULL 或同业共识成员 <3)
    → no_anchor 归 LLM 备忘批

用法:
    uv run python scripts/exp1_mech_anchor_flip.py --gap-check # 同环倍数极差缺口检查器(只读 · 只报不改)

⚪ 2026-10-29:实验本体(读 `coverage_dossier` 算翻转率)随档案表 DROP 删除(0320 · DEC-218 §4.6 contract)·
结果早已落 `docs/audits/RESULT-2026-08-27-exp1-mech-anchor-flip.md`;`--gap-check` 不带也一样跑缺口检查。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import json
import statistics
from typing import Any

from src.db.pool import db_session

MIN_PEERS = 3  # 同业共识成员下限(<3 = 行业分类可疑档 → no_anchor)
GAP_RATIO_THRESHOLD = 1.5  # 同环倍数极差报告线(p90/p10 · 只报不改)


def _industry_forward_pe(conn: Any) -> dict[str, dict[str, Any]]:
    """行业 → {median_fpe, n, p10, p90}(成员 = eps2027>0 且现价>0 · 现价 = 最新 close)"""
    with conn.execute(
        """
        WITH latest AS (
            SELECT DISTINCT ON (code) code, close
            FROM daily_quotes
            WHERE trade_date >= CURRENT_DATE - 14
            ORDER BY code, trade_date DESC
        )
        SELECT s.industry, s.code, l.close / s.consensus_eps_2027 AS fpe
        FROM stocks s JOIN latest l ON l.code = s.code
        WHERE s.consensus_eps_2027 IS NOT NULL AND s.consensus_eps_2027 > 0
          AND l.close > 0 AND s.industry IS NOT NULL
        """
    ) as cur:
        rows = [dict(r) for r in cur.fetchall()]
    by_ind: dict[str, list[float]] = {}
    for r in rows:
        by_ind.setdefault(str(r["industry"]), []).append(float(r["fpe"]))
    out: dict[str, dict[str, Any]] = {}
    for ind, fpes in by_ind.items():
        fpes = sorted(f for f in fpes if 0 < f < 500)  # 剔除极端污染值(fpe>500 = 数据脏)
        if not fpes:
            continue
        n = len(fpes)
        p10 = fpes[max(0, int(n * 0.1) - 1)] if n >= 3 else fpes[0]
        p90 = fpes[min(n - 1, int(n * 0.9))] if n >= 3 else fpes[-1]
        out[ind] = {
            "median_fpe": statistics.median(fpes),
            "n": n,
            "p10": p10,
            "p90": p90,
            "gap_ratio": round(p90 / p10, 2) if p10 > 0 else None,
        }
    return out


def run_gap_check() -> list[dict[str, Any]]:
    """同环倍数极差缺口检查器(0816O 正解 · 零外调只报不改)· p90/p10 > 1.5x 报"""
    with db_session() as conn:
        ind_pe = _industry_forward_pe(conn)
    gaps = [
        {
            "industry": ind,
            **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in st.items()},
        }
        for ind, st in sorted(ind_pe.items())
        if st["n"] >= MIN_PEERS and st["gap_ratio"] and st["gap_ratio"] > GAP_RATIO_THRESHOLD
    ]
    print(
        json.dumps(
            {"industries_covered": len(ind_pe), "gap_flagged": len(gaps), "rows": gaps[:30]},
            ensure_ascii=False,
            indent=1,
        )
    )
    return gaps


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--gap-check", action="store_true")
    args = ap.parse_args()
    # 实验模式(读 `coverage_dossier` 算机械锚翻转率)随档案表 DROP 删除(0320 · DEC-218 §4.6 contract ·
    # 2026-10-29);结果已落 `docs/audits/RESULT-2026-08-27-exp1-mech-anchor-flip.md`。只剩缺口检查器。
    run_gap_check()
