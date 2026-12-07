"""chain.md 草稿 → KB 归档器的**机器面**(R2 长效 · 2026-08-17).

## 它治什么

`industry_chain_research`(周日一档 · 北京时刻以 `docs/generated/TASKS.md` 为准)是整条研究链的总设计师。
它的三条产出线里,`chain.md` 这一条**断了 44 天** —— 而三层原因叠在一起
(逐条见 `scripts/archive_chain_drafts.py` 模块头),第一层就是:

> spec 明写「Claude 跑 `scripts/archive_chain_drafts.py` 归档 KB」= **人工环节**。

⇒ 上游一直在正常产出(17 份草稿,最新的是昨天,最大 109KB),
下游 KB 停在 **3 份 / 07-05**,而**任何自检都是绿的** —— 因为现有自检问的全是
节点问题(任务跑了吗 / 产物有吗),没有一条问「产物到下游了吗」。

## 红线 8 判定(用户 2026-08-17 拍板可做)

归档是**纯机械动作**:结构校验 + 文件拷贝 + git commit,**不产生任何新判断**。
按 CLAUDE.md「纯规则 0-LLM 本地 job 不属无头 LLM · DEC-171」不属红线 8。
真核过的三条前提(不是断言):
- 本 job 跑在 pm2 `china-invest-scheduler`,`pm_cwd = C:\\trading-desk` = **真 git 工作区**
  (Cowork 沙箱确实不能也不该 git commit —— 那正是原设计把归档留给会话的原因)
- `git.EXE` 在 PATH · `user.name` / `user.email` 已配
- pre-commit hook **按暂存文件分流**:只暂存 `.md` 时明确跳过 ruff / mypy ⇒ 不会卡住

## 🔑 归档与 commit **刻意解耦**

文件落到 KB 就算归档成功(下游 LLM 靠 Read 读,**不需要 commit**);
commit 只是工作区卫生。commit 失败 → 记日志 + 进 18:20 日报,
**绝不因为工作区脏就阻塞研究链**。

⚠️ 重大变更需用户当场拍板 · 详见
   docs/audits/DESIGN-2026-08-17-FINAL-research-chain-remediation.md R2
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
#: 只提交这个路径下的变更 —— 归档 job 无权替人提交别的东西
COMMIT_PATH = "knowledge-base/industry-supply-chain"


def _load_archiver() -> Any:
    """按路径加载 `scripts/archive_chain_drafts.py`(scripts/ 不是包 · 不能 import)."""
    spec = importlib.util.spec_from_file_location(
        "archive_chain_drafts", ROOT / "scripts" / "archive_chain_drafts.py"
    )
    if spec is None or spec.loader is None:
        raise ImportError("archive_chain_drafts.py 不可加载")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("archive_chain_drafts", mod)
    spec.loader.exec_module(mod)
    return mod


def archive_status() -> dict[str, Any]:
    """**dry-run** 当前状态(供 18:20 运维日报读)· 无副作用.

    🔑 刻意做成「现算」而不是「读 06:00 那次写的状态文件」——
    状态文件会漂,而这份 dry-run 永远是此刻的真相(且只读十几个 markdown,零成本)。
    """
    return _load_archiver().run_archive(apply=False)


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


def _commit_archived(n: int) -> dict[str, Any]:
    """只提交 KB 链图路径 · 失败不抛(归档已成功,commit 只是卫生)."""
    try:
        add = _git("add", "--", COMMIT_PATH)
        if add.returncode != 0:
            return {"ok": False, "why": f"git add rc={add.returncode} {(add.stderr or '')[:120]}"}
        staged = _git("diff", "--cached", "--name-only", "--", COMMIT_PATH)
        files = [f for f in staged.stdout.splitlines() if f.strip()]
        if not files:
            return {"ok": True, "why": "无变更可提交", "files": 0}
        msg = (
            # 🔴 #450 真因第三层(2026-09-07 查实):`commit-msg` 钩子的正则是
            #    `^(feat|fix|refactor|test|docs|chore|perf|ci|progress): .{10,}` —— **不认 `(scope)`**,
            #    而本 job 自 2026-08-17 建成起一直写 `chore(kb): ` ⇒ **21 天每次 commit 都被钩子拒**,
            #    而它每天 06:00 照跑、日志 `executed successfully`、归档文件照落盘(铁律 43「能跑 ≠ 在起作用」)。
            #    对照组 `system_map_nightly` 写 `chore: ` ⇒ 一直提交成功。
            #    守卫:`tests/unit/test_zero_llm_committers.py`(钉同一份正则 · 覆盖全部 0-LLM 提交方)
            f"chore: 归档 {n} 份 chain.md 链图(KB · chain_archive_job 自动)\n\n"
            f"0-LLM 机械归档 · 结构校验 src/kb/chain_graph.py 通过后拷贝。\n"
            f"变更文件 {len(files)} 个,全部在 {COMMIT_PATH}/ 下。"
        )
        cm = _git("commit", "-m", msg, "--", COMMIT_PATH)
        if cm.returncode != 0:
            return {
                "ok": False,
                "why": f"git commit rc={cm.returncode} {((cm.stdout or '') + (cm.stderr or ''))[:200]}",
                "files": len(files),
            }
        return {"ok": True, "files": len(files)}
    except Exception as e:  # noqa: BLE001 · commit 失败绝不阻塞研究链
        return {"ok": False, "why": f"{type(e).__name__}: {str(e)[:150]}"}


def run_chain_archive(trigger: str) -> dict[str, Any]:
    """归档一次 + 只提交 KB 链图路径(三个时点共用 · 幂等:内容一致即 skip).

    🔴 2026-10-18 改三时点(用户拍板(略)):06:00 是 08-17 按「周日正研白天产稿」定的;
    DEC-279 ⑧ / DEC-287 C′-1 起逐链深研挪进**每晚研判场重研位**(00:01~03:30 写草稿),而 KB `chain.md`
    全节点就是「方向内」成员(`direction_ignition` · 点火榜 / 庭候选面 / `in_direction` 都读它)⇒
    研判场收工后的证据包重建读的是**旧链图**,庭当晚按旧名单裁;06:00 之后白天执行官按 KB 现值算 = 新链图
    ⇒ 同一天庭与执行官两份名单(10-15 夜实证:重研位 00:2x 写 ai_compute / organosilicon 新稿,庭 01:51 收工)。
    现在:① 研判场 `MR_STATUS: DONE` 后、重建证据包前(`night_chain_jobs.run_evidence_pack_refresh`)·
    ② 19:55 赶 20:08 建包(接住白天 ICR / 手动补跑写的稿)· ③ 06:00 兜底。
    ⚠️ **不改成每几分钟扫**:草稿边研究边落盘、第一步就写齐「归档三要件」,定时扫会把写到一半的稿归进 KB;
    只在「研判场整体收工」与「晚间建包前」这两个确定没人在写的时点归档。
    """
    res = _load_archiver().run_archive(apply=True)
    if res.get("status") != "ok":
        return {"error": res.get("status"), "trigger": trigger, **res}
    n = len(res["archived"])
    commit = _commit_archived(n) if n else {"ok": True, "why": "本次无新归档", "files": 0}
    if not commit["ok"]:
        # 只记不抛:归档已经落盘,下游 Read 得到;commit 是卫生问题,进 18:20 日报
        logger.warning(f"chain_archive · commit 未成 · {commit['why']}")
    out = {
        "trigger": trigger,
        "archived": n,
        "archived_keys": [a.get("key") for a in res["archived"]],
        "skipped": len(res["skipped"]),
        "failed": len(res["failed"]),
        "stale": len(res["stale"]),
        "ignored": len(res.get("ignored") or []),
        "index_drift": res.get("index_drift") or [],
        "index_rows_added": res.get("index_rows_added") or [],
        "committed": commit["ok"],
        "commit_files": commit.get("files", 0),
    }
    logger.info(f"chain_archive · {out}")
    return out


@scheduled_job(
    trigger="cron",
    operation="chain_archive",
    trading_day_only=False,  # 归档与交易日无关
    hour=6,
    minute=0,
)
def job_chain_archive() -> dict[str, Any]:
    """北京 06:00 · 兜底一班(研判场收工那一班没跑成 / 早上 `Run now` 补跑的研判场之外的稿)· 幂等."""
    return run_chain_archive("06:00 兜底")


@scheduled_job(
    trigger="cron",
    operation="chain_archive_eve",
    trading_day_only=False,
    hour=19,
    minute=55,
)
def job_chain_archive_eve() -> dict[str, Any]:
    """北京 19:55 · 赶 20:08 建包(白天周锚轻会 / 手动补跑写的稿进 KB ⇒ 当晚方向内成员是新的)· 幂等."""
    return run_chain_archive("19:55 建包前")


__all__ = ["archive_status", "job_chain_archive", "job_chain_archive_eve", "run_chain_archive"]
