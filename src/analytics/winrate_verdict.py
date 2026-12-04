"""DEC-109 Phase 5 · 学习闭环证伪判决派生(纯函数 · 0 LLM · 0 DB · 可单测)

从 decision_winrate_strata 行(单 tn_field · 单 score_date)派生 edge 证伪判决:
- early_vs_mainstream:早期 vs 主流胜率差(**负 = edge 证伪信号** · 红队精神如实标)
- lead_vs_lag:龙头早期(leader+upstream+midstream)vs 跟随(downstream)胜率差(lead-lag edge 命门)
- confidence_calibration:各 confidence 桶实际胜率 vs 名义(gap 大=信心通胀)
(`position_role` 维的分层行照算照返、只剩历史行;不派生确信梯队判决 · DEC-340)

L6/L7 诚实:样本不足(matured<VERDICT_MIN_SAMPLE)**或构成格被 strata 自标 `insufficient`**
(逐格判据 = 有效独立样本数 n_eff · pending_work#143)→ verdict='insufficient_data'(不下证伪结论 ·
ISSUE-0823N:仪器不拿自己判为不可用的格子出结论)· **证伪判决需 4-6 周数据成熟**(brief L7)· 不假装已生效。

⚠️ DEC-122 批3-2(2026-06-10)· Wilson 95% 显著性守卫:edge 判决从二值(confirmed/falsified)
升三态 — 差值 Newcombe-Wilson 95% CI 含 0 → **'inconclusive'(样本不足以显著区分 · 非边际
信息 · 不应进决策叙事)**· 治 C3 噪声带内翻转(n=28 时 ±18pp · -21pp→+9pp 3 run 翻转实证)。

⚠️ DEC-213 §1.4(2026-09-03 · PLAN 4.13)· 出场质量读数 `derive_exit_quality`:
**DEC-123 的卖侧 win 只判方向** —— 卖完跌了就算判对 ⇒ 某股 XXXXXX「到过 135 卖在 110」
(峰→卖回吐 18pp)在账上是一个 win(L7 F-01)。本模块因此多产一份 capture / giveback 读数,
**要求与任何卖侧胜率并列出现**;单独念胜率会把回吐读成胜利。
🔴 `#768`(2026-09-28):读数单位是**周期**不是快照行 —— 先按 (account_id, code, cycle_seq) 取最新快照再数;
门槛只数「新周期」(closed_on ≥ 2026-09-04 ·用户2026-09-07 拍板 H · `pending_work #370`)。

⚠️ DEC-109 Phase 5 钦定(2026-06-02)· 不允许凭感觉删除 · 详见 DEC-109-*.md + DEC-122-*.md
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

from src.core.sample_size import SMALL_SAMPLE_N_EFF

#: 下证伪 / 校准结论的最小成熟样本 · DEC-272 起 = 全仓唯一小样本线(与 winrate_strata.MIN_SAMPLE 同源 · 原 5)
VERDICT_MIN_SAMPLE = SMALL_SAMPLE_N_EFF

_WILSON_Z = 1.96  # 95% 双侧


def _wilson_ci_p(p: float, n: int) -> tuple[float, float]:
    """Wilson score interval(95%)· 输入比例 p 与样本数 n · n<=0 返 (0,1) 全宽."""
    if n <= 0:
        return (0.0, 1.0)
    z = _WILSON_Z
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _wilson_ci(win: int, n: int) -> tuple[float, float]:
    """Wilson score interval(95%)· 返 (lower, upper) 比例 0-1 · n<=0 返 (0,1) 全宽."""
    if n <= 0:
        return (0.0, 1.0)
    return _wilson_ci_p(win / n, n)


def _newcombe_diff_ci(win_a: int, n_a: int, win_b: int, n_b: int) -> tuple[float, float]:
    """两比例差 p_a - p_b 的 Newcombe-Wilson 95% 区间(比例 0-1)· 文献标准方法."""
    return _newcombe_diff_ci_p(win_a / n_a, n_a, win_b / n_b, n_b)


def _newcombe_diff_ci_p(p1: float, n1: int, p2: float, n2: int) -> tuple[float, float]:
    """同上 · 输入比例 + 样本数(DEC-272:样本数可换成取整后的有效独立样本 n_eff,比例不变)."""
    l1, u1 = _wilson_ci_p(p1, n1)
    l2, u2 = _wilson_ci_p(p2, n2)
    d = p1 - p2
    lower = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    upper = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return (lower, upper)


def ci_sample_size(side: dict[str, Any]) -> tuple[int, str]:
    """区间用的样本数(DEC-272 · 纯函数):有 n_eff 用 round(n_eff)(≥1),没有退回名义 matured_n 并如实标口径.

    同日同簇的多条决策不是多个独立样本 ⇒ 用名义 n 算 Wilson / Newcombe 会把区间做窄、把噪声判成显著
    (`weekly_review` 名义 17 / 有效 1.0 的那格)。合并格的 n_eff 由 `_rollup` 给逐格之和 —— 同日簇跨格共享时
    它仍偏大(区间仍偏窄),但比名义 n 近。
    """
    n_eff = side.get("n_eff")
    if n_eff is not None:
        return max(1, round(float(n_eff))), "n_eff"
    return int(side.get("matured_n") or 0), "matured_n(无 n_eff · 区间偏窄)"


# lead-lag 归并(龙头早期 vs 跟随)
_LEAD_ROLES = ("leader", "upstream", "midstream")
_LAG_ROLES = ("downstream",)
_CONF_NOMINAL = {"1-3": 20.0, "4-6": 50.0, "7-8": 75.0, "9-10": 95.0}


# ══════════════════════════════════════════════════════════════════════════
# ⭐ DEC-213 §1.4 · 出场质量读数(capture / giveback)· PLAN 4.13 · 2026-09-03
# ══════════════════════════════════════════════════════════════════════════

#: 基线(n=20 个可算周期 · lane-L2 §2.2 `l2_q5.py` 现查 · DEC-213 §1.4 写进 job docstring)
EXIT_GIVEBACK_BASELINE: dict[str, float] = {
    "n": 20.0,
    "mean_pct": 12.7,
    "median_pct": 9.6,
    "sd_pct": 9.1,
}
#: 两样本比较的最小可检出差(pp)· 目标「中位 9.6 → <5」正处在可检出边缘
EXIT_GIVEBACK_MDE_PP = 5.6
#: ⇒ **n<20 只报趋势与 n**(铁律 42.1 · DEC-213 §1.4);任何 n 都不自动裁,要改出场系数 ⇒ 一句提案交用户(DEC-226)
EXIT_QUALITY_MIN_NEW_CYCLES = 20
EXIT_QUALITY_NEW_CYCLE_SINCE = date(2026, 9, 4)
EXIT_QUALITY_PERMANENT_EXCLUSIONS: dict[tuple[str, str, int], str] = {
    (
        "main",
        "688008",
        1,
    ): "DEC-173 前 4 笔减仓缺股数 ⇒ 出场均价不可信 ·用户2026-10-12 拍板永久剔除(#859)",
}


def permanent_exclusion_reason(account_id: Any, code: Any, cycle_seq: Any) -> str | None:
    """永久剔除名单查询 · 纯函数(写方给 `unmeasurable_reason` 加注 / 读方单列点名共用这一处)."""
    try:
        key = (str(account_id or "main"), str(code or ""), int(cycle_seq))
    except (TypeError, ValueError):
        return None
    return EXIT_QUALITY_PERMANENT_EXCLUSIONS.get(key)


#: 铁律 42.2「本判据无法区分」之一:持仓期 <3 日的周期(峰与出场几乎同刻,回吐无意义)
EXIT_SHORT_HOLD_DAYS = 3

#: 🔴 卖侧胜率**永远不许单独念**的那句话(周会 / 复盘 / 卡面引用它,别各写各的)
DIRECTION_ONLY_WIN_CAVEAT = (
    "DEC-123 卖侧 win 只判方向 —— 卖完跌了就算判对 ⇒ 「到过 135 卖在 110」在账上是 win"
    "(某股 XXXXXX 第二周期 · 峰→卖回吐 18pp · L7 F-01)。"
    "卖侧胜率必须与 capture_ratio / giveback_pct **并列念**,单独念它会把回吐读成胜利。"
)

#: 🔴 `unlinked` 必须自成一桶(2026-09-28 · `#768` 同批):`exit_quality_daily.origin` 的 CHECK 是四值
#:    (system / owner / mixed / unlinked · DEC-215 0216),而原元组只列三个 + `unknown`(= origin 为空)
#:    ⇒ `origin='unlinked'` 的周期进得了 `overall` 却从 `by_origin` 里**静默消失**(各桶之和 ≠ overall)。
#:    与 `realized_odds_by_origin` 同一套桶键(「归不了因就说归不了因」,不摊进任何一边)。
_ORIGIN_BUCKETS = ("system", "owner", "mixed", "unlinked", "unknown")


def _to_date(v: Any) -> date | None:
    """date / datetime / ISO 串 → date · 其余(含 None / 乱串)→ None(判不出就不算,不猜)."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str) and len(v) >= 10:
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def _is_new_cycle(row: dict[str, Any], since: date) -> bool:
    """`closed_on ≥ since` 才算新周期(拍板 H)· closed_on 缺 / 判不出 ⇒ 不计门(宁少计,不把老周期凑进门槛)."""
    d = _to_date(row.get("closed_on"))
    return d is not None and d >= since


