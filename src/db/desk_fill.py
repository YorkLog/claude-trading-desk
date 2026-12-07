"""执行官指令直接成交(DEC-332 §5.1 · 2026-11-11 用户拍板 · 0-LLM)—— 把指令当真实限价单,行情能成交就记成交.

> 用户原话(11-11):(略);
> 成交价 ——「就把他当作真实的交易 … 指令发出去的价格如果可以成交就直接成交了,滑点问题可以忽略不记」。

## 两个入口 · 一条记账路径

| 入口 | 时点 | 调用 |
|---|---|---|
| 即时 | 执行官指令落库并过快核之后(`record_decision` 作战台路径 · 提交后) | `fill_one` |
| 挂单扫 | `desk_auto_fill` 交易时段每分钟一拍(`src/fetch/desk_auto_fill.py`) | `run_fill_tick` |

记账一律走 `src/db/execution_book.book_execution`(MCP `record_execution` 同一函数 · `fill_source='auto'`)。

## 可成交判据(纯函数 `judge_fill` · 施工单 §5.1 原文)

- 买:现价 ≤ 指令上限价(区间上沿 / 单价;对手价类 = 现价)∧ 非涨停封死 ∧ 未停牌
- 卖:现价 ≥ 指令下限价(区间下沿 / 单价;对手价类 = 现价)∧ 非跌停封死 ∧ T+1 可卖股数够
- 成交价 = 那一刻的现价(在限价以内)· 数量 = 指令股数全额 · 不做滑点 / 成交量上限模拟 · 费用照现有记账路径(不新增模型)
- 🔴 另加一条(施工单没写 · 回报里报总控):**买入金额 ≤ 账户现金**。真实券商资金不足直接废单;
  不拦就是让账户借钱买,「作战台现场执行的盈利情况」会被杠杆放大失真。DEC-296「现金只印缺口不拦」管的是**指令能不能发**,
  这里是**交易所 / 券商能不能成交**,两件事;现金不够 ⇒ 挂着(原因「现金不够」)· 先卖的那张成交后下一拍再核。
- 封死 / 未到价 / 停牌 / 现金不够 ⇒ 挂着(`resting` · 原因进 `fill_detail`);当日 15:00 后标 `expired_unfilled`(指令当日有效)。
- 「封死」= 现价贴涨停(跌停)价且卖一(买一)档没有挂单量;盘口读不到时贴板即按封死(保守 · 不假装买得进)。
- 🔴 **报价新鲜度**(评审 11-11 中 1 · `quote_time_check`):实时口 `trade_time` = **快照刷新时刻**(不是最近成交时刻 ——
  现查 `intraday_analysis` minute_watch 10-01 ~ 11-09 共 19 个交易日 91,452 行:拉取时刻 − `trade_time` 最大 42 秒 ·
  p99.9 = 25 秒 · 从无 > 60 秒;累计成交额 < N 万的冷门票 469 行最大 27 秒 · 差值多是 3 的倍数 = 交易所 3 秒快照)。
  ⇒ 连续竞价段报价时刻必须落在**当前这一段**(上午 ≥ 09:30:00 · 下午 ≥ 13:00:00 · 09:25 前发出的指令认 09:25 竞价撮合价)
  且不旧于 `QUOTE_MAX_AGE_SEC`;收盘那一拍报价时刻必须 ≥ 15:00:00(收盘集合竞价结果);口没报时点 ⇒ 核不了 ⇒ 挂着(保守)。
  不满足 ⇒ `stale_quote` 挂着等下一拍(13:00:00 那一拍实测有票还报 11:30:00 的价)。
  午休 / 收盘集合竞价两段不核成交,但机器代卖用报价分在途卖单 / 判腿条件消失(`quote_stale_reason`)⇒ 报价时刻须落在前一个
  连续竞价段且不早于该段收尾(11:30:00 / 14:57:00)前 `QUOTE_MAX_AGE_SEC`(台账 #1190 ③ · 2026-11-12 傍晚批)。
  口没报日期(盘前口报的是上一交易日 · 应急口日期解析失败为空)/ 开盘竞价段没报时点 ⇒ 同样按不新鲜(核不了是不是今天、是不是撮合价)。
  开盘前 09:15 ~ 09:25 竞价过程中的虚拟价走不到代卖与成交:当日到价行最早 09:26(`auction_trigger`)/ 09:27(`trigger_scan`
  竞价结果窗 09:25:30 起 · 价 = 09:25 撮合价)才产生;往日没裁的到价行 `auto_sell_unruled` 按「往日到价行 · 不代卖」跳过。

## 时段(`session_phase`)

| 段 | 北京时 | 核谁 | 价 |
|---|---|---|---|
| `pre` | < 09:25 | 不核(挂着 · 等竞价撮合) | — |
| `open_auction` | 09:25 ~ 09:30 | 只核 09:25 前发出的(竞价段指令按竞价撮合价核) | 撮合价(此段实时口 latest = 开盘价) |
| `continuous` | 09:30 ~ 11:30 · 13:00 ~ 14:57 | 在途全部 | 现价 |
| `lunch` / `close_auction` | 11:30 ~ 13:00 · 14:57 ~ 15:00 | 不核 | — |
| `closed` | ≥ 15:00:30 | 在途全部核一次(14:57 后发出的按收盘集合竞价结果 · 之前挂着的也随收盘竞价撮合)⇒ 余下标 `expired_unfilled` | 收盘价 |

🔴 红线 8:本模块是纯规则 —— 只按执行官**已发出**的指令核行情与记账,不产生任何新判断、不选票、不改价、不改股数。
**现在是记账期**:这里记的是同一本系统账(真实下单在用户 · 接券商接口做真实交易是已定的方向,切换那一步由用户当场拍板)。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.exec_era import AUTO_FILL_FIRST_TRADE_DAY
from src.core.logging import get_logger
from src.core.time_utils import now_cn

logger = get_logger("db")

#: 成交状态(与迁移 0336 CHECK `ck_desk_directives_fill_status` 同一份 · 测试钉相等)
#: 🔴 `voided`(0336 · 2026-11-11):成交已冲正(`void_execution` 冲正指令自身那笔成交 · 记账更正 ≠ 执行官撤单 `withdrawn`)·
#:    终态 · 不在在途集合 ⇒ 挂单扫 / 15:00 过期 / 当日未成交汇总都不碰;同一决策重报照旧回到 `filled`
FILL_STATUSES: tuple[str, ...] = ("resting", "filled", "expired_unfilled", "withdrawn", "voided")
FS_RESTING, FS_FILLED, FS_EXPIRED, FS_WITHDRAWN, FS_VOIDED = FILL_STATUSES
#: 在途 = 还可能成交(NULL = 0331 前的旧行 / 刚落库还没核过)
INFLIGHT_STATUSES: tuple[str | None, ...] = (None, FS_RESTING)

#: 挂着的原因(键 → 人话 · 卡面 / 汇总 / 段 C「未成交(原因)」同一份)
REST_REASONS: dict[str, str] = {
    "not_reached": "未到价",
    "sealed_up": "涨停封死",
    "sealed_down": "跌停封死",
    "suspended": "停牌",
    "t1": "T+1 可卖股数不够",
    "cash": "现金不够",
    "no_quote": "行情取不到",
    "stale_quote": "行情不新鲜(不是今天的 / 不是这一段的 / 口滞后)",
    "no_shares": "股数不明",
    "no_holding": "没有持仓",
    "phase_pre": "等 09:25 竞价撮合",
    "phase_open_auction": "等 09:30 连续竞价",
    "phase_lunch": "午休 · 13:00 起核",
    "phase_close_auction": "收盘集合竞价中 · 15:00 结果核一次",
    "phase_closed": "已收盘",
    "book_error": "记账拒收",
    # 2026-11-12 全面审计(walk-3 F1):挂单可成交那一拍重核新增敞口底线没过 ⇒ 这一拍不成交、继续挂着
    "floor": "程序底线未过(成交前重核)",
}
#: 🔴 DEC-338 · 首封(`price_trace.entry_class='first_seal'`)板一旦封死、这张单还没成交 ⇒ 当日失效(不排队 · W0-SPEC §4「首封」行)
FIRST_SEAL_SEALED_NOTE = "首封:板已封死而未成交 ⇒ 当日失效(首封不排队 · DEC-338)"
#: 🔴 W4d 回修二 G5(评审 R1-5 · 钱的路径):买单可成交那一拍,可成交价 ≤ 这张单的止损 ⇒ 不记成交、当日失效(不许成交后再靠止损腿去卖)
STOP_BREACHED_NOTE = "价已到止损之下,这张买单的前提破了 ⇒ 当日失效(不成交 · DEC-338)"

#: 🔴 2026-11-12 用户拍板(挂单 = 交易所里的真实限价单):上一拍挂着的原因是这几种、本拍被行情穿过 ⇒ 按指令自己的限价成交
#:   (买 = 上限价 · 卖 = 下限价 · 不做滑点 / 分钟线回补);出指令当拍即成 · 对手价类 · 开盘前发出的单照旧按现价
CROSS_AT_LIMIT_REASONS: frozenset[str] = frozenset({"not_reached", "sealed_up", "sealed_down"})
#: 🔴 2026-11-12 全面审计(walk-3 F1 · 契约「每条指令记成交之前过本地 0-LLM 快核」):挂着的买单可成交那一拍,用出指令时
#:   同一个快核(`desk_floors.load_context` + `quick_check.quick_check`)重核这几条「新增敞口」底线;不过 ⇒ 不成交、继续挂着。
#:   🔴 评审 11-12 #2:档位总仓(`gear_cap`)也要重核 —— 周停手线触发(降一档)/ 盘中下调档位 / 恐慌腿遇周线 / 加仓之后,
#:   挂着的买单原来照样成交;重核时把本单自己的在途金额从「在途买入」里减掉再比(不把自己算两遍)。
#:   不取单只 / 持仓数:出指令时已按含在途核过(持仓数的在途代码集合与本单同码不重复计)
#:   🔴 W4d 回修 F9(评审 P12):同线上限(`same_line` · 新开)也是新增敞口底线 ⇒ 可成交那一拍同样重核(本单自己不算同线的「另一只」)
#:   🔴 集成评审 M1(2026-11-23 · 探针:同码两张在途限价买单一拍都成交 ⇒ 合计 29.4%):单只上限(`single_cap`)与以损定仓上限
#:   (`risk_sizing` · 带指令行的 `price_trace.sizing.target_pct` 与止损)也重核 —— 按「持仓 + 同码在途(减掉本单自己)+ 本单」算
#: 重核时按「权益取 max(此刻, 出指令时)· 本单金额取 min(此刻, 出指令时)」复算的两条(纯漂移不拦 · 叠单照拦)
DRIFT_TOLERANT_KEYS: frozenset[str] = frozenset({"single_cap", "risk_sizing"})
FILL_RECHECK_KEYS: frozenset[str] = frozenset(
    {
        "single_cap",
        "risk_sizing",
        "no_add_on_loss",
        "gear_new_open",
        "gear_cap",
        "day_stop",
        "quick_gate",
        "ice_lock",
        "leader_break",
        "same_line",
        "data_unknown",
    }
)

_BUY_ACTIONS = frozenset({"buy", "add", "add_50", "add_100", "conditional_buy"})
_SELL_FULL_PG = frozenset({"sell", "clear"})
#: 价位容差(元 · 最小变动 0.01)
_EPS = 0.005
#: 收盘后等这么多秒再核(收盘集合竞价结果落到实时口要几秒)
CLOSE_SETTLE_HMS = "15:00:30"
#: 收盘核完之后再过这么久不再跑(cron 跑到 15:59 · 之后的拍子什么都不做)
CLOSE_IDLE_AFTER_HMS = "15:15:00"
#: 收盘那一拍行情口没跟上(报价时刻还在 15:00:00 之前 / 取不到价 / 记账异常)没核成的指令,这个时刻之前每拍重试、
#:   先不过期(评审 11-11 第四轮中 2:原来 15:01 只核一次、没核成当拍就过期 ⇒ 口晚几秒,该按收盘价成交的单就丢了);过了一律过期
CLOSE_RETRY_UNTIL_HMS = "15:10:00"
_CLOSE_RETRY_REASONS = frozenset({"stale_quote", "no_quote"})
#: 连续竞价段报价时刻最多比现在旧这么多秒(超过 ⇒ 行情口滞后 · 按陈旧挂着)· `trade_time` = 快照刷新时刻(实测最大滞后 42 秒 · 见模块头)
QUOTE_MAX_AGE_SEC = 120
#: 交易所时段边界(事实 · 不是判断阈值)
_AM_OPEN_HMS, _PM_OPEN_HMS, _AUCTION_HMS, _CLOSE_HMS = (
    "09:30:00",
    "13:00:00",
    "09:25:00",
    "15:00:00",
)
#: 上午连续竞价收尾 · 收盘集合竞价开始(午休 / 收盘竞价段的报价新鲜度按这两个收尾时刻量 · 台账 #1190 ③)
_AM_CLOSE_HMS, _CLOSE_AUCTION_HMS = "11:30:00", "14:57:00"

QuoteFn = Callable[[list[str]], dict[str, dict[str, Any]]]


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def default_quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    """取价唯一函数(即时成交与挂单扫同一个 · 复用快核的实时口 `ifind_realtime.quotes` · 一次批量)."""
    from src.db.desk_floors import _default_quotes

    return _default_quotes(codes)


# ── 时段 ─────────────────────────────────────────────────────────────


def _hms(now: datetime) -> str:
    return now.astimezone(now_cn().tzinfo).strftime("%H:%M:%S")


def session_phase(now: datetime) -> str:
    """北京时 → 撮合时段(纯函数)."""
    t = _hms(now)
    if t < "09:25:00":
        return "pre"
    if t < "09:30:00":
        return "open_auction"
    if t <= "11:30:00":
        return "continuous"
    if t < "13:00:00":
        return "lunch"
    if t < "14:57:00":
        return "continuous"
    if t < "15:00:00":
        return "close_auction"
    return "closed"


def phase_checks(phase: str, created_at: datetime | None, now: datetime) -> bool:
    """这一拍核不核这张指令(纯函数 · 见模块头时段表)."""
    if phase == "continuous":
        return True
    if phase == "open_auction":
        # 竞价段 09:25 前发出的按竞价撮合价核;09:25 ~ 09:30 发出的等 09:30
        return created_at is not None and _hms(created_at) < "09:25:00"
    if phase == "closed":
        return (
            _hms(now) >= CLOSE_SETTLE_HMS
            and created_at is not None
            and _hms(created_at) < "15:00:00"
        )
    return False


def _secs(hms: str) -> int:
    h, m, s = (int(x) for x in hms[:8].split(":"))
    return h * 3600 + m * 60 + s


# rule:exec.desk_auto_fill
def quote_time_check(
    phase: str, trade_time: str | None, now: datetime, created_at: datetime | None
) -> tuple[str, str] | None:
    """报价时刻配不配得上这一拍(纯函数 · 见模块头「报价新鲜度」)⇒ None = 新鲜 / (原因键, 一句人话)."""
    tt = str(trade_time or "")[:8]
    ok_fmt = len(tt) == 8 and tt[2] == ":" and tt[5] == ":"
    if phase == "open_auction":
        # 🔴 2026-11-12 傍晚批(主会话续派 · 开盘竞价段):没报时点 ⇒ 核不了是不是 09:25 撮合价(可能是竞价过程中的虚拟价 /
        #   上一交易日的价)⇒ 与其余各段同一条「口没报时点 ⇒ 挂着(保守)」(原先这一段没报时点照算新鲜)
        if not ok_fmt:
            return "stale_quote", "行情没报时点 · 核不了是不是 09:25 撮合价(保守挂着 · 下一拍再核)"
        if tt < _AUCTION_HMS:
            return "phase_pre", f"口报时点 {tt} 还没撮合"
        return None
    if phase in ("lunch", "close_auction"):
        # 🔴 台账 #1190 ③(2026-11-12 傍晚批 R6):这两段不核成交(`phase_checks` 返假),但机器代卖拿这份价分「真在卖 / 到不了价」
        #   并据此撤挂单、代卖重核扫描拿它判「腿条件消失」(原先这里直接返新鲜 ⇒ 任意旧的今天的价都能用)。
        #   午休的价 = 上午收盘那一份 · 收盘竞价段的价 = 14:57 前最后的连续竞价价(竞价期间口还在刷新 ⇒ 时刻更新照样过)
        #   ⇒ 报价时刻须落在前一个连续竞价段里、且不早于那一段收尾前 `QUOTE_MAX_AGE_SEC`(更旧 = 口卡住了)
        if not ok_fmt:
            return "stale_quote", "行情没报时点 · 核不了新鲜度(保守按不新鲜 · 下一拍再核)"
        seg_open, seg_end = (
            (_AM_OPEN_HMS, _AM_CLOSE_HMS)
            if phase == "lunch"
            else (_PM_OPEN_HMS, _CLOSE_AUCTION_HMS)
        )
        if tt < seg_open:
            return "stale_quote", f"报价时刻 {tt} 早于 {seg_open}(不是前一个连续竞价段的价)"
        lag = _secs(seg_end) - _secs(tt)
        if lag > QUOTE_MAX_AGE_SEC:
            return (
                "stale_quote",
                f"报价时刻 {tt} 比 {seg_end} 收尾还早 {lag} 秒(> {QUOTE_MAX_AGE_SEC} 秒 · 行情口滞后)",
            )
        return None
    if phase not in ("continuous", "closed"):
        return None
    if not ok_fmt:
        return "stale_quote", "行情没报时点 · 核不了新鲜度(保守挂着 · 下一拍再核)"
    t_now = _hms(now)
    if phase == "closed":
        if tt < _CLOSE_HMS:
            return "stale_quote", f"报价时刻 {tt} 早于 15:00:00(收盘集合竞价结果还没到)"
        return None
    seg = _PM_OPEN_HMS if t_now >= _PM_OPEN_HMS else _AM_OPEN_HMS
    ref = tt
    if tt < seg:
        auction_px = (
            seg == _AM_OPEN_HMS
            and tt >= _AUCTION_HMS
            and created_at is not None
            and _hms(created_at) < _AUCTION_HMS
        )
        if not auction_px:
            what = "午休前" if seg == _PM_OPEN_HMS else "竞价"
            return "stale_quote", f"报价时刻 {tt} 早于本段开始 {seg}({what}的价 · 等下一拍)"
        # 09:25 前发出的指令认竞价撮合价:那个价到 09:30:00 连续竞价开始前都算当前价
        ref = _AM_OPEN_HMS
    age = _secs(t_now) - _secs(ref)
    if age > QUOTE_MAX_AGE_SEC:
        return (
            "stale_quote",
            f"报价时刻 {tt} 比现在旧 {age} 秒(> {QUOTE_MAX_AGE_SEC} 秒 · 行情口滞后)",
        )
    return None


# ── 可成交判据(纯函数)────────────────────────────────────────────────


@dataclass
class FillJudge:
    ok: bool
    reason: str | None = None  # REST_REASONS 键 · ok 时 None
    price: float | None = None  # 成交价(ok)/ 读到的现价(挂着)
    note: str | None = None
    #: 成交股数(ok 时 · 现金只够一部分 ⇒ 少于指令股数 · 见 `cash_capped`)
    shares: float | None = None
    #: 现金只够一部分:{orig, filled, cash}(卡面 / 指令账印「现金只够 N 股(原算 M 股)」)
    cash_capped: dict[str, Any] | None = None
    #: 那一刻读到的现价(成交价按限价记时与 `price` 不同 · None ⇒ 同 `price`)
    px_now: float | None = None
    #: 成交价口径:`last` 现价 / `limit` 指令限价(挂单被行情穿过 · 2026-11-12 用户拍板)
    price_basis: str | None = None

    def as_detail(self, *, limit: float | None, phase: str, now: datetime) -> dict[str, Any]:
        return {
            "reason": self.reason,
            "reason_cn": REST_REASONS.get(self.reason or "", self.reason),
            "price_now": self.px_now if self.px_now is not None else self.price,
            "limit": limit,
            "phase": phase,
            "note": self.note,
            "cash_capped": self.cash_capped,
            "at": now.isoformat(timespec="seconds"),
        }


def _sealed(price: float, edge: float | None, book_px: Any, book_hand: Any) -> bool:
    """贴板 ∧ 对手一档没有量 = 封死(盘口读不到 ⇒ 贴板即按封死)."""
    if edge is None or abs(price - edge) > _EPS:
        return False
    px, hand = _f(book_px), _f(book_hand)
    if px is None or hand is None:
        return True
    return hand <= 0 or abs(px - edge) > _EPS


# rule:exec.desk_auto_fill
def judge_fill(
    *,
    side: str,
    limit: float | None,
    counterparty: bool,
    quote: dict[str, Any] | None,
    trade_date: date,
    shares: float | None,
    sellable: float | None = None,
    cash: float | None = None,
    phase: str = "continuous",
    code: str | None = None,
    now: datetime | None = None,
    created_at: datetime | None = None,
    rest_cross: bool = False,
) -> FillJudge:
    """这一刻能不能成交(纯函数 · 施工单 §5.1 判据 + 现金一条 · 见模块头).

    🔴 现金(总控 11-11 对齐 ① · 「当作真实的交易」):账本现金不许变负 ⇒ 买入股数 = min(指令股数, 可用现金买得起的最大
    合法申报量 · 板别最小单位 `quick_check.round_buy_lot`);一手都买不起 ⇒ 不成交(原因「现金不足 · 缺口 X」);卖出不受影响。

    🔴 `rest_cross`(2026-11-12 用户拍板(略)):这张单上一拍已挂着(原因 ∈ `CROSS_AT_LIMIT_REASONS`)、本拍被
    行情穿过 ⇒ 成交价 = 指令自己的限价(买 = 上限价 · 卖 = 下限价)· 现金上限按这个价算;对手价类(无限价)照旧按现价。

    `now` 给了 ⇒ 核报价时刻(`quote_time_check` · 生产入口 `fill_row` 必传);不给 ⇒ 只核日期(纯判据单测用)。
    """
    q = quote or {}
    px = _f(q.get("price"))
    if not q or px is None or px <= 0:
        return FillJudge(False, "no_quote")
    q_td = str(q.get("trade_date") or "").replace("-", "")
    if len(q_td) == 8 and q_td != trade_date.strftime("%Y%m%d"):
        return FillJudge(False, "stale_quote", px, f"实时口报的是 {q.get('trade_date')}")
    if now is not None and len(q_td) != 8:
        # 🔴 2026-11-12 傍晚批(主会话续派):口没报日期 ⇒ 核不了是不是今天的价(盘前口报的是上一交易日 · 应急口日期解析失败时为空)·
        #   原先日期为空就跳过日期核,开盘竞价段再遇上没报时点 ⇒ 上一交易日的价照算新鲜 ⇒ 保守挂着(生产入口 `fill_row` 必传 now)
        return FillJudge(False, "stale_quote", px, "行情没报日期 · 核不了是哪天的价(保守挂着)")
    if now is not None:
        stale = quote_time_check(phase, q.get("trade_time"), now, created_at)
        if stale:
            return FillJudge(False, stale[0], px, stale[1])
    elif phase == "open_auction":
        tt = str(q.get("trade_time") or "")
        if len(tt) >= 8 and tt[:8] < "09:25:00":
            return FillJudge(False, "phase_pre", px, f"口报时点 {tt[:8]} 还没撮合")
    status = str(q.get("trade_status") or "")
    if status and status != "交易":
        return FillJudge(False, "suspended", px, status)
    if not shares or shares <= 0:
        return FillJudge(False, "no_shares", px)
    # 成交价口径:挂着的限价单被行情穿过 ⇒ 限价;其余 ⇒ 现价
    at_limit = bool(rest_cross and not counterparty and limit is not None and limit > 0)
    basis = "limit" if at_limit else "last"
    if side == "buy":
        if _sealed(px, _f(q.get("limit_up")), q.get("ask1_price"), q.get("ask1_hand")):
            return FillJudge(False, "sealed_up", px)
        if not counterparty and limit is not None and px > limit + _EPS:
            return FillJudge(False, "not_reached", px, f"现价 {px:g} > 限价 {limit:g}")
        tp = float(limit) if at_limit and limit is not None else px
        if cash is not None and shares * tp > cash + 0.5:
            from src.core.quick_check import min_buy_lot, round_buy_lot

            # rule:cash.not_a_floor(机器记成交时以可用现金为上限 · 不记负现金)
            can = round_buy_lot(code or "", int(max(0.0, cash) / tp)) if code else 0
            can = min(can, int(shares))
            if can <= 0:
                lot = min_buy_lot(code or "")
                gap = lot * tp - max(0.0, cash)
                return FillJudge(
                    False,
                    "cash",
                    px,
                    f"现金不足 · 缺口 {gap:,.0f}(一手 {lot} 股需 {lot * tp:,.0f} > 现金 {cash:,.0f} · 先卖的成交后下一拍再核)",
                )
            return FillJudge(
                True,
                None,
                tp,
                f"现金只够 {can:,} 股(原算 {int(shares):,} 股 · 现金 {cash:,.0f})",
                shares=float(can),
                cash_capped={"orig": int(shares), "filled": can, "cash": round(cash, 2)},
                px_now=px,
                price_basis=basis,
            )
        return FillJudge(True, None, tp, shares=float(shares), px_now=px, price_basis=basis)
    if _sealed(px, _f(q.get("limit_down")), q.get("bid1_price"), q.get("bid1_hand")):
        return FillJudge(False, "sealed_down", px)
    if not counterparty and limit is not None and px < limit - _EPS:
        return FillJudge(False, "not_reached", px, f"现价 {px:g} < 限价 {limit:g}")
    if sellable is not None and shares > sellable + 0.5:
        return FillJudge(False, "t1", px, f"今日可卖 {sellable:,.0f} 股 < 指令 {shares:,.0f} 股")
    tp = float(limit) if at_limit and limit is not None else px
    return FillJudge(True, None, tp, shares=float(shares), px_now=px, price_basis=basis)


# ── 在途指令 ─────────────────────────────────────────────────────────

_SQL_INFLIGHT = """
SELECT dd.decision_id::text AS did, dd.code, dd.action, dd.created_at, dd.trade_date, dd.fill_status,
       dd.quick_check -> 'facts' ->> 'shares' AS qc_shares,
       dd.quick_check -> 'facts' ->> 'ref_price' AS qc_ref,
       dd.quick_check ->> 'purpose' AS qc_purpose,
       dd.quick_check -> 'facts' ->> 'rotation_exempt' AS qc_rot,
       dd.quick_check -> 'facts' ->> 'amount' AS qc_amount, dd.rotation_of::text AS rotation_of,
       dd.quick_check -> 'facts' ->> 'equity' AS qc_equity,
       dd.basis_kind,
       dd.fill_detail ->> 'reason' AS prev_reason, dd.fill_detail ->> 'rest_from' AS prev_rest_from,
       dd.fill_detail -> 'floor_events' AS floor_events,
       dd.price_trace, d.action_type::text AS pg_action,
       d.source_chain ->> 'price' AS px, d.source_chain ->> 'quantity_shares' AS qs,
       COALESCE(d.account_id, 'main') AS acct, COALESCE(d.t_isolated, false) AS t_isolated,
       d.stop_loss_trigger AS stop,
       (SELECT e ->> 'order_style' FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
         WHERE e ->> 'audit' = 'dec283_directive' ORDER BY e ->> 'at' DESC LIMIT 1) AS order_style
  FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id
 WHERE dd.trade_date = %(d)s AND dd.trade_date >= %(era)s
   AND d.voided_at IS NULL AND d.actually_executed IS NOT TRUE
   AND COALESCE(dd.user_response, '') <> 'vetoed'
   AND (dd.fill_status IS NULL OR dd.fill_status = 'resting')
   AND (%(did)s::text IS NULL OR dd.decision_id::text = %(did)s::text)
 ORDER BY dd.created_at
