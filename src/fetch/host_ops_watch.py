"""本机运维观察(`pending_work #606` / `#624` 从日期台账改成 18:20 日报机器面 · 2026-09-18)

两件都是「本机状态到某个时点必须有人动一下」的事,此前靠周会某天记得去查:

- **Windows 更新暂停到期**(`#606` · 背景 `#594`):为绕开 KB5124008(改坏 Hyper-V Plan9 共享 ⇒ Cowork 沙箱
  bash 整段不可用)卸载了该 KB 并暂停更新;暂停到期后 Windows 会自动重装同类累积更新,若仍带缺陷,
  夜链会回到无 bash 的回退路径。⇒ 读注册表 `PauseUpdatesExpiryTime`,**到期前 7 天起每天印倒计时 + 要核的清单**,
  过期 🔴。解除 / 延长暂停是用户的动作(系统设置不由程序改)。
- **Claude 桌面版新版本发布**(`#624`):2026-09-14 起关自动更新(MSIX 静默更新在失焦时退出 App 且不自动拉起),
  此后只手动更新。🔴 **本机 MSIX 身份版本(如 1.52386.6.0)与官方下载路径里的版本(如 2.110.1)是两套编号,
  不能直接比大小**(2026-09-18 现查)⇒ 改为**记录官方「最新版」跳转地址里的版本,变了就印**;
  装不装由用户定。

- **磁盘余量**(2026-10-16 加 · 实证):D 盘(PG 数据目录 · 仓库 · 日志 · worktree 同盘)16:5x 写满到 212 KB ——
  一致看多历史回填写入时 PG 报 `DiskFull`(`base/16399/…` 与 `pgsql_tmp` 并行排序临时文件),调度器飞书重试报
  `disk I/O error`。此前全仓**没有任何磁盘监控**,满了只能从写库报错里倒推。⇒ 每 10 分钟 `disk_space_guard`
  读一次,低于危险线即时推(当日同 key 第二次起进日报),日报本段印余量。

只读:注册表只读、HTTP 不跟随跳转只取 Location、PowerShell 只查包版本、磁盘只读容量。任何一项读失败如实印「读不到」。
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]

DISK_WATCH_PATHS: tuple[Path, ...] = (ROOT,)
#: 低于此 ⇒ 即时推 🔴(一次两张表的历史回填 + 排序临时文件实测吃掉约 2 GB · 留两三次这种余量才来得及处置)
DISK_FREE_CRIT_BYTES = 5 << 30
#: 低于此 ⇒ 日报 ⚠️(生产库 20 GB · 新表日增约 10 MB · 一次大回填 1~2 GB)
DISK_FREE_WARN_BYTES = 15 << 30
STATE_PATH = ROOT / "var" / "state" / "claude_desktop_latest.json"
LATEST_URL = "https://claude.ai/api/desktop/win32/x64/msix/latest/redirect"
PAUSE_WARN_DAYS = 7
_VERSION_IN_PATH = re.compile(r"/x64/(\d+\.\d+\.\d+)/")


def read_windows_update_pause(now: _dt.datetime | None = None) -> dict[str, Any]:
    """注册表 `PauseUpdatesExpiryTime`(UTC ISO)→ {expiry, days_left} · 没有暂停 ⇒ expiry None."""
    now = now or _dt.datetime.now(_dt.UTC)
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\WindowsUpdate\UX\Settings"
        ) as k:
            raw, _ = winreg.QueryValueEx(k, "PauseUpdatesExpiryTime")
    except FileNotFoundError:
        return {"expiry": None, "days_left": None}
    except Exception as e:  # noqa: BLE001 · 非 Windows / 权限 ⇒ 如实说读不到
        return {"error": f"{type(e).__name__}: {e}"}
    try:
        expiry = _dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return {"error": f"PauseUpdatesExpiryTime 解析不了: {raw!r}"}
    return {"expiry": expiry, "days_left": (expiry - now).total_seconds() / 86400}


def _installed_claude_version() -> str | None:
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", "(Get-AppxPackage -Name Claude).Version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"host_ops_watch · 已装版本读取失败 · {type(e).__name__}: {e}")
        return None
    v = (out.stdout or "").strip()
    return v or None


def _latest_claude_release() -> tuple[str | None, str | None]:
    """官方最新版跳转 → (版本, 地址) · 不跟随跳转、不下载."""
    import httpx

    with httpx.stream("GET", LATEST_URL, follow_redirects=False, timeout=20) as r:
        loc = r.headers.get("location")
    m = _VERSION_IN_PATH.search(loc or "")
    return (m.group(1) if m else None, loc)


def read_claude_desktop_release(state_path: Path = STATE_PATH) -> dict[str, Any]:
    """{installed, latest, prev_latest, changed} · 基线首日 changed=False(没有对照不许说「有新版」)."""
    installed = _installed_claude_version()
    try:
        latest, url = _latest_claude_release()
    except Exception as e:  # noqa: BLE001
        return {"installed": installed, "error": f"{type(e).__name__}: {e}"}
    if latest is None:
        return {"installed": installed, "error": f"跳转地址里认不出版本: {url!r}"}
    prev: dict[str, Any] = {}
    try:
        prev = json.loads(state_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        prev = {}
    prev_latest = prev.get("latest")
    changed = bool(prev_latest) and prev_latest != latest
    since = prev.get("since") if not changed and prev_latest else _dt.date.today().isoformat()
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps({"latest": latest, "url": url, "since": since}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError as e:
        logger.warning(f"host_ops_watch · 状态文件写失败 · {e}")
    return {
        "installed": installed,
        "latest": latest,
        "prev_latest": prev_latest,
        "changed": changed,
        "since": since,
    }


def read_disk_free(paths: tuple[Path, ...] = DISK_WATCH_PATHS) -> list[dict[str, Any]]:
    """各盘容量(只读)· 一个盘读失败只记该盘 error,不挡其他盘."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in paths:
        drive = (p.drive or str(p.anchor) or str(p)).rstrip("\\/") or str(p)
        if drive in seen:
            continue
        seen.add(drive)
        try:
            u = shutil.disk_usage(p)
            out.append({"drive": drive, "total": u.total, "free": u.free})
        except OSError as e:
            out.append({"drive": drive, "error": f"{type(e).__name__}: {e!s:.80}"})
    return out


