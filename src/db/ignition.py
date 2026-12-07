"""点火 = 时点 + 位置 · 追高闸 · 突破腿资格 —— 判据的**单一真相**(DEC-212 §1.4)

## 为什么是一个模块而不是散在五个文件里

同一批数(`pre5` / `pre20` / `距点火` / `点火位`)要同时喂五个读方:

| 读方 | 步 | 用它干什么 |
|---|---|---|
| `trigger_ledger._arm_one` | 3.5 / 3.9 | 落 `ignition_date` / `ignition_ref_price` · above 买腿资格 |
| `trade_plan_tools.record_trade_plan_impl` | 3.9 | above 腿同判据(卡面印原因) |
| `evidence_pack_render.build_shortlist` | 3.6 / 3.7 | 点火席短档目标 · F0 `chase` 列 |
| `record_decision._gate_chase_advisory` | 3.8 | 买入类 ∧ 🔴追高 ⇒ 系统买入建议必带反证(不写拒收)· 腿不降级(DEC-298 R-2) |
| `winrate_strata._stratum_values_for_row` | 3.14 | 三维常驻量尺(桶边界必须与闸同一份) |

**闸与尺子必须共用一条边界**,否则周会念的那把尺量的不是闸干的事
(本项目已实测过三次「同一个概念两套约定并存」:`position_discount` 量纲、`STRATUM_DIMS`
三份镜像、`suggested_position_pct` 差 100 倍)。故判据只此一份,五个读方全部转调。

## 两套价格口径(DEC-212 §1.6 · A 轮 W2-C 定 · 不许在本模块重新发明)

- **跨日比价**(pre5 / pre20 / MA20 / 量比 / DualThrust 区间)→ `daily_quotes_qfq` 的复权列;
  因子缺位行复权价如实 NULL,**禁 COALESCE 回原价**。
- **现价与点火位** → 原价 `close_raw`。`trigger_ledger.ignition_ref_price` 的列注释写死了
  「原价 `close_raw` 坐标」(0212),因为它要跟 `value` / `stop_price` / `fired_price`
  同坐标比 —— 那三个都是用户真下单的价。
  ⚠️ 因此「现价 vs 点火位」在**两日之间发生过除权**时会失真(原价被机械下调)。
  本模块的处置:两日都拿得到复权价时**改用复权对**算涨幅(同坐标),
  拿不到才退回原价对,并把用了哪一对如实带出(`price_vs_ignition_basis`)。

## 判据出处(上线时的定标依据 · 改参走判据五件 · DEC-259)

- 追高闸 → `docs/audits/PREREG-2026-09-02-D1-chase-gate.md`
- 突破腿资格 + 「放量突破日」两种候选定义 → `PREREG-2026-09-02-D2-breakout-qualification.md`
- 点火资格与 `dist_ignition_bucket` 边界 → `PREREG-2026-09-02-D5-ignition-eligibility.md`
- 数据依据 → `docs/audits/evidence/2026-09-02-open-audit/lane-L11.md` F-01 / F-02 / F-05

🔴 **本模块 = 追高 / 突破资格 / 点火资格的判据落点**(三份 PREREG 只作上线时的定标依据留档 · 预注册制度 DEC-226 已取消,
   「60 交易夜到期复核」随之不存在 —— 校准 = 周会念 `decision_winrate_strata` 的 pre5 / dist_ignition 桶趋势 · `buy_side` 面)。
   ⇒ **改本文件里任何一个阈值 = 改判据**:用户当场拍板 + 同一提交 `scripts/register_constant_change.py` 写变更日志、
   修前后读数并排(DEC-259 · 铁律 50);没有「验证窗内禁止调参」这道门。注释里的每个数字都标了它的实测出处,别当装饰删。

⚠️ DEC-212 钦定(2026-09-03 · 拍板 DEC-210 §1 E-4)· 重大变更需用户当场拍板(铁律 11)。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("rule_engine")

__all__ = [
    "CHASE_COOL",
    "CHASE_HOT",
    "CHASE_PRE5_HOT",
    "CHASE_PRE5_WARM",
    "CHASE_PRE20_HOT",
    "CHASE_PRE20_WARM",
    "CHASE_UNKNOWN",
    "CHASE_WARM",
    "DUALTHRUST_K",
    "DUALTHRUST_N",
    "EntryContext",
    "IgnitionRead",
    "breakout_qualification",
    "chase_level",
    "detect_ignition",
    "dist_ignition_bucket",
    "entry_context",
    "load_entry_contexts",
    "pre20_bucket",
    "pre5_bucket",
    "pre_return_pct",
]

# ── 判据常量(**改任何一个都是改判据** · 走 DEC + 用户拍板)──────────────

CHASE_PRE5_HOT = 13.0
#: 🔴 追高:买前 20 日涨幅 > 此 = 全市场首板 pre20 p90
CHASE_PRE20_HOT = 32.0
#: 🟡 已涨(不落选 · 只提示)= 全市场首板 p75
CHASE_PRE5_WARM = 6.0
CHASE_PRE20_WARM = 16.0

CHASE_HOT = "🔴追高"
CHASE_WARM = "🟡已涨"
CHASE_COOL = "⚪常态"
CHASE_UNKNOWN = "—未判"

#: 「放量突破日」现行定义:量 ≥ 此倍数 × 20 日均量 ∧ 涨 ≥ `BREAKOUT_RET_MIN_PCT`
BREAKOUT_VOL_RATIO_MIN = 2.0
BREAKOUT_RET_MIN_PCT = 5.0
#: 量比均量的窗口(不含当日)
BREAKOUT_VOL_MA_BARS = 20

#: DualThrust 上轨(**候选定义** · PREREG-D2 §8⑤ 参数写死 N=4 / K=0.7 · 审计 §6.7 用的那组)
DUALTHRUST_N = 4
DUALTHRUST_K = 0.7

#: 突破腿机械资格(PREREG-D2 · 三条**全**满足才 executable · 区间两端闭)
#: 2026-09-23 起 = 全市场首板 pre5 [p10, p90](主板 · 见 CHASE_* 上方注释 · 旧 [−5, +15] 为缺陷期系统腿标定)
BREAKOUT_PRE5_MIN_PCT = -9.0
BREAKOUT_PRE5_MAX_PCT = 13.0
BREAKOUT_DIST_MAX_TD = 10
MAIN_BOARD_LIMIT_PCT = 0.10
BREAKOUT_PRE5_MAX_PCT_THEME = 25.0
THEME_IGNITION_BASIS = "theme_ignition"
RELAY_LEADER_BREAKOUT_MIN_BOARDS = 3

#: 各板幅首板结构分位(`scripts/skill_recompute/b8_lm_pg_d2_structure.py` 2026-09-23 · 排 ST · 每季重跑只换数):
#:   10% 板 n=19,698:pre5 p10 −8.5 / p75 +6.2 / p90 +13.1 · pre20 p75 +15.6 / p90 +31.8
#:   20% 板 n=2,778 :pre5 p10 −8.8 / p75 +9.6 / p90 +18.9 · pre20 p75 +21.4 / p90 +41.6
#:   30% 板 n=285   :pre5 p10 −8.0 / p75 +13.2 / p90 +25.4 · pre20 p75 +22.6 / p90 +45.1(样本少 · 随季重算)
#: 语义:pre5_p10 = D2 下限 · pre5_p90 = D2 上限 = 🔴追高线 · p75 = 🟡已涨线;pre20 同。主板一组与上面常量同值(单一真相)。
BOARD_STRUCTURE: dict[int, dict[str, float]] = {
    10: {
        "pre5_p10": BREAKOUT_PRE5_MIN_PCT,
        "pre5_p75": CHASE_PRE5_WARM,
        "pre5_p90": CHASE_PRE5_HOT,
        "pre20_p75": CHASE_PRE20_WARM,
        "pre20_p90": CHASE_PRE20_HOT,
    },
    20: {
        "pre5_p10": -9.0,
        "pre5_p75": 10.0,
        "pre5_p90": 19.0,
        "pre20_p75": 21.0,
        "pre20_p90": 42.0,
    },
    30: {
        "pre5_p10": -8.0,
        "pre5_p75": 13.0,
        "pre5_p90": 25.0,
        "pre20_p75": 23.0,
        "pre20_p90": 45.0,
    },
}


def board_key(limit_pct: float | None) -> int:
    """板幅小数 → `BOARD_STRUCTURE` 的键(10 / 20 / 30)· None / inf / 非正 / ST 5% ⇒ 10(主板值 · 样本已排 ST)."""
    if limit_pct is None or limit_pct == float("inf") or limit_pct <= 0:
        return 10
    pct = round(limit_pct * 100)
    if pct in BOARD_STRUCTURE:
        return pct
    if pct <= 10:
        return 10
    return 20 if pct < 25 else 30


def board_thresholds(limit_pct: float | None) -> dict[str, float]:
    """该板幅的五个结构分位(D2 下限 / 已涨 / 追高 × pre5 · 已涨 / 追高 × pre20)."""
    return BOARD_STRUCTURE[board_key(limit_pct)]


def board_limit_pct_from_code(
    code: str, name: str = "", on: date_type | None = None
) -> float | None:
    """该票一个板幅(**小数** 0.05 / 0.10 / 0.20 / 0.30)· 纯函数 · 认不出 None.

    🔴 2026-10-12 起**委托 `src/core/board_rules.limit_pct`**(全系统板幅单一真相 · 按生效日期判 ST):原实现
    「简称含 ST 一律 5%」不分板块不分日期 —— 创业板 / 科创板 ST 本是 ±20%、主板 ST 自 2026-07-06 起 ±10%
    (沪深北新版交易规则 · 用户 2026-10-12 拍板按生效日期分段),旧口径会让 R3 断板判定 / 预裁 D2 / 入场评分错档。
    `evidence_pack_render.board_limit_pct` 仍委托本函数(那边返百分数)。新股窗口(NO_LIMIT)本函数不管(无上市日)。
    """
    from src.core.board_rules import NO_LIMIT
    from src.core.board_rules import limit_pct as _limit_pct

    c = str(code or "")
    if not c or len(c) != 6 or not c.isdigit():
        return None
    v = _limit_pct(c, name or None, on)
    return None if v is None or v == NO_LIMIT else v


#: 点火回看窗(交易日)· 与审计 E 段「距最近涨停(60 日窗)」同窗
IGNITION_LOOKBACK_TD = 60
#: MA20 / 量比 / DualThrust 各自还要往前吃几根 ⇒ 一次取够,别在调用方各取各的
BARS_NEEDED = IGNITION_LOOKBACK_TD + BREAKOUT_VOL_MA_BARS + DUALTHRUST_N + 2

#: 点火来源标签 · 同日多源时按本序取标签(附表按来源分 · PREREG-D5 §0)
IGNITION_SOURCES: tuple[str, ...] = (
    "first_board",  # 首板日(前一日不是板的那一根)
    "volume_breakout",  # 放量突破日(现行定义 = 量比)
    "catalyst_landed",  # 催化落地日(candidate_pool.last_catalyst_at)
    # 🔴 DEC-229 ②(2026-09-16 用户拍板):**研究锚位到价日** —— 方向图 `breakout_confirm_price`
    #    被穿越、`ignition_watch_materialize` 的 advisory 观察腿 fired 的那一天。
    #    治的病:XXXXXX 中国巨石(1,N 亿)8 个交易日 N 日均 N,永远触不到首板 / 放量突破
    #    (≥2× 20 日均量 ∧ ≥5%)/ 催化三种定义 ⇒ 「距点火 36td 出窗」,再强也只能是研究层资产;
    #    而它自己的研究锚位 46 被穿越那天(09-15)没算点火。只对方向图确认价这一格生效,
    #    锚位由研究席定,不由机器发明(DEC-133)。再次上穿 = 新事件(取最近一次)。
    "anchor_reached",
    "mainline_member_surge",
    "relay",
    "accel",
    # 🔴 **代理路**(总控 2026-09-03 裁):它不是真催化落地,是「方向图上记了一条新证据的那天」。
    #    W1-1(2026-09-11)起已不驱动 `ignition_date`(见下方 IGNITION_DRIVING_SOURCES),只留 `by_source` 并列与图例 δ ——
    #    去留问题(`#336`「退役与否交用户」)随之没有另一半:留作读数(DEC-301 A5 · 2026-10-22)。
    "direction_delta",  # 方向图新证据日(active_directions.provisional_deltas · 代理 · C 轮换载体)
)
IGNITION_DRIVING_SOURCES: tuple[str, ...] = (
    "relay",  # DEC-262 C4 · 首位 = 同日多源时标签取它(钟重置优先于「又一次首板 / 放量」)
    "accel",  # DEC-289 P5 · 持续加速确认(重置源 · 与 relay 同级 · 同日两者都中标签取 relay)
    "first_board",
    "volume_breakout",
    "anchor_reached",  # DEC-229 ②
    "mainline_member_surge",  # DEC-234 A3
)
IGNITION_RUN_GAP_TD = 10
FIRST_BOARD_ANCHOR_PRIORITY = True
#: 🔴 DEC-262 C4 · 中继点火五个初值(逻辑锚点 · 登记 constant_registry · 改参走变更日志)
RELAY_MIN_DAYS_SINCE_IGNITION = 5
RELAY_HOLD_BOARD_FRACTION = 0.5
RELAY_PULLBACK_MIN_DAYS = 3
RELAY_PULLBACK_VOL_MAX = 0.7
RELAY_BREAK_VOL_MIN = 1.5
RELAY_KEY = "relay"
#: DEC-289 P5 · 持续加速确认点火源(重置入场新鲜度钟)
ACCEL_KEY = "accel"
#: ① 「新高」看多少个交易日的收盘 ② 口径:当日收盘 ≥ 前 N 日收盘最大值(前复权)③ 初值来源:设计稿 §16-1 /
#:   PLAN W10「新高 / 涨停 ∧ 一致看多」· 20 日 = 与 ATR20 / MA20 同窗(逻辑)· 非回测 ④ 修正触发:周会 strata
#:   `ignition_source=accel` 单列读数与 relay 并排 ⑤ 变更日志 constant_registry
ACCEL_NEW_HIGH_TD = 20
#: 重置源(本轮锚只看最近一次重置及其后)
RESET_SOURCES: frozenset[str] = frozenset({"relay", "accel"})
OVERHEAD_CHIP_VETO_MAX_PCT = 15.0
#:    ② 突破日有效换手在本票近 60 日分位 > 此 ⇒ 像派发量不像换手拉升(两种上影线的区分)· 初值 p95
EFF_TURNOVER_VETO_PCTILE = 0.95
# 🪦 DEC-262 C5 ② `retest_entry` 腿的三参数(`RETEST_WINDOW_TD` (1, 3) · `RETEST_BAND_PCT` 1.0 · `RETEST_VOL_RATIO_MAX` 0.6)
#    随夜里买腿退场(DEC-338)0 处读 ⇒ DEC-342 死件确认删(12-03 · 普查第 4 项)
#: 🔴 `dualthrust` **不进** `IGNITION_SOURCES`(DEC-301 A5 · 2026-10-22 定论 · 原「Q3 裁 SUPPORTED 才加」随 DEC-226 无人可裁):
#:    DEC-257 / 262 起点火锚 = 「本轮首次点火 · 首板优先」;DualThrust 是日线突破进场系统(上轨 = 开盘 + K × N 日振幅),
#:    答的是「今天有没有突破」,不是「这一轮从哪天点的火」—— 两件事不能互换。`by_source['dualthrust']` 照旧落库作读数,不驱动 `ignition_date`。
DUALTHRUST_KEY = "dualthrust"


def _f(v: Any) -> float | None:
    """数值 → float · None / 非数值 / bool → None(不猜、不补零)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


