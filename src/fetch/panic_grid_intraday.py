"""盘中恐慌格(14:40 那一拍 · 0-LLM · 整体修复包 A · DEC-341 · 规则 `etf.beta_rebound`)

## 是什么

恐慌日的宽基归逆向账(`book.contra`):恐慌格成立 ⇒ 执行官尾盘先买计划仓位的一半(五行买入 `book='contra'` ·
`book_basis={kind:'panic_grid'}` · `entry_class='panic_index_etf'`),次日竞价至 10:00 视高开幅度补另一半。
判法与阈值沿用夜里那一套(`money_structure.is_panic`:中证 1000 当日跌幅 ≤ `PANIC_INDEX_DROP_PCT` ∧ IM 隐波日变 z ≥
`PANIC_IV_CHG_Z_MIN` ∧ 隐波是当天的),只把「当日跌幅」换成 14:40 那一拍的盘中读数。门槛的滚动口径由包 E 接(常量在
`money_structure` · 本模块不另立一份)。

## 取数(两样读数 · 各一个明确的入口)

| 读数 | 入口 | 来源 |
|---|---|---|
| 中证 1000 盘中涨跌 | `intraday_index_ret` | 宽基脉搏每分钟摘要 `intraday_analysis(task_id='broad_pulse', category='summary').data_layer.index['000852'].ret`(百分数 · 截至此刻最近一拍 · 超过 `INDEX_FRESH_MIN` 分钟按读不到)|
| IM 隐波日变 z | `intraday_iv_reading` | 新浪中金所中证 N 股指期权链(`akshare.option_cffex_zz1000_spot_sina` · 不占 iFinD 额度 · iFinD 期权实时在额度烧穿期没有应急源 ⇒ 不作主源)· MO 近月(到期 7 ~ 60 天里最近的那个月 · 到期日 = 合约月第三个周五遇假日顺延)整条链 ⇒ 每档用最新价(最新价为 0 / 买卖价差 > `MAX_SPREAD_FRAC` 的档跳过)⇒ **原样喂给日表那一个 `index_option_iv.atm_iv`**(平值 = 认购认沽价差最小的那一档 · 远期按平价关系从期权自己反推 · Black-76 `implied_vol` · 同一个 `RISK_FREE`)⇒ 盘中平值隐波;日变 z = (盘中值 − 日表上一交易日值)相对日表近 60 日「日变」的 `index_option_iv.rolling_z`(与 `write_rows` 算 `iv_chg_z` 同一口径)。链取不到 / 空 / 超时(`CHAIN_FETCH_TIMEOUT_S`)/ 可用档不足 ⇒ 读不到 ⇒ 不成立(不拿旧值顶)|

## 落一行事实(可重入)

`intraday_analysis(date=d, task_id='panic_grid', category='summary', scope='global', source_type='local_fetch')`,
`data_layer = {at, ok, ret_1000, ret_at, ret_source, iv_chg_z, iv_date, iv_source, iv_atm, iv_atm_strike, iv_contract, iv_prev,
iv_prev_date, iv_why, why, thresholds}`(盘中源 `iv_source='sina_cffex_chain'`);同一天重跑先删后插(一天一行)。
事件流把它发成 `WAKE panic_grid` 归包 B;写口核 `book_basis.kind='panic_grid'` 读这一行(`panic_grid_today`)。
本作业不产判断、不下单、不推卡(红线 8)。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ, now_cn
from src.fetch.money_structure import (
    PANIC_INDEX_DROP_PCT,
    PANIC_IV_CHG_Z_MIN,
    is_panic,
    panic_gate_text,
    panic_thresholds,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 事实行的 task_id(写口 `book_basis` 核对器与事件流都按它找)
TASK_ID = "panic_grid"
#: 判定的那一拍(北京时间 · 尾盘窗 14:30 之后、收盘集合竞价 14:57 之前留够下单时间)
PANIC_GRID_AT = "14:40"
#: 中证 1000 盘中读数最多旧几分钟还算「这一拍」(宽基脉搏每分钟一拍 · 留 4 分钟给作业晚到)
INDEX_FRESH_MIN = 5
#: 宽基脉搏里中证 1000 的键
CSI1000 = "000852"
#: 盘中隐波的出处标(事实行 `iv_source`)
IV_SOURCE = "sina_cffex_chain"
#: 新浪期权链一次取数最多等几秒(akshare 不带超时参数 ⇒ 线程里等)· 超时 = 读不到(恐慌格不成立)
#:   初值依据:11-26 晚现查一次取 45 档 < 2 秒;14:40 判完要留下单时间 ⇒ 20 秒封顶
CHAIN_FETCH_TIMEOUT_S = 20.0
#: 一档的买卖价差 ÷ 中间价超过它 ⇒ 这一档的最新价不当真(跳过 · 换相邻档)
#:   初值依据:11-26 收盘后 MO2612 平值附近 5200 ~ 5900 八档认购 / 认沽价差占中间价 0.0% ~ 1.2%;深虚值档(行权价 7000 以上 · 价 1 ~ 6 点)
#:   价差占比 6% ~ 14% —— 25% 只筛掉一边没挂单 / 最新价早已过时的档,不碰平值附近的正常盘口
MAX_SPREAD_FRAC = 0.25
#: 新浪链合约标识 `mo2612C5500` / 月份代码 `mo2612`
_SINA_ID_RE = re.compile(r"^mo(\d{2})(\d{2})([CP])(\d+(?:\.\d+)?)$", re.IGNORECASE)
_SINA_MONTH_RE = re.compile(r"^mo(\d{2})(\d{2})$", re.IGNORECASE)

ChainFetch = Callable[[str], list[dict[str, Any]]]
MonthsFetch = Callable[[], list[str]]

_SQL_PULSE = """
SELECT created_at, data_layer->>'at' AS at, data_layer->'index'->%(code)s AS ix
FROM intraday_analysis
WHERE date = %(d)s AND task_id = 'broad_pulse' AND category = 'summary' AND created_at <= %(n)s
ORDER BY created_at DESC, id DESC LIMIT 1
"""
_SQL_IV_TODAY = (
    "SELECT trade_date, iv_atm, iv_z, iv_chg_z FROM index_option_iv_daily "
    "WHERE variety = 'IM' AND trade_date = %s LIMIT 1"
)
_SQL_DEL = "DELETE FROM intraday_analysis WHERE date = %s AND task_id = %s"
_SQL_INS = """
INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes,
    data_layer, analysis_layer, meta_layer, confidence, data_freshness, source_type, created_at)
