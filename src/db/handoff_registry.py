"""交接边台账读写(R13 · 0150 建表 / 0152 扩契约九列 · 2026-08-17).

范围与刻意不做的事见 migration `0150_handoff_registry.py` 模块头
(一句话:**只登记 `docs/generated/TABLES.md` 结构上看不见的那些边** ——
PG 表边那边已经机器生成了,这里再抄一份必漂)。

**契约九列**的设计理由见 `0152_handoff_registry_contract.py` 模块头
(一句话:0150 的五问只抓得到**断边**,九列抓的是**变形边** —— 边通着、值变了)。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import psycopg

HANDOFF_KINDS = ("pg", "file", "kb", "git", "layer2", "sandbox", "feishu", "spec")
STATUSES = ("ok", "broken", "stale", "no_criterion", "unknown")

#: 值的语义类型(0152 `ck_handoff_kind_col` 同源 · 改这里要同步改 migration 的词表)
VALUE_KINDS = ("fact", "derived", "model", "carrier")

#: 🔴 缺失语义五值 —— 风险台第 1 条的机器面。**只有 `true_zero` 能当 0 加总。**
#  `no_event` 当 0 加总 ⇒ 偏向已异动票 ⇒ 与北极星「早期埋伏」方向相反。
MISSING_SEMANTICS = ("not_applicable", "no_event", "not_collected", "true_zero", "unknown")

#: 系统的五个问题 + 三个非信号值(收敛 5:信号粒度必须匹配它要回答的那一个)
ANSWERS_QUESTION = (
    "buy_or_not",
    "when_to_buy",
    "how_to_buy",
    "total_position",
    "new_direction",
    "research_input",
    "infra",
    "none",
)

#: 单位词表 → (值域下界, 值域上界)· None = 该侧不断言。
#  🔴 刻意放在 Python 而不是 DB CHECK:词表会随新边增长,而未知单位由日跑核 job **报红**
#  (拒识优于放行)⇒ 失败方向已经对了,不必再用 schema 锁死一个还在长的词表。
UNIT_DOMAIN: dict[str, tuple[float | None, float | None]] = {
    "n/a": (None, None),  # 载体边 · 不产数值
    "yuan": (None, None),  # 绝对金额(元)
    "yuan_yi": (None, None),  # 绝对金额(亿元)
    "shares": (0.0, None),  # 股
    "count": (0.0, None),  # 个数 / 条数 / 根数
    "days": (0.0, None),  # 天
    "pct_0_1": (-1.5, 1.5),  # 比例(0~1 口径)
    "pct_0_100": (-100.5, 100.5),  # 百分数(0~100 口径)
    "quantile_0_1": (0.0, 1.0),  # 分位
    "ratio": (None, None),  # 无量纲比值(可为任意实数)
    "bool": (0.0, 1.0),
    "price_yuan": (0.0, 100_000.0),  # 股价
    "index_point": (0.0, 100_000.0),  # 指数点位
    # 2026-11-23(重大修复 W1b 回修 · 主会话授权只加这两行):
    "score_0_100": (0.0, 100.0),  # 0 ~ 100 的分数(不是百分比 · 例 量化活跃度 · 弱手接盘度)
    # 当天的时刻(值是 "HH:MM" / "HH:MM:SS" 北京时刻串 · 日期在读数格的 data_date / as_of)
    "time_of_day": (None, None),
}

#: 🔴 声明是**绝对量**却整条边的值域挤在 ±100 内 ⇒ 极可能已被分位化/百分比化。
#  这正是「融资净买入被洗成 60d 分位」的形状,也是 PLAN 阶段0.3「量级断言」那一条。
ABSOLUTE_UNITS = ("yuan", "yuan_yi", "shares")
ABSOLUTE_FLOOR = 100.0

#: 契约九列 —— 「每行九列非空」这条验收判据的**唯一口径**(别处要用就 import,不要重抄)
CONTRACT_COLUMNS = (
    "unit",
    "kind",
    "display_name",
    "distribution_check",
    "gate_reads_it",
    "coverage_expect",
    "missing_semantics",
    "calc_method",
    "answers_question",
)

_UPSERT_SQL = """
INSERT INTO handoff_registry
    (edge_key, producer, consumer, artifact, handoff_kind, human_step, stale_is_silent,
     expected_freshness_days, verify, note,
     unit, kind, display_name, distribution_check, gate_reads_it,
     coverage_expect, missing_semantics, calc_method, answers_question)
VALUES
    (%(edge_key)s, %(producer)s, %(consumer)s, %(artifact)s, %(handoff_kind)s,
     %(human_step)s, %(stale_is_silent)s, %(expected_freshness_days)s, %(verify)s, %(note)s,
     %(unit)s, %(kind)s, %(display_name)s, %(distribution_check)s, %(gate_reads_it)s,
     %(coverage_expect)s, %(missing_semantics)s, %(calc_method)s, %(answers_question)s)
