"""宽基脉搏(`#948` · 2026-10-16 用户作战台提出 · 0-LLM)· 大盘层面的资金动向,机器先看见、执行官再判.

## 为什么

2026-10-16 14:50~14:55 沪深300ETF 510300 一根 5 分钟量 10.25 亿份 → 14.89 亿份(前 30 分钟每根 1,000~2,700 万份),
沪深300 自日低 4127.94 拉回翻红 —— **系统盘中零感知**,执行官靠用户提问后手查新浪 5 分钟 K 才看到
(`docs/audits/INTRADAY-REPORT-2026-10-16.md` ⑦ 14:57 行)。原有的护盘判据只住在 `market_fuse` 14:33 一槽
(宽基 ETF 当日成交额 60 日分位 ≥98 才判 B),14:33 之后到收盘没有槽;作战台事件流与 PATROL `READINGS` 行都没有 ETF 段。

## 它做什么(交易时段每分钟一拍 · 与 `minute_watch` 同窗 09:31~11:30 / 13:00~14:57)

一次 `ifind_realtime.quotes`(行情池烧穿时自动走新浪应急口 · 行带 `source`)取 **国家队七只旗舰 ETF**
(`config/etf_index_map.yaml` 里 `national_team: true` 的 · 与 DEC-261 国家队格同一份名单)+ 保险丝护盘 B 的 4 码 +
沪深300 / 中证1000 的**累计**量额与现价,落一行快照,再算三样读数:

| 读数 | 口径 | 事件(状态变了才落 · 唤醒执行官) |
|---|---|---|
| **量能倍数** | 篮子最近 `SURGE_WINDOW_MIN` 个交易分钟成交额(两拍累计额之差)÷ 同一批分钟标签的 `BASE_DAYS` 日均值之和(`intraday_bars_daily` 1 分钟线 · 16:45 日更);单只同式按成交量(份)算 | `surge_up` / `surge_down` / `surge_flat`:倍数 ≥ `SURGE_RATIO`,方向按沪深300 同窗涨跌(死区 `DIR_BAND_PCT`);回落到 `SURGE_RESET_RATIO` 以下才算这一波结束 |
| **指数分时拐点** | 沪深300 现价 / 日内高低点相对昨收(%)| `turn_up`:日低 ≤ −`TURN_DEPTH_PCT` 且自日低收回 ≥ `TURN_RECOVER_PP` · `turn_down` 对称 · `cross_up` 翻红 / `cross_down` 翻绿(先走出 `TURN_DEPTH_PCT` 再回到昨收另一侧)|
| **护盘读数(滚动)** | `market_fuse.judge_rescue` 原函数原阈值:A 沪深300 当日 / 5 日跌幅 · B 保险丝 4 码当日累计额 60 日分位 · C 14:30 后自日低回升 | `rescue` / `strong_rescue`:档位比上一拍升 —— 14:33 一槽改成 14:30 后每分钟(保险丝 D 卡照旧只在 14:33 推)|

另印两条**次日确认**读数(每天一次):七只的上一份额日**净申赎**(`etf_fund_daily` 份额 × 净值 · 与 `game_state` 国家队格同口径)·
上一交易日本 job 的事件(哪几分钟放过量)—— 昨天尾盘放量是不是国家队申购,今天早上看份额就知道。

## 落库与读法

- 每拍一行 `intraday_analysis(task_id='broad_pulse', category='summary')`:`data_layer.quotes` 累计快照(下一拍做差用)·
  `data_layer.flow` / `index` / `rescue` 读数 · `analysis_layer.line` 一行人话(PATROL `READINGS` 行的「宽基」段原样引它)·
  `analysis_layer.surge_state` / `index_state` / `rescue_state` 状态机(进程重启从这里续,不重推)。
- 事件一行一条 `category='anomaly'`(`event_type='broad_pulse'`)⇒ `scripts/desk/desk_events.py` 读成
  `BROAD_PULSE <state> · <一句> · broad#<id>` 唤醒执行官;执行官要分钟路径读 `query_intraday(task_id='broad_pulse', category='summary', limit=N)`。

## 线 ETF(作战台设计 §E② · C6 Q4 · 2026-11-09 · 🔴 W2b DEC-338 改)

同一拍顺手取**盯盘面里每条线映射到的行业 ETF**(`line_member_tick` 最新一拍的线键 × `config/etf_line_map.yaml` · 原来只取 DEC-338 已退役的授权线)·
逐只两样读数:窗内成交额 ÷ 20 日同时段均额(同一份 `intraday_bars_daily` 基线 · 不足 `LINE_ETF_BASE_MIN_DAYS` 天 ⇒ 倍数 unknown)·
当日涨幅相对沪深300(pp)· 倍数 ≥ `LINE_ETF_SURGE_RATIO` ⇒ 这一格 `surging=true`。**不再单独出 `line_etf_surge_*` 叫醒**:
读数进 `line_tick_5min` 的 ETF 两列(W2a)与本模块摘要行,线事件在同一拍这条线另有线成形 / 扩散 / 线状态变时随那条事件带出
(`line_pulse.etf_pulse_at` 读本模块的 `surging`)· 摘要 `analysis_layer.line_etf_line` 给 PATROL「宽基 / 线 ETF」行原样引。
映射到的 ETF 也进 16:25 分钟线归档面(`intraday_bars_archive.target_codes`)· 基线不足的照宽基自愈回补。

## 只印不进闸

不武装腿、不下单、不推飞书卡、不改环境档、不进快核(红线 8 · 读数不是开关);事件 = 机械条件已满足的提示,
怎么用(持仓要不要拿过尾盘 · 买入要不要等 · 档位复核)归执行官。判据五件登记在 `constant_registry`(`broad_pulse.*`)。

## 基线自愈

篮子里某只 ETF 的 1 分钟线历史不足 `BASE_DAYS` 天(新进名单 / 漏补)⇒ 当天首拍顺手用 `intraday_bars_backfill.backfill_one`
回补 `HEAL_NATURAL_DAYS` 自然日(iFinD `ths_ds` · 一只一次调用);失败(如行情池烧穿)记进摘要、`HEAL_RETRY_MIN` 分钟后再试,
不足 `BASE_MIN_DAYS` 天的码不进篮子倍数(单只读数照印「基线缺」)。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "broad_pulse"
EVENT_TYPE = "broad_pulse"

# ── 判据(五件见 constant_registry `broad_pulse.*` · 改参走 scripts/register_constant_change.py)──
#: 量能窗(交易分钟)· 与用户手查的新浪 5 分钟 K 同尺度
SURGE_WINDOW_MIN = 5
#: 篮子窗内成交额 ÷ 同时段 20 日均值 ≥ 此 ⇒ 放量(2025-09-17 ~ 2026-10-15 三只有分钟线的旗舰合计 · 分钟级滚动 5 分钟窗
#: 54,984 个样本 p99 = 5.1 · 237 个交易日里 31 天至少一次 ≥5)
SURGE_RATIO = 5.0
#: 倍数回落到此以下 ⇒ 这一波结束(同样本 p90 = 2.0)· 在两线之间维持原状态(不来回推)
SURGE_RESET_RATIO = 2.0
#: 窗内沪深300 涨跌绝对值 < 此(%)⇒ 价平(flat)
DIR_BAND_PCT = 0.05
#: 基线取最近几个交易日
BASE_DAYS = 20
#: 基线少于几天的码不进篮子倍数
BASE_MIN_DAYS = 10
#: 拐点:先走出这么深(% · 相对昨收)
TURN_DEPTH_PCT = 0.5
#: 拐点:自日内极值收回 / 回落至少这么多(pp)
TURN_RECOVER_PP = 0.8

#: 快照漏拍时窗会变宽 · 超过这么多交易分钟就不判倍数(宁缺不错)
WINDOW_MAX_MIN = 8

# ── 线 ETF(盯盘面里每条线映射到的行业 ETF · 作战台设计 §E② · C6 Q4 · W2b)· 判据登 constant_registry `broad_pulse.LINE_ETF_*` ──
#: 单只线 ETF 最近 `SURGE_WINDOW_MIN` 分钟成交额 ÷ 20 日同时段均额 ≥ 此 ⇒ 放量(`surging=true` · W2b 起不单独叫醒 · 随线事件带出)
LINE_ETF_SURGE_RATIO = 3.0
# 🪦 `LINE_ETF_RESET_RATIO`(1.5 · 线 ETF 单独叫醒的滞回)W2b 起不再用 ⇒ DEC-342 死件确认删(12-03 · 登记表原语同批摘)
#: 同时段基线少于几天 ⇒ 倍数 unknown(不判 · 读数照印「基线缺」)
LINE_ETF_BASE_MIN_DAYS = 5
#: 基线自愈回补自然日(≈ 40 个交易日 > BASE_DAYS)
HEAL_NATURAL_DAYS = 60
#: 自愈失败后多久再试(分钟)
HEAL_RETRY_MIN = 30

INDEX_MAIN = "000300"  # 沪深300(国家队主战场 · 拐点 / 方向 / 护盘 A·C 都用它)
INDEX_CTX = "000852"  # 中证1000(题材短线的大盘背景 · 只印)
_INDEX_THS = {INDEX_MAIN: "000300.SH", INDEX_CTX: "000852.SH"}
_INDEX_CN = {INDEX_MAIN: "沪深300", INDEX_CTX: "中证1000"}

#: 交易时段(与 minute_watch 同窗 · 14:57 后是收盘集合竞价,不算连续竞价的量)
RUN_WINDOWS: tuple[tuple[time, time], ...] = (
    (time(9, 31), time(11, 30)),
    (time(13, 0), time(14, 57)),
)
#: 只取算得到的指标(实时池按行 × 指标计费)
RQ_INDICATORS = "latest,high,low,preClose,volume,amount,tradeDate,tradeTime"

SURGE_STATES: tuple[str, str, str] = ("surge_up", "surge_down", "surge_flat")
TURN_STATES = ("turn_up", "turn_down", "cross_up", "cross_down")
RESCUE_STATES = ("rescue", "strong_rescue")
STATE_CN = {
    "quiet": "平",
    "surge_up": "放量 · 价涨",
    "surge_down": "放量 · 价跌",
    "surge_flat": "放量 · 价平",
    "turn_up": "沪深300 自日低拐头",
    "turn_down": "沪深300 自日高回落",
    "cross_up": "沪深300 翻红",
    "cross_down": "沪深300 翻绿",
    "none": "无",
    "rescue": "护盘读数成立(A∧B)",
    "strong_rescue": "强护盘读数成立(A∧B∧C)",
    "line_etf_surge_up": "线 ETF 放量 · 价涨",
    "line_etf_surge_down": "线 ETF 放量 · 价跌",
    "line_etf_surge_flat": "线 ETF 放量 · 价平",
}
_RESCUE_RANK = {"none": 0, "rescue": 1, "strong_rescue": 2}
_BJ = ZoneInfo("Asia/Shanghai")
_SEMANTICS = "机械条件已满足的提示 · 不是指令 · 只印读数不进闸(#948)· 怎么用归执行官"


# ── 小工具 ────────────────────────────────────────────────────────────


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def bj(dt: datetime) -> datetime:
    """统一成北京时(PG `created_at` 按会话时区返回 · 不带时区的按北京时)."""
    return dt.replace(tzinfo=_BJ) if dt.tzinfo is None else dt.astimezone(_BJ)


def in_run_window(t: time) -> bool:
    """按**分钟**判窗(右端含)."""
    m = t.replace(second=0, microsecond=0)
    return any(a <= m <= b for a, b in RUN_WINDOWS)


def basket_codes() -> tuple[str, ...]:
    """篮子 = 国家队七只旗舰 ETF(DEC-261 口径单一真相 `config/etf_index_map.yaml`)."""
    from src.core.etf_index_map import national_team_codes

    return national_team_codes()


def fetch_codes(basket: Sequence[str]) -> list[str]:
    """一拍要取的码(iFinD 带后缀形态)= 篮子 ∪ 保险丝护盘 B 的 4 码 ∪ 两个指数."""
    from src.fetch.intraday_bars_backfill import _to_ifind_code
    from src.fetch.market_fuse import ETF_CODES as FUSE_ETF

    etfs = sorted({*basket, *FUSE_ETF})
    return [_to_ifind_code(c) for c in etfs] + [_INDEX_THS[INDEX_MAIN], _INDEX_THS[INDEX_CTX]]


def session_index(t: time) -> int:
    """连续竞价已过去的交易分钟数(0 ~ 240 · 纯函数)· 1 分钟线标签按「分钟末」记(09:31 = 09:30~09:31)."""
    m = t.hour * 60 + t.minute
    am0, am1, pm0, pm1 = 9 * 60 + 30, 11 * 60 + 30, 13 * 60, 15 * 60
    if m <= am0:
        return 0
    if m <= am1:
        return m - am0
    if m <= pm0:
        return 120
    return 120 + min(m, pm1) - pm0


def minute_label(i: int) -> str:
    """第 i 个交易分钟(1 ~ 240)的 1 分钟线标签 `HH:MM`(纯函数)."""
    base = 9 * 60 + 30 + i if i <= 120 else 13 * 60 + (i - 120)
    return f"{base // 60:02d}:{base % 60:02d}"


def window_labels(t0: time, t1: time) -> list[str]:
    """两拍之间(t0, t1]覆盖的 1 分钟线标签(跨午休自动接上 · 纯函数)."""
    return [minute_label(i) for i in range(session_index(t0) + 1, session_index(t1) + 1)]


def quote_snap(q: Mapping[str, Any]) -> dict[str, Any]:
    """一只码这一拍的累计读数(纯函数 · 缺键 None)."""
    return {
        "p": _f(q.get("price")),
        "v": _f(q.get("volume")),
        "a": _f(q.get("amount")),
        "h": _f(q.get("high")),
        "l": _f(q.get("low")),
        "pc": _f(q.get("pre_close")),
        "src": q.get("source") or None,
        "t": q.get("trade_time") or None,
    }


# ── 纯函数:量能 ────────────────────────────────────────────────────────


def pick_past(
    rows: Sequence[Mapping[str, Any]], now_t: time, window: int = SURGE_WINDOW_MIN
) -> Mapping[str, Any] | None:
    """从本日已落快照(新 → 旧)里挑「到现在恰好覆盖 ≥ window 个交易分钟」的最近一拍;窗宽超 `WINDOW_MAX_MIN` ⇒ None."""
    for r in rows:
        at = r.get("at")
        if not isinstance(at, datetime):
            continue
        n = len(window_labels(bj(at).time(), now_t))
        if n >= window:
            return r if n <= WINDOW_MAX_MIN else None
    return None


def window_flow(
    cur: Mapping[str, Mapping[str, Any]],
    past: Mapping[str, Mapping[str, Any]],
    labels: Sequence[str],
    base: Mapping[str, Any],
    codes: Sequence[str],
) -> dict[str, Any]:
    """两拍累计量额之差 vs 同标签基线 → 逐只 + 篮子倍数(纯函数).

    base = `{"days": {码: 天数}, "minutes": {码: {"HH:MM": [均量份, 均额元]}}}`。
    单只倍数按**成交量(份)**;篮子倍数按**成交额(元)**(不同 ETF 的份不可加)。
    """
    per: dict[str, dict[str, Any]] = {}
    amt_all = amt_based = base_amt = 0.0
    n_based = n_seen = 0
    days = base.get("days") or {}
    mins = base.get("minutes") or {}
    for c in codes:
        q1, q0 = cur.get(c) or {}, past.get(c) or {}
        v1, v0, a1, a0 = _f(q1.get("v")), _f(q0.get("v")), _f(q1.get("a")), _f(q0.get("a"))
        if v1 is None or v0 is None or a1 is None or a0 is None or v1 < v0 or a1 < a0:
            per[c] = {"vol": None, "amt": None, "ratio": None, "note": "两拍累计量缺或倒退"}
            continue
        dv, da = v1 - v0, a1 - a0
        n_seen += 1
        amt_all += da
        m = mins.get(c) or {}
        ok = int(days.get(c) or 0) >= BASE_MIN_DAYS
        bv = sum(_f((m.get(lb) or [None, None])[0]) or 0.0 for lb in labels)
        ba = sum(_f((m.get(lb) or [None, None])[1]) or 0.0 for lb in labels)
        per[c] = {
            "vol": round(dv),
            "amt": round(da, 2),
            "base_vol": round(bv) if ok else None,
            "ratio": round(dv / bv, 2) if ok and bv > 0 else None,
            "note": None if ok else f"基线 {int(days.get(c) or 0)} 天 < {BASE_MIN_DAYS}",
        }
        if ok and ba > 0:
            n_based += 1
            amt_based += da
            base_amt += ba
    return {
        "per_code": per,
        "labels": [labels[0], labels[-1]] if labels else [],
        "n_minutes": len(labels),
        "amt": round(amt_all, 2) if n_seen else None,
        "amt_based": round(amt_based, 2) if n_based else None,
        "base_amt": round(base_amt, 2) if n_based else None,
        "ratio": round(amt_based / base_amt, 2) if n_based and base_amt > 0 else None,
        "n_based": n_based,
        "n_codes": len(codes),
    }


def surge_state(
    ratio: float | None,
    chg_pct: float | None,
    prev: str | None,
    *,
    on: float = SURGE_RATIO,
    off: float = SURGE_RESET_RATIO,
    states: tuple[str, str, str] = SURGE_STATES,
) -> str:
    """篮子倍数 + 沪深300 同窗涨跌 → 状态(纯函数)· 两线之间维持上一拍状态(防在阈值附近来回推).

    线 ETF 同一把滞回(`on` / `off` / `states` 换成 `LINE_ETF_*` · 方向按 ETF 自己同窗涨跌)。"""
    prev = prev or "quiet"
    if ratio is None:
        return prev
    if ratio >= on:
        if chg_pct is not None and chg_pct >= DIR_BAND_PCT:
            return states[0]
        if chg_pct is not None and chg_pct <= -DIR_BAND_PCT:
            return states[1]
        return states[2]
    if ratio < off:
        return "quiet"
    return prev


def surge_emit(
    state: str, last_emit: str | None, *, states: tuple[str, str, str] = SURGE_STATES
) -> tuple[bool, str | None]:
    """放量事件推不推 + 新的「这一波上次推的状态」(纯函数).

    - 回到 `quiet` ⇒ 这一波结束,记录清空(下一波照推)
    - 一波里第一次进入放量 ⇒ 推
    - 一波里方向真翻(涨 ↔ 跌,或先「价平」后出了方向)⇒ 再推;方向回到「价平」不推
      (10-16 回放:14:47 放量价涨之后 14:57~14:59 窗内涨跌在 ±0.12% 里来回,逐拍推会刷屏)
    """
    if state not in states:
        return False, None
    if last_emit is None:
        return True, state
    if state != states[2] and state != last_emit:
        return True, state
    return False, last_emit


# ── 纯函数:线 ETF(盯盘面里每条线映射的行业 ETF)────────────────────────────────


# rule:readings.line_etf_pulse
# 线 ETF 读数(DEC-331 E② · 作战台设计 §E② · C6 Q4 · 只印读数不进闸)· 判据常量登规则原语与 constant_registry `broad_pulse.LINE_ETF_*`
def line_etf_flow(
    cur: Mapping[str, Mapping[str, Any]],
    past: Mapping[str, Mapping[str, Any]],
    labels: Sequence[str],
    base: Mapping[str, Any],
    codes: Sequence[str],
    idx_ret: float | None,
) -> dict[str, dict[str, Any]]:
    """逐只线 ETF:窗内成交额 ÷ 20 日同时段均额(基线 < `LINE_ETF_BASE_MIN_DAYS` 天 ⇒ unknown)· 窗内涨跌 ·
    当日涨幅相对沪深300(pp)(纯函数 · 额按元 · 与篮子同一份 1 分钟线基线 · 窗没满 ⇒ 只印涨幅与相对强弱)."""
    days = base.get("days") or {}
    mins = base.get("minutes") or {}
    out: dict[str, dict[str, Any]] = {}
    for c in codes:
        q1, q0 = cur.get(c) or {}, past.get(c) or {}
        p1, pc = _f(q1.get("p")), _f(q1.get("pc"))
        ret = round((p1 / pc - 1) * 100, 2) if p1 and pc else None
        rel = round(ret - idx_ret, 2) if ret is not None and idx_ret is not None else None
        a1, a0, p0 = _f(q1.get("a")), _f(q0.get("a")), _f(q0.get("p"))
        n_days = int(days.get(c) or 0)
        row: dict[str, Any] = {"ret": ret, "rel_pp": rel, "days": n_days}
        if a1 is None or a0 is None or a1 < a0 or not labels:
            out[c] = {
                **row,
                "amt": None,
                "ratio": None,
                "surging": None,
                "note": "量能窗未满 / 两拍累计额缺",
            }
            continue
        da = a1 - a0
        m = mins.get(c) or {}
        ba = sum(_f((m.get(lb) or [None, None])[1]) or 0.0 for lb in labels)
        ok = n_days >= LINE_ETF_BASE_MIN_DAYS and ba > 0
        ratio = round(da / ba, 2) if ok else None
        out[c] = {
            **row,
            "amt": round(da, 2),
            "base_amt": round(ba, 2) if ok else None,
            "ratio": ratio,
            # 🔴 W2b(DEC-338):线 ETF 放量不再单独叫醒,只随这条线同一拍的线成形 / 扩散 / 线状态变事件带出 ——
            #    「算不算放量」只在这里判一次(门槛住本模块),线事件读这一格(`line_pulse.etf_pulse_at`)
            "surging": None if ratio is None else ratio >= LINE_ETF_SURGE_RATIO,
            "win_chg_pct": round((p1 / p0 - 1) * 100, 4) if p1 and p0 else None,
            "note": None if ok else f"基线 {n_days} 天 < {LINE_ETF_BASE_MIN_DAYS} ⇒ 倍数 unknown",
        }
    return out


def line_etf_text(
    c: str, info: Mapping[str, Any], r: Mapping[str, Any], state: str | None = None
) -> str:
    """一只线 ETF 的读数一句(纯渲染)."""
    head = f"{c} {info.get('name') or ''}".strip()
    if info.get("line_name"):
        head += f"(线「{info['line_name']}」)"
    rel = r.get("rel_pp")
    note = f" · {r['note']}" if r.get("note") else ""
    body = (
        f"{SURGE_WINDOW_MIN} 分钟额 {_yi(r.get('amt'), 2)} 亿 {_ratio(r.get('ratio'))}(20 日同时段{note})"
        f" · 今日 {_pct(r.get('ret'))} · 相对沪深300 {f'{rel:+.2f}pp' if rel is not None else '—'}"
    )
    return (f"{STATE_CN.get(state, state)} · " if state else "") + f"{head} {body}"


# rule:readings.line_etf_pulse
def line_etf_line(
    at: datetime, per: Mapping[str, Mapping[str, Any]], info: Mapping[str, Mapping[str, Any]]
) -> str:
    """PATROL「宽基 / 线 ETF」行的线 ETF 段(纯渲染)· 盯盘面里的线一只都没映射到 ETF ⇒ 如实一句."""
    if not info:
        return f"线 ETF {at:%H:%M} · 盯盘面里的线没有映射到的 ETF(映射表 / 成员表缺)"
    parts = [line_etf_text(c, info.get(c) or {}, per.get(c) or {}) for c in sorted(info)]
    return f"线 ETF {at:%H:%M} · " + " ∣ ".join(parts)


# ── 纯函数:指数拐点 ──────────────────────────────────────────────────


def index_turns(
    ret: float | None, low_r: float | None, high_r: float | None, st: Mapping[str, Any] | None
) -> tuple[list[str], dict[str, Any]]:
    """沪深300 相对昨收的 现价 / 日低 / 日高(%)→ (本拍事件, 新状态)(纯函数).

    - `turn_up`:日低 ≤ −TURN_DEPTH 且现价自日低收回 ≥ TURN_RECOVER;之后要再创一个低 ≥ TURN_RECOVER 的新低才再推
    - `turn_down`:对称
    - `cross_up`:走出过 −TURN_DEPTH(日低或某一拍)后回到 ≥ 0(翻红);推过后要再跌到 −TURN_DEPTH 才重新上膛
    - `cross_down`:对称
    """
    s: dict[str, Any] = dict(st or {})
    ev: list[str] = []
    if ret is None:
        return ev, s
    if low_r is not None and low_r <= -TURN_DEPTH_PCT and ret - low_r >= TURN_RECOVER_PP:
        last = _f(s.get("turn_up_low"))
        if last is None or last - low_r >= TURN_RECOVER_PP:
            ev.append("turn_up")
            s["turn_up_low"] = round(low_r, 4)
    if high_r is not None and high_r >= TURN_DEPTH_PCT and high_r - ret >= TURN_RECOVER_PP:
        last = _f(s.get("turn_down_high"))
        if last is None or high_r - last >= TURN_RECOVER_PP:
            ev.append("turn_down")
            s["turn_down_high"] = round(high_r, 4)
    if ret <= -TURN_DEPTH_PCT or (
        not s.get("cross_up_fired") and low_r is not None and low_r <= -TURN_DEPTH_PCT
    ):
        s["cross_up_armed"] = True
    if ret >= TURN_DEPTH_PCT or (
        not s.get("cross_down_fired") and high_r is not None and high_r >= TURN_DEPTH_PCT
    ):
        s["cross_down_armed"] = True
    if s.get("cross_up_armed") and ret >= 0:
        ev.append("cross_up")
        s["cross_up_armed"], s["cross_up_fired"] = False, True
    if s.get("cross_down_armed") and ret <= 0:
        ev.append("cross_down")
        s["cross_down_armed"], s["cross_down_fired"] = False, True
    return ev, s


def index_readout(q: Mapping[str, Any] | None) -> dict[str, Any]:
    """指数一拍 → 相对昨收的现价 / 日低 / 日高(%)(纯函数)."""
    q = q or {}
    p, pc, lo, hi = _f(q.get("p")), _f(q.get("pc")), _f(q.get("l")), _f(q.get("h"))
    if not p or not pc:
        return {"ret": None, "low_r": None, "high_r": None, "price": p, "pre_close": pc}
    return {
        "ret": round((p / pc - 1) * 100, 4),
        "low_r": round((lo / pc - 1) * 100, 4) if lo else None,
        "high_r": round((hi / pc - 1) * 100, 4) if hi else None,
        "price": p,
        "pre_close": pc,
        "low": lo,
        "high": hi,
    }


def should_emit_rescue(state: str, prev: str | None) -> bool:
    """护盘读数:档位比上一拍升才推(none → rescue → strong_rescue)."""
    return _RESCUE_RANK.get(state, 0) > _RESCUE_RANK.get(prev or "none", 0)


# ── 纯函数:文案 ────────────────────────────────────────────────────────


def _yi(x: float | None, nd: int = 1) -> str:
    return f"{x / 1e8:.{nd}f}" if x is not None else "—"


def _pct(x: float | None, nd: int = 2) -> str:
    return f"{x:+.{nd}f}%" if x is not None else "—"


def _ratio(x: float | None) -> str:
    return f"×{x:.1f}" if x is not None else "×—"


def top_codes(flow: Mapping[str, Any], k: int = 2) -> list[tuple[str, dict[str, Any]]]:
    """倍数最高的 k 只(有倍数的优先 · 再按窗内额)."""
    per = flow.get("per_code") or {}
    items = [(c, v) for c, v in per.items() if v.get("vol") is not None]
    items.sort(
        key=lambda x: (x[1].get("ratio") is not None, x[1].get("ratio") or 0, x[1].get("amt") or 0),
        reverse=True,
    )
    return items[:k]


def surge_text(
    state: str, flow: Mapping[str, Any], chg_pct: float | None, idx: Mapping[str, Any]
) -> str:
    tops = " · ".join(
        f"{c} {_yi(v.get('vol'), 2)} 亿份 {_ratio(v.get('ratio'))}" for c, v in top_codes(flow)
    )
    return (
        f"宽基{STATE_CN.get(state, state)} · 七只 {flow.get('n_minutes')} 分钟额 {_yi(flow.get('amt'))} 亿"
        f"(20 日同时段 {_ratio(flow.get('ratio'))} · 基线 {flow.get('n_based')}/{flow.get('n_codes')})"
        f" · {tops or '逐只缺'} · 沪深300 窗内 {_pct(chg_pct)} · 现 {_pct(idx.get('ret'))}"
    )


def turn_text(ev: str, idx: Mapping[str, Any]) -> str:
    ret, lo, hi = idx.get("ret"), idx.get("low_r"), idx.get("high_r")
    if ev == "turn_up":
        body = f"日低 {_pct(lo)} → 现 {_pct(ret)}(收回 {(ret or 0) - (lo or 0):.2f}pp)"
    elif ev == "turn_down":
        body = f"日高 {_pct(hi)} → 现 {_pct(ret)}(回落 {(hi or 0) - (ret or 0):.2f}pp)"
    elif ev == "cross_up":
        body = f"日低 {_pct(lo)} → 现 {_pct(ret)}"
    else:
        body = f"日高 {_pct(hi)} → 现 {_pct(ret)}"
    return f"{STATE_CN.get(ev, ev)} · {body}"


def rescue_text(state: str, metrics: Mapping[str, Any]) -> str:
    ix, etf = metrics.get("index") or {}, metrics.get("etf") or {}

    def ok(k: str) -> str:
        return "✓" if metrics.get(k) else "✗"

    p = etf.get("amount_pctile_60d")
    rb = ix.get("rebound_pp")
    return (
        f"护盘 {STATE_CN.get(state, state)} · A{ok('a_hit')} 沪深300 {_pct(ix.get('ret_today_pct'))} / 5 日 {_pct(ix.get('ret_5d_pct'))}"
        f" · B{ok('b_hit')} 保险丝 4 码累计额 60 日分位 {f'{p:.0f}' if p is not None else '—'}"
        f" · C{ok('c_hit')} 自日低 {f'+{rb:.2f}pp' if rb is not None else '—(14:30 后才算)'}(与 14:33 保险丝同判据)"
    )


def summary_line(
    at: datetime,
    flow: Mapping[str, Any] | None,
    idx: Mapping[str, Any],
    ctx: Mapping[str, Any],
    rescue: Mapping[str, Any],
    prior: Mapping[str, Any],
    chg_pct: float | None,
) -> str:
    """PATROL `READINGS` 行「宽基」段原样引的一行(纯函数)."""
    parts = [f"宽基 {at:%H:%M}"]
    if flow and flow.get("n_minutes"):
        tops = " · ".join(
            f"{c} {_yi(v.get('vol'), 2)} 亿份 {_ratio(v.get('ratio'))}"
            for c, v in top_codes(flow, 1)
        )
        parts.append(
            f"七只 {flow['n_minutes']} 分钟额 {_yi(flow.get('amt'))} 亿 {_ratio(flow.get('ratio'))}"
            f"(20 日同时段 · 基线 {flow.get('n_based')}/{flow.get('n_codes')})"
            + (f" · {tops}" if tops else "")
        )
    else:
        parts.append("量能窗未满(开盘 5 分钟内 / 漏拍)")
    lo, hi = idx.get("low_r"), idx.get("high_r")
    parts.append(
        f"沪深300 {_pct(idx.get('ret'))}(窗内 {_pct(chg_pct)} · 日低 {_pct(lo)} · 日高 {_pct(hi)})"
        f" · 中证1000 {_pct(ctx.get('ret'))}"
    )
    st = rescue.get("state")
    if st:
        m = rescue.get("metrics") or {}
        p = (m.get("etf") or {}).get("amount_pctile_60d")
        parts.append(
            f"护盘读数 {STATE_CN.get(st, st)}(A{'✓' if m.get('a_hit') else '✗'}"
            f" B{'✓' if m.get('b_hit') else '✗'}{f' 分位 {p:.0f}' if p is not None else ''}"
            f" C{'✓' if m.get('c_hit') else '✗'})"
        )
    ns = prior.get("net_sub") or {}
    if ns.get("yuan") is not None:
        parts.append(
            f"七只净申赎 {ns['yuan'] / 1e8:+.1f} 亿(份额 {ns.get('d1')} 对 {ns.get('d0')})"
        )
    pe = prior.get("prev_events") or []
    if pe:
        parts.append(
            f"上一交易日({prior.get('prev_date')})宽基事件 "
            + " ".join(f"{e['t']} {e['st']}" for e in pe[:6])
        )
    return " · ".join(parts)


# ── 读 PG ────────────────────────────────────────────────────────────

_SQL_BASE = """
SELECT code, to_char(bar_time, 'HH24:MI') AS hm, avg(volume)::float8 AS v, avg(amount)::float8 AS a,
       count(DISTINCT trade_date) AS n
