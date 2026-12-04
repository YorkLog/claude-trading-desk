"""DEC-117 · tushare supplement framework(2026-06-05 ship ·用户钦定 · 🔴 DEC-230 起 iFinD 单写 · tushare = 维度表 / 应急口 · 原「付费主源」已不成立)

照搬 DEC-073 `ifind_supplement.py` 的 yaml-driven 框架 · tushare SDK 版。

设计:
- yaml-driven · 读 config/tushare_field_mapping.yaml 决定每表 fetch 策略
- token:keyring `tushare_token`(DEC-035 · 2026-06-05 升 5000 积分 · 真测全品类可调)
- 写 `ifind_<table>` 镜像(复用 0018 · LIKE INCLUDING ALL)或主表 · `source_vendor='tushare'`(0046 provenance)
- query_intraday._generic_query 按 date 新鲜度自动优选(DEC-106)· tushare 更全/更新即为主源
- 容错:每表独立 try · 单表失败不阻塞其他表(铁律 32 记 warning)
- @scheduled_job EOD 注册

关键铁律:
- 红线 7/8 · Python cron · 不调 Claude API(本模块 OK)
- 铁律 18 · 走 tushare 官方 SDK · 不打补丁
- 铁律 32 · 单表 fetch fail logger.warning · 不推后

⚠️ DEC-073 ifind_supplement 的 `_coerce_value` / 表自省 helper 在此**有意复制**(非 import):
   ifind_supplement 是生产关键模块 · 隔离防误伤(coding-style YAGNI:第 2 次用不抽象)。

⚠️ DEC-118 FC-1 · financial_statements 列级多源登记(该表无 source_vendor 列 = 有意设计 · 列级 provenance 单列表达不当):
   绝对值列 revenue/net_profit/total_assets/shareholders_equity/ocf = akshare 业绩快报 + tushare income/balancesheet/cashflow_vip 三表共管;
   capex(资本开支 · 0337 · 台账 #1127)= tushare cashflow_vip 唯一写方(与 ocf 同行同口径 · 历史期 scripts/backfill_financial_capex.py 只补);
   比率列 grossprofit_margin/roe_waa/eps/bvps/debt_to_asset_ratio = tushare fina_indicator_vip 偏序 upsert(不碰绝对值)· 坏数据回溯审计按列定位源。
"""

from __future__ import annotations

import contextlib
import math
from datetime import date as date_type
from datetime import timedelta
from pathlib import Path
from typing import Any

import psycopg
import yaml

from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_CONFIG_PATH = Path(__file__).parent.parent.parent / "config" / "tushare_field_mapping.yaml"
_CONFIG_CACHE: dict[str, Any] | None = None
_PRO: Any = None

# 类型归一化(照搬 DEC-106 Bucket C 治本 · tushare 也返 numpy / NaN / 字符串)
_INT_PG_TYPES = frozenset({"bigint", "integer", "smallint"})
# 2026-09-26 W3-7:篮子接口 `etf_sh_cons.sca / cpr / rdr` 用单个 "-" 表示空(09-24 首跑 152 行 numeric 拒收)⇒ 一并收进 NA 标记
_NA_MARKERS = frozenset({"--", "-", "—", "", "na", "n/a", "null", "none", "nan"})


# ────────────────────────────────────────────────────────────
# config + tushare client
# ────────────────────────────────────────────────────────────


def _span_back_to_prev_trading_day(target: date_type, lookback: int) -> int:
    """逐日回拉的天数 = max(配置的 N, 距上一交易日的自然日数 + 1)· 日历不可用 ⇒ 原 N(长假普查 A15 · 2026-10-09)."""
    try:
        from src.calendar.trade_calendar import load_calendar_into_memory, prev_trading_day

        try:
            prev = prev_trading_day(target)
        except Exception:  # noqa: BLE001 · 本进程没加载该年份 ⇒ 现加载一次
            load_calendar_into_memory(sorted({target.year - 1, target.year}))
            prev = prev_trading_day(target)
    except Exception:  # noqa: BLE001
        return lookback
    return max(lookback, (target - prev).days + 1)


#: 「公告日类」日期参数(`#870` 向前补拉 + 非交易日补拉班都按它认)· 🔴 2026-10-16 加 `imp_ann_date`(分红实施公告日):
#:   tushare `dividend` 的实施行 `ann_date` 是**预案日**(002812 实施行 ann_date=20260825 · imp_ann_date=20261014 ·
#:   ex_date=20261020;按 imp_ann_date=20261014 一查 13 条实施行,13 条 ann_date 都 ≠ imp_ann_date),
#:   而 `ann_date` 腿只回看 30 天、`ex_date` 腿除权当天 17:00 才拉 ⇒ 半年报分红(8 月预案 · 10 月实施)的实施行
#:   赶不上除权日 06:55 的 `exright_shift`,在途腿与持仓不平移。实施公告与普通公告同一种晚间 / 周末披露形态 ⇒ 同一套补拉。
ANN_DATE_PARAMS: frozenset[str] = frozenset({"ann_date", "imp_ann_date"})


def _forward_ann_days(target: date_type) -> list[date_type]:
    """公告日类表的**向前**补拉日:(target, 下一交易日](`#870` · 2026-10-12).

    交易所把盘后 / 周末 / 节前发布的公告日记到**下一自然日或下一交易日**:600176 中国巨石 10-09(周五)盘后
    三季报预增 tushare `ann_date=20261010`(周六)、603228 景旺电子同晚 17:54 发布而 iFinD reportDate=10-10、
    002733 周日 15:31 发布 reportDate=10-12 —— 回拉窗 `[target − N + 1, target]` 永远够不到「今天之后」的公告日,
    周五那批要等到下周一 17:00 才进库(周末扫底与周一哨兵都看不见)。日历不可用 ⇒ 周历近似(仍比只拉到 target 宽)。
    """
    try:
        from src.calendar.trade_calendar import load_calendar_into_memory, next_trading_day

        try:
            nxt = next_trading_day(target)
        except Exception:  # noqa: BLE001 · 本进程没加载该年份 ⇒ 现加载一次
            load_calendar_into_memory()
            nxt = next_trading_day(target)
    except Exception:  # noqa: BLE001 · 日历不可用 ⇒ 下一个周一~周五
        nxt = target + timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
    return [target + timedelta(days=i) for i in range(1, (nxt - target).days + 1)]


def _load_config() -> dict[str, Any]:
    global _CONFIG_CACHE
    if _CONFIG_CACHE is None:
        with open(_CONFIG_PATH, encoding="utf-8") as f:
            _CONFIG_CACHE = yaml.safe_load(f) or {}
    return _CONFIG_CACHE


def reset_config_cache() -> None:
    """测试用 · 清 cache 重读 yaml"""
    global _CONFIG_CACHE
    _CONFIG_CACHE = None


def _ensure_pro() -> Any:
    """lazy 初始化 tushare pro_api(token keyring · 复用 TushareAdapter 范式)"""
    global _PRO
    if _PRO is None:
        from src.fetch.tushare_endpoint import pro_api

        _PRO = pro_api(get_secret("tushare_token"))
    return _PRO


# ────────────────────────────────────────────────────────────
# value / code / date 归一化
# ────────────────────────────────────────────────────────────


def _to_raw_code(ts_code: str) -> str:
    """'XXXXXX' → 'XXXXXX'(剥交易所后缀)"""
    if not ts_code:
        return ts_code
    return str(ts_code).split(".", 1)[0]


def _to_iso_date(s: Any) -> str:
    """'20260604' → '2026-06-04'"""
    s = str(s)
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return s[:10]


def _end_date_to_quarter(s: Any) -> str:
    """'20260331' → '2026Q1'(financial_statements.report_period 格式 · DEC-117)"""
    s = str(s)
    if len(s) >= 8 and s[:8].isdigit():
        q = {"03": "Q1", "06": "Q2", "09": "Q3", "12": "Q4"}.get(s[4:6])
        if q:
            return f"{s[:4]}{q}"
    return s


def _recent_report_periods(target: date_type, n: int) -> list[str]:
    """target 日 ≤ 的最近 n 个季度末(YYYYMMDD)· fina_indicator_vip period 参数(DEC-117).

    财务季报按报告期(0331/0630/0930/1231)发布 · 重拉最近 N 期拾遗晚披露公司。
    """
    q_ends = [(3, 31), (6, 30), (9, 30), (12, 31)]
    cands = [date_type(y, m, d) for y in range(target.year, target.year - 3, -1) for m, d in q_ends]
    valid = sorted((c for c in cands if c <= target), reverse=True)
    return [c.strftime("%Y%m%d") for c in valid[:n]]


