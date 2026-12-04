"""回看用的版本库(全盘复盘 12-03 · 批 2 路 C · 行为表 C-3 · 0-LLM · 只追加).

## 它治的病(M023 · M045 · M078 · M105 · 设计稿第 6 层 5.3)

几张回看用的表每晚整窗重算或先删后插:环境档历史(`env_gear_daily`)· 簇核心池机器行(`theme_cluster_pool`)· 主线页
(`market_mainline_daily` 夜里按研判场裁定重建)· 三本账的账(`book_ledger_daily`)· 改写对错(`ruling_judgement_daily`)·
在视野里没人答(`unanswered_in_view_daily`)—— 重算之后「当时是什么」复原不了(27 个计划日里 13 天环境档与当时服务的对不上)。

## 做法

每张表照旧写它的「最新一版」(读方不动),写完把这一版**追加**进 `ledger_row_versions`(一行 = 一张表的一个键在某一刻的整行 /
整批内容 · 带 `computed_at`);内容与这个键上一版逐字相同 ⇒ 不追加(同一天重跑两次不多出行)。
读口 `rows_asof(conn, ledger, trade_date, as_of=None)`:每个键取 `computed_at ≤ as_of` 的最后一版(`as_of` 缺省 = 最新)。

⚠️ 本模块永不产生判断(红线 8):只存取。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

TABLE = "ledger_row_versions"

#: 现有的 ledger 名(= 被记版本的表名 · 单测钉)
LEDGERS: tuple[str, ...] = (
    "env_gear_daily",
    "book_ledger_daily",
    "ruling_judgement_daily",
    "unanswered_in_view_daily",
    "theme_cluster_pool",
    "market_mainline_daily",
    # 🔴 评审必改 1(12-03):重建前留旧版(`archive_before_rewrite`)
    "opportunity_ledger_daily",
    "opportunity_baseline_daily",
    "opportunity_audit_daily",
    "intraday_analysis",  # 只留 task_id='opportunity_audit' 那一行(17:35 对账的判读副本)
)


def _default(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    return str(v)


def canonical(payload: Any) -> str:
    """内容的规范串(键排序 · 小数转浮点 · 时刻转 ISO)—— 同一内容恒得同一串(纯函数)."""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=_default)


def payload_hash(payload: Any) -> str:
    return hashlib.sha1(canonical(payload).encode("utf-8")).hexdigest()


def _strip(payload: Mapping[str, Any], drop: Iterable[str]) -> dict[str, Any]:
    dropped = set(drop)
    return {k: v for k, v in payload.items() if k not in dropped}


_SQL_LATEST_HASH = """
SELECT DISTINCT ON (row_key) row_key, payload_hash FROM ledger_row_versions
 WHERE ledger = %(l)s AND trade_date = %(d)s AND row_key = ANY(%(keys)s)
 ORDER BY row_key, computed_at DESC, id DESC
"""


# rule:lookback.append_only
def append_versions(
    conn: Any,
    ledger: str,
    trade_date: date,
    rows: Iterable[tuple[str, Mapping[str, Any] | list[Any]]],
    *,
    source: str | None = None,
    ignore_keys: Iterable[str] = (),
    at: datetime | None = None,
) -> int:
    """把一版行追加进版本库(内容与该键上一版相同 ⇒ 不追加)⇒ 追加了几行.

    `ignore_keys`:比内容时不算的字段(如 `built_at` / `computed_at` —— 只因重算时刻变了不算新版本)· 存的 payload 仍是整行。
    不提交(调用方的事务)。
    """
    items = [(str(k), p) for k, p in rows]
    if not items:
        return 0
    ign = tuple(ignore_keys)

    def _cmp(p: Any) -> Any:
        return _strip(p, ign) if isinstance(p, Mapping) else p

    hashes = {k: payload_hash(_cmp(p)) for k, p in items}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LATEST_HASH, {"l": ledger, "d": trade_date, "keys": sorted(hashes)})
        prev = {str(r["row_key"]): str(r["payload_hash"]) for r in cur.fetchall()}
        n = 0
        for k, p in items:
            if prev.get(k) == hashes[k]:
                continue
            cur.execute(
                "INSERT INTO ledger_row_versions (ledger, trade_date, row_key, payload, payload_hash, source, computed_at) "
                "VALUES (%s, %s, %s, %s::jsonb, %s, %s, COALESCE(%s, now()))",
                (ledger, trade_date, k, canonical(p), hashes[k], source, at),
            )
            prev[k] = hashes[k]
            n += 1
    return n


_SQL_ASOF = """
SELECT DISTINCT ON (row_key) row_key, payload, computed_at, source FROM ledger_row_versions
 WHERE ledger = %(l)s AND trade_date = %(d)s AND (%(t)s::timestamptz IS NULL OR computed_at <= %(t)s)
 ORDER BY row_key, computed_at DESC, id DESC