FROM (
  SELECT code, trade_date, bar_time, volume, amount,
         dense_rank() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rk
  FROM intraday_bars_daily
  WHERE code = ANY(%(codes)s) AND granularity = '1min' AND trade_date < %(d)s AND trade_date >= %(lo)s
) t
WHERE rk <= %(k)s
GROUP BY code, hm
"""

_SQL_RECENT = f"""
SELECT id, created_at AS at, data_layer->'quotes' AS quotes, analysis_layer AS a
FROM intraday_analysis
WHERE task_id = '{TASK_ID}' AND category = 'summary' AND date = %(d)s AND created_at < %(now)s
ORDER BY created_at DESC LIMIT 15
"""

_SQL_PREV_EVENTS = f"""
SELECT date, to_char(created_at AT TIME ZONE 'Asia/Shanghai', 'HH24:MI') AS t, analysis_layer->>'state' AS st
FROM intraday_analysis
WHERE task_id = '{TASK_ID}' AND category = 'anomaly'
  AND date = (SELECT max(date) FROM intraday_analysis WHERE task_id = '{TASK_ID}' AND category = 'anomaly' AND date < %(d)s)
ORDER BY created_at
"""

_SQL_INSERT = """
INSERT INTO intraday_analysis (date, task_id, category, scope, stock_codes, themes, data_layer, analysis_layer,
    meta_layer, source_type, data_freshness, created_at)
