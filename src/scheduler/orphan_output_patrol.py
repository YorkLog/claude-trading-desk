"""误投产物巡检 · 治「写了但没人读」(ISSUE-0814A / ISSUE-0815AB2 治本 · 0-LLM 机械层)

## 它治的是什么

飞书推送只扫 `var/cowork_outputs/`(`cowork_outputs_pusher.WATCH_DIR`),而 Project
INSTRUCTIONS 写着「报告文件一律存 `outputs/`」—— 两处「outputs」字面相同、语义不同。
scheduled task 的 LLM 按后者落盘 ⇒ **产物存在、内容正确、零人可见**。

实证两次(同一个病,两周内复发):
- 2026-08-14 `overnight_sentinel` 卡一写进 `outputs/` ⇒ 07:15 未达 · 09:23 用户主动问才发现
  ⇒ 手工补投 09:26,**赶在竞价窗最后 4 分钟**。当日恰好只有一条无价格条件的卖出腿,
  若有竞价买入腿,2h11m 就是整个窗口错过。
- 2026-08-15 同样写进 `outputs/`(08:20 落盘)⇒ 无人补投 ⇒ `cowork_stuck` 连报 5 次
  「791min 零产物 · 疑会话卡死」。**告警是真阳性(卡确实没送到),但死因判断是错的** ——
  会话没死,产物一直躺在隔壁目录。

## 为什么必须是机械层

前两次的修法建议都是「改规则文本让 LLM 写对目录」。那是 **让判断层去做核对层的活** ——
CLAUDE.md 哲学第 3 条:判断归 LLM,核对归机器。规则文本改对了也只是降低概率,
而本 job 让「写错目录」这件事**不再有后果**:60s 内自动归位,产物照常推送。

⚠️ 刻意**不**在这里做「LLM 写对了没有」的合规打分 —— 那会变成又一个没人看的指标。
本 job 只做两件事:**把产物救回可送达的位置** + **把这件事记进 18:20 运维日报**。

## 判据边界(铁律 42.2 · 本判据无法区分的情况)

- 无法区分「LLM 写错目录」与「人手工放了一个符合命名合约的文件到 outputs/」——
  两者都会被归位。代价是可能多推一张卡(骚扰),不会丢内容(漏)。按哲学第 7 条,
  这个方向的偏置是**刻意的**:漏掉机会比骚扰严重 100 倍。
- 无法发现「产物根本没被写出来」(真会话卡死)—— 那是 `cowork_stuck_watchdog` 的活,
  本 job 与它**互补不重叠**:它答「有没有产物」,本 job 答「产物在不在能送达的地方」。

⚠️ DEC-171 钦定 · 纯规则 0-LLM 本地 job(不产生新判断、不下单)· 不属红线 8 无头 LLM。
重大变更需用户当场拍板(铁律 11)。
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.output_naming import output_globs_for, parse_output_filename
from src.core.time_utils import today_cn

logger = get_logger("feishu")

_ROOT = Path(__file__).resolve().parents[2]

#: 送达目录 —— 与 scripts/cowork_outputs_pusher.py WATCH_DIR 同一真相(禁第二处硬编码语义)
WATCH_DIR = _ROOT / "var" / "cowork_outputs"
ARCHIVED_DIR = WATCH_DIR / "archived"
FAILED_DIR = WATCH_DIR / "failed"

ORPHAN_DIRS: tuple[Path, ...] = (_ROOT / "outputs", _ROOT)

#: 超过这个天龄的未送达产物**不自动补推** —— 一张 5 天前的卡一推到今天只会造成误读。
#: 它仍然是**真丢失**,走 18:20 运维日报摆出来由人裁(对齐 ISSUE-0815AC 的处置口径)。
_MAX_RECOVER_AGE_DAYS = 2

#: 哨兵值 —— 区分「不传 known_tasks(现场读注册表)」与「显式传 None(关闭过滤)」
_UNSET = object()

ACTION_RECOVERED = "recovered"
ACTION_DUPLICATE = "duplicate"
ACTION_STALE = "stale"
ACTION_FAILED = "failed"


def _known_task_ids() -> set[str] | None:
    """Layer2 注册表里的全部 task 名(含 disabled)· 返 None = 注册表读不到。

    🔴 用途 = **过滤掉长得像产物的 ad-hoc 文件**。首跑实测:`outputs/` 里
    `r4_hang_rootcause_fix_plan_20260724.md` 命中下划线日期变体,而它是一份人写的排查文档,
    不是任何 task 的产物 —— 不过滤的话它会**每天**在 18:20 日报里出现一次,变成永久噪声。

    🔴 fail-open 方向(铁律「观测层默认值朝多报偏」)· 读不到注册表返 None ⇒ 调用方
    **退回纯命名合约判定**(宁可多报一份 ad-hoc 文件,不可因为读不到注册表而集体失明)。
    DEC-161 A2 实证过 daemon 运行态该注册表 100% 读不到,所以这条退路不是假设性的。

    ⚠️ 复用 funnel_jobs 的两个私有 helper 而**不是复制**:那里的 4 候选路径解析带着
    DEC-161 A2 / DEC-162 P1-1 的全部历史(APPDATA/USERPROFILE/LOCALCACHE/HOME/HARDCODE),
    复制一份必然漂(铁律 40.3 #1:能引用就不要复制)。
    """
    # 🔴 DEC-258(批 0 后补 0.4 · 2026-10-03):任务名读**两套**注册表(Cowork 回滚窗 + Claude Code 现役)∪ yaml 期望表,
    #    单一读口 `task_runner_registry`(与 TASKS.md / schedule_reconcile 同源);三者全读不到才返 None(退回多报侧)。
    try:
        from src.scheduler.task_runner_registry import load_expected, read_all_task_regs

        names: set[str] = set()
        try:
            names |= set(load_expected().tasks)
        except Exception as e:  # noqa: BLE001 · 期望表缺是配置事故,但不该让巡检失明
            logger.warning(
                f"orphan_output_patrol · 期望表读不到 · {type(e).__name__}: {str(e)[:100]}"
            )
        regs, _readable = read_all_task_regs()
        names |= set(regs)
        names.discard("")
        return names or None
    except Exception as e:  # noqa: BLE001 · 过滤器失败必须退回多报,不得吃掉巡检
        logger.warning(
            f"orphan_output_patrol · Layer2 注册表不可读 · 退回纯命名合约判定(多报侧)· "
            f"{type(e).__name__}: {str(e)[:120]}"
        )
        return None


@dataclass(frozen=True)
class OrphanOutput:
    """一份误投产物的判定结果(path 为判定时的原位置)."""

    path: Path
    task_id: str
    ymd: str
    action: str
    detail: str


def _already_delivered(
    task_id: str,
    ymd: str,
    *,
    watch_dir: Path,
    archived_dir: Path,
    failed_dir: Path,
    am_session: bool | None = None,
) -> bool:
    """同 task+日期的产物是否已在送达链上(待推 / 已归档 / 推失败队列)。

    `am_session`(2026-10-11 · DEC-279 接缝):盘中上午场 / 下午场共用 `endgame_plan-<d>-` 前缀,
    上午场产物带 `-am-` 段 —— 两场是两份交付物,一场已送达不等于另一场已送达 ⇒ 传了就只认同场次的命中。

    ⛔ 走 `output_globs_for` 多形态并认(canonical 带时刻/无后缀段 + 下划线变体)· 禁 `{task}*` 前缀 glob
    (industry_chain_research 是 industry_chain_research_wed 的前缀 · P1-3 chain_risks ②)。
    archived/ 按月分子目录 ⇒ 递归;watch_dir 本层 glob 不下潜(archived 在它下面)。
    """
    globs = output_globs_for(task_id, ymd)
    for directory, recursive in ((watch_dir, False), (archived_dir, True), (failed_dir, True)):
        if not directory.exists():
            continue
        for pattern in globs:
            hits = directory.rglob(pattern) if recursive else directory.glob(pattern)
            if any(am_session is None or ("-am-" in h.name) == am_session for h in hits):
                return True
    return False


def _classify(
    path: Path,
    *,
    today: date,
    watch_dir: Path,
    archived_dir: Path,
    failed_dir: Path,
    max_age_days: int,
    known_tasks: set[str] | None,
) -> OrphanOutput | None:
    """单文件判定 · 返 None = 不是 scheduled task 产物(不碰)。

    `known_tasks=None`(注册表读不到)⇒ 只按命名合约判,不按任务名过滤(多报侧)。
    """
    parsed = parse_output_filename(path.name)
    if not parsed.ymd or not parsed.task_id:
        return None  # 命名不含日期 ⇒ ad-hoc 报告/研究件,本就该待在 outputs/
    if known_tasks is not None and parsed.task_id not in known_tasks:
        return None  # 命名像产物但不是任何 task ⇒ 人写的文档(实测 r4_hang_rootcause_fix_plan)
    try:
        file_day = date(int(parsed.ymd[:4]), int(parsed.ymd[4:6]), int(parsed.ymd[6:8]))
    except ValueError:
        return None  # 8 位数字但不是合法日期 ⇒ 不是产物命名合约
    if _already_delivered(
        parsed.task_id,
        parsed.ymd,
        watch_dir=watch_dir,
        archived_dir=archived_dir,
        failed_dir=failed_dir,
        am_session=(parsed.suffix.startswith("am")) if parsed.task_id == "endgame_plan" else None,
    ):
        return OrphanOutput(
            path, parsed.task_id, parsed.ymd, ACTION_DUPLICATE, "同 task+日期产物已在送达链上"
        )
    if file_day < today - timedelta(days=max_age_days):
        return OrphanOutput(
            path,
            parsed.task_id,
            parsed.ymd,
            ACTION_STALE,
            f"未送达且已过 {max_age_days} 天补推窗(天龄 {(today - file_day).days}d)· 待人裁",
        )
    return OrphanOutput(path, parsed.task_id, parsed.ymd, ACTION_RECOVERED, "归位待推")


def scan_orphan_outputs(
    *,
    dirs: tuple[Path, ...] | list[Path] = ORPHAN_DIRS,
    watch_dir: Path = WATCH_DIR,
    archived_dir: Path = ARCHIVED_DIR,
    failed_dir: Path = FAILED_DIR,
    today: date | None = None,
    max_age_days: int = _MAX_RECOVER_AGE_DAYS,
    dry_run: bool = False,
    known_tasks: set[str] | None | object = _UNSET,
) -> list[OrphanOutput]:
    """扫误投目录 · 把今日/昨日未送达的 task 产物移回 WATCH_DIR(下一轮 pusher 即推)。

    dry_run=True 只判定不移动(首次部署 / 排查用)。
    known_tasks 不传 = 现场读 Layer2 注册表;显式传 None = 关掉任务名过滤(测试/失明态)。
    """
    today = today or today_cn()
    resolved_tasks = _known_task_ids() if known_tasks is _UNSET else known_tasks
    findings: list[OrphanOutput] = []
    seen: set[Path] = set()
    for directory in dirs:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.md")):
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            verdict = _classify(
                path,
                today=today,
                watch_dir=watch_dir,
                archived_dir=archived_dir,
                failed_dir=failed_dir,
                max_age_days=max_age_days,
                known_tasks=resolved_tasks,  # type: ignore[arg-type]
            )
            if verdict is None:
                continue
            if verdict.action != ACTION_RECOVERED or dry_run:
                findings.append(verdict)
                continue
            try:
                watch_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(watch_dir / path.name))
                findings.append(verdict)
                logger.warning(
                    f"orphan_output_patrol · 误投产物已归位 · {path} → {watch_dir / path.name} "
                    f"(task={verdict.task_id} ymd={verdict.ymd})"
                )
            except OSError as e:
                findings.append(
                    OrphanOutput(
                        path,
                        verdict.task_id,
                        verdict.ymd,
                        ACTION_FAILED,
                        f"归位失败 {type(e).__name__}: {str(e)[:120]}",
                    )
                )
                logger.error(f"orphan_output_patrol · 归位失败 {path} · {type(e).__name__}: {e}")
    return findings


def run_orphan_patrol(*, dry_run: bool = False) -> dict[str, Any]:
    """巡检一轮 + 按结果分流告警 · 供 cowork_pusher_job 每 60s 调。

    告警分流(对齐 DEC-171 决议 7 载体收敛 · 非数量截断):
    - `recovered` → **digest_only**:产物本身 60s 内照常推达,「LLM 又写错目录」是运维事实 → 18:20 日报
    - `stale`     → **digest_only**:已过补推窗的真丢失 · 日报持续摆出来待人裁(同 ISSUE-0815AC 口径)
    - `failed`    → **即时推**:产物存在却救不回来 = 内容真的送不到,这是 P0
    - `duplicate` → 不告警(内容已送达,只是留了个副本)· 仅计数
    """
    findings = scan_orphan_outputs(dry_run=dry_run)
    by_action: dict[str, list[OrphanOutput]] = {}
    for f in findings:
        by_action.setdefault(f.action, []).append(f)
    stats = {k: len(v) for k, v in by_action.items()}
    if not findings:
        return {"status": "ok", **stats}
    if not dry_run and (
        by_action.get(ACTION_RECOVERED)
        or by_action.get(ACTION_STALE)
        or by_action.get(ACTION_FAILED)
    ):
        try:
            from src.feishu.alerts import alert_orphan_output

            alert_orphan_output(findings=findings)
        except Exception as e:  # noqa: BLE001 · 告警失败不得吃掉归位本身
            logger.error(f"orphan_output_patrol · 告警失败 · {type(e).__name__}: {str(e)[:150]}")
    logger.info(f"orphan_output_patrol · 判定 {stats}")
    return {"status": "found", **stats}


__all__ = [
    "ACTION_DUPLICATE",
    "ACTION_FAILED",
    "ACTION_RECOVERED",
    "ACTION_STALE",
    "ORPHAN_DIRS",
    "OrphanOutput",
    "run_orphan_patrol",
    "scan_orphan_outputs",
]
