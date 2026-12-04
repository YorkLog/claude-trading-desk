"""停摆登记(DEC-204 人为停机 · PLAN 8.1/DEC-210 限额停摆 · 同表两个 `declared_by`)

> 🔴 **2026-09-03 · 本表现在有两类登记方**:`owner`(人手关庭/关机 · DEC-204 原义)与
> `quota_parser`(`cowork_death_scan` 从死因串机械解析额度重置时刻 · PLAN 8.1)。
> 两者共用同一套读方(`paused_task_names` / `active_pauses` / `paused_banner_line`)——
> 对 watchdog 来说「这次没跑是有原因的」是同一件事,区别只在**原因是谁写的**。

## 它治什么

08-28/29/30 三天的 `cowork_stuck` 告警**全是误报**:用户手动关了庭/关了机,
而系统里没有任何地方记录「人为关闭」⇒ watchdog 只能按「该跑没跑」判卡死。
30 日 101 条,08-29 一天 8 条同一件事。**真正的代价是 watchdog 的可信度**——
一个连续三天 100% 误报的守护,下次真报时没有人会当真。

## 🔴 为什么不是调阈值 / 加静默窗

那两条都是**降低灵敏度**换安静,会把真卡死一起漏掉(红线 9 禁的正是这个)。
本模块换的是**信息**不是灵敏度:有登记 ⇒ 这次没跑是人安排的;没登记 ⇒ 照常报。

## 三条纪律(DB CHECK 兜底,不靠约定)

1. **必须带到期时刻** —— 无期暂停 = 永久静默;到期自动失效,不靠谁记得取消。
2. **理由 ≥4 字** —— 一个字的理由等于没有理由,事后查不出当时发生了什么。
3. **暂停事实照常上 18:20 日报** —— 它是该被看见的事实,不是被藏起来的事实。
"""

from __future__ import annotations

import datetime as _dt
import re as _re
from typing import Any
from zoneinfo import ZoneInfo

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

#: `task_name` 取这个值 = 全部 Cowork 任务(整机关闭 · 最常见的一种)
ALL_TASKS = "*"

#: 北京时区 —— 卡面/横幅一律北京钟(用户读的是北京;死因串里的墙钟是本地)
_CN_TZ = _dt.timezone(_dt.timedelta(hours=8))

# ════════════════════════════════════════════════════════════════════
# PLAN 8.1 / DEC-210(L6 F-02)· 限额停摆登记(`declared_by='quota_parser'`)
#
# ## 它治什么(与上面「人为停机」同一张表,不同 declared_by)
#
# 周限额断流是**周期性天气**:死亡账本 07-13 起 8 周里命中 **5 周**(W29/31/32/33/36)。
# 而 09-01 那天的载体面是 `cowork_session_death` 6 例 + `cowork_stuck` 8 例 = **11 张卡说
# 同一件事**,没有一张写出唯一有用的那句话 ——「**LLM 层整段到 09-03 05:00 都不会活**」。
#
# 死因串**自带重置时刻**且格式稳定(实测 8 周只有两种形态):
#   `You've hit your weekly limit · resets Sep 3, 7am (Asia/Shanghai)`
#   `You've hit your session limit · resets 9:10am (Asia/Shanghai)`
# ⇒ 机械解析它 → 登记进本表,三件事同时成立:
#   ① 读方(现为 `night_chain_status` · DEC-218 D4;原 `_scan_cowork_stuck` 已删)按 `paused_task_names()` 把停摆窗内的缺席读成「有登记的安排」;
#   ② 18:20 日报「人为暂停」段照常摆出来(DEC-204 纪律 3 · **不是静默**);
#   ③ 停摆窗内卡面加一行「停摆至 X · 以下为机械兜底」(`paused_banner_line`)。
#
# ## 🔴 为什么只认 `weekly limit|session limit`,不复用告警侧那个宽正则
#
# `alerts._QUOTA_CAUSE_RE` 还认 `429|rate limit|exceeded|限流`,而 **529 Overloaded 那一类
# 是几分钟就好的服务端抖动**(账本里 08-19 / 08-24 各一次)。按它停摆 = 用一次抖动
# 把整晚的守护关掉。⇒ 停摆判据必须比告警判据窄,两者不共用一个正则。
# ════════════════════════════════════════════════════════════════════