VALUES (%(d)s, %(task)s, %(cat)s, 'global', %(codes)s, %(themes)s, %(data)s, %(analysis)s, %(meta)s,
    'local_fetch', 'L1', %(at)s)
RETURNING id
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def load_baseline(conn: Any, d: date, codes: Sequence[str], k: int = BASE_DAYS) -> dict[str, Any]:
    """篮子各码最近 k 个交易日(不含今天)每个 1 分钟标签的均量 / 均额."""
    rows = _rows(
        conn, _SQL_BASE, {"codes": list(codes), "d": d, "lo": d - timedelta(days=k * 3), "k": k}
    )
    days: dict[str, int] = {}
    mins: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        c = str(r["code"])
        days[c] = max(days.get(c, 0), int(r["n"] or 0))
        mins.setdefault(c, {})[str(r["hm"])] = [_f(r["v"]) or 0.0, _f(r["a"]) or 0.0]
    return {"days": {c: days.get(c, 0) for c in codes}, "minutes": mins}


def prior_context(conn: Any, d: date, codes: Sequence[str]) -> dict[str, Any]:
    """次日确认读数(每天一次):七只上一份额日净申赎 + 上一交易日本 job 的事件."""
    out: dict[str, Any] = {"net_sub": {}, "prev_events": [], "prev_date": None}
    try:
        from src.fetch.game_state import _etf_shares_series, _flow_from_series

        series = _etf_shares_series(conn, list(codes), d - timedelta(days=20), d)
        tot, seen, d1, d0 = 0.0, 0, None, None
        for s in series.values():
            fl = _flow_from_series(s, 1)
            if fl is None:
                continue
            tot += fl
            seen += 1
            d1 = max(d1 or s[-1][0], s[-1][0])
            d0 = max(d0 or s[-2][0], s[-2][0])
        if seen:
            out["net_sub"] = {
                "yuan": round(tot, 2),
                "n": seen,
                "d1": d1.strftime("%m-%d") if d1 else None,
                "d0": d0.strftime("%m-%d") if d0 else None,
            }
    except Exception as e:  # noqa: BLE001 · 份额读失败只少这一段
        logger.warning(f"{TASK_ID} · 净申赎读失败 · {type(e).__name__}: {e!s:.100}")
        conn.rollback()
    try:
        ev = _rows(conn, _SQL_PREV_EVENTS, {"d": d})
        out["prev_events"] = [{"t": r["t"], "st": r["st"]} for r in ev]
        out["prev_date"] = ev[0]["date"].strftime("%m-%d") if ev else None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 上一交易日事件读失败 · {type(e).__name__}: {e!s:.100}")
        conn.rollback()
    return out