# ── 纯函数:序列读数(bars 一律 **DESC**,index 0 = 最新一根)────────────────


def scaled_pct(main_board_value: float, limit_pct: float | None) -> float:
    """把「主板 10% 板」标定的百分比阈值按板幅等比折算 · 认不出板 / 新股无限制 / 非正 ⇒ 原值.

    2026-09-23 起**只剩 `theme_ignition` 腿的 2.5 板上限**在用它(板数逻辑 · 等比是对的);D2 / 追高 / 已涨线改查
    `BOARD_STRUCTURE`(各板幅自己的分位 · 用户拍板 A),不再经本函数。
    """
    if limit_pct is None or limit_pct == float("inf") or limit_pct <= 0:
        return main_board_value
    return main_board_value * (limit_pct / MAIN_BOARD_LIMIT_PCT)


def pre_return_pct(bars: list[dict[str, Any]], n: int) -> float | None:
    """最新一根相对 n 个交易日前的涨幅(百分点)· 用**前复权**收盘.

    任一端缺复权价 ⇒ 如实 None(A 轮口径:因子缺位行复权价为 NULL,禁回落原价 ——
    回落会把一次除权读成一次暴跌,而 pre5 / pre20 正是追高闸的主判据)。
    """
    if n <= 0 or len(bars) <= n:
        return None
    c0, cn = _f(bars[0].get("close")), _f(bars[n].get("close"))
    if c0 is None or cn is None or cn <= 0:
        return None
    return (c0 / cn - 1.0) * 100.0


def _ret_pct_at(bars: list[dict[str, Any]], i: int) -> float | None:
    """第 i 根相对前一交易日的涨幅(百分点)· 前复权."""
    if i + 1 >= len(bars):
        return None
    c0, c1 = _f(bars[i].get("close")), _f(bars[i + 1].get("close"))
    if c0 is None or c1 is None or c1 <= 0:
        return None
    return (c0 / c1 - 1.0) * 100.0


