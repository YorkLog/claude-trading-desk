"""盘面深页(tape)· 把 K 线 / 资金流 / 筹码结构的**原始序列**送到裁决庭眼前(DEC-172)

⚠️ DEC-172 钦定(2026-08-04 ·用户拍板(略))
重大变更需用户当场拍板 · 不允许凭感觉删除

## 为什么要这个模块

证据包每票 8 行标量摘要(收 24.84 · 5d−9.2% · 主力 1d −0.61 亿 · 获利盘 7.9%),
足以做「有没有过闸」的机械判断,但**看不见形态**:
- 「20d −31.9%」既可能是三根断头铡刀,也可能是九连阴缩量阴跌 —— 两者的接刀胜率天差地别
- 「主力 1d −0.61 亿」看不出是**连续第 6 日流出**还是**流出末端已收窄**
- 「获利盘 7.9% / 宽 0.49」看不出筹码是在**上方套牢峰**还是**下方密集区刚形成**

而 daily_council 段2 有一条硬纪律「段内零现场采集」(忍不住现查=预算爆炸的根源),
所以证据包就是裁决庭的眼睛 —— **眼睛里没有的东西,再强的观察力也用不上**。
这不是给模型加权限,是把它本来就有的能力接上数据。

## 设计:深页外置,不进主会话

上下文是长任务唯一不可回收的资源(INCIDENT-20260803 R1)。所以:
- **主包只加一行指针**(`■深页 var/evidence_pack/tape/<日>/<code>.md`),字符成本 ≈50
- 深页由**段2 每票的 sub-agent 自己 Read**(用完即弃的上下文),主会话永不载入
- 每页硬上限 ~6-8KB(60 日线 + 26 周线 + 20 日筹码 + 20 日资金 + LHB/大宗明细)

## 口径

- 日线/周线:daily_quotes(EOD 真值 · 周线由日线聚合 · 不另取源)
- 筹码:chip_cost_tushare_daily(tushare cyq_perf · 5/15/50/85/95 分位 + 平均成本 + 获利盘 · 2026-11-06 换源)+ chip_persona_daily(五主体标签)
- 资金:ifind_individual_capital_flow_daily 的 iFinD 行(主力/超大/大/中/小 五档,单位统一「亿」· DEC-230 D2 单一序列)
  + iFinD 断供日的东财补位行(DEC-254 · 日期格标「·东财替代」· 表头报几天)
- 事件:lhb_list(龙虎榜净额+席位理由)/ block_trade_history(大宗折溢价+买卖营业部)
- 缺数据如实留空标 `—`,**不插值不编造**(数据缺位 C 折中:高度缺位诚实 skip)
"""

from __future__ import annotations

import contextlib
from datetime import date as date_type
from datetime import timedelta
from pathlib import Path
from typing import Any

from src.core.capital_flow import DC_READ_VENDORS, FLOW_READ_VENDORS_SQL, dc_fill_note
from src.core.logging import get_logger
from src.core.reading_calibers import CHIP_RANGE_PCT_SQL, LABEL_AMT_RATIO_5D
from src.core.time_utils import today_cn
from src.db.pool import db_session

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
TAPE_DIR = ROOT / "var" / "evidence_pack" / "tape"

_N_DAILY = 60  # 日线根数(约 3 个月 · 够看中期结构与前高前低)
_N_WEEKLY = 26  # 周线根数(约半年 · 够看大级别位置)
_N_CHIP = 20  # 筹码演化窗(够看峰的移动方向)
_N_FLOW = 20  # 资金序列窗(够看流出是加速还是收窄)
_N_EVENT_DAYS = 90  # LHB / 大宗回溯窗

