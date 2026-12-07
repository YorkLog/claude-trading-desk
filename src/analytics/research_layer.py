"""研究层机械读数(DEC-263 批 6 · E1 四价拆两层 · E3 资金主体画像 · 2026-10-03)· **纯函数**,取数在 `fetch/research_layer_fill.py`.

## E1 · 四价拆两层(PLAN-2026-10-02-post-upgrade §3.4 方案 A · 用户(略))

四价四个键本来就是两类:`forward_sweet_price` / `breakout_confirm_price` 是**腿的触发价**(价格结构问题 · 不该由估值生产),
`target_price` / `exit_price` 是**研究目标**(估值问题)。研究做不出估值时**连腿价都空了**(09-29 现查 13/74 只缺甜点)——
所以腿价层机器兜底必有,研究目标层三源并排不留空,目标低于现价**照写**并标 `below_price`(那是「已透支」的读数,不是缺位)。

- 甜点 = `max(本轮点火位, 筹码 70% 区间下沿[cost_15pct], MA20)` 里**现价之下最近的一档**;全在现价之上 ⇒ 往下取更深一档(筹码 90% 下沿 / 60 日前低 · 再破则不填 `below_all_supports` · 2026-10-03 用户拍板)
  (那意味着回踩要跌破全部支撑才到,腿照挂,研判场看到依据自己判)。
- 确认 = 本轮高点 × (1 + 0.5%)(有本轮点火时)· 否则 60 日前高 × (1 + 0.5%)。
- 目标三源:① `system_eps_pe` = 票级 `system_eps_forward.eps.base`(fy 匹配) × 自身 pe_ttm **近 250 日有效盈利日**中位(0 < pe ≤ 100 的日子 ≥120 才算 · 2026-10-07 `#823` 用户拍板 · 原(略)把周期股亏损期的百倍 PE 乘上景气高点 EPS,09-30 回放中位 1.96× 现价 · 佰维 27×;改后中位 1.42× · 最大 2.27× · 周期股有效日不足自动判算不出)
  ② `sell_side_median` = 近 90 日券商目标价中位(`consensus_report_rc.max_price / min_price` 中点 · `tp` 列是利润总额不是目标价 · 标「叙事上限」)③ `geometric` = 点火位 × (1 + 2 板幅) 或 60 日前高。
  三个都印;研判场选哪个写 `target_price_source`;机器按现价给每源 `below_price`。
- 验收格:每方向 ≥80% key_stock 有 `system_eps_forward` **或** `system_eps_not_computable_reason` ∈ {cyclical, loss, restructuring, data_gap}。

## E3 · 资金主体画像(round3 §3 · §4 B-4)

方向级 `capital_sponsor` = 所在行业公募超配倍数(Q2 / Q4 全持仓)· 票级公募占流通比中位 · 建仓签名成员 · 供给日历最大值 ·
宽基篮子成员占比(险资 / 国家队权重链的代理)· 超配 ≥1.5 `crowded` · 低配 ≤0.4 `rebalance_room`。
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import date
from typing import Any

from src.core.capital_sponsor import FUND_OVERWEIGHT_CROWD_X, FUND_UNDERWEIGHT_ROOM_X

#: 确认价 = 高点 × (1 + 此)(方案 A 原文 0.5%)
CONFIRM_ABOVE_HIGH_PCT = 0.5
#: 「前高」回看窗(交易日)· 无本轮点火时确认价与几何目标的锚
PRIOR_HIGH_WINDOW_TD = 60
DEEP_SUPPORT_WINDOW_TD = 60
#: 「前低」不含最近几个交易日(今天的最低价恒 ≤ 收盘,算进来 = 刚形成的一根影线冒充支撑)
DEEP_SUPPORT_EXCLUDE_RECENT_TD = 5
#: 几何目标 = 点火位 × (1 + 此 × 板幅)(方案 A 原文「吃两板」)
GEOMETRIC_BOARDS = 2.0
#: 系统 EPS × 分位 PE:窗口内**有效**(0 < pe ≤ PE_VALID_MAX)pe_ttm 至少几日才算得出中位
PE_HISTORY_MIN_DAYS = 120
#: 系统 EPS × 分位 PE:只看最近几个交易日的 pe_ttm(`#823` · 全史会跨进上一轮周期的亏损期)
PE_HISTORY_WINDOW_TD = 250
#: 系统 EPS × 分位 PE:有效 pe_ttm 上限(超过 = 利润塌陷期的倍数,乘景气 EPS 会把目标放大数倍 · `#823`)
PE_VALID_MAX = 100.0
#: 券商目标价中位:近几日的 `consensus_report_rc.tp`
SELL_SIDE_TP_WINDOW_DAYS = 90
#: 券商目标价中位:至少几份才印(1 份不是「中位」)
SELL_SIDE_TP_MIN_N = 2
#: E1 验收格:每方向 key_stock 系统 EPS 覆盖(有 typed 或写明算不出原因)≥ 此为达标
EPS_COVERAGE_MIN_PCT = 80.0
#: 腿价键(与 `db.active_directions.LEG_PRICE_KEYS` 同值 · 这里不 import 以免 analytics → db 反向依赖)
LEG_PRICE_KEYS: tuple[str, ...] = ("forward_sweet_price", "breakout_confirm_price")


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _r2(v: float | None) -> float | None:
    return round(v, 2) if v is not None else None


# ══ E1 腿价层 ══════════════════════════════════════════════════════════════════


def sweet_fallback(
    close: float | None,
    *,
    ignition_px: float | None,
    chip_lo70: float | None,
    ma20: float | None,
    chip_lo90: float | None = None,
    prior_low: float | None = None,
) -> tuple[float | None, str]:
    """甜点兜底 · 返 (价, 依据句)· 候选全缺 ⇒ (None, 'no_candidates').

    🔴 2026-10-03 用户拍板(略)(取代批 6 偏离 #6「全在现价之上取最低一档」—— 那一档在现价之上,
    是已被跌破的支撑,不是回踩到了甜点):三档全在现价之上 ⇒ 往下看深两档(筹码 90% 区间下沿 `cost_5pct` ·
    近 `DEEP_SUPPORT_WINDOW_TD` 日截至 `DEEP_SUPPORT_EXCLUDE_RECENT_TD` 日前的前低),取现价之下最近一档;
    深两档也全在上方 ⇒ (None, 'below_all_supports(…)') 如实不填 —— 机器不硬编一个在现价之上的「甜点」。
    """
    cands = {
        "ignition": ignition_px,
        "chip_lo70": chip_lo70,
        "ma20": ma20,
    }
    have = {k: float(v) for k, v in cands.items() if v is not None and float(v) > 0}
    if not have:
        return None, "no_candidates"
    if close is None or close <= 0:
        k, v = max(have.items(), key=lambda kv: kv[1])
        return _r2(v), f"mechanical:{k}(无现价 · 取最高一档)"
    below = {k: v for k, v in have.items() if v < close}
    if below:
        k, v = max(below.items(), key=lambda kv: kv[1])
        return _r2(v), f"mechanical:{k}(现价 {close:.2f} 之下最近一档 · 候选 {_fmt(have)})"
    deep_all = {
        k: float(v)
        for k, v in (
            ("chip_lo90", chip_lo90),
            (f"prior_low_{DEEP_SUPPORT_WINDOW_TD}td", prior_low),
        )
        if v is not None and float(v) > 0
    }
    deep = {k: v for k, v in deep_all.items() if v < close}
    if deep:
        k, v = max(deep.items(), key=lambda kv: kv[1])
        return _r2(v), (
            f"mechanical:{k}(三档支撑全在现价 {close:.2f} 之上 {_fmt(have)} ⇒ 取更深一档 · 深档 {_fmt(deep_all)})"
        )
    return None, (
        f"below_all_supports(三档 {_fmt(have)} 与深两档 {_fmt(deep_all) or '—'} 全在现价 {close:.2f} 之上 · 支撑全破 · 不填)"
    )


def confirm_fallback(
    *, round_high: float | None, prior_high: float | None
) -> tuple[float | None, str]:
    """确认价兜底 · 本轮高点优先,否则 60 日前高 · 都缺 ⇒ (None, 'no_candidates')."""
    if round_high is not None and round_high > 0:
        return _r2(round_high * (1 + CONFIRM_ABOVE_HIGH_PCT / 100)), (
            f"mechanical:round_high {round_high:.2f} × (1+{CONFIRM_ABOVE_HIGH_PCT:g}%)"
        )
    if prior_high is not None and prior_high > 0:
        return _r2(prior_high * (1 + CONFIRM_ABOVE_HIGH_PCT / 100)), (
            f"mechanical:prior_high_{PRIOR_HIGH_WINDOW_TD}td {prior_high:.2f} × (1+{CONFIRM_ABOVE_HIGH_PCT:g}%)"
        )
    return None, "no_candidates"


def _fmt(d: dict[str, float]) -> str:
    return " / ".join(f"{k}={v:.2f}" for k, v in sorted(d.items(), key=lambda kv: kv[1]))


# ══ E1 研究目标层 ══════════════════════════════════════════════════════════════


def system_eps_pe_target(
    eps_base: float | None, pe_hist: list[float], *, fy: int | None
) -> tuple[float | None, str]:
    """① 系统 EPS × 自身 pe_ttm **近 PE_HISTORY_WINDOW_TD 日有效盈利日**中位 · EPS 缺 / 有效日不足 ⇒ (None, 原因).

    `pe_hist` 按时间升序(最新在末尾)。有效 = 0 < pe ≤ PE_VALID_MAX:亏损(负 / 空)与利润塌陷期的百倍 PE
    不是「这只票正常被给的倍数」,把它们的中位乘上景气高点的 EPS 会把目标放大数倍(`#823` · 2026-10-07 回放
    存储三只 6.9× / 10.9× / 27.1× 现价)。周期股在窗内有效日不足 ⇒ 如实算不出(`pe_history_short`)。
    """
    if eps_base is None or eps_base <= 0:
        return None, "no_system_eps" if eps_base is None else "system_eps_nonpositive"
    window = list(pe_hist)[-PE_HISTORY_WINDOW_TD:]
    pes = [p for p in window if p is not None and 0 < p <= PE_VALID_MAX]
    if len(pes) < PE_HISTORY_MIN_DAYS:
        return None, (
            f"pe_history_short(近 {PE_HISTORY_WINDOW_TD} 日有效 {len(pes)}<{PE_HISTORY_MIN_DAYS}"
            f" · 有效 = 0<pe≤{PE_VALID_MAX:g})"
        )
    med = statistics.median(pes)
    return _r2(eps_base * med), (
        f"system_eps(fy{fy or '?'}) {eps_base:.3f} × 近 {PE_HISTORY_WINDOW_TD} 日有效 pe_ttm 中位 {med:.1f}"
        f"(n={len(pes)} · 0<pe≤{PE_VALID_MAX:g})"
    )


#: 🔴 reverse-DCF 乐观体检(EPS_DUAL_COLUMN_SPEC §4.1「前置硬闸」· 2026-10-07 检查优化官 G2 · 用户拍板写死公式)
#:    ① 定义:系统自测 EPS 比市场价隐含的 EPS 高出多少 —— 高出 > 此 ⇒「未过」(降为附注 + devil-bias 复核 · DEC-144)
#:    ② 口径:隐含 NTM EPS = 现价 ÷ 本票近 250 日有效 pe_ttm 中位(与系统 EPS × PE 目标同一个 PE · `#823`);
#:       系统 NTM EPS = TTM EPS × (系统 fy EPS ÷ TTM EPS)^(1/h)(h = TTM 截止 → fy 年末的年数;h ≤ 1 直接用 fy EPS)
#:       —— 把「两年后的 EPS」换到与 TTM 倍数同一时间尺度再比(10-07 ICR 子代理拿 TTM 倍数直比 FY27 EPS,
#:       高增速票按构造必「未过」:7 只里 4 只是口径假象)
#:    ③ 初值来源:拍板初值 30%(用户 2026-10-07 · 非回测)
#:    ④ 修正触发:周日 ICR 研究面「未过」占比 > 60% 或 < 5% 连续两周 ⇒ 复审(恒响 / 恒不响都是死闸)
#:    ⑤ 变更日志:`constant_registry`(`register_constant_change.py`)
REVERSE_DCF_GAP_MAX = 0.30


def latest_report_period_end(as_of: date) -> date:
    """as_of 时**按披露截止日必然已披露**的最近报告期末(纯函数 · A 股:一季报 4-30 · 半年报 8-31 · 三季报 10-31 · 年报 4-30).

    pe_ttm 的 TTM 截止日:提前披露的票会更新一点,这里取保守值(h 略大 ⇒ 系统 NTM EPS 略低 ⇒ 偏向「过」)。
    """
    y = as_of.year
    if as_of >= date(y, 10, 31):
        return date(y, 9, 30)
    if as_of >= date(y, 8, 31):
        return date(y, 6, 30)
    if as_of >= date(y, 4, 30):
        return date(y, 3, 31)
    return date(y - 1, 9, 30)


def reverse_dcf_check(
    *,
    close: float | None,
    pe_ttm_latest: float | None,
    pe_hist: list[float],
    eps_fy: float | None,
    fy: int | None,
    as_of: date,
) -> dict[str, Any]:
    """reverse-DCF 乐观体检(纯函数)· 返 {passed, gap_pct, implied_ntm_eps, system_ntm_eps, ttm_eps, pe_median, horizon_years, basis}.

    算不出 ⇒ `passed=None` + `basis` 写原因(不猜):现价 / 系统 EPS / fy 缺 · TTM 亏损 · 有效 PE 日不足。
    """
    out: dict[str, Any] = {
        "passed": None,
        "gap_pct": None,
        "implied_ntm_eps": None,
        "system_ntm_eps": None,
        "ttm_eps": None,
        "pe_median": None,
        "horizon_years": None,
        "threshold_pct": round(REVERSE_DCF_GAP_MAX * 100, 1),
        "as_of": as_of.isoformat(),
        "basis": "",
    }
    if close is None or close <= 0 or eps_fy is None or eps_fy <= 0 or not fy:
        out["basis"] = "no_input(现价 / 系统 EPS / fy 缺或非正)"
        return out
    if pe_ttm_latest is None or pe_ttm_latest <= 0:
        out["basis"] = "ttm_loss(最新 pe_ttm 非正 · TTM 亏损无隐含 EPS 可比)"
        return out
    window = list(pe_hist)[-PE_HISTORY_WINDOW_TD:]
    pes = [p for p in window if p is not None and 0 < p <= PE_VALID_MAX]
    if len(pes) < PE_HISTORY_MIN_DAYS:
        out["basis"] = (
            f"pe_history_short(近 {PE_HISTORY_WINDOW_TD} 日有效 {len(pes)}<{PE_HISTORY_MIN_DAYS})"
        )
        return out
    med = statistics.median(pes)
    ttm_eps = close / pe_ttm_latest
    implied = close / med
    ttm_end = latest_report_period_end(as_of)
    h = (date(int(fy), 12, 31) - ttm_end).days / 365.25
    sys_ntm = eps_fy if h <= 1.0 else ttm_eps * (eps_fy / ttm_eps) ** (1.0 / h)
    gap = sys_ntm / implied - 1.0
    out.update(
        {
            "passed": bool(gap <= REVERSE_DCF_GAP_MAX),
            "gap_pct": round(gap * 100, 1),
            "implied_ntm_eps": round(implied, 4),
            "system_ntm_eps": round(sys_ntm, 4),
            "ttm_eps": round(ttm_eps, 4),
            "pe_median": round(med, 2),
            "horizon_years": round(h, 2),
            "basis": (
                f"隐含 NTM EPS = 现价 {close:.2f} ÷ 近 {PE_HISTORY_WINDOW_TD} 日有效 pe_ttm 中位 {med:.1f} = {implied:.3f};"
                f"系统 NTM = TTM {ttm_eps:.3f}(截止 {ttm_end.isoformat()})→ fy{fy} {eps_fy:.3f} 按 {h:.2f} 年几何折到 12 个月"
                f" = {sys_ntm:.3f};高出 {gap * 100:+.1f}%(线 {REVERSE_DCF_GAP_MAX * 100:.0f}%)"
            ),
        }
    )
    return out


def sell_side_median_target(tps: list[float]) -> tuple[float | None, str]:
    """② 券商目标价中位(叙事上限 · 不是合理价)· 份数 < SELL_SIDE_TP_MIN_N ⇒ None."""
    vals = [t for t in tps if t is not None and t > 0]
    if len(vals) < SELL_SIDE_TP_MIN_N:
        return None, f"sell_side_tp_n={len(vals)}<{SELL_SIDE_TP_MIN_N}"
    return _r2(
        statistics.median(vals)
    ), f"券商 {SELL_SIDE_TP_WINDOW_DAYS} 日目标价中位(n={len(vals)} · 叙事上限)"


def geometric_target(
    *, ignition_px: float | None, limit_pct: float | None, prior_high: float | None
) -> tuple[float | None, str]:
    """③ 几何兜底:点火位 × (1 + 2 板幅)· 无点火 ⇒ 60 日前高 · 都缺 ⇒ None."""
    if ignition_px is not None and ignition_px > 0 and limit_pct is not None and 0 < limit_pct < 1:
        return _r2(ignition_px * (1 + GEOMETRIC_BOARDS * limit_pct)), (
            f"点火位 {ignition_px:.2f} × (1 + {GEOMETRIC_BOARDS:g}×{limit_pct:.0%})"
        )
    if prior_high is not None and prior_high > 0:
        return _r2(prior_high), f"{PRIOR_HIGH_WINDOW_TD} 日前高(无本轮点火)"
    return None, "no_candidates"


def target_sources(
    *,
    close: float | None,
    eps_base: float | None,
    fy: int | None,
    pe_hist: list[float],
    sell_side_tps: list[float],
    ignition_px: float | None,
    limit_pct: float | None,
    prior_high: float | None,
    as_of: date,
) -> dict[str, Any]:
    """三源并排 · 每源 {value, basis, below_price}(现价缺 ⇒ below_price None)."""
    s1, b1 = system_eps_pe_target(eps_base, pe_hist, fy=fy)
    s2, b2 = sell_side_median_target(sell_side_tps)
    s3, b3 = geometric_target(ignition_px=ignition_px, limit_pct=limit_pct, prior_high=prior_high)

    def _cell(v: float | None, b: str) -> dict[str, Any]:
        return {
            "value": v,
            "basis": b,
            "below_price": (v < close)
            if (v is not None and close is not None and close > 0)
            else None,
        }

    return {
        "system_eps_pe": _cell(s1, b1),
        "sell_side_median": _cell(s2, b2),
        "geometric": _cell(s3, b3),
        "close": close,
        "as_of": as_of.isoformat(),
    }


#: 取整噪声容差(只滤 4 位小数与四舍五入的差 · **不是判据** —— 本读数只印不闸、不改任何价)
_SOURCE_DRIFT_NOISE = 0.005


def target_source_drift(key_stocks: list[Any] | None) -> list[dict[str, Any]]:
    """目标价 ≠ 它自己标的那个来源当晚值(纯函数 · 只是读数 · 2026-10-14 `#924` ②).

    `target_price` 由研判场 / ICR 选一个来源写入,机器每晚只重算三源、不改 `target_price`(DEC-263);来源当晚值
    后来变了(点火位换了 · 券商中位更新),标签还挂着 ⇒ 卡面 / 预裁 RR 用的是旧数而标签说是新口径。
    实证 XXXXXX 深科技:`target_price` N 标 `geometric`,N 几何源 = 点火位 N × N = N(连两夜)。
    返每只 {code, source, target, now, pct}(pct = target / now − 1);来源当晚算不出(None)不报。
    """
    out: list[dict[str, Any]] = []
    for k in key_stocks or []:
        if not isinstance(k, dict):
            continue
        src = str(k.get("target_price_source") or "")
        srcs = k.get("target_price_sources")
        tgt = _f(k.get("target_price"))
        if not src or not isinstance(srcs, dict) or tgt is None:
            continue
        cell = srcs.get(src)
        now = _f(cell.get("value")) if isinstance(cell, dict) else None
        if now is None or now <= 0:
            continue
        pct = tgt / now - 1.0
        if abs(pct) > _SOURCE_DRIFT_NOISE:
            out.append(
                {
                    "code": str(k.get("code") or ""),
                    "source": src,
                    "target": tgt,
                    "now": now,
                    "pct": pct,
                }
            )
    return out


def eps_coverage(key_stocks: list[Any] | None) -> dict[str, Any]:
    """E1 验收格:n_ks · n_typed(有 system_eps_forward dict)· n_reason(写明算不出)· pct · ok(≥80%)· missing(既没算也没写原因的码)."""
    ks = [k for k in (key_stocks or []) if isinstance(k, dict)]
    typed = [k for k in ks if isinstance(k.get("system_eps_forward"), dict)]
    reason = [
        k
        for k in ks
        if not isinstance(k.get("system_eps_forward"), dict)
        and k.get("system_eps_not_computable_reason")
    ]
    missing = [
        str(k.get("code"))
        for k in ks
        if not isinstance(k.get("system_eps_forward"), dict)
        and not k.get("system_eps_not_computable_reason")
    ]
    n = len(ks)
    pct = round((len(typed) + len(reason)) / n * 100.0, 1) if n else None
    return {
        "n_ks": n,
        "n_typed": len(typed),
        "n_reason": len(reason),
        "pct": pct,
        "ok": (pct is not None and pct >= EPS_COVERAGE_MIN_PCT) if n else None,
        "missing": missing,
        "reasons": dict(Counter(str(k.get("system_eps_not_computable_reason")) for k in reason)),
    }


# ══ E3 画像 ════════════════════════════════════════════════════════════════════


def capital_sponsor_aggregate(
    *,
    member_codes: list[str],
    sw_l1_by_code: dict[str, str],
    overweight_by_l1: dict[str, dict[str, Any]],
    fund_float_pct_by_code: dict[str, float],
    game_by_code: dict[str, dict[str, Any]],
    as_of: date,
) -> dict[str, Any]:
    """方向级画像格(纯函数)· 成员 = 生效 key_stocks 的 6 位码.

    - `sw_l1` = 成员申万一级的众数(并列取成员多者 · 再并列按名)· 没有行业映射 ⇒ None
    - `fund_overweight_x` 来自 `overweight_by_l1[sw_l1]`({overweight_x, end_date, scope})
    - `fund_float_share_pct_median` = 成员票级公募占流通比的中位(有数的成员)
    - `members_accumulate_sig` = 成员博弈行 `accumulate_sig` 三值计数
    - `supply_calendar_max_pct` / `_code` = 成员 30 日解禁 ÷ 有效流通的最大者
    - `nt_relevance` = 成员里在宽基篮子(`passive_flow_basis == 'basket5'`)的占比 0~1(险资 / 国家队权重链代理)
    """
    codes = [str(c)[:6] for c in member_codes if c]
    l1s = [sw_l1_by_code[c] for c in codes if c in sw_l1_by_code]
    sw_l1 = Counter(l1s).most_common(1)[0][0] if l1s else None
    ow = overweight_by_l1.get(sw_l1 or "", {})
    owx = _f(ow.get("overweight_x")) if ow else None
    fl = [fund_float_pct_by_code[c] for c in codes if fund_float_pct_by_code.get(c) is not None]
    sig = Counter(str((game_by_code.get(c) or {}).get("accumulate_sig") or "none") for c in codes)
    sup_best: tuple[float, str] | None = None
    basket_n = 0
    with_game = 0
    for c in codes:
        g = game_by_code.get(c) or {}
        if g:
            with_game += 1
        sp = _f(g.get("supply_calendar_30d_pct"))
        if sp is not None and (sup_best is None or sp > sup_best[0]):
            sup_best = (sp, c)
        if str(g.get("passive_flow_basis")) == "basket5":
            basket_n += 1
    return {
        "sw_l1": sw_l1,
        "sw_l1_members": len(l1s),
        "fund_overweight_x": round(owx, 4) if owx is not None else None,
        "fund_alloc_end_date": ow.get("end_date") if ow else None,
        "fund_alloc_scope": ow.get("scope") if ow else None,
        "fund_float_share_pct_median": round(statistics.median(fl), 3) if fl else None,
        "members_accumulate_sig": {
            "true": sig.get("true", 0),
            "false": sig.get("false", 0),
            "unknown": sig.get("unknown", 0) + sig.get("none", 0),
        },
        "supply_calendar_max_pct": sup_best[0] if sup_best else None,
        "supply_calendar_max_code": sup_best[1] if sup_best else None,
        "nt_relevance": round(basket_n / with_game, 4) if with_game else None,
        "crowded": (owx is not None and owx >= FUND_OVERWEIGHT_CROWD_X),
        "rebalance_room": (owx is not None and owx <= FUND_UNDERWEIGHT_ROOM_X),
        "n_members": len(codes),
        "as_of": as_of.isoformat(),
    }


def overweight_table(
    fund_mkv_by_l1: dict[str, float],
    mcap_by_l1: dict[str, float],
    *,
    names: dict[str, str],
) -> list[dict[str, Any]]:
    """E3 公募行业配置(纯函数)· 两张 {l1_code: 亿元} → 每行业 fund_ratio / mcap_ratio / overweight_x."""
    tot_f = sum(v for v in fund_mkv_by_l1.values() if v) or 0.0
    tot_m = sum(v for v in mcap_by_l1.values() if v) or 0.0
    out: list[dict[str, Any]] = []
    for l1 in sorted(set(fund_mkv_by_l1) | set(mcap_by_l1)):
        fm = float(fund_mkv_by_l1.get(l1) or 0.0)
        mc = float(mcap_by_l1.get(l1) or 0.0)
        fr = fm / tot_f if tot_f else None
        mr = mc / tot_m if tot_m else None
        out.append(
            {
                "l1_code": l1,
                "l1_name": names.get(l1, l1),
                "fund_mkv_yi": round(fm, 4),
                "fund_ratio": round(fr, 6) if fr is not None else None,
                "mcap_yi": round(mc, 4),
                "mcap_ratio": round(mr, 6) if mr is not None else None,
                "overweight_x": round(fr / mr, 4) if (fr is not None and mr) else None,
            }
        )
    return out


__all__ = [
    "CONFIRM_ABOVE_HIGH_PCT",
    "EPS_COVERAGE_MIN_PCT",
    "GEOMETRIC_BOARDS",
    "LEG_PRICE_KEYS",
    "PE_HISTORY_MIN_DAYS",
    "PRIOR_HIGH_WINDOW_TD",
    "SELL_SIDE_TP_MIN_N",
    "SELL_SIDE_TP_WINDOW_DAYS",
    "capital_sponsor_aggregate",
    "confirm_fallback",
    "eps_coverage",
    "geometric_target",
    "overweight_table",
    "sell_side_median_target",
    "sweet_fallback",
    "system_eps_pe_target",
    "target_source_drift",
    "target_sources",
]