def _ma_close(bars: list[dict[str, Any]], i: int, n: int) -> float | None:
    """含第 i 根在内、往前 n 根的收盘均值(前复权)· 任一根缺 ⇒ None(不按残缺根数算均值)."""
    if i + n > len(bars):
        return None
    vals = [_f(b.get("close")) for b in bars[i : i + n]]
    if any(v is None for v in vals):
        return None
    return sum(v for v in vals if v is not None) / n


def _mean_volume(bars: list[dict[str, Any]], i: int, n: int) -> float | None:
    """第 i 根**之前** n 根的均量(不含当日 —— 含当日会把放量本身摊进分母)."""
    if i + 1 + n > len(bars):
        return None
    vals = [_f(b.get("volume")) for b in bars[i + 1 : i + 1 + n]]
    if any(v is None or v <= 0 for v in vals):
        return None
    return sum(v for v in vals if v is not None) / n


def _is_first_board(bars: list[dict[str, Any]], i: int, limit_detect_pct: float | None) -> bool:
    """第 i 根是不是**首板**:当日封住 ∧ 前一日没封住.

    首板认第一根:连板第 2 天的点火时点仍是第 1 天(进场资格问「距第一次点火几天」)。
    `limit_detect_pct` 来自 `core.board_rules.limit_detect_pct`(9.85 / 19.85 / 29.85 /
    `inf`=新股无限制)· None = 认不出板 ⇒ 本定义不判(不拿主板阈值套一只不知板别的票)。
    """
    if limit_detect_pct is None:
        return False
    r0 = _ret_pct_at(bars, i)
    if r0 is None or r0 < limit_detect_pct:
        return False
    r1 = _ret_pct_at(bars, i + 1)
    # 前一日读不出(窗口边缘)⇒ 保守认它**是**首板:漏标一个点火日会让资格闸变宽,
    # 多标一个只是让 chase 列多一行提示 —— 两个方向的代价不对称。
    return r1 is None or r1 < limit_detect_pct


def _is_accel_day(bars: list[dict[str, Any]], i: int, limit_detect_pct: float | None) -> bool:
    """DEC-289 P5 · 第 i 根是不是「加速日」:收盘 ≥ 前 `ACCEL_NEW_HIGH_TD` 日收盘最大值 ∨ 当日封住涨停(纯函数).

    形态只是一半 —— 另一半(一致看多 lock / absorb ∧ 无失效信号)由 `stock_consensus_daily` 给日期,调用方合取。
    前面不够 `ACCEL_NEW_HIGH_TD` 根 ⇒ 不判新高(只认涨停)。
    """
    c = _f(bars[i].get("close")) if 0 <= i < len(bars) else None
    if c is None:
        return False
    if limit_detect_pct is not None:
        r0 = _ret_pct_at(bars, i)
        if r0 is not None and r0 >= limit_detect_pct:
            return True
    prev = [_f(b.get("close")) for b in bars[i + 1 : i + 1 + ACCEL_NEW_HIGH_TD]]
    prev_ok = [x for x in prev if x is not None]
    return len(prev_ok) >= ACCEL_NEW_HIGH_TD and c >= max(prev_ok)


def _is_vol_breakout(bars: list[dict[str, Any]], i: int) -> bool:
    """放量突破日(**现行定义**):量 ≥ 2×20 日均量 ∧ 涨 ≥ 5%(两条都要,缺一不算)."""
    r = _ret_pct_at(bars, i)
    if r is None or r < BREAKOUT_RET_MIN_PCT:
        return False
    v = _f(bars[i].get("volume"))
    mv = _mean_volume(bars, i, BREAKOUT_VOL_MA_BARS)
    if v is None or mv is None or mv <= 0:
        return False
    return v / mv >= BREAKOUT_VOL_RATIO_MIN


def _is_dualthrust_break(bars: list[dict[str, Any]], i: int) -> bool:
    """DualThrust 上轨 + MA20(**候选定义** · PREREG-D2 Q3 · N=4 K=0.7).

    `Range = max(HH−LC, HC−LL)`(前 N 根)· `上轨 = open(当日) + K×Range` ·
    命中 = 收盘 > 上轨 ∧ 收盘 > MA20。审计 §6.7 粗测:MA20 过滤后次日 +0.70~0.76%
    / win 52~53%、第 5 日 +1.33~1.37%(基准 +0.60%)—— **小正边际,不是定论**,
    故只并列记录不驱动列值。
    """
    n = DUALTHRUST_N
    if i + 1 + n > len(bars):
        return False
    prev = bars[i + 1 : i + 1 + n]
    highs = [_f(b.get("high")) for b in prev]
    lows = [_f(b.get("low")) for b in prev]
    closes = [_f(b.get("close")) for b in prev]
    if any(x is None for x in (*highs, *lows, *closes)):
        return False
    hh, ll = max(x for x in highs if x is not None), min(x for x in lows if x is not None)
    hc, lc = max(x for x in closes if x is not None), min(x for x in closes if x is not None)
    rng = max(hh - lc, hc - ll)
    if rng <= 0:
        return False
    o, c = _f(bars[i].get("open")), _f(bars[i].get("close"))
    ma20 = _ma_close(bars, i, 20)
    if o is None or c is None or ma20 is None:
        return False
    return c > o + DUALTHRUST_K * rng and c > ma20


def _relay_hit(
    bars: list[dict[str, Any]], i: int, anchor_i: int, limit_pct: float | None
) -> tuple[bool, dict[str, Any]]:
    """DEC-262 C4 · 第 i 根是不是**中继点火日**(相对本轮锚 `anchor_i` · bars DESC · 纯函数).

    五条**全**满足(任一判不出 ⇒ False · 不猜):
      ① 距锚 ≥ RELAY_MIN_DAYS_SINCE_IGNITION 个交易日;
      ② 锚日起到今天**每一根**收盘 ≥ 锚日收盘 ×(1 − RELAY_HOLD_BOARD_FRACTION × 板幅)(未收破点火位 · 板幅缺 ⇒ 判不出);
      ③ 拉升段峰(锚日~昨日收盘最高那根)之后到昨日 ≥ RELAY_PULLBACK_MIN_DAYS 根,且这段均量 ≤ RELAY_PULLBACK_VOL_MAX × 拉升段均量,
         且昨日收盘 < 峰收盘(真回落不是横盘);
      ④ 今日收盘 > 锚日~昨日最高收盘(收盘新高)**或**(今日最高 > 区间最高价 ∧ 收在当日振幅上半);
      ⑤ 今日量 ≥ 回落段均量 × RELAY_BREAK_VOL_MIN(有效换手 = 量 ÷ 同一个有效流通 ⇒ 量比等价)。
    返 (命中, 读数) —— 读数落 `IgnitionRead.relay_detail` 只印不判。
    """
    out: dict[str, Any] = {}
    if limit_pct is None or limit_pct == float("inf") or limit_pct <= 0:
        return False, {"why": "板幅缺 · 中继不判"}
    if anchor_i <= i:
        return False, out
    days = anchor_i - i
    out["days_since_anchor"] = days
    if days < RELAY_MIN_DAYS_SINCE_IGNITION:
        return False, out
    ref = _f(bars[anchor_i].get("close"))
    c0 = _f(bars[i].get("close"))
    if ref is None or ref <= 0 or c0 is None:
        return False, out
    floor = ref * (1.0 - RELAY_HOLD_BOARD_FRACTION * limit_pct)
    seg = bars[i + 1 : anchor_i + 1]  # 昨日 … 锚日(DESC)
    closes_raw = [_f(b.get("close")) for b in seg]
    if any(c is None for c in closes_raw):
        return False, out
    closes: list[float] = [float(c) for c in closes_raw if c is not None]
    if c0 < floor or any(c < floor for c in closes):
        out["broke_floor"] = True
        return False, out
    # 峰 = 锚日~昨日收盘最高(并列取最近那根)
    peak_off = min(range(len(closes)), key=lambda k: (-closes[k], k))
    peak_i = i + 1 + peak_off
    pull = bars[i + 1 : peak_i]  # 昨日 … 峰后一日(不含峰)
    runup = bars[peak_i : anchor_i + 1]  # 峰 … 锚日(含两端)
    out["pullback_days"] = len(pull)
    if len(pull) < RELAY_PULLBACK_MIN_DAYS:
        return False, out
    pv_raw = [_f(b.get("volume")) for b in pull]
    rv_raw = [_f(b.get("volume")) for b in runup]
    if any(v is None or v <= 0 for v in pv_raw) or any(v is None or v <= 0 for v in rv_raw):
        return False, out
    pv: list[float] = [float(v) for v in pv_raw if v is not None]
    rv: list[float] = [float(v) for v in rv_raw if v is not None]
    pull_mean = sum(pv) / len(pv)
    run_mean = sum(rv) / len(rv)
    out["pullback_vol_ratio"] = round(pull_mean / run_mean, 3) if run_mean else None
    c_yday, c_peak = closes[0], closes[peak_off]
    if pull_mean > RELAY_PULLBACK_VOL_MAX * run_mean or not (c_yday < c_peak):
        return False, out
    hi_close = max(closes)
    highs = [_f(b.get("high")) for b in seg]
    hi_high = max((h for h in highs if h is not None), default=None)
    h0, l0 = _f(bars[i].get("high")), _f(bars[i].get("low"))
    new_close_high = c0 > hi_close
    new_intraday_high = (
        h0 is not None
        and l0 is not None
        and hi_high is not None
        and h0 > hi_high
        and c0 >= (h0 + l0) / 2.0
    )
    out["new_high"] = (
        "close" if new_close_high else ("intraday_upper_half" if new_intraday_high else None)
    )
    if not (new_close_high or new_intraday_high):
        return False, out
    v0 = _f(bars[i].get("volume"))
    if v0 is None or v0 <= 0:
        return False, out
    out["break_vol_ratio"] = round(v0 / pull_mean, 3)
    if v0 < RELAY_BREAK_VOL_MIN * pull_mean:
        return False, out
    return True, out


