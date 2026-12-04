"""大盘保险丝双槽(量化踩踏 L1/L2 × 国家队护盘 A/B/C · 0 LLM 纯机械 · 红线 7/8 安全)

⚠️ DEC-171 钦定(2026-08-01)· 施工权威 = docs/redesign-2026-08/modules/design_D_datalayer.md §3
   修正(批1 preflight 实测):护盘 B 当时没有 ETF 份额 / 申赎读数 ⇒ 两槽统一「4 旗舰 ETF 当日成交额合计 60d 分位 ≥98」
   (design_D §0 实测条 + §3.2 降级版)。
   ⚠️ 2026-10-04 订正:「申赎不可得」已不成立 —— `etf_fund_daily`(份额 × 净值)已落库,DEC-261 国家队格读的就是七只旗舰
   ETF **真申赎**(`game_state.py` · 净申购 ≥50 亿 ∧ 沪深300 大跌日)。
   🔴 2026-11-01 设计稿 B2(用户拍板):**20:05 复核槽护盘 B 换真申赎**(七只净申购 ≥ `RESCUE_B_FLOW_YUAN_MIN`);当晚份额还没到 ⇒ 仍看成交额分位,
   份额到了(夜班 / 次晨)重判一次。14:33 盘中槽份额拿不到,仍是成交额分位。

🆕 2026-10-16(`#948`):14:33 一槽之后到收盘原本没有槽 ⇒ 护盘判据(`judge_rescue` 原函数原阈值)另由
   `src/fetch/broad_pulse.py` 在 14:30 后**每分钟滚动**算一遍,档位升了才落事件唤醒作战台执行官(只印读数 · 不推 D 卡 ·
   D 卡仍只在本模块 14:33 槽推)。改本模块的护盘阈值 = 两处同时生效(滚动版直接 import 本模块的 `judge_rescue` 与常量)。

## 范式(镜像 sentiment_phase 双槽 + early_footprint 纯函数三层)

- **judge_stampede / judge_rescue 纯函数**:全部输入显式参数零 IO(单测 + 回放共用)
- **双槽 job**(market_fuse_daily PK (trade_date, slot)):
  - 14:33 intraday_1433:代理集 400 码 iFinD 实时(现价/成交额)+ 全 A 快照跌停家数 +
    sh000300 现价/低点 + 4 旗舰 ETF 实时额;分位窗历史仍读 PG(同源纪律)
  - 20:05 verified_2005:纯 PG(daily_quotes / limit_list_daily / benchmark_quotes /
    etf_quote_daily)EOD 真值复核 · ON CONFLICT 幂等刷新
- **触发动作**:intraday 槽 L2_stampede 或 rescue/strong_rescue → 1 张 D 卡(持仓中
  quant≥60 或 circ_mv<50 亿敞口清单 + 14:30-15:00 执行窗参考);verified 槽只写库不推卡。
  **不自动砍仓**(人在环中 · 哲学 1)。
- **回放入口 run_fuse_replay**:逐交易日跑 verified 槽判定(代理集按当月月初
  daily_basic_daily 自建)· 不写库 · ETF 序列可注入(批1⑦ 2024-02 踩踏 / 2025-04 护盘校验)。

## 判定定义(design_D §3.1/§3.2 权威 · 阈值常量见下 · 修改须同步设计档)

- L1 拥挤预警:代理集成交额占全 A 比 60d 分位 ≥95 且 20d 超额(vs 000300)≥ +8pp
- L2 踩踏进行:代理集等权当日 ≤ −4% 且 跌停家数 ≥80 且 代理集中位跌幅 ≤ −3%
- 护盘 A 急跌:沪深300 当日 ≤ −2% 或 5d 累计 ≤ −5%
- 护盘 B 放量:4 旗舰 ETF 当日成交额合计 60d 分位 ≥98(两槽同式)
- 护盘 C 托底:14:30 后自日内低点回升 ≥0.8pp(仅盘中槽)
- A∧B = rescue · A∧B∧C = strong_rescue

## 降级纪律(诚实处理 · 不伪造)

- 跌停家数缺(iFinD 快照失败)→ L2 不能确认 · 以 L1_warning 上限落 + metrics 记 degraded
- 分位窗 <40d → low_conf 不触发(L1 / 护盘 B 同规)· 不输出假分位触发
- 代理集缺(micro_proxy_snapshot 空)→ stampede 全 None 降级 normal + degraded 标注
- metrics JSONB 写全判定输入快照(回放审计可复算)

## 实时取数(DEC-230 · 2026-09-17)

统一走 `src/fetch/ifind_realtime.py`(iFinD `ths_rq`);`_fetch_quote_rows` 保留旧键名契约。
全 A 成交额载体:sh000001(沪市总额)+ sz399106(深市总额)。
"""

from __future__ import annotations

import statistics
from datetime import date as date_type
from decimal import Decimal
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

try:
    from src.fetch.micro_proxy import ensure_current_month_snapshot
except ImportError:  # 并行包未就绪 → 同签名占位(2026-08-01 已核并行包落地 · 本分支仅防回退)

    def ensure_current_month_snapshot(today: date_type | None = None) -> dict[str, Any]:
        """占位 no-op:micro_proxy 并行包缺位时保险丝读 micro_proxy_snapshot 现有最新月"""
        logger.warning(
            "market_fuse · micro_proxy 并行包未就绪 · ensure_current_month_snapshot 占位 no-op"
            "(读 micro_proxy_snapshot 现有最新月 · 表空则 stampede 降级 normal+degraded)"
        )
        return {"skipped_reason": "micro_proxy module not shipped(parallel batch1 package)"}


# ── 判定阈值(design_D §3 权威 · 修改须同步设计档)──────────────────────────────
L1_AMT_SHARE_PCTILE_MIN = 95.0  # L1:代理集成交额占全A比 60d 分位下限
L1_EXCESS_20D_PP_MIN = 8.0  # L1:代理集 20d 超额(vs 000300)下限(pp)
L2_EQ_RET_PCT_MAX = -4.0  # L2:代理集等权当日涨跌 % 上限(≤ 触发)
L2_LIMIT_DOWN_MIN = 80  # L2:跌停家数下限(limit_list_daily D / 盘中 iFinD 全 A 快照封跌停)
L2_MEDIAN_RET_PCT_MAX = -3.0  # L2:代理集中位当日跌幅 % 上限(≤ 触发)
RESCUE_A_TODAY_PCT_MAX = -2.0  # 护盘 A:沪深300 当日 ≤ −2%
RESCUE_A_5D_PCT_MAX = -5.0  # 护盘 A:沪深300 5d 累计 ≤ −5%
RESCUE_B_ETF_PCTILE_MIN = 98.0  # 护盘 B(盘中 · 复核槽份额未到时):4 旗舰 ETF 合计额 60d 分位 ≥98
RESCUE_B_FLOW_YUAN_MIN = (
    5_000_000_000.0  # 护盘 B(复核槽):国家队七只当日净申购 ≥50 亿(与 DEC-261 国家队回归同线)
)
RESCUE_C_REBOUND_PP_MIN = 0.8  # 护盘 C:14:30 后自日内低点回升 ≥0.8pp(仅盘中)
PCTILE_WINDOW = 60  # 分位窗(交易日)
PCTILE_MIN_WINDOW = 40  # 分位窗最低样本数 · 不足标 low_conf 不触发
EXCESS_WINDOW = 20  # 超额收益窗(交易日)

SLOT_INTRADAY = "intraday_1433"
SLOT_VERIFIED = "verified_2005"

