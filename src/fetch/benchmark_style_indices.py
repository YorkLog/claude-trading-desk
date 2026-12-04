"""风格 / 规模指数日线(tushare `index_daily` → `benchmark_quotes` · DEC-321 · 2026-10-31 · 零 iFinD)

## 它回答什么(市场逻辑一句话)

「钱在往大盘还是小盘、成长还是价值、北交所还是 A500 迁」—— 规模风格(深证成指 399001 / 国证 2000 399303 / 北证 50 899050 / 中证 A500 000510)
与成长 / 价值风格(国证成长 399370 / 国证价值 399371)的**指数日线**,让风格轮动有现成的、与个股同日历的对照面;
此前 `benchmark_quotes` 只有 11 码(宽基 + 中证 2000 + 跨市场),没有风格 / 规模对照(审计 T4 · 「风格规模指数没接」)。

## 谁读 · 怎么读(用户10-31(略))

研判场「钱往哪迁」(证据包方向页环节谱下面一行 `style_rotation_lines` · 对象是**风格面**不是个股 · 铁律 51):
小盘 vs 大盘 · 成长 vs 价值 · 北证 50 vs 中证 A500 的 5 / 20 日相对收益,只印读数;MCP `query_benchmark_quotes` 可按 code 现查。

## 不能判什么

相对收益说的是钱相对偏向哪边,不说市场整体涨跌,也不说某只票该不该买 ⇒ **不进任何规则 / 闸 / 排序键**,不拿它改阈值;
指数涨跌含权重股影响,不等于全市场等权(赚钱效应看涨跌家数与环境档)。依据是逻辑(风格面相对强弱),没有用回测定它。

## 口径

- 表内 code = 6 位裸码(与现有 11 码一致);`volume` = tushare `vol`(手)× 100 = 股(与 iFinD 指数 volume 同单位 · `benchmark_jobs.IFIND_INDEX_VOLUME_LOTS`);
  `amount` = tushare 千元 × 1000 = 元(iFinD amount 单位)。
- 数据源只有 tushare(`index_daily` · 15000 积分档 · 2015 起均有数)· 表无 `source_vendor` 列,新六码的口径即本模块头所写,不与 iFinD 序列混。
- 日更:每交易日 19:50 回看 10 天整段重写(幂等 upsert);历史:`python -m src.fetch.benchmark_style_indices --start 2015-01-01`(`--dry-run` 只取数)。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db import benchmark_quotes
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 表内 code → (人读名, tushare ts_code)
STYLE_INDICES: dict[str, tuple[str, str]] = {
    "399001": ("深证成指", "399001.SZ"),
    "399303": ("国证2000", "399303.SZ"),
    "899050": ("北证50", "899050.BJ"),
    "000510": ("中证A500", "000510.SH"),
    "399370": ("国证成长", "399370.SZ"),
    "399371": ("国证价值", "399371.SZ"),
}
#: 偏离值的分类指数(派工单 E1 · DEC-341 · 控线证据单 `src/fetch/reg_line.py`):深交所《交易规则》「收盘价涨跌幅偏离值 =
#: 单只证券涨跌幅 − 对应分类指数涨跌幅」· 深市主板 → 深证 A 指 399107 · 创业板 → 创业板综 399102(不是深证成指 / 创业板指)·
#: 同一个作业同一个源(tushare · 零 iFinD)一起取;回补:`--start <日> --codes 399107 399102`
CLASS_INDICES: dict[str, tuple[str, str]] = {
    "399107": ("深证A指", "399107.SZ"),
    "399102": ("创业板综", "399102.SZ"),
}
ALL_INDICES: dict[str, tuple[str, str]] = {**STYLE_INDICES, **CLASS_INDICES}
#: 日更回看天数(自然日)
DAILY_LOOKBACK_DAYS = 10
#: tushare `index_daily` 单次上限 8000 行 ≈ 32 年 ⇒ 单码一次取全史够用
HISTORY_START = _dt.date(2015, 1, 1)


#: 风格面对照(人读名, 进攻侧 code, 对照侧 code)· 000300 / 000510 也在 `benchmark_quotes`
STYLE_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("小盘 vs 大盘", "399303", "000300"),
    ("成长 vs 价值", "399370", "399371"),
    ("北证50 vs A500", "899050", "000510"),
)
#: 相对收益窗口(交易日)
ROTATION_WINDOWS: tuple[int, ...] = (5, 20)

_SQL_ROTATION_CLOSES = """
SELECT code, trade_date, close::float8 AS c FROM benchmark_quotes
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - 60
  AND close IS NOT NULL
