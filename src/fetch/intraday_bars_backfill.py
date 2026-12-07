"""日内 K 线**历史回补** · 走 iFinD `ths_ds`(2026-08-11 · 数据能力边界重审)

## 为什么是 iFinD 而不是 tushare(实测对照 · 订正 DEC-176 §6 的前提)

DEC-176 §6 与 `intraday_bars_archive.py` 的模块注释都写着「付费 tushare `stk_mins`
限 **1 次/分钟**」。**2026-08-11 真测:实际是 1 次/小时**
(20+ 分钟窗口内 12 次调用全被拒,错误串原文「频率超限(1次/小时)」)。
⇒ tushare 路回补 1 票 1 年需 8 次调用 = **8 小时**,200 票 = 66 天 —— **这条路封死**。

iFinD `ths_ds` 实测(同日):

| 项 | 实测值 |
|---|---|
| 单次跨度上限 | 跨 240 交易日 → **57,840 行 / 3.0s**(跨 120 日 → 28,197 行 / 1.7s) |
| 频率限 | 无 per-call 限(QPS 10 · `_qps_throttle` 已管) |
| 回溯深度 | **恰好 1 年**(T-330d ✅ 2025-09-15 / T-400d ❌ errorcode=-4309) |
| 覆盖 | 个股 ✅ · 上证/深成/创业板指/科创50/沪深300/中证500/中证1000/北证50 **全 ✅** |

⇒ 回补是**分钟级到小时级**的事,不是 DEC-176 说的「等半年」。

## 代码约定(⚠️ 本表混存个股与指数,必须能区分)

- **个股** → 6 位裸码(`XXXXXX`)· 与 `intraday_bars_archive` 已落的 9 只一致
- **指数** → **带交易所后缀**(`000300.SH` / `399006.SZ` / `899050.BJ`)
  理由:裸码会撞(`000001` 既是上证指数也是平安银行)。后缀形永不与裸码碰撞,
  且与 iFinD 原码一致,回放时零歧义。**不要"统一"成裸码。**

## 边界(如实登记 · 引用本表结论前必读)

- 1 年深度 ⇒ 起点约 **2025-08-12**。DEC-176 的**训练集(2024-01~2025-06)取不到**,
  留出集(2025-07~2026-08)**差最前 1 个月**。用本表做的检验只能**在 1 年内自切**训练/留出,
  样本强度**明显弱于**日线那套 1,473,095 股票-日 ⇒ **结论当方向性下界,不许用它推翻 DEC-176。**
- 中证2000 `932000.CSI` iFinD **不认**(返回缺 `time` 字段)⇒ 微盘代理需另找 code(登记未解)。

⚠️ 本模块是**一次性/按需回补**,不注册 cron —— 日常增量仍走 `intraday_bars_archive`(16:25)。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime, timedelta
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session
from src.fetch.ifind_http import ths_ds
from src.fetch.instrument_kind import ETF_CODES, resolve_kind
from src.fetch.intraday_bars_archive import _INSERT, _bar_time, _num
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: iFinD ths_ds 返回粒度固定 1min(实测 241 行/交易日)
GRANULARITY = "1min"
SOURCE = "ifind"
INDICATORS = "open,high,low,close,volume,amount"

#: 单次请求跨度(自然日)· 实测跨 240 交易日一次可返 57,840 行;取半年留余量防超时
CHUNK_DAYS = 180

#: 回溯上限(自然日)· 实测边界在 330~400 之间,取 335 留安全垫
MAX_LOOKBACK_DAYS = 335

#: 🔴 DEC-321(2026-10-31 · 数据完整性审计 T10 · iFinD 行情池用量):**新票补历史只补读方要的窗口,不补整年**。
#: 读方现查(2026-10-31):`query_intraday_path` 默认 `days_back=120`(自然日 · 最长的一个)· `benchmark_map_build` 60 · `broad_pulse` 基线 20 +
#: 自愈 60 自然日 · `tactic_events` 5 · 其余读当日 / 近几日。整年回补(335)对新票每只 ~2 chunk × 数万行,系统自己吃行情池
#: 「新票整年分钟回补 10.9M / 周」,其中读方用不到的部分约 7M(审计 T10)。150 = 最长读窗 120 + 30 自然日余量。
#: 要更长窗 = 读方先改 `days_back`,同批改这个常量(分钟线回溯硬边界仍是 MAX_LOOKBACK_DAYS = 335 · iFinD -4309)。
READER_WINDOW_DAYS = 150

#: 盘中大盘闸 / 做T 中性化需要的指数全集(⚠️ 带后缀 · 见模块 docstring 代码约定)
#: 映射与 `exec_card.render_market_context_line` 的板块映射同源:
#: 主板→沪深300 · 创业板→创业板指 · 科创板→科创50 · 北交所→北证50
INDEX_CODES: tuple[str, ...] = (
    "000001.SH",  # 上证指数
    "399001.SZ",  # 深证成指
    "000300.SH",  # 沪深300(主板代理 · exec_card 主板锚)
    "399006.SZ",  # 创业板指(exec_card 创业板锚)
    "000688.SH",  # 科创50(exec_card 科创板锚)
    "000905.SH",  # 中证500
    "000852.SH",  # 中证1000
    "899050.BJ",  # 北证50
)


def _to_ifind_code(code: str) -> str:
    """6 位裸码 → iFinD 带后缀码。已带后缀的原样返回(指数走这条)。"""
    c = str(code).strip()
    if "." in c:
        return c
    if c.startswith(("60", "68", "51", "56", "58", "11")):
        return f"{c}.SH"
    if c.startswith(("4", "8", "92")):
        return f"{c}.BJ"
    return f"{c}.SZ"


def _store_code(code: str, is_index: bool) -> str:
    """落库码:指数保后缀(防撞),个股剥成 6 位裸码(与存量一致)。"""
    c = str(code).strip()
    return c if is_index else c.split(".")[0]


def _chunks(start: date_type, end: date_type) -> list[tuple[date_type, date_type]]:
    out: list[tuple[date_type, date_type]] = []
    cur = start
    while cur <= end:
        stop = min(cur + timedelta(days=CHUNK_DAYS - 1), end)
        out.append((cur, stop))
        cur = stop + timedelta(days=1)
    return out


def _rows_to_payload(
    rows: list[dict[str, Any]], store_code: str, kind: str | None = None
) -> tuple[list[dict[str, Any]], int]:
    """iFinD 行 → INSERT payload · 返 (payload, dropped)。解析不了的行丢弃并计数,不抛。

    `kind` = `instrument_kind`(0155)· 不传则按 `store_code` 查名单解析。
    ⚠️ **写入方知道自己在写什么时应当直接传** —— `backfill_indices` 写的就是指数,
    ETF 装载器写的就是 ETF;靠解析是给「一批码混着几种」的入口用的。
    """
    payload: list[dict[str, Any]] = []
    dropped = 0
    for r in rows:
        ts = str(r.get("time") or "")
        bt = _bar_time(ts)
        o, h, low, c = (_num(r.get(k)) for k in ("open", "high", "low", "close"))
        if bt is None or None in (o, h, low, c):
            dropped += 1
            continue
        try:
            day = datetime.strptime(ts[:10], "%Y-%m-%d").date()
        except ValueError:
            dropped += 1
            continue
        vol = _num(r.get("volume"))
        payload.append(
            {
                "code": store_code,
                "trade_date": day,
                "granularity": GRANULARITY,
                "bar_time": bt,
                "open": o,
                "high": h,
                "low": low,
                "close": c,
                "volume": int(vol) if vol is not None else None,
                "amount": _num(r.get("amount")),
                "source": SOURCE,
                "instrument_kind": kind or resolve_kind(store_code),
            }
        )
    return payload, dropped


def backfill_one(
    code: str, start: date_type, end: date_type, *, is_index: bool = False
) -> dict[str, Any]:
    """单码回补 · 返 {code, rows, dropped, chunks, error} · **不抛**(单码隔离 · 铁律32 语义)。"""
    ifind_code = _to_ifind_code(code)
    store = _store_code(ifind_code, is_index)
    total = 0
    dropped_all = 0
    n_chunk = 0
    for c_start, c_end in _chunks(start, end):
        n_chunk += 1
        try:
            rows = ths_ds(ifind_code, INDICATORS, f"{c_start} 09:15:00", f"{c_end} 15:10:00")
        except Exception as e:  # noqa: BLE001 — 单码隔离:一段失败不毁整轮
            msg = str(e)[:180]
            # -4211 = 区间内无交易日(如整段为长假)· 属正常,不当失败
            if "-4211" in msg:
                logger.info(f"backfill · {ifind_code} {c_start}~{c_end} 区间无交易日 · 跳过")
                continue
            logger.warning(f"backfill · {ifind_code} {c_start}~{c_end} 失败 · {msg}")
            return {
                "code": store,
                "rows": total,
                "dropped": dropped_all,
                "chunks": n_chunk,
                "error": msg,
            }
        payload, dropped = _rows_to_payload(rows, store)
        dropped_all += dropped
        if payload:
            with db_session() as conn, conn.cursor() as cur:
                cur.executemany(_INSERT, payload)
                conn.commit()
            total += len(payload)
    return {"code": store, "rows": total, "dropped": dropped_all, "chunks": n_chunk, "error": None}


def run_backfill(
    codes: list[str],
    *,
    days: int = MAX_LOOKBACK_DAYS,
    end: date_type | None = None,
    is_index: bool = False,
) -> dict[str, Any]:
    """批量回补 · 返汇总。`days` 超过 MAX_LOOKBACK_DAYS 会被夹住(iFinD 1 年硬边界)。"""
    if days > MAX_LOOKBACK_DAYS:
        logger.warning(f"backfill · days={days} 超过 iFinD 回溯上限 {MAX_LOOKBACK_DAYS} · 已夹住")
        days = MAX_LOOKBACK_DAYS
    end_d = end or datetime.now().date()
    start_d = end_d - timedelta(days=days)
    results = [backfill_one(c, start_d, end_d, is_index=is_index) for c in codes]
    ok = [r for r in results if r["error"] is None]
    failed = [r for r in results if r["error"] is not None]
    total_rows = sum(int(r["rows"]) for r in results)
    logger.info(
        f"intraday_bars_backfill · codes={len(codes)} ok={len(ok)} failed={len(failed)} "
        f"rows={total_rows} window={start_d}~{end_d}"
    )
    return {
        "codes_n": len(codes),
        "ok_n": len(ok),
        "failed": [{"code": r["code"], "error": r["error"]} for r in failed],
        "rows": total_rows,
        "dropped": sum(int(r["dropped"]) for r in results),
        "window": [str(start_d), str(end_d)],
    }


def backfill_indices(**kw: Any) -> dict[str, Any]:
    """回补 §INDEX_CODES 全集(盘中大盘闸 + 做T 收益中性化的供给)。"""
    return run_backfill(list(INDEX_CODES), is_index=True, **kw)


def backfill_etfs(**kw: Any) -> dict[str, Any]:
    """回补 `instrument_kind.ETF_CODES`(链F「ETF 相对强度」重开的前置供给)。

    🔴 `is_index=False` ⇒ **存裸 6 位码**(与 `etf_quote_daily`/`etf_fund_daily` 同域,
    0155 钦定),`instrument_kind` 由 `resolve_kind` 查名单解析为 `'etf'`。
    ⚠️ iFinD 请求码仍是带后缀的(`_to_ifind_code`:`510300`→`510300.SH` /
    `159915`→`159915.SZ` / `588000`→`588000.SH`)—— **请求码与落库码本来就是两回事**。
    """
    return run_backfill(list(ETF_CODES), is_index=False, **kw)



#: 单轮最多补几只(每只 ~2 chunk × 3s + 写库;12 只约 2-3 分钟,不与晚间链抢时间)

GAPFILL_BATCH = 12

#: 认定「该 code 历史已够」的门槛:已存的最早日期距目标起点 ≤ 此天数
GAPFILL_TOLERANCE_DAYS = 45
#: 新鲜度容忍(自然日)· 落后同侪最新日超过它 ⇒ 判「数据不够新」进补队(ISSUE-0816T)
#  取 7:一周内的缺口多半是停牌/节假日,超过一周就是**这只票掉出采集面了**。
#  ⚠️ 别调小到 1-2 天:那会把正常停牌票天天塞进补队,把配额花在没有信息的地方。
STALE_TOLERANCE_DAYS = 7

#: `find_gap_codes` 顺带产出的「只掉队、历史完整」清单 → {code: 已有最新日}。
#  🔴 它存在的唯一理由是**补法不同**:①型(无历史/历史短)要拉整年 335 天;
#  ②型只差一小段尾巴,按整年重拉 = 把 iFinD 配额花在已经有的数据上
#  (而配额已烧穿过两次 · ISSUE-0813F)。模块级而非返回值:不改 `find_gap_codes`
#  的既有签名,现有调用方与单测一个字不用动。
_STALE_ONLY: dict[str, date_type] = {}

#: 观察面 = 持仓 ∪ 候选池(未移除)∪ armed 台账腿 ∪ **active 主线 key_stocks**
#: —— 与 `evidence_pack` / `chip_persona` 的宇宙同源思路,但**不截断**(缺口要能清零)
#: v6-C(2026-08-27 · AUDIT §6):coverage_universe 表随档案宇宙制退役(切换清账软删)⇒
#: 断源改读 active_directions key_stocks(研判场深研面 = 新的「系统在看」集合);
#: 删表前必做,否则切换日本 SQL 直接报错。
_UNIVERSE_SQL = """
    SELECT DISTINCT code FROM (
        SELECT code FROM holdings WHERE closed_at IS NULL
        UNION SELECT code FROM candidate_pool WHERE removed_at IS NULL
        UNION SELECT code FROM trigger_ledger WHERE status = 'armed'
        UNION SELECT ks->>'code' AS code
              FROM active_directions, jsonb_array_elements(key_stocks) ks
              WHERE status = 'active' AND ks->>'code' IS NOT NULL
    ) u
    WHERE code ~ '^[0-9]{6}$'