def _pick_anchor(hits: dict[int, list[str]], run_js: list[int]) -> int:
    """DEC-262 C3 / C4 · 从本轮命中里选锚(下标大 = 旧):relay / accel 重置(DEC-289 P5)⇒ 只看最近一次重置及其后;再首板优先;再最早."""
    relay_js = [j for j in run_js if RESET_SOURCES & set(hits[j])]
    pool = [j for j in run_js if j <= min(relay_js)] if relay_js else list(run_js)
    if FIRST_BOARD_ANCHOR_PRIORITY:
        fb = [j for j in pool if "first_board" in hits[j]]
        if fb:
            return max(fb)
    return max(pool)


@dataclass(frozen=True)
class IgnitionRead:
    """一次点火判读 · `ignition_date` / `ignition_ref_price` 两列的产出物."""

    ignition_date: date_type | None
    #: 点火日收盘 **原价**(`close_raw`)· 落 `trigger_ledger.ignition_ref_price`(0212 列契约)
    ref_price_raw: float | None
    #: 点火日收盘 **前复权**(除权时用它跟今天的复权价同坐标比 · 不落库,只供本模块算涨幅)
    ref_close_qfq: float | None
    #: 距今几个交易日(0 = 今天点的火)· 无点火 ⇒ None
    dist_td: int | None
    #: 驱动 `ignition_date` 的那个来源(IGNITION_SOURCES 之一)· 无点火 ⇒ None
    source: str | None
    #: 每个来源各自的日期(含候选定义 `dualthrust`)· 附表按来源分 + PREREG-D2 Q3 比较用
    #:    ⚠️ 语义 = 各来源**最近一次**(卡面图例用);驱动 `ignition_date` 的是本轮首次(DEC-257 #779)
    by_source: dict[str, date_type | None] = field(default_factory=dict)
    #: 最近一次驱动源点火(DEC-257 #779 之前的 `ignition_date` 口径 · 只印不驱动)
    latest_date: date_type | None = None
    latest_dist_td: int | None = None
    #: 本轮点火次数(相邻间隔 ≤ `IGNITION_RUN_GAP_TD` 连成一轮 · 1 = 只点过一次)
    run_n: int | None = None
    #: DEC-262 C4 · 最近一次中继判定的五条读数(命中才有 · 只印不判)
    relay_detail: dict[str, Any] | None = None


def _snap_to_bar(bars: list[dict[str, Any]], on: date_type | None) -> int | None:
    """外部日期 → 该日(含)之前最近一根 K 的下标 · 窗口内找不到返 None.

    催化日可能落在非交易日;吸附到 K 上之后「距点火几个**交易日**」才算得出来。
    """
    if on is None:
        return None
    for i, b in enumerate(bars):
        d = b.get("trade_date")
        if isinstance(d, date_type) and d <= on:
            return i
    return None


def _as_dates(v: Any) -> list[date_type]:
    """单个日期 / 日期序列 / None → 日期列表(来源 SQL 自 DEC-257 起返窗内全部日期;旧调用方仍可只传一个)."""
    if v is None:
        return []
    if isinstance(v, date_type):
        return [v]
    return [x for x in v if isinstance(x, date_type)]


def detect_ignition(
    bars: list[dict[str, Any]],
    *,
    limit_detect_pct: float | None,
    lookback_td: int = IGNITION_LOOKBACK_TD,
    catalyst_landed: Any = None,
    direction_delta: Any = None,
    anchor_reached: Any = None,
    mainline_surge: Any = None,
    accel: Any = None,
    limit_pct: float | None = None,
) -> IgnitionRead:
    """五条驱动来源合判 · **本轮首次点火**(DEC-257 #779)· **首板优先作锚**(DEC-262 C3)· **中继 relay 重置钟**(DEC-262 C4)· δ / 催化只并列落 `by_source`.

    - `bars`:DESC(index 0 = as_of 当日或之前最近一根)· 列名同 `daily_quotes_qfq`
    - 催化 / δ / 锚位到价 / 簇内强候选四个外部来源:可传单个日期或日期序列(DEC-257 起 SQL 返窗内全部日期)
    - **本轮**:把窗内全部驱动源点火日按新→旧排开,从最近一次往回走,相邻两次间隔 ≤ `IGNITION_RUN_GAP_TD`
      就算同一轮;`ignition_date` / `dist_td` / 点火位 = 这一轮的**第一次**。最近一次落 `latest_*` 只印不驱动。
      为什么:距点火天数与离点火位(必答读数 · DEC-298)问的是**这一段行情从哪里起的**,不是「最近有没有异动」——
      取最近一次时,一只一路放量上攻的票每隔几天就被量成「刚点火」(09-27 夜 top-12 里 4 只已涨 14.6%~30%)。
    - 分桶证据(不变):审计 E 段 0~3 日负、4~10 日 +5.3 / win 75%、21~60 日 −16;DEC-257 复测研究选票同向。
    - 全窗无点火 ⇒ 如实 None(**不是 0**)· 审计里「60 日内从没点过火」是最好的一桶
      (t20 +10.0 / win 65%),把它折成「距点火 = 很大」会读成最差的一桶。
    """
    by_source: dict[str, date_type | None] = dict.fromkeys((*IGNITION_SOURCES, DUALTHRUST_KEY))
    idx_by_source: dict[str, int | None] = dict.fromkeys((*IGNITION_SOURCES, DUALTHRUST_KEY))
    #: 驱动源命中:K 下标 → 当日命中的驱动源(标签按 `IGNITION_DRIVING_SOURCES` 序取)
    hits: dict[int, list[str]] = {}
    scan_n = min(lookback_td, len(bars))
    for i in range(scan_n):
        d = bars[i].get("trade_date")
        if not isinstance(d, date_type):
            continue
        if _is_first_board(bars, i, limit_detect_pct):
            if by_source["first_board"] is None:
                by_source["first_board"], idx_by_source["first_board"] = d, i
            hits.setdefault(i, []).append("first_board")
        if _is_vol_breakout(bars, i):
            if by_source["volume_breakout"] is None:
                by_source["volume_breakout"], idx_by_source["volume_breakout"] = d, i
            hits.setdefault(i, []).append("volume_breakout")
        if by_source[DUALTHRUST_KEY] is None and _is_dualthrust_break(bars, i):
            by_source[DUALTHRUST_KEY], idx_by_source[DUALTHRUST_KEY] = d, i
    for key, on in (
        ("catalyst_landed", catalyst_landed),
        ("direction_delta", direction_delta),
        ("anchor_reached", anchor_reached),  # DEC-229 ②
        ("mainline_member_surge", mainline_surge),  # DEC-234 A3
        (ACCEL_KEY, accel),  # DEC-289 P5 · 一致看多日期;下面再合取「加速形态」
    ):
        for one in _as_dates(on):
            si = _snap_to_bar(bars[:scan_n], one)
            if si is None:
                continue
            sd = bars[si].get("trade_date")
            if not isinstance(sd, date_type):
                continue
            if key == ACCEL_KEY and (sd != one or not _is_accel_day(bars, si, limit_detect_pct)):
                continue  # 一致看多那天必须同时是新高 / 涨停(只吸附到同一天 · 不往前挪)
            prev_i = idx_by_source[key]
            if prev_i is None or si < prev_i:
                by_source[key], idx_by_source[key] = sd, si
            # 🔴 W1-1 / #753:δ 与催化只落 `by_source`,不进本轮(不夺 `ignition_date`)
            if key in IGNITION_DRIVING_SOURCES and key not in hits.get(si, []):
                hits.setdefault(si, []).append(key)
    # 🔴 DEC-262 C4 · 二遍扫(旧 → 新):按「当时的本轮锚」逐日判中继;命中即进 hits 并把锚重置到当天(它也延长本轮)
    relay_detail: dict[str, Any] = {}
    if hits and limit_pct is not None:
        cur_anchor: int | None = None
        last_hit: int | None = None
        run_js: list[int] = []
        for i in range(scan_n - 1, -1, -1):
            # 🔴 中继先判,**当天另有命中也判**(2026-10-07 `#822` 核出):缩量回踩后的放量新高日常常同时是
            #    首板(再封板)或放量突破 —— 原写法只在「非命中日」判中继,那种日子落进首板 / 放量,
            #    选锚又按首板优先取本轮最早首板 ⇒ 钟恰在最典型的中继形态上不重置,`IGNITION_DRIVING_SOURCES`
            #    「relay 首位 = 同日多源时标签取它」成了死句。回放 09-30(08-20 起有过涨停的 1,017 只):
            #    原写法判出 relay 29 只,命中日也判再多 9 只(其中 XXXXXX T12 → T5 由出窗变入窗)。
            in_run = (
                cur_anchor is not None
                and last_hit is not None
                and (last_hit - i) <= IGNITION_RUN_GAP_TD
            )
            if in_run and cur_anchor is not None:
                hit, det = _relay_hit(bars, i, cur_anchor, limit_pct)
                if hit:
                    hits.setdefault(i, []).append(RELAY_KEY)
                    d_ = bars[i].get("trade_date")
                    relay_detail = det
                    if isinstance(d_, date_type):
                        by_source[RELAY_KEY], idx_by_source[RELAY_KEY] = (
                            d_,
                            i,
                        )  # 最近一次(新 → 覆盖旧)
            if i in hits:
                if last_hit is None or (last_hit - i) > IGNITION_RUN_GAP_TD:
                    run_js = [i]
                else:
                    run_js.append(i)
                last_hit = i
                cur_anchor = _pick_anchor(
                    hits, run_js
                )  # 当天判出 relay ⇒ 锚 = 当天(relay 重置优先)
    if not hits:
        return IgnitionRead(None, None, None, None, None, by_source)
    order = sorted(hits)  # 下标小 = 新
    latest_i = order[0]
    run_js_final = [latest_i]
    for j in order[1:]:
        if j - run_js_final[-1] > IGNITION_RUN_GAP_TD:
            break
        run_js_final.append(j)
    run_n = len(run_js_final)
    # 🔴 DEC-262 C3 / C4 选锚:relay 重置 > 首板优先 > 最早(DEC-257 本轮语义不变 · 只改「轮内选哪一根」)
    first_i = _pick_anchor(hits, run_js_final)
    src = next(k for k in IGNITION_DRIVING_SOURCES if k in hits[first_i])
    b = bars[first_i]
    fd = b.get("trade_date")
    lb = bars[latest_i].get("trade_date")
    # 🔴 `ck_trigger_ledger_ignition_ref_price` 是 `IS NULL OR > 0`(0212)——
    #    一行脏数据(close_raw = 0 / 负)会让整条武装事务当场 IntegrityError 回滚,
    #    而武装链的正确失败语义是**降级不崩**(DEC-161 B2)。⇒ 非正值在这里就折成 NULL:
    #    「点火位不可用」是如实缺,不是让整条腿挂不上。
    _ref_raw = _f(b.get("close_raw"))
    _ref_qfq = _f(b.get("close"))
    return IgnitionRead(
        ignition_date=fd if isinstance(fd, date_type) else None,
        ref_price_raw=_ref_raw if (_ref_raw is not None and _ref_raw > 0) else None,
        ref_close_qfq=_ref_qfq if (_ref_qfq is not None and _ref_qfq > 0) else None,
        dist_td=first_i,
        source=src,
        by_source=by_source,
        latest_date=lb if isinstance(lb, date_type) else None,
        latest_dist_td=latest_i,
        run_n=run_n,
        relay_detail=relay_detail or None,
    )


