"""到价路由 —— 全部到价腿先交 AI 执行官(DEC-283 D5-2 · R9 · 2026-10-11用户拍板 · DEC-332 §5.2 起含保护卖出腿)· 0-LLM.

## 为什么是一个函数(交接件 S2 · 报告 06 #12「一件事多条执行路径,只改了出事那条」)

到价有三条路径 + 到过未触发卡:`trigger_scan_job._dispatch_fired`(每分钟 / 5 分钟)· `auction_trigger`(09:26 · 竞价价也算到价
DEC-225)· `close_trigger`(14:48)· 到过未触发卡。**全部过 `route_card`**(测试钉住三条路径用的是同一个函数)。

## 路由表(R9)

| 腿 | 路由 |
|---|---|
| 夜里武装的买入腿(🪦 DEC-338 已退役 · 残留腿)| 到价**不交执行官**:推一张「不是指令」信息卡(`buy_arrival_info` · 不写待判行 · 不记成交);盘中买入只由执行官下 `desk_entry` 指令 |
| 向上兑现腿(到目标卖一半 · `exit_structure.role='realize'`)| **先交 AI**:写一行 `desk_arrival_pending` + `alert_history` 一行(`deferred_ai` · 红线 9:到价一律进台账)⇒ 作战台事件流唤醒执行官 ⇒ `desk_act(arrival_verdict)` 给「卖 / 看(watch)/ 暂不兑现」(「等」已退役 · A.9 ①),只推**一张**带机械到价事实的指令卡 |
| 向下保护腿(止损 / R1 浮盈保护 / 隔夜止损 / kill / 写死卖出档 / 14:48 尾盘腿)| 🔴 **DEC-332 §5.2 起同样先交 AI**:执行官 90 秒裁「卖 / 看 N 分钟 / 暂不卖(带读数)」· 🔴 **2026-11-12用户拍板:卖出侧(保护腿 + 兑现腿)没裁 ⇒ 机器照腿代卖**(`desk_fill.auto_sell_unruled` · 股数 = 腿上的股数 · 不超今日可卖 · 对手价 · 同一判据同一记账 · 跌停封死挂着 · 幂等),P0 卡标题说结果;裁过「暂不卖」照旧尊重 · 时间腿到期不再推卡(DEC-314 A-7 · 只进庭必办) |
| `user_adhoc` 单 | 🔴 DEC-332 §5.2 起不再特殊:同样先交执行官(原「人的单直推」路径已删) |
| 路由开关 `config/desk_guards.yaml routes.ai_first=false` | 全部直推(应急 · 不是回滚) |

## 两段窗兜底(DEC-287 D-5 · 2026-10-13用户拍板 · 取代 DEC-283 §1.3 的 90 秒单段)

第一段 `AI_TIMEOUT_S`(90 秒):执行官只须答「卖 / **看 N 分钟(N ≤ WATCH_MAX_MIN=5;引的条款带 HH:MM 未到点时可看到该时点 ≤
WATCH_MAX_MIN_TIMED_CLAUSE=60 · A.11-5)** / 暂不卖」(DEC-338 起只剩卖出腿)。
第二段「看」:`desk_act(arrival_verdict, verdict='watch', watch_minutes=N)` ⇒ 待判行 **不结**(status awaiting_ai → watching · A.9 ③)、
`deadline_at` 与 `watch_until` 延到 N 分钟后、**腿不消耗**(`leg_consumed=false` · 这次到价还会产一张卡);到期仍无裁定 ⇒
`push_timeouts` 按卖出腿的到期路径处理(没裁 ⇒ 机器照腿代卖 · P0 卡)。每次到价只许看一次。多张同时到价**各自计时**,同一轮到期的
卖出先、再按 arrival_id(DEC-338 · 原按作战清单名次排已退役)。🔴 **「等」(`wait`)已退役**(用户2026-10-14 拍板 · A.9 ①):写口拒收并指路 `watch`;
历史行的 `verdict='wait'` 不动(标签保留只为读旧行)。**看窗状态 = `status='watching'`**(A.9 ③):裁 watch ⇒ awaiting_ai → watching;
到期未裁 ⇒ 直推原卡一次 ⇒ timeout_pushed(与 90 秒兜底同态 · 执行官仍可补判);abandon / 买 / 卖 ⇒ ai_resolved。
🔴 台账腿在开火那一刻已 `fired`(唯一开火函数 `trigger_ledger.mark_fired`)—— 「看」不把它翻回 armed(翻回去下一分钟
扫描会再开火一次 ⇒ 重复到价);「腿不消耗」的载体是**待判行不结 + 到期必推一次**,不是台账状态回翻。

`push_timeouts` 由 0-LLM job 每 15 秒扫:`deadline_at` 已过仍 awaiting_ai ⇒ 直推原执行卡。AI 之后再给裁定照样推它那张指令卡
(两张都有 · 后一张写明「超时后补判」)。判活检测不了「活着但在忙」,所以兜底只看「这一次到价有没有裁定」,不看会话在不在。

## 🪦 到价偏离剧本买点 · 确认型买法 · 破止损提示卡(已退役 · DEC-338)

随夜里买入腿已退役:买入腿到价不再交执行官、不再推买入执行卡,这三种「不是指令」提示卡一并删;原语 `entry_deviation` / `stop_breach`
已在 DEC-338 最后一轮清扫随读方删(常量种子 `RETIRED` · 规则登记表 `why` 行有记)。

⚠️ DEC-283 钦定(2026-10-11)· DEC-287 D-5 改两段窗(2026-10-13)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md §2.2 R9 ·
docs/decisions/DEC-287-system-review-rulings-list-legs-court-scope-desk-discretion-gates-compute-routing-2026-10-13.md §1 D-5
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn

logger = get_logger("fetch")

#: 🔴 R9 · 先交 AI 的第一段窗(秒)· 按每次到价计时(DEC-287 D-5:这 90 秒里只须答 买 / 看 N 分钟 / 放弃)
AI_TIMEOUT_S = 90
#: 🔴 DEC-287 D-5 · 「看 N 分钟」的上限(分钟)· 登记 `constant_registry` arrival_router.WATCH_MAX_MIN
WATCH_MAX_MIN = 5
#: 🔴 A.11-5 M-2(W0 定 · 评审):放弃条款以「HH:MM」开头而还没到点(DEC-286 ④ 写口拒提前放弃)⇒ 执行官可「看到该时点」,
#:   看窗上限改为此值(分钟)· 腿不消耗 · 登记 `constant_registry` arrival_router.WATCH_MAX_MIN_TIMED_CLAUSE
WATCH_MAX_MIN_TIMED_CLAUSE = 60
#: 告警族前缀(desk_events 唤醒 / 静音名单按它)
DEFER_KEY_PREFIX = "desk_arrival"  # 到价待执行官裁定(唤醒)
VERDICT_KEY_PREFIX = "desk_verdict"  # 执行官裁定卡(会话自产 · 静音防自唤醒)
#: 超时兜底直推之后的补判:裁定卡标题带它 ⇒ 路由回手机(`tiers.TITLE_OVERRIDES` 认这个子串)
LATE_TITLE_MARK = "(超时后补判)"
DEFER_TITLE_PREFIX = "⏳ 到价待执行官裁定 · "
TIMEOUT_TITLE_PREFIX = f"⏱ AI 未在 {AI_TIMEOUT_S} 秒内回应 · "
#: 🔴 DEC-332 §5.2(2026-11-11用户拍板 ②):执行官窗内没裁 ⇒ **不成交**(机器不替执行官买卖)· 卖出腿推手机 P0 卡叫人
UNRULED_SELL_TITLE_PREFIX = "⚠️ 卖出腿到价 · 执行官未裁 · 未成交 · "
UNRULED_SELL_KEY_PREFIX = "desk_unruled_sell"
#: 买入腿没裁 ⇒ 接在超时 / 看窗到期前缀之后(「⏱ AI 未在 90 秒内回应 · 到价提示 · 执行官未裁 · 未成交(不是指令)· …」)
#:   直接成交期起原卡主标题里的「⚡ 执行卡 · 买入」一并去掉(评审 11-11 低 1 · `not_directive_base`)
UNRULED_BUY_MARK = "到价提示 · 执行官未裁 · 未成交(不是指令)· "
#: 原执行卡主标题里的「⚡ 执行卡( · 竞价 / 尾盘 HH:MM)( · 标签)· 买入 / 卖出( N% / 剩余)」(没经执行官裁的到价卡要去掉 · 像可执行单)
_EXEC_TITLE_RE = re.compile(
    r"⚡ 执行卡(?: · (?:竞价|尾盘) [\d:]+)? · (?:[^·]{1,16} · )?(?:买入|卖出(?: \d+%| ?剩余)?) ?"
)
WATCH_TIMEOUT_TITLE_PREFIX = "⏱ 看窗到期未裁 · "
VERDICT_LABELS = {
    "buy": "🎯 执行官:买",
    "sell": "🎯 执行官:卖",
    "wait": "🎯 执行官:等",  # 🔴 A.9 ① 已退役(写口拒收 · RETIRED_VERDICTS)· 标签原样只为印历史行
    "abandon": "🎯 执行官:放弃",
    "hold": "🎯 执行官:暂不卖 / 暂不兑现",
    "watch": "👀 执行官:看几分钟",
}
#: 🔴 A.9 ①(用户2026-10-14 拍板):写口不再收的裁定值(标签只留给历史行)
RETIRED_VERDICTS: frozenset[str] = frozenset({"wait"})
#: `record_decision(arrival_id=…)` 买 / 卖 还能结掉的状态(超时直推后补判也算)
ARRIVAL_RULABLE_STATUSES: tuple[str, ...] = ("awaiting_ai", "watching", "timeout_pushed")
#: 到价行结掉时的 SQL 片段(awaiting_ai / watching ⇒ ai_resolved · 其余不动)
RESOLVE_STATUS_SQL = (
    "status = CASE WHEN status IN ('awaiting_ai','watching') THEN 'ai_resolved' ELSE status END"
)
#: 🔴 `#1080` ③(2026-11-02):先「看」后「买」时第二次裁定盖掉 verdict / verdict_at ⇒ 首裁是什么、几点裁的丢了。
#:   改写前把首裁抄进 `facts.first_verdict`(只抄一次 · SET 右侧读的是旧行)· 与 RESOLVE_STATUS_SQL 同处拼进 UPDATE
KEEP_FIRST_VERDICT_SQL = (
    "facts = CASE WHEN verdict IS NOT NULL AND NOT (COALESCE(facts, '{}'::jsonb) ? 'first_verdict') "
    "THEN COALESCE(facts, '{}'::jsonb) || jsonb_build_object('first_verdict', jsonb_build_object("
    "'verdict', verdict, 'at', verdict_at, 'by', verdict_by, 'reason', left(COALESCE(verdict_reason, ''), 200))) "
    "ELSE facts END"
)
_REALIZE_ROLES = frozenset({"realize"})

# ══ R3②(2026-11-16 · #1216):看窗到期 / 90 秒超时之后执行官的回答落回到价行 ══════════════════════════════════════
#: 11-13 到价 #62:09:31 裁「看到 10:00」· 10:00:41 看窗到期转 timeout_pushed · 10:00 补判「不买 · 不记放弃」· 14:28 尾盘必答「不买」——
#:   后两次回答没有落回到价行 ⇒ 15:10 收盘一页印「⏱ 执行官未裁」、18:20 日报印「90 秒内未裁」、自评把它算进超时组。
#:   不迁移:回答记在到价行 `facts.late_answers`([{kind, at, by, ref, text}] · 追加)· 状态照旧 `timeout_pushed`(到期推过卡是事实)。
LATE_ANSWERS_KEY = "late_answers"
#: 回答类 → 中文(补判放过 · 尾盘必答 · 晚裁放弃 · 晚裁买 / 卖)
LATE_ANSWER_CN: dict[str, str] = {
    "pass": "补判不买",
    "tail": "尾盘必答不买",
    "abandon": "补判放弃",
    "buy": "补判买",
    "sell": "补判卖",
    "hold": "补判暂不卖",
}
#: 「看窗到期」(执行官窗内裁过「看」· 不是 90 秒没裁)· SQL 谓词(读方共用 · 列在 desk_arrival_pending 上)
#:   🔴 两句都写成三值逻辑安全(verdict / verdict_at 为空时整句是 false 不是 NULL · 否则 `NOT (…)` 会把 90 秒没裁的行一起滤掉)
WATCH_EXPIRED_SQL = "(COALESCE(verdict, '') = 'watch' OR COALESCE(facts -> 'first_verdict' ->> 'verdict', '') = 'watch')"
#: 到期之后执行官答过(补判放过 / 尾盘必答 / 晚裁放弃 · 买 · 卖)· SQL 谓词
LATE_ANSWERED_SQL = (
    f"(decision_id IS NOT NULL OR COALESCE(facts, '{{}}'::jsonb) ? '{LATE_ANSWERS_KEY}' "
    "OR COALESCE(verdict NOT IN ('watch', 'wait') AND verdict_at >= pushed_at, false))"
)


def late_answer_entry(
    kind: str, *, by: str, text: str, ref: str | None = None, at: datetime | None = None
) -> dict[str, Any]:
    """到价行 `facts.late_answers` 的一项(纯函数)."""
    t = at or now_cn()
    return {
        "kind": str(kind),
        "at": t.isoformat(timespec="seconds"),
        "by": str(by),
        "ref": ref,
        "text": str(text or "")[:200],
    }


def append_late_answer(conn: Any, arrival_id: int, entry: dict[str, Any]) -> bool:
    """往到价行 `facts.late_answers` 追加一项(只对 `timeout_pushed` 行 · 返有没有写上)."""
    res = conn.execute(
        "UPDATE desk_arrival_pending SET facts = jsonb_set(COALESCE(facts, '{}'::jsonb), %s, "
        "COALESCE(facts -> %s, '[]'::jsonb) || %s::jsonb, true) "
        "WHERE arrival_id = %s AND status = 'timeout_pushed'",
        (
            [LATE_ANSWERS_KEY],
            LATE_ANSWERS_KEY,
            json.dumps([entry], ensure_ascii=False, default=str),
            int(arrival_id),
        ),
    )
    return bool(getattr(res, "rowcount", 0))


def _hm(v: Any) -> str:
    if isinstance(v, datetime):
        return v.astimezone(now_cn().tzinfo).strftime("%H:%M")
    s = str(v or "")
    return s[11:16] if len(s) >= 16 else (s or "—")


# rule:desk.two_stage_window
def late_answer(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """一张已到期(`timeout_pushed`)的到价,之后执行官最后一次怎么答的(纯函数)· 没答过 / 不是到期行 ⇒ None.

    认三样(取最晚的一样):`facts.late_answers`(补判放过 · 尾盘必答 · 晚裁)· 晚裁写进 verdict(`verdict_at ≥ pushed_at`)·
    `decision_id`(晚裁买 / 卖 · 指令号)。返 {kind, at: 'HH:MM', text, label}。"""
    r = row or {}
    if str(r.get("status") or "") != "timeout_pushed":
        return None
    facts: dict[str, Any] = r["facts"] if isinstance(r.get("facts"), dict) else {}
    raw = r.get(LATE_ANSWERS_KEY)
    if raw is None:
        raw = facts.get(LATE_ANSWERS_KEY)
    answers = [dict(a) for a in (raw or []) if isinstance(a, dict) and a.get("kind")]
    lo = datetime(1970, 1, 1, tzinfo=now_cn().tzinfo)
    hi = datetime(9999, 1, 1, tzinfo=now_cn().tzinfo)

    def _ts(v: Any) -> datetime:
        if isinstance(v, datetime):
            return v if v.tzinfo is not None else v.replace(tzinfo=now_cn().tzinfo)
        try:
            t = datetime.fromisoformat(str(v))
        except (TypeError, ValueError):
            return lo
        return t if t.tzinfo is not None else t.replace(tzinfo=now_cn().tzinfo)

    cands: list[tuple[datetime, dict[str, Any]]] = [(_ts(a.get("at")), a) for a in answers]
    v = str(r.get("verdict") or "")
    va = _ts(r.get("verdict_at")) if r.get("verdict_at") else None
    pa = _ts(r.get("pushed_at")) if r.get("pushed_at") else None
    if v and v not in ("watch", "wait") and va is not None and pa is not None and va >= pa > lo:
        cands.append((va, {"kind": v, "at": va, "text": str(r.get("verdict_reason") or "")}))
    if r.get("decision_id"):
        side = "sell" if str(r.get("side") or "") == "sell" else "buy"
        # 指令时刻不在到价行上 ⇒ 排最后(有指令 = 最终答案)
        cands.append((hi, {"kind": side, "at": None, "text": f"指令 {str(r['decision_id'])[:8]}"}))
    if not cands:
        return None
    a = max(cands, key=lambda x: x[0])[1]
    kind = str(a.get("kind") or "")
    return {
        "kind": kind,
        "at": _hm(_ts(a["at"])) if a.get("at") else "",
        "text": str(a.get("text") or ""),
        "label": LATE_ANSWER_CN.get(kind, f"补判 {kind}"),
    }


def timeout_kind(row: dict[str, Any] | None) -> str:
    """到期行是哪一种(纯函数):'watch' 执行官窗内裁过「看」而看窗到期 / 'none' 第一段窗没裁."""
    r = row or {}
    fv = r.get("first_verdict")
    if fv is None and isinstance(r.get("facts"), dict):
        fv = r["facts"].get("first_verdict")
    first = str((fv or {}).get("verdict") or "") if isinstance(fv, dict) else ""
    return "watch" if str(r.get("verdict") or "") == "watch" or first == "watch" else "none"


# rule:desk.two_stage_window
def timeout_status_text(row: dict[str, Any] | None) -> str:
    """到期行念给人听的一句(纯函数 · 收盘一页 / 面板清单格 / 就绪包同一句)· 买入腿 · 直接成交期口径.

    看窗到期 ≠ 执行官没裁;到期之后答过 ⇒ 念最后一次回答(「看窗到期 · 补判不买 10:00」);都没有 ⇒ 原句。"""
    r = row or {}
    ans = late_answer(r)
    head = "⏱ 看窗到期" if timeout_kind(r) == "watch" else f"⏱ {AI_TIMEOUT_S} 秒内执行官未裁"
    if ans is not None:
        # 补判买 / 卖 = 指令已下(成交与否在指令账 · 不许一律念「未成交」· 评审必改 2);补判暂不卖 = 没卖;其余(不买 / 放弃)= 未成交
        tail = {
            "buy": "指令已下 · 成交看指令账",
            "sell": "指令已下 · 成交看指令账",
            "hold": "没卖",
        }.get(str(ans["kind"]), "未成交")
        return f"{head} · 执行官{ans['label']}{(' ' + ans['at']) if ans['at'] else ''} · {tail}"
    if timeout_kind(r) == "watch":
        return f"{head} · 执行官没转买 · 未成交"
    return "⏱ 执行官未裁 · 未成交"


def _is_buy_side(action: str | None) -> bool:
    from src.db import trigger_ledger as tl

    return tl._is_buy_side(str(action or ""))


def exit_role(ftrig: dict[str, Any]) -> str | None:
    mc = ftrig.get("mechanical_checks")
    if isinstance(mc, str):
        try:
            mc = json.loads(mc)
        except ValueError:
            mc = None
    if not isinstance(mc, dict):
        return None
    es = mc.get("exit_structure")
    if not isinstance(es, dict):
        return None
    return str(es.get("role") or "").strip() or None


#: 到价行 `leg_kind` 的人话(P0 卡 · 超时卡共用 · 派工单 C 组 C3:兑现腿 = 复核点)
LEG_KIND_CN: dict[str, str] = {
    "protect": "保护腿(止损 / 证伪 / 卖出档)",
    "realize": "复核点(兑现位 · 没裁兜底卖持仓的三分之一)",
}
#: 复核点到价的卡面那一句(必答四句 · 规则 `holding.realize_checkpoint`)
REVIEW_POINT_LINE = (
    "🔔 复核点到了 · 必答四句:① 所属簇还在不在 ② 它在簇里的角色变没变 ③ 上方还有多少空间与抛压 "
    "④ 换成别的是不是明显更好 —— 簇还在、它还是强者 ⇒ 不卖、结构止损抬到成本上方;势头在衰 ⇒ 减三分之一到一半(比例你写)· "
    "窗内没裁 ⇒ 机器兜底卖持仓的三分之一(一手取整 · 不足一手不卖)"
)


# rule:stop.two_kinds
# rule:holding.realize_checkpoint
def arrival_category(ftrig: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """到价腿的类别(纯函数 · 派工单 C 组 C2 / C3)→ (到价行 `facts` 要并进的键, 唤醒卡多印的行).

    复核点(`exit_structure.role='realize'`)⇒ `{category: 'review_point'}` + 必答四句;结构止损(`conditional_exit` ·
    role `stop`)⇒ `{category: 'structure_stop', stop_basis}`;灾难止损(`disaster_stop` · role `disaster`)⇒ `{category: 'disaster_stop'}`;
    其余 ⇒ 空。
    """
    from src.db.trigger_ledger import (
        DISASTER_ROLE,
        DISASTER_STOP_LEG,
        REVIEW_POINT_CATEGORY,
        STRUCTURE_STOP_LEG,
    )

    role = exit_role(ftrig)
    leg = str(ftrig.get("leg") or "")
    if role in _REALIZE_ROLES:
        return {"category": REVIEW_POINT_CATEGORY}, [REVIEW_POINT_LINE]
    if role == DISASTER_ROLE or leg == DISASTER_STOP_LEG:
        return {"category": "disaster_stop"}, [
            "🧯 灾难止损到价(盘中一碰 · 成交价 − k × ATR20)· 窗内没裁 ⇒ 机器全清"
        ]
    if role == "stop" and leg == STRUCTURE_STOP_LEG:
        mc = ftrig.get("mechanical_checks")
        if isinstance(mc, str):
            try:
                mc = json.loads(mc)
            except ValueError:
                mc = None
        basis = str((mc or {}).get("stop_basis") or "") if isinstance(mc, dict) else ""
        return {"category": "structure_stop", "stop_basis": basis or None}, [
            f"🧱 结构止损到价(口径 {basis or '未声明 ⇒ 盘中'})· 交你裁「减到试错仓以下或清」· "
            "窗内没裁 ⇒ 机器照腿上写的比例代卖(没写 = 全清)"
        ]
    return {}, []


def leg_route(
    *,
    action_on_fire: str | None,
    armed_by: str | None = None,
    origin: str | None = None,
    role: str | None = None,
    leg: str | None = None,
    trigger_type: str | None = None,
    ai_first_enabled: bool = True,
    tier: str | None = None,
    arm_side: str | None = None,
) -> tuple[str, str, str]:
    """(路由, side, leg_kind) · 路由 ∈ {'ai_first','direct'}(纯函数 · R9 路由表).

    🔴 DEC-332 §5.2(2026-11-11用户拍板 ②(略)):兑现 / **保护性卖出**(止损 · 证伪 · 写死卖出档 ·
    14:48 尾盘腿)全部 `ai_first`;`user_adhoc` 直推路径删(用户不再下单 · 他的单同样先交执行官裁)。
    只有路由开关 `routes.ai_first=false`(应急)才全部直推。`armed_by` / `origin` 不再改路由(参数留给调用方签名)。

    🔴 W4d 回修 F2:买卖方向只经 `trigger_ledger.judge_leg_side(…).eval_side`(腿型 → 写方 → `arm_side` → 文案 ·
    三个扫描器同一个判法)—— 修前只看文案词表,「到价减一半」「兑现一半」「止盈」或空文案的卖出腿被当买入腿。
    调用方显式传 `'buy'` / `'sell'` 文案的照旧(文案就是方向)。
    """
    from src.db.trigger_ledger import judge_leg_side

    side = judge_leg_side(
        {
            "tier": tier,
            "leg": leg,
            "armed_by": armed_by,
            "arm_side": arm_side,
            "action_on_fire": action_on_fire,
        }
    ).eval_side
    route = "ai_first" if ai_first_enabled else "direct"
    if side == "buy":
        return route, side, "entry"
    if role in _REALIZE_ROLES:
        return route, side, "realize"
    return route, side, "protect"


def payload_to_dict(payload: Any) -> dict[str, Any]:
    return json.loads(payload.model_dump_json())


def payload_from_dict(d: dict[str, Any]) -> Any:
    from src.feishu.cards import CardPayload

    return CardPayload(**d)


# rule:arrival.ai_first
def not_directive_base(
    card: dict[str, Any], *, side: str, guidance: list[str], strip_title: bool
) -> dict[str, Any]:
    """没经执行官裁的到价卡(超时兜底 · 应急直推)的卡身(纯函数 · DEC-332 §5.2 · 评审 11-11 中 2 / 低 1 一个函数出).

    `strip_title`(直接成交期)⇒ 去掉主标题里的「⚡ 执行卡 · 买入 / 卖出」(下单要素正文照留 · 人要看价位);
    指引换成「不是指令 · 系统账只认执行官裁过的指令 · 请让执行官补判」;卖出腿按 P0(与 `unruled_sell_card` 同一套)。
    """
    out = dict(card)
    if strip_title:
        t = _EXEC_TITLE_RE.sub("", str(card.get("title") or ""), count=1)
        out["title"] = t.replace("⚡ 执行卡 · ", "").replace("⚡ 执行卡", "").strip() or "到价"
        out["project_action_block"] = "到价提示(不是指令 · DEC-332 · 系统账只认执行官裁过的指令)"
    out["guidance"] = list(guidance)
    if side == "sell":
        out["urgency"] = "urgent"
        out["priority"] = "urgent"
    return out


def not_directive_prefix(side: str) -> str:
    return UNRULED_SELL_TITLE_PREFIX if side == "sell" else UNRULED_BUY_MARK


#: 🔴 2026-11-16 R4 ②(#1218):原执行卡(`trigger_scan_job` / `defer_row` 建)的指引是人执行期写的 ——「可直接执行(决策仍你做)」
#:   「执行后走 record_execution 回报成交」「回报凭据 …(record_execution 传完整 decision_id)」;直接成交期起它只会被包成到价卡
#:   (交执行官 / 裁定 / 到期提示 · 全走 `_with_header`)⇒ 包的那一刻按现行说法改(`arrival.ai_first` · `exec.desk_auto_fill`)
_RETIRED_GUIDE_RE = re.compile(r"可直接执行|record_execution|回报成交|不需要任何重新分析|下单在你")
ERA_ARRIVAL_GUIDANCE = (
    "到价先交执行官裁:执行官下指令 ⇒ 过快核、行情可成交即由机器记成交(同一账本 · DEC-332)· 你不用下单、不用回报;"
    "要提意见在作战台说"
)
ERA_ARRIVAL_ACTION_BLOCK = "到价先交执行官(本卡不是指令 · 系统账只认执行官裁过的指令 · DEC-332)"
_REF_LINE_RE = re.compile(r"^回报凭据(.*?)(?:[(（]record_execution[^)）]*[)）])?$")


def era_card(card: dict[str, Any], *, on: Any = None) -> dict[str, Any]:
    """直接成交期的到价卡身(纯函数 · `on` 缺 ⇒ 北京今天):去掉人执行期的「可直接执行 / 回报成交」指引与回报凭据括号;之前的日子原样."""
    from src.core.exec_era import auto_fill_on

    if not auto_fill_on(on or now_cn().date()):
        return card
    out = dict(card)
    g0 = [str(x) for x in (card.get("guidance") or [])]
    g = [x for x in g0 if not _RETIRED_GUIDE_RE.search(x)]
    if len(g) != len(g0):
        g = [ERA_ARRIVAL_GUIDANCE, *g]
    out["guidance"] = g
    pab = str(card.get("project_action_block") or "")
    if "record_execution" in pab or "⚡ **执行卡**" in pab or pab.startswith("⚡ 执行卡"):
        out["project_action_block"] = ERA_ARRIVAL_ACTION_BLOCK
    lines: list[str] = []
    for x in card.get("info_lines") or []:
        m = _REF_LINE_RE.match(str(x))
        lines.append(f"裁决凭据{m.group(1).rstrip()}" if m else str(x))
    out["info_lines"] = lines
    return out


def _with_header(card: dict[str, Any], *, title_prefix: str, lines: list[str]) -> dict[str, Any]:
    out = era_card(dict(card))
    out["title"] = (title_prefix + str(card.get("title") or ""))[:200]
    out["info_lines"] = [*lines, *(out.get("info_lines") or [])]
    return out


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def stock_name_soft(conn: Any, code: str) -> str | None:
    """`stocks.name`(栏杆按板幅算 · 主板 ST 是 5% 不是 10% · 板幅要靠名字认 ST)· 读不到 ⇒ None(按板别默认幅度 · 只记日志).

    走保存点:读失败不弄坏调用方的事务(写口 / 改价都在一个事务里)。
    """
    if not code or conn is None:
        return None
    try:
        from src.db.line_authorization import stock_names

        with conn.transaction():
            return stock_names(conn, [code]).get(code)
    except Exception as e:  # noqa: BLE001 · 读不到名字 ⇒ 按板默认幅度(ST 票栏杆会算宽 · 只记日志)
        logger.warning(
            f"arrival_router · 简称读失败(栏杆按板默认幅度)· {type(e).__name__}: {e!s:.100}"
        )
        return None


def _jsonable(v: Any) -> Any:
    return json.loads(json.dumps(v, ensure_ascii=False, default=str))


#: 🔴 评审 11-12 #6:卖出侧到价腿 14:57 之后到价 ⇒ 执行官裁定截止 = min(到价 + AI_TIMEOUT_S, 14:59:30) —— 到点没裁机器立刻代卖,
#:   赶上收盘集合竞价(15:00 撮合)· 晚于它就只能「已收盘 · 未成交」
CLOSE_SELL_DEADLINE_HMS = "14:59:30"


def close_capped_deadline(n: datetime, dl: datetime, side: str) -> datetime:
    """到价行的第一段截止(纯函数 · `dl` = 到价 + 第一段窗 · 调用方算)· 卖出腿 14:57 后到价 ⇒ 压到 14:59:30."""
    if side != "sell":
        return dl
    bj = n.astimezone(now_cn().tzinfo)
    if bj.strftime("%H:%M:%S") < "14:57:00":
        return dl
    h, m, sec = (int(x) for x in CLOSE_SELL_DEADLINE_HMS.split(":"))
    return min(dl, bj.replace(hour=h, minute=m, second=sec, microsecond=0))


# rule:desk.two_stage_window
def defer_card(
    payload: Any,
    alert_key: str,
    *,
    path: str,
    code: str,
    side: str,
    leg_kind: str,
    trigger_id: int | None = None,
    plan_id: str | None = None,
    leg: str | None = None,
    fired_price: float | None = None,
    facts: dict[str, Any] | None = None,
    now: datetime | None = None,
    conn: Any = None,
    extra_lines: list[str] | None = None,
    status: str = "awaiting_ai",
    handled_out: dict[str, Any] | None = None,
) -> int | None:
    """写待判行 + 台账一行(deferred_ai)· 返 arrival_id · 写失败 ⇒ None(调用方据此退回直推 · 不许静默丢卡).

    🔴 全盘复盘 12-03 B-8(同一仓同一天只执行一条卖出 · 先到先办):卖出腿写之前先核 `handled_by_sell_today` —— 今天这只票已有一条
    卖出到价卖出去了 ⇒ 这一行落成 `status='expired'`(facts 带 `handled_by`)· 不唤醒执行官、不进超时代卖 · `handled_out['handled_by']`
    带回先到那条的号(调用方据此印「已由 #x 处理」)。"""
    n = now or now_cn()
    card = payload_to_dict(payload)
    card_meta = {"card": card, "alert_key": alert_key}
    # 复评 11-12 #4:卖出腿 14:57 后到价截止压到 14:59:30 ⇒ 唤醒卡印实际剩余秒数(不是固定的第一段窗)
    dl = close_capped_deadline(n, n + timedelta(seconds=AI_TIMEOUT_S), side)
    left_s = max(0, int((dl - n).total_seconds()))
    dl_bj = dl.astimezone(now_cn().tzinfo)
    try:
        from src.db.pool import db_session

        def _ins(c: Any) -> int:
            nonlocal status, facts
            if side == "sell" and status == "awaiting_ai":
                prior = handled_by_sell_today(code, n.date(), conn=c)
                if prior is not None:
                    status = "expired"
                    facts = {**(facts or {}), "handled_by": prior}
                    if handled_out is not None:
                        handled_out["handled_by"] = prior
            with c.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    INSERT INTO desk_arrival_pending (trade_date, code, trigger_id, plan_id, leg, path, side, leg_kind,
                        fired_at, fired_price, deadline_at, card, facts, status)
                    VALUES (%(d)s, %(code)s, %(tid)s, %(pid)s, %(leg)s, %(path)s, %(side)s, %(lk)s, %(at)s, %(px)s,
                        %(dl)s, %(card)s, %(facts)s, %(st)s)
                    RETURNING arrival_id
                    """,
                    {
                        "d": n.date(),
                        "code": code,
                        "tid": trigger_id,
                        "pid": plan_id,
                        "leg": leg,
                        "path": path,
                        "side": side,
                        "lk": leg_kind,
                        "at": n,
                        "px": fired_price,
                        "dl": dl,
                        "card": json.dumps(card_meta, ensure_ascii=False, default=str),
                        "facts": json.dumps(_jsonable(facts or {}), ensure_ascii=False),
                        "st": status,
                    },
                )
                return int((cur.fetchone() or {})["arrival_id"])

        if conn is not None:
            arrival_id = _ins(conn)
        else:
            with db_session() as c:
                arrival_id = _ins(c)
                c.commit()
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"arrival_router · 待判行写入失败 ⇒ 退回直推 · {code} · {type(e).__name__}: {e!s:.160}"
        )
        return None
    if status != "awaiting_ai":
        return arrival_id  # 留痕行(已由别的卖出处理)· 不唤醒、不进超时代卖
    # 红线 9:到价一律进 alert_history(不推飞书 · delivery_status='deferred_ai')· 作战台事件流按它唤醒执行官
    try:
        from src.feishu.alerts import _persist_alert_attempt

        wake = payload_from_dict(
            _with_header(
                card,
                title_prefix=DEFER_TITLE_PREFIX,
                lines=[
                    f"⏳ 到价 #{arrival_id} 已交执行官裁定({side} · {leg_kind} · {path})· "
                    + (
                        f"{left_s} 秒内(到 {dl_bj:%H:%M:%S})无裁定(或看窗到期仍没裁 · 卖出腿看窗最晚到 "
                        f"{CLOSE_SELL_DEADLINE_HMS})⇒ **机器照这条腿代卖**(按腿上股数 · 对手价 · "
                        "2026-11-12用户拍板)· 要不卖须在窗内裁 hold 暂不卖(带读数)"
                        if side == "sell"
                        else f"{left_s} 秒内(到 {dl_bj:%H:%M:%S})无裁定 ⇒ **不成交**(DEC-332 §5.2 · 买入腿推到价提示)"
                    ),
                    (
                        f"执行官:买入腿 desk_act(op='arrival_verdict', arrival_id={arrival_id}, verdict=watch 看 N 分钟"
                        f"(≤{WATCH_MAX_MIN} · 腿不消耗)/ abandon 放弃)· 买走 record_decision(arrival_id=…) —— 指令过快核即按行情成交"
                        if side == "buy"
                        else f"执行官:卖出腿 卖 = record_decision(arrival_id={arrival_id}, …)(指令过快核即按行情成交)/ "
                        f"desk_act(op='arrival_verdict', verdict=watch 看 N 分钟 ≤{WATCH_MAX_MIN} / hold 暂不卖 · reason 带读数)"
                    ),
                    *(extra_lines or []),
                ],
            )
        )
        _persist_alert_attempt(wake, f"{DEFER_KEY_PREFIX}:{arrival_id}", "deferred_ai", None)
    except Exception as e:  # noqa: BLE001 · 台账写失败不影响待判行(超时扫描照样兜底)
        logger.warning(f"arrival_router · 待判台账行写入失败 · #{arrival_id} · {e!s:.120}")
    logger.info(
        f"arrival_router · {code} {side}/{leg_kind} 到价 ⇒ 先交执行官 #{arrival_id}({path})"
    )
    return arrival_id


SELL_INFLIGHT_TITLE_PREFIX = "🔁 已有卖出指令在途 · 只卖一次 · "
_SQL_INFLIGHT_SELLS = (
    "SELECT dd.decision_id::text AS did, dd.action, dd.created_at, dd.user_response, "
    "(dd.quick_check -> 'facts' ->> 'shares')::numeric AS shares, "
    "(dd.quick_check -> 'facts' ->> 'ref_price')::numeric AS ref_price "
    "FROM desk_directives dd JOIN decisions dv ON dv.decision_id = dd.decision_id AND dv.voided_at IS NULL "
    "WHERE dd.trade_date = %s AND dd.code = %s AND dd.action IN ('sell','trim','clear') "
    "AND COALESCE(dd.user_response, '') <> 'vetoed' "
    # DEC-332 · 指令自身已成交 / 过期 / 撤回 ⇒ 不在途
    "AND dv.actually_executed IS NOT TRUE AND (dd.fill_status IS NULL OR dd.fill_status = 'resting') "
    "AND NOT EXISTS (SELECT 1 FROM decisions f WHERE f.stock_code = dd.code "
    "  AND f.decision_class = 'execution' AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at) "
    "ORDER BY dd.created_at"
)
#: 合入评审 HIGH-2(2026-11-06):持仓股数列是 `quantity_shares`(原写 `shares` ⇒ 生产 UndefinedColumn 被吞 · 卡头永不出现)
_SQL_HELD_SHARES = "SELECT COALESCE(sum(quantity_shares), 0) AS s FROM holdings WHERE code = %s AND closed_at IS NULL"


# rule:desk.sell_inflight_marked
def inflight_sell_lines(
    rows: list[dict[str, Any]], held_shares: float | None
) -> tuple[str, list[str]] | None:
    """在途卖出指令 ⇒ (标题前缀, 卡头几行)(纯函数 · DEC-328 ④)· 没有 ⇒ None.

    合计股数 ≥ 持仓 ⇒「卖完指令在途 · 这张不用再下」;不足 ⇒「已在途 N 股 · 合计别超持仓」(这张可能是另一件事 · 不替人判)。
    """
    if not rows:
        return None
    total = sum(float(r.get("shares") or 0) for r in rows)
    ids = " / ".join(f"#{str(r.get('did') or '')[:8]}" for r in rows)
    at = ", ".join(
        r["created_at"].astimezone(now_cn().tzinfo).strftime("%H:%M")
        if isinstance(r.get("created_at"), datetime)
        else "—"
        for r in rows
    )
    full = held_shares is not None and held_shares > 0 and total >= held_shares
    px = " / ".join(f"{float(r['ref_price']):g}" for r in rows if r.get("ref_price") is not None)
    resp = " / ".join(
        {"followed": "你已照做", "no_reply": "你还没回", "vetoed": "你已否"}.get(
            str(r.get("user_response") or ""), "你还没回"
        )
        for r in rows
    )
    px_txt = f" · 原单参考价 {px}" if px else ""
    if full:
        head = (
            f"🔁 执行官 {at} 已发卖出指令 {ids}(合计 {total:,.0f} 股 ≥ 持仓 {held_shares:,.0f} 股 = 卖完{px_txt} · {resp})· 尚无成交回报 —— "
            "这张机械卖腿是同一件事,**只卖一次**:已按那张下了单就别再下这张;那张没下(或价已远离)⇒ 按这张卖"
        )
        return "🔁 已有卖完指令在途 · 只卖一次 · 已下那张就别下这张 · ", [head]
    held = f" / 持仓 {held_shares:,.0f} 股" if held_shares else ""
    head = (
        f"🔁 执行官 {at} 已发卖出指令 {ids}(在途 {total:,.0f} 股{held}{px_txt} · {resp})· 尚无成交回报 —— "
        "两张合计别超持仓;这张是不是同一件事你看剧本条款"
    )
    return SELL_INFLIGHT_TITLE_PREFIX, [head]


def _inflight_sell_header(code: str) -> tuple[str, list[str]] | None:
    """读当日在途卖出指令与持仓股数 ⇒ `inflight_sell_lines` · 读失败 ⇒ None(照原样推 · 不挡卖卡)."""
    from src.db.pool import db_session

    try:
        with db_session() as c, c.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_INFLIGHT_SELLS, (now_cn().date(), code))
            rows = [dict(r) for r in cur.fetchall()]
            if not rows:
                return None
            cur.execute(_SQL_HELD_SHARES, (code,))
            h = cur.fetchone()
        return inflight_sell_lines(rows, _num((h or {}).get("s")))
    except Exception as e:  # noqa: BLE001 · 在途读不到 ⇒ 卖卡照原样推
        logger.warning(
            f"arrival_router · 在途卖出指令读失败 {code} · {type(e).__name__}: {e!s:.100}"
        )
        return None


#: 🪦 夜里买入腿已退役(DEC-338)· 残留腿到价那张信息卡的标题前缀(不是指令 · 不交执行官)
BUY_ARRIVAL_INFO_PREFIX = "ℹ️ 旧买入腿到价(已退役 · 不交执行官 · 不是指令)· "


def buy_arrival_info(payload: Any, ftrig: dict[str, Any], *, path: str) -> Any:
    """旧买入腿开火 ⇒ 一张「不是指令」的到价信息卡(纯函数 · DEC-338 · 买入由执行官白天下 desk_entry)."""
    code = str(ftrig.get("code") or "")
    base = not_directive_base(
        payload_to_dict(payload),
        side="buy",
        guidance=[
            "买入腿到价不再交执行官、不再成交(DEC-338 · 夜里不武装买入腿)",
            "要买由执行官按此刻盘面下 record_decision(reason_class='desk_entry' · 五行)",
        ],
        strip_title=True,
    )
    return payload_from_dict(
        _with_header(
            base,
            title_prefix=BUY_ARRIVAL_INFO_PREFIX,
            lines=[
                f"ℹ️ {code} 旧买入腿到价(已随 DEC-338 退役 · {path})· 本卡只告知、不交执行官、不记成交"
            ],
        )
    )


#: 🔴 全盘复盘 12-03 B-8(14:48 与灾难止损腿 · 同一仓同一天只执行一条卖出)· 评审 money M1 收窄(12-04 主会话裁定):
#:   只有先到那条卖出**已成交**(执行官裁卖的指令 `fill_status='filled'` · 或没裁机器代卖 `auto_sell.status='filled'`)
#:   ∧ 此刻这只票**今日可卖股数为 0**(整仓已清 · `trigger_scan_job.t1_sell_quota`)才算「已由 #x 处理」;
#:   挂单没成交(`resting`)/ 撤回 / 部分成交(复核点兜底卖三分之一 · 结构止损卖一半)都不算 ⇒ 后到的止损照常交裁、没裁照腿办
#:   (与 `desk_act.disaster_arrival_kept`「执行官可以先卖一部分 · 灾难止损到价行不结」同一契约)
_SQL_SOLD_TODAY = """
SELECT a.arrival_id FROM desk_arrival_pending a
LEFT JOIN desk_directives dd ON dd.decision_id::text = CASE
    WHEN a.verdict = 'sell' AND a.decision_id IS NOT NULL THEN a.decision_id::text
    ELSE NULLIF(a.facts->'auto_sell'->>'did', '') END
WHERE a.trade_date = %(d)s AND a.code = %(c)s AND a.side = 'sell'
  AND ((a.verdict = 'sell' AND a.decision_id IS NOT NULL AND dd.fill_status = 'filled')
       OR a.facts->'auto_sell'->>'status' = 'filled')
ORDER BY a.arrival_id LIMIT 1
"""


def _sellable_now(code: str) -> float | None:
    """这只票此刻今日可卖股数(`trigger_scan_job.t1_sell_quota` · 判据本体在 `holdings.sellable_shares_today`)· 读不到 ⇒ None."""
    try:
        from src.scheduler.trigger_scan_job import t1_sell_quota

        v = t1_sell_quota(code, "main").get("sellable")
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 判不了
        return None
    return None if v is None else float(v)


# rule:sell.one_per_position_day
def handled_by_sell_today(code: str, d: Any, *, conn: Any = None) -> int | None:
    """这只票今天先到的那条**已成交、且已把今日可卖清到 0** 的卖出到价行号(先到先办)· 没有 / 读失败 / 可卖读不到 ⇒ None
    (照常交裁 · 不把读失败当已处理 · 评审 money M1)."""
    if not code:
        return None
    try:
        from src.db.pool import db_session

        def _q(c: Any) -> int | None:
            with c.transaction(), c.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_SOLD_TODAY, {"d": d, "c": code})
                row = cur.fetchone()
            return None if row is None else int(row["arrival_id"])

        if conn is not None:
            prior = _q(conn)
        else:
            with db_session() as c:
                prior = _q(c)
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 照常交裁
        logger.warning(
            f"arrival_router · 今日已卖核对失败 · {code} · {type(e).__name__}: {e!s:.100}"
        )
        return None
    if prior is None:
        return None
    left = _sellable_now(code)
    if left is None and _closed_today(code, d, conn=conn):
        # 整仓卖完 ⇒ 持仓行已收口(`closed_at` 今天)· 可卖读口对「没有开着的仓」返 None —— 这里是「今天卖光了」= 0
        # (评审 money 复核建议:否则后到的腿再推一张无用的到价卡;下游快核 / 代卖的 no_holding 兜得住,但卡是噪声)
        left = 0.0
    if left is None or left > 0:
        return None  # 部分卖出 / 可卖读不到 ⇒ 后到的照常交裁
    return prior


_SQL_CLOSED_TODAY = (
    "SELECT 1 FROM holdings WHERE code = %(c)s AND account_id = 'main' AND closed_at IS NOT NULL "
    "AND (closed_at AT TIME ZONE 'Asia/Shanghai')::date = %(d)s LIMIT 1"  # 一票一行(主键 account_id + code)
)


def _closed_today(code: str, d: Any, *, conn: Any = None) -> bool:
    """这只票的持仓行今天(北京日)收口(`closed_at` · 一票一行 ⇒ 收口即此刻没有开着的仓)⇒ True · 读失败 ⇒ False(照常交裁 · 不把读失败当已处理)."""
    try:
        if conn is not None:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(_SQL_CLOSED_TODAY, {"c": code, "d": d})
                return cur.fetchone() is not None
        from src.db.pool import db_session

        with db_session() as c, c.cursor() as cur:
            cur.execute(_SQL_CLOSED_TODAY, {"c": code, "d": d})
            return cur.fetchone() is not None
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 照常交裁
        logger.warning(
            f"arrival_router · 今日收口核对失败 · {code} · {type(e).__name__}: {e!s:.100}"
        )
        return False


def handled_line(code: str, name: str, prior: int) -> str:
    """后到的卖出腿那一行(汇总卡 · 台账)."""
    return (
        f"·【已由 #{prior} 处理】{code} {name} · 先到那条卖出已成交、今日可卖已清到 0(同一仓同一天只执行一条卖出)"
        "· 本腿不再交裁、不代卖"
    )


def route_card(
    payload: Any,
    alert_key: str,
    *,
    ftrig: dict[str, Any],
    path: str,
    fired_price: float | None = None,
    facts: dict[str, Any] | None = None,
    origin: str | None = None,
    send: Any = None,
) -> str:
    """三条到价路径共用的出口 · 返 'deferred' / 投递状态('sent' …).

    `send` = 调用方原来的发送函数(默认 `alerts._safe_send`)—— 直推时原样调它,卡面一个字不改。
    """
    from src.db.desk_floors import route_switch

    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    route, side, leg_kind = leg_route(
        action_on_fire=ftrig.get("action_on_fire"),
        armed_by=ftrig.get("armed_by"),
        origin=origin,
        role=exit_role(ftrig),
        leg=ftrig.get("leg"),
        trigger_type=ftrig.get("type") or ftrig.get("trigger_type"),
        ai_first_enabled=route_switch("ai_first"),
        tier=ftrig.get("tier"),
        arm_side=ftrig.get("arm_side"),
    )
    if side == "buy":
        # 🔴 DEC-338:买入腿到价不再交执行官(夜里不再武装买入腿 · 买入由执行官白天按此刻盘面下 desk_entry 指令)——
        #    旧腿万一还在扫描面上开火 ⇒ 推一张「不是指令」的到价信息卡(红线 9 不静默)· 不写待判行 · 不成交
        return str(send(buy_arrival_info(payload, ftrig, path=path), alert_key))
    # rule:desk.sell_inflight_marked
    # 🔴 DEC-332 §5.2:卖出腿也先交执行官 ⇒ DEC-328 ④「同票已有卖出指令在途」改成到价行里附给执行官(直推兜底仍印卡头)
    sell_hdr = _inflight_sell_header(str(ftrig.get("code") or "")) if side == "sell" else None
    # 🔴 派工单 C 组 C3(规则 `holding.realize_checkpoint`):兑现腿到价 = **复核点**(到价行与卡面类别 `review_point`)·
    #    两种止损也在到价行上写明是哪一种(结构 / 灾难 · 守护作业与卡面认)
    cat_facts, cat_lines = arrival_category(ftrig)
    if route == "ai_first":
        _handled: dict[str, Any] = {}
        aid = defer_card(
            payload,
            alert_key,
            path=path,
            code=str(ftrig.get("code") or ""),
            side=side,
            leg_kind=leg_kind,
            trigger_id=ftrig.get("trigger_id"),
            plan_id=str(ftrig.get("playbook_id")) if ftrig.get("playbook_id") else None,
            leg=ftrig.get("leg"),
            fired_price=fired_price,
            facts={
                **(facts or {}),
                **cat_facts,
                **({"sell_inflight": sell_hdr[1]} if sell_hdr else {}),
            },
            extra_lines=[*cat_lines, *(list(sell_hdr[1]) if sell_hdr else [])] or None,
            handled_out=_handled,
        )
        if _handled.get("handled_by") is not None:
            # 🔴 B-8:同一仓同一天只执行一条卖出 ⇒ 先到那条已卖出去 ⇒ 这条只落留痕行(不交裁 · 不代卖)
            return "handled"
        if aid is not None:
            return "deferred"
    from src.core.exec_era import auto_fill_on

    if "⚡ 执行卡" in str(payload_to_dict(payload).get("title") or "") and auto_fill_on(
        now_cn().date()
    ):
        # 🔴 评审 11-11 中 2:直接成交期没人会照这张卡记成交 ⇒ 应急直推(先交执行官关 / 待判行写不进)不推「⚡ 执行卡」,
        #    推「不是指令 · 请让执行官补判」(卖出腿 P0 · 与超时没裁同一套话);人执行期(11-12 前 · 回放 / 测试)旧行为不变
        _code = str(ftrig.get("code") or "")
        why = (
            "先交执行官的待判行没写进"
            if route == "ai_first"
            else "先交执行官已关(routes.ai_first=false · 应急)"
        )
        noun = "买入" if side == "buy" else "卖出"
        lines = [
            f"⚠️ {_code} {noun}腿到价 · 机器直推路径({path})· {why} ⇒ 执行官没裁 ⇒ **未成交**(DEC-332:系统账只认执行官裁过的指令)",
            "要做:请让作战台执行官补判(带读数下指令 / 放弃 / 暂不卖)· 场次缺席 / 断网 ⇒ 开作战台;本卡不是指令",
            *(list(sell_hdr[1]) if sell_hdr else []),
        ]
        base = not_directive_base(
            payload_to_dict(payload),
            side=side,
            guidance=[
                f"这张不是{noun}指令:系统账里只有执行官裁过的指令才成交(DEC-332)",
                "执行官回来可直接下指令(record_decision · 引这次到价)",
            ],
            strip_title=True,
        )
        return str(
            send(
                payload_from_dict(
                    _with_header(base, title_prefix=not_directive_prefix(side), lines=lines)
                ),
                alert_key,
            )
        )
    if side == "sell" and sell_hdr:
        # 直推兜底(先交 AI 关闭 / 待判行写不进)· 卡头照印「已有卖出指令在途」
        payload = payload_from_dict(
            _with_header(payload_to_dict(payload), title_prefix=sell_hdr[0], lines=sell_hdr[1])
        )
    return str(send(payload, alert_key))


def due_timeouts(conn: Any, now: datetime) -> list[dict[str, Any]]:
    """到期的待判行 · 🔴 复评 11-12 #4:卖出侧当日到价行到 14:59:30(`CLOSE_SELL_DEADLINE_HMS`)一律到期 —— 执行官在 14:57 前
    裁「看 N 分钟」把截止延到收盘后的,同样赶收盘集合竞价代卖(看窗延期由写口记 · 这里按收盘截止认,不改写口)."""
    bj = now.astimezone(now_cn().tzinfo)
    close_due = bj.strftime("%H:%M:%S") >= CLOSE_SELL_DEADLINE_HMS
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM desk_arrival_pending WHERE status IN ('awaiting_ai','watching') "
            "AND (deadline_at <= %s OR (%s AND side = 'sell' AND trade_date = %s)) "
            "ORDER BY arrival_id FOR UPDATE SKIP LOCKED",
            (now, close_due, bj.date()),
        )
        return [dict(r) for r in cur.fetchall()]


# rule:desk.two_stage_window
def _timeout_header(r: dict[str, Any]) -> tuple[str, str]:
    """到期直推的卡头(标题前缀 · 首行):看窗到期 vs 第一段 90 秒无裁定(纯函数).

    🔴 2026-10-16(XXXXXX 到价 #17):看窗兜底 10:00 才推,标题里的「现价 N」却是 09:31 到价那一刻的价
    (此时已跌到约 111)⇒ 首行写明卡上价格的时点,别让人照旧价下单。
    """
    from src.core.exec_era import auto_fill_on

    fa = r.get("fired_at")
    fp = r.get("fired_price")
    era = auto_fill_on(
        fa.astimezone(now_cn().tzinfo).date() if isinstance(fa, datetime) else now_cn().date()
    )
    px_note = (
        f" · ⚠️ 卡上「现价」= 到价 {fa.astimezone(now_cn().tzinfo).strftime('%H:%M')} 时的价"
        + (f"({float(fp):g})" if fp is not None else "")
        + (",不是现在 · 只作读数" if era else ",不是现在 · 下单前看盘面")
        if isinstance(fa, datetime)
        else ""
    )
    if r.get("watch_until") is not None:
        wu = r.get("watch_until")
        va = r.get("verdict_at")
        hhmm = wu.strftime("%H:%M") if isinstance(wu, datetime) else str(wu)
        since = va.strftime("%H:%M") if isinstance(va, datetime) else "—"
        return (
            WATCH_TIMEOUT_TITLE_PREFIX,
            f"⏱ 到价 #{r['arrival_id']} 执行官 {since} 裁「看几分钟」· 到 {hhmm} 仍无裁定 ⇒ "
            "机器直推原执行卡一次(DEC-287 D-5 两段窗兜底)" + px_note,
        )
    return (
        TIMEOUT_TITLE_PREFIX,
        f"⏱ 到价 #{r['arrival_id']} 交执行官 {AI_TIMEOUT_S} 秒无裁定 ⇒ 机器直推原执行卡(R9 兜底 · 按到价时刻计)"
        + px_note,
    )


# rule:arrival.ai_first
# rule:desk.sell_inflight_marked
def unruled_sell_card(r: dict[str, Any], card: dict[str, Any], head_line: str) -> Any:
    """卖出腿到价执行官窗内没裁 ⇒ P0 手机卡(不是卖出指令 · 机器不替执行官卖 · DEC-332 §5.2)."""
    fa = r.get("fired_at")
    at = fa.astimezone(now_cn().tzinfo).strftime("%H:%M") if isinstance(fa, datetime) else "—"
    fp = r.get("fired_price")
    kind = LEG_KIND_CN.get(str(r.get("leg_kind") or ""), str(r.get("leg_kind") or ""))
    lines = [
        f"⚠️ 到价 #{r['arrival_id']} · {kind} · {at} 到价"
        + (f" {float(fp):g}" if fp is not None else "")
        + " · 执行官窗内没裁 ⇒ **未成交**(DEC-332 §5.2:到价腿一律先交执行官 · 机器不替他卖)",
        head_line.replace(
            "机器直推原执行卡一次(DEC-287 D-5 两段窗兜底)", "不成交、推本卡叫人"
        ).replace("机器直推原执行卡(R9 兜底 · 按到价时刻计)", "不成交、推本卡叫人"),
        "要做:让作战台执行官现在补判(卖 / 看 N 分钟 / 暂不卖 · 带读数)· 场次缺席 / 断网 ⇒ 开作战台;本卡不是卖出指令",
        *[str(x) for x in ((r.get("facts") or {}).get("sell_inflight") or [])],
    ]
    from src.core.exec_era import auto_fill_on

    base = not_directive_base(
        card,
        side="sell",
        guidance=[
            "这张不是卖出指令:系统账里只有执行官裁过的指令才成交(DEC-332)",
            "执行官回来可补判(record_decision 带 arrival_id 卖 / desk_act arrival_verdict)",
        ],
        strip_title=auto_fill_on(
            fa.astimezone(now_cn().tzinfo).date() if isinstance(fa, datetime) else now_cn().date()
        ),
    )
    return payload_from_dict(
        _with_header(base, title_prefix=not_directive_prefix("sell"), lines=lines)
    )


UNRULED_SELL_DONE_PREFIX = "⚠️ 卖出腿到价 · 执行官未裁 · 机器照腿代卖 · "
UNRULED_SELL_NOT_DONE_PREFIX = "⚠️ 卖出腿到价 · 执行官未裁 · 没代卖 · "
_AUTO_SELL_SOLD = frozenset({"filled", "resting", "error"})
_AUTO_SELL_HEAD = {
    "filled": "已按现价卖出",
    "resting": "挂单中",
    "t1": "今日不可卖 · 未成交",
    "no_holding": "没有持仓 · 未成交",
    "no_shares": "腿上没写卖多少 · 未成交",
    "inflight": "已有可成交卖单在途 · 每拍重核",
    "review": "庭写的条件没过 · 未成交",
    "error": "代卖指令已落 · 挂单扫下一分钟再核",
    "failed": "机器代卖失败 · 未成交 · 每拍重试",
    "after_close": "已收盘 · 未成交 · 明日开盘前重新评估",
    "cleared": "价回到触发价之上 · 不再代卖",
}


def auto_sell_title(res: dict[str, Any] | None) -> str:
    """代卖结果 ⇒ P0 卡标题前缀(纯函数)· 没走代卖(旧纪元 / 读失败)⇒ 原「未成交」前缀."""
    st = str((res or {}).get("status") or "")
    if st not in _AUTO_SELL_HEAD:
        return UNRULED_SELL_TITLE_PREFIX
    r = res or {}
    head = _AUTO_SELL_HEAD[st]
    if st == "filled":
        head = (
            f"已按现价卖出 {int(float(r.get('shares') or 0)):,} 股 @{float(r.get('price') or 0):g}"
        )
    elif st == "resting":
        from src.db.desk_fill import REST_REASONS

        why = REST_REASONS.get(str(r.get("reason") or ""), str(r.get("reason") or "未到价"))
        head = f"{int(float(r.get('shares') or 0)):,} 股挂单中({why})"
    elif st == "inflight" and r.get("quote_stale"):
        # 低项 M7 补:报价不新鲜那一拍记的是 inflight(在途单一律按真在卖算)· 标题如实说「报价过期没卖」,
        #   不说「已有可成交卖单在途 0 股」(用户读到的字)
        what = "读不到报价" if str(r.get("quote_stale")) == "读不到价" else "报价过期"
        head = f"{what} · 这一拍没卖 · 下一拍重核"
    elif st == "inflight":
        head = f"已有可成交卖单在途 {float(r.get('inflight') or 0):,.0f} 股 · 每拍重核"
    if st in _AUTO_SELL_SOLD and r.get("withdrawn"):
        head += f" · 先撤到不了价的挂单 {len(r['withdrawn'])} 张"
    return f"{UNRULED_SELL_DONE_PREFIX if st in _AUTO_SELL_SOLD else UNRULED_SELL_NOT_DONE_PREFIX}{head} · "


# rule:arrival.ai_first
def auto_sell_card(
    r: dict[str, Any], card: dict[str, Any], head_line: str, res: dict[str, Any]
) -> Any:
    """卖出腿到价执行官没裁 ⇒ 机器照腿代卖之后的 P0 手机卡(说清结果 · 2026-11-12)."""
    fa = r.get("fired_at")
    at = fa.astimezone(now_cn().tzinfo).strftime("%H:%M") if isinstance(fa, datetime) else "—"
    fp = r.get("fired_price")
    kind = LEG_KIND_CN.get(str(r.get("leg_kind") or ""), str(r.get("leg_kind") or ""))
    st = str(res.get("status") or "")
    sold = st in _AUTO_SELL_SOLD
    did8 = str(res.get("did") or "")[:8]
    wd = [str(x.get("did") if isinstance(x, dict) else x)[:8] for x in (res.get("withdrawn") or [])]
    rem = res.get("withdrew_remainder") if isinstance(res.get("withdrew_remainder"), dict) else None
    lines = [
        f"⚠️ 到价 #{r['arrival_id']} · {kind} · {at} 到价"
        + (f" {float(fp):g}" if fp is not None else "")
        + (
            " · 执行官窗内没裁 ⇒ 机器照这条腿记卖出(2026-11-12用户拍板 · 按夜里写好的腿 · 不产新判断)"
            if sold
            else " · 执行官窗内没裁 ⇒ 机器这一次**没代卖**(原因见下)"
        ),
        head_line.replace("机器直推原执行卡一次(DEC-287 D-5 两段窗兜底)", "到期").replace(
            "机器直推原执行卡(R9 兜底 · 按到价时刻计)", "到期"
        ),
        f"结果:{res.get('note') or st}"
        + (f" · 股数依据:{res.get('basis')}" if res.get("basis") else "")
        + (f" · 机器指令 #{did8}" if did8 else ""),
        *(
            [
                f"撤旧换新:先撤了到不了价的挂单 {' / '.join('#' + x for x in wd)}(机器代卖撤回 · 指令账可查)"
            ]
            if wd
            else []
        ),
        (
            "执行官回来:这笔已记账(同一账本)· 要反向操作另发指令;挂着的代卖单可撤回(withdraw_directive)· "
            "本卡不用你下单(系统不下真实委托)"
            if sold
            else "要做:让作战台执行官现在补判(卖 / 暂不卖 · 带读数)· 场次缺席 / 断网 ⇒ 开作战台"
        ),
        *(
            [
                f"⚠️ 撤单余 {int(rem.get('shares') or 0):,} 股现在没有挂单(原限价 "
                + " / ".join(f"{float(x):g}" for x in (rem.get("limits") or []) if x is not None)
                + ")· 机器不重挂 · 执行官决定重挂与否"
            ]
            if rem
            else []
        ),
        *[str(x) for x in ((r.get("facts") or {}).get("sell_inflight") or [])],
    ]
    base = not_directive_base(
        card,
        side="sell",
        guidance=[
            f"{'这笔卖出已由机器照腿记进系统账' if sold else '这张不是卖出指令:机器这一次没代卖'}(DEC-332 · 2026-11-12 拍板)",
            "执行官回来看指令账 / 事件流里标「执行官未裁 · 机器照腿代卖」那一条",
        ],
        strip_title=True,
    )
    return payload_from_dict(_with_header(base, title_prefix=auto_sell_title(res), lines=lines))


def _note_auto_sell_failure(r: dict[str, Any], err: str, n: datetime) -> int:
    """代卖失败 ⇒ 到价行记失败计数(独立连接 · 原事务已回滚 · 记不上只日志)· 返这是第几次."""
    from src.db.pool import db_session

    try:
        with db_session() as c:
            row = c.execute(
                "UPDATE desk_arrival_pending SET facts = COALESCE(facts, '{}'::jsonb) || jsonb_build_object("
                "'auto_sell_fail', jsonb_build_object('n', COALESCE((facts->'auto_sell_fail'->>'n')::int, 0) + 1, "
                "'last_at', %s::text, 'last_err', %s::text)) WHERE arrival_id = %s "
                "RETURNING (facts->'auto_sell_fail'->>'n')::int AS n",
                (n.isoformat(timespec="seconds"), err[:200], int(r["arrival_id"])),
            ).fetchone()
            c.commit()
        return int((row or {}).get("n") or 1)
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"arrival_router · #{r.get('arrival_id')} 代卖失败计数没记上 · {type(e).__name__}: {e!s:.100}"
        )
        return 1


# rule:arrival.ai_first
def _unruled_auto_sell(
    conn: Any, r: dict[str, Any], n: datetime, *, quote_fn: Any = None
) -> dict[str, Any] | None:
    """卖出腿没裁 ⇒ 机器照腿代卖(提交 · 跑成交钩子)· 不在直接成交期 ⇒ None(旧行为:不成交 · P0 卡叫人)· 失败 ⇒ {status: failed}.

    评审 11-12 #3:失败(异常 / 连接断)⇒ 回滚(回滚本身再抛也吞掉 · 照样返 failed 让调用方推 P0)+ 独立连接记失败计数;
    到价行没有代卖终态 ⇒ `retry_unruled_sells` 每拍重试到成功或收盘。
    """
    from src.core.exec_era import auto_fill_on
    from src.db import desk_fill as _df

    if not auto_fill_on(n.astimezone(now_cn().tzinfo).date()):
        return None
    try:
        res = _df.auto_sell_unruled(conn, r, now=n, quote_fn=quote_fn)
        conn.commit()
    except Exception as e:  # noqa: BLE001 · 代卖失败 ⇒ 照推 P0 卡叫人(不许静默)· 下一拍重试
        try:
            conn.rollback()
        except Exception as e2:  # noqa: BLE001 · 连接已断 ⇒ 回滚不了也照样往下(P0 照推)
            logger.error(
                f"arrival_router · 代卖失败后回滚也失败 · {type(e2).__name__}: {e2!s:.100}"
            )
        err = f"{type(e).__name__}: {e!s:.160}"
        logger.error(
            f"arrival_router · #{r.get('arrival_id')} {r.get('code')} 卖出腿代卖失败 · {err}"
        )
        k = _note_auto_sell_failure(r, err, n)
        _df.flush_cash_alarms()  # 回滚之后再发现金流水 P0(评审 #9)
        return {
            "status": "failed",
            "fail_n": k,
            "note": f"机器代卖失败({type(e).__name__} · 第 {k} 次)· 未成交 · 每拍重试到成功或收盘 · 请执行官补判",
        }
    if res.get("status") == "skipped":
        return None
    if res.get("fill"):
        try:
            _df.finish_fills([res["fill"]])
        except Exception as e:  # noqa: BLE001 · 成交事实已落库 · 钩子失败只记
            logger.warning(f"arrival_router · 代卖成交钩子失败 · {type(e).__name__}: {e!s:.100}")
    if res.get("withdrew_remainder") and str(res.get("status") or "") in _AUTO_SELL_SOLD:
        emit_auto_sell_withdrew(r, res)
    return res


#: 低项 M2b:机器代卖撤掉的挂单有余量(撤的股数 > 这次代卖用掉的)⇒ 叫醒执行官的事件族(作战台事件流 · 标题带 ‼️ 即唤醒)
AUTO_SELL_WITHDREW_KEY_PREFIX = "auto_sell_withdrew"


def auto_sell_withdrew_payload(r: dict[str, Any], res: dict[str, Any]) -> Any:
    """`auto_sell_withdrew` 事件卡(纯函数):哪只 · 哪张单被撤 · 余多少股现在没有挂单 · 原限价 · 机器不重挂."""
    from src.feishu.cards import CardPayload

    rem = res.get("withdrew_remainder") or {}
    orders = [o for o in (rem.get("orders") or []) if isinstance(o, dict)]
    code = str(r.get("code") or "")
    desc = " / ".join(
        f"#{str(o.get('did') or '')[:8]} {float(o.get('shares') or 0):,.0f} 股 @{float(o.get('limit') or 0):g}"
        + ("(硬条款单)" if o.get("hard_clause") else "")
        for o in orders
    )
    sh = int(rem.get("shares") or 0)
    return CardPayload(
        template="H",
        urgency="urgent",
        title=f"‼️ auto_sell_withdrew · {code} · 机器代卖撤了挂单 · 余 {sh:,} 股现在没有挂单"[:200],
        info_lines=[
            f"到价 #{r.get('arrival_id')} 向下保护腿没裁 ⇒ 机器照腿代卖 {int(float(res.get('shares') or 0)):,} 股"
            f"({res.get('status')})· 为了让路先撤了到不了价的挂单:{desc or '—'}",
            f"余 {sh:,} 股现在没有任何挂单(原限价 "
            + " / ".join(f"{float(o.get('limit') or 0):g}" for o in orders)
            + ")· 机器不自己重挂(重挂是判断)",
            "要做:执行官决定这几股要不要重挂(重挂 = 新发一张卖出指令)· 不挂也写一句为什么",
        ],
        guidance=["低项 M2b(DEC-334 L1 · 向下保护腿优先于到不了价的挂单 · 撤单余量不自动重挂)"],
        project_action_block="‼️ auto_sell_withdrew(机器代卖撤单余量 · 叫醒执行官)",
        priority="urgent",
    )


def emit_auto_sell_withdrew(r: dict[str, Any], res: dict[str, Any]) -> None:
    """落一行 alert_history(`deferred_ai` · 不推飞书 · 作战台事件流按标题 ‼️ 唤醒执行官 · 代卖事务提交之后调)· 写不进只日志."""
    try:
        from src.feishu.alerts import _persist_alert_attempt

        _persist_alert_attempt(
            auto_sell_withdrew_payload(r, res),
            f"{AUTO_SELL_WITHDREW_KEY_PREFIX}:{r.get('arrival_id')}",
            "deferred_ai",
            None,
        )
    except Exception as e:  # noqa: BLE001 · 事件写不进不影响已落的代卖(P0 卡里也印了余量)
        logger.error(
            f"arrival_router · auto_sell_withdrew 事件没落上 · {type(e).__name__}: {e!s:.120}"
        )


#: 代卖重核扫描最短间隔(秒 · 每 15 秒的超时扫描里顺带跑 ⇒ 限成每分钟一次取价)
RETRY_MIN_GAP_S = 50
_RETRY_LAST: dict[str, float] = {}
#: 卖出腿超时之后还要再核的到价行:当日 · 卖出侧 · 已超时 · 没有代卖终态(在途占满 / 失败 / 认领后进程没跑完)
_SQL_RETRY_SELLS = (
    "SELECT * FROM desk_arrival_pending WHERE trade_date = %s AND side = 'sell' AND status = 'timeout_pushed' "
    "AND decision_id IS NULL AND (facts->'auto_sell' IS NULL OR facts->'auto_sell'->>'status' = 'inflight') "
    # 复评 11-12 #1:执行官事后裁了「暂不卖」(带读数)的行不再由重核直接代卖 —— 改走「暂不卖 5 分钟后仍在线下再交」那条路
    "AND COALESCE(verdict, '') <> 'hold' "
    "ORDER BY arrival_id"
)


# rule:arrival.ai_first
def retry_unruled_sells(
    now: datetime | None = None, *, send: Any = None, quote_fn: Any = None, force: bool = False
) -> dict[str, int]:
    """代卖补偿 / 重核扫描(评审 11-12 #1 #3 · 0-LLM)· 每拍(限每分钟一次)扫没有代卖终态的已超时卖出腿再代卖一次.

    - 上一次被可成交在途卖单占满(`inflight`):向下的腿价回到触发价之上 ⇒ 记 `cleared`(腿条件消失 · 不再碰);否则再核
      (在途成交 / 撤了 ⇒ 这一次就能卖)。
    - 认领后代卖抛异常 / 进程被杀(到价行没有 `auto_sell`)⇒ 重试;连续失败只在第一次推 P0(之后只更新计数)。
    - 15:00 之后 ⇒ `auto_sell_unruled` 记 `after_close` 终态。状态变成真代卖(成交 / 挂着 / 指令已落)⇒ 推一张结果卡。
    幂等:`auto_sell_unruled` 的幂等键照旧防重复下单。
    """
    import time as _time

    from src.core.exec_era import auto_fill_on
    from src.db import desk_fill as _df
    from src.db.pool import db_session

    n = now or now_cn()
    out = {"rows": 0, "sold": 0, "cleared": 0, "failed": 0}
    if not auto_fill_on(n.astimezone(now_cn().tzinfo).date()):
        return out
    mono = _time.monotonic()
    if not force and mono - _RETRY_LAST.get("t", -1e9) < RETRY_MIN_GAP_S:
        return out
    _RETRY_LAST["t"] = mono
    mono0 = mono
    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_RETRY_SELLS, (n.date(),))
            rows = [dict(r) for r in cur.fetchall()]
        conn.commit()
        if not rows:
            return out
        out["rows"] = len(rows)
        codes = sorted({str(r["code"]) for r in rows})
        try:
            qmap = (quote_fn or _df.default_quotes)(codes) or {}
        except Exception as e:  # noqa: BLE001 · 这一拍没价 ⇒ 下一拍再核
            logger.warning(f"arrival_router · 代卖重核取价失败 · {type(e).__name__}: {e!s:.100}")
            return out

        def _qf(cs: list[str]) -> dict[str, dict[str, Any]]:
            return {c: qmap[c] for c in cs if c in qmap}

        for r in rows:
            aid = int(r["arrival_id"])
            prev = (r.get("facts") or {}).get("auto_sell") or {}
            try:
                if str(prev.get("status") or "") == "inflight" or (r.get("facts") or {}).get(
                    "auto_sell_fail"
                ):
                    direction, line = _df.leg_trigger(conn, r)
                    _q = qmap.get(str(r["code"])) or {}
                    # 低项 M7:报价不新鲜 ⇒ 不拿它判「腿条件消失」(交给代卖那一步按读不到价处理)
                    px = _num(_q.get("price")) if _df.quote_stale_reason(_q, n) is None else None
                    gone = (
                        line is not None
                        and px is not None
                        and (
                            (direction == "down" and px > line + 0.005)
                            or (direction == "up" and px < line - 0.005)
                        )
                    )
                    if gone and line is not None and px is not None:
                        conn.execute(
                            "UPDATE desk_arrival_pending SET facts = COALESCE(facts, '{}'::jsonb) || "
                            "jsonb_build_object('auto_sell', COALESCE(facts->'auto_sell', '{}'::jsonb) || "
                            "jsonb_build_object('status', 'cleared', 'note', %s::text, 'at', %s::text)) "
                            "WHERE arrival_id = %s",
                            (
                                f"价 {px:g} {'回到触发价' if direction == 'down' else '退回目标价'} {line:g}"
                                f"{'之上' if direction == 'down' else '之下'} · 腿条件消失 · 不再代卖",
                                n.isoformat(timespec="seconds"),
                                aid,
                            ),
                        )
                        conn.commit()
                        out["cleared"] += 1
                        continue
            except Exception as e:  # noqa: BLE001
                conn.rollback()
                logger.warning(
                    f"arrival_router · #{aid} 代卖重核读线失败 · {type(e).__name__}: {e!s:.100}"
                )
            res = _unruled_auto_sell(conn, r, _row_now(n, mono0), quote_fn=_qf)
            if res is None:
                continue
            st = str(res.get("status") or "")
            if st == "failed":
                out["failed"] += 1
                if int(res.get("fail_n") or 1) > 1:
                    continue  # 连续失败:P0 只在第一次推(之后只更新到价行上的计数)
            elif st not in ("filled", "resting", "error", "after_close"):
                continue  # 仍被占满 / 已幂等 ⇒ 不再推卡
            out["sold"] += 1 if st in ("filled", "resting", "error") else 0
            meta = r.get("card") or {}
            card = meta.get("card") or {}
            try:
                send(
                    auto_sell_card(r, card, f"⏱ 到价 #{aid} 代卖重核({n:%H:%M})", res),
                    f"{UNRULED_SELL_KEY_PREFIX}:{aid}:{st}",
                )
            except Exception as e:  # noqa: BLE001 · 推卡失败不影响已落的代卖
                logger.error(
                    f"arrival_router · #{aid} 代卖重核结果卡推送失败 · {type(e).__name__}: {e!s:.100}"
                )
    return out


def _mono() -> float:
    import time as _time

    return _time.monotonic()


def _row_now(n: datetime, mono0: float) -> datetime:
    """一次扫描里处理这一张时的时刻 = 扫描起点 + 已过去的秒数(复评三:连续处理多张、越过 15:00 的后几张按各自时刻判收盘)."""
    return n + timedelta(seconds=max(0.0, _mono() - mono0))


#: 超时认领(2026-10-26 竞态修):只认领仍未裁的行 · 认领到才推卡 · 认领后立刻提交(推卡期间不锁行)
_SQL_CLAIM_TIMEOUT = (
    "UPDATE desk_arrival_pending SET status = 'timeout_pushed', pushed_at = now() "
    "WHERE arrival_id = %s AND status IN ('awaiting_ai','watching') RETURNING arrival_id"
)


# rule:arrival.ai_first
# rule:desk.price_rail
def push_timeouts(now: datetime | None = None, *, send: Any = None) -> dict[str, int]:
    """超时扫描(0-LLM job 每 15 秒)· 到期未裁定 ⇒ 卖出腿机器照腿代卖 + P0 卡;买入侧遗留行 ⇒ 到价信息卡(不成交)· 返计数.

    DEC-287 D-5:「看」过的行 `deadline_at` 已延到 `watch_until`,到期同样走这里(只推一次 · 卡头写看窗到期);
    同一轮到期:卖出腿先,其余按 arrival_id(DEC-338 起不再按清单名次)。
    🔴 2026-10-26(11:13 #27 688506 实证):**先认领(`_SQL_CLAIM_TIMEOUT` · 只认领仍未裁的行)并提交,再推卡** ——
    原写法先推后标、推卡期间还锁着行,执行官 11:13:40 的「买」裁定在推卡窗口里被盖成 timeout_pushed,
    兜底卡还印「到 11:13 仍无裁定」。认领不到(执行官已裁)⇒ 这一行不推。
    """
    from src.db.pool import db_session

    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    n = now or now_cn()
    mono0 = _mono()
    pushed = 0
    with db_session() as conn:
        rows = due_timeouts(conn, n)
        # 同一轮到期:卖出腿先(机器照腿代卖不等别的行 · 2026-11-16 B 路评审小收口 4)· 其余按 arrival_id
        rows.sort(key=lambda r: (str(r.get("side") or "") != "sell", int(r.get("arrival_id") or 0)))
        conn.commit()  # 释放 due_timeouts 的行锁 · 每行下面各自认领
        for r in rows:
            claimed = conn.execute(_SQL_CLAIM_TIMEOUT, (r["arrival_id"],)).fetchone()
            conn.commit()
            if not claimed:
                logger.info(f"arrival_router · #{r['arrival_id']} 到期时执行官已裁 ⇒ 不推兜底卡")
                continue
            meta = r.get("card") or {}
            card = meta.get("card") or {}
            key = str(
                meta.get("alert_key") or f"trigger_exec:{r['code']}:timeout:{r['arrival_id']}"
            )
            try:
                title_prefix, head_line = _timeout_header(r)
                if str(r.get("side") or "") == "sell":
                    # 🔴 2026-11-12用户拍板(改 DEC-332 §5.2 ②):卖出腿没裁 ⇒ 机器照腿代卖(同一判据同一记账 · 幂等)·
                    #    P0 卡标题说清结果;自评「缺席 / 超时」组照旧按 timeout_pushed ∧ side=sell 记(到价行 decision_id 不填)
                    sold = _unruled_auto_sell(conn, r, _row_now(n, mono0))
                    status = str(
                        send(
                            auto_sell_card(r, card, head_line, sold)
                            if sold is not None
                            else unruled_sell_card(r, card, head_line),
                            f"{UNRULED_SELL_KEY_PREFIX}:{r['arrival_id']}",
                        )
                    )
                    pushed += 1
                    logger.warning(
                        f"arrival_router · #{r['arrival_id']} {r['code']} 卖出腿到价执行官未裁 ⇒ "
                        f"{(sold or {}).get('status') or '未成交(旧纪元)'} · P0 卡 · {status}"
                    )
                    continue
                # 🔴 DEC-338:买入侧的待判行(旧腿遗留)到期 ⇒ 不推执行卡 · 不成交 · 推一张到价信息卡
                p = payload_from_dict(
                    _with_header(
                        not_directive_base(
                            card,
                            side="buy",
                            guidance=[
                                "买入腿到价不再交执行官、不再成交(DEC-338)",
                                "要买由执行官按此刻盘面下 desk_entry 指令",
                            ],
                            strip_title=True,
                        ),
                        title_prefix=title_prefix + BUY_ARRIVAL_INFO_PREFIX,
                        lines=[head_line.split(" · ")[0] + " · 买入侧到期 · 未成交(不是指令)"],
                    )
                )
                status = str(send(p, key))
            except Exception as e:  # noqa: BLE001
                status = f"failed:{type(e).__name__}"
                logger.error(f"arrival_router · 超时直推失败 #{r['arrival_id']} · {e!s:.160}")
            pushed += 1
            logger.warning(f"arrival_router · #{r['arrival_id']} {r['code']} 超时直推 · {status}")
        conn.commit()
    out: dict[str, int] = {"due": len(rows), "pushed": pushed}
    try:
        rh = rehand_held_protects(n, gap_min=WATCH_MAX_MIN, window_s=AI_TIMEOUT_S)
        if rh.get("rehanded"):
            out["rehanded"] = int(rh["rehanded"])
    except Exception as e:  # noqa: BLE001 · 再交失败不拖垮超时兜底(下一分钟再扫)
        logger.error(f"arrival_router · 暂不卖再交扫描失败 · {type(e).__name__}: {e!s:.120}")
    # 🔴 评审 11-12 #1 #3:被可成交在途卖单占满的 / 认领后代卖失败的 ⇒ 每拍重核重试(限每分钟一次)
    try:
        rt = retry_unruled_sells(n, send=send)
        if rt.get("sold") or rt.get("cleared"):
            out["retried_sold"] = int(rt.get("sold") or 0)
    except Exception as e:  # noqa: BLE001 · 重核失败不拖垮超时兜底
        logger.error(f"arrival_router · 代卖重核扫描失败 · {type(e).__name__}: {e!s:.120}")
    return out


REHAND_KEY = "rehanded_to"
#: 再交扫描最短间隔(秒 · 每 15 秒的超时扫描里顺带跑 ⇒ 限成每分钟一次取价)
REHAND_MIN_GAP_S = 50
_REHAND_LAST: dict[str, float] = {}
_SQL_HELD_PROTECTS = (
    "SELECT * FROM desk_arrival_pending WHERE trade_date = %s AND side = 'sell' AND leg_kind = 'protect' "
    "AND verdict = 'hold' AND verdict_at <= %s "
    "AND NOT (COALESCE(facts, '{}'::jsonb) ?| array['rehanded_to', 'rehand_stop']) "
    # 复评 11-12 #1:超时后代卖被在途卖单占满(`inflight`)/ 失败、执行官事后补裁暂不卖的,同样按再交规则交回;真卖了的不交
    "AND COALESCE(facts->'auto_sell'->>'status', '') NOT IN ('filled', 'resting', 'error') "
    "ORDER BY arrival_id"
)


# rule:desk.two_stage_window
def protect_line(conn: Any, r: dict[str, Any]) -> float | None:
    """这条保护腿的向下触发价(扳机台账 `trigger_type='below'` 的 value · 或预案腿 `price <|<= x` 条件)· 向上的腿 / 认不出 ⇒ None."""
    tid = r.get("trigger_id")
    with conn.cursor(row_factory=dict_row) as cur:
        if tid is not None:
            cur.execute(
                "SELECT trigger_type, value, stop_price FROM trigger_ledger WHERE trigger_id = %s",
                (int(tid),),
            )
            t = cur.fetchone()
            if t:
                if str(t.get("trigger_type") or "") != "below":
                    return None
                return _num(t.get("value")) or _num(t.get("stop_price"))
        if not r.get("plan_id"):
            return None
        cur.execute("SELECT legs FROM trade_plans WHERE plan_id = %s::uuid", (str(r["plan_id"]),))
        p = cur.fetchone()
    legs = (p or {}).get("legs")
    legs = json.loads(legs) if isinstance(legs, str) else legs
    for lg in legs if isinstance(legs, list) else []:
        if not isinstance(lg, dict) or str(lg.get("leg") or "") != str(r.get("leg") or ""):
            continue
        if str(lg.get("trigger_type") or "") == "below" and _num(lg.get("trigger_price")):
            return _num(lg.get("trigger_price"))
        _mc = lg.get("mechanical_checks")
        mc: dict[str, Any] = _mc if isinstance(_mc, dict) else {}
        for c in mc.get("all") or []:
            if (
                isinstance(c, dict)
                and str(c.get("metric") or "") == "price"
                and str(c.get("op") or "") in ("<", "<=")
            ):
                return _num(c.get("value"))
    return None


def rehand_line(r: dict[str, Any], px: float, line: float, *, window_s: int = 90) -> str:
    """再交那一行(纯函数):HH:MM 已裁暂不卖 · 理由 … · 现价 … 仍在线下(`window_s` = 第一段窗 · 调用方传)."""
    va = r.get("verdict_at")
    at = va.astimezone(now_cn().tzinfo).strftime("%H:%M") if isinstance(va, datetime) else "—"
    why = str(r.get("verdict_reason") or "").strip()[:120] or "(没写)"
    return (
        f"🔁 再交:到价 #{r['arrival_id']} 你 {at} 已裁暂不卖 · 理由「{why}」· 现价 {px:g} 仍在线下(触发价 {line:g})"
        f" ⇒ 再交一次(2026-11-12用户拍板 · 每次暂不卖都要重新给读数 · {window_s} 秒没裁 ⇒ 机器照腿代卖)"
    )


# rule:desk.two_stage_window
def rehand_held_protects(
    now: datetime | None = None,
    *,
    gap_min: int,
    window_s: int,
    quote_fn: Any = None,
    force: bool = False,
) -> dict[str, int]:
    """向下保护腿裁「暂不卖」过 `gap_min` 分钟仍在线下 ⇒ 再交执行官一次(0-LLM · 不产新判断 · 只是再问一次).

    由 `push_timeouts` 每拍末尾调(两段窗常量由它传入 · 规则登记表的执行点在那里);只在直接成交期的连续竞价段跑;
    没持仓了 ⇒ 记 `rehand_stop` 不再看;价回到线上 ⇒ 这一拍不交(之后再跌破照交)。
    """
    import time as _time

    from src.core.exec_era import auto_fill_on
    from src.db import desk_fill as _df
    from src.db.pool import db_session

    n = now or now_cn()
    out = {"held": 0, "rehanded": 0, "above": 0}
    if (
        not auto_fill_on(n.astimezone(now_cn().tzinfo).date())
        or _df.session_phase(n) != "continuous"
    ):
        return out
    mono = _time.monotonic()
    if not force and mono - _REHAND_LAST.get("t", -1e9) < REHAND_MIN_GAP_S:
        return out
    _REHAND_LAST["t"] = mono
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_HELD_PROTECTS, (n.date(), n - timedelta(minutes=gap_min)))
            rows = [dict(r) for r in cur.fetchall()]
        conn.commit()
        if not rows:
            return out
        out["held"] = len(rows)
        codes = sorted({str(r["code"]) for r in rows})
        try:
            qmap = (quote_fn or _df.default_quotes)(codes) or {}
        except Exception as e:  # noqa: BLE001 · 取不到价 ⇒ 这一分钟不判(下一分钟再看 · 不替人判)
            logger.warning(
                f"arrival_router · 暂不卖再交取价失败({len(codes)} 只)· {type(e).__name__}: {e!s:.100}"
            )
            return out
        for r in rows:
            aid = int(r["arrival_id"])
            try:
                held = conn.execute(
                    "SELECT 1 AS x FROM holdings WHERE code = %s AND account_id = 'main' AND closed_at IS NULL "
                    "AND COALESCE(quantity_shares, 0) > 0",
                    (str(r["code"]),),
                ).fetchone()
                if not held:
                    conn.execute(
                        "UPDATE desk_arrival_pending SET facts = COALESCE(facts, '{}'::jsonb) || "
                        "jsonb_build_object('rehand_stop', %s::text) WHERE arrival_id = %s",
                        (f"{n:%H:%M} 没有持仓了 ⇒ 不再交", aid),
                    )
                    conn.commit()
                    continue
                line = protect_line(conn, r)
                q = qmap.get(str(r["code"])) or {}
                px = _num(q.get("price"))
                if line is None:
                    # 向上的卖出档 / 认不出线 ⇒ 不再交(拍板只管向下的保护腿)
                    conn.execute(
                        "UPDATE desk_arrival_pending SET facts = COALESCE(facts, '{}'::jsonb) || "
                        "jsonb_build_object('rehand_stop', %s::text) WHERE arrival_id = %s",
                        ("不是向下的线(或认不出触发价)⇒ 不再交", aid),
                    )
                    conn.commit()
                    continue
                if px is None or px > line + 0.005:
                    out["above"] += 1 if px is not None else 0
                    continue
                meta = r.get("card") or {}
                new_id = defer_card(
                    payload_from_dict(meta.get("card") or {}),
                    str(meta.get("alert_key") or f"trigger_exec:{r['code']}:rehand:{aid}"),
                    path=str(r.get("path") or "intraday"),
                    code=str(r["code"]),
                    side="sell",
                    leg_kind="protect",
                    trigger_id=r.get("trigger_id"),
                    plan_id=str(r["plan_id"]) if r.get("plan_id") else None,
                    leg=r.get("leg"),
                    fired_price=px,
                    facts={
                        **{
                            k: v
                            for k, v in (r.get("facts") or {}).items()
                            if k not in ("first_verdict", "auto_sell", REHAND_KEY, "rehand_stop")
                        },
                        "rehand_of": aid,
                        "rehand_line": line,
                    },
                    now=n,
                    conn=conn,
                    extra_lines=[rehand_line(r, px, line, window_s=window_s)],
                )
                if new_id is None:
                    conn.rollback()
                    continue
                conn.execute(
                    "UPDATE desk_arrival_pending SET facts = COALESCE(facts, '{}'::jsonb) || "
                    "jsonb_build_object(%s::text, %s::bigint) WHERE arrival_id = %s",
                    (REHAND_KEY, new_id, aid),
                )
                conn.commit()
                out["rehanded"] += 1
                logger.warning(
                    f"arrival_router · #{aid} {r['code']} 暂不卖 {gap_min} 分钟后现价 {px:g} ≤ 线 {line:g} ⇒ 再交 #{new_id}"
                )
            except Exception as e:  # noqa: BLE001 · 一行出错不拖垮其余
                conn.rollback()
                logger.error(
                    f"arrival_router · #{aid} 暂不卖再交失败 · {type(e).__name__}: {e!s:.120}"
                )
    return out


def get_arrival(conn: Any, arrival_id: int) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM desk_arrival_pending WHERE arrival_id = %s", (arrival_id,))
        row = cur.fetchone()
    return dict(row) if row else None


# rule:desk.two_stage_window
def verdict_card(
    arrival: dict[str, Any],
    *,
    verdict: str,
    by: str,
    reason: str,
    playbook_ref: str | None,
    quick_line: str | None,
    decision_id: str | None,
    late: bool,
) -> Any:
    """执行官裁定卡 = 原执行卡(机械到价事实)+ 卡头裁定行(只推这一张 · DEC-172 教训)."""
    card = (arrival.get("card") or {}).get("card") or {}
    label = VERDICT_LABELS.get(verdict, verdict)
    if verdict == "watch" and arrival.get("watch_until") is not None:
        wu = arrival["watch_until"]
        label = f"👀 执行官:看到 {wu.strftime('%H:%M') if isinstance(wu, datetime) else wu}"
    head = [
        f"{label} · {reason}"[:300],
        f"剧本条款:{playbook_ref or '—'} · 场次 {by}"
        + (f" · 指令决策 {str(decision_id)[:8]}" if decision_id else ""),
    ]
    if quick_line:
        head.append(quick_line)
    if late:
        from src.core.exec_era import auto_fill_on

        head.append(
            f"⚠️ 超时后补判(到价 {AI_TIMEOUT_S} 秒 / 看窗到期没裁时已推到价提示 · 那张不是指令)"
            if auto_fill_on(now_cn().date())
            else f"⚠️ 超时后补判(原执行卡已于 {AI_TIMEOUT_S} 秒兜底直推)"
        )
    if verdict == "hold" and late and arrival.get("side") == "sell":
        # 复评 11-12 #1:超时后才裁的「暂不卖」⇒ 机器不再直接代卖;向下保护腿之后按再交规则交回(暂不卖 5 分钟后价仍在线下 ⇒ 再交一次)
        head.append(
            "🔁 晚裁暂不卖已收:机器不再直接代卖这次到价 · 之后按再交规则交回"
            f"(暂不卖 {WATCH_MAX_MIN} 分钟后现价仍 ≤ 触发价 ⇒ 再交一次 · 每次暂不卖都要新读数)"
        )
    title_prefix = f"{label}{LATE_TITLE_MARK if late else ''} · "
    return payload_from_dict(_with_header(card, title_prefix=title_prefix, lines=head))


def defer_row(
    *,
    path: str,
    code: str,
    name: str,
    lines: list[str],
    action_on_fire: str | None,
    origin: str | None = None,
    armed_by: str | None = None,
    role: str | None = None,
    trigger_id: int | None = None,
    plan_id: str | None = None,
    leg: str | None = None,
    fired_price: float | None = None,
    tier: str | None = None,
    arm_side: str | None = None,
) -> tuple[str, int | None]:
    """汇总卡(09:26 卡二 / 14:48 卡三)里的一行到价:按同一张路由表判 ⇒ 卖出腿建一张单腿执行卡待判.

    返 ('direct', None) = 原行照旧留在汇总卡里;('deferred', id) = 汇总卡这一行改写成「已交执行官」(调用方做),
    单腿卡等裁定或 90 秒兜底直推。写待判失败 ⇒ ('direct', None)(不许丢卡)。
    🔴 W4d 回修 F2(评审 P9):买入腿(夜里武装的旧腿 · 观察档)在这条路径同样**不写待判行、不叫醒执行官** ——
    返 ('info', None):原行照旧留在汇总卡里当信息(执行官对买入腿既不能看 / 放弃,也放不过到价号)。
    """
    from src.db.desk_floors import route_switch
    from src.feishu.cards import CardPayload

    route, side, leg_kind = leg_route(
        action_on_fire=action_on_fire,
        armed_by=armed_by,
        origin=origin,
        role=role,
        leg=leg,
        ai_first_enabled=route_switch("ai_first"),
        tier=tier,
        arm_side=arm_side,
    )
    if side == "buy":
        return "info", None
    if route != "ai_first":
        return "direct", None
    label = "竞价 09:26" if path == "auction" else ("尾盘 14:48" if path == "close" else path)
    payload = CardPayload(
        template="H",
        urgency="urgent",
        title=f"⚡ 执行卡 · {label} · {'买入' if side == 'buy' else '卖出'} {name}({code})"[:200],
        info_lines=[str(x) for x in lines if str(x).strip()] or [f"{code} 到价"],
        guidance=[
            "机械核对全过 · 武装时已沉淀完整分析 · 到价先交执行官裁(DEC-332 · 卖出腿执行官没裁 ⇒ 机器照腿代卖 · DEC-334)",
            "执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332) · 你不用下单、不用回报;要提意见在作战台说",
        ],
        project_action_block="⚡ 执行卡(汇总卡单腿 · DEC-283 R9 先交执行官)",
        priority="urgent",
    )
    _handled: dict[str, Any] = {}
    aid = defer_card(
        payload,
        f"trigger_exec:{code}:{path}:{trigger_id or plan_id or leg}",
        path=path,
        code=code,
        side=side,
        leg_kind=leg_kind,
        trigger_id=trigger_id,
        plan_id=plan_id,
        leg=leg,
        fired_price=fired_price,
        facts={"summary_card": path},
        handled_out=_handled,
    )
    if _handled.get("handled_by") is not None:
        return "handled", int(_handled["handled_by"])
    return ("deferred", aid) if aid is not None else ("direct", None)


def routed_row_text(route: str, code: str, name: str, aid: int | None, fallback: str) -> str:
    """`defer_row` 结果 ⇒ 汇总卡这一行(交执行官 · 已由 #x 处理 · 原行)."""
    if route == "handled" and aid is not None:
        return handled_line(code, name, aid)
    return deferred_row_text(code, name, aid) if aid is not None else fallback


# rule:desk.two_stage_window
def deferred_row_text(code: str, name: str, arrival_id: int) -> str:
    from src.core.exec_era import auto_fill_on

    if auto_fill_on(now_cn().date()):  # R4(#1218):直接成交期没有「机器单推执行卡」
        return (
            f"⏳【交执行官】{code} {name} · 到价已交执行官裁定 #{arrival_id}"
            f"({AI_TIMEOUT_S} 秒内无裁定 ⇒ 买入腿不成交 · 卖出腿机器照腿代卖 · DEC-332)"
        )
    return (
        f"⏳【交执行官】{code} {name} · 到价已交执行官裁定 #{arrival_id}"
        f"({AI_TIMEOUT_S} 秒内无裁定 ⇒ 机器单推执行卡 · DEC-283 R9)"
    )


__all__ = [
    "AI_TIMEOUT_S",
    "ARRIVAL_RULABLE_STATUSES",
    "DEFER_KEY_PREFIX",
    "RESOLVE_STATUS_SQL",
    "RETIRED_VERDICTS",
    "DEFER_TITLE_PREFIX",
    "TIMEOUT_TITLE_PREFIX",
    "VERDICT_KEY_PREFIX",
    "LATE_TITLE_MARK",
    "VERDICT_LABELS",
    "WATCH_MAX_MIN",
    "WATCH_MAX_MIN_TIMED_CLAUSE",
    "WATCH_TIMEOUT_TITLE_PREFIX",
    "defer_card",
    "defer_row",
    "deferred_row_text",
    "due_timeouts",
    "exit_role",
    "get_arrival",
    "handled_by_sell_today",
    "handled_line",
    "leg_route",
    "payload_from_dict",
    "payload_to_dict",
    "push_timeouts",
    "routed_row_text",
    "route_card",
    "verdict_card",
]
