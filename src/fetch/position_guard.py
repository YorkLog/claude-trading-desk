"""主仓 swing 持仓动态止盈止损 · 机器 trailing 层(DEC-158 C8-A · 拍板17 · 0 LLM)

⚠️ DEC-158 钦定(2026-07-04 ·用户补拍板 17)· 重大变更需用户当场拍板
详见 docs/proposals/DEC-158-PLAN-execution-chain-overhaul-2026-07-04.md §2 拍板17 + §4 C8

## 为什么(实证)

B7 dashboard 上线后用户发现某股 +53% 止损仍挂建仓期 76 静态价 —— 决策止损不随涨提。
A+B 双层:A 机器 trailing(本模块)+ B LLM 提损(evening/morning manage_trigger 按结构位)。

## 机制(A 层)

每交易日 19:05(18:45 daily_quotes EOD 回填后 · 原「19:30 r1_early 前」的 r1 漏斗已退役)对 **main 账户**持仓(三轨随 DEC-218 D5 退役 · 原写 swing 轨):
- 自动武装/上移「残仓保护位」进 trigger_ledger(🔴 **DEC-213 §1.3 / PLAN 4.8 改口径**):
  armed_by='position_guard' · type='below' · value = **max(峰值 × (1 − k×ATR20%), 成本)**
  · k 按兑现窗口缩放:**T≤5 → ×1 · T>5 → ×1.5**(`remnant_guard_k`)· 收盘口径
  · 峰值与 ATR **一律读前复权 `daily_quotes_qfq`**(不复权链在除权日会同时造假峰与假波幅)
  · **保护位 ≥ 成本**(兑现掉一半之后,残仓不许「赚过一倍再亏回本」)
  (旧口径 15% 固定回撤 / MA20 / 浮盈阶梯已被替代 —— 三者都是数周尺度,与 T≤10 错配)
- **只升不降**:DB 层 `raise_armed_value` WHERE value < new_value enforce(单调上移);
  **击穿后可重挂**(DEC-210 B-1 改判 DEC-173 §4.3 的 hard ratchet),退让留痕 `retreat_log`
- 首次武装若保护位已高于现价 → cap 到 现价×0.99(避免武装即触发的陈旧告警 · cap 必 log)
- trigger_scan 盘中 5 分钟盯(扫描面已扩 holdings · C8)· 触发弹卡**不自动卖**(哲学 1)
- 持仓清仓/转轨 → 自动撤防(disarm 带理由)

## 边界(拍板 17 钦定)

- core 轨**不适用**(动态估值退出 · 绝不因涨多提损砍仓)· t1 已有打板 ebb 监控(DEC-150)不重复
- 与 position_risk_watch ③ 静态决策止损并存不冲突:③ = 决策止损(EOD 次晨)·
  本模块 = 动态保护轨(盘中 5min)· 语义分工已注记
"""

from __future__ import annotations

from typing import Any, cast

import psycopg
from psycopg.rows import dict_row

from src.core.board_rules import is_etf_code
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db import holdings as holdings_db
from src.db import trigger_ledger as tl_db
from src.db.pool import transactional
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# 峰值回撤比例(swing 默认 15% · 启发值首跑校准 · 拍板17)
_TRAIL_DRAWDOWN_PCT = 0.15
# 首次武装价内 cap(保护位 ≥ 现价时压到现价下方 · 避免武装即触发)
_NEW_ARM_CAP_RATIO = 0.99

_ARMED_BY = "position_guard"
#: 🔴 全盘复盘 12-03 B-8 ②:残仓保护腿的对外名字(只作读数)
COST_LINE_LABEL = "成本线读数"

# 本周期以来收盘峰 + MA20(**前复权** `daily_quotes_qfq` · 本周期起点 `cycle_opened_at` 起 · 250 日窗兜底)
# ma_from:除权重置时限定均线窗起点(2026-07-05 统一修改批遗留参数)· 常规传远古日 = 无限制
#
# 🔴 口径变更 2026-09-03(DEC-213 §1.3 / PLAN 4.8)· **改读 `daily_quotes_qfq`**:
#   保护位现在是「峰值 − k×ATR」,峰值与 ATR 必须同一条价链;不复权链在除权日会同时给出
#   一个假的峰(除权前的高价)与一个假的巨大真实波幅 ⇒ 保护位当天被砸穿。
#   `ma20` 仍取出来,但**只进 confirm 的对照栏**,不再进 max(DEC-213 §1.3「替代 MA20」)。
_GUARD_INPUT_SQL = """
SELECT AVG(t.close) FILTER (WHERE t.rn <= 20 AND t.trade_date >= %(ma_from)s::date) AS ma20,
       MAX(t.close) FILTER (WHERE t.trade_date >= %(entry)s::date) AS peak_since_entry
FROM (
    SELECT close, trade_date,
           ROW_NUMBER() OVER (ORDER BY trade_date DESC) AS rn
    FROM daily_quotes_qfq
    WHERE code = %(code)s
    ORDER BY trade_date DESC LIMIT 250
) t
"""

#: ATR20 输入(**前复权** · 最新在前 · 需 window+1 根)· 公式走 `analytics.volatility.atr_pct`
_GUARD_ATR_SQL = """
SELECT high, low, close FROM daily_quotes_qfq
WHERE code = %(code)s ORDER BY trade_date DESC LIMIT %(n)s
"""

# 最近已生效除权日(dividend_events.ex_date TEXT YYYYMMDD · tushare 镜像)
_LATEST_EX_SQL = """
SELECT max(ex_date) AS ex FROM dividend_events
WHERE code = %(code)s AND ex_date IS NOT NULL AND ex_date <= %(today_compact)s
"""

_LATEST_EX_BY_FACTOR_SQL = """
SELECT max(trade_date) AS ex FROM (
    SELECT trade_date, adj_factor, close,
           LAG(adj_factor) OVER (PARTITION BY code ORDER BY trade_date) AS prev_af,
           LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
    FROM daily_quotes
    WHERE code = %(code)s AND trade_date <= %(today)s::date
      AND trade_date >= %(today)s::date - INTERVAL '400 days'
) t
WHERE adj_factor IS NOT NULL AND prev_af IS NOT NULL AND adj_factor <> prev_af
  AND close > 0 AND prev_close > 0 AND adj_factor > 0 AND prev_af > 0
  AND abs(ln(close / prev_close) - ln(prev_af / adj_factor)) <= 0.30
"""


