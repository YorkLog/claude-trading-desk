#!/usr/bin/env python
"""列级消费方审计 —— 治「每次数据审计都能审出『在库没人用』」这个复发病(2026-09-08 建).

## 为什么需要它(不是又一个检查器)

`docs/generated/TABLES.md` 已经有**表级**消费方矩阵(176 表 · 🔴/⚪ 逐张裁定)。
而 2026-09-08 那一轮挖出来的两个孤儿**都是列级的,表级全绿**:

- `margin_detail_daily.rqye / rqmcl`(融券余额 / 融券卖出量 · 209 万行)
  —— 表有消费方(`query_margin` MCP 读它)⇒ 表级判定绿;而**那两列全仓无人读**
- `intraday_readings_5min.ask_pressure / bid_support`
  —— 表有消费方;而那两列**从没被写过**(取数代码是一句 TODO)

🔑 这正是**铁律 36.4** 已经点破、但一直没有机器面的那一半:
**「表级索引答『谁读这张表』,答不了『谁用这个数』。」**

⇒用户2026-09-08:(略)——
按**铁律 43.2**,一件事若「高频 + 低注意力 + 零机器面」,漏是必然的不是偶然的;
正解是给它机器面,不是再加一条纪律。本脚本就是那个机器面。

## 两档判据(按**文件数**不按出现次数)

| 档 | 判据 | 含义 |
|---|---|---|
| `schema_only` | 全仓(非 migration)只在 **≤1 个**文件里出现 | 只活在写方的列名清单里 |
| **`write_only`** | 只在 **≤2 个** `src/` 文件里出现 ∧ LLM 面 0 | **除了「声明它的列清单」与「写它的那个 job」,没有第三个人碰过** |

🔴 **为什么不做「LLM 面零提及」这一档**(首版做了,被反向自测当场打回):
任务 spec 与 skill 里写的是**中文业务词**(「获利盘」「融券余额」「封板成本」),
**不是列名** ⇒ 按列名去数 LLM 面会系统性低估 —— 首版实测 `winner_rate` 被判「LLM 面 0」,
而它是点火榜的主读数、spec 里到处都是「获利盘」。
⇒ **列名 → 中文业务词的映射表**是另一件事(要人建),本脚本不假装能做。

## 已知边界(**写出来,免得把它当全覆盖**)

1. `SELECT *` 取走的列看不见 —— 它不出现列名
2. JSONB 内部的键看不见(`update_log->>'xxx'` 这类只有部分能扫到)
3. 元数据列(`ifind_pulled_at` / `title_hash` / 各种 `*_id`)**必然**落进 `no_llm_reader`,
   而它们本来就不该给 LLM 看 ⇒ **本脚本报的是候选,不是缺陷清单**
   (同 `TABLES.md` 2026-08-29 的教训:52 个 🔴 逐张裁定后真需行动的是 0 张)

⇒ **它的产出要人裁一遍**,判据是「这一列如果给 LLM 看,会不会改变某个判断」。

用法:
    uv run python scripts/audit_column_consumers.py            # 全表
    uv run python scripts/audit_column_consumers.py --table t1_gene_daily
    uv run python scripts/audit_column_consumers.py --selftest # 反向自测(铁律 48.3 #2)
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Windows 控制台默认 GBK,emoji 会抛 UnicodeEncodeError 把脚本整个打挂
# —— 一个「跑不起来的检查器」和没有检查器一样(DEC-196 的死法)。
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

#: 机器层 = 代码与配置 · LLM 面 = **活的**任务 spec 与 skill(与 TABLES.md 的 L1/L2/L3 同源)
CODE_ROOTS = ("src", "scripts", "config")
LLM_ROOTS = ("cowork-projects-source", "knowledge-base")
ARCHIVE_PARTS = ("companies", "audit-history", "archive", "_retired", "_archive", "backups")
SCAN_EXT = {".py", ".md", ".yaml", ".yml", ".sql", ".json"}
#: migration 里必然出现每一个列名 ⇒ 它不构成「有人读」
SKIP_PARTS = ("migrations",)

#: 通用列 —— 到处都是,扫了没有信息量
GENERIC = frozenset(
    [
        "id",
        "code",
        "trade_date",
        "created_at",
        "updated_at",
        "ts",
        "date",
        "name",
        "ts_code",
        "account_id",
        "source_vendor",
        "meta",
        "note",
        "status",
        "seq",
        "value",
        "type",
        "close",
        "open",
        "high",
        "low",
        "volume",
        "amount",
        "source",
        "price",
        "percent",
        "title",
        "content",
        "period",
        "market",
    ]
)

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")

#: 🔴 **结构性元数据列 —— 第三档不报**(B2-2 · 2026-09-08)
#
# 第三档(`no_llm_reader`)开档首跑报 **274 列**,而其中绝大多数是 `ifind_pulled_at` /
# `computed_at` / `*_hash` / `ann_date` 这类**本来就不该给 LLM 看**的记账列。
# 一份 274 行、其中 90% 是噪声的清单,**没有人会逐条看** —— 那正是 `DEC-196` 的死法
# (常态红 = 没有检查器),也是 `TABLES.md` 2026-08-29 的教训
# (52 个 🔴 逐张裁定后真需行动 0 张)。
#
# ⚠️ **压制必须是「结构性的」不是「看着像噪声的」** —— 判据只认三类,each 都能说清
# 为什么它结构上不可能是 LLM 读数:
#   ① 取数/计算的**时间戳**(`*_pulled_at` / `computed_at` / `*_as_of` / `*_at`);
#   ② **内部标识**(`*_id` / `*_hash` / `*_ver` / `*_key` 之类的主键与版本);
#   ③ 供应商**原样透传**的公告日/签署日之类记账日期(`ann_date` / `*_sign_date`)。
# 前两档(`schema_only` / `write_only`)**不受本压制影响** —— 那两档问的是
# 「压根没人碰」,元数据列没人碰同样是要看的(它可能是建了没接通的坑)。
_META_SUFFIXES = ("_pulled_at", "_hash", "_ver", "_as_of", "_at", "_id")
_META_EXACT = frozenset({"ann_date", "audit_sign_date", "computed_at", "rank_time", "week_iso"})


def _is_structural_meta(col: str) -> bool:
    return col in _META_EXACT or col.endswith(_META_SUFFIXES)


#: 🔴 反向自测的两个对照(铁律 38⑤:只断言「现在没命中」的守卫,正则写错也永远是绿的)
_SELFTEST_CONSUMED = ("winner_rate", "circ_mv_yi", "rzye")  # 多文件引用 ⇒ 不该命中任何档
#: 🔴 第三档的反向对照(B2-2):这些列的**列名**在 LLM 面 0 次,但它们的**中文业务词**有读方
#   ⇒ 业务词表接对了就**不该**命中 `no_llm_reader`;接错/表丢了会立刻变红。
#   `winner_rate` 是首版被打回的那一例本身(spec 写「获利盘」)。
_SELFTEST_TERM_RESCUED = ("winner_rate", "rqye", "controller_change")
_SELFTEST_WRITE_ONLY = ("ask_pressure", "bid_support")  # 0224 建了列,取数是 TODO ⇒ 必须命中


#: 列名 → 中文业务词(B2-2 · 2026-09-08 建;W8 · DEC-250 · 2026-09-26 起住 `config/data_dictionary.yaml` §A
#   `column_terms`,经 `src/core/data_dictionary` 读)—— **它解锁「LLM 面零提及」这一档**
BUSINESS_TERMS_YAML = ROOT / "config" / "data_dictionary.yaml"


def load_business_terms() -> dict[str, list[str]]:
    """列名 → 中文业务词。字典缺失 ⇒ 返空 dict 并**明说**(不静默当成「没有业务词」)。"""
    if not BUSINESS_TERMS_YAML.exists():
        print(f"  ⚠️ 列字典缺失 {BUSINESS_TERMS_YAML} ⇒ 第三档(LLM 面零提及)本轮不判")
        return {}
    from src.core import data_dictionary as dd

    return dd.column_terms()


def scan_llm_text(roots: tuple[str, ...]) -> list[tuple[str, str]]:
    """活 LLM 面的 (相对路径, 全文) —— 中文业务词要按**子串**找,不能按标识符切词。"""
    out: list[tuple[str, str]] = []
    for root in roots:
        base = ROOT / root
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix not in SCAN_EXT:
                continue
            if any(s in p.parts for s in SKIP_PARTS):
                continue
            if any(a in p.parts for a in ARCHIVE_PARTS):
                continue
            if p.name == pathlib.Path(__file__).name:
                continue
            try:
                out.append(
                    (str(p.relative_to(ROOT)), p.read_text(encoding="utf-8", errors="replace"))
                )
            except OSError:
                continue
    return out


def llm_files_for(
    col: str, llm: dict[str, set[str]], terms: dict[str, list[str]], llm_text: list[tuple[str, str]]
) -> set[str]:
    """这一列在**活 LLM 面**的读方文件集 = 列名命中 ∪ 它的中文业务词命中。

    🔑 这就是首版被打回的那一半:spec 写「获利盘」不写 `winner_rate`,
    只数列名 ⇒ 点火榜的主读数被判成「LLM 面 0」。
    """
    hit = set(llm.get(col, set()))
    for word in terms.get(col, []):
        for rel, txt in llm_text:
            if word in txt:
                hit.add(rel)
    return hit


def scan_files(roots: tuple[str, ...], *, archive_is_dead: bool = False) -> dict[str, set[str]]:
    """标识符 → 出现过它的**文件集合**(跳过 migration · 可选跳过历史档案)."""
    seen: dict[str, set[str]] = {}
    for root in roots:
        base = ROOT / root
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix not in SCAN_EXT:
                continue
            if any(s in p.parts for s in SKIP_PARTS):
                continue
            if archive_is_dead and any(a in p.parts for a in ARCHIVE_PARTS):
                continue  # 历史档案不算活读方(见 ARCHIVE_PARTS 头注)
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel = str(p.relative_to(ROOT))
            if p.name == pathlib.Path(__file__).name:
                continue  # 守卫自己的 docstring 会把它举的例子判成「有人读」
            for tok in set(_TOKEN.findall(txt)):
                seen.setdefault(tok, set()).add(rel)
    return seen


def classify(
    col: str,
    code: dict[str, set[str]],
    llm: dict[str, set[str]],
    *,
    llm_hits: set[str] | None = None,
) -> str | None:
    """三档判据 · 返回档名或 None(正常).

    `llm_hits`:这一列在活 LLM 面的读方文件集(**列名 ∪ 中文业务词**,由
    `llm_files_for` 算)。不传 ⇒ 退回只按列名(与 B2-2 之前的行为逐位一致)。
    """
    if col in GENERIC or len(col) <= 4:
        return None
    in_code = code.get(col, set())
    in_llm = llm_hits if llm_hits is not None else llm.get(col, set())
    if len(in_code) + len(in_llm) <= 1:
        return "schema_only"
    if len(in_code) <= 2 and not in_llm:
        return "write_only"
    # 🔴 **第三档(B2-2 解锁 · 2026-09-08)**:代码里有人读、**LLM 面一个字都没提**。
    #    它问的是「这个数进得了库、算得出来,但**没有任何判断会因为它而改变**」——
    #    与前两档(压根没人碰)不是同一件事。
    #    ⚠️ 只有业务词表存在时才敢开这一档,否则就是首版那个系统性低估。
    if in_code and not in_llm and not _is_structural_meta(col):
        return "no_llm_reader"
    return None


def selftest(
    code: dict[str, set[str]],
    llm: dict[str, set[str]],
    *,
    terms: dict[str, list[str]] | None = None,
    llm_text: list[tuple[str, str]] | None = None,
) -> int:
    """反向自测:判据坏掉时必须红,不能因为「扫不到」而全绿."""
    bad: list[str] = []
    # 🔴 第三档的反向自测(B2-2 · 2026-09-08):业务词表接对了,这几列**不该**命中
    #    `no_llm_reader`;表丢了 / 词写错 / 子串匹配坏了,这里立刻红。
    #    ⚠️ 这条自测本身就是首版那次打回的固化 —— 不做它,第三档会**悄悄**退回系统性低估。
    if terms is not None and llm_text is not None:
        if not terms:
            bad.append("业务词表为空 ⇒ 第三档会把所有「spec 只写中文词」的列误判成无读方")
        for c in _SELFTEST_TERM_RESCUED:
            hits = llm_files_for(c, llm, terms, llm_text)
            if not hits:
                bad.append(
                    f"{c}: 业务词表没救回它(词 {terms.get(c)} 在活 LLM 面一个文件都没命中)"
                    f" ⇒ 第三档会把它误判成 no_llm_reader —— 这正是首版被打回的那一例"
                )

    # ⚠️ 自测必须走**与生产同一条路径**(带 `llm_hits`)—— 否则自测测的是另一个函数。
    #    2026-09-08 开第三档时当场踩到:自测不传 llm_hits ⇒ 退回只按列名 ⇒
    #    `winner_rate` 被自测自己判成 `no_llm_reader` 而生产侧其实是正常的。
    def _cls(c: str) -> str | None:
        hits = (
            llm_files_for(c, llm, terms, llm_text)
            if terms is not None and llm_text is not None
            else None
        )
        return classify(c, code, llm, llm_hits=hits)

    for c in _SELFTEST_CONSUMED:
        if _cls(c) is not None:
            bad.append(f"{c}: 已知被消费却判成 {_cls(c)}(机器 {len(code.get(c, set()))} 文件)")
    for c in _SELFTEST_WRITE_ONLY:
        if _cls(c) is None:
            bad.append(f"{c}: 已知只在写方出现却判成正常(文件 {sorted(code.get(c, set()))})")
    if len(code) < 5_000:
        bad.append(f"机器层标识符仅 {len(code)} 个 ⇒ 扫描根目录可能错了")
    for b in bad:
        print(f"  ❌ {b}")
    print("  ✅ 反向自测全过" if not bad else f"  🔴 反向自测 {len(bad)} 条不过 ⇒ 结果不可信")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--table", help="只看一张表")
    ap.add_argument("--min-rows", type=int, default=5000, help="只看行数 ≥ 此值的表(默认 5000)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--json", action="store_true", help="机器可读输出(给 18:20 运维日报用)")
    args = ap.parse_args()

    code = scan_files(CODE_ROOTS)
    llm = scan_files(LLM_ROOTS, archive_is_dead=True)
    terms = load_business_terms()
    llm_text = scan_llm_text(LLM_ROOTS)
    if args.selftest:
        print("列级消费方审计 · 反向自测")
        return selftest(code, llm, terms=terms, llm_text=llm_text)
    if selftest(code, llm, terms=terms, llm_text=llm_text):
        return 1

    from src.db.pool import db_session

    with db_session() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema='public' ORDER BY table_name, ordinal_position"
        )
        cols: dict[str, list[str]] = {}
        for r in cur.fetchall():
            cols.setdefault(r["table_name"], []).append(r["column_name"])
        cur.execute(
            "SELECT relname, n_live_tup FROM pg_stat_user_tables WHERE n_live_tup >= %(n)s",
            {"n": args.min_rows},
        )
        rows = {r["relname"]: r["n_live_tup"] for r in cur.fetchall()}

    found: dict[str, tuple[int, list[tuple[str, str]]]] = {}
    for table, cs in cols.items():
        if args.table and table != args.table:
            continue
        if table not in rows:
            continue
        # 归档 / 镜像 / 备份表:零消费方是正确状态(同 TABLES.md 的 ⚪ 档)
        if table.startswith("ifind_") or table.endswith("_bak") or "archive" in table:
            continue
        hits = [
            (c, k)
            for c in cs
            if (k := classify(c, code, llm, llm_hits=llm_files_for(c, llm, terms, llm_text)))
        ]
        if hits:
            found[table] = (rows[table], hits)

    counts = dict.fromkeys(("no_llm_reader", "schema_only", "write_only"), 0)
    for _n0, hs in found.values():
        for _c0, k in hs:
            counts[k] = counts.get(k, 0) + 1
    # 🔴 **三档的可操作性差一个量级,报告要分开说**(B2-5 · 2026-09-08):
    #   `schema_only` / `write_only` = 「**压根没人碰**」⇒ 数量小、每条都值得逐条裁;
    #   `no_llm_reader` = 「代码在用、LLM 面没提」⇒ **候选池**(开档首跑 241 列),
    #   它的正确读法是**看变化不看存量** —— 新冒出来一列,才是「建了没接通」的新鲜信号。
    #   把 241 行每天糊进运维日报 = 没人看 = `DEC-196` 的死法。
    nobody = sorted(
        f"{t}.{c}" for t, (_n, hs) in found.items() for c, k in hs if k != "no_llm_reader"
    )
    if args.json:
        import json as _json

        print(
            _json.dumps(
                {"tables_hit": len(found), "counts": counts, "nobody_carries": nobody},
                ensure_ascii=False,
            )
        )
        return 0
    print(
        f"列级消费方审计 · {len(found)} 表命中 · "
        f"no_llm_reader {counts['no_llm_reader']} 列 · "
        f"write_only {counts['write_only']} 列 · schema_only {counts['schema_only']} 列"
    )
    print("⚠️ 这是**候选清单不是缺陷清单** —— 逐条裁「给 LLM 看会不会改变判断」")
    print(
        "   · schema_only / write_only = 压根没人碰(数量小 · 逐条裁)"
        "   · no_llm_reader = 代码在用但 LLM 面没提(候选池 · **看变化不看存量**)"
    )
    for table, (n, hits) in sorted(found.items(), key=lambda kv: -len(kv[1][1])):
        body = ", ".join(f"{c}[{k[0]}]" for c, k in hits)
        print(f"{table:34s} {n:>9,}行 {len(hits):>3}列 | {body}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