#: 只有这两种死因算「LLM 层整段停摆」(529/429 那类抖动**不算** · 见上)
_QUOTA_PAUSE_CAUSE_RE = _re.compile(r"weekly\s+limit|session\s+limit", _re.IGNORECASE)

#: `resets [Sep 3, ]7am|9:10am[ (Asia/Shanghai)]` —— 实测两种形态都盖住
_RESET_RE = _re.compile(
    r"resets\s+"
    r"(?:(?P<mon>[A-Za-z]{3,9})\s+(?P<day>\d{1,2})\s*,\s*)?"
    r"(?P<h>\d{1,2})(?::(?P<min>\d{2}))?\s*(?P<ap>am|pm)"
    r"(?:\s*\(\s*(?P<tz>[A-Za-z_]+/[A-Za-z_]+)\s*\))?",
    _re.IGNORECASE,
)

_MONTHS = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}

#: 停摆窗上限:周限额最长约 7 天 ⇒ 8 天是「解析出个荒唐值」的分界。
#: 🔴 一个错的 `until` 比解析不出更坏 —— 它会**静默掉守护**直到那个假日期。
_MAX_PAUSE_DAYS = 8


def parse_quota_reset(
    cause: str, *, now: _dt.datetime, default_tz: str = ""
) -> _dt.datetime | None:
    """死因串 → 额度重置时刻(aware)· 不是限额 / 解析不出 / 窗口荒唐 ⇒ None(纯函数).

    `now` = 死亡时刻(aware)· 不带日期的形态按「`now` 之后最近的一次该墙钟」取。
    `default_tz` 缺省空串 ⇒ 用 `now` 自己的时区。

    ⚠️ **串里没带 tz 时的取舍(实测串一直带 `(Asia/Shanghai)`,这是防御分支)**:
    死亡时刻是北京钟,而平台墙钟是本地(快 2~3h)⇒ 退回北京解释会把重置时刻算**早** 2~3 小时
    ⇒ 停摆窗提前解除 ⇒ **少停不多停**。方向是安全的:早解除只会让 watchdog 早点恢复报警
    (多报),晚解除才会静默真卡死(红线 9 禁的正是后者)。故不为这个分支加硬编码时区。
    """
    if not cause or not _QUOTA_PAUSE_CAUSE_RE.search(cause):
        return None
    m = _RESET_RE.search(cause)
    if m is None:
        return None
    tz_name = m.group("tz") or default_tz
    try:
        tz: _dt.tzinfo = ZoneInfo(tz_name) if tz_name else (now.tzinfo or _dt.UTC)
    except Exception:  # noqa: BLE001 · tzdata 缺失 / 名字打错 ⇒ 退回死亡时刻的时区(仍可用)
        tz = now.tzinfo or _dt.UTC
    hour = int(m.group("h")) % 12
    if (m.group("ap") or "").lower() == "pm":
        hour += 12
    minute = int(m.group("min") or 0)
    local_now = now.astimezone(tz)
    mon_s = (m.group("mon") or "")[:3].lower()
    if mon_s in _MONTHS and m.group("day"):
        # 带日期:年份串里没有 ⇒ 用死亡那年;跨年(12 月死 / 1 月重置)才 +1
        month, day = _MONTHS[mon_s], int(m.group("day"))
        try:
            until = _dt.datetime(local_now.year, month, day, hour, minute, tzinfo=tz)
        except ValueError:  # 2 月 30 号这种(串坏了)
            return None
        if until < local_now:
            try:
                until = until.replace(year=local_now.year + 1)
            except ValueError:
                return None
    else:
        # 不带日期:取死亡时刻之后**最近的一次**该墙钟(当日已过则次日)
        until = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if until <= local_now:
            until += _dt.timedelta(days=1)
    if not (local_now < until <= local_now + _dt.timedelta(days=_MAX_PAUSE_DAYS)):
        logger.warning(
            f"ops_pause · 限额重置解析出荒唐窗口({until.isoformat()} vs 死于 "
            f"{local_now.isoformat()})⇒ 当没解析出来(错的 until 会静默守护到那天)"
        )
        return None
    return until


