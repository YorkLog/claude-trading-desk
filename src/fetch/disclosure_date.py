"""财报预约披露日历(iFinD 问财 · DEC-230)· 证据包 seg6 唯一的**未来事件**源(DEC-178)

## 它解决什么

证据包 seg6 段名叫「事件日历(**未来14天**)」,但在此之前 `earnings_due` 的三个源
(`earnings_forecast` / `earnings_express` / `financial_statements`)**全是已公告事件** ——
只回答得了「过去 7 天谁出了财报」。**下注前看不到「这票后天出半年报」。**

财报前重仓是明确风险,而系统对它是盲的 —— 这是本模块存在的唯一理由。

## DEC-230(2026-09-17):tushare `disclosure_date` 下线,改 iFinD 问财

一个报告期**一次问句拿全 A**(免费问财池 · 每天 4 次):

    「2026年中报实际披露日期 2026年中报预约披露日期」
      → 5,573 行 · 列 股票代码 / 股票简称 / 定期报告实际披露日期 / 定期报告预计披露日期 · td = 20260630

2026-09-17 与表内 tushare 三期(2025 年报 / 2026 一季报 / 2026 中报)逐只对:

- **实际披露日**:5,480/5,481 · 5,496/5,497 · 5,544/5,544 相同
- **预计披露日**:99.9% 相同 · 差异**全在已披露的票**:iFinD 披露后把预计日改成实际日,tushare 保留原预约日
  ⇒ 读方只看 `actual_date IS NULL` 的票,**不受影响**
- iFinD 更新更及时:688121 年报延期到 08-06 才出,tushare 仍停在「预约 04-30 · 未披露」
- `ann_date`(预约公告日)问财不给 ⇒ NULL(全仓无读方)· 两个日期都空的行(未排期 / 已退市)不写

## 谁写 / 谁读 / 怎么用

- 写 = 本模块 `job_disclosure_date_daily`(每日 18:10 · 含周末:预约日会被公司改)
- 读 = `evidence_pack` seg6 `earnings_due`(未来 14 天窗)
- 用 = 裁决庭知道「T+N 出财报」⇒ 仓位与止损自行裁量
       🔴 **只进信息面,不做机械闸** —— 是否回避财报是判断不是规则(同 DEC-177 纪律)

## 口径陷阱

- 问句的报告期措辞(年报 / 一季报 / 中报 / 三季报)问财认不出时会**换一个期回答** ⇒
  返回的 td 必须等于报告期,不等 = 该期记失败、不写(写进去就是把别的期的日子挂到这个期上)。
- `股票代码` 带后缀(`002998.SZ`),本表 `code` 存 **6 位裸码**,与证据包 / `daily_quotes` 同构。
  改这一条会让 seg6 **静默零命中**。
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_PERIOD_LABEL = {3: "一季报", 6: "中报", 9: "三季报", 12: "年报"}
_COL_PRE = "定期报告预计披露日期"
_COL_ACTUAL = "定期报告实际披露日期"

_INSERT = """
    INSERT INTO disclosure_date (code, end_date, pre_date, actual_date, ann_date, source_vendor)
    VALUES (%(code)s, %(end_date)s, %(pre_date)s, %(actual_date)s, NULL, 'ifind')
    ON CONFLICT (code, end_date) DO UPDATE SET
        pre_date = EXCLUDED.pre_date,
        actual_date = EXCLUDED.actual_date,
        ann_date = NULL,
        source_vendor = 'ifind'