# ── 纯函数:追高闸(3.7 / 3.8 · PREREG-D1)──────────────────────────────


def chase_level(
    *,
    pre5_pct: float | None,
    pre20_pct: float | None,
    price_vs_ignition_pct: float | None,
    limit_pct: float | None,
) -> tuple[str, list[str]]:
    """F0 `chase` 列的三色判读 · 返 (色, 逐条命中理由).

    判据(PREREG-D1 §1 · 事前写死 · 严格不等号):
      🔴追高 = `pre5 > +13` ∨ `pre20 > +32` ∨ `现价 > 点火日收盘 ×(1+板幅)`
      🟡已涨 = `pre5 ∈ (+6, +13]` ∨ `pre20 ∈ (+16, +32]`
      (2026-09-23 起 = 全市场首板结构 p90 / p75 · 常量注释有分布全表;数字随季度重跑走,判据形状不变)
      (以上为**主板 10% 板**的值;20% / 30% 板各用自己首板样本的分位 `BOARD_STRUCTURE`(20 板 +19 / +42 · 30 板 +25 / +45)
       —— 2026-09-23 用户拍板 A 取代 DEC-234 C1 等比折算)

    🔴 **只印不落选**(DEC-210 E-4 原话)· 本函数只产标签与理由,**不产任何否决**;
    调用方把它当过滤器用 = 违拍板(追高 = 必答读数 · 腿型跟一致看多形态 · DEC-298 / DEC-300 B-1,不是从名单里删掉)。

    - `limit_pct`:板幅小数(0.10/0.20/0.30 · `inf`=新股无限制 · None=认不出板)。
      认不出板或无点火位 ⇒ 第三条**不判**(不拿主板 10% 套一只不知板别的票)。
    - 三个量全缺 ⇒ `CHASE_UNKNOWN`(判不出 ≠ 常态)。
    """
    why: list[str] = []
    seat_evaluable = (
        price_vs_ignition_pct is not None and limit_pct is not None and limit_pct != float("inf")
    )
    if pre5_pct is None and pre20_pct is None and not seat_evaluable:
        return CHASE_UNKNOWN, ["pre5 / pre20 / 点火位三项均缺"]
    th = board_thresholds(limit_pct)
    hot5, hot20 = th["pre5_p90"], th["pre20_p90"]
    warm5, warm20 = th["pre5_p75"], th["pre20_p75"]
    if pre5_pct is not None and pre5_pct > hot5:
        why.append(f"pre5 {pre5_pct:+.1f}% > {hot5:+.0f}%")
    if pre20_pct is not None and pre20_pct > hot20:
        why.append(f"pre20 {pre20_pct:+.1f}% > {hot20:+.0f}%")
    if seat_evaluable and price_vs_ignition_pct is not None and limit_pct is not None:
        band = limit_pct * 100.0
        if price_vs_ignition_pct > band:
            why.append(f"已离开点火位 {price_vs_ignition_pct:+.1f}% > 板幅 {band:.0f}%")
    if why:
        return CHASE_HOT, why
    if pre5_pct is not None and pre5_pct > warm5:
        why.append(f"pre5 {pre5_pct:+.1f}%")
    if pre20_pct is not None and pre20_pct > warm20:
        why.append(f"pre20 {pre20_pct:+.1f}%")
    if why:
        return CHASE_WARM, why
    return CHASE_COOL, []


# ── 纯函数:突破腿机械资格(3.9 · PREREG-D2)────────────────────────────


