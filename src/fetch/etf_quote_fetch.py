"""旗舰宽基 ETF 日行情 + 份额(DEC-171 批1 ④ · DEC-177 份额 · DEC-230 iFinD 单写)

⚠️ DEC-171 钦定(2026-08-01)· nt 信号 2 + market_fuse 护盘 B 用「旗舰 ETF 成交额 60d 分位」;
   DEC-177(2026-08-11)加 `fd_share` 让申赎方向可算。重大变更需用户当场拍板 · 不允许凭感觉删除
   详见 docs/redesign-2026-08/modules/design_D_datalayer.md §0/§2.5/§3.2 + BATCH1-LOG.md

## DEC-230(2026-09-17):tushare `fund_daily` / `fund_share` 下线,两件都走 iFinD,分两个写方

- **行情**:`ths_hq` 逐码(收盘 / 涨跌幅 / 成交量 / 成交额)· 2026-09-17 真调 510300 @09-16:
  成交量 968,759,702 **份** = 表内 `vol_hand` 9,687,597.02 手 × 100 · 成交额 N 元逐位相同 ·
  涨跌幅 0.59695%(tushare 两位小数 0.60)。
- **份额**(`fd_share` 列):由 `src/fetch/ifind_etf_fund.py` 写(问财基金份额 · 19:50 / 08:40)——
  与 `etf_fund_daily` 同一次调用同一口径。旧的「规模 ÷ 净值」(基础接口 · 与 tushare `fund_share` 同对齐)
  **整体晚一天**,裁判与实证见那个模块的 docstring。本文件只留两者共用的 `_FD_SHARE_FILL_SQL`。

## 顺带治掉的缺口(2026-09-17 现查)

旧逻辑按「表内该码最大日期 + 1」增量抓行情,而份额补齐会**先**插入当天行(行情四列为空)
⇒ 那一天的行情**永远不会再被抓**:510300 / 512100 / 159919 @2026-09-15 收盘、成交额全空。
⇒ 现在每次都重取最近 `_REFRESH_NATURAL_DAYS` 个自然日(幂等 upsert),缺哪天补哪天;表里没有该码行情才回填 100 天。

失败语义:单码失败不阻塞其他码(codes_failed)· 任一码失败 ⇒ `etf_quote_failed=True`(registry 软失败告警)· 没有备用源。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# ── 旗舰宽基 ETF 宇宙(design_D §3.2 护盘 B 钦定 · 写库存裸码)──
#
# 🔴 **2026-08-30 治本:这个清单此前有三份,而且互相不一致。**
#   ① 本文件 `ETF_TS_CODES` = 510300 / 510050 / 510500 / **159919**(抓取端)
#   ② `evidence_pack._NT_ETF_CODES` = 510050 / 510300 / 510500 / **512100**
#   ③ `t_plan_job._nt_context` 内联 SQL = '510050','510300','510500','**512100**'
#   ⇒ **512100(中证1000ETF)两个消费方都要,而没有任何人抓它**;
#     159919 抓了却没有任何消费方读。宽基「50/300/500/1000」四档里,**1000 那一档一直是空的**。
#
#   后果不是"少一行数据":`_nt_context` 是**做T 参数包**里的宽基 ETF 申赎方向上下文,
#   `_nt_share_delta` 是**证据包**里的同一维 —— 缺一档 + 窗口取不齐 ⇒ 两处长期返
#   「nt:fd_share 无数据(如实)」。而 DEC-177 加 `fd_share` 的**全部理由**就是治
#   「第五主体 宽基ETF 只有成交额分位 = **方向盲**」:高分位在 2026 净减持年可能正是在卖。
#   ⇒ 那一维从上线起就结构上饿着。
#
# ⇒ 收成**单一真相**(铁律 40.3 #1:能引用就不要复制),两个消费方改为引用本常量。
#   159919 保留:它是 300ETF 的深市孪生,成交额分位那一维用得上;新增 512100 补齐 1000 档。
ETF_TS_CODES: tuple[str, ...] = (
    "510300.SH",  # 沪深300ETF
    "510050.SH",  # 上证50ETF
    "510500.SH",  # 中证500ETF
    "512100.SH",  # 中证1000ETF ← 2026-08-30 补:两个消费方一直在读它,而没人抓
    "159919.SZ",  # 沪深300ETF(深)
)

#: 申赎方向那一维真正要的四只(50/300/500/1000 各一)· 消费方引用这个,别再各写一份
NT_FLAGSHIP_CODES: tuple[str, ...] = ("510050", "510300", "510500", "512100")
# 首次回填窗(自然日)· ≈68 交易日 > 60d 分位窗 · 首晚建史即可算分位
_BACKFILL_NATURAL_DAYS = 100
#: 每晚重取窗口(自然日)· 覆盖长假后首个交易日与任何一天的漏抓(幂等 upsert)
_REFRESH_NATURAL_DAYS = 15
_HQ_FIELDS = "close,changeRatio,volume,amount"


def _f(v: Any) -> float | None:
    """数值 → float · None / NaN / 解析失败 → None(不伪造 0)"""
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def to_bare_code(ts_code: str) -> str:
    """'510300.SH' → '510300'(写库存裸码 · 0103 迁移 comment 钦定)"""
    return str(ts_code).split(".", 1)[0]


def normalize_ifind_hq_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """iFinD `ths_hq` ETF 行 → etf_quote_daily 库行(纯函数)· 成交量 份 ÷ 100 = 手 · 成交额元原样 ·
    缺日期 / 缺码 / 收盘为空(停牌或未收盘)的行不出."""
    out: list[dict[str, Any]] = []
    for r in records:
        iso = str(r.get("time") or "")[:10]
        code = to_bare_code(str(r.get("thscode") or ""))
        close = _f(r.get("close"))
        if len(iso) != 10 or not code or close is None:
            continue
        vol = _f(r.get("volume"))
        out.append(
            {
                "trade_date": iso,
                "code": code,
                "close": close,
                "pct_chg": _f(r.get("changeRatio")),
                "vol_hand": vol / 100.0 if vol is not None else None,
                "amount_yuan": _f(r.get("amount")),
            }
        )
    return out


# ════════════════════ DB 层(小表 · 模块内 upsert · ON CONFLICT 幂等) ════════════════════

_UPSERT_SQL = """
INSERT INTO etf_quote_daily
    (trade_date, code, close, pct_chg, vol_hand, amount_yuan, source_vendor)
