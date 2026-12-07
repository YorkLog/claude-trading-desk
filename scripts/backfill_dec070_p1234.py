"""DEC-070 P2 / P3 · 期货两表 backfill 脚本(期货基差 / 生猪供给)

原 6 表脚本(2026-05-18)。🔴 DEC-230(2026-09-17)删掉其中 4 张非期货表的免费源分支:
- `small_cap_ranking_daily`(新浪全 A spot)+ 估值样本(东财 stock_value_em):主表零读方 ·
  小盘榜工具读 `ifind_small_cap_ranking_daily`(iFinD)
- `etf_fund_daily`(东财 fund_etf_fund_daily_em):改 `src/fetch/ifind_etf_fund.py` 问财单写
- `macro_leverage_yearly`(macro_cnbs):`src/fetch/macro_leverage_edb.py` iFinD EDB 每月整段重写(逐期同值)
- `china_macro_monthly`(akshare 宏观四件):CPI / PPI / M2 / GDP 走 `src/fetch/ifind_macro_edb.py`
期货类(基差 / 生猪)按 2026-09-17 用户拍板保持原源。

用法:
    python scripts/backfill_dec070_p1234.py --sub all
    python scripts/backfill_dec070_p1234.py --sub futures_basis
"""

from __future__ import annotations

import argparse
import contextlib
import re
import sys
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import akshare as ak

# 本检出的根(原写死 `C:/trading-desk` ⇒ 工作树里跑会 import 到主检出的 src · 路 E 2026-12-03 顺手订正)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("fetch")


# ============================================================
# Helpers
# ============================================================


def _safe_float(v: Any) -> float | None:
    if v is None or str(v) == "nan":
        return None
    try:
        s = str(v).replace("%", "").replace(",", "").strip()
        if not s or s.lower() == "none":
            return None
        return float(s)
    except (TypeError, ValueError):
        return None


def _safe_int(v: Any) -> int | None:
    f = _safe_float(v)
    if f is None:
        return None
    try:
        return int(f)
    except (TypeError, ValueError):
        return None


def _safe_date(v: Any) -> date | None:
    if v is None or str(v) == "nan":
        return None
    if isinstance(v, date):
        return v
    if hasattr(v, "date") and callable(v.date):
        return v.date()
    s = str(v)[:10]
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except (TypeError, ValueError):
            continue
    # try 月份 like '2024-05'(month only · use day=1)
    try:
        return datetime.strptime(str(v)[:7] + "-01", "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


# ============================================================
# 2 · futures_basis_daily(期货基差 · ak.futures_spot_price_daily)
# ============================================================


#: 生意社现货表里不是品种的行(表头 / 交易所分组 / 无数据日)—— 与 akshare `_check_information` 自己跳过的同一张
_SPOT_NON_VARIETY = frozenset(
    {
        "商品",
        "价格",
        "上海期货交易所",
        "郑州商品交易所",
        "大连商品交易所",
        "广州期货交易所",
        "暂无数据",
    }
)


def spot_row_name(cell: Any) -> str:
    """生意社现货表一行的品种名(与 akshare 同一取法:只留汉字;没有汉字取原串)."""
    s = str(cell)
    return "".join(re.findall(r"[\u4e00-\u9fa5]", s)) or s.strip()


@contextlib.contextmanager
def tolerant_spot_varieties() -> Iterator[list[str]]:
    """生意社现货表出现 akshare 品种映射里没有的新品种 ⇒ 跳过那一行,其余品种照常解析(台账 M027 · 2026-12-03).

    🔴 根因:11-27 起生意社现货表多了「氢氧化锂」一行,akshare 1.18.57 `chinese_to_english` 的映射表里没有它 ⇒
      `ValueError: '氢氧化锂' is not in list` ⇒ 整页解析失败、重试 5 次后返空表 ⇒ `futures_basis_daily` 自 11-26 起一行没写,
      06:30 晨班每天「假成功检出 · still_stale=['futures_basis_daily']」软失败(11-30 ~ 12-03)。
    做法:解析前先把映射不上的品种行摘掉(收集名字给调用方记日志),表头类行原样交给 akshare 自己跳过;映射上的照旧。
    只在本 with 块内替换 akshare 模块里的 `_check_information`,出块即还原。
    """
    import akshare.futures.futures_basis as fb

    orig = fb._check_information
    unknown: list[str] = []

    def _check(df_data: Any, date: Any) -> Any:
        keep = []
        for idx, cell in df_data[0].items():
            name = spot_row_name(cell)
            if name in _SPOT_NON_VARIETY or name == "":
                keep.append(idx)
                continue
            try:
                fb.chinese_to_english(name)
            except ValueError:
                if name not in unknown:
                    unknown.append(name)
                continue
            keep.append(idx)
        return orig(df_data.loc[keep], date)

    fb._check_information = _check
    try:
        yield unknown
    finally:
        fb._check_information = orig


def backfill_futures_basis(days_back: int = 60) -> int:
    """ak.futures_spot_price_daily(start_day, end_day) · 多 contract 历史"""
    logger.info("backfill_futures_basis start")
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=days_back)
    upserted = 0
    fail = 0
    # 逐日扫(每日 ak return 一日 270 行)
    cur_d = start_date
    while cur_d <= end_date:
        s_str = cur_d.strftime("%Y%m%d")
        try:
            with tolerant_spot_varieties() as unknown:
                df = ak.futures_spot_price_daily(start_day=s_str, end_day=s_str)
            if unknown:
                logger.warning(
                    f"futures_spot_price_daily {s_str} · 生意社有 akshare 映射里没有的品种 ⇒ 跳过这几行:"
                    f"{'、'.join(unknown)}(其余品种照写)"
                )
        except Exception as e:
            fail += 1
            if fail <= 5:
                logger.warning(
                    f"futures_spot_price_daily {s_str} fail: {type(e).__name__}: {e!s:.80}"
                )
            cur_d += timedelta(days=1)
            continue
        if df is None or df.empty:
            cur_d += timedelta(days=1)
            continue
        with db_session() as conn:
            cur = conn.cursor()
            for _, r in df.iterrows():
                d = _safe_date(r.get("date"))
                symbol = str(r.get("near_contract") or r.get("dominant_contract") or "")
                if not d or not symbol:
                    continue
                spot = _safe_float(r.get("spot_price"))
                fut = _safe_float(r.get("near_contract_price"))
                basis = (spot - fut) if (spot is not None and fut is not None) else None
                basis_rate = (basis / spot) if (basis is not None and spot and spot != 0) else None
                row = {
                    "snapshot_date": d,
                    "symbol": symbol,
                    "variety": str(r.get("symbol") or "")[:20],
                    "spot_price": spot,
                    "futures_price": fut,
                    "basis": basis,
                    "basis_rate": basis_rate,
                }
                cur.execute(
                    """
                    INSERT INTO futures_basis_daily
                    (snapshot_date, symbol, variety, spot_price, futures_price, basis, basis_rate)
                    VALUES (%(snapshot_date)s, %(symbol)s, %(variety)s, %(spot_price)s,
                            %(futures_price)s, %(basis)s, %(basis_rate)s)
                    ON CONFLICT (snapshot_date, symbol) DO UPDATE SET
                        variety = EXCLUDED.variety,
                        spot_price = EXCLUDED.spot_price,
                        futures_price = EXCLUDED.futures_price,
                        basis = EXCLUDED.basis,
                        basis_rate = EXCLUDED.basis_rate
                    """,
                    row,
                )
                upserted += 1
        cur_d += timedelta(days=1)
    logger.info(f"futures_basis_daily done · upserted={upserted} fail={fail}")
    return upserted


