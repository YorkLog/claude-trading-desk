"""对象登记表审计(重大修复 W9 · DEC-338 · 2026-11-23 · 只读 · 带 `--selftest`).

## 病

同一个概念住在十几类载体里(表列 · 写口 · 快核键 · 事件 · 作业 · 卡 · 面板 · 规格 · 技能 · 工具说明 · 记分读口 · 检查器 ·
测试 · 文档)。规则文字有唯一的家(`config/rule_registry.yaml` · 铁律 52),「对象」没有 —— 没有一张表答得出「这个东西一共
住在哪些地方」,每次退役靠人搜,必漏;退役后旧叫法还活在卡文案与工具说明里,真因是旧句从没登进退役说法。
本检查器把铁律 52 从「规则」推广到「对象」:单一真相 = `config/object_registry.yaml`(对象 · 叫法 · 载体 · 白名单 · 接替者),
对象一退役,它的全部叫法自动进扫描。

## 四个模式(行为表 = `docs/audits/major-fix/W0-SPEC.md` §8.3 · 每一行的代号见 `Finding.code`)

  (缺省)  结构核:缺必填字段 · `status` / 载体类别不在闭集 · `key` 重复(`field` `status` `carrier_kind` `dup_key`)·
          `in_force` / `half` 的载体路径或 `::符号` 不在(`carrier_missing`)· `retired` 的载体不核 ·
          `retired` / `half` 的 `scan_names` 与 `said_as` 都空(`no_names` · 半退退掉的那一半同样要可扫的名字)·
          `said_as` 不够特异(`vague_said_as`)·
          `keep` 理由 <10 字或前缀匹配不到现存文件(`keep`)
  --census 结构核 + 活引用普查:
          · `retired` 与 `half` 的 `scan_names` 在 `retire_check` 扫描根里的活引用(`live_name` · 分类沿用
            `retire_check.classify`:注释 / 墓碑 / 生成件不算活 · half 只登退掉那一半特有的名字 ⇒ 命中即活引用)
          · `retired` 与 `half` 的 `said_as` 在登记表审计器的全部文字载体里出现、且那一句没有退役标记(`live_said` ·
            入口 = `audit_rule_registry.scan` · 「那一句」= `sentence_spans` · 放过 = 各载体现成判据 ∨ 机制族放过规则
            `_mech_annotated`〔句子 ±40 字内有该对象 `decided_by` 的 DEC 号 · 「已取消 / 不再有」…〕)
          · 落在 `keep` 前缀里的命中不算红(另列)· 登记表自己不扫
  --touched --base <ref>  结构核 + 改动对账:相对 `<ref>` 新增或改了 `status` 的对象,没被本次改动里号 ≥338 的决策档案
          「动了哪些对象」节点名(`touched_unnamed`)· 档案点名的对象,它登记的某个载体路径既不在本次改动的文件里、
          档案里也没写「不动 + 理由」(`carrier_unaccounted`)· 档案里写了「不动」而理由不足 10 字(`stay_reason_short`)·
          档案点名了登记表里没有的 key(`dec_unknown_key`)· 相对 `<ref>` 删掉了一条登记(`deleted_entry` ·
          对象只许标退役,不许从登记表里消失)· `<ref>` 取不到 / git 出错 / 登记表读不了(`read_error` · 读不到按红算)
          只改载体清单而不改 `status` 的,不要求点名
  --doc-rows  只印 `docs/SYSTEM_SELF_CHECKS.md` · `docs/HANDOFF_SEMANTICS.md` 里点名 `retired` 对象的表行(给文本包重写用 · 不红)

用法:
    uv run python scripts/audit_object_registry.py                       # 结构核 · 有红 exit 1
    uv run python scripts/audit_object_registry.py --census              # 结构核 + 活引用普查(合入门 / 部署门 `RULE_GATE`)
    uv run python scripts/audit_object_registry.py --touched --base <ref>  # 结构核 + 改动对账(`land_worktree` 真合入时)
    uv run python scripts/audit_object_registry.py --doc-rows            # 只印
    uv run python scripts/audit_object_registry.py --selftest            # 反向自测(每个红造一例必红 · 每个不红造一例必不红 · 真仓探针)
    选项:--root <仓根>(缺省 = 本脚本所在的仓)

日跑:`src/fetch/dead_object_scan.py` 第 ④ 件调 `run(root, census=True)`,红项按对象转待办(`machine:dead_object_scan`)。

⚠️ 判据无法区分(如实):
  ① `scan_names` 按原词子串比(大小写敏感 · 不做词形)—— 别名 / 字符串拼接的间接引用靠人;登记一个太短的标识符会满仓命中
     (本表只对 `said_as` 设特异度门,标识符够不够特异是登记人的判断)。
  ② `said_as` 的「作别的意思出现」机器判不了,靠一张人工维护的冲突词小表(`CONFLICT_WORDS` · 只拦**整条就是**冲突词的登记)。
  ③ 「那一句」里恰好有一个讲别的事的退役标记 ⇒ 放过(与登记表审计器同一条宁漏报不常态红的取舍)。
  ④ `--touched` 只看「新增 · 改 status · 删登记」:只改载体清单不要求点名;「不动」理由只核字数,不核是不是空话。
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_REL = "config/object_registry.yaml"
#: `status` 闭集(§8.2):现行 · 已退役 · 留一半(买入半退、卖出与持仓半留这种)
STATUSES = ("in_force", "retired", "half")
#: 载体类别闭集(§8.2 · 顺序即文档顺序)
CARRIER_KINDS = (
    "table",
    "column",
    "json_key",
    "write_port",
    "floor_key",
    "event",
    "job",
    "card",
    "panel",
    "spec",
    "skill",
    "tool_desc",
    "score_reader",
    "checker",
    "test",
    "doc",
    "rule_key",
    "config",
)
#: 靠字符串定名的载体(表名 · 列名 · 事件名 · 卡键 …)—— `.py` 里「定义」也认一个恰好等于它的字符串常量
_STRING_NAMED = frozenset(
    {
        "table",
        "column",
        "json_key",
        "event",
        "card",
        "panel",
        "job",
        "rule_key",
        "config",
        "tool_desc",
    }
)
#: 必填字段(§8.2 样例里出现的字段;`aliases` / `scan_names` / `said_as` / `keep` 可空 —— 退役而两个名字都空另有一行红)
REQUIRED_ALL = ("key", "name", "status", "decided_by", "summary", "carriers")
REQUIRED_BY_STATUS: dict[str, tuple[str, ...]] = {
    "retired": ("successor", "restore_condition"),
    "half": ("retired_half", "kept_half", "successor", "restore_condition"),
}
_LIST_FIELDS = ("aliases", "scan_names", "said_as")
_STR_FIELDS = (
    "key",
    "name",
    "status",
    "decided_by",
    "summary",
    "successor",
    "restore_condition",
    "retired_half",
    "kept_half",
)
#: schema 里认得的全部字段 —— 拼错的字段(`said_ass`)= 那一项静默不扫 ⇒ 当缺字段报
KNOWN_FIELDS = frozenset((*_STR_FIELDS, *_LIST_FIELDS, "carriers", "keep"))
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z0-9_.]*[a-z0-9_]$")
_DEC_TOKEN_RE = re.compile(r"DEC-\d{3}")
#: `said_as` 的特异度门:少于这么多个汉字 = 不够特异(「清单」「梯队」这种单词)
SAID_AS_MIN_HAN = 3
_HAN_RE = re.compile(r"[㐀-䶿一-鿿]")
#: 冲突词小表(§8.3 第 7 行 · 人工维护):在现行规则正文里作**别的意思**出现的词 —— 整条 `said_as` 就是它 ⇒ 红,
#:   提示换成带搭配的说法(「作战清单」可登,「清单」不行)。值 = 它在现行规则里的意思(给人读 · selftest 核它还在现行正文里)。
CONFLICT_WORDS: dict[str, str] = {
    "清单": "现行说法里的组成词(观察清单 · 清单排序 …)",
    "梯队": "线内梯队(执行官换车的授权面)",
    "放行": "亏钱闸锁着时机器放行",
    "确认": "本线已确认 · 本票续强确认",
    "首笔": "新主线首笔直接下",
    "区间": "买区上沿 + 半个板幅以内照剧本",
}
#: `keep` 理由最短字数(白名单不许变成只增不减的免死名单)
KEEP_WHY_MIN = 10
#: `keep` 目录最少几段(`src/db/` 两段起 · 整棵顶层目录太宽 · 第二轮回修 · 评审必改 2)
KEEP_DIR_MIN_DEPTH = 2
#: 「动了哪些对象」节从这个档案号起核(本次新档案 = DEC-338 · 老档案不追溯)
OBJECT_DEC_FROM = 338
_DEC_PATH_RE = re.compile(r"^docs/decisions/DEC-(\d+)-[^/]+\.md$")
#: 档案节里「不动」后面的理由最短字数(主会话 2026-11-23 定 10)
STAY_WHY_MIN = 10
#: `--doc-rows` 读的两份开发台账
DOC_ROW_FILES = ("docs/SYSTEM_SELF_CHECKS.md", "docs/HANDOFF_SEMANTICS.md")

#: 行为表代号 → 一句人话(印红时用)
CODE_LABEL: dict[str, str] = {
    "read_error": "读不到(按红算)",
    "field": "缺必填字段 / 字段写坏",
    "status": "status 不在闭集",
    "carrier_kind": "载体类别不在闭集",
    "dup_key": "key 重复",
    "carrier_missing": "现行载体不在(登记落后于代码)",
    "no_names": "退役而没有可扫的名字(假绿)",
    "vague_said_as": "said_as 不够特异",
    "keep": "keep 白名单不合规",
    "live_name": "退役标识符还有活引用",
    "live_said": "退役说法还在文字载体里(那一句没有退役标记)",
    "touched_unnamed": "登记表改了状态而档案没点名",
    "deleted_entry": "登记表里删掉了一条登记(对象只许标退役)",
    "carrier_unaccounted": "档案点名的对象有载体没交代",
    "stay_reason_short": "档案写了「不动」而理由不足 10 字",
    "dec_unknown_key": "档案点名了登记表里没有的 key",
}


@dataclass(frozen=True)
class Finding:
    """一条红(`code` 见 `CODE_LABEL` · `key` = 对象 key,登记表级的问题写 `_registry`)."""

    code: str
    key: str
    msg: str
    where: str = ""


# ══════════════════════════════════════════════════════════════════════════════
# 复用的检查器(按文件路径载入 · 私有模块名 —— 在调度器进程里不与别的作业共用同一个模块对象)
# ══════════════════════════════════════════════════════════════════════════════

_MODS: dict[str, ModuleType] = {}


def _mod(name: str) -> ModuleType:
    """载入同目录的 `scripts/<name>.py`(`retire_check` · `audit_rule_registry` · `dec_index_check`)."""
    hit = _MODS.get(name)
    if hit is not None:
        return hit
    path = Path(__file__).with_name(f"{name}.py")
    mname = f"_aor_{name}"
    spec = importlib.util.spec_from_file_location(mname, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"载不了 {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mname] = mod  # 先登再执行(脚本里的 dataclass 按模块名回查注解)
    spec.loader.exec_module(mod)
    _MODS[name] = mod
    return mod


# ══════════════════════════════════════════════════════════════════════════════
# 读登记表
# ══════════════════════════════════════════════════════════════════════════════


def _blank(v: Any) -> bool:
    return (
        v is None
        or (isinstance(v, str) and not v.strip())
        or (isinstance(v, list | dict) and not v)
    )


def parse_registry(text: str) -> tuple[list[dict[str, Any]], list[Finding]]:
    """登记表文本 → (对象条目, 读不了的红)· 纯函数."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return [], [Finding("read_error", "_registry", f"登记表不是合法 yaml:{str(e)[:160]}")]
    if not isinstance(data, dict) or not isinstance(data.get("objects"), list):
        return [], [Finding("read_error", "_registry", "登记表缺顶层 `objects:` 列表")]
    if data.get("version") != 1:
        return [], [
            Finding(
                "read_error", "_registry", f"登记表 `version` 不是 1(现写 {data.get('version')!r})"
            )
        ]
    return list(data["objects"]), []