#: 数据库数据目录(与仓库同盘 · 服务命令行的 `-D` 参数现查)
PG_DATA_DIR = ROOT / "data" / "postgres"
#: 数据库服务的登录账户 NetworkService 的固定标识(按标识认 · 不靠显示名)
PG_SERVICE_SID = "S-1-5-20"
_ACL_PS = (
    "$ErrorActionPreference = 'Stop'; $a = Get-Acl -LiteralPath '{path}'; "
    "$s = @($a.Access | ForEach-Object {{ try {{ $_.IdentityReference.Translate("
    "[System.Security.Principal.SecurityIdentifier]).Value }} catch {{ '' }} }}); "
    "@{{ protected = $a.AreAccessRulesProtected; sids = $s }} | ConvertTo-Json -Compress"
)


def read_pg_datadir_acl(path: Path = PG_DATA_DIR) -> dict[str, Any]:
    """数据目录的权限条目(只读)→ {protected, has_service} · 读失败 ⇒ {error}.

    台账 #1356 ③:11-26 14:40 给工作文件夹建共享时权限被整体替换,数据目录上服务账户的权限被抹掉 ⇒ 数据库两秒后 PANIC、
    调度器停了 12 分钟。事后数据目录改成独立权限(不继承上级)。本读数守两件:服务账户的权限还在不在 · 目录还是不是独立权限
    (又变回继承 = 下一次改上级文件夹权限就会重演)。
    """
    if not path.is_dir():
        # 目录不在(工作树里没有数据目录 · 或数据目录搬了家)⇒ 读不到,不当成「权限缺」
        return {"error": f"数据目录不在 {path}"}
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", _ACL_PS.format(path=str(path))],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        data = json.loads((out.stdout or "").strip())
        if not isinstance(data, dict) or not isinstance(data.get("protected"), bool):
            return {"error": f"权限读数形状不对:{(out.stdout or out.stderr or '')[:60]!r}"}
        sids = [str(x) for x in (data.get("sids") or []) if x]
        return {"protected": bool(data.get("protected")), "has_service": PG_SERVICE_SID in sids}
    except Exception as e:  # noqa: BLE001 · 读不到如实印
        return {"error": f"{type(e).__name__}: {e!s:.80}"}


def pg_acl_seg(acl: dict[str, Any] | None) -> tuple[str, bool]:
    """数据目录权限句 · 返 (句子, 是否 urgent)· 服务账户权限不在 🔴 urgent · 继承上级权限 ⚠️."""
    if acl is None or acl.get("error"):
        return (f"数据库数据目录权限:读不到({(acl or {}).get('error', '未取')})", False)
    if not acl.get("has_service"):
        return (
            "🔴数据库数据目录上没有服务账户(NetworkService)的权限 ⇒ 库下一次写文件就会崩(11-26 14:40 实证)· "
            "立刻给数据目录补上该账户的完全控制,别勾「替换所有子对象的权限」",
            True,
        )
    if not acl.get("protected"):
        return (
            "⚠️数据库数据目录在继承上级文件夹的权限 ⇒ 改工作文件夹的权限或建共享会波及它 · 改成独立权限(不继承)",
            False,
        )
    return ("数据库数据目录权限:独立 · 服务账户在", False)


