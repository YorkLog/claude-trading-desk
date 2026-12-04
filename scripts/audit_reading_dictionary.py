"""读数字典检查器(重大修复 W1b · 2026-11-23)· 只读 · 零副作用 · 退出码 0 / 1.

## 治的病

执行官每笔买入要引读数、机器要核他引的数是不是事实(W0-SPEC §4 行为表三)——机器按什么核、容差多少、
缺位怎么算,全看 `config/reading_dictionary.yaml`。字典一旦登错(单位不在词表 · 缺失写法不在五值 ·
指向一个不存在的列 · 容差推不出),写口核的就是一张错表:要么把真读数拒掉,要么把错读数放过,而且两侧都不报错。

## 判据(每条都有反向自测 `--selftest`)

1. 键重复(yaml 映射写两遍 ⇒ `safe_load` 静默留后一份)
2. 单位不在单位词表(`handoff_registry.UNIT_DOMAIN`)
3. 缺失写法不在五值(或写了 `true_zero` —— 数出来是 0 写 v=0,不是缺位)
4. `source` 指向的表 / 列在迁移里找不到(`planned` 的条目跳过此核 · 源表已建好时提示可摘标)
   · `fn:<模块>.<函数>` 形式核模块文件在、函数定义在
5. 容差缺且单位推不出缺省(金额 · 比值 · 状态词 · 时刻要显式写)
6. 同义族里没有恰好一个正口
7. 单位与列字典里那一列的单位不一致(列字典登了单位才核)
8. 退役键清单 `retired_keys`(派工单 R4):退役键还在 `readings` · 顶替的不是现行键 · 缺 `dec` · `src/**` 里字符串字面量恰好
   等于退役键(卡面格名就是这样写的)

只读:迁移按源文本解析(`upgrade()` 与模块常量里的 SQL 字面量 + `op.*` 调用 · 跳过 `downgrade()`、docstring 与注释),
不连库。局限:视图的列不解析(视图只核存在);占位符拼出来的表名认不出(模块级字符串常量会代入)。
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import yaml  # noqa: E402

from src.core import reading_dictionary as rd  # noqa: E402

MIGRATIONS_DIR = _ROOT / "src" / "db" / "migrations" / "versions"

#: 列字典单位(中文词)→ 读数单位词表里可接受的单位。没有对应的(手 · 万元 · 千元 · 美元)⇒ 读数要先换算、`source` 写构建函数
DD_UNIT_TO_CELL: dict[str, frozenset[str]] = {
    "%": frozenset({"pct_0_100"}),
    "百分点": frozenset({"pct_0_100"}),
    "元": frozenset({"yuan", "price_yuan"}),
    "亿元": frozenset({"yuan_yi"}),
    "股": frozenset({"shares"}),
    "家": frozenset({"count"}),
    "倍": frozenset({"ratio"}),
    "0~1": frozenset({"pct_0_1", "quantile_0_1"}),
}

_SKIP_COL_WORDS = frozenset(
    {"CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "EXCLUDE", "LIKE", "PERIOD"}
)
_IDENT = r'"?([A-Za-z_][A-Za-z0-9_]*)"?'
_RE_CREATE_TABLE = re.compile(
    rf"\bCREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?{_IDENT}\s*\(", re.I
)
_RE_CREATE_VIEW = re.compile(
    rf"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:MATERIALIZED\s+)?VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?{_IDENT}",
    re.I,
)
_RE_DROP_VIEW = re.compile(
    rf"\bDROP\s+(?:MATERIALIZED\s+)?VIEW\s+(?:IF\s+EXISTS\s+)?(?:public\.)?{_IDENT}", re.I
)
_RE_DROP_TABLE = re.compile(r"\bDROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?([A-Za-z0-9_\",\s.]+)", re.I)
_RE_ALTER_TABLE = re.compile(
    rf"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:public\.)?{_IDENT}(.*)", re.I | re.S
)
_RE_ADD = re.compile(rf"\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?{_IDENT}", re.I)
_RE_DROP_COL = re.compile(rf"\bDROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?{_IDENT}", re.I)
_RE_RENAME_TABLE = re.compile(rf"\bRENAME\s+TO\s+{_IDENT}", re.I)
_RE_RENAME_COL = re.compile(rf"\bRENAME\s+(?:COLUMN\s+)?{_IDENT}\s+TO\s+{_IDENT}", re.I)


class Schema:
    """迁移累计出来的表 → 列集合 + 视图集合(按文件名顺序 · 文件内按源码位置).

    `words`:每张表 → 提到过它的迁移文件里出现过的全部标识符(`upgrade` 与模块常量里的字符串字面量 · 不含 downgrade /
    docstring / 注释)。精确解析认不出的列(循环里 f-string 拼的列名 · 动态列表)退到这一层「宽松命中」,检查器给提示不给红。
    """

    def __init__(self) -> None:
        self.tables: dict[str, set[str]] = {}
        self.views: set[str] = set()
        self.words: dict[str, set[str]] = {}

    def loose_has(self, t: str, c: str) -> bool:
        return c in self.words.get(t, set())

    def has_table(self, t: str) -> bool:
        return t in self.tables or t in self.views

    def has_column(self, t: str, c: str) -> bool | None:
        """True / False · 视图 ⇒ None(视图的列不解析)."""
        if t in self.tables:
            return c in self.tables[t]
        if t in self.views:
            return None
        return False

    # ── 事件 ──
    def create(self, t: str, cols: list[str]) -> None:
        self.tables[t] = set(cols)

    def add(self, t: str, c: str) -> None:
        self.tables.setdefault(t, set()).add(c)

    def drop_col(self, t: str, c: str) -> None:
        self.tables.get(t, set()).discard(c)

    def drop_table(self, t: str) -> None:
        self.tables.pop(t, None)

    def rename_col(self, t: str, a: str, b: str) -> None:
        cols = self.tables.get(t)
        if cols is not None and a in cols:
            cols.discard(a)
            cols.add(b)

    def rename_table(self, a: str, b: str) -> None:
        if a in self.tables:
            self.tables[b] = self.tables.pop(a)


def _balanced(s: str, i: int) -> str:
    """s[i] 是 '(' ⇒ 返回配对括号之间的文本."""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "(":
            depth += 1
        elif s[j] == ")":
            depth -= 1
            if depth == 0:
                return s[i + 1 : j]
    return s[i + 1 :]


def _split_top(body: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def _apply_sql(schema: Schema, sql: str) -> None:
    for stmt in sql.split(";"):
        m = _RE_CREATE_TABLE.search(stmt)
        if m:
            body = _balanced(stmt, m.end() - 1)
            cols: list[str] = []
            for part in _split_top(body):
                w = re.match(_IDENT, part)
                if not w:
                    continue
                word = w.group(1)
                if word.upper() == "LIKE":
                    src = re.match(rf"LIKE\s+(?:public\.)?{_IDENT}", part, re.I)
                    if src:
                        cols.extend(schema.tables.get(src.group(1), set()))
                    continue
                if word.upper() in _SKIP_COL_WORDS:
                    continue
                cols.append(word)
            schema.create(m.group(1), cols)
            continue
        m = _RE_CREATE_VIEW.search(stmt)
        if m:
            schema.views.add(m.group(1))
            continue
        m = _RE_DROP_VIEW.search(stmt)
        if m:
            schema.views.discard(m.group(1))
            continue
        m = _RE_DROP_TABLE.search(stmt)
        if m:
            for t in re.split(r"\s*,\s*", m.group(1)):
                t = t.strip().strip('"').split()[0] if t.strip() else ""
                t = t.removeprefix("public.")
                if t and t.upper() != "CASCADE":
                    schema.drop_table(t)
            continue
        m = _RE_ALTER_TABLE.search(stmt)
        if m:
            t, rest = m.group(1), m.group(2)
            rt = _RE_RENAME_TABLE.search(rest)
            if rt:
                schema.rename_table(t, rt.group(1))
                continue
            for a in _RE_ADD.finditer(rest):
                if a.group(1).upper() not in _SKIP_COL_WORDS:
                    schema.add(t, a.group(1))
            for d in _RE_DROP_COL.finditer(rest):
                if d.group(1).upper() not in _SKIP_COL_WORDS | {"DEFAULT", "NOT"}:
                    schema.drop_col(t, d.group(1))
            for r in _RE_RENAME_COL.finditer(rest):
                schema.rename_col(t, r.group(1), r.group(2))


def _render(node: ast.AST, env: Mapping[str, Any]) -> str | None:
    """字符串字面量 / f-string / 名字 → 文本(f-string 的占位按 env 代入 · 认不出的占位写 NULL)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        v = env.get(node.id)
        return v if isinstance(v, str) else None
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                out.append(v.value)
            elif isinstance(v, ast.FormattedValue):
                inner = v.value
                got = env.get(inner.id) if isinstance(inner, ast.Name) else None
                out.append(str(got) if isinstance(got, str | int) else "NULL")
        return "".join(out)
    return None


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            body = n.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                ids.add(id(body[0].value))
    return ids