# 🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3 · lane-L5 F-03)· **改读 `daily_quotes_qfq`**
#   本表渲染出的每一列(涨跌% / 振幅% / 额比5 / 距MA5% / 距MA20%)与周线聚合,全是**跨日比较**;
#   深页的用途正是让 sub-agent 读「前高前低 / 中期结构」—— 不复权时除权日在图上是一根
#   凭空的断崖,而深页明写「原始序列,不是结论」⇒ 读它的人会把断崖当真实形态判读。
#   `close_raw` 同时取回:`last_close` 传给筹码块,那里的成本档(chip_cost_tushare_daily)
#   是**原价坐标**,拿复权价去比会得出错误的「现价 vs 成本峰」。
_SQL_DAILY = """
SELECT trade_date, open, high, low, close, close_raw, volume, amount, turnover_rate
FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date <= %(d)s
ORDER BY trade_date DESC LIMIT %(n)s
"""
#: 筹码序列(2026-11-06 换源 · tushare `chip_cost_tushare_daily` 单写)· 宽 = 单一真相 `CHIP_RANGE_PCT_SQL`((95−5)÷50 分位)
_SQL_CHIP = f"""
SELECT trade_date, winner_rate, weight_avg, cost_5pct, cost_15pct, cost_50pct, cost_85pct, cost_95pct,
       {CHIP_RANGE_PCT_SQL} AS width
FROM chip_cost_tushare_daily
WHERE code = %(code)s AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '60 days'
ORDER BY trade_date DESC LIMIT %(n)s
"""
_SQL_PERSONA = """
SELECT trade_date, retail, hotmoney, inst, quant, nt, label, coverage_n
FROM chip_persona_daily
WHERE code = %(code)s AND trade_date <= %(d)s
ORDER BY trade_date DESC LIMIT %(n)s
"""
# 个股资金流深页与 `evidence_pack._SQL_FLOW` 同一张表、同一序列(iFinD 行 · DEC-230 D2 单一来源)——
#   浅段与深页必须读同一份数,段2 sub-agent 两份都读(DEC-173「同一概念两处权威定义」教训)。
_SQL_FLOW = f"""
SELECT trade_date, change_pct, main_net_inflow, super_large_net_inflow,
       large_net_inflow, medium_net_inflow, small_net_inflow, source_vendor
FROM ifind_individual_capital_flow_daily
WHERE code = %(code)s AND trade_date <= %(d)s
  AND trade_date >= %(d)s::date - INTERVAL '120 days'
  AND {FLOW_READ_VENDORS_SQL}
ORDER BY trade_date DESC LIMIT %(n)s
"""
_SQL_LHB = """
SELECT trade_date, pct_change, net_amount, amount_rate, reason
FROM lhb_list
WHERE code = %(code)s AND trade_date <= %(d)s AND trade_date >= %(d)s - %(days)s::int
ORDER BY trade_date DESC LIMIT 12
"""
_SQL_BLOCK = """
SELECT trade_date, deal_price, premium_rate, deal_amount, buyer_dept, seller_dept
FROM block_trade_history
WHERE code = %(code)s AND trade_date <= %(d)s AND trade_date >= %(d)s - %(days)s::int
ORDER BY trade_date DESC LIMIT 12
"""


def _f(v: Any, nd: int = 2) -> str:
    """数值格式化 · None → '—'(诚实留空 · 不插值)"""
    if v is None:
        return "—"
    try:
        return f"{float(v):.{nd}f}"
    except (TypeError, ValueError):
        return "—"


def _yi(v: Any) -> str:
    """元 → 亿(资金流口径统一 · 保 2 位)"""
    if v is None:
        return "—"
    try:
        return f"{float(v) / 1e8:+.2f}"
    except (TypeError, ValueError):
        return "—"


def _pct(a: Any, b: Any) -> str:
    """(a/b − 1) × 100 · 任一缺 → '—'"""
    try:
        if a is None or b is None or float(b) == 0:
            return "—"
        return f"{(float(a) / float(b) - 1) * 100:+.1f}"
    except (TypeError, ValueError):
        return "—"