def low_disks(
    disks: list[dict[str, Any]], limit: int = DISK_FREE_CRIT_BYTES
) -> list[dict[str, Any]]:
    """余量低于 `limit` 的盘(读失败的盘不算低 —— 由日报段如实印「读不到」)."""
    return [d for d in disks if "free" in d and int(d["free"]) < limit]


def disk_segs(disks: list[dict[str, Any]] | None) -> tuple[list[str], bool]:
    """磁盘余量句 · 返 (句子, 是否 urgent)· 危险线下 🔴 urgent · 观察线下 ⚠️."""
    if disks is None:
        return (["磁盘余量:读不到"], False)
    segs: list[str] = []
    urgent = False
    for d in disks:
        if "free" not in d:
            segs.append(f"磁盘 {d.get('drive')}:读不到({d.get('error')})")
            continue
        free, total = int(d["free"]), int(d["total"]) or 1
        mark = "🔴" if free < DISK_FREE_CRIT_BYTES else ("⚠️" if free < DISK_FREE_WARN_BYTES else "")
        seg = f"{mark}磁盘 {d['drive']} 剩 {free / (1 << 30):.1f} GB / {total / (1 << 30):.0f} GB({free / total:.0%})"
        if mark:
            seg += f" · 低于 {DISK_FREE_WARN_BYTES >> 30} GB 观察线 ⇒ 先清完成 worktree 的 .venv / 旧日志,再议扩容"
        urgent = urgent or free < DISK_FREE_CRIT_BYTES
        segs.append(seg)
    return (segs, urgent)


def host_ops_lines(
    win: dict[str, Any] | None,
    claude: dict[str, Any] | None,
    disks: list[dict[str, Any]] | None | bool = False,
    pg_acl: dict[str, Any] | None | bool = False,
) -> tuple[list[str], bool]:
    """日报段 · 返 (行, 是否 urgent)· 暂停已过期 🔴 urgent;7 天内 ⚠️ 带清单;官方新版 ⚠️;磁盘危险线下 🔴;数据目录权限缺 🔴.

    `disks=False` / `pg_acl=False` = 调用方没接这一句(旧调用点);None = 接了但没读成。
    """
    segs: list[str] = []
    urgent = False
    if disks is not False:
        d_segs, d_urgent = disk_segs(disks)  # type: ignore[arg-type]
        segs.extend(d_segs)
        urgent = urgent or d_urgent
    if pg_acl is not False:
        a_seg, a_urgent = pg_acl_seg(pg_acl)  # type: ignore[arg-type]
        segs.append(a_seg)
        urgent = urgent or a_urgent
    if win is None or win.get("error"):
        segs.append(f"Windows 更新暂停:读不到({(win or {}).get('error', '未取')})")
    elif win.get("expiry") is None:
        segs.append("Windows 更新:未暂停")
    else:
        left = float(win["days_left"])
        day = win["expiry"].astimezone(_dt.timezone(_dt.timedelta(hours=8))).strftime("%m-%d")
        if left <= 0:
            urgent = True
            segs.append(
                f"🔴Windows 更新暂停已于 {day} 到期 · 累积更新可能已自动重装 ⇒ 核 cowork_vm_node.log "
                "最近一次 VM 启动是否「Startup complete」且 0 条「not mounted」(#594 症状)"
            )
        elif left <= PAUSE_WARN_DAYS:
            segs.append(
                f"⚠️Windows 更新暂停 {day} 到期(剩 {left:.0f} 天)· 到期前办:核 KB5124008 已知问题是否 Resolved"
                "(anthropics/claude-code#92958 / #92984)· 已修 ⇒ 解除暂停装更新并核 VM 日志;未修 ⇒ 再延一档暂停"
            )
        else:
            segs.append(f"Windows 更新暂停至 {day}(剩 {left:.0f} 天)")
    if claude is None or claude.get("error"):
        segs.append(f"Claude 桌面版:读不到({(claude or {}).get('error', '未取')})")
    elif claude.get("changed"):
        segs.append(
            f"⚠️Claude 桌面版官方发布新版 {claude['prev_latest']} → {claude['latest']} · "
            f"本机 MSIX {claude.get('installed') or '?'}(两套编号不可直接比)· 自动更新已关,周末手动装"
        )
    else:
        segs.append(
            f"Claude 桌面版官方最新 {claude['latest']}(自 {claude.get('since')})· 本机 MSIX {claude.get('installed') or '?'}"
        )
    return (["──────────\n【本机运维观察】" + "　".join(segs)], urgent)


__all__ = [
    "DISK_FREE_CRIT_BYTES",
    "DISK_FREE_WARN_BYTES",
    "disk_segs",
    "host_ops_lines",
    "low_disks",
    "read_disk_free",
    "read_claude_desktop_release",
    "read_windows_update_pause",
]