"""

_OLD_SOURCE_SQL = """
SELECT end_date, source_vendor, count(*) AS n
FROM disclosure_date
WHERE source_vendor IS DISTINCT FROM 'ifind'
GROUP BY end_date, source_vendor
ORDER BY end_date, source_vendor
"""
_PURGE_SQL = "DELETE FROM disclosure_date WHERE source_vendor IS DISTINCT FROM 'ifind'"


def _d(v: Any) -> date_type | None:
    """问财日期是 'YYYY-MM-DD' 字符串 · None / 空串 / 非法 → None。"""
    s = str(v or "").strip()[:10]
    if len(s) != 10:
        return None
    try:
        return date_type.fromisoformat(s)
    except ValueError:
        return None


def period_query(end: date_type) -> str:
    """报告期 → 问财问句(`2026年中报实际披露日期 2026年中报预约披露日期`)。"""
    label = _PERIOD_LABEL.get(end.month)
    if label is None or end.day not in (30, 31):
        raise ValueError(f"{end} 不是季末报告期")
    head = f"{end.year}年{label}"
    return f"{head}实际披露日期 {head}预约披露日期"


def rows_for_period(end: date_type, raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """问财行 → 表行(纯函数)· 剥后缀 · 两个日期都空不出行。"""
    out: list[dict[str, Any]] = []
    for r in raw:
        code = str(r.get("股票代码") or "").split(".")[0].strip()
        pre = _d(r.get(_COL_PRE))
        actual = _d(r.get(_COL_ACTUAL))
        if not code or (pre is None and actual is None):
            continue
        out.append({"code": code, "end_date": end, "pre_date": pre, "actual_date": actual})
    return out


def current_report_periods(today: date_type) -> list[date_type]:
    """当前值得盯的报告期 —— 本年度已过的季末 + 上年年报。

    盯多个期是因为:披露季会跨期(8 月同时有半年报在披露、三季报预约在挂出)。
    """
    y = today.year
    out = [date_type(y - 1, 12, 31)]
    for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
        end = date_type(y, m, d)
        if end <= today:
            out.append(end)
    # 下一个未到的季末也要(预约日期会提前挂出)
    for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
        end = date_type(y, m, d)
        if end > today:
            out.append(end)
            break
    return out


def fetch_periods(
    periods: list[date_type],
    *,
    wc: Callable[..., tuple[list[dict[str, Any]], str | None]] | None = None,
) -> dict[str, Any]:
    """按报告期全市场拉取并 upsert · 返回统计(任一期失败 ⇒ `disclosure_failed=True` 软失败告警)。"""
    if wc is None:
        from src.fetch.ifind_http import ths_wc  # noqa: PLC0415

        wc = ths_wc
    fetched = 0
    future = 0
    failed: list[str] = []
    not_published: list[str] = []
    rows_all: list[dict[str, Any]] = []
    for end in periods:
        key = end.strftime("%Y%m%d")
        try:
            raw, td = wc(period_query(end), caller="disclosure_date")
        except Exception as e:  # noqa: BLE001 · 单期失败不拖垮其余
            logger.warning(f"disclosure_date · {key} 拉取失败 {type(e).__name__}: {e!s:.160}")
            failed.append(key)
            continue
        if td != key:
            logger.warning(f"disclosure_date · {key} 问财回答的是 {td} 期 ⇒ 不写(措辞没认出)")
            failed.append(key)
            continue
        rows = rows_for_period(end, raw)
        # DEC-238 ⑤(2026-09-24):未到的报告期问财返 0 行 = **交易所还没发预约表**(季节性 · 不是失败 · 不告警)
        if not raw and end > _today_for_receipt():
            not_published.append(key)
            continue
        fetched += len(raw)
        future += sum(1 for r in rows if r["actual_date"] is None and r["pre_date"] is not None)
        rows_all.extend(rows)

    written = 0
    if rows_all:
        with db_session() as conn, conn.cursor() as cur:
            for row in rows_all:
                cur.execute(_INSERT, row)
                written += 1
    out: dict[str, Any] = {
        "periods": [p.isoformat() for p in periods],
        "fetched": fetched,
        "written": written,
        "not_yet_disclosed": future,
    }
    if not_published:
        out["not_published_periods"] = not_published  # 季节性 · 覆盖表「性质」列据此印(DEC-238 ⑤)
    if failed:
        out["failed_periods"] = failed
        out["disclosure_failed"] = True
    logger.info(f"disclosure_date · {out}")
    return out


def _today_for_receipt() -> date_type:
    from src.core.time_utils import today_cn as _t  # noqa: PLC0415

    return _t()


def purge_old_sources(*, dry_run: bool) -> dict[str, Any]:
    """删非 iFinD 行(DEC-230 一表一源 · 多为问财宇宙外的已退市码)· 先列出要删什么(铁律 46.2)。"""
    with db_session() as conn:
        plan = [
            {
                "end_date": r["end_date"].isoformat(),
                "source_vendor": r["source_vendor"],
                "n": r["n"],
            }
            for r in conn.execute(_OLD_SOURCE_SQL).fetchall()
        ]
        deleted = 0
        if plan and not dry_run:
            deleted = conn.execute(_PURGE_SQL).rowcount
            conn.commit()
    logger.info(
        f"disclosure_date · purge_old · plan={plan} · deleted={deleted} · dry_run={dry_run}"
    )
    return {"plan": plan, "deleted": deleted, "dry_run": dry_run}


@scheduled_job(
    trigger="cron",
    operation="disclosure_date_daily",
    trading_day_only=False,  # 预约日会被公司临时改,周末也要跟
    hour=18,
    minute=10,
)
def job_disclosure_date_daily() -> dict[str, Any]:
    """每日 18:10 · 刷新财报预约披露日历(DEC-178 · DEC-230 iFinD 问财)。

    低频源(报告期切换时才大变),但**预约日会被公司改**,所以日更而非季更 ——
    改期而没跟上,等于给裁决庭一个错的「后天出财报」。
    """
    return fetch_periods(current_report_periods(today_cn()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="财报预约披露日历(iFinD 问财)")
    ap.add_argument(
        "--purge-old", action="store_true", help="删非 iFinD 行(先跑一次本命令不带参数)"
    )
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.purge_old:
        print(purge_old_sources(dry_run=a.dry_run))
    else:
        print(job_disclosure_date_daily())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "current_report_periods",
    "fetch_periods",
    "job_disclosure_date_daily",
    "period_query",
    "purge_old_sources",
    "rows_for_period",
]
