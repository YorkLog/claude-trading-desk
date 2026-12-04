"""预案扳机共享引擎(DEC-171 批2 ③ · 0-LLM 纯函数层)

⚠️ DEC-171 钦定(2026-08-01)· 施工权威 = design_C_trigger.md §2.2/§2.3/§3.1 + review_R1
- 防呆 8 项按序执行,先防呆后模板(任一命中即出结论);
- 扳机只有三种输出:激活 / 放弃(机读原因码)/ 数据缺失(保持 armed)——任何异常
  不得把 armed 腿转终态(终态权只属状态机白名单);
- **快照时戳新鲜度校验(R1 P1-7)**:行情时戳 `quote_ts`(原腾讯 v[30] 同形)< 当日 09:25:00 → 按数据
  缺失处理(旧值不是缺失是错值,防呆#1/#3 拦不住「双源同旧」);
- **未知键防护(R1 §4-2)**:mechanical_checks 出现白名单外的键 → 该腿判数据缺失保持
  armed,绝不静默忽略(忽略 = 新加的风控条件被跳过);
- 占板比(P0-3):模板存 gap_of_limit,武装时按票板别换算绝对带冻结进 mechanical_checks,
  本层 eval 只比数字(freeze_auction_checks 是唯一换算点)。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.core.logging import get_logger
from src.core.time_utils import today_cn

logger = get_logger("fetch")

_TEMPLATES_PATH = Path(__file__).resolve().parents[2] / "config" / "auction_templates.yaml"

# mechanical_checks 已知键白名单(竞价腿 · R1 §4-2:未知键 → data_missing)
_AUCTION_KNOWN_KEYS = {
    "template_id",
    # ⭐ 2026-09-02 · PLAN 1.16 / DEC-210(L1 F-04)· 绝对价格带 —— 求值面唯一读方在
    #   `eval_auction_leg`。此前 `price_band` 只住 `plan.legs` 顶层、只上卡面文案,
    #   **零求值读方**;000807 09-01 开盘 27.29 高于带上沿 27.19 照样会 fire。
    "price_band",
    "gap_pct",
    "auction_amt_ratio_min",
    "auction_amt_ratio_max",
    "auction_amt_ratio_range",
    "cancel_rate_max",
    "dist_to_limit_min_pct",
    "min_auction_amount_wan",
    # 🔴 `phase_fail` 已从白名单删除(DEC-212 §1.5 / DEC-210 E-5 · 2026-09-02):
    #    它是**相位当腿资格门**(命中相位 ⇒ 整条竞价腿 reject),E-5 撤的正是这一类。
    #    ⚠️ 白名单删了 = 旧腿里若还留着这个键会被判 `data_missing`(未知键语义),
    #       那正是我们要的:陈旧判据必须显形,不许静默生效也不许静默忽略。
    "hard_reject_gap_pct",
    "hard_reject_mode",
    "requires_context",
    "fuse_fail_on",
    "gap_stop_pct",
    "checks_ver",
}
TAIL_METRICS_LIVE = {
    "pct_chg",
    "price",
    "open_price",
    "low_price",
    "seal_amount",
    "seal_ratio",
    "vol_ratio",
    "amount",
    "amount_ratio",
    "position_size",
    "days_since_arm",
    "bars_since_fire",
}
# 首发数据未接 → data_missing 诚实降级(不是「非法」,是「这个词合法但值取不到」)
# ⚠️ 批2 B-1:`free_float_turnover_pct`(自由流通换手率)进 PENDING **不进 LIVE** ——
#   FIXPLAN 原文说「数据层现成 `daily_basic.turnover_rate_f`」是**错的**:
#   `daily_basic` 表根本没有这一列(全库真核 @2026-08-09 17:30,真表是 `daily_basic_daily`),
#   且那是 **EOD 口径** ⇒ 盘中扳机与 14:48 尾盘扳机**都拿不到当日值**。
#   挂一条保证求不出值的线,比不挂更坏(与 §4.3 hard ratchet「拒绝挂保证保护不到的线」同原则)。
TAIL_METRICS_PENDING = {"super_large_net", "blowup_cnt", "free_float_turnover_pct"}
_TAIL_OPS = {">", ">=", "<", "<="}

METRIC_ALIASES: dict[str, str] = {
    "close_price": "price",
    "closing_price": "price",
    "last_price": "price",
    "current_price": "price",
    "pct_change": "pct_chg",
    "change_pct": "pct_chg",
    "turnover": "amount",
    "amount_yi": "amount",
    "volume_ratio": "vol_ratio",
    "position_pct": "position_size",
    "position_weight": "position_size",
    # 批2 B-1:下沿保护的常见写法(裁决庭真写过的名字,不是我编的)
    "day_low": "low_price",
    "intraday_low": "low_price",
    "lowest_price": "low_price",
    "low": "low_price",
}

# ⚠️ 批2 B-1(2026-08-09)· **不是行情事实的 metric**:出词指路,不进枚举也不给别名。
#   生产真核:`ai_hardware_direction_weight` 被写过 2 次 —— 它是**方向权重**,
#   属 `direction_health` 的域,不是某只票的行情。给它编个别名等于假装能核。
_NON_QUOTE_METRIC_HINT = (
    " · 这是**方向/组合层**指标不是行情事实 ⇒ 请走 `mechanical_checks.direction_key`"
    "(方向健康核对项),metric 语言只收单票行情"
)
_NON_QUOTE_METRIC_MARKS = ("direction_weight", "sector_weight", "theme_weight")


def canonical_metric(metric: Any) -> str:
    """metric 名归一(别名 → 真名)· **求值前必走**.

    ⚠️ 批2 B-1(2026-08-09)· 治「同一张别名表两种用法」:
    `kill_materialize.py:171` 早就在 `METRIC_ALIASES.get(m, m)` 归一,
    而 `lint_tail_metrics` / `eval_tail_checks` 却是**先拒后提示** —— 于是
    `close_price`(生产 5 次)/`change_pct`(1 次)/`open_price`(2 次)这些
    **语义完全没歧义**的写法被判死,腿永远 data_missing。
    ⚠️ 2026-10-08 订正:`open_price` **不是**没歧义 —— 它曾被归成现价,「open_price >= X」执行成「现价 >= X」;
    DEC-273 Q3 起它是独立 metric = 当日开盘价(见 `TAIL_METRICS_LIVE` 注释),别再把它加回别名表。
    真核 @2026-08-09 17:28:归一后 20 次使用里仍非法的只剩 `ai_hardware_direction_weight` 2 次
    ⇒ **本条的收益主体是归一,不是加新词**。
    """
    return METRIC_ALIASES.get(str(metric or ""), str(metric or ""))


def lint_tail_metrics(mechanical_checks: Any, leg: str | None = None) -> list[str]:
    """尾盘/条件腿 metric 名合法性(写入侧闸与体检项**共用这一份判据**).

    返回问题串列表(空 = 合法)· **先归一再判**(批2 B-1);仍非法时给出指路词,不让人猜。

    ⚠️ `leg` 必须传(2026-08-09 修):**竞价腿根本不走 metric 语言**,走 auction_templates 模板键。
    对它套用尾盘别名表会给出「你要的是 'price'」这种**看着像答案、照做还是不触发**的建议 ——
    比不给建议更坏(照做的人会以为修好了)。故竞价腿单独出词,指向真正的合法键集。
    """
    conds = (mechanical_checks or {}).get("all")
    if not isinstance(conds, list):
        return []
    problems: list[str] = []
    for c in conds:
        if not isinstance(c, dict):
            continue
        raw = str(c.get("metric") or "")
        m = canonical_metric(raw)  # 批2 B-1 · 求值前归一(与 kill_materialize 同法)
        if not raw or m in TAIL_METRICS_LIVE or m in TAIL_METRICS_PENDING:
            continue
        if leg == "auction":
            hint_txt = (
                f" · **竞价腿不收 metric 条件**,走模板键:{sorted(_AUCTION_KNOWN_KEYS)}"
                " · 要按价格区间进场请改挂尾盘腿或 sweet 腿 trigger_price"
            )
        elif any(mark in raw for mark in _NON_QUOTE_METRIC_MARKS):
            hint_txt = _NON_QUOTE_METRIC_HINT
        else:
            hint_txt = f" · 合法:{sorted(TAIL_METRICS_LIVE)}"
        p = f"metric {raw!r} 不在枚举 ⇒ 该腿永远 data_missing、永不触发" + hint_txt
        if p not in problems:
            problems.append(p)
    return problems


@dataclass
class LegVerdict:
    """单腿扳机结论(卡渲染 + 台账回写共用)"""

    outcome: str  # 'fire' | 'reject' | 'data_missing'
    reason_code: str  # 机读原因码(last_check_result 的 fail:<code> 段)
    detail: str  # 卡面一行事实
    flags: list[str] = field(default_factory=list)  # 黄标(near_limit_core 等)
    retryable: bool = False  # 快照过旧可重试(R1 P1-7 09:26:40 二拉)


@lru_cache(maxsize=1)
def load_templates() -> dict[str, Any]:
    """auction_templates.yaml → dict(进程内缓存 · 扳机 job 短生命周期无热更需求)"""
    with open(_TEMPLATES_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def board_limit(code: str) -> float | None:
    """板别涨跌幅(小数)· 未识别 None · PLAN 1.14:走 `core.board_rules` 单一真相。

    本处原本就是六处里**唯一答对北交所的**(含 92 号段且 0.30),现在它与另外五处
    读同一个函数 —— 一致性不再靠「碰巧这处写对了」。
    """
    from src.core.board_rules import limit_pct

    return limit_pct(code)


def board_enabled(code: str, templates: dict[str, Any] | None = None) -> bool:
    """板别是否启用(30cm 北交所默认禁用 · 批1 回放钦定)"""
    t = templates or load_templates()
    lim = board_limit(code)
    if lim is None:
        return False
    key = "10cm" if lim == 0.10 else ("20cm" if lim == 0.20 else "30cm")
    return bool(t.get("boards", {}).get(key, {}).get("enabled", False))


def freeze_auction_checks(code: str, template_id: str) -> dict[str, Any] | None:
    """模板占板比 → 该票绝对参数快照(武装侧唯一换算点 · 冻结进 mechanical_checks).

    返回 None = 板别禁用/模板不存在(武装侧应拒绝或降 advisory)。
    """
    t = load_templates()
    tpl = t.get("templates", {}).get(template_id)
    lim = board_limit(code)
    if tpl is None or lim is None or not board_enabled(code, t):
        return None
    d = t.get("defaults", {})
    out: dict[str, Any] = {"template_id": template_id, "checks_ver": t.get("version", 1)}
    gol = tpl.get("gap_of_limit")
    if gol:
        out["gap_pct"] = {
            "min": round(gol["min"] * lim * 100, 2),
            "max": round(gol["max"] * lim * 100, 2),
        }
    for k in ("auction_amt_ratio_min", "auction_amt_ratio_max", "cancel_rate_max"):
        if tpl.get(k) is not None:
            out[k] = tpl[k]
    if tpl.get("auction_amt_ratio_range"):
        out["auction_amt_ratio_range"] = tpl["auction_amt_ratio_range"]
    out["dist_to_limit_min_pct"] = round(d.get("dist_to_limit_min_of_limit", 0.20) * lim * 100, 2)
    out["min_auction_amount_wan"] = d.get("min_auction_amount_wan", 100)
    # 🔴 DEC-212 §1.5 / E-5:模板里的 `phase_fail` **不再冻结进 mechanical_checks**
    #    (相位不再当腿资格门)· `config/auction_templates.yaml` 里的键同批删。
    if tpl.get("hard_reject_gap_of_limit") is not None:
        out["hard_reject_gap_pct"] = round(tpl["hard_reject_gap_of_limit"] * lim * 100, 2)
        out["hard_reject_mode"] = tpl.get("hard_reject_mode", "advisory")
    for k in ("requires_context", "fuse_fail_on"):
        if tpl.get(k):
            out[k] = tpl[k]
    return out


def snapshot_fresh(quote_ts: float | None, trade_date: date, cutoff_hhmmss: int = 92500) -> bool:
    """快照新鲜度(R1 P1-7):行情时戳 ≥ 当日 09:25:00 才可信.

    quote_ts = yyyyMMddHHmmss 数值(iFinD 实时行情 · 与原腾讯 v[30] 同形);None/格式异常 = 不新鲜(保守)。
    """
    if quote_ts is None:
        return False
    try:
        ts = int(quote_ts)
        d, hms = divmod(ts, 1_000_000)
        return d == int(trade_date.strftime("%Y%m%d")) and hms >= cutoff_hhmmss
    except (ValueError, OverflowError):
        return False


def limit_prices(prev_close: float, lim: float) -> tuple[float, float]:
    """涨停/跌停价(A 股四舍五入到分)"""
    return round(prev_close * (1 + lim), 2), round(prev_close * (1 - lim), 2)


def _price_band_bounds(raw: Any) -> tuple[float, float] | None:
    """`price_band` → (下沿, 上沿)· 认两种写法 · 读不懂返 None(纯函数 · PLAN 1.16).

    庭写过的两种形态都收:`[26.6, 27.19]` 与 `{"min": 26.6, "max": 27.19}`。
    ⚠️ **读不懂就返 None**(= 这一项不核),不猜也不硬拦 —— 一个猜错的进场闸会直接漏机会,
    而买点与卖点同为机会(哲学 7 · 载体不静默)。读不懂的写法由写入侧的枚举校验去挡。
    """
    lo = hi = None
    if isinstance(raw, dict):
        lo, hi = raw.get("min"), raw.get("max")
    elif isinstance(raw, (list, tuple)) and len(raw) == 2:
        lo, hi = raw[0], raw[1]
    try:
        lo_f, hi_f = float(lo), float(hi)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not (lo_f > 0 and hi_f > 0):
        return None
    return (lo_f, hi_f) if lo_f <= hi_f else (hi_f, lo_f)


def eval_auction_leg(
    *,
    code: str,
    checks: dict[str, Any],
    quote: dict[str, Any] | None,
    trade_date: date,
    amt_ratio: float | None,
    cancel_rate: float | None,
    ref_price: float | None,
    track: str | None,
    fuse_stampede: bool,
    side: str = "buy",
) -> LegVerdict:
    """竞价腿机械核对(防呆 8 项按序 → 模板判据全 all)· 纯函数.

    quote = `market_fuse._fetch_quote_rows` 的单票 dict;amt_ratio/cancel_rate 由调用方算好。

    🔴 **入参 `phase` 已删**(DEC-212 §1.5 / DEC-210 E-5 · 2026-09-02用户拍板):
    它唯一的用处是下面那道已删的相位闸(`phase_fail` ⇒ reject 整条腿)。
    **参数删 ⇒ 调用方同批删,不留「传了不用」的中间态** —— 那种中间态正是下一个人
    把闸接回去的入口。相位照旧上卡二头行(`auction_trigger._push_card2`),印它 ≠ 用它。
    """
    unknown = set(checks.keys()) - _AUCTION_KNOWN_KEYS
    if unknown:
        return LegVerdict(
            "data_missing",
            "unknown_check_keys",
            f"mechanical_checks 含未知键 {sorted(unknown)}(R1 §4-2 拒静默忽略)",
        )

    # 防呆 #1 停牌/无数据
    price = quote.get("price") if quote else None
    if price is None or price <= 0:
        return LegVerdict("data_missing", "no_quote", "双源无竞价数据 · 预案保持武装")
    # 防呆 #2(R1 P1-7)快照过旧 → 数据缺失(可重试)
    if not snapshot_fresh(quote.get("quote_ts") if quote else None, trade_date):
        return LegVerdict(
            "data_missing",
            "stale_snapshot",
            "快照时戳早于 09:25(旧值非缺失 · 按缺失处理)",
            retryable=True,
        )
    prev_close = quote.get("last_close") if quote else None
    lim = board_limit(code)
    if prev_close is None or prev_close <= 0 or lim is None:
        return LegVerdict("data_missing", "no_prev_close", "昨收/板别缺失 · 预案保持武装")
    limit_up, limit_down = limit_prices(prev_close, lim)
    gap_pct = (price / prev_close - 1) * 100

    # 卖出侧核对(auction_exit:低开 ≤ gap_stop_pct → 激活卖出;停牌已在 #1)
    if side in ("sell", "reduce"):
        # DEC-278 ⑦ · 隔夜止损线一律按「低开幅度」读 = −|值|(写方符号不统一:实测 −6 / +5.8 并存;
        #   +5.8 按字面读会变成「开盘 ≤ +5.8% 就卖」⇒ 几乎任何开盘都触发)· 读法单一真相 `overnight_guard.gap_stop_down_pct`
        from src.fetch.overnight_guard import gap_stop_down_pct

        gap_stop = gap_stop_down_pct(checks.get("gap_stop_pct"))
        if gap_stop is None:
            return LegVerdict("fire", "unconditional_exit", f"竞价卖(无条件)· 竞价 {gap_pct:+.1f}%")
        if gap_pct <= float(gap_stop):
            return LegVerdict(
                "fire",
                "gap_stop_hit",
                f"低开 {gap_pct:+.1f}% 破隔夜止损线 {gap_stop:+.1f}%",
            )
        return LegVerdict(
            "reject",
            "gap_stop_not_hit",
            f"竞价 {gap_pct:+.1f}% 未破止损线 {gap_stop:+.1f}%(持有)",
        )

    # 防呆 #4 跌停开盘(买入腿放弃)
    if price <= limit_down * 1.002:
        return LegVerdict("reject", "limit_down_open", f"跌停开盘 {gap_pct:+.1f}% · 买入腿放弃")
    # 防呆 #2 一字板
    if price >= limit_up * 0.998:
        return LegVerdict("reject", "limit_up_open", "一字板买不进(追板属手动域)")
    # 防呆 #5 疑似除权
    ex_lim = load_templates().get("defaults", {}).get("exright_suspect_of_limit", 1.5)
    if ref_price and ref_price > 0 and abs(price / ref_price - 1) > ex_lim * lim:
        return LegVerdict(
            "reject",
            "exright_suspect",
            f"现价 vs 预案参考价偏离 >{ex_lim:.1f}L · 疑似除权,今晚研究会重定价",
        )
    # 防呆 #3 距涨停
    flags: list[str] = []
    dist_min = checks.get("dist_to_limit_min_pct")
    if dist_min is not None:
        dist = (limit_up - price) / price * 100
        if dist < float(dist_min):
            if track == "core":
                flags.append("near_limit_core")
            else:
                return LegVerdict("reject", "near_limit", f"距涨停 {dist:.1f}% < {dist_min}%(无肉)")
    # 防呆 #6 流动性底线
    amount_wan = quote.get("amount_wan") if quote else None
    min_amt = checks.get("min_auction_amount_wan")
    if min_amt is not None:
        if amount_wan is None:
            return LegVerdict("data_missing", "no_amount", "竞价成交额缺失 · 预案保持武装")
        if amount_wan < float(min_amt):
            return LegVerdict(
                "reject", "low_liquidity", f"竞价额 {amount_wan:.0f} 万 < {min_amt} 万"
            )

    # 🔴 **相位闸已整条删除** · DEC-212 §1.5 / DEC-210 E-5(2026-09-02用户拍板)
    #
    # 原逻辑:`checks['phase_fail']` 命中当日相位 ⇒ `reject` 整条竞价腿(相位缺位只标旗)。
    # 为什么删:E-5 判五相**不再调仓位 / 窗口 / 腿型 / 兑现窗** —— 「否决一条腿」是
    # 腿资格里最硬的一种。依据 L11 F-06:五相判定读的全是**市场级**动量(涨停家数 /
    # 高度 / 溢价 / 炸板率),对「这一只票」不敏感;而唯一读得出方向的那一格
    # (ferment 上浮)方向与设计意图相反(t20 −4.5 / win 25%)。
    # ⚠️ 相位**照旧上卡面**(卡二头行「相位:x」一个字没撤)—— 印它 ≠ 用它。
    # ⚠️ 竞价腿其余机械判据(gap / 量比 / 撤单率 / 价格带 / 保险丝)一条没动。
    # 保险丝联动(quant 模板)
    if checks.get("fuse_fail_on") == "stampede" and fuse_stampede:
        return LegVerdict("reject", "fuse_stampede", "量化踩踏日不接量化票(保险丝联动)")

    pband = _price_band_bounds(checks.get("price_band"))
    if pband is not None:
        lo, hi = pband
        if price > hi:
            return LegVerdict(
                "reject",
                "price_out_of_band",
                f"现价 {price:.2f} 高于价格带上沿 {hi:.2f}(带内直接买、带外不追)",
            )
        if price < lo:
            return LegVerdict(
                "reject",
                "price_out_of_band",
                f"现价 {price:.2f} 低于价格带下沿 {lo:.2f}(跌穿进场区 · 结构已变,不接)",
            )
    # 模板判据:gap 带
    band = checks.get("gap_pct")
    if band:
        if gap_pct > float(band["max"]):
            hr = checks.get("hard_reject_gap_pct")
            hr_note = (
                f"(散户硬弃线 {hr:+.1f}% advisory 警示)"
                if hr is not None and checks.get("hard_reject_mode") == "advisory"
                else ""
            )
            return LegVerdict(
                "reject",
                "gap_above_band",
                f"竞价 {gap_pct:+.1f}% 超带上限 {band['max']:+.1f}%{hr_note}",
            )
        if gap_pct < float(band["min"]):
            return LegVerdict(
                "reject",
                "gap_below_band",
                f"竞价 {gap_pct:+.1f}% 低于带下限 {band['min']:+.1f}%(承接弱)",
            )
    # 额比
    if checks.get("auction_amt_ratio_min") is not None:
        if amt_ratio is None:
            return LegVerdict("data_missing", "no_amt_ratio", "昨日成交额缺失(额比不可算)")
        if amt_ratio < float(checks["auction_amt_ratio_min"]):
            return LegVerdict(
                "reject",
                "amt_ratio_low",
                f"额比 {amt_ratio * 100:.1f}% < {checks['auction_amt_ratio_min'] * 100:.0f}%",
            )
    if (
        checks.get("auction_amt_ratio_max") is not None
        and amt_ratio is not None
        and amt_ratio > float(checks["auction_amt_ratio_max"])
    ):
        return LegVerdict(
            "reject",
            "amt_ratio_high",
            f"额比 {amt_ratio * 100:.1f}% > {checks['auction_amt_ratio_max'] * 100:.0f}%(放量派发风险)",
        )
    rng = checks.get("auction_amt_ratio_range")
    if rng and amt_ratio is not None and not (float(rng["min"]) <= amt_ratio <= float(rng["max"])):
        return LegVerdict(
            "reject",
            "amt_ratio_out_of_range",
            f"额比 {amt_ratio * 100:.2f}% 出量化带 [{rng['min'] * 100:.1f}%,{rng['max'] * 100:.1f}%](控盘状态改变)",
        )
    # 撤单率(防呆 #7:缺失只跳子项)
    if checks.get("cancel_rate_max") is not None:
        if cancel_rate is None:
            flags.append("cancel_rate_unchecked")
        elif cancel_rate > float(checks["cancel_rate_max"]):
            return LegVerdict(
                "reject",
                "cancel_rate_high",
                f"撤单率 {cancel_rate * 100:.0f}% > {checks['cancel_rate_max'] * 100:.0f}%(诱多)",
            )

    return LegVerdict(
        "fire",
        "pass",
        f"竞价 {gap_pct:+.1f}% 额比 {amt_ratio * 100:.1f}%"
        if amt_ratio is not None
        else f"竞价 {gap_pct:+.1f}%",
        flags=flags,
    )


def _coerce_ledger_date(v: date | datetime | str | None) -> date | None:
    """台账时间字段 → date · 兼容 **ISO 串**(DEC-175 §6.2 修补 · 2026-08-11 同日发现).

    🔴 为什么必须收串:`armed_at`/`fired_at` 有**两个形态各异的调用面**——
      - `close_trigger`(14:48)直读 PG,拿到的是真 `datetime`
      - `trigger_scan`(盘中 5min)读的是 `candidate_pool.armed_triggers` **JSONB 镜像**,
        而 `trigger_ledger._mirror_item` 用 `_iso()` 把它写成**字符串**;
        `trigger_scan` 更在 fire 当场把 `trig['fired_at']` 赋成 `now.isoformat()`。
    原实现只 isinstance(datetime) 判一次,串会原样落到 `today <= d0` ⇒ TypeError,
    且该行在 try 块**之外** ⇒ 直冒到 job 顶层。而 `_mark_fired_pg` 已在 `_dispatch_fired`
    **之前**跑完 ⇒ 台账已 fired、卡永远推不出、下一轮因 fired 不再判 ⇒ **执行信号静默永久丢失**。
    这正是铁律 26 对偶条款说的「测试跟随初始调用方 = 陷阱」:出生时只有 PG 直读那一面。
    """
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        logger.warning(f"trading_days_since · 时间字段无法解析为日期 · {s!r:.60} → None")
        return None


def trading_days_since(
    start: date | datetime | str | None, today: date, max_days: int = 60
) -> int | None:
    """start 之后经过了几个**交易日**(start 当日 = 0)· 纯函数 · DEC-175 §6.2.

    T+N 语义对齐 A 股口径:武装/成交当日算 T+0,下一个交易日 T+1。
    start 为 None / 不可解析 → None(调用方按 data_missing 处理,保持武装 —— 与 §4.3
    「宁可不挂也不挂求不出值的线」同原则)。
    超过 max_days 返 max_days(做T 场景 T+2/T+3,不会触顶;兜底防死循环)。
    """
    from src.calendar import is_trading_day

    d0 = _coerce_ledger_date(start)
    if d0 is None:
        return None
    if today <= d0:
        return 0
    n = 0
    cur = d0
    try:
        for _ in range(max_days):
            cur = cur + timedelta(days=1)
            if is_trading_day(cur):
                n += 1
            if cur >= today:
                return n
    except Exception as e:  # noqa: BLE001
        # ⚠️ 日历未加载(DataSourceError)等异常一律降级 None,**绝不让它冒泡**:
        #   本函数的调用点是 14:48 尾盘扳机的 eval 循环,抛出去会**整个扳机崩掉** ——
        #   为了一条时间闸算不出值而废掉当天全部止损/进场腿的核对,是典型的因小失大。
        #   None → 调用方 data_missing → 保持武装(安全侧),与「宁可不挂也不挂求不出
        #   值的线」同原则。生产里 scheduler 启动即 load_calendar_into_memory,
        #   这条分支主要防**非 scheduler 宿主**(MCP/一次性脚本/测试)漏加载。
        logger.warning(f"trading_days_since 降级 None · {type(e).__name__}: {e!s:.120}")
        return None
    return max_days


def build_time_facts(
    armed_at: date | datetime | str | None,
    fired_at: date | datetime | str | None,
    today: date | None = None,
) -> dict[str, float | None]:
    """per-trigger 的时间型 facts(DEC-175 §6.2)· 与 per-code 的行情 facts 合并后喂 eval.

    ⚠️ 这两个 metric 是**台账事实**不是行情事实 —— 停牌日、无报价日照样成立
    (与 `position_size` 同类)。做T 的 T+N 强制回补闸靠它:
    「卖出后最多 N 个交易日必须买回」在此之前只能靠 expiry 兜底 + 人工记着,
    而 XXXXXX 回测里唯一被绞的那次(踏空 N 吃光整年降本收益)缺的正是这条闸。
    """
    d = today or today_cn()
    return {
        "days_since_arm": _as_opt_float(trading_days_since(armed_at, d)),
        "bars_since_fire": _as_opt_float(trading_days_since(fired_at, d)),
    }


def _as_opt_float(v: int | None) -> float | None:
    return None if v is None else float(v)


#: 14:48 尾盘扳机核对的 plan 腿型(`close_trigger` 主循环 · 多腿自检分母 · 写口形状闸共用这一份)
TAIL_WINDOW_LEG_KINDS: tuple[str, ...] = ("close", "tail_entry", "tail_exit")


def tail_checks_shape_problem(checks: Any) -> str | None:
    """尾盘条件语言的形状(`eval_tail_checks` 与 `record_trade_plan` 写口闸共用)· None = 合法.

    空 / 缺省 = 无条件腿(14:48 直推);非空就必须带 `all` 数组 —— 只写了别的键(如 `exit_structure`)的腿,
    14:48 判「条件语言非法」保持武装、永远不响(11-06 XXXXXX tail_exit:庭照抄成交时挂的出场结构腿、丢了 `all`)。
    """
    if not checks:
        return None
    if not isinstance(checks, dict):
        return "条件语言非法(mechanical_checks 不是对象)"
    conds = checks.get("all")
    if isinstance(conds, list):
        return None
    return "条件语言非法(缺 all 数组)" if conds is None else "条件语言非法(all 不是数组)"


def eval_tail_checks(
    checks: dict[str, Any],
    facts: dict[str, float | None],
    fuse_stampede: bool = False,
) -> LegVerdict:
    """尾盘条件语言 eval(design_B §8.2 {"all":[{metric,op,value}]})· 纯函数.

    facts = 调用方算好的 metric 值;metric 值 None = 数据缺失(保持 armed);
    枚举外 metric = data_missing(R1 §4-2);PENDING metric = 首发数据未接诚实降级。

    ⭐ fuse_stampede(2026-08-19 · pending_work#76-11 后半补齐):14:48 扳机读**当日
    14:33 槽**保险丝 —— 竞价扳机早有此联动(`eval_auction_leg`)而尾盘一直没有,
    且尾盘读到的是当日新鲜值(竞价只有昨晚 verified 值),防呆价值更高。
    语义与 auction 逐位一致:**模板级**,只有 checks 显式带 `fuse_fail_on='stampede'`
    的腿(量化票模板)才在踩踏日拒 —— 不是全市场硬闸。默认 False 向后兼容。
    """
    if checks.get("fuse_fail_on") == "stampede" and fuse_stampede:
        return LegVerdict("reject", "fuse_stampede", "量化踩踏日不接量化票(保险丝联动 · 尾盘)")
    # 空 checks / 空数组 = 无条件(T+3 到期日直推);非空缺 all 数组 = 格式非法(判据与写口闸同一份)
    bad_shape = tail_checks_shape_problem(checks)
    if bad_shape:
        return LegVerdict("data_missing", "bad_checks_shape", bad_shape)
    conds = checks.get("all") or []
    if conds == []:
        return LegVerdict("fire", "unconditional", "无条件腿 · 直推")
    details: list[str] = []
    for c in conds:
        raw, op, value = c.get("metric"), c.get("op"), c.get("value")
        metric = canonical_metric(raw)  # 批2 B-1 · 求值前归一(close_price → price 等)
        if metric in TAIL_METRICS_PENDING:
            return LegVerdict(
                "data_missing",
                "metric_pending",
                f"metric {raw} 首发数据未接(诚实降级 · 保持武装)",
            )
        if metric not in TAIL_METRICS_LIVE or op not in _TAIL_OPS or value is None:
            return LegVerdict(
                "data_missing",
                "bad_metric",
                f"metric/op 非法或值缺:{raw} {op} {value}",
            )
        actual = facts.get(metric)
        if actual is None:
            return LegVerdict("data_missing", f"no_{metric}", f"{metric} 实时值缺失")
        ok = (
            (op == ">" and actual > value)
            or (op == ">=" and actual >= value)
            or (op == "<" and actual < value)
            or (op == "<=" and actual <= value)
        )
        details.append(f"{metric}={actual:.2f}{'✓' if ok else '✗'}(需{op}{value})")
        if not ok:
            return LegVerdict("reject", f"cond_fail_{metric}", " · ".join(details))
    return LegVerdict("fire", "pass", " · ".join(details))


def now_hhmmss() -> int:
    """当前北京时刻 HHMMSS 数值(job 层 deadline 判断用)"""
    from src.core.time_utils import now_cn

    n: datetime = now_cn()
    return n.hour * 10000 + n.minute * 100 + n.second