# 4 旗舰 ETF(design_D §3.2 · etf_quote_daily 同 4 码)· 带 prefix 传(裸 5/1 开头非 A 股码)
ETF_CODES: tuple[str, ...] = ("510300", "510050", "510500", "159919")
_ETF_PREFIXED: dict[str, str] = {
    "510300": "sh510300",
    "510050": "sh510050",
    "510500": "sh510500",
    "159919": "sz159919",
}
# 指数码(必须带 prefix · 6 位裸码指数/个股歧义 · dec056 钦定教训)
_IDX_CSI300 = "sh000300"  # 沪深300
_IDX_SH_COMPOSITE = "sh000001"  # 上证综指(v[37] = 沪市全市场成交额 · 2026-08-01 真核)
_IDX_SZ_COMPOSITE = "sz399106"  # 深证综指(v[37] = 深市全市场成交额 · 与 399001 同值真核)


def _fnum(v: Any) -> float | None:
    """任意值 → float(Decimal/str 兼容)· None/NaN/转换失败 → None"""
    if v is None:
        return None
    try:
        f = float(v)
        return None if f != f else f  # NaN guard
    except (TypeError, ValueError):
        return None


def _jsonable(obj: Any) -> Any:
    """metrics 落 JSONB 前净化:Decimal→float · date/datetime→iso · 递归 dict/list"""
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


# ════════════════════ 纯函数判定核心(零 IO · 单测 + 回放共用) ════════════════════


def percentile_of(value: float | None, history: list[float]) -> tuple[float | None, int]:
    """value 在 history 序列中的分位(0-100 · ≤ 计数口径)· 返 (pctile, window_days)

    history = 不含当日的历史序列(两槽同式:分子当日值 · 分母历史窗)· 空窗/值缺 → (None, n)。
    """
    n = len(history)
    if value is None or n == 0:
        return None, n
    cnt = sum(1 for h in history if h <= value)
    return round(100.0 * cnt / n, 2), n