def _op_call(node: ast.Call) -> str | None:
    f = node.func
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "op":
        return f.attr
    return None


def _is_sa_column(n: ast.AST) -> bool:
    if not isinstance(n, ast.Call) or not n.args:
        return False
    f = n.func
    name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
    return name == "Column"


def _literal(node: ast.AST, consts_nodes: Mapping[str, ast.AST]) -> Any:
    if isinstance(node, ast.Name) and node.id in consts_nodes:
        node = consts_nodes[node.id]
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None


def _bind(target: ast.AST, value: Any) -> dict[str, Any] | None:
    if isinstance(target, ast.Name):
        return {target.id: value}
    if isinstance(target, ast.Tuple) and isinstance(value, tuple | list):
        if len(target.elts) != len(value):
            return None
        out: dict[str, Any] = {}
        for t, v in zip(target.elts, value, strict=True):
            b = _bind(t, v)
            if b is None:
                return None
            out.update(b)
        return out
    return None


def _loop_envs(
    tree: ast.AST, consts_nodes: Mapping[str, ast.AST]
) -> dict[int, list[dict[str, Any]]]:
    """节点 id → 它所在的 for 循环(字面量可迭代)展开出的绑定组(嵌套取积)· 不在循环里的节点不进表."""
    envs: dict[int, list[dict[str, Any]]] = {}

    def visit(node: ast.AST, cur: list[dict[str, Any]]) -> None:
        if isinstance(node, ast.For):
            it = _literal(node.iter, consts_nodes)
            nxt = cur
            if isinstance(it, list | tuple):
                binds = [b for b in (_bind(node.target, v) for v in it) if b is not None]
                if binds:
                    nxt = [{**e, **b} for e in (cur or [{}]) for b in binds]
            for b in node.body:
                for x in ast.walk(b):
                    envs[id(x)] = nxt
                visit(b, nxt)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, cur)

    visit(tree, [])
    return envs