def declare_quota_pause(
    *, cause: str, now: _dt.datetime | None = None, task_name: str = ALL_TASKS
) -> dict[str, Any] | None:
    """限额死因 ⇒ 自动登记停摆(`declared_by='quota_parser'`)· 非限额返 None.

    返 `{'created': bool, 'paused_until': …, 'reason': …}`;
    **`created=False` = 同一个停摆窗已经登记过** —— 6 例死亡不该变成 6 行停摆
    (那只是把卡面的冗余搬进表里)。调用方据此判「这是不是那条新信息」。
    """
    n = now or _dt.datetime.now(_dt.UTC)
    until = parse_quota_reset(cause, now=n)
    if until is None:
        return None
    reason = f"限额停摆(机械解析死因)· {cause.strip()}"[:400]
    # 同窗去重:已有 quota_parser 的生效行且到期时刻一致(容忍 1 分钟)⇒ 不重复登记
    for row in active_pauses(n):
        if str(row.get("declared_by")) != "quota_parser":
            continue
        prev = row.get("paused_until")
        if isinstance(prev, _dt.datetime) and abs((prev - until).total_seconds()) <= 60:
            return {"created": False, "paused_until": until, "reason": reason}
    out = declare_pause(
        task_name=task_name, until=until, reason=reason, declared_by="quota_parser", start=n
    )
    return {"created": True, "paused_until": until, "reason": reason, **out}


def paused_banner_line(now: _dt.datetime | None = None) -> str | None:
    """停摆窗内的**一行**卡面横幅 · 没有生效停摆返 None(不许硬塞一行空话).

    W2-B 在 `council_watchdog` 的 `sentinel_card_guard` / `council_final_state_guard` 调它:
    停摆期间那两张卡仍会推(机械兜底照做),但读卡的人必须一眼看到
    **「LLM 层现在整段不活,下面这些是机器算的」**,而不是以为庭/哨兵给了结论。
    """
    rows = active_pauses(now)
    if not rows:
        return None
    row = max(rows, key=lambda r: r.get("paused_until") or _dt.datetime.min.replace(tzinfo=_dt.UTC))
    until = row.get("paused_until")
    if not isinstance(until, _dt.datetime):
        return None
    who = str(row.get("declared_by") or "")
    kind = "额度限额" if who == "quota_parser" else "人为停机"
    scope = (
        "全部 Cowork 任务" if str(row.get("task_name")) == ALL_TASKS else str(row.get("task_name"))
    )
    return (
        f"⛔ **LLM 层停摆至 {until.astimezone(_CN_TZ):%m-%d %H:%M}(北京)· 以下为机械兜底** "
        f"—— {kind} · {scope} · 登记方 {who or '未知'}"
    )


def declare_pause(
    *,
    task_name: str,
    hours: float | None = None,
    reason: str,
    declared_by: str = "owner",
    start: _dt.datetime | None = None,
    until: _dt.datetime | None = None,
) -> dict[str, Any]:
    """登记一次人为暂停 · 返回落库行摘要.

    二选一给窗口:`hours`(人手登记 · 想「停 6 小时」)或 `until`(机械登记 · 已知重置**时刻**)。
    🔴 PLAN 8.1 加 `until` 而不是让调用方自己换算成小时:`(until-now)/3600` 再乘回去是
    **一次浮点往返**,登记出来的到期时刻会比死因串里那个墙钟差几微秒 —— 一个自称精确
    却对不上原串的时刻,事后查账时没人分得清是解析错了还是本来就这样。
    `task_name='*'` 表示全部任务。
    """
    if (hours is None) == (until is None):
        raise ValueError("hours / until 必须二选一(两个都给或都不给 = 窗口没定义)")
    if len((reason or "").strip()) < 4:
        raise ValueError("reason ≥4 字(一个字的理由等于没有理由 · 事后查不出发生过什么)")
    s = start or _dt.datetime.now(_dt.UTC)
    end = s + _dt.timedelta(hours=hours) if hours is not None else until
    assert end is not None  # noqa: S101 · 上面的二选一已保证
    if end <= s:
        raise ValueError("窗口必须朝前 —— 无期/倒挂的暂停就是永久静默(红线 9)")
    with db_session() as conn:
        row = conn.execute(
            "INSERT INTO ops_pause (task_name, paused_from, paused_until, reason, declared_by) "
            "VALUES (%(t)s, %(s)s, %(u)s, %(r)s, %(b)s) "
            "RETURNING id, task_name, paused_from, paused_until, reason",
            {
                "t": task_name,
                "s": s,
                "u": end,
                "r": reason.strip(),
                "b": declared_by,
            },
        ).fetchone()
    out = dict(row) if row else {}
    logger.info(f"ops_pause 登记 · {task_name} · 至 {end.isoformat()} · {reason.strip()[:40]}")
    return out


