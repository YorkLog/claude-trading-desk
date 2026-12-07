#!/usr/bin/env python
"""生产迁移 + 调度器重启的一步式部署(任何一步失败立刻停 · 2026-10-11 全量复审 B-35)

## 为什么要它

10-09 15:47 迁移 0290 部署时,会话里临时拼的一串命令(迁移 | 管道 → 种子 → 重启)里**迁移被生产防呆拦下**
(须显式 `CHINA_INVEST_ALLOW_PROD_MIGRATION=1`),而 `set -e` 被管道吞掉 ⇒ 脚本照样往下跑完了重启 ——
新代码上线、表结构没跟上,发现后才补迁移(期间恰好盘后无扫描)。四天里三次生产迁移(0289 / 0290 / 0291),
这是高频动作,「记得别用管道串」是靠记性的纪律 ⇒ 换载体(铁律 43.2)。

## 顺序(铁律 35 原子部署单元的机器面)

1. 禁重启窗(`ensure_scheduler_up.restart_sensitive_window`)内拒跑 —— 交易日 09:15~15:45 等
1b. 🔴 **规则守门 G5**(DEC-314 · 设计稿 §5.2 · 2026-10-29):跑 `RULE_GATE` 里存在的规则检查器(登记表审计 · 方法库判定句 ·
    `gen_rule_blocks --check` · `gen_rules_doc --check`)· 任一红 ⇒ 与禁重启窗同款「[STOP]」退出,`--dry-run` 照报;
    唯一出口 `--waive "<理由 ≥20 字>"` = 往 `docs/hook_waivers.yaml` 记一条 `gate: G5`(18:20 日报念)后照常部署。
    `scripts/land_worktree.py` 用同一张 `RULE_GATE` 表(单一真相在这里)。
2. `alembic upgrade head`(带 `CHINA_INVEST_ALLOW_PROD_MIGRATION=1`)· 返回码非 0 ⇒ 停
3. `alembic current` 必须等于 `alembic heads` ⇒ 不等 ⇒ 停
4. `--seed`:跑 `scripts/seed_constant_registry.py`(新判据登记 / 退役)⇒ 失败 ⇒ 停
5. 等在途 job 跑完(日志尾 job_start 没有结束行的 · 上限 5 分钟 · 超时停下不重启 · 2026-10-12 实发:杀掉跑到一半的推送器 ⇒ 庭终稿卡推两张)
6. `pm2 restart china-invest-scheduler` ⇒ 等日志出现本次启动之后的「N jobs registered」
6b. `pm2 restart china-invest-desk-panel`(best-effort · 失败只提醒不停)—— Streamlit 刷新只重跑页面脚本、
    不重载已 import 的 `src` 模块 ⇒ 不重启面板就一直跑旧口径(2026-10-14 实证:面板进程起于 10-12 15:46,
    10-13 / 10-14 的 W1-A~F · H-2 全没进,直到 09:06 手动重启)
7. 打印提醒:被 MCP 进程 import 的模块改了 ⇒ 用户完全退出桌面应用再开(铁律 35 第 2 条 · 夜链 / 哨兵 / 盘中两场在跑时别请)

用法:
    uv run python scripts/deploy_prod_migration.py --dry-run          # 只打印计划
    uv run python scripts/deploy_prod_migration.py --seed             # 迁移 + 种子 + 重启
    uv run python scripts/deploy_prod_migration.py --no-migrate       # 只重启(过窗口核 + 等注册行)
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 本脚本往 stdout 打 ⚠️,而模块层不 import src(拿不到包根那道 UTF-8 兜底)⇒ Windows 控制台 GBK 会在打印那一刻崩
# (守卫 tests/unit/test_stdout_utf8_class_guard.py)
with contextlib.suppress(Exception):  # 非 tty / 已是 utf-8 时可能不可用
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

BJ = timezone(timedelta(hours=8))
OUT_LOG = ROOT / "logs" / "pm2-scheduler.out.log"
#: 本地作战面板的 pm2 进程名(Streamlit · 只读页面 · 随调度器一起重启才吃到新 `src` · 2026-10-14)
PANEL_PM2_NAME = "china-invest-desk-panel"
_REGISTERED_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) [+-]\d{4} \| INFO .*?(\d+) jobs registered"
)

ERR_LOG = ROOT / "logs" / "pm2-scheduler.err.log"
#: 一条 job 事件行(registry 打的 job_start / job_end / job_soft_fail / job_fail · 时间戳 = 本机墙钟 + 偏移)
_JOB_EVT_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ([+-]\d{4}) \| \w+ \| \w+ \| "
    r"(job_start|job_end|job_soft_fail|job_fail) id=(\S+)"
)
#: 进程启动行(`scheduler started · N jobs registered`)· 早于最近一次启动的 job_start = 上一个进程被杀时的残行,不算在途
_PROC_START_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ([+-]\d{4}) \| \w+ \| \w+ \| scheduler started"
)
#: 本进程内开跑这么久还没结束行 ⇒ 当它卡死,不再挡重启(兜底 · 真正的残行由上面的进程启动行剔除)。
#: 🔴 2026-10-27:原值 900 秒短于真实耗时 —— `osint_investor_qa_eod` 平时 787 ~ 904 秒,10-26 22:30 开跑、
#: 22:45:10 重启时已过 910 秒 ⇒ 不算在途 ⇒ 被杀在写库前一刻,10-26 互动问答整批没入库(研判场 humanoid kill④ 只核到 10-24)
INFLIGHT_MAX_AGE_S = 3 * 3600
#: 等在途 job 跑完的上限(证据包整包重建 + 预裁 + 重渲约 3~5 分钟)
INFLIGHT_WAIT_S = 300

Runner = Callable[[Sequence[str], dict[str, str] | None], tuple[int, str]]


def inflight_jobs(texts: Sequence[str], *, now: datetime) -> list[str]:
    """日志尾里「job_start 之后还没有结束行」的 job id(纯函数 · 多份日志按时间合并).

    🔴 2026-10-12 第 ① 场监控实发:06:43:19 重启调度器时 `cowork_outputs_pusher` 06:43:08 开跑、06:43:14 已发出
    庭终稿卡、还没写回「已推」标记 ⇒ 进程被杀 ⇒ 重启后 06:44:19 再推一张 = 用户收到两张一样的卡。
    禁重启窗只挡交易时段,挡不住「此刻有 job 跑到一半」(同一下也可能杀掉跑到一半的证据包重建)。
    """
    events: list[tuple[datetime, str, str]] = []
    proc_start: datetime | None = None
    for text in texts:
        for m in _JOB_EVT_RE.finditer(text or ""):
            ts = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S %z")
            events.append((ts, m.group(3), m.group(4)))
        for m in _PROC_START_RE.finditer(text or ""):
            ts = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S %z")
            proc_start = ts if proc_start is None or ts > proc_start else proc_start
    events.sort(key=lambda e: (e[0], 0 if e[1] == "job_start" else 1))
    started: dict[str, datetime] = {}
    for ts, kind, jid in events:
        if kind == "job_start":
            started[jid] = ts
        else:
            started.pop(jid, None)
    return sorted(
        j
        for j, ts in started.items()
        if (proc_start is None or ts >= proc_start)
        and (now - ts).total_seconds() <= INFLIGHT_MAX_AGE_S
    )


def _job_event_lines(path: Path) -> str:
    """整份日志里与在途判定有关的行(job 事件 + 进程启动)· 不按字节截尾."""
    try:
        text = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(ln for ln in text.splitlines() if " job_" in ln or "scheduler started" in ln)


def _inflight_texts(out_log: Path | None = None, err_log: Path | None = None) -> list[str]:
    """在途判定读的日志面:当前 out / err 整份 + 各自最近一份轮转件.

    🔴 2026-10-28 夜实发:原来只读日志尾 400KB,而 out 日志一分钟涨约 43KB(每 10 秒一条飞书重试)⇒ 只看得见
    最近约 9 分钟开跑的 job —— `tushare_supplement_evening` 19:40 开跑、20:36 还在逐只空等超时,`job_start` 离尾 2.38MB,
    空跑报「在途 job:无」。`INFLIGHT_MAX_AGE_S` 10-27 才放宽到 3 小时,那一半因此没生效。
    pm2 按本机 00:00 与按体积(实测 10-28 本机 15:07)两种切档 ⇒ 跨切档的长 job 的开始行在上一份里,一并读。
    """
    texts: list[str] = []
    for live in (out_log or OUT_LOG, err_log or ERR_LOG):
        stem = live.name.removesuffix(".log")
        rotated = sorted(
            live.parent.glob(f"{stem}__*.log"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        for p in [*rotated[:1], live]:
            texts.append(_job_event_lines(p))
    return texts


def _wait_jobs_idle(timeout_s: int = INFLIGHT_WAIT_S) -> list[str]:
    """等到没有在途 job(返空)或超时(返仍在途的 id)· 每 3 秒重读日志(整份的 job 事件行)."""
    deadline = time.time() + timeout_s
    shown = False
    while True:
        busy = inflight_jobs(_inflight_texts(), now=datetime.now(BJ))
        if not busy or time.time() >= deadline:
            return busy
        if not shown:
            print(
                f"[wait] 有 job 跑到一半:{', '.join(busy)} —— 等它们结束再重启(上限 {timeout_s}s)"
            )
            shown = True
        time.sleep(3)


def _run(cmd: Sequence[str], env: dict[str, str] | None = None) -> tuple[int, str]:
    p = subprocess.run(  # noqa: S603 · 命令全部来自本脚本字面量
        list(cmd),
        cwd=ROOT,
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=(os.name == "nt" and cmd[0] == "pm2"),
    )
    return p.returncode, (p.stdout or "") + (p.stderr or "")


#: G5 规则守门(DEC-314 · 设计稿 §5.2)· (名字, 脚本相对路径 + 参数)· 脚本不存在就不跑 · `land_worktree` 共用这一张表
RULE_GATE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("登记表审计", ("scripts/audit_rule_registry.py",)),
    ("方法库判定句", ("scripts/audit_rule_restatement.py",)),
    ("规则生成块", ("scripts/gen_rule_blocks.py", "--check")),
    ("规则总表 RULES.md", ("scripts/gen_rules_doc.py", "--check")),
    # W9 · DEC-338:对象登记表 = 结构核 + 活引用普查(`--touched` 改动对账只在 land_worktree 真合入时另跑)
    ("对象登记表", ("scripts/audit_object_registry.py", "--census")),
)
WAIVE_MIN = 20


def rule_gate_cmds(root: Path = ROOT) -> list[tuple[str, list[str]]]:
    """G5 要跑的检查器命令(脚本在才跑)."""
    return [
        (name, ["uv", "run", "python", *args])
        for name, args in RULE_GATE
        if (root / args[0]).exists()
    ]


def rule_gate(run: Runner = _run, root: Path = ROOT) -> list[str]:
    """跑 G5 检查器 · 返回红的那几条(名字 · 命令 · 输出尾巴)· 空 = 全绿."""
    reds: list[str] = []
    for name, cmd in rule_gate_cmds(root):
        rc, out = run(cmd, None)
        if rc != 0:
            tail = " ⏎ ".join(ln for ln in out.strip().splitlines()[-4:])[:400]
            reds.append(f"{name}(`{' '.join(cmd[3:])}` rc={rc}):{tail}")
    return reds


def _record_waiver(reason: str, reds: list[str]) -> None:
    from scripts.hook_waivers import append_waiver

    append_waiver(
        ROOT,
        gate="G5",
        file="*",
        reason=f"{reason.strip()} · 部署门放过:{'; '.join(r.split('(')[0] for r in reds)}",
        by="deploy_prod_migration",
    )


def _record_window_waiver(reason: str) -> None:
    from scripts.hook_waivers import append_waiver

    append_waiver(ROOT, gate="deploy_window", file="*", reason=reason, by="deploy_prod_migration")


def _rev(text: str) -> set[str]:
    """`alembic current` / `heads` 输出 → 版本号集合(忽略 `(head)` 等后缀)."""
    return {m.group(1) for m in re.finditer(r"^([0-9a-z_]+)\b", text, re.M) if m.group(1) != "INFO"}


def deploy(
    *,
    migrate: bool,
    seed: bool,
    dry_run: bool,
    run: Runner = _run,
    window: Callable[[datetime], str | None] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(BJ),
    wait_registered: Callable[[datetime], str | None] | None = None,
    wait_idle: Callable[[], list[str]] | None = None,
    rule_gate_fn: Callable[[], list[str]] | None = None,
    waive: str | None = None,
    in_window: str | None = None,
    record_window_waiver: Callable[[str], None] | None = None,
) -> int:
    """按顺序执行,任何一步失败返非 0 并停(纯编排 · 依赖可注入,单测钉顺序).

    `in_window` = 禁重启窗内照常部署的理由(≥20 字 · 记豁免台账)—— 2026-11-23 用户「交易日 00:00 至 04:00 禁止部署
    这个可以例外 系统还没上线 不影响」:窗保护的是窗里在跑的长任务(夜链主干 · 证据包重建),七个定时任务全停着时
    窗里没有它要保护的东西。原来窗内直接 [STOP]、没有任何越过参数;不带理由照旧拒。

    `rule_gate_fn` = G5 规则守门(缺省跑 `rule_gate(run)`)· `waive` = 豁免理由(≥20 字 · 记台账后照常部署)。
    """
    if window is None:
        from scripts.ensure_scheduler_up import restart_sensitive_window

        win: Callable[[datetime], str | None] = restart_sensitive_window
    else:
        win = window
    started = now()
    w = win(started)
    if w:
        why = (in_window or "").strip()
        if len(why) < WAIVE_MIN:
            print(
                f"[STOP] 北京 {started:%H:%M} 落在禁重启窗 {w} —— 窗外再跑;确认窗里没有在跑的长任务"
                f'(夜链 · 证据包重建 · 盘中各班)⇒ --in-window "<理由 ≥{WAIVE_MIN} 字>"(记豁免台账 · 18:20 日报念)'
            )
            return 2
        if not dry_run:
            (record_window_waiver or _record_window_waiver)(
                f"禁重启窗 {w} 内部署(北京 {started:%H:%M}):{why}"
            )
        print(f"[WAIVED] 北京 {started:%H:%M} 落在禁重启窗 {w} · 已按 --in-window 记豁免后照常部署")
    reds = (rule_gate_fn or (lambda: rule_gate(run)))()
    if reds:
        if waive and len(waive.strip()) >= WAIVE_MIN and not dry_run:
            _record_waiver(waive, reds)
            print(
                f"[WAIVED] 规则守门 G5 红 {len(reds)} 条,已按 --waive 记 docs/hook_waivers.yaml(gate: G5)后照常部署"
            )
        else:
            print(
                "[STOP] 规则守门 G5 红(DEC-314 · 坏规则不上生产):\n  "
                + "\n  ".join(reds)
                + '\n先修到全绿;确要带红部署 ⇒ --waive "<理由 ≥20 字>"(记豁免台账 · 18:20 日报念)'
            )
            return 2
    elif dry_run:
        print(
            f"[DRY] 规则守门 G5 全绿({len(rule_gate_cmds()) if rule_gate_fn is None else '注入'} 项)"
        )
    steps: list[tuple[str, Sequence[str], dict[str, str] | None]] = []
    if migrate:
        steps.append(
            (
                "迁移",
                ["uv", "run", "alembic", "upgrade", "head"],
                {"CHINA_INVEST_ALLOW_PROD_MIGRATION": "1"},
            )
        )
    if seed:
        steps.append(
            ("常量种子", ["uv", "run", "python", "scripts/seed_constant_registry.py"], None)
        )
    if dry_run:
        for name, cmd, env in steps:
            print(f"[DRY] {name}: {' '.join(cmd)}" + (f"  env={env}" if env else ""))
        print(
            "[DRY] 迁移后核 alembic current == heads · 等在途 job 跑完 · 再 pm2 restart china-invest-scheduler · 等注册行"
        )
        if wait_idle is None:
            _busy = inflight_jobs(_inflight_texts(), now=datetime.now(BJ))
            print(f"[DRY] 此刻在途 job:{', '.join(_busy) if _busy else '无'}")
        return 0
    for name, cmd, env in steps:
        rc, out = run(cmd, env)
        print(f"[{name}] rc={rc}\n{out[-1500:]}")
        if rc != 0:
            print(f"[STOP] {name}失败(rc={rc})—— 不重启,先处理")
            return 1
        if name == "迁移":
            rc1, cur = run(["uv", "run", "alembic", "current"], None)
            rc2, heads = run(["uv", "run", "alembic", "heads"], None)
            if rc1 or rc2 or not _rev(heads) or _rev(cur) != _rev(heads):
                print(
                    f"[STOP] 迁移后 current {sorted(_rev(cur))} ≠ heads {sorted(_rev(heads))} —— 不重启"
                )
                return 1
            print(f"[ok] alembic current = heads = {sorted(_rev(heads))}")
    busy = (wait_idle or _wait_jobs_idle)()
    if busy:
        print(
            f"[STOP] {', '.join(busy)} 仍在跑 —— 不重启(杀到一半会重复推卡 / 半截写库)· "
            "等它们结束后用 --no-migrate 再跑" + (" · 迁移已上,只差重启" if migrate else "")
        )
        return 3
    try:
        log_offset = OUT_LOG.stat().st_size
    except OSError:
        log_offset = 0
    rc, out = run(["pm2", "restart", "china-invest-scheduler"], None)
    if rc != 0:
        print(f"[STOP] pm2 restart 失败 rc={rc}\n{out[-800:]}")
        return 1
    line = wait_registered(started) if wait_registered else _wait_registered(started, log_offset)
    if line is None:
        print(
            "[STOP] 240 秒内没等到本次启动的「jobs registered」行 —— 去看 logs/pm2-scheduler.err.log(2026-10-14 实测:201 个 job 登记完用了约 100 秒,原 90 秒差一秒就报 STOP)"
        )
        return 1
    print(f"[ok] {line}")
    rc_p, out_p = run(["pm2", "restart", PANEL_PM2_NAME], None)
    print(
        f"[ok] 本地作战面板已重启({PANEL_PM2_NAME})"
        if rc_p == 0
        else f"[WARN] 面板重启失败 rc={rc_p}(调度器已上线 · 面板仍跑旧口径 · 手动 pm2 restart {PANEL_PM2_NAME})\n{out_p[-400:]}"
    )
    print(
        "⚠️ 固定提醒(本脚本不检测改动面):若本次改动含被 MCP 进程 import 的模块(src/db/* · src/mcp_servers/*)"
        " ⇒ 用户完全退出桌面应用再开才生效;只改 src/fetch · src/scheduler 等调度器侧 ⇒ 不用"
        "(夜链 00:01~约 03:30 · 哨兵 07:30~08:30 · 盘中两场 08:40~15:06 在跑时别请)· 漏了由 19:50 mcp_version_drift 兜底报"
    )
    return 0


def _wait_registered(since: datetime, offset: int = 0, timeout_s: int = 240) -> str | None:
    """等日志里出现**本次启动之后**的「N jobs registered」行(日志时间戳是本机墙钟 · 用 epoch 比).

    🔴 从重启前记下的文件长度往后找(重启后每个 job 都在打行,只看末尾 N 字会把注册行挤出窗口 ·
    2026-10-11 首跑实证);文件变短 = 轮转了 ⇒ 整份找。
    """
    deadline = time.time() + timeout_s
    since_ts = since.timestamp()
    while time.time() < deadline:
        try:
            with open(OUT_LOG, "rb") as f:
                size = f.seek(0, 2)
                f.seek(offset if 0 < offset <= size else 0)
                tail = f.read().decode("utf-8", errors="replace")
        except OSError:
            tail = ""
        for m in reversed(list(_REGISTERED_RE.finditer(tail))):
            ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
            if ts >= since_ts - 5:
                return m.group(0)
            break
        time.sleep(3)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="生产迁移 + 调度器重启 · 任何一步失败立刻停")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seed", action="store_true", help="迁移后跑常量种子")
    ap.add_argument("--no-migrate", action="store_true", help="不迁移,只重启")
    ap.add_argument(
        "--waive",
        metavar="理由",
        help=f"规则守门 G5 红时带红部署的理由(≥{WAIVE_MIN} 字 · 记 docs/hook_waivers.yaml gate: G5)",
    )
    ap.add_argument(
        "--in-window",
        metavar="理由",
        help=f"禁重启窗内照常部署的理由(≥{WAIVE_MIN} 字 · 记 docs/hook_waivers.yaml gate: deploy_window · 窗里没有在跑的长任务才用)",
    )
    a = ap.parse_args()
    return deploy(
        migrate=not a.no_migrate,
        seed=a.seed,
        dry_run=a.dry_run,
        waive=a.waive,
        in_window=a.in_window,
    )


if __name__ == "__main__":
    sys.exit(main())
