"""Silent fail verify · 2026-05-12 L-2026-05-12-04 lesson 真核 codify · 跨项目永久工具.

钦定来源(防回归铁律 11):
- L-2026-05-12-04 known_limitation(原 second_level_window emergency_writer silent stale ·
  该模块已 DEC-109 Phase 6 退役 2026-06-02 · 教训保留:silent fail 比 loud fail 危险)
- memory feedback_silent_fail_more_dangerous_than_loud_2026_05_12 跨项目永久铁律
- 钦定:**所有 try/except ImportError pass** 真核**必周期性 verify**

真核**周期性 verify** 真核**全仓 grep `try.*except.*ImportError.*pass`** + 真核**真测每个 import 真核 work** ·
真核**发现 silent stale** 真核**飞书告警** + 真核**写 errors.db log**.

1 个 job:
- silent_fail_verify_weekly · 周日 4:45 · 全仓 grep + import verify · 飞书告警

设计:
- 真核**只扫 src/** + scripts/** + tests/**** 真核**项目代码**(不扫 .venv / node_modules)
- 真核**Pattern match**:`try:\\n    from X import Y\\n  except ImportError:\\n    pass`
- 真核**单独 try import** + 真核**真测 fail 真核**飞书 alert + errors.db log**
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("audit")

ROOT = Path(__file__).resolve().parents[2]
SCAN_DIRS = [ROOT / "src", ROOT / "scripts", ROOT / "tests"]
IGNORE_DIRS = {".venv", "node_modules", "__pycache__", ".git", "dist", "build"}

SELF_TEST_FIXTURE_EXCLUDES = {"tests/unit/scheduler/test_silent_fail_verify.py"}

# 真核 pattern · 真核 match 真核 exact 3-line 真核 silent ImportError pass:
#   try:
#       from X.Y import Z  (或 import X.Y · single-line names)
#   except ImportError:
#       pass  (或 ... · 真核 silent body)
#
# 真核**多行 body** 真核**rare case** · 真核**未来需要时**真核**加回 (?:\s+.*\n)*?**.
SILENT_IMPORT_PATTERN = re.compile(
    r"try\s*:[ \t]*\n"
    r"[ \t]+(?:from\s+([\w.]+)\s+import\s+([^\n]+?)|import\s+([\w.]+))[ \t]*\n"
    r"[ \t]*except\s+ImportError\s*:[ \t]*\n"
    r"[ \t]+(?:pass|\.\.\.)",
)


def scan_file_for_silent_imports(filepath: Path) -> list[dict[str, Any]]:
    """单文件真核**scan** 真核 silent ImportError pass 真核 pattern.

    Returns:
        list 真核 dict {`file`, `line`, `module`, `names`} · empty 真核 0 命中.
    """
    findings: list[dict[str, Any]] = []
    try:
        text = filepath.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return findings

    # tmp_path tests + 跨盘文件 真核**relative_to fail** 真核**走 fallback 绝对 path**
    try:
        display_path = str(filepath.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        display_path = str(filepath)

    for match in SILENT_IMPORT_PATTERN.finditer(text):
        # group 1 = from X · group 2 = import Y · group 3 = import X.Y
        module = match.group(1) or match.group(3) or "?"
        names = match.group(2) or ""
        # line 真核**真核**计算 真核 match.start() 真核 prefix 真核 newline count
        line_num = text[: match.start()].count("\n") + 1
        findings.append(
            {
                "file": display_path,
                "line": line_num,
                "module": module,
                "names": names.strip(),
            }
        )
    return findings


def scan_repo_for_silent_imports() -> list[dict[str, Any]]:
    """全仓 scan · 返回 all findings(每个 silent ImportError pass · file:line + module info)."""
    findings: list[dict[str, Any]] = []
    for scan_dir in SCAN_DIRS:
        if not scan_dir.exists():
            continue
        for py_file in scan_dir.rglob("*.py"):
            # skip ignored dirs
            if any(part in IGNORE_DIRS for part in py_file.parts):
                continue
            # 自身测试 fixture 豁免(2026-06-11 · 见 SELF_TEST_FIXTURE_EXCLUDES 注释)
            try:
                rel = str(py_file.relative_to(ROOT)).replace("\\", "/")
            except ValueError:
                rel = str(py_file)
            if rel in SELF_TEST_FIXTURE_EXCLUDES:
                continue
            findings.extend(scan_file_for_silent_imports(py_file))
    return findings


def verify_import_works(module: str, names: str = "") -> tuple[bool, str | None]:
    """真测 import 真核 work · 失败返回 (False, error_msg).

    Args:
        module: 真核**module path**(如 `src.hooks.emergency_writer`)
        names: 真核**comma-separated names**(如 `write_emergency_event, EmergencyEvent`)· empty 真核**只 import module**.

    Returns:
        tuple (success, error_msg)
    """
    try:
        if names:
            # parse comma-separated names
            name_list = [n.strip() for n in names.split(",") if n.strip()]
            mod = __import__(module, fromlist=name_list)
            for name in name_list:
                if not hasattr(mod, name):
                    return False, f"module {module} 真核**无 attr** {name}"
        else:
            __import__(module)
        return True, None
    except ImportError as e:
        return False, f"ImportError: {e}"
    except Exception as e:
        return False, f"unexpected: {type(e).__name__}: {e}"


def verify_all_silent_imports() -> dict[str, Any]:
    """全仓 scan + 真测每个 silent ImportError pass 真核**真核 import**.

    Returns:
        dict 真核 stats(total_findings / broken / broken_details).
    """
    findings = scan_repo_for_silent_imports()
    broken: list[dict[str, Any]] = []

    for f in findings:
        ok, err = verify_import_works(f["module"], f["names"])
        if not ok:
            broken.append({**f, "error": err})

    return {
        "total_findings": len(findings),
        "broken": len(broken),
        "broken_details": broken,
        "scanned_at": datetime.now(UTC).isoformat(),
    }


# ────────────────────────────────────────────────────────────
# silent_fail_verify_weekly · 周日 4:45 cron job
# ────────────────────────────────────────────────────────────


@scheduled_job(
    trigger="cron",
    operation="silent_fail_verify_weekly",
    trading_day_only=False,
    day_of_week="sun",
    hour=4,
    minute=45,
)
def job_silent_fail_verify_weekly() -> dict[str, Any]:
    """全仓 silent ImportError pass 真核 verify · 周日 4:45 · 找 stale 真核 break import.

    真核**发现 broken** → 真核**logger.error**(走 errors.db + 飞书告警 pipeline · 已 ship).
    """
    result = verify_all_silent_imports()
    if result["broken"]:
        logger.error(
            f"silent_fail_verify 真核**发现 stale**: "
            f"total={result['total_findings']} · broken={result['broken']} · "
            f"details={result['broken_details']}"
        )
    else:
        logger.info(f"silent_fail_verify 真核 OK · total={result['total_findings']} · 0 broken")
    return result
