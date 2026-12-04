"""宽基成分月度快照(tushare `index_weight` → `index_membership_monthly` · 数据彻查 T4 · 零 iFinD)

## 它回答什么

「这只票现在是不是上证 50 / 沪深 300 / 中证 500 / 中证 1000 的成分」—— 宽基被动盘(ETF 申赎)落到票上要用它。

## 谁读 · 怎么读

唯一读方 = `chip_persona` 的 nt 信号(宽基成分 + 旗舰 ETF 热度)· 只是筹码标签的一格,不进任何闸。
原来读手灌的 `config/index_membership.yaml`(as_of 07-31 · 没有东西刷新 · 过期不报错);现在取每个指数最新快照,表空才退回 yaml。

## 不能判什么

成分身份只说「被动盘可能在」,不说被动盘今天买还是卖(申赎方向看 ETF 份额差 · DEC-177);tushare 按月末给权重 ⇒ 月中调样要等下个月末快照才看得到。

## 口径

tushare `index_weight` 只给月末附近的快照(现查 @2026-10-31:000300.SH 09-01~10-31 只返 09-30 一批 300 行)⇒ 每周一取近 60 天,每个指数取最新那一批,幂等 upsert。
某指数一批行数不到 `MIN_ROWS` ⇒ 当半成品不写(不让少一半的成分表顶掉完整的旧快照)。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 表内键 → (tushare 指数码, 这一批至少几行才算齐)· 键与 yaml 同名,判序 sse50 > hs300 > csi500 > csi1000
INDEX_KEYS: dict[str, tuple[str, int]] = {
    "sse50": ("000016.SH", 45),
    "hs300": ("000300.SH", 270),
    "csi500": ("000905.SH", 450),
    "csi1000": ("000852.SH", 900),
}
LOOKBACK_DAYS = 60

_SQL_UPSERT = """
INSERT INTO index_membership_monthly (as_of, index_key, code, weight, pulled_at)
VALUES (%(as_of)s, %(index_key)s, %(code)s, %(weight)s, now())
ON CONFLICT (as_of, index_key, code) DO UPDATE SET weight = EXCLUDED.weight, pulled_at = now()
"""

_SQL_LATEST = """
SELECT m.index_key, m.code, m.as_of
FROM index_membership_monthly m
JOIN (SELECT index_key, max(as_of) AS d FROM index_membership_monthly GROUP BY 1) l
  ON l.index_key = m.index_key AND l.d = m.as_of
"""


def latest_batch(records: list[dict[str, Any]]) -> tuple[_dt.date | None, list[dict[str, Any]]]:
    """一个指数的取数结果 → (最新快照日, 那一批 [{code, weight}])(纯函数 · 空 ⇒ (None, []))."""
    days = sorted({str(r.get("trade_date")) for r in records if r.get("trade_date")})
    if not days:
        return None, []
    last = days[-1]
    as_of = _dt.datetime.strptime(last, "%Y%m%d").date()
    out = [
        {"code": str(r["con_code"]).split(".")[0], "weight": r.get("weight")}
        for r in records
        if str(r.get("trade_date")) == last and r.get("con_code")
    ]
    return as_of, out


def read_latest_membership(conn: Any) -> dict[str, Any]:
    """表里每个指数最新快照 → {loaded, as_of, index_of}(与 `chip_persona.load_index_membership` 同形)."""
    rows = conn.execute(_SQL_LATEST).fetchall()
    by: dict[str, list[str]] = {}
    as_of: _dt.date | None = None
    for r in rows:
        d = r if isinstance(r, dict) else {"index_key": r[0], "code": r[1], "as_of": r[2]}
        by.setdefault(str(d["index_key"]), []).append(str(d["code"]))
        as_of = max(as_of, d["as_of"]) if as_of else d["as_of"]
    index_of: dict[str, str] = {}
    for tag in INDEX_KEYS:  # 判序与 yaml 读法同
        for code in by.get(tag) or []:
            index_of.setdefault(code, tag)
    return {
        # 四个指数都有快照才算读到:少一个时不让半张表顶掉 yaml(读方退 yaml)
        "loaded": all(by.get(tag) for tag in INDEX_KEYS),
        "as_of": as_of.isoformat() if as_of else None,
        "index_of": index_of,
    }


def refresh_index_membership(today: _dt.date | None = None) -> dict[str, Any]:
    """取四个指数最新一批成分写表(幂等)· 单个指数失败或半成品只跳过它,回执点名."""
    from src.fetch.tushare_supplement import _ensure_pro

    d = today or today_cn()
    start = (d - _dt.timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d")
    end = d.strftime("%Y%m%d")
    out: dict[str, Any] = {"as_of_by_index": {}, "rows": 0, "fail": {}}
    pro = _ensure_pro()
    for key, (ts_code, min_rows) in INDEX_KEYS.items():
        try:
            df = pro.index_weight(index_code=ts_code, start_date=start, end_date=end)
            records = df.to_dict("records") if df is not None else []
        except Exception as e:  # noqa: BLE001 · 单个指数失败不拖累其余 · 回执点名
            out["fail"][key] = f"{type(e).__name__}: {e!s:.120}"
            continue
        as_of, batch = latest_batch(records)
        if as_of is None or len(batch) < min_rows:
            out["fail"][key] = f"半成品 {len(batch)} 行 < {min_rows}"
            continue
        with db_session() as conn, conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                _SQL_UPSERT,
                [{"as_of": as_of, "index_key": key, **r} for r in batch],
            )
        out["as_of_by_index"][key] = as_of.isoformat()
        out["rows"] += len(batch)
    if out["fail"]:
        logger.warning(f"index_membership · 未刷新 {out['fail']}")
    return out


@scheduled_job(
    trigger="cron",
    operation="index_membership_refresh",
    hour=18,
    minute=45,
    day_of_week="mon",
)
def job_index_membership_refresh() -> dict[str, Any]:
    """每周一 18:45 · 宽基成分快照(tushare `index_weight` · 幂等 · 一周一次盖住调样与漏跑)."""
    return refresh_index_membership()


__all__ = [
    "INDEX_KEYS",
    "job_index_membership_refresh",
    "latest_batch",
    "read_latest_membership",
    "refresh_index_membership",
]
