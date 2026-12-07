#!/usr/bin/env python
"""盘中作战台常驻会话的事件流(0-LLM · 只读 · DEC-279 盘中作战台合并 · 2026-10-11 用户拍板)

常驻会话(`endgame_plan_am` 上午场 / `endgame_plan` 下午场)用 Monitor 工具挂这个脚本:**stdout 每一行 = 一个事件 = 唤醒模型一次**。
脚本自己不做任何判断、不写库,只把三类东西变成事件行:

1. **卡**:`alert_history` 新行里与盘中执行相关的族(执行卡 / 到过未触发 / 研究锚位到价 / 行动面刷新 / 上限降级 / 竞价与尾盘扳机汇总 /
   未回报提醒 / 盘中事实卡〔DEC-275 起只在盘子与研究面有新事件时推 · 逐张唤醒〕)+ 其余族里标题带 ‼️ / 🚨 的卡。
2. **事件收件箱**:`event_inbox` 新行(持仓 / 预案票急动 · 涨停潮 · 政策加急 …)。
3. **钟点**:开盘 / 定点例行(10:00 上午场全套 · 13:05 下午场全套)/ 巡检(🔴 2026-11-09 C4:关键窗 09:30 ~ 10:30 · 14:30 ~ 15:00
   每 5 分钟,其余每 10 分钟 · `PATROL_HM`;每拍附机器算的「上一拍以来变了什么」+ 线强度 + 宽基 / 线 ETF 必填行 · `src/fetch/patrol_delta.py`)/ 收场。
4. **叫醒事件**(W2b · DEC-338 · 2026-11-23 · 名字照 W0-SPEC §1.8):`intraday_analysis` 里这几个写方的 `category='anomaly'` 新行 ——
   线事件(`line_pulse`:线起 / 成形 / 扩散 / 分歧 / 退 / 线状态变 / 持仓所在线状态变)· 票事件(`tactic_events`:龙头首封 / 炸板 / 回封 ·
   承接 · 弱转强 · 突破起步 · 尾盘确认 · 持仓放量破位 / 竞价不及)· 持仓与在途(`minute_watch`:持仓炸板 / 高开走弱 / 到剧本价位 /
   封单骤减 · 在途买单到价)· 定点(`auction_panorama`:竞价表 · 恐慌腿到点)· 研究票点火(`trigger_scan` 的 `research_ignition`)
   ⇒ 一行 `WAKE <事件> <对象> · <名> · <一句读数> · <答法> · <事件号> @时刻`;另 14:30 尾盘窗出逐条必答的一行、14:45 仍有未答的再叫一次、
   恐慌仓补仓 09:30 未答再叫一次;只进定时一页的不单独印(`PAGE digest HH:MM` 一页汇总)· 名单外的事件名打 `EVENT_UNLISTED` 并按必读印;
   下午场开场印上午场「收盘拍 · 交下一场」的那几条(`HANDOVER`)。**事件只叫醒、只带读数,不是指令**;不推飞书卡(载体收敛),只在这里唤醒执行官。
5. **指令成交状态**(DEC-332 · 2026-11-11 · 执行官直接成交期):`desk_directives.fill_status_at` 推进的行 ⇒
   `DIRECTIVE_FILLED #<did8> <码> 买|卖 N 股 @价`(挂单扫记成交)/ `DIRECTIVE_RESTING #<did8> <码> … 原因`(第一次挂着)/
   `DIRECTIVE_EXPIRED`(15:01 当日未成交)· 写口即时成交 / 即时挂着(`via=instant`)执行官回执里已看见 ⇒ 不唤醒;撤回不唤醒。
6. **宽基脉搏**(`#948` · 2026-10-16):`src/fetch/broad_pulse.py` 每分钟算国家队七只旗舰 ETF 5 分钟量能倍数 · 沪深300 分时拐点 ·
   护盘读数滚动,状态变了落 `intraday_analysis(task_id='broad_pulse', category='anomaly')` ⇒ 同一游标读成
   `BROAD_PULSE <态> · <一句> · broad#<id>`(大盘层面的资金动向 · 只印读数不进闸)。

同一轮轮询找到的事件一起打印(Monitor 把 200ms 内的行合成一次唤醒)⇒ 最多每 `--poll` 秒唤醒一次。
状态存 `var/desk/<YYYYMMDD>-<session>-events.json`:Monitor 30 分钟到期后模型用同一命令重挂,不重复报、不漏报
(定点例行钟点迟到也补发 —— 例行不许因为重挂空窗被跳过)。

🔴 2026-11-02 · Windows 上到期 / 重启后的旧进程不一定死:它在重挂空窗里读到事件,旧写法先存盘再打印,事件记成已读却写进没人收的管道,
新进程从存盘处接着读 ⇒ 这一批丢了。两道:① 先打印再存盘(写失败不推进度,旧进程随之退出);
② 跑满 `--max-run`(默认 29 分钟,赶在 Monitor 30 分钟到期前)自己退出并打 `STREAM_RENEW`,不留孤儿,模型见到就用同一命令重挂。

用法(常驻会话 spec 里写死,别改参数名):
    uv run python -u scripts/desk/desk_events.py --session am     # 上午场 · 到 11:31 打 SESSION_END 退出
    uv run python -u scripts/desk/desk_events.py --session pm     # 下午场 · 到 15:06 打 SESSION_END 退出
    uv run python -u scripts/desk/desk_events.py --session am --once   # 只轮询一次就退(自测)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

BJ = timezone(timedelta(hours=8))
STATE_DIR = _ROOT / "var" / "desk"

#: 逐张唤醒的卡族(alert_key 冒号前缀)· 其余族不唤醒(模型在钟点上按需读)
WAKE_FAMILIES: frozenset[str] = frozenset(
    {
        "trigger_exec",  # ⚡ 执行卡(买 / 卖 / R1 / 止损)
        "trigger_advisory",  # 📍 研究锚位到价(观察腿)
        "trigger_advisory_batch",
        "trigger_advisory_sell",  # 📍 保护位 / 兑现位到价(D.12 H1 · 键带 arm_side 后的卖侧族)
        "board_refresh",  # 行动面状态刷新(预案状态变化)
        "trigger_card2",  # 09:26 竞价扳机汇总
        "trigger_card3",  # 14:48 尾盘扳机汇总
        "unexec_exec_reminder",  # 尾盘窗前未回报提醒(🪦 DEC-332 起改 desk_unfilled_summary · 族名留给旧行)
        "desk_unfilled_summary",  # DEC-332 §5.5 · 14:35 当日挂单未成交汇总(执行官尾盘必答)
        "desk_unruled_sell",  # DEC-332 §5.2 · 卖出腿到价执行官未裁 · 未成交(P0 · 也叫醒执行官补判)
        "intraday_fact",
        # 🔴 DEC-283 R9 · 到价待执行官裁定(买入腿 / 向上兑现腿 · 90 秒内要给「买 / 等 / 放弃 / 暂不兑现」)
        "desk_arrival",
        # DEC-283 D4-4 → 🔴 DEC-288 ②(2026-10-14):影子做T 已停卡,机器信号只以读数进 PATROL 的 READINGS 行;
        #    族名留着(停卡前的旧行 / 若用户拍回推卡)—— 现在不会再有新行唤醒
        "shadow_t",
        # 🔴 2026-11-16 R1(`env.loss_gate`):市场亏钱闸**锁上**与**放开**两张机器卡都唤醒 —— 锁上 ⇒ 停新开与加仓、手里待下的单先别发;
        #    放开 ⇒ 被闸拦下的买入可以重新判(取代 DEC-303 M2 / M3 只叫「放」不叫「锁」· 盯盘报告 F17)
        "loss_gate_lock",
        "loss_gate_release",
        # 🔴 DEC-320 F(2026-10-30):停手线(当日 / 周)回到线内卡 ⇒ 唤醒(10-30 下午场 13:06 自己试算才发现已放开)
        "floor_release",
        # 2026-11-06:停手线放开后再次触及卡 ⇒ 唤醒(P0 卡同日只推一次 · 11-06 13:15 第三次越线无卡)
        "floor_recross",
    }
)
#: 永不唤醒的族(本会话自己推的卡 · 运维)· 🔴 DEC-283:执行官自产的裁定 / 指令 / 改档卡一律静音(防自唤醒)
MUTE_FAMILIES: frozenset[str] = frozenset(
    {
        "card",
        "shadow_t_regime",
        "research_dialogue",
        "trigger_reminder",
        "desk_verdict",
        "desk_directive",
        "desk_directive_t",  # DEC-288 ③ 做T 指令卡(本会话自产 · 防自唤醒)
        "desk_gear",
    }
)
URGENT_MARKS = ("‼️", "🚨")

#: 钟点表(北京 HH:MM, 标签)· ROUTINE_* 迟到也补发;其余错过 10 分钟就不补
TICKS: dict[str, list[tuple[str, str]]] = {
    "am": [
        ("09:15", "OPEN_AUCTION 集合竞价开始"),
        # 🔴 DEC-283:09:20 起不可撤单 ⇒ 竞价数据才可信;09:26 读 09:25:40 竞价全景出「开盘指令表」
        ("09:20", "AUCTION_LOCK 09:20 不可撤单 · 竞价读数开始可信(先判市场温度)"),
        ("09:25", "AUCTION_DONE 竞价撮合完成 · 09:25:40 竞价全景 / 09:26 竞价扳机随后出"),
        (
            "09:26",
            "ROUTINE_OPEN 盘前预期表:每只持仓与重点票逐只标 超预期 / 符合 / 不及预期;随后认线",
        ),
        ("09:31", "MARKET_OPEN 连续竞价开始 · 关键半小时"),
        ("10:00", "ROUTINE_AM 上午场定点例行(对照剧本盘点 · 读 09:55 就绪包 · 重活派后台子代理)"),
        ("11:25", "CLOSE_PREP 收场准备 · 写上午场纪要交下午场"),
    ],
    "pm": [
        ("12:45", "LUNCH_SCAN 午间消息核对(快讯 / 公告)"),
        ("13:00", "MARKET_OPEN 下午开盘"),
        # 🔴 DEC-283:下午场例行实测 31~39 分钟会压住 14:30 尾盘确认 ⇒ 前移到 13:05(重活派后台子代理)
        (
            "13:05",
            "ROUTINE_PM 下午场定点例行(对照剧本盘点 · 读 13:00 后最新读数 · 重活派后台子代理)",
        ),
        (
            "14:30",
            "ROUTINE_TAIL 尾盘窗:每只持仓答留 / 减 / 清并写明天的预期;当天提名而全天没给买点的票答放不放到明天;恐慌日宽基留给 14:40",
        ),
        ("14:45", "TAIL 尾盘 · 14:48 尾盘扳机"),
        ("14:57", "CLOSE_AUCTION 收盘集合竞价"),
        ("15:01", "CLOSE_PREP 收盘 · 写下午场纪要交夜链"),
    ],
}
PATROL_HM: dict[str, tuple[str, ...]] = {
    "am": (
        "09:35", "09:40", "09:45", "09:50", "09:55",
        "10:05", "10:10", "10:15", "10:20", "10:25", "10:30",
        "10:40", "10:50", "11:00", "11:10", "11:20",
    ),
    "pm": (
        "13:20", "13:30", "13:40", "13:50", "14:00", "14:10",
        "14:15", "14:20", "14:25",
        "14:35", "14:40", "14:50", "14:55",
    ),
}  # fmt: skip
for _s, _hms in PATROL_HM.items():
    _have = {hm for hm, _ in TICKS[_s]}
    TICKS[_s] = sorted([*TICKS[_s], *((hm, "PATROL") for hm in _hms if hm not in _have)])
SESSION_END = {"am": "11:31", "pm": "15:06"}


def tail_recall_hm() -> str:
    """尾盘窗再叫的时刻 = 写口机器记没答的同一刻(沿用已登记的 `desk_act.TAIL_CHECK_FROM` · 不另起常量 · 钟点表 14:45 那一拍)."""
    from src.db.desk_act import TAIL_CHECK_FROM

    return str(TAIL_CHECK_FROM)


#: 🔴 DEC-283 R9 · 有到价待裁定时的轮询秒数(先交 AI 的 90 秒窗口里要几十秒内醒 · 原 30 秒太慢)
FAST_POLL_SEC = 5
#: 跑满就自己退(轮询最长 30 秒 + uv 启动都留在 Monitor 30 分钟之内)
MAX_RUN_SEC = 1740
LATE_TICK_GRACE_MIN = 10


def now_bj() -> datetime:
    return datetime.now(BJ)


def _hm_today(hm: str, ref: datetime) -> datetime:
    h, m = (int(x) for x in hm.split(":"))
    return ref.replace(hour=h, minute=m, second=0, microsecond=0)


def _state_path(session: str, ref: datetime) -> Path:
    return STATE_DIR / f"{ref:%Y%m%d}-{session}-events.json"


def load_state(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 · 首次 / 坏文件 ⇒ 从现在起算
        return {}


def save_state(path: Path, st: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def card_wakes(alert_key: str, title: str) -> bool:
    """这张卡要不要唤醒模型 · 纯函数(测试钉它)."""
    fam = (alert_key or "").split(":", 1)[0]
    if fam in MUTE_FAMILIES:
        return False
    if fam in WAKE_FAMILIES:
        return True
    return any(m in (title or "") for m in URGENT_MARKS)


def due_ticks(session: str, now: datetime, done: list[str]) -> list[tuple[str, str]]:
    """到点且没发过的钟点 · 纯函数(测试钉它)· ROUTINE_* 迟到照补,其余超 10 分钟不补."""
    out: list[tuple[str, str]] = []
    for hm, label in TICKS[session]:
        if hm in done:
            continue
        t = _hm_today(hm, now)
        if now < t:
            continue
        if not label.startswith("ROUTINE") and now - t > timedelta(minutes=LATE_TICK_GRACE_MIN):
            done.append(hm)  # 过期巡检静默作废(不补 · 不再看)
            continue
        out.append((hm, label))
    return out


#: 🔴 DEC-283 S4 · 战术事件源(写方 `src/fetch/tactic_events.py` · 事件行 category='anomaly' · 摘要行 'summary' 不唤醒)
TACTIC_TASK_ID = "tactic_events"
TACTIC_TASK_IDS: tuple[str, ...] = (
    TACTIC_TASK_ID,
    "minute_watch",
    "line_pulse",
    "broad_pulse",
    "auction_panorama",
    "trigger_scan",
    "desk_wake",
    "desk_conditions",
)
_WAKE_ROW_FILTER = (
    "(task_id <> 'trigger_scan' OR analysis_layer->>'event_type' IN ('research_ignition', 'catalyst_hit')) "
    "AND (task_id <> 'auction_panorama' OR category = 'anomaly')"
)
#: 🔴 W2b 回修 6(评审 L.3 · 叫醒主路不能漏):游标是 `id` 水位,而写方是一整个事务落完才提交(线脉搏先插事件行、再跑核与摘要才提交;
#:   战术事件一轮更长)⇒ 另一个写方先提交了更大的 id、游标越过去之后,这边较小 id 的行才提交 ⇒ 只按 `id > 水位` 永远读不到。
#:   防护 = 每轮另回看最近 `WAKE_LOOKBACK_MIN` 分钟落行的(`created_at` = 写方事务开始时刻 · 北京墙钟)· 按事件号去重(`wake_seen`)。
WAKE_LOOKBACK_MIN = 15
_SQL_TACTIC = (
    "SELECT id, task_id, created_at, stock_codes->>0 AS code, analysis_layer->>'event_type' AS et, analysis_layer->>'state' AS st, "
    "analysis_layer->>'label' AS label, analysis_layer->>'name' AS name, analysis_layer->'wake' AS wake, "
    "CASE WHEN analysis_layer->>'event_type' = 'initiative_point' THEN analysis_layer->>'summary' "
    "ELSE left(analysis_layer->>'summary', 320) END AS summary, substr(data_layer->>'at', 12, 8) AS t "
    "FROM intraday_analysis WHERE task_id = ANY(%s) AND category = 'anomaly' AND date = %s "
    "AND (id > %s OR created_at >= %s) AND " + _WAKE_ROW_FILTER + " ORDER BY id"
)
#: 回看窗里水位以下、已经在(或早于这份状态文件)印过的行 ⇒ 记成见过(旧状态文件第一次跑 · 不回放)
_SQL_TACTIC_SEEN = (
    "SELECT id, created_at FROM intraday_analysis WHERE task_id = ANY(%s) AND category = 'anomaly' AND date = %s "
    "AND id <= %s AND created_at >= %s AND " + _WAKE_ROW_FILTER
)
_SQL_TACTIC_MAX = (
    "SELECT COALESCE(max(id), 0) AS m FROM intraday_analysis WHERE task_id = ANY(%s) AND category = 'anomaly' AND "
    + _WAKE_ROW_FILTER
)


def _wall(t: datetime) -> datetime:
    """北京墙钟(不带时区)· `intraday_analysis.created_at` 是不带时区的列(存北京墙钟)."""
    return t.astimezone(BJ).replace(tzinfo=None) if t.tzinfo else t


def _iso(v: Any) -> str:
    return _wall(v).isoformat() if isinstance(v, datetime) else str(v or "")


def wake_line(r: dict[str, Any]) -> str:
    """一条叫醒事件行 → 事件流一行(纯函数)· `WAKE <事件> <对象> · <名> · <一句读数> · <答法> · <事件号> @时刻`.

    答法以写方写在 wake 块里的为准;名单外的事件名一律印「必读」(写方当时按什么写都不算 · 包 B2 · 派工单 B2-1.4)。"""
    from src.fetch.line_pulse import ANSWER_READ, event_ref_of, is_listed

    _w = r.get("wake")
    w: dict[str, Any] = _w if isinstance(_w, dict) else {}
    ev = str(w.get("event") or r.get("et") or "?")
    _o = w.get("object")
    obj: dict[str, Any] = _o if isinstance(_o, dict) else {}
    key = str(obj.get("key") or r.get("code") or "")
    if obj.get("kind") == "initiative":
        key = str(obj.get("point") or key)  # 主动出手时点印 HH:MM(`WAKE initiative_point 10:00 …`)
    nm = str(obj.get("name") or r.get("name") or "") if obj.get("kind") != "line" else ""
    who = " ".join(x for x in (key, "" if nm == key else nm) if x)  # 名字就是码 ⇒ 不印两遍
    # 主动出手时点的正文是一页材料(两张榜 · 三本账候选池 · 登记条件 · 提示)⇒ 不截断
    summ = str(r.get("summary") or "")
    if ev != "initiative_point":
        summ = summ[:300]
    _nr = w.get("no_room")
    if isinstance(_nr, dict):
        # 12-03 B-3 ②:今天装不下照推必答 —— 标出来、答法只要一句换不换仓(不逐条写放过)
        summ += f" ‖ {_nr.get('label') or '今天装不下'}({_nr.get('line') or ''})· {_nr.get('answer') or ''}"
    ref = event_ref_of(str(r.get("task_id") or ""), int(r.get("id") or 0), ev)
    ans = str(w.get("answer") or ("必答" if w.get("must_answer") else "可不答"))
    if not is_listed(ev):
        ans = ANSWER_READ
    return f"WAKE {ev} {who} · {r.get('label') or ''} · {summ} · {ans} · {ref} @{r.get('t') or ''}"


# rule:desk.capability_boundary
def unlisted_line(r: dict[str, Any]) -> str | None:
    """叫醒事件名不在任何一张名单里 ⇒ 告警一行(纯函数 · 包 B2 · 派工单 B2-1.4 · 不许静默降级)· 在名单里 ⇒ None."""
    from src.fetch.line_pulse import is_listed

    _w = r.get("wake")
    if not isinstance(_w, dict):
        return None
    ev = str(_w.get("event") or r.get("et") or "")
    if is_listed(ev):
        return None
    return (
        f"EVENT_UNLISTED {ev or '?'} · 事件名不在叫醒面任何一张名单里(line_pulse 名单)· 按必读处理 · "
        f"写方 {r.get('task_id')} #{r.get('id')} · 交 Code 会话登记"
    )


#: 定时一页(包 B2 · 写方 `desk_jobs.job_desk_wake_points` → `digest_page` 摘要行 · 一天每个钟点一行)
_SQL_DIGEST = (
    "SELECT id, created_at, data_layer->>'point' AS point, analysis_layer->>'summary' AS summary, "
    "to_char(created_at, 'HH24:MI:SS') AS t FROM intraday_analysis "
    "WHERE date = %s AND task_id = 'digest_page' AND category = 'summary' ORDER BY id"
)
#: 定时一页的钟点与定点例行 / 巡检同一刻(10:00 · 11:20 · 13:30 · 14:30)⇒ 那一拍的钟点行最多等这么多秒、和这一页同一批印
#:   (同一时刻只叫一次 · 内容并在一起 · 派工单 B2-4.3)· 页写方每分钟 :02 起跑 ⇒ 正常一轮轮询就等到
DIGEST_WAIT_S = 60


def page_line(r: dict[str, Any]) -> str:
    """一页定时一页 → 事件流一行(纯函数)· `PAGE digest HH:MM · <一页> · 必读 · digest#<行号> @时刻`."""
    return f"PAGE digest {r.get('point') or '?'} · {r.get('summary') or ''} · 必读 · digest#{r.get('id')} @{r.get('t') or ''}"


# rule:desk.initiative_points
# rule:desk.patrol_cadence
def tick_waits_for_page(
    hm: str, now: datetime, printed: list[str], inits: list[str] | None = None
) -> bool:
    """这一拍钟点要不要再等一轮、和同一刻的定时一页 / 主动出手时点一起印(纯函数 · 同一时刻只叫一次 · 内容并在一起 ·
    派工单 B2-4.3)· 同一刻没有页也没有时点 / 都已印 / 等够了 `DIGEST_WAIT_S` ⇒ False."""
    from src.db.desk_initiative import INITIATIVE_POINTS
    from src.fetch.digest_page import DIGEST_POINTS

    need_page = hm in DIGEST_POINTS and hm not in printed
    need_init = inits is not None and hm in INITIATIVE_POINTS and hm not in inits
    if not (need_page or need_init):
        return False
    return (now - _hm_today(hm, now)).total_seconds() < DIGEST_WAIT_S


# rule:desk.capability_boundary
def digest_only(r: dict[str, Any]) -> bool:
    """这条叫醒事件只进定时一页(不单独叫醒)⇒ True(纯函数 · 写方写在 wake 块里的答法为准)."""
    from src.fetch.line_pulse import ANSWER_DIGEST, is_listed

    _w = r.get("wake")
    if not isinstance(_w, dict):
        return False
    return str(_w.get("answer") or "") == ANSWER_DIGEST and is_listed(str(_w.get("event") or ""))


# rule:readings.line_pulse_flow
def tactic_line(r: dict[str, Any]) -> str:
    """一条事件行 → 事件流一行(纯函数 · 测试钉它)· 事件只叫醒、只带读数,不是指令.

    带 `wake` 块的(W2b 起各写方都写)⇒ `WAKE …`;宽基脉搏照旧 `BROAD_PULSE …`;没有 `wake` 的旧行照旧形状印(读旧日子用)。"""
    if r.get("et") == "broad_pulse":
        summ = str(r.get("summary") or "")[:200]
        return (
            f"BROAD_PULSE {r.get('st') or '?'} · {summ} · broad#{r.get('id')} @{r.get('t') or ''}"
        )
    if isinstance(r.get("wake"), dict):
        return wake_line(r)
    if r.get("et") == "line_pulse":
        from src.fetch.line_pulse import STATE_CN

        st = str(r.get("st") or "?")
        cn = STATE_CN.get(st)
        return (
            f"LINE_PULSE {r.get('name') or '?'} {st}"
            + (f"「{cn}」" if cn else "")
            + f" · {str(r.get('summary') or '')[:260]} · pulse#{r.get('id')} @{r.get('t') or ''}"
        )
    head = f"{r.get('et') or '?'}:{r.get('st') or '?'}"
    who = " ".join(x for x in (str(r.get("code") or ""), str(r.get("name") or "")) if x)
    label = str(r.get("label") or "")
    summ = str(r.get("summary") or "")[:120]
    return f"TACTIC {head} {who} · {label} · {summ} · tactic#{r.get('id')} @{r.get('t') or ''}"


# rule:desk.tail_must_answer
def tail_window_lines(conn: Any, now: datetime, *, recall: bool) -> list[str]:
    """14:30 尾盘窗一行(`line_pulse.build_tail_window`)· 14:45 仍有未答的再叫一次(`line_pulse.tail_unanswered`)· 只读."""
    from src.fetch.line_pulse import build_tail_window, tail_unanswered

    d = now.date()
    if not recall:
        w = (build_tail_window(conn, d, now).get("wake_events") or [None])[0]
        if not w:
            return []
        return [
            f"WAKE tail_window 尾盘窗 · {w['summary'][:600]} · 逐条必答 · tail#{d:%Y%m%d} @14:30"
        ]
    todo = tail_unanswered(conn, d, now)
    left = [f"{h['code']}{h.get('name') or ''}" for h in todo["holdings"]] + [
        f"{x['code']}{x.get('name') or ''}(提名)" for x in todo["nominated"]
    ]
    out = control_tail_lines(conn, now)
    if not left:
        return out
    return [
        f"WAKE tail_window 再叫(14:45 仍未答)· 持仓 / 提名:{' · '.join(left)[:500]} · 逐条必答 · tail#{d:%Y%m%d} @{now:%H:%M}",
        *out,
    ]


def control_tail_lines(conn: Any, now: datetime) -> list[str]:
    """控线候选(包 E1 `reg_line.wake_candidates(conn, d, 'tail')` · 尾盘版 14:37 建)⇒ 进尾盘窗那一批的材料(只读 · 不另叫 ·
    派工单 B2-6.4)· 没有候选 ⇒ 不印;读不到 ⇒ 印一行缺(不当没有)."""
    try:
        from src.fetch.reg_line import wake_candidates

        with conn.transaction():
            rows = list(wake_candidates(conn, now.date(), "tail"))
    except Exception as e:  # noqa: BLE001 · 读不到只报一行
        return [f"CONTROL_ERR 控线候选(尾盘版)读不到 · {type(e).__name__}: {str(e)[:100]}"]
    if not rows:
        return []
    bits = [
        f"{r.get('code')}{r.get('name') or ''}({r.get('line')} · 现价 / 今天上限价 {r.get('price_to_cap')})"
        for r in rows
    ]
    return [
        f"CONTROL 控线候选(尾盘版 · 进尾盘窗材料 · 不另叫):{' · '.join(bits)[:500]} @{now:%H:%M}"
    ]


def handover_line(conn: Any, now: datetime) -> str:
    """下午场开场:上午场「收盘拍 · 交下一场」的必答一行(`attention_budget.handover_of` · 只读).

    🔴 12-03 B-11(M086):按开场这一刻现算并入 —— 换场空档(11:31 ~ 12:00)才写完的必答(11:32 那一拍)也列进来,先答。"""
    from src.fetch.attention_budget import handover_of, handover_text

    rows = handover_of(conn, now.date(), "am", now=now)
    return f"HANDOVER {handover_text(rows, 'am')} @{now:%H:%M}"


#: 恐慌仓补仓 09:30 仍未答再叫一次(作战台规格 A.3 事件表 `WAKE panic_topup` · 包 B2 · 判据五件见种子 `desk_events.PANIC_RECALL_HM`)
#: 🪦 原先叫的是夜里恐慌腿的到点事件 `panic_leg_due`(随恐慌腿改白天下退场 · 派工单 B2-1.3)
PANIC_RECALL_HM = "09:30"
_SQL_PANIC_DUE = (
    "SELECT id, created_at, analysis_layer->'wake'->'object'->'codes' AS codes FROM intraday_analysis "
    "WHERE date = %s AND task_id = 'auction_panorama' AND category = 'anomaly' "
    "AND analysis_layer->>'event_type' = 'panic_topup' ORDER BY id DESC LIMIT 1"
)
_SQL_PANIC_ANSWERED = (
    "SELECT 1 FROM desk_directives dd JOIN decisions x ON x.decision_id = dd.decision_id AND x.voided_at IS NULL "
    "WHERE dd.trade_date = %(d)s AND dd.code = ANY(%(c)s) AND dd.created_at >= %(t0)s "
    "UNION ALL SELECT 1 FROM desk_pass_ledger WHERE trade_date = %(d)s AND task_id <> 'line_pulse' "
    "AND created_at >= %(t0)s AND (event_ref = %(ref)s OR codes && %(c)s::text[]) LIMIT 1"
)


# rule:etf.beta_rebound
def panic_recall_lines(conn: Any, now: datetime) -> tuple[list[str], bool]:
    """恐慌仓补仓 09:30 再叫(只读)· 返 (要印的行, 这一场算不算处理完).

    今天没有 `panic_topup` 事件行(昨天没按恐慌格买 / 已卖掉)⇒ 完 · 事件行是 09:30 之后才出的 ⇒ 那一行本身就是叫醒,不再叫 ·
    09:25:40 出了而到此刻既没有这几只的指令也没有放过 ⇒ 再叫一次(一场一次)。"""
    with conn.cursor() as cur:
        cur.execute(_SQL_PANIC_DUE, (now.date(),))
        r = cur.fetchone()
        if not r:
            return [], True
        codes = [str(c) for c in (r.get("codes") or [])]
        t0 = r["created_at"]
        if isinstance(t0, datetime) and t0.tzinfo is None:
            t0 = t0.replace(tzinfo=BJ)  # intraday_analysis.created_at 不带时区 · 按北京时刻读
        if f"{t0.astimezone(BJ):%H:%M}" >= PANIC_RECALL_HM:
            return [], True
        cur.execute(
            _SQL_PANIC_ANSWERED,
            {"d": now.date(), "c": codes, "t0": t0, "ref": f"panic#{r['id']}"},
        )
        if cur.fetchone():
            return [], True
    return [
        f"WAKE panic_topup 再叫(09:30 仍未答)· 恐慌仓 {' · '.join(codes)} · 补另一半(五行买入)或放过并写读数"
        f" · 必答 · panic#{r['id']} @{now:%H:%M}"
    ], True


#: 🔴 DEC-332 §5.1 · 指令成交状态变化(写方 `src/db/desk_fill.py` / `src/db/execution_book.py` · 游标 = fill_status_at)
_SQL_FILLS = (
    "SELECT dd.decision_id::text AS did, dd.code, dd.action, dd.fill_status AS st, dd.fill_price AS px, "
    "dd.fill_status_at AS at, COALESCE(d.source_chain ->> 'quantity_shares', dd.quick_check -> 'facts' ->> 'shares') AS shares, "
    "dd.fill_detail ->> 'reason_cn' AS why, dd.fill_detail ->> 'price_now' AS px_now, dd.fill_detail ->> 'via' AS via, "
    "dd.fill_source AS src, to_char(dd.fill_status_at AT TIME ZONE 'Asia/Shanghai','HH24:MI:SS') AS t "
    "FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
    "WHERE dd.trade_date = %s AND dd.fill_status_at > %s::timestamptz ORDER BY dd.fill_status_at, dd.decision_id"
)
_FILL_EVENT = {
    "filled": "DIRECTIVE_FILLED",
    "resting": "DIRECTIVE_RESTING",
    "expired_unfilled": "DIRECTIVE_EXPIRED",
    "voided": "DIRECTIVE_FILL_VOIDED",  # 0336 · 指令自身那笔成交被冲正(账本已逆运算 · 同决策重报会再出 FILLED)
}


def fill_line(r: dict[str, Any]) -> str | None:
    """一条指令成交状态变化 → 事件行(纯函数 · 测试钉它)· 即时那一路(执行官回执已见)/ 撤回 ⇒ None(不唤醒)."""
    ev = _FILL_EVENT.get(str(r.get("st") or ""))
    # 即时那一路的成交执行官回执已见 ⇒ 不唤醒;冲正(0336)不管原成交走哪一路都报
    if ev is None or (ev != "DIRECTIVE_FILL_VOIDED" and str(r.get("via") or "") == "instant"):
        return None
    from src.db.desk_fill import side_of

    side = "买" if side_of(r.get("action")) == "buy" else "卖"
    did8 = str(r.get("did") or "")[:8]
    head = f"{ev} #{did8} {r.get('code')} {side}"
    if str(r.get("via") or "") == "unruled_auto":
        # 2026-11-12:卖出腿到价执行官没裁 ⇒ 机器照腿代卖(`desk_fill.auto_sell_unruled`)· 执行官回来一眼认出这张不是他发的
        head = f"{head}〔执行官未裁 · 机器照腿代卖〕"
    try:
        sh = f" {int(float(r['shares'])):,} 股" if r.get("shares") else ""
    except (TypeError, ValueError):
        sh = ""
    if ev == "DIRECTIVE_FILLED":
        px = f" @{float(r['px']):g}" if r.get("px") is not None else ""
        src = " · 人工回报" if r.get("src") == "user_report" else ""
        return f"{head}{sh}{px}{src} · 已入账(持仓 / 现金 / 出场腿)@{r.get('t') or ''}"
    if ev == "DIRECTIVE_RESTING":
        now_px = f"(现价 {r['px_now']})" if r.get("px_now") else ""
        return f"{head}{sh} · 挂单中:{r.get('why') or '未到价'}{now_px} · 每分钟再核 · 可撤回 @{r.get('t') or ''}"
    if ev == "DIRECTIVE_FILL_VOIDED":
        return f"{head} · 成交已冲正(持仓 / 现金已逆运算 · 不再挂单扫 · 重报才回到已成交)@{r.get('t') or ''}"
    return f"{head}{sh} · 当日未成交(已失效)@{r.get('t') or ''}"


#: 「看 N 分钟」窗到期前多少秒提醒执行官回来裁(DEC-287 D-5 · W1-A 评审 M-5 · 与两段窗同批)
WATCH_DUE_LEAD_SEC = 30


def watch_due_lines(rows: list[dict[str, Any]], now: datetime, sent: list[int]) -> list[str]:
    """看窗行在 `watch_until` 前 ≤ WATCH_DUE_LEAD_SEC 秒(或已过)⇒ 一行 `WATCH_DUE #<id> <码> 到 HH:MM` · 每行只报一次(纯函数).

    事件行原文(接缝 · W1-A / W1-C 按这个认):`WATCH_DUE #<arrival_id> <code> 到 HH:MM`。
    """
    out: list[str] = []
    for r in rows:
        aid, until = int(r["arrival_id"]), r.get("watch_until")
        if aid in sent or until is None:
            continue
        u = until.astimezone(BJ) if until.tzinfo else until.replace(tzinfo=BJ)
        if (u - now).total_seconds() <= WATCH_DUE_LEAD_SEC:
            out.append(f"WATCH_DUE #{aid} {r.get('code')} 到 {u:%H:%M}")
            sent.append(aid)
    return out


def watching_rows(conn: Any) -> list[dict[str, Any]]:
    """看窗中的到价行(假设 · W1-A 0297:status='watching' + 列 watch_until)· 列还没上 ⇒ 返空(不报错不刷屏)."""
    try:
        with conn.cursor() as cur:
            # 🔴 W2b:买入腿到价的看窗随夜里买入腿退 ⇒ 只提醒卖出侧(持仓的看窗照旧)
            cur.execute(
                "SELECT arrival_id, code, watch_until FROM desk_arrival_pending WHERE status = 'watching' AND side = 'sell'"
            )
            return [dict(r) for r in cur.fetchall()]
    except Exception:  # noqa: BLE001 · 0297 未迁(列 / 态不在)⇒ 本项静默跳过,其余事件照常
        conn.rollback()
        return []


def pending_arrivals(conn: Any) -> int:
    """当前「到价待执行官裁定」行数(DEC-283 R9)· 有待判 ⇒ 轮询降到 FAST_POLL_SEC(90 秒窗口里几十秒内要醒)."""
    with conn.cursor() as cur:
        # DEC-287 D-5(假设 · W1-A 0297 五态):「看 N 分钟」窗里的行同样在等执行官 ⇒ 一起算,快轮询不掉
        cur.execute(
            "SELECT count(*) AS n FROM desk_arrival_pending WHERE status IN ('awaiting_ai', 'watching')"
        )
        return int((cur.fetchone() or {}).get("n") or 0)


def poll(conn: Any, st: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, alert_key, title, to_char(created_at AT TIME ZONE 'Asia/Shanghai','HH24:MI:SS') AS t "
            "FROM alert_history WHERE id > %s ORDER BY id",
            (int(st["last_alert_id"]),),
        )
        for r in cur.fetchall():
            st["last_alert_id"] = max(int(st["last_alert_id"]), int(r["id"]))
            if card_wakes(str(r["alert_key"] or ""), str(r["title"] or "")):
                fam = str(r["alert_key"] or "").split(":", 1)[0]
                lines.append(
                    f"CARD {fam} · {str(r['title'] or '')[:120]} · alert#{r['id']} @{r['t']}"
                )
        cur.execute(
            "SELECT event_id, event_type, code, sector, left(payload::text, 160) AS p, "
            "to_char(detected_at AT TIME ZONE 'Asia/Shanghai','HH24:MI:SS') AS t, detected_at "
            "FROM event_inbox WHERE detected_at > %s ORDER BY detected_at, event_id",
            (st["last_event_at"],),
        )
        for r in cur.fetchall():
            st["last_event_at"] = r["detected_at"].isoformat()
            subj = r["code"] or r["sector"] or ""
            lines.append(
                f"INBOX {r['event_type']} {subj} · {r['p']} · event#{r['event_id']} @{r['t']}"
            )
        # 4. 叫醒事件(DEC-283 S4 → W2b · DEC-338 线 / 票 / 持仓 / 定点 / 研究票点火)· 旧状态文件没有这个游标 ⇒ 从现在起算(与 init_state 同语义 · 不回放)
        since = _wall(now_bj() - timedelta(minutes=WAKE_LOOKBACK_MIN))
        if "last_tactic_id" not in st:
            cur.execute(_SQL_TACTIC_MAX, (list(TACTIC_TASK_IDS),))
            st["last_tactic_id"] = int((cur.fetchone() or {}).get("m") or 0)
        if "wake_seen" not in st:
            cur.execute(
                _SQL_TACTIC_SEEN,
                (list(TACTIC_TASK_IDS), now_bj().date(), int(st["last_tactic_id"]), since),
            )
            st["wake_seen"] = {str(r["id"]): _iso(r.get("created_at")) for r in cur.fetchall()}
        else:
            seen: dict[str, str] = dict(st.get("wake_seen") or {})
            cur.execute(
                _SQL_TACTIC,
                (list(TACTIC_TASK_IDS), now_bj().date(), int(st["last_tactic_id"]), since),
            )
            for r in cur.fetchall():
                st["last_tactic_id"] = max(int(st["last_tactic_id"]), int(r["id"]))
                if str(r["id"]) in seen:
                    continue
                seen[str(r["id"])] = _iso(r.get("created_at"))
                row = dict(r)
                if digest_only(row):
                    continue  # 包 B2:只进定时一页(不单独叫醒 · `PAGE digest` 汇总)
                warn = unlisted_line(row)
                if warn:
                    lines.append(warn)
                lines.append(tactic_line(row))
                _w = row.get("wake")
                if isinstance(_w, dict) and _w.get("event") == "initiative_point":
                    pt = str((_w.get("object") or {}).get("point") or "")
                    st.setdefault("init_points", []).append(pt)
            st["wake_seen"] = {k: v for k, v in seen.items() if v >= since.isoformat()}
        # 4b. 定时一页(包 B2 · `digest_page` 摘要行 · 必读)· 旧状态文件没有这个游标 ⇒ 只印近 10 分钟里出的(不回放早先的页)
        cur.execute(_SQL_DIGEST, (now_bj().date(),))
        pages = [dict(r) for r in cur.fetchall()]
        if "digest_seen" not in st:
            edge = _wall(now_bj() - timedelta(minutes=LATE_TICK_GRACE_MIN))
            st["digest_seen"] = [int(r["id"]) for r in pages if _wall(r["created_at"]) < edge]
        for r in pages:
            if int(r["id"]) in st["digest_seen"]:
                continue
            lines.append(page_line(r))
            st["digest_seen"].append(int(r["id"]))
            st.setdefault("digest_points", []).append(str(r.get("point") or ""))
    # 5. 指令成交状态(DEC-332)· 旧状态文件没有这个游标 ⇒ 从现在起算(不回放)· 列没迁(0331 未跑)⇒ 本项静默跳过
    if "last_fill_at" not in st:
        st["last_fill_at"] = now_bj().isoformat()
    else:
        try:
            with conn.cursor() as cur:
                cur.execute(_SQL_FILLS, (now_bj().date(), st["last_fill_at"]))
                for r in cur.fetchall():
                    st["last_fill_at"] = r["at"].isoformat()
                    ln = fill_line(dict(r))
                    if ln:
                        lines.append(ln)
        except Exception:  # noqa: BLE001 · 0331 未迁 ⇒ 只跳过本项,其余事件照常
            conn.rollback()
    return lines


def init_state(conn: Any, now: datetime) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute("SELECT COALESCE(max(id), 0) AS m FROM alert_history")
        last_id = int(cur.fetchone()["m"])
        cur.execute(_SQL_TACTIC_MAX, (list(TACTIC_TASK_IDS),))
        last_tactic = int((cur.fetchone() or {}).get("m") or 0)
        # 回看窗里水位以下的行记成见过(从现在起算 · 不回放)
        cur.execute(
            _SQL_TACTIC_SEEN,
            (
                list(TACTIC_TASK_IDS),
                now.date(),
                last_tactic,
                _wall(now - timedelta(minutes=WAKE_LOOKBACK_MIN)),
            ),
        )
        seen = {str(r["id"]): _iso(r["created_at"]) for r in cur.fetchall()}
        # 定时一页:近 10 分钟里出的照印(开场正赶上一页)· 更早的记成见过(不回放)
        cur.execute(_SQL_DIGEST, (now.date(),))
        edge = _wall(now - timedelta(minutes=LATE_TICK_GRACE_MIN))
        pages = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT data_layer->>'point' AS point, created_at FROM intraday_analysis WHERE date = %s "
            "AND task_id = 'desk_wake' AND category = 'anomaly' AND analysis_layer->>'event_type' = 'initiative_point'",
            (now.date(),),
        )
        inits = [
            str(r["point"])
            for r in cur.fetchall()
            if _wall(r["created_at"]) < _wall(now - timedelta(minutes=WAKE_LOOKBACK_MIN))
        ]
    return {
        "last_alert_id": last_id,
        "last_event_at": now.isoformat(),
        "last_tactic_id": last_tactic,
        "wake_seen": seen,
        "digest_seen": [int(r["id"]) for r in pages if _wall(r["created_at"]) < edge],
        "digest_points": [
            str(r.get("point") or "") for r in pages if _wall(r["created_at"]) < edge
        ],
        "init_points": inits,
        "last_fill_at": now.isoformat(),
        "ticks_done": [],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", choices=("am", "pm"), required=True)
    ap.add_argument(
        "--poll", type=int, default=30, help="轮询秒数(默认 30 · 有到价待裁定时自动降到 5)"
    )
    ap.add_argument("--once", action="store_true", help="只轮询一次(自测)")
    ap.add_argument(
        "--max-run", type=int, default=MAX_RUN_SEC, help="跑满秒数后自行退出(赶在 Monitor 到期前)"
    )
    a = ap.parse_args()

    from src.db.pool import db_session

    path = _state_path(a.session, now_bj())
    st = load_state(path)
    end_at = _hm_today(SESSION_END[a.session], now_bj())
    started = time.monotonic()
    print(
        f"DESK_EVENTS_ARMED session={a.session} until={SESSION_END[a.session]} state={path.name}",
        flush=True,
    )
    while True:
        now = now_bj()
        out: list[str] = []
        n_pending = 0
        try:
            with db_session() as conn:
                if not st:
                    st = init_state(conn, now)
                out += poll(conn, st)
                n_pending = pending_arrivals(conn)
                out += watch_due_lines(
                    watching_rows(conn), now, st.setdefault("watch_due_sent", [])
                )
        except Exception as e:  # noqa: BLE001 · 读失败只报一行,下一轮再试
            out.append(f"WATCH_ERR {type(e).__name__}: {str(e)[:160]}")
        if a.session == "pm" and not st.get("handover_done"):
            # 包 B2(台账 #1354 · 派工单 B2-7.2):上午场收盘拍才推出的必答 = 交下一场 ⇒ 下午场开场带出一行(一场一次)
            try:
                with db_session() as conn:
                    out.append(handover_line(conn, now))
                st["handover_done"] = True
            except Exception as e:  # noqa: BLE001 · 读失败只报一行(下一轮再试)
                out.append(f"HANDOVER_ERR {type(e).__name__}: {str(e)[:120]}")
        if (
            a.session == "am"
            and not st.get("panic_recall_done")
            and f"{now:%H:%M}" >= PANIC_RECALL_HM
        ):
            try:
                with db_session() as conn:
                    got, done = panic_recall_lines(conn, now)
                out += got
                if done:
                    st["panic_recall_done"] = True
            except Exception as e:  # noqa: BLE001 · 读失败只报一行(下一轮再试)
                out.append(f"PANIC_RECALL_ERR {type(e).__name__}: {str(e)[:120]}")
        for hm, label in due_ticks(a.session, now, st.setdefault("ticks_done", [])):
            if tick_waits_for_page(
                hm, now, st.setdefault("digest_points", []), st.setdefault("init_points", [])
            ):
                continue  # 包 B2:同一刻的定时一页 / 主动出手时点还没落 ⇒ 这一拍钟点等下一轮一起印(最多 DIGEST_WAIT_S 秒)
            st["ticks_done"].append(hm)
            out.append(f"TICK {hm} {label}")
            # 🔴 W2b → 包 B2 第二段:14:30 尾盘窗出一行(每只持仓 + 当天提名没给买点的)· 14:45 仍有未答的再叫一次(带控线候选)
            try:
                recall = hm == tail_recall_hm()
                if label.startswith("ROUTINE_TAIL") or recall:
                    with db_session() as conn:
                        out += tail_window_lines(conn, now, recall=recall)
            except Exception as e:  # noqa: BLE001 · 读失败只报一行
                out.append(f"TAIL_WINDOW_ERR {type(e).__name__}: {str(e)[:120]}")
            if label.startswith(("PATROL", "ROUTINE")):
                # 🔴 DEC-287 F-1 / D-3:每次巡检带一行 #901 战术事件摘要(四样读数 · 0-LLM 只读)
                try:
                    from src.fetch.tactic_digest import patrol_line

                    with db_session() as conn:
                        out.append(patrol_line(conn, now.date()))
                except Exception as e:  # noqa: BLE001 · 读失败只报一行
                    out.append(f"READINGS_ERR {type(e).__name__}: {str(e)[:120]}")
                # 🔴 C4 / C5(2026-11-09):机器先算「上一拍以来变了什么」+ 线强度(分钟涨幅分布)+ 宽基 / 线 ETF 必填行
                try:
                    from src.fetch.patrol_delta import patrol_delta

                    with db_session() as conn:
                        _lines, _view = patrol_delta(
                            conn, now.date(), st.get("patrol_view"), now=now
                        )
                    out += _lines
                    st["patrol_view"] = _view
                except Exception as e:  # noqa: BLE001 · 读失败只报一行(下一拍对照的是上一份视图)
                    out.append(f"PATROL_DELTA_ERR {type(e).__name__}: {str(e)[:120]}")
        stamp = now.strftime("%H:%M:%S")
        for ln in out:
            print(f"[{stamp}] {ln}", flush=True)
        save_state(path, st)  # 🔴 打印成功才推进度(见模块头)
        if now >= end_at:
            print(f"[{stamp}] SESSION_END {a.session} · 写场次纪要后收工", flush=True)
            return 0
        if a.once:
            return 0
        if time.monotonic() - started >= a.max_run:
            print(f"[{stamp}] STREAM_RENEW {a.session} · 用同一命令重挂事件流", flush=True)
            return 0
        time.sleep(FAST_POLL_SEC if n_pending else max(5, a.poll))


if __name__ == "__main__":
    sys.exit(main())
