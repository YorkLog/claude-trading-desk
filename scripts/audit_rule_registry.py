"""规则登记表扫描器 —— 退役说法在全部 LLM 载体里出现即红(2026-10-20 · 设计稿 DESIGN-2026-10-20 §3 M1).

单一真相 = `config/rule_registry.yaml`(每条规则的现行说法 + 退役说法)。扫描面:
  ① 定时任务 spec 与共享身份件 `cowork-projects-source/scheduled-tasks/**/*.md`(不含 `_archive/` `_retired/`)
  ② 技能簇源 `backups/skills_global/clusters/**/*.md`(插件目录是它的生成物,不重复扫)
  ⑧ 定时任务 stub `backups/layer1_stubs/**/SKILL.md`(含 frontmatter `description` · 不含 `_retired/` · 2026-10-29 A25)
  ②′ 现状 / 契约 / 地图 / 说明书(`DOC_FILES` · 2026-10-26 补 · 用户(略)):
     `CLAUDE.md` · `docs/SYSTEM_NOW.md` · `docs/SYSTEM_SOUL.md` · `docs/MAP-*.md` · `docs/USER_GUIDE.md` —— 投资会话 / 用户照着读的现状文字。
     实证:10-26 线规模门槛上线后 SYSTEM_NOW §2(决策必读)仍写「主攻线封板 ≥8」· CLAUDE.md 哲学 7 仍写「所属 = 票的主簇」(DEC-306 已取代)
     · 地图三处「追高减分」(证据包早印「追高读数 · 只印不闸」)—— 扫描面不含它们,一处都没报。
     这几份里旧说法常以「防误用对照」出现(「旧 → 新」· 🪦 墓碑行 · 「旧文里的『…』还生效 | 已随 DEC-287 整组取代」),
     ⇒ 命中处**同一句**写着明确的历史 / 退役标记(`_DOC_LINE_MARKERS`)或旧句后(同一句内)接「→ / ⇒」= 注释;其余命中报红。
     `SELF_CHECKS` / `AUDIT_PLAYBOOK` 是开发台账(记的就是历史),不扫;`HANDOFF_SEMANTICS` 自 DEC-314 B-3 起进文档面;
     `DEC_INDEX` 只扫「现行读法 →」指针所在的那一句(见下)。
  ③ `src/**/*.py` 的字符串文案(AST 取字符串常量:MCP 说明 / 报错 · 飞书卡 · 证据包 · 快核与写口拒收文案 …)——
     docstring 在 `src/mcp_servers/` 算 `mcp`(可能就是工具说明);别处的 docstring 与全部 `#` 注释算 `src-note`(DEC-314 B-3 · 改闸的人第一眼读的);
     `src/db/migrations/` 不扫(迁移是历史)(2026-10-20 扩面 · 用户(略))
  ④ 测试里**正向断言**退役说法(`"<句>" in …` · `not in` 不算)—— 那是测试在保护残留(10-20 test_dec212 实例)
  ⑤ 🔴 **已退役机制族**(`retired_mechanisms` · DEC-301 A5 / M1 · 2026-10-22):一个**制度**退役(预注册 · 周会裁决 · 先观察 N 天 ·
     Cowork Project)之后,「等它之后再做的另一半」会以承诺句挂在原处、永远没人做 —— 这一族**连代码注释与 docstring 一起扫**
     (挂起的另一半多半写在注释里:10-22 全量清单 15 条里 8 条在注释)· 也扫 `config/*.yaml` · `tests/**` · 文档面(②′ 同一组 ·
     DEC-314 B-3 补 · T4 C-10「机制族扫描面反而比退役说法少两面」);句子 ±40 字内写着该机制的退役 DEC 号、
     或带退役标记词、或写成「翻案门 + 原结论的数」⇒ 当防误用说明放过
  ⑦ 知识库 `knowledge-base/**/*.md`(DEC-314 终审 4a · 2026-10-29 · kind `kb`):庭 / 周会必引的生产面,口径同文档面(同一句判 ·
     墓碑节整节放过),不进方法库判定句检查;`archive/` · `audit-history/` 不扫,件头横幅写「冻结快照」/「不是下注口径」的整份
     (含它的 `<名>_sections/` 分节目录)不扫 —— 那是当时的原文 / 研究层类比(常量 `KB_DIR` 旁的注释写全口径)

🔴 **DEC-314 B-3 / B-4 / B-5 / B-6 补盲(2026-10-29 · 设计稿 `DESIGN-2026-10-29-rule-single-home-root-fix.md` §2 D3 ~ D7)**:
  · **退役句式** `retired_patterns`(正则 · 作用于 `plain()` 归一后的**单行**文本 · 与 `retired_phrases` 并行扫同一套面)——
    抓同义改写(插括号 · 换数字 · 换语序):「前 18 名是默认买」登的是「前 N 名」、「仓位 −20%/条」登的是「慢反证 −20% / 条」,逐字扫不中。
  · **同行退役标记只放过同一句**:原先文档面「同一行有退役标记词 ⇒ 整行放过」(T1 E 盲区 ①:`SYSTEM_SOUL` 长行一处「取代」
    让同行另一句活残留 0 命中)。现在只看**命中处所在的那一句**。🔑 **「一句」的定义**(`sentence_spans`):
    在括号深度 0 处按 `。` `;` `;` 与「两侧至少一侧带空白的 `·`」分句;`|`(表格分格)不论深度一律分句并把深度清零;
    括号 = `(` `(` `[` `「` `『` `【` `“` `‘` 及其闭合 —— 括号里的「· 已退役」算它所在那一句(「旧句(DEC-212 · 已退役)」是一句)。
    退役说法若本身跨了分隔符(登记句里带 ` · `),「那一句」= 它覆盖到的全部分句。spec / 代码面的前后窗(`_ANNOTATION_WINDOW`)同样截在这一句内。
  · **扫描面补**(每一面 selftest 造一条):技能簇 `evals/*.json`(JSON 字符串值 · 报原始行号)· `src/**/*.py` 的 docstring 与 `#` 注释
    (kind `src-note` · MCP 模块的 docstring 照旧算 `mcp`)· `tests/**/*.py` 的 docstring / 注释 / `assert` 失败文案(kind `test-note`)·
    `docs/DEC_INDEX.md` 里「现行读法 →」「现行 →」指针**所在的那一句**(kind `dec-index` · 档案正文其余句子照旧不扫)·
    `docs/HANDOFF_SEMANTICS.md`(文档面)· `config/**/*.yaml` 的注释与字符串值(`rule_registry.yaml` 自己除外 · kind `config`)。
    `docs/archive/` · `_archive/` · `_retired/` · `migrations/` · DEC 档案正文 · `docs/audits/` 照旧不扫。
  · **原语核**(`check_primitives` · D5):规则 `primitives`(函数名 / 常量名)在 `src/**` 的每个使用点(AST `Name.id` / `Attribute.attr`
    · 不含 def / 赋值 / import 定义处)都要挂在该规则下:`<路径>::<所在函数>` 进 `enforced_at`(所在函数链上任一层登记即可 ·
    模块级使用点要求该文件路径进 `enforced_at`)∧ 文件里有 `# rule:<key>` —— 缺一 ⇒ 红「未登记的执行点」;原语在 src 里既无定义也无使用点 ⇒ 红。
  · **DEC §1.6 节核**(D6 · 号 ≥ 314):`## 1.6 · 改了哪些规则 · 逐个执行点结论`。全量模式:缺节 · key 不在登记表 · 列出的执行点不属于该 key 的
    `enforced_at` · key 下没列执行点 ⇒ 红;「待施工」· 结论认不出 · 「不用改」没写理由 · `enforced_at` 没列全 ⇒ ⚠️ 只提示。
    `--staged`(提交前钩子用)只对两种暂存的 DEC 档案把这些 ⚠️ 全部升红(2026-11-12 收窄 · `staged_strict_decs`):
    ① 本次**新增**的档案(暂存状态 A)② 旧档案里 **§1.6 小节本身的文字**本次有改动(`git diff --cached -U0` 的改动行落在
    §1.6 小节范围内 · `d16_touched`)。只改了别处(横幅 · 别的小节)的旧档案 ⇒ §1.6 照全量口径只提示、不红 —— 旧档案
    预知不了之后才新建的执行点,给它加一行横幅不该补一整串回填(11-12 四份旧档案加横幅红 15 处、补 31 行的教训)。
    新档案照旧必须列全它点名规则的全部 `enforced_at`(不放松);git 读不到暂存区 / 读不到某份的改动 ⇒ 按严格核(fail-closed)。
  · **复审读数**(D7 · `--review-due` · 只印不红):`reviewed_on` 之后 `enforced_at` / 原语所在文件的 git 最后修改日期更晚 ⇒ 待复审。

用法:
    uv run python scripts/audit_rule_registry.py                      # 扫全仓 · 有红 exit 1
    uv run python scripts/audit_rule_registry.py --staged             # 同上 + 暂存的新增 DEC / §1.6 本次有改的旧 DEC(号 ≥314)§1.6 严格核(提交前钩子)
    uv run python scripts/audit_rule_registry.py --list-unregistered  # 只列原语的未登记执行点(key · 文件 · 函数 · 行)
    uv run python scripts/audit_rule_registry.py --review-due         # 复审读数(只印)
    uv run python scripts/audit_rule_registry.py --selftest           # 反向自测(造命中必红 · 合法写法不误报)

只读、零副作用。读到 0 条时先跑 --selftest(铁律 47.2 #3)。
"""

from __future__ import annotations

import argparse
import ast
import datetime as _dt
import functools
import importlib.util
import io
import json
import keyword
import re
import subprocess
import sys
import tempfile
import tokenize
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "config" / "rule_registry.yaml"
#: 对象登记表(W9 · DEC-338):它的 `said_as` 本来就登着退役叫法 —— 与本登记表同样不当配置载体扫、不进机制族扫描
OBJECT_REGISTRY = ROOT / "config" / "object_registry.yaml"
_REGISTRY_NAMES = (REGISTRY.name, OBJECT_REGISTRY.name)
_SKIP_PARTS = {"_archive", "_retired", "__pycache__", "archive", "migrations"}
#: 正向断言:`"<字面量>" in <名字>` —— `" not in` 不匹配(反向守卫是好的)
_POS_ASSERT_RE = re.compile(r"\"([^\"\n]+)\"\s+in\s+[\w(]")
_SPEC_DIR = ("cowork-projects-source", "scheduled-tasks")
_CLUSTER_DIR = ("backups", "skills_global", "clusters")
#: ⑧ 定时任务 stub(`~/.claude/scheduled-tasks/<task>/SKILL.md` 的 git 镜像 · 定时会话开场先读的那一份 · 含 frontmatter
#:   `description`)—— AUDIT-2026-10-29 A25:`weekly_review` 的 description「读方只用五把尺」是已登记的退役说法却扫不到
_STUB_DIR = ("backups", "layer1_stubs")


@dataclass(frozen=True)
class Hit:
    rule: str
    phrase: str
    path: str
    line: int
    #: spec / skill / stub / eval / doc / dec-index / mcp / src / src-note / test / test-note / config / kb
    kind: str
    snippet: str


