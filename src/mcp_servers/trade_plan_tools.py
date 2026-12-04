"""trade_plans MCP 工具实现层(DEC-171 批2 ④ · record_decision server 薄包装消费)

⚠️ DEC-171 钦定(2026-08-01)· P0-1 合成案数据流:
- record_trade_plan:研究会/尾盘预案写聚合头;**盘中价格腿(sweet/pullback/intraday_stop/
  conditional_exit)参数唯一写进 trigger_ledger**(armed_by 按 origin 映射 · playbook_id 挂链 ·
  pipeline='v3'),plan.legs 该项只存 {leg, trigger_id} 引用——同一参数禁双写;
  竞价/尾盘腿(auction/auction_exit/close/tail_entry/tail_exit/open_range)参数直接住 legs。
- review_trade_plan:哨兵四允许动作之三(arm 放行 / veto 白名单否决 / shift_anchor 锚价
  机械平移);**veto_rule 必须以 overnight_ 四类前缀开头(MCP 层 enforce · R1 矛盾 #2)**;
  provisional 档已随 DEC-218 D5(拍板 #11 撤)退役:不再产、arm 不再核备忘批(历史行照旧可 arm/veto)。
- 卖出侧 fail-open:sell/reduce 预案落库即 armed(R1 §6 P0-2 · 哨兵只有撤销权)。
- 🪦 DEC-338(2026-11-23)起买入侧整个关掉:`record_trade_plan` 的 buy / add 一律拒收并指路(买入只有执行官白天的
  指令一条路 · 恐慌腿住作战计划 `panic_legs` 不落预案单);庭腿形机器 · 突破腿资格 · 入场窗 · 买单快核 · kill–rearm 互斥 ·
  `review_trade_plan` 的放行 / 只放弃今天 / 改买点 与对买单的否决 / 平移 / 自纠一并退场(DEC-338)。卖出侧一个字不改。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.analytics.position_sizing import RISK_BUDGET_PCT, SINGLE_CAP  # DEC-228 ① 按庭止损重算
from src.analytics.volatility import apply_stop_floor, atr_pct  # DEC-193 止损下限闸
from src.core.board_rules import is_etf_code
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db import trade_plans as tp
from src.db import trigger_ledger as tl_db
from src.db.pending_rulings import PLAN_SELL_SIDES
from src.db.plan_falsifier import check_falsifier_liveness, normalize_falsifier
from src.db.trigger_ledger import (
    EXECUTABLE_EXPIRY_TRADING_DAYS,
    LIVE_OR_PENDING_SQL,
    _add_trading_days,
    _arm_one,
    arm_side_of,
    mc_trigger_price_sync_sql,
    sync_mirror,
)
from src.db.trigger_lint import derive_price_line_value

# 批1 1.4 · 卖出侧口径复用 `pending_rulings.PLAN_SELL_SIDES` 单一真相(不在此另抄一份枚举)
_SELL_SIDE_FOR_SPLIT = frozenset(PLAN_SELL_SIDES)

logger = get_logger("mcp")

#: 哨兵 veto 词表(design_B §7.1 · rule 命名沿用 overnight_* reader 零改动)
#: 🔴 **只有哨兵能用这几个** —— `review_trade_plan(action='veto')` 校验的是本元组,不是下面
#:   那个并集。DEC-211 给存活核开了 `survival_*` 之后,若让哨兵也能写 `survival_*`,
#:   等于把「三禁:白名单外裁量不是否决理由」悄悄放宽一格(同 2.6 复位边不许并进放行边的道理)。
SENTINEL_VETO_RULE_PREFIXES = (
    "overnight_announcement",
    "overnight_suspension",
    "overnight_gap",
    "overnight_kill_hit",
)
INTRADAY_VETO_RULE_PREFIXES = (
    "hard_red_flag:",
    "distribution:",
    "playbook_abandon:",
    "playbook_falsified:",
)
#: 盘中执行官两场(场次真名)· 与 `record_decision._INTRADAY_REVIEW_TASKS` 同源(测试钉住 · `desk_act` 读)
DESK_ACTORS = ("endgame_plan", "endgame_plan_am")
#: W5n 回修 R2(主会话裁定 C7):盘中否决前缀退场的指路句
INTRADAY_VETO_RETIRED_MSG = (
    "盘中否决前缀(hard_red_flag: / distribution: / playbook_abandon: / playbook_falsified:)已退役"
    "(DEC-338 · 主会话裁定 C7:否决卖出预案 = 撤掉名下止损腿,而止损盘中只收紧)—— 盘中对卖出预案只许 "
    "action='tighten'(止损上移 / 兑现提前 / 到期前移);要收口走当晚持仓法庭 action='court_dispose'"
)


VETO_RULE_PREFIXES = (*SENTINEL_VETO_RULE_PREFIXES, *INTRADAY_VETO_RULE_PREFIXES, "survival_")

#: tighten 认的腿型(⑧-2 棘轮:止损 / 保护位只升;兑现腿只能提前 / 下移)
_TIGHTEN_DOWN_TYPES = ("below",)
_TIGHTEN_UP_TYPES = ("above", "strength_exit")


def stop_floor_note(leg: dict[str, Any], trace: dict[str, Any]) -> str:
    """回执里一条止损下限说明(纯函数)· 🔴 2026-10-18(审计 F-5):DEC-291 起 `applied=True` 有两种 ——
    庭没给止损按下限生成(`generated_from_floor`)· 庭给了但窄于下限被改写(`widened_to_floor`);
    原句一律印「庭未给止损」= 对庭说错事实,也没说仓位按改写后的止损重算。"""
    new = trace.get("new_stop") or leg.get("stop_price")
    if trace.get("reason") == "widened_to_floor":
        return (
            f"止损已改写 {leg.get('leg')}:庭止损 {trace.get('original_stop')}"
            f"({trace.get('original_distance_atr')} ATR)窄于下限 {trace.get('k')} ATR ⇒ 改写为 {new}"
            " · 仓位按改写后的止损重算(DEC-291)"
        )
    return (
        f"止损按下限生成 {leg.get('leg')}:→ {new}(庭未给止损 · 下限 {trace.get('k')}ATR · DEC-291)"
    )


# rule:desk.stop_one_effective
def tighten_check(
    *,
    trigger_type: str | None,
    arm_side: str | None,
    old_value: float | None,
    new_value: float | None,
    old_expiry: str | None,
    new_expiry: str | None,
    today: date | None = None,
) -> str | None:
    """`review_trade_plan(action='tighten')` 的纯判据 · 返拒收原因或 None(DEC-218 ⑧-2 棘轮 · 只往风险更低走).

    - 只作用于卖出侧腿;买入腿改价走 shift_anchor / self_correct(那不是「收紧」)
    - `below`(止损 / 保护位):新值必须 **>** 旧值(与 DEC-213 §1.3 / `raise_armed_value` 同一条单调路径)
    - `above` / `strength_exit`(兑现腿):新值必须 **<** 旧值(提前兑现);上修 realize_target 只能等今晚段 A
    - `expiry`:只能前移(新 ≤ 旧);到价腿「再等等」= 后移 ⇒ 拒;🔴 派工单 CFIX 第 10 条:**不得早于今天**(`today` 缺 ⇒ 北京今天)——
      前移到今天之前 = 腿立刻失效(撤腿的另一种写法)· 持仓保护腿另按 `intraday_loosen_problem` 拒「缩到今天或更早」(写口那一段核)
    """
    if new_value is None and new_expiry is None:
        return "tighten 至少要带 value 或 expiry 之一"
    if arm_side != "sell":
        return f"tighten 只作用于卖出侧腿(arm_side={arm_side!r})· 买入腿改价走 shift_anchor / self_correct"
    tt = str(trigger_type or "")
    if new_value is not None:
        if tt in _TIGHTEN_DOWN_TYPES:
            if old_value is not None and not new_value > old_value:
                return f"止损 / 保护位只升不降:新值 {new_value} 须 > 旧值 {old_value}(要放松只能等今晚段 A)"
        elif tt in _TIGHTEN_UP_TYPES:
            if old_value is not None and not new_value < old_value:
                return f"兑现腿只能提前(下移):新值 {new_value} 须 < 旧值 {old_value}(上修目标只能等今晚段 A)"
        else:
            return f"tighten 不认腿型 {tt!r}(只认 {_TIGHTEN_DOWN_TYPES + _TIGHTEN_UP_TYPES})"
    if (
        new_expiry is not None
        and old_expiry is not None
        and str(new_expiry)[:10] > str(old_expiry)[:10]
    ):
        return f"expiry 只能前移:{new_expiry} 晚于旧 {old_expiry}(到价腿「再等等」不是收紧)"
    if new_expiry is not None:
        _today = (today or today_cn()).isoformat()
        if str(new_expiry)[:10] < _today:
            return f"expiry 不得早于今天:{str(new_expiry)[:10]} < {_today}(前移到今天之前 = 腿立刻失效 · 撤腿不是收紧)"
    return None


#: 止损口径从严到宽的次序(派工单 CFIX 第 10 条 · 主会话定):一碰(touch / intraday · 没声明的卖出下穿腿同此 · DEC-328 ①)>
#: 跌破后 15 分钟不收回(hold_15m)> 收盘(close)· 数越大越宽
STOP_BASIS_LOOSENESS: dict[str, int] = {"touch": 0, "intraday": 0, "hold_15m": 1, "close": 2}


# rule:desk.stop_one_effective
def stop_basis_looseness(basis: Any) -> int:
    """止损口径的宽度序(纯函数)· 没声明 / 认不出 ⇒ 按一碰(0)."""
    return STOP_BASIS_LOOSENESS.get(str(basis or "").strip().lower(), 0)


def _stop_family(leg: Any) -> str:
    """同一种止损(结构止损两个腿名算一种 · 其余按腿名)· 换单比较用."""
    name = str(leg or "")
    return "structure" if name in ("conditional_exit", "intraday_stop") else name


# rule:desk.stop_one_effective
def supersede_loosen_problem(
    conn: Any, *, old_plan_id: str, legs_in: list[dict[str, Any]], now: Any
) -> str | None:
    """盘中换单会不会放宽旧单上的持仓保护腿(派工单 CFIX 第 10 条)→ 拒收那一句 | None.

    交易日 09:15 ~ 15:00(`trigger_ledger.in_tighten_only_window`)· 只看旧单名下 armed 的**持仓保护腿**(`held_protection_leg` ·
    判据不抄第二份):新单里同一种止损(结构止损两个腿名算一种)没有 ⇒ 撤腿;有 ⇒ 取其中线最高的那条比 —— 线更低 ⇒ 下调;
    口径更宽(`STOP_BASIS_LOOSENESS`:一碰 > 15 分钟不收回 > 收盘)⇒ 放宽。收紧(线更高 / 口径更严)照收。
    """
    if not tl_db.in_tighten_only_window(now):
        return None
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trigger_id, leg, value, mechanical_checks FROM trigger_ledger "
            "WHERE playbook_id = %s::uuid AND status = 'armed' AND trigger_type = 'below' AND arm_side = 'sell'",
            (old_plan_id,),
        )
        olds = [dict(r) for r in cur.fetchall()]
    news = [
        lg
        for lg in legs_in
        if str(lg.get("trigger_type") or "below") == "below"
        and _num_or_none(lg.get("trigger_price") or lg.get("value")) is not None
    ]
    for o in olds:
        if tl_db.held_protection_leg(conn, int(o["trigger_id"])) is None:
            continue
        fam = _stop_family(o.get("leg"))
        cands = [lg for lg in news if _stop_family(lg.get("leg")) == fam]
        omc = o.get("mechanical_checks") if isinstance(o.get("mechanical_checks"), dict) else {}
        old_b = (omc or {}).get("stop_basis")
        what = None
        if not cands:
            what = f"撤掉持仓保护腿 #{o['trigger_id']}({o.get('leg')} @ {o.get('value')} · 新单没有同一种止损)"
        else:
            best = max(
                cands,
                key=lambda lg: float(_num_or_none(lg.get("trigger_price") or lg.get("value")) or 0),
            )
            nv = float(_num_or_none(best.get("trigger_price") or best.get("value")) or 0)
            _bmc = best.get("mechanical_checks")
            new_b = best.get("stop_basis") or (
                _bmc.get("stop_basis") if isinstance(_bmc, dict) else None
            )
            if o.get("value") is not None and nv + 1e-9 < float(o["value"]):
                what = (
                    f"#{o['trigger_id']}({o.get('leg')})的线往下调 {float(o['value']):g} → {nv:g}"
                )
            elif stop_basis_looseness(new_b) > stop_basis_looseness(old_b):
                what = (
                    f"#{o['trigger_id']}({o.get('leg')})的口径从 {old_b or '盘中一碰(没声明)'} 放宽到 {new_b}"
                    "(从严到宽:一碰 > 15 分钟不收回 > 收盘)"
                )
        if what:
            lo, hi = tl_db.INTRADAY_TIGHTEN_ONLY_WINDOW
            return (
                f"{tl_db.LOOSEN_REFUSED}(交易日 {lo} ~ {hi} · 换单 supersedes {old_plan_id[:8]} 会{what})· "
                "收紧(线上调 / 口径更严)照收;要放松等夜里持仓法庭"
            )
    return None


_UPWARD_LEGS = {"strength_exit", "breakout_entry", "relay_exit"}
_LEDGER_LEGS = {
    "sweet",
    "pullback_entry",
    # DEC-262 C5 ②(0282):突破后 1~3 日回踩突破位 ±1% ∧ 缩量 ⇒ 第三种买腿型(below · 收盘确认 · 腿名留给旧行 · 三参数 DEC-342 已删)
    "retest_entry",
    "intraday_stop",
    "conditional_exit",
    # 派工单 C 组 C2(0346):灾难止损腿(成交钩子挂 · 与结构止损 `conditional_exit` 各管各的)
    "disaster_stop",
    *_UPWARD_LEGS,
}
# 结构化条款的算子 → 触发方向(DEC-175 §6.1 第 2 条)
_UPWARD_OPS = (">=", ">")
_DOWNWARD_OPS = ("<=", "<")


def _live_identity_owner(
    conn: Any,
    *,
    code: str,
    armed_by: str,
    trigger_type: str,
    arm_side: str,
    leg: str,
    exclude_plan_ids: set[str],
) -> dict[str, Any] | None:
    """这条腿的台账身份是否已被**另一张活单**的 armed 腿占着(矩阵 G6)· 占着 ⇒ 返 {trigger_id, plan_id, side, status, trade_date}.

    身份 = 唯一索引 `uq_trigger_ledger_armed_identity`:(code, armed_by, trigger_type, arm_side, COALESCE(leg,''))
    WHERE status='armed'(只认 armed:pending_arm 不进 ON CONFLICT,两晚重开的 born 单并存是设计内)。不算占用:无 playbook 的直挂腿(同源让位另有 `_retire_direct_arm_siblings`)· 归属单已终态
    (孤儿腿接走无害)· 本单自己 / 本次换单的旧单(`exclude_plan_ids`)。
    """
    from psycopg.rows import dict_row as _dict_row

    with conn.cursor(row_factory=_dict_row) as cur:
        cur.execute(
            "SELECT t.trigger_id, p.plan_id::text AS plan_id, p.side, p.status, p.trade_date "
            "FROM trigger_ledger t JOIN trade_plans p ON p.plan_id = t.playbook_id "
            "WHERE t.code = %s AND t.armed_by = %s AND t.trigger_type = %s AND t.arm_side = %s "
            # 只认 armed:ON CONFLICT 只会改写 armed 行。两晚重开的 born 单各挂一条 pending_arm 是设计内并存
            # (哨兵只放行其中一张 ⇒ armed 恒 ≤1 · `test_batch2_pending_arm` 钉住),不在本闸拦。
            "  AND COALESCE(t.leg, '') = %s AND t.status = 'armed' "
            "  AND p.status = ANY(%s) "
            "ORDER BY t.trigger_id DESC",
            (code, armed_by, trigger_type, arm_side, leg or "", list(tp.LIVE_STATUS)),
        )
        for r in cur.fetchall():
            if str(r["plan_id"]) not in exclude_plan_ids:
                return {**dict(r), "trade_date": str(r["trade_date"])}
    return None


def tail_leg_shape_error(code: str, legs: list[dict[str, Any]]) -> str | None:
    """14:48 尾盘腿(close / tail_entry / tail_exit)的条件语言形状 · 有问题 ⇒ 拒收文案(带改法)· 纯函数.

    判据与 14:48 求值同一份(`plan_triggers.tail_checks_shape_problem`):写得进去、扳机却判「条件语言非法」的腿
    挂着装样子,台账上看着「有」、实际永不卖(11-06 XXXXXX tail_exit 只写了 `exit_structure`)。
    """
    from src.fetch.plan_triggers import TAIL_WINDOW_LEG_KINDS, tail_checks_shape_problem

    for leg in legs or []:
        kind = str(leg.get("leg") or "")
        if kind not in TAIL_WINDOW_LEG_KINDS:
            continue
        bad = tail_checks_shape_problem(leg.get("mechanical_checks"))
        if bad:
            return (
                f"{code} {kind} 腿 `mechanical_checks` {bad} ⇒ 14:48 尾盘扳机按「数据缺失」保持武装、永远不会响"
                "(11-06 XXXXXX tail_exit 只写了 exit_structure)。改法:写 `all` 数组,其它键照留 —— "
                '当天 14:48 无条件 = `"all": []`;次一交易日 14:48 起 = `[{"metric":"days_since_arm","op":">=","value":1}]`;'
                '价格条件 = `[{"metric":"price","op":"<","value":X}]`'
            )
    return None


def duplicate_leg_identity(
    legs: list[dict[str, Any]],
    *,
    side: str,
    ledger_legs: set[str] | frozenset[str],
    trigger_type_of: Any,
) -> str | None:
    """同一张单里台账腿身份重复的第一处 ⇒ 一句描述;无重复 ⇒ None(纯函数 · `#994`).

    身份 = (trigger_type · arm_side · leg)= `trigger_ledger` 活腿唯一键去掉 code / armed_by(同单同码同 armer)。
    竞价腿(不进 ledger)不参与。
    """
    seen: dict[tuple[str, str, str], Any] = {}
    for lg in legs:
        name = str(lg.get("leg") or "")
        if name not in ledger_legs:
            continue
        ident = (
            str(trigger_type_of(lg)),
            arm_side_of(lg.get("action_on_fire") or ("buy" if side in ("buy", "add") else "sell")),
            name,
        )
        price = lg.get("trigger_price") or lg.get("value")
        if ident in seen:
            return (
                f"两条 {name}({ident[0]} · {ident[1]})价位 {seen[ident]} / {price} 会合成一个触发器"
            )
        seen[ident] = price
    return None


def _infer_trigger_type(leg: dict[str, Any], side: str) -> str:
    """推导 trigger_type:显式(须与腿型一致)> **腿型自带方向** > 现价条款 > 全部条款主算子 > below.

    ⚠️ DEC-175 §6.1 治本(2026-08-11)· **ISS-H 的真根就在这个默认值上**。
    原代码写的是 `"below" if side in ("buy","add") else "below"` —— 两个分支都是 below,
    这一行本身就是「所有腿都朝下」这个设计假设的化石。于是 `conditional_exit` + `price >= X`
    会被 lint 规则② 正确判成「必 fired + 必不通过的空转腿」而拒收。
    **lint 没错 —— 错的是 trigger_type 没跟着 mechanical_checks 的实际算子走。**
    故本函数读实际算子,lint 一条不动(它拦的是真空转腿,是资产不是障碍)。

    🔴 2026-10-04 全链演练修复项 1:「条款算子 > 腿型」把**护栏条款**当成了方向 ——
    突破腿的 `pct_chg <= 6` 推成 below(开盘即买)· 甜点腿的下限 `price >= 6.06` 推成 above(追高)。
    ⇒ 腿型自带方向的腿以腿型为准(单一真相 `trigger_lint.LEG_INTRINSIC_TRIGGER_TYPE`);
    显式方向与腿型矛盾 ⇒ ValueError(写口拒收整单);只有方向不定的腿才看条款,且先看现价条款。
    """
    from src.db.trigger_lint import (
        LEG_INTRINSIC_TRIGGER_TYPE,
        iter_structured_checks,
        leg_type_conflict,
        price_clause_direction,
    )

    leg_kind = str(leg.get("leg") or "")
    explicit = str(leg.get("trigger_type") or "").strip()
    if explicit:
        if why := leg_type_conflict(leg_kind, explicit):
            raise ValueError(why)
        return explicit
    intrinsic = LEG_INTRINSIC_TRIGGER_TYPE.get(leg_kind)
    if intrinsic:
        return intrinsic
    by_price = price_clause_direction(
        leg.get("mechanical_checks"), _num_or_none(leg.get("trigger_price") or leg.get("value"))
    )
    if by_price:
        return by_price
    # 🔴 评审补(2026-10-04):`conditional_exit` 是止损 / 条件卖(DEC-213 §1.1 腿 B `conditional_exit below stop` ·
    #    台账全史 23 条全是 below)。现价条款推不出方向时**不**再按涨跌幅 / 量比等护栏的算子投票 ——
    #    `pct_chg >= -5` 会被投成 above ⇒ 止损腿变成「现价高于止损价就立刻卖」(#2694 / #2697 同病换到卖侧)。
    #    要做向上的条件卖,显式传 `trigger_type='above'` 或带一条与触发价同值的 `price >=` 条款。
    #    没有触发价的(纯比值类 · 价格扫描不会响)方向只是标签,保留下面的算子口径。
    if leg_kind == "conditional_exit" and (
        _num_or_none(leg.get("trigger_price") or leg.get("value")) is not None
    ):
        return "below"

    ups = downs = 0
    for c in iter_structured_checks(leg.get("mechanical_checks")):
        op = str(c.get("op") or "")
        if op in _UPWARD_OPS:
            ups += 1
        elif op in _DOWNWARD_OPS:
            downs += 1
    if ups and not downs:
        return "above"
    if downs and not ups:
        return "below"
    # 算子推不出(无条款 / 两向混合)→ 默认 below(腿型自带方向的腿已在上面返回)
    return "below"


#: 🪦 DEC-338(2026-11-23):买入侧预案退场 —— buy / add 传了一律拒收并指路(不分来源)
BUY_SIDE_RETIRED_MSG = (
    "record_trade_plan 的买入侧(side=buy / add)已退役(DEC-338 起退场:夜里不再出买单,也不再挂到价买入腿)—— "
    "买入只有执行官白天的指令一条路(`record_decision` · reason_class='desk_entry' · 恐慌日的宽基也是 · 当天尾盘按逆向账买 · `etf.beta_rebound`);"
    "研究票的观察腿照旧由方向图点火位机器挂(advisory · 只推信息卡)。卖出侧预案(sell / reduce)照收"
)
#: 🪦 DEC-338:`review_trade_plan` 退场的动作 ⇒ 拒收文案(指路)
REVIEW_ACTIONS_RETIRED: dict[str, str] = {
    "arm": "放行已退役(DEC-338 起退场:夜里不再出买单要放行;卖出预案落库即 armed,不需要放行)",
    "skip_today": "「只放弃今天」已退役(DEC-338 起退场:没有夜里的买单可放弃;执行官此刻不买写放过账 desk_act(op='pass'))",
    "adjust_entry": "改买点已退役(DEC-338 起退场:没有夜里的买单可改价;执行官白天直接下买入指令)",
}
#: 🪦 DEC-338(W5n 第 9 组):`record_trade_plan` 停收的入参(只服务买入预案)⇒ 传了(真值)拒收并指路。
#:   MCP 注册段照旧收这几个名字(不收的话 FastMCP 会静默丢掉 ⇒ 写方以为生效了)。
RETIRED_PLAN_PARAMS: dict[str, str] = {
    "provisional": "`provisional` 已退役(DEC-338 起退场:未放行的轻档案只属买入预案;卖出预案生来 armed)",
    "floor_override_confirmed": (
        "`floor_override_confirmed` 已退役(DEC-338 起退场:你拍板的买单碰底线那条确认只属买入预案;"
        "用户坚持买走执行官指令 `basis_kind='user_insist'`)"
    ),
    "strongest_pick": "`strongest_pick` 已退役(DEC-338 起退场:最强票双挂只属庭的买单)",
}
#: 🪦 DEC-338(W5n 第 9 组):`review_trade_plan` 停收的入参(只服务改买点 adjust_entry)
RETIRED_REVIEW_PARAMS: dict[str, str] = {
    "override_of": "`override_of` 已退役(DEC-338 起退场:只服务改买点的栏杆推翻)",
    "override_basis": "`override_basis` 已退役(DEC-338 起退场:只服务改买点的栏杆推翻)",
}
# origin → armer 映射(armer 白名单对齐)
_ORIGIN_ARMER = {
    "position_court": "research_court",
    "opportunity_court": "research_court",
    "endgame_plan": "tail_planner",
    "sentinel_fallback": "sentinel_fallback",
    "user_adhoc": "user_adhoc",
}


# 🪦 盘中「当日买入产单 ≤2 张」(DEC-199 / DEC-234 C4b)DEC-283 K10 退役:张数不是底线,底线是**快核**
#   (`src/core/quick_check.py`)。原常量与计数函数整删(别再写回一个张数上限 · 审计件 02 §3)。


#: kill–rearm 互斥(2026-09-19用户拍板 · 台账 ISSUE-0823C2 修法 ④ 的现役形态)
#: 价格型 kill 的 metric 族与 `kill_materialize._PRICE_METRICS` 同源('' = 没写 metric 就是收盘价)
_PRICE_KILL_METRICS = frozenset(
    {"", "price", "close_price", "closing_price", "last_price", "current_price"}
)


def price_kill_floors(kill_conditions: list[Any]) -> list[tuple[float, str]]:
    """持仓论题里**价格型 · 向下 · 待办**的 kill 阈值(绝对价)· 纯函数.

    只收:无 `metric_ref`(比值条款的分母是动态量,没有固定价位)∧ metric 属价格族 ∧ status=pending ∧
    方向 below(显式 `direction`;否则按 `kill_materialize._infer_direction` 从原文阈值近旁推,推不出 = 不收 ——
    机器不替人判方向,宁可少拦一条)。
    """
    from src.fetch.kill_materialize import _infer_direction

    out: list[tuple[float, str]] = []
    for k in kill_conditions or []:
        if not isinstance(k, dict):
            continue
        if str(k.get("metric_ref") or "").strip():
            continue
        if str(k.get("status") or "pending") != "pending":
            continue
        if str(k.get("metric") or "").strip().lower() not in _PRICE_KILL_METRICS:
            continue
        thr = _num_or_none(k.get("threshold"))
        if thr is None or thr <= 0:
            continue
        cond = str(k.get("condition") or "")
        direction = str(k.get("direction") or "").strip().lower() or _infer_direction(
            cond, str(k.get("threshold") or "")
        )
        if direction != "below":
            continue
        out.append((float(thr), cond or f"{k.get('metric') or 'close_price'} < {thr}"))
    return out


# rule:plan.dead_line_above_limit_down
def falsifier_limit_down_errs(
    conn: Any, *, code: str, falsifier: dict[str, Any], trade_date: date, side: str = "buy"
) -> tuple[list[str], str | None]:
    """预案 `falsifier` 的 `close_below` 价线执行日碰不到 ⇒ (拒收文案 恒空, 提示)(R5 · #1222 ① · 持仓半).

    卖出侧(持仓的线 · 多日线)⇒ 只提示不拒(主会话 2026-11-16 定)。🪦 买入半(买入预案 ≤ 执行日跌停价拒收)
    DEC-338 起随买入预案退场删;`side` 入参照收不再分支。
    只看 `kind='price' ∧ op='close_below'`;执行日前最近收盘读不到 / 板别认不出 / 新股无涨跌幅 ⇒ 不拦,返一句未核提示(进回执)。
    """
    from src.db.limit_down_guard import dead_line_hints, load_serving_floors, unchecked_note

    del side  # 只剩卖出侧(买入预案已退役)

    if falsifier.get("kind") != "price" or falsifier.get("op") != "close_below":
        return [], None
    v = _num_or_none(falsifier.get("value"))
    if v is None:
        return [], None
    why: dict[str, str] = {}
    fl = load_serving_floors(conn, [code], serving_day=trade_date, why=why).get(code)
    if fl is None:
        return [], unchecked_note(f"{code} falsifier", [code], trade_date, why=why)
    # 收盘 < value ⇒ 不含等号(收在跌停价上也不算跌破)· 结构化字段 ⇒ 不受文字价的离价带限制
    line = [("close_below 价线", v, False, False)]
    hints = dead_line_hints(f"{code} falsifier", line, fl)
    return [], ("; ".join(hints) if hints else None)


#: 🪦 写口机器减档的豁免键(DEC-262 C2 / C8 + DEC-263 两条)—— 减档于 2026-10-14 随 DEC-287 E-3 撤,**写口不再写这两个键**;
#: `_sync_machine_sizing` 只为 10-14 前带键的母决策保留(与 `record_decision.LEGACY_MACHINE_SIZING_WAIVERS` 字面一致 · 守卫钉)
MACHINE_SIZING_WAIVERS: tuple[str, ...] = ("slow_evidence_sizing", "crowding_sizing")


#: 轨道闭集(`trigger_ledger` B2 只认这三个 · 别的值当缺)
_TRACKS = ("core", "swing", "t1")


def _resolve_track(
    conn: Any, payload: dict[str, Any], *, code: str, side: str, has_ledger_legs: bool
) -> tuple[str | None, list[str]]:
    """`track` 沿血缘继承(`pending_work #788` · 2026-10-03)· 返 `(track, 回执句)`.

    病:庭以 hold 行为 source 重落 position_court 卖出预案时不传 track ⇒ 复用的 executable 腿被 B2
    **静默**降 advisory(XXXXXX #1603 / #2331 · XXXXXX #2282 / #2333 · 09-29 两夜),回执一个字不提。
    治:缺则沿血缘取 —— ① 母裁决 `holding_horizon` → ② 其父裁决 → ③ 同码同侧最近一张带 track 的预案
    (与 `trigger_ledger._lookup_plan_lineage` 同法理:血缘字段编不错,回查补默认优于降级丢执行卡);
    取到哪一级回执写明;一级都没有 ⇒ 回执明说「executable 腿将按 B2 降 advisory」,让写单的人看见。
    `holdings` 没有 track 列(2026-10-03 现查),不在链上。读失败只少一级,不拦单。

    ⚠️ 第三级的两道栏(2026-10-03 复审 · 交接件点名「过期单的 track 也会被继承」):track 是**持仓周期**属性,
    所以 ③ 只认 **主链预案**(`pipeline='main'` · 做T 腿 `intraday_t` 的 `t1` 不是这只持仓的周期)且 **本持仓周期内**
    (`created_at ≥ holdings.cycle_opened_at` · 无在手持仓时不设下限 —— 买入侧新开仓承接上一张买入预案的 track 是对的);
    上一周期的过期单不作血缘(它记得的是另一次持有)。
    """
    given = payload.get("track")
    if given in _TRACKS:
        return str(given), []
    notes: list[str] = []
    if given is not None:
        notes.append(f"⚠️ track={given!r} 不在 {'/'.join(_TRACKS)} ⇒ 当缺处理,沿血缘取(#788)")
    track: str | None = None
    src = ""
    did = str(payload.get("source_decision_id") or "")
    if did:
        try:
            with conn.transaction():
                row = conn.execute(
                    "WITH d AS (SELECT holding_horizon, parent_decision_id FROM decisions "
                    "WHERE decision_id = %s) "
                    "SELECT d.holding_horizon AS own, p.holding_horizon AS parent "
                    "FROM d LEFT JOIN decisions p ON p.decision_id = d.parent_decision_id",
                    (did,),
                ).fetchone()
        except Exception as e:  # noqa: BLE001 · 读失败只少一级
            logger.warning(
                f"record_trade_plan · {code} track 血缘读取失败 · {type(e).__name__}: {e!s:.100}"
            )
            row = None
        if row is not None:
            own = row.get("own") if isinstance(row, dict) else row[0]
            parent = row.get("parent") if isinstance(row, dict) else row[1]
            if own in _TRACKS:
                track, src = str(own), f"母裁决 {did[:8]} holding_horizon"
            elif parent in _TRACKS:
                track, src = str(parent), f"父裁决 holding_horizon(经 {did[:8]})"
    if track is None:
        sides = ("buy", "add") if side in ("buy", "add") else ("sell", "reduce")
        try:
            with conn.transaction():
                prow = conn.execute(
                    "SELECT p.track, p.plan_id FROM trade_plans p "
                    "WHERE p.code = %s AND p.side = ANY(%s) AND p.track IS NOT NULL "
                    "  AND COALESCE(p.pipeline, 'main') = 'main' "
                    "  AND p.created_at >= COALESCE((SELECT COALESCE(h.cycle_opened_at, h.first_added_at) "
                    "        FROM holdings h WHERE h.code = p.code AND h.closed_at IS NULL "
                    "        ORDER BY h.first_added_at DESC LIMIT 1), '-infinity'::timestamptz) "
                    "ORDER BY p.created_at DESC LIMIT 1",
                    (code, list(sides)),
                ).fetchone()
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"record_trade_plan · {code} 同侧预案 track 读取失败 · {type(e).__name__}: {e!s:.100}"
            )
            prow = None
        if prow is not None:
            pt = prow.get("track") if isinstance(prow, dict) else prow[0]
            pid = prow.get("plan_id") if isinstance(prow, dict) else prow[1]
            if pt in _TRACKS:
                track, src = str(pt), f"同码同侧最近预案 {str(pid)[:8]}.track(主链 · 本持仓周期内)"
    if track is not None:
        notes.append(
            f"ℹ️ **track 沿血缘继承** = {track}(来源:{src} · #788)—— 执行包齐,腿可达 executable"
        )
    elif has_ledger_legs:
        notes.append(
            "⚠️ **本单无 track 且血缘里取不到**(母 / 父裁决 holding_horizon 空 · 同码同侧无带 track 的预案)"
            f"⇒ 盘中腿按 B2 降 advisory(只推卡不给执行包);要恢复显式传 track={'|'.join(_TRACKS)}(#788)"
        )
    return track, notes


def _leg_append_eligibility(
    existing: dict[str, Any] | None,
    *,
    origin: str,
    side: str,
    legs_in: list[dict[str, Any]],
    supersedes: str,
) -> tuple[bool, str | None]:
    """同日同向预案已 armed 时,本单能不能**追加腿**而不是整单被拒(`pending_work #784` · 2026-10-03 · 纯函数).

    病:09-28 庭要给 XXXXXX 的 armed 卖出预案补第二条上行腿(中继 225 + 单键 257),`upsert_plan` 对非
    born/provisional 一律 `rejected` ⇒ 庭无法同时挂「中继 + 单键兑现」,只能二选一。
    追加的边界(每条都是为了不把「换单」「改价」偷渡成追加):① 现存单 armed ∧ 卖出 / 减仓侧(买入侧 born 本就可覆盖,
    armed 买单按 R1 §3 仍拒);② 同 origin(同一个武装身份,幂等键才对得上);③ 本单全是盘中价格腿(竞价 / 尾盘腿住
    plan.legs 没有独立台账行,追加等于改聚合头);④ 腿名与现存腿**全部不同**(同名 = 改价,走 `manage_trigger(update_price)`);
    ⑤ 没填 `supersedes_plan_id`(填了就是换单)。不合格返 `(False, 一句为什么)`,合格返 `(True, None)`。
    """
    if not existing:
        return False, None
    if str(existing.get("status")) != "armed" or side not in ("sell", "reduce"):
        return False, None
    pid = str(existing.get("plan_id") or "")[:8]
    if supersedes:
        return False, None
    if str(existing.get("origin") or "") != origin:
        return False, (
            f"同日同向预案 {pid} 已 armed 且 origin={existing.get('origin')} ≠ 本单 {origin} ⇒ 不追加腿"
            "(不同武装身份不共单);要换单填 supersedes_plan_id"
        )
    names = [str(x.get("leg") or "") for x in legs_in]
    if not names or any(n not in _LEDGER_LEGS for n in names):
        return False, (
            f"同日同向预案 {pid} 已 armed;本单含竞价 / 尾盘腿或空腿 ⇒ 不追加(追加只收盘中价格腿 {sorted(_LEDGER_LEGS)});"
            "要改聚合头走 supersedes_plan_id 换单"
        )
    have = {str(x.get("leg") or "") for x in (existing.get("legs") or []) if isinstance(x, dict)}
    dup = sorted(set(names) & have)
    if dup:
        return False, (
            f"同日同向预案 {pid} 已 armed;本单腿 {dup} 与现存腿同名 ⇒ 不追加:"
            "改价走 manage_trigger(update_price),换单填 supersedes_plan_id(#784)"
        )
    return True, None


#: 竞价窗腿名(09:26 扳机的求值面 · 与 `auction_trigger` 读的腿型对齐)
_AUCTION_LEGS = {"auction", "auction_entry", "auction_exit"}


def _normalize_auction_leg(code: str, leg: dict[str, Any]) -> None:
    """竞价腿:把腿顶层参数**原地**并进 `mechanical_checks`(求值面单一读方 · PLAN 1.16).

    两件事,顺序不可换:

    1. 给了 `template_id` ⇒ 调 `freeze_auction_checks(code, template_id)` 把模板的
       **占板比**换算成该票的绝对参数冻结进来。这条线 design_C §2 就设计了
       (「五套筹码性格模板 + 8 项防呆经 freeze 冻结进腿」),而 `freeze_auction_checks`
       此前**零调用方** —— 不是有意省略,是接线漏了(铁律 11:先读档案再决定去留,
       结论是接通而不是删)。板别禁用/模板不存在时它返 None,那就什么都不冻结(如实)。
    2. 腿顶层的 `price_band` 复制进 `mechanical_checks.price_band`。
       **不是搬走是复制**:顶层那份是卡面/`holdings_read` 的显示读方(已有三处),
       搬走会让卡面少一行;求值面要的是 checks 里那份。两份同源同批写,不会漂。

    ⚠️ 已有 `mechanical_checks` 里的键**优先**(庭显式写的最具体,模板不许覆盖它)。
    """
    if str(leg.get("leg") or "") not in _AUCTION_LEGS:
        return
    mc = leg.get("mechanical_checks")
    mc = dict(mc) if isinstance(mc, dict) else {}
    tpl_id = leg.get("template_id") or mc.get("template_id")
    if tpl_id:
        from src.fetch.plan_triggers import freeze_auction_checks

        frozen = freeze_auction_checks(code, str(tpl_id))
        if frozen:
            mc = {**frozen, **mc}  # 庭显式写的键覆盖模板换算值
        else:
            mc.setdefault("template_id", str(tpl_id))
    if leg.get("price_band") is not None and "price_band" not in mc:
        mc["price_band"] = leg["price_band"]
    leg["mechanical_checks"] = mc


_SEMANTIC_ALIAS_HINTS: dict[str, str] = {
    "open_price": (
        "ℹ️ 「open_price {op} {v}」按**当日开盘价**核(DEC-273 Q3):买腿开盘不满足 ⇒ 当日 open_hold 不触发、腿不消耗,"
        "次日再核;卖腿不拦(交派发核对)"
    ),
}


def _semantic_alias_notes(legs: list[dict[str, Any]]) -> list[str]:
    """盘中价格腿上用了「别名后语义变了」的 metric ⇒ 回执提示(纯函数 · 只提示不改不拒)."""
    notes: list[str] = []
    for leg in legs or []:
        if str(leg.get("leg") or "") not in _LEDGER_LEGS:
            continue
        conds = (leg.get("mechanical_checks") or {}).get("all")
        for c in conds if isinstance(conds, list) else []:
            if not isinstance(c, dict):
                continue
            tpl = _SEMANTIC_ALIAS_HINTS.get(str(c.get("metric") or ""))
            if tpl:
                notes.append(
                    f"{leg.get('leg')} 腿 · "
                    + tpl.format(op=str(c.get("op") or "?"), v=c.get("value"))
                )
    return notes


# 🪦 DEC-338 最后一轮清扫:庭腿形机器 · 买单快核三个空壳(`dual_leg_reason` · `_apply_court_leg_shape` · `_quick_check_plan`)
#    无调用方,连登记表执行点一起删


def _sell_side_action(leg: Any) -> Any:
    """卖出预案的腿:自填的 `action_on_fire` 不含卖出标记词 ⇒ 前补 `sell · `(纯函数 · 返副本 · W5n 回修 R1(b))."""
    if not isinstance(leg, dict):
        return leg
    text = leg.get("action_on_fire")
    if isinstance(text, str) and text.strip() and arm_side_of(text) == "buy":
        return {**leg, "action_on_fire": f"sell · {text}"}
    return leg


# rule:desk.stop_one_effective
def record_trade_plan_impl(conn: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """预案聚合头写入 + 盘中腿 arm 分流(单事务)· 返 {plan_id, action, ledger_trigger_ids}"""
    code = str(payload["code"])
    side = str(payload["side"])
    origin = str(payload["origin"])
    legs_in: list[dict[str, Any]] = payload.get("legs") or []
    if origin not in _ORIGIN_ARMER:
        raise ValueError(f"origin 非法: {origin}(合法 {sorted(_ORIGIN_ARMER)})")
    if side in ("buy", "add"):
        raise ValueError(BUY_SIDE_RETIRED_MSG)
    _retired_params = [RETIRED_PLAN_PARAMS[k] for k in RETIRED_PLAN_PARAMS if payload.get(k)]
    if _retired_params:
        raise ValueError("; ".join(_retired_params))
    legs_in = [_sell_side_action(lg) for lg in legs_in]
    payload = {**payload, "legs": legs_in}
    trade_date = date.fromisoformat(str(payload["trade_date"]))
    expiry = date.fromisoformat(str(payload["expiry"]))
    if expiry < trade_date:
        raise ValueError(f"expiry {expiry} 早于 trade_date {trade_date}")
    # 🔴 `#788`(2026-10-03)· track 沿血缘继承:payload → 母裁决 holding_horizon → 父裁决 → 同码同侧最近带 track 的预案;
    #    取到写回执,取不到也写回执(B2 降 advisory 不再静默)。聚合头与每条腿都读同一个值。
    _track, _track_notes = _resolve_track(
        conn,
        payload,
        code=code,
        side=side,
        has_ledger_legs=any(str(x.get("leg") or "") in _LEDGER_LEGS for x in legs_in),
    )
    payload = {**payload, "track": _track}
    # 🔴 DEC-235(2026-09-24用户拍板 a+c)· **下单夜写死唯一证伪条件,次晚只核它不重裁**。
    #   🪦 买入侧 `theme_ignition` 庭单必带的那一半随买入预案退场(DEC-338);带了 ⇒ 形状归一 + 活性核
    #   (条件下单夜已成立 / 簇键不存在 / 价明显写错 = 「死证伪」同样拒收)。其余单可选。
    _falsifier_raw = payload.get("falsifier")
    _falsifier: dict[str, Any] | None = None
    _falsifier_notes: list[str] = []
    if _falsifier_raw is not None:
        # 上行型家数证伪(direction='up')在这里拒(只许庭的观察 / 否 · R6)· `allow_cluster_up` 默认 False
        _falsifier = normalize_falsifier(_falsifier_raw, own_code=code)
        # 🔴 R5(2026-11-16 · #1222 ①):卖出侧 `close_below` 价线执行日碰不到 ⇒ 只提示(买入半已退);读不到收盘 ⇒ 回执印未核
        _ld_errs, _ld_note = falsifier_limit_down_errs(
            conn, code=code, falsifier=_falsifier, trade_date=trade_date, side=side
        )
        if _ld_errs:
            raise ValueError("; ".join(_ld_errs))
        if _ld_note:
            _falsifier_notes.append(_ld_note)
        _falsifier_notes.append(
            "🧷 **证伪条件已登记**(DEC-235):"
            + check_falsifier_liveness(conn, code=code, falsifier=_falsifier, as_of=trade_date)
            + " —— 存活核 15:25 / 20:14 每晚核它;命中 ⇒ 撤(`survival_falsifier`),不命中 ⇒ 保留,"
            "次晚庭对本单只答「命中否」不重裁"
        )
    # 🔴 2026-11-06:尾盘腿条件语言形状与 14:48 求值同一判据 ⇒ 写得进去就核得了(此前写口不核,扳机才判非法)。
    #   必须排在剥离坏 metric **之前**:剥离会 pop 掉 `all`(B-1 留痕设计),核剥过的腿会把「metric 写错」误判成「缺 all」整单拒收;
    #   也排在分歧态释放块之前(`close_divergence` 自己 commit)⇒ 这条拒收不碰任何写入。
    #   与 B-1 的分工:metric 写错 = 剥离留痕、腿照挂;形状缺 `all` = 这条卖腿永远不会响 ⇒ 拒收(同 #994 静默丢腿)
    _tail_shape = tail_leg_shape_error(code, legs_in)
    if _tail_shape:
        raise ValueError(_tail_shape)
    # 🔴 派工单 CFIX 第 10 条:盘中换单(`supersedes_plan_id`)不许放宽旧单上的持仓保护腿(撤 / 线下调 / 口径放宽)——
    #    止损盘中只收紧;修前这条路盘中不核,换一张单就能把「跌破 15 分钟没收回」放成「收盘」、把线往下挪(写入之前核 · 不碰任何写)
    if str(payload.get("supersedes_plan_id") or "").strip():
        from src.core.time_utils import now_cn as _now_cn_s

        _loose = supersede_loosen_problem(
            conn,
            old_plan_id=str(payload["supersedes_plan_id"]).strip(),
            legs_in=legs_in,
            now=_now_cn_s(),
        )
        if _loose:
            raise ValueError(_loose)
    # 🔴 DEC-236(2026-09-24用户拍板 A)· **人机分歧态下,庭的卖出 / 减仓预案拒收**(不再每晚重挂同一条卖腿)。
    #   放行只认 `divergence_release` ∈ {kill_hit, user_agreed},并在同事务关分歧态。只拦 position_court(庭);
    #   `user_adhoc` / `sentinel_fallback` 不拦(人自己要卖 / 哨兵兜底不是庭在重挂)。读不到分歧态按放行(warning)。
    _div_notes: list[str] = []
    if side in ("sell", "reduce") and origin == "position_court":
        from src.db.holding_divergence import (
            DIVERGENCE_RELEASES,
            close_divergence,
            is_open,
            read_divergence,
        )

        try:
            _div = read_divergence(conn, code, str(payload.get("account_id") or "main"))
        except Exception as e:  # noqa: BLE001 · 读不到不拦(闸坏不阻塞主链)
            logger.warning(
                f"record_trade_plan · {code} 分歧态读取失败(按放行)· {type(e).__name__}: {e!s:.100}"
            )
            _div = None
        if is_open(_div):
            _rel = str(payload.get("divergence_release") or "")
            if _rel not in DIVERGENCE_RELEASES:
                raise ValueError(
                    f"DEC-236 · {code} 处于人机分歧态(open 自 {(_div or {}).get('opened_at', '?')[:10]} · "
                    f"{str((_div or {}).get('reason') or '')[:80]}),庭的卖出 / 减仓预案拒收 —— 不再每晚重挂同一条卖腿。"
                    f"要放行传 divergence_release='kill_hit'(本仓 kill 硬命中实锤)或 'user_agreed'(用户显式同向认同),"
                    f"或先 set_holding_divergence(state='closed')"
                )
            close_divergence(
                conn,
                code=code,
                account_id=str(payload.get("account_id") or "main"),
                release=_rel,
                reason=f"record_trade_plan 放行 · {str(payload.get('thesis'))[:200]}",
                closed_by="record_trade_plan",
            )
            _div_notes.append(f"🧑 分歧态已按 `{_rel}` 关闭(DEC-236)· 本单放行")
    # ⚠️ 在写聚合头**之前**处理:批2 B-1 起改为「剥离坏条件 + 留痕」而非整单拒收
    #   (整单拒收 = 一条腿写错就让另外两条对的腿也不许存在,方向是少下注)。
    dead_metric_notes = reject_dead_metric_legs(legs_in)

    # ⚠️ DEC-175 §6.4 止损双闸**不在这里补腿**(2026-08-11 端到端验证推翻了初版方案):
    #   初版给每条 close 口径止损腿自动补一条灾难闸腿,但 `uq_trigger_ledger_armed_identity`
    #   = (code, armed_by, trigger_type, arm_side) WHERE armed —— 两条腿身份**完全相同**
    #   ⇒ 灾难闸 ON CONFLICT **覆盖掉常规闸**,结果是常规止损被吃掉、只剩「近跌停才响」,
    #   **比不修更糟**。双闸的正确形态是**一条腿 + 消费侧按 `stop_basis` 用不同口径**
    #   (见 `trigger_scan_job.stop_basis_gate`):盘中走灾难闸、14:48 走收盘闸。
    #   `stop_basis` 这个字段本来就是给消费侧看的口径标记,不该靠加行来表达。

    # 状态:卖出 fail-open=armed(🪦 买入 born 随买入预案 DEC-338 起退场 · 只剩卖出侧)
    status = "armed"

    # 先写聚合头(拿 plan_id),盘中腿再 arm 挂链
    plan_res = tp.upsert_plan(
        conn,
        trade_date=trade_date,
        account_id=str(payload.get("account_id") or "main"),
        code=code,
        side=side,
        origin=origin,
        source_decision_id=str(payload["source_decision_id"]),
        thesis=str(payload["thesis"]),
        legs=legs_in,  # 暂存原始;盘中腿 arm 后回写引用形态
        expiry=expiry,
        track=payload.get("track"),
        target_position_pct=payload.get("target_position_pct"),
        applied_rules=payload.get("applied_rules"),
        status=status,
        # DEC-175 §6.3:做T 腿走 'intraday_t',与裁决庭主线腿在唯一键上分开,
        # 两者同票同向同日可并存(08-10 那晚被迫把 trade_date 写成明天的根因)
        pipeline=str(payload.get("pipeline") or "main"),
        # 0140 不变量②(ISSUE-47):两张必须同生共死的单填同一个 pair_id
        pair_id=payload.get("pair_id"),
        # DEC-235 · 下单夜唯一证伪条件(已归一 · 已活性核)
        falsifier=_falsifier,
    )
    # 🔴 `#784`(2026-10-03)· 同日已 armed 的卖出侧预案 ⇒ **追加腿**而不是整单拒收(边界见 `_leg_append_eligibility`)。
    #    聚合头(thesis / track / expiry / target)沿用原单一个字不动;只多出新腿名的台账行并挂进 plan.legs。
    _appending = False
    _existing_legs: list[dict[str, Any]] = []
    _append_notes: list[str] = []
    if plan_res["action"] == "rejected":
        _existing_plan = tp.get_plan(conn, str(plan_res["plan_id"]))
        _ok, _why_not = _leg_append_eligibility(
            _existing_plan,
            origin=origin,
            side=side,
            legs_in=legs_in,
            supersedes=str(payload.get("supersedes_plan_id") or "").strip(),
        )
        if not _ok:
            return {
                **plan_res,
                "ledger_trigger_ids": [],
                "advisory_notes": dead_metric_notes
                + _track_notes
                + ([_why_not] if _why_not else []),
            }
        _appending = True
        _existing_legs = [
            x for x in ((_existing_plan or {}).get("legs") or []) if isinstance(x, dict)
        ]
        plan_res = {
            "plan_id": str(plan_res["plan_id"]),
            "action": "legs_appended",
            "existing_status": "armed",
        }
    plan_id = plan_res["plan_id"]

    armer = _ORIGIN_ARMER[origin]
    final_legs: list[dict[str, Any]] = []
    trigger_ids: list[int] = []
    # DEC-211 §1.1 / PLAN 2.4 · arm_side → 本次建出的**首条同向预案腿**(同源直挂腿的接任者)
    successor_by_side: dict[str, int] = {}
    _replaced_direct: list[dict[str, Any]] = []
    # `#625`(2026-09-17):价格腿缺顶层 trigger_price 时机器从条款取到的价(回执必带)
    _price_derived: list[str] = []
    _alias_notes = _semantic_alias_notes(legs_in)
    _dup_ident = duplicate_leg_identity(
        legs_in,
        side=side,
        ledger_legs=_LEDGER_LEGS,
        trigger_type_of=lambda lg: _infer_trigger_type(lg, side),
    )
    if _dup_ident:
        raise ValueError(
            f"同一张单里两条腿的台账身份相同(#994):{code} {_dup_ident} —— 台账一条活腿身份 = "
            "(触发方向 · 买卖侧 · 腿名),照写后一条会盖掉前一条、前一档静默丢失。改法二选一:"
            "① 第二档换一个腿名(卖出侧上穿:strength_exit / relay_exit 各一档;卖出侧下穿:intraday_stop / conditional_exit)"
            ";② 合并成一档(一个价位一个股数)· 再多档的分批走 sell_plan 文字由执行官按剧本执行"
        )
    for leg in legs_in:
        leg_kind = str(leg.get("leg") or "")
        if leg_kind not in _LEDGER_LEGS:
            # 🔴 2026-09-02 · PLAN 1.16 / DEC-210(L1 F-04)· 竞价腿参数落到**求值面**上。
            #   竞价腿住 plan.legs(不进 ledger),而 `eval_auction_leg` 只读
            #   `leg.mechanical_checks` —— 庭写在腿顶层的 `price_band` / `template_id`
            #   它一个都看不见 ⇒ 000807 那张单以 `checks={}` 求值,等于没有任何进场判据。
            _normalize_auction_leg(code, leg)
            final_legs.append(leg)
            continue
        ledger_leg = leg_kind
        # 🔴 `#625`(2026-09-17)· 价格腿缺顶层 `trigger_price` ⇒ **在这一层也同源取值**。
        #   `_arm_one` 是三条写路的咽喉,已经会取 / 取不到硬拒;但 `plan.legs` 镜像与本函数回执
        #   存的是庭写的原样腿 —— 卡面 / 就绪包读镜像时仍看到「没有价」,`_stop_with_vol_floor`
        #   算 RR 分母也读不到入场价。写回 `leg["trigger_price"]` 让镜像与台账是同一个数,并回执说明。
        if _num_or_none(leg.get("trigger_price") or leg.get("value")) is None:
            _tt0 = _infer_trigger_type(leg, side)
            if _tt0 in ("above", "below"):
                _dv, _dwhy = derive_price_line_value(_tt0, leg.get("mechanical_checks"))
                if _dv is not None:
                    leg["trigger_price"] = float(_dv)
                    _price_derived.append(
                        f"{code} {leg_kind}: 腿顶层缺 trigger_price ⇒ 取自 {_dwhy}(#625 同源取值)"
                    )
        # ⚠️ DEC-193 · **必须先算再传**:`_stop_with_vol_floor` 会往 `leg["mechanical_checks"]`
        #    写留痕,而 `_with_stop_basis(leg)` 要读同一个 dict。写成两个实参靠
        #    Python 从左到右求值也能对,但那是**依赖求值顺序的正确性**,迟早断。
        _stop = _stop_with_vol_floor(conn, code, leg, payload, side)
        # 🔴 DEC-218 D7:RR 不再是任何闸;🪦 突破腿资格 · 腿形降档 · 派发簇降腿 · 买价不低于止损(#854)只管买入腿,
        #    DEC-338 起随买入预案退场 ⇒ 卖出侧台账腿一律 executable(tier 只由载体规则定)
        _leg_tier = "executable"
        _mc = _with_stop_basis(leg)
        _owner = _live_identity_owner(
            conn,
            code=code,
            armed_by=armer,
            trigger_type=_infer_trigger_type(leg, side),
            arm_side=arm_side_of(
                leg.get("action_on_fire") or ("buy" if side in ("buy", "add") else "sell")
            ),
            leg=ledger_leg,
            exclude_plan_ids={
                str(plan_id),
                str(payload.get("supersedes_plan_id") or "").strip(),
            },
        )
        if _owner is not None:
            raise ValueError(
                f"腿身份被另一张活单占着(矩阵 G6):{code} {ledger_leg} 的活腿 #{_owner['trigger_id']} 属于预案 "
                f"{_owner['plan_id'][:8]}({_owner['side']} · {_owner['status']} · {_owner['trade_date']})。"
                "照写会把那条腿改价改期并改挂到本单,旧单名下仍挂着它 = 两张活单共一条腿。处置二选一:"
                f"① 换单 ⇒ 带 supersedes_plan_id='{_owner['plan_id']}'(旧单同事务收口,腿随新单);"
                "② 两张都要 ⇒ 本单这条腿换腿名,或改价走 manage_trigger(update_price)改旧单那条腿"
            )
        tid = _arm_one(
            conn,
            code=code,
            trigger_type=_infer_trigger_type(leg, side),
            value=_num_or_none(leg.get("trigger_price") or leg.get("value")),
            confirm=leg.get("confirm"),
            expiry=str(expiry),
            action_on_fire=leg.get("action_on_fire")
            or ("buy" if side in ("buy", "add") else "sell"),
            armed_by=armer,
            source_decision_id=str(payload["source_decision_id"]),
            tier=_leg_tier,
            suggested_position_pct=_split_pct(payload, leg),
            stop_price=_stop,
            valid_window=str(leg.get("valid_window") or "session"),
            mechanical_checks=_mc,
            track=payload.get("track"),
            # 🔴 DEC-211 §1.2 / PLAN 2.7 · 寿命合一:本腿的到期由 plan 管(上面传的 expiry
            #   就是 plan.expiry),`_cap_executable_expiry` 的 5 交易日上限不再截它 ——
            #   截了就是「腿恒短于单」= 假的可执行性(单还 armed 而腿已过期)。
            plan_governed=True,
            # 🔴 leg 必须**随 INSERT 一起进去**(0156):它是幂等键第 5 维。
            #    原先靠下面那条 UPDATE 补写 ⇒ INSERT 那一刻 leg=NULL ⇒ 两条腿仍撞同一把钥匙。
            leg=ledger_leg,
            # 派工单 C 组 C1(0346):腿的生效日只由买入成交钩子写(次一交易日 · 钩子在载荷里带内部标记)·
            #   庭 / 执行官经 MCP 写的腿即使带了这个键也不认 ⇒ 武装即生效(生效日不是可写的入参)
            effective_from=(
                leg.get("effective_from") if payload.get(FILL_HOOK_PAYLOAD_FLAG) else None
            ),
        )
        trigger_ids.append(tid)
        with conn.cursor() as cur:
            # leg 已在 INSERT 带入;这里仍写一次是为了**重武装路径**(ON CONFLICT DO UPDATE
            # 不改 leg)与存量行回填,幂等无副作用。
            cur.execute(
                "UPDATE trigger_ledger SET playbook_id=%s, leg=%s, template_id=%s, pipeline='v3' "
                "WHERE trigger_id=%s",
                (plan_id, ledger_leg, leg.get("template_id"), tid),
            )
        # DEC-211 §1.1 / PLAN 2.4:按方向记接任者(同源直挂腿让位时要指向**同向**的预案腿)
        _side_key = arm_side_of(
            leg.get("action_on_fire") or ("buy" if side in ("buy", "add") else "sell")
        )
        successor_by_side.setdefault(_side_key, tid)
        final_legs.append(
            {
                "leg": leg_kind,
                "trigger_id": tid,
                "position_split_pct": leg.get("position_split_pct"),
            }
        )
    if trigger_ids:
        # `#784` 追加模式:原腿引用保留在前、新腿接在后;退役核的 keep 集 = 原腿 ∪ 新腿(否则原腿会被当「上一版残留」转 replaced)
        _legs_out = [*_existing_legs, *final_legs] if _appending else final_legs
        _keep_ids = [
            *[int(x["trigger_id"]) for x in _existing_legs if x.get("trigger_id") is not None],
            *trigger_ids,
        ]
        if _appending:
            _append_notes.append(
                f"➕ **腿已追加到同日已 armed 预案** {str(plan_id)[:8]}(#784):新腿 "
                + " / ".join(f"{fl['leg']} #{fl['trigger_id']}" for fl in final_legs)
                + f" · 原腿 {len(_existing_legs)} 条与聚合头(thesis / track / expiry / target)沿用原单不动;"
                "要改原腿价走 manage_trigger(update_price),要换单填 supersedes_plan_id"
            )
        with conn.cursor() as cur:
            import json

            cur.execute(
                "UPDATE trade_plans SET legs=%s, updated_at=now() WHERE plan_id=%s",
                (json.dumps(_legs_out, ensure_ascii=False), plan_id),
            )
        if _appending:
            # 🔴 2026-10-09(矩阵 G5):追加腿按本次入参到期武装(`plan_governed` 不截 5 日),而原单头的 expiry 不动 ⇒
            #    新腿晚于单到期时,单先在 15:25 收口、连带撤掉这条刚追加的腿。不变量①(载体单不得死在活腿之前)
            #    ⇒ 单到期只抬不降(`sync_plan_expiry` · 由单让位,不拒收庭的腿)。
            _raised = tp.sync_plan_expiry(conn, str(plan_id))
            if _raised:
                _append_notes.append(
                    f"⏫ 原单到期随追加腿抬到 {_raised}(不变量① · 载体单不得死在活腿之前 · 只抬不降)"
                )
        _retire_superseded_legs(
            conn,
            plan_id=plan_id,
            keep_ids=_keep_ids,
            # ⚠️ key 取的是 `final_legs` 的 `leg`(= 裁决庭原始腿名 `leg_kind`),
            #    而退役 SQL 匹配的是 ledger 的 `leg` 列(= `ledger_leg`)。
            #    0156 之后**两者恒等**(那一行改名已被删掉,腿名原样落库)⇒ 现在对得上。
            #    🔴 若将来又引入任何 leg_kind → ledger_leg 的映射,这里会**静默失配**
            #    ⇒ 接任者落回首腿 = 审计链接错(不报错、测试也不一定红)。
            #    到那时必须改成用 `ledger_leg` 建这个映射,别只改一边。
            keep_by_leg={
                str(fl["leg"]): int(fl["trigger_id"])
                for fl in _legs_out
                if fl.get("leg") and fl.get("trigger_id")
            },
            code=code,
        )
        # 🔴 DEC-211 §1.1 / PLAN 2.4 · **同一裁决只许一条载体**:同源直挂腿让位给预案腿。
        _replaced_direct = _retire_direct_arm_siblings(
            conn,
            code=code,
            source_decision_id=str(payload["source_decision_id"]),
            successor_by_side=successor_by_side,
        )
        sync_mirror(conn, code)
    # ⭐ ISSUE-0818E 治本(2026-08-19)· 止损展宽从 mc 内层**上浮到回执顶层** ——
    #   此前展宽只写 `mechanical_checks.stop_vol_floor`(嵌两层 JSONB),裁决庭下裁时
    #   回执里看不见「你给的止损被机器放宽了」⇒ 庭以为挂的是自己那个数。
    #   回执是 LLM 唯一必读面;留痕(mc)与可见性(advisory)是两件事,都要有。
    #   ⚠️ 遍历 legs_in 不是 final_legs:ledger 腿在 final_legs 里已是**引用形态**
    #   ({leg, trigger_id, split})· trace 只活在 legs_in 的原 dict 上。
    # 🔴 2026-10-18(审计 F-5):DEC-291 起 `applied=True` 有两种 —— 庭没给止损按下限生成(generated_from_floor)·
    #    庭给了但窄于下限被改写(widened_to_floor);原句一律印「庭未给止损」= 对庭说错事实,也没说仓位按下限重算。
    floor_notes = [
        stop_floor_note(leg, _t)
        for leg in legs_in
        if (_t := (leg.get("mechanical_checks") or {}).get("stop_vol_floor")) and _t.get("applied")
    ] + [
        # DEC-228 ①:窄于下限**只提示不改写** + 按庭止损重算的仓位并排(与庭给的 target 对照)
        (
            f"⚠️ 止损 {leg.get('leg')} {_t.get('original_stop')} 只有 {_t.get('original_distance_atr')} ATR"
            f"(< 下限 {_t.get('k')} ATR · 下限价 {_t.get('floor_price')})· **噪声击穿风险高** —— "
            f"按庭原样落、不展宽(DEC-228 ①);仓位按庭止损重算:宽度 {_cs.get('width_pct')}% ⇒ "
            f"独立仓位 {float(_cs.get('solo_size') or 0):.1%}"
            f"{'(封顶 ' + format(float(_cs.get('cap') or 0), '.0%') + ')' if _cs.get('cap_hit') else ''}"
            f" vs 单上 target {_cs.get('target_position_pct')}"
        )
        for leg in legs_in
        if (_t := (leg.get("mechanical_checks") or {}).get("stop_vol_floor"))
        and _t.get("advisory")
        and (_cs := (leg.get("mechanical_checks") or {}).get("court_stop_sizing") or {}) is not None
    ]
    _price_notes = (
        ["ℹ️ **触发价同源取值**(#625):" + " · ".join(_price_derived)] if _price_derived else []
    )
    # 🔴 DEC-211 §1.1 / PLAN 2.4(L3 Q7「换单不原子」)· **同事务收口被换掉的旧单**。
    #   病:庭改主意时要么只建新单(旧单挂着变空转、占同标同向唯一名额),要么分两次调用
    #   (中间任何一步失败 = 两张单同时活着,或旧单被撤而新单没建成)。
    #   治:换单是**一件事**,新单落成 + 旧单盖终态章必须在同一个事务里。
    #   ⚠️ 放在腿武装**之后**:新载体先真的存在,才关旧的;中途任何异常整事务回滚,
    #     绝不出现「旧单撤了新单没建成」的裸奔窗口。
    _superseded: dict[str, Any] | None = None
    _supersedes = str(payload.get("supersedes_plan_id") or "").strip()
    if _supersedes:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT plan_id::text AS plan_id, code, side, status FROM trade_plans "
                "WHERE plan_id = %s::uuid",
                (_supersedes,),
            )
            _old = cur.fetchone()
        # 破坏性操作的三道闸(铁律 46):存在 / 同码 / 不是自己。
        # 同码是最要紧的一道 —— 一个 uuid 打错就会把**别的票**的活单盖终态章。
        if _old is None:
            raise ValueError(f"supersedes_plan_id 不存在: {_supersedes}(换单要指得准,不猜)")
        if str(_old["code"]) != code:
            raise ValueError(
                f"supersedes_plan_id {_supersedes} 属于 {_old['code']},与本单 {code} 不同码 —— "
                "换单只能换同一只票的单(异码 = 十有八九是 uuid 复制错了)"
            )
        if str(_old["plan_id"]) == str(plan_id):
            raise ValueError("supersedes_plan_id 指向本单自己 —— 覆盖同日同向单走 upsert,不是换单")
        _superseded = tp.court_dispose_plan(
            conn,
            _supersedes,
            ruling=(
                f"被换单取代(DEC-211 §1.1 载体唯一 · 同事务原子换单)· "
                f"新预案 {plan_id} {code} {side} · thesis: {str(payload['thesis'])[:200]}"
            ),
            actor="research_court",
        )
    # 🔴 DEC-211 §1.1 / PLAN 2.4 · 同源直挂腿被顶掉必须**回执**(不说 = 庭以为自己那条腿还在盯)
    _direct_notes = (
        [
            "🔴 **同源直挂腿已让位**(DEC-211 载体唯一):"
            + " · ".join(
                f"#{r['trigger_id']} [{r.get('tier') or 'advisory'}] {r.get('arm_side')}"
                f"@{r.get('value')} → #{r.get('superseded_by')}"
                for r in _replaced_direct
            )
            + " —— 同一条裁决此后只有预案腿一个载体(09-01 #1604/#1605 同价两卡矛盾即此)"
        ]
        if _replaced_direct
        else []
    )
    _sup_notes = (
        [
            f"🔁 **换单已原子收口**(DEC-211 §1.1):旧预案 {_supersedes[:8]} 已同事务盖终态章"
            f"(名下腿 disarmed {_superseded.get('legs_disarmed')} 条 · 同源直挂腿 "
            f"{_superseded.get('orphan_legs_disarmed')} 条 · 共腿保留 "
            f"{_superseded.get('legs_shared_kept')} 条)"
        ]
        if _superseded
        else []
    )
    return {
        **plan_res,
        "ledger_trigger_ids": trigger_ids,
        "replaced_direct_trigger_ids": [int(r["trigger_id"]) for r in _replaced_direct],
        "superseded_plan": _superseded,
        "falsifier": _falsifier,
        "advisory_notes": (
            dead_metric_notes
            + _track_notes
            + _append_notes
            + _div_notes
            + _falsifier_notes
            + _price_notes
            + _alias_notes
            + floor_notes
            + _direct_notes
            + _sup_notes
        ),
    }


def _retire_direct_arm_siblings(
    conn: Any, *, code: str, source_decision_id: str, successor_by_side: dict[str, int]
) -> list[dict[str, Any]]:
    """同一裁决的**直挂腿**让位给预案腿(🔴 DEC-211 §1.1 载体唯一 · PLAN 2.4 · 2026-09-02).

    ## 病(09-01 真实发生 · 审计 M1)

    庭对同一条裁决产了**两条载体**:`#1604` 走 `record_decision(armed_triggers)` 直挂
    (`playbook_id IS NULL` · `mechanical_checks={}` · 09:30 fired 就推了执行卡)与 `#1605`
    走 `record_trade_plan` 的预案腿(`pending_arm` 等哨兵放行 · 这道放行 DEC-338 已随夜里买单退役),**触发价同为 27.20**。
    于是 09:26 卡二说「未放行」、09:30 执行卡说「可直接执行」—— 同一笔下注,两张卡互相矛盾。
    活 executable 腿 26 条里 10 条(38%)无 plan 血缘,预案层的寿命 / 哨兵 / 同标同向唯一
    三条契约对它们**全部无效**。

    ## 治法:写入侧当场收口,而不是靠事后体检

    `record_trade_plan` 落腿之后,把**同 `source_decision_id` ∧ `playbook_id IS NULL` ∧ 同
    `arm_side`** 的活腿转 `replaced` + `superseded_by=<同向预案腿>`。
    与 `_retire_superseded_legs`(同 plan 内上一版残留腿)是同一范式的第二条:
    那一条治「同一张单的旧版腿」,本条治「**同一条裁决的另一个载体**」。

    ⚙️ 三个边界(改前先读):

    1. **只碰 `playbook_id IS NULL`** —— 挂在别的预案下的腿归那张单的处置管
       (与 `court_dispose_plan` 的共腿保护同一条道理);
    2. **同码限定** —— `source_decision_id` 理论上可跨码(血缘校验只保证「决策存在且同码」),
       多一道 `code` 闸不会漏本单的腿,却能挡住任何异码误伤(与 `court_dispose_plan`
       PLAN 1.6 段逐字同款);
    3. **按方向配接任者** —— 直挂的止损腿不该被指到进场腿上(能跑,而审计链是错的)。
       本次没建出同向预案腿的方向**一条都不碰**:没有接任者 = 不该宣布「被取代」。

    ⚠️ 终态选 `replaced` 不选 `disarmed` / `vetoed`:反事实账本要分得清
    「被新版取代」「人工撤防」「哨兵否决」三种消失(同 `_retire_superseded_legs` 理由 2)。

    ⚠️ **本函数只在建出了预案腿时被调**(`trigger_ids` 非空)。整单只有竞价腿时没有接任者可指,
    那种残留由探针 `LEDGER_CHECKS['dup_carrier_same_source']` 报进每日必办 ——
    sweep 改状态、probe 只报,两者分工见 DEC-211 §2(DEC-209 措辞订正)。
    """
    if not source_decision_id or not successor_by_side:
        return []
    import json as _json

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger t SET status='replaced', "
            "superseded_by = (%s::jsonb ->> t.arm_side)::bigint "
            f"WHERE t.playbook_id IS NULL AND {LIVE_OR_PENDING_SQL} "
            "  AND t.source_decision_id = %s::uuid "
            "  AND t.code = %s "
            "  AND t.arm_side = ANY(%s::text[]) "
            "RETURNING trigger_id, arm_side, value, tier, armed_by, superseded_by",
            (
                _json.dumps({str(k): int(v) for k, v in successor_by_side.items()}),
                source_decision_id,
                code,
                list(successor_by_side.keys()),
            ),
        )
        retired = [dict(r) for r in cur.fetchall()]
    if retired:
        detail = [f"#{r['trigger_id']}@{r['value']}→#{r['superseded_by']}" for r in retired]
        logger.warning(
            f"trade_plan_tools · {code} 同源直挂腿让位预案腿 {len(retired)} 条"
            f"(DEC-211 载体唯一)· {detail}"
        )
    return retired


def _retire_superseded_legs(
    conn: Any, *, plan_id: str, keep_ids: list[int], keep_by_leg: dict[str, int], code: str
) -> list[int]:
    """同日预案被覆盖时,把**上一版遗留的腿**转 `replaced`(2026-08-19 · ISSUE-0817K 真根因).

    ## 病(300308 · 2026-08-18 20:30 真实发生)

    `record_trade_plan` 对同日同标同向的预案是**覆盖**语义,且 `trade_plans.legs`
    是**全量覆盖**(不是 append)。那晚裁决庭改了三次主意:
    21:29 `947/5.5%` → 21:39 `900/4.0%` → 终版 `855/3.0%`(thesis 自己写着「**终版 ·
    覆盖同晚前两版**」)。`legs` 被正确覆盖成终版一条腿(`#1421`),
    **而前两版建出来的 `#1416` / `#1419` 留在 `trigger_ledger` 里没人管** ——
    plan 的 legs 不认它们,它们却仍是 `pending_arm`。

    后果由哨兵触发:`review_trade_plan(action='arm')` 按 **`playbook_id` 批量转态**
    ⇒ 三行一起转 `armed` ⇒ 它们的完整幂等键
    `(code, armed_by, trigger_type, arm_side, COALESCE(leg,''))` **完全相同**
    ⇒ 撞唯一索引 ⇒ **一条冲突整条回滚 ⇒ 一条都挂不上**,plan 永远停在 `born`。

    🔴 **根因不是「同名多档」**(2026-08-18 的第一版诊断错在这里,交接件与
    `ISSUE-0817K` 里那句「三档同名」已订正):裁决庭**只产了一条腿**,legs JSON 里就一条。
    三行同名是**版本残留**,不是三个档位。
    ⇒ 所以修法既不是给 leg 加序号(`ck_trigger_ledger_leg` 是**白名单枚举**会直接拒
    `sweet_2`;而且枚举里装的是腿的**类型**,序号会污染该列语义),
    也不是动幂等键(0156 刚动过,而它是两次真实止损被覆写立的)。

    ## 治法:让 ledger 跟着 `legs` 一起被覆盖

    这不是新策略,是**一致性修复**:`legs` 本来就是全量覆盖语义,ledger 也该跟着走。
    与 `dossier_gate_materialize`(「先撤本 armer 的旧腿再按最新档案重挂」)
    和 `replace_for_armer` 同模式 —— 系统里本来就有这个做法,只是 plan 这条路径漏了。

    ⚙️ **三个实现选择各自的理由(改前先读)**:

    1. **直接 UPDATE 而不调 `trigger_ledger.disarm()`** —— `disarm()` 的 WHERE 是
       `status = 'armed'`,**不收 `pending_arm`**;而本场景的残留腿全是 `pending_arm`。
       照它写会得到一个**看起来做完了、行为一个字没变、且不报错**的修复。
       直接覆盖 `LIVE_OR_PENDING_SQL` 是 `veto` 分支已在跑的同形制(批2 B-4
       「终态写方必须同时覆盖 pending_arm」的配套义务)。
    2. **终态选 `replaced` + `superseded_by`** —— 语义正是「被新版取代」,
       与 `replace_for_armer` 一致;审计链能从归档行找到接任触发器。
       不用 `disarmed`(那是人工撤防)也不用 `vetoed`(那是哨兵否决)——
       反事实账本要分得清这三种消失。
    3. **log 读 `RETURNING` 的真实行,不读预查的行** —— 否则一旦 WHERE 写窄了,
       日志会照样报「退役 N 条」而库里一行没变。

    ⚠️ **只动本 plan 名下、且不在新 legs 里的活腿**:按 `playbook_id` 限定
    ⇒ 不碰别的预案(含做T `pipeline='intraday_t'` 那张——它是**另一个 plan_id**);
    `fired` / `disposed` 的历史行一律不动(既成事实不是待办)。
    同一张单**真的两档**(XXXXXX `#1374` sweet + `#1375` pullback_entry,两条都在 legs 里)
    一条都不会被碰。同档改价走 `_arm_one` 幂等 upsert,`trigger_id` 稳定
    ⇒ 它在 `keep_ids` 里,也不会变成孤儿。

    🔑 **不放松任何约束** —— 幂等键、CHECK 枚举、DEC-173 防覆盖锁全部原样;
    改的只是「上一版的腿该不该继续活着」,而它本来就不该。
    """
    if not plan_id or not keep_ids:
        return []
    import json as _json

    successor = int(keep_ids[0])
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger SET status='replaced', "
            # 🔴 接任者按 **leg 同名** 匹配,不是一律指向 keep_ids[0]。
            #    两档单(sweet + pullback_entry)一起改价时,若都指向首腿,
            #    pullback 的审计链会被接到 sweet 上 —— 能跑,而链是错的。
            #    同名找不到才落回首腿(整单改了腿名的情形,总比 NULL 强)。
            "superseded_by = COALESCE((%s::jsonb ->> COALESCE(leg, ''))::bigint, %s) "
            f"WHERE playbook_id=%s AND {LIVE_OR_PENDING_SQL} "
            # 显式 cast:trigger_id 是 bigint,不 cast 会撞
            # `operator does not exist: bigint = integer[]`(现查实测)
            "AND NOT (trigger_id = ANY(%s::bigint[])) "
            "RETURNING trigger_id, leg, value, superseded_by",
            (
                _json.dumps({str(k): int(v) for k, v in (keep_by_leg or {}).items()}),
                successor,
                plan_id,
                [int(x) for x in keep_ids],
            ),
        )
        retired = [dict(r) for r in cur.fetchall()]
    if retired:
        detail = [
            f"#{r['trigger_id']} {r['leg']}@{r['value']}→#{r['superseded_by']}" for r in retired
        ]
        logger.warning(
            f"trade_plan_tools · {code} 覆盖预案时退役 {len(retired)} 条上一版残留腿 · {detail}"
        )
    return [int(r["trigger_id"]) for r in retired]


STOP_BASIS_DEFAULT = "close"
SELL_DOWN_STOP_BASIS_DEFAULT = "intraday"
#: 派工单 C 组 C2:`hold_15m` = 跌破后 `trigger_ledger.STRUCT_STOP_HOLD_MIN` 分钟没收回(结构止损缺省口径 · 状态记在腿上)
_VALID_STOP_BASIS = ("close", "intraday", "unknown", "hold_15m")


def reject_dead_metric_legs(legs: list[dict[str, Any]]) -> list[str]:
    """写入侧拦「永远触发不了的腿」(DEC-173 收尾批 · 与 ledger_health ⑨ 共用判据)

    ⚠️ 批2 B-1(2026-08-09)· **从「整单 raise」改为「该腿降级 + 显式留痕」**(参 DEC-161 B2
    「降级不崩事务」)· 返回 advisory 串列表(空 = 全合法),调用方回贴给写入方。

    为什么不再整单 raise:一张下注单常有 2-3 条腿,其中一条 metric 写错就把**整张单**打回,
    等于「一条腿的护栏没写对 ⇒ 另外两条对的腿也不许存在」—— 方向是少下注,
    与「载体不静默 · 买点与卖点同为机会」相反。降级后:坏腿的机械条件被剥掉(**不带着假护栏落库**,
    这是原 raise 真正要防的东西)+ 显式留痕 + 体检⑨ 扫得到,而好腿照常武装。
    ⚠️ 剥掉 ≠ 静默:`mechanical_checks['dead_metric_stripped']` 记原文,卡面与体检都读得到。

    ⚠️ 2026-08-08 存量真核:3 张 live 预案的腿因 metric 名不在枚举而永远 `data_missing` ——
    XXXXXX sell 写 `close_price`(真名 `price`)已空转 4 天 · XXXXXX reduce 写 `position_size`
    (本批补进枚举)· XXXXXX buy 写 `auction_price`。**写的人自认写了条件,机器自认没看懂,
    两边都不报错**,腿就这么挂着装样子 —— 比不挂更坏:台账上看着「有」,实际零。

    与 `trigger_lint`(条件写反)是同一范式的第二条:写入侧拦新的 + 体检项扫存量。

    🔴 **必须扫全部腿,不能挂在 `_with_stop_basis` 里** —— 那个函数只在
    `leg_kind in _LEDGER_LEGS`(sweet/pullback_entry/intraday_stop/conditional_exit)时才被调,
    而出事的三条腿恰好是 `close` / `auction`,全在 `continue` 分支里被跳过 ⇒
    校验会变成永不执行的死代码(批4 已经踩过一次同款位置错)。
    """
    from src.fetch.plan_triggers import lint_tail_metrics

    notes: list[str] = []
    for leg in legs:
        problems = lint_tail_metrics(leg.get("mechanical_checks"), leg.get("leg"))
        if not problems:
            continue
        mc = dict(leg.get("mechanical_checks") or {})
        stripped = mc.pop("all", None)
        if stripped is not None:
            mc["dead_metric_stripped"] = stripped  # 原文留痕:体检⑨ 与卡面都读得到
        mc["dead_metric_notes"] = problems
        leg["mechanical_checks"] = mc
        notes.append(
            f"⚠️ 腿 {leg.get('leg') or '?'} 的机械条件挂了也永远不会触发,**已剥离不落库**"
            "(该腿仍按价格线武装):" + " · ".join(problems)
        )
        logger.warning(f"record_trade_plan · dead_metric 降级 · leg={leg.get('leg')} · {problems}")
    return notes


#: 🔴 全盘复盘 12-03 B-8(M028):ATR 一律读前复权(`daily_quotes_qfq`)—— 除权日不复权会造一根假的巨大真实波幅
#:   (与 `position_guard._GUARD_ATR_SQL` · `desk_act._ATR_QFQ_SQL` 同表同写法)· 评审 money S2(12-04):复权价 NULL 不回落原价
#:   (迁移 0208 约定)· NULL 行由 `volatility.atr_pct` 跳过(记缺)
_ATR_SQL = """
SELECT high, low, close FROM daily_quotes_qfq
WHERE code = %(code)s ORDER BY trade_date DESC LIMIT 25
"""
#: 恐慌腿的宽基 ETF 日线不在 daily_quotes(设计稿 2026-11-01 §4)· ETF 没有复权视图 ⇒ 读原表
_ATR_SQL_ETF = """
SELECT high, low, close FROM etf_daily_quotes
WHERE code = %(code)s ORDER BY trade_date DESC LIMIT 25
"""


def _protected_position_direction(side: str) -> int:
    """止损展宽的方向 = **被保护的那个仓位的方向**,不是这张单的下单方向(0827C-2).

    ## 病(2026-08-27 实测,三条不是一条)

    原来写的是 `direction=1 if side in ("buy","add") else -1` —— 把**下单方向**
    当成了**仓位方向**。于是卖出侧的保护腿被往**上**展宽:

    | trigger | code | arm_side | 原止损 | 展宽后 | 当时现价 |
    |---|---|---|---|---|---|
    | 1584 | 688008 | sell | N | **N** | N |
    | 1379 | 300502 | sell | N | **N** | — |
    | 1389/1383 | XXXXXX | sell | N | (更早批次) | — |

    227.94 **高于当时现价 221.22** ⇒ 一个「跌到 227.94 就止损」的卖出保护腿,
    在 221 的价位上客观无意义。08-27 庭是靠 `court_ruling` 绕过去的(以 202.00 为准),
    **绕过 ≠ 修好**:全表 4 条卖出侧展宽 **4 条全错**(买入侧 11 条全对)。

    ## 为什么方向是这样(把交接件要求「先写清楚」的那句写死)

    `apply_stop_floor` 的 `direction` 语义是**持仓方向**:`+1` 多头(止损在下方,
    展宽 = 往下挪)· `-1` 空头(止损在上方,展宽 = 往上挪)。

    而 `side` 描述的是**这张单往哪个方向下**:
    - `buy`/`add` = 建/加**多头** ⇒ 保护的是多头 ⇒ `+1`
    - `sell`/`reduce` = **减/平一个已有的多头** ⇒ 保护的**仍然是那个多头** ⇒ 也是 `+1`

    🔑 **减多头 ≠ 持空头。** 卖出单的保护腿是「这个多头跌破 X 就走」,止损永远在下方。

    ## 为什么可以直接返 +1(而不是留一个可配的空头分支)

    A 股个股**不存在做空仓位**:融券不走本流水线,股指期货是另一个 domain
    (`trade_plans` 现查全表 81 张单,code 前缀只有 600/601/603/300/002/688,
    零期货合约)。留一个永远走不到的 `-1` 分支,等于留一个**没有测试覆盖、
    却会在有人误传时静默生效**的错误入口 —— 那正是本 bug 的原始形态。
    真要接空头仓位时,应从**持仓**读方向,而不是从下单方向猜。
    """
    del side  # 有意不用:仓位方向不由下单方向决定(见 docstring)
    return 1


# rule:stop.floor_atr
def _stop_with_vol_floor(
    conn: Any, code: str, leg: dict[str, Any], payload: dict[str, Any], side: str
) -> float | None:
    """⭐ DEC-193 · 止损**宽度**波动率下限闸(机械层 · 判断仍归 LLM)。

    LLM 按它的方法论定止损(swing 结构低点 / core 估值锚 / t1 硬止损),
    本函数只做一件事:**不管你怎么定的,不得窄于 k×ATR20**(k = `volatility.STOP_FLOOR_ATR_K` 单值 · DEC-214 起三轨分档退役)。
    比下限更宽的原样保留 —— **只放宽不收紧**。

    🔴 为什么非加不可(实测):6 笔已平仓的系统下注**全部止损出局**,
    其中 5 笔止损设在 1.5σ 以内(最窄 **0.68σ**),而止损之后
    600183 最高 **+29.8%** / 688019 **+19.0%** / 301307 **+10.4%**
    ⇒ **不是选股差,是止损比噪声还窄,被随机波动打掉。**
    根因不是 LLM 违规 —— 当时 `HARD_RULES`(2026-09-05 已归档 · DEC-218 D11)写的「结构止损」在高波动股上
    天然就落在 1σ 附近,是**规则缺一条波动率下限**。

    ⚠️ **只动宽度,不动触发口径**:止损按收盘还是按盘中判(`stop_basis`)
    是 ISSUE-19(b) 已拍板的另一件事,本函数一概不碰(`_with_stop_basis` 照旧)。
    ⚠️ 全程兜底:算不出 ATR / 拿不到入场价 ⇒ **原样返回**,绝不因为这条闸挡住落库
    (预案落不了库比止损窄危险得多)。
    """
    raw = _num_or_none(leg.get("stop_price"))
    entry = _num_or_none(leg.get("trigger_price") or leg.get("value"))
    if entry is None:
        return raw
    if raw is not None and str(side).lower() in ("sell", "reduce", "trim"):
        mc = dict(leg.get("mechanical_checks") or {})
        mc["stop_vol_floor"] = {
            "applied": False,
            "reason": "sell_side_protection_leg_exempt",
            "original_stop": raw,
            "note": "卖出保护腿的触发价即保护位 · 其 stop_price 不是入场风险腿,不套波动率下限(B-07)",
        }
        leg["mechanical_checks"] = mc
        return raw
    if raw is not None and raw >= float(entry):
        # 🔴 DEC-291:止损不在买价之下 ≠「太窄」,是买点已破结构(#854 写口拒收的那一类)——
        #    原样交回,不许被下限「放宽」成一个合法止损把错单洗白(施工时用例当场抓到)。
        return raw
    try:
        with conn.cursor() as cur:
            cur.execute(_ATR_SQL_ETF if is_etf_code(code) else _ATR_SQL, {"code": code})
            bars = [
                {"high": r[0], "low": r[1], "close": r[2]} if not isinstance(r, dict) else dict(r)
                for r in cur.fetchall()
            ]
        atr = atr_pct(bars)
        new, trace = apply_stop_floor(
            entry_price=float(entry),
            stop_price=float(raw) if raw is not None else None,
            atr20=atr,
            track=payload.get("track"),
            direction=_protected_position_direction(side),
        )
        mc = dict(leg.get("mechanical_checks") or {})
        if trace.get("reason") == "widened_to_floor" and raw is not None:
            mc["stop_vol_floor"] = {**trace, "court_stop": raw, "new_stop": new}
            leg["mechanical_checks"] = mc
            logger.warning(
                f"record_trade_plan · 止损窄于下限 ⇒ 放宽到下限 {code} {leg.get('leg')} · {raw} → {new}"
                f"({trace.get('original_distance_atr')}ATR < 下限 {trace['k']}ATR · 仓位按 {new} 算 · DEC-291)"
            )
            if new is not None:
                _court_stop_sizing(leg, entry=float(entry), stop=float(new), payload=payload)
            return new
        if trace.get("applied"):
            # 庭没给止损 ⇒ 按下限**生成**(不是改写判断 · 保住 executable 四字段齐 · ISSUE-42)
            logger.warning(
                f"record_trade_plan · 止损按下限生成 {code} {leg.get('leg')} · → {new} · "
                f"下限 {trace['k']}ATR(ATR20={trace.get('atr20_pct')}%) · {trace['reason']}"
            )
            mc["stop_vol_floor"] = {**trace, "new_stop": new}
            leg["mechanical_checks"] = mc
            if new is not None:
                _court_stop_sizing(leg, entry=float(entry), stop=float(new), payload=payload)
            return new
        if raw is not None:
            _court_stop_sizing(leg, entry=float(entry), stop=float(raw), payload=payload)
        return new
    except Exception as e:  # noqa: BLE001 · 闸失败只丢下限,不丢预案
        logger.warning(f"record_trade_plan · 止损下限闸失败 {code} · {type(e).__name__}: {e}")
        return raw


# rule:sizing.single_cap
def _court_stop_sizing(
    leg: dict[str, Any], *, entry: float, stop: float, payload: dict[str, Any]
) -> dict[str, Any] | None:
    """仓位按**生效止损**重算:`risk_budget ÷ |entry − stop|`(封顶 SINGLE_CAP)· 落腿留痕 + 回执.

    生效止损 = 庭止损与 A 类下限里更宽的那个(DEC-291 · 窄于下限已在上游改写成下限价 · 那一支只服务庭的买入预案,DEC-338 起买入预案整单拒收)。
    F0 的 `solo_size` 分母是 ATR 下限几何(建包时庭还没定止损);庭一旦写了比下限更宽的止损,
    仓位就该按**这个**宽度算 —— 仓位与离场必须同用一个止损(DEC-228 N9 的病)。
    只算不裁:`target_position_pct` 仍是庭的;差异印在回执里给庭看。宽度 ≤0 ⇒ 不算(如实 None)。
    """
    if entry <= 0 or stop <= 0 or stop >= entry:
        return None
    width_pct = (entry - stop) / entry * 100.0
    raw_solo = RISK_BUDGET_PCT / width_pct
    solo = min(SINGLE_CAP, raw_solo)
    out = {
        "width_pct": round(width_pct, 4),
        "risk_budget_pct": RISK_BUDGET_PCT,
        "solo_size_raw": round(raw_solo, 4),
        "solo_size": round(solo, 4),
        "cap": SINGLE_CAP,
        "cap_hit": raw_solo > SINGLE_CAP,
        "target_position_pct": payload.get("target_position_pct"),
        "note": "仓位按生效止损重算(庭止损窄于 A 类下限时已放宽到下限 · DEC-291)· 只算不裁",
    }
    mc = dict(leg.get("mechanical_checks") or {})
    mc["court_stop_sizing"] = out
    leg["mechanical_checks"] = mc
    return out


def _with_stop_basis(leg: dict[str, Any]) -> dict[str, Any]:
    """把腿上的 `stop_basis` 归一进 mechanical_checks(有 stop_price 才记 · 无止损不制造噪声)"""
    mc = dict(leg.get("mechanical_checks") or {})
    if _num_or_none(leg.get("stop_price")) is None:
        # 合入评审 LOW(DEC-328 ①):没有 stop_price 的卖腿,庭**明写**的口径也要留下(否则「明写收盘照收盘」只对有止损价的腿成立)
        _b = str(leg.get("stop_basis") or "").strip().lower()
        if _b in ("close", "intraday"):
            mc["stop_basis"] = _b
        return mc
    basis = str(leg.get("stop_basis") or "unknown").strip().lower()
    if basis not in _VALID_STOP_BASIS:
        raise ValueError(
            f"stop_basis 非法:{basis!r}(合法 {_VALID_STOP_BASIS[:2]} · 不传 = unknown → 卖出下穿腿按盘中、其余按 close · DEC-328 ①)"
        )
    mc["stop_basis"] = basis
    return mc


def leg_checks_with_basis(leg: dict[str, Any]) -> dict[str, Any]:
    """预案腿的 `mechanical_checks` · 并上腿顶层声明的 `stop_basis`(读侧 · 不抛).

    🔴 2026-10-08:只住 `trade_plans.legs` 的竞价 / 尾盘腿不进扳机台账 ⇒ 不过 `_with_stop_basis` 归一,
    `stop_basis` 留在腿顶层;卡二 / 卡三 / 卡一按 `mechanical_checks` 读 ⇒ pm 槽 XXXXXX 尾盘腿明写 `close`,
    卡三仍印「⚠️ 口径未声明」(若声明的是 `intraday` 则会被当收盘口径印)。台账腿已归一,本函数对它们是恒等。
    """
    mc = dict(leg.get("mechanical_checks") or {})
    basis = str(leg.get("stop_basis") or "").strip().lower()
    if "stop_basis" not in mc and basis in ("close", "intraday"):
        mc["stop_basis"] = basis
    return mc


# rule:trigger.sell_down_basis_default
def effective_stop_basis(
    mechanical_checks: dict[str, Any] | None, *, sell_down: bool = False
) -> tuple[str, bool]:
    """读侧单一真相:返 (执行口径, 是否为声明值)

    `unknown`/缺失 → 兜底口径(`sell_down=True` 卖出下穿腿 ⇒ 'intraday' · DEC-328 ①;其余 ⇒ 'close'),
    并**如实告诉调用方这是兜底不是声明**。两者混为一谈就会出现「卡上写着收盘口径」而其实没人声明过 —— 那是另一种编造。
    """
    basis = str((mechanical_checks or {}).get("stop_basis") or "unknown").lower()
    if basis in ("close", "intraday", "hold_15m"):
        return basis, True
    return (SELL_DOWN_STOP_BASIS_DEFAULT if sell_down else STOP_BASIS_DEFAULT), False


def _num_or_none(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _split_pct(payload: dict[str, Any], leg: dict[str, Any]) -> float | None:
    """腿级建议仓位 · **买入侧** = target × split%(信封语义);**卖出侧** = target 原样.

    ⚠️ 批1 1.4 钦定(2026-08-09 ·用户拍板)· 重大变更需当场拍板
    原实现**不分 side**,一律 `tpp * split/100`,两个独立的错:

    ① **卖出侧乘分腿是没有语义的乘法**:DEC-163 目标权重制下 `target_position_pct` 是
       **终点权重**(「减到 X%」),不是「这次卖多少」。乘 split 得到的数既不是终点也不是增量。
       `auction_trigger._exec_params_line` 的显示侧已在 DEC-173 收尾批按此口径修过,
       **写入侧一直没跟上** —— 同一语义两处不同步,正是这批在治的病。
    ② **`split/100` 假定 split ∈ 0-100**,而存量里有写 `1` 表示「全额」的
       ⇒ 被当 1% ⇒ **落库值小 100 倍**。生产真核 @2026-08-09:5 条腿中招
       (XXXXXX target N → 落库 N;XXXXXX N → N)。

    修①即可覆盖上面全部 5 条(它们都是卖出侧)。买入侧的 split 歧义单独如实告警,
    **不猜意图** —— 与显示侧「单腿写 split=1 的 4 处,分数/百分数混淆,直接不显示」同纪律。
    """
    tpp = _num_or_none(payload.get("target_position_pct"))
    if tpp is None:
        return None
    side = str(payload.get("side") or "")
    if side in _SELL_SIDE_FOR_SPLIT:
        # 终点权重原样落库(0 = 清仓)· 分腿比例另存 legs[].position_split_pct,两个数各说各的事
        return round(tpp, 5)
    split = _num_or_none(leg.get("position_split_pct"))
    if split is not None and 0 < split <= 1:
        # 1 到底是「1%」还是「100%」分不出 —— 不猜:按 0-100 口径算(偏保守=少买),但如实告警
        logger.warning(
            f"record_trade_plan · position_split_pct={split} 语义歧义(1%? 100%?)· "
            f"按 0-100 口径当 {split}% 算(保守侧)· code={payload.get('code')} "
            f"leg={leg.get('leg')} —— 分腿请写 40/60 这样的 0-100 值"
        )
    return round(tpp * (split / 100 if split else 1.0), 5)



EXIT_REALIZE_EPSILON = 0.005
#: 🪦 兑现腿卖出比例 50%(DEC-213 §3)—— 派工单 C 组 C3(DEC-341 · 规则 `holding.realize_checkpoint`)起**不再是成交钩子的兜底口径**:
#:   兑现位 = 复核点,没裁机器兜底卖持仓的三分之一(`trigger_ledger.REVIEW_POINT_DEFAULT_SELL_FRAC`)· 新挂的复核点腿写 1/3。
#:   常量留着只因 `profit_guard` 注释引它(浮盈保护腿卖一半的机制不动 · C3.3)。
EXIT_REALIZE_SPLIT = 0.50
#: 兑现腿 `valid_window` —— 盘中即时(它就是要在到价那一刻出卡)
_EXIT_REALIZE_WINDOW = "session"
RETAIL_ABSORB_TAKEOVER_PCTILE = 0.9
RETAIL_TAKEOVER_TAIL_SPLIT = 0.25
#: 尾盘分批腿 `valid_window` —— 归 14:48(`trigger_scan` 显式跳过 `t+1_tail`,不会盘中误 fire)
_EXIT_TIME_WINDOW = "t+1_tail"
#: 出场结构的留痕标记(写进 `applied_rules`)· 幂等判据与审计都读它
EXIT_STRUCTURE_TAG = "dec213_exit_structure_at_fill"
#: 成交钩子调 `record_trade_plan_impl` 时载荷里的内部标记(只有它可以给腿写生效日 · 派工单 C 组 C1)
FILL_HOOK_PAYLOAD_FLAG = "_exit_structure_fill_hook"
MIN_DISCIPLINE_STOP_PCT = 0.15


def _decision_for_exit_structure(conn: Any, decision_id: str) -> dict[str, Any] | None:
    """读建仓决策的兑现承诺三件套 + 止损 + 轨道(出场结构的全部输入 · 不猜任何一个)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT stock_code, action_type::text AS action_type, source::text AS source,
                   holding_horizon, realize_window_td, realize_deadline, realize_basis,
                   target_prices, stop_loss_trigger, thesis_statement,
                   -- ⚠️ `stop_loss_basis` **不是列** —— DEC-173 批4 F3(b) 把它落进
                   --    `source_chain` JSONB(同 data_source 先例)。照「列」去读会 UndefinedColumn。
                   source_chain->>'stop_loss_basis' AS stop_loss_basis,
                   -- 派工单 C 组 C2:包 A 的买入入参 `stop_basis`(hold_15m / close / touch · W0-SPEC §4.0)若落 source_chain 就在这一格
                   source_chain->>'stop_basis' AS stop_basis_input,
                   -- 🔴 PLAN 4.3 返工①(2026-09-03 · 总控)· 「照哪条裁决执行」= `parent_decision_id`
                   --    (DEC-215 §1.4 钉死 · 复用 DEC-075 的 lineage 列,不另立新列)。
                   --    成交事实行**按 PLAN 1.7 被豁免兑现承诺**(`realize_window_td` / `realize_basis`
                   --    传了也会被丢弃 · 见 `record_decision.py` `_is_fill_report` 段)⇒ 出场结构的
                   --    三件套必须能沿血缘回到那条**裁决行**去取,否则每一笔自主买入都只能走兜底。
                   parent_decision_id::text AS parent_decision_id,
                   -- W5n 第 6 组:本行是指令(取本行)还是成交事实行(缺的取父那一跳)
                   decision_class::text AS decision_class,
                   COALESCE(account_id, 'main') AS account_id
            FROM decisions WHERE decision_id = %(d)s::uuid
            """,
            {"d": decision_id},
        )
        row = cur.fetchone()
    return dict(row) if row else None


#: 指令账里成交钩子要读的几格(包 A 的入参 · W0-SPEC §4.0 · 键不在就按缺省 · 宽容读):
#:   结构止损口径 `basis_readings.risk.stop_basis` / `price_trace.stop_basis` · 快核用的 ATR `price_trace.sizing.atr20_pct` ·
#:   次日预期表 `price_trace.next_day_plan.{beat, inline, miss}`(或 `price_trace.next_day_plan.expect.{…}`)· 把握档 `basis_readings.risk.conviction`
_SQL_DIRECTIVE_EXTRAS = """
SELECT basis_readings, price_trace FROM desk_directives WHERE decision_id = %(d)s::uuid
"""


def _js_dict(v: Any) -> dict[str, Any]:
    import json as _json

    if isinstance(v, str):
        try:
            v = _json.loads(v)
        except ValueError:
            return {}
    return v if isinstance(v, dict) else {}


def _directive_extras(conn: Any, decision_id: str | None) -> dict[str, Any]:
    """指令账里与出场腿有关的几格(读不到 = 空 dict · 不抛 · savepoint 隔离)· 键名见 `_SQL_DIRECTIVE_EXTRAS` 上方."""
    if not decision_id:
        return {}
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_DIRECTIVE_EXTRAS, {"d": str(decision_id)})
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 指令账读不到只少几格(口径走缺省 · 不阻断成交)
        logger.warning(
            f"exit_structure · 指令账 {str(decision_id)[:8]} 读失败 · {type(e).__name__}: {e!s:.100}"
        )
        return {}
    if not row:
        return {}
    br, pt = _js_dict(row.get("basis_readings")), _js_dict(row.get("price_trace"))
    risk = _js_dict(br.get("risk"))
    ndp = _js_dict(pt.get("next_day_plan"))
    out: dict[str, Any] = {
        "stop_basis": risk.get("stop_basis") or pt.get("stop_basis"),
        "atr20_pct": _num_or_none(_js_dict(pt.get("sizing")).get("atr20_pct")),
        "conviction": risk.get("conviction"),
        "next_day_plan": ndp,
    }
    return out


# rule:stop.two_kinds
def structure_stop_basis(*candidates: Any, legacy: Any = None) -> tuple[str, str]:
    """结构止损口径(纯函数)→ (输入口径 ∈ hold_15m / close / touch, 来源一句).

    取序:候选里第一个合法的新口径(包 A 的 `stop_basis` 入参 · 指令账 / 决策行)→ 旧口径 `stop_loss_basis`
    (`close` → close · `intraday` → touch)→ 缺省 `hold_15m`(规则 `stop.two_kinds` · W0-SPEC §4.0)。
    """
    for c in candidates:
        v = str(c or "").strip().lower()
        if v in tl_db.STOP_BASIS_INPUTS:
            return v, "指令写的口径"
    lv = str(legacy or "").strip().lower()
    if lv == "close":
        return "close", "旧入参 stop_loss_basis=close"
    if lv == "intraday":
        return "touch", "旧入参 stop_loss_basis=intraday(= 盘中一碰)"
    return tl_db.STOP_BASIS_DEFAULT_STRUCTURE, "指令没写口径 ⇒ 缺省跌破后 15 分钟没收回"


# rule:stop.two_kinds
# rule:stop.floor_atr
def disaster_stop_price(
    entry: float | None,
    atr20_pct: float | None,
    *,
    k: float | None = None,
    structure_stop: float | None = None,
) -> tuple[float | None, dict[str, Any]]:
    """灾难止损价(纯函数 · 规则 `stop.two_kinds` / `stop.floor_atr`)= 成交价 ×(1 − 下限宽度)· 下限宽度 = k × ATR20%
    (k = `volatility.stop_floor_k()` · 止损下限系数的单一取口).

    🔴 **永远在结构止损下方至少留一段**(`structure_stop` 给了 ⇒ 宽度 = max(k × ATR, 结构止损宽度 + 余量)·
    余量 = `volatility.DISASTER_BELOW_STRUCTURE_ATR` × ATR20 · 单一取口 `volatility.disaster_width_pct` · 留痕 `binding`):
    灾难止损盘中一碰即走,结构止损认「15 分钟不收回 / 收盘」—— 落在结构止损上方会先响并全清(包 C 回执 §5.4 第 1 条),
    落在同一个价同样先响、结构口径永远轮不到(三天真数据重放第 4 条)。股数按这同一个宽度算(`sizing.risk_budget_only`),
    灾难止损就是风险预算用尽的那个价。
    ATR 读不到 ⇒ 下限走现行兜底宽度(`volatility.min_stop_distance_pct` · 偏宽)并留痕 `atr_missing`。入场价缺 / ≤0 ⇒ (None, 原因)。
    价按 0.01 四舍五入(交易所申报价最小变动)。
    """
    from src.analytics.volatility import disaster_width_pct, stop_floor_k

    kk = float(k if k is not None else stop_floor_k())
    if entry is None or float(entry) <= 0:
        return None, {"reason": "no_entry_price"}
    e = float(entry)
    s_pct = (
        (e - float(structure_stop)) / e * 100.0
        if structure_stop is not None and 0 < float(structure_stop) < e
        else None
    )
    w = disaster_width_pct(s_pct, atr20_pct, kk)
    width = float(w["width_pct"])
    px = round(e * (1.0 - width / 100.0), 2)
    if px <= 0:
        return None, {"reason": "non_positive", "width_pct": width}
    trace: dict[str, Any] = {
        "entry": e,
        "atr20_pct": atr20_pct,
        "k": kk,
        "width_pct": round(width, 4),
        "floor_pct": w["floor_pct"],
        "margin_pct": w["margin_pct"],
        "binding": w["binding"],
        "atr_missing": atr20_pct is None,
    }
    if s_pct is not None:
        trace["structure_stop"] = round(float(structure_stop), 2)  # type: ignore[arg-type]
        trace["below_structure_pct"] = round(width - s_pct, 4)
    return px, trace


def _atr20_for(conn: Any, code: str) -> float | None:
    """成交时取不到快核那份 ATR ⇒ 现算一次(与快核同一张日线表 · 同一个 `atr_pct`)· 读失败 None(不抛)."""
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(_ATR_SQL_ETF if is_etf_code(code) else _ATR_SQL, {"code": code})
            bars = [
                {"high": r[0], "low": r[1], "close": r[2]} if not isinstance(r, dict) else dict(r)
                for r in cur.fetchall()
            ]
        return atr_pct(bars)
    except Exception as e:  # noqa: BLE001 · ATR 读不到 ⇒ 灾难止损按兜底宽度(留痕)
        logger.warning(f"exit_structure · {code} ATR20 读失败 · {type(e).__name__}: {e!s:.100}")
        return None


def _resolve_exit_inputs(conn: Any, dec: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """出场结构三件套(兑现位 · 止损 · 兑现窗)**只取指令**(W5n 第 6 组 · W0-SPEC 行为表三「成交之后」· DECISIONS C4).

    「指令」= 这笔成交照着执行的那一行:
    - 本行就是指令(执行官 /用户的买入指令 · `decision_class` 不是 `execution`)⇒ **只读本行**,不沿父决策往回找
      —— 指令的父多半是夜里的裁决行,「不再回溯夜里裁决行的价」(原 PLAN 4.3 返工①「本行 → 父裁决行」那一跳对指令行删);
    - 本行是成交事实行(`decision_class='execution'` · PLAN 1.7 豁免兑现承诺 ⇒ 窗口恒缺)⇒ 本行有的先用,缺的取
      `parent_decision_id`(DEC-215 §1.4「照哪条执行」)**那一跳**,不再往上。
    取不到的照缺,不硬凑:兑现位缺 ⇒ 调用方不挂兑现腿(不再缺省「吃一板」);止损缺 ⇒ 调用方用机器缺省;窗缺 ⇒ 默认窗。

    🔴 永远不因为缺输入拒收成交(PLAN 4.3 返工①)· 每一次缺位都进 `notes`(红线 9:降级要说出来,不静默)。
    """
    notes: list[str] = []
    out: dict[str, Any] = {
        "realize_target": _num_or_none((dec.get("target_prices") or {}).get("realize_target"))
        if isinstance(dec.get("target_prices"), dict)
        else None,
        "stop": _num_or_none(dec.get("stop_loss_trigger")),
        "stop_basis": dec.get("stop_loss_basis"),
        "stop_basis_input": dec.get("stop_basis_input"),
        "window_td": dec.get("realize_window_td"),
        "deadline": dec.get("realize_deadline"),
        "basis": dec.get("realize_basis"),
        "track": dec.get("holding_horizon"),
        "thesis": dec.get("thesis_statement"),
        "stop_source": "self_reported" if _num_or_none(dec.get("stop_loss_trigger")) else None,
    }
    is_fact_row = str(dec.get("decision_class") or "") == "execution"
    need_parent = is_fact_row and not (out["realize_target"] and out["stop"] and out["window_td"])
    parent_id = str(dec.get("parent_decision_id") or "").strip()
    if need_parent and parent_id:
        parent = _decision_for_exit_structure(conn, parent_id)
        if parent is not None:
            taken: list[str] = []
            ptp = parent.get("target_prices")
            p_target = (
                _num_or_none((ptp or {}).get("realize_target")) if isinstance(ptp, dict) else None
            )
            if out["realize_target"] is None and p_target is not None:
                out["realize_target"] = p_target
                taken.append("兑现价")
            p_stop = _num_or_none(parent.get("stop_loss_trigger"))
            if out["stop"] is None and p_stop is not None:
                out["stop"], out["stop_source"] = p_stop, "parent_decision"
                out["stop_basis"] = parent.get("stop_loss_basis")
                out["stop_basis_input"] = parent.get("stop_basis_input")
                taken.append("止损")
            if out["window_td"] is None and parent.get("realize_window_td") is not None:
                out["window_td"] = parent.get("realize_window_td")
                out["deadline"] = out["deadline"] or parent.get("realize_deadline")
                out["basis"] = out["basis"] or parent.get("realize_basis")
                taken.append("兑现窗口")
            out["track"] = out["track"] or parent.get("holding_horizon")
            out["thesis"] = out["thesis"] or parent.get("thesis_statement")
            if taken:
                notes.append(
                    f"出场结构三件套沿血缘取自指令行 {parent_id[:8]}({' / '.join(taken)})· "
                    "成交事实行按 PLAN 1.7 不带兑现承诺(DEC-215 §1.4:照哪条执行 = parent_decision_id · 只取这一跳)"
                )
        else:
            notes.append(
                f"⚠️ `parent_decision_id`={parent_id[:8]} 查无此行 ⇒ 三件套只能用本行(血缘断了,不猜)"
            )
    elif need_parent:
        notes.append(
            "🔶 成交行未填 `parent_decision_id`(照哪条指令执行)⇒ 三件套无处可取 · "
            "出场结构走兜底档;eod_log 模板对这一格是必填(DEC-215 §1.4)"
        )
    return out, notes


_PLAN_PROTECTION_LEGS_SQL = """
SELECT trigger_id, leg, value, stop_price, confirm, action_on_fire, valid_window,
       mechanical_checks, tier, suggested_position_pct,
       -- 派工单 CFIX 第 7 条:这条腿在单上的分腿比例(`trade_plans.legs[].position_split_pct` · 换单带入要原样带)
       (SELECT NULLIF(x ->> 'position_split_pct', '')::numeric
          FROM trade_plans p, jsonb_array_elements(
              CASE WHEN jsonb_typeof(p.legs) = 'array' THEN p.legs ELSE '[]'::jsonb END) x
         WHERE p.plan_id = trigger_ledger.playbook_id AND x ->> 'trigger_id' = trigger_ledger.trigger_id::text
         LIMIT 1) AS leg_split_pct
FROM trigger_ledger
WHERE playbook_id = %(pid)s::uuid
  AND status = 'armed' AND arm_side = 'sell' AND trigger_type = 'below'
  AND value IS NOT NULL
  AND (expiry IS NULL OR expiry >= %(today)s::date)
ORDER BY value DESC
"""


def _carry_over_protection_legs(
    conn: Any, *, plan_id: str, legs: list[dict[str, Any]], today: date | None = None
) -> list[str]:
    """把旧单的活下行保护腿带进 `legs`(原地改)· 返回留痕串列表(空 = 没有可带的).

    🔴 PLAN 4.3 返工②(2026-09-03 · 总控裁定)· **换单不许丢保护**。

    去重与取舍:
    - 同 `leg` 名已在新单里 ⇒ **取更高的那个保护价**(只升不降;换单不是降标准的时机),
      并把被让位的那个数写进 confirm,让庭看得见「这次换单把线抬到了哪」。
    - 新单里没有的 `leg` 名 ⇒ 整条带进来(参数原样,包括 `mechanical_checks` 与仓位)。
    `today` = 判「未过期」的那一天(缺 ⇒ `today_cn()` · 见 `_PLAN_PROTECTION_LEGS_SQL` 的同一时钟注)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_PLAN_PROTECTION_LEGS_SQL, {"pid": plan_id, "today": today or today_cn()})
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return []
    by_leg = {str(lg.get("leg") or ""): lg for lg in legs}
    trace: list[str] = []
    for r in rows:
        name = str(r.get("leg") or "conditional_exit")
        old_v = _num_or_none(r.get("value"))
        if old_v is None:
            continue
        cur_leg = by_leg.get(name)
        if cur_leg is None:
            # 🔴 派工单 CFIX 第 7 条:带入的腿**保留原角色与比例** —— 原先一律写 `role='stop'`(没裁 ⇒ 机器全清)、分腿比例
            #    取 `suggested_position_pct`(那是终点权重 · 不是分腿比例)⇒ 庭写的「跌破 X 减半」换单后变成机器全清。
            #    出场结构原样(加 `carried_from`)· 机器核对的条款原样(没有才补那一条价格条款)· 分腿比例取旧单 legs[] 那一格
            _m = r.get("mechanical_checks")
            _omc: dict[str, Any] = _m if isinstance(_m, dict) else {}
            _e = _omc.get("exit_structure")
            _oes: dict[str, Any] = _e if isinstance(_e, dict) else {}
            _oall = _omc.get("all")
            legs.append(
                {
                    "leg": name,
                    "trigger_type": "below",
                    "trigger_price": old_v,
                    "action_on_fire": r.get("action_on_fire") or "sell",
                    "valid_window": r.get("valid_window") or _EXIT_REALIZE_WINDOW,
                    "stop_price": _num_or_none(r.get("stop_price")) or old_v,
                    # DEC-328 ①:原腿口径原样带(没声明就照旧没声明 ⇒ 卖腿兜底盘中)· 原先补成 close = 把盘中腿改成 14:48 才核
                    "stop_basis": _omc.get("stop_basis"),
                    "position_split_pct": _num_or_none(r.get("leg_split_pct")),
                    "confirm": (
                        f"[换单带入 · 原 #{r.get('trigger_id')}] {str(r.get('confirm') or '')[:200]}"
                    ),
                    "mechanical_checks": {
                        "all": (
                            list(_oall)
                            if isinstance(_oall, list) and _oall
                            else [{"metric": "price", "op": "<=", "value": old_v}]
                        ),
                        "stop_basis": _omc.get("stop_basis"),
                        **({"hold_min": _omc["hold_min"]} if "hold_min" in _omc else {}),
                        "exit_structure": {**_oes, "carried_from": r.get("trigger_id")},
                    },
                }
            )
            by_leg[name] = legs[-1]
            trace.append(f"{name}@{old_v}(整条带入 · 原 #{r.get('trigger_id')})")
            continue
        new_v = _num_or_none(cur_leg.get("trigger_price"))
        if new_v is None or old_v > new_v:
            cur_leg["trigger_price"] = old_v
            cur_leg["stop_price"] = old_v
            mc = cur_leg.get("mechanical_checks")
            if isinstance(mc, dict):
                mc["all"] = [{"metric": "price", "op": "<=", "value": old_v}]
                mc.setdefault("exit_structure", {})["carried_from"] = r.get("trigger_id")
            cur_leg["confirm"] = (
                f"[换单取更高保护位 · 原 #{r.get('trigger_id')} {old_v} > 本行 {new_v}] "
                f"{str(cur_leg.get('confirm') or '')[:180]}"
            )
            trace.append(f"{name}:{new_v} → **{old_v}**(取旧单更高的那条 · 只升不降)")
        else:
            trace.append(f"{name}:本行 {new_v} ≥ 旧单 {old_v} ⇒ 保留本行(已不低于旧保护)")
    return trace


DEFAULT_STOP_ATR_K = 1.5
DEFAULT_STOP_MIN_PCT = 0.08


def _default_stop(
    conn: Any, code: str, price: float | None, meta: dict[str, Any] | None = None
) -> tuple[float | None, float | None]:
    """默认止损(DEC-278 ⑥)· 返 (止损价, 距离)· 价取不到 ⇒ (None, None).

    `meta`(调用方给 dict)⇒ 回填 `atr_ok`:ATR 读到没有(读失败 / 读不到 ⇒ 固定 8% · 来源标签不许再写 `default_atr` ·
    2026-11-12 吞异常审查 D3)。
    """
    if price is None or price <= 0:
        return None, None
    atr: float | None = None
    try:
        from src.fetch.position_guard import _fetch_atr_pct

        atr = _fetch_atr_pct(conn, code)
    except Exception as e:  # noqa: BLE001 · ATR 读失败 ⇒ 退 8%(不阻断成交入账 · 但不许无痕)
        logger.warning(
            f"_default_stop · {code} ATR 读失败 ⇒ 默认止损退固定 {DEFAULT_STOP_MIN_PCT:.0%} · {type(e).__name__}: {e!s:.100}"
        )
        atr = None
    if meta is not None:
        meta["atr_ok"] = atr is not None
    dist = (
        DEFAULT_STOP_MIN_PCT
        if atr is None
        else min(
            max(DEFAULT_STOP_ATR_K * float(atr) / 100.0, DEFAULT_STOP_MIN_PCT),
            MIN_DISCIPLINE_STOP_PCT,
        )
    )
    return round(float(price) * (1.0 - dist), 4), dist


def _min_discipline_stop(price: float | None) -> float | None:
    """最小纪律版止损 = 价 × (1 − 15%)· 取不到价返 None(如实,不猜)."""
    if price is None or price <= 0:
        return None
    return round(float(price) * (1.0 - MIN_DISCIPLINE_STOP_PCT), 4)


def _live_sell_plans(conn: Any, *, account_id: str, code: str) -> list[dict[str, Any]]:
    """该票**当前活着**的全部卖出侧主线预案(新在前)· 没有 ⇒ 空表.

    🔴 #947(2026-10-16):卖出侧 = `PLAN_SELL_SIDES`(sell ∪ reduce ∪ …)单一真相,不是只认 `side='sell'` ——
    原口径看不见用户自主减仓单(`user_adhoc` · side=reduce · 带 strength_exit #2890)⇒ 他自主加仓 XXXXXX
    N 股时钩子以为「没有出场单」去新建兑现腿,与那条活腿撞名(矩阵 G6)⇒ 整笔成交被拒、持仓表少 N 股。
    🔴 #947 回归(同日):卖出侧全集里**同时活着几张**是常态(出场单 side=sell + 持仓法庭减仓单 side=reduce)——
    首版只取一张(`ORDER BY trade_date DESC LIMIT 1`,同日并列无次序)⇒ 随机挑中庭的减仓单、把它盖终态,再建的
    sell 单撞上仍活着的出场单唯一键 ⇒ 整笔加仓被拒(全量测试里红、单跑绿)。⇒ 全取,由调用方按语义挑。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT plan_id::text AS plan_id, trade_date, status, legs, applied_rules, origin, side
            FROM trade_plans
            WHERE account_id = %(a)s AND code = %(c)s AND side = ANY(%(sides)s)
              AND pipeline = 'main' AND status = ANY(%(live)s)
            ORDER BY trade_date DESC, created_at DESC, plan_id
            """,
            {
                "a": account_id,
                "c": code,
                "sides": list(_SELL_SIDE_FOR_SPLIT),
                "live": list(tp.LIVE_STATUS),
            },
        )
        return [dict(r) for r in cur.fetchall()]


