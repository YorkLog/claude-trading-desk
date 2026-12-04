"""DEC-176 §6 · 日内 K 线归档(0-LLM · 前向积累 · 做T 校准的唯一可能前提)

⚠️ DEC-176 钦定(2026-08-11 ·用户当场拍板)· 重大变更需当场拍板
详见 docs/decisions/DEC-176-t-direction-reversal-2026-08-11.md §6

## 为什么存在

做T 的期望值有一半住在**日内路径顺序**里(当日最高价与最低价谁先出现)。
`daily_quotes` 只有 OHLC 四个数,求不出顺序 ⇒ 2026-08-11 的实证只能给出
「触发价成交 + 收盘平掉另一腿」这个**路径无关下界**:
倒T 悲观界 −30bp / 乐观界 +190bp,**225bp 的灰区比任何信号都大**。

🔴 **原注释「过去两年不可回补」= 错(2026-08-11 当日订正)**:那是**免费源**的能力
(`get_stock_intraday` 走 AKShare/东财:2026-07-13 ✅ / 2026-02-10 ❌ ≈ 只服务 1~3 个月),
而系统有**正式版付费 tushare**。真测 `pro.stk_mins(freq='1min')` 取到 2025-03-14 **241 行**
(17 个月前 · 东财对该日返空)⇒ **历史可回补**。

⇒ 本 job 的定位随之改变(**但仍然该留**):
  - 不再是「唯一来源」,而是**可执行面的当日增量**(决策路径 · 不受回补配额闸约束)
  - 历史回补是**另一件事**,不在本模块职责内 → `src/fetch/intraday_bars_backfill.py`

🔴 **DEC-230(2026-09-17)取数源 = iFinD `ths_ds` 单源 1min**(原 `get_fallback()` 源竞赛
em/sina/mootdx 链与 1min→5min 降级链删除)。`ths_ds` 原生只出 1min,5min 是同一次取数本地聚合 ——
单源下「1min 取空再试 5min」只是把同一个失败请求发两遍,不是降级。

🔴 **限频数字订正(2026-08-11 · 本 docstring 原写「付费 tushare `stk_mins` 限 1 次/分钟」= 错)**:
  实测是 **1 次/小时**(20+ 分钟窗口内 12 次调用全被拒,错误串原文「频率超限(1次/小时)」)。
  差 60 倍 ⇒ 原本据此估算的「回补几天能完成」也跟着错(真实 1 票 1 年需 8 小时)。
  **回补的正解是 iFinD `ths_ds`**:单次跨 240 交易日返 57,840 行 / 3.0 秒 · 无 per-call 限 ·
  可回溯整 1 年 ⇒ 观察面 244 只票的 1 年历史约 28 分钟跑完(已由 16:40 gapfill job 增量维护)。
  ⚠️ 元教训:**限频读数要连续调用才看得到真实约束** —— 单次探针撞到的可能是分钟级限流器,
  不是真正的瓶颈(本轮 `report_rc` 上同样踩了一次:先读到 1/分钟,真实是 10/小时)。

## 范围(采集面 = `target_codes` · 2026-11-06 现查订正)

原写「刻意小 · 只存持仓 ∪ armed 腿 · 约 3~20 只」已过期:ISSUE-0815Z(2026-08-19)并上 active 候选池、DEC-303 S2(2026-10-23)
并上当天进过 5 分钟读数池的票 ⇒ 现在是**观察面**(11-04 / 05 / 06 = 711 / 718 / 669 只 · PG `intraday_bars_daily` 现查 @2026-11-06)。
🔴 W2a(2026-11-23 · DEC-338):armed 腿退出采集面(夜里武装的买入腿随买单机器退)、改并当天的盯盘面(`line_member_tick` 全天)。
真宇宙以 `target_codes` 的 SQL 为准(本段不再写只数)。⚠️ 扩到全 A(约 5,500 只)仍是 2026-08-11 明确**未选**的选项。

## 供数源与烧穿日(2026-11-06 · 审计 B4 / B5)

每行 `source` 照 bar 自带的供数源写(`ifind` / 烧穿日腾讯 3 秒窗聚合 `tx_tick_emergency` · `ifind_adapter.ds_rows_to_bars`),
**不在这里写死**(11-06 曾把 669 只腾讯聚合分钟线全标成 ifind)。烧穿日**北交所没有应急源**(腾讯不覆盖)⇒ 返回值 `bj_missing`
逐只列出、日志一行「缺北交所 N 只(腾讯不覆盖)」· 18:20 日报【烧穿日应急源】段照表现查再印一遍(`ops_digest.read_bars_emergency_coverage` · `_emergency_coverage_lines`)。

## 红线自证

红线 7/8:0 LLM 0 Claude API · 纯规则取数写库(CLAUDE.md「纯规则 0-LLM 本地 job 不属无头 LLM」)。
红线 1:复用 `ifind_adapter.get_ifind()`,不新增依赖。
红线 9:不做时段静默 —— 非交易日由 `trading_day_only=True` 跳过,那是日历不是静默。
"""