"""

#: 已有历史的最早日 **与最新日**(只看本模块写的 1min 行)
#  🔴 `last_day` 是 2026-08-16 补的(ISSUE-0816T)· 见 `find_gap_codes` 里为什么必须有它。
_HAVE_SQL = """
    SELECT code, min(trade_date) AS first_day, max(trade_date) AS last_day,
           count(DISTINCT trade_date) AS days_n
    FROM intraday_bars_daily
    WHERE granularity = %(gran)s AND code = ANY(%(codes)s)
    GROUP BY code
"""


def find_gap_codes(
    target_start: date_type,
) -> tuple[list[str], int]:
    """返 (待补 code 列表, 观察面总数)。

    ## 缺口有**两种**,原实现只认第一种

    ① **历史不够长** —— 无历史,或最早日比目标起点晚太多(原判据)
    ② 🔴 **数据不够新** —— 有一年历史但**停在上周**(2026-08-16 新增)

    原判据只看 `min(trade_date)` ⇒ 一只有完整历史、但已经一周没进新 bar 的票
    **永远被判为「无缺口」**。这正是 `ISSUE-0816T` 那条 ~100 天引信的成因:
    `intraday_bars_archive` 只覆盖**可执行面**(持仓 ∪ armed,当前 9 只),
    DEC-187 回收过期 armed 腿后,其余 247 只再没人给它们写当日行;
    而本 job 认为它们「历史够长 = 没缺口」,于是**两条 job 都不管它们**。
    逐日模拟:窗口滑到 **2026-11-25** 时做T 对照物 253 → 22。

    ⚠️ **不是把 archive 的范围放大**(那是每天 450 只 × 240 行的持续成本);
    这里是**按需补新**:只有落后超过容忍天数的才进队,而且每轮仍受 `GAPFILL_BATCH` 限。
    """
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_UNIVERSE_SQL)
        universe = sorted({str(r["code"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()})
        if not universe:
            return [], 0
        cur.execute(_HAVE_SQL, {"gran": GRANULARITY, "codes": universe})
        first: dict[str, date_type] = {}
        last: dict[str, date_type] = {}
        for r in cur.fetchall():
            d = r if isinstance(r, dict) else {"code": r[0], "first_day": r[1], "last_day": r[2]}
            first[str(d["code"])] = d["first_day"]
            last[str(d["code"])] = d["last_day"]
    cutoff = target_start + timedelta(days=GAPFILL_TOLERANCE_DAYS)
    # 新鲜度线:比观察面里**最新的那一天**落后超过容忍天数 ⇒ 该票掉队了。
    # 🔴 用「同侪最新日」而不是「今天」当基准:节假日/停牌/数据源整体延迟时,
    #    拿今天当基准会把**全体**判成掉队,一次把配额打满 —— 那正是要避免的形态。
    peer_latest = max(last.values()) if last else None
    stale_line = peer_latest - timedelta(days=STALE_TOLERANCE_DAYS) if peer_latest else None
    gaps = [
        c
        for c in universe
        if c not in first  # ① 从没有过历史
        or first[c] > cutoff  # ① 历史不够长
        or (stale_line is not None and last.get(c, cutoff) < stale_line)  # ② 数据不够新
    ]
    # 只掉队(② 型)的票单列出来:它们只差一小段尾巴,**不该按整年重拉**。
    _STALE_ONLY.clear()
    _STALE_ONLY.update(
        {c: last[c] for c in gaps if c in first and first[c] <= cutoff and c in last}
    )
    return gaps, len(universe)


def run_intraday_bars_gapfill(
    batch: int = GAPFILL_BATCH, days: int = READER_WINDOW_DAYS
) -> dict[str, Any]:
    """把观察面里"还没有日内历史"的票补上**读方要的窗口**(`READER_WINDOW_DAYS` 自然日 · 不再整年)· 每轮最多 `batch` 只。

    新票进候选池/建仓/被武装 → 次日本 job 自动发现它缺历史 → 补。
    **不需要任何人记得手动回补** —— 这是用户 2026-08-11 钦定的增量模式。
    """
    end_d = datetime.now().date()
    target_start = end_d - timedelta(days=days)
    gaps, universe_n = find_gap_codes(target_start)
    todo = gaps[:batch]
    if not todo:
        logger.info(f"intraday_bars_gapfill · 观察面 {universe_n} 只 · 无缺口")
        return {"universe_n": universe_n, "pending_n": 0, "picked_n": 0, "rows": 0, "failed": []}
    # 🔴 两类缺口两种补法(2026-08-16 · ISSUE-0816T):
    #   ① 无历史 / 历史太短 → 拉读方窗口(days=READER_WINDOW_DAYS=150 · DEC-321 · 原整年 335)
    #   ② 只是掉队(历史完整、尾巴断了)→ **只拉断掉的那一小段**
    #   按整年重拉②型 = 把配额花在已经有的数据上(而配额已烧穿两次 · ISSUE-0813F)。
    fresh_todo = [c for c in todo if c in _STALE_ONLY]
    full_todo = [c for c in todo if c not in _STALE_ONLY]
    total_rows = 0
    all_failed: list[dict[str, Any]] = []
    if full_todo:
        r1 = run_backfill(full_todo, days=days, end=end_d, is_index=False)
        total_rows += int(r1["rows"])
        all_failed.extend(r1["failed"])
    for code in fresh_todo:
        # 从已有最新日的**前一天**起补(重叠一天防边界漏 bar · upsert 幂等)
        tail_days = max(1, (end_d - _STALE_ONLY[code]).days + 1)
        r2 = run_backfill([code], days=tail_days, end=end_d, is_index=False)
        total_rows += int(r2["rows"])
        all_failed.extend(r2["failed"])
    res: dict[str, Any] = {"rows": total_rows, "failed": all_failed}
    if fresh_todo:
        logger.info(
            f"intraday_bars_gapfill · 掉队补新 {len(fresh_todo)} 只(只拉尾巴,不整年重拉)· "
            f"整年补 {len(full_todo)} 只"
        )
    pending_after = max(0, len(gaps) - len(todo))
    out = {
        "universe_n": universe_n,
        "pending_n": pending_after,
        "picked_n": len(todo),
        "rows": res["rows"],
        "failed": res["failed"],
    }
    if res["failed"]:
        out["gapfill_failed"] = True
        logger.error(
            f"intraday_bars_gapfill · {len(res['failed'])} 只失败 · "
            f"pending={pending_after} · 详见 failed"
        )
    else:
        logger.info(
            f"intraday_bars_gapfill · 观察面 {universe_n} · 补 {len(todo)} 只 / "
            f"{res['rows']} 行 · 剩余缺口 {pending_after}"
        )
    return out


@scheduled_job(
    trigger="cron",
    operation="intraday_bars_gapfill",
    trading_day_only=True,
    hour=16,
    minute=40,
    day_of_week="mon-fri",
)
def job_intraday_bars_gapfill() -> dict[str, object]:
    """北京 16:40 工作日 · 观察面日内历史增量补齐(2026-08-11)。

    16:40 = 排在 `intraday_bars_archive`(16:25)之后 —— 当日增量先落,再补历史,
    两者写同一张表但时间窗不重叠,不互相拖慢。
    单码已隔离(`backfill_one` 不抛)· 失败汇总进返回体,registry 告警链可见。

    ⚠️ 本 job **不含指数**:`_UNIVERSE_SQL` 有 `code ~ '^[0-9]{6}$'`,带后缀的指数
    结构上进不来。指数走 `job_intraday_bars_index_daily`(16:45),别在这里加 —— 两者
    补法不同(指数只有 8 个、口径固定、要的是每天补尾巴)。
    """
    try:
        from src.fetch.ifind_http import ths_get_data_volume
        from src.fetch.quote_quota_guard import (
            QUOTE_POOL,
            history_spend_ceiling,
            live_reserve_points,
        )

        pool = (ths_get_data_volume() or {}).get(QUOTE_POOL) or {}
        used, cap = int(pool.get("usage") or 0), int(pool.get("limit") or 0)
        # `#693`(2026-09-17):切换后盘中报价 / 扳机只走 iFinD ⇒ 预留那份不许吃;其余可以用到耗尽
        reserve = live_reserve_points(QUOTE_POOL)
        ceiling = history_spend_ceiling(QUOTE_POOL, cap, reserve=reserve)
        if cap and used >= ceiling:
            logger.warning(
                f"intraday_bars_gapfill · **本轮跳过**:行情池 {used:,}/{cap:,}"
                f"({used / cap:.2%})已到回补上限 {ceiling:,}(= 周配额 − 实盘预留 {reserve:,})· "
                f"回补是脉冲型消耗,让位给当日增量与决策路径 · 池周一 00:00 清零"
            )
            return {
                "status": "skip",
                "reason": "quota_guard",
                "quotes_pool_used": used,
                "quotes_pool_limit": cap,
                "quotes_pool_ceiling": ceiling,
                "live_reserve": reserve,
            }
    except Exception as e:  # noqa: BLE001 · 读不到配额不阻断本务
        # 🔴 读不到 ≠ 有余量 —— 但也不能因此不补(那会把一个读数故障变成数据缺口)。
        #    ⇒ 如实告警后照常跑,让「配额读不到」这件事自己可见。
        logger.warning(
            f"intraday_bars_gapfill · 配额读不到 ⇒ **照常跑但留痕**(不拿读数故障当缺数据的理由)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
    return dict(run_intraday_bars_gapfill())


# ════════════════════════════════════════════════════════════════════
# 指数日更 + 新鲜度哨兵(2026-08-17 · 治「指数分钟线没有任何自动日更路径」)
# ════════════════════════════════════════════════════════════════════
#
# 🔴 为什么必须单独建这个 job:8 个指数在 2026-08-11 之后**再没被更新过**
#    (53,261 行全码完全同步 = 一次性灌注),而三条日更路径全都结构性地排除它们:
#      · 16:40 gapfill  → `_UNIVERSE_SQL` 的 `^[0-9]{6}$` 把带后缀码筛掉
#      · 16:25 archive  → `target_codes()` = 持仓 ∪ armed 腿,也全是 6 位裸码
#      · `backfill_indices()` → **零调用方**,只能手工跑
#    ⇒ 到 2026-08-19(stale=6 > BASELINE_MAX_STALE_DAYS=5)做T 卡大盘轴会整体失效。
#    这正是「靠人记得 = 必漏 ⇒ 给它机器面」(铁律 43.2):函数早就写好了,缺的是排班。
#
# ⚠️ 指数分钟线单独排班,不并进 16:25 archive:两者的宇宙与代码形态不同(指数带后缀 · 个股裸码)。
#    t_card 基线口径 = iFinD(「不降级到免费源」· DEC-182);DEC-230 起 archive 也是 iFinD 单源。

#: 日更窗口(自然日)· 覆盖 5 个交易日 + 周末/节假日;upsert 幂等 ⇒ 重叠重拉无害
INDEX_DAILY_LOOKBACK_DAYS = 10

#: 新鲜度告警阈(交易日)· t_card 基线的**失效线**是 5(`BASELINE_MAX_STALE_DAYS`),
#: 这里取 2 = 在失效之前留 3 个交易日的处置窗。
#: 🔴 差别就是「卡面 unavailable 才知道」和「还有三天可以修」——
#:    2026-08-17 那场误报能活一整天,正是因为唯一的暴露面是卡面本身。
INDEX_STALE_ALERT_DAYS = 2
#: 大盘轴 20 日基线的**失效线**(交易日)· 原住 `analytics.t_card.BASELINE_MAX_STALE_DAYS`,
#: 做T 固定价格子系统随 DEC-218 D5 换代删除(2026-09-04),常量搬到它唯一的活读方这里。
BASELINE_MAX_STALE_DAYS = 5

_INDEX_LAST_DAY_SQL = """
    SELECT code, max(trade_date) AS last_day
      FROM intraday_bars_daily
     WHERE granularity = %(gran)s AND code = ANY(%(codes)s)
     GROUP BY code