def latest_row_per_cycle(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一周期的多行快照 ⇒ 只留 `as_of` 最新的一行 · 身份键 = (account_id, code, cycle_seq) · 纯函数.

    🔴 `#768`(2026-09-28 周会登记 · 真缺陷):`exit_quality_daily` 每交易日给每个周期落一行快照
    (开仓中每日一行;已平仓周期在 tN 回填期 60 个自然日内**每天重写一行**)⇒ 直接数行 = 数「快照天数」:
    生产现查 118 行 = 9 个周期(6 已平仓 / 3 开仓中),而读口按 `limit` 截断后数出
    5→2/3、30→16/14、200→70/48;更坏的是**一个新周期平仓后每天 +1 行,约 20 个交易日后
    `overall.n` 就到 20、verdict 翻成 `comparable` —— 一个周期凑出了 DEC-213 §1.4 的门槛**。
    读口 SQL 已按周期去重(`holdings_read.query_exit_quality_pg` · DISTINCT ON),这里再守一道:
    本函数是纯函数,调用方不止一个,谁传原始快照行都不该算错。

    ⚠️ 身份键不全(`code` 或 `cycle_seq` 缺)的行判不出属于哪个周期 ⇒ **原样保留、各算一个**
    (不猜合并 —— 把两个不同周期合成一个,和把一个周期数成二十个是同一类错)。
    同一周期两行 `as_of` 相同 ⇒ 取列表中靠后的那行(与 SQL `ORDER BY as_of DESC` 的任取一行同义)。
    """
    latest: dict[tuple[Any, str, str], dict[str, Any]] = {}
    keyless: list[dict[str, Any]] = []
    for r in rows:
        code, seq = r.get("code"), r.get("cycle_seq")
        if code is None or seq is None:
            keyless.append(r)
            continue
        key = (r.get("account_id"), str(code), str(seq))
        prev = latest.get(key)
        # ISO 日期串 / date 统一成串比大小(同为 YYYY-MM-DD 前缀 ⇒ 字典序 = 时间序);缺 as_of 视为最旧
        if prev is None or str(r.get("as_of") or "") >= str(prev.get("as_of") or ""):
            latest[key] = r
    return [*latest.values(), *keyless]


def _median(vals: list[float]) -> float | None:
    """中位数(空 → None)· 不引 statistics,保持本模块 0 依赖可单测。"""
    if not vals:
        return None
    xs = sorted(vals)
    n = len(xs)
    mid = n // 2
    return round(xs[mid] if n % 2 else (xs[mid - 1] + xs[mid]) / 2, 2)


def _mean(vals: list[float]) -> float | None:
    return round(sum(vals) / len(vals), 2) if vals else None


def _nums(rows: list[dict[str, Any]], key: str) -> list[float]:
    out: list[float] = []
    for r in rows:
        v = r.get(key)
        if v is None:
            continue
        try:
            out.append(float(v))
        except (TypeError, ValueError):
            continue
    return out


def _bucket_readout(
    rows: list[dict[str, Any]], *, new_since: date = EXIT_QUALITY_NEW_CYCLE_SINCE
) -> dict[str, Any]:
    """一个来源桶的出场质量读数 · 纯统计不下结论 · **入参须已按周期去重**(`n` 是周期数)."""
    gb, cap = _nums(rows, "giveback_pct"), _nums(rows, "capture_ratio")
    # ⚠️ 逐行配对,**不能**分别取两列再 zip:某行缺一边时两列长度不同 ⇒ 会跟错行(静默串位)
    mfe_gap: list[float] = []
    for r in rows:
        hi, cl = r.get("mfe_high"), r.get("mfe_close")
        if hi is None or cl is None:
            continue
        try:
            mfe_gap.append(float(hi) - float(cl))
        except (TypeError, ValueError):
            continue
    holds = [
        (r["closed_on"] - r["opened_on"]).days
        for r in rows
        if r.get("closed_on") is not None and r.get("opened_on") is not None
    ]
    # 🔴 方向胜率(2026-09-08 · `pending_work #433`)· **名字里带 `direction_only` 是刻意的**:
    #    它只答「这趟来回赚没赚」,答不了「卖得好不好」—— 「到过 135 卖在 110」在这里就是 win。
    #    ⇒ 它与 capture / giveback 同在一个 dict 里返回,且 `derive_exit_quality` 一定带上
    #    `direction_only_win_caveat`。**任何读方单独念这一个数都是错的**(DEC-123 / DEC-213 §1.4)。
    wins = 0
    win_measurable = 0
    for r in rows:
        ev, xv = r.get("entry_vwap"), r.get("exit_vwap")
        if ev is None or xv is None:
            continue
        try:
            ev_f, xv_f = float(ev), float(xv)
        except (TypeError, ValueError):
            continue
        if ev_f <= 0:
            continue
        win_measurable += 1
        if xv_f > ev_f:
            wins += 1
    return {
        "n": len(rows),
        "new_cycle_n": sum(1 for r in rows if _is_new_cycle(r, new_since)),
        "capture_ratio_median": _median(cap),
        "capture_ratio_mean": _mean(cap),
        "giveback_pct_median": _median(gb),
        "giveback_pct_mean": _mean(gb),
        # 「比现在的平均还差」的那一半 —— 与 `reflections.GIVEBACK_FAILURE_PCT` 同一条线
        "worse_than_baseline_n": sum(1 for v in gb if v >= EXIT_GIVEBACK_BASELINE["mean_pct"]),
        "target_touched_n": sum(1 for r in rows if r.get("target_touched") is True),
        "days_mfe_to_exit_median": _median(_nums(rows, "days_mfe_to_exit")),
        "post_exit_t5_median": _median(_nums(rows, "post_exit_t5")),
        # 🔴 t10 / t20 与 t5 同批返回(#433:周会表⑥ 四列里的两列,此前算得出但没人返)·
        #    「卖完之后跌了 = 卖对了」⇒ **负数是好事**,读方不许按 alpha 的符号习惯读。
        "post_exit_t10_median": _median(_nums(rows, "post_exit_t10")),
        "post_exit_t20_median": _median(_nums(rows, "post_exit_t20")),
        "win_measurable_n": win_measurable,
        "win_n": wins,
        "win_rate_direction_only_pct": (
            round(wins / win_measurable * 100.0, 2) if win_measurable else None
        ),
        # 铁律 42.2:两类「本判据无法区分」的周期,如实报数而不是悄悄混进均值
        "spike_gap_pp_median": _median(mfe_gap),
        "short_hold_n": sum(1 for d in holds if d < EXIT_SHORT_HOLD_DAYS),
    }


# rule:score.sell_win_direction_only
def derive_exit_quality(
    rows: list[dict[str, Any]],
    *,
    min_new_cycles: int = EXIT_QUALITY_MIN_NEW_CYCLES,
    new_cycle_since: date = EXIT_QUALITY_NEW_CYCLE_SINCE,
) -> dict[str, Any]:
    """从 `exit_quality_daily` 行派生出场质量读数 · 纯函数(0 DB / 0 LLM)。

    入参 = `exit_quality_daily` 的行(dict · 原始快照行也可以);**先按周期去重**
    (`latest_row_per_cycle` · `#768`),之后所有 `n` 都是**周期数**。
    **只取 `cycle_state='closed'` ∧ `measurable`** —— 开仓中的周期还没有出场价,
    `ledger_gap` 周期的均价不可信(DEC-213 §1.4「不猜」)。

    产出按 `origin` 分桶(`system` / `owner` / `mixed` / `unlinked` / `unknown`),因为
    **周会要的是「系统建议的出场」与「他自己的出场」两行并列**(4.13 验收),
    混在一起等于把两条不同的手在同一个平均里抵消。

    🔴 `verdict` 只有两态,**没有「好 / 坏」**:
    - `trend_only`:计门的新周期(`closed_on ≥ new_cycle_since` · 拍板 H)< `min_new_cycles`
      ⇒ 只报趋势,不与基线比(铁律 42.1)。基线 n=20 均 12.7 / sd 9.1 ⇒ 两样本 MDE ≈ 5.6pp,
      目标「中位 9.6 → <5」正在可检出边缘,样本不够时任何「变好了 / 变坏了」都是噪声。
    - `comparable`:新周期够了,`vs_baseline_pp`(**新周期**的回吐中位 − 基线中位)才有意义,且仍要看 MDE。
    `overall` = 全部可算已平仓周期(新 + 老 · 如实报);`new_cycles` = 计门那一群(同形读数)。
    """
    cycles = latest_row_per_cycle(rows)
    closed = [
        r
        for r in cycles
        if str(r.get("cycle_state")) == "closed" and r.get("measurable") is not False
    ]
    unmeasurable = [
        r for r in cycles if str(r.get("cycle_state")) == "closed" and r.get("measurable") is False
    ]
    excluded = [
        {
            "code": r.get("code"),
            "cycle_seq": r.get("cycle_seq"),
            "closed_on": str(r.get("closed_on")) if r.get("closed_on") else None,
            "why": why,
        }
        for r in unmeasurable
        if (
            why := permanent_exclusion_reason(
                r.get("account_id"), r.get("code"), r.get("cycle_seq")
            )
        )
    ]
    by_origin: dict[str, dict[str, Any]] = {}
    for bucket in _ORIGIN_BUCKETS:
        sub = [r for r in closed if (r.get("origin") or "unknown") == bucket]
        if sub:
            by_origin[bucket] = _bucket_readout(sub, new_since=new_cycle_since)

    overall = _bucket_readout(closed, new_since=new_cycle_since)
    new_cycles = _bucket_readout(
        [r for r in closed if _is_new_cycle(r, new_cycle_since)], new_since=new_cycle_since
    )
    enough = new_cycles["n"] >= int(min_new_cycles)
    gb_median = new_cycles["giveback_pct_median"]
    since_iso = new_cycle_since.isoformat()
    return {
        "verdict": "comparable" if enough else "trend_only",
        "overall": overall,
        # 计门的那一群(拍板 H)· 同 `overall` 形状 · `vs_baseline_pp` 用的是它的回吐中位
        "new_cycles": new_cycles,
        "new_cycle_since": since_iso,
        "by_origin": by_origin,
        # 计数单位 = 周期:输入快照行 → 去重后周期(两个数并列,读的人看得见去重做了什么)
        "input_rows_n": len(rows),
        "cycles_n": len(cycles),
        "unmeasurable_n": len(unmeasurable),
        # `#859`:永久剔除的周期单列点名(它们也计在 unmeasurable_n 里 · 两个数并排)
        "permanently_excluded": excluded,
        "open_n": sum(1 for r in cycles if str(r.get("cycle_state")) == "open"),
        "baseline": dict(EXIT_GIVEBACK_BASELINE),
        "mde_pp": EXIT_GIVEBACK_MDE_PP,
        "vs_baseline_pp": (
            round(gb_median - EXIT_GIVEBACK_BASELINE["median_pct"], 2)
            if (enough and gb_median is not None)
            else None
        ),
        "direction_only_win_caveat": DIRECTION_ONLY_WIN_CAVEAT,
        "note": (
            f"计数单位 = 周期,不是快照行(输入 {len(rows)} 行按 account_id+code+cycle_seq "
            f"取最新一行 → {len(cycles)} 个周期):可算已平仓周期 {overall['n']} 个,"
            f"其中计门的新周期(closed_on ≥ {since_iso} ·用户2026-09-07 拍板 H · 老周期不回补)"
            f"{new_cycles['n']} 个"
            + (
                f" ≥ {min_new_cycles} ⇒ 可与基线(中位 {EXIT_GIVEBACK_BASELINE['median_pct']})比,"
                f"但差值小于 MDE {EXIT_GIVEBACK_MDE_PP}pp 时仍不下结论(铁律 42.1)"
                if enough
                else f" < {min_new_cycles} ⇒ **只报趋势不与基线比**"
                f"(MDE {EXIT_GIVEBACK_MDE_PP}pp · DEC-213 §1.4 · 铁律 42.1)"
            )
            + f";可算周期里持仓期 <{EXIT_SHORT_HOLD_DAYS} 日 {overall['short_hold_n']} 个、"
            f"账本缺口不可算已平仓周期 {len(unmeasurable)} 个"
            f"(铁律 42.2 两类无法区分的周期,如实分开报)"
            + (
                ";其中永久剔除(用户拍板 · 不补数)"
                + "、".join(f"{x['code']} 周期 #{x['cycle_seq']}" for x in excluded)
                if excluded
                else ""
            )
        ),
    }


def _index(rows: list[dict[str, Any]], dim: str) -> dict[str, dict[str, Any]]:
    """{stratum_value: row} for a given dim."""
    return {str(r["stratum_value"]): r for r in rows if r.get("stratum_dim") == dim}


def _cell_unusable(row: dict[str, Any]) -> bool:
    """这一格**贡献了成熟样本**,却被生产方(`winrate_strata`)自己判为不可出率。

    两个信号取并 —— 生产侧两者等价(`compute_strata` / `compute_promise_hit_rate` 恰在
    `insufficient=True` 时把 `win_rate_pct` 置 NULL):
    ① `insufficient` 为真(pending_work#143 起由**有效独立样本数 n_eff** 判,不由行数判);
    ② `matured_n > 0` 而 `win_rate_pct` 为 NULL —— 读方投影哪天漏了 `insufficient` 列,靠它兜住。
    `matured_n == 0` 的格**不算**:它一行成熟样本都没贡献,不存在「用了不可用的数」。
    """
    if int(row.get("matured_n") or 0) <= 0:
        return False
    return bool(row.get("insufficient")) or row.get("win_rate_pct") is None


def _rollup(idx: dict[str, dict[str, Any]], values: tuple[str, ...]) -> dict[str, Any]:
    """跨多个层值归并 win_n/matured_n → 合并胜率(用底层计数 · 非平均胜率)。

    🔴 ISSUE-0823N(2026-09-18):**任一贡献了成熟样本的构成格被 strata 自标不可用 ⇒ 合并率 = None**
    (verdict 随之 `insufficient_data`),`insufficient_cells` 点名是哪几格。
    病根:本函数 06-02 出生时逐格 `insufficient` ⟺ `matured_n < 5`,合计行数够就能出率;
    pending_work#143(0147 · 08-16)把逐格判据换成 n_eff 后,这里仍只看合计行数 ⇒
    08-23 t20 `lag_follow` 拿一格 matured 47 / n_eff<5(格内胜率已是 NULL)的计数算出 87.23%,
    判了 `edge_falsified −54.98pp` —— 仪器用自己刚判为不可用的数,下了全轮最严厉的结论。
    ⚠️ 铁律 42.2 · 本判据无法区分「几格各自不足、合起来够」与「真不够」:合并后的 n_eff
    不能由逐格 n_eff 相加(同日簇跨格共享),读方投影里也没有 n_eff ⇒ 宁可不出结论,不猜。
    各格原始计数仍在 `strata[]` 里,证据一行不少,只是不替读者下这个结论。
    """
    present = [v for v in values if v in idx]
    matured = sum(int(idx[v].get("matured_n") or 0) for v in present)
    win = sum(int(idx[v].get("win_n") or 0) for v in present if idx[v].get("win_n") is not None)
    unusable = [v for v in present if _cell_unusable(idx[v])]
    rate = round(win / matured * 100, 2) if matured >= VERDICT_MIN_SAMPLE and not unusable else None
    # DEC-272 · 区间口径:贡献了成熟样本的格**全都**带 n_eff 才给合并 n_eff(逐格之和 · 上界);缺一格 ⇒ None
    contrib = [v for v in present if int(idx[v].get("matured_n") or 0) > 0]
    effs = [idx[v].get("n_eff") for v in contrib]
    n_eff = (
        round(sum(float(e) for e in effs if e is not None), 2)
        if contrib and all(e is not None for e in effs)
        else None
    )
    return {
        "matured_n": matured,
        "n_eff": n_eff,
        "win_n": win if matured else None,
        "win_rate_pct": rate,
        "insufficient_cells": unusable,
    }


def _edge(a: dict[str, Any], b: dict[str, Any], a_name: str, b_name: str) -> dict[str, Any]:
    """a vs b 胜率差 + 证伪判断(both 充足才下结论 · DEC-122 批3-2 加 Wilson 显著性守卫).

    判决三态(取代旧二值):
    - edge_confirmed:差值 95% CI 下界 > 0(显著为正)
    - edge_falsified:差值 95% CI 上界 < 0(显著为负 · 红队如实标)
    - inconclusive:CI 含 0(样本不足以显著区分 · **非边际信息** · 不进决策叙事)
    """
    ra, rb = a.get("win_rate_pct"), b.get("win_rate_pct")
    if ra is None or rb is None:
        # 🔴 ISSUE-0823N:原因要说对 —— matured 47 却印「成熟样本不足」会把读者引去等样本,
        #    而真因是那一格的有效独立样本不够(同日同簇),等多少行都未必解决。
        flagged = {
            a_name: list(a.get("insufficient_cells") or []),
            b_name: list(b.get("insufficient_cells") or []),
        }
        why: list[str] = []
        named = " · ".join(k if v == [k] else f"{k}={'/'.join(v)}" for k, v in flagged.items() if v)
        if named:
            why.append(
                f"构成格被 strata 自标 insufficient({named} · 有效独立样本 n_eff 不足 · "
                f"格内胜率=NULL)⇒ 不拿仪器自己判为不可用的数下结论 · 原始计数在 strata[] 可读"
            )
        short = [
            n
            for n, side in ((a_name, a), (b_name, b))
            if int(side.get("matured_n") or 0) < VERDICT_MIN_SAMPLE
        ]
        if short or not named:
            why.append(
                f"{'/'.join(short) or f'{a_name}/{b_name}'} 成熟样本不足(需 ≥{VERDICT_MIN_SAMPLE})"
            )
        return {
            "verdict": "insufficient_data",
            "edge_pct": None,
            f"{a_name}_win_rate_pct": ra,
            f"{b_name}_win_rate_pct": rb,
            f"{a_name}_matured_n": a.get("matured_n", 0),
            f"{b_name}_matured_n": b.get("matured_n", 0),
            "insufficient_cells": flagged,
            "note": ";".join(why) + " · 证伪判决需 4-6 周成熟",
        }
    edge = round(ra - rb, 2)
    n_a, n_b = int(a.get("matured_n") or 0), int(b.get("matured_n") or 0)
    # 🔴 DEC-272(2026-10-07 量尺体检):区间按**有效独立样本**算(有 n_eff 用 round(n_eff)),比例照名义计数;
    #    原写法拿名义 matured_n 进 Newcombe-Wilson ⇒ 同日同簇折减前的样本数,区间偏窄、显著性虚高。
    ci_n_a, basis_a = ci_sample_size(a)
    ci_n_b, basis_b = ci_sample_size(b)
    ci_lo, ci_hi = _newcombe_diff_ci_p(ra / 100.0, ci_n_a, rb / 100.0, ci_n_b)
    ci_lo_pp, ci_hi_pp = round(ci_lo * 100, 2), round(ci_hi * 100, 2)
    # DEC-122 批3-2 · Wilson 守卫:CI 含 0 → inconclusive(不再噪声带内二值翻转)
    if ci_lo > 0:
        verdict = "edge_confirmed"
        tail = f"(edge 显著为正 · 95% CI [{ci_lo_pp:+}, {ci_hi_pp:+}]pp)"
    elif ci_hi < 0:
        verdict = "edge_falsified"
        tail = f"(edge 显著为负 · 早期/龙头早期并不更高 · 如实记录 · 95% CI [{ci_lo_pp:+}, {ci_hi_pp:+}]pp)"
    else:
        verdict = "inconclusive"
        tail = (
            f"(95% CI [{ci_lo_pp:+}, {ci_hi_pp:+}]pp 含 0 · 样本不足以显著区分 · "
            f"非边际信息 · 不应进决策叙事)"
        )
    return {
        "verdict": verdict,
        "edge_pct": edge,
        "edge_ci95_pp": [ci_lo_pp, ci_hi_pp],
        "edge_ci_basis": {a_name: f"{basis_a}={ci_n_a}", b_name: f"{basis_b}={ci_n_b}"},
        f"{a_name}_win_rate_pct": ra,
        f"{b_name}_win_rate_pct": rb,
        f"{a_name}_matured_n": n_a,
        f"{b_name}_matured_n": n_b,
        "note": f"{a_name} 胜率 {ra}% vs {b_name} {rb}% · edge {edge:+}pp" + tail,
    }


def derive_edge_verdicts(strata_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """从单 tn_field 的 strata 行派生全部证伪判决 · 纯函数。

    🪦 DEC-340(2026-11-24):确信梯队单调性判决(返回键 `position_ladder`)随 `position_role` 写口入参退役删除 ——
    三层晋级的仓位纪律早已不在,这一列只剩历史行;`position_role` 维的分层行照在 `strata[]` 里可读,只是不再替读者下判决。
    """
    es = _index(strata_rows, "entry_stage")
    lr = _index(strata_rows, "link_role")
    cb = _index(strata_rows, "confidence_bucket")

    # ① 早期 vs 主流 —— 单格也走 `_rollup`:与 ② 同一条「格子自标不可用 ⇒ 不出率」判据,
    #    note 才能说对原因(生产侧单格重算率与落库率同式同数,判决不变)
    early = _rollup(es, ("early",))
    mainstream = _rollup(es, ("mainstream",))
    early_vs_mainstream = _edge(early, mainstream, "early", "mainstream")

    # ② 龙头早期(leader+upstream+midstream)vs 跟随(downstream)
    lead = _rollup(lr, _LEAD_ROLES)
    lag = _rollup(lr, _LAG_ROLES)
    lead_vs_lag = _edge(lead, lag, "lead_early", "lag_follow")

    # ③ confidence 校准 gap(各桶实际 vs 名义)
    calib_buckets: list[dict[str, Any]] = []
    for bucket, nominal in _CONF_NOMINAL.items():
        row = cb.get(bucket)
        actual = row.get("win_rate_pct") if row else None
        calib_buckets.append(
            {
                "bucket": bucket,
                "nominal_pct": nominal,
                "actual_pct": actual,
                "gap_pct": round(actual - nominal, 2) if actual is not None else None,
                "matured_n": row.get("matured_n", 0) if row else 0,
            }
        )

    return {
        "early_vs_mainstream": early_vs_mainstream,
        "lead_vs_lag": lead_vs_lag,
        "confidence_calibration": calib_buckets,
    }


__all__ = [
    "DIRECTION_ONLY_WIN_CAVEAT",
    "EXIT_GIVEBACK_BASELINE",
    "EXIT_GIVEBACK_MDE_PP",
    "EXIT_QUALITY_MIN_NEW_CYCLES",
    "EXIT_QUALITY_NEW_CYCLE_SINCE",
    "EXIT_SHORT_HOLD_DAYS",
    "VERDICT_MIN_SAMPLE",
    "derive_edge_verdicts",
    "derive_exit_quality",
    "latest_row_per_cycle",
]