from __future__ import annotations

import time
from datetime import date as date_type
from datetime import datetime
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.fetch.instrument_kind import resolve_kind
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: iFinD `ths_ds` 原生粒度(与 16:40 回补 `intraday_bars_backfill.GRANULARITY` 同一口径)
GRANULARITY = "1min"

#: 🔴 `instrument_kind` 是**必填**(0155)· 不给默认值是刻意的:
#:   给了默认就等于「忘了传 = 悄悄变成个股」,而那正是这一列要治的病。
#:   DB 层还有 CHECK `ck_ibd_kind_code_domain` 兜底(码域与类型必须自洽)。
_INSERT = """
    INSERT INTO intraday_bars_daily
        (code, trade_date, granularity, bar_time, open, high, low, close, volume, amount,
         source, instrument_kind)
    VALUES (%(code)s, %(trade_date)s, %(granularity)s, %(bar_time)s,
            %(open)s, %(high)s, %(low)s, %(close)s, %(volume)s, %(amount)s,
            %(source)s, %(instrument_kind)s)
    ON CONFLICT (code, trade_date, granularity, bar_time) DO UPDATE SET
        open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
        close = EXCLUDED.close, volume = EXCLUDED.volume, amount = EXCLUDED.amount,
        source = EXCLUDED.source, instrument_kind = EXCLUDED.instrument_kind
"""


#: 采集面 SQL(W2a 组 5 · W0-SPEC §1.4 末条):持仓 ∪ 候选池 ∪ 当天**盯盘面**(`line_member_tick` 全天每一拍的票并起来)∪
#: 当天进过 5 分钟读数池的票 —— 原先的 `trigger_ledger` armed 腿(含夜里武装的买入腿)随买单机器退,不再进。
TARGET_CODES_SQL = """
    SELECT DISTINCT code FROM (
        SELECT code FROM holdings WHERE closed_at IS NULL
        UNION
        SELECT code FROM candidate_pool WHERE removed_at IS NULL
        UNION
        SELECT code FROM line_member_tick WHERE trade_date = %(d)s
        UNION
        SELECT code FROM intraday_readings_5min WHERE trade_date = %(d)s
    ) u
    ORDER BY code
"""