def rescue_readout(
    idx: Mapping[str, Any],
    quotes: Mapping[str, Mapping[str, Any]],
    now_t: time,
    hist: Mapping[str, Any],
) -> dict[str, Any]:
    """保险丝护盘判据滚动版:`market_fuse.judge_rescue` 原函数 · 输入与 14:33 槽同构(C 只在 14:30 后算)."""
    from src.fetch.market_fuse import ETF_CODES as FUSE_ETF
    from src.fetch.market_fuse import judge_rescue, percentile_of

    price, lc = idx.get("price"), idx.get("pre_close")
    closes = hist.get("bench5") or []
    ret_5d = (
        round((price / closes[4] - 1) * 100, 4)
        if price and len(closes) >= 5 and closes[4]
        else None
    )
    rebound = None
    if now_t >= time(14, 30) and price and lc and idx.get("low"):
        rebound = round((price - idx["low"]) / lc * 100, 4)
    amt, seen = 0.0, 0
    for c in FUSE_ETF:
        a = _f((quotes.get(c) or {}).get("a"))
        if a is not None:
            amt += a
            seen += 1
    pctile, win = percentile_of(amt if seen else None, list(hist.get("etf_amt60") or []))
    state, metrics = judge_rescue(
        {"ret_today_pct": idx.get("ret"), "ret_5d_pct": ret_5d, "rebound_pp": rebound},
        {
            "amount_pctile_60d": pctile,
            "window_days": win,
            "amount_today_yuan": round(amt, 2) if seen else None,
            "etf_quoted_n": seen,
        },
    )
    return {"state": state, "metrics": metrics}