VALUES (%(trade_date)s, %(code)s, %(close)s, %(pct_chg)s, %(vol_hand)s, %(amount_yuan)s, 'ifind')
ON CONFLICT (trade_date, code) DO UPDATE SET
    close = EXCLUDED.close,
    pct_chg = EXCLUDED.pct_chg,
    vol_hand = EXCLUDED.vol_hand,
    amount_yuan = EXCLUDED.amount_yuan,
    source_vendor = 'ifind'
"""


#: 只写 `fd_share`,**不碰行情四列**(行情由 `_UPSERT_SQL` 写 · 两件各管一件)。
#: 唯一使用方 = `ifind_etf_fund.write_day`(问财份额 · DEC-230)· 新值覆盖旧值。
_FD_SHARE_FILL_SQL = """
INSERT INTO etf_quote_daily (trade_date, code, fd_share, source_vendor)
VALUES (%(trade_date)s, %(code)s, %(fd_share)s, 'ifind')
ON CONFLICT (trade_date, code) DO UPDATE SET
    fd_share = EXCLUDED.fd_share,
    source_vendor = 'ifind'
"""


def upsert_etf_quotes(rows: list[dict[str, Any]]) -> int:
    """bulk upsert · 同日重跑幂等 · 空输入返 0 不开连接"""
    if not rows:
        return 0
    written = 0
    with db_session() as conn:
        for r in rows:
            conn.execute(_UPSERT_SQL, r)
            written += 1
    return written


_SQL_HAS_QUOTES = """
SELECT DISTINCT code FROM etf_quote_daily WHERE close IS NOT NULL
"""


def _codes_with_quotes() -> set[str]:
    """表内已有行情(收盘非空)的码 —— 份额补齐插的空行情行不算(那正是旧增量逻辑跳日的根因)."""
    with db_session() as conn, conn.execute(_SQL_HAS_QUOTES) as cur:
        return {str(r["code"]) for r in cur.fetchall()}


# ════════════════════ 编排层 ════════════════════


def run_etf_quote_fetch(today: date_type | None = None) -> dict[str, Any]:
    """逐码 iFinD `ths_hq` → upsert etf_quote_daily(行情四列)

    - 码已有行情:重取最近 `_REFRESH_NATURAL_DAYS` 自然日(幂等 · 补任何一天的漏抓)
    - 码无行情:回填近 `_BACKFILL_NATURAL_DAYS` 自然日(60d 分位窗首晚即用)
    - 逐码调用(多码一次取区间会被第一个码的首个有数日截断 · 见 `ifind_eod.HQ_INDEX_RANGE_BATCH`)
    - 单码失败不阻塞其他码 · codes_failed 非空 → etf_quote_failed=True(软失败告警)
    """
    from src.fetch.ifind_http import ths_hq

    t = today or today_cn()
    have = _codes_with_quotes()
    rows_written = 0
    codes_ok: list[str] = []
    codes_failed: list[str] = []
    for ths_code in ETF_TS_CODES:
        bare = to_bare_code(ths_code)
        days = _REFRESH_NATURAL_DAYS if bare in have else _BACKFILL_NATURAL_DAYS
        start = t - timedelta(days=days)
        try:
            from src.fetch.eod_emergency import hq_or_emergency

            # 2026-10-15 夜:行情池烧穿(-4302)⇒ tushare `fund_daily`(份 / 元口径已换算 · 行带 `_source`)
            raw, _emergency = hq_or_emergency(
                lambda c=ths_code, s=start: ths_hq([c], _HQ_FIELDS, s.isoformat(), t.isoformat()),
                [ths_code],
                start.isoformat(),
                t.isoformat(),
            )
            rows = normalize_ifind_hq_rows(raw)
            rows_written += upsert_etf_quotes(rows)
            codes_ok.append(bare)
        except Exception as e:  # noqa: BLE001 · 单码隔离 · 汇总软失败告警(必 log + flag)
            logger.error(f"etf_quote_fetch · {ths_code} 拉取失败 · {type(e).__name__}: {e}")
            codes_failed.append(bare)
    result: dict[str, Any] = {
        "rows_written": rows_written,
        "codes_ok": codes_ok,
        "codes_failed": codes_failed,
    }
    if codes_failed:
        result["etf_quote_failed"] = True
    return result


def backfill_history(start: date_type, end: date_type, *, dry_run: bool = False) -> dict[str, Any]:
    """历史整段重取(`market_fuse` 护盘 B 回放要 2024-01 起)· 逐码一次区间调用 · 幂等 upsert."""
    from src.fetch.ifind_http import ths_hq

    out: dict[str, Any] = {"start": start.isoformat(), "end": end.isoformat(), "rows": {}}
    for ths_code in ETF_TS_CODES:
        rows = normalize_ifind_hq_rows(
            ths_hq([ths_code], _HQ_FIELDS, start.isoformat(), end.isoformat())
        )
        out["rows"][to_bare_code(ths_code)] = len(rows)
        if not dry_run:
            upsert_etf_quotes(rows)
    if dry_run:
        out["dry_run"] = True
    return out


@scheduled_job(
    trigger="cron",
    operation="etf_quote_fetch",
    trading_day_only=True,
    hour=19,
    minute=45,
    day_of_week="mon-fri",
)
def job_etf_quote_fetch() -> dict[str, Any]:
    """EOD 19:45 旗舰 ETF 日行情(iFinD · 份额由 19:50 `ifind_etf_fund` 写 · 20:03 chip_persona 读)

    design_D §5 job 清单钦定时刻 · <10s 预算 · 幂等可重跑。
    """
    result = run_etf_quote_fetch(today_cn())
    logger.info(
        f"etf_quote_fetch · rows={result['rows_written']} "
        f"ok={result['codes_ok']} failed={result['codes_failed']}"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    from datetime import date as _date

    ap = argparse.ArgumentParser(description="旗舰 ETF 行情历史回补(iFinD · DEC-230)")
    ap.add_argument("--start", required=True, help="YYYY-MM-DD")
    ap.add_argument("--end", default=None, help="YYYY-MM-DD(默认今天)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    end = _date.fromisoformat(a.end) if a.end else today_cn()
    print(
        json.dumps(
            backfill_history(_date.fromisoformat(a.start), end, dry_run=a.dry_run),
            ensure_ascii=False,
        )
    )
    return 0


__all__ = [
    "ETF_TS_CODES",
    "backfill_history",
    "NT_FLAGSHIP_CODES",
    "job_etf_quote_fetch",
    "normalize_ifind_hq_rows",
    "run_etf_quote_fetch",
    "to_bare_code",
    "upsert_etf_quotes",
]


if __name__ == "__main__":
    raise SystemExit(main())
