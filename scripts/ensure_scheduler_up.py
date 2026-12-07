"""scheduler 进程级自愈 watchdog · pm2 app 宕即自动重启(2026-06-24 治本 · DEC-148)

⚠️ 与 check_scheduler_alive.py 职责互补(两个独立 watchdog · 缺一不可):
- check_scheduler_alive.py = **数据陈旧度** ALERT(intraday_analysis 12h 无写 → 飞书告警 ·
  工作日 9-22 · 抓"进程活着但 hang 住不干活")· 只告警不重启
- 本脚本 = **进程 liveness** 自愈(pm2 app 非 online → 立即 pm2 start ecosystem · 24/7 每 3min ·
  抓"进程 crash / 没起来 / 被 kill")· 自动重启 + 事后飞书知会

历史教训(2026-06-23 重启事故 · 根因 3-Why):
- 现象:重启后 PM2 china-invest-scheduler + akshare-one-mcp-http 全没起来 · 晨间
  03:30-08:00 R4 链路盲区风险(我手动 pm2 start 才恢复)
- 为什么宕:登录自启 China-Invest-PM2-Resurrect(windows_pm2_autostart.bat)23:33 收到 ^C
  (STATUS_CONTROL_C_EXIT · 退出码 0xC000013A)死在第一行 · 历史 15/16 成功 · 这次偶发 ^C
- 为什么没兜住:旧"watchdog"(check_scheduler_alive.py)只 ALERT 不 restart · 且只工作日
  9-22 → 凌晨重启 + 一次性自启 flake = 无任何自动恢复 → 会宕到次日 9 点才报警
- 治本:**进程级自愈** watchdog · OS Task Scheduler 每 3min 独立触发(独立于 scheduler 和 pm2 ·
  OS 永远在)· pm2 app 非 online 即 pm2 start ecosystem.config.js(声明式权威 · 同时恢复 2 app)+ pm2 save

OS Task Scheduler(scripts/setup_pm2_startup.bat 创建 ChinaInvest_SchedulerSelfHeal):
- 每 3min · 24/7 · run whether logged on or not · highest privileges
- 触发命令 `C:\\trading-desk\\.venv\\Scripts\\python.exe C:\\trading-desk\\scripts\\ensure_scheduler_up.py`

退出码:
- 0 · 健康(全 online · 无动作)或 自愈成功(重启后全 online)
- 1 · 检测到宕 + 重启后仍未恢复(需人工)/ 脚本异常
"""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# ⚠️ Windows 控制台默认 gbk/cp936 · pm2 输出含 ✓/box-char(UTF-8)→ print 会 UnicodeEncodeError 崩
# 重配 stdout/stderr 为 utf-8 errors=replace(Task Scheduler 无 console / PowerShell 管道下都安全 ·
# 2026-06-24 真测暴露:print pm2 ✓ 崩在 gbk encode)· 文件日志本就 utf-8 不受影响
for _stream in (sys.stdout, sys.stderr):
    with contextlib.suppress(AttributeError, ValueError):  # 非 TextIOWrapper 时跳过
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

# pm2 ecosystem(声明式权威 · china-invest-scheduler · akshare-one-mcp-http 随 DEC-230 下线)
_ECOSYSTEM = _PROJECT_ROOT / "ecosystem.config.js"
# 自愈审计日志的路径走 `_selfheal_log_path()`(**不在模块级冻结** · 见那个函数的注释)

# 必须 online 的 pm2 app(与 ecosystem.config.js apps 数组一致)
REQUIRED_APPS: tuple[str, ...] = (
    "china-invest-scheduler",
    "china-invest-desk-panel",  # DEC-283 第二档 S3 作战面板(2026-10-12 用户拍板进必需进程)
)

# pm2.cmd 真核路径(npm 全局 · windows_pm2_autostart.bat 同源)· node 目录补进 PATH
_PM2_CMD = Path("C:/Users/you/AppData/Roaming/npm/pm2.cmd")
_NODE_DIR = "C:/Program Files/nodejs"

_CN_TZ = timezone(__import__("datetime").timedelta(hours=8))


# ══════════════════════════════════════════════════════════════════════════
# PLAN 8.5 / DEC-210(L6 F-10)· **禁重启窗**的机器面(只报不拦)
#
# ## 它治什么
#
# 12 天 46 次调度器启动**全部是施工部署**,而 `SYSTEM_NOW`(08-21)记的
# 「建议立禁重启窗 09:15-15:10 / 20:00-20:35(归用户)」grep 全仓 **0 命中** ——
# 一条只写在散文里的建议,12 天里没有任何一次重启被它拦住或提醒(铁律 45.2 孤儿承诺)。
# 重启的真实代价有先例:20:06:53 那次吃掉了 20:08 的主 build,靠 retry 才补回来;
# 而 APScheduler 的 `coalesce + misfire 300s` 只补**5 分钟内错过的 fire**,
# **跑到一半被 kill 的 job 一个都不补**。
#
# ## 🔴 为什么是「报」不是「拦」
#
# 拦 = 又一道手续,而手续会被绕过(铁律 43.2:纪律换载体,不是加纪律)。
# 本条只让**代价可见**:窗内检出重启 ⇒ 推一张 normal 卡,列出**那一刻正在跑的 job**
# (`job_start` 有、`job_end` 没有的那些)—— 它们就是被 kill 掉且不会被补跑的那批。
# 探针照常自愈,一步都不改。
# ══════════════════════════════════════════════════════════════════════════