def _fuse_history(d: date) -> dict[str, Any]:
    """保险丝分位窗与 5 日收盘(每天一次 · 读 PG · 与 14:33 槽同源)."""
    from src.fetch.market_fuse import PCTILE_WINDOW, _bench_closes, _etf_amount_rows_pg

    try:
        bench = [_f(r.get("close")) for r in _bench_closes(d, inclusive=False, n=5)]
        amt = [
            a
            for r in _etf_amount_rows_pg(d, inclusive=False, n=PCTILE_WINDOW)
            if (a := _f(r.get("amt"))) is not None
        ]
        return {"bench5": bench, "etf_amt60": amt}
    except Exception as e:  # noqa: BLE001 · 历史读失败 ⇒ A 的 5 日腿与 B 判不了(judge_rescue 按缺处理)
        logger.warning(f"{TASK_ID} · 保险丝历史读失败 · {type(e).__name__}: {e!s:.100}")
        return {"bench5": [], "etf_amt60": []}


# ── 每日缓存 + 基线自愈 ──────────────────────────────────────────────

_DAY_CACHE: dict[str, Any] = {}


def reset_cache() -> None:
    _DAY_CACHE.clear()


def _default_heal(code: str, d: date) -> dict[str, Any]:
    from src.fetch.intraday_bars_backfill import backfill_one

    return backfill_one(code, d - timedelta(days=HEAL_NATURAL_DAYS), d - timedelta(days=1))


