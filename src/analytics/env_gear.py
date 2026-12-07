"""环境档 —— 今天做多重(DEC-283 R1 · D3 · K8 · 2026-10-11 用户拍板)· 纯函数 · 0-LLM.

## 它是什么,不是什么

- **是风险上限,不是预测**:环境档只决定「今天总仓位最多多少、能不能新开仓」。
  `market_panorama` 的历史分析(2024-01 ~ 2026-09)早已证实这些读数**都不能稳定预测后市涨跌**(赚钱效应日值近白噪声),
  所以本模块的用途是**亏钱效应在扩散时少暴露**,不是择时。
- **不是情绪五相**:DEC-212 §1.5 否掉的是「五相标签调仓位 / 调信封」;环境档是用户 2026-10-11 另行拍板的
  **总仓位上限**(进攻 100% · 正常 70% · 防守 30% · 空仓 ≤10% 不开新仓),判据与五相无关。

## 单一真相

**夜里机器锚(`market_panorama` 20:01 写 `env_gear_daily`)与盘中快闸实时版(`intraday_readings_job` 写
`env_intraday_state`)共用本模块的 `evaluate()`** —— 交接件 S0「夜里与盘中共用一个函数」· 报告 06 #22
(同一量多种口径不能互比:昨停溢价按 `market_panorama` **绝对收盘口径**标定,不是 DEC-272 ②「簇 − 全市场」口径)。
复现脚本 `scripts/env_gear_replay.py` 也 import 本模块(改阈值 ⇒ 回放数字跟着变,不会两处各一份)。

## 判据五件(铁律 50 · 登记 `constant_registry` 前缀 `env_gear.`)

1. 定义:11 个信号(五亏钱 · 六赚钱 · DEC-312 起 · 原 12 个)· 慢档 = 近 5 日信号均值 · 快闸 = 当天亏钱信号 ≥3 ·
   🔴 冰点修复快通道(DEC-330 B2 · `ice_repair_floor`):窗口里的冰点已被修复、之后无新冰点 ⇒ 均值剔除冰点日重算一档
   (非冰点日 ≥ ICE_REPAIR_MIN_CLEAN_DAYS 才重算 · 重算档最高到 ICE_REPAIR_RECALC_CAP 正常),
   机器锚 = 原 5 日均档 · 防守地板 · 剔冰点重算档三者取高(2026-11-12 用户拍板)
2. 口径:读数键 = `market_panorama.compute_frame` 的列名(跌停家数 / 昨停溢价 / 高位大面数 / 炸板率 / 上涨占比 /
   昨龙头今日% / 涨停家数 / 最高板 / 1→2晋级率 / 成交额20/60);盘中版由全 A 快照按同一定义现算
3. 初值来源:全市场 2024-01-02 ~ 2026-10-09 共 668 个交易日分布(各亏钱信号约在最差 10%~15% 的日子出现 ·
   赚钱信号约在最好 25%~45% 的日子出现);回放:正常 63.6% · 防守 23.5% · 进攻 9.4% · 空仓 3.4% ·
   日切换率 25.3%(只看当天信号的单速版 60.3%)· 快闸 9.7%(`scripts/env_gear_replay.py`)
4. 修正触发:周会念「环境档判得准不准」(档位 × 次日全市场亏钱信号数);某档连续 4 周频率偏离回放 ±15pp ⇒ 复审
5. 变更日志:`constant_registry`(`scripts/register_constant_change.py`)

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md §2.2 R1
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# ── 档位 ──────────────────────────────────────────────────────────────
#: 档位码(DB CHECK 同此四值 · 迁移 0292)→ 中文名
GEAR_LABELS: dict[str, str] = {
    "attack": "进攻",
    "normal": "正常",
    "defensive": "防守",
    "flat": "空仓",
}
#: 由弱到强(调档「一档」= 本序相邻)
GEAR_ORDER: tuple[str, ...] = ("flat", "defensive", "normal", "attack")
#: 🔴 D3-1 环境档上限(用户 2026-10-11 拍板 · 进攻 100% · 正常 70% · 防守 30% · 空仓 ≤10%)
#:   🔴 DEC-341:环境档 = **顺势账的预算表** —— 顺势账的买入要过「全部持仓合计 + 在途买入 + 本单 ≤ 档」(全部持仓都算进分子 · DEC-332 §5.3 ·
#:   快核 `quick_check`);逆向账与事件账不受它约束 ·
#:   DEC-287 H-2「只管系统新仓 · 自主仓不占 · 系统硬顶 25%」退役
GEAR_CAP_PCT: dict[str, float] = {
    "attack": 1.00,
    "normal": 0.70,
    "defensive": 0.30,
    "flat": 0.10,
}
#: 空仓档不开顺势账新仓(换仓买腿除外 · 逆向账与事件账不受环境档约束 · DEC-341)—— 只有这一格有读方(快核 `quick_check` 的 `gear_new_open` · `.get(gear) == 0`);
#: 其余档没有新开只数的限制(缺键与 None 同义):防守档只受 30% 总仓上限(`GEAR_CAP_PCT` · DEC-338 去掉「当日只做最强一只」)
GEAR_NEW_OPEN_MAX: dict[str, int | None] = {
    "attack": None,
    "normal": None,
    "flat": 0,
}

# ── 11 个信号(R1 · 阈值 = 668 日分布 · DEC-312 并「昨龙头 ≤−5%」进高位亏钱、赚钱侧最高板 ≥7 换 ≥4 板家数)───
#: 读数键(market_panorama 列名 · 盘中版同名现算)
K_LIMIT_DOWN = "跌停家数"
K_PREMIUM = "昨停溢价"
K_BIG_LOSS = "高位大面数"
K_BLOWUP = "炸板率"
K_UP_RATIO = "上涨占比"
K_LEADER = "昨龙头今日%"
K_LIMIT_UP = "涨停家数"
K_TOP_BOARD = "最高板"
#: 🔴 DEC-312 · 全部昨日 ≥3 板票今日均值(market_panorama 已有列)· ≥4 板家数(全景 / 盘中同口径新算)· 高位亏钱(派生)
K_HIGH_TODAY = "昨高位今日%"
K_HIGH_N = "≥4板家数"
K_HIGH_LOSS = "高位亏钱"
#: 🔴 DEC-312 · 全市场昨停股今日涨跌横截面 sd(不作信号 · 只为白天线状态 M 类显著性留进 `last_readings`)
K_PREMIUM_SD = "昨停溢价sd"
K_PROMOTE = "1→2晋级率"
K_AMOUNT_RATIO = "成交额20/60"

READING_KEYS: tuple[str, ...] = (
    K_LIMIT_DOWN,
    K_PREMIUM,
    K_BIG_LOSS,
    K_BLOWUP,
    K_UP_RATIO,
    K_LEADER,
    K_LIMIT_UP,
    K_TOP_BOARD,
    K_PROMOTE,
    K_AMOUNT_RATIO,
    K_HIGH_TODAY,
    K_HIGH_N,
    K_PREMIUM_SD,
)

LIMIT_DOWN_MIN = 40  # 跌停 ≥40 家
PREMIUM_NEG_MAX = 0.0  # 昨停溢价 <0(%)
BIG_LOSS_MIN = 4
BLOWUP_LOSS_MIN = 0.40  # 炸板率 ≥40%
UP_RATIO_MAX = 0.20  # 上涨占比 <20%
#: 昨日全部 ≥3 板票今日均值 ≤ 此(%)⇒ 高位亏钱(🔴 DEC-312:原「昨龙头今日」单信号 · 并入高位亏钱一票)
LEADER_DROP_MAX = -5.0
LIMIT_UP_WIN_MIN = 90  # 涨停 ≥90 家
#: 🔴 DEC-312(2026-10-28 · 铁律 51):赚钱侧「最高板 ≥7」(一只票的高度)⇒ **≥4 板家数 ≥ 本值**(全市场高位梯队)·
#: 初值按 680 日同亮灯频率校准(原信号 45.9% · 本值 4 ⇒ 43.8% · 只换量的对象不改亮灯频率)
HIGH_LADDER_WIN_MIN = 4
PREMIUM_WIN_MIN = 3.0  # 昨停溢价 ≥3%
PROMOTE_WIN_MIN = 0.22  # 首板晋级二板 ≥22%
BLOWUP_WIN_MAX = 0.23  # 炸板率 ≤23%
AMOUNT_RATIO_WIN_MIN = 1.05  # 近 20 日成交额 ≥ 近 60 日 × 1.05


@dataclass(frozen=True)
class Signal:
    key: str
    label: str
    reading: str
    test: Callable[[float], bool]


LOSS_SIGNALS: tuple[Signal, ...] = (
    Signal("limit_down", "跌停≥40", K_LIMIT_DOWN, lambda v: v >= LIMIT_DOWN_MIN),
    Signal("premium_neg", "昨停溢价<0", K_PREMIUM, lambda v: v < PREMIUM_NEG_MAX),
    # 🔴 DEC-312(2026-10-28 · 铁律 51):「昨龙头 ≤−5%」(1 只或并列几只空间板)与「高位大面」量的是同一批高位票
    #    (680 日里 19 天由它把亏钱信号从 2 推到 3,其中 13 天和高位大面重复计票)⇒ 并成一票「高位亏钱」· 亏钱信号 6 → 5
    Signal("high_loss", "高位亏钱(大面≥4 或 昨高位均≤-5%)", K_HIGH_LOSS, lambda v: v >= 1.0),
    Signal("blowup_high", "炸板率≥40%", K_BLOWUP, lambda v: v >= BLOWUP_LOSS_MIN),
    Signal("breadth_low", "上涨占比<20%", K_UP_RATIO, lambda v: v < UP_RATIO_MAX),
)
WIN_SIGNALS: tuple[Signal, ...] = (
    Signal("limit_up_many", "涨停≥90", K_LIMIT_UP, lambda v: v >= LIMIT_UP_WIN_MIN),
    Signal("high_ladder", "≥4板家数≥4", K_HIGH_N, lambda v: v >= HIGH_LADDER_WIN_MIN),
    Signal("premium_high", "昨停溢价≥3", K_PREMIUM, lambda v: v >= PREMIUM_WIN_MIN),
    Signal("promote_high", "一进二≥22%", K_PROMOTE, lambda v: v >= PROMOTE_WIN_MIN),
    Signal("blowup_low", "炸板率≤23%", K_BLOWUP, lambda v: v <= BLOWUP_WIN_MAX),
    Signal("amount_up", "成交额20/60≥1.05", K_AMOUNT_RATIO, lambda v: v >= AMOUNT_RATIO_WIN_MIN),
)
#: 盘中快闸只用亏钱信号(R1「当天 ≥3 个亏钱信号」· DEC-312 起五个)
QUICK_GATE_LOSS_MIN = 3

# ── 慢档(近 5 日均值)────────────────────────────────────────────────
SLOW_WINDOW = 5
#: 滚动窗最少几天才算(回放 `rolling(5, min_periods=3)` 同此)
SLOW_MIN_PERIODS = 3
FLAT_LOSS5_MIN = 2.0  # 亏钱 5 日均 ≥2.0 ⇒ 空仓
DEFENSIVE_LOSS5_MIN = 1.2  # ≥1.2 ⇒ 防守
ATTACK_LOSS5_MAX = 0.4  # 亏钱 ≤0.4
ATTACK_WIN5_MIN = 2.5  # 且赚钱 ≥2.5 ⇒ 进攻

ICE_REPAIR_LOSS_MAX = 0
ICE_REPAIR_WIN_MIN = 2
ICE_REPAIR_FLOOR = "defensive"
#: 🔴 2026-11-12:剔除冰点日重算时窗口里非冰点日至少几天 —— 少于此 ⇒ 均值只剩一天的读数(一天定档 = 单速版,
#:   日切换率 60.3% vs 慢档 25.3% · `scripts/env_gear_replay.py`)⇒ 不重算,只留防守地板
ICE_REPAIR_MIN_CLEAN_DAYS = 2
#: 🔴 2026-11-12(同日第二拍):剔冰点重算档最高到此档 —— 回放 2024-01-26 被重算推到进攻 ⇒ 次日快闸 · 3 日中证1000 −9.2%;
#:   进攻须由原 5 日均值自己给(三者取高里的「原 5 日均档」不受此限)
ICE_REPAIR_RECALC_CAP = "normal"

LOSS_GATE_RELEASE_BEATS = 2
#: 放行时每一拍亏钱信号最多几个(0 = 一个都不亮)
LOSS_GATE_RELEASE_LOSS_MAX = 0
#: 相邻两拍的最大间隔(分钟 · 按拍的名义时刻 `data_layer.ts`):读数作业 5 分钟一拍 + 半拍余量;中间缺一拍 = 10 分钟 · 跨午休 = 90 分钟 ⇒ 不相邻
LOSS_GATE_BEAT_MAX_GAP_MIN = 7.5
#: 相邻两拍的最小间隔(分钟):补跑 / 重试的近邻行不算「上一拍」(2026-11-16 A 路评审 · 读数作业 5 分钟一拍 ⇒ 正常相邻 = 5)
LOSS_GATE_BEAT_MIN_GAP_MIN = 3.0
#: 拍的节拍(分钟):名义时刻的分钟数是它的倍数才算一拍(09:31 / 09:33 开盘轮 · 补跑 / 手工拍都不参与放行判定)
LOSS_GATE_BEAT_STEP_MIN = 5

# ── 盘中调档(D3-2 三道防护)────────────────────────────────────────────
#: 上调须 ≥2 项读数转强 · 每天最多上调一次 · 只升一档;下调随时(DEC-338 起上调不再卡钟点)
UPGRADE_MIN_REASONS = 2
UPGRADE_MAX_PER_DAY = 1
#: 🔴 DEC-330 B2:冰点次日锁当天已放行 ⇒ 空仓 → 防守这一档走快通道(不占当天那一次)·
#:   `gear_log` 条目带 `via = ICE_FAST_LANE_VIA`,`battle_plan.upgrades_today` 不数它
ICE_FAST_LANE_VIA = "ice_release"


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


@dataclass
class SignalResult:
    """一天(或盘中一刻)的环境档信号求值 · 读数缺 ⇒ 该信号 None(不计入命中数 · 不猜)."""

    loss_hits: dict[str, bool | None] = field(default_factory=dict)
    win_hits: dict[str, bool | None] = field(default_factory=dict)
    readings: dict[str, float | None] = field(default_factory=dict)
    #: 亏钱闸这一次用的门槛(派工单 E2-4 · 调用方传了滚动门槛才有 · 空 = 模块写死值)
    thresholds: dict[str, float] = field(default_factory=dict)

    @property
    def loss_n(self) -> int:
        return sum(1 for v in self.loss_hits.values() if v is True)

    @property
    def win_n(self) -> int:
        return sum(1 for v in self.win_hits.values() if v is True)

    @property
    def loss_missing(self) -> list[str]:
        return [k for k, v in self.loss_hits.items() if v is None]

    @property
    def quick_gate(self) -> bool:
        return self.loss_n >= QUICK_GATE_LOSS_MIN

    # rule:env.signals_5_6
    def loss_labels(self) -> list[str]:
        lab = {s.key: s.label for s in LOSS_SIGNALS}
        if self.thresholds:  # 派工单 E2-4:用了滚动门槛 ⇒ 标签印这一次真用的门槛(不印写死值骗人)
            lab.update(_rolling_loss_labels(self.thresholds))
        return [lab[k] for k, v in self.loss_hits.items() if v is True]

    # rule:env.signals_5_6
    def win_labels(self) -> list[str]:
        lab = {s.key: s.label for s in WIN_SIGNALS}
        return [lab[k] for k, v in self.win_hits.items() if v is True]


def loss_threshold_defaults() -> dict[str, float]:
    """亏钱闸六个门槛的写死值(键 = `rolling_thresholds.LOSS_GATE_KEYS` 的键 · 现读模块常量)."""
    return {
        "limit_down": float(LIMIT_DOWN_MIN),
        "premium_neg": float(PREMIUM_NEG_MAX),
        "big_loss": float(BIG_LOSS_MIN),
        "high_today": float(LEADER_DROP_MAX),
        "blowup_high": float(BLOWUP_LOSS_MIN),
        "breadth_low": float(UP_RATIO_MAX),
    }


def _rolling_loss_labels(th: Mapping[str, float]) -> dict[str, str]:
    """用了滚动门槛时亏钱信号的标签(印这一次的门槛值)."""
    return {
        "limit_down": f"跌停≥{th['limit_down']:g}",
        "premium_neg": f"昨停溢价<{th['premium_neg']:+.2f}",
        "high_loss": f"高位亏钱(大面≥{th['big_loss']:g} 或 昨高位均≤{th['high_today']:+.1f}%)",
        "blowup_high": f"炸板率≥{_pct2(th['blowup_high'])}%",
        "breadth_low": f"上涨占比<{_pct2(th['breadth_low'])}%",
    }


def _pct2(v: float) -> str:
    """占比门槛 ⇒ 百分数(两位小数 · 去尾零 · 当拍真门槛 22.24% 印 22.24 不印 22 · A2 / M024)."""
    return f"{float(v) * 100:.2f}".rstrip("0").rstrip(".")


#: 亏钱信号的比较方向(与 `LOSS_SIGNALS` 的 test 同向 · 只在传了门槛时用)
_LOSS_CMP: dict[str, Callable[[float, float], bool]] = {
    "limit_down": lambda v, t: v >= t,
    "premium_neg": lambda v, t: v < t,
    "blowup_high": lambda v, t: v >= t,
    "breadth_low": lambda v, t: v < t,
}


# rule:env.signals_5_6
def evaluate(
    readings: Mapping[str, Any], thresholds: Mapping[str, Any] | None = None
) -> SignalResult:
    """环境档信号求值(纯函数 · 夜里 / 盘中 / 回放共用 · **唯一判据**).

    `thresholds`(派工单 E2-4 · `rolling_thresholds.loss_thresholds` 的返回):亏钱闸六个门槛换成滚动值 —— 判法不变
    (同一组读数 · 同一比较方向),只换门槛;缺的键 / 读不到的值用写死值。不传 ⇒ 与原来逐位相同。"""
    th = loss_threshold_defaults()
    if thresholds:
        th.update(
            {k: float(x) for k, v in thresholds.items() if k in th and (x := _num(v)) is not None}
        )
    rd = {k: _num(readings.get(k)) for k in READING_KEYS}
    # 🔴 DEC-312 · 派生读数「高位亏钱」= 高位大面 ≥4 ∨ 昨日全部 ≥3 板票今日均值 ≤ −5%(两读数都缺 ⇒ None · 不猜)
    _bl, _ht = rd.get(K_BIG_LOSS), rd.get(K_HIGH_TODAY)
    if _bl is None and _ht is None:
        rd[K_HIGH_LOSS] = None
    else:
        rd[K_HIGH_LOSS] = (
            1.0
            if (_bl is not None and _bl >= th["big_loss"])
            or (_ht is not None and _ht <= th["high_today"])
            else 0.0
        )
    res = SignalResult(readings=rd, thresholds=dict(th) if thresholds else {})
    for s in LOSS_SIGNALS:
        v = rd.get(s.reading)
        if v is None:
            res.loss_hits[s.key] = None
        elif thresholds and s.key in _LOSS_CMP:
            res.loss_hits[s.key] = bool(_LOSS_CMP[s.key](v, th[s.key]))
        else:
            res.loss_hits[s.key] = bool(s.test(v))
    for s in WIN_SIGNALS:
        v = rd.get(s.reading)
        res.win_hits[s.key] = None if v is None else bool(s.test(v))
    return res


def slow_gear_from_means(loss5: float | None, win5: float | None) -> str | None:
    """近 5 日均值 → 机器档(纯函数 · 阈值见模块常量)· 均值缺 ⇒ None."""
    if loss5 is None or win5 is None:
        return None
    if loss5 >= FLAT_LOSS5_MIN:
        return "flat"
    if loss5 >= DEFENSIVE_LOSS5_MIN:
        return "defensive"
    if loss5 <= ATTACK_LOSS5_MAX and win5 >= ATTACK_WIN5_MIN:
        return "attack"
    return "normal"


def rolling_means(counts: Sequence[int]) -> float | None:
    """近 SLOW_WINDOW 日信号数均值(最少 SLOW_MIN_PERIODS 天 · 与回放 `rolling(5, min_periods=3)` 同口径)."""
    tail = list(counts)[-SLOW_WINDOW:]
    if len(tail) < SLOW_MIN_PERIODS:
        return None
    return sum(tail) / len(tail)


def slow_gear(
    loss_counts: Sequence[int], win_counts: Sequence[int]
) -> tuple[str | None, float | None, float | None]:
    """按日序列(升序 · 最后一个 = 当天)算慢档 · 返 (档, 亏钱 5 日均, 赚钱 5 日均)."""
    l5 = rolling_means(loss_counts)
    w5 = rolling_means(win_counts)
    return slow_gear_from_means(l5, w5), l5, w5


# rule:env.ice_repair_fast_lane
def is_repair_day(res: SignalResult) -> bool:
    """收盘修复读数(DEC-330 B2):亏钱信号 ≤ ICE_REPAIR_LOSS_MAX ∧ 赚钱信号 ≥ ICE_REPAIR_WIN_MIN ∧ 亏钱信号无缺(缺 ⇒ 不算 · 不猜)."""
    return (
        not res.loss_missing
        and res.loss_n <= ICE_REPAIR_LOSS_MAX
        and res.win_n >= ICE_REPAIR_WIN_MIN
    )


def _mean2(x: float | None) -> str:
    return "—" if x is None else f"{x:.2f}"


# rule:env.ice_repair_fast_lane
def ice_excluded_gear(
    results: Sequence[SignalResult],
) -> tuple[str | None, float | None, float | None, int]:
    """剔除冰点日(收盘快闸命中)后重算一档 · 返 (档 | None, 亏钱均, 赚钱均, 非冰点日数).

    非冰点日 < ICE_REPAIR_MIN_CLEAN_DAYS ⇒ 档与均值都给 None(不重算 · 一天的读数不定档)。
    阈值走同一个 `slow_gear_from_means`(不另立一套档位线)。
    """
    clean = [r for r in results if not r.quick_gate]
    n = len(clean)
    if n < ICE_REPAIR_MIN_CLEAN_DAYS:
        return None, None, None, n
    lm = sum(r.loss_n for r in clean) / n
    wm = sum(r.win_n for r in clean) / n
    return slow_gear_from_means(lm, wm), lm, wm, n


# rule:env.ice_repair_fast_lane
def ice_repair_floor(
    days: Sequence[Any], results: Sequence[SignalResult]
) -> tuple[str | None, str | None]:
    """冰点修复快通道(DEC-330 B2 · 2026-11-12 剔冰点日重算)· 按日序列(升序 · 最后一个 = 当天)·
    返 (机器锚下限 | None, 一句说明 | None).

    成立条件:近 SLOW_WINDOW 个数据日里有冰点日(收盘快闸命中)∧ **最后一个**冰点日之后出现过修复日(`is_repair_day`);
    当天自己亏钱信号有缺 ⇒ 不成立(冰点可能藏在缺的那一项里)。
    成立 ⇒ 下限 = max(ICE_REPAIR_FLOOR, min(剔冰点重算档 `ice_excluded_gear`, ICE_REPAIR_RECALC_CAP))· 非冰点日不足 ⇒
    只留防守地板;调用方再与原 5 日均值档取高(`build_daily_rows`)= 三者取高(原 5 日均本身进攻照旧进攻)。
    说明句写明冰点 · 修复日 · 重算档(被封顶时写「封顶正常」)· 原 5 日均档。
    """
    tail_r = list(results)[-SLOW_WINDOW:]
    tail_d = list(days)[-SLOW_WINDOW:]
    if not tail_r or tail_r[-1].loss_missing:
        return None, None
    ice = [i for i, r in enumerate(tail_r) if r.quick_gate]
    if not ice:
        return None, None
    last_ice = ice[-1]
    rep = next((i for i in range(last_ice + 1, len(tail_r)) if is_repair_day(tail_r[i])), None)
    if rep is None:
        return None, None
    ice_s = " · ".join(f"{tail_d[i]}(亏钱 {tail_r[i].loss_n})" for i in ice)
    r = tail_r[rep]
    ex_g, ex_l, ex_w, n_clean = ice_excluded_gear(tail_r)
    capped = (
        ICE_REPAIR_RECALC_CAP
        if ex_g is not None and gear_distance(ICE_REPAIR_RECALC_CAP, ex_g) > 0
        else ex_g
    )
    floor = gear_max(ICE_REPAIR_FLOOR, capped)
    slow_g, l5, w5 = slow_gear([x.loss_n for x in tail_r], [x.win_n for x in tail_r])
    slow = slow_g or "normal"  # 与 `build_daily_rows` 同:窗口不足 SLOW_MIN_PERIODS 按正常
    orig = f"原 5 日均 = {gear_label(slow)}(亏钱均 {_mean2(l5)} · 赚钱均 {_mean2(w5)})"
    if ex_g is None:
        regear = f"窗口里非冰点日只 {n_clean} 天(< {ICE_REPAIR_MIN_CLEAN_DAYS})不重算,只留{gear_label(ICE_REPAIR_FLOOR)}地板"
    else:
        regear = (
            f"均值剔除冰点日重算 = {gear_label(ex_g)}(非冰点日 {n_clean} 天 · 亏钱均 {_mean2(ex_l)} · "
            f"赚钱均 {_mean2(ex_w)})"
            + (f",重算档{gear_label(ex_g)}封顶{gear_label(capped)}" if capped != ex_g else "")
        )
    return floor, (
        f"冰点 {ice_s} 已被 {tail_d[rep]} 修复(亏钱 {r.loss_n} · 赚钱 {r.win_n}),之后无新冰点 ⇒ "
        f"{regear};{orig} ⇒ 机器锚 = {gear_label(gear_max(slow, floor))}"
        f"(原 5 日均档 · {gear_label(ICE_REPAIR_FLOOR)}地板 · 剔冰点重算档〔最高{gear_label(ICE_REPAIR_RECALC_CAP)}〕"
        "三者取高 · DEC-330 B2)"
    )


def gear_max(a: str, b: str | None) -> str:
    """两档取强(b 缺 ⇒ a)."""
    if b is None:
        return a
    return a if GEAR_ORDER.index(a) >= GEAR_ORDER.index(b) else b


def gear_label(gear: str | None) -> str:
    return GEAR_LABELS.get(str(gear or ""), "—")


def gear_cap(gear: str | None) -> float | None:
    return GEAR_CAP_PCT.get(str(gear or ""))


def gear_step(gear: str, step: int) -> str:
    """档位按 GEAR_ORDER 移 step 档(±)· 到头不再动."""
    i = GEAR_ORDER.index(gear)
    return GEAR_ORDER[max(0, min(len(GEAR_ORDER) - 1, i + step))]


def gear_distance(a: str, b: str) -> int:
    """b 比 a 强几档(负 = 弱)."""
    return GEAR_ORDER.index(b) - GEAR_ORDER.index(a)


def night_gear_violation(
    machine_gear: str | None, ai_gear: str, reasons: Iterable[str]
) -> str | None:
    """夜里 AI 定档的约束(R1「AI 可在机器档上上下调一档,必须写 ≥2 条读数理由」)· 返拒收原因或 None.

    🔴 2026-10-14 用户拍(略)(W1-E 评审 L3):要写理由的两条路(机器锚缺 · 调档)与盘中改档**同一把尺** ——
    每条理由须含数字或时点(`reading_text.reasons_without_digit`);AI 档 = 机器档(d == 0)时理由可空,不核内容。
    """
    if ai_gear not in GEAR_LABELS:
        return f"档位 {ai_gear!r} 非法(合法 {sorted(GEAR_LABELS)})"
    rs = [str(r).strip() for r in reasons if str(r).strip()]
    if machine_gear is None:
        # 机器锚缺(market_panorama 未跑)⇒ AI 定档照收,但必须写理由(不猜机器档)
        if len(rs) < UPGRADE_MIN_REASONS:
            return f"机器锚缺 ⇒ AI 定档必须写 ≥{UPGRADE_MIN_REASONS} 条读数理由"
        return _reasons_content_violation(rs)
    d = gear_distance(machine_gear, ai_gear)
    if abs(d) > 1:
        return (
            f"AI 只能在机器档上上下调一档:机器档 {gear_label(machine_gear)} → 传入 {gear_label(ai_gear)}"
            f"(差 {d:+d} 档 · DEC-283 R1)"
        )
    if d != 0:
        if len(rs) < UPGRADE_MIN_REASONS:
            return f"调档(机器档 {gear_label(machine_gear)} → {gear_label(ai_gear)})必须写 ≥{UPGRADE_MIN_REASONS} 条读数理由"
        return _reasons_content_violation(rs)
    return None


# rule:env.ice_repair_fast_lane
def ice_fast_lane_step(current: str, target: str, ice_released: bool) -> bool:
    """这次上调是不是冰点修复快通道那一档(DEC-330 B2):开盘锁当天已放行(市场亏钱闸 · `env.loss_gate`)∧ 空仓 → 防守."""
    return bool(ice_released) and current == "flat" and target == ICE_REPAIR_FLOOR


# rule:env.ice_repair_fast_lane
def intraday_change_violation(
    *,
    current: str,
    target: str,
    reasons: Iterable[str],
    hhmm: str,
    upgrades_today: int,
    week_stop_active: bool,
    ice_released: bool = False,
    fast_lane_used: bool = False,
) -> str | None:
    """盘中改档三道防护(D3-2 · 施工防护 Claude 定 · 用户可否)· 返拒收原因或 None.

    - 下调随时(任何时刻 · 任意档数 · 仍须写 ≥1 条理由)
    - 上调:≥2 项读数转强 ∧ 当天第一次 ∧ 只升一档 ∧ 周停手线未触发(K9 降档后当周不许上调)·
      🔴 DEC-338(设计稿 §14.7 第 13 条):原「10:00 之后」那一条删 —— 钟点不是底线;`hhmm` 入参只为调用方签名留着,不参与判定
    - 🔴 DEC-330 B2:开盘锁当天已放行(`ice_released` · 市场亏钱闸相邻两拍亏钱信号 0 个 · `env.loss_gate`)∧ 空仓 → 防守 ⇒ 不受
      「当天第一次」这一条(其余照核:≥2 条读数 · 一档 · 周停手线);这一步也不占当天那一次(`gear_log.via` · `upgrades_today` 不数)
    - 🔴 W1-E E.11(2026-10-14 · REVIEW-W1-C §5 不一致 2):理由**每条**须含数字或时点(`reading_text.reasons_without_digit` ·
      与执行官四样读数同一把尺)—— 此前只数条数,「强」「好」两条就能抬一档;上下调都核(下调的那一条也得是读数)
    """
    if target not in GEAR_LABELS or current not in GEAR_LABELS:
        return f"档位非法 current={current!r} target={target!r}"
    d = gear_distance(current, target)
    rs = [r for r in reasons if str(r).strip()]
    if d == 0:
        return "目标档与当前档相同"
    if d < 0:
        if not rs:
            return "下调也必须写理由(≥1 条读数)"
        return _reasons_content_violation(rs)
    if week_stop_active:
        return "本周停手线已触发(周累计 −12% ⇒ 下调一档到周末)⇒ 当周不许上调(DEC-283 K9)"
    if d > 1:
        return f"盘中上调一次只许一档(当前 {gear_label(current)} → {gear_label(target)} 差 {d} 档)"
    # 合入评审第二轮 LOW:快通道一天只走一次(下调回空仓再走一次 ⇒ 按常规升档核)
    if not fast_lane_used and ice_fast_lane_step(current, target, ice_released):
        if len(rs) < UPGRADE_MIN_REASONS:
            return f"冰点修复快通道上调(空仓 → 防守)也须 ≥{UPGRADE_MIN_REASONS} 项读数转强(收到 {len(rs)} 条 · DEC-330 B2)"
        return _reasons_content_violation(rs)
    if upgrades_today >= UPGRADE_MAX_PER_DAY:
        return f"当天已上调 {upgrades_today} 次(上限 {UPGRADE_MAX_PER_DAY} · D3-2 防护)"
    if len(rs) < UPGRADE_MIN_REASONS:
        return f"上调须 ≥{UPGRADE_MIN_REASONS} 项读数转强(收到 {len(rs)} 条 · D3-2 防护)"
    return _reasons_content_violation(rs)


def _reasons_content_violation(rs: list[str]) -> str | None:
    """改档理由的内容核(W1-E E.11):每条须含数字或时点 · 返拒收原因或 None."""
    from src.core.reading_text import reasons_without_digit

    bad = reasons_without_digit(rs)
    if not bad:
        return None
    shown = " / ".join(f"「{b[:30]}」" for b in bad[:3])
    return (
        f"改档理由每条须含数字或时点(收到不带数字的 {len(bad)} 条:{shown})—— 「强」「好」不是读数,"
        "写成「涨停 95 家」「09:41 昨停溢价 +3.4%」这种带数的句子(W1-E E.11 · 与执行官四样读数同一把尺)"
    )


# rule:env.signals_5_6
@dataclass(frozen=True)
class GateBeat:
    """市场亏钱闸的一拍(读数作业 5 分钟一拍 · 09:31 / 09:33 开盘轮不算拍).

    `at` = 拍的名义时刻(读数作业 fire 时刻截到分钟 = 读数行 `data_layer.ts`)· `hits` = 五个亏钱信号逐项命中
    (`SignalResult.loss_hits` · 某项 None = 那一项读数缺)· `readings` 只为留痕 / 卡面(不参与判)。
    """

    at: datetime
    hits: Mapping[str, bool | None] | None
    readings: Mapping[str, Any] | None = None
    #: 🔴 全盘复盘 12-03 · A2:这一拍真用的滚动门槛(读数作业 `env_live.thresholds`)· 给了 ⇒ 说明行印它(不印写死数)
    thresholds: Mapping[str, Any] | None = None

    @property
    def missing(self) -> list[str]:
        """缺读数的亏钱信号键(`hits` 整个缺 ⇒ 五项都算缺)."""
        h = self.hits or {}
        return [s.key for s in LOSS_SIGNALS if h.get(s.key) is None]

    @property
    def loss_n(self) -> int:
        h = self.hits or {}
        return sum(1 for s in LOSS_SIGNALS if h.get(s.key) is True)


#: 亏钱信号的名字(不带门槛数 · 门槛另印这一拍真用的值 · 全盘复盘 12-03 · A2 / M024:不印写死数)
LOSS_NAMES: dict[str, str] = {
    "limit_down": "跌停",
    "premium_neg": "昨停溢价",
    "high_loss": "高位亏钱",
    "blowup_high": "炸板率",
    "breadth_low": "上涨占比",
}


def count_text(hits: Mapping[str, bool | None] | None) -> str:
    """亮几个(纯函数 · 缺的不按 0 计 · A2 / M047):「x / 5」· 有缺 ⇒「x / 5(缺 y)」."""
    h = hits or {}
    n = sum(1 for k in LOSS_NAMES if h.get(k) is True)
    miss = sum(1 for k in LOSS_NAMES if h.get(k) is None)
    return f"{n} / {len(LOSS_NAMES)}" + (f"(缺 {miss})" if miss else "")


def two_counts(
    readings: Mapping[str, Any] | None,
    *,
    rolling_hits: Mapping[str, bool | None] | None = None,
    thresholds: Mapping[str, Any] | None = None,
) -> str:
    """市场卡 / 盘中亏钱闸说明行的两种计数(纯函数 · 全盘复盘 12-03 · A2 / M025):起步值下亮几个 · 滚动值下亮几个
    (让「最近一直在亏所以滚动门槛下不亮」看得见)。`rolling_hits` 给了 ⇒ 滚动那一半照它(那一拍真判的);否则按 `thresholds` 现算。"""
    if not readings:
        return "起步值下亮 缺 · 滚动值下亮 " + (count_text(rolling_hits) if rolling_hits else "缺")
    start = evaluate(readings).loss_hits
    if rolling_hits is None and thresholds:
        rolling_hits = evaluate(readings, thresholds).loss_hits
    roll = count_text(rolling_hits) if rolling_hits is not None else "—(这一拍没有滚动门槛)"
    return f"起步值下亮 {count_text(start)} · 滚动值下亮 {roll}"


# rule:env.signals_5_6
def _beat_line(b: GateBeat) -> str:
    """一拍一句人话:时刻 · 亏钱信号 n/5(亮了哪几项)· 缺哪几项 · 这一拍真用的门槛(有才印 · 不印写死数 · M024)·
    起步值 / 滚动值两种计数(M025)."""
    lab = dict(LOSS_NAMES)
    th = dict(b.thresholds or {})
    if th:
        lab.update(_rolling_loss_labels({**loss_threshold_defaults(), **th}))
    lit = [lab[s.key] for s in LOSS_SIGNALS if (b.hits or {}).get(s.key) is True]
    miss = [LOSS_NAMES[k] for k in b.missing]
    return (
        f"{b.at:%H:%M} 亏钱信号 {b.loss_n}/{len(LOSS_SIGNALS)}"
        + (f"({' · '.join(lit)})" if lit else "")
        + (f" · 读数缺 {' · '.join(miss)}" if miss else "")
        + (
            " · 当拍门槛 "
            + " · ".join(_rolling_loss_labels({**loss_threshold_defaults(), **th}).values())
            if th
            else ""
        )
        + (f" · {two_counts(b.readings, rolling_hits=b.hits)}" if b.readings else "")
    )


def _gate_val(key: str, v: Any) -> str:
    x = _num(v)
    if x is None:
        return "缺"
    if key == K_PREMIUM:
        return f"{x:+.2f}%"
    if key in (K_BLOWUP, K_UP_RATIO):
        return f"{x:.1%}"
    if key == K_HIGH_LOSS:
        return "是" if x >= 1.0 else "否"
    return f"{x:g}"


# rule:env.signals_5_6
def gate_lines(b: GateBeat) -> list[str]:
    """一拍的五个亏钱信号逐项一句(卡面 · 纯函数):标签 · 读数 · 亮 / 不亮 / 读数缺."""
    rd, h = b.readings or {}, b.hits or {}
    out: list[str] = []
    for s in LOSS_SIGNALS:
        hit = h.get(s.key)
        st = "亮" if hit is True else ("不亮" if hit is False else "读数缺")
        extra = ""
        if s.reading == K_HIGH_LOSS:
            extra = (
                f"(高位大面 {_gate_val(K_BIG_LOSS, rd.get(K_BIG_LOSS))} 只 · "
                f"昨高位今日均 {_gate_val(K_PREMIUM, rd.get(K_HIGH_TODAY))})"
            )
        if s.reading == K_HIGH_LOSS and hit is not None:
            # 台账 #1353:「高位亏钱」是 `evaluate` 算出来的派生读数,那一拍存下来的原始读数字典里没有这个键;
            # 判定算得出(hit 非空)时卡面印判定值,不许印「缺」(否则读卡的人会以为闸在缺数据时放行了)
            val = "是" if hit else "否"
        else:
            val = _gate_val(s.reading, rd.get(s.reading))
        out.append(f"{s.label}:{val}{extra} ⇒ {st}")
    return out


# rule:env.loss_gate
def loss_gate_release_ok(beats: Sequence[GateBeat]) -> tuple[bool, list[str]]:
    """市场亏钱闸锁着时能不能放(纯函数 · 2026-11-16 R1)· `beats` 新 → 旧(第一个 = 本拍)· 返 (放不放, 说明行).

    放 ⇔ 本拍名义时刻在 LOSS_GATE_BEAT_STEP_MIN 分钟节拍上(补跑 / 手工拍不参与)∧ 最近 LOSS_GATE_RELEASE_BEATS 拍都在 ∧
    相邻两拍名义时刻相隔 LOSS_GATE_BEAT_MIN_GAP_MIN ~ LOSS_GATE_BEAT_MAX_GAP_MIN 分钟(中间缺拍 / 跨午休 / 近邻重跑行 ⇒ 不相邻)
    ∧ 每拍五项读数都读到 ∧ 每拍亏钱信号 ≤ LOSS_GATE_RELEASE_LOSS_MAX。任一不满足 ⇒ 不放(安全侧 · 锁照旧),说明行写清哪一条。
    """
    bs = list(beats)[:LOSS_GATE_RELEASE_BEATS]
    notes = [_beat_line(b) for b in bs]
    if bs and bs[0].at.minute % LOSS_GATE_BEAT_STEP_MIN:
        notes.append(
            f"本拍名义时刻 {bs[0].at:%H:%M} 不在 {LOSS_GATE_BEAT_STEP_MIN} 分钟节拍上(补跑 / 手工拍)⇒ 不参与放行判定(✗ 不放)"
        )
        return False, notes
    if len(bs) < LOSS_GATE_RELEASE_BEATS:
        notes.append(
            f"只有 {len(bs)} 拍(✗ 须相邻 {LOSS_GATE_RELEASE_BEATS} 拍 · 09:35 是第一拍 ⇒ 最早 09:40 放)"
        )
        return False, notes
    ok = True
    for newer, older in zip(bs, bs[1:], strict=False):
        gap = (newer.at - older.at).total_seconds() / 60.0
        if not LOSS_GATE_BEAT_MIN_GAP_MIN <= gap <= LOSS_GATE_BEAT_MAX_GAP_MIN:
            ok = False
            notes.append(
                f"{older.at:%H:%M} → {newer.at:%H:%M} 隔 {gap:g} 分钟(✗ 两拍不相邻 · 须 {LOSS_GATE_BEAT_MIN_GAP_MIN:g} ~ "
                f"{LOSS_GATE_BEAT_MAX_GAP_MIN:g} 分钟 · 中间缺拍 / 跨午休 / 近邻重跑行)"
            )
    if any(b.missing for b in bs):
        ok = False
        notes.append("有一拍读数缺(✗ 五项都读到才算 0 个)")
    if any(b.loss_n > LOSS_GATE_RELEASE_LOSS_MAX for b in bs):
        ok = False
        notes.append(f"有一拍亏钱信号 > {LOSS_GATE_RELEASE_LOSS_MAX}(✗ 须每拍都是 0 个)")
    if ok:
        notes.append(f"相邻 {LOSS_GATE_RELEASE_BEATS} 拍亏钱信号都是 0 个、五项读数都读到(✓ 放)")
    return ok, notes


#: 闸这一拍怎么走(`loss_gate_step` 的返回)· 锁上 / 放 / 不动
GATE_LOCK = "lock"
GATE_RELEASE = "release"


# rule:env.loss_gate
def loss_gate_step(
    *, locked_before: bool, beats: Sequence[GateBeat]
) -> tuple[str | None, list[str]]:
    """市场亏钱闸这一拍的状态转移(纯函数 · 2026-11-16 R1)· 返 (GATE_LOCK / GATE_RELEASE / None, 说明行).

    `locked_before` = 本拍之前锁没锁(开盘锁未放 ∨ 盘中锁存未解)· `beats` 新 → 旧(第一个 = 本拍)。
    - 没锁 ∧ 本拍亏钱信号 ≥ QUICK_GATE_LOSS_MIN ⇒ GATE_LOCK(锁存本身由读数作业 `upsert_intraday` 写 · 这里只决定推不推卡)
    - 锁着 ∧ `loss_gate_release_ok` ⇒ GATE_RELEASE
    - 其余(没锁 1 ~ 2 个 · 锁着没到放的条件 · 锁着又 ≥3)⇒ None(不动)
    """
    if not beats:
        return None, ["本拍没有读数(不动)"]
    cur = beats[0]
    if not locked_before:
        if cur.loss_n >= QUICK_GATE_LOSS_MIN:
            return GATE_LOCK, [
                _beat_line(cur) + f"(≥ {QUICK_GATE_LOSS_MIN} ⇒ 锁上)",
            ]
        return None, [_beat_line(cur) + f"(没锁 · < {QUICK_GATE_LOSS_MIN} 不动)"]
    ok, notes = loss_gate_release_ok(beats)
    return (GATE_RELEASE if ok else None), notes


# rule:env.signals_5_6
def describe(res: SignalResult) -> str:
    """一行人话(卡面 / 证据包 / 就绪包共用)."""
    loss = " · ".join(res.loss_labels()) or "无"
    win = " · ".join(res.win_labels()) or "无"
    miss = f" · 读数缺 {len(res.loss_missing)} 项" if res.loss_missing else ""
    roll = "(滚动门槛)" if res.thresholds else ""
    return (
        f"亏钱信号{roll} {res.loss_n}/{len(LOSS_SIGNALS)}({loss})· "
        f"赚钱信号 {res.win_n}/{len(WIN_SIGNALS)}({win}){miss}"
        + (f" · {two_counts(res.readings, rolling_hits=res.loss_hits)}" if res.thresholds else "")
    )


__all__ = [
    "GEAR_CAP_PCT",
    "GEAR_LABELS",
    "GEAR_NEW_OPEN_MAX",
    "GEAR_ORDER",
    "ICE_FAST_LANE_VIA",
    "ICE_REPAIR_FLOOR",
    "LOSS_SIGNALS",
    "GATE_LOCK",
    "GATE_RELEASE",
    "GateBeat",
    "LOSS_NAMES",
    "count_text",
    "two_counts",
    "LOSS_GATE_BEAT_MAX_GAP_MIN",
    "LOSS_GATE_BEAT_MIN_GAP_MIN",
    "LOSS_GATE_BEAT_STEP_MIN",
    "LOSS_GATE_RELEASE_BEATS",
    "LOSS_GATE_RELEASE_LOSS_MAX",
    "QUICK_GATE_LOSS_MIN",
    "READING_KEYS",
    "SignalResult",
    "WIN_SIGNALS",
    "describe",
    "evaluate",
    "gear_cap",
    "gear_distance",
    "gear_label",
    "gear_max",
    "gate_lines",
    "gear_step",
    "ice_fast_lane_step",
    "ice_excluded_gear",
    "ice_repair_floor",
    "intraday_change_violation",
    "is_repair_day",
    "loss_gate_release_ok",
    "loss_gate_step",
    "night_gear_violation",
    "rolling_means",
    "slow_gear",
    "slow_gear_from_means",
]