def load_mechanisms(path: Path = REGISTRY) -> list[dict[str, Any]]:
    """`retired_mechanisms`(DEC-301 M1)· 每条 {key, name, retired_by, successor, hang_phrases}."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    mechs = list(data.get("retired_mechanisms") or [])
    for m in mechs:
        if (
            not m.get("key")
            or not m.get("retired_by")
            or not m.get("successor")
            or not m.get("hang_phrases")
        ):
            raise ValueError(
                f"rule_registry · retired_mechanisms 条目缺 key / retired_by / successor / hang_phrases:{m.get('key')!r}"
            )
    return mechs


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _str_list(r: dict[str, Any], fld: str) -> list[str]:
    v = r.get(fld)
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError(f"rule_registry · `{r.get('key')}` 的 {fld} 必须是列表:{v!r}")
    return [str(x) for x in v]


def validate_rule_fields(r: dict[str, Any]) -> None:
    """纯函数(会把 yaml 解析成 date 的 `reviewed_on` 原地转成 'YYYY-MM-DD'):DEC-314 B-1 三个新字段的格式核.

    - `retired_patterns`:正则字符串列表 · 编译失败 / 能匹配空串 ⇒ ValueError(匹配空串的句式会在每一行报命中)
    - `primitives`:Python 标识符列表(函数名或常量名 · 不许关键字)
    - `reviewed_on`:YYYY-MM-DD 或缺(yaml 不加引号会解析成 date · 照收)
    三个字段缺省都合法(向后兼容)。
    """
    key = r.get("key")
    for p in _str_list(r, "retired_patterns"):
        try:
            rx = re.compile(p)
        except re.error as e:
            raise ValueError(
                f"rule_registry · `{key}` retired_patterns 正则编译失败:{p!r} · {e}"
            ) from e
        if rx.search("") is not None:
            raise ValueError(
                f"rule_registry · `{key}` retired_patterns 能匹配空串(每一行都会命中):{p!r}"
            )
    for s in _str_list(r, "primitives"):
        if not s.isidentifier() or keyword.iskeyword(s):
            raise ValueError(f"rule_registry · `{key}` primitives 不是合法的 Python 标识符:{s!r}")
    th = r.get(
        "text_history"
    )  # [{on: YYYY-MM-DD, why: 改的原因, old: 旧说法(可选)}] · registry_diff 认它
    if th is not None and (
        not isinstance(th, list)
        or not all(isinstance(x, dict) and str(x.get("why") or "").strip() for x in th)
    ):
        raise ValueError(
            f"rule_registry · `{key}` text_history 须是 [{{on, why, old?}}] 列表且每项写 why"
        )
    ro = r.get("reviewed_on")
    if ro is None:
        return
    if isinstance(ro, _dt.datetime):
        raise ValueError(f"rule_registry · `{key}` reviewed_on 只写日期 YYYY-MM-DD:{ro!r}")
    if isinstance(ro, _dt.date):
        r["reviewed_on"] = ro.isoformat()
        return
    if not (isinstance(ro, str) and _DATE_RE.match(ro)):
        raise ValueError(f"rule_registry · `{key}` reviewed_on 须为 YYYY-MM-DD:{ro!r}")
    try:
        _dt.date.fromisoformat(ro)
    except ValueError as e:
        raise ValueError(f"rule_registry · `{key}` reviewed_on 不是有效日期:{ro!r}") from e


def load_registry(path: Path = REGISTRY) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules = list(data.get("rules") or [])
    keys = [r.get("key") for r in rules]
    if len(keys) != len(set(keys)):
        raise ValueError(f"rule_registry · key 重复:{sorted(k for k in keys if keys.count(k) > 1)}")
    for r in rules:
        if not r.get("key") or not r.get("text") or r.get("status") not in ("in_force", "retired"):
            raise ValueError(f"rule_registry · 条目缺 key / text / status:{r.get('key')!r}")
        validate_rule_fields(r)
    return rules


def _iter_files(base: Path, pattern: str) -> list[Path]:
    if not base.exists():
        return []
    return sorted(p for p in base.rglob(pattern) if not (_SKIP_PARTS & set(p.parts)))


#: AST / 源码缓存:键含 mtime 与大小(同一路径被改写后不读旧树 · selftest 会改写同一文件)
_PARSE_CACHE: dict[tuple[str, int, int], tuple[str, ast.Module | None]] = {}


def _parsed(f: Path) -> tuple[str, ast.Module | None]:
    st = f.stat()
    ck = (str(f), st.st_mtime_ns, st.st_size)
    hit = _PARSE_CACHE.get(ck)
    if hit is None:
        src = f.read_text(encoding="utf-8")
        try:
            tree: ast.Module | None = ast.parse(src)
        except SyntaxError:  # pragma: no cover · 语法错另有守卫
            tree = None
        hit = _PARSE_CACHE[ck] = (src, tree)
    return hit


def _docstring_nodes(tree: ast.AST) -> list[ast.Constant]:
    out: list[ast.Constant] = []
    for n in ast.walk(tree):
        body = getattr(n, "body", None)
        if (
            isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            out.append(body[0].value)
    return out


@functools.lru_cache(maxsize=16)
def _parse_src(src: str) -> ast.Module | None:
    """解析源文本(按文本缓存 —— 钩子对同一份新内容先后调 scan_text / check_primitives_file 只解析一次)."""
    try:
        return ast.parse(src)
    except SyntaxError:  # pragma: no cover · 语法错另有守卫
        return None


def _py_strings(tree: ast.Module, keep_docstrings: bool) -> list[tuple[int, str]]:
    """字符串常量(含 f-string 里的字面段 · 隐式拼接已合并);docstring 按 keep_docstrings 取舍 · 返回 (行号, 串)."""
    docs = set() if keep_docstrings else {id(c) for c in _docstring_nodes(tree)}
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if (
            isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and n.value
            and id(n) not in docs
        ):
            out.append((n.lineno, n.value))
    return out


def _src_texts(files: list[Path], keep_docstrings: bool) -> list[tuple[Path, int, str]]:
    """字符串常量(按文件 · 见 `_py_strings`)."""
    out: list[tuple[Path, int, str]] = []
    for f in files:
        _src, tree = _parsed(f)
        if tree is not None:
            out += [(f, ln, v) for ln, v in _py_strings(tree, keep_docstrings)]
    return out


def _py_comments(src: str) -> list[tuple[int, str]]:
    """`#` 注释(tokenize 取 · 字符串里的 # 不算)· 返回 (行号, 注释正文)."""
    out: list[tuple[int, str]] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                out.append((tok.start[0], tok.string.lstrip("#").strip()))
    except (tokenize.TokenError, SyntaxError):  # pragma: no cover · 语法错另有守卫
        pass
    return out


def _py_notes(f: Path, *, docstrings: bool, assert_msgs: bool) -> list[tuple[int, str]]:
    """开发者读的文字(按文件 · 见 `_py_notes_src`)."""
    src, tree = _parsed(f)
    return _py_notes_src(src, tree, docstrings=docstrings, assert_msgs=assert_msgs)


def _py_notes_src(
    src: str, tree: ast.Module | None, *, docstrings: bool, assert_msgs: bool
) -> list[tuple[int, str]]:
    """开发者读的文字:`#` 注释 ∪(可选)docstring ∪(可选)assert 失败文案里的字符串常量."""
    out = _py_comments(src)
    if tree is None:
        return out
    if docstrings:
        out += [(c.lineno, str(c.value)) for c in _docstring_nodes(tree)]  # 节点已核过是 str
    if assert_msgs:
        for n in ast.walk(tree):
            if isinstance(n, ast.Assert) and n.msg is not None:
                out += [
                    (c.lineno, c.value)
                    for c in ast.walk(n.msg)
                    if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value
                ]
    return out


#: JSON 字符串字面量(含转义)· JSON 里的字符串不能跨物理行 ⇒ 逐行取就能报原始行号
_JSON_STR_RE = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def _json_strings(text: str) -> list[tuple[int, str]]:
    """技能簇 evals/*.json 的字符串(键与值都取 · 键是英文字段名不会撞退役说法)· 返回 (原始行号, 解码后的串)."""
    out: list[tuple[int, str]] = []
    for i, ln in enumerate(text.splitlines(), start=1):
        for m in _JSON_STR_RE.finditer(ln):
            try:
                s = json.loads(f'"{m.group(1)}"')
            except json.JSONDecodeError:
                s = m.group(1)
            if s:
                out.append((i, s))
    return out


def _yaml_comment(line: str) -> str:
    """一行 yaml 的注释正文(引号外、行首或前面是空白的 `#` 之后)· 没有返回空串."""
    sq = dq = False
    for i, c in enumerate(line):
        if c == "'" and not dq:
            sq = not sq
        elif c == '"' and not sq:
            dq = not dq
        elif c == "#" and not sq and not dq and (i == 0 or line[i - 1] in " \t"):
            return line[i + 1 :].strip()
    return ""


def _yaml_texts(text: str) -> list[tuple[int, str, int]]:
    """yaml 的注释与字符串值 · 返回 (行号, 文本, 行步长)。

    块标量 `|` 逐行对得上(步长 1 · 从指示符下一行起算);折叠 `>` 换行被折掉,整段报它起始那一行(步长 0)。
    """
    out: list[tuple[int, str, int]] = []
    for i, ln in enumerate(text.splitlines(), start=1):
        c = _yaml_comment(ln)
        if c:
            out.append((i, c, 1))
    seen: set[int] = set()

    def _walk(node: yaml.Node) -> None:
        if id(node) in seen:
            return
        seen.add(id(node))
        if isinstance(node, yaml.ScalarNode):
            if node.tag.endswith(":str") and isinstance(node.value, str) and node.value:
                style = node.style or ""
                base = node.start_mark.line + 1 + (1 if style in ("|", ">") else 0)
                out.append((base, node.value, 1 if style != ">" else 0))
        elif isinstance(node, yaml.SequenceNode):
            for x in node.value:
                _walk(x)
        elif isinstance(node, yaml.MappingNode):
            for k, v in node.value:
                _walk(k)
                _walk(v)

    try:
        for doc in yaml.compose_all(text, Loader=yaml.SafeLoader):
            if doc is not None:
                _walk(doc)
    except yaml.YAMLError:  # pragma: no cover · 坏 yaml 另有 validate_configs
        pass
    return out


#: 引出「…」的退役标记词:旧句出现在这种引号里 = 防误用注释(「取代「unknown 不下注」」),不是把旧规则写成现行(铁律 39.1)
_ANNOTATION_LEADS = ("取代", "原", "旧", "退役", "撤", "不再", "改掉", "仍写")
_QUOTE_OPEN, _QUOTE_CLOSE = "「", "」"


def _occurrences(line: str, phrase: str) -> list[int]:
    out, k = [], line.find(phrase)
    while k >= 0:
        out.append(k)
        k = line.find(phrase, k + 1)
    return out


#: 旧句前后这么多字内出现退役标记词 ⇒ 当注释(「已随 DEC-287 E-1 退役」「几何闸时代」「已退役(… 拆 6 位拍板码)」)
_ANNOTATION_WINDOW = 24
_ANNOTATION_MARKERS = (
    "退役", "已删", "删除", "已撤", "撤销", "撤回", "取代", "替代",
    "已拆", "拆除", "时代", "停用", "已废", "废止", "不再",
    "不存在", "照旧名",  # 2026-10-26 · SYSTEM_NOW §2「…都已不存在」「照旧名去找会找到不存在的东西」是防误用说明
    # 2026-10-29 · DEC-314 B-3 扩面(注释 / 测试文案 / config)首跑抽查的防误用形状:「段位闸旧句回到了 …」守卫失败文案 ·
    # 「由「X」改成机器读数」改动说明 · mirror_pairs「(自测合成行)」检查器自测夹具
    "旧句", "旧说法", "旧文", "改成", "改为", "自测合成",
)  # fmt: skip


#: 现状 / 契约 / 地图 / 说明书(扫描面 ②′ · 模块头)· `HANDOFF_SEMANTICS` 自 DEC-314 B-3 起进面(接缝的现行读法)
DOC_FILES = (
    "CLAUDE.md",
    "docs/SYSTEM_NOW.md",
    "docs/SYSTEM_SOUL.md",
    "docs/USER_GUIDE.md",
    "docs/HANDOFF_SEMANTICS.md",
)
KB_DIR = "knowledge-base"
_KB_HISTORY_PARTS = frozenset({"audit-history"})
_KB_SNAPSHOT_MARKS = ("冻结快照", "不是下注口径")
_SECTIONS_SUFFIX = "_sections"
#: `DEC_INDEX` 只扫「现行读法 →」「现行 →」指针所在的那一句(DEC-314 B-3 · T4 C-01:233 行指针仍指 DEC-283 R3)
DEC_INDEX = "docs/DEC_INDEX.md"
_POINTER_RE = re.compile(r"现行(?:读法)?\s*(?:→|⇒|->)")
DOC_GLOBS = ("docs/MAP-*.md",)
#: 文档行里「这一行在讲历史 / 退役」的标记 —— 命中即整行算防误用说明(只用于 ②′ 文档,spec / 代码仍按旧句前后窗判)
_DOC_LINE_MARKERS = (
    "已随 DEC", "整组取代", "已退役", "退役", "🪦", "已否决", "取代", "已撤", "停写", "已删",
    "已不在", "不存在", "照旧名", "旧名", "订正", "原立项",
)  # fmt: skip


#: 分句(DEC-314 B-3):括号深度 0 处的硬分隔 · `|` 不论深度都分(表格分格)· 两侧至少一侧有空白的「·」也分
_SENT_HARD = "。;;"
_BR_OPEN = "(([「『【“‘"
_BR_CLOSE = "))]」』】”’"


def sentence_spans(line: str) -> list[tuple[int, int]]:
    """纯函数:把一行切成「句」的 [起, 止) 区间(定义见模块 docstring「一句」)· 分隔符本身不属于任何一句."""
    spans: list[tuple[int, int]] = []
    start = depth = 0
    n = len(line)
    for i, c in enumerate(line):
        if c == "|":
            spans.append((start, i))
            start, depth = i + 1, 0
        elif c in _BR_OPEN:
            depth += 1
        elif c in _BR_CLOSE:
            depth = max(0, depth - 1)
        elif depth == 0 and (
            c in _SENT_HARD
            or (
                c == "·"
                and ((i > 0 and line[i - 1].isspace()) or (i + 1 < n and line[i + 1].isspace()))
            )
        ):
            spans.append((start, i))
            start = i + 1
    spans.append((start, n))
    return spans


def sentence_window(line: str, pos: int, length: int = 0) -> tuple[int, int]:
    """纯函数:命中 line[pos:pos+length] 所在「那一句」的 [起, 止) —— 命中跨了分隔符就取它覆盖到的全部分句."""
    end = pos + max(length, 1)
    cover = [(s, e) for s, e in sentence_spans(line) if s < end and pos < e]
    if not cover:  # 命中正好落在分隔符上(长度 0 的边角)
        cover = [min(sentence_spans(line), key=lambda se: abs(se[0] - pos))]
    return min(s for s, _ in cover), max(e for _, e in cover)


_TABLE_ROW_RE = re.compile(r"^[\s>]*\|")


def doc_line_annotated(line: str, pos: int, length: int) -> bool:
    """纯函数:文档行里的旧句是不是防误用说明 —— 前后窗注释 ∨ **同一句**有历史 / 退役标记 ∨ 旧句后(同一句内)接「→ / ⇒ 新说法」.

    🔴 DEC-314 B-3:原判据是「同一行有标记 ⇒ 整行放过」—— 长行里一处「取代」能让同行另一句活残留整句溜走(T1 E 盲区 ①)。
    ⚠️ **表格行例外**(标记词那一项按整行找):表格一行是一条记录,「状态」常单独占一格(「| 旧闸名 | 已随 DEC-287 整组取代 |」·
    ship 流水「| 日期 · 标题(🪦 已被 DEC-312 取代)| 内容 |」)—— 10-29 首跑按格切,文档面 16 条命中 11 条是这种行(全是误报)。
    判据无法区分:同一表格行里一格写退役标记、另一格写活残留 —— 会被放过(散文行不受此例外)。前后窗与引号判仍截在格内。
    """
    if is_annotated(line, pos, length):
        return True
    s, e = sentence_window(line, pos, length)
    lo, hi = (0, len(line)) if _TABLE_ROW_RE.match(line) else (s, e)
    scope = (
        line[lo:pos] + "\n" + line[pos + length : hi]
    )  # 命中本身不算(退役句里自带「旧 / 退役」字样时不自我放行)
    if any(m in scope for m in _DOC_LINE_MARKERS + _ANNOTATION_MARKERS):
        return True
    tail = line[pos + length : e]
    return "→" in tail or "⇒" in tail[:30]


_NOTE_MARKERS = ("实证", "当年", "别把")


def note_annotated(line: str, pos: int, length: int) -> bool:
    """纯函数:注释 / docstring / 测试文案 / config 说明句 = 文档面判据 ∨ 同一句里有证据叙述 / 反向说明标记."""
    if doc_line_annotated(line, pos, length):
        return True
    s, e = sentence_window(line, pos, length)
    scope = line[s:pos] + "\n" + line[pos + length : e]
    return any(m in scope for m in _NOTE_MARKERS)


#: 墓碑节(文档面整节放过):标题带 🪦 / 「别再发明」/「试过并否决」,或标题以「已退役」「已否决」开头
#:   —— `MAP-CARRIER` §3 是「已否决清单」的唯一家(镜像对 A11),每一行本来就在讲退役的东西;
#:   `HANDOFF_SEMANTICS`「## 已退役交接边」同理。⚠️ 标题里顺带提一句「激进期已退役」的现行节(`SYSTEM_NOW` §2)不算。
_GRAVE_HEAD_MARKS = ("🪦", "别再发明", "试过并否决")
_GRAVE_HEAD_STARTS = ("已退役", "已否决")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def mask_graveyard(text: str) -> str:
    """纯函数:把 markdown 里墓碑节(到下一个同级或更高级标题为止)的行换成空行 · 行号不变."""
    out: list[str] = []
    stack: list[tuple[int, bool]] = []
    fence = False
    for ln in text.splitlines():
        if ln.lstrip().startswith("```"):
            fence = not fence
        hm = None if fence else _HEADING_RE.match(ln)
        if hm:
            level = len(hm.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            head = plain(hm.group(2)).lstrip("🔴⚠️✅🧭 ")
            grave = any(m in hm.group(2) for m in _GRAVE_HEAD_MARKS) or head.startswith(
                _GRAVE_HEAD_STARTS
            )
            stack.append((level, grave))
            out.append(ln)
            continue
        out.append("" if any(g for _, g in stack) else ln)
    return "\n".join(out)


def is_annotated(line: str, pos: int, length: int = 0) -> bool:
    """纯函数:line[pos:pos+length] 处的旧句是不是防误用注释,而不是把旧规则写成现行.

    两种形状算注释:① 落在由标记词引出的「…」里(「取代「unknown 不下注」」)② 前后 `_ANNOTATION_WINDOW` 字内有退役标记词
    —— 两种都**截在命中处那一句之内**(DEC-314 B-3 · 「旧句 · 已退役的另一件事」不再因后一句的标记被放过)。
    ⚠️ 判据无法区分:残留句恰好和一个讲别的事的「取代」写在同一句里 —— 会被放过(宁漏报一条也不让检查器常态红 · 铁律 38④)。
    """
    s, e = sentence_window(line, pos, length)
    q = line.rfind(_QUOTE_OPEN, s, pos)
    if (
        q >= 0
        and _QUOTE_CLOSE not in line[q:pos]
        and any(w in line[max(s, q - 16) : q] for w in _ANNOTATION_LEADS)
    ):
        return True
    near = (
        line[max(s, pos - _ANNOTATION_WINDOW) : pos]
        + line[pos + length : min(e, pos + length + _ANNOTATION_WINDOW)]
    )
    return any(w in near for w in _ANNOTATION_MARKERS)


#: 反引号 / 加粗标记不改变句意 ——「`unknown` 不下注」与「unknown 不下注」是同一句(DEC-313 · 10-29 盘点:
#: theme SKILL 用反引号包住词,旧句照写、扫描逐字匹配不到)⇒ 旧句与被扫文字都先去掉这两种标记再比
_MARKUP_RE = re.compile(r"`|\*\*")


def plain(s: str) -> str:
    """纯函数:去掉反引号与 `**` 加粗标记(只用于退役说法比对 · 不改别的字)."""
    return _MARKUP_RE.sub("", s)


@dataclass(frozen=True)
class Matcher:
    """一条退役说法(逐字)或退役句式(正则 · DEC-314 B-3)—— 两者扫同一套面、报同一种 Hit."""

    key: str
    label: str  # 逐字句本身;句式写成 `re:<正则>`
    exempt: frozenset[str]
    phrase: str = ""
    regex: re.Pattern[str] | None = field(default=None, compare=False)

    def present(self, text: str) -> bool:
        return bool(self.regex.search(text)) if self.regex is not None else self.phrase in text

    def finds(self, line: str) -> list[tuple[int, int]]:
        if self.regex is not None:
            return [
                (m.start(), m.end() - m.start())
                for m in self.regex.finditer(line)
                if m.end() > m.start()
            ]
        return [(k, len(self.phrase)) for k in _occurrences(line, self.phrase)]


def build_matchers(rules: list[dict[str, Any]]) -> list[Matcher]:
    """登记表 → 逐字说法(`plain()` 归一)+ 退役句式(正则 · 作用于 `plain()` 归一后的单行文本)."""
    out: list[Matcher] = []
    for r in rules:
        key = str(r["key"])
        ex = frozenset(str(e.get("path")) for e in (r.get("exempt") or []))
        for p in r.get("retired_phrases") or []:
            ph = plain(str(p))
            if ph.strip():
                out.append(Matcher(key, ph, ex, phrase=ph))
        for p in r.get("retired_patterns") or []:
            out.append(Matcher(key, f"re:{p}", ex, regex=re.compile(str(p))))
    return out


Annot = Callable[[str, int, int], bool]


def _scan_text(
    hits: list[Hit],
    matchers: list[Matcher],
    rel: str,
    text: str,
    kind: str,
    base_line: int,
    annot: Annot | None,
    step: int = 1,
) -> None:
    """一段文字逐行比对 · 每行每条说法至多一条命中 · annot=None ⇒ 不放过任何写法(正向断言)."""
    text = plain(text)
    for m in matchers:
        if rel in m.exempt or not m.present(text):
            continue
        for i, ln in enumerate(text.splitlines()):
            if any(annot is None or not annot(ln, p, n) for p, n in m.finds(ln)):
                hits.append(Hit(m.key, m.label, rel, base_line + i * step, kind, ln.strip()[:160]))


def _doc_files(root: Path) -> list[Path]:
    return [root / f for f in DOC_FILES if (root / f).exists()] + [
        p for g in DOC_GLOBS for p in sorted(root.glob(g)) if p.is_file()
    ]


def _any_present(matchers: list[Matcher], text: str) -> bool:
    t = plain(text)
    return any(m.present(t) for m in matchers)


_MAP_DOC_RE = re.compile(r"^docs/MAP-[^/]*\.md$")
#: 停用横幅(spec / 技能簇整份跳过 · 10-29 登记表一路回执:三份停用 spec 里的旧句只是历史追溯)——
#:   机器口径:frontmatter 之后**最前面 6 个非空行**里有一行引用块(`>` 开头)同时带「⛔」与「已停用 / 封存」。
#:   不按文件名硬编码;横幅写在正文中段的不算(那是一节停用,不是整份停用)。
_BANNER_HEAD_LINES = 6


def _head_quotes(text: str) -> list[str]:
    """frontmatter 之后最前面 `_BANNER_HEAD_LINES` 个非空行里的引用块行(`>` 开头)."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[0].strip() == "---" and "---" in lines[1:]:  # 跳过 YAML frontmatter
        lines = lines[lines.index("---", 1) + 1 :]
    head = [ln.strip() for ln in lines if ln.strip()][:_BANNER_HEAD_LINES]
    return [ln for ln in head if ln.startswith(">")]


def retired_banner(text: str) -> bool:
    """纯函数:这份 spec / 技能簇文件是不是整份停用(头部「⛔ … 已停用 / 封存」引用块横幅)."""
    return any("⛔" in ln and ("已停用" in ln or "封存" in ln) for ln in _head_quotes(text))


def kb_snapshot_banner(text: str) -> bool:
    """纯函数:KB 件头横幅写着「冻结快照」/「不是下注口径」⇒ 整份是当时的原文(⑦ 放过口径 ②)."""
    return any(m in ln for ln in _head_quotes(text) for m in _KB_SNAPSHOT_MARKS)


@functools.lru_cache(maxsize=512)
def _kb_owner_frozen(owner: str, mtime_ns: int) -> bool:
    return kb_snapshot_banner(Path(owner).read_text(encoding="utf-8"))


def kb_snapshot(rel: str, text: str, root: Path = ROOT) -> bool:
    """KB 件整份放过:自己件头带横幅 ∨ 位于 `<名>_sections/` 分节目录且同目录 `<名>.md` 带横幅."""
    if kb_snapshot_banner(text):
        return True
    p = Path(rel)
    for anc in p.parents:
        if anc.name.endswith(_SECTIONS_SUFFIX) and len(anc.name) > len(_SECTIONS_SUFFIX):
            owner = root / anc.parent / f"{anc.name[: -len(_SECTIONS_SUFFIX)]}.md"
            if owner.is_file() and _kb_owner_frozen(str(owner), owner.stat().st_mtime_ns):
                return True
    return False


def carrier_of(rel_path: str) -> str | None:
    """纯函数:相对路径 → 载体类(spec / skill / eval / doc / dec-index / mcp / src / test / config / kb);不在扫描面 ⇒ None.

    与 `scan()` 的扫描面同一张表(钩子按路径判载体就用它 · 不另写一份)。
    """
    p = rel_path.replace("\\", "/").lstrip("./")
    if _SKIP_PARTS & set(p.split("/")):
        return None
    if p.startswith(KB_DIR + "/") and p.endswith(".md"):
        return None if _KB_HISTORY_PARTS & set(p.split("/")) else "kb"
    if p in DOC_FILES or _MAP_DOC_RE.match(p):
        return "doc"
    if p == DEC_INDEX:
        return "dec-index"
    if p.startswith("/".join(_SPEC_DIR) + "/") and p.endswith(".md"):
        return "spec"
    if p.startswith("/".join(_STUB_DIR) + "/") and p.endswith(".md"):
        return "stub"
    if p.startswith("/".join(_CLUSTER_DIR) + "/"):
        if p.endswith(".md"):
            return "skill"
        if p.endswith(".json") and "/evals/" in p:
            return "eval"
        return None
    if p.startswith("src/") and p.endswith(".py"):
        return "mcp" if p.startswith("src/mcp_servers/") else "src"
    if p.startswith("tests/") and p.endswith(".py"):
        return "test"
    if p.startswith("config/") and p.endswith(".yaml"):
        return None if p.rsplit("/", 1)[-1] in _REGISTRY_NAMES else "config"
    return None


def _scan_one(
    rel: str,
    text: str,
    ms: list[Matcher],
    carrier: str,
    tree: ast.Module | None = None,
    root: Path = ROOT,
) -> list[Hit]:
    """一份载体的全部退役说法 / 句式命中(`scan()` 与钩子接口 `scan_text()` 共用这一条路)."""
    hits: list[Hit] = []
    if carrier in ("spec", "skill", "stub") and retired_banner(
        text
    ):  # 整份停用(头部横幅)⇒ 历史追溯件,不扫
        return hits
    if carrier == "kb":
        # ⑦ 知识库:口径同文档面 · 件头冻结快照 / 研究层类比读法注(含其分节目录)⇒ 当时的原文,不扫
        if not kb_snapshot(rel, text, root):
            _scan_text(hits, ms, rel, mask_graveyard(text), "kb", 1, doc_line_annotated)
        return hits
    if carrier in (
        "spec",
        "skill",
        "stub",
    ):  # ① spec · ② 技能簇 md · ⑧ 定时任务 stub(整份含 frontmatter description)
        _scan_text(hits, ms, rel, text, carrier, 1, is_annotated)
    elif (
        carrier == "eval"
    ):  # ②a evals(DEC-314 B-3 · T1 E 盲区 ②:「点火 ≤ 窗口且未离开点火位」在 5 份 evals 里原样打分)
        for ln_no, s in _json_strings(text):
            _scan_text(hits, ms, rel, s, "eval", ln_no, is_annotated, step=0)
    elif carrier == "doc":  # ②′ 现状 / 契约 / 地图 / 说明书 / 交接语义(同一句判 · 墓碑节整节放过)
        _scan_text(hits, ms, rel, mask_graveyard(text), "doc", 1, doc_line_annotated)
    elif carrier == "dec-index":  # ②″ 只扫「现行读法 →」指针所在的那一句
        for i, ln in enumerate(plain(text).splitlines(), start=1):
            for pm in _POINTER_RE.finditer(ln):
                lo, hi = sentence_window(ln, pm.start(), pm.end() - pm.start())
                _scan_text(hits, ms, rel, ln[lo:hi], "dec-index", i, is_annotated, step=0)
    elif carrier in (
        "mcp",
        "src",
    ):  # ③ 文案(MCP 含 docstring)· 开发者注释 / 非 MCP docstring(src-note)
        tree = _parse_src(text) if tree is None else tree
        if tree is not None:
            strs = _py_strings(tree, keep_docstrings=carrier == "mcp")
            # 先拿全部字符串常量拼起来筛一遍匹配器(隐式拼接的串在源码里不连续 ⇒ 不能拿源码筛)· 大文件快一个量级
            joined = plain(chr(10).join(s for _l, s in strs))
            live = [m for m in ms if m.present(joined)]
            for line, s in strs if live else []:
                _scan_text(hits, live, rel, s, carrier, line, is_annotated)
        if _any_present(ms, text):
            # 注释 / docstring 是散文 ⇒ 按文档面「同一句」判(前后窗判对它太窄:「rr_gate(几何闸 · size=0)与「…」已删」)
            for line, s in _py_notes_src(
                text, tree, docstrings=carrier != "mcp", assert_msgs=False
            ):
                _scan_text(hits, ms, rel, s, "src-note", line, note_annotated)
    elif (
        carrier == "test"
    ):  # ④ 正向断言(不放过任何写法)· docstring / 注释 / assert 失败文案(test-note)
        if _any_present(ms, text):
            for i, ln in enumerate(text.splitlines(), start=1):
                if "assert" not in ln and not ln.strip().startswith('"'):
                    continue
                for pa in _POS_ASSERT_RE.finditer(ln):
                    lit = plain(pa.group(1))
                    for m in ms:
                        if rel not in m.exempt and m.present(lit):
                            hits.append(Hit(m.key, m.label, rel, i, "test", ln.strip()[:160]))
            tree = _parse_src(text) if tree is None else tree
            for line, s in _py_notes_src(text, tree, docstrings=True, assert_msgs=True):
                _scan_text(hits, ms, rel, s, "test-note", line, note_annotated)
    elif carrier == "config" and _any_present(ms, text):  # ⑥ config 注释与字符串值(登记表除外)
        for line, s, step in _yaml_texts(text):
            _scan_text(hits, ms, rel, s, "config", line, note_annotated, step=step)
    return hits


def scan(root: Path = ROOT, rules: list[dict[str, Any]] | None = None) -> list[Hit]:
    rules = load_registry() if rules is None else rules
    ms = build_matchers(rules)
    files: list[Path] = []
    files += _iter_files(root.joinpath(*_SPEC_DIR), "*.md")
    files += _iter_files(root.joinpath(*_CLUSTER_DIR), "*.md")
    files += [f for f in _iter_files(root.joinpath(*_CLUSTER_DIR), "*.json") if "evals" in f.parts]
    files += _iter_files(root.joinpath(*_STUB_DIR), "*.md")
    files += _doc_files(root)
    files += [root / DEC_INDEX] if (root / DEC_INDEX).exists() else []
    files += _iter_files(root / "src", "*.py")
    files += _iter_files(root / "tests", "*.py")
    files += _iter_files(root / "config", "*.yaml")
    files += _iter_files(root / KB_DIR, "*.md")
    hits: list[Hit] = []
    for f in files:
        rel = f.relative_to(root).as_posix()
        carrier = carrier_of(rel)
        if carrier is None:
            continue
        if carrier in ("mcp", "src", "test"):
            text, tree = _parsed(f)
            hits += _scan_one(rel, text, ms, carrier, tree)
        else:
            hits += _scan_one(rel, f.read_text(encoding="utf-8"), ms, carrier, root=root)
    return _dedupe(hits)


# ══════════════════════════════════════════════════════════════════════════════
# 钩子接口(纯函数 · 写入那一刻就拦 · `.claude/hooks/` 直接 import 复用同一把尺 · 2026-10-29 主会话补充要求)
# 登记表按 (路径, mtime, 大小) 缓存,每次编辑只解析一次。
# ══════════════════════════════════════════════════════════════════════════════

_REG_CACHE: dict[tuple[str, int, int], tuple[list[dict[str, Any]], list[Matcher]]] = {}


def registry_rules(path: Path = REGISTRY) -> tuple[list[dict[str, Any]], list[Matcher]]:
    """登记表(规则 · 匹配器)· 按文件 mtime / 大小缓存 —— 钩子每次编辑都调,登记表不变就不重解析."""
    st = path.stat()
    ck = (str(path), st.st_mtime_ns, st.st_size)
    hit = _REG_CACHE.get(ck)
    if hit is None:
        rules = load_registry(path)
        hit = _REG_CACHE[ck] = (rules, build_matchers(rules))
    return hit


def _restatement_module() -> Any:
    """延迟载入 `audit_rule_restatement`(它 import 本模块 · 顶层互相 import 会成环)."""
    name = "audit_rule_restatement"
    mod = sys.modules.get(name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return mod


def scan_text(
    text: str,
    rel_path: str,
    *,
    restatement: bool = True,
    rules: list[dict[str, Any]] | None = None,
) -> list[Hit]:
    """钩子接口 ①:对一段文本(可以是还没落盘的新内容)按 rel_path 判载体,跑退役说法 + 退役句式(同一句才放过);
    skill / eval 面另跑生成块外的判定句检查(`restatement=False` 可关 · kind = `restate`)。不在扫描面 ⇒ []。
    """
    carrier = carrier_of(rel_path)
    if carrier is None:
        return []
    rel = rel_path.replace("\\", "/").lstrip("./")
    ms = registry_rules()[1] if rules is None else build_matchers(rules)
    hits = _scan_one(rel, text, ms, carrier)
    if restatement and carrier in ("skill", "eval"):
        hits += _restatement_module().restatement_hits(text, rel)
    return _dedupe(hits)


def scan_text_delta(old_text: str, new_text: str, rel_path: str, **kw: Any) -> list[Hit]:
    """钩子便利接口:只返回这次编辑**新引入**的命中(按 规则 · 说法 · 那一行文字 比 · 行号挪动不算新)."""
    old = {(h.rule, h.phrase, h.snippet) for h in scan_text(old_text, rel_path, **kw)}
    return [
        h for h in scan_text(new_text, rel_path, **kw) if (h.rule, h.phrase, h.snippet) not in old
    ]


def _dedupe(hits: Iterable[Hit]) -> list[Hit]:
    """同一规则同一行只报一次(逐字说法与句式都命中同一行时留先到的那条 · 10-29 首跑同一行被报两遍)."""
    seen: set[tuple[str, str, int]] = set()
    out: list[Hit] = []
    for h in hits:
        k = (h.rule, h.path, h.line)
        if k not in seen:
            seen.add(k)
            out.append(h)
    return out


#: 已退役机制族的放行窗:句子前后这么多字内写着该机制的退役 DEC 号 ⇒ 是在说它已退役(防误用说明)
_MECH_WINDOW = 40
_MECH_EXTRA_MARKERS = ("已取消", "取消", "不再有", "不存在")
_DIGIT_RE = re.compile(r"\d")


def _mech_annotated(line: str, pos: int, length: int, retired_by: str) -> bool:
    if is_annotated(line, pos, length):
        return True
    near = line[max(0, pos - _MECH_WINDOW) : pos + length + _MECH_WINDOW]
    if any(t in near for t in re.findall(r"DEC-\d+", retired_by)):
        return True
    if any(w in near for w in _MECH_EXTRA_MARKERS):
        return True
    return "翻案门" in line and bool(_DIGIT_RE.search(line))


def scan_mechanisms(root: Path = ROOT, mechs: list[dict[str, Any]] | None = None) -> list[Hit]:
    """已退役机制族(DEC-301 M1):承诺句挂在已退役的制度上 ⇒ 报(连注释 / docstring / yaml 一起扫 · 迁移与档案不扫)."""
    mechs = load_mechanisms() if mechs is None else mechs
    hits: list[Hit] = []

    def _rel(f: Path) -> str:
        return f.relative_to(root).as_posix()

    surfaces = [
        ("spec", root / "cowork-projects-source" / "scheduled-tasks", "*.md"),
        ("skill", root / "backups" / "skills_global" / "clusters", "*.md"),
        ("src", root / "src", "*.py"),
        ("config", root / "config", "*.yaml"),
        # DEC-314 B-3 · T4 C-10:机制族原来比退役说法少两面(测试 · 现状 / 契约 / 地图)
        ("test", root / "tests", "*.py"),
    ]
    files = [(kind, f) for kind, base, pat in surfaces for f in _iter_files(base, pat)]
    files += [("doc", f) for f in _doc_files(root)]
    for kind, f in files:
        if f.name in _REGISTRY_NAMES:
            continue
        text = f.read_text(encoding="utf-8")
        if kind in ("spec", "skill") and retired_banner(text):  # 整份停用件 = 历史追溯
            continue
        if kind == "doc":  # 文档面:墓碑节整节放过 · 同一句判(与退役说法扫描同一口径)
            text = mask_graveyard(text)
        if not any(
            str(ph) in text for m in mechs for ph in m.get("hang_phrases") or [] if str(ph).strip()
        ):
            continue
        hits += _mech_units_hits(_rel(f), kind, _mech_units(text, kind), mechs)
    return hits


def _mech_units(text: str, kind: str) -> list[tuple[int, str, bool]]:
    """机制族要看的文字单元 (行号, 一行文字, 是否允许防误用放行)。

    测试面一律只认**正向断言字面量**(不放行 · 那是测试在保护承诺句)与**文案**(docstring / 注释 / assert 失败文案);
    `not in` 反向守卫与夹具字符串不看(10-29 主会话:`test_dec213_spec_wiring.py:362` 改成 `not in` 后仍报红)。
    其余面整份逐行。
    """
    if kind != "test":
        return [(i, ln, True) for i, ln in enumerate(text.splitlines(), start=1)]
    units: list[tuple[int, str, bool]] = []
    for i, ln in enumerate(text.splitlines(), start=1):
        if "assert" in ln or ln.strip().startswith('"'):
            units += [(i, pa.group(1), False) for pa in _POS_ASSERT_RE.finditer(ln)]
    for line, s in _py_notes_src(text, _parse_src(text), docstrings=True, assert_msgs=True):
        units += [(line + j, sub, True) for j, sub in enumerate(s.splitlines())]
    return units


def _mech_units_hits(
    rel: str, kind: str, units: list[tuple[int, str, bool]], mechs: list[dict[str, Any]]
) -> list[Hit]:
    hits: list[Hit] = []
    for m in mechs:
        phs = [str(x) for x in m.get("hang_phrases") or [] if str(x).strip()]
        rb = str(m.get("retired_by") or "")
        for i, ln, may_annotate in units:
            for ph in phs:
                if any(
                    not may_annotate
                    or not (
                        _mech_annotated(ln, k, len(ph), rb)
                        or (kind == "doc" and doc_line_annotated(ln, k, len(ph)))
                    )
                    for k in _occurrences(ln, ph)
                ):
                    hits.append(Hit(str(m["key"]), ph, rel, i, kind, ln.strip()[:160]))
                    break
    return _dedupe(hits)


_ENTRY_START_RE = re.compile(r"^  - ")
_ENTRY_FIELD_RE = re.compile(r"^(?:  - |    )([A-Za-z_][\w]*):(?:\s|$)")
_ENTRY_KEY_RE = re.compile(r"^  - key:\s*(\S+)")


def check_duplicate_keys(text: str) -> list[str]:
    """纯函数:同一条目内任何四格缩进的键出现两次 ⇒ 一条问题(点名条目 · 键 · 各次行号).

    🔴 2026-11-27 派工单 R §5:包 A 与主会话各给同一条规则加了一份 `enforced_at:`,git 自动合并后两份并存,
    YAML 解析器**静默**只留后一份(前一份的执行点就从机器面消失)—— 解析后的 dict 里看不出来,所以只能按文本行查。
    条目 = 从 `  - ` 开头的一行到下一条 `  - ` 或下一个顶格行;字段 = 条目首行 `  - <键>:` 与其后正好四格缩进的 `<键>:`
    (六格及更深的是列表项与块文本 · 不算)。
    """
    out: list[str] = []
    entry_key: str | None = None
    entry_line = 0
    seen: dict[str, list[int]] = {}

    def _flush() -> None:
        for fld, lines in seen.items():
            if len(lines) > 1:
                out.append(
                    f"登记表条目 `{entry_key or '?'}`(第 {entry_line} 行起)· 键 `{fld}` 出现 {len(lines)} 次"
                    f"(第 {' / '.join(map(str, lines))} 行)⇒ YAML 静默只留最后一份,前面那份从机器面消失 —— 并成一份"
                )

    for no, ln in enumerate(text.splitlines(), 1):
        top_level = bool(ln) and not ln[0].isspace() and not ln.startswith("#")
        if _ENTRY_START_RE.match(ln) or top_level:
            _flush()
            seen = {}
            entry_key, entry_line = None, (0 if top_level else no)
            if top_level:
                continue
            km = _ENTRY_KEY_RE.match(ln)
            entry_key = km.group(1) if km else None
        if entry_line == 0:
            continue
        fm = _ENTRY_FIELD_RE.match(ln)
        if fm:
            seen.setdefault(fm.group(1), []).append(no)
    _flush()
    return out


_RULE_MARK_RE = re.compile(r"#\s*rule:([\w.]+)")


def has_rule_mark(text: str, key: str) -> bool:
    """纯函数:文件里有没有 `rule:<key>` 标记 —— 整词比(`rule:line.same` 不算 `rule:line.same_line_max` 的标记)."""
    return re.search(rf"rule:{re.escape(key)}(?![A-Za-z0-9_]|\.[A-Za-z0-9_])", text) is not None


def check_enforced_at(root: Path = ROOT, rules: list[dict[str, Any]] | None = None) -> list[str]:
    rules = load_registry() if rules is None else rules
    out: list[str] = []
    declared: dict[str, set[str]] = {}
    for r in rules:
        key = str(r["key"])
        for ent in r.get("enforced_at") or []:
            path, _, sym = str(ent).partition("::")
            declared.setdefault(key, set()).add(path)
            f = root / path
            if not f.exists():
                out.append(f"[{key}] 登记的执行点文件不存在:{path}")
                continue
            text = f.read_text(encoding="utf-8")
            if not has_rule_mark(text, key):
                out.append(f"[{key}] {path} 登记为执行点,文件里没有 `# rule:{key}` 标记")
            if sym and not re.search(rf"\bdef {re.escape(sym)}\b", text):
                out.append(f"[{key}] {path}::{sym} 登记的函数不存在(改名 / 搬家后没同步登记表)")
    keys = {str(r["key"]) for r in rules}
    for f in _iter_files(root / "src", "*.py"):
        rel = f.relative_to(root).as_posix()
        for i, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), start=1):
            for m in _RULE_MARK_RE.finditer(ln):
                k = m.group(1)
                if k not in keys:
                    out.append(f"{rel}:{i} 标记 `rule:{k}` 不在登记表")
                elif rel not in declared.get(k, set()):
                    out.append(f"{rel}:{i} 标记 `rule:{k}` 但登记表 enforced_at 没登这个文件")
    return out


#: 补丁层:一行里「取代」≥ 这个数 ⇒ 新规则是一层层盖在旧规则上的,读的人得自己分辨哪句算数(设计稿 M1 ④ · 10-20 庭 spec 一段 3,601 字叠 3 处)
PATCH_LAYER_MAX = 2
_PATCH_WORD = "取代"  # 取代


def check_patch_layers(root: Path = ROOT) -> list[str]:
    """spec / 技能簇里「取代」超过 PATCH_LAYER_MAX 处的行 ⇒ 改写成现状(铁律 40.5)· 留防误用的那一处即可."""
    out: list[str] = []
    for base in (
        root / "cowork-projects-source" / "scheduled-tasks",
        root / "backups" / "skills_global" / "clusters",
    ):
        for f in _iter_files(base, "*.md"):
            text = f.read_text(encoding="utf-8")
            if retired_banner(text):  # 整份停用件不核补丁层
                continue
            for i, ln in enumerate(text.splitlines(), start=1):
                k = ln.count(_PATCH_WORD)
                if k > PATCH_LAYER_MAX:
                    out.append(
                        f"{f.relative_to(root).as_posix()}:{i} · 一行「取代」{k} 处(> {PATCH_LAYER_MAX})⇒ 改写成现状、只留防误用的那一处"
                    )
    return out


DEC_SECTION_FROM = 300
DEC_SECTION_HEAD = "## 1.5 · 退役说法与推翻的已拍板事项"
_DEC_FILE_RE = re.compile(r"^DEC-(\d+)-.+\.md$")
#: - `rule.key`:「旧句逐字」(冒号全角半角都收 · 全角一律转义 · 铁律 E7)
_RETIRED_LINE_RE = re.compile("^- `([\\w.]+)`[:\\uff1a]\\s*\\u300c(.+)\\u300d\\s*$")
_OVERRIDE_LINE_RE = re.compile("^- (DEC-\\d+[^\\u2192]*)\\u2192\\s*用户\\s*\\u300c(.+?)\\u300d")
_SUPERSEDE_RE = re.compile("\\u53d6\\u4ee3\\s*(DEC-\\d+)")  # 「取代 DEC-xxx」


def _dec_section(text: str) -> tuple[list[str], list[str]] | None:
    """返回 (退役说法行, 推翻行);没有该节 ⇒ None."""
    lines = text.splitlines()
    try:
        i = next(k for k, ln in enumerate(lines) if ln.startswith(DEC_SECTION_HEAD))
    except StopIteration:
        return None
    body: list[str] = []
    for ln in lines[i + 1 :]:
        if ln.startswith("## "):
            break
        body.append(ln)
    retired: list[str] = []
    overrides: list[str] = []
    cur: list[str] | None = None
    for ln in body:
        s = ln.strip()
        if s.startswith("**退役说法**"):
            cur = retired
        elif s.startswith("**推翻的已拍板事项**"):
            cur = overrides
        elif s.startswith("- ") and cur is not None:
            cur.append(s)
    return retired, overrides


def check_dec_sections(root: Path = ROOT, rules: list[dict[str, Any]] | None = None) -> list[str]:
    """号 ≥ DEC_SECTION_FROM 的 DEC 档案:节必在 · 退役说法逐字登进登记表 · 正文写「取代 DEC-x」则推翻清单不许为「无」且每条带用户原话.

    只核格式与「登没登」,核不了「原话是不是真的同意推翻」(档 3 + 4)。
    """
    rules = load_registry() if rules is None else rules
    by_key = {str(r["key"]): {str(p) for p in (r.get("retired_phrases") or [])} for r in rules}
    out: list[str] = []
    ddir = root / "docs" / "decisions"
    for f in sorted(ddir.glob("DEC-*.md")) if ddir.exists() else []:
        m = _DEC_FILE_RE.match(f.name)
        if not m or int(m.group(1)) < DEC_SECTION_FROM:
            continue
        text = f.read_text(encoding="utf-8")
        sec = _dec_section(text)
        name = f.name
        if sec is None:
            out.append(f"{name} · 缺「{DEC_SECTION_HEAD}」节(模板 docs/decisions/_TEMPLATE.md)")
            continue
        retired, overrides = sec
        if not retired:
            out.append(f"{name} · 退役说法清单为空(没有就写「- 无」)")
        for ln in retired:
            if ln.strip() == "- 无":
                continue
            rm = _RETIRED_LINE_RE.match(ln)
            if not rm:
                out.append(f"{name} · 退役说法行格式不对(- `规则 key`:「旧句逐字」):{ln[:80]}")
            elif rm.group(1) not in by_key:
                out.append(f"{name} · 退役说法引了登记表里没有的规则 `{rm.group(1)}`")
            elif rm.group(2) not in by_key[rm.group(1)]:
                out.append(
                    f"{name} · 「{rm.group(2)[:40]}」没登进 `{rm.group(1)}` 的 retired_phrases"
                )
        if not overrides:
            out.append(f"{name} · 推翻的已拍板事项清单为空(没有就写(略))")
        real = [ln for ln in overrides if ln.strip() != "- 无"]
        for ln in real:
            if not _OVERRIDE_LINE_RE.match(ln):
                out.append(
                    f"{name} · 推翻行须写成「- DEC-XXX 条款(原拍板 日期)→ 用户(略)」:{ln[:80]}"
                )
        sec_text = "\n".join(retired + overrides)
        own = f"DEC-{m.group(1)}"
        # 被改方 = 头部「改动 / 取代」行点名的全部 DEC ∪ 正文「取代 DEC-x」(模板:该行只写被改方)
        head = [ln for ln in text.splitlines() if ln.startswith("> **改动 / 取代**")]
        superseded = {d for ln in head for d in re.findall(r"DEC-\d+", ln)}
        superseded |= {s for s in _SUPERSEDE_RE.findall(text) if s not in sec_text}
        superseded.discard(own)
        named = {d for ln in real for d in re.findall(r"DEC-\d+", ln)}
        missing = sorted(superseded - named)
        if missing:
            out.append(
                f"{name} · 正文写了「取代 {' / '.join(missing)}」而推翻清单没逐条列出它(带用户同意推翻的原话)"
            )
    return out


# ══════════════════════════════════════════════════════════════════════════════
# D5 · 原语核(DEC-314 B-4):原语的每个使用点都挂在该规则下
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class UsePoint:
    key: str
    primitive: str
    path: str
    func: str  # 所在函数链最外层(方法 = 方法名)· 模块级 = "<module>"
    chain: tuple[str, ...]
    line: int
    missing: tuple[str, ...]  # "enforced_at" / "标记"


class _PrimVisitor(ast.NodeVisitor):
    """记录原语的使用点(Load 的 Name / Attribute)与定义处(def / class / 赋值目标)· 带所在函数链."""

    def __init__(self, syms: set[str]) -> None:
        self.syms = syms
        self.stack: list[str] = []
        self.uses: list[tuple[str, tuple[str, ...], int]] = []
        self.defs: set[str] = set()

    def _func(self, n: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if n.name in self.syms:
            self.defs.add(n.name)
        for d in n.decorator_list:  # 装饰器与默认值在外层作用域求值
            self.visit(d)
        self.visit(n.args)
        if n.returns is not None:
            self.visit(n.returns)
        self.stack.append(n.name)
        for s in n.body:
            self.visit(s)
        self.stack.pop()

    def visit_FunctionDef(self, n: ast.FunctionDef) -> None:
        self._func(n)

    def visit_AsyncFunctionDef(self, n: ast.AsyncFunctionDef) -> None:
        self._func(n)

    def visit_ClassDef(self, n: ast.ClassDef) -> None:
        if n.name in self.syms:
            self.defs.add(n.name)
        self.generic_visit(n)

    def visit_Name(self, n: ast.Name) -> None:
        if n.id in self.syms:
            if isinstance(n.ctx, ast.Load):
                self.uses.append((n.id, tuple(self.stack), n.lineno))
            else:
                self.defs.add(n.id)

    def visit_Attribute(self, n: ast.Attribute) -> None:
        if n.attr in self.syms:
            if isinstance(n.ctx, ast.Load):
                self.uses.append((n.attr, tuple(self.stack), n.lineno))
            else:
                self.defs.add(n.attr)
        self.generic_visit(n)


def primitive_usage(
    root: Path, syms: set[str]
) -> tuple[dict[str, list[tuple[str, tuple[str, ...], int]]], dict[str, set[str]]]:
    """src/**(迁移除外)里每个原语的 (使用点列表, 定义所在文件集)· 使用点 = (相对路径, 函数链, 行)."""
    uses: dict[str, list[tuple[str, tuple[str, ...], int]]] = {s: [] for s in syms}
    defs: dict[str, set[str]] = {s: set() for s in syms}
    for f in _iter_files(root / "src", "*.py"):
        src, tree = _parsed(f)
        if tree is None or not any(s in src for s in syms):
            continue
        v = _PrimVisitor(syms)
        v.visit(tree)
        rel = f.relative_to(root).as_posix()
        for s, chain, line in v.uses:
            uses[s].append((rel, chain, line))
        for s in v.defs:
            defs[s].add(rel)
    return uses, defs


def _use_missing(
    key: str, enf: set[str], enf_paths: set[str], rel: str, chain: tuple[str, ...], source: str
) -> tuple[str, ...]:
    """纯函数:一个使用点缺什么 —— `enforced_at`(函数链任一层 · 模块级要文件路径)/ 文件里的 `# rule:<key>` 标记."""
    covered = any(f"{rel}::{c}" in enf for c in chain) if chain else rel in enf_paths
    return tuple(
        w
        for w, bad in (("enforced_at", not covered), ("标记", not has_rule_mark(source, key)))
        if bad
    )


def check_primitives_file(
    rel_path: str, source: str, rules: list[dict[str, Any]] | None = None
) -> list[str]:
    """钩子接口 ③:一份 py 源文本(可以是还没落盘的新内容)里原语的未登记执行点 · 只看 `src/**`(迁移除外)· 语法错 ⇒ [](另有守卫)."""
    rel = rel_path.replace("\\", "/").lstrip("./")
    if not rel.startswith("src/") or not rel.endswith(".py") or _SKIP_PARTS & set(rel.split("/")):
        return []
    rules = registry_rules()[0] if rules is None else rules
    by_sym: dict[str, list[dict[str, Any]]] = {}
    for r in rules:
        for p in _str_list(r, "primitives"):
            by_sym.setdefault(p, []).append(r)
    if not by_sym or not any(s in source for s in by_sym):
        return []
    tree = _parse_src(source)
    if tree is None:
        return []
    v = _PrimVisitor(set(by_sym))
    v.visit(tree)
    out: list[str] = []
    for sym, chain, line in v.uses:
        for r in by_sym[sym]:
            key = str(r["key"])
            enf = {str(e) for e in r.get("enforced_at") or []}
            miss = _use_missing(key, enf, {e.partition("::")[0] for e in enf}, rel, chain, source)
            if miss:
                func = chain[0] if chain else "<module>"
                out.append(
                    f"[{key}] {rel}::{func} 行 {line} 用了原语 `{sym}` · 缺 {'+'.join(miss)}"
                    f"(登进 config/rule_registry.yaml 该规则的 enforced_at 并在文件里写 `# rule:{key}`)"
                )
    return out


# ══════════════════════════════════════════════════════════════════════════════
# 钩子接口 ④ 登记表改动硬约束 · ⑤ 生成块完整性
# ══════════════════════════════════════════════════════════════════════════════

#: 新 key 必填字段(老条目只要求 key / text / status —— 向后兼容)
NEW_RULE_REQUIRED = ("key", "title", "status", "dec", "text")


def _norm(s: Any) -> str:
    return " ".join(str(s or "").split())


def _parse_rules_yaml(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """登记表 yaml 文本 → (规则, 问题);格式问题(load_registry 会 raise 的)收成问题行,不抛."""
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as e:
        return [], [f"登记表 yaml 解析失败:{str(e)[:120]}"]
    rules = [r for r in (data.get("rules") or []) if isinstance(r, dict)]
    probs: list[str] = []
    keys = [r.get("key") for r in rules]
    dup = sorted({str(k) for k in keys if keys.count(k) > 1})
    if dup:
        probs.append(f"key 重复:{dup}")
    for r in rules:
        if not r.get("key") or not r.get("text") or r.get("status") not in ("in_force", "retired"):
            probs.append(f"条目缺 key / text / status:{r.get('key')!r}")
            continue
        try:
            validate_rule_fields(r)
        except ValueError as e:
            probs.append(str(e))
    return rules, probs


def registry_diff(old_yaml: str, new_yaml: str) -> list[str]:
    """钩子接口 ④:登记表一次改动的硬约束(返回问题行 · 空 = 合法).

    ① key 只许改 `status: retired`,不许删 ② `retired_phrases` / `retired_patterns` 只增不删 —— 挪到别的 key 算合法
    (新登记表任一条目里还在即可)③ in_force 规则 `text` 变了(空白归一后比)⇒ 旧 text 进了该条 `retired_phrases`,
    或 `text_history` 新增了一项且写了 `why` ④ 新 key 必填 `NEW_RULE_REQUIRED` ⑤ 新登记的退役句 / 句式不许命中任一
    in_force 规则的现行 text(自我误伤 · 比 `plain()` 归一后的文本)⑥ 新登记表本身的格式(坏正则 / 坏日期 / 缺字段)。
    """
    old_rules, _old_probs = _parse_rules_yaml(old_yaml)
    new_rules, probs = _parse_rules_yaml(new_yaml)
    out = list(probs)
    old_by = {str(r.get("key")): r for r in old_rules}
    new_by = {str(r.get("key")): r for r in new_rules}
    for k in sorted(set(old_by) - set(new_by)):
        out.append(f"key `{k}` 被删 —— 只许改 status: retired(规则退役也要留档 · DEC-314 B-1)")
    all_new: dict[str, set[str]] = {"retired_phrases": set(), "retired_patterns": set()}
    for r in new_rules:
        for fld in all_new:
            all_new[fld] |= {str(x) for x in r.get(fld) or []}
    for k, o in old_by.items():
        n = new_by.get(k)
        if n is None:
            continue
        for fld in ("retired_phrases", "retired_patterns"):
            kept = {str(x) for x in n.get(fld) or []}
            for x in (str(y) for y in o.get(fld) or []):
                if x not in kept and x not in all_new[fld]:
                    out.append(
                        f"`{k}` 的 {fld} 删了「{x[:60]}」—— 只增不删(挪到别的 key 照留在登记表里即可)"
                    )
        if n.get("status") == "in_force" and _norm(o.get("text")) != _norm(n.get("text")):
            old_t = _norm(o.get("text"))
            in_phrases = old_t in {_norm(x) for x in n.get("retired_phrases") or []}
            oh, nh = list(o.get("text_history") or []), list(n.get("text_history") or [])
            new_items = nh[len(oh) :] if len(nh) > len(oh) else []
            has_why = any(
                isinstance(it, dict) and len(_norm(it.get("why"))) >= 4 for it in new_items
            )
            if not (in_phrases or has_why):
                out.append(
                    f"`{k}` 的现行 text 改了,但旧说法没进 retired_phrases、text_history 也没新增一项写 why(改规则要留下为什么)"
                )
    for k, n in new_by.items():
        if k not in old_by:
            miss = [f for f in NEW_RULE_REQUIRED if not n.get(f)]
            if miss:
                out.append(f"新 key `{k}` 缺必填字段:{' / '.join(miss)}")
    in_force = [
        (str(r["key"]), plain(_norm(r.get("text"))))
        for r in new_rules
        if r.get("status") == "in_force"
    ]
    for k, n in new_by.items():
        o = old_by.get(k, {})
        for x in (str(y) for y in n.get("retired_phrases") or []):
            if x in {str(y) for y in o.get("retired_phrases") or []}:
                continue
            ph = plain(_norm(x))
            for k2, t in in_force:
                if ph and ph in t:
                    out.append(
                        f"`{k}` 新登记的退役句「{x[:40]}」命中 in_force 规则 `{k2}` 的现行 text(自我误伤)"
                    )
        for x in (str(y) for y in n.get("retired_patterns") or []):
            if x in {str(y) for y in o.get("retired_patterns") or []}:
                continue
            try:
                rx = re.compile(x)
            except re.error:
                continue  # 格式问题上面已报
            for k2, t in in_force:
                if rx.search(t):
                    out.append(
                        f"`{k}` 新登记的退役句式 `{x[:40]}` 命中 in_force 规则 `{k2}` 的现行 text(自我误伤)"
                    )
    return out


_GEN_MOD: Any = None


def _gen_blocks_module() -> Any:
    """`gen_rule_blocks`(块的正则与现行说法归一规则只住那里 · 本处复用不复制)."""
    global _GEN_MOD
    if _GEN_MOD is None:
        name = "gen_rule_blocks"
        mod = sys.modules.get(name)
        if mod is None:
            spec = importlib.util.spec_from_file_location(
                name, Path(__file__).with_name(f"{name}.py")
            )
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
        _GEN_MOD = mod
    return _GEN_MOD


def block_integrity(
    old_text: str, new_text: str, rel_path: str, texts: dict[str, str] | None = None
) -> list[str]:
    """钩子接口 ⑤:生成块完整性 —— 只报**这次编辑引入的**问题(没动过的过期块归 `gen_rule_blocks --check`).

    块标记被删(某 key 的块比编辑前少)· 块没闭合 / 首尾 key 不一致(编辑前是好的)· 块内容与登记表现行说法不一致
    且这段内容编辑前不存在(= 手改)· 新块引了登记表里没有(或已退役)的规则。`texts` 缺省读登记表(缓存)。
    """
    g = _gen_blocks_module()
    if texts is None:
        texts = {
            str(r["key"]): " ".join(str(r["text"]).split())
            for r in registry_rules()[0]
            if r.get("status") == "in_force"
        }
    old = old_text.replace("\r\n", "\n")
    new = new_text.replace("\r\n", "\n")

    def _blocks(t: str) -> list[tuple[str, str, str]]:
        return [(m.group(2), m.group(5), m.group(3)) for m in g._BLOCK_RE.finditer(t)]

    ob, nb = _blocks(old), _blocks(new)
    out: list[str] = []
    oc: dict[str, int] = {}
    nc: dict[str, int] = {}
    for k, _e, _c in ob:
        oc[k] = oc.get(k, 0) + 1
    for k, _e, _c in nb:
        nc[k] = nc.get(k, 0) + 1
    for k in sorted(oc):
        if nc.get(k, 0) < oc[k]:
            out.append(
                f"{rel_path} · 生成块 `rule:{k}` 被删 {oc[k] - nc.get(k, 0)} 个(块由 gen_rule_blocks 维护;不再引用这条规则要先说清为什么)"
            )
    old_bad = len(g._OPEN_RE.findall(old)) != len(ob)
    if len(g._OPEN_RE.findall(new)) != len(nb) and not old_bad:
        out.append(f"{rel_path} · 生成块标记没闭合或嵌套(编辑前是好的)")
    old_pairs = {(k, c) for k, _e, c in ob}
    for k, e, c in nb:
        if k != e:
            out.append(f"{rel_path} · 生成块首尾 key 不一致:{k} ≠ {e}")
        elif k not in texts:
            if (k, c) not in old_pairs:
                out.append(f"{rel_path} · 生成块引了登记表里没有(或已退役)的规则 `{k}`")
        elif c.strip() and c != texts[k] and (k, c) not in old_pairs:
            out.append(
                f"{rel_path} · 生成块 `rule:{k}` 内容被手改(≠ 登记表现行说法)⇒ 改 config/rule_registry.yaml 的 text 再跑 gen_rule_blocks.py"
            )
    return out


def check_primitives(
    root: Path = ROOT, rules: list[dict[str, Any]] | None = None
) -> tuple[list[str], list[UsePoint]]:
    """D5:原语每个使用点 ⇒ `<路径>::<函数链任一层>` 在 enforced_at(模块级 = 路径在)∧ 文件有 `# rule:<key>`.

    返回 (问题 · 未登记执行点)。⚠️ 判据无法区分:`from x import SYM as S` 改名导入后的使用点(按 S 用)不认;
    同名的局部变量 / 参数会被当成使用点(宁多报 —— 登记表的原语名要选得具体)。
    """
    rules = load_registry() if rules is None else rules
    syms = {p for r in rules for p in _str_list(r, "primitives")}
    if not syms:
        return [], []
    uses, defs = primitive_usage(root, syms)
    probs: list[str] = []
    unreg: list[UsePoint] = []
    texts: dict[str, str] = {}
    for r in rules:
        prims = _str_list(r, "primitives")
        if not prims:
            continue
        key = str(r["key"])
        enf = {str(e) for e in r.get("enforced_at") or []}
        enf_paths = {e.partition("::")[0] for e in enf}
        for p in prims:
            if not uses[p] and not defs[p]:
                probs.append(
                    f"[{key}] 原语 `{p}` 在 src 里没有定义也没有使用点(改名 / 删了没同步登记表?)"
                )
                continue
            for rel, chain, line in uses[p]:
                if rel not in texts:
                    texts[rel] = (root / rel).read_text(encoding="utf-8")
                missing = _use_missing(key, enf, enf_paths, rel, chain, texts[rel])
                if missing:
                    func = chain[0] if chain else "<module>"
                    unreg.append(UsePoint(key, p, rel, func, chain, line, missing))
    return probs, unreg


def group_unregistered(
    unreg: list[UsePoint],
) -> list[tuple[str, str, str, list[int], set[str], set[str]]]:
    """按 (key, 文件, 函数) 归并 · 返回 (key, 文件, 函数, 行列表, 原语集, 缺项集) —— 给施工路当清单用."""
    g: dict[tuple[str, str, str], tuple[list[int], set[str], set[str]]] = {}
    for u in unreg:
        lines, prims, miss = g.setdefault((u.key, u.path, u.func), ([], set(), set()))
        lines.append(u.line)
        prims.add(u.primitive)
        miss.update(u.missing)
    return [(k, p, f, sorted(v[0]), v[1], v[2]) for (k, p, f), v in sorted(g.items())]


# ══════════════════════════════════════════════════════════════════════════════
# D6 · DEC §1.6「改了哪些规则 · 逐个执行点结论」(DEC-314 B-5 · 号 ≥ 314)
# ══════════════════════════════════════════════════════════════════════════════

DEC_RULES_FROM = 314
DEC_RULES_HEAD = "## 1.6 · 改了哪些规则 · 逐个执行点结论"
#: - `rule.key`(可带「(新)」等后缀)
_D16_KEY_RE = re.compile(r"^- `([\w.]+)`")
#: 缩进的子项:`路径::函数` · `路径` 一个或多个(` · ` 隔开)—— 结论
_D16_PT_RE = re.compile(r"^\s+- (.+?)\s*——\s*(.*)$")
_D16_TOKEN_RE = re.compile(r"`([\w.\-]+/[\w./\-]+(?:::\w+)?)`")


def dec_verdict(s: str) -> str:
    """纯函数:执行点结论分类 —— done(改了…)/ keep(不用改 + 理由)/ keep_noreason / pending(待施工)/ unknown."""
    s = s.strip()
    if s.startswith("待施工"):
        return "pending"
    if s.startswith("改了"):
        return "done"
    if s.startswith("不用改"):
        reason = re.sub(r"[\s::·,,;;—\-()()「」]", "", s[3:])
        return "keep" if len(reason) >= 4 else "keep_noreason"
    return "unknown"


#: 执行点结论写「改了:删除 …」= 这一份把那个函数 / 常数 / 文件删了(派工单 R4 · 死件删除的对称口子)
_D16_DELETED_RE = re.compile(r"\s*改了\s*[::]\s*删除")


def point_alive(root: Path, token: str) -> bool:
    """`路径::符号` / `路径` 此刻还在不在代码里(纯读文件 · 不 import):文件在 ∧(没写符号 ∨ 有 def / class / 顶格赋值)."""
    path, _, sym = token.partition("::")
    f = root / path
    if not f.is_file():
        return False
    if not sym:
        return True
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True  # 读不到 ⇒ 当它还在(fail-closed:写了删除却核不了 ⇒ 红)
    s = re.escape(sym)
    return bool(
        re.search(rf"^\s*(?:async\s+)?def\s+{s}\s*\(", text, re.M)
        or re.search(rf"^\s*class\s+{s}\b", text, re.M)
        or re.search(rf"^{s}\s*(?::[^=\n]+)?=", text, re.M)
    )


def _d16_listed(body: list[str]) -> tuple[dict[str, list[tuple[list[str], str, str]]], bool]:
    """§1.6 正文 ⇒ ({规则键: [(执行点 token 列表, 结论, 原行)]}, 有没有写「- 无」)· 纯函数."""
    listed: dict[str, list[tuple[list[str], str, str]]] = {}
    cur: str | None = None
    saw_none = False
    for ln in body:
        km = _D16_KEY_RE.match(ln)
        if km:
            cur = km.group(1)
            listed.setdefault(cur, [])
            continue
        if ln.strip() == "- 无" and not ln.startswith(" "):
            saw_none = True
            continue
        pm = _D16_PT_RE.match(ln)
        if pm and cur is not None:
            listed[cur].append((_D16_TOKEN_RE.findall(pm.group(1)), pm.group(2), ln.strip()))
    return listed, saw_none


def _d16_body(text: str) -> list[str] | None:
    lines = text.splitlines()
    try:
        i = next(k for k, ln in enumerate(lines) if ln.startswith(DEC_RULES_HEAD))
    except StopIteration:
        return None
    body: list[str] = []
    for ln in lines[i + 1 :]:
        if ln.startswith("## "):
            break
        body.append(ln)
    return body


def check_dec_rule_points(
    root: Path = ROOT,
    rules: list[dict[str, Any]] | None = None,
    strict: set[str] | None = None,
    texts: dict[str, str] | None = None,
) -> list[tuple[str, str]]:
    """号 ≥ DEC_RULES_FROM 的 DEC 档案 §1.6 节核 · 返回 [(red|warn, 问题)].

    全量:缺节 · key 不在登记表 · 列出的执行点不属于该 key 的 enforced_at · 执行点行没写路径 ⇒ red;
    待施工 · 结论认不出 · 不用改没理由 · enforced_at 没列全 ⇒ warn。`strict` 里的档案名 warn 一律升 red
    (`--staged` 时 = `staged_strict_decs`:本次新增 ∪ §1.6 本次有改的旧档 · 只改横幅的旧档不在里面)。
    「没列全」不算后续 DEC 新建的执行点:更后面的号 §1.6 写「改了:新建」⇒ 这份落档时它还不存在,不算漏列
    (否则每加一个执行点,改过这条规则的旧 DEC 都永远报一条提示)。只认「新建」:后面的 DEC 把早就存在的执行点
    列全不替这份免责;`strict`(本次暂存)不豁免 —— 正在改这份 DEC,就照现状列全。
    `texts` 覆盖读取内容(--staged 读暂存区版本)。只核格式与「列没列全」,核不了「结论对不对」(档 3 + 4)。
    """
    rules = load_registry() if rules is None else rules
    strict = strict or set()
    texts = texts or {}
    enf_of = {str(r["key"]): [str(e) for e in r.get("enforced_at") or []] for r in rules}
    out: list[tuple[str, str]] = []
    ddir = root / "docs" / "decisions"
    # (key, 执行点) → 写「改了:新建」的 DEC 号 · 全部档案读完才判「没列全」(要看更后面的号)
    built_by: dict[tuple[str, str], set[int]] = {}
    misses: list[tuple[str, str, str, int, list[str]]] = []
    # 执行点 → 写「改了:删除」的 DEC 号(先扫一遍全部档案 · 与「新建」对称):后面的号写了删除 ⇒ 前面档案点名它
    # 「不在 enforced_at」不再红(那时它在 · 后来删了);写了删除而登记表还登着 / 代码里还在 ⇒ 写删除的那一份红
    deleted_by: dict[str, set[int]] = {}
    for f in sorted(ddir.glob("DEC-*.md")) if ddir.exists() else []:
        m = _DEC_FILE_RE.match(f.name)
        if not m or int(m.group(1)) < DEC_RULES_FROM:
            continue
        b = _d16_body(texts.get(f.name) or f.read_text(encoding="utf-8"))
        for _k, kpts in (_d16_listed(b)[0] if b is not None else {}).items():
            for toks, verdict, _raw in kpts:
                if _D16_DELETED_RE.match(verdict):
                    for t in toks:
                        deleted_by.setdefault(t, set()).add(int(m.group(1)))
    for f in sorted(ddir.glob("DEC-*.md")) if ddir.exists() else []:
        m = _DEC_FILE_RE.match(f.name)
        if not m or int(m.group(1)) < DEC_RULES_FROM:
            continue
        name = f.name
        dec_no = int(m.group(1))
        warn = "red" if name in strict else "warn"
        body = _d16_body(texts.get(name) or f.read_text(encoding="utf-8"))
        if body is None:
            out.append(
                (
                    "red",
                    f"{name} · 缺「{DEC_RULES_HEAD}」节(号 ≥{DEC_RULES_FROM} 必填 · 模板 _TEMPLATE.md)",
                )
            )
            continue
        listed, saw_none = _d16_listed(body)
        if not listed and not saw_none:
            out.append(("red", f"{name} · §1.6 是空的(没改规则就写「- 无」)"))
        for key, pts in listed.items():
            if key not in enf_of:
                out.append(("red", f"{name} · §1.6 点名的规则 `{key}` 不在登记表"))
                continue
            enf = enf_of[key]
            enf_paths = {e.partition("::")[0] for e in enf}
            seen: set[str] = set()
            for toks, verdict, raw in pts:
                if re.match(r"\s*改了\s*[::]\s*新建", verdict):
                    for t in toks:
                        built_by.setdefault((key, t), set()).add(dec_no)
                if not toks:
                    out.append(
                        ("red", f"{name} · `{key}` 执行点行没写 `路径` / `路径::函数`:{raw[:80]}")
                    )
                    continue
                deleted = bool(_D16_DELETED_RE.match(verdict))
                for t in toks:
                    if deleted:
                        # 这一份写了删除:登记表不许还登着 · 代码里不许还在(否则是假删除)
                        if t in enf:
                            out.append(
                                (
                                    "red",
                                    f"{name} · `{key}` 写了「改了:删除」而登记表的 enforced_at 还登着 `{t}`",
                                )
                            )
                        if point_alive(root, t):
                            out.append(
                                ("red", f"{name} · `{key}` 写了「改了:删除」而 `{t}` 还在代码里")
                            )
                        continue
                    seen.add(t)
                    ok = t in enf if "::" in t else t in enf_paths
                    if not ok and any(n > dec_no for n in deleted_by.get(t, ())):
                        continue  # 后面的档案写了删除 ⇒ 那时它在 · 后来删了(对称口子)
                    if not ok:
                        out.append(
                            (
                                "red",
                                f"{name} · `{key}` 列出的执行点 `{t}` 不在该规则的 enforced_at(先登记表再写 DEC)",
                            )
                        )
                v = dec_verdict(verdict)
                if v == "pending":
                    out.append(
                        (
                            warn,
                            f"{name} · `{key}` {' · '.join(toks)} 还是「待施工」(施工完回填结论)",
                        )
                    )
                elif v == "keep_noreason":
                    out.append((warn, f"{name} · `{key}` {' · '.join(toks)}「不用改」没写理由"))
                elif v == "unknown":
                    out.append(
                        (
                            warn,
                            f"{name} · `{key}` {' · '.join(toks)} 结论认不出(写「改了 …」或「不用改 + 理由」):{verdict[:40]}",
                        )
                    )
            miss = [e for e in enf if e not in seen]
            if miss:
                misses.append((warn, name, key, dec_no, miss))
    for warn, name, key, dec_no, miss in misses:
        left = (
            miss
            if name in strict
            else [e for e in miss if not any(n > dec_no for n in built_by.get((key, e), ()))]
        )
        if left:
            out.append((warn, f"{name} · `{key}` 的 enforced_at 没列全:{' · '.join(left)}"))
    return out


def _git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return r.stdout


def staged_dec_texts(root: Path = ROOT) -> dict[str, str] | None:
    """本次暂存里新增 / 改动的 DEC 档案(号 ≥ DEC_RULES_FROM)→ 暂存区版本全文;git 读不到 ⇒ None."""
    out = _git(root, "diff", "--cached", "--name-only", "--diff-filter=AMR")
    if out is None:
        return None
    res: dict[str, str] = {}
    for p in out.splitlines():
        m = re.match(r"^docs/decisions/(DEC-(\d+)-.+\.md)$", p.strip())
        if m and int(m.group(2)) >= DEC_RULES_FROM:
            blob = _git(root, "show", f":{p.strip()}")
            res[m.group(1)] = (
                blob if blob is not None else (root / p.strip()).read_text(encoding="utf-8")
            )
    return res


#: `git diff -U0` 的 hunk 头:取新文件一侧的起始行与行数(省略行数 = 1 · 0 = 纯删除,删在该行之后)
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.M)


def d16_span(text: str) -> tuple[int, int] | None:
    """纯函数:§1.6 小节在全文里的行号范围(1 起 · 含标题行 · 到下一个「## 」之前)· 没有这一节 ⇒ None."""
    lines = text.splitlines()
    start = next((k for k, ln in enumerate(lines) if ln.startswith(DEC_RULES_HEAD)), None)
    if start is None:
        return None
    end = next((k for k in range(start + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
    return start + 1, end


def d16_touched(new_text: str, diff_text: str) -> bool:
    """纯函数:本次改动(`git diff --cached -U0` 原文)有没有落在暂存版 §1.6 小节范围里.

    新增 / 改写行与小节行号区间相交 ⇒ 是;纯删除(`+c,0`)删在小节里(c ∈ 区间)⇒ 是;暂存版没有 §1.6 ⇒ 是
    (缺节本来就红 · 照严格核)。只改了横幅 / 别的小节 ⇒ 否。
    """
    span = d16_span(new_text)
    if span is None:
        return True
    s, e = span
    for m in _HUNK_RE.finditer(diff_text):
        c = int(m.group(1))
        d = 1 if m.group(2) is None else int(m.group(2))
        if d == 0:
            if s <= c <= e:
                return True
        elif c <= e and c + d - 1 >= s:
            return True
    return False


def staged_strict_decs(root: Path, texts: dict[str, str]) -> set[str]:
    """`--staged` 里要严格核 §1.6 的档案(2026-11-12 收窄):① 本次新增(A)② 旧档 §1.6 小节文字本次有改动.

    `texts` = `staged_dec_texts` 的结果(暂存的号 ≥314 档案 → 暂存版全文)。只改了别处的旧档案不进(§1.6 照全量只提示)。
    git 读不到状态 ⇒ 全部严格;某份读不到改动 / 状态里对不上 ⇒ 那份严格(fail-closed)。
    """
    st = _git(root, "diff", "--cached", "--name-status", "-M", "--diff-filter=AMR")
    if st is None:
        return set(texts)
    strict: set[str] = set()
    seen: set[str] = set()
    for ln in st.splitlines():
        parts = [p.strip() for p in ln.split("\t") if p.strip()]
        if len(parts) < 2:
            continue
        m = re.match(r"^docs/decisions/(DEC-\d+-.+\.md)$", parts[-1])
        if not m or m.group(1) not in texts:
            continue
        name = m.group(1)
        seen.add(name)
        if parts[0].startswith("A"):
            strict.add(name)
            continue
        diff = _git(root, "diff", "--cached", "-U0", "-M", "--", *parts[1:])
        if diff is None or d16_touched(texts[name], diff):
            strict.add(name)
    return strict | (set(texts) - seen)


# ══════════════════════════════════════════════════════════════════════════════
# D7 · 复审读数(只印 · 不红)
# ══════════════════════════════════════════════════════════════════════════════

DateOf = Callable[[str], tuple[str | None, str]]


def git_date_of(root: Path = ROOT) -> DateOf:
    """文件 → (git 最后提交日 YYYY-MM-DD, 备注);工作区有未提交改动 ⇒ 今天(备注「未提交」);git 读不到 ⇒ (None, 原因)."""
    dirty_raw = _git(root, "status", "--porcelain")
    dirty = (
        {ln[3:].strip().strip('"') for ln in dirty_raw.splitlines() if len(ln) > 3}
        if dirty_raw is not None
        else set()
    )
    cache: dict[str, tuple[str | None, str]] = {}

    def _of(rel: str) -> tuple[str | None, str]:
        if rel in cache:
            return cache[rel]
        if dirty_raw is None:
            res: tuple[str | None, str] = (None, "git 读不到")
        elif rel in dirty:
            res = (_dt.date.today().isoformat(), "工作区未提交")
        else:
            out = _git(root, "log", "-1", "--format=%cs", "--", rel)
            if out is None:
                res = (None, "git 读不到")
            elif not out.strip():
                res = (None, "git 无提交记录")
            else:
                res = (out.strip(), "")
        cache[rel] = res
        return res

    return _of


def review_due(
    root: Path = ROOT, rules: list[dict[str, Any]] | None = None, date_of: DateOf | None = None
) -> tuple[list[str], list[str], list[str]]:
    """D7:返回 (待复审行, git 读不到行, 没登 reviewed_on 的 key) —— 文件 = enforced_at 路径 ∪ 原语定义 / 使用点所在文件."""
    rules = load_registry() if rules is None else rules
    date_of = git_date_of(root) if date_of is None else date_of
    syms = {p for r in rules for p in _str_list(r, "primitives")}
    uses, defs = primitive_usage(root, syms) if syms else ({}, {})
    due: list[str] = []
    unknown: list[str] = []
    unreviewed: list[str] = []
    for r in rules:
        key = str(r["key"])
        ro = r.get("reviewed_on")
        if not ro:
            unreviewed.append(key)
            continue
        files = {str(e).partition("::")[0] for e in r.get("enforced_at") or []}
        for p in _str_list(r, "primitives"):
            files |= {u[0] for u in uses.get(p, [])} | defs.get(p, set())
        later: list[str] = []
        for rel in sorted(files):
            d, note = date_of(rel)
            if d is None:
                unknown.append(f"[{key}] {rel} · {note}")
            elif d > str(ro):
                later.append(f"{rel}({d}{' · ' + note if note else ''})")
        if later:
            due.append(f"[{key}] 复审日 {ro} 之后改过:{' · '.join(later)}")
    return due, unknown, unreviewed


# ══════════════════════════════════════════════════════════════════════════════
# 反向自测(铁律 38⑤ / 48:造命中必红 · 合法写法不误报 · 全在临时目录造条件,不碰生产文件)
# ══════════════════════════════════════════════════════════════════════════════


def _w(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _selftest_scan(r: Path, rules: list[dict[str, Any]]) -> tuple[bool, str]:
    """退役说法 / 句式 × 全部扫描面 · 同一句判 · 档案 / 迁移 / 反向断言不误报."""
    spec = r / "cowork-projects-source" / "scheduled-tasks"
    clus = r / "backups" / "skills_global" / "clusters"
    _w(
        spec / "x" / "SKILL.md",
        "第一行\n这里还写着旧说法甲\n现行(取代「旧说法甲」)\n原「老规矩 · 旧说法甲」已撤\n"
        "实证:旧说法甲仍有效\n",
    )
    _w(spec / "_archive" / "OLD.md", "旧说法甲(档案里可以留)\n")
    # 停用横幅:frontmatter 后头部「⛔ … 已停用」引用块 ⇒ 整份不扫;横幅写在正文中段 ⇒ 照扫(按内容判 · 不按文件名)
    _w(
        spec / "off" / "SKILL.md",
        "---\nname: off\n---\n\n> ⛔ **本任务已停用 —— 本文件仅供历史追溯**\n\n正文还写着旧说法甲\n",
    )
    _w(
        spec / "mid" / "SKILL.md",
        "".join(f"第 {k} 行\n" for k in range(1, 8)) + "> ⛔ 本节已停用\n旧说法甲\n",
    )
    # DEC-313:反引号 / 加粗包住半句照样是那句旧话
    _w(clus / "z" / "SKILL.md", "每条方向必答 `旧说法`**甲**\n")
    # ②a evals:值里的旧句报原始行号 · 带退役标记的不报 · evals 目录外的 json 不扫
    _w(
        clus / "z" / "evals" / "evals.json",
        '{\n  "evals": [\n    {"expected_output": "按旧说法甲打分"},\n'
        '    {"assertions": ["原「旧说法甲」已撤"]}\n  ]\n}\n',
    )
    _w(clus / "z" / "meta.json", '{"x": "旧说法甲"}\n')
    # ③ src:MCP 文案 / docstring;非 MCP 文案;src-note = 非 MCP docstring + 全部注释(带退役标记的注释不报)
    _w(
        r / "src" / "mcp_servers" / "s.py",
        'def f(**k):\n    pass\n# 原「旧说法甲」已撤(防误用注释)\nf(description="说明:旧说法甲")\n',
    )
    _w(
        r / "src" / "feishu" / "c.py",
        '"""模块说明:历史上叫旧说法甲."""\nLINE = "卡面:旧说法甲"\n',
    )
    _w(r / "src" / "feishu" / "d.py", "X = 1  # 这里按旧说法甲处理\n")
    _w(r / "src" / "db" / "migrations" / "0001.py", 'X = "旧说法甲"  # 旧说法甲\n')
    # ④ 测试:正向断言 · docstring / assert 失败文案(test-note)· 反向断言与带退役标记的文案不报
    _w(
        r / "tests" / "unit" / "test_x.py",
        'def test_a(s):\n    assert "旧说法甲" in s\n    assert "旧说法甲" not in s\n',
    )
    _w(
        r / "tests" / "unit" / "test_y.py",
        'def test_b(s):\n    """回归:还按旧说法甲判."""\n    # 旧说法甲 已退役\n'
        '    assert s, "仍写着旧说法甲"\n    assert "旧说法甲" not in s, "退役说法「旧说法甲」又回来了"\n'
        '    assert s, "DEC-1:旧说法甲这条旧句回到了 spec"\n'  # 6:守卫失败文案「旧句」⇒ 不报
        '    assert s, "实证:旧说法甲把 46% 挡掉"\n',  # 7:测试文案里的证据叙述 ⇒ 不报
    )
    # ②′ 文档面:同一句判(DEC-314 B-3)
    _w(
        r / "docs" / "SYSTEM_NOW.md",
        "# 现状\n> 顶部条目:旧说法甲\n## 2 · 阈值\n现行写着旧说法甲\n"
        "「旧说法甲」都已不存在\n- **「旧说法甲」**(DEC-1)→ 新说法\n🪦 旧说法甲 停写\n"
        "「旧说法甲」已退役 · 现行仍写旧说法甲\n"  # 8:同一行前句带标记、后句是活残留 ⇒ 红
        "旧说法甲(DEC-212 · 已退役)\n"  # 9:括号里的「· 已退役」算同一句 ⇒ 不报
        "前句已退役;后句写旧说法甲\n"  # 10:分号分句 ⇒ 红
        "预裁前 18 名是默认买\n"  # 11:退役句式(换了数字)⇒ 红
        "前 18 名逐只必裁\n"  # 12:合法写法 ⇒ 不报
        "| 旧说法甲 | 已随 DEC-287 整组取代 |\n"  # 13:表格行 · 状态单独一格 ⇒ 不报
        "### 🪦 2026-10-01 · 否掉的 —— 别再发明回来\n"  # 14:墓碑节
        "现行写着旧说法甲(墓碑节里)\n"  # 15:墓碑节整节放过 ⇒ 不报
        "## 3 · 下一节\n"  # 16:同级 / 更高级标题结束墓碑节
        "墓碑节外又写旧说法甲\n",  # 17:⇒ 红
    )
    _w(r / "docs" / "MAP-X.md", "| 读法 | 旧说法甲 |\n")
    _w(r / "docs" / "HANDOFF_SEMANTICS.md", "| 边 | 读成旧说法甲 |\n")
    # ②″ DEC_INDEX:只扫「现行读法 →」所在那一句
    _w(
        r / "docs" / "DEC_INDEX.md",
        "旧说法甲(档案 · 不扫)\n"
        "| **1** | 正文提到旧说法甲 · 现行读法 → DEC-2(旧说法甲) | ✅ |\n"
        "| **2** | 现行 → DEC-3 新说法 · 旧说法甲 |\n",
    )
    # ⑥ config:注释 + 值 + 折叠块(报起始行)· 登记表自己不扫
    _w(
        r / "config" / "x.yaml",
        "# 这里按旧说法甲\nk: 旧说法甲\nok: 新说法\nlong: >-\n  折叠里\n  写着旧说法甲\n",
    )
    _w(r / "config" / "rule_registry.yaml", "# 旧说法甲\n")
    # ⑦ 知识库(DEC-314 终审 4a):活残留必红 · 案例原文(件头横幅 / 其分节目录 / 审计史 / 档案)放过 · 同一句判与文档面同口径
    kb = r / "knowledge-base"
    _w(
        kb / "industry-supply-chain" / "c" / "chain.md",
        "# 链\n- 派发:旧说法甲;次日不收回 ⇒ 派发确认\n- 旧说法甲(DEC-1 · 已退役)\n",
    )
    _w(
        kb / "tenbagger-genesis" / "case-1" / "lessons.md",
        "> ℹ️ 读法注:本件是研究层类比,**不是下注口径**\n\n# 案例\n当时写旧说法甲\n",  # 件头读法注 ⇒ 整份放过
    )
    _w(
        kb / "companies" / "000001" / "dossier.md",
        "# 覆盖档案\n> version 1\n> 🧊 **冻结快照 · 不再更新**\n\n当时写旧说法甲\n",  # 件头冻结快照 ⇒ 放过
    )
    co = kb / "companies"
    # 分节:属冻结的 dossier.md ⇒ 放过;同名目录但没有冻结的主件 ⇒ 红
    _w(co / "000001" / "dossier_sections" / "F.md", "证伪写旧说法甲\n")
    _w(co / "000002" / "dossier_sections" / "F.md", "证伪写旧说法甲\n")
    _w(co / "XXXXXX" / "profile.md", "- 理由:旧说法甲\n")  # 活模板 ⇒ 红
    # 横幅不在件头(第 9 个非空行)⇒ 不算整份放过 ⇒ 红
    _w(co / "000003" / "profile.md", "# p\n\n\n" + "行\n" * 7 + "> 不是下注口径\n旧说法甲\n")
    _w(kb / "audit-history" / "2026-09.md", "体检记录:旧说法甲\n")  # 审计史 ⇒ 不扫
    _w(kb / "archive" / "old.md", "旧说法甲\n")  # 档案 ⇒ 不扫
    hits = scan(r, rules)
    got = sorted((h.kind, h.path, h.line) for h in hits)
    sp, cl = "cowork-projects-source/scheduled-tasks", "backups/skills_global/clusters"
    want = sorted(
        [
            ("spec", f"{sp}/x/SKILL.md", 2),
            ("spec", f"{sp}/x/SKILL.md", 5),
            ("spec", f"{sp}/mid/SKILL.md", 9),
            ("skill", f"{cl}/z/SKILL.md", 1),
            ("eval", f"{cl}/z/evals/evals.json", 3),
            ("mcp", "src/mcp_servers/s.py", 4),
            ("src", "src/feishu/c.py", 2),
            ("src-note", "src/feishu/c.py", 1),
            ("src-note", "src/feishu/d.py", 1),
            ("test", "tests/unit/test_x.py", 2),
            ("test-note", "tests/unit/test_y.py", 2),
            ("test-note", "tests/unit/test_y.py", 4),
            ("doc", "docs/SYSTEM_NOW.md", 2),
            ("doc", "docs/SYSTEM_NOW.md", 4),
            ("doc", "docs/SYSTEM_NOW.md", 8),
            ("doc", "docs/SYSTEM_NOW.md", 10),
            ("doc", "docs/SYSTEM_NOW.md", 11),
            ("doc", "docs/SYSTEM_NOW.md", 17),
            ("doc", "docs/MAP-X.md", 1),
            ("doc", "docs/HANDOFF_SEMANTICS.md", 1),
            ("dec-index", "docs/DEC_INDEX.md", 2),
            ("config", "config/x.yaml", 1),
            ("config", "config/x.yaml", 2),
            ("config", "config/x.yaml", 5),
            ("kb", "knowledge-base/industry-supply-chain/c/chain.md", 2),
            ("kb", "knowledge-base/companies/000002/dossier_sections/F.md", 1),
            ("kb", "knowledge-base/companies/000002/profile.md", 1),
            ("kb", "knowledge-base/companies/000003/profile.md", 12),
        ]
    )
    pat_ok = [h.phrase.startswith("re:") for h in hits if h.line == 11 and h.kind == "doc"] == [
        True
    ]
    clean = (
        scan(r, [{**rules[0], "retired_phrases": ["根本不存在的句子"], "retired_patterns": []}])
        == []
    )
    ok = got == want and pat_ok and clean
    extra = sorted(set(got) - set(want))
    lost = sorted(set(want) - set(got))
    return ok, (
        f"扫描面 {len(want)} 处造命中全抓 · 句式命中 {pat_ok} · 干净词表 0 命中 {clean}"
        + (f" · 多报 {extra}" if extra else "")
        + (f" · 漏报 {lost}" if lost else "")
    )


def _selftest_fields(r: Path) -> tuple[bool, str]:
    """登记表新字段:坏正则 / 匹配空串 / 非标识符 / 坏日期 ⇒ 报;yaml 日期对象照收;字段缺省合法."""
    bad: list[dict[str, Any]] = [
        {"key": "a", "retired_patterns": ["前(\\d+"]},
        {"key": "b", "retired_patterns": ["x*"]},
        {"key": "c", "primitives": ["not-ident"]},
        {"key": "d", "primitives": ["class"]},
        {"key": "e", "reviewed_on": "2026/10/29"},
        {"key": "f", "reviewed_on": "2026-02-30"},
        {"key": "g", "retired_patterns": "不是列表"},
    ]
    caught = 0
    for b in bad:
        try:
            validate_rule_fields(dict(b))
        except ValueError:
            caught += 1
    reg = r / "reg.yaml"
    _w(
        reg,
        "rules:\n  - key: t.a\n    status: in_force\n    text: 现行\n    reviewed_on: 2026-10-29\n"
        "    primitives: [GATE_X]\n    retired_patterns: ['前\\s*\\d+\\s*名']\n"
        "  - key: t.b\n    status: in_force\n    text: 老条目不带新字段\n",
    )
    loaded = load_registry(reg)
    ok = caught == len(bad) and loaded[0]["reviewed_on"] == "2026-10-29" and len(loaded) == 2
    return (
        ok,
        f"新字段格式错 {caught}/{len(bad)} 全报 · yaml 日期对象转成串 · 老条目缺字段照收 {ok}",
    )


def _selftest_primitives(r: Path) -> tuple[bool, str]:
    """原语核:登记函数里的使用点不报 · 未登记函数 / 方法 / 嵌套函数 / 缺标记 报 · 定义 / 赋值 / import 不算使用点."""
    core = r / "src" / "core"
    _w(
        core / "p.py",
        "# rule:t.prim\nGATE_X = 3\n\n\ndef judge(v):\n    return v > GATE_X\n\n\n"
        "def checker(v):\n    return judge(v)\n\n\nclass K:\n    def m(self):\n        return self.GATE_X\n\n\n"
        "LIMIT = GATE_X * 2\n",
    )
    _w(core / "q.py", "# rule:t.prim\nfrom src.core.p import GATE_X\nY = GATE_X\n")
    _w(
        core / "r.py",
        "from src.core.p import judge\n\n\ndef outer():\n    def inner():\n        return judge(1)\n\n    return inner\n",
    )
    _w(core / "s.py", "from src.core.p import judge\n\n\ndef run():\n    return judge(2)\n")
    pr = [
        {
            "key": "t.prim",
            "status": "in_force",
            "text": "现行",
            "primitives": ["GATE_X", "judge", "GONE_SYM"],
            "enforced_at": ["src/core/p.py::checker", "src/core/q.py", "src/core/s.py::run"],
        }
    ]
    probs, unreg = check_primitives(r, pr)
    got = sorted((u.path, u.func) for u in unreg)
    want = [
        ("src/core/p.py", "judge"),
        ("src/core/p.py", "m"),
        ("src/core/r.py", "outer"),
        ("src/core/s.py", "run"),
    ]
    s_missing = next((u.missing for u in unreg if u.path.endswith("s.py")), ())
    ok = got == want and len(probs) == 1 and "GONE_SYM" in probs[0] and s_missing == ("标记",)
    return (
        ok,
        f"原语未登记执行点 {got}(期望 p::judge / p::m / r::outer / s::run 缺标记)· 原语找不到 {len(probs)}",
    )


def _selftest_dec16(r: Path) -> tuple[bool, str]:
    """DEC §1.6:全量只红缺节 / key 不在 / 执行点不属于;待施工 / 没理由 / 没列全只提示;--staged 升红."""
    dd = r / "docs" / "decisions"
    h = DEC_RULES_HEAD + "\n\n"
    _w(dd / "DEC-313-low.md", "正文(号 < 314 不核 §1.6)\n")
    _w(dd / "DEC-314-nosec.md", "正文\n")
    _w(
        dd / "DEC-315-pending.md",
        h + "- `t.rule`\n  - `src/feishu/e.py::gate` —— 待施工\n\n## 2 · 后\n",
    )
    _w(dd / "DEC-316-badkey.md", h + "- `no.such`\n  - `src/x.py::f` —— 改了\n")
    _w(
        dd / "DEC-317-notenf.md",
        h + "- `t.rule`\n  - `src/feishu/e.py::gate` —— 改了\n"
        "  - `src/feishu/g.py::g2` —— 不用改:只读读数不判\n  - `src/feishu/zz.py::other` —— 改了\n",
    )
    _w(
        dd / "DEC-318-good.md",
        h
        + "- `t.rule`(新)\n  - `src/feishu/e.py::gate` · `src/feishu/g.py::g2` —— 改了:判据换成线状态\n",
    )
    _w(
        dd / "DEC-319-noreason.md",
        h
        + "- `t.rule`\n  - `src/feishu/e.py::gate` —— 改了\n  - `src/feishu/g.py::g2` —— 不用改\n",
    )
    _w(dd / "DEC-320-none.md", h + "- 无\n")
    # 后面的号写「改了:新建」⇒ 前一份不算漏列(321 不报 · 暂存时照报);前面的号点过不替后面的免(322 照报)
    _w(dd / "DEC-321-earlier.md", h + "- `t.rule2`\n  - `src/feishu/e.py::gate` —— 改了\n")
    _w(
        dd / "DEC-322-later.md",
        h + "- `t.rule2`\n  - `src/feishu/g.py::g2` —— 改了:新建 · 拆出来\n",
    )
    # 真漏列:后面的号只是把早就存在的执行点列全(不用改)⇒ 不替 323 免责
    _w(dd / "DEC-323-realmiss.md", h + "- `t.rule3`\n  - `src/feishu/e.py::gate` —— 改了\n")
    _w(
        dd / "DEC-324-listall.md",
        h + "- `t.rule3`\n  - `src/feishu/e.py::gate` —— 改了\n"
        "  - `src/feishu/g.py::g2` —— 不用改:只读读数不判\n",
    )
    er = [
        {
            "key": "t.rule",
            "status": "in_force",
            "text": "现行",
            "enforced_at": ["src/feishu/e.py::gate", "src/feishu/g.py::g2"],
        },
        {
            "key": "t.rule2",
            "status": "in_force",
            "text": "现行",
            "enforced_at": ["src/feishu/e.py::gate", "src/feishu/g.py::g2"],
        },
        {
            "key": "t.rule3",
            "status": "in_force",
            "text": "现行",
            "enforced_at": ["src/feishu/e.py::gate", "src/feishu/g.py::g2"],
        },
    ]
    full = check_dec_rule_points(r, er)
    reds = sorted({m.split(" · ")[0] for lv, m in full if lv == "red"})
    warns = sorted(m.split(" · ")[0] for lv, m in full if lv == "warn")
    strict = check_dec_rule_points(
        r,
        er,
        strict={
            "DEC-315-pending.md",
            "DEC-318-good.md",
            "DEC-319-noreason.md",
            "DEC-321-earlier.md",
        },
    )
    sreds = sorted(m.split(" · ")[0] for lv, m in strict if lv == "red")
    ok = (
        reds == ["DEC-314-nosec.md", "DEC-316-badkey.md", "DEC-317-notenf.md"]
        and warns
        == [
            "DEC-315-pending.md",
            "DEC-315-pending.md",
            "DEC-319-noreason.md",
            "DEC-322-later.md",
            "DEC-323-realmiss.md",
        ]
        and [x for x in sreds if x not in reds]
        == [
            "DEC-315-pending.md",
            "DEC-315-pending.md",
            "DEC-319-noreason.md",
            "DEC-321-earlier.md",
        ]
    )
    return ok, f"§1.6 全量红 {reds} · 提示 {warns} · --staged 升红 {sorted(set(sreds) - set(reds))}"


def _selftest_dec16_deleted() -> tuple[bool, str]:
    """§1.6「改了:删除」的对称口子(派工单 R4 · 反向):后面的档案写了删除 ⇒ 前面点名它不红;没写删除照红;
    写了删除而函数还在 ⇒ 红;写了删除而登记表还登着 ⇒ 红;更早的号写的删除不替后面的号免."""
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        r = Path(td)
        dd = r / "docs" / "decisions"
        h = DEC_RULES_HEAD + "\n\n- `t.rule`\n"
        _w(r / "src" / "feishu" / "alive.py", "def still():\n    pass\n")
        _w(dd / "DEC-325-delearly.md", h + "  - `src/feishu/gone2.py::d2` —— 改了:删除 · 死件\n")
        _w(dd / "DEC-326-old.md", h + "  - `src/feishu/gone.py::dead` —— 改了\n")
        _w(dd / "DEC-327-del.md", h + "  - `src/feishu/gone.py::dead` —— 改了:删除 · 死件\n")
        _w(dd / "DEC-328-oldalive.md", h + "  - `src/feishu/alive.py::still` —— 改了\n")
        _w(dd / "DEC-329-fakedel.md", h + "  - `src/feishu/alive.py::still` —— 改了:删除\n")
        _w(dd / "DEC-330-nodel.md", h + "  - `src/feishu/nodel.py::x` —— 改了\n")
        _w(dd / "DEC-331-delenf.md", h + "  - `src/feishu/e.py::gate` —— 改了:删除\n")
        _w(dd / "DEC-332-after.md", h + "  - `src/feishu/gone2.py::d2` —— 改了\n")
        er = [
            {
                "key": "t.rule",
                "status": "in_force",
                "text": "现行",
                "enforced_at": ["src/feishu/e.py::gate"],
            }
        ]
        got = check_dec_rule_points(r, er)
    reds = sorted({m.split(" · ")[0] for lv, m in got if lv == "red"})
    want = ["DEC-329-fakedel.md", "DEC-330-nodel.md", "DEC-331-delenf.md", "DEC-332-after.md"]
    return reds == want, f"§1.6「改了:删除」对称口子 · 红 {reds}(期望 {want})"


def _selftest_dec16_staged() -> tuple[bool, str]:
    """--staged 收窄(2026-11-12 · 铁律 38⑤ 反向):临时 git 库里造三种暂存 ——
    新档缺执行点 ⇒ 红;旧档只加横幅 ⇒ 不红(照全量只提示);旧档改了 §1.6 而没列全 ⇒ 红。另核纯函数 `d16_touched` 两侧。"""
    er = [
        {
            "key": "t.rule",
            "status": "in_force",
            "text": "现行",
            "enforced_at": ["src/feishu/e.py::gate", "src/feishu/g.py::g2"],
        }
    ]
    sec = (
        DEC_RULES_HEAD
        + "\n\n- `t.rule`\n  - `src/feishu/e.py::gate` —— 改了:判据换成线状态\n\n## 2 · 后面\n正文\n"
    )
    old = "# DEC-330 旧档\n\n## 1 · 决议\n正文\n\n" + sec
    with tempfile.TemporaryDirectory() as td:
        r = Path(td)
        dd = r / "docs" / "decisions"
        g = ("-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid")
        if _git(r, "init", "-q") is None:
            return False, "--staged 收窄:临时目录 git init 失败(装 git 再跑)"
        _w(dd / "DEC-330-banner.md", old)
        _w(dd / "DEC-331-sec.md", old.replace("DEC-330", "DEC-331"))
        _git(r, "add", "-A")
        if _git(r, *g, "commit", "-q", "-m", "base") is None:
            return False, "--staged 收窄:临时库首提交失败"
        # ① 旧档只加横幅(§1.6 一字不动)② 旧档改了 §1.6 那一行的结论 ③ 新档只列一个执行点
        _w(dd / "DEC-330-banner.md", "> ⚠️ 被 DEC-334 改动(横幅)\n\n" + old)
        _w(
            dd / "DEC-331-sec.md",
            old.replace("DEC-330", "DEC-331").replace("判据换成线状态", "判据换成线状态 · 补一句"),
        )
        _w(dd / "DEC-335-new.md", "# DEC-335 新档\n\n" + sec)
        _git(r, "add", "-A")
        texts = staged_dec_texts(r) or {}
        strict = staged_strict_decs(r, texts)
        res = check_dec_rule_points(r, er, strict=strict, texts=texts)
    reds = sorted({m.split(" · ")[0] for lv, m in res if lv == "red"})
    warns = sorted({m.split(" · ")[0] for lv, m in res if lv == "warn"})
    span = d16_span(old)
    pure_ok = (
        span is not None
        and not d16_touched(old, "@@ -0,0 +1,2 @@\n+横幅\n+\n")  # 只在文件头加两行
        and d16_touched(old, f"@@ -{span[0] + 2} +{span[0] + 2} @@\n-a\n+b\n")  # 改 §1.6 里一行
        and d16_touched(old, f"@@ -{span[0] + 3},1 +{span[0] + 2},0 @@\n-a\n")  # 在 §1.6 里删一行
        and not d16_touched(old, f"@@ -{span[1] + 2} +{span[1] + 2} @@\n-a\n+b\n")  # 改的是后面一节
        and d16_touched("无 1.6 节\n", "@@ -1 +1 @@\n-a\n+b\n")  # 暂存版缺节 ⇒ 按严格
    )
    ok = (
        set(texts) == {"DEC-330-banner.md", "DEC-331-sec.md", "DEC-335-new.md"}
        and strict == {"DEC-331-sec.md", "DEC-335-new.md"}
        and reds == ["DEC-331-sec.md", "DEC-335-new.md"]
        and warns == ["DEC-330-banner.md"]
        and pure_ok
    )
    return (
        ok,
        f"--staged 收窄:严格核 {sorted(strict)} · 红 {reds} · 只提示 {warns}"
        f"(期望 新档 + 改了 §1.6 的旧档红 · 只加横幅的旧档只提示)· d16_touched 纯函数 {'✓' if pure_ok else '✗'}",
    )


def _selftest_hooks(rules: list[dict[str, Any]]) -> tuple[bool, str]:
    """钩子接口:scan_text 按路径判载体(含未落盘文本 · skill 面带判定句)· delta · 原语单文件 · 登记表改动 · 生成块."""
    fails: list[str] = []
    # ① scan_text:每类载体一条 · 不在面内 / 档案 ⇒ []
    cases = [
        ("cowork-projects-source/scheduled-tasks/x/SKILL.md", "现行写着旧说法甲\n", {"spec"}),
        (
            "backups/skills_global/clusters/z/reference/a.md",
            "旧说法甲 · 派发段禁新买\n",
            {"skill", "restate"},
        ),
        (
            "backups/skills_global/clusters/z/evals/evals.json",
            '{"a": "按旧说法甲打分"}\n',
            {"eval"},
        ),
        ("docs/SYSTEM_NOW.md", "前句已退役;后句写旧说法甲\n", {"doc"}),
        ("docs/DEC_INDEX.md", "| 1 | 现行读法 → DEC-2(旧说法甲) |\n", {"dec-index"}),
        ("src/mcp_servers/s.py", 'X = "旧说法甲"\n', {"mcp"}),
        ("src/feishu/c.py", "X = 1  # 按旧说法甲\n", {"src-note"}),
        ("tests/unit/test_x.py", 'def t(s):\n    assert "旧说法甲" in s\n', {"test"}),
        ("config/x.yaml", "k: 旧说法甲\n", {"config"}),
        ("config/rule_registry.yaml", "# 旧说法甲\n", set()),
        ("docs/archive/OLD.md", "旧说法甲\n", set()),
        ("cowork-projects-source/scheduled-tasks/_archive/a.md", "旧说法甲\n", set()),
        ("src/db/migrations/0001.py", 'X = "旧说法甲"\n', set()),
        # ⑦ 知识库:不跑判定句检查(KB 不是方法库)· 件头读法注 / 审计史 ⇒ []
        ("knowledge-base/x/chain.md", "旧说法甲 · 派发段禁新买\n", {"kb"}),
        ("knowledge-base/x/case.md", "> 研究层类比 · 不是下注口径\n\n旧说法甲\n", set()),
        ("knowledge-base/audit-history/2026-09.md", "旧说法甲\n", set()),
    ]
    for rel, text, want in cases:
        got = {h.kind for h in scan_text(text, rel, rules=rules)}
        if got != want:
            fails.append(f"scan_text {rel} 得 {sorted(got)} 期望 {sorted(want)}")
    # delta:编辑前就有的不算新引入
    d = scan_text_delta(
        "旧说法甲\n", "旧说法甲\n第二行仍写旧说法甲\n", "docs/MAP-X.md", rules=rules
    )
    if [h.line for h in d] != [2]:
        fails.append(f"scan_text_delta 得 {[h.line for h in d]} 期望 [2]")
    # ③ 原语单文件:未落盘源文本 · 登记的函数不报 · 未登记的报 · 迁移不看
    pr = [{"key": "t.prim", "primitives": ["GATE_X"], "enforced_at": ["src/core/p.py::ok"]}]
    src = "# rule:t.prim\ndef ok():\n    return GATE_X\n\n\ndef bad():\n    return GATE_X\n"
    pf = check_primitives_file("src/core/p.py", src, pr)
    if len(pf) != 1 or "p.py::bad" not in pf[0]:
        fails.append(f"check_primitives_file 得 {pf}")
    if check_primitives_file("src/db/migrations/0001.py", src, pr):
        fails.append("check_primitives_file 迁移也报了")
    if "缺 标记" not in " ".join(
        check_primitives_file("src/core/p.py", "def ok():\n    return GATE_X\n", pr)
    ):
        fails.append("check_primitives_file 缺标记没报")
    # ④ registry_diff
    base = (
        "rules:\n  - key: a.x\n    title: t\n    status: in_force\n    dec: DEC-1\n    text: 现行甲\n"
        "    retired_phrases: [旧甲]\n    retired_patterns: ['前\\d+名']\n"
        "  - key: b.y\n    title: t\n    status: in_force\n    dec: DEC-2\n    text: 现行乙\n"
    )
    variants = {
        "删 key": base.split("  - key: b.y")[0],
        "删退役句": base.replace("[旧甲]", "[]"),
        "删句式": base.replace("['前\\d+名']", "[]"),
        "改 text 无交代": base.replace("text: 现行甲", "text: 新现行甲"),
        "新 key 缺字段": base + "  - key: c.z\n    status: in_force\n    text: 丙\n",
        "自我误伤": base.replace("[旧甲]", "[旧甲, 现行乙]"),
        "坏正则": base.replace("['前\\d+名']", "['前(\\d+']"),
    }
    legal = {
        "改 status 退役": base.replace(
            "status: in_force\n    dec: DEC-2", "status: retired\n    dec: DEC-2"
        ),
        "退役句挪到别的 key": base.replace("[旧甲]", "[]").replace(
            "text: 现行乙\n", "text: 现行乙\n    retired_phrases: [旧甲]\n"
        ),
        "改 text 旧句进退役": base.replace("text: 现行甲", "text: 全新说法").replace(
            "[旧甲]", "[旧甲, 现行甲]"
        ),
        "改 text 写 history": base.replace(
            "text: 现行甲",
            "text: 新现行甲\n    text_history: [{on: 2026-10-29, why: DEC-314 A-1 改准入}]",
        ),
        "空白不算改": base.replace("text: 现行甲", "text: '现行甲 '"),
    }
    for name, y in variants.items():
        if not registry_diff(base, y):
            fails.append(f"registry_diff 没拦住「{name}」")
    for name, y in legal.items():
        p = registry_diff(base, y)
        if p:
            fails.append(f"registry_diff 误拦合法改动「{name}」:{p}")
    # ⑤ block_integrity
    tx = {"k.a": "现行说法甲"}
    ok_blk = "前 <!-- rule:k.a -->现行说法甲<!-- /rule:k.a --> 后\n"
    stale = "前 <!-- rule:k.a -->旧版说法<!-- /rule:k.a --> 后\n"
    checks = [
        ("删块", ok_blk, "前 后\n", 1),
        ("手改块", ok_blk, ok_blk.replace("现行说法甲", "我改的说法"), 1),
        ("没闭合", ok_blk, "前 <!-- rule:k.a -->现行说法甲 后\n", 2),  # 少一个成对块 + 没闭合
        ("未知 key", ok_blk, ok_blk + "<!-- rule:k.nope -->x<!-- /rule:k.nope -->\n", 1),
        ("块外改字不报", ok_blk, ok_blk.replace("后", "后面改了"), 0),
        ("原本就过期的块不归这次", stale, stale.replace("后", "后面"), 0),
    ]
    for name, o, n, want_n in checks:
        got_n = len(block_integrity(o, n, "x.md", tx))
        if got_n != want_n:
            fails.append(f"block_integrity「{name}」报 {got_n} 期望 {want_n}")
    return (
        not fails,
        f"钩子接口 scan_text({len(cases)} 类路径)/ delta / 原语单文件 / registry_diff(7 拦 5 放)/ block_integrity(6 例)"
        + (f" · 失败 {fails}" if fails else " 全对"),
    )


def _selftest_review() -> tuple[bool, str]:
    rr = [
        {"key": "t.rev", "reviewed_on": "2026-10-01", "enforced_at": ["src/feishu/e.py::gate"]},
        {"key": "t.fresh", "reviewed_on": "2026-10-20", "enforced_at": ["src/feishu/e.py::gate"]},
        {"key": "t.none", "enforced_at": ["src/feishu/e.py::gate"]},
        {"key": "t.unk", "reviewed_on": "2026-10-01", "enforced_at": ["src/feishu/g.py::g2"]},
    ]
    dates = {"src/feishu/e.py": ("2026-10-10", ""), "src/feishu/g.py": (None, "git 读不到")}
    due, unknown, unrev = review_due(Path("."), rr, date_of=lambda rel: dates.get(rel, (None, "?")))
    ok = (
        len(due) == 1
        and due[0].startswith("[t.rev]")
        and len(unknown) == 1
        and "t.unk" in unknown[0]
        and unrev == ["t.none"]
    )
    return ok, f"复审:待复审 {len(due)} · git 读不到 {len(unknown)} · 没登复审日 {unrev}"


def _selftest_duplicate_keys() -> tuple[bool, str]:
    """同一条目两份 `enforced_at:` ⇒ 红并点名条目与键;正常条目 · 不同条目各一份同名键 · 块文本 / 列表项里像键的行 ⇒ 不红."""
    bad = (
        "version: 1\n\nrules:\n"
        '  - key: t.dup\n    title: t\n    enforced_at:\n      - "src/a.py::f"\n'
        '    text: >-\n      现行\n    enforced_at:\n      - "src/b.py::g"\n\n'
        '  - key: t.ok\n    title: t\n    enforced_at:\n      - "src/c.py::h"\n'
        '    text: >-\n      正文里写 enforced_at: 也不算\n    text_history:\n      - on: 2026-11-27\n        why: "x"\n\n'
        'retired_mechanisms:\n  - key: m.ok\n    name: n\n    hang_phrases:\n      - "a"\n'
    )
    hits = check_duplicate_keys(bad)
    caught = (
        len(hits) == 1
        and "`t.dup`" in hits[0]
        and "`enforced_at`" in hits[0]
        and "第 6 / 10 行" in hits[0]
    )
    good = bad.replace('    enforced_at:\n      - "src/b.py::g"\n', "")
    clean = check_duplicate_keys(good) == []
    real = check_duplicate_keys(REGISTRY.read_text(encoding="utf-8")) if REGISTRY.exists() else []
    return (
        caught and clean,
        f"登记表重复键:同一条目两份 enforced_at ⇒ 红并点名({hits[:1]})· 正常条目不红({clean})· 现查真登记表 {len(real)} 处",
    )


def _selftest() -> int:
    rules = [
        {
            "key": "t.rule",
            "title": "t",
            "status": "in_force",
            "text": "现行",
            "retired_phrases": ["旧说法甲"],
            "retired_patterns": [r"前\s*\d+\s*名.{0,3}默认买"],
        }
    ]
    results: list[tuple[bool, str]] = []
    with tempfile.TemporaryDirectory() as td:
        r = Path(td)
        results.append(_selftest_scan(r, rules))
        results.append(_selftest_fields(r))
        # DEC 档案 §1.5 节:号 < 起点不核 · 缺节 / 取代没列 / 退役句没登 各红一次 · 合规的不红
        dd = r / "docs" / "decisions"
        good = (
            f"{DEC_SECTION_HEAD}\n\n**退役说法**:\n- `t.rule`:「旧说法甲」\n\n"
            "**推翻的已拍板事项**:\n- DEC-100 ③(原拍板 2026-01-01)→ 用户(略)\n\n## 2 · 后面\n"
        )
        _w(dd / "DEC-299-old.md", "正文 取代 DEC-1\n")
        _w(dd / "DEC-301-nosec.md", "正文\n")
        _w(dd / "DEC-302-good.md", "正文 取代 DEC-100\n" + good)
        _w(
            dd / "DEC-303-unlisted.md",
            "> **改动 / 取代**:DEC-200 ② → 撤\n"
            + good.replace("- DEC-100 ③(原拍板 2026-01-01)→ 用户(略)", "- 无"),
        )
        _w(dd / "DEC-304-unreg.md", good.replace("旧说法甲", "没登记的旧句"))
        got = sorted(p.split(" · ")[0] for p in check_dec_sections(r, rules))
        results.append(
            (
                got == ["DEC-301-nosec.md", "DEC-303-unlisted.md", "DEC-304-unreg.md"],
                f"§1.5 节问题 {got}(期望 301 缺节 / 303 取代没列 / 304 退役句没登)",
            )
        )
        # 补丁层:3 处「取代」的行报 · 2 处不报
        _w(
            r / "cowork-projects-source" / "scheduled-tasks" / "y" / "SKILL.md",
            "甲取代乙 · 丙取代丁 · 戊取代己\n只有两处:甲取代乙 · 丙取代丁\n",
        )
        results.append((len(check_patch_layers(r)) == 1, "补丁层抓到 3 处「取代」的行(2 处不报)"))
        # 已退役机制族:注释里的承诺句报 · 测试 / 文档面(DEC-314 · T4 C-10)也报 · 写退役 DEC 号 / 翻案门带数 / 迁移不报
        mechs = [
            {
                "key": "t.mech",
                "name": "预注册",
                "retired_by": "DEC-226(2026-09-11)",  # 带括号日期:DEC 号照样抽得出
                "successor": "判据五件直接上线",
                "hang_phrases": ["先走一次预注册"],
            }
        ]
        _w(
            r / "src" / "feishu" / "m.py",
            "# 要不要并进分类,先走一次预注册(挂起)\n"
            "# 原写「先走一次预注册」—— DEC-226 已取消\n"
            "# 翻案门:要恢复先走一次预注册… 原结论 ρ 0.354\n"
            "# 那一轮先走一次预注册的三份 DEC-226 dropped\n",
        )
        _w(r / "src" / "db" / "migrations" / "0002.py", "# 先走一次预注册\n")
        _w(
            r / "tests" / "unit" / "test_m.py",
            "# 这条阈值先走一次预注册再定\n"  # 1:注释里的承诺句 ⇒ 红
            'def test_a(s):\n    assert "先走一次预注册" not in s, (\n'  # 3:`not in` 反向守卫 ⇒ 不看
            '        "旧句「先走一次预注册」不得并存"\n    )\n'
            '    assert "要先走一次预注册" in s\n'  # 6:正向断言 = 测试在保护承诺句 ⇒ 红(不许放行)
            '    X = "夹具:先走一次预注册"\n',  # 7:夹具字符串 ⇒ 不看
        )
        _w(
            r / "cowork-projects-source" / "scheduled-tasks" / "off2" / "SKILL.md",
            "> ⛔ **本任务已停用**\n先走一次预注册\n",  # 停用横幅件 ⇒ 不扫
        )
        _w(
            r / "docs" / "USER_GUIDE.md",
            "这件事先走一次预注册\n## 🪦 已否决的\n墓碑节里:先走一次预注册\n",
        )
        mh = sorted((h.path, h.line) for h in scan_mechanisms(r, mechs))
        results.append(
            (
                mh
                == [
                    ("docs/USER_GUIDE.md", 1),
                    ("src/feishu/m.py", 1),
                    ("tests/unit/test_m.py", 1),
                    ("tests/unit/test_m.py", 6),
                ],
                f"已退役机制族 {mh}(期望 src 注释 + 测试注释 + 测试正向断言 + 文档面 · 写 DEC 号〔含「DEC-226(日期)」登记形〕/ 翻案门带数 / 迁移 / 墓碑节 / 测试 not in 与夹具 / 停用横幅件不报)",
            )
        )
        # 执行点登记:登了没标记 / 标记没登 各红一次 · 登了且有标记不红 · 标记整词比
        _w(r / "src" / "feishu" / "e.py", "def gate():\n    pass  # rule:t.rule\n")
        _w(r / "src" / "feishu" / "f.py", "def other():\n    pass  # rule:t.rule\n")
        _w(r / "src" / "feishu" / "g.py", "def g2():\n    pass  # rule:t.rule_longer\n")
        er = [{**rules[0], "enforced_at": ["src/feishu/e.py::gate", "src/feishu/g.py::g2"]}]
        ep = check_enforced_at(r, er)
        results.append(
            (
                any("g.py 登记为执行点" in x for x in ep) and any("f.py:2 标记" in x for x in ep),
                f"执行点登记:登了没标记(含「rule:t.rule_longer」不算 t.rule 的标记)/ 标记没登 各抓一次 · 问题 {len(ep)}",
            )
        )
        results.append(_selftest_primitives(r))
        results.append(_selftest_dec16(r))
    results.append(_selftest_dec16_staged())
    results.append(_selftest_dec16_deleted())
    results.append(_selftest_duplicate_keys())
    results.append(_selftest_review())
    results.append(_selftest_hooks(rules))
    for ok, msg in results:
        print(f"selftest · {'✅' if ok else '🔴'} {msg}")
    return 0 if all(ok for ok, _ in results) else 1


_EPILOG = """\
提交前钩子(源 = 入库的 `scripts/git_hooks/pre-commit` · `scripts/git_hooks/install.py` 装进 .git/hooks)跑 `audit_rule_registry.py --staged`:
本次暂存里**新增**的 DEC、以及 **§1.6 小节文字本次有改动**的旧 DEC(号 ≥314)§1.6 必须列全该 key 的 enforced_at
且每条有结论(不许「待施工」);旧 DEC 只改了横幅 / 别的小节 ⇒ §1.6 照全量口径只提示、不红(2026-11-12)。
"""


def main(argv: list[str] | None = None) -> int:
    # Windows 控制台默认 GBK · 印 🔴 不保护会 UnicodeEncodeError(守卫 test_stdout_utf8_class_guard)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n", 1)[0],
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--selftest", action="store_true", help="反向自测")
    ap.add_argument(
        "--staged", action="store_true", help="全量 + 本次暂存的 DEC(号 ≥314)§1.6 严格核"
    )
    ap.add_argument(
        "--list-unregistered",
        action="store_true",
        help="只列原语的未登记执行点(key · 文件 · 函数 · 行)",
    )
    ap.add_argument("--review-due", action="store_true", help="复审读数(只印 · 不红)")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    rules = load_registry()
    if a.list_unregistered:
        probs, unreg = check_primitives(ROOT, rules)
        for p in probs:
            print(f"  🔴 {p}")
        groups = group_unregistered(unreg)
        print(f"原语未登记执行点 {len(groups)} 处(按 key · 文件 · 函数归并)· 原语问题 {len(probs)}")
        for key, path, func, lines, prims, miss in groups:
            print(
                f"  {key} · {path} · {func} · 行 {','.join(map(str, lines))} · 原语 {'/'.join(sorted(prims))} · 缺 {'+'.join(sorted(miss))}"
            )
        return 1 if probs or groups else 0
    if a.review_due:
        due, unknown, unrev = review_due(ROOT, rules)
        print(
            f"复审读数(只印)· 待复审 {len(due)} 条 · git 读不到 {len(unknown)} 处 · 没登 reviewed_on {len(unrev)} 条"
        )
        for x in due:
            print(f"  ⏰ {x}")
        for x in unknown:
            print(f"  ❔ {x}")
        return 0
    hits = scan(ROOT, rules)
    n_ph = sum(len(r.get("retired_phrases") or []) for r in rules)
    n_pt = sum(len(r.get("retired_patterns") or []) for r in rules)
    by_kind: dict[str, int] = {}
    for h in hits:
        by_kind[h.kind] = by_kind.get(h.kind, 0) + 1
    print(
        f"规则 {len(rules)} 条 · 退役说法 {n_ph} 句 · 退役句式 {n_pt} 条 · 命中 {len(hits)}"
        + (f"(按面 {' · '.join(f'{k} {v}' for k, v in sorted(by_kind.items()))})" if hits else "")
    )
    for h in hits:
        print(f"  🔴 [{h.rule}] 「{h.phrase}」 {h.kind} {h.path}:{h.line} · {h.snippet}")
    probs = check_dec_sections(ROOT, rules)
    print(f"DEC 档案(号 ≥ {DEC_SECTION_FROM})「退役说法与推翻的已拍板事项」节 · 问题 {len(probs)}")
    for p in probs:
        print(f"  🔴 {p}")
    strict: set[str] | None = None
    staged_texts: dict[str, str] | None = None
    if a.staged:
        staged_texts = staged_dec_texts(ROOT)
        if staged_texts is None:  # fail-closed:读不到暂存区就全部按严格核
            print("  ⚠️ git 读不到暂存区 ⇒ 号 ≥314 的 DEC 全部按 --staged 严格核")
            ddir = ROOT / "docs" / "decisions"
            strict = {f.name for f in ddir.glob("DEC-*.md")}
        else:
            strict = staged_strict_decs(ROOT, staged_texts)
    d16 = check_dec_rule_points(ROOT, rules, strict=strict, texts=staged_texts)
    d16_red = [m for lv, m in d16 if lv == "red"]
    d16_warn = [m for lv, m in d16 if lv == "warn"]
    print(
        f"DEC 档案(号 ≥ {DEC_RULES_FROM})§1.6「改了哪些规则 · 逐个执行点结论」· 红 {len(d16_red)} · 提示 {len(d16_warn)}"
        + (
            f"(--staged 暂存 DEC {len(staged_texts)} 份 · 严格核 {len(strict)} 份 = 新增 ∪ §1.6 本次有改;"
            "只改横幅 / 别的小节的旧档案 §1.6 照全量只提示)"
            if a.staged and strict is not None and staged_texts is not None
            else (f"(--staged 严格核 {len(strict)} 份)" if a.staged and strict is not None else "")
        )
    )
    for p in d16_red:
        print(f"  🔴 {p}")
    for p in d16_warn:
        print(f"  ⚠️ {p}")
    patches = check_patch_layers(ROOT)
    print(f"补丁层(一行「取代」> {PATCH_LAYER_MAX} 处)· 问题 {len(patches)}")
    for p in patches:
        print(f"  🔴 {p}")
    dup = check_duplicate_keys(REGISTRY.read_text(encoding="utf-8"))
    print(f"登记表同一条目重复键(按文本行 · YAML 会静默吃掉)· 问题 {len(dup)}")
    for p in dup:
        print(f"  🔴 {p}")
    enf = check_enforced_at(ROOT, rules)
    n_pts = sum(len(r.get("enforced_at") or []) for r in rules)
    print(f"执行点登记 {n_pts} 处 · 问题 {len(enf)}")
    for p in enf:
        print(f"  🔴 {p}")
    prim_probs, unreg = check_primitives(ROOT, rules)
    groups = group_unregistered(unreg)
    n_prim = sum(len(_str_list(r, "primitives")) for r in rules)
    print(
        f"原语 {n_prim} 个 · 未登记执行点 {len(groups)} 处 · 原语问题 {len(prim_probs)}(清单:--list-unregistered)"
    )
    for p in prim_probs:
        print(f"  🔴 {p}")
    for key, path, func, lines, _prims, miss in groups:
        print(
            f"  🔴 [{key}] {path}::{func} 行 {','.join(map(str, lines))} · 缺 {'+'.join(sorted(miss))}"
        )
    mechs = load_mechanisms()
    mh = scan_mechanisms(ROOT, mechs)
    succ = {str(m["key"]): str(m.get("successor") or "") for m in mechs}
    print(f"已退役机制族 {len(mechs)} 个 · 挂起的承诺句 {len(mh)}")
    for h in mh:
        print(
            f"  🔴 [{h.rule}] 「{h.phrase}」 {h.kind} {h.path}:{h.line} · {h.snippet} ⇒ 现在由:{succ.get(h.rule, '')}"
        )
    red = hits or probs or d16_red or patches or dup or enf or prim_probs or unreg or mh
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
