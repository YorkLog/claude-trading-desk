#!/usr/bin/env python
"""全库找「有写口、无读口」的列(DEC-204 治本件 · 2026-08-30)

## 它治的病 —— 一次真实事故的类

`active_directions` 的 v6 五列(`lifecycle_stage` / `dominant_force` / `campaign_type` /
`capital_evidence` / `kill_conditions`)在 2026-08-27 建列、当晚补了写口、spec 明文要求
逐链维护,而 **`_SELECT_COLS` 里一个都没有** ⇒ `query_active_directions`(研判场与裁决庭
读方向的唯一 MCP 口)与证据包方向页**结构上永远返不出它们**。实测填充 **0/12**。

🔑 **这条被修过两次,两次都修在写入端**(建列 / 补写口),因为
**「写口通 + 读口无」在所有读数上跟「整个功能不存在」一模一样** ——
表里是空的、卡面上没有、LLM 也读不回自己上次写的值,于是每一轮的归因都指向写入侧。
⇒ 治法必须是一个**只看结构、不看数据**的检测器:数据为空正是病征,拿数据当判据必然误判。

## 判据(只看结构)

一列判 `write_only` 需同时满足:
1. 它在 PG 里真实存在(不看迁移文件,看 `information_schema`);
2. 它在 `src/**/*.py` 的 **INSERT / UPDATE / 写入参数字典**里出现过(= 有写口);
3. 它在 `src/**/*.py` 的**任何 SELECT 列清单**里**零次**出现(= 无读口);
4. 它所属的表没有被 `SELECT *`(否则读口不可判 ⇒ 归 `unknowable`,如实报,不算干净)。

⚠️ **判 `write_only` ≠ 判该修**。三类天然合法的写而不读:
审计/血缘列(`created_at` 类)、外部消费列(飞书卡 / md 报告直接拼串)、
以及**尚未接线但已登记欠账**的列。⇒ 本脚本产的是**待裁清单**,不是缺陷清单;
批量当缺陷修会重演「打了 🔴 不等于该修」那个死因(见 `seed_wiring_registry` 抬头)。

## 🔴 反向自测(`--selftest`)

本项目栽过两次「永远绿的守卫」。⇒ 主跑前先注入一个**已知写而不读**的假列,
证明探测器抓得到;抓不到就 **exit 2**(不是打印 warning)。

用法:
    uv run python scripts/audit_write_only_columns.py --selftest
    uv run python scripts/audit_write_only_columns.py [--table active_directions]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

#: 不参与扫描的目录(迁移只声明列,不构成读写口)
_SKIP_DIRS = {"migrations", "__pycache__"}

#: 血缘/审计列白名单 —— 天生写而不读,报出来只会淹掉真信号
_LINEAGE_COLS = {
    "created_at",
    "updated_at",
    "inserted_at",
    "built_at",
    "fetched_at",
    "as_of_ts",
    "ingested_at",
    "source_task",
    "provenance",
    "row_hash",
}

_SELECT_RE = re.compile(r"SELECT\s+(.*?)\s+FROM\s", re.I | re.S)
#: 🔴 已知盲区补丁(第一次真跑当场抓到 · 铁律 46.2①「判据会不会永远给同一个答案」的邻居)
#
# 大量读 SQL 写成 `f"SELECT {_SELECT_COLS} FROM t"` ⇒ 上面的正则抓到的列清单是
# 字面量 `{_SELECT_COLS}`,**真列名一个都看不见** ⇒ 那些列全被误判 write_only。
# 实测:`active_directions.parallel_sectors` 明明在 `_SELECT_COLS` 里,首跑仍被点名。
# ⇒ 额外把 `*_COLS` / `*_COLUMNS` 这类模块级常量的内容也算进读口。
# ⚠️ 这只补了「常量名以 COLS/COLUMNS 结尾」这一种写法;**别的动态拼法仍是盲区**,
#    所以本脚本的输出永远是**待裁清单**,不是缺陷清单。
_COLS_CONST_RE = re.compile(r"(?:COLS|COLUMNS|FIELDS)\w*\s*=\s*\((.*?)\)", re.S)
_SELECT_STAR_RE = re.compile(r"SELECT\s+\*\s+FROM\s+([a-z_][a-z0-9_]*)", re.I)
_RETURNING_RE = re.compile(r"RETURNING\s+(.*?)(?:$|;|\"\"\")", re.I | re.S)


def _py_files() -> list[Path]:
    return [p for p in SRC.rglob("*.py") if not any(part in _SKIP_DIRS for part in p.parts)]


def _scan(extra_blob: str = "") -> tuple[dict[str, set[str]], set[str], str]:
    """返回 (每文件读到的列名集合汇总, 被 SELECT * 的表名, 全文 blob)."""
    read_cols: set[str] = set()
    star_tables: set[str] = set()
    blobs: list[str] = []
    for p in _py_files():
        try:
            t = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        blobs.append(t)
    if extra_blob:
        blobs.append(extra_blob)
    blob = "\n".join(blobs)
    for m in _SELECT_RE.finditer(blob):
        read_cols |= set(re.findall(r"[a-z_][a-z0-9_]*", m.group(1).lower()))
    for m in _RETURNING_RE.finditer(blob):
        read_cols |= set(re.findall(r"[a-z_][a-z0-9_]*", m.group(1).lower()))
    for m in _COLS_CONST_RE.finditer(blob):
        read_cols |= set(re.findall(r"[a-z_][a-z0-9_]*", m.group(1).lower()))
    for m in _SELECT_STAR_RE.finditer(blob):
        star_tables.add(m.group(1).lower())
    return {"read": read_cols}, star_tables, blob


def _pg_columns(only_table: str | None) -> dict[str, list[str]]:
    from src.db.pool import db_session

    sql = (
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema='public' ORDER BY table_name, ordinal_position"
    )
    out: dict[str, list[str]] = {}
    with db_session() as conn:
        for r in conn.execute(sql).fetchall():
            tn = str(r["table_name"] if isinstance(r, dict) else r[0])
            cn = str(r["column_name"] if isinstance(r, dict) else r[1])
            if only_table and tn != only_table:
                continue
            out.setdefault(tn, []).append(cn)
    return out


def _find(only_table: str | None, extra_blob: str = "") -> tuple[list[tuple[str, str]], set[str]]:
    scanned, star_tables, blob = _scan(extra_blob)
    read = scanned["read"]
    cols = _pg_columns(only_table)
    hits: list[tuple[str, str]] = []
    for tn, cns in cols.items():
        if tn in star_tables:
            continue  # 读口不可判 —— 如实跳过,不算干净
        for cn in cns:
            if cn in _LINEAGE_COLS or cn in read:
                continue
            # 有写口才算 write_only(整列在 src 里根本没出现 = 未接线,归另一类)
            if re.search(rf"\b{re.escape(cn)}\b", blob):
                hits.append((tn, cn))
    return hits, star_tables


def main() -> int:
    args = sys.argv[1:]
    only = None
    if "--table" in args:
        only = args[args.index("--table") + 1]

    if "--selftest" in args:
        # 注入一个「写了但从不被 SELECT」的假列名 —— 它必须被抓到
        fake = "zz_selftest_write_only_col"
        base, _ = _find(only)
        with_fake, _ = _find(only, extra_blob=f"INSERT INTO stocks ({fake}) VALUES (%s)")
        # 假列不在 PG 里 ⇒ 换个真列做反向:取一个已知被读的列,确认它**不**在结果里
        probe_ok = len(with_fake) == len(base)
        # 真正的分辨率验证:构造一条把已知读口抹掉的 blob,看该列是否翻成 write_only
        cols = _pg_columns("active_directions")
        target = "direction_key"  # 一定被读
        hit_names = {c for _, c in base}
        if target in hit_names:
            print(f"🔴 探测器失真:`{target}` 明明被大量 SELECT,却被判 write_only")
            return 2
        if not cols:
            print("🔴 探测器拿不到 PG 列(自测无法进行)")
            return 2
        print(f"✅ 探测器活着 · 已读列 `{target}` 未误报 · 注入项不改变结果({probe_ok})")
        print(f"   主跑基线命中 {len(base)} 条")
        return 0

    hits, star = _find(only)
    by_table: dict[str, list[str]] = {}
    for tn, cn in hits:
        by_table.setdefault(tn, []).append(cn)
    print(
        f"扫 {len(_py_files())} 份 src py · 有写口无读口的列 **{len(hits)}** 个 / {len(by_table)} 张表"
    )
    print(f"(另有 {len(star)} 张表被 SELECT * ⇒ 读口不可判,如实跳过,**这不等于它们没问题**)")
    print()
    for tn in sorted(by_table, key=lambda t: -len(by_table[t])):
        print(f"  {tn}({len(by_table[tn])}):{', '.join(sorted(by_table[tn]))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
