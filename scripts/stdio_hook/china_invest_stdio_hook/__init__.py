"""项目 venv 的启动钩子 · 标准输出 / 标准错误一律 UTF-8(早期设计负担审计 A5 · 2026-10-29)

## 病(实测 @2026-10-29)

Windows 上 stdout 被管道接走时(Claude 的工具 · `| cat` · 父进程 `capture_output`),Python 按系统 ANSI 码页编码 = **gbk**;
`.claude/settings.json` 设的 `PYTHONIOENCODING=utf-8` 在 `python -I` 下被忽略(`-I` 含 `-E`)。实测:
`.venv/Scripts/python.exe -I -c "print('中文🔴')" | cat` ⇒ `UnicodeEncodeError: 'gbk' codec can't encode character '\\U0001f534'`。
218 个会话乱码或崩;测试库锁与生产库防呆的提示在 50 多个会话里成了乱码。
`src/__init__.py` 的 `ensure_utf8_stdout()` 只管「import 了 src 的入口」—— `-c` 片段、先 print 后 import、
不 import src 的脚本都不经过它。

## 治(为什么是 .pth 而不是 sitecustomize / 文档规范)

本包是主项目的**非 editable 路径依赖**(`pyproject.toml` `[tool.uv.sources]`):`uv sync` 把 `site/china_invest_stdio_hook.pth`
装进 venv 的 site-packages,Python 启动时 `site` 执行其中的 `import` 行 —— **`-I` 也照做**(`-I` 只关环境变量与用户 site),
管道、`-c` 片段、pythonw(调度器)、MCP 进程同样经过这里。
- 不用 `sitecustomize`:本机基础解释器的 `Lib/sitecustomize.py` 已被 `scripts/install_machine_wmi_guard.py` 占用
  (pending_work #545),它在 stdlib 目录、先于任何 venv 里的同名模块被找到 ⇒ 项目侧的 sitecustomize 永远不会被加载(实测)。
- 不只写「规范用 `-X utf8`」:那是靠每个会话记得(铁律 48 第 4 档),218 个会话已经证明记不住。
- 不在启动时 `import src`:那会把 venv 指向的检出的 `src` 提前钉进 `sys.modules`,别的检出(工作树)的脚本即便
  `sys.path.insert(0, 自己的根)` 也会静默用上这一份 ⇒ 本模块只用标准库、自成一体。

## 边界

- 只动 stdout / stderr,**不动 stdin**(Windows 原生命令经管道喂进来的可能是 gbk);
- 流不存在(pythonw 无控制台)/ 已是 UTF-8(控制台 · `-X utf8`)⇒ 不动;
- 没有 `-I` / `-E` 且显式设了 `PYTHONIOENCODING` ⇒ 尊重它,不覆盖;
- 原 `errors` 处理方式保留(stderr 仍是 backslashreplace);任何异常吞掉 —— 启动钩子绝不能让解释器起不来;
- 只对**本项目 venv**的解释器生效(系统 python 跑 `.claude/hooks/*.py` 不经过这里)。

🔴 它是**非 editable** 安装(venv 里是一份拷贝):`scripts/stdio_hook/pyproject.toml` 的 `cache-keys` 让 `uv sync` /
`uv run` 在本模块或 .pth 改动后自动重装(实测);调度器 / MCP 进程直接用 venv 的 python、不经 uv ⇒ 合入主检出后要跑一次
`uv sync`。`tests/unit/test_stdio_hook.py` 核「装着的 = 入库的」,不一致即红。
"""

from __future__ import annotations

import contextlib
from typing import Any


def utf8_stdio(sys_mod: Any = None, environ: Any = None) -> list[str]:
    """把非 UTF-8 的 stdout / stderr 改成 UTF-8;返回改了哪几条(测试用)."""
    import os
    import sys

    s_mod = sys if sys_mod is None else sys_mod
    env = os.environ if environ is None else environ
    if not getattr(getattr(s_mod, "flags", None), "ignore_environment", 0) and env.get(
        "PYTHONIOENCODING"
    ):
        return []
    changed: list[str] = []
    for name in ("stdout", "stderr"):
        stream = getattr(s_mod, name, None)
        enc = str(getattr(stream, "encoding", "") or "").lower().replace("-", "").replace("_", "")
        if stream is None or enc == "utf8" or not hasattr(stream, "reconfigure"):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors=getattr(stream, "errors", None) or "strict")
            changed.append(name)
        except Exception:  # noqa: BLE001 · 启动钩子绝不许抛
            pass
    return changed


with contextlib.suppress(Exception):  # 同上:启动钩子绝不许抛
    utf8_stdio()
