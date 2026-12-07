"""自检「上次真响」(RETRO-2026-10-14 F3 假绿族的机器面 · 18:20 运维日报段 · 0-LLM · 只读)

## 它治什么

F3「假绿」两个月 13 次(`docs/audits/RETRO-2026-10-14-incident-families.md` §1):一个**从没响过**的检查器
和一个**没有**检查器,在任何读数上都长得一模一样(DEC-195 · 铁律 38⑤ · 43.3「恒绿 30 天先当它死了」);
反过来,一个**天天响、文案一字不变**的告警 = 常态红无人处置(DEC-196 第二种死法 · 10-13 日报「需处置」恒红 16/16)。
这两种死法此前只有散文。本模块给每个运维告警族算「上次真响是哪天」,把两种死法逐个列出来:

| 列什么 | 判据(判据五件见下) |
|---|---|
| **疑似死透** | 族在代码里有写方,而 `alert_history` 里 > `SILENT_DAYS` 天没真响(或从没响过),且 `tests/` 里没有任何测试点名它 |
| **写方无人调用**(真死) | 同上「静默」,且扫到的每个发卡点所在函数在活代码的调用图里**不可达**、连停用 job 都不调它(删了调用、留了发卡函数) |
| 静默 · 有测试点名 | 同上「静默」,但 `tests/` 点名过它(键字面量或发卡函数名)—— 罕见事件类(PG 断 / 数据源全挂)静默是好消息,先跑那条测试证明它会响 |
| **恒红无人处置** | 同一键形(数字归一)连续 ≥ `STUCK_RED_DAYS` 天真响、标题(数字归一)一字不变 |

不计入分母、只印一行族名的四类(都是**不变量**,不是豁免名单):已退役(台账有 · 活代码无写方)· 一次性提醒(族名带年份 /
由占位符拼出)· 停用 job 专属(发卡函数只被 `enabled=False` 的 job 调 = 铁律 31「停用可回滚」)· 台账盲(`LEDGER_BLIND`:
告警条件本身让响铃落不进 `alert_history`,如 PG 不可达)。

## 分母(机器可读 · 不手抄 · 铁律 47 D6「分母少一项」)

**分母 = 「代码里能发的运维告警族」∪「台账里出现过、代码里仍有写方的运维告警族」**:
- **代码侧**:AST 扫 `src/` `scripts/`(不含迁移)里每个发卡点(`_safe_send` / `send_card_with_history` /
  `send_card(history_alert_key=…)`)的键表达式 —— 字面量 / f-string 头 / 同函数或模块级赋值 / 三元两支 /
  同模块函数的 return —— 取 `:` 之前为族名。解析不了的发卡点**计数印出**(那些写方的族只能靠台账认 · 不假装扫全了)。
- **台账侧**:`alert_history` **全史**(不是 `docs/generated/ALERTS.md` —— 那张表是本台账 30 天的投影,
  **结构上不可能含有「从没响过」的键**,拿它当分母 = 检查器生下来就对自己要找的东西失明)。
  台账里有、而活代码里已没有任何字符串字面量以该族名开头的 ⇒ **已退役**,不进分母(只印族名)。
- **只要运维族**:`ops_digest_html.classify_alert_key`(日报自身 / 业务卡族白名单 / 运维族 · 单一真相)判 `ops` 的才算;
  业务卡(到价 / 盘中事实 / 终稿 …)的沉默说的是行情,不是检查器死活。
- **一次性提醒不计**(不变量,不是豁免名单):族名带年份(`dec071_midterm_2026_06_30`)或族名本身由占位符拼出
  (`f"dst_cron_adjust_{y}_{m}"`)⇒ 每次是一个新族,「上次真响」对它没有意义。
- `docs/SYSTEM_SELF_CHECKS.md` 用作**登记核对**:列出的族在那份文件里一处反引号都没点名 ⇒ 尾注「SELF_CHECKS 未点名」
  (谁处置写在那份文件里;没点名 = 没人登记过它归谁)。

## 「真响」口径(DEC-287 G-1 三档路由之后)

台账里**任何一行**都算响过 —— `sent` / `digest_only` / `routed_panel` / `routed_file` / `deferred_ai` / `queued_*` / `failed_*`
全算(G-1 起大量卡改文件档 / 面板档,`routed_*` 是「换了载体送到」,不是「没响」;`failed_*` 是推送失败,检查器本身响了)。
**例外 = 例行状态卡**(`ROUTINE_STATUS_FAMILIES`:全绿也每天发一张的卡)—— 它们的「真响」只认 `urgency='urgent'`,
否则一张天天发的「✅ 全部正常」卡会让它永远显得活着,正是 F3 要抓的形状。

## 判据五件(铁律 50 · `scripts/seed_constant_registry.py` 已登记)

- `SILENT_DAYS` = 30:① 定义 = 运维告警族距上次真响的自然日数 > 此值 ⇒ 静默;② 口径 = 北京日 · 全史最后一行(例行状态卡只认 urgent);
  ③ 初值来源 = RETRO-2026-10-14 F3 机器面原文「>30 天从没响过 ⇒ 疑似死透」(用户 10-14 00:5x(略));
  ④ 修正触发 = 「疑似死透」连续两周 > 10 族 ⇒ 先查分母口径(一次性 / 退役 / 业务卡是否混进来),口径对了再议线;
  ⑤ 变更日志 `register_constant_change.py`。
- `STUCK_RED_DAYS` = 14:① 定义 = 同键形同文案(数字归一)连续真响的天数 ≥ 此值 ⇒ 恒红无人处置;
  ② 口径 = 北京日 · **非交易日没响不算断、响了照算一天**(交易日型告警周末不发,按自然日数永远凑不满 14 ⇒ 结构上失明);
  当天(18:20 时晚间那班可能还没跑)没响不算断;③ 初值来源 = 同上 RETRO F3 原文「连续 ≥14 天同 key 同文案」;
  ④ 修正触发 = 列出的恒红键有人处置后仍反复上榜 ⇒ 看是不是标题归一过粗(把不同问题并成一个);⑤ 同上。

## 不核什么(仍靠人)

响了对不对、该不该响(那是各检查器自己的判据);二级以上调用链(发卡函数的调用方本身是死代码 / 所在 job 已停用 ⇒ 本模块仍判「有调用方」);
测试「点名」≠ 测试真造出了该响的形状(只证明有人写过它的用例);不走 `alert_history` 的检查器(只在日报里印一段的那类)不在分母里。

⚠️ 0-LLM · 只读(SELECT + 读源码文本)· 不推卡、不改任何东西 · 读失败由日报段印「不等于全都活着」。
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
_CN = timezone(timedelta(hours=8))

#: 🔴 判据五件见模块头 · RETRO-2026-10-14 F3 原文「>30 天从没响过」· 改参走 register_constant_change.py
SILENT_DAYS = 30
#: 🔴 判据五件见模块头 · RETRO-2026-10-14 F3 原文「连续 ≥14 天同 key 同文案」· 改参走 register_constant_change.py
STUCK_RED_DAYS = 14

#: 例行状态卡:全绿也每天发一张 ⇒「真响」只认 urgent(理由写全 · 守卫钉「每条都还在代码里有写方」)
ROUTINE_STATUS_FAMILIES: dict[str, str] = {
    "daily_fetch_health": "18:30 每晚一张(全绿也发)· urgent = 恒态名单外 fail / 表断供 / 列塌陷",
    "night_chain_status": "08:50 每天一张(收工也发)· urgent = 有断点 / 读数有红",
}

#: 台账盲:告警条件本身让它的响铃**结构上落不进** `alert_history` ⇒ 不进分母(否则天天报「从没响过」= 假红)
#: 守卫钉「每条都还在代码里有写方」(过期条目 = 守卫变弱)
LEDGER_BLIND: dict[str, str] = {
    "pg_unreachable": "条件 = PG 不可达 ⇒ 落台账必失败(走 OS 文件兜底 `.state/alert_delivery_failures.json`)",
}

#: 代码侧扫描根(发卡点 + 字面量)· 引用扫描另加沙箱脚本与 hook(它们会调 src 的发卡函数)
CODE_ROOTS: tuple[str, ...] = ("src", "scripts")
REF_ROOTS: tuple[str, ...] = ("src", "scripts", "cowork-projects-source", ".claude/hooks")
TEST_ROOT = "tests"
SELF_CHECKS_DOC = "docs/SYSTEM_SELF_CHECKS.md"
#: 本模块自己是观察者:它的字面量 / 发卡点不算任何族的写方
_SELF_REL = "src/fetch/selfcheck_liveness.py"
#: 归档目录(`scripts/archive/` · `tests/archive/`)= 只存档不运行 ⇒ 既不算写方也不算调用方 / 测试点名
_SKIP_DIRS = frozenset({"migrations", "__pycache__", "tests", ".venv", "node_modules", "archive"})
#: 发卡函数宿主(它们自己不是检查器)· 认「SELF_CHECKS 登记」时看的是**调用方**模块
_HOST_MODULES = frozenset({"src/feishu/alerts.py", "src/feishu/dispatch.py"})
_SEND_FUNCS = frozenset({"_safe_send", "send_card_with_history"})
_SEND_CARD = "send_card"
_KEY_KWARGS = frozenset({"alert_key", "history_alert_key"})
#: 发卡函数名太泛 ⇒ 不拿它去 tests/ 里认「有测试点名」(会被同名的别的函数撞上)
_GENERIC_FUNCS = frozenset({"<module>", "main", "run", "_push", "push", "_send", "send", "wrapped"})
_FAMILY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_YEAR_RE = re.compile(r"20\d\d")
_DIGITS_RE = re.compile(r"\d+(?:[.,:/-]\d+)*")
_TEST_KEY_RE = re.compile(r"""["']([a-z][a-z0-9_]*)(?=[:"'{])""")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


# ════════════════════════════════════════════════════════════════
# 1 · 代码侧:发卡点 → 族(AST · 纯读文本)
# ════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class EmitSite:
    """一个发卡点:族名 · 位置 · 外层函数名 · 族名是否由占位符拼出."""

    family: str
    sample_key: str
    path: str
    line: int
    func: str
    dynamic: bool


@dataclass
class CodeScan:
    """代码侧扫描结果(纯数据 · 测试可直接构造)."""

    sites: list[EmitSite] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    #: 直调 `send_card` 不传语义键的发卡点(落 `card:` 键 ⇒ 归业务卡 ⇒ 本段看不见)
    unkeyed: list[str] = field(default_factory=list)
    literals: frozenset[str] = frozenset()
    #: 可达的函数名(按名字的调用图闭包 · 根 = 模块级语句引用的名字 + 带装饰器的函数〔停用的 scheduled_job 除外〕)
    reachable: frozenset[str] = frozenset()
    #: 把停用 job(`enabled=False` · 铁律 31「停用可回滚」)也当根时的可达集 —— 只在这里可达 = 停用 job 专属
    reachable_with_disabled: frozenset[str] = frozenset()
    #: 名字 → 引用它的模块(认「SELF_CHECKS 登记」时找发卡函数的调用方)
    ref_modules: dict[str, frozenset[str]] = field(default_factory=dict)

    def families(self) -> dict[str, list[EmitSite]]:
        out: dict[str, list[EmitSite]] = {}
        for s in self.sites:
            out.setdefault(s.family, []).append(s)
        return out

    def has_literal(self, family: str) -> bool:
        """活代码里有没有以该族名开头的字符串字面量(登记表元组 / 字典键里的不算 —— 那是名单不是写方)."""
        p1, p2 = family + ":", family + "{"
        return any(s == family or s.startswith((p1, p2)) for s in self.literals)

    def site_reachable(self, s: EmitSite) -> bool:
        return s.func == "<module>" or s.func in self.reachable

    def site_parked(self, s: EmitSite) -> bool:
        """不可达,但停用 job 一 enable 就可达 = 停用可回滚(铁律 31 v4),不是死代码."""
        return not self.site_reachable(s) and s.func in self.reachable_with_disabled

    def checker_modules(self, sites: Iterable[EmitSite]) -> set[str]:
        """发卡点所在模块(宿主模块除外)∪ 发卡函数被引用的模块 —— 即「这条告警是哪个检查器发的」."""
        out: set[str] = set()
        for s in sites:
            if s.path not in _HOST_MODULES:
                out.add(s.path)
            out.update(
                m for m in self.ref_modules.get(s.func, frozenset()) if m not in _HOST_MODULES
            )
        return out


def _iter_py(root: Path, rels: Iterable[str]) -> Iterable[tuple[str, Path]]:
    for rel in rels:
        base = root / rel
        if not base.exists():
            continue
        for p in sorted(base.rglob("*.py")):
            if _SKIP_DIRS.intersection(p.relative_to(root).parts):
                continue
            yield p.relative_to(root).as_posix(), p


def _parse(p: Path) -> ast.Module | None:
    try:
        return ast.parse(p.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return None


def _head(node: ast.AST) -> str | None:
    """键表达式的字面量头:字面量原样 · f-string 截到第一个占位符(补 `{` 作记号)· `"a:" + x` 同理."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        acc = ""
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                acc += v.value
            else:
                return acc + "{"
        return acc
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _head(node.left)
        if left is None:
            return None
        if "{" not in left and isinstance(node.right, ast.Constant):
            return left + str(node.right.value)
        return left if left.endswith("{") else left + "{"
    return None


def _assign_map(scope: ast.AST, *, top_only: bool) -> dict[str, list[ast.expr]]:
    """名字 → 赋给它的表达式(函数内全量 · 模块只取顶层)."""
    out: dict[str, list[ast.expr]] = {}
    nodes = scope.body if top_only and hasattr(scope, "body") else list(ast.walk(scope))
    for n in nodes:  # type: ignore[union-attr]
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out.setdefault(t.id, []).append(n.value)
        elif (
            isinstance(n, ast.AnnAssign) and n.value is not None and isinstance(n.target, ast.Name)
        ):
            out.setdefault(n.target.id, []).append(n.value)
    return out


class _ModuleCtx:
    """一个模块里解析键表达式要用的上下文:顶层赋值 · 函数表 · 函数内赋值(惰性)."""

    def __init__(
        self,
        mod_assigns: dict[str, list[ast.expr]],
        fns: dict[str, ast.FunctionDef | ast.AsyncFunctionDef],
    ) -> None:
        self.mod_assigns = mod_assigns
        self.fns = fns
        self._fn_assigns: dict[int, dict[str, list[ast.expr]]] = {}

    def fn_assigns(self, fn: ast.AST | None) -> dict[str, list[ast.expr]]:
        if fn is None:
            return {}
        k = id(fn)
        if k not in self._fn_assigns:
            self._fn_assigns[k] = _assign_map(fn, top_only=False)
        return self._fn_assigns[k]

    def _name_leads(self, name: str, fn: ast.AST | None, depth: int) -> list[str]:
        vals = self.fn_assigns(fn).get(name) or self.mod_assigns.get(name) or []
        out: list[str] = []
        for v in vals:
            out += self.leads(v, fn, depth + 1)
        return out

    def leads(self, node: ast.AST, fn: ast.AST | None, depth: int = 0) -> list[str]:
        """键表达式能取到的全部字面量头(解析不了 ⇒ [])."""
        if depth >= 4:
            return []
        if (
            isinstance(node, ast.JoinedStr)
            and node.values
            and isinstance(node.values[0], ast.FormattedValue)
            and isinstance(node.values[0].value, ast.Name)
        ):
            # f"{PREFIX}{d}:pm" ⇒ 先解析 PREFIX 再接上后面的字面量头
            rest = _head(ast.JoinedStr(values=node.values[1:])) or ""
            return [h + rest for h in self._name_leads(node.values[0].value.id, fn, depth)]
        h = _head(node)
        if h is not None:
            return [h]
        if isinstance(node, ast.IfExp):
            return self.leads(node.body, fn, depth + 1) + self.leads(node.orelse, fn, depth + 1)
        if isinstance(node, ast.Name):
            return self._name_leads(node.id, fn, depth)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in self.fns
        ):
            target = self.fns[node.func.id]
            out: list[str] = []
            for r in ast.walk(target):
                if isinstance(r, ast.Return) and r.value is not None:
                    out += self.leads(r.value, target, depth + 1)
            return out
        return []


def _family_of_lead(lead: str) -> tuple[str, bool] | None:
    """字面量头 → (族名, 族名是否由占位符拼出)· 头为空 / 不像族名 ⇒ None."""
    fam = lead.split(":", 1)[0].strip()
    dynamic = "{" in fam
    if dynamic:
        fam = fam.split("{", 1)[0]
    if not fam or not _FAMILY_RE.match(fam):
        return None
    return fam, dynamic


def _key_node(call: ast.Call) -> ast.AST | None:
    f = call.func
    name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
    if name in _SEND_FUNCS:
        for kw in call.keywords:
            if kw.arg in _KEY_KWARGS:
                return kw.value
        return call.args[1] if len(call.args) >= 2 else None
    if name == _SEND_CARD:
        for kw in call.keywords:
            if kw.arg == "history_alert_key":
                return kw.value
    return None


def _is_unkeyed_send_card(call: ast.Call) -> bool:
    """直调 `send_card(payload)` 不传 `history_alert_key` ⇒ 台账键 = `card:<样式>:<标题骨架>`(`dispatch._auto_alert_key`)
    ⇒ 被 `classify_alert_key` 归业务卡族 ⇒ **本段的分母看不见它**(哪怕它是个自检告警)—— 如实计数,不假装扫全了."""
    f = call.func
    name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
    return name == _SEND_CARD and not any(kw.arg == "history_alert_key" for kw in call.keywords)


def _is_disabled_job(dec: ast.expr) -> bool:
    """`@scheduled_job(..., enabled=False)` = 在册但不注入调度器 ⇒ 不是调用图的根."""
    if not isinstance(dec, ast.Call):
        return False
    f = dec.func
    name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
    if name != "scheduled_job":
        return False
    return any(
        kw.arg == "enabled" and isinstance(kw.value, ast.Constant) and kw.value.value is False
        for kw in dec.keywords
    )


@dataclass
class _Acc:
    """跨模块累加器(一次遍历收齐:引用图 · 根 · 引用方模块 · 字面量)."""

    refs: dict[str, set[str]] = field(default_factory=dict)
    roots: set[str] = field(default_factory=set)
    disabled_roots: set[str] = field(default_factory=set)
    ref_mods: dict[str, set[str]] = field(default_factory=dict)
    literals: set[str] = field(default_factory=set)


_FN_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef)


def _scan_module(tree: ast.Module, rel: str, in_code: bool, acc: _Acc, scan: CodeScan) -> None:
    """单遍遍历一个模块(性能:分五遍 walk 时全仓约 36 秒〔cProfile〕· 单遍后见回执)."""
    fns: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    reg: set[int] = set()
    calls: list[tuple[ast.Call, ast.FunctionDef | ast.AsyncFunctionDef | None]] = []
    # (节点, 当前函数名〔引用归属 · None = 模块级 = 根〕, 当前函数节点〔键解析用〕)
    stack: list[tuple[ast.AST, str | None, Any]] = [(tree, None, None)]
    while stack:
        node, fname, fnode = stack.pop()
        if isinstance(node, _FN_TYPES):
            fns[node.name] = node
            if node.decorator_list:
                if any(_is_disabled_job(d) for d in node.decorator_list):
                    acc.disabled_roots.add(node.name)
                else:
                    acc.roots.add(node.name)
            # 装饰器 / 默认值在外层作用域求值 ⇒ 归外层
            for x in [*node.decorator_list, *node.args.defaults, *node.args.kw_defaults]:
                if x is not None:
                    stack.append((x, fname, fnode))
            for st in node.body:
                stack.append((st, node.name, node))
            continue
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                (acc.refs.setdefault(fname, set()) if fname else acc.roots).add(node.id)
                acc.ref_mods.setdefault(node.id, set()).add(rel)
            continue
        if isinstance(node, ast.Attribute):
            (acc.refs.setdefault(fname, set()) if fname else acc.roots).add(node.attr)
            acc.ref_mods.setdefault(node.attr, set()).add(rel)
        elif in_code:
            if isinstance(node, ast.Constant):
                if isinstance(node.value, str) and id(node) not in reg:
                    acc.literals.add(node.value)
                continue
            if isinstance(node, ast.JoinedStr):
                h = _head(node)
                if h:
                    acc.literals.add(h)
                stack.extend(
                    (v, fname, fnode) for v in node.values if isinstance(v, ast.FormattedValue)
                )
                continue
            if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
                reg.update(id(e) for e in node.elts if isinstance(e, ast.Constant))
            elif isinstance(node, ast.Dict):
                reg.update(id(k) for k in node.keys if isinstance(k, ast.Constant))
            elif isinstance(node, ast.Call):
                calls.append((node, fnode))
        stack.extend((c, fname, fnode) for c in ast.iter_child_nodes(node))
    if not in_code or not calls:
        return
    ctx: _ModuleCtx | None = None
    for call, fn in calls:
        kn = _key_node(call)
        if kn is None:
            if _is_unkeyed_send_card(call):
                scan.unkeyed.append(f"{rel}:{call.lineno}")
            continue
        if ctx is None:
            ctx = _ModuleCtx(_assign_map(tree, top_only=True), fns)
        got = False
        for lead in ctx.leads(kn, fn):
            fd = _family_of_lead(lead)
            if fd is None:
                continue
            got = True
            scan.sites.append(
                EmitSite(
                    family=fd[0],
                    sample_key=lead,
                    path=rel,
                    line=call.lineno,
                    func=fn.name if fn is not None else "<module>",
                    dynamic=fd[1],
                )
            )
        if not got and not (isinstance(kn, ast.Name) and kn.id == "CALLER_WRITES_HISTORY"):
            scan.unresolved.append(f"{rel}:{call.lineno}")


def _closure(roots: set[str], refs: dict[str, set[str]]) -> frozenset[str]:
    seen = set(roots)
    todo = list(roots)
    while todo:
        for nxt in refs.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return frozenset(seen)


def scan_code(root: Path = ROOT) -> CodeScan:
    """扫活代码:发卡点 · 字面量 · 按名字的调用图可达集(纯读文本 · 不 import).

    🔴 可达 ≠ 被调用:按**名字**闭包(同名函数合并 ⇒ 只会多算可达、不会冤枉);根 = 模块级语句引用的名字
    (含 `if __name__ == "__main__": main()`)+ 带装饰器的函数(调度器 / MCP 注册)—— `enabled=False` 的
    `scheduled_job` 不算根 ⇒ 「只被停用 job 调用」的发卡函数判不可达(载体退役一半的形状 · F11)。
    字面量只收**活代码**(`src/` `scripts/`)里的,登记表元组 / 列表 / 集合元素与字典键不算(那是名单不是写方)。
    """
    scan = CodeScan()
    acc = _Acc()
    code_set = set(CODE_ROOTS)
    for rel, p in _iter_py(root, REF_ROOTS):
        tree = _parse(p)
        if tree is None:
            continue
        in_code = rel.split("/", 1)[0] in code_set and rel != _SELF_REL
        _scan_module(tree, rel, in_code, acc, scan)
    scan.literals = frozenset(acc.literals)
    scan.reachable = _closure(acc.roots, acc.refs)
    scan.reachable_with_disabled = _closure(acc.roots | acc.disabled_roots, acc.refs)
    scan.ref_modules = {k: frozenset(v) for k, v in acc.ref_mods.items()}
    return scan


@dataclass(frozen=True)
class TestIndex:
    """tests/ 里点名过的键族(字符串字面量开头)与标识符(发卡函数名)."""

    key_families: frozenset[str] = frozenset()
    idents: frozenset[str] = frozenset()

    def names(self, family: str, funcs: Iterable[str]) -> bool:
        if family in self.key_families:
            return True
        return any(f not in _GENERIC_FUNCS and f in self.idents for f in funcs)


def scan_tests(root: Path = ROOT) -> TestIndex:
    keys: set[str] = set()
    idents: set[str] = set()
    for _rel, p in _iter_py_tests(root):
        try:
            txt = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        keys.update(_TEST_KEY_RE.findall(txt))
        idents.update(_IDENT_RE.findall(txt))
    return TestIndex(frozenset(keys), frozenset(idents))


def _iter_py_tests(root: Path) -> Iterable[tuple[str, Path]]:
    base = root / TEST_ROOT
    if not base.exists():
        return
    for p in sorted(base.rglob("*.py")):
        if {"__pycache__", "archive"}.intersection(p.relative_to(root).parts):
            continue
        yield p.relative_to(root).as_posix(), p


@dataclass(frozen=True)
class SelfChecksIndex:
    """`SYSTEM_SELF_CHECKS.md` 的登记核对:族名被反引号点过,或发它的检查器模块被登记过(路径 / 点号模块 / `x.py`)."""

    text: str | None = None
    names: frozenset[str] = frozenset()

    def named(self, family: str, modules: Iterable[str] = ()) -> bool:
        if self.text is None or family in self.names:
            return True  # 读不到 ⇒ 不加尾注(不冤枉)
        for m in modules:
            stem = m.rsplit("/", 1)[-1].removesuffix(".py")
            dotted = m.removesuffix(".py").replace("/", ".").removeprefix("src.")
            if m in self.text or f"{stem}.py" in self.text or dotted in self.text:
                return True
        return False


def self_checks_index(root: Path = ROOT) -> SelfChecksIndex:
    try:
        txt = (root / SELF_CHECKS_DOC).read_text(encoding="utf-8")
    except OSError:
        return SelfChecksIndex()
    return SelfChecksIndex(txt, frozenset(re.findall(r"`([a-z][a-z0-9_]*)[`:<*]", txt)))


# ════════════════════════════════════════════════════════════════
# 2 · 台账侧:alert_history 全史(只读)
# ════════════════════════════════════════════════════════════════

_SQL_LAST_BY_KEY = """
SELECT alert_key,
       max(created_at) AS last_at,
       max(created_at) FILTER (WHERE urgency = 'urgent') AS last_urgent_at
FROM alert_history
GROUP BY alert_key
"""

_SQL_DAYS_BY_KEY = """
SELECT alert_key,
       (created_at AT TIME ZONE 'Asia/Shanghai')::date AS d,
       bool_or(urgency = 'urgent') AS any_urgent,
       (array_agg(title ORDER BY created_at DESC))[1] AS title,
       (array_agg(title ORDER BY created_at DESC) FILTER (WHERE urgency = 'urgent'))[1] AS urgent_title
FROM alert_history
WHERE created_at >= %(since)s
GROUP BY 1, 2
"""


def read_history(conn: Any, today: date) -> dict[str, Any]:
    """两条只读 SELECT:每键全史最后一行(含最后一次 urgent)+ 近 `STUCK_RED_DAYS×4` 天每键每日一行."""
    since = datetime.combine(today - timedelta(days=STUCK_RED_DAYS * 4), datetime.min.time(), _CN)
    last = [dict(r) for r in conn.execute(_SQL_LAST_BY_KEY).fetchall()]
    days = [dict(r) for r in conn.execute(_SQL_DAYS_BY_KEY, {"since": since}).fetchall()]
    return {"last": last, "days": days}


# ════════════════════════════════════════════════════════════════
# 3 · 判定(纯函数 · 反向自测在 tests/unit/fetch/test_selfcheck_liveness.py)
# ════════════════════════════════════════════════════════════════


def _family_of_key(key: str) -> str:
    from src.fetch.ops_digest_html import family_of

    return family_of(key)


def _classify(key: str) -> str:
    from src.fetch.ops_digest_html import classify_alert_key

    return classify_alert_key(key)


def is_one_shot(family: str, *, dynamic: bool = False) -> bool:
    """一次性提醒(不变量):族名带年份,或族名本身由占位符拼出 ⇒ 每次是一个新族."""
    return dynamic or bool(_YEAR_RE.search(family))


def key_shape(key: str) -> str:
    """键形:数字串归一成 `#`(`daily_fetch_health:2026-10-13` → `daily_fetch_health:#`)."""
    return _DIGITS_RE.sub("#", str(key or ""))


def norm_title(title: str | None) -> str:
    """文案归一:数字串 → `#` · 空白收一(「ok 7 / fail 0」与「ok 6 / fail 1」算同一文案 —— 同一张卡在报同一件事)."""
    return re.sub(r"\s+", " ", _DIGITS_RE.sub("#", str(title or ""))).strip()


def _cn_date(v: Any) -> date | None:
    if isinstance(v, datetime):
        return (v.astimezone(_CN) if v.tzinfo else v).date()
    if isinstance(v, date):
        return v
    return None


def stuck_streak(
    days: dict[date, str], today: date, is_trading: Callable[[date], bool], *, floor: date
) -> tuple[int, str | None, date | None]:
    """从今天往回数「同文案连续真响」的天数 · 返 (天数, 文案, 起始日).

    `days` = 北京日 → 当日最后一次真响的归一文案。今天没响不算断(晚间那班可能还没跑);
    非交易日没响不算断(交易日型告警周末本就不发)、响了照算一天;交易日没响 / 文案变了 ⇒ 断。
    """
    anchor: str | None = None
    n = 0
    start: date | None = None
    d = today
    while d >= floor:
        t = days.get(d)
        if t is not None:
            if anchor is None:
                anchor = t
            if t != anchor:
                break
            n += 1
            start = d
        elif d != today and is_trading(d):
            break
        d -= timedelta(days=1)
    return n, anchor, start


def assess(
    code: CodeScan,
    history: dict[str, Any],
    tests: TestIndex,
    today: date,
    *,
    is_trading: Callable[[date], bool],
    self_checks: SelfChecksIndex | None = None,
    p0_cleared: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """代码 × 台账 × 测试 → 分母 · 静默三类 · 恒红 · 已退役 · 台账盲(纯函数).

    `p0_cleared`(`p0_now.read_cleared` · `{北京日: [类]}`):P0 当天响过、当天又自己消了(处置过)⇒ 那一天不算恒红
    (2026-11-02:`p0_now:drift` 连 19 天上榜,而每天都是合入 → 报旧代码 → 重启 → 消)。
    """
    sc = self_checks or SelfChecksIndex()
    handled = {(d, c) for d, cs in (p0_cleared or {}).items() for c in cs}
    fams_code = code.families()
    sample: dict[str, str] = {}
    dyn: dict[str, bool] = {}
    for f, sites in fams_code.items():
        sample.setdefault(f, sites[0].sample_key)
        dyn[f] = all(s.dynamic for s in sites)

    last_true: dict[str, date] = {}
    hist_fams: set[str] = set()
    for r in history.get("last") or []:
        k = str(r.get("alert_key") or "")
        fam = _family_of_key(k)
        hist_fams.add(fam)
        sample.setdefault(fam, k)
        when = r.get("last_urgent_at") if fam in ROUTINE_STATUS_FAMILIES else r.get("last_at")
        dd = _cn_date(when)
        if dd is not None and (fam not in last_true or dd > last_true[fam]):
            last_true[fam] = dd

    def _ops(f: str) -> bool:
        return _classify(sample.get(f, f + ":")) == "ops"

    denominator: list[str] = []
    retired: list[str] = []
    one_shot: list[str] = []
    blind: list[str] = []
    parked: list[str] = []
    for f in sorted(set(fams_code) | hist_fams):
        if not _ops(f):
            continue
        if is_one_shot(f, dynamic=dyn.get(f, False)):
            one_shot.append(f)
            continue
        sites = fams_code.get(f, [])
        if not (sites or code.has_literal(f)):
            retired.append(f)
        elif f in LEDGER_BLIND:
            blind.append(f)
        elif (
            sites
            and not any(code.site_reachable(s) for s in sites)
            and any(code.site_parked(s) for s in sites)
        ):
            parked.append(f)  # 只被停用 job 调 = 停用可回滚(铁律 31 v4)· 不是死代码也不该天天报静默
        else:
            denominator.append(f)

    dead_code: list[dict[str, Any]] = []
    untested: list[dict[str, Any]] = []
    tested: list[dict[str, Any]] = []
    for f in denominator:
        last = last_true.get(f)
        silent_days = (today - last).days if last is not None else None
        if silent_days is not None and silent_days <= SILENT_DAYS:
            continue
        sites = fams_code.get(f, [])
        funcs = sorted({s.func for s in sites})
        row = {
            "family": f,
            "last": last,
            "days": silent_days,
            "funcs": funcs,
            "sites": [f"{s.path}:{s.line}" for s in sites[:3]],
            "named": sc.named(f, code.checker_modules(sites)),
            "routine": f in ROUTINE_STATUS_FAMILIES,
        }
        if sites and not any(code.site_reachable(s) for s in sites):
            dead_code.append(row)
        elif tests.names(f, funcs):
            tested.append(row)
        else:
            untested.append(row)

    by_shape: dict[str, dict[date, str]] = {}
    shape_fam: dict[str, str] = {}
    denom_set = set(denominator)
    for r in history.get("days") or []:
        k = str(r.get("alert_key") or "")
        fam = _family_of_key(k)
        if fam not in denom_set:
            continue
        d = _cn_date(r.get("d"))
        if d is None:
            continue
        if (
            handled
            and fam == "p0_now"
            and (d.isoformat(), k.split(":")[1:2][0] if ":" in k else "") in handled
        ):
            continue
        if fam in ROUTINE_STATUS_FAMILIES:
            if not r.get("any_urgent"):
                continue
            t = r.get("urgent_title") or r.get("title")
        else:
            t = r.get("title")
        shp = key_shape(k)
        shape_fam[shp] = fam
        by_shape.setdefault(shp, {})[d] = norm_title(t)
    floor = today - timedelta(days=STUCK_RED_DAYS * 4)
    stuck: list[dict[str, Any]] = []
    for shp, days in sorted(by_shape.items()):
        n, title, start = stuck_streak(days, today, is_trading, floor=floor)
        if n >= STUCK_RED_DAYS:
            stuck.append(
                {
                    "shape": shp,
                    "family": shape_fam[shp],
                    "n": n,
                    "since": start,
                    "title": title,
                    "at_floor": start is not None and start - timedelta(days=1) < floor,
                }
            )

    def _order(x: dict[str, Any]) -> tuple[int, str]:
        return (-(x["days"] if x["days"] is not None else 10**6), x["family"])

    return {
        "as_of": today,
        "denominator": len(denominator),
        "from_code": sum(1 for f in denominator if f in fams_code),
        "dead_code": sorted(dead_code, key=_order),
        "untested": sorted(untested, key=_order),
        "tested": sorted(tested, key=_order),
        "stuck": sorted(stuck, key=lambda x: (-x["n"], x["shape"])),
        "retired": retired,
        "one_shot": one_shot,
        "blind": blind,
        "parked": parked,
        "unresolved_sites": len(code.unresolved),
        "unkeyed_sites": list(code.unkeyed),
    }


# ════════════════════════════════════════════════════════════════
# 4 · 日报读口 + 印面
# ════════════════════════════════════════════════════════════════


def _trading_predicate() -> Callable[[date], bool]:
    """交易日判定 · 日历读不到 ⇒ 按周一~周五(长假会让恒红少报,不会多报)· 留痕."""
    warned: list[bool] = []

    def f(d: date) -> bool:
        try:
            from src.calendar import is_trading_day, load_calendar_into_memory

            try:
                return bool(is_trading_day(d))
            except Exception:  # noqa: BLE001 · 年份没载入 ⇒ 载一次再判
                load_calendar_into_memory([d.year])
                return bool(is_trading_day(d))
        except Exception as e:  # noqa: BLE001
            if not warned:
                warned.append(True)
                logger.warning(
                    f"selfcheck_liveness · 交易日历读不到 ⇒ 按周一~周五 · {type(e).__name__}: {e}"
                )
            return d.weekday() < 5

    return f


def read_selfcheck_liveness(today: date | None = None, *, root: Path = ROOT) -> dict[str, Any]:
    """18:20 日报读口:扫代码 + 扫测试 + 读台账(只读)→ `assess`."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    d = today or today_cn()
    code = scan_code(root)
    tests = scan_tests(root)
    with db_session() as conn:
        hist = read_history(conn, d)
    return assess(
        code,
        hist,
        tests,
        d,
        is_trading=_trading_predicate(),
        self_checks=self_checks_index(root),
        p0_cleared=_p0_cleared(),
    )


def _p0_cleared() -> dict[str, list[str]]:
    try:
        from src.fetch.p0_now import read_cleared

        return read_cleared()
    except Exception:  # noqa: BLE001 · 读不到 = 照旧判
        return {}


def _fmt_silent(x: dict[str, Any]) -> str:
    last = x.get("last")
    when = f"上次 {last:%m-%d}({x['days']} 天)" if last is not None else "从没响过"
    tail = "" if x.get("named", True) else " · SELF_CHECKS 未点名"
    if x.get("routine"):
        tail += " · 例行卡只认 urgent"
    return f"{x['family']}({when}{tail})"


def liveness_lines(x: dict[str, Any] | None) -> list[str]:
    """【自检上次真响】段 · None = 读失败(如实说)· 分母行永远印(证明这段自己跑了)."""
    head = "──────────\n【自检上次真响】"
    if x is None:
        return [head + "⚠️ 读取失败 —— 不等于「全都活着」(查 ops_digest 日志 selfcheck_liveness)"]
    nl = "\n  "
    out = [
        head + f"运维告警族 {x['denominator']}(代码写方 {x['from_code']} · 其余靠台账认)· "
        f"静默线 {SILENT_DAYS} 天 · 恒红线 {STUCK_RED_DAYS} 天"
        + (
            f" · 代码里 {x['unresolved_sites']} 个发卡点的键解析不了(那几族只靠台账认)"
            if x.get("unresolved_sites")
            else ""
        )
    ]
    body: list[str] = []
    if x.get("stuck"):
        body.append(
            f"🔴 恒红无人处置 {len(x['stuck'])} 个(同键同文案连续 ≥{STUCK_RED_DAYS} 天 · 一个天天红的告警 = 没有告警):"
            + "　".join(
                f"{s['shape']} 连续 {'≥' if s.get('at_floor') else ''}{s['n']} 天「{str(s['title'])[:40]}」"
                for s in x["stuck"]
            )
        )
    if x.get("dead_code"):
        body.append(
            f"⚠️ 写方无人调用 {len(x['dead_code'])} 族(真死:发卡函数还在、没有调用方 ⇒ 结构上永远不会响 · 接回或删):"
            + "　".join(f"{_fmt_silent(r)} ← {'/'.join(r['funcs'])}" for r in x["dead_code"])
        )
    if x.get("untested"):
        body.append(
            f"⚠️ 疑似死透 {len(x['untested'])} 族(>{SILENT_DAYS} 天没真响 · tests/ 没人点名 ⇒ 先当它死了:造一次它该响的形状,证不了就修):"
            + "　".join(_fmt_silent(r) for r in x["untested"])
        )
    if x.get("tested"):
        body.append(
            f"静默 · 有测试点名 {len(x['tested'])} 族(罕见事件类静默是好消息 · 怀疑时先跑那条测试):"
            + "　".join(_fmt_silent(r) for r in x["tested"])
        )
    if x.get("retired"):
        body.append(
            f"已退役 {len(x['retired'])} 族(台账里有 · 活代码已无写方 · 不计入分母):"
            + " · ".join(x["retired"])
        )
    if x.get("parked"):
        body.append(
            f"停用 job 专属 {len(x['parked'])} 族(发卡函数只被 enabled=False 的 job 调 · 停用可回滚 · 不计入分母):"
            + " · ".join(x["parked"])
        )
    if x.get("blind"):
        body.append(
            f"台账盲 {len(x['blind'])} 族(响铃结构上落不进 alert_history · 不计入分母 · 活性另看兜底文件):"
            + " · ".join(f"{b}({LEDGER_BLIND.get(b, '')})" for b in x["blind"])
        )
    if x.get("unkeyed_sites"):
        mods: dict[str, int] = {}
        for site in x["unkeyed_sites"]:
            stem = str(site).rsplit(":", 1)[0].rsplit("/", 1)[-1].removesuffix(".py")
            mods[stem] = mods.get(stem, 0) + 1
        body.append(
            f"看不见的 {len(x['unkeyed_sites'])} 个发卡点(直调 send_card 没传语义键 ⇒ 台账键 `card:<样式>:<标题骨架>` 被归业务卡 ⇒ 不在分母里 · "
            "是自检的话给它传 history_alert_key):"
            + " · ".join(f"{m}×{c}" if c > 1 else m for m, c in sorted(mods.items()))
        )
    if not (x.get("stuck") or x.get("dead_code") or x.get("untested") or x.get("tested")):
        body.append(f"✅ 分母内每一族 {SILENT_DAYS} 天内都真响过 · 无恒红")
    out[0] += nl + nl.join(body)
    return out


__all__ = [
    "CODE_ROOTS",
    "CodeScan",
    "EmitSite",
    "LEDGER_BLIND",
    "REF_ROOTS",
    "ROUTINE_STATUS_FAMILIES",
    "SILENT_DAYS",
    "STUCK_RED_DAYS",
    "SelfChecksIndex",
    "TestIndex",
    "assess",
    "is_one_shot",
    "key_shape",
    "liveness_lines",
    "norm_title",
    "read_history",
    "read_selfcheck_liveness",
    "scan_code",
    "scan_tests",
    "self_checks_index",
    "stuck_streak",
]


if __name__ == "__main__":  # pragma: no cover · 手跑:只读,印日报段原文
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    for ln in liveness_lines(read_selfcheck_liveness()):
        print(ln)
