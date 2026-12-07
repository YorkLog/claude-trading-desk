"""写方已停的表 · 两个检测器共用的「停写口径」(2026-11-16 · 台账 #1225 ①)

## 它守什么

有意停用写方的表(用户拍板停的作业),基线还记得它每天有数 ⇒ 检测器不免判就天天假红:

* `night_chain_status`(08:50 夜链状态卡的「行类归零」)—— 10-15 起按注册表免判(`stopped_writer_tables`);
* `data_vitals`(18:35 / 21:50 数据完整性仪表的「整日缺席」)—— 原先只认静态 `EXCLUDED_TABLES`,
  不认 11-06 筹码换源停掉的写方 ⇒ `chip_distribution_daily` 11-10 起报整日缺席(台账 #1202 / #1225)。

两个检测器读**同一份**停写口径:本模块的 `STOPPED_WRITER_TABLES` + `stopped_writer_tables()`。
新停一个写方 = 这里加一行,两个检测器同时免判;改回 `enabled=True` ⇒ 自动回到两边的对账面(不靠人记得删)。

## 口径

* 键 = 表名;值 = (写方模块, operation)。
* 免判条件 = 写方 job 在注册表里**仍在册且 `enabled=False`**。
* 注册表里找不到(job 已删 / 改名 / 模块 import 不成)⇒ **照常对账**(宁红勿漏);
  所以写方 job **删除**之后,这一行要同批删掉(否则它不再起作用,检测器会回到对账面)——
  表还要免判的话,另走各检测器自己的静态名单(`data_vitals.EXCLUDED_TABLES`)。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

STOPPED_WRITER_TABLES: dict[str, tuple[str, str]] = {
    # 2026-11-06 筹码换源(用户 11-06 拍板):iFinD 问财筹码两班停用 · 筹码改读 tushare `chip_cost_tushare_daily`(照常对账)
    "chip_distribution_daily": ("src.fetch.ifind_chips", "fetch_ifind_chips"),
}


def stopped_writer_tables(
    mapping: dict[str, tuple[str, str]] | None = None,
) -> dict[str, str]:
    """→ {表名: 停用的写方 operation} · 只收「在册且 `enabled=False`」的;查不成 ⇒ 少收(照常对账 · 宁红勿漏)."""
    import importlib

    from src.scheduler.registry import collect_registered

    mapping = STOPPED_WRITER_TABLES if mapping is None else mapping
    out: dict[str, str] = {}
    for table, (module, op) in mapping.items():
        try:
            importlib.import_module(module)  # 调度器进程里早已 import;别处调用时让装饰器在册
        except Exception as e:  # noqa: BLE001 · import 不成 ⇒ 照常对账
            logger.warning(
                f"stopped_writers · 写方模块 import 失败 {module} · {type(e).__name__}: {e!s:.80}"
            )
            continue
        job = next(
            (j for j in collect_registered(include_disabled=True) if j.operation == op), None
        )
        if job is not None and not job.enabled:
            out[table] = op
    return out


# ── LLM 定时任务的产物(台账 M052 · 2026-12-03)─────────────────────────────────────────────────────────────────
#
# 上面那一份认的是**本地作业**(`scheduled_job` 注册表的 `enabled`);下面这一份认的是 **LLM 定时任务**
# (`config/schedule_expected.yaml` 的任务 · enabled 读它 runner 的注册表 · 与夜链状态卡同一读法)。
# 11-30 起七个任务停用那几天,日报把停用的必然后果标红(「研判场线卡首屏 没推」· 期望集合「行类归零 mainline_scout_ledger ·
# night_chain_runs」),而同一份日报下面的夜链状态段印着「⏸ 没跑(任务停用)」—— 两段不互读。
# 口径:产它的任务**全部**在注册表里明确停用(在册 `enabled=False` 或注册表可读而不在册)⇒「任务停用 · 不判」;
# 任一任务启用 ⇒ 照常对账(改回启用自动回到对账面);注册表读不到 / 期望表读不到 ⇒ 照常对账(宁红勿漏)。

#: 产物键 → 产它的 LLM 任务。键 = 期望集合行类键(表 或 表.分类值 · 同 `night_chain_status.row_class_key`)
#: 或作战面卡的 `alert_key` 前缀(带冒号 · 同 `desk_face_cards._DELIVERY_CARDS`)。**加一行必须写产它的任务与写口**。
TASK_PRODUCTS: dict[str, tuple[str, ...]] = {
    # 研判场写 `record_scout_eval`(夜链主干 `night_chain_trunk` 的研判场段 · 交易日每夜有)
    "mainline_scout_ledger": ("night_chain_trunk",),
    # 夜链账本:本地 `night_chain_status` 按任务槽记行 ⇒ 夜链两条任务都停 = 没有槽 = 没有行
    "night_chain_runs": ("night_chain_trunk", "overnight_sentinel"),
    # 研判场终稿 DONE 推出时推(`desk_face_cards.push_mainline_headline`)
    "mainline_headline:": ("night_chain_trunk",),
}


def task_enabled_map(
    tasks: Iterable[str],
    *,
    expected_loader: Callable[[], Any] | None = None,
    registry_reader: Callable[[str], dict[str, Any] | None] | None = None,
) -> dict[str, bool | None]:
    """{任务: True 启用 / False 明确停用 / None 判不了}· 读法同 `night_chain_status.read_expected_crons`."""
    from src.scheduler.task_runner_registry import DEFAULT_RUNNER, load_expected, read_registry

    names = list(dict.fromkeys(tasks))
    try:
        exp = (expected_loader or load_expected)()
    except Exception as e:  # noqa: BLE001 · 期望表读不到 ⇒ 全判不了(照常对账)
        logger.warning(f"stopped_writers · 期望表读不到 · {type(e).__name__}: {e!s:.80}")
        return dict.fromkeys(names)
    reader = registry_reader or read_registry
    cache: dict[str, dict[str, Any] | None] = {}
    out: dict[str, bool | None] = {}
    for name in names:
        et = exp.tasks.get(name)
        runner = et.runner if et is not None else DEFAULT_RUNNER
        if runner not in cache:
            try:
                cache[runner] = reader(runner)
            except Exception as e:  # noqa: BLE001 · 注册表读不成 ⇒ 判不了
                logger.warning(
                    f"stopped_writers · {runner} 注册表读不成 · {type(e).__name__}: {e!s:.80}"
                )
                cache[runner] = None
        regs = cache[runner]
        if regs is None:
            out[name] = None
        elif name not in regs:
            out[name] = False  # 注册表可读而不在册 = 停用(夜链状态卡同一读法 · 「unregistered」)
        else:
            out[name] = bool(getattr(regs[name], "enabled", False))
    return out


def task_stopped_products(
    mapping: dict[str, tuple[str, ...]] | None = None,
    *,
    enabled: dict[str, bool | None] | None = None,
) -> dict[str, tuple[str, ...]]:
    """→ {产物键: 停用的任务} · 只收「产它的任务全部明确停用」的;判不了 ⇒ 不收(照常对账 · 宁红勿漏)."""
    mapping = TASK_PRODUCTS if mapping is None else mapping
    if enabled is None:
        try:
            enabled = task_enabled_map(t for ts in mapping.values() for t in ts)
        except Exception as e:  # noqa: BLE001 · 读不成 ⇒ 空(照常对账)
            logger.warning(f"stopped_writers · 任务启停读不成 · {type(e).__name__}: {e!s:.80}")
            return {}
    return {
        key: tasks
        for key, tasks in mapping.items()
        if tasks and all(enabled.get(t) is False for t in tasks)
    }
