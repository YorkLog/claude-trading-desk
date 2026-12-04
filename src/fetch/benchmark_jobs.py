"""benchmark_quotes 指数日线抓取 + EOD job(P1 学习闭环总闸 · DEC-087 · 2026-05-30 · DEC-230 起 iFinD 单源)

模块定位:
- 抓宽基 / 跨市场指数日线(alpha 基准源)→ benchmark_quotes 表 · refresh_tn_returns 算 alpha 用
- job_fetch_benchmark_quotes_eod · 每交易日 15:40(daily_quotes EOD 15:30 后 stagger)回看 10 天整段重写
- 历史整段重取:`python -m src.fetch.benchmark_jobs [--start …] [--end …]`(默认 dry-run · `--apply` 真写并删 iFinD 没有的日子)

数据源(DEC-230 · 2026-09-17 单一源):**iFinD `ths_hq` 日 K**,逐代码取(多码一次取长区间会被截断 · 见 `_hq_per_code`)。
取代:新浪指数日线 + 中证官方(932000)+ 新浪美股指数 + yfinance 恒指 + 收盘后新浪指数 spot 补当日 bar
(五条路、三种成交量量纲)。真调对账(2026-09-14 / 15):

| 代码 | iFinD | 收盘与旧表 | 成交量 |
|---|---|---|---|
| 沪深 / 中证宽基 7 只 | `000300.SH` 等 | 逐位一致(旧表只到 3 位小数)| iFinD 是**手** · ×100 与旧表(股)逐位一致 |
| 中证2000 | `932000.CSI` | 一致 | 同上 |
| 标普500 / 纳指 | `SPX.GI` / `IXIC.GI` | 一致 | ×100 后标普与旧表一致 · 纳指差约 3%(两家成交量定义不同 · 以 iFinD 为准)|
| 恒生指数 | `HSI.HK`(`HSI.HI` 报 -4210)| 一致 | 与 yfinance 定义不同 · 以 iFinD 为准 |

- 15:40 的 `ths_hq` 已含当日 A 股指数 bar(15:30 收盘写方同一接口)⇒ **不再需要 spot 补当日**;
  跨市场代码当天没有 bar 是正确状态(恒指 16:00 收、美股 21:30 开),回看 10 天窗次日自然补齐
- 成交额 `amount` iFinD 有就写(元 · 标普无成交额 ⇒ 空)

⚠️ DEC-087 钦定(2026-05-30)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-087-winrate-p1-tn-returns-closed-loop-2026-05-30.md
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


# code(表内键)→ (人读名, iFinD thscode)
# 000300 = alpha 基准(decisions.py:321 钦定单一基准)· 其余为 regime / ETF 配对 / 期指基差 / 做T 的对照面
BENCHMARK_INDICES: dict[str, tuple[str, str]] = {
    "000300": ("沪深300", "000300.SH"),
    "000905": ("中证500", "000905.SH"),
    "000852": ("中证1000", "000852.SH"),
    "000001": ("上证综指", "000001.SH"),
    "399006": ("创业板指", "399006.SZ"),
    # `pending_work#198` + `ISSUE-0818C`:ETF 相对强度 510050 配对 / IH 基差现货腿 / 做T Z5 科创50
    "000016": ("上证50", "000016.SH"),
    "000688": ("科创50", "000688.SH"),
    # DEC-128 G5:t1 轨对照基准(微盘风格)· decisions.t_alpha 主基准仍 300
    "932000": ("中证2000", "932000.CSI"),
    # `pending_work #388` / `#387`:跨市场腿(美股隔夜 → 上证次日开盘传导 · 南向 × 恒指联动)
    "^GSPC": ("标普500", "SPX.GI"),
    "^IXIC": ("纳斯达克综指", "IXIC.GI"),
    "HSI": ("恒生指数", "HSI.HK"),
}

#: 恒指(港股 16:10 北京收盘 ⇒ 15:40 那班恒缺当日 bar · 17:45 / 21:45 补跑档另核它 · 台账 M026)
HK_INDEX_CODE = "HSI"


def hk_open(day: _dt.date) -> bool | None:
    """港股这天开没开市(共用 `ifind_ah_premium.hk_traded_on` 探针 · 判不了 None)."""
    from src.fetch.ifind_ah_premium import hk_traded_on

    return hk_traded_on(day)


#: 非 A 股 code(跨市场腿)· 与 A 股宽基分开列,供读方显式排除/选取
#: 🔑 它们的交易日历与 A 股不同 —— 任何「拿 benchmark_quotes 当交易日历」的新代码
#:    必须带 `code =` 过滤,否则会把美股/港股的交易日混进 A 股日历。
CROSS_MARKET_CODES: tuple[str, ...] = ("^GSPC", "^IXIC", "HSI")

# alpha 基准 code(refresh_tn_returns 算 alpha 用 · decisions.py:321 钦定沪深300)
ALPHA_BENCHMARK_CODE = "000300"
# DEC-128 G5 · t1 轨对照基准(informational · 不改 decisions.t_alpha 主口径)
T1_CONTRAST_BENCHMARK_CODE = "932000"

#: iFinD 指数日 K 成交量是**手**(000300 09-14:149,488,418 × 100 = 旧表 N 股)
IFIND_INDEX_VOLUME_LOTS = 100
#: 全历史重取默认起点(表内最早一行 = 恒指 1986-12-31 · iFinD 各指数自有起点之前返空行,不报错)
DEFAULT_HISTORY_START = _dt.date(1986, 12, 31)


def _num(v: Any) -> float | None:
    if v is None or v == "" or v == "--":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def bars_from_hq(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`ths_hq` 行 → benchmark_quotes upsert 参数(纯函数)· 收盘缺 / ≤0 的行不收 · 不认识的 thscode 不收."""
    by_ths = {ths: (code, name) for code, (name, ths) in BENCHMARK_INDICES.items()}
    out: list[dict[str, Any]] = []
    for r in rows:
        hit = by_ths.get(str(r.get("thscode") or ""))
        close = _num(r.get("close"))
        try:
            day = _dt.date.fromisoformat(str(r.get("time") or "")[:10])
        except ValueError:
            continue
        if hit is None or close is None or close <= 0:
            continue
        vol = _num(r.get("volume"))
        out.append(
            {
                "code": hit[0],
                "name": hit[1],
                "trade_date": day,
                "open": _num(r.get("open")),
                "high": _num(r.get("high")),
                "low": _num(r.get("low")),
                "close": close,
                "volume": int(round(vol * IFIND_INDEX_VOLUME_LOTS)) if vol is not None else None,
                "amount": _num(r.get("amount")),
            }
        )
    return out


