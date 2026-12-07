"""权重置零遥测(轨2 · 每周日 17:30 · 0-LLM)—— ISSUE-0817C ④(2026-09-18 用户拍板).

## 为什么一组 Σ=1 的权重要用置零来测

阈值至少能问「它触发过没有」;**一组权重永远在生效、永远不报错**,注册表的三向判据
(触顶 / 恒 0 / 恒 100%)对它一条都不适用。唯一能问的是:**把某一维的权重置零,输出会变多少?**

    变化 ≈ 0  ⇒ 这一维在**装饰**,不在决策
    变化很大  ⇒ 它实际在单独定调,而它的数据质量就是画像的天花板
    出分→None ⇒ 承重墙(抽掉整个画像出不了分)—— 单独计数,不混进均值

每维一行 `probe_value(常量键, value=均变, dim=…, present=…, killed=…, n=…)`,`constants_job` 17:50 照常聚合
(judgment 类只摆读数不下命中判断)。本 job **只报不改**(用户 2026-08-16:「权重和阈值的修复一定要对现在
最新的系统设计有帮助再修复」)。手动看细表:`uv run python scripts/probe_persona_weight_ablation.py`。

## 口径(与脚本同一份实现 · 不许各写一份)

- chip_persona:`combine_persona` 对 null 信号做重归一 ⇒ 一维恒 null 时置零必然零变化,只能读成「没数据」;
  有数据时置零 = 权重摊给其余维,变化量才是它的影响力。
- early_footprint:`compute_composite` 缺源 = 0 贡献、不重归一 ⇒ 置零一维 = 直接少掉 `w × sub_score`,
  均变就是它的平均贡献;`present=False` 的维同样只能读成「没数据」。
"""

from __future__ import annotations

import statistics
from typing import Any

from src.core.const_probe import probe_value
from src.core.logging import get_logger
from src.db.pool import db_session
from src.fetch.chip_persona import (
    HOTMONEY_WEIGHTS,
    INST_WEIGHTS,
    NT_WEIGHTS,
    QUANT_WEIGHTS,
    RETAIL_WEIGHTS,
    combine_persona,
)
from src.fetch.early_footprint import SIGNAL_KEYS
from src.fetch.early_footprint import WEIGHTS as FOOTPRINT_WEIGHTS
from src.scheduler.registry import scheduled_job

logger = get_logger("rule_engine")

#: persona 组名 → 权重(注册表键 `chip_persona.<GROUP>_WEIGHTS`)
PERSONA_GROUPS: dict[str, dict[str, float]] = {
    "retail": RETAIL_WEIGHTS,
    "hotmoney": HOTMONEY_WEIGHTS,
    "inst": INST_WEIGHTS,
    "quant": QUANT_WEIGHTS,
    "nt": NT_WEIGHTS,
}
PERSONA_KEY = {g: f"chip_persona.{g.upper()}_WEIGHTS" for g in PERSONA_GROUPS}
FOOTPRINT_KEY = "early_footprint.WEIGHTS"


def ablate_persona(
    sig_lists: list[dict[str, Any]], weights: dict[str, float]
) -> list[dict[str, Any]]:
    """一组 persona 的逐维置零读数(纯函数)· 每维 {dim, w, present, n, mean_delta, max_delta, killed}."""
    base = [combine_persona(s, weights)[0] for s in sig_lists]
    out: list[dict[str, Any]] = []
    for dim in weights:
        present = sum(1 for s in sig_lists if (s.get(dim) or {}).get("score") is not None)
        ablated = {k: (0.0 if k == dim else v) for k, v in weights.items()}
        new = [combine_persona(s, ablated)[0] for s in sig_lists]
        deltas = [
            abs(a - b) for a, b in zip(base, new, strict=False) if a is not None and b is not None
        ]
        killed = sum(1 for a, b in zip(base, new, strict=False) if a is not None and b is None)
        out.append(
            {
                "dim": dim,
                "w": weights[dim],
                "present": present,
                "n": len(sig_lists),
                "mean_delta": round(statistics.fmean(deltas), 4) if deltas else 0.0,
                "max_delta": round(max(deltas), 4) if deltas else 0.0,
                "killed": killed,
            }
        )
    return out


