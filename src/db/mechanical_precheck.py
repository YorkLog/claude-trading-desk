"""mechanical_precheck_daily 机械预核结果 PG 访问层(v6 组T · T1-②/T2-③ · 2026-08-27)

⚠️ v6 拍板钦定(2026-08-27)· 契约见 docs/audits/v6-construction/INTERFACES.md §2 [T]

两个 scope:
- 'sentinel_am'(05:58 产 · 06:15 哨兵读):停牌/超阈跳空/kill 隔夜比对/美股降档/公告存在性
- 'kill_evening'(20:10 产 · 裁决庭读):持仓 kill 价格/资金/公告类逐条机械比对

四态 verdict 铁规:hit / clear / no_data / llm_required。
no_data 折叠成 clear = RM2 自我复刻,禁止(写方必须逐项如实)。
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

#: DEC-262 C1(0282):`verdict_falsifier` = 20:14 与 kill 预核同班的候选裁决证伪求值行
#: DEC-263 E2 ②(0283):`sellside_abandon` = 覆盖停更率(卖方弃守)· 持仓 kill 信号源 · 20:14 同班
#: DEC-311 ④(0317):`line_premise` = 主攻线前提复盘(今天计划的线 · 龙头断 / 线扩缩 / 点名环节)· 20:14 同班 · 庭必答队列读
_VALID_SCOPES = (
    "sentinel_am",
    "kill_evening",
    "verdict_falsifier",
    "sellside_abandon",
    "line_premise",
)
_VALID_VERDICTS = ("hit", "clear", "no_data", "llm_required")

#: 市场级行(美股降档等非个股项)的哨兵位 code
MARKET_CODE = "_MARKET_"


def replace_precheck(
    conn: Any,
    *,
    trade_date: date,
    scope: str,
    rows: list[dict[str, Any]],
) -> int:
    """同 (trade_date, scope) 整批替换(幂等重跑 · 半批残留比空批更坏).

    rows 逐条:{code, check_kind, item_key?, verdict, detail?}。
    """
    if scope not in _VALID_SCOPES:
        raise ValueError(f"scope 非法: {scope!r}")
    for r in rows:
        if r.get("verdict") not in _VALID_VERDICTS:
            raise ValueError(f"verdict 非法: {r.get('verdict')!r}(行 {r.get('code')})")
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM mechanical_precheck_daily WHERE trade_date=%s AND scope=%s",
            (trade_date, scope),
        )
        for r in rows:
            cur.execute(
                """
                INSERT INTO mechanical_precheck_daily
                    (trade_date, scope, code, check_kind, item_key, verdict, detail)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (trade_date, scope, code, check_kind, item_key)
                DO UPDATE SET verdict=EXCLUDED.verdict, detail=EXCLUDED.detail
                """,
                (
                    trade_date,
                    scope,
                    str(r["code"]),
                    str(r["check_kind"]),
                    str(r.get("item_key") or "-"),
                    str(r["verdict"]),
                    json.dumps(r.get("detail") or {}, ensure_ascii=False, default=str),
                ),
            )
    logger.info(f"[mechanical_precheck] replace {trade_date} {scope} → {len(rows)} 行")
    return len(rows)


def append_precheck(
    conn: Any,
    *,
    trade_date: date,
    scope: str,
    rows: list[dict[str, Any]],
) -> int:
    """同 (trade_date, scope) **追加 / 覆盖同键行**,不删既有行(W1-6b · 庭后增量预核 · 2026-09-11).

    与 `replace_precheck` 同一 INSERT … ON CONFLICT 写法,只少那一句 DELETE:
    06:45 全量包之后 07:08 才落库的单,其三类机械项要**追加**进同一天同一 scope,
    不能把 06:45 的 72 腿清单整批冲掉。
    """
    if scope not in _VALID_SCOPES:
        raise ValueError(f"scope 非法: {scope!r}")
    for r in rows:
        if r.get("verdict") not in _VALID_VERDICTS:
            raise ValueError(f"verdict 非法: {r.get('verdict')!r}(行 {r.get('code')})")
    with conn.cursor() as cur:
        for r in rows:
            cur.execute(
                """
                INSERT INTO mechanical_precheck_daily
                    (trade_date, scope, code, check_kind, item_key, verdict, detail)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (trade_date, scope, code, check_kind, item_key)
                DO UPDATE SET verdict=EXCLUDED.verdict, detail=EXCLUDED.detail
                """,
                (
                    trade_date,
                    scope,
                    str(r["code"]),
                    str(r["check_kind"]),
                    str(r.get("item_key") or "-"),
                    str(r["verdict"]),
                    json.dumps(r.get("detail") or {}, ensure_ascii=False, default=str),
                ),
            )
    logger.info(f"[mechanical_precheck] append {trade_date} {scope} → +{len(rows)} 行")
    return len(rows)


def read_precheck(conn: Any, *, trade_date: date, scope: str) -> list[dict[str, Any]]:
    """读一天一个 scope 的全部预核行(裁决庭/哨兵/兜底卡共用 · 做T scope 随 DEC-218 D5 退役)."""
    if scope not in _VALID_SCOPES:
        raise ValueError(f"scope 非法: {scope!r}")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT code, check_kind, item_key, verdict, detail, created_at
            FROM mechanical_precheck_daily
            WHERE trade_date=%s AND scope=%s
            ORDER BY code, check_kind, item_key
            """,
            (trade_date, scope),
        )
        return [dict(r) for r in cur.fetchall()]