def _has_realize_leg(plan_row: dict[str, Any]) -> bool:
    """这张卖出侧单里有没有兑现腿(`strength_exit`)或它的 pending 占位."""
    legs = plan_row.get("legs") or []
    if any(str(lg.get("leg") or "") == "strength_exit" for lg in legs if isinstance(lg, dict)):
        return True
    rules = plan_row.get("applied_rules") or []
    return any(EXIT_STRUCTURE_TAG in str(r) for r in rules if r is not None)


def _remnant_guard_stop(
    conn: Any, *, code: str, cost: float | None, window_td: int | None
) -> float | None:
    """**上行卖腿的 `stop_price` = 兑现后残仓的保护位**(DEC-213 §1.1 · 先定义再用).

    定义(与 4.8 残仓 trailing 同一把尺子,不另造):
        保护位 = max(成本, 兑现腿触发价所在周期的收盘 − k×ATR20)
    这里落库时还没有「本周期高点」可用(仓刚建),故取**成本**作为初值 ——
    `position_guard` 上线后每日按本周期高点只升不降地抬它(4.8),这一格只是**起点**。

    🔑 为什么不给它一个「比成本低」的数:兑现腿的语义是「已经赚到目标了,落袋一半」,
    那一刻残仓的保护位若还在成本以下,等于允许「赚过一倍再亏回本金」——
    DEC-213 §1.3 明写「保护位 ≥ 成本」。取不到成本 ⇒ 返 None(如实,不猜)。
    """
    del conn, window_td  # 起点只用成本;ATR 缩放由 position_guard 每日抬(4.8)
    if cost is None or cost <= 0:
        logger.warning(f"exit_structure · {code} 无成本价 ⇒ 上行卖腿 stop_price 留空(如实不猜)")
        return None
    return round(float(cost), 4)


