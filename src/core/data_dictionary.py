"""列字典加载器 · `config/data_dictionary.yaml` 的唯一读口(W8 · 数据层拍板 10 · DEC-250 · 2026-09-26).

## 它是什么

一张表「是事实类还是模型类 / 认证写方是谁 / 口径从哪天起 / 有没有第二家供应商对账过、对账数多少 /
应急时 tushare 许写哪些认证列 / 这一列在人话里叫什么、单位是什么」—— 这些此前分住三处
(`config/column_business_terms.yaml` 人话名 · `config/tushare_field_mapping.yaml` 的 `emergency_columns` 认证列 ·
各 DEC 正文里的对账数),W8 把它们并进 `config/data_dictionary.yaml` 一处,本模块是全部消费方的读口:

| 消费方 | 读什么 |
|---|---|
| `scripts/audit_column_consumers.py` | `column_terms()`(列名 → 中文业务词 · 解锁「LLM 面零提及」那一档)|
| `src/fetch/ifind_eod.tushare_certified_fallback` / `src/fetch/tushare_supplement.emergency_main` | `emergency_columns(table)`(DEC-231 · 应急只写认证列)|
| `scripts/gen_system_map.py`(`TABLES.md`)/ `scripts/gen_data_sources.py`(`DATA_SOURCES.md`) | `tables()` 全量印覆盖 / 认证列 / 对账数 |
| `tests/unit/test_w8_data_dictionary.py` | `validate()` 结构校验 + 对账测试指针存在 |

🔴 **列的定义不在这里复制**:列注释的单一真相是 migration 里的 `COMMENT`(PG `col_description`),生成器现读;
字典的 `columns.<col>` 只写 PG 注释里没有的东西 —— 机器可读的 `unit`、口径修正 `def`、人话名走 `column_terms`。
写两份定义 = 第二份镜像(铁律 40.3 #1)。
"""

from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path
from typing import Any

import yaml

DICT_PATH = Path(__file__).resolve().parents[2] / "config" / "data_dictionary.yaml"

#: 表的性质(DEC-230 §8.1:事实类可解耦、模型类不可;derived = 系统自算 · 不来自供应商)
KINDS = frozenset({"fact", "model", "derived"})
#: 认证写方(与 `source_vendor` 列同词)
# DEC-261(2026-10-02)加 akshare(东财接口经 AKShare · 热搜概念热度)与 eastmoney(东财 reportapi 研报 · 事实类不换源 DEC-230 §9)
# 2026-11-01 加 cninfo(巨潮 · 公告事件历史 · `#1022`)
VENDORS = frozenset({"ifind", "tushare", "system", "akshare", "eastmoney", "cninfo"})
#: 写入节奏(台账 #1121 ② · 2026-11-11):缺省 = 按表自己的历史节奏判整日缺席;`on_demand` = 只在有事时写
#:   (例 `cluster_phase_override`:研判场不同意机器读数才写)⇒ `data_vitals` 不判整日缺席。写 cadence 必须同写 `cadence_why`。
#: `monthly`(台账 #1266 / #1269 · 2026-11-23):每月一份的快照表(实控人 · 微盘代理集 · 宽基成分)⇒ `data_vitals` 不拿
#:   「近 20 个同钟点快照的最大滞后」判(那个窗比一个月短 · 窗里的最大滞后就是同一段空档前一天的滞后 ⇒ 每天「滞后 N vs 历史最大 N−1」),
#:   改判「距上一份超过 `data_vitals.MONTHLY_MAX_AGE_DAYS` 个自然日」· 也不按 45 天判休眠(月度表两个月没新的一份 = 写方停了,不是冻结)。
CADENCES = frozenset({"on_demand", "monthly"})

_CACHE: dict[str, Any] | None = None


def load() -> dict[str, Any]:
    """整份字典(带 cache · 测试用 `reset_cache()`)。文件缺失 ⇒ 抛,不静默当成空(它是读口不是可选项)。"""
    global _CACHE
    if _CACHE is None:
        _CACHE = yaml.safe_load(DICT_PATH.read_text(encoding="utf-8")) or {}
    return _CACHE


