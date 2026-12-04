"""盘中执行官的写口逻辑(DEC-283 D1 · K3 · K6 · R2 · R7 · R9 · D3-2 · D7 · 2026-10-11用户拍板).

`record_decision` / MCP `desk_act` 共用。判据住在别处(快核 `src/core/quick_check.py` · 档位 `src/analytics/env_gear.py` ·
到价路由 `src/core/arrival_router.py`),本模块只做「按拍板把它们接起来」:

| 动作 | 写口 | 落点 |
|---|---|---|
| 买入(新开与加仓 · DEC-338) | `record_decision(task_id=场次, reason_class='desk_entry', basis_kind='discretion', basis_readings=五行)`(不挂父 · 规则键 `desk.buy_five_lines`)·用户坚持 `basis_kind='user_insist'` · 恐慌日的宽基 = 逆向账五行(`book='contra'` · DEC-341 · 买入不再走 `playbook_clause`) | `decisions` 行 + `desk_directives`(`price_trace.cited` · `entry_class` · `distance`)+ 指令卡 · `validate_buy_five_lines` / `desk_buy_checks` 写口核 + 所引读数核对 + 快核 |
| 卖出 / 减 / 做T | `record_decision(reason_class='playbook_clause', parent_decision_id=持仓段 A 决策, playbook_ref=持仓剧本条款, **basis_kind** · DEC-287 D-1)` · 剧本外持仓卖出 `reading_shift` | `decisions` 行(指令本体)+ `desk_directives` 薄表(`basis_kind` / `basis_readings`)+ 指令卡 |
| 指令依据类(🔴 DEC-287 D-1 · 2026-10-13) | `basis_kind='hard_clause'`(剧本硬条款:止损 / 证伪带机器核条件 `hard_condition` · 放弃线 / sell_plan 只核引了哪条 · L-3 · 时间止损已撤 DEC-314 A-5)/ `'discretion'`(买点时机 · 首笔还是观望 · 冲高减多少 · 必带四样读数 `basis_readings` = 分时承接 / 大单方向 / 板块强度 / 十档)/ `'reading_shift'`(剧本外持仓卖出 · `reason_class='reading_shift'` · 带时间戳读数(DEC-289 P4-B 起 ≥`READING_SHIFT_MIN` 条)· 只许卖减) | `validate_directive_basis` 写口核 · 段 C 当晚逐条打分 |
| K6 父继承(卖出 / 做T) | 同上 | 父 = 持仓剧本(当日缺 ⇒ 回退最近一份 ≤5 个交易日)⇒ 缺的五件套 / 兑现窗 / 依据 / 段位 / 段位依据从父决策继承,本条只给「触发了剧本哪一条 + 读数 + 时点」 |
| 到价裁定(R9 · DEC-287 D-5 两段窗 · A.9 · 只剩卖出腿) | `desk_act(op='arrival_verdict')`(**看 N 分钟 ≤5** / 暂不卖 · 🔴 `wait` 已退役拒收 · 买入腿的 `abandon` / `watch` DEC-338 起拒并指路 `op='pass'`)· 卖由 `record_decision(arrival_id=…)` 一并裁 | `desk_arrival_pending` · 「看」⇒ `status='watching'`、腿不消耗、到期直推原卡一次 · 只推一张带机械到价事实的卡 |
| 改档(D3-2) | `desk_act(op='set_gear')` | `battle_plan_daily.gear_effective` + `gear_log` · 三道防护 |
| 市场亏钱闸(🔴 2026-11-16 R1 · `env.loss_gate`) | **没有执行官动作**:读数作业每拍 `loss_gate_tick`(相邻两拍亏钱信号 0 个 ⇒ 机器放 · ≥3 ⇒ 锁 · 锁放都推卡叫醒执行官)· 旧 `release_ice_lock` 调了只回「已退役」 | `env_intraday_state`(盘中锁存 + 放行记录)· `battle_plan_daily.ice_lock`(开盘锁放行 · 有计划行时) |
|用户回应(D7 · 🔴 DEC-287 D-8) | `desk_act(op='directive_response', timing_only=true, note='一句原话 + 条件')` | `desk_directives.user_response` + `timing_only`(「认同方向、不认同时点」轻记账 · 段 C 与持仓法庭可读 · 不开 DEC-236 正式分歧)|
| 同仓同条款当天去重(🔴 DEC-287 H-3) | 写口核:同 code + 同 playbook_ref + 同交易日,前一条 `user_response='vetoed'` ⇒ 第二条拒收「当天已否决」| `vetoed_same_clause_today` · reading_shift / 止损 stop / 证伪 falsification(新读数)不受限 |
| 改挂 / 改价(2026-10-23) | 新指令带 `supersedes=<旧指令>`(同票同向 · 同事务) | 旧指令 `decisions.voided_at` + `void_reason='desk_supersede → 新号'` |
| 撤回自己今天的指令(🔴 #1017 · 2026-10-26) | `desk_act(op='withdraw_directive', decision_id, reason)` | 同一个作废口径 `decisions.voided_at` · `void_reason='desk_withdraw(…)'` + `update_log` 审计 ⇒ 全部在途读方不再算它 · 推「↩ 撤回」卡 |
| 放过(DEC-289 W20 · DEC-338 换对象) | `desk_act(op='pass', event_ref=叫醒事件号 pulse# / tactic# / panic# / research# · 尾盘 tail#YYYYMMDD:<线键或票码> · 或规范线键, readings=[{key, v, as_of}])` | `desk_pass_ledger` explained(读数原样存表 · 同一事件一场一次) |

🔴 **聊天里的口头指令不算指令** —— 指令只能经写口与快核发出(交接件 S2)。卡面 / 回执里的每条指令都带决策 id。

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.analytics import env_gear as eg
from src.core.board_rules import quote_table
from src.core.logging import get_logger
from src.core.quick_check import OrderIntent, QuickCheckResult, quick_check
from src.core.reading_text import HAS_DIGIT_RE, has_digit_or_time
from src.core.stage_words import cites_direction_phase
from src.core.time_utils import now_cn
from src.db.action_semantics import SELL_SIDE_ACTIONS
from src.db.cited_readings import IGNITION_TD_KEY, IGNITION_TD_NAME

logger = get_logger("mcp")

#: 盘中执行官的两个场次(task_id)· 与 `record_decision._INTRADAY_REVIEW_TASKS` 同源(测试钉住)
INTRADAY_TASKS = frozenset({"endgame_plan", "endgame_plan_am"})
#: 指令依据类(闸门 21 · 盘中)
PLAYBOOK_CLAUSE = "playbook_clause"
#: 执行官主动性分类(与迁移 0341 `ck_desk_directives_initiative_kind` 同一闭集)· 🔴 DEC-338:买入统一记 `desk_entry`(恐慌日的宽基同记 ·
#:   DEC-341 起按 `desk_directives.book_effective='contra'` + `price_trace.panic_index_etf` 区分)· 加仓 `add_intraday` · 换仓买腿 `rotation` · 卖出 `conservative` / `rotation`;
#:   `list` / `bench_sub` / `line_new_first` / `override` 四值停产(闭集里留给历史行)
INITIATIVE_KINDS: tuple[str, ...] = (
    "desk_entry",
    "add_intraday",
    "rotation",
    "conservative",
    "list",  # 🪦 DEC-338 已退役 · 停产(闭集留给历史行)
    "bench_sub",  # 🪦 DEC-338 已退役 · 停产
    "line_new_first",  # 🪦 DEC-338 已退役 · 停产
    "override",  # 🪦 DEC-338 已退役 · 停产
)
#: 买点区间上沿的容差(申报价 ≤ 上沿 × (1 + 本值)算在区间内 · 一个最小价位档的量级)
BUY_ZONE_TOL = 0.002
BASIS_HARD = "hard_clause"
BASIS_DISCRETION = "discretion"
BASIS_READING_SHIFT = "reading_shift"
BASIS_USER_INSIST = "user_insist"
BASIS_KINDS: tuple[str, ...] = (
    BASIS_HARD,
    BASIS_DISCRETION,
    BASIS_READING_SHIFT,
    BASIS_USER_INSIST,
)
USER_WORDS_MIN_CHARS = 4
DESK_VIEW_MIN_CHARS = 12
#: 剧本外持仓卖出的依据类(reason_class · 与 basis_kind 同名同义 · 只许卖减不许买)
READING_SHIFT = "reading_shift"
#: 🔴 A.11-9 M-7(评审):依据类只施**执行官指令**三类;作战台两场的非指令动作(pre_registered / hard_red_flag / distribution /
#:   carrier_conversion / upstream_fact_check)不要 basis_kind(它们是 DEC-218 ⑧-2 的议案 / 事实补核,不是指令)
#: 🔴 DEC-338 · 盘中买入(新开与加仓)只收这一类:五行依据 · 不挂父决策(DEC-341 起恐慌日的宽基也一样 · 逆向账五行)
DESK_ENTRY = "desk_entry"
DIRECTIVE_REASON_CLASSES: frozenset[str] = frozenset({PLAYBOOK_CLAUSE, READING_SHIFT, DESK_ENTRY})


def basis_required(reason_class: str | None) -> bool:
    """这条作战台写入要不要过依据类核(纯函数 · A.11-9):只有指令类要(playbook_clause · reading_shift · desk_entry)."""
    return str(reason_class or "") in DIRECTIVE_REASON_CLASSES


#: 裁量必写明读了哪四样(D-1 · 每样一句非空)
DISCRETION_READINGS: tuple[str, ...] = (
    "tape_absorb",
    "big_order_dir",
    "sector_strength",
    "order_book",
)
DISCRETION_READING_LABELS: dict[str, str] = {
    "tape_absorb": "分时承接",
    "big_order_dir": "大单方向",
    "sector_strength": "板块强度",
    "order_book": "十档",
}
INTENT_KEY = "intent"
#: 一句意图判断最少几字(`len()` 口径 · 一句「谁在里面 + 成本带 + 今天是不是同一路资金」写全约 30 字 · 20 拦的是「资金流入」这类空话)
INTENT_MIN_CHARS = 20
#: 硬条款里要机器核条件语言的两类(L-3用户拍板:止损 / 证伪机器核;sell_plan 执行官按剧本文本核 —— 买入剧本的放弃线已随 DEC-338 退役)
HARD_MACHINE_REFS: frozenset[str] = frozenset({"stop", "falsification"})
_HARD_REF_RE = re.compile(r"^(stop|falsification|sell_plan\[\d+\]|auction\.[a-z_]+)$")
READING_SHIFT_MIN = 1
#: 读数的最小信息量:至少一个数字或时点(A.11-9 M-7 · 也给 H-2 的 condition_met 用)·
#:   W1-E E.11(2026-10-14):抽成 `src/core/reading_text.HAS_DIGIT_RE`,与盘中改档理由核(`env_gear.intraday_change_violation`)共用一把尺
_HAS_DIGIT_RE = HAS_DIGIT_RE
_READING_TS_RE = re.compile(r"(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)")
#: 🔴 A.11-3 H-3:执行官自报的 observed 须对得上盘面 —— 与实时价 / 当日最低(below 类)/ 当日最高(above 类)之一的相对差 ≤ 此
#:   (登记 `constant_registry` desk_act.HARD_CONDITION_TOL_PCT)
HARD_CONDITION_TOL_PCT = 0.005
#: close_above / close_below 是收盘价型条款 ⇒ 14:57 之前没有收盘价,不许拿它当硬条款(D-7:收盘价型 14:45 后读四样裁量)
CLOSE_CLAUSE_EARLIEST_HHMM = "14:57"
#: 机器核条件的比较符(盘中读数 observed vs 条款值 value)
HARD_OPS: dict[str, Any] = {
    "below": lambda o, v: o < v,
    "close_below": lambda o, v: o < v,
    "above": lambda o, v: o > v,
    "close_above": lambda o, v: o > v,
}
_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
#: 放弃条款里的相对分钟(「15 分钟不收回」「30分钟内」)· `timed_clause_watch_cap` 用 · `#976` ①
_REL_MINUTES_RE = re.compile(r"(\d{1,2})\s*分钟")
#: 盘中指令 reasons 首条开头的「【剧本 …】」前缀(可连续多个)· 写口统一重加一次 · 全角括号写 \u 转义(底稿 E7)
_PLAYBOOK_HEAD_RE = re.compile("^(?:\\s*【剧本[^】]*】)+")
#: battle_plan 落单时往 `trade_plans.playbook` 里并进的元数据键 —— 不是剧本条款,不许被当条款引用
_PLAYBOOK_META_KEYS = frozenset({"slot", "rank", "direction", "plan_date"})
#: DEC-288 ①:做T 腿没写剧本条款时的 `playbook_ref` 占位(做T 是执行官盘中裁量 · 不引夜里条款)
T_PLAYBOOK_REF = "desk_t(DEC-288 盘中裁量)"
_ADD_ACTIONS = frozenset({"add", "add_50", "add_100"})
DIRECTIVE_KEY_PREFIX = "desk_directive"  # 执行官指令卡(会话自产 · desk_events 静音防自唤醒)
#: DEC-288 ③:做T 指令卡键(`tiers.py` 面板档 · 不推手机 · 前缀以 desk_directive 开头 ⇒ desk_events 同样静音)
DIRECTIVE_T_KEY_PREFIX = "desk_directive_t"
GEAR_KEY_PREFIX = "desk_gear"  # 改档卡(会话自产 · 静音)
#: 🔴 2026-11-16 R1 · 市场亏钱闸锁上 / 放开卡族(读数作业推 · 不是执行官自产 ⇒ 不静音:alerts 永不分流 · tiers 手机 ·
#:   `scripts/desk/desk_events.py::WAKE_FAMILIES` 唤醒执行官)· 键带 HHMM(同一天可多次锁放,同键降频吞不掉第二次)
LOSS_GATE_LOCK_KEY_PREFIX = "loss_gate_lock"
LOSS_GATE_RELEASE_KEY_PREFIX = "loss_gate_release"
#: 执行官调旧放行口 `release_ice_lock`(🪦 2026-11-16 R1 已退役)的回话 · 写口拒
ICE_RELEASE_RETIRED_MSG = (
    "已退役:机器按亏钱信号自动放行 —— 市场亏钱闸锁着时,09:35 起相邻两拍五个亏钱信号都是 0 个且读数无缺 ⇒ 机器自动放"
    "(开盘锁与盘中锁一起放 · 放了推 loss_gate_release 卡叫醒你 · 规则 env.loss_gate);你不用、也不能手动放"
)


_BUY_ACTIONS = frozenset({"buy", "add", "add_50", "add_100", "conditional_buy"})
_SELL_ACTIONS = frozenset({"sell", "trim", "reduce_30", "reduce_50", "clear", "stop_loss"})
DESK_SELL_ACTIONS = _SELL_ACTIONS  # 公开名(看板判卖出侧 `dash_cards.sell_side_actions` 读它 · 私有名留作别名 · 同一个集合)
#: K6 继承的字段(父决策列 → 本条参数名)
_INHERIT_COLS = (
    "confidence",
    "falsification",
    "citations",
    "training_data_pct",
    "realize_window_td",
    "realize_basis",
    "cycle_phase",
    "direction_key",
    "stop_loss_trigger",
)


class DeskActError(ValueError):
    """执行官写口拒收(文案给模型读 · 说清改走哪条路)."""


class DeskShapeError(DeskActError):
    """写口一次返回**全部**缺项与错项(🔴 12-03 B-13 · #1409 ③ · #1380)· `items = [{field, why, fix}]`.

    文案 = `desk_rejections.render_items`(每项一句为什么 + 正确写法一句 · 一次列全);抛的那一刻把 `(文案, items)` 记一笔,
    拒收留痕(`desk_gate_rejections.items`)按回执认回 —— 外层怎么包这句话都认得回来。"""

    def __init__(self, head: str, items: list[dict[str, str]], *, tail: str | None = None) -> None:
        from src.db.desk_rejections import note_items, render_items

        self.items = [dict(x) for x in items]
        msg = render_items(head, self.items, tail)
        super().__init__(msg)
        note_items(msg, self.items)


def _one(conn: Any, sql: str, params: tuple | dict) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None


# ── K6 · 指令继承父五件套(持仓剧本)─────────────────────────────


# 🪦 DEC-341:`panic_leg_for_parent`(父 = 当日计划 `panic_legs` 里那条恐慌腿)已删 —— 盘中买入不再挂父决策(`PLAYBOOK_BUY_RETIRED_MSG`)。


def _as_date(d: Any) -> date:
    """`trade_date` 入参容 date / datetime / ISO 串(写口各处传法不一)."""
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    return date.fromisoformat(str(d)[:10])


def holding_script_for_parent(
    conn: Any, parent_decision_id: str, trade_date: Any
) -> dict[str, Any] | None:
    """父 = 近几天夜庭对某只**持仓**的决策 ∧ 有这只的持仓剧本 ⇒ 返 {decision_id, code, slot, playbook=持仓剧本, script_date}.

    剧本按行为表二回退取(当日计划行没有这只 ⇒ 最近一份带它的 · 至多 `desk_floors.HOLDING_SCRIPT_LOOKBACK_TD` 个交易日)·
    `script_date` = 剧本那一份计划行的日期(指令里记下 · 卡面印)。"""
    from src.db.desk_floors import HOLDING_SCRIPT_LOOKBACK_TD, holding_scripts_asof

    p = str(parent_decision_id or "").strip().lower()
    if len(p) < 8:
        return None
    # 夜庭决策的回看窗与剧本回退窗同宽(剧本 5 个交易日前那一份,它的父决策也是那一夜的 · 自然日按 ×2 宽取)
    # 🔴 全盘复盘 12-03 批 1:窗按这笔指令的交易日算,不按库里的 now()(两个时钟 —— 剧本按 trade_date 回退、父决策按墙钟
    #    回看,补录 / 重放 / 测试固定日期时两窗错开,剧本在而父决策被判「读不到」)· 只设下界:父决策不会晚于指令,上界无意义
    td = _as_date(trade_date)
    row = _one(
        conn,
        "SELECT decision_id::text AS decision_id, stock_code FROM decisions WHERE decision_id::text LIKE %s "
        "AND task_id = 'daily_council' AND created_at > (%s::date - make_interval(days => %s)) "
        "ORDER BY created_at DESC LIMIT 1",
        (f"{p}%", td, max(4, 2 * HOLDING_SCRIPT_LOOKBACK_TD)),
    )
    if not row:
        return None
    code = str(row["stock_code"])
    scripts, _any = holding_scripts_asof(conn, [code], td)
    hit = scripts.get(code)
    if hit is None:
        return None
    return {
        "decision_id": row["decision_id"],
        "code": row["stock_code"],
        "slot": "holding",
        "playbook": hit["script"],
        "script_date": str(hit["plan_date"]),
        "script_fallback": bool(hit.get("fallback")),
    }


#: 条款里的时点写法:09:30~09:40 / 09:45 前 / 14:45 起(全角冒号同认)
_CLAUSE_SPAN_RE = re.compile(r"(\d{1,2}[:：]\d{2})\s*[~～至到-]\s*(\d{1,2}[:：]\d{2})")
_CLAUSE_UNTIL_RE = re.compile(r"(\d{1,2}[:：]\d{2})\s*前")
_CLAUSE_FROM_RE = re.compile(r"(\d{1,2}[:：]\d{2})\s*(?:起|后)")


def _hhmm(t: str) -> str:
    return t.replace("：", ":").zfill(5)


def clause_window_reading(text: str | None, now: datetime | None) -> dict[str, Any]:
    """条款文本的时间窗读数(纯函数)· 只读时点,不判条件(条件是自由文本 · L-3)· 窗内 / 判不了 ⇒ {}.

    - `past`:写了明确区间「09:30~09:40」且全过了,「X 前」也都过了,没有「X 起」。
      只有「X 前」不判 past:「11:30 前未封板 ⇒ 卖」是到点才生效的条款,窗过了反而成立。
    - `before`:只写了「X 起」或区间,现在还没到最早的起点;同条款有「X 前」说明开盘就在生效,不判。
    同一条款可能还有不带时点的部分(「首次触及 ≥X 卖完」)⇒ 这是读数不是结论。
    """
    t = str(text or "")
    if not t or now is None:
        return {}
    spans = _CLAUSE_SPAN_RE.findall(t)
    masked = _CLAUSE_SPAN_RE.sub(" ", t)
    untils = [_hhmm(x) for x in _CLAUSE_UNTIL_RE.findall(masked)]
    froms = [_hhmm(x) for x in _CLAUSE_FROM_RE.findall(masked)]
    span_ends = [_hhmm(b) for _a, b in spans]
    starts = [_hhmm(a) for a, _b in spans] + froms
    hm = now.strftime("%H:%M")
    if span_ends and not froms and hm > max([*span_ends, *untils]):
        return {
            "clause_window": {"state": "past", "last_end": max([*span_ends, *untils]), "at": hm}
        }
    if starts and not untils and hm < min(starts):
        return {"clause_window": {"state": "before", "first_start": min(starts), "at": hm}}
    return {}


def playbook_clause_text(playbook: dict[str, Any] | None, ref: str) -> str | None:
    """`sell_plan[0]` / `abandon[1]` / `auction.meet` ⇒ 条款原文(纯函数)· 找不到 ⇒ None."""
    m = re.fullmatch(r"([a-z_]+)(?:\.([a-z_]+))?(?:\[(\d+)\])?", str(ref or "").strip())
    if not m or not isinstance(playbook, dict):
        return None
    v: Any = playbook.get(m.group(1))
    if m.group(2) and isinstance(v, dict):
        v = v.get(m.group(2))
    if m.group(3) and isinstance(v, list):
        i = int(m.group(3))
        v = v[i] if i < len(v) else None
    return v if isinstance(v, str) else None


def resolve_playbook_ref(playbook: dict[str, Any], ref: str) -> bool:
    """剧本条款名能不能在剧本里找到(纯函数):`stop` / `auction.miss` / `sell_plan[1]` 等(买单剧本的 `buy_zone` / `abandon[i]` 已退役 · DEC-338 · 旧行照认).

    `trade_plans.playbook` 里 battle_plan 并进的元数据键(slot / rank / direction / plan_date)不是条款 ⇒ 不认。
    """
    ref = str(ref or "").strip()
    if not ref or not isinstance(playbook, dict):
        return False
    m = re.fullmatch(r"([a-z_]+)(?:\.([a-z_]+))?(?:\[(\d+)\])?", ref)
    if not m:
        return False
    key, sub, idx = m.group(1), m.group(2), m.group(3)
    if key not in playbook or key in _PLAYBOOK_META_KEYS:
        return False
    v = playbook[key]
    if sub is not None:
        if not isinstance(v, dict) or sub not in v:
            return False
        v = v[sub]
    if v is None or (isinstance(v, str) and not v.strip()):
        return False  # 🔴 W1-E 评审 H1(2026-10-14):键在、值空 ⇒ 不是一条可引的条款
    if idx is not None:
        return isinstance(v, list) and key != "buy_zone" and int(idx) < len(v)
    # 条款清单(abandon / sell_plan)要点到第几条;买点区间 buy_zone 是一个价位对,整体引用
    return not isinstance(v, list) or key == "buy_zone"


def playbook_ref_text(playbook: dict[str, Any], ref: str) -> str | None:
    """剧本条款原文(纯函数 · 点不到 ⇒ None):`abandon[2]` ⇒ 「10:00 距早盘高点回落 >6%」· `auction.miss` ⇒ 那一档的话."""
    if not resolve_playbook_ref(playbook, ref):
        return None
    m = re.fullmatch(r"([a-z_]+)(?:\.([a-z_]+))?(?:\[(\d+)\])?", str(ref).strip())
    if not m:
        return None
    v: Any = playbook[m.group(1)]
    if m.group(2) is not None:
        v = v[m.group(2)]
    if m.group(3) is not None:
        v = v[int(m.group(3))]
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)


_CHASE_RE = re.compile(r"不追|不排队|追高|直接上冲|不回踩|不参与")
#: 开盘 / 竞价 / 现价 / 冲高 / 涨幅 往上比(「开盘 >34.27」「冲高 >12.5」「开盘涨幅 >5%」「高开 5% 以上」)· 只在没有任何向下比较时算往上离开
_UP_PX_RE = re.compile(
    r"(?:开盘|竞价|现价|高开|冲高|涨幅|涨超)\s*(?:价|幅)?\s*[>≥]|(?:高开|冲高|涨幅|涨超)\s*\+?\d+(?:\.\d+)?%?\s*以上"
)
_DOWN_RE = re.compile(r"[<≤]|破|跌|回落|低开|收阴")
#: 本票自己往上封死(「竞价一字涨停」「开盘涨停」「一字封板」)= 价位往上离开(收尾审阅 C5:原先「涨停 / 封板」一律当证据放行)
_SELF_LIMIT_UP_RE = re.compile(r"(?:一字|开盘|竞价|直接)\s*(?:涨停|封板|封死|顶板|一字)")
#: 条款里有这些 ⇒ 它说的是资金 / 线强度 / 事件 / 上方抛压,不是纯价位(「竞价 ≥+5% 爆量」「龙虎榜再现同营业部双向」
#: 「竞价 ≥+4% 不追(箱顶 53.5~55.7 供给)」「高开 >6% 放弃(获利盘兑现压力)」= 上方抛压 · DEC-303 B2 认它)·
#: 「涨停 / 封板」不在这里 —— 只有带线计数语境才算线强度证据(`_LINE_COUNT_RE`)
_EVIDENCE_RE = re.compile(
    r"跌停|断板|炸板|派发|分流|证伪|公告|立案|停牌|问询|龙虎榜|营业部|净卖|减持|大单|主力|强手|资金|卖压|抛压|"
    r"承接|换手|量比|爆量|成交额|额\s*[>≥<≤]|财报|不及预期|隔夜|供给|套牢|获利盘|兑现压力"
)
#: 线强度计数语境里的涨停 / 封板(「10:00 机器人原因封板 <8」「涨停 ≥6 家」「封板家数」)= 证据
_LINE_COUNT_RE = re.compile(
    r"(?:涨停|封板)[^,，;；。]{0,8}?(?:家|只)|(?:涨停|封板)\s*[<≤>≥]\s*\d|原因\s*(?:涨停|封板)|(?:涨停|封板)家数"
)


#: 否定式的量能词(「不爆量」「未放量」= 恰恰说的是没有资金读数)先剥掉再判
_NEG_EVIDENCE_RE = re.compile(r"[不未没非无](?:爆量|放量)")


def upside_chase_clause(text: str | None) -> bool:
    """条款是不是「价位往上离开区间 ⇒ 不追 / 不排队 / 放弃」型(纯函数 · DEC-303 B5)· 带资金 / 线强度 / 事件 / 上方抛压读数的不算.

    判据五件登记:`constant_registry` `desk_act.upside_chase_clause`(词表类判据 · 铁律 50 #6)· 全史条款重扫见
    scratchpad `dec303/scan_abandon.py`(10-23 夜收尾审阅 C5 改词表后重跑)。
    """
    t = _NEG_EVIDENCE_RE.sub("", str(text or ""))
    if not t.strip() or _EVIDENCE_RE.search(t) or _LINE_COUNT_RE.search(t):
        return False
    if _CHASE_RE.search(t) or _SELF_LIMIT_UP_RE.search(t):
        return True
    return bool(_UP_PX_RE.search(t)) and not _DOWN_RE.search(t)


_LINE_STATE_CLAUSE_RE = re.compile(r"线待分流|派发确认|判线待分流")


_CONFIRM_GATE_RE = re.compile(
    r"(?:[01]?\d|2[0-3])[:：][0-5]\d\s*(?:前|以前|之前)?(?P<mid>[^<＜≤]{0,40}?)"
    r"(?:<|＜|≤|不足|少于|不到|未达)\s*\d+(?:\.\d+)?\s*(?P<tail>家|只)?"
)
_GATE_SUBJECT_RE = re.compile(r"封板|涨停|归属|连板")
_GATE_PRICE_RE = re.compile(r"价|竞价|开盘|收盘|站上|跌破|涨幅|跌幅|振幅|%")


# rule:desk.late_confirm
def confirm_gate_due(text: str | None, now: datetime) -> str | None:
    """确认门条款(「10:00 前 #917 归属封板 < 8 家」)写的时点还没到 ⇒ 返 'HH:MM';不是确认门 / 时点已过 ⇒ None(纯函数 · DEC-328 ③).

    与 `clause_time_not_reached` 不同:那个只认开头、不带「前」的时刻(到点才核的放弃线 · 买入那一半已随 DEC-338 退役);确认门的「10:00 前」恰恰是
    「到 10:00 为止看线封板到不到数」—— 09:32 线才封 3 家时判「没到」是把还没到的时点当成了结论(11-06 XXXXXX 到价 #60)。
    """
    if not confirm_gate_clause(text):
        return None
    m = _CONFIRM_GATE_RE.search(str(text or ""))
    hm = re.match(r"([01]?\d|2[0-3])[:：]([0-5]\d)", m.group(0)) if m else None
    if not hm:
        return None
    due = now.replace(hour=int(hm.group(1)), minute=int(hm.group(2)), second=0, microsecond=0)
    return f"{int(hm.group(1)):02d}:{hm.group(2)}" if now < due else None


# rule:desk.late_confirm
def confirm_gate_clause(text: str | None) -> bool:
    """条款是不是时点确认门(纯函数 · DEC-320 A):「HH:MM(前)… 线强度 < N」—— 比的是线强度、不是价位."""
    m = _CONFIRM_GATE_RE.search(str(text or ""))
    if not m:
        return False
    mid = m.group("mid") or ""
    if _GATE_PRICE_RE.search(mid):
        return False
    return bool(_GATE_SUBJECT_RE.search(mid) or m.group("tail"))


def line_state_clause(text: str | None) -> bool:
    """条款是不是线状态型(「#xxx 本线判线待分流」「派发确认」)· 纯函数 · 这类原不收作「只放弃今天」的理由(DEC-320 C · 买入放弃已随 DEC-338 退役)."""
    return bool(_LINE_STATE_CLAUSE_RE.search(str(text or "")))


# ══ 2026-11-09 整链施工 P1(设计稿 `DESIGN-2026-11-09-night-to-desk-chain.md` §11 / 施工单 §1.1 · §1.2 · #1152)══════════

#: 线家数类条款(「本线 / 簇封板 < N」「归属涨停跌破 N 家」)· 比的是线强度、不是价位(与确认门同一组主语词)· 取 N
_LINE_COUNT_LT_RE = re.compile(
    r"(?P<subj>封板|涨停|归属|连板)(?P<mid>[^<＜≤,，;；。]{0,16}?)"
    r"(?:<|＜|≤|跌破|不足|少于|不到|未达)\s*(?P<n>\d+)\s*(?P<tail>家|只)?"
)


#: 复合证伪句的分支(集成评审 11-11 · 高 1):句号 / 分号分句 · 每句去掉「⇒ 后果」· 再按「或 / 或者 / ∨」拆支
_CLAUSE_SENT_SPLIT_RE = re.compile("[;；。]")
_CLAUSE_CONSEQ_RE = re.compile(r"(?:⇒|=>).*$")
_CLAUSE_OR_SPLIT_RE = re.compile(r"或者|或|∨")
#: 一支首尾的空白与标点(半角 / 全角逗号 · 顿号 · 括号 · 斜杠)
_CLAUSE_TRIM_RE = re.compile(r"^[\s,，、()（）/]+|[\s,，、()（）/]+$")
#: 价位支「价低于阈值」:比较符 + 带小数的价(整数多半是家数 / 天数 · 不认);`突破` 是向上 · 不认;
#:   后面跟 % / 亿 / 万 / 倍 ⇒ 是比例或额不是价;比较符前几个字说的是别的读数 ⇒ 不是价(`_PRICE_NOT_PRE_RE`)
_PRICE_BELOW_RE = re.compile(
    r"(?P<pre>[^<＜≤]{0,8}?)(?P<op><|＜|≤|跌破|低于|(?<!突)破)\s*(?P<v>\d+\.\d+)(?!\d|\s*(?:%|亿|万|倍))"
)
#: 主语到比较符之间出现这些词 ⇒ 比的不是价(集成评审 11-11 第二轮:「涨幅<5.5」「封单比 < 1.5」原被读成价 ·
#:   低价股现价低于这个数 ⇒ 被误判「价位支已成立」)—— 涨跌幅 · 封单 · 各种「比 / 占 / 率 / 倍」· 换手 · 净额 · 分位
_PRICE_NOT_PRE_RE = re.compile(r"涨幅|跌幅|封单|比|占|率|倍|换手|净额|分位")
#: 收盘类(只看现价 · 收盘还没定 · 盘中日低破过线不算):主语带 收盘 / 收 / 尾盘收
_PRICE_CLOSE_RE = re.compile(r"收")


def clause_branches(text: str | None) -> list[str]:
    """条款按「或」拆成几支(纯函数 · 分句 → 去「⇒ 后果」→ 按 或 / 或者 / ∨ 拆 · 去首尾标点)."""
    out: list[str] = []
    for sent in _CLAUSE_SENT_SPLIT_RE.split(str(text or "")):
        cond = _CLAUSE_CONSEQ_RE.sub("", sent)
        for b in _CLAUSE_OR_SPLIT_RE.split(cond):
            b = _CLAUSE_TRIM_RE.sub("", b)
            if b:
                out.append(b)
    return out


def price_conditions(branch: str | None) -> list[tuple[float, str]]:
    """一支里读得出的「价低于阈值」条件(纯函数)· [(阈值, close | intraday)]· 一支里几个是「且」(都得成立).

    close = 收盘类(主语带 收盘 / 收 / 尾盘收 · 「收盘跌破」也算收盘)⇒ 只看现价;其余(跌破 / 盘中破 / 触及 / 裸比较)= intraday ⇒
    现价或当日最低破过就算。比较符前说的是别的读数(涨跌幅 / 封单比 / …率 / 倍)⇒ 不是价位条件(不收)。"""
    out: list[tuple[float, str]] = []
    for m in _PRICE_BELOW_RE.finditer(str(branch or "")):
        pre = m.group("pre") or ""
        if _PRICE_NOT_PRE_RE.search(pre):
            continue
        try:
            v = float(m.group("v"))
        except ValueError:
            continue
        if v > 0:
            out.append((v, "close" if _PRICE_CLOSE_RE.search(pre) else "intraday"))
    return out


def price_branch_held(
    branch: str | None, price: float | None, low: float | None
) -> tuple[bool | None, str]:
    """价位支此刻成立没有(纯函数)· 返 (True 成立 / False 没成立 / None 判不了, 说明).

    收盘类只拿现价比(收盘没定 · 日低破过不算);盘中类拿现价与日低较小者。一支里几个条件全成立才算。
    不是价位支 / 该用的行情缺 ⇒ None(判不了)。"""
    conds = price_conditions(branch)
    if not conds:
        return None, "不是价位支"
    parts: list[str] = []
    ok_all = True
    for th, kind in conds:
        if kind == "close":
            px = price if price and price > 0 else None
            src = "现价"
        else:
            cands = [x for x in (price, low) if x and x > 0]
            px = min(cands) if cands else None
            src = "现价 / 日低较小"
        if px is None:
            return None, f"行情缺({src})"
        hit = px < th
        ok_all = ok_all and hit
        parts.append(
            f"{'收盘类' if kind == 'close' else '盘中类'} 阈值 {th:g} · {src} {px:g} {'<' if hit else '≥'} 阈值"
        )
    return ok_all, " 且 ".join(parts)


def _snap_pair(
    counts: list[tuple[str, int | None]],
) -> tuple[list[tuple[str, int | None]] | None, str]:
    """两拍配对(纯函数 · `two_snaps_below` / `two_snaps_at_least` 共用):最新一张 + **至少 5 分钟前**最近的那一张 ⇒ ([新, 旧], '');
    凑不出两张 / 家数数不出 ⇒ (None, 原因)。"""
    from src.fetch.minute_watch import SNAP_PAIR_MIN_GAP_SEC, snap_ts

    seen: list[tuple[str, int | None]] = []
    for at, n in counts:
        if not seen:
            seen.append((at, n))
            continue
        if at == seen[0][0]:
            continue
        t0, t1 = snap_ts(seen[0][0]), snap_ts(at)
        if t0 is not None and t1 is not None and (t0 - t1).total_seconds() < SNAP_PAIR_MIN_GAP_SEC:
            continue
        seen.append((at, n))
        break
    if len(seen) < 2:
        return None, (
            f"只有 {len(seen)} 张可判的涨停池快照(开盘第一张原因未出不算 · 要两张相隔 ≥5 分钟)"
        )
    if any(n is None for _, n in seen):
        return None, "本线封板家数数不出(原因未到 / 线成员读不到)"
    return seen, ""


#: 涨停池快照 + 同一行 `data_layer.clusters` 的 {盘中簇名: 簇键}(`cluster_keys` · 快照自己把盘中簇缝到昨夜哪条线 ·
#:   快核线状态 `desk_floors.line_state_live` 按同一份认本线 · 2026-11-16 R3①)· 与 `minute_watch._SQL_LIMIT_SNAP` 同一段(测试钉相等)
LIMIT_SNAP_S_SQL = (
    "(data_layer->'snapshot') || jsonb_build_object('cluster_keys', COALESCE((SELECT jsonb_object_agg(c->>'name', c->>'key') "
    "FROM jsonb_array_elements(CASE WHEN jsonb_typeof(data_layer->'clusters') = 'array' THEN data_layer->'clusters' "
    "ELSE '[]'::jsonb END) c WHERE c->>'name' IS NOT NULL AND c->>'key' IS NOT NULL), '{}'::jsonb))"
)
_SQL_LIMIT_SNAPS_TODAY = (
    f"SELECT {LIMIT_SNAP_S_SQL} AS s, created_at AS at FROM intraday_analysis WHERE task_id = 'intraday_limit_watch' "
    "AND date = %s AND created_at <= %s ORDER BY created_at"
)


def _snap_fresh_min() -> int:
    from src.fetch.minute_watch import LIMIT_SNAP_FRESH_MIN

    return int(LIMIT_SNAP_FRESH_MIN)


def _snap_age_min(at: Any, now: datetime) -> float | None:
    """最新一张涨停池快照距此刻几分钟(纯函数 · 午休 11:30 ~ 13:00 不算)· 时刻读不出 ⇒ None."""
    from src.fetch.minute_watch import snap_ts

    t = at if isinstance(at, datetime) else snap_ts(at)
    if t is None:
        return None
    ref = now.replace(tzinfo=None) if t.tzinfo is None else now
    age = (ref - t).total_seconds() / 60.0
    lunch0 = ref.replace(hour=11, minute=30, second=0, microsecond=0)
    lunch1 = ref.replace(hour=13, minute=0, second=0, microsecond=0)
    lo, hi = max(t, lunch0), min(ref, lunch1)
    if hi > lo:
        age -= (hi - lo).total_seconds() / 60.0
    return age


# 🪦 DEC-338 最后一轮清扫:本线确认门 / 放弃条款那条死链(line_count_triggered · line_count_pair · line_confirm_now ·
#    _buy_line_target · authorized_line_of · 确认表读口等)连 AUCTION_CONFIRM_TABLE 一起删;两条现役规则的执行点已改到线表一路
#: 🪦 2026-11-12 删 `AUCTION_NOT_CONFIRMED_FIRST_MULT`(原「进攻 / 正常档本线 `not_confirmed` ⇒ 首笔 × 0.5 照买」)· DEC-338 起本线确认门
#:   整个退场(`_line_confirm_gate` 空壳):竞价三个数只进线 × 时刻表作读数、不当买入的门(`auction.line_confirm_table`)·
#:   `constant_registry` 那一行的退役由统一提交登记


# 🪦 DEC-338 最后一轮清扫:`b5_passed_by_auction` 与只给它用的 `auction_confirm_effect`(本线开盘确认门当场通过那一半)无调用方 ⇒ 删


def auction_price_today(conn: Any, code: str, d: Any) -> float | None:
    """今天 09:25:40 竞价全景里这只票的竞价价(`auction_panorama` 的清单 / 持仓行)· 读不到 ⇒ None(不猜)."""
    try:
        row = _one(
            conn,
            "SELECT data_layer FROM intraday_analysis WHERE date = %s AND task_id = 'auction_panorama' "
            "AND category = 'summary' ORDER BY id DESC LIMIT 1",
            (d,),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_act · 竞价全景读不到 {code} · {type(e).__name__}: {e!s:.80}")
        return None
    layer = (row or {}).get("data_layer") or {}
    for key in ("battle_plan", "holdings"):
        for r in layer.get(key) or [] if isinstance(layer, dict) else []:
            if isinstance(r, dict) and str(r.get("code")) == str(code):
                try:
                    v = float(r["auction_price"])
                except (TypeError, ValueError, KeyError):
                    return None
                return v if v > 0 else None
    return None


#: 行业 ETF 作载体的**背景读数**(DEC-341 起不再是门 · 只印卡 / 规律记分卡逐笔记):旧条件「线当日封板 ≥10 家 ∧ 14:30 之后」
#:   依据(规则 etf.wide_line_leg 原文背景段):前三名线日 n=49 · 封板 ≥10 家 n=22 次日超额均 +0.61% · 窄线为负(手配映射 · 7 周 · 只看形状)
ETF_LINE_MIN_UP = 10
ETF_LINE_FROM_HHMM = "14:30"
#: 行业 ETF 买入的五行里必须引的 ETF 自己的读数(两条之一 · 规则 etf.wide_line_leg)
ETF_OWN_READING_KEYS: frozenset[str] = frozenset(
    {"line.etf_amount_ratio_5m", "line.etf_rel_strength"}
)


# rule:etf.wide_line_leg
def _is_etf(code: str) -> bool:
    from src.core.board_rules import is_etf_code

    return bool(is_etf_code(code))


def etf_map_lines(code: str) -> tuple[dict[str, Any], list[str]]:
    """行业 ETF 那三样核的「映射表」那一道 ⇒ (映射表, 这只映射的原因词线)· 不在表 / 读不到 ⇒ DeskActError(fail-closed).

    W4d 回修五:五行买 ETF 时在归属核对**之前**先过这一道(不在表 ⇒ 改了归属也没用,不该先指路去改归属)· 门本身调同一个函数。"""
    from src.core.etf_line_map import etf_lines, etf_map

    try:
        emap = etf_map()
        in_map = code in emap
        lines = [str(k) for k in (etf_lines(code) or []) if k]
    except Exception as e:  # noqa: BLE001 · 读不到映射表 ⇒ 不开(fail-closed)
        raise DeskActError(
            f"{code} · 行业 ETF 映射表 config/etf_line_map.yaml 读不到({type(e).__name__})⇒ 不下"
        ) from e
    if not in_map:
        raise DeskActError(
            f"闸门 etf.wide_line_leg · {code} 不在行业 ETF 映射表(config/etf_line_map.yaml)—— 盘中只许映射到线 / 板块的行业 ETF"
        )
    return emap, lines


def etf_map_boards(conn: Any, emap: dict[str, Any], code: str) -> list[str]:
    """这只行业 ETF 映射的同花顺板块 ⇒ ['board:<板块名>'](映射表 `ths_boards` 码 → `ths_concept_index` 名)· 读不到 ⇒ []."""
    boards = [str(b) for b in (emap.get(code) or {}).get("ths_boards") or [] if str(b).strip()]
    if not boards:
        return []
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT DISTINCT name FROM ths_concept_index WHERE ts_code = ANY(%s) AND name IS NOT NULL",
                (boards,),
            )
            return sorted(f"board:{r['name']}" for r in cur.fetchall() if r.get("name"))
    except Exception as e:  # noqa: BLE001 · 板块名读不到 ⇒ 只认映射的原因词线(如实记日志)
        logger.warning(f"desk_act · {code} 映射板块名读不到 · {type(e).__name__}: {e!s:.80}")
        return []


def _etf_fresh_min() -> float:
    from src.db.desk_floors import _line_state_fresh_min

    return float(_line_state_fresh_min())


def _etf_tick_stale(tick_ts: Any, now: datetime) -> tuple[bool, float | None]:
    """那一拍超没超龄 ⇒ (超龄, 龄〔连续竞价分钟 · 午休不算〕)· 判法 = 快核判本线线状态的那一个 `desk_floors._tick_stale`
    (保鲜分钟 = 读数字典 `line.line_state.fresh_minutes` · 缺 ⇒ `LINE_SNAPSHOT_STALE_MIN`)· 龄只为印出来."""
    from src.db.desk_floors import _tick_stale
    from src.mcp_shared.trading_session import session_minutes_between

    if not isinstance(tick_ts, datetime):
        return True, None  # 那一拍没有时刻 ⇒ 当超龄(读不到)
    t = tick_ts.replace(tzinfo=_CN_TZ) if tick_ts.tzinfo is None else tick_ts
    return bool(_tick_stale(t, now)), round(float(session_minutes_between(t, now)), 1)


def _etf_hm(t: Any) -> str:
    try:
        return t.astimezone(_CN_TZ).strftime("%H:%M")
    except Exception:  # noqa: BLE001 · 只为印
        return str(t)


def _five_reading_keys(five: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    for part in ("line", "stock"):
        for r in (five.get(part) or {}).get("readings") or []:
            if isinstance(r, dict):
                keys.add(str(r.get("key") or ""))
    ctr = (five.get("counter") or {}).get("reading")
    if isinstance(ctr, dict):
        keys.add(str(ctr.get("key") or ""))
    return keys


# rule:etf.wide_line_leg(行业 ETF 作载体 · 三样核 + 必引 ETF 自己的读数)
def etf_wide_line_checks(
    conn: Any, *, code: str, input_data: Any, now: datetime, trace: dict[str, Any]
) -> None:
    """执行官盘中买行业 ETF(三只恐慌宽基另走 `_panic_index_etf_check`)的机械前提 · 不过 ⇒ DeskActError(DEC-341 · 三本账都可用).

    机器核三样(规则 `etf.wide_line_leg`):① 在映射表 `config/etf_line_map.yaml` ② 第 ① 行认的对象(原因词线 / 板块)就是它映射的那个
    (用户坚持没有五行 ⇒ 取映射的第一条线)③ 对象的读数那一拍新鲜(线 = 线表最新一拍 · 板块 = S0 板块强度榜最近一拍 ·
    与快核判本线线状态同一把尺 `desk_floors._tick_stale` · 超龄 = 读不到数 ⇒ 拒);五行买入另须引 ETF 自己的两条读数之一
    (`ETF_OWN_READING_KEYS`)。🪦 旧门「14:30 之后」「线封板 ≥10 家」「成员重合度」退成背景读数(`trace['etf_line']['old_rule']`)。"""
    from src.core.board_rules import is_etf_code

    if not is_etf_code(code):
        return
    emap, lines = etf_map_lines(code)
    boards = etf_map_boards(conn, emap, code)
    objects = [*lines, *boards]
    br = getattr(input_data, "basis_readings", None)
    five = br if (isinstance(br, dict) and isinstance(br.get("line"), dict)) else None
    said = str(((five or {}).get("line") or {}).get("line_key") or "").strip()
    if said and said not in objects:
        raise DeskActError(
            f"闸门 etf.wide_line_leg · {code} 映射的对象是 {' / '.join(objects) or '无'},第 ① 行认的是 {said} ⇒ 对不上"
        )
    lk = said or (lines[0] if lines else (boards[0] if boards else ""))
    trace["etf_line"] = {"line_key": lk, "objects": objects}
    if five is not None and not (_five_reading_keys(five) & ETF_OWN_READING_KEYS):
        raise DeskActError(
            f"闸门 etf.wide_line_leg · {code} 是行业 ETF —— 五行里必须引 ETF 自己的读数之一:"
            f"{' / '.join(sorted(ETF_OWN_READING_KEYS))}(5 分钟成交额 ÷ 20 日同时段 · 相对宽基强弱)"
        )
    hm = now.astimezone(_CN_TZ).strftime("%H:%M") if now.tzinfo else now.strftime("%H:%M")
    if lk.startswith("board:"):
        from src.db.desk_floors import s0_round_at

        at, _tops = s0_round_at(conn, now.date(), now)
        stale, age = _etf_tick_stale(at, now) if at is not None else (True, None)
        trace["etf_line"].update(
            {"tick_ts": str(at), "tick_age_min": age, "source": "s0_readings_5min"}
        )
        if stale:
            raise DeskActError(
                f"闸门 etf.wide_line_leg · {code} 映射的板块 {lk} 的读数(S0 板块强度榜)最近一拍 "
                f"{_etf_hm(at) if at is not None else '没有'} 已超龄(龄 {age if age is not None else '?'} 个连续竞价分钟 > "
                f"保鲜 {_etf_fresh_min():g} 分钟)⇒ 读不到此刻的板块强弱 ⇒ 不下"
            )
        return
    from src.db.desk_floors import line_tick_latest

    row = line_tick_latest(conn, now.date(), lk, now) if lk else None
    at = (row or {}).get("tick_ts")
    n_up = None if row is None else row.get("n_sealed")
    stale, age = _etf_tick_stale(at, now) if row is not None else (True, None)
    trace["etf_line"].update(
        {
            "tick_ts": str(at),
            "tick_age_min": age,
            "source": "line_tick_5min",
            # 背景读数(不是门):旧条件「线当日封板 ≥10 家 ∧ 14:30 之后」成没成立(规律记分卡逐笔记)
            "old_rule": {
                "n_sealed": n_up,
                "need": ETF_LINE_MIN_UP,
                "after": ETF_LINE_FROM_HHMM,
                "met": bool(
                    n_up is not None and int(n_up) >= ETF_LINE_MIN_UP and hm >= ETF_LINE_FROM_HHMM
                ),
            },
        }
    )
    if stale:
        raise DeskActError(
            f"闸门 etf.wide_line_leg · {code} 映射的线 {lk or '—'} 线表最新一拍 "
            f"{_etf_hm(at) if at is not None else '没有'} 已超龄(龄 {age if age is not None else '?'} 个连续竞价分钟 > "
            f"保鲜 {_etf_fresh_min():g} 分钟)⇒ 读不到此刻的对象读数 ⇒ 不下"
        )


#: 指令区间的方向(设计稿 §G · 11-09用户拍板 ⑤):买 = 一次 / 分两笔 · 卖 = 反抽卖 / 冲高卖
RANGE_DIRECTIONS_BUY: tuple[str, ...] = ("buy_once", "buy_split2")
RANGE_DIRECTIONS_SELL: tuple[str, ...] = ("sell_rebound", "sell_spike")
RANGE_DIRECTION_CN: dict[str, str] = {
    "buy_once": "一次买",
    "buy_split2": "分两笔买",
    "sell_rebound": "反抽卖",
    "sell_spike": "冲高卖",
}


# rule:desk.directive_price_range
def normalize_price_range(
    side: str, price: float | None, price_range: Any, direction: str | None
) -> tuple[float | None, dict[str, Any] | None]:
    """指令区间(纯函数 · 设计稿 §G)· 返 (落库 / 快核用的单价, 区间留痕 | None).

    没给区间 ⇒ (原 price, None)(旧单价写法照旧)。给了 ⇒ 核 0 < lo ≤ hi、方向与买卖同侧;**单价 = 限价那一端**:
    买 = 上沿(股数按上沿定 · 栏杆 / 涨跌停核上沿)· 卖 = 下沿(区间内都可卖 · 最低可接受价)。给了 price 又不等于那一端 ⇒ 拒。
    止损 / 证伪仍是一条线(不收区间)。"""
    if price_range is None:
        if direction:
            raise DeskActError("range_direction 只配 price_range 一起用(单价指令不写方向)")
        return price, None
    try:
        lo, hi = (float(x) for x in price_range)
    except (TypeError, ValueError) as e:
        raise DeskActError(f"price_range 须是 [下沿, 上沿] 两个数(收到 {price_range!r})") from e
    if not (0 < lo <= hi):
        raise DeskActError(f"price_range 须 0 < 下沿 ≤ 上沿(收到 [{lo}, {hi}])")
    allowed = RANGE_DIRECTIONS_BUY if side == "buy" else RANGE_DIRECTIONS_SELL
    d = str(direction or "").strip() or allowed[0]
    if d not in allowed:
        raise DeskActError(
            f"{'买入' if side == 'buy' else '卖出'}区间的方向只认 {list(allowed)}(收到 {direction!r})"
        )
    limit = hi if side == "buy" else lo
    if price is not None and abs(float(price) - limit) > 1e-6:
        raise DeskActError(
            f"price={price} 与区间 [{lo}, {hi}] 的限价端 {limit} 不一致(买 = 上沿 · 卖 = 下沿)—— 给区间时 price 可不填"
        )
    return limit, {"lo": lo, "hi": hi, "direction": d, "direction_cn": RANGE_DIRECTION_CN[d]}


def directive_range(price_trace: Any) -> dict[str, Any] | None:
    """指令账 `price_trace.range`(纯函数)· 单价指令 ⇒ None."""
    r = (price_trace or {}).get("range") if isinstance(price_trace, dict) else None
    if isinstance(r, dict) and r.get("lo") is not None and r.get("hi") is not None:
        return r
    return None


# rule:desk.directive_price_range(段 C 照做打分)
def range_follow_deviation(
    side: str, fill_price: float | None, rng: dict[str, Any] | None, ref: float | None = None
) -> float | None:
    """成交价对指令的偏离 %(纯函数 · 设计稿 §G「区间内成交 = 照做不记偏离 · 区间外按最近一端算」).

    有区间:在 [lo, hi] 内 ⇒ 0.0;在外 ⇒ (成交 ÷ 最近一端 − 1) × 100(正 = 成交高于区间)。没区间 ⇒ 按单价 `ref` 算(旧口径)。
    成交价 / 价缺 ⇒ None。`side` 只为调用方对称留着(偏离的好坏由读者按买卖方向读:买高了 / 卖低了是吃亏)。"""
    _ = side
    if fill_price is None:
        return None
    f = float(fill_price)
    if rng:
        lo, hi = float(rng["lo"]), float(rng["hi"])
        if lo - 1e-9 <= f <= hi + 1e-9:
            return 0.0
        end = hi if f > hi else lo
        return (f / end - 1.0) * 100.0
    if ref is None or float(ref) <= 0:
        return None
    return (f / float(ref) - 1.0) * 100.0


_CLAUSE_TIME = re.compile(r"^\s*(\d{1,2})[:\uff1a](\d{2})(?!\s*前)")


def clause_time_not_reached(text: str | None, now: datetime) -> str | None:
    """条款以「HH:MM」开头且现在还没到 ⇒ 返那个时刻(纯函数 · DEC-286 ④ · 2026-10-13用户拍板(略)).

    600851 剧本 `abandon[2]`「10:00 距早盘高点回落 >6%」被 09:32 提前用来撤单,09:47 涨停(执行官事后自认用早了)。
    只认**开头**的时刻(「10:00 距早盘高点…」= 到点才核);「电网同波 … 10:00 前翻绿」这类「之前」型不受影响
    (时刻不在开头 · 或紧跟「前」)。
    """
    m = _CLAUSE_TIME.match(str(text or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    due = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    return f"{h:02d}:{mi:02d}" if now < due else None


def playbook_ref_options(playbook: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for k, v in (playbook or {}).items():
        if k in _PLAYBOOK_META_KEYS:
            continue
        if v is None or (isinstance(v, str) and not v.strip()):
            continue  # W1-E 评审 H1:值空的键不列(与 resolve_playbook_ref 同口径)
        if isinstance(v, dict):
            out += [f"{k}.{s}" for s in v]
        elif isinstance(v, list) and k != "buy_zone":
            out += [f"{k}[{i}]" for i in range(len(v))]
        else:
            out.append(k)
    return out


#: 🔴 DEC-341 · 盘中买入挂父决策 / 引条款(playbook_clause)那一路退了 ⇒ 拒收指路(写口 prefill 与闸门 21 同一句)
PLAYBOOK_BUY_RETIRED_MSG = (
    "盘中买入(新开与加仓 · 含恐慌日的宽基)一律 reason_class='desk_entry'(五行 · 不挂父决策 · 不引剧本条款);"
    "恐慌日的宽基 = 逆向账五行买入 book='contra' + book_basis={kind:'panic_grid'} + entry_class='panic_index_etf'"
    "(作战计划 panic_legs 那条父决策不再要 · DEC-341);playbook_clause 只给持仓剧本的卖出与做T 两腿"
)


# rule:bench.buy_ready(DEC-338 退场:梯队父从条件剧本继承那一支已删 · 执行点留给文本主包删)
def prefill_from_parent(
    conn: Any,
    *,
    task_id: str | None,
    reason_class: str | None,
    parent_decision_id: str | None,
    playbook_ref: str | None,
    fields: dict[str, Any],
    now: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """K6:盘中 `playbook_clause` 指令 ⇒ 缺的五件套 / 兑现窗 / 依据 / 段位从夜里那条父决策继承.

    DEC-341 起 `playbook_clause` 只剩一种父:持仓剧本(卖出 / 做T 两腿 · 剧本按行为表二回退取)。买入(新开与加仓 · 含恐慌日的宽基)
    一律 `reason_class='desk_entry'`(五行 · 不挂父决策)⇒ 这里拒并指路(`PLAYBOOK_BUY_RETIRED_MSG`)。
    返 (补齐后的参数, desk_context)· 父找不到 ⇒ DeskActError(指路)。
    """
    if task_id not in INTRADAY_TASKS or reason_class != PLAYBOOK_CLAUSE:
        return fields, None
    n = now or now_cn()
    if not parent_decision_id:
        raise DeskActError(
            "盘中指令 reason_class='playbook_clause' 必带 parent_decision_id(持仓那条段 A 决策)"
            "—— 指令要挂回夜里那一条,才能继承五件套并被段 C 复盘"
        )
    # 🔴 DEC-288 ①(2026-10-14):做T 由执行官盘中按实时读数自定,夜里不再写 `can_t` ⇒ 做T 腿(`t_isolated`)不要求点出剧本条款,
    #    挂回持仓那条段 A 决策即可(买腿 / 卖腿都挂);底线由快核守(T+1 · t_buy_first · t_exit_holding)
    _t_leg = bool(fields.get("t_isolated"))
    _action = str(fields.get("action") or "")
    if _t_leg and not str(playbook_ref or "").strip():
        playbook_ref = T_PLAYBOOK_REF
    if not str(playbook_ref or "").strip():
        raise DeskActError(
            "盘中指令必带 playbook_ref(触发了剧本哪一条:持仓剧本的 stop / falsification / sell_plan[i] / auction.*)"
        )
    if _action in _BUY_ACTIONS and not _t_leg:
        # 🔴 DEC-341:恐慌腿那一支(父 = 当日计划 panic_legs 那条)退了 —— 盘中买入一律 desk_entry(五行 · 不挂父决策);
        #    恐慌日的宽基 = 逆向账五行买入(book='contra' · book_basis={kind:'panic_grid'} · entry_class='panic_index_etf')
        raise DeskActError(PLAYBOOK_BUY_RETIRED_MSG)
    else:
        from src.db.desk_floors import HOLDING_SCRIPT_LOOKBACK_TD

        item = holding_script_for_parent(conn, str(parent_decision_id), n.date())
        if item is None:
            raise DeskActError(
                f"parent_decision_id {str(parent_decision_id)[:8]} 读不到持仓剧本(近 {HOLDING_SCRIPT_LOOKBACK_TD} 个交易日的作战计划里"
                "都没有这只)⇒ 卖出改 reason_class='reading_shift'(带时间戳读数);做T 挂持仓那条段 A 决策"
            )
    parent = _one(
        conn,
        "SELECT decision_id::text AS decision_id, stock_code, confidence, reasons, falsification, source_chain, "
        "realize_window_td, realize_basis, cycle_phase, direction_key, stop_loss_trigger, "
        "target_position_pct, update_log FROM decisions WHERE decision_id::text = %s",
        (str(item.get("decision_id")),),
    )
    if parent is None:
        raise DeskActError(
            f"父决策 {str(item.get('decision_id'))[:8]} 读不到(作战计划与决策表不一致)"
        )
    # 五件套里 citations / training_data_pct 住 source_chain(P0-1 · 非列);段位依据住 update_log 审计行
    _sc = parent.get("source_chain") or {}
    if isinstance(_sc, str):
        try:
            _sc = json.loads(_sc)
        except ValueError:
            _sc = {}
    parent["citations"] = (_sc or {}).get("citations")
    parent["training_data_pct"] = (_sc or {}).get("training_data_pct")
    if fields.get("stock_code") and str(fields["stock_code"]) != str(parent.get("stock_code")):
        raise DeskActError(
            f"指令票 {fields.get('stock_code')} 与父决策 {parent.get('stock_code')} 不是同一只(K6 只继承同一只的五件套)"
        )
    out = dict(fields)
    out["stock_code"] = out.get("stock_code") or parent.get("stock_code")
    for col in _INHERIT_COLS:
        if out.get(col) is None and parent.get(col) is not None:
            v = parent[col]
            out[col] = (
                float(v)
                if col in ("training_data_pct", "stop_loss_trigger") and v is not None
                else v
            )
    pb = item.get("playbook") or {}
    # 合入前复核 P1-7:playbook_ref 必须是该只剧本里真有的条款(形状卡写了「写口核它在剧本里」)
    if not _t_leg and pb and not resolve_playbook_ref(pb, str(playbook_ref)):
        raise DeskActError(
            f"playbook_ref={playbook_ref!r} 不在该只剧本里 ⇒ 点不出剧本条款(K6 · 换成该只剧本里真有的条款)· "
            f"可用:{' / '.join(playbook_ref_options(pb)[:24])}"
        )
    if fields.get("t_isolated"):
        # 合入前复核 P2:做T 腿不进兑现窗口 / 依据(做T 隔离契约拒收这两格)
        for _k in ("realize_window_td", "realize_basis"):
            if fields.get(_k) is None:
                out.pop(_k, None)
    if out.get("stop_loss_trigger") is None and pb.get("stop") is not None:
        out["stop_loss_trigger"] = float(pb["stop"])
    if out.get("cycle_phase_basis") is None:
        for e in parent.get("update_log") or []:
            if (
                isinstance(e, dict)
                and e.get("audit") == "dec218_cycle_phase_basis"
                and e.get("basis")
            ):
                # DEC-313:父决策若是 10-29 前写的,依据里可能有「方向拉升早段」一类旧句 —— 继承时滤掉
                #   (票级依据引方向级段位写口一律拒收;不滤 ⇒ 执行官没写过的句子让整条指令被拒)
                out["cycle_phase_basis"] = [
                    str(x) for x in e["basis"] if not cites_direction_phase(str(x))
                ][:5] or None
                break
    if (
        out.get("cycle_phase") == "unknown"
        and parent.get("cycle_phase") == "unknown"
        and out.get("unknown_kind") is None
    ):
        _uk = [
            e
            for e in (parent.get("update_log") or [])
            if isinstance(e, dict) and e.get("audit") == "dec243_unknown_kind" and e.get("kind")
        ]
        if _uk:
            _last = max(_uk, key=lambda e: str(e.get("at") or ""))
            out["unknown_kind"] = str(_last["kind"])
            if out.get("unknown_gap_sources") is None and _last.get("gap_sources"):
                out["unknown_gap_sources"] = [str(x) for x in _last["gap_sources"]]
    if (
        out.get("cycle_phase") == "distribute"
        and parent.get("cycle_phase") == "distribute"
        and out.get("distribute_signal") is None
    ):
        _ds = [
            e
            for e in (parent.get("update_log") or [])
            if isinstance(e, dict)
            and e.get("audit") == "dec253_distribute_signal"
            and e.get("signal")
        ]
        if _ds:
            out["distribute_signal"] = str(max(_ds, key=lambda e: str(e.get("at") or ""))["signal"])
    # reasons:本条只给「触发了剧本哪一条 + 读数 + 时点」(≥1 条);不足 3 条用父理由补齐(≤5)
    own = [str(r) for r in (fields.get("reasons") or []) if str(r).strip()]
    if not own:
        raise DeskActError(
            "盘中指令 reasons 至少 1 条:触发了剧本哪一条 + 读数 + 时点(K6 · 其余五件套从父清单项继承)"
        )
    # 前缀只由写口加一次:执行官会照往日卡面自己写「【剧本 X · HH:MM】」,写口再加一遍 ⇒ 卡面重复
    # (10-16 起 7 条同形 · 10-16 09:28 / 09:29 两个时刻并排)⇒ 先剥掉开头已有的同形前缀
    first = _PLAYBOOK_HEAD_RE.sub("", own[0]).strip() or own[0]
    head = [f"【剧本 {playbook_ref} · {n:%H:%M}】{first}"[:300], *own[1:]]
    parent_reasons = [str(r) for r in (parent.get("reasons") or []) if str(r).strip()]
    merged = head[:5]
    for r in parent_reasons:
        if len(merged) >= 3:
            break
        merged.append("(继承夜里那条)" + r[:280])
    out["reasons"] = merged[:5]
    ctx = {
        "item": {k: v for k, v in item.items() if k != "_plan"},
        "plan_date": str(n.date()),
        "parent": {
            "decision_id": parent["decision_id"],
            "target_position_pct": parent.get("target_position_pct"),
        },
        "playbook_ref": playbook_ref,
        "inherited": [
            c
            for c in (*_INHERIT_COLS, "unknown_kind", "distribute_signal")
            if fields.get(c) is None and out.get(c) is not None
        ],
    }
    return out, ctx


# ── 指令依据类(DEC-287 D-1 · 写口核)──────────────────────────────────

_SQL_POSITION_FLOOR = """
SELECT stop_price, mechanical_checks->'exit_structure'->'stop_floor' AS sf
  FROM trigger_ledger
 WHERE code = %s AND arm_side = 'sell' AND status = 'armed'
   AND mechanical_checks->'exit_structure'->>'role' = 'stop'
   AND (mechanical_checks->'exit_structure') ? 'stop_floor'
 ORDER BY armed_at DESC
 LIMIT 1
"""


def position_floor(conn: Any, code: str) -> dict[str, Any] | None:
    """本仓止损腿上的 DEC-291 下限留痕 `{new_stop, court_stop, entry, …}` · 没有 ⇒ None(DEC-308 ①)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_POSITION_FLOOR, (code,))
        row = cur.fetchone()
    if not row or not isinstance(row.get("sf"), dict):
        return None
    sf = dict(row["sf"])
    if sf.get("new_stop") is None and row.get("stop_price") is not None:
        sf["new_stop"] = float(row["stop_price"])
    return sf


def narrow_exit_note(value: float, floor: dict[str, Any] | None) -> str | None:
    """纯函数:价位落在「下限 < 价 < 入场」之间 ⇒ 拒收说明(只算读数);否则 None(DEC-308 ①)."""
    if not floor:
        return None
    try:
        f = float(floor["new_stop"])
        e = float(floor["entry"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < f < e):
        return None
    if f + max(0.01, f * 0.001) < float(value) < e:
        return (
            f"DEC-308 ① · 价位 {value} 比本仓 DEC-291 下限 {f} 更窄(入场 {e} · 庭原止损 {floor.get('court_stop')})"
            " ⇒ 只算读数,不作硬条款(仓位、止损腿都按下限);要卖照样能卖 —— 改 basis_kind='discretion' 写四样读数 + "
            "`basis_readings.intent`(强手成本带被跌破 · 大单持续净卖 · 派发签名 ⇒ 多减 / 走 · DEC-303 B6)"
        )
    return None


# rule:sell.discipline_defaults
def judge_hard_condition(
    cond: Any, *, ref: str, playbook: dict[str, Any] | None, now: datetime | None = None
) -> dict[str, Any]:
    """止损 / 证伪的条件语言机器求值(纯函数 · L-3)· 返归一后的条件 · 不成立 / 形状错 ⇒ DeskActError.

    形状 `{op: below|above|close_below|close_above, value: 条款值, observed: 盘中读数, at: 'HH:MM'}`;
    `ref='stop'` 时 value 须与剧本 `stop` 一致(剧本有数就不许改口);`falsification` 的阈值由执行官按剧本证伪句给出。
    条件必须**已成立**(observed op value 为真)—— 没成立就不是硬条款触发,改走 discretion 并写四样读数。
    """
    if not isinstance(cond, dict):
        raise DeskActError(
            f"basis_kind='hard_clause' 引 {ref} 必带 hard_condition={{op, value, observed, at}}(止损 / 证伪的条件语言机器核 · DEC-287 L-3)"
        )
    op = str(cond.get("op") or "").strip()
    if op not in HARD_OPS:
        raise DeskActError(f"hard_condition.op 须 ∈ {sorted(HARD_OPS)}(收到 {op!r})")
    if (
        op.startswith("close_")
        and now is not None
        and now.strftime("%H:%M") < CLOSE_CLAUSE_EARLIEST_HHMM
    ):
        raise DeskActError(
            f"hard_condition.op={op} 是收盘价型条款,{CLOSE_CLAUSE_EARLIEST_HHMM} 前没有收盘价(现在 {now:%H:%M})⇒ 不许当硬条款;"
            "盘中要卖按 D-7 读四样裁量(basis_kind='discretion')"
        )
    raw_v, raw_o = cond.get("value"), cond.get("observed")
    try:
        if raw_v is None or raw_o is None:
            raise ValueError("缺")
        value = float(raw_v)
        observed = float(raw_o)
    except (TypeError, ValueError):
        raise DeskActError(
            f"hard_condition.value / observed 须是数字(收到 {cond.get('value')!r} / {cond.get('observed')!r})"
        ) from None
    at = str(cond.get("at") or "").strip()
    if len(at) == 4 and at[1] == ":":
        at = "0" + at
    if not _HHMM_RE.match(at):
        raise DeskActError(f"hard_condition.at 须是读数时点 HH:MM(收到 {at!r})")
    if ref == "stop" and isinstance(playbook, dict) and playbook.get("stop") is not None:
        try:
            pb_stop = float(playbook["stop"])
        except (TypeError, ValueError):
            pb_stop = None
        if pb_stop is not None and abs(value - pb_stop) > max(0.01, abs(pb_stop) * 0.001):
            raise DeskActError(
                f"hard_condition.value {value} 与剧本 stop {pb_stop} 不一致 —— 止损线以剧本为准,不许在指令里改口"
            )
    if not HARD_OPS[op](observed, value):
        raise DeskActError(
            f"硬条款 {ref} 条件未成立:observed {observed} {op} {value} 为假 ⇒ 不是硬条款触发;"
            "按盘面裁的改 basis_kind='discretion' 并写四样读数"
        )
    return {"op": op, "value": value, "observed": observed, "at": at}


# ══ DEC-338 · 买入五行(`reason_class='desk_entry'` · W0-SPEC §1.7)═══════════════════════════════════════
#: 首封三选一(`entry_class='first_seal'` 时必填)· 选 `hard_catalyst` 必带硬事实表里的一行 id
FIRST_SEAL_KINDS: frozenset[str] = frozenset({"emotion", "one_day_hot_money", "hard_catalyst"})
#: 硬催化认哪几类硬事实(W0-SPEC §1.10「后四类与 restructuring 的正面行就是硬催化」· 负面行不算)
CATALYST_FACT_KINDS: tuple[str, ...] = (
    "restructuring",
    "major_contract",
    "earnings_preannounce",
    "control_transfer",
)
#: 第 ① 行「谁在推」认的四类对象(规则 `desk.who_is_pushing` · W0-SPEC §4.0):`reason:<词>` 原因词线 · `cluster:<簇码>` 题材簇 ·
#:   `board:<板块>` 板块 · `event:<硬事实记录 id>` 单票事件(`event:research_leg:<腿 id>` 研究观察腿)
LINE_KEY_KINDS: tuple[str, ...] = ("reason", "cluster", "board", "event")
#: 第 ② 行这只票在对象里的角色 = 路 A 的新闭集(🔴 全盘复盘 12-03 B-4 · C2 · #1400):龙头 · 前排 · 中军 · 跟风 · `unknown`
#:   (`member_facts.ROLES_CLOSED` 同一份 · 单测钉)—— `elastic` / `catch_up` 退出角色:弹性是读数 `elastic_tags`,补涨是入场类别 ⑪
STOCK_ROLES: frozenset[str] = frozenset({"leader", "front", "core", "follower", "unknown"})
#: 退出角色的旧值 ⇒ 写口拒并提示新写法(退役说法由主会话登 · 回执 WO-B 登记原文)
RETIRED_STOCK_ROLES: dict[str, str] = {
    "elastic": "「弹性」不再是角色 —— 它是读数 `elastic_tags`(20cm · 小市值 · 自身 ATR 百分位 · 成员表 / 票卡那一列 · 只印);角色按它在对象里的位置写 leader / front / core / follower / unknown",
    "catch_up": "「补涨」不再是角色 —— 它是入场类别 ⑪(写在 `entry_class`);角色按它在对象里的位置写 leader / front / core / follower / unknown",
}


def stock_role_problems(role: Any) -> list[str]:
    """第 ② 行 `stock.role` 的问题(纯函数 · B-4)⇒ [] 合法 · 退役旧值给新写法一句 · 其余报闭集."""
    if role in STOCK_ROLES:
        return []
    if role in RETIRED_STOCK_ROLES:
        return [f"第 ② 行 stock.role={role!r} 已退出角色闭集:{RETIRED_STOCK_ROLES[str(role)]}"]
    return [f"第 ② 行 stock.role ∈ {sorted(STOCK_ROLES)}(收到 {role!r})"]


#: 第 ② 行 `stock.fit`(这只票的类型〔市值段 · 谁在推 · 位置〕和今天的打法表配不配 · 必答读数 · 不是闸)最少几字
STOCK_FIT_MIN_CHARS = 6
#: 第 ④ 行止损锚 `risk.stop_anchor.kind`:结构止损放在哪一种结构位(W0-SPEC §4.0 · 规则 `desk.stop_anchor_strong_cost`)
#: 🔴 全盘复盘 M016(设计稿第 4 层 5.3 · DEC-342):补点火位 `ignition` · 均线 `ma5` / `ma10` / `ma20` · 分时均价 `vwap` ——
#:   读法卡里首板后回踩 / 龙头二波的「错了在哪认」是点火位、趋势回踩是回踩的那条均线、承接是分时均价,原先只能写 `support_low` /
#:   `other`,机器不知道锚在哪个价(这几种取价与读不到怎么报见 `STOP_ANCHOR_PRICED` · `stop_anchor_price`)
STOP_ANCHOR_KINDS: frozenset[str] = frozenset(
    {
        "support_low",
        "breakout_level",
        "day_low",
        "event_day_low",
        "strong_cost",
        "ignition",
        "ma5",
        "ma10",
        "ma20",
        "vwap",
        "other",
    }
)
#: 机器取得到锚价的几种锚 → 怎么取(M016 · 回执印「锚价 · 截点 · 结构止损在锚下多少」· 必答读数 · 不改写止损 · 不拦;
#:   取不到照印「读不到 · 为什么」)。其余几种锚的价由执行官看就绪包博弈价位自己定,机器不取价
STOP_ANCHOR_PRICED: dict[str, str] = {
    "ignition": "点火位 = 点火日收盘(`ignition.entry_context` · 与 distance.ignition_td 同一个函数)· 点火后除过权按前复权折到今天的价",
    "ma5": "5 日均线 = 截至上一交易日收盘的前复权 5 日收盘均值(ETF 读原价日线)",
    "ma10": "10 日均线 = 截至上一交易日收盘的前复权 10 日收盘均值(ETF 读原价日线)",
    "ma20": "20 日均线 = 截至上一交易日收盘的前复权 20 日收盘均值(ETF 读原价日线)",
    "vwap": "分时均价 = 今天分钟盯盘最近一拍(不晚于此刻)这只票的 `vwap`",
}
#: 止损锚倍数 `atr_multiple` = 申报价到结构止损的宽度% ÷ ATR20%;他写的与机器真值差超过本值 ⇒ 拒并回真值(两位小数的读数误差量级)
STOP_ANCHOR_ATR_TOL = 0.1
#: 真值窄于本值倍日波幅 ⇒ 必带 `risk.stop_note` 一句为什么(🔴 全盘复盘 12-03 B-8:0.5 → 1.5 · 判据五件见回执 WO-B)
#:   ① 定义:结构止损离申报价的宽度 ÷ ATR20 < 本值 ⇒ 第 ④ 行必写一句为什么(必答读数 · 不改写止损、不拦宽度本身)
#:   ② 口径:宽度 = (申报价 − 结构止损) ÷ 申报价 · ATR20 = 前复权日线 20 日真实波幅均值(`volatility.atr_pct`)
#:   ③ 初值来源:内部报告 `docs/audits/RESULT-2026-10-16-stop-floor-atr-k.md` §3 —— 系统三买法合并 H=10 最终赢家不利偏移
#:      p90 收盘口径 1.49 ATR(取整 1.5);1.5 以内的止损在收盘口径先扫掉约 11.1% 的最终赢家(§4 表)· 修前 0.5 来自 W0-SPEC §4.0
#:   ④ 修正触发:报告同法重算的赢家 MAE p90(收盘口径)离开 [1.25, 1.75] ⇒ 复审(只换数不换规则)
#:   ⑤ B 类(行为门槛 · 不是程序底线)
STOP_ANCHOR_NARROW_ATR = 1.5
#: 结构止损宽度(ATR 倍数)⇒ 持有 10 日先扫掉多少最终赢家(收盘口径 % · 盘中口径 %)· 出处 `RESULT-2026-10-16-stop-floor-atr-k.md`
#:   §4 表(①②③ 合并 · 51,641 笔 · 2024-02 ~ 2026-09 · 前复权)· 只是必答读数(回执印 · 不改写 · 不拦)· 表间线性插值,表外印「≥ / ≤」
STOP_SWEEP_WINNERS_TABLE: tuple[tuple[float, float, float], ...] = (
    (1.0, 22.2, 35.9),
    (1.5, 11.1, 18.6),
    (2.0, 5.2, 9.1),
    (2.5, 2.4, 4.4),
    (3.0, 1.2, 2.0),
    (4.0, 0.3, 0.5),
)
STOP_SWEEP_SOURCE = "docs/audits/RESULT-2026-10-16-stop-floor-atr-k.md §4(①②③ 合并 · 持有 10 日)"


def stop_sweep_winners(k: float | None) -> dict[str, Any] | None:
    """结构止损宽 `k` 个 ATR ⇒ 持有 10 日先扫掉的最终赢家比例(纯函数 · B-8 必答读数)⇒ {k, close_pct, intraday_pct, bound, line}.

    `bound` ∈ exact(表上一格)/ interp(两格之间线性插值)/ at_least(比表最窄一格还窄 ⇒ 至少表首格)/ at_most(比最宽还宽)。"""
    if k is None or not k > 0:
        return None
    t = STOP_SWEEP_WINNERS_TABLE
    if k < t[0][0]:
        c, i, bound = t[0][1], t[0][2], "at_least"
    elif k > t[-1][0]:
        c, i, bound = t[-1][1], t[-1][2], "at_most"
    else:
        c = i = 0.0
        bound = "interp"
        for (k0, c0, i0), (k1, c1, i1) in zip(t, t[1:], strict=False):
            if abs(k - k0) < 1e-9:
                c, i, bound = c0, i0, "exact"
                break
            if k0 < k < k1:
                w = (k - k0) / (k1 - k0)
                c, i = c0 + w * (c1 - c0), i0 + w * (i1 - i0)
                break
        else:
            c, i, bound = t[-1][1], t[-1][2], "exact"
    word = {"at_least": "至少约", "at_most": "至多约"}.get(bound, "约")
    return {
        "k": round(float(k), 2),
        "close_pct": round(c, 1),
        "intraday_pct": round(i, 1),
        "bound": bound,
        "line": f"按内部报告 {STOP_SWEEP_SOURCE},这个宽度({k:.2f} ATR)在持有 10 日的样本里{word}先扫掉 "
        f"{c:.1f}%(收盘口径)/ {i:.1f}%(盘中口径)的最终赢家 · 必答读数 · 不改写、不拦",
    }


#: `risk.stop_note` 最少几字
STOP_NOTE_MIN_CHARS = 8
#: 把握档 `risk.conviction`(规则 `desk.conviction_tiers` · 只是说法 · 机器不据它算任何上限 · 进记分分组)
CONVICTION_TIERS: tuple[str, ...] = ("probe", "confirm", "full")
#: 上午买入多一问 `risk.hold_today`:这个时段(含两端)发出的买入必答「今天卖不了,靠什么扛到收盘」
HOLD_TODAY_WINDOW: tuple[str, str] = ("09:30", "11:30")
#: `risk.hold_today` 最少几字(且含数字或时点)
HOLD_TODAY_MIN_CHARS = 12
#: 🔴 12-03 B-14 · 板块派发确认的必答读数(用户12-03 17:44 · 规则 `phase.line_state` · `gates.default_block_overridable` 只管题材簇
#:   与原因词线):这笔买入牵涉到的对象里最严的那个是板块派发确认(`desk_floors.object_state_strict`)⇒ 五行第 ① 行必带
#:   `line.distribution_ack = {object_key: 'board:<名>', why}` —— object_key 点名那块板 · why 一句「已判派发确认 · 为什么还买」
#:   (≥ 字数 · 带数字或时点 = 引一条当下读数 · 与 `risk.hold_today` 同一把尺);少了 / 写错按缺项拒(B-13 同一个收集器)· 不拦买入本身
BOARD_DISTRIBUTION_ACK_FIELD = "distribution_ack"
BOARD_DISTRIBUTION_ACK_MIN_CHARS = HOLD_TODAY_MIN_CHARS
#: 结构止损的口径(顶层 `stop_basis` · 规则 `stop.two_kinds` · 主稿 L199):`hold_15m` 跌破后 15 分钟没收回(缺省)· `close` 收盘在其下;
#:   🔴 不收 `touch`(盘中一碰)—— 结构止损不按盘中一碰认,一碰就走的是机器挂的灾难止损(腿引擎照旧认得 touch · 账本里的历史腿要用)
#:   与迁移 0345 `ck_desk_directives_stop_basis` 同一份 · 落 `desk_directives.stop_basis`(成交钩子挂结构止损腿时读)
STOP_BASES: tuple[str, ...] = ("hold_15m", "close")
#: 传了 `touch` 的拒单提示(写口原文)
STOP_BASIS_TOUCH_REJECT = "结构止损不按盘中一碰认;一碰就走的是机器挂的灾难止损 ⇒ stop_basis 写 hold_15m(缺省 · 跌破后 15 分钟没收回)或 close(收盘在其下)"
STOP_BASIS_DEFAULT = "hold_15m"
#: 第 ② 行的段位(哲学层第 7 条段位必答 · 票级)
STOCK_PHASES: frozenset[str] = frozenset({"accumulate", "early_markup", "distribute", "unknown"})
#: 半路(`breakout_midway`)第 ① / ② 行必须有的两类读数之一:线内近 15 分钟新增封板 · 本票突破形态
MIDWAY_KEYS: frozenset[str] = frozenset({"line.n_new_sealed_15m", "stock.form_breakout"})
#: `risk.size_note`「用上限的几成 + 为什么」最少几字(`len()` 口径 · 「试错仓:用上限的四成」= 10 字)
SIZE_NOTE_MIN_CHARS = 6
_FIVE_PARTS: tuple[tuple[str, str], ...] = (
    ("line", "第 ① 行 line"),
    ("stock", "第 ② 行 stock"),
    ("risk", "第 ④ 行 risk"),
    ("counter", "第 ⑤ 行 counter"),
    ("distance", "distance"),
)

#: 五行每一格的正确写法一句(🔴 12-03 B-13 · 拒收时随缺项一并返回 · `five_fix_of` 先找全名、再去掉下标、再找第一段)
FIVE_LINE_FIX: dict[str, str] = {
    "basis_readings": "basis_readings={book, entry_class, line, stock, risk, counter, distance, gaps?, confidence?}",
    "entry_class": "entry_class='<入场类别闭集里的一个键>'(如 'breakout_midway' · 'first_seal')",
    "book": "book='trend' | 'contra' | 'event'(逆向 / 事件另带 book_basis={kind, …} 引那一条事实)",
    "book_basis": "book_basis={kind: '<依据种类>', …}(逆向引大跌 / 恐慌读数 · 事件引催化或硬事实记录)",
    "line": "line={line_key: 'reason:<词>', readings: [{key, v, as_of: 'HH:MM', stance: 'support' | 'against'}]}",
    "line.line_key": "line.line_key='reason:<原因词>'(或 cluster:<簇码> / board:<板块> / event:<硬事实 id>)",
    "line.readings": "line.readings=[{key: 'line.n_sealed', v: 5, as_of: '10:05', stance: 'support'}](键在读数字典里)",
    "line.distribution_ack": "line.distribution_ack={object_key: 'board:<板块>', why: '已判派发确认 · 为什么还买(≥12 字 · 带数字或时点 · "
    "如「板块 2 日破 5 日线但成员中位 10:05 回到 +1.2% · 本票站回分时均价」)'}(所认板块派发确认时必填 · 不拦)",
    "stock": "stock={role, cycle_phase, fit, readings: [{key, v, as_of, stance}]}",
    "stock.role": f"stock.role ∈ {sorted(STOCK_ROLES)}",
    "stock.cycle_phase": f"stock.cycle_phase ∈ {sorted(STOCK_PHASES)}",
    "stock.fit": "stock.fit='小盘弹性票 · 线内前排 · 与今天的打法表配'(市值段 · 谁在推 · 位置 一句)",
    "stock.readings": "stock.readings=[{key: 'stock.drawdown_from_high_pct', v: 1.2, as_of: '10:05', stance: 'support'}]",
    "risk": "risk={driver, window_td, size_note, stop_anchor: {kind, atr_multiple}, conviction, hold_today?(上午买入), stop_note?}",
    "risk.driver": "risk.driver='limit_relay'(谁来推)",
    "risk.window_td": "risk.window_td=3(兑现窗 · 交易日整数)",
    "risk.size_note": "risk.size_note='试错仓:用上限的四成,线刚成形'(用机器上限的几成 + 为什么)",
    "risk.stop_anchor": f"risk.stop_anchor={{kind ∈ {sorted(STOP_ANCHOR_KINDS)}, atr_multiple: (申报价 − 结构止损) ÷ 申报价 × 100 ÷ ATR20%}}",
    "risk.stop_note": "risk.stop_note='止损放在今日低点下方 · 配套小仓'(一句为什么)",
    "risk.conviction": f"risk.conviction ∈ {list(CONVICTION_TIERS)}(只是说法)",
    "risk.hold_today": "risk.hold_today='10:05 均价 9.82 上方承接 · 破 9.6 减半'(≥12 字带数字或时点)",
    "counter": "counter={reading: {key: 'line.n_broken', v: 2, as_of: '10:05'}, note?}",
    "counter.reading": "counter.reading={key: 'line.n_broken', v: 2, as_of: '10:05'}(反方要一条读数)",
    "distance": "distance={vs_vwap_pct: 1.8, vs_prev_close_pct: 5.3, vs_ignition_pct: 3.1, ignition_td: 2}(数不出写 null 并在 gaps 写缺位)",
    "first_seal": f"first_seal={{kind ∈ {sorted(FIRST_SEAL_KINDS)}, hard_fact_id: <硬事实表 id>(hard_catalyst 必带)}}",
    "gaps": "gaps=[{missing: '<缺的键>', instead: '<改读的键>'}]",
    "confidence": "confidence=6(1-10 整数 · 也可写顶层 confidence)",
    "flag_answers": "flag_answers=[{flag_id, answer: 'clear' | 'hit', source: '出处 · 日期'}] 或 [{flag_id, note: '一句怎么看'}]",
}
_IDX_RE = re.compile(r"\[\d+\]")


def five_fix_of(field: str) -> str:
    """五行某一格的正确写法一句(纯函数)· 全名 → 去下标 → 第一段 · 都没有 ⇒ 空串."""
    f = str(field or "")
    for k in (f, _IDX_RE.sub("", f), _IDX_RE.sub("", f).split(".", 1)[0]):
        if k in FIVE_LINE_FIX:
            return FIVE_LINE_FIX[k]
    return ""


def _five_item(field: str, why: str) -> dict[str, str]:
    from src.db.desk_rejections import shape_item

    return shape_item(field, why, five_fix_of(field))


def _stop_anchor_field(why: str) -> str:
    if "stop_note" in why:
        return "risk.stop_note"
    if "必填" in why:
        return "risk.stop_anchor"
    if ".kind" in why:
        return "risk.stop_anchor.kind"
    return "risk.stop_anchor.atr_multiple"


_FLAG_FIELD_RE = re.compile(r"flag_answers(?:\[\d+\](?:\.\w+)?)?")


# rule:desk.entry_classes
def entry_classes() -> frozenset[str]:
    """入场类别闭集(十五类 · 与迁移 0341 的 CHECK 同一份 · 唯一一份在机会账模块)."""
    from src.fetch.opportunity_ledger import ENTRY_CLASSES

    return ENTRY_CLASSES


def _reading_problems(r: Any, where: str, *, need_stance: bool = True) -> list[str]:
    if not isinstance(r, dict):
        return [f"{where} 一条读数不是 {{key, v, as_of, stance}}"]
    out: list[str] = []
    if not str(r.get("key") or "").strip():
        out.append(f"{where} 读数缺 key(读数字典的键)")
    if "v" not in r:
        out.append(f"{where} 读数 {r.get('key')} 缺 v(他写的值 · 数不出写 null 并在 gaps 里写缺位)")
    if not re.match(r"^\s*\d{1,2}:\d{2}\s*$", str(r.get("as_of") or "")):
        out.append(f"{where} 读数 {r.get('key')} 缺截点 as_of(HH:MM)")
    if need_stance and r.get("stance") not in ("support", "against"):
        out.append(f"{where} 读数 {r.get('key')} 缺 stance(support 支持 / against 反对)")
    return out


# rule:desk.directive_basis
# rule:desk.buy_five_lines
# rule:desk.entry_classes
def _hhmm_of(now: datetime) -> str:
    return (now.astimezone(_CN_TZ) if now.tzinfo else now).strftime("%H:%M")


# rule:desk.who_is_pushing
# rule:desk.conviction_tiers
# rule:holding.next_day_three_branches(上午买入的 hold_today)
# rule:sizing.no_discount(第 ④ 行 risk.size_note 必填 = 「用上限的几成 + 为什么」· 没有下偏闸)
def validate_buy_five_lines(basis_readings: Any, *, now: datetime | None = None) -> dict[str, Any]:
    """买入五行的形状核(纯函数 · W0-SPEC §1.7 / §4.0 · 行为表三头六行)⇒ 归一后的五行 · 缺哪一行逐条点名 ⇒ DeskActError.

    只核形状(逐行必填 · 第 ① 行对象键四类 · `entry_class` 闭集 · 第 ② 行角色闭集与 `fit` · 第 ④ 行 `stop_anchor` / `conviction` /
    上午的 `hold_today` · `distance` 四个数〔三个百分比 + 距点火几个交易日 `ignition_td`〕· `risk.size_note` · 首封三选一 · 第 ⑤ 行要读数);
    读数对不对事实归 `cited_readings`,止损锚倍数对不对归 `desk_buy_checks`(要 ATR),够不够强**不核**。
    `now` 给了才核 `hold_today`(时段题);止损价与兑现窗沿用决策已有字段(`stop_loss_trigger` · `realize_window_td` · `realize_basis`)。
    """
    rd = basis_readings if isinstance(basis_readings, dict) else None
    if rd is None:
        raise DeskShapeError(
            "买入五行不全(W0-SPEC §1.7)",
            [
                _five_item(
                    "basis_readings",
                    "买入指令(reason_class='desk_entry' · basis_kind='discretion')的 basis_readings 须是五行字典:"
                    "entry_class · line · stock · risk · counter · distance(首封另带 first_seal · 缺位写 gaps)",
                )
            ],
        )
    # 🔴 12-03 B-13:每项带字段与正确写法一句(`_five_item`)· 末了一次抛全部(DeskShapeError)
    items: list[dict[str, str]] = []

    def add(field: str, why: str) -> None:
        items.append(_five_item(field, why))

    ec = str(rd.get("entry_class") or "").strip()
    classes = entry_classes()
    if ec not in classes:
        add("entry_class", f"第 ③ 行 entry_class={ec!r} 不在闭集 {sorted(classes)}")
    for part, label in _FIVE_PARTS:
        if not isinstance(rd.get(part), dict) or not rd.get(part):
            add(part, f"缺 {label}")
    line = rd.get("line") if isinstance(rd.get("line"), dict) else {}
    stock = rd.get("stock") if isinstance(rd.get("stock"), dict) else {}
    risk = rd.get("risk") if isinstance(rd.get("risk"), dict) else {}
    counter = rd.get("counter") if isinstance(rd.get("counter"), dict) else {}
    dist = rd.get("distance") if isinstance(rd.get("distance"), dict) else {}
    if line:
        lk_kind, _, lk_rest = str(line.get("line_key") or "").strip().partition(":")
        if lk_kind not in LINE_KEY_KINDS or not lk_rest.strip():
            add(
                "line.line_key",
                "第 ① 行 line.line_key 须是 reason:<词> 原因词线 · cluster:<簇码> 题材簇 · board:<板块> 板块 · "
                "event:<硬事实记录 id> 单票事件 之一(谁在推 · 说不出就不下)",
            )
        lr = line.get("readings") or []
        if not isinstance(lr, list) or not lr:
            add("line.readings", "第 ① 行 line.readings 至少 1 条读数")
        for i, r in enumerate(lr if isinstance(lr, list) else []):
            for w in _reading_problems(r, "第 ① 行"):
                add(f"line.readings[{i}]", w)
    if stock:
        for w in stock_role_problems(stock.get("role")):
            add("stock.role", w)
        if stock.get("cycle_phase") not in STOCK_PHASES:
            add(
                "stock.cycle_phase",
                f"第 ② 行 stock.cycle_phase ∈ {sorted(STOCK_PHASES)}(段位必答 · 收到 {stock.get('cycle_phase')!r})",
            )
        if len(str(stock.get("fit") or "").strip()) < STOCK_FIT_MIN_CHARS:
            add(
                "stock.fit",
                f"第 ② 行 stock.fit 必填(≥{STOCK_FIT_MIN_CHARS} 字)—— 这一格问的是「这只票的类型与今天的打法表配不配」:"
                "市值段 · 谁在推 · 位置,和打法表今天偏好的票型对一句(必答读数 · 不是闸)",
            )
        sr = stock.get("readings") or []
        if not isinstance(sr, list) or not sr:
            add("stock.readings", "第 ② 行 stock.readings 至少 1 条读数")
        for i, r in enumerate(sr if isinstance(sr, list) else []):
            for w in _reading_problems(r, "第 ② 行"):
                add(f"stock.readings[{i}]", w)
    if risk:
        if not str(risk.get("driver") or "").strip():
            add("risk.driver", "第 ④ 行 risk.driver 缺(谁来推)")
        if not isinstance(risk.get("window_td"), int) or isinstance(risk.get("window_td"), bool):
            add("risk.window_td", "第 ④ 行 risk.window_td 缺(兑现窗 · 交易日整数)")
        if len(str(risk.get("size_note") or "").strip()) < SIZE_NOTE_MIN_CHARS:
            add(
                "risk.size_note",
                f"第 ④ 行 risk.size_note 必填(≥{SIZE_NOTE_MIN_CHARS} 字 · 用机器上限的几成 + 一句为什么)",
            )
        for w in _stop_anchor_shape(risk):
            add(_stop_anchor_field(w), w)
        if risk.get("conviction") not in CONVICTION_TIERS:
            add(
                "risk.conviction",
                f"第 ④ 行 risk.conviction ∈ {list(CONVICTION_TIERS)}(把握档 · 试错 / 确认 / 主升 · 只是说法 · "
                f"收到 {risk.get('conviction')!r})",
            )
        if now is not None and HOLD_TODAY_WINDOW[0] <= _hhmm_of(now) <= HOLD_TODAY_WINDOW[1]:
            ht = str(risk.get("hold_today") or "").strip()
            if len(ht) < HOLD_TODAY_MIN_CHARS or not has_digit_or_time(ht):
                add(
                    "risk.hold_today",
                    f"第 ④ 行 risk.hold_today 必填({HOLD_TODAY_WINDOW[0]} ~ {HOLD_TODAY_WINDOW[1]} 的买入 · ≥{HOLD_TODAY_MIN_CHARS} 字"
                    "带数字或时点:今天卖不了,靠什么扛到收盘 —— 这只票日内的支撑读数 · 今天的路径是不是冲高回落)",
                )
    if counter:
        cr = counter.get("reading")
        if not isinstance(cr, dict):
            add(
                "counter.reading",
                "第 ⑤ 行 counter.reading 缺 —— 反方要一条读数({key, v, as_of}),套话不收",
            )
        else:
            for w in _reading_problems(cr, "第 ⑤ 行", need_stance=False):
                add("counter.reading", w)
    if dist:
        for k in ("vs_vwap_pct", "vs_prev_close_pct", "vs_ignition_pct"):
            if k not in dist:
                add(
                    f"distance.{k}", f"distance.{k} 缺(三个数必填 · 数不出写 null 并在 gaps 写缺位)"
                )
            elif dist[k] is not None and not isinstance(dist[k], int | float):
                add(f"distance.{k}", f"distance.{k} 须是数(收到 {dist[k]!r})")
        # 🔴 契约使命段 M5「距点火几天、价格离点火位多远是每笔买入必答的读数」⇒ 第四个键:距点火几个交易日
        if IGNITION_TD_NAME not in dist:
            add(
                f"distance.{IGNITION_TD_NAME}",
                f"distance.{IGNITION_TD_NAME} 缺(距点火几个交易日 · 整数 · 点火日当天 = 0;这只票查不到点火事件 ⇒ "
                f"写 null 并在 gaps 写「缺 {IGNITION_TD_KEY} · 改读 …」)",
            )
        elif dist[IGNITION_TD_NAME] is not None and not (
            isinstance(dist[IGNITION_TD_NAME], int)
            and not isinstance(dist[IGNITION_TD_NAME], bool)
            and dist[IGNITION_TD_NAME] >= 0
        ):
            add(
                f"distance.{IGNITION_TD_NAME}",
                f"distance.{IGNITION_TD_NAME} 须是 ≥0 的整数交易日数或 null(收到 {dist[IGNITION_TD_NAME]!r})",
            )
    fs = rd.get("first_seal")
    if ec == "first_seal":
        if not isinstance(fs, dict) or fs.get("kind") not in FIRST_SEAL_KINDS:
            add("first_seal.kind", f"首封 first_seal.kind ∈ {sorted(FIRST_SEAL_KINDS)} 三选一")
        elif fs.get("kind") == "hard_catalyst" and not isinstance(fs.get("hard_fact_id"), int):
            add(
                "first_seal.hard_fact_id",
                "首封选 hard_catalyst 必带 first_seal.hard_fact_id(硬事实表里的一行 id)",
            )
    if ec == "breakout_midway":
        keys = {
            str((r or {}).get("key") or "")
            for part in (line, stock)
            for r in (part.get("readings") or [] if isinstance(part, dict) else [])
            if isinstance(r, dict)
        }
        if not keys & MIDWAY_KEYS:
            add(
                "line.readings",
                "半路(breakout_midway)第 ① / ② 行须有「线内近 15 分钟新增封板 line.n_new_sealed_15m」或"
                "「本票突破 stock.form_breakout」两类读数之一",
            )
    gaps = rd.get("gaps") or []
    if not isinstance(gaps, list) or any(
        not isinstance(g, dict) or not g.get("missing") for g in gaps
    ):
        add("gaps", "gaps 须是 [{missing: 缺的键, instead: 改读的键}]")
    conf = rd.get("confidence")
    if conf is not None and not five_line_confidence_ok(conf):
        add("confidence", f"confidence 须是 1-10 的整数(与顶层 confidence 同范围 · 收到 {conf!r})")
    # 🔴 DEC-341 · 哪本账(规则 `book.three_books`)· 五行买入必填 · 逆向 / 事件必带依据(机器随后核引用是不是事实)
    from src.core.book_basis import BookShapeError, validate_book_shape

    book: str | None = None
    book_basis: dict[str, Any] | None = None
    try:
        book, book_basis = validate_book_shape(rd, required=True)
    except BookShapeError as e:
        add("book_basis" if "book_basis" in str(e) else "book", str(e))
    fa, fa_probs = flag_answers_shape(rd.get("flag_answers"))
    for w in fa_probs:
        m = _FLAG_FIELD_RE.search(w)
        add(m.group(0) if m else "flag_answers", w)
    if items:
        raise DeskShapeError("买入五行不全(W0-SPEC §1.7)", items)
    out = {
        "book": book,
        "entry_class": ec,
        "line": line,
        "stock": stock,
        "risk": risk,
        "counter": counter,
        "distance": dist,
        "gaps": gaps,
    }
    if ec == "first_seal":
        out["first_seal"] = fs
    if book_basis is not None:
        out["book_basis"] = book_basis
    if fa:
        out["flag_answers"] = fa
    if conf is not None:
        out["confidence"] = conf
    return out


#: 🔴 DEC-341 · 硬旗缺数据作答的出处 / 必答读数那一句的最短字数(唯一一份 · 写口闸门 18 `record_decision` 从这里引用)
FLAG_ANSWER_SOURCE_MIN_CHARS = 6
FLAG_NOTE_MIN_CHARS = 8


# rule:redflag.hard_no_bet
def flag_answers_shape(raw: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """`basis_readings.flag_answers` 形状核(纯函数)⇒ (归一后的列表, 问题)· 没写 ⇒ ([], []).

    每条二选一:硬旗缺数据作答 `{flag_id, answer: 'clear' | 'hit', source: '出处 · 日期'}`(source ≥6 字)·
    必答读数一句 `{flag_id, note: '一句怎么看'}`(≥8 字)。`flag_id` ∈ `redflag_gate.ANSWER_FLAG_IDS`。
    哪面旗此刻要答、答了算不算数归写口闸门 18(读当日红旗批)。"""
    from src.db.redflag_gate import ANSWER_FLAG_IDS

    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], ["flag_answers 须是列表 [{flag_id, answer, source} | {flag_id, note}]"]
    out: list[dict[str, Any]] = []
    probs: list[str] = []
    for i, a in enumerate(raw):
        where = f"flag_answers[{i}]"
        if not isinstance(a, dict):
            probs.append(f"{where} 不是 {{flag_id, …}}")
            continue
        fid = str(a.get("flag_id") or "").strip()
        if fid not in ANSWER_FLAG_IDS:
            probs.append(f"{where}.flag_id ∈ {list(ANSWER_FLAG_IDS)}(收到 {fid!r})")
            continue
        if "answer" in a:
            ans = str(a.get("answer") or "").strip()
            src = str(a.get("source") or "").strip()
            if ans not in ("clear", "hit"):
                probs.append(f"{where}.answer ∈ ['clear', 'hit'](收到 {ans!r})")
            elif len(src) < FLAG_ANSWER_SOURCE_MIN_CHARS:
                probs.append(
                    f"{where}.source 缺或 <{FLAG_ANSWER_SOURCE_MIN_CHARS} 字(写出处与日期:公告号 / 披露日 / 工具名)"
                )
            else:
                out.append({"flag_id": fid, "answer": ans, "source": src[:200]})
        elif "note" in a:
            note = str(a.get("note") or "").strip()
            if len(note) < FLAG_NOTE_MIN_CHARS:
                probs.append(f"{where}.note <{FLAG_NOTE_MIN_CHARS} 字(一句怎么看)")
            else:
                out.append({"flag_id": fid, "note": note[:300]})
        else:
            probs.append(
                f"{where} 要么 {{answer, source}}(硬旗缺数据作答)要么 {{note}}(必答读数一句)"
            )
    return out, probs


def _stop_anchor_shape(risk: dict[str, Any]) -> list[str]:
    """第 ④ 行 `stop_anchor={kind, atr_multiple}` 与 `stop_note` 的形状(纯函数)· 倍数对不对事实在写口按 ATR20 核."""
    sa = risk.get("stop_anchor")
    if not isinstance(sa, dict):
        return [
            "第 ④ 行 risk.stop_anchor 必填 {kind, atr_multiple}(结构止损放在哪一种结构位 · 离申报价几个日波幅 · 机器核倍数)"
        ]
    out: list[str] = []
    if sa.get("kind") not in STOP_ANCHOR_KINDS:
        out.append(
            f"第 ④ 行 risk.stop_anchor.kind ∈ {sorted(STOP_ANCHOR_KINDS)}(收到 {sa.get('kind')!r})"
        )
    am = sa.get("atr_multiple")
    if isinstance(am, bool) or not isinstance(am, int | float) or not am > 0:
        out.append(
            f"第 ④ 行 risk.stop_anchor.atr_multiple 须是 >0 的数(申报价到结构止损的宽度 ÷ ATR20 · 收到 {am!r})"
        )
    note = risk.get("stop_note")
    if note is not None and not isinstance(note, str):
        out.append("第 ④ 行 risk.stop_note 须是一句话")
    return out


# ══ 裁定 C14(2026-11-23 · 契约改写稿哲学层第 2 条「盘中买入指令 = 五行必答 · 判断 · 置信度 · 带源理由 · 证伪都在五行里」)══
#   带五行的 desk_entry 没传 reasons / citations / falsification ⇒ 写口从五行回填(`record_decision._five_piece_from_five_lines`
#   在闸门 1 之前调);回填的理由照样过闸门 1 的来源标签尺(读数字典里那个键的出处表名 ⇒ `[PG:<表>]` · 出处不是表 ⇒ 不带标签 ⇒ 闸门 1 拒)。
#: 五行可选的置信度键 · 取值范围与顶层 `confidence` 同(1-10 整数)
FIVE_LINE_CONFIDENCE_RANGE: tuple[int, int] = (1, 10)
#: 回填的引用记进四类里「库里现查的事实」那一类(闸门 8 `_citation_class_of_key`:`pg_` 前缀 ⇒ mcp 类)
FIVE_LINE_CITATION_KEY = "pg_cited_readings"


def five_line_confidence_ok(v: Any) -> bool:
    lo, hi = FIVE_LINE_CONFIDENCE_RANGE
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def reading_source_table(key: str) -> tuple[str, str] | None:
    """读数字典里这个键的出处 `表.列` ⇒ (表, 列);出处是函数(`fn:…`)/ 字典里没有 ⇒ None(纯函数 · 读 yaml)."""
    from src.core.reading_dictionary import reading
    from src.db.cited_readings import BOARD_STRENGTH_KEY

    if str(key or "").strip() == BOARD_STRENGTH_KEY:
        return (
            "intraday_analysis",
            "analysis_layer",
        )  # S0 那一拍的 sectors 段(写口按那一拍核在不在榜)
    src = str((reading(str(key or "").strip()) or {}).get("source") or "").strip()
    tbl, _, col = src.partition(".")
    if re.fullmatch(r"[a-z_][a-z0-9_]*", tbl) and re.fullmatch(r"[a-z_][a-z0-9_]*", col):
        return tbl, col
    return None


def _five_val(v: Any) -> str:
    if v is None:
        return "缺位"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _five_items(five: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """五行里被写口核的读数(与 `cited_readings.check_basis` 同一个次序):① 线 · ② 票 · ⑤ 反方 · 距离三个数 · 距点火几个交易日."""
    from src.db.cited_readings import DISTANCE_KEYS

    items: list[tuple[str, dict[str, Any]]] = []
    for part in ("line", "stock"):
        for r in (five.get(part) or {}).get("readings") or []:
            if isinstance(r, dict):
                items.append((part, r))
    ctr = (five.get("counter") or {}).get("reading")
    if isinstance(ctr, dict):
        items.append(("counter", ctr))
    dist = five.get("distance") or {}
    for name, key in DISTANCE_KEYS.items():
        items.append(("distance", {"key": key, "v": dist.get(name), "as_of": None}))
    if IGNITION_TD_NAME in dist:
        items.append(
            ("distance", {"key": IGNITION_TD_KEY, "v": dist.get(IGNITION_TD_NAME), "as_of": None})
        )
    return items


#: 结构止损三种口径 ⇒ 回填证伪那一句的说法(DEC-341 · 规则 `stop.two_kinds`)
_STOP_BASIS_PHRASE: dict[str, str] = {
    "hold_15m": "跌破结构止损 {stop} 后 15 分钟没收回",
    "close": "收盘跌破结构止损 {stop}",
}


# rule:stop.two_kinds
def five_line_falsification(stop: float, stop_basis: str | None = None) -> str:
    """五行买入回填的证伪一句(机器可判)= 结构止损那一句,带口径(`stop_basis` · 缺省 `hold_15m`)⇒「… ⇒ 这笔的论点失效」.

    🔴 回修四 D1(主会话裁定):第 ⑤ 行 `counter.note` 是入场那一刻的最强反向读数,**不是失效条件** ⇒ 不进证伪、也不进论点行的
    证伪子句(它照旧留在五行 · `price_trace` · 回填的最后一条理由里)。回填的 `falsification` 与成交后种的论点子句
    (`_seed_thesis_fields`)都走这一个函数 ⇒ 两边不会出现对不上的两句。
    """
    basis = stop_basis if stop_basis in _STOP_BASIS_PHRASE else STOP_BASIS_DEFAULT
    return _STOP_BASIS_PHRASE[basis].format(stop=f"{float(stop):g}") + " ⇒ 这笔的论点失效"


def five_piece_from_five_lines(
    five: dict[str, Any], *, stop: float | None, stop_basis: str | None = None
) -> dict[str, Any]:
    """从(已核过形状的)五行合成五件套三项 ⇒ {reasons, citations, falsification}(纯函数 · 读读数字典 yaml).

    - reasons:第 ① ② 行每条读数一条「<人话名或键> <值>(<as_of>)[PG:<出处表名>]」+ 一条
      「入场类别 <entry_class> · 第 ⑤ 行反向读数 <键> <值>[PG:<出处表名>]」;出处表名取读数字典 `source` 的表(与所引读数核同一份字典)·
      出处不是表 ⇒ 这一条不带来源标签(闸门 1 照拒 · 不开后门)
    - citations:`{pg_cited_readings: [每条被核的读数一句]}`(条数 = 指令账 `price_trace.cited` 的行数)
    - falsification:`five_line_falsification`(结构止损那一句 · 带 `stop_basis` 口径 · 止损缺 ⇒ None)
    """
    from src.core.reading_dictionary import reading

    reasons: list[str] = []
    cites: list[str] = []
    for part, r in _five_items(five):
        key = str(r.get("key") or "").strip()
        src = reading_source_table(key)
        tag = f"[PG:{src[0]}]" if src else ""
        val = _five_val(r.get("v"))
        at = str(r.get("as_of") or "").strip()
        if part in ("line", "stock"):
            name = str((reading(key) or {}).get("name") or "").strip() or key
            reasons.append(f"{name} {val}({at}){tag}")
        _raw_src = str((reading(key) or {}).get("source") or "").strip()
        cites.append(f"{_raw_src or '读数字典里没有这个键'} · {key}={val}@{at or '写口那一拍'}")
    ctr = (five.get("counter") or {}).get("reading") or {}
    ckey = str(ctr.get("key") or "").strip()
    csrc = reading_source_table(ckey)
    reasons.append(
        f"入场类别 {five.get('entry_class')} · 第 ⑤ 行反向读数 {ckey} {_five_val(ctr.get('v'))}"
        + (f"[PG:{csrc[0]}]" if csrc else "")
    )
    return {
        "reasons": reasons,
        "citations": {FIVE_LINE_CITATION_KEY: cites},
        "falsification": None if stop is None else five_line_falsification(stop, stop_basis),
    }


#: 🔴 12-03 B-13(#1380):剧本外 `reading_shift` 卖出的**最小写法**,拒收提示末尾给全(11-27 一笔减仓被拒 3 次:缺 citations ·
#:   卖出带 evidence_tag 要 trim · 读数要字符串列表 —— 三处在不同的闸,每次只报一道)
READING_SHIFT_MIN_WRITE = (
    "剧本外卖出(reading_shift)最小写法:record_decision(task_id='endgame_plan_am' | 'endgame_plan', domain='stocks', "
    "stock_code='<6 位>', action='sell'(不带 evidence_tag)| 'trim'(要留减仓证据标签 evidence_tag 时), "
    "quantity_shares=<股数 · 按今日可卖>, price=<限价>, reason_class='reading_shift', basis_kind='reading_shift', "
    f"basis_readings=['HH:MM <读数一句>', …](字符串列表 · ≥{READING_SHIFT_MIN} 条 · 每条一个互异的 HH:MM · 不晚于此刻), "
    "parent_decision_id='<这只持仓那条买入决策号 · ≥8 位>', confidence=<1-10>, "
    "reasons=['<一句 · 带来源标签 [PG:<表>] / [MCP:<工具>]>'], citations={'mcp_quote': '<工具 · 时点>'}, "
    "falsification='<≥8 字 · 机器可判的一句>', cycle_phase='<段位>' + cycle_phase_basis=['<读数 · 带来源>', …])"
)


# rule:desk.directive_basis
def validate_directive_basis(
    *,
    basis_kind: str | None,
    side: str,
    reason_class: str | None,
    playbook_ref: str | None,
    playbook: dict[str, Any] | None,
    basis_readings: Any,
    hard_condition: Any,
    now: datetime | None = None,
) -> tuple[str, Any]:
    """执行官指令的依据类核(纯函数 · DEC-287 D-1 / L-3 · A.11-3)· 返 (basis_kind, 要落 `desk_directives.basis_readings` 的读数).

    - `hard_clause`:只许引硬条款 stop / falsification / sell_plan[i] / auction.*(时间止损已撤 · DEC-314 A-5 · 买单放弃条款随买单退 DEC-338);stop / falsification 另带
      `hard_condition` 机器求值(L-3);买入侧不收(买点时机交裁量)
    - `discretion`:`basis_readings` 四样各一句非空(分时承接 / 大单方向 / 板块强度 / 十档)· 买卖都收
    - `reading_shift`:只许 side='sell'(卖 / 减)· `reason_class='reading_shift'` · `basis_readings` ≥3 条、每条带 HH:MM
    """
    from src.db.desk_rejections import shape_item

    rc = str(reason_class or "")
    kind = str(basis_kind or "").strip() or (BASIS_READING_SHIFT if rc == READING_SHIFT else "")
    if kind == BASIS_USER_INSIST:
        return kind, user_insist_readings(basis_readings)
    if kind not in BASIS_KINDS:
        raise DeskShapeError(
            "指令依据类不对",
            [
                shape_item(
                    "basis_kind",
                    f"执行官指令必带 basis_kind ∈ {list(BASIS_KINDS)}(DEC-287 D-1:hard_clause 剧本硬条款 / discretion 裁量 + 四样读数 / "
                    f"reading_shift 剧本外卖出 ≥{READING_SHIFT_MIN} 条带时间戳读数)· 收到 {basis_kind!r}",
                    "卖出按持仓剧本 basis_kind='hard_clause' / 'discretion' · 剧本外卖出 basis_kind='reading_shift'",
                )
            ],
            tail=READING_SHIFT_MIN_WRITE if side == "sell" else None,
        )
    if kind == BASIS_READING_SHIFT:
        # 🔴 12-03 B-13(#1380):一次收齐全部缺项与错项,拒收提示末尾给全最小写法
        items: list[dict[str, str]] = []
        if side != "sell":
            items.append(
                shape_item(
                    "action",
                    "basis_kind='reading_shift' 只许卖 / 减(剧本外持仓卖出的合法路 · 不许买 · DEC-287 D-1)",
                    "action='sell' | 'trim';买入走 reason_class='desk_entry' + 五行",
                )
            )
        if str(reason_class or "") != READING_SHIFT:
            items.append(
                shape_item(
                    "reason_class",
                    f"basis_kind='reading_shift' 须同带 reason_class='reading_shift'(收到 {reason_class!r})· 它是剧本外的依据类,不挂剧本条款",
                    "reason_class='reading_shift'",
                )
            )
        fix_rows = "basis_readings=['10:42 跌破分时均价 9.80', '10:45 线内炸板 3 家']"
        rs_rows: list[Any] = basis_readings if isinstance(basis_readings, list) else []
        if not isinstance(basis_readings, list):
            items.append(
                shape_item(
                    "basis_readings",
                    f"reading_shift 的 basis_readings 须是字符串列表(收到 {type(basis_readings).__name__})",
                    fix_rows,
                )
            )
        rows = [str(x).strip() for x in rs_rows if str(x).strip()]
        if isinstance(basis_readings, list) and len(rows) < READING_SHIFT_MIN:
            items.append(
                shape_item(
                    "basis_readings",
                    f"reading_shift 须 ≥{READING_SHIFT_MIN} 条读数(收到 {len(rows)})· 每条带时间戳 HH:MM(DEC-287 D-1)",
                    fix_rows,
                )
            )
        bad = [r for r in rows if not _READING_TS_RE.search(r)]
        if bad:
            items.append(
                shape_item(
                    "basis_readings",
                    f"reading_shift 每条读数须带时间戳 HH:MM · 缺时间戳:{bad[0][:60]!r}",
                    "每条以时点开头:'10:42 跌破分时均价 9.80'",
                )
            )
        stamps = [m.group(0) for m in (_READING_TS_RE.search(r) for r in rows) if m]
        norm = [("0" + t if len(t) == 4 else t) for t in stamps]
        if len(set(norm)) < len(norm):
            items.append(
                shape_item(
                    "basis_readings",
                    f"reading_shift 的读数时间戳须互异(收到 {norm})—— 同一时点的三条是一条读数,不是三条",
                    "每条一个不同的时点(同一时点的几样读数并成一句)",
                )
            )
        if now is not None:
            late = [t for t in norm if t > (now + timedelta(minutes=1)).strftime("%H:%M")]
            if late:
                items.append(
                    shape_item(
                        "basis_readings",
                        f"reading_shift 读数时点 {late[0]} 在现在 {now:%H:%M} 之后 —— 未来的读数不算",
                        f"时点写成不晚于 {now:%H:%M} 的那一拍",
                    )
                )
        if items:
            raise DeskShapeError(
                "剧本外卖出(reading_shift)不全", items, tail=READING_SHIFT_MIN_WRITE
            )
        rows = [str(x).strip() for x in basis_readings if str(x).strip()]
        return kind, [r[:300] for r in rows]
    if rc == READING_SHIFT:
        raise DeskShapeError(
            "剧本外卖出(reading_shift)不全",
            [
                shape_item(
                    "basis_kind",
                    "reason_class='reading_shift' 的指令 basis_kind 也须是 'reading_shift'",
                    "basis_kind='reading_shift'",
                )
            ],
            tail=READING_SHIFT_MIN_WRITE,
        )
    if kind == BASIS_DISCRETION and side == "buy" and rc == DESK_ENTRY:
        return kind, validate_buy_five_lines(basis_readings, now=now)  # DEC-338 · 买入五行
    if kind == BASIS_DISCRETION:
        rd = basis_readings if isinstance(basis_readings, dict) else {}
        out: dict[str, str] = {}
        missing: list[str] = []
        for k in DISCRETION_READINGS:
            v = str(rd.get(k) or "").strip()
            if len(v) < 2:
                missing.append(f"{k}({DISCRETION_READING_LABELS[k]})")
            elif not _HAS_DIGIT_RE.search(v):
                # A.11-9 M-7:「--」「强」这种占位不是读数 —— 每样至少一个数字或时点
                missing.append(f"{k}({DISCRETION_READING_LABELS[k]} · 缺数字或时点)")
            else:
                out[k] = v[:300]
        # 🔴 12-03 B-13:四样读数与资金意图一句一次收齐(不再先拒四样、改完再拒 intent)
        d_items: list[dict[str, str]] = []
        if missing:
            d_items.append(
                shape_item(
                    "basis_readings",
                    "basis_kind='discretion' 必写明读了哪四样(每样一句非空、带数字或时点 · DEC-287 D-1 / A.11-9):缺 "
                    + " / ".join(missing),
                    "basis_readings={tape_absorb: '10:05 回踩 9.80 有承接', big_order_dir: '5 分钟大单 +1,200 万', "
                    "sector_strength: '板块封板 5 家', order_book: '卖一 3,000 手压着'}",
                )
            )
        # rule:desk.money_intent_decides
        # rule:desk.sell_by_intent(裁量卖出同样带 intent · DEC-303 B6)
        intent = str(rd.get(INTENT_KEY) or "").strip()
        if len(intent) < INTENT_MIN_CHARS or not _HAS_DIGIT_RE.search(intent):
            d_items.append(
                shape_item(
                    f"basis_readings.{INTENT_KEY}",
                    f"basis_kind='discretion' 必带 basis_readings.{INTENT_KEY} = 一句筹码与资金意图判断(≥{INTENT_MIN_CHARS} 字 · 带数字 · "
                    "DEC-303 B1 / L4):谁在里面 · 强手成本带与浮盈 · 上方抛压 · 形态(锁 / 吸 / 分歧 / 派发)· 今天的大单与承接是不是同一路资金在加;"
                    f"缺的写「缺 X」· 收到 {intent[:40]!r}",
                    f"basis_readings.{INTENT_KEY}='20 日机构净买 N 亿 · 强手成本 58~N 浮盈 15% · 今日 5 分钟大单 N 万与承接同向 · 抛压缺'",
                )
            )
        if d_items:
            raise DeskShapeError("basis_kind='discretion' 的读数不全", d_items)
        out[INTENT_KEY] = intent[:400]
        if str(rd.get(CONDITION_MET_KEY) or "").strip():
            out[CONDITION_MET_KEY] = str(rd[CONDITION_MET_KEY]).strip()[
                :300
            ]  # A.11-2 H-2 · 同条款再发的「条件已满足」
        if str(rd.get("tactic") or "").strip():
            out["tactic"] = str(rd["tactic"]).strip()[
                :40
            ]  # DEC-289 P8 · 买法(闸门 21 核闭集 · 原只给新主线首笔用 · 那一类已随 DEC-338 退役)
        return kind, out
    # hard_clause
    if side == "buy":
        raise DeskActError(
            "买入指令的买点时机交执行官裁量 ⇒ reason_class='desk_entry' + basis_kind='discretion' + 五行(DEC-338);"
            "hard_clause 只给卖出侧的止损 / 证伪 / 持仓剧本卖出档 sell_plan / 卖出竞价档 auction.*(时间止损已撤 · DEC-314 A-5)"
        )
    ref = str(playbook_ref or "").strip()
    # 🔴 A.11-3 H-3:硬条款只能是**剧本里的**条款 ⇒ 只配 reason_class='playbook_clause'(剧本外没有剧本可引)
    #    12-03 B-13:依据类与条款名两项一次收齐(条款在不在剧本里要条款名先对 ⇒ 那一项在这两项过了之后再核)
    hc_items: list[dict[str, str]] = []
    if rc != PLAYBOOK_CLAUSE:
        hc_items.append(
            shape_item(
                "reason_class",
                f"basis_kind='hard_clause' 只配 reason_class='playbook_clause'(收到 {reason_class!r})—— 剧本外卖出没有剧本条款可引,"
                f"改 discretion(四样读数)或 reading_shift(≥{READING_SHIFT_MIN} 条带时间戳读数)",
                "reason_class='playbook_clause' + parent_decision_id(该仓那条持仓决策)· 剧本外卖出见末尾最小写法",
            )
        )
    if not _HARD_REF_RE.match(ref):
        hc_items.append(
            shape_item(
                "playbook_ref",
                f"basis_kind='hard_clause' 必引剧本硬条款 stop / falsification / sell_plan[i] / auction.*(持仓剧本卖出竞价档)"
                f"(收到 playbook_ref={playbook_ref!r} · 时间止损已撤 DEC-314 A-5)· 冲高减多少 / 等不等这类交裁量 ⇒ discretion",
                "playbook_ref='stop' | 'falsification' | 'sell_plan[0]' | 'auction.<档名>'",
            )
        )
    if hc_items:
        raise DeskShapeError(
            "硬条款卖出不全",
            hc_items,
            tail=READING_SHIFT_MIN_WRITE if rc != PLAYBOOK_CLAUSE else None,
        )
    if ref.startswith("auction.") and isinstance(playbook, dict):
        # 合入评审 MEDIUM-6:竞价档只认**文字**条款(「竞价 <7.28 → 开盘卖 30,800」);数值参数键(如 miss_below_pct)不是条款
        _sub = ref.split(".", 1)[1]
        _auc_raw = playbook.get("auction")
        _auc: dict[str, Any] = _auc_raw if isinstance(_auc_raw, dict) else {}
        if _sub in _auc and not isinstance(_auc.get(_sub), str):
            raise DeskActError(
                f"basis_kind='hard_clause' 引的 {ref} 不是一条文字竞价档(值不是一句条款)⇒ 不是硬条款;"
                "竞价卖出档写成「竞价 < x → 开盘卖 N 股」这样的一句(DEC-328 ②)"
            )
    if not isinstance(playbook, dict) or not resolve_playbook_ref(playbook, ref):
        raise DeskActError(
            f"basis_kind='hard_clause' 引的 {ref} 不在该只今日剧本里(剧本缺 / 条款缺)⇒ 不是硬条款触发;"
            f"可用:{' / '.join(playbook_ref_options(playbook or {})[:12]) or '—'}"
        )
    extra: dict[str, Any] = {}
    if (
        isinstance(basis_readings, dict)
        and str(basis_readings.get(CONDITION_MET_KEY) or "").strip()
    ):
        extra[CONDITION_MET_KEY] = str(basis_readings[CONDITION_MET_KEY]).strip()[
            :300
        ]  # A.11-2 H-2
    if ref in HARD_MACHINE_REFS:
        return kind, {
            "ref": ref,
            **judge_hard_condition(hard_condition, ref=ref, playbook=playbook, now=now),
            **extra,
        }
    win = clause_window_reading(playbook_clause_text(playbook, ref), now)
    return kind, {"ref": ref, "machine_checked": False, **win, **extra}


# rule:desk.user_insist
def user_insist_readings(basis_readings: Any) -> dict[str, str]:
    """`basis_kind='user_insist'` 的读数核(纯函数 · DEC-332 §5.4)· 返要落库的 {user_words, desk_view[, ...]}.

    分歧才走这一类:一致的话执行官照常按自己的依据类出指令。两样缺一 ⇒ 拒(段 C / 自评「用户坚持」组按它记)。
    """
    rd = basis_readings if isinstance(basis_readings, dict) else {}
    words = str(rd.get("user_words") or "").strip()
    view = str(rd.get("desk_view") or "").strip()
    errs: list[str] = []
    if len(words) < USER_WORDS_MIN_CHARS:
        errs.append(f"user_words(用户的原话 · ≥{USER_WORDS_MIN_CHARS} 字)")
    if len(view) < DESK_VIEW_MIN_CHARS or not _HAS_DIGIT_RE.search(view):
        errs.append(f"desk_view(你的不同意见一句 · ≥{DESK_VIEW_MIN_CHARS} 字 · 带数字或时点的读数)")
    if errs:
        raise DeskActError(
            "basis_kind='user_insist'(用户坚持 · 分歧已说过建议)必带 basis_readings:缺 "
            + " / ".join(errs)
            + " —— 一致的话不用这一类,照常按你的依据类出指令(DEC-332 §5.4)"
        )
    out: dict[str, Any] = {"user_words": words[:300], "desk_view": view[:300]}
    for k in ("user_at", "desk_advice"):
        if str(rd.get(k) or "").strip():
            out[k] = str(rd[k]).strip()[:300]
    # 🔴 DEC-341 · 硬旗缺数据作答 / 必答读数一句:用户坚持的买入同一条路(写口闸门 18 照核)
    fa, fa_probs = flag_answers_shape(rd.get("flag_answers"))
    if fa_probs:
        raise DeskActError("basis_kind='user_insist' · " + " · ".join(fa_probs))
    if fa:
        out["flag_answers"] = fa
    # 🔴 DEC-341 · 哪本账:用户坚持的买入不写 = 顺势账;写了照核(规则 `book.three_books`)
    if rd.get("book") is not None or rd.get("book_basis") is not None:
        from src.core.book_basis import BookShapeError, validate_book_shape

        try:
            book, basis = validate_book_shape(rd, required=False)
        except BookShapeError as e:
            raise DeskActError(f"basis_kind='user_insist' · {e}") from e
        out["book"] = book
        if basis is not None:
            out["book_basis"] = basis
    return out


def verify_hard_observed(readings: Any, facts: dict[str, Any] | None) -> Any:
    """A.11-3 H-3:stop / falsification 的 observed 对照盘面(纯函数)· 对得上 ⇒ 回写 market_checked=True · 对不上 / 没行情 ⇒ DeskActError.

    对照面 = 快核 facts 的实时价 `price_now`、当日最低 `day_low`(below 类)/ 当日最高 `day_high`(above 类);相对差 ≤ HARD_CONDITION_TOL_PCT。
    评审 H-3:此前 observed 是执行官自填 —— value=999 / observed=1 也能「机器核成立」。
    """
    if not isinstance(readings, dict) or not readings.get("op"):
        return readings
    observed = float(readings["observed"])
    op = str(readings["op"])
    f = facts or {}
    cands: list[tuple[str, float]] = []
    for key in ("price_now", "day_low" if "below" in op else "day_high"):
        v = f.get(key)
        if v is not None:
            try:
                cands.append((key, float(v)))
            except (TypeError, ValueError):
                continue
    if not cands:
        # 🔴 W0 合并核(2026-10-14 · R6「卖出永不被底线拦」):行情口读不到不是执行官的错 ⇒ 不拦,但**不算机器核成立**
        #    (market_checked=False ⇒ H-3 同条款去重照施 · 卡面印「盘面未核」);读得到而对不上才是自报读数,下面拒
        return {**readings, "market_checked": False, "market_note": "no_quote"}
    for key, v in cands:
        if v > 0 and abs(observed - v) / v <= HARD_CONDITION_TOL_PCT:
            return {**readings, "market_checked": True, "market_ref": key, "market_value": v}
    shown = " · ".join(f"{k}={v}" for k, v in cands)
    raise DeskActError(
        f"硬条款 {readings.get('ref')} 的 observed={observed} 与盘面对不上({shown} · 容差 {HARD_CONDITION_TOL_PCT:.1%})"
        "⇒ 不是机器核成立;读数要来自实时口,不是自报"
    )


def dedup_exempt(basis_kind: str | None, playbook_ref: str | None, readings: Any = None) -> bool:
    """H-3 去重不施的三种(纯函数):reading_shift(新读数)· 引 stop / falsification **且机器核成立**(market_checked · A.11-3)· 没引条款.

    评审 H-3:「引 stop 就免 H-3」= 被否决后换个说法再发(10-12「换说法过闸」同型)⇒ 只有 observed 对得上盘面的止损 / 证伪才算新读数。
    """
    ref = str(playbook_ref or "").strip()
    if basis_kind == BASIS_READING_SHIFT or not ref:
        return True
    if ref in HARD_MACHINE_REFS:
        return bool(isinstance(readings, dict) and readings.get("market_checked") is True)
    return False


def vetoed_same_clause_today(
    conn: Any, *, code: str, playbook_ref: str, trade_date: Any
) -> dict[str, Any] | None:
    """同仓同条款当天用户**最近一次**否决(含 timing_only(略))的前一条指令(DEC-287 H-3)· 没有 ⇒ None."""
    return _one(
        conn,
        "SELECT decision_id::text AS decision_id, responded_at, response_note, timing_only FROM desk_directives "
        # 2026-11-12:已成交指令的只记账回应不置 vetoed(成交事实不变)⇒ timing_only 本身也算(旧行 timing_only 都带 vetoed · 等价)
        "WHERE code = %s AND trade_date = %s AND playbook_ref = %s AND (user_response = 'vetoed' OR timing_only) "
        "ORDER BY responded_at DESC NULLS LAST, created_at DESC LIMIT 1",
        (code, trade_date, playbook_ref),
    )


def vetoed_all_reduce_today(conn: Any, *, code: str, trade_date: Any) -> dict[str, Any] | None:
    """A.11-8 M-6:当日同仓有没有用户(略)的否决(scope=all_reduce_today ∧ vetoed ∧ 非 timing_only)· 没有 ⇒ None."""
    return _one(
        conn,
        "SELECT decision_id::text AS decision_id, responded_at, response_note, playbook_ref FROM desk_directives "
        # 2026-11-12:scope 只能经 directive_response 置成 all_reduce_today(写口要求 vetoed)· 已成交指令不置 vetoed ⇒ 认 scope 本身
        "WHERE code = %s AND trade_date = %s AND response_scope = %s AND NOT timing_only "
        "ORDER BY responded_at DESC NULLS LAST, created_at DESC LIMIT 1",
        (code, trade_date, RESPONSE_SCOPE_ALL_REDUCE),
    )


def h3_all_reduce_text(prev: dict[str, Any]) -> str:
    """同仓当日「全部减仓都不要」的拒收文案(纯函数)."""
    at = prev.get("responded_at")
    at_txt = at.strftime("%H:%M") if isinstance(at, datetime) else "—"
    note = str(prev.get("response_note") or "")[:80]
    return (
        f"用户已否决当日全部减仓 / 卖出(否在指令 {str(prev.get('decision_id'))[:8]} · {at_txt}"
        + (f" · 「{note}」" if note else "")
        + ")⇒ 同仓今天不再发 reduce / sell;跌破止损 stop(机器核成立)/ 证伪 falsification / reading_shift 新读数照发(DEC-287 H-3 · A.11-8)"
    )


#: A.11-2 H-2 · 同条款再发时「条件已满足」读数的键(住 basis_readings · 带数字或时点)
CONDITION_MET_KEY = "condition_met"


def h3_verdict(prev: dict[str, Any] | None, basis_readings: Any) -> str | None:
    """H-3 × D-8 的合流判据(纯函数 · W0 2026-10-14 定):返拒收文案或 None.

    - 没有前一条否决 ⇒ 放行
    - 前一条是 **timing_only**(「认同方向、不认同时点」)⇒ **不算否决、不进 H-3**;但再发同条款必须在 `basis_readings`
      里写 `condition_met`(他要的条件已满足 · 带数字或时点),否则拒 —— 10-13 实证:用户(略),价到 1490 同条款买入不该被拦
    - 前一条是硬否决 ⇒ 拒「当天已否决」(同仓同条款当天不再发第二条)
    """
    if not prev:
        return None
    at = prev.get("responded_at")
    at_txt = at.strftime("%H:%M") if isinstance(at, datetime) else "—"
    note = str(prev.get("response_note") or "")[:80]
    who = (
        f"指令 {str(prev.get('decision_id'))[:8]}({at_txt}"
        + (f" · 「{note}」" if note else "")
        + ")"
    )
    if prev.get("timing_only"):
        cm = basis_readings.get(CONDITION_MET_KEY) if isinstance(basis_readings, dict) else None
        if cm and _HAS_DIGIT_RE.search(str(cm)):
            return None
        return (
            f"同条款用户认同方向、不认同时点:{who} —— 再发须在 basis_readings.{CONDITION_MET_KEY} 写明他要的条件已满足"
            "(带数字或时点 · 如「10:12 回踩 1490 止跌 · 分时翻红」· DEC-287 D-8 / H-3 合流)"
        )
    return (
        f"当天已否决:同条款 {who} 已被用户否决 ⇒ 同仓同条款当天不再发第二条;"
        "跌破止损 stop / 证伪 falsification / reading_shift 新读数照发(DEC-287 H-3)"
    )


#: 卡面读数截断只在这些分隔符处断(不在空格断:「8.31 亿」中间有空格)
_CLIP_SEPS = "\u00b7,\uff0c;\uff1b\u3001(\uff08[\u3010|"  # · , ， ; ； 、 ( （ [ 【 |
_CLIP_TAIL_RE = re.compile("[ \u00b7,\uff0c;\uff1b\u3001/]+$")


def clip_reading(text: Any, n: int) -> str:
    """卡面读数截断(纯函数):超长 ⇒ 在第 n 字以内最后一个分隔符处断、加「…」;n 以内没有合适的分隔符
    ⇒ 往后到 2n 以内找第一个;都找不到 ⇒ 原样全印(宁长勿错).

    10-26 实证:按 `[:40]` 硬切,688836 指令卡把「主动大单 … (净 N 亿)」印成「(净 +0」,读起来是净额为零;
    「15 分钟新封 6」印成「15 分钟新封 」。全文在 `desk_directives.basis_readings`,卡面是用户看的那一份。
    """
    s = str(text)
    if len(s) <= n:
        return s

    def _sep(i: int) -> bool:  # 「1,234,567」里的半角逗号是千分位,不是分隔符
        if s[i] not in _CLIP_SEPS:
            return False
        return not (
            s[i] == "," and 0 < i < len(s) - 1 and s[i - 1].isdigit() and s[i + 1].isdigit()
        )

    before = [i for i in range(min(n, len(s) - 1), -1, -1) if _sep(i)]
    cut = before[0] if before else -1
    if cut < n // 2:
        nxt = [i for i in range(n, min(2 * n, len(s))) if _sep(i)]
        if not nxt:
            return s
        cut = nxt[0]
    core = _CLIP_TAIL_RE.sub("", s[:cut])
    return core + "…" if core else s


# rule:desk.user_insist
def user_insist_line(words: Any, view: Any, *, what: str) -> str:
    """「按你的坚持执行 / 撤回:『原话』‖ 执行官当时的不同意见:…」(纯函数 · 指令卡 · 撤回卡 · 收盘一页同一句).

    🔴 评审 11-11 低 2:「用户坚持」是执行官自述、机器核不了他真说过 ⇒ 保障靠他自己看得见 ——
    原话与不同意见**逐字**印、不截断(写口已限 300 字),被编造的(略)他一眼看得出来。
    """
    return (
        f"依据:用户坚持(DEC-332 §5.4)· 按你的坚持{what}:『{str(words or '').strip()}』"
        f" ‖ 执行官当时的不同意见:{str(view or '').strip() or '(没写)'}"
    )


def basis_card_line(kind: str | None, readings: Any) -> str | None:
    """指令卡上的依据一行(纯函数 · 读数按分隔符截断 `clip_reading`)."""
    if not kind:
        return None
    if kind == BASIS_DISCRETION and isinstance(readings, dict):
        bits = [
            f"{DISCRETION_READING_LABELS.get(k, k)}:{clip_reading(readings.get(k), 60)}"
            for k in DISCRETION_READINGS
            if readings.get(k)
        ]
        line = "依据:执行官裁量 · " + " · ".join(bits)
        if readings.get(INTENT_KEY):
            # DEC-303 B1 / L4:买谁的依据 = 筹码与资金意图 —— 卡面单起一段,用户看卡先看它
            line += f" ‖ 资金意图:{clip_reading(readings[INTENT_KEY], 160)}"
        return line
    if kind == BASIS_READING_SHIFT and isinstance(readings, list):
        return "依据:读数变化(剧本外卖出 · 只许卖减)· " + " · ".join(
            clip_reading(x, 50) for x in readings[:3]
        )
    if kind == BASIS_HARD and isinstance(readings, dict):
        ref = readings.get("ref")
        if readings.get("op"):
            return f"依据:剧本硬条款 {ref} · 机器核 {readings.get('observed')} {readings.get('op')} {readings.get('value')} @{readings.get('at')} ✓"
        cw = readings.get("clause_window") or {}
        if cw.get("state") == "past":
            return (
                f"依据:剧本硬条款 {ref}(按剧本文本核 · L-3)"
                f" ⚠️ 条款写的时点到 {cw.get('last_end')},现在 {cw.get('at')} 已过 —— 自报硬条款,段 C 会核"
            )
        if cw.get("state") == "before":
            return (
                f"依据:剧本硬条款 {ref}(按剧本文本核 · L-3)"
                f" ⚠️ 条款写的时点 {cw.get('first_start')} 起,现在 {cw.get('at')} 还没到 —— 自报硬条款,段 C 会核"
            )
        return f"依据:剧本硬条款 {ref}(按剧本文本核 · L-3)"
    if kind == BASIS_USER_INSIST and isinstance(readings, dict):
        return user_insist_line(
            readings.get("user_words"), readings.get("desk_view"), what="执行"
        )
    return f"依据:{kind}"


def flush_outbox(outbox: list[tuple[Any, str]]) -> list[str]:
    """事务提交之后再推卡(合入前复核 P2:先推后提交 ⇒ 回滚时卡已发出)."""
    from src.feishu.alerts import _safe_send

    out: list[str] = []
    for payload, key in outbox:
        try:
            out.append(str(_safe_send(payload, key)))
        except Exception as e:  # noqa: BLE001 · 推卡失败不回滚已提交的状态 · 如实回报
            logger.error(f"desk_act · 提交后推卡失败 {key} · {type(e).__name__}: {e!s:.120}")
            out.append(f"failed:{type(e).__name__}")
    return out


# ── 快核(指令落库前)───────────────────────────────────────────────────


# rule:desk.line_new_first(DEC-338 退场 · 意图里不再带新主线首笔 / 首笔比例 · 执行点留给文本主包删)
def directive_intent(
    *,
    code: str,
    action: str,
    quantity_shares: int | None,
    price: float | None,
    quantity_pct: float | None,
    target_position_pct: float | None,
    stop_loss_trigger: float | None,
    t_isolated: bool,
    held_weight: float | None,
    queue_limit: bool = False,
    first_seal: bool = False,
    sizing_target_pct: float | None = None,
    rotation_funding: float | None = None,
    rotation_from: str | None = None,
    rotation_full_exit: bool = False,
    user_insist: bool = False,
    book: str | None = None,
    object_key: str | None = None,
    line_readings_n: int | None = None,
) -> OrderIntent:
    """写口 → 快核意图(纯函数)· 股数缺时按权重(`quantity_pct` 优先 · 否则 目标 − 已持)折算 · `book` = 写口核过之后的 `book_effective`."""
    side = "buy" if action in _BUY_ACTIONS else "sell"
    weight = quantity_pct
    if weight is None and target_position_pct is not None and side == "buy":
        weight = max(0.0, float(target_position_pct) - float(held_weight or 0.0))
    return OrderIntent(
        code=code,
        side=side,  # type: ignore[arg-type]
        shares=quantity_shares,
        price=price,
        weight=weight,
        # DEC-332 §5.4:用户坚持的单 = 人的声音(以损定仓这条 AI 自律不施 · 程序底线照拦)
        voice="owner" if user_insist else "ai",
        t_leg=bool(t_isolated),
        has_stop=stop_loss_trigger is not None,
        stop_price=None if stop_loss_trigger is None else float(stop_loss_trigger),
        queue_limit=queue_limit,
        first_seal=bool(first_seal) and side == "buy",
        sizing_target_pct=sizing_target_pct,
        rotation_funding=rotation_funding if side == "buy" else None,
        rotation_from=rotation_from,
        rotation_full_exit=bool(rotation_full_exit) and side == "buy",
        book=book if side == "buy" else None,
        object_key=object_key if side == "buy" else None,
        line_readings_n=line_readings_n if side == "buy" else None,
    )


def run_quick_check(
    conn: Any, intent: OrderIntent, *, account_id: str = "main", now: datetime | None = None
) -> QuickCheckResult:
    from src.db.desk_floors import load_context

    ctx = load_context(
        conn, code=intent.code, account_id=account_id, now=now, object_key=intent.object_key
    )
    res = quick_check(intent, ctx)
    if intent.side == "buy":
        res.facts["exposure"] = exposure_facts(conn, intent.code, res.facts)
    return res


def exposure_facts(conn: Any, code: str, facts: dict[str, Any]) -> list[str]:
    """DEC-289 W4 · 买单落下后它所在的敞口组(持仓现权重 + 本单 · 主驱动相同 ∨ 20 日超额收益 ρ ≥0.5)· 只印不拦.

    读口永不抛(读失败印「没读成」);只回含本票的那几行 —— 快核回执 / 卡面看得见「这一笔和哪几仓是同一个风险源」。
    """
    try:
        from src.analytics.main_driver import holding_positions, render_exposure_lines

        d = now_cn().date()
        pos = holding_positions(conn, d)
        eq, amt = facts.get("equity"), facts.get("amount")
        w = float(amt) / float(eq) * 100.0 if eq and amt else 0.0
        held = dict(pos)
        held[code] = held.get(code, 0.0) + w
        lines = render_exposure_lines(conn, d, list(held.items()))
    except Exception as e:  # noqa: BLE001 · 读数不许拦指令
        logger.warning(f"desk_act · 敞口读数失败 · {type(e).__name__}: {e!s:.120}")
        return [f"敞口组没读成({type(e).__name__})"]
    return [x for x in lines if code in x][:3]


def held_weight(conn: Any, code: str, account_id: str = "main") -> float | None:
    from src.db.accounts import account_equity

    r = _one(
        conn,
        "SELECT quantity_shares, COALESCE(current_price, cost_price) AS px FROM holdings "
        "WHERE account_id = %s AND code = %s AND closed_at IS NULL",
        (account_id, code),
    )
    if not r or not r.get("quantity_shares") or not r.get("px"):
        return 0.0
    eq = account_equity(account_id)
    if not eq:
        return None
    return float(r["quantity_shares"]) * float(r["px"]) / float(eq)


# ── 指令账 + 指令卡 ───────────────────────────────────────────────────


# 🔴 2026-10-23:执行官「改挂 / 改价」同一目标(10-20 ~ 10-23 六次 · 只在理由里写「请撤 X 那张」)⇒ 库里新旧两张都算独立指令,
#   三段账「照做」把同一笔卖出算两遍。`supersedes` 显式写出取代哪一张:核同票 · 同日 · 同买卖方向 · 未作废 · 那张之后没有同向成交回报
#   (有 = 部分成交过,不是改价 · 新发一张写清剩余股数),通过后把旧那张的决策标作废(三段账 / 观察视图本来就跳过作废行)。
_SUPERSEDE_REF_RE = re.compile(r"^[0-9a-f][0-9a-f-]{7,35}$")


def resolve_supersedes(
    conn: Any, ref: str, *, code: str, side: str, trade_date: Any, t_isolated: bool = False
) -> str:
    """改挂取代的旧指令 → 完整 decision_id(核 + 锁行 · 不改库)· 不成立 ⇒ DeskActError."""
    p = str(ref or "").strip().lower()
    if not _SUPERSEDE_REF_RE.match(p):
        raise DeskActError(
            f"supersedes {ref!r} 不是指令号(要完整 decision_id 或 ≥8 位十六进制前缀)"
        )
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT dd.decision_id::text AS did, dd.code, dd.action, dd.created_at, d.voided_at, "
            "d.actually_executed, COALESCE(d.t_isolated, false) AS t_isolated, "
            "EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
            "        WHERE e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL) AS filled_on_row "
            "FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
            "WHERE dd.trade_date = %s AND dd.decision_id::text LIKE %s LIMIT 2 FOR UPDATE OF d",
            (trade_date, f"{p}%"),
        )
        rows = [dict(r) for r in cur.fetchall()]
    if len(rows) != 1:
        raise DeskActError(
            f"supersedes {ref!r} 在今天的执行官指令里匹配到 {len(rows)} 条(要唯一 · 只能取代今天发过的指令)"
        )
    old = rows[0]
    old_side = "buy" if str(old["action"]) in _BUY_ACTIONS else "sell"
    if str(old["code"]) != str(code) or old_side != side:
        raise DeskActError(
            f"supersedes {old['did'][:8]} 是 {old['code']} {old_side} 指令,与本条 {code} {side} 不符(只能同票同向改挂)"
        )
    if bool(old["t_isolated"]) != bool(t_isolated):
        raise DeskActError(
            f"supersedes {old['did'][:8]}:做T 腿与普通指令不能互相取代(那张 t_isolated={bool(old['t_isolated'])})"
        )
    if old.get("voided_at") is not None:
        raise DeskActError(f"supersedes {old['did'][:8]} 已作废过(别重复取代)")
    if old.get("actually_executed") or old.get("filled_on_row"):
        raise DeskActError(
            f"supersedes {old['did'][:8]}:那张已按成交回报记过账 ⇒ 不是改价 —— 新发一张写清剩余股数"
        )
    n = same_side_fills_after(conn, code=str(code), side=side, since=old["created_at"])
    if n:
        raise DeskActError(
            f"supersedes {old['did'][:8]}:那张之后已有 {n} 笔同向成交回报 ⇒ 可能部分成交过,不是改价 —— 新发一张写清剩余股数"
        )
    return str(old["did"])


def same_side_fills_after(conn: Any, *, code: str, side: str, since: Any) -> int:
    """`since` 之后这只票同方向的成交回报笔数(未冲正)· 改挂与撤回共用一把尺(有成交 = 那张可能已部分成交过)."""
    exec_side = list(_BUY_ACTIONS if side == "buy" else _SELL_ACTIONS)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT count(*) AS n FROM decisions WHERE stock_code = %s AND decision_class = 'execution' "
            "AND actually_executed IS TRUE AND voided_at IS NULL AND action_type::text = ANY(%s) "
            "AND created_at >= %s",
            (str(code), exec_side, since),
        )
        return int((cur.fetchone() or {}).get("n") or 0)


SUPERSEDE_PENDING_REASON = "desk_supersede(执行官改挂 / 改价 · 同一目标 · 新指令同事务落库)"


def void_superseded(conn: Any, old_id: str, new_id: str | None = None) -> None:
    """被改挂取代的旧指令:决策标作废(同事务 · 快核在途 / 今日已买 / 三段账 / 观察视图都不再算它).

    在快核**之前**调(new_id 缺 · 理由先写「新指令同事务落库」):这样新指令的快核与在途读数不把旧那张算进去;
    新指令被拒 ⇒ 整笔回滚,旧那张原样。落库后用 `tag_superseded` 补新指令号。行数 ≠ 1 ⇒ 已被别的指令抢先取代。
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE decisions SET voided_at = now(), void_reason = %s "
            "WHERE decision_id = %s::uuid AND voided_at IS NULL",
            (
                f"desk_supersede → {new_id[:8]}(执行官改挂 / 改价 · 同一目标 · 不叠加)"
                if new_id
                else SUPERSEDE_PENDING_REASON,
                old_id,
            ),
        )
        if cur.rowcount != 1:
            raise DeskActError(f"supersedes {old_id[:8]} 已被别的指令取代(并发)")
    # DEC-332 §5.1 · 被改挂取代 ⇒ 不再成交(新指令被拒 ⇒ 整笔回滚 · 这一行一起回滚)
    from src.db.desk_fill import mark_withdrawn

    mark_withdrawn(conn, old_id, why="superseded(执行官改挂 / 改价 · 新指令同事务落库)")


def tag_superseded(conn: Any, old_id: str, new_id: str) -> None:
    """落库后把旧指令的作废理由补成新指令号."""
    conn.execute(
        "UPDATE decisions SET void_reason = %s WHERE decision_id = %s::uuid AND void_reason = %s",
        (
            f"desk_supersede → {new_id[:8]}(执行官改挂 / 改价 · 同一目标 · 不叠加)",
            old_id,
            SUPERSEDE_PENDING_REASON,
        ),
    )


def record_directive(
    conn: Any,
    *,
    decision_id: str,
    task_id: str,
    code: str,
    action: str,
    playbook_ref: str | None,
    parent_decision_id: str | None,
    arrival_id: int | None,
    offlist: bool,
    qc: QuickCheckResult | None,
    trade_date: Any,
    user_ack: dict[str, str] | None = None,
    basis_kind: str | None = None,
    basis_readings: Any = None,
    initiative_kind: str | None = None,
    price_trace: dict[str, Any] | None = None,
    rotation_of: str | None = None,
    book: str | None = None,
    book_effective: str | None = None,
    book_basis: dict[str, Any] | None = None,
    stop_basis: str | None = None,
) -> None:
    # 🔴 DEC-341:`book` / `book_effective` / `book_basis` / `stop_basis` 四列(迁移 0345)只对买入有值 · 卖出与旧调用方落 NULL
    # `rotation_of` 列是 uuid,而写口收「完整 UUID 或 ≥8 位前缀」⇒ 落库前解析成完整决策号(唯一命中才写 · 否则写空不报错)
    rot_full: str | None = None
    rot = str(rotation_of or "").strip().lower()
    if rot and _SUPERSEDE_REF_RE.match(rot):
        hits = conn.execute(
            "SELECT decision_id::text AS d FROM decisions WHERE decision_id::text LIKE %s LIMIT 2",
            (rot + "%",),
        ).fetchall()
        if len(hits) == 1:
            r0 = hits[0]
            rot_full = str(r0["d"] if isinstance(r0, dict) else r0[0])
    conn.execute(
        """
        INSERT INTO desk_directives (decision_id, trade_date, task_id, code, action, playbook_ref, parent_decision_id,
            arrival_id, offlist, quick_check, user_ack, basis_kind, basis_readings, initiative_kind, price_trace, rotation_of,
            book, book_effective, book_basis, stop_basis)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (decision_id) DO NOTHING
        """,
        (
            decision_id,
            trade_date,
            task_id,
            code,
            action,
            playbook_ref,
            parent_decision_id,
            arrival_id,
            offlist,
            json.dumps(qc.as_dict() if qc else {}, ensure_ascii=False, default=str),
            json.dumps(user_ack, ensure_ascii=False) if user_ack else None,
            basis_kind,
            json.dumps(basis_readings, ensure_ascii=False, default=str)
            if basis_readings is not None
            else None,
            initiative_kind if initiative_kind in INITIATIVE_KINDS else None,
            json.dumps(price_trace, ensure_ascii=False, default=str) if price_trace else None,
            rot_full,
            book,
            book_effective,
            json.dumps(book_basis, ensure_ascii=False, default=str) if book_basis else None,
            stop_basis,
        ),
    )


_INITIATIVE_CN = {
    "desk_entry": "盘中买入",
    "list": "清单(已退役)",  # 🪦 DEC-338 · 以下四个已退役 · 历史行标签(卡面照印并标已退役)
    "bench_sub": "梯队换车(已退役)",
    "line_new_first": "新主线首笔(已退役)",
    "override": "栏杆外推翻(已退役)",
    "add_intraday": "盈利仓加仓",
    "rotation": "换仓",
    "conservative": "保守",
}


def rotation_combo_line(rt: dict[str, Any]) -> str | None:
    """换仓买单卡首句:这是一笔组合决定(纯函数)· 卖单刚改过价要直说 —— 买单要过底线,卖单得可即成交,改价可能就是为了它."""
    if not rt.get("code") or rt.get("sell_shares") is None:
        return None
    if str(rt.get("price_basis") or "").startswith("今天已成交"):
        return f"🔗 组合单:{rt.get('code')} 今天已卖出到手,这张买单用的是这笔钱"
    was = rt.get("repriced_from") or []
    was_txt = f"·由 {' / '.join(f'{float(x):g}' for x in was)} 改到这个价" if was else ""
    return (
        f"🔗 组合单:先卖 {rt.get('code')} {float(rt['sell_shares']):,.0f} 股"
        f"(参考 {float(rt.get('sell_ref') or 0):g}{was_txt}),这张买单才过得了底线 —— 两张一起看"
    )


def target_touched_line(
    playbook: dict[str, Any] | None,
    facts: dict[str, Any] | None,
    *,
    price: float | None,
    side: str,
) -> str | None:
    """买入卡:夜里写的兑现价今天已到过 ⇒ 按它算的盈亏比已不是当初那笔(纯函数 · 只印不拦 · RR 不是闸 · DEC-218 D7)."""
    if side != "买入" or not isinstance(playbook, dict):
        return None
    tgt, hi = _fnum(playbook.get("realize_target")), _fnum((facts or {}).get("day_high"))
    if tgt is None or hi is None or hi < tgt:
        return None
    px, stop = _fnum(price), _fnum(playbook.get("stop"))
    rr = ""
    if px and stop and px > stop:
        rr = f" · 按它算盈亏比 {(tgt - px) / (px - stop):.2f}"
    return f"⚠️ 夜里的兑现价 {tgt:g} 今天已到过(今高 {hi:g}){rr} —— 这个数没重估,明天怎么卖要另想(只印不拦)"


# rule:arrival.ai_first
def auto_sold_today(conn: Any, code: str, trade_date: Any) -> list[dict[str, Any]]:
    """这只票今天被机器照腿代卖的指令(执行官没裁的卖出腿 · `desk_fill.auto_sell_unruled`)⇒ [{did, shares, fill_status, arrival_id}].

    读失败 ⇒ 空 + warning(只少一行提示 · 不拦卖单)。"""
    from src.db.desk_fill import UNRULED_SELL_TASK_ID

    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT dd.decision_id::text AS did, dd.fill_status, dd.arrival_id, "
                "(dd.quick_check->'facts'->>'shares')::numeric AS shares FROM desk_directives dd "
                "JOIN decisions d ON d.decision_id = dd.decision_id AND d.voided_at IS NULL "
                "WHERE dd.trade_date = %s AND dd.code = %s AND dd.task_id = %s ORDER BY dd.created_at",
                (trade_date, code, UNRULED_SELL_TASK_ID),
            )
            return [
                {
                    "did": str(r["did"]),
                    "shares": None if r.get("shares") is None else int(r["shares"]),
                    "fill_status": r.get("fill_status"),
                    "arrival_id": r.get("arrival_id"),
                }
                for r in cur.fetchall()
            ]
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 少一行提示(卖单照落)
        logger.warning(f"desk_act · 今日机器代卖读不到 {code} · {type(e).__name__}: {e!s:.80}")
        return []


_AUTO_SOLD_STATUS_CN = {
    "filled": "已成交",
    "resting": "挂着",
    "": "挂着",
    "expired_unfilled": "当日未成交",
    "voided": "已冲正",
}


def auto_sold_today_text(rows: list[dict[str, Any]]) -> str:
    """一行(纯函数):⚠️ 本票今天到价已由机器代卖 N 股(挂着 / 已成交 · 机器指令 xxxxxxxx)—— 这张是另一笔卖出."""
    parts = []
    for r in rows:
        sh = r.get("shares")
        st = _AUTO_SOLD_STATUS_CN.get(str(r.get("fill_status") or ""), str(r.get("fill_status")))
        parts.append(
            f"{'?' if sh is None else f'{int(sh):,}'} 股({st} · 机器指令 {str(r.get('did') or '')[:8]}"
            + (f" · 到价 #{r['arrival_id']}" if r.get("arrival_id") is not None else "")
            + ")"
        )
    return (
        "⚠️ 本票今天到价已由机器代卖 "
        + " + ".join(parts)
        + " —— 这张是另一笔卖出(不是补判那次到价);不想卖而代卖单还挂着 ⇒ desk_act(withdraw_directive) 撤那张"
    )


def price_trace_card_line(
    trace: dict[str, Any] | None,
    initiative_kind: str | None,
    *,
    rotation_exempt: bool | None = None,
    order_pct: float | None = None,
    purpose: str | None = None,
) -> str | None:
    """卡面一行:动作种类 · 入场类别 · 现结构价 · 机器以损定仓(只印 · 写口已核)· 换仓 · 回封 · 次日剧本 · 纯函数.

    🔴 DEC-338(W4d 第 11 组):夜里买单那一套留痕(否决门 · 夜价买点 · 买区栏杆 · 走强路径 · 线内首笔 · 本线确认 ·
    竞价确认表 · 止损改写成下限价)新指令不再写,卡面这几格一并删;旧指令的卡已推过,不重印。"""
    if not isinstance(trace, dict) and not initiative_kind:
        return None
    t = trace or {}
    bits: list[str] = []
    if initiative_kind:
        bits.append(f"动作:{_INITIATIVE_CN.get(initiative_kind, initiative_kind)}")
    if t.get("entry_class"):
        bits.append(f"入场类别:{t['entry_class']}")
    if t.get("auto_sold_today"):  # EP-A · 这只票今天到价已由机器代卖(这张是另一笔卖出)
        bits.append(auto_sold_today_text(t["auto_sold_today"]))
    live = t.get("live") or {}
    if purpose != "sell" and (live.get("sweet") is not None or live.get("confirm") is not None):
        _sweet = live.get("sweet")
        _confirm = live.get("confirm")
        bits.append(
            f"‖ 现结构价 甜点 {'—' if _sweet is None else _sweet} / "
            f"确认 {'—' if _confirm is None else _confirm}"
        )
    sz = t.get("sizing") or {}
    if sz.get("target_pct") is not None:
        tgt = float(sz["target_pct"])
        # DEC-338 · C4:上限 = 以损定仓全额(新开与加仓同核 · 加仓管「已持 + 本单」)· 宽度 = max(他写的, 2 × ATR)
        width = sz.get("width_pct", sz.get("stop_distance_pct"))
        narrow = (
            f" · 止损窄于 2 × ATR(他写 {sz.get('desk_pct')}% < 下限 {sz.get('floor_pct')}%)· 股数已按灾难止损宽度 {sz.get('width_pct')}% 算(= max(下限, 他写的宽度 + 半个日波幅)· 止损仍是他写的)"
            if sz.get("narrow")
            else ""
        )
        is_add = purpose == "add" if purpose is not None else initiative_kind == "add_intraday"
        bits.append(
            f"机器以损定仓 目标 {tgt:.1%}(宽度 {width}%{narrow})⇒ "
            + ("加仓上限 = 目标(已持 + 本单)" if is_add else "上限 = 目标")
            + (
                f" · 本单 {order_pct:.1%}" + ("(不含已持)" if is_add else "")
                if order_pct is not None
                else ""
            )
        )
    rt = t.get("rotation") or {}
    if rt.get("code"):
        head = f"换仓:卖 {rt.get('code')}(指令 {str(rt.get('decision_id') or '')[:8]}"
        if rt.get("funding") is None:  # 收尾审阅 C7:配对卖单不合格 ⇒ 不享豁免,照实印为什么
            bits.append(
                f"{head})· ⛔ 不享换仓豁免:{rt.get('why') or '配对卖单不合格'} ⇒ 停手线与档位上限照核"
            )
        elif rotation_exempt is False:
            bits.append(
                f"{head} · 资金约 ¥{float(rt['funding']):,.0f})· ⛔ 不够本单 ⇒ 不享换仓豁免(停手线与档位上限照核)"
            )
        else:
            bits.append(
                f"{head} · 资金约 ¥{float(rt['funding']):,.0f})"
                " ⇒ 买这只 · 净敞口不增 ⇒ 当日 / 周停手线与档位上限豁免(DEC-303 M1)· 先下卖单、成交后再下买单"
            )
            if _c := rotation_combo_line(rt):
                bits.insert(0, _c)
    rs = t.get("reseal") or {}
    if rs.get("event_at"):
        bits.append(
            f"回封排队:{rs.get('event_at')} 开板后回封 · 按涨停价排队(回封窗 · 快核其余底线照拦)"
        )
    nd = t.get("next_day_plan") or {}
    if nd.get("realize_target") is not None:
        # DEC-309 ③:今天买、明天才能卖 ⇒ 买单卡上写清明天怎么卖(19:05 按 gap_stop_pct 挂次日竞价离场腿)
        bits.append(
            f"🌙 次日预期表(T+1 今天卖不了):复核点 {nd.get('realize_target')} · 次日低开到 {nd.get('gap_stop_pct')}% 竞价走"
            f" · {next_day_branches_line(nd)}"
            + (f" ‖ {nd.get('base_rate')}" if nd.get("base_rate") else "")
        )
    return " · ".join(bits) if bits else None




_FILL_BUY_TYPES = ["buy", "conditional_buy"]


def same_way_history(
    conn: Any, code: str, action: str, trade_date: Any, *, now_px: float | None = None
) -> str | None:
    """同票同向指令累计一行(设计稿 C1)· 只加信息,不减卡、不截断 · 只有这一条 ⇒ None.

    从上一次这个方向成交之后算起(近 30 天)。XXXXXX / XXXXXX 10-12 ~ 10-30 各发 30 多条减仓,每张都像第一张。
    """
    side_actions = sorted(_BUY_ACTIONS if action in _BUY_ACTIONS else _SELL_ACTIONS)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT v.trade_date, v.decided_at, v.quick_check,
                   EXISTS (SELECT 1 FROM decisions f
                           WHERE f.stock_code = v.code AND f.decision_class = 'execution'
                             AND f.actually_executed IS TRUE AND f.voided_at IS NULL
                             AND f.action_type::text = ANY(%(x)s) AND f.created_at >= v.decided_at
                             AND f.created_at::date = v.trade_date) AS filled
            FROM v_desk_directive_ledger v
            JOIN decisions d ON d.decision_id = v.decision_id AND d.voided_at IS NULL
            WHERE v.code = %(c)s AND v.action = ANY(%(a)s) AND v.trade_date BETWEEN %(lo)s AND %(d)s
            ORDER BY v.decided_at
            """,
            {
                "c": code,
                "a": side_actions,
                # 成交行 action_type 无前缀(sell / reduce_50 / buy …)
                "x": _FILL_BUY_TYPES if action in _BUY_ACTIONS else list(SELL_SIDE_ACTIONS),
                "lo": trade_date - timedelta(days=30),
                "d": trade_date,
            },
        )
        rows = [dict(r) for r in cur.fetchall()]
    last_fill = max((i for i, r in enumerate(rows) if r.get("filled")), default=-1)
    rows = rows[last_fill + 1 :]
    if len(rows) < 2:
        return None
    first = rows[0]
    px = ((first.get("quick_check") or {}).get("facts") or {}).get("ref_price")
    head = f"这是第 {len(rows)} 条同向指令 · 首条 {first['decided_at']:%m-%d %H:%M}"
    if not px:
        return head
    tail = f" @{float(px):g}"
    if now_px:
        tail += f" · 至今 {(float(now_px) / float(px) - 1) * 100:+.1f}%"
    return head + tail


# rule:desk.directive_price_range
def directive_card(
    *,
    decision_id: str,
    task_id: str,
    code: str,
    name: str | None,
    action: str,
    quantity_shares: int | None,
    price: float | None,
    stop: float | None,
    reasons: list[str],
    playbook_ref: str | None,
    qc: QuickCheckResult | None,
    playbook: dict[str, Any] | None,
    offlist: bool,
    order_style: str | None = None,
    full_exit: bool = False,
    user_ack: dict[str, str] | None = None,
    basis_kind: str | None = None,
    basis_readings: Any = None,
    price_trace: dict[str, Any] | None = None,
    initiative_kind: str | None = None,
    supersedes: list[str] | str | None = None,
    same_way_line: str | None = None,
) -> Any:
    from src.feishu.cards import CardPayload

    side = "买入" if action in _BUY_ACTIONS else "卖出"
    qty = f" {quantity_shares:,} 股" if quantity_shares else ""
    rng = directive_range(price_trace)
    if rng is not None:
        # 🔴 设计稿 §G(2026-11-09用户拍板 ⑤):指令给区间 + 方向 · 区间内成交 = 照做(股数按上沿定 · 止损仍是一条线)
        px = f" · {'可下区间' if side == '买入' else '卖区'} {rng['lo']:g}~{rng['hi']:g} · {rng.get('direction_cn') or ''}"
    elif order_style == "counterparty":
        px = f" · 对手价(参考 {price})" if price else " · 对手价"
    else:
        px = f" ≤{price}" if (price and side == "买入") else (f" ≥{price}" if price else "")
    # 🔴 W7b B4(DEC-338 · 卡面渲染行 · 不动判定):清单外标与用户拍板凭据(清单外才有)已随清单退役;
    #    盘中买入没有剧本条款 ⇒ 首行只印场次(卖出照旧「剧本条款:X · 场次 Y」)
    lines = [
        f"剧本条款:{playbook_ref or '—'} · 场次 {task_id}"
        if (side != "买入" or playbook_ref)
        else f"场次 {task_id}",
        *[str(r)[:300] for r in reasons[:3]],
    ]
    _ = (offlist, user_ack)  # 签名照留(调用方照传)· 卡面不再印
    if rng is not None:
        lines.insert(
            0,
            (
                f"{'可下区间' if side == '买入' else '卖区'} {rng['lo']:g} ~ {rng['hi']:g} · {rng.get('direction_cn') or ''}"
                + (
                    f" · 股数按上沿 {rng['hi']:g} 定(执行官自己定的区间 · 设计稿 §G)"
                    if side == "买入"
                    else f" · 区间内都可卖(最低 {rng['lo']:g})"
                )
                + " · 区间内成交 = 照做(区间外按最近一端记偏离)· 止损 / 证伪仍是一条线"
            ),
        )
    from src.feishu.directive_view import cited_lines, cited_summary, five_row_lines, is_five_rows

    if is_five_rows(basis_readings):
        # W7b B4:买入五行逐行 + 机器核对所引读数(他写的值 · 真值 · 截点 · 过没过 · `price_trace.cited`)
        lines.append("依据:执行官裁量 · 买入五行")
        # 展示面(包 F):卡上「实际按哪本账」与「股数上限四个数」两格要指令账留痕与快核事实才有值
        lines += five_row_lines(
            basis_readings,
            price_trace=price_trace,
            qc_facts=(qc.facts if qc is not None else None),
        )
        _cited = (price_trace or {}).get("cited") if isinstance(price_trace, dict) else None
        _cs = cited_summary(_cited)
        lines.append(
            f"机器核对 · {_cs}"
            if _cs
            else "机器核对 · 所引读数:指令账没有核对结果(price_trace.cited 缺)"
        )
        lines += [f"　· {x}" for x in cited_lines(_cited)]
    elif _bl := basis_card_line(basis_kind, basis_readings):
        lines.append(_bl)  # DEC-287 D-1:依据类印卡面(段 C 当晚按它打分)
    _sups = [supersedes] if isinstance(supersedes, str) else list(supersedes or [])
    if _sups:
        lines.append(
            f"↻ 取代指令 {' / '.join(s[:8] for s in _sups)}:"
            f"{'那张' if len(_sups) == 1 else '那几张'}请撤掉,只挂这一张(同一目标 · 不叠加)"
        )
    if order_style == "counterparty":
        lines.append(
            f"下单方式:**对手价**{side}(参考价 {price} 只是发指令时的价 · 别挂限价等价格回来)"
            if price
            else f"下单方式:**对手价**{side}"
        )
    elif order_style == "limit" and price:
        lines.append(f"下单方式:限价 {'≤' if side == '买入' else '≥'}{price}")
    if stop is not None and not full_exit:
        lines.append(f"止损 {stop}(硬止损一直挂着 · 盘中只升不降)")
    elif full_exit:
        lines.append("整仓卖出 ⇒ 该仓的止损 / 保护腿随仓收口")
    # W7b B4:剧本买点 · 今日首笔 · 当场放弃是夜里买单的剧本行(DEC-338 退场)⇒ 买入卡不再印;卖出卡照旧
    if playbook and side != "买入":
        bz = playbook.get("buy_zone")
        if bz:
            # 与作战计划首屏同一写法(`battle_plan_lines._pct` · 两个答案并排:目标 = 值不值得买多大 · 今日首笔 = 今天装多少)
            from src.fetch.battle_plan_lines import _pct

            if playbook.get("target_pct"):
                lines.append(
                    f"剧本买点 {bz[0]}~{bz[1]} · 目标 {_pct(playbook.get('target_pct'))} · "
                    f"今日首笔 {_pct(playbook.get('first_tranche_pct'))}"
                )
            else:
                lines.append(
                    f"剧本买点 {bz[0]}~{bz[1]} · 庭写首笔 {_pct(playbook.get('first_tranche_pct'))}"
                    "(剧本没写目标仓位 ⇒ 股数按下行机器以损定仓 · DEC-289 P9-c)"
                )
        if playbook.get("abandon"):
            lines.append("当场放弃:" + " · ".join(str(x) for x in playbook["abandon"][:3]))
    _f = (qc.facts or {}) if qc is not None else {}
    _amt, _eq = _f.get("amount"), _f.get("equity")
    if _tl := target_touched_line(playbook, _f, price=price, side=side):
        lines.append(_tl)
    if _pl := price_trace_card_line(
        price_trace,
        initiative_kind,
        rotation_exempt=_f.get("rotation_exempt") if qc is not None else None,
        order_pct=float(_amt) / float(_eq) if _amt and _eq else None,
        purpose=getattr(qc, "purpose", None),
    ):
        lines.append(_pl)
    if qc is not None:
        lines.append(qc.line())
        for _ex in (qc.facts or {}).get("exposure") or []:
            lines.append(f"敞口组(只印 · DEC-289 W4):{_ex}")
    if same_way_line:
        lines.append(same_way_line)
    lines.append(
        f"指令决策 {decision_id[:8]}(DEC-332 · 行情可成交即由机器记成交 · 不用回报 · 系统不下真实委托)"
    )
    # 🔴 全盘复盘 12-03 路 D(D-2):卡片 2.0 版面(第一屏 买卖 · 票 · 股数价 · 状态标签 · 表格 · 五行全文折叠)—— 只加版面,上面的原文行一字不动
    from src.feishu.directive_view import directive_card_view

    _view = directive_card_view(
        side=side,
        code=code,
        name=name,
        task_id=task_id,
        decision_id=decision_id,
        quantity_shares=quantity_shares,
        price=price,
        stop=stop,
        basis_readings=basis_readings,
        price_trace=price_trace,
        qc_facts=(qc.facts if qc is not None else None),
        order_style=order_style,
        full_exit=full_exit,
        rng=rng,
    )
    return CardPayload(
        view=_view,
        template="H",
        urgency="urgent",
        title=f"🎯 执行官指令 · {side} {name or ''}({code}){qty}{px}"[:200],
        info_lines=lines,
        guidance=[
            "这条指令已过本地快核(DEC-283 K3)· 行情能成交就直接记成交(DEC-332 · 成交价 = 那一刻的现价)",
            "有意见在作战台说:执行官先自己判断 · 一致即执行 · 有分歧先说建议 · 你坚持就照办(basis_kind=user_insist)",
        ],
        project_action_block=f"🎯 执行官指令(DEC-283 · DEC-332 直接成交 · 指令决策 {decision_id[:8]})",
        priority="urgent",
    )


def apply_fill_to_card(payload: Any, fill: dict[str, Any] | None) -> Any:
    """即时成交结果写进卡面(标题前缀 + 一行事实)· 没核(旧纪元 / 读失败)⇒ 原样."""
    from src.db.desk_fill import fill_card_lines, fill_title_prefix

    prefix = fill_title_prefix(fill)
    extra = fill_card_lines(fill)
    if not prefix and not extra:
        return payload
    from src.core import arrival_router as ar

    d = ar.payload_to_dict(payload)
    return ar.payload_from_dict(ar._with_header(d, title_prefix=prefix, lines=extra))


# rule:stop.two_kinds
def push_directive(
    *,
    decision_id: str,
    payload: Any,
    arrival_id: int | None,
    verdict: str | None,
    by: str,
    reason: str,
    playbook_ref: str | None,
    quick_line: str | None,
    send: Any = None,
    t_leg: bool = False,
    fill: dict[str, Any] | None = None,
) -> str:
    """推一张卡并回写送达时刻;有 arrival_id ⇒ 推「执行官裁定卡」(带机械到价事实)并结掉待判行 —— 只推一张.

    `fill` = 即时成交结果(DEC-332 · `desk_fill.fill_one`)⇒ 标题改成 ✅ 已成交 / ⏳ 挂单中(两种卡同一写法)。
    """
    from src.core import arrival_router as ar
    from src.db.pool import db_session

    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    status = "not_sent"
    kept_note: str | None = None
    try:
        with db_session() as conn:
            arrival = ar.get_arrival(conn, arrival_id) if arrival_id else None
            # 🔴 派工单 CFIX 第 5 条:灾难止损到价行只认「卖完此刻可卖 ∧ 对手价 / 限价不高于现价」的卖出指令结行 ——
            #    少卖 / 挂高价的照收(他可以先卖一部分),但到价行不结:窗到机器照腿把剩下的清掉(修前凡带 arrival_id 就结行)
            if arrival is not None and verdict == "sell":
                kept_note = disaster_arrival_kept(conn, arrival, decision_id=decision_id, fill=fill)
            if arrival is not None and kept_note is not None:
                from src.core import arrival_router as _ar

                status = str(
                    send(
                        _ar.payload_from_dict(
                            _ar._with_header(
                                _ar.payload_to_dict(apply_fill_to_card(payload, fill)),
                                title_prefix="🧯 灾难止损到价没结 · ",
                                lines=[kept_note],
                            )
                        ),
                        f"{DIRECTIVE_KEY_PREFIX}:{decision_id}",
                    )
                )
            elif arrival is not None:
                row = conn.execute(
                    f"UPDATE desk_arrival_pending SET {ar.RESOLVE_STATUS_SQL}, {ar.KEEP_FIRST_VERDICT_SQL}, "
                    "verdict = %s, verdict_by = %s, "
                    "verdict_at = now(), verdict_reason = %s, decision_id = %s, pushed_at = COALESCE(pushed_at, now()) "
                    "WHERE arrival_id = %s RETURNING status",
                    (verdict, by, reason[:500], decision_id, arrival_id),
                ).fetchone()
                conn.commit()
                st_after = (row.get("status") if isinstance(row, dict) else row[0]) if row else None
                late = st_after == "timeout_pushed"
                card = ar.verdict_card(
                    arrival,
                    verdict=verdict or ("buy" if "买" in str(payload.title) else "sell"),
                    by=by,
                    reason=reason,
                    playbook_ref=playbook_ref,
                    quick_line=quick_line,
                    decision_id=decision_id,
                    late=late,
                )
                status = str(
                    send(apply_fill_to_card(card, fill), f"{ar.VERDICT_KEY_PREFIX}:{arrival_id}")
                )
            else:
                _prefix = DIRECTIVE_T_KEY_PREFIX if t_leg else DIRECTIVE_KEY_PREFIX
                status = str(send(apply_fill_to_card(payload, fill), f"{_prefix}:{decision_id}"))
            conn.execute(
                "UPDATE desk_directives SET card_sent_at = now() WHERE decision_id = %s",
                (decision_id,),
            )
            conn.commit()
    except Exception as e:  # noqa: BLE001 · 推卡失败不回滚已落库的指令(回执说破)
        logger.error(
            f"desk_act · 指令卡推送失败 {decision_id[:8]} · {type(e).__name__}: {e!s:.160}"
        )
        status = f"failed:{type(e).__name__}"
    return f"{status} · {kept_note}" if kept_note else status


#: 灾难止损到价行结行要读的这张指令(股数 · 下单方式 · 限价)· 与 `desk_fill._SQL_INFLIGHT` 同几列(那张只收在途的 · 这里成交了也要读)
_SQL_DIRECTIVE_ORDER = """
SELECT dd.code, dd.action, d.action_type::text AS pg_action, d.source_chain ->> 'price' AS px,
       d.source_chain ->> 'quantity_shares' AS qs, dd.quick_check -> 'facts' ->> 'shares' AS qc_shares,
       dd.quick_check -> 'facts' ->> 'ref_price' AS qc_ref, COALESCE(d.account_id, 'main') AS acct,
       (SELECT e ->> 'order_style' FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
         WHERE e ->> 'audit' = 'dec283_directive' ORDER BY e ->> 'at' DESC LIMIT 1) AS order_style
  FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id
 WHERE dd.decision_id = %s::uuid
"""


# rule:stop.two_kinds
def disaster_arrival_close_problem(
    *,
    shares: float | None,
    sellable: float | None,
    counterparty: bool,
    limit: float | None,
    price_now: float | None,
    filled: bool,
) -> str | None:
    """这张卖出指令能不能结掉灾难止损的到价行(纯函数 · 派工单 CFIX 第 5 条)→ 不能结的原因 | None(能结).

    灾难止损只能提前卖(`stop.two_kinds`):结行 = 股数 ≥ 此刻可卖股数(已成交的按成交前算)∧(已成交 / 对手价 / 限价不高于现价)。
    读不出股数 / 限价单读不到现价 ⇒ 不结(核不了就不替机器放弃全清)。
    """
    if shares is None:
        return "这张指令的股数读不出"
    if sellable is not None and shares + 0.5 < sellable:
        return f"只卖 {shares:,.0f} 股 < 此刻可卖 {sellable:,.0f} 股"
    if filled or counterparty:
        return None
    if limit is None:
        return None
    if price_now is None:
        return f"限价 {limit:g} · 现价读不到(核不了是不是不高于现价)"
    if limit > price_now + 1e-6:
        return f"限价 {limit:g} 高于现价 {price_now:g}(到不了价)"
    return None


# rule:arrival.ai_first
# rule:stop.two_kinds
def disaster_arrival_kept(
    conn: Any, arrival: dict[str, Any], *, decision_id: str, fill: dict[str, Any] | None
) -> str | None:
    """灾难止损到价行 ∧ 这张卖出指令结不了它 ⇒ 记进到价行 `facts.disaster_not_closed` 并返卡上那一句;别的情形 ⇒ None(照旧结行).

    此刻可卖 = 现在的今日可卖 + 这张刚成交的股数(按下单那一刻算 · `desk_fill._sellable` 同一口径)。
    """
    from src.db import desk_fill as df

    facts = arrival.get("facts") if isinstance(arrival.get("facts"), dict) else {}
    if (facts or {}).get("category") != "disaster_stop" or arrival.get("side") != "sell":
        return None
    row = _one(conn, _SQL_DIRECTIVE_ORDER, (decision_id,))
    if row is None:
        return None
    filled = bool(fill) and str((fill or {}).get("status") or "") == df.FS_FILLED
    sold = df._f((fill or {}).get("shares")) if filled else None
    limit, cpty = df.directive_limit(row)
    d = now_cn().date()
    sellable_now = df._f(df._sellable(conn, str(row["code"]), str(row.get("acct") or "main"), d))
    shares = sold if filled else df.directive_shares(conn, row)[0]
    sellable = (
        None if sellable_now is None else sellable_now + (float(sold or 0.0) if filled else 0.0)
    )
    why = disaster_arrival_close_problem(
        shares=shares,
        sellable=sellable,
        counterparty=cpty,
        limit=limit,
        price_now=None if filled else df._f((fill or {}).get("price")),
        filled=filled,
    )
    if why is None:
        return None
    dl = arrival.get("deadline_at")
    dl_txt = (
        dl.astimezone(now_cn().tzinfo).strftime("%H:%M:%S") if isinstance(dl, datetime) else "—"
    )
    note = (
        f"🧯 灾难止损到价 #{arrival.get('arrival_id')} 没结:这张卖单{why} ⇒ 指令照收(先卖这一部分)· "
        f"窗到({dl_txt})机器照腿把剩下的清掉 —— 灾难止损只能提前卖完,不能少卖 / 挂高价(派工单 CFIX 第 5 条)"
    )
    conn.execute(
        "UPDATE desk_arrival_pending SET facts = COALESCE(facts, '{}'::jsonb) || jsonb_build_object("
        "'disaster_not_closed', COALESCE(facts->'disaster_not_closed', '[]'::jsonb) || %s::jsonb) "
        "WHERE arrival_id = %s",
        (
            json.dumps(
                [{"did": decision_id, "why": why, "at": now_cn().isoformat(timespec="seconds")}],
                ensure_ascii=False,
            ),
            int(arrival["arrival_id"]),
        ),
    )
    conn.commit()
    logger.warning(f"desk_act · {row['code']} {note}")
    return note


# ── desk_act 各操作 ───────────────────────────────────────────────────


# rule:desk.two_stage_window
def timed_clause_watch_cap(
    playbook: dict[str, Any] | None, playbook_ref: str | None, now: datetime
) -> tuple[int | None, str | None]:
    """A.11-5 M-2(纯函数):引的放弃条款以「HH:MM」开头且还没到点 ⇒ 返 (可看到该时点的分钟数 ≤ WATCH_MAX_MIN_TIMED_CLAUSE, 'HH:MM');否则 (None, None).

    DEC-286 ④ 写口拒「提前用放弃条款」(600851 10:00 条款 09:32 被用来撤单);退役 wait 之后执行官在那半小时里没有「现在不买」的正当裁定 ——
    这条给它:看到条款时点,腿不消耗,到点仍没裁 ⇒ 直推原卡一次。
    """
    from src.core import arrival_router as ar

    ref = str(playbook_ref or "").strip()
    if not ref or not isinstance(playbook, dict):
        return None, None
    text = playbook_ref_text(playbook, ref)
    # 🔴 DEC-328 ③:确认门(「HH:MM 前 线封板 < N 家」)⇒ 看窗一直放到那个时点(上限 = 晚确认截止 14:30 · 晚确认已随 DEC-338 退役、这个常量照用 · 不受 60 分钟线)
    gate = confirm_gate_due(text, now)
    if gate:
        from src.db.battle_plan import LATE_CONFIRM_BY_MAX

        end = min(gate, LATE_CONFIRM_BY_MAX)
        due = now.replace(hour=int(end[:2]), minute=int(end[3:]), second=0, microsecond=0)
        secs = (due - now).total_seconds()
        return max(1, int(secs // 60) + (1 if secs % 60 else 0)), end
    hhmm = clause_time_not_reached(text, now)
    if not hhmm:
        m = _REL_MINUTES_RE.search(text or "")
        if not m:
            return None, None
        mins = int(m.group(1))
        if mins <= ar.WATCH_MAX_MIN:
            return None, None
        return min(mins, ar.WATCH_MAX_MIN_TIMED_CLAUSE), f"{mins} 分钟"
    due = now.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
    mins = int((due - now).total_seconds() // 60) + (1 if (due - now).total_seconds() % 60 else 0)
    return max(1, min(mins, ar.WATCH_MAX_MIN_TIMED_CLAUSE)), hhmm


# rule:desk.two_stage_window
def watch_deadline(
    now: datetime, watch_minutes: int | None, *, cap: int | None = None, cap_why: str | None = None
) -> datetime:
    """「看 N 分钟」的到期时刻(纯函数 · DEC-287 D-5)· N 缺 ⇒ 取上限 · N 不在 [1, 上限] ⇒ 拒.

    上限默认 WATCH_MAX_MIN;引了带时点的放弃条款时由调用方传 `cap`(看到该时点 · A.11-5)。
    """
    from src.core import arrival_router as ar

    limit = int(cap) if cap else ar.WATCH_MAX_MIN
    n = limit if watch_minutes is None else int(watch_minutes)
    if not (1 <= n <= limit):
        why = f"(引 {cap_why} 条款可看到该时点 · 上限 {limit} 分钟)" if cap else ""
        raise DeskActError(
            f"watch_minutes 须在 1~{limit} 分钟(收到 {watch_minutes}){why}· DEC-287 D-5:看超过上限 = 等,"
            "等不是裁定 —— 到期前裁 买 / 放弃"
        )
    return now + timedelta(minutes=n)


def arrival_playbook(conn: Any, arrival: dict[str, Any]) -> dict[str, Any] | None:
    """到价行所属买单的剧本(`trade_plans.playbook` · 没 plan_id / 读不到 ⇒ None)."""
    pid = arrival.get("plan_id")
    if not pid:
        return None
    try:
        with conn.transaction():
            r = _one(conn, "SELECT playbook FROM trade_plans WHERE plan_id = %s::uuid", (str(pid),))
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 按无剧本(看窗上限退回 5 分钟)
        logger.warning(f"desk_act · 到价剧本读不到 · {type(e).__name__}: {e!s:.100}")
        return None
    pb = (r or {}).get("playbook")
    return pb if isinstance(pb, dict) else None


# rule:desk.two_stage_window
# rule:desk.execute_night_buy(DEC-338 退场:买入腿到价的放弃 / 看窗随买单退 · 执行点留给文本主包删)
#: 灾难止损到价时不收的裁法(DEC-341 · 主稿 4B-1 ①「盘中到价即走」· 主会话口径 15)
DISASTER_STOP_BLOCKED_VERDICTS: frozenset[str] = frozenset({"hold", "watch"})


# rule:stop.two_kinds
def disaster_stop_verdict_block(arrival: dict[str, Any] | None, verdict: str) -> str | None:
    """灾难止损到价 ∧ 裁「暂不卖 / 看 N 分钟」⇒ 返回拒收的话;别的情形 ⇒ None(纯函数).

    # rule:stop.two_kinds
    灾难止损是算股数用的那条底(成交价 − k × ATR20 · 风险预算用尽的那个价):它仍先到执行官(契约:到价腿先交执行官),
    但他只能提前卖,不能裁不卖、也不能再看几分钟 —— 窗过机器全清。结构止损(买点错了的那个位置)才由他按读数判。
    """
    if verdict not in DISASTER_STOP_BLOCKED_VERDICTS:
        return None
    facts = (arrival or {}).get("facts")
    if not isinstance(facts, dict) or facts.get("category") != "disaster_stop":
        return None
    return (
        f"灾难止损到价不收 verdict='{verdict}':它是算股数用的那条底(风险预算用尽的价)⇒ 只能现在卖"
        "(record_decision(…, arrival_id=本到价) 下卖出指令)或不裁(窗过机器全清);"
        "「暂不卖 / 再看几分钟」只对结构止损与复核点有效(DEC-341 · 两种止损)"
    )


def arrival_verdict(
    conn: Any,
    *,
    task_id: str,
    arrival_id: int,
    verdict: str,
    reason: str,
    playbook_ref: str | None,
    decision_id: str | None = None,
    watch_minutes: int | None = None,
    now: datetime | None = None,
    send: Any = None,
) -> dict[str, Any]:
    """到价裁定:看 N 分钟(DEC-287 D-5)/ 放弃 / 暂不兑现(买 / 卖 走 `record_decision(arrival_id=…)` 一并裁)· `wait` 已退役.

    🔴 DEC-287 D-5(2026-10-13用户拍板)· `watch`:90 秒第一段里答(略)⇒ 待判行**不结**(🔴 A.9 ③:status
    awaiting_ai → **watching**)、`deadline_at` / `watch_until` 延到 N 分钟后、**腿不消耗**(`leg_consumed=false` · 到期仍无裁定 ⇒
    15 秒扫描直推原执行卡一次 ⇒ timeout_pushed);每次到价只许看一次;只用于买入腿;原卡已超时直推的不许再看。
    🔴 A.9 ①(用户2026-10-14 拍板):`wait` 退役 —— 10-13 实证(略)回 `leg_consumed=true` 后 600851 突破腿 / 002441 回踩腿不再响,
    「看」就是为了不丢那张卡;传 `wait` 拒收并指路 `watch`(历史行的 wait 不动)。
    """
    from src.core import arrival_router as ar

    if task_id not in INTRADAY_TASKS:
        raise DeskActError(f"arrival_verdict 只属盘中执行官场次 {sorted(INTRADAY_TASKS)}")
    if verdict in ar.RETIRED_VERDICTS:
        raise DeskActError(
            f"verdict='{verdict}' 已退役(DEC-287 D-5 ·用户2026-10-14 拍板):90 秒内只收 buy 买 / watch 看 N 分钟(≤{ar.WATCH_MAX_MIN} · "
            "腿不消耗 · 到期仍无裁定才直推原卡)/ abandon 放弃 —— 要再看几分钟用 verdict='watch', watch_minutes=N;「等」= 丢扳机"
        )
    if verdict not in ar.VERDICT_LABELS:
        raise DeskActError(f"verdict 须 ∈ {sorted(set(ar.VERDICT_LABELS) - ar.RETIRED_VERDICTS)}")
    if len(str(reason or "").strip()) < 10:
        raise DeskActError("reason ≥10 字(哪条剧本条款 + 读数 + 时点 · 段 C 复盘要看)")
    arrival = ar.get_arrival(conn, arrival_id)
    if arrival is None:
        raise DeskActError(f"到价 #{arrival_id} 不存在")
    if verdict in ("watch", "abandon") and arrival.get("side") == "buy":
        raise DeskActError(
            f"verdict='{verdict}' 对买入腿已退役(DEC-338):买入腿到价不再交执行官 —— 此刻不买 ⇒ "
            "desk_act(op='pass', event_ref=… 或 line_key=…, reason=带读数的一句);要买直接下 desk_entry 指令"
        )
    _why = disaster_stop_verdict_block(arrival, verdict)
    if _why:
        raise DeskActError(_why)
    if verdict == "watch":
        return _arrival_watch(
            conn,
            arrival=arrival,
            task_id=task_id,
            reason=reason,
            playbook_ref=playbook_ref,
            watch_minutes=watch_minutes,
            now=now or now_cn(),
            send=send,
        )
    if verdict in ("buy", "sell"):
        if not decision_id:
            raise DeskActError(
                "买 / 卖 裁定要先落指令:record_decision(…, arrival_id=本到价) —— 那一步会推带到价事实的卡并结掉本行"
            )
        return {
            "arrival_id": arrival_id,
            "note": "买 / 卖 已由 record_decision(arrival_id) 一并裁定",
        }
    if verdict == "hold" and arrival.get("side") != "sell":
        raise DeskActError(
            "「暂不卖 / 暂不兑现」只用于卖出腿(兑现腿 · 保护卖出腿);买入腿用 看 N 分钟(watch)/ 放弃"
        )
    if (
        verdict == "hold"
        and arrival.get("leg_kind") == "protect"
        and not _HAS_DIGIT_RE.search(str(reason or ""))
    ):
        raise DeskActError(
            "保护卖出腿到价「暂不卖」必带读数(reason 里写数字或时点 · 如「10:12 回到 7.20 上方 · 5 分钟大单净买 +800 万 · 跌破 7.10 再卖」)"
            "—— 止损到价不卖是要复盘的判断(DEC-332 §5.2)"
        )
    if verdict == "abandon":
        # 🔴 DEC-338:买入腿到价不再交执行官 ⇒「放弃」这一裁决退场(放弃四类随买单退);此刻不买走放过账
        raise DeskActError(
            "verdict='abandon' 已退役(DEC-338):买入腿到价不再交执行官 —— 被叫醒而此刻不买 ⇒ "
            "desk_act(op='pass', event_ref=… 或 line_key=…, reason=带读数的一句);卖出腿用 sell / watch / hold"
        )

    out: dict[str, Any] = {"arrival_id": arrival_id, "verdict": verdict}
    extra_line: str | None = None
    if verdict == "hold":
        # 🔴 2026-11-12(钱的路径 cc19113d7 配合):这次到价执行官没裁 ⇒ 机器已照腿代卖;代卖单还挂着(跌停封死等)而执行官现在裁「暂不卖」
        #    ⇒ 只记裁定不会撤单 —— 回执与卡头明说那张还在挂、要不卖须撤回它
        _auto = (
            (arrival.get("facts") or {}).get("auto_sell")
            if isinstance(arrival.get("facts"), dict)
            else None
        )
        if isinstance(_auto, dict) and _auto.get("did"):
            _st = _one(
                conn,
                "SELECT fill_status FROM desk_directives WHERE decision_id = %s::uuid",
                (str(_auto["did"]),),
            )
            _fs = str((_st or {}).get("fill_status") or "")
            if _st is not None and _fs in ("", "resting"):
                extra_line = (
                    f"⚠️ 机器代卖单 {str(_auto['did'])[:8]} 还在挂 · 要不卖须撤回它"
                    f"(desk_act op='withdraw_directive', decision_id={_auto['did']})—— 本裁定只记账,不撤单"
                )
                out["auto_sell_resting"] = str(_auto["did"])
                out["warnings"] = [extra_line]
            elif _fs:
                out["auto_sell_status"] = _fs
    late = arrival.get("status") == "timeout_pushed"
    card = ar.verdict_card(
        arrival,
        verdict=verdict,
        by=task_id,
        reason=reason,
        playbook_ref=playbook_ref,
        quick_line=extra_line,  # 卡头附加行(「等」时腿已消耗的提醒 ·用户也要知道机器不会再响)
        decision_id=None,
        late=late,
    )
    conn.execute(
        f"UPDATE desk_arrival_pending SET {ar.RESOLVE_STATUS_SQL}, {ar.KEEP_FIRST_VERDICT_SQL}, "
        "verdict = %s, verdict_by = %s, verdict_at = now(), verdict_reason = %s, pushed_at = COALESCE(pushed_at, now()) "
        "WHERE arrival_id = %s",
        (verdict, task_id, reason[:500], arrival_id),
    )
    if late:  # 🔴 R3②(2026-11-16):到期之后的晚裁也记进 facts.late_answers(读方一处念 · `arrival_router.late_answer`)
        try:
            with (
                conn.transaction()
            ):  # 保存点:记不上不挡裁定(读方另从 verdict_at ≥ pushed_at 认晚裁)
                ar.append_late_answer(
                    conn,
                    arrival_id,
                    ar.late_answer_entry(verdict, by=task_id, text=reason, ref=playbook_ref),
                )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"desk_act · 晚裁没落进到价 #{arrival_id} late_answers · {type(e).__name__}: {e!s:.80}"
            )
    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    out["card"] = str(send(card, f"{ar.VERDICT_KEY_PREFIX}:{arrival_id}"))
    out["late"] = late
    return out


def _arrival_watch(
    conn: Any,
    *,
    arrival: dict[str, Any],
    task_id: str,
    reason: str,
    playbook_ref: str | None,
    watch_minutes: int | None,
    now: datetime,
    send: Any,
) -> dict[str, Any]:
    """「看 N 分钟」(DEC-287 D-5 第二段窗)· 待判行不结 · 延期 · 推一张「看到 HH:MM」卡 · 腿不消耗."""
    from src.core import arrival_router as ar

    arrival_id = int(arrival["arrival_id"])
    # 🔴 DEC-332 §5.2:卖出腿(兑现 · 保护)也先交执行官 ⇒ 「看 N 分钟」买卖两侧都收(看完仍无裁定 ⇒ 不成交 · 推 P0 卡叫人)
    status = str(arrival.get("status"))
    wu = arrival.get("watch_until")
    wu_txt = wu.strftime("%H:%M") if isinstance(wu, datetime) else "—"
    if status == "watching":
        raise DeskActError(
            f"到价 #{arrival_id} 已看过一次(到 {wu_txt})· 每次到价只许看一次(DEC-287 D-5)⇒ "
            + (
                "看窗里本线已确认 ∧ 本票续强就买;没出现不必裁放弃(清单单当天照旧有效 · 之后本票条件 / 线确认事件出现机器照常叫醒 · "
                "2026-11-12)· 引条款 / 客观事件才放弃"
                if str(arrival.get("side") or "") == "buy"
                else "到期前裁 卖 / 暂不卖(带读数)"
            )
        )
    if status != "awaiting_ai":
        raise DeskActError(
            f"到价 #{arrival_id} 已是 {status}(原卡已直推 / 已裁过)⇒ 看窗无意义:到买点直接 "
            "record_decision(arrival_id=…) 下指令,或 abandon"
        )
    if wu is not None:  # 理论上到不了(watching 已拦);守着「同一到价只看一次」不被别的路径绕开
        raise DeskActError(
            f"到价 #{arrival_id} 已看过一次(到 {wu_txt})· 每次到价只许看一次(DEC-287 D-5)"
        )
    # 🔴 A.11-5 M-2:引的放弃条款带 HH:MM 且未到点 ⇒ 可看到该时点(≤ WATCH_MAX_MIN_TIMED_CLAUSE)
    _pb = arrival_playbook(conn, arrival)
    cap, cap_hhmm = timed_clause_watch_cap(_pb, playbook_ref, now)
    until = watch_deadline(
        now, watch_minutes, cap=cap, cap_why=f"{playbook_ref}「{cap_hhmm}」" if cap else None
    )
    # 🪦 W4d 回修 F9(评审 A1):「引确认门 ⇒ 等到 HH:MM 再判 · 到点机器按线门重核 / 记只放弃今天」(DEC-328 ③)是买入腿的
    #    概念,读方(到期重核段)随到价路由买入半删了 —— 买入腿到价不再交执行官 ⇒ 走到这里的都是卖出行 ⇒ 不再写 `gate_wait`
    #    这一格、不再回那句(到期照普通卖出走:没裁 ⇒ 机器照腿代卖)
    gate_fact: dict[str, Any] | None = None
    # 🔴 A.9 ③:看窗 = 独立状态 watching(面板 / 段 C / 事件流读口能区分「待判」与「看中」)· 到期扫描两态都扫
    # 🔴 A.11-7 M-4(评审):UPDATE 核 rowcount —— 与 15 秒扫描的 FOR UPDATE 撞上(刚被直推成 timeout_pushed)或被别的路径结掉时,
    #    WHERE status='awaiting_ai' 命不中 ⇒ 不许还回「看到 HH:MM」并推卡;leg_consumed 读 RETURNING 的真状态,不写死
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE desk_arrival_pending SET status = 'watching', verdict = 'watch', verdict_by = %s, verdict_at = %s, "
            "verdict_reason = %s, watch_until = %s, deadline_at = %s, "
            "facts = COALESCE(facts, '{}'::jsonb) || COALESCE(%s::jsonb, '{}'::jsonb) "
            "WHERE arrival_id = %s AND status = 'awaiting_ai' RETURNING status",
            (
                task_id,
                now,
                reason[:500],
                until,
                until,
                json.dumps(gate_fact, ensure_ascii=False) if gate_fact else None,
                arrival_id,
            ),
        )
        _upd = cur.fetchone()
    if _upd is None:
        fresh = ar.get_arrival(conn, arrival_id) or {}
        raise DeskActError(
            f"到价 #{arrival_id} 没能转成 watching(此刻 status={fresh.get('status')} · 多半是 15 秒扫描刚把它直推了,或已被别的路径结掉)"
            "⇒ 原卡已在用户手上:到买点直接 record_decision(arrival_id=…) 下指令,或 abandon;不要再看"
        )
    leg_consumed = str(_upd.get("status")) != "watching"
    note = (
        f"👀 看到 {until:%H:%M}(status=watching):待判行不结、腿不消耗 —— 到期前 record_decision(arrival_id={arrival_id}) 卖 或 "
        "arrival_verdict(hold · 暂不卖 · 带读数);到期仍无裁定 ⇒ 机器照腿代卖(DEC-332 §5.2 · DEC-334)"
    )
    card = ar.verdict_card(
        {**arrival, "watch_until": until},
        verdict="watch",
        by=task_id,
        reason=reason,
        playbook_ref=playbook_ref,
        quick_line=note,
        decision_id=None,
        late=False,
    )
    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    return {
        "arrival_id": arrival_id,
        "verdict": "watch",
        "status": str(_upd.get("status")),
        "watch_until": until.isoformat(timespec="minutes"),
        "leg_consumed": leg_consumed,
        "note": note,
        "desk_log_line": (
            f"{now:%H:%M} 到价 #{arrival_id} {arrival.get('code')} 裁「"
            + (
                f"等到 {until:%H:%M} 再判 · 确认门 {playbook_ref}"
                if gate_fact
                else f"看到 {until:%H:%M}"
            )
            + "」· 腿不消耗 · "
            + ("到点机器重核线门" if gate_fact else "到期无裁定机器照腿代卖")
        ),
        "gate_wait": bool(gate_fact),
        "card": str(send(card, f"{ar.VERDICT_KEY_PREFIX}:{arrival_id}:watch")),
        "late": False,
    }


# rule:env.ice_repair_fast_lane
# rule:env.loss_gate
def set_gear(
    conn: Any,
    *,
    task_id: str,
    target: str,
    reasons: list[str],
    now: datetime | None = None,
    send: Any = None,
) -> dict[str, Any]:
    """盘中改档(D3-2 三道防护 · 下调随时 · DEC-330 B2 开盘锁当天已放行 ⇒ 空仓 → 防守走快通道)."""
    from src.db.accounts import account_equity
    from src.db.battle_plan import append_gear_log, read_plan, upgrades_today
    from src.db.desk_floors import equity_baselines, week_stop_active

    if task_id not in INTRADAY_TASKS:
        raise DeskActError(f"set_gear 只属盘中执行官场次 {sorted(INTRADAY_TASKS)}")
    n = now or now_cn()
    plan = read_plan(conn, n.date())
    if plan is None:
        raise DeskActError(f"{n.date()} 没有作战计划 ⇒ 无当日档位可改(夜庭补跑 record_battle_plan)")
    cur = str(plan["gear_effective"])
    wk = week_stop_active(equity_baselines(conn, "main", n.date()), account_equity("main"))
    # 🔴 DEC-330 B2:开盘锁今天已放行(市场亏钱闸 · 相邻两拍亏钱信号 0 个机器放 · `env.loss_gate`)⇒ 空仓 → 防守走快通道
    from src.db.env_gear_store import intraday_state, open_lock_released

    ice_released = open_lock_released(plan.get("ice_lock"), intraday_state(conn, n.date()))
    fast_lane_used = any(
        e.get("kind") == "intraday_up" and e.get("via") == eg.ICE_FAST_LANE_VIA
        for e in plan.get("gear_log") or []
    )
    why = eg.intraday_change_violation(
        current=cur,
        target=target,
        reasons=reasons,
        hhmm=n.strftime("%H:%M"),
        upgrades_today=upgrades_today(plan),
        week_stop_active=wk,
        ice_released=ice_released,
        fast_lane_used=fast_lane_used,
    )
    if why:
        raise DeskActError(f"改档拒收:{why}")
    up = eg.gear_distance(cur, target) > 0
    entry = {
        "at": n.isoformat(timespec="seconds"),
        "kind": "intraday_up" if up else "intraday_down",
        "from": cur,
        "to": target,
        "reasons": reasons,
        "by": task_id,
    }
    # 合入复评 MEDIUM:快通道已用过 ⇒ 这一档按常规升档核过、也按常规计次(不再打 via · 否则能反复不占名额)
    if up and not fast_lane_used and eg.ice_fast_lane_step(cur, target, ice_released):
        entry["via"] = eg.ICE_FAST_LANE_VIA  # 不占当天那一次上调(`battle_plan.upgrades_today` 不数)
    append_gear_log(conn, n.date(), entry, new_effective=target)
    _send_simple(
        f"{GEAR_KEY_PREFIX}:{n:%Y%m%d%H%M%S}",
        f"🎚 环境档{'上调' if up else '下调'} · {eg.gear_label(cur)} → {eg.gear_label(target)}"
        f"(总仓位上限 {eg.GEAR_CAP_PCT[target]:.0%})",
        [f"理由:{r}" for r in reasons[:4]] + [f"场次 {task_id} · {n:%H:%M}"],
        send=send,
    )
    return {"from": cur, "to": target, "cap_pct": eg.GEAR_CAP_PCT[target], "kind": entry["kind"]}


# rule:env.loss_gate
def release_ice_lock(
    conn: Any, *, task_id: str, reasons: list[str], now: datetime | None = None, send: Any = None
) -> dict[str, Any]:
    """🪦 2026-11-16 R1 退役口:执行官放行冰点次日锁(竞价三项 + 引读数理由)不再有 —— 一律拒,回一句「已退役」.

    市场亏钱闸只由读数作业按亏钱信号放(`loss_gate_tick` · `env.loss_gate`);参数留着只为旧调用不炸在签名上。
    """
    raise DeskActError(ICE_RELEASE_RETIRED_MSG)


def _fnum(v: Any) -> float | None:
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def _write_ice_lock(conn: Any, n: datetime, rec: dict[str, Any]) -> int:
    """开盘锁放行记录写进当日作战计划行 · 返改了几行(0 = 今天没有作战计划行 ⇒ 记录只在 `env_intraday_state`)."""
    cur = conn.execute(
        "UPDATE battle_plan_daily SET ice_lock = %s, updated_at = now() WHERE plan_date = %s",
        (json.dumps(rec, ensure_ascii=False, default=str), n.date()),
    )
    return int(getattr(cur, "rowcount", 0) or 0)


#: 停手线解除卡键前缀(DEC-320 F · 唤醒族 · `scripts/desk/desk_events.py::WAKE_FAMILIES`)
FLOOR_RELEASE_KEY_PREFIX = "floor_release"
#: 停手线放开后再次触及卡键前缀(2026-11-06 · 唤醒族同上)
FLOOR_RECROSS_KEY_PREFIX = "floor_recross"
#: 读数作业拍距(分钟 · `intraday_readings_job` 每 5 分钟一拍)· 比上一拍还近的 P0 卡说的就是本拍这次越线
FLOOR_TICK_MINUTES = 5


# rule:floors.stop_lines
# rule:floors.new_exposure
def floor_state_now(conn: Any, d: Any, account_id: str = "main") -> dict[str, Any] | None:
    """当下停手线状态(与快核 `load_context` 同一算法:实时权益 · 当日 / 本周基准 · 剔本金流)· 读不到 ⇒ None."""
    from src.core.quick_check import DAY_STOP_PCT
    from src.db.desk_floors import equity_baselines, live_equity, pnl_vs, week_stop_active

    eq, basis = live_equity(conn, account_id)
    if eq is None:
        return None
    b = equity_baselines(conn, account_id, d)
    day = pnl_vs(b.get("prev_equity"), eq, b.get("flow_today") or 0.0)
    if day is None:
        return None
    wb = b.get("week_base_equity")
    wk_pnl = pnl_vs(wb, eq, b.get("flow_week") or 0.0) if wb else None
    return {
        "day_stop": day <= DAY_STOP_PCT,
        "week_stop": week_stop_active(b, eq),
        "day_pnl_pct": round(day, 4),
        "week_pnl_pct": None if wk_pnl is None else round(wk_pnl, 4),
        "basis": basis,
    }


def _floor_card_today(conn: Any, d: Any, *, p0_before: datetime | None = None) -> str | None:
    """今天停手线这一类已经用掉的卡(任何投递态 · 读 `alert_history`):`release` 推过回到线内卡 · `p0` 只推过 P0 停手线卡
    (P0 `floor` 一类同日一张、不分日线周线 ⇒ 早上周线先触发时,下午日线第一次越线 P0 不会再推)· None = 都没有;
    读不到 ⇒ `release`(宁多推一张 · 红线 9).

    `p0_before`:只认这一时刻之前的 P0 卡 —— P0 每 30 分钟扫、读数作业每 5 分钟一拍,P0 扫描若落在越线与下一拍之间,
    那张 P0 说的就是本拍看到的这次越线,不算「已用掉」(否则同一次首次越线推两张 · 合入评审复评 LOW)。

    ⚠️ 查询包在自己的 savepoint 里:调用方(读数作业)把本函数放在 `conn.transaction()` 里,吞掉的 PG 错误若不回滚到
    savepoint,外层出口抛 `InFailedSqlTransaction`、本拍其余写(冰点 / 快闸放行)一并丢而卡照推(合入评审 M2 探针复现)。
    """
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "SELECT alert_key LIKE %s AS released FROM alert_history "
                "WHERE (alert_key LIKE %s "
                "OR (alert_key = %s AND (%s::timestamptz IS NULL OR created_at < %s::timestamptz))) "
                "AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = %s "
                "ORDER BY 1 DESC LIMIT 1",
                (
                    f"{FLOOR_RELEASE_KEY_PREFIX}:%",
                    f"{FLOOR_RELEASE_KEY_PREFIX}:%",
                    f"p0_now:floor:{d}",
                    p0_before,
                    p0_before,
                    d,
                ),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_act · 今日停手线卡读取失败(按推过算)· {type(e).__name__}: {e!s:.80}")
        return "release"
    if row is None:
        return None
    released = row["released"] if isinstance(row, dict) else row[0]
    return "release" if released else "p0"


# rule:floors.stop_lines
def floor_release_tick(
    conn: Any, *, now: datetime, prev: dict[str, Any] | None, send: Any = None
) -> dict[str, Any] | None:
    """读数作业每 5 分钟一拍调(DEC-320 F · 0-LLM):停手线翻转 ⇒ 推卡唤醒执行官.

    🔴 为什么:快闸解锁 / 冰点放行都有卡,停手线回到线内却没有 —— 10-30 09:25 开盘竞价把当日压到 −8.37%、本周 −17.5%,
    上午整场只走换仓;13:06 回到 −1.59% / −10.1% 系统自动放开,下午场是自己试算才发现的 ⇒ 推「放」。
    🔴 「拦」那一向(2026-11-06):当天第一次越线由 P0 卡 `p0_now:floor:<日>` 推,而它**同日只推一次**(且不分日线周线);11-06 09:39 越线 →
    10:25 放 → 11:00 又越 → 11:10 放 → 13:15 又越 —— 后两次越线无卡,11:10 那张放开卡又因同键被通用降频进日报,
    手机上最后一张是 10:25「恢复新开仓」,实际 13:15 起一直在线下 ⇒ 今天停手线这一类已用过卡(推过放开卡 · 或 P0 已推过一张)
    之后再越线,推「(再次)触及」卡;键带时刻(同日第二次翻转不被同键降频吞掉)。今天一张都没推过的第一次越线仍只归 P0(不重复推)。
    `prev` = 上一拍落在读数行 `env_live.floors` 的状态;本拍状态读不到 ⇒ None(不推)。
    """
    cur = floor_state_now(conn, now.date())
    if cur is None:
        return None
    released = [
        k for k in ("day_stop", "week_stop") if (prev or {}).get(k) is True and cur.get(k) is False
    ]
    flipped_on = [
        k for k in ("day_stop", "week_stop") if (prev or {}).get(k) is False and cur.get(k) is True
    ]
    used = (
        _floor_card_today(conn, now.date(), p0_before=now - timedelta(minutes=FLOOR_TICK_MINUTES))
        if flipped_on
        else None
    )
    recrossed = flipped_on if used else []
    out = {**cur, "released": released, "recrossed": recrossed}
    zh = {"day_stop": "当日停手线(−5%)", "week_stop": "周停手线(−12% · 盘中触及)"}
    effect = {"day_stop": "停新开仓与加仓", "week_stop": "有效档降一档"}
    pnl_line = (
        f"当日 {cur['day_pnl_pct']:+.2%}"
        + (f" · 本周 {cur['week_pnl_pct']:+.2%}" if cur.get("week_pnl_pct") is not None else "")
        + f"({cur.get('basis')})"
    )
    if released:
        _send_simple(
            f"{FLOOR_RELEASE_KEY_PREFIX}:{'+'.join(released)}:{now:%Y%m%d}:{now:%H%M}",
            f"⛔→🌤 {' · '.join(zh[k] for k in released)}回到线内 @{now:%H:%M} · 恢复新开仓(仍受档位 / 市场亏钱闸 / 线状态约束)",
            [
                pnl_line,
                "周停手线按设计:收盘碰到才锁到周末,盘中触及按实时;当日停手线按实时(DEC-320 F ·用户2026-10-30(略))",
            ],
            send=send,
        )
    if recrossed:
        _send_simple(
            f"{FLOOR_RECROSS_KEY_PREFIX}:{'+'.join(recrossed)}:{now:%Y%m%d}:{now:%H%M}",
            f"🌤→⛔ {' · '.join(zh[k] for k in recrossed)}{'再次' if used == 'release' else ''}触及 @{now:%H:%M} · "
            + " · ".join(effect[k] for k in recrossed)
            + "(换仓买腿豁免)",
            [
                pnl_line,
                "今天早先推过的「回到线内 · 恢复新开仓」已失效;快核按实时权益在拦,回到线内会再推一张"
                if used == "release"
                else "今天的 P0 停手线卡已推过一张(同日只推一次)⇒ 这次越线由本卡告知;快核按实时权益在拦,回到线内会推一张",
            ],
            send=send,
        )
    return out


_CN_TZ = timezone(timedelta(hours=8))


def _beat_at(t: Any, ref: datetime | None = None) -> datetime | None:
    """拍的名义时刻:datetime 截到分钟 · ISO 串照解析 · 不带时区的按北京补(库会话 UTC+8 存的是北京墙钟)."""
    if isinstance(t, str):
        try:
            t = datetime.fromisoformat(t)
        except ValueError:
            return None
    if not isinstance(t, datetime):
        return None
    t = t.replace(second=0, microsecond=0)
    if t.tzinfo is None:
        t = t.replace(tzinfo=(ref.tzinfo if ref is not None and ref.tzinfo else _CN_TZ))
    return t


# rule:env.loss_gate
def prev_gate_beat(conn: Any, *, now: datetime) -> eg.GateBeat | None:
    """本拍之前最近的一拍(读数作业自己今天的摘要行 · 只读)· 没有 ⇒ None.

    拍 = 5 分钟节拍:名义时刻 `data_layer.ts`(fire 时刻截到分钟)分钟数是 5 的倍数 —— 09:31 / 09:33 开盘轮只出读数、不算拍。
    那一拍的 `env_live` 缺(快照取不到)⇒ 返一拍 `hits=None`(判「读数缺」· 不当 0 个)。相邻不相邻由纯函数按名义时刻判。
    """
    cur_at = _beat_at(now)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT data_layer->>'ts' AS ts, analysis_layer->'env_live' AS env FROM intraday_analysis "
            "WHERE task_id = 'intraday_readings_job' AND category = 'summary' AND date = %s "
            "AND data_layer ? 'ts' ORDER BY id DESC LIMIT 24",
            (now.date(),),
        )
        rows = cur.fetchall()
    best: tuple[datetime, Any] | None = None
    for r in rows:
        t = _beat_at(r.get("ts"), now)
        if t is None or cur_at is None or t >= cur_at or t.minute % eg.LOSS_GATE_BEAT_STEP_MIN:
            continue
        if best is None or t > best[0]:
            best = (t, r.get("env"))
    if best is None:
        return None
    env = best[1] if isinstance(best[1], dict) else {}
    hits = env.get("hits") if isinstance(env.get("hits"), dict) else None
    return eg.GateBeat(
        at=best[0], hits=hits, readings=env.get("readings") or {}, **_beat_thresholds(env)
    )


def _beat_thresholds(env: Mapping[str, Any] | None) -> dict[str, Any]:
    """这一拍真用的滚动门槛(读数作业 `env_live.thresholds` · 全盘复盘 12-03 A2 / M024 · 说明行印它不印写死数)⇒ GateBeat 的关键字参数.

    路 A 给 `GateBeat` 加了 `thresholds` 字段(`env_gear.py` 归路 A);两路并入之前本分支的 `GateBeat` 还没有这个字段 ⇒ 按字段在不在传
    (并入后恒传 · 门槛缺 ⇒ 不传 = 说明行不印门槛,不补写死数)。"""
    th = (env or {}).get("thresholds")
    if not isinstance(th, Mapping) or not th:
        return {}
    if "thresholds" not in getattr(eg.GateBeat, "__dataclass_fields__", {}):
        return {}
    return {"thresholds": dict(th)}


def _gate_rec_beat(b: eg.GateBeat) -> dict[str, Any]:
    return {
        "at": b.at.isoformat(timespec="minutes"),
        "loss_n": b.loss_n,
        "hits": dict(b.hits or {}),
        "readings": dict(b.readings or {}),
    }


# rule:env.loss_gate
def loss_gate_tick(
    conn: Any, *, now: datetime, live: dict[str, Any], send: Any = None
) -> dict[str, Any] | None:
    """读数作业每 5 分钟一拍调(2026-11-16 R1 · 0-LLM):市场亏钱闸的锁上 / 放开 + 推卡唤醒执行官.

    - 没锁 ∧ 本拍 ≥3(盘中锁存已由 `update_quick_gate` 写)⇒ 推 `loss_gate_lock` 卡(逐项读数)
    - 锁着(开盘锁未放 ∨ 盘中锁存未解)∧ 相邻两拍 0 个且读数无缺 ⇒ 盘中锁存清掉 + 放行记录落 `env_intraday_state`
      (开盘锁在的话同一条记录再写进 `battle_plan_daily.ice_lock` · 没有计划行只留前一处并记日志)⇒ 推 `loss_gate_release` 卡
    - 其余不动。本拍没读数(`live` 缺 / `hits` 缺)⇒ None(状态不变 · 不放)。不动的那一拍也返说明行(调用方落本拍读数行留痕)。
    卡只收进 `send`(读数作业先提交再推 · 收尾审阅 C1:卡先到、放行没提交 ⇒ 快核仍读到锁着)。
    """
    from src.db.battle_plan import read_plan
    from src.db.env_gear_store import (
        intraday_state,
        latest_daily,
        mark_lock_card,
        open_lock_released,
        release_loss_gate,
    )

    if not live or not isinstance(live.get("hits"), dict):
        return None
    d = now.date()
    envd = latest_daily(conn, for_trade_date=d, strict=True)
    st = intraday_state(conn, d) or {}
    plan = read_plan(conn, d)
    open_close = bool((envd or {}).get("quick_gate_close"))
    open_lock = open_close and not open_lock_released((plan or {}).get("ice_lock"), st)
    latch_before = bool(live.get("hit_before"))
    # 盘中锁「本拍之前就亮着」要两边都认:读数作业写库前读到亮(`hit_before`)∧ 库里此刻仍亮 —— 同一拍里先前那次调用已放行
    # (库里灭了)⇒ 不再当锁着,同一拍重入不会再放一次、再推一张(A 路评审 ⑥)
    locked_before = open_lock or (latch_before and bool(st.get("quick_gate_hit")))
    cur = eg.GateBeat(
        at=_beat_at(now) or now,
        hits=live.get("hits"),
        readings=live.get("readings") or {},
        **_beat_thresholds(live),
    )
    prev = prev_gate_beat(conn, now=now)
    beats = [cur] + ([prev] if prev is not None else [])
    step, notes = eg.loss_gate_step(locked_before=locked_before, beats=beats)
    out: dict[str, Any] = {
        "locked_before": locked_before,
        "open_lock": open_lock,
        "latch_before": latch_before,
        "step": step,
        "notes": notes,
        "released": False,
        "locked": False,
    }
    if envd is None:
        notes.append("服务今天的机器锚缺 ⇒ 开盘锁读不准(只按盘中锁判 · 快核按未知态拒新开)")
    if step == eg.GATE_LOCK:
        out["locked"] = True
        # 幂等(A 路评审 ⑥):同一拍重入 / 补跑只推一张 —— 记号落 `quick_gate_readings.lock_cards`;当日行读不到 ⇒ 照推(宁多一张 · 红线 9)
        if st and not mark_lock_card(conn, d, cur.at.isoformat(timespec="minutes")):
            notes.append("这一拍的锁上卡已推过(同一拍重入 / 补跑)⇒ 不重推")
            out["card"] = False
            return out
        out["card"] = True
        _send_simple(
            f"{LOSS_GATE_LOCK_KEY_PREFIX}:{now:%Y%m%d%H%M}",
            f"⛔ 市场亏钱闸锁上 @{now:%H:%M} · 停新开仓与加仓(亏钱信号 {cur.loss_n} 个)",
            [
                *eg.gate_lines(cur),
                "停新开仓与加仓 · 持仓照剧本 · 连续两拍 0 个自动放",
                "卖出放行 · 只拦顺势账(逆向账 · 事件账不拦 · 换仓买腿照拦 · DEC-341)· 规则 env.loss_gate · 读数作业 09:35 起每 5 分钟一拍",
            ],
            send=send,
        )
        return out
    if step != eg.GATE_RELEASE:
        return out
    intra = bool(st.get("quick_gate_hit"))
    qa = st.get("quick_gate_at")
    rec = {
        "released": True,
        "at": now.isoformat(timespec="seconds"),
        "by": "machine_loss_gate",
        "path": "two_beats",
        "open_lock": open_lock,
        "locks": [x for x, on in (("open", open_lock), ("intraday", intra)) if on],
        # 盘中锁存时刻按北京墙钟记(timestamptz 读回的时区随会话 ⇒ 先换北京再写)
        "locked_at": (
            (
                qa.astimezone(_CN_TZ).isoformat(timespec="seconds")
                if isinstance(qa, datetime)
                else qa
            )
            if intra
            else None
        ),
        "reasons": [],
        "beats": [_gate_rec_beat(b) for b in beats[: eg.LOSS_GATE_RELEASE_BEATS]],
        "machine": notes,
    }
    if not release_loss_gate(conn, d, rec):
        notes.append("env_intraday_state 无当日行 ⇒ 放行记录无处落,不放(锁照旧)")
        return out
    if open_lock:
        out["plan_row"] = bool(_write_ice_lock(conn, now, rec))
        if not out["plan_row"]:
            logger.warning(
                f"desk_act · {d} 没有作战计划行 ⇒ 开盘锁放行记录只落 env_intraday_state.quick_gate_readings.releases"
            )
    out["released"] = True
    what = " · ".join(
        x
        for x in (
            f"开盘锁(昨收亏钱信号 {(envd or {}).get('loss_n')} 个)" if open_lock else "",
            f"盘中锁(@{_beat_at(qa, now):%H:%M} 锁)" if intra and _beat_at(qa, now) else "",
        )
        if x
    )
    _send_simple(
        f"{LOSS_GATE_RELEASE_KEY_PREFIX}:{now:%Y%m%d%H%M}",
        f"🌤 市场亏钱闸放开 @{now:%H:%M} · 恢复新开仓与加仓(仍受档位上限 / 停手线 / 线状态约束)",
        [
            f"放的是:{what or '盘中锁'}",
            *[
                f"{b.at:%H:%M} · " + " · ".join(eg.gate_lines(b))
                for b in beats[: eg.LOSS_GATE_RELEASE_BEATS]
            ],
            "相邻两拍五个亏钱信号都是 0 个、五项读数都读到 ⇒ 机器放 · 再有一拍 ≥3 会再锁(再推卡)· 规则 env.loss_gate",
            "今天因这把闸没下的买入现在由执行官按当下盘面与读数重新判",
        ],
        send=send,
    )
    return out


TIMING_NOTE_MIN_CHARS = 6
#: 🔴 A.11-8 M-6(W0 定)·用户否决的范围(DB CHECK 同此 · 迁移 0297)
RESPONSE_SCOPE_THIS = "this_directive"
RESPONSE_SCOPE_ALL_REDUCE = "all_reduce_today"
RESPONSE_SCOPES: tuple[str, ...] = (RESPONSE_SCOPE_THIS, RESPONSE_SCOPE_ALL_REDUCE)


# rule:desk.bench_swap_is_suspension
def directive_response(
    conn: Any,
    *,
    decision_id: str,
    response: str,
    note: str | None = None,
    timing_only: bool = False,
    scope: str = RESPONSE_SCOPE_THIS,
) -> dict[str, Any]:
    """记用户对某条指令的回应(D7)· 🔴 DEC-287 D-8:`timing_only=true` = 「认同方向、不认同时点」轻记账(note 写一句原话 + 条件).

    🔴 A.11-8 M-6(W0 定):`scope='all_reduce_today'` = 他否的不只这一条,是**当日同仓全部减仓 / 卖出**(10-13 14:33「不考虑减仓」)
    ⇒ H-3 据此拦同仓后续 reduce / sell(stop 机器核成立 / falsification / reading_shift 新读数除外);只对 vetoed ∧ 非 timing_only 生效。

    段 C 与持仓法庭可读;**不开** DEC-236 会拦庭卖出预案的正式分歧。10-13 14:33用户(略)· 14:45 仍发 XXXXXX 减仓指令 ——
    段 C 需要的是「指令发了 · 你否了 · 为什么」这条账,不是再推一张卡。
    """
    if response not in ("followed", "vetoed", "no_reply"):
        raise DeskActError("response 须 ∈ followed(照做)/ vetoed(否决)/ no_reply(未回)")
    if timing_only and response != "vetoed":
        # 🔴 2026-11-12 评审:与下面的拒收文案一致 ——「方向对、现在不是时候」只配 response='vetoed'(传别的拒)
        raise DeskActError(
            "timing_only=true 只配 response='vetoed'(「认同方向、不认同时点」· DEC-287 D-8)· 收到 "
            f"{response!r}"
        )
    _row = _one(
        conn,
        "SELECT trade_date FROM desk_directives WHERE decision_id::text LIKE %s LIMIT 2",
        (f"{decision_id}%",),
    )
    from src.core.exec_era import auto_fill_on

    # 🔴 2026-11-12 全面审计(走查二 · 高 1):上面这道退役闸原先连两种**只记账**的回应一起拒了 ——
    #    「方向对、现在不是时候」(timing_only · D-8)与「今天不考虑减仓」(scope='all_reduce_today' · M-6 整日锁)。
    #    这两种不以「等用户下单」为前提(记的是他的意见,不是他照不照做),规则 `desk.user_response` · 作战台 spec ·
    #    角色卡都还要执行官这样记;拒了 ⇒ 整日锁没有任何入口能置位、H-3 的 timing_only 分支读不到行。
    #    ⇒ 直接成交期只拒「照做 / 否决 / 没回」那三种普通回应,这两种照收(标成 vetoed 的在途指令不再进挂单扫 · `_SQL_INFLIGHT`)。
    _record_only = bool(timing_only) or scope == RESPONSE_SCOPE_ALL_REDUCE
    if (
        _row
        and _row.get("trade_date") is not None
        and auto_fill_on(_row["trade_date"])
        and not _record_only
    ):
        raise DeskActError(
            "directive_response 在直接成交期(DEC-332 · 2026-11-12 起)不再收普通回应(照做 / 否决 / 没回):指令过快核即按行情成交,没有「等用户下单」这一步"
            "(只记账的两种照收:timing_only=true「方向对、现在不是时候」· scope='all_reduce_today'「今天不考虑减仓」· 两种都传 response='vetoed')。"
            "用户有意见 ⇒ 你先判:一致 ⇒ 你自己撤回 / 改挂;分歧 ⇒ 说你的建议与理由,他坚持 ⇒ 照办:"
            "坚持撤回 = withdraw_directive(decision_id, reason=你的不同意见带读数, user_words=他的原话)· "
            "坚持改 = record_decision(supersedes=…, basis_kind='user_insist', basis_readings={user_words, desk_view})"
        )
    if scope not in RESPONSE_SCOPES:
        raise DeskActError(
            f"scope 须 ∈ {list(RESPONSE_SCOPES)}(收到 {scope!r})· all_reduce_today = 当日同仓全部减仓都不要"
        )
    if scope == RESPONSE_SCOPE_ALL_REDUCE and (response != "vetoed" or timing_only):
        raise DeskActError(
            "scope='all_reduce_today' 只配 response='vetoed' 且非 timing_only(他否的是整个减仓,不是时点)"
        )
    if timing_only and len(str(note or "").strip()) < TIMING_NOTE_MIN_CHARS:
        raise DeskActError(
            f"timing_only=true 须带 note(≥{TIMING_NOTE_MIN_CHARS} 字 ·用户一句原话 + 他要的条件,如(略)· DEC-287 D-8)"
        )
    # 🔴 2026-11-12 评审:直接成交期里这两类只记账回应**不改变成交事实** —— 已成交(fill_status='filled')的指令只写
    #    timing_only / response_scope / 备注 / 时刻,不置 vetoed(原写法置 vetoed ⇒ `_bought_today` / `_line_first_bought` / 线额度把
    #    已成交的首笔少数一笔 · 叫醒也当它没买);H-3 与整日锁的读口改认 timing_only / response_scope 本身(`vetoed_same_clause_today` ·
    #    `vetoed_all_reduce_today`)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE desk_directives SET user_response = CASE WHEN %s AND COALESCE(fill_status, '') = 'filled' "
            "THEN user_response ELSE %s END, responded_at = now(), response_note = %s, timing_only = %s, "
            "response_scope = %s WHERE decision_id::text LIKE %s "
            "RETURNING decision_id, code, action, trade_date, price_trace, created_at, fill_status, user_response, "
            "(SELECT d.voided_at FROM decisions d WHERE d.decision_id = desk_directives.decision_id) AS voided_at, "
            "(SELECT d.actually_executed FROM decisions d WHERE d.decision_id = desk_directives.decision_id) AS actually_executed, "
            "EXISTS (SELECT 1 FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
            "        WHERE d.decision_id = desk_directives.decision_id "
            "          AND e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL) AS filled_on_row",
            (
                _record_only,
                response,
                (note or "")[:500],
                bool(timing_only),
                scope,
                f"{decision_id}%",
            ),
        )
        rows = [dict(x) for x in cur.fetchall()]
    if len(rows) != 1:
        raise DeskActError(f"指令 {decision_id[:8]} 匹配到 {len(rows)} 条(要唯一 · 用 ≥8 位前缀)")
    # 🪦 DEC-338 已退役:否决梯队换车买单 ⇒ 被替清单票复位(DEC-320 B)随梯队与清单退场 —— 盘中买入不再有换车
    restored: dict[str, Any] | None = None
    rw = rows[0]
    _kept = _record_only and str(rw.get("fill_status") or "") == "filled"
    return {
        "decision_id": decision_id,
        "response": response,
        "timing_only": bool(timing_only),
        "scope": scope,
        "swap_restored": restored,
        # 已成交的指令:只记账,不改成交事实(user_response 不置 vetoed · 仍算今日已买 / 占线额度)
        "fill_fact_kept": _kept,
        **(
            {"note": "这张指令已成交 ⇒ 只记用户的意见(时点 / 今天不考虑减仓),成交事实不变"}
            if _kept
            else {}
        ),
    }


def _send_simple(key: str, title: str, lines: list[str], *, send: Any = None) -> None:
    from src.feishu.cards import CardPayload

    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    try:
        send(
            CardPayload(
                template="H",
                urgency="urgent",
                title=title[:200],
                info_lines=lines or ["—"],
                guidance=["DEC-283 · 盘中执行官动作留痕(飞书全发 · 红线 9)"],
                project_action_block="🎚 执行官动作",
                priority="high",
            ),
            key,
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"desk_act · 留痕卡推送失败 {key} · {e!s:.120}")


__all__ = [
    "DIRECTIVE_KEY_PREFIX",
    "DIRECTIVE_T_KEY_PREFIX",
    "DIRECTIVE_REASON_CLASSES",
    "DeskActError",
    "GEAR_KEY_PREFIX",
    "INTRADAY_TASKS",
    "PLAYBOOK_CLAUSE",
    "BASIS_KINDS",
    "CLOSE_CLAUSE_EARLIEST_HHMM",
    "CONDITION_MET_KEY",
    "HARD_CONDITION_TOL_PCT",
    "DISCRETION_READINGS",
    "INTENT_KEY",
    "HARD_MACHINE_REFS",
    "READING_SHIFT",
    "READING_SHIFT_MIN",
    "RESPONSE_SCOPES",
    "RESPONSE_SCOPE_ALL_REDUCE",
    "RESPONSE_SCOPE_THIS",
    "TIMING_NOTE_MIN_CHARS",
    "arrival_playbook",
    "arrival_verdict",
    "basis_card_line",
    "price_trace_card_line",
    "record_pass",
    "basis_required",
    "dedup_exempt",
    "h3_all_reduce_text",
    "h3_verdict",
    "directive_card",
    "directive_intent",
    "directive_response",
    "held_weight",
    "judge_hard_condition",
    "narrow_exit_note",
    "position_floor",
    "prefill_from_parent",
    "push_directive",
    "record_directive",
    "resolve_supersedes",
    "same_side_fills_after",
    "withdraw_card",
    "withdraw_directive",
    "WITHDRAW_AUDIT",
    "WITHDRAW_KEY_SUFFIX",
    "WITHDRAW_VOID_PREFIX",
    "void_superseded",
    "tag_superseded",
    "SUPERSEDE_PENDING_REASON",
    "ICE_RELEASE_RETIRED_MSG",
    "LOSS_GATE_LOCK_KEY_PREFIX",
    "LOSS_GATE_RELEASE_KEY_PREFIX",
    "loss_gate_tick",
    "prev_gate_beat",
    "release_ice_lock",
    "upside_chase_clause",
    "run_quick_check",
    "set_gear",
    "timed_clause_watch_cap",
    "validate_directive_basis",
    "verify_hard_observed",
    "vetoed_all_reduce_today",
    "vetoed_same_clause_today",
    "watch_deadline",
]


# ── DEC-289 P8 / P9 · 执行官写口核(W19 / W21 · 原「统一授权表」那一层已随 DEC-338 退役)────────────────────


def _live_structure(conn: Any, code: str) -> dict[str, Any] | None:
    """该票最新一行结构价(盘中 live 优先 · 否则夜价 · W21 `stock_structure_price`)· 表未建 / 读失败 ⇒ None."""
    try:
        with conn.transaction():
            return _one(
                conn,
                "SELECT asof_kind, asof, sweet_price, sweet_anchor_kind, confirm_price, stop_anchors, supports "
                "FROM stock_structure_price WHERE code = %s ORDER BY asof DESC LIMIT 1",
                (code,),
            )
    except Exception:  # noqa: BLE001 · 读不到 = 留痕少一格
        return None


#: 🔴 DEC-303 M1 · 换仓卖单要「现在能成交」:申报价不高于现价 ×(1 + 本值)—— 挂在现价上方等反抽的限价卖单可能不成交,
#:   拿它当买入资金 = 买成了、卖没成,敞口反而变大
ROTATION_SELL_MARKETABLE_PCT = 0.01
# 🪦 DEC-303 R4 回封买点的「最近一次回封事件距今分钟」`RESEAL_RECENT_MIN`(10)与 `recent_reseal` —— 12-03 B-5 ⑤ 起写口改认
#    成员表回封窗那一格(`minute_forms.reseal_window_now`)后零生产调用方 ⇒ DEC-342 死件确认删(12-03 · 普查第 12 项)


# rule:desk.rotation_exempt
def rotation_funding(
    conn: Any, ref: str, *, trade_date: Any, quote_fn: Any = None
) -> dict[str, Any]:
    """换仓配对卖单 ⇒ {funding, from_code, why}(DEC-303 M1)· funding = None 表示不享豁免(why 说清为什么).

    卖单须:今天的执行官卖出指令 · 没作废 ·用户没否决 · 卖的是当日计划持仓剧本 `thesis_holds=false` 的仓 ·
    申报价 ≤ 现价 ×(1 + `ROTATION_SELL_MARKETABLE_PCT`)。金额 = 股数 × min(申报价, 现价)(宁可算少)。
    🔴 收尾审阅 C10:现价在**买腿落库这一刻**重取(卖单可能几小时前发、一直没成交)· 取不到才退回卖单当时的快核现价。
    🔴 收尾审阅 C2:同一张卖单只能当一次钱 —— 扣掉今天已引用它、没作废没被否的买单金额,剩下的才是本单可用的换仓资金
    (不扣 ⇒ 两笔买单引同一张卖单都豁免停手线,净敞口翻倍)。
    指令号不像 / 找不到 / 不唯一 ⇒ DeskActError(配对写错要当场说,不许静默当普通买单)。
    """
    r = str(ref or "").strip().lower()
    if not _SUPERSEDE_REF_RE.match(r):
        raise DeskActError(f"rotation_of={ref!r} 不是指令号(完整 UUID 或 ≥8 位前缀)")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT dd.decision_id::text AS decision_id, dd.code, dd.action, dd.user_response, dd.timing_only, "
            "dd.quick_check, d.voided_at, d.void_reason FROM desk_directives dd "
            "JOIN decisions d ON d.decision_id = dd.decision_id "
            "WHERE dd.trade_date = %s AND d.decision_id::text LIKE %s",
            (trade_date, r + "%"),
        )
        rows = [dict(x) for x in cur.fetchall()]
    if not rows:
        raise DeskActError(f"rotation_of={ref} 今天没有这张指令(换仓配对的卖单要先落)")
    if len(rows) > 1:
        raise DeskActError(f"rotation_of={ref} 前缀不唯一(命中 {len(rows)} 张)⇒ 写长一点")
    row = rows[0]
    sell = {"decision_id": row["decision_id"], "code": str(row["code"]), "action": row["action"]}
    if str(row["action"] or "") not in _SELL_ACTIONS:
        raise DeskActError(
            f"rotation_of={ref} 是 {row['action']} 指令,不是卖出 ⇒ 换仓的配对必须是卖单"
        )
    if row.get("voided_at") is not None:
        withdrawn = str(row.get("void_reason") or "").startswith(WITHDRAW_VOID_PREFIX)
        return {
            **sell,
            "funding": None,
            "why": "配对卖单已被执行官撤回" if withdrawn else "配对卖单已作废(被取代)",
        }
    # timing_only =「认同方向、不认同时点」:卖还要卖、钱还要换,不算否决(10-30 14:32 300223 改挂单因此丢了豁免)
    if str(row.get("user_response") or "") == "vetoed" and not row.get("timing_only"):
        return {**sell, "funding": None, "why": "配对卖单被用户否决"}
    # 豁免资格读持仓剧本(当日计划行没有这只 ⇒ 回退最近一份带它的 · 行为表二 · `desk_floors.holding_scripts_asof`)
    from src.db.desk_floors import holding_scripts_asof

    _scripts, _any = holding_scripts_asof(conn, [sell["code"]], _as_date(trade_date))
    _sc = _scripts.get(sell["code"]) or {}
    if (_sc.get("script") or {}).get("thesis_holds") is not False:
        return {
            **sell,
            "funding": None,
            "why": f"卖的 {sell['code']} 不是庭判要清的仓(持仓剧本 thesis_holds 不是 false)",
        }
    if _sc.get("fallback"):
        sell["script_date"] = str(_sc.get("plan_date"))
    facts = (row.get("quick_check") or {}).get("facts") or {}
    shares, ref_px, now_px = facts.get("shares"), facts.get("ref_price"), facts.get("price_now")
    held = _one(
        conn,
        "SELECT COALESCE(sum(quantity_shares), 0) AS q FROM holdings WHERE code = %s AND closed_at IS NULL",
        (sell["code"],),
    )
    live_px: float | None = None
    try:
        from src.db.desk_floors import _default_quotes

        q = (quote_fn or _default_quotes)([sell["code"]]) or {}
        live_px = _fnum((q.get(sell["code"]) or {}).get("price"))
    except Exception as e:  # noqa: BLE001 · 取不到现价 ⇒ 退回卖单当时的快核现价(下面注明)
        logger.warning(
            f"rotation_funding · {sell['code']} 现价重取失败 · {type(e).__name__}: {e!s:.80}"
        )
    try:
        shares_f, ref_f = float(shares), float(ref_px)  # type: ignore[arg-type]  # None ⇒ TypeError 落到 except
        now_f = (
            live_px if live_px and live_px > 0 else (float(now_px) if now_px is not None else ref_f)
        )
    except (TypeError, ValueError):
        return {**sell, "funding": None, "why": "配对卖单的股数 / 价格读不到"}
    if shares_f <= 0 or ref_f <= 0:
        return {**sell, "funding": None, "why": "配对卖单股数 / 价格不为正"}
    held_q = float((held or {}).get("q") or 0)
    # 组合单要素:卡面写清「卖这张才能买这只」· 这张卖单是不是刚改的价(`price_trace_card_line`)
    sell = {
        **sell,
        "sell_shares": shares_f,
        "sell_ref": ref_f,
        "repriced_from": _repriced_from(conn, trade_date, sell["decision_id"]),
    }
    if ref_f > now_f * (1 + ROTATION_SELL_MARKETABLE_PCT) + 1e-9:
        # 🔴 2026-11-02:卖了之后现价往下走,「申报价高于现价」说的就不是「未必成交」了 —— 钱已经到手。
        #   修前按这条判没钱:反抽档卖完价格一回落,换仓买腿就被「空仓档不开新仓」拦下(庭的剧本都写在反抽位)。
        filled = _filled_sell_funding(conn, trade_date, sell, now_f, held_q)
        if filled is not None:
            return filled
        return {
            **sell,
            "funding": None,
            "why": f"配对卖单申报价 {ref_f} 高于现价 {now_f} 超 {ROTATION_SELL_MARKETABLE_PCT:.0%}(挂在上方等反抽 · 账本里也没有这只票今天的卖出成交回报)",
        }
    gross = shares_f * min(ref_f, now_f)
    used = (
        _one(
            conn,
            "SELECT COALESCE(sum((dd.quick_check->'facts'->>'shares')::numeric * (dd.quick_check->'facts'->>'ref_price')::numeric), 0) AS u, "
            "count(*) AS n FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
            "WHERE dd.trade_date = %s AND dd.rotation_of = %s::uuid AND d.voided_at IS NULL "
            "AND COALESCE(dd.user_response, '') <> 'vetoed'",
            (trade_date, sell["decision_id"]),
        )
        or {}
    )
    used_f = float(used.get("u") or 0)
    left = gross - used_f
    # 这只票今天已有卖出到手 ⇒ 配对这张可能就是成交了的那张,它的钱已被别张引用过:再按整票扣一遍。
    # 池子 = 到手 与 同票可即成交卖单合计 取大(还挂着没成交的那档,钱照算 · 拆档清仓不能因此丢豁免)
    code_got, code_used, code_n = _code_filled_and_used(conn, trade_date, sell["code"])
    if code_got > 0:
        pool = max(code_got, _live_sell_amount(conn, trade_date, sell["code"], now_px=now_f))
        left = min(left, pool - code_used)
    if (used_f > 0 or code_used > 0) and left <= 0:
        return {
            **sell,
            "funding": None,
            "why": f"这张卖单的资金(约 ¥{gross:,.0f})已被今天 {max(int(used.get('n') or 0), code_n)} 笔换仓买单用完",
        }
    sold_q = sum_live_sell_shares(
        conn, trade_date, sell["code"], now_px=now_f, exclude_id=sell["decision_id"]
    )
    return {
        **sell,
        "funding": round(left, 2),
        "funding_gross": round(gross, 2),
        "funding_used": round(used_f, 2),
        "price_basis": "现价重取" if live_px and live_px > 0 else "卖单当时快核现价(重取失败)",
        "full_exit": bool(held_q > 0 and shares_f + sold_q >= held_q),
        "sold_other_shares": sold_q,
        "why": "",
    }


def _repriced_from(conn: Any, trade_date: Any, decision_id: str) -> list[float]:
    """这张卖单改挂取代掉的旧卖单申报价(按发出先后)· 没改过 ⇒ []."""
    rows = _safe_rows(
        conn,
        "SELECT (dd.quick_check->'facts'->>'ref_price')::numeric AS px "
        "FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
        "WHERE dd.trade_date = %s AND d.void_reason LIKE %s ORDER BY dd.created_at",
        (trade_date, f"desk_supersede → {decision_id[:8]}%"),
    )
    return [float(r["px"]) for r in rows if r.get("px") is not None]


def _code_filled_and_used(conn: Any, trade_date: Any, code: str) -> tuple[float, float, int]:
    """(这只票今天卖出到手 · 已引用它任一卖单的换仓买单金额 · 笔数).

    到手只加「活的成交行」:卖出行 `reason` = 成交 action(sell / clear / trim / reduce_* 都有),不按名字筛;
    被冲正的原行已改挂 `decision_id=NULL`、冲正行本身也是 NULL ⇒ `decision_id IS NOT NULL ∧ delta > 0` 自然排除(`void_execution`)。
    """
    got = _one(
        conn,
        "SELECT COALESCE(sum(delta), 0) AS got FROM cash_ledger WHERE code = %s AND account_id = 'main' "
        "AND decision_id IS NOT NULL AND delta > 0 AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = %s",
        (code, trade_date),
    )
    used = (
        _one(
            conn,
            "SELECT COALESCE(sum((dd.quick_check->'facts'->>'shares')::numeric * (dd.quick_check->'facts'->>'ref_price')::numeric), 0) AS u, "
            "count(*) AS n FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
            "WHERE dd.trade_date = %s AND d.voided_at IS NULL AND COALESCE(dd.user_response, '') <> 'vetoed' "
            "AND dd.rotation_of IN (SELECT s.decision_id FROM desk_directives s WHERE s.trade_date = %s AND s.code = %s)",
            (trade_date, trade_date, code),
        )
        or {}
    )
    return float((got or {}).get("got") or 0), float(used.get("u") or 0), int(used.get("n") or 0)


def _filled_sell_funding(
    conn: Any, trade_date: Any, sell: dict[str, Any], now_px: float, held_q: float
) -> dict[str, Any] | None:
    """这只票今天卖出到手的钱减去已引用这只票任一卖单的换仓买单 · 今天没卖出成交 ⇒ None.

    成交不一定挂在配对那张指令上(盘中回报常写成单独的成交事实行)⇒ 按票算;
    同一笔钱只当一次 ⇒ 已用金额也按「这只票的全部卖单」扣,不只扣配对那张。
    """
    gross, used_f, used_n = _code_filled_and_used(conn, trade_date, sell["code"])
    if gross <= 0:
        return None
    left = gross - used_f
    if left <= 0:
        return {
            **sell,
            "funding": None,
            "why": f"今天卖出到手约 ¥{gross:,.0f},已被 {used_n} 笔换仓买单用完",
        }
    sold_q = sum_live_sell_shares(
        conn, trade_date, sell["code"], now_px=now_px, exclude_id=sell["decision_id"]
    )
    return {
        **sell,
        "funding": round(left, 2),
        "funding_gross": round(gross, 2),
        "funding_used": round(used_f, 2),
        "price_basis": "今天已成交卖出的到手金额",
        "full_exit": bool(held_q > 0 and sold_q >= held_q),
        "sold_other_shares": sold_q,
        "why": "",
    }


def _live_sell_amount(conn: Any, trade_date: Any, code: str, *, now_px: float) -> float:
    """今天这只票全部在途可即成交卖单的金额合计(股数 × min(申报价, 现价))· 读不到 ⇒ 0(按没有算 · 不放宽)."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT (dd.quick_check->'facts'->>'shares')::numeric AS sh, "
                "(dd.quick_check->'facts'->>'ref_price')::numeric AS px "
                "FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
                "WHERE dd.trade_date = %s AND dd.code = %s AND dd.action = ANY(%s) AND d.voided_at IS NULL "
                "AND COALESCE(dd.user_response, '') <> 'vetoed'",
                (trade_date, code, list(_SELL_ACTIONS)),
            )
            rows = [dict(x) for x in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"rotation · {code} 在途卖单金额读取失败 · {type(e).__name__}: {e!s:.80}")
        return 0.0
    cap = now_px * (1 + ROTATION_SELL_MARKETABLE_PCT) + 1e-9
    return float(
        sum(
            float(r["sh"]) * min(float(r["px"]), now_px)
            for r in rows
            if r.get("sh") is not None and r.get("px") is not None and float(r["px"]) <= cap
        )
    )


def sum_live_sell_shares(
    conn: Any, trade_date: Any, code: str, *, now_px: float, exclude_id: str | None = None
) -> float:
    """今天这只票其余在途卖单(未作废 · 未被否决 · 申报价可即成交)的股数合计 · 读不到 ⇒ 0(按没有算 · 不放宽持仓数)."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT dd.decision_id::text AS did, (dd.quick_check->'facts'->>'shares')::numeric AS sh, "
                "(dd.quick_check->'facts'->>'ref_price')::numeric AS px "
                "FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
                "WHERE dd.trade_date = %s AND dd.code = %s AND dd.action = ANY(%s) AND d.voided_at IS NULL "
                "AND COALESCE(dd.user_response, '') <> 'vetoed'",
                (trade_date, code, list(_SELL_ACTIONS)),
            )
            rows = [dict(x) for x in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"rotation · {code} 其余在途卖单读取失败 · {type(e).__name__}: {e!s:.80}")
        return 0.0
    cap = now_px * (1 + ROTATION_SELL_MARKETABLE_PCT) + 1e-9
    return float(
        sum(
            float(r["sh"])
            for r in rows
            if r.get("did") != exclude_id
            and r.get("sh") is not None
            and r.get("px") is not None
            and float(r["px"]) <= cap
        )
    )


#: 快核试算撞上这几条 ⇒ 再按换仓配对试一遍(DEC-303 M1:档位与停手线豁免 · 整仓换出时持仓数按换完之后数)
ROTATION_TRIAL_KEYS = frozenset({"max_holdings", "gear_cap", "gear_new_open", "day_stop"})
#: `data_unknown` 里只有「当日盈亏取不到」那一支换仓也豁免(快核 `rotation_ok` 先于它)· 别的未知态换仓帮不上,不重试
_ROTATION_UNKNOWN_HINT = "当日盈亏取不到"


def _rotation_can_help(fails: list[dict[str, str]]) -> bool:
    return any(
        str(f.get("key")) in ROTATION_TRIAL_KEYS
        or (str(f.get("key")) == "data_unknown" and _ROTATION_UNKNOWN_HINT in str(f.get("msg")))
        for f in fails
    )


# rule:desk.rotation_exempt
def rotation_sells_for_trial(conn: Any, trade_date: Any) -> list[dict[str, Any]]:
    """今天能当换仓资金的卖单(逐张过 `rotation_funding` · 钱非空)· 每只票留一张:整仓优先、钱多优先.

    只读 · 给试算用(写口照旧逐张核 `rotation_of`)· 读不到 ⇒ [](试算照报原底线,不假装能换)。
    🔴 11-05 实证:试算不模拟换仓 ⇒ 两场作战台都按「持仓 4 只 ⇒ 卖单成交前无法新开」写放过与尾盘必答,
    而 XXXXXX 两张清仓单合计整仓、可即成交,配它的换仓买腿持仓数按换完之后数(本行规则)本可过。
    """
    rows = _safe_rows(
        conn,
        "SELECT dd.decision_id::text AS did, dd.code FROM desk_directives dd "
        "JOIN decisions d ON d.decision_id = dd.decision_id "
        "WHERE dd.trade_date = %s AND dd.action = ANY(%s) AND d.voided_at IS NULL "
        "ORDER BY dd.created_at",
        (trade_date, list(_SELL_ACTIONS)),
    )
    quotes: dict[str, Any] = {}

    def _cached_quotes(codes: list[str]) -> dict[str, Any]:
        miss = [c for c in codes if c not in quotes]
        if miss:
            from src.db.desk_floors import _default_quotes

            got = _default_quotes(miss) or {}
            quotes.update({c: got.get(c) for c in miss})  # 取不到的也记下(None)· 同票下一张不再重取
        return {c: quotes.get(c) for c in codes}

    best: dict[str, dict[str, Any]] = {}
    for r in rows:
        try:
            # 保存点:任何一张读坏(脏 facts 转数失败等)只跳过这一张,不把整个读口的连接拖进 aborted 事务
            with conn.transaction():
                rf = rotation_funding(
                    conn, r["did"], trade_date=trade_date, quote_fn=_cached_quotes
                )
        except Exception as e:  # noqa: BLE001 · 试算只读 · 一张卖单出错不影响其余
            logger.warning(f"rotation_trial · {r['did'][:8]} 跳过 · {type(e).__name__}: {e!s:.80}")
            continue
        if rf.get("funding") is None:
            continue
        cand = {
            "via": r["did"][:8],
            "from_code": rf.get("code"),
            "funding": rf.get("funding"),
            "full_exit": bool(rf.get("full_exit")),
        }
        cur = best.get(str(r["code"]))
        if cur is None or (cand["full_exit"], cand["funding"]) > (cur["full_exit"], cur["funding"]):
            best[str(r["code"])] = cand
    return sorted(best.values(), key=lambda x: (not x["full_exit"], -float(x["funding"] or 0)))


def rotation_trial(
    intent: OrderIntent, ctx: Any, res: QuickCheckResult, sells: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """原试算撞上 `ROTATION_TRIAL_KEYS` ⇒ 按每张可配对卖单再试一遍 · 没撞上 ⇒ None(不印).

    返回 {ok, via, from_code, full_exit, funding, fails, why}:第一张能过的;都过不了 ⇒ 第一张的拦点;
    没有可配对卖单 ⇒ ok=None + why。按 1 手试算 —— 真单本单金额须 ≤ funding(写口照核)。
    """
    from dataclasses import replace

    if not _rotation_can_help(res.fails):
        return None
    sells = [
        s for s in sells if str(s.get("from_code")) != str(intent.code)
    ]  # 卖它自己换它自己不是换仓
    if not sells:
        return {
            "ok": None,
            "why": "今天没有可配对的换仓卖单(庭判要清的仓 · 在途 · 申报价 ≤ 现价 ×1.01)",
        }
    first: dict[str, Any] | None = None
    for s in sells:
        r = quick_check(
            replace(
                intent,
                rotation_funding=s["funding"],
                rotation_from=s["from_code"],
                rotation_full_exit=s["full_exit"],
            ),
            ctx,
        )
        out = {**s, "ok": r.ok, "fails": r.fails}
        if r.ok:
            return out
        first = first or out
    return first


def _safe_rows(conn: Any, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    """读多行 · 包保存点 · 失败 ⇒ [](只影响卡面一句 · 不拖垮指令)."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_act · 读取失败(不阻断)· {type(e).__name__}: {e!s:.100}")
        return []


# 🪦 DEC-338 最后一轮清扫:梯队走强预授权的两个原语 `strong_conversion_today` / `strong_authorization_now`、
#    只给它们用的 `strong_state_holds` 与 `STRONG_STATE_FRESH_MIN`(写口已不调 · 无调用方)连登记表执行点与原语一起删


def _rotation_part(
    conn: Any, input_data: Any, trade_date: Any, trace: dict[str, Any]
) -> dict[str, Any]:
    """买腿带 `rotation_of` ⇒ 解析配对卖单的换仓资金(DEC-303 M1)· 不带 ⇒ {}."""
    ref = str(getattr(input_data, "rotation_of", None) or "").strip()
    if not ref:
        return {}
    rf = rotation_funding(conn, ref, trade_date=trade_date)
    trace["rotation"] = {k: v for k, v in rf.items() if k != "plan"}
    return {
        "rotation_funding": rf.get("funding"),
        "rotation_from": rf.get("code"),
        "rotation_full_exit": bool(rf.get("full_exit")),
    }


# 🪦 2026-11-12 傍晚批 R4(台账 #1181 ③):「剧本 entry_mode='queue_limit' ∧ 没有回封事件 ⇒ 拒 · 有回封 ⇒ 放行」那一支与它的
#   常量 `QUEUE_LIMIT_MODE` / `QUEUE_LIMIT_RETIRED_MSG`(本模块那一份)已删 —— 夜里写口 11-12 起拒 `queue_limit`(`battle_plan.validate_playbook` ·
#   `line_authorization.validate_bench_script` 各有一份拒收句)、生产库全史 0 条 ⇒ 走不到;战法 ⑤ 回封排队(下面 `_reseal_part`)与
#   梯队走强 `seal_queue`(DEC-317)照旧。万一出现旧剧本 ⇒ 按普通区间单核(封死照挂 `sealed_up` · 不排队成交)。


class CitedReadingsError(DeskActError):
    """所引读数与事实不符 / 缺位没写 gaps / 键不在字典 ⇒ 拒单 · 带快核同形的 `fails` 与 `facts`(拒单留痕照写)."""

    def __init__(self, fails: list[dict[str, str]], facts: dict[str, Any]) -> None:
        self.fails = fails
        self.facts = facts
        super().__init__(
            "所引读数对不上事实(只比事实 · 不评价够不够强 · DEC-338):"
            + " · ".join(f"[{f['key']}] {f['msg']}" for f in fails)
        )


# rule:sizing.risk_budget_only
# rule:stop.floor_atr
# rule:desk.stop_one_effective
#: 股数上限 / 止损锚核用的 ATR20 取数(🔴 B-8 · M028 · 前复权 · 与 `position_guard._GUARD_ATR_SQL` 同表同写法)·
#:   评审 money S2(12-04):不 COALESCE 回原价 —— 迁移 0208 约定复权价 NULL 不许回落原价(混进原价行会造一根假的大真实波幅);
#:   NULL 行由 `volatility.atr_pct` 跳过那一根真实波幅(记缺 · 根数不够 ⇒ 走已有的兜底宽度)
_ATR_QFQ_SQL = "SELECT high, low, close FROM daily_quotes_qfq WHERE code = %s ORDER BY trade_date DESC LIMIT 25"
_ATR_ETF_SQL = "SELECT high, low, close FROM etf_daily_quotes WHERE code = %s ORDER BY trade_date DESC LIMIT 25"


def _sizing_stop_width(conn: Any, code: str, *, entry: float, stop: float) -> dict[str, Any]:
    """股数上限用的止损宽度 = **灾难止损的宽度** = max(2 × ATR20 下限, 他写的结构止损宽度 + 余量)· **止损本身不改写**.

    与成交后挂的灾难止损腿同一个取口(`volatility.disaster_width_pct` · DEC-341:灾难止损永远在结构止损下方留一段 ·
    股数按它算)。返 {desk_pct, floor_pct, margin_pct, width_pct, binding, atr20_pct, narrow}:
    `narrow` = 他写的比下限窄(照收 · 回执印一句)。ATR 读不到 ⇒ 下限走偏宽兜底(与落腿同口径)。
    """
    from src.analytics.volatility import atr_pct, disaster_width_pct

    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            # 🔴 全盘复盘 12-03 B-8(M028):ATR 一律前复权(`daily_quotes_qfq` · 除权日不复权会造一根假的巨大真实波幅)·
            #    ETF 日线没有复权视图 ⇒ 照旧读原表(宽基分红极少 · 回执写明)
            cur.execute(
                _ATR_QFQ_SQL if quote_table(code) == "daily_quotes" else _ATR_ETF_SQL,
                (code,),
            )
            atr = atr_pct([dict(r) for r in cur.fetchall()])
    except Exception as e:  # noqa: BLE001 · 读不到 ATR ⇒ 下限按兜底宽度(放宽比放窄安全)
        logger.warning(
            f"desk_act · {code} ATR20 读取失败 ⇒ 下限按兜底 · {type(e).__name__}: {e!s:.80}"
        )
        atr = None
    desk_pct = (entry - stop) / entry * 100.0
    w = disaster_width_pct(desk_pct, atr)
    floor_pct = float(w["floor_pct"])
    return {
        "desk_pct": round(desk_pct, 3),
        "floor_pct": round(floor_pct, 3),
        "margin_pct": round(float(w["margin_pct"]), 3),
        "width_pct": round(float(w["width_pct"]), 3),
        "binding": w["binding"],
        "atr20_pct": atr,
        "narrow": desk_pct < floor_pct - 1e-9,
    }


# rule:desk.home_line_override
# rule:desk.who_is_pushing
def _attribution_check(
    conn: Any, *, code: str, five: dict[str, Any], now: datetime, trace: dict[str, Any]
) -> None:
    """第 ① 行认的对象 ∈ 这只票此刻可认的对象(`desk_floors.object_keys_of` · DEC-341)⇒ 认不上 ⇒ 拒并点名.

    - `reason:` · `cluster:` · `board:`:须在可认集合里 —— 原因词线 = 机器此刻的归属(当天裁定当下生效 · ETF 另认映射表的每条线);
      板块 = 它所属、且此刻在板块强度榜上的那一块(三只恐慌宽基 = 跟踪的宽基指数);题材簇 = 它在某个有效题材簇的核心池里、
      或它的归属线是那个簇的成员线(`desk_floors.object_keys_of` · 簇由研判场 / 执行官用 `record_cluster_ruling` 认)
    - `event:<id>`:那条硬事实(或 `event:research_leg:<腿 id>` 研究观察腿)核过是这只票此刻的事实(同事件账的核对器);
      第 ① 行读数要有一条所属板块此刻强弱的读数(`market.board_strength_top` · v = 板块名 · 须是它所属且在榜的那一块)
    三类都认不上 ⇒「说不出谁在推」拒。
    """
    from src.db.cited_readings import BOARD_STRENGTH_KEY
    from src.db.desk_floors import object_keys_of

    line = five.get("line") or {}
    said = str(line.get("line_key") or "").strip()
    kind = said.split(":", 1)[0]
    objs = object_keys_of(conn, code, now)
    boards = [str(b) for b in objs.get("boards") or []]
    allowed = [str(x) for x in (objs.get("reason"), objs.get("cluster")) if x]
    allowed += [b for b in (*(objs.get("etf_lines") or []), *boards) if b not in allowed]
    trace["line"] = {
        "line_key": said,
        "kind": kind,
        "home_line_key": objs.get("reason"),
        "objects": allowed,
        "boards_at": objs.get("boards_at"),
    }
    if kind == "event":
        from src.core.book_basis import check_event_object

        ok, why, detail = check_event_object(
            conn, code=code, line_key=said, trade_date=now.date(), now=now
        )
        trace["line"]["event"] = {"ok": ok, "why": why, **detail}
        if not ok:
            raise DeskActError(
                f"第 ① 行认的单票事件 {said} 核不过:{why} ⇒ 说不出谁在推,不下"
                f"(此刻可认的对象:{' / '.join(allowed) or '无'})"
            )
        brd = [
            r
            for r in line.get("readings") or []
            if isinstance(r, dict) and str(r.get("key") or "") == BOARD_STRENGTH_KEY
        ]
        if not brd:
            raise DeskActError(
                f"认单票事件 {said} ⇒ 第 ① 行读数要有一条所属板块此刻的强弱({BOARD_STRENGTH_KEY} · v = 板块名)"
            )
        for r in brd:
            v = r.get("v")
            if isinstance(v, str) and v.strip():
                name = v.split(":", 1)[1].strip() if v.startswith("board:") else v.strip()
                if f"board:{name}" not in boards:
                    raise DeskActError(
                        f"认单票事件 {said} 引的板块 {name} 不是 {code} 所属、且此刻在板块强度榜上的板块"
                        f"(此刻可认:{' / '.join(boards) or '无'})"
                    )
        return
    if said in allowed:
        return
    if kind == "board":
        # 🔴 全盘复盘 12-03 B-4(M015 · #1400):板块除「此刻在板块强度榜上」外,「跨日强势前列」(`board_objects.cross_day_strong`)
        #    也认 —— 前提照旧是它所属的板块(不按挂名把别的票拉进来 · 禁区 DEC-306)· 读不到 ⇒ 不扩(照旧拒)
        hit = _cross_day_board_hit(conn, code=code, said=said, now=now)
        if hit is not None:
            trace["line"]["cross_day_strong"] = hit
            return
    notes = " · ".join(str(x) for x in objs.get("notes") or [] if x)
    if not allowed:
        raise DeskActError(
            f"说不出谁在推:{code} 此刻认不出任何对象(原因词线:无归属线 · 题材簇:不在任何有效题材簇的核心池里、归属线也不是簇的成员线 · "
            "板块:它所属的板块此刻都不在板块强度榜上"
            + (f" · {notes}" if notes else "")
            + ")⇒ 不下;"
            "单票事件写 line_key='event:<硬事实记录 id>'"
        )
    hint = {
        "reason": " ⇒ 原因词线与机器归属不同先调 record_line_ruling 改归属(当下对每个读方生效 · 快核线状态与同线计数跟着变),再下这张单",
        "board": " ⇒ 板块要是它所属、且此刻在板块强度榜上或在跨日强势前列(board_objects.cross_day_strong)的那一块",
        "cluster": " ⇒ 题材簇要是它所在的那一个(在核心池里 · 或归属线是簇的成员线);这只票不在这个簇里 ⇒ 认它真正所在的簇、原因词线或板块(簇本身认得不对 ⇒ 先用 record_cluster_ruling 改簇)",
    }.get(kind, "")
    raise DeskActError(
        f"第 ① 行认的 {said} 不是 {code} 此刻可认的对象(可认:{' / '.join(allowed)}){hint}"
    )


def _cross_day_board_hit(
    conn: Any, *, code: str, said: str, now: datetime
) -> dict[str, Any] | None:
    """`said`(`board:<名>`)是 `code` 所属的板块 ∧ 在跨日强势前列 ⇒ 那一行(B-4)· 不是 / 读不到 ⇒ None(不扩 · 读失败写日志)."""
    from src.fetch.board_objects import boards_of_code, cross_day_strong

    name = said.split(":", 1)[1].strip() if ":" in said else said
    try:
        with conn.transaction():
            mine = {str(b) for b in boards_of_code(conn, code, now.date(), now) or []}
        with conn.transaction():
            strong = list(cross_day_strong(conn, now.date()) or [])
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不扩(照旧只认此刻在榜的)
        logger.warning(f"desk_act · {code} 跨日强势板块读不到 · {type(e).__name__}: {e!s:.80}")
        return None
    if said not in mine and f"board:{name}" not in mine and name not in mine:
        return None
    for r in strong:
        keys = {
            str(r.get("board_key") or ""),
            f"board:{r.get('name') or ''}",
            str(r.get("name") or ""),
        }
        if said in keys or name in keys:
            return {k: r.get(k) for k in ("board_key", "name", "rs5", "rs20", "over_share", "rank")}
    return None


#: 分时均价锚读分钟盯盘摘要行(`minute_forms.TASK_ID` 同一个任务名)· 今天不晚于此刻、带这只票的最近一拍
_SQL_ANCHOR_VWAP = """
SELECT data_layer->>'at' AS at, data_layer->'per_code'->%(c)s->>'vwap' AS vwap FROM intraday_analysis
 WHERE date = %(d)s AND task_id = %(task)s AND category = 'summary'
   AND data_layer->'per_code' ? %(c)s AND (data_layer->>'at')::timestamptz <= %(t)s
 ORDER BY id DESC LIMIT 1
"""
_SQL_ANCHOR_MA_QFQ = (
    "SELECT trade_date, close FROM daily_quotes_qfq WHERE code = %s AND trade_date < %s "
    "ORDER BY trade_date DESC LIMIT %s"
)
_SQL_ANCHOR_MA_ETF = (
    "SELECT trade_date, close FROM etf_daily_quotes WHERE code = %s AND trade_date < %s "
    "ORDER BY trade_date DESC LIMIT %s"
)


def _anchor_price_of(conn: Any, code: str, kind: str, *, d: date, now: datetime) -> dict[str, Any]:
    """`stop_anchor_price` 的取数一半(会抛 · 调用方兜)⇒ {price, as_of, why}."""
    if kind == "ignition":
        from src.db.ignition import entry_context

        ctx = entry_context(conn, code, d)
        ig = ctx.ignition if ctx is not None else None
        if ctx is None or ig is None or ig.ignition_date is None:
            return {"why": "查不到点火事件(entry_context 没有点火日)"}
        if ig.ref_close_qfq and ctx.close_qfq and ctx.close_raw:
            px = float(ig.ref_close_qfq) * float(ctx.close_raw) / float(ctx.close_qfq)
        elif ig.ref_price_raw:
            px = float(ig.ref_price_raw)
        else:
            return {"why": f"点火日 {ig.ignition_date} 的收盘价缺"}
        return {"price": round(px, 4), "as_of": str(ig.ignition_date)}
    if kind in ("ma5", "ma10", "ma20"):
        n = int(kind[2:])
        sql = _SQL_ANCHOR_MA_QFQ if quote_table(code) == "daily_quotes" else _SQL_ANCHOR_MA_ETF
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, (code, d, n))
            rows = [dict(r) for r in cur.fetchall()]
        closes = [float(r["close"]) for r in rows if r.get("close") is not None]
        if len(closes) < n:
            return {"why": f"{d} 之前的日线只有 {len(closes)} 根收盘 · 不够 {n} 日均线"}
        return {"price": round(sum(closes) / n, 4), "as_of": str(rows[0]["trade_date"])}
    from src.fetch.minute_forms import TASK_ID as _MINUTE_TASK

    row = _one(conn, _SQL_ANCHOR_VWAP, {"c": code, "d": d, "task": _MINUTE_TASK, "t": now})
    if row is None:
        return {"why": "今天分钟盯盘没有这只票的报价(不在分钟报价圈)"}
    raw_vw = row.get("vwap")
    try:
        vw = float(raw_vw) if raw_vw is not None else None
    except (TypeError, ValueError):
        vw = None
    if not vw or vw <= 0:
        return {"why": f"分钟盯盘 {row.get('at')} 那一拍分时均价缺", "as_of": row.get("at")}
    return {"price": round(vw, 4), "as_of": row.get("at")}


# rule:desk.stop_anchor_strong_cost
def stop_anchor_price(
    conn: Any, code: str, kind: str, *, d: date, now: datetime, stop: float | None = None
) -> dict[str, Any]:
    """第 ④ 行锚的价(M016 · 只对 `STOP_ANCHOR_PRICED` 那几种)⇒
    {kind, priced, price, as_of, basis, why, stop_vs_anchor_pct, line}.

    读不到不抛、不拦:`price=None` + `why`(回执照印「读不到 · 为什么」)· 给了 `stop` ⇒ 另算结构止损在锚下多少
    (负 = 在锚下方;≥0 = 止损写在锚上方,锚和止损价对不上 —— 照收,只印)。"""
    rec: dict[str, Any] = {
        "kind": kind,
        "priced": kind in STOP_ANCHOR_PRICED,
        "price": None,
        "as_of": None,
        "basis": STOP_ANCHOR_PRICED.get(kind),
        "why": None,
    }
    if kind not in STOP_ANCHOR_PRICED:
        rec["why"] = "这一种锚机器不取价(执行官按就绪包博弈价位自己定)"
        return rec
    try:
        with conn.transaction():
            rec.update(_anchor_price_of(conn, code, kind, d=d, now=now))
    except Exception as e:  # noqa: BLE001 · 读数行:读不到照印为什么,不拦单(M016 · 不是闸)
        rec["why"] = f"锚价读失败({type(e).__name__}: {e!s:.60})"
    zh = STOP_ANCHOR_PRICED[kind].split(" = ")[0]
    px = rec.get("price")
    if px is None:
        rec["line"] = f"止损锚 {zh} · 锚价读不到({rec['why']})"
        return rec
    if stop is not None and stop > 0:
        rec["stop_vs_anchor_pct"] = round((float(stop) / float(px) - 1) * 100, 2)
        side = (
            f"结构止损 {stop:g} 在锚下 {abs(rec['stop_vs_anchor_pct']):.2f}%"
            if rec["stop_vs_anchor_pct"] < 0
            else f"结构止损 {stop:g} 不在锚下方(高 {rec['stop_vs_anchor_pct']:.2f}% · 锚和止损价对不上 · 照收)"
        )
    else:
        side = "结构止损没给"
    rec["line"] = f"止损锚 {zh} {px:g}(截点 {rec['as_of']})· {side}"
    return rec


# rule:desk.stop_anchor_strong_cost
def _stop_anchor_check(
    five: dict[str, Any], *, price: float, stop: float, atr20: float | None, trace: dict[str, Any]
) -> None:
    """第 ④ 行 `stop_anchor.atr_multiple` 机器核:真值 = 申报价到结构止损的宽度 ÷ ATR20(`volatility.stop_width_in_atr`)·
    与他写的差 > `STOP_ANCHOR_ATR_TOL` ⇒ 拒并回真值;真值 < `STOP_ANCHOR_NARROW_ATR` ⇒ 必带 `stop_note`(≥`STOP_NOTE_MIN_CHARS` 字).
    ATR20 读不到 ⇒ 不核倍数(如实记「未核」)· 窄不窄按他写的倍数判。"""
    from src.analytics.volatility import stop_width_in_atr

    risk = five.get("risk") or {}
    sa = risk.get("stop_anchor") or {}
    cited = float(sa.get("atr_multiple") or 0.0)  # 形状核已保证 >0 的数
    truth = stop_width_in_atr(price, stop, atr20)
    rec: dict[str, Any] = {
        "kind": sa.get("kind"),
        "cited": cited,
        "truth": None if truth is None else round(truth, 2),
        "atr20_pct": atr20,
        "checked": truth is not None,
    }
    trace["stop_anchor"] = rec
    # 12-03 B-13:倍数写错与「窄止损要一句为什么」两项一次收齐(窄不窄按真值判 · 真值读不到按他写的)
    probs: list[dict[str, str]] = []
    if truth is not None and abs(cited - truth) > STOP_ANCHOR_ATR_TOL:
        probs.append(
            _five_item(
                "risk.stop_anchor.atr_multiple",
                f"第 ④ 行 risk.stop_anchor.atr_multiple 写 {cited:g},机器真值 {truth:.2f}"
                f"(申报价 {price:g} 到结构止损 {stop:g} 的宽度 {(price - stop) / price * 100:.2f}% ÷ ATR20 {atr20}%)"
                f" · 差 > {STOP_ANCHOR_ATR_TOL:g} ⇒ 照真值重写",
            )
        )
    eff = truth if truth is not None else cited
    sweep = stop_sweep_winners(eff)
    if sweep is not None:
        rec["sweep_winners"] = sweep  # 🔴 B-8:必答读数(回执印 · 不改写 · 不拦)
    if (
        eff < STOP_ANCHOR_NARROW_ATR
        and len(str(risk.get("stop_note") or "").strip()) < STOP_NOTE_MIN_CHARS
    ):
        probs.append(
            _five_item(
                "risk.stop_note",
                f"结构止损只离申报价 {eff:.2f} 个日波幅(< {STOP_ANCHOR_NARROW_ATR:g})⇒ 第 ④ 行要写 risk.stop_note 一句为什么"
                f"(≥{STOP_NOTE_MIN_CHARS} 字 · 止损离得近是买在高位的后果:出场要和入场配套定)"
                + (f" · {sweep['line']}" if sweep else ""),
            )
        )
    if probs:
        raise DeskShapeError("第 ④ 行止损不全", probs)
    if truth is None:
        rec["why"] = "ATR20 读不到 ⇒ 倍数未核"


# rule:desk.first_seal_three_kinds
def _first_seal_check(
    conn: Any, *, code: str, five: dict[str, Any], now: datetime, trace: dict[str, Any]
) -> None:
    """首封三选一 · 选 `hard_catalyst` ⇒ 硬事实表(只经 `hard_facts.latest_facts`)查得到那一行 ∧ 是这只票的硬催化、不是负面行."""
    fs = five.get("first_seal") or {}
    trace["first_seal"] = {"kind": fs.get("kind"), "hard_fact_id": fs.get("hard_fact_id")}
    if fs.get("kind") != "hard_catalyst":
        return
    from src.db.hard_facts import latest_facts

    facts = latest_facts(conn, code, now, kinds=list(CATALYST_FACT_KINDS))
    hit = next((f for f in facts if int(f.get("id") or -1) == int(fs["hard_fact_id"])), None)
    if hit is None or str(hit.get("polarity") or "") == "negative":
        ids = [
            f"{f.get('id')}({f.get('fact_kind')})" for f in facts if f.get("polarity") != "negative"
        ]
        raise DeskActError(
            f"首封选 hard_catalyst,但硬事实表里查不到 {code} 的那一行 #{fs['hard_fact_id']}"
            f"(截至 {now:%H:%M} 已公开、未过期的硬催化:{' / '.join(ids) or '无'})"
        )
    trace["first_seal"]["fact"] = {
        "fact_kind": hit.get("fact_kind"),
        "title": str(hit.get("title") or "")[:80],
    }


def distribution_ack_problems(ack: Any, object_key: str) -> list[str]:
    """板块派发确认那一条必答读数(`line.distribution_ack`)的形状核 ⇒ 问题句(纯函数 · 12-03 B-14 · 空 = 答了).

    `object_key` = 触发派发确认的那块板(`object_state_strict.trigger_key`)· 要点名它 · `why` ≥ `BOARD_DISTRIBUTION_ACK_MIN_CHARS`
    字且带数字或时点(引一条当下读数说「已判派发确认 · 为什么还买」)。"""
    from src.core.quick_check import BOARD_DISTRIBUTION_MUST_READING

    if not isinstance(ack, dict):
        return [
            f"所认对象 {object_key} 此刻{BOARD_DISTRIBUTION_MUST_READING}(不拦)⇒ 第 ① 行要写 line.{BOARD_DISTRIBUTION_ACK_FIELD}"
            "={object_key, why}:已判派发确认 · 为什么还买"
        ]
    out: list[str] = []
    k = str(ack.get("object_key") or "").strip()
    if k != object_key:
        out.append(
            f"line.{BOARD_DISTRIBUTION_ACK_FIELD}.object_key 要点名触发派发确认的那块板 {object_key}(收到 {k!r})"
        )
    why = str(ack.get("why") or "").strip()
    if len(why) < BOARD_DISTRIBUTION_ACK_MIN_CHARS or not has_digit_or_time(why):
        out.append(
            f"line.{BOARD_DISTRIBUTION_ACK_FIELD}.why 要 ≥{BOARD_DISTRIBUTION_ACK_MIN_CHARS} 字且带数字或时点"
            f"(引一条当下读数说派发确认了为什么还买 · 收到 {len(why)} 字)"
        )
    return out


# rule:gates.default_block_overridable
def _board_distribution_part(
    conn: Any,
    *,
    code: str,
    five: dict[str, Any],
    object_key: str | None,
    now: datetime,
    trace: dict[str, Any],
    items: list[dict[str, str]],
) -> None:
    """五行买入:这笔牵涉到的对象里最严的那个是**板块派发确认** ⇒ 第 ① 行必带 `line.distribution_ack`(必答读数 · 不拦 · 12-03 B-14)·
    缺 / 写错 ⇒ 进缺项收集器(`items`)· trace 印状态与依据句;状态读不到 ⇒ 不要求(快核按读不到那一路必答)。
    最严对象与快核同一个取法(`desk_floors.object_state_strict` · 第 ① 行 ∪ 归属线 ∪ 所在簇 · 题材簇 / 原因词线派发确认压过板块)。"""
    from src.core.quick_check import BOARD_DISTRIBUTION_MUST_READING, distribution_must_answer
    from src.db.desk_floors import object_state_strict
    from src.db.desk_rejections import shape_item

    try:
        with conn.transaction():  # 保存点:读失败不毒化外层事务
            o = object_state_strict(conn, code, object_key, now)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不要求这一条(快核那边按读不到必答)
        trace["board_distribution"] = {"read_error": f"{type(e).__name__}: {e!s:.80}"}
        return
    if not o or str(o.get("state")) != "distribution":
        return
    trig = str(o.get("trigger_key") or "")
    if not distribution_must_answer(trig):
        return  # 题材簇 / 原因词线派发确认 ⇒ 快核默认拦(可改判)· 这里不收读数顶替
    ack = (five.get("line") or {}).get(BOARD_DISTRIBUTION_ACK_FIELD)
    trace["board_distribution"] = {
        "label": BOARD_DISTRIBUTION_MUST_READING,
        "object_key": trig,
        "state": "distribution",
        "source": o.get("source"),
        "detail": o.get("detail"),
        "ack": ack if isinstance(ack, dict) else None,
    }
    for why in distribution_ack_problems(ack, trig):
        items.append(
            shape_item(
                f"line.{BOARD_DISTRIBUTION_ACK_FIELD}",
                why,
                five_fix_of(f"line.{BOARD_DISTRIBUTION_ACK_FIELD}"),
            )
        )


# rule:line.same_line_max(DEC-338 起同线上限由快核键 same_line 对每一笔新开核 · 本函数不再数)
# rule:desk.plan_gate_vetoed_unreleased(DEC-338 退场 · 不再调否决 / 未放行门)
# rule:bench.conversion_strong_path(DEC-338 退场 · 梯队走强路径删)
# rule:desk.price_rail(DEC-338 退场 · 买区栏杆删 · 位置改进五行 distance)
# rule:desk.late_confirm(DEC-338 退场 · 晚确认删)
# rule:desk.line_new_first(DEC-338 退场 · 新主线首笔分支删)
# rule:desk.buy_five_lines
# rule:desk.stop_one_effective
# rule:desk.capability_boundary
def desk_buy_checks(
    conn: Any, *, input_data: Any, code: str, trade_date: Any, now: datetime
) -> dict[str, Any]:
    """执行官指令落库前的写口核(快核之前)· 返 {initiative_kind, price_trace, swap_plan_id, queue_limit, first_seal, sizing_target_pct, …}.

    买入(DEC-338 · 行为表三):形状已由 `validate_directive_basis` 核过 ⇒ 这里按序核
    ① 所引读数对事实(`cited_readings.check_basis` · 只比事实)② 归属(第 ① 行的线 = `homes_asof`)③ 入场类别的事实前提
    (首封硬催化查硬事实表 · 宽线 ETF 查映射表与线封板)④ 止损与股数(上限按「他写的宽度」与「2 × ATR」较宽的算 · 止损不改写)
    ⑤ 回封排队旗 · 换仓配对 · 次日剧本。底线(线状态 · 同线 · 亏钱闸 · 停手线 · 单只 / 持仓数 / 总仓)归随后的快核。
    卖出:只记主动性分类与今日机器代卖事实(一个字不改)。
    """
    action = str(input_data.action or "")
    rc = str(input_data.reason_class or "")
    side = "buy" if action in _BUY_ACTIONS else "sell"
    price = float(input_data.price) if input_data.price is not None else None
    stop = float(input_data.stop_loss_trigger) if input_data.stop_loss_trigger is not None else None
    trace: dict[str, Any] = {"used": price, "stop": stop}
    out: dict[str, Any] = {
        "initiative_kind": None,
        "price_trace": trace,
        "swap_plan_id": None,
        "queue_limit": False,
        "first_seal": False,
    }
    if bool(getattr(input_data, "t_isolated", False)):
        return out  # 做T 腿另有记账(DEC-288)· 不进主动性分类
    if side == "sell":
        out["initiative_kind"] = "rotation" if input_data.rotation_of else "conservative"
        # 🔴 2026-11-12(规格评审 EP-A · 防重复卖):这只票今天已有到价被机器照腿代卖 ⇒ 这张不带 arrival_id 的卖单是**另一笔**卖出 ——
        #    不拦(追加卖出就该这么发),但回执与卡面都印一行代卖事实,免得把「补判那次到价」误发成再卖一次
        _auto = auto_sold_today(conn, code, trade_date)
        if _auto:
            trace["auto_sold_today"] = _auto
            notes = getattr(input_data, "advisory_notes", None)
            if isinstance(notes, list):
                notes.append(auto_sold_today_text(_auto))
        return out
    notes = getattr(input_data, "advisory_notes", None)
    d = _as_date(trade_date)
    five: dict[str, Any] | None = None
    if rc == DESK_ENTRY and str(input_data.basis_kind or "") == BASIS_DISCRETION:
        five = input_data.basis_readings if isinstance(input_data.basis_readings, dict) else None
    from src.core.board_rules import BETA_REBOUND_ETFS
    from src.db.desk_rejections import shape_item

    # 🔴 12-03 B-13(#1409 ③):写口这一层互不依赖的几项(所引读数 · 归属 · 入场类别的事实前提 · 行业 ETF · 止损与股数 · 止损锚 ·
    #    止损口径)一次收齐,末了一起拒 —— 不再拒一道改一道。所引读数对不上照旧走快核拒单表(`CitedReadingsError` · 其余几项并进 fails);
    #    底线(快核)在这之后:它按所认对象 / 哪本账 / 股数上限过闸,前面这几项不过时那几个数无从定,所以分两步。
    fact_items: list[dict[str, str]] = []
    cited_fails: list[dict[str, str]] = []
    cited_facts: dict[str, Any] = {}

    def _collect(field: str, fix: str, fn: Any) -> Any:
        try:
            return fn()
        except CitedReadingsError:
            raise
        except DeskShapeError as e:
            fact_items.extend(e.items)
        except DeskActError as e:
            fact_items.append(shape_item(field, str(e), fix))
        return None

    if five is not None:
        from src.db.cited_readings import check_basis

        if _is_etf(code) and code not in BETA_REBOUND_ETFS:
            # 回修五:不在映射表的 ETF 先回映射表那句(归属核对之前 · 宽基三只走恐慌日宽基那一路)
            _collect(
                "stock_code",
                "行业 ETF 要在映射表 config/etf_line_map.yaml 里;宽基三只走恐慌日宽基(book='contra' · panic_index_etf)",
                lambda: etf_map_lines(code),
            )
        ec = str(five.get("entry_class") or "")
        trace["entry_class"] = ec
        trace["distance"] = five.get("distance")
        res = check_basis(conn, basis=five, code=code, trade_date=d, now=now)
        trace["cited"] = res.rows
        if not res.ok:
            cited_fails, cited_facts = list(res.fails), dict(res.facts)
        _collect(
            "line.line_key",
            five_fix_of("line.line_key"),
            lambda: _attribution_check(conn, code=code, five=five, now=now, trace=trace),
        )
        # 🔴 DEC-341 · 快核按所认对象此刻的状态过 `leader_break`(待分流 / 读不到要第 ① 行 ≥2 条读数)
        out["object_key"] = str((five.get("line") or {}).get("line_key") or "").strip() or None
        # 同一条读数写两遍不算两条(整体评审甲第 4 条 · 待分流要「多答一条分流方向的读数」:要的是另一个键)
        out["line_readings_n"] = len(
            {
                str(r.get("key") or "").strip()
                for r in (five.get("line") or {}).get("readings") or []
                if isinstance(r, dict) and str(r.get("key") or "").strip()
            }
        )
        # 🔴 DEC-341 · 改判之后 30 分钟内在同一对象上买入 ⇒ 指令账留一格(`gates.default_block_overridable` · 只作读数 · 不拦)
        from src.db.desk_floors import rejudged_objects

        _rj = rejudged_objects(conn, code, out["object_key"], now)
        if _rj:
            trace["rejudged_within_30m"] = True
            trace["rejudged_objects"] = _rj
        # 🔴 12-03 B-14 · 板块派发确认 = 必答读数(第 ① 行 line.distribution_ack · 不拦 · 缺了并进同一个缺项收集器)
        _board_distribution_part(
            conn,
            code=code,
            five=five,
            object_key=out["object_key"],
            now=now,
            trace=trace,
            items=fact_items,
        )
        if ec == "first_seal":
            _collect(
                "first_seal.hard_fact_id",
                five_fix_of("first_seal"),
                lambda: _first_seal_check(conn, code=code, five=five, now=now, trace=trace),
            )
            out["first_seal"] = True
        if ec == "line_basket_etf" and not _is_etf(code):
            # rule:etf.wide_line_leg
            fact_items.append(
                shape_item(
                    "entry_class",
                    f"入场类别 line_basket_etf 只给映射表(config/etf_line_map.yaml)里的行业 ETF —— {code} 不是 ETF",
                    five_fix_of("entry_class"),
                )
            )
        if ec == "panic_index_etf" and code not in BETA_REBOUND_ETFS:
            # rule:etf.beta_rebound
            fact_items.append(
                shape_item(
                    "entry_class",
                    f"入场类别 panic_index_etf 只给三只恐慌宽基({' / '.join(sorted(BETA_REBOUND_ETFS))})—— {code} 不是",
                    five_fix_of("entry_class"),
                )
            )
        if ec == "reseal":
            # 🔴 12-03 B-5 ⑤(M144 · M011):放开涨停价下单 = 叫醒同一个判据 —— 成员表回封窗那一格 ∧ 不是秒级回封
            #   (`minute_forms.reseal_window_now`)· 不再只认龙头分歧事件态 `reseal` 与持仓分钟态 `resealed`;封死不买、不挂排队单照旧
            from src.fetch.minute_forms import reseal_window_now

            try:
                with conn.transaction():
                    ok_rw, why_rw, b_rw = reseal_window_now(conn, code, now)
            except Exception as e:  # noqa: BLE001 · 读不到 = 不放行(封死照拦 · 留痕)
                ok_rw, why_rw, b_rw = None, f"回封窗读不到({type(e).__name__})⇒ 不放行", {}
                if isinstance(notes, list):
                    notes.append(f"回封窗读不到 ⇒ 不放行 · {type(e).__name__}: {e!s:.80}")
            trace["reseal"] = {
                "window": ok_rw,
                "why": why_rw,
                **{k: (str(v) if k == "member_tick" else v) for k, v in b_rw.items()},
            }
            if ok_rw is True:
                out["queue_limit"] = True  # 回封窗里可挂涨停价(快核其余底线照拦)
    # 🔴 DEC-341 · 哪本账(规则 `book.three_books`):逆向 / 事件账的引用机器核是不是事实 —— 核不过不拒单,按顺势账过闸
    _book_part(
        conn,
        input_data=input_data,
        five=five,
        code=code,
        d=d,
        now=now,
        out=out,
        trace=trace,
        notes=notes,
    )
    # 🔴 DEC-341:盘中买 ETF 分两路 —— 三只恐慌宽基(`BETA_REBOUND_ETFS`)只收核过恐慌格的逆向账(`etf.beta_rebound`);
    #    其余 ETF 一律过行业 ETF 那三样核(`etf.wide_line_leg`)· 不看入场类别(选别的类别绕不开)· 五行与用户坚持同一条路
    if _is_etf(code):
        if code in BETA_REBOUND_ETFS:
            _collect(
                "book_basis",
                "book='contra' + book_basis={kind: 'panic_grid'} + entry_class='panic_index_etf'",
                lambda: _panic_index_etf_check(code=code, five=five, out=out, trace=trace),
            )
        else:
            # rule:etf.wide_line_leg
            _collect(
                "line.line_key",
                "行业 ETF 的第 ① 行认映射表里它对应的那条线 · 线此刻要有封板",
                lambda: etf_wide_line_checks(
                    conn, code=code, input_data=input_data, now=now, trace=trace
                ),
            )
    # ④ 止损与股数(DEC-338 · C4):生效止损 = 他写的那条;上限按较宽的宽度算
    #    🔴 W4d 回修 F1:任何买入(五行 ·用户坚持 · 换仓买腿 · 做T 先买腿上面已另走)都要 申报价 > 止损 > 0;
    #    价或止损缺 ⇒ 写口就拒 —— 快核拿到的买单必有以损定仓的股数上限(`sizing_target_pct` 不许「没算」)
    w: dict[str, Any] | None = None
    if price is None or stop is None:
        fact_items.append(
            shape_item(
                "price / stop_loss_trigger",
                "买入指令必带 price(申报价)与 stop_loss_trigger(止损)⇒ 申报价 > 止损 > 0"
                "(以损定仓按这两个数算股数上限 ·用户坚持的区间单给 price_range 也行 · 五行买入要写 price)",
                "price=10.0, stop_loss_trigger=9.3(申报价 > 止损 > 0)",
            )
        )
    elif not (0 < stop < price):
        fact_items.append(
            shape_item(
                "price / stop_loss_trigger",
                f"止损 {stop:g} / 申报价 {price:g} ⇒ 买入指令要 申报价 > 止损 > 0",
                "止损写在申报价下方(结构位)· 申报价 > 止损 > 0",
            )
        )
    else:
        from src.analytics.position_sizing import compute_position_size

        w = _sizing_stop_width(conn, code, entry=price, stop=stop)
        r = compute_position_size(rr=None, stop_distance_pct=w["width_pct"])
        solo = r.solo_size if r.solo_size is not None else r.size
        if solo is None:
            fact_items.append(
                shape_item(
                    "stop_loss_trigger",
                    f"以损定仓没算出股数上限(止损宽度 {w['width_pct']}%)⇒ 不下这张买单(快核不收没有上限的买单)",
                    "止损写在一个算得出宽度的结构位(申报价 > 止损 > 0)",
                )
            )
        else:
            out["sizing_target_pct"] = float(solo)
            trace["sizing"] = {**w, "target_pct": solo}
        if five is not None:
            _collect(
                "risk.stop_anchor.atr_multiple",
                five_fix_of("risk.stop_anchor"),
                lambda: _stop_anchor_check(
                    five, price=price, stop=stop, atr20=w.get("atr20_pct"), trace=trace
                ),
            )
            # M016:点火位 / 均线 / 分时均价三种锚机器取价 ⇒ 回执印锚价与结构止损在锚下多少(必答读数 · 读不到照印 · 不拦)
            _kind = str(((five.get("risk") or {}).get("stop_anchor") or {}).get("kind") or "")
            if _kind in STOP_ANCHOR_PRICED:
                trace.setdefault("stop_anchor", {})["anchor"] = stop_anchor_price(
                    conn, code, _kind, d=d, now=now, stop=stop
                )
    # 结构止损的口径(顶层 `stop_basis` · 缺省 hold_15m · 规则 `stop.two_kinds`)⇒ 指令账 `desk_directives.stop_basis`(成交钩子读)
    sb = str(getattr(input_data, "stop_basis", None) or STOP_BASIS_DEFAULT)
    if sb not in STOP_BASES:
        fact_items.append(
            shape_item(
                "stop_basis",
                STOP_BASIS_TOUCH_REJECT
                if sb == "touch"
                else f"stop_basis ∈ {list(STOP_BASES)}(收到 {sb!r})· {STOP_BASIS_TOUCH_REJECT}",
                "stop_basis='hold_15m'(缺省 · 跌破后 15 分钟没收回)| 'close'(收盘在其下)",
            )
        )
    # 末了一起拒:所引读数对不上 ⇒ 照旧快核拒单表那一路(其余几项并进 fails · 一次看全);只有其余几项 ⇒ 写口闸拒(带 items)
    if cited_fails:
        raise CitedReadingsError(
            [
                *cited_fails,
                *(
                    {
                        "key": it["field"],
                        "msg": it["why"] + (f" ⇒ 写法:{it['fix']}" if it["fix"] else ""),
                    }
                    for it in fact_items
                ),
            ],
            cited_facts,
        )
    if fact_items:
        raise DeskShapeError("买入写口核不过(事实 · 归属 · 止损)", fact_items)
    out["stop_basis"] = sb
    if w is not None and w["narrow"] and isinstance(notes, list):
        notes.append(
            f"止损窄于 2 × ATR · 股数已按灾难止损宽度 {w['width_pct']:.2f}% 算(你写 {w['desk_pct']:.2f}% · 下限 {w['floor_pct']:.2f}% · "
            f"生效止损仍是你写的 {stop})"
        )
    out.update(_rotation_part(conn, input_data, trade_date, trace))
    held = _one(
        conn,
        "SELECT 1 AS x FROM holdings WHERE code = %s AND closed_at IS NULL AND quantity_shares > 0 LIMIT 1",
        (code,),
    )
    if input_data.rotation_of:
        out["initiative_kind"] = "rotation"
    elif action in _ADD_ACTIONS or held:
        out["initiative_kind"] = "add_intraday"
    else:
        out["initiative_kind"] = DESK_ENTRY
    _apply_next_day_plan(input_data, price, trace)
    _seed_thesis_fields(input_data, five, stop, trace)
    return out


# rule:etf.beta_rebound
def _panic_index_etf_check(
    *, code: str, five: dict[str, Any] | None, out: dict[str, Any], trace: dict[str, Any]
) -> None:
    """三只恐慌宽基的买入只收:`book='contra'` ∧ `book_basis.kind='panic_grid'` ∧ 机器核过(`book_effective='contra'`)
    ∧ 五行买入另写 `entry_class='panic_index_etf'`(用户坚持不带五行 · 不要求类别)· 不成立 ⇒ 拒并指路.

    今天盘中成立(14:40 那一拍)= 尾盘先买计划仓位的一半;上一交易日成立 = 次日竞价至 10:00 视高开幅度补另一半(用几成由执行官定 · 机器不拆)。
    不再要求挂作战计划 `panic_legs` 那条父决策(恐慌腿专列随 DEC-341 退:庭当晚只给已买的恐慌仓补离场剧本)。"""
    from src.core.book_basis import BOOK_CONTRA

    bk = trace.get("book") or {}
    basis = out.get("book_basis") or {}
    probs: list[str] = []
    if out.get("book") != BOOK_CONTRA or str(basis.get("kind") or "") != "panic_grid":
        probs.append("要写 book='contra' + book_basis={kind:'panic_grid'}(恐慌日的宽基 · 逆向账)")
    elif out.get("book_effective") != BOOK_CONTRA:
        probs.append(f"恐慌格没核过:{bk.get('why') or '—'}")
    if five is not None and str(five.get("entry_class") or "") != "panic_index_etf":
        probs.append(f"五行买入的入场类别要写 panic_index_etf(收到 {five.get('entry_class')!r})")
    if probs:
        raise DeskActError(
            f"闸门 etf.beta_rebound · {code} 是恐慌日的宽基 —— 只在恐慌格成立时作逆向账买(今天 14:40 那一拍成立 = 尾盘先买一半 · "
            "上一交易日成立 = 次日竞价至 10:00 补另一半):"
            + " · ".join(probs)
            + ";产业线的行业 ETF 走 line_basket_etf(映射表 config/etf_line_map.yaml)"
        )
    via = (bk.get("detail") or {}).get("via")
    trace["panic_index_etf"] = {
        "via": via,
        "step": "尾盘先买一半"
        if via == "intraday"
        else "次日补另一半"
        if via == "prev_close"
        else None,
    }


# rule:book.three_books
def _book_part(
    conn: Any,
    *,
    input_data: Any,
    five: dict[str, Any] | None,
    code: str,
    d: date,
    now: datetime,
    out: dict[str, Any],
    trace: dict[str, Any],
    notes: Any,
) -> None:
    """买入的哪本账 ⇒ `out[book · book_effective · book_basis]` + `trace['book']`(核对结论 · 卡面 · 记分)· 核不过回执写明.

    五行买入的 `book` 已由形状核归一(必填);用户坚持没写 = 顺势账,写了照核(`user_insist_readings` 已归一)。"""
    from src.core.book_basis import BOOK_CN, BOOK_TREND, check_book

    rd = input_data.basis_readings if isinstance(input_data.basis_readings, dict) else {}
    src = five if isinstance(five, dict) else rd
    book = str(src.get("book") or BOOK_TREND)
    basis = src.get("book_basis") if isinstance(src.get("book_basis"), dict) else None
    lk = str(((five or {}).get("line") or {}).get("line_key") or "").strip() or None
    bc = check_book(conn, code=code, book=book, basis=basis, trade_date=d, now=now, line_key=lk)
    out["book"] = bc.book
    out["book_effective"] = bc.book_effective
    out["book_basis"] = basis
    trace["book"] = bc.as_dict()
    if bc.downgraded and isinstance(notes, list):
        notes.append(
            f"哪本账:你写的是{BOOK_CN.get(bc.book, bc.book)}({bc.kind})· {bc.why}(受环境档与亏钱闸管 · 指令账记 book_effective=trend)"
        )


# rule:holding.realize_checkpoint
def _seed_thesis_fields(
    input_data: Any, five: dict[str, Any] | None, stop: float | None, trace: dict[str, Any]
) -> None:
    """成交之后必种论点行(DEC-338 · 行为表三「成交之后」③)—— 写口把论点与证伪子句备进决策行,成交钩子照它种.

    指令自己带了 `falsification_clauses` ⇒ 原样;没带 ⇒ 机器合成:① 止损(收盘跌破他写的止损 · 机器可判)② 他写的证伪一句
    (`falsification` · 判不了照传 `mechanical:false`)。论点句没写 ⇒ 第 ① ② 行合成一句(用户坚持 ⇒ 第一条理由)。
    已有生效论点的仓不覆盖(`holding_thesis.seed_thesis_from_clauses` 原样)。兑现复核位 = 次日剧本里他写的 `realize_target`
    (落 `target_prices.realize_target` · 没写不挂 · 出场结构只读指令行这一键)。
    """
    window = getattr(input_data, "realize_window_td", None) or 10
    if not getattr(input_data, "falsification_clauses", None):
        clauses: list[dict[str, Any]] = []
        if stop is not None:
            clauses.append(
                {
                    "clause_no": 1,
                    "text": f"收盘跌破止损 {stop:g}",
                    "due_days": int(window),
                    "condition": {"metric": "close", "op": "<", "value": float(stop)},
                }
            )
        fz = str(getattr(input_data, "falsification", None) or "").strip()
        if fz and five and stop is not None:
            # 🔴 裁定 C14 · 回修四 D1:证伪是写口从五行回填的那一句(只有止损)⇒ 只种第 1 条(止损 · 机器可判),
            #    没有第 2 条;他**自己写了** falsification ⇒ 照旧收为第 2 条(那是他认的失效条件)
            _filled = "falsification" in (getattr(input_data, "_five_piece_filled", None) or [])
            if _filled or fz == five_line_falsification(
                stop, getattr(input_data, "stop_basis", None)
            ):
                fz = ""
        if fz:
            clauses.append(
                {
                    "clause_no": len(clauses) + 1,
                    "text": fz[:300],
                    "due_days": int(window),
                    "mechanical": False,
                }
            )
        if clauses:
            input_data.falsification_clauses = clauses
            trace["thesis_seed"] = "synthesized"
    if not str(getattr(input_data, "thesis_statement", None) or "").strip():
        if five:
            line = five.get("line") or {}
            stock = five.get("stock") or {}
            lr = (line.get("readings") or [{}])[0]
            sr = (stock.get("readings") or [{}])[0]
            text = (
                f"{line.get('line_key')} · {five.get('entry_class')} · {stock.get('role')} / {stock.get('cycle_phase')}"
                f" · {lr.get('key')}={lr.get('v')}@{lr.get('as_of')} · {sr.get('key')}={sr.get('v')}@{sr.get('as_of')}"
            )
        else:
            text = str((getattr(input_data, "reasons", None) or [""])[0])
        if len(text.strip()) >= 10:
            input_data.thesis_statement = text[:2000]
    ndp = trace.get("next_day_plan") or {}
    rt = ndp.get("realize_target")
    tp = dict(getattr(input_data, "target_prices", None) or {})
    if rt is not None and tp.get("realize_target") is None:
        tp["realize_target"] = float(rt)
        input_data.target_prices = tp


# ══ DEC-309 ③ · DEC-341 · 盘中买入的次日预期表(三支 + 三键 · 规则 `holding.next_day_three_branches`)══════════════
#: 三支:超预期 · 符合 · 不及(次日机器逐支对账哪一支成立)
NEXT_DAY_BRANCHES: tuple[str, ...] = ("beat", "inline", "miss")
NEXT_DAY_BRANCH_CN: dict[str, str] = {"beat": "超预期", "inline": "符合", "miss": "不及"}
# 🪦 每支 `if` / `do` 的字数门槛 `NEXT_DAY_IF_MIN_CHARS`(8)/ `NEXT_DAY_DO_MIN_CHARS`(2)—— 三支改成机器编译的 `conds` 后 0 处读 ⇒
#    DEC-342 死件确认删(12-03 · 普查第 14 项)
#: 🪦 DEC-341:旧的一句 `sell_rule`(次日高开 / 平开 / 低开各怎么卖)由三支取代 ⇒ 写了拒并指路
RETIRED_SELL_RULE_KEY = "sell_rule"
#: `base_rate` 必须是标准工具 `card_line` 的原样(两个锚:标题与独立日数)
_BASE_RATE_ANCHORS: tuple[str, ...] = ("同形态基率〔", "独立 ")


def _branch_compiled(text: str) -> dict[str, Any] | None:
    """`if` 句能被线卡 / 票卡那一个条件编译器编成条件 ⇒ 编好的结构(次日结算用)· 编不成 ⇒ None(照收)."""
    from src.db.card_judgement import ConditionError, compile_condition

    try:
        return compile_condition(text, allowed_prefixes=("stock", "line"))
    except ConditionError:
        return None


# rule:holding.no_calendar
# rule:holding.next_day_three_branches
def validate_next_day_plan(plan: Any, *, price: float | None) -> tuple[dict[str, Any], list[str]]:
    """盘中买入的次日预期表(纯函数 · DEC-309 ③ · DEC-341)⇒ (归一后的表, 缺项错误).

    # rule:reading.base_rate_standard_tool(base_rate 只认 `query_form_base_rate` 的 card_line · DEC-309 ②)
    必有:三支 `beat` / `inline` / `miss` 各 `{conds: [{key, op, value, at?}], note?, do?}`(只收机器编译得了的条件 ·
    `expect_settlement.normalize_branch` · 全盘复盘 12-03 B-9;旧写法 `if` 一句只在整句编得成时收)· `realize_target`(复核点 · 高于申报价)· `gap_stop_pct`(次日低开到 −X% 在竞价走 · 1~20)·
    `base_rate`(标准工具基率一行)。不写按天数的条款(`holding.no_calendar` · 夜里写口同一把尺)。只写旧的 `sell_rule` ⇒ 拒并指路。
    """
    from src.db.battle_plan import time_stop_clause_err
    from src.db.expect_settlement import EXPECT_FORMAT_HINT, normalize_branch
    from src.db.line_authorization import GAP_STOP_PCT_RANGE

    p = dict(plan) if isinstance(plan, dict) else {}
    errs: list[str] = []
    if RETIRED_SELL_RULE_KEY in p:
        errs.append(
            "next_day_plan.sell_rule 已退役(DEC-341)⇒ 改写三支 beat 超预期 / inline 符合 / miss 不及,各 {conds: [{key, op, value, at?}], note?}"
        )
    # 🔴 全盘复盘 12-03 B-9(M029 必修):每支只收机器编译得了的条件 —— `conds` 列表(键来自读数字典 · 值可带正负号)·
    #    自然语言写进 `note` · 带「或」/ 写今天的事(「今天收盘封板」)/ 夹人话的 `if` 一律拒并给正确写法;`do` 可写可不写
    #    (不及 ⇒ 必答走或留 · 不设默认走)。🪦 修前「`if` ≥8 字含数字 · 编不成照收」那一道退(12-01 27 行 0 行编成)
    branches: dict[str, Any] = {}
    branch_errs: list[str] = []
    for b in NEXT_DAY_BRANCHES:
        raw = p.get(b)
        nb, e = normalize_branch("next_day_plan", b, raw)
        branch_errs += e
        # 不写按天数的条款(`holding.no_calendar` · 夜里写口同一把尺):他写的每一段话都核(编没编成都核)
        for part in ("if", "note", "do"):
            text = str((raw or {}).get(part) or "").strip() if isinstance(raw, dict) else ""
            ts_err = time_stop_clause_err(f"next_day_plan.{b}.{part}", text) if text else None
            if ts_err:
                branch_errs.append(ts_err)
        if nb is None:
            continue
        branches[b] = {**nb, "if_compiled": (nb["conds"] or [None])[0]}
    if branch_errs:
        errs += [*branch_errs, EXPECT_FORMAT_HINT]
    rt_f, gap_f = _fnum(p.get("realize_target")), _fnum(p.get("gap_stop_pct"))
    if rt_f is None:
        errs.append("next_day_plan.realize_target 缺(复核点价位)")
    elif price is not None and rt_f <= price:
        errs.append(f"next_day_plan.realize_target {rt_f} 须高于申报价 {price}")
    lo_g, hi_g = GAP_STOP_PCT_RANGE
    if gap_f is None or not lo_g <= abs(gap_f) <= hi_g:
        errs.append(
            f"next_day_plan.gap_stop_pct 缺或越界(次日低开到 −X% 在竞价走 · ∈ [{lo_g:.0f}, {hi_g:.0f}])"
        )
    br = str(p.get("base_rate") or "").strip()
    if not all(a in br for a in _BASE_RATE_ANCHORS):
        errs.append(
            "next_day_plan.base_rate 必须原样抄 `query_form_base_rate` 返回的 `card_line`"
            "(条件按这只票此刻的板幅 / 昨日连板 / 今日涨幅带 / 是否封板 · 临时 SQL 算的基率不作依据 · DEC-309 ②)"
        )
    norm = {
        **branches,
        "realize_target": rt_f,
        "gap_stop_pct": None if gap_f is None else -abs(gap_f),
        "base_rate": br or None,
    }
    return norm, errs


def _apply_next_day_plan(input_data: Any, price: float | None, trace: dict[str, Any]) -> None:
    """买单写口末段(DEC-309 ③ · DEC-341):盘中买入必须带次日预期表 ⇒ 落 `price_trace.next_day_plan`(卡面印 · 19:05 挂次日竞价离场腿)."""
    norm, errs = validate_next_day_plan(getattr(input_data, "next_day_plan", None), price=price)
    if errs:
        raise DeskActError(
            "DEC-309 ③ · 盘中买入要先想清楚明天怎么卖(T+1 当天卖不了 · `#1019`):" + ";".join(errs)
        )
    trace["next_day_plan"] = norm


def next_day_branches_line(nd: dict[str, Any], *, clip: int = 40) -> str:
    """次日预期表三支 ⇒ 卡面一句「超预期:if ⇒ do ‖ 符合:… ‖ 不及:…」(纯函数)."""
    parts = []
    for b in NEXT_DAY_BRANCHES:
        x = nd.get(b) or {}
        if x.get("if") or x.get("do"):
            parts.append(
                f"{NEXT_DAY_BRANCH_CN[b]}:{clip_reading(x.get('if'), clip)} ⇒ {clip_reading(x.get('do'), clip)}"
            )
    return " ‖ ".join(parts)


#: 放过理由至少多长(一句带读数的话 · 与 set_gear 理由同口径:含数字或时点)
PASS_REASON_MIN_CHARS = 12
#: 🔴 DEC-303 B4 · DEC-338 换对象:尾盘窗必答 = 当下最强的若干条线 + 每只持仓(W2b `build_tail_window`)逐条写「买 / 不买」(必答不是必买)——
#:   「不买」走 `desk_act(op='pass', event_ref='tail', line_key / codes, reason, readings)`(逐条落 `tail#YYYYMMDD:<键>`);14:45 起线脉搏核谁没答 ⇒ 记 unexplained
TAIL_PASS_REF = "tail"
TAIL_PASS_LINE_KEY = "tail_must_answer"
#: 恐慌腿到点(`panic#<n>`)的放过:买的是宽基 ETF,没有归属线 ⇒ 放过账的线键记这一格占位(2026-11-23 集成评审 · 白天执行拦 1:
#:   竞价全景落的 `panic_leg_due` 事件行不带 `line_key`,原来写口退到票归属也读不出 ⇒ 他按规格写「不买」被拒、10 分钟后机器记未解释)
PANIC_PASS_LINE_KEY = "panic_leg"
#: 单票事件的放过(研究票点火 `research#<n>` · 盘中硬催化 `tactic#<n>` 这类只点到一只票的叫醒):事件行不带线键、这只票此刻也没有归属线
#:   ⇒ 放过账的线键记这一格占位(DEC-341 · 包 B2 第一段查出:原来写口回「读不出属哪条线」,他写不了放过、10 分钟后机器记未解释 ——
#:   与 2026-11-23 恐慌腿到点那一格是同一种病)。放过算不算答了按事件号认,不按线键。
EVENT_PASS_LINE_KEY = "single_stock_event"
#: 机器核「谁没答」的时刻(14:30 必答 + 15 分钟余量 · 线脉搏 14:48:30 / 14:53:30 / 14:58:30 三拍里核)
TAIL_CHECK_FROM = "14:45"
#: 🔴 #1111 ②(2026-11-06)· 放过理由引了「持仓数 / 档位 / 停手线」这类程序底线 —— 认法(键名与中文说法都认)
FLOOR_REASON_RE = re.compile(
    r"max_holdings|gear_cap|gear_new_open|day_stop|持仓数|持仓上限|持仓\s*\d+\s*/\s*上限|同时持仓|档位上限|档位已满"
    r"|环境档已满|新仓上限|新开上限|停手线"
)
#: 一次放过最多替几只票跑换仓试算(每只要取一次报价 · 尾盘必答一次常是 1~3 只)
FLOOR_PASS_TRIAL_MAX = 6


# rule:desk.rotation_exempt
def floor_pass_rotation_ok(conn: Any, codes: list[str], trade_date: Any) -> list[dict[str, Any]]:
    """理由引底线的放过 ⇒ 同刻按「买 1 手」再试一遍换仓(与 `quick_review` / `query_battle_plan` 同一函数)· 返换仓能过的票.

    🔴 #1111 ②:11-05 两场约 25 条放过写「max_holdings / gear_new_open 拦」一律记 explained,而 XXXXXX 两张整仓清仓单
    可配对、15:15 试算三只全过 —— 机器当场对照,能过的那几只本行改记 unexplained(次夜段 C 必答)。
    只读 · 任何一步读坏 ⇒ 这只当没试出来(不把放过账这笔事务拖进 aborted · 不冤枉执行官)。
    """
    from src.db.desk_quick_review import _trial

    sells: list[list[dict[str, Any]]] = []

    def _rot_sells() -> list[dict[str, Any]]:
        if not sells:
            sells.append(rotation_sells_for_trial(conn, trade_date))
        return sells[0]

    out: list[dict[str, Any]] = []
    for c in codes[:FLOOR_PASS_TRIAL_MAX]:
        try:
            with conn.transaction():
                t = _trial(conn, str(c), _rot_sells)
        except Exception as e:  # noqa: BLE001 · 试算只读 · 失败只少一只
            logger.warning(f"desk_act · 放过换仓对照 {c} 跳过 · {type(e).__name__}: {e!s:.80}")
            continue
        rt = t.get("rotation_trial") or {}
        if rt.get("ok") is True:
            out.append(
                {
                    "code": str(c),
                    "via": rt.get("via"),
                    "from_code": rt.get("from_code"),
                    "funding": rt.get("funding"),
                }
            )
    return out


#: 🔴 DEC-338 · 放过账认的事件号(叫醒面全部形状 · W2b 事件表):线 `pulse#` · 票 / 分钟盯盘 `tactic#` · 恐慌腿到点 `panic#` ·
#:   研究票点火 `research#` · 尾盘窗 `tail#…`(逐条:`tail#YYYYMMDD:<线键或票码>`)· 数字号都是 `intraday_analysis.id`
PASS_EVENT_RE = re.compile(r"^(pulse|tactic|panic|research)#(\d+)$")
#: 放过账认的线键:规范线键(`reason:<词>` · W0-SPEC §1.2)与板块强度键(`board:<板块名>` · 「线起」事件)
PASS_LINE_KEY_RE = re.compile(r"^(reason|board|cluster):\S+")
#: 事件行「推出」那一刻 = 写完那一刻(12-03 B-11 · M086)—— 与 `line_pulse.WRITTEN_AT_SQL` 同一句(单测钉相等 ·
#:   本模块不 import 线脉搏作业模块)· 迁移 0356 之前的旧行没有 written_at ⇒ 退 created_at(北京墙钟)
EVENT_PUSHED_AT_SQL = "COALESCE(written_at, created_at AT TIME ZONE 'Asia/Shanghai')"


# rule:desk.pass_must_record
def wake_event_for_pass(conn: Any, event_id: int) -> dict[str, Any] | None:
    """叫醒事件行(`intraday_analysis` 一行)⇒ {id, date, task_id, code, codes, line_key, buyable, event};读不到 ⇒ None.

    `buyable` = 事件行 `analysis_layer.wake.buyable`(此刻买得到、没被硬闸拦的买点 · 由事件流标 · 包 B2)⇒ 放过必带 `buy_if`(举证对等)。
    `no_room` = 事件行范围标带 `no_room`(12-03 B-3 ② · 值得买 · 今天装不下)⇒ 放过的答法是一句换不换仓(`kind='no_room'`)。
    `pushed_at` = 事件行写完那一刻(12-03 B-11 · `EVENT_PUSHED_AT_SQL` · 旧行退 created_at)· `object_line_key` = 事件对象上的线键。"""
    return _one(
        conn,
        f"SELECT id, date, task_id, stock_codes->>0 AS code, stock_codes AS codes, {EVENT_PUSHED_AT_SQL} AS pushed_at, "
        "analysis_layer->'wake'->'object'->>'line_key' AS object_line_key, "
        "COALESCE(analysis_layer->>'line_key', analysis_layer->'wake'->>'line_key') AS line_key, "
        "COALESCE(analysis_layer->'wake'->>'buyable', 'false') = 'true' AS buyable, "
        "COALESCE(analysis_layer->'wake'->'scope', '[]'::jsonb) ? 'no_room' AS no_room, "
        "COALESCE(analysis_layer->'wake'->>'event', analysis_layer->>'event_type') AS event "
        "FROM intraday_analysis WHERE id = %s",
        (int(event_id),),
    )


def _pass_readings(readings: Any) -> list[dict[str, Any]]:
    """放过账的读数 ⇒ `[{key, v, as_of, stance?}]`(读数用没用账照它读 · W3)· 至少一条带值与截点 ⇒ 否则 DeskActError."""
    rows = (
        readings
        if isinstance(readings, list)
        else ([readings] if isinstance(readings, dict) else [])
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        k, at = str(r.get("key") or "").strip(), str(r.get("as_of") or "").strip()
        if k and "v" in r and re.match(r"^\d{1,2}:\d{2}$", at):
            item = {"key": k, "v": r.get("v"), "as_of": at}
            if r.get("stance") in ("support", "against"):
                item["stance"] = r["stance"]
            out.append(item)
    if not out:
        raise DeskActError(
            "pass 必带 readings = [{key 读数字典的键, v 值, as_of 'HH:MM', stance?}] 至少一条(放过也要说是看了哪条读数)"
        )
    # 🔴 台账 #1324 · 派工单 D 组 D5 第 3 条:读数键必须在读数字典里(与买入五行同一句拒语 + 列字典里名字相近的键);
    #    十档 / 委比这类现取不落库的盘口读数写进 reason,不进 readings
    from src.core import reading_dictionary as rd
    from src.db.playbook import unknown_key_msg

    bad = [
        unknown_key_msg(f"pass readings[{i}]", r["key"])
        for i, r in enumerate(out)
        if rd.reading(r["key"]) is None
    ]
    if bad:
        raise DeskActError(
            " · ".join(bad) + " ⇒ 十档 / 委比这类现取不落库的盘口读数写进 reason,不进 readings"
        )
    return out


#: `blocked_by` 认的闸键形状(规则键 · 快核键 · `dec<号>_<字母><号>` · `gate_<号>` 都是这个形状 · `desk_rejections.gate_key_of` 同口径)
BLOCKED_BY_RE = re.compile(r"^[a-z][a-z0-9_.\-]{1,60}$")


#: `buy_if` 里「明说盯」的那一格(12-03 B-11 · M082):只有写了 `watch=true` 才登记成条件由机器盯;没写 ⇒ 只记在放过账里
BUY_IF_WATCH_KEY = "watch"


def buy_if_watched(bi: Mapping[str, Any] | None) -> bool:
    """放过账这一条的 `buy_if` 是不是执行官明说「盯」(`watch=true` · 布尔 true 或字符串 'true')—— 只有它才登记成条件."""
    if not isinstance(bi, Mapping):
        return False
    w = bi.get(BUY_IF_WATCH_KEY)
    return w is True or str(w).strip().lower() == "true"


def _buy_if_shape(buy_if: Any) -> dict[str, Any]:
    if (
        not isinstance(buy_if, dict)
        or not buy_if.get("metric")
        or buy_if.get("op") is None
        or buy_if.get("value") is None
    ):
        raise DeskActError(
            "buy_if 要写 {metric 读数字典的键, op, value, valid_until?, watch?}(哪条读数变了就买 · 记在放过账;"
            "要机器盯就同一条里写 watch=true ⇒ 登记成条件 · 成立叫醒 condition_met)"
        )
    out = dict(buy_if)
    out[BUY_IF_WATCH_KEY] = buy_if_watched(buy_if)
    return out


#: 放过那一刻的价取分钟盯盘最近一拍的快照(`minute_watch` 摘要行 `data_layer.per_code[码].price` · 每分钟一拍的实时报价)·
#:   那一拍比此刻旧过这么多分钟 ⇒ 读不到(写空 · 不当 0 · 不另打实时口)—— 判据五件见回执 B-11 ④
PASS_PRICE_MAX_AGE_MIN = 3


def pass_prices(conn: Any, codes: list[str], now: datetime | None = None) -> dict[str, float]:
    """放过那一刻这几只票的价(12-03 B-11 · #1394 前半 · 本路写、路 C 机会账读)⇒ {码: 价}(读不到的码不在返回里).

    取分钟盯盘今天最近一拍(`intraday_analysis` · task_id='minute_watch' · summary)里这几只的现价;那一拍旧过
    `PASS_PRICE_MAX_AGE_MIN` 分钟 / 这只不在报价圈 / 现价 ≤0 ⇒ 不返回(写空)· 读失败 ⇒ {}(只 warning · 不拦放过)。"""
    cs = sorted({str(c).strip() for c in codes or [] if str(c).strip()})
    if not cs:
        return {}
    n = now or now_cn()
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT created_at, (SELECT jsonb_object_agg(k, data_layer->'per_code'->k->'price') "
                "FROM unnest(%s::text[]) AS k) AS px FROM intraday_analysis "
                "WHERE date = %s AND task_id = 'minute_watch' AND category = 'summary' ORDER BY id DESC LIMIT 1",
                (cs, n.date()),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到价不拦放过(写空)
        logger.warning(f"desk_act · 放过那一刻的价读不到 · {type(e).__name__}: {e!s:.80}")
        return {}
    if not row:
        return {}
    at = row.get("created_at")
    if isinstance(at, datetime):
        at = at if at.tzinfo else at.replace(tzinfo=_CN_TZ)
        if (n - at).total_seconds() > PASS_PRICE_MAX_AGE_MIN * 60:
            return {}
    out: dict[str, float] = {}
    for c, v in (row.get("px") or {}).items():
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if f > 0:
            out[str(c)] = f
    return out


# rule:desk.pass_must_record
def pass_buy_if_condition(
    conn: Any,
    *,
    task_id: str,
    buy_if: dict[str, Any],
    codes: list[str],
    line_key: str | None,
    reason: str,
    pass_id: int,
    event_ref: str | None,
) -> int:
    """放过时写的「哪条读数变了就买」**且明说盯**(`buy_if.watch=true` · 12-03 B-11)⇒ 登记一条条件(`source='pass'`)·
    对象:票的键 ⇒ 事件那只票;线的键 ⇒ 放过的那条线 ⇒ 条件号。没写 watch 的 buy_if 不走这里(只记在放过账)."""
    from src.db.desk_conditions import DeskConditionError, register

    metric = str(buy_if.get("metric") or "").strip()
    if metric.startswith("stock."):
        if not codes:
            raise DeskActError("buy_if 引的是票的读数,但这次放过认不出是哪只票 ⇒ 带 codes=[…]")
        target = {"kind": "stock", "key": codes[0]}
    else:
        lk = str(line_key or "")
        kind = {"reason": "line", "cluster": "cluster", "board": "board"}.get(lk.split(":", 1)[0])
        if kind is None:
            raise DeskActError(
                "buy_if 引的是线的读数,但这次放过认不出是哪条线 ⇒ 带 line_key(reason:<词> / board:<板块> / cluster:<簇码>)"
            )
        target = {"kind": kind, "key": lk}
    try:
        reg = register(
            conn,
            task_id=task_id,
            target=target,
            cond={k: buy_if.get(k) for k in ("metric", "op", "value")},
            valid_until=buy_if.get("valid_until"),
            on_met=f"放过 {event_ref or line_key} 时写的「哪条读数变了就买」成立:买不买",
            words=reason,
            source="pass",
            source_ref=f"pass#{pass_id}",
        )
    except DeskConditionError as e:
        raise DeskActError(f"buy_if 登记不成条件:{e}") from e
    return int(reg["condition_id"])


#: 放过账「哪本账」(派工单 E2 收尾 · 迁移 0353 · 与指令账 `book` 同一闭集)
PASS_BOOKS: tuple[str, ...] = ("trend", "contra", "event")
#: 放过账 `kind` 闭集(迁移 0356 `ck_desk_pass_kind` 同一份 · 单测钉):写了理由 · 机器记没答 · 被闸拦 · 今天装不下(12-03 B-3 ②)
PASS_KINDS: tuple[str, ...] = ("explained", "unexplained", "blocked", "no_room")
#: 「今天装不下」的答法开头(12-03 B-3 ②):换 ⇒ 写卖哪只(持仓里的 6 位码)· 不换 ⇒ 一句为什么
NO_ROOM_REASON_RE = re.compile(r"^\s*(不换|换)")
_SIX_DIGIT_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")


def no_room_answer_of(conn: Any, why: str) -> dict[str, Any]:
    """「值得买 · 今天装不下」那条的答法(12-03 B-3 ②)⇒ `{swap, sell}`:只要一句换不换仓 ——
    「换 · 卖 <持仓码> · 因为…」(卖的那只要是此刻的持仓)或「不换 · 因为…」;句子至少 `PASS_REASON_MIN_CHARS` 字(要有为什么),
    不要求读数与 `buy_if`(那是「此刻不买」的举证,这条是「值得买、装不下」)· 形状不对 ⇒ DeskActError 一句写清正确写法。"""
    w = str(why or "").strip()
    m = NO_ROOM_REASON_RE.match(w)
    if m is None or len(w) < PASS_REASON_MIN_CHARS:
        raise DeskActError(
            "pass · 这条是「值得买 · 今天装不下」(只数上限已满 / 同一对象已 2 只):答法只要一句换不换仓 —— "
            f"「换 · 卖 <持仓码> · 因为…」或「不换 · 因为…」(≥{PASS_REASON_MIN_CHARS} 字 · 不用逐条写放过 · "
            f"一条答完同一拍及之后到持仓变化前的都算答了)· 收到 {w[:40]!r}"
        )
    if m.group(1) == "不换":
        return {"swap": False, "sell": None}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code FROM holdings WHERE account_id = 'main' AND closed_at IS NULL "
            "AND COALESCE(quantity_shares, 0) > 0"
        )
        held = {str(r["code"]) for r in cur.fetchall()}
    sells = [c for c in _SIX_DIGIT_RE.findall(w) if c in held]
    if not sells:
        raise DeskActError(
            f"pass · 答「换」要写卖哪只(此刻持仓里的 6 位码 · 持仓 {sorted(held) or '空'})· 例「换 · 卖 XXXXXX · 因为它 3 日弱于篮子」"
        )
    return {"swap": True, "sell": sells[0]}


#: 推成逆向账的事件 = 事件注册表(`line_pulse.EVENT_WRITERS`)里现有的恐慌类叫醒:14:40 恐慌格 · 次日补另一半 · 恐慌仓到期
#:   (派工单 R4:原先登的 panic_half_due / panic_position_due / panic_add 在注册表里不存在 · panic_leg_due 已退役)·
#:   用例钉「每个名字都在注册表里 ∧ 注册表里 panic 开头的都在这里」⇒ 新加恐慌类事件忘了登这里会红,不再靠名字前缀兜底
PASS_CONTRA_EVENTS: frozenset[str] = frozenset(
    {"panic_grid", "panic_topup", "contra_stop_fall"}
)  # 12-03 B-9:panic_exit_due 退役 · B-5:逆向候选止跌(分钟盯盘写)放过没写 book ⇒ 逆向账
#: 推成事件账的事件 = 事件注册表里写方为 trigger_scan 的两类叫醒:盘中硬催化 · 研究观察腿到价且形态成立
#:   (派工单 R4:原先登的 `research_leg` 是事件账依据 / 第 ① 行事件键的种类名,不是叫醒事件名 · 注册表里没有)·
#:   用例钉「每个名字都在注册表里 ∧ 注册表里 research 开头的都在这里」
PASS_EVENT_EVENTS: frozenset[str] = frozenset({"catalyst_hit", "research_ignition"})
#: 主动出手时点(按它答的那一本)
PASS_INITIATIVE_EVENTS: frozenset[str] = frozenset({"initiative_point"})


# rule:desk.pass_must_record
def infer_pass_book(
    prefix: str | None, event: str | None, line_key: str | None, initiative_book: str | None = None
) -> str | None:
    """没写 book 时按事件推哪本账(纯函数):恐慌格 / 恐慌仓类 ⇒ contra · 盘中硬催化与研究观察腿 ⇒ event ·
    主动出手时点 ⇒ 它答的那一本 · 其余线 / 簇 / 板块事件(或只写规范线键)⇒ trend · 推不出 ⇒ None(不猜).

    事件号前缀(`panic#` · `research#`)只在**事件名读不到**时才当依据:`panic#` 竞价表 `auction_table` 也在用(写方同是
    竞价全景),按前缀一律算会把竞价表的放过记成逆向账;`research#` 同一原则(派工单 R4)。"""
    ev = str(event or "")
    pf = str(prefix or "")
    lk = str(line_key or "")
    if ev in PASS_CONTRA_EVENTS or (pf == "panic" and not ev) or lk == PANIC_PASS_LINE_KEY:
        return "contra"
    if ev in PASS_EVENT_EVENTS or (pf == "research" and not ev):
        return "event"
    if ev in PASS_INITIATIVE_EVENTS:
        return initiative_book if initiative_book in PASS_BOOKS else None
    if PASS_LINE_KEY_RE.match(lk):
        return "trend"
    return None


#: 放过写口拒收时给的正确写法(12-03 B-13 · 每项一句)
PASS_BUY_IF_FIX = (
    "buy_if={metric: 'stock.dist_vwap_pct', op: '<=', value: 0.5, valid_until: '11:30', watch: true}"
    "(读数字典里盘中每拍有数的键 · 要机器盯写 watch=true)"
)
PASS_READINGS_FIX = "readings=[{key: 'stock.dist_vwap_pct', v: 0.95, as_of: '10:00', stance: 'against'}](键在读数字典里)"


def _log_desk_act_rejection(
    conn: Any, *, task_id: str, op: str, err: Exception, args: dict[str, Any]
) -> None:
    """放过 / 条件写口拒收 ⇒ `desk_gate_rejections` 一行(12-03 B-13 · 同一连接 · 先回滚本次已写的)· 失败只 warning."""
    from src.db.desk_rejections import record_desk_act_rejection

    record_desk_act_rejection(
        conn,
        task_id=task_id,
        op=op,
        receipt=str(err),
        items=list(getattr(err, "items", None) or []) or None,
        args=args,
    )


def _initiative_book(conn: Any, d: Any, codes: list[str]) -> str | None:
    """主动出手时点那一题:今天最近一次答复里点到这几只票的那一本(读不到 ⇒ None)."""
    r = _one(
        conn,
        "SELECT picks FROM desk_initiative_answers WHERE trade_date = %s ORDER BY answered_at DESC NULLS LAST, id DESC LIMIT 1",
        (d,),
    )
    for p in (r or {}).get("picks") or []:
        if isinstance(p, dict) and (not codes or str(p.get("code") or "") in codes):
            b = str(p.get("book") or "")
            if b in PASS_BOOKS:
                return b
    return None


# rule:desk.tail_must_answer
# rule:desk.pass_must_record
def record_pass(
    conn: Any,
    *,
    task_id: str,
    line_key: str | None,
    event_ref: str | None,
    codes: list[str] | None,
    reason: str | None,
    readings: Any,
    buy_if: Any = None,
    blocked_by: str | None = None,
    book: str | None = None,
    batch_ref: str | None = None,
    commit: bool = True,
    register_buy_if: bool = True,
) -> dict[str, Any]:
    """被叫醒而此刻不买 ⇒ 放过账一行(`desk_pass_ledger` · DEC-338 · 规则键 desk.pass_must_record).

    对象 = 一个叫醒事件号(`PASS_EVENT_RE` · 尾盘窗 `tail`)或一条规范线键(`reason:<词>` · `board:<板块>`)——
    不再是夜里的清单 / 梯队 / 授权线。必带 ≥1 条读数(`[{key, v, as_of}]`)与一句理由(≥ `PASS_REASON_MIN_CHARS` 字 · 含数字或时点)。
    事件号读不到 / 不是今天的 ⇒ 拒;同一场同一事件只记一次。尾盘窗逐条答:带 `line_key`(线)或 `codes`(持仓)·
    每个对象一行 `tail#YYYYMMDD:<线键或票码>`(线脉搏 14:45 起按它核谁没答)。理由引程序底线 ∧ 同刻换仓试算能过 ⇒ `unexplained`(#1111 ②)。
    `book`(派工单 E2 收尾 · 迁移 0353)= 哪本账 ∈ trend / contra / event;没给 ⇒ `infer_pass_book` 按事件推(推不出 ⇒ 空)。
    🔴 12-03 B-11:`buy_if` 照记在放过账;**只有同一条里写了 `watch=true`(明说「盯」)才登记成条件**(M082 · 原来每条都自动登记)·
    放过那一刻的价落 `price_at_pass`(分钟盯盘最近一拍 · 读不到为空)· `batch_ref` / `commit=False` 给批量放过(`record_pass_batch`)用。
    """
    from src.db.desk_rejections import shape_item

    # 🔴 12-03 B-13(#1409 ③):一次收齐全部缺项与错项 —— 形状(账 · buy_if · 闸键 · 对象 · 理由 · 读数)与依赖事件行的几项
    #    (读得到 · 今天 · 买得到要 buy_if · 票对不上 · 认不出线 · 本场已记过)一起报;事件号形状不对 / 读不到时依赖它的那几项无从核
    items: list[dict[str, str]] = []

    def bad(field: str, why: str, fix: str) -> None:
        items.append(shape_item(field, why, fix))

    bk = str(book or "").strip() or None
    if bk is not None and bk not in PASS_BOOKS:
        bad(
            "book",
            f"pass · book 写哪本账 ∈ trend 顺势 / contra 逆向 / event 事件(不写 ⇒ 按事件推)· 收到 {book!r}",
            "book='trend' | 'contra' | 'event'(可不写)",
        )
    bi: dict[str, Any] | None = None
    if buy_if is not None:
        try:
            bi = _buy_if_shape(buy_if)
        except DeskActError as e:
            bad("buy_if", str(e), PASS_BUY_IF_FIX)
    blk = str(blocked_by or "").strip() or None
    if blk is not None and not BLOCKED_BY_RE.match(blk):
        bad(
            "blocked_by",
            f"blocked_by 写闸的键(快核 / 写口闸回执里的那个键 · 如 gear_cap / single_cap / max_holdings · 收到 {blocked_by!r})",
            "blocked_by='gear_cap'",
        )
    lk = str(line_key or "").strip()
    ev = str(event_ref or "").strip() or None
    if not lk and not ev:
        bad(
            "event_ref / line_key",
            "pass 必带 line_key(规范线键 reason:<词> / board:<板块>)或 event_ref(事件行尾的 pulse# / tactic# / panic# / research# · 尾盘 'tail')",
            "event_ref='tactic#12345'(事件行尾原样抄)或 line_key='reason:<原因词>'",
        )
    if (
        lk
        and not PASS_LINE_KEY_RE.match(lk)
        and lk not in (TAIL_PASS_LINE_KEY, PANIC_PASS_LINE_KEY)
    ):
        bad(
            "line_key",
            f"pass · line_key={lk!r} 不是规范线键(reason:<词> · board:<板块> · cluster:<簇码> · W0-SPEC §1.2)—— 旧键空间(court: / mainline: / off_main …)不再收",
            "line_key='reason:<原因词>' | 'board:<板块>' | 'cluster:<簇码>'",
        )
    why = str(reason or "").strip()
    is_tail = ev == TAIL_PASS_REF or (ev or "").startswith(f"{TAIL_PASS_REF}#")
    d = now_cn().date()
    # 🔴 12-03 B-3 ②:「值得买 · 今天装不下」的那条(事件行范围标带 no_room)⇒ 答法只要一句换不换仓(不要求读数 · 不要求 buy_if)·
    #   落 `kind='no_room'`;一条答完,同一拍及之后到持仓变化前的「装不下」必答都算答了(`line_pulse.no_room_answered_at`)
    _m0 = PASS_EVENT_RE.fullmatch(ev or "")
    if ev and not is_tail and not _m0:
        bad(
            "event_ref",
            f"pass · event_ref={ev!r} 不是叫醒事件号(pulse# / tactic# / panic# / research# + 数字 · 尾盘 'tail')",
            "event_ref='tactic#12345'(事件行尾的事件号原样抄)",
        )
    _wev0 = wake_event_for_pass(conn, int(_m0.group(2))) if _m0 else None
    ev_ok = False
    if _m0 and _wev0 is None:
        bad(
            "event_ref",
            f"pass · event_ref={ev} 读不到这条事件(事件行尾的事件号原样抄)",
            "event_ref 照事件行尾原样抄(如 'tactic#12345')",
        )
    elif _m0 and _wev0 is not None and _wev0.get("date") != d:
        bad(
            "event_ref",
            f"pass · event_ref={ev} 是 {_wev0.get('date')} 的事件,不是今天的",
            "只答今天的事件(事件流里今天的那一行)",
        )
    else:
        ev_ok = _wev0 is not None
    no_room = bool((_wev0 or {}).get("no_room"))
    nr_answer: dict[str, Any] | None = None
    rd: list[dict[str, Any]] = []
    if no_room:
        try:
            nr_answer = no_room_answer_of(conn, why)
        except DeskActError as e:
            bad(
                "reason",
                str(e),
                "reason='不换 · 因为现有 4 只都比它强 · 10:12 线内炸板 3 家'(或「换 · 卖 <持仓码> · 因为…」)",
            )
        if readings:
            try:
                rd = _pass_readings(readings)
            except DeskActError as e:
                bad("readings", str(e), PASS_READINGS_FIX)
    else:
        if len(why) < PASS_REASON_MIN_CHARS or not re.search(r"\d", why):
            bad(
                "reason",
                f"pass 理由须 ≥{PASS_REASON_MIN_CHARS} 字且含数字或时点(如「10:12 前排 3 只全封 · 买不进 · 线内炸板 2 家」)",
                "reason='10:12 前排 3 只全封 · 买不进 · 线内炸板 2 家'",
            )
        try:
            rd = _pass_readings(readings)
        except DeskActError as e:
            bad("readings", str(e), PASS_READINGS_FIX)
    tc = sorted({str(c).strip() for c in (codes or []) if str(c).strip()})
    targets: list[tuple[str, str | None, list[str]]] = []  # (line_key, event_ref, codes)
    ev_prefix: str | None = None
    ev_name: str | None = None
    if is_tail:
        # 尾盘窗逐条必答:线(line_key)一行 · 每只持仓(codes)各一行
        if not lk and not tc:
            bad(
                "line_key / codes",
                "尾盘窗的「不买 / 留」要写 line_key(哪条线)或 codes=[哪几只持仓](逐条记)",
                "event_ref='tail' + line_key='reason:<词>' 或 codes=['<持仓码>']",
            )
        if lk and lk != TAIL_PASS_LINE_KEY:
            targets.append((lk, f"{TAIL_PASS_REF}#{d:%Y%m%d}:{lk}", []))
        for c in tc:
            targets.append((lk or TAIL_PASS_LINE_KEY, f"{TAIL_PASS_REF}#{d:%Y%m%d}:{c}", [c]))
    elif ev_ok and _m0 is not None and _wev0 is not None:
        wev = _wev0
        ev_prefix, ev_name = _m0.group(1), str(wev.get("event") or "") or None
        if wev.get("buyable") and buy_if is None and not no_room:
            # rule:desk.pass_must_record · 举证对等(派工单 D 组 D5 第 1 条):买得到的买点放过 ⇒ 必写哪条读数变了就买
            bad(
                "buy_if",
                f"pass · {ev} 是此刻买得到、没被硬闸拦的买点(事件行 buyable=true)⇒ 放过必带 buy_if={{metric, op, value, valid_until?, watch?}}"
                "(哪条读数变了就买 · 举证对等 desk.pass_must_record · 要机器盯就写 watch=true 登记成条件)· 不许只写一句「再看看」",
                PASS_BUY_IF_FIX,
            )
        ecodes = [str(x) for x in (wev.get("codes") or []) if x]
        if tc and ecodes and not set(tc) & set(ecodes):
            bad(
                "codes",
                f"pass · {ev} 是 {ecodes} 的事件,codes={tc} 对不上(不写 codes 写口自动补)",
                "codes 不写(写口按事件补)或写事件里的那只",
            )
        tc = tc or ecodes
        lk = lk or str(wev.get("line_key") or "")
        if not lk and _m0.group(1) == "panic":
            lk = PANIC_PASS_LINE_KEY  # 宽基 ETF 没有归属线:不去读票归属,直接记占位
        if not lk and tc:
            from src.db.desk_floors import home_line_of

            lk = home_line_of(conn, tc[0], now_cn())[0] or ""
        if not lk and tc:
            lk = EVENT_PASS_LINE_KEY  # 事件点到了票、票没有归属线 ⇒ 单票事件占位(不逼他编一条线)
        if not lk:
            bad(
                "line_key",
                f"pass · {ev} 读不出属哪条线 ⇒ 带 line_key(reason:<词>)写",
                "line_key='reason:<原因词>'",
            )
        targets.append((lk, ev, tc))
    elif not ev:
        targets.append((lk, ev, tc))
    # 同一场同一事件只记一次(放在落库之前一并核 · 与上面各项一起报)
    for _t_lk, t_ev, _t_codes in targets:
        if not t_ev:
            continue
        dup = _one(
            conn,
            "SELECT id FROM desk_pass_ledger WHERE trade_date = %s AND task_id = %s AND event_ref = %s",
            (d, task_id, t_ev),
        )
        if dup:
            bad(
                "event_ref",
                f"pass · 本场已对 {t_ev} 记过放过 pass#{dup['id']}(同一事件一场只记一次 · 新读数等新事件再写)",
                "新读数等新事件再写(这一条已经答过了)",
            )
    if items:
        err = DeskShapeError("pass 不收", items)
        if commit:
            _log_desk_act_rejection(
                conn,
                task_id=task_id,
                op="pass",
                err=err,
                args={"event_ref": ev, "line_key": lk, "codes": tc},
            )
        raise err
    # 🔴 #1111 ②:理由引程序底线 ∧ 同刻换仓试算能过 ⇒ 本行记 unexplained(机器对照 · 次夜段 C 必答)
    # rule:gates.rejections_logged · 试算被闸拦而没发指令 ⇒ 放过账 kind='blocked'(带闸的键 · 机会账「被拦」一格按它数)
    kind = "blocked" if blk is not None else "explained"
    rot_ok: list[dict[str, Any]] = []
    all_codes = sorted({c for _, _, cs in targets for c in cs})
    if no_room:
        # 12-03 B-3 ②:答的就是换不换仓 ⇒ 不再拿换仓试算改记 unexplained(#1111 ② 那一条治的是「引底线却没想换仓」)
        kind = "no_room"
        rd = [*rd, {"no_room_answer": nr_answer}]
    elif all_codes and FLOOR_REASON_RE.search(why):
        rot_ok = floor_pass_rotation_ok(conn, all_codes, d)
        if rot_ok:
            kind = "unexplained"
    ids: list[int] = []
    books: list[str | None] = []
    # 12-03 B-11(#1394 前半):放过那一刻的价(每个对象记它第一只票的价 · 读不到为空 · 不当 0)
    px_now = pass_prices(conn, all_codes)
    for t_lk, t_ev, t_codes in targets:
        t_book = bk or infer_pass_book(
            ev_prefix,
            ev_name,
            None if t_codes and t_lk == TAIL_PASS_LINE_KEY else t_lk,
            _initiative_book(conn, d, list(t_codes)) if ev_name in PASS_INITIATIVE_EVENTS else None,
        )
        books.append(t_book)
        # created_at 显式写 now_cn():线脉搏按「事件后 10 分钟内有无 pass」核,两边用同一个钟
        t_px = next((px_now[c] for c in t_codes if c in px_now), None)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "INSERT INTO desk_pass_ledger (trade_date, task_id, line_key, event_ref, codes, kind, reason, readings, created_at, "
                "buy_if, blocked_by, book, price_at_pass, batch_ref) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    d,
                    task_id,
                    t_lk,
                    t_ev,
                    list(t_codes),
                    kind,
                    why[:500],
                    Jsonb(rd if not rot_ok else [*rd, {"rotation_trial_at_pass": rot_ok}]),
                    now_cn(),
                    Jsonb(bi) if bi is not None else None,
                    blk,
                    t_book,
                    t_px,
                    batch_ref,
                ),
            )
            ids.append(int((cur.fetchone() or {}).get("id") or 0))
    cond_id: int | None = None
    # 🔴 12-03 B-11(M082):只有明说「盯」(buy_if.watch=true)才登记成条件 —— 没写 watch 的 buy_if 只记在放过账
    if bi is not None and ids and buy_if_watched(bi) and register_buy_if:
        try:
            cond_id = pass_buy_if_condition(
                conn,
                task_id=task_id,
                buy_if=bi,
                codes=all_codes,
                line_key=targets[0][0] if targets else lk,
                reason=why,
                pass_id=ids[0],
                event_ref=targets[0][1] if targets else ev,
            )
        except DeskActError as e:
            if commit:
                conn.rollback()
                err = DeskShapeError("pass 不收", [shape_item("buy_if", str(e), PASS_BUY_IF_FIX)])
                _log_desk_act_rejection(
                    conn,
                    task_id=task_id,
                    op="pass",
                    err=err,
                    args={"event_ref": ev, "line_key": lk, "codes": tc},
                )
                raise err from e
            raise
        conn.execute(
            "UPDATE desk_pass_ledger SET condition_id = %s WHERE id = ANY(%s)", (cond_id, ids)
        )
    if commit:
        conn.commit()
    out: dict[str, Any] = {
        "status": "recorded",
        "pass_id": ids[0] if ids else None,
        "pass_ids": ids,
        "line_key": targets[0][0] if targets else lk,
        "event_ref": targets[0][1] if targets else ev,
        "codes": all_codes,
        "kind": kind,
        "book": books[0] if books else None,
        "book_source": "given" if bk else ("inferred" if any(books) else "unmarked"),
    }
    if len(set(books)) > 1:
        out["books"] = books
    if cond_id is not None:
        out["condition_id"] = cond_id
        out["condition_note"] = (
            f"buy_if 已登记成条件 #{cond_id}(你写了 watch=true · 机器每分钟盯 · 成立即 WAKE condition_met 叫你)"
        )
    elif bi is not None and not buy_if_watched(bi):
        out["condition_note"] = (
            "buy_if 记在放过账(没写 watch=true ⇒ 不登记成条件、机器不盯;要盯就同一条里写 watch=true)"
        )
    if ids:
        out["price_at_pass"] = next(
            (px_now[c] for c in (targets[0][2] if targets else []) if c in px_now), None
        )
    if batch_ref is not None:
        out["batch_ref"] = batch_ref
    if blk is not None:
        out["blocked_by"] = blk
    if rot_ok:
        out["note"] = (
            "理由引了程序底线(持仓数 / 档位 / 停手线),而同刻换仓试算能过:"
            + " · ".join(f"{r['code']} 配 {r['from_code']} 卖单 {r['via']}" for r in rot_ok)
            + " ⇒ 本行记 unexplained(次夜段 C 必答)· 要买就带 rotation_of=<via> 发换仓买腿;不买写判断读数(#1111)"
        )
    return out


# ══ 🔴 12-03 B-11(第 5 层 5.2 · M082)· 批量放过走写口 ══════════════════════════════════════════════════════
#
# 同一拍 · 同一对象 · 同一理由的多条必答(11-30 上午一拍几十条同线买点)原来只能逐条 `op='pass'`(或绕过写口直接 import
# 写库函数 —— 守卫 `.claude/hooks/invest_db_import_guard.py` 现在拦这条路)。批量放过 = 一次写完、每条照单条的核(`record_pass`
# 同一个函数 · 同一事务里逐条存档点)、逐条落库(同一批写 `batch_ref`)、返回逐条结果;那一拍的读数由机器预填(成员表 / 线表那一拍 ·
# 执行官只写一句为什么 + `buy_if` 一句)。

#: 批量放过「同一拍」的跨度:一批里事件写完时刻最早与最晚相差不超过这么多分钟(战术事件 5 分钟一拍 · 判据五件见回执 B-11 ④)
PASS_BATCH_TICK_SPAN_MIN = 5
#: 机器预填的那一拍读数(读数字典的键 · 源在成员表 / 线表那一拍):票对象 · 线对象(闭集 · 不是阈值)
PASS_PREFILL_STOCK_KEYS: tuple[str, ...] = (
    "stock.pct_change",
    "stock.dist_vwap_pct",
    "stock.rel_to_line_pct",
)
PASS_PREFILL_LINE_KEYS: tuple[str, ...] = ("line.n_sealed", "line.member_pct_median")


def prefill_pass_readings(
    conn: Any, *, codes: list[str], line_key: str | None, at: datetime, d: date
) -> list[dict[str, Any]]:
    """事件那一拍(`at` = 事件写完那一刻 · 取不到取之前最近一拍)机器预填的读数 ⇒ `[{key, v, as_of}]`(读数字典的键 · 缺位的格不填).

    票对象(`codes[0]`)取 `PASS_PREFILL_STOCK_KEYS`(成员表)· 线 / 簇 / 板块对象取 `PASS_PREFILL_LINE_KEYS`(线表)·
    真值读口 = 所引读数核同一个 `cited_readings.truth_at`(写口核读数用的就是它 · 不另写一份)。读失败的格跳过(不当 0)。"""
    from src.db.cited_readings import TICK_TABLES, truth_at

    objs: list[tuple[str, str]] = []
    if codes:
        objs += [(k, str(codes[0])) for k in PASS_PREFILL_STOCK_KEYS]
    if line_key and PASS_LINE_KEY_RE.match(line_key):
        objs += [(k, line_key) for k in PASS_PREFILL_LINE_KEYS]
    out: list[dict[str, Any]] = []
    for key, obj in objs:
        src = reading_source_table(key)
        if src is None or src[0] not in TICK_TABLES:
            continue
        try:
            with conn.transaction():
                v, tick_at, miss = truth_at(
                    conn, table=src[0], column=src[1], obj=obj, trade_date=d, as_of=at
                )
        except Exception as e:  # noqa: BLE001 · 预填读失败只少这一格(执行官可自带 readings)
            logger.warning(f"desk_act · 批量放过预填 {key} 读不到 · {type(e).__name__}: {e!s:.80}")
            continue
        if miss or not tick_at:
            continue
        out.append({"key": key, "v": v, "as_of": tick_at})
    return out


def _batch_items(items: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """批量放过的条目形状(纯函数)⇒ (归一后的 `[{event_ref, codes, readings}]`, 问题) · 事件号字符串也认."""
    rows = items if isinstance(items, list) else None
    if not rows:
        return [], [
            "pass_batch 必带 items=[{event_ref, codes?, readings?}](event_ref = 事件行尾的 tactic# / pulse# / panic# / research# · 一条一个)"
        ]
    out: list[dict[str, Any]] = []
    probs: list[str] = []
    seen: set[str] = set()
    for i, it in enumerate(rows):
        x = {"event_ref": it} if isinstance(it, str) else it
        if not isinstance(x, dict):
            probs.append(f"items[{i}] 要写 {{event_ref, codes?, readings?}}")
            continue
        ev = str(x.get("event_ref") or "").strip()
        if not PASS_EVENT_RE.fullmatch(ev):
            probs.append(
                f"items[{i}].event_ref={ev!r} 不是叫醒事件号(pulse# / tactic# / panic# / research# + 数字 · 尾盘窗 'tail' 逐条走 op='pass')"
            )
            continue
        if ev in seen:
            probs.append(f"items[{i}].event_ref={ev} 在这一批里写了两遍(同一事件只记一次)")
            continue
        seen.add(ev)
        cs = x.get("codes")
        out.append(
            {
                "event_ref": ev,
                "codes": [str(c) for c in cs] if isinstance(cs, list) else None,
                "readings": x.get("readings"),
            }
        )
    return out, probs


# rule:desk.pass_must_record
def record_pass_batch(
    conn: Any,
    *,
    task_id: str,
    items: Any,
    reason: str | None,
    buy_if: Any = None,
    blocked_by: str | None = None,
    book: str | None = None,
    line_key: str | None = None,
) -> dict[str, Any]:
    """同一拍 · 同一对象 · 同一理由的多条放过一次写完(12-03 B-11)⇒ `{status, batch_ref, n_items, n_recorded, results[], …}`.

    批这一层核:条目形状 · 理由(≥ `PASS_REASON_MIN_CHARS` 字带数字或时点 · 同单条)· 事件都读得到且是今天的 · **同一拍**(写完时刻
    跨度 ≤ `PASS_BATCH_TICK_SPAN_MIN` 分钟)· **同一对象**(线 / 簇 / 板块键相同;单票事件 = 同一只票)—— 不过 ⇒ 整批拒(一次列全)。
    之后逐条:读数没带 ⇒ 机器预填那一拍(`prefill_pass_readings`);每条照 `record_pass` 的核(同一个函数 · 存档点隔开 ·
    一条不过不连累别的条)· 同一批写同一个 `batch_ref` · 末了一次提交。`buy_if` 写了 `watch=true`:票的读数 ⇒ 每条各登记一条
    (对象是各自那只票);线的读数 ⇒ 整批登记一条、挂到每一行。一条都没落 ⇒ 拒(逐条原因列全)。
    """
    import uuid

    from src.db.desk_rejections import shape_item

    def _reject(its: list[dict[str, str]]) -> DeskShapeError:
        """批这一层拒(12-03 B-13 · 一次列全 · 落 desk_gate_rejections)."""
        err = DeskShapeError("pass_batch 不收", its)
        _log_desk_act_rejection(
            conn,
            task_id=task_id,
            op="pass_batch",
            err=err,
            args={"line_key": line_key, "n_items": len(items) if isinstance(items, list) else None},
        )
        return err

    norm, probs = _batch_items(items)
    shp: list[dict[str, str]] = [
        shape_item(
            (m.group(0) if (m := re.search(r"items\[\d+\](?:\.event_ref)?", w)) else "items"),
            w,
            "items=[{event_ref: 'tactic#12345'}, …](一条一个事件 · 读数不写由机器预填)",
        )
        for w in probs
    ]
    why = str(reason or "").strip()
    if len(why) < PASS_REASON_MIN_CHARS or not re.search(r"\d", why):
        shp.append(
            shape_item(
                "reason",
                f"reason 一句 ≥{PASS_REASON_MIN_CHARS} 字且含数字或时点(整批同一个理由 · 如「10:12 同线 6 只全在回落 · 线内炸板 3 家」)",
                "reason='10:12 同线 6 只全在回落 · 线内炸板 3 家'",
            )
        )
    if buy_if is not None:
        try:
            _buy_if_shape(buy_if)
        except DeskActError as e:
            shp.append(shape_item("buy_if", str(e), PASS_BUY_IF_FIX))
    if shp:
        raise _reject(shp)
    d = now_cn().date()
    bk_lk = str(line_key or "").strip() or None
    evs: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    for it in norm:
        m = PASS_EVENT_RE.fullmatch(it["event_ref"])
        assert m is not None  # _batch_items 已核
        evs.append((it, wake_event_for_pass(conn, int(m.group(2)))))
    bad = [
        shape_item(
            f"items[{i}].event_ref",
            f"{it['event_ref']} 读不到这条事件"
            if w is None
            else f"{it['event_ref']} 是 {w.get('date')} 的事件,不是今天的",
            "批里每条都要是今天读得到的事件(事件行尾的事件号原样抄)",
        )
        for i, (it, w) in enumerate(evs)
        if w is None or w.get("date") != d
    ]
    if bad:
        raise _reject(bad)
    # 同一对象:每条先认事件自己的线键(事件行的线键 / 事件对象上的线键 / 票此刻的归属线);🔴 评审 events M1(12-04 主会话裁定):
    #   批级 `line_key` 只给读不出线键的事件补位 —— 事件自己有线键且与批级给的不同 ⇒ 整批拒并点出哪几条(修前批级压过每条 ⇒
    #   X / Y 两线混批不触发「跨对象」那一道、Y 线的事件被记成 X 线放过)
    obj_of: dict[str, str] = {}
    line_of: dict[str, str | None] = {}
    clash: list[str] = []
    for idx, (it, w) in enumerate(evs):
        assert w is not None
        codes = it["codes"] or [str(x) for x in (w.get("codes") or []) if x]
        own = str(w.get("line_key") or "").strip() or str(w.get("object_line_key") or "").strip()
        if not own and codes and str(w.get("task_id") or "") != "auction_panorama":
            from src.db.desk_floors import home_line_of

            own = home_line_of(conn, codes[0], now_cn())[0] or ""
        own_real = own if PASS_LINE_KEY_RE.match(own) else None
        if bk_lk and own_real and own_real != bk_lk:
            clash.append(f"items[{idx}] {it['event_ref']} 属 {own_real}")
        lk = own_real or (bk_lk or "")
        real = lk if PASS_LINE_KEY_RE.match(lk) else None
        line_of[it["event_ref"]] = real
        obj_of[it["event_ref"]] = real or (f"stock:{codes[0]}" if codes else it["event_ref"])
    if clash:
        raise _reject(
            [
                shape_item(
                    "line_key",
                    f"批级 line_key={bk_lk} 与事件自己的线不同:{' ‖ '.join(clash)} ⇒ 批级线键只给读不出线键的事件补位",
                    "去掉批级 line_key(按事件自己的线)或把这几条拆出去按它们自己的线另放一批",
                )
            ]
        )
    groups: dict[str, list[str]] = {}
    for ev, ob in obj_of.items():
        groups.setdefault(ob, []).append(ev)
    pushed = [
        t.astimezone(_CN_TZ) if t.tzinfo else t.replace(tzinfo=_CN_TZ)
        for _, w in evs
        if w is not None and isinstance((t := w.get("pushed_at")), datetime)
    ]
    span = (max(pushed) - min(pushed)).total_seconds() / 60.0 if pushed else 0.0
    shape: list[dict[str, str]] = []
    if len(groups) > 1:
        shape.append(
            shape_item(
                "items",
                f"这一批跨了 {len(groups)} 个对象("
                + " ‖ ".join(f"{ob} ← {' '.join(evs_)}" for ob, evs_ in groups.items())
                + ")⇒ 按对象分批(同一对象 · 同一拍 · 同一理由才一批)",
                "每个对象一批:items 只放同一条线 / 同一个簇 / 同一个板块(单票事件同一只票)的事件",
            )
        )
    if span > PASS_BATCH_TICK_SPAN_MIN:
        shape.append(
            shape_item(
                "items",
                f"这一批事件写完时刻跨 {span:.1f} 分钟(> {PASS_BATCH_TICK_SPAN_MIN} 分钟 · 不是同一拍:"
                f"{min(pushed):%H:%M:%S} ~ {max(pushed):%H:%M:%S})⇒ 按拍分批",
                f"每一拍一批:items 里事件写完时刻相差不超过 {PASS_BATCH_TICK_SPAN_MIN} 分钟",
            )
        )
    if shape:
        raise _reject(shape)
    bi = _buy_if_shape(buy_if) if buy_if is not None else None
    watched = buy_if_watched(bi)
    stock_metric = bool(bi) and str((bi or {}).get("metric") or "").strip().startswith("stock.")
    batch_ref = f"pb:{d:%Y%m%d}:{uuid.uuid4().hex[:10]}"
    results: list[dict[str, Any]] = []
    ids: list[int] = []
    n_prefilled = 0
    for it, w in evs:
        assert w is not None
        ev = it["event_ref"]
        codes = it["codes"] or [str(x) for x in (w.get("codes") or []) if x]
        rd = it["readings"]
        filled = False
        if not rd:
            at = w.get("pushed_at")
            rd = prefill_pass_readings(
                conn,
                codes=codes,
                line_key=line_of[ev],
                at=at if isinstance(at, datetime) else now_cn(),
                d=d,
            )
            filled = bool(rd)
            if not rd:
                results.append(
                    {
                        "event_ref": ev,
                        "ok": False,
                        "error": "机器没取到那一拍的读数(成员表 / 线表那一拍没有这只 / 这条线)⇒ 这一条带 readings=[{key, v, as_of}]",
                    }
                )
                continue
        try:
            with conn.transaction():
                r = record_pass(
                    conn,
                    task_id=task_id,
                    line_key=line_of[ev],
                    event_ref=ev,
                    codes=it["codes"],
                    reason=why,
                    readings=rd,
                    buy_if=bi,
                    blocked_by=blocked_by,
                    book=book,
                    batch_ref=batch_ref,
                    commit=False,
                    # 线的读数整批只登记一条(下面挂到每一行)⇒ 逐条不登记
                    register_buy_if=stock_metric,
                )
        except (
            ValueError
        ) as e:  # DeskActError · DeskConditionError(都是 ValueError 子类)· 只这一条不落
            results.append({"event_ref": ev, "ok": False, "error": str(e)[:400]})
            continue
        n_prefilled += 1 if filled else 0
        ids += [int(x) for x in r.get("pass_ids") or []]
        results.append(
            {
                "event_ref": ev,
                "ok": True,
                "pass_id": r.get("pass_id"),
                "kind": r.get("kind"),
                "prefilled": filled,
                "readings": rd if filled else None,
                "price_at_pass": r.get("price_at_pass"),
                "condition_id": r.get("condition_id"),
            }
        )
    if not ids:
        conn.rollback()
        raise _reject(
            [
                shape_item(
                    f"items[{i}]",
                    f"pass_batch 一条都没落:{x['event_ref']} {x.get('error')}",
                    "照这一条的原因改(读数缺 ⇒ 这一条带 readings)",
                )
                for i, x in enumerate(results)
            ]
        )
    cond_id: int | None = None
    if bi is not None and watched and not stock_metric:
        first = next(x for x in results if x.get("ok"))
        try:
            with conn.transaction():
                cond_id = pass_buy_if_condition(
                    conn,
                    task_id=task_id,
                    buy_if=bi,
                    codes=[],
                    line_key=line_of[first["event_ref"]],
                    reason=why,
                    pass_id=int(first["pass_id"]),
                    event_ref=f"{first['event_ref']} 等 {len(ids)} 条(批 {batch_ref})",
                )
                conn.execute(
                    "UPDATE desk_pass_ledger SET condition_id = %s WHERE id = ANY(%s)",
                    (cond_id, ids),
                )
        except DeskActError as e:
            conn.rollback()
            raise _reject([shape_item("buy_if", str(e), PASS_BUY_IF_FIX)]) from e
    conn.commit()
    n_ok = sum(1 for x in results if x.get("ok"))
    out: dict[str, Any] = {
        "status": "recorded" if n_ok == len(results) else "partial",
        "batch_ref": batch_ref,
        "n_items": len(results),
        "n_recorded": n_ok,
        "n_prefilled": n_prefilled,
        "object": next(iter(groups)),
        "results": results,
    }
    if cond_id is not None:
        out["condition_id"] = cond_id
    return out



#: 撤回在 `decisions.void_reason` 的前缀(读方用 `starts_with(void_reason, 'desk_withdraw')` 把撤回与改挂取代分开)
WITHDRAW_VOID_PREFIX = "desk_withdraw"
#: 撤回在 `decisions.update_log` 的审计条目名(`{audit, at, by, reason}`)
WITHDRAW_AUDIT = "desk_withdraw"
#: 撤回卡键 `desk_directive:<决策号>:withdraw`(做T 腿 `desk_directive_t:…`)—— 族同指令卡:手机 / 面板档、即时推、事件流静音
WITHDRAW_KEY_SUFFIX = "withdraw"


def withdraw_card(
    *,
    decision_id: str,
    code: str,
    name: str | None,
    action: str,
    quantity_shares: Any,
    price: Any,
    issued_at: datetime | None,
    issued_by: str | None,
    withdrawn_at: datetime,
    by: str,
    reason: str,
    released_cash: float | None,
    user_response: str | None,
) -> Any:
    """「↩ 撤回」卡(纯函数 · 卡面是用户看的那一份:撤哪张 · 为什么 · 他要做什么 · 在途占用怎么变)."""
    from src.feishu.cards import CardPayload

    side = "买入" if action in _BUY_ACTIONS else "卖出"
    try:
        qty = f" {int(float(quantity_shares)):,} 股" if quantity_shares else ""
    except (TypeError, ValueError):
        qty = ""
    px = f" ≤{price}" if (price and side == "买入") else (f" ≥{price}" if price else "")
    when = f"{issued_at.astimezone(withdrawn_at.tzinfo):%H:%M} 发" if issued_at else "今天发"
    lines = [
        f"撤回指令 {decision_id[:8]}({when} · {issued_by or '—'})· 撤回于 {withdrawn_at:%H:%M}({by})",
        f"理由:{clip_reading(reason, 300)}",
    ]
    if user_response == "followed":
        lines.append(
            "直接成交期之前你回过「照做」⇒ 你若照它在券商挂过真实委托,请自己到券商撤(现在是记账期 · 真实下单在用户)"
        )
    lines.append(
        "账本里这张标「已撤回」,机器不再按它记成交;撤回之前已记的成交照留(撤回不改已成交的事实)"
    )
    if side == "买入":
        lines.append(
            f"在途占用剔除:约 ¥{released_cash:,.0f} 不再算在途 —— 之后买单的快核现金缺口 / 档位 / 持仓数按撤回后算"
            if released_cash
            else "在途占用剔除:之后买单的快核不再算这张"
        )
    else:
        lines.append("卖单撤回 ⇒ 这只仓照持仓剧本继续(止损 / 保护腿不受影响)")
    lines.append(
        f"指令决策 {decision_id[:8]} · 指令账标「已撤回」(段 C 当晚照复盘:发得对不对 · 撤得对不对)"
    )
    return CardPayload(
        template="H",
        urgency="urgent",
        title=f"↩ 撤回执行官指令 · {side} {name or ''}({code}){qty}{px}"[:200],
        info_lines=lines,
        guidance=[
            "现在是记账期 · 真实下单在用户(哲学 1 · era.bookkeeping_stage)· 执行官只是把它发出的这张指令收回",
            "执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332) · 不用回报;要提意见在作战台说",
        ],
        project_action_block=f"↩ 执行官撤回指令(#1017 · 指令决策 {decision_id[:8]})",
        priority="urgent",
    )


# rule:desk.bench_swap_is_suspension
def withdraw_directive(
    conn: Any,
    *,
    task_id: str,
    decision_id: str | None,
    reason: str | None,
    now: datetime | None = None,
    send: Any = None,
    user_words: str | None = None,
) -> dict[str, Any]:
    """执行官撤回自己今天发的一张指令(🔴 #1017 · DEC-332 §5.4 `user_words` =用户坚持撤回):决策标作废(`void_reason='desk_withdraw…'` + `update_log` 审计)⇒ 不再算在途 · 推「↩ 撤回」卡.

    只认今天指令账里的执行官指令(`desk_directives` · 上午场发的下午场也能撤 · 都是执行官)。拒:不在指令账(用户自己的单 /
    庭的预案)· 不是今天的 · 已作废(被改挂取代 / 已撤回)·用户已否决(本来就不在途)· 已有成交回报(撤不了已成交的)·
    换仓配对卖单而它资助的买单还在(先撤买单)。理由 ≥ `PASS_REASON_MIN_CHARS` 字且含数字或时点(与放过同一把尺)。
    同票同向改价 / 改挂仍走 `supersedes`(新指令同事务取代旧的);撤回 = 这张不要了、不发新的。
    """
    if task_id not in INTRADAY_TASKS:
        raise DeskActError(f"withdraw_directive 只属盘中执行官场次 {sorted(INTRADAY_TASKS)}")
    why = str(reason or "").strip()
    if len(why) < PASS_REASON_MIN_CHARS or not _HAS_DIGIT_RE.search(why):
        raise DeskActError(
            f"撤回理由须 ≥{PASS_REASON_MIN_CHARS} 字且含数字或时点(如「10:23 线再出 ebb · 特大单净卖 −2.92 亿 · 撤回 ≤640 买单」)"
        )
    p = str(decision_id or "").strip().lower()
    if not _SUPERSEDE_REF_RE.match(p):
        raise DeskActError(
            f"withdraw_directive decision_id={decision_id!r} 不是指令号(要完整 decision_id 或 ≥8 位十六进制前缀)"
        )
    insist = str(user_words or "").strip()
    if user_words is not None and len(insist) < USER_WORDS_MIN_CHARS:
        raise DeskActError(
            f"user_words(用户坚持撤回的原话)须 ≥{USER_WORDS_MIN_CHARS} 字 · reason 写你的不同意见(带读数)· DEC-332 §5.4"
        )
    n = now or now_cn()
    d = n.date()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT dd.decision_id::text AS did, dd.trade_date, dd.task_id, dd.code, dd.action, dd.created_at, "
            "dd.user_response, dd.quick_check, dd.basis_kind, dd.price_trace, d.voided_at, d.void_reason, d.actually_executed, "
            "COALESCE(d.t_isolated, false) AS t_isolated, d.source_chain->>'price' AS src_price, "
            "EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
            "        WHERE e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL) AS filled_on_row "
            "FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
            "WHERE dd.decision_id::text LIKE %s ORDER BY dd.created_at DESC LIMIT 2 FOR UPDATE OF d",
            (f"{p}%",),
        )
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        other = _one(
            conn,
            "SELECT task_id FROM decisions WHERE decision_id::text LIKE %s LIMIT 1",
            (f"{p}%",),
        )
        if other:
            raise DeskActError(
                f"{p[:8]} 不是执行官指令(task_id={other.get('task_id')} · 不在指令账)⇒ 撤不了:"
                "用户自己的单他自己撤;庭的预案走 review_trade_plan(veto)"
            )
        raise DeskActError(f"{p[:8]} 查无此决策(用 query_battle_plan().directives 的 decision_id)")
    if len(rows) > 1:
        raise DeskActError(f"{p[:8]} 前缀命中 {len(rows)} 张指令(要唯一 ⇒ 写长一点)")
    r = rows[0]
    did8 = r["did"][:8]
    if r["trade_date"] != d:
        raise DeskActError(
            f"{did8} 是 {r['trade_date']} 的指令 ⇒ 只能撤今天发的(隔日的指令本来就不在途)"
        )
    if r.get("voided_at") is not None:
        vr = str(r.get("void_reason") or "")
        if vr.startswith(WITHDRAW_VOID_PREFIX):
            raise DeskActError(f"{did8} 已撤回过({vr[:80]})· 别重复撤")
        raise DeskActError(f"{did8} 已作废({vr[:80] or '被改挂取代'})⇒ 本来就不在途,不用撤")
    if str(r.get("user_response") or "") == "vetoed":
        raise DeskActError(f"{did8}用户已否决 ⇒ 本来就不在途,不用撤(指令账照记他的否决)")
    side = "buy" if str(r["action"]) in _BUY_ACTIONS else "sell"
    if side == "sell" and str(r.get("basis_kind") or "") == "hard_clause":
        # 🔴 #1017 评审 L4:硬条款卖单(止损 / 证伪 / 派发 / 红旗 / 庭写死的卖出档)撤回 = 盘中放松保护 ⇒ 拒(DEC-289 P9 止损盘中只收紧)
        raise DeskActError(
            f"{did8} 是硬条款卖单 ⇒ 不能撤回(程序底线盘中只收紧 · DEC-289 P9);价位不对走改挂 `supersedes`,"
            "条款本身不再成立请写进放过账并由当晚持仓法庭重判"
        )
    if r.get("actually_executed") or r.get("filled_on_row"):
        raise DeskActError(f"{did8} 已按成交回报记过账 ⇒ 撤不了已成交的(要反向操作就新发一张指令)")
    nf = same_side_fills_after(conn, code=str(r["code"]), side=side, since=r["created_at"])
    if nf:
        raise DeskActError(
            f"{did8} 之后已有 {nf} 笔同向成交回报 ⇒ 可能已(部分)成交 · 写口已不算它在途;"
            "剩下没成交的部分账本里当日 15:00 失效;用户若照它在券商挂过真实委托由他自己撤(现在是记账期 · 真实下单在用户· 要反向操作就新发一张指令)"
        )
    if side == "sell":
        rot = _one(
            conn,
            "SELECT dd.decision_id::text AS did, dd.code FROM desk_directives dd "
            "JOIN decisions x ON x.decision_id = dd.decision_id AND x.voided_at IS NULL "
            "WHERE dd.trade_date = %s AND dd.rotation_of = %s::uuid AND COALESCE(dd.user_response, '') <> 'vetoed' "
            "LIMIT 1",
            (d, r["did"]),
        )
        if rot:
            raise DeskActError(
                f"{did8} 是换仓买单 {rot['did'][:8]}({rot['code']})的资金来源(DEC-303 M1 · 那张买单的停手线 / 档位豁免靠这笔钱)"
                " ⇒ 先撤那张买单再撤它;用户不想卖 ⇒ 记他的回应 directive_response(vetoed)"
            )
    entry = {
        "audit": WITHDRAW_AUDIT,
        "at": n.isoformat(timespec="seconds"),
        "by": task_id,
        "reason": why[:500],
    }
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE decisions SET voided_at = %s, void_reason = %s, "
            "update_log = COALESCE(update_log, '[]'::jsonb) || %s "
            "WHERE decision_id = %s::uuid AND voided_at IS NULL",
            (
                n,
                f"{WITHDRAW_VOID_PREFIX}({task_id} {n:%H:%M} 执行官撤回 · 未成交):{why[:200]}",
                Jsonb([entry]),
                r["did"],
            ),
        )
        if cur.rowcount != 1:
            raise DeskActError(
                f"{did8} 已被别的动作作废(并发)· 重读 query_battle_plan().directives"
            )
    # DEC-332 §5.1 · 指令账成交状态 = withdrawn(挂单扫不再核它)
    from src.db.desk_fill import mark_withdrawn

    mark_withdrawn(conn, str(r["did"]), why=f"执行官撤回:{why}", by=task_id)
    if insist:
        conn.execute(
            "UPDATE desk_directives SET user_response = 'vetoed', responded_at = %s, response_note = %s "
            "WHERE decision_id = %s::uuid",
            (n, f"用户坚持撤回:{insist[:300]}", r["did"]),
        )
        conn.execute(
            "UPDATE decisions SET update_log = COALESCE(update_log, '[]'::jsonb) || %s WHERE decision_id = %s::uuid",
            (
                Jsonb(
                    [
                        {
                            "audit": "user_insist",
                            "what": "withdraw",
                            "user_words": insist[:300],
                            "desk_view": why[:300],
                            "at": n.isoformat(timespec="seconds"),
                            "by": task_id,
                        }
                    ]
                ),
                r["did"],
            ),
        )
    conn.commit()
    # 🪦 DEC-338 已退役:撤回梯队换车买单 ⇒ 被替清单票复位(DEC-320 B)随梯队与清单退场
    restored: dict[str, Any] | None = None
    facts = (r.get("quick_check") or {}).get("facts") or {}
    released = _fnum(facts.get("amount")) if side == "buy" else None
    nm = _one(conn, "SELECT name FROM stocks WHERE code = %s", (str(r["code"]),)) or {}
    payload = withdraw_card(
        decision_id=r["did"],
        code=str(r["code"]),
        name=nm.get("name"),
        action=str(r["action"]),
        quantity_shares=facts.get("shares"),
        price=facts.get("ref_price") or r.get("src_price"),
        issued_at=r.get("created_at"),
        issued_by=r.get("task_id"),
        withdrawn_at=n,
        by=task_id,
        reason=why,
        released_cash=released,
        user_response=r.get("user_response"),
    )
    if insist:
        payload.info_lines.insert(0, user_insist_line(insist, why, what="撤回"))
    prefix = DIRECTIVE_T_KEY_PREFIX if r.get("t_isolated") else DIRECTIVE_KEY_PREFIX
    key = f"{prefix}:{r['did']}:{WITHDRAW_KEY_SUFFIX}"
    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    try:
        card = str(send(payload, key))
    except Exception as e:  # noqa: BLE001 · 撤回已提交;推卡失败如实回报(执行官当场在对话里跟用户说)
        logger.error(f"desk_act · 撤回卡推送失败 {did8} · {type(e).__name__}: {e!s:.120}")
        card = f"failed:{type(e).__name__}"
    return {
        "status": "withdrawn",
        "decision_id": r["did"],
        "code": str(r["code"]),
        "action": str(r["action"]),
        "withdrawn_at": n.isoformat(timespec="seconds"),
        "released_cash": released,
        "card": card,
        "card_key": key,
        "swap_restored": restored,
        "note": (
            "决策已作废 ⇒ 快核在途占用 / 档位 / 持仓数 · 停手线卡在途点名都不再算它;"
            "成交回报照常可报(回报后重新算已执行)"
        ),
    }


# ══ DEC-338 · 三个轻操作之一:点名要盯的票(W0-SPEC §1.4 · 盯盘面 ∪ 执行官点名)═══════════════════════════════
#: 一次最多点几只(盯盘面按拍算成员表 · 点名是补充,不是第二份候选池)
WATCH_NAME_MAX = 12


def watch_name(conn: Any, *, task_id: str, codes: list[str], note: str | None) -> dict[str, Any]:
    """执行官点名要盯的票 ⇒ `desk_watch_names` 当日一行一只(同日已点过 ⇒ 不重复登 · 只改说明)· 进盯盘面(`surface_reason=named`)."""
    if task_id not in INTRADAY_TASKS:
        raise DeskActError(f"watch_name 只属盘中执行官场次 {sorted(INTRADAY_TASKS)}")
    cs = sorted({str(c).strip() for c in codes or [] if re.fullmatch(r"\d{6}", str(c).strip())})
    if not cs:
        raise DeskActError("watch_name 必带 codes=[6 位票码…](点名要盯的票)")
    if len(cs) > WATCH_NAME_MAX:
        raise DeskActError(f"watch_name 一次最多 {WATCH_NAME_MAX} 只(收到 {len(cs)})")
    d = now_cn().date()
    added: list[str] = []
    with conn.cursor(row_factory=dict_row) as cur:
        for c in cs:
            cur.execute(
                "INSERT INTO desk_watch_names (trade_date, code, by_task, note) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (trade_date, code) DO UPDATE SET note = COALESCE(EXCLUDED.note, desk_watch_names.note) "
                "RETURNING (xmax = 0) AS inserted",
                (d, c, task_id, (str(note).strip()[:200] or None) if note else None),
            )
            r = cur.fetchone() or {}
            if r.get("inserted"):
                added.append(c)
    conn.commit()
    return {"status": "recorded", "trade_date": str(d), "codes": cs, "added": added}



#: `desk_act` 全部 op(MCP 拒收话里列这一份)
DESK_ACT_OPS: tuple[str, ...] = (
    "arrival_verdict",
    "set_gear",
    "directive_response",
    "pass",
    "pass_batch",  # 12-03 B-11 · 同一拍 · 同一对象 · 同一理由的多条放过一次写完
    "withdraw_directive",
    "watch_name",
    "initiative_answer",
    "register_condition",
    "cancel_condition",
    "revise_playbook",
    "catalyst_dispose",
    "catalyst_polarity",
    "fact_polarity",
    "user_hint",
    "fact_dispute",
)


# rule:desk.initiative_points
def initiative_answer(conn: Any, *, task_id: str, point: str | None, picks: Any) -> dict[str, Any]:
    """主动出手时点的答法 ⇒ `desk_initiative.answer`(三本账各一条 · act=wait 带票自动登记条件)."""
    from src.db.desk_initiative import answer

    return answer(conn, task_id=task_id, point=str(point or ""), picks=picks)


# rule:desk.registered_conditions
def register_condition(
    conn: Any,
    *,
    task_id: str,
    target: Any,
    cond: Any,
    valid_until: str | None,
    on_met: str | None,
    words: str | None,
) -> dict[str, Any]:
    """执行官登记一条条件给机器盯 ⇒ `desk_conditions.register` · 提交 · 拒收(一次列全)落 `desk_gate_rejections`(12-03 B-13)."""
    from src.db.desk_conditions import DeskConditionError, register

    try:
        out = register(
            conn,
            task_id=task_id,
            target=target,
            cond=cond,
            valid_until=valid_until,
            on_met=on_met,
            words=words,
        )
    except DeskConditionError as e:
        _log_desk_act_rejection(
            conn, task_id=task_id, op="register_condition", err=e, args={"target": target}
        )
        raise
    conn.commit()
    return out


def cancel_condition(
    conn: Any, *, task_id: str, condition_id: int | None, why: str | None
) -> dict[str, Any]:
    """撤一条还在盯的条件 ⇒ `desk_conditions.cancel` · 拒收落 `desk_gate_rejections`(12-03 B-13)."""
    from src.db.desk_conditions import DeskConditionError, cancel

    try:
        if condition_id is None:
            raise DeskConditionError("cancel_condition 必带 condition_id(登记回执里的那个号)与 why")
        return cancel(conn, task_id=task_id, condition_id=int(condition_id), why=why)
    except DeskConditionError as e:
        _log_desk_act_rejection(
            conn, task_id=task_id, op="cancel_condition", err=e, args={"condition_id": condition_id}
        )
        raise


# rule:playbook.table
def revise_playbook(
    conn: Any,
    *,
    task_id: str,
    changes: Any,
    still_holds: bool | None,
    reading: Any,
    base: str | None,
    why: str | None,
) -> dict[str, Any]:
    """修打法表 / 复核不改 / 自写简版 ⇒ `playbook.revise`(新一版 · 留底)."""
    from src.db.playbook import revise

    return revise(
        conn,
        task_id=task_id,
        changes=changes,
        still_holds=still_holds,
        reading=reading,
        base=base,
        why=why,
    )


# rule:sentinel.catalyst_disposal
def catalyst_dispose(conn: Any, *, task_id: str, items: Any) -> dict[str, Any]:
    """哨兵把每条隔夜事实落到对象 ⇒ `catalyst_disposals.dispose`(核条数 · pool 并池)."""
    from src.db.catalyst_disposals import dispose

    return dispose(conn, task_id=task_id, items=items)


def catalyst_polarity(
    conn: Any,
    *,
    task_id: str,
    disposal_id: int | None,
    polarity: str | None,
    why: str | None,
) -> dict[str, Any]:
    """盘中读正文后改一条落对象的正负面 ⇒ `catalyst_disposals.rejudge_polarity`(留痕)."""
    from src.db.catalyst_disposals import CatalystError, rejudge_polarity

    if disposal_id is None or not polarity:
        raise CatalystError(
            "catalyst_polarity 必带 disposal_id 与 polarity(positive / negative / neutral)与 why"
            "(今天没有落对象的硬事实 ⇒ desk_act(op='fact_polarity', items=[{fact_ref: 'hf:<id>', polarity, why}]))"
        )
    return rejudge_polarity(
        conn, task_id=task_id, disposal_id=int(disposal_id), polarity=str(polarity), why=why
    )


# rule:judge.fact_polarity
def fact_polarity(conn: Any, *, task_id: str, items: Any) -> dict[str, Any]:
    """庭夜里核硬事实时裁正负面 · 执行官改裁今天没有落对象的硬事实 ⇒ `catalyst_disposals.rule_fact_polarity`(一次一行 · 留痕)."""
    from src.db.catalyst_disposals import rule_fact_polarity

    return rule_fact_polarity(conn, task_id=task_id, items=items)


# rule:hint.user_as_input
def user_hint(
    conn: Any, *, task_id: str, target: Any, words: str | None, at: str | None
) -> dict[str, Any]:
    """用户的盘中提示记一笔 ⇒ `user_hints.record`."""
    from src.db.user_hints import record

    return record(conn, task_id=task_id, target=target, words=words, at=at)


def fact_dispute(conn: Any, *, task_id: str, target: Any, dispute: Any) -> dict[str, Any]:
    """「这个数取错了」登记一条(不改数)⇒ `fact_disputes.record`."""
    from src.db.fact_disputes import record

    return record(conn, task_id=task_id, target=target, dispute=dispute)
