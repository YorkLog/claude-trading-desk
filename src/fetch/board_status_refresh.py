"""行动面状态刷新(0-LLM · PLAN-2026-09-08 B1-5 · 治「静态快照不自知过期」).

## 它治什么

早上的「今日作战面」卡(哨兵 07:30 收工后约 07:50 · 原「卡一 08:50」)是一张**静态**飞书卡。09:30 扳机 fire、
或持仓 guard 被击穿之后,**板上那一行仍然写着 `armed`** —— 而卡片一旦推出去就不能改。

🔑 病根不是「卡片改不了」,是**这张板不知道自己会过期**:
   它没有失效戳、没有失效条件、也没有任何东西在状态真的变了之后说一声。
   与本批其余几处同一台机器 ——「缺失被渲染成了正常」,这里是
   **「一个过期的状态被渲染成了当前状态」**。

## 治法(为什么是「重推变更行」而不是别的)

| 候选 | 为什么不选 |
|---|---|
| 只在卡上印「截至 08:50」 | 读的人知道它旧了,但**不知道现在是什么** —— 把问题从系统挪给了人(载体档位 4) |
| 每 5 分钟重推整张板 | 一天 60 张重复卡 ⇒ 训练人忽略这个信道(v7.1 违规 #3 的反面:不是按数量截断,是**别造噪声**) |
| **只在状态真的变了时,推变更的那几行** ✅ | 有变才响 · 响的内容就是差异本身 · 无变化零推送 |

## 纪律(红线 8 / DEC-171)

本 job **永不产生判断、永不下单、不写终态**:它只读 `trigger_ledger` 与 `trade_plans`
的既有状态,与上一次快照比对,把**差异**渲染成一行。
判断在夜庭,执行在用户,状态转移由扳机自己写 —— 本 job 一个字都不加。

⚠️ 与扳机自己的执行卡**不重复**:`_dispatch_fired` 推的是「这一腿 fire 了,去下单」;
   本 job 答的是「**今早那张板现在还有哪几行是真的**」。前者是事件,后者是板面的有效性。
"""

from __future__ import annotations

import json
from datetime import date as date_type
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 快照落地目录(与兜底卡回执同目录 · 测试可 monkeypatch 隔离)
_SNAPSHOT_DIR = Path("var/outputs")

#: 今日板面涉及的腿 —— 只看**今天还在台账上**的那些(过期腿不属于今天这张板)
#
# 🔑 **持仓保护腿(guard)不需要单独查**:它就住在这张表里(`armed_by='position_guard'`
#    ∧ `trigger_type='below'`)。板上的「预案腿」与「保护腿」是同一族对象的两种 armer,
#    分开查会造出第二套口径 —— 而口径分裂正是本批要治的第三台机器。
_SQL_LEGS = """
SELECT trigger_id, code, status, tier, armed_by, action_on_fire, arm_side, fired_at,
       value, mechanical_checks
FROM trigger_ledger
WHERE status IN ('armed', 'pending_arm', 'fired', 'disarmed', 'expired')
  AND (fired_at::date = %(d)s OR status IN ('armed', 'pending_arm'))
ORDER BY code, trigger_id
"""

_PX_SEP = "|@"
#: 快照格式标记 —— 摘要加了价位段之后,旧格式快照与新摘要逐行都「不同」;
#: 读到别的格式(盘中重启跨版本)⇒ 按首轮处理(本轮不推),不推一张全量假变更卡
_SNAPSHOT_FMT = "v2-sell-px"
#: R1 浮盈保护腿价位段的跟踪标记(DEC-278 ④)· 两端都带它 ⇒ 只是机械上移,不出「改价」行
_TRAIL_MARK = "^"
_FMT_KEY = "__fmt__"


def _snapshot_path(d: date_type) -> Path:
    return _SNAPSHOT_DIR / f"board_status-{d:%Y%m%d}.json"


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _sell_px_segment(r: dict[str, Any]) -> str:
    """卖腿价位段 `43.78` / 兑现腿 `43.78/44.00`(触发 / 目标)· 买腿或无价 ⇒ 空串."""
    if str(r.get("arm_side") or "") != "sell":
        return ""
    v = _num(r.get("value"))
    if v is None:
        return ""
    mc = r.get("mechanical_checks")
    es = mc.get("exit_structure") if isinstance(mc, dict) else None
    if isinstance(es, dict) and str(es.get("role") or "") == "profit_guard":
        # DEC-278 ④ R1:保护位盘中随高点只升不降(每 5 分钟可能上移一次)⇒ 带跟踪标记 `^`,
        #   新建时照常出一行带价位;之后的机械上移不当「改价」出行(否则上涨途中每轮一行)
        return f"{_PX_SEP}{v:.2f}{_TRAIL_MARK}"
    tgt = (
        _num(es.get("realize_target"))
        if isinstance(es, dict) and str(es.get("role") or "") == "realize"
        else None
    )
    return f"{_PX_SEP}{v:.2f}" + (f"/{tgt:.2f}" if tgt is not None else "")