# rule:bclass.ignition_distance_climax
def breakout_qualification(
    *,
    close: float | None,
    ma20: float | None,
    pre5_pct: float | None,
    dist_ignition_td: int | None,
    limit_pct: float | None = None,
    realize_basis: str | None = None,
    overhead_chip_pct_5: float | None = None,
    eff_turnover_pctile_60d: float | None = None,
    boards: int | None = None,
) -> tuple[str, list[str]]:
    """above 买腿的机械资格 · 返 (`qualified` / `unqualified` / `unknown`, 原因 + 只印项).

    🔴 DEC-272 ⑨(2026-10-07):DEC-262 C5 ① 的两条日尺度读数(上方 +5% 内筹码 · 有效换手 60 日分位)**只印不否决**
    (越线进原因列 ℹ️,不改 verdict · 全市场回测分不开好坏);缺位不印。

    判据(PREREG-D2 §0 · 区间两端闭 · **阈值按板幅分组查表** `BOARD_STRUCTURE` · 2026-09-23 用户拍板 A 取代 DEC-234 C1 等比折算):
      `价 > MA20` ∧ `pre5 ≥ p10`(该板幅首板样本的分位 · 主板 −9 · 20% 板 −9 · 30% 板 −8)两条满足才合格。
    🔴 **DEC-298(2026-10-19 用户拍板(略))**:`pre5 > p90`(已离开点火位)与 `距 ignition_date > 10` **不再判不合格**,
      只进原因列 ℹ️(读数照印、买不买由庭答 · 写口追高门要求买入类写一句为什么仍下)—— 候选面三周同晚配对,两组拦下的都不比放行的差
      (`docs/audits/RESULT-2026-10-19-b-class-priors-block-vs-pass.md`)。上下限分开:跌势里的假突破(`pre5 < p10`)照旧降。
    `realize_basis == 'theme_ignition'`(题材点火兑现 · 2026-09-19 用户拍板):上限放到 **2.5 板**(二板龙头合法 ·
    越线同样只印 ℹ️ · DEC-298),`价 > MA20` **只印不降**(进原因列但不改 verdict);下限照降。其他 basis 两条降腿照旧。

    三态的取向(**这是一次刻意的判断,不是省事**):
    - 任一条**判出失败** ⇒ `unqualified` ⇒ 腿降 advisory。审计里 above 腿的两种死法
      (跌势假突破 n=58 t1 −3.65 / win 16% · 已涨 >15% 后追高 n=20 t20 −8.5)正是这两条
      (⚠️ 缺陷期系统样本 · 只作读数不作规则依据 · DEC-233 Q4)。
    - 没有失败、但有条**判不出** ⇒ `unknown` ⇒ **不降级**,只记账。
      · 缺 `ignition_date` 是最常见的一种:PREREG-D5 R5 把不合格因由写死为
        「距点火 >10 **或**超位」,并没有「缺点火日」这一条;而审计 F-L11-05 的读数是
        「60 日内从没放量突破的 n=40:t20 **+10.0 / win 65%**」= 全表最好的一桶。
        把它降级会**反向**执行这条闸。
      · 缺复权价(因子未回填)同理:数据缺位驱动行为变化 = 铁律 43.1 最毒的失效形态。
      `unknown` 有账 ⇒ 「判不出占比」可 SQL 查、周会可念;要收紧 ⇒ 一句提案交用户拍板(DEC-226 · 无到期复核)。
    """
    theme = realize_basis == THEME_IGNITION_BASIS
    th = board_thresholds(limit_pct)
    lo = th["pre5_p10"]
    hi = scaled_pct(BREAKOUT_PRE5_MAX_PCT_THEME, limit_pct) if theme else th["pre5_p90"]
    scaled = limit_pct is not None and limit_pct != float("inf") and limit_pct > 0
    fail: list[str] = []
    unknown: list[str] = []
    note: list[str] = []
    if close is None or ma20 is None:
        unknown.append("价或 MA20 缺(复权因子未回填)")
    elif close <= ma20:
        msg = f"价 {close} ≤ MA20 {round(ma20, 4)}"
        if theme:
            note.append(f"ℹ️ {msg} · theme_ignition 腿只印不降(DEC-234 C1)")
        else:
            fail.append(msg)
    relay_leader = boards is not None and boards >= RELAY_LEADER_BREAKOUT_MIN_BOARDS
    if pre5_pct is None:
        unknown.append("pre5 缺")
    elif relay_leader and pre5_pct > hi:
        note.append(
            f"ℹ️ 连板 {boards} 板 · pre5 {pre5_pct:+.1f}% 超上限 {hi:+.0f} 不降 —— ≥{RELAY_LEADER_BREAKOUT_MIN_BOARDS} 板豁免 pre5 上限(DEC-273 Q2)"
        )
    elif pre5_pct > hi:
        note.append(
            f"ℹ️ pre5 {pre5_pct:+.1f}% 超上限 {hi:+.0f}(已离开点火位 · 只印 · 庭必答 · DEC-298)"
            + (f"(板幅 {(limit_pct or 0.0) * 100:.0f}% 组分位)" if scaled else "")
            + ("(theme_ignition 上限 2.5 板)" if theme else "")
        )
    elif pre5_pct < lo:
        fail.append(
            f"pre5 {pre5_pct:+.1f}% 低于下限 {lo:+.0f}"
            + (f"(板幅 {(limit_pct or 0.0) * 100:.0f}% 组分位)" if scaled else "")
        )
    # DEC-272 ⑨(2026-10-07):原 DEC-262 C5 ① 两条日尺度否决**降为只印读数** —— 越线进 note(ℹ️),不进 fail、不改 verdict;
    #    缺位照旧不印(读数本身在 F0 博弈格 / 深页)。依据见模块常量 `OVERHEAD_CHIP_VETO_MAX_PCT` 上方注释。
    if overhead_chip_pct_5 is not None and overhead_chip_pct_5 > OVERHEAD_CHIP_VETO_MAX_PCT:
        note.append(
            f"ℹ️ 上方 +5% 内筹码 {overhead_chip_pct_5:.1f}% > {OVERHEAD_CHIP_VETO_MAX_PCT:.0f}%(只印 · DEC-272 ⑨:全市场回测分不开好坏)"
        )
    if eff_turnover_pctile_60d is not None and eff_turnover_pctile_60d > EFF_TURNOVER_VETO_PCTILE:
        note.append(
            f"ℹ️ 有效换手 60 日分位 {eff_turnover_pctile_60d:.2f} > {EFF_TURNOVER_VETO_PCTILE:.2f}(只印 · DEC-272 ⑨:全市场回测分不开好坏)"
        )
    if dist_ignition_td is None:
        unknown.append("无点火日(60 日窗内无首板 / 放量突破 / 催化 / 锚位到价 / 主线强候选 / 中继)")
    elif dist_ignition_td > BREAKOUT_DIST_MAX_TD:
        # 🔴 DEC-298:距点火 >10 ⇒ 只印不降(同晚配对:T>10 命中组 − 未命中 T+1 −0.03 ± 0.40 · T+5 +2.01 ± 0.90)
        note.append(
            f"ℹ️ 距点火 {dist_ignition_td} 个交易日 > {BREAKOUT_DIST_MAX_TD}(只印 · 庭必答 · DEC-298)"
        )
    if fail:
        return "unqualified", fail + note
    if unknown:
        return "unknown", unknown + note
    return "qualified", note


# ── 纯函数:常驻量尺的桶(3.14 · 与上面的闸共用边界)──────────────────────


PRE5_BUCKET_LABELS: tuple[str, str, str, str] = (">p90", "p75~p90", "p10~p75", "<p10")
PRE20_BUCKET_LABELS: tuple[str, str, str, str] = (">p90", "p75~p90", "-p75~p75", "<-p75")


def pre5_bucket(pre5_pct: float | None, limit_pct: float | None = None) -> str | None:
    """买前 5 日涨幅桶 · 边界与 `chase_level` / `breakout_qualification` 同源(按板幅查表)· 桶名是分位位置."""
    if pre5_pct is None:
        return None
    th = board_thresholds(limit_pct)
    if pre5_pct > th["pre5_p90"]:
        return PRE5_BUCKET_LABELS[0]
    if pre5_pct > th["pre5_p75"]:
        return PRE5_BUCKET_LABELS[1]
    if pre5_pct >= th["pre5_p10"]:
        return PRE5_BUCKET_LABELS[2]
    return PRE5_BUCKET_LABELS[3]


def pre20_bucket(pre20_pct: float | None, limit_pct: float | None = None) -> str | None:
    """买前 20 日涨幅桶 · 四档边界 = 追高 / 已涨线及其负镜像 · 按板幅查表 · 桶名是分位位置."""
    if pre20_pct is None:
        return None
    th = board_thresholds(limit_pct)
    if pre20_pct > th["pre20_p90"]:
        return PRE20_BUCKET_LABELS[0]
    if pre20_pct > th["pre20_p75"]:
        return PRE20_BUCKET_LABELS[1]
    if pre20_pct >= -th["pre20_p75"]:
        return PRE20_BUCKET_LABELS[2]
    return PRE20_BUCKET_LABELS[3]


# rule:bclass.ignition_distance_climax
def dist_ignition_bucket(dist_td: int | None) -> str | None:
    """距点火交易日桶 · 🔴 边界由 PREREG-D5 §8⑤ 写死 {0~3, 4~10, 11~20, >20}.

    None(无点火日)⇒ 该维**不点亮**(不落行)· 不折成 `>20`:
    「从没点过火」与「点过火但已过一个月」在审计里是相反的两桶(+10.0 vs −16.0)。
    """
    if dist_td is None:
        return None
    if dist_td <= 3:
        return "0~3"
    if dist_td <= BREAKOUT_DIST_MAX_TD:
        return "4~10"
    if dist_td <= 20:
        return "11~20"
    return ">20"


# ── DB 侧:一次取够 bars,再交给上面的纯函数 ────────────────────────────

#: `daily_quotes_qfq`:`open/high/low/close` = 前复权 · `close_raw` = 原价 · `volume` 原样透传
_SQL_BARS = """
SELECT code, trade_date, open, high, low, close, close_raw, volume, adj_factor
FROM (
    SELECT q.code, q.trade_date, q.open, q.high, q.low, q.close, q.close_raw,
           q.volume, q.adj_factor,
           ROW_NUMBER() OVER (PARTITION BY q.code ORDER BY q.trade_date DESC) rn
    FROM daily_quotes_qfq q
    WHERE q.code = ANY(%(codes)s) AND q.trade_date <= %(d)s
) t
WHERE rn <= %(n)s
ORDER BY code, trade_date DESC
"""

_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
_SQL_LAST_LIMIT = """
SELECT DISTINCT ON (code) code, trade_date, limit_status, limit_times
FROM limit_list_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - 20
ORDER BY code, trade_date DESC
"""