def _retail_takeover_reading(conn: Any, code: str, d: Any) -> float | None:
    """DEC-262 C7 · 本票 ≤ 成交日最近一行的弱手接盘度 60 日结构分位 · 读不到 None(不施 · 不猜)."""
    try:
        from src.db.game_state import stock_state_map_leq

        row = stock_state_map_leq(d, [code]).get(code)
        v = (row or {}).get("retail_absorb_pctile_60d")
        return float(v) if v is not None else None
    except Exception as e:  # noqa: BLE001 · 读失败只少一条腿
        logger.warning(
            f"exit_structure · {code} 弱手接盘度分位读取失败(C7 不施)· {type(e).__name__}: {e!s:.100}"
        )
        return None


#: 一仓一条生效止损腿 · 只收紧这几条腿名(19:05 隔夜低开腿 `overnight_stop` 只活次日竞价,不算生效止损 · W0 行为表三)
_LIVE_STOP_LEG_NAMES = ("conditional_exit", "intraday_stop")


# rule:desk.stop_one_effective
def _tighten_live_stop_leg(
    conn: Any, *, plan_id: str, new_stop: float, decision_id: str, today: date
) -> dict[str, Any]:
    """一仓一条生效止损腿(W0-SPEC 行为表三「加仓」· W5n 第 6 组):已有出场单 ∧ 指令带了止损 ⇒ 比现生效止损更紧(更高)
    就改旧腿的价,不新建、不并存;不比它紧 ⇒ 不动(止损只收紧);出场单名下没有活止损腿 ⇒ 不动、说破(不另建 · 交今晚 S1).

    现生效止损 = 这张单名下活的下行卖出止损腿(`_PLAN_PROTECTION_LEGS_SQL` 同一判据 · 腿名限 `_LIVE_STOP_LEG_NAMES`)里最高的那条。
    改价走 `trigger_ledger.update_armed_field`(同步机器核对价 · 审计进 confirm),同条腿的 `stop_price` 原等于旧价的一并改。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_PLAN_PROTECTION_LEGS_SQL, {"pid": plan_id, "today": today})
        rows = [dict(r) for r in cur.fetchall() if str(r.get("leg") or "") in _LIVE_STOP_LEG_NAMES]
    if not rows:
        return {
            "action": "no_live_stop_leg",
            "note": (
                f"⚠️ 出场单 {plan_id[:8]} 名下没有活的止损腿 ⇒ 指令止损 {new_stop} 没处可改"
                "(不另建第二张单 · 今晚持仓法庭 S1 补这条腿)"
            ),
        }
    top = rows[0]
    tid, old = int(top["trigger_id"]), float(top["value"])
    if new_stop <= old:
        return {
            "action": "kept",
            "trigger_id": tid,
            "stop": old,
            "note": f"指令止损 {new_stop} 不比现生效止损 #{tid} {old} 紧 ⇒ 不动(止损只收紧 · 一仓一条生效止损腿)",
        }
    tl_db.update_armed_field(
        conn,
        trigger_id=tid,
        reason=(
            f"加仓成交 · 指令 {decision_id[:8]} 的止损 {new_stop} 比现生效止损 {old} 更紧 ⇒ 改这条腿的价"
            "(一仓一条生效止损腿 · W0 行为表三 · 不新建不并存)"
        ),
        new_value=new_stop,
    )
    import json as _json

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE trigger_ledger SET stop_price = CASE WHEN stop_price IS NULL OR stop_price = %(old)s "
            "THEN %(new)s ELSE stop_price END, mechanical_checks = jsonb_set(COALESCE(mechanical_checks, "
            "'{}'::jsonb), '{tightened_by_fill}', %(tr)s::jsonb, true) WHERE trigger_id = %(tid)s",
            {
                "old": old,
                "new": new_stop,
                "tid": tid,
                "tr": _json.dumps(
                    {"from": old, "to": new_stop, "decision_id": decision_id}, ensure_ascii=False
                ),
            },
        )
    return {
        "action": "tightened",
        "trigger_id": tid,
        "from": old,
        "to": new_stop,
        "note": f"🛡️ **止损收紧**:指令止损 {new_stop} 比现生效止损 #{tid} {old} 紧 ⇒ 改这条腿的价(不新建 · 不并存两条)",
    }


#: 这只票此刻活着的可执行止损腿(按票 · 不限挂在哪张单下 · 派工单 CFIX 第 6 条)
_SQL_LIVE_EXEC_STOP_LEGS = """
SELECT trigger_id, leg, value FROM trigger_ledger
WHERE code = %(c)s AND status = 'armed' AND tier = 'executable' AND trigger_type = 'below' AND arm_side = 'sell'
  AND leg = ANY(%(legs)s) AND (expiry IS NULL OR expiry >= %(today)s::date)