def _hq_per_code(ths_codes: list[str], start: _dt.date, end: _dt.date) -> list[dict[str, Any]]:
    """逐代码取日 K · 🔴 **不许多码一次取区间**(11 码一次取 1986 起,上证只回 2002 起 —— 时间轴跟着排第一的沪深300;
    证据与规则单一真相见 `ifind_eod.HQ_INDEX_RANGE_BATCH`)· 不认的码记 warning 跳过."""
    from src.fetch.eod_emergency import hq_or_emergency
    from src.fetch.ifind_eod import HQ_INDEX_RANGE_BATCH, call_batched
    from src.fetch.ifind_http import ths_hq

    bad: list[str] = []

    def _ifind() -> list[dict[str, Any]]:
        rows_, bad_ = call_batched(
            lambda chunk: ths_hq(
                chunk, "open,high,low,close,volume,amount", start.isoformat(), end.isoformat()
            ),
            ths_codes,
            HQ_INDEX_RANGE_BATCH,
        )
        bad.extend(bad_)
        return rows_

    # 2026-10-15 夜:行情池烧穿(-4302)⇒ tushare 日线顶上(`eod_emergency` · 行带 `_source`)
    rows, _emergency = hq_or_emergency(_ifind, ths_codes, start.isoformat(), end.isoformat())
    if bad:
        logger.warning(f"benchmark fetch · iFinD 不认的代码 {bad}")
    return rows


def fetch_benchmark_quotes(
    codes: list[str] | None = None,
    start_date: _dt.date | None = None,
    end_date: _dt.date | None = None,
) -> dict[str, int]:
    """抓指数日线 → benchmark_quotes upsert · 返回 {code: upserted_rows}

    codes: None = 全 BENCHMARK_INDICES · start/end: None = `DEFAULT_HISTORY_START` / 今天
    取数失败 ⇒ 抛(调用方按自己的语义报错 · 没有备用源 · DEC-230 原则 2)
    """
    target = codes or list(BENCHMARK_INDICES)
    result = dict.fromkeys(target, 0)
    ths = [BENCHMARK_INDICES[c][1] for c in target if c in BENCHMARK_INDICES]
    unknown = [c for c in target if c not in BENCHMARK_INDICES]
    if unknown:
        logger.warning(f"benchmark fetch · unknown code {unknown} · 跳过(不在 BENCHMARK_INDICES)")
    if not ths:
        return result
    s = start_date or DEFAULT_HISTORY_START
    e = end_date or today_cn()
    for bar in bars_from_hq(_hq_per_code(ths, s, e)):
        benchmark_quotes.upsert(**bar)
        result[bar["code"]] += 1
    logger.info(f"benchmark fetch · {s}~{e} · {result}")
    return result


