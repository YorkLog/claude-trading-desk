"""v6 组A · 解禁数据换源回补(2026-08-27 拍板 #8 · AUDIT §2 五项数据前置)

根因:tushare_field_mapping 的 share_float_unlock 走 `ann_date 日增量`(lookback 5 天),
job 上线(2026-06)前公告过、float_date 在未来的存量解禁永远拉不到 ⇒ 全库仅 ~383 codes。

换源方案(拍板 #8 实测 0.8s/6000 行):按 **float_date 窗口** `pro.share_float(start_date,
end_date)` 回补 [今天-1年, 今天+1年];单次上限 6000 行,段打满即自适应二分。
增量维持现有 ann_date 日 job 不动(新公告继续日增)。

幂等:UPSERT PK(code, float_date, holder_name)与 0060/现有 job 同键,重复跑安全。
完成后 redflag_daily 的 unlock 旗自动从 no_data 转真值(拍板 #8:换源完成即上线)。

用法:uv run python scripts/backfill_share_float.py
"""

from __future__ import annotations

import sys
import time
from datetime import date, timedelta

sys.path.insert(0, ".")

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.tushare_supplement import _ensure_pro  # noqa: E402

logger = get_logger("fetch")

PAGE_LIMIT = 6000  # tushare share_float 单次返回上限(2026-08-27 实测)
SLEEP_S = 0.3  # 限速保守值(5000 积分 ~500 次/分)

UPSERT_SQL = """
INSERT INTO share_float_unlock
    (code, float_date, holder_name, ann_date, float_share, float_ratio,
     share_type, source_vendor)
VALUES (%(code)s, %(float_date)s, %(holder_name)s, %(ann_date)s, %(float_share)s,
        %(float_ratio)s, %(share_type)s, 'tushare')
ON CONFLICT (code, float_date, holder_name) DO UPDATE SET
    ann_date = EXCLUDED.ann_date,
    float_share = EXCLUDED.float_share,
    float_ratio = EXCLUDED.float_ratio,
    share_type = EXCLUDED.share_type,
    source_vendor = EXCLUDED.source_vendor
"""


def _num_or_none(v: object) -> float | None:
    """tushare DataFrame 转 records 后缺失值是 float('nan')(pandas)· 原样传给 psycopg 会写成 PG 的 NaN 而不是 NULL
    (PG 里 NaN 大于任何数 ⇒ `HAVING` / `ORDER BY` / `sum` 被带歪 · 2026-10-31 数据彻查:`float_ratio` 24,138 行 NaN)。
    NaN / inf / 无法转数 ⇒ None(写 NULL)."""
    import math

    if v is None:
        return None
    try:
        f = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(f) or math.isinf(f)) else f


def _iso(yyyymmdd: str | None) -> str | None:
    if not yyyymmdd or len(str(yyyymmdd)) != 8:
        return None
    s = str(yyyymmdd)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"


def _fetch_window(pro, start: date, end: date, depth: int = 0) -> list[dict]:
    """拉一个 float_date 窗口;打满 6000 上限即二分递归(自适应分段)。"""
    time.sleep(SLEEP_S)
    df = pro.share_float(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
    n = len(df)
    if n >= PAGE_LIMIT and start < end:
        mid = start + (end - start) / 2
        logger.info(f"window {start}~{end} hit cap {n}, bisect at {mid}")
        left = _fetch_window(pro, start, mid, depth + 1)
        right = _fetch_window(pro, mid + timedelta(days=1), end, depth + 1)
        return left + right
    if n >= PAGE_LIMIT:
        # 单日仍打满:接受截断并显式告警(实际单日解禁记录远低于 6000)
        logger.warning(f"single-day {start} still at cap {n} — possible truncation")
    return df.to_dict("records")


def main() -> None:
    pro = _ensure_pro()
    today = date.today()
    lo, hi = today - timedelta(days=365), today + timedelta(days=365)
    logger.info(f"backfill share_float window {lo} ~ {hi}")

    # 初始按 30 天分段,打满自动二分
    rows: list[dict] = []
    seg_start = lo
    while seg_start <= hi:
        seg_end = min(seg_start + timedelta(days=29), hi)
        rows.extend(_fetch_window(pro, seg_start, seg_end))
        seg_start = seg_end + timedelta(days=1)

    logger.info(f"fetched {len(rows)} raw rows, upserting")
    written = skipped = 0
    with db_session() as conn:
        for r in rows:
            code = str(r.get("ts_code", ""))[:6]
            fd = _iso(r.get("float_date"))
            holder = r.get("holder_name")
            if not code or not fd or holder is None:
                skipped += 1
                continue
            conn.execute(
                UPSERT_SQL,
                {
                    "code": code,
                    "float_date": fd,
                    "holder_name": str(holder),
                    "ann_date": _iso(r.get("ann_date")),
                    "float_share": _num_or_none(r.get("float_share")),
                    "float_ratio": _num_or_none(r.get("float_ratio")),
                    "share_type": r.get("share_type"),
                },
            )
            written += 1

    with db_session() as conn:
        chk = (
            conn.execute(
                "SELECT count(*) n, count(DISTINCT code) codes, min(float_date) mn,"
                " max(float_date) mx FROM share_float_unlock"
            ).fetchone()
            or {}
        )
    logger.info(f"done: upserted={written} skipped={skipped} | table now {dict(chk)}")
    print(f"RESULT upserted={written} skipped={skipped} table={dict(chk)}")


if __name__ == "__main__":
    main()