"""


def relative_return_pp(a: dict[Any, float], b: dict[Any, float], n: int) -> float | None:
    """两条收盘序列({日: 收盘})在共同交易日上的近 n 日相对收益(百分点 · 纯函数 · 共同日不够 ⇒ None)."""
    days = sorted(set(a) & set(b), reverse=True)
    if len(days) <= n or not a[days[n]] or not b[days[n]]:
        return None
    return round((a[days[0]] / a[days[n]] - b[days[0]] / b[days[n]]) * 100.0, 2)


def style_rotation_text(closes: dict[str, dict[Any, float]]) -> str:
    """风格面一句(纯函数 · 缺数的那一对写「缺」不省略 · 没读到 ≠ 没差别)."""
    cells = []
    for name, x, y in STYLE_PAIRS:
        vals = [
            relative_return_pp(closes.get(x, {}), closes.get(y, {}), w) for w in ROTATION_WINDOWS
        ]
        txt = " / ".join(
            f"{w}日 {v:+.2f}pp" if v is not None else f"{w}日 缺"
            for w, v in zip(ROTATION_WINDOWS, vals, strict=True)
        )
        cells.append(f"{name} {txt}")
    return " · ".join(cells)


def style_rotation_lines(conn: Any, d: _dt.date) -> list[str]:
    """证据包方向页「钱往哪迁」的风格面读数(一行 · 只印 · 不是闸)."""
    codes = sorted({c for _n, x, y in STYLE_PAIRS for c in (x, y)})
    rows = conn.execute(_SQL_ROTATION_CLOSES, {"codes": codes, "d": d}).fetchall()
    closes: dict[str, dict[Any, float]] = {}
    for r in rows:
        closes.setdefault(str(r["code"]), {})[r["trade_date"]] = float(r["c"])
    return [
        f"- 风格面(指数相对收益 · 只说钱相对偏哪边,不判个股 · 不是闸):{style_rotation_text(closes)}",
    ]


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def bars_from_index_daily(code: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """tushare `index_daily` 行 → `benchmark_quotes.upsert` 参数(纯函数)· 收盘缺 / ≤0 / 日期坏的行不收."""
    name = ALL_INDICES[code][0]
    out: list[dict[str, Any]] = []
    for r in records:
        td = str(r.get("trade_date") or "")
        close = _num(r.get("close"))
        if len(td) != 8 or not td.isdigit() or close is None or close <= 0:
            continue
        vol, amt = _num(r.get("vol")), _num(r.get("amount"))
        out.append(
            {
                "code": code,
                "name": name,
                "trade_date": _dt.date(int(td[:4]), int(td[4:6]), int(td[6:])),
                "open": _num(r.get("open")),
                "high": _num(r.get("high")),
                "low": _num(r.get("low")),
                "close": close,
                "volume": int(round(vol * 100)) if vol is not None else None,
                "amount": round(amt * 1000, 2) if amt is not None else None,
            }
        )
    return out


def fetch_style_indices(
    start: _dt.date, end: _dt.date, *, codes: list[str] | None = None, dry_run: bool = False
) -> dict[str, Any]:
    """逐码取日线并 upsert · 单码失败隔离(记 error 不拖其余)· 返 {code: {rows, error}}."""
    from src.fetch.tushare_supplement import _ensure_pro

    pro = _ensure_pro()
    out: dict[str, Any] = {}
    for code in codes or list(ALL_INDICES):
        ts_code = ALL_INDICES[code][1]
        try:
            df = pro.index_daily(
                ts_code=ts_code,
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
            )
            bars = bars_from_index_daily(
                code, df.to_dict("records") if df is not None and len(df) else []
            )
            if bars and not dry_run:
                for b in (
                    bars
                ):  # `upsert` 自带 @transactional(自动注入 conn · 与 benchmark_jobs 同一调法)
                    benchmark_quotes.upsert(**b)
            out[code] = {
                "rows": len(bars),
                "latest": str(max((b["trade_date"] for b in bars), default=None)),
            }
        except Exception as e:  # noqa: BLE001 · 单码隔离
            out[code] = {"rows": 0, "error": f"{type(e).__name__}: {e!s:.120}"}
            logger.warning(
                f"benchmark_style_indices · {code} 失败 · {type(e).__name__}: {e!s:.120}"
            )
    return out


@scheduled_job(
    trigger="cron",
    operation="benchmark_style_indices_eod",
    trading_day_only=True,
    hour=19,
    minute=50,
    day_of_week="mon-fri",
)
def job_benchmark_style_indices_eod() -> dict[str, Any]:
    """每交易日 19:50 · 风格 / 规模六指数 + 偏离值分类指数两只日线(tushare · 回看 10 天整段重写 · 单码失败进 `error` 键 ⇒ 软失败告警)."""
    today = today_cn()
    res = fetch_style_indices(today - _dt.timedelta(days=DAILY_LOOKBACK_DAYS), today)
    failed = {c: r["error"] for c, r in res.items() if r.get("error")}
    # 当日 bar 缺 ≠ 失败:`index_daily` 常在 17:00 后才齐;19:50 仍缺才算(与 A 股指数同口径)
    missing_today = [
        c for c, r in res.items() if not r.get("error") and r.get("latest") != str(today)
    ]
    out: dict[str, Any] = {"date": str(today), "codes": res}
    if failed or missing_today:
        out["error"] = f"失败 {failed} · 当日 bar 缺 {missing_today}"
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="风格 / 规模指数日线历史(tushare index_daily · DEC-321)"
    )
    ap.add_argument("--start", type=_dt.date.fromisoformat, default=HISTORY_START)
    ap.add_argument("--end", type=_dt.date.fromisoformat, default=None)
    ap.add_argument("--dry-run", action="store_true", help="只取数不写库")
    ap.add_argument(
        "--codes", nargs="*", default=None, help="只取这几只(缺省 = 全部 · 例 399107 399102)"
    )
    a = ap.parse_args(argv)
    res = fetch_style_indices(a.start, a.end or today_cn(), codes=a.codes, dry_run=a.dry_run)
    print(json.dumps(res, ensure_ascii=False))
    return 1 if any(r.get("error") for r in res.values()) else 0


__all__ = [
    "STYLE_PAIRS",
    "relative_return_pp",
    "style_rotation_lines",
    "style_rotation_text",
    "STYLE_INDICES",
    "CLASS_INDICES",
    "ALL_INDICES",
    "bars_from_index_daily",
    "fetch_style_indices",
    "job_benchmark_style_indices_eod",
]


if __name__ == "__main__":
    raise SystemExit(main())