#: 催化落地日(`candidate_pool.last_catalyst_at` · DEC-158 C2/C3 起由 record_decision 维护)
#: ⚠️ point-in-time:只取 ≤ as_of 的,否则量尺会把「决策之后才发生的催化」算成决策时点的资格。
_SQL_CATALYST = """
SELECT code, (last_catalyst_at AT TIME ZONE 'Asia/Shanghai')::date AS d
FROM candidate_pool
WHERE code = ANY(%(codes)s) AND last_catalyst_at IS NOT NULL
  AND (last_catalyst_at AT TIME ZONE 'Asia/Shanghai')::date <= %(d)s
"""

#: 方向图催化日期 = 该票所在 active 方向上最近一条 `new_evidence` 增量的日期。
#: 🔴 系统里**没有**「方向图催化日期」这一列(现查 2026-09-03):`active_directions` 的日期列
#:    只有 `time_stop_date`(截止日,不是催化)与 `key_stocks[].anchor_as_of`(四价数据时点)。
#:    `provisional_deltas[].{at, delta_type}`(DEC-172 · 段3 PATCH 语义)是唯一记录
#:    「方向图上落了一条新证据、发生在哪天」的载体 ⇒ 本模块按它读,并把这条映射写在这里,
#:    免得下一个人去找一列不存在的东西(工单 §7 同款交代)。
_SQL_DIRECTION_CATALYST = """
SELECT ks->>'code' AS code, MAX((dl->>'at')::timestamptz AT TIME ZONE 'Asia/Shanghai')::date AS d
FROM active_directions ad,
     jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks,
     jsonb_array_elements(COALESCE(ad.provisional_deltas, '[]'::jsonb)) dl
WHERE ad.status = 'active' AND ad.retired_at IS NULL
  AND ks->>'code' = ANY(%(codes)s)
  AND dl->>'delta_type' = 'new_evidence'
  AND (dl->>'at')::timestamptz <= (%(d)s::date + 1)
GROUP BY ks->>'code'
"""


#: 研究锚位到价日(DEC-229 ②):`ignition_watch_materialize` 的 advisory above 买腿最近一次 fired 的日期
#: (point-in-time:只取 ≤ as_of 的;90 天窗与 K 线回看同量级 · 再次上穿取最近一次)。
_SQL_ANCHOR_REACHED = """
SELECT DISTINCT code, (fired_at AT TIME ZONE 'Asia/Shanghai')::date AS d
FROM trigger_ledger
WHERE code = ANY(%(codes)s)
  AND armed_by = 'ignition_watch_materialize'
  AND trigger_type = 'above' AND arm_side = 'buy'
  AND fired_at IS NOT NULL
  AND (fired_at AT TIME ZONE 'Asia/Shanghai')::date <= %(d)s
  AND (fired_at AT TIME ZONE 'Asia/Shanghai')::date > %(d)s::date - 90
"""

#: DEC-289 P5 · 一致看多(锁仓 / 承接 ∧ 无失效信号)日期 · 90 日窗 · 表未建(0308 未跑)⇒ 读方 warning 少一个来源
_SQL_CONSENSUS_ACCEL = """
SELECT code, trade_date AS d FROM stock_consensus_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date > %(d)s::date - 90
  AND form IN ('lock', 'absorb') AND fail_hits = 0
"""

#: DEC-234 A3 · 市场主线簇内未涨停强候选日(最近一次 · 90 日窗)· 列未建(0255 未跑)⇒ 读方 warning 少一个来源
_SQL_MAINLINE_SURGE = """
SELECT DISTINCT e->>'code' AS code, m.trade_date AS d
FROM market_mainline_daily m, jsonb_array_elements(m.surge_codes) e
WHERE e->>'code' = ANY(%(codes)s)
  AND m.trade_date <= %(d)s AND m.trade_date > %(d)s::date - 90
"""


@dataclass(frozen=True)
class EntryContext:
    """一只票在某个 as_of 上的「点火 + 位置」读数 · 五个读方共用的那一份数."""

    code: str
    as_of: date_type
    #: 现价(原价 `close_raw` · 卡面印价 / 与点火位比 / entry_ref 都用它)
    close_raw: float | None
    #: 现价(前复权 · 与 MA20 / 点火位复权值同坐标)
    close_qfq: float | None
    ma20: float | None
    pre5_pct: float | None
    pre20_pct: float | None
    ignition: IgnitionRead
    #: 现价相对点火位的涨幅(百分点)· None = 无点火位或两端价都缺
    price_vs_ignition_pct: float | None
    #: 上一项用的是哪一对坐标:`qfq`(优先 · 跨除权仍可比)/ `raw` / None
    price_vs_ignition_basis: str | None
    #: 板幅小数(`core.board_rules.limit_pct`)· None = 认不出板 · inf = 新股无限制
    limit_pct: float | None
    #: DEC-262 C5 ① · 博弈行两读数(`stock_game_state_daily` ≤ as_of 最近一行 · 缺 = None 判不出)
    overhead_chip_pct_5: float | None = None
    eff_turnover_pctile_60d: float | None = None
    #: DEC-262 C5 ③ · 回踩支撑方(同一行 · `pullback_support` 最近一档 · 缺 = None ⇒ 回踩限价退 −3%)
    pullback_support: float | None = None
    pullback_support_kind: str | None = None
    #: DEC-273 Q2 · 数据日(最近一根 K 线那天)连板数 · 当日没封板 = 0 · 涨停表读不到 = None
    boards: int | None = None

    @property
    def ignition_date(self) -> date_type | None:
        return self.ignition.ignition_date

    @property
    def ignition_ref_price(self) -> float | None:
        """落 `trigger_ledger.ignition_ref_price` 的值(点火日收盘 **原价** · 0212 列契约)."""
        return self.ignition.ref_price_raw

    @property
    def dist_ignition_td(self) -> int | None:
        return self.ignition.dist_td

    # rule:chase.must_answer
    def chase(self) -> tuple[str, list[str]]:
        return chase_level(
            pre5_pct=self.pre5_pct,
            pre20_pct=self.pre20_pct,
            price_vs_ignition_pct=self.price_vs_ignition_pct,
            limit_pct=self.limit_pct,
        )

    # rule:bclass.ignition_distance_climax
    def breakout(self, realize_basis: str | None = None) -> tuple[str, list[str]]:
        """above 买腿资格 · 用**复权**价对 MA20(同坐标;当日有因子时它 ≡ 原价)· 阈值按本票板幅折算(DEC-234 C1)."""
        return breakout_qualification(
            close=self.close_qfq,
            ma20=self.ma20,
            pre5_pct=self.pre5_pct,
            dist_ignition_td=self.dist_ignition_td,
            limit_pct=self.limit_pct,
            realize_basis=realize_basis,
            overhead_chip_pct_5=self.overhead_chip_pct_5,
            eff_turnover_pctile_60d=self.eff_turnover_pctile_60d,
            boards=self.boards,
        )

    def ledger_payload(self) -> dict[str, Any]:
        """落 `trigger_ledger` 两列 + `mechanical_checks.ignition` 留痕的那一包.

        `by_source` 一并落库 = 两种定义并列落库(源自 PREREG-D2 Q3 · 留档):
        周会可拿 `mechanical_checks->'ignition'->'by_source'` 念两种定义的读数(DEC-226 后无到期比较),
        不用回头重跑历史行情。
        """
        ig = self.ignition
        return {
            "ignition_date": ig.ignition_date.isoformat() if ig.ignition_date else None,
            "ignition_ref_price": ig.ref_price_raw,
            # 🔴 键名 `ignition_source`(总控 2026-09-03 裁)· DEC-262 C4(2026-10-02)起含 `relay`(中继 · 钟重置)· W1-1(2026-09-11)起值域只剩
            #    first_board / volume_breakout / catalyst_landed —— `direction_delta` 只出现在
            #    `by_source`(并列落库 · 60 夜复核仍按来源分得开),不再驱动本键与 `dist_td`。
            "ignition_source": ig.source,
            "dist_td": ig.dist_td,
            "by_source": {k: (v.isoformat() if v else None) for k, v in ig.by_source.items()},
            "pre5_pct": None if self.pre5_pct is None else round(self.pre5_pct, 2),
            "pre20_pct": None if self.pre20_pct is None else round(self.pre20_pct, 2),
            "as_of": self.as_of.isoformat(),
        }