#: 建仓日之后**经过印证**的除权跳变累计比率 Π(prev_af / af)(与 `_LATEST_EX_BY_FACTOR_SQL` 同一条印证式)
#: —— 乘到不复权成本上 = 折算到今天价格基准的成本。无印证跳变 ⇒ NULL(调用方退回「不判水下」)。
_EX_COST_RATIO_SQL = """
SELECT exp(sum(ln(prev_af / adj_factor))) AS ratio, count(*) AS n FROM (
    SELECT trade_date, adj_factor, close,
           LAG(adj_factor) OVER (PARTITION BY code ORDER BY trade_date) AS prev_af,
           LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
    FROM daily_quotes
    WHERE code = %(code)s AND trade_date <= %(today)s::date
      AND trade_date >= %(entry)s::date - INTERVAL '15 days'
) t
WHERE trade_date > %(entry)s::date
  AND adj_factor IS NOT NULL AND prev_af IS NOT NULL AND adj_factor <> prev_af
  AND close > 0 AND prev_close > 0 AND adj_factor > 0 AND prev_af > 0
  AND abs(ln(close / prev_close) - ln(prev_af / adj_factor)) <= 0.30
"""


def _ex_cost_ratio(
    conn: psycopg.Connection[Any], code: str, entry_iso: str, today_iso: str
) -> float | None:
    """建仓后印证过的除权累计比率 · 无跳变 / 读失败 ⇒ None(不猜)."""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_EX_COST_RATIO_SQL, {"code": code, "entry": entry_iso, "today": today_iso})
            r = cur.fetchone() or {}
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 退回原口径(不判水下),留痕
        logger.warning(
            f"position_guard · {code} 除权成本比率读取失败 · {type(e).__name__}: {e!s:.100}"
        )
        return None
    ratio = _f(r.get("ratio"))
    return ratio if (ratio is not None and int(r.get("n") or 0) > 0 and ratio > 0) else None


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


REMNANT_ATR_K = 1.5
#: ATR20 的窗口(交易日)· 与 `analytics.volatility.atr_pct` 同口径
_ATR_BARS = 25


def remnant_guard_k(realize_window_td: int | None = None) -> float:
    """残仓保护位的 ATR 倍数(DEC-213 §1.3)· **恒为 `REMNANT_ATR_K`**(DEC-214 C-1 起不分档).

    `realize_window_td` 形参保留是为了调用面不动,**但它不再改变答案** ——
    留形参不留分支(与 `volatility.stop_floor_k` 同款处置)。
    """
    del realize_window_td  # DEC-214:按窗口分档已退役
    return REMNANT_ATR_K


def compute_guard_value(
    peak: float | None,
    *,
    atr_pct: float | None,
    k: float,
    cost: float | None = None,
) -> float | None:
    """残仓保护位候选 = **max(峰值 × (1 − k×ATR%), 成本)**· 纯函数 · 全缺 → None.

    - `atr_pct` = ATR20 占价百分比(如 3.2 表示 3.2%)· 读 `daily_quotes_qfq`(复权量尺)
    - `cost` = 本周期加权成本(`holdings.cost_price`)· **硬地板**(DEC-213 §1.3「保护位 ≥ 成本」)
    - ATR 取不到 ⇒ 只剩成本这一条(= 保本位)· 峰值也没有 ⇒ None(如实说算不出,不猜)

    ⚠️ 与旧版的差别是**语义**不是参数:旧版三元 max 里 MA20 是一条「趋势位」,
    它跟这只票的波动率无关,于是同一个 15% 在高波动票上是噪声、在低波动票上是天花板。
    """
    candidates: list[float] = []
    if peak is not None and peak > 0 and atr_pct is not None and atr_pct > 0:
        candidates.append(peak * (1.0 - k * float(atr_pct) / 100.0))
    if cost is not None and cost > 0:
        candidates.append(float(cost))
    if not candidates:
        return None
    return round(max(candidates), 4)


# ⚠️ DEC-173 收尾(2026-08-08)· confirm 文案单一生成口 · 重大变更需用户当场拍板
#
# 病灶(2026-08-08 真核 · OPEN-ITEMS §2.3 的「等周一自愈」是**错的**):
#   批2 只改了**首次武装**分支的 confirm,而既有 armed 行走的是 raise 分支 ——
#   `raise_armed_value` 明文「不写 confirm」⇒ #1316 / #1285 这两行**周一 19:05 也不会被重写**,
#   value 每上移一次,文案反而离落库值更远。所以修法不是等,是把 confirm 生成收成一个口,
#   两条分支都从这里取,物理上不可能再分叉。
#
# 结构:`<推导串> ‖ <今日复算>`
#   - 推导串 = 落库那一刻的公式与输入(**只在 value 真变化时重写** · 描述的就是行里那个值)
#   - 今日复算 = 每日替换的定长尾(不累加 · 说清今天算出多少、为什么没动)
_CONFIRM_SEP = " ‖ "
_PROV_MARK = "落库="  # 新格式推导串必含 · 用于识别修复前旧文案


def build_guard_provenance(
    *,
    peak: float | None,
    ma20: float | None,
    candidate: float | None,
    stored_value: float,
    capped_note: str = "",
    floor_note: str = "",
    atr_pct: float | None = None,
    k: float = REMNANT_ATR_K,
    cost: float | None = None,
    atr_note: str = "",
) -> str:
    """落库值的推导串 —— 首次武装与上移共用(保证文案永远算得出落库值).

    🔴 DEC-213 §1.3 / PLAN 4.8(2026-09-03)· 公式文本随实际计算同步换成
    **max(峰值 × (1 − k×ATR%), 成本)** —— 文案必须能算出落库值
    (#1316 教训:文案公式与落库对不上 = 骗了三天)。
    `MA20` 降为**对照栏**(不再进 max):它还印在这里是因为庭一直用它看趋势位,
    但它不再参与定价 —— 印一个不参与计算的数**必须写明它不参与**,否则又是一次 #1316。
    """
    trail = (
        round(peak * (1.0 - k * atr_pct / 100.0), 4)
        if peak is not None and atr_pct is not None
        else "无"
    )
    return (
        f"残仓保护位(DEC-213 §1.3)· 候选=max(峰值×(1−k×ATR%), 成本)="
        f"max({peak}×(1−{k}×{atr_pct if atr_pct is not None else '?'}%)={trail}, "
        f"成本 {cost if cost is not None else '无'})={candidate}{atr_note}"
        f"{capped_note}{floor_note} · 落库={stored_value}"
        f" · [对照 MA20={ma20} · **不参与计算**(DEC-213 §1.3 已替代)]"
    )


def _provenance_of(existing_confirm: str | None, *, armed_day: str) -> str:
    """现挂值的推导串:新格式原样留;修复前旧格式**如实作废**,不复述算不出该值的公式.

    诚实优先于好看 —— 旧文案的原始输入已不可考,复述一个对不上的公式比说「不可考」更坏
    (#1316 就是这么骗了三天:文案 518.92 / 落库 416.74)。
    """
    head = (existing_confirm or "").split(_CONFIRM_SEP)[0].strip()
    if _PROV_MARK in head:
        return head
    return (
        f"⚠️ 现挂值武装于 {armed_day} · 推导串为 DEC-173 修复前旧格式 · "
        "原文案公式与落库值对不上(已作废不复述)· 本值来历以 armed_at 起的台账为准"
    )