def _module_consts(tree: ast.Module) -> tuple[dict[str, str], dict[str, ast.AST]]:
    consts: dict[str, str] = {}
    nodes: dict[str, ast.AST] = {}
    for n in tree.body:
        tgt, val = None, None
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            tgt, val = n.targets[0].id, n.value
        elif (
            isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None
        ):
            tgt, val = n.target.id, n.value
        if tgt and val is not None:
            nodes[tgt] = val
            s = _render(val, {})
            if s is not None:
                consts[tgt] = s
    return consts, nodes


class _Migration:
    """一份迁移的解析上下文:模块常量 · 循环展开 · 列表变量装了哪些列."""

    def __init__(self, tree: ast.Module) -> None:
        self.tree = tree
        self.consts, self.consts_nodes = _module_consts(tree)
        self.skip: set[int] = _docstring_nodes(tree)
        for n in tree.body:
            if isinstance(n, ast.FunctionDef) and n.name == "downgrade":
                self.skip.update(id(x) for x in ast.walk(n))
        self.loops = _loop_envs(tree, self.consts_nodes)
        self.funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        self.list_cols: dict[str, list[str]] = {}
        self._collect_lists()

    def texts(self, node: ast.AST) -> list[str]:
        out = []
        for env in self.loops.get(id(node)) or [{}]:
            s = _render(node, {**self.consts, **env})
            if s is not None:
                out.append(s)
        return out

    def arg_strs(self, call: ast.Call, i: int) -> list[str]:
        return self.texts(call.args[i]) if len(call.args) > i else []

    def cols_in_fn(self, fn: ast.FunctionDef) -> list[str]:
        out = []
        for x in ast.walk(fn):
            if _is_sa_column(x):
                a0 = x.args[0]  # type: ignore[attr-defined]
                if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                    out.append(a0.value)
        return out

    def cols_in(self, node: ast.AST) -> list[str]:
        """一个表达式里装进去的列名:`sa.Column("x")` · 本地帮手 `_num("x", …)`(函数体里造 Column 的)."""
        out: list[str] = []
        for x in ast.walk(node):
            if _is_sa_column(x):
                out.extend(self.arg_strs(x, 0))  # type: ignore[arg-type]
            elif (
                isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in self.funcs
            ):
                fn = self.funcs[x.func.id]
                if not any(_is_sa_column(y) for y in ast.walk(fn)):
                    continue
                first = self.arg_strs(x, 0)
                if first and all(re.fullmatch(r"[a-z_][a-z0-9_]*", f) for f in first):
                    out.extend(first)
                else:
                    out.extend(self.cols_in_fn(fn))
        return out

    def _collect_lists(self) -> None:
        for x in ast.walk(self.tree):
            if id(x) in self.skip:
                continue
            if isinstance(x, ast.Assign | ast.AnnAssign):
                tg = x.targets[0] if isinstance(x, ast.Assign) else x.target
                if isinstance(tg, ast.Name) and x.value is not None:
                    self.list_cols.setdefault(tg.id, []).extend(self.cols_in(x.value))
            elif isinstance(x, ast.AugAssign) and isinstance(x.target, ast.Name):
                self.list_cols.setdefault(x.target.id, []).extend(self.cols_in(x.value))
            elif (
                isinstance(x, ast.Call)
                and isinstance(x.func, ast.Attribute)
                and x.func.attr in ("append", "extend")
                and isinstance(x.func.value, ast.Name)
            ):
                self.list_cols.setdefault(x.func.value.id, []).extend(self.cols_in(x))

    def call_cols(self, args: list[ast.expr]) -> list[str]:
        out: list[str] = []
        for a in args:
            if isinstance(a, ast.Starred):
                v = a.value
                if isinstance(v, ast.Name):
                    out.extend(self.list_cols.get(v.id, []))
                elif (
                    isinstance(v, ast.Call)
                    and isinstance(v.func, ast.Name)
                    and v.func.id in self.funcs
                ):
                    out.extend(self.cols_in_fn(self.funcs[v.func.id]))
            else:
                out.extend(self.cols_in(a))
        return out


