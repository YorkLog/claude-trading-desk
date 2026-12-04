"""system_map_nightly —— 生成物 nightly 化 + DEC 三格夜核(v6 组E · 2026-08-27)

⚠️ v6 切换 DEC · AUDIT-2026-08-27 §5:gen_system_map 此前靠人记得跑,已 stale 6 天;
切换周对账以生成物为输入,**生成物过期 = 对一张旧地图**。⇒ 转 nightly(18:05)。

三步(全 0-LLM 纯机械,红线 8 合规;跑在 pm2 真 git 工作区,先例 = chain_archive_job):
  1. subprocess 跑 `scripts/gen_system_map.py` → docs/generated/ 8 份(JOBS/TABLES/
     MCP_TOOLS[含 description 哈希,漂移进 git diff]/DEC_XREF/ALERTS/TASKS/CHECKERS/CARDS)
  1b. subprocess 跑 `scripts/gen_mcp_returns.py` → `docs/generated/MCP_RETURNS.md`(PG 读口真实返回字段 + 默认调用体量
     · 只读护栏下采样 · 遥测静音 · `#811` 2026-10-04)—— exit 1 = 有读口在只读护栏下写库 ⇒ 进 `error`
  1c. subprocess 跑 `scripts/gen_data_sources.py` → `docs/generated/DATA_SOURCES.md`(写方 × 源 × 付费 · B2-3)——
     2026-11-06 取数盘点查出它停在 10-14 三周没刷新:生成器从没接进这一批,只在有人手跑时更新;失败进 `error`
  2. subprocess 跑 `scripts/dec_index_check.py`(DEC 三格一致性)——exit 1 = 有红 ⇒
     返回 dict 带 `error` 键 → registry._detect_soft_fail → 飞书 `job_soft_fail` 卡
     同一段还夜核:spec↔MCP 工具签名(09-17)· 常量级对象集(`#261`)·
     **iFinD 字段映射错位**(`audit_ifind_field_mapping` · 2026-09-19 接:此前只有人跑才看得见,
     `#692` 回执点名的「没有日跑出口」)—— 三者 exit 1 都拼进同一个 `error` 键,不互相覆盖
  3. git add docs/generated/ + commit —— **与生成刻意解耦**(生成成功即达标,
     commit 只是工作区卫生;失败记日志不阻塞,先例 = chain_archive_job)
  4. 周会 / 周锚产物机械入库(2026-10-23 · `WEEKLY_OUTPUT_PATHSPECS` · 只收写完 ≥12 小时的 · 收了知识库件就重生成消费矩阵)——
     定时会话自己不提交 git,以往每周靠某个 Code 会话顺手提交,10-18 一批躺了 5 天;失败进 `error`(软失败卡)

时点 18:05:排在 issue_verify 18:10 / handoff_check 18:12 / 运维日报 18:20 之前,
当天生成物新鲜可被后续检查器与日报读到。
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = pathlib.Path(__file__).resolve().parents[2]
GEN_SCRIPT = ROOT / "scripts" / "gen_system_map.py"
DEC_CHECK = ROOT / "scripts" / "dec_index_check.py"
#: `#811`(2026-10-04)· 读口返回字段 / 默认调用体量的采样生成件(手写在 description 里的字段表改代码就漂)
RETURNS_SCRIPT = ROOT / "scripts" / "gen_mcp_returns.py"
#: 2026-11-06(取数盘点 B10)· 「谁写哪张表 / 谁算主源」生成件 · 此前只靠手跑,停在 10-14 三周
DATA_SOURCES_SCRIPT = ROOT / "scripts" / "gen_data_sources.py"
SPEC_SIG_CHECK = (
    ROOT / "scripts" / "audit_spec_tool_signatures.py"
)  # 2026-09-17 · spec↔MCP 签名夜核
#: `pending_work#261` 第二段(2026-08-30)· 常量级对象集死对象巡检 ——
#: 第一段(gen_system_map.collect_checkers)只能报**文件级**死对象;
#: 一个 dict 的**键**就是它要盯的对象名,对象死了键不会报错、不会红、
#: 只是**永远不再为它响**,而台账上看着它在被盯着。
CONST_CHECK = ROOT / "scripts" / "audit_constant_object_sets.py"
#: 2026-09-19 · `#286` 一族(`indicator_map` 的键就是 PG 列名,写错就静默丢列 · 任务照样 ok)——
#: 检查器 08-30 建成后**没有日跑出口**,09-18 抓到的那条红只有人跑才看得见 ⇒ 接进夜核。
#: exit 1 = 有 fail 档(键错位 ∧ 表真挂在 slot 上)· 2 = 配置 / PG 读不到(自身故障)· 0 = 零 fail(parked 不算)
IFIND_MAP_CHECK = ROOT / "scripts" / "audit_ifind_field_mapping.py"
#: 同时段 cron 隐含依赖扫描(2026-10-16 · 未审候选 ⇒ exit 1 · 已声明依赖由 tests/unit/test_job_dependencies.py 守时刻)
CRON_DEPS_CHECK = ROOT / "scripts" / "audit_cron_deps.py"
COMMIT_PATH = "docs/generated"
#: 周会 / 周锚轻会写进仓库、但定时会话自己不提交 git 的产物目录(2026-10-23 收尾复核:10-18 周会一批在工作区躺 5 天无人入库 ·
#: 以往每周靠某个 Code 会话顺手提交 = 高频 + 靠记性 + 零机器面 · 铁律 43.2 换载体)
#: 🔴 `knowledge-base/industry-supply-chain` 不在这里 —— 它归 `chain_archive_job` 自己提交
WEEKLY_OUTPUT_PATHSPECS: tuple[str, ...] = (
    "knowledge-base/system-decision-lessons",
    "knowledge-base/user_personal_decisions",
    "knowledge-base/monthly-attribution",
    "knowledge-base/companies",
    "knowledge-base/cross-mapping",
)
#: 写完超过这么多小时才入库(周会 19:30 起跑 · 次日 18:05 才收 ⇒ 不把还在写的半成品提交进去)
WEEKLY_OUTPUT_SETTLE_HOURS = 12
KB_MATRIX_SCRIPT = ROOT / "scripts" / "kb_audit" / "build_kb_matrix.py"
KB_MATRIX_PATH = "knowledge-base/audit-history/kb-consumer-matrix.md"


def _run(script: pathlib.Path, timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
        encoding="utf-8",
        errors="replace",
    )


#: 子进程的 loguru 行(可带 ANSI 色码):`2026-10-27 21:07:36 +1100 | INFO | fetch | calendar loaded …`
_LOG_LINE = re.compile(
    r"^(?:\x1b\[[0-9;]*m)*\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?\S* [+-]\d{4}\b.*?\| "
)


def _report_tail(stdout: str, n: int) -> str:
    """检查脚本 stdout 的报告尾(最后 n 行 · 先剔日志行).

    2026-10-27 18:05 实证:`audit_cron_deps` 在调度器子进程里把 loguru 行(「calendar loaded」×N)也写进 stdout,
    原样取尾 12 行再截 400 字 ⇒ 软失败卡上只剩日志行,唯一一行「unreviewed 20:02:00 market_mainline_daily_final
    → sector_state_job」被截掉 —— 卡告诉用户出事了,没说出了什么事。
    """
    lines = [ln for ln in stdout.strip().splitlines() if not _LOG_LINE.match(ln)]
    return "\n".join(lines[-n:])


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


def _commit_generated() -> dict[str, Any]:
    """只提交 docs/generated/ · 失败不抛(生成已成功,commit 只是卫生)。"""
    try:
        add = _git("add", "--", COMMIT_PATH)
        if add.returncode != 0:
            return {"committed": False, "git_note": f"add: {add.stderr.strip()[:150]}"}
        diff = _git("diff", "--cached", "--quiet", "--", COMMIT_PATH)
        if diff.returncode == 0:
            return {"committed": False, "git_note": "no_change"}
        msg = "chore: nightly 生成物刷新(system_map_nightly 18:05 机械提交)"
        cm = _git("commit", "-m", msg, "--", COMMIT_PATH)
        if cm.returncode != 0:
            return {"committed": False, "git_note": f"commit: {cm.stderr.strip()[:150]}"}
        return {"committed": True, "git_note": ""}
    except Exception as exc:  # noqa: BLE001 - commit 失败不阻塞 nightly 本务
        return {"committed": False, "git_note": f"{type(exc).__name__}: {exc}"[:150]}


def pending_weekly_outputs(
    porcelain: str,
    mtime_of: Callable[[str], float | None],
    now_ts: float,
    settle_hours: float = WEEKLY_OUTPUT_SETTLE_HOURS,
) -> list[str]:
    """纯函数:`git status --porcelain -uall` 的输出 ⇒ 该入库的路径(删除不收 · 写完不足 settle 小时不收 · 读不到 mtime 不收)."""
    out: list[str] = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        code, path = line[:2], line[3:].strip().strip('"')
        if "D" in code:
            continue
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        mt = mtime_of(path)
        if mt is None or now_ts - mt < settle_hours * 3600:
            continue
        out.append(path)
    return sorted(set(out))


def _commit_weekly_outputs() -> dict[str, Any]:
    """周会 / 周锚产物机械入库 · 只提交 `WEEKLY_OUTPUT_PATHSPECS` 下写完 ≥12 小时的文件 · 失败不抛(进返回值)."""
    try:
        st = _git(
            "-c",
            "core.quotepath=false",
            "status",
            "--porcelain",
            "-uall",
            "--",
            *WEEKLY_OUTPUT_PATHSPECS,
        )
        if st.returncode != 0:
            return {"weekly_committed": 0, "weekly_note": f"status: {st.stderr.strip()[:150]}"}

        def _mt(rel: str) -> float | None:
            f = ROOT / rel
            return f.stat().st_mtime if f.is_file() else None

        files = pending_weekly_outputs(st.stdout, _mt, time.time())
        if not files:
            return {"weekly_committed": 0, "weekly_note": "no_change"}
        paths = list(files)
        if any(f.startswith("knowledge-base/") for f in files):
            mx = _run(KB_MATRIX_SCRIPT, timeout=300)
            if mx.returncode == 0:
                paths.append(KB_MATRIX_PATH)
        add = _git("add", "--", *paths)
        if add.returncode != 0:
            return {"weekly_committed": 0, "weekly_note": f"add: {add.stderr.strip()[:150]}"}
        msg = (
            f"chore: 周会 / 周锚产物机械入库 {len(files)} 份"
            f"(system_map_nightly 18:05 · 写完 ≥{WEEKLY_OUTPUT_SETTLE_HOURS} 小时)"
        )
        cm = _git("commit", "-m", msg, "--", *paths)
        if cm.returncode != 0:
            return {"weekly_committed": 0, "weekly_note": f"commit: {cm.stderr.strip()[:150]}"}
        logger.info(f"system_map_nightly · 周会 / 周锚产物入库 {len(files)} 份")
        return {"weekly_committed": len(files), "weekly_note": ""}
    except Exception as exc:  # noqa: BLE001 - 入库失败不阻塞 nightly 本务
        return {"weekly_committed": 0, "weekly_note": f"{type(exc).__name__}: {exc}"[:150]}


@scheduled_job(trigger="cron", operation="system_map_nightly", hour=18, minute=5)
def job_system_map_nightly() -> dict[str, Any]:
    """18:05 生成物刷新 + dec_index_check 夜核 + git 卫生提交。"""
    out: dict[str, Any] = {"generated": False, "dec_index_reds": 0}

    gen = _run(GEN_SCRIPT, timeout=600)
    # exit 2 = 生成物已写全但 Layer2 scheduled-tasks.json 没找到 ⇒ TASKS.md 空表(PLAN-2026-09-02 1.10)。
    # 08-28~09-01 这一路 5/5 晚静默:文件照写、job 照 OK、卡零张。现在它进 error ⇒ job_soft_fail 卡。
    out["generated"] = gen.returncode in (0, 2)
    if gen.returncode == 2:
        out["error"] = f"gen_system_map: Layer2 未找到 ⇒ TASKS.md 空表: {gen.stderr.strip()[-300:]}"
        logger.warning(f"system_map_nightly · {out['error']}")
    elif gen.returncode != 0:
        out["error"] = f"gen_system_map exit={gen.returncode}: {gen.stderr.strip()[-300:]}"
        logger.error(f"system_map_nightly 生成失败: {out['error']}")
        return out
    else:
        logger.info("system_map_nightly 生成物已刷新(8 份 docs/generated/*)")

    ret = _run(RETURNS_SCRIPT, timeout=600)
    if ret.returncode != 0:
        _ret_msg = (
            f"gen_mcp_returns exit={ret.returncode}(1 = 读口在只读护栏下写库 · 2 = 自身故障):"
            f"{(ret.stdout.strip()[-200:] + ' ' + ret.stderr.strip()[-200:]).strip()}"
        )
        out["error"] = f"{out['error']} ‖ {_ret_msg}" if out.get("error") else _ret_msg
        logger.warning(f"system_map_nightly · {_ret_msg}")
    else:
        logger.info("system_map_nightly · MCP_RETURNS.md 已刷新")

    ds = _run(DATA_SOURCES_SCRIPT, timeout=300)
    if ds.returncode != 0:
        _ds_msg = f"gen_data_sources exit={ds.returncode}(DATA_SOURCES.md 没刷新):{ds.stderr.strip()[-200:]}"
        out["error"] = f"{out['error']} ‖ {_ds_msg}" if out.get("error") else _ds_msg
        logger.warning(f"system_map_nightly · {_ds_msg}")
    else:
        logger.info("system_map_nightly · DATA_SOURCES.md 已刷新")

    dec = _run(DEC_CHECK, timeout=120)
    if dec.returncode == 1:
        tail = _report_tail(dec.stdout, 12)
        out["dec_index_reds"] = tail.count("[RED]")
        _dec_msg = f"dec_index_check 有红(DEC 登记欠账 · 格数与判据以脚本 docstring 为准,详见 stdout 尾):{tail[:400]}"
        # 与前一步的 Layer2 error 并存时拼接不覆盖(两条都要看得见 · 同下方 const 分支)
        out["error"] = f"{out['error']} ‖ {_dec_msg}" if out.get("error") else _dec_msg
        logger.warning(f"system_map_nightly · dec_index_check 红: {tail[:400]}")
    elif dec.returncode != 0:
        _dec_msg = f"dec_index_check 自身故障 exit={dec.returncode}: {dec.stderr.strip()[-200:]}"
        out["error"] = f"{out['error']} ‖ {_dec_msg}" if out.get("error") else _dec_msg
        logger.error(_dec_msg)
    else:
        logger.info(
            "system_map_nightly · dec_index_check 全绿(全部格 · 格数以 scripts/dec_index_check.py docstring 为准)"
        )

    # `#570` / `#621` / `#631` / `#634` 共同根因(2026-09-17)· spec 写的 tool(param=…) 与 MCP 真实签名对不上,
    # 此前零机器面,每处漂移都等一个沙箱席位撞上才登记 ⇒ 夜核一遍(exit 1 = 有漂移 · 3 = 自检坏)
    sig = _run(SPEC_SIG_CHECK, timeout=300)
    if sig.returncode == 1:
        tail = _report_tail(sig.stdout, 12)
        _sig_msg = f"spec↔工具签名漂移(audit_spec_tool_signatures · 详见 stdout 尾):{tail[:400]}"
        out["error"] = f"{out['error']} ‖ {_sig_msg}" if out.get("error") else _sig_msg
        logger.warning(f"system_map_nightly · spec 签名漂移: {tail[:400]}")
    elif sig.returncode != 0:
        _sig_msg = f"audit_spec_tool_signatures 自身故障 exit={sig.returncode}: {sig.stderr.strip()[-200:]}"
        out["error"] = f"{out['error']} ‖ {_sig_msg}" if out.get("error") else _sig_msg
        logger.error(_sig_msg)
    else:
        logger.info("system_map_nightly · spec↔工具签名零漂移")

    fm = _run(IFIND_MAP_CHECK, timeout=120)
    if fm.returncode == 1:
        tail = _report_tail(fm.stdout, 12)
        _fm_msg = (
            f"iFinD 字段映射错位(audit_ifind_field_mapping fail 档 · 详见 stdout 尾):{tail[:400]}"
        )
        out["error"] = f"{out['error']} ‖ {_fm_msg}" if out.get("error") else _fm_msg
        logger.warning(f"system_map_nightly · iFinD 字段映射错位: {tail[:400]}")
    elif fm.returncode != 0:
        _fm_msg = (
            f"audit_ifind_field_mapping 自身故障 exit={fm.returncode}: {fm.stderr.strip()[-200:]}"
        )
        out["error"] = f"{out['error']} ‖ {_fm_msg}" if out.get("error") else _fm_msg
        logger.error(_fm_msg)
    else:
        logger.info("system_map_nightly · iFinD 字段映射零 fail")

    # 2026-10-16 · 同时段 cron 隐含依赖(一天撞两次:rt1000 快照 / 17:20 基础池兜底)· 新增 job 吃另一个 job 当天产出
    # 却没登记 ⇒ 这里出「未审候选」(exit 1)· 处置 = 读代码后登记 `src/scheduler/job_dependencies.py` 或写进脚本 REVIEWED
    cd = _run(CRON_DEPS_CHECK, timeout=300)
    if cd.returncode == 1:
        tail = _report_tail(cd.stdout, 12)
        _cd_msg = f"同时段 cron 有未审的读写候选(audit_cron_deps · 详见 stdout 尾):{tail[:400]}"
        out["error"] = f"{out['error']} ‖ {_cd_msg}" if out.get("error") else _cd_msg
        logger.warning(f"system_map_nightly · 同时段 cron 未审候选: {tail[:400]}")
    elif cd.returncode != 0:
        _cd_msg = f"audit_cron_deps 自身故障 exit={cd.returncode}: {cd.stderr.strip()[-200:]}"
        out["error"] = f"{out['error']} ‖ {_cd_msg}" if out.get("error") else _cd_msg
        logger.error(_cd_msg)
    else:
        logger.info("system_map_nightly · 同时段 cron 依赖全部已声明 / 已审")

    # `#261` 第二段 · 常量级对象集(死对象 ⇒ 检查器盯着不存在的东西 = 恒绿)
    const = _run(CONST_CHECK, timeout=180)
    if const.returncode == 1:
        tail = _report_tail(const.stdout, 10)
        out["const_dead_objects"] = tail.count("[DEAD]")
        # 与 dec_index 的红并存时不覆盖前一条,拼接(两条都要看得见)
        _msg = f"常量对象集有死对象:{tail[:300]}"
        out["error"] = f"{out['error']} ‖ {_msg}" if out.get("error") else _msg
        logger.warning(f"system_map_nightly · {_msg}")
    elif const.returncode != 0:
        logger.error(
            f"audit_constant_object_sets 自身故障 exit={const.returncode}: "
            f"{const.stderr.strip()[-200:]}"
        )
    else:
        out["const_dead_objects"] = 0

    out.update(_commit_generated())
    wk = _commit_weekly_outputs()
    out.update(wk)
    if wk.get("weekly_note") not in ("", "no_change"):
        _wk_msg = f"周会 / 周锚产物入库失败:{wk['weekly_note']}"
        out["error"] = f"{out['error']} ‖ {_wk_msg}" if out.get("error") else _wk_msg
        logger.warning(f"system_map_nightly · {_wk_msg}")
    return out