def read_board_state(conn: Any, d: date_type) -> dict[str, str]:
    """当前板面状态摘要 · `{键: 状态字符串}`.

    键取 `leg:<trigger_id>` 与 `guard:<code>` 两族 —— **一个键 = 板上一行**。
    值只放**会改变板面读法**的那几个字段拼串,不放时间戳(时间戳会让每轮都「有变化」)。
    卖腿末尾带价位段(2026-10-09 ⑥(a) · 见 `_PX_SEP` 注释)。
    """
    out: dict[str, str] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LEGS, {"d": d})
        for r in cur.fetchall():
            # armer 决定这一行在板上叫什么 —— guard 腿印「保护」,其余印「腿」
            kind = "guard" if str(r["armed_by"]) == "position_guard" else "leg"
            # ⚠️ `action_on_fire` 是整段裁决原文(实测有 60+ 字的)—— 只取前 24 字进摘要:
            #    它进摘要是为了「动作换了没有」,不是为了在卡上重读一遍裁决。
            #    不截断的话一条变更行会变成一堵墙,而墙会让人不读(= 这条通道白建)。
            act = str(r["action_on_fire"] or "")[:24]
            out[f"{kind}:{r['trigger_id']}"] = (
                f"{r['code']}|{r['status']}|{r['tier']}|{r['arm_side']}|{act}"
                + _sell_px_segment(dict(r))
            )
    return out


def _split_px(s: str) -> tuple[str, str]:
    """摘要 → (五段主体, 价位段)· 无价位段 ⇒ 价位段空串."""
    if _PX_SEP in s:
        base, px = s.rsplit(_PX_SEP, 1)
        return base, px
    return s, ""


def _px_text(px: str) -> str:
    """价位段 → 人话 · 兑现腿「目标 44.00 · 到 43.78 即卖」· 其余「价位 34.12」."""
    if not px:
        return ""
    if px.endswith(_TRAIL_MARK):
        return f"浮盈保护位 {px[: -len(_TRAIL_MARK)]}(随盘中高点只升不降 · 以执行卡为准)"
    trig, _, tgt = px.partition("/")
    return f"目标 {tgt} · 到 {trig} 即卖" if tgt else f"价位 {trig}"


def _fmt_state(s: str) -> str:
    base, px = _split_px(s)
    return f"{base} · {_px_text(px)}" if px else base


def is_sell_px_change(a: str | None, b: str | None) -> bool:
    """同一条卖腿只有价位变了(五段主体相同)· 或新建了带价位的卖腿 —— 同花顺板块上都还是旧线."""
    if not b:
        return False
    bb, bp = _split_px(b)
    if a is None:
        return bool(bp)
    ab, ap = _split_px(a)
    return bool(bp) and ab == bb and ap != bp


def _is_trailing_raise(a: str, b: str) -> bool:
    """同一条 R1 浮盈保护腿只是价位跟踪上移(五段主体相同 · 两端价位段都带跟踪标记)."""
    ab, ap = _split_px(a)
    bb, bp = _split_px(b)
    return ab == bb and ap.endswith(_TRAIL_MARK) and bp.endswith(_TRAIL_MARK)


def is_fired_transition(a: str | None, b: str | None) -> bool:
    """`armed` / `pending_arm` → `fired`(值串第 2 段是 status)· 这一类每条都已有自己的卡."""
    if not a or not b:
        return False
    pa, pb = a.split("|"), b.split("|")
    return len(pa) > 1 and len(pb) > 1 and pa[1] in ("armed", "pending_arm") and pb[1] == "fired"


def diff_state(prev: dict[str, str], cur: dict[str, str], *, skip_fired: bool = False) -> list[str]:
    """两次快照的差异 → 人读的变更行.

    🔴 **首轮(无 prev)返空**:第一次跑没有可比的前值,把全部现状当成「变更」
       会在每天开盘第一轮推一张「什么都变了」的卡 —— 那是把缺位渲染成事件,
       与本批治的病同型(只是方向反过来)。

    `skip_fired=True`(DEC-275 ·用户2026-10-08 拍板(略)):`armed → fired` 不出行 ——
    10-08 全天 8 张卡 23 条变化里 22 条是这一类,每条都已由扳机推过自己的到价卡 / 执行卡
    (保护位退让型再到价按 `#340` 本就并入 18:20 日报);新增 / 离场 / 撤防 / 过期 / 否决 / 动作改写照出。
    """
    if not prev:
        return []
    lines: list[str] = []
    for k in sorted(set(prev) | set(cur)):
        a, b = prev.get(k), cur.get(k)
        if a == b:
            continue
        if skip_fired and is_fired_transition(a, b):
            continue
        kind_key, _, ident = k.partition(":")
        kind = "保护腿" if kind_key == "guard" else "预案腿"
        if a is not None and b is not None and _is_trailing_raise(a, b):
            continue  # DEC-278 ④ R1 保护位机械上移(只升不降)· 不当改价出行
        if a is not None and b is not None and is_sell_px_change(a, b):
            # 2026-10-09 ⑥(a):同一条卖腿只改了价位(两槽棘轮上抬止损 / 提前兑现)
            base, bp = _split_px(b)
            _, ap = _split_px(a)
            lines.append(
                f"💲 卖腿改价 {kind} `{ident}` · {base} · {_px_text(ap)} → **{_px_text(bp)}**"
            )
        elif a is None:
            lines.append(f"➕ 新增 {kind} `{ident}` · {_fmt_state(b or '')}")
        elif b is None:
            lines.append(f"➖ 离场 {kind} `{ident}` · 原 {_fmt_state(a)}")
        else:
            lines.append(f"🔄 {kind} `{ident}` · {_fmt_state(a)} → **{_fmt_state(b)}**")
    return lines