ORDER BY value DESC
"""


# rule:desk.stop_one_effective
# rule:stop.two_kinds
def _add_fill_stops(
    conn: Any,
    *,
    plan_id: str,
    code: str,
    decision_id: str,
    stop: float | None,
    basis_in: str,
    leg_basis: str,
    disaster_px: float | None,
    disaster_trace: dict[str, Any],
    today: date,
) -> dict[str, Any]:
    """加仓成交的两条止损(派工单 CFIX 第 6 条 · 同事务 · 只收紧)→ {notes, armed, raised}.

    - 灾难止损:单调上调到 max(现价, `disaster_px`)—— `disaster_px` = 加仓价 −(灾难止损宽度 · `disaster_stop_price` 按这张
      加仓指令写的结构止损算 · 与股数同用一个宽度);比现价低 ⇒ 不动。改价走 `update_armed_field`(机器核对价同步)+ `stop_price` +
      留痕 `mechanical_checks.raised_by_fill`(冲正那笔加仓时据它说「不回退」)。
    - 这只票名下已没有活的结构止损 / 灾难止损腿 ⇒ 同一事务按这张加仓指令补挂(`holding_stops.arm_stop_leg` · 08:50 同一条写法 ·
      当场生效:旧份额今天可卖)。结构止损写不出(指令与缺省都没有价)⇒ 只说破。
    """
    from src.db.holding_stops import arm_stop_leg

    del (
        plan_id
    )  # 腿按票查(08:50 补的腿可能挂在别的单 / 无主);补挂时 `arm_stop_leg` 自己找活着的卖出单
    out: dict[str, Any] = {"notes": [], "armed": [], "raised": None}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_LIVE_EXEC_STOP_LEGS,
            {"c": code, "legs": [*_LIVE_STOP_LEG_NAMES, tl_db.DISASTER_STOP_LEG], "today": today},
        )
        rows = [dict(r) for r in cur.fetchall()]
    structure = next((r for r in rows if str(r.get("leg") or "") in _LIVE_STOP_LEG_NAMES), None)
    disaster = next((r for r in rows if r.get("leg") == tl_db.DISASTER_STOP_LEG), None)
    if structure is None and stop is not None:
        tid = arm_stop_leg(
            conn,
            code=code,
            leg=tl_db.STRUCTURE_STOP_LEG,
            price=float(stop),
            leg_basis=leg_basis,
            confirm=(
                f"加仓成交补挂结构止损 {stop}({tl_db.stop_clause_text(stop, basis_in)} · 指令 {decision_id[:8]} · "
                "名下没有活止损腿 · 派工单 CFIX 第 6 条)"
            ),
            exit_structure={
                "role": "stop",
                "stop_kind": "structure",
                "stop_basis_input": basis_in,
                "armed_by_fill": decision_id,
            },
            source_decision_id=decision_id,
            today=today,
        )
        out["armed"].append({"leg": "structure", "trigger_id": tid, "price": float(stop)})
        out["notes"].append(
            f"🛡️ **加仓补挂结构止损** #{tid} {stop}(名下没有活止损腿 · 用这张加仓指令写的止损 · 当场生效)"
        )
    elif structure is None:
        out["notes"].append(
            "⚠️ 名下没有活的结构止损腿,这张加仓指令也算不出止损价 ⇒ 没补上(今晚持仓法庭 S1 补)"
        )
    if disaster_px is None:
        out["notes"].append(
            f"⚠️ 加仓价算不出灾难止损({disaster_trace.get('reason') or '入场价读不到'})⇒ 灾难腿没动"
        )
        return out
    if disaster is None:
        tid = arm_stop_leg(
            conn,
            code=code,
            leg=tl_db.DISASTER_STOP_LEG,
            price=float(disaster_px),
            leg_basis="intraday",
            confirm=(
                f"加仓成交补挂灾难止损 {disaster_px}(盘中一碰 · 加仓价 {disaster_trace.get('entry')} ×(1 − "
                f"{disaster_trace.get('width_pct')}%)· 指令 {decision_id[:8]} · 派工单 CFIX 第 6 条)"
            ),
            exit_structure={
                "role": tl_db.DISASTER_ROLE,
                "armed_by_fill": decision_id,
                **disaster_trace,
            },
            source_decision_id=decision_id,
            today=today,
        )
        out["armed"].append({"leg": "disaster", "trigger_id": tid, "price": float(disaster_px)})
        out["notes"].append(
            f"🧯 **加仓补挂灾难止损** #{tid} {disaster_px}(名下没有活灾难止损腿 · 当场生效)"
        )
        return out
    tid, old = int(disaster["trigger_id"]), float(disaster["value"])
    if float(disaster_px) <= old + 1e-9:
        out["notes"].append(
            f"灾难止损 #{tid} {old} 不低于加仓价算出的 {disaster_px} ⇒ 不动(只收紧)"
        )
        return out
    tl_db.update_armed_field(
        conn,
        trigger_id=tid,
        reason=(
            f"加仓成交 · 指令 {decision_id[:8]} · 加仓价算出的灾难止损 {disaster_px} 比现在的 {old} 高 ⇒ 上调"
            "(加仓那部分股数按新入场价的宽度算 · 只收紧 · 派工单 CFIX 第 6 条)"
        ),
        new_value=float(disaster_px),
    )
    import json as _json

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE trigger_ledger SET stop_price = %(new)s, mechanical_checks = jsonb_set(COALESCE(mechanical_checks, "
            "'{}'::jsonb), '{raised_by_fill}', %(tr)s::jsonb, true) WHERE trigger_id = %(tid)s",
            {
                "new": float(disaster_px),
                "tid": tid,
                "tr": _json.dumps(
                    {"from": old, "to": float(disaster_px), "decision_id": decision_id},
                    ensure_ascii=False,
                ),
            },
        )
    out["raised"] = {"trigger_id": tid, "from": old, "to": float(disaster_px)}
    out["notes"].append(
        f"🧯 **灾难止损上调**:#{tid} {old} → {disaster_px}(加仓价 {disaster_trace.get('entry')} − "
        f"{disaster_trace.get('width_pct')}% · 只收紧)"
    )
    return out


# rule:realize.window_default_prior
# rule:stop.floor_atr
# rule:desk.stop_one_effective
# rule:holding.realize_checkpoint
# rule:stop.two_kinds
def build_exit_structure_on_fill(
    conn: Any,
    *,
    decision_id: str,
    code: str,
    account_id: str = "main",
    fill_price: float | None = None,
) -> dict[str, Any]:
    """买入成交 ⇒ **同事务**落卖出侧预案:兑现腿 + 止损腿(DEC-213 §1.1 · 时间腿 DEC-314 A-7 已撤)· 返回回执 dict.

    调用方 = `record_decision.insert_decision`(execution 通道)与 `record_execution` 两条写路
    —— **两条都挂**,只挂一条正是批2 A-2 治过的病(钩子挂在没人走的那条写路上)。

    🔴 **抛异常 = 整事务回滚 = 成交不落库**;所以能抛的只剩**建腿真的失败**那一类
    (SQL 炸 / 载体建不出来)。**缺输入一律不抛**(PLAN 4.3 返工① · 2026-09-03 总控裁定):
    `decision_class='execution'` 的成交行按 PLAN 1.7 被豁免兑现承诺,用户自主买入更常常
    连目标与止损都没有 —— 照「三件全缺就拒」写,等于把 M5「自主买入记不进账」原样带回来。
    取数只取指令(见 `_resolve_exit_inputs` · W5n 第 6 组):本行是指令 ⇒ 只读本行;本行是成交事实行 ⇒ 缺的取父那一跳。
    止损 = 指令里那一条(窄于 k×ATR20 只提示 · 不改写 · C4);兑现位只取指令(没写不挂 · 不缺省「吃一板」)。

    三条早退(都不是失败,都返回原因):
    - 决策读不到 / 不是买入类 ⇒ `skipped`(本钩子只管买入成交)
    - 该票已有活着的卖出侧单**且带兑现腿** ⇒ `already_present`(同标同向唯一 · 幂等);指令带了比现生效止损
      更紧的止损 ⇒ **改旧腿的价**,不新建、不并存(一仓一条生效止损腿 · W0 行为表三「加仓」· `_tighten_live_stop_leg`)
    - 该票已有活着的卖出侧单**但没有兑现腿** ⇒ 先把它的**活保护腿带进新单**,再同事务盖终态章
      (载体唯一 · 不并存 · 但**不许在换单过程中丢保护** · 返工②)
    """
    dec = _decision_for_exit_structure(conn, decision_id)
    if dec is None:
        # 成交挂在一笔查不到的决策上 = 建腿的输入面整个不存在 ⇒ 这是**建不出来**,不是缺参数。
        raise ValueError(
            f"出场结构钩子读不到决策 {decision_id}(DEC-213 §1.1)· "
            "成交必须挂在一笔真实决策上,读不到就不许落成交"
        )
    if str(dec.get("action_type") or "") not in ("buy", "conditional_buy"):
        # ⚠️ `add / add_50 / add_100` 不需要单列:`_map_action_to_pg` 把它们全折成 PG `buy`
        #    (本函数收的是 `action_type` 这一列的值,不是 LLM 侧的 action 名)。
        return {"exit_structure": "skipped", "reason": "非买入侧成交"}

    resolved, notes = _resolve_exit_inputs(conn, dec)
    window_td = resolved["window_td"]
    window_td = int(window_td) if window_td is not None else None
    if (
        window_td is None
        and (_cost_price_now(conn, account_id=account_id, code=code) or fill_price) is not None
    ):
        # DEC-278 ⑥:无兑现窗(自主建仓)⇒ 默认 10 个交易日 · 到期只进庭必办(DEC-314 A-7)
        #   连一个价都没有 ⇒ 维持 `deferred`(无出场载体 · 交当晚 S1)
        from src.analytics.realization import BET_WINDOW_MAX_TD

        window_td = int(BET_WINDOW_MAX_TD)
        notes.append(
            f"🔶 **兑现窗走默认 {window_td} 个交易日**(DEC-278 ⑥ · 自主建仓):到期只进庭必办,不自动卖"
        )
    deadline = resolved["deadline"]
    trade_date = today_cn()
    # 寿命 = `realize_deadline`(**不走** 5td 入场窗 —— 那是买入侧的时钟,DEC-338 已随买入预案退役;
    # `record_trade_plan_impl` 现在对 side in ("buy","add") 整单拒收 · 2026-11-24 现查)
    if deadline is None:
        deadline = _add_trading_days(trade_date, window_td or EXECUTABLE_EXPIRY_TRADING_DAYS, conn)
    if deadline < trade_date:
        # 到期日已过还在成交 ⇒ 出场结构至少活到今天(否则落库即死单)
        deadline = trade_date

    realize_target = resolved["realize_target"]
    stop = resolved["stop"]
    # 🔴 派工单 C 组 C1 / C2(DEC-341 · 规则 `stop.two_kinds` · `desk.stop_one_effective`):成交挂的卖出腿生效日 = **次一交易日**
    #    (当天买入的仓当天没有可执行的卖出腿 · #1355);结构止损按指令口径 · 灾难止损按快核那份 ATR 机器算
    eff_day = _add_trading_days(trade_date, 1, conn)
    _extras = _directive_extras(conn, str(decision_id))
    if not _extras and str(dec.get("decision_class") or "") == "execution":
        _extras = _directive_extras(conn, str(dec.get("parent_decision_id") or "") or None)
    _basis_in, _basis_src = structure_stop_basis(
        _extras.get("stop_basis"),
        resolved.get("stop_basis_input"),
        legacy=resolved.get("stop_basis"),
    )
    _leg_basis = tl_db.STOP_BASIS_TO_LEG[_basis_in]
    # 🔴 派工单 C 组 C5.3(规则 `holding.next_day_three_branches`):指令的次日预期表三支 = 这只仓「次日预期表」的第一版
    #    (`holding_next_day_expect` · for_date = 次一交易日 · 当晚庭写了剧本就以剧本为准)· 同事务 · 读不到三支 ⇒ 不存(不硬凑)
    from src.db.expect_settlement import store_fill_expect

    _expect_v1 = store_fill_expect(
        conn,
        code=code,
        for_date=eff_day,
        decision_id=str(decision_id),
        next_day_plan=_extras.get("next_day_plan"),
        account_id=account_id,
    )
    if _expect_v1 and _expect_v1.get("error"):
        # 派工单 CFIX 第 11 条:存预期表在保存点里失败 ⇒ 记账照常 · 回执说破(P0 已推)
        notes.append(
            f"🚨 次日预期表第一版没落下({eff_day.isoformat()} · {_expect_v1['error']})· 成交照常记账 · 已推 P0 · "
            "当晚庭在持仓剧本里写 expect 三支"
        )
    elif _expect_v1:
        notes.append(
            f"📋 次日预期表第一版已存({eff_day.isoformat()} · {'/'.join(_expect_v1['branches'])}"
            + (f" · {'、'.join(_expect_v1['notes'])}" if _expect_v1["notes"] else "")
            + ")· 当晚庭写剧本以剧本为准"
        )
    track = resolved["track"] or "swing"
    # 复核点兜底后的**终点权重** = 现权重 ×(1 − 1/3)(卖出侧 `_split_pct` 原样落库 = 终点权重语义 · 派工单 C 组 C3)
    pos_now = _position_size_now(conn, account_id=account_id, code=code)
    _review_frac = float(tl_db.REVIEW_POINT_DEFAULT_SELL_FRAC)
    target_pct = round(float(pos_now) * (1.0 - _review_frac), 5) if pos_now else None
    cost = _cost_price_now(conn, account_id=account_id, code=code) or fill_price
    # 🔴 返工①:本行与父裁决行都没有止损 ⇒ 退**最小纪律版**(WAC 或成交价 × (1−15%))。
    #   只要有一个价,这笔仓就至少有一条保护腿;它是**占位不是判断**,当晚 S1 换成真止损。
    if stop is None:
        # DEC-278 ⑥(取代原「最小纪律版 −15%」):1.5×ATR20 · 不窄于 8% · 不宽于 15%
        _dmeta: dict[str, Any] = {}
        stop, _dist = _default_stop(conn, code, cost, _dmeta)
        if stop is not None:
            _atr_ok = bool(_dmeta.get("atr_ok", True))
            # 2026-11-12(吞异常审查 D3):ATR 没读到的固定 8% 兜底不标成「ATR 默认」
            resolved["stop_source"] = "default_atr" if _atr_ok else "default_8pct_atr_missing"
            # DEC-328 ①:默认止损是机器补的、不是谁明写的收盘 ⇒ 口径留空(卖腿兜底盘中 · 原先写死 close)
            notes.append(
                f"🔶 **止损腿走默认**(DEC-278 ⑥):本行与父裁决行都没有 `stop_loss_trigger` ⇒ "
                f"{cost} × (1−{(_dist or 0):.1%}) = {stop}"
                + (
                    "(1.5×ATR20 · 不窄于 8% · 不宽于 15%)"
                    if _atr_ok
                    else "(⚠️ ATR20 没读到 ⇒ 固定 8% 兜底 · 不是按波动算的)"
                )
                + " · 今晚持仓法庭 S1 可按真实结构位改"
            )
    _entry_for_floor = fill_price or cost
    if stop is not None and _entry_for_floor and 0 < float(stop) < float(_entry_for_floor):
        try:
            # savepoint:读失败不毒化成交主事务(否则后面的语句连带失败、报错指向别处 · 吞异常审查 D2)
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(_ATR_SQL_ETF if is_etf_code(code) else _ATR_SQL, {"code": code})
                _bars = [
                    {"high": r[0], "low": r[1], "close": r[2]}
                    if not isinstance(r, dict)
                    else dict(r)
                    for r in cur.fetchall()
                ]
            _floor_px, _ftr = apply_stop_floor(
                entry_price=float(_entry_for_floor), stop_price=float(stop), atr20=atr_pct(_bars)
            )
        except Exception as e:  # noqa: BLE001 · 读 ATR 失败 ⇒ 不阻塞成交入账(提示只丢这一次 · 如实记)
            _floor_px, _ftr = None, {"reason": f"atr_read_failed:{type(e).__name__}"}
            logger.warning(
                f"exit_structure · {code} ATR 读失败 ⇒ A 类止损下限没核成(止损照指令 {stop})· {type(e).__name__}: {e!s:.100}"
            )
            notes.append(
                f"⚠️ **A 类止损下限没核成**(ATR 读失败 {type(e).__name__})⇒ 止损照指令 {stop}(本来也不改写 · C4)· "
                "宽窄没核过,今晚持仓法庭 S1 复核"
            )
            # 留痕另起一格(不写 `stop_floor` · 见上)
            resolved["stop_floor_unchecked"] = {
                **_ftr,
                "court_stop": stop,
                "entry": float(_entry_for_floor),
            }
        if _ftr.get("reason") == "widened_to_floor" and _floor_px is not None:
            if str(resolved.get("stop_source") or "").startswith("default_"):
                # 🔴 W5n 回修 R3:机器缺省止损(指令没带 · 机器自己补的)没有「照指令」可言 ⇒ 照旧放宽到下限价,
                #    留痕写 `stop_floor`(下限已施 · `desk_act.position_floor` 照读)—— C4 只管指令自带的止损
                notes.append(
                    f"🔴 **机器缺省止损放宽到 A 类下限**(DEC-291):缺省 {stop}({_ftr.get('original_distance_atr')} ATR · "
                    f"来源 {resolved.get('stop_source')})窄于 {_ftr.get('k')} ATR ⇒ {_floor_px}(入场 {_entry_for_floor})"
                )
                resolved["stop_floor"] = {
                    **_ftr,
                    "court_stop": stop,
                    "new_stop": _floor_px,
                    "entry": float(_entry_for_floor),
                }
                stop = _floor_px
            else:
                notes.append(
                    f"🔶 **指令止损窄于 {_ftr.get('k')} × ATR**({stop} = {_ftr.get('original_distance_atr')} ATR · "
                    f"来源 {resolved.get('stop_source')} · 下限价 {_floor_px} · 入场 {_entry_for_floor})⇒ "
                    "生效止损照指令、不改写(C4)· 股数已按下限宽度算"
                )
                resolved["stop_floor_hint"] = {
                    **_ftr,
                    "desk_stop": stop,
                    "floor_stop": _floor_px,
                    "entry": float(_entry_for_floor),
                }
    # 🪦 兑现价缺省「吃一板」(DEC-278 ⑥ · 成本 ×(1 + 板幅))W5n 第 6 组删:兑现复核位只按指令里写的 `realize_target`,
    #    没写不挂(W0-SPEC 行为表三「成交之后」②)⇒ 走下面 `pending_target` 那一格。

    legs: list[dict[str, Any]] = []

    # ── 腿 A' · DEC-262 C7 · 弱手接盘度 ≥p90 ⇒ 尾盘分批兑现(收盘口径 · 不等目标价)──
    _takeover = _retail_takeover_reading(conn, code, trade_date)
    if _takeover is not None and _takeover >= RETAIL_ABSORB_TAKEOVER_PCTILE:
        legs.append(
            {
                "leg": "tail_exit",
                "action_on_fire": "sell",
                "valid_window": _EXIT_TIME_WINDOW,
                "stop_price": stop,
                "stop_basis": "close",
                "position_split_pct": round(RETAIL_TAKEOVER_TAIL_SPLIT * 100, 2),
                "confirm": (
                    f"弱手接盘度 60 日结构分位 {_takeover:.2f} ≥ {RETAIL_ABSORB_TAKEOVER_PCTILE:.2f}(DEC-262 C7 · 接盘的是散户)⇒ "
                    f"次日 14:48 尾盘先卖 {RETAIL_TAKEOVER_TAIL_SPLIT:.0%}(收盘口径分批 · 不等兑现价);到价兑现腿照挂"
                ),
                "mechanical_checks": {
                    # 次一交易日 14:48 尾盘扳机核(`days_since_arm ≥ 1`)
                    "all": [{"metric": "days_since_arm", "op": ">=", "value": 1.0}],
                    "exit_structure": {
                        "role": "retail_takeover_tail",
                        "retail_absorb_pctile_60d": _takeover,
                        "threshold": RETAIL_ABSORB_TAKEOVER_PCTILE,
                        "split_pct": RETAIL_TAKEOVER_TAIL_SPLIT,
                    },
                },
            }
        )
        notes.append(
            f"🔶 **C7 尾盘分批**(DEC-262):弱手接盘度分位 {_takeover:.2f} ≥ p90 ⇒ 多挂一条 14:48 卖 {RETAIL_TAKEOVER_TAIL_SPLIT:.0%} 的尾盘腿"
        )

    # ── 腿 A · 兑现腿(executable · 上行卖出 50%)──
    # 🔴 2026-10-07 检查优化官 G1(用户拍板):兑现价 ≤ 成交成本 ⇒ 不挂(否则买入次日首扫就卖一半 · 方向图
    #    「目标 < 甜点」的 below_price 票被抄进决策目标时会撞上)· 如实交持仓法庭补建,与 pending_target 同处置
    realize_below_cost = realize_target is not None and cost is not None and realize_target <= cost
    if realize_below_cost:
        notes.append(
            f"🔴 **兑现价 {realize_target} ≤ 成交成本 {cost}**(检查优化官 G1)⇒ **兑现腿不挂**"
            "(挂了买入次日首扫就卖 50%);止损腿照落,兑现锚交今晚持仓法庭 S1 重建"
        )
    elif realize_target is not None:
        legs.append(
            {
                "leg": "strength_exit",
                "trigger_type": "above",
                "trigger_price": round(realize_target * (1.0 - EXIT_REALIZE_EPSILON), 4),
                "action_on_fire": "sell",
                "valid_window": _EXIT_REALIZE_WINDOW,
                "stop_price": _remnant_guard_stop(conn, code=code, cost=cost, window_td=window_td),
                "stop_basis": "close",
                # 🔴 派工单 C 组 C3(规则 `holding.realize_checkpoint`):兑现位 = **复核点** —— 到位先交执行官(必答四句),
                #    他没裁机器兜底卖持仓的三分之一(`REVIEW_POINT_DEFAULT_SELL_FRAC` · 一手取整 · 不足一手不卖);不再写「卖 50%」
                "position_split_pct": round(_review_frac * 100, 2),
                "effective_from": eff_day.isoformat(),
                "confirm": (
                    f"复核点 {realize_target}(单键 `realize_target` · 回让 ε={EXIT_REALIZE_EPSILON:.1%})到位先交执行官"
                    "(必答四句:簇还在不在 · 角色变没变 · 上方空间与抛压 · 换成别的是不是明显更好)· "
                    f"没裁机器兜底卖持仓的三分之一 · 生效日 {eff_day.isoformat()}"
                ),
                "mechanical_checks": {
                    "all": [
                        {
                            "metric": "price",
                            "op": ">=",
                            "value": round(realize_target * (1.0 - EXIT_REALIZE_EPSILON), 4),
                        }
                    ],
                    "stop_basis": "close",
                    "exit_structure": {
                        "role": "realize",
                        "review_point": True,
                        "realize_target": realize_target,
                        "epsilon": EXIT_REALIZE_EPSILON,
                        "split_pct": round(_review_frac, 6),
                    },
                },
            }
        )
    elif realize_target is None:
        notes.append(
            "🔶 **兑现腿 `pending_target`**(DEC-213 §1.1):指令没写兑现位"
            "(`target_prices.realize_target` 缺)⇒ **不挂、不硬凑一个数**(不回溯夜里裁决行 · 不缺省「吃一板」· "
            "W0 行为表三);止损腿照落,兑现锚交今晚持仓法庭 S1 补建后重挂"
        )

    # ── 腿 B · 结构止损腿(executable · 派工单 C 组 C2 · 口径按指令的 `stop_basis` · 缺省跌破后 15 分钟没收回)──
    _dpx: float | None = None
    _dtr: dict[str, Any] = {}
    _atr_src: str | None = None
    if stop is not None:
        legs.append(
            {
                "leg": "conditional_exit",
                "trigger_type": "below",
                "trigger_price": stop,
                "action_on_fire": "sell",
                "valid_window": _EXIT_REALIZE_WINDOW,
                "stop_price": stop,
                # 派工单 C 组 C2:口径 hold_15m / close / intraday(= touch)· 取序见 `structure_stop_basis`(原 DEC-328 ① 留空 = 盘中)
                "stop_basis": _leg_basis,
                "effective_from": eff_day.isoformat(),
                "confirm": (
                    f"结构止损 {stop}({tl_db.stop_clause_text(stop, _basis_in)} · 来源 {resolved['stop_source']} · "
                    f"生效日 {eff_day.isoformat()})"
                    + (
                        " · **最小纪律版占位,今晚 S1 按结构位补建**"
                        if resolved["stop_source"] == "min_discipline"
                        else (
                            " · **默认止损(DEC-278 ⑥ · 自主建仓),今晚 S1 可按结构位改**"
                            if str(resolved["stop_source"]).startswith("default_")
                            else ""
                        )
                    )
                ),
                "mechanical_checks": {
                    "all": [{"metric": "price", "op": "<=", "value": stop}],
                    "stop_basis": _leg_basis,
                    **({"hold_min": tl_db.STRUCT_STOP_HOLD_MIN} if _basis_in == "hold_15m" else {}),
                    # 🔴 C4 / W5n 第 6 组:指令自带的止损不改写成下限价 ⇒ 只留提示留痕 `stop_floor_hint`(指令原价 / 下限价 / 入场价);
                    #    回修 R3:机器缺省止损照旧放宽 ⇒ 写 `stop_floor`(下限已施 · `desk_act.position_floor` 读它)
                    "exit_structure": {
                        "role": "stop",
                        "stop_kind": "structure",
                        "stop_basis_input": _basis_in,
                        "stop_basis_source": _basis_src,
                        "stop_source": resolved["stop_source"],
                        **(
                            {"stop_floor": resolved["stop_floor"]}
                            if resolved.get("stop_floor")
                            else {}
                        ),
                        **(
                            {"stop_floor_hint": resolved["stop_floor_hint"]}
                            if resolved.get("stop_floor_hint")
                            else {}
                        ),
                        # 2026-11-12(吞异常审查 D2):ATR 读失败 ⇒ 下限没核成(留痕 · 不是下限)
                        **(
                            {"stop_floor_unchecked": resolved["stop_floor_unchecked"]}
                            if resolved.get("stop_floor_unchecked")
                            else {}
                        ),
                    },
                },
            }
        )
        # ── 腿 B′ · 灾难止损腿(executable · 规则 `stop.two_kinds`:成交价 − k × ATR20 · 盘中一碰 · 没裁全清)──
        #    ATR 取快核那一份(指令账 `price_trace.sizing.atr20_pct`)· 没有 ⇒ 现算一次 · 仍没有 ⇒ 兜底宽度(留痕)
        _atr_q = _extras.get("atr20_pct")
        _atr_src = "quick_check"
        if _atr_q is None:
            _atr_q = _atr20_for(conn, code)
            _atr_src = "daily_quotes" if _atr_q is not None else "fallback_width"
        _dpx, _dtr = disaster_stop_price(fill_price or cost, _atr_q, structure_stop=stop)
        if _dpx is not None:
            legs.append(
                {
                    "leg": tl_db.DISASTER_STOP_LEG,
                    "trigger_type": "below",
                    "trigger_price": _dpx,
                    "action_on_fire": "sell",
                    "valid_window": _EXIT_REALIZE_WINDOW,
                    "stop_price": _dpx,
                    "stop_basis": "intraday",
                    "effective_from": eff_day.isoformat(),
                    "confirm": (
                        f"灾难止损 {_dpx} = 成交价 {_dtr.get('entry')} ×(1 − {_dtr.get('width_pct')}%)"
                        + (
                            f"(结构止损比 k × ATR20 的价 {_dtr.get('atr_price')} 更低 ⇒ 取结构止损的价)"
                            if _dtr.get("capped_by_structure")
                            else f"(k × ATR20 · ATR {_atr_q if _atr_q is not None else '读不到 ⇒ 兜底宽度'})"
                        )
                        + "· 盘中一碰即交执行官 · "
                        f"没裁机器全清 · 生效日 {eff_day.isoformat()}"
                    ),
                    "mechanical_checks": {
                        "all": [{"metric": "price", "op": "<=", "value": _dpx}],
                        "stop_basis": "intraday",
                        "exit_structure": {
                            "role": tl_db.DISASTER_ROLE,
                            "atr_source": _atr_src,
                            **_dtr,
                        },
                    },
                }
            )
            if _atr_src == "fallback_width":
                notes.append(
                    f"⚠️ **灾难止损按兜底宽度**:快核与日线都没取到 ATR20 ⇒ 宽度 {_dtr.get('width_pct')}%(偏宽 · 留痕)"
                )
        else:
            notes.append(f"⚠️ 灾难止损没挂:入场价读不到({_dtr.get('reason')})")
    else:
        notes.append(
            "🔶 **止损腿缺位**:本行 / 父裁决行都没有 `stop_loss_trigger`,且 WAC 与成交价"
            "都取不到 ⇒ 连最小纪律版都算不出、无价可挂 · "
            "残仓保护由 `position_guard` 每日接管(4.8),今晚 S1 仍应补建"
        )


    if not legs:
        # 🔴 PLAN 4.3 返工①(2026-09-03 · 总控裁定「成交钩子不许拒收成交」)。
        #   走到这里只有一种可能:兑现价 / 止损 / 窗口全缺,**而且连一个价都拿不到**
        #   (无 WAC 也无成交价)⇒ 连最小纪律版止损都算不出来。
        #   旧写法在这里 `raise` ⇒ 整事务回滚 ⇒ **成交不落库**,那是 M5「自主买入记不进账」
        #   的原样复发,而记账永不拒是更高一级的纪律(PLAN 1.7)。
        #   ⇒ 如实返回 `deferred` + CRITICAL,让它在日志与回执里都刺眼,**但不拦成交**。
        #   ⚠️ 这一格是本工单里唯一「成交落库而机械层无出场载体」的出口,
        #     它的兜底是当晚持仓法庭 S1(段1 必办)与 19:20 `kill_materialize`。
        logger.critical(
            f"exit_structure_deferred · {code} decision {decision_id[:8]} · "
            f"兑现价/止损/窗口三缺且无任何价(WAC 与成交价都取不到)⇒ **本笔成交没有出场载体** · "
            "成交照落(记账永不拒 · PLAN 1.7),今晚持仓法庭 S1 必须补建"
        )
        return {
            "exit_structure": "deferred",
            "plan_id": None,
            "legs_built": [],
            "advisory_notes": [
                f"🔴 **{code} 这笔成交没有出场载体**:兑现价 / 止损 / 兑现窗口三者全缺,"
                f"且 WAC 与成交价都取不到 ⇒ 连最小纪律版止损都算不出。"
                f"**成交已照常落库**(记账永不拒),但机械层此刻对这个仓一条腿都没有 —— "
                f"今晚持仓法庭 S1 必须补建(至少一条保护位)。",
                *notes,
            ],
        }

    # ── 同标同向唯一:先看有没有活着的卖出侧单(可能几张并存 · 按语义挑,不按排序碰运气)──
    live_sells = _live_sell_plans(conn, account_id=account_id, code=code)
    superseded_plan_id: str | None = None
    with_realize = next((p for p in live_sells if _has_realize_leg(p)), None)
    if with_realize is not None:
        # 🔴 W0-SPEC 行为表三「一仓已有生效止损而新指令带了另一个止损价(加仓)」· W5n 第 6 组:
        #    指令带了止损(不是机器缺省)⇒ 更紧就改旧腿的价 —— 不新建、不并存(原先不新建而卡上印新价 = 一仓两个止损价)
        _tight = (
            _tighten_live_stop_leg(
                conn,
                plan_id=str(with_realize["plan_id"]),
                new_stop=float(stop),
                decision_id=str(decision_id),
                today=trade_date,
            )
            if stop is not None
            and resolved.get("stop_source") in ("self_reported", "parent_decision")
            else None
        )
        # 🔴 派工单 CFIX 第 6 条:加仓那部分的股数是按**新入场价**的灾难止损宽度算的 ⇒ 灾难腿单调上调到
        #    max(旧价, 加仓价 − 灾难止损宽度)(宽度 = `volatility.disaster_width_pct` · 结构止损用这张加仓指令写的那个 ·
        #    就是上面腿 B′ 算出的 `_dpx`);名下已没有活止损腿 ⇒ 同一事务补挂两条(修前只留一句「今晚 S1 补」⇒ 当天没有止损)
        _add_stops = _add_fill_stops(
            conn,
            plan_id=str(with_realize["plan_id"]),
            code=code,
            decision_id=str(decision_id),
            stop=stop,
            basis_in=_basis_in,
            leg_basis=_leg_basis,
            disaster_px=_dpx,
            disaster_trace={**_dtr, "atr_source": _atr_src},
            today=trade_date,
        )
        if (
            _tight is not None
            and _tight.get("action") == "no_live_stop_leg"
            and _add_stops["armed"]
        ):
            _tight = {
                **_tight,
                "note": "出场单名下没有活的结构止损腿 ⇒ 本次加仓同事务补挂(见下一句)",
            }
        # 🔴 W5n 回修 R4:加仓不重建出场单(行为不改),但本次指令写了兑现位而没挂 ⇒ 回执说破,交今晚持仓法庭
        _realize_note: list[str] = []
        if resolved.get("realize_target") is not None:
            with conn.cursor(row_factory=dict_row) as _rc:
                _rc.execute(
                    "SELECT value FROM trigger_ledger WHERE playbook_id = %s::uuid AND leg = 'strength_exit' "
                    f"AND {LIVE_OR_PENDING_SQL} ORDER BY value LIMIT 1",
                    (str(with_realize["plan_id"]),),
                )
                _rl = _rc.fetchone()
            _now = f"现兑现腿 {float(_rl['value'])}" if _rl else "没有兑现腿"
            _realize_note.append(
                f"🔶 本次指令的兑现位 {resolved['realize_target']} 没有挂(出场单已在 · {_now})⇒ 今晚持仓法庭定"
            )
        return {
            "exit_structure": "already_present",
            "plan_id": with_realize["plan_id"],
            "stop_leg": _tight,
            "add_fill_stops": _add_stops,
            "advisory_notes": [
                f"出场结构已在(plan {with_realize['plan_id'][:8]} · {with_realize.get('side')} · status "
                f"{with_realize['status']})⇒ 本次成交不重复建单(同标同向唯一 · DEC-171)",
                *([_tight["note"]] if _tight else []),
                *_add_stops["notes"],
                *_realize_note,
            ],
        }
    user_own = next((p for p in live_sells if str(p.get("origin") or "") == "user_adhoc"), None)
    if user_own is not None:
        # 🔴 #947:用户自己的卖出侧单不被成交钩子替换(那是他的单 · 换单会把他的腿盖终态)⇒ 本笔成交照落,
        #   出场结构交当晚持仓法庭 S1 与他的单并存核对(回执说破)
        return {
            "exit_structure": "already_present",
            "plan_id": user_own["plan_id"],
            "advisory_notes": [
                f"用户自主卖出侧单在场(plan {user_own['plan_id'][:8]} · {user_own.get('side')} · 无兑现腿)⇒ "
                "本次成交不替换他的单、不另建出场单;兑现 / 止损交今晚持仓法庭 S1 补(#947)"
            ],
        }
    # 接手只接 side='sell' 那张:新单落的也是 sell,只有它会撞唯一键(trade_date, account, code, side, pipeline);
    # 庭的减仓单(side=reduce 等)与出场单本来就并存,不归成交钩子处置(#947 之前的口径原样)。
    existing = next((p for p in live_sells if str(p.get("side") or "") == "sell"), None)
    if existing is not None:
        carried = _carry_over_protection_legs(
            conn, plan_id=existing["plan_id"], legs=legs, today=trade_date
        )
        if carried:
            notes.append(
                "🛡️ **旧单的保护腿已带进新单**(返工② · 换单不许丢保护):" + " · ".join(carried)
            )
            # 派工单 C 组 C1:接手的是一只**已有**的仓(旧单的保护腿在场 · 旧份额今天可卖)⇒ 新单的腿今天就生效,
            #   不让「次一交易日生效」把旧份额今天的保护摘掉(生效日只管当天新开的仓)
            for _lg in legs:
                _lg["effective_from"] = None
            notes.append(
                "ℹ️ 接手已有仓的出场单 ⇒ 腿今天就生效(旧份额今天可卖 · 次一交易日生效只管当天新开的仓)"
            )
        # 有活单但没有兑现腿(庭只挂了止损)⇒ **同事务**盖终态章后由新单接手。
        # 顺序:先带腿、再关旧、最后建新 —— 整个钩子与成交在同一个事务里,中途任何异常
        # 一起回滚,不存在「旧单撤了新单没建成」的裸奔窗口(与 `record_trade_plan_impl` 的
        # `supersedes_plan_id` 同语义,但那条路径要求新单先落库,而这里的唯一键
        # (trade_date, account, code, side, pipeline) 会让同日旧单挡住新单的 INSERT)。
        tp.court_dispose_plan(
            conn,
            existing["plan_id"],
            ruling=(
                f"被成交钩子的出场结构取代(DEC-213 §1.1 · 载体唯一)· "
                f"原单无兑现腿 · 新单出场腿随 {code} 买入成交同事务落库"
            ),
            actor="research_court",
        )
        superseded_plan_id = existing["plan_id"]
        notes.append(
            f"🔁 旧卖出侧单 {superseded_plan_id[:8]}(无兑现腿)已同事务盖终态章,由出场结构接手"
        )

    origin = (
        "user_adhoc"
        if str(dec.get("source") or "") in ("user_dialogue", "live_trading")
        else "position_court"
    )
    thesis = str(resolved.get("thesis") or "").strip() or (
        f"{code} 买入成交自带出场结构(DEC-213 §1.1):兑现腿 50% / 止损腿 · 兑现窗 "
        f"{window_td or '—'} 交易日 · 寿命至 {deadline}"
    )
    res = record_trade_plan_impl(
        conn,
        {
            "code": code,
            "side": "sell",
            "origin": origin,
            "account_id": account_id,
            "trade_date": trade_date.isoformat(),
            "expiry": deadline.isoformat() if hasattr(deadline, "isoformat") else str(deadline),
            "source_decision_id": str(decision_id),
            "thesis": thesis[:1000],
            "track": track,
            "target_position_pct": target_pct,
            "applied_rules": [EXIT_STRUCTURE_TAG, *notes],
            "legs": legs,
            FILL_HOOK_PAYLOAD_FLAG: True,
        },
    )
    if res.get("action") == "rejected":
        # 载体**建不出来**(不是缺参数):上面刚把同码活单收了口,还撞唯一键 ⇒ 并发或
        # 另一条流水线占着席位。这一类照旧 raise —— 返工① 放开的是「缺输入」,不是「建不成」。
        raise ValueError(
            f"出场结构落库被拒({code} · 现存单 status={res.get('existing_status')})· "
            f"DEC-213 §1.1 要求成交与出场结构同事务 ⇒ **本次成交也不落库**。"
            f"先在裁决庭把 plan {str(res.get('plan_id'))[:8]} 处置掉,再重报成交。"
        )
    _struct = next((lg for lg in legs if lg.get("leg") == tl_db.STRUCTURE_STOP_LEG), None)
    _dis = next((lg for lg in legs if lg.get("leg") == tl_db.DISASTER_STOP_LEG), None)
    return {
        "exit_structure": "created",
        "plan_id": res.get("plan_id"),
        "ledger_trigger_ids": res.get("ledger_trigger_ids") or [],
        # 派工单 C 组 C2:两条止损与生效日(成交提交后种论点行时证伪子句按结构止损口径写 · `execution_book.finish_execution`)
        "structure_stop": (
            {"price": _struct.get("trigger_price"), "basis": _basis_in}
            if _struct is not None
            else None
        ),
        "disaster_stop": _dis.get("trigger_price") if _dis is not None else None,
        "effective_from": next(
            (lg.get("effective_from") for lg in legs if lg.get("effective_from")), None
        ),
        "superseded_plan_id": superseded_plan_id,
        "legs_built": [str(lg["leg"]) for lg in legs],
        "expiry": str(deadline),
        "advisory_notes": [
            f"⚡ **出场结构已随成交落库**(DEC-213 §1.1):{'/'.join(str(lg['leg']) for lg in legs)}"
            f" · 寿命至 {deadline}(= 兑现到期日)"
            + (
                f" · 兑现腿 {round(realize_target * (1.0 - EXIT_REALIZE_EPSILON), 4)}"
                f"(目标 {realize_target} 回让 ε={EXIT_REALIZE_EPSILON:.1%})⇒ 到价即 ⚡ 卖出执行卡"
                if realize_target is not None
                else ""
            ),
            *notes,
            *(res.get("advisory_notes") or []),
        ],
    }


def _position_size_now(conn: Any, *, account_id: str, code: str) -> float | None:
    with conn.cursor() as cur:
        # 🔴 DEC-215 6.7 contract(0219)· 2026-09-03:列名改 `intent_pct`,
        # `AS position_size` 保留返回键名(tuple / dict_row 双端安全 · 铁律 26 对偶条款)。
        cur.execute(
            "SELECT intent_pct AS position_size FROM holdings "
            "WHERE account_id = %s AND code = %s AND closed_at IS NULL LIMIT 1",
            (account_id, code),
        )
        row = cur.fetchone()
    if row is None:
        return None
    v = row[0] if isinstance(row, tuple) else row.get("position_size")
    return _num_or_none(v)


def _cost_price_now(conn: Any, *, account_id: str, code: str) -> float | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT cost_price FROM holdings "
            "WHERE account_id = %s AND code = %s AND closed_at IS NULL LIMIT 1",
            (account_id, code),
        )
        row = cur.fetchone()
    if row is None:
        return None
    v = row[0] if isinstance(row, tuple) else row.get("cost_price")
    return _num_or_none(v)


# 🪦 DEC-338 最后一轮清扫:买单的放弃 / 线家数条款闸三个空壳(`_playbook_clause_gate` · `_line_count_clause_gate` ·
#    `_skip_today`)无调用方,连登记表执行点一起删(`skip_today` 入参照旧由 `REVIEW_ACTIONS_RETIRED` 拒收并指路)


# rule:desk.abandon_two_kinds
# rule:desk.stop_one_effective
def review_trade_plan_impl(conn: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """预案复核写口(卖出侧):veto(白名单否决)/ shift_anchor(除权锚价平移)/ court_dispose(庭给终态)/
    self_correct(当日本人纠错)/ tighten(DEC-218 ⑧-2 · 只收紧:止损上移 / 兑现提前 / expiry 前移 · 棘轮纯判据 `tighten_check`).

    🪦 DEC-338 起退场:arm(放行)、skip_today(只放弃今天)、adjust_entry(改买点)整个拒收并指路;
    veto / shift_anchor / self_correct 对买入预案(side ∈ buy / add · 只剩历史行)拒收并指路 court_dispose;卖出侧照旧。
    """
    action = str(payload["action"])
    plan_id = str(payload["plan_id"])
    if action in REVIEW_ACTIONS_RETIRED:
        raise ValueError(REVIEW_ACTIONS_RETIRED[action])
    _retired_params = [RETIRED_REVIEW_PARAMS[k] for k in RETIRED_REVIEW_PARAMS if payload.get(k)]
    if _retired_params:
        raise ValueError("; ".join(_retired_params))
    plan = tp.get_plan(conn, plan_id)
    if plan is None:
        raise ValueError(f"plan_id={plan_id} 不存在")
    _buy_plan = str(plan.get("side") or "") in ("buy", "add")
    if _buy_plan and action in ("veto", "shift_anchor", "self_correct"):
        raise ValueError(
            f"review_trade_plan(action={action!r}) 不再作用于买入预案(DEC-338 起退场:哨兵不再放行 / 否决买单,"
            "也没有买入腿要平移或纠错)—— 历史买入单要收口走 action='court_dispose'(带 ruling)"
        )

    if action == "veto":
        rule = str(payload.get("veto_rule") or "")
        # 🔴 校验**哨兵词表**而不是并集(见 SENTINEL_VETO_RULE_PREFIXES 注释):
        #   `survival_*` 是 0-LLM 存活核的词,哨兵借用它 = 把三禁放宽一格。
        #   ⚠️ 文案不写「四类」这种数字(铁律 40.3 #4:枚举一变、散文就在说谎),直接印词表。
        #   🪦 盘中两类前缀 `hard_red_flag:` / `distribution:`(DEC-218 ⑧-2 · 撤当日未成交买腿)W5n 回修 R2 退场。
        if rule.startswith(INTRADAY_VETO_RULE_PREFIXES):
            # 🪦 盘中否决四类前缀退场(DEC-338 · W5n 回修 R2 · 主会话裁定 C7)
            raise ValueError(f"veto_rule {rule!r}:{INTRADAY_VETO_RETIRED_MSG}")
        elif rule.startswith(SENTINEL_VETO_RULE_PREFIXES):
            actor = "overnight_sentinel"
        else:
            raise ValueError(
                f"veto_rule 必须以哨兵白名单前缀 {SENTINEL_VETO_RULE_PREFIXES} 开头 · 收到 {rule!r}"
                "(三禁:白名单外裁量不是否决理由 · DEC-163 继承)· "
                "`survival_*` 是 0-LLM 存活核的词表,不经本工具(DEC-211 §1.3)"
            )
        with conn.cursor(row_factory=dict_row) as cur:  # 铁律 26:tuple / dict 两种连接同一写法
            cur.execute(
                f"SELECT count(*) AS n FROM trigger_ledger WHERE playbook_id=%s AND {LIVE_OR_PENDING_SQL}",
                (plan_id,),
            )
            _live_before = int((cur.fetchone() or {}).get("n") or 0)
        ok = tp.transition_plan(conn, plan_id, to_status="vetoed", actor=actor, veto_rule=rule)
        # 名下 ledger 腿同步 vetoed(反事实要区分哨兵否决 vs 人工撤防)
        n_legs = 0
        if ok:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE trigger_ledger SET status='vetoed' "
                    f"WHERE playbook_id=%s AND {LIVE_OR_PENDING_SQL} RETURNING code",
                    (plan_id,),
                )
                rows = cur.fetchall()
                n_legs = len(rows)
            sync_mirror(conn, str(plan["code"]))
        # rule:desk.plan_gate_vetoed_unreleased · 空执行点:否决买单后撤同码在挂买入指令那一步 DEC-338 起随买单否决退场
        #   (本分支只剩卖出单)· 登记行与 DEC-335 / 336 §1.6 钉着本函数 ⇒ 标记留给文本主包删
        _after = tp.get_plan(conn, plan_id) if ok else None
        return {
            "plan_id": plan_id,
            "action": "vetoed" if ok else "noop",
            "legs_vetoed": max(n_legs, _live_before) if ok else 0,
            # partial 单否决后收为 executed(已成交那份是事实 · 余腿撤)—— 回执说清落点,读的人不必再查台账
            "plan_status_after": (_after or {}).get("status"),
        }

    if action == "court_dispose":
        from src.core.time_utils import now_cn as _now_cn
        from src.db import trigger_ledger as _tl

        _now = _now_cn()
        if _tl.in_tighten_only_window(_now):
            with conn.cursor() as _c:
                _c.execute(
                    "SELECT trigger_id FROM trigger_ledger WHERE playbook_id = %s::uuid AND status = 'armed'",
                    (str(plan_id),),
                )
                _tids = [
                    int(r[0] if not isinstance(r, dict) else r["trigger_id"]) for r in _c.fetchall()
                ]
            for _tid in _tids:
                _why = _tl.intraday_loosen_problem(
                    conn,
                    trigger_id=_tid,
                    operation="court_dispose",
                    now=_now,
                    hint="收口整张出场单是夜里持仓法庭的事;用户坚持只撤某条腿 ⇒ 用 manage_trigger(disarm, user_insist=…)",
                )
                if _why:
                    raise ValueError(f"court_dispose · {_why}")
        return tp.court_dispose_plan(conn, plan_id, ruling=str(payload.get("ruling") or ""))

    if action == "shift_anchor":
        # 🔴 2026-08-19 审计 0819A 治本 · **锚价平移直接改 trigger_ledger.value,不覆盖 legs**。
        #   旧实现 `update_plan_legs` 整列覆盖 legs —— 而 arm 后 legs 已回写**引用形态**
        #   ({leg, trigger_id, position_split_pct} · 价格单一真相在 ledger):
        #   ① 覆盖会把引用形态打回原始形态 ⇒ trigger_id 引用断裂;
        #   ② ledger 旧价原样生效 ⇒ 除权日扳机/巡逻都按错价核对(10 送 10 情形 below 型
        #      旧价必然「已跌破」⇒ 错误 fired)。`trigger_ledger.py:556` 注释声明的
        #   「三条写路在此汇合」从未被实现 —— 本修复让平移走 ledger,与真相载体对齐。
        #   幂等键/CHECK 枚举/DEC-173 防覆盖锁逐位不动;fired/expired 历史行不可篡改
        #   (WHERE 只收 LIVE_OR_PENDING)。
        legs = payload.get("legs")
        if not isinstance(legs, list) or not legs:
            raise ValueError(
                "shift_anchor 必须带重算后的 legs 数组(每条 {leg: <腿名>, value: <新触发价>[, stop_price: <新止损>]} ·"
                " 预案内预写公式代数字 · 除权按除权因子折算)"
            )
        shifted = 0
        details: list[str] = []
        with conn.cursor() as cur:
            for item in legs:
                leg_name = str(item.get("leg") or "")
                new_val = (
                    item.get("value")
                    if item.get("value") is not None
                    else item.get("trigger_price")
                )
                if not leg_name or new_val is None:
                    details.append(f"skip:{leg_name or '?'}(缺 leg 名或 value)")
                    continue
                # 🔴 `#854` 同族不变量:买入腿平移后的价不许 ≤ 止损 / 证伪线(全仓唯一判据)。
                #    平移(除权 / 隔夜跳空映射)往往要**止损一起移**:item 可带 `stop_price`,按新止损核;
                #    只移买价、把它移到旧止损下 ⇒ 拒收并指路(原先 shift_anchor 根本移不了止损)
                new_stop = _num_or_none(item.get("stop_price"))
                with conn.cursor(row_factory=dict_row) as _c2:
                    _c2.execute(
                        "SELECT t.trigger_id, t.action_on_fire, t.stop_price, p.falsifier FROM trigger_ledger t "
                        "LEFT JOIN trade_plans p ON p.plan_id = t.playbook_id "
                        f"WHERE t.playbook_id=%s AND t.leg=%s AND t.{LIVE_OR_PENDING_SQL}",
                        (plan_id, leg_name),
                    )
                    for _r in _c2.fetchall():
                        if not tl_db._is_buy_side(_r.get("action_on_fire")):
                            continue
                        _why = tl_db.buy_entry_floor_violation(
                            float(new_val),
                            tl_db.buy_entry_floor(
                                new_stop if new_stop is not None else _r.get("stop_price"),
                                tl_db.plan_close_below_price(_r.get("falsifier")),
                            ),
                        )
                        if _why:
                            raise ValueError(
                                f"shift_anchor 拒收 · {leg_name} #{_r['trigger_id']}:{_why} —— 止损要一起移就在该腿 item 里带 "
                                "`stop_price`(除权按同一因子折算);预案证伪线由 06:55 除权平移自动同移(#854 同族不变量)"
                            )
                # 🔴 0820H:改 `value` 必同步 `mechanical_checks.all` 的同向触发线(唯一写法在 trigger_ledger)
                cur.execute(
                    "UPDATE trigger_ledger SET value=%(nv)s, stop_price=COALESCE(%(ns)s, stop_price), "
                    f"mechanical_checks = COALESCE({mc_trigger_price_sync_sql('nv')},'{{}}'::jsonb) || "
                    "jsonb_build_object('anchor_shifted_at', now()::text, "
                    "'anchor_shift_from', value::text) "
                    f"WHERE playbook_id=%(pid)s AND leg=%(leg)s AND {LIVE_OR_PENDING_SQL} "
                    "RETURNING trigger_id",
                    {"nv": float(new_val), "ns": new_stop, "pid": plan_id, "leg": leg_name},
                )
                hit = cur.fetchall()
                shifted += len(hit)
                if not hit:
                    details.append(f"no_live_leg:{leg_name}(该腿不在 LIVE_OR_PENDING · 未改)")
        if shifted:
            sync_mirror(conn, str(plan["code"]))
        return {
            "plan_id": plan_id,
            "action": "anchors_shifted" if shifted else "noop",
            "legs_shifted": shifted,
            "details": details,
        }

    # rule:desk.price_rail · 空执行点:改买点(`adjust_entry` · 栏杆内照改)DEC-338 起退场(上面整个拒收);
    #   登记行与 DEC-317 §1.6 钉着本函数 ⇒ 标记留给文本主包删

    if action == "tighten":
        # 🔴 DEC-218 追加拍板 ⑧-2(2026-09-05 · 步 10b)· 盘中复核两槽的**唯一改价口**:只往风险更低走。
        #   判据在 `tighten_check`(纯函数 · 三条反向自测钉住);写法与 shift_anchor 同:直接改 ledger,
        #   legs 引用形态不动;fired / 终态行不可改(WHERE 只收 LIVE_OR_PENDING);留痕 tightened_at / tighten_from。
        from psycopg.rows import dict_row as _dict_row

        legs = payload.get("legs")
        if not isinstance(legs, list) or not legs:
            raise ValueError("tighten 必带 legs 数组(每条 {leg, value?, expiry?} · 只改给出的键)")
        reason = str(payload.get("reason") or "").strip()
        if len(reason) < 10:
            raise ValueError("tighten 必带 reason ≥10 字(引用读数行 / 红旗 · 周会记分卡要看依据)")
        tightened = 0
        details = []
        with conn.cursor(row_factory=_dict_row) as cur:
            for item in legs:
                leg_name = str(item.get("leg") or "")
                new_val = item.get("value")
                new_exp = item.get("expiry")
                if not leg_name:
                    details.append("skip:?(缺 leg 名)")
                    continue
                cur.execute(
                    "SELECT trigger_id, trigger_type, arm_side, value, expiry FROM trigger_ledger "
                    f"WHERE playbook_id=%s AND leg=%s AND {LIVE_OR_PENDING_SQL} "
                    "ORDER BY trigger_id DESC LIMIT 1",
                    (plan_id, leg_name),
                )
                row = cur.fetchone()
                if row is None:
                    details.append(f"no_live_leg:{leg_name}(该腿不在 LIVE_OR_PENDING · 未改)")
                    continue
                why = tighten_check(
                    trigger_type=row.get("trigger_type"),
                    arm_side=row.get("arm_side"),
                    old_value=float(row["value"]) if row.get("value") is not None else None,
                    new_value=float(new_val) if new_val is not None else None,
                    old_expiry=str(row["expiry"]) if row.get("expiry") is not None else None,
                    new_expiry=str(new_exp) if new_exp is not None else None,
                    today=today_cn(),
                )
                if why is None and new_exp is not None:
                    # 派工单 CFIX 第 10 条:持仓保护腿盘中到期日缩到今天或更早 = 放松(与 manage_trigger(update_expiry) 同一判据)
                    from src.core.time_utils import now_cn as _now_cn_t

                    why = tl_db.intraday_loosen_problem(
                        conn,
                        trigger_id=int(row["trigger_id"]),
                        operation="update_expiry",
                        now=_now_cn_t(),
                        new_expiry=str(new_exp),
                        hint="要放松等夜里持仓法庭",
                    )
                if why:
                    raise ValueError(f"tighten 棘轮拒收 · {leg_name}:{why}")
                if new_val is not None:  # `#854` 同族不变量(全仓唯一判据)
                    tl_db.assert_buy_entry_above_floor(
                        conn, trigger_id=int(row["trigger_id"]), new_value=float(new_val)
                    )
                mc_base = (
                    mc_trigger_price_sync_sql("nv") if new_val is not None else "mechanical_checks"
                )
                cur.execute(
                    "UPDATE trigger_ledger SET value=COALESCE(%(nv)s, value), "
                    "expiry=COALESCE(%(ne)s, expiry), "
                    f"mechanical_checks = COALESCE({mc_base},'{{}}'::jsonb) || "
                    "jsonb_build_object('tightened_at', now()::text, 'tighten_from', value::text, "
                    "'tighten_reason', %(why)s::text) WHERE trigger_id=%(tid)s",
                    {
                        "nv": float(new_val) if new_val is not None else None,
                        "ne": str(new_exp)[:10] if new_exp is not None else None,
                        "why": reason[:200],
                        "tid": row["trigger_id"],
                    },
                )
                tightened += 1
                details.append(
                    f"tightened:{leg_name} #{row['trigger_id']} {row.get('value')}→{new_val if new_val is not None else '(value 不变)'}"
                )
        if tightened:
            sync_mirror(conn, str(plan["code"]))
        return {
            "plan_id": plan_id,
            "action": "tightened" if tightened else "noop",
            "legs_tightened": tightened,
            "details": details,
        }

    if action == "self_correct":
        # ⚠️ v6-C 0825B 治本(2026-08-27 · AUDIT §9③):战术层发现自己刚落的腿参数有误时,
        #   此前唯一出路 = 撤防空手收工(record_trade_plan 拒覆盖 armed 行为正确 · 同标同向
        #   唯一疫苗;manage_trigger 只有改价/改期/撤防,participation 参数够不着)。
        #   本分支 = 「本人当场纠错」显式收编(与 ISSUE-43 arm 权同型),四重限定:
        #   ① 同一交易日(plan 今日所建 —— 纠错窗口不跨日,跨日改走裁决庭)
        #   ② 同一 pipeline(payload 自报并与 plan 核对 = 作者自证,借笔改别人的单被拒)
        #   ③ 腿尚未 fired(LIVE_OR_PENDING · fired/终态历史不可篡改)
        #   ④ 必带 reason(审计进 mechanical_checks · 改了什么留痕)
        pipeline = str(payload.get("pipeline") or "")
        reason = str(payload.get("reason") or "").strip()
        if not pipeline or pipeline != str(plan.get("pipeline") or ""):
            raise ValueError(
                f"self_correct 限本人纠错:payload.pipeline={pipeline!r} 须与 plan.pipeline="
                f"{plan.get('pipeline')!r} 一致(借笔改别人的单走 court_dispose/manage_trigger)"
            )
        _created = plan.get("created_at")
        _cdate = _created.date() if _created is not None and hasattr(_created, "date") else None
        if _cdate != today_cn():
            raise ValueError(
                f"self_correct 限当日纠错窗(plan 建于 {_cdate} ≠ 今日)· 跨日修正走裁决庭"
            )
        if not reason or len(reason) < 10:
            raise ValueError("self_correct 必带 reason ≥10 字(纠错要可审计:改了什么、为什么错)")
        legs = payload.get("legs")
        if not isinstance(legs, list) or not legs:
            raise ValueError(
                "self_correct 必带 legs 数组(每条 {leg, value?, suggested_position_pct?, "
                "expiry?} · 只改给出的键)"
            )
        corrected = 0
        details = []
        expiry_touched = False
        with conn.cursor() as cur:
            for item in legs:
                leg_name = str(item.get("leg") or "")
                if not leg_name:
                    details.append("skip:?(缺 leg 名)")
                    continue
                sets = []
                params: dict[str, Any] = {
                    "why": reason[:200],
                    "pid": plan_id,
                    "leg": leg_name,
                }
                mc_base = "mechanical_checks"
                if item.get("value") is not None:
                    sets.append("value=%(nv)s")
                    params["nv"] = float(item["value"])
                    # 🔴 2026-10-09(矩阵 G5 同批 · 0820H 第三次):改 `value` 必同步 `mechanical_checks.all` 的同向
                    #    触发线 —— 原写法只改台账价,机器核的还是旧价(tighten / shift_anchor 早已共用这一处)。
                    mc_base = mc_trigger_price_sync_sql("nv")
                if item.get("suggested_position_pct") is not None:
                    sets.append("suggested_position_pct=%(sp)s")
                    params["sp"] = float(item["suggested_position_pct"])
                if item.get("expiry") is not None:
                    sets.append("expiry=%(ne)s::date")
                    params["ne"] = str(item["expiry"])
                if not sets:
                    details.append(f"skip:{leg_name}(未给任何可改键)")
                    continue
                cur.execute(
                    "UPDATE trigger_ledger SET "
                    + ", ".join(sets)
                    + f", mechanical_checks = COALESCE({mc_base},'{{}}'::jsonb) || "
                    "jsonb_build_object('self_corrected_at', now()::text, "
                    "'self_correct_reason', %(why)s::text) "
                    f"WHERE playbook_id=%(pid)s AND leg=%(leg)s AND {LIVE_OR_PENDING_SQL} "
                    "RETURNING trigger_id",
                    params,
                )
                hit = cur.fetchall()
                corrected += len(hit)
                if hit and item.get("expiry") is not None:
                    expiry_touched = True
                if not hit:
                    details.append(f"no_live_leg:{leg_name}(不在 LIVE_OR_PENDING · 未改)")
        raised = None
        if expiry_touched:
            # 🔴 2026-10-09(矩阵 G5):腿改期后载体单不许先死(不变量① · 只抬不降 · `sync_plan_expiry`)
            raised = tp.sync_plan_expiry(conn, plan_id)
            if raised:
                details.append(f"plan_expiry_raised→{raised}(载体单让位给改期后的腿 · 不变量①)")
        if corrected:
            sync_mirror(conn, str(plan["code"]))
        return {
            "plan_id": plan_id,
            "action": "self_corrected" if corrected else "noop",
            "legs_corrected": corrected,
            "details": details,
        }

    raise ValueError(
        f"action 非法: {action}(合法 veto/shift_anchor/court_dispose/self_correct/tighten · "
        f"已退役 {'/'.join(REVIEW_ACTIONS_RETIRED)})"
    )