def _recent_months(target_date: Any, n: int) -> list[str]:
    """最近 n 个月 YYYYMM(含当月 · 新→旧)· DEC-124 monthly call_mode(broker_recommend)."""
    months: list[str] = []
    y, m = target_date.year, target_date.month
    for _ in range(max(1, n)):
        months.append(f"{y}{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return months


#: `pool_source: game_universe` 的回看窗(交易日)—— 博弈表宇宙是「那天的桌面」,前十大按季披露,
#: 近 14 个交易日的并集 ≈ 本季真会被读到的票(2026-10-03 现查 ≈1,342 只 vs 持仓 ∪ 候选池 439 只)
GAME_UNIVERSE_LOOKBACK_TD = 14


def _to_ts_code(c: str) -> str:
    """6 位代码 → tushare ts_code · 920 号段先判(P1-10 · 2026-07-19)."""
    if c.startswith("920"):
        return f"{c}.BJ"
    if c.startswith(("6", "9", "5")):  # 5 开头 = 沪市 ETF
        return f"{c}.SH"
    if c.startswith(("0", "2", "3", "15")):  # 15 开头 = 深市 ETF
        return f"{c}.SZ"
    return f"{c}.BJ"


def _game_universe_codes(conn: Any, lookback_td: int = GAME_UNIVERSE_LOOKBACK_TD) -> set[str]:
    """博弈表宇宙的近 N 个交易日并集(`game_state.load_universe` 同一口径 · `#789` 扩面 · 2026-10-03)."""
    from src.fetch.game_state import load_universe

    codes: set[str] = set()
    with conn.execute(
        "SELECT DISTINCT trade_date FROM daily_quotes ORDER BY trade_date DESC LIMIT %s",
        (int(lookback_td),),
    ) as cur:
        days = [r["trade_date"] for r in cur.fetchall()]
    for td in days:
        codes.update(
            load_universe(conn, td, include_live=False).keys()
        )  # 补源三项不进按码调用面(见 load_universe)
    return codes


def _stock_pool_ts_codes(pool_source: str | None = None) -> list[str]:
    """持仓 ∪ 候选池 → tushare ts_code(6 位 + 后缀)· DEC-125 by_stock_pool 模式.

    铁律9 口径:holdings.closed_at IS NULL / candidate_pool.removed_at IS NULL。
    后缀:6/9→.SH · 0/2/3→.SZ · 4/8→.BJ(北交所)。
    `pool_source='game_universe'`(yaml 可选键 · `#789` · 2026-10-03):再并上博弈表宇宙近 14 个交易日的并集
    (候选面 / 方向 key_stocks / 主线页成员)—— 前十大流通股东这类按季披露、按码调用的表要覆盖「会被读到的票」,
    而不是只覆盖「今天在池里的票」。读失败只少一边(日志留痕 · 不拒掉持仓 ∪ 候选池那半)。
    """
    codes: set[str] = set()
    with db_session() as conn:
        with conn.execute("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL") as cur:
            codes.update(str(r["code"]) for r in cur.fetchall() if r["code"])
        with conn.execute(
            "SELECT DISTINCT code FROM candidate_pool WHERE removed_at IS NULL"
        ) as cur:
            codes.update(str(r["code"]) for r in cur.fetchall() if r["code"])
        if pool_source == "game_universe":
            try:
                codes.update(_game_universe_codes(conn))
            except Exception as e:  # noqa: BLE001 · 宇宙那半读失败不丢持仓 ∪ 候选池
                logger.warning(
                    f"tushare by_stock_pool · game_universe 扩面读取失败(退回持仓 ∪ 候选池)· {type(e).__name__}: {e!s:.120}"
                )
    # P1-10(2026-07-19):北交所 920 号段先判(2025-10-09 存量全切换 920)——
    # 旧 '9'→.SH 会把 920015 拼成 920015.SH 静默拿不到数据(一致预期/日线缺口共因)· 映射单一出处 `_to_ts_code`
    return [_to_ts_code(c) for c in sorted(codes)]


def _code_list_from_ref(ref: str, suffix: str | None = None) -> list[str]:
    """yaml `code_list_ref: "pkg.module:CONST"` → ts_code 清单(W3-7 · 2026-09-26 · 旗舰 ETF 篮子).

    篮子接口全市场 >6 万行/日(09-24 真调 offset 翻 21 页未到底),而读方(`chip_persona` nt)只认旗舰 ETF
    ⇒ 码表**引用**读方自己的常量(`src.fetch.etf_quote_fetch:ETF_TS_CODES`),不在 yaml 里再抄一份
    (两处各存一份码表正是本仓反复吃亏的形态)。`suffix` 过滤交易所(沪 / 深两个接口各取自己的码)。
    """
    if not ref or ":" not in ref:
        raise ValueError(f"code_list_ref 形如 'pkg.module:CONST',得到 {ref!r}")
    mod_name, attr = ref.split(":", 1)
    import importlib

    seq = getattr(importlib.import_module(mod_name), attr)
    # W5(2026-09-26):观察面是动态集合(持仓 ∪ 候选 ∪ 在途腿 ∪ 覆盖宇宙)⇒ 引用一个函数,调用取码表
    if callable(seq):
        seq = seq()
    codes = [str(c) for c in seq]
    if suffix:
        codes = [c for c in codes if c.endswith(suffix)]
    return codes


CONN_FAIL_STREAK_MAX = 5


def _is_conn_error(e: BaseException) -> bool:
    """连接级失败(主机不通 / 读超时 · 换哪只码都一样)· 数据级失败(参数 / 无权限 / 空)不算."""
    try:
        import requests

        if isinstance(e, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
            return True
    except ImportError:  # pragma: no cover · requests 是 tushare 的依赖
        pass
    s = f"{type(e).__name__}: {e}"
    return any(k in s for k in ("Read timed out", "ConnectTimeout", "Max retries exceeded"))


#: 限频码的整分钟退避重试轮数(每轮睡 65 s 跨过滑动窗 · 只重试被限频打回的码)
RATE_LIMIT_RETRY_ROUNDS = 2
RATE_LIMIT_BACKOFF_S = 65.0


def _per_code_loop(
    codes: list[str],
    fetch_one: Any,
    *,
    table_name: str,
    code_param: str,
    api_name: str | None = None,
    failed_out: list[str] | None = None,
    sleep: Any = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """逐码取数(单码独立容错 · 铁律 32)+ 主机断流熔断 + **按接口真实限频节流** · 返 (records, 失败码数, 断流后跳过的码数).

    连续 `CONN_FAIL_STREAK_MAX` 码连接级失败 ⇒ 停;其间任一码成功或数据级失败都把连续数清零。已取到的照返(调用方照写)。

    🔴 DEC-321(2026-10-31 · 数据完整性审计 T3 / W3 项 4):`api_name` 登记在 `tushare_throttle.INTERFACE_RPM` 的接口
    (`top10_floatholders` / `top10_holders` / `stk_managers` · 真实限频 500 次/分钟)按**滑动窗 450 次/分钟**节流 ——
    原来零节流,观察面 ~1,900 码一口气打出去,10-29 起每晚 215~346 次「频率超限」被当单码失败吞掉、那些票当晚缺行且无重试。
    被限频打回的码**不计失败**,进 deferred,主循环后整分钟退避重试 `RATE_LIMIT_RETRY_ROUNDS` 轮(断点续拉);仍打不回的才计失败,
    一条汇总 WARNING(不再逐码刷屏)并写进 `failed_out`(调用方回执 / 日报点名)。
    """
    import time as _time

    from src.fetch import tushare_throttle as th

    _sleep = sleep or _time.sleep
    rpm = th.INTERFACE_RPM.get(api_name or "")
    limiter = th.SlidingWindowLimiter(rpm, sleep=_sleep) if rpm else None
    records: list[dict[str, Any]] = []
    fail = streak = 0
    deferred: list[str] = []
    hard_failed: list[str] = []

    def _one(tsc: str) -> str:
        """取一码 · 返 ok / limited / failed(连接级失败另由 streak 计)."""
        nonlocal streak
        if limiter is not None:
            limiter.wait()
        try:
            records.extend(fetch_one(tsc))
            streak = 0
            return "ok"
        except Exception as e:  # noqa: BLE001 · 单码独立容错
            if th.is_rate_limit_error(e):
                return "limited"
            streak = streak + 1 if _is_conn_error(e) else 0
            hard_failed.append(tsc)
            logger.warning(
                f"tushare {table_name} · {code_param}={tsc} fail · {type(e).__name__}: {e!s:.100}"
            )
            return "failed"

    for i, tsc in enumerate(codes):
        st = _one(tsc)
        if st == "limited":
            deferred.append(tsc)
        if streak >= CONN_FAIL_STREAK_MAX:
            skipped = len(codes) - (i + 1)
            logger.warning(
                f"tushare {table_name} · 连续 {streak} 码连接级失败 ⇒ 判 tushare 主机断流 · "
                f"余下 {skipped} 码不再逐只等超时(已取 {len(records)} 行照写 · 交下一班重试)"
            )
            fail = len(hard_failed) + len(deferred)
            if failed_out is not None:
                failed_out.extend(hard_failed + deferred)
            return records, fail, skipped
    for rnd in range(RATE_LIMIT_RETRY_ROUNDS):
        if not deferred:
            break
        logger.warning(
            f"tushare {table_name} · {len(deferred)} 码被限频打回 · 第 {rnd + 1}/{RATE_LIMIT_RETRY_ROUNDS} 轮整分钟退避 "
            f"{RATE_LIMIT_BACKOFF_S:.0f}s 后只重试这批"
        )
        _sleep(RATE_LIMIT_BACKOFF_S)
        again: list[str] = []
        for tsc in deferred:
            if _one(tsc) == "limited":
                again.append(tsc)
        deferred = again
    if deferred:
        logger.warning(
            f"tushare {table_name} · 退避重试后仍有 {len(deferred)} 码被限频打回(样例 {deferred[:5]})· 交下一班 / 补拉脚本"
        )
    fail = len(hard_failed) + len(deferred)
    if failed_out is not None:
        failed_out.extend(hard_failed + deferred)
    return records, fail, 0


def drop_base_mismatch_days(
    records: list[dict[str, Any]], table_name: str = ""
) -> list[dict[str, Any]]:
    """复权因子写方入口的基数闸(按日判 · 拦下的那天整日不写 · `tushare_eod_fill.adj_base_guard_trips`)."""
    import datetime as _dt

    from src.fetch.tushare_eod_fill import adj_base_guard_trips

    by_day: dict[str, dict[str, float]] = {}
    for r in records:
        try:
            by_day.setdefault(str(r.get("trade_date")), {})[
                str(r.get("ts_code") or "").split(".")[0]
            ] = float(r.get("adj_factor"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
    bad: set[str] = set()
    with db_session() as conn:
        for day, official in by_day.items():
            why = adj_base_guard_trips(conn, _dt.datetime.strptime(day, "%Y%m%d").date(), official)
            if why:
                bad.add(day)
                logger.error(f"tushare {table_name} · 基数闸拦下 · {why}")
    return [r for r in records if str(r.get("trade_date")) not in bad]


def apply_row_floor(
    records: list[dict[str, Any]], floor: dict[str, Any] | None, table_name: str = ""
) -> list[dict[str, Any]]:
    """逐行下限守卫(纯函数)· yaml `row_floor: {col, min}` · 该列 < min 或取不到数的行不入库 · 丢了几行留日志."""
    if not floor or not records:
        return records
    col, lo = str(floor["col"]), float(floor["min"])
    kept: list[dict[str, Any]] = []
    for r in records:
        try:
            if float(r.get(col)) >= lo:  # type: ignore[arg-type]
                kept.append(r)
        except (TypeError, ValueError):
            continue
    if len(kept) != len(records):
        logger.warning(
            f"tushare {table_name} · row_floor {col} ≥ {lo:g} 丢 {len(records) - len(kept)} 行"
        )
    return kept


def drop_placeholder_days(
    records: list[dict[str, Any]], guard: dict[str, Any], date_col: str
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """零值占位日检测(纯函数)· 返 (留下的行, {日: 零值比例} 被丢的日).

    某日行数 ≥ `min_rows`(默认 1000)∧ `col` 为 0 / 空的比例 ≥ `max_zero_ratio`(默认 0.5)⇒ 整日丢弃。
    正常日停牌票的成交量为 0 只占 ~0.2%(10-27 ~ 10-30 实测 9~16 / 5,578),与占位日 100% 相差两个数量级。
    """
    col = str(guard.get("col"))
    max_ratio = float(guard.get("max_zero_ratio", 0.5))
    min_rows = int(guard.get("min_rows", 1000))
    by_day: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        by_day.setdefault(str(r.get(date_col)), []).append(r)
    kept: list[dict[str, Any]] = []
    dropped: dict[str, float] = {}
    for day, rows in by_day.items():
        if len(rows) >= min_rows:
            zero = sum(1 for r in rows if _is_zero_or_empty(r.get(col)))
            ratio = zero / len(rows)
            if ratio >= max_ratio:
                dropped[day] = round(ratio, 4)
                continue
        kept.extend(rows)
    return kept, dropped


def _is_zero_or_empty(v: Any) -> bool:
    if v is None or v == "":
        return True
    try:
        f = float(v)
    except (TypeError, ValueError):
        return False
    return f != f or f == 0.0


def _df_records(df: Any) -> list[dict[str, Any]]:
    return df.to_dict("records") if df is not None and len(df) else []


def _apply_synthetic_seq(
    records: list[dict[str, Any]], group_cols: list[str], seq_field: str
) -> None:
    """组内 1..n 序号写入 seq_field(DEC-125 · tushare block_trade 无 seq 而镜像 PK 含 seq)."""
    counter: dict[tuple, int] = {}
    for rec in records:
        key = tuple(str(rec.get(c)) for c in group_cols)
        counter[key] = counter.get(key, 0) + 1
        rec[seq_field] = counter[key]


def _fetch_static_rows(
    api_fn: Any, paginate: bool, page_size: int, extra: dict[str, Any]
) -> list[dict[str, Any]]:
    """full_static 拉取(可选 offset 分页)· DEC-124 治 ths_member 单页 6000 行上限。

    paginate=False(默认)→ 单次 call(向后兼容 hm_list)。
    paginate=True → offset 翻页拉全(不足 page_size 即末页)· 安全上限 100 页防失控。
    """
    if not paginate:
        df = api_fn(**extra)
        return df.to_dict("records") if df is not None and len(df) else []
    out: list[dict[str, Any]] = []
    offset = 0
    for _ in range(100):  # 安全上限 100 页 · 防接口异常致死循环
        df = api_fn(offset=offset, **extra)
        if df is None or not len(df):
            break
        out.extend(df.to_dict("records"))
        if len(df) < page_size:
            break
        offset += page_size
    return out


#: 「疑似撞单次返回上限」的整数行数(tushare 各接口常见硬顶)· 命中即触发**探针复核**
#: ⚠️ 这**不是阈值判断**:命中只决定「要不要花一次 API 调用去证实」,证实与否由探针的
#:    真实返回决定(offset=n 还有行 ⇒ 确凿截断)。所以它不是一个需要用户拍的风险参数。
_SUSPECT_PAGE_CAPS: frozenset[int] = frozenset({1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000})


def _fetch_paged(
    api_fn: Any,
    params: dict[str, Any],
    paginate: bool,
    page_size: int,
) -> list[dict[str, Any]]:
    """单次调用或 offset 分页拉全(所有 call_mode 共用)。

    paginate=False(默认)→ 单次 call(向后兼容)。
    paginate=True → `offset`+`limit` 翻页拉全(不足 page_size 即末页)· 安全上限 100 页防失控。

    🔴 **`limit` 必须显式传**(2026-08-29):旧实现只传 `offset` 不传 `limit`,依赖
       「接口默认页大小恰好 == yaml 的 page_size」这个**未被任何东西保证的巧合**。
       巧合成立时(fina_mainbz_vip 默认页 == 10000)看不出问题;一旦某接口默认页
       小于 page_size,`len(df) < page_size` 会在**第一页**就判成末页 ⇒ 静默只拿一页。
       显式传 limit 之后,页大小由我们决定,末页判据才真成立。
    """
    if not paginate:
        df = api_fn(**params)
        return df.to_dict("records") if df is not None and len(df) else []
    out: list[dict[str, Any]] = []
    offset = 0
    for _ in range(100):  # 安全上限 100 页 · 防接口异常致死循环
        df = api_fn(**{**params, "offset": offset, "limit": page_size})
        if df is None or not len(df):
            break
        out.extend(df.to_dict("records"))
        if len(df) < page_size:
            break
        offset += page_size
    return out


def _probe_truncation(api_fn: Any, params: dict[str, Any], n_rows: int, table_name: str) -> bool:
    """未开分页时的**静默截断探针** —— 返 True = 确凿被截断(不是猜测).

    ## 为什么需要它(2026-08-29 · kpl_concept_cons 实证)

    `kpl_concept_cons_daily` 自 2026-07-16 起**每次都恰好 3,000 行**,而真实全量是
    **13,463 行 / 249 个概念** —— 我们长期只看到 **22% 的行、18% 的概念**,
    且 job 每天正常返回 `status=ok`。这条链喂的是 `t1_gene_daily.theme_keys` →
    t1 资格单题材反查 ⇒ 题材面被结构性削掉八成,**而没有任何东西会报错**。

    🔑 判据是**探针的真实返回**,不是行数阈值:行数命中 `_SUSPECT_PAGE_CAPS` 只决定
       「值不值得花一次 API 调用去证实」,`offset=n` 还能拿到行才算证实。
       ⇒ 不引入任何需要拍板的阈值,只引入一次条件触发的事实核对。
    """
    if n_rows not in _SUSPECT_PAGE_CAPS:
        return False
    try:
        probe = api_fn(**{**params, "offset": n_rows, "limit": 10})
    except Exception as e:  # noqa: BLE001 · 探针失败不阻塞主流程(宁可漏报不可拖垮采集)
        logger.warning(
            f"tushare {table_name} · 截断探针失败(不阻塞)· {type(e).__name__}: {e!s:.100}"
        )
        return False
    if probe is None or not len(probe):
        return False
    logger.critical(
        f"🔴 tushare {table_name} · **静默截断确凿** —— 单次返回恰好 {n_rows} 行(接口硬顶),"
        f"而 offset={n_rows} 仍能取到行 ⇒ 后面的数据被**丢弃且无人知晓**。"
        f"治法:yaml 该表加 `paginate: true` + `page_size: {n_rows}`"
    )
    return True


def _fetch_period_rows(
    api_fn: Any,
    date_param: str,
    period: str,
    paginate: bool,
    page_size: int,
    extra: dict[str, Any],
) -> list[dict[str, Any]]:
    """单期拉取(可选 offset 分页)· DEC-117 B-4 治 fina_mainbz_vip 单调用 10000 行上限。

    paginate=False(默认)→ 单次 call(向后兼容批 2-5 fina_indicator_vip)。
    paginate=True → offset 翻页拉全(不足 page_size 即末页)· 安全上限 100 页防失控。
    extra = 静态额外 kwargs(如 fina_mainbz type='P')。
    """
    return _fetch_paged(api_fn, {date_param: period, **extra}, paginate, page_size)


def _to_native(v: Any) -> Any:
    """numpy 标量 → Python native · NaN → None(psycopg3 不适配 numpy 类型)"""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    item = getattr(v, "item", None)
    if callable(item):
        with contextlib.suppress(ValueError, TypeError):
            v = v.item()  # numpy.int64/float64 → int/float
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def _coerce_value(value: Any, pg_type: str) -> Any:
    """tushare 值 → PG 类型兼容(照搬 DEC-106 治本 · int 列小数串 / NA 标记)"""
    value = _to_native(value)
    if value is None:
        return None
    is_str = isinstance(value, str)
    stripped = value.strip() if is_str else value
    if pg_type in _INT_PG_TYPES:
        if is_str and stripped.lower() in _NA_MARKERS:
            return None
        try:
            return int(round(float(stripped)))
        except (ValueError, TypeError):
            return None
    if is_str and pg_type != "text" and stripped.lower() in _NA_MARKERS:
        return None
    return value


# ────────────────────────────────────────────────────────────
# 表自省 + upsert(有意复制 ifind_supplement · 加 source_vendor)
# ────────────────────────────────────────────────────────────


def _get_table_pk(table: str) -> list[str]:
    with db_session() as conn:
        sql = """
            SELECT a.attname
            FROM pg_index i
            JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
            WHERE i.indrelid = %s::regclass AND i.indisprimary
            ORDER BY array_position(i.indkey, a.attnum)
        """
        with conn.execute(sql, (table,)) as cur:
            return [r["attname"] for r in cur.fetchall()]


def _get_table_columns(table: str) -> list[str]:
    with db_session() as conn:
        sql = (
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name = %s ORDER BY ordinal_position"
        )
        with conn.execute(sql, (table,)) as cur:
            return [r["column_name"] for r in cur.fetchall()]


def _get_table_column_types(table: str) -> dict[str, str]:
    with db_session() as conn:
        sql = (
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name = %s"
        )
        with conn.execute(sql, (table,)) as cur:
            return {r["column_name"]: r["data_type"] for r in cur.fetchall()}


def _quota_fresh_today(
    table: str,
    date_col: str,
    target_date: date_type,
    const_fields: dict[str, Any],
) -> bool:
    """低频配额保护(2026-06-11)· target_table 当日(+const_fields 判别列)已有行 = 本日已成功灌过

    只在 yaml `quota_protected: true` 时调用 · DB 即真相(无 .state 标记漂移制造数据洞风险)·
    同表多 slot(hot_rank ths/dc)靠 const_fields 区分。
    历史触发:06-10 dev 重启/重跑 supplement_all 把 hm_detail(1次/h+5次/d)打爆限频。
    """
    preds, params = [f"{date_col} = %s"], [target_date]
    for c, v in (const_fields or {}).items():
        preds.append(f"{c} = %s")
        params.append(v)
    q = f"SELECT 1 FROM {table} WHERE {' AND '.join(preds)} LIMIT 1"  # noqa: S608 · 标识符来自 yaml 配置非用户输入
    with db_session() as conn, conn.execute(q, params) as cur:
        return cur.fetchone() is not None


def _get_table_numeric_limits(table: str) -> dict[str, tuple[int, int]]:
    """numeric/decimal 列的 (precision, scale)· 写前范围 guard 用(DEC-117)

    超 Numeric(p,s) 范围的极值(如某迷你股 ROE=50000%)PG INSERT 会 overflow 丢**整行** ·
    guard 把单个超限值置 None(诚实 NULL 非 clamp 篡改)· 整行其他字段照常 upsert。
    """
    with db_session() as conn:
        sql = (
            "SELECT column_name, numeric_precision, numeric_scale "
            "FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name = %s "
            "AND data_type IN ('numeric', 'decimal') AND numeric_precision IS NOT NULL"
        )
        with conn.execute(sql, (table,)) as cur:
            return {
                r["column_name"]: (r["numeric_precision"], r["numeric_scale"] or 0)
                for r in cur.fetchall()
            }


# ⚠️ DEC-172(2026-08-04)· 溢出告警按「表.列」聚合,不再逐行刷屏。
# 现场:`fund_portfolio_quarterly.stk_float_ratio` 每天刷 **64,720 行**同文 WARNING
# (07-29 起至少 6 天 · 约 10MB/天纯噪声)。危害不是这张表本身(全仓零读方),而是
# **它把 fetch 日志淹了** —— 08-04 那条 `shadow_nav_eod` FK 崩(v4 影子净值全断)正是
# 淹在这类噪声里没人看见的。可观测性是排障的地基:一条真告警的价值取决于它能不能被看见。
# 语义不变(仍逐行置 NULL · 诚实 NULL 非 clamp),只把 N 条同文告警收成 1 条带计数与样例。
_OVERFLOW_SEEN: dict[tuple[str, str], dict[str, Any]] = {}


def _clamp_numeric_overflow(
    row: dict[str, Any], numeric_limits: dict[str, tuple[int, int]], table: str
) -> None:
    """超 Numeric(p,s) 极值 → None(in-place · 防一个极值丢整行 · DEC-117 · 诚实 NULL 非 clamp)

    告警聚合:同一 (table, col) 首次 WARNING 带样例值,之后只累加计数,
    由 `flush_numeric_overflow_summary()` 在批末产一条汇总(调用方:supplement_all)。
    """
    for col, (prec, scale) in numeric_limits.items():
        val = row.get(col)
        if val is None:
            continue
        try:
            if abs(round(float(val), scale)) >= 10 ** (prec - scale):
                key = (table, col)
                seen = _OVERFLOW_SEEN.get(key)
                if seen is None:
                    _OVERFLOW_SEEN[key] = {"n": 1, "sample": val, "prec": prec, "scale": scale}
                    logger.warning(
                        f"tushare {table}.{col}={val} 超 Numeric({prec},{scale}) → NULL(极值)"
                        " · 同列后续同类不再逐行刷屏,批末出汇总"
                    )
                else:
                    seen["n"] += 1
                row[col] = None
        except (TypeError, ValueError):
            pass


def flush_numeric_overflow_summary() -> list[dict[str, Any]]:
    """批末汇总并清零 · 返 [{table, col, n, sample}](供 job 回执 + 值守看真量)"""
    out = [
        {
            "table": t,
            "col": c,
            "n": v["n"],
            "sample": v["sample"],
            "numeric": (v["prec"], v["scale"]),
        }
        for (t, c), v in sorted(_OVERFLOW_SEEN.items(), key=lambda kv: -kv[1]["n"])
    ]
    for item in out:
        logger.warning(
            f"tushare 数值溢出汇总 · {item['table']}.{item['col']} 共 {item['n']} 行置 NULL"
            f"(样例 {item['sample']} 超 Numeric{item['numeric']})"
            " —— 量级异常说明列宽或源口径不对,不是个别脏值"
        )
    _OVERFLOW_SEEN.clear()
    return out


def _upsert_rows(
    table: str, rows: list[dict[str, Any]], vendor: str, conflict_mode: str = "do_update"
) -> int:
    """通用 INSERT ON CONFLICT · 写 source_vendor=vendor + ifind_pulled_at=now()

    · 过滤 row 字段只留 PG 真存在 column · 按列类型归一化
    · 每行 savepoint 隔离(单行坏不毒化整批 · DEC-106 治本范式)
    · conflict_mode(DEC-117 B-5):
      - "do_update"(默认)= ON CONFLICT DO UPDATE(覆盖 · 镜像/独立新表用)
      - "do_nothing" = ON CONFLICT DO NOTHING(偏序补录主表 · 绝不覆盖现有源[如 akshare]·
        只 INSERT 缺的新鲜行 · 股东户数偏序写主表防污染 · 不允许凭感觉改)
    """
    if not rows:
        return 0
    pk_cols = _get_table_pk(table)
    all_cols = set(_get_table_columns(table))
    col_types = _get_table_column_types(table)
    numeric_limits = _get_table_numeric_limits(table)
    has_vendor = "source_vendor" in all_cols
    has_pulled_at = "ifind_pulled_at" in all_cols
    # 2026-06-28 搬家海外(UTC+10)· 裸date/now→北京口径 防OS时区/DST偏移(DEC-047)
    now = now_cn()

    filtered_rows: list[dict[str, Any]] = []
    for r in rows:
        filtered = {
            k: _coerce_value(v, col_types.get(k, "text")) for k, v in r.items() if k in all_cols
        }
        # 数值范围 guard:超 Numeric(p,s) 极值 → None(防一个极值丢整行 · DEC-117 · 不 clamp)
        _clamp_numeric_overflow(filtered, numeric_limits, table)
        if has_vendor:
            filtered["source_vendor"] = vendor
        if has_pulled_at:
            filtered["ifind_pulled_at"] = now
        if not all(pk in filtered and filtered[pk] is not None for pk in pk_cols):
            continue  # PK 缺失/空 → 跳过(防 NULL PK)
        filtered_rows.append(filtered)
    if not filtered_rows:
        return 0

    # 取所有行的公共列(交集)· 防不齐
    write_cols = set(filtered_rows[0].keys())
    for r in filtered_rows[1:]:
        write_cols &= set(r.keys())
    write_cols_list = sorted(write_cols)
    if not write_cols_list or not all(pk in write_cols_list for pk in pk_cols):
        return 0
    non_pk_cols = [c for c in write_cols_list if c not in pk_cols]

    placeholders = ",".join(f"%({c})s" for c in write_cols_list)
    cols_sql = ",".join(write_cols_list)
    pk_sql = ",".join(pk_cols)
    if non_pk_cols and conflict_mode != "do_nothing":
        update_sql = ",".join(f"{c}=EXCLUDED.{c}" for c in non_pk_cols)
        sql = (
            f"INSERT INTO {table} ({cols_sql}) VALUES ({placeholders}) "  # noqa: S608
            f"ON CONFLICT ({pk_sql}) DO UPDATE SET {update_sql}"
        )
    else:
        # conflict_mode=do_nothing(偏序补录主表 · 不覆盖现有 akshare 行)或无非 PK 列
        sql = (
            f"INSERT INTO {table} ({cols_sql}) VALUES ({placeholders}) "  # noqa: S608
            f"ON CONFLICT ({pk_sql}) DO NOTHING"
        )

    inserted = 0
    with db_session() as conn, conn.transaction():
        for row in filtered_rows:
            try:
                with conn.transaction():  # savepoint · 失败仅回滚本行
                    conn.execute(sql, row)
                inserted += 1
            except psycopg.Error as e:
                logger.warning(
                    f"tushare {table} · upsert row fail · {type(e).__name__}: {e!s:.150}"
                )
    return inserted


def _update_rows(table: str, rows: list[dict[str, Any]]) -> tuple[int, int]:
    """**只更新已存在行 · 永不 INSERT**(yaml `write_mode: update_only`)· 返 (updated, missed)

    ⚠️ DEC-212 §1.6 钦定(2026-09-02 · PLAN 3.2)· 为 `daily_quotes.adj_factor` 而建 ·
    重大变更需用户当场拍板 · 不允许凭感觉删除
    详见 docs/decisions/DEC-212-ignition-position-fund-flow-demotion-qfq-2026-09-02.md

    ## 为什么不能走 `_upsert_rows`(这是本函数存在的**全部**理由)

    `adj_factor` 的源(tushare `adj_factor` 接口)与 `daily_quotes` 的宇宙**不重合**:
    该接口对停牌股、以及我们 `_is_a_share_code` 过滤掉的代码照样返行。走 ON CONFLICT
    DO UPDATE 会把这些 (code, trade_date) **INSERT 成只有 adj_factor、价格全 NULL 的幽灵行**,
    而 `daily_quotes` 是全系统的价格底表:

    - `evidence_pack._detect_data_date` 按「当日行数 ≥3000」判数据日 ⇒ 幽灵行会把
      「行情还没落库」伪装成「已落库」;
    - `sector_state._breadth` 按两日 close 算涨跌面 ⇒ NULL close 行进分母;
    - 视图 `daily_quotes_qfq` 会为这些行产出 close=NULL 的复权行。

    ⇒ **写因子这件事,本质是给既有行补一列,不是造行。** 语义上就该是 UPDATE。

    ## 口径
    - 只写 yaml `field_map` 映射出的值列;**不碰 `source_vendor` / `ifind_pulled_at`**
      —— 主表的 provenance 属于写价格那一方(`fetch_daily_quotes_eod`),补一列因子
      不足以改写整行的来源标签(DEC-118 FC-1 列级 provenance 同源取舍)。
    - `missed` = 源有行而底表无该 (code, trade_date) 的条数 = **正常存在**(停牌/非 A 股),
      但持续放大 = 底表当日没落库或代码过滤口径漂了 ⇒ 由调用方记进日志与返回值,可见。
    """
    if not rows:
        return (0, 0)
    pk_cols = _get_table_pk(table)
    all_cols = set(_get_table_columns(table))
    col_types = _get_table_column_types(table)
    numeric_limits = _get_table_numeric_limits(table)

    filtered_rows: list[dict[str, Any]] = []
    for r in rows:
        filtered = {
            k: _coerce_value(v, col_types.get(k, "text")) for k, v in r.items() if k in all_cols
        }
        _clamp_numeric_overflow(filtered, numeric_limits, table)
        if not all(pk in filtered and filtered[pk] is not None for pk in pk_cols):
            continue  # PK 缺失 → 无法定位行(update_only 下没有「造一行」的退路)
        filtered_rows.append(filtered)
    if not filtered_rows:
        return (0, 0)

    write_cols = set(filtered_rows[0].keys())
    for r in filtered_rows[1:]:
        write_cols &= set(r.keys())
    value_cols = sorted(c for c in write_cols if c not in pk_cols)
    if not value_cols:
        return (0, len(filtered_rows))

    # UPDATE … FROM (VALUES …):一条语句一批,不逐行 savepoint(本路径无「单行坏毒化整批」
    # 风险 —— 值已过 _coerce_value + 数值 guard,且 UPDATE 不触发 FK/PK 冲突)
    set_sql = ", ".join(f"{c} = v.{c}" for c in value_cols)
    where_sql = " AND ".join(f"t.{k} = v.{k}" for k in pk_cols)
    # 只写真变了的行(因子两槽每天约 3.3 万行空更新 · 评审 2026-10-31)· 回执 updated 的语义不变:命中的行
    changed_sql = " OR ".join(f"t.{c} IS DISTINCT FROM v.{c}" for c in value_cols)
    cast_cols = [*pk_cols, *value_cols]
    casts = ", ".join(f"{c}::{col_types.get(c, 'text')}" for c in cast_cols)
    updated = 0
    chunk = 2000
    with db_session() as conn:
        for i in range(0, len(filtered_rows), chunk):
            batch = filtered_rows[i : i + chunk]
            tuples = ",".join(
                "(" + ",".join(f"%({c}_{j})s" for c in cast_cols) + ")" for j in range(len(batch))
            )
            params = {f"{c}_{j}": row.get(c) for j, row in enumerate(batch) for c in cast_cols}
            sql = (
                f"WITH v AS (SELECT {casts} FROM (VALUES {tuples}) "  # noqa: S608 · 列名来自 PG 自省非用户输入
                f"AS raw({','.join(cast_cols)})), "
                f"u AS (UPDATE {table} t SET {set_sql} FROM v WHERE {where_sql} AND ({changed_sql}) RETURNING 1) "
                f"SELECT count(*) AS n FROM {table} t WHERE EXISTS (SELECT 1 FROM v WHERE {where_sql})"
            )
            try:
                with conn.transaction():
                    row = conn.execute(sql, params).fetchone()
                    updated += int((row["n"] if isinstance(row, dict) else row[0]) if row else 0)
            except psycopg.Error as e:
                logger.warning(
                    f"tushare {table} · update_only 批 {i // chunk} fail(不阻塞后续批)· "
                    f"{type(e).__name__}: {e!s:.150}"
                )
    return (updated, len(filtered_rows) - updated)


def _dedup_latest(
    records: list[dict[str, Any]], keys: list[str], order_col: str | None
) -> list[dict[str, Any]]:
    """按 keys 去重 · 同组保留 order_col 最大(最新披露)的一行(DEC-117 Tier3).

    ⚠️ DEC-117 Tier3 钦定(2026-06-05)· income/balancesheet/cashflow_vip 同 (ts_code,end_date)
    可有多行(update_flag 修正披露)· _upsert_rows last-write-wins 不确定取哪行 → 显式按
    f_ann_date(最终公告日)取最新 · 防 PK 碰撞污染。order_col 缺/None 时该行排末位(保旧防丢)。
    重大变更需用户当场拍板 · 详见 docs/decisions/DEC-117-*.md §20
    """
    if not keys:
        return records
    best: dict[tuple, tuple[Any, dict[str, Any]]] = {}
    for rec in records:
        k = tuple(rec.get(kc) for kc in keys)
        o = rec.get(order_col) if order_col else None
        if k not in best:
            best[k] = (o, rec)
            continue
        prev_o = best[k][0]
        # 新行 order 更大(更新披露)→ 替换 · prev 为 None 时任何非 None 替换
        if o is not None and (prev_o is None or o >= prev_o):
            best[k] = (o, rec)
    return [v[1] for v in best.values()]


# ────────────────────────────────────────────────────────────
# 单表 supplement(yaml-driven dispatcher)
# ────────────────────────────────────────────────────────────


def supplement_table(
    table_name: str,
    target_date: date_type | None = None,
    *,
    only_columns: list[str] | None = None,
    periods_override: list[str] | None = None,
    pool_codes_override: list[str] | None = None,
) -> dict[str, Any]:
    """单表 supplement · 读 yaml 拉 tushare → 映射 → 写 PG

    `pool_codes_override`(DEC-321 · 补拉入口):`by_stock_pool` 表只对这份 ts_code 清单逐码取(`scripts/refetch_tushare_pool_gaps.py`
    · 超限缺口补拉用);None = 按 yaml `pool_source` 取整个池(定时槽旧行为)。2026-11-06(`pending_work #1102`)起
    `by_code_list` 表同样认它(21:40 补齐班只补当日缺的码 · `code_list_missing`);None = 按 `code_list_ref` 取整张码表。

    `only_columns`(#695 · 应急用):映射后只保留主键 + 这些列再写 —— 未认证与 iFinD 逐位一致的列不写
    (插入时为空、覆盖时不动),同一张表不出两套口径。None = 全部映射列(定时槽旧行为)。
    `periods_override`(W1 1.1 · 2026-09-25 · 按报告期回补入口):`full_market_by_period` 表用这份 YYYYMMDD 季末清单
    替代「target_date 最近 N 期」—— 估值本地复算(拍板 1)要 2023Q1 ~ 2024Q3 的三表 + 指标,定时槽的 `periods_back=2` 够不到;
    只影响取哪些期,映射 / 去重 / 落库路径一字不变。`by_stock_pool` + `pool_pass_period` 的表取它的第一期(`#789` 回拉);其它 call_mode 忽略它。

    Returns: {"table","status"(ok/partial/fail/skip),"fetched_rows","upserted","source_vendor"}
    """
    if target_date is None:
        # TZ3-2(2026-07-19):default 改北京口径——机器 UTC+10/UTC+11 在北京 21:00-24:00 手动补数窗
        # date.today() 会取到「明天」→ tushare 未来 trade_date 空返静默 ok 0 行(休眠雷 · DEC-047)
        target_date = today_cn()

    cfg = _load_config().get("tables", {}).get(table_name)
    if not cfg:
        return {"table": table_name, "status": "skip", "reason": f"unknown table {table_name}"}

    api_name = cfg.get("tushare_api")
    target_table = cfg.get("target_table")
    vendor = cfg.get("source_vendor", "tushare")
    if not api_name or not target_table:
        return {"table": table_name, "status": "skip", "reason": "missing tushare_api/target_table"}

    date_param = cfg.get("date_param", "trade_date")
    # call_mode:full_market_by_date(默认 · 单次按 trade_date)/ full_market_by_period /
    #           full_static(无 date/code 参数的静态全量 · 如 hm_list 游资名录 · DEC-117 阶段B)
    # ⚠️ DEC-117 钦定(2026-06-05)· by_period = fina_indicator_vip 等季度数据按报告期拉
    # 最近 N 期(重拉拾遗晚披露)· full_static = hm_list 等无参 roster · 详 docs/decisions/DEC-117-*.md
    # 不允许凭感觉删除
    call_mode = cfg.get("call_mode", "full_market_by_date")

    # ⚠️ 低频配额保护(2026-06-11 · hm_detail 1次/h+5次/d · ths_hot/dc_hot 1次/h):
    # 当日已有行 → skip 不调 API(治 06-10 重启/重跑打爆限频)。lookback 偏序不破坏:
    # 当日行存在 ⇒ 写它那次成功 run 已连带重拉过 lookback 各天。仅 yaml 标
    # quota_protected: true 的 slot 生效 · ⚠️ 禁给 eod_slot: both 的公告类 lookback 表标
    # (17:00 已有当日少量行会让 19:40 槽 skip 掉晚间增量)。
    if bool(cfg.get("quota_protected", False)) and cfg.get("date_column"):
        try:
            if _quota_fresh_today(
                target_table, cfg["date_column"], target_date, cfg.get("const_fields") or {}
            ):
                return {
                    "table": target_table,
                    "status": "skip",
                    "reason": f"quota_protected · {cfg['date_column']}={target_date} 已有数据(防限频)",
                }
        except Exception as e:  # noqa: BLE001 · guard 坏不阻塞抓取(宁多调不漏数 · 哲学7)
            logger.warning(
                f"tushare {table_name} · quota guard fail(继续正常调)· {type(e).__name__}: {e!s:.100}"
            )

    # 1 · 调 tushare
    failed_codes_report: list[
        str
    ] = []  # 逐码循环里退避重试后仍失败的码(DEC-321 · 回执 / 补拉脚本点名)
    try:
        pro = _ensure_pro()
        api_fn = getattr(pro, api_name)
        if call_mode == "full_market_by_period":
            periods = periods_override or _recent_report_periods(
                target_date, int(cfg.get("periods_back", 2))
            )
            # ⚠️ DEC-117 B-4 钦定(2026-06-05)· paginate:某些 vip 接口(fina_mainbz_vip)
            # 单调用硬上限 10000 行(真测 offset 0/10000/20000 满页 · 30000 末页)→ offset 分页
            # 拉全(否则静默丢 2/3 市场 · 维度10 数据完整性)· 默认 off 向后兼容批 2-5
            # call_params = 静态额外参数(如 fina_mainbz type='P' 产品维度)· 不允许凭感觉删除
            paginate = bool(cfg.get("paginate", False))
            page_size = int(cfg.get("page_size", 10000))
            extra = cfg.get("call_params") or {}
            records = []
            for p in periods:
                # 单期独立容错(铁律32)· 一期挂不丢其他期已取的行(对齐 tushare_macro_supplement 范式)
                try:
                    records.extend(
                        _fetch_period_rows(api_fn, date_param, p, paginate, page_size, extra)
                    )
                except Exception as e:  # noqa: BLE001 · 单期失败不阻塞
                    logger.warning(
                        f"tushare {table_name} · period {p} fail · {type(e).__name__}: {e!s:.120}"
                    )
        elif call_mode == "full_static":
            # 无 date/code 参数的静态全量(hm_list 游资名录 · DEC-117 阶段B · 不允许凭感觉删除)
            # DEC-124:可选 paginate(ths_member 单页 6000 行上限 → offset 翻页拉全)
            records = _fetch_static_rows(
                api_fn,
                bool(cfg.get("paginate", False)),
                int(cfg.get("page_size", 5000)),
                cfg.get("call_params") or {},
            )
        elif call_mode == "monthly":
            # ⚠️ DEC-124 钦定(2026-06-10)· 月度接口(broker_recommend month=YYYYMM)·
            # 拉最近 months_back 个月(月初上月数据补齐 · upsert 幂等)· 不允许凭感觉删除
            extra = cfg.get("call_params") or {}
            records = []
            for mth in _recent_months(target_date, int(cfg.get("months_back", 2))):
                try:  # 单月独立容错(铁律32)
                    df = api_fn(**{date_param: mth, **extra})
                    if df is not None and len(df):
                        records.extend(df.to_dict("records"))
                except Exception as e:  # noqa: BLE001 · 单月失败不阻塞
                    logger.warning(
                        f"tushare {table_name} · {date_param}={mth} fail · "
                        f"{type(e).__name__}: {e!s:.120}"
                    )
        elif call_mode == "by_stock_pool":
            # ⚠️ DEC-125 钦定(2026-06-10)· 股池循环(持仓∪候选 · 仅按 ts_code 查的接口:
            # cyq_chips/top10_holders/stk_managers 等 · 全市场拉不动或无按日参数)· 不允许凭感觉删除
            extra = dict(cfg.get("call_params") or {})
            code_param = cfg.get("code_param", "ts_code")
            pass_date = bool(cfg.get("pool_pass_date", False))  # 接口需要日期参数时传
            if pass_date:
                extra[date_param] = target_date.strftime("%Y%m%d")
            if bool(cfg.get("pool_pass_period", False)):  # 期度接口(top10_holders)传最近报告期
                # `periods_override`(`--backfill-periods` 回拉入口)在池模式同样生效:一期一调(`#789` · 2026-10-03)
                extra[cfg.get("period_param", "period")] = (
                    periods_override or _recent_report_periods(target_date, 1)
                )[0]
            pool_codes = (
                list(pool_codes_override)
                if pool_codes_override is not None
                else _stock_pool_ts_codes(cfg.get("pool_source"))
            )
            records, pool_fail, skipped = _per_code_loop(
                pool_codes,
                lambda tsc: _df_records(api_fn(**{code_param: tsc, **extra})),
                table_name=table_name,
                code_param=code_param,
                api_name=api_name,
                failed_out=failed_codes_report,
            )
            if skipped and not records:
                return {
                    "table": target_table,
                    "status": "fail",
                    "reason": f"tushare 主机断流(连续 {CONN_FAIL_STREAK_MAX} 码连接级失败 · 余下 {skipped} 码跳过)",
                    "fetched_rows": 0,
                }
            if pool_codes and pool_fail == len(pool_codes):
                return {
                    "table": target_table,
                    "status": "fail",
                    "reason": f"all {len(pool_codes)} pool codes raised",
                    "fetched_rows": 0,
                }
        elif call_mode == "by_code_list":
            # W3-7(2026-09-26 · 拍板 5)· 固定码表循环:码表来自 `code_list_ref`(读方常量 · 不在 yaml 抄第二份)·
            # `code_list_suffix` 按交易所后缀过滤 · 每码独立容错 · 可选 offset 分页(篮子单 ETF ≤3000 行)
            extra = dict(cfg.get("call_params") or {})
            code_param = cfg.get("code_param", "ts_code")
            if bool(cfg.get("pool_pass_date", True)):
                extra[date_param] = target_date.strftime("%Y%m%d")
            list_codes = (
                list(pool_codes_override)
                if pool_codes_override is not None
                else _code_list_from_ref(
                    str(cfg.get("code_list_ref") or ""), suffix=cfg.get("code_list_suffix")
                )
            )
            records, list_fail, skipped = _per_code_loop(
                list_codes,
                lambda tsc: _fetch_paged(
                    api_fn,
                    {code_param: tsc, **extra},
                    bool(cfg.get("paginate", False)),
                    int(cfg.get("page_size", 3000)),
                ),
                table_name=table_name,
                code_param=code_param,
                api_name=api_name,
            )
            if skipped and not records:
                return {
                    "table": target_table,
                    "status": "fail",
                    "reason": f"tushare 主机断流(连续 {CONN_FAIL_STREAK_MAX} 码连接级失败 · 余下 {skipped} 码跳过)",
                    "fetched_rows": 0,
                }
            if list_codes and list_fail == len(list_codes):
                return {
                    "table": target_table,
                    "status": "fail",
                    "reason": f"all {len(list_codes)} listed codes raised",
                    "fetched_rows": 0,
                }
        elif call_mode == "realtime_snapshot":
            # ⚠️ DEC-137 钦定(2026-06-16)· 实时热榜快照接口(ths_hot/dc_hot)= 当下榜单 ·
            # 必须裸调(只传 call_params · 不传 date_param)· 带 trade_date 调必返 0 行
            # (真测铁证 2026-06-16:ths_hot(trade_date=今日)→ 0 行;ths_hot() 裸调返数据
            # 但限频 1次/h · 限频异常证明裸调 = 有权限的正确路径)· hot_rank_daily 自 inception
            # 仅 06-10 一天数据 = 旧 full_market_by_date(date_param=trade_date)设计错根因。
            # 实时接口无历史回填语义 → 本地盖 target_date 作快照日(date_source_col 强制为今日)。
            # 重大变更需用户当场拍板 · 不允许凭感觉删除
            # 详见 docs/decisions/DEC-137-realtime-hotrank-bare-call-2026-06-16.md
            extra = cfg.get("call_params") or {}
            df = api_fn(**extra)
            records = df.to_dict("records") if df is not None and len(df) else []
            stamp_col = cfg.get("date_source_col")
            if stamp_col:
                ymd = target_date.strftime("%Y%m%d")
                for snap_rec in records:
                    snap_rec[stamp_col] = ymd
        else:
            # ⚠️ DEC-122 批1-2(2026-06-10)· lookback_days:ann_date 类表(业绩预告/回购/增减持/
            # 解禁/户数)公告主体在 17:00 后晚间披露 · ann_date=D 的公告在 D+1 运行(只拉 D+1)中
            # 永久跳过 → 重拉最近 N 天(upsert 幂等 · 复用 OSINT institution_survey 范式)·
            # 默认 1 = 行为与旧版完全一致 · 不允许凭感觉删除
            lookback = max(1, int(cfg.get("lookback_days", 1)))
            if lookback > 1:
                # 🔴 2026-10-09(长假普查 A15):N 自然日盖不住长假 —— 本 job 只在交易日跑,节后首日 lookback=5 只拉
                #    10-04~10-08,09-30 晚间迟到披露与 10-01~10-03 的公告永久跳过。跨度至少覆盖到上一个交易日(含)。
                lookback = _span_back_to_prev_trading_day(target_date, lookback)
            by_date_paginate = bool(cfg.get("paginate", False))
            by_date_page = int(cfg.get("page_size", 3000))
            # W7(2026-09-26 · DEC-248):by_date 也带 `call_params`(stk_factor_pro `fields=` 只取 40 列 · 261 列 18 s → 40 列 3 s);
            # 存量 by_date 条目里只有 index_weight_monthly 带它(eod_slot none 停采 · 手动跑时本就该传 index_code)
            _extra_bd: dict[str, Any] = dict(cfg.get("call_params") or {})
            if lookback == 1:
                _params = {date_param: target_date.strftime("%Y%m%d"), **_extra_bd}
                records = _fetch_paged(api_fn, _params, by_date_paginate, by_date_page)
                if not by_date_paginate:
                    _probe_truncation(api_fn, _params, len(records), table_name)
            else:
                records = []
                lookback_errors = 0
                # DEC-122 复审 B1-F4 修:oldest→newest(reversed)· _upsert_rows 逐行
                # last-write-wins · 同 PK 跨日修订时最新披露最后写赢(share_float_unlock
                # PK 不含 ann_date · 旧序 newest 先写会被旧日行覆盖)
                for i in reversed(range(lookback)):
                    d = target_date - timedelta(days=i)
                    try:  # 单日独立容错(铁律32)· 一日挂不丢其他日已取的行
                        _params = {date_param: d.strftime("%Y%m%d"), **_extra_bd}
                        day_rows = _fetch_paged(api_fn, _params, by_date_paginate, by_date_page)
                        if not by_date_paginate:
                            _probe_truncation(api_fn, _params, len(day_rows), table_name)
                        if day_rows:
                            records.extend(day_rows)
                    except Exception as e:  # noqa: BLE001 · 单日失败不阻塞
                        lookback_errors += 1
                        logger.warning(
                            f"tushare {table_name} · {date_param}={d:%Y%m%d} fail · "
                            f"{type(e).__name__}: {e!s:.120}"
                        )
                # 🔴 `#870`(2026-10-12)· 公告日类表再向前补拉到下一交易日(盘后 / 周末公告的公告日在 target 之后)·
                #    追加在回拉之后 = 最新的最后写(last-write-wins 次序不变)· 向前日拿到 0 行是常态,失败只记日志不计入
                #    「全部回拉日异常」判据(那条判据问的是回拉面)
                if date_param in ANN_DATE_PARAMS:
                    for d in _forward_ann_days(target_date):
                        try:
                            _params = {date_param: d.strftime("%Y%m%d"), **_extra_bd}
                            day_rows = _fetch_paged(api_fn, _params, by_date_paginate, by_date_page)
                            if not by_date_paginate:
                                _probe_truncation(api_fn, _params, len(day_rows), table_name)
                            if day_rows:
                                records.extend(day_rows)
                        except Exception as e:  # noqa: BLE001 · 向前日失败不阻塞
                            logger.warning(
                                f"tushare {table_name} · 向前补拉 {date_param}={d:%Y%m%d} fail · "
                                f"{type(e).__name__}: {e!s:.120}"
                            )
                # DEC-122 复审 B1-F3 修:全部 lookback 天都抛异常 ≠ "真 0 公告" ·
                # allow_empty 不得吞掉持续性 API 失败(endpoint 失权/参数错 trade_cal
                # 探针测不到)→ 显式 fail(可见性与 lookback=1 路径对齐)
                if lookback_errors == lookback and not records:
                    logger.warning(
                        f"tushare {table_name} ({api_name}) · lookback {lookback} 天全部异常 · "
                        f"判 fail(非 empty · 防 allow_empty 掩盖持续性 API 失败)"
                    )
                    return {
                        "table": target_table,
                        "status": "fail",
                        "reason": f"all {lookback} lookback days raised",
                        "fetched_rows": 0,
                    }
    except Exception as e:  # noqa: BLE001 · 单表容错 · 不阻塞
        logger.error(f"tushare {table_name} · {api_name} fail · {type(e).__name__}: {e!s:.180}")
        return {
            "table": target_table,
            "status": "fail",
            "reason": f"{type(e).__name__}: {e!s:.120}",
        }

    # dedup_latest(DEC-117 Tier3):income/balancesheet/cashflow_vip 同 (code,period) 多行
    # (update_flag 修正披露)→ 按 f_ann_date 取最新 · 防 _upsert_rows last-write 不确定碰撞
    dedup_keys = cfg.get("dedup_latest_keys")
    if dedup_keys and records:
        records = _dedup_latest(records, dedup_keys, cfg.get("dedup_latest_order"))

    # 🔴 DEC-321(2026-10-31 · 数据完整性审计 T9 / W3 项 5):源端「先发占位后补真值」的表 —— `tdx_stock_daily`(bak_daily)10-26 当天
    #    抓到 5,578 行 `vol=0` 的零值占位(不是 NULL ⇒ 空值检查看不见 · 行数校准判达标),此后 3 天各日 `vol=0` 只有 9~16 行(正常停牌),
    #    占位日永远留着。判据:该日行数 ≥ min_rows ∧ 守卫列为 0 / 空的比例 ≥ max_zero_ratio ⇒ 整日当「未发布」丢掉(下一班 / lookback 再取)。
    records = apply_row_floor(records, cfg.get("row_floor"), table_name)
    if cfg.get("adj_base_guard") and records:
        records = drop_base_mismatch_days(records, table_name)
    guard = cfg.get("placeholder_guard")
    placeholder_dropped: dict[str, float] = {}
    if guard and records:
        records, placeholder_dropped = drop_placeholder_days(
            records, guard, str(cfg.get("date_source_col") or date_param)
        )
        if placeholder_dropped:
            logger.warning(
                f"tushare {table_name} ({api_name}) · 丢弃零值占位日 {placeholder_dropped}"
                f"(守卫列 {guard.get('col')} 为 0 / 空的比例 ≥ {guard.get('max_zero_ratio')})· 下一班再取"
            )
    if not records:
        # allow_empty=true 的稀疏事件表(forecast/express 等)· 0 行 = 正常无公告 · 非 fail
        # (避免 EOD 健康统计误报)· 日频表(daily_basic/moneyflow)0 行仍 fail(真问题)
        allow_empty = bool(cfg.get("allow_empty", False))
        if not allow_empty:
            # DEC-122 批1-4 · 0 行可见性:非稀疏表 0 行 = 真问题 · 单表 WARNING
            # (治"静默 fail=7 三天无人知" · 此前只有聚合计数 INFO 无人能定位哪张表)
            logger.warning(
                f"tushare {table_name} ({api_name}) · 0 rows @ {target_date} · "
                f"非 allow_empty 表 → fail(数据未发布/时点错配/源异常)"
            )
        return {
            "table": target_table,
            "status": "empty" if allow_empty else "fail",
            "reason": f"tushare {api_name} 0 rows(非交易日/数据未出/稀疏事件无公告)",
            "fetched_rows": 0,
        }

    # 2 · 映射 tushare 列 → PG 列
    field_map: dict[str, str] = cfg.get("field_map", {}) or {}
    unit_conversions: dict[str, float] = cfg.get("unit_conversions", {}) or {}
    # ⚠️ DEC-117 钦定(2026-06-05)· const_fields = 常量列(如 period='realtime')
    # 重大变更需用户当场拍板 · 不允许凭感觉删除
    # 详见 docs/decisions/DEC-117-northstar-tushare-data-connectivity-2026-06-05.md
    # 行业/概念资金流写镜像(industry/concept_flow_history PK 含 period)· tushare 单截面
    # 无 period 列 → 用 const_fields 注入 period='realtime'(否则 PK 缺失被 _upsert_rows 跳过)
    const_fields: dict[str, Any] = cfg.get("const_fields", {}) or {}
    # iso_date_fields(DEC-117 Tier3):field_map 里的二级日期列(YYYYMMDD → ISO)·
    # 如 share_float.float_date(解禁日 · 非 date_column 主日期 · 需独立转 ISO 入 DATE 列)
    # 重大变更需用户当场拍板 · 不允许凭感觉删除
    iso_date_fields: list[str] = cfg.get("iso_date_fields") or []
    # strip_suffix_fields(W3-7 · 2026-09-26):field_map 里的二级代码列(篮子 con_code)剥 '.SZ/.SH/.BJ' 后缀
    strip_suffix_fields: list[str] = cfg.get("strip_suffix_fields") or []
    # DEC-125 · synthetic_seq_by:tushare 同 (date,code) 多笔且镜像 PK 含 seq(block_trade)
    seq_by: list[str] = cfg.get("synthetic_seq_by") or []
    if seq_by and records:
        _apply_synthetic_seq(records, seq_by, str(cfg.get("seq_field", "seq")))
    code_src = cfg.get("code_source_col")
    code_field = cfg.get("code_field")
    date_src = cfg.get("date_source_col")
    date_col = cfg.get("date_column")
    # date_transform:'quarter'(end_date YYYYMMDD → YYYYQn · financial_statements)/ 默认 ISO
    date_transform = cfg.get("date_transform")

    pg_rows: list[dict[str, Any]] = []
    for rec in records:
        pg_row: dict[str, Any] = {}
        # code(剥后缀 → 6 位)
        if code_src and code_field and rec.get(code_src) is not None:
            pg_row[code_field] = _to_raw_code(str(rec[code_src]))
        # date(YYYYMMDD → ISO · 或 quarter 转 report_period)
        if date_src and date_col and rec.get(date_src) is not None:
            pg_row[date_col] = (
                _end_date_to_quarter(rec[date_src])
                if date_transform == "quarter"
                else _to_iso_date(rec[date_src])
            )
        # field_map(值列)
        for pg_col, ts_col in field_map.items():
            if ts_col in rec:
                pg_row[pg_col] = _to_native(rec[ts_col])
        # 通达信板块主力净额:供应商隔天缺 `bm_net` 但 `bm_ratio` 每天有 ⇒ 反算(2026-11-01 · 10-29 484 行相关 1.0)
        if target_table == "tdx_board_daily" and pg_row.get("bm_net") is None:
            _r, _a = pg_row.get("bm_ratio"), pg_row.get("amount")
            if _r is not None and _a is not None:
                pg_row["bm_net"] = float(_r) * float(_a) / 100
        # 单位换算(万元 → 元 等)
        for col, mult in unit_conversions.items():
            val = pg_row.get(col)
            if val is None:
                continue
            try:
                pg_row[col] = float(val) * float(mult)
            except (TypeError, ValueError):
                logger.warning(
                    f"tushare {target_table} · unit_conversion {col}={val!r} 非数值 skip"
                )
        # 常量列(period='realtime' 等 · DEC-117 · 不参与单位换算)
        for const_col, const_val in const_fields.items():
            pg_row[const_col] = const_val
        # 二级日期列 ISO 转换(share_float.float_date 等 · DEC-117 Tier3)
        for dcol in iso_date_fields:
            if pg_row.get(dcol) is not None:
                pg_row[dcol] = _to_iso_date(pg_row[dcol])
        # 二级代码列剥交易所后缀(W3-7 篮子 con_code '000001.SZ' → '000001' · 与 code_field 同一把尺)
        for ccol in strip_suffix_fields:
            if pg_row.get(ccol) is not None:
                pg_row[ccol] = _to_raw_code(str(pg_row[ccol]))
        pg_rows.append(pg_row)

    withheld: list[str] = []
    if only_columns is not None:
        keep = set(only_columns) | set(_get_table_pk(target_table))
        withheld = sorted({k for r in pg_rows for k in r} - keep)
        pg_rows = [{k: v for k, v in r.items() if k in keep} for r in pg_rows]

    # 3 · 写库
    # write_mode: update_only(DEC-212 §1.6 · 2026-09-02)= **只补既有行的列,永不造行**;
    # 语义与失败面见 `_update_rows` docstring(为 daily_quotes.adj_factor 而建)。
    if cfg.get("write_mode") == "update_only":
        updated, missed = _update_rows(target_table, pg_rows)
        if missed:
            # 源有行而底表无该 (code,trade_date):停牌/非 A 股 = 正常;持续放大 = 底表当日
            # 没落库或代码过滤口径漂了 ⇒ 印出来,别让它无声
            logger.info(
                f"tushare {table_name} · update_only · updated={updated} "
                f"missed={missed}(源有行而 {target_table} 无对应行 · 停牌/非 A 股为正常)"
            )
        return {
            "table": target_table,
            "status": "ok" if updated else "fail",
            "fetched_rows": len(records),
            "upserted": updated,
            "missed": missed,
            "source_vendor": vendor,
        }

    # upsert(conflict_mode:do_update 默认 / do_nothing 偏序补录主表防覆盖 · DEC-117 B-5)
    conflict_mode = cfg.get("conflict_mode", "do_update")
    upserted = _upsert_rows(target_table, pg_rows, vendor, conflict_mode=conflict_mode)
    if conflict_mode == "do_nothing":
        # DEC-125 · 偏序补录语义:全部 PK 冲突跳过 = 主源行已在 = 正常(非 fail)
        status = "ok" if upserted else "ok_dedup"
    else:
        status = "ok" if upserted == len(pg_rows) else ("partial" if upserted > 0 else "fail")
    out: dict[str, Any] = {
        "table": target_table,
        "status": status,
        "fetched_rows": len(records),
        "upserted": upserted,
        "source_vendor": vendor,
    }
    if only_columns is not None:
        out["written_columns"] = sorted(only_columns)
        out["withheld_columns"] = withheld
    if placeholder_dropped:
        out["placeholder_dropped"] = placeholder_dropped
    if failed_codes_report:
        out["failed_codes_n"] = len(failed_codes_report)
        out["failed_codes"] = failed_codes_report[:50]
    # 🔴 半日不算成功(2026-09-28 · W7 技术因子 19:40 撞上源端发布中途只拿到沪 + 北 2,729 / 5,569 行,仍记 ok)
    #    ⇒ 全市场按日表按 18:20 日报「W3 校准」同一把尺(≥ 系数 × 同日 daily_quotes)核库里当日行数,未齐记 partial
    #    并交 21:40 补齐班重拉(`job_tushare_supplement_completeness_retry`)。
    if call_mode == "full_market_by_date" and status in ("ok", "partial"):
        gap = completeness_gap(target_table, target_date)
        if gap is not None:
            out["status"] = "partial"
            out["incomplete"] = gap
            logger.warning(
                f"tushare {table_name} · {target_date} 未齐:库里 {gap['rows']} 行 < "
                f"{gap['ratio']} × daily_quotes {gap['quotes']} = {gap['need']} ⇒ partial(21:40 补齐班重拉)"
            )
    return out


def completeness_gap(
    target_table: str, trade_date: date_type, *, conn: Any | None = None
) -> dict[str, Any] | None:
    """全市场按日表当日行数 < 系数 × 同日 `daily_quotes` 行数 ⇒ 缺口读数;不在尺上 / 读不到 ⇒ None.

    尺 = `tushare_dimensions.TABLE_SPECS` 里 `ratio_quotes` 那几张(18:20 日报「W3 校准」段同一把尺 · 单一真相);
    `daily_quotes` 当日 0 行(非交易日 / 15:30 收盘写方没跑)⇒ 无分母 ⇒ None(不猜)。
    `conn`(2026-11-06 · 点火榜「当日筹码齐没齐」依赖核用):调用方已有连接就用它(同一事务快照),否则自开。
    """
    from src.fetch.tushare_dimensions import TABLE_SPECS  # 局部 import 防环

    spec = next(
        (s for s in TABLE_SPECS if s["table"] == target_table and s["rule"][0] == "ratio_quotes"),
        None,
    )
    if spec is None:
        return None
    ratio = float(spec["rule"][1])
    date_col = str(spec.get("date_col") or "trade_date")

    def _counts(c: Any) -> tuple[Any, Any]:
        # 行可能是 dict(`db_session` dict_row)也可能是 tuple(调用方传进来的连接)⇒ 统一成 {"n": …}
        def _n(row: Any) -> dict[str, Any]:
            if row is None:
                return {}
            return row if isinstance(row, dict) else {"n": row[0]}

        q_ = c.execute(
            "SELECT count(*) AS n FROM daily_quotes WHERE trade_date = %(d)s", {"d": trade_date}
        ).fetchone()
        t_ = c.execute(
            f"SELECT count(*) AS n FROM {target_table} WHERE {date_col} = %(d)s",  # noqa: S608 · 表名来自常量尺
            {"d": trade_date},
        ).fetchone()
        return _n(q_), _n(t_)

    try:
        if conn is not None:
            q, t = _counts(conn)
        else:
            with db_session() as _c:
                q, t = _counts(_c)
    except Exception as e:  # noqa: BLE001 · 核不了不判未齐(不造假红)
        logger.warning(
            f"tushare completeness · {target_table} 核数失败 · {type(e).__name__}: {e!s:.100}"
        )
        return None
    quotes_n = int((q or {}).get("n") or 0)
    rows_n = int((t or {}).get("n") or 0)
    if quotes_n <= 0:
        return None
    need = int(ratio * quotes_n)
    if rows_n >= need:
        return None
    return {"rows": rows_n, "quotes": quotes_n, "need": need, "ratio": ratio}


def supplement_all(target_date: date_type | None = None, slot: str | None = None) -> dict[str, Any]:
    """灌 yaml 配置的表 · 单表失败不阻塞

    slot(DEC-122 批1-1 · 2026-06-10):
    - None(默认)= 全部表(手动回补/测试 · 向后兼容)
    - "17"      = 仅 eod_slot != evening 的表(17:00 盘后即有:daily_basic/资金流/财务等)
    - "evening" = 仅 eod_slot == evening 的表(lhb/涨停/筹码/估值分位类 tushare 晚间 ~18-19 时
      发布 · 17:00 拉必 0 行 = B1 根因 · 挪 19:40 第二轮)· yaml `eod_slot` 字段驱动不写死表名
    - yaml `eod_slot: both`(DEC-122 复审 B1-F6 ·用户拍板 2026-06-10)= 两槽都跑
      (ann_date 公告 5 表:D 日 19:40 前晚间披露当晚入库 → 次日 03:30 漏斗可见 ·
      upsert 幂等 · 治"催化剂 PG 链固定 T+1 17:00 迟到")
    """
    cfg = _load_config().get("tables", {})
    results: list[dict[str, Any]] = []
    ok = fail = skip = 0
    for table_name, tcfg in cfg.items():
        # ⚠️ DEC-152(2026-06-24)· retired=true 的表已停取(失权/退役 · 改 iFinD 同口径或孤儿)·
        # 跳过不调 tushare(治 hm_detail/ths_hot/dc_hot 每日 40203 噪声 + block_trade_ts 孤儿空转)
        if (tcfg or {}).get("retired"):
            continue
        # 🔴 DEC-230(2026-09-17)· `emergency_only` = 该表已由 iFinD 单写 · tushare 条目仅用于手动应急
        #    (`python -m src.fetch.tushare_supplement --emergency <表> --date <日>`)· 任何批量入口都不碰它
        if (tcfg or {}).get("emergency_only"):
            continue
        t_slot = str((tcfg or {}).get("eod_slot", "17"))
        if slot is not None and t_slot != "both" and t_slot != slot:
            continue
        try:
            r = supplement_table(table_name, target_date=target_date)
            results.append(r)
            status = r.get("status")
            if status in ("ok", "partial"):
                ok += 1
            elif status in ("skip", "empty"):  # empty=稀疏表无公告(allow_empty)· 非 fail
                skip += 1
            else:
                fail += 1
        except Exception as e:  # noqa: BLE001 · 单表不阻塞全 batch
            logger.error(f"tushare supplement · {table_name} unexpected · {e!s:.200}")
            results.append({"table": table_name, "status": "fail", "reason": str(e)[:200]})
            fail += 1
    # DEC-122 批1-4 · fail 表名进聚合日志(治"fail=7 不知道是哪 7 张")
    fail_names = [r.get("table") for r in results if r.get("status") == "fail"]
    slot_tag = f" slot={slot}" if slot else ""
    overflow = flush_numeric_overflow_summary()  # DEC-172 · 批末一条汇总替代逐行刷屏
    logger.info(
        f"tushare supplement_all done{slot_tag} · ok={ok} fail={fail} skip={skip}"
        + (f" · fail_tables={fail_names}" if fail_names else "")
        + (f" · numeric_overflow={sum(o['n'] for o in overflow)} 行" if overflow else "")
    )
    return {
        "tables": results,
        "ok": ok,
        "fail": fail,
        "skip": skip,
        "numeric_overflow": overflow,
    }


# ────────────────────────────────────────────────────────────
# 宏观 supplement(china_macro_monthly 长表 · 激活 DEC-091 four-box · DEC-117)
# ⚠️ 各接口异构(月/季/日 · 不同 value 列)· 不走 yaml(daily-table 框架不适)· bespoke
# 取最新一期 → 长表行(indicator/report_date/value/...)· four-box 改读 PG(治 akshare stale)
# 重大变更需用户当场拍板 · 详 docs/decisions/DEC-117-*.md
# ────────────────────────────────────────────────────────────

_MACRO_INDICATORS: list[dict[str, str]] = [
    {
        "indicator": "PMI",
        "api": "cn_pmi",
        # 🔴 DEC-321(2026-10-30 审计 T3 · 10-28 换新域名后):`cn_pmi` 不带 fields 默认调用被拒
        #   「指定了返回列,但是列名不匹配,[*]」(开始 / 结束月份 / 单月 / 空参数四组全同),10-28 / 29 / 30 每日 fail、PMI 单源 ⇒
        #   `regime_context` 增长轴读的是旧值;显式 `fields='month,pmi010000'`(**小写**)可调通(9 行 · 最新 202609)。
        #   列名新域名返回小写 ⇒ value_col / period_col 改小写,`_macro_rows` 取值对大小写不敏感(兼容旧响应)。
        "fields": "month,pmi010000",
        "value_col": "pmi010000",
        "period_col": "month",
        "freq": "month",
        "unit": "指数",
    },  # noqa: E501
]

_QUARTER_END_MONTH = {"Q1": 3, "Q2": 6, "Q3": 9, "Q4": 12}


def _macro_fetch_params(
    today: date_type, freq: str, start_month: str | None = None
) -> dict[str, str]:
    """各频率拉取窗口 · 默认近 ~1 年;`start_month`(YYYYMM)给一次性回补加宽

    ⚠️ 窗口一直就是 ~13 个月 —— **缺历史的原因从来不是窗太窄**,是取回来只留最新一期
    (`pending_work #384` · 见 `_macro_rows` 文件头)。加 `start_month` 只是为了让
    **回补与日常增量走同一条取数码**,不要再写第二份。
    """
    if freq == "quarter":
        start_y = int(start_month[:4]) if start_month else today.year - 1
        return {"start_q": f"{start_y}Q1", "end_q": f"{today.year}Q4"}
    if freq == "day":
        start = (
            date_type(int(start_month[:4]), int(start_month[4:6]), 1)
            if start_month
            else today - timedelta(days=30)
        )
        return {"start_date": start.strftime("%Y%m%d"), "end_date": today.strftime("%Y%m%d")}
    return {
        "start_m": start_month or f"{today.year - 1}{today.month:02d}",
        "end_m": today.strftime("%Y%m"),
    }


def _macro_period_to_date(period_val: Any, freq: str) -> date_type | None:
    """期间值 → date · month 'YYYYMM'→月1号 / quarter 'YYYYQn'→季末月1号 / day 'YYYYMMDD'"""
    s = str(period_val).strip()
    if freq == "month" and len(s) >= 6 and s[:6].isdigit():
        return date_type(int(s[:4]), int(s[4:6]), 1)
    if freq == "quarter" and len(s) >= 6 and s[:4].isdigit():
        mm = _QUARTER_END_MONTH.get(s[4:6].upper())
        if mm:
            return date_type(int(s[:4]), mm, 1)
    if freq == "day" and len(s) == 8 and s.isdigit():
        return date_type(int(s[:4]), int(s[4:6]), int(s[6:8]))
    return None


def _macro_rows(records: list[dict[str, Any]], ind: dict[str, str]) -> list[dict[str, Any]]:
    """指标时间序列 → **全部期** china_macro_monthly 长表行(`pending_work #384` · 2026-09-08 治本)

    🔴 **本函数原名 `_latest_macro_row`,只留最新一期、把同一次请求里其余的期全丢了。**
    而 `_macro_fetch_params` 每次都拉 **~13 个月**的窗 ⇒ 每跑一次抓 13 期、写 1 期、丢 12 期。
    这就是「CPI/PPI/M2/社融各只有 4 期」的真因 —— **不是没回补过历史,是历史每天都被抓来又丢掉**
    (`upsert` 冲突键是 (indicator, period_date),写全量不会产生重复行)。

    ⇒ 现在返回窗口内**每一个可解析且有值的期**。日常增量跑与一次性回补走**同一条码**,
    只有取数窗不同(见 `tushare_macro_supplement(start_month=...)`)——
    两条路各写一份取数逻辑正是本仓反复吃亏的形态。
    """
    out: list[dict[str, Any]] = []
    seen: set[date_type] = set()
    period_key, value_key = ind["period_col"].lower(), ind["value_col"].lower()
    for rec_raw in records:
        # 列名大小写不敏感(DEC-321 · 新域名 cn_pmi 返小写 · 旧响应大写)
        rec = {str(k).lower(): v for k, v in rec_raw.items()}
        d = _macro_period_to_date(rec.get(period_key), ind["freq"])
        if d is None or d in seen:
            continue
        v = _to_native(rec.get(value_key))
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        seen.add(d)
        out.append(_macro_row(ind, d, fv))
    return out


def _macro_row(ind: dict[str, str], period_date: date_type, value: float) -> dict[str, Any]:
    """单期 → 长表行(抽出来供 `_macro_rows` 复用 · 字段语义与订正前逐字一致)"""
    return {
        "indicator": ind["indicator"],
        "report_date": period_date,
        "period_date": period_date,
        "value": value,
        "unit": ind["unit"],
        "source": f"tushare {ind['api']}",
    }


def tushare_macro_supplement(
    today: date_type | None = None, start_month: str | None = None
) -> dict[str, Any]:
    """tushare 宏观(DEC-230 起只剩 PMI)→ china_macro_monthly 长表(激活 DEC-091 four-box · DEC-117)

    各接口异构(月/季/日)· **窗口内全部期一次写**(`pending_work #384` · 2026-09-08 治本;
    原来是「取最新一期」⇒ 每跑一次抓 13 期丢 12 期,四个指标因此各只剩 4 行)·
    单指标独立 try(铁律32)· 复用 `_upsert_rows`(冲突键 indicator+period_date ⇒ 全量写幂等)。

    args:
        start_month: `YYYYMM` · 一次性回补用(如 `"201501"`);None = 日常增量窗(近 ~1 年)。
                     **回补与增量共用本函数**,不另写脚本。
    """
    if today is None:
        # TZ3-2(2026-07-19):同 supplement_table · default 北京口径防手动补数窗跨日(DEC-047)
        today = today_cn()
    pro = _ensure_pro()
    rows: list[dict[str, Any]] = []
    per_ind: dict[str, str] = {}
    per_periods: dict[str, int] = {}
    for ind in _MACRO_INDICATORS:
        try:
            params = _macro_fetch_params(today, ind["freq"], start_month)
            if ind.get("fields"):
                params["fields"] = ind["fields"]
            df = getattr(pro, ind["api"])(**params)
            records = df.to_dict("records") if df is not None and len(df) else []
            ind_rows = _macro_rows(records, ind)
            if ind_rows:
                rows.extend(ind_rows)
                # 🔴 状态与期数分两个字段(#384 同批):一个字段既当状态又当计数,
                #    正是本轮反复在治的那个形状。`indicators` 的取值域保持 ok/empty/fail 不变。
                per_ind[ind["indicator"]] = "ok"
                per_periods[ind["indicator"]] = len(ind_rows)
            else:
                per_ind[ind["indicator"]] = "empty"
                per_periods[ind["indicator"]] = 0
        except Exception as e:  # noqa: BLE001 · 单指标容错 · 不阻塞
            logger.warning(
                f"tushare macro {ind['indicator']} ({ind['api']}) fail · "
                f"{type(e).__name__}: {e!s:.120}"
            )
            per_ind[ind["indicator"]] = "fail"
            per_periods[ind["indicator"]] = 0
    upserted = _upsert_rows("china_macro_monthly", rows, "tushare")
    logger.info(
        f"tushare macro supplement · upserted={upserted}/{len(rows)} · {per_ind} · 期数 {per_periods}"
    )
    return {
        "table": "china_macro_monthly",
        "fetched": len(rows),
        "upserted": upserted,
        "indicators": per_ind,
        "periods": per_periods,
    }


# ────────────────────────────────────────────────────────────
# Scheduled job(EOD 17:00 · tushare 维度表 + 应急口 · DEC-230 起 iFinD 单写 · 原「付费主源 · 跑在 akshare EOD 前」已过期)
# ────────────────────────────────────────────────────────────


@scheduled_job(
    trigger="cron",
    operation="tushare_supplement_eod",
    trading_day_only=True,
    hour=17,
    minute=0,
    day_of_week="mon-fri",
)
def job_tushare_supplement_eod() -> dict[str, Any]:
    """每日 17:00 mon-fri · tushare EOD 第一轮(盘后即有的表 + 宏观 · 激活 four-box)

    ⚠️ DEC-122 批1-1(2026-06-10)· slot="17" 只跑盘后即有的表(daily_basic/资金流/财务等)·
    晚间发布的 7 表(lhb/涨停/筹码/估值分位/hm_detail)挪 job_tushare_supplement_evening 19:40
    (B1 根因:17:00 拉晚间表必 0 行 · 定时链自 ship 起从未灌成功过)· 不允许凭感觉合回单点。
    """
    result = supplement_all(slot="17")
    # 宏观独立容错(铁律32)· 宏观挂不丢 supplement_all 已落的结果
    try:
        result["macro"] = tushare_macro_supplement()  # 宏观月/季级 · 激活 DEC-091 four-box
    except Exception as e:  # noqa: BLE001 · 宏观失败不阻塞核心 EOD
        logger.error(f"tushare macro supplement fail(不阻塞 EOD)· {type(e).__name__}: {e!s:.150}")
        result["macro"] = {"table": "china_macro_monthly", "status": "fail", "reason": str(e)[:200]}
    return result


@scheduled_job(
    trigger="cron",
    operation="tushare_supplement_evening",
    trading_day_only=True,
    hour=19,
    minute=40,
    day_of_week="mon-fri",
)
def job_tushare_supplement_evening() -> dict[str, Any]:
    """每日 19:40 mon-fri · tushare 晚间第二轮(7 张晚间发布表 · DEC-122 批1-1)

    lhb_list/lhb_inst/limit_list_daily/chip_distribution/index_valuation/sw_industry/
    hot_money_detail 在 tushare 侧 ~18-19 时才发布(ship 日 19:26 手动跑成功 = 实证)·
    (原「排 akshare 老链 eod_lhb / lhb_dilution / lhb_eod_decode 之后」—— 三者均已退役 · 龙虎榜现由 19:00 iFinD 问财单写)
    ⚠️ limit_cpt_daily 留 17:00 槽(live 真核 created_at 17:00:41 = 第一轮真灌成功 ·
    挪晚间反而让 19:30 lhb_eod_decode 拿不到当日板块天梯 = 制造回归 · DEC-122 纠偏登记)。
    """
    return supplement_all(slot="evening")


@scheduled_job(
    trigger="cron",
    operation="tushare_supplement_completeness_retry",
    trading_day_only=True,
    hour=21,
    minute=40,
    day_of_week="mon-fri",
)
def job_tushare_supplement_completeness_retry() -> dict[str, Any]:
    """21:40 mon-fri · 两班(17:00 / 19:40)之后,全市场按日表当日未齐(< 系数 × daily_quotes)⇒ 各重拉一次.

    起因(2026-09-28 首个交易日核对):W7 技术因子 17:00 班 0 行、19:40 班撞上源端发布中途只拿到沪 + 北(2,729 / 5,569),
    旧判据只把 0 行判失败 ⇒ 半日记成功、没有任何班重拉;当晚预裁 `risk_penalty` 只有 48 / 90 票有值(缺值按 0 排序 ⇒
    深市票占便宜)· 截面分位只在半个市场上算 · 次日落地后这个半日在日报里就隐身了。
    技术因子补齐 ⇒ 同日 `tech_chase` 旗按补齐后的截面重算(20:05 那班算的是半个市场);23:35 / 研判场收工后两班预裁读到补齐后的值。
    🔴 2026-10-18(审计 A-4):L 日 21:40 那班落在停机窗内 ⇒ 停机政策 DEFER,P 开机后按 L 补(`run_completeness_retry(L)`)。
    实证:10-16(周五)技术因子 N / N 行,停机政策 SKIP 了这一班,周日夜链读到的是三分之二个市场。
    🔴 2026-11-06(`pending_work #1102` · 筹码换源同批):逐码表(yaml `completeness_ref_table`)按码补;筹码分位表补齐 ⇒
    同日重算红旗 `chips` 格 + 基因表,每价位明细补码 ⇒ 同日重算博弈表(只当天 · 停机补跑 L 不重灌基因表)。
    筹码换 tushare 单写后,本班 + 21:30 `tushare_supplement_late_retry` 接替原 21:40 iFinD 筹码复核班。
    """
    return run_completeness_retry(today_cn())


def run_completeness_retry(d: date_type) -> dict[str, Any]:
    """`d` 的全市场按日表未齐(< 系数 × daily_quotes)⇒ 各重拉一次 · 定时档传今天,停机补跑传 L."""
    from src.fetch.tushare_dimensions import TABLE_SPECS

    ratio_tables = {s["table"] for s in TABLE_SPECS if s["rule"][0] == "ratio_quotes"}
    out: dict[str, Any] = {"date": str(d), "complete": [], "refetched": [], "still_incomplete": []}
    for table_name, tcfg in (_load_config().get("tables", {}) or {}).items():
        tcfg = tcfg or {}
        if tcfg.get("retired") or tcfg.get("emergency_only"):
            continue
        target = str(tcfg.get("target_table") or "")
        if target not in ratio_tables or tcfg.get("call_mode", "full_market_by_date") != (
            "full_market_by_date"
        ):
            continue
        if completeness_gap(target, d) is None:
            out["complete"].append(target)
            continue
        r = supplement_table(table_name, target_date=d)
        gap = completeness_gap(target, d)
        row = {"table": target, "status": r.get("status"), "gap": gap}
        (out["still_incomplete"] if gap else out["refetched"]).append(row)
    # 🔴 `pending_work #1102`(2026-11-06):逐码表(`by_code_list` + yaml `completeness_ref_table`)此前不在补齐班 ——
    #    11-04 筹码分位表 19:40 只到 1,943 / 5,572 行(源端未发全)、21:40 本班补齐;同一晚 19:4x 的每价位明细
    #    只拿到 658 码(平日 ~1,920)而没有任何班补 ⇒ 博弈表上方 / 下方筹码密度那天 2/3 的票读的是前一日。
    #    缺的码 = 码表 ∩ 参照表当日有行的码 − 本表当日已有的码(参照表没行的码 = 源端本就不给,不算缺)⇒ 只补这些码。
    #    排在全市场按日表之后:参照表(分位成本)先补齐,缺码才算得准。
    for table_name, tcfg in (_load_config().get("tables", {}) or {}).items():
        tcfg = tcfg or {}
        if tcfg.get("retired") or tcfg.get("emergency_only"):
            continue
        if tcfg.get("call_mode") != "by_code_list" or not tcfg.get("completeness_ref_table"):
            continue
        target = str(tcfg.get("target_table") or "")
        try:
            missing = code_list_missing(table_name, d)
        except Exception as e:  # noqa: BLE001 · 核不了不重拉(不造假红),留痕
            logger.warning(
                f"completeness_retry · {target} 缺码核不了 · {type(e).__name__}: {e!s:.120}"
            )
            continue
        if not missing:
            out["complete"].append(target)
            continue
        r = supplement_table(table_name, target_date=d, pool_codes_override=missing)
        still = code_list_missing(table_name, d)
        row = {
            "table": target,
            "status": r.get("status"),
            "missing_codes_before": len(missing),
            "missing_codes_after": len(still),
        }
        (out["still_incomplete"] if still else out["refetched"]).append(row)
    _refetched = {x["table"] for x in out["refetched"]}
    _flags = [
        f
        for t, f in (("tech_factor_daily", "tech_chase"), ("chip_cost_tushare_daily", "chips"))
        if t in _refetched
    ]
    if _flags:
        try:
            from src.fetch.redflag_daily import run_flags

            out["redflag_rerun"] = run_flags(d, _flags)
        except Exception as e:  # noqa: BLE001 · 旗重算失败不拖补齐结果
            logger.error(f"completeness_retry · {_flags} 重算失败 · {type(e).__name__}: {e!s:.120}")
            out["redflag_rerun"] = {"error": f"{type(e).__name__}: {e!s:.120}"}
    # 筹码补齐 ⇒ 同日基因表重灌(19:50 那班读到的缺码行是 T−1 · `chip_as_of` 照实记;只重灌**当天**:
    #    基因表的题材源是无日期快照,补过去的日子会把今天的题材写成那天的时点真相 · `gap_selfheal` t1_gene_daily 行)
    if "chip_cost_tushare_daily" in _refetched and d == today_cn():
        try:
            from src.db.t1_fast_lane import upsert_t1_gene_for_date

            with db_session() as conn:
                out["t1_gene_rerun"] = upsert_t1_gene_for_date(conn, d)
        except Exception as e:  # noqa: BLE001 · 重灌失败不拖补齐结果
            logger.error(f"completeness_retry · 基因表重灌失败 · {type(e).__name__}: {e!s:.120}")
            out["t1_gene_rerun"] = {"error": f"{type(e).__name__}: {e!s:.120}"}
    # 每价位明细补了码 ⇒ 票级博弈表(上 / 下方筹码密度 · 回踩支撑)当日重算一遍:逐码补可能拖过 22:00 那班重算(幂等 upsert)
    if "chip_dist_tushare_daily" in _refetched and d == today_cn():
        try:
            from src.fetch.game_state import run_stock_game_state

            _gs = run_stock_game_state(d)
            out["game_state_rerun"] = {
                k: _gs.get(k) for k in ("trade_date", "universe", "rows", "error")
            }
        except Exception as e:  # noqa: BLE001 · 重算失败不拖补齐结果
            logger.error(f"completeness_retry · 博弈表重算失败 · {type(e).__name__}: {e!s:.120}")
            out["game_state_rerun"] = {"error": f"{type(e).__name__}: {e!s:.120}"}
    if out["still_incomplete"]:
        logger.warning(
            f"tushare 补齐班 · {d} 重拉后仍未齐 {out['still_incomplete']}(源端未发布完 · 18:20 日报 W3 校准段不达标)"
        )
    else:
        logger.info(
            f"tushare 补齐班 · {d} · 重拉补齐 {[x['table'] for x in out['refetched']]} · 本就齐 {len(out['complete'])} 张"
        )
    return out


def code_list_missing(table_name: str, d: date_type) -> list[str]:
    """逐码表 `d` 当日缺的码(ts_code)· 码表 ∩ 参照表当日有行的码 − 本表当日已有的码(`pending_work #1102`).

    参照表 = yaml `completeness_ref_table`(如每价位明细 ← 分位成本表:分位表当日没这只票 = 源端本就不给,不算缺)。
    码表 = yaml `code_list_ref`(读方自己的函数 / 常量 · 不另抄)。不是逐码表 / 没配参照表 ⇒ []。
    """
    cfg = (_load_config().get("tables", {}) or {}).get(table_name) or {}
    ref_table = cfg.get("completeness_ref_table")
    if cfg.get("call_mode") != "by_code_list" or not ref_table:
        return []
    target = str(cfg.get("target_table") or "")
    date_col = str(cfg.get("date_column") or "trade_date")
    code_col = str(cfg.get("code_field") or "code")
    listed = _code_list_from_ref(
        str(cfg.get("code_list_ref") or ""), suffix=cfg.get("code_list_suffix")
    )
    by6 = {str(t).split(".")[0]: str(t) for t in listed}
    if not by6:
        return []
    with db_session() as conn:
        ref = conn.execute(
            f"SELECT DISTINCT code FROM {ref_table} WHERE trade_date = %(d)s AND code = ANY(%(c)s)",  # noqa: S608 · yaml 常量表名
            {"d": d, "c": sorted(by6)},
        ).fetchall()
        have = conn.execute(
            f"SELECT DISTINCT {code_col} AS code FROM {target} WHERE {date_col} = %(d)s",  # noqa: S608 · yaml 常量表名
            {"d": d},
        ).fetchall()
    have6 = {str(r["code"]) for r in have}
    return sorted(by6[c] for c in {str(r["code"]) for r in ref} if c not in have6)


def ann_date_tables() -> list[str]:
    """按公告日拉的 yaml 表(全市场按日 · `date_param ∈ ANN_DATE_PARAMS` · 未退役 / 非应急)· 非交易日补拉班的名单(`#870`)."""
    out: list[str] = []
    for name, tcfg in (_load_config().get("tables", {}) or {}).items():
        tcfg = tcfg or {}
        if tcfg.get("retired") or tcfg.get("emergency_only"):
            continue
        if tcfg.get("call_mode", "full_market_by_date") != "full_market_by_date":
            continue
        if tcfg.get("date_param") in ANN_DATE_PARAMS:
            out.append(name)
    return out


@scheduled_job(
    trigger="cron",
    operation="tushare_supplement_ann_nontrading",
    trading_day_only=False,  # 专跑非交易日(周末 / 长假)· 交易日由 17:00 / 19:40 两班覆盖,函数内自判跳过
    hour="9,18",
    minute=30,
    day_of_week="*",
)
def job_tushare_supplement_ann_nontrading() -> dict[str, Any]:
    """非交易日 09:30 / 18:30 · 公告日类表补拉(`#870` · 2026-10-12).

    病:两班(17:00 / 19:40)只在交易日跑,周五 19:40 之后 tushare 才收录的盘后公告(10-09 那批 tushare 晚间
    又补进 2 条 10-09 行 + 600176 等记在 10-10 周六)要等**下周一 17:00** 才进库 ⇒ 周日周会扫底 / 周一早盘哨兵
    `query_earnings_forecast` 读到空。非交易日两槽:09:30 赶周锚日下午的周锚轻会(ICR · 2026-10-29 起接在 `system_maintenance` 之后 · 已不做深研 · 逐链深研在每晚研判场重研位)、18:30 赶 19:30 周会 + 当晚夜链。
    每表照常走 `supplement_table`(回拉 N 日 + 向前补到下一交易日 · upsert 幂等)。
    """
    d = today_cn()
    try:
        from src.calendar.trade_calendar import is_trading_day, load_calendar_into_memory

        try:
            trading = is_trading_day(d)
        except Exception:  # noqa: BLE001 · 本进程没加载该年份 ⇒ 现加载一次
            load_calendar_into_memory()
            trading = is_trading_day(d)
    except Exception as e:  # noqa: BLE001 · 日历读不到 ⇒ 周历近似(周末才跑 · 宁多跑一次不漏)
        logger.warning(f"tushare 非交易日补拉班 · 日历读取失败,按周历判 · {e!s:.100}")
        trading = d.weekday() < 5
    if trading:
        return {"date": str(d), "status": "skip", "reason": "交易日(17:00 / 19:40 两班覆盖)"}
    results: list[dict[str, Any]] = []
    for name in ann_date_tables():
        try:
            r = supplement_table(name, target_date=d)
        except Exception as e:  # noqa: BLE001 · 单表不阻塞
            r = {"table": name, "status": "fail", "reason": f"{type(e).__name__}: {e!s:.150}"}
        results.append(
            {k: r.get(k) for k in ("table", "status", "fetched_rows", "upserted", "reason")}
        )
    fail = [r["table"] for r in results if r.get("status") == "fail"]
    logger.info(f"tushare 非交易日补拉班 · {d} · {len(results)} 表 · fail={fail or '无'}")
    return {"date": str(d), "tables": results, "fail": fail}


def emergency_main(argv: list[str] | None = None) -> int:
    """DEC-230 原则 2 · tushare **手动应急**入口(iFinD 确认断流时由施工会话 /用户显式跑).

    uv run python -m src.fetch.tushare_supplement --emergency daily_basic_daily --date 2026-09-16

    写入行 `source_vendor='tushare'`(18:20 日报据此拉红)· iFinD 恢复后按 iFinD 重跑覆盖。
    只接受 yaml 里标了 `emergency_only: true` 的表 —— 其余表仍在定时槽里,不需要应急。
    🔴 **只写认证列**(#695 · 2026-09-18):与 iFinD 口径逐位一致或 ≥98.8% 对账过的列;清单住列字典
    `config/data_dictionary.yaml` `tables.<表>.emergency.columns`(W8 · DEC-250 · 2026-09-26 从本 yaml 的 `emergency_columns` 搬入);
    没有这份清单的表一律拒绝 —— 未认证列写进去就是同一张表两套标准(用户:(略))。
    """
    import argparse
    import json

    p = argparse.ArgumentParser(description="tushare 手动应急写入(DEC-230 · 仅 emergency_only 表)")
    p.add_argument("--emergency", required=True, help="yaml 表名(须 emergency_only: true)")
    p.add_argument("--date", required=True, type=date_type.fromisoformat)
    args = p.parse_args(argv)
    tcfg = (_load_config().get("tables") or {}).get(args.emergency)
    if not tcfg or not tcfg.get("emergency_only"):
        print(
            f"拒绝:{args.emergency} 不是 emergency_only 表(DEC-230 · 只有 iFinD 单写的表才走应急)"
        )
        return 2
    from src.core import data_dictionary as dd

    cols = dd.emergency_columns(args.emergency)
    if not cols:
        print(
            f"拒绝:{args.emergency} 列字典没有 emergency.columns 认证列清单(#695 · data_dictionary.yaml)· "
            "未与 iFinD 逐列对账的表不许应急写入"
        )
        return 2
    res = supplement_table(args.emergency, target_date=args.date, only_columns=cols)
    logger.warning(f"🔴 tushare 应急写入 · {args.emergency} {args.date} · {res}")
    print(json.dumps(res, ensure_ascii=False, default=str))
    return 0 if res.get("status") in ("ok", "partial") else 1


def quarter_ends_between(start_ymd: str, end_ymd: str) -> list[str]:
    """[start, end] 闭区间内的季末(YYYYMMDD · 升序)· 纯函数(W1 1.1)."""
    s, e = (
        date_type.fromisoformat(f"{start_ymd[:4]}-{start_ymd[4:6]}-{start_ymd[6:]}"),
        date_type.fromisoformat(f"{end_ymd[:4]}-{end_ymd[4:6]}-{end_ymd[6:]}"),
    )
    out: list[str] = []
    for y in range(s.year, e.year + 1):
        for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
            q = date_type(y, m, d)
            if s <= q <= e:
                out.append(q.strftime("%Y%m%d"))
    return out


def backfill_main(argv: list[str] | None = None) -> int:
    """W1 1.1 / 1.2(PLAN-2026-09-25 §2.A · 拍板 1)· **零 iFinD 配额**的 tushare 历史回补入口(施工会话 /用户显式跑).

    uv run python -m src.fetch.tushare_supplement --backfill-periods financial_statements financial_statements_income \\
        financial_statements_balancesheet financial_statements_cashflow --from 20230331 --to 20240930
    uv run python -m src.fetch.tushare_supplement --backfill-dates dividend_events --from 20240102 --to 20260924

    `--backfill-periods`:按季末逐期跑 `supplement_table(periods_override=[period])`(一期一调 · 单期失败不阻塞其余期);
    `--backfill-dates`:按日历日跑 `full_market_by_date` 表,步长 = 该表 yaml `lookback_days`(每次调用覆盖最近 N 天 ⇒ 不重不漏)。
    与 `--emergency` 的边界:应急只写认证列到 **iFinD 单写表**;本入口只跑 **tushare 自己是唯一 / 研究层源** 的表
    (`retired` / `emergency_only` 的表一律拒绝 —— 那是 DEC-230 划给 iFinD 的领地)。
    """
    import argparse
    import json

    p = argparse.ArgumentParser(description="tushare 历史回补(W1 · 零 iFinD 配额)")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--backfill-periods", nargs="+", help="yaml 表名(full_market_by_period)")
    g.add_argument("--backfill-dates", nargs="+", help="yaml 表名(full_market_by_date)")
    p.add_argument("--from", dest="start", required=True, help="YYYYMMDD")
    p.add_argument("--to", dest="end", required=True, help="YYYYMMDD")
    args = p.parse_args(argv)
    tables_cfg = _load_config().get("tables") or {}
    names = args.backfill_periods or args.backfill_dates
    for name in names:
        tcfg = tables_cfg.get(name)
        if not tcfg or tcfg.get("retired") or tcfg.get("emergency_only"):
            print(
                f"拒绝:{name} 不在 yaml / 已 retired / emergency_only(DEC-230 · iFinD 领地不走本入口)"
            )
            return 2
    summary: list[dict[str, Any]] = []
    rc = 0
    if args.backfill_periods:
        for name in names:
            for per in quarter_ends_between(args.start, args.end):
                try:
                    r = supplement_table(name, target_date=today_cn(), periods_override=[per])
                except Exception as exc:  # noqa: BLE001 · 单期不阻塞(铁律 32)
                    r = {
                        "table": name,
                        "status": "fail",
                        "reason": f"{type(exc).__name__}: {exc!s:.150}",
                    }
                row = {
                    "table": name,
                    "period": per,
                    **{k: r.get(k) for k in ("status", "fetched_rows", "upserted", "reason")},
                }
                summary.append(row)
                logger.info(f"backfill_periods · {row}")
                if r.get("status") not in ("ok", "partial", "skip", "empty"):
                    rc = 1
    else:
        s = date_type.fromisoformat(f"{args.start[:4]}-{args.start[4:6]}-{args.start[6:]}")
        end_d = date_type.fromisoformat(f"{args.end[:4]}-{args.end[4:6]}-{args.end[6:]}")
        for name in names:
            step = max(1, int((tables_cfg.get(name) or {}).get("lookback_days", 1)))
            # 从 start+step−1 起每 step 天调一次(每次覆盖 [d−step+1, d])· 末段对齐 end
            d = s + timedelta(days=step - 1)
            days: list[date_type] = []
            while d < end_d:
                days.append(d)
                d += timedelta(days=step)
            days.append(end_d)
            for d in days:
                try:
                    r = supplement_table(name, target_date=d)
                except Exception as exc2:  # noqa: BLE001
                    r = {
                        "table": name,
                        "status": "fail",
                        "reason": f"{type(exc2).__name__}: {exc2!s:.150}",
                    }
                row = {
                    "table": name,
                    "date": d.isoformat(),
                    **{k: r.get(k) for k in ("status", "fetched_rows", "upserted", "reason")},
                }
                summary.append(row)
                if r.get("status") not in ("ok", "partial", "skip", "empty"):
                    rc = 1
            logger.info(f"backfill_dates · {name} · {len(days)} 次调用 · {s} → {end_d}")
    ok = sum(1 for x in summary if x.get("status") in ("ok", "partial"))
    print(
        json.dumps(
            {"calls": len(summary), "ok": ok, "rc": rc, "rows": summary[-8:]},
            ensure_ascii=False,
            default=str,
        )
    )
    return rc


__all__ = [
    "backfill_main",
    "emergency_main",
    "quarter_ends_between",
    "reset_config_cache",
    "supplement_all",
    "supplement_table",
    "tushare_macro_supplement",
]


if __name__ == "__main__":
    import sys as _sys

    _argv = _sys.argv[1:]
    if any(a.startswith("--backfill-") for a in _argv):
        raise SystemExit(backfill_main(_argv))
    raise SystemExit(emergency_main(_argv))
