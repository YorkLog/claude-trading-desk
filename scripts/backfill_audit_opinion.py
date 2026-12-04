"""v6 组A · 审计意见回补(红旗 hard② · tushare fina_audit 逐票拉)

fina_audit 权限限制:必须传 ts_code(单票),全市场按 period 拉被拒(2026-08-27 实测)。
⇒ 逐票拉未退市全 A 最近一个年报期(20251231),~0.12s/票 + 限速 ≈ 25-35 分钟。

两段式:先全部拉到 scratchpad JSONL(断点续拉),表 0166 落地后 --load 导入。
覆盖 <3000 期间红旗 job 用 ST 代理(详 0166 docstring),导入后自动切真值。

用法:
  uv run python scripts/backfill_audit_opinion.py          # 拉数(断点续拉)
  uv run python scripts/backfill_audit_opinion.py --load   # 导入 PG(需 0166 已跑)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, ".")

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.tushare_supplement import _ensure_pro  # noqa: E402

logger = get_logger("fetch")

PERIOD = "20251231"
OUT = Path(
    r"C:\Users\you\AppData\Local\Temp\claude\C--trading-desk"
    r"\dafe0a1a-5fc0-43f3-b1da-af5659b7e1df\scratchpad\audit_opinion_20251231.jsonl"
)
SLEEP_S = 0.13  # 500 次/分钟限速下的保守间隔


def _ts_code(code: str, market: str | None) -> str:
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    if code.startswith(("8", "4")):
        return f"{code}.BJ"
    return f"{code}.SZ"


def fetch() -> None:
    pro = _ensure_pro()
    done: set[str] = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8") as f:
            for line in f:
                try:
                    done.add(json.loads(line)["code"])
                except (KeyError, json.JSONDecodeError):
                    continue
    with db_session() as conn:
        rows = conn.execute(
            "SELECT code, market FROM stocks WHERE delist_date IS NULL ORDER BY code"
        ).fetchall()
    todo = [(r["code"], r["market"]) for r in rows if r["code"] not in done]
    logger.info(f"audit_opinion fetch: {len(done)} done, {len(todo)} todo")
    with open(OUT, "a", encoding="utf-8") as f:
        for i, (code, market) in enumerate(todo):
            time.sleep(SLEEP_S)
            try:
                df = pro.fina_audit(
                    ts_code=_ts_code(code, market),
                    period=PERIOD,
                    fields="ts_code,end_date,audit_result,audit_sign_date,audit_agency",
                )
            except Exception as e:  # noqa: BLE001 · 单票失败记 error 续拉,不中断全量
                f.write(json.dumps({"code": code, "error": str(e)[:100]}) + "\n")
                continue
            rec = {"code": code, "rows": df.to_dict("records") if len(df) else []}
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            if i % 500 == 0:
                f.flush()
                logger.info(f"audit_opinion fetch progress {i}/{len(todo)}")
    print(f"RESULT fetch done, file={OUT}")


def load() -> None:
    n = 0
    with db_session() as conn, open(OUT, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            for r in rec.get("rows", []):
                sign = str(r.get("audit_sign_date") or "")
                sign_iso = f"{sign[:4]}-{sign[4:6]}-{sign[6:8]}" if len(sign) == 8 else None
                conn.execute(
                    "INSERT INTO audit_opinion_annual"
                    " (code, report_period, audit_result, audit_sign_date, audit_agency)"
                    " VALUES (%s,%s,%s,%s,%s)"
                    " ON CONFLICT (code, report_period) DO UPDATE SET"
                    " audit_result=EXCLUDED.audit_result,"
                    " audit_sign_date=EXCLUDED.audit_sign_date,"
                    " audit_agency=EXCLUDED.audit_agency",
                    (rec["code"], PERIOD, r.get("audit_result"), sign_iso, r.get("audit_agency")),
                )
                n += 1
    with db_session() as conn:
        chk = conn.execute(
            "SELECT count(*) n, count(DISTINCT code) codes FROM audit_opinion_annual"
        ).fetchone()
    print(f"RESULT loaded={n} table={dict(chk) if chk else {}}")


if __name__ == "__main__":
    if "--load" in sys.argv:
        load()
    else:
        fetch()
