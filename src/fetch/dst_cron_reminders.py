"""海外夏令时(DST)切换提醒 · 定时任务 cron 需手动 ±1h(DEC-156 §5 部署不变量 · DEC-218 D1 按声明时区收窄 · DEC-258 两套载体)

DEC-258(2026-10-02):七条现役任务搬到 Claude Code Desktop 本地定时任务并**全部按 UTC+11 写 cron**
⇒ 10-04 切换当天「要改的任务表」为空;本卡仍发一张(载体不静默 · 红线 9),内容改为「无需改 · 请核 09:00 对账 drift=0」。
计数与清单都从 `task_runner_registry` / `schedule_expected.yaml` 现算,不再只数 Cowork 注册表。

DEC-156(2026-06-28)用户搬家新加坡(UTC+8)→海外东部后选方案 A(保留海外本地显示)。
代码侧已 today_cn/now_cn 永久免疫时区+DST,但 **Cowork 定时任务的 cron 由 Cowork
app daemon 按 OS 本地时区评估 · 无法免疫 DST** → 每年两次夏令时切换须手动调整。
DEC-218 D1 起每个任务在 `config/schedule_expected.yaml` 声明 cron 按哪个时区写(`tz`),
**只有声明时区 ≠ 切换后时区的那几条要改**(清单与「不改将在几点跑」由本模块现算,不手写):

- **10 月初(首个周日)进入 UTC+11(UTC+11 · 比北京快 3h)** → 按 UTC+10 写的各 +1 小时
- **4 月初(首个周日)退出回 UTC+10(UTC+10 · 比北京快 2h)** → 按 UTC+11 写的各 -1 小时

边界(同 DEC-071 reminder 范式 · 红线 7/8):
- **仅提醒** · 0 LLM 纯 cron + 飞书推送 · 不自动改 cron(Cowork app 操作是用户那一侧)
- 自愈:窗口期(4/10 月 day 1-10)日频 dispatcher + 首个周日窗口守卫 + alert_history 幂等
  · 错过当天 → 宽限 3 天内次日补发 · 停机回来仍补 · 已 sent 不重发 · 幂等检查失败照发
- 年度循环:alert_key 含 year → 每年各发一次 · 次年自动再发(对比 DEC-071 一次性窗口)
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.feishu.alerts import _safe_send
from src.feishu.client import CardPayload
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# 错过 fire 日后的补发宽限(日历日)· 覆盖周末/连续停机
_GRACE_DAYS = 3


def _count_cowork_crons() -> int | None:
    """两套注册表里 enabled 且带 cron 的任务数(DEC-163 批 3 治本 · DEC-258 改读 `task_runner_registry`).

    原硬编码「15 个 cron」是 DEC-156 时点快照;现从两套注册表合并计数(每任务取 yaml 声明的 runner 那条)。
    读失败返 None(调用方文案降级 · 提醒照发 · 哲学 7 漏提醒比错数字严重)。
    """
    try:
        from src.scheduler.task_runner_registry import read_all_task_regs

        merged, readable = read_all_task_regs()
        if not any(readable.values()):
            return None
        n = sum(1 for t in merged.values() if t.enabled and t.cron)
        return n or None
    except Exception as e:  # noqa: BLE001 · 计数失败绝不阻塞提醒
        logger.warning(f"DST reminder · 注册表 cron 计数失败(文案降级)· {type(e).__name__}: {e}")
        return None


def _cron_count_label() -> str:
    """「N 个」或降级「全部(以 UI 为准)」· 供文案插值."""
    n = _count_cowork_crons()
    return f"{n} 个" if n is not None else "全部(注册表读取失败 · 以 UI 实际清单为准)"


def _offset_probe(switch_day: date | None) -> datetime:
    """取本地时差的时刻:切换日当天正午(本地)· 未给 ⇒ 此刻.

    🔴 2026-10-04 修:原用 `datetime.now(UTC)` ⇒ 只有在切换日当天调用才对;提前生成(或单测在 10 月生成 4 月的卡)
    时拿到的是**此刻**的时差,4 月卡会把「按 UTC+11 写的任务要 −1」说成「已按 UTC+10 写 · 无需改」。
    """
    from datetime import UTC, datetime, time
    from zoneinfo import ZoneInfo

    if switch_day is None:
        return datetime.now(UTC)
    return datetime.combine(
        switch_day, time(12, 0), tzinfo=ZoneInfo("Asia/Shanghai")
    ).astimezone(UTC)


def _new_cron_table_lines(switch_day: date | None = None) -> list[str]:
    """🔴 PLAN 8.6 / DEC-210(L6 F-08)· 切换后每个任务**应该改成的 cron 值**.

    ## 为什么本卡要多带这一段

    10-04 09:00 那一分钟本卡与 `schedule_reconcile` 的漂移卡**各推一张 urgent**,
    说的是同一件事。合并的方向是:切换日由**本卡**当唯一载体,
    而漂移卡里唯一**可操作**的内容就是这张表(「改成多少」比「差了多少」有用)。
    对账侧只摘掉「这次切换解释得了」的那批 ±1h 漂移,`unknown`/`missing` 照报
    (见 `schedule_reconcile.filter_dst_explained_drifts`)—— 合并的是载体不是信息。

    取数失败返 [](卡照发 · 哲学 7:漏提醒比少一段附表严重得多)。
    """
    try:
        from src.fetch.schedule_reconcile import (
            build_dst_cron_table,
            load_expected,
            local_offset_hours,
        )

        expected, _ignore, _pending, tz_map = load_expected()
        # 切换日当天调本函数时,本地偏移**已经是新的** ⇒ 直接现查即可,不必再推算;
        # DEC-218 D1:按新时区写的任务(tz 已等于新偏移)不进表 —— 10 月 4 日只剩 endgame_plan / _am
        return build_dst_cron_table(
            expected, local_offset_hours(_offset_probe(switch_day)), tz_map
        )
    except Exception as e:  # noqa: BLE001 · 附表取不到绝不阻塞提醒本体
        logger.warning(f"DST reminder · 新 cron 值表生成失败(卡照发)· {type(e).__name__}: {e}")
        return []


def _unchanged_preview_lines(switch_day: date | None = None) -> list[str]:
    """不改 cron 的话切换后各任务在北京几点跑(与 `_new_cron_table_lines` 同一批任务)· 取数失败返 []."""
    try:
        from src.fetch.schedule_reconcile import (
            build_dst_unchanged_preview,
            load_expected,
            local_offset_hours,
        )

        expected, _ignore, _pending, tz_map = load_expected()
        return build_dst_unchanged_preview(
            expected, local_offset_hours(_offset_probe(switch_day)), tz_map
        )
    except Exception as e:  # noqa: BLE001 · 附表取不到绝不阻塞提醒本体
        logger.warning(f"DST reminder · 错序面生成失败(卡照发)· {type(e).__name__}: {e}")
        return []


#: 海外东部 DST 切换都发生在本地 02:00(10 月 02:00 UTC+10 → 03:00 UTC+11 跳过一小时;4 月 03:00 UTC+11 → 02:00 UTC+10 重复一小时)
DST_SWITCH_LOCAL_HOUR = 2


def _cron_hours(cron: str | None) -> set[int]:
    """5 字段 cron 的小时集合(只认逗号表 / 单值 / `*`;范围与步长按保守读作全部小时)."""
    if not cron:
        return set()
    parts = cron.split()
    if len(parts) < 2:
        return set()
    hf = parts[1]
    if hf == "*" or "/" in hf or "-" in hf:
        return set(range(24))
    out: set[int] = set()
    for tok in hf.split(","):
        if tok.strip().isdigit():
            out.add(int(tok))
    return out


def dst_gap_slot_lines(tasks: dict[str, Any], month: int) -> list[str]:
    """切换日**本地 02:xx 不存在 / 出现两次**的槽(2026-10-03 复审抓到 · `night_chain_trunk` `0 2 * * *` 10-04 当日不 fire,
    注册表 `nextRunAt` 直接跳到 10-05;两套调度器都按 OS 本地评估 cron)· 纯函数 · 返卡面行(没有命中返 []).

    `tasks` = `{task: ExpectedTask | 带 .cron 的对象 | cron 字符串}`;10 月 = 跳过(当日不 fire)· 4 月 = 重复(可能 fire 两次)。
    """
    hit: list[str] = []
    for name in sorted(tasks):
        obj = tasks[name]
        cron = obj if isinstance(obj, str) else getattr(obj, "cron", None)
        hours = _cron_hours(cron)
        if DST_SWITCH_LOCAL_HOUR in hours and hours != set(range(24)):
            hit.append(f"`{name}`(`{cron}`)")
    if not hit:
        return []
    if month == 10:
        return [
            f"⚠️ **切换日 {DST_SWITCH_LOCAL_HOUR:02d}:00~{DST_SWITCH_LOCAL_HOUR:02d}:59 本地时刻不存在** ⇒ 这些槽**今天不 fire**"
            f"(注册表 nextRunAt 直接跳到次日 · 多槽任务的后续槽照常 · 单槽任务靠重试槽 / 次日 Run now):{' · '.join(hit)}",
        ]
    return [
        f"⚠️ **回退日 {DST_SWITCH_LOCAL_HOUR:02d}:00~{DST_SWITCH_LOCAL_HOUR:02d}:59 本地时刻出现两次** ⇒ 这些槽**可能 fire 两次**"
        f"(第二次按各自 ckpt 一行退):{' · '.join(hit)}",
    ]


def _gap_slot_lines(month: int) -> list[str]:
    """切换日不存在 / 重复小时里的槽 · 期望表取不到返 [](卡照发)."""
    try:
        from src.scheduler.task_runner_registry import load_expected as _load_expected_full

        exp = _load_expected_full()
        return dst_gap_slot_lines(dict(exp.tasks), month)
    except Exception as e:  # noqa: BLE001 · 附表取不到绝不阻塞提醒本体
        logger.warning(f"DST reminder · 跳过小时槽清单生成失败(卡照发)· {type(e).__name__}: {e}")
        return []


def is_dst_switch_day(d: date) -> bool:
    """今天是不是**切换日本身**(4/10 月首个周日)· 纯日期判据 · 零 IO.

    🔴 PLAN 8.6 · 「切换日两张 urgent 合成一张」的判据必须是**这个**,不能是
    「本卡今天会不会发」——后者在宽限窗(+1~+3 天)里仍为真,而那几天本卡因
    `_already_sent` 幂等**不会再发**;拿它当判据会把漂移卡也一起摘掉 ⇒
    **切换后三天完全静默**,而那正是「cron 还没改」最需要被喊的三天(红线 9)。
    也不能靠「谁先跑」——两个 job 同在 09:00,同分钟内的先后不保证。
    """
    return d.month in (4, 10) and d == _first_sunday(d.year, d.month)


def _first_sunday(year: int, month: int) -> date:
    """该年月的第一个周日(海外 DST 切换日恒为首个周日)· date.weekday() Mon=0..Sun=6"""
    first = date(year, month, 1)
    offset = (6 - first.weekday()) % 7
    return first + timedelta(days=offset)


def _send_reminder(key: str, title: str, lines: list[str], guidance: list[str]) -> None:
    payload = CardPayload(
        template="E",
        urgency="urgent",  # 日历提醒 · 错过 = Cowork 全天分析时刻偏 1h · urgent 合理(非恒态噪声)
        title=title,
        info_lines=lines,
        guidance=guidance,
        project_action_block=(
            "⚡ **海外夏令时切换 · 定时任务 cron 手动调整提醒**(DEC-156 §5 部署不变量 · DEC-258 两套载体)\n\n"
            "**根因**:Claude 桌面 app 的两套调度器(Claude Code 本地任务 / Cowork)都按 OS 本地时区评估 cron,无法免疫 DST;"
            "代码侧(today_cn/now_cn/本地 APScheduler)已永久免疫,**只有声明时区 ≠ 新时区的 cron 需手动调**"
            f"(清单见卡内 · 两套注册表现有 {_cron_count_label()} enabled cron)。\n\n"
            "**单一真相**:`config/schedule_expected.yaml`(每条带 `runner` / `cron` / `tz` · DEC-258)"
            "· 或直接找 Claude 按当前注册表算好新表。\n"
            "**改法**:Claude Code 本地任务 → Code 会话 `update_scheduled_task` 或 Routines 页;Cowork 残留任务 → UI 改。"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key=key)
    logger.info(f"DST cron reminder sent · {key}")


def _already_sent(alert_key: str) -> bool:
    """alert_history 幂等检查 · 只认 delivery_status='sent'(failed 行次日重试自愈)

    检查自身失败 → 返回 False 照发(红线 9 · 载体不静默:漏一张切换提醒的代价远大于重复一张)。
    """
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            row = conn.execute(
                "SELECT 1 FROM alert_history "
                "WHERE alert_key = %s AND delivery_status = 'sent' LIMIT 1",
                (alert_key,),
            ).fetchone()
            return row is not None
    except Exception as e:  # noqa: BLE001 · 幂等检查失败不阻塞提醒
        logger.warning(
            f"DST cron dispatcher · alert_history 幂等检查失败(照发防漏)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
        return False


def _build_reminder(today: date) -> tuple[str, str, list[str], list[str]] | None:
    """今天若落在 4/10 月首个周日窗口内 → 返回 (key, title, lines, guidance);否则 None"""
    if today.month not in (4, 10):
        return None
    first_sun = _first_sunday(today.year, today.month)
    if not (first_sun <= today <= first_sun + timedelta(days=_GRACE_DAYS)):
        return None

    late_note: list[str] = (
        [] if today == first_sun else [f"⚠️ 原定 {first_sun}(首个周日)· 停机补发(宽限窗内)"]
    )
    # 🔴 DEC-218 D1(2026-09-04):先算「切换后哪几条要改」(按 `schedule_expected.yaml` 的 tz),
    #    标题里的数就是这张表的长度 —— 六个夜链/周任务按 UTC+11 写后,10 月 4 日只剩 `endgame_plan` /
    #    `endgame_plan_am` 两条要 +1h;表取不到(=[])才退回「全部 enabled 计数」的旧文案。
    table = _new_cron_table_lines(first_sun)
    # DEC-258:表为空 = 全部任务已按新时区写 ⇒ 本卡仍发(载体不静默),但标题与操作改成「无需改 · 核对账」
    none_to_change = not table
    n_label = f"{len(table)} 个" if table else "0 个"
    if today.month == 10:
        key = f"dst_cron_adjust_{today.year}_oct"
        title = (
            "🕐 海外今日进入夏令时(UTC+11)· 定时任务 cron 全部已按 UTC+11 写 · 无需改 · 请核 09:00 对账卡 drift=0"
            if none_to_change
            else f"🕐 海外今日进入夏令时(UTC+11)· 定时任务需改 {n_label} cron 各 +1 小时(按 UTC+11 写的不动)"
        )
        lines = late_note + [
            f"今天 {first_sun} = 海外东部进入夏令时 UTC+11(UTC+11 · 比北京快 3 小时)",
            (
                "两套调度器都按 OS 本地评估 cron → 按 UTC+11 写的任务从今天起正好对上北京目标(此前晚 1 小时的过渡期结束)"
                if none_to_change
                else f"调度器按 OS 本地评估 cron → 按 UTC+10 写的 {n_label}任务现在比北京目标早 1h(按 UTC+11 写的正好对上)"
            ),
            (
                "**操作:不用改任何 cron**;看 09:00 `schedule_reconcile` 对账卡不再出现即确认"
                if none_to_change
                else f"**操作:把下表 {n_label}任务的 cron 小时数 +1**(按 UTC+11 写的不动)"
            ),
        ]
    else:
        key = f"dst_cron_adjust_{today.year}_apr"
        title = (
            "🕐 海外今日退出夏令时(回 UTC+10)· 定时任务 cron 全部已按 UTC+10 写 · 无需改 · 请核 09:00 对账卡 drift=0"
            if none_to_change
            else f"🕐 海外今日退出夏令时(回 UTC+10)· 定时任务需改 {n_label} cron 各 -1 小时(按 UTC+10 写的不动)"
        )
        lines = late_note + [
            f"今天 {first_sun} = 海外东部退出夏令时回 UTC+10(UTC+10 · 比北京快 2 小时)",
            (
                "两套调度器都按 OS 本地评估 cron → 按 UTC+10 写的任务从今天起正好对上北京目标"
                if none_to_change
                else "调度器按 OS 本地评估 cron → 按 UTC+11 写的任务现在比北京目标晚 1h(按 UTC+10 写的正好对上)"
            ),
            (
                "**操作:不用改任何 cron**;看 09:00 `schedule_reconcile` 对账卡不再出现即确认"
                if none_to_change
                else f"**操作:把下表 {n_label}任务的 cron 小时数 -1**(按 UTC+10 写的不动)"
            ),
        ]
    # 🔴 PLAN 8.6 · 把漂移卡里唯一可操作的内容(新 cron 值表)并进来 ——
    #    切换日两张 urgent 合成一张,本卡是那一张(对账侧只摘 ±1h 那批,其余照报)
    if table:
        lines = [*lines, f"**逐任务新 cron 值(共 {len(table)} 个 · 照抄)**:", *table[:20]]
    # 2026-10-03 复审:切换日本地 02:xx 不存在(10 月)/ 出现两次(4 月)的槽 —— 与「+1h」是两件事,此前没人提
    lines = [*lines, *_gap_slot_lines(today.month)]
    preview = _unchanged_preview_lines(first_sun)
    if preview:
        lines = [*lines, "**不改的话**(现算 · 这几天真实的北京跑点):", *preview[:20]]
    guidance = [
        "1. Claude Code 本地任务:Code 会话 `update_scheduled_task` 或 Routines 页改 cron;Cowork 残留任务:UI 改(只列要改的)",
        "2. 上表已按当前偏移算好每个任务的新 cron 值;单一真相 = `config/schedule_expected.yaml`(runner / cron / tz)",
        "3. 改完核对:次日 09:00 对账卡不再出现(注册表 cron 逐字 = yaml cron)",
        # 错序面与前瞻卡同源,**从期望集现算**(`schedule_reconcile.build_dst_unchanged_preview`)——
        # 手写时刻清单在 DEC-218 重排夜链后一条都不成立而卡照推(2026-09-18 #692 审计抓到)
        "🔴 **改完之前**:上面「不改将在」那一列就是今天起真实的北京跑点 —— 偏早的读到上一份就绪包 / 证据包,"
        "偏晚的可能越过执行窗(09:25 竞价 / 14:30 尾盘)。**今天(周日)改完最稳。**",
    ]
    return key, title, lines, guidance


@scheduled_job(
    trigger="cron",
    operation="dst_cron_reminder_dispatch",
    # 仅 4/10 月前 10 天日频跑(首个周日恒在 day 1-7 · +grace3 ≤ day10)· 09:00 北京
    # misfire 86400:当日 09:00 错过(停机)→ 当日内补 · 跨日由次日 fire + 宽限窗补
    misfire_grace_time=86400,
    month="4,10",
    day="1-10",
    hour=9,
    minute=0,
)
def job_dst_cron_reminder_dispatch() -> dict[str, Any]:
    """窗口期日频 dispatcher · 4/10 月首个周日(±宽限)发 DST cron 调整提醒 · alert_history 幂等"""
    today = today_cn()
    built = _build_reminder(today)
    if built is None:
        return {"dispatched": [], "date": today.isoformat()}
    key, title, lines, guidance = built
    if _already_sent(key):
        logger.info(f"DST cron dispatcher · already_sent skip · {key}")
        return {"dispatched": [], "skipped": [key], "date": today.isoformat()}
    _send_reminder(key, title, lines, guidance)
    return {"dispatched": [key], "date": today.isoformat()}


__all__ = ["job_dst_cron_reminder_dispatch"]