def target_codes(day: date_type | None = None, *, conn: Any = None) -> list[str]:
    """采集面 = active 持仓 ∪ active 候选池 ∪ **当天的盯盘面**(成员表全天)∪ 当天进过 5 分钟读数池的票 ∪ 线 ETF(去重排序 · 纯 SQL).

    🔴 W2a 组 5(2026-11-23 · W0-SPEC §1.4 末条):原采集面含 `trigger_ledger` armed 腿(夜里武装的买入腿)与读数表 ——
    买单机器一退,采集面会跟着缩 ⇒ 改成盯盘面(当下最强线成员 ∪ 持仓线 ∪ 点名 · 每拍随成员表 · 全天并起来)∪ 候选池 ∪ 线 ETF ∪ 持仓;
    读数表的票(含点火桶)照并,只多不少。持仓的卖出腿票本就在持仓里。

    🔴 DEC-303 S2(2026-10-23):1 分钟线池对齐读数池(10-23 机器人线 301502 / 605488 / 600192 不在候选池 ⇒ 当天没有分钟线)。
    🔴 ISSUE-0815Z 治本(2026-08-19):并上候选池(池 = 机器盯盘的宇宙,盯盘的票就该有分钟线)。
    🔴 2026-11-09(作战台设计 §E② · C6 Q4):并上**宽线 ETF 映射表**(宽基脉搏的线 ETF 要 20 日同时段基线)。
    ⚠️ 取数走 iFinD `ths_ds`(行情池 · 与基础池独立)。`conn` 给了就在它上面读(测试 / 回放),不给自己取一条。
    """
    params = {"d": day or today_cn()}
    if conn is not None:
        with conn.cursor() as cur:
            cur.execute(TARGET_CODES_SQL, params)
            got = {str(r[0] if not isinstance(r, dict) else r["code"]) for r in cur.fetchall()}
    else:
        with db_session() as c, c.cursor() as cur:
            cur.execute(TARGET_CODES_SQL, params)
            got = {str(r[0] if not isinstance(r, dict) else r["code"]) for r in cur.fetchall()}
    return sorted(got | set(line_etf_codes()))


def line_etf_codes() -> list[str]:
    """宽线 ETF 映射表里的码(读失败 ⇒ [] · 只少这一段 · 不拖归档)."""
    try:
        from src.core.etf_line_map import etf_map

        return sorted(etf_map())
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"intraday_bars_archive · 宽线 ETF 映射表读不到 · {type(e).__name__}: {e!s:.80}"
        )
        return []


def _bar_time(dt_str: str) -> str | None:
    """'YYYY-MM-DD HH:MM[:SS]' → 'HH:MM:SS' · 解析不了返 None(该行丢弃并计数,不抛)."""
    s = str(dt_str or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).time().isoformat()
        except ValueError:
            continue
    return None


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def archive_one(code: str, day: date_type) -> dict[str, Any]:
    """单股取数 + 写库 · 返 {code, granularity, rows, skipped, error} · **不抛**(单股隔离)."""
    from src.fetch.ifind_adapter import get_ifind

    used = GRANULARITY
    try:
        rows = [dict(r) for r in get_ifind().fetch_intraday(code, day, GRANULARITY)]
    except Exception as e:  # noqa: BLE001 · 单股隔离 · 失败进返回值(汇总层列 failed_codes)
        err = f"{type(e).__name__}: {e!s:.100}"
        return {"code": code, "granularity": None, "rows": 0, "skipped": 0, "error": err}
    if not rows:
        return {"code": code, "granularity": None, "rows": 0, "skipped": 0, "error": None}

    kind = resolve_kind(code)
    payload: list[dict[str, Any]] = []
    skipped = 0
    for r in rows:
        bt = _bar_time(str(r.get("datetime") or ""))
        o, h, low_, c = (_num(r.get(k)) for k in ("open", "high", "low", "close"))
        if bt is None or None in (o, h, low_, c):
            skipped += 1  # 缺关键字段的行丢弃并计数(no silent caps · 上报统计)
            continue
        vol = _num(r.get("volume"))
        src = str(r.get("source") or "ifind")
        payload.append(
            {
                "code": code,
                "trade_date": day,
                "granularity": used,
                "bar_time": bt,
                "open": o,
                "high": h,
                "low": low_,
                "close": c,
                "volume": int(vol) if vol is not None else None,
                "amount": _num(r.get("amount")),
                "source": src,  # 实际供数源(B4)· 烧穿日 = tx_tick_emergency
                # 取数面 = 持仓 ∪ armed 腿 ⇒ **一批码里可能混着几种**(用户持了 ETF 就会混进来)
                # ⇒ 这里必须查名单解析,不能写死 'stock'(0155 · instrument_kind.py)
                "instrument_kind": kind,
            }
        )
    if not payload:
        return {"code": code, "granularity": used, "rows": 0, "skipped": skipped, "error": None}
    with db_session() as conn, conn.cursor() as cur:
        cur.executemany(_INSERT, payload)
    return {
        "code": code,
        "granularity": used,
        "rows": len(payload),
        "skipped": skipped,
        "error": None,
    }


