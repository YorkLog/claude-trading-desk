"""EV 两项(概率 p / 轨道赔率)的**可行性判据** —— 阶段 3 L2/L3 的「等到了没有」探针。

## 它回答什么(与已有体检的分工 · 铁律 36.3)

| 谁 | 问题 |
|---|---|
| `calibration_metrics_daily`(18:10 · 已有) | **现在这个 p 好不好**(BSS / ECE / 分辨率) |
| **本探针** | **换成什么会更好,以及现在够不够样本去判断** |

## 三关(判据写在前面 · 铁律 42)

- **关①离散度**:各维度桶间方差 / 二项期望方差。样本内先看有没有结构。
- **关②置换零分布**:打乱 win 标签重算 N 次 → 单尾 p。🔴 k 小时比值方差极大,
  **没有零分布就不能读比值** —— 实证:`holding_horizon` 比值 N 看着不错,
  而零分布 p95=2.99 ⇒ 单尾 p=0.205 = 噪声。
- **关③留出 AUC**:时间切 70/30,训练桶胜率当分数,bootstrap CI。
  🔴 **必须用 AUC 不用 Brier**(铁律 42.4):留出期基率相对训练期漂移显著时
  (实测 16.1pp),Brier 的校准项会压倒区分项 ⇒ 任何把 p 整体压低的维度都会"改善",
  与它有没有区分度无关(实证:`regime` 置换关是噪声,Brier 却排第二)。

## 关④·赔率样本(L3)
买侧 × 分轨 × t5 成熟的 `playbook_outcomes` 计数,对照「估到 ±X pp 需要多少笔」。

## 🔴 本探针无法区分的情况(铁律 42.2)
① 维度间共线(`candidate_source` 与 `task_id` 基本同源)⇒ AUC **不能相加**;
② 单一时间切点 ⇒ 读到的是「这一段」不是「通常」;
③ 区分度 ≠ 可下注(还要过赔率与仓位函数);
④ `task_id` 这类**渠道维度**即使通过,也可能因任务拓扑变更而不可外推 ——
   实证 2026-08-16:它 AUC N 是靠 7 个已在 v4 停用的任务算出来的,
   而 v4 现役的 `daily_council` / `overnight_sentinel` 训练样本 = 0。
   **⇒ 通过关③的维度仍须人工核一遍「这些桶在今天还存在吗」。**

基线读数 @2026-08-16(首跑)见 `docs/audits/RESULT-2026-08-16-phase3-feasibility.md`。
"""

from __future__ import annotations

import math
import random
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ⚠️ Windows 控制台默认 GBK ⇒ 输出里的 ✅/🔴 会抛 UnicodeEncodeError。
# 🔴 崩的会是「全绿」那条路径(2026-08-16 `verify_data_contracts` 真栽过一次)。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from src.db.action_semantics import alpha_is_win, win_direction_for_row  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.winrate_strata import _fetch_decisions, _matched_alpha  # noqa: E402

#: 候选维度 —— 必须是**决策当时就拿得到**的(算得出但当时拿不到 = 用不了)
DIMS = (
    "holding_horizon",  # ← 现行 p 的唯一维度(对照组)
    "candidate_source",
    "position_role",
    "direction_key",
    "task_id",
    "link_role",
    "regime",
    "action_type",
    "confidence",
    "entry_stage",
)
MIN_BUCKET_N = 15
N_PERM = 2000
N_BOOT = 2000
#: 固定种子:同一份数据重跑必须给同一个答案(否则「有没有变化」读不出来)
SEED = 20260816
TRAIN_FRAC = 0.70

#: 🔴 PLAN 7.2(2026-09-03)· **买侧不再按 leg 名枚举** —— 原写
#: `BUY_LEGS = ("open_range", "pullback_entry", "auction")`,那是台账里 side 口径之外
#: 的第二套判据:上线 `playbook_outcomes.side` 之后会出现「探针按 leg 判买侧、周会按 side
#: 判买侧」两套答案,而**两边都不报错**。改为与 `execution_shortfall._SQL_NOT_FILLED`
#: 同一口径:`COALESCE(po.side, tl.arm_side) = 'buy'`(`po.side` 存量全 NULL ⇒ 必须回退)。


