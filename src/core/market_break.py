"""休市段停机日历 + 周锚日接力(2026-10-16 · 用户:(略)·
2026-10-29 DEC-315:复市前一天下午 14 点以后开机 · 周锚日三棒接力)

## 三个概念(全部按交易日历算 · 不按星期几)

- **L = 段前最后交易日**:交易日 ∧ 次一日历日不是交易日(普通周 = 周五;长假 = 节前最后一天)。
- **P = 复市前一天**:非交易日 ∧ 次一日历日是交易日(普通周 = 周日;长假 = 假期最后一天;周一休市 = 周一)。
- **停机窗** = [L 的 `BREAK_CUTOFF`, P 的 `P_BOOT`):这段时间电脑可以关着。落在窗内的定时任务按政策表
  `src/scheduler/market_break_policy.py` 处理:跳过(复市前一天自己那班覆盖)/ 挪到 P 开机后补跑一次 /
  提前到 L 停机前跑。

## 两条线为什么是这两个数(判据五件 · `constant_registry` 登记)

- `BREAK_CUTOFF = 20:30`:L 当天收盘后的取数链跟各数据源发布时刻走(龙虎榜 19:00 · 资金流 19:30 · ETF 19:50 ·
  证据包 20:08 · tushare 应急复核 20:20),最晚一班 20:20 起、实测 1 分钟内结束 ⇒ 20:30 之后的只剩重试与收尾。
  这些取数大多只能按「当天」口径取、SQL 里大量 `CURRENT_DATE`,整体挪到周日要逐个改目标日期且部分源只能当天取 ⇒
  不挪,收盘链跑完再关机(用户:(略))。
- `P_BOOT = 14:00`(DEC-315 · 2026-10-29 用户:(略)):开机线 = 用户
  复市前一天下午开机的时刻。线前落进窗的作业按政策表跳过 / 开机后补跑;线后的照常跑。周日上午原先在线后照常跑的
  作业(`fund_sector_allocation` / `tushare_supplement_ann_nontrading` 09:30 · `night_chain_status` 08:50 ·
  `schedule_reconcile` 09:00 等)现在落进窗,政策表里早已登记(defer / skip),补跑在 `break_catchup` 里先做完。
  原值 08:30 的前提「周锚轻会 10:00 之前补完」随周锚轻会挪到下午而不成立(10-18 / 10-25 两次实证:周日 09:21 /
  13:30 开机,补跑与周锚轻会撞在一起)。开机晚于线 ⇒ 线到开机之间的作业算漏跑(开机漏跑恢复照旧处理)。

## 周任务锚日

周日锚的周任务(系统维护会 · 周锚轻会 · 周会 · 周日 0-LLM 周 job)在**含周日的休市段**跑在 P:普通周末 P = 周日不变;
长假跑在假期最后一天;周一休市跑在周一。段内的那个周日不跑(电脑关着)。

## 周锚日接力(DEC-315 · `weekly-gate --task <本棒> --after <前一棒>`)

开机时刻不固定,而 Claude Code 定时任务开机时会把错过的槽各补触发一次(10-25 实证:13:30 开机两条任务同时补触发)
⇒ 只靠写死钟点排不出先后。三棒按 `RELAY_ORDER` 接力:**开机 → 本地作业补跑(`break_catchup`)→ 系统维护会 →
周锚轻会 → 周会 → 夜链**。每棒第 0 步跑门,门把本棒状态写进 `RELAY_STATE`(`wait` / `run`),收尾跑 `weekly-done`
写 `done`。下一棒的门读前一棒:
- 前一棒 `done`(或它今天的终稿首行已是 `DONE`)⇒ GO;
- 前一棒 `wait` / `run` ⇒ WAIT(每 2 分钟重跑门);
- 前一棒今天没登记(停用 / 没触发 / 还没轮到它的门)⇒ 先等 `RELAY_NO_SHOW_MIN` 分钟(开机补触发时两棒同时起跑,
  前一棒的门晚几秒才写状态),还没有就 GO(它今天不跑);
- 前一棒 `run` 却 `RELAY_RUN_STALE_MIN` 分钟没动静(接力状态与它的 ckpt 都没更新)/ `wait` 却 `RELAY_WAIT_STALE_MIN` 分钟没再跑门
  ⇒ 判它断了,本棒照跑并写 `RELAY_DEAD`(不干等满上限);
- 本棒等满 `RELAY_MAX_WAIT_MIN` 分钟 ⇒ 照跑并在输出里写 `RELAY_TIMEOUT`;
- 第一棒带 `--not-after 19:00`(stub · DEC-324):过了点还没开跑 ⇒ SKIP 并记 `skip`(让路 · 下一棒的门当它收棒);
- 过了北京 0 点还认昨天的周锚日到 `ANCHOR_LATE_CUTOFF`(周会被推过 24:00 不整周丢 · 输出里的日期 = 周锚日,ckpt / 终稿用它)。
状态与终稿一律落**主检出**(`main_checkout()` · 在工作树里跑也一样 · 认不出主检出 ⇒ ERROR 不放行)。
开机补跑没做完 ⇒ 带 `--after-catchup` 的棒 WAIT,最长 `CATCHUP_MAX_WAIT_MIN` 分钟。
Code 会话周日合入前可跑 `invest-busy`:看有没有投资任务在跑(读法见该子命令 · 维护会已不合入 · DEC-324)。
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import tempfile
import time as time_mod
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.core.time_utils import now_cn, trading_day_or_none

BJ = ZoneInfo("Asia/Shanghai")

#: L 当天几点之后可以关机(停机窗起点 · 北京时)
BREAK_CUTOFF = time(20, 30)
#: P 当天的开机线(停机窗终点 · 北京时 · 开机后补跑从这里起 · DEC-315:复市前一天下午 14 点以后开机)
P_BOOT = time(14, 0)
#: 往前 / 往后找交易日的上限(春节最长 9 个非交易日 · 留足)
_MAX_SCAN_DAYS = 30

#: 本文件所在检出(主检出或工作树)· 状态与产物路径一律经 `main_checkout()` 落主检出
_CHECKOUT = Path(__file__).resolve().parents[2]


def _td(d: date) -> bool | None:
    return trading_day_or_none(d)


def is_last_before_break(d: date) -> bool:
    """`d` 是不是段前最后交易日 L(交易日 ∧ 次日非交易日)· 日历答不出 ⇒ False(不停机)."""
    return _td(d) is True and _td(d + timedelta(days=1)) is False


def is_pre_open_day(d: date) -> bool:
    """`d` 是不是复市前一天 P(非交易日 ∧ 次日交易日)· 日历答不出 ⇒ False."""
    return _td(d) is False and _td(d + timedelta(days=1)) is True


def break_of(d: date) -> tuple[date, date] | None:
    """`d` 所在的休市段 `(L, P)` · `d` 是 L 或段内非交易日(含 P)⇒ 返段;普通交易日 / 日历答不出 ⇒ None."""
    t = _td(d)
    if t is None:
        return None
    if t:
        if _td(d + timedelta(days=1)) is not False:
            return None
        last = d
    else:
        cur = d - timedelta(days=1)
        for _ in range(_MAX_SCAN_DAYS):
            tc = _td(cur)
            if tc is None:
                return None
            if tc:
                break
            cur -= timedelta(days=1)
        else:
            return None
        last = cur
    cur = last + timedelta(days=1)
    for _ in range(_MAX_SCAN_DAYS):
        tn = _td(cur + timedelta(days=1))
        if tn is None:
            return None
        if tn:
            return (last, cur)
        cur += timedelta(days=1)
    return None


def window(last: date, pre_open: date) -> tuple[datetime, datetime]:
    """停机窗 `[L BREAK_CUTOFF, P P_BOOT)`(北京时 · tz-aware)."""
    return (
        datetime.combine(last, BREAK_CUTOFF, tzinfo=BJ),
        datetime.combine(pre_open, P_BOOT, tzinfo=BJ),
    )


def window_of(d: date) -> tuple[datetime, datetime] | None:
    """`d` 所在休市段的停机窗 · 不在段内 ⇒ None."""
    b = break_of(d)
    return None if b is None else window(*b)


def in_break_window(now: datetime | None = None) -> bool:
    """`now` 落在停机窗内吗(北京时)· 日历答不出 ⇒ False(照常跑 · 不因日历故障停任务)."""
    now = (now or now_cn()).astimezone(BJ)
    w = window_of(now.date())
    return w is not None and w[0] <= now < w[1]


def span_days(last: date, pre_open: date) -> list[date]:
    """L 之后到 P(含)的每一个非交易日."""
    return [last + timedelta(days=i) for i in range(1, (pre_open - last).days + 1)]


def weekly_anchor_today(d: date) -> bool:
    """周日锚的周任务今天跑不跑:今天是 P ∧ 本休市段含周日 · 日历答不出 ⇒ 退周历(今天是周日)."""
    if _td(d) is None:
        return d.weekday() == 6
    b = break_of(d)
    if b is None or d != b[1]:
        return False
    return any(x.weekday() == 6 for x in span_days(*b))


def too_early(now: datetime, not_before: time) -> bool:
    """开机补触发早于本任务正常时刻吗(北京时 · 纯函数).

    🔴 2026-10-18 实证:桌面应用开机时对每个任务补跑一次「最近错过的那一槽」(官方文档 Missed runs · 无开关)
    ⇒ 周五夜停机、周日 09:21 开机,周六错过的周会 19:30 槽在 09:22 被补触发,周锚日门只看日期 ⇒ RUN ⇒
    周会提前十个小时开跑(上游 18:00 `council_vs_research` / 18:50 `mainline_entry_score` 本周的数还没出 · 用户手动中断)。
    周锚日的正常槽之后还会再触发 ⇒ 早于正常时刻的那次直接退。
    """
    return now.astimezone(BJ).time() < not_before


#: `break_catchup` 的状态文件(写方 `src/fetch/market_break_jobs.STATE_PATH` · 同一份 · 这里只读)· None = 主检出默认路径(测试注入)
CATCHUP_STATE: Path | None = None


class MainCheckoutUnknownError(RuntimeError):
    """认不出主检出(调用方报错不放行 · 不许静默当成「没有在跑的」)."""


def main_checkout(start: Path | None = None) -> Path:
    """本检出所属的**主检出**根(纯文件系统 · 与 `git rev-parse --git-common-dir` 同义 · 同 `scripts/hook_waivers.main_root`).

    🔴 DEC-315 独立评审(2026-10-29):接力状态 / 开机补跑状态 / 终稿目录原先锚**当前检出** —— 系统维护会在工作树里跑
    `invest-busy` 会读 `<工作树>/var/…`(不存在)⇒ 恒 IDLE ⇒ 周锚轻会在跑时照合并重启;`weekly-done` 写到工作树里,
    周锚轻会的门永远等不到收棒。状态与产物只住主检出 ⇒ 一律锚主检出。`.git` 是目录 ⇒ 这里就是主检出;
    是文件(`gitdir: …/.git/worktrees/<名>`)⇒ 读 `commondir` 回到主仓 `.git` 的上一级;都认不出 ⇒ 抛。
    """
    d = start or _CHECKOUT
    g = d / ".git"
    if g.is_dir():
        return d
    if g.is_file():
        try:
            line = g.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as e:
            raise MainCheckoutUnknownError(f"读不了 {g}:{e}") from e
        if line.startswith("gitdir:"):
            gitdir = Path(line.split(":", 1)[1].strip())
            if not gitdir.is_absolute():
                gitdir = (d / gitdir).resolve()
            common = gitdir
            cd = gitdir / "commondir"
            if cd.is_file():
                with contextlib.suppress(OSError):
                    common = (gitdir / cd.read_text(encoding="utf-8").strip()).resolve()
            if common.name == ".git" and (common.parent / ".git").is_dir():
                return common.parent
    raise MainCheckoutUnknownError(f"{d} 不是 git 检出(没有 .git 目录或 gitdir 指针)")


def _catchup_path() -> Path:
    return CATCHUP_STATE or main_checkout() / "var" / "state" / "market_break_catchup.json"


def catchup_pending(d: date, *, state_path: Path | None = None) -> str | None:
    """今天(P)的休市段补跑还没做完吗 · 返一句说明(未完)或 None(已完 / 今天不是 P / 读不到状态按已完 · 不因文件故障卡任务).

    🔴 2026-10-18(旧设计残留审计 E-11):周锚日门原先只看钟点 —— 10-18 09:21 开机,补跑 09:30 起 10:11 完,
    周锚轻会 10:00 开跑时周任务还在补;开机再晚一点,研报 / 公告 / 筹码复核也会赶不上。DEC-315 起开机线 14:00、
    三棒接力:第一棒(系统维护会)与周锚轻会都带 `--after-catchup` 等它做完。认不出主检出 ⇒ 抛(由 CLI 报错)。
    """
    b = break_of(d)
    if b is None or d != b[1]:
        return None
    try:
        st = json.loads((state_path or _catchup_path()).read_text(encoding="utf-8")).get(str(d))
    except (OSError, ValueError):
        return None
    if st is None:
        return "休市段补跑还没开始(开机后 10 分钟内起跑)"
    if not st.get("done_at"):
        return f"休市段补跑进行中(起于 {str(st.get('started_at') or '?')[11:16]})"
    return None


def boot_gap(when: datetime, now: datetime, *, state_path: Path | None = None) -> bool:
    """`when` 落在复市前一天开机线之后、**本次开机之前**的空档里吗(电脑还没开 · 计划内 · 不算漏跑).

    🔴 DEC-315 独立评审:开机线 14:00 是「用户周日下午 14 点以后开机」,开机晚于线时 [14:00, 开机) 里到点的 cron
    (高频的看门狗 / 刷新类)被报漏跑 ⇒ 每个周日一张噪声卡(进程活着睡过去、醒来时 APScheduler 对每个 job 报最后一个
    错过的槽)。判「本次开机」= 本段 `break_catchup` 还没起跑(它是开机后第一件事);起跑过 ⇒ 机器早开过、之后的空档是真漏跑。
    判不出(状态文件坏 / 认不出主检出)⇒ False(照报)。
    """
    w = when.astimezone(BJ)
    n = now.astimezone(BJ)
    b = break_of(w.date())
    if b is None or w.date() != b[1] or w.time() < P_BOOT or not w < n:
        return False
    try:
        p = state_path or _catchup_path()
    except MainCheckoutUnknownError:
        return False
    try:
        st = json.loads(p.read_text(encoding="utf-8")).get(str(b[1]))
    except OSError:
        st = None  # 状态文件还没有 = 补跑从没起过
    except ValueError:
        return False
    return not (st and st.get("started_at"))


# ── 周锚日接力(DEC-315 · 模块头「周锚日接力」)──

#: 接力状态(读写方 = 本模块 CLI · 各周任务第 0 步门写 wait / run / skip、收尾 `weekly-done` 写 done)· None = 主检出默认路径
RELAY_STATE: Path | None = None
#: 终稿与 ckpt 目录(终稿首行 `SEG_STATUS: DONE` = 那一棒收了 · 收棒没写 `weekly-done` 时的兜底)· None = 主检出默认路径
OUTPUTS_DIR: Path | None = None
#: 棒序(维护会 → 周锚轻会 → 周会 · 夜链不在接力里:它有自己的开庭夜闸与时槽)
RELAY_ORDER: tuple[str, ...] = ("system_maintenance", "industry_chain_research", "weekly_review")
#: 前一棒今天没登记过 ⇒ 本棒先等几分钟(开机补触发时两棒同一刻起跑,前一棒的门晚几秒才写状态)
RELAY_NO_SHOW_MIN = 10
#: 本棒等前一棒最长几分钟 —— 到点照跑(会话死了不会收棒)· 维护会时长上限 120 + 开机补跑 60
RELAY_MAX_WAIT_MIN = 180
#: 前一棒 `run` 但 ckpt 与接力状态都这么久没动 ⇒ 判它死了(本棒 GO 记 RELAY_DEAD · 不干等满上限)
RELAY_RUN_STALE_MIN = 45
#: 前一棒 `wait` 但这么久没再跑门(门每 2 分钟重跑)⇒ 判它死了
RELAY_WAIT_STALE_MIN = 15
#: 等开机补跑最长几分钟(与 2026-10-18 起 stub 写的「最长等 60 分钟」同一个数)
CATCHUP_MAX_WAIT_MIN = 60
#: 周锚日的门过了北京 0 点还认昨天的周锚日到几点(周会被推过 24:00 不整周丢 · 之后不再起跑 · 让路给周一盘前链)
ANCHOR_LATE_CUTOFF = time(4, 0)
#: `invest-busy`:ckpt 多少分钟内动过且终稿没 DONE ⇒ 那个任务算在跑
BUSY_FRESH_MIN = 20
_DONE_HEAD_RE = re.compile(r"^(?:SEG_STATUS|MR_STATUS):\s*DONE\b")
_CKPT_RE = re.compile(r"^(?P<task>[a-z][a-z0-9_]*)-(?P<d>\d{8})(?:-[a-z]+)?-ckpt\.md$")
_LOCK_WAIT_S = 10.0
_LOCK_STALE_S = 60.0


def _relay_path() -> Path:
    return RELAY_STATE or main_checkout() / "var" / "state" / "weekly_relay.json"


def _outputs_dir() -> Path:
    return OUTPUTS_DIR or main_checkout() / "var" / "cowork_outputs"


def anchor_day(now: datetime) -> date | None:
    """此刻属于哪个周锚日:今天是 ⇒ 今天;北京 0 点到 `ANCHOR_LATE_CUTOFF` 之间且昨天是 ⇒ 昨天(周会被推过 24:00);否则 None."""
    n = now.astimezone(BJ)
    today = n.date()
    if weekly_anchor_today(today):
        return today
    y = today - timedelta(days=1)
    if n.time() < ANCHOR_LATE_CUTOFF and weekly_anchor_today(y):
        return y
    return None


def _load_relay(path: Path | None = None) -> dict[str, Any]:
    """读接力状态 · 文件不在 ⇒ {};读到坏文件 ⇒ 稍等重读一次(别的门正在换文件)再按缺位处理."""
    p = path or _relay_path()
    for attempt in range(2):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except OSError:
            return {}
        except ValueError:
            if attempt == 0:
                time_mod.sleep(0.3)
                continue
            logger_warn(f"market_break · 接力状态 {p} 读坏两次 ⇒ 按缺位处理")
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def logger_warn(msg: str) -> None:
    with contextlib.suppress(Exception):
        from src.core.logging import get_logger

        get_logger("fetch").warning(msg)


@contextlib.contextmanager
def _relay_lock(p: Path) -> Any:
    """接力状态的读-改-写锁(两棒的门同一刻起跑会互相覆盖)· 拿不到锁超时 ⇒ 照写(宁可覆盖一格,不让门卡死)."""
    lock = p.with_name(p.name + ".lock")
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = None
    deadline = time_mod.monotonic() + _LOCK_WAIT_S
    while fd is None:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time_mod.time() - lock.stat().st_mtime > _LOCK_STALE_S:
                    lock.unlink()
                    continue
            if time_mod.monotonic() > deadline:
                break
            time_mod.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
            with contextlib.suppress(OSError):
                lock.unlink()


def _save_relay(state: dict[str, Any], path: Path | None = None) -> None:
    """原子写(同目录临时文件 + `os.replace`)· 只留近 14 天(文件不长大)."""
    p = path or _relay_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    keep = sorted(state)[-14:]
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({k: state[k] for k in keep}, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def relay_mark(
    d: date, task: str, status: str, now: datetime, *, path: Path | None = None, note: str = ""
) -> dict[str, Any]:
    """写本棒这一周锚日的状态(`wait` 保留首次等待时刻 `since`)· 返回写进去的那一格."""
    p = path or _relay_path()
    with _relay_lock(p):
        state = _load_relay(p)
        day = state.setdefault(str(d), {})
        prev = day.get(task) or {}
        ts = now.astimezone(BJ).isoformat(timespec="seconds")
        since = prev.get("since") if prev.get("state") == "wait" and status == "wait" else ts
        cell = {"state": status, "since": since, "at": ts}
        if note:
            cell["note"] = note
        day[task] = cell
        _save_relay(state, p)
    return cell


def _final_done(d: date, task: str, outputs_dir: Path | None = None) -> bool:
    """那一棒这一周锚日的终稿是 DONE 吗(收棒忘了写 `weekly-done` 的兜底).

    推送器推完会把终稿挪进 `archived/<YYYY-MM>/` 并在首行前加一行 `<!-- pushed … -->`(实测 10-25 周会终稿)⇒
    根目录与归档两处都找,前三行任一行是 `SEG_STATUS: DONE` / `MR_STATUS: DONE` 即算(归档月份按推送时刻,月末跨月两个月都找)。
    """
    base = outputs_dir or _outputs_dir()
    name = f"{task}-{d:%Y%m%d}-final.md"
    nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    for f in (
        base / name,
        base / "archived" / f"{d:%Y-%m}" / name,
        base / "archived" / f"{nxt:%Y-%m}" / name,
    ):
        try:
            with f.open(encoding="utf-8", errors="replace") as fh:
                head = [fh.readline().strip() for _ in range(3)]
        except OSError:
            continue
        if any(_DONE_HEAD_RE.match(h) for h in head):
            return True
    return False


def pred_status(
    d: date, pred: str, *, path: Path | None = None, outputs_dir: Path | None = None
) -> str:
    """前一棒这一周锚日的状态:`done` / `skip` / `run` / `wait` / `none`(没登记)· 纯读."""
    if _final_done(d, pred, outputs_dir):
        return "done"
    cell = _load_relay(path).get(str(d), {}).get(pred) or {}
    st = str(cell.get("state") or "")
    return st if st in ("done", "skip", "run", "wait") else "none"


def pred_stale_min(
    d: date,
    pred: str,
    now: datetime,
    *,
    path: Path | None = None,
    outputs_dir: Path | None = None,
) -> float | None:
    """前一棒多少分钟没动静了(接力状态 `at` 与它的 ckpt mtime 取较新)· 两样都没有 ⇒ None."""
    marks: list[float] = []
    cell = _load_relay(path).get(str(d), {}).get(pred) or {}
    with contextlib.suppress(TypeError, ValueError):
        marks.append(datetime.fromisoformat(str(cell.get("at"))).timestamp())
    ck = (outputs_dir or _outputs_dir()) / "_work" / f"{pred}-{d:%Y%m%d}-ckpt.md"
    with contextlib.suppress(OSError):
        marks.append(ck.stat().st_mtime)
    if not marks:
        return None
    return max(0.0, (now.timestamp() - max(marks)) / 60)


def relay_decide(
    d: date,
    me: str,
    now: datetime,
    *,
    after: str | None = None,
    catchup_msg: str | None = None,
    max_wait_min: int = RELAY_MAX_WAIT_MIN,
    path: Path | None = None,
    outputs_dir: Path | None = None,
) -> tuple[str, str]:
    """本棒走不走(`RUN` / `WAIT`)+ 一句说明 · 写本棒状态(WAIT ⇒ wait · RUN ⇒ run;本棒已收 / 已让路 ⇒ 不动)."""
    mine = _load_relay(path).get(str(d), {}).get(me) or {}
    if mine.get("state") == "done":
        return "RUN", "本棒今天已收棒(ckpt 已 DONE ⇒ 按 spec 一行退)"
    since_s = mine.get("since") if mine.get("state") == "wait" else None
    try:
        since = datetime.fromisoformat(since_s) if since_s else now
    except ValueError:
        since = now
    waited = max(0.0, (now - since).total_seconds() / 60)
    waits: list[str] = []
    if catchup_msg and waited < CATCHUP_MAX_WAIT_MIN:
        waits.append(catchup_msg)
    notes: list[str] = []
    if catchup_msg and waited >= CATCHUP_MAX_WAIT_MIN:
        notes.append(
            f"开机补跑等满 {CATCHUP_MAX_WAIT_MIN} 分钟仍未完 · 照跑 · 终稿未完成清单记 CATCHUP_PENDING"
        )
    if after:
        ps = pred_status(d, after, path=path, outputs_dir=outputs_dir)
        if ps in ("wait", "run"):
            stale = pred_stale_min(d, after, now, path=path, outputs_dir=outputs_dir)
            limit = RELAY_RUN_STALE_MIN if ps == "run" else RELAY_WAIT_STALE_MIN
            if stale is not None and stale > limit:
                notes.append(
                    f"前一棒 {after} 状态 {ps} 但 {stale:.0f} 分钟没动静(> {limit})⇒ 判它断了 · 照跑 · 终稿未完成清单记 RELAY_DEAD"
                )
            elif waited < max_wait_min:
                waits.append(
                    f"前一棒 {after} {'在等开机补跑 / 它的前一棒' if ps == 'wait' else '在跑'}"
                )
            else:
                notes.append(
                    f"等前一棒 {after} 满 {max_wait_min} 分钟仍未收棒 · 照跑 · 终稿未完成清单记 RELAY_TIMEOUT"
                )
        elif ps == "none" and waited < RELAY_NO_SHOW_MIN:
            waits.append(f"前一棒 {after} 今天还没登记(最多等 {RELAY_NO_SHOW_MIN} 分钟)")
        elif ps == "none":
            notes.append(f"前一棒 {after} 今天没起跑(等了 {RELAY_NO_SHOW_MIN} 分钟)⇒ 不等")
        elif ps == "skip":
            notes.append(f"前一棒 {after} 今天让路没开")
        else:
            notes.append(f"前一棒 {after} 已收棒")
    if waits:
        relay_mark(d, me, "wait", now, path=path, note=" · ".join(waits))
        return "WAIT", f"{' · '.join(waits)} · 已等 {waited:.0f} 分钟 · 每 2 分钟重跑本命令"
    relay_mark(d, me, "run", now, path=path, note=" · ".join(notes))
    return "RUN", " · ".join(notes)


def relay_done(d: date, task: str, now: datetime, *, path: Path | None = None) -> dict[str, Any]:
    """本棒收棒(终稿写完那一步跑 · 下一棒的门据此放行)."""
    return relay_mark(d, task, "done", now, path=path)


def invest_busy(
    now: datetime,
    *,
    path: Path | None = None,
    outputs_dir: Path | None = None,
    work_dir: Path | None = None,
    me: str = "system_maintenance",
) -> list[str]:
    """此刻有投资任务在跑吗(周日合入前问 · 纯读)· 返回在跑的说明清单,空 = 没有.

    判据:① 本周锚日接力状态里除 `me` 外有 `run` 的棒 ② 主检出 `_work/*-ckpt.md` 在 `BUSY_FRESH_MIN` 分钟内动过、
    而那个任务当天的终稿还不是 DONE。认不出主检出 ⇒ 抛(由 CLI 报错 · 不许静默 IDLE)。
    ⚠️ 判据无法区分:用户手开的投研对话 / 作战台不写 ckpt ⇒ 看不见;ckpt 久不动的长任务(子代理在跑 · 主编排没落盘)⇒
    会被当成没在跑。
    """
    out: list[str] = []
    d = anchor_day(now) or now.astimezone(BJ).date()
    for task, cell in (_load_relay(path).get(str(d)) or {}).items():
        if task != me and (cell or {}).get("state") == "run":
            out.append(f"接力 {task} 在跑(起于 {str(cell.get('since') or '?')[11:16]})")
    wd = work_dir or ((outputs_dir or _outputs_dir()) / "_work")
    with contextlib.suppress(OSError):
        for f in sorted(wd.glob("*-ckpt.md")):
            m = _CKPT_RE.match(f.name)
            if not m or m.group("task") == me:
                continue
            age = (now.timestamp() - f.stat().st_mtime) / 60
            if age > BUSY_FRESH_MIN:
                continue
            task, ds = m.group("task"), m.group("d")
            try:
                fd = date(int(ds[:4]), int(ds[4:6]), int(ds[6:]))
            except ValueError:
                continue
            if not _final_done(fd, task, outputs_dir):
                out.append(f"{f.name} {age:.0f} 分钟前还在写、终稿未 DONE")
    return out


def _gate(a: argparse.Namespace, now: datetime | None = None) -> int:
    """`weekly-gate` 一次判定(拆出来便于读 · 输出首词 RUN / WAIT / SKIP / ERROR)."""
    if a.after and not a.task:
        print("ERROR · --after 要和 --task 一起用(接力要记本棒等了多久)")
        return 2
    now = now or now_cn()
    if a.date:
        d = date.fromisoformat(a.date)
        run = weekly_anchor_today(d)
    else:
        ad = anchor_day(now)
        d = ad or now.date()
        run = ad is not None
    b = break_of(d)
    why = f"休市段 L={b[0]} P={b[1]}" if b else "不在休市段(交易日)"
    if not run:
        print(f"SKIP · {d} · 不是周锚日 · {why}")
        return 0
    if a.date:
        print(f"RUN · {d} · {why}")
        return 0
    late = d != now.date()  # 过了 0 点仍认昨天的周锚日:钟点门对它不适用
    if a.not_before and not late and too_early(now, time.fromisoformat(a.not_before)):
        print(
            f"SKIP · {d} · 未到本任务时刻 {a.not_before}(开机补触发错过的槽 · 今天的正常槽会再触发)· {why}"
        )
        return 0
    try:
        if a.not_after and a.task:
            cur = (_load_relay().get(str(d)) or {}).get(a.task) or {}
            if cur.get("state") not in ("run", "done") and (
                late or now.time() >= time.fromisoformat(a.not_after)
            ):
                relay_mark(
                    d, a.task, "skip", now, note=f"过了 {a.not_after} · 让路给周锚轻会 / 周会"
                )
                print(
                    f"SKIP · {d} · 已过 {a.not_after} · 让路给周锚轻会 / 周会(本周这一棒不开 · 欠账留台账下周接着办)· {why}"
                )
                return 0
        if a.task:
            pend = catchup_pending(d) if a.after_catchup else None
            verdict, note = relay_decide(
                d, a.task, now, after=a.after, catchup_msg=pend, max_wait_min=a.max_wait
            )
            print(f"{verdict} · {d} · {note + ' · ' if note else ''}{why}")
            return 0
        if a.after_catchup:
            pend = catchup_pending(d)
            if pend:
                print(f"WAIT · {d} · {pend} · 每 2 分钟重跑本命令 · 最长等 60 分钟 · {why}")
                return 0
    except MainCheckoutUnknownError as e:
        print(f"ERROR · {d} · 认不出主检出({e})⇒ 接力状态读不到 · 别往下跑,把这一行照抄给用户")
        return 2
    print(f"RUN · {d} · {why}")
    return 0


def _cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="休市段停机日历 + 周锚日接力(只读日历 · 接力状态写主检出 var/state)"
    )
    ap.add_argument(
        "cmd", choices=("weekly-gate", "weekly-done", "weekly-status", "invest-busy", "window")
    )
    ap.add_argument("--date", default=None, help="YYYY-MM-DD · 缺省 = 今天(北京)")
    ap.add_argument(
        "--not-before",
        default=None,
        help="HH:MM 北京 · 只对今天(不带 --date)生效:现在早于它 ⇒ SKIP(开机补触发错过的槽 · 正常槽会再触发)",
    )
    ap.add_argument(
        "--not-after",
        default=None,
        help="HH:MM 北京 · 须带 --task:现在晚于它且本棒还没开跑 ⇒ SKIP 并记 skip(让路给后面几棒 · 下一棒的门当它收棒)",
    )
    ap.add_argument(
        "--after-catchup",
        action="store_true",
        help="只对今天生效:今天是复市前一天且休市段补跑没做完 ⇒ WAIT(调用方每 2 分钟重跑本命令 · 最长 60 分钟)",
    )
    ap.add_argument("--task", default=None, help="本棒任务名(接力:写本棒状态 · weekly-done 收棒用)")
    ap.add_argument(
        "--after", default=None, help="前一棒任务名(须带 --task):前一棒在等 / 在跑 ⇒ WAIT"
    )
    ap.add_argument(
        "--max-wait",
        type=int,
        default=RELAY_MAX_WAIT_MIN,
        help=f"等前一棒最长几分钟(默认 {RELAY_MAX_WAIT_MIN})· 到点照跑并记 RELAY_TIMEOUT",
    )
    a = ap.parse_args(argv)
    if a.cmd == "weekly-gate":
        return _gate(a)
    now = now_cn()
    if a.date:
        d = date.fromisoformat(a.date)
    else:
        y = now.date() - timedelta(days=1)
        d = anchor_day(now) or (y if weekly_anchor_today(y) else now.date())
    try:
        if a.cmd == "weekly-done":
            if not a.task:
                print("ERROR · weekly-done 要带 --task <本棒任务名>")
                return 2
            relay_done(d, a.task, now)
            print(f"DONE · {d} · {a.task} 收棒(下一棒的门据此放行)")
            return 0
        if a.cmd == "weekly-status":
            day = _load_relay().get(str(d)) or {}
            if not day:
                print(f"{d} · 接力状态无记录")
            for t in RELAY_ORDER:
                c = day.get(t)
                if c:
                    print(
                        f"{t}: {c.get('state')} · since {str(c.get('since'))[11:16]} · at {str(c.get('at'))[11:16]} · {c.get('note', '')}"
                    )
            return 0
        if a.cmd == "invest-busy":
            busy = invest_busy(now)
            print(("BUSY · " + " · ".join(busy)) if busy else f"IDLE · {d} · 没有投资任务在跑")
            return 0
    except MainCheckoutUnknownError as e:
        print(f"ERROR · 认不出主检出({e})⇒ 不放行:别合入 / 别收棒,照抄这一行上卡")
        return 2
    b = break_of(d)
    if b is None:
        print(f"{d} 不在休市段")
        return 0
    w_start, w_end = window(*b)
    print(f"L={b[0]} P={b[1]} · 停机窗 {w_start:%m-%d %H:%M} → {w_end:%m-%d %H:%M}(北京)")
    return 0


if __name__ == "__main__":
    sys.exit(_cli())


__all__ = [
    "BREAK_CUTOFF",
    "P_BOOT",
    "RELAY_ORDER",
    "MainCheckoutUnknownError",
    "anchor_day",
    "boot_gap",
    "break_of",
    "in_break_window",
    "invest_busy",
    "is_last_before_break",
    "is_pre_open_day",
    "main_checkout",
    "pred_stale_min",
    "pred_status",
    "relay_decide",
    "relay_done",
    "relay_mark",
    "span_days",
    "too_early",
    "weekly_anchor_today",
    "window",
    "window_of",
]
