"""规则生成块 —— spec / 技能簇里的规则句由登记表的现行说法自动填(2026-10-20 · 设计稿 DESIGN-2026-10-20 §5 S3).

一条规则一个家:现行说法只写在 `config/rule_registry.yaml` 的 `text`,载体里写成标记块

    <!-- rule:court.burden_of_proof -->
    (生成器填的现行说法 · 别手改)
    <!-- /rule:court.burden_of_proof -->

改规则 = 改登记表一处 → 跑本脚本 → 全部载体同时换成新说法(旧说法登进 `retired_phrases`,扫描器盯住块外的残留)。

扫描面与 `audit_rule_registry` 同:定时任务 spec · `_shared` · 技能簇源(插件目录是生成物,重建插件时带过去)。

用法:
    uv run python scripts/gen_rule_blocks.py           # 重写全部块
    uv run python scripts/gen_rule_blocks.py --check   # 只核 · 块内容 ≠ 现行说法 / 引了登记表里没有的规则 / 块没闭合 ⇒ exit 1
    uv run python scripts/gen_rule_blocks.py --selftest

只改标记块内部,块外一个字不动。
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "config" / "rule_registry.yaml"
_SKIP_PARTS = {"_archive", "_retired", "__pycache__", "archive"}
_OPEN_RE = re.compile(r"<!-- rule:([\w.]+) -->")
_BLOCK_RE = re.compile(r"(<!-- rule:([\w.]+) -->)(.*?)(<!-- /rule:([\w.]+) -->)", re.S)


def _texts(path: Path = REGISTRY) -> dict[str, str]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {
        str(r["key"]): " ".join(str(r["text"]).split())
        for r in data.get("rules") or []
        if r.get("key") and r.get("text") and r.get("status") == "in_force"
    }


def _carriers(root: Path) -> list[Path]:
    out: list[Path] = []
    for base in (
        root / "cowork-projects-source" / "scheduled-tasks",
        root / "backups" / "skills_global" / "clusters",
    ):
        if base.exists():
            out += [p for p in base.rglob("*.md") if not (_SKIP_PARTS & set(p.parts))]
    return sorted(out)


def render(text: str, texts: dict[str, str]) -> tuple[str, list[str]]:
    """纯函数:返回(填好的全文, 问题清单)· 块内容一律 = 现行说法(两侧不留空白)."""
    probs: list[str] = []
    opened = len(_OPEN_RE.findall(text))
    blocks = list(_BLOCK_RE.finditer(text))
    if opened != len(blocks):
        probs.append(f"标记块没闭合或嵌套(开 {opened} · 成对 {len(blocks)})")

    def _fill(m: re.Match[str]) -> str:
        key, end_key = m.group(2), m.group(5)
        if key != end_key:
            probs.append(f"块首尾 key 不一致:{key} ≠ {end_key}")
            return m.group(0)
        if key not in texts:
            probs.append(f"引了登记表里没有(或已退役)的规则 `{key}`")
            return m.group(0)
        return f"{m.group(1)}{texts[key]}{m.group(4)}"

    return _BLOCK_RE.sub(_fill, text), probs


def run(root: Path = ROOT, *, check: bool, texts: dict[str, str] | None = None) -> list[str]:
    texts = _texts(root / "config" / "rule_registry.yaml") if texts is None else texts
    out: list[str] = []
    for f in _carriers(root):
        raw = f.read_bytes().decode("utf-8")
        crlf = "\r\n" in raw
        src = raw.replace("\r\n", "\n")
        if "<!-- rule:" not in src:
            continue
        new, probs = render(src, texts)
        rel = f.relative_to(root).as_posix()
        out += [f"{rel} · {p}" for p in probs]
        if new != src:
            if check:
                out.append(
                    f"{rel} · 规则块与登记表现行说法不一致(被手改或登记表改了没重生成)⇒ 跑 gen_rule_blocks.py"
                )
            else:
                f.write_bytes((new.replace("\n", "\r\n") if crlf else new).encode("utf-8"))
    return out


def _selftest() -> int:
    texts = {"t.rule": "现行说法甲"}
    with tempfile.TemporaryDirectory() as td:
        r = Path(td)
        d = r / "cowork-projects-source" / "scheduled-tasks" / "x"
        d.mkdir(parents=True)
        f = d / "SKILL.md"
        f.write_text(
            "前文 <!-- rule:t.rule -->手改的旧话<!-- /rule:t.rule --> 后文\n", encoding="utf-8"
        )
        stale = run(r, check=True, texts=texts)
        run(r, check=False, texts=texts)
        filled = (
            f.read_text(encoding="utf-8")
            == "前文 <!-- rule:t.rule -->现行说法甲<!-- /rule:t.rule --> 后文\n"
        )
        clean = run(r, check=True, texts=texts) == []
        f.write_text(
            "<!-- rule:nope -->x<!-- /rule:nope --> <!-- rule:t.rule -->没闭合\n", encoding="utf-8"
        )
        bad = run(r, check=True, texts=texts)
    ok = len(stale) == 1 and filled and clean and len(bad) == 2
    print(
        f"selftest · 过期块抓到 {len(stale)} · 重写后一致 {filled and clean} · 未知 key + 没闭合抓到 {len(bad)}(期望 1 / True / 2)"
    )
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    probs = run(ROOT, check=a.check)
    for p in probs:
        print(f"  🔴 {p}")
    print(f"规则生成块 · {'核' if a.check else '写'} · 问题 {len(probs)}")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