def build_guard_recheck_tail(
    *, today_iso: str, candidate: float | None, stored_value: float, raised: bool, capped_note: str
) -> str:
    """每日替换的复算尾(定长 · 不累加)."""
    if raised:
        return (
            f"今日复算 {today_iso}:候选={candidate}{capped_note} → 上移至 {stored_value}(只升不降)"
        )
    return (
        f"今日复算 {today_iso}:候选={candidate}{capped_note} ≤ 现挂 {stored_value} → 不上移"
        "(只升不降 · DB 层 WHERE value<new enforce)"
    )


def _guard_sql(sql: str, code: str) -> str:
    """恐慌腿的宽基 ETF 日线不在 `daily_quotes_qfq`(DEC-323)· 同列名 · 持有三天,不做复权."""
    return sql.replace("daily_quotes_qfq", "etf_daily_quotes") if is_etf_code(code) else sql


def _fetch_guard_inputs(
    conn: psycopg.Connection[Any], code: str, entry_date: str, ma_from: str = "1900-01-01"
) -> tuple[float | None, float | None]:
    # 铁律 26 对偶条款 · cursor 级 dict_row 收口(DEC-173)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _guard_sql(_GUARD_INPUT_SQL, code),
            {"code": code, "entry": entry_date, "ma_from": ma_from},
        )
        row = cur.fetchone()
    if row is None:
        return None, None
    return _f(row.get("peak_since_entry")), _f(row.get("ma20"))


def _fetch_atr_pct(conn: psycopg.Connection[Any], code: str) -> float | None:
    """ATR20%(**前复权**)· DEC-213 §1.3 / PLAN 4.8 · 算不出返 None(如实,不兜底成一个数).

    公式单一真相 = `analytics.volatility.atr_pct`(止损下限闸用的是同一个函数)——
    在这里另写一份「平均真实波幅」,下次改公式就会出现两把尺子。
    """
    from src.analytics.volatility import atr_pct

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_guard_sql(_GUARD_ATR_SQL, code), {"code": code, "n": _ATR_BARS})
        bars = [dict(r) for r in cur.fetchall()]
    if len(bars) < 2:
        return None
    return atr_pct(bars)


#: 🔴 除权两条腿的**读失败**计数(2026-09-03 · PLAN 9.9)· 进程内累计 · 18:20 日报读它
#  key = 'announcement'(dividend_events 腿)/ 'adj_factor'(因子腿)。
#  非空 ⇒ **那一段时间的除权重置检测不可信**,而 `_latest_ex_date` 返回的 None 里
#  混进了「没查成」—— 与「这只票本来就没除权」在返回值上完全一样。
_EX_DATE_LEG_FAILURES: dict[str, int] = {}


def _latest_ex_date(conn: psycopg.Connection[Any], code: str, today_iso: str) -> str | None:
    """最近已生效除权日(ISO)· 无则 None(2026-07-05 统一修改批 · 除权重置检测用)

    两条腿取**较晚**的那个(DEC-212 §1.6 · 2026-09-02):
    ① `dividend_events.ex_date`(公告腿 · 缺 96% 送转)
    ② `daily_quotes.adj_factor` 跳变日(因子腿 · 送转与现金分红一视同仁 · 见上方 SQL 注释)
    两条腿都只会**发现更多**除权日 ⇒ 取 max 不会漏掉任一条发现的,也不会因为一条
    还没就位(因子未回填 / 公告未入表)而丢掉重置。

    🔴 **2026-09-03(PLAN 9.9)· 「读失败」与「本来就没除权」必须可分辨**:
    两条腿原来都 `except: pass`,于是 `None` 同时表示「查了,这只票没除权」和
    「**根本没查成**」——而后者意味着**除权重置检测这一天失效了**,持仓的成本锚不会被重置,
    而账面上什么都看不出来。SELF_CHECKS「持仓无保护腿告警」那一行早写死这条纪律:
    **「没查成」与「查了没有」在卡面上必须不一样。**
    ⇒ 两条腿各自 `logger.warning` + 计数进 `_EX_DATE_LEG_FAILURES`,由 18:20 日报印出来。
    ⚠️ **不改返回契约**(仍返 `str | None`):调用方在读失败时继续按「无除权」走是**对的** ——
    除权重置是**保护性**动作,读不到就不重置比误重置安全;要的只是**别静默**。
    """
    compact = today_iso.replace("-", "")
    cands: list[str] = []
    try:
        # 铁律 26 对偶条款 · cursor 级 dict_row 收口(DEC-173)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_LATEST_EX_SQL, {"code": code, "today_compact": compact})
            row = cur.fetchone()
        ex = row.get("ex") if row is not None else None
        if ex:
            s = str(ex)
            cands.append(f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else s[:10])
    except Exception as e:  # noqa: BLE001 · 诚实跳过该腿(不阻塞主流程),但**不许静默**
        _EX_DATE_LEG_FAILURES["announcement"] = _EX_DATE_LEG_FAILURES.get("announcement", 0) + 1
        logger.warning(
            f"position_guard · 除权公告腿读失败 · code={code} · {type(e).__name__}: {e!s:.120} · "
            f"⚠️ 这一次不是「该票没除权」,是**没查成** ⇒ 若今日确有除权,成本锚不会被重置"
        )
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_LATEST_EX_BY_FACTOR_SQL, {"code": code, "today": today_iso})
            row = cur.fetchone()
        ex_f = row.get("ex") if row is not None else None
        if ex_f:
            cands.append(str(ex_f)[:10])
    except Exception as e:  # noqa: BLE001 · 诚实跳过该腿,但**不许静默**(同上)
        _EX_DATE_LEG_FAILURES["adj_factor"] = _EX_DATE_LEG_FAILURES.get("adj_factor", 0) + 1
        logger.warning(
            f"position_guard · 除权因子腿读失败 · code={code} · {type(e).__name__}: {e!s:.120} · "
            f"⚠️ 「没查成」不是「没除权」;两条腿都失败时 None 完全不可信"
        )
    return max(cands) if cands else None


# ⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/decisions/DEC-173-post-v4-week1-fixes.md
_RATCHET_FLOOR_SQL = """
SELECT max(value) AS floor FROM trigger_ledger
WHERE code = %(code)s AND armed_by = %(armer)s AND value IS NOT NULL
  AND status <> 'disarmed'
  AND armed_at >= %(since)s::date
"""