def load_registry(root: Path = ROOT) -> tuple[list[dict[str, Any]], list[Finding]]:
    p = root / REGISTRY_REL
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as e:
        return [], [Finding("read_error", "_registry", f"登记表读不了:{REGISTRY_REL}({e})")]
    return parse_registry(text)


def _label(o: Any, i: int) -> str:
    k = o.get("key") if isinstance(o, dict) else None
    return k if isinstance(k, str) and k.strip() else f"#{i + 1}"


def _strs(o: dict[str, Any], fld: str) -> list[str]:
    v = o.get(fld) or []
    return [str(x) for x in v] if isinstance(v, list) else []


def carriers_of(o: dict[str, Any]) -> list[tuple[str, str]]:
    """[(载体类别, 载体串)](载体串 = `路径` 或 `路径::符号`)."""
    c = o.get("carriers")
    if not isinstance(c, dict):
        return []
    out: list[tuple[str, str]] = []
    for kind, vals in c.items():
        for v in vals if isinstance(vals, list) else [vals]:
            if isinstance(v, str) and v.strip():
                out.append((str(kind), v.strip()))
    return out


def split_carrier(s: str) -> tuple[str, str | None]:
    """`路径::符号` → (路径, 符号);没有 `::` ⇒ (路径, None)."""
    path, sep, sym = s.partition("::")
    return _norm_path(path), (sym.strip() or None) if sep else None


def _norm_path(p: str) -> str:
    p = p.strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


# ══════════════════════════════════════════════════════════════════════════════
# 结构核(§8.3 第 1 ~ 3 行 · 第 6 ~ 8 行)
# ══════════════════════════════════════════════════════════════════════════════