def reset_cache() -> None:
    global _CACHE
    _CACHE = None


def column_terms() -> dict[str, list[str]]:
    """列名 → 中文业务词(原 `column_business_terms.yaml` · 只收「列名 ≠ 人话」的列)。"""
    raw = load().get("column_terms") or {}
    return {str(k): [str(x) for x in (v or [])] for k, v in raw.items()}


def tables() -> dict[str, dict[str, Any]]:
    raw = load().get("tables") or {}
    return {str(k): dict(v or {}) for k, v in raw.items()}


def table_meta(table: str) -> dict[str, Any] | None:
    return tables().get(table)


def emergency_columns(table: str) -> list[str]:
    """DEC-231 认证列(与 iFinD 口径逐位一致或 ≥98.8% 对账过的列)· 没登记 ⇒ [](调用方据此拒绝应急写)。"""
    meta = table_meta(table) or {}
    em = meta.get("emergency") or {}
    return [str(c) for c in (em.get("columns") or [])]


def on_demand_tables() -> frozenset[str]:
    """`cadence: on_demand` 的表(按需写 · 没写 = 那天没有要写的事 · `data_vitals` 不判整日缺席)."""
    return frozenset(t for t, meta in tables().items() if meta.get("cadence") == "on_demand")


def monthly_tables() -> frozenset[str]:
    """`cadence: monthly` 的表(每月一份的快照 · `data_vitals` 按距上一份的自然日判缺席 · 台账 #1266 / #1269)."""
    return frozenset(t for t, meta in tables().items() if meta.get("cadence") == "monthly")


def parity_tests() -> dict[str, str]:
    """表 → 对账测试文件(相对仓库根)· 只收登记了 `parity.test` 的表。"""
    out: dict[str, str] = {}
    for t, meta in tables().items():
        p = meta.get("parity") or {}
        if p.get("test"):
            out[t] = str(p["test"])
    return out


def validate(root: Path | None = None) -> list[str]:
    """结构校验 · 返问题清单(空 = 过)。能为假:kind / vendor 枚举 · since 是日期 · parity.test 文件存在 ·
    emergency.columns 非空且不与 excluded 重叠 · column_terms 值是非空字符串列表。"""
    root = root or DICT_PATH.parents[1]
    probs: list[str] = []
    d = load()
    for k, v in (d.get("column_terms") or {}).items():
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x for x in v):
            probs.append(f"column_terms.{k}: 须为非空字符串列表")
    for t, meta in tables().items():
        kind = meta.get("kind")
        if kind not in KINDS:
            probs.append(f"tables.{t}.kind={kind!r} 不在 {sorted(KINDS)}")
        vendor = meta.get("vendor")
        if vendor not in VENDORS:
            probs.append(f"tables.{t}.vendor={vendor!r} 不在 {sorted(VENDORS)}")
        since = meta.get("since")
        try:
            if since is None or (
                not isinstance(since, _dt.date) and _dt.date.fromisoformat(str(since)) is None
            ):
                probs.append(f"tables.{t}.since 缺")
        except ValueError:
            probs.append(f"tables.{t}.since={since!r} 不是 ISO 日期")
        cad = meta.get("cadence")
        if cad is not None:
            if cad not in CADENCES:
                probs.append(f"tables.{t}.cadence={cad!r} 不在 {sorted(CADENCES)}")
            elif len(str(meta.get("cadence_why") or "").strip()) < 10:
                probs.append(
                    f"tables.{t}.cadence_why 缺(要写清「什么时候才写 / 多久一份」· ≥10 字)"
                )
        p = meta.get("parity") or {}
        if p:
            if not p.get("against"):
                probs.append(f"tables.{t}.parity.against 缺")
            tst = p.get("test")
            if tst and not (root / str(tst)).exists():
                probs.append(f"tables.{t}.parity.test 指向不存在的文件 {tst}")
            if not p.get("reading"):
                probs.append(f"tables.{t}.parity.reading 缺(对账数要写出来 · 能为假)")
        em = meta.get("emergency") or {}
        if em:
            cols = em.get("columns") or []
            if not cols:
                probs.append(f"tables.{t}.emergency.columns 为空(登记了应急就得有认证列)")
            excl = set((em.get("excluded") or {}).keys())
            if set(cols) & excl:
                probs.append(
                    f"tables.{t}.emergency 认证列与 excluded 重叠 {sorted(set(cols) & excl)}"
                )
        for c, spec in (meta.get("columns") or {}).items():
            if not isinstance(spec, dict) or not (spec.get("unit") or spec.get("def")):
                probs.append(f"tables.{t}.columns.{c}: 须写 unit 或 def(只写 PG 注释没有的)")
    path = root / "config" / "data_dictionary.yaml"
    if path.exists():
        probs.extend(duplicate_keys(path.read_text(encoding="utf-8")))
    return probs