_RESTART_SENSITIVE_WINDOWS_BJ: tuple[tuple[tuple[int, int], tuple[int, int], str], ...] = (
    # 竞价窗 → 收盘后扳机 → 15:30 日线 + adj_factor 单写(iFinD · ~12 分钟)
    ((9, 15), (15, 45), "trading"),
    # tushare_supplement_eod(财报 / 预告 / 股东类 · ~21 分钟 · DEC-222)
    ((17, 0), (17, 30), "trading"),
    # fetch_eod_lhb(2026-11-06 起 tushare 单写 · 秒级 · 窗是否保留见上方 2026-11-06 注)
    ((19, 0), (19, 15), "trading"),
    # 证据包主 build / 非交易日次日开市的 offday build / 夜链链头
    ((20, 0), (20, 35), "court_night"),
    # 🔴 2026-10-18(审计 F-13):夜链主干 00:01 起跑 · 研判场收工后 `evidence_pack_refresh` 归档链图 → 重建证据包 →
    #    预裁 → 重渲,庭段等它(SEG wait_refresh)· 23:35 开工前补建 ⇒ 00:00~04:00 原不在任何窗,开发会话按门「窗外可重启」
    #    可在重建中途 pm2 restart。午夜之后的日期就是执行日 ⇒ 按「当日交易日」生效(周六 / 长假中段凌晨不设)。
    ((0, 0), (4, 0), "trading"),
)
_RESTART_LUNCH_OK_BJ: tuple[tuple[int, int], tuple[int, int]] = ((11, 32), (12, 55))
#: 认定「这次检查发现的是一次新重启」的年龄上限(秒)· OS 任务每 3 分钟跑一次,留一倍余量
_RESTART_FRESH_SEC = 400
#: 自愈重启的归属窗(秒):本脚本自己重启过的 app,这段时间内检出不算「人触发」
_SELF_RESTART_ATTRIBUTION_SEC = 900


def _state_dir() -> Path:
    """与 `alerts._state_dir` 同一口径(`CHINA_INVEST_STATE_DIR` 可覆盖 · 演练/测试隔离)."""
    import os

    override = os.environ.get("CHINA_INVEST_STATE_DIR")
    return Path(override) if override else (_PROJECT_ROOT / ".state")


def _restart_watch_path() -> Path:
    return _state_dir() / "restart_watch.json"


# ── 崩溃循环判据(2026-09-27 事故 · DEC-252 收尾)────────────────────────────────
#
# 🔴 事故:陈旧 PID 锁让调度器每次启动都拒启、pm2 每 ~9 秒重拉,7 小时 1,018 次 —— 而本看门狗全程判「健康」:
#    ① pm2 状态在 online / waiting restart 之间来回,3 分钟一次的抽查多半撞上 online;
#    ② 每个短命进程退出前都跑了几个到期 job ⇒ `job_end` 心跳一直新鲜(`_fire_liveness_probe` 也过)。
#    两条既有判据**结构上**看不见「起一个死一个」。能看见它的只有 pm2 的重启计数(`restart_time`)在涨。
# ⇒ 计数在窗口内涨 ≥ `_CRASH_LOOP_MIN_RESTARTS` ⇒ 即时 P0 卡(`scheduler_dead:crash_loop` · 永不进日报)+ err 日志末行。
_CRASH_LOOP_WINDOW_SEC = 15 * 60
_CRASH_LOOP_MIN_RESTARTS = 5


def _restart_counts_path() -> Path:
    return _state_dir() / "pm2_restart_counts.json"


def _parse_restart_counts(jlist_stdout: str) -> dict[str, int]:
    """`pm2 jlist` → {app: pm2_env.restart_time}(解析失败返 {})."""
    idx = jlist_stdout.find("[")
    if idx < 0:
        return {}
    try:
        arr = json.loads(jlist_stdout[idx:])
    except (ValueError, json.JSONDecodeError):
        return {}
    out: dict[str, int] = {}
    for item in arr if isinstance(arr, list) else []:
        if not isinstance(item, dict):
            continue
        env = item.get("pm2_env")
        n = env.get("restart_time") if isinstance(env, dict) else None
        if isinstance(item.get("name"), str) and isinstance(n, int):
            out[item["name"]] = n
    return out