VALUES (%(d)s, %(t)s, 'summary', 'global', NULL, '[]'::jsonb, %(data)s, %(analysis)s, %(meta)s, NULL, 'L1', 'local_fetch',
    %(at)s)
"""
_SQL_FACT = """
SELECT created_at, data_layer FROM intraday_analysis
WHERE date = %(d)s AND task_id = %(t)s AND category = 'summary' AND created_at <= %(n)s
ORDER BY created_at DESC, id DESC LIMIT 1
"""


# rule:etf.beta_rebound
def judge_panic_grid(
    ret_1000: float | None,
    iv_chg_z: float | None,
    iv_date: Any,
    d: date,
    thresholds: Any = None,
) -> tuple[bool, str]:
    """恐慌格成不成立(纯函数 · 判法 = 夜里那一个 `money_structure.is_panic`)⇒ (成立, 一句读数).

    任一读数缺 ⇒ 不成立(隐波读不到当日 ⇒ 不成立 · 不拿旧值顶)。"""
    ok = is_panic(ret_1000, iv_chg_z, iv_date, d, thresholds)
    if ret_1000 is None:
        why = "中证 1000 盘中涨跌读不到"
    elif iv_chg_z is None or iv_date != d:
        why = f"中证 1000 {ret_1000:+.2f}% · IM 隐波读不到当日(读数日 {iv_date or '—'})"
    else:
        why = f"中证 1000 {ret_1000:+.2f}% · IM 隐波日变 z {iv_chg_z:+.2f}"
    gate = (
        f"(门槛:跌幅 ≤ {PANIC_INDEX_DROP_PCT:g}% ∧ 隐波日变 z ≥ {PANIC_IV_CHG_Z_MIN:g} ∧ 隐波是当天的)"
        if thresholds is None
        else panic_gate_text(thresholds)
    )
    return ok, ("恐慌格成立 · " if ok else "恐慌格不成立 · ") + why + gate


def _bj(t: Any) -> datetime | None:
    if not isinstance(t, datetime):
        try:
            t = datetime.fromisoformat(str(t))
        except (TypeError, ValueError):
            return None
    return t.replace(tzinfo=_CN_TZ) if t.tzinfo is None else t.astimezone(_CN_TZ)


def intraday_index_ret(conn: Any, d: date, now: datetime) -> tuple[float | None, dict[str, Any]]:
    """中证 1000 此刻的盘中涨跌(%)⇒ (值, 出处)· 读不到 / 超过 `INDEX_FRESH_MIN` 分钟 ⇒ (None, 出处带原因)."""
    with conn.cursor(row_factory=dict_row) as cur:
        # created_at 无时区 = 北京墙钟(库会话 UTC+8)⇒ 比较用无时区的北京时刻
        cur.execute(
            _SQL_PULSE, {"code": CSI1000, "d": d, "n": now.astimezone(_CN_TZ).replace(tzinfo=None)}
        )
        r = cur.fetchone()
    src: dict[str, Any] = {
        "table": "intraday_analysis",
        "task_id": "broad_pulse",
        "key": f"index.{CSI1000}.ret",
    }
    if not r or not isinstance(r.get("ix"), dict):
        return None, {**src, "why": "宽基脉搏今天截至此刻没有一拍"}
    at = _bj(r.get("at")) or _bj(r.get("created_at"))
    src["at"] = at.isoformat() if at else None
    if at is None or now - at > timedelta(minutes=INDEX_FRESH_MIN):
        return None, {**src, "why": f"宽基脉搏最近一拍已超过 {INDEX_FRESH_MIN} 分钟"}
    try:
        v = float(r["ix"].get("ret"))
    except (TypeError, ValueError):
        return None, {**src, "why": "那一拍中证 1000 涨跌是空的"}
    return round(v, 4), src


# ══ 盘中隐波(新浪期权链 · 纯计算与取数分开)══════════════════════════════════


def pick_month(symbols: list[str], d: date, is_trading_day: Any = None) -> tuple[str, date] | None:
    """新浪月份代码 ⇒ 近月 (代码, 到期日)(纯函数 · 选月与日表 `atm_iv` 同一条:到期 7 ~ 60 天里最近的那个月)."""
    from src.analytics.index_futures_basis import expiry_date
    from src.fetch.index_option_iv import DTE_MAX, DTE_MIN

    cands: list[tuple[date, str]] = []
    for sym in symbols or []:
        m = _SINA_MONTH_RE.match(str(sym).strip())
        if not m:
            continue
        exp = expiry_date(2000 + int(m.group(1)), int(m.group(2)), is_trading_day)
        if DTE_MIN <= (exp - d).days <= DTE_MAX:
            cands.append((exp, str(sym).strip().lower()))
    if not cands:
        return None
    exp, sym = min(cands)
    return sym, exp


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _usable(last: float | None, bid: float | None, ask: float | None, max_spread: float) -> bool:
    """这一档的最新价能不能当真:最新价 > 0 ∧ 两边都有挂单 ∧ 价差 ÷ 中间价 ≤ `max_spread`."""
    if last is None or last <= 0 or bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        return False
    mid = (bid + ask) / 2.0
    return mid > 0 and (ask - bid) / mid <= max_spread


def chain_to_opt_rows(
    chain: list[dict[str, Any]], *, max_spread: float = MAX_SPREAD_FRAC
) -> tuple[list[dict[str, Any]], int]:
    """新浪 T 型链(每行一档:认购 / 认沽并排)⇒ 日表 `atm_iv` 吃的行 `{ts_code: 'MO2612-C-5500.CFX', settle: 最新价}`(纯函数)· 返 (行, 跳过的腿数).

    价用最新价(盘中没有结算价);最新价为 0 · 一边没挂单 · 价差过宽 ⇒ 这一条腿跳过(平值那档若缺一腿 ⇒ `atm_iv` 自己换相邻档)。"""
    out: list[dict[str, Any]] = []
    skipped = 0
    for r in chain or []:
        for cp, side in (("C", "看涨合约"), ("P", "看跌合约")):
            m = _SINA_ID_RE.match(str(r.get(f"{side}-标识") or "").strip())
            k = _num(r.get("行权价"))
            if not m or k is None or m.group(3).upper() != cp:
                skipped += 1
                continue
            last = _num(r.get(f"{side}-最新价"))
            if not _usable(
                last, _num(r.get(f"{side}-买价")), _num(r.get(f"{side}-卖价")), max_spread
            ):
                skipped += 1
                continue
            ks = f"{int(k)}" if float(k).is_integer() else f"{k:g}"
            out.append({"ts_code": f"MO{m.group(1)}{m.group(2)}-{cp}-{ks}.CFX", "settle": last})
    return out, skipped


def chain_atm_iv(
    chain: list[dict[str, Any]],
    d: date,
    *,
    is_trading_day: Any = None,
    max_spread: float = MAX_SPREAD_FRAC,
) -> dict[str, Any] | None:
    """一条链 ⇒ 盘中平值隐波 `{iv_atm(百分数), expiry, dte, fwd, strike, legs, skipped}`(纯函数 · 平值 / 远期 / Black-76 全走日表那一个 `atm_iv`)· 可用档不足 ⇒ None."""
    from src.fetch.index_option_iv import MIN_STRIKES, atm_iv, parse_contract

    rows, skipped = chain_to_opt_rows(chain, max_spread=max_spread)
    got = [x for x in atm_iv(rows, d, is_trading_day=is_trading_day) if x.get("variety") == "IM"]
    if not got:
        return None
    # 平值那一档(与 `atm_iv` 同一个判法:认购认沽价差最小)· 只为留痕
    pairs: dict[float, dict[str, float]] = {}
    for x in rows:
        pc = parse_contract(str(x["ts_code"]))
        if pc is not None:
            pairs.setdefault(pc[4], {})[pc[3]] = float(x["settle"])
    both = {k: v for k, v in pairs.items() if "C" in v and "P" in v}
    strike = (
        min(both, key=lambda k: abs(both[k]["C"] - both[k]["P"]))
        if len(both) >= MIN_STRIKES
        else None
    )
    return {**got[0], "strike": strike, "legs": len(rows), "skipped": skipped}


def iv_chg_z_from(
    prior: list[dict[str, Any]], d: date, iv_now: float
) -> tuple[float | None, float | None, date | None]:
    """盘中值的日变 z(纯函数 · 与日表 `index_option_iv.write_rows` 算 `iv_chg_z` 同一口径:日表 d 之前最近 61 行的「日变」序列 ·
    `rolling_z` · 上一行隔了长假以外的缺口 ⇒ 不是日变化 ⇒ None)⇒ (z, 昨日日表值, 昨日日表日期)."""
    from src.fetch.index_option_iv import MAX_GAP_DAYS, rolling_z

    rows = sorted(
        (
            {"trade_date": r["trade_date"], "iv_atm": float(r["iv_atm"])}
            for r in prior
            if r.get("iv_atm") is not None
        ),
        key=lambda r: r["trade_date"],
    )
    rows = [r for r in rows if r["trade_date"] < d]
    if not rows:
        return None, None, None
    hist = [r["iv_atm"] for r in rows]
    chg_hist = [b - a for a, b in zip(hist, hist[1:], strict=False)]
    prev, prev_d = hist[-1], rows[-1]["trade_date"]
    if (d - prev_d).days > MAX_GAP_DAYS:
        return None, prev, prev_d
    return rolling_z(chg_hist, iv_now - prev), prev, prev_d


def _sina_months() -> list[str]:
    import akshare as ak

    got = ak.option_cffex_zz1000_list_sina() or {}
    return [str(x) for v in got.values() for x in (v or [])]


def _sina_chain(symbol: str) -> list[dict[str, Any]]:
    import akshare as ak

    df = ak.option_cffex_zz1000_spot_sina(symbol=symbol)
    return [] if df is None or df.empty else [dict(r) for r in df.to_dict("records")]


def _with_timeout(fn: Callable[[], Any], timeout_s: float) -> Any:
    """在线程里跑取数 · 超时 ⇒ TimeoutError(线程留在后台自己结束 · 作业不等)."""
    import concurrent.futures as cf

    ex = cf.ThreadPoolExecutor(max_workers=1)
    try:
        return ex.submit(fn).result(timeout=timeout_s)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)


def intraday_iv_reading(
    conn: Any,
    d: date,
    now: datetime,
    *,
    months_fn: MonthsFetch | None = None,
    chain_fn: ChainFetch | None = None,
    timeout_s: float = CHAIN_FETCH_TIMEOUT_S,
) -> dict[str, Any]:
    """IM 平值隐波日变 z 的盘中读数 ⇒ {iv_chg_z, iv_date, source, why, iv_atm, iv_atm_strike, iv_contract, iv_prev, iv_prev_date}.

    新浪中金所 MO 近月链 ⇒ `chain_atm_iv`(日表同一把尺)⇒ 对日表上一交易日求日变 z(`iv_chg_z_from`)。
    链取不到 / 空 / 超时 / 可用档不足 / 日表没有昨天那一行 ⇒ `iv_chg_z=None`(恐慌格不成立 · 不拿旧值顶)。"""
    from src.fetch.index_option_iv import (  # noqa: PLC2701 · 日表那一份交易日判法
        Z_WINDOW,
        _is_trading_day_fn,
    )

    _ = now
    base: dict[str, Any] = {
        "iv_chg_z": None,
        "iv_date": None,
        "source": IV_SOURCE,
        "iv_atm": None,
        "iv_atm_strike": None,
        "iv_contract": None,
        "iv_prev": None,
        "iv_prev_date": None,
    }
    itd = _is_trading_day_fn()
    try:
        months = _with_timeout(months_fn or _sina_months, timeout_s)
        pick = pick_month(list(months or []), d, itd)
        if pick is None:
            return {**base, "why": f"新浪期权月份里没有到期 7 ~ 60 天的近月({months})"}
        sym, _exp = pick
        chain = _with_timeout(lambda: (chain_fn or _sina_chain)(sym), timeout_s)
    except Exception as e:  # noqa: BLE001 · 取不到 / 超时 ⇒ 读不到(恐慌格不成立)
        return {**base, "why": f"新浪期权链取不到({type(e).__name__}: {e!s:.80})"}
    if not chain:
        return {**base, "iv_contract": sym, "why": f"新浪期权链 {sym} 是空的"}
    atm = chain_atm_iv(chain, d, is_trading_day=itd)
    if atm is None:
        return {
            **base,
            "iv_contract": sym,
            "why": f"{sym} 可用档不足(最新价为 0 / 价差过宽的档跳过之后)⇒ 平值隐波算不出",
        }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date, iv_atm FROM index_option_iv_daily WHERE variety = 'IM' AND trade_date < %s "
            "ORDER BY trade_date DESC LIMIT %s",
            (d, Z_WINDOW + 1),
        )
        prior = [dict(r) for r in cur.fetchall()]
    z, prev, prev_d = iv_chg_z_from(prior, d, float(atm["iv_atm"]))
    out = {
        **base,
        "iv_atm": atm["iv_atm"],
        "iv_atm_strike": atm.get("strike"),
        "iv_contract": sym,
        "iv_prev": prev,
        "iv_prev_date": str(prev_d) if prev_d else None,
        "iv_chg_z": z,
        "iv_date": d if z is not None else None,
    }
    if z is None:
        out["why"] = (
            f"盘中平值隐波 {atm['iv_atm']:.2f}% 算出来了,但日表上一交易日的值 / 近 60 日日变不够 ⇒ 日变 z 算不出"
        )
    else:
        out["why"] = None
    return out


def build_fact(conn: Any, d: date, now: datetime) -> dict[str, Any]:
    """这一拍的恐慌格事实(取数 + 纯判定 · 不落库)."""
    ret, ret_src = intraday_index_ret(conn, d, now)
    iv = intraday_iv_reading(conn, d, now)
    th = panic_thresholds(
        conn, d
    )  # 派工单 E2 读方换滚动:读 calc_date < 今天那一行 · 读不到 ⇒ 两个常量 · 出处印进事实行与卡面
    ok, why = judge_panic_grid(ret, iv.get("iv_chg_z"), iv.get("iv_date"), d, th)
    return {
        "at": now.astimezone(_CN_TZ).isoformat(timespec="seconds"),
        "ok": bool(ok),
        "ret_1000": ret,
        "ret_at": ret_src.get("at"),
        "ret_source": ret_src,
        "iv_chg_z": iv.get("iv_chg_z"),
        "iv_date": str(iv["iv_date"]) if iv.get("iv_date") else None,
        "iv_source": iv.get("source"),
        "iv_atm": iv.get("iv_atm"),
        "iv_atm_strike": iv.get("iv_atm_strike"),
        "iv_contract": iv.get("iv_contract"),
        "iv_prev": iv.get("iv_prev"),
        "iv_prev_date": iv.get("iv_prev_date"),
        "iv_why": iv.get("why"),
        "why": why,
        "thresholds": {
            "drop_pct": th["index_drop_pct"],
            "iv_chg_z_min": th["iv_chg_z_min"],
            "basis": th["basis"],
            "source": th["source"],
        },
    }


def write_fact(conn: Any, d: date, fact: dict[str, Any]) -> None:
    """落一行事实(一天一行 · 重跑先删后插 · 调用方提交)· `created_at` 写判定那一拍的北京墙钟(无时区列 · 与读方同口径)."""
    at = _bj(fact.get("at"))
    with conn.cursor() as cur:
        cur.execute(_SQL_DEL, (d, TASK_ID))
        cur.execute(
            _SQL_INS,
            {
                "d": d,
                "t": TASK_ID,
                "at": (at or now_cn()).replace(tzinfo=None),
                "data": json.dumps(fact, ensure_ascii=False, default=str),
                "analysis": json.dumps({"line": fact.get("why")}, ensure_ascii=False),
                "meta": json.dumps(
                    {
                        "reasoning": f"恐慌格 @{PANIC_GRID_AT} · 0-LLM 机械判定",
                        "falsification": "判法同夜里 money_structure.is_panic · 读数缺 ⇒ 不成立 · 本作业不产判断不下单",
                    },
                    ensure_ascii=False,
                ),
            },
        )


def panic_grid_today(conn: Any, d: date, now: datetime) -> tuple[bool, dict[str, Any] | None]:
    """今天截至此刻有没有一行「恐慌格成立」的事实 ⇒ (成立, 那一行 data_layer | None)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_FACT,
            {"d": d, "t": TASK_ID, "n": now.astimezone(_CN_TZ).replace(tzinfo=None)},
        )
        r = cur.fetchone()
    if not r or not isinstance(r.get("data_layer"), dict):
        return False, None
    dl = dict(r["data_layer"])
    return bool(dl.get("ok")), dl


