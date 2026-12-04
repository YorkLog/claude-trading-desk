"""常量遥测探针 · 轨2(0133 · 阶段 0 D 项 · 2026-08-15).

## 为什么是「一行结构化日志」而不是写表

阶段 0 有一条贯穿全程的硬约束:

> **遥测代码不得插进 20:08 证据包 build 路径,不得插进任何现有读路径的 SQL。**
> 观测层若自己成为新故障源,阶段 0 就是负收益。

依据是铁律 38③ 的实证 —— 写「禁写裸百分号」那句警告时自己又用了一个裸 `%`,
两次都会让当晚证据包整体挂掉。⇒ 探针必须满足:

- **零 SQL**(不新增任何 DB 往返到生产读路径)
- **不改异常路径**(不包裹调用、不 try/except 生产逻辑)
- **不可能抛**(本模块内部全兜底;探针挂了也只是少一行日志)

⇒ 落地 = `logger.info(前缀 + 一行 JSON)`。消费方(`constants_job`)去解析日志文件。
日志本来就在滚、在留、在被 pm2 收,**不需要为遥测新建任何基础设施**。

## 三个语义(对应 D 的三向验收)

| 调用 | 记什么 | 能抓到的病 |
|---|---|---|
| `probe_limit(key, got, limit)` | 取回条数 vs LIMIT | **触顶率 >0** ⇒ `LIMIT 60` 型静默截断 |
| `probe_gate(key, value, threshold, hit)` | 闸判定结果 | **命中率恒 0**(阈值在值域外)/ **恒 100%**(阈值形同虚设) |
| `probe_value(key, value)` | 裸观测值 | 分布漂移(与注册表 `distribution_sql` 互核) |

🔴 `probe_gate` 的 `hit` **必须由调用方传真实判定结果**,不要在这里重算 ——
重算等于「拿自己的实现验证自己的实现」,两轨就退化成一轨(DESIGN-C 纪律 8)。

⚠️ 0133 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import contextlib
import json
from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

#: 日志行前缀 —— 解析侧靠它定位。**改这个字符串等于把历史遥测全废掉**,改前先想清楚。
PROBE_PREFIX = "CONSTPROBE "


def _emit(payload: dict[str, Any]) -> None:
    """唯一出口 · 绝不抛(探针不允许成为新故障源)。

    ⚠️ 这里的 `suppress(Exception)` 是**刻意的全吞**,不是偷懒:
    探针跑在生产读路径上,它自己抛异常 = 观测层成了新故障源 = 阶段 0 负收益。
    吞掉的代价只是少一行遥测,而那会在轨1(注册表重算)侧表现为 `no_probe`,**看得见**。
    """
    with contextlib.suppress(Exception):
        logger.info(PROBE_PREFIX + json.dumps(payload, ensure_ascii=False, default=str))


def probe_limit(const_key: str, *, got: int, limit: int, **extra: Any) -> None:
    """LIMIT / 配额 / 窗口类:记「拿回多少 vs 上限多少」.

    `got >= limit` ⇒ 触顶(很可能有数据被静默截掉)。
    ⚠️ 判据用 `>=` 不是 `>`:恰好等于上限时**无法区分**「正好这么多」与「被截断」,
    保守当触顶报 —— 漏报一次 `LIMIT 60` 型问题的代价是 12% 数据静默丢失 5 天。
    """
    _emit(
        {
            "k": const_key,
            "t": "limit",
            "got": int(got),
            "limit": int(limit),
            "capped": bool(got >= limit),
            **extra,
        }
    )


def probe_gate(
    const_key: str, *, value: float | None, threshold: float, hit: bool, **extra: Any
) -> None:
    """阈值闸类:记「这次的值、阈值、判定结果」.

    `hit` 由**调用方传生产代码的真实判定**,本函数不重算(见模块 docstring)。
    """
    _emit({"k": const_key, "t": "gate", "v": value, "thr": threshold, "hit": bool(hit), **extra})


def probe_value(const_key: str, *, value: float | None, **extra: Any) -> None:
    """裸观测值:供与注册表 `distribution_sql` 重算出的分布互核。"""
    _emit({"k": const_key, "t": "value", "v": value, **extra})


__all__ = ["PROBE_PREFIX", "probe_gate", "probe_limit", "probe_value"]