def _build_context(
    code: str,
    as_of: date_type,
    bars: list[dict[str, Any]],
    *,
    name: str | None,
    catalyst_landed: date_type | None,
    direction_delta: date_type | None,
    anchor_reached: Any = None,
    mainline_surge: Any = None,
    game: dict[str, Any] | None = None,
    boards: int | None = None,
    accel: Any = None,
) -> EntryContext:
    from src.core.board_rules import limit_detect_pct, limit_pct

    lim_detect = limit_detect_pct(code, name, as_of)
    lim = limit_pct(code, name, as_of)
    ig = detect_ignition(
        bars,
        limit_detect_pct=lim_detect,
        catalyst_landed=catalyst_landed,
        direction_delta=direction_delta,
        anchor_reached=anchor_reached,
        mainline_surge=mainline_surge,
        accel=accel,  # DEC-289 P5
        limit_pct=lim,  # DEC-262 C4 · 中继判定要板幅(未收破点火位 × (1 − N 板幅))
    )
    close_raw = _f(bars[0].get("close_raw")) if bars else None
    close_qfq = _f(bars[0].get("close")) if bars else None
    # 🔴 优先用**复权对**算「离开点火位多少」:两日之间若发生除权,原价对会把机械下调
    #    读成「跌回点火位了」(白送一个不追高的结论)。当日有因子时两者恒等。
    pv: float | None = None
    pv_basis: str | None = None
    ref_qfq, ref_raw = ig.ref_close_qfq, ig.ref_price_raw
    if close_qfq is not None and ref_qfq is not None and ref_qfq > 0:
        pv = (close_qfq / ref_qfq - 1.0) * 100.0
        pv_basis = "qfq"
    elif close_raw is not None and ref_raw is not None and ref_raw > 0:
        pv = (close_raw / ref_raw - 1.0) * 100.0
        pv_basis = "raw"
    return EntryContext(
        code=code,
        as_of=as_of,
        close_raw=close_raw,
        close_qfq=close_qfq,
        ma20=_ma_close(bars, 0, 20),
        pre5_pct=pre_return_pct(bars, 5),
        pre20_pct=pre_return_pct(bars, 20),
        ignition=ig,
        price_vs_ignition_pct=pv,
        price_vs_ignition_basis=pv_basis,
        limit_pct=lim,
        overhead_chip_pct_5=_f((game or {}).get("overhead_chip_pct_5")),
        eff_turnover_pctile_60d=_f((game or {}).get("eff_turnover_pctile_60d")),
        pullback_support=_f((game or {}).get("pullback_support")),
        pullback_support_kind=(
            str((game or {}).get("pullback_support_kind"))
            if (game or {}).get("pullback_support_kind")
            else None
        ),
        boards=boards,
    )


def load_entry_contexts(
    conn: Any,
    pairs: list[tuple[str, date_type]],
) -> dict[tuple[str, date_type], EntryContext]:
    """批量:`[(code, as_of), ...]` → 每对一份 `EntryContext`.

    **按 as_of 分组批查**(每组一次 SQL),不逐票查 —— 20:08 的证据包一次要算 80 只,
    winrate_strata 一次要算 180 天的全部决策行。查不到 K 线的对**不进结果**(调用方
    `.get()` 拿 None 即「这票今天没数据」,与「算出来是 0」分得开)。

    DB 错**传播**(L6:job 内不裸吞;MCP 侧 wrap ToolError)。
    """
    if not pairs:
        return {}
    by_date: dict[date_type, list[str]] = {}
    for code, as_of in pairs:
        by_date.setdefault(as_of, []).append(str(code))
    out: dict[tuple[str, date_type], EntryContext] = {}
    for as_of, raw_codes in by_date.items():
        codes = sorted(set(raw_codes))
        bars_by_code: dict[str, list[dict[str, Any]]] = {}
        params = {"codes": codes, "d": as_of, "n": BARS_NEEDED}
        # 🔴 cursor 级 dict_row(2026-07-19 P0-1 收口):本模块被**双端消费** —— scheduler 侧
        #    pool 连接是 connection 级 dict_row,而 MCP 侧 `psycopg.connect` 返 **tuple 行**。
        #    不显式给 row_factory 的话,MCP 侧一取列名就 TypeError(那条路整周零成功过一次)。
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_BARS, params)
            for r in cur.fetchall():
                row = dict(r)
                bars_by_code.setdefault(str(row["code"]), []).append(row)
        names: dict[str, str] = {}
        cat: dict[str, date_type] = {}
        dcat: dict[str, date_type] = {}
        #: 锚位到价 / 簇内强候选:窗内**全部**日期(DEC-257 #779 · 本轮要看见更早的那几次)
        anchor: dict[str, list[date_type]] = {}  # DEC-229 ②
        surge: dict[str, list[date_type]] = {}  # DEC-234 A3
        accel: dict[str, list[date_type]] = {}  # DEC-289 P5
        # 🔴 每条辅助查询各自包一层 SAVEPOINT(`conn.transaction()` 嵌套即 savepoint):
        #    「少一个来源照常」这句话此前只在 Python 层成立 —— SQL 一失败(0255 未迁 · 列不存在)
        #    psycopg 事务就进 aborted 态,后面的价格 / 武装写全部 InFailedSqlTransaction
        #    (2026-09-19 测试库停在 0254 时实测:surge 失败 ⇒ trigger_ledger 武装整段失败)。
        #    降级路径必须真的只丢它自己(铁律 38⑤-b · 反向用例 test_dec234_ignition_source_savepoint)。
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_NAMES, {"codes": codes})
                names = {str(r["code"]): str(r["name"] or "") for r in cur.fetchall()}
        except Exception as e:  # noqa: BLE001 · 名字只影响 ST 板幅,读不到就不判 ST(如实)
            logger.warning(
                f"ignition · 股票名读取失败(ST 板幅按常规档)· {type(e).__name__}: {e!s:.100}"
            )
        multi: dict[str, dict[str, list[date_type]]] = {
            "anchor": anchor,
            "surge": surge,
            "accel": accel,
        }
        for sql, one_sink, many_key in (
            (_SQL_CATALYST, cat, None),
            (_SQL_DIRECTION_CATALYST, dcat, None),
            (_SQL_ANCHOR_REACHED, None, "anchor"),
            (
                _SQL_MAINLINE_SURGE,
                None,
                "surge",
            ),  # DEC-234 A3 · 0255 未跑时本条 warning,其余来源照常
            (_SQL_CONSENSUS_ACCEL, None, "accel"),  # DEC-289 P5 · 0308 未跑 / 表空 ⇒ 少一个来源
        ):
            try:
                with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(sql, {"codes": codes, "d": as_of})
                    for r in cur.fetchall():
                        row = dict(r)
                        d = row.get("d")
                        if not (isinstance(d, date_type) and row.get("code")):
                            continue
                        if many_key is not None:
                            multi[many_key].setdefault(str(row["code"]), []).append(d)
                        elif one_sink is not None:
                            one_sink[str(row["code"])] = d
            except Exception as e:  # noqa: BLE001 · 催化腿缺位只少一个来源,价格腿照常
                logger.warning(
                    f"ignition · 催化日读取失败(少一个点火来源)· {type(e).__name__}: {e!s:.100}"
                )
        # 🔴 DEC-262 批 4 · 博弈行(≤ as_of 最近一行)挂进上下文:C5 ① 两条否决 + C5 ③ 回踩支撑方;读失败只少这几格
        game_rows: dict[str, dict[str, Any]] = {}
        try:
            from src.db.game_state import stock_state_map_leq

            game_rows = stock_state_map_leq(as_of, codes)
        except Exception as e:  # noqa: BLE001 · 博弈行缺位 = 两条否决判不出 · 回踩价退 −3%(都是如实缺,不是失败)
            logger.warning(
                f"ignition · 博弈行读取失败(C5 两条否决按判不出)· {type(e).__name__}: {e!s:.100}"
            )
        # DEC-273 Q2 · 数据日连板数(涨停表 ≤ as_of 最近一行;那一行不是最近一根 K 线那天或没封板 ⇒ 0)· 读失败 = None
        lim_rows: dict[str, dict[str, Any]] | None = None
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_LAST_LIMIT, {"codes": codes, "d": as_of})
                lim_rows = {str(r["code"]): dict(r) for r in cur.fetchall()}
        except Exception as e:  # noqa: BLE001 · 连板数缺 = 突破腿按常规资格判(不豁免)
            logger.warning(f"ignition · 连板数读取失败(按常规资格)· {type(e).__name__}: {e!s:.100}")
        for code in codes:
            bars = bars_by_code.get(code)
            if not bars:
                continue
            out[(code, as_of)] = _build_context(
                code,
                as_of,
                bars,
                name=names.get(code),
                catalyst_landed=cat.get(code),
                direction_delta=dcat.get(code),
                anchor_reached=anchor.get(code),
                mainline_surge=surge.get(code),
                accel=accel.get(code),
                game=game_rows.get(code),
                boards=None if lim_rows is None else boards_on_last_bar(bars, lim_rows.get(code)),
            )
    return out


def boards_on_last_bar(bars: list[dict[str, Any]], lim: dict[str, Any] | None) -> int:
    """最近一根 K 线那天的连板数(纯函数 · DEC-273 Q2):涨停表那行须是同一天且 `limit_status='U'`,否则 0."""
    if not bars or not lim:
        return 0
    if (
        lim.get("trade_date") != bars[0].get("trade_date")
        or str(lim.get("limit_status") or "") != "U"
    ):
        return 0
    return int(lim.get("limit_times") or 0)


def entry_context(conn: Any, code: str, as_of: date_type) -> EntryContext | None:
    """单票便捷入口 · 无 K 线返 None(不造一份全 None 的假读数)."""
    return load_entry_contexts(conn, [(str(code), as_of)]).get((str(code), as_of))