"""


def side_of(action: str | None) -> str:
    return "buy" if str(action or "") in _BUY_ACTIONS else "sell"


def inflight_rows(conn: Any, d: date, decision_id: str | None = None) -> list[dict[str, Any]]:
    """当日在途指令(未作废 · 未撤回 · 未成交 · 未被否决 · 直接成交期内)· 卖在前、买在后(卖出回笼的现金同一拍可用)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_INFLIGHT, {"d": d, "era": AUTO_FILL_FIRST_TRADE_DAY, "did": decision_id})
        rows = [dict(r) for r in cur.fetchall()]
    return sorted(
        rows, key=lambda r: (0 if side_of(r.get("action")) == "sell" else 1, r["created_at"])
    )


# rule:desk.directive_price_range
def directive_limit(row: dict[str, Any]) -> tuple[float | None, bool]:
    """(限价, 是否对手价):区间指令的限价端已在写口落进 `source_chain.price`(买 = 上沿 · 卖 = 下沿)."""
    if str(row.get("order_style") or "") == "counterparty":
        return None, True
    lim = _f(row.get("px")) or _f(row.get("qc_ref"))
    return lim, lim is None


def _one(conn: Any, sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        r = cur.fetchone()
    return dict(r) if r else None


def directive_shares(conn: Any, row: dict[str, Any]) -> tuple[float | None, float | None]:
    """(指令股数, 持股)· 卖出 / 清仓没写股数 ⇒ 全部持股;买入只认写口落的股数(快核折算的也算)."""
    qs = _f(row.get("qs")) or _f(row.get("qc_shares"))
    if side_of(row.get("action")) == "buy":
        return qs, None
    h = _one(
        conn,
        "SELECT quantity_shares FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL LIMIT 1",
        (str(row["code"]), str(row.get("acct") or "main")),
    )
    held = _f((h or {}).get("quantity_shares"))
    if qs is None and str(row.get("pg_action") or "") in _SELL_FULL_PG:
        qs = held
    return qs, held


# rule:t1.share_based
def _sellable(conn: Any, code: str, acct: str, d: date) -> float | None:
    """T+1 按份额:今日可卖 = 持有 − 今日买入锁定(`holdings.sellable_shares_today` 单一真相 · DEC-213 §1.1)."""
    from src.db.holdings import sellable_shares_today

    s = sellable_shares_today(conn, code=code, account_id=acct, today=d)
    # 🔴 2026-11-12 傍晚批(T 路报 · 主会话续派):T+0 交收的 ETF(跨境 / 债券 / 商品 / 货币 · `board_rules.etf_settle` 按名认)当日买入可卖 ——
    #   与写口闸门 7(`record_decision._validate_t1_enforce`)和持仓分发的 T+1 核同一个判法 `record_decision.etf_is_t0`(读不到名 ⇒ 按 T+1 ·
    #   fail-closed);原先这里不认 ⇒ 写口放行的当天卖单,成交那一拍按 T+1 挂到收盘过期。个股 / 股票型 ETF 照旧 T+1(判法返 False)
    if s.get("held") is not None:
        from src.mcp_servers.record_decision import etf_is_t0

        if etf_is_t0(conn, code):
            return s.get("held")
    return s.get("sellable")


def _cash(conn: Any, acct: str, *, lock: bool = False) -> float | None:
    """账户现金 · `lock` ⇒ 锁账户行到本事务结束(walk-3 F4:MCP 即时成交与调度器挂单扫同秒读同一份现金 ⇒ 两笔各判买得起 ⇒ 负现金;
    锁住后第二笔等第一笔提交再读,读到的是扣过的现金 · 锁序与 `execution_book.book_execution` 同:先账户行、后决策行)."""
    sql = "SELECT cash FROM accounts WHERE account_id = %s" + (" FOR UPDATE" if lock else "")
    return _f((_one(conn, sql, (acct,)) or {}).get("cash"))


def mark_resting(conn: Any, did: str, detail: dict[str, Any], *, bump: bool = False) -> None:
    """挂着:原因进 fill_detail;状态**第一次**变成 resting 才推进 fill_status_at(事件流只报一次 · 原因变了不刷屏).

    `bump` ⇒ 已在挂着也推进一次游标(成交前重核底线没过 · 同一张单同一条底线只推一次 · walk-3 F1)。
    `fill_detail.floor_events`(已报过的底线键)跨拍保留,不随每拍的原因覆盖掉。
    """
    with conn.transaction():
        conn.execute(
            "UPDATE desk_directives SET "
            "fill_status_at = CASE WHEN fill_status IS DISTINCT FROM 'resting' OR %s THEN now() ELSE fill_status_at END, "
            "fill_status = 'resting', "
            "fill_detail = jsonb_strip_nulls(jsonb_build_object('floor_events', fill_detail -> 'floor_events')) || %s::jsonb "
            "WHERE decision_id = %s::uuid AND (fill_status IS NULL OR fill_status = 'resting')",
            (bool(bump), json.dumps(detail, ensure_ascii=False, default=str), did),
        )


class _QuoteCache:
    """重核底线的取价缓存(复评 11-12 #2):锁外 `fetching` 取价并记下;锁内 `cached` 只读记下的价 —— **锁内不许有网络调用**
    (账户行锁被一次 iFinD 取价拖住 ⇒ 别的成交与止损代卖全在等)。锁内缺价的码 ⇒ 不取(持仓按持仓表现价 / 成本估 · 同快核的读失败口径)."""

    def __init__(self, code: str, quote: dict[str, Any] | None, quote_fn: QuoteFn | None) -> None:
        self.code = code
        self.quote_fn = quote_fn
        self.seen: dict[str, dict[str, Any]] = {code: quote} if quote else {}
        #: 低项 M5:锁前取价失败 / 有码没取到 ⇒ 这一次重核的权益是按持仓表价估的(成交留痕记一格)
        self.missed: list[str] = []

    def fetching(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        miss = [c for c in codes if c not in self.seen]
        if miss:
            try:
                self.seen.update(dict((self.quote_fn or default_quotes)(miss) or {}))
            except Exception:
                self.missed.extend(miss)
                raise
            self.missed.extend(c for c in miss if c not in self.seen)
        return {c: self.seen[c] for c in codes if c in self.seen}

    def equity_basis_note(self) -> str | None:
        """取价失败 / 缺价 ⇒「权益估值用的是持仓表价(取价失败)」+ 缺的码;都取到 ⇒ None."""
        miss = sorted({c for c in self.missed if c != self.code})
        return f"权益估值用的是持仓表价(取价失败:{' / '.join(miss[:6])})" if miss else None

    def cached(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        return {c: self.seen[c] for c in codes if c in self.seen}


def _floor_quote_fn(code: str, quote: dict[str, Any] | None, quote_fn: QuoteFn | None) -> QuoteFn:
    """重核底线用的取价:本票用这一拍已取到的价(不重取)· 其余(持仓 / 线成员)照常取."""

    def _qf(codes: list[str]) -> dict[str, dict[str, Any]]:
        miss = [c for c in codes if not (c == code and quote)]
        out = dict((quote_fn or default_quotes)(miss) or {}) if miss else {}
        if quote:
            out[code] = quote
        return out

    return _qf


# rule:floors.quick_check_buy_side
def fill_floor_recheck(
    conn: Any,
    row: dict[str, Any],
    *,
    shares: float,
    price: float,
    now: datetime,
    quote: dict[str, Any] | None,
    quote_fn: QuoteFn | None = None,
    no_fetch: bool = False,
) -> dict[str, str] | None:
    """挂着的买单可成交那一拍重核新增敞口底线(walk-3 F1 · 0-LLM)· 不过 ⇒ 返第一条 {key, msg};过 ⇒ None.

    `no_fetch`(持账户行锁时)⇒ 取价只走调用方给的 `quote_fn`(缓存 · 不联网 · 复评 #2)。

    入口与出指令时同一个(`load_context` + `quick_check`),只取 `FILL_RECHECK_KEYS` 那几条(含未知态 · 未知态买入侧拒);
    换仓买腿的豁免要出指令时快核给过(`facts.rotation_exempt`)**且**配对卖单
    这一刻已成交(`rotation_sell_filled` · 评审 #5);档位总仓比较前从在途买入里减掉本单自己的金额(评审 #2);
    做T 先买腿照出指令时的用途(`purpose='t_buy'` ⇒ 不受这几条)。上下文读失败 ⇒ 按未知态不成交(下一拍再核)。
    """
    from src.core.quick_check import OrderIntent, quick_check
    from src.db.desk_floors import load_context

    code = str(row["code"])
    try:
        with conn.transaction():  # savepoint:读失败不毒化外层事务
            ctx = load_context(
                conn,
                code=code,
                account_id=str(row.get("acct") or "main"),
                now=now,
                quote_fn=quote_fn
                if (no_fetch and quote_fn)
                else _floor_quote_fn(code, quote, quote_fn),
            )
    except Exception as e:  # noqa: BLE001 · 未知态 ⇒ 这一拍不成交(买入侧未知态拒 · 不静默放行)
        logger.warning(
            f"desk_fill · {str(row.get('did'))[:8]} {code} 成交前重核底线读不到上下文 · {type(e).__name__}: {e!s:.100}"
        )
        return {"key": "data_unknown", "msg": f"成交前重核底线读不到上下文({type(e).__name__})"}
    # 评审 11-12 #2:「在途买入」(`_pending_buys`)里含本单自己出指令时的金额 ⇒ 减掉再比档位总仓(不把自己算两遍)
    own = _f(row.get("qc_amount"))
    if own and own > 0:
        ctx.reserved_cash = max(0.0, float(ctx.reserved_cash or 0.0) - own)
        # 集成评审 M1:同码在途里也含本单自己 ⇒ 减掉(单只上限按「持仓 + 别的同码在途 + 本单」比)
        _pbc = dict(getattr(ctx, "pending_amount_by_code", None) or {})
        if code in _pbc:
            _pbc[code] = max(0.0, float(_pbc[code]) - own)
            ctx.pending_amount_by_code = _pbc
    _pt = row.get("price_trace") if isinstance(row.get("price_trace"), dict) else {}
    _sz = _f(((_pt or {}).get("sizing") or {}).get("target_pct"))
    rot = str(row.get("qc_rot") or "").lower() == "true" and rotation_sell_filled(conn, row)
    amount = float(shares) * float(price)
    intent = OrderIntent(
        code=code,
        side="buy",
        shares=int(shares),
        price=float(price),
        # 🔴 主会话亲核 M1(2026-11-23):以损定仓进了重核键之后,用户坚持的单(写口按 voice='owner' 免以损定仓 ·
        #    指令行照记机器上限)不能在成交那一拍被当成执行官的单再拦一次 —— 否则他坚持的买单挂着永远成交不了。
        #    voice 只管以损定仓这一条(`quick_check` 里唯一读它的地方),别的底线对他照拦。
        voice="owner" if str(row.get("basis_kind") or "") == "user_insist" else "ai",
        t_leg=str(row.get("qc_purpose") or "") == "t_buy",
        rotation_funding=(amount + 1.0) if rot else None,
        rotation_from="出指令时已核的换仓卖腿" if rot else None,
        sizing_target_pct=_sz,
        stop_price=_f(row.get("stop")),
    )
    res = quick_check(intent, ctx)
    hits = [f for f in res.fails if f.get("key") in FILL_RECHECK_KEYS]
    # 🔴 最终增量评审(2026-11-23):单只上限 / 以损定仓两条的**纯漂移**不拦 —— 权益取 max(此刻, 出指令时)、本单金额取
    #    min(股数 × 成交价, 出指令时),同码叠单(持仓 + 别的同码在途)照拦;写口的判法不动,只在重核这两条上换这两个数
    if any(f.get("key") in DRIFT_TOLERANT_KEYS for f in hits):
        import dataclasses

        qc_eq = _f(row.get("qc_equity"))
        eq2 = (
            max(x for x in (ctx.equity, qc_eq) if x is not None)
            if (ctx.equity or qc_eq)
            else ctx.equity
        )
        amt2 = min(amount, own) if (own and own > 0) else amount
        px2 = (amt2 / float(shares)) if shares else float(price)
        res2 = quick_check(
            dataclasses.replace(intent, price=float(px2)), dataclasses.replace(ctx, equity=eq2)
        )
        hits = [f for f in hits if f.get("key") not in DRIFT_TOLERANT_KEYS] + [
            f for f in res2.fails if f.get("key") in DRIFT_TOLERANT_KEYS
        ]
    return dict(hits[0]) if hits else None


def rotation_sell_filled(conn: Any, row: dict[str, Any]) -> bool:
    """换仓买腿的配对卖单今天已成交?(评审 11-12 #5)· 挂着 / 撤回 / 作废 / 读不到 ⇒ False(这一拍不享换仓豁免 · 按普通买单重核).

    出指令时快核的换仓豁免 = 「钱来自卖掉一只庭判要清的仓」—— 成交那一拍配对卖单还没卖出去,净敞口就是在增加。
    """
    rot_of = str(row.get("rotation_of") or "")
    if not rot_of:
        return False
    try:
        with conn.transaction():
            r = _one(
                conn,
                "SELECT dd.fill_status, d.actually_executed, d.voided_at FROM desk_directives dd "
                "JOIN decisions d ON d.decision_id = dd.decision_id WHERE dd.decision_id = %s::uuid",
                (rot_of,),
            )
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不享豁免(保守 · 这一拍按普通买单核)
        logger.warning(
            f"desk_fill · 换仓配对卖单读不到 {rot_of[:8]} · {type(e).__name__}: {e!s:.80}"
        )
        return False
    if not r or r.get("voided_at") is not None:
        return False
    return str(r.get("fill_status") or "") == FS_FILLED or r.get("actually_executed") is True


def mark_withdrawn(conn: Any, did: str, *, why: str, by: str | None = None) -> None:
    """撤回 / 改挂取代 ⇒ 不再成交(写口同事务调 · 列缺失只 warning · 不拖垮撤回)."""
    try:
        with conn.transaction():
            conn.execute(
                "UPDATE desk_directives SET fill_status = 'withdrawn', fill_status_at = now(), "
                "fill_detail = COALESCE(fill_detail, '{}'::jsonb) || jsonb_build_object('withdrawn', %s::text, 'by', %s::text) "
                "WHERE decision_id = %s::uuid AND (fill_status IS NULL OR fill_status = 'resting')",
                (why[:200], by, did),
            )
    except Exception as e:  # noqa: BLE001 · 0331 未迁 ⇒ 撤回照常(作废口径 voided_at 仍在)
        logger.warning(
            f"desk_fill · 撤回标记写入失败(0331 未迁?)· {did[:8]} · {type(e).__name__}: {e!s:.100}"
        )


def mark_fill_voided(
    conn: Any,
    did: str,
    *,
    by: str,
    reason: str,
    fill_price: float | None = None,
    shares: float | None = None,
    executed_at: str | None = None,
) -> str | None:
    """冲正了指令自身那笔成交 ⇒ 指令行 `filled` → `voided`(`void_execution` 同事务调 · 不提交)· 返写成的状态(不是指令 / 不是已成交 ⇒ None).

    留痕进 `fill_detail.voided`:冲正时刻 · 谁冲的 · 原因 · 原成交价 / 股数 / 成交时刻 / 来源;`filled_at` / `fill_price` 清空
    (原值在留痕里)—— 读方按这两列认「成交了」的不会再认它。值集还没放宽(0336 未迁)⇒ 保存点回滚、退回 `withdrawn`
    并同样留痕(`fill_detail.voided.fallback`)· 列都没有(0331 未迁)⇒ 只 warning,不拖垮冲正。
    """
    detail_sql = (
        "COALESCE(fill_detail, '{}'::jsonb) || jsonb_build_object('voided', jsonb_build_object("
        "'at', now()::text, 'by', %(by)s::text, 'reason', %(reason)s::text, "
        "'fill_price', COALESCE(%(px)s::numeric, fill_price), 'shares', %(sh)s::numeric, "
        "'filled_at', COALESCE(%(at)s::text, filled_at::text), 'fill_source', fill_source, 'fallback', %(fb)s::boolean))"
    )
    params = {
        "by": by,
        "reason": reason[:200],
        "px": fill_price,
        "sh": shares,
        "at": executed_at,
        "did": did,
    }
    for status, fallback in ((FS_VOIDED, False), (FS_WITHDRAWN, True)):
        try:
            with conn.transaction():
                cur = conn.execute(
                    f"UPDATE desk_directives SET fill_status = %(st)s, fill_status_at = now(), "  # noqa: S608 · 列名常量
                    f"filled_at = NULL, fill_price = NULL, fill_detail = {detail_sql} "
                    "WHERE decision_id = %(did)s::uuid AND fill_status = 'filled'",
                    {**params, "st": status, "fb": fallback},
                )
                if not cur.rowcount:
                    return None
            if fallback:
                logger.warning(
                    f"desk_fill · {did[:8]} 冲正标记退回 withdrawn(0336 未迁 · 值集没有 voided)· 留痕在 fill_detail.voided"
                )
            return status
        except Exception as e:  # noqa: BLE001 · 先试 voided 再退 withdrawn · 都不行(0331 未迁)只 warning
            logger.warning(
                f"desk_fill · {did[:8]} 冲正标记 {status} 写入失败 · {type(e).__name__}: {e!s:.100}"
            )
    return None


#: 🪦 DEC-338 · 夜里买单的否决 / 未放行门随买单退场 ⇒ 机器不再因此撤回执行官的指令;常量只为旧撤回审计行的读方留着
#:   (`src/fetch/desk_selfcheck.py` 按它分组历史行 · 留给接缝清扫删)
PLAN_VETO_WITHDRAW_BY = "机器(夜里买单已被否决 · 台账 #1173)"


# 🪦 DEC-338 最后一轮清扫:否决后撤回 / 撤回卡 / 撤在途买入 / 挂单成交前重读单状态四个空壳
#    (`after_plan_veto_withdraw` · `push_plan_veto_withdraw_notices` · `withdraw_buys_for_vetoed_plan` · `plan_gate_fill_recheck`)
#    无调用方,连登记表 `desk.plan_gate_vetoed_unreleased` 的执行点一起删


def _is_first_seal(row: dict[str, Any]) -> bool:
    pt = row.get("price_trace")
    if isinstance(pt, str):
        try:
            pt = json.loads(pt)
        except ValueError:
            pt = None
    return isinstance(pt, dict) and pt.get("entry_class") == "first_seal"


# rule:desk.first_seal_three_kinds
# rule:desk.stop_one_effective
# rule:holding.basket
def fill_row(
    conn: Any,
    row: dict[str, Any],
    *,
    quote: dict[str, Any] | None,
    now: datetime,
    phase: str,
    via: str = "sweep",
    quote_fn: QuoteFn | None = None,
) -> dict[str, Any]:
    """核一张在途指令 ⇒ 可成交就记账(保存点内 · **不提交**)· 否则标挂着 · 返 {status, reason, price, booked?}.

    `via` = `instant`(写口即时 · 执行官回执里已看见 ⇒ 事件流不再唤醒)/ `sweep`(挂单扫 · 事件流报一行)/
    `unruled_auto`(卖出腿到价执行官没裁 ⇒ 机器照腿代卖 · 事件流报一行)。
    🔴 2026-11-12:① 挂着的限价单被行情穿过 ⇒ 按限价成交(`CROSS_AT_LIMIT_REASONS`);② 买单可成交那一拍先取账户行锁、
    再重核新增敞口底线(`fill_floor_recheck` · 写口即时那一路也核 · 评审 #4)、再按锁住的现金判成交(walk-3 F4)。
    """
    from src.db import execution_book as eb

    did = str(row["did"])
    side = side_of(row.get("action"))
    limit, cpty = directive_limit(row)
    acct = str(row.get("acct") or "main")
    d = now.astimezone(now_cn().tzinfo).date()
    shares, held = directive_shares(conn, row)
    # 挂单在「簿」里的状态:上一拍原因 ∈ 未到价 / 封死 ⇒ 就是它;上一拍原因不说明簿状态(行情不新鲜 / 底线没过 / 记账拒收 …)
    #   ⇒ 沿用再上一次的(`fill_detail.rest_from` · 每次挂着都写)。只在连续竞价段按限价成交 —— 集合竞价(开盘 / 收盘)
    #   撮合价对挂着的限价单也是统一价,照旧按那一刻的价(= 撮合价)
    prev = str(row.get("prev_reason") or "")
    prev_from = str(row.get("prev_rest_from") or "")
    book_state = (
        prev
        if prev in CROSS_AT_LIMIT_REASONS
        else (prev_from if prev_from in CROSS_AT_LIMIT_REASONS else None)
    )
    rest_cross = (
        row.get("fill_status") == FS_RESTING and book_state is not None and phase == "continuous"
    )

    def _rest_from(reason: str | None) -> str | None:
        return reason if reason in CROSS_AT_LIMIT_REASONS else book_state

    cash_read = _cash(conn, acct) if side == "buy" else None

    def _judge(cash: float | None) -> FillJudge:
        return judge_fill(
            side=side,
            limit=limit,
            counterparty=cpty,
            quote=quote,
            trade_date=d,
            shares=shares,
            sellable=_sellable(conn, str(row["code"]), acct, d) if side == "sell" else None,
            cash=cash,
            phase=phase,
            code=str(row["code"]),
            now=now,
            created_at=row.get("created_at"),
            rest_cross=rest_cross,
        )

    if side == "sell" and held is None:
        j = FillJudge(False, "no_holding", _f((quote or {}).get("price")))
    else:
        j = _judge(cash_read)
    stop = _f(row.get("stop"))
    # 🔴 集成评审 I-5:限价穿越成交按限价记(`j.price` = 本单限价),那一拍的现价可能已在止损之下 ⇒ 现价与可成交价任一 ≤ 止损都算
    _px_now = _f(getattr(j, "px_now", None))
    if (
        j.ok
        and side == "buy"
        and not bool(row.get("t_isolated"))
        and stop is not None
        and j.price is not None
        and (
            float(j.price) <= stop + _EPS or (_px_now is not None and float(_px_now) <= stop + _EPS)
        )
    ):
        # 🔴 W4d 回修二 G5:可成交价已在止损上或下方 ⇒ 这张买单的前提破了 ⇒ 不记成交、当日失效并留原因
        conn.execute(
            "UPDATE desk_directives SET fill_status = 'expired_unfilled', fill_status_at = now(), "
            "fill_detail = COALESCE(fill_detail, '{}'::jsonb) || %s::jsonb "
            "WHERE decision_id = %s::uuid AND (fill_status IS NULL OR fill_status = 'resting')",
            (
                json.dumps(
                    {
                        **j.as_detail(limit=limit, phase=phase, now=now),
                        "reason": "stop_breached",
                        "reason_cn": STOP_BREACHED_NOTE,
                        "stop": stop,
                        "note": STOP_BREACHED_NOTE,
                        "via": via,
                    },
                    ensure_ascii=False,
                    default=str,
                ),
                did,
            ),
        )
        return {
            "did": did,
            "code": row["code"],
            "status": FS_EXPIRED,
            "reason": "stop_breached",
            "price": j.price,
            "stop": stop,
        }
    cash_locked: float | None = None
    qc_cache: _QuoteCache | None = None
    if j.ok and side == "buy":
        # 评审 11-12 #4:先取账户行锁、再重核底线、再判成交(锁序与 `book_execution` 同:先账户行后决策行)——
        #   挂单扫与写口即时同秒各核各的,两张防守档新开单都会过「当日只做一只」(这条底线已随 DEC-338 退役 · 锁照旧护其余底线);锁住后第二张等第一张提交再核。
        #   写口即时那一路也在锁内重核(出指令时的快核在锁外跑过,与另一张的成交之间有窗口)
        # 复评 11-12 #2:持仓 / 线成员的取价(网络)在取锁**之前**做一遍(结果记进缓存)· 锁内重核只读缓存
        qc_cache = _QuoteCache(str(row["code"]), quote, quote_fn)
        _sh = float(j.shares if j.shares is not None else shares or 0)
        fill_floor_recheck(
            conn,
            row,
            shares=_sh,
            price=float(j.price or 0.0),
            now=now,
            quote=quote,
            quote_fn=qc_cache.fetching,
        )
        cash_locked = _cash(conn, acct, lock=True)
        fl = fill_floor_recheck(
            conn,
            row,
            shares=_sh,
            price=float(j.price or 0.0),
            now=now,
            quote=quote,
            quote_fn=qc_cache.cached,
            no_fetch=True,
        )
        if fl:
            seen = [str(x) for x in (row.get("floor_events") or []) if x]
            key = str(fl.get("key") or "floor")
            mark_resting(
                conn,
                did,
                {
                    **FillJudge(
                        False, "floor", j.px_now if j.px_now is not None else j.price
                    ).as_detail(limit=limit, phase=phase, now=now),
                    "reason_cn": f"{REST_REASONS['floor']}:{key} · {str(fl.get('msg') or '')[:120]}",
                    "floor_key": key,
                    "floor_msg": str(fl.get("msg") or "")[:300],
                    "rest_from": book_state,
                    "floor_events": sorted({*seen, key}),
                    **(
                        {"equity_basis": qc_cache.equity_basis_note()}
                        if qc_cache.equity_basis_note()
                        else {}
                    ),
                    "via": via,
                },
                bump=key not in seen,
            )
            return {
                "did": did,
                "code": row["code"],
                "status": FS_RESTING,
                "reason": "floor",
                "floor_key": key,
                "price": j.price,
            }
        # walk-3 F4:按锁住的现金再判(与无锁那次读数不同 = 另一个进程同秒刚记过一笔)
        if cash_locked != cash_read:
            j = _judge(cash_locked)
    if not j.ok and j.reason == "sealed_up" and side == "buy" and _is_first_seal(row):
        # 🔴 DEC-338 · 首封不排队:板封死而这张没成交 ⇒ 当日失效(不再按限价挂着等开板)
        conn.execute(
            "UPDATE desk_directives SET fill_status = 'expired_unfilled', fill_status_at = now(), "
            "fill_detail = COALESCE(fill_detail, '{}'::jsonb) || %s::jsonb "
            "WHERE decision_id = %s::uuid AND (fill_status IS NULL OR fill_status = 'resting')",
            (
                json.dumps(
                    {
                        **j.as_detail(limit=limit, phase=phase, now=now),
                        "note": FIRST_SEAL_SEALED_NOTE,
                        "via": via,
                    },
                    ensure_ascii=False,
                    default=str,
                ),
                did,
            ),
        )
        return {
            "did": did,
            "code": row["code"],
            "status": FS_EXPIRED,
            "reason": "first_seal_sealed",
            "price": j.price,
        }
    if not j.ok:
        mark_resting(
            conn,
            did,
            {
                **j.as_detail(limit=limit, phase=phase, now=now),
                "rest_from": _rest_from(j.reason),
                "via": via,
            },
        )
        return {
            "did": did,
            "code": row["code"],
            "status": FS_RESTING,
            "reason": j.reason,
            "price": j.price,
        }
    basis_cn = "限价(挂单被行情穿过)" if j.price_basis == "limit" else "现价"
    try:
        with conn.transaction():
            booked = eb.book_execution(
                conn,
                decision_id=did,
                fill_price=float(j.price or 0.0),
                quantity_shares=int(
                    round(float(j.shares if j.shares is not None else shares or 0))
                ),
                executed_at=now.isoformat(timespec="seconds"),
                note=(
                    f"desk_auto_fill · {phase} · 成交价 {j.price:g}({basis_cn}"
                    + (
                        f" · 现价 {j.px_now:g}"
                        if j.px_now is not None and j.px_now != j.price
                        else ""
                    )
                    + ")"
                    + (" · 对手价" if cpty else f" · 限价 {limit:g}" if limit is not None else "")
                ),
                fill_source=eb.FILL_SOURCE_AUTO,
                via=via,
            )
            if booked.get("booked"):
                # 成交价口径一格(限价 / 现价 · 2026-11-12)· 现金只够一部分 ⇒「现金只够 N 股(原算 M 股)」(总控 11-11 对齐 ①)
                extra: dict[str, Any] = {
                    "price_basis": j.price_basis or "last",
                    "price_now": j.px_now if j.px_now is not None else j.price,
                }
                if qc_cache is not None and qc_cache.equity_basis_note():
                    extra["equity_basis"] = qc_cache.equity_basis_note()
                if j.cash_capped:
                    extra.update({"cash_capped": j.cash_capped, "note": j.note})
                conn.execute(
                    "UPDATE desk_directives SET fill_detail = COALESCE(fill_detail, '{}'::jsonb) || %s::jsonb "
                    "WHERE decision_id = %s::uuid",
                    (json.dumps(extra, ensure_ascii=False, default=str), did),
                )
    except eb.ExecutionBookError as e:
        logger.warning(f"desk_fill · {did[:8]} {row['code']} 记账拒收 · {e.root_cause:.160}")
        mark_resting(
            conn,
            did,
            {
                **j.as_detail(limit=limit, phase=phase, now=now),
                "reason": "book_error",
                "reason_cn": REST_REASONS["book_error"],
                "note": e.root_cause[:300],
                "rest_from": book_state,
                "via": via,
            },
        )
        return {
            "did": did,
            "code": row["code"],
            "status": FS_RESTING,
            "reason": "book_error",
            "price": j.price,
        }
    if not booked.get("booked"):
        if str((booked.get("out") or {}).get("status") or "") == "voided_skip":
            # 读到在途之后、锁行之前被撤回 / 改挂取代 ⇒ 不记成交
            return {
                "did": did,
                "code": row["code"],
                "status": FS_WITHDRAWN,
                "reason": "voided",
                "price": j.price,
            }
        # 别的入口同一秒已记过(幂等 no-op)
        return {
            "did": did,
            "code": row["code"],
            "status": FS_FILLED,
            "reason": "already",
            "price": j.price,
        }
    if side == "buy":
        # 🔴 全盘复盘 12-03 · B4:首笔买入成交那一拍冻结所属对象的成员篮子(同一持仓周期只冻一次 · 加仓不重冻 · 保存点 · 失败不影响记账)
        # 批 1 评审建议 2:import 也放进保护里 —— 冻结篮子任何一步失败都不得在记账之后冒出来
        try:
            from src.fetch.holding_basket import freeze_basket_safe
        except Exception as e:  # noqa: BLE001 · 可见降级:只记日志 · 成交已记账不受影响
            logger.warning(
                f"desk_fill · 篮子模块载入失败 · 跳过冻结 · {type(e).__name__}: {e!s:.120}"
            )
        else:
            freeze_basket_safe(conn, decision_id=did, now=now)
    return {
        "did": did,
        "code": row["code"],
        "status": FS_FILLED,
        "reason": None,
        "price": j.price,
        "shares": j.shares if j.shares is not None else shares,
        "side": side,
        "cash_capped": j.cash_capped,
        "price_basis": j.price_basis or "last",
        "booked": booked,
    }


def flush_cash_alarms() -> None:
    """事务提交 / 回滚之后发收集到的现金流水 P0 卡(评审 11-12 #9 · `record_decision.flush_cash_alarms` · 失败只日志)."""
    try:
        from src.mcp_servers.record_decision import flush_cash_alarms as _flush

        _flush()
    except Exception as e:  # noqa: BLE001 · 告警出口失败不反噬成交路径
        logger.error(f"desk_fill · 现金流水 P0 发送失败 · {type(e).__name__}: {e!s:.100}")


def finish_fills(results: list[dict[str, Any]]) -> None:
    """提交之后跑记账的后续钩子(预案连线 · 论点 seed)· 失败只 warning(成交事实已落库)."""
    from src.db import execution_book as eb

    flush_cash_alarms()

    for r in results:
        bk = r.get("booked")
        if not bk:
            continue
        try:
            r["receipt"] = eb.finish_execution(bk)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"desk_fill · {str(r.get('did'))[:8]} 成交后续钩子失败 · {type(e).__name__}: {e!s:.120}"
            )
        r.pop("booked", None)


def fill_one(
    conn: Any,
    decision_id: str,
    *,
    now: datetime | None = None,
    quote_fn: QuoteFn | None = None,
    via: str = "instant",
) -> dict[str, Any]:
    """即时成交(写口提交指令之后调 · 同一判据同一记账)· 调用方 commit 后调 `finish_fills([res])`.

    非连续竞价时段 ⇒ 不核,标挂着(原因写清等到哪个时点);当日不在直接成交期 ⇒ `skipped`。
    `via='unruled_auto'`(到价没裁 · 机器照腿代卖)⇒ 事件流照报(执行官没看过这张)。
    """
    n = now or now_cn()
    d = n.astimezone(now_cn().tzinfo).date()
    if d < AUTO_FILL_FIRST_TRADE_DAY:
        return {"did": decision_id, "status": "skipped", "reason": "pre_era"}
    rows = inflight_rows(conn, d, decision_id)
    if not rows:
        return {"did": decision_id, "status": "skipped", "reason": "not_inflight"}
    row = rows[0]
    phase = session_phase(n)
    if not phase_checks(phase, row.get("created_at"), n):
        reason = f"phase_{phase}"
        mark_resting(
            conn,
            decision_id,
            {
                **FillJudge(False, reason).as_detail(
                    limit=directive_limit(row)[0], phase=phase, now=n
                ),
                "via": via,
            },
        )
        return {
            "did": decision_id,
            "code": row["code"],
            "status": FS_RESTING,
            "reason": reason,
            "price": None,
        }
    try:
        qmap = (quote_fn or default_quotes)([str(row["code"])]) or {}
    except Exception as e:  # noqa: BLE001 · 实时口失败 ⇒ 挂着(挂单扫下一拍再核)
        logger.warning(
            f"desk_fill · 即时成交取价失败 {row['code']} · {type(e).__name__}: {e!s:.100}"
        )
        qmap = {}
    return fill_row(
        conn,
        row,
        quote=qmap.get(str(row["code"])),
        now=n,
        phase=phase,
        via=via,
        quote_fn=quote_fn,
    )


def expire_unfilled(conn: Any, d: date, *, keep: list[str] | None = None) -> int:
    """当日 15:00 后:仍在途的指令标 `expired_unfilled`(指令当日有效)· `keep` = 这一拍先不过期的指令(收盘拍行情口没跟上 · 下一拍重试)."""
    cur = conn.execute(
        "UPDATE desk_directives dd SET fill_status = 'expired_unfilled', fill_status_at = now() "
        "FROM decisions d WHERE d.decision_id = dd.decision_id "
        "AND dd.trade_date = %s AND dd.trade_date >= %s "
        "AND d.voided_at IS NULL AND d.actually_executed IS NOT TRUE "
        "AND (dd.fill_status IS NULL OR dd.fill_status = 'resting') "
        "AND NOT (dd.decision_id::text = ANY(%s::text[]))",
        (d, AUTO_FILL_FIRST_TRADE_DAY, list(keep or [])),
    )
    return int(cur.rowcount or 0)


#: 前几日漏标过期时写进 fill_detail 的一句(面板 / 自评读得出「收盘那一拍没跑」)
_LATE_EXPIRE_NOTE = "当日收盘那一拍没跑(调度 / 电脑没开)· 次日第一拍补标过期"


# rule:exec.desk_auto_fill
def expire_overdue(conn: Any, d: date) -> int:
    """`d` 之前交易日仍在途的指令补标 `expired_unfilled`(评审 11-11 中 3 · 幂等 · 一条 UPDATE · 只动直接成交期内的行).

    当日 15:00:30 ~ 15:15 那几拍调度器或电脑没开 ⇒ 当日 `resting` 永远不转过期,面板 / 自评 / 汇总会一直显示「挂单中」;
    指令当日有效,过了那一天就不可能再成交 ⇒ 每拍开头顺手补标(已过期 / 成交 / 撤回的行不在途 ⇒ 不动)。
    """
    cur = conn.execute(
        "UPDATE desk_directives dd SET fill_status = 'expired_unfilled', fill_status_at = now(), "
        "fill_detail = COALESCE(dd.fill_detail, '{}'::jsonb) || jsonb_build_object('expired_late', %s::text) "
        "FROM decisions d WHERE d.decision_id = dd.decision_id "
        "AND dd.trade_date < %s AND dd.trade_date >= %s "
        "AND d.voided_at IS NULL AND d.actually_executed IS NOT TRUE "
        "AND (dd.fill_status IS NULL OR dd.fill_status = 'resting')",
        (_LATE_EXPIRE_NOTE, d, AUTO_FILL_FIRST_TRADE_DAY),
    )
    return int(cur.rowcount or 0)


# rule:exec.desk_auto_fill
def run_fill_tick(
    conn: Any, *, now: datetime | None = None, quote_fn: QuoteFn | None = None
) -> dict[str, Any]:
    """挂单扫一拍(作业体 · 每张指令各自提交 · 后一张出错不回滚前一张的成交)."""
    n = now or now_cn()
    d = n.astimezone(now_cn().tzinfo).date()
    phase = session_phase(n)
    out: dict[str, Any] = {"phase": phase, "checked": 0, "filled": 0, "resting": 0, "expired": 0}
    if d < AUTO_FILL_FIRST_TRADE_DAY:
        out["skipped"] = "pre_era"
        return out
    # 前几日漏标的过期先补(收盘那一拍没跑也不会永远「挂单中」)
    out["expired_late"] = expire_overdue(conn, d)
    conn.commit()
    if phase == "closed" and _hms(n) > CLOSE_IDLE_AFTER_HMS:
        out["skipped"] = "after_close"
        return out
    if phase == "closed" and _hms(n) < CLOSE_SETTLE_HMS:
        # 收盘集合竞价结果还没落到实时口 ⇒ 这一拍不核也不过期(15:01 那一拍核完再过期)
        out["skipped"] = "close_settling"
        return out
    rows = inflight_rows(conn, d)
    conn.commit()
    due = [r for r in rows if phase_checks(phase, r.get("created_at"), n)]
    results: list[dict[str, Any]] = []
    if due:
        codes = sorted({str(r["code"]) for r in due})
        try:
            qmap = (quote_fn or default_quotes)(codes) or {}
        except Exception as e:  # noqa: BLE001 · 这一拍没价 ⇒ 全部挂着,下一拍再核
            logger.warning(
                f"desk_auto_fill · 取价失败({len(codes)} 只)· {type(e).__name__}: {e!s:.120}"
            )
            qmap = {}
            out["quote_error"] = f"{type(e).__name__}: {e!s:.120}"
        for r in due:
            try:
                res = fill_row(
                    conn, r, quote=qmap.get(str(r["code"])), now=n, phase=phase, quote_fn=quote_fn
                )
                conn.commit()
            except Exception as e:  # noqa: BLE001 · 一张出错不拖垮其余(回滚这一张 · 下一拍再核)
                conn.rollback()
                flush_cash_alarms()  # 机器入口现金流水失败 = 整笔回滚 ⇒ 回滚之后再发 P0(评审 #9)
                logger.error(
                    f"desk_auto_fill · {str(r.get('did'))[:8]} 核价 / 记账异常 · {type(e).__name__}: {e!s:.160}"
                )
                res = {
                    "did": r.get("did"),
                    "code": r.get("code"),
                    "status": "error",
                    "reason": type(e).__name__,
                }
            results.append(res)
        finish_fills(results)
    if phase == "closed":
        # 收盘拍没核成的(报价时刻旧 / 没价 / 记账异常)先不过期,15:10 前每拍重试;核过而没到价 / 封死 / 现金不够的照常过期
        keep: list[str] = []
        if _hms(n) < CLOSE_RETRY_UNTIL_HMS:
            keep = [
                str(r["did"])
                for r in results
                if r.get("did")
                and (
                    r.get("status") == "error"
                    or (r.get("status") == FS_RESTING and r.get("reason") in _CLOSE_RETRY_REASONS)
                )
            ]
        out["expired"] = expire_unfilled(conn, d, keep=keep)
        if keep:
            out["close_retry"] = len(keep)
        conn.commit()
    out["checked"] = len(due)
    out["filled"] = sum(1 for r in results if r.get("status") == FS_FILLED)
    out["resting"] = sum(1 for r in results if r.get("status") == FS_RESTING)
    out["errors"] = sum(1 for r in results if r.get("status") == "error")
    out["fills"] = [
        {
            k: r.get(k)
            for k in (
                "did",
                "code",
                "side",
                "shares",
                "price",
                "status",
                "price_basis",
                "cash_capped",
            )
        }
        for r in results
        if r.get("status") == FS_FILLED and r.get("reason") is None
    ]
    return out



UNRULED_SELL_TASK_ID = "desk_unruled_auto_sell"
#: 事件流 / 指令账里认这一路的标签(`fill_detail.via`)
UNRULED_SELL_VIA = "unruled_auto"
UNRULED_SELL_REF = "unruled_auto_sell"
#: 幂等键(同一次到价只代卖一次 · `decisions.idempotency_key` 唯一)
UNRULED_SELL_IDEM_FMT = "desk_unruled_sell:{aid}"
UNRULED_SELL_TAG = "执行官未裁 · 机器照腿代卖"
#: 「卖一半」类腿(同单另一条已成交 ⇒ 卖剩余 · DEC-278 ⑧)· 复核点(`realize`)兜底不再是一半(派工单 C 组 C3),
#:   但它仍在这个集合里 —— 只为浮盈保护腿认「同单另一条已成交」(浮盈保护的机制不动 · C3.3)
_HALF_ROLES: frozenset[str] = frozenset({"realize", "profit_guard"})
_PARTIAL_ROLES: frozenset[str] = _HALF_ROLES | {"retail_takeover_tail"}
#: 全清腿:止损(结构止损 · 腿上写了比例按比例)· 到期 · 灾难止损(一律全清 · 派工单 C 组 C2)
_FULL_ROLES: frozenset[str] = frozenset({"stop", "time", "disaster"})


def _sell_lot(code: str, raw: float, held: int) -> int:
    """代卖这条路的卖出股数取整(纯函数 · 评审 11-12 #7):整数口径「应卖 = 持有 − 应留」按卖出申报规则向下取整.

    取整只经 `position_format.sell_lot_shares` 一个函数(派工单 C 组 C4.3 · 卡面量行与代卖同一个)。
    不足最小申报量 ⇒ 卖最小申报量(现持更少 ⇒ 一次卖完)。
    """
    from src.core.position_format import sell_lot_shares

    return sell_lot_shares(code, raw, held, under_lot="min_lot")


# rule:exec.desk_auto_fill
# rule:stop.two_kinds
# rule:holding.realize_checkpoint
def unruled_leg_shares(
    *,
    code: str,
    held: float | None,
    es: dict[str, Any] | None,
    leg_split_pct: float | None,
    terminal_pct: float | None,
    equity: float | None,
    price: float | None,
    sibling_filled: bool = False,
    downward: bool = True,
    terminal_from_leg: bool = True,
) -> tuple[int | None, str]:
    """这条卖出腿卖多少股(纯函数)→ (股数 | None, 依据一句).

    认法与执行卡「量」行(`trigger_scan_job._sell_quantity_line`)相同的几种腿形,但**股数在这里另算**(整数口径 · `_sell_lot`),
    且两种口径并存时按方向取:顺序 = 腿上写死的股数(隔夜低开离场腿 = 尾盘那笔)→ 出场结构比例腿(兑现 / 浮盈保护 / 尾盘分批 ·
    `split_pct` · 同单另一条「卖一半」已成交 ⇒ 卖剩余)→ 全清腿(止损 / 到期)→ 庭预案腿 `position_split_pct`(占现持 %)与
    腿 / 预案的终点权重(0 ⇒ 全清;>0 ⇒ 卖到该权重)—— 🔴 评审 11-12 #8:这两个都有且股数不同 ⇒ 向下保护腿取**较大**的
    (多卖 = 风险更小)、向上兑现腿取**较小**的,依据里写明差几股、取了哪一种 → 都没有 ⇒ None(腿上没写卖多少 · 机器不猜)。
    复评 #3:`terminal_from_leg=False`(终点权重是预案目标兜底来的 · 不是腿自己写的)⇒ 有 `position_split_pct` 时不参与比较。
    """
    h = int(held or 0)
    if h <= 0:
        return None, "没有持仓"
    es = es or {}
    role = str(es.get("role") or "")
    fixed = _f(es.get("shares"))
    if fixed and fixed > 0:
        # 🔴 派工单 CFIX 第 7 条:腿上写的股数武装时按整手向下取过(`shares_lot.from` = 原写的数)—— 原写的 ≥ 现持 ⇒ 这条腿要的是卖完 ⇒
        #    卖现持全部(零股随整仓一次卖 · 交易所规则:余额不足一手的部分一次性卖出);修前 N 股取成 1,000 卖、留 50 股零股
        _sl = es.get("shares_lot")
        _lot: dict[str, Any] = _sl if isinstance(_sl, dict) else {}
        _orig = _f(_lot.get("from"))
        if _orig is not None and _orig + 0.5 >= h:
            return (
                h,
                f"腿上写 {_orig:,.0f} 股 ≥ 现持 {h:,} 股 ⇒ 卖完(零股随整仓一次卖 · {role or '腿'})",
            )
        return min(int(fixed), h), f"腿上写死 {int(fixed):,} 股({role or '腿'})"
    if role == "realize":
        # 🔴 派工单 C 组 C3(规则 `holding.realize_checkpoint`):复核点没裁 ⇒ 兜底卖**持仓的三分之一**(一手取整 · 不足一手不卖)——
        #    腿上原先写的「卖 50%」(历史腿 `split_pct=0.5`)不再是兜底口径;同单浮盈保护腿已成交也不改这一条
        from src.core.position_format import lot_size_for, sell_lot_shares
        from src.db.trigger_ledger import REVIEW_POINT_DEFAULT_SELL_FRAC

        want = sell_lot_shares(code, h * REVIEW_POINT_DEFAULT_SELL_FRAC, h, under_lot="none")
        if want <= 0:
            return None, (
                f"复核点兜底卖持仓的三分之一 = {h * REVIEW_POINT_DEFAULT_SELL_FRAC:,.1f} 股 · 不足一手({lot_size_for(code)[0]} 股)⇒ 不卖"
            )
        return want, f"复核点没裁 ⇒ 兜底卖持仓的三分之一(现持 {h:,} ÷ 3 向下取整到手 = {want:,} 股)"
    if role == "disaster":
        return h, "灾难止损腿全清"
    if role == "stop":
        # 派工单 C 组 C2:结构止损没裁 ⇒ 照腿上写的比例代卖(腿上没写 = 全清)
        split_s = _f(es.get("split_pct"))
        if split_s and 0 < split_s < 1:
            return _sell_lot(
                code, h * split_s, h
            ), f"结构止损腿上写的比例 · 现持 {h:,} × {split_s * 100:.0f}%"
        # 🔴 派工单 CFIX 第 7 条:比例写在单的 legs[](`position_split_pct` · 0-100)而腿上没写 ⇒ 照单上的比例(修前无视 ⇒ 全清)
        if leg_split_pct is not None and 0 < leg_split_pct < 100 - 1e-6:
            return _sell_lot(
                code, h * float(leg_split_pct) / 100.0, h
            ), f"结构止损单上写的比例 · 现持 {h:,} × {leg_split_pct:g}%"
        return h, "止损腿全清"
    if role in _PARTIAL_ROLES:
        if sibling_filled and role in _HALF_ROLES:
            return h, "同单另一条「卖一半」腿已成交 ⇒ 卖剩余全部(DEC-278 ⑧)"
        split = _f(es.get("split_pct"))
        split = split if split and 0 < split <= 1 else 0.5
        return _sell_lot(code, h * split, h), f"现持 {h:,} × {split * 100:.0f}%({role})"
    if role in _FULL_ROLES:
        return h, f"{'止损' if role == 'stop' else '到期'}腿全清"
    by_split: tuple[int, str] | None = None
    if leg_split_pct is not None and leg_split_pct > 0:
        by_split = (
            (h, "庭写的卖出腿 100%(卖完)")
            if leg_split_pct >= 100 - 1e-6
            else (
                _sell_lot(code, h * float(leg_split_pct) / 100.0, h),
                f"现持 {h:,} × 庭写的卖出腿 {leg_split_pct:g}%",
            )
        )
    by_term: tuple[int, str] | None = None
    term_unknown = False
    if terminal_pct is not None:
        if terminal_pct <= 0:
            by_term = (h, "终点权重 0(全清)")
        elif equity and price and equity > 0 and price > 0:
            keep = round(float(terminal_pct) * float(equity) / float(price), 6)
            by_term = (
                (0, f"现持已在终点权重 {terminal_pct:.1%} 以下")
                if keep >= h
                else (
                    _sell_lot(code, h - keep, h),
                    f"卖到终点权重 {terminal_pct:.1%}(现持 {h:,} · 应留 {keep:,.0f})",
                )
            )
        else:
            term_unknown = True
    if by_split and by_term and not terminal_from_leg:
        return by_split
    if by_split and by_term:
        if by_split[0] == by_term[0]:
            return by_split
        pick = max(by_split, by_term) if downward else min(by_split, by_term)
        other = by_term if pick is by_split else by_split
        word = "取较大的(向下保护腿 · 多卖 = 风险更小)" if downward else "取较小的(向上兑现腿)"
        return pick[0], (
            f"{pick[1]} · 两种口径差 {abs(by_split[0] - by_term[0]):,} 股({other[1]} = {other[0]:,} 股)· {word}"
        )
    if by_split:
        return by_split
    if by_term:
        return by_term
    if term_unknown:
        return None, "终点权重腿 · 权益 / 价格读不到 ⇒ 股数算不出"
    return None, "腿上没写卖多少"


def _no_shares_note(basis: str) -> str:
    """代卖算不出 / 不该卖股数时卡上那一句:复核点不足一手 ⇒ 照说不卖(规则 `holding.realize_checkpoint`);其余 ⇒ 机器不猜股数."""
    if basis.startswith("复核点"):
        return f"{basis} · 机器不代卖"
    return f"{basis} ⇒ 机器不猜股数,不代卖"


def _js(v: Any) -> dict[str, Any]:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return {}
    return v if isinstance(v, dict) else {}


# rule:etf.beta_rebound
def unruled_leg_source(conn: Any, arrival: dict[str, Any]) -> dict[str, Any]:
    """到价行 → 腿上的量依据(扳机台账行 + 预案腿)· 读失败的项留空(股数算不出 ⇒ 不代卖 · 卡上写明)."""
    out: dict[str, Any] = {"es": {}, "leg_split_pct": None, "terminal_pct": None, "direction": None}
    tid, pid = arrival.get("trigger_id"), arrival.get("plan_id")
    leg = str(arrival.get("leg") or "")
    tl = (
        _one(
            conn,
            "SELECT trigger_id, leg, playbook_id::text AS pid, source_decision_id::text AS sdid, "
            "suggested_position_pct AS pct, mechanical_checks, trigger_type, value "
            "FROM trigger_ledger WHERE trigger_id = %s",
            (int(tid),),
        )
        if tid is not None
        else None
    )
    if tl is None and tid is None:
        # 🔴 全盘复盘 12-03 B-9(路 B 最小改动 · M018):没有台账腿的复核点(恐慌宽基第 3 个交易日 14:30 · `desk_jobs.write_panic_review_points`)
        #    把出场结构写在到价行 `facts.exit_structure`(role=realize)⇒ 照它算股数(兜底卖三分之一 · 不足一手不卖)
        _fx = _js(arrival.get("facts"))
        if isinstance(_fx.get("exit_structure"), dict):
            out["es"] = dict(_fx["exit_structure"])
    if tl:
        mc = _js(tl.get("mechanical_checks"))
        out["es"] = _js(mc.get("exit_structure"))
        out["terminal_pct"] = _f(tl.get("pct"))
        out["terminal_from_leg"] = out["terminal_pct"] is not None
        out["parent"] = tl.get("sdid")
        # 腿的方向(评审 11-12 #1 / #8):below = 向下保护腿(止损 / 证伪 / 浮盈保护回落 / 隔夜低开离场)· above = 向上
        _tt = str(tl.get("trigger_type") or "")
        out["direction"] = "down" if _tt == "below" else "up" if _tt == "above" else None
        out["line"] = _f(tl.get("value"))
        leg = leg or str(tl.get("leg") or "")
        pid = pid or tl.get("pid")
        if str(out["es"].get("role") or "") in _HALF_ROLES:
            sib = (
                _one(
                    conn,
                    "SELECT 1 AS x FROM trigger_ledger s WHERE s.playbook_id = %s::uuid AND s.trigger_id <> %s "
                    "AND s.disposed_action LIKE 'fill:%%' "
                    "AND s.mechanical_checks->'exit_structure'->>'role' = ANY(%s) LIMIT 1",
                    (str(pid), int(str(tid)), sorted(_HALF_ROLES)),
                )
                if pid
                else None
            )
            out["sibling_filled"] = sib is not None
    if pid:
        tp = _one(
            conn,
            "SELECT legs, target_position_pct, source_decision_id::text AS sdid FROM trade_plans "
            "WHERE plan_id = %s::uuid",
            (str(pid),),
        )
        if tp:
            out["parent"] = out.get("parent") or tp.get("sdid")
            legs = tp.get("legs")
            legs = json.loads(legs) if isinstance(legs, str) else legs
            for lg in legs if isinstance(legs, list) else []:
                if not isinstance(lg, dict):
                    continue
                hit = (tid is not None and str(lg.get("trigger_id") or "") == str(tid)) or (
                    tid is None and leg and str(lg.get("leg") or "") == leg
                )
                if hit:
                    out["leg_split_pct"] = _f(lg.get("position_split_pct"))
                    if out["direction"] is None:
                        _ltt = str(lg.get("trigger_type") or "")
                        _ops = [
                            str(c.get("op") or "")
                            for c in (_js(lg.get("mechanical_checks")).get("all") or [])
                            if isinstance(c, dict) and str(c.get("metric") or "") == "price"
                        ]
                        if _ltt == "below" or any(o in ("<", "<=") for o in _ops):
                            out["direction"] = "down"
                        elif _ltt == "above" or any(o in (">", ">=") for o in _ops):
                            out["direction"] = "up"
                    if not out["es"]:
                        out["es"] = _js(_js(lg.get("mechanical_checks")).get("exit_structure"))
                    break
            if out["terminal_pct"] is None:
                # 复评 #3:腿没写终点权重 ⇒ 用预案的目标权重兜底 —— 只在只有这一种口径时用,不参与两口径取大取小
                out["terminal_pct"] = _f(tp.get("target_position_pct"))
                out["terminal_from_leg"] = False
    out["leg"] = leg or None
    out["plan_id"] = str(pid) if pid else None
    return out


#: 代卖的终态(到价行写了这几种之一 ⇒ 不再碰)· `inflight`(被可成交在途卖单占满)与失败(没写事实)每拍重核
AUTO_SELL_TERMINAL: frozenset[str] = frozenset(
    {
        "filled",
        "resting",
        "error",
        "t1",
        "no_holding",
        "no_shares",
        "review",
        "after_close",
        "cleared",
    }
)
#: 机器代卖撤上方挂单的留痕(与执行官撤回 `desk_act.withdraw_directive` 同一口径:决策作废 + 指令账 withdrawn)
AUTO_SELL_WITHDRAW_BY = "机器代卖(desk_unruled_auto_sell)"


def inflight_sell_split(
    conn: Any, d: date, code: str, quote: dict[str, Any] | None, *, held: float
) -> tuple[list[tuple[str, float, float | None, str]], list[tuple[str, float, float | None, str]]]:
    """同票在途卖单 ⇒ (真在卖的, 到不了价的)· 各 [(指令号, 股数, 限价, 依据类)](评审 11-12 #1 · 依据类 = `basis_kind`).

    真在卖 = 对手价单 / 限价 ≤ 现价(此刻可成交)/ 跌停封死排队(上一拍原因 `sealed_down` 或现价贴跌停);
    到不了价 = 限价 > 现价(如上方止盈挂单)。现价读不到 ⇒ 一律算真在卖(不撤)。
    """
    px = _f((quote or {}).get("price"))
    dn = _f((quote or {}).get("limit_down"))
    occ: list[tuple[str, float, float | None, str]] = []
    can: list[tuple[str, float, float | None, str]] = []
    for r in inflight_rows(conn, d):
        if str(r.get("code")) != code or side_of(r.get("action")) != "sell":
            continue
        sh = float(directive_shares(conn, r)[0] or held)
        lim, cpty = directive_limit(r)
        sealed = str(r.get("prev_reason") or "") == "sealed_down" or (
            px is not None and dn is not None and abs(px - dn) <= _EPS
        )
        bk = str(r.get("basis_kind") or "")
        if cpty or lim is None or px is None or lim <= px + _EPS or sealed:
            occ.append((str(r["did"]), sh, lim, bk))
        else:
            can.append((str(r["did"]), sh, lim, bk))
    return occ, can


def quote_stale_reason(quote: dict[str, Any] | None, n: datetime) -> str | None:
    """这份报价配不配拿来分在途卖单 / 代卖(纯函数 · 低项 M7)· None = 新鲜;否则一句原因.

    与成交判据同一把新鲜度尺(`quote_time_check` · `QUOTE_MAX_AGE_SEC` · 按处理时刻的撮合时段);读不到价 / 不是今天的同样算不新鲜。
    """
    q = quote or {}
    if not q or _f(q.get("price")) is None:
        return "读不到价"
    q_td = str(q.get("trade_date") or "").replace("-", "")
    today = n.astimezone(now_cn().tzinfo).date().strftime("%Y%m%d")
    if len(q_td) == 8 and q_td != today:
        return f"报价是 {q.get('trade_date')} 的(不是今天)"
    if len(q_td) != 8:
        return "行情没报日期(核不了是不是今天的价)"
    stale = quote_time_check(session_phase(n), q.get("trade_time"), n, None)
    return stale[1] if stale else None


def withdraw_for_auto_sell(conn: Any, did: str, *, aid: int, now: datetime) -> str | None:
    """撤回一张到不了价的上方挂单(保护腿到价代卖 · 撤旧换新 · 调用方同事务)· 返撤成的指令号 / None(已不在途).

    与执行官撤回同一口径:决策 `voided_at` + `void_reason='desk_withdraw(…)'` + `update_log` 审计(`withdrawn_by` 标机器代卖)
    + 指令账 `fill_status='withdrawn'`(挂单扫不再核)。只撤未成交、未作废的。
    """
    from psycopg.types.json import Jsonb

    why = f"保护腿到价代卖 · 撤上方挂单(到价 #{aid})"
    cur = conn.execute(
        "UPDATE decisions SET voided_at = %s, void_reason = %s, "
        "update_log = COALESCE(update_log, '[]'::jsonb) || %s "
        "WHERE decision_id = %s::uuid AND voided_at IS NULL AND actually_executed IS NOT TRUE",
        (
            now,
            f"desk_withdraw({UNRULED_SELL_TASK_ID} {_hms(now)[:5]} 机器代卖撤回 · 未成交):{why}",
            Jsonb(
                [
                    {
                        "audit": "desk_withdraw",
                        "at": now.isoformat(timespec="seconds"),
                        "by": UNRULED_SELL_TASK_ID,
                        "withdrawn_by": AUTO_SELL_WITHDRAW_BY,
                        "reason": why,
                    }
                ]
            ),
            did,
        ),
    )
    if not cur.rowcount:
        return None
    mark_withdrawn(conn, did, why=why, by=AUTO_SELL_WITHDRAW_BY)
    return did


#: 复评三 11-12:收盘后宽限 —— 只给「截止落在 14:57:00 ~ 14:59:30 · 排队晚了几秒」的那几张按截止时刻落单赶收盘集合竞价
CLOSE_GRACE_FROM_HMS = "14:57:00"
CLOSE_GRACE_TO_HMS = "14:59:30"
CLOSE_GRACE_S = 120
#: 宽限内改写的下单时刻上限(收盘集合竞价 15:00 撮合之前)
CLOSE_ORDER_LAST_HMS = "14:59:59"


def effective_order_time(arrival: dict[str, Any], n: datetime) -> datetime | None:
    """代卖的下单时刻(纯函数 · 复评三 11-12)· None ⇒ 收盘后(`after_close` · 不代卖).

    - 处理时刻 < 15:00:00 ⇒ 就是处理时刻(不倒填 · 15:00 前的每拍重核不受影响)。
    - 处理时刻 ≥ 15:00:00 ⇒ 只有「到价行截止(看窗延期的先压到 14:59:30)落在 14:57:00 ~ 14:59:30 ∧ 处理时刻 − 截止 ≤ 2 分钟
      ∧ 到价在 15:00 之前」才按截止落单赶收盘价,下单时刻 = min(max(截止, 到价), 14:59:59);其余一律收盘后 —— 上午占满、
      截止 10:01:30 的行 15:00 之后才被重核捡起,真实市场里 15:00 后没有这张单(「当日 15:00 失效」),不许倒填一笔收盘价成交。
    `n` 应是**处理这一张时**的时刻(一次扫描连续处理多张、越过 15:00 的后几张按各自时刻判 · 调用方传)。
    """
    from src.core.arrival_router import close_capped_deadline

    if _hms(n) < _CLOSE_HMS:
        return n
    dl = arrival.get("deadline_at")
    if not isinstance(dl, datetime):
        return None
    cap = close_capped_deadline(dl, dl, "sell")
    fired = arrival.get("fired_at")
    if isinstance(fired, datetime) and _hms(fired) >= _CLOSE_HMS:
        return None
    if not (CLOSE_GRACE_FROM_HMS <= _hms(cap) <= CLOSE_GRACE_TO_HMS):
        return None
    if cap.astimezone(now_cn().tzinfo).date() != n.astimezone(now_cn().tzinfo).date():
        return None
    if (n - cap).total_seconds() > CLOSE_GRACE_S:
        return None
    t = max(cap, fired) if isinstance(fired, datetime) else cap
    bj = t.astimezone(now_cn().tzinfo)
    h, m, sec = (int(x) for x in CLOSE_ORDER_LAST_HMS.split(":"))
    return min(t, bj.replace(hour=h, minute=m, second=sec, microsecond=0))


def leg_trigger(conn: Any, arrival: dict[str, Any]) -> tuple[str | None, float | None]:
    """这条腿的方向与触发价(`unruled_leg_source` 同一份读法)· 认不出 ⇒ (None, None)(复评 #6 · 腿条件消失核)."""
    src = unruled_leg_source(conn, arrival)
    return src.get("direction"), _f(src.get("line"))


def _mark_arrival_auto_sell(conn: Any, aid: int, fact: dict[str, Any]) -> None:
    conn.execute(
        "UPDATE desk_arrival_pending SET facts = COALESCE(facts, '{}'::jsonb) || "
        "jsonb_build_object('auto_sell', %s::jsonb) WHERE arrival_id = %s",
        (json.dumps(fact, ensure_ascii=False, default=str), aid),
    )


# rule:exec.desk_auto_fill
def auto_sell_unruled(
    conn: Any,
    arrival: dict[str, Any],
    *,
    now: datetime | None = None,
    quote_fn: QuoteFn | None = None,
) -> dict[str, Any]:
    """卖出腿到价执行官没裁 ⇒ 机器照腿记一笔卖出(**不提交** · 调用方 commit 后 `finish_fills([out['fill']])`).

    返 `{status, note, shares?, did?, fill?}` · status ∈
    `filled` 已按现价卖出 / `resting` 挂单中(跌停封死 · 停牌 · 报价不新鲜 · 午休)/ `t1` 今日不可卖 / `no_holding` 没有持仓 /
    `no_shares` 腿上没写卖多少 / `inflight` 执行官已有卖出指令在途盖住了 / `review` 庭写的条件没过(执行复核卡 · 不代卖)/
    `already` 这次到价已代卖过(幂等)/ `skipped` 不在直接成交期或不是卖出腿 / `after_close` 15:00 之后才轮到(已收盘 · 未成交 ·
    明日开盘前重新评估)。到价行 `facts.auto_sell` 记这一格(幂等 + 补判看得到)。
    🔴 评审 11-12 #1「撤旧换新」:同票在途卖单分两类 —— 此刻可成交 / 对手价 / 跌停封死排队 = 真在卖 ⇒ 占用(不重复卖);
    限价高于现价、到不了价的挂单(如上方止盈单)⇒ **向下保护腿**要卖而可卖不够时,机器先把它们撤回(与执行官撤回同一口径 ·
    标机器代卖)再按腿上股数代卖,撤与卖同一事务;向上兑现腿遇在途卖单照旧不重复。被占满(`inflight`)与失败的,超时扫描每拍
    重核(`arrival_router.retry_unruled_sells`)—— 只有终态(`AUTO_SELL_TERMINAL`)才不再碰。
    """
    n = now or now_cn()
    d = n.astimezone(now_cn().tzinfo).date()
    aid = int(arrival["arrival_id"])
    code = str(arrival.get("code") or "")
    if d < AUTO_FILL_FIRST_TRADE_DAY or str(arrival.get("side") or "") != "sell":
        return {"status": "skipped", "note": "不在直接成交期 / 不是卖出腿"}
    td = arrival.get("trade_date")
    if isinstance(td, date) and td != d:
        # 往日到价行(调度器当时没跑 · 今天才扫到)⇒ 那一次到价的行情已过去,不拿今天的价替它卖(旧行为:P0 卡叫人)
        return {"status": "skipped", "note": f"往日({td})到价行 · 不代卖"}
    facts = _js(arrival.get("facts"))
    _prev = facts.get("auto_sell") if isinstance(facts.get("auto_sell"), dict) else None
    if _prev and str(_prev.get("status") or "") in AUTO_SELL_TERMINAL:
        return {**_prev, "status": "already", "was": _prev.get("status")}
    idem = UNRULED_SELL_IDEM_FMT.format(aid=aid)
    prior = _one(
        conn, "SELECT decision_id::text AS did FROM decisions WHERE idempotency_key = %s", (idem,)
    )
    if prior:
        return {"status": "already", "did": prior["did"], "note": "这次到价已代卖过(幂等)"}

    def _done(fact: dict[str, Any]) -> dict[str, Any]:
        _mark_arrival_auto_sell(conn, aid, {**fact, "at": n.isoformat(timespec="seconds")})
        return fact

    if str(facts.get("card") or "") == "exec_review":
        return _done(
            {
                "status": "review",
                "note": f"庭写的条件没过(机械核对首因:{str(facts.get('first_fail') or '—')[:80]})⇒ 不是这条腿的卖点,机器不代卖",
            }
        )
    acct = "main"
    hrow = _one(
        conn,
        "SELECT quantity_shares FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL LIMIT 1",
        (code, acct),
    )
    held = _f((hrow or {}).get("quantity_shares"))
    if not held or held <= 0:
        return _done({"status": "no_holding", "note": "没有持仓(已卖完 / 股数未记)⇒ 没东西可卖"})
    # 复评 11-12 #4:代卖的「下单时刻」按到价行的截止认(卖出腿截止已压到 14:59:30 · 看窗延期同样压)—— 截止在 15:00 前、
    #   处理晚了几秒(14:57 ~ 14:59:30 连续到价的几张排队)⇒ 指令落库时刻记成截止时刻,收盘那一拍照样按收盘价核;
    #   截止本身就在 15:00 之后 ⇒ 赶不上收盘集合竞价 ⇒ 不落指令、不印「挂单中」
    eff = effective_order_time(arrival, n)
    if eff is None:
        return _done(
            {
                "status": "after_close",
                "note": f"已收盘 · 未成交 · 明日开盘前重新评估({_hms(n)} 才轮到代卖 · 进当晚庭必办)",
            }
        )
    src = unruled_leg_source(conn, arrival)
    px = _f(arrival.get("fired_price"))
    downward = (
        src.get("direction") == "down"
        if src.get("direction")
        else str(arrival.get("leg_kind") or "") != "realize"
    )

    def _leg_want(h: float) -> tuple[int | None, str]:
        equity = None
        if src.get("terminal_pct"):
            from src.mcp_servers.record_decision import _equity_before_fill

            equity = _equity_before_fill(conn, acct)
        return unruled_leg_shares(
            code=code,
            held=h,
            es=src.get("es"),
            leg_split_pct=src.get("leg_split_pct"),
            terminal_pct=src.get("terminal_pct"),
            equity=equity,
            price=px,
            sibling_filled=bool(src.get("sibling_filled")),
            downward=downward,
            terminal_from_leg=bool(src.get("terminal_from_leg", True)),
        )

    want, basis = _leg_want(held)
    if not want:
        return _done({"status": "no_shares", "note": _no_shares_note(basis), "basis": basis})
    sellable = _f(_sellable(conn, code, acct, d))
    if sellable is None:
        sellable = held
    # 低项 M7:先取价并核新鲜度(与成交判据同一把尺)—— 读不到 / 不新鲜 ⇒ 在途卖单一律按真在卖算(不撤)· 本拍不代卖 · 记原因 ·
    #   下一拍重核(状态记 inflight · 重核扫描照旧捡)
    q: dict[str, Any] = {}
    try:
        q = dict(((quote_fn or default_quotes)([code]) or {}).get(code) or {})
    except Exception as e:  # noqa: BLE001 · 取不到价 ⇒ 按读不到价处理
        logger.warning(f"desk_fill · 代卖取价失败 {code} · {type(e).__name__}: {e!s:.80}")
    base: dict[str, Any] = {
        "basis": basis,
        "want": int(want),
        "sellable": sellable,
        "direction": "down" if downward else "up",
    }
    stale = quote_stale_reason(q, n)
    if stale:
        return _done(
            {
                **base,
                "status": "inflight",
                "inflight": 0,
                "quote_stale": stale,
                "note": f"行情不能用({stale})⇒ 在途卖单一律按真在卖算(不撤)· 本拍不代卖 · 下一拍重核",
            }
        )
    # 🔴 台账 #1190 ②(2026-11-12 傍晚批 R6):**先取账户锁、再读持股 / 今日可卖、再分在途卖单** —— 原来锁外算完分组与撤单名单
    #   才取锁,锁前那一瞬另一进程(挂单扫)恰把那张「到不了价」的挂单记了成交 ⇒ 撤单落空、代卖照原计划落一张卖单 ⇒ 持仓已卖完 ⇒
    #   这张代卖单挂着「没有持仓」到收盘过期、到价行记 resting、当晚庭必办多出一行假的「没卖成」(钱不会错:成交判据锁内重读持股)。
    #   成交记账同样先锁账户行(`execution_book.book_execution`)⇒ 锁住之后读到的就是最终的持股与在途。
    #   锁序照旧「先账户行、后决策 / 指令行」(低项 M6);锁内不联网(复评 #2):用上面已取到、已核过新鲜度的那份报价
    _cash(conn, acct, lock=True)
    hrow2 = _one(
        conn,
        "SELECT quantity_shares FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL LIMIT 1",
        (code, acct),
    )
    held2 = _f((hrow2 or {}).get("quantity_shares"))
    if not held2 or held2 <= 0:
        return _done(
            {
                **base,
                "status": "no_holding",
                "note": "取账户锁时持仓已没了(同票在途卖单刚成交)⇒ 没东西可卖",
            }
        )
    if abs(held2 - held) > 0.5:
        held = held2
        want, basis = _leg_want(held)
        if not want:
            return _done({"status": "no_shares", "note": _no_shares_note(basis), "basis": basis})
        base.update({"basis": basis, "want": int(want)})
    sellable = _f(_sellable(conn, code, acct, d))
    if sellable is None:
        sellable = held
    base["sellable"] = sellable
    # 同票在途卖单:真在卖的占用(不重复卖 · 只补卖差额 · 低项 M2c);到不了价的挂单 ⇒ 向下保护腿要卖而可卖不够时撤掉让路
    #   (低项 M2a · 不论是不是硬条款单 · 向下保护腿优先于一切到不了价的在途卖单)· 向上兑现腿照旧不撤
    occupied, cancellable = inflight_sell_split(conn, d, code, q, held=held)
    occ = sum(x[1] for x in occupied)
    target = max(0.0, float(want) - occ)
    free0 = max(0.0, sellable - occ - sum(x[1] for x in cancellable))
    free = free0
    withdraw: list[tuple[str, float, float | None, str]] = []
    if downward and target > free + 0.5:
        for c in cancellable:  # 先发的先撤 · 够卖就停
            if target <= free + 0.5:
                break
            withdraw.append(c)
            free += c[1]
    infl = occ + sum(x[1] for x in cancellable if x not in withdraw)
    avail = max(0.0, sellable - infl)
    raw = min(target, avail)
    from src.core.position_format import lot_size_for

    lot_min, step = lot_size_for(code)
    if raw + 0.5 >= held:
        shares = int(held)  # 卖完(零股随整仓一次卖)
    elif raw + 0.5 >= lot_min:
        shares = int(raw) if step == 1 else int(round(raw, 6) // step) * step
    else:
        shares = 0
    base.update({"inflight": infl, "occupied": occ})
    if shares <= 0:
        if occ > 0 or infl > 0:
            gap = (
                f" · 差额 {raw:,.0f} 股不足 1 手({lot_min} 股)"
                if raw > 0.5
                else f" ≥ 腿上 {int(want):,} 股"
                if occ + 0.5 >= float(want)
                else ""
            )
            return _done(
                {
                    **base,
                    "status": "inflight",
                    "gap": round(raw, 2),
                    "note": f"已有可成交卖单在途 {infl:,.0f} 股{gap}(今日可卖 {sellable:,.0f})⇒ 没代卖 · 每拍重核",
                }
            )
        return _done(
            {
                **base,
                "status": "t1",
                "note": f"今日可卖 0 股(持 {held:,.0f} · 今日买入 T+1 锁定)⇒ 未成交 · 次一交易日再卖",
            }
        )
    leg_kind = str(arrival.get("leg_kind") or "")
    fa = arrival.get("fired_at")
    at = fa.astimezone(now_cn().tzinfo).strftime("%H:%M") if isinstance(fa, datetime) else "—"
    reason = (
        f"{UNRULED_SELL_TAG}:到价 #{aid}({leg_kind} · 腿 {src.get('leg') or '—'}){at} 到价"
        + (f" {px:g}" if px else "")
        + f" · 执行官窗内没裁 ⇒ 按夜里写好的腿卖 {shares:,} 股(股数依据:{basis})· 对手价 · 2026-11-12 用户拍板 · 不产新判断"
    )
    from psycopg.types.json import Jsonb

    entry_at = eff.isoformat(timespec="seconds")
    # 低项 M6:锁序统一「先账户行、后决策 / 指令行」—— 账户行已在上面分在途卖单之前锁住(台账 #1190 ②)
    withdrawn: list[dict[str, Any]] = []
    for w in withdraw:
        if withdraw_for_auto_sell(conn, w[0], aid=aid, now=n):
            withdrawn.append(
                {"did": w[0], "shares": w[1], "limit": w[2], "hard_clause": w[3] == "hard_clause"}
            )
    if withdrawn:
        base["withdrawn"] = withdrawn
        reason += f" · 先撤到不了价的挂单 {len(withdrawn)} 张({' / '.join(str(w['did'])[:8] for w in withdrawn)})"
        # 低项 M2b:撤掉的股数里这次代卖没用掉的 ⇒ 现在没有挂单(机器不重挂 · 叫醒执行官 `auto_sell_withdrew`)
        used = max(0.0, float(shares) - free0)
        rem = sum(float(w["shares"]) for w in withdrawn) - used
        if rem > 0.5:
            base["withdrew_remainder"] = {
                "shares": int(round(rem)),
                "orders": withdrawn,
                "limits": [w["limit"] for w in withdrawn],
            }
    drow = _one(
        conn,
        "INSERT INTO decisions (decision_date, stock_code, action_type, reasons, source, domain, task_id, "
        "decision_class, account_id, idempotency_key, update_log, source_chain, parent_decision_id) "
        "VALUES (%s, %s, 'sell', %s, 'mechanical', 'stocks', %s, 'portfolio_action', %s, %s, %s, %s, %s::uuid) "
        "ON CONFLICT (idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING "
        "RETURNING decision_id::text AS did",
        (
            eff,
            code,
            [reason],
            UNRULED_SELL_TASK_ID,
            acct,
            idem,
            Jsonb(
                [
                    {
                        "audit": "dec283_directive",
                        "order_style": "counterparty",
                        "at": entry_at,
                        "by": UNRULED_SELL_TASK_ID,
                    },
                    {
                        "audit": UNRULED_SELL_REF,
                        "arrival_id": aid,
                        "leg_kind": leg_kind,
                        "leg": src.get("leg"),
                        "trigger_id": arrival.get("trigger_id"),
                        "plan_id": src.get("plan_id"),
                        "shares": shares,
                        **base,
                        "fired_price": px,
                        "at": entry_at,
                    },
                ]
            ),
            Jsonb(
                {
                    "price": px,
                    "quantity_shares": shares,
                    "order_style": "counterparty",
                    "arrival_id": aid,
                }
            ),
            src.get("parent"),
        ),
    )
    if not drow:
        return {"status": "already", "note": "这次到价已代卖过(幂等 · 并发)"}
    did = str(drow["did"])
    from src.db.desk_act import record_directive

    record_directive(
        conn,
        decision_id=did,
        task_id=UNRULED_SELL_TASK_ID,
        code=code,
        action="sell",
        playbook_ref=UNRULED_SELL_REF,
        parent_decision_id=src.get("parent"),
        arrival_id=aid,
        offlist=False,
        qc=None,
        trade_date=d,
    )
    # 低项 M1:代卖指令的下单时刻一律显式写 `effective_order_time` 的返回值(不取库 now() —— 14:59:59 附近处理的,
    #   库 now() 可能已是 15:00:00 之后 ⇒ 漏收盘那一拍撮合)· 收盘后宽限内 = min(截止, 14:59:59)
    conn.execute(
        "UPDATE desk_directives SET created_at = %s WHERE decision_id = %s::uuid",
        (eff, did),
    )
    conn.execute(
        "UPDATE desk_directives SET quick_check = %s::jsonb WHERE decision_id = %s::uuid",
        (
            json.dumps(
                {
                    "ok": True,
                    "side": "sell",
                    "purpose": "sell",
                    "facts": {"shares": shares, "ref_price": px},
                    "line": f"卖出侧不核底线(R6)· {UNRULED_SELL_TAG}",
                },
                ensure_ascii=False,
            ),
            did,
        ),
    )
    try:
        with (
            conn.transaction()
        ):  # savepoint:即时核价 / 记账出错只回滚这一段 · 机器指令照留在途(挂单扫下一分钟再核)
            fill = fill_one(
                conn,
                did,
                now=n,
                quote_fn=lambda cs: {
                    c: q for c in cs if c == code
                },  # 锁内不联网 · 用已核过的那份价
                via=UNRULED_SELL_VIA,
            )
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"desk_fill · 代卖即时核价失败(指令 {did[:8]} 已落 · 挂单扫下一分钟再核)· {code} · {type(e).__name__}: {e!s:.120}"
        )
        fill = {"did": did, "code": code, "status": "error", "reason": type(e).__name__}
    st = str(fill.get("status") or "")
    fact = {
        **base,
        "did": did,
        "shares": shares,
        "status": st if st in (FS_FILLED, FS_RESTING) else (st or "error"),
        "reason": fill.get("reason"),
        "price": fill.get("price"),
        "note": (
            f"已按现价卖出 {int(float(fill.get('shares') or shares)):,} 股 @{float(fill.get('price') or 0):g}"
            if st == FS_FILLED
            else "收盘集合竞价结果 15:01 按收盘价核一次(代卖按截止时刻落单)"
            if st == FS_RESTING and str(fill.get("reason") or "") == "phase_closed"
            else f"挂单中({REST_REASONS.get(str(fill.get('reason') or ''), fill.get('reason'))})· 挂单扫每分钟再核 · 当日 15:00 后失效"
            if st == FS_RESTING
            else f"代卖指令已落、即时核价没成({fill.get('reason')})· 挂单扫下一分钟再核"
        )
        + (f" · 先撤到不了价的挂单 {len(withdrawn)} 张" if withdrawn else "")
        + (
            f" · 撤单余 {base['withdrew_remainder']['shares']:,} 股现在没有挂单(机器不重挂 · 已叫醒执行官)"
            if base.get("withdrew_remainder")
            else ""
        ),
    }
    _done(fact)
    return {**fact, "fill": fill}


# ── 卡面(指令卡三种标题 · 施工单 §5.5)───────────────────────────────


def fill_title_prefix(fill: dict[str, Any] | None) -> str:
    """「✅ 已成交 …」/「⏳ 挂单中(原因)」/「⌛ 当日未成交」· 没核(旧纪元 / 非指令)⇒ 空串."""
    if not fill:
        return ""
    st = fill.get("status")
    if st == FS_FILLED:
        px = fill.get("price")
        sh = fill.get("shares")
        side = "买" if fill.get("side") == "buy" else "卖"
        return (
            f"✅ 已成交 {side}"
            + (f" {int(float(sh)):,} 股" if sh else "")
            + (f" @{float(px):g}" if px is not None else "")
            + " · "
        )
    if st == FS_RESTING:
        return f"⏳ 挂单中({REST_REASONS.get(str(fill.get('reason') or ''), '未到价')})· "
    if st == FS_EXPIRED:
        return "⌛ 当日未成交 · "
    if st == FS_VOIDED:
        return "⊘ 成交已冲正 · "
    if st == "error":
        return "⏳ 挂单中(即时核价没成 · 挂单扫每分钟再核)· "
    return ""


def fill_card_lines(fill: dict[str, Any] | None) -> list[str]:
    """卡面一行成交事实(没核 ⇒ 空)."""
    if not fill or fill.get("status") not in (FS_FILLED, FS_RESTING, FS_EXPIRED):
        return []
    if fill.get("status") == FS_FILLED:
        out = [
            "✅ 指令即成交(DEC-332 · 机器按行情记账 · 同一账本 · 不等回报)· "
            + (
                "成交价 = 指令限价(挂单被行情穿过 · 当真实限价单)"
                if fill.get("price_basis") == "limit"
                else "成交价 = 那一刻的现价"
            )
            + " · 不做滑点模拟"
        ]
        cc = fill.get("cash_capped") or {}
        if cc:
            out.append(
                f"💰 现金只够 {int(cc.get('filled') or 0):,} 股(原算 {int(cc.get('orig') or 0):,} 股 · 现金 {float(cc.get('cash') or 0):,.0f})"
                " · 余下不再追(账本现金不记负)"
            )
        return out
    if fill.get("status") == FS_RESTING:
        why = REST_REASONS.get(str(fill.get("reason") or ""), "未到价")
        px = fill.get("price")
        return [
            f"⏳ 挂单中:{why}"
            + (f"(现价 {float(px):g})" if px is not None else "")
            + " · 挂单扫每分钟再核 · 当日 15:00 后未成交即失效 · 执行官可随时撤回(withdraw_directive)"
        ]
    return ["⌛ 当日未成交(指令当日有效 · 已失效)"]


__all__ = [
    "CLOSE_RETRY_UNTIL_HMS",
    "CLOSE_SETTLE_HMS",
    "CROSS_AT_LIMIT_REASONS",
    "FILL_RECHECK_KEYS",
    "FILL_STATUSES",
    "UNRULED_SELL_TAG",
    "UNRULED_SELL_TASK_ID",
    "UNRULED_SELL_VIA",
    "auto_sell_unruled",
    "fill_floor_recheck",
    "unruled_leg_shares",
    "unruled_leg_source",
    "QUOTE_MAX_AGE_SEC",
    "FS_EXPIRED",
    "FS_FILLED",
    "FS_RESTING",
    "FS_VOIDED",
    "FS_WITHDRAWN",
    "FillJudge",
    "REST_REASONS",
    "default_quotes",
    "directive_limit",
    "expire_overdue",
    "expire_unfilled",
    "fill_card_lines",
    "fill_one",
    "fill_row",
    "fill_title_prefix",
    "finish_fills",
    "inflight_rows",
    "mark_fill_voided",
    "judge_fill",
    "mark_resting",
    "mark_withdrawn",
    "phase_checks",
    "quote_time_check",
    "run_fill_tick",
    "session_phase",
    "side_of",
]