def day_context(
    conn: Any,
    d: date,
    n: datetime,
    codes: Sequence[str],
    heal: Callable[[str, date], Mapping[str, Any]] | None,
    extra_codes: Sequence[str] = (),
) -> dict[str, Any]:
    """基线 / 保险丝历史 / 次日确认读数 —— 每天算一次;基线不足的码先自愈回补(失败 HEAL_RETRY_MIN 分钟后再试).

    `extra_codes`(线 ETF · 盘中随盯盘面的线出现)只进基线与自愈,不进次日确认读数(净申赎只算国家队七只);码集变了 ⇒ 基线重读一次。"""
    if _DAY_CACHE.get("d") != d:
        _DAY_CACHE.clear()
        _DAY_CACHE.update({"d": d, "heal_tried": {}, "heal_log": []})
    all_codes = sorted({*codes, *extra_codes})
    base = _DAY_CACHE.get("base")
    if base is None or _DAY_CACHE.get("base_codes", sorted(codes)) != all_codes:
        base = load_baseline(conn, d, all_codes)
        _DAY_CACHE["base"] = base
        _DAY_CACHE["base_codes"] = all_codes
    short = [c for c in all_codes if int(base["days"].get(c) or 0) < BASE_DAYS]
    if short and heal is not None:
        tried: dict[str, datetime] = _DAY_CACHE["heal_tried"]
        due = [
            c for c in short if c not in tried or n - tried[c] >= timedelta(minutes=HEAL_RETRY_MIN)
        ]
        healed = False
        for c in due:
            tried[c] = n
            try:
                r = dict(heal(c, d))
            except Exception as e:  # noqa: BLE001 · 自愈失败不拖本拍
                r = {"code": c, "rows": 0, "error": f"{type(e).__name__}: {e!s:.120}"}
            _DAY_CACHE["heal_log"].append(
                {"at": n.strftime("%H:%M"), **{k: r.get(k) for k in ("code", "rows", "error")}}
            )
            if r.get("rows") and not r.get("error"):
                healed = True
        if healed:
            base = load_baseline(conn, d, all_codes)
            _DAY_CACHE["base"] = base
    if "fuse" not in _DAY_CACHE:
        _DAY_CACHE["fuse"] = _fuse_history(d)
    if "prior" not in _DAY_CACHE:
        _DAY_CACHE["prior"] = prior_context(conn, d, codes)
    return {
        "base": base,
        "fuse": _DAY_CACHE["fuse"],
        "prior": _DAY_CACHE["prior"],
        "heal_log": list(_DAY_CACHE["heal_log"])[-8:],
    }