# ⚠️ DEC-173 §4.3 · 本周期起点(棘轮地板窗口)· 0115 新列 · 缺则回落 first_added_at
_CYCLE_OPEN_SQL = """
SELECT COALESCE(cycle_opened_at, first_added_at) AS opened
FROM holdings WHERE code = %(code)s AND account_id = %(acct)s AND closed_at IS NULL
"""


def _cycle_open_iso(conn: psycopg.Connection[Any], code: str, account_id: str) -> str | None:
    """本周期建仓日(ISO)· 棘轮地板窗口起点 —— **不是** first_added_at.

    ⚠️ 实测(2026-08-08):XXXXXX 用 `first_added_at`(06-22)算地板 = **N**,
    那是 07-09 清仓**前**那一轮 ~690→545 高价期留下的;本周期 07-28 才 @438 重建,
    地板比建仓价还高 19% ⇒ hard ratchet 下该仓**永远够不着、从此永久无保护腿**。
    改用本周期起点(07-28)后地板 = **443.52**(同周期真实峰值)—— 棘轮必须是「本轮的棘轮」。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_CYCLE_OPEN_SQL, {"code": code, "acct": account_id})
        row = cur.fetchone()
    if row is None or row.get("opened") is None:
        return None
    return str(row["opened"])[:10]


def _ratchet_floor(conn: psycopg.Connection[Any], code: str, since: str) -> float | None:
    """本轮窗口内该 code 的历史最高保护位(棘轮地板)· 无则 None.

    ⚠️ DEC-173 治「尺子会自己变短」:`raise_armed_value` 的「只升不降」只管**同一行**,
    而保护位 fire 之后被 eod_sweep 处置,次日 `_existing_guard` 返 None → 走**首次武装**
    分支 → cap 到 现价×0.99 → **保护位跟着价格一路下移**,棘轮被绕过。

    实测(XXXXXX 某股):#1286 N(08-03)→ #1303 N(08-05)→ #1307 N(08-06),
    三日单调下移 5.8%,且三个值恰好 = 当日现价×0.99(424.30×0.99=420.06 / 421.87×0.99=417.65)
    —— 而 confirm 文案白纸黑字写着「只升不降」。后果是 08-05 按 443.52 判「跌破该减仓」并已
    真减半,08-06 价格只跌 0.6%、门槛却退了 5.8%,同一条 kill 就变成「没跌破、一切正常」。
    **犯规线自己往后挪,昨天的犯规今天就不算了。**

    since = 本轮窗口起点(取 max(本周期建仓日, 持有期内除权日)· 除权重置合法,不受地板约束)。
    status<>'disarmed' 排除除权重置撤防的历史行(那是刻意的重置,不是被击穿)。

    🔴 **DEC-213 §1.3 / PLAN 4.8(2026-09-03 · 拍板 DEC-210 B-1)· 本函数从(略)降为「尺」**:
    2026-08-08 那一版拿它当 hard ratchet(低于地板 ⇒ 不再重挂),实测 XXXXXX / XXXXXX
    **立刻双双裸奔** —— 治「尺子会缩」造出了「根本没有尺子」。现在它只用来**判断有没有退让**:
    低于地板照常武装,并记一条 `retreat_log`(见 `run_position_guard`)。
    ⚠️ 返回值的语义没变(本周期历史最高保护位),变的是拿它干什么。
    """
    # 铁律 26 对偶条款:本模块被 db_session(dict_row)与 raw psycopg(tuple)双端消费 →
    # cursor 级 row_factory=dict_row 收口(任意连接行为一致 · 不靠调用方行工厂碰运气)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_RATCHET_FLOOR_SQL, {"code": code, "armer": _ARMED_BY, "since": since})
        row = cur.fetchone()
    return _f(row.get("floor")) if row is not None else None


_OTHER_ARMER_GUARD_SQL = """
SELECT DISTINCT code FROM trigger_ledger
WHERE code = ANY(%(codes)s)
  AND armed_by <> %(armer)s
  AND status = 'armed'
  AND arm_side = 'sell'
  AND trigger_type = 'below'
  AND value IS NOT NULL
  AND (expiry IS NULL OR expiry >= CURRENT_DATE)