@scheduled_job(
    trigger="cron",
    operation="fetch_benchmark_quotes_eod",
    trading_day_only=True,
    hour=15,
    minute=40,  # daily_quotes EOD 15:30 后 stagger 10min
    day_of_week="mon-fri",
)
def job_fetch_benchmark_quotes_eod() -> dict[str, object]:
    """每交易日 15:40 · 指数日线回看 10 天整段重写(含当日 A 股指数 bar)→ benchmark_quotes

    alpha 闭环依赖:refresh_tn_returns(16:00)算 alpha 需 benchmark_quotes 有 000300 当日 close。
    iFinD 取不到 ⇒ 返 error(软失败告警)· 次晨 06:30 回补兜底。
    """
    return run_benchmark_eod(today_cn())


def run_benchmark_eod(today: _dt.date) -> dict[str, object]:
    """指数日线回看 10 天整段重写到 `today`(含当日 A 股指数 bar)· 停机补跑按 L 调(`market_break_jobs`)."""
    try:
        res = fetch_benchmark_quotes(start_date=today - _dt.timedelta(days=10), end_date=today)
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"fetch_benchmark_quotes_eod · {type(e).__name__}: {e!s:.200}")
        return {"total": 0, "error": f"{type(e).__name__}: {e!s:.200}", "date": str(today)}
    missing_today = [
        c
        for c in BENCHMARK_INDICES
        if c not in CROSS_MARKET_CODES and benchmark_quotes.get_close(c, today) is None
    ]
    out: dict[str, object] = {"total": sum(res.values()), "detail": res, "date": str(today)}
    if missing_today:
        # A 股指数 15:40 必有当日 bar(同一接口 15:30 已供收盘行情)· 缺 = iFinD 当日未就绪 ⇒ 如实报
        out["error"] = f"A 股指数当日 bar 缺:{missing_today}(次晨回补 · 当日 alpha 滞后 1 日)"
    logger.info(f"fetch_benchmark_quotes_eod done · {out}")
    return out


@scheduled_job(
    trigger="cron",
    operation="fetch_benchmark_quotes_eod_retry",
    trading_day_only=True,
    hour="17,21",
    minute=45,
    day_of_week="mon-fri",
)
def job_fetch_benchmark_quotes_eod_retry() -> dict[str, object]:
    """15:40 那班当日 A 股指数 bar 缺时的补跑档(17:45 / 21:45 · 只在仍缺时取数 · 幂等).

    🔴 2026-10-16 实证:iFinD 行情池周配额烧穿(-4302)⇒ 15:40 走 tushare 应急口,而 tushare 指数日线收盘后一段时间才发布 ⇒
    当日 8 只 A 股指数全缺;原兜底「次晨 06:30 `morning_backfill`」只在交易日跑 ⇒ 周五缺的要等到下周一 06:30,
    周日夜链(相对强弱 · 环境档 · alpha)读不到周五指数。补跑档让当日数据当晚落库。
    🔴 2026-10-18(审计 A-4):L 日 21:45 那班落在停机窗内 ⇒ 停机政策 DEFER,P 开机后按 L 补一次(`run_benchmark_retry(L)`)。
    """
    return run_benchmark_retry(today_cn())