# ── 一拍 ──────────────────────────────────────────────────────────────


def _default_quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    from src.fetch.ifind_realtime import quotes

    return quotes(codes, RQ_INDICATORS)


def _jsonb(obj: Any) -> Jsonb:
    return Jsonb(json.loads(json.dumps(obj, ensure_ascii=False, default=str)))


def _insert(
    conn: Any, d: date, cat: str, codes: list[str], data: Any, analysis: Any, at: datetime
) -> int:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_INSERT,
            {
                "d": d,
                "task": TASK_ID,
                "cat": cat,
                "codes": _jsonb(codes),
                "themes": _jsonb(["宽基", "国家队", "沪深300"]),
                "data": _jsonb(data),
                "analysis": _jsonb(analysis),
                "meta": _jsonb({"version": "v1", "ref": "#948"}),
                "at": at,
            },
        )
        return int((cur.fetchone() or {}).get("id") or 0)


#: 盯盘面里的线(`line_member_tick` 截至此刻最新一拍的线键 · W2a 写)与线名(`line_tick_5min` 最新一拍)
_SQL_SURFACE_LINES = """
SELECT DISTINCT m.line_key, t.line_name FROM line_member_tick m
  LEFT JOIN LATERAL (
    SELECT line_name FROM line_tick_5min x
     WHERE x.trade_date = m.trade_date AND x.line_key = m.line_key AND x.tick_ts <= %(t)s
     ORDER BY x.tick_ts DESC LIMIT 1
  ) t ON true
 WHERE m.trade_date = %(d)s AND m.line_key IS NOT NULL
   AND m.tick_ts = (SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(t)s)
"""


def surface_line_etfs(
    lines: Mapping[str, str | None], etf_map: Mapping[str, Mapping[str, Any]]
) -> dict[str, dict[str, Any]]:
    """盯盘面里每条线 → 映射表里对应的行业 ETF(纯函数 · W2b:不再只取授权线)· {etf: {line_key, line_name, name}}.

    `lines` = {线键 `reason:<词>`: 线名};映射表每只 ETF 的 `lines` 是题材键 ⇒ 线键相同即映射;一只 ETF 映射到几条线取先到的那条。"""
    out: dict[str, dict[str, Any]] = {}
    for code, e in sorted((etf_map or {}).items()):
        keys = {str(x) for x in (e or {}).get("lines") or []}
        for lk in sorted(lines):
            if lk in keys:
                out[str(code)] = {
                    "line_key": lk,
                    "line_name": lines.get(lk) or lk.split(":", 1)[-1],
                    "name": str((e or {}).get("name") or ""),
                }
                break
    return out