def _to_weekly(daily_asc: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """日线(升序)→ 周线聚合(ISO 周 · 开=周首开 / 高=周内高 / 低=周内低 / 收=周末收 / 量额求和)"""
    buckets: dict[tuple[int, int], dict[str, Any]] = {}
    order: list[tuple[int, int]] = []
    for r in daily_asc:
        d = r["trade_date"]
        key = (d.isocalendar().year, d.isocalendar().week)
        b = buckets.get(key)
        if b is None:
            b = {
                "week_end": d,
                "open": r["open"],
                "high": r["high"],
                "low": r["low"],
                "close": r["close"],
                "amount": float(r["amount"] or 0),
            }
            buckets[key] = b
            order.append(key)
            continue
        b["week_end"] = d
        b["close"] = r["close"]
        if r["high"] is not None and (b["high"] is None or float(r["high"]) > float(b["high"])):
            b["high"] = r["high"]
        if r["low"] is not None and (b["low"] is None or float(r["low"]) < float(b["low"])):
            b["low"] = r["low"]
        b["amount"] = float(b["amount"]) + float(r["amount"] or 0)
    return [buckets[k] for k in order]


def _render_daily_block(rows_desc: list[dict[str, Any]]) -> list[str]:
    """日线表(近 → 远倒序读起来更顺:先看现在,再往回追)+ 派生列 MA5/MA20 偏离与量能倍数"""
    if not rows_desc:
        return ["(日线无数据 · 诚实留空)"]
    asc = list(reversed(rows_desc))
    closes = [float(r["close"]) for r in asc if r["close"] is not None]
    amts = [float(r["amount"] or 0) for r in asc]
    out = [
        # 🔴 2026-10-31:原列名「量比5」量的是**额**(当日额 ÷ 前 5 日均额),与价格段交易所口径的「量比」(当日量 ÷ 前 5 日均量)
        #    同名异物 ⇒ 改名「额比5」(`reading_calibers.LABEL_AMT_RATIO_5D`)
        f"| 日期 | 开 | 高 | 低 | 收 | 涨跌% | 振幅% | 额(亿) | {LABEL_AMT_RATIO_5D} | 距MA5% | 距MA20% |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    lines: list[str] = []
    for i, r in enumerate(asc):
        c = float(r["close"]) if r["close"] is not None else None
        prev = float(asc[i - 1]["close"]) if i > 0 and asc[i - 1]["close"] is not None else None
        hi, lo = r["high"], r["low"]
        amp = "—"
        if hi is not None and lo is not None and prev:
            amp = f"{(float(hi) - float(lo)) / prev * 100:.1f}"
        ma5 = (
            sum(closes[max(0, i - 4) : i + 1]) / len(closes[max(0, i - 4) : i + 1])
            if closes
            else None
        )
        ma20 = (
            sum(closes[max(0, i - 19) : i + 1]) / len(closes[max(0, i - 19) : i + 1])
            if closes
            else None
        )
        amt5 = amts[max(0, i - 5) : i] or [0.0]
        vr = "—"
        if sum(amt5) > 0:
            vr = f"{amts[i] / (sum(amt5) / len(amt5)):.2f}"
        lines.append(
            f"| {r['trade_date']} | {_f(r['open'])} | {_f(hi)} | {_f(lo)} | {_f(c)} "
            f"| {_pct(c, prev)} | {amp} | {_f(float(r['amount'] or 0) / 1e8)} | {vr} "
            f"| {_pct(c, ma5)} | {_pct(c, ma20)} |"
        )
    out.extend(reversed(lines))  # 最新在最上
    return out


def _render_weekly_block(weekly: list[dict[str, Any]]) -> list[str]:
    if not weekly:
        return ["(周线无数据)"]
    out = ["| 周终 | 开 | 高 | 低 | 收 | 周涨跌% | 周额(亿) |", "|---|---|---|---|---|---|---|"]
    lines = []
    for i, w in enumerate(weekly):
        prev = weekly[i - 1]["close"] if i > 0 else None
        lines.append(
            f"| {w['week_end']} | {_f(w['open'])} | {_f(w['high'])} | {_f(w['low'])} "
            f"| {_f(w['close'])} | {_pct(w['close'], prev)} | {_f(w['amount'] / 1e8)} |"
        )
    out.extend(reversed(lines))
    return out


def _render_chip_block(
    chip_desc: list[dict[str, Any]], persona_desc: list[dict[str, Any]], last_close: Any
) -> list[str]:
    out: list[str] = []
    if chip_desc:
        out += [
            # tushare cyq_perf(2026-11-06 换源):5 / 15 / 50 / 85 / 95 分位 + 平均成本 + 获利盘;宽 = (95−5)÷50(全包同一式)
            "| 日期 | 获利盘% | 平均成本 | 中位成本 | 5~95分位 | 15~85分位 | 现价距均成本% | 宽(95−5)÷50 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in chip_desc:
            lo15, hi85, avg = r["cost_15pct"], r["cost_85pct"], r["weight_avg"]
            width = "—" if r.get("width") is None else f"{float(r['width']):.2f}"
            wr = r["winner_rate"]
            wr_s = _f(wr, 1)
            out.append(
                f"| {r['trade_date']} | {wr_s} | {_f(avg)} | {_f(r.get('cost_50pct'))} "
                f"| {_f(r['cost_5pct'])}~{_f(r['cost_95pct'])} "
                f"| {_f(lo15)}~{_f(hi85)} | {_pct(last_close, avg)} | {width} |"
            )
    else:
        out.append("(筹码分布无数据 · 该源当日断供则如实空)")
    if persona_desc:
        out.append("")
        out.append("五主体标签演化(retail/hotmoney/inst/quant/nt · 0-100 · coverage=证据源数):")
        out.append("| 日期 | 标签 | 散 | 游 | 机 | 量 | 国 | cov |")
        out.append("|---|---|---|---|---|---|---|---|")
        for r in persona_desc:
            out.append(
                f"| {r['trade_date']} | {r['label'] or '—'} | {_f(r['retail'], 0)} "
                f"| {_f(r['hotmoney'], 0)} | {_f(r['inst'], 0)} | {_f(r['quant'], 0)} "
                f"| {_f(r['nt'], 0)} | {r['coverage_n'] or 0} |"
            )
    return out


def _render_flow_block(flow_desc: list[dict[str, Any]]) -> list[str]:
    """资金五档表(iFinD 单一序列 · 主力 = 超大+大).

    ⚠️ DEC-173 · 本表**必须写在脸上的口径事实**(2026-08-05/06/07 三次被误读):

    1. (已消解)**主力与五档异源**:旧序列 `main_net_inflow` 来自 em/ths、四档由 iFinD 镜像回填,
       同一行可能符号相反(XXXXXX 08-06:主力 N 亿 vs 超大+大 N 亿)⇒ 当时逐行标 ⚠️异源。
       DEC-230 D2(2026-09-17)起只有 iFinD 一家、主力按两档合成,那两列随之删除。
    2. **中/小档基本是恒等式补数不是独立观测**:四档净额之和**多数行**为 0
       ⇒ 中+小 ≈ −(超大+大)。任何「主力在派发给散户」的推断若证据只来自中/小档,
       就是拿自己的负号自证 —— 表尾写死这条,断掉该推断路径。
       ⚠️ **DEC-173 批4 订正**:批2 表尾写的是「四档和**恒**为 0(实测每行精确 0.000)」——
       那是抽样看出来的,**全量真核不成立**:近 60 天 10,325 行里精确 0 的只有 **5,804 行(56%)**,
       最大偏离 **1,244 万元**。所以措辞从「恒等式」降为「多数行成立的近似恒等式」,
       并逐行给出实际的四档和(`Σ四档` 列)—— 把「是不是补数」交给读者当场看,
       而不是让他信一句被夸大的全称判断。
    """
    if not flow_desc:
        return ["(个股资金流无数据)"]
    out = [
        "| 日期 | 涨跌% | **主力(亿)** | 超大(亿) | 大(亿) | 中(亿) | 小(亿) | 主力累计(亿) | Σ四档 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    cum = 0.0
    asc = list(reversed(flow_desc))
    lines = []
    tier_sum_nonzero = 0
    cum_skipped = 0
    for r in asc:
        cum_ok = r["super_large_net_inflow"] is not None
        if cum_ok:
            with contextlib.suppress(TypeError, ValueError):  # 单日坏值不毒化整列
                cum += (
                    float(r["super_large_net_inflow"] or 0) + float(r["large_net_inflow"] or 0)
                ) / 1e8
        else:
            cum_skipped += 1  # 两档缺 ⇒ 本日不计入累计(不回落源值 · 见上方改判)
        tiers_yi = 0.0
        with contextlib.suppress(TypeError, ValueError):
            tiers_yi = (
                float(r["super_large_net_inflow"] or 0) + float(r["large_net_inflow"] or 0)
            ) / 1e8
        # DEC-173 批4 C2:四档和逐行给真值(批2 那句「恒为 0」全量真核只有 56% 成立)
        tsum_s = "—"
        try:
            tsum = (
                float(r["super_large_net_inflow"] or 0)
                + float(r["large_net_inflow"] or 0)
                + float(r["medium_net_inflow"] or 0)
                + float(r["small_net_inflow"] or 0)
            ) / 1e8
            if r["super_large_net_inflow"] is not None:
                tsum_s = f"{tsum:+.3f}"
                if abs(tsum) >= 0.005:  # ≥50 万 = 不是浮点残差
                    tier_sum_nonzero += 1
                    tsum_s += " ⚠️非零"
        except (TypeError, ValueError):
            pass
        main_s = f"{tiers_yi:+.2f}" if r["super_large_net_inflow"] is not None else "—(两档缺)"
        lines.append(
            f"| {r['trade_date']}{'·东财替代' if r.get('source_vendor') in DC_READ_VENDORS else ''}"
            f" | {_f(r['change_pct'], 2)} | **{main_s}** "
            f"| {_yi(r['super_large_net_inflow'])} | {_yi(r['large_net_inflow'])} "
            f"| {_yi(r['medium_net_inflow'])} | {_yi(r['small_net_inflow'])} "
            f"| {f'{cum:+.2f}' if cum_ok else '—'} | {tsum_s} |"
        )
    out.extend(reversed(lines))
    out += [
        "",
        "> ⭐ **主力口径 = 超大+大(用户2026-08-08 拍板 · DEC-173 批4 方案 A)**:"
        "本表「主力」列与「主力累计」都是两档合成值;数据 = iFinD p02026 单一序列(DEC-230 D2 · 2026-09-17 起,"
        "此前各页的主力列曾混用 em / 同花顺 / tushare 口径 —— 旧报告里的「主力」与本表可能不同号)。",
        (
            f"> 🔴 **累计跳过 {cum_skipped}/{len(asc)} 日(两档缺)** —— 那几日累计列印 `—`,"
            "**不回落 `main_net_inflow` 源值**(源值与四档合成符号相反的比例见 "
            "`src.core.capital_flow`;退回去等于把一条反符号的序列放进累计,而披露改变不了它是错数 · "
            "DEC-210 / PLAN 1.13 同款裁定 · 2026-09-02)。⇒ 累计列**没有被粉饰**,"
            "但它是**跳过了这几日的**累加值,读它时按 N 日缺口理解"
            if cum_skipped
            else "> ✅ **累计列全部由四档合成累加**(本页无缺档跳过日)"
        ),
        f"> ⚠️ **近似恒等式(不是恒等式)**:四档净额之和**多数行**为 0 ⇒ 中+小 ≈ −(超大+大),"
        f"故中/小档是**补数不是独立观测**,「主力派发给散户」若只由中/小档支持 = 自证,不成立。"
        f"本页 Σ四档 非零 **{tier_sum_nonzero}/{len(asc)}** 行 —— "
        "⚠️ DEC-173 批4 订正:批2 写的「恒为 0 · 实测每行精确 0.000」是抽样看出来的,"
        "全量真核近 60 天 10,325 行里精确 0 的只有 5,804 行(56%),最大偏离 1,244 万。"
        "Σ四档 明显非零的行,连「补数」这个解释都不成立,该行四档要另查。",
    ]
    return out


def render_tape(conn: Any, code: str, name: str, trade_date: date_type) -> str | None:
    """产单票深页 · 返回写盘路径(相对 repo)· 全无数据则不产文件返 None"""
    p = {"code": code, "d": trade_date}
    daily = [dict(r) for r in conn.execute(_SQL_DAILY, {**p, "n": _N_DAILY}).fetchall()]
    if not daily:
        logger.warning(f"evidence_tape · {code} 日线零行 · 不产深页")
        return None
    chip = [dict(r) for r in conn.execute(_SQL_CHIP, {**p, "n": _N_CHIP}).fetchall()]
    persona = [dict(r) for r in conn.execute(_SQL_PERSONA, {**p, "n": 5}).fetchall()]
    flow = [dict(r) for r in conn.execute(_SQL_FLOW, {**p, "n": _N_FLOW}).fetchall()]
    ev = {**p, "days": _N_EVENT_DAYS}
    lhb = [dict(r) for r in conn.execute(_SQL_LHB, ev).fetchall()]
    block = [dict(r) for r in conn.execute(_SQL_BLOCK, ev).fetchall()]

    asc = list(reversed(daily))
    weekly = _to_weekly(asc)[-_N_WEEKLY:]
    # 原价 —— 筹码块要拿它跟 chip_cost_tushare_daily 的成本档比(那是原价坐标)
    last_close = daily[0]["close_raw"]

    lines: list[str] = [
        f"# TAPE {code} {name} · {trade_date.isoformat()}",
        "",
        "> 盘面深页(DEC-172)· **原始序列,不是结论** —— 形态判读由你做。",
        "> 缺数据一律留 `—`(不插值不编造)。深页给段2 深研的 sub-agent 读,不进主会话。",
        "",
        f"## 1 · 日线 {len(daily)} 根(最新在上)",
        "",
    ]
    lines += _render_daily_block(daily)
    lines += ["", f"## 2 · 周线 {len(weekly)} 根(日线聚合 · 看大级别位置)", ""]
    lines += _render_weekly_block(weekly)
    lines += ["", f"## 3 · 筹码结构 {len(chip)} 日(峰在往上还是往下移)", ""]
    lines += _render_chip_block(chip, persona, last_close)
    # DEC-254:iFinD 断供日是东财补位行(同一批票 · iFinD 回补后自动换回)⇒ 表头报几天,日期格逐行标
    _dcn = dc_fill_note(sum(1 for r in flow if r.get("source_vendor") in DC_READ_VENDORS))
    _fv_tag = f" · {_dcn}(iFinD 断供日 · 东财口径 · 同一批票)" if _dcn else ""
    lines += ["", f"## 4 · 资金五档 {len(flow)} 日(流出是加速还是收窄){_fv_tag}", ""]
    lines += _render_flow_block(flow)

    lines += ["", f"## 5 · 事件明细(近 {_N_EVENT_DAYS} 日)", ""]
    if lhb:
        lines += [
            "龙虎榜:",
            "| 日期 | 涨跌% | 净额(亿) | 占成交% | 上榜理由 |",
            "|---|---|---|---|---|",
        ]
        for r in lhb:
            lines.append(
                f"| {r['trade_date']} | {_f(r['pct_change'])} | {_yi(r['net_amount'])} "
                f"| {_f(r['amount_rate'])} | {str(r['reason'] or '—')[:40]} |"
            )
    else:
        lines.append("龙虎榜:近窗无上榜")
    lines.append("")
    if block:
        lines += [
            "大宗交易:",
            "| 日期 | 成交价 | 折溢价% | 金额(亿) | 买方 | 卖方 |",
            "|---|---|---|---|---|---|",
        ]
        for r in block:
            lines.append(
                f"| {r['trade_date']} | {_f(r['deal_price'])} | {_f(r['premium_rate'])} "
                f"| {_yi(r['deal_amount'])} | {str(r['buyer_dept'] or '—')[:18]} "
                f"| {str(r['seller_dept'] or '—')[:18]} |"
            )
    else:
        lines.append("大宗交易:近窗无成交")

    lines += [
        "",
        "## 6 · 形态判读要求(庭逐票裁决 · 写反向最强证据时都必须回答)",
        "",
        "读完上面五张表,**必须**在结论里显式写出下面四项(写不出就是没看):",
        "1. **结构位**:最近一个有效支撑/压力的**具体价格**及其来源(前低/缺口/密集峰/均线),"
        "以及现价距它多少 %、多少个 ATR;",
        "2. **量价关系**:上涨日与下跌日的量能对比(放量下跌 vs 缩量回踩是两种命),"
        "近 5 日是否出现量价背离;",
        "3. **筹码位置**:现价在平均成本之上还是之下、峰在收敛还是发散、上方套牢盘厚度,"
        "由此推出反弹的第一道阻力;",
        "4. **资金一致性**:主力净额的**方向持续性**(连续几日同向、是否收窄)。"
        "⚠️ 中小单净额 ≡ −主力净额(按单子大小分档的净额两侧恒等),不要把「大单与中小单背离」当第二条证据;"
        "谁在接盘读博弈表弱手接盘度 / 画像,不读中小单净额。",
        "",
        "⚠️ 判读结论必须落到**可证伪的数字**(价格/比例/日数),禁止「量能温和」「筹码健康」类空话。",
    ]
    day_dir = TAPE_DIR / trade_date.strftime("%Y%m%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    out_path = day_dir / f"{code}.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return str(out_path.relative_to(ROOT)).replace("\\", "/")


_RETENTION_DAYS = 30  # 深页保留窗(每日约 150KB · 不设窗则一年 ~55MB 无声堆积)


def _gc_old_tapes(keep_days: int = _RETENTION_DAYS) -> int:
    """清理超窗的按日深页目录 · 返删除目录数(失败不冒泡:清理失败不该拖累产页)"""
    if not TAPE_DIR.exists():
        return 0
    keep = {(today_cn() - timedelta(days=i)).strftime("%Y%m%d") for i in range(keep_days + 1)}
    n = 0
    for d in TAPE_DIR.iterdir():
        if not d.is_dir() or d.name in keep or len(d.name) != 8 or not d.name.isdigit():
            continue
        try:
            for f in d.iterdir():
                f.unlink()
            d.rmdir()
            n += 1
        except OSError as e:
            logger.warning(f"evidence_tape · 清理 {d.name} 失败 · {e}")
    return n


def render_tapes(
    codes: list[tuple[str, str]], trade_date: date_type | None = None
) -> dict[str, str]:
    """批量产深页 · 返 {code: 相对路径}(失败的票不入 dict · 不冒泡)"""
    t = trade_date or today_cn()
    out: dict[str, str] = {}
    if not codes:
        return out
    gc_n = _gc_old_tapes()
    if gc_n:
        logger.info(f"evidence_tape · 清理超 {_RETENTION_DAYS} 天深页目录 {gc_n} 个")
    with db_session() as conn, conn.cursor() as cur:
        for code, name in codes:
            try:
                path = render_tape(cur, code, name, t)
                if path:
                    out[code] = path
            except Exception as e:  # noqa: BLE001 · 单票失败不拖累整批(诚实少一页 > 整批无页)
                logger.warning(f"evidence_tape · {code} 深页失败 · {type(e).__name__}: {e}")
    logger.info(f"evidence_tape · {t} 产深页 {len(out)}/{len(codes)}")
    return out


__all__ = ["render_tape", "render_tapes"]