def _ratio(pairs: list[tuple[str, bool]]) -> float | None:
    """观测桶间方差 / 二项期望方差。None = 有效桶 <2 或退化。"""
    b: dict[str, list[bool]] = defaultdict(list)
    for k, w in pairs:
        b[k].append(w)
    kept = {k: v for k, v in b.items() if len(v) >= MIN_BUCKET_N}
    if len(kept) < 2:
        return None
    n = sum(len(v) for v in kept.values())
    p = sum(sum(v) for v in kept.values()) / n
    if p in (0.0, 1.0):
        return None
    obs = sum(len(v) * (sum(v) / len(v) - p) ** 2 for v in kept.values()) / n
    exp = p * (1 - p) * (len(kept) - 1) / n
    return obs / exp


def _auc(scored: list[tuple[float, bool]]) -> float | None:
    """并列计 0.5(Mann-Whitney U 口径)· n<400 时 O(n²) 完全够,免去并列秩的坑。"""
    pos = [s for s, w in scored if w]
    neg = [s for s, w in scored if not w]
    if not pos or not neg:
        return None
    tot = sum(1.0 if a > b else (0.5 if a == b else 0.0) for a in pos for b in neg)
    return tot / (len(pos) * len(neg))


def load_matured() -> list[dict[str, Any]]:
    """成熟 + 有 win 方向 + 有日期,按时间排序。取数复用 winrate_strata(铁律 36.3)。"""
    out = []
    for raw in _fetch_decisions(3650):
        r = dict(raw)
        a = _matched_alpha(r)
        if a is None or r.get("decision_date") is None:
            continue
        d = win_direction_for_row(r)
        if d is None:  # phantom_purge 等无方向行整行排除
            continue
        r["_win"] = bool(alpha_is_win(a, d))
        out.append(r)
    out.sort(key=lambda x: x["decision_date"])
    return out


def run_prob(mat: list[dict[str, Any]]) -> None:
    rng = random.Random(SEED)
    print(
        f"\n{'=' * 96}\nL2 · 概率项:{len(mat)} 行 · {mat[0]['decision_date'].date()} ~ {mat[-1]['decision_date'].date()}"
    )
    cut = int(len(mat) * TRAIN_FRAC)
    tr, te = mat[:cut], mat[cut:]
    base_p = sum(r["_win"] for r in tr) / len(tr)
    te_p = sum(r["_win"] for r in te) / len(te)
    print(
        f"训练 {len(tr)} / 留出 {len(te)} · 训练 pooled={base_p:.4f} · 留出实测={te_p:.4f}"
        f" · 基率漂移 {abs(te_p - base_p) * 100:.1f}pp ⇒ **必须用 AUC 不用 Brier**(铁律 42.4)"
    )
    print(
        f"\n{'维度':<20}{'超噪声比':<10}{'置换 p':<10}{'留出 AUC':<11}{'95% CI':<20}{'回落率':<9}{'判'}"
    )
    print("-" * 96)
    for dim in DIMS:
        pairs = [(str(r[dim]), r["_win"]) for r in mat if r.get(dim) not in (None, "")]
        obs = _ratio(pairs)
        if obs is None:
            print(f"{dim:<20}{'—':<10}有效桶 <2")
            continue
        keys = [k for k, _ in pairs]
        wins = [w for _, w in pairs]
        null = []
        for _ in range(N_PERM):
            rng.shuffle(wins)
            v = _ratio(list(zip(keys, wins, strict=True)))
            if v is not None:
                null.append(v)
        pval = sum(1 for v in null if v >= obs) / len(null) if null else float("nan")

        tab_src: dict[str, list[bool]] = defaultdict(list)
        for r in tr:
            v = r.get(dim)
            if v not in (None, ""):
                tab_src[str(v)].append(r["_win"])
        tab = {k: sum(v) / len(v) for k, v in tab_src.items() if len(v) >= MIN_BUCKET_N}
        if not tab:
            print(f"{dim:<20}{obs:<10.2f}{pval:<10.4f}训练无 ≥{MIN_BUCKET_N} 桶")
            continue
        scored, fell = [], 0
        for r in te:
            v = r.get(dim)
            p = tab.get(str(v)) if v not in (None, "") else None
            if p is None:
                p, fell = base_p, fell + 1
            scored.append((p, r["_win"]))
        a = _auc(scored)
        if a is None:
            print(f"{dim:<20}{obs:<10.2f}{pval:<10.4f}留出全赢或全输")
            continue
        boots = []
        for _ in range(N_BOOT):
            s = [scored[rng.randrange(len(scored))] for _ in range(len(scored))]
            v = _auc(s)
            if v is not None:
                boots.append(v)
        boots.sort()
        lo, hi = boots[int(len(boots) * 0.025)], boots[int(len(boots) * 0.975)]
        ok_perm, ok_auc = pval < 0.05, lo > 0.5
        mark = (
            "✅ 两关过" if (ok_perm and ok_auc) else ("~ 单关过" if (ok_perm or ok_auc) else "❌")
        )
        print(
            f"{dim:<20}{obs:<10.2f}{pval:<10.4f}{a:<11.4f}[{lo:.4f}, {hi:.4f}]   "
            f"{fell / len(te) * 100:<9.1f}{mark}"
        )
    print("\n🔴 通过关③的维度仍须人工核「这些桶在今天还存在吗」(见 docstring 判据④)。")


