"""交接边日跑核(R13 第 12 步 / PLAN 阶段0.1+0.3 · 2026-08-17).

## 它治什么

0150 建了台账,但**台账不跑就只是一份 md 的 PG 版**。`SYSTEM_ISSUES_BACKLOG`(纯 md ·
零机器面)必漏、`pending_work`(表 + MCP 口 + 到期触发)从不漏 —— 差别只在**有没有机器面**
(铁律 43.2)。本 job 就是台账的机器面。

## 四条判据(PLAN 阶段0.3)

| # | 判据 | 抓哪种病 | 拉红吗 |
|---|---|---|---|
| 1 | **新鲜度 / 连通** | 断边 —— 上游停了、产物没了、目录空了 | ✅ `broken` |
| 2 | **分布退化** | 变形边 —— 值恒定 / 恒 null / 零行 | ✅ `broken`(`gate_reads_it` ⇒ urgent) |
| 3 | **零消费方** | 粒度错配 —— 产了没人要 | ❌ **只报不拉红**(见下) |
| 4 | **量级断言** | 变形边 —— 声明「元」而值域落在 ±100 | ✅ `broken` + urgent |

### 🔴 判据 3 为什么只报不拉红

`direction_health→var/outputs→无固定读方` 是**如实登记的已知状态**,不是今天坏的。
把它拉成永久红,只会训练出「这一段一直红,不用看」的习惯 —— 与 `ops_digest` 的
`legacy_gap` 同一个道理。它是**设计观察**(该不该继续产),不是**破损**(值错了)。
判据 2/4 相反:那两条说的是「下游正在读一个错的数」,必须红。

### 🔴 判据 4 为什么永远 urgent

单位标错的量一旦流进决策面,不会有任何东西报错 —— 融资净买入被洗成 60d 分位跑了很久
而所有测试全绿。`gate_reads_it` 在这里不做降级:今天没闸读,不代表明天没有,
而错的单位是**声明层**的错,改一行注释就能修,没有理由等。

## 未审边(NULL 契约列)也是一个读数

「行数 ≥26 · 每行九列非空」这条验收判据必须有机器面,否则下一条新边照样裸奔登记 ——
这正是 0150 首灌之后立刻发生的事(两条新边 08-17 当天产生,而没有任何东西提醒去登记)。

⚠️ PLAN 阶段0 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/audits/PLAN-2026-08-17-UNIFIED-upgrade.md §5 阶段0
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.core.logging import get_logger
from src.db.handoff_registry import (
    ABSOLUTE_FLOOR,
    ABSOLUTE_UNITS,
    CONTRACT_COLUMNS,
    UNIT_DOMAIN,
    all_edges,
    set_result,
)
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("db")

#: 「这条边没有固定读方」的如实标注形态 · 判据 3 命中集
#  🔴 用**显式白名单**不用取反 —— 0132 的教训:旧判据写「不等于 sent」,
#     后来加了第四态 `digest_only`,有意收敛被报成投递失败还把整卡拉红。
_NO_CONSUMER_MARKS = ("无固定读方", "无读方", "零读方", "(无)", "∅")

#: 分布判据 SQL 必须返回的列(缺的按 None 处理 · 多的忽略)
_DIST_COLS = ("lo", "hi", "n_distinct", "n_null", "n_total")

#: 判「恒定 / 恒 null」需要的最小样本 —— 对齐 `constants_job.MIN_PROBE_SAMPLES` 的精神:
#  **样本不足 ≠ 失效,它只是刚上线**。
#  🔴 这个门是施工当天真踩出来的,不是防御性编程:
#    首版给「指数分钟线」写的判据是「每天 bar 根数」,实测 lo=hi=241 · n_distinct=1
#    ⇒ 会报「恒定」,而 **241 根/天正是一个完整交易日的健康值**;
#    首版给「t_card 大盘轴」写的判据直接扫原始行,而 `mkt_l` 是**市场级量存在个股表里**,
#    同一 slot 的每只票必然同值 ⇒ 也会报「恒定」。
#  两条都是**假红**。宽判据误伤比没判据更坏 —— 见红就加豁免会让守卫退化成免死名单(铁律 38④/⑥),
#  正解是把「它为什么合法」写成条款:① 先按业务键去重再判分布 ② 样本不足如实说样本不足。
MIN_DIST_SAMPLES = 5


def _as_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def run_distribution(expr: str | None) -> tuple[dict[str, Any] | None, str]:
    """跑一条 `distribution_check` → (一行 dict, 说明)· None = 没跑/跑不出.

    复用 `constants_job.recompute_distribution`(同一套「一条 SQL 写错不毁整轮」语义),
    不另造一个 runner —— 铁律 36.3「真跑已有的,优于重写一个」。
    """
    if not expr or not expr.strip():
        return None, "未登记分布判据(NULL)"
    e = expr.strip()
    if e.lower() == "manual":
        return None, "判断题 · 无机器分布判据(如实标)"
    kind, _, payload = e.partition(":")
    if kind.strip().lower() != "sql" or not payload.strip():
        return None, f"分布判据类型不支持:{e[:40]!r}(只支持 `sql:` 与 `manual`)"

    from src.fetch.constants_job import recompute_distribution

    row = recompute_distribution(payload.strip())
    if row is None:
        return None, "🔴 分布判据 SQL 跑不出来(判据本身坏了 —— 不是这条边健康)"
    return {c: row.get(c) for c in _DIST_COLS}, "ok"


def check_distribution(dist: dict[str, Any] | None, *, gate_reads_it: bool) -> str | None:
    """判据 2 · 分布退化 —— 恒定 / 恒 null / 零行 · 返红字说明,健康返 None."""
    if dist is None:
        return None
    n_total = _as_float(dist.get("n_total"))
    n_null = _as_float(dist.get("n_null"))
    n_distinct = _as_float(dist.get("n_distinct"))
    tail = "(**有闸在读它**)" if gate_reads_it else ""
    # 零行永远报:判据跑通了却一行都没捞到 = 上游真没产,而下游读到的是空不是错
    if n_total is not None and n_total == 0:
        return f"分布退化:**零行**{tail} —— 上游没产,而下游读到的是空不是错"
    # 🔴 以下两条要过最小样本门 —— 刚上线的边样本天然少,报它「退化」是假红(见 MIN_DIST_SAMPLES)
    if n_total is None or n_total < MIN_DIST_SAMPLES:
        return None
    if n_null is not None and n_null >= n_total:
        return f"分布退化:**恒 null**({int(n_null)}/{int(n_total)}){tail}"
    if n_distinct is not None and n_distinct <= 1:
        return (
            f"分布退化:**恒定**(全表只有 {int(n_distinct)} 个不同值 · n={int(n_total)}){tail}"
            " —— 恒 0/恒绿先当它死了(铁律 43.3)"
        )
    return None


def check_no_consumer(edge: dict[str, Any]) -> str | None:
    """判据 3 · 零消费方 —— 只报不拉红(见模块头)."""
    if str(edge.get("answers_question") or "") == "none":
        return (
            "零消费方(结构性):`answers_question=none` —— 它答不了五问里的任何一个。"
            "市场级 5 档跑三个月零读方的真因就是这个:**粒度不匹配**,不是没人要"
        )
    consumer = str(edge.get("consumer") or "")
    if not consumer.strip() or any(m in consumer for m in _NO_CONSUMER_MARKS):
        return f"零消费方(如实登记):consumer = {consumer[:60]!r}"
    return None


def check_magnitude(unit: str | None, dist: dict[str, Any] | None) -> str | None:
    """判据 4 · 量级断言 —— 声明的单位与实测值域对不上 · 返红字说明,健康返 None.

    🔴 这是**反向自测**钉的那一条(PLAN 阶段0 验收):把一条边的 `unit` 改错,
    这里必须报红。写不出会报红的判据 = 恒绿守卫 = 与没有守卫长得一模一样(铁律 38⑤)。
    """
    if unit is None:
        return None  # 未审边由 _contract_gaps 单独报,不在这里重复
    if unit not in UNIT_DOMAIN:
        return (
            f"量级断言:**未知单位** {unit!r} —— 不在词表 {tuple(UNIT_DOMAIN)} 内。"
            "拒识优于放行:单位认不出来,它的值域就无从断言"
        )
    if dist is None:
        return None
    lo, hi = _as_float(dist.get("lo")), _as_float(dist.get("hi"))
    if lo is None and hi is None:
        return None

    dom_lo, dom_hi = UNIT_DOMAIN[unit]
    if dom_lo is not None and lo is not None and lo < dom_lo:
        return f"量级断言:声明 {unit!r}(值域下界 {dom_lo:g})而实测 lo={lo:g}"
    if dom_hi is not None and hi is not None and hi > dom_hi:
        return f"量级断言:声明 {unit!r}(值域上界 {dom_hi:g})而实测 hi={hi:g}"

    # 🔴 绝对量却挤在 ±100 内 = 「被洗成分位/百分比」的形状(融资净买入那条边的病)
    if unit in ABSOLUTE_UNITS:
        span = max(abs(v) for v in (lo, hi) if v is not None)
        if span <= ABSOLUTE_FLOOR:
            rng = f"[{'?' if lo is None else format(lo, 'g')},{'?' if hi is None else format(hi, 'g')}]"
            return (
                f"量级断言:声明**绝对量** {unit!r},而值域 {rng} "
                f"整个落在 ±{ABSOLUTE_FLOOR:g} 内 —— 这正是**被分位化**的形状,"
                "不是「这票金额小」"
            )
    return None


def contract_gaps(edge: dict[str, Any]) -> list[str]:
    """契约九列里没人填的那些(NULL)· 「每行九列非空」的机器面."""
    return [c for c in CONTRACT_COLUMNS if edge.get(c) is None]


def judge_edge(
    edge: dict[str, Any],
    dist: dict[str, Any] | None,
    fresh: tuple[bool | None, str],
) -> dict[str, Any]:
    """把四条判据合成一行结论 · 纯函数(单测锁).

    status 取**最坏**:任一「值是错的」类判据红 ⇒ broken。
    `status='ok'` 必须真的意味着四条全过,否则这张表就是又一个假绿的守卫。
    """
    ok, fresh_note = fresh
    reds: list[str] = []
    urgent = False

    d_red = check_distribution(dist, gate_reads_it=bool(edge.get("gate_reads_it")))
    if d_red:
        reds.append(d_red)
        if edge.get("gate_reads_it"):
            urgent = True
    m_red = check_magnitude(edge.get("unit"), dist)
    if m_red:
        reds.append(m_red)
        urgent = True  # 单位标错永远 urgent(见模块头)

    if reds:
        status = "broken"
    elif ok is True:
        status = "ok"
    elif ok is False:
        status = "broken"
        reds.append(f"新鲜度/连通判据为假:{fresh_note}")
    else:
        status = "no_criterion"

    # 🔴 「样本不足」必须单独摆出来,不能混进「健康」——
    #    分布判据返 None 有两种成因(真健康 / 还没攒够样本),合成一个绿会让人以为已经测过了。
    n_total = _as_float((dist or {}).get("n_total"))
    thin = dist is not None and n_total is not None and 0 < n_total < MIN_DIST_SAMPLES

    return {
        "edge_key": edge["edge_key"],
        "status": status,
        "reds": reds,
        "urgent": urgent,
        "fresh_note": fresh_note,
        "no_consumer": check_no_consumer(edge),
        "gaps": contract_gaps(edge),
        "thin_sample": (int(n_total) if thin and n_total is not None else None),
    }


def run_handoff_check(now: datetime | None = None) -> dict[str, Any]:
    """跑全表 → 回写 status/check_detail → 返 18:20 日报要的摘要."""
    from src.fetch.issue_verify import run_one

    with db_session() as conn:
        edges = all_edges(conn)

    results: list[dict[str, Any]] = []
    for e in edges:
        verify = e.get("verify")
        fresh = run_one(str(verify)) if verify else (None, "未登记连通判据(NULL)")
        dist, dist_note = run_distribution(e.get("distribution_check"))
        r = judge_edge(e, dist, fresh)
        r["dist_note"] = dist_note
        results.append(r)

    with db_session() as conn:
        for r in results:
            detail = " · ".join(r["reds"])[:900] or (r["fresh_note"] or "")[:900]
            set_result(conn, r["edge_key"], r["status"], when=now, detail=detail or None)

    broken = [r for r in results if r["status"] == "broken"]
    unaudited = [r for r in results if r["gaps"]]
    res: dict[str, Any] = {
        "total": len(results),
        "ok": sum(1 for r in results if r["status"] == "ok"),
        "broken": [{"edge_key": r["edge_key"], "reds": r["reds"]} for r in broken],
        "no_criterion": sum(1 for r in results if r["status"] == "no_criterion"),
        "no_consumer": [
            {"edge_key": r["edge_key"], "why": r["no_consumer"]}
            for r in results
            if r["no_consumer"]
        ],
        # 🔴 「九列非空」的读数 —— 未审边数 + 逐条缺哪几列(不给汇总数就没人去补)
        "unaudited": [{"edge_key": r["edge_key"], "gaps": r["gaps"]} for r in unaudited],
        "dist_broken": [
            {"edge_key": r["edge_key"], "note": r["dist_note"]}
            for r in results
            if str(r.get("dist_note", "")).startswith("🔴")
        ],
        # 分布判据跑了但样本还不够判退化 —— 「没测出问题」与「还没测」必须分得开
        "thin_sample": [
            {"edge_key": r["edge_key"], "n": r["thin_sample"]}
            for r in results
            if r.get("thin_sample")
        ],
        "urgency": "urgent" if any(r["urgent"] for r in results) else "normal",
    }
    logger.info(
        f"handoff_check · 在册 {res['total']} · ok {res['ok']} · broken {len(broken)} · "
        f"无判据 {res['no_criterion']} · 零消费方 {len(res['no_consumer'])} · "
        f"**未审(九列有 NULL){len(unaudited)}** · 判据本身坏了 {len(res['dist_broken'])}"
    )
    if unaudited:
        logger.warning(
            "handoff_check · 未审边(契约九列有 NULL · 登记即审计,漏填=这条边没人看过):"
            + "、".join(u["edge_key"] for u in unaudited)
        )
    return res


@scheduled_job(
    trigger="cron",
    operation="handoff_check",
    trading_day_only=False,  # 交接边断了不挑交易日(与 ops_digest / issue_verify 同精神)
    hour=18,
    minute=12,
)
def job_handoff_check() -> dict[str, Any]:
    """每日 18:12 · 交接边体检 —— 刻意夹在 `issue_verify`(18:10)与运维日报(18:20)之间。"""
    return run_handoff_check()


__all__ = [
    "MIN_DIST_SAMPLES",
    "check_distribution",
    "check_magnitude",
    "check_no_consumer",
    "contract_gaps",
    "job_handoff_check",
    "judge_edge",
    "run_distribution",
    "run_handoff_check",
]