def paused_task_names(now: _dt.datetime | None = None) -> set[str]:
    """当前生效的暂停任务名集合(含 `'*'`)· 取数失败返空集.

    🔴 **失败必须返空集(= 不抑制任何告警)**,不能返「全部暂停」——
    守护的降级方向只能朝「多报」,不能朝「不报」。
    """
    n = now or _dt.datetime.now(_dt.UTC)
    try:
        with db_session() as conn:
            rows = conn.execute(
                "SELECT task_name FROM ops_pause "
                "WHERE paused_from <= %(n)s AND paused_until > %(n)s",
                {"n": n},
            ).fetchall()
        return {str(r["task_name"] if isinstance(r, dict) else r[0]) for r in rows}
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不抑制(降级只朝多报)
        logger.warning(f"ops_pause 读取失败 · 本轮不抑制任何告警 · {type(e).__name__}: {e}")
        return set()


def is_paused(task_name: str, now: _dt.datetime | None = None) -> bool:
    names = paused_task_names(now)
    return ALL_TASKS in names or task_name in names


def active_pauses(now: _dt.datetime | None = None) -> list[dict[str, Any]]:
    """当前生效的暂停明细(18:20 日报用 · 暂停本身必须看得见,不是藏起来)."""
    n = now or _dt.datetime.now(_dt.UTC)
    try:
        with db_session() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT task_name, paused_from, paused_until, reason, declared_by "
                    "FROM ops_pause WHERE paused_from <= %(n)s AND paused_until > %(n)s "
                    "ORDER BY paused_until",
                    {"n": n},
                ).fetchall()
            ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_pause 明细读取失败 · {type(e).__name__}: {e}")
        return []


def due_makeup_pauses(
    now: _dt.datetime | None = None, *, lag_min: int = 5, horizon_min: int = 180
) -> list[dict[str, Any]]:
    """PLAN 8.2 · 刚到期的停摆窗(补跑清单卡的触发面)· 读失败返 [](不推卡,下一轮重试).

    `lag_min` = 到期后等几分钟才推(重置那一刻额度还没真回来,推早了让人去补一个补不了的东西)·
    `horizon_min` = 只看最近这么久内到期的(3h 足够覆盖 5 分钟一轮的 job 的任何抖动;
    再往前的窗早就推过卡了,去重键在告警侧)。
    """
    n = now or _dt.datetime.now(_dt.UTC)
    hi = n - _dt.timedelta(minutes=lag_min)
    lo = n - _dt.timedelta(minutes=horizon_min)
    try:
        with db_session() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT task_name, paused_from, paused_until, reason, declared_by "
                    "FROM ops_pause WHERE paused_until > %(lo)s AND paused_until <= %(hi)s "
                    "ORDER BY paused_until",
                    {"lo": lo, "hi": hi},
                ).fetchall()
            ]
    except Exception as e:  # noqa: BLE001 · 观测件不许成为新故障源
        logger.warning(f"ops_pause 到期窗读取失败 · {type(e).__name__}: {e}")
        return []


__all__ = [
    "ALL_TASKS",
    "active_pauses",
    "declare_pause",
    "due_makeup_pauses",
    "declare_quota_pause",
    "is_paused",
    "parse_quota_reset",
    "paused_banner_line",
    "paused_task_names",
]