def apply_migration_source(schema: Schema, text: str) -> None:
    """一份迁移源文本的效果并进 schema(跳过 downgrade · docstring · 注释)."""
    tree = ast.parse(text)
    mg = _Migration(tree)
    events: list[tuple[int, int, int, Any]] = []
    seen_str: set[int] = set()
    words: set[str] = set()
    for n in ast.walk(tree):
        if id(n) in mg.skip:
            continue
        if isinstance(n, ast.Call):
            op = _op_call(n)
            if op:
                events.append((n.lineno, n.col_offset, 0, ("op", op, n)))
        if isinstance(n, ast.JoinedStr):
            for v in n.values:
                seen_str.add(id(v))
            for s in mg.texts(n):
                events.append((n.lineno, n.col_offset, 1, ("sql", s)))
                words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", s))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in seen_str:
            for s in mg.texts(n):
                events.append((n.lineno, n.col_offset, 1, ("sql", s)))
                words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", s))
    for *_, ev in sorted(events, key=lambda e: (e[0], e[1], e[2])):
        if ev[0] == "sql":
            if re.search(r"\b(CREATE|ALTER|DROP)\b", ev[1], re.I):
                _apply_sql(schema, ev[1])
            continue
        _, op, call = ev
        if op == "create_table":
            for t in mg.arg_strs(call, 0):
                schema.create(t, mg.call_cols(call.args[1:]))
        elif op == "add_column":
            for t in mg.arg_strs(call, 0):
                for c in mg.call_cols(call.args[1:]):
                    schema.add(t, c)
        elif op == "drop_column":
            for t in mg.arg_strs(call, 0):
                for c in mg.arg_strs(call, 1):
                    schema.drop_col(t, c)
        elif op == "alter_column":
            new = next((mg.texts(k.value) for k in call.keywords if k.arg == "new_column_name"), [])
            for t in mg.arg_strs(call, 0):
                for c in mg.arg_strs(call, 1):
                    for nw in new:
                        schema.rename_col(t, c, nw)
        elif op == "drop_table":
            for t in mg.arg_strs(call, 0):
                schema.drop_table(t)
        elif op == "rename_table":
            for a in mg.arg_strs(call, 0):
                for b in mg.arg_strs(call, 1):
                    schema.rename_table(a, b)
    words.update(c for cs in mg.list_cols.values() for c in cs)
    for t in set(schema.tables) | schema.views:
        if t in words:
            schema.words.setdefault(t, set()).update(words)


def build_schema(mig_dir: Path = MIGRATIONS_DIR) -> Schema:
    schema = Schema()
    for p in sorted(mig_dir.glob("*.py")):
        if p.name.startswith("_"):
            continue
        apply_migration_source(schema, p.read_text(encoding="utf-8"))
    return schema


# ── 源核 ──

_RE_FN = re.compile(r"^fn:((?:[a-z_][a-z0-9_]*\.)+)([A-Za-z_][A-Za-z0-9_]*)$")
_RE_COL = re.compile(r"^([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)((?:->(?:(?!->)\S)+)*)$")


#: 🔴 全盘复盘 12-03(批 1 路 A · D1):写口另有取真值办法的出处(与 `src/db/cited_readings.EXTRA_SOURCES` 同三项)—— 路径用点分
#:   (`market_mainline_degree.widest.width` · jsonb 键)· `market_multiweek` 不是表(函数读数 `mainline_degree.multiweek` · 键 = 去掉 `market.` 的读数键)⇒ 不核迁移
_RE_EXTRA = re.compile(
    r"^(market_mainline_degree|holding_basket_daily|market_multiweek)\.([a-z_][a-z0-9_]*)((?:\.[a-z0-9_]+)*)$"
)