def ablate_footprint(
    signal_rows: list[dict[str, Any]], weights: dict[str, float]
) -> list[dict[str, Any]]:
    """early_footprint 综合分逐维置零(纯函数 · composite ∈ [0,1] · 缺源 0 贡献不重归一)."""
    out: list[dict[str, Any]] = []
    for dim in SIGNAL_KEYS:
        w = float(weights.get(dim, 0.0))
        subs = [float((r.get(dim) or {}).get("sub_score") or 0.0) for r in signal_rows]
        present = sum(1 for r in signal_rows if (r.get(dim) or {}).get("present"))
        deltas = [w * sub for sub in subs]
        out.append(
            {
                "dim": dim,
                "w": w,
                "present": present,
                "n": len(signal_rows),
                "mean_delta": round(statistics.fmean(deltas), 4) if deltas else 0.0,
                "max_delta": round(max(deltas), 4) if deltas else 0.0,
                "killed": 0,
            }
        )
    return out


def load_persona_signal_lists(conn: Any) -> dict[str, list[dict[str, Any]]]:
    """`chip_persona_daily` 最新一日 → {组名: [该组 signals dict …]}(落库形态见脚本 docstring)."""
    with conn.execute(
        "SELECT signals FROM chip_persona_daily WHERE trade_date = (SELECT MAX(trade_date) FROM chip_persona_daily)"
    ) as cur:
        rows = [dict(r) for r in cur.fetchall()]
    out: dict[str, list[dict[str, Any]]] = {g: [] for g in PERSONA_GROUPS}
    for r in rows:
        raw = r.get("signals")
        if not isinstance(raw, dict):
            continue
        for g in PERSONA_GROUPS:
            outer = raw.get(g)
            grp = outer.get("signals") if isinstance(outer, dict) else None
            if isinstance(grp, dict):
                out[g].append(grp)
    return out


def load_footprint_signal_rows(conn: Any) -> list[dict[str, Any]]:
    with conn.execute(
        "SELECT signals FROM early_footprint_scores WHERE score_date = (SELECT MAX(score_date) FROM early_footprint_scores)"
    ) as cur:
        return [r["signals"] for r in cur.fetchall() if isinstance(r["signals"], dict)]


def run_weight_ablation() -> dict[str, Any]:
    """跑一轮 · 每维一行探针 · 返 {groups: {组: 维数}, footprint_dims, skipped}."""
    res: dict[str, Any] = {"groups": {}, "footprint_dims": 0, "skipped": []}
    with db_session() as conn:
        persona = load_persona_signal_lists(conn)
        fp_rows = load_footprint_signal_rows(conn)
    for g, weights in PERSONA_GROUPS.items():
        sig_lists = persona.get(g) or []
        if not sig_lists:
            res["skipped"].append(g)
            continue
        for d in ablate_persona(sig_lists, weights):
            probe_value(
                PERSONA_KEY[g],
                value=d["mean_delta"],
                **{k: v for k, v in d.items() if k != "mean_delta"},
            )
        res["groups"][g] = len(weights)
    if fp_rows:
        for d in ablate_footprint(fp_rows, FOOTPRINT_WEIGHTS):
            probe_value(
                FOOTPRINT_KEY,
                value=d["mean_delta"],
                **{k: v for k, v in d.items() if k != "mean_delta"},
            )
        res["footprint_dims"] = len(SIGNAL_KEYS)
    else:
        res["skipped"].append("early_footprint")
    logger.info(f"weight_ablation · {res}")
    return res


@scheduled_job(trigger="cron", operation="weight_ablation", day_of_week="sun", hour=17, minute=30)
def job_weight_ablation() -> dict[str, Any]:
    """北京每周日 17:30 · 权重置零遥测(排在 17:50 常量双轨遥测前 · 含非交易日)."""
    return run_weight_ablation()


__all__ = [
    "FOOTPRINT_KEY",
    "PERSONA_GROUPS",
    "PERSONA_KEY",
    "ablate_footprint",
    "ablate_persona",
    "run_weight_ablation",
]