# ============================================================
# 3 · hog_inventory_monthly(生猪存栏 · ak.futures_hog_supply)
# ============================================================


def backfill_hog_inventory() -> int:
    """ak.futures_hog_supply · 90 行 (date, value)
    NOTE: ak 只有 1 列 value · 简化:存到 total_inventory_10k(原值含义待 ak 文档明确)
    """
    logger.info("backfill_hog_inventory start")
    try:
        df = ak.futures_hog_supply()
    except Exception as e:
        logger.error(f"futures_hog_supply fail: {type(e).__name__}: {e!s:.150}")
        return 0
    if df is None or df.empty:
        return 0
    upserted = 0
    with db_session() as conn:
        cur = conn.cursor()
        for _, r in df.iterrows():
            d = _safe_date(r.get("date"))
            if not d:
                continue
            row = {
                "month_date": d,
                "total_inventory_10k": _safe_float(r.get("value")),
                "sow_inventory_10k": None,
                "slaughter_count_10k": None,
                "piglet_price": None,
                "source": "ak.futures_hog_supply",
            }
            cur.execute(
                """
                INSERT INTO hog_inventory_monthly
                (month_date, total_inventory_10k, sow_inventory_10k,
                 slaughter_count_10k, piglet_price, source)
                VALUES (%(month_date)s, %(total_inventory_10k)s, %(sow_inventory_10k)s,
                        %(slaughter_count_10k)s, %(piglet_price)s, %(source)s)
                ON CONFLICT (month_date) DO UPDATE SET
                    total_inventory_10k = EXCLUDED.total_inventory_10k,
                    source = EXCLUDED.source
                """,
                row,
            )
            upserted += 1
    logger.info(f"hog_inventory_monthly done · upserted={upserted}")
    return upserted


# ============================================================
# main
# ============================================================


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--sub", default="all", choices=["all", "futures_basis", "hog_inventory"])
    args = p.parse_args()

    if args.sub in ("all", "hog_inventory"):
        backfill_hog_inventory()
    if args.sub in ("all", "futures_basis"):
        backfill_futures_basis(days_back=60)


if __name__ == "__main__":
    main()
