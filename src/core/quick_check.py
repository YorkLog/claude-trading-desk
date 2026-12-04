"""快核 —— 每条指令到人之前的本地 0-LLM 机械核对(DEC-283 K3 · R6 · R7 · R10 · 2026-10-11用户拍板)· 纯函数.

## 它在哪三处被调用(同一个函数 · 测试钉住三处都用它)

1. `record_decision`:盘中执行官(作战台上午场 / 下午场)的指令落库前 —— 不过 ⇒ AI 的指令拒收
2. `record_trade_plan`:盘中 / 作战台产的买单落库前 —— AI 声音不过 ⇒ 拒收;`user_adhoc`(用户当场拍板)不过 ⇒
   回执列出超了哪条,要 `floor_override_confirmed=true` 才落(R10 · 底线管 AI 与系统,不拦人)
3. 0-LLM 到价提示卡(到价交执行官 90 秒无裁定 ⇒ 不成交 · 推提示卡 · DEC-332 §5.2):卡上印快核一行(不拦卡 · 红线 9 不静默)

## 硬原则(交接件 S2 · 报告 06 #9)

- **底线只约束买入侧**(新开仓 / 加仓 / 做T 先买那条腿);**对卖出一律不拦**(R6),卖出只给提示(T+1 · 申报规则);
  `record_execution`(成交回报)永不经快核。
- **未知态 = 买入侧拒、卖出侧放**:取不到数据不许静默放行买入。
- **期望值从交易所规则推,不从实现推**:科创板买入 ≥200 股、可 1 股递增 · 主板 / 创业板 100 股整数倍 ·
  北交所买入 ≥100 股、可 1 股递增 · 申报价须在当日涨跌停价之间(价以实时口 `upperLimit` / `downLimit` 为准 ·
  口报缺 ⇒ 按板幅推算兜底 `derive_limit_prices` · 推不出 ⇒ 未知态买入侧拒 · 口报与推算差 >1 分钱只提示 ·
  新股上市前 5 个交易日无涨跌幅限制)· 卖出零股只能一次卖完。

## 底线清单(每条一个开关 `config/desk_guards.yaml` · 应急用,不是回滚路径)

申报规则 · 涨跌停可成交(封死 = 价在涨停且板上没有卖单 · 成员表回封窗里〔不含秒级回封〕可挂涨停价 · 首封带卖单可买)·
单只上限(权益 25% 与该票 20 日日均成交额 2% 取小 · DEC-341)· 持仓只数上限(ceil(档位 ÷ 全部持仓的实际平均仓位)夹 4 ~ 10 · 按成交后不同代码数)·
环境档上限(**= 总仓位上限 · 全部持仓 + 在途买入 + 本单** · DEC-332 §5.3)· 空仓档不开新仓 ·
市场亏钱闸两把锁 · 当日 −5% 停手线 · 亏损仓不加 · 止损必须在位 · 所认对象派发确认(DEC-341 · 待分流 / 读不到是必答读数:五行第 ① 行 ≥2 条 · `desk_floors.object_state`)·
做T 先买腿(超 25% ⇒ 只许先卖后买)· 机器以损定仓上限(风险预算 ÷ 止损宽度 · 用几成归执行官 · 一手 > 上限 ⇒ 装不下)。
周停手线(本周 −12%)在**有效档**里体现(下调一档),不单列。DEC-338 起快核不再问「在不在夜里的名单里」(规则键 `desk.full_discretion`)。

## 现金不是底线(DEC-296 · 2026-10-19用户拍板)

「能不能买」是系统建议,「买不买得下」是用户的事 —— 两个独立问题。现金不足 / 现金取不到**不拦**买入指令:
照推,指令卡单独一行印缺口(`facts.cash_gap` · 算式与执行卡现金行同一份 `src/core/cash_gap.py`);先卖哪只由执行官在
指令里写(判断归 LLM · 0-LLM 快核不选卖哪只)。与 DEC-215 D-1「超现金线不拦任何一张」(扳机执行卡)对齐 ——
此前快核把现金当底线拒收,同一件事在两条路上判法相反。

## 全系统仓(DEC-332 §5.3 · 2026-11-11用户拍板(略))

**环境档 = 顺势账的预算表**(DEC-341 · 规则 `env.gear_system_new_only`):顺势账的买入要过「全部持仓市值 + 在途买入指令 + 本单 ≤ 环境档」
(全部持仓都算进分子 · 换仓买腿豁免照旧);逆向账与事件账不受环境档约束、只受程序底线;持仓只数上限 **数全部持仓**(三本账都算)。按持仓来源拆分环境档的那一套(DEC-287 H-2 · 常量 `SYSTEM_NEW_CAP` 已显式退役)不再存在
与 L-9 的「来源区分名额」整套退役(`constant_registry` quick_check.SYSTEM_NEW_CAP 显式退役);持仓来源标签
`v_holding_origin` 只留作历史标签,快核不再读它 —— DEC-215 §1.4「kill / guard 对 origin 盲」在本条底线上恢复。

⚠️ DEC-283 钦定(2026-10-11)· DEC-287 H-2 / L-9(2026-10-13)被 DEC-332 §5.3(2026-11-11)取代 · 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md §2 / §2.2 ·
docs/decisions/DEC-287-system-review-rulings-list-legs-court-scope-desk-discretion-gates-compute-routing-2026-10-13.md §1 H
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

from src.analytics import env_gear as eg
from src.analytics.position_sizing import (
    SINGLE_CAP,
    SINGLE_CAP_ADV_PCT,
    max_holdings_actual,
    share_cap,
    single_cap_pct,
)
from src.core import board_rules
from src.core.book_basis import BOOK_CN as _BOOK_CN
from src.core.book_basis import BOOK_TREND
from src.core.book_basis import BOOKS as _BOOKS
from src.core.cash_gap import cash_gap as _cash_gap
from src.core.liquidity_share import liquidity_share as _liquidity_share

# 🪦 DEC-341 · 持仓只数上限动态算(12-03 B-6 起 `position_sizing.max_holdings_actual` · ceil(档位 ÷ 实际平均仓位)夹在 4 ~ 10 ·
#    规则 `sizing.holdings_count_dynamic`)· 原下限别名 `MAX_HOLDINGS`(= `MAX_HOLDINGS_MIN`)0 处读 ⇒ DEC-342 死件确认删(12-03)
#: 单只上限的权益那一半(唯一一份在 `position_sizing.SINGLE_CAP` · 这里只是引用)· 每只票另与 20 日日均成交额 × 2% 取小
#:   (`position_sizing.single_cap_pct` · 规则 `sizing.single_cap`)
#: 🔴 D3-3 / K9 · 当日权益 −5% ⇒ 停新开仓、不加仓(DEC-314 A-4)· 按实时权益判、回到线内即恢复(DEC-320 F · 不锁存)
#: 🔴 DEC-341 · 所认对象待分流 / 状态读不到时,五行第 ① 行至少要几条读数(多答一条「分流往哪边走」· 规则 `phase.line_state`)
OBJECT_PENDING_MIN_READINGS = 2
DISTRIBUTION_DEFAULT_BLOCK_KINDS: tuple[str, ...] = ("reason", "cluster")
DISTRIBUTION_MUST_ANSWER_KINDS: tuple[str, ...] = ("board",)
#: 板块派发确认那一格的人话(快核回执 · 写口拒绝句 · 叫醒事件行同一句)
BOARD_DISTRIBUTION_MUST_READING = "板块派发确认 · 必答读数"
DAY_STOP_PCT = -0.05
#: 🔴 D3-3 / K9 · 本周累计 −12% ⇒ 有效档下调一档到周末
WEEK_STOP_PCT = -0.12
#: 价位容差(元 · 最小变动 0.01)
_EPS = 0.005
#: 口报涨跌停价与按板幅推算的价差超过它(元 · 1 分钱)⇒ 只记 warning 不拦(以口报为准)
LIMIT_XCHECK_TOL = 0.01

Side = Literal["buy", "sell"]
Purpose = Literal["new", "add", "t_buy", "sell", "t_sell"]
Voice = Literal["ai", "system", "owner", "card"]

#: 所有底线的键(开关表与测试共用 · 新增一条底线 = 这里加一个键)
#: 🔴 DEC-296:`cash` 已不是底线(现金缺口只印不拦)⇒ 不在开关表里;提示键仍叫 `cash`
FLOOR_KEYS: tuple[str, ...] = (
    "lot_rule",
    "price_band",
    "limit_sealed",
    "single_cap",
    "max_holdings",
    "gear_cap",
    "gear_new_open",
    "quick_gate",
    "ice_lock",
    "day_stop",
    "no_add_on_loss",
    "stop_in_place",
    "leader_break",
    "same_line",
    "t_buy_first",
    "t_exit_holding",
    "risk_sizing",
    "data_unknown",
)


def board_of(code: str) -> str:
    """板块(申报规则用)· star 科创板 / gem 创业板 / bse 北交所 / main 主板."""
    c = str(code or "")
    if c.startswith(("688", "689")):
        return "star"
    if c.startswith(("300", "301", "302")):
        return "gem"
    if c.startswith(("8", "4", "92")):
        return "bse"
    return "main"


def distribution_must_answer(object_key: str | None) -> bool:
    """这个对象的派发确认是不是**必答读数**(不拦)⇒ 对象键的类别 ∈ `DISTRIBUTION_MUST_ANSWER_KINDS`(板块)(纯函数 · 12-03 B-14).

    其余类别(题材簇 · 原因词线)与认不出类别的键(None / 没有前缀)⇒ False = 照旧默认拦(读不出类别按严的算)。"""
    k = str(object_key or "").strip()
    if ":" not in k:
        return False
    return k.split(":", 1)[0] in DISTRIBUTION_MUST_ANSWER_KINDS


def lot_violation(
    code: str, shares: int | None, *, side: Side, held_shares: int | None = None
) -> str | None:
    """申报数量规则(交易所规则 · 纯函数)· 返违规说明或 None.

    买:科创板 ≥200 股、1 股递增 · 北交所 ≥100 股、1 股递增 · 主板 / 创业板 100 股整数倍。
    卖:同上;**余额不足一个申报单位时须一次卖完**(零股只能全卖)。
    """
    if shares is None:
        return "股数缺"
    if shares <= 0:
        return f"股数 {shares} ≤ 0"
    b = board_of(code)
    if side == "buy":
        if b == "star":
            return None if shares >= 200 else f"科创板买入须 ≥200 股(收到 {shares})"
        if b == "bse":
            return None if shares >= 100 else f"北交所买入须 ≥100 股(收到 {shares})"
        return None if shares % 100 == 0 else f"主板 / 创业板买入须 100 股整数倍(收到 {shares})"
    held = held_shares or 0
    if b == "star":
        if shares >= 200 or shares == held:
            return None
        return f"科创板卖出须 ≥200 股或一次卖完余额(收到 {shares} · 持 {held})"
    if b == "bse":
        if shares >= 100 or shares == held:
            return None
        return f"北交所卖出须 ≥100 股或一次卖完余额(收到 {shares} · 持 {held})"
    if shares % 100 == 0 or shares == held:
        return None
    return f"主板 / 创业板卖出须 100 股整数倍,零股须一次卖完(收到 {shares} · 持 {held})"


def derive_limit_prices(
    code: str,
    pre_close: float | None,
    name: str | None = None,
    *,
    on: date | None = None,
    list_date: date | None = None,
) -> tuple[float, float] | None:
    """按板幅推当日涨跌停价(交易所规则 · 纯函数)· **只作口报价缺失时的兜底与交叉核**,不替代口报价.

    幅度取 `src/core/board_rules.limit_pct`(板幅单一真相:主板 10% · 创业板 / 科创板 20% · 北交所 30%),
    价 = 昨收 × (1 ± 幅度) 四舍五入到分(交易所计价口径)。认不出板 / 昨收缺 ⇒ None(不猜)。

    简称(`name` · 行情口报带就传)交给 `board_rules` 按生效日期判 ST:主板风险警示股 2026-07-06 起 ±10%
    (与主板一致 ·用户2026-10-12 拍板按生效日期分段),**未股改**(S*ST / SST)仍 ±5%;不传简称 = 按板幅推。
    新股前 5 日不设涨跌幅由调用方(`ctx.listed_days`)判,本函数不管 —— 除非传了 `list_date`(交给 `board_rules` 判窗口 ·
    窗口内返 None = 那天没有涨跌停价);`on` = 算哪一天的幅度(默认北京今天 · 夜里给服务日算时传服务日 · 2026-11-16 R5)。
    """
    pct = board_rules.limit_pct(code, name, on, list_date=list_date)
    if pct is None or pct == board_rules.NO_LIMIT or pre_close is None or pre_close <= 0:
        return None
    try:
        pc = Decimal(str(pre_close))
        p = Decimal(str(pct))
    except InvalidOperation:
        return None
    cent = Decimal("0.01")
    up = (pc * (1 + p)).quantize(cent, rounding=ROUND_HALF_UP)
    down = (pc * (1 - p)).quantize(cent, rounding=ROUND_HALF_UP)
    return float(up), float(max(down, cent))


def resolve_limit_band(
    code: str, q: dict[str, Any] | None, *, new_stock: bool
) -> tuple[float | None, float | None, str, list[str]]:
    """快核用的涨跌停价 · 返 (涨停, 跌停, 来源, 提示行)(纯函数).

    来源:`quote` 口报(权威)· `derived` 口报缺 ⇒ 按板幅推算兜底 · `new_stock` 新股前 5 日无涨跌幅 ·
    `unknown` 口报缺且推不出(⇒ 买入侧按未知态拒)。口报与推算差 > 1 分钱 ⇒ 提示行(只提示 · 以口报为准)。
    """
    q = q or {}
    up_q, down_q = _f(q.get("limit_up")), _f(q.get("limit_down"))
    if new_stock:
        return up_q, down_q, "new_stock", []
    derived = derive_limit_prices(code, _f(q.get("pre_close")), q.get("name"))
    notes: list[str] = []
    if up_q is not None and down_q is not None:
        if derived is not None:
            du, dd = derived
            if (
                abs(up_q - du) > LIMIT_XCHECK_TOL + 1e-9
                or abs(down_q - dd) > LIMIT_XCHECK_TOL + 1e-9
            ):
                notes.append(
                    f"口报涨跌停 {up_q} / {down_q} 与按板幅推算 {du} / {dd} 差 >1 分钱(以口报为准 · 只提示)"
                )
        return up_q, down_q, "quote", notes
    up = up_q if up_q is not None else (derived[0] if derived else None)
    down = down_q if down_q is not None else (derived[1] if derived else None)
    if up is None or down is None:
        return up, down, "unknown", notes
    notes.append(
        f"实时口没给涨跌停价 ⇒ 按板幅推算兜底 涨停 {up} / 跌停 {down}(昨收 {q.get('pre_close')})"
    )
    return up, down, "derived", notes


def min_buy_lot(code: str) -> int:
    """买入最小申报单位(交易所规则 · 纯函数 · #1155):科创板 200 股 · 主板 / 创业板 100 股(整手)· 北交所 100 股(其后 1 股递增)."""
    return 200 if board_of(code) == "star" else 100


# rule:sizing.first_tranche_one_lot
def first_tranche_lot(
    code: str,
    *,
    cap_pct: float,
    full_pct: float | None,
    price: float,
    equity: float,
    held_mv: float = 0.0,
) -> tuple[int, str | None]:
    """按权重折算股数并按板别取整(纯函数)· 返 (股数, 说明 | None).

    `cap_pct` = 执行官给的权重 · `full_pct` = 机器以损定仓上限(风险预算 ÷ 止损宽度 · 单只 ≤25%)。
    权重折出的股数够一个申报单位 ⇒ 向下取合法申报单位;**不足一个申报单位**时对上限判(DEC-338 改写
    `sizing.first_tranche_one_lot`):一手金额 ≤ 上限 ⇒ 按一手(最大亏损仍在风险预算以内);
    一手 > 上限(或上限未知)⇒ 0 + 如实一句「装不下:最小单位 X 股 = 权益 Y%」。`held_mv` = 该票已持市值。
    """
    if price <= 0 or equity <= 0:
        return 0, "价格或权益缺 ⇒ 股数算不出"
    room = max(0.0, float(cap_pct) * equity - held_mv)
    n = round_buy_lot(code, int(room / price))
    if n > 0:
        return n, None
    lot = min_buy_lot(code)
    lot_pct = lot * price / equity
    if full_pct is not None and held_mv + lot * price <= float(full_pct) * equity + 1e-6:
        return lot, (
            f"按权重 {float(cap_pct):.1%} 不足一手 ⇒ 按一手 {lot} 股(= 权益 {lot_pct:.1%} ≤ 机器以损定仓上限 "
            f"{float(full_pct):.1%} · 最大亏损仍在风险预算内)"
        )
    tail = (
        f" > 机器以损定仓上限 {float(full_pct):.1%}"
        if full_pct is not None
        else "(机器以损定仓上限未知)"
    )
    return 0, f"装不下:最小单位 {lot} 股 = 权益 {lot_pct:.1%}{tail}"


def round_buy_lot(code: str, raw_shares: int) -> int:
    """按权重折算的股数向下取到合法申报单位(纯函数)· 不足一个单位 ⇒ 0.

    主板 / 创业板 100 股整数倍 · 科创板 ≥200 股、1 股递增 · 北交所 ≥100 股、1 股递增(合入前复核 P0-2)。
    """
    n = max(0, int(raw_shares))
    b = board_of(code)
    if b == "star":
        return n if n >= 200 else 0
    if b == "bse":
        return n if n >= 100 else 0
    return (n // 100) * 100


@dataclass
class OrderIntent:
    """一条指令 / 一张单的买卖意图(快核的输入 · 由调用方从决策 / 预案 / 腿装出来)."""

    code: str
    side: Side
    shares: int | None = None
    #: 申报价(限价)或参考价;None ⇒ 用实时现价算金额
    price: float | None = None
    #: 目标增量权重(股数缺时用它 × 权益估金额)
    weight: float | None = None
    voice: Voice = "ai"
    #: 做T 腿(先买那条 ⇒ t_buy · 先卖那条 ⇒ t_sell)
    t_leg: bool = False
    #: 止损价是否在位(买入 / 加仓必须)
    has_stop: bool = True
    #: 🔴 W4d 回修二 G5 · 止损价本身(买入 / 加仓须低于此刻现价 · None = 调用方没给价 ⇒ 只核在不在位)
    stop_price: float | None = None
    #: 涨停价排队放行旗 ⇒ 不拦「封板排队不做」;钱照核(在途冻结)· 写口只在一条路给:成员表回封窗(开板后回封 10 分钟内 · 不含秒级回封 ·
    #:   DEC-303 R4 · 12-03 B-5 ⑤ 与叫醒同一个判据 `minute_forms.reseal_window_now`)
    queue_limit: bool = False
    #: 🔴 DEC-338 · 首封入场(`entry_class='first_seal'`):价到涨停而板上还有卖单(`ask1_hand > 0`)⇒ 不算封死;
    #:   板上没有卖单 = 封死 ⇒ 照拦(首封不排队 · 封死后未成交的单由挂单扫撤)
    first_seal: bool = False
    #: 机器以损定仓上限(风险预算 ÷ 止损宽度 · 宽度 = 灾难止损宽度 max(2 × ATR20, 结构止损宽度 + 半个 ATR20) · `volatility.disaster_width_pct` · 单只 ≤25%)· 新开与加仓都按全额核
    #:   (用几成归执行官 · DEC-338)· None = 调用方没算(不核)
    sizing_target_pct: float | None = None
    #: 🔴 DEC-303 M1 · 换仓资金 = 配对卖出指令(卖的是庭判要清的仓 · `rotation_of`)快核算出的金额(写口取,同一算式);
    #:   本单金额 ≤ 它 ⇒ 净敞口不增 ⇒ 豁免当日 / 周停手线与档位上限(单只 · 持仓数 · 快闸 · 冰点锁 · 红旗 · 派发照拦 · 所属线待分流照旧只要多答一条读数)
    rotation_funding: float | None = None
    #: 换仓卖的是哪只(回执 / 卡面一句话用)
    rotation_from: str | None = None
    #: 配对卖单是不是**整仓**卖出(写口按卖单股数 ≥ 持仓股数判)⇒ 持仓数按换完之后算(被换出那只不计 · 满 4 只也能换)
    rotation_full_exit: bool = False
    #: 🔴 DEC-341 · 按哪本账过闸(`book_effective` · 写口核过引用之后的那一本:`trend` / `contra` / `event`)·
    #:   None = 调用方没给(挂单成交前重核)⇒ 取上下文里这只票在途指令的那一本(`FloorContext.pending_book_by_code`)⇒ 都没有 = 顺势账
    book: str | None = None
    #: 🔴 DEC-341 · 五行第 ① 行所认对象(`line_key`)· None = 没有五行(用户坚持 · 挂单成交前重核)⇒ 上下文按在途那张 / 归属线认
    object_key: str | None = None
    #: 第 ① 行读数条数(五行买入才有)· 对象待分流 / 状态读不到 ⇒ 要 ≥ `OBJECT_PENDING_MIN_READINGS` 条 · None = 没有五行(不核条数)
    line_readings_n: int | None = None


@dataclass
class HoldingRow:
    """在场持仓(DEC-332 §5.3:全部持仓都是系统管的仓 · 不再带来源标签)."""

    code: str
    shares: int
    cost_price: float | None
    price: float | None  # 实时价(取不到退持仓表现价)
    #: 🔴 12-03 B-6 · `price` 的来处:`quote` 实时 · `holding_table` 持仓表现价(停牌 = 最近收盘)· `cost` 退到成本价 · None = 调用方没说
    price_basis: str | None = None

    @property
    def market_value(self) -> float | None:
        return None if self.price is None else self.shares * self.price

    @property
    def cost_value(self) -> float | None:
        return None if self.cost_price is None else self.shares * self.cost_price


@dataclass
class FloorContext:
    """快核上下文(由 `src/db/desk_floors.load_context` 装 · 测试直接构造)."""

    trade_date: str
    hhmm: str
    equity: float | None
    cash: float | None
    #: 当日已发出、尚未成交 / 未被否决的买入指令占用的金额(「含在途」)
    reserved_cash: float = 0.0
    holdings: dict[str, HoldingRow] = field(default_factory=dict)
    #: 目标票实时行情(`ifind_realtime.normalize` 键 · price / limit_up / limit_down / trade_status / high)
    quote: dict[str, Any] | None = None
    #: 目标票上市以来交易日数(新股前 5 日无涨跌幅限制 · None = 未知)
    listed_days: int | None = None
    gear_effective: str | None = None
    #: 有效档的来历:`plan`(当日作战计划行)· `machine_anchor`(计划行不在 ⇒ `env_gear_daily` 服务当日的机器锚)· None = 都读不到
    gear_source: str | None = None
    #: 已发出、未回应、未成交的**新开仓**指令的代码(计入持仓只数 · 合入前复核 P1-1:否则在途新开不算只数、会多开出上限)
    pending_new_codes: frozenset[str] = frozenset()
    #: 🔴 集成评审 M1(2026-11-23):已发出、未成交、未撤回 / 作废的买入指令按代码的在途金额 —— 单只上限与以损定仓上限
    #:   按「持仓 + 同码在途 + 本单」算(否则同一只票两张在途限价单一拍都成交,合计能超单只 25%)
    pending_amount_by_code: dict[str, float] = field(default_factory=dict)
    quick_gate_hit: bool | None = False
    ice_lock_active: bool | None = False
    day_pnl_pct: float | None = None
    week_stop_active: bool = False
    #: 🔴 12-03 B-8 ⑥(M031):周基准权益缺 ⇒ 本周停手线判不出(与当日停手线同一处置:买入侧按未知态拒)
    week_stop_unknown: bool = False
    #: 🔴 12-03 B-8 ⑥(M031):股数读不到的持仓(不当 0 · 总仓位与只数算不出 ⇒ 买入侧按未知态拒并点名)
    holdings_shares_unknown: frozenset[str] = frozenset()
    #: 🔴 DEC-341 · 今日在途买入指令按代码的 `book_effective`(同一只票有不止一张在途且账不同 ⇒ 取 `trend` · 按严的算)·
    #:   挂单成交前重核没有意图里的账 ⇒ 读这里(恐慌腿专列 `panic_legs` 的豁免已退:逆向账按账过闸)
    pending_book_by_code: dict[str, str] = field(default_factory=dict)
    #: DEC-288 ②:庭判要清的仓(当日计划持仓剧本 `thesis_holds=false`)· 做T 两腿都拒 · None = 判不出(不拦)
    exit_holding_codes: frozenset[str] | None = None
    #: 🔴 DEC-341 · 所认对象(五行第 ① 行 · 没有五行 ⇒ 在途那张 / 归属线)与它此刻的状态(`desk_floors.object_state`):
    #:   normal · pending_split 待分流 · distribution 派发确认 · unknown 读不到 · not_tracked 旧值(包 B1 起板块 / 簇与原因词线同一套行 · 不再出)·
    #:   not_applicable 单票事件 · None = 没有对象(无归属线 · 不适用)
    object_key: str | None = None
    object_state: str | None = None
    #: 状态那一句(「机器人 · 待分流(线表 10:05 那一拍 · L 炸板率 51%)」)
    object_state_detail: str | None = None
    #: 🔴 12-03 B-14 · 最严状态是哪个对象给的(`desk_floors.object_state_strict` 的 `trigger_key` · 第 ① 行 / 归属线 / 所在簇)·
    #:   None ⇒ 按 `object_key` 认 · 派发确认拦不拦按它的类别(`distribution_must_answer`)
    object_trigger_key: str | None = None
    #: 同线计数(`line.same_line_max`):本票当下归属线 · 同线的其它票(持仓 + 在途 + 今日已买)· 上限 · None = 判不出
    same_line_key: str | None = None
    same_line_peers: frozenset[str] | None = frozenset()
    same_line_max: int | None = None
    #: 开关(键 ∈ FLOOR_KEYS · 缺键 = 开)
    switches: dict[str, bool] = field(default_factory=dict)
    #: 装上下文时的说明(数据来源 / 降级 · 印进回执)
    notes: list[str] = field(default_factory=list)
    #: 近 20 个已收盘交易日日均成交额(元)· 流动性读数分母(AUDIT B8 · 只印不拦)· None = 算不出
    adv20_amount: float | None = None
    #: 🔴 DEC-341 · 本票与每只持仓 / 在途新开的 20 日日均成交额(元 · 单只上限的成交额那一半 · 持仓只数上限的分母)· 缺 = 读不到
    adv20_by_code: dict[str, float | None] = field(default_factory=dict)
    #: 20 日日均成交额这次**读失败**的票(不是历史不足)· 本票在里面 ⇒ 单只上限的成交额那一半算不出 ⇒ 买入侧按未知态拒
    adv20_unread: frozenset[str] = frozenset()

    def on(self, key: str) -> bool:
        return bool(self.switches.get(key, True))


@dataclass
class QuickCheckResult:
    ok: bool
    side: Side
    purpose: Purpose
    fails: list[dict[str, str]] = field(default_factory=list)
    warns: list[dict[str, str]] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    def line(self) -> str:
        """卡面 / 回执一行."""
        head = "✅ 快核通过" if self.ok else "⛔ 快核未过"
        bits = [f"{x['key']}:{x['msg']}" for x in self.fails[:4]]
        if self.warns:
            # DEC-296:现金缺口提示排最前(它替代了原来的「现金不足拒收」· 不许被涨跌停 / 申报规则提示挤出前三条)
            ws = sorted(self.warns, key=lambda x: 0 if x.get("key") == "cash" else 1)
            bits += [f"⚠ {x['msg']}" for x in ws[:3]]
        # B8 流动性读数:不是提示也不是拦截,是一行事实(只印不拦 · 与现金缺口同一套口径)⇒ 不占前三条提示位
        liq = self.facts.get("liquidity_share")
        if isinstance(liq, float):
            bits.append(f"💧 拟买占近 20 日日均成交额 {liq:.2%}(只印不拦)")
        return head + ("(" + " · ".join(bits) + ")" if bits else "")

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "side": self.side,
            "purpose": self.purpose,
            "fails": self.fails,
            "warns": self.warns,
            "facts": self.facts,
            "line": self.line(),
        }


def effective_gear(gear: str | None, *, week_stop_active: bool) -> str | None:
    """有效档 = 当日档(夜里定档 + 盘中改档)· 周停手线触发 ⇒ 再降一档(K9 · 到周末)."""
    if gear is None:
        return None
    return eg.gear_step(gear, -1) if week_stop_active else gear


# rule:desk.t_trading
# rule:env.gear_system_new_only(DEC-332 §5.3 改写为全部持仓合计)
# rule:floors.quick_check_buy_side
# rule:floors.stop_lines
# rule:sizing.single_cap
# rule:phase.line_state
# rule:gates.default_block_overridable
# rule:desk.line_new_first(DEC-338 退场:新主线首笔 / 首笔比例 / 不追板三键已删 · 登记表执行点留给文本主包删)
# rule:env.loss_gate
# rule:desk.full_discretion
# rule:desk.first_seal_three_kinds
# rule:desk.stop_one_effective
# rule:etf.beta_rebound
def quick_check(intent: OrderIntent, ctx: FloorContext) -> QuickCheckResult:
    """快核(纯函数 · 三处共用 · 期望值从交易所规则与 DEC-283 拍板推)."""
    held = ctx.holdings.get(intent.code)
    if intent.side == "sell":
        purpose: Purpose = "t_sell" if intent.t_leg else "sell"
    elif intent.t_leg:
        purpose = "t_buy"
    elif held is not None and held.shares > 0:
        purpose = "add"
    else:
        purpose = "new"
    res = QuickCheckResult(ok=True, side=intent.side, purpose=purpose)
    q = ctx.quote or {}
    price_now = _f(q.get("price"))
    ref_price = intent.price if intent.price is not None else price_now

    def fail(key: str, msg: str) -> None:
        if ctx.on(key):
            res.fails.append({"key": key, "msg": msg})
        else:
            res.warns.append({"key": key, "msg": f"[开关关闭 · 仅提示] {msg}"})

    def warn(key: str, msg: str) -> None:
        res.warns.append({"key": key, "msg": msg})

    new_stock = ctx.listed_days is not None and ctx.listed_days <= 5
    # 涨跌停价:口报为准 · 口报缺 ⇒ 按板幅推算兜底 · 两者差 >1 分钱只提示(ISSUE 补缺 · 2026-10-12)
    up, down, band_src, band_notes = resolve_limit_band(intent.code, q, new_stock=new_stock)
    for msg in band_notes:
        warn("price_band", msg)

    # ── 卖出侧:一律放行,只给提示(R6)────────────────────────────────
    if intent.side == "sell":
        if v := lot_violation(
            intent.code, intent.shares, side="sell", held_shares=held.shares if held else None
        ):
            warn("lot_rule", v)
        _band_warn(intent, q, up, down, warn)
        res.ok = True
        res.facts = _facts(intent, ctx, ref_price, None)
        res.facts["limit_band"] = {"up": up, "down": down, "source": band_src}
        return res

    # ── 买入侧 ───────────────────────────────────────────────────────
    eq = ctx.equity
    if eq is None or eq <= 0:
        fail("data_unknown", "账户权益取不到(未知态 ⇒ 买入侧拒)")
    if ref_price is None or ref_price <= 0:
        fail("data_unknown", "目标票价格取不到(实时价与申报价都缺 · 未知态 ⇒ 买入侧拒)")
    shares = intent.shares
    derived = False
    if shares is None and intent.weight is not None and eq and ref_price:
        shares = round_buy_lot(intent.code, int(intent.weight * eq / ref_price))
        derived = True
    amount = (shares * ref_price) if (shares and ref_price) else None
    if amount is None and intent.weight is not None and eq and not derived:
        amount = intent.weight * eq

    # 申报规则
    if derived and not shares:
        # 新开按权重折算不足一手 ∧ 一手 ≤ 机器以损定仓上限 ⇒ 一手;一手 > 上限 ⇒ 如实写装不下(DEC-338 改写 F2)
        # rule:sizing.first_tranche_one_lot
        _full = intent.sizing_target_pct
        _n, _why = (
            first_tranche_lot(
                intent.code,
                cap_pct=float(intent.weight or 0.0),
                full_pct=_full,
                price=float(ref_price),
                equity=float(eq),
                held_mv=held.market_value if (held and held.market_value is not None) else 0.0,
            )
            if (eq and ref_price and purpose == "new")
            else (0, None)
        )
        if _n > 0 and ref_price:
            shares = _n
            amount = shares * ref_price
            warn("lot_rule", _why or "首笔按一手")
        else:
            lot = min_buy_lot(intent.code)
            lot_pct = (lot * ref_price / eq) if (eq and ref_price) else None
            fail(
                "lot_rule",
                f"按权重 {intent.weight:.2%} × 权益折算不足一个申报单位(价 {ref_price} · 最小单位 {lot} 股"
                + (f" = 权益 {lot_pct:.1%}" if lot_pct is not None else "")
                + ")"
                + (f" · {_why}" if _why else ""),
            )
    elif v := lot_violation(intent.code, shares, side="buy"):
        fail("lot_rule", v)
    # 申报价在涨跌停之间 · 涨停封死不可成交
    status = str(q.get("trade_status") or "")
    if status and status != "交易":
        fail("price_band", f"目标票不在交易状态({status})")
    # 🔴 涨跌停价未知态 ⇒ 买入侧拒(原为「只提示申报价区间未核」⇒ 封板也判不出 = 未知态静默放行买入 · 2026-10-12 改)
    if q and band_src == "unknown":
        fail(
            "data_unknown",
            "涨跌停价取不到(实时口没给 · 昨收缺或认不出板、推不出)⇒ 申报价区间与封板判不了(未知态 ⇒ 买入侧拒)",
        )
    # 🔴 2026-10-12(第 ① 场监控 · 庭日 10-11 作战计划快核试算实测):口报 `trade_date` 早于今天 = 盘前 / 未开盘读到的
    #    是**上一交易日**的现价与涨跌停带(`ifind_realtime` 头注原文)。原写法照单全收 ⇒ 昨日涨停收盘的票盘前一律报
    #    「现价已在涨停价(封板排队不做)」(300821 / 300364 06:30 试算:拿 10-09 的涨停 17.15 / 24.47 当 10-12 的)——
    #    那是一句**假事实**。今天的现价与封板此刻判不了 = 未知态 ⇒ 买入侧拒(同上「涨跌停价未知态」原则);
    #    同时不再拿昨天的带去判封板 / 申报价区间。盘中口报是当天的 ⇒ 行为不变。
    q_td = str(q.get("trade_date") or "").replace("-", "")
    stale_quote = bool(q) and len(q_td) == 8 and q_td < str(ctx.trade_date).replace("-", "")
    if stale_quote:
        fail(
            "data_unknown",
            f"实时口报是上一交易日 {q.get('trade_date')} 的(盘前 / 未开盘)⇒ 今日现价、涨跌停与封板判不了"
            "(未知态 ⇒ 买入侧拒 · 开盘后口报换日即恢复)",
        )
    if intent.price is not None and not new_stock and not stale_quote:
        if up is not None and intent.price > up + _EPS:
            fail("price_band", f"申报价 {intent.price} 高于涨停价 {up}(交易所拒单)")
        if down is not None and intent.price < down - _EPS:
            fail("price_band", f"申报价 {intent.price} 低于跌停价 {down}(交易所拒单)")
    # 封死 = 价在涨停 ∧ 板上没有卖单(`ask1_hand` 读不到按封死算 · 未知态买入侧拒的同一原则)。
    #   涨停价可挂只有两条路:成员表回封窗(开板后回封 10 分钟内 · 不含秒级回封 · 写口给 `queue_limit` · DEC-303 R4 · 12-03 B-5 ⑤)·
    #   首封(`first_seal`)板上还有卖单。
    ask_hand = _f(q.get("ask1_hand"))
    board_has_ask = ask_hand is not None and ask_hand > 0
    if (
        price_now is not None
        and up is not None
        and price_now >= up - _EPS
        and not new_stock
        and not stale_quote
        and not intent.queue_limit
        and not (intent.first_seal and board_has_ask)
    ):
        fail(
            "limit_sealed",
            f"现价 {price_now} 已在涨停价 {up}"
            + (
                "(首封:板上已没有卖单 = 封死 · 首封不排队)"
                if intent.first_seal
                else "(封板排队不做)"
            )
            + " · 涨停价可挂只有两条路:成员表回封窗(开板后回封 10 分钟内 · 不含秒级回封 · 入场类别 reseal)· 首封且板上还有卖单",
        )
    elif (
        intent.first_seal
        and board_has_ask
        and price_now is not None
        and up is not None
        and price_now >= up - _EPS
    ):
        warn(
            "limit_sealed",
            f"首封:现价 {price_now} 在涨停价,板上还有卖单 {ask_hand:.0f} 手 ⇒ 可挂;封死前未成交 ⇒ 挂单扫撤",
        )
    if not q:
        fail("data_unknown", "目标票实时行情取不到(未知态 ⇒ 买入侧拒)")

    # 现金(含在途)· 🔴 DEC-296(2026-10-19用户拍板):能不能买(系统建议)与买不买得下(用户的事)是两个独立问题
    #   ⇒ 现金不足 / 取不到都**不拦**,照推并把缺口印在指令卡上;先卖哪只由执行官写(判断归 LLM · 机器不选)
    #   ⚠️ 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-296-cash-gap-not-a-floor-2026-10-19.md
    # rule:cash.not_a_floor
    gap = _cash_gap(cash_now=ctx.cash, committed_notional=ctx.reserved_cash, this_notional=amount)
    if gap is not None and gap <= _EPS:
        gap = None
    if ctx.cash is None:
        warn("cash", "现金取不到 ⇒ 缺口核不了(不拦 · 下单前请自核可用资金 · DEC-296)")
    elif gap is not None and ctx.cash is not None:
        warn(
            "cash",
            f"现金缺口 {gap:,.0f} 元:需 {amount:,.0f} > 可用 {ctx.cash - ctx.reserved_cash:,.0f}"
            f"(现金 {ctx.cash:,.0f} − 已发未成交买入指令 {ctx.reserved_cash:,.0f})· 照推不拦 —— "
            "要成交需先卖 / 减腾出现金,先卖哪只见指令(DEC-296)",
        )

    # 组合侧 · 🔴 DEC-332 §5.3:全部持仓都是系统仓(不再按来源拆)
    mv_all = 0.0
    mv_unknown = False
    for h in ctx.holdings.values():
        if h.market_value is None:
            mv_unknown = True
        else:
            mv_all += h.market_value
    if mv_unknown:
        fail("data_unknown", "有持仓价格取不到 ⇒ 总仓位算不出(未知态 ⇒ 买入侧拒)")
    _sh_unk = sorted(getattr(ctx, "holdings_shares_unknown", None) or ())
    if _sh_unk:
        fail(
            "data_unknown",
            f"持仓 {' / '.join(_sh_unk)} 的股数读不到(holdings.quantity_shares 空)⇒ 总仓位与持仓只数算不出"
            "(不当 0 · 未知态 ⇒ 买入侧拒 · M031)",
        )
    held_mv = held.market_value if (held and held.market_value is not None) else 0.0
    # 🔴 集成评审 M1:同码在途买入(已发未成交 · 未撤回 · 未作废)也占这只票的额度
    pend_mv = float((getattr(ctx, "pending_amount_by_code", None) or {}).get(intent.code) or 0.0)
    # 🔴 DEC-341 · 单只上限 = min(权益 25%, 这只票 20 日日均成交额 × 2%)(`sizing.single_cap` · 读不到成交额 ⇒ 只用 25%)
    adv_map = dict(getattr(ctx, "adv20_by_code", None) or {})
    adv_map.setdefault(intent.code, getattr(ctx, "adv20_amount", None))
    sc = single_cap_pct(eq, adv_map.get(intent.code))
    if amount is not None and str(intent.code) in (getattr(ctx, "adv20_unread", None) or ()):
        # 读失败 ≠ 历史不足:历史不足(新股不满 5 根)照旧只用权益那一半;读库失败时成交额那一半是「不知道」,
        # 不能悄悄按较宽的 25% 放(整体评审甲第 3 条 · 与权益 / 行情 / 同线计数读不到同一个处置)
        fail(
            "data_unknown",
            "这只票的 20 日日均成交额读失败 ⇒ 单只上限的成交额那一半算不出(未知态 ⇒ 买入侧拒 · 重发一次即重读)",
        )
    s_cap = float(sc["pct"])
    s_lab = (
        f"单只上限(成交额){s_cap:.1%}(20 日日均成交额 × {SINGLE_CAP_ADV_PCT:.0%} ÷ 权益 · 比权益 {SINGLE_CAP:.0%} 小)"
        if sc["binding"] == "adv"
        else f"单只上限 {s_cap:.0%}"
    )
    if eq and amount is not None:
        after_w = (held_mv + pend_mv + amount) / eq
        if after_w > s_cap + 1e-9:
            if held_mv / eq > s_cap:
                fail(
                    "single_cap",
                    f"该票已占 {held_mv / eq:.1%} > {s_lab} ⇒ 冻结加仓(可卖 · 何时降由用户定)",
                )
            else:
                fail(
                    "single_cap",
                    f"成交后该票 {after_w:.1%} > {s_lab}(持仓 {held_mv / eq:.1%} · "
                    f"同码在途买入 {pend_mv / eq:.1%} · 本单 {amount / eq:.1%})",
                )
        if purpose == "t_buy" and (after_w > s_cap + 1e-9):
            fail("t_buy_first", "做T 先买会让该票超单只上限 ⇒ 只许先卖后买")
    if (
        purpose == "t_buy"
        and ctx.on("t_exit_holding")
        and ctx.exit_holding_codes is not None
        and intent.code in ctx.exit_holding_codes
    ):
        fail(
            "t_exit_holding",
            "庭判了要清的仓(持仓剧本 thesis_holds=false)不做T 买腿 —— 先买 = 给要退出的仓加仓 · 卖了再买回 = 与清仓冲突;"
            "卖腿照放(卖出侧一律放行 · R6)(DEC-288 ②)",
        )
    if purpose == "t_buy" and gap is not None:
        # DEC-296:做T 先买腿现金不够也不拦(先买 / 先卖是两种不同的盘中判断,不能互换)—— 缺口照印,腾不腾现金由用户定
        warn(
            "t_buy_first",
            f"做T 先买腿现金缺口 {gap:,.0f} 元 ⇒ 要成交先腾现金(或改先卖后买 · 那是另一个判断)",
        )
    rotation_ok = (
        intent.rotation_funding is not None
        and amount is not None
        and amount <= float(intent.rotation_funding) + 1e-6
    )
    if intent.rotation_from:
        res.facts["rotation_exempt"] = bool(rotation_ok)  # 卡面按它印豁免与否(收尾审阅 C7)
    if intent.rotation_funding is not None:
        if rotation_ok:
            warn(
                "rotation",
                f"换仓:资金来自卖出 {intent.rotation_from or '配对卖单'}(¥{float(intent.rotation_funding):,.0f} ≥ 本单 ¥{amount:,.0f})"
                " ⇒ 净敞口不增,当日 / 周停手线与档位上限不拦本单(DEC-303 M1 · 单只 / 持仓数 / 快闸 / 冰点锁照核)",
            )
        else:
            warn(
                "rotation",
                f"换仓资金 ¥{float(intent.rotation_funding):,.0f} 不够本单"
                + (f" ¥{amount:,.0f}" if amount is not None else "(本单金额算不出)")
                + " ⇒ 不享换仓豁免,停手线与档位上限照核",
            )

    codes_after = {c for c, h in ctx.holdings.items() if h.shares > 0}
    codes_after |= set(ctx.pending_new_codes)
    if purpose == "new":
        codes_after.add(intent.code)
    if rotation_ok and intent.rotation_full_exit and intent.rotation_from:
        # DEC-303 M1:整仓换出 ⇒ 成交后那只不在了(持仓满 4 只时换仓恰是这一情景 · 持仓数照核,按换完之后数)
        codes_after.discard(str(intent.rotation_from))
    # 🔴 全盘复盘 12-03 B-6(用户12-03 13:11 拍板 · #1416 · M034 · M135):持仓只数上限 = ceil(当拍生效档上限 ÷ 当前全部
    #    持仓的**实际**平均仓位)夹在 4 ~ 10(`sizing.holdings_count_dynamic` · 三本账都管 · 档位读不到 ⇒ 下限)·
    #    平均仓位按市值 · 不含本单 · 在途未成交不算 · 空仓 ⇒ 取本单单只上限;旧口径「÷ 平均单只上限」的结果总落在下限 4
    # rule:sizing.holdings_count_dynamic
    _g_n = effective_gear(ctx.gear_effective, week_stop_active=ctx.week_stop_active)
    mh = max_holdings_actual(
        eg.GEAR_CAP_PCT.get(_g_n) if _g_n else None,
        equity=eq,
        positions=[
            {
                "code": c,
                "market_value": h.market_value,
                "cost_value": h.cost_value,
                "price_basis": h.price_basis,
            }
            for c, h in sorted(ctx.holdings.items())
            if h.shares > 0
        ],
        empty_single_pct=float(sc["pct"]),
    )
    if len(codes_after) > mh["n"]:
        fail("max_holdings", f"成交后同时持仓 {len(codes_after)} 只 > {mh['line']}")

    gear = effective_gear(ctx.gear_effective, week_stop_active=ctx.week_stop_active)
    # 🔴 DEC-341 · 三本账(规则 `book.three_books`):环境档(顺势账的预算表)· 空仓档 · 开盘锁 · 盘中亏钱闸**只管顺势账**;
    #    逆向账 · 事件账只受程序底线(单只 · 持仓只数 · 日 / 周停手线 · 亏损仓不加 · 以损定仓 · 申报规则 · 涨跌停 · 止损在位 · 同线 · 做T)。
    #    账 = 写口核过引用之后的 `book_effective`(意图里没给 ⇒ 这只票在途指令的那一本 ⇒ 都没有 = 顺势账)。
    #    恐慌日的宽基(逆向账的主力)就走这一条:核过恐慌格 ⇒ 档位 · 空仓档 · 开盘锁 · 盘中锁不拦,停手线 / 单只 / 只数照拦。
    # rule:book.three_books
    # rule:etf.beta_rebound
    book = _book_of(intent, ctx)
    trend = book == BOOK_TREND
    _na = f"不适用 · {_BOOK_CN.get(book, book)}(只管顺势账 · book.three_books)"
    if not trend and purpose in ("new", "add") and ctx.week_stop_active and not rotation_ok:
        # 周停手线在顺势账里折进有效档(降一档);逆向 / 事件账不看档 ⇒ 这里单列一条(停手线三本账都拦)·
        # 换仓买腿不增敞口 ⇒ 与顺势账、与当日停手线同一口径:不拦(整体评审甲第 6 条 · 原来只有顺势账的换仓放)
        fail(
            "day_stop",
            f"本周停手线已触发(本周累计 ≤ {WEEK_STOP_PCT:.0%})⇒ {_BOOK_CN.get(book, book)}也不新开、不加仓(停手线三本账都拦)",
        )
    cap_pct: float | None = None
    if gear is None:
        if trend:
            fail(
                "data_unknown",
                "当日环境档取不到(作战计划未落 / 机器锚缺 · 顺势账的档位是程序底线要用的数 ⇒ 买入侧拒)",
            )
        else:
            warn("gear_cap", f"当日环境档取不到 · {_na}")
    else:
        cap = eg.GEAR_CAP_PCT[gear]
        cap_pct = cap
        if not trend:
            warn("gear_cap", f"环境档 {eg.gear_label(gear)} {cap:.0%} · {_na}")
        elif eq and amount is not None and not mv_unknown:
            # 🔴 DEC-341:环境档 = 顺势账的预算表(顺势账的买入:全部持仓 + 在途买入指令 + 本单 ≤ 档 · 全部持仓都算进分子)· 换仓豁免照旧
            # rule:env.gear_system_new_only
            total_after = (mv_all + ctx.reserved_cash + amount) / eq
            if total_after > cap + 1e-9 and not rotation_ok:
                fail(
                    "gear_cap",
                    f"成交后总仓 {total_after:.1%} > {eg.gear_label(gear)}档总仓上限 {cap:.0%}"
                    f"(持仓 {mv_all / eq:.1%} · 在途买入 {ctx.reserved_cash / eq:.1%} · 本单 {amount / eq:.1%} · "
                    "全部持仓都算 · 顺势账的预算表 · DEC-332 §5.3)"
                    + ("(周停手线已降一档)" if ctx.week_stop_active else ""),
                )
        # 空仓档不开顺势新仓(`floor.gear_new_open_empty`);防守档只剩 30% 总仓上限(上面的 gear_cap · DEC-338)
        if trend and purpose == "new" and not rotation_ok and eg.GEAR_NEW_OPEN_MAX.get(gear) == 0:
            fail(
                "gear_new_open",
                f"{eg.gear_label(gear)}档不开顺势新仓(只管持仓 · 换仓与逆向 / 事件账除外)",
            )

    if purpose in ("new", "add"):  # rule:floors.new_exposure
        act = "新开仓" if purpose == "new" else "加仓"
        if not trend:
            # 市场亏钱闸(盘中锁 · 开盘锁)只拦顺势账(book.three_books)· 锁的状态照印
            warn("quick_gate", f"盘中锁{_lock_word(ctx.quick_gate_hit)} · {_na}")
            warn("ice_lock", f"开盘锁{_lock_word(ctx.ice_lock_active)} · {_na}")
        else:
            if ctx.quick_gate_hit is None:
                fail(
                    "data_unknown",
                    f"市场亏钱闸盘中锁状态取不到(顺势账的底线读数 · 未知态 ⇒ {act}拒)",
                )
            elif ctx.quick_gate_hit:
                fail(
                    "quick_gate",
                    "市场亏钱闸盘中锁着(今天某一拍 ≥3 个亏钱信号 · 锁存)⇒ 停顺势账的新开与加仓(相邻两拍亏钱信号 0 个机器自动放 · env.loss_gate · DEC-314 A-4)",
                )
            if ctx.ice_lock_active is None:
                fail(
                    "data_unknown",
                    f"市场亏钱闸开盘锁状态取不到(顺势账的底线读数 · 未知态 ⇒ {act}拒)",
                )
            elif ctx.ice_lock_active:
                fail(
                    "ice_lock",
                    "市场亏钱闸开盘锁着(昨收 ≥3 个亏钱信号)⇒ 顺势账不新开、不加仓(09:35 起相邻两拍亏钱信号 0 个机器自动放 · 最早 09:40 · env.loss_gate · DEC-314 A-4)",
                )
        if rotation_ok:
            pass  # DEC-303 M1:换仓不增敞口 ⇒ 当日停手线不拦(上方已印 rotation 提示)
        elif ctx.day_pnl_pct is None:
            fail("data_unknown", f"当日盈亏取不到(停手线判不出 · 未知态 ⇒ {act}拒)")
        elif ctx.day_pnl_pct <= DAY_STOP_PCT:
            fail(
                "day_stop",
                f"当日权益 {ctx.day_pnl_pct:+.2%} ≤ 停手线 {DAY_STOP_PCT:.0%} ⇒ 停新开仓、不加仓(按实时权益 · 回到线内即恢复 · DEC-314 A-4 · DEC-320 F)"
                "(换仓不受此线:带 rotation_of 配对卖庭判要清的仓、本单金额 ≤ 卖单金额 · DEC-303 M1)",
            )
        if not rotation_ok and getattr(ctx, "week_stop_unknown", False):
            # 🔴 12-03 B-8 ⑥(M031):本周停手线基准缺 ⇒ 与当日停手线同一处置(修前按「未触发」放行 · 两条线对缺数相反)
            fail(
                "data_unknown",
                f"本周停手线判不出(周基准权益缺 · account_equity_daily 上周末行)⇒ 未知态 ⇒ {act}拒(与当日停手线同一处置)",
            )
        # 🔴 DEC-341 · 默认拦可改判(规则 `phase.line_state` 快核那一半 · `gates.default_block_overridable`):拦的是所认对象此刻的状态 ——
        #    题材簇 / 原因词线派发确认 ⇒ 拦(要买先 record_line_ruling 改判);🔴 12-03 B-14:板块(`board:`)派发确认 ⇒ 必答读数、不拦
        #    (第 ① 行 `line.distribution_ack` 由写口核 · 这里印状态与依据句);待分流 / 状态读不到 ⇒ 不拦(必答读数),五行买入要第 ① 行读数
        #    ≥ OBJECT_PENDING_MIN_READINGS 条(多答一条分流方向);板块 / 簇与原因词线同一套行同一把尺(包 B1)· 单票事件没有对象状态 ⇒ 不适用
        st = getattr(ctx, "object_state", None)
        who = (
            f"({ctx.object_state_detail or ctx.object_key})"
            if (ctx.object_state_detail or ctx.object_key)
            else ""
        )
        trig = getattr(ctx, "object_trigger_key", None) or ctx.object_key
        if st == "distribution" and distribution_must_answer(trig):
            warn(
                "leader_break",
                f"所认对象{BOARD_DISTRIBUTION_MUST_READING}{who}(不拦 · 第 ① 行 line.distribution_ack 写「已判派发确认 · "
                f"为什么还买」由写口核 · 默认拦只管题材簇与原因词线 · 对象 {trig})",
            )
        elif st == "distribution":
            fail(
                "leader_break",
                f"所认对象派发确认{who} ⇒ 新开与加仓默认拦 —— 判断它仍可做 ⇒ 先 record_line_ruling 改判状态"
                "(≥2 条当下读数 · 机器核事实 · gates.default_block_overridable),改判之后同一张单再下",
            )
        elif st in ("pending_split", "unknown"):
            word = "待分流" if st == "pending_split" else "状态读不到 · 必答"
            n_read = intent.line_readings_n
            if n_read is not None and n_read < OBJECT_PENDING_MIN_READINGS:
                fail(
                    "leader_break",
                    f"所认对象{word}{who} ⇒ 待分流要多答一条分流方向的读数"
                    f"(第 ① 行 line.readings ≥{OBJECT_PENDING_MIN_READINGS} 条 · 现 {n_read} 条)",
                )
            else:
                warn(
                    "leader_break",
                    f"所认对象{word}{who}(必答读数 · 不拦"
                    + (
                        f" · 第 ① 行 {n_read} 条读数"
                        if n_read is not None
                        else " · 没有五行 ⇒ 不核条数"
                    )
                    + ")",
                )

    # 同一对象上限(`line.same_line_max` · 对每一笔新开 · 持仓 + 在途 + 今日已买)· 🔴 12-03 B-14:对象 = 指令第 ① 行认的对象
    #   (簇 / 板块 / 原因词线 · 簇内成员线并成一个 · 没有五行 ⇒ 归属线 · `desk_floors.same_line_codes`)
    # rule:line.same_line_max
    if purpose == "new" and ctx.same_line_key:
        peers = ctx.same_line_peers
        if peers is None:
            fail(
                "data_unknown",
                f"同线计数读不到({ctx.same_line_key})⇒ 同线上限判不出(未知态 ⇒ 新开拒)",
            )
        else:
            others = set(peers)
            if rotation_ok and intent.rotation_full_exit and intent.rotation_from:
                others.discard(str(intent.rotation_from))  # 整仓换出的那只成交后不在了
            mx = ctx.same_line_max
            if mx is not None and len(others) >= mx:
                fail(
                    "same_line",
                    f"同一对象({ctx.same_line_key})已有 {len(others)} 只:{' / '.join(sorted(others))}"
                    f"(持仓 + 在途 + 今日已买 · 各按自己那张买入第 ① 行认的对象)⇒ 同一对象最多 {mx} 只"
                    "(按第 ① 行认的对象计 · 簇内成员线并成一个 · 没有五行的按归属线)",
                )

    if purpose == "add" and held is not None:
        if (
            held.cost_price is not None
            and price_now is not None
            and price_now < held.cost_price - _EPS
        ):
            fail(
                "no_add_on_loss",
                f"亏损仓不加:现价 {price_now} < 成本 {held.cost_price}(D4-2 只加盈利仓)",
            )
        elif held.cost_price is None or price_now is None:
            fail("data_unknown", "成本价或现价取不到 ⇒ 判不出是否亏损仓(未知态 ⇒ 加仓拒)")

    if purpose in ("new", "add") and not intent.has_stop:
        fail("stop_in_place", "买入 / 加仓必须带止损价(硬止损永远挂着 · D4 默认)")
    elif (
        purpose in ("new", "add")
        and intent.stop_price is not None
        and price_now is not None
        and float(intent.stop_price) >= price_now - _EPS
    ):
        # 🔴 W4d 回修二 G5(评审 R1-5 · 钱的路径):止损只和申报价比不够 —— 此刻现价已在止损上或下方 ⇒ 买进去就在止损之下,
        #    止损腿一落库就在现价上方。现价读不到 ⇒ 上面现成的未知态拦法(买入侧拒)
        fail(
            "stop_in_place",
            f"止损 {float(intent.stop_price):g} 不低于此刻现价 {price_now:g}(申报价 "
            f"{'—' if intent.price is None else f'{float(intent.price):g}'})⇒ 买进去就已在止损之下 · 止损要低于现价",
        )

    # 🔴 DEC-289 P9-c / W21 → DEC-338:指令股数不得超机器以损定仓上限(风险预算 ÷ 止损宽度 · 新开与加仓都按**全额** ·
    #    用上限的几成由执行官定并写 `risk.size_note`)· 板别取整;上限连一手都装不下 ⇒ 拒并印「装不下」
    if (
        purpose in ("new", "add")
        and intent.voice == "ai"
        and intent.sizing_target_pct is not None
        and eq
        and amount is not None
    ):
        cap = float(intent.sizing_target_pct)
        if (held_mv + pend_mv + amount) / eq > cap + 1e-9:
            px = ref_price or intent.price
            mach = (
                round_buy_lot(intent.code, int(max(0.0, cap * eq - held_mv - pend_mv) / float(px)))
                if px
                else None
            )
            if mach == 0 and px:
                lot = min_buy_lot(intent.code)
                lot_pct = lot * float(px) / eq
                # 🔴 W4d 回修 F9(评审 P11):两种「装不下」分开说 —— 一手本身就超上限 vs 这只已占满、再加一手超上限
                if lot_pct > cap + 1e-9:
                    why = f"装不下:最小单位 {lot} 股 = 权益 {lot_pct:.1%} > 机器以损定仓上限 {cap:.1%}(一手本身就超上限)"
                else:
                    why = (
                        f"装不下:这只已持 {held_mv / eq:.1%} · 上限 {cap:.1%} 已占满 —— 再加最小单位 {lot} 股"
                        f"(= 权益 {lot_pct:.1%})就超上限"
                    )
                fail("risk_sizing", why + "(风险预算 ÷ 止损宽度 · 按申报价与止损算 · DEC-338)")
            else:
                fail(
                    "risk_sizing",
                    f"指令仓位 {(held_mv + pend_mv + amount) / eq:.1%}(含同码在途 {pend_mv / eq:.1%})> 机器以损定仓上限 {cap:.1%}"
                    f"(风险预算 ÷ 止损宽度 · 按申报价与止损算)⇒ 机器股数上限 {mach if mach is not None else '算不出'} 股"
                    "(用上限的几成由执行官定 · DEC-338)",
                )

    # 🔴 DEC-341 · 股数上限四个数取最小(`sizing.risk_budget_only`)⇒ 回执 facts 都印 · 标哪个在起作用(只读数 · 拦在上面各自的键)
    sizing: dict[str, Any] | None = None
    if purpose in ("new", "add") and eq:
        g_room = None
        if trend and cap_pct is not None and not mv_unknown and not rotation_ok:
            g_room = float(cap_pct) - (mv_all + ctx.reserved_cash) / eq
        sizing = share_cap(
            equity=eq,
            price=ref_price or intent.price,
            lot=min_buy_lot(intent.code),
            risk_pct=intent.sizing_target_pct,
            single=sc,
            used_pct=(held_mv + pend_mv) / eq,
            gear_room_pct=g_room,
        )

    res.ok = not res.fails
    # 换仓豁免那一格在上面(换仓判定处)先写过,这里整份重建 facts 会把它盖掉(卡面读它印豁免与否 · 包 A 回执 §七 1)⇒ 先留住再放回
    _rot = res.facts.get("rotation_exempt")
    res.facts = _facts(intent, ctx, ref_price, amount, gear=gear, shares=shares)
    if _rot is not None:
        res.facts["rotation_exempt"] = _rot
    res.facts["single_cap"] = sc
    res.facts["holdings_cap"] = mh
    if sizing is not None:
        res.facts["sizing"] = sizing
    res.facts["limit_band"] = {"up": up, "down": down, "source": band_src}
    # DEC-332 §5.3 · 总仓读数(回执 / 卡面 / 面板读)
    res.facts["total_pct"] = (mv_all / eq) if (eq and not mv_unknown) else None
    res.facts["gear_cap_pct"] = cap_pct
    res.facts["cash_gap"] = None if gap is None else round(gap, 2)
    # B8 流动性读数(只印不拦 · 不进任何 fail / 开关):拟买金额 ÷ 近 20 日日均成交额
    _adv = getattr(ctx, "adv20_amount", None)  # 新旧混跑:旧上下文没有这个属性 ⇒ 不印
    # rule:reading.liquidity_share
    _liq = _liquidity_share(amount, _adv)
    res.facts["liquidity_share"] = None if _liq is None else round(_liq, 4)
    res.facts["adv20_amount"] = _adv
    res.facts["book_effective"] = book
    return res


def _lock_word(v: bool | None) -> str:
    return "锁着" if v else ("没锁" if v is False else "状态取不到")


def _book_of(intent: OrderIntent, ctx: FloorContext) -> str:
    """这一单按哪本账过闸:意图里写口给的 `book_effective` ⇒ 上下文里这只票在途指令的那一本 ⇒ 顺势账(纯函数)."""
    b = str(getattr(intent, "book", None) or "").strip()
    if b in _BOOKS:
        return b
    b = str((getattr(ctx, "pending_book_by_code", None) or {}).get(intent.code) or "").strip()
    return b if b in _BOOKS else BOOK_TREND


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _band_warn(
    intent: OrderIntent, q: dict[str, Any], up: float | None, down: float | None, warn: Any
) -> None:
    if intent.price is None:
        return
    if up is not None and intent.price > up + _EPS:
        warn("price_band", f"卖出申报价 {intent.price} 高于涨停价 {up}(交易所拒单)")
    if down is not None and intent.price < down - _EPS:
        warn("price_band", f"卖出申报价 {intent.price} 低于跌停价 {down}(交易所拒单)")
    price_now = _f(q.get("price"))
    if price_now is not None and down is not None and price_now <= down + _EPS:
        warn("limit_sealed", f"现价 {price_now} 已在跌停价 {down}(封跌停可能卖不出 · 照样挂)")


def _facts(
    intent: OrderIntent,
    ctx: FloorContext,
    ref_price: float | None,
    amount: float | None,
    *,
    gear: str | None = None,
    shares: int | None = None,
) -> dict[str, Any]:
    return {
        "code": intent.code,
        "board": board_of(intent.code),
        "shares": shares if shares is not None else intent.shares,
        "ref_price": ref_price,
        # A.11-3 H-3:硬条款机器核对照面(执行官自报的 observed 要对得上盘面)
        "price_now": _f((ctx.quote or {}).get("price")),
        "day_low": _f((ctx.quote or {}).get("low")),
        "day_high": _f((ctx.quote or {}).get("high")),
        "amount": None if amount is None else round(amount, 2),
        "equity": ctx.equity,
        "cash": ctx.cash,
        "reserved_cash": ctx.reserved_cash,
        "holdings_n": sum(1 for h in ctx.holdings.values() if h.shares > 0),
        "gear_effective": gear or ctx.gear_effective,
        "gear_source": getattr(ctx, "gear_source", None),
        "line_key": getattr(ctx, "same_line_key", None),
        "object_key": getattr(ctx, "object_key", None),
        "object_state": getattr(ctx, "object_state", None),
        "object_trigger_key": getattr(ctx, "object_trigger_key", None),
        "object_state_detail": getattr(ctx, "object_state_detail", None),
        "same_line_peers": sorted(getattr(ctx, "same_line_peers", None) or []),
        "week_stop_active": ctx.week_stop_active,
        "day_pnl_pct": ctx.day_pnl_pct,
        "quick_gate_hit": ctx.quick_gate_hit,
        "ice_lock_active": ctx.ice_lock_active,
        "hhmm": ctx.hhmm,
        "notes": ctx.notes,
    }


__all__ = [
    "BOARD_DISTRIBUTION_MUST_READING",
    "DAY_STOP_PCT",
    "DISTRIBUTION_DEFAULT_BLOCK_KINDS",
    "DISTRIBUTION_MUST_ANSWER_KINDS",
    "OBJECT_PENDING_MIN_READINGS",
    "FLOOR_KEYS",
    "FloorContext",
    "HoldingRow",
    "OrderIntent",
    "QuickCheckResult",
    "SINGLE_CAP",
    "LIMIT_XCHECK_TOL",
    "WEEK_STOP_PCT",
    "board_of",
    "derive_limit_prices",
    "distribution_must_answer",
    "effective_gear",
    "first_tranche_lot",
    "min_buy_lot",
    "lot_violation",
    "quick_check",
    "resolve_limit_band",
]