"""


def _codes_with_other_armer_guard(conn: psycopg.Connection[Any], codes: list[str]) -> set[str]:
    """这些 code 里,已被**其它 armer** 的活下行保护腿覆盖的那些(口径见 `_OTHER_ARMER_GUARD_SQL`).

    读失败 ⇒ 返空集(= 一个都不排除 ⇒ 照旧全部上报)· **fail-loud 方向**:
    宁可多报一次「无保护」让人去看,也不要因为读不动就悄悄说「有保护」。
    """
    if not codes:
        return set()
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_OTHER_ARMER_GUARD_SQL, {"codes": list(codes), "armer": _ARMED_BY})
            return {str(r["code"]) for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001 · 读失败不排除任何票(保守侧 = 多报不少报)
        logger.warning(f"position_guard · 其它 armer 保护腿读失败 · {type(e).__name__}: {e}")
        return set()


def _existing_guard(conn: psycopg.Connection[Any], code: str) -> dict[str, Any] | None:
    """该 code 的 position_guard 行(armed 或 fired 未处置)· 无则 None."""
    # 铁律 26 对偶条款 · cursor 级 dict_row 收口(同 _ratchet_floor · DEC-173)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trigger_id, status, value, confirm, disposed_at, armed_at FROM trigger_ledger "
            "WHERE code = %s AND armed_by = %s AND trigger_type = 'below' "
            "AND (status = 'armed' OR (status = 'fired' AND disposed_at IS NULL)) "
            "ORDER BY trigger_id DESC LIMIT 1",
            (code, _ARMED_BY),
        )
        row = cur.fetchone()
    return dict(row) if row is not None else None


_UNDERWATER_NEED_STOP_NOTE = " · ⚠️ 水下仓且无庭的向下卖腿:成本地板已不套(修复项 7),本线仅作提醒 —— 请庭段 A 补 executable 止损"
_UNDERWATER_DIVERGENCE_NOTE = (
    " · ⚠️ 水下仓且无庭的向下卖腿:成本地板已不套(修复项 7),本线仅作提醒 —— 本仓人机分歧 open(DEC-236):"
    "庭的卖出 / 减仓预案写口拒收,本线是这仓唯一的机器提醒(用户自己的判断在 holding_thesis 的 🧑 段)"
)


def _need_stop_note(conn: psycopg.Connection[Any], code: str, account_id: str) -> str:
    """水下无庭向下卖腿时印哪一句:分歧 open ⇒ 实情句;否则「请庭补止损」· 读不到分歧态按原句(不猜)."""
    try:
        from src.db.holding_divergence import is_open, read_divergence

        if is_open(read_divergence(conn, code, account_id)):
            return _UNDERWATER_DIVERGENCE_NOTE
    except Exception as e:  # noqa: BLE001 · 文案降级不拖垮保护位
        logger.warning(
            f"position_guard · {code} 分歧态读取失败(印原句)· {type(e).__name__}: {e!s:.80}"
        )
    return _UNDERWATER_NEED_STOP_NOTE


def cap_below_live(
    live: float, *, underwater_no_court_stop: bool, atr_pct: float | None, k: float
) -> tuple[float, str]:
    """保护位候选 ≥ 现价时压到现价下方的那个值 · 返 (值, 口径说明) · 纯函数.

    🔴 2026-10-08用户拍板(盘中检查优化官 AskUserQuestion):**水下仓且无庭的向下卖腿**
    (如 XXXXXX)不再压到「前收 ×N」,改压到「前收 ×(1 − k×ATR%)」(k 与 trailing 同一个 `REMNANT_ATR_K`)。
    实证:×N ⇒ 任何 −1% 日必响 —— XXXXXX 10-08 09:55 又响一次、卡写「你可以先减」;XXXXXX 同类腿本周期响 20 次
    (它有庭卖腿,10-04 修复项 7 起水下不挂,这里不涉及)。其余情形(含非水下)照旧 ×0.99;ATR 取不到 ⇒ 退回 ×0.99。
    """
    if underwater_no_court_stop and atr_pct is not None and atr_pct > 0:
        ratio = max(0.0, 1.0 - k * atr_pct / 100.0)
        return round(live * ratio, 4), f"现价×(1−{k}×ATR {atr_pct}%)"
    return round(live * _NEW_ARM_CAP_RATIO, 4), f"现价×{_NEW_ARM_CAP_RATIO}"


def _has_court_down_leg(conn: psycopg.Connection[Any], code: str) -> bool:
    """该票此刻有没有**其它 armer** 的活下行保护腿 —— 与下游「无保护」判定复用同一谓词(两面同答一句话)."""
    return code in _codes_with_other_armer_guard(conn, [code])


@transactional(operation="position_guard_run")
def run_position_guard(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """主流程:系统管理账户 swing 持仓逐只武装/上移保护触发器 + 清仓撤防 · 返如实清单.

    ⚠️ A22-P1-8(2026-07-23 FIX-10 · 修订 DEC-158 C8-A「main 账户」窄 scope · DEC-167 登记):
    读侧改全系统管理账户(is_system_managed=true · main+intraday_catalyst · shadow_r4 天然排除)——
    与 morning 全账户拍板同口径 · 治(略)缺陷类。拍板 17 边界
    不变:core 不适用 / t1 不重复(sleeve 当前全 t1 → 行为今日等价 · 未来任何管理账户出现 swing
    仓自动纳入 guard)。
    """
    today_iso = today_cn().isoformat()
    from src.db.accounts import list_system_managed_account_ids

    _managed = set(list_system_managed_account_ids())
    holdings = [h for h in holdings_db.list_active() if str(h.get("account_id") or "") in _managed]
    armed: list[str] = []
    raised: list[str] = []
    capped: list[str] = []
    # 🔴 DEC-213 §1.3 / PLAN 4.8 · **退让留痕**(取代 DEC-173 §4.3 的 `ratchet_blocked`):
    #   击穿后照常重挂,但候选低于本周期历史最高保护位时如实记一条 —— 庭据此分辨
    #   「价格回来了」vs「门槛退下去了」。空列表 = 本轮没有任何退让(不是没查)。
    retreat_log: list[dict[str, Any]] = []
    # 本轮由**成本地板**托底的抬线/首武装(卡面通知 + 回执审计 · 拍板② 沿用)
    ladder_lifts: list[dict[str, Any]] = []
    skipped: dict[str, list[str]] = {
        "core": [],
        "t1": [],
        "no_horizon": [],
        "no_data": [],
        "fired_pending": [],
        "underwater_court_stop": [],  # 修复项 7:水下且候选在价上方 · 有庭向下卖腿兜底 ⇒ 不挂
    }
    # 修复项 7:水下且候选在价上方 · **没有**庭向下卖腿 ⇒ 仍挂一条(cap)并标「请庭补止损」
    underwater_need_stop: list[str] = []
    swing_codes: set[str] = set()

    for h in holdings:
        code = str(h.get("code") or "")
        horizon = h.get("holding_horizon") or "swing"
        if horizon == "core":
            skipped["core"].append(code)  # 拍板17 边界:core 动态估值退出 · 绝不因涨多提损
            continue
        if horizon == "t1":
            skipped["t1"].append(code)  # DEC-150 打板 ebb 监控已覆盖 · 不重复
            continue
        if horizon != "swing":
            skipped["no_horizon"].append(code)  # 诚实跳过(0076 后 active 行不应为 NULL)
            continue
        swing_codes.add(code)
        entry = (
            _cycle_open_iso(conn, code, str(h.get("account_id") or "main"))
            or str(h.get("first_added_at") or today_iso)[:10]
        )
        # ⚠️ 除权重置(2026-07-05 统一修改批 ·用户授权定案):不复权价链 + 永不下移 →
        # 除权日保护位永久高于市价(假 fire 循环 + 人工修复被机器覆盖)。持有期内除权 →
        # 窗口起点改除权日(峰值/MA20 只用除权后行情)+ 排除 high_price(除权前污染)+
        # 旧 guard 武装于除权前 → disarm 重置(按新窗口重新首武装 · 价内 cap 生效)
        ex_iso = _latest_ex_date(conn, code, today_iso)
        held_through_ex = ex_iso is not None and entry < ex_iso <= today_iso
        window_entry = ex_iso if held_through_ex and ex_iso is not None else entry
        ma_from = window_entry if held_through_ex else "1900-01-01"
        peak_close, ma20 = _fetch_guard_inputs(conn, code, window_entry, ma_from=ma_from)
        live = _f(h.get("current_price"))
        # 峰值 = max(窗口内收盘峰, 盘中同步 high_price[持有期内除过权则排除], 现价)
        high_src = None if held_through_ex else _f(h.get("high_price"))
        peak_candidates = [p for p in (peak_close, high_src, live) if p is not None]
        peak = max(peak_candidates) if peak_candidates else None
        # ⚠️ P-1 浮盈阶梯(2026-08-21)· 基准 = holdings.cost_price(WAC 加权成本)。
        # 持有期内除权 → cost 失锚(不复权价链下成本与现价不同基)⇒ 阶梯项本轮诚实跳过
        # (trailing/MA20 照常 · 与本函数除权重置逻辑同一取舍),留待庭裁/成本锚人工确认。
        cost = _f(h.get("cost_price"))
        # 🔴 DEC-213 §1.3 / PLAN 4.8 · 残仓 trailing:峰值 − k×ATR20,k 按**兑现窗口**缩放。
        #   窗口取 `holdings.realize_window_td`(0207 起兑现承诺挂持仓);缺 ⇒ 取宽的一档。
        #   ⚠️ 持有期内除权 ⇒ 成本失锚(不复权成本与复权价不同基)⇒ **成本地板本轮不参与**,
        #     与本函数既有的除权取舍同款(宁可少一条地板,不要一条错基准的地板)。
        atr = _fetch_atr_pct(conn, code)
        k = remnant_guard_k(h.get("realize_window_td"))
        cost_cmp = cost
        if held_through_ex and cost is not None:
            _ratio = _ex_cost_ratio(conn, code, entry, today_iso)
            cost_cmp = cost * _ratio if _ratio is not None else None
        underwater = cost_cmp is not None and live is not None and live < cost_cmp
        cost_floor = None if (held_through_ex or underwater) else cost
        if held_through_ex and cost is not None:
            logger.info(
                f"position_guard · {code} 持有期内除权(ex={ex_iso})· 成本锚失效 · "
                "成本地板本轮跳过(ATR trailing 照常)"
            )
        candidate = compute_guard_value(peak, atr_pct=atr, k=k, cost=cost_floor)
        cost_engaged = (
            candidate is not None and cost_floor is not None and abs(candidate - cost_floor) < 1e-9
        )
        atr_note = (
            f"[ATR20={atr}% × k={k}(兑现窗口 T={h.get('realize_window_td') or '未标'})]"
            if atr is not None
            else "[ATR20 取不到 ⇒ 只剩成本地板]"
        )
        if candidate is None:
            skipped["no_data"].append(code)
            logger.warning(
                f"position_guard · {code} 峰值/ATR/成本全缺 · 本轮跳过(诚实缺省 · 不猜一个数)"
            )
            continue
        existing = _existing_guard(conn, code)
        if existing is not None and existing["status"] == "fired":
            skipped["fired_pending"].append(code)  # fired 未处置 → 先走处置(B4)· 不重复武装
            continue
        underwater_no_court_stop = False
        if underwater and live is not None and candidate >= live:
            if _has_court_down_leg(conn, code):
                if existing is not None and existing["status"] == "armed":
                    tl_db.disarm(
                        conn,
                        trigger_id=int(existing["trigger_id"]),
                        reason=(
                            f"水下仓(现价 {live} < 成本 {cost})trailing 候选 {candidate} 仍在价上方 · "
                            "成本地板失效、不再 cap 重挂 · 向下由庭的卖出腿兜底(全链演练修复项 7 ·用户2026-10-04)"
                        ),
                    )
                skipped["underwater_court_stop"].append(code)
                logger.info(
                    f"position_guard · {code} 水下 · 候选 {candidate} ≥ 现价 {live} · 有庭向下卖腿 ⇒ 不挂保护位"
                )
                continue
            underwater_no_court_stop = True
            underwater_need_stop.append(code)
        need_stop_note = (
            _need_stop_note(conn, code, str(h.get("account_id") or "main"))
            if underwater_no_court_stop
            else ""
        )
        if (
            existing is not None
            and held_through_ex
            and ex_iso is not None
            and str(existing.get("armed_at"))[:10] < ex_iso
        ):
            tl_db.disarm(
                conn,
                trigger_id=int(existing["trigger_id"]),
                reason=(
                    f"除权重置 · ex_date={ex_iso} 晚于武装时点 · 旧保护位基于除权前不复权价 "
                    f"→ 按除权后窗口重新首武装(2026-07-05 统一修改批)"
                ),
            )
            logger.info(f"position_guard · {code} 除权重置(ex={ex_iso})· 旧 guard 撤防重武装")
            existing = None
        if existing is not None:
            # 既有 armed → 只升不降(DB 层 WHERE value < new enforce)
            # ⚠️ raise 路径同样受现价 cap(2026-07-05 大排查 P1):MA20 上行 + 价格回落时
            # 未 cap 的 candidate 会把保护位抬到现价上方 → 次日必假 fire →
            # dispose→重武装(cap)→再抬→再 fire 死循环;cap 后低于现值 = 只升不降自然 no-op,
            # 每次 fire 都须真实进一步下跌才发生(trailing 语义不变)
            raise_value = candidate
            raise_capped_note = ""
            if live is not None and raise_value >= live:
                raise_value, _cap_how = cap_below_live(
                    live, underwater_no_court_stop=underwater_no_court_stop, atr_pct=atr, k=k
                )
                capped.append(code)
                raise_capped_note = (
                    f" · 已 cap 到{_cap_how}(原候选 {candidate} ≥ 现价 {live})"
                ) + need_stop_note
                logger.info(
                    f"position_guard · {code} raise 候选 {candidate} ≥ 现价 {live} · "
                    f"cap 到 {raise_value}(no silent caps)"
                )
            tid = int(existing["trigger_id"])
            did_raise = tl_db.raise_armed_value(conn, trigger_id=tid, new_value=raise_value)
            # ⚠️ DEC-173 收尾:confirm **两条分支都重写**。上移了写新推导串;没上移则保留
            # 现挂值的推导串(旧格式如实作废)并换上今日复算尾 —— 治「文案说 518.92 · 落库 416.74」。
            # 不重写 = 该行的文案永远停在武装当天,而 value 天天在动。
            if did_raise:
                raised.append(code)
                if cost_engaged:
                    # DEC-213 §1.3 · 本次上移由**成本地板**托底(保护位 ≥ 成本)→ 收集
                    # (拍板② 沿用:保护线被机器动过,人必须当天知道动到了哪)
                    ladder_lifts.append(
                        {
                            "code": code,
                            "to_value": raise_value,
                            "ladder_floor": cost_floor,
                            "cost": cost,
                            "peak": peak,
                            "kind": "raise",
                        }
                    )
                head = build_guard_provenance(
                    peak=peak,
                    ma20=ma20,
                    candidate=candidate,
                    stored_value=raise_value,
                    capped_note=raise_capped_note,
                    floor_note=" · 上移(只升不降由 raise_armed_value 的 WHERE 天然保证)",
                    atr_pct=atr,
                    k=k,
                    cost=cost_floor,
                    atr_note=atr_note,
                )
                stored_now = raise_value
            else:
                head = _provenance_of(
                    existing.get("confirm"), armed_day=str(existing.get("armed_at"))[:10]
                )
                stored_now = _f(existing.get("value")) or raise_value
            tail = build_guard_recheck_tail(
                today_iso=today_iso,
                candidate=candidate,
                stored_value=stored_now,
                raised=did_raise,
                capped_note=raise_capped_note,
            )
            tl_db.set_armed_confirm(conn, trigger_id=tid, confirm=f"{head}{_CONFIRM_SEP}{tail}")
            continue
        # 首次武装:保护位已 ≥ 现价 → cap 到现价下方(避免武装即触发的陈旧告警)
        value = candidate
        capped_note = ""
        if live is not None and value >= live:
            value, _cap_how = cap_below_live(
                live, underwater_no_court_stop=underwater_no_court_stop, atr_pct=atr, k=k
            )
            capped.append(code)
            capped_note = (
                f" · 已 cap 到{_cap_how}(原候选 {candidate} ≥ 现价 {live})" + need_stop_note
            )
            logger.info(
                f"position_guard · {code} 保护位 {candidate} ≥ 现价 {live} · cap 到 {value}"
                "(no silent caps)"
            )
        cycle_open = _cycle_open_iso(conn, code, str(h.get("account_id") or "main"))
        floor_since = (
            max(x for x in (cycle_open, window_entry) if x) if cycle_open else window_entry
        )
        floor = _ratchet_floor(conn, code, floor_since)
        retreat_note = ""
        if floor is not None and value < floor:
            _entry = {
                "code": code,
                "value": value,
                "prev_floor": floor,
                "live": live,
                "atr_pct": atr,
                "k": k,
                "retreat_pct": round((1 - value / floor) * 100, 2),
                "floor_since": floor_since,
                "date": today_iso,
            }
            retreat_log.append(_entry)
            retreat_note = (
                f" · ⚠️退让:本周期历史最高保护位 {floor} → 本次 {value}"
                f"(下移 {_entry['retreat_pct']}% · 自 {floor_since})—— **不是棘轮上移**,"
                f"多半是 ATR 变宽;庭据此分辨「价格回来了」vs「门槛退下去了」(DEC-213 §1.3)"
            )
            logger.warning(
                f"position_guard · {code} **保护位退让**:{floor} → {value}"
                f"(−{_entry['retreat_pct']}% · ATR={atr}% k={k} · 现价 {live})· "
                "已照常武装并留痕 retreat_log(DEC-210 B-1 改判 hard ratchet:不再空窗)"
            )
        if cost_engaged:
            # DEC-213 §1.3 · 首武装即由**成本地板**托底(ATR trailing 还在成本下方)→ 收集通知
            ladder_lifts.append(
                {
                    "code": code,
                    "to_value": value,
                    "ladder_floor": cost_floor,
                    "cost": cost,
                    "peak": peak,
                    "kind": "arm",
                }
            )
        tl_db.arm_from_jsonb(
            conn,
            code=code,
            triggers=[
                {
                    "type": "below",
                    "value": value,
                    "confirm": build_guard_provenance(
                        peak=peak,
                        ma20=ma20,
                        candidate=candidate,
                        stored_value=value,
                        capped_note=capped_note,
                        floor_note=(
                            f" · 本周期历史最高保护位="
                            f"{floor if floor is not None else '无(本周期首建)'}"
                            f"(自 {floor_since})· 击穿后可重挂(DEC-210 B-1)"
                            f"{retreat_note}"
                        ),
                        atr_pct=atr,
                        k=k,
                        cost=cost_floor,
                        atr_note=atr_note,
                    ),
                    # 🔴 全盘复盘 12-03 B-8 ②(M021 · M147):名实对齐 —— 它是 `tier='advisory'` 的信息腿(从不进到价路由、从不代卖),
                    #    修前文案写「执行官没裁 ⇒ 机器照这条腿代卖」是假话;买入当晚挂在成本价、位置在结构止损之上,真去卖就是第一天的
                    #    噪声出场 ⇒ 改名「成本线读数」:只作读数(不进到价路由 · 不交裁 · 不代卖)
                    "action_on_fire": (
                        f"{COST_LINE_LABEL}:价跌破成本线(残仓保护位 · 保护位 ≥ 成本)· 只是读数 —— "
                        "不进到价路由、不交裁、不代卖;卖不卖看结构止损与灾难止损两条腿(stop.two_kinds)"
                    ),
                    "armed_by": _ARMED_BY,
                }
            ],
            default_armed_by=_ARMED_BY,
        )
        armed.append(code)

    # 清仓/转轨撤防:armed guard 的 code 不再是 main swing 活跃持仓 → disarm
    # ⚠️ 防御:holdings 读取异常返 [](swallow 范式)时禁止扫尾 —— 否则一次读失败 = 全量误撤防
    disarmed: list[str] = []
    if not holdings:
        logger.warning("position_guard · main 持仓为空/读取失败 · 跳过撤防扫尾(防误撤)")
        return {
            "date": today_iso,
            "swing_holdings": [],
            "armed": armed,
            "raised": raised,
            "capped": capped,
            "retreat_log": retreat_log,
            "ladder_lifts": ladder_lifts,
            "unprotected": [],
            "disarmed": [],
            "skipped": skipped,
            "underwater_need_stop": underwater_need_stop,
        }
    with conn.execute(
        "SELECT trigger_id, code FROM trigger_ledger WHERE armed_by = %s AND status = 'armed'",
        (_ARMED_BY,),
    ) as cur:
        guard_rows = [dict(cast(dict, r)) for r in cur.fetchall()]
    for g in guard_rows:
        if str(g["code"]) not in swing_codes:
            tl_db.disarm(
                conn,
                trigger_id=int(g["trigger_id"]),
                reason="position_guard 自动撤防:该 code 已非 main 账户 swing 活跃持仓(清仓/转轨)",
            )
            disarmed.append(str(g["code"]))

    # ⚠️ DEC-173 §4.3 连带必办项 · 全量「无保护腿」清单(不只本轮被拦的那几只):
    # hard ratchet 下「无保护」是常态分支 ⇒ 每轮如实点名,红线9 不静默。
    # 判据 = swing 活跃仓 ∧ 无 armed guard 行(含本轮被拦 + 历史遗留 + 数据缺跳过三类)。
    with conn.cursor(row_factory=dict_row) as gcur:
        gcur.execute(
            "SELECT DISTINCT code FROM trigger_ledger WHERE armed_by = %s AND status = 'armed'",
            (_ARMED_BY,),
        )
        armed_codes = {str(r["code"]) for r in gcur.fetchall()}
    # 🔴 DEC-213 §1.3 / PLAN 4.8 · `ratchet_blocked` 这一类**已随 hard ratchet 一起撤销** ——
    #   击穿不再产生「无保护」。剩下的两类都是**数据面**的:no_data(峰值/ATR/成本全缺)与
    #   no_armed_leg(fired 未处置 / 撤防后未重挂等)。判据与 `holdings_read._guard_breached_rows`
    #   口径合一:两边都问同一句「这只 swing 仓此刻有没有 armed 的 position_guard 腿」。
    # 🔴 DEC-213 §1.3 / PLAN 4.8 · **与 `holdings_read._guard_breached_rows` 口径合一**:
    #   那一面 2026-08-31 就加了「其它 armer 挂了活的下行保护腿 ⇒ 这个仓有保护」的排除面
    #   (庭以 kill_materialize / research_court 补位是合法处置),而**本面一直没加** ——
    #   于是同一只票:队列说「已被裁过、不报」,本 job 说「无保护、CRITICAL」,
    #   两边各说各话地并存(`pending_rulings.py:8` 那条纪律的同型第二例)。
    #   ⇒ 判据搬到这里复用同一条 SQL 形状,两面从此同答一句话。
    other_protected = _codes_with_other_armer_guard(conn, sorted(swing_codes - armed_codes))
    unprotected = [
        {
            "code": c,
            "reason": ("no_data" if c in skipped["no_data"] else "no_armed_leg"),
        }
        for c in sorted(swing_codes - armed_codes - other_protected)
    ]
    if unprotected:
        # 每日 ≤1 张(alert_key 按日去重)· 失败不冒泡(旁路范式)
        try:
            from src.feishu.alerts import alert_position_guard_unprotected

            alert_position_guard_unprotected(unprotected)
        except Exception as e:  # noqa: BLE001 · 告警失败不阻断主流程(回执与读侧仍如实)
            logger.warning(f"position_guard · 无保护腿告警推送失败 · {type(e).__name__}: {e}")

    if ladder_lifts:
        try:
            from src.feishu.alerts import alert_guard_ladder_raised

            alert_guard_ladder_raised(ladder_lifts)
        except Exception as e:  # noqa: BLE001 · 通知失败不阻断主流程(confirm 留痕仍在)
            logger.warning(f"position_guard · 阶梯通知推送失败 · {type(e).__name__}: {e}")

    return {
        "date": today_iso,
        "swing_holdings": sorted(swing_codes),
        "armed": armed,
        "raised": raised,
        "capped": capped,
        "retreat_log": retreat_log,
        "ladder_lifts": ladder_lifts,
        "unprotected": unprotected,
        "disarmed": disarmed,
        "skipped": skipped,
        "underwater_need_stop": underwater_need_stop,
    }


@scheduled_job(
    trigger="cron",
    operation="position_guard",
    trading_day_only=True,
    hour=19,
    minute=5,
    day_of_week="mon-fri",
)
# rule:holding.protection_rolls_daily
# rule:holding.cost_line_reading
def job_position_guard() -> dict[str, Any]:
    """每交易日 19:05 主仓 trailing 保护(18:45 EOD 回填后 · r1_early 已退役).

    顺序:先浮盈保护按收盘口径把结构止损往上抬(`profit_guard.run_profit_guard_eod` · B-8 ⑤ · 不挂 R1 腿),再算残仓保护位(成本线读数)。
    """
    _r1_res: dict[str, Any] | None = None
    try:
        from src.fetch.profit_guard import run_profit_guard_eod

        _r1_res = run_profit_guard_eod()
    except Exception as e:  # noqa: BLE001 · 浮盈保护失败不影响残仓保护位本身
        logger.warning(
            f"position_guard · 浮盈保护收盘抬结构止损失败 · {type(e).__name__}: {e!s:.160}"
        )
    result = run_position_guard()
    result["profit_guard"] = _r1_res
    logger.info(
        f"position_guard · swing={len(result['swing_holdings'])} armed={result['armed']} "
        f"raised={result['raised']} disarmed={result['disarmed']} "
        f"retreat_log={[r['code'] for r in result.get('retreat_log', [])]} "
        f"ladder_lifts={[x['code'] for x in result.get('ladder_lifts', [])]} "
        f"unprotected={[u['code'] for u in result.get('unprotected', [])]} "
        f"skipped_core={len(result['skipped']['core'])} skipped_t1={len(result['skipped']['t1'])}"
    )
    if result.get("unprotected"):
        # 🔴 DEC-213 §1.3 / PLAN 4.8 · hard ratchet 撤销后,「无保护」**不再是常态分支** ——
        #   击穿会照常重挂。所以现在这条 CRITICAL 的语义变了:它报的全是**数据面**的洞
        #   (峰值/ATR/成本全缺,或 fired 未处置),每一条都该被查,而不是「设计如此」。
        logger.critical(
            f"position_guard · ⚠️ **{len(result['unprotected'])} 只持仓当前无机器保护腿** "
            f"{[(u['code'], u['reason']) for u in result['unprotected']]} · "
            "击穿后已可重挂(DEC-210 B-1 改判)⇒ 仍无腿 = **数据面的洞**,不是设计如此 · "
            "当晚持仓法庭段1 逐只出终态"
        )
    # ⭐ DEC-278 ⑦(DEC-171 写方补齐)· 当日成交的尾盘买单 ⇒ 次日 09:26 竞价隔夜止损腿 · 失败不冒泡
    try:
        from src.fetch.overnight_guard import run_overnight_guard_eod

        result["overnight_guard"] = run_overnight_guard_eod()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"position_guard · 隔夜止损腿挂腿失败 · {type(e).__name__}: {e!s:.160}")
    # 🔴 派工单 C 组 C2.4(DEC-341 · 地图 M3 §9.3):庭剧本的结构止损(stop / stop_basis)同步到台账结构止损腿 · 只收紧 ·
    #    剧本比腿松 ⇒ 不动并在卡上点名(次一交易日 08:50 那一班对庭当晚新写的剧本再同步一次)· 失败不冒泡
    try:
        from src.core.time_utils import today_cn as _today
        from src.db.holding_stops import sync_structure_stops_from_scripts
        from src.db.pool import db_session as _dbs
        from src.db.trigger_ledger import _add_trading_days

        with _dbs() as conn:
            result["structure_stop_sync"] = sync_structure_stops_from_scripts(
                conn, service_date=_add_trading_days(_today(), 1, conn)
            )
            conn.commit()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"position_guard · 剧本结构止损同步失败 · {type(e).__name__}: {e!s:.160}")
    # 🔴 派工单 C 组 C5.4:次日预期表夜里定格(今天这一份三支按全天读数最后判一次 · 供包 E 记分)· 失败不冒泡
    try:
        from src.core.time_utils import now_cn as _now
        from src.db.expect_settlement import settle
        from src.db.pool import db_session as _dbs2

        _n = _now()
        with _dbs2() as conn:
            result["expect_settle_night"] = settle(conn, _n.date(), check_point="night", now=_n)
            conn.commit()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"position_guard · 次日预期表夜里定格失败 · {type(e).__name__}: {e!s:.160}")
    # 武装完顺手刷新 dashboard(r1_leader 同款旁路范式 · 失败不冒泡)
    from src.render.trigger_dashboard import render_trigger_dashboard

    render_trigger_dashboard()
    return result
