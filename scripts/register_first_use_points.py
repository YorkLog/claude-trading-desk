"""首用点进台账(重大修复 W9 · DEC-338 · W0-SPEC §8.7).

决策档案里「首用点」节写的是「上线后第一次出现某种情形时要核什么」—— 它没有日期,只有条件;写在档案里没人会在那一天想起来。
本脚本把那一节的每条未勾条目逐条登进现成的台账表 `pending_work`(不另建表 · 写口 `src.db.pending_work.upsert_item`):

    来源 source_doc     = 档案路径(仓内相对路径)
    小节 source_section = `first_use:<键>`(同一份档案同一个键只登一次 · 重跑不重复登)
    触发 trigger_kind   = condition(条件型)· trigger_value = 怎么核
    分类 category       = project · 状态 confirmed(已知的承诺,不是待分诊的发现 · 第二轮回修 · 主会话 2026-11-23 定)
    阻塞依据(铁律 49)= 「要等上线后首次出现该情形的交易日」(并进 item 正文 · 写口同款格式)

监控会话照台账逐条核;没样本的保持未结。

条目写法(档案里标题含「首用点」的那一节):`- [ ] <键>:<怎么核>`(全角 / 半角冒号都认 · 键可带反引号);
已勾的 `- [x]` 不登(印出来);节里像条目却写不全的行 ⇒ 印出来并以 1 退出(不静默跳过)。

用法:
    uv run python scripts/register_first_use_points.py --dec docs/decisions/DEC-338-....md            # 登进库(连 CHINA_INVEST_DB_NAME 指的库)
    uv run python scripts/register_first_use_points.py --dec docs/decisions/DEC-338-....md --dry-run  # 只解析不写
退出码:0 登完(含全部已登过)· 1 没有「首用点」节 / 有写不全的条目 / 档案读不了 · 2 用法错
"""

from __future__ import annotations

import argparse
import contextlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: 阻塞依据(铁律 49 · ≥15 字 · W0-SPEC §8.7 原句)
BLOCKED_BY = "要等上线后首次出现该情形的交易日"
SECTION_PREFIX = "first_use:"
_HEAD_RE = re.compile(r"^(#{2,6})\s+.*首用点")
_ANY_HEAD_RE = re.compile(r"^(#{1,6})\s")
_ENTRY_RE = re.compile(r"^\s*[-*]\s+\[(?P<mark>[ xX])\]\s+(?P<body>.*)$")
_KV_RE = re.compile(r"^`?(?P<key>[^`::]+?)`?\s*[::]\s*(?P<how>\S.*)$")


@dataclass(frozen=True)
class Point:
    key: str
    how: str
    checked: bool
    line: int


def first_use_section(text: str) -> tuple[int, list[str]] | None:
    """(节正文起始行号, 正文行)· 没有标题含「首用点」的节 ⇒ None."""
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = _HEAD_RE.match(ln)
        if not m:
            continue
        level = len(m.group(1))
        body: list[str] = []
        for ln2 in lines[i + 1 :]:
            h = _ANY_HEAD_RE.match(ln2)
            if h and len(h.group(1)) <= level:
                break
            body.append(ln2)
        return i + 2, body
    return None


def parse_points(text: str) -> tuple[list[Point], list[str]] | None:
    """档案文本 → (条目, 写不全的行)· 没有「首用点」节 ⇒ None(纯函数)."""
    sec = first_use_section(text)
    if sec is None:
        return None
    start, body = sec
    points: list[Point] = []
    bad: list[str] = []
    for k, ln in enumerate(body):
        m = _ENTRY_RE.match(ln)
        if not m:
            continue
        kv = _KV_RE.match(m.group("body").strip())
        if not kv or "<" in kv.group("key"):
            bad.append(f"第 {start + k} 行:{ln.strip()[:120]}(要 `- [ ] <键>:<怎么核>`)")
            continue
        points.append(
            Point(
                kv.group("key").strip(),
                kv.group("how").strip(),
                m.group("mark") != " ",
                start + k,
            )
        )
    return points, bad


def _rel(path: Path) -> str:
    p = path.resolve()
    with contextlib.suppress(ValueError):
        return p.relative_to(ROOT).as_posix()
    return p.as_posix()


def register(conn: Any, dec_rel: str, points: list[Point]) -> list[dict[str, Any]]:
    """逐条登 `pending_work`(未勾的)· 同一份档案同一个键已有一行 ⇒ 不再登(开着的且「怎么核」改了 ⇒ 只更新那一句)."""
    from src.db.pending_work import upsert_item

    dec_name = Path(dec_rel).name
    out: list[dict[str, Any]] = []
    for p in points:
        if p.checked:
            out.append({"key": p.key, "action": "skip_checked"})
            continue
        section = f"{SECTION_PREFIX}{p.key}"[:200]
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, status, trigger_value FROM pending_work "
                "WHERE source_doc = %s AND source_section = %s ORDER BY id LIMIT 1",
                (dec_rel, section),
            )
            row = cur.fetchone()
        if row is not None:
            rid, status, tv = (
                (row["id"], row["status"], row["trigger_value"])
                if isinstance(row, dict)
                else (row[0], row[1], row[2])
            )
            if status in ("detected", "confirmed") and tv != p.how:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE pending_work SET trigger_value = %s WHERE id = %s", (p.how, rid)
                    )
                out.append({"key": p.key, "action": "updated", "id": int(rid)})
            else:
                out.append({"key": p.key, "action": "exists", "id": int(rid), "status": status})
            continue
        new_id = upsert_item(
            conn,
            item=(
                f"【首用点 · {dec_name}】{p.key}:{p.how}\n【为什么不当场办 · 铁律 49】{BLOCKED_BY}"
            ),
            trigger_kind="condition",
            source_doc=dec_rel,
            source_section=section,
            trigger_value=p.how,
            status="confirmed",
            category="project",
        )
        out.append({"key": p.key, "action": "created", "id": new_id})
    return out


def main(argv: list[str] | None = None) -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description="首用点进台账(W9 · DEC-338)")
    ap.add_argument("--dec", required=True, help="决策档案路径")
    ap.add_argument("--dry-run", action="store_true", help="只解析不写库")
    a = ap.parse_args(argv)
    path = Path(a.dec)
    if not path.is_absolute():
        path = ROOT / path
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        print(f"[first_use] 档案读不了:{path}({e})")
        return 1
    parsed = parse_points(text)
    if parsed is None:
        print(f"[first_use] {path.name} 没有「首用点」节(标题含「首用点」)")
        return 1
    points, bad = parsed
    dec_rel = _rel(path)
    print(
        f"[first_use] {dec_rel} · 条目 {len(points)}(未勾 {sum(not p.checked for p in points)})· 写不全 {len(bad)}"
    )
    for b in bad:
        print(f"  🔴 {b}")
    if a.dry_run:
        for p in points:
            print(f"  {'☑' if p.checked else '☐'} {p.key}:{p.how}")
        return 1 if bad else 0
    from src.db.pool import db_session

    with db_session() as conn:
        res = register(conn, dec_rel, points)
    for r in res:
        print(f"  {r['action']:<13} {r['key']}" + (f" · #{r['id']}" if "id" in r else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