def run_panic_grid(d: date | None = None, now: datetime | None = None) -> dict[str, Any]:
    """判一拍并落事实(作业入口 · 自己开连接提交)."""
    from src.db.pool import db_session

    n = now or now_cn()
    day = d or n.date()
    with db_session() as conn:
        fact = build_fact(conn, day, n)
        write_fact(conn, day, fact)
        conn.commit()
    logger.info(f"[panic_grid] {day} {fact['why']}")
    return {"date": day.isoformat(), "ok": fact["ok"], "why": fact["why"]}


@scheduled_job(
    trigger="cron",
    operation="panic_grid_intraday",
    trading_day_only=True,
    hour=14,
    minute=40,
    day_of_week="mon-fri",
    misfire_grace_time=120,
)
def job_panic_grid_intraday() -> dict[str, Any]:
    """交易日 14:40 · 盘中恐慌格判定(0-LLM · 落 intraday_analysis task_id='panic_grid' 一行事实 · 可重入)."""
    return run_panic_grid()


__all__ = [
    "CHAIN_FETCH_TIMEOUT_S",
    "CSI1000",
    "IV_SOURCE",
    "MAX_SPREAD_FRAC",
    "chain_atm_iv",
    "chain_to_opt_rows",
    "iv_chg_z_from",
    "pick_month",
    "INDEX_FRESH_MIN",
    "PANIC_GRID_AT",
    "TASK_ID",
    "build_fact",
    "intraday_index_ret",
    "intraday_iv_reading",
    "job_panic_grid_intraday",
    "judge_panic_grid",
    "panic_grid_today",
    "run_panic_grid",
    "write_fact",
]