def run_odds() -> None:
    print(f"\n{'=' * 96}\nL3 · 赔率项:买侧 × 分轨 × t5 成熟")
    with db_session() as c:
        rows = [
            dict(r)
            for r in c.execute(
                "SELECT po.track, po.leg, po.t5_ret, "
                "       COALESCE(po.side, tl.arm_side) AS side "
                "FROM playbook_outcomes po "
                "LEFT JOIN trigger_ledger tl ON tl.trigger_id = po.trigger_id "
                "WHERE po.outcome = 'not_executed'"
            )
        ]
    buy = [r for r in rows if r["side"] == "buy"]
    print(
        f"fired 且有 basis 的行 {len(rows)} · 其中买侧 {len(buy)} · "
        f"side 判不出 {sum(1 for r in rows if r['side'] is None)}"
    )
    by: dict[str, list[float]] = defaultdict(list)
    for r in buy:
        if r["t5_ret"] is not None:
            by[str(r["track"] or "—")].append(float(r["t5_ret"]))
    allv = [float(r["t5_ret"]) for r in rows if r["t5_ret"] is not None]
    sd = st.stdev(allv) if len(allv) > 1 else float("nan")
    print(f"全样本 t5 收益 σ = {sd:.2f}%(n={len(allv)})\n")
    print(f"{'轨':<10}{'买侧 t5 成熟 n':<16}{'距 ±3pp 所需 47 还差'}")
    need3 = math.ceil((1.96 * sd / 3.0) ** 2) if sd == sd else None
    for tk in ("swing", "t1", "core"):
        n = len(by.get(tk, []))
        gap = (need3 - n) if need3 else None
        print(f"{tk:<10}{n:<16}{gap if gap and gap > 0 else '已够'}")
    if need3:
        print(
            f"\n口径:σ={sd:.2f}% ⇒ ±3.0pp 需 n={need3} · ±2.0pp 需 "
            f"{math.ceil((1.96 * sd / 2.0) ** 2)} · ±1.0pp 需 {math.ceil((1.96 * sd / 1.0) ** 2)}"
        )
    print(
        "⚠️ ±3pp 对 `swing (12.0, 8.0)` = win 端 12±3,**区间宽到足以翻转 EV 符号** ——"
        "它只是「能开始说话」的门槛,不是「够用」。"
    )


def main() -> None:
    mat = load_matured()
    if not mat:
        print("无成熟样本")
        return
    run_prob(mat)
    run_odds()


if __name__ == "__main__":
    main()