"""

_TRADING_DAYS_BETWEEN_SQL = """
    SELECT COUNT(*) AS n FROM trade_calendar
     WHERE trade_date > %(a)s AND trade_date <= %(b)s AND is_trading_day = true
"""


def index_staleness(
    end: date_type | None = None, codes: tuple[str, ...] | None = None
) -> dict[str, int | None]:
    """各基准码最新日距 `end` 几个交易日 · 一根 bar 都没有的返 None(视为最坏)。

    默认口径 = **指数 ∪ ETF**(0155 起)。
    🔴 ETF 必须进这道哨兵,否则它会**原样重演 08-11 那个 bug**:三条既有日更路径
    (16:40 gapfill 的观察面 / 16:25 archive 的持仓∪armed / gapfill 的 `^[0-9]{6}$`)
    没有一条覆盖 ETF —— 它存裸码能过码形筛,但**根本不在任何一个 universe 里**。
    上一次同型问题让 8 个指数停更 6 天,而所有自检全绿(铁律 43「能跑 ≠ 在起作用」)。
    """
    watch = codes if codes is not None else (*INDEX_CODES, *ETF_CODES)
    end_d = end or datetime.now().date()
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_INDEX_LAST_DAY_SQL, {"gran": GRANULARITY, "codes": list(watch)})
        last = {str(dict(r)["code"]): dict(r)["last_day"] for r in cur.fetchall()}
        out: dict[str, int | None] = {}
        for code in watch:
            ld = last.get(code)
            if ld is None:
                out[code] = None
                continue
            cur.execute(_TRADING_DAYS_BETWEEN_SQL, {"a": ld, "b": end_d})
            row = cur.fetchone()
            out[code] = int(dict(row)["n"]) if row else 0
    return out


def run_index_daily(days: int = INDEX_DAILY_LOOKBACK_DAYS) -> dict[str, Any]:
    """指数 + ETF 分钟线日更 · 补完再核新鲜度(补了不等于补上了 —— 核的是结果不是动作)。

    🔴 ETF 与指数同批同 job:它们是**同一条供给**(链F 要拿 ETF 对指数的相对强度),
    分两个 job 意味着两个可以各自静默停掉的东西。同一个 iFinD 口径、同一个时刻、同一道哨兵。
    """
    res = backfill_indices(days=days)
    res_etf = backfill_etfs(days=days)
    stale = index_staleness()
    worst = max((v if v is not None else 10**6) for v in stale.values())
    failed = [*res["failed"], *res_etf["failed"]]
    out: dict[str, Any] = {
        "codes_n": res["codes_n"] + res_etf["codes_n"],
        "index_codes_n": res["codes_n"],
        "etf_codes_n": res_etf["codes_n"],
        "rows": res["rows"] + res_etf["rows"],
        "etf_rows": res_etf["rows"],
        "window": res["window"],
        "failed": failed,
        "stale_days": dict(stale),
        "worst_stale_days": None if worst >= 10**6 else worst,
    }
    if failed:
        out["index_daily_failed"] = True
        logger.error(f"intraday_bars_index_daily · {len(failed)} 个基准码取数失败 · 见 failed")
    # 🔴 补完仍不新鲜 ⇒ 独立告警腿:取数「成功」但结果没变新是最容易被漏掉的形态
    #    (交易日历错 / iFinD 当日未结算 / 写库静默失败 都长这样)。
    if worst >= 10**6 or worst > INDEX_STALE_ALERT_DAYS:
        left = "未知" if worst >= 10**6 else str(max(0, BASELINE_MAX_STALE_DAYS - worst))
        out["index_stale_failed"] = True
        logger.error(
            f"intraday_bars_index_daily · 补完仍不新鲜 · worst={out['worst_stale_days']} "
            f"个交易日 > 阈 {INDEX_STALE_ALERT_DAYS} · 距基线失效线 "
            f"{BASELINE_MAX_STALE_DAYS} 还剩 {left} 个交易日 · 明细 {stale}"
        )
    else:
        logger.info(
            f"intraday_bars_index_daily · {res['codes_n']} 指数 + {res_etf['codes_n']} ETF / "
            f"{out['rows']} 行 · worst_stale={out['worst_stale_days']} 交易日"
        )
    return out


@scheduled_job(
    trigger="cron",
    operation="intraday_bars_index_daily",
    trading_day_only=True,
    hour=16,
    minute=45,
    day_of_week="mon-fri",
)
def job_intraday_bars_index_daily() -> dict[str, object]:
    """北京 16:45 工作日 · 8 指数 + `instrument_kind.ETF_CODES` 分钟线日更 + 新鲜度哨兵(2026-08-17 · ETF 于 0155 加入)。

    16:45 = 排在 16:25 archive、16:40 gapfill 之后 —— 三者都写同一张表且都吃 iFinD QPS,
    错开 5 分钟不互抢。窗口 10 自然日(≥5 交易日)· upsert 幂等 ⇒ 断一两天能自愈补回。
    读方 = `query_intraday_path`、做T 换代评估脚本(`scripts/eval_intraday_t_rules.py` · DEC-218 D5 步①);
    ETF 的读方 = 宽基脉搏 `broad_pulse` 的量能基线(`#948` · 2026-10-16 · 原链F 重测随 #184 / DEC-226 不做 ·
    国家队七只旗舰的 20 日同时段均值 · 盘中每分钟读;四只新进名单的首批历史由 `broad_pulse` 当天首拍自愈回补)。
    """
    return dict(run_index_daily())
