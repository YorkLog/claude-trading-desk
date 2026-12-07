"""LLM 定时任务时刻表对账 + DST 哨兵(DEC-171 批1 ① · R1 §2.2 根修路线 2 · DEC-258 2026-10-02 载体改线)

## DEC-258(2026-10-02)改了什么

- 注册表读口 = `task_runner_registry`(Cowork + Claude Code 两套同构 · 按任务 yaml 声明的 `runner` 取);
- 对账的第一把尺改成 **注册表 cron 原文 ↔ `schedule_expected.yaml` 的 `cron` 逐字比**(`cron_text_check`);
  yaml 自己的 `cron + tz → beijing` 换算仍核一遍(`static_check` · 表自相矛盾也报);
- 新增 **双载体同时启用**告警(`dual_enabled`:yaml 说 claude_code,而 Cowork 注册表里同名任务仍 enabled ⇒
  同一夜两套各 fire 一次 —— 切换日用户在 Cowork UI 没 disable 完就会出现);
- 新增 **停用名单被启用**告警(`ignored_enabled` · 2026-10-03 补):yaml `ignore` 的语义是「已知且应当停着」
  (DEC-260 合一前的 `mainline_review` / `daily_council` · 封存 · 退役 · 一次性测试),`static_check` 对它们整类跳过 ⇒
  Routines 页一个开关被误点回 Active 不会有任何告警,而 `mainline_review` 与 `night_chain_trunk` 同为 02:00 起跑 ⇒ 同夜双跑;
- DST 前瞻卡只在「有任务要改 cron」时推(七条全按 UTC+11 写后 10-04 这张表为空 ⇒ 不推空卡;切换日的确认
  由 `dst_cron_reminders` 一张卡承担)。

⚠️ DEC-171 钦定(2026-08-01)· 批1 时区取证结论(BATCH1-LOG.md ①):
- Cowork cron = 机器本地墙钟解释(当前 UTC+10=UTC+10 · 16/16 任务 fire 历史零反例)
- Layer2 schema 无 timezone 字段 · 官方 Help Center 确认无钉定能力 → 钉 Asia/Shanghai 不可行
- 2026-10-04 本地切 UTC+11(UTC+11)→ 全部 Cowork cron 北京时刻提前 1h · 须 UI 批量 +1h
- 本地 pm2 scheduler 已钉 timezone="Asia/Shanghai"(src/scheduler/main.py)· 本 job 自身 DST 免疫
重大变更需用户当场拍板 · 不允许凭感觉删除 · 详 docs/decisions/DEC-171-v4-redesign-charter-2026-08-01.md §6

三层结构(early_footprint 范式):
- 数据层:Layer2 scheduled-tasks.json 只读发现(铁律 31 v4:本模块绝不写 Layer2)
- 纯函数层:cron 解析 / 本地→北京映射 / 环形漂移 / DST 切换点扫描(全可单测零 IO)
- 编排层:run_schedule_reconcile() + @scheduled_job 每日 09:00 北京(含周末 · DST 切换在周日)

两类检查:
- 静态:cron(本地)按**该任务声明的 tz**(`schedule_expected.yaml` · DEC-218 D1;未声明按当前 OS 偏移)
  映射北京时刻 vs 期望集 → DST 切换当天 09:00 即报,不等 fire
- 动态:lastScheduledFor(UTC)映射北京 vs 期望集 → 与静态互证(lastScheduledFor 是排程点,
  对 catch-up 补 fire 与启动 jitter 天然免疫)
另:DST 切换前 7 天起每日推「新 cron 清单」前瞻卡(R1 §2.2-2)。
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_LOCAL = ZoneInfo("Asia/Shanghai")
_BEIJING_OFFSET_H = 8
_EXPECTED_CONFIG_PATH = Path("config/schedule_expected.yaml")

# 告警阈:30 分钟(2026-08-01 实测 16 任务启动 jitter 1m17s-10m32s · 3× 最大实测值)
DRIFT_ALERT_THRESHOLD_MIN = 30
# DST 前瞻窗:切换前 ≤7 天每日推新 cron 清单卡(R1 §2.2-2)
DST_WARN_DAYS = 7
# 动态检查只看最近 8 天内的排程点(周任务一周一 fire)
_DYNAMIC_LOOKBACK_DAYS = 8


# ============================================================================
# 数据层(只读)
# ============================================================================


def discover_layer2_path() -> Path | None:
    """发现 Layer2 scheduled-tasks.json(多 session 目录取 mtime 最新)· 只读

    ⚠️ 2026-08-11 治本 · base 路径必须走 DEC-162 P1-1 的 5 级 resolver,不能只认 $APPDATA。
    %APPDATA%\\Claude 是指向 MSIX LocalCache 的 reparse 点,**开机 autostart 拉起的 pm2 daemon
    跟不动**(包外进程 · Claude app 激活包 VFS 前就已启动)⇒ 本函数恒返 None ⇒ 对账 job
    每天 09:00 软失败「Layer2 未发现」= cron 漂移守护 100% 失明,而 2026-10-04 DST 批量改 cron
    正要靠它。实证:同一 pm2 进程内 funnel_jobs._cowork_layer2_task_enabled 读得到(它走了
    LocalCache 兜底),本函数读不到 —— 差别只在 resolver。DEC-162 治了 funnel_jobs 一处,
    本模块是同病的另一个患者(与 FIXPLAN 5.3「db/fetch/feishu 同病」同型教训)。
    重大变更需用户当场拍板 · 详 docs/decisions/DEC-162-*.md
    """
    from src.scheduler.funnel_jobs import _resolve_cowork_layer2_base  # 局部 import 防循环

    root = _resolve_cowork_layer2_base()
    if not root.is_dir():
        return None
    candidates = list(root.glob("*/*/scheduled-tasks.json"))
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def load_layer2_tasks(path: Path) -> list[dict[str, Any]]:
    """读 Layer2 注册表 · 返回 scheduledTasks 数组(容错:缺键返空)"""
    data = json.loads(path.read_text(encoding="utf-8"))
    tasks = data.get("scheduledTasks", [])
    return tasks if isinstance(tasks, list) else []


#: `tz` 字段的合法值 → 本地偏移小时(DEC-218 D1 · 2026-09-04)
_TZ_OFFSET_H: dict[str, float] = {"UTC+10": 10.0, "UTC+11": 11.0}


def load_expected(
    path: Path = _EXPECTED_CONFIG_PATH,
) -> tuple[dict[str, str], set[str], set[str], dict[str, str]]:
    """读期望集 yaml → ({task_id: 'HH:MM'}, ignore 集合, pending 集合, {task_id: tz})

    tz(DEC-218 D1):这条 cron 的墙钟按哪个本地时区写(UTC+10 / UTC+11)。没写 = 按「今天」的偏移换算
    (旧行为)。写了 = 静态对账按它换算 ⇒ 按 UTC+11 写的任务在 10 月 4 日前实际晚 1 小时是已接受的过渡,
    不当漂移报;DST 提醒卡只列「与新时区不一致」的任务。非法值当没写并 warning。

    pending: true(DEC-171 批2)= 期望已钦定但 Layer2 尚待用户 UI 建立:
    缺失不报 missing(防上线周末前每日误报);一旦建立即正常对账(自动毕业,
    毕业后应把 yaml 里 pending 标记删掉——哨兵不强制,靠上线 runbook 项)。
    """
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    tasks_raw = raw.get("tasks") or {}
    expected = {str(k): str(v["beijing"]) for k, v in tasks_raw.items()}
    ignore = {str(x) for x in (raw.get("ignore") or [])}
    pending = {str(k) for k, v in tasks_raw.items() if isinstance(v, dict) and v.get("pending")}
    tz_map: dict[str, str] = {}
    for k, v in tasks_raw.items():
        tz = str(v.get("tz") or "").upper() if isinstance(v, dict) else ""
        if not tz:
            continue
        if tz not in _TZ_OFFSET_H:
            logger.warning(
                f"schedule_expected · {k} 的 tz={tz!r} 不在 {sorted(_TZ_OFFSET_H)} ⇒ 当没写"
            )
            continue
        tz_map[str(k)] = tz
    return expected, ignore, pending, tz_map


# ============================================================================
# 纯函数层(零 IO · 全单测)
# ============================================================================


def parse_cron_hm(cron: str) -> tuple[int, int] | None:
    """5 字段 cron 提取 (hour, minute) · 任一为非纯数字(* 或列表)返 None"""
    parts = cron.strip().split()
    if len(parts) != 5:
        return None
    minute_s, hour_s = parts[0], parts[1]
    if not (minute_s.isdigit() and hour_s.isdigit()):
        return None
    minute, hour = int(minute_s), int(hour_s)
    if not (0 <= minute <= 59 and 0 <= hour <= 23):
        return None
    return hour, minute


def parse_cron_slots(cron: str) -> list[tuple[int, int]] | None:
    """5 字段 cron 提取全部 (hour, minute) 槽(DEC-218 D1 多时槽:小时字段允许逗号表 `2,4`).

    分钟必须纯数字(多槽同分钟 · DEC-218 §5 表);小时为纯数字或逗号分隔的纯数字;
    其余(* / 步进 / 区间)返 None。单槽 cron 等价于 `[parse_cron_hm(cron)]`。
    """
    parts = cron.strip().split()
    if len(parts) != 5:
        return None
    minute_s, hour_s = parts[0], parts[1]
    if not minute_s.isdigit():
        return None
    minute = int(minute_s)
    if not 0 <= minute <= 59:
        return None
    hours: list[int] = []
    for h in hour_s.split(","):
        if not h.isdigit() or not 0 <= int(h) <= 23:
            return None
        hours.append(int(h))
    return [(h, minute) for h in sorted(set(hours))]


def expected_slots(hm_list: str) -> list[int]:
    """期望集 `beijing` 字段 → 当日分钟数列表(`'01:30,03:30'` 多槽 · 单槽即一元)."""
    return [hm_to_minutes(x.strip()) for x in str(hm_list).split(",") if x.strip()]


def slots_drift_minutes(actual: list[int], expected: list[int]) -> int:
    """两组槽的对称最大最近距离(Hausdorff · 环形钟面).

    每个实际槽找最近期望槽、每个期望槽找最近实际槽,取最大。槽数不等时(cron 三槽 · 期望一槽)
    多出来的槽没有对手 ⇒ 距离自然变大 ⇒ 报漂移,不静默(登记不全也是漂移)。
    """
    if not actual or not expected:
        return 0 if not actual and not expected else 1440
    a2e = max(min(circular_drift_minutes(a, e) for e in expected) for a in actual)
    e2a = max(min(circular_drift_minutes(e, a) for a in actual) for e in expected)
    return max(a2e, e2a)


def local_offset_hours(at_utc: datetime) -> float:
    """本地相对 UTC 偏移小时(UTC+10=10.0 / UTC+11=11.0)"""
    off = at_utc.astimezone(_LOCAL).utcoffset()
    assert off is not None
    return off.total_seconds() / 3600


def hm_to_minutes(hm: str) -> int:
    """'HH:MM' → 当日分钟数"""
    h, m = hm.split(":")
    return int(h) * 60 + int(m)


def cron_to_beijing_minutes(hour: int, minute: int, local_offset_h: float) -> int:
    """本地本地 cron 时分 → 北京当日分钟数(mod 1440 处理翻日)"""
    delta_min = int(round((local_offset_h - _BEIJING_OFFSET_H) * 60))
    return (hour * 60 + minute - delta_min) % 1440


def circular_drift_minutes(a_min: int, b_min: int) -> int:
    """环形钟面最小距离(分)· 处理跨午夜"""
    d = abs(a_min - b_min) % 1440
    return min(d, 1440 - d)


def find_next_dst_transition(now_utc: datetime, horizon_days: int = 400) -> datetime | None:
    """扫描本地下一次 UTC 偏移变化点(逐日粗扫 + 逐小时细定)· 返 UTC 时刻"""
    base = local_offset_hours(now_utc)
    day_probe = now_utc
    for _ in range(horizon_days):
        nxt = day_probe + timedelta(days=1)
        if local_offset_hours(nxt) != base:
            hour_probe = day_probe
            for _ in range(25):
                step = hour_probe + timedelta(hours=1)
                if local_offset_hours(step) != base:
                    return step
                hour_probe = step
            return nxt
        day_probe = nxt
    return None


def task_offset_h(task_id: str, tz_map: dict[str, str] | None, offset_h: float) -> float:
    """这条 cron 该按哪个偏移换算:声明了 tz 按 tz,没声明按「今天」的偏移(DEC-218 D1)."""
    tz = (tz_map or {}).get(task_id)
    return _TZ_OFFSET_H.get(tz, offset_h) if tz else offset_h


def static_check(
    tasks: list[dict[str, Any]],
    expected: dict[str, str],
    ignore: set[str],
    offset_h: float,
    pending: set[str] | None = None,
    tz_map: dict[str, str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """静态对账:enabled 任务 cron→北京 vs 期望集(换算偏移 = 该任务声明的 tz,未声明 = offset_h)

    返回 {drifts, unknown, missing, unparseable}:
    - drifts:漂移 > 阈值的任务(含漂移分钟与方向)
    - unknown:enabled 但期望集未登记(新任务 0 覆盖预检 · preflight_L §2.2 机械化)
    - missing:期望集有但 Layer2 无/被禁(任务被误删/误禁预警)
    - unparseable:cron 非纯数字时分(小时字段逗号表 = 多时槽可解析 · DEC-218 D1),无法静态映射
    """
    drifts: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    unparseable: list[dict[str, Any]] = []
    seen_enabled: set[str] = set()

    for t in tasks:
        task_id = str(t.get("id", ""))
        if not t.get("enabled", False) or task_id in ignore:
            continue
        seen_enabled.add(task_id)
        cron = str(t.get("cronExpression", ""))
        if task_id not in expected:
            unknown.append({"task": task_id, "cron": cron})
            continue
        slots = parse_cron_slots(cron)  # DEC-218 D1 多时槽:`30 4,6,8` = 三槽
        if slots is None:
            unparseable.append({"task": task_id, "cron": cron})
            continue
        off = task_offset_h(task_id, tz_map, offset_h)
        actual = [cron_to_beijing_minutes(h, m, off) for h, m in slots]
        drift = slots_drift_minutes(actual, expected_slots(expected[task_id]))
        if drift > DRIFT_ALERT_THRESHOLD_MIN:
            drifts.append(
                {
                    "task": task_id,
                    "cron": cron,
                    "beijing_actual": ",".join(f"{a // 60:02d}:{a % 60:02d}" for a in actual),
                    "beijing_expected": expected[task_id],
                    "drift_min": drift,
                }
            )

    missing = [
        {"task": k, "beijing_expected": v}
        for k, v in expected.items()
        if k not in seen_enabled and k not in (pending or set())
    ]
    return {"drifts": drifts, "unknown": unknown, "missing": missing, "unparseable": unparseable}


def dynamic_check(
    tasks: list[dict[str, Any]],
    expected: dict[str, str],
    ignore: set[str],
    now_utc: datetime,
    *,
    tz_map: dict[str, str] | None = None,
    offset_h: float | None = None,
) -> list[dict[str, Any]]:
    """动态对账:lastScheduledFor(UTC 排程点)→ 北京时分 vs 期望集 · 只看近 8 天

    DEC-218 D1:任务声明的 tz 与「今天」的偏移不一致时(10 月 4 日前按 UTC+11 写的六条),daemon
    真 fire 的北京时刻 = 期望 + (今日偏移 − 声明偏移)—— 那是已接受的过渡,不是漂移;
    传 `tz_map` + `offset_h` 即按这个口径比,不传 = 旧行为。
    """
    drifts: list[dict[str, Any]] = []
    cur_off = offset_h if offset_h is not None else local_offset_hours(now_utc)
    for t in tasks:
        task_id = str(t.get("id", ""))
        if not t.get("enabled", False) or task_id in ignore or task_id not in expected:
            continue
        raw = t.get("lastScheduledFor")
        if not raw:
            continue
        try:
            sched = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now_utc - sched > timedelta(days=_DYNAMIC_LOOKBACK_DAYS):
            continue
        # 排程点早于 `missedRunScanFloor`(Cowork 在任务被改 cron 时打的戳 · 阶段 4 ② 改 Layer 2 同样打)
        # = 那是**旧 cron** 产的点,拿它对新期望必假报(2026-09-06 现算:改表当天 5 条全是这种)⇒ 跳过
        floor_raw = t.get("missedRunScanFloor")
        if floor_raw:
            try:
                floor = datetime.fromisoformat(str(floor_raw).replace("Z", "+00:00"))
            except ValueError:
                floor = None
            if floor is not None and sched < floor:
                continue
        bj = sched.astimezone(UTC) + timedelta(hours=_BEIJING_OFFSET_H)
        actual_min = bj.hour * 60 + bj.minute
        # 按 UTC+11(11)写、今日 UTC+10(10)⇒ daemon 真 fire = 期望 + (11−10)h(晚 1 小时)
        shift_min = int(round((task_offset_h(task_id, tz_map, cur_off) - cur_off) * 60))
        # 多槽任务(DEC-218 D1):最近一次排程点落在任一槽都算对,取最近槽的距离
        drift = min(
            circular_drift_minutes(actual_min, (e + shift_min) % 1440)
            for e in expected_slots(expected[task_id])
        )
        if drift > DRIFT_ALERT_THRESHOLD_MIN:
            drifts.append(
                {
                    "task": task_id,
                    "last_scheduled_beijing": bj.strftime("%m-%d %H:%M"),
                    "beijing_expected": expected[task_id],
                    "drift_min": drift,
                }
            )
    return drifts


def build_dst_cron_table(
    expected: dict[str, str], new_offset_h: float, tz_map: dict[str, str] | None = None
) -> list[str]:
    """DST 前瞻:期望北京时刻 → 切换后应改的本地 cron 值清单(供 UI 批量改).

    DEC-218 D1:声明的 tz 已经等于切换后时区的任务**不列**(它的 cron 本来就是按新时区写的,
    切换后反而对了);只列「与新时区不一致」的那几条 —— 10 月 4 日就是 `endgame_plan` / `endgame_plan_am`。
    """
    delta_min = int(round((new_offset_h - _BEIJING_OFFSET_H) * 60))
    lines: list[str] = []
    for task_id in sorted(expected):
        tz = (tz_map or {}).get(task_id)
        if tz and _TZ_OFFSET_H.get(tz) == new_offset_h:
            continue  # 按新时区写的 · 切换后不动
        syd = [(e + delta_min) % 1440 for e in expected_slots(expected[task_id])]
        # 多槽同分钟(DEC-218 §5:同一条 cron 里的多个小时 = 多个槽)⇒ 小时字段写逗号表;
        # 分钟不同的槽一条 cron 表达不了,退回逐槽列出(不假装能合成一条)
        if len({x % 60 for x in syd}) == 1:
            cron_txt = f"{syd[0] % 60} {','.join(str(x // 60) for x in syd)} * * ?"
        else:
            cron_txt = " / ".join(f"{x % 60} {x // 60} * * ?" for x in syd)
        wall = " · ".join(f"{x // 60:02d}:{x % 60:02d}" for x in syd)
        lines.append(
            f"{task_id}:北京 {expected[task_id]} → 新 cron `{cron_txt}`(本地 {wall} · 星期字段照旧)"
        )
    return lines


# ============================================================================
# 编排层
# ============================================================================


def _push_drift_card(
    static_result: dict[str, list[dict[str, Any]]],
    dynamic_drifts: list[dict[str, Any]],
    offset_h: float,
) -> bool:
    """漂移/异常告警卡(D 模板)· 推送失败只记日志不抛(告警的失败不冒泡)"""
    from src.feishu.cards import CardPayload
    from src.feishu.dispatch import send_card

    info: list[str] = [f"当前本地偏移 UTC+{offset_h:g} · 告警阈 {DRIFT_ALERT_THRESHOLD_MIN}min"]
    for d in static_result["drifts"][:8]:
        info.append(
            f"⏰ {d['task']}:cron `{d['cron']}` → 北京 {d['beijing_actual']} · "
            f"期望 {d['beijing_expected']} · 漂移 {d['drift_min']}min"
        )
    for d in dynamic_drifts[:4]:
        info.append(
            f"📍 {d['task']}:最近排程 {d['last_scheduled_beijing']} · "
            f"期望 {d['beijing_expected']} · 漂移 {d['drift_min']}min"
        )
    for u in static_result["unknown"][:4]:
        info.append(
            f"❓ {u['task']}:enabled 但期望集未登记(新任务需同步 config/schedule_expected.yaml)"
        )
    for m in static_result["missing"][:4]:
        info.append(f"🕳️ {m['task']}:期望集在册但 Layer2 缺失/被禁(核对是否误删误禁)")
    for p in static_result["unparseable"][:2]:
        info.append(f"⚠️ {p['task']}:cron `{p['cron']}` 非定时分表达,无法静态对账")
    for c in (static_result.get("cron_text") or [])[:8]:
        info.append(
            f"✏️ {c['task']}({c['runner']}):注册表 cron `{c['registry_cron']}` ≠ yaml `{c['yaml_cron']}`"
        )
    for d in (static_result.get("dual_enabled") or [])[:8]:
        info.append(
            f"⚠️ {d['task']}:yaml 声明 {d['declared_runner']},而 {d['also_enabled_in']} 注册表里同名任务仍 enabled "
            "⇒ 同一夜两套各 fire 一次(切换日先在那边 disable)"
        )
    for d in (static_result.get("ignored_enabled") or [])[:8]:
        info.append(
            f"🔁 {d['task']}:在 yaml 停用名单(ignore)里,却在 {d['enabled_in']} 注册表被启用 "
            "⇒ 已停 / 已退役 / 已合并的任务复活(`mainline_review` / `daily_council` 会与 `night_chain_trunk` 同夜双跑)"
        )

    payload = CardPayload(
        template="D",
        urgency="urgent",
        title="定时任务时刻表对账异常(DST 哨兵 · 两套载体)",
        info_lines=info,
        guidance=[
            "单一真相 = `config/schedule_expected.yaml`(runner / cron / tz / beijing);注册表与它不一致就是漂移",
            "改法(Claude Code 本地任务):Code 会话里 `update_scheduled_task` 或 Routines 页改 cron;"
            "Cowork 残留任务:UI 改(外部编辑注册表 json 会被 daemon 内存态回写翻盘)",
            "`dual_enabled`:去 Cowork UI 把同名任务 enabled 关掉(不删 · 只留档 · Cowork 本机任务已官方移除,无回滚路径);"
            "期望集本身要改 → 先改 yaml 再改注册表",
            "`ignored_enabled`:Routines 页把它切回 Paused(不删);确要恢复 ⇒ 先把它移出 yaml `ignore`、写进 `tasks`",
            "改完次日本卡自动消失",
        ],
        project_action_block=(
            "⚡ **直接执行命令**(系统级告警 · 不进 Project)\n\n"
            "```\n"
            "# 手动复跑对账看明细\n"
            'uv run python -c "from src.fetch.schedule_reconcile import run_schedule_reconcile; '
            'import json; print(json.dumps(run_schedule_reconcile(), ensure_ascii=False, indent=2))"\n'
            "```\n\n"
            "🔧 人工动作:Claude Code Routines 页 / Cowork UI 逐任务核对触发时刻(期望见 yaml · 卡内列的是不一致项)"
        ),
    )
    try:
        # 语义键(2026-10-14 · W2-1 交回):不传 ⇒ 台账落 `card:<样式>:<标题骨架>` ⇒ 被归业务卡族,
        #   日报【自检上次真响】的分母看不见这条自检告警
        send_card(payload, history_alert_key="schedule_drift")
        return True
    except Exception as e:  # noqa: BLE001 · 告警失败不拖垮 job(alerts.py 同款纪律)
        logger.error(f"schedule_reconcile 漂移卡推送失败 · {type(e).__name__}: {e}")
        return False


def build_dst_unchanged_preview(
    expected: dict[str, str], new_offset_h: float, tz_map: dict[str, str] | None = None
) -> list[str]:
    """DST 错序面:与 `build_dst_cron_table` 同一批任务,**不改 cron 的话**切换后在北京几点跑.

    🔴 PLAN 8.6 / DEC-210(L6 F-08)· 前瞻卡此前只说「要改 cron」,没说「不改的这几天会错在哪」;
    后来补上的那段又是**手写的时刻清单**(`eod_log` 14:30 盘中跑 · 哨兵 05:15 · 07:25 兜底卡),
    DEC-218 重排夜链后**一条都不成立了而卡照推**(2026-09-18 #692 审计抓到)⇒ 改成从
    `schedule_expected.yaml` 现算,不再手写任何时刻。
    不改时:本地 cron 墙钟不动而本地偏移变了 ⇒ 北京时刻 = 期望 + (旧偏移 − 新偏移) × 60 分钟。
    """
    old_offset_h = (
        _TZ_OFFSET_H["UTC+10"] if new_offset_h == _TZ_OFFSET_H["UTC+11"] else _TZ_OFFSET_H["UTC+11"]
    )
    shift = int(round((old_offset_h - new_offset_h) * 60))
    lines: list[str] = []
    for task_id in sorted(expected):
        tz = (tz_map or {}).get(task_id)
        if tz and _TZ_OFFSET_H.get(tz) == new_offset_h:
            continue  # 按新时区写的 · 切换后正好对上
        drifted = " · ".join(
            f"{((e + shift) % 1440) // 60:02d}:{((e + shift) % 1440) % 60:02d}"
            for e in expected_slots(expected[task_id])
        )
        lines.append(f"{task_id}:期望北京 {expected[task_id]} → 不改将在北京 {drifted} 跑")
    return lines


def _push_dst_forewarn_card(
    days_away: int,
    transition_utc: datetime,
    cron_lines: list[str],
    preview_lines: list[str] | None = None,
) -> bool:
    """DST 切换前瞻卡(切换前 ≤7 天每日一张)· 推送失败只记日志"""
    from src.feishu.cards import CardPayload
    from src.feishu.dispatch import send_card

    bj = transition_utc + timedelta(hours=_BEIJING_OFFSET_H)
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title=f"DST 切换前瞻 · {days_away} 天后本地变更时区",
        info_lines=[
            f"切换点:{bj.strftime('%Y-%m-%d %H:%M')}(北京)· 切换后按旧时区写的 Cowork cron 北京时刻漂移 1h"
            "(`schedule_expected.yaml` 里 tz 已等于新时区的任务不动 · DEC-218 D1)",
            f"切换完成后需在 Cowork UI 按下表逐任务改 cron(共 {len(cron_lines)} 个):",
            *cron_lines[:16],
            *(["**不改的话**(错序面 · 现算):", *preview_lines[:16]] if preview_lines else []),
        ],
        guidance=[
            # 🔴 PLAN 8.6 / DEC-210(L6 F-08)· 错序面写出来,但**从期望集现算**(见 build_dst_unchanged_preview)
            "🔴 **切换后、改完 cron 之前会错在哪**:上面「不改将在」那一列就是这几天真实的北京跑点 —— "
            "偏早的读到的是上一份就绪包 / 证据包,偏晚的可能越过执行窗(09:25 竞价 / 14:30 尾盘)。"
            "**⇒ 切换当周日改完最稳。**",
            "切换日(周日)当天改完最稳;未改则次日 09:00 漂移告警卡兜底",
            "UI 改 Layer2 永远安全;严禁外部编辑 scheduled-tasks.json(铁律 31 v4)",
            "改完后本前瞻卡与漂移卡自动消失",
        ],
        project_action_block=(
            "⚡ **直接执行命令**(系统级提醒 · 不进 Project)\n\n"
            "```\n"
            "# 切换后核对(预期 drift_n=0)\n"
            'uv run python -c "from src.fetch.schedule_reconcile import run_schedule_reconcile; '
            'import json; print(json.dumps(run_schedule_reconcile(), ensure_ascii=False, indent=2))"\n'
            "```\n\n"
            "🔧 人工动作:Cowork UI 按卡内清单逐任务改 cron(约 10 分钟)"
        ),
    )
    try:
        send_card(payload, history_alert_key="schedule_dst_lookahead")  # 语义键 · 同上
        return True
    except Exception as e:  # noqa: BLE001
        logger.error(f"schedule_reconcile DST 前瞻卡推送失败 · {type(e).__name__}: {e}")
        return False


# 🔴 PLAN 8.6 / DEC-210(L6 F-08)· 切换日的**两张 urgent 合成一张**
#
# 10-04 09:00 那一分钟,`dst_cron_reminder_dispatch`(「今天切换 · 全部 cron 各 +1h」)
# 与本模块的漂移卡(逐任务列 ±60min 漂移)**各推一张 urgent**,说的是同一件事。
#
# 🔴 合并的方向:切换日由**提醒卡**当唯一载体(它带得动新 cron 值表,见
# `dst_cron_reminders._new_cron_table_lines`),对账侧只把**这次切换造成的那批**摘掉。
# ⚠️ **只摘 ±1h 那批**:`unknown` / `missing` / 非 DST 形状的漂移**照报** ——
# 否则「合并」就变成了在 DST 提醒窗(切换日 + 宽限 3 天)里静默四天,那是红线 9。
#: DST 造成的漂移恒为整 1 小时;±5min 是给「同时还改过时刻表」留的容差
_DST_DRIFT_MIN = 60
_DST_DRIFT_TOL_MIN = 5


def filter_dst_explained_drifts(
    drifts: list[dict[str, Any]], *, today: date | None = None
) -> list[dict[str, Any]]:
    """**切换日当天**:摘掉「这次切换解释得了」的那批漂移 · 其余原样返回(纯函数).

    ⚠️ 判据是「今天是不是切换日」,**不是**「提醒卡今天会不会发」:
    宽限窗(+1~+3 天)里后者仍为真,而提醒卡因 `_already_sent` 幂等已不会再发 ⇒
    那时摘掉漂移卡 = **切换后三天完全静默**,而那正是「cron 还没改」最该被喊的三天。
    """
    from src.core.time_utils import today_cn
    from src.fetch.dst_cron_reminders import is_dst_switch_day

    d = today or today_cn()
    if not is_dst_switch_day(d):  # 今天没有第二张卡在说同一件事 ⇒ 一条都不摘
        return list(drifts)
    return [
        x for x in drifts if abs(int(x.get("drift_min") or 0) - _DST_DRIFT_MIN) > _DST_DRIFT_TOL_MIN
    ]


def _norm_cron(c: str | None) -> str:
    return " ".join(str(c or "").split())


def cron_text_check(
    regs: dict[str, Any], expected_cron: dict[str, str], runner_of: dict[str, str]
) -> list[dict[str, Any]]:
    """DEC-258 第一把尺:注册表 cron 原文 ↔ yaml `cron` 逐字比(纯函数).

    `regs` = {task: TaskReg-like(.cron / .runner / .enabled)};只比 yaml 写了 `cron` 且在它声明的 runner 注册表里
    enabled 的任务。不一致 ⇒ 一行 {task, runner, registry_cron, yaml_cron}。
    """
    out: list[dict[str, Any]] = []
    for task, ycron in expected_cron.items():
        t = regs.get(task)
        if t is None or not getattr(t, "enabled", False):
            continue
        if getattr(t, "runner", None) != runner_of.get(task):
            continue
        rc = _norm_cron(getattr(t, "cron", None))
        if rc != _norm_cron(ycron):
            out.append(
                {
                    "task": task,
                    "runner": getattr(t, "runner", None),
                    "registry_cron": rc,
                    "yaml_cron": _norm_cron(ycron),
                }
            )
    return out


def dual_enabled_check(
    per_runner: dict[str, dict[str, Any] | None], runner_of: dict[str, str]
) -> list[dict[str, Any]]:
    """DEC-258:同名任务在**非 yaml 声明的 runner**注册表里仍 enabled ⇒ 双载体同时启用(纯函数).

    `per_runner` = {runner: {task: TaskReg-like} | None(读不到)}。
    """
    out: list[dict[str, Any]] = []
    for runner, regs in per_runner.items():
        for task, t in (regs or {}).items():
            want = runner_of.get(task)
            if want is None or want == runner:
                continue
            if getattr(t, "enabled", False):
                out.append({"task": task, "declared_runner": want, "also_enabled_in": runner})
    return out


def ignored_enabled_check(
    per_runner: dict[str, dict[str, Any] | None], ignore: set[str]
) -> list[dict[str, Any]]:
    """yaml 停用名单(`ignore`)里的任务在**任一**注册表被启用 ⇒ 报(纯函数 · 2026-10-03 补).

    `static_check` 对 ignore 整类跳过、`dual_enabled_check` 只管 yaml 声明了 runner 的任务 ⇒ 这一类此前没有任何读方。
    读不到的注册表(None)跳过 —— 「没查成」不冒充「查了没有」由 `registries` 计数如实印。
    """
    out: list[dict[str, Any]] = []
    for runner, regs in per_runner.items():
        for task, t in (regs or {}).items():
            if task in ignore and getattr(t, "enabled", False):
                out.append({"task": task, "enabled_in": runner})
    return out


def _registry_tasks_as_layer2_rows(regs: dict[str, Any]) -> list[dict[str, Any]]:
    """TaskReg → 旧 `static_check` / `dynamic_check` 吃的字典形状(id / enabled / cronExpression / lastScheduledFor)."""
    rows: list[dict[str, Any]] = []
    for task, t in regs.items():
        raw = dict(getattr(t, "raw", {}) or {})
        raw.setdefault("id", task)
        raw["id"] = task
        raw["enabled"] = bool(getattr(t, "enabled", False))
        raw["cronExpression"] = getattr(t, "cron", None) or ""
        rows.append(raw)
    return rows


def _read_registries() -> dict[str, dict[str, Any] | None]:
    """{runner: 注册表 | None(读不到)}· 单独成函数 = 测试可 monkeypatch(不让真注册表漏进单测)."""
    from src.scheduler.task_runner_registry import RUNNERS, read_registry

    return {r: read_registry(r) for r in RUNNERS}


def _load_expected_full() -> Any:
    """期望表全量(`task_runner_registry.load_expected` · 带 runner / cron)· 测试可 monkeypatch."""
    from src.scheduler.task_runner_registry import load_expected as _lf

    return _lf(_EXPECTED_CONFIG_PATH)


def run_schedule_reconcile(now_utc: datetime | None = None) -> dict[str, Any]:
    """对账主流程 · 返回结果 dict(registry 软失败检测兼容:异常场景返 error 键)"""
    from src.scheduler.task_runner_registry import RUNNERS, merge_task_regs

    now = now_utc or datetime.now(UTC)

    if not _EXPECTED_CONFIG_PATH.exists():
        return {"error": f"期望集缺失:{_EXPECTED_CONFIG_PATH}"}
    exp_full = _load_expected_full()
    runner_of = {k: v.runner for k, v in exp_full.tasks.items()}
    per_runner: dict[str, dict[str, Any] | None] = _read_registries()
    if not any(v is not None for v in per_runner.values()):
        return {"error": "两套注册表都未发现(local-agent-mode-sessions / claude-code-sessions)"}
    # 合并规则 = `merge_task_regs`(声明 runner 可读却无条目 ⇒ 不拿另一套顶上 · 那是 missing / dual_enabled 的事)
    merged: dict[str, Any] = merge_task_regs(per_runner, exp_full)
    tasks = _registry_tasks_as_layer2_rows(merged)
    expected, ignore, pending, tz_map = load_expected()
    offset_h = local_offset_hours(now)

    static_result = static_check(tasks, expected, ignore, offset_h, pending, tz_map=tz_map)
    dynamic_drifts = dynamic_check(tasks, expected, ignore, now, tz_map=tz_map, offset_h=offset_h)
    cron_text_drifts = cron_text_check(
        merged, {k: v.cron for k, v in exp_full.tasks.items() if v.cron}, runner_of
    )
    dual_enabled = dual_enabled_check(per_runner, runner_of)
    ignored_enabled = ignored_enabled_check(per_runner, ignore)
    static_result["cron_text"] = cron_text_drifts
    static_result["dual_enabled"] = dual_enabled
    static_result["ignored_enabled"] = ignored_enabled

    # PLAN 8.6 · 切换日:±1h 那批由当天的 DST 提醒卡承载,本卡不重报(其余照报)
    bj_today = (now + timedelta(hours=_BEIJING_OFFSET_H)).date()
    n_before = len(static_result["drifts"]) + len(dynamic_drifts)
    static_result["drifts"] = filter_dst_explained_drifts(static_result["drifts"], today=bj_today)
    dynamic_drifts = filter_dst_explained_drifts(dynamic_drifts, today=bj_today)
    dst_drift_deferred_n = n_before - len(static_result["drifts"]) - len(dynamic_drifts)
    if dst_drift_deferred_n:
        logger.info(
            f"schedule_reconcile · 切换日合卡:{dst_drift_deferred_n} 条 ±1h 漂移由 DST 提醒卡承载 "
            "(unknown/missing/非 DST 形状的漂移照报 · 合并的是载体不是信息)"
        )

    anomaly = bool(
        static_result["drifts"]
        or dynamic_drifts
        or static_result["unknown"]
        or static_result["missing"]
        or static_result["unparseable"]
        or cron_text_drifts
        or dual_enabled
        or ignored_enabled
    )
    cards_sent = 0
    if anomaly and _push_drift_card(static_result, dynamic_drifts, offset_h):
        cards_sent += 1

    transition = find_next_dst_transition(now)
    dst_days_away: int | None = None
    if transition is not None:
        dst_days_away = (transition - now).days
        if 0 <= dst_days_away <= DST_WARN_DAYS:
            new_offset = local_offset_hours(transition + timedelta(hours=2))
            lines = build_dst_cron_table(expected, new_offset, tz_map)
            preview = build_dst_unchanged_preview(expected, new_offset, tz_map)
            # DEC-258:全部任务已按新时区写 ⇒ 表为空 ⇒ 不推「要改 0 个」的空卡(切换日确认由 dst_cron_reminders 一张卡承担)
            if lines and _push_dst_forewarn_card(dst_days_away, transition, lines, preview):
                cards_sent += 1

    result: dict[str, Any] = {
        "registries": {
            r: (None if per_runner[r] is None else len(per_runner[r] or {})) for r in RUNNERS
        },
        "checked_n": len([t for t in tasks if t.get("enabled")]),
        "local_offset_h": offset_h,
        "tz_declared_n": len(tz_map),  # DEC-218 D1 · 按声明 tz 换算的任务数
        "static_drift_n": len(static_result["drifts"]),
        "dynamic_drift_n": len(dynamic_drifts),
        "unknown_n": len(static_result["unknown"]),
        "missing_n": len(static_result["missing"]),
        "unparseable_n": len(static_result["unparseable"]),
        "dst_days_away": dst_days_away,
        "dst_drift_deferred_n": dst_drift_deferred_n,  # PLAN 8.6 · 由 DST 提醒卡承载的条数
        "cron_text_drift_n": len(cron_text_drifts),  # DEC-258 · 注册表 cron 原文 ≠ yaml cron
        "dual_enabled_n": len(dual_enabled),  # DEC-258 · 双载体同时启用
        "ignored_enabled_n": len(ignored_enabled),  # 停用名单里的任务被启用
        "cards_sent": cards_sent,
    }
    if anomaly:
        result["anomalies"] = {
            "static_drifts": static_result["drifts"],
            "dynamic_drifts": dynamic_drifts,
            "unknown": static_result["unknown"],
            "missing": static_result["missing"],
            "unparseable": static_result["unparseable"],
            "cron_text": cron_text_drifts,
            "dual_enabled": dual_enabled,
            "ignored_enabled": ignored_enabled,
        }
    logger.info(
        f"schedule_reconcile · checked={result['checked_n']} offset=UTC+{offset_h:g} "
        f"drift(static/dynamic)={result['static_drift_n']}/{result['dynamic_drift_n']} "
        f"unknown={result['unknown_n']} missing={result['missing_n']} dst_days={dst_days_away}"
    )
    return result


@scheduled_job(
    trigger="cron", operation="schedule_reconcile", trading_day_only=False, hour=9, minute=0
)
def job_schedule_reconcile() -> dict[str, Any]:
    """每日 09:00 北京(含周末 · DST 切换发生在周日)· 时刻表对账(两套载体 · yaml 单一真相)+ DST 哨兵"""
    return run_schedule_reconcile()