def _err_tail(n: int = 2) -> str:
    """scheduler err 日志末尾 n 行含 ERROR / fatal 的行(读不到返空)."""
    try:
        p = _PROJECT_ROOT / "logs" / "pm2-scheduler.err.log"
        with p.open("rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 16384))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    hits = [ln for ln in lines if "ERROR" in ln or "fatal" in ln]
    return " ⏎ ".join(hits[-n:])[:600]


def check_crash_loop(jlist_stdout: str, now: datetime | None = None) -> list[tuple[str, int, int]]:
    """重启计数在窗口内涨 ≥ 阈值的 app ⇒ `[(app, 涨了几次, 窗口秒)]`(纯判据 + 基线状态文件).

    基线:首见 / 窗口过期 / 计数回落(pm2 重置)时重设;窗口内保留旧基线让增量累积。
    """
    now = now or datetime.now(_CN_TZ)
    counts = _parse_restart_counts(jlist_stdout)
    try:
        prev = json.loads(_restart_counts_path().read_text(encoding="utf-8"))
        if not isinstance(prev, dict):
            prev = {}
    except (OSError, ValueError):
        prev = {}
    looping: list[tuple[str, int, int]] = []
    for app in REQUIRED_APPS:
        n = counts.get(app)
        if n is None:
            continue
        base = prev.get(app) if isinstance(prev.get(app), dict) else None
        reset = True
        if base is not None:
            try:
                age = (now - datetime.fromisoformat(str(base["ts"]))).total_seconds()
                delta = n - int(base["n"])
            except (KeyError, TypeError, ValueError):
                age, delta = _CRASH_LOOP_WINDOW_SEC + 1, 0
            if 0 <= age <= _CRASH_LOOP_WINDOW_SEC and delta >= 0:
                reset = False
                if delta >= _CRASH_LOOP_MIN_RESTARTS:
                    looping.append((app, delta, int(age)))
        if reset:
            prev[app] = {"n": n, "ts": now.isoformat()}
    with contextlib.suppress(OSError):
        _restart_counts_path().parent.mkdir(parents=True, exist_ok=True)
        _restart_counts_path().write_text(json.dumps(prev, ensure_ascii=False), encoding="utf-8")
    return looping


def _notify_crash_loop(looping: list[tuple[str, int, int]]) -> None:
    try:
        from src.feishu.alerts import alert_scheduler_crash_loop

        tail = _err_tail()
        for app, delta, age in looping:
            alert_scheduler_crash_loop(
                app=app,
                restarts_delta=delta,
                window_sec=age,
                err_tail=tail,
                current_time=datetime.now(_CN_TZ),
            )
    except Exception as e:  # noqa: BLE001 · 通知失败绝不阻塞自愈
        _log(f"崩溃循环告警失败(不影响自愈)· {type(e).__name__}: {e}")


def _selfheal_log_path() -> Path:
    """自愈审计日志 · 与 `_restart_watch_path` **同一口径**(都走 `_state_dir()`).

    🔴 **2026-09-08 · 这里原本是模块级常量 `_SELFHEAL_LOG`,而那是个真污染源**:
    常量在 **import 时**就把路径钉死成 `<项目根>/.state/…`,`CHINA_INVEST_STATE_DIR`
    对它完全无效。于是 `tests/unit/scripts/test_restart_window_guard.py` 的
    `monkeypatch.setenv(...)` 只隔离住了 `restart_watch.json`,**日志照样写进生产**
    —— 生产 `.state/scheduler_selfheal.log` 里 09-02~09-08 那 230 条
    `RESTART-IN-WINDOW · 北京 10:30` 全部是 pytest 写的(10:30 = 那个测试里的
    固定 `now`);同期**真实**告警只有 2 条(09-03 10:27 / 13:12),都是对的。

    读这条日志的人分不出哪条是真的 —— 与 08-30「两行手工演练进了生产 alert_history」
    **同型**(那次的守卫见 `tests/conftest.py::_block_prod_alert_history`,
    就写在加本判据的同一个 commit 里,却没盖住自己新开的这个写口)。
    ⇒ 路径改成**调用时解析**:任何设了 `CHINA_INVEST_STATE_DIR` 的进程(测试 / 演练)
    自动隔离,生产默认值一字不变(`_state_dir()` 默认就是 `<项目根>/.state`)。

    ⚠️ 那 230 条历史行**不改写**(历史不该被悄悄抹掉),但读它的人得知道减掉哪些:
    判据是「正文 `北京 HH:MM` 与行首时间戳对不上」—— 对不上的就是测试写的。
    """
    return _state_dir() / "scheduler_selfheal.log"


def _read_restart_watch() -> dict[str, dict[str, str]]:
    try:
        raw = json.loads(_restart_watch_path().read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                "self_restarts": dict(raw.get("self_restarts") or {}),
                "reported": dict(raw.get("reported") or {}),
            }
    except (OSError, ValueError, TypeError):
        pass
    return {"self_restarts": {}, "reported": {}}


def _write_restart_watch(state: dict[str, dict[str, str]]) -> None:
    try:
        p = _restart_watch_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        # 只留最近 20 条(state 文件不许无限长)
        for k in ("self_restarts", "reported"):
            if len(state.get(k, {})) > 20:
                state[k] = dict(sorted(state[k].items(), key=lambda kv: kv[1])[-20:])
        p.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        print(f"[selfheal] restart_watch 写失败 · {type(e).__name__}: {e}", file=sys.stderr)


def restart_sensitive_window_labels() -> list[str]:
    """全部禁重启窗的标签(卡面引导行现算用 · 不在别处手写窗口)."""
    return [
        f"{lo[0]:02d}:{lo[1]:02d}-{hi[0]:02d}:{hi[1]:02d}"
        for lo, hi, _when in _RESTART_SENSITIVE_WINDOWS_BJ
    ]


def _is_trading_day_bj(d: date) -> bool:
    """交易日历(`config/trade_calendar_*.yaml`)· 读不到 ⇒ 按周一至周五算(节假日多设一段窗 = 护实盘的方向).

    本脚本是 OS 任务拉起的独立进程,日历没人替它预加载 ⇒ 首次读不到那一年就现加载一次。
    """
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory
    except Exception:  # noqa: BLE001 · 读不到日历不许让探针崩
        return d.weekday() < 5
    try:
        return bool(is_trading_day(d))
    except Exception:  # noqa: BLE001 · 本进程还没加载这一年
        try:
            load_calendar_into_memory([d.year])
            return bool(is_trading_day(d))
        except Exception:  # noqa: BLE001
            return d.weekday() < 5


def _window_active(when: str, d: date, is_trading: Callable[[date], bool]) -> bool:
    """窗在 `d` 这天生效吗:`trading` = 当日交易日;`court_night` = 当日交易日 ∨ 次日交易日."""
    if is_trading(d):
        return True
    return when == "court_night" and is_trading(d + timedelta(days=1))


def restart_sensitive_window(
    now_bj: datetime, *, is_trading: Callable[[date], bool] | None = None
) -> str | None:
    """这一刻是否落在**当天生效的**禁重启窗 · 返窗口标签或 None.

    `is_trading` 缺省读交易日历(测试可注入);只在时刻落进某个窗时才查日历。
    """
    t = (now_bj.hour, now_bj.minute)
    if _RESTART_LUNCH_OK_BJ[0] <= t < _RESTART_LUNCH_OK_BJ[1]:
        return None  # 午间放行段(2026-10-14 · 见常量注释)· 交易日 / 非交易日都不敏感
    for lo, hi, when in _RESTART_SENSITIVE_WINDOWS_BJ:
        if lo <= t < hi and _window_active(when, now_bj.date(), is_trading or _is_trading_day_bj):
            return f"{lo[0]:02d}:{lo[1]:02d}-{hi[0]:02d}:{hi[1]:02d}"
    return None


def _parse_app_uptimes(jlist_stdout: str) -> dict[str, float]:
    """`pm2 jlist` → {app: 本次启动的 epoch 秒}(`pm2_env.pm_uptime` 是毫秒)· 解析失败返 {}."""
    idx = jlist_stdout.find("[")
    if idx < 0:
        return {}
    try:
        arr = json.loads(jlist_stdout[idx:])
    except (ValueError, json.JSONDecodeError):
        return {}
    out: dict[str, float] = {}
    if not isinstance(arr, list):
        return out
    for item in arr:
        if not isinstance(item, dict):
            continue
        name, env = item.get("name"), item.get("pm2_env")
        up = env.get("pm_uptime") if isinstance(env, dict) else None
        if isinstance(name, str) and isinstance(up, (int, float)):
            out[name] = float(up) / 1000.0
    return out


def _killed_txt(killed: list[str] | None) -> str:
    """把 `running_jobs_at` 的三态渲染成人话 · **「没查成」与「查了没有」必须不一样**."""
    if killed is None:
        return "未能读出(日志不可读)"
    if not killed:
        return "无(已核 · 重启那刻没有 job 在跑)"
    return str(killed)


def running_jobs_at(cutoff: datetime, *, tail_bytes: int = 262144) -> list[str] | None:
    """截至 `cutoff` 仍「只见 job_start 不见 job_end」的 job id(= 被 kill 掉且不会被补的那批).

    读今日 `logs/db-*.log` 尾部,按 id 记最后一次事件;最后一次是 `job_start` 的就是它。

    🔴 **三态返回(2026-09-09 修 · 原来是两态,而两态把话说反了)**:
      · `None`  = **没查成**(日志文件不在 / 读不动 / 解析不出)
      · `[]`    = **查了,没有**(重启那一刻没有 job 被 kill —— 这是最常见也最正常的一天)
      · `[ids]` = 查了,这些 job 被 kill 且不会被补

    **原实现两态都返 `[]`**,卡面 `killed or '未能读出'` 于是把「查了、没有」也印成
    「未能读出」——「**有结论时假装没查成**」,方向与 docstring 的本意正好相反。
    2026-09-09 15:08 一次真重启实测:当刻 15:07:11 `fetch_endgame_post_close` 刚收工、
    15:12 才有下一班,**确实没有 job 在跑**,而回执写的是「当时在跑的 job=未能读出」。
    ⇒ 与 `DEC-162 P3-6`(exclude 扫描 sentinel)、`_is_trading_day` 三态同一条纪律:
    **「没查成」与「查了没有」在卡面上必须不一样**。

    ⚠️ `cutoff` 允许 naive 或 aware:日志时间戳带时区(`+1000`),naive 的 cutoff 会被
    按**本地时区**补全再比(原写法 `ref = cutoff if ts.tzinfo is not None else ...`
    在 ts=aware ∧ cutoff=naive 时直接抛 `TypeError`)。
    """
    path = _DB_LOG_DIR / f"db-{datetime.now().strftime('%Y%m%d')}.log"
    if not path.exists():
        return None
    try:
        with path.open("rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - tail_bytes))
            tail = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    last: dict[str, str] = {}
    for line in tail.splitlines():
        if "job_start id=" in line:
            kind = "start"
        elif "job_end id=" in line or "job_fail id=" in line or "job_soft_fail id=" in line:
            # 2026-10-12:失败收场(registry 打 job_fail / job_soft_fail · 没有 job_end)也是结束 ——
            # 原只认 job_end ⇒ 当天失败过的 job 会被当成「被重启杀掉、不会被补」印上禁重启窗卡
            kind = "end"
        else:
            continue
        ts = _parse_log_ts(line)
        if ts is None:
            continue
        # ts 与 cutoff 的 aware/naive 必须先对齐(原写法在 ts=aware ∧ cutoff=naive 时抛 TypeError)
        if ts.tzinfo is not None:
            ref = cutoff if cutoff.tzinfo is not None else cutoff.astimezone()
        else:
            ref = cutoff.replace(tzinfo=None) if cutoff.tzinfo is not None else cutoff
        if ts > ref:
            continue
        jid = line.split("id=", 1)[1].split()[0]
        last[jid] = kind
    return sorted(j for j, k in last.items() if k == "start")


def check_restart_in_sensitive_window(
    jlist_stdout: str, *, now_bj: datetime | None = None
) -> dict[str, object]:
    """禁重启窗内检出**人触发**的 pm2 restart ⇒ 推一张 normal 卡(**不拦**)· 返回判定明细.

    判据三合一(缺一会误报):
      ① **重启那一刻**落在当天生效的窗内;② app 的 `pm_uptime` 比 `_RESTART_FRESH_SEC` 还新(= 刚起来的);
      ③ 这次重启**不是本脚本自己做的**(自愈重启会在 state 里留 `self_restarts` 时间戳)。
    同一次重启(按 `app:pm_uptime` 去重)只报一次。

    🔴 ① 判的是重启时刻,不是本次检查时刻(2026-09-27):原实现判「检查这一刻在不在窗里」⇒
    18:56:34 窗外那次重启被 19:00:25 的检查报成「19:00-19:15 窗内重启」;反过来 19:14:50 的窗内重启,
    下一次检查 19:15:25 已出窗 ⇒ 漏报。窗是给「重启杀掉了什么」定性的,时刻只能取重启那一刻。
    """
    now = now_bj or datetime.now(_CN_TZ)
    now_ts = now.timestamp()
    in_window: list[tuple[str, float, str]] = []
    for app, up_ts in _parse_app_uptimes(jlist_stdout).items():
        if not (0 < now_ts - up_ts <= _RESTART_FRESH_SEC):
            continue
        w = restart_sensitive_window(datetime.fromtimestamp(up_ts, _CN_TZ))
        if w is not None:
            in_window.append((app, up_ts, w))
    if not in_window:
        return {"in_window": False, "reported": []}
    win_of = {app: w for app, _u, w in in_window}
    state = _read_restart_watch()
    fresh: list[tuple[str, float]] = []
    for app, up_ts, _w in in_window:
        prev = state["self_restarts"].get(app)
        if prev:
            try:
                if now_ts - datetime.fromisoformat(prev).timestamp() <= (
                    _SELF_RESTART_ATTRIBUTION_SEC
                ):
                    continue  # 自愈重启 —— 那是探针干的,不是人干的
            except ValueError:
                pass
        if f"{app}:{int(up_ts)}" in state["reported"]:
            continue
        fresh.append((app, up_ts))
    if not fresh:
        return {"in_window": True, "window": in_window[0][2], "reported": []}
    window = win_of[fresh[0][0]]
    restarted_at = datetime.fromtimestamp(min(u for _a, u in fresh), _CN_TZ)
    killed = running_jobs_at(restarted_at)
    try:
        from src.feishu.alerts import alert_restart_in_key_window

        alert_restart_in_key_window(
            apps=[a for a, _u in fresh],
            window=window,
            now_bj=now,
            killed_jobs=killed,
            all_windows=restart_sensitive_window_labels(),
        )
    except Exception as e:  # noqa: BLE001 · 只报不拦 —— 报不出去也绝不影响自愈主流程
        _log(f"禁重启窗知会卡推送失败(不影响自愈)· {type(e).__name__}: {e}")
    for app, up_ts in fresh:
        state["reported"][f"{app}:{int(up_ts)}"] = now.isoformat(timespec="seconds")
    _write_restart_watch(state)
    _log(
        f"RESTART-IN-WINDOW · 北京 {restarted_at:%H:%M:%S} 重启落在禁重启窗 {window}(检出 {now:%H:%M})· "
        f"检出重启 {[a for a, _u in fresh]} · 当时在跑的 job={_killed_txt(killed)} · **只报不拦**"
    )
    return {
        "in_window": True,
        "window": window,
        "reported": [a for a, _u in fresh],
        "killed": killed,
    }


def _note_self_restart(apps: Sequence[str], when: datetime | None = None) -> None:
    """记下「这次重启是探针自己做的」· 供下一轮检出时归因(否则自愈会被报成人触发)."""
    state = _read_restart_watch()
    ts = (when or datetime.now(_CN_TZ)).isoformat(timespec="seconds")
    for app in apps:
        state["self_restarts"][app] = ts
    _write_restart_watch(state)


def _parse_app_status(jlist_stdout: str) -> dict[str, str]:
    """解析 `pm2 jlist` 输出 → {app_name: status}

    防御:① pm2 可能在 JSON 数组前打 banner 文本 → 从第一个 '[' 截取
    ② 重复 key(USERNAME/username)json.loads 容忍(后者覆盖 · 不报错 · PowerShell 在此处会崩)
    ③ daemon 宕时 jlist 返 [] → 返空 dict(上层据此判全 down → 触发 start · 安全幂等)
    ④ 解析失败返空 dict(保守:宁可多跑一次幂等 pm2 start 也不漏宕)
    """
    idx = jlist_stdout.find("[")
    if idx < 0:
        return {}
    try:
        arr = json.loads(jlist_stdout[idx:])
    except (ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(arr, list):
        return {}
    result: dict[str, str] = {}
    for item in arr:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        env = item.get("pm2_env")
        status = env.get("status") if isinstance(env, dict) else None
        if isinstance(name, str):
            result[name] = str(status) if status is not None else "unknown"
    return result


def _down_apps(jlist_stdout: str, required: Sequence[str]) -> list[str]:
    """required 中**非 online** 的 app(缺失 / stopped / errored 全算 down)"""
    status = _parse_app_status(jlist_stdout)
    return [app for app in required if status.get(app) != "online"]


def _pm2_env() -> dict[str, str]:
    """subprocess 环境 · 补 node 目录进 PATH(Task Scheduler 启动 python 时 PATH 可能不含 node)"""
    import os

    env = os.environ.copy()
    env["PATH"] = f"{_NODE_DIR};{env.get('PATH', '')}"
    return env


def _run_pm2(args: list[str]) -> tuple[int, str]:
    """跑 pm2 子命令 · 经 cmd /c(.cmd 需 shell context)· 返 (returncode, stdout+stderr)

    args 全为固定常量(jlist/start/save/ecosystem 路径)· 无注入面。
    """
    cmd = ["cmd", "/c", str(_PM2_CMD), *args]
    try:
        # ⚠️ 显式 utf-8 + errors=replace:pm2 输出含 box-drawing / ✓ / 中文(UTF-8)·
        # text=True 默认走 Windows locale(gbk/cp936)解码会崩 reader 线程 UnicodeDecodeError
        # → stdout 丢失 → jlist 解析空 → 误判全 down(2026-06-24 真测暴露 · 治本)
        proc = subprocess.run(  # noqa: S603 · 固定常量参数 · 无注入
            cmd,
            cwd=str(_PROJECT_ROOT),
            env=_pm2_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        return 1, "pm2 调用超时(120s)"
    except OSError as e:  # pm2.cmd 不存在 / cmd 缺失等
        return 1, f"pm2 调用 OSError · {type(e).__name__}: {e}"


#: 自愈日志轮转线(AUDIT-2026-10-29 A18:单文件只增不轮转 · 10-29 现查 6.2MB)—— 超线 ⇒ 改名 `.1`(旧 `.1` → `.2`),只留
#: `_SELFHEAL_LOG_KEEP` 份历史;读它的人(卡面「Get-Content … -Tail 30」)只看当前文件尾部,轮转不影响
_SELFHEAL_LOG_MAX_BYTES = 2 * 1024 * 1024
_SELFHEAL_LOG_KEEP = 2


def _rotate_if_big(
    path: Path, *, max_bytes: int = _SELFHEAL_LOG_MAX_BYTES, keep: int = _SELFHEAL_LOG_KEEP
) -> bool:
    """单文件超 `max_bytes` ⇒ `.1` … `.keep` 依次后移(最老的被覆盖)· 返回是否轮转 · 失败不冒泡."""
    import os

    try:
        if not path.exists() or path.stat().st_size < max_bytes:
            return False
        for i in range(keep, 1, -1):
            older = path.with_name(f"{path.name}.{i - 1}")
            if older.exists():
                os.replace(older, path.with_name(f"{path.name}.{i}"))
        os.replace(path, path.with_name(f"{path.name}.1"))
        return True
    except OSError:
        return False


def _log(message: str) -> None:
    """追加写 .state/scheduler_selfheal.log(自愈审计 · 防御不冒泡 · 超 2MB 轮转)"""
    ts = datetime.now(_CN_TZ).isoformat(timespec="seconds")
    line = f"[{ts}] {message}"
    print(line)
    try:
        path = _selfheal_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _rotate_if_big(path)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError as e:
        print(f"[selfheal] 写日志失败 · {type(e).__name__}: {e}", file=sys.stderr)


def _notify_healed(restarted: list[str], down_detail: str) -> None:
    """飞书事后知会(best-effort · 任何失败只 log 不冒泡 · 不阻塞自愈)"""
    try:
        from src.feishu.alerts import alert_scheduler_self_healed

        alert_scheduler_self_healed(
            restarted_apps=restarted,
            current_time=datetime.now(_CN_TZ),
            down_detail=down_detail,
        )
    except Exception as e:  # noqa: BLE001 · 通知失败绝不阻塞自愈主流程
        _log(f"飞书自愈知会失败(不影响自愈)· {type(e).__name__}: {e}")


def _wait_until_up(required: Sequence[str], *, attempts: int = 6, interval_s: int = 3) -> list[str]:
    """轮询等 app 真 online(pm2 start 返回时 app 常仍在 launching · 尤其 scheduler 81 job 启动慢)

    每 interval_s 秒查一次 jlist · 全 online 即返 [] · 最多 attempts 次(默认 ~18s)。
    返回最后一轮仍 down 的 app 列表(空 = 全恢复)。
    """
    last_down = list(required)
    for _ in range(attempts):
        time.sleep(interval_s)
        _rc, out = _run_pm2(["jlist"])
        last_down = _down_apps(out, required)
        if not last_down:
            return []
    return last_down


_FIRE_PROBE_STALE_MIN = 15
_DB_LOG_DIR = _PROJECT_ROOT / "logs"


def _parse_log_ts(line: str) -> datetime | None:
    """日志行首时间戳 → datetime(**优先带 tz 偏移** · 读不出偏移才退 naive)· 纯函数.

    🔴 2026-09-02 · PLAN 1.18 / DEC-210(L6 F-08)· **DST 日误重启的治本**。
    loguru sink 写的是 `2026-09-02 00:00:00.027 +1000 | INFO | db | job_end ...` ——
    偏移**一直都在行里**,原实现只取 `line[:19]` 把它扔了,然后拿 naive 本地钟相减。
    平时自洽(写方与探针同一系统钟),但 **DST 切换那一刻不自洽**:
    2026-10-04 02:00 本地钟前跳 1h ⇒ 跳变前写的行与跳变后的 `now()` 相减凭空多出 60min
    ⇒ 超过 15min 阈值 ⇒ `FIRE-PROBE STALE` ⇒ **一次无谓的 pm2 restart**
    (调度器重启 = 重注册全部 job,还可能漏 fire —— 为了一个时钟错觉付真代价)。
    ⇒ 带 tz 的两侧都是绝对时刻,跳变对差值没有影响。

    两种形态都认:带毫秒(现役 sink · 29 字符)与不带毫秒(旧行 · 25 字符);
    两者都读不出偏移 ⇒ 退回 naive(老日志兼容 · 调用方按 naive 相减)。
    """
    for end, fmt in ((29, "%Y-%m-%d %H:%M:%S.%f %z"), (25, "%Y-%m-%d %H:%M:%S %z")):
        try:
            return datetime.strptime(line[:end], fmt)
        except ValueError:
            continue
    try:
        return datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _last_job_end_age_minutes() -> float | None:
    """读今日 db-*.log 尾 · 返最后一条 job_end 距今分钟 · 读不到返 None(诚实).

    日志行首格式 `2026-07-04 20:52:46.027 +1000 | INFO | db | job_end ...`(src/core/logging sink)。
    ⚠️ loguru 时间戳 = **本机本地时间**(UTC+10 · 非北京)· 带 tz 偏移时按绝对时刻相减
    (见 `_parse_log_ts`:DST 日 naive 相减会凭空多出 1h);读不出偏移才退回本地 naive 对比
    (写方与探针同一系统钟 · 自洽;误用 _CN_TZ 会把 ts 推到未来 → age 恒负 → 探针永不触发)。
    文件名日期同为本地日(loguru rotation 本地钟)。
    """
    now_local = datetime.now()  # 本地 naive(与日志写方同钟 · 也用于选文件名)
    candidates = [
        _DB_LOG_DIR / f"db-{now_local.strftime('%Y%m%d')}.log",
    ]
    latest: datetime | None = None
    for path in candidates:
        if not path.exists():
            continue
        try:
            with path.open("rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                fh.seek(max(0, size - 262144))  # 尾 256KB 足够(job_end 每 10s 一条)
                tail = fh.read().decode("utf-8", errors="replace")
        except OSError:
            continue
        for line in reversed(tail.splitlines()):
            if "job_end" not in line:
                continue
            ts = _parse_log_ts(line)
            if ts is None:
                continue
            latest = ts
            break
    if latest is None:
        return None
    # 带 tz ⇒ 两侧都用绝对时刻(DST 跳变不影响差值);无 tz ⇒ 两侧都 naive(老日志兼容)
    ref = datetime.now().astimezone() if latest.tzinfo is not None else now_local
    return (ref - latest).total_seconds() / 60.0


def _fire_liveness_probe() -> int:
    """DEC-158 D6② · pm2 online 但 >15min 无 job_end → pm2 restart scheduler + 飞书知会.

    返 0=活性正常/读不到日志(诚实跳过 · 不误杀)· 1=触发重启。
    """
    age = _last_job_end_age_minutes()
    if age is None:
        _log("FIRE-PROBE · db-*.log 读不到/无 job_end 行 · 跳过(诚实缺省 · 不据此重启)")
        return 0
    if age <= _FIRE_PROBE_STALE_MIN:
        return 0
    detail = f"pm2 online 但 {age:.0f}min 无 job_end(阈值 {_FIRE_PROBE_STALE_MIN}min)"
    _log(f"FIRE-PROBE STALE · {detail} · pm2 restart china-invest-scheduler(D6② 治 06-28 型停摆)")
    _note_self_restart(["china-invest-scheduler"])  # PLAN 8.5 · 归因:这是探针干的,不是人干的
    rc, out = _run_pm2(["restart", "china-invest-scheduler"])
    _log(f"pm2 restart rc={rc} · out={out.strip()[:200]}")
    still_down = _wait_until_up(["china-invest-scheduler"])
    if still_down:
        _log("FIRE-PROBE · 重启后仍未 online(需人工)")
        return 1
    _notify_healed(["china-invest-scheduler"], f"fire 活性探针触发:{detail}")
    return 0


def _heal() -> int:
    rc, out = _run_pm2(["jlist"])
    # PLAN 8.5 · 禁重启窗只读判据(**只报不拦** · 放在自愈之前跑,免得把自己的重启也算进去)
    try:
        check_restart_in_sensitive_window(out)
    except Exception as e:  # noqa: BLE001 · 观测件绝不许成为自愈的新故障源
        _log(f"禁重启窗判据异常(不影响自愈)· {type(e).__name__}: {e}")
    # 2026-09-27 · 崩溃循环(pm2 状态与 job_end 心跳都可能「看着健康」· 只有重启计数看得见)
    try:
        looping = check_crash_loop(out)
        if looping:
            _log(f"CRASH LOOP · {looping} · err={_err_tail()}")
            _notify_crash_loop(looping)
    except Exception as e:  # noqa: BLE001 · 观测件绝不许成为自愈的新故障源
        _log(f"崩溃循环判据异常(不影响自愈)· {type(e).__name__}: {e}")
    down = _down_apps(out, REQUIRED_APPS)

    if not down:
        probe_rc = _fire_liveness_probe()  # DEC-158 D6② · online ≠ 在 fire
        if probe_rc == 0:
            _log(f"OK · 全 online {list(REQUIRED_APPS)}(fire 活性已核)")
        return probe_rc

    down_detail = f"down={down} · pm2 jlist rc={rc}"
    # ⚠️ --only 只起宕掉的 app · 不碰健康的(2026-06-24 真测暴露:`pm2 start ecosystem` 会 bounce
    # 已 online 的 scheduler · 害它无谓重启 + 重注册 81 job + 可能漏 job fire)· --only 精准恢复
    only = ",".join(down)
    _log(f"DETECTED DOWN · {down_detail} · pm2 start --only {only} 自愈(不碰健康 app)")

    _note_self_restart(down)  # PLAN 8.5 · 归因:这是探针拉起的,下一轮别报成人触发
    start_rc, start_out = _run_pm2(["start", str(_ECOSYSTEM), "--only", only])
    save_rc, _ = _run_pm2(["save"])
    _log(f"pm2 start rc={start_rc} · pm2 save rc={save_rc} · out={start_out.strip()[:300]}")

    # 复核:轮询等到真 online(治 pm2 start 早返回 → 误判 incomplete 的竞态 · 2026-06-24 真测暴露)
    still_down = _wait_until_up(REQUIRED_APPS)
    if still_down:
        _log(f"RESTART INCOMPLETE · 仍 down={still_down}(需人工)")
        return 1

    _log(f"HEALED · 已重启恢复 {down}")
    _notify_healed(down, down_detail)
    return 0


def main() -> int:
    # ⚠️ 顶层兜底:无人值守 watchdog(Task Scheduler)· 未捕获异常只进 stderr 会被丢弃 →
    # 故障无痕。必须 catch + 落 .state/scheduler_selfheal.log 留证(2026-06-24 真测暴露:
    # 一次 run DETECTED DOWN 后崩溃 · 2>$null 下无任何痕迹)。
    try:
        return _heal()
    except Exception:  # noqa: BLE001 · watchdog 顶层兜底 · 任何异常落盘留证后退 1
        _log("CRASH · 自愈脚本未捕获异常:\n" + traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
