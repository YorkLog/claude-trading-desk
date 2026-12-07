"""规则时效 · 18:20 运维日报一段(DEC-314 B-6 · 设计稿 `docs/audits/DESIGN-2026-10-29-rule-single-home-root-fix.md` §5 G6 · 0-LLM · 只读)

## 它治什么

钩子(写入门 / 落盘门 / 收尾门)只管 Claude 会话;人在编辑器里改的、别的工具改的、合并进来的,只有提交门与部署门兜 ——
而本仓的定时任务与调度器直接读主检出,「没提交的改动」也在生效。⇒ 每天对**线上工作区**全量跑一遍规则检查,
连同豁免台账与钩子自身异常一起念给用户(不新增调度任务 · 用户 10-29(略))。

## 读数(每格读不到如实印「读不到」,不印成 0)

- 退役说法 / 句式命中 · 方法库生成块外判定句 · 原语未登记执行点 · DEC §1.6 红 · 待复审规则 —— 检查器单一真相
  `scripts/audit_rule_registry.py` / `scripts/audit_rule_restatement.py`(本段只调它们的函数,不另写判据)
- 豁免台账(当日)与钩子自身异常 —— 读口 `scripts/hook_waivers.py::digest`(收尾门唯一出口 · 钩子出错一律放行,放行了几次要看得见)
- 主检出生产面未合入改动(`git status`)—— 生产面只许经 `scripts/land_worktree.py` 合入(用户 10-29(略))

⚠️ 只读 · 不推卡 · 不改任何东西;全量扫描约 25 秒(实测 @2026-10-29)。
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]


def _load_script(name: str) -> ModuleType:
    """按文件路径载入 `scripts/<name>.py`(scripts 不是包 · 与单测同一载法)."""
    path = ROOT / "scripts" / f"{name}.py"
    mod_name = f"_rcd_{name}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"载不了 {path}")
    mod = importlib.util.module_from_spec(spec)
    # 先登进 sys.modules 再执行:脚本里的 dataclass 解析注解要按模块名回查(不登 ⇒ AttributeError · 实测 2026-10-29)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _cell(fn: Any) -> int | None:
    """跑一格;异常 ⇒ None(读不到 ≠ 0)."""
    try:
        return int(fn())
    except Exception as e:  # noqa: BLE001 · 一格读不到不毁整段
        logger.warning(f"rule_currency_digest · 一格读不到 · {type(e).__name__}: {e!s:.120}")
        return None


def _hooks_digest(now: datetime) -> dict[str, Any] | None:
    """豁免台账 + 钩子异常 · 单一读口 `scripts/hook_waivers.py::digest`(收尾门 / 写入门同一份台账)· 读不到 ⇒ None."""
    try:
        return dict(_load_script("hook_waivers").digest(now.date().isoformat()))
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"rule_currency_digest · 豁免台账读口读不了 · {type(e).__name__}: {e!s:.120}"
        )
        return None


def _main_checkout_prod_changes() -> int | None:
    """主检出生产面的未合入改动份数 · 生产面口径取守门钩子的单一定义(`rule_write_guard.is_prod`);取不到 ⇒ None."""
    try:
        spec = importlib.util.spec_from_file_location(
            "_rcd_guard", ROOT / ".claude" / "hooks" / "rule_write_guard.py"
        )
        if spec is None or spec.loader is None:
            return None
        guard = importlib.util.module_from_spec(spec)
        sys.modules["_rcd_guard"] = guard  # 同 `_load_script`:先登再执行
        spec.loader.exec_module(guard)
        is_prod = guard.is_prod
        out = subprocess.run(  # noqa: S603 · 固定命令 · 无外部输入
            ["git", "-C", str(ROOT), "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=True,
        ).stdout
    except Exception as e:  # noqa: BLE001
        logger.warning(f"rule_currency_digest · 主检出改动读不到 · {type(e).__name__}: {e!s:.120}")
        return None
    paths = [ln[3:].strip().strip('"') for ln in out.splitlines() if len(ln) > 3]
    return sum(1 for p in paths if is_prod(p.split(" -> ")[-1]))


def compute(now: datetime, since: datetime) -> dict[str, int | None]:
    """全部读数(每格独立 · 读不到 None)."""
    out: dict[str, int | None] = {}
    arr: Any = None
    rules: Any = None
    try:
        arr = _load_script("audit_rule_registry")
        rules = arr.load_registry()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"rule_currency_digest · 规则审计载不了 · {type(e).__name__}: {e!s:.120}")
        arr = None
    if arr is not None:
        out["retired_hits"] = _cell(lambda: len(arr.scan(arr.ROOT, rules)))
        out["mechanism_hits"] = _cell(lambda: len(arr.scan_mechanisms(arr.ROOT)))
        out["unregistered"] = _cell(lambda: len(arr.check_primitives(arr.ROOT, rules)[1]))
        out["enforced_problems"] = _cell(lambda: len(arr.check_enforced_at(arr.ROOT, rules)))
        out["review_due"] = _cell(lambda: len(arr.review_due(arr.ROOT, rules)[0]))
    else:
        for k in (
            "retired_hits",
            "mechanism_hits",
            "unregistered",
            "enforced_problems",
            "review_due",
        ):
            out[k] = None
    out["restatement"] = _cell(lambda: len(_load_script("audit_rule_restatement").scan()))
    hd = _hooks_digest(now)
    out["waivers"] = None if hd is None else len(hd.get("waivers") or [])
    out["hook_errors"] = None if hd is None else sum((hd.get("errors") or {}).values())
    out["main_prod_changes"] = _main_checkout_prod_changes()
    out["_hook_lines"] = None if hd is None else list(hd.get("lines") or [])  # type: ignore[assignment]
    return out


#: 这几格非 0 ⇒ 段头红(规则残留 / 执行点脱钩 / 主检出被直接改);其余只印
RED_KEYS = (
    "retired_hits",
    "mechanism_hits",
    "restatement",
    "unregistered",
    "enforced_problems",
    "main_prod_changes",
)


def digest_lines(r: dict[str, int | None]) -> tuple[list[str], int | None]:
    """【规则时效】一段(纯函数)· 返 (行, 红格数 · 全读不到为 None)."""

    def v(k: str) -> str:
        x = r.get(k)
        return "读不到" if x is None else str(x)

    known = [k for k in RED_KEYS if r.get(k) is not None]
    red = sum(1 for k in known if (r.get(k) or 0) > 0)
    mark = "🔴" if red else ("⚠️" if len(known) < len(RED_KEYS) else "✅")
    head = (
        f"──────────\n【规则时效】{mark} 退役说法命中 {v('retired_hits')} · 方法库复述 {v('restatement')} · "
        f"未登记执行点 {v('unregistered')} · 执行点登记问题 {v('enforced_problems')} · 挂起承诺句 {v('mechanism_hits')} · "
        f"主检出生产面未合入改动 {v('main_prod_changes')} 份"
    )
    tail = (
        f"　· 待复审规则 {v('review_due')} · 当日豁免 {v('waivers')} 条 · 钩子自身异常 {v('hook_errors')} 次(放行了 · 要看)"
        " · 明细:`uv run python scripts/audit_rule_registry.py`"
    )
    hook_lines = [f"　· {x}" for x in (r.get("_hook_lines") or [])]  # type: ignore[union-attr]
    return [head, tail, *hook_lines], (red if known else None)


#: 子进程超时(秒)· 全量扫描实测约 25 秒(@2026-10-29)
SUBPROCESS_TIMEOUT_S = 180


def compute_in_subprocess(now: datetime, since: datetime) -> dict[str, int | None]:
    """在子进程里跑 `compute`(终审 2026-10-29:调度器进程内跑实测 22.8 秒 · 工作集 39→961MB · 占 GIL)⇒ 内存随子进程退出归还.

    子进程失败 / 超时 / 输出读不出 ⇒ 全部格 None(读不到 · 不印成 0)。
    """
    try:
        proc = subprocess.run(  # noqa: S603 · 固定命令 · 参数是本函数自己格式化的时刻
            [
                sys.executable,
                "-m",
                "src.fetch.rule_currency_digest",
                now.isoformat(),
                since.isoformat(),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=SUBPROCESS_TIMEOUT_S,
            check=False,
        )
        last = [ln for ln in (proc.stdout or "").splitlines() if ln.startswith("{")][-1]
        data = json.loads(last)
        return {str(k): v for k, v in data.items()}
    except Exception as e:  # noqa: BLE001 · 读不到如实说
        logger.warning(f"rule_currency_digest · 子进程读不到 · {type(e).__name__}: {e!s:.160}")
        return dict.fromkeys((*RED_KEYS, "review_due", "waivers", "hook_errors"))


def render_digest_section(now: datetime, since: datetime) -> tuple[list[str], int | None]:
    """日报调用口(与 `errlog_new_faces.render_digest_section` 同形)· 全量扫描在子进程里跑."""
    return digest_lines(compute_in_subprocess(now, since))


if __name__ == "__main__":
    # 子进程入口:argv = <now ISO> <since ISO> ⇒ 最后一行印 JSON(日志可能先印别的行)
    _now = datetime.fromisoformat(sys.argv[1])
    _since = datetime.fromisoformat(sys.argv[2])
    print(json.dumps(compute(_now, _since), ensure_ascii=False, default=str))
