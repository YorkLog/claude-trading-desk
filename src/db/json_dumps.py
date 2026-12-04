"""进程级 JSON 写库序列化(台账 #1122 · 2026-11-11)—— 写 json / jsonb 遇 `Decimal` / 日期不再硬崩.

## 为什么是进程级

psycopg 返回 numeric 列是 `Decimal`、date / timestamp 列是 `date` / `datetime`;psycopg 默认用裸 `json.dumps`
序列化 `Json(...)` / `Jsonb(...)` ⇒ 任一处把查出来的行(或其中一格)原样塞进 jsonb 就 `TypeError` 硬崩。
现查 2026-11-11:`src` 里 `Jsonb(` 约 175 处只有 2 处带 `dumps=`,且没有进程级设置 ⇒ 崩只在「有不一致 / 有异常行」
那条少走的分支上暴露(11-05 20:20 `tushare_backup_reconcile_late` 硬崩 · fa95814f8 只修了那一处)。

⇒ `src/db/__init__.py` 导入时调一次 `install_json_dumps()`(`psycopg.types.json.set_json_dumps` 全局):
凡是导入过 `src.db` 的进程(连接池 / MCP 直连 / 脚本 —— 建连都经 `src.db`)写 json / jsonb 一律走 `dumps`。
单处 `Jsonb(x, dumps=…)` 仍优先(psycopg 语义)。

## 转换口径(只管「本会崩」的类型 · 其余照旧抛 TypeError 不吞)

| 类型 | 写成 |
|---|---|
| `Decimal`(有限值) | `float`(MCP 读口本来就把 Decimal 转 float · 精度到 float 为止) |
| `Decimal` NaN / ±Infinity | 字符串(jsonb 不收 NaN 字面量) |
| `datetime` / `date` / `time` | ISO 字符串 |
| `UUID` | 字符串 |

`ensure_ascii=False`:jsonb 存的是解析后的值,转义与否不影响读;`json` 型列存原文,中文直存可读。
守卫:`tests/unit/db/test_json_dumps.py`(进程级已装且生效 · 反向:裸 `json.dumps` 同一输入照崩 · 建连点都经 `src.db`)。
"""

from __future__ import annotations

import json
from datetime import date, datetime, time
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import UUID

__all__ = ["install_json_dumps", "json_default", "pg_json_dumps"]


def json_default(o: Any) -> Any:
    """`json.dumps(default=…)`:只认 PG 行里本会崩的几类 · 别的照旧抛(不把写错的对象静默写成字符串)."""
    if isinstance(o, Decimal):
        return float(o) if o.is_finite() else str(o)
    if isinstance(o, (datetime, date, time)):
        return o.isoformat()
    if isinstance(o, UUID):
        return str(o)
    raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")


#: 进程级 json / jsonb 序列化函数
pg_json_dumps = partial(json.dumps, ensure_ascii=False, default=json_default)


def install_json_dumps() -> bool:
    """装进程级 dumps(幂等 · psycopg 缺位时返回 False 不抛)."""
    try:
        from psycopg.types.json import set_json_dumps
    except ImportError:  # pragma: no cover · psycopg 是核心依赖
        return False
    set_json_dumps(pg_json_dumps)
    return True