"""


def rows_asof(
    conn: Any, ledger: str, trade_date: date, as_of: datetime | None = None
) -> dict[str, dict[str, Any]]:
    """某表某天每个键截至 `as_of` 的那一版 ⇒ {row_key: {payload, computed_at, source}}(`as_of` 缺省 = 最新一版)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_ASOF, {"l": ledger, "d": trade_date, "t": as_of})
        return {
            str(r["row_key"]): {
                "payload": r["payload"],
                "computed_at": r["computed_at"],
                "source": r.get("source"),
            }
            for r in cur.fetchall()
        }


def first_version(conn: Any, ledger: str, trade_date: date, row_key: str) -> dict[str, Any] | None:
    """某键最早的一版(「第一次算出来的样子」)· 没有 ⇒ None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT payload, computed_at, source FROM ledger_row_versions WHERE ledger = %s AND trade_date = %s "
            "AND row_key = %s ORDER BY computed_at, id LIMIT 1",
            (ledger, trade_date, row_key),
        )
        r = cur.fetchone()
    return dict(r) if r else None


def versions_of(conn: Any, ledger: str, trade_date: date, row_key: str) -> list[dict[str, Any]]:
    """某键全部版本(先后)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT payload, computed_at, source FROM ledger_row_versions WHERE ledger = %s AND trade_date = %s "
            "AND row_key = %s ORDER BY computed_at, id",
            (ledger, trade_date, row_key),
        )
        return [dict(r) for r in cur.fetchall()]


def _ident_ok(name: str) -> bool:
    return bool(name) and name.replace("_", "").isalnum()


def snapshot_table_rows(
    conn: Any,
    table: str,
    date_col: str,
    trade_date: date,
    *,
    where: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """把某表某天的现行行整行读出来(`to_jsonb` · 列增删不用改这里)· `where` = 另加的等值条件(列名 → 值)."""
    cols = [table, date_col, *(where or {})]
    if not all(_ident_ok(c) for c in cols):
        raise ValueError(f"表名 / 列名不合形态:{cols!r}")
    extra = "".join(f" AND t.{c} = %s" for c in (where or {}))
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT to_jsonb(t) AS j FROM {table} t WHERE t.{date_col} = %s{extra}",
            (trade_date, *(where or {}).values()),
        )
        return [dict(r["j"]) for r in cur.fetchall()]


def archive_before_rewrite(
    conn: Any,
    table: str,
    trade_date: date,
    key_cols: Iterable[str],
    *,
    source: str,
    date_col: str = "trade_date",
    where: Mapping[str, Any] | None = None,
    ignore_keys: Iterable[str] = ("built_at", "created_at", "id"),
) -> int:
    """先删后插 / 整天重建**之前**:把那一天的现行行逐行追加进版本库(ledger = 表名 · row_key = `key_cols` 拼 `|` ·
    内容与该键上一版相同不追加)⇒ 追加了几行 · 不提交(与随后的 DELETE 同一事务:重建失败回滚时留底一起回滚)。

    🔴 评审必改 1(12-03):机会账两张表与 17:35 对账表(含 `intraday_analysis` 那一行判读副本)原来重跑就整天 DELETE 再 INSERT,
    旧标签与 `detail` 证据窗没有副本 —— 与「回看用的表只追加」相反。与主线页 `archive_page` 同一种留底(先留旧版再重写)。
    每一版的整行原样在 payload 里(含它自己的 `built_at` / `created_at`);`computed_at` = 留底那一刻(被替换的时刻)·
    比内容时不算 `ignore_keys`(只因重建时刻 / 自增号变了不算新版本)。"""
    keys = tuple(key_cols)
    rows = snapshot_table_rows(conn, table, date_col, trade_date, where=where)
    if not rows:
        return 0
    return append_versions(
        conn,
        table,
        trade_date,
        [("|".join(str(r.get(k)) for k in keys), r) for r in rows],
        source=source,
        ignore_keys=ignore_keys,
    )


__all__ = [
    "LEDGERS",
    "TABLE",
    "append_versions",
    "archive_before_rewrite",
    "canonical",
    "first_version",
    "payload_hash",
    "rows_asof",
    "snapshot_table_rows",
    "versions_of",
]