RETRY_PAUSE_SEC = 5.0
#: 近几个交易日的「中间洞」回补窗口(交易日数 · 不含今天)
HOLE_LOOKBACK_TD = 5
#: 单轮最多补几个(票, 日)洞 · 防异常日(整班取空)一次把行情池打满
HOLE_BATCH = 60

_HOLES_SQL = """
    SELECT c.code, d.day AS trade_date
    FROM unnest(%(codes)s::text[]) AS c(code)
    CROSS JOIN unnest(%(days)s::date[]) AS d(day)
    WHERE EXISTS (
            SELECT 1 FROM intraday_bars_daily b
            WHERE b.code = c.code AND b.granularity = %(gran)s AND b.trade_date < d.day)
      AND NOT EXISTS (
            SELECT 1 FROM intraday_bars_daily b
            WHERE b.code = c.code AND b.trade_date = d.day AND b.granularity = %(gran)s)
      AND NOT EXISTS (
            SELECT 1 FROM daily_quotes q
            WHERE q.code = c.code AND q.trade_date = d.day AND COALESCE(q.volume, 0) = 0)
    ORDER BY d.day DESC, c.code
"""


def _recent_trading_days(d: date_type, k: int) -> list[date_type]:
    """d 之前(不含 d)最近 k 个交易日 · 日历读不到 ⇒ 返 [](洞扫描跳过并留痕,不阻断当日增量)."""
    from src.calendar.trade_calendar import load_calendar_into_memory, prev_trading_day

    out: list[date_type] = []
    cur = d
    try:
        for _ in range(k):
            try:
                cur = prev_trading_day(cur)
            except Exception:  # noqa: BLE001 · 手动入口进程里日历可能没加载 ⇒ 加载一次再试
                load_calendar_into_memory([cur.year, (cur.year - 1)])
                cur = prev_trading_day(cur)
            out.append(cur)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"intraday_bars_archive · 交易日历读不到 ⇒ 中间洞扫描跳过 · {type(e).__name__}: {e!s:.100}"
        )
    return out


def find_recent_holes(
    codes: list[str], d: date_type, k: int = HOLE_LOOKBACK_TD
) -> list[tuple[str, date_type]]:
    """采集面在 d 之前最近 k 个交易日里的中间洞 [(code, day)] · 最新日在前."""
    days = _recent_trading_days(d, k)
    if not codes or not days:
        return []
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_HOLES_SQL, {"codes": codes, "days": days, "gran": GRANULARITY})
        rows = cur.fetchall()
    return [
        (str(r["code"]), r["trade_date"]) if isinstance(r, dict) else (str(r[0]), r[1])
        for r in rows
    ]


def fill_recent_holes(codes: list[str], d: date_type) -> dict[str, Any]:
    """逐洞按单日补(复用 `archive_one` · upsert 幂等)· 上限 `HOLE_BATCH`."""
    holes = find_recent_holes(codes, d)
    todo = holes[:HOLE_BATCH]
    filled: list[str] = []
    empty: list[str] = []
    rows = 0
    for code, day in todo:
        res = archive_one(code, day)
        if res["rows"]:
            rows += int(res["rows"])
            filled.append(f"{code}@{day}")
        else:
            empty.append(f"{code}@{day}")
    if holes:
        logger.info(
            f"intraday_bars_archive · 近 {HOLE_LOOKBACK_TD} 交易日中间洞 {len(holes)} 个 · 补上 {len(filled)} · "
            f"仍空 {len(empty)}(停牌或源仍空){' · 超上限未处理 ' + str(len(holes) - len(todo)) if len(holes) > len(todo) else ''}"
            f" · 仍空 {empty[:8]}"
        )
    return {
        "holes_found": len(holes),
        "holes_filled": len(filled),
        "holes_empty": empty,
        "holes_rows": rows,
        "holes_over_batch": max(0, len(holes) - len(todo)),
    }


