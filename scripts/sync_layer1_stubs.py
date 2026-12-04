#!/usr/bin/env python
"""定时任务 prompt 文件的 git 版本化镜像 · snapshot / restore / check(2026-07-05 排查补 · DEC-258 2026-10-02 改指 Claude Code)

DEC-258:现役 LLM 定时任务由 Claude Code Desktop 拉起,prompt 真权威在 `~/.claude/scheduled-tasks/<task>/SKILL.md`
(官方:改了下次 fire 即生效;schedule / folder / model / enabled 不在这个文件里)。该目录**不在 git** →
不可 diff / 不可恢复 / 改坏无从追溯(2026-07-05 ICR 漏加载共用元文件的排查即吃此亏)。
比对只看 **正文**(`task_runner_registry.prompt_body` · 去 frontmatter):Claude Code 的 `create_scheduled_task`
自己写 frontmatter(name / description),与 Cowork 时代人手写的 frontmatter 不同不算漂移。
Cowork 时代的 stub 目录(`Documents/Claude/Scheduled`)用 `--runner cowork` 指回(90 天回滚窗)。

本脚本建立 git 镜像 `backups/layer1_stubs/<task>/SKILL.md`(真权威仍在用户目录 · 镜像供 diff/恢复/守护):
    uv run python scripts/sync_layer1_stubs.py --snapshot   # 真权威 → git 镜像(改完 prompt 跑一次·再 commit)
    uv run python scripts/sync_layer1_stubs.py --restore    # git 镜像 → 真权威(换机/误覆盖后还原 · 下次 fire 生效)
    uv run python scripts/sync_layer1_stubs.py              # 默认 --check · 只读比对正文(0 副作用)

三层校验器 `cowork_three_layer_consistency_check.py::check_stub_git_mirror` 调同比对逻辑,
纳入日常一致性守护:C: stub 改了没同步镜像 / 镜像改了没回灌 C: → FAIL。
非本机(STUBS_DIR 不存在)→ 优雅 skip 标 WARN 不崩(对齐既有校验器约定)。
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.scheduler.task_runner_registry import (  # noqa: E402
    CLAUDE_CODE_PROMPT_DIR,
    COWORK_STUB_DIR,
    prompt_body,
)

# prompt 真权威(DEC-258 · Claude Code Desktop 现读)· 非本机则优雅 skip;`--runner cowork` 切回旧目录
STUBS_DIR = CLAUDE_CODE_PROMPT_DIR
# git 版本化镜像(可 diff / 可恢复 / 受校验器守护)
MIRROR_DIR = ROOT / "backups" / "layer1_stubs"


def _iter_stub_names(src: Path) -> list[str]:
    """列出 src 下含 SKILL.md 的任务子目录名(排序稳定)。"""
    if not src.exists():
        return []
    return sorted(d.name for d in src.iterdir() if d.is_dir() and (d / "SKILL.md").is_file())


def _norm(text: str) -> str:
    """内容归一 = 正文(去 frontmatter · CRLF→LF · 去尾空白)。frontmatter 由两套载体各自生成,不算漂移(DEC-258)。"""
    return prompt_body(text)


def snapshot() -> int:
    """C: 真权威 → git 镜像(newline 统一 LF · 便于 diff / 跨平台)。"""
    if not STUBS_DIR.exists():
        print(f"[warn] STUBS_DIR 不在本机 · 无法 snapshot({STUBS_DIR})")
        return 0
    MIRROR_DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    for name in _iter_stub_names(STUBS_DIR):
        text = (STUBS_DIR / name / "SKILL.md").read_text(encoding="utf-8")
        dst = MIRROR_DIR / name / "SKILL.md"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8", newline="\n")
        n += 1
    print(f"[ok]   snapshot {n} stub → {MIRROR_DIR.relative_to(ROOT)}(记得 git add + commit)")
    return 0


def restore() -> int:
    """git 镜像 → C: 真权威(灾难恢复 · 换机 / UI 误覆盖后还原)。"""
    if not MIRROR_DIR.exists():
        print(f"[FAIL] 镜像不存在 · 无法 restore({MIRROR_DIR.relative_to(ROOT)})")
        return 1
    if not STUBS_DIR.exists():
        print(f"[FAIL] STUBS_DIR 不在本机 · 无法 restore({STUBS_DIR})")
        return 1
    n = 0
    for name in _iter_stub_names(MIRROR_DIR):
        text = (MIRROR_DIR / name / "SKILL.md").read_text(encoding="utf-8")
        dst = STUBS_DIR / name / "SKILL.md"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8", newline="\n")
        n += 1
    print(f"[ok]   restore {n} stub → {STUBS_DIR}(下次 cron fire 即生效 · 无需重启)")
    return 0


def check() -> tuple[bool, list[str]]:
    """只读比对 C: 真权威 ↔ git 镜像(rstrip 归一 · 尾空白豁免)。校验器复用。"""
    msgs: list[str] = []
    if not STUBS_DIR.exists():
        return True, [f"[warn] STUBS_DIR 不在本机 · skip stub 镜像比对({STUBS_DIR})"]
    if not MIRROR_DIR.exists():
        return False, [f"[FAIL] git 镜像不存在 · 先跑 --snapshot({MIRROR_DIR.relative_to(ROOT)})"]
    live = set(_iter_stub_names(STUBS_DIR))
    mirror = set(_iter_stub_names(MIRROR_DIR))
    drift = 0
    for name in sorted(live - mirror):
        msgs.append(f"[FAIL] C: 有 stub「{name}」但 git 镜像缺(跑 --snapshot 同步)")
        drift += 1
    for name in sorted(mirror - live):
        msgs.append(f"[FAIL] git 镜像有「{name}」但 C: 缺(跑 --restore 还原 · 或删镜像)")
        drift += 1
    for name in sorted(live & mirror):
        a = (STUBS_DIR / name / "SKILL.md").read_text(encoding="utf-8")
        b = (MIRROR_DIR / name / "SKILL.md").read_text(encoding="utf-8")
        if _norm(a) != _norm(b):
            msgs.append(
                f"[FAIL] stub「{name}」C: 与 git 镜像不一致(--snapshot 同步 或 --restore 还原)"
            )
            drift += 1
    if drift == 0:
        msgs.insert(0, f"[ok]   Layer1 stub git 镜像一致 · {len(live)} stub C: ↔ 镜像对齐")
        return True, msgs
    return False, msgs


def main() -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(
        description="定时任务 prompt 文件 git 版本化镜像 snapshot/restore/check"
    )
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--snapshot", action="store_true", help="真权威 → git 镜像")
    g.add_argument("--restore", action="store_true", help="git 镜像 → 真权威(灾难恢复)")
    ap.add_argument(
        "--runner",
        choices=("claude_code", "cowork"),
        default="claude_code",
        help="指哪套载体的 prompt 目录",
    )
    args = ap.parse_args()
    global STUBS_DIR
    STUBS_DIR = COWORK_STUB_DIR if args.runner == "cowork" else CLAUDE_CODE_PROMPT_DIR
    if args.snapshot:
        return snapshot()
    if args.restore:
        return restore()
    ok, msgs = check()
    for m in msgs:
        print(m)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