def judge_stampede(proxy_metrics: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """量化踩踏判定纯函数(零 IO)· 返 (state, metrics)

    state ∈ {normal, L1_warning, L2_stampede}(market_fuse_daily.stampede_state CHECK 同域)。

    输入 proxy_metrics 显式键(缺位 None · 不伪造):
    - amt_share_pctile_60d   代理集成交额占全A比 60d 分位(0-100)
    - amt_share_window       分位窗真实样本数(<PCTILE_MIN_WINDOW → low_conf 不触发 L1)
    - excess_20d_pp          代理集 20d 收益 − 000300 20d 收益(pp)
    - eq_ret_today_pct       代理集等权当日涨跌 %
    - median_ret_today_pct   代理集中位当日涨跌 %
    - limit_down_count       跌停家数(None = 未核 → L2 不能确认 · L1_warning 上限)

    降级纪律:L2 双价格腿命中但跌停数未核 → 诚实不给 L2 · 落 L1_warning + degraded 标注。
    返回 metrics = 输入回显 + 命中旗 + degraded 清单 + 阈值快照(回放审计可复算)。
    """
    m = dict(proxy_metrics)
    degraded: list[str] = [str(x) for x in (m.get("gather_notes") or [])]

    share_p = _fnum(m.get("amt_share_pctile_60d"))
    share_win = int(m.get("amt_share_window") or 0)
    excess = _fnum(m.get("excess_20d_pp"))
    eq_ret = _fnum(m.get("eq_ret_today_pct"))
    med_ret = _fnum(m.get("median_ret_today_pct"))
    ldc_raw = m.get("limit_down_count")
    ldc = int(ldc_raw) if ldc_raw is not None else None

    # ── L2 踩踏进行:等权 ≤−4% ∧ 跌停 ≥80 ∧ 中位 ≤−3% ──
    price_legs_hit = (
        eq_ret is not None
        and eq_ret <= L2_EQ_RET_PCT_MAX
        and med_ret is not None
        and med_ret <= L2_MEDIAN_RET_PCT_MAX
    )
    l2_hit = price_legs_hit and ldc is not None and ldc >= L2_LIMIT_DOWN_MIN
    l2_capped = False
    if price_legs_hit and ldc is None:
        l2_capped = True  # 诚实处理:跌停数缺 → L2 不能确认 · L1_warning 上限
        degraded.append("跌停家数未核(源缺)· L2 双价格腿命中但不能确认 · 以 L1_warning 上限落")

    # ── L1 拥挤预警:占比分位 ≥95 ∧ 20d 超额 ≥+8pp(分位窗 <40 → low_conf 不触发)──
    share_low_conf = share_win < PCTILE_MIN_WINDOW
    if share_p is not None and share_low_conf:
        degraded.append(
            f"占比分位窗 {share_win}<{PCTILE_MIN_WINDOW} · low_conf 不触发 L1(不输出假分位)"
        )
    l1_hit = (
        not share_low_conf
        and share_p is not None
        and share_p >= L1_AMT_SHARE_PCTILE_MIN
        and excess is not None
        and excess >= L1_EXCESS_20D_PP_MIN
    )

    if l2_hit:
        state = "L2_stampede"
    elif l1_hit or l2_capped:
        state = "L1_warning"
    else:
        state = "normal"

    m.update(
        {
            "l1_hit": l1_hit,
            "l2_hit": l2_hit,
            "l2_price_legs_hit": price_legs_hit,
            "l2_capped_by_missing_limit_down": l2_capped,
            "share_low_conf": share_low_conf,
            "degraded": degraded,
            "thresholds": {
                "l1_share_pctile_min": L1_AMT_SHARE_PCTILE_MIN,
                "l1_excess_20d_pp_min": L1_EXCESS_20D_PP_MIN,
                "l2_eq_ret_pct_max": L2_EQ_RET_PCT_MAX,
                "l2_limit_down_min": L2_LIMIT_DOWN_MIN,
                "l2_median_ret_pct_max": L2_MEDIAN_RET_PCT_MAX,
                "pctile_min_window": PCTILE_MIN_WINDOW,
            },
        }
    )
    return state, m


def judge_rescue(
    index_metrics: dict[str, Any], etf_metrics: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    """国家队护盘判定纯函数(零 IO)· 返 (state, metrics)

    state ∈ {none, rescue, strong_rescue}(market_fuse_daily.rescue_state CHECK 同域)。

    index_metrics 显式键:
    - ret_today_pct   沪深300 当日涨跌 %(A 腿1)
    - ret_5d_pct      沪深300 5d 累计涨跌 %(A 腿2)
    - rebound_pp      14:30 后自日内低点回升 pp(仅盘中槽 · verified 传 None → C 恒不成立)
    etf_metrics 显式键:
    - amount_pctile_60d  4 旗舰 ETF 当日成交额合计 60d 分位(两槽同式 · 份额加验已取消)
    - window_days        分位窗真实样本数(<PCTILE_MIN_WINDOW → low_conf 不触发 B)

    判定:A∧B = rescue · A∧B∧C = strong_rescue · 其余 none。
    """
    ret_today = _fnum(index_metrics.get("ret_today_pct"))
    ret_5d = _fnum(index_metrics.get("ret_5d_pct"))
    rebound = _fnum(index_metrics.get("rebound_pp"))
    etf_p = _fnum(etf_metrics.get("amount_pctile_60d"))
    etf_win = int(etf_metrics.get("window_days") or 0)

    degraded: list[str] = [
        *(str(x) for x in (index_metrics.get("gather_notes") or [])),
        *(str(x) for x in (etf_metrics.get("gather_notes") or [])),
    ]

    a_today_hit = ret_today is not None and ret_today <= RESCUE_A_TODAY_PCT_MAX
    a_5d_hit = ret_5d is not None and ret_5d <= RESCUE_A_5D_PCT_MAX
    a_hit = a_today_hit or a_5d_hit

    etf_low_conf = etf_win < PCTILE_MIN_WINDOW
    if etf_p is not None and etf_low_conf:
        degraded.append(
            f"ETF 额分位窗 {etf_win}<{PCTILE_MIN_WINDOW} · low_conf 不触发 B(不输出假分位)"
        )
    flow = _fnum(etf_metrics.get("nt_flow_yuan"))
    if flow is not None:
        # 判国家队进没进就量申赎(铁律 51);成交额分位只在份额未到时顶上
        b_hit = flow >= RESCUE_B_FLOW_YUAN_MIN
    else:
        b_hit = (not etf_low_conf) and etf_p is not None and etf_p >= RESCUE_B_ETF_PCTILE_MIN

    c_hit = rebound is not None and rebound >= RESCUE_C_REBOUND_PP_MIN

    if a_hit and b_hit and c_hit:
        state = "strong_rescue"
    elif a_hit and b_hit:
        state = "rescue"
    else:
        state = "none"

    metrics = {
        "index": dict(index_metrics),
        "etf": dict(etf_metrics),
        "a_hit": a_hit,
        "a_today_hit": a_today_hit,
        "a_5d_hit": a_5d_hit,
        "b_hit": b_hit,
        "c_hit": c_hit,
        "etf_low_conf": etf_low_conf,
        "degraded": degraded,
        "thresholds": {
            "a_today_pct_max": RESCUE_A_TODAY_PCT_MAX,
            "a_5d_pct_max": RESCUE_A_5D_PCT_MAX,
            "b_etf_pctile_min": RESCUE_B_ETF_PCTILE_MIN,
            "c_rebound_pp_min": RESCUE_C_REBOUND_PP_MIN,
            "pctile_min_window": PCTILE_MIN_WINDOW,
        },
    }
    return state, metrics


# ════════════════════ 实时取数(intraday 槽 + 竞价存档 / 扳机 / 哨兵共用) ════════════════════


def _fetch_quote_rows(codes: list[str]) -> dict[str, dict[str, float | None]]:
    """iFinD 实时行情(`ths_rq` · DEC-230 · 原腾讯 GBK 报文)→ {裸code: 旧键名 dict}.

    键名沿用旧契约(6 个读方零改动):price / last_close / open / high / low / amount_wan /
    volume_hand / bid1_price / bid1_hand / quote_ts。单位:`amount_wan` 万元;`volume_hand` / `bid1_hand` **手**
    (iFinD 个股 / ETF 成交量原生即手;指数原样)。
    ⚠️ 裸码键碰撞防护:指数与个股裸码可撞(sh000001 vs sz000001)→ 调用方须把指数/ETF
    与个股分两次调用(本模块内部已如此)· 指数 / ETF 传 `sh000300` / `sz159919` 形态。
    取不到的码不出现在结果里(诚实缺位 · 调用方按缺位处理),整批失败抛 `IfindError`。
    """
    if not codes:
        return {}
    from src.fetch.ifind_realtime import _is_index, quotes

    out: dict[str, dict[str, float | None]] = {}
    for code, q in quotes(codes).items():
        vol = q.get("volume")
        if vol is not None and not _is_index(str(q.get("thscode") or "")):
            vol = vol / 100.0  # 统一键 volume 是股 ⇒ 还原成旧契约的「手」
        out[code] = {
            "price": q.get("price"),
            "last_close": q.get("pre_close"),
            "open": q.get("open"),
            "high": q.get("high"),
            "low": q.get("low"),
            "amount_wan": q.get("amount_wan"),
            "volume_hand": vol,
            "bid1_price": q.get("bid1_price"),
            "bid1_hand": q.get("bid1_hand"),
            "quote_ts": q.get("quote_ts"),
        }
    return out


# ════════════════════ PG 取数层(verified 槽 + 回放共用 · 纯 SQL) ════════════════════


def _latest_proxy_codes() -> tuple[list[str], str | None]:
    """micro_proxy_snapshot 最新月代理集 · 返 (codes, snapshot_date_iso|None)· 表空 → ([], None)"""
    with (
        db_session() as conn,
        conn.execute(
            "SELECT code, snapshot_date FROM micro_proxy_snapshot "
            "WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM micro_proxy_snapshot)"
        ) as cur,
    ):
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return [], None
    return sorted(str(r["code"]) for r in rows), rows[0]["snapshot_date"].isoformat()


def _daily_quotes_loaded(asof: date_type, min_rows: int = 1000) -> bool:
    """T-0 EOD 是否已灌(verified 槽守门 · 镜像 sentiment_phase verified skip 语义)"""
    with (
        db_session() as conn,
        conn.execute(
            "SELECT COUNT(*) AS n FROM daily_quotes WHERE trade_date = %(d)s", {"d": asof}
        ) as cur,
    ):
        row = cur.fetchone()
    return int(row["n"] if row else 0) >= min_rows


def _proxy_day_stats_pg(asof: date_type, codes: list[str]) -> dict[str, Any]:
    """代理集 asof 日等权涨跌/中位/合计成交额(daily_quotes T-0 vs 前一交易日)· 纯 PG

    返 {eq_ret_today_pct, median_ret_today_pct, proxy_amount_yuan, pair_n}(缺位 None)。
    """
    sql = """
        WITH d2 AS (
            SELECT trade_date FROM (
                SELECT DISTINCT trade_date FROM daily_quotes
                WHERE trade_date <= %(asof)s ORDER BY trade_date DESC LIMIT 2
            ) t
        ),
        mx AS (SELECT MAX(trade_date) AS d0, MIN(trade_date) AS d1 FROM d2),
        px AS (
            SELECT q.code, q.trade_date, q.close, q.amount
            FROM daily_quotes q
            WHERE q.trade_date IN (SELECT trade_date FROM d2) AND q.code = ANY(%(codes)s)
        ),
        pair AS (
            SELECT cur.code,
                   ((cur.close / prev.close - 1) * 100)::float8 AS ret_pct,
                   cur.amount
            FROM px cur
            JOIN mx ON cur.trade_date = mx.d0
            JOIN px prev ON prev.code = cur.code AND prev.trade_date = mx.d1
            WHERE mx.d0 <> mx.d1 AND prev.close > 0
        )
        SELECT COUNT(*) AS n,
               AVG(ret_pct) AS eq_ret,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY ret_pct) AS med_ret,
               SUM(amount) AS proxy_amount
        FROM pair
    """
    with db_session() as conn, conn.execute(sql, {"asof": asof, "codes": codes}) as cur:
        row = dict(cur.fetchone() or {})
    return {
        "eq_ret_today_pct": _fnum(row.get("eq_ret")),
        "median_ret_today_pct": _fnum(row.get("med_ret")),
        "proxy_amount_yuan": _fnum(row.get("proxy_amount")),
        "pair_n": int(row.get("n") or 0),
    }


def _proxy_share_series_pg(
    asof: date_type, codes: list[str], *, n_days: int, inclusive: bool
) -> list[dict[str, Any]]:
    """代理集成交额占全 A 比的日序列(升序)· 全部同源 daily_quotes 内算

    inclusive=True → 窗含 asof(verified/回放:最后一行 = 当日);False → 仅 asof 之前
    (intraday:纯历史窗 · 分子当日值来自 iFinD 实时)。返 [{trade_date, share}]。
    """
    op = "<=" if inclusive else "<"
    sql = f"""
        WITH days AS (
            SELECT trade_date FROM (
                SELECT DISTINCT trade_date FROM daily_quotes
                WHERE trade_date {op} %(asof)s ORDER BY trade_date DESC LIMIT %(n)s
            ) t
        )
        SELECT q.trade_date,
               SUM(q.amount) FILTER (WHERE q.code = ANY(%(codes)s)) AS proxy_amt,
               SUM(q.amount) AS all_amt
        FROM daily_quotes q
        WHERE q.trade_date IN (SELECT trade_date FROM days)
        GROUP BY q.trade_date
        ORDER BY q.trade_date
    """  # noqa: S608 · op 为白名单常量比较符(非用户输入)
    with (
        db_session() as conn,
        conn.execute(sql, {"asof": asof, "codes": codes, "n": n_days}) as cur,
    ):
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in rows:
        pa, aa = _fnum(r.get("proxy_amt")), _fnum(r.get("all_amt"))
        share = (pa / aa) if (pa is not None and aa is not None and aa > 0) else None
        out.append({"trade_date": r["trade_date"], "share": share})
    return out


def _proxy_ret20_pg(asof: date_type, codes: list[str]) -> tuple[float | None, int]:
    """代理集 20 交易日收益(per-code close/close_20d_ago 均值 · 含 asof)· 返 (pct, n)"""
    sql = """
        WITH days AS (
            SELECT trade_date FROM (
                SELECT DISTINCT trade_date FROM daily_quotes
                WHERE trade_date <= %(asof)s ORDER BY trade_date DESC LIMIT %(n)s
            ) t
        ),
        b AS (SELECT MIN(trade_date) AS d0, MAX(trade_date) AS d1, COUNT(*) AS win FROM days),
        pair AS (
            SELECT cur.code, ((cur.close / base.close - 1) * 100)::float8 AS ret20
            FROM daily_quotes cur
            JOIN b ON cur.trade_date = b.d1
            JOIN daily_quotes base ON base.code = cur.code AND base.trade_date = b.d0
            WHERE b.win >= %(n)s AND cur.code = ANY(%(codes)s) AND base.close > 0
        )
        SELECT AVG(ret20) AS avg_ret20, COUNT(*) AS n FROM pair
    """
    with (
        db_session() as conn,
        conn.execute(sql, {"asof": asof, "codes": codes, "n": EXCESS_WINDOW + 1}) as cur,
    ):
        row = dict(cur.fetchone() or {})
    return _fnum(row.get("avg_ret20")), int(row.get("n") or 0)


def _proxy_base_close_pg(today: date_type, codes: list[str]) -> dict[str, float]:
    """intraday 用:20 交易日前(不含今日)per-code 基准 close · 供 realtime/base 算 20d 收益"""
    sql = """
        WITH days AS (
            SELECT trade_date FROM (
                SELECT DISTINCT trade_date FROM daily_quotes
                WHERE trade_date < %(today)s ORDER BY trade_date DESC LIMIT %(n)s
            ) t
        ),
        b AS (SELECT MIN(trade_date) AS d0, COUNT(*) AS win FROM days)
        SELECT q.code, q.close::float8 AS close
        FROM daily_quotes q
        JOIN b ON q.trade_date = b.d0
        WHERE b.win >= %(n)s AND q.code = ANY(%(codes)s) AND q.close > 0
    """
    with (
        db_session() as conn,
        conn.execute(sql, {"today": today, "codes": codes, "n": EXCESS_WINDOW}) as cur,
    ):
        return {str(r["code"]): float(r["close"]) for r in cur.fetchall()}


def _bench_closes(asof: date_type, *, inclusive: bool, n: int) -> list[dict[str, Any]]:
    """benchmark_quotes 000300 收盘序列(trade_date DESC · rows[0] 最新)· 缺表返 []"""
    op = "<=" if inclusive else "<"
    sql = (
        "SELECT trade_date, close::float8 AS close FROM benchmark_quotes "
        f"WHERE code = '000300' AND trade_date {op} %(asof)s AND close > 0 "
        "ORDER BY trade_date DESC LIMIT %(n)s"
    )  # noqa: S608 · op 为白名单常量比较符
    with db_session() as conn, conn.execute(sql, {"asof": asof, "n": n}) as cur:
        return [dict(r) for r in cur.fetchall()]


def _limit_down_count_pg(asof: date_type) -> int | None:
    """limit_list_daily D 类家数(verified/回放)· 当日全无行 = 未灌 → None(未核 · 不装 0)"""
    with (
        db_session() as conn,
        conn.execute(
            "SELECT COUNT(*) FILTER (WHERE limit_status = 'D') AS d_cnt, COUNT(*) AS total "
            "FROM limit_list_daily WHERE trade_date = %(d)s",
            {"d": asof},
        ) as cur,
    ):
        row = dict(cur.fetchone() or {})
    if int(row.get("total") or 0) == 0:
        return None
    return int(row.get("d_cnt") or 0)


def _etf_amount_rows_pg(asof: date_type, *, inclusive: bool, n: int) -> list[dict[str, Any]]:
    """etf_quote_daily 4 码日合计成交额序列(trade_date DESC)· [{trade_date, amt, n_codes}]"""
    op = "<=" if inclusive else "<"
    sql = (
        "SELECT trade_date, SUM(amount_yuan)::float8 AS amt, COUNT(*) AS n_codes "
        "FROM etf_quote_daily "
        f"WHERE code = ANY(%(codes)s) AND trade_date {op} %(asof)s AND amount_yuan IS NOT NULL "
        "GROUP BY trade_date ORDER BY trade_date DESC LIMIT %(n)s"
    )  # noqa: S608 · op 为白名单常量比较符
    with (
        db_session() as conn,
        conn.execute(sql, {"asof": asof, "codes": list(ETF_CODES), "n": n}) as cur,
    ):
        return [dict(r) for r in cur.fetchall()]


# ════════════════════ 判定输入组装(gather · verified/回放 纯 PG) ════════════════════


def gather_stampede_verified(asof: date_type, codes: list[str]) -> dict[str, Any]:
    """verified 槽/回放共用 · 纯 PG 组装 judge_stampede 输入(缺位 None + gather_notes 标注)"""
    notes: list[str] = []
    out: dict[str, Any] = {
        "amt_share_pctile_60d": None,
        "amt_share_window": 0,
        "amt_share_today": None,
        "excess_20d_pp": None,
        "proxy_ret20_pct": None,
        "bench_ret20_pct": None,
        "eq_ret_today_pct": None,
        "median_ret_today_pct": None,
        "limit_down_count": None,
        "proxy_n": len(codes),
        "proxy_pair_n": 0,
        "proxy_amount_yuan": None,
        "data_source": "pg_eod",
        "gather_notes": notes,
    }
    out["limit_down_count"] = _limit_down_count_pg(asof)
    if out["limit_down_count"] is None:
        notes.append(f"limit_list_daily {asof.isoformat()} 无行 · 跌停家数未核")
    if not codes:
        notes.append("代理集缺(micro_proxy_snapshot 空)· 踩踏侧全 None 降级")
        return out

    day = _proxy_day_stats_pg(asof, codes)
    out["eq_ret_today_pct"] = day["eq_ret_today_pct"]
    out["median_ret_today_pct"] = day["median_ret_today_pct"]
    out["proxy_amount_yuan"] = day["proxy_amount_yuan"]
    out["proxy_pair_n"] = day["pair_n"]

    series = _proxy_share_series_pg(asof, codes, n_days=PCTILE_WINDOW + 1, inclusive=True)
    today_share: float | None = None
    hist: list[float] = []
    for r in series:
        if r["trade_date"] == asof:
            today_share = r["share"]
        elif r["share"] is not None:
            hist.append(float(r["share"]))
    if today_share is None:
        notes.append(f"daily_quotes {asof.isoformat()} 占比分子缺 · L1 占比分位不可算")
    pctile, win = percentile_of(today_share, hist)
    out["amt_share_today"] = today_share
    out["amt_share_pctile_60d"] = pctile
    out["amt_share_window"] = win

    proxy_ret20, ret20_n = _proxy_ret20_pg(asof, codes)
    bench_rows = _bench_closes(asof, inclusive=True, n=EXCESS_WINDOW + 1)
    bench_ret20: float | None = None
    if bench_rows and bench_rows[0]["trade_date"] == asof and len(bench_rows) >= EXCESS_WINDOW + 1:
        bench_ret20 = (bench_rows[0]["close"] / bench_rows[EXCESS_WINDOW]["close"] - 1) * 100
    elif not bench_rows or bench_rows[0]["trade_date"] != asof:
        notes.append(f"benchmark_quotes 000300 {asof.isoformat()} 行缺 · 20d 超额不可算")
    out["proxy_ret20_pct"] = proxy_ret20
    out["bench_ret20_pct"] = bench_ret20
    if proxy_ret20 is not None and bench_ret20 is not None and ret20_n > 0:
        out["excess_20d_pp"] = round(proxy_ret20 - bench_ret20, 4)
    return out


def gather_rescue_verified(asof: date_type) -> tuple[dict[str, Any], dict[str, Any]]:
    """verified 槽/回放共用 · 纯 PG 组装 judge_rescue 输入 (index_metrics, etf_metrics)

    C 尾盘托底仅盘中槽可判 → rebound_pp=None(verified 上限 rescue · design_D §3.2)。
    """
    idx_notes: list[str] = []
    rows = _bench_closes(asof, inclusive=True, n=6)
    ret_today = ret_5d = None
    if rows and rows[0]["trade_date"] == asof:
        if len(rows) >= 2:
            ret_today = (rows[0]["close"] / rows[1]["close"] - 1) * 100
        if len(rows) >= 6:
            ret_5d = (rows[0]["close"] / rows[5]["close"] - 1) * 100
    else:
        idx_notes.append(f"benchmark_quotes 000300 {asof.isoformat()} 行缺 · 护盘 A 不可判")
    index_metrics = {
        "ret_today_pct": round(ret_today, 4) if ret_today is not None else None,
        "ret_5d_pct": round(ret_5d, 4) if ret_5d is not None else None,
        "rebound_pp": None,  # C 仅盘中槽
        "data_source": "pg_eod",
        "gather_notes": idx_notes,
    }

    etf_notes: list[str] = []
    etf_rows = _etf_amount_rows_pg(asof, inclusive=True, n=PCTILE_WINDOW + 1)
    today_amt: float | None = None
    hist_amts: list[float] = []
    for r in etf_rows:
        if r["trade_date"] == asof:
            today_amt = _fnum(r.get("amt"))
            if int(r.get("n_codes") or 0) < len(ETF_CODES):
                etf_notes.append(
                    f"ETF 当日仅 {r.get('n_codes')}/{len(ETF_CODES)} 码有额 · 合计偏低"
                )
        else:
            a = _fnum(r.get("amt"))
            if a is not None:
                hist_amts.append(a)
    if today_amt is None:
        etf_notes.append(f"etf_quote_daily {asof.isoformat()} 无当日行(19:45 job 未灌?)· B 不可判")
    pctile, win = percentile_of(today_amt, hist_amts)
    flow = _nt_flow_yuan(asof)
    if flow is None:
        etf_notes.append(
            f"国家队七只 {asof.isoformat()} 份额未到 ⇒ 护盘 B 暂看成交额分位,份额到后重判"
        )
    etf_metrics = {
        "amount_today_yuan": today_amt,
        "amount_pctile_60d": pctile,
        "window_days": win,
        "nt_flow_yuan": flow,
        "b_basis": "flow" if flow is not None else "amount_pending",
        "data_source": "etf_fund_daily" if flow is not None else "etf_quote_daily",
        "gather_notes": etf_notes,
    }
    return index_metrics, etf_metrics


def _nt_flow_yuan(asof: date_type) -> float | None:
    """国家队七只 `asof` 当日净申购(份额变化 × 当日净值)· 当日没写全 ⇒ None(不拿旧值顶)."""
    from src.core.etf_index_map import national_team_codes

    codes = list(national_team_codes())
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT fund_code, snapshot_date, fund_scale_yuan::float8 AS sc, unit_nav::float8 AS nav
            FROM etf_fund_daily
            WHERE fund_code = ANY(%(c)s) AND unit_nav > 0 AND fund_scale_yuan > 0
              AND snapshot_date IN (
                SELECT snapshot_date FROM etf_fund_daily WHERE snapshot_date <= %(d)s
                GROUP BY 1 ORDER BY 1 DESC LIMIT 2)
            """,
            {"c": codes, "d": asof},
        ).fetchall()
    by: dict[str, dict[Any, tuple[float, float]]] = {}
    for r in rows:
        by.setdefault(str(r["fund_code"]), {})[r["snapshot_date"]] = (
            float(r["sc"]),
            float(r["nav"]),
        )
    days = sorted({d for v in by.values() for d in v})
    if len(days) < 2 or days[-1] != asof or len(by) < len(codes):
        return None
    prev, flow = days[-2], 0.0
    for fc in codes:
        v = by.get(fc, {})
        if asof not in v or prev not in v:
            return None
        sc1, nav1 = v[asof]
        sc0, nav0 = v[prev]
        flow += (sc1 / nav1 - sc0 / nav0) * nav1
    return round(flow, 2)


# ════════════════════ 判定输入组装(gather · intraday 14:33 实时) ════════════════════


def _limit_down_count_intraday(today: date_type) -> int | None:
    """封跌停家数(iFinD 全 A 实时快照 · 现价 ≤ 交易所跌停价)· 取数失败 → None(未核 · L2 不能确认).

    DEC-230(2026-09-17):原读东财跌停股池(akshare);判据改为交易所跌停价本身,
    与涨停侧 `ifind_realtime.limit_state` 同一个函数(ST 5% / 创业板 20% 自动正确)。
    """
    try:
        from src.fetch.ifind_realtime import limit_state, market_snapshot

        snap = market_snapshot()
    except Exception as e:  # noqa: BLE001 · 取数失败 → 未核(诚实降级 · 不阻塞保险丝)
        logger.warning(
            f"market_fuse · iFinD 全 A 快照失败 · 跌停家数未核 · {type(e).__name__}: {str(e)[:120]}"
        )
        return None
    if not snap:
        return None
    return sum(1 for q in snap.values() if limit_state(q) == "down_sealed")


def gather_stampede_intraday(today: date_type, codes: list[str]) -> dict[str, Any]:
    """intraday 槽:代理集 iFinD 实时(现价/昨收/成交额)+ 全 A 快照跌停家数;分位窗历史读 PG

    - 等权/中位当日涨跌:realtime price/last_close(部分日口径 · metrics 标注)
    - 占全A比:realtime 代理合计额 ÷(sh000001+sz399106 两市总额)· 分母历史 = PG 全日占比序列
    - 20d 超额:realtime price ÷ PG 20 交易日前 close(精确含今)vs 000300 同式
    """
    notes: list[str] = ["intraday 部分日口径:当日项为 14:33 实时值 · 分位窗历史为 PG 全日值"]
    out: dict[str, Any] = {
        "amt_share_pctile_60d": None,
        "amt_share_window": 0,
        "amt_share_today": None,
        "excess_20d_pp": None,
        "proxy_ret20_pct": None,
        "bench_ret20_pct": None,
        "eq_ret_today_pct": None,
        "median_ret_today_pct": None,
        "limit_down_count": None,
        "proxy_n": len(codes),
        "proxy_quoted_n": 0,
        "proxy_amount_yuan": None,
        "all_a_amount_yuan": None,
        "data_source": "ifind_realtime+pg_window",
        "gather_notes": notes,
    }
    out["limit_down_count"] = _limit_down_count_intraday(today)
    if not codes:
        notes.append("代理集缺(micro_proxy_snapshot 空)· 踩踏侧全 None 降级")
        return out

    quotes = _fetch_quote_rows(codes)  # 个股裸码 · 与指数/ETF 分开调用(裸码碰撞防护)
    rets: list[float] = []
    proxy_amt = 0.0
    amt_seen = False
    for q in quotes.values():
        p, lc = q.get("price"), q.get("last_close")
        if p is not None and p > 0 and lc is not None and lc > 0:
            rets.append((p / lc - 1) * 100)
        aw = q.get("amount_wan")
        if aw is not None:
            proxy_amt += aw * 1e4
            amt_seen = True
    out["proxy_quoted_n"] = len(rets)
    if rets:
        out["eq_ret_today_pct"] = round(sum(rets) / len(rets), 4)
        out["median_ret_today_pct"] = round(statistics.median(rets), 4)
    else:
        notes.append("代理集 iFinD 实时全缺 · 等权/中位不可算")
    out["proxy_amount_yuan"] = round(proxy_amt, 2) if amt_seen else None

    idx = _fetch_quote_rows([_IDX_SH_COMPOSITE, _IDX_SZ_COMPOSITE, _IDX_CSI300])
    sh_amt = (idx.get("000001") or {}).get("amount_wan")
    sz_amt = (idx.get("399106") or {}).get("amount_wan")
    all_amt = (sh_amt + sz_amt) * 1e4 if (sh_amt is not None and sz_amt is not None) else None
    out["all_a_amount_yuan"] = all_amt
    today_share: float | None = None
    if all_amt is not None and all_amt > 0 and amt_seen:
        today_share = proxy_amt / all_amt
    else:
        notes.append("两市总额(sh000001+sz399106)或代理集额缺 · 占比分子不可算")
    hist_series = _proxy_share_series_pg(today, codes, n_days=PCTILE_WINDOW, inclusive=False)
    hist = [float(r["share"]) for r in hist_series if r["share"] is not None]
    pctile, win = percentile_of(today_share, hist)
    out["amt_share_today"] = today_share
    out["amt_share_pctile_60d"] = pctile
    out["amt_share_window"] = win

    base = _proxy_base_close_pg(today, codes)
    ret20s = [
        (p / base[c] - 1) * 100
        for c, q in quotes.items()
        if c in base and (p := q.get("price")) is not None and p > 0
    ]
    proxy_ret20 = round(sum(ret20s) / len(ret20s), 4) if ret20s else None
    bench_rows = _bench_closes(today, inclusive=False, n=EXCESS_WINDOW)
    q300 = idx.get("000300") or {}
    p300 = q300.get("price")
    bench_ret20: float | None = None
    if p300 is not None and p300 > 0 and len(bench_rows) >= EXCESS_WINDOW:
        bench_ret20 = (p300 / bench_rows[EXCESS_WINDOW - 1]["close"] - 1) * 100
    else:
        notes.append("000300 实时价或 benchmark 20d 基准缺 · 20d 超额不可算")
    out["proxy_ret20_pct"] = proxy_ret20
    out["bench_ret20_pct"] = round(bench_ret20, 4) if bench_ret20 is not None else None
    if proxy_ret20 is not None and bench_ret20 is not None:
        out["excess_20d_pp"] = round(proxy_ret20 - bench_ret20, 4)
    # 指数/ETF 实时行情随手带出(rescue gather 复用 · 免二次请求)
    out["_idx_quotes"] = idx
    return out


def gather_rescue_intraday(
    today: date_type, idx_quotes: dict[str, dict[str, float | None]] | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """intraday 槽:sh000300 现价/低点/昨收(A+C)+ 4 旗舰 ETF 实时额(B 分子)· 分位窗读 PG"""
    idx_notes: list[str] = []
    idx = idx_quotes if idx_quotes is not None else _fetch_quote_rows([_IDX_CSI300])
    q300 = idx.get("000300") or {}
    price, low, lc = q300.get("price"), q300.get("low"), q300.get("last_close")
    ret_today = rebound = None
    if price is not None and price > 0 and lc is not None and lc > 0:
        ret_today = round((price / lc - 1) * 100, 4)
        if low is not None and low > 0:
            rebound = round((price - low) / lc * 100, 4)
        else:
            idx_notes.append("000300 日内低点缺 · C 托底不可判")
    else:
        idx_notes.append("000300 实时价缺 · 护盘 A/C 不可判")
    ret_5d = None
    bench_rows = _bench_closes(today, inclusive=False, n=5)
    if price is not None and price > 0 and len(bench_rows) >= 5:
        ret_5d = round((price / bench_rows[4]["close"] - 1) * 100, 4)
    index_metrics = {
        "ret_today_pct": ret_today,
        "ret_5d_pct": ret_5d,
        "rebound_pp": rebound,  # 14:33 现价 vs 日内低点(14:30 后测点 · docstring 注)
        "index_price": price,
        "index_low": low,
        "index_last_close": lc,
        "data_source": "ifind_realtime",
        "gather_notes": idx_notes,
    }

    etf_notes: list[str] = []
    etfq = _fetch_quote_rows(list(_ETF_PREFIXED.values()))
    today_amt = 0.0
    seen = 0
    for c in ETF_CODES:
        aw = (etfq.get(c) or {}).get("amount_wan")
        if aw is not None:
            today_amt += aw * 1e4
            seen += 1
    if seen == 0:
        etf_notes.append("4 旗舰 ETF 实时额全缺 · B 不可判")
    elif seen < len(ETF_CODES):
        etf_notes.append(f"ETF 实时额仅 {seen}/{len(ETF_CODES)} 码 · 合计偏低(诚实标注)")
    hist_rows = _etf_amount_rows_pg(today, inclusive=False, n=PCTILE_WINDOW)
    hist = [a for r in hist_rows if (a := _fnum(r.get("amt"))) is not None]
    pctile, win = percentile_of(today_amt if seen else None, hist)
    etf_metrics = {
        "amount_today_yuan": round(today_amt, 2) if seen else None,
        "etf_quoted_n": seen,
        "amount_pctile_60d": pctile,
        "window_days": win,
        "data_source": "ifind_realtime+etf_quote_daily",
        "gather_notes": etf_notes,
    }
    return index_metrics, etf_metrics


# ════════════════════ 落库 + 触发动作(D 卡仅 intraday 槽) ════════════════════


def _upsert_fuse_row(
    trade_date: date_type,
    slot: str,
    stampede_state: str,
    rescue_state: str,
    metrics: dict[str, Any],
    action_taken: str,
) -> None:
    """market_fuse_daily ON CONFLICT (trade_date, slot) 幂等刷新 · metrics 写全供回放审计"""
    sql = """
        INSERT INTO market_fuse_daily
            (trade_date, slot, stampede_state, rescue_state, metrics, action_taken)
        VALUES (%(d)s, %(slot)s, %(ss)s, %(rs)s, %(m)s, %(a)s)
        ON CONFLICT (trade_date, slot) DO UPDATE SET
            stampede_state = EXCLUDED.stampede_state,
            rescue_state = EXCLUDED.rescue_state,
            metrics = EXCLUDED.metrics,
            action_taken = EXCLUDED.action_taken,
            created_at = now()
    """
    with db_session() as conn:
        conn.execute(
            sql,
            {
                "d": trade_date,
                "slot": slot,
                "ss": stampede_state,
                "rs": rescue_state,
                "m": Jsonb(_jsonable(metrics)),
                "a": action_taken,
            },
        )


def _holdings_exposure() -> list[dict[str, Any]] | None:
    """持仓中 quant≥60 或 circ_mv<50 亿敞口票(JOIN chip_persona_daily 最新行 + daily_basic)

    读失败 → None(卡上如实写读取失败 · 区别于 [] = 真无敞口)。全账户 closed_at IS NULL。
    """
    sql = """
        SELECT DISTINCT ON (h.code)
               h.code, COALESCE(h.name, h.code) AS name,
               cp.quant, db.circ_mv_yi::float8 AS circ_mv_yi
        FROM holdings h
        LEFT JOIN LATERAL (
            SELECT quant FROM chip_persona_daily
            WHERE code = h.code ORDER BY trade_date DESC LIMIT 1
        ) cp ON TRUE
        LEFT JOIN LATERAL (
            SELECT circ_mv_yi FROM daily_basic_daily
            WHERE code = h.code ORDER BY trade_date DESC LIMIT 1
        ) db ON TRUE
        WHERE h.closed_at IS NULL
          AND (cp.quant >= %(quant_min)s OR db.circ_mv_yi < %(mv_max)s)
        ORDER BY h.code
    """
    try:
        with (
            db_session() as conn,
            conn.execute(sql, {"quant_min": 60, "mv_max": 50.0}) as cur,
        ):
            rows = [dict(r) for r in cur.fetchall()]
        rows.sort(key=lambda r: (-(r.get("quant") or -1), str(r["code"])))
        return rows
    except Exception as e:  # noqa: BLE001 · 敞口读失败不阻断推卡(卡上如实标注)
        logger.warning(f"market_fuse · 持仓敞口清单读取失败 · {type(e).__name__}: {str(e)[:120]}")
        return None


_STAMPEDE_CN = {"normal": "正常", "L1_warning": "拥挤预警(L1)", "L2_stampede": "踩踏进行(L2)"}
_RESCUE_CN = {"none": "无", "rescue": "护盘日(A∧B)", "strong_rescue": "强护盘日(A∧B∧C)"}


def _push_fuse_card(
    stampede_state: str,
    rescue_state: str,
    stamp_m: dict[str, Any],
    resc_m: dict[str, Any],
    today_iso: str,
) -> bool:
    """intraday 槽 P0 D 卡(L2_stampede 或 rescue/strong_rescue 触发)· 推送失败全吞只 log

    范本 = alerts.py payload 构造(CardPayload template=D urgency=urgent)+ dispatch.send_card ·
    告警失败不冒泡(不阻断落库)。verified 槽不推卡只写库(design_D §3 · 防狼来了)。
    """
    try:
        from src.feishu.cards import CardPayload
        from src.feishu.dispatch import send_card

        labels: list[str] = []
        if stampede_state == "L2_stampede":
            labels.append("🩸 量化踩踏进行(L2)")
        if rescue_state in ("rescue", "strong_rescue"):
            labels.append("🛟 " + _RESCUE_CN[rescue_state])
        title = f"🚨 大盘保险丝 14:33 · {' + '.join(labels)} · {today_iso}"

        info_lines = [
            f"踩踏侧:{_STAMPEDE_CN.get(stampede_state, stampede_state)} · 代理集等权 "
            f"{stamp_m.get('eq_ret_today_pct')}% · 中位 {stamp_m.get('median_ret_today_pct')}% · "
            f"跌停家数 {stamp_m.get('limit_down_count') if stamp_m.get('limit_down_count') is not None else '未核'}",
            f"护盘侧:{_RESCUE_CN.get(rescue_state, rescue_state)} · 沪深300 当日 "
            f"{(resc_m.get('index') or {}).get('ret_today_pct')}% · 5d "
            f"{(resc_m.get('index') or {}).get('ret_5d_pct')}% · ETF 额分位 "
            f"{(resc_m.get('etf') or {}).get('amount_pctile_60d')} · 低点回升 "
            f"{(resc_m.get('index') or {}).get('rebound_pp')}pp",
        ]
        exposure = _holdings_exposure()
        if exposure is None:
            info_lines.append("⚠️ 持仓敞口清单读取失败(见日志)· 请手动核 quant≥60 / 微盘持仓")
        elif not exposure:
            info_lines.append("持仓中无 quant≥60 / 流通市值<50 亿 敞口票")
        else:
            info_lines.append(f"⚠️ 持仓敞口票 {len(exposure)} 只(quant≥60 或 流通市值<50亿):")
            for r in exposure[:10]:
                q = r.get("quant")
                mv = r.get("circ_mv_yi")
                info_lines.append(
                    f"· {r['name']}({r['code']})· quant={q if q is not None else '—'} · "
                    f"流通市值 {f'{mv:.0f}亿' if mv is not None else '—'}"
                )
            if len(exposure) > 10:
                info_lines.append(f"…另有 {len(exposure) - 10} 只(详见 market_fuse_daily.metrics)")
        degraded = list(stamp_m.get("degraded") or []) + list(resc_m.get("degraded") or [])
        if degraded:
            info_lines.append("降级标注:" + " / ".join(degraded[:3]))

        payload = CardPayload(
            template="F",
            urgency="urgent",
            title=title[:200],
            info_lines=info_lines,
            guidance=[
                "**14:30-15:00 执行窗参考**:踩踏 L2 → 敞口票优先减冲击成本(分笔/竞价出);"
                "护盘信号 → 超跌高 nt 分票的修复窗观察(不追高 · 买不买由执行官按买入五行当场判)",
                "机器判定(0 LLM · iFinD 实时 + PG)· **不自动砍仓** · 减不减由执行官当场裁(DEC-332)· 现在是记账期(真实下单在用户)",
                "20:05 verified 槽将以 EOD 真值复核本判定(market_fuse_daily 双槽可对照)",
            ],
            project_action_block=(
                "⚡ 进 Claude Code「盘中作战台」(Code 标签页新会话说「开作战台」) · 输入「大盘保险丝 14:33 触发:"
                f"踩踏={stampede_state} · 护盘={rescue_state} · "
                "对上列敞口持仓逐只核 kill 条件与 14:30-15:00 执行窗处置(减仓触发价/竞价出法),"
                "当晚研究会自动加开对应专题」"
            ),
            priority="urgent",
        )
        send_card(payload)
        return True
    except Exception as e:  # noqa: BLE001 · 告警失败不冒泡(推送失败不阻断落库主链)
        logger.error(f"market_fuse · 保险丝 D 卡推送失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


# ════════════════════ 双槽编排 + 回放入口 + job ════════════════════


def _ensure_proxy_best_effort() -> None:
    """月度代理集快照 ensure(并行包提供 · 失败不阻断保险丝 · 读现有最新月兜底)"""
    try:
        ensure_current_month_snapshot()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"market_fuse · ensure_current_month_snapshot 失败(读现有最新月兜底)· "
            f"{type(e).__name__}: {str(e)[:120]}"
        )


def run_fuse_intraday() -> dict[str, Any]:
    """14:33 盘中槽:iFinD 实时 + 全 A 快照跌停家数 + PG 分位窗 → 判定 → 落库(+条件推 D 卡)"""
    today = today_cn()
    _ensure_proxy_best_effort()
    codes, snap = _latest_proxy_codes()
    stamp_in = gather_stampede_intraday(today, codes)
    idx_quotes = stamp_in.pop("_idx_quotes", None)
    stampede_state, stamp_m = judge_stampede(stamp_in)
    idx_in, etf_in = gather_rescue_intraday(today, idx_quotes)
    rescue_state, resc_m = judge_rescue(idx_in, etf_in)

    action = "none"
    card_due = stampede_state == "L2_stampede" or rescue_state in ("rescue", "strong_rescue")
    if card_due and _push_fuse_card(
        stampede_state, rescue_state, stamp_m, resc_m, today.isoformat()
    ):
        action = "card_sent"

    metrics = {
        "slot": SLOT_INTRADAY,
        "proxy_snapshot_date": snap,
        "stampede": stamp_m,
        "rescue": resc_m,
        "judged_at": now_cn().isoformat(),
    }
    _upsert_fuse_row(today, SLOT_INTRADAY, stampede_state, rescue_state, metrics, action)
    logger.info(
        f"market_fuse intraday · date={today} stampede={stampede_state} "
        f"rescue={rescue_state} action={action} proxy_n={len(codes)}"
    )
    return {
        "date": today.isoformat(),
        "slot": SLOT_INTRADAY,
        "stampede_state": stampede_state,
        "rescue_state": rescue_state,
        "action_taken": action,
        "proxy_n": len(codes),
        "degraded_n": len(stamp_m.get("degraded") or []) + len(resc_m.get("degraded") or []),
    }


def run_fuse_verified(asof: date_type | None = None) -> dict[str, Any]:
    """20:05 复核槽:纯 PG EOD 真值 → 判定 → 落库(不推卡)· T-0 未灌 → 诚实 skip 保留盘中行 · 份额到后可带 `asof` 重判"""
    today = asof or today_cn()
    if not _daily_quotes_loaded(today):
        # ⚠️ C7 措辞:合法 skip 勿含 error/failed(registry _SOFT_FAIL_REASON_MARKERS)
        logger.info(
            f"market_fuse verified 槽 · {today} daily_quotes T-0 未灌 · skip 保留 intraday 行"
        )
        return {
            "date": today.isoformat(),
            "slot": SLOT_VERIFIED,
            "skipped_reason": "daily_quotes T-0 rows missing · keep intraday row",
        }
    snap: str | None
    if asof is not None and asof != today_cn():
        # 带日期重判(份额到后):用那天所属月的代理集,否则跨月那天按新月份重算踩踏态
        codes, snap = _build_replay_proxy_codes(asof), asof.isoformat()
    else:
        _ensure_proxy_best_effort()
        codes, snap = _latest_proxy_codes()
    stamp_in = gather_stampede_verified(today, codes)
    stampede_state, stamp_m = judge_stampede(stamp_in)
    idx_in, etf_in = gather_rescue_verified(today)
    rescue_state, resc_m = judge_rescue(idx_in, etf_in)

    metrics = {
        "slot": SLOT_VERIFIED,
        "proxy_snapshot_date": snap,
        "stampede": stamp_m,
        "rescue": resc_m,
        "judged_at": now_cn().isoformat(),
    }
    _upsert_fuse_row(today, SLOT_VERIFIED, stampede_state, rescue_state, metrics, "none")
    logger.info(
        f"market_fuse verified · date={today} stampede={stampede_state} "
        f"rescue={rescue_state} proxy_n={len(codes)}"
    )
    return {
        "date": today.isoformat(),
        "slot": SLOT_VERIFIED,
        "stampede_state": stampede_state,
        "rescue_state": rescue_state,
        "action_taken": "none",
        "proxy_n": len(codes),
        "degraded_n": len(stamp_m.get("degraded") or []) + len(resc_m.get("degraded") or []),
    }


def _build_replay_proxy_codes(anchor: date_type) -> list[str]:
    """回放代理集:anchor 当月月初 daily_basic_daily 自建(circ_mv 最小 400 · 剔 ST/上市<60d)"""
    sql = """
        WITH snap AS (
            SELECT MIN(trade_date) AS sd FROM daily_basic_daily
            WHERE trade_date >= date_trunc('month', %(d)s::date)::date
              AND trade_date <= %(d)s
        )
        SELECT b.code
        FROM daily_basic_daily b
        JOIN snap ON b.trade_date = snap.sd
        JOIN stocks s ON s.code = b.code
        WHERE b.circ_mv_yi IS NOT NULL AND b.circ_mv_yi > 0
          AND s.name !~ '^(ST|\\*ST|退)'
          AND (s.list_date IS NULL OR s.list_date <= snap.sd - INTERVAL '60 days')
        ORDER BY b.circ_mv_yi ASC
        LIMIT 400
    """
    with db_session() as conn, conn.execute(sql, {"d": anchor}) as cur:
        return [str(r["code"]) for r in cur.fetchall()]


def _etf_metrics_from_series(asof: date_type, series: dict[date_type, float]) -> dict[str, Any]:
    """回放 ETF 分位:注入序列内算(当日值 vs 之前 ≤60 个样本)· 拉数由调用脚本负责"""
    hist_keys = sorted(k for k in series if k < asof)[-PCTILE_WINDOW:]
    hist = [float(series[k]) for k in hist_keys]
    today_amt = _fnum(series.get(asof))
    pctile, win = percentile_of(today_amt, hist)
    notes: list[str] = []
    if today_amt is None:
        notes.append(f"注入序列缺 {asof.isoformat()} 当日值 · B 不可判")
    return {
        "amount_today_yuan": today_amt,
        "amount_pctile_60d": pctile,
        "window_days": win,
        "data_source": "injected_series",
        "gather_notes": notes,
    }


def run_fuse_replay(
    start_date: date_type,
    end_date: date_type,
    *,
    etf_amount_series: dict[date_type, float] | None = None,
) -> list[dict[str, Any]]:
    """历史回放(批1⑦ · 2024-02 踩踏 / 2025-04 护盘验证):逐交易日跑 verified 槽判定

    - 交易日轴 = benchmark_quotes 000300 行(数据驱动 · 缺行日不判)
    - 代理集按当月月初 daily_basic_daily 自建(市值最小 400 · 剔 ST/上市<60d)· 月内缓存
    - ETF 分位:etf_amount_series(日→4码合计额元)注入优先;缺省读 etf_quote_daily
      (2024-02 无数据 → B 恒缺 · 诚实降级);**拉数由调用脚本负责 · 本函数只保证可注入**
    - 不写 market_fuse_daily · 返回逐日 states+metrics(供触发率校验)
    """
    with (
        db_session() as conn,
        conn.execute(
            "SELECT trade_date FROM benchmark_quotes "
            "WHERE code = '000300' AND trade_date BETWEEN %(s)s AND %(e)s "
            "ORDER BY trade_date",
            {"s": start_date, "e": end_date},
        ) as cur,
    ):
        days = [r["trade_date"] for r in cur.fetchall()]
    if not days:
        logger.warning(
            f"market_fuse replay · {start_date}~{end_date} benchmark_quotes 000300 无行 · 空返回"
        )
        return []

    results: list[dict[str, Any]] = []
    proxy_cache: dict[str, list[str]] = {}
    for d in days:
        mk = f"{d.year:04d}-{d.month:02d}"
        if mk not in proxy_cache:
            proxy_cache[mk] = _build_replay_proxy_codes(d)
            if not proxy_cache[mk]:
                logger.warning(f"market_fuse replay · {mk} 月初 daily_basic 无行 · 该月代理集空")
        codes = proxy_cache[mk]
        stampede_state, stamp_m = judge_stampede(gather_stampede_verified(d, codes))
        idx_in, etf_pg = gather_rescue_verified(d)
        etf_in = (
            _etf_metrics_from_series(d, etf_amount_series)
            if etf_amount_series is not None
            else etf_pg
        )
        rescue_state, resc_m = judge_rescue(idx_in, etf_in)
        results.append(
            {
                "trade_date": d.isoformat(),
                "stampede_state": stampede_state,
                "rescue_state": rescue_state,
                "metrics": _jsonable(
                    {
                        "proxy_month": mk,
                        "proxy_n": len(codes),
                        "stampede": stamp_m,
                        "rescue": resc_m,
                    }
                ),
            }
        )
    logger.info(
        f"market_fuse replay · {start_date}~{end_date} days={len(results)} "
        f"L1={sum(1 for r in results if r['stampede_state'] == 'L1_warning')} "
        f"L2={sum(1 for r in results if r['stampede_state'] == 'L2_stampede')} "
        f"rescue={sum(1 for r in results if r['rescue_state'] != 'none')}"
    )
    return results


@scheduled_job(
    trigger="cron",
    operation="market_fuse_intraday",
    trading_day_only=True,
    hour=14,
    minute=33,
    day_of_week="mon-fri",
)
def job_market_fuse_intraday() -> dict[str, object]:
    """每交易日 14:33 · 大盘保险丝盘中槽(design_D §5 market_fuse_check 双槽之一)

    iFinD 实时(代理集/指数/ETF)+ 全 A 快照跌停家数 + PG 分位窗 → L2/护盘命中推 1 张 P0 D 卡
    (14:30-15:00 执行窗内)· 不自动砍仓(人在环中)。
    """
    return run_fuse_intraday()


@scheduled_job(
    trigger="cron",
    operation="market_fuse_verified",
    trading_day_only=True,
    hour=20,
    minute=5,
    day_of_week="mon-fri",
)
def job_market_fuse_verified() -> dict[str, object]:
    """每交易日 20:05 · 大盘保险丝复核槽(EOD 全灌后 · tushare 19:40 + etf_quote 19:45)

    纯 PG 真值复算双侧判定 → ON CONFLICT 刷新 verified_2005 行(只写库不推卡 · 防狼来了)·
    当晚研究会/次日证据包读 fuse_state。
    """
    return run_fuse_verified()


__all__ = [
    "ETF_CODES",
    "SLOT_INTRADAY",
    "SLOT_VERIFIED",
    "gather_rescue_intraday",
    "gather_rescue_verified",
    "gather_stampede_intraday",
    "gather_stampede_verified",
    "job_market_fuse_intraday",
    "job_market_fuse_verified",
    "judge_rescue",
    "judge_stampede",
    "percentile_of",
    "run_fuse_intraday",
    "run_fuse_replay",
    "run_fuse_verified",
]
