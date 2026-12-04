"""v6 组A · 财报数据前置回补(2026-08-27 拍板 #4 · AUDIT §2 五项数据前置)

1. deducted_net_profit(扣非净利)回补 2025Q1-Q3 —— 现库 2025Q4 起才有,
   扣非 TTM(deduct_valuation 旗输入)需要连续 4 季截面。
   源:tushare fina_indicator_vip.profit_dedt(元 → ÷1e4 万元,与库内口径一致,
   600276 2025Q4 库内 741340.56 万 = tushare 7.41e9 元 已核)。
2. inventory / contract_liabilities / capital_reserve 回补 2025Q1-2026Q2(6 期)——
   0163 新列。OCF 三角旗扩张豁免判据(营收+30 个百分点 ∧ 存货合同负债同增)需要
   同比对照期,故回补到 2025Q1。源:balancesheet_vip.inventories/contract_liab/cap_rese。

只 UPDATE 已有 (code, report_period) 行(PK)——不存在的行缺其余列,不 INSERT。
tushare vip 同票多版本行按 ts_code 去重 keep='last'(最新披露)。幂等可重跑。

用法:uv run python scripts/backfill_financials_v6.py
"""

from __future__ import annotations

import sys
import time

sys.path.insert(0, ".")

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.tushare_supplement import _ensure_pro  # noqa: E402

logger = get_logger("fetch")

PERIOD_MAP = {
    "20250331": "2025Q1",
    "20250630": "2025Q2",
    "20250930": "2025Q3",
    "20251231": "2025Q4",
    "20260331": "2026Q1",
    "20260630": "2026Q2",
}


def _yuan_to_wan(v) -> float | None:
    try:
        if v is None or v != v:  # NaN
            return None
        return round(float(v) / 1e4, 2)
    except (TypeError, ValueError):
        return None


def backfill_dedt(pro) -> None:
    for ts_period in ("20250331", "20250630", "20250930"):
        rp = PERIOD_MAP[ts_period]
        df = pro.fina_indicator_vip(period=ts_period, fields="ts_code,end_date,profit_dedt")
        df = df.drop_duplicates("ts_code", keep="last")
        rows = [
            (_yuan_to_wan(r.profit_dedt), str(r.ts_code)[:6], rp)
            for r in df.itertuples()
            if _yuan_to_wan(r.profit_dedt) is not None
        ]
        with db_session() as conn:
            cur = conn.cursor()
            cur.executemany(
                "UPDATE financial_statements SET deducted_net_profit=%s"
                " WHERE code=%s AND report_period=%s AND deducted_net_profit IS NULL",
                rows,
            )
        logger.info(f"dedt {rp}: {len(rows)} candidates")
        time.sleep(0.3)


def backfill_balance(pro) -> None:
    for ts_period, rp in PERIOD_MAP.items():
        df = pro.balancesheet_vip(
            period=ts_period,
            fields="ts_code,end_date,inventories,contract_liab,cap_rese",
        )
        df = df.drop_duplicates("ts_code", keep="last")
        rows = [
            (
                _yuan_to_wan(r.inventories),
                _yuan_to_wan(r.contract_liab),
                _yuan_to_wan(r.cap_rese),
                str(r.ts_code)[:6],
                rp,
            )
            for r in df.itertuples()
        ]
        with db_session() as conn:
            cur = conn.cursor()
            cur.executemany(
                "UPDATE financial_statements SET inventory=%s,"
                " contract_liabilities=%s, capital_reserve=%s"
                " WHERE code=%s AND report_period=%s",
                rows,
            )
        logger.info(f"balance {rp}: {len(rows)} rows pushed")
        time.sleep(0.3)


def main() -> None:
    pro = _ensure_pro()
    backfill_dedt(pro)
    backfill_balance(pro)
    with db_session() as conn:
        chk = conn.execute(
            "SELECT report_period, count(deducted_net_profit) dnp,"
            " count(inventory) inv, count(contract_liabilities) cl,"
            " count(capital_reserve) cr FROM financial_statements"
            " WHERE report_period >= '2025Q1' GROUP BY 1 ORDER BY 1"
        ).fetchall()
    for row in chk:
        print("RESULT", dict(row))


if __name__ == "__main__":
    main()