def _py_defines(tree: ast.Module, sym: str, *, string_named: bool) -> bool:
    """`.py` 里有没有它的定义:def / class / 赋值目标(`A.b` 按类体逐层找);字符串定名的载体另认恰好相等的字符串常量."""
    parts = sym.split(".")

    def _names(body: Sequence[ast.stmt]) -> dict[str, ast.stmt]:
        out: dict[str, ast.stmt] = {}
        for st in body:
            if isinstance(st, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                out[st.name] = st
            elif isinstance(st, ast.Assign):
                for t in st.targets:
                    if isinstance(t, ast.Name):
                        out[t.id] = st
            elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
                out[st.target.id] = st
        return out

    if len(parts) > 1:
        body: Sequence[ast.stmt] = tree.body
        for i, part in enumerate(parts):
            node = _names(body).get(part)
            if node is None:
                break
            if i == len(parts) - 1:
                return True
            body = node.body if isinstance(node, ast.ClassDef) else []
    else:
        for n in ast.walk(tree):
            if (
                isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
                and n.name == sym
            ):
                return True
            if isinstance(n, ast.Module | ast.ClassDef) and sym in _names(n.body):
                return True
    if string_named:
        return any(isinstance(n, ast.Constant) and n.value == sym for n in ast.walk(tree))
    return False


def _yaml_has(data: Any, sym: str, *, string_named: bool) -> bool:
    parts = sym.split(".")
    cur = data
    for part in parts:  # 点路径逐层
        if not isinstance(cur, dict) or part not in cur:
            break
        cur = cur[part]
    else:
        return True
    stack = [data]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if sym in x:
                return True
            stack += list(x.values())
        elif isinstance(x, list):
            stack += x
        elif string_named and x == sym:
            return True
    return False


def symbol_defined(path: Path, sym: str, kind: str = "") -> bool:
    """`路径::符号` 的符号在不在(`.py` 走 AST · yaml 走键 · 其余按原文子串)· 读不了 / 解析不了 ⇒ False(不在)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    string_named = kind in _STRING_NAMED
    if path.suffix == ".py":
        try:
            return _py_defines(ast.parse(text), sym, string_named=string_named)
        except SyntaxError:
            return False
    if path.suffix in (".yaml", ".yml"):
        try:
            return _yaml_has(yaml.safe_load(text), sym, string_named=string_named)
        except yaml.YAMLError:
            return False
    return sym in text


def keep_path_problem(root: Path, path: str) -> str | None:
    """`keep.path` 合不合规(纯读)· 合规 ⇒ None。

    只认两种(第二轮回修 · 评审必改 2):① 仓里现存的**一个文件**(只放过它自己);② 以 `/` 结尾的**现存目录**
    (按路径边界放过它下面的文件 · `src/db/` 不放过 `src/db_other/`),且目录至少 `KEEP_DIR_MIN_DEPTH` 段
    (整棵顶层目录 `src/` · `docs/` 太宽)。裸前缀(`s` · `src/db/mig`)· 不带 `/` 的目录 · 不在的路径 ⇒ 红。
    """
    p = _norm_path(path)
    if not p:
        return "keep 路径是空的"
    if p.endswith("/"):
        d = p.rstrip("/")
        if not (root / d).is_dir():
            return f"keep 目录 `{p}` 不是仓里现存的目录"
        if len(d.split("/")) < KEEP_DIR_MIN_DEPTH:
            return f"keep 目录 `{p}` 太宽(至少 {KEEP_DIR_MIN_DEPTH} 段 · 整棵顶层目录不许当白名单)"
        return None
    if (root / p).is_dir():
        return f"keep `{p}` 是目录 —— 目录要写成以 `/` 结尾(`{p}/`)"
    if not (root / p).is_file():
        return f"keep `{p}` 不是仓里现存的文件(也不是以 `/` 结尾的现存目录 · 不认裸前缀)"
    return None


def said_as_problem(phrase: str, conflicts: dict[str, str] | None = None) -> str | None:
    """`said_as` 一条说法不够特异的原因(纯函数)· 够特异 ⇒ None."""
    table = CONFLICT_WORDS if conflicts is None else conflicts
    han = len(_HAN_RE.findall(phrase))
    norm = re.sub(r"[\s`*「」『』\"']", "", phrase)
    if norm in table:
        return f"「{phrase}」在现行规则里作别的意思出现({table[norm]})⇒ 换成带搭配的说法"
    if han < SAID_AS_MIN_HAN:
        return f"「{phrase}」只有 {han} 个汉字(< {SAID_AS_MIN_HAN})⇒ 换成带搭配的说法"
    return None


def check_structure(objs: list[Any], root: Path = ROOT) -> list[Finding]:
    """结构核(纯读 · 只读仓里的文件判载体在不在)."""
    out: list[Finding] = []
    seen: dict[str, int] = {}
    for i, o in enumerate(objs):
        lab = _label(o, i)
        if not isinstance(o, dict):
            out.append(
                Finding("field", lab, f"第 {i + 1} 条不是映射(每个对象写成 `- key: …` 一组字段)")
            )
            continue
        # ── 第 1 行 · 缺字段 / 闭集 / 重复 ──
        status = o.get("status")
        if status not in STATUSES:
            out.append(Finding("status", lab, f"status={status!r} 不在闭集 {'/'.join(STATUSES)}"))
        need = REQUIRED_ALL + REQUIRED_BY_STATUS.get(str(status), ())
        for fld in need:
            if _blank(o.get(fld)):
                out.append(Finding("field", lab, f"缺必填字段 `{fld}`"))
        for fld in sorted(set(o) - KNOWN_FIELDS):
            out.append(
                Finding("field", lab, f"字段 `{fld}` 不在 schema 里(拼错的字段 = 那一项静默不扫)")
            )
        for fld in _STR_FIELDS:
            if fld in o and o[fld] is not None and not isinstance(o[fld], str):
                out.append(Finding("field", lab, f"`{fld}` 必须是一句话(字符串)"))
        for fld in _LIST_FIELDS:
            v = o.get(fld)
            if v is not None and (
                not isinstance(v, list) or any(not isinstance(x, str) or not x.strip() for x in v)
            ):
                out.append(Finding("field", lab, f"`{fld}` 必须是非空字符串的列表"))
        key = o.get("key")
        if isinstance(key, str) and key.strip():
            if not _KEY_RE.match(key):
                out.append(
                    Finding("field", lab, f"key `{key}` 不是 `<域>.<名>` 形态(小写 · 下划线)")
                )
            if key in seen:
                out.append(
                    Finding("dup_key", lab, f"key 重复(第 {seen[key] + 1} 条与第 {i + 1} 条)")
                )
            seen.setdefault(key, i)
        dec = o.get("decided_by")
        if isinstance(dec, str) and dec.strip() and not _DEC_TOKEN_RE.search(dec):
            out.append(Finding("field", lab, f"`decided_by` 写不出 DEC 号(现写「{dec}」)"))
        c = o.get("carriers")
        if c is not None and not isinstance(c, dict):
            out.append(Finding("field", lab, "`carriers` 必须是 {载体类别: [路径 或 路径::符号]}"))
        elif isinstance(c, dict):
            for kind, vals in c.items():
                if kind not in CARRIER_KINDS:
                    out.append(
                        Finding("carrier_kind", lab, f"载体类别 `{kind}` 不在闭集(§8.2 · 18 类)")
                    )
                if (
                    not isinstance(vals, list)
                    or not vals
                    or any(not isinstance(v, str) or not v.strip() for v in vals)
                ):
                    out.append(Finding("field", lab, f"载体 `{kind}` 必须是非空的路径列表"))
        # ── 第 2 / 3 行 · 现行载体在不在(退役的不核)──
        if status in ("in_force", "half"):
            for kind, s in carriers_of(o):
                path, sym = split_carrier(s)
                f = root / path
                if not path or not f.exists():
                    out.append(Finding("carrier_missing", lab, f"载体 `{s}`({kind})文件不在", s))
                elif sym is not None and (not f.is_file() or not symbol_defined(f, sym, kind)):
                    out.append(
                        Finding(
                            "carrier_missing", lab, f"载体 `{s}`({kind})里找不到 `{sym}` 的定义", s
                        )
                    )
        # ── 第 6 行 · 退役 / 半退而没有可扫的名字(半退退掉的那一半同样要可扫的名字 · 主会话 2026-11-23)──
        if status in ("retired", "half") and not _strs(o, "scan_names") and not _strs(o, "said_as"):
            out.append(
                Finding(
                    "no_names", lab, f"{status} 而 `scan_names` 与 `said_as` 都空 ⇒ 普查永远是绿的"
                )
            )
        # ── 第 7 行 · said_as 不够特异 ──
        for ph in _strs(o, "said_as"):
            why = said_as_problem(ph)
            if why:
                out.append(Finding("vague_said_as", lab, why))
        # ── 第 8 行 · keep 两条规矩 ──
        keep = o.get("keep")
        if keep is not None and not isinstance(keep, list):
            out.append(Finding("keep", lab, "`keep` 必须是 [{path, why}] 列表"))
        for k in keep if isinstance(keep, list) else []:
            if not isinstance(k, dict):
                out.append(Finding("keep", lab, f"`keep` 条目不是 {{path, why}}:{k!r}"))
                continue
            kp, why = str(k.get("path") or ""), str(k.get("why") or "").strip()
            if len(why) < KEEP_WHY_MIN:
                out.append(
                    Finding(
                        "keep", lab, f"keep `{kp}` 理由 {len(why)} 字(< {KEEP_WHY_MIN}):「{why}」"
                    )
                )
            why_path = keep_path_problem(root, kp)
            if why_path:
                out.append(Finding("keep", lab, why_path))
    return out


# ══════════════════════════════════════════════════════════════════════════════
# 活引用普查(§8.3 第 4 · 5 行)
# ══════════════════════════════════════════════════════════════════════════════


def _keep_prefixes(o: dict[str, Any]) -> list[str]:
    keep = o.get("keep")
    return [
        _norm_path(str(k.get("path") or ""))
        for k in (keep if isinstance(keep, list) else [])
        if isinstance(k, dict) and str(k.get("path") or "").strip()
    ]


def _kept(rel: str, prefixes: list[str]) -> bool:
    """命中路径落不落在 keep 里:文件 = 只放过它自己;以 `/` 结尾的目录 = 按路径边界放过它下面的(不认裸前缀)."""
    return any(rel.startswith(p) if p.endswith("/") else rel == p for p in prefixes)


def _censusable(o: Any) -> bool:
    """能进普查的条目:映射 · key 是非空串 · status 在闭集 · 名字与 keep 的类型对(坏条目只出结构核的红 · 普查跳过它 · 评审必改 4)."""
    if not isinstance(o, dict) or o.get("status") not in STATUSES:
        return False
    key = o.get("key")
    if not isinstance(key, str) or not key.strip():
        return False
    for fld in ("scan_names", "said_as"):
        v = o.get(fld)
        if v is not None and (not isinstance(v, list) or any(not isinstance(x, str) for x in v)):
            return False
    keep = o.get("keep")
    return keep is None or (isinstance(keep, list) and all(isinstance(k, dict) for k in keep))


#: 标识符普查里「`#` 开头 / 行内 `#` 之后算注释」只对代码与配置文件成立 —— markdown 里 `#` 是标题,标题里的标识符算活引用
#:   (第二轮回修 · 评审必改 1a)
HASH_COMMENT_SUFFIX = frozenset({".py", ".yaml", ".yml", ".toml", ".sh", ".ps1"})
#: `retire_check._TEXT_SUFFIX` 之外另扫的后缀(脚本与配置 · 评审必改 1c)
_EXTRA_SUFFIX = frozenset({".sh", ".bat", ".cmd", ".js"})
#: 另扫的目录(登记表审计器文档面之外的两处开发者 / 会话读的说明 · 评审必改 1c)
_EXTRA_DIRS = (".claude/skills", ".claude/rules")
#: 钉「它不许回来」的反向断言 —— 代码部分出现标识符也不算活(评审必改 1d)
_REVERSE_ASSERT_RE = re.compile(r"\bassert\b.*(?:\bnot\s+hasattr\(|\bnot\s+in\b)")


def _code_part(line: str) -> str:
    """代码 / 配置行里 `#` 之前的部分(引号里的 `#` 不算)."""
    sq = dq = False
    for i, c in enumerate(line):
        if c == "'" and not dq:
            sq = not sq
        elif c == '"' and not sq:
            dq = not dq
        elif c == "#" and not sq and not dq:
            return line[:i]
    return line


def classify_name(rel: str, line: str, name: str, *, prose: bool = False) -> str:
    """一条标识符命中的形态 `live` / `note` / `gen`(纯函数 · 在 `retire_check.classify` 外包一层,老调用方不受影响).

    - 生成件 ⇒ `gen`(同 `classify`);
    - 代码 / 配置文件(`HASH_COMMENT_SUFFIX`):标识符出现在 `#` 之前的代码部分 ⇒ `live`,除非这一行是钉不许回来的反向断言
      (`assert not hasattr(` · `assert … not in`);只出现在 `#` 之后 ⇒ `note`。「退役 / 已删 / 墓碑」字样不再让代码行变注释;
      ⚠️ `prose=True`(这一行落在 `.py` 的 docstring 里 · 调用方按 AST 给)⇒ 按散文判(同一行带退役 / 墓碑标记才算 `note`)——
      docstring 是写给人看的说明,不是代码部分;
    - 其余文件(markdown 等):`#` 开头是标题不是注释 ⇒ 按正文判(同一行带退役 / 墓碑标记才算 `note`);别的照 `classify`。
    """
    rc = _mod("retire_check")
    if rel.startswith("docs/generated/"):
        return "gen"
    if prose:
        return "note" if rc._NOTE_RE.search(line.strip()) else "live"
    if Path(rel).suffix.lower() in HASH_COMMENT_SUFFIX:
        code = _code_part(line)
        if name not in code:
            return "note"
        return "note" if _REVERSE_ASSERT_RE.search(code) else "live"
    s = line.strip()
    if s.startswith("#"):
        return "note" if rc._NOTE_RE.search(s) else "live"
    return str(rc.classify(rel, line))


def _docstring_lines(text: str) -> set[int]:
    """`.py` 源码里落在 docstring(模块 / 类 / 函数体首句字符串)里的行号 · 解析不了 ⇒ 空集(按代码判 · 偏严)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    out: set[int] = set()
    for n in ast.walk(tree):
        body = getattr(n, "body", None)
        if (
            isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            c = body[0].value
            out.update(range(c.lineno, (c.end_lineno or c.lineno) + 1))
    return out


def _excluded(rel: str) -> bool:
    """按路径**段**排除(`_retired` 目录 · `docs/archive` · 缓存)—— 不按子串:文件名里带 `_retired` 的测试照扫(评审必改 1b)."""
    rc = _mod("retire_check")
    parts = rel.split("/")
    for ex in rc._EXCLUDE_PARTS:
        seg = ex.split("/")
        if any(parts[i : i + len(seg)] == seg for i in range(len(parts) - len(seg) + 1)):
            return True
    return False


CENSUS_HISTORY_PARTS: tuple[str, ...] = (
    "docs/decisions",
    "docs/audits/receipts",
    "knowledge-base/audit-history",
)
_DATED_RECORD_RE = re.compile(r"^\d{4}_\d{2}_\d{2}_")


def history_record(rel: str) -> bool:
    """这份文件是不是历史档案(纯函数 · 按路径段与文件名判 · 不读内容)."""
    parts = rel.split("/")
    for ex in CENSUS_HISTORY_PARTS:
        seg = ex.split("/")
        if parts[: len(seg)] == seg:
            return True
    return parts[0] == "knowledge-base" and bool(_DATED_RECORD_RE.match(parts[-1]))


def census_files(root: Path = ROOT) -> list[Path]:
    """标识符普查的文件面:`retire_check._SCAN_ROOTS` ∪ 登记表审计器的文档面(`DOC_FILES` · `DOC_GLOBS` 同一份)∪
    `.claude/skills` · `.claude/rules`;后缀 = `retire_check._TEXT_SUFFIX` ∪ `.sh .bat .cmd .js`;按路径段排除。登记表与本脚本自己不扫."""
    rc = _mod("retire_check")
    arr = _mod("audit_rule_registry")
    suffix = set(rc._TEXT_SUFFIX) | _EXTRA_SUFFIX
    me = Path(__file__).resolve()
    cands: list[Path] = []
    for r in (*rc._SCAN_ROOTS, *arr.DOC_FILES, *_EXTRA_DIRS):
        p = root / r
        if p.is_file():
            cands.append(p)
        elif p.is_dir():
            cands += sorted(p.rglob("*"))
    for g in arr.DOC_GLOBS:
        cands += sorted(root.glob(g))
    out: list[Path] = []
    seen: set[Path] = set()
    for f in cands:
        if f in seen or not f.is_file() or f.suffix.lower() not in suffix:
            continue
        seen.add(f)
        rel = f.relative_to(root).as_posix()
        if rel == REGISTRY_REL or f.resolve() == me or _excluded(rel):
            continue
        out.append(f)
    return out


def census_name_files(root: Path = ROOT) -> list[Path]:
    """标识符普查的文件面 = `census_files` 去掉历史档案(`history_record` · 台账 #1419)."""
    return [f for f in census_files(root) if not history_record(f.relative_to(root).as_posix())]


def census_names(
    objs: list[Any], root: Path = ROOT, files: list[Path] | None = None
) -> tuple[list[Finding], list[str]]:
    """`retired` / `half` 的 `scan_names` 活引用(文件面 = `census_files` · 分类 = `classify_name`)· 返回 (红, 落在 keep 里的)."""
    targets = [
        (o, n)
        for o in objs
        if _censusable(o) and o.get("status") in ("retired", "half")
        for n in _strs(o, "scan_names")
    ]
    reds: list[Finding] = []
    kept: list[str] = []
    if not targets:
        return reds, kept
    texts: list[tuple[str, list[str], set[int]]] = []
    me = Path(__file__).resolve()
    for f in census_name_files(root) if files is None else files:
        rel = f.relative_to(root).as_posix()
        if rel == REGISTRY_REL or f.resolve() == me:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        doc = _docstring_lines(text) if rel.endswith(".py") else set()
        texts.append((rel, text.splitlines(), doc))
    for o, name in targets:
        pre = _keep_prefixes(o)
        for rel, lines, doc in texts:
            for n, line in enumerate(lines, 1):
                if name not in line or classify_name(rel, line, name, prose=n in doc) != "live":
                    continue
                where = f"{rel}:{n}"
                if _kept(rel, pre):
                    kept.append(f"`{o['key']}` · {where} · keep")
                    continue
                reds.append(
                    Finding("live_name", str(o["key"]), f"`{name}` · {line.strip()[:120]}", where)
                )
    return reds, kept


def sentence_pass(arr: ModuleType, line: str, pos: int, length: int, decided_by: str) -> bool:
    """命中处**所在的那一句**(`sentence_window`)里有没有本对象的决策档案号,或机制族的退役标记词
    (`_MECH_EXTRA_MARKERS`:已取消 / 取消 / 不再有 / 不存在)—— 不用 ±40 字窗口(会跨句 · 第二轮回修 · 主会话裁定 · 评审必改 3)."""
    s, e = arr.sentence_window(line, pos, length)
    scope = line[s:pos] + "\n" + line[pos + length : e]
    if any(t in scope for t in _DEC_TOKEN_RE.findall(decided_by)):
        return True
    return any(w in scope for w in arr._MECH_EXTRA_MARKERS)


@contextlib.contextmanager
def _mech_pass(arr: ModuleType, dec_by_phrase: dict[str, str]) -> Iterator[None]:
    """让登记表审计器的放过判据多认一条:**同一句**里有本对象的 DEC 号或退役标记词(`sentence_pass`).

    做法:临时把**本脚本私有载入的那一份** `audit_rule_registry.is_annotated` 换成「原判据 ∨ 同一句放过」——
    文档面 `doc_line_annotated` 与注释面 `note_annotated` 都经它判,于是各载体照旧用自己那一句的判法,只多一条放过。离开即还原。
    """
    orig = getattr(arr, "is_annotated")  # noqa: B009 · 模块按路径载入(mypy 看不见属性)

    def patched(line: str, pos: int, length: int = 0) -> bool:
        if orig(line, pos, length):
            return True
        rb = dec_by_phrase.get(line[pos : pos + length])
        return rb is not None and sentence_pass(arr, line, pos, length, rb)

    setattr(arr, "is_annotated", patched)  # noqa: B010
    try:
        yield
    finally:
        setattr(arr, "is_annotated", orig)  # noqa: B010


LIVING_DOC_MANUALS: tuple[str, ...] = (
    "docs/AUDIT_PLAYBOOK.md",
    "docs/WATCH_PLAYBOOK.md",
    "docs/THS_DESK.md",
    "docs/SYSTEM_SELF_CHECKS.md",
    "docs/DISASTER_RECOVERY.md",
    "docs/SCHEDULER_WATCHDOG_SETUP.md",
    "docs/SKILL_NAMING_AUTHORITY.md",
    "docs/PROJECT_NAMING_AUTHORITY.md",
)


def _extra_said_files(root: Path) -> list[tuple[Path, str]]:
    """中文说法普查另扫的三面(登记表审计器的扫描面里没有 · 评审必改 1c):`scripts/**/*.py`(按 src 载体判 · 字符串 + 注释)·
    `.claude/**/*.py`(同)· `.claude/**/*.md`(按文档面判 · 同一句)· `LIVING_DOC_MANUALS`(同文档面)。本脚本自己不扫(自测串)."""
    arr = _mod("audit_rule_registry")
    me = Path(__file__).resolve()
    out: list[tuple[Path, str]] = []
    for base, pat, carrier in (
        (root / "scripts", "*.py", "src"),
        (root / ".claude", "*.py", "src"),
        (root / ".claude", "*.md", "doc"),
    ):
        out += [(f, carrier) for f in arr._iter_files(base, pat) if f.resolve() != me]
    already = set(arr.DOC_FILES)
    out += [
        (root / rel, "doc")
        for rel in LIVING_DOC_MANUALS
        if rel not in already and (root / rel).is_file()
    ]
    return out


def census_said(objs: list[Any], root: Path = ROOT) -> tuple[list[Finding], list[str]]:
    """`retired` / `half` 的 `said_as` 在全部文字载体里的未标注出现(入口 = `audit_rule_registry.scan` ∪ `scripts/` · `.claude/`
    两面按同一个 `_scan_one` 判)· 返回 (红, 落在 keep 里的)."""
    arr = _mod("audit_rule_registry")
    targets = [
        o
        for o in objs
        if _censusable(o) and o.get("status") in ("retired", "half") and _strs(o, "said_as")
    ]
    if not targets:
        return [], []
    rules: list[dict[str, Any]] = []
    dec_by_phrase: dict[str, str] = {}
    for o in targets:
        rules.append(
            {
                "key": str(o["key"]),
                "retired_phrases": _strs(o, "said_as"),
                "exempt": [{"path": REGISTRY_REL}],
            }
        )
        for ph in _strs(o, "said_as"):
            k = arr.plain(ph)
            dec_by_phrase[k] = f"{dec_by_phrase.get(k, '')} {o.get('decided_by') or ''}".strip()
    with _mech_pass(arr, dec_by_phrase):
        hits = list(arr.scan(root, rules))
        ms = arr.build_matchers(rules)
        for f, carrier in _extra_said_files(root):
            rel = f.relative_to(root).as_posix()
            try:
                text = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            # .py 不按源码预筛(隐式拼接的串在源码里不连续 · 同 `_scan_one` 的说明)
            if carrier == "src" or arr._any_present(ms, text):
                hits += arr._scan_one(rel, text, ms, carrier, root=root)
    by_key = {str(o["key"]): o for o in targets}
    reds: list[Finding] = []
    kept: list[str] = []
    for h in hits:
        owner = by_key.get(h.rule)
        if owner is None:
            continue
        where = f"{h.path}:{h.line}"
        if _kept(h.path, _keep_prefixes(owner)):
            kept.append(f"`{h.rule}` · {where} · keep")
            continue
        reds.append(
            Finding("live_said", h.rule, f"「{h.phrase}」({h.kind})· {h.snippet[:120]}", where)
        )
    return reds, kept


# ══════════════════════════════════════════════════════════════════════════════
# 改动对账(§8.3 第 9 ~ 12 行)
# ══════════════════════════════════════════════════════════════════════════════

Git = Callable[..., tuple[int, str]]


def _git(root: Path, *args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(  # noqa: S603 · 参数全是本脚本字面量 + 调用方给的 ref
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return 99, str(e)
    return p.returncode, (p.stdout or "") + ("" if p.returncode == 0 else (p.stderr or ""))


_OBJ_LINE_RE = re.compile(r"^-\s+`([^`]+)`")
_CARRIER_LINE_RE = re.compile(r"^\s+[-*]\s+(.*)$")
_TICK_RE = re.compile(r"`([^`]+)`")
_PLACEHOLDER_RE = re.compile(r"<[^<>\n]*>")
_SEP_RE = re.compile(r"\s*(?:——|—|--|⇒|:|:)\s*")
#: 载体与结论之间的分隔符(模板写「——」)· 只认第一个
_CONCL_SEP_RE = re.compile(r"\s*(?:——|—|⇒|\s--\s)\s*")


def parse_object_section(lines: list[str]) -> dict[str, dict[str, str]]:
    """「动了哪些对象」节正文 → {对象 key: {载体串: 结论}}(纯函数 · 模板占位行 `<…>` 不算).

    写法(`docs/decisions/_TEMPLATE.md` 同名节):
        - `<对象 key>`(状态)
          - `<载体>` · `<载体>` —— 改了:<一句> / 不动:<理由>
    """
    out: dict[str, dict[str, str]] = {}
    cur: str | None = None
    for ln in lines:
        if _PLACEHOLDER_RE.search(ln):
            if _OBJ_LINE_RE.match(ln):
                cur = None
            continue
        m = _OBJ_LINE_RE.match(ln)
        if m:
            cur = m.group(1).strip()
            out.setdefault(cur, {})
            continue
        cm = _CARRIER_LINE_RE.match(ln)
        if cm and cur is not None:
            body = cm.group(1)
            sm = _CONCL_SEP_RE.search(body)
            if sm:  # 载体 = 分隔符之前的反引号串;结论 = 分隔符之后整段(结论里的反引号是理由的一部分 · 评审必改 5)
                toks = _TICK_RE.findall(body[: sm.start()])
                concl = body[sm.end() :].strip()
            else:  # 没写分隔符:退回「最后一个反引号之后」
                toks = _TICK_RE.findall(body)
                last = body.rfind("`")
                concl = _SEP_RE.sub("", body[last + 1 :], count=1).strip() if last >= 0 else ""
            for t in toks:
                out[cur][_norm_path(t)] = concl
        elif ln.strip() and not ln.startswith((" ", "\t")):
            cur = None
    return out


def is_stay(concl: str) -> bool:
    """结论写的是「不动」."""
    return concl.strip().startswith("不动")


def stay_reason_ok(concl: str) -> bool:
    """结论是不是「不动 + 理由」(理由 ≥ `STAY_WHY_MIN` 字)."""
    s = concl.strip()
    if not s.startswith("不动"):
        return False
    return len(re.sub(r"^[::\s]+", "", s[2:])) >= STAY_WHY_MIN


def _carrier_said(entries: dict[str, str], carrier: str) -> str | None:
    """档案里这一个载体的结论(按 `路径::符号` 原样或只写路径都认)."""
    path, _sym = split_carrier(carrier)
    for cand in (_norm_path(carrier), path):
        if cand in entries:
            return entries[cand]
    return None


def _in_changed(carrier: str, changed: set[str]) -> bool:
    path, _sym = split_carrier(carrier)
    if path in changed:
        return True
    pre = path if path.endswith("/") else path + "/"
    return any(c.startswith(pre) for c in changed)


def touched(root: Path, base: str, git: Git = _git) -> list[Finding]:
    """`--touched --base <ref>`:登记表改动 ⇄ 号 ≥338 档案「动了哪些对象」节对账."""
    rc, _o = git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    if rc != 0:
        return [Finding("read_error", "_registry", f"取不到 `<ref>` = {base!r}(git rc={rc})")]
    rc, diff = git(root, "-c", "core.quotepath=false", "diff", "--name-only", "--no-renames", base)
    rc2, untracked = git(
        root, "-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard"
    )
    if rc != 0 or rc2 != 0:
        return [
            Finding(
                "read_error", "_registry", f"git diff / ls-files 出错(rc={rc}/{rc2}):{diff[-200:]}"
            )
        ]
    changed = {_norm_path(x) for x in (diff + "\n" + untracked).splitlines() if x.strip()}
    rc, _o = git(root, "cat-file", "-e", f"{base}:{REGISTRY_REL}")
    old_objs: list[Any] = []
    if rc == 0:
        rc, old_text = git(root, "show", f"{base}:{REGISTRY_REL}")
        if rc != 0:
            return [Finding("read_error", "_registry", f"读不了 {base}:{REGISTRY_REL}(rc={rc})")]
        old_objs, errs = parse_registry(old_text)
        if errs:
            return [Finding("read_error", "_registry", f"{base} 那一版登记表读不了:{errs[0].msg}")]
    new_objs, errs = load_registry(root)
    if errs:
        return errs
    old = {str(o.get("key")): o for o in old_objs if isinstance(o, dict)}
    new = {str(o.get("key")): o for o in new_objs if isinstance(o, dict) and o.get("key")}
    moved = [k for k, o in new.items() if k not in old or old[k].get("status") != o.get("status")]
    dic = _mod("dec_index_check")
    named: dict[str, dict[str, str]] = {}
    named_by: dict[str, list[str]] = {}
    out: list[Finding] = []
    for rel in sorted(changed):
        m = _DEC_PATH_RE.match(rel)
        if not m or int(m.group(1)) < OBJECT_DEC_FROM or not (root / rel).is_file():
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except OSError as e:
            out.append(Finding("read_error", "_registry", f"决策档案读不了:{rel}({e})"))
            continue
        sec = dic.objects_section(text)
        for k, entries in parse_object_section(sec or []).items():
            named.setdefault(k, {}).update(entries)
            named_by.setdefault(k, []).append(rel)
    for k in sorted(
        set(old) - set(new) - {"None"}
    ):  # 对象只许标退役,不许从登记表里消失(主会话 2026-11-23)
        out.append(
            Finding(
                "deleted_entry",
                k,
                f"相对 {base} 删掉了这条登记(原 status={old[k].get('status')})⇒ 改成 status: retired 并登退役名字,别删",
            )
        )
    for k in moved:
        if k not in named:
            st = new[k].get("status")
            was = old[k].get("status") if k in old else "(新增)"
            out.append(
                Finding(
                    "touched_unnamed",
                    k,
                    f"登记表 {was} → {st},本次改动里没有号 ≥{OBJECT_DEC_FROM} 的决策档案在「动了哪些对象」节点名它",
                )
            )
    for k, entries in named.items():
        if k not in new:
            out.append(
                Finding(
                    "dec_unknown_key",
                    k,
                    f"{' · '.join(named_by[k])} 点名了登记表里没有的 key",
                    named_by[k][0],
                )
            )
            continue
        short = sorted(
            c for c, concl in entries.items() if is_stay(concl) and not stay_reason_ok(concl)
        )
        if short:
            out.append(
                Finding(
                    "stay_reason_short",
                    k,
                    f"写了「不动」而理由不足 {STAY_WHY_MIN} 字:{' · '.join(short[:8])}",
                    named_by[k][0],
                )
            )
        missing = []
        for _kind, s in carriers_of(new[k]):
            concl = _carrier_said(entries, s)
            if concl is not None and is_stay(concl) and not stay_reason_ok(concl):
                continue  # 上一条已报(理由不足)· 不重复
            if _in_changed(s, changed):
                continue
            if concl is not None and stay_reason_ok(concl):
                continue
            missing.append(s)
        if missing:
            out.append(
                Finding(
                    "carrier_unaccounted",
                    k,
                    f"载体不在本次改动里、档案也没写「不动 + 理由」:{' · '.join(missing[:8])}",
                    named_by[k][0],
                )
            )
    return out


# ══════════════════════════════════════════════════════════════════════════════
# 只印:开发台账里点名退役对象的表行(§8.3 第 13 行)
# ══════════════════════════════════════════════════════════════════════════════


def doc_rows(objs: list[Any], root: Path = ROOT) -> list[str]:
    names: list[tuple[str, list[str]]] = []
    for o in objs:
        if isinstance(o, dict) and o.get("status") == "retired" and o.get("key"):
            ns = [
                str(o["key"]),
                str(o.get("name") or ""),
                *_strs(o, "scan_names"),
                *_strs(o, "said_as"),
            ]
            names.append((str(o["key"]), [n for n in ns if n.strip()]))
    out: list[str] = []
    for rel in DOC_ROW_FILES:
        try:
            lines = (root / rel).read_text(encoding="utf-8").splitlines()
        except OSError:
            out.append(f"{rel} · 读不了(没核)")
            continue
        for i, ln in enumerate(lines, 1):
            s = ln.strip()
            if not s.startswith("|") or set(s) <= set("|-: "):
                continue
            for key, ns in names:
                hit = next((n for n in ns if n in ln), None)
                if hit:
                    out.append(f"{rel}:{i} · `{key}`(「{hit}」)· {s[:140]}")
    return out


# ══════════════════════════════════════════════════════════════════════════════
# 入口
# ══════════════════════════════════════════════════════════════════════════════


def run(root: Path = ROOT, *, census: bool = False, base: str | None = None) -> list[Finding]:
    """结构核(+ 普查)(+ 改动对账)· 返回全部红(空 = 绿)· `dead_object_scan` 日跑调这一个."""
    objs, errs = load_registry(root)
    if errs:
        return errs
    out = check_structure(objs, root)
    if census:
        out += census_names(objs, root)[0]
        out += census_said(objs, root)[0]
    if base is not None:
        out += touched(root, base)
    return out


def render(findings: list[Finding], head: str) -> str:
    lines = [head]
    for code, label in CODE_LABEL.items():
        rows = [f for f in findings if f.code == code]
        if not rows:
            continue
        lines.append(f"  🔴 {label}({code} · {len(rows)})")
        for f in rows[:80]:
            lines.append(f"    `{f.key}` · {f.where + ' · ' if f.where else ''}{f.msg}")
        if len(rows) > 80:
            lines.append(f"    … 另 {len(rows) - 80} 条")
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# --selftest(每个红造一例必红 · 每个不红造一例必不红 · 真仓探针)
# ══════════════════════════════════════════════════════════════════════════════


def _w(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def _sample_repo(d: Path) -> None:
    """合成小仓:三个对象的载体都在(结构核全绿的基线)."""
    _w(d / "src" / "core" / "guard.py", "def floor_check(x):\n    return x\n\nLIMIT = 3\n")
    _w(
        d / "src" / "db" / "ports.py",
        "class Port:\n    def write(self):\n        pass\n\nTABLE = 'zz_table'\n",
    )
    _w(d / "src" / "db" / "migrations" / "v1.py", "old = 'zz_retired_ident'\n")
    _w(d / "config" / "guards.yaml", "desk:\n  floor: 1\n")
    _w(d / "docs" / "MAP-X.md", "# 地图\n\n正文。\n")


_SAMPLE_OBJS: list[dict[str, Any]] = [
    {
        "key": "zz.alive",
        "name": "活对象",
        "status": "in_force",
        "decided_by": "DEC-338",
        "summary": "现行对象",
        "aliases": ["活的"],
        "carriers": {
            "floor_key": ["src/core/guard.py::floor_check"],
            "write_port": ["src/db/ports.py::Port.write"],
            "table": ["src/db/ports.py::zz_table"],
            "config": ["config/guards.yaml::desk.floor"],
            "doc": ["docs/MAP-X.md"],
        },
    },
    {
        "key": "zz.halfway",
        "name": "半退对象",
        "status": "half",
        "decided_by": "DEC-338",
        "summary": "买入半退 · 持仓半留",
        "said_as": ["半退买入口"],
        "carriers": {"floor_key": ["src/core/guard.py::LIMIT"]},
        "retired_half": "买入那一半退役",
        "kept_half": "持仓那一半留着",
        "successor": "zz.alive",
        "restore_condition": "读数复核指向同一处",
    },
    {
        "key": "zz.gone",
        "name": "退役对象",
        "status": "retired",
        "decided_by": "DEC-338",
        "summary": "已退役对象",
        "scan_names": ["zz_retired_ident"],
        "said_as": ["鳗鲡退役说法"],
        "carriers": {"write_port": ["src/db/gone.py::gone_fn"]},
        "keep": [{"path": "src/db/migrations/", "why": "迁移是历史,不改写(铁律 35)"}],
        "successor": "zz.alive",
        "restore_condition": "读数复核指向同一处",
    },
]


def _clone(objs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return yaml.safe_load(yaml.safe_dump(objs, allow_unicode=True))


def _codes(fs: list[Finding]) -> set[str]:
    return {f.code for f in fs}


def _selftest_structure(d: Path, ok: Callable[[bool, str], None]) -> None:
    base = check_structure(_clone(_SAMPLE_OBJS), d)
    ok(not base, f"基线(三对象载体齐 · keep 合规)不红:{[f.msg for f in base][:3]}")

    def mut(fn: Callable[[list[dict[str, Any]]], Any]) -> set[str]:
        objs = _clone(_SAMPLE_OBJS)
        fn(objs)
        return _codes(check_structure(objs, d))

    ok("field" in mut(lambda o: o[0].pop("summary")), "第 1 行 · 缺必填字段 ⇒ 红")
    ok("field" in mut(lambda o: o[1].pop("kept_half")), "第 1 行 · half 缺 kept_half ⇒ 红")
    ok("field" in mut(lambda o: o[2].update(said_ass=["x"])), "第 1 行 · 拼错的字段 ⇒ 红")
    ok("status" in mut(lambda o: o[0].update(status="paused")), "第 1 行 · status 不在闭集 ⇒ 红")
    ok(
        "carrier_kind" in mut(lambda o: o[0]["carriers"].update(html=["docs/MAP-X.md"])),
        "第 1 行 · 载体类别不在闭集 ⇒ 红",
    )
    ok("dup_key" in mut(lambda o: o[1].update(key="zz.alive")), "第 1 行 · key 重复 ⇒ 红")
    ok(
        "carrier_missing" in mut(lambda o: o[0]["carriers"].update(doc=["docs/MAP-NONE.md"])),
        "第 2 行 · in_force 载体文件不在 ⇒ 红",
    )
    ok(
        "carrier_missing"
        in mut(lambda o: o[1]["carriers"].update(floor_key=["src/core/guard.py::NO_SUCH"])),
        "第 2 行 · half 载体 `::符号` 找不到定义 ⇒ 红",
    )
    ok(
        "carrier_missing"
        in mut(lambda o: o[0]["carriers"].update(write_port=["src/db/ports.py::Port.gone"])),
        "第 2 行 · `类.方法` 找不到 ⇒ 红",
    )
    ok(
        "carrier_missing" not in mut(lambda o: None),
        "第 3 行 · retired 载体文件不在(src/db/gone.py)⇒ 不因此红",
    )
    ok(
        "no_names" in mut(lambda o: (o[2].pop("scan_names"), o[2].pop("said_as"))),
        "第 6 行 · retired 两个名字都空 ⇒ 红",
    )
    ok(
        "no_names" in mut(lambda o: o[1].pop("said_as")),
        "第 6 行 · half 两个名字都空 ⇒ 红(退掉的那一半同样要可扫的名字)",
    )
    ok(
        "vague_said_as" in mut(lambda o: o[1].update(said_as=["清单"])),
        "第 7 行 · said_as 是冲突词 ⇒ 红",
    )
    ok(
        "vague_said_as" in mut(lambda o: o[1].update(said_as=["半退"])),
        "第 7 行 · said_as 少于 3 个汉字 ⇒ 红",
    )
    ok(
        said_as_problem("作战单元", {"作战单元": "自测冲突词"}) is not None
        and said_as_problem("作战单元编号", {"作战单元": "自测冲突词"}) is None,
        "第 7 行 · 冲突词表整条比(≥3 字的冲突词也拦 · 带搭配不拦)",
    )
    ok(
        "vague_said_as" not in mut(lambda o: o[1].update(said_as=["作战清单", "清单内"])),
        "第 7 行 · 带搭配的说法(作战清单 · 清单内)⇒ 不红",
    )
    ok(
        "keep" in mut(lambda o: o[2]["keep"][0].update(why="历史")),
        "第 8 行 · keep 理由 <10 字 ⇒ 红",
    )
    ok(
        "keep" in mut(lambda o: o[2]["keep"][0].update(path="src/nowhere/")),
        "第 8 行 · keep 前缀匹配不到现存文件 ⇒ 红",
    )
    objs, errs = parse_registry("version: 1\nobjects: [\n")
    ok(_codes(errs) == {"read_error"} and not objs, "第 12 行 · 登记表不是合法 yaml ⇒ 红")


def _write_registry(d: Path, objs: list[dict[str, Any]]) -> None:
    _w(
        d / REGISTRY_REL,
        yaml.safe_dump({"version": 1, "objects": objs}, allow_unicode=True, sort_keys=False),
    )


_SPEC_REL = "cowork-projects-source/scheduled-tasks/t/SKILL.md"


def _selftest_census(d: Path, ok: Callable[[bool, str], None]) -> None:
    objs = _clone(_SAMPLE_OBJS)
    objs[0]["said_as"] = ["活对象说法"]  # in_force 的 said_as 不进普查
    objs[0]["scan_names"] = ["zz_alive_ident"]  # in_force 的 scan_names 也不进普查
    objs[1]["scan_names"] = ["zz_half_ident"]  # half 只登退掉那一半特有的名字 ⇒ 命中即活引用
    objs[2]["keep"].append({"path": "docs/MAP-X.md", "why": "地图里的对照行留作防误用说明"})
    _write_registry(d, objs)
    _w(d / "src" / "fetch" / "live.py", "x = zz_retired_ident()\n# zz_retired_ident 已退役(🪦)\n")
    _w(d / "src" / "fetch" / "half.py", "a = zz_alive_ident\nb = zz_half_ident\n")
    _w(d / "docs" / "generated" / "JOBS.md", "| zz_retired_ident | job |\n")
    # 台账 #1419:带日期的事件记录 / 决策档案 / 审计回执是历史档案(当时的原值)⇒ 不算;不带日期的知识库正文照扫
    _w(
        d / "knowledge-base" / "system-decision-lessons" / "2026_11_29_000001_zz.md",
        "| 票 | 剧本 zz_retired_ident:#7 |\n",
    )
    _w(d / "docs" / "decisions" / "DEC-999-zz.md", "当时用 zz_retired_ident\n")
    _w(d / "docs" / "audits" / "receipts" / "R-zz.md", "zz_retired_ident\n")
    _w(d / "knowledge-base" / "mental-models" / "zz.md", "照 zz_retired_ident 做\n")
    reds, kept = census_names(objs, d)
    got_n = sorted(f.where for f in reds)
    ok(
        got_n
        == ["knowledge-base/mental-models/zz.md:1", "src/fetch/half.py:2", "src/fetch/live.py:1"],
        f"第 4 行 · 退役 / 半退标识符活引用 ⇒ 红(注释 / 墓碑 / 生成件 / 历史档案 · in_force 不算):{got_n}",
    )
    ok(
        any("src/db/migrations/v1.py:1" in k for k in kept),
        "第 4 行 · 落在 keep 前缀里 ⇒ 不红(另列)",
    )
    ok(not any(f.where.startswith(REGISTRY_REL) for f in reds), "第 4 行 · 登记表自己不扫")
    _w(
        d / _SPEC_REL,
        "# t\n\n正文 鳗鲡退役说法 照做。\n鳗鲡退役说法已退役。\n鳗鲡退役说法(DEC-338)。\n活对象说法照做。\n",
    )
    _w(d / "docs" / "SYSTEM_NOW.md", "# 现状\n\n鳗鲡退役说法照常有效。另一件事已退役。\n")
    _w(d / "docs" / "MAP-X.md", "# 地图\n\n鳗鲡退役说法照做。\n")
    _w(d / "src" / "fetch" / "card.py", 'MSG = "走半退买入口"\n')
    reds, kept = census_said(objs, d)
    got = sorted(f.where for f in reds)
    ok(_SPEC_REL + ":3" in got, "第 5 行 · spec 里退役说法那一句没有标记 ⇒ 红")
    ok(_SPEC_REL + ":4" not in got, "第 5 行 · 同一句带「已退役」⇒ 不红")
    ok(
        _SPEC_REL + ":5" not in got,
        "第 5 行 · 句子 40 字内写着对象的退役 DEC 号(机制族放过规则)⇒ 不红",
    )
    ok("docs/SYSTEM_NOW.md:3" in got, "第 5 行 · 标记在另一句(同一行)⇒ 照红(只认那一句)")
    ok("src/fetch/card.py:1" in got, "第 5 行 · half 对象的 said_as 在卡文案里 ⇒ 红")
    ok(_SPEC_REL + ":6" not in got, "第 5 行 · in_force 对象的 said_as 不进普查")
    ok(
        not any(w.startswith("docs/MAP-X.md") for w in got) and bool(kept),
        "第 5 行 · keep 前缀里 ⇒ 不红(另列)",
    )
    ok(not any(w.startswith(REGISTRY_REL) for w in got), "第 5 行 · 登记表自己不扫")
    arr = _mod("audit_rule_registry")
    raw = arr.scan(d, [{"key": "zz.gone", "retired_phrases": ["鳗鲡退役说法"], "exempt": []}])
    ok(
        any(h.path == _SPEC_REL and h.line == 5 for h in raw),
        "第 5 行 · 反向:不加机制族放过规则时 DEC 号那一句会红(证明放过规则真接上了)",
    )
    ok(
        getattr(arr, "is_annotated").__name__ == "is_annotated",  # noqa: B009
        "第 5 行 · 普查结束后审计器判据已还原",
    )


def _g(d: Path, *args: str) -> str:
    rc, out = _git(d, *args)
    if rc != 0:
        raise RuntimeError(f"git {' '.join(args)} rc={rc}:{out[-200:]}")
    return out.strip()


_DEC_HEAD = (
    "# DEC-{n} · 自测\n\n## 1.7 · 动了哪些对象 · 逐载体结论\n\n{body}\n\n## 2 · 下一节\n\n正文。\n"
)


def _selftest_touched(ok: Callable[[bool, str], None]) -> None:
    g = Path(tempfile.mkdtemp(prefix="aor_touched_"))
    try:
        _sample_repo(g)
        _write_registry(g, _clone(_SAMPLE_OBJS))
        _g(g, "init", "-q", "-b", "main")
        _g(g, "config", "user.email", "t@example.invalid")
        _g(g, "config", "user.name", "t")
        _g(g, "add", "-A")
        _g(g, "commit", "-q", "-m", "base")
        base = _g(g, "rev-parse", "HEAD")

        def case(objs: list[dict[str, Any]] | None, files: dict[str, str]) -> set[str]:
            _g(g, "checkout", "-q", "--", ".")
            _g(g, "clean", "-qfd")
            if objs is not None:
                _write_registry(g, objs)
            for rel, text in files.items():
                _w(g / rel, text)
            return _codes(touched(g, base))

        retire = _clone(_SAMPLE_OBJS)
        retire[0]["status"] = "retired"
        alive = [
            "src/core/guard.py::floor_check",
            "src/db/ports.py::Port.write",
            "src/db/ports.py::zz_table",
        ]
        stay_all = "\n".join(
            f"  - `{c}` —— 不动:自测里这个载体照旧不用改"
            for c in (*alive, "config/guards.yaml::desk.floor", "docs/MAP-X.md")
        )
        dec = "docs/decisions/DEC-338-zz-selftest-2026-11-23.md"
        ok(not case(None, {}), "第 9 行反向 · 登记表没动 ⇒ 不红")
        ok("touched_unnamed" in case(retire, {}), "第 9 行 · 改了 status 而档案没点名 ⇒ 红")
        added = [*_clone(_SAMPLE_OBJS), {**_clone(_SAMPLE_OBJS)[0], "key": "zz.newcomer"}]
        ok("touched_unnamed" in case(added, {}), "第 9 行 · 新增对象而档案没点名 ⇒ 红")
        old_dec = "docs/decisions/DEC-337-zz-selftest-2026-11-23.md"
        body_ok = f"- `zz.alive`(retired)\n{stay_all}"
        ok(
            "touched_unnamed" in case(retire, {old_dec: _DEC_HEAD.format(n=337, body=body_ok)}),
            f"第 9 行 · 号 <{OBJECT_DEC_FROM} 的档案点名不算 ⇒ 照红",
        )
        ok(
            not case(retire, {dec: _DEC_HEAD.format(n=338, body=body_ok)}),
            "第 9 / 10 行反向 · 档案点名且每个载体都写了「不动 + 理由」⇒ 不红",
        )
        ok(
            "carrier_unaccounted"
            in case(retire, {dec: _DEC_HEAD.format(n=338, body="- `zz.alive`(retired)")}),
            "第 10 行 · 点名了而载体没动也没写理由 ⇒ 红",
        )
        short = (
            f"- `zz.alive`(retired)\n{stay_all.replace('不动:自测里这个载体照旧不用改', '不动:没')}"
        )
        ok(
            case(retire, {dec: _DEC_HEAD.format(n=338, body=short)}) == {"stay_reason_short"},
            f"第 10 行 · 「不动」理由 < {STAY_WHY_MIN} 字 ⇒ 红(stay_reason_short · 不重复报未交代)",
        )
        ok(
            "stay_reason_short"
            in case(
                retire,
                {
                    dec: _DEC_HEAD.format(
                        n=338, body=f"{body_ok}\n  - `src/core/guard.py::floor_check` —— 不动:短"
                    ),
                    "src/core/guard.py": "def floor_check(x):\n    return -x\n\nLIMIT = 3\n",
                },
            ),
            "第 10 行 · 载体虽在改动里,档案写「不动」而理由不足 10 字 ⇒ 照红",
        )
        gone = [o for o in _clone(_SAMPLE_OBJS) if o["key"] != "zz.halfway"]
        ok(
            case(gone, {}) == {"deleted_entry"},
            "第 9 行补 · 相对基点删掉了一条登记 ⇒ 红(对象只许标退役)",
        )
        moved_only = _clone(_SAMPLE_OBJS)
        moved_only[0]["carriers"]["doc"] = ["docs/MAP-X.md", "src/core/guard.py"]
        ok(not case(moved_only, {}), "第 9 行反向 · 只改载体清单不改 status ⇒ 不要求点名")
        part = "- `zz.alive`(retired)\n  - `config/guards.yaml::desk.floor` · `docs/MAP-X.md` —— 不动:自测里这两个载体照旧不用改"
        ok(
            not case(
                retire,
                {
                    dec: _DEC_HEAD.format(n=338, body=part),
                    "src/core/guard.py": "def floor_check(x):\n    return -x\n\nLIMIT = 3\n",
                    "src/db/ports.py": "class Port:\n    def write(self):\n        return 1\n\nTABLE = 'zz_table'\n",
                },
            ),
            "第 10 行反向 · 载体真在本次改动里 + 其余写了不动 ⇒ 不红",
        )
        ok(
            "dec_unknown_key"
            in case(
                None,
                {
                    dec: _DEC_HEAD.format(
                        n=338, body="- `zz.nobody`(retired)\n  - `x.py` —— 改了:删"
                    )
                },
            ),
            "第 11 行 · 档案点名了登记表里没有的 key ⇒ 红",
        )
        ok(
            not case(None, {dec: _DEC_HEAD.format(n=338, body="- 无")}),
            "第 11 行反向 · 档案写「- 无」⇒ 不红",
        )
        _g(g, "checkout", "-q", "--", ".")
        ok(_codes(touched(g, "no-such-ref-zz")) == {"read_error"}, "第 12 行 · <ref> 取不到 ⇒ 红")
        _w(g / REGISTRY_REL, "version: 1\nobjects: [\n")
        ok(_codes(touched(g, base)) == {"read_error"}, "第 12 行 · 登记表读不了 ⇒ 红")
        ok(
            _codes(touched(g, base, git=lambda *_a: (128, "fatal: boom"))) == {"read_error"},
            "第 12 行 · git 出错 ⇒ 红",
        )
    finally:
        shutil.rmtree(g, ignore_errors=True)


def _selftest_doc_rows(d: Path, ok: Callable[[bool, str], None]) -> None:
    _w(
        d / "docs" / "SYSTEM_SELF_CHECKS.md",
        "| 能力 | 载体 |\n|---|---|\n| 老检查 | `zz_retired_ident` |\n| 新检查 | `floor_check` |\n",
    )
    rows = doc_rows(_clone(_SAMPLE_OBJS), d)
    ok(
        len([r for r in rows if r.startswith("docs/SYSTEM_SELF_CHECKS.md:3")]) == 1
        and not any(":4 " in r for r in rows),
        f"第 13 行 · 点名退役对象的表行印出(只此一行):{rows}",
    )
    ok(
        not any(f.code not in ("live_name", "live_said") for f in run(d)),
        "第 13 行 · --doc-rows 只印不红(结构核不因台账行变红)",
    )


def _selftest_real_repo(ok: Callable[[bool, str], None]) -> None:
    """真仓探针:一个肯定存在的东西数得到 · 一个随机串数不到(扫描面塌了也会是绿 ⇒ 这两条钉住)."""

    def ret(**kw: Any) -> dict[str, Any]:
        return {"key": "zz.probe", "status": "retired", "decided_by": "DEC-338", **kw}

    rc = _mod("retire_check")
    files = rc._iter_files(ROOT)
    reds, _k = census_names([ret(scan_names=["quick_check"])], ROOT, files)
    ok(len(reds) >= 1, f"真仓探针 · `quick_check` 活引用 {len(reds)} 条(≥1)")
    reds, _k = census_names([ret(scan_names=["zz_no_such_symbol_w9_7f2c"])], ROOT, files)
    ok(not reds, "真仓探针 · 随机标识符 0 条")
    d = Path(tempfile.mkdtemp(prefix="aor_probe_"))
    try:
        shutil.copy(ROOT / "CLAUDE.md", d / "CLAUDE.md")
        reds, _k = census_said([ret(said_as=["执行官"])], d)
        ok(len(reds) >= 1, f"真仓探针 · 真 CLAUDE.md 里「执行官」{len(reds)} 句(≥1)")
        reds, _k = census_said([ret(said_as=["鳗鲡蝾螈乙丙"])], d)
        ok(not reds, "真仓探针 · 随机说法 0 句")
    finally:
        shutil.rmtree(d, ignore_errors=True)
    # 冲突词小表还对得上现行规则正文吗(只提示 · 不让规则文字改写把自测弄红)
    try:
        arr = _mod("audit_rule_registry")
        texts = " ".join(
            str(r.get("text") or "") for r in arr.load_registry() if r.get("status") == "in_force"
        )
        stale = [w for w in CONFLICT_WORDS if w not in texts]
        print(f"  ℹ️ 冲突词小表 {len(CONFLICT_WORDS)} 个 · 现行规则正文里已不出现的:{stale or '无'}")
    except Exception as e:  # noqa: BLE001 · 只提示
        print(f"  ℹ️ 冲突词小表没核(读不了规则登记表:{type(e).__name__})")


def _selftest_round2(ok: Callable[[bool, str], None]) -> None:
    """第二轮回修(评审 W9-review · 主会话必改清单)各造一例:改之前放过 / 崩,改之后红 / 不崩(干净的合成小仓)."""
    d = Path(tempfile.mkdtemp(prefix="aor_selftest_r2_"))
    try:
        _sample_repo(d)
        _selftest_round2_in(d, ok)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _selftest_round2_in(d: Path, ok: Callable[[bool, str], None]) -> None:
    objs = _clone(_SAMPLE_OBJS)
    _write_registry(d, objs)

    def live(rel: str, text: str) -> list[str]:
        _w(d / rel, text)
        try:
            return [f.where for f in census_names(objs, d)[0] + census_said(objs, d)[0]]
        finally:
            (d / rel).unlink()

    ok(live(_SPEC_REL, "# t\n\n## `zz_retired_ident` 用法\n") == [f"{_SPEC_REL}:3"],
       "第 4 行 · markdown 标题里的退役标识符是活引用(必改 1a)")  # fmt: skip
    ok(live("tests/unit/test_q_retired.py", "zz_retired_ident()\n") == ["tests/unit/test_q_retired.py:1"],
       "第 4 行 · 文件名带 _retired 的测试照扫(按路径段排除 · 必改 1b)")  # fmt: skip
    ok(live("CLAUDE.md", "调 zz_retired_ident\n") == ["CLAUDE.md:1"],
       "第 4 行 · 文档面 CLAUDE.md 进标识符普查(必改 1c)")  # fmt: skip
    ok(live("scripts/t.py", 'M = "鳗鲡退役说法"\n') == ["scripts/t.py:1"],
       "第 5 行 · scripts/ 进中文说法普查(必改 1c)")  # fmt: skip
    ok(live("src/fetch/e.py", "log('退役') or zz_retired_ident()\n") == ["src/fetch/e.py:1"],
       "第 4 行 · 代码部分带「退役」字样照算活引用(必改 1d)")  # fmt: skip
    ok(live("src/fetch/e.py", "assert not hasattr(m, 'zz_retired_ident')\n") == [],
       "第 4 行反向 · 钉不许回来的反向断言不算活(必改 1d)")  # fmt: skip
    ok(live(_SPEC_REL, "# t\n\n鳗鲡退役说法照做。(见 DEC-338 的另一件事)\n") == [f"{_SPEC_REL}:3"],
       "第 5 行 · 档案号写在另一句 ⇒ 照红(只认那一句 · 必改 3)")  # fmt: skip
    bad_keep = _clone(_SAMPLE_OBJS)
    bad_keep[2]["keep"] = [{"path": "src/db/mig", "why": "迁移是历史,不改写(铁律 35)"}]
    ok("keep" in _codes(check_structure(bad_keep, d)), "第 8 行 · keep 裸前缀 ⇒ 红(必改 2)")
    broken = [*_clone(_SAMPLE_OBJS), {k: v for k, v in _SAMPLE_OBJS[2].items() if k != "key"}]
    try:
        got = _codes(check_structure(broken, d)) | {
            f.code for f in census_names(broken, d)[0] + census_said(broken, d)[0]
        }
        ok("field" in got, "第 1 行 · 缺 key 的条目出结构核红 · 普查不崩(必改 4)")
    except Exception as e:  # noqa: BLE001 · 自测里崩 = 失败
        ok(False, f"第 1 行 · 缺 key 的条目让普查崩了:{type(e).__name__}")
    sec = parse_object_section(
        ["- `zz.a`(retired)", "  - `a.py` —— 不动:原因是 `b.py` 已经处理过了"]
    )
    ok(
        set(sec.get("zz.a", {})) == {"a.py"} and stay_reason_ok(sec["zz.a"]["a.py"]),
        "第 10 行 · 「不动」理由里带反引号照算理由(必改 5)",
    )
    with contextlib.redirect_stdout(io.StringIO()):
        rc = main(["--base", "HEAD", "--root", str(d)])
    ok(rc == 2, "第 12 行 · --base 不带 --touched ⇒ 参数错误(评审另报 7)")


#: selftest 真跑到的每一项(行为表第 14 行 · 用例钉项数:删掉一个 `ok(...)` 就红)
SELFTEST_LOG: list[str] = []
#: 项数(加 / 删自测项时同改这个数 —— 它就是为了让「悄悄删一项」看得见)
SELFTEST_EXPECTED = 66


def selftest() -> bool:
    bad = 0
    SELFTEST_LOG.clear()

    def ok(cond: bool, name: str) -> None:
        nonlocal bad
        print(("  ✅ " if cond else "  ❌ ") + name)
        SELFTEST_LOG.append(name)
        bad += 0 if cond else 1

    d = Path(tempfile.mkdtemp(prefix="aor_selftest_"))
    try:
        _sample_repo(d)
        _selftest_structure(d, ok)
        _selftest_census(d, ok)
        _selftest_doc_rows(d, ok)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    _selftest_round2(ok)
    _selftest_touched(ok)
    _selftest_real_repo(ok)
    print(f"[selftest] {'PASS' if not bad else f'FAIL · {bad} 项'}")
    return not bad


def main(argv: list[str] | None = None) -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description="对象登记表审计(W9 · DEC-338)")
    ap.add_argument("--census", action="store_true", help="结构核 + 活引用普查")
    ap.add_argument("--touched", action="store_true", help="结构核 + 改动对账(要 --base)")
    ap.add_argument("--base", default=None, help="与 --touched 合用:对照的 git ref")
    ap.add_argument("--doc-rows", action="store_true", help="只印开发台账里点名退役对象的表行")
    ap.add_argument("--selftest", action="store_true", help="反向自测")
    ap.add_argument("--root", default=str(ROOT), help="仓根(缺省 = 本脚本所在的仓)")
    ap.add_argument(
        "--json", action="store_true", help="机器读:{findings: [...], objects: n}(日跑子进程读它)"
    )
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if a.selftest:
        return 0 if selftest() else 3
    objs, errs = load_registry(root)
    if a.doc_rows:
        rows = doc_rows(objs, root)
        print(f"[doc-rows] 点名 retired 对象的表行 {len(rows)} 条(只印 · 不红)")
        for r in rows:
            print("  " + r)
        return 0
    if a.touched and not a.base:
        print("--touched 要配 --base <ref>")
        return 2
    if a.base and not a.touched:  # 第二轮回修 · 评审 D1:写错就静默的口子
        print("--base 只与 --touched 合用(单给 --base 不会做改动对账)")
        return 2
    findings = errs or run(root, census=a.census, base=a.base if a.touched else None)
    if a.json:
        print(
            json.dumps(
                {"objects": len(objs), "findings": [asdict(f) for f in findings]},
                ensure_ascii=False,
            )
        )
        return 1 if findings else 0
    n_by = {
        s: sum(1 for o in objs if isinstance(o, dict) and o.get("status") == s) for s in STATUSES
    }
    mode = " + 普查" if a.census else ""
    mode += f" + 改动对账(--base {a.base})" if a.touched else ""
    head = (
        f"[audit_object_registry] 结构核{mode} · 对象 {len(objs)} 个"
        f"(in_force {n_by['in_force']} · half {n_by['half']} · retired {n_by['retired']})· 红 {len(findings)}"
    )
    print(render(findings, head))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