def run_intraday_bars_archive(day: date_type | None = None) -> dict[str, Any]:
    """主流程(job 入口拆出便于测试)· 逐股隔离失败 · 首轮取空的原地再试一轮 · 再补近几日中间洞 · 返汇总统计."""
    d = day or today_cn()
    codes = target_codes(d)
    if not codes:
        return {"codes": 0, "rows": 0, "skipped_reason": "可执行面为空"}
    total = skipped = 0
    per_gran: dict[str, int] = {}
    failed: list[str] = []

    errs: dict[str, str] = {}

    def _one(code: str) -> bool:
        nonlocal total, skipped
        res = archive_one(code, d)
        errs[code] = str(res.get("error") or "")
        skipped += int(res["skipped"])
        if res["rows"]:
            total += int(res["rows"])
            g = str(res["granularity"])
            per_gran[g] = per_gran.get(g, 0) + 1
            return True
        return False

    for code in codes:
        if not _one(code):
            failed.append(code)
    first_failed = list(failed)
    if failed:
        time.sleep(RETRY_PAUSE_SEC)
        failed = [c for c in first_failed if not _one(c)]
    # B5(2026-11-06):烧穿日北交所没有应急源 ⇒ 单独数出来(不混在「仍无数据」里让人猜)·
    #   只认应急路报的固定句(正常日北交所别的原因取空照常进 failed,不说成「腾讯不覆盖」)
    from src.fetch.ifind_adapter import BJ_TX_GAP

    bj_missing = [c for c in failed if BJ_TX_GAP in errs.get(c, "")]
    if bj_missing:
        logger.warning(
            f"intraday_bars_archive · {d} · 缺北交所 {len(bj_missing)} 只(腾讯不覆盖 · iFinD 行情池烧穿日无应急源)"
            f" · {bj_missing[:8]}{' ...' if len(bj_missing) > 8 else ''}"
        )
    # ⚠️ 覆盖率如实上报(不静默截断):失败票要看得见,否则「存了」与「以为存了」分不开
    if failed or first_failed:
        logger.warning(
            f"intraday_bars_archive · {d} · 首轮取空 {len(first_failed)} 只 · 重试救回 "
            f"{len(first_failed) - len(failed)} · 仍无数据 {len(failed)}/{len(codes)} · "
            f"{failed[:12]}{' ...' if len(failed) > 12 else ''}"
        )
    try:
        holes = fill_recent_holes(codes, d)
    except Exception as e:  # noqa: BLE001 · 洞回补失败不拖垮当日增量
        logger.warning(f"intraday_bars_archive · 中间洞回补失败 · {type(e).__name__}: {e!s:.120}")
        holes = {"holes_error": f"{type(e).__name__}: {e!s:.120}"}
    logger.info(
        f"intraday_bars_archive · {d} · codes={len(codes)} rows={total} "
        f"per_granularity={per_gran} dropped_rows={skipped} failed={len(failed)} "
        f"retried={len(first_failed)}"
    )
    return {
        "date": d.isoformat(),
        "codes": len(codes),
        "rows": total,
        "per_granularity": per_gran,
        "dropped_rows": skipped,
        "failed_codes": failed,
        "bj_missing": bj_missing,
        "retried_codes": first_failed,
        **holes,
    }


@scheduled_job(
    trigger="cron",
    operation="intraday_bars_archive",
    trading_day_only=True,
    hour=16,
    minute=25,
    day_of_week="mon-fri",
)
def job_intraday_bars_archive() -> dict[str, object]:
    """北京 16:25 工作日 · 把当日日内 K 线落 `intraday_bars_daily`(DEC-176 §6).

    16:25 = 收盘后 85 分钟:让当日分钟线源(DEC-230 起 iFinD)结算稳定,且晚于 15:25 `eod_sweep`
    与 16:10 一批 EOD 任务,不与它们抢源。
    失败不 raise(单股已隔离 · 汇总返 failed_codes 供软失败检测),红线 9:不静默。
    """
    return run_intraday_bars_archive()
