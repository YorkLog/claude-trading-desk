"""宏观杠杆率 EDB 刷新(B4-7 · 2026-09-08)

## 台账说的 vs 真调结果

主计划 B4-7 写的是「EDB 宏观(500 万额度零使用)+ **6 张 0 行镜像表**」。
逐张现查之后 **5/6 不成立**:

| 表 | 台账说 | 真库(2026-09-08 现查) |
|---|---|---|
| `ifind_ah_premium` | 0 行 | **表不存在**(0183 已把镜像升格主表) |
| `futures_basis` | 0 行 | **表不存在**;真名是 `futures_basis_daily`,**6,372 行** |
| `china_macro_monthly` | 0 行 | **4,757 行 · 最新 2026-09-07**(新鲜) |
| `hog_inventory_monthly` | 0 行 | **220 行 · 最新 2026-08-25**(新鲜) |
| `industry_index_history` | 0 行 | **36,720 行** |
| `macro_leverage_yearly` | 0 行 | **80 行,但最新只到 2024-12-01** ⇒ **停更 21 个月** |

⚠️ `pg_stat_user_tables.n_live_tup` 对本表报 **0**(从没 ANALYZE 过)——
差点据此写下「它是空表」。**真相是停更,不是空** ⇒ 处置完全不同
(空表 = 接线没通;停更 = 接线通过、后来断了)。

## 真正的缺口

`ifind_supplement` 的 `codes_source: edb_indicator_list` 这条路
**从 DEC-079 起就标着 not_applicable、零实现**,而 2026-08-08 又把三张 EDB 表
从 `slot3` 摘掉了(理由:空转 + 每月刷三条 ERROR)。摘得对 —— 但摘完之后
**没有任何东西再去更新它们**,于是本表停在 2024-12。

真调证明数据一直都在:`ths_edb(['M004468618'], '2024-01-01', '2026-09-08')`
返 **居民部门杠杆率 2026-06-30 = 57.7%**(而库里最新是 2024-12 的 61.4%)。

## 口径(沿用库里既有惯例,不改)

EDB 返的是**季末日**(`2024-09-30`),库里存的是**该月 1 日**(`2024-09-01`)——
逐值核对过:`M004468619 @2024-09-30 = 169.9` ↔ 库 `2024-09-01 非金融企业 169.9` ✅。
⚠️ 表名叫 `yearly` 而数据是**季度**的(NIFD 季频)· 这是历史命名,
改名要动消费方 ⇒ **不改名,在这里写清楚**。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.fetch.ifind_http import ths_edb
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: PG 列 → EDB code(与 `config/ifind_field_mapping.yaml::macro_leverage_yearly` 同源)
EDB_MAP: dict[str, str] = {
    "resident_sector_pct": "M004468618",  # 居民部门杠杆率(季 · %)
    "non_financial_corp_pct": "M004468619",  # 非金融企业部门杠杆率
    "government_pct": "M004468620",  # 政府部门杠杆率
    "central_govt_pct": "M004468621",  # 中央政府杠杆率
    "local_govt_pct": "M004468622",  # 地方政府杠杆率
}

_START_DATE = "2005-01-01"


def _to_month_first(t: Any) -> date_type | None:
    """EDB 季末日 `2024-09-30` → 库里惯例 `2024-09-01`(逐值核对过 · 见模块 docstring)。"""
    try:
        d = datetime.strptime(str(t)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return d.replace(day=1)


def fetch_leverage_rows(start: str = _START_DATE, end: str | None = None) -> list[dict[str, Any]]:
    """拉全部杠杆率序列 → 按 `year_date` 归并成宽表行。

    取不到某个指标 ⇒ 那一列写 None(**不写 0** —— 0% 杠杆率是个荒谬但看着正常的数)。
    """
    end = end or today_cn().isoformat()
    by_date: dict[date_type, dict[str, Any]] = {}
    codes = list(EDB_MAP.values())
    rows = ths_edb(codes, start, end)
    inv = {v: k for k, v in EDB_MAP.items()}
    for r in rows:
        col = inv.get(str(r.get("indicator") or ""))
        d = _to_month_first(r.get("time"))
        if not col or d is None:
            continue
        v = r.get("value")
        try:
            val = float(v) if v is not None and v != "" else None
        except (TypeError, ValueError):
            val = None
        by_date.setdefault(d, {"year_date": d})[col] = val
    return [by_date[k] for k in sorted(by_date)]


def upsert_leverage(rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    cols = ["year_date", *EDB_MAP.keys()]
    ph = ",".join(f"%({c})s" for c in cols)
    upd = ",".join(f"{c} = COALESCE(EXCLUDED.{c}, macro_leverage_yearly.{c})" for c in cols[1:])
    payload = [{c: r.get(c) for c in cols} for r in rows]
    with db_session() as conn, conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO macro_leverage_yearly ({','.join(cols)}) VALUES ({ph}) "  # noqa: S608
            f"ON CONFLICT (year_date) DO UPDATE SET {upd}",
            payload,
        )
    return len(payload)


@scheduled_job(
    trigger="cron",
    operation="refresh_macro_leverage_edb",
    trading_day_only=False,
    day="2",
    hour="5",
    minute="10",
)
def job_refresh_macro_leverage() -> dict[str, Any]:
    """每月 2 日 05:10 · 宏观杠杆率 EDB 刷新(B4-7)。

    NIFD 季频发布,月频跑绰绰有余;EDB 池 500 万/周、现用量 0 ⇒ 配额毫无压力。

    ⚠️ 空返回如实报,并把**库里最新期**一起打出来 ——
    「今天没拉到」与「本来就停更」在行数上看起来一样(铁律 43.3)。
    """
    rows = fetch_leverage_rows()
    n = upsert_leverage(rows)
    with db_session() as conn:
        _r = conn.execute("SELECT max(year_date) d FROM macro_leverage_yearly").fetchone()
    mx = _r["d"] if _r else None
    if not rows:
        logger.warning(f"macro_leverage · EDB 返 0 行 · 库内最新仍为 {mx}")
    else:
        logger.info(f"macro_leverage · upsert {n} 行 · 库内最新 {mx}")
    return {"rows": n, "latest": str(mx)}