def run_benchmark_retry(today: _dt.date) -> dict[str, object]:
    """`today` 的 A 股指数 bar 仍缺才取数(幂等)· 定时档传今天,停机补跑传 L.

    🔴 台账 #1237(2026-11-16):不论本班取没取数,收尾都顺手补一遍读数账里「收益已填 ∧ 超额空」的格(`payoff_ledger.run_alpha_gap_repair`)——
    11-13 烧穿日主线成员账的收益在指数 bar 之前落库、超额当时算不出,之后没有任何一班回头补,周会读到的最新熟日停在 11-05。
    指数补跑档(交易日 17:45 / 21:45 与休市段补跑)是「指数到了」之后一定会再来的班,挂在这里 = 指数一到下一班就补,不等次日 16:05。
    补缺口失败只进返回体 `alpha_gap_repair.error_soft`,不让本班变软失败(取数本身没错)。
    """
    missing = [
        c
        for c in BENCHMARK_INDICES
        if c not in CROSS_MARKET_CODES and benchmark_quotes.get_close(c, today) is None
    ]
    # 🔴 台账 M026(2026-12-03):恒指当日 bar 15:40 必缺(港股 16:10 才收)· 原先只在 A 股缺时补跑 ⇒ 恒指当日值要等次日 15:40
    #   才进表,22:10 十维「恒指 当日」5 天缺 4 天。港股开市(探针判不了按开市)而恒指当日 bar 还缺 ⇒ 本班照样取一次。
    hk_missing = (
        not missing
        and benchmark_quotes.get_close(HK_INDEX_CODE, today) is None
        and hk_open(today) is not False
    )
    out: dict[str, object] = (
        {"skipped": "当日 A 股指数 bar 已齐", "date": str(today)}
        if not missing and not hk_missing
        else run_benchmark_eod(today)
    )
    if hk_missing:
        out["hk_retry"] = benchmark_quotes.get_close(HK_INDEX_CODE, today) is not None
    try:
        from src.fetch.payoff_ledger import run_alpha_gap_repair

        out["alpha_gap_repair"] = run_alpha_gap_repair(today)
    except Exception as e:  # noqa: BLE001 · 顺手补 · 不拖垮取数班
        logger.warning(f"benchmark retry · 读数账超额补缺口失败 · {type(e).__name__}: {e!s:.120}")
        out["alpha_gap_repair"] = {"error_soft": f"{type(e).__name__}: {e!s:.120}"}
    return out


_SQL_STALE = """
SELECT code, trade_date FROM benchmark_quotes
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(s)s AND %(e)s
"""


def refill_history(
    start: _dt.date, end: _dt.date, *, codes: list[str] | None = None, dry_run: bool = True
) -> dict[str, object]:
    """整段按 iFinD 重取 · 库里有而 iFinD 没有的 (code, 日) 删除(口径以 iFinD 为准 · 不留另一家的日子).

    `dry_run`(默认)只报每个 code 会写几行、会删几行,**照样取数**(行情池 · 全部代码全历史约 60 万点)。
    """
    from src.db.pool import db_session

    target = codes or list(BENCHMARK_INDICES)
    bars = bars_from_hq(_hq_per_code([BENCHMARK_INDICES[c][1] for c in target], start, end))
    keep = {(b["code"], b["trade_date"]) for b in bars}
    with db_session() as conn:
        existing = [
            (str(r["code"]), r["trade_date"])
            for r in conn.execute(_SQL_STALE, {"codes": target, "s": start, "e": end}).fetchall()
        ]
    stale = [k for k in existing if k not in keep]
    out: dict[str, object] = {
        "write": {c: sum(1 for b in bars if b["code"] == c) for c in target},
        "delete": {c: sum(1 for k in stale if k[0] == c) for c in target},
        "dry_run": dry_run,
    }
    if dry_run:
        return out
    for bar in bars:
        benchmark_quotes.upsert(**bar)
    with db_session() as conn, conn.transaction(), conn.cursor() as cur:
        cur.executemany("DELETE FROM benchmark_quotes WHERE code = %s AND trade_date = %s", stale)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="指数日线 iFinD 整段重取(DEC-230 · 默认 dry-run)")
    p.add_argument("--start", type=_dt.date.fromisoformat, default=DEFAULT_HISTORY_START)
    p.add_argument("--end", type=_dt.date.fromisoformat)
    p.add_argument("--codes", default="", help="逗号分隔 · 空 = 全部")
    p.add_argument("--apply", action="store_true", help="真写 + 删库里有而 iFinD 没有的日子")
    a = p.parse_args(argv)
    from src.fetch.ifind_http import enable_history_budget

    enable_history_budget()
    codes = [c for c in a.codes.split(",") if c] or None
    res = refill_history(a.start, a.end or today_cn(), codes=codes, dry_run=not a.apply)
    print(json.dumps(res, ensure_ascii=False, default=str))
    return 0


__all__ = [
    "ALPHA_BENCHMARK_CODE",
    "job_fetch_benchmark_quotes_eod_retry",
    "BENCHMARK_INDICES",
    "CROSS_MARKET_CODES",
    "IFIND_INDEX_VOLUME_LOTS",
    "T1_CONTRAST_BENCHMARK_CODE",
    "bars_from_hq",
    "fetch_benchmark_quotes",
    "refill_history",
    "job_fetch_benchmark_quotes_eod",
]

if __name__ == "__main__":
    raise SystemExit(main())