def _load_prev(d: date_type) -> dict[str, str]:
    p = _snapshot_path(d)
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        raw = raw if isinstance(raw, dict) else {}
        if raw.get(_FMT_KEY) != _SNAPSHOT_FMT:
            # 别的格式(盘中跨版本重启)⇒ 逐行都会「不同」⇒ 按首轮处理(本轮不推),不推全量假变更卡
            logger.info(
                f"board_status_refresh · 快照格式 {raw.get(_FMT_KEY)!r} ≠ {_SNAPSHOT_FMT!r} ⇒ 按首轮处理(本轮不推)"
            )
            return {}
        return {str(k): str(v) for k, v in raw.items() if k != _FMT_KEY}
    except (OSError, ValueError) as e:
        # 读坏 ⇒ 当作首轮(返空 ⇒ 本轮不推),**不是**当作「全部都变了」
        logger.warning(
            f"board_status_refresh · 快照读坏(按首轮处理不推卡)· {type(e).__name__}: {e}"
        )
        return {}


def _save(d: date_type, state: dict[str, str]) -> None:
    _SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    _snapshot_path(d).write_text(
        json.dumps({_FMT_KEY: _SNAPSHOT_FMT, **state}, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )


def run_board_refresh(conn: Any, *, push: bool = True) -> dict[str, Any]:
    """比对本轮与上轮板面状态 · 有差异才推一张「行动面状态刷新」卡."""
    d = today_cn()
    cur_state = read_board_state(conn, d)
    prev = _load_prev(d)
    changes = diff_state(prev, cur_state, skip_fired=True)
    n_fired = (
        sum(1 for k in cur_state if is_fired_transition(prev.get(k), cur_state.get(k)))
        if prev
        else 0
    )
    _save(d, cur_state)  # 快照照旧全量存(下轮比对与事后回看都不丢)
    out: dict[str, Any] = {
        "keys": len(cur_state),
        "changes": len(changes),
        "fired_not_repushed": n_fired,
        "first_round": not prev,
        "pushed": False,
    }
    if n_fired:
        logger.info(
            f"board_status_refresh · {n_fired} 条 armed→fired 已各有到价 / 执行卡 · 不再重推(DEC-275)"
        )
    if not changes:
        return out
    # 2026-10-09 ⑥(a):本轮有卖腿新建 / 改价 ⇒ 卡面点明「同花顺板块价位未随之更新 · 以本卡为准」
    ths_stale = any(
        is_sell_px_change(prev.get(k), cur_state.get(k))
        for k in cur_state
        if prev.get(k) != cur_state.get(k)
    )
    out["ths_stale"] = ths_stale
    if not push:
        out["lines"] = changes
        return out
    try:
        from src.feishu.alerts import alert_board_status_refresh

        alert_board_status_refresh(changes, as_of=now_cn().strftime("%H:%M"), ths_stale=ths_stale)
        out["pushed"] = True
    except Exception as e:  # noqa: BLE001 · 推送失败不拖垮 job(快照已存,下轮继续比)
        logger.error(f"board_status_refresh · 推送失败 · {type(e).__name__}: {e!s:.140}")
        out["push_error"] = f"{type(e).__name__}"
    return out


@scheduled_job(
    trigger="cron",
    operation="board_status_refresh",
    trading_day_only=True,
    minute="*/5",
    hour="9-14",
    day_of_week="mon-fri",
)
def job_board_status_refresh(now: Any | None = None) -> dict[str, Any]:
    """09:00~14:55 每 5 分钟 · 板面状态有变才推(0-LLM · 不产判断不下单)."""
    _now = now or now_cn()
    if not (9 <= _now.hour <= 14):
        return {"skipped_reason": "outside-window"}
    with db_session() as conn:
        return run_board_refresh(conn)


__all__ = [
    "diff_state",
    "job_board_status_refresh",
    "read_board_state",
    "run_board_refresh",
]