def parse_source(src: str) -> dict[str, Any]:
    s = src.strip()
    m = _RE_FN.match(s)
    if m:
        return {"kind": "fn", "module": m.group(1).rstrip("."), "func": m.group(2)}
    m = _RE_EXTRA.match(s)
    if m:
        if m.group(1) == "market_multiweek":
            return {"kind": "virtual", "table": m.group(1), "column": m.group(2)}
        return {
            "kind": "col",
            "table": m.group(1),
            "column": m.group(2),
            "path": [x for x in m.group(3).split(".") if x],
        }
    m = _RE_COL.match(s)
    if m:
        return {
            "kind": "col",
            "table": m.group(1),
            "column": m.group(2),
            "path": [x for x in m.group(3).split("->") if x],
        }
    return {"kind": "bad"}


def _fn_defined(root: Path, module: str, func: str) -> tuple[bool, str]:
    p = root.joinpath(*module.split(".")).with_suffix(".py")
    if not p.exists():
        return False, f"模块文件 {p.relative_to(root).as_posix()} 不存在"
    tree = ast.parse(p.read_text(encoding="utf-8"))
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == func:
            return True, ""
    return False, f"{module} 里没有函数 {func}"


def check(
    data: Mapping[str, Any],
    schema: Schema,
    dd_tables: Mapping[str, Mapping[str, Any]],
    *,
    root: Path = _ROOT,
) -> tuple[list[str], list[str]]:
    """返回 (问题, 提示)。问题非空 ⇒ 红."""
    shape = rd.shape_problems(data)
    if shape:
        return shape, []  # 🔴 回修 7 ③:形状错点名后就停(不崩)
    probs = list(rd.validate(data))
    hints: list[str] = []
    for k, e in rd.readings(data).items():
        src = e.get("source")
        if not isinstance(src, str):
            continue
        ps = parse_source(src)
        planned = e.get("planned")
        if ps["kind"] == "bad":
            probs.append(
                f"readings.{k}.source={src!r} 认不出(写 表.列 · 表.列->json键 · 或 fn:<模块>.<函数>)"
            )
            continue
        if ps["kind"] == "virtual":
            # 函数读数(无表 · 写口 cited_readings.extra_truth 现算)⇒ 键名要在出数的函数里真出现(批 1 评审建议 3:拼错的键不许放过)
            src_mw = (root / "src" / "analytics" / "mainline_degree.py").read_text(encoding="utf-8")
            col = str(ps.get("column") or "")
            if f'"{col}"' not in src_mw and f'"market.{col}"' not in src_mw:
                probs.append(
                    f"readings.{k}.source={src!r}:`{col}` 不在 `mainline_degree.multiweek` 出的键里"
                    "(MULTIWEEK_DIM_KEYS 或字面键)"
                )
            continue
        if ps["kind"] == "fn":
            ok, why = _fn_defined(root, ps["module"], ps["func"])
            if planned:
                if ok:
                    hints.append(
                        f"readings.{k}: 源函数 {ps['module']}.{ps['func']} 已在 ⇒ planned 标可摘({planned})"
                    )
            elif not ok:
                probs.append(f"readings.{k}.source={src!r}:{why}")
            continue
        t, c = ps["table"], ps["column"]
        # 🔴 回修 7 ②:planned 的表还没建 ⇒ 不核;表**已建** ⇒ 列与单位照核(红),并提示该摘 planned 标
        tag = ""
        if planned:
            if not schema.has_table(t):
                continue
            tag = f"(表已建 · 该摘 planned 标「{planned}」)"
            hints.append(f"readings.{k}: 源表 {t} 已在迁移里 ⇒ 该摘 planned 标({planned})")
        if not schema.has_table(t):
            probs.append(f"readings.{k}.source: 表 {t} 在迁移里找不到(还没建就写 planned)")
            continue
        hc = schema.has_column(t, c)
        if hc is False:
            if schema.loose_has(t, c):
                hints.append(
                    f"readings.{k}.source: 列 {t}.{c} 精确解析认不出、宽松命中(循环 / 动态拼的列名)· 当作在"
                )
            else:
                probs.append(f"readings.{k}.source: 列 {t}.{c} 在迁移里找不到{tag}")
                continue
        if ps["path"]:
            continue  # JSONB 键:列字典没有这一层 · 单位不核
        dd_unit = ((dd_tables.get(t) or {}).get("columns") or {}).get(c, {})
        dd_unit = dd_unit.get("unit") if isinstance(dd_unit, Mapping) else None
        if dd_unit is None:
            continue
        ok_units = DD_UNIT_TO_CELL.get(str(dd_unit))
        if ok_units is None:
            probs.append(
                f"readings.{k}: 列字典里 {t}.{c} 的单位是 {dd_unit!r} · 读数词表里没有对应 ⇒ 先换算、source 写构建函数{tag}"
            )
        elif e.get("unit") not in ok_units:
            probs.append(
                f"readings.{k}.unit={e.get('unit')!r} 与列字典 {t}.{c} 的单位 {dd_unit!r} 不一致(应为 {sorted(ok_units)} 之一){tag}"
            )
    return probs, hints


