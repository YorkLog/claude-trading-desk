"""从源码解析全部 `@scheduled_job(...)`(纯 AST · 不 import job 模块 · 不碰进程里的全局注册表)

为什么要它(2026-10-16):全量测试里别的用例会清空 `registry._REGISTRY`,而已缓存的模块不会再注册 ⇒
靠 `collect_registered()` 的守卫在全量跑时读到半张表(休市段停机覆盖守卫当天就踩到)。源码是单一真相,
解析它不依赖进程状态。

参数取值(2026-10-25 改):先 `literal_eval`;不是字面量的(`minute=_EXEC_1MIN_MINUTES` ·
`minute=",".join(str(m) for m in OPEN_EXTRA_MINUTES)`)按**本模块顶层常量**求值(只给 `range` / `str` 这类
无副作用内建 · 顶层赋值逐条按出现顺序求 · 调函数 / 读配置的那种求不出就跳过)。仍求不出的参数名进
`unresolved_kwargs` —— 🔴 不再静默丢掉:10-25 前这里 `except ValueError: continue`,开盘轮
`intraday_readings_open` 的 `minute` 被丢 ⇒ 静态工具全把它当 09:00 整点跑(同分钟审计器按错的时刻配了 8 对),
`trigger_scan_exec_1min` 的 `minute` 从上线起就一直被丢(审计器对它一直是瞎的)。读方(`audit_cron_deps`)
对 cron 作业的时刻类参数未解析 ⇒ 报红。
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
#: 带 `@scheduled_job` 的目录(与 `scripts/gen_system_map.py::_import_job_modules` 同范围)
JOB_DIRS = ("src/fetch", "src/scheduler", "scripts/scheduler", "scripts/fetch")
_META = frozenset({"trigger", "operation", "trading_day_only", "enabled", "disabled_reason"})
#: 求顶层常量 / 装饰器参数时只给这些内建(全是纯函数 · 源码是本仓自己的)
_SAFE_BUILTINS: dict[str, Any] = {
    "range": range,
    "str": str,
    "int": int,
    "len": len,
    "tuple": tuple,
    "list": list,
    "sorted": sorted,
}


class _UnresolvedError(Exception):
    """表达式求不出(调函数 / 读配置 / 引用了求不出的名字)."""


def _eval(node: ast.expr, consts: dict[str, Any]) -> Any:
    try:
        return ast.literal_eval(node)
    except ValueError:
        pass
    try:
        code = compile(ast.Expression(body=node), "<job_source>", "eval")
        return eval(code, {"__builtins__": _SAFE_BUILTINS, **consts})  # noqa: S307 · 只求本仓源码的顶层常量
    except Exception as e:  # noqa: BLE001 · 任何求不出都只记「未解析」
        raise _UnresolvedError(type(e).__name__) from e


def module_consts(tree: ast.Module) -> dict[str, Any]:
    """本模块顶层 `NAME = <表达式>` / `NAME: T = <表达式>` 按出现顺序求值 · 求不出的跳过."""
    consts: dict[str, Any] = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            name, value = node.targets[0].id, node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            name, value = node.target.id, node.value
        else:
            continue
        try:
            consts[name] = _eval(value, consts)
        except _UnresolvedError:
            continue
    return consts


def jobs_from_source(root: Path = ROOT, *, include_disabled: bool = False) -> list[Any]:
    """`[SimpleNamespace(operation, trigger, trading_day_only, trigger_kwargs, unresolved_kwargs, func_name, path)]`."""
    out: list[Any] = []
    for d in JOB_DIRS:
        for f in sorted((root / d).glob("*.py")):
            text = f.read_text(encoding="utf-8")
            if "@scheduled_job" not in text:
                continue
            tree = ast.parse(text)
            consts: dict[str, Any] | None = None
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                for dec in node.decorator_list:
                    if not (
                        isinstance(dec, ast.Call) and getattr(dec.func, "id", "") == "scheduled_job"
                    ):
                        continue
                    kw: dict[str, Any] = {}
                    unresolved: list[str] = []
                    for k in dec.keywords:
                        if k.arg is None:
                            continue
                        try:
                            kw[k.arg] = ast.literal_eval(k.value)
                            continue
                        except ValueError:
                            pass
                        if consts is None:
                            consts = module_consts(tree)
                        try:
                            kw[k.arg] = _eval(k.value, consts)
                        except _UnresolvedError:
                            unresolved.append(k.arg)
                    if kw.get("enabled", True) is False and not include_disabled:
                        continue
                    out.append(
                        SimpleNamespace(
                            operation=kw["operation"],
                            trigger=kw["trigger"],
                            trading_day_only=bool(kw.get("trading_day_only", False)),
                            trigger_kwargs={k: v for k, v in kw.items() if k not in _META},
                            unresolved_kwargs=tuple(unresolved),
                            func_name=node.name,
                            path=f,
                        )
                    )
    return out


__all__ = ["JOB_DIRS", "jobs_from_source", "module_consts"]