_TABLE_RE = re.compile(r"^  ([A-Za-z_][\w]*):\s*(?:#.*)?$")
_FIELD_RE = re.compile(r"^    ([A-Za-z_][\w]*):(?:\s|$)")
_COLUMN_RE = re.compile(r"^      ([A-Za-z_][\w]*):(?:\s|$)")


def duplicate_keys(text: str) -> list[str]:
    """纯函数:`tables:` 下同名表 · 同一张表的同名字段 · 同一张表 `columns:` 下的同名列出现两次 ⇒ 一条问题(点名表 · 键 · 行号).

    🔴 2026-11-27 派工单 R2 §4:`desk_directives.columns.rotation_of` 写了两份,YAML 解析器**静默**只留后一份(前一份的定义从字典里
    消失 · 解析后的 dict 看不出来)⇒ 只能按文本行查(与规则登记表 `audit_rule_registry.check_duplicate_keys` 同一个病)。
    只看 `tables:` 段;表 = 两格缩进的键 · 表字段 = 四格 · 列 = `columns:` 之后六格(块文本 / 更深缩进不算)。
    """
    out: list[str] = []
    in_tables = False
    in_columns = False
    table: str | None = None
    tables_seen: dict[str, list[int]] = {}
    fields: dict[str, list[int]] = {}
    cols: dict[str, list[int]] = {}

    def _flush() -> None:
        for what, seen in (("字段", fields), ("列", cols)):
            for k, ns in seen.items():
                if len(ns) > 1:
                    out.append(
                        f"tables.{table} 的{what} `{k}` 出现 {len(ns)} 次(第 {' / '.join(map(str, ns))} 行)"
                        "⇒ YAML 静默只留最后一份 —— 并成一份"
                    )

    for no, ln in enumerate(text.splitlines(), 1):
        if ln and not ln[0].isspace() and not ln.startswith("#"):
            if in_tables:
                _flush()
            in_tables = ln.startswith("tables:")
            table, fields, cols, in_columns = None, {}, {}, False
            continue
        if not in_tables:
            continue
        tm = _TABLE_RE.match(ln)
        if tm:
            _flush()
            table, fields, cols, in_columns = tm.group(1), {}, {}, False
            tables_seen.setdefault(table, []).append(no)
            continue
        if table is None:
            continue
        fm = _FIELD_RE.match(ln)
        if fm:
            fields.setdefault(fm.group(1), []).append(no)
            in_columns = fm.group(1) == "columns"
            continue
        cm = _COLUMN_RE.match(ln)
        if cm and in_columns:
            cols.setdefault(cm.group(1), []).append(no)
    if in_tables:
        _flush()
    for t, ns in tables_seen.items():
        if len(ns) > 1:
            out.append(
                f"tables 下表 `{t}` 出现 {len(ns)} 次(第 {' / '.join(map(str, ns))} 行)⇒ YAML 静默只留最后一份 —— 并成一份"
            )
    return out