def check_retired_keys(data: Mapping[str, Any], root: Path = _ROOT) -> list[str]:
    """退役键清单 `retired_keys`(派工单 R4 · 照规则登记表「退役说法」的思路):{键: {replaced_by, dec, why}}.

    红:退役键还在 `readings` 里 · `replaced_by` 不是现行读数键 · 没写 `dec` · `src/**` 里有字符串字面量**恰好等于**退役键
    (卡面格名 / 读数键就是这样写的 · 说明文字里提到它不算 —— 那是一长句,不等于键本身)。
    """
    raw = data.get("retired_keys")
    if raw is None:
        return []
    if not isinstance(raw, Mapping):
        return [f"retired_keys 须为映射(键 → {{replaced_by, dec, why}})· 收到 {type(raw).__name__}"]
    live = rd.readings(data)
    probs: list[str] = []
    for k, v in raw.items():
        v = v if isinstance(v, Mapping) else {}
        if k in live:
            probs.append(f"retired_keys.{k} 已退役却仍在 readings 里(删条目,或撤退役)")
        rb = v.get("replaced_by")
        if rb and rb not in live:
            probs.append(f"retired_keys.{k}.replaced_by={rb!r} 不是现行读数键")
        if not str(v.get("dec") or "").strip():
            probs.append(f"retired_keys.{k} 缺 dec(哪条决策退的)")
    if not raw:
        return probs
    for p in sorted((root / "src").rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, OSError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in raw:
                rb = (raw.get(node.value) or {}).get("replaced_by")
                probs.append(
                    f"{p.relative_to(root).as_posix()}:{node.lineno} 卡面格名 / 读数键用了退役键 `{node.value}`"
                    f"(已由 `{rb}` 顶替)"
                )
    return probs


def run(path: Path | None = None) -> tuple[list[str], list[str], dict[str, Any]]:
    from src.core import data_dictionary as dd

    try:
        data = rd.load(path or rd.DICT_PATH)
    except rd.ReadingDictionaryError as e:
        return [str(e)], [], {}
    except yaml.YAMLError as e:
        return [f"读数字典 yaml 读不成:{str(e)[:300]}"], [], {}
    probs, hints = check(data, build_schema(), dd.tables())
    probs += check_retired_keys(data)
    rs = rd.readings(data)
    stats = {
        "readings": len(rs),
        "planned": sum(1 for e in rs.values() if e.get("planned")),
        "families": len(rd.families(data)),
        "by_prefix": {p: sum(1 for k in rs if k.startswith(p + ".")) for p in rd.KEY_PREFIXES},
    }
    return probs, hints, stats


# ── 反向自测 ──

_GOOD_ENTRY = """
    name: 封板家数
    answers: 这条线此刻有几家封着涨停
    changes: 线还在不在强 · 决定买不买这条线
    source: {source}
    unit: {unit}
    denominator: none
    as_of_rule: 那一拍
    missing_rule: {{values: [{missing}], when: 涨停池快照缺或过期}}
    sample_unit: line_day
    fresh_minutes: 10
    emergency: "yes"
    tolerance: {tolerance}
    cannot_judge: 不能判龙头强不强
    basis: W0-SPEC §1.4
    synonym_family: {family}
"""


def _doc(entries: dict[str, dict[str, str]], families: str = "") -> str:
    out = ["readings:"]
    for k, kw in entries.items():
        fill = {
            "source": "t_demo.n_sealed",
            "unit": "count",
            "missing": "not_collected",
            "tolerance": "null",
            "family": "null",
            **kw,
        }
        out.append(f"  {k}:" + _GOOD_ENTRY.format(**fill).rstrip())
    if families:
        out.append("synonym_families:" + families)
    return "\n".join(out) + "\n"


_FAM_OK = """
  demo:
    question: 放没放量
    canonical: line.a
    canonical_why: 分母是自己的同时刻
    members:
      - {name: 甲, key: line.a, defined_at: x.py:1, unit: count, denominator: none, canonical: true}
      - {name: 乙, defined_at: y.py:2, unit: ratio, denominator: 20 日均量, canonical: false, differs: 分母不同}
"""
_FAM_NO_CANON = _FAM_OK.replace("canonical: true", "canonical: false, differs: 无")
_FAM_TWO_CANON = _FAM_OK.replace("canonical: false, differs: 分母不同", "canonical: true")


def _selftest() -> None:
    schema = Schema()
    apply_migration_source(
        schema,
        "from alembic import op\n\n\ndef upgrade():\n"
        '    op.execute("CREATE TABLE t_demo (trade_date date, n_sealed int, amt numeric, lots int, PRIMARY KEY (trade_date))")\n'
        '    op.execute("ALTER TABLE t_demo ADD COLUMN IF NOT EXISTS ratio numeric, ADD COLUMN gone int")\n'
        '    op.execute("ALTER TABLE t_demo DROP COLUMN IF EXISTS gone")\n'
        "    # ALTER TABLE t_demo ADD COLUMN in_comment int\n"
        '    for c, typ in (("loop_a", "int"), ("loop_b", "text")):\n'
        '        op.execute(f"ALTER TABLE t_demo ADD COLUMN {c} {typ}")\n\n\n'
        'def downgrade():\n    op.execute("ALTER TABLE t_demo ADD COLUMN in_downgrade int")\n',
    )
    assert schema.has_column("t_demo", "loop_b") is True, "for 循环里 f-string 拼的列名没展开"
    assert schema.has_column("t_demo", "n_sealed") is True
    assert schema.has_column("t_demo", "ratio") is True
    assert schema.has_column("t_demo", "gone") is False, "DROP COLUMN 没生效"
    assert schema.has_column("t_demo", "in_comment") is False, "注释里的 DDL 被当真"
    assert schema.has_column("t_demo", "in_downgrade") is False, "downgrade 里的 DDL 被当真"
    dd_tables = {"t_demo": {"columns": {"n_sealed": {"unit": "家"}, "lots": {"unit": "手"}}}}

    def red(text: str, needle: str, label: str) -> None:
        try:
            data = rd.parse(text)
        except rd.ReadingDictionaryError as e:
            assert needle in str(e), f"[{label}] 抛了但不是预期:{e}"
            return
        probs, _ = check(data, schema, dd_tables)
        assert any(needle in p for p in probs), f"[{label}] 没抓住:{probs}"

    good = _doc({"line.a": {"family": "demo"}, "line.b": {}}, _FAM_OK)
    probs, _ = check(rd.parse(good), schema, dd_tables)
    assert probs == [], f"合法字典被判红:{probs}"

    dup = good.replace("  line.b:", "  line.a:", 1)
    red(dup, "重复键", "键重复")
    red(_doc({"line.a": {"unit": "家"}}), "不在单位词表", "单位不在词表")
    red(_doc({"line.a": {"missing": "nodata"}}), "不在缺失语义五值", "缺失写法不在五值")
    red(_doc({"line.a": {"missing": "true_zero"}}), "true_zero", "缺失写了 true_zero")
    red(_doc({"line.a": {"source": "t_demo.no_such"}}), "在迁移里找不到", "列找不到")
    red(_doc({"line.a": {"source": "t_ghost.n_sealed"}}), "在迁移里找不到", "表找不到")
    red(
        _doc({"line.a": {"source": "fn:src.core.reading_dictionary.no_such_fn"}}),
        "没有函数",
        "函数找不到",
    )
    red(_doc({"line.a": {"source": "t_demo.amt", "unit": "ratio"}}), "推不出缺省", "容差推不出")
    red(_doc({"line.a": {"family": "demo"}}, _FAM_NO_CANON), "正口须恰有一个", "族无正口")
    red(_doc({"line.a": {"family": "demo"}}, _FAM_TWO_CANON), "正口须恰有一个", "族两个正口")
    red(_doc({"line.a": {"unit": "pct_0_100"}}), "不一致", "单位与列字典不一致")
    red(
        _doc({"line.a": {"source": "t_demo.lots", "unit": "count"}}), "没有对应", "列字典单位无对应"
    )
    # planned 条目跳过迁移核、但不跳过其它核
    planned = _doc({"line.a": {"source": "t_future.x"}}).replace(
        "basis: W0-SPEC §1.4", "basis: W0-SPEC §1.4\n    planned: W2 · W0-SPEC §1.4"
    )
    probs, _ = check(rd.parse(planned), schema, dd_tables)
    assert probs == [], f"planned 条目被迁移核判红:{probs}"
    # 一张空字典不许绿
    probs, _ = check(rd.parse("readings: {}\n"), schema, dd_tables)
    assert any("readings 为空" in p for p in probs), "空字典没报"
    # 回修 7 ①:容差量级与单位值域不配(pct_0_1 配 abs 0.5 = 50 个百分点)
    red(
        _doc(
            {
                "line.a": {
                    "unit": "pct_0_1",
                    "source": "t_demo.ratio",
                    "tolerance": "{kind: abs, value: 0.5}",
                }
            }
        ),
        "量级不配",
        "容差量级不配",
    )
    red(_doc({"line.a": {"tolerance": "{kind: presence}"}}), "只配 n/a", "数值格用 presence")
    # 回修 7 ②:planned 的表已建 ⇒ 列 / 单位照核
    built_wrong = _doc({"line.a": {"source": "t_demo.n_sealled"}}).replace(
        "basis: W0-SPEC §1.4", "basis: W0-SPEC §1.4\n    planned: W2 · W0-SPEC §1.4"
    )
    red(built_wrong, "该摘 planned", "planned 表已建而列不在")
    built_unit = _doc({"line.a": {"unit": "pct_0_100"}}).replace(
        "basis: W0-SPEC §1.4", "basis: W0-SPEC §1.4\n    planned: W2 · W0-SPEC §1.4"
    )
    red(built_unit, "该摘 planned", "planned 表已建而单位不一致")
    # 回修 7 ③:形状错 ⇒ 红并点名,不崩
    red("readings:\n  - a\n", "readings 须为映射", "readings 是列表")
    red("readings:\n  line.a: 一句话\n", "readings.line.a 须为映射", "条目是字符串")
    red("meta: {v: 1}\n", "缺顶层键 readings", "缺 readings")

    # 派工单 R4 · 退役键清单(反向):退役键还在 readings · 顶替的不是现行键 · 缺 dec · 源码字面量用了退役键 ⇒ 红;合法 ⇒ 不红
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        tr = Path(td)
        (tr / "src").mkdir()
        (tr / "src" / "card.py").write_text(
            'CELLS = ["line.a", "line.old"]\nNOTE = "line.old 已退役 · 见字典"\n', encoding="utf-8"
        )
        base = rd.parse(good)
        ok_doc = {
            **base,
            "retired_keys": {
                "line.gone": {"replaced_by": "line.a", "dec": "DEC-341", "why": "演示"}
            },
        }
        assert check_retired_keys(ok_doc, tr) == [], "合法退役键被判红"
        bad_doc = {
            **base,
            "retired_keys": {
                "line.a": {"replaced_by": "line.b", "dec": "DEC-341"},
                "line.old": {"replaced_by": "line.zz", "dec": ""},
            },
        }
        rp = check_retired_keys(bad_doc, tr)
        need = ("仍在 readings", "不是现行读数键", "缺 dec", "card.py:1 卡面格名")
        assert all(any(n in p for p in rp) for n in need), f"退役键四类没抓全:{rp}"
        assert not any("card.py:2" in p for p in rp), f"说明文字里提到退役键被误判:{rp}"

    # 真仓探针:迁移解析器在真迁移上不是恒空、DROP / RENAME 生效
    real = build_schema()
    assert real.has_column("env_gear_daily", "machine_gear") is True, (
        "真迁移解析不出 env_gear_daily"
    )
    assert real.has_column("daily_quotes", "pe_static") is True, "op.alter_column 改名没跟上"
    assert real.has_column("market_game_state_daily", "risk_budget_factor") is False, (
        "0326 DROP COLUMN 没生效"
    )
    assert not real.has_table("daily_analogy"), "0328 DROP TABLE 没生效"
    assert len(real.tables) > 150, f"真迁移只解析出 {len(real.tables)} 张表 ⇒ 解析器坏了"
    print(
        "[selftest] OK · 七类红 + 容差量级 / planned 表已建 / 形状错 各例抓得住 · 合法 / planned 未建不红 · 空字典自报 · 真迁移解析 "
        f"{len(real.tables)} 张表(DROP / RENAME 生效)"
    )


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        _selftest()
        return 0
    probs, hints, stats = run()
    if "--json" in argv:
        print(
            json.dumps(
                {"problems": probs, "hints": hints, "stats": stats}, ensure_ascii=False, indent=2
            )
        )
        return 1 if probs else 0
    for h in hints:
        print(f"[hint] {h}")
    for p in probs:
        print(f"[red] {p}")
    print(
        f"读数字典 {stats.get('readings', 0)} 条(planned {stats.get('planned', 0)})· 同义族 {stats.get('families', 0)} · "
        f"按对象 {stats.get('by_prefix', {})} · 问题 {len(probs)} · 提示 {len(hints)}"
    )
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