ON CONFLICT (edge_key) DO UPDATE SET
    producer = EXCLUDED.producer,
    consumer = EXCLUDED.consumer,
    artifact = EXCLUDED.artifact,
    handoff_kind = EXCLUDED.handoff_kind,
    human_step = EXCLUDED.human_step,
    stale_is_silent = EXCLUDED.stale_is_silent,
    expected_freshness_days = EXCLUDED.expected_freshness_days,
    verify = EXCLUDED.verify,
    note = EXCLUDED.note,
    unit = EXCLUDED.unit,
    kind = EXCLUDED.kind,
    display_name = EXCLUDED.display_name,
    distribution_check = EXCLUDED.distribution_check,
    gate_reads_it = EXCLUDED.gate_reads_it,
    coverage_expect = EXCLUDED.coverage_expect,
    missing_semantics = EXCLUDED.missing_semantics,
    calc_method = EXCLUDED.calc_method,
    answers_question = EXCLUDED.answers_question,
    updated_at = now()
-- ⚠️ **不更新 status / last_verified / check_detail** —— 那三列归日跑核 job 写,
--    重跑登记不得把它们抹掉(登记是「声明」· 那三列是「实测」,两者不能互相覆盖)
RETURNING edge_key
"""


def upsert_edge(
    conn: psycopg.Connection[Any],
    *,
    edge_key: str,
    producer: str,
    consumer: str,
    artifact: str,
    handoff_kind: str,
    unit: str,
    kind: str,
    display_name: str,
    distribution_check: str,
    gate_reads_it: bool,
    coverage_expect: str,
    missing_semantics: str,
    calc_method: str,
    answers_question: str,
    human_step: bool = False,
    stale_is_silent: bool = False,
    expected_freshness_days: int | None = None,
    verify: str | None = None,
    note: str | None = None,
) -> str:
    """登记一条边(幂等)· 高危边(人工环节 ∧ 旧数据不报错)必须带 verify.

    🔴 **契约九列全部是必填 kwargs,不给默认值** —— 这是不变量不是豁免(铁律 38⑥):
    给了默认值,「每行九列非空」这条验收判据就变成恒真,而恒真判据比没有判据更坏。
    登记不出来的如实写 `'manual'` / `'unknown'` / `'n/a'`,那是**考虑过的答案**,
    与「没人填过」(NULL)在语义上必须分得开。
    """
    if handoff_kind not in HANDOFF_KINDS:
        raise ValueError(f"handoff_kind 必须 ∈ {HANDOFF_KINDS} · 收到 {handoff_kind!r}")
    if kind not in VALUE_KINDS:
        raise ValueError(f"kind 必须 ∈ {VALUE_KINDS} · 收到 {kind!r}")
    if missing_semantics not in MISSING_SEMANTICS:
        raise ValueError(
            f"missing_semantics 必须 ∈ {MISSING_SEMANTICS} · 收到 {missing_semantics!r}"
        )
    if answers_question not in ANSWERS_QUESTION:
        raise ValueError(f"answers_question 必须 ∈ {ANSWERS_QUESTION} · 收到 {answers_question!r}")
    if human_step and stale_is_silent and not verify:
        raise ValueError(
            f"{edge_key!r} 是高危边(人工环节 + 旧数据不报错 = chain.md 的形状),"
            "必须给 verify;写不出就如实写 'manual'"
        )
    # 🔴 不做 `unit not in UNIT_DOMAIN` 的写入期拦截 —— 词表在长,拦在写入期会逼人
    #    随手塞一个已有单位凑过关(那才是真正的静默错)。让它写进去,由日跑核报红。
    with conn.cursor() as cur:
        cur.execute(
            _UPSERT_SQL,
            {
                "edge_key": edge_key,
                "producer": producer,
                "consumer": consumer,
                "artifact": artifact,
                "handoff_kind": handoff_kind,
                "human_step": human_step,
                "stale_is_silent": stale_is_silent,
                "expected_freshness_days": expected_freshness_days,
                "verify": verify,
                "note": note,
                "unit": unit,
                "kind": kind,
                "display_name": display_name,
                "distribution_check": distribution_check,
                "gate_reads_it": gate_reads_it,
                "coverage_expect": coverage_expect,
                "missing_semantics": missing_semantics,
                "calc_method": calc_method,
                "answers_question": answers_question,
            },
        )
        row = cur.fetchone()
    return str(row[0] if isinstance(row, tuple) else (row or {}).get("edge_key"))


def all_edges(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM handoff_registry ORDER BY edge_key")
        cols = [d.name for d in cur.description or []]
        return [
            dict(zip(cols, r, strict=True)) if isinstance(r, tuple) else dict(r)
            for r in cur.fetchall()
        ]


def set_result(
    conn: psycopg.Connection[Any],
    edge_key: str,
    status: str,
    when: datetime | None = None,
    detail: str | None = None,
) -> None:
    if status not in STATUSES:
        raise ValueError(f"status 必须 ∈ {STATUSES} · 收到 {status!r}")
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE handoff_registry SET status=%s, last_verified=COALESCE(%s, now()), "
            "check_detail=%s WHERE edge_key=%s",
            (status, when, detail, edge_key),
        )


__all__ = [
    "ABSOLUTE_FLOOR",
    "ABSOLUTE_UNITS",
    "ANSWERS_QUESTION",
    "CONTRACT_COLUMNS",
    "HANDOFF_KINDS",
    "MISSING_SEMANTICS",
    "STATUSES",
    "UNIT_DOMAIN",
    "VALUE_KINDS",
    "all_edges",
    "set_result",
    "upsert_edge",
]