def line_etf_map(conn: Any, d: date, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """此刻盯盘面里每条线映射到的行业 ETF {码: {line_key, line_name, name}}(`line_member_tick` × `config/etf_line_map.yaml`)·
    成员表还没有这一拍 / 映射表缺 / 读失败 ⇒ {}(线 ETF 段如实印「没有」)."""
    try:
        from src.core.etf_line_map import etf_map

        emap = etf_map()
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_SURFACE_LINES, {"d": d, "t": now or now_cn()})
            lines = {str(r["line_key"]): r.get("line_name") for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001 · 线 ETF 是附加读数 · 读不到不拖宽基本拍
        logger.warning(f"{TASK_ID} · 线 ETF 映射读不到 · {type(e).__name__}: {e!s:.100}")
        return {}
    return surface_line_etfs(lines, emap)


def run_broad_pulse(
    conn: Any,
    now: datetime | None = None,
    fetch: Callable[[list[str]], Mapping[str, Mapping[str, Any]]] | None = None,
    heal: Callable[[str, date], Mapping[str, Any]] | None = _default_heal,
) -> dict[str, Any]:
    """一拍:取数 → 量能 / 拐点 / 护盘三读数 → 状态变了落事件 + 每拍一行摘要 · 返如实回执(不 commit · 调用方提交)."""
    n = bj(now or now_cn())
    if not in_run_window(n.time()):
        return {"skipped": "outside_window"}
    d = n.date()
    codes = list(basket_codes())
    # 🔴 作战台设计 §E② / C6 Q4 → W2b:盯盘面里每条线对应的行业 ETF 同一次取数(只多几只 · 不另开一路行情)
    lmap = line_etf_map(conn, d, now=n)
    line_codes = sorted(lmap)
    want = fetch_codes(codes)
    if line_codes:
        from src.fetch.intraday_bars_backfill import _to_ifind_code

        want += [x for x in (_to_ifind_code(c) for c in line_codes) if x not in want]
    raw = (fetch or _default_quotes)(want)
    quotes = {str(c): quote_snap(q) for c, q in raw.items()}
    if not quotes:
        return {"skipped": "no_quotes", "at": n.isoformat(timespec="seconds")}
    ctx = day_context(conn, d, n, codes, heal, extra_codes=line_codes)
    recent = _rows(conn, _SQL_RECENT, {"d": d, "now": n})
    last_a: dict[str, Any] = (recent[0].get("a") or {}) if recent else {}

    idx = index_readout(quotes.get(INDEX_MAIN))
    idx_ctx = index_readout(quotes.get(INDEX_CTX))
    past = pick_past(recent, n.time())
    flow: dict[str, Any] | None = None
    chg_pct: float | None = None
    if past is not None:
        pq = past.get("quotes") or {}
        flow = window_flow(
            quotes, pq, window_labels(bj(past["at"]).time(), n.time()), ctx["base"], codes
        )
        p0, p1 = _f((pq.get(INDEX_MAIN) or {}).get("p")), idx.get("price")
        chg_pct = round((p1 / p0 - 1) * 100, 4) if p0 and p1 else None
    le_per = line_etf_flow(
        quotes,
        (past or {}).get("quotes") or {},
        window_labels(bj(past["at"]).time(), n.time()) if past is not None else [],
        ctx["base"],
        line_codes,
        idx.get("ret"),
    )
    prev_surge = last_a.get("surge_state")
    s_state = surge_state((flow or {}).get("ratio"), chg_pct, prev_surge)
    s_emit, s_last = surge_emit(s_state, last_a.get("surge_emitted"))
    if s_emit and flow is None:  # 状态是从上一拍延续来的(本拍窗没满)⇒ 不凭空推
        s_emit, s_last = False, last_a.get("surge_emitted")
    turn_ev, idx_state = index_turns(
        idx["ret"], idx["low_r"], idx["high_r"], last_a.get("index_state")
    )
    rescue = rescue_readout(idx, quotes, n.time(), ctx["fuse"])
    prev_rescue = last_a.get("rescue_state")

    events: list[tuple[str, str]] = []
    if s_emit and flow is not None:
        events.append((s_state, surge_text(s_state, flow, chg_pct, idx)))
    for ev in turn_ev:
        events.append((ev, turn_text(ev, idx)))
    if should_emit_rescue(rescue["state"], prev_rescue):
        events.append((rescue["state"], rescue_text(rescue["state"], rescue["metrics"])))

    snap_codes = sorted(quotes)
    rec: dict[str, Any] = {"at": n.isoformat(timespec="seconds"), "events": []}
    for st, txt in events:
        rid = _insert(
            conn,
            d,
            "anomaly",
            [c for c in codes if c in quotes] + [INDEX_MAIN],
            {
                "at": n.isoformat(timespec="seconds"),
                "flow": flow,
                "index": idx,
                "window_chg_pct": chg_pct,
                "rescue": rescue,
            },
            {
                "event_type": EVENT_TYPE,
                "state": st,
                "label": f"宽基脉搏 · {STATE_CN.get(st, st)}",
                "name": "宽基",
                "summary": txt,
                "semantics": _SEMANTICS,
            },
            n,
        )
        rec["events"].append({"id": rid, "state": st})
    le_line = line_etf_line(n, le_per, lmap)

    line = summary_line(n, flow, idx, idx_ctx, rescue, ctx["prior"], chg_pct)
    _insert(
        conn,
        d,
        "summary",
        snap_codes,
        {
            "at": n.isoformat(timespec="seconds"),
            "quotes": quotes,
            "flow": flow,
            "window_chg_pct": chg_pct,
            "index": {INDEX_MAIN: idx, INDEX_CTX: idx_ctx},
            "rescue": rescue,
            "prior": ctx["prior"],
            "baseline_days": ctx["base"]["days"],
            "heal_log": ctx["heal_log"],
            "sources": sorted({str(q.get("src")) for q in quotes.values() if q.get("src")}),
            "line_etf": {"map": lmap, "per": le_per},
        },
        {
            "surge_state": s_state,
            "surge_emitted": s_last,
            "index_state": idx_state,
            "rescue_state": rescue["state"],
            "n_events": len(events),
            "line": line,
            "line_etf_line": le_line,
        },
        n,
    )
    rec["line"] = line
    rec["line_etf_line"] = le_line
    rec["ratio"] = (flow or {}).get("ratio")
    return rec


@scheduled_job(
    trigger="cron",
    operation="broad_pulse",  # 字面量(`job_registration_drift` 静态扫描只认字面量)· = TASK_ID
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-14",
    minute="*",
    second=20,
    max_instances=1,
    coalesce=True,
)
def job_broad_pulse(now: datetime | None = None) -> dict[str, Any]:
    """交易日 09:31~11:30 / 13:00~14:57 每分钟(:20 秒)· 宽基 ETF 量能 + 沪深300 拐点 + 护盘读数滚动(#948 · 0-LLM 不推卡)."""
    from src.db.pool import db_session

    n = now or now_cn()
    if not in_run_window(n.time()):
        return {"skipped": "outside_window"}
    try:
        with db_session() as conn:
            out = run_broad_pulse(conn, n)
            conn.commit()
            return out
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"{TASK_ID} · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


__all__ = [
    "BASE_DAYS",
    "BASE_MIN_DAYS",
    "DIR_BAND_PCT",
    "EVENT_TYPE",
    "LINE_ETF_BASE_MIN_DAYS",
    "LINE_ETF_SURGE_RATIO",
    "SURGE_RATIO",
    "SURGE_RESET_RATIO",
    "SURGE_WINDOW_MIN",
    "TASK_ID",
    "TURN_DEPTH_PCT",
    "TURN_RECOVER_PP",
    "basket_codes",
    "fetch_codes",
    "in_run_window",
    "index_readout",
    "index_turns",
    "job_broad_pulse",
    "line_etf_flow",
    "line_etf_line",
    "line_etf_map",
    "surface_line_etfs",
    "line_etf_text",
    "load_baseline",
    "minute_label",
    "pick_past",
    "run_broad_pulse",
    "session_index",
    "summary_line",
    "surge_emit",
    "surge_state",
    "window_flow",
    "window_labels",
]
