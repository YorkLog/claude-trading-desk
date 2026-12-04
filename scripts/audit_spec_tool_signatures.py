"""spec / INSTRUCTIONS 里写的 `tool(param=value)` 调用句 × MCP 真实签名对账(只读 · 零副作用)

## 它治什么(台账 #570 / #621 / #631 / #634 的共同根因 · 2026-09-16)

四条登记的形状完全一样:**spec 教 LLM 调一个工具、传一个参数、给一个枚举值,而真实 pydantic / 签名里
没有那个东西** —— `action='reduce_50'`(真 enum 无)· `challenge_stance={pre,post}`(真签名无此字段)·
`days_back=1`(参数在,语义不是「上一交易日」)。每一处都要等一个沙箱席位**撞上写口拒收**才被登记,
而登记进来时已经是「昨晚那一庭少了一条决策」。

🔴 **为什么必须有机器面**(铁律 43.2):`audit_spec_dead_refs` 判「工具**死没死**」,
`audit_spec_mechanism_claims` 判「承诺的**动作**发不发生」,`ship_closeout_check` ⑦ 判「写口**新增必填**时
spec 同批动没动」—— 三个都判不出「工具活着、动作也在,但 **spec 写的参数名 / 枚举值** 与签名对不上」。
这一层此前只住在 LLM 撞墙之后的 `root_cause` 里。

## 判据(锚在 MCP server 进程里真实暴露的 JSON schema,不锚在文档)

| 类 | 形态 | 真相源 |
|---|---|---|
| `tool_missing` | `get_active_direction(…)` —— 工具族前缀的名字 + 括号,但本仓 17 server 没有它 | `BUILDERS` 逐个 build server,`_tool_manager.list_tools()` |
| `param_missing` | `record_decision(challenge_stance=…)` —— 工具在,参数名不在 `parameters.properties` | 同上(tool.parameters = 客户端真看到的 schema) |
| `enum_invalid` | `record_decision(action='reduce_50')` —— 参数在,值不在枚举里 | schema `enum` / `anyOf[…enum…]`;**签名标 `str` 时**从同模块 pydantic `*Input` 模型的 `Literal` 补(`record_decision` 的 `action` / `data_source` 正是这一类:客户端 schema 只看到 `str`,枚举只活在 `DecisionInput` 里 —— 这就是 #570 的机理) |

⚠️ 三条刻意的取舍(写出来是为了别被当成缺陷):
1. **只判「像调用句」的形态**:`name(key=value, …)` 单行、括号平衡。散文里的「传 trim + target_position_pct」
   这类不判(那属于人读那一半)。
2. **占位值不判枚举**:`<夜庭 id>` / `…` / `<slot>` / `[…]` 是模板不是值;`'a' / 'b'` 两个都判。
3. **外部 server 一律跳过**(`mcp__akshare-one-mcp__*` 注册在沙箱侧,本仓看不见 · 与 `audit_spec_dead_refs` 同一取舍),
   结尾如实报跳过条数;带退役标记 ±2 行窗口内的调用句不报(那一行是修复不是缺陷 · 铁律 38⑥)。

自检 `--selftest` 双半:正向注入三类各一条必须全中;反向一条合法调用句 + 一条带退役标记的坏调用句一条都不许报。
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: 扫描面 = LLM 真读的三层规则文本(与 `gen_system_map.scan_llm` 的 L1 / L2 同源)
SPEC_DIRS: tuple[Path, ...] = (ROOT / "cowork-projects-source",)
#: 归档区不扫(那里放的就是已退役对象的原文)
_SKIP_PARTS = ("_retired", "_archive", "_v1_singles", "__pycache__")

#: 本仓工具的命名族 —— 只有这些前缀的「名字 + 括号」在工具不存在时才报 `tool_missing`
_TOOL_NAME_PREFIXES = (
    "get_",
    "query_",
    "record_",
    "manage_",
    "list_",
    "upsert_",
    "review_",
    "consume_",
    "mark_",
    "append_",
    "update_",
    "set_",
    "void_",
    "download_",
    "search_",
    "classify_",
)
_RE_CALL_HEAD = re.compile(r"(?<![\w.])(?:mcp__([a-z0-9-]+)__)?([a-z][a-z0-9_]{2,})\(")
#: 带退役 / 否定标记的行 = 在教人别用(与 `audit_spec_dead_refs._RE_RETIRED_MARK` 同一不变量)
_RE_RETIRED_MARK = re.compile(
    r"(⛔|已退役|退役|~~|已删|没有叫|没有 `|不存在|订正|原写|不再|已停|停用|不是 MCP)"
)
_RETIRED_CTX_WINDOW = 2
_RE_PLACEHOLDER = re.compile(r"^[<\[{…]|…|\.\.\.|^N$|^n$")
_RE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class ToolSig:
    name: str
    server: str
    params: dict[str, set[str] | None] = field(default_factory=dict)  # param -> enum set | None
    enum_source: dict[str, str] = field(default_factory=dict)


@dataclass
class Drift:
    kind: str
    file: str
    line: int
    tool: str
    detail: str


# ─────────────────────────────────────────────────────────────────────────────
# 真相源:MCP server 进程真实暴露的 schema(+ pydantic Literal 补枚举)
# ─────────────────────────────────────────────────────────────────────────────


def _load_builders() -> list[tuple[str, str]]:
    """复用 `scripts/gen_system_map.BUILDERS`(唯一清单 · 不抄第二份)."""
    p = ROOT / "scripts" / "gen_system_map.py"
    spec = importlib.util.spec_from_file_location("_gen_system_map_for_sig", p)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return list(mod.BUILDERS)


def _enum_of(prop: dict[str, Any]) -> set[str] | None:
    if "enum" in prop:
        return {str(x) for x in prop["enum"]}
    for alt in prop.get("anyOf", []) or []:
        if "enum" in alt:
            return {str(x) for x in alt["enum"]}
    return None


#: pydantic 模型要「像这个工具的输入模型」才拿它补枚举:字段覆盖工具参数 ≥ 这个比例
_MODEL_COVERAGE_MIN = 0.5


def _pydantic_models(mod: Any) -> list[tuple[str, dict[str, set[str] | None]]]:
    """同模块所有 pydantic `BaseModel` 子类 → [(模型名, {field: enum|None})].

    🔴 为什么要这一层:`record_decision` 的函数签名把 `action` / `data_source` 标成 `str`,
    客户端 JSON schema 里**没有 enum** —— 枚举只在 `DecisionInput` 的 `Literal` 里。
    只看 tool.parameters 会把 `action='reduce_50'` 判成合法,而那正是 #570 撞的墙。
    """
    from pydantic import BaseModel

    out: list[tuple[str, dict[str, set[str] | None]]] = []
    for attr in dir(mod):
        obj = getattr(mod, attr, None)
        if not (isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel):
            continue
        try:
            schema = obj.model_json_schema()
        except Exception:  # noqa: BLE001 · 模型带不可序列化字段时跳过(不假红)
            continue
        fields: dict[str, set[str] | None] = {}
        for fname, prop in (schema.get("properties") or {}).items():
            en = _enum_of(prop)
            if en is None and "$ref" in prop:
                ref = prop["$ref"].rsplit("/", 1)[-1]
                en = _enum_of((schema.get("$defs") or {}).get(ref, {}))
            fields[fname] = en
        out.append((obj.__name__, fields))
    return out


def _model_enums_for_tool(
    models: list[tuple[str, dict[str, set[str] | None]]], tool_params: set[str]
) -> dict[str, tuple[set[str], str]]:
    """只从**覆盖该工具参数 ≥ 50%** 的模型补枚举 —— 同名不同物要当场分开(铁律 36.4 #4).

    首跑实证:`review_trade_plan(action='tighten')` 被 `DecisionInput.action` 的枚举判红 6 处,
    而两个 `action` 是两套词表(预案动作 vs 决策动作)。按模块粗并会造常态红 = 没有检查器。
    """
    out: dict[str, tuple[set[str], str]] = {}
    if not tool_params:
        return out
    for mname, fields in models:
        cover = len(set(fields) & tool_params) / len(tool_params)
        if cover < _MODEL_COVERAGE_MIN:
            continue
        for fname, en in fields.items():
            if en is None or fname not in tool_params:
                continue
            out[fname] = (
                (out[fname][0] | en, out[fname][1] + "+" + mname) if fname in out else (en, mname)
            )
    return out


def live_tool_sigs() -> dict[str, ToolSig]:
    sigs: dict[str, ToolSig] = {}
    for mod_name, builder in _load_builders():
        mod = __import__(mod_name, fromlist=[builder])
        server = getattr(mod, builder)()
        models = _pydantic_models(mod)
        srv = mod_name.rsplit(".", 1)[-1]
        for tobj in server._tool_manager.list_tools():  # noqa: SLF001
            sig = ToolSig(name=tobj.name, server=srv)
            props = (getattr(tobj, "parameters", None) or {}).get("properties") or {}
            pyd = _model_enums_for_tool(models, set(props))
            for pname, prop in props.items():
                en = _enum_of(prop)
                src = "schema"
                if en is None and pname in pyd:
                    en, src = pyd[pname]
                sig.params[pname] = en
                if en is not None:
                    sig.enum_source[pname] = src
            sigs[tobj.name] = sig
    return sigs


# ─────────────────────────────────────────────────────────────────────────────
# 调用句解析(纯函数 · 单行 · 括号平衡)
# ─────────────────────────────────────────────────────────────────────────────


def _balanced_args(text: str, start: int, limit: int = 400) -> str | None:
    """从 `(` 后一位起取到配对 `)` 的内容;跨行 / 超限返 None(不猜)."""
    depth = 1
    buf: list[str] = []
    quote: str | None = None
    for ch in text[start : start + limit]:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return "".join(buf)
        buf.append(ch)
    return None


def _split_top(args: str) -> list[str]:
    out: list[str] = []
    depth = 0
    quote: str | None = None
    cur: list[str] = []
    for ch in args:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur))
    return [p.strip() for p in out if p.strip()]


def _literal_values(value: str) -> list[str]:
    """`'a'` → [a] · `'a' / 'b'` → [a, b] · 占位 / 非字符串 → []."""
    vals: list[str] = []
    for m in re.finditer(r"""(['"])(.*?)\1""", value):
        v = m.group(2)
        if _RE_PLACEHOLDER.search(v) or "<" in v:
            continue
        vals.append(v)
    return vals


def parse_calls(line: str) -> list[tuple[str | None, str, list[tuple[str, str]]]]:
    """一行里的全部调用句 → [(server|None, tool, [(param, raw_value), …])]."""
    calls: list[tuple[str | None, str, list[tuple[str, str]]]] = []
    for m in _RE_CALL_HEAD.finditer(line):
        args = _balanced_args(line, m.end())
        if args is None:
            continue
        kv: list[tuple[str, str]] = []
        for piece in _split_top(args):
            if "=" not in piece:
                continue
            k, v = piece.split("=", 1)
            k = k.strip()
            if _RE_IDENT.match(k):
                kv.append((k, v.strip()))
        calls.append((m.group(1), m.group(2), kv))
    return calls


def _near_retired_mark(lines: list[str], idx: int) -> bool:
    lo, hi = max(0, idx - _RETIRED_CTX_WINDOW), min(len(lines), idx + _RETIRED_CTX_WINDOW + 1)
    return any(_RE_RETIRED_MARK.search(x) for x in lines[lo:hi])


def scan_text(text: str, rel: str, sigs: dict[str, ToolSig]) -> tuple[list[Drift], int]:
    drifts: list[Drift] = []
    skipped_external = 0
    lines = text.splitlines()
    for i, line in enumerate(lines):
        for server, tool, kv in parse_calls(line):
            if server and not server.startswith("china-invest"):
                skipped_external += 1
                continue
            sig = sigs.get(tool)
            if sig is None:
                if tool.startswith(_TOOL_NAME_PREFIXES) and not _near_retired_mark(lines, i):
                    drifts.append(
                        Drift(
                            "tool_missing",
                            rel,
                            i + 1,
                            tool,
                            f"`{tool}(` 不在本仓 17 server 的工具清单里",
                        )
                    )
                continue
            if _near_retired_mark(lines, i):
                continue
            for k, v in kv:
                if k not in sig.params:
                    drifts.append(
                        Drift(
                            "param_missing",
                            rel,
                            i + 1,
                            tool,
                            f"参数 `{k}` 不在真实签名(可用:{', '.join(sorted(sig.params))[:160]})",
                        )
                    )
                    continue
                en = sig.params[k]
                if en is None:
                    continue
                for lit in _literal_values(v):
                    if lit not in en:
                        drifts.append(
                            Drift(
                                "enum_invalid",
                                rel,
                                i + 1,
                                tool,
                                f"`{k}='{lit}'` 不在枚举 {sorted(en)}(源 {sig.enum_source.get(k)})",
                            )
                        )
    return drifts, skipped_external


def spec_files(dirs: tuple[Path, ...] = SPEC_DIRS) -> list[Path]:
    out: list[Path] = []
    for d in dirs:
        for p in sorted(d.rglob("*.md")):
            if any(part in _SKIP_PARTS for part in p.parts):
                continue
            out.append(p)
    return out


def run(
    dirs: tuple[Path, ...] = SPEC_DIRS,
    *,
    sigs: dict[str, ToolSig] | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    sigs = sigs or live_tool_sigs()
    drifts: list[Drift] = []
    skipped = 0
    files = spec_files(dirs)
    for p in files:
        try:
            rel = str(p.relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            rel = str(p)
        d, s = scan_text(p.read_text(encoding="utf-8", errors="ignore"), rel, sigs)
        drifts.extend(d)
        skipped += s
    if verbose:
        print(
            f"[spec↔签名] 工具 {len(sigs)} · 扫 {len(files)} 份 · 漂移 {len(drifts)} 条 · 外部 server 调用跳过 {skipped} 处"
        )
        for kind in ("tool_missing", "param_missing", "enum_invalid"):
            ks = [x for x in drifts if x.kind == kind]
            if ks:
                print(f"\n## {kind}({len(ks)})")
                for x in ks:
                    print(f"- {x.file}:{x.line} · `{x.tool}` · {x.detail}")
    return {
        "n_tools": len(sigs),
        "n_files": len(files),
        "drifts": drifts,
        "skipped_external": skipped,
    }


def selftest() -> bool:
    """双半:正向三类各一条必中;反向合法句 + 退役标记句零误报。判据函数与 `run()` 同一出口."""
    sigs = live_tool_sigs()
    d = Path(tempfile.mkdtemp(prefix="spec_sig_selftest_"))
    try:
        (d / "pos" / "x").mkdir(parents=True)
        (d / "pos" / "x" / "SKILL.md").write_text(
            "\n".join(
                [
                    "- 终裁 `record_decision(action='reduce_50', data_source='mcp_real')`",
                    "- `record_decision(action='observe', challenge_stance_bogus={pre,post})`",
                    "- 取全文 `get_active_direction(direction_key='x')`",
                ]
            ),
            encoding="utf-8",
        )
        (d / "neg" / "y").mkdir(parents=True)
        (d / "neg" / "y" / "SKILL.md").write_text(
            "\n".join(
                [
                    "- `query_decisions(task_id='endgame_plan_am' / 'endgame_plan', action_type='observe', days_back=1)`",
                    "- `record_decision(action='observe', parent_decision_id=<夜庭 id>, task_id=<本槽>)`",
                    "- ⛔ 没有 `get_active_direction(direction_key=…)` 这个工具(DB 层函数名)",
                    "- 外部 `mcp__akshare-one-mcp__get_time_info(bogus=1)`",
                ]
            ),
            encoding="utf-8",
        )
        pos = run((d / "pos",), sigs=sigs, verbose=False)
        neg = run((d / "neg",), sigs=sigs, verbose=False)
        kinds_pos = {x.kind for x in pos["drifts"]}
        ok_pos = kinds_pos == {"tool_missing", "param_missing", "enum_invalid"}
        ok_neg = not neg["drifts"] and neg["skipped_external"] == 1
        print(
            f"[selftest] 正向 kinds={sorted(kinds_pos)}(要三类全中)· 反向漂移 {len(neg['drifts'])}(要 0)· 外部跳过 {neg['skipped_external']}(要 1)"
        )
        return ok_pos and ok_neg
    finally:
        import shutil

        shutil.rmtree(d, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="spec 调用句 × MCP 真实签名对账(只读)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return 0 if selftest() else 3
    if not selftest():
        print("[spec↔签名] 自检 FAIL —— 判据面已坏,本次扫描结论作废(铁律 38⑤)")
        return 3
    res = run(verbose=not args.quiet)
    return 1 if res["drifts"] else 0


if __name__ == "__main__":
    sys.exit(main())
