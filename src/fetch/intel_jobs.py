"""DEC-068 Batch 1 Step 1.2 · v4 数据采集层 fetch jobs(2026-05-15 起 ship)

层 0 数据采集层 · 0 LLM · akshare API 直拉 · 写 PG intraday_analysis
source_type='local_fetch' · 跟既有 intraday_jobs.py(持仓 + LHB)分离
DEC-068 Batch 1 Step 1.2 · 12 fetch job 按顺序 ship · 当前已 ship:
- ✅ fetch_limit_up_15min(2026-05-15)· stock_zt_pool_em
- ✅ fetch_theme_pulse_30min(2026-05-15)· stock_board_concept_name_em
- 🗄️ fetch_capital_flow_30min(2026-05-15 ship · 2026-09-17 DEC-230 D2 删除 · 资金流改 `ifind_capflow` 日频单写)
- ✅ fetch_research_eod(2026-05-14 part 2)· stock_rank_forecast_cninfo(17:00 mon-fri · 当日全市场评级 · API 选型修订)
- ✅ fetch_endgame_5min(2026-05-14 part 2)· stock_zh_a_spot_em(每 5min 14-15 点 · 尾盘异动 · is_endgame_window 标 14:45+)
- ✅ fetch_announcements_1h(2026-05-14 part 2)· stock_notice_report(symbol='全部')· 5 次/日 · meta.high_sig=true 重大公告过滤
- ⏳ 待 ship:
  - fetch_anomaly_5min · SQL 阈值筛(stocks/quotes 表 + adaptive 分位数)
  - fetch_lhb_dilution_eod · SQL 计算(lhb 数据 + 今日 OHLC join)
  - fetch_intraday_news_1h(akshare ArrowInvalid bug · 等修 · 跳过)
  - 留 3 个扩展位

衔接:
- DEC-068 第 6 章 Batch 1 Step 1.2 ship plan
- 0013 PG schema(data_freshness 9 档 + source_type 3 档)
- record_intraday_analysis MCP 5 闸门 hard-code(本地 fetch 走 PG 直 INSERT 不走 MCP · 但 schema 同款)

⚠️ demo 阶段 · 不 import 到 scripts/scheduler/main.py · 不真 cron 跑 ·
   后续完整 Step 1.2 ship 时统一注册到 main.py(下 session 决定)
"""

from __future__ import annotations

import contextlib
import io
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime, timedelta, timezone
from datetime import time as dt_time
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from src.core import news_cooldown as _nc
from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.core.news_source_tz import normalize_news_naive_ts
from src.core.southbound_units import southbound_cum_to_yi
from src.core.time_utils import now_cn, today_cn
from src.db.action_semantics import sell_side_row_sql
from src.db.benchmark_quotes import get_trailing_1d_return_pct
from src.db.pool import db_session
from src.db.regime_context import insert_regime_context
from src.fetch.regime_context_build import (
    blend_regime_sources,
    compute_national_team_signal,
    gather_macro_snapshot_pg,
    gather_margin_signal_pg,
    margin_source_present_pg,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


# ⚠️ BUG 9 防 stdio MCP server 死锁(跟 src/fetch/akshare_adapter 同款)
@contextlib.contextmanager
def _quiet_stderr() -> Any:
    """ak.* 调用期间 redirect stderr 到 BytesIO · 防 stdio MCP server 死锁"""
    with contextlib.redirect_stderr(io.StringIO()):
        yield


# ============================================================
# _safe_akshare_call · 单源 akshare 调用 + 同 task retry + 连败告警(DEC-068 起 · DEC-230 改单源)
# ============================================================
#
# 真因(用户2026-05-16 challenge):akshare 取数失败此前只 logger.error,用户完全不知
# ⇒ 包一层:同 task 内 retry(东财反爬窗口典型 5-10 min)+ 进程内连败计数 + 达阈值推飞书。
#
# 🔴 DEC-230(2026-09-17)改单源 —— 下面四样**同批删除**,删时已没有一处调用传 `fallbacks`:
#    ① `fallbacks=[...]` 备用后端(em → ths / sina 手写换源)
#    ② 每 backend 当日负缓存(DEC-122 批5-1 · 设计目的是「跳过死 backend 直接走 fallback」,
#       且只对 5 / 30 分钟周期 task 有意义 —— 现存调用方全是日 / 周频 job,同日连败 3 轮到不了)
#    ③ 跨 backend 网络故障判定(W1-5 · 要 ≥2 个 backend 同以网络类错误失败才判得出 ⇒ 单源恒 False)
#    ④ `_LAST_BACKEND_USED` 与「backend 真接管」日志 → 18:20 日报【手写换源】段(单源下恒印「无接管」)
#    仍调本函数的只剩 DEC-230 §8.1 待换 iFinD 的免费源 job 与期货豁免类(清单 → `docs/generated/DATA_SOURCES.md` §2)。
#    **一类数据一个源:失败就如实报失败,不换源。**
#
# 告警两道:① 调用方把 err 填进返回值 `error` 键 ⇒ registry 软失败**当次**告警(主);
#          ② 本函数进程内连败计数恰达 `silent_threshold` ⇒ `alert_data_source_all_failed`(兜底 · 进程重启清零)。

_AKSHARE_FAILURE_COUNT: dict[str, int] = {}
#: 连败 N 次推第 ② 道告警(2026-05-18用户钦定 3 → 6 · 当时为 30 分钟周期 task 设;
#: 现存日 / 周频调用方的当次告警走 ①,本线兜的是「调用方没把 err 填进 error 键」那一种)
_AKSHARE_ALERT_THRESHOLD = 6

#: same-task retry(2026-05-18用户钦定)· 共 1+5=6 次尝试、间隔 120s(东财反爬窗口典型 5-10 min)
_AKSHARE_RETRY_COUNT = 5
_AKSHARE_RETRY_DELAY_SEC = 120.0


def _safe_akshare_call(
    task_id: str,
    ak_callable: Any,
    *,
    silent_threshold: int = _AKSHARE_ALERT_THRESHOLD,
    retry_count: int = _AKSHARE_RETRY_COUNT,
    retry_delay_sec: float = _AKSHARE_RETRY_DELAY_SEC,
) -> tuple[Any, str | None]:
    """单源调 akshare · 同 task 内 retry · 连败计数达阈值推飞书(DEC-230 起没有备用后端).

    用法:
        df, err = _safe_akshare_call(
            "fetch_share_pledge_weekly", lambda: ak.stock_gpzy_pledge_ratio_detail_em()
        )
        df, err = _safe_akshare_call("fetch_foo", lambda: ak.foo(), retry_count=0)  # 不 retry

    返:
        (result, None) · 成功 · 该 task 连败计数清零
        (None, err)    · retry 用尽仍失败 · 连败计数 +1(恰达 `silent_threshold` 推告警)·
                         **err 恒为非空串**(调用方据此填 `error` 键 ⇒ registry 软失败告警)
    """
    last_err = ""
    for attempt in range(1 + retry_count):
        try:
            with _quiet_stderr():
                result = ak_callable()
        except Exception as e:  # noqa: BLE001 · 失败一律记 last_err,重试用尽后在循环外大声报
            last_err = f"akshare: {type(e).__name__}: {e!s:.150}"
            if attempt < retry_count:
                logger.warning(
                    f"{task_id} · attempt {attempt + 1}/{1 + retry_count} 挂 · "
                    f"{retry_delay_sec:.0f}s 后 retry · {last_err}"
                )
                time.sleep(retry_delay_sec)
            continue
        if _AKSHARE_FAILURE_COUNT.get(task_id, 0) > 0:
            logger.info(
                f"{task_id} · recovered (attempt {attempt + 1}/{1 + retry_count}) after "
                f"{_AKSHARE_FAILURE_COUNT[task_id]} failures · counter reset"
            )
            _AKSHARE_FAILURE_COUNT[task_id] = 0
        return result, None

    count = _AKSHARE_FAILURE_COUNT.get(task_id, 0) + 1
    _AKSHARE_FAILURE_COUNT[task_id] = count
    logger.error(
        f"{task_id} · akshare 重试 {1 + retry_count} 次仍失败(连败 #{count}/{silent_threshold})· {last_err}"
    )
    if count == silent_threshold:
        try:
            from src.feishu.alerts import alert_data_source_all_failed

            alert_data_source_all_failed(operation=task_id, last_error=last_err, chain=("akshare",))
            logger.warning(f"{task_id} · 连败告警已推 · 连续 {count} 次失败")
        except Exception as alert_err:  # noqa: BLE001
            logger.error(f"{task_id} · 告警推送失败 · {type(alert_err).__name__}: {alert_err}")
    return None, last_err


def _reset_akshare_failure_counter(task_id: str | None = None) -> None:
    """测试用 / 手动 reset · None = 全部 task."""
    if task_id is None:
        _AKSHARE_FAILURE_COUNT.clear()
    else:
        _AKSHARE_FAILURE_COUNT[task_id] = 0


# ============================================================
# 共用 helper · PG INSERT intraday_analysis(source_type='local_fetch')
# ============================================================


# rule:content.five_piece_gate
def _build_meta_layer(
    *,
    reasoning: str,
    falsification: str,
    citations: dict[str, int],
) -> dict[str, Any]:
    """构建 meta_layer · 满足 record_intraday_analysis 5 闸门 hard-code

    fetch jobs 是本地 akshare 直拉 · 没 LLM 推理 · 反偷懒五件套填技术性内容:
    - reasoning:本 fetch job 业务说明
    - falsification:数据失败 fallback 路径(一句 · ≥ 写口 `FALSIFICATION_MIN_CHARS` 字 · DEC-287 E-2 内容门)
    - citations:{"akshare_xxx": N}(数据源 + 行数)
    - training_data_pct:0.0(无 LLM)

    抛 ValueError:reasoning 空 / falsification 短于写口下限 / citations 空 dict
    """
    if not reasoning or not reasoning.strip():
        raise ValueError("meta_layer.reasoning 必非空 string")
    # 🔴 与写口同一把尺(`record_intraday_analysis.FALSIFICATION_MIN_CHARS` · DEC-287 E-2):原本地「≥50 字」是已退役的数量格
    #    (规则时效审计 10-29 · src 文案路逻辑残留 #2)—— 本地比写口还严 = 第二套口径
    from src.mcp_servers.record_intraday_analysis import FALSIFICATION_MIN_CHARS

    if len(falsification.strip()) < FALSIFICATION_MIN_CHARS:
        raise ValueError(
            f"meta_layer.falsification 必 ≥{FALSIFICATION_MIN_CHARS} 字(一句 · DEC-287 E-2)· 当前 {len(falsification)} 字"
        )
    if not isinstance(citations, dict) or len(citations) < 1:
        raise ValueError("meta_layer.citations 必非空 dict 至少 1 key")
    return {
        "reasoning": reasoning,
        "falsification": falsification,
        "citations": citations,
        "training_data_pct": 0.0,
    }


def insert_local_fetch(
    *,
    date: date_type,
    task_id: str,
    category: str,
    scope: str,
    data_layer: dict[str, Any],
    analysis_layer: dict[str, Any],
    meta_layer: dict[str, Any],
    data_freshness: str,
    themes: list[str] | None = None,
    stock_codes: list[str] | None = None,
    confidence: int | None = None,
) -> int:
    """直接 PG INSERT intraday_analysis · source_type='local_fetch' · 返新 id

    与 record_intraday_analysis MCP insert_intraday_analysis 同 schema · 但:
    - source_type 显式 'local_fetch'(0013 钦定 enum 之一)
    - data_layer.source 必为 'mcp_real'(本地 akshare 拉真数据 · 同 mcp_real 语义)
    - 不走 MCP server · Python 直接 db_session

    抛:
    - ValueError · data_layer.source != 'mcp_real'
    - DataSourceError · INSERT RETURNING 空(PG 异常)
    - psycopg.errors.CheckViolation · category / scope / freshness / source_type 违反 check
      → caller 必须 logger.error + skip(不向上 raise · 防一 fetch 错挂全 scheduler)
    """
    if data_layer.get("source") != "mcp_real":
        raise ValueError(
            f"local_fetch 必须 data_layer.source='mcp_real' · 收到 {data_layer.get('source')!r}"
        )
    sql = """
        INSERT INTO intraday_analysis (
            date, task_id, category, scope, themes, stock_codes,
            data_layer, analysis_layer, meta_layer,
            confidence, data_freshness, source_type
        )
        VALUES (
            %(date)s, %(task_id)s, %(category)s, %(scope)s,
            %(themes)s, %(stock_codes)s,
            %(data_layer)s, %(analysis_layer)s, %(meta_layer)s,
            %(confidence)s, %(data_freshness)s, 'local_fetch'
        )
        RETURNING id
    """
    themes_jsonb = Jsonb(themes) if themes is not None else None
    stock_codes_jsonb = Jsonb(stock_codes) if stock_codes is not None else None
    with db_session() as conn:
        cur = conn.execute(
            sql,
            {
                "date": date,
                "task_id": task_id,
                "category": category,
                "scope": scope,
                "themes": themes_jsonb,
                "stock_codes": stock_codes_jsonb,
                "data_layer": Jsonb(data_layer),
                "analysis_layer": Jsonb(analysis_layer),
                "meta_layer": Jsonb(meta_layer),
                "confidence": confidence,
                "data_freshness": data_freshness,
            },
        )
        row = cur.fetchone()
        if row is None:
            raise DataSourceError(
                component="fetch/intel_jobs",
                operation="insert_local_fetch",
                root_cause="INSERT intraday_analysis RETURNING id 空 · PG 异常",
            )
        return int(row["id"])


# ============================================================
# fetch_limit_up_15min · 当日涨停池盘中槽(DEC-230 D4 · iFinD 问财单源)
# ============================================================

#: 开盘时刻(北京)· 09:00 / 09:15 两槽问财今日池必未就绪 ⇒ 合法跳过,不报错
_LIMIT_UP_OPEN = dt_time(9, 30)
#: 真梯队字段上限(近 90 天实测 2 板+ 同日最多 ~25 只 · 防 JSONB 膨胀)
_LADDER_MAX = 30


def limit_up_layer(rows: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    """`ifind_limit_pool.build_rows` 的涨停行 → (`analysis_layer`, `stock_codes`)(纯函数).

    契约形状 = 7 处读方在读的键(t1_fast_lane / event_sentinel / intraday_readings / readiness_packs /
    sentiment_phase rt 槽 / record_intraday_analysis):
    - 排序 = 首次涨停时间升序(同刻按码)⇒ `leaders_top10` 是**最早封板**的 10 只(竞价一字板在前),不是梯队
    - `ladder_2plus` = 连板 ≥2 逐票(板数降序 · 同板按首封 · ≤30 条)—— 高标检测读它
    - 连板数缺位的票只计入 `count_total`(不猜首板还是连板)
    - `stock_codes` = 首封最早 50 只
    """
    ordered = sorted(rows, key=lambda r: (r.get("first_time") or "999999", str(r.get("code"))))

    def _seal_ratio(r: dict[str, Any]) -> float | None:
        # `#730`:封单比 = 封单额 ÷ 流通市值(问财池行自带两列 · 与 market_mainline 龙头封单同口径)· 缺则 None 不猜
        try:
            fd, fmv = float(r.get("fd_amount")), float(r.get("float_mv"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        return round(fd / fmv, 6) if fmv > 0 else None

    def _item(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "code": str(r["code"]),
            "name": str(r.get("stock_name") or ""),
            "consecutive_boards": int(r.get("limit_times") or 0),
            "first_limit_time": str(r.get("first_time") or ""),
            "seal_ratio": _seal_ratio(r),
        }

    known = [r for r in ordered if r.get("limit_times") is not None]
    ladder = sorted(
        (r for r in known if int(r["limit_times"]) >= 2), key=lambda r: -int(r["limit_times"])
    )[:_LADDER_MAX]
    layer = {
        "count_total": len(ordered),
        "count_first_board": sum(1 for r in known if int(r["limit_times"]) == 1),
        "count_second_plus": sum(1 for r in known if int(r["limit_times"]) >= 2),
        "leaders_top10": [_item(r) for r in ordered[:10]],
        "ladder_2plus": [_item(r) for r in ladder],
    }
    return layer, [str(r["code"]) for r in ordered[:50]]


@scheduled_job(
    trigger="cron",
    operation="fetch_limit_up_15min",
    trading_day_only=True,
    minute="*/15",
    # §2.D(2026-08-21 · PLAN-2026-08-20):hour 9-15 → 9-14。收盘后 15:15/30/45 三 fire
    # 与 15:05 终版同值纯冗余;终版由 fetch_limit_up_final 15:05 一枪补。
    hour="9-14",
    day_of_week="mon-fri",
)
def job_fetch_limit_up_15min(now: Any | None = None) -> dict[str, object]:
    """每 15 分钟 9-14 点 · 当日涨停池(iFinD 问财今日问法)写 PG intraday_analysis

    字段表与 16:05 收盘写方 `ifind_limit_pool` 同一份(`QUERIES['U']`)⇒ 盘中池与 `limit_list_daily` 同口径
    (首封时间 HHMMSS · 连板数 = 连续涨停天数 · 行业 = 同花顺二级)。
    cat=limit_up · scope=global · source_type=local_fetch · data_freshness=L1

    失败处理(DEC-230 原则 2 · 无备用源):
    - 09:30 前今日池未就绪 → skipped_reason=pre-open(合法跳过)
    - 开盘后未就绪 / 取数异常 → 返 error(registry 软失败告警)· 不写 PG · 下一槽重取
    - PG INSERT 失败 → pg_insert_failed(不 raise · 防一 fetch 挂全 scheduler)
    """
    from src.fetch import ifind_limit_pool as pool

    today = today_cn()
    # `now` 可注入(`pending_work#279` 范式):它决定「开盘前未就绪 = 合法跳过」还是「开盘后未就绪 = 报错」
    now = now or now_cn()
    try:
        raw = pool.fetch_pools(today, live=True, statuses=("U",))
    except pool.LimitPoolNotReadyError as e:
        if now.time() < _LIMIT_UP_OPEN:
            return {"fetched": 0, "skipped_reason": "pre-open"}
        logger.error(f"fetch_limit_up_15min · 问财今日涨停池未就绪 · {e}")
        return {"fetched": 0, "error": f"问财今日涨停池未就绪 · {e!s:.200}"}
    except Exception as e:  # noqa: BLE001 · 取数异常带错因返回(软失败告警)· 不拖垮 scheduler
        logger.error(f"fetch_limit_up_15min · 问财取数失败 · {type(e).__name__}: {e!s:.200}")
        return {"fetched": 0, "error": f"{type(e).__name__}: {e!s:.200}"}

    _rows = pool.build_rows(today, raw)
    try:
        with db_session() as _c:
            _rows = pool.floor_live_limit_times(_rows, pool.load_prev_up(_c, today))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"fetch_limit_up_15min · 连板兜底跳过 · {type(e).__name__}: {e!s:.100}")
    layer, stock_codes = limit_up_layer(_rows)
    count_total = int(layer["count_total"])
    try:
        new_id = insert_local_fetch(
            date=today,
            task_id="fetch_limit_up_15min",
            category="limit_up",
            scope="global",
            stock_codes=stock_codes,
            data_layer={
                "source": "mcp_real",
                "fetched_at": now.isoformat(),
                "vendor": "ifind",
                "api": "ths_wc(今日 + ifind_limit_pool.QUERIES['U'])",
                "raw_count": count_total,
            },
            analysis_layer=layer,
            meta_layer=_build_meta_layer(
                reasoning=(
                    f"涨停板梯队跟踪 · 当前总数 {count_total} · "
                    f"首板 {layer['count_first_board']} · 连板 {layer['count_second_plus']}"
                ),
                falsification=(
                    "iFinD 问财今日涨停池未就绪 / 取数异常 → 不写 PG + 返 error(软失败告警)· "
                    "非交易日由 trading_day_only=True 拦 · 字段与 16:05 收盘写方同一份 QUERIES['U'] · "
                    "盘中池与收盘 limit_list_daily 的涨停家数差异对照 20:00 情绪相位复核槽"
                ),
                citations={"ifind_ths_wc_limit_up": count_total},
            ),
            data_freshness="L1",
        )
    except Exception as e:
        logger.error(f"fetch_limit_up_15min · PG insert failed · {type(e).__name__}: {e}")
        return {
            "fetched": count_total,
            "error": str(e),
            "pg_insert_failed": True,
        }

    logger.info(
        f"fetch_limit_up_15min ok · date={today} count_total={count_total} "
        f"first={layer['count_first_board']} second_plus={layer['count_second_plus']} pg_id={new_id}"
    )
    return {
        "fetched": count_total,
        "first_board": layer["count_first_board"],
        "second_plus": layer["count_second_plus"],
        "pg_id": new_id,
        "date": today.isoformat(),
    }


@scheduled_job(
    trigger="cron",
    operation="fetch_limit_up_final",
    trading_day_only=True,
    hour=15,
    minute=5,
    day_of_week="mon-fri",
)
def job_fetch_limit_up_final() -> dict[str, object]:
    """§2.D(2026-08-21)· 15:05 涨停池**终版一枪**(收盘终板池定格 · 当日梯队权威版).

    盘中排 9-14 点每 15 分(fetch_limit_up_15min);收盘后池定格,再拉纯冗余。
    终版行 task_id 仍写 'fetch_limit_up_15min'(逻辑复用)⇒ 下游(sector_spike 点火 /
    t1 相关读方)按 task_id + created_at DESC 读,零改动拿到收盘终版。
    """
    return job_fetch_limit_up_15min()


# ============================================================
# fetch_endgame_5min · 尾盘全 A 快照(DEC-230 D1 · iFinD 实时行情单源)
# ============================================================

#: 尾盘快照在全市场快照指标之外多取 5 分钟涨跌幅(涨速榜 · 2026-09-17 真调 `chg_5min` 返 %)
_ENDGAME_EXTRA_INDICATORS = ",chg_5min"


def endgame_layer(
    snap: dict[str, dict[str, Any]], names: dict[str, str], now: datetime
) -> tuple[dict[str, Any], list[str]]:
    """全 A 快照(`ifind_realtime.quotes` 统一键)→ (`analysis_layer`, `stock_codes`)(纯函数).

    - 只收回报交易日 = 今天的行(盘前 / 节假日读到的是上一交易日快照 ⇒ 不当今天)
    - 涨跌停家数按交易所涨跌停价判(`ifind_realtime.limit_state` · ST 5% / 创业板 20% 自动正确),
      不是「涨幅 ≥ 9.95%」近似;另报触板后打开的家数
    - `is_endgame_window` = 14:45-15:30(15:30 后补跑的是收盘静态快照 ⇒ False · DEC-122 批5-3)
    """
    from src.fetch.ifind_realtime import limit_state

    want = now.date().isoformat()
    live = [q for q in snap.values() if q.get("trade_date") == want]
    states = [limit_state(q) for q in live]
    src_key = {"turnover_rate": "turnover", "speed": "speed_5min"}

    def _row(q: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
        out: dict[str, Any] = {"code": q["code"], "name": names.get(q["code"], "")}
        for f in fields:
            out[f] = q.get(src_key.get(f, f))
        return out

    def _top(key: str, n: int, fields: tuple[str, ...]) -> list[dict[str, Any]]:
        ranked = sorted((q for q in live if q.get(key) is not None), key=lambda q: -float(q[key]))
        return [_row(q, fields) for q in ranked[:n]]

    gainers = _top("change_pct", 20, ("change_pct", "price", "amount", "turnover_rate"))
    by_amount = _top("amount", 20, ("amount", "change_pct", "turnover_rate"))
    speed = _top("speed_5min", 10, ("speed", "change_pct", "amount"))
    amount_sum = sum(float(q["amount"]) for q in live if q.get("amount") is not None)
    layer = {
        "count_total": len(live),
        "count_up": sum(1 for q in live if (q.get("change_pct") or 0) > 0),
        "count_down": sum(1 for q in live if (q.get("change_pct") or 0) < 0),
        "count_limit_up": states.count("up_sealed"),
        "count_limit_down": states.count("down_sealed"),
        "count_limit_broken": states.count("up_broken"),
        "amount_sum_yi": round(amount_sum / 1e8, 2),
        "is_endgame_window": (now.hour == 14 and now.minute >= 45)
        or (now.hour == 15 and now.minute <= 30),
        "snapshot_time": now.isoformat(),
        "top_20_gainers": gainers,
        "top_20_amount": by_amount,
        "top_10_speed": speed,
    }
    seen: set[str] = set()
    codes: list[str] = []
    for item in gainers + by_amount + speed:
        c = str(item["code"])
        if c and c not in seen:
            seen.add(c)
            codes.append(c)
    return layer, codes[:50]


def _is_nan(value: Any) -> bool:
    """检查 pandas 值是否 NaN(避开 import pandas · 容错小工具)"""
    try:
        return value != value  # NaN 唯一不等于自己的值
    except (TypeError, ValueError):
        return False


# ============================================================
# fetch_daily_quotes_eod · DEC-068 P0 第 2 项(2026-05-14)· 每日 15:30 拉全 A EOD
# ============================================================


def _safe_float_or_none(v: Any) -> float | None:
    """spot 行的 numeric 字段 → float | None(NaN / "" / None → None)"""
    if v is None or _is_nan(v):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    import math

    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _safe_int_or_none(v: Any) -> int | None:
    """spot 行的 volume 字段(bigint)→ int | None"""
    f = _safe_float_or_none(v)
    if f is None:
        return None
    return int(f)


# DEC-079 治本(2026-05-23 P0-04 · 真测 5/22 19:07 sina backend N 股全 reject)
# 真因:akshare sina `stock_zh_a_spot()` 真核返 `代码` 字段带 sh/sz/bj 前缀
#       (akshare/stock/stock_zh_a_sina.py:84 big_df.columns 重命名但未 strip)·
#       em `stock_zh_a_spot_em()` 真核返 6 位纯数字 · 不一致
# 真核:lhb_writer._is_a_share_code 真核 reject len ≠ 6 · sina 全 reject
# 治本:fetch_daily_quotes_eod 调 helper 标准化 code · sina/em 真核一致后再过滤
def _normalize_ashare_code(raw_code: str) -> str:
    """A 股 code 标准化 · strip sh/sz/bj 前缀 · 走 6 位纯数字

    sina backend → 'sh688981' / 'sz000988' / 'bj430047' → '688981' / '000988' / '430047'
    em backend → '688981' (no-op)
    其他格式 → 原样返回(`_is_a_share_code` 后续真核 reject)
    """
    if not raw_code:
        return raw_code
    code = raw_code.strip().lower()
    if len(code) > 6 and code[:2] in ("sh", "sz", "bj"):
        return code[2:]
    return raw_code.strip()


# 🔴 DEC-230 D1(2026-09-17)· 15:30 `fetch_daily_quotes_eod` 已迁 `src/fetch/ifind_eod.py`(iFinD 单写方)。
#    原 tushare 头 / 东财 / 新浪 / 腾讯补估值四段换头链整段删除 —— 同一列前后几天由不同家写、表上看不出来
#    (`pe_static` 实测只有 08-26 与 09-10 两天有值,且两天口径还不同)。


# ============================================================
# fetch_anomaly_5min · DEC-068 Batch 1 · 2026-05-15 ship
# ============================================================

# hard-coded 阈值(首日 fallback · 5/16+ accumulate 后切 adaptive 分位数)
ANOMALY_STRONG_PCT_THRESHOLD = 5.0  # |pct_change| > 5% · 强异动
ANOMALY_MILD_PCT_THRESHOLD = 3.0  # |pct_change| > 3% · 中异动
# §2.C ④ 时标异常容差 = 一个 bar 粒度:数据源 5min 线含正在形成的未完成 bar,
# 按 A 股惯例标注区间**结束**时刻 ⇒ 正常盘中 snapshot_time 恒领先本地时钟 3-4 分钟
SNAPSHOT_LEAD_TOLERANCE_MIN = 5


def _is_snapshot_stale(snapshot_time: str, now: datetime) -> bool:
    """§2.C ④ 数据源时标异常判定:snapshot 领先当前时刻**超一个 bar 粒度**才算异常.

    ⚠️ 2026-08-21 上线首日订正(原「> now 即异常」100% 误报):snapshot_time 取自数据源
    5min bar 的 datetime,A 股分钟线惯例 bar 标注区间结束时刻且含未完成 bar ⇒ 正常盘中
    恒领先本地时钟(PG 实测 08-21 全天 47/48 行 lead=+4min,午休定格行 +94min)⇒
    元组比较 (hh,mm)>(now.h,now.m) 每张卡都标「时钟漂移」,而上游时钟并没有漂。
    容差 5 分钟 = bar 粒度上界(未完成 bar 最多前瞻一个完整粒度);
    设计要抓的真异常照抓:午休 guard 失效 11:35 读到定格 13:00 快照 = 领先 85min。
    """
    if not snapshot_time or len(snapshot_time) < 5:
        return False
    try:
        hh, mm = int(snapshot_time[:2]), int(snapshot_time[3:5])
    except (TypeError, ValueError):
        return False
    lead_min = (hh * 60 + mm) - (now.hour * 60 + now.minute)
    return lead_min > SNAPSHOT_LEAD_TOLERANCE_MIN


def _read_latest_holdings_snapshot(today: date_type) -> dict[str, Any] | None:
    """读当日**读数表**最新行拼成 snapshot(DEC-218 ⑧-3 · 2026-09-05 接替 `fetch_holdings_5min`).

    返 `{"snapshot_time": "HH:MM", "per_stock": [{code, time, close, pct_change, buckets}]}`;
    当日无行(`intraday_readings_job` 未落 / 三类票为空)→ 返 None。
    函数名沿用:四处单测按名 monkeypatch,改名 = 四处同改却零收益。
    """
    try:
        from src.fetch.intraday_readings import snapshot_for_anomaly

        with db_session() as conn:
            return snapshot_for_anomaly(conn, today)
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"fetch_anomaly_5min · read readings snapshot failed · {type(e).__name__}: {e}"
        )
        return None


def _classify_anomalies(
    per_stock: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按 pct_change 阈值分级:强(>5%) / 中(>3% ≤5%)· 返 (strong, mild)

    pct_change None / 缺失 → 当 0 处理(无异动)
    含正/负真核 abs 值真核都算 · 真核同时返 sign 方向(up/down)
    """
    strong: list[dict[str, Any]] = []
    mild: list[dict[str, Any]] = []
    for stock in per_stock:
        pct = stock.get("pct_change")
        if pct is None:
            continue
        try:
            pct_val = float(pct)
        except (TypeError, ValueError):
            continue
        abs_pct = abs(pct_val)
        direction = "up" if pct_val > 0 else "down"
        entry = {
            "code": stock.get("code", ""),
            "pct_change": pct_val,
            "direction": direction,
            "close": stock.get("close"),
            "volume": stock.get("volume"),
            "amount": stock.get("amount"),
            "time": stock.get("time", ""),
        }
        if abs_pct > ANOMALY_STRONG_PCT_THRESHOLD:
            strong.append(entry)
        elif abs_pct > ANOMALY_MILD_PCT_THRESHOLD:
            mild.append(entry)
    return strong, mild


def _read_prev_anomaly_strong(today: date_type) -> dict[str, str] | None:
    """读当日**上一条**已落库 anomaly 行的强档名单 {code: direction}(§2.C 事件级触发的比对基准).

    返 None = 当日尚无 anomaly 行(首轮 · 全部强档都算「首见」)。
    读失败也返 None(fail-open 方向:比对不出 → 按首见处理 → 宁推勿漏)。
    落库态比对(非进程内存)⇒ scheduler 重启安全(PLAN §2.C 明示)。
    """
    sql = """
        SELECT analysis_layer FROM intraday_analysis
        WHERE task_id = 'fetch_anomaly_5min' AND date = %(today)s
        ORDER BY created_at DESC LIMIT 1
    """
    try:
        with db_session() as conn, conn.execute(sql, {"today": today}) as cur:
            row = cur.fetchone()
            if not row:
                return None
            al = row.get("analysis_layer") if isinstance(row, dict) else row["analysis_layer"]
            if not isinstance(al, dict):
                return None
            out: dict[str, str] = {}
            for s in al.get("anomaly_stocks_strong") or []:
                if isinstance(s, dict) and s.get("code"):
                    out[str(s["code"])] = str(s.get("direction") or "")
            return out
    except Exception as e:  # noqa: BLE001
        logger.warning(f"fetch_anomaly_5min · 读上一条 anomaly 行失败(按首见处理)· {e}")
        return None


def _read_today_seen_strong(today: date_type) -> set[str]:
    """当日**全部**已落库 anomaly 行的强档码并集(ISSUE-0821I · 2026-08-21).

    「首见」的比对基准从「上一条行」改为「当日已见集」:±5% 档位边界震荡的票
    反复进出强档时,只有当日第一次算 new_strong(同指纹卡一天 3 推的根治)。
    落库态重建 ⇒ 重启安全;读失败返空集(fail-open:全按首见 · 宁推勿漏)。
    """
    sql = """
        SELECT DISTINCT jsonb_array_elements(analysis_layer->'anomaly_stocks_strong')->>'code'
               AS code
        FROM intraday_analysis
        WHERE task_id = 'fetch_anomaly_5min' AND date = %(today)s
    """
    try:
        with db_session() as conn, conn.execute(sql, {"today": today}) as cur:
            return {
                str(r["code"] if isinstance(r, dict) else r[0])
                for r in cur.fetchall()
                if (r["code"] if isinstance(r, dict) else r[0])
            }
    except Exception as e:  # noqa: BLE001
        logger.warning(f"fetch_anomaly_5min · 读当日已见集失败(全按首见)· {e}")
        return set()


def _detect_anomaly_events(
    strong: list[dict[str, Any]],
    mild: list[dict[str, Any]],
    prev_strong: dict[str, str] | None,
    day_seen: set[str] | None = None,
) -> list[dict[str, Any]]:
    """§2.C 事件判定:① 当日首见强档新码 ② 上一条强档码方向翻转(仍在强/中档)· 纯函数.

    「首见」= 不在**当日已见集**(day_seen · ISSUE-0821I 边界震荡治本);
    「翻转」仍与**上一条行**比(方向变化是时点事件,多次翻转各算一次 · 拍板留权:值得再推)。
    day_seen=None 向后兼容退回旧语义(仅与上一条行比)。
    """
    events: list[dict[str, Any]] = []
    prev = prev_strong or {}
    first_seen_base = day_seen if day_seen is not None else set(prev)
    for s in strong:
        code = str(s.get("code") or "")
        if not code:
            continue
        if code not in first_seen_base:
            events.append({**s, "event": "new_strong"})
        elif code in prev and prev[code] and str(s.get("direction") or "") != prev[code]:
            events.append({**s, "event": "flip"})
    # 翻转判定扩到中档:强档码跌落中档且方向反转,同样是值得知道的事件
    for s in mild:
        code = str(s.get("code") or "")
        if code in prev and prev[code] and str(s.get("direction") or "") != prev[code]:
            events.append({**s, "event": "flip"})
    return events


def _active_holding_codes() -> set[str]:
    """active 持仓码集合(§2.C 卡面持仓/候选标注用)· 失败返空集(标注降级为全 [候选])."""
    try:
        with (
            db_session() as conn,
            conn.execute("SELECT code FROM holdings WHERE closed_at IS NULL") as cur,
        ):
            return {str(r["code"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"fetch_anomaly_5min · 持仓码查询失败(标注降级)· {e}")
        return set()


def run_fetch_anomaly_5min(now: Any | None = None, *, push: bool = True) -> dict[str, object]:
    """SQL 阈值筛持仓 + 候选异动 · 写 PG intraday_analysis · `push=False` = 不推独立卡,段随返回值 `segment` 交宿主

    异动信号(hard-coded 阈值 · 5/16+ 累积后切 adaptive 分位数):
    - 强异动:|pct_change| > 5%
    - 中异动:|pct_change| > 3% AND ≤ 5%

    源数据:`intraday_readings_5min` 当日最新行(三类票:持仓 ∪ 当日 armed 预案票 ∪ 方向内当日点火票 ·
    DEC-218 ⑧-3 · 2026-09-05 接替 fetch_holdings_5min 快照)

    cat=anomaly · scope=global · source_type=local_fetch · data_freshness=L1
    stock_codes:strong + mild 合并 list

    §2.C(2026-08-21 · PLAN-2026-08-20):
    - **事件级推卡**:「首见强档新码」比对**当日已见集**(ISSUE-0821I)· 「方向翻转」比对上一条落库行,命中才推;
      无新事件不推卡(PG 行照写 · 数据链完整)。
    - 午休 cron guard(装饰器 hour + 入口断言双保险)· snapshot 领先 now 超一个 bar 粒度
      (>5min)标时标异常(bar 区间末端标注惯例天然 +3~4min 不算 · 08-21 上线首日订正)。

    失败处理:
    - 读数表当日 0 行 / 无数据 → log info + 不写 PG + 返 skipped_reason
    - PG INSERT 失败 → log error + 返 pg_insert_failed(不 raise · 防一 fetch 挂全 scheduler)
    """
    today = today_cn()
    # §2.C 午休入口断言(cron 编辑错误的第二道保险 · 装饰器 hour 已排掉 12 点档)
    # 🔴 `now` 可注入(`pending_work#279`)· 原来这里是裸挂钟,测试只能靠 autouse fixture
    #    把 `now_cn` 冻住 —— 而**忘记加 fixture 的下一条测试会在午休时段红**,
    #    且那种红长得像「刚才那次改动弄坏了什么」。生产调用不传 = 行为一字不变。
    _now = now or now_cn()
    if (_now.hour == 11 and _now.minute > 31) or _now.hour == 12:
        logger.info(f"fetch_anomaly_5min · 午休窗跳过({_now:%H:%M})")
        return {"fetched": 0, "skipped_reason": "lunch-break"}
    snapshot = _read_latest_holdings_snapshot(today)
    if not snapshot:
        logger.info(f"fetch_anomaly_5min · no intraday_readings rows for {today}")
        return {"fetched": 0, "skipped_reason": "no-holdings-snapshot"}

    per_stock = snapshot.get("per_stock") or []
    if not per_stock:
        logger.info(f"fetch_anomaly_5min · intraday_readings snapshot empty per_stock for {today}")
        return {"fetched": 0, "skipped_reason": "empty-snapshot"}

    strong, mild = _classify_anomalies(per_stock)
    count_strong = len(strong)
    count_mild = len(mild)
    anomaly_stocks = [s["code"] for s in strong + mild if s.get("code")]

    snapshot_time = str(snapshot.get("snapshot_time") or "")
    # §2.C ④ 数据源时标异常:snapshot 领先当前北京时刻超一个 bar 粒度才标(判定见 _is_snapshot_stale)
    snapshot_stale = _is_snapshot_stale(snapshot_time, _now)

    # §2.C ① 事件级判定(读落库态 · 在本轮 INSERT 之前读 = 拿到的是上一轮)
    prev_strong = _read_prev_anomaly_strong(today)
    day_seen = _read_today_seen_strong(today)  # ISSUE-0821I · 首见比对当日已见集
    new_events = _detect_anomaly_events(strong, mild, prev_strong, day_seen)

    # 飞书 alert:有新事件才推(§2.C)· 全量数据照写 PG(下方 insert)
    # DEC-245 D8.1:push=False 时不推独立卡,段材料随返回值交宿主「盘中事实卡」渲染(判据 / 去重不变)
    segment: dict[str, object] = {
        "strong": strong,
        "mild": mild,
        "snapshot_time": snapshot_time,
        "new_events": new_events,
        "holding_codes": _active_holding_codes() if (strong or mild) else set(),
        "snapshot_stale": snapshot_stale,
    }
    if push:
        try:
            from src.feishu.alerts import alert_anomaly_intraday

            alert_anomaly_intraday(
                strong=strong,
                mild=mild,
                snapshot_time=snapshot_time,
                new_events=new_events,
                holding_codes=segment["holding_codes"],  # type: ignore[arg-type]
                snapshot_stale=snapshot_stale,
            )
        except Exception as e:  # noqa: BLE001
            logger.error(f"fetch_anomaly_5min · feishu alert failed · {type(e).__name__}: {e}")

    try:
        new_id = insert_local_fetch(
            date=today,
            task_id="fetch_anomaly_5min",
            category="anomaly",
            scope="global",
            stock_codes=anomaly_stocks,
            data_layer={
                "source": "mcp_real",
                "fetched_at": now_cn().isoformat(),
                "upstream_task": "intraday_readings_job",
                "upstream_snapshot_time": snapshot_time,
                "raw_count": len(per_stock),
            },
            analysis_layer={
                "count_total_monitored": len(per_stock),
                "count_strong": count_strong,
                "count_mild": count_mild,
                "anomaly_stocks_strong": strong,
                "anomaly_stocks_mild": mild,
                "thresholds": {
                    "strong_pct": ANOMALY_STRONG_PCT_THRESHOLD,
                    "mild_pct": ANOMALY_MILD_PCT_THRESHOLD,
                    "mode": "hard_coded",  # 5/16+ adaptive 切换后真核改 "adaptive_p95"
                },
            },
            meta_layer=_build_meta_layer(
                reasoning=(
                    f"持仓+候选 {len(per_stock)} 股异动筛(snapshot {snapshot_time}) · "
                    f"强 {count_strong} · 中 {count_mild} · "
                    f"hard-coded 阈值 强 >{ANOMALY_STRONG_PCT_THRESHOLD}% / "
                    f"中 >{ANOMALY_MILD_PCT_THRESHOLD}%"
                ),
                falsification=(
                    "源数据 = intraday_readings_5min 当日最新行(DEC-218 ⑧-3)· 上游 0 行时本 task skip · "
                    "PG insert 失败 logger.error 跳过 · pct_change None / 缺失视为无异动 · "
                    "首日 hard-coded 阈值(5/16+ 累积 ≥5 day 后切 adaptive 分位数 top 5%)· "
                    "异动 ≠ 买卖信号 · 仅供下游 LLM funnel R1-R4 真核读取"
                ),
                citations={"holdings_5min_snapshot": len(per_stock)},
            ),
            data_freshness="L1",
        )
        logger.info(
            f"fetch_anomaly_5min done · id={new_id} · monitored={len(per_stock)} "
            f"strong={count_strong} mild={count_mild}"
        )
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"fetch_anomaly_5min · intraday_analysis INSERT failed · {type(e).__name__}: {e!s:.150}"
        )
        return {
            "fetched": len(per_stock),
            "count_strong": count_strong,
            "count_mild": count_mild,
            "pg_insert_failed": True,
            "segment": segment,
        }

    return {
        "fetched": len(per_stock),
        "count_strong": count_strong,
        "count_mild": count_mild,
        "segment": segment,
    }


# ============================================================
# fetch_lhb_dilution_eod · DEC-068 Batch 1 · 2026-05-15 ship
# ============================================================

DILUTION_LOW_THRESHOLD = 0.50  # top1_buy_pct >= 0.50 → 单一头部主导 · 非稀释 = low
DILUTION_HIGH_THRESHOLD = 0.30  # top1_buy_pct < 0.30 → 多席位分摊 · 高稀释 = high


def _calc_per_stock_dilution(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """从 actions rows(单股 真核 N 个席位 行)计算 dilution metric

    输入:rows = [{seat_id, buy_amount, sell_amount, net_amount}, ...]
    dilution_level:
    - high(高稀释 · 多席位分摊):top1_buy_pct < 0.30
    - medium:0.30 ≤ top1_buy_pct < 0.50
    - low(单一头部主导 · 非稀释):top1_buy_pct >= 0.50
    - None:sum(buy_amount)=0(全卖/全 NULL)真核 dilution 无意义
    """
    num_seats = len(rows)
    buys = [float(r.get("buy_amount") or 0.0) for r in rows]
    sells = [float(r.get("sell_amount") or 0.0) for r in rows]
    nets = [float(r.get("net_amount") or 0.0) for r in rows]
    num_buy_seats = sum(1 for b in buys if b > 0)
    num_sell_seats = sum(1 for s in sells if s > 0)
    total_buy = sum(buys)
    total_sell = sum(sells)
    net = sum(nets)

    top1_buy_pct: float | None = None
    dilution_level: str | None = None
    if total_buy > 0:
        top1_buy = max(buys)
        top1_buy_pct = top1_buy / total_buy
        if top1_buy_pct < DILUTION_HIGH_THRESHOLD:
            dilution_level = "high"
        elif top1_buy_pct < DILUTION_LOW_THRESHOLD:
            dilution_level = "medium"
        else:
            dilution_level = "low"

    return {
        "num_seats": num_seats,
        "num_buy_seats": num_buy_seats,
        "num_sell_seats": num_sell_seats,
        "total_buy": round(total_buy, 2),
        "total_sell": round(total_sell, 2),
        "net": round(net, 2),
        "top1_buy_pct": round(top1_buy_pct, 4) if top1_buy_pct is not None else None,
        "dilution_level": dilution_level,
    }


def _read_today_lhb_actions(today: date_type) -> dict[str, list[dict[str, Any]]]:
    """读当日 actions 真核分组到 stock_code → rows list · PG 失败 / 0 行 → 返 {}"""
    sql = """
        SELECT stock_code, seat_id, buy_amount, sell_amount, net_amount
        FROM actions
        WHERE trade_date = %(today)s
        ORDER BY stock_code, ABS(COALESCE(net_amount, 0)) DESC
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    try:
        with db_session() as conn, conn.execute(sql, {"today": today}) as cur:
            for row in cur.fetchall():
                code = str(row["stock_code"])
                grouped.setdefault(code, []).append(
                    {
                        "seat_id": row["seat_id"],
                        "buy_amount": row["buy_amount"],
                        "sell_amount": row["sell_amount"],
                        "net_amount": row["net_amount"],
                    }
                )
    except Exception as e:  # noqa: BLE001
        logger.error(f"fetch_lhb_dilution_eod · read actions failed · {type(e).__name__}: {e}")
        return {}
    return grouped


# ============================================================
# board_ratio_calc · DEC-068 Batch 1 precompute · 2026-05-16 ship
# ============================================================


def _classify_board(code: str) -> str:
    """按 code 分板块(信息性 · DEC-068 取消硬约束 · 仅供用户个人风险偏好参考)

    PLAN 1.14:分类走 `core.board_rules` 单一真相 —— 原实现按 `4`/`8` 开头认北交所,
    **漏 920 号段**(现役北交所票全在那儿),920xxx 会被归成 other 而不进 bse 桶。
    """
    from src.core.board_rules import (
        BOARD_BSE,
        BOARD_CHINEXT,
        BOARD_MAIN,
        BOARD_STAR,
        board_of,
    )

    return {
        BOARD_STAR: "starboard",
        BOARD_CHINEXT: "chinext",
        BOARD_BSE: "bse",
        BOARD_MAIN: "main",
    }.get(board_of(code) or "", "other")


def _read_today_board_rows(today: date_type) -> list[dict[str, Any]]:
    """读 daily_quotes today + 前 1 交易日 close 真核 LAG 真核 算 direction · 失败返 []

    ⚠️ 2026-05-18 顺手修 · 老 bug AmbiguousColumn(USING 不合并 close · r.close vs d.close 歧义)
    真核 显式 r.close 真核 防 ambiguous · 仅取 d.amount(close 走 recent CTE 自带)
    """
    sql = """
        WITH recent AS (
            SELECT code, trade_date, close,
                   LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
            FROM daily_quotes
            -- 🔴 2026-10-09(长假普查 A9):LAG 取前收的窗口 10 → 20 自然日(春节相邻交易日隔 11 天 ⇒ 前收 NULL、整表 0 行)
            WHERE trade_date BETWEEN (%(today)s::date - INTERVAL '20 days')::date AND %(today)s
        )
        SELECT r.code, r.close, r.prev_close, d.amount
        FROM recent r
        JOIN daily_quotes d USING (code, trade_date)
        WHERE r.trade_date = %(today)s AND r.prev_close IS NOT NULL
    """
    try:
        with db_session() as conn, conn.execute(sql, {"today": today}) as cur:
            return [
                {
                    "code": str(r["code"]),
                    "close": float(r["close"] or 0),
                    "prev_close": float(r["prev_close"] or 0),
                    "amount": float(r["amount"] or 0),
                }
                for r in cur.fetchall()
            ]
    except Exception as e:  # noqa: BLE001
        logger.error(f"board_ratio_calc · read daily_quotes failed · {type(e).__name__}: {e}")
        return []




_SELL_SIDE_ROW_D = sell_side_row_sql("d")


# ============================================================
# regime_check · DEC-068 Batch 1 precompute · 2026-05-16 ship
# ============================================================

REGIME_BULL_THRESHOLD = 0.55  # up_pct > 0.55 → bull
REGIME_BEAR_THRESHOLD = 0.45  # up_pct < 0.45 → bear

# ⚠️ 2026-05-18 顺手治本(用户钦定 ship 真测发现)· _compute_regime v1 返 bull/bear/sideways
# 但 daily_regime.regime 真实 schema check 允许 6 档(0013 migration · REGIME_VALUES):
#   early_bull / main_rise / top / correction / late_bear / oscillation
# 不加 mapping → INSERT 永远 CheckViolation · daily_regime 表永远 0 行(从 ship 5-16 起未 INSERT 成功)
# 治本:v1 简化 3 档 → schema 6 档保守 mapping(后续 v3 走 5 维度细化时升级到精细 6 档)
_REGIME_V1_TO_DB_MAP: dict[str, str] = {
    "bull": "main_rise",  # bull → 主升浪(保守 · 不上 early_bull 防过早)
    "bear": "late_bear",  # bear → 末段熊(保守 · 不上 correction)
    "sideways": "oscillation",  # sideways → 震荡
    "unknown": "oscillation",  # 兜底 · unknown 走震荡(中性)
}
#: 🔴 全盘复盘 12-03 · A4 / M046:日度牛熊卡面与读口的显示名改成它真量的东西(当天全 A 上涨家数占比过不过半)·
#:   库里的枚举值不改(读方多 · 只改显示层)· 标「背景 · 不进打法表开关」
DAILY_REGIME_DISPLAY: dict[str, str] = {
    "main_rise": "上涨家数过半",
    "late_bear": "上涨家数不过半",
    "oscillation": "上涨家数约一半",
}
DAILY_REGIME_NOTE = "背景 · 不进打法表开关"


def daily_regime_display(regime: str | None) -> str:
    """日度牛熊的显示名(纯函数 · 库值 ⇒ 人话 · 认不出原样返回)."""
    return DAILY_REGIME_DISPLAY.get(str(regime or ""), str(regime or "—"))


def _compute_regime(up_count: int, down_count: int, flat_count: int) -> dict[str, Any]:
    """从 up/down/flat counts 计算 regime + confidence

    regime:
    - 'bull':up_pct > 0.55
    - 'bear':up_pct < 0.45
    - 'sideways':其他

    confidence(1-10):abs(up_pct - 0.5) * 20 真核 capped(0.5 → 0 · 1.0 → 10)
    """
    total = up_count + down_count + flat_count
    if total == 0:
        return {
            "regime": "unknown",
            "confidence": 1,
            "up_pct": 0.0,
            "down_pct": 0.0,
            "flat_pct": 0.0,
        }
    up_pct = up_count / total
    down_pct = down_count / total
    flat_pct = flat_count / total
    if up_pct > REGIME_BULL_THRESHOLD:
        regime = "bull"
    elif up_pct < REGIME_BEAR_THRESHOLD:
        regime = "bear"
    else:
        regime = "sideways"
    confidence = max(1, min(10, int(abs(up_pct - 0.5) * 20)))
    return {
        "regime": regime,
        "confidence": confidence,
        "up_pct": round(up_pct, 4),
        "down_pct": round(down_pct, 4),
        "flat_pct": round(flat_pct, 4),
    }


# ============================================================
# daily_regime v2 · 5 维度升级 + cosine 历史相似 top3(2026-05-18 治本 ·用户钦定)
# ============================================================


def theme_concentration(flows: list[float]) -> float | None:
    """纯函数:各概念主力净流入的绝对值 ⇒ |top 5| / |全部|(0-1)· 空 / 全 0 ⇒ None."""
    vals = [abs(float(x)) for x in flows if x is not None]
    total = sum(vals)
    if total <= 0:
        return None
    return round(sum(sorted(vals, reverse=True)[:5]) / total, 4)


def _compute_5dim_regime_features(review_date: date_type) -> dict[str, float | None]:
    """算 review_date 当日 5 维度 regime 特征向量(2026-05-18 治本 ·用户钦定 v2)

    5 维度选择(基于现有 PG 数据 · 不引入新依赖):
    1. up_pct · 全 A 涨股比例(0-1)· v1 已算 · 这里返 None 由 caller 填入
    2. capital_flow_main_net_yi · 主力净流入(亿元 · sign 重要 · `market_capital_flow_daily.net_amount_yi` = 超大 + 大)
    3. limit_up_n · 当日真涨停家数(`limit_list_daily` limit_status='U')
    4. lhb_net_amount_yi · LHB 游资当日净额(亿元 · actions 表)
    5. theme_concentration_score · 题材资金集中度(概念主力净流入 |top 5| / |全部| · 0-1 · `concept_flow_history`)

    🔴 2026-10-27 治本(盯盘会话审 06:55 班):2 与 5 原读 `intraday_analysis` 的 capital_flow / theme 两类 global 行 ——
       capital_flow 行 09-17 后无人再写(DEC-230 换单写方)、theme 行改由市场主线页写成摘要形状 ⇒ 两维**每天都缺**
       (10-08 起 13 天全 missing_dims=2 · 置信多为 1)· 3 原数的是「limit_up 快照写了几次」(10-26 = 87)不是涨停家数(59)。
       ⇒ 2 / 5 改读现役 iFinD 落库表;3 换键名 `limit_up_n`(含义变了 · 旧行的快照次数不许当同一维去比相似度)。

    数据缺位策略(D8.5 数据缺位分级):
    - 每个维度 None = 当日无数据(下游 cosine 真核 跳此维度计算)
    - 全 None = 极早期(空表)· caller 走 confidence=1 不阻塞

    返:dict 5 key · None 或 float · up_pct 留 caller 填(避免 double query daily_quotes)
    """
    features: dict[str, float | None] = {
        "up_pct": None,
        "capital_flow_main_net_yi": None,
        "limit_up_n": None,
        "lhb_net_amount_yi": None,
        "theme_concentration_score": None,
    }
    try:
        with db_session() as conn:
            # 2 · 主力净流入(全市场 · 超大 + 大 · iFinD 19:30 落库)
            with conn.execute(
                "SELECT net_amount_yi FROM market_capital_flow_daily WHERE trade_date = %(d)s",
                {"d": review_date},
            ) as cur:
                r = cur.fetchone()
                if r and r["net_amount_yi"] is not None:
                    with contextlib.suppress(TypeError, ValueError):
                        features["capital_flow_main_net_yi"] = float(r["net_amount_yi"])
            # 3 · 当日真涨停家数
            with conn.execute(
                """
                SELECT COUNT(*) AS n
                FROM limit_list_daily
                WHERE trade_date = %(d)s AND limit_status = 'U'
                """,
                {"d": review_date},
            ) as cur:
                r = cur.fetchone()
                n = (r["n"] if isinstance(r, dict) else r[0]) if r else 0
                if n:
                    features["limit_up_n"] = float(n)
            # 4 · lhb_net_amount_yi · actions 表当日所有 net_amount sum
            with conn.execute(
                """
                SELECT COALESCE(SUM(net_amount), 0) AS net_sum
                FROM actions
                WHERE trade_date = %(d)s
                """,
                {"d": review_date},
            ) as cur:
                r = cur.fetchone()
                if r:
                    net_sum = r["net_sum"] if isinstance(r, dict) else r[0]
                    with contextlib.suppress(TypeError, ValueError):
                        features["lhb_net_amount_yi"] = float(net_sum or 0) / 1e8
            # 5 · 题材资金集中度 = 概念主力净流入 |top 5| / |全部|(iFinD 概念日资金流)
            with conn.execute(
                "SELECT main_net_inflow_yi FROM concept_flow_history "
                "WHERE snapshot_date = %(d)s AND period = 'day' AND main_net_inflow_yi IS NOT NULL",
                {"d": review_date},
            ) as cur:
                flows = []
                for r in cur.fetchall():
                    v = r["main_net_inflow_yi"] if isinstance(r, dict) else r[0]
                    with contextlib.suppress(TypeError, ValueError):
                        flows.append(abs(float(v)))
            features["theme_concentration_score"] = theme_concentration(flows)
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"_compute_5dim_regime_features · query failed · {type(e).__name__}: {e!s:.150}"
        )
    return features


def _cosine_similarity(vec_a: list[float | None], vec_b: list[float | None]) -> float | None:
    """cosine similarity 真核 容忍 None(单维度 None 跳过)

    None vs Number = 跳此维度(不强行 0 化避免 cosine 被拉低)
    全 None = 返 None(caller 判 None 跳过此 pair)
    """
    if len(vec_a) != len(vec_b):
        return None
    pairs = [(a, b) for a, b in zip(vec_a, vec_b, strict=True) if a is not None and b is not None]
    if not pairs:
        return None
    dot = sum(a * b for a, b in pairs)
    norm_a = (sum(a * a for a, _ in pairs)) ** 0.5
    norm_b = (sum(b * b for _, b in pairs)) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return None
    return dot / (norm_a * norm_b)


def _zscore_vectors(
    today: list[float | None], history: list[list[float | None]]
) -> tuple[list[float | None], list[list[float | None]]]:
    """按历史每一维的均值与标准差标准化今天和历史(纯函数)· 某维没有波动 ⇒ 这一维记 None(不参与余弦)."""
    means: list[float | None] = []
    sds: list[float | None] = []
    for i in range(len(today)):
        vals = [float(x) for v in history if (x := v[i]) is not None]
        if len(vals) < 2:
            means.append(None)
            sds.append(None)
            continue
        mu = sum(vals) / len(vals)
        sd = (sum((x - mu) ** 2 for x in vals) / (len(vals) - 1)) ** 0.5
        means.append(mu)
        sds.append(sd if sd > 0 else None)

    def _z(vec: list[float | None]) -> list[float | None]:
        out: list[float | None] = []
        for i, x in enumerate(vec):
            mu, sd = means[i], sds[i]
            out.append(None if x is None or mu is None or sd is None else (float(x) - mu) / sd)
        return out

    return _z(today), [_z(v) for v in history]


def _find_similar_days_cosine(
    today_features: dict[str, float | None],
    review_date: date_type,
    top_n: int = 3,
    lookback_days: int = 30,
) -> list[dict[str, Any]]:
    """cosine similarity · 历史 N 天 top_n 最相似日(2026-05-18 治本 v2)

    走 daily_regime.analogies JSONB 真核 cached 历史 5 维度 vector
    今日 vector vs 历史每天 vector → cosine · 排序取 top_n

    历史 vector 空 / 早期(<7 天)→ 返 [](不阻塞 · 系统刚起步)
    """
    # 当天 5 维度向量
    today_vec = [
        today_features.get("up_pct"),
        today_features.get("capital_flow_main_net_yi"),
        today_features.get("limit_up_n"),
        today_features.get("lhb_net_amount_yi"),
        today_features.get("theme_concentration_score"),
    ]
    if all(v is None for v in today_vec):
        return []
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
            SELECT date, regime, confidence, reasons
            FROM daily_regime
            WHERE date < %(d)s AND date >= %(d)s::date - %(lookback)s::int
            ORDER BY date DESC
            """,
                {"d": review_date, "lookback": lookback_days},
            ) as cur,
        ):
            history_rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        logger.error(f"_find_similar_days_cosine · query failed · {type(e).__name__}: {e!s:.150}")
        return []

    history: list[tuple[dict[str, Any], list[float | None]]] = []
    for row in history_rows:
        rd = dict(row) if not isinstance(row, dict) else row
        reasons = rd.get("reasons") or []
        hist_features = _extract_5dim_from_reasons(reasons)
        history.append(
            (
                rd,
                [
                    hist_features.get("up_pct"),
                    hist_features.get("capital_flow_main_net_yi"),
                    hist_features.get("limit_up_n"),
                    hist_features.get("lhb_net_amount_yi"),
                    hist_features.get("theme_concentration_score"),
                ],
            )
        )
    # 五维量纲差几个数量级(主力净流入几百亿 vs 上涨占比 0~1),不标准化时余弦只看量纲最大的那一维
    z_today, z_hist = _zscore_vectors(today_vec, [v for _, v in history])
    candidates: list[tuple[float, dict[str, Any]]] = []
    for (rd, _vec), hist_vec in zip(history, z_hist, strict=True):
        sim = _cosine_similarity(z_today, hist_vec)
        if sim is None:
            continue
        candidates.append(
            (
                sim,
                {
                    "date": rd["date"].isoformat()
                    if hasattr(rd["date"], "isoformat")
                    else str(rd["date"]),
                    "regime": rd["regime"],
                    "confidence": rd["confidence"],
                    "similarity": round(sim, 4),
                },
            )
        )
    candidates.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in candidates[:top_n]]


def recompute_analogies(since: date_type, *, dry_run: bool = True) -> dict[str, Any]:
    """存量相似日按标准化后的距离重算(设计稿 2026-11-01 A14 · 显示标签,不进规则)· 只动 analogies 与那一行 reasons."""
    prefix = "历史相似 top 3:"
    with db_session() as conn:
        rows = conn.execute(
            "SELECT date, reasons, analogies FROM daily_regime WHERE date >= %s ORDER BY date",
            (since,),
        ).fetchall()
        out = {"rows": len(rows), "changed": 0, "same": 0, "no_vector": 0}
        for r in rows:
            features = _extract_5dim_from_reasons(r["reasons"] or [])
            if not features or all(v is None for v in features.values()):
                out["no_vector"] += 1
                continue
            new = _find_similar_days_cosine(features, r["date"], top_n=3, lookback_days=30)
            old_days = [a.get("date") for a in (r["analogies"] or [])]
            if old_days == [a["date"] for a in new]:
                out["same"] += 1
                continue
            out["changed"] += 1
            if dry_run:
                continue
            reasons = [
                x for x in (r["reasons"] or []) if not (isinstance(x, str) and x.startswith(prefix))
            ]
            if new:
                reasons.append(
                    prefix
                    + " · ".join(
                        f"{a['date']}({a['regime']} sim={a['similarity']:.2f})" for a in new
                    )
                )
            conn.execute(
                "UPDATE daily_regime SET analogies = %s, reasons = %s WHERE date = %s",
                (Jsonb(new), Jsonb(reasons), r["date"]),
            )
        conn.commit()
    return out


def _extract_5dim_from_reasons(reasons: Any) -> dict[str, float | None]:
    """从 daily_regime.reasons JSONB 反推 5 维度 vector(向后兼容 v1 reasons)

    v2 写时:reasons 含 dict {'5dim': {...}}(我们这次 ship 加)
    v1 历史:reasons 是 list of str · 5 维度全 None(cosine 跳)
    """
    if isinstance(reasons, list):
        for item in reasons:
            if isinstance(item, dict) and "5dim" in item:
                return item["5dim"]
    if isinstance(reasons, dict) and "5dim" in reasons:
        return reasons["5dim"]
    return {
        "up_pct": None,
        "capital_flow_main_net_yi": None,
        "limit_up_n": None,
        "lhb_net_amount_yi": None,
        "theme_concentration_score": None,
    }


def _find_latest_trade_date(today: date_type) -> date_type | None:
    """找最近一个有 daily_quotes 数据的交易日(today 之前)

    ⚠️ 2026-05-18 治本(用户钦定)· 防"日历 t-1 = 周末/节假日无数据"业务逻辑 bug
    替代旧 `today - timedelta(days=1)` 凭日历算 t-1 · 改走真有数据的最近交易日
    返 None · daily_quotes 表 today 之前无任何数据(空表 / PG 挂)

    用例:
    - 周一 6:00 调 → 返 上周五(日历 t-1=周日无数据)
    - 周三 6:00 调 → 返 周二(daily_quotes 周二 15:30 已 fetch)
    - PG 完全空 → 返 None · caller skip
    """
    sql = """
        SELECT MAX(trade_date) AS d
        FROM daily_quotes
        WHERE trade_date < %(today)s
    """
    try:
        with db_session() as conn, conn.execute(sql, {"today": today}) as cur:
            row = cur.fetchone()
            if row is None:
                return None
            d = row["d"] if isinstance(row, dict) else row[0]
            return d if d else None
    except Exception as e:  # noqa: BLE001
        logger.error(f"_find_latest_trade_date · query failed · {type(e).__name__}: {e!s:.150}")
        return None


def _compute_and_store_daily_regime(review_date: date_type) -> dict[str, object]:
    """算指定 review_date 的 regime(5 维度 + cosine 相似 top3)+ INSERT daily_regime(ON CONFLICT 幂等)。

    ⚠️ DEC-105(2026-06-01)· 抽取自 job_regime_check 核心 · 供两处复用:
      - cron job_regime_check(review_date = 最近交易日)
      - scripts/one_time/backfill_daily_regime.py(回填指定历史日 · 如 05-25/05-28)
    **不含** cron 专属的 DEC-079 missing-scan + 飞书 gap 告警(回填不该触发 gap 告警 ·
    那是外层 job_regime_check 职责)。返回 dict:无数据 → {reviewed:0, skipped_reason} ·
    INSERT 失败 → {reviewed, regime, pg_insert_failed:True} · 成功 → 含 regime_db/confidence 等。
    """
    rows = _read_today_board_rows(review_date)
    if not rows:
        logger.info(
            f"regime_check · review_date={review_date} · _read_today_board_rows 0 行 · "
            f"prev_close missing?"
        )
        return {"reviewed": 0, "skipped_reason": "no-daily-quotes"}

    up_count = sum(1 for r in rows if r["close"] > r["prev_close"])
    down_count = sum(1 for r in rows if r["close"] < r["prev_close"])
    flat_count = len(rows) - up_count - down_count

    regime_info = _compute_regime(up_count, down_count, flat_count)

    # ⚠️ 2026-05-18 治本 v2(用户钦定)· 5 维度 + cosine 历史相似 top 3
    features = _compute_5dim_regime_features(review_date)
    features["up_pct"] = regime_info["up_pct"]  # caller 已算 · 复用
    analogies = _find_similar_days_cosine(features, review_date, top_n=3, lookback_days=30)

    # 5 维度数据缺位检测(D8.5 数据缺位分级 · 缺多 → 降信心)
    missing_dims = sum(1 for v in features.values() if v is None)
    confidence_adj = regime_info["confidence"]
    if missing_dims >= 3:
        # 5 维度缺 3+ → 数据高度缺位 → 降信心到 max 3
        confidence_adj = min(confidence_adj, 3)
    elif missing_dims >= 2:
        # 缺 2 → 中度缺位 → 降信心 -2
        confidence_adj = max(1, confidence_adj - 2)

    reasons: list[Any] = [
        f"全 A {len(rows)} 股 · 涨 {up_count}({regime_info['up_pct'] * 100:.1f}%) "
        f"· 跌 {down_count}({regime_info['down_pct'] * 100:.1f}%) "
        f"· 平 {flat_count}({regime_info['flat_pct'] * 100:.1f}%)",
        f"阈值 bull > {REGIME_BULL_THRESHOLD * 100:.0f}% / bear < {REGIME_BEAR_THRESHOLD * 100:.0f}%",
        f"review_date={review_date}(MAX(trade_date) WHERE < today · 治本 v2)",
        # 5 维度 metadata · 历史 cosine 相似日反推用(_extract_5dim_from_reasons)
        {"5dim": features, "missing_dims": missing_dims},
    ]
    # 5 维度可视化文字 · LLM 消费时直接读
    dim_lines = []
    if features["capital_flow_main_net_yi"] is not None:
        dim_lines.append(f"主力净流入:{features['capital_flow_main_net_yi']:+.2f} 亿")
    if features["limit_up_n"] is not None:
        dim_lines.append(f"涨停 {int(features['limit_up_n'])} 家")
    if features["lhb_net_amount_yi"] is not None:
        dim_lines.append(f"LHB 净额:{features['lhb_net_amount_yi']:+.2f} 亿")
    if features["theme_concentration_score"] is not None:
        dim_lines.append(f"题材集中度(top5/全):{features['theme_concentration_score']:.2%}")
    if dim_lines:
        reasons.append("5 维度:" + " · ".join(dim_lines))
    if missing_dims > 0:
        reasons.append(
            f"⚠️ 5 维度缺 {missing_dims} (信心降至 {confidence_adj}/10)· D8.5 数据缺位分级"
        )
    if analogies:
        reasons.append(
            "历史相似 top 3:"
            + " · ".join(f"{a['date']}({a['regime']} sim={a['similarity']:.2f})" for a in analogies)
        )

    # ⚠️ 2026-05-18 顺手修(用户真测发现)· v1 3 档 regime → schema 6 档 mapping
    regime_db = _REGIME_V1_TO_DB_MAP.get(regime_info["regime"], "oscillation")

    sql_insert = """
        INSERT INTO daily_regime (date, regime, confidence, analogies, reasons, computed_at)
        VALUES (%(date)s, %(regime)s, %(conf)s, %(analogies)s, %(reasons)s, NOW())
        ON CONFLICT (date) DO UPDATE SET
            regime = EXCLUDED.regime, confidence = EXCLUDED.confidence,
            analogies = EXCLUDED.analogies, reasons = EXCLUDED.reasons, computed_at = NOW()
    """
    try:
        with db_session() as conn:
            conn.execute(
                sql_insert,
                {
                    "date": review_date,
                    "regime": regime_db,  # ⚠️ schema 6 档值 · 不是 v1 3 档
                    "conf": confidence_adj,
                    "analogies": Jsonb(analogies),
                    "reasons": Jsonb(reasons),
                },
            )
        logger.info(
            f"regime_check done v2 · date={review_date} regime={regime_info['regime']}→{regime_db} "
            f"confidence={confidence_adj} (raw={regime_info['confidence']}) "
            f"missing_dims={missing_dims} analogies={len(analogies)}"
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"regime_check · INSERT failed · {type(e).__name__}: {e!s:.150}")
        return {
            "reviewed": len(rows),
            "regime": regime_info["regime"],
            "pg_insert_failed": True,
        }

    return {
        "reviewed": len(rows),
        "regime": regime_info["regime"],  # v1 3 档(向后兼容 caller / 测试)
        "regime_db": regime_db,  # schema 6 档(真核 PG 写入值)
        "confidence": confidence_adj,
        "up_pct": regime_info["up_pct"],
        "missing_dims": missing_dims,
        "analogies_count": len(analogies),
    }


@scheduled_job(
    trigger="cron",
    operation="regime_check",
    trading_day_only=True,
    # DEC-218 D1(2026-09-04):晨间 0-LLM 整体后移(哨兵 07:30 起)· 06:00 → 06:55
    hour=6,
    minute=55,
    day_of_week="mon-fri",
)
def job_regime_check() -> dict[str, object]:
    """每日 06:55(DEC-218 D1)· regime 检查 · 算最近交易日 全 A up/down/flat 比例 → daily_regime 表

    ⚠️ 2026-05-18 治本(用户钦定)· review_date = _find_latest_trade_date(today)
    防 v1 凭"日历 t-1"算导致周一算周日 / 节假日无数据 → 永远 skip bug
    详见 docs/decisions/DEC-068-cowork-tasks-v4-redesign +用户session 2026-05-18

    ⚠️ DEC-105(2026-06-01)· compute+store 核心抽到 _compute_and_store_daily_regime(date 参 ·
    backfill 脚本共用)· 本函数 = cron 外层(最近交易日 resolve + DEC-079 missing 扫描+告警)。

    简化版 v1(2026-05-16):单维度 up_pct · bull/bear/sideways 三档
    v2 计划:4 维度(主力流入 / 涨停 / LHB / 估值)+ 历史相似日 top 3
    (原写 5 维含「北向」· 北向个股 2024-08-19 起交易所停披露 ⇒ 该维度不存在 · DEC-113 §U2.1)
    """
    today = today_cn()
    review_date = _find_latest_trade_date(today)
    if review_date is None:
        logger.info(f"regime_check · no daily_quotes any day before {today} · PG 空 / 真挂")
        return {"reviewed": 0, "skipped_reason": "no-trade-date"}

    result = _compute_and_store_daily_regime(review_date)
    # 无 daily_quotes / INSERT 失败 → 直接返回(不触发 DEC-079 missing 扫描 + 告警)
    if result.get("reviewed", 0) == 0 or result.get("pg_insert_failed"):
        return result

    # DEC-079 P1-2 治本(2026-05-23 marathon Phase C1)· missing date scan + alert(cron 专属)
    # A4 audit 真因:5/20 + 5/22 daily_regime 真核空 · 5/21 / 5/23 cron fire 时 daily_quotes 真核未入库
    # 治本:扫 last 7 trading days · missing 真核飞书 alert(用户手工 backfill)
    # 不自动 backfill(防 daily_quotes 真核缺时 infinite retry ·用户真核知 missing → 手工 fix 根因)
    missing_dates = _check_recent_regime_missing(today, lookback_days=7)
    if missing_dates:
        logger.warning(
            f"regime_check · missing_dates={missing_dates} · DEC-079 P1-2 治本 · "
            f"飞书 alert用户真核手工 backfill(回填上游 daily_quotes)"
        )
        # ⚠️ 2026-06-01 治本(P1 误导红卡 · 数据源全挂措辞)· 原调 alert_data_source_all_failed
        # 真因:该函数发 URGENT 红卡"数据源全挂 · Round 1 A1 触发 · 降级监控持仓 · 不接受新决策" —
        #   语义错:live 采集 / 实时数据正常,仅历史 daily_regime 行缺(回测 / 对照缺基线)·
        #   每交易日 06:00 吓用户。这跟 ifind_supplement.py:246 治本(数据源全挂误导红卡=纯骚扰)同款。
        # 治本:改调 alert_regime_history_gap · grey 非 urgent 卡 · 准确说"缺 N 天历史待回填" ·
        #   不影响当日实时决策 + 给真存在的回填命令(red line 9:仍 alert · 只是准确非 urgent)。
        # ⚠️ DEC-105 顺手:回填命令现已指真实存在的 scripts/one_time/backfill_daily_regime.py。
        try:
            from src.feishu.alerts import alert_regime_history_gap

            alert_regime_history_gap(missing_dates)
        except Exception as alert_e:  # noqa: BLE001
            logger.warning(f"regime_check · alert 真核 fail · {type(alert_e).__name__}: {alert_e}")

    result["missing_dates_count"] = len(missing_dates)
    result["missing_dates"] = [d.isoformat() for d in missing_dates]
    return result


def _check_recent_regime_missing(today: date_type, lookback_days: int = 7) -> list[date_type]:
    """DEC-079 P1-2 治本(2026-05-23)· 扫 last N trading days 真核 daily_regime missing list.

    Args:
        today: 当前日(cron fire 时 today_cn 真核)
        lookback_days: 回看 N 天(default 7 · 防 infinite scan)

    Returns:
        list[date] · 真核 missing 的 trading days(按时间升序)

    用途:
    - regime_check job 真核每日 6:00 fire 真核 INSERT review_date(D-1)后扫描
    - 飞书 alert用户真核手工 backfill 或 fix 根因(daily_quotes EOD 时序)
    """
    sql = """
        SELECT DISTINCT trade_date
        FROM daily_quotes
        WHERE trade_date >= %(start)s AND trade_date < %(end)s
        ORDER BY trade_date
    """
    # 🔴 2026-10-09(长假普查):「last N trading days」按交易日下沿(原 N 自然日 ⇒ 节后首日窗里没有交易日、缺行静默不报)
    from src.calendar.trade_calendar import lookback_floor

    start_date = lookback_floor(today, lookback_days)
    try:
        with (
            db_session() as conn,
            conn.execute(sql, {"start": start_date, "end": today}) as cur,
        ):
            trade_dates = [r["trade_date"] for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"_check_recent_regime_missing · daily_quotes query failed · "
            f"{type(e).__name__}: {e!s:.150}"
        )
        return []

    if not trade_dates:
        return []

    sql_regime = """
        SELECT date FROM daily_regime
        WHERE date >= %(start)s AND date < %(end)s
    """
    try:
        with (
            db_session() as conn,
            conn.execute(sql_regime, {"start": start_date, "end": today}) as cur,
        ):
            regime_dates = {r["date"] for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"_check_recent_regime_missing · daily_regime query failed · "
            f"{type(e).__name__}: {e!s:.150}"
        )
        return []

    missing = [d for d in trade_dates if d not in regime_dates]
    return missing


# ============================================================
# regime_context_build · P3 三源合一 regime feed precompute · DEC-091 · 2026-05-30
# ============================================================
#
# 拍板-1:regime 提前到 r4_early_scan 链头作前置上下文(evening GATE 1 保留终核)
# 三源(用户拍板:三源 · 两融延 P5):
#   breadth(战术·复用 regime_check 助手)+ four-box(战略·孤儿 regime_classifier 归宿·best-effort
#   akshare)+ 汇金 ETF 代理(沪深300 vs breadth 护盘背离)→ 攻防档 → regime_context 表
# r4_early_scan 03:30 链头读 query_regime_context(MCP)· 本 job 18:00 写(DEC-132 §19.4 从 16:30 改 ·
#   EOD daily_quotes 15:30 + tushare_supplement 17:00 齐后、lhb 19:50 前 · + 审计 I2-01 加 20:30 二次 rebuild)
#
# ⚠️ DEC-091 钦定(2026-05-30)· 触 DEC-085 哲学层(拍板-1)· 重大变更需用户当场拍板
# 不复活 20:30 r4_aggregate cron(违 DEC-085)· 不动 regime_check 06:00(防回归 DEC-068/079)
# 详见 docs/decisions/DEC-091-winrate-p3-regime-prepend-2026-05-30.md


def _gather_breadth(review_date: date_type) -> dict[str, Any] | None:
    """复用 regime_check 助手算 breadth(战术)· None = daily_quotes 缺"""
    rows = _read_today_board_rows(review_date)
    if not rows:
        return None
    up = sum(1 for r in rows if r["close"] > r["prev_close"])
    down = sum(1 for r in rows if r["close"] < r["prev_close"])
    flat = len(rows) - up - down
    info = _compute_regime(up, down, flat)
    return {
        "regime": info["regime"],
        "up_pct": info["up_pct"],
        "confidence": info["confidence"],
    }


def build_regime_context(review_date: date_type | None = None) -> dict[str, Any]:
    """三源合一 → regime_context 表(r4_early_scan 链头前置读)

    review_date 解析:默认 today(EOD daily_quotes 齐)· today 无数据(半日/节假日)→
    fallback 最近有数据交易日。三源各自缺位降级(D8.5 · 红线 9 不静默)。
    """
    today = today_cn()
    rd = review_date if review_date is not None else today
    breadth = _gather_breadth(rd)
    if breadth is None and review_date is None:
        fallback = _find_latest_trade_date(today)
        if fallback is not None and fallback != rd:
            # ⚠️ DEC-132 §19.4(2026-06-16)· 当日 breadth 未齐 → 退回 T-1(写 T-1 dated 行)·
            # 不再静默:cron 18:00 后正常不该触发;若触发 = EOD 数据延迟超 18:00 →
            # 当日真 regime 要晚间补齐才写,下游(lhb 19:50)可能读到 stale T-1。loud 告警便于排查。
            logger.warning(
                f"regime_context_build · 当日 {rd} breadth 未齐 → fallback T-1 {fallback}"
                f"(EOD 数据延迟?当日真 regime 待补齐 · 防 lhb 读 stale · 详 DEC-132 §19.4)"
            )
            rd = fallback
            breadth = _gather_breadth(rd)

    # 汇金代理 · 沪深300 当日涨跌 vs breadth 护盘背离
    national_team: dict[str, Any] | None = None
    if breadth is not None:
        idx_ret = get_trailing_1d_return_pct("000300", rd)
        sig = compute_national_team_signal(idx_ret, breadth["up_pct"])
        if sig is not None:
            national_team = {"signal": sig[0], "reason": sig[1]}
    # 🔴 DEC-261 D1(2026-10-02):国家队格优先读市场级博弈表(七只旗舰 ETF 份额 Δ × 净值 · 真申赎),
    #    代理只在表没有当日行时兜底;两者都印进 reason,读的人分得清是真申赎还是背离代理
    try:
        from src.db.game_state import latest_market_state

        mk = latest_market_state(rd)
        if (
            mk
            and str(mk.get("trade_date")) == rd.isoformat()
            and mk.get("nt_flow_yuan") is not None
        ):
            nt_yi = float(mk["nt_flow_yuan"]) / 1e8
            nt_sig = (
                "accumulate" if mk.get("nt_return") else ("neutral" if nt_yi >= 0 else "distribute")
            )
            national_team = {
                "signal": nt_sig,
                "reason": f"[国家队 ETF] 七只旗舰当日净申购 {nt_yi:+.1f} 亿 · 回归={bool(mk.get('nt_return'))}"
                + (f" · 代理:{national_team['reason']}" if national_team else ""),
            }
    except Exception as e:  # noqa: BLE001 · 市场级表读不到就用代理,如实 warning
        logger.warning(
            f"regime_context_build · 国家队格读 market_game_state 失败,退汇金代理 · {type(e).__name__}: {e!s:.100}"
        )

    # four-box · DEC-117 PG-first(tushare 新鲜宏观激活)+ akshare fallback(stale/越界/缺 → None)
    macro_pack = gather_macro_snapshot_pg(rd)  # DEC-230:akshare 宏观兜底删除 · 只读 PG
    macro_result = macro_pack[0] if macro_pack is not None else None

    # 两融 margin 信息性信号(P3-3 · DEC-124 margin_summary_daily 消费 · 不参与加权 composite)
    margin = gather_margin_signal_pg(rd)
    # 🔴 `#385`:源在场与有没有方向是两件事 —— 分开取(见 margin_source_present_pg docstring)
    margin_present = margin_source_present_pg(rd)

    blended = blend_regime_sources(
        breadth, macro_result, national_team, margin, margin_source_present=margin_present
    )

    # DEC-163 批 3 · 情绪五相信息性读入 reasons(**不进加权 terms** · 折加权=黄层需另拍板 ·
    # 同 margin P3-3 先例)· regime 18:00/20:30 槽晚于 sentiment 15:12/20:00 → 当日行已在
    # 🔴 DEC-212 §1.5 / DEC-210 E-5(2026-09-02):本处**一个字不撤** —— 它本来就只是
    #    信息性读入(不进加权)= E-5 保留的「显示与记录」。撤的只是尾注里那句
    #    「调制走信封/哨兵/兑现窗」,因为那三条调制已整套退役。
    try:
        from src.db.sentiment_phase import PHASE_CN, get_sentiment_phase

        phase_row = get_sentiment_phase(rd)
        if phase_row is not None:
            _ph = str(phase_row.get("phase") or "")
            blended["reasons"].append(
                f"[情绪五相·信息性] {PHASE_CN.get(_ph, _ph)}({_ph} · slot={phase_row.get('slot')})"
                f" · 涨停 {phase_row.get('limit_up_count')} · 高度 {phase_row.get('max_board_height')}"
                f" · **信息性显示标签**:不进加权,也不调仓位/窗口/腿型/兑现窗(总仓上限归环境档 · DEC-283 R1)"
                f"(DEC-212 §1.5 / DEC-210 E-5 · 2026-09-02 五相整套退成显示标签)"
            )
    except Exception as e:  # noqa: BLE001 · 信息性读入失败不阻塞 regime 主链
        logger.warning(f"regime_context_build · 情绪相位读入 skip · {type(e).__name__}: {e!s:.120}")

    wrote = True
    try:
        insert_regime_context(date=rd, **blended)
    except Exception as e:  # noqa: BLE001
        wrote = False
        logger.error(f"regime_context_build · INSERT failed · {type(e).__name__}: {e!s:.150}")

    logger.info(
        f"regime_context_build done · date={rd} stance={blended['composite_stance']} "
        f"offdef={blended['offensive_defensive']} conf={blended['composite_confidence']} "
        f"presence={blended['source_presence']} wrote={wrote}"
    )
    return {
        "date": rd.isoformat(),
        "composite_stance": blended["composite_stance"],
        "offensive_defensive": blended["offensive_defensive"],
        "composite_confidence": blended["composite_confidence"],
        "source_presence": blended["source_presence"],
        "wrote": wrote,
    }


@scheduled_job(
    trigger="cron",
    operation="regime_context_build",
    trading_day_only=True,
    hour=18,
    minute=0,
    day_of_week="mon-fri",
)
def job_regime_context_build() -> dict[str, object]:
    """每交易日 18:00 · 三源合一 regime feed(DEC-091 · 拍板-1 前置上下文)

    ⚠️ DEC-132 §19.4 排查(2026-06-16)· 从 16:30 改 18:00:原 16:30 在当日 EOD breadth
    数据齐(tushare_supplement 17:00 回填 daily_quotes)之前跑 → `build_regime_context`
    的 `_gather_breadth(today)` 返 None → 静默 fallback 到 T-1(写 T-1 dated 行)· 当日真实
    regime 要等晚间补齐(实证 06-12 T-0 行 20:43 才写)· 而 **lhb_eod_decode 19:50 已先读到
    T-1 stale regime**(实证 id4374 把 06-12 bull 误当 06-11 risk_off)。改 18:00 = 在
    tushare EOD(17:00)后、lhb(19:50)前,当日 T-0 regime 齐且早于所有消费者。
    EOD daily_quotes(15:30)+ tushare_supplement(17:00)齐后跑 · 写 regime_context 表 ·
    同日 lhb_eod_decode(19:50)+ 次晨 r4_early_scan(03:30)链头读 query_regime_context。
    """
    return build_regime_context()


@scheduled_job(
    trigger="cron",
    operation="regime_context_rebuild_evening",
    trading_day_only=True,
    # ⚠️ DEC-171 批1⑤(2026-08-01)· 20:30→19:56 前移(preflight_I §3.2 无条件项:原 20:30
    # 与研究会同刻 · 证据包 20:08 只能读到 18:00 版=时序倒挂;19:56 在 19:54 市场博弈国家队格之后(真依赖 · 原理由「tushare 晚间轮 19:40」已过期)
    # 、包 20:08 之前 · 极端轮慢时 build 内部照常 loud fallback)
    hour=19,
    minute=56,
    day_of_week="mon-fri",
)
def job_regime_context_rebuild_evening() -> dict[str, object]:
    """⚠️ I2-01 修(2026-06-16 审计)· 每交易日 20:30 · regime 晚间二次 rebuild(补 18:00 fallback 缺的当日行)

    审计 I2-01 坐实:18:00 主 build 若 EOD breadth 未齐(数据延迟过 18:00)→ fallback 写 **T-1**
    dated 行,**当日 T-0 行永不补**(原无晚间 rebuild)→ regime_context 整行缺失(实证 06-01/06-05
    两交易日缺行)→ winrate_strata 第10维 regime 分层污染(决策回填错 regime 桶 · 157 行灌入 risk_off)
    + 次晨 r4_early_scan 链头读缺行。审计病根③ 时序竞态(18:00 单 cron 无补偿点)。
    治本:20:30(EOD daily_quotes 15:30 + tushare_supplement 17:00 + 任何晚间补齐均已齐后)二次 build·
    insert_regime_context ON CONFLICT (date) DO UPDATE 幂等(18:00 已写则刷新当日真值 · 缺则补)· 零成本兜底。
    极端延迟(20:30 仍未齐)→ build 内部照常 loud fallback T-1 + warning(诚实降级 · 红线9)。
    重大变更需用户当场拍板 · 详见 docs/FULL_SYSTEM_AUDIT_2026-06-16_REPORT.md(I2-01)
    """
    return build_regime_context()


@scheduled_job(
    trigger="cron",
    operation="refresh_stock_names",
    trading_day_only=True,
    hour=17,
    minute=30,
    day_of_week="mon-fri",
)
def job_refresh_stock_names() -> dict[str, object]:
    """⚠️ D-02 修(2026-06-16 审计)· 每交易日 17:30 · 刷新 stocks.name(治闸门12 ST/改名漂移误拒)

    审计 D-02 坐实:stocks.name 无每日刷新(真查 5213 只 updated_at 全 = 周ETL seed 日 · stocks.upsert
    零生产调用)→ *ST 戴帽/摘帽 / 重组改名后 stale → record_decision 闸门12 exact `input.stock_name !=
    stocks.name` 误拒合法决策(LLM 传 live 真名 vs stale stocks.name)→ 该标的三轨决策全失败 + lineage 断。
    治本:每日 EOD 拉全 A 股 basic(DEC-230 · iFinD 单源 `IfindAdapter.fetch_stock_basic`)·
    bulk UPDATE 有变的 name(IS DISTINCT FROM · 不碰 industry/mcap)。
    配套 record_decision 闸门12 ST 前缀归一容差(当日戴帽未及刷新也不误拒)。
    重大变更需用户当场拍板 · 详见 docs/FULL_SYSTEM_AUDIT_2026-06-16_REPORT.md(D-02)
    """
    from src.db import stocks as stocks_db
    from src.fetch.ifind_adapter import get_ifind
    from src.fetch.ifind_http import IfindError
    from src.fetch.ifind_token_monitor import is_basic_pool_exhausted

    # DEC-230 · iFinD 单源(全A成份 p03291 + 上市 / 退市日)· 返空即故障(全市场 ~5,560 只)
    try:
        rows = get_ifind().fetch_stock_basic()
    except IfindError as exc:
        # 2026-09-25 job 全量审计 §4:基础池周配额烧穿(-4301 / -4318)时这里 raise ⇒ `job_fail:refresh_stock_names`
        # 每日一条、3 日窗 ≥2 个自然日即升即时 —— 与 token monitor 的 `ifind_dp_quota_exhausted`(urgent · 节流)
        # 是同一件事的第二张卡。烧穿是服务器侧事实、周一 00:00 自愈;名字一周不刷的后果被闸门 12 的
        # ST / N / XD 前缀容差接住 ⇒ 按**合法 skip** 记(`skipped_reason` 不带 error / failed 标记 · registry 不算软失败),
        # 其它 iFinD 错照旧 raise —— 那才是本 job 自己的病。
        err_text = " · ".join(
            str(x)
            for x in (exc, getattr(exc, "root_cause", None), getattr(exc, "errorcode", None))
            if x
        )
        if is_basic_pool_exhausted(err_text):
            logger.warning(
                f"refresh_stock_names · 基础池周配额耗尽 · 本日跳过(周一 00:00 自愈)· {err_text[:200]}"
            )
            return {
                "fetched": 0,
                "name_changed": 0,
                "skipped_reason": "basic_pool_exhausted",
                "detail": err_text[:200],
            }
        raise
    if not rows:
        return {"fetched": 0, "error": "iFinD 全A成份返空(全市场 ~5,560 只 · 空只可能是故障)"}
    pairs = [(str(r["code"]), str(r["name"])) for r in rows if r.get("code") and r.get("name")]
    # refresh_names_bulk 带 @transactional 装饰器(自动注入 conn + commit)· 调用方只传 pairs
    changed = stocks_db.refresh_names_bulk(pairs)
    logger.info(f"refresh_stock_names done · fetched={len(rows)} name_changed={changed}")
    return {"fetched": len(rows), "name_changed": changed}


@scheduled_job(
    trigger="cron",
    operation="refresh_stock_names_preopen",
    trading_day_only=True,
    hour=9,
    minute=5,
    day_of_week="mon-fri",
)
# rule:redflag.hard_no_bet
def job_refresh_stock_names_preopen() -> dict[str, object]:
    """每交易日 09:05 · 开盘前再刷一拍 `stocks.name`(只取简称)· 摘帽 / 戴帽 / 更名在复牌当天才改名.

    收盘后 17:30 那拍(`job_refresh_stock_names`)刷到的是当天的名;第二天复牌改名的票,到开盘时库里还是旧名 ⇒
    红旗退市 / ST 那一面(`redflag_gate` 按当前简称现判)、涨跌幅档(主板 ST 5%)、闸门 12 的名字核对当天上午都按旧状态判:
    摘帽当天照拦(三天真数据重放第 5 条 · 002872 11-24 撤销其他风险警示复牌 · 09:30 封板)· **戴帽当天不拦**。
    只调专题报表取简称(`IfindAdapter.fetch_stock_names`),不取上市 / 退市日 —— 那两列 17:30 那拍照旧。
    基础池周配额烧穿 ⇒ 合法 skip(与 17:30 那拍同一口径);返空 ⇒ 报错(全市场 ~5,560 只 · 空只可能是故障)。
    分不开的:数据商 09:05 还没换成新简称 ⇒ 这一拍 `name_changed=0`,当天上午照旧名判,17:30 那拍之后才对。
    """
    from src.db import stocks as stocks_db
    from src.fetch.ifind_adapter import get_ifind
    from src.fetch.ifind_http import IfindError
    from src.fetch.ifind_token_monitor import is_basic_pool_exhausted

    try:
        pairs = get_ifind().fetch_stock_names()
    except IfindError as exc:
        err_text = " · ".join(
            str(x)
            for x in (exc, getattr(exc, "root_cause", None), getattr(exc, "errorcode", None))
            if x
        )
        if is_basic_pool_exhausted(err_text):
            logger.warning(
                f"refresh_stock_names_preopen · 基础池周配额耗尽 · 本拍跳过 · {err_text[:200]}"
            )
            return {
                "fetched": 0,
                "name_changed": 0,
                "skipped_reason": "basic_pool_exhausted",
                "detail": err_text[:200],
            }
        raise
    if not pairs:
        return {"fetched": 0, "error": "iFinD 全A成份返空(全市场 ~5,560 只 · 空只可能是故障)"}
    changed = stocks_db.refresh_names_bulk(pairs)
    logger.info(f"refresh_stock_names_preopen done · fetched={len(pairs)} name_changed={changed}")
    return {"fetched": len(pairs), "name_changed": changed}


EXPECTED_FETCH_COUNTS_AT_1830: dict[str, int] = {
    # 时点 + 公式 → expected 次数(均 < 18:30 · 报表 fire 时确已到点)
    # ⚠️ 2026-08-21 校准(运维日报副产品排查):11 是纸面值 —— DEC-161 G5(07-11)已钦定
    #    本 job = best-effort(单轮真耗 ~97-130s > 60s cron 间隔 ⇒ max_instances=1 吞掉约半数
    #    fire · 物理上限 5)「设计 11 采样点实跑 4-6 个」,关键帧拆去 0925 独立 job;
    #    本表当时漏改 ⇒ 18:30 报表连日恒 fail(0.36-0.45)= DEC-122 INFRA-4 同款狼来了。
    #    live 真值带 4-5(08-11~21 九个交易日实测)⇒ 取下界 4:4-5 皆 ok · ≤3 才响。
    # ⚠️ 2026-08-21 补(同批):G5 拆分后关键帧 job 一直不在本表 ⇒ 它坏了 18:30 报表看不见
    #    (9:25 定板 = 撤单率最关键一笔 · 比采样更该被盯)· live 恒 1(08-11~21 九个交易日)
    # ⚠️ DEC-122 批2-1(2026-06-10)· 60→48:时段 guard 真值(live 实测 06-04~06-09 恒 46-48 ·
    #    旧 60 按"9-14 每 5min"纸面算 · 没扣 guard 边界 → 每天恒 partial = 狼来了噪声 INFRA-4)
    # DEC-218 ⑧-3(2026-09-05)· fetch_holdings_5min 退役 → intraday_readings_job 接位:
    #    窗口 09:35-11:30(24 fire)+ 13:00-14:55(24 fire)= 48 · 入口窗口守卫 · ⚠️ 首个交易日核真值再校
    # DEC-303 S2(2026-10-23):开盘加 09:31 / 09:33 两轮(`job_intraday_readings_open` · 同一个写方同一 task_id)⇒ 48 + 2 = 50
    "intraday_readings_job": 50,
    # DEC-283 第二档 S0(2026-10-12):读数 job 第 ③e 步每轮一行 `intraday_analysis(task_id='s0_readings_5min')` ⇒ 与读数 job 同数(DEC-303 S2 起 50)
    "s0_readings_5min": 50,
    # DEC-283 第二档 S4(2026-10-12):战术事件每轮一行 summary(另有事件行 · 只按 ≥ 下界判)· 09:27~11:32 + 13:02~14:57 每 5 分钟
    "tactic_events": 48,
    # §2.D(2026-08-21)· 66→48:cron 9-14 → 9-11,13-14(砍午休 12 点档)+ 入口断言拦
    # 11:32-11:57 的 6 fire · 纸面 = 5h×12 − 开盘前 6(9:02-9:27 无 snapshot 不写)− 午休断言 6
    "fetch_anomaly_5min": 48,  # 9-11,13-14 · 2-57/5 stagger · 午休 guard(§2.C)
    # §2.D(2026-08-21)· 26→23:cron 9-15 → 9-14(24 fire)+ 15:05 终版 1(task_id 同)·
    # 空池不写扣开盘前 ~2 → 纸面 23 · ⚠️ 改排后首个交易日核真值再校(DEC-122 批2-1 同款纪律)
    "fetch_limit_up_15min": 23,
    # 🔴 2026-09-25 job 全面审计:`fetch_endgame_5min`(13)与 `board_ratio_calc`(1)两条期望随 job 停用一并移除
    #    —— 留着会让 18:30 健康报告每天报两条「fail」(期望 >0 · 实际 0)。恢复 job 时把两行加回。
    "fetch_daily_quotes_eod": 1,  # 15:30
    "fetch_large_orders_eod": 1,  # 16:30
}




def _build_freshness_specs() -> list[dict[str, Any]]:
    """构建表级新鲜度断言清单 · 返 [{table, date_col, max_lag_td, sparse, note}]

    max_lag_td 语义(18:30 报表时点 · trading_day_only 保证 today 是交易日):
    - 0 = 当日批已跑(17:00 槽 / 15:30-16:30 主链)→ max(date) 必须 = today
    - 1 = 当日批 18:30 后才跑(tushare evening 19:40 / akshare LHB 19:00)→ 允许上一交易日
    - 7 + sparse=True = 稀疏事件表(公告驱动 · 静默期合法)→ 7 个交易日无新行才报(非 urgent)
    """
    specs: list[dict[str, Any]] = []
    # A · tushare yaml 驱动(DEC-117 框架 · 新表自动纳入)
    try:
        from src.fetch.tushare_supplement import _load_config as _ts_load_config

        seen: set[str] = set()
        for _name, tcfg in (_ts_load_config().get("tables") or {}).items():
            tcfg = tcfg or {}
            target = tcfg.get("target_table")
            dcol = tcfg.get("date_column")
            mode = tcfg.get("call_mode", "full_market_by_date")
            if not target or not dcol or target in seen:
                continue
            if tcfg.get("emergency_only"):
                # DEC-230(2026-09-17)· 该表 iFinD 单写,tushare 条目仅用于手动应急 ⇒ 断言按 iFinD 写方时点
                # 在下方 C 段显式写(否则 note 会说「tushare 17:00 批」,读日报的人去查错写方)
                continue
            if tcfg.get("retired"):
                # ⚠️ DEC-152(2026-06-24)· retired=true 的 tushare 表已停取(失权/退役)·
                # 不由退役 tushare 条目派生新鲜度监控(治 FOR-C 段A/段D 矛盾 + 孤儿镜像噪声:
                # hot_rank_ths/dc + hm_detail + block_trade_ts[ifind_block_trade_history 孤儿]退役 ·
                # 仍在供血的 hot_rank_daily/hot_money_detail 改由下方 C 段 iFinD 时点显式监控)
                continue
            if str(tcfg.get("eod_slot", "17")) == "none":
                continue
            if mode in ("full_static", "full_market_by_period", "monthly", "by_stock_pool"):
                continue  # 静态名录/季度/月度/股池循环表(DEC-124/125)不做日级断言(allow_empty 自管)
            seen.add(target)
            if "freshness_lag_td" in tcfg:
                # ⚠️ DEC-160(2026-07-05 · 审计 P5-① 真因治本)· yaml 显式覆写允许滞后:
                # 上游 T+1 发布节奏表(如 kpl_concept_cons 开盘啦 · kpl_list 同源 · DEC-159 §4
                # 证伪同款)在默认槽推导下恒 stale 非稀疏 → daily_fetch_health 天天 urgent 狼来了。
                # 覆写只改断言不挪取数槽(挪槽连带改供血时点 · 副作用大)· 非稀疏语义保留
                # (真断供 >lag 天仍 urgent)· 重大变更需用户当场拍板 · 详 DEC-160
                specs.append(
                    {
                        "table": target,
                        "date_col": dcol,
                        "max_lag_td": int(tcfg["freshness_lag_td"]),
                        "sparse": bool(tcfg.get("allow_empty", False)),
                        # 晚间槽 / 两槽表的覆写多半只是「18:30 时今晚这批还没跑」(yaml 注释:17:00 返 0 · 19:40 全补齐)
                        "evening": str(tcfg.get("eod_slot")) in ("evening", "both"),
                        "note": f"yaml freshness_lag_td={tcfg['freshness_lag_td']} 显式覆写(上游发布节奏 · DEC-160)",
                    }
                )
            elif tcfg.get("allow_empty"):
                spec = {
                    "table": target,
                    "date_col": dcol,
                    "max_lag_td": 7,
                    "sparse": True,
                    "note": "tushare 稀疏事件表(lookback 自愈 · 7 交易日全空才报 · 报前回源核)",
                }
                if (
                    mode == "full_market_by_date"
                    and tcfg.get("tushare_api")
                    and tcfg.get("date_param")
                ):
                    spec["probe"] = {"api": tcfg["tushare_api"], "date_param": tcfg["date_param"]}
                specs.append(spec)
            elif tcfg.get("eod_slot") == "evening":
                specs.append(
                    {
                        "table": target,
                        "date_col": dcol,
                        "max_lag_td": 1,
                        "sparse": False,
                        "evening": True,
                        "note": "tushare 晚间批 19:40(18:30 报表时今晚未跑 · 允许滞后 1 交易日)",
                    }
                )
            else:
                specs.append(
                    {
                        "table": target,
                        "date_col": dcol,
                        "max_lag_td": 0,
                        "sparse": False,
                        "note": "tushare 17:00 批",
                    }
                )
    except Exception as e:  # noqa: BLE001 · yaml 读失败不阻塞其余断言
        logger.error(f"freshness specs · tushare yaml load fail · {type(e).__name__}: {e!s:.120}")
    # B · OSINT 2 链(DEC-121 · 公告/调研驱动 · 活跃度天然波动 → 3 交易日阈值)
    specs.append(
        {
            "table": "investor_qa",
            "date_col": "question_time",
            "max_lag_td": 3,
            "sparse": True,
            "note": "OSINT 互动易(22:30 EOD · candidate∪holdings 范围)",
        }
    )
    specs.append(
        {
            "table": "institution_survey",
            "date_col": "survey_date",
            "max_lag_td": 3,
            "sparse": True,
            "note": "OSINT 机构调研(晚披露 lookback 优雅降级)",
        }
    )
    # C · 核心主链表(alpha/regime 链 · 18:30 时当日批已跑完)
    specs.extend(
        [
            {
                "table": "daily_quotes",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "iFinD 收盘写方 15:30(DEC-230 D1)",
            },
            {
                "table": "daily_basic_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "iFinD 收盘写方 15:30(DEC-230 D1 · tushare 条目仅应急)",
            },
            {
                "table": "stk_limit_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "iFinD 收盘写方 15:30(DEC-230 D1 · tushare 条目仅应急)",
            },
            {
                "table": "lhb_list",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "龙虎榜个股 · tushare top_list 19:00 + 21:05 复取(2026-11-06 起 · 18:30 未跑 · 允许滞后 1 交易日)",
            },
            {
                "table": "ths_concept_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "同花顺板块指数日 K · iFinD 17:10(DEC-230 D3)",
            },
            {
                "table": "sw_industry_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "申万行业日线 + 估值成分求和 · iFinD 17:25(DEC-230 D3-B)",
            },
            {
                "table": "index_valuation_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "宽基指数估值成分求和 + 换手 · iFinD 17:25(DEC-230 D3-C)",
            },
            {
                "table": "benchmark_quotes",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "alpha 基准 15:40",
            },
            {
                "table": "regime_context",
                "date_col": "date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "regime 三源合一 18:00(DEC-132 §19.4 从 16:30 改)+ 20:30 二次 rebuild(审计 I2-01)",
            },
            {
                "table": "actions",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "龙虎榜席位归因 · 由 tushare top_inst 单日榜席位派生 19:00 + 21:05(2026-11-06 起 · 18:30 未跑 · 允许滞后 1 交易日)",
            },
            {
                # 通用映射器里 tushare `lhb_inst` 条目仍是 retired(写方是专用模块 `tushare_lhb` · 原因合并 / side 映射通用映射器做不了)
                # ⇒ A 段不派生它的断言,这里显式补上
                "table": "lhb_inst",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "龙虎榜营业部席位 · tushare top_inst 19:00 + 21:05 复取(2026-11-06 起 · 18:30 未跑 · 允许滞后 1 交易日)",
            },
            # DEC-152(2026-06-24)· iFinD 同花顺同口径替代 tushare 失权三接口后的显式监控
            # (上方 A 段已 skip retired tushare 条目 · 这两张服务表改由 iFinD job 供血)
            {
                "table": "hot_rank_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "iFinD 同花顺人气榜 17:15(治 tushare ths_hot/dc_hot 失权 · DEC-152)",
            },
            {
                # 2026-10-14 · DEC-287 F-3 · W2-5:东财人气榜另表(与迁移 0307 同批 · 表缺时这条会天天报 UndefinedTable,故迁移前不加)
                "table": "hot_rank_em_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "东财人气榜 17:16 盘后时点榜(DEC-287 F-3 · W2-5 · 与同花顺名次不互换)",
            },
            {
                "table": "hot_money_detail",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "iFinD 同花顺游资派系 19:40(18:30 未跑 · 治 tushare hm_detail 失权 · DEC-152)",
            },
        ]
    )
    specs.extend(
        [
            # DEC-230 D2(2026-09-17)· 资金流三层 iFinD 单写 19:30(p02026 全市场 19:30 才齐)⇒ 18:30 报表允许滞后 1;
            # 当日缺口由 `fetch_ifind_capflow` 自己的软失败告警(秒级)接住,本段只兜「连着两天没写」
            {
                "table": "ifind_individual_capital_flow_daily",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "个股资金流 · iFinD p02026 19:30(DEC-230 D2)",
            },
            {
                "table": "market_capital_flow_daily",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "大盘资金流 · iFinD 全 A 求和 19:30(DEC-230 D2)",
            },
            {
                "table": "industry_flow_history",
                "date_col": "snapshot_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "行业资金流 · iFinD 成分求和 19:30(DEC-230 D2)",
            },
            {
                "table": "concept_flow_history",
                "date_col": "snapshot_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "概念资金流 · iFinD 成分求和 19:30(DEC-230 D2)",
            },
            {
                "table": "block_trade_daily_summary",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "iFinD p02317 16:30 + 20:00 复核(DEC-230 · 16:30 当日未出为合法跳过 ⇒ 18:30 报表允许滞后 1)",
            },
            {
                "table": "block_trade_history",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "iFinD p02152 16:30 + 20:00 复核(DEC-230 · 同上)· 06:30 回补上一交易日",
            },
            {
                "table": "southbound_flow_daily",
                "date_col": "snapshot_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "akshare 16:35 EOD · hsgt T+1 披露",
            },
            {
                "table": "insider_trades_history",
                "date_col": "announce_date",
                "max_lag_td": 3,
                "sparse": True,
                "note": "akshare 17:40 EOD · 公告晚间披露次日补 · 长假后天然稀疏",
            },
            {
                "table": "ah_premium_daily",
                "date_col": "snapshot_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "iFinD 问财 AH 溢价 17:00(DEC-230 · 全部两地上市对)",
            },
            {
                "table": "margin_detail_daily",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "两融逐只 · iFinD 问财 T+1 · 09:20 / 19:40 补缺(DEC-230 D7)",
            },
            # 🔴 2026-11-06 筹码换源(用户11-06 拍板):iFinD 问财 `chip_distribution_daily` 18:40 / 21:40 两班停用,
            #    筹码表 = tushare `chip_cost_tushare_daily`(yaml evening 槽 · 上方 A 段由 yaml 自动派生「晚间批 19:40 · 允许滞后 1」)
            {
                "table": "margin_summary_daily",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "两融交易所汇总 = iFinD 逐只求和(与逐只同一次写入 · DEC-230 D7)",
            },
            {
                "table": "share_pledge_history",
                "date_col": "snapshot_date",
                "max_lag_td": 7,
                "sparse": True,
                "note": "周六 20:00 weekly snapshot",
            },
            {
                "table": "ifind_small_cap_ranking_daily",
                "date_col": "snapshot_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "小盘榜工具的读表 · iFinD slot1 16:00(基础池)· 主表 small_cap_ranking_daily 零读方、新浪写方随 DEC-230 删",
            },
            {
                "table": "etf_fund_daily",
                "date_col": "snapshot_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "场内 ETF 净值 / 规模 · iFinD 问财 19:50 / 08:40(DEC-230 · 份额当晚未出 ⇒ 允许滞后 1)",
            },
            {
                "table": "etf_quote_daily",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                # 🔴 **9 个读方,零监控** —— 于是这些能长期无人发现:
                #    ① 全表只有 4 只 ETF(159919/510050/510300/510500);
                #    ② `evidence_pack._NT_ETF_CODES` 与 `t_plan_job._nt_context` 都要
                #       **512100(中证1000ETF)而没有任何人抓它** ⇒ 宽基「50/300/500/1000」
                #       四档里 1000 那一档从上线起就是空的,两处长期返「nt:fd_share 无数据」;
                #    ③ `fd_share` 在那 4 只里也只有 69~82/724 行有值,而
                #       `chip_persona.etf_share_flow_pct` 要的是**近 5 日**份额净变化
                #       ⇒ DEC-177 为治「第五主体方向盲」而加的那一维,结构上一直饿着。
                #    ①②已于同批修(码表收单一真相 + 补 512100),③ 待 iFinD 规模÷净值接上。
                "note": "19:45 iFinD ths_hq 行情 + 规模÷净值份额(DEC-230)· 9 读方 · 2026-08-30 首次纳入监控",
            },
            {
                "table": "limit_list_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "涨跌停池 · iFinD 问财 16:05(DEC-230 D4)",
            },
            {
                # DEC-230 D4:天梯与涨停池同一个 job 同批写(交易日必有涨停 ⇒ 必有天梯行)⇒ 不再是稀疏表
                "table": "limit_cpt_daily",
                "date_col": "trade_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "板块连板天梯 · iFinD 涨停池 × 同花顺概念聚合 16:05(DEC-230 D4)",
            },
            {
                "table": "index_futures_basis_daily",
                # 🔴 2026-09-09 订正:原写 `snapshot_date`,而该表的日期列叫 **`trade_date`**
                #   ⇒ `SELECT max(snapshot_date) …` 每天抛 UndefinedColumn、被 except 兜住,
                #   于是这张**一直在正常更新**的表(现查 1,632 行 · max 2026-09-08)自
                #   2026-08-30 纳入监控起,天天被 18:30 卡印成「max=None · 非稀疏 · **真断供**」。
                #   全 60 条判据里只有这一条列名对不上(已逐条比对 information_schema)。
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                # ⚠️ 与 #254「期货封存」无关:股指期货 IF/IH/IC/IM **已开放**(DEC-110),
                #    基差信号本就允许读;封存的是商品期货那条链。
                "note": "16:10 期指近月基差 · 2026-08-30 首次纳入监控",
            },
            {
                "table": "futures_basis_daily",
                "date_col": "snapshot_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "06:30 backfill T-1",
            },
            {
                "table": "futures_daily_archive",
                "date_col": "trade_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "EOD 17:10 增量(2026-06-11 新建 job · 此前 backfill-only 冻结 05-15)",
            },
            # 🔴 DEC-287 G-2 / D.12 M4(2026-10-14):futures_quotes_archive / futures_news_archive 的写方 job 已停(商品随封存链)
            #    ⇒ 表冻结是设计不是断更 · 不再进新鲜度期望(否则 18:30 永久假红)· 回滚 = job enabled=True 并恢复这两条 spec
        ]
    )
    specs.extend(
        [
            {
                "table": "decision_winrate_strata",
                "date_col": "score_date",
                "max_lag_td": 0,
                "sparse": False,
                "note": "winrate_strata 16:15 EOD(分层胜率证伪仪器)",
            },
            {
                "table": "early_footprint_scores",
                "date_col": "score_date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "early_footprint 22:00(18:30 报表时今日未跑 · 允许滞后 1 交易日)",
            },
            # 🪦 W5j(2026-11-23):`recommendation_outcomes` 写方(outcome_review 买入推荐记分)已删 ⇒ 表冻结是设计不是断更,
            #    不再进新鲜度期望(否则 7 个交易日后永久假红 · 同上 DEC-287 G-2 期货 archive 两表的处置)
            {
                "table": "daily_regime",
                "date_col": "date",
                "max_lag_td": 1,
                "sparse": False,
                "note": "regime precompute(保守 lag 1 防时点误报)",
            },
        ]
    )
    return specs


CRITICAL_COLUMN_MIN_FILL = 0.9

#: 关键列当日非空率的判据面 —— `{表: {列: 为什么它缺了要命}}`
#
# 🔴 **它治的病:行在、值空、零告警**(2026-09-09 一天之内第三次同型)
#
# 前两次:① iFinD 资金流主源被 tushare 整片覆盖(`DEC-221`);② 池表 em+ths 双挂整日 0 行。
# 第三次就是下面第一行 —— **`daily_quotes.adj_factor` 2026-09-08 整日 5,552 行全 NULL**
# (根因:17:00 那班 `tushare_supplement_eod` 被我们自己 17:19 的重启杀在半路,
#  它没返回过 ⇒ registry 的软失败检测只看返回值,结构上看不见它)。
# 后果不是「少一列」:视图 `daily_quotes_qfq` 的 `qfq_ratio` 随之 NULL ⇒ **复权四列整列变 NULL**
# ⇒ `breakout_quality` 判不出资格返 `unknown`,而 `unknown` **不触发降级**
# ⇒ 09-09 一条 **executable / 12% 仓位**的买腿(600150 #1947)带着未核资格进执行窗。
#
# 🔴 **这一条早就有判据,而判据本身是坏的** —— `SYSTEM_SELF_CHECKS` 里「复权覆盖率」写的是
#    `NULL 占比 / 365 天窗 < 1%`。现查:整日 5,552 行全缺时它算出 **0.419% ⇒ 仍然全绿**。
#    而且它的备注写着「**建议挂 `issue_verify` 日跑**」—— 一句建议,从没挂上。
#    ⇒ 两处都改:**判据从「年窗平均」改成「当日」**(一天全缺 = 0% 必红),
#      **载体从散文改成这里**(随 18:30 日报每交易日真跑)。
#    🔑 教训不是「那条判据写低了」,是**「近 N 天平均」这种问法结构上答不了「今天怎么样」**。
#
# ⚠️ **不放 `daily_basic_daily.pe_ttm`**:它的非空率基线随来源变了 —— tushare 时代亏损股存空(非空约 71%),
#    DEC-230 D1 起 iFinD 对亏损股给负值(非空接近全量)。历史段按 iFinD 重取之前两段基线不同,
#    拿任何一条固定线去卡它都会在某一段假红(铁律 38④);要监控它先等历史统一,再给它自己的基线。
CRITICAL_COLUMN_FILL: dict[str, dict[str, str]] = {
    "daily_quotes": {
        "adj_factor": (
            "复权因子 · 缺 ⇒ 视图 `daily_quotes_qfq` 复权四列整列 NULL ⇒ "
            "九处跨日比价读方(位阶/MA/ATR/振幅/涨跌面…)静默退 NULL 而不报错;"
            "`breakout_quality` 返 unknown 而 unknown **不触发降级** ⇒ 未核资格的腿进执行窗"
        ),
        "close": "收盘价 · 全系统价格底表,缺 ⇒ 一切跨日量算不出",
    },
    "ifind_individual_capital_flow_daily": {
        "super_large_net_inflow": (
            "权威主力口径 = 超大 + 大(`src.core.capital_flow`)· "
            "缺档就缺不许退回源值 ⇒ 这一列空 = 该票当日没有主力读数"
        ),
    },
}


def _check_critical_column_nulls() -> list[dict[str, Any]]:
    """关键列的**当日**非空率(不是年窗平均)→ 返抬旗列表(空 = 都填满了)。

    判据面与理由见 `CRITICAL_COLUMN_FILL` 头注。
    ⚠️ 只看**该表最新那一天**:这道判据答的是「今天这一列填上了没有」,
    历史空洞归回补不归监控 —— 混在一起会让它在回补完成前一直红。
    ⚠️ 当日行数太少(<100)不判:新表/刚上线不是失效(与主源占比段同纪律)。
    """
    findings: list[dict[str, Any]] = []
    for table, cols in sorted(CRITICAL_COLUMN_FILL.items()):
        for col, why in sorted(cols.items()):
            try:
                with db_session() as conn:
                    row = conn.execute(
                        f"""
                        WITH latest AS (SELECT max(trade_date) AS d FROM {table})
                        SELECT latest.d AS d, count(*) AS n, count({col}) AS nn
                        FROM {table}, latest WHERE trade_date = latest.d
                        GROUP BY latest.d
                        """  # noqa: S608 · 表名列名为本模块常量,非用户输入
                    ).fetchone()
            except Exception as e:  # noqa: BLE001 · 查询失败按抬旗报(保守)
                findings.append({"table": table, "column": col, "note": f"查询失败 {e!s:.80}"})
                continue
            if not row or int(row["n"] or 0) < 100:
                continue
            n, nn = int(row["n"]), int(row["nn"] or 0)
            fill = nn / n
            if fill < CRITICAL_COLUMN_MIN_FILL:
                findings.append(
                    {
                        "table": table,
                        "column": col,
                        "date": str(row["d"]),
                        "filled": nn,
                        "rows": n,
                        "fill_pct": round(fill * 100, 1),
                        "why": why,
                    }
                )
    if findings:
        logger.error(
            f"daily_fetch_health · **关键列当日空值塌陷** {len(findings)} 条:"
            f"{[(f['table'] + '.' + f['column'], f.get('fill_pct')) for f in findings]}"
        )
    return findings


def spec_lag(spec: dict[str, Any], *, after_evening: bool = False) -> int:
    """一条新鲜度断言此刻允许滞后几个交易日(纯函数).

    `after_evening=True`(21:30 晚间兜底重试 · 停机补跑)⇒ 晚间 19:40 槽 / 两槽(evening · both)的表允许滞后减 1:
    规格里的「允许滞后 1」是给 18:30 日报用的(那时今晚这批还没跑),19:40 之后再沿用它,今晚整批失败也判「新鲜」;
    真有上游 T+1 发布的(覆写 ≥2)减 1 后仍留一天。
    🔴 2026-10-28 夜实证:tushare 老域名 19:40 起不应答,晚间批全 fail;21:30 重试报「0 stale · 正常日已补齐」,
    筹码明细 / 通达信板块两张 / 游资明细 10-28 都还是 0 行。
    """
    lag = int(spec["max_lag_td"])
    if after_evening and spec.get("evening"):
        return max(0, lag - 1)
    return lag


#: 稀疏表回源核的最多交易日数(从今天往回 · 只核表里最新日之后的那段)
SPARSE_PROBE_MAX_DAYS = 10


def _sparse_source_quiet(spec: dict[str, Any], last_d: date_type, today: date_type) -> bool:
    """稀疏表断言不过时回源核:表里最新日之后(最多 `SPARSE_PROBE_MAX_DAYS` 个交易日)源头也零行 ⇒ True(源头静默).

    治 2026-11-04 起 `earnings_express` 天天「断言不过」:11-05 真调 tushare `express` 10-22 ~ 11-04 逐日 0 行
    —— 三季报快报季过后源头本来就静默到次年 1 月,「7 个交易日没新行」对季节性事件表不成立。
    没有 `probe`(非按日全市场取的表)/ 回源抛错 ⇒ False(照旧报 · 宁可误报不漏断供)。
    判据无法区分的情况:最新日之后超过上限的更早几天源头有行而表里没有(那几天在 7~10 日内早已报过)。
    """
    probe = spec.get("probe")
    if not probe:
        return False
    try:
        from src.fetch.tushare_supplement import _ensure_pro

        fn = getattr(_ensure_pro(), probe["api"])
        d, n = today, 0
        while d > last_d and n < SPARSE_PROBE_MAX_DAYS:
            df = fn(**{probe["date_param"]: d.strftime("%Y%m%d")})
            if df is not None and len(df):
                return False
            d, n = _prev_trading_day(d), n + 1
        return n > 0
    except Exception as e:  # noqa: BLE001 · 回源失败 ⇒ 照旧报 stale
        logger.warning(
            f"daily_fetch_health · {spec.get('table')} 回源核失败 · {type(e).__name__}: {e!s:.100}"
        )
        return False


def _check_table_freshness(
    today: date_type, *, after_evening: bool = False
) -> list[dict[str, Any]]:
    """逐表 max(date_col) vs 允许滞后 → 返 stale 发现列表(空 = 全新鲜)

    DEC-122 批2-1b · 单表查询失败按 stale 报(保守 · 宁可误告警不漏供给链断供)。
    `after_evening` 见 `spec_lag`(18:30 日报不传 · 21:30 重试传)。
    """
    findings: list[dict[str, Any]] = []
    for spec in _build_freshness_specs():
        table, dcol = spec["table"], spec["date_col"]
        lag = spec_lag(spec, after_evening=after_evening)
        # 允许的最老日期:lag=0 → today · lag=N → 回退 N 个交易日
        allowed = today
        for _ in range(lag):
            allowed = _prev_trading_day(allowed)
        try:
            sql = f"SELECT max({dcol})::date AS m FROM {table}"  # noqa: S608 · 标识符来自本模块 specs 非用户输入
            with db_session() as conn, conn.execute(sql) as cur:
                row = cur.fetchone()
            max_d = row["m"] if row else None
        except Exception as e:  # noqa: BLE001
            findings.append(
                {
                    "table": table,
                    "kind": "query_failed",
                    "max_date": None,
                    "allowed_min": allowed.isoformat(),
                    "sparse": spec["sparse"],
                    "note": f"查询失败 {type(e).__name__}: {e!s:.80}",
                }
            )
            continue
        if max_d is not None and max_d < allowed and _sparse_source_quiet(spec, max_d, today):
            logger.info(
                f"daily_fetch_health · {table} 最新 {max_d} 超 {lag} 个交易日,但源头这段同样零行 ⇒ 源头静默,不报断供"
            )
            continue
        if max_d is None or max_d < allowed:
            findings.append(
                {
                    "table": table,
                    "kind": "empty_table" if max_d is None else "stale",
                    "max_date": max_d.isoformat() if max_d else None,
                    "allowed_min": allowed.isoformat(),
                    "sparse": spec["sparse"],
                    "note": spec["note"],
                }
            )
    return findings


def _read_today_fetch_counts(today: date_type) -> dict[str, int]:
    """SQL 查今日真核 PG 真核每个 task 入库行数 · 失败返 {}"""
    sql = """
        SELECT task_id, COUNT(*) AS cnt
        FROM intraday_analysis
        WHERE source_type = 'local_fetch' AND date = %(today)s
        GROUP BY task_id
    """
    counts: dict[str, int] = {}
    try:
        with db_session() as conn, conn.execute(sql, {"today": today}) as cur:
            for row in cur.fetchall():
                counts[str(row["task_id"])] = int(row["cnt"])
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"daily_fetch_health_report · read intraday_analysis failed · {type(e).__name__}: {e}"
        )
        return {}
    # actions 表行数(LHB)· 仅作卡片「actions 入库 N 行」展示用
    # ⚠️ 2026-06-01:fetch_eod_lhb 19:00 才 fire(> 18:30 报表)· 已移出 EXPECTED ·
    # 故 18:30 报表跑时此值通常为 0(正常 · 非 fail)· LHB 健康由 19:30 lhb_eod_decode 监控
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM actions WHERE trade_date = %(today)s",
                {"today": today},
            ) as cur,
        ):
            row = cur.fetchone()
            counts["_actions_rows_today"] = int(row["cnt"]) if row else 0
    except Exception as e:  # noqa: BLE001
        logger.error(f"daily_fetch_health_report · read actions failed · {type(e).__name__}: {e}")
    return counts


def _read_actions_prev_trading_day(today: date_type) -> tuple[str, int] | None:
    """`actions`(LHB)**上一个交易日**的入库行数 → (日期, 行数)· 查询失败返 None(读不到 ≠ 0).

    🔴 原卡面「actions 入库:N 行」读 `trade_date = 今日`,而 LHB 写方 19:00 才跑(现查 2026-10-20~30:每个交易日 19:00:01~04 一次写入
    279~406 行),18:30 读当日结构上恒 0 ⇒ 20/20 张卡都是 0,读的人学会忽略它,「上一交易日没入库」这个真异常也被遮住(AUDIT-2026-10-30 T9 · 铁律 38⑤)。
    改读上一交易日:正常有几百行;0 才是真异常。
    """
    try:
        prev = _prev_trading_day(today)
        with (
            db_session() as conn,
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM actions WHERE trade_date = %(d)s", {"d": prev}
            ) as cur,
        ):
            row = cur.fetchone()
        return prev.isoformat(), int(row["cnt"]) if row else 0
    except Exception as e:  # noqa: BLE001 · 读不到如实标缺位,不假装 0
        logger.error(
            f"daily_fetch_health_report · read actions prev day failed · {type(e).__name__}: {e}"
        )
        return None


@scheduled_job(
    trigger="cron",
    operation="daily_fetch_health_report",
    trading_day_only=True,
    hour=18,
    minute=30,
    day_of_week="mon-fri",
)
def job_daily_fetch_health_report() -> dict[str, object]:
    """每日 18:30 · 扫今日 fetch task PG 入库 vs 期望 · 飞书 daily summary

   用户不可能盯 log · 真核 18:30 一眼看全貌:
    - 14 task expected · M task ok · K task fail / partial
    - 任何 silent fail 真核都会暴露在 daily summary 中

    输出:
    - PG intraday_analysis · category='summary' · scope='global' · task_id='daily_fetch_health_report'
    - 飞书 E 模板(定时类 · header grey)推送
    """
    today = today_cn()
    actual_counts = _read_today_fetch_counts(today)
    actions_rows = actual_counts.pop("_actions_rows_today", 0)

    # 对比 expected vs actual
    health_rows: list[dict[str, Any]] = []
    ok_count = 0
    partial_count = 0
    fail_count = 0
    for task_id, expected in EXPECTED_FETCH_COUNTS_AT_1830.items():
        actual = actual_counts.get(task_id, 0)
        coverage = actual / expected if expected > 0 else 0.0
        if coverage >= 0.95:
            status = "ok"
            ok_count += 1
        elif coverage >= 0.50:
            status = "partial"
            partial_count += 1
        else:
            status = "fail"
            fail_count += 1
        health_rows.append(
            {
                "task_id": task_id,
                "expected": expected,
                "actual": actual,
                "coverage": round(coverage, 2),
                "status": status,
            }
        )

    # DEC-122 批2-1b · 表级新鲜度断言(tushare yaml 驱动 + OSINT + 核心主链 · 治 B4 供给链盲区)
    try:
        stale_tables = _check_table_freshness(today)
    except Exception as e:  # noqa: BLE001 · 断言段失败不阻塞主报表
        logger.error(f"daily_fetch_health · freshness check fail · {type(e).__name__}: {e!s:.150}")
        stale_tables = []
    if stale_tables:
        logger.warning(
            f"daily_fetch_health · {len(stale_tables)} 表新鲜度断言不过:"
            f"{[s['table'] for s in stale_tables]}"
        )
    # 2026-09-09 · 关键列**当日**非空率(治「行在、值空」· 见 CRITICAL_COLUMN_FILL 头注)
    try:
        col_nulls = _check_critical_column_nulls()
    except Exception as e:  # noqa: BLE001 · 断言段失败不阻塞主报表
        logger.error(f"daily_fetch_health · column fill fail · {type(e).__name__}: {e!s:.150}")
        col_nulls = []

    summary = {
        "total": len(EXPECTED_FETCH_COUNTS_AT_1830),
        "ok": ok_count,
        "partial": partial_count,
        "fail": fail_count,
        "actions_rows_today": actions_rows,
        "health_rows": health_rows,
        "stale_tables": stale_tables,
        "col_nulls": col_nulls,
    }

    # 写 PG(供 LLM 下游 query)
    try:
        new_id = insert_local_fetch(
            date=today,
            task_id="daily_fetch_health_report",
            category="summary",
            scope="global",
            stock_codes=None,
            data_layer={
                "source": "mcp_real",
                "fetched_at": now_cn().isoformat(),
                "upstream_table": "intraday_analysis+actions",
                "raw_count": sum(r["actual"] for r in health_rows),
            },
            analysis_layer=summary,
            meta_layer=_build_meta_layer(
                reasoning=(
                    f"EOD daily fetch health · {len(EXPECTED_FETCH_COUNTS_AT_1830)} task expected · "
                    f"ok {ok_count} · partial {partial_count} · fail {fail_count} · "
                    f"actions={actions_rows}"
                ),
                falsification=(
                    "EXPECTED_FETCH_COUNTS_AT_1830 hard-coded(仅纳入 18:30 fire 时确已到点的 task)· "
                    "LHB 链(eod_lhb 19:00 / lhb_dilution 19:15)+ announcements 20:00 fire 在 18:30 之后 · "
                    "不算入 expected(2026-06-01 治本误报)· board_ratio_calc 依赖 daily_quotes 上游缺则连带 0 · "
                    "coverage >= 0.95 = ok / >= 0.50 = partial / 其他 = fail · fail 需手动追查"
                ),
                citations={"expected_tasks": len(EXPECTED_FETCH_COUNTS_AT_1830)},
            ),
            data_freshness="L1",
        )
        logger.info(
            f"daily_fetch_health_report done · id={new_id} · "
            f"ok={ok_count} partial={partial_count} fail={fail_count}"
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"daily_fetch_health_report · INSERT failed · {type(e).__name__}: {e!s:.150}")

    # 飞书推送(E 模板 · 定时类 · header grey)
    try:
        from src.feishu.alerts import alert_daily_fetch_health

        alert_daily_fetch_health(
            today=today.isoformat(),
            ok=ok_count,
            partial=partial_count,
            fail=fail_count,
            actions_rows=actions_rows,
            health_rows=health_rows,
            stale_tables=stale_tables,  # DEC-122 批2-1b · 表级新鲜度
            col_nulls=col_nulls,  # 2026-09-09 · 关键列当日空值塌陷
            # AUDIT-2026-10-30 T9:卡面如实写硬闸名单的分母(原「全部在线内」只覆盖这几列)+ actions 并排上一交易日实数
            critical_scope=(
                sum(len(v) for v in CRITICAL_COLUMN_FILL.values()),
                len(CRITICAL_COLUMN_FILL),
            ),
            actions_last=_read_actions_prev_trading_day(today),
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"daily_fetch_health_report · feishu alert failed · {type(e).__name__}: {e}")

    return {
        "ok": ok_count,
        "partial": partial_count,
        "fail": fail_count,
        "actions_rows_today": actions_rows,
        "stale_tables": [s["table"] for s in stale_tables],  # DEC-122 批2-1b
    }


# ============================================================
# auto_backfill · DEC-068 L2 + L3 治本 · 2026-05-16 ship
# ============================================================
#
#用户2026-05-16 钦定:silent fail 真核需自动恢复 ·用户不需手动 backfill
#
# L2 · 当晚 18:45 兜底:
# - daily_fetch_health_report 18:30 完后 · 自动 invoke fail / partial task 真核重新跑一遍
# - 走 _safe_akshare_call 真核 fallback chain · em 挂自动切 ths/sina
# - 大多数 18:45 时段 akshare 真核已恢复(交易日窗口已过)· retry 成功率高
#
# L3 · 次晨 06:30 兜底之兜底:
# - 检测 PG stale data(daily_quotes / actions / intraday_analysis 真核今日 < expected)
# - 自动 invoke 已有 scripts/backfill_*.py(daily_quotes / actions)
# - akshare 真核凌晨通常完全恢复 · 兜底成功率 99%+


def _list_today_fail_tasks(today: date_type) -> list[str]:
    """读今日 daily_fetch_health_report · 找 coverage < 50% 的 fail task list

    返:["fetch_theme_pulse_30min", ...] · 不含 fetch_eod_lhb(走 actions 表 + lhb_writer 真核
    silent gap detection 已 ship)
    """
    actual = _read_today_fetch_counts(today)
    actual.pop("_actions_rows_today", None)
    fail_tasks: list[str] = []
    for task_id, expected in EXPECTED_FETCH_COUNTS_AT_1830.items():
        a = actual.get(task_id, 0)
        if expected > 0 and a / expected < 0.50:
            fail_tasks.append(task_id)
    return fail_tasks


def _ifind_eod_job() -> Any:
    """延迟 import(`ifind_eod` 反向 import 本模块的汇总行 helper · 顶层互引会成环)."""
    from src.fetch.ifind_eod import job_fetch_daily_quotes_eod

    return job_fetch_daily_quotes_eod


# task_id → 重新 invoke 真核 job 函数 mapping(L2 + L3 用)
def _get_retry_callable(task_id: str) -> Any | None:
    """返回 task_id 对应真核 job 函数 · 用于 L2 auto-retry · 不存在返 None"""
    mapping = {
        "fetch_limit_up_15min": job_fetch_limit_up_15min,
        # `fetch_endgame_5min` 2026-09-25 停用(job 全面审计)⇒ 从自动重试映射移除;恢复 job 时加回
        # DEC-230 D1 · 迁 iFinD 单写方(同名 operation · 18:45 重跑仍按这个 task_id 找)
        "fetch_daily_quotes_eod": _ifind_eod_job(),
    }
    return mapping.get(task_id)


@scheduled_job(
    trigger="cron",
    operation="auto_backfill_eod",
    trading_day_only=True,
    hour=18,
    minute=45,  # daily_fetch_health_report 18:30 之后 15 分钟
    day_of_week="mon-fri",
)
def job_auto_backfill_eod() -> dict[str, object]:
    """每日 18:45 · 读 health report fail task · 自动重跑(同一 iFinD 写方再取一次 · DEC-230 无备用源 · 原「走 fallback chain」已过期)

   用户不需手动 backfill · 系统自己解决:
    - 18:30 daily_fetch_health_report 列出今日 fail / partial task
    - 18:45 本 task fire · 自动重跑 fail task(同一个 iFinD 写方再取一次 · DEC-230 无备用源)
    - 真生效情况:盘中 / 收盘时点 iFinD 抖动的那一轮补回;iFinD 该类整段断流时重跑同样失败,如实留在报表里
    """
    today = today_cn()
    fail_tasks = _list_today_fail_tasks(today)
    if not fail_tasks:
        logger.info("auto_backfill_eod · no fail tasks · skip")
        return {"retried": 0, "skipped_reason": "no-fail-tasks"}

    retry_results: dict[str, Any] = {}
    success_count = 0
    for task_id in fail_tasks:
        retry_fn = _get_retry_callable(task_id)
        if retry_fn is None:
            retry_results[task_id] = {"skipped": "no-retry-fn"}
            continue
        try:
            result = retry_fn()
            retry_results[task_id] = result
            # 简单 success 判定:fetched > 0
            if isinstance(result, dict) and (
                result.get("fetched", 0) > 0 or result.get("inserted", 0) > 0
            ):
                success_count += 1
                logger.info(f"auto_backfill_eod · {task_id} retry SUCCESS · {result}")
            else:
                logger.warning(f"auto_backfill_eod · {task_id} retry still empty · {result}")
        except Exception as e:  # noqa: BLE001
            logger.error(
                f"auto_backfill_eod · {task_id} retry exception · {type(e).__name__}: {e!s:.150}"
            )
            retry_results[task_id] = {"exception": str(e)}

    logger.info(
        f"auto_backfill_eod done · fail_tasks={len(fail_tasks)} success={success_count} · "
        f"剩余 fail 走次晨 morning_backfill 06:30 兜底"
    )
    return {
        "retried": len(fail_tasks),
        "success": success_count,
        "remaining_fail": len(fail_tasks) - success_count,
        "fail_tasks": fail_tasks,
    }


@scheduled_job(
    trigger="cron",
    operation="tushare_supplement_late_retry",
    trading_day_only=True,
    hour=21,
    minute=30,
    day_of_week="mon-fri",
)
def job_tushare_supplement_late_retry() -> dict[str, object]:
    """每日 21:30 · 新鲜度驱动的 tushare 晚间兜底重试(治节后/迟发布表当天缺)

    ⚠️ 2026-06-24 P2-5(DEC-147 §5 follow-up · D4-03 治本):
    节假日后首交易日 tushare EOD 数据发布时点后移(daily_basic/资金流/财务/kpl_concept/stk_limit
    等 17:00 槽表 17:00 仍 0 行)· 固定 18:45 auto_backfill_eod + 19:40 evening 槽都早于发布
    → 当天表缺 · 历史靠手动 ~22:56 重跑 supplement_all 才补(2026-06-22 实证缺 13 表)。
    治本:21:30 复用 daily_fetch_health 的新鲜度断言找【当下仍 stale 的 tushare 表】· 只重跑这些
    (quota 友好)· 正常日 19:40 已补齐 → 0 stale → skip 不空跑。剩余仍缺走次晨 morning_backfill 兜底。
    🔴 2026-10-18(审计 A-4):L 日 21:30 那班落在停机窗内 ⇒ 停机政策 DEFER,P 开机后按 L 补(`run_tushare_late_retry(L)`)
    —— 「次晨 morning_backfill」只在交易日跑,周日夜链读不到周五的迟发布表。
    """
    return run_tushare_late_retry(today_cn())


def run_tushare_late_retry(today: date_type) -> dict[str, object]:
    """按 `today` 的新鲜度断言找仍 stale 的 tushare 表各重拉一次 · 定时档传今天,停机补跑传 L."""
    from src.fetch.tushare_supplement import _load_config, supplement_table

    try:
        stale = _check_table_freshness(today, after_evening=True)
    except Exception as e:  # noqa: BLE001 · 新鲜度查询失败不阻塞(返 skip)
        logger.error(
            f"tushare_supplement_late_retry · 新鲜度查询失败 · {type(e).__name__}: {e!s:.150}"
        )
        return {"retried": 0, "skipped_reason": "freshness-check-failed"}

    # DEC-230(2026-09-17)· `emergency_only` 的表已由 iFinD 单写 ⇒ tushare 晚间重试不许去补(那就是自动兜底)
    # 新鲜度断言按**目标表**报,重拉按 **yaml 条目**走 —— 两者多数同名,但一张目标表可以有几个条目
    # (`exchange_shock` / `exchange_high_shock` → `exchange_alert_daily`),按名直比会漏(2026-10-28 夜补)
    target_to_keys: dict[str, list[str]] = {}
    for k, v in (_load_config().get("tables") or {}).items():
        v = v or {}
        if v.get("emergency_only") or v.get("retired"):
            continue
        target_to_keys.setdefault(str(v.get("target_table") or k), []).append(k)
    # 只重跑 tushare yaml 表 + 非 sparse(sparse 表如 earnings_express 合法空窗 · 不重试白刷 API)
    stale_tushare = [
        k for s in stale if not s.get("sparse") for k in target_to_keys.get(s["table"], [])
    ]
    if not stale_tushare:
        logger.info("tushare_supplement_late_retry · 0 stale tushare 表 · skip(正常日已补齐)")
        return {"retried": 0, "skipped_reason": "no-stale-tushare"}

    results: dict[str, Any] = {}
    ok = 0
    for tname in stale_tushare:
        try:
            r = supplement_table(tname, target_date=today)
            results[tname] = r
            if isinstance(r, dict) and r.get("status") in ("ok", "partial"):
                ok += 1
        except Exception as e:  # noqa: BLE001 · 单表失败不阻塞其余
            logger.error(
                f"tushare_supplement_late_retry · {tname} · {type(e).__name__}: {e!s:.150}"
            )
            results[tname] = {"status": "fail", "reason": str(e)[:200]}
    logger.info(
        f"tushare_supplement_late_retry done · stale={len(stale_tushare)} ok={ok} · "
        f"剩余走次晨 morning_backfill 兜底 · tables={stale_tushare}"
    )
    return {
        "retried": len(stale_tushare),
        "ok": ok,
        "remaining": len(stale_tushare) - ok,
        "stale_tables": stale_tushare,
    }


# ============================================================
# DEC-152(2026-06-24)· iFinD 同花顺同口径替代 tushare 失权三接口(ths_hot/dc_hot/hm_detail)
# 散户人气 hot_rank_daily ← 问财「热门5000股票」· 游资具名 hot_money_detail ← 问财「游资派系净买入排名」
# 真测坐实:同花顺是人气榜/游资库源头(tushare 转卖同口径)· 所属游资派系 = hm_name(章盟主等)
# 详 docs/decisions/DEC-152-*.md + src/fetch/ifind_wencai.py
# ============================================================


@scheduled_job(
    trigger="cron",
    operation="fetch_hot_rank_ifind",
    trading_day_only=True,
    hour=17,
    minute=15,
    day_of_week="mon-fri",
)
def job_fetch_hot_rank_ifind() -> dict[str, object]:
    """每日 17:15 · iFinD 同花顺个股人气榜 → hot_rank_daily(治 tushare ths_hot/dc_hot 40203 失权)

    DEC-152 · 收盘后人气快照(18:30 健康报表前 → lag0)· 消费:query_hot_rank → skill-88/48 + narrative。
    """
    from src.fetch.ifind_wencai import fetch_hot_rank_ifind

    return fetch_hot_rank_ifind()


@scheduled_job(
    trigger="cron",
    operation="fetch_hot_money_ifind",
    trading_day_only=True,
    hour=19,
    minute=40,
    day_of_week="mon-fri",
)
def job_fetch_hot_money_ifind() -> dict[str, object]:
    """每日 19:40 · iFinD 同花顺游资派系明细 → hot_money_detail(治 tushare hm_detail 40203 失权)

    DEC-152 · 龙虎榜晚间发布(对齐旧 hm_detail 19:40 · 读方 = 20:08 证据包 / MCP · 原 lhb_eod_decode 已退役)· lag1。
    消费:query_hot_money_detail/list → skill-11/24/65/66/67/68 + lhb_eod_decode + narrative。
    """
    from src.fetch.ifind_wencai import fetch_hot_money_ifind

    return fetch_hot_money_ifind()


# ============================================================
# morning_backfill stale table config(2026-05-19 治本扩范围 · DEC-070 P0+Phase1+P1-P4)
# ============================================================
#
# 真因(用户2026-05-19 challenge):
# - 老 morning_backfill 只补 daily_quotes + actions 2 表
# - scheduler 5-07 ~ 5-18 死透 11 天后 · 5/18 EOD/盘中 cron 全 missed
# - 5/18 block_trade / individual_capital_flow / industry_index / futures_basis 等数据缺
# - 5/19 06:45 morning_backfill 因 scheduler 7:00 才重启 missed · 但即使跑也只补 daily_quotes/actions
# - DEC-070 18 新表的 EOD cron miss 没有兜底路径
#
# 治本设计(2026-05-19):
# - 配置驱动 _BACKFILL_TABLES 列出所有可 backfill 的 stale 表 + 时间字段 + script + args
# - 复用 已有的 backfill_dec070_p0.py / backfill_dec070_p1234.py / backfill_industry_index_ths.py
# - 不 cover 的表(无 backfill 路径 / SAMPLE / 月-年级):auto_skip · 由专门 cron 处理
#   · concept_flow_history / industry_flow_history(ths 30min 实时 · 无历史补 API)
#   · share_pledge_history(weekly snapshot · fetch_share_pledge_weekly 周五 20:00)
#   · actual_controller_snapshot / company_profile(SAMPLE)
#   · hog_inventory_monthly / china_macro_monthly / macro_leverage_yearly(月/年级)
#
# stale 阈值:T - 1 交易日(用 trade_calendar.prev_trading_day · 周末/节假日不误判)

#: 🔴 `evening_op`(2026-10-16 · 19:47 `evening_backfill` 晚间班):该表**当天**的写方 operation ——
#:   晚间班查「今天的行有没有」,缺就在进程内重跑同一个写方(当天就是它的默认目标日),赶在 20:08 证据包 /
#:   研判场后重建 / 庭之前补上。**不带 `evening_op` 的表不进晚间班**,各有实测理由(2026-10-16 现查首写时刻):
#:   两融(交易所 T+1 早上才发 · 09:20 专班)· 南向(10-14 / 10-15 两日的行都是次晨 06:30 才首写 = 事实上 T+1)·
#:   商品基差(唯一写方就是本表的晨班脚本)· 增减持(公告晚间披露次日补 · 稀疏表)· 大宗(20:00 自己的复核班)·
#:   ETF(19:50 写 + 次晨 08:40 刷新最近 5 日)。东财人气榜 2026-12-03 加进来(17:16 唯一一班 · 19:47 时点榜仍是当天 · 台账 M027)。
#: 申万行业日线「最新一天是半截日」的判据:最新一天有收盘行数 ÷ 上一天 < 本值 ⇒ 按过期补(留 10% 给成分调整 · B 类起步值 ·
#: 常数登记 `intel_jobs.SW_COMPLETE_MIN_RATIO` · 全盘复盘 12-03 批 1 路 E · 单列成模块常量好让种子现值能对上源码)
SW_COMPLETE_MIN_RATIO = 0.9

_BACKFILL_TABLES: list[dict[str, Any]] = [
    # L3 兜底原有(daily_quotes + actions)
    {
        # DEC-230 D1 · iFinD 单写方同一个函数重跑上一交易日(原 akshare/baostock 逐股脚本已删)
        "table": "daily_quotes",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.ifind_eod", "--prev-trading-day"],
        "evening_op": "fetch_daily_quotes_eod",
    },
    {
        # 2026-09-17 · 同一个写方:基础池(`ths_bd`)断供那天 `daily_quotes` 照写、这张表整表不写
        # (`ifind_eod` 模块头「基础池断供」)⇒ 只看 daily_quotes 会漏掉它;按它自己过期来补。
        # 与上一条同日都过期时两次重跑是同一个幂等 upsert。
        "table": "daily_basic_daily",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.ifind_eod", "--prev-trading-day"],
        "evening_op": "fetch_daily_quotes_eod",
        # DEC-231(2026-09-18)· 断供日被 tushare 认证列回落过的表**不过期**(MAX(date) 是新的),只看过期会让
        # tushare 行永远留着 ⇒ 另核近 N 天 `source_vendor='tushare'` 的日子,基础池有余量时按日期用 iFinD 重跑覆盖
        "vendor_heal": {
            "tables": ["daily_basic_daily", "stk_limit_daily"],
            "lookback_days": 10,
            "args": ["src.fetch.ifind_eod", "--date"],
            # 🔴 2026-10-18 周会 #965 ②:覆盖重跑把那天的 iFinD 行换上之后,**用断供日兜底行算出的派生行**要跟着重算
            #    (断供日 `free_share` / `turnover_rate_f` 按 DEC-231 不回落 ⇒ 市场级有效换手 / 两融分母那天是空的,
            #    10-16 行周会读到空、事后数据到了也没人补)。清单与「谁不重算、为什么」= `HEAL_INPUT_READERS`
            "rederive": ["market_game_state"],
            "needs_quote_pool": True,
        },
    },
    {
        # 龙虎榜单写方(2026-11-06 起 tushare · 原 DEC-230 D4 问财)同一个函数重跑上一交易日(原东财逐票脚本已删)
        "table": "actions",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.tushare_lhb", "--prev-trading-day"],
        "evening_op": "fetch_eod_lhb",
    },
    # DEC-230 D7:大宗交易逐笔 + 汇总 iFinD 单写方同一个函数重跑上一交易日(汇总表随同一次重跑补上,不单列)
    {
        "table": "block_trade_history",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.ifind_block_trade", "--prev-trading-day"],
        "vendor_heal": {
            "tables": ["block_trade_history"],
            "label": "DEC-245 W4 · 大宗 tushare 备源行待 iFinD 换回",
            # 交易日数(不按自然日):与 daily_basic 那条 10 个自然日同量级(平常周 6~8 个交易日),但长假不吃窗口 ——
            # 09-30 之后国庆停 7 天,按 10 个自然日到 10-08 就看不到 09-23 / 24 了;7 个交易日到 10-12 仍看得到 09-23
            "lookback_td": 7,
            "args": ["src.fetch.ifind_block_trade", "--date"],
            # 一个日期 ≈ 逐笔行数 × 11 点(用量台账实测:09-22 复核 122 行 1,342 点 · 09-28 复核 104 行 1,144 点),
            # 而 21:10 drip 按 `HEAL_DAY_COST`(7 万 = `ifind_eod --date` 的价)给每个欠账日期统一留预留 ⇒ 不进那本账
            # (进了会按 ~50 倍高估);本班仍受 `_heal_pool_shortfall`(基础池 ≥ 20 万 · 声明 `needs_quote_pool` 的再核行情池 ≥ 50 万)闸
            "reserve_in_drip": False,
        },
    },
    # DEC-070 P0 (2026-05-19 治本扩 · backfill_dec070_p0.py)
    # DEC-230 D2:资金流三层(个股 / 大盘 / 行业概念)iFinD 单写方同一个函数按日重跑
    #   (曾有一条 em 逐股回补路径每天真跑一次、每天失败一次 —— 比没有回补路径更坏,它让人以为这件事有人管)
    {
        "table": "ifind_individual_capital_flow_daily",
        "col": "trade_date",
        # DEC-254:断供日表里有东财补位行(`dc_fill`)—— 它们不算 iFinD 已齐 ⇒ 判过期只数 iFinD 行,
        #   晨间照常重拉 iFinD(拉到了 `upsert_individual` 删补位行、大盘板块换回主源)
        "where": "source_vendor = 'ifind'",
        "script": "-m",
        "args": ["src.fetch.ifind_capflow", "--prev-trading-day"],
        "evening_op": "fetch_ifind_capflow",
    },
    {
        "table": "southbound_flow_daily",
        "col": "snapshot_date",
        "script": "scripts/backfill_dec070_p0.py",
        "args": ["--sub", "southbound"],
        # 港股通只在两地都开市的日子有数(2026-10-20:10-19 港股重阳补假 ⇒ 晨班误报 still_stale)
        "hk_connect": True,
    },
    {
        "table": "insider_trades_history",
        "col": "announce_date",
        "script": "scripts/backfill_dec070_p0.py",
        "args": ["--sub", "insider_trades"],
    },
    {
        # DEC-230:AH 溢价 iFinD 单写方同一个函数重跑上一交易日
        "table": "ah_premium_daily",
        "col": "snapshot_date",
        "script": "-m",
        "args": ["src.fetch.ifind_ah_premium", "--prev-trading-day"],
        "evening_op": "fetch_ifind_ah_premium",
        "hk_connect": True,  # 港股休市日写方不写(拼价)⇒ 判过期也按两地都开市的那一天
    },
    # 🔴 2026-11-06 筹码换源(用户11-06 拍板):原 `chip_distribution_daily`(iFinD 问财 `ifind_chips --pending`)一条撤 ——
    #    写方停用;筹码表 = tushare `chip_cost_tushare_daily`(19:40 晚间槽),当晚缺 / 不齐由 21:30 `tushare_supplement_late_retry`
    #    (过期)与 21:40 `tushare_supplement_completeness_retry`(未齐 · < 0.97 × 日线)两班补,23:35 研判场前重建读到补齐后的。
    {
        # DEC-230 D7:两融 T+1 · 同一个补缺函数(最近 4 个交易日缺的日子 · 汇总表随逐只同一次写入)
        # 2026-09-23:交易所 T+1 两融数据早上 ~09:00 才发布、我方专班 09:20 / 19:40 写 ⇒ 06:30 本 job
        # 读不到是「没到点」不是「过期」(连续两天假成功 ERROR 的真因)· `source_available` 判
        "table": "margin_detail_daily",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.ifind_margin", "--pending"],
        "available_after": "09:25",
    },
    # DEC-230 D3:同花顺板块目录 / 成分 / 日 K(原 akshare 行业 K 线 `industry_index_history` 并入 ths_concept_daily)
    {
        "table": "ths_concept_daily",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.ifind_boards", "--daily", "--prev-trading-day"],
        "evening_op": "fetch_ifind_boards",
        # 🔴 2026-11-09 监控现查:行情池烧穿那几天(10-23 · 10-29 · 10-30 · 11-06)本表由 tushare 应急写入
        #   (`source_vendor='tushare'` · 735 行 vs iFinD 736 行),MAX(trade_date) 是新的 ⇒ 只看过期永远不换回,
        #   与 DEC-231 / DEC-245 W4「应急行事后换回 iFinD」同一个病 ⇒ 同一套覆盖重跑:按日 `ifind_boards --k-date`
        #   (只重写那天日 K · `upsert_daily` ON CONFLICT 改 source_vendor ⇒ 收敛 · 不碰目录 / 成分 / 分类 —— 用 `--daily --date`
        #   会按过去日重写目录与成分,评审 ff200a416 指出)。派生读方(`board_movers` / `main_driver_job` /
        #   `driver_board_lifecycle_job` / 证据包)不重算:两家都是同花顺板块日 K、值同源,应急行没有空格可补。
        #   `ifind_boards` 取的是行情(THS_HQ)⇒ 行情池也要有余量才放行(`needs_quote_pool`)。
        "vendor_heal": {
            "tables": ["ths_concept_daily"],
            "label": "同花顺板块日 K · tushare 应急行待 iFinD 换回",
            "lookback_td": 7,
            "args": ["src.fetch.ifind_boards", "--k-date"],
            "needs_quote_pool": True,
            # 实际一天约 4 千基础池点 + 1 万行情池点,远小于 drip 按日期统一留的 7 万预留(`HEAL_DAY_COST`)⇒ 不进那本账
            "reserve_in_drip": False,
        },
    },
    # DEC-230 D4:涨跌停池 + 天梯(问财历史日期可取)
    {
        "table": "limit_list_daily",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.ifind_limit_pool", "--prev-trading-day"],
        "evening_op": "fetch_ifind_limit_pool",
    },
    # DEC-230 D3-B/C:申万成员 / 申万日线与估值 / 宽基估值同一个函数(宽基表随同一次重跑补上,不单列免重复调用)
    {
        "table": "sw_industry_daily",
        "col": "trade_date",
        # 🔴 2026-10-30:估值那条写方当天照写行(close 空)⇒ 只看「有没有行」永远不过期,
        #   烧穿日 17:25 申万日线还没发布就成永久缺口(10-16 / 10-29 / 10-30)⇒ 只数有收盘的行
        "where": "close IS NOT NULL",
        # 🔴 台账 #1443(2026-12-03 · 路 E E-7):12-02 17:25 只拿到一级 / 二级(801 段 155 码)、三级(85x 段)收盘全空
        #   (11-20 同形 · #1270)—— 「有收盘的行」在就算新 ⇒ 晚间班 / 晨班都不补,只等次日 17:25 回看补缺,
        #   当晚证据包与夜链读半截申万日线。⇒ 最新一天有收盘的行数 < 上一天的这个比例 ⇒ 按过期补(同一写方重跑)
        "complete_min_ratio": SW_COMPLETE_MIN_RATIO,
        "script": "-m",
        "args": ["src.fetch.ifind_sw_index", "--prev-trading-day"],
        "evening_op": "fetch_ifind_sw_index",
    },
    {
        # 2026-09-17 `#694` · 同一写方:基础池断供那天申万日线照写、估值两段整段不写 ⇒ 只看日线表会漏;
        # 按宽基估值表自己过期来补(必须排在 daily_basic_daily 之后 —— 估值求和读它)
        "table": "index_valuation_daily",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.ifind_sw_index", "--prev-trading-day"],
        "evening_op": "fetch_ifind_sw_index",
    },
    # DEC-070 P2(backfill_dec070_p1234.py · 期货类保持原源)
    {
        "table": "futures_basis_daily",
        "col": "snapshot_date",
        "script": "scripts/backfill_dec070_p1234.py",
        "args": ["--sub", "futures_basis"],
    },
    # DEC-230:场内 ETF 净值 / 规模 / 份额 → 问财单写(刷新最近 5 个交易日)
    {
        "table": "etf_fund_daily",
        "col": "snapshot_date",
        "script": "-m",
        "args": ["src.fetch.ifind_etf_fund", "--recent"],
    },
    # DEC-152(2026-06-24)· iFinD 同口径服务表兜底(治复审 LOW:17:15/19:40 窗口宕机当天缺)
    {
        "table": "hot_rank_daily",
        "col": "trade_date",
        "script": "scripts/backfill_hot_rank_hot_money_ifind.py",
        "args": ["--sub", "hot_rank"],
        "evening_op": "fetch_hot_rank_ifind",
    },
    {
        "table": "hot_money_detail",
        "col": "trade_date",
        "script": "scripts/backfill_hot_rank_hot_money_ifind.py",
        "args": ["--sub", "hot_money"],
        "evening_op": "fetch_hot_money_ifind",
    },
    # 台账 M027 / #1435(2026-12-03 · 路 E E-2):东财人气榜 17:16 唯一一班 · 11-26 调度器 17:2x 重启错过那一拍(超宽限未补跑)⇒
    #   当天 0 行且没有任何一道网兜(两道网都没登它)。晚间班重跑同一写方(19:47 时点榜仍是当天:`calcTime` 日期 = 今天才写);
    #   晨班走东财单票历史口(事后定稿的日名次 · 行标 `endpoint='history_by_symbol'` · 只补不覆盖时点榜行 · 读方印口径)。
    {
        "table": "hot_rank_em_daily",
        "col": "trade_date",
        "script": "-m",
        "args": ["src.fetch.em_hot_rank", "--backfill-history", "--days", "10", "--apply"],
        "evening_op": "fetch_hot_rank_em",
    },
]


def _prev_trading_day(today: date_type) -> date_type:
    """today 上一交易日 · 走 `src.calendar.prev_trading_day`(30 天窗口).

    🔴 2026-10-08 改:原「逐天回退 max 7 天 · 兜底昨天」在国庆(10-01~10-07 恰 7 个非交易日)后首日落兜底 10-07
    ⇒ morning_backfill 把约 30 张表全判过期、白跑 260 秒补数后报「假成功检出」ERROR(春节同理)。
    日历读不出才退回昨天(与原兜底同向 · 宁多补一天不漏补)。
    """
    from datetime import timedelta as _td

    from src.calendar import load_calendar_into_memory, prev_trading_day

    try:
        try:
            return prev_trading_day(today)
        except Exception:  # noqa: BLE001 · 本进程未加载该年份(独立进程 / 测试)⇒ 现加载一次再试
            load_calendar_into_memory(sorted({today.year - 1, today.year}))
            return prev_trading_day(today)
    except Exception as e:  # noqa: BLE001 · 日历读不出或越界 ⇒ 退回昨天(留痕)
        logger.warning(
            f"_prev_trading_day · 日历读取失败 ⇒ 退回昨天 · {type(e).__name__}: {e!s:.100}"
        )
        return today - _td(days=1)


def _hk_connect_expected(expected: date_type, max_back: int = 5) -> date_type:
    """港股通类表(南向 · AH 溢价)的期望最新日 = ≤ `expected` 的最近一个两地都开市的 A 股交易日.

    港股休市而 A 股照开的日子(重阳 / 复活节 / 佛诞 / 圣诞次日 …)这两张表本来就没有那天的真数。
    探针判不了(`hk_traded_on` 返 None · 行情池烧穿 / 取数异常)⇒ 按开市处理(宁多报不漏报)。
    """
    from src.fetch.ifind_ah_premium import hk_traded_on

    d = expected
    for _ in range(max_back):
        if hk_traded_on(d) is not False:
            return d
        logger.info(f"morning_backfill · {d} 港股休市 ⇒ 港股通类表期望日往前退一个 A 股交易日")
        d = _prev_trading_day(d)
    return d


def _partial_latest_day(conn: Any, spec: dict[str, Any], last: date_type) -> str | None:
    """最新一天的行数(同 `where`)比上一个有行的日子少过 `complete_min_ratio` ⇒ 一句原因;齐 / 没有上一天 ⇒ None.

    台账 #1443:申万日线三级段晚于 17:25 才发布那天只写进一半收盘 ——「有行」在就判新,两道网都不补。
    """
    ratio = float(spec["complete_min_ratio"])
    col, table = spec["col"], spec["table"]
    where = f" AND {spec['where']}" if spec.get("where") else ""
    rows = conn.execute(
        f"SELECT {col} AS d, count(*) AS n FROM {table} WHERE {col} <= %s{where} "  # noqa: S608 · 模块内常量
        f"GROUP BY 1 ORDER BY 1 DESC LIMIT 2",
        (last,),
    ).fetchall()
    if len(rows) < 2 or rows[0]["d"] != last:
        return None
    n_last, n_prev = int(rows[0]["n"]), int(rows[1]["n"])
    if n_prev and n_last < ratio * n_prev:
        return f"last={last} 只齐 {n_last}/{n_prev}(上一天 {rows[1]['d']} · < {ratio:.0%})"
    return None


def source_available(spec: dict[str, Any], now: datetime, today: date_type) -> bool:
    """该表的源在 `now` 这一刻应该已经发布了吗(纯函数)· 无 `available_after` ⇒ 恒真.

    `available_after`(北京时 `HH:MM`)= 上游披露 / 我方专班的最早时刻。**只对「今天」这一天生效**:
    过了今天就一定该有了。2026-09-22 / 23 两天 06:30 `morning_backfill` 对 `margin_detail_daily`
    连报「假成功检出 · still_stale」,真相是交易所两融数据 T+1 早上才出、09:20 专班才写 ——
    06:30 读不到不是失败,是**问早了**;一个每天必红的 ERROR 会让人不再看这条告警(DEC-196 常态红)。
    """
    hhmm = spec.get("available_after")
    if not hhmm or now.date() != today:
        return True
    try:
        h, m = (int(x) for x in str(hhmm).split(":"))
    except (TypeError, ValueError):
        return True
    return now.time() >= dt_time(h, m)


def _detect_stale_pg_tables(
    today: date_type, now: datetime | None = None, *, evening: bool = False
) -> dict[str, dict[str, Any]]:
    """检测 PG stale 表(2026-05-19 治本扩范围)· 返 {table: {reason, spec}}

    L3 用 · 6:45 早上跑 · 阈值 = today 上一交易日:
    - 周末 / 节假日:expected_max 是上一交易日 · 不误判 stale
    - 工作日:expected_max = today - 1 交易日

    使用 _BACKFILL_TABLES config 驱动 · 12 表(2 原有 + 10 DEC-070 扩)
    """
    # `evening=True`(19:47 晚间班):期望今天的行 · 只看带 `evening_op` 的表 · 不做 tushare 行覆盖重跑
    #   (覆盖重跑要基础池余量,归晨班;晚间只管「今天的行有没有」)
    expected_max = today if evening else _prev_trading_day(today)
    now = now or now_cn()
    hk_expected: list[date_type] = []  # 港股通类表的期望日(按需算一次)

    stale: dict[str, dict[str, Any]] = {}
    for spec in _BACKFILL_TABLES:
        table = spec["table"]
        col = spec["col"]
        if evening and not spec.get("evening_op"):
            continue
        want = expected_max
        if spec.get("hk_connect"):
            if not hk_expected:
                hk_expected.append(_hk_connect_expected(expected_max))
            want = hk_expected[0]
        if not source_available(spec, now, today):
            # 源还没到发布时刻(如两融 T+1 早上 09:00 后才出)—— 现在读不到不是 stale,是「还没到点」;
            # 该表由自己的专班(spec 注释里的时刻)补,本 job 不在这之前替它报「假成功」。
            logger.info(
                f"morning_backfill · {table} 尚未到源发布时刻 available_after={spec.get('available_after')} "
                f"· 交它自己的班补 · 本班不判 stale"
            )
            continue
        try:
            with (
                db_session() as conn,
                # `where`(可选 · 模块内常量):只数主源行(DEC-254 个股资金流表的东财补位行不算齐)
                conn.execute(
                    f"SELECT MAX({col}) AS d FROM {table}"  # noqa: S608 · 表名列名为模块内常量
                    + (f" WHERE {spec['where']}" if spec.get("where") else "")
                ) as cur,
            ):
                row = cur.fetchone()
                last = row["d"] if row else None
                if last is None or last < want:
                    stale[table] = {
                        "reason": f"last={last} expected>={want}",
                        "spec": spec,
                    }
                elif spec.get("complete_min_ratio"):
                    partial = _partial_latest_day(conn, spec, last)
                    if partial:
                        stale[table] = {"reason": partial, "spec": spec}
        except Exception as e:  # noqa: BLE001
            logger.error(
                f"morning_backfill · stale detect failed for {table} · "
                f"{type(e).__name__}: {e!s:.150}"
            )
        heal = None if evening else spec.get("vendor_heal")
        if heal and table not in stale:
            dates = _tushare_vendor_dates(heal, today)
            short = _heal_pool_shortfall(heal) if dates else None
            if dates and short is None:
                label = heal.get("label") or "DEC-231 · tushare 回落行待 iFinD 覆盖"
                stale[table] = {
                    "reason": f"{label} dates={[d.isoformat() for d in dates]}",
                    "spec": spec,
                    "heal_dates": dates,
                }
            elif dates:
                # 🔴 不许静默:待补日在、配额池不够 ⇒ 说出来(否则「stale 里没有它」读起来像「已补完」)
                logger.warning(
                    f"morning_backfill · {table} 有 {len(dates)} 个日期待 iFinD 覆盖重跑,"
                    f"但{short} ⇒ 本班延后(配额周一 00:00 重置后自动补)· "
                    f"dates={[d.isoformat() for d in dates]}"
                )
    return stale


#: 覆盖重跑前基础池至少要剩这么多点(一个交易日全市场 `ths_bd` 约数万点 · 留足一天用量)
#: 🔴 覆盖重跑之后的派生重算(2026-10-18 周会 #965 ② · 治「兜底输入算出的派生行永远留着空」)
#:   key = `vendor_heal.rederive` 里写的名字 · value = 「模块:函数」(函数收一个交易日 · 幂等 upsert)
#:   只收**纯日期函数**(同一天重算只取决于那天的表):宇宙按「现在」取的派生(票级博弈 / 筹码人格)不收,理由见下表。
VENDOR_HEAL_REDERIVE: dict[str, str] = {
    "market_game_state": "src.fetch.game_state:run_market_game_state",
}

#: 🔴 读 `daily_basic_daily.free_share` / `turnover_rate_f`(DEC-231 原「断供日不回落的那两列」· DEC-321 起断供日也由 tushare 补 ⇒ 覆盖重跑后值会微调 ±数 %)的每一个模块
#:   都要在这里表态:覆盖重跑后**重算**(⇒ 进 `VENDOR_HEAL_REDERIVE`)还是**不重算**(写理由)。
#:   守卫 `tests/unit/test_vendor_heal_rederive.py` 全仓扫这两个列名:新增一个读方而没在这里表态 ⇒ 红
#:   (#965 ② 的病不是哪个 job 写错了,是「派生行该不该跟着重算」从来没人问过 —— 这张表让每个新读方都必须答一次)。
HEAL_INPUT_READERS: dict[str, str] = {
    "src/fetch/game_state.py": (
        "重算 market_game_state(市场级 · 纯日期函数);票级 stock_game_state 不重算:宇宙(持仓 / 方向 / 活腿)按「现在」取,"
        "重算过去日会把今天的宇宙混进那天;单票行 eff_float_basis 已如实标口径"
    ),
    "src/fetch/chip_persona.py": (
        "不重算:chip_persona_daily 是当晚证据包面的记录;换手 60 日分位每晚直接读 daily_basic_daily 原表 ⇒ 覆盖回来后下一晚起自动用 iFinD 值"
    ),
    "src/fetch/evidence_pack.py": "不重算:证据包 = 当晚给庭看了什么的记录,改写 = 改证据",
    "src/fetch/evidence_pack_render.py": "只认口径标签(free_share 角标)· 不读数",
    "src/fetch/court_prerank.py": "只认口径标签(free_share 角标)· 不读数",
    "src/fetch/plan_triggers.py": "只在注释里出现",
    "src/db/daily_basic.py": "表读写口本身 · 不派生",
    "src/db/valuation_pg.py": "MCP 估值读口(现查)· 不落派生行",
    "src/mcp_servers/query_intraday.py": "MCP 读口(现查)· 不落派生行",
    "src/fetch/intel_jobs.py": "本登记表与覆盖重跑配置所在 · 不读数",
    "src/fetch/ifind_eod.py": "写方",
    "src/fetch/tushare_eod_fill.py": "写方(DEC-321 · 断供日 tushare 补 free_share / turnover_rate_f 的 NULL 格 · 补完后重算 market_game_state)· 不读数",
    "src/fetch/ifind_history_drip.py": "写方(历史回补)",
    "src/fetch/ifind_sw_index.py": "写方(申万指数估值 · 另一张表)",
}


def _rederive_after_heal(names: list[str], d: date_type) -> dict[str, Any]:
    """覆盖重跑成功的那一天,按 `VENDOR_HEAL_REDERIVE` 逐个重算派生行(进程内 · 失败只记不抛)."""
    import importlib

    out: dict[str, Any] = {}
    for name in names:
        target = VENDOR_HEAL_REDERIVE.get(name)
        if not target:
            out[name] = {"error": "未登记 VENDOR_HEAL_REDERIVE"}
            continue
        mod_name, fn_name = target.split(":", 1)
        try:
            res = getattr(importlib.import_module(mod_name), fn_name)(d)
            out[name] = {
                "ok": True,
                **({"error": res["error"]} if isinstance(res, dict) and res.get("error") else {}),
            }
        except Exception as e:  # noqa: BLE001 · 派生重算失败不毁覆盖重跑(下一个交易日 19:54 照常算当天)
            logger.error(
                f"morning_backfill · {d} 重算 {name} 失败 · {type(e).__name__}: {e!s:.150}"
            )
            out[name] = {"exception": f"{type(e).__name__}: {e!s:.150}"}
    return out


_HEAL_MIN_BASIC_ROOM = 200_000
# 覆盖重跑一天收盘要的行情池余量(2026-11-08 · 一天全市场收盘行情量级约 10 万点 · 周度台账「日线 / 板块 / 估值不到 50 万」⇒ 留 5 倍)
_HEAL_MIN_QUOTE_ROOM = 500_000


_SQL_VENDOR_HEAL_DATES = """
SELECT DISTINCT t.trade_date AS d
FROM {table} t
WHERE t.source_vendor IN ('tushare', 'local') AND t.trade_date >= %(s)s AND t.trade_date < %(t)s
  AND NOT EXISTS (
      SELECT 1 FROM {table} i
      WHERE i.trade_date = t.trade_date AND i.source_vendor = 'ifind'
  )
"""


def _nth_prev_trading_day(today: date_type, n: int) -> date_type:
    """today 之前第 n 个交易日(n ≥ 1 · 不含 today)—— 回看窗按交易日数,长假不吃窗口(2026-09-28).

    日历读不到(未加载 / 越界)⇒ 该日按工作日算(宁可多看几天,不许漏掉备源日);最多回退 n×3+30 个自然日。
    """
    from src.calendar import is_trading_day

    left = max(int(n), 1)
    d = today
    for _ in range(left * 3 + 30):
        d -= timedelta(days=1)
        try:
            ok = is_trading_day(d)
        except Exception:  # noqa: BLE001 · 日历未加载或越界 ⇒ 退工作日
            ok = d.weekday() < 5
        if ok:
            left -= 1
            if left == 0:
                break
    return d


def _heal_since(heal: dict[str, Any], today: date_type) -> date_type:
    """vendor_heal 回看窗起点(含)· `lookback_td`(交易日数)优先,否则 `lookback_days`(自然日 · 默认 10)."""
    if heal.get("lookback_td"):
        return _nth_prev_trading_day(today, int(heal["lookback_td"]))
    return today - timedelta(days=int(heal.get("lookback_days", 10)))


def _tushare_vendor_dates(heal: dict[str, Any], today: date_type) -> list[date_type]:
    """回看窗(`_heal_since`)里任一表「有 tushare 行且一行 iFinD 都没有」的日子(升序 · 不含今天).

    判据全文与实证见 `_SQL_VENDOR_HEAL_DATES` 头注 —— 只看「有 tushare 行」会让 B 股 / 新股首 5 日
    这批 iFinD 结构上不返的码把同一批日期**每天重跑到配额烧穿**(2026-09-21 ~ 09-23 实证)。
    """
    found: set[date_type] = set()
    since = _heal_since(heal, today)
    for t in heal.get("tables") or []:
        try:
            with db_session() as conn:
                rows = conn.execute(
                    _SQL_VENDOR_HEAL_DATES.format(table=t),  # noqa: S608 · 配置常量表名
                    {"s": since, "t": today},
                ).fetchall()
            found |= {r["d"] for r in rows}
        except Exception as e:  # noqa: BLE001 · 读失败不触发覆盖重跑(宁可晚一天覆盖)
            logger.error(
                f"morning_backfill · vendor_heal 读 {t} 失败 · {type(e).__name__}: {e!s:.150}"
            )
    return sorted(found)


def pending_vendor_heal_dates(today: date_type | None = None) -> list[date_type]:
    """带 `vendor_heal` 的表里还欠 iFinD 覆盖重跑的日期(去重 · 升序)—— **本周实盘欠账**的一部分.

    读方:21:10 `ifind_history_drip` 把它算进基础池预留(每日期约 `HEAL_DAY_COST` 点),
    历史回补给覆盖重跑让路 —— 覆盖重跑是 DEC-231 的义务,历史回补是可以等的。
    `reserve_in_drip: False` 的那几条不算进来(2026-09-28 · 大宗备源换回一个日期 ≈ 1~2 千点,
    按 `HEAL_DAY_COST` 统一计价会高估 ~50 倍;它们照样由 06:30 本班按 `_heal_pool_shortfall` 闸着跑)。
    """
    today = today or today_cn()
    found: set[date_type] = set()
    for spec in _BACKFILL_TABLES:
        heal = spec.get("vendor_heal")
        if heal and heal.get("reserve_in_drip", True):
            found |= set(_tushare_vendor_dates(heal, today))
    return sorted(found)


def _basic_pool_has_room() -> bool:
    """基础池是否恢复到够跑一次覆盖重跑(零消耗读服务器六池 · 读不到 = 不跑)."""
    try:
        from src.fetch.ifind_http import ths_get_data_volume

        pool = (ths_get_data_volume() or {}).get("BasicDataStat") or {}
        usage, limit = int(pool.get("usage") or 0), int(pool.get("limit") or 0)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"morning_backfill · 读基础池失败 · 不跑 vendor_heal · {e!s:.120}")
        return False
    return bool(limit) and limit - usage >= _HEAL_MIN_BASIC_ROOM


def _quote_pool_has_room() -> bool:
    """行情池是否够覆盖重跑一天收盘(零消耗读服务器六池 · 读不到 = 不跑).

    `ifind_eod` 先取行情再写估值 / 涨跌停价 ⇒ 行情池烧穿时整段失败(2026-11-08 · 四个周日补跑同病 · 见 `needs_quote_pool`)。
    """
    try:
        from src.fetch.ifind_http import ths_get_data_volume

        pool = (ths_get_data_volume() or {}).get("QuotesDataStat") or {}
        usage, limit = int(pool.get("usage") or 0), int(pool.get("limit") or 0)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"morning_backfill · 读行情池失败 · 不跑要取行情的 vendor_heal · {e!s:.120}")
        return False
    return bool(limit) and limit - usage >= _HEAL_MIN_QUOTE_ROOM


def _heal_pool_shortfall(heal: dict[str, Any]) -> str | None:
    """这条覆盖重跑要用的配额池哪个不够 · 返一句说明;都够 ⇒ None(先核基础池 · 声明 `needs_quote_pool` 的再核行情池)."""
    if not _basic_pool_has_room():
        return f"基础池余量 < {_HEAL_MIN_BASIC_ROOM:,} 点(或读不到)"
    if heal.get("needs_quote_pool") and not _quote_pool_has_room():
        return f"行情池余量 < {_HEAL_MIN_QUOTE_ROOM:,} 点(或读不到 · `ifind_eod` 先取行情)"
    return None


@scheduled_job(
    trigger="cron",
    operation="morning_backfill",
    trading_day_only=True,
    # DEC-218 D1(2026-09-04):哨兵改 07:30 起(重启点 08:30),晨间 0-LLM 整体后移 ——
    # 本 job 是**第二道网**(第一道 = 19:47 `evening_backfill` 当晚补今天,赶在夜链读之前):管晚上持续断供、
    # 凌晨才恢复的,以及 T+1 才发的表(南向 / 两融 / 商品基差 · 见 `_BACKFILL_TABLES` 头注释),
    # 必须跑在 07:30 哨兵**之前**。重大变更需用户当场拍板。
    hour=6,
    minute=30,
    day_of_week="mon-fri",
)
def job_morning_backfill() -> dict[str, object]:
    """每交易日 06:30 · 上一交易日的过期表兜底(第二道网)· 自动 invoke 已有 backfill 脚本.

    - 第一道网 = 19:47 `evening_backfill`(当晚补今天 · 夜链 20:08 证据包 / 研判场 / 庭读得到)
    - 本班补的是第一道网之后仍缺的(晚上持续断供、凌晨才恢复)+ T+1 才发的表 + tushare 回落行覆盖重跑
    - 表清单与各表重跑命令 = `_BACKFILL_TABLES`(单一真相)
    """
    today = today_cn()
    stale = _detect_stale_pg_tables(today)
    if not stale:
        logger.info("morning_backfill · no stale tables · skip")
        return {"backfilled": 0, "skipped_reason": "no-stale"}

    import re
    import subprocess

    backfilled: dict[str, Any] = {}
    failed_tables: list[str] = []
    ran_cmds: dict[tuple[str, ...], str] = {}
    for table, meta in stale.items():
        reason = meta["reason"]
        spec = meta["spec"]
        logger.warning(f"morning_backfill · {table} stale · {reason} · 自动 backfill")
        if meta.get("heal_dates"):
            # DEC-231 · 按日期逐个用 iFinD 重跑覆盖 tushare 回落行(同一写方一次写三张表)
            heal_runs: dict[str, Any] = {}
            for d in meta["heal_dates"]:
                hcmd = ["uv", "run", "python", "-m", *spec["vendor_heal"]["args"], d.isoformat()]
                try:
                    r = subprocess.run(
                        hcmd,
                        capture_output=True,
                        timeout=1800,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        check=False,
                    )
                    heal_runs[d.isoformat()] = {
                        "rc": r.returncode,
                        "tail": ((r.stdout or "") + (r.stderr or ""))[-300:],
                    }
                    if r.returncode != 0:
                        failed_tables.append(table)
                    elif spec["vendor_heal"].get("rederive"):
                        # #965 ②:那天的 iFinD 行换上了 ⇒ 用兜底行算出的派生行跟着重算(幂等 upsert)
                        heal_runs[d.isoformat()]["rederive"] = _rederive_after_heal(
                            list(spec["vendor_heal"]["rederive"]), d
                        )
                except Exception as e:  # noqa: BLE001
                    heal_runs[d.isoformat()] = {"exception": f"{type(e).__name__}: {e!s:.150}"}
                    failed_tables.append(table)
            backfilled[table] = {"vendor_heal": heal_runs}
            continue
        # 真生产 backfill 走 subprocess invoke 已有脚本(避免直接 import side effect)
        cmd: list[str] = ["uv", "run", "python", spec["script"], *spec["args"]]
        # 同一写方多表(如 ifind_eod 写 daily_quotes / daily_basic_daily)同日都过期 ⇒ 只跑一次(不重复计费)
        # 成败以跑完后的过期复检为准(下方 still_stale)
        if (prior := ran_cmds.get(tuple(cmd))) is not None:
            backfilled[table] = {"same_run_as": prior}
            if prior in failed_tables:
                failed_tables.append(table)
            continue
        ran_cmds[tuple(cmd)] = table
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=1800,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            tail = ((result.stdout or "") + (result.stderr or ""))[-800:]
            counts = re.findall(r"(?:ok|upserted|total)=(\d+)\D{1,20}fail=(\d+)", tail)
            ok_n, fail_n = (int(counts[-1][0]), int(counts[-1][1])) if counts else (None, None)
            entry: dict[str, Any] = {
                "rc": result.returncode,
                "ok": ok_n,
                "fail": fail_n,
                "stdout_tail": tail[-500:],
            }
            if result.returncode != 0 or (ok_n == 0 and (fail_n or 0) > 0):
                entry["backfill_failed"] = True
                failed_tables.append(table)
                logger.error(
                    f"morning_backfill · {table} FAKE-OK/FAIL · "
                    f"rc={result.returncode} ok={ok_n} fail={fail_n}"
                )
            else:
                logger.info(
                    f"morning_backfill · {table} done · rc={result.returncode} ok={ok_n} fail={fail_n}"
                )
            backfilled[table] = entry
        except Exception as e:  # noqa: BLE001
            logger.error(
                f"morning_backfill · {table} subprocess failed · {type(e).__name__}: {e!s:.150}"
            )
            backfilled[table] = {"exception": str(e)}
            failed_tables.append(table)

    # 真相复检:跑完重测 stale(与各脚本日志格式解耦的兜底 · 无 ok=/fail= 行的脚本也兜住)
    still_stale = sorted(set(_detect_stale_pg_tables(today)) & set(stale))
    out: dict[str, object] = {"stale_tables": list(stale.keys()), "backfilled": backfilled}
    if failed_tables or still_stale:
        # 裸 error 键 → registry._detect_soft_fail 第三类(DEC-123 §3.4)→ alert_job_soft_fail 飞书
        out["error"] = (
            f"morning_backfill 假成功检出 · failed={sorted(set(failed_tables))} "
            f"still_stale={still_stale}"
        )
    return out


@scheduled_job(
    trigger="cron",
    operation="evening_backfill",
    trading_day_only=True,
    # 2026-10-16用户点出 06:30 晨班是 akshare 时代的时点:这些表的主读者是夜链(20:08 证据包 → 研判场 →
    # 研判场完成后重建 → 庭),晨班补上时夜链已拿缺数据跑完。
    # 🔴 19:47(同日 19:55 → 19:47 · 同分钟依赖全表扫描抓到):本班 12 张表的写方最晚是 19:45 涨停池兜底;而 19:56 起
    #    下游就开跑(大盘环境重建 19:56 · 个股博弈 19:57 · …… · 主驱动 / 一致看多 / 环节谱 20:05 · 证据包 20:08)——
    #    19:55 补跑到一半下游就读了。19:47 给重跑留 7 分钟以上(各写方实测秒级 · 日线约 20 秒 · 资金流约 9 秒)。
    hour=19,
    minute=47,
    day_of_week="mon-fri",
)
def job_evening_backfill() -> dict[str, object]:
    """每交易日 19:47 · **今天**的过期表兜底(第一道网)· 缺哪张就在进程内重跑它当天的写方.

    - 只看 `_BACKFILL_TABLES` 里带 `evening_op` 的表(入选口径见该清单头注释)
    - 同一个写方多张表同时缺 ⇒ 只跑一次;调的是写方原函数(不经调度包装 ⇒ 不重复发它自己的软失败卡,
      成败统一由本班跑完后的过期复检判,仍缺 ⇒ 一张软失败卡 · 次晨 06:30 晨班再补)
    """
    from src.scheduler.registry import collect_registered

    today = today_cn()
    stale = _detect_stale_pg_tables(today, evening=True)
    if not stale:
        logger.info("evening_backfill · 当天各表齐 · skip")
        return {"rerun": 0, "skipped_reason": "no-stale"}

    jobs = {j.operation: j for j in collect_registered(include_disabled=True)}
    ran: dict[str, Any] = {}
    failed_ops: list[str] = []
    for table, meta in stale.items():
        op = str(meta["spec"]["evening_op"])
        logger.warning(f"evening_backfill · {table} 缺今天的行 · {meta['reason']} · 重跑 {op}")
        if op in ran:
            continue
        job = jobs.get(op)
        if job is None:
            ran[op] = {"missing_job": True}
            failed_ops.append(op)
            continue
        raw = getattr(job.func, "__wrapped__", job.func)
        try:
            res = raw()
            ran[op] = res if isinstance(res, dict) else {"result": str(res)[:200]}
        except Exception as e:  # noqa: BLE001 · 一个写方失败不挡其余写方
            ran[op] = {"exception": f"{type(e).__name__}: {e!s:.150}"}
            failed_ops.append(op)

    # 真相复检:成败以跑完后今天的行到没到为准(写方返回值格式各异)
    still_stale = sorted(set(_detect_stale_pg_tables(today, evening=True)) & set(stale))
    out: dict[str, object] = {"stale_tables": sorted(stale), "rerun": ran}
    if failed_ops or still_stale:
        out["error"] = (
            f"evening_backfill 当晚补跑后今天的行仍缺 · still_stale={still_stale} "
            f"failed_ops={sorted(set(failed_ops))} · 次晨 06:30 晨班再补"
        )
    return out


# ============================================================
# DEC-070 P0 · 8 个增量 fetch cron job(2026-05-18 ship)
# 对应 alembic 0016 · 写入 8 张高价值表 · 每天/每周增量更新
# ============================================================


def _southbound_from_tushare(days: int = 14) -> int:
    """南向净额 / 累计**头源** = tushare `moneyflow_hsgt.south_money`(DEC-216 ① · `pending_work #550` ①).

    2026-09-10 真调:`south_money` = 南向累计净买(亿),与 PG `cumulative_net_buy_yi` 09-08 / 09-09 逐位一致
    (54895.53 / 54932.73),相邻差 = PG `daily_net_buy_yi`(09-09 = 37.20)逐位一致。本函数只写这两列;
    akshare 那一段只在 tushare 失败 / 缺行时补这两列的空格(COALESCE 让位)。tushare 不给的买入 / 卖出成交额
    与恒指四列 2026-11-23 起停写(DEC-339 · 列与历史值不动)。返写入行数(窗口首行无前值不写)。
    """
    from src.fetch.tushare_supplement import _ensure_pro

    end = today_cn()
    start = end - timedelta(days=days)
    try:
        df = _ensure_pro().moneyflow_hsgt(
            start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d")
        )
    except Exception as e:  # noqa: BLE001 · 头源失败 ⇒ akshare 全列写(它的 COALESCE 会填空格)
        logger.warning(
            f"fetch_southbound_flow_eod · tushare 头源失败 · {type(e).__name__}: {e!s:.120}"
        )
        return 0
    if df is None or df.empty:
        return 0
    rows = sorted(df.to_dict("records"), key=lambda r: str(r.get("trade_date") or ""))
    prev: float | None = None
    n = 0
    with db_session() as conn:
        for r in rows:
            cum = _safe_float_or_none(r.get("south_money"))
            raw_d = str(r.get("trade_date") or "")
            if cum is None or len(raw_d) != 8:
                prev = None
                continue
            daily = (cum - prev) if prev is not None else None
            prev = cum
            if daily is None:
                continue
            d = date_type.fromisoformat(f"{raw_d[:4]}-{raw_d[4:6]}-{raw_d[6:8]}")
            conn.execute(
                """
                INSERT INTO southbound_flow_daily (snapshot_date, daily_net_buy_yi, cumulative_net_buy_yi)
                VALUES (%s, %s, %s)
                ON CONFLICT (snapshot_date) DO UPDATE SET
                    daily_net_buy_yi = EXCLUDED.daily_net_buy_yi,
                    cumulative_net_buy_yi = EXCLUDED.cumulative_net_buy_yi
                """,
                (d, daily, cum),
            )
            n += 1
    return n


@scheduled_job(
    trigger="cron",
    operation="fetch_southbound_flow_eod",
    trading_day_only=True,
    minute="35",
    hour="16,21",
    day_of_week="mon-fri",
)
def job_fetch_southbound_flow_eod() -> dict[str, object]:
    """每个交易日 16:35 / 21:35 · 写 southbound_flow_daily(DEC-070 P0.3 · `#550` ① tushare 作头 · akshare 补空格)

    21:35 那班(2026-10-26 夜补):16:35 时两个源都还没有当日行(10-20 ~ 10-23 的当日行全是次晨 06:30
    `morning_backfill` 写的 · 10-26 21:0x 现查东财已有)⇒ 00:01 夜链现查南向读到的是上一交易日。幂等 upsert,重跑无副作用。

    🪦 DEC-339(2026-11-23 ·用户(略)):akshare 这一次调用**留着**,只为净额 / 累计两列的备源 ——
    tushare 失败或缺当日行时由它补空格(冲突时 COALESCE 让位 tushare);原先它另补的买入 / 卖出成交额(无读方)
    与恒指两列(近 60 日只 14.3% 有值 · 恒指另有 `benchmark_quotes` 的 HSI 全量)停写,列与历史值不动。
    """
    import akshare as ak

    ts_n = _southbound_from_tushare()
    try:
        df, err = _safe_akshare_call(
            "fetch_southbound_flow_eod",
            lambda: ak.stock_hsgt_hist_em(symbol="南向资金"),
        )
        if err is not None or df is None or df.empty:
            return {"fetched": ts_n, "tushare_rows": ts_n, "akshare": "unavailable"}
        # 取最近 5 个交易日
        df = df.tail(5)
        upserted = 0
        with db_session() as conn:
            cur = conn.cursor()
            for _, r in df.iterrows():
                d = r.get("日期")
                if hasattr(d, "date"):
                    d = d.date()
                cur.execute(
                    """
                    INSERT INTO southbound_flow_daily
                    (snapshot_date, daily_net_buy_yi, cumulative_net_buy_yi)
                    VALUES (%s,%s,%s)
                    ON CONFLICT (snapshot_date) DO UPDATE SET
                        -- `#550` ①:净额 / 累计两列 tushare 作头,akshare 只补空格(COALESCE 让位)
                        -- 🪦 DEC-339(2026-11-23):买卖额与恒指四列停写 · 列与历史值不动
                        daily_net_buy_yi = COALESCE(southbound_flow_daily.daily_net_buy_yi, EXCLUDED.daily_net_buy_yi),
                        cumulative_net_buy_yi = COALESCE(southbound_flow_daily.cumulative_net_buy_yi, EXCLUDED.cumulative_net_buy_yi)
                    """,
                    (
                        d,
                        float(r.get("当日成交净买额") or 0) or None,
                        # SCAN2-3(2026-07-19)+ A22-P0-1 治本(2026-07-23 FIX-1):vendor
                        # 「历史累计净买额」单位=万亿港元 → ×1e4 归一为亿(列 _yi 口径)· 换算收敛到
                        # src/core/southbound_units.southbound_cum_to_yi 单一真相(同语义两处实现=
                        # 07-19 修复失效根因:backfill 第二写入路径漏改 · 每晨 morning_backfill 整表翻盘)
                        southbound_cum_to_yi(r.get("历史累计净买额")),
                    ),
                )
                upserted += 1
        logger.info(
            f"fetch_southbound_flow_eod ok · tushare_rows={ts_n} akshare_upserted={upserted}"
        )
        return {"fetched": upserted, "upserted": upserted, "tushare_rows": ts_n}
    except Exception as e:
        logger.error(f"fetch_southbound_flow_eod fail · {type(e).__name__}: {e!s:.150}")
        return {"fetched": 0, "error": str(e)}


def _pledge_pct_or_none(v: Any) -> float | None:
    """质押比例列 → float | None:NaN / inf / 空 / 0 一律 None(NaN 不许进库 · 见 `_run_share_pledge_fetch` 注释)."""
    f = _safe_float_or_none(v)
    return f or None


def _pledge_shares_or_none(v: Any) -> int | None:
    """质押股数列 → int | None:NaN / inf / 空 / 0 一律 None(与修前 `int(float(x or 0)) if x else None` 的有效读数一致)."""
    f = _safe_float_or_none(v)
    return int(f) if f else None


def _run_share_pledge_fetch() -> dict[str, object]:
    """share_pledge snapshot 抓取+upsert 核心(周任务 + 次日兜底重试共用 · DEC-162 P2-3 提取)."""
    import akshare as ak

    try:
        df, err = _safe_akshare_call(
            "fetch_share_pledge_weekly",
            lambda: ak.stock_gpzy_pledge_ratio_detail_em(),
        )
        # ⚠️ DEC-162 P2-3(2026-07-12)· 原 `err/空` 统一静默 return {fetched:0}(本周 em 单源 SSLError
        # 6/6 全失败却读作 executed successfully · 缺口至次周六无周内补跑)。区分显式化不再伪装 success:
        if err is not None:
            # 源真挂(em 单源 SSL/反爬 · retry 已用尽)· 返回含非空 `error` 键 → scheduler
            # _detect_soft_fail(DEC-123 C7)命中 → 推飞书软失败告警(治「原返 {fetched:0} 读作
            # executed successfully · 全失败静默」根因)· 叠加 share_pledge_history freshness
            # max_lag_td=7 兜底。后续增强建议(留主 Claude/用户拍板):挂周内一次性次日 akshare
            # 重试 job(参考 job_tushare_supplement_late_retry 新鲜度驱动模式)或加 ths 备源 →
            # 治「周内无补跑」根因(缺口至次周六)。
            logger.warning(
                f"fetch_share_pledge_weekly · 源失败零产出(非空窗)· 全失败不报 success · err={err}"
            )
            return {"fetched": 0, "status": "source_failed", "error": err}
        if df is None or df.empty:
            logger.warning("fetch_share_pledge_weekly · 源可达但返空 · fetched=0")
            return {"fetched": 0, "status": "empty"}
        today = today_cn()
        upserted = 0
        seq_counter: dict[tuple, int] = {}
        with db_session() as conn:
            cur = conn.cursor()
            for _, r in df.iterrows():
                code = str(r.get("股票代码") or "").zfill(6)
                holder = str(r.get("股东名称") or "")
                if not code or not holder:
                    continue
                key = (today, code, holder)
                seq_counter[key] = seq_counter.get(key, 0) + 1
                seq = seq_counter[key]
                cur.execute(
                    """
                    INSERT INTO share_pledge_history
                    (snapshot_date, code, name, holder_name, pledge_shares,
                     pledge_pct_of_holder, pledge_pct_of_total, pledgee_institution, seq)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (snapshot_date, code, holder_name, seq) DO UPDATE SET
                        pledge_shares = EXCLUDED.pledge_shares,
                        pledge_pct_of_holder = EXCLUDED.pledge_pct_of_holder,
                        pledge_pct_of_total = EXCLUDED.pledge_pct_of_total,
                        pledgee_institution = EXCLUDED.pledgee_institution
                    """,
                    (
                        today,
                        code,
                        str(r.get("股票简称") or ""),
                        holder,
                        _pledge_shares_or_none(r.get("质押股份数量")),
                        # 🔴 2026-10-31 · NaN → NULL(原 `float(x or 0) or None`:NaN 是真值 ⇒ 原样写成 PG 的 NaN,
                        #    每周 ~311 行 `pledge_pct_of_holder` = NaN;PG 里 NaN 大于任何数 ⇒ `ORDER BY` / `HAVING` / `MAX` 会把它置顶放行)
                        #    0 仍 → NULL(0 质押比例 = 无有效读数,与修前一致)
                        _pledge_pct_or_none(r.get("占所持股份比例")),
                        _pledge_pct_or_none(r.get("占总股本比例")),
                        str(r.get("质押机构") or ""),
                        seq,
                    ),
                )
                upserted += 1
        logger.info(f"fetch_share_pledge ok · upserted={upserted}")
        return {"fetched": upserted, "upserted": upserted}
    except Exception as e:
        logger.error(f"fetch_share_pledge fail · {type(e).__name__}: {e!s:.150}")
        return {"fetched": 0, "error": str(e)}


@scheduled_job(
    trigger="cron",
    operation="fetch_share_pledge_weekly",
    trading_day_only=False,  # 周末跑 · 上市公司质押每周快照足够
    minute="0",
    hour="20",
    day_of_week="sat",
)
def job_fetch_share_pledge_weekly() -> dict[str, object]:
    """每周六 20:00 · 写 share_pledge_history snapshot(DEC-070 P0.5)· 失败次日 retry 兜底(DEC-162 P2-3)"""
    return _run_share_pledge_fetch()


@scheduled_job(
    trigger="cron",
    operation="fetch_share_pledge_retry",
    trading_day_only=False,  # 质押周数据任何日可取 · 每日 20:45 跑(freshness gate 新鲜即 skip)
    minute="45",
    hour="20",
    # ⚠️ 每日跑(不限 day_of_week)· 周六 20:00 主任务后 20:45 若已新鲜则 skip · 失败当日即补(bonus)·
    #    (原 "sun-fri" 是环绕范围 sun=6>fri=4 · APScheduler 拒 → DEC-162 修正为每日 + freshness gate)
)
def job_fetch_share_pledge_retry() -> dict[str, object]:
    """DEC-162 P2-3 · share_pledge 周内兜底(治 em 单源全失败缺口至次周六).

    新鲜度驱动:share_pledge_history 最新 snapshot > 7 天(上周六未成功)→ em 兜底重跑 ·
    em 恢复即补(每晚 20:45 一次)· 已新鲜则 skip 不白刷 API ·
    与 21:30 tushare late_retry 同范式(晚于晚间发布 · 重试安全)。
    """
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("SELECT max(snapshot_date) AS mx FROM share_pledge_history")
        row = cur.fetchone()
    last = row["mx"] if row else None
    if last is not None and (today_cn() - last).days <= 7:
        logger.info(f"fetch_share_pledge_retry · 已新鲜(max={last})· skip(不白刷 API)")
        return {"status": "fresh", "skip": True}
    logger.warning(f"fetch_share_pledge_retry · 质押数据陈旧(max={last})· em 兜底重试")
    return _run_share_pledge_fetch()


#: tushare `stk_holdertrade.holder_type` → 人可读职务位(akshare 源本就没有职务列 · 三列源缺位见 job 头注)
_TS_HOLDER_TYPE = {"G": "高管", "P": "个人股东", "C": "公司股东"}


def _insider_from_tushare(start: date_type, end: date_type) -> int:
    """高管增减持**头源** = tushare `stk_holdertrade`(DEC-216 ① · `pending_work #550` ②).

    2026-09-10 真调 09-08~10 共 314 行:holder_name / holder_type / in_de(IN/DE)/ change_vol(股)/
    change_ratio / avg_price / after_share。单位:`change_shares` 列全表口径是**万股**(evidence_pack
    ×10000 还原)⇒ change_vol ÷ 1e4 四舍五入;`change_amount` = change_vol × avg_price(两者都在时)。
    键 (announce_date, code, holder_name, seq) 与 akshare 那份同一把,两家装得下。
    """
    from src.db.lhb_writer import _is_a_share_code
    from src.fetch.tushare_supplement import _ensure_pro

    try:
        df = _ensure_pro().stk_holdertrade(
            start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d")
        )
    except Exception as e:  # noqa: BLE001 · 头源失败 ⇒ akshare 全量写
        logger.warning(
            f"fetch_insider_trades_eod · tushare 头源失败 · {type(e).__name__}: {e!s:.120}"
        )
        return 0
    if df is None or df.empty:
        return 0
    n = 0
    seq_counter: dict[tuple[Any, ...], int] = {}
    with db_session() as conn:
        for r in df.to_dict("records"):
            code = str(r.get("ts_code") or "")[:6]
            raw_d = str(r.get("ann_date") or "")
            holder = str(r.get("holder_name") or "").strip()
            if not _is_a_share_code(code) or len(raw_d) != 8 or not holder:
                continue
            announce = date_type.fromisoformat(f"{raw_d[:4]}-{raw_d[4:6]}-{raw_d[6:8]}")
            key = (announce, code, holder)
            seq_counter[key] = seq_counter.get(key, 0) + 1
            in_de = str(r.get("in_de") or "").upper()
            change_type = "增持" if in_de == "IN" else "减持" if in_de == "DE" else in_de
            vol = _safe_float_or_none(r.get("change_vol"))
            avg = _safe_float_or_none(r.get("avg_price"))
            after = _safe_float_or_none(r.get("after_share"))
            conn.execute(
                """
                INSERT INTO insider_trades_history
                (announce_date, code, name, holder_name, holder_position,
                 change_type, change_shares, change_amount, avg_price,
                 hold_after_shares, seq)
                VALUES (%s, %s, COALESCE((SELECT s.name FROM stocks s WHERE s.code = %s), ''),
                        %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (announce_date, code, holder_name, seq) DO UPDATE SET
                    name = CASE WHEN insider_trades_history.name IS NULL OR insider_trades_history.name = ''
                                THEN EXCLUDED.name ELSE insider_trades_history.name END,
                    change_type = EXCLUDED.change_type,
                    change_shares = EXCLUDED.change_shares,
                    change_amount = COALESCE(EXCLUDED.change_amount, insider_trades_history.change_amount),
                    avg_price = COALESCE(EXCLUDED.avg_price, insider_trades_history.avg_price),
                    hold_after_shares = COALESCE(EXCLUDED.hold_after_shares, insider_trades_history.hold_after_shares),
                    holder_position = CASE
                        WHEN insider_trades_history.holder_position IS NULL OR insider_trades_history.holder_position = ''
                        THEN EXCLUDED.holder_position ELSE insider_trades_history.holder_position END
                """,
                (
                    announce,
                    code,
                    code,  # 名字从 stocks 表取(tushare 本接口不给简称);取不到留空由 akshare 段补
                    holder,
                    _TS_HOLDER_TYPE.get(str(r.get("holder_type") or "").upper(), ""),
                    change_type,
                    int(round(vol / 1e4)) if vol is not None else None,
                    (vol * avg) if (vol is not None and avg is not None) else None,
                    avg,
                    int(round(after / 1e4)) if after is not None else None,
                    seq_counter[key],
                ),
            )
            n += 1
    return n


@scheduled_job(
    trigger="cron",
    operation="fetch_insider_trades_eod",
    trading_day_only=True,
    minute="40",
    hour="17",
    day_of_week="mon-fri",
)
def job_fetch_insider_trades_eod() -> dict[str, object]:
    """每个交易日 17:40 · 全部增量(累积)· stock_ggcg_em 数据每日新 announce 自动追加(DEC-070 P0.6)

    🔴 **2026-09-08 治本(`pending_work #413`)· 本 job 此前每天返 `fetched=0` 且不抛错。**

    2026-09-08 真调 `ak.stock_ggcg_em(symbol='全部')` 拿到的**真实 16 列**:
    代码 / 名称 / 最新价 / 涨跌幅 / 股东名称 / **持股变动信息-增减**(值 = `'增持'`/`'减持'` **字符串**)/
    **持股变动信息-变动数量**(万股 · **恒正**)/ 持股变动信息-占总股本比例 / 持股变动信息-占流通股比例 /
    变动后持股情况-持股总数 / …-占总股本比例 / …-持流通股数 / …-占流通股比例 /
    **变动开始日** / **变动截止日** / **公告日**。

    旧实现四组列名**全部对不上**:
    ① `变动日期` / `公告日期` —— **都不存在** ⇒ `announce_d_raw is None` ⇒ `strptime('None')`
       抛 ValueError ⇒ **每一行走 `continue`** ⇒ `upserted=0`,而返回体里**没有 error 键**
       ⇒ `_detect_soft_fail` 收不到,freshness `sparse=True` 又让空窗合法 ⇒ **结构性静默**;
    ② 把 `持股变动信息-增减`(方向字符串)当**数量** `float()`;
    ③ `change_type` 靠 shares 符号推 —— 而真源变动数量**恒正**(全库 146,844 行零负数)
       ⇒ 就算走到这一步也会把**全部行**判成「增持」;
    ④ `持股变动信息-变动金额` / `成交均价` —— 都不存在。

    🔑 **库为什么还是活的、而且是对的**:06:30 `morning_backfill` 检出本表 stale 后
    subprocess 跑 `scripts/backfill_dec070_p0.py::backfill_insider_trades`,**那一份映射是对的**
    (它 2026-05-18 就真测过并把真列名写进了注释)。写入日期不规则(09-07 / 09-03 / 09-01 / 08-28 …)
    正是「靠 stale 兜底」的签名,不是日更。⇒ **两份镜像,一份对一份错,而错的那份是注册在册的生产 job。**

    ⇒ 本 job 现**直接复用回补脚本的那一个函数**(单一真相 · 不写第三份映射)。
    ⚠️ **`holder_position` / `change_amount` / `avg_price` 三列是源缺位不是映射错** ——
    `stock_ggcg_em` 没有职务 / 变动金额 / 成交均价这三列,任何映射都填不出来
    (登记原文说的 `stock_inner_trade_xq` 也不是本表的源)。🪦 DEC-339(2026-11-23):akshare 这一路
    只补行与名字,三列整列不写(插入留 NULL · 冲突不改)—— 三列只归 tushare 头源 `_insider_from_tushare`。

    🔴 **取数留在本函数、映射复用回补脚本** —— 两件事必须分开(2026-09-08 全量回归当场抓到):
    首版图省事直接调 `backfill_insider_trades()`(它自己取数),**当场打红两条 DEC-162 P2-2 的守卫** ——
    那一版契约要求 job 区分「**源真挂** ⇒ 返 `error` 键 ⇒ `_detect_soft_fail` 命中 ⇒ 推飞书软失败告警」
    与「**源可达但空**(公告披露滞后)⇒ `status='empty'` **无 error 键** ⇒ sparse 合法空窗不误报」,
    而回补脚本(CLI 用)对两者都返 0、分不出。⇒ 现在:`_safe_akshare_call` 与三分支留在这里,
    **列名映射只此一份**(`upsert_insider_trades_df`)。铁律 11 的活样本:那两条守卫红得对。
    """
    import akshare as ak

    # 🔴 DEC-216 ① 换头(`#550` ②):tushare `stk_holdertrade` 作头(近 4 日窗 · 幂等),akshare 补名字与漏行
    _today = today_cn()
    ts_n = _insider_from_tushare(_today - timedelta(days=4), _today)
    try:
        df, err = _safe_akshare_call(
            "fetch_insider_trades_eod",
            lambda: ak.stock_ggcg_em(symbol="全部"),
        )
        if err is not None:
            if ts_n > 0:
                # 头源已写 ⇒ akshare 挂只是「补行缺席」,不是零产出,不报 C7 软失败
                logger.warning(
                    f"fetch_insider_trades_eod · akshare 补行源挂({err!s:.80})· tushare 头源已写 {ts_n} 行"
                )
                return {"fetched": ts_n, "tushare_rows": ts_n, "status": "tushare_only"}
            # 源真挂(17:40 EOD 尖峰反爬 / SSL)· 返 error 键 → scheduler `_detect_soft_fail`(DEC-123 C7)
            # 命中 → 推飞书软失败告警。晨间 `morning_backfill` 仍兜底。
            logger.warning(
                f"fetch_insider_trades_eod · 源失败零产出(非空窗)· err={err} · "
                "已走 C7 软失败告警 + 晨间 morning_backfill 兜底"
            )
            return {"fetched": 0, "status": "source_failed", "error": err}
        if df is None or df.empty:
            # 源可达但空 = 公告披露滞后 / 当日无新增 ⇒ **合法空窗**,不许带 error 键(否则天天假警)
            logger.warning(
                "fetch_insider_trades_eod · 源可达但返空(公告发布滞后/当日无新增)· fetched=0 · "
                "次日 announce 补录 · 晨间 morning_backfill 兜底"
            )
            return {"fetched": 0, "status": "empty"}

        from scripts.backfill_dec070_p0 import upsert_insider_trades_df

        upserted = upsert_insider_trades_df(df)
        logger.info(
            f"fetch_insider_trades_eod ok · tushare_rows={ts_n} · akshare upserted={upserted}(复用唯一映射)"
        )
        return {"fetched": upserted + ts_n, "upserted": upserted, "tushare_rows": ts_n}
    except Exception as e:
        logger.error(f"fetch_insider_trades_eod fail · {type(e).__name__}: {e!s:.150}")
        return {"fetched": 0, "error": str(e)}


# ============================================================
# fetch_research_reports_eod · DEC-070 P0.7 + DEC-056 治本(2026-05-18用户钦定)
# ============================================================
# 真因:research_reports schema 0008 真核 真核 ship · 但 fetch task 真核 真核 真核 一直未 ship
# 治本:每日 22:00 拉全市场近 2 天东财研报 → INSERT ON CONFLICT (info_code) DO UPDATE
# cron 22:00 真因:研报真核 20:00-23:00 真发布 · 22:00 真核 大部分发布完
# trading_day_only=True · 周末研报 真核 真核 真核 真核 真核 通常周一晚集中
# 数据源:reportapi.eastmoney.com(公开 JSON · 需 Referer · 不需 Key)


_RESEARCH_REPORTS_API = "https://reportapi.eastmoney.com/report/list"
_RESEARCH_REPORTS_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
_RESEARCH_REPORTS_REFERER = "https://data.eastmoney.com/"
_RESEARCH_REPORTS_LOOKBACK_DAYS = 2  # 覆盖跨日延迟(今日新发 + 昨日补充)


def _fetch_research_reports_market_wide(lookback_days: int = 2) -> list[dict[str, Any]]:
    """直接调东财 reportapi · code='*' 拉全市场近 N 天研报 · 不依赖 MCP(MCP 真核 真核 真核 单股查询)

    返 list of dict · 每个 dict 含东财 raw 字段(stockCode/publishDate/orgSName/title/emRatingName...)
    异常 / 超时返 [] · caller 真核 写空数据(不阻塞 cron)
    """
    import requests

    session = requests.Session()
    session.headers.update(
        {"User-Agent": _RESEARCH_REPORTS_UA, "Referer": _RESEARCH_REPORTS_REFERER}
    )
    all_records: list[dict[str, Any]] = []
    max_pages = 20  # 防 runaway · **按天分片后**单 qType 单日远不到 20 页
    # ⚠️ DEC-117 §22 钦定(2026-06-06)· 阶段C 核:分页逻辑无 bug(live 30天10页迭代正确)·
    # 真根因 = 旧码只 qType="0" 个股研报 · 漏 qType=1 行业研报(最大类·北极星产业链核心)+
    # qType=2 策略报告(宏观/regime)→ 循环 qType 0/1/2 灌全 · tag _report_type(写库 report_type 列)
    # 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-117-*.md §22
    #
    # 🔴 ISSUE-0816R 治本(2026-08-17)· **按天分片抓**,不是把 max_pages 调大:
    # 旧码一次请求整个 [cutoff, 2030] 窗口再翻页,`20 页 × 100 = 2000` 是硬顶 ——
    # 那句注释的前提「单 qType 全市场研报通常 < 1000 行」对 qType=0 成立(90 天 1,145),
    # 对 qType=1/2 **不成立**(各 ≥2000)。真实后果已在库里看得见:90 天回补后
    # `research_reports` 里 industry 类最早只到 **2026-06-28**(≈49 天),而 stock 类到 05-18 ——
    # 窗口拉宽拿到的还是「最新那 2000 条」。
    # 调大 max_pages 只是把墙推远(且要把 5000 行拉进内存再聚合);按天分片则:
    # ① 每片天然远小于 2000 ⇒ 覆盖完整;② 单片触顶可被检出并如实告警(下面的 truncated_days)。
    # 🔴 2026-10-09(长假普查 A4):起点按交易日回看下沿(`lookback_floor`)—— 原「近 N 自然日」在国庆后首日只拉
    #    10-06 起,10-01~10-05 发布的研报永久缺(本 job 只在交易日跑);平常周与原口径相同。
    from src.calendar.trade_calendar import lookback_floor

    _t = today_cn()
    _lo = lookback_floor(_t, max(0, int(lookback_days)))
    days = [_lo + timedelta(days=i) for i in range((_t - _lo).days + 1)]
    truncated_days: list[str] = []
    try:
        for qtype, rtype in (("0", "stock"), ("1", "industry"), ("2", "strategy")):
            for day in days:
                iso = day.isoformat()
                for page in range(1, max_pages + 1):
                    params = {
                        "industryCode": "*",
                        "pageSize": "100",
                        "industry": "*",
                        "rating": "*",
                        "ratingChange": "*",
                        "beginTime": iso,
                        "endTime": iso,
                        "pageNo": str(page),
                        "fields": "",
                        "qType": qtype,
                        "orgCode": "",
                        "code": "*",
                        "rcode": "",
                        "p": str(page),
                        "pageNum": str(page),
                        "pageNumber": str(page),
                    }
                    r = session.get(_RESEARCH_REPORTS_API, params=params, timeout=30)
                    data = r.json()
                    rows = data.get("data") or []
                    if not rows:
                        break
                    for row in rows:
                        row["_report_type"] = rtype  # DEC-117 §22 · qType→report_type tag
                    all_records.extend(rows)
                    total_pages = data.get("TotalPage", 1) or 1
                    if page >= total_pages:
                        break
                    if page == max_pages:  # 单日单 qType 仍触顶 = 分片粒度不够 · 如实告警不静默
                        truncated_days.append(f"{rtype}@{iso}")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"_fetch_research_reports_market_wide · {type(e).__name__}: {e!s:.150}")
    if truncated_days:
        logger.warning(
            f"research_reports 分片仍触顶 {len(truncated_days)} 片(每片 {max_pages}×100)· "
            f"样本 {truncated_days[:5]} · 需再细分粒度,勿按返回条数算密度"
        )
    return all_records


@scheduled_job(
    trigger="cron",
    operation="fetch_research_reports_eod",
    trading_day_only=True,
    hour=21,
    minute=30,  # 21:30 · 现读方 = 22:50 增量包段1 + 研判场收工后重建(原 narrative_radar / sunday_briefing / evening 三任务均已退役)
    day_of_week="mon-fri",
)
def job_fetch_research_reports_eod() -> dict[str, object]:
    """每日 21:30 · 拉全市场近 2 天东财研报 → research_reports 表

    ⚠️ 2026-05-18 治本(用户钦定 · DEC-070 P0.7 schema 真核 ship 起 0 行)
    数据源:reportapi.eastmoney.com(MCP get_research_reports 真核 真核 真核 单股 · 这里 code='*' 拉全市场)
    cron 22:00 真因:研报真核 20:00-23:00 真发布 · 22:00 真核 大部分入库
    PK info_code · ON CONFLICT DO UPDATE(rating / EPS predict 真核 真核 可能跨日修订)

    业务价值:
    - skill-13/14/19 启动覆盖 + 财报研究 必读
    - skill-83 共识反转 / 评级跳变 真核 真核 实时监控
    - 共识 EPS 来源(skill-16 估值锚)
    """
    today = today_cn()
    records = _fetch_research_reports_market_wide(lookback_days=_RESEARCH_REPORTS_LOOKBACK_DAYS)
    if not records:
        logger.info("fetch_research_reports_eod · 0 records · 跳过 PG 写入")
        return {"fetched": 0, "skipped_reason": "no-records"}
    out = upsert_research_report_records(records)
    logger.info(f"fetch_research_reports_eod ok · today={today} · {out}")
    return out


def upsert_research_report_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    """东财 raw 研报记录 → `research_reports` upsert(幂等).

    ⚠️ ISSUE-0816F 治本(2026-08-16)· **从 job 体里抽出来** —— 一次性回补需要用**同一段** SQL,
    而复制一份 SQL 出去回补正是「同一概念两份实现」(本轮已栽过 5 次)。
    """
    upserted = 0
    skipped_no_info_code = 0
    skipped_bad_date = 0
    try:
        with db_session() as conn:
            cur = conn.cursor()
            for rec in records:
                info_code = rec.get("infoCode")
                if not info_code:
                    skipped_no_info_code += 1
                    continue
                code = str(rec.get("stockCode") or "").zfill(6)
                pub_dt_str = (rec.get("publishDate") or "")[:10]
                try:
                    pub_d = datetime.fromisoformat(pub_dt_str).date()
                except (ValueError, TypeError):
                    skipped_bad_date += 1
                    continue
                org = str(rec.get("orgSName") or rec.get("orgName") or "")[:200]
                title = str(rec.get("title") or "")[:500]
                rating = rec.get("emRatingName")
                rating_change = rec.get("emRatingChange")
                # 🔴 DEC-261 F3 D-3(2026-10-02):东财 `emRatingChange` 实测 12,175 行全空 ⇒ 按同券商同票上一份评级派生
                #    (首次 / 维持 / 上调 / 下调 · 词表 `research_reports.RATING_RANK`);接口给了值仍以接口为准
                if (rating_change is None or str(rating_change).strip() == "") and rating:
                    from src.db.research_reports import derive_rating_change, previous_rating

                    try:
                        rating_change = derive_rating_change(
                            previous_rating(conn, code, org, pub_d), rating
                        )
                    except Exception as e:  # noqa: BLE001 · 派生失败只 warning,不影响研报落库
                        logger.warning(
                            f"research_reports · rating_change 派生失败 {code}/{org} · {type(e).__name__}: {e!s:.80}"
                        )
                        rating_change = None
                # ⚠️ ISSUE-0816F 治本(2026-08-16)· 东财 reportapi **按 qType 用不同字段名放行业**:
                #   qType=0 个股 → `indvInduName`('软件开发')· `industryName` 恒空
                #   qType=1 行业 → `industryName`('IT服务Ⅱ')· `indvInduName` **恒空**  ← 旧码只读前者
                #   qType=2 策略 → 两者皆空(策略报告本就无行业 · 正确)
                # 后果:`report_type='industry'` 近 90 天 **2,953 行 industry 100% 空**,
                # 而 ICR spec §Phase 0a 把「按 industry 聚合行业研报密度」当作**判新主线崛起的
                # 三根支柱之一** ⇒ 那根支柱一直架在空数据上,且**没有任何东西会报**
                # (返回条数照常有,只有字段是空的 —— 下游把条数当密度用就看不出来)。
                # 🔴 真调 API 确认过字段名,不是照名字猜(铁律 12)。
                industry = rec.get("indvInduName") or rec.get("industryName")

                def _to_decimal(v: Any) -> float | None:
                    if v is None or v == "":
                        return None
                    try:
                        f = float(v)
                        return None if f != f else f
                    except (TypeError, ValueError):
                        return None

                eps_this = _to_decimal(rec.get("predictThisYearEps"))
                eps_next = _to_decimal(rec.get("predictNextYearEps"))
                eps_two = _to_decimal(rec.get("predictNextTwoYearEps"))
                report_type = str(rec.get("_report_type") or "stock")  # DEC-117 §22
                cur.execute(
                    """
                    INSERT INTO research_reports
                    (info_code, code, publish_date, org, title, rating, rating_change,
                     industry, eps_predict_this_year, eps_predict_next_year, eps_predict_two_year,
                     report_type)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (info_code) DO UPDATE SET
                        rating = EXCLUDED.rating,
                        rating_change = EXCLUDED.rating_change,
                        -- ⚠️ ISSUE-0816F 第二半(2026-08-16)· `industry` 原**不在 DO UPDATE 列表里**
                        --   ⇒ 上面那行字段名修好之后,重拉也修不好已存在的 2,953 行(回补静默无效)。
                        --   COALESCE(NULLIF(...)) :新值为空时保留旧值,**不许用空串覆盖已有标签**
                        --   (qType=2 策略报告两个字段都空,直接赋值会把它们本就正确的空写回,
                        --    但对 stock 行若某次抓取缺字段,就会把真标签擦掉)。
                        industry = COALESCE(NULLIF(EXCLUDED.industry, ''), research_reports.industry),
                        eps_predict_this_year = EXCLUDED.eps_predict_this_year,
                        eps_predict_next_year = EXCLUDED.eps_predict_next_year,
                        eps_predict_two_year = EXCLUDED.eps_predict_two_year,
                        report_type = EXCLUDED.report_type
                    """,
                    (
                        info_code,
                        code,
                        pub_d,
                        org,
                        title,
                        rating,
                        rating_change,
                        industry,
                        eps_this,
                        eps_next,
                        eps_two,
                        report_type,
                    ),
                )
                upserted += 1
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"fetch_research_reports_eod · PG insert failed · {type(e).__name__}: {e!s:.150}"
        )
        return {
            "fetched": len(records),
            "upserted": upserted,
            "pg_insert_failed": True,
        }
    return {
        "fetched": len(records),
        "upserted": upserted,
        "skipped_no_info_code": skipped_no_info_code,
        "skipped_bad_date": skipped_bad_date,
    }


# ============================================================
# fetch_cls_telegraph_5min · DEC-056 治本(2026-05-18用户钦定)
# ============================================================
# 真因:cls_telegraph schema 0008 ship · MCP get_cls_telegraph 真核 真核 真核 真核 真核 LLM 可调 · 但 fetch cron 真核 真核 真核 一直未 ship
# 治本:5 min interval 拉 ak.stock_info_global_cls 全部 → INSERT ON CONFLICT (title_hash, publish_ts) DO NOTHING
# trading_day_only=False · 24/7(财联社夜间也有重磅电报)
# 业务价值:skill-72/88/90 实时感知 + Hook 关键词扫库


_CLS_TG_KEYWORDS: list[str] = [
    # 投资真核 真核 真核 关键词(粗粒度匹配 · matched_keywords 字段)
    "降准",
    "降息",
    "央行",
    "政治局",
    "国常会",
    "证监会",
    "中央",
    "人大",
    "国务院",
    "美联储",
    "鲍威尔",
    "加息",
    "FOMC",
    "通胀",
    "CPI",
    "PPI",
    "PMI",
    "牛市",
    "熊市",
    "暴涨",
    "暴跌",
    "涨停",
    "跌停",
    "千股涨停",
    "千股跌停",
    "重磅",
    "突发",
    "紧急",
    "停牌",
    "复牌",
    "退市",
]


_DYNAMIC_KW_TTL_S = 1800.0  # 30 分钟(持仓/方向是慢变量 · 别每 5 分钟查一次库)
_DYNAMIC_KW_CACHE: dict[str, Any] = {"at": 0.0, "kws": []}


def _dynamic_watch_keywords() -> list[str]:
    """持仓 + active 方向 key_stocks 的中英文名(TTL 缓存 · 读失败降级空表不阻断).

    英文名 = `config/news_entity_aliases.yaml` 审核简称(DEC-230 §6.23 起单一真相 ·
    原本文件内 7 只票的手写别名表已并入)。
    """
    now = time.time()
    if now - float(_DYNAMIC_KW_CACHE["at"]) < _DYNAMIC_KW_TTL_S:
        return list(_DYNAMIC_KW_CACHE["kws"])
    kws: list[str] = []
    try:
        from src.fetch.news_entities import aliases_by_code

        en_aliases = aliases_by_code()
        with db_session() as conn:
            rows = conn.execute(
                "SELECT h.code AS code, COALESCE(s.name, h.name) AS name FROM holdings h "
                "LEFT JOIN stocks s ON s.code = h.code WHERE h.closed_at IS NULL"
            ).fetchall()
            for r in rows:
                code = str(r["code"] or "")
                if r["name"]:
                    kws.append(str(r["name"]))
                kws.extend(en_aliases.get(code, []))
            drows = conn.execute(
                "SELECT key_stocks FROM active_directions WHERE status = 'active'"
            ).fetchall()
            for d in drows:
                for ks in d["key_stocks"] or []:
                    if not isinstance(ks, dict):
                        continue
                    if ks.get("name"):
                        kws.append(str(ks["name"]))
                    kws.extend(en_aliases.get(str(ks.get("code") or ""), []))
    except Exception as e:  # noqa: BLE001 · 动态关键词读失败 → 降级静态表(不阻断快讯入库)
        logger.warning(f"cls_telegraph · 动态关键词构建失败 · {type(e).__name__}: {e!s:.120}")
        return []
    out = [k for k in dict.fromkeys(kws) if k and len(k) >= 2]
    _DYNAMIC_KW_CACHE.update({"at": now, "kws": out})
    return out


def _match_cls_keywords(title: str, content: str = "", extra: list[str] | None = None) -> list[str]:
    """从 title + content 匹配静态词表 ∪ **动态持仓/方向名**(DEC-173)· 返命中 list(去重)"""
    text = f"{title}\n{content or ''}"
    table = [*_CLS_TG_KEYWORDS, *(extra or [])]
    matched = [kw for kw in table if kw in text]
    return list(dict.fromkeys(matched))  # 顺序去重


def _extract_stock_codes_from_text(text: str) -> list[str]:
    """从文本里抽 A 股代码(6 位数字 · 不含期货 / 港股 / 美股)· 简化版 regex"""
    import re

    if not text:
        return []
    # 匹配 6 位数字 · 后跟 .SH/.SZ/.BJ 或 SH/SZ/BJ/沪/深/京 标识 · 或括号 (000001)
    pattern = r"(?:\(|（|sh|sz|bj|SH|SZ|BJ)?\b(\d{6})\b(?:\.(?:SH|SZ|BJ|sh|sz|bj))?\)?"
    matches = re.findall(pattern, text)
    valid = []
    for m in matches:
        # 过滤明显非 A 股(00/30/60/68 开头)
        if m[0] in ("0", "3", "6") and len(m) == 6:
            valid.append(m)
    return list(dict.fromkeys(valid))  # 去重


# ============================================================
# DEC-161 D3 · 简称→代码 抽码断层修复(2026-07-11 ·用户拍板)
# ============================================================
# 真因(§1.4 取证):财联社快讯用简称不写显式数字代码 · _extract_stock_codes_from_text 正则
#   只抓 6 位数字 → 近 14 天盘中快讯 matched_codes 填充率仅 0.54%(42/6513 真核 · 2026-07-11)。
# 治本:用 PG stocks.name(A 股简称 = 官方短名)精确子串匹配补抽 · 填充率 0.64%→33%(真核)。
# 精度守卫(闸门12 精神「不猜」· 真核 2×20 抽样零错码):
#   ① 同名多码 / 名长 <3 → 歧义跳过(min_name_len=3 治通名短词误报)
#   ② 短名(≤3 字)是另一股票简称真子串 → 歧义跳过(如 简称互为前缀)
#   ③ curated 通名/平台名黑名单(机器人/太阳能/同花顺 类简称=常用词或数据源署名 · 高误报)
#   ④ 左边界守卫:名字须"起头"(前一字符非 CJK 或串首)· 治 国新能源⊂中国新能源 类嵌入误报
#   ⑤ 最长匹配优先 + span 消费(内嵌短名归并到长名)· 单条最多 20 码(防收评/板块综述爆量)
# 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §5 D3

# curated 通名/平台名黑名单(白名单人工核 · 简称=常用词或数据源署名 → 高误报 · 不猜)·
# 绿层可扩(改后 scheduler 重启生效)· 只收"名字本身即常用词/平台署名"的少数股票。
_A_SHARE_NAME_BLOCKLIST: frozenset[str] = frozenset(
    {
        "机器人",  # 300024 · "人形机器人/机器人"充斥机器人题材新闻
        "太阳能",  # 000591 · "太阳能"能源新闻通名
        "线上线下",  # 300959 · "线上线下"常用短语
        "新里程",  # 002219 · "新里程碑"短语
        "农产品",  # 000061 · "农产品"通名
        "同花顺",  # 300033 · 数据平台署名("同花顺数据显示")
        "东方财富",  # 300059 · 数据平台署名("东方财富Choice")
        "大智慧",  # 601519 · 数据平台署名 + 通名
        "人民网",  # 603000 · 新闻源署名("据人民网")
        "新华网",  # 603888 · 新闻源署名
    }
)

_NAME_MATCH_MIN_LEN = 3  # 名长 <3 → 歧义跳过(2 字通名误报率高)
_NAME_MATCH_MAX_CODES = 20  # 单条快讯最多抽 20 码(位置序 · 标题在前 · 防收评/综述爆量)
_NAME_INDEX_TTL_S = 21600.0  # 简称索引缓存 6h(stocks 表慢变 · 到期后下轮 fetch 重建)


@dataclass(frozen=True)
class _NameCodeIndex:
    """简称→代码索引(不可变 · 纯数据)· build_name_code_index 产出 · extract_codes_by_name 消费."""

    name_to_code: dict[str, str]  # 无歧义简称 → 代码
    ambiguous_names: frozenset[str]  # 跳过的歧义名(同名多码 / 过短 / 前缀子串 / 黑名单)· 供观测
    sorted_names: tuple[str, ...]  # 无歧义简称 · 按名长降序(最长匹配优先)


def build_name_code_index(
    rows: list[tuple[str, str]],
    *,
    min_name_len: int = _NAME_MATCH_MIN_LEN,
    blocklist: frozenset[str] = _A_SHARE_NAME_BLOCKLIST,
) -> _NameCodeIndex:
    """纯函数 · (code, name) 列表 → 无歧义简称索引(易单测 · 0 DB).

    歧义(不进映射 · 进 ambiguous_names 供观测):
    - 同名多码(name→>1 code)· 名长 < min_name_len · blocklist 命中
    - 短名(≤3 字)是另一股票简称的真子串(standalone 无法判定该指谁 → 不猜)
    """
    name_codes: dict[str, set[str]] = {}
    for code, name in rows:
        n = (name or "").strip()
        if not n or not code:
            continue
        name_codes.setdefault(n, set()).add(code)
    all_names = list(name_codes)
    ambiguous: set[str] = set(blocklist)
    for n, codes in name_codes.items():
        if len(codes) > 1:  # 同名多码 = 歧义
            ambiguous.add(n)
        if len(n) < min_name_len:  # 过短 = 高误报
            ambiguous.add(n)
    # 前缀子串歧义:短名(≤3 字)是另一股票简称的真子串 → standalone 出现无法判定(不猜)·
    # 只查 ≤3 字短名(长名内嵌由抽取期最长匹配处理 · 且长名内嵌本就是真引用)· O(短名×全名)。
    for n in [x for x in all_names if len(x) <= 3 and x not in ambiguous]:
        if any(n != m and n in m for m in all_names):
            ambiguous.add(n)
    name_to_code = {n: next(iter(cs)) for n, cs in name_codes.items() if n not in ambiguous}
    sorted_names = tuple(sorted(name_to_code, key=len, reverse=True))
    return _NameCodeIndex(name_to_code, frozenset(ambiguous), sorted_names)


def _is_cjk_char(ch: str) -> bool:
    """单字符是否 CJK 统一表意文字(左边界守卫用)."""
    return "一" <= ch <= "鿿"


_GENERIC_RIGHT_SUFFIXES = ("板块", "概念", "指数", "行业", "产业")
_YE_INDUSTRY_AFTER = (
    "总",
    "产",
    "值",
    "增",
    "链",
)  # 建筑业总产值/业增加值/业链=行业统计 → 拒;业绩/业务保留


def _right_boundary_ok(text: str, end: int) -> bool:
    """名字右邻是否非「行业/板块通名延续」(左边界守卫的对称补 · DEC-162 P2-8)."""
    rest = text[end:]
    if not rest:
        return True
    if any(rest.startswith(suf) for suf in _GENERIC_RIGHT_SUFFIXES):
        return False
    return not (rest[0] == "业" and len(rest) > 1 and rest[1] in _YE_INDUSTRY_AFTER)


# 🔴 ISSUE-0816A(2026-08-17)· 研报发布方 ≠ 新闻主体 · **券商股是系统性受害者**
# 「简称在文本里出现 ⇒ 命中」分不清**主语**和**消息来源**,而「XX证券研报称……」这个句式
# 天然把券商名放进每一条它发的研报里。
# 全局占比看着不痛(30/13,114 = 0.23%),**但那是错的分母** —— 按票看才是真伤害:
#   601995 中金公司 15/33 = **45.5%** · 601696 中银证券 1/2 = 50% · 601881 中国银河 3/11 = 27.3%
#   · 601878 浙商证券 25% · 601108 财通证券 14.3%(近 30 天真核 · 2026-08-17)
# ⇒ 持有或研究任何券商股时,它证据包里近一半「关于它的新闻」其实是**它发的研报**。
#
# 判据取「**全部出现位置都是研报署名**」而不是「任一位置」:同一条快讯里券商既发研报又被点评时
# (如「中信证券涨停,中信证券研报称…」)必须保留。实测该判据 20 条人核 **20/20 全对**。
# ⚠️ **刻意不做的两件事**(先量化再选 · 别照第一直觉改):
#   ① 不用「机构名 + 冒号」当判据 —— 实测唯一命中是「罗博特科: 公司未从任何客户处获得…」,
#      那是**公司自述**,砍掉就错杀;② 不做「金融机构后缀 + 发言人冒号」—— 增量实测 **0 条**
#      (机构简称 `中金公司`/`中信建投` 本就不以「证券」结尾,规则加了也不触发)。
# ⚠️ 已知残留(如实登记):金融类简称命中共 499 条(3.8%),本规则只拿下其中约 6% ——
#   剩下的多是「机构名 + 分析师姓名 + 冒号」与正文泛引,没有不误伤公司自述的安全判据。
# 中间只允许 CJK(职务/机构后缀/人名),不允许任何标点 —— 标点即断开,防「中信证券涨停;中信证券研报称」
# 这种「既是主体又是来源」的句子被后半句带走(单测 test_issue0816a_mixed_subject_and_source 钉住)。
_RESEARCH_ATTRIBUTION_RE = re.compile(
    r"^[一-龥]{0,10}?(研报|研究所|策略会|电话会议纪要|首席经济学家|首席策略|分析师团队)"
)


def _is_research_attribution(text: str, end: int) -> bool:
    """text[end:] 是否为「研报署名」延续 ⇒ 该处的名字是**消息来源**不是新闻主体."""
    return bool(_RESEARCH_ATTRIBUTION_RE.match(text[end:]))


def extract_codes_by_name(
    text: str, index: _NameCodeIndex, *, cap: int = _NAME_MATCH_MAX_CODES
) -> list[str]:
    """纯函数 · 按简称精确匹配从 text 抽 A 股代码(0 DB · 易单测).

    - 最长匹配优先 + span 消费:长名先匹配并占位 · 内嵌短名(在已占 span 内)跳过。
    - 左边界守卫:名字左邻为 CJK 字符 → 跳过(治 国新能源⊂中国新能源 类嵌入误报)。
    - **研报署名守卫(ISSUE-0816A)**:某名的**全部**有效出现位置都是「XX研报称/研究所/首席…」
      句式 ⇒ 它是消息来源不是主体,不出码(span 照常消费,不影响内嵌短名的判定)。
    - 结果按首次出现位置排序(标题在 content 前 → 标题股优先)· 截 cap 条(防综述爆量)。
    """
    if not text:
        return []
    hits: list[tuple[int, str]] = []
    seen: set[str] = set()
    consumed: list[tuple[int, int]] = []
    for name in index.sorted_names:  # 已按名长降序
        start = 0
        subject_pos: int | None = None  # 首个「非研报署名」出现位置(None = 全是署名)
        matched_any = False
        while True:
            i = text.find(name, start)
            if i < 0:
                break
            end = i + len(name)
            left_ok = i == 0 or not _is_cjk_char(text[i - 1])
            right_ok = _right_boundary_ok(text, end)  # DEC-162 P2-8 · 通名前缀误配守卫
            if left_ok and right_ok and not any(i < e and s < end for s, e in consumed):
                matched_any = True
                if subject_pos is None and not _is_research_attribution(text, end):
                    subject_pos = i
                consumed.append((i, end))
            start = end
        if matched_any and subject_pos is not None:
            code = index.name_to_code.get(name)
            if code and code not in seen:
                hits.append((subject_pos, code))
                seen.add(code)
    hits.sort(key=lambda t: t[0])  # 首次出现位置序(标题在前)
    return [c for _, c in hits[:cap]]


# 进程内简称索引缓存(TTL 6h · 改后随 fetch 重建 · scheduler 重启即清)
_name_index_cache: _NameCodeIndex | None = None
_name_index_loaded_at: float = 0.0


def _get_name_code_index() -> _NameCodeIndex:
    """取简称→代码索引(TTL 缓存)· 读 PG stocks A 股名 · 读失败降级(旧缓存 / 空索引).

    读失败不冒泡:抽码是 matched_codes 增益路 · 失败退回仅显式代码正则(现状行为)· 不阻塞落库。
    """
    global _name_index_cache, _name_index_loaded_at
    now = time.time()
    if _name_index_cache is not None and (now - _name_index_loaded_at) < _NAME_INDEX_TTL_S:
        return _name_index_cache
    try:
        with (
            db_session() as conn,
            conn.execute("SELECT code, name FROM stocks WHERE market IN ('SH','SZ','BJ')") as cur,
        ):
            rows = [(str(r["code"]), str(r["name"] or "")) for r in cur.fetchall()]
        _name_index_cache = build_name_code_index(rows)
        _name_index_loaded_at = now
        logger.info(
            f"cls_telegraph 简称索引重建 · stocks={len(rows)} "
            f"unambiguous={len(_name_index_cache.name_to_code)} "
            f"ambiguous={len(_name_index_cache.ambiguous_names)}"
        )
    except Exception as e:  # noqa: BLE001 · 读失败降级(旧缓存优先 · 无则空索引 · 退回仅显式代码)
        logger.warning(f"cls_telegraph 简称索引重建失败 · 降级 · {type(e).__name__}: {e!s:.120}")
        if _name_index_cache is None:
            _name_index_cache = _NameCodeIndex({}, frozenset(), ())
    return _name_index_cache


def _cls_title_hash(title: str) -> str:
    """title sha256 前 16 位(防同时间多次拉重复)"""
    import hashlib

    return hashlib.sha256((title or "").encode("utf-8")).hexdigest()[:16]


# ============================================================
# A4 治本(DEC-117 · 2026-06-05)· CLS 单源 404/hang 8+ 天无数据 → 多源 fallback + 超时
# ============================================================
# 真因(真测先行):ak.stock_info_global_cls 不只 404(生产日志 APIError 404)· 本机真测直接 hang
#   → 现 try/except 抓不住 hang(必须超时包裹)· 8+ 天 cls_telegraph 0 新行。
# 真测替代源全可用(2026-06-05):ths/em/futu 均返 标题+内容/摘要+发布时间(列名核对见 DEC-117 §10)。
# 治本:主源 CLS(超时 8s 防 hang)→ fallback ths→em→futu · 任一返数据即归一 upsert · 记 used_source。


# A4 源级负缓存(治超时僵尸线程泄漏 · DEC-104 范式)· 某源超时后冷却跳过(盘中 5 分钟链按 `news_cooldown.SOURCE_TIMEOUT_COOLDOWN_S` · 外媒小时链按下面这个 1h)。
# requests 无默认 timeout · hang 的 worker thread shutdown(wait=False) 不阻塞主流程但会泄漏一个线程 ·
# 负缓存把"持续 hang 源"的尝试压到 ≤1 次/小时(≤1 泄漏线程/小时 · 连接最终超时自然回收)。
# 仅"超时(hang)"触发冷却;快速异常(如 404 · 无泄漏)不冷却(下轮重试便宜 · cls 恢复可即时拾回)。
_NEWS_SOURCE_COOLDOWN_UNTIL: dict[str, float] = {}
_NEWS_SOURCE_COOLDOWN_S = 3600.0


def _fetch_df_with_timeout(fn: Callable[[], Any], timeout_s: float = 8.0) -> Any:
    """墙钟超时调 akshare(CLS 端点会 hang 非只 404)· 超时 shutdown(wait=False) 不阻塞僵尸线程。

    DEC-101/104 call_with_timeout 同款范式(signal 在 worker thread 不可用 · 用 ThreadPoolExecutor)·
    fetch 层不 import mcp_servers(避免反向依赖)。超时抛 concurrent.futures.TimeoutError · 调用方 catch 走下一源。
    """
    ex = ThreadPoolExecutor(max_workers=1)
    try:
        return ex.submit(fn).result(timeout=timeout_s)
    finally:
        ex.shutdown(wait=False)  # 超时线程后台跑完自然回收 · 不阻塞主流程


def _parse_news_ts(raw: Any, cn_tz: timezone, source: str = "em") -> datetime | None:
    """解析单一'发布时间'字符串(ths/em/futu · 'YYYY-MM-DD HH:MM:SS')→ aware datetime · 失败 None。

    ⚠️ P0-3 治本(2026-07-19)· 按源分流 tz 语义(src/core/news_source_tz 单一真相):
    ths/futu = akshare fromtimestamp 机器本地墙钟 → astimezone 北京(DST-safe);
    em/cls = 北京墙钟 → replace(旧行为)。此前一刀切「naive=北京」致 06-28 迁本地起
    9892 行 ths 时戳超前 +2h(07-17 r3 哨兵险跳轮 · verify_v3)。
    """
    s = str(raw).strip()
    if not s or s in ("None", "nan", "NaT"):
        return None
    try:
        return normalize_news_naive_ts(source, datetime.fromisoformat(s), cn_tz)
    except (TypeError, ValueError):
        return None


def _combine_cls_ts(pub_date_raw: Any, pub_time_raw: Any, cn_tz: timezone) -> datetime | None:
    """CLS 分离的 发布日期 + 发布时间 → aware datetime · 失败 None(保留原 DEC-056 组合逻辑)。"""
    if not pub_date_raw or not pub_time_raw:
        return None
    try:
        d_str = (
            pub_date_raw.isoformat()
            if hasattr(pub_date_raw, "isoformat")
            else str(pub_date_raw)[:10]
        )
        t_str = (
            pub_time_raw.isoformat()
            if hasattr(pub_time_raw, "isoformat")
            else str(pub_time_raw)[:8]
        )
        return datetime.fromisoformat(f"{d_str} {t_str}").replace(tzinfo=cn_tz)
    except (TypeError, ValueError):
        return None


def _normalize_news_df(source: str, df: Any, cn_tz: timezone) -> list[tuple[str, str, datetime]]:
    """各源 df 归一成 [(title, content, publish_ts)] · 跳过缺 title/ts 的行(列名/时间格式各源不同)。

    cls:标题/内容/发布日期+发布时间;ths/futu:标题/内容/发布时间;em:标题/摘要/发布时间(摘要当 content);
    **sina:时间/内容 · 无标题列**(DEC-173 A4 · 取正文前 60 字当标题 —— 不这么做整源会被
    下面那句 `if not title: continue` **静默全量丢掉**,「接了源」但一行都进不来)。
    """
    rows: list[tuple[str, str, datetime]] = []
    for _, r in df.iterrows():
        title = str(r.get("标题") or "").strip()
        if source == "cls":
            content = str(r.get("内容") or "").strip()
            pub_ts = _combine_cls_ts(r.get("发布日期"), r.get("发布时间"), cn_tz)
        elif source == "sina":
            content = str(r.get("内容") or "").strip()
            title = title or content[:60].strip()
            pub_ts = _parse_news_ts(r.get("时间"), cn_tz, source)
        else:
            content = str(r.get("内容") or r.get("摘要") or "").strip()
            pub_ts = _parse_news_ts(r.get("发布时间"), cn_tz, source)
        if not title or pub_ts is None:
            continue
        rows.append((title, content, pub_ts))
    return rows


#: 快讯断档自愈(2026-10-16 · 休市段停机):各 7×24 源只返「最新若干条」—— 实测 @10-16 17:5x 一次回看:同花顺 31 分钟 ·
#: 东财 200 条 ≈ 3.5 小时 · 富途 1 小时 · 新浪 10 分钟;tushare `news` 本账号无权限(三源均拒)⇒ 电脑关 / 睡一段,这段快讯
#: 永久缺(周末政策快讯对周一很要紧)。东财接口支持 `sortEnd` 游标往回翻页(真调:第 2 页接着第 1 页往前 200 条)⇒
#: 距上次成功入库超过 `NEWS_GAP_MIN` 分钟 ⇒ 东财这一路改翻页到断档起点(再往前多取 `NEWS_GAP_OVERLAP_MIN` 分钟 · 入库幂等)。
NEWS_GAP_MIN = 20
NEWS_GAP_OVERLAP_MIN = 10
NEWS_GAP_MAX_PAGES = 120
NEWS_GAP_FETCH_TIMEOUT_S = 300.0
_EM_FAST_NEWS_URL = "https://np-weblist.eastmoney.com/comm/web/getFastNewsList"
_NEWS_OK_STATE = Path(__file__).resolve().parents[2] / "var" / "state" / "cls_telegraph_last_ok.txt"
_CN_TZ8 = timezone(timedelta(hours=8))


def _news_last_ok() -> datetime | None:
    """上次快讯成功入库的时刻(状态文件 · 没有就取表里最新入库时刻)· 读不到 ⇒ None."""
    try:
        return datetime.fromisoformat(_NEWS_OK_STATE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pass
    try:
        with db_session() as conn:
            row = conn.execute("SELECT max(created_at) AS t FROM cls_telegraph").fetchone()
        return row["t"] if row and row["t"] else None
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 不判断档(照常拉最新)
        return None


def _mark_news_ok(when: datetime) -> None:
    try:
        _NEWS_OK_STATE.parent.mkdir(parents=True, exist_ok=True)
        _NEWS_OK_STATE.write_text(when.isoformat(timespec="seconds"), encoding="utf-8")
    except OSError as e:
        logger.warning(f"fetch_cls_telegraph_5min · 写成功时刻失败 · {e!s:.100}")


def news_gap_since(now: datetime, last_ok: datetime | None) -> datetime | None:
    """断档起点(纯函数):距上次成功超过 `NEWS_GAP_MIN` 分钟 ⇒ 上次成功前 `NEWS_GAP_OVERLAP_MIN` 分钟;否则 None."""
    if last_ok is None:
        return None
    if last_ok.tzinfo is None:
        last_ok = last_ok.replace(tzinfo=_CN_TZ8)
    if now - last_ok <= timedelta(minutes=NEWS_GAP_MIN):
        return None
    return last_ok - timedelta(minutes=NEWS_GAP_OVERLAP_MIN)


def em_fast_news_since(since: datetime, *, max_pages: int = NEWS_GAP_MAX_PAGES) -> Any:
    """东财 7×24 快讯按 `sortEnd` 游标往回翻页到 `since`(含)· 列与 `ak.stock_info_global_em` 同(标题 / 摘要 / 发布时间 / 链接)."""
    import pandas as pd
    import requests

    params = {
        "client": "web",
        "biz": "web_724",
        "fastColumn": "102",
        "pageSize": "200",
        "req_trace": "1710315450384",
    }
    rows: list[dict[str, Any]] = []
    sort_end = ""
    for _ in range(max_pages):
        r = requests.get(_EM_FAST_NEWS_URL, params={**params, "sortEnd": sort_end}, timeout=15)
        data = (r.json() or {}).get("data") or {}
        page = data.get("fastNewsList") or []
        if not page:
            break
        rows.extend(page)
        try:
            oldest = datetime.strptime(str(page[-1].get("showTime")), "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=_CN_TZ8
            )
        except ValueError:
            break
        if oldest < since:
            break
        sort_end = str(data.get("sortEnd") or page[-1].get("realSort") or "")
        if not sort_end:
            break
        time.sleep(0.3)
    if not rows:
        return pd.DataFrame(columns=["标题", "摘要", "发布时间", "链接"])
    df = pd.DataFrame(rows)[["title", "summary", "showTime", "code"]]
    df["code"] = [f"https://finance.eastmoney.com/a/{c}.html" for c in df["code"]]
    return df.rename(
        columns={"title": "标题", "summary": "摘要", "showTime": "发布时间", "code": "链接"}
    )


@scheduled_job(
    trigger="interval",
    operation="fetch_cls_telegraph_5min",
    trading_day_only=False,  # 24/7 · 夜间重磅电报真核 也要抓
    minutes=5,
)
def job_fetch_cls_telegraph_5min() -> dict[str, object]:
    """每 5 min · 拉财经快讯电报 → cls_telegraph 表(A4 多源 fallback · DEC-117)

    ⚠️ 2026-05-18 治本(DEC-056 schema ship 起 0 行)· 主源 ak.stock_info_global_cls(财联社)。
    ⚠️ 2026-06-05 治本 A4(DEC-117)· CLS 单源 404/hang 8+ 天无数据 → 主源超时包裹 + fallback
       链 ths(同花顺直播)→ em(东财快讯)→ futu(富途)。
    ⚠️ 2026-08-08 A4(DEC-173 批3)· **+sina 新浪 7x24 全球** —— 治「四源全是中文财经聚合面,
       外媒独家进不来」(08-04 路透光模块禁令漏报的另一半根因)。futu+sina = 外媒转发面;
       彭博/路透原文实测 403/401 硬墙不可接,格隆汇需执行 JS 取 SSR 载荷判为爬站未接。
    ⚠️⚠️ **DEC-173 批2(2026-08-08)· ISSUE-14 修法① · fallback 链 → 多源并集**:
       旧写法**第一个返回数据的源就 `break`** —— 只要财联社能返数(它几乎总能返),
       ths/em/futu **一次都不会被查**。所以「四源」实际是「一源 + 三个备胎」,
       对「财联社不转外媒独家」这类**覆盖缺口**完全无效:2026-08-04 路透 18:11 独家
       (美拟禁进口中国光模块 · 点名第一大仓赛道)六个关键词查 36 小时返 **0 条**,
       而我把这个 0 读成了「事件不存在」,给出错误结论还标了 8/10 置信度。
       治法:**每轮把所有可用源都拉一遍取并集**,按 title_hash 跨源去重(留最早时点 +
       记 seen_in 源清单)。代价是每轮多几秒;收益是任一源独家不再被另一源的「有数」遮住。
    UNIQUE (title_hash, publish_ts) · 5 min 重复拉 dedup · title_hash sha256 前 16。

    业务价值:skill-72 题材实时 / skill-88 散户情绪 / skill-90 量化 timing · matched_keywords/codes 便于 query。
    """
    import akshare as ak

    # ⚠️ DEC-173 批3 A4(2026-08-08)· +sina 新浪 7x24 全球(外媒转发面第二条)。
    #   选型真测见 MCP 侧 get_cls_telegraph 的同名注释表:路透 401 / 彭博 403 硬墙不可接,
    #   格隆汇需执行 JS 取 SSR 载荷判为爬站未接;futu(本链已有)+ sina 是零新依赖的可行解。
    #   ⚠️ sina 只有「时间/内容」**无标题列** —— 归一层取正文前 60 字当标题(见 _normalize_news_df),
    #   否则整源会被 `if not title: continue` 全量丢掉(接了等于没接,而且是静默的)。
    # 🔴 W1-5(2026-09-11 · AUDIT-2026-09-11 N10 / N20 / `#559`):
    #    ① cls 移到**链尾** + 超时降到 3s(09-02 起 0 行入库,每 tick 先 hang 8 秒才轮到别家);
    #    ② 超时不再当场写 1h —— 先攒本 tick 超时源数,≥3 个同刻超时 = 本机网络故障(09-11 14:0x
    #       断网 15 分钟四源同刻 8s 超时各罚 1h ⇒ 尾盘窗前 70 分钟无新闻),只冷却 300s;
    #    ③ 冷却字典落共享文件(`var/news_source_cooldown.json`),MCP `get_cls_telegraph` 读它,
    #       不再每调先烧 8 秒等 cls。常量与判据在 `src/core/news_cooldown.py`。
    sources: list[tuple[str, Callable[[], Any], float]] = [
        ("ths", lambda: ak.stock_info_global_ths(), _nc.DEFAULT_TIMEOUT_S),
        ("em", lambda: ak.stock_info_global_em(), _nc.DEFAULT_TIMEOUT_S),
        ("futu", lambda: ak.stock_info_global_futu(), _nc.DEFAULT_TIMEOUT_S),
        ("sina", lambda: ak.stock_info_global_sina(), _nc.DEFAULT_TIMEOUT_S),
        ("cls", lambda: ak.stock_info_global_cls(symbol="全部"), _nc.CLS_TIMEOUT_S),
    ]
    # 🔴 2026-10-16 断档自愈(见 `NEWS_GAP_MIN` 段头):停机 / 睡眠 / 断网后第一轮,东财这一路往回翻页补齐断档
    _tick_at = datetime.now(_CN_TZ8)
    gap_since = news_gap_since(_tick_at, _news_last_ok())
    if gap_since is not None:
        logger.warning(
            f"fetch_cls_telegraph_5min · 快讯断档 · 东财往回翻页补到 {gap_since:%m-%d %H:%M}"
        )
        _since: datetime = gap_since

        def _em_gap() -> Any:
            return em_fast_news_since(_since)

        sources = [
            (n, _em_gap, NEWS_GAP_FETCH_TIMEOUT_S) if n == "em" else (n, f, t)
            for n, f, t in sources
        ]
    cn_tz = timezone(timedelta(hours=8))
    now = time.time()
    # DEC-173 · 并集 · 跨源按 title_hash 去重(同一条新闻四家转发 ≠ 四条)
    merged: dict[str, tuple[str, str, datetime, str]] = {}  # 0134 · +首发源
    seen_in: dict[str, list[str]] = {}
    ok_sources: list[str] = []
    failed_sources: dict[str, str] = {}
    raw_rows = 0
    timed_out: list[str] = []  # W1-5 · 本 tick 超时源 · 冷却在循环后按源数结算
    # 🔴 `#871`(2026-10-12)· 判死下线的源(`news_cooldown.RETIRED_SOURCES`)整源不拉:不调、不超时、不进
    #    failed_sources(它不是「本轮失败」)、不每小时报一条超时冷却;回执带 `sources_retired` 说明为什么不拉。
    retired: dict[str, str] = {}
    for src_name, fetch_fn, timeout_s in sources:
        _why_retired = _nc.retired_reason(src_name)
        if _why_retired:
            retired[src_name] = _why_retired
            continue
        if now < _NEWS_SOURCE_COOLDOWN_UNTIL.get(src_name, 0.0):
            failed_sources[src_name] = "cooldown"
            continue  # A4 负缓存 · 该源上次超时 hang · 冷却中跳过(防反复泄漏僵尸线程)
        try:
            sdf = _fetch_df_with_timeout(fetch_fn, timeout_s=timeout_s)
        except FuturesTimeout:
            timed_out.append(src_name)
            failed_sources[src_name] = "timeout"
            logger.warning(
                f"fetch_cls_telegraph_5min · {src_name} 超时 {timeout_s:.0f}s(hang)· 冷却待本 tick 结算"
            )
            continue
        except Exception as e:  # noqa: BLE001 · 单源失败不拖垮并集(其余源照常入库)
            failed_sources[src_name] = f"{type(e).__name__}"
            logger.warning(
                f"fetch_cls_telegraph_5min · {src_name} fail · {type(e).__name__}: {e!s:.120}"
            )
            continue
        if sdf is None or sdf.empty:
            failed_sources[src_name] = "empty"
            logger.info(f"fetch_cls_telegraph_5min · {src_name} 空")
            continue
        ok_sources.append(src_name)
        raw_rows += len(sdf)
        for title, content, pub_ts in _normalize_news_df(src_name, sdf, cn_tz):
            h = _cls_title_hash(title)
            seen_in.setdefault(h, []).append(src_name)
            prev = merged.get(h)
            # 同标题多源:留**最早**时点(谁先发算谁的 · 也让「首发源」可追)
            # 0134(阶段 0 E)· 元组带上首发源名 —— 此前「首发源可追」只写在注释里,
            # 落库时被丢掉了,表里 6 万行没有一行说得出自己是谁报的。
            if prev is None or pub_ts < prev[2]:
                merged[h] = (title, content, pub_ts, src_name)

    # W1-5 · 冷却结算:同 tick ≥3 源超时 = 本机网络故障 ⇒ 300s;否则单源 `SOURCE_TIMEOUT_COOLDOWN_S`(10-14 起 600s · 原 1h);落共享文件给 MCP
    if timed_out:
        _cool = _nc.cooldown_seconds(len(timed_out))
        for _s in timed_out:
            _NEWS_SOURCE_COOLDOWN_UNTIL[_s] = now + _cool
        if _cool < _nc.SOURCE_TIMEOUT_COOLDOWN_S:
            logger.warning(
                f"fetch_cls_telegraph_5min · 同 tick {len(timed_out)} 源同刻超时 {timed_out} ⇒ "
                f"疑本机网络故障 · 只冷却 {_cool:.0f}s(不罚 1h · N10)"
            )
        else:
            logger.warning(f"fetch_cls_telegraph_5min · {timed_out} 超时 · 冷却 {_cool:.0f}s")
        _nc.write_cooldown_file(_NEWS_SOURCE_COOLDOWN_UNTIL)
    if retired:
        # `#871` · 下线源进共享冷却文件(每 tick 续期)⇒ MCP `get_cls_telegraph` 同样不再每调先等它
        _need_write = any(
            _NEWS_SOURCE_COOLDOWN_UNTIL.get(_s, 0.0) < now + _nc.RETIRED_COOLDOWN_S / 2
            for _s in retired
        )
        for _s in retired:
            _NEWS_SOURCE_COOLDOWN_UNTIL[_s] = now + _nc.RETIRED_COOLDOWN_S
        if _need_write:
            _nc.write_cooldown_file(_NEWS_SOURCE_COOLDOWN_UNTIL)
    # 判死日检只对**还在链上**的 cls 有意义;已下线 ⇒ 不再每天报 `[cls_source_dead]`(判死结论住 RETIRED_SOURCES)
    _cls_dead = None if "cls" in retired else _cls_dead_daily_check(datetime.now(cn_tz))

    if not merged:
        logger.warning(
            f"fetch_cls_telegraph_5min · 全部源无数据 · ok={ok_sources} failed={failed_sources}"
        )
        return {
            "fetched": 0,
            "skipped_reason": "all-sources-failed",
            "sources_ok": ok_sources,
            "sources_failed": failed_sources,
            "sources_retired": sorted(retired),
        }

    used_source = ",".join(ok_sources)
    normalized = sorted(merged.values(), key=lambda x: x[2])
    df = merged  # 下方 len(df) 口径 = 去重后条数(原为单源原始行数)
    # P0-3 sanity 哨兵(2026-07-19 · 告警不静默改数):确定性归一修复后本门永不应触发,
    # 触发 = akshare 新未知源/语义变化 → 报人不自动 -2h(机器改数会掩蔽新 bug)。行照常入库。
    _sanity_now = datetime.now(cn_tz)
    _ahead = [row[2] for row in normalized if row[2] > _sanity_now + timedelta(minutes=5)]
    if _ahead:
        logger.warning(
            f"[cls_ts_sanity] fetch_cls_telegraph_5min · source={used_source} · "
            f"{len(_ahead)} 行 publish_ts 超前 now+5min(max={max(_ahead).isoformat()})· "
            f"未改数 · 疑新未知源 tz 语义 · 需人工核 news_source_tz 映射"
        )
    # DEC-161 D3 · 简称→代码索引(TTL 缓存 · 本轮所有快讯共用一次构建 · 读失败降级空索引)
    name_index = _get_name_code_index()
    # DEC-173 ISSUE-14② · 持仓/方向 key_stock 的中英文名并进关键词表(30min TTL)
    dyn_kws = _dynamic_watch_keywords()
    upserted = 0
    skipped_dup = 0
    try:
        with db_session() as conn:
            cur = conn.cursor()
            for title, content, pub_ts, first_src in normalized:
                h = _cls_title_hash(title)
                kws = _match_cls_keywords(title, content, extra=dyn_kws)
                # DEC-161 D3 · 显式数字代码正则 ∪ 简称精确匹配(union 去重 · 治填充率 0.54%→≥10%)
                text_all = title + " " + content
                codes = list(
                    dict.fromkeys(
                        [
                            *_extract_stock_codes_from_text(text_all),
                            *extract_codes_by_name(text_all, name_index),
                        ]
                    )
                )
                cur.execute(
                    """
                    INSERT INTO cls_telegraph
                    (publish_ts, title, content, matched_keywords, matched_codes, title_hash,
                     source, seen_in)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (title_hash, publish_ts) DO NOTHING
                    """,
                    (
                        pub_ts,
                        title[:1000],
                        content[:5000] if content else None,
                        kws,
                        codes,
                        h,
                        first_src,
                        # 多源重合度 —— 本轮同时报了这条的全部源 · 算完即扔了三个月,0134 起落库
                        sorted(set(seen_in.get(h, [first_src]))),
                    ),
                )
                if cur.rowcount > 0:
                    upserted += 1
                else:
                    skipped_dup += 1
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"fetch_cls_telegraph_5min · PG insert failed · {type(e).__name__}: {e!s:.150}"
        )
        return {"fetched": len(df), "upserted": upserted, "pg_insert_failed": True}

    multi_src = sum(1 for v in seen_in.values() if len(set(v)) > 1)
    if ok_sources and (gap_since is None or "em" in ok_sources):
        _mark_news_ok(_tick_at)  # 断档补翻页没成功(东财失败)⇒ 不记成功,下一轮继续补
    logger.info(
        f"fetch_cls_telegraph_5min ok · sources_ok={ok_sources} failed={failed_sources} "
        f"raw={raw_rows} deduped={len(normalized)} 多源重合={multi_src} "
        f"upserted={upserted} dup={skipped_dup} dyn_kw={len(dyn_kws)}"
    )
    if len(ok_sources) <= 1:
        # DEC-173 ISSUE-14 · 单源覆盖 = 事件可能存在于未覆盖信源(路透独家那次的结构性成因)
        logger.warning(
            f"fetch_cls_telegraph_5min · **本轮仅 {len(ok_sources)} 个源可用**({ok_sources})· "
            f"覆盖面收窄 ⇒ 「查不到」不等于「没发生」· failed={failed_sources}"
        )
    return {
        "fetched": raw_rows,
        "source": used_source,
        **({"gap_backfill_since": gap_since.isoformat(timespec="minutes")} if gap_since else {}),
        "sources_ok": ok_sources,
        "sources_failed": failed_sources,
        # `#871` · 判死下线的源(依据见 news_cooldown.RETIRED_SOURCES)
        "sources_retired": sorted(retired),
        "normalized": len(normalized),
        "cross_source_dedup": multi_src,
        "dynamic_keywords": len(dyn_kws),
        "upserted": upserted,
        "skipped_dup": skipped_dup,
        "cls_dead_check": _cls_dead,  # W1-5 · 每日一次(15:00 后首 tick)· None = 本 tick 未查
    }


#: W1-5 · cls 源「判死」日检:每日一次,近 N 日 `source='cls'` 入库 0 行 ⇒ 稳定 token 日志
_CLS_DEAD_CHECKED_ON: str | None = None
_CLS_DEAD_LOOKBACK_DAYS = 7


def _cls_dead_daily_check(now_dt: datetime) -> dict[str, Any] | None:
    """cls 源判死日检(15:00 后当日首个 tick 跑一次 · 0-LLM 只读).

    `self_chain_registry` 只登记走 `_safe_akshare_call` 的 job(守卫 `test_registry_has_no_stale_entries`
    钉死),cls 是本 job 里的一个**源**,登不进去 ⇒ 判死落在这里:稳定 token `[cls_source_dead]`
    进日志(18:20 日报 / 人读),处置行在 `pending_work #559` 与 `DATA_SOURCES.md` §5。
    读不到 PG ⇒ 返 None 不抛(它不是本 job 的主业)。
    """
    global _CLS_DEAD_CHECKED_ON
    today = now_dt.date().isoformat()
    if today == _CLS_DEAD_CHECKED_ON or now_dt.hour < 15:
        return None
    _CLS_DEAD_CHECKED_ON = today
    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT count(*) AS n, max(publish_ts) AS last_ts FROM cls_telegraph "
                "WHERE source = 'cls' AND publish_ts >= now() - (%s || ' days')::interval",
                (str(_CLS_DEAD_LOOKBACK_DAYS),),
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 日检读失败不影响主业
        logger.warning(
            f"fetch_cls_telegraph_5min · cls 判死日检读 PG 失败 · {type(e).__name__}: {e!s:.80}"
        )
        return None
    n = int((row or {}).get("n") or 0)
    last_ts = (row or {}).get("last_ts")
    out = {
        "cls_rows_lookback": n,
        "lookback_days": _CLS_DEAD_LOOKBACK_DAYS,
        "cls_last_ts": str(last_ts),
    }
    if n == 0:
        logger.warning(
            f"[cls_source_dead] cls 源近 {_CLS_DEAD_LOOKBACK_DAYS} 日入库 0 行(最近一行 {last_ts})· "
            f"已移链尾 + {_nc.CLS_TIMEOUT_S:.0f}s 超时 · 处置登记 pending_work #559 / DATA_SOURCES §5"
        )
    return out


@scheduled_job(
    trigger="interval",
    operation="fetch_foreign_news_hourly",
    trading_day_only=False,  # 外媒重磅多在北京时间夜里发 —— 只在交易日跑等于专挑睡着的时候不看
    minutes=60,
)
def job_fetch_foreign_news_hourly() -> dict[str, object]:
    """每 60 min · 彭博 RSS + 路透 news-sitemap → cls_telegraph(DEC-173 批4 ·用户拍板每小时)

    ⚠️ **为什么这个 job 存在**:2026-08-04 路透 18:11 独家(美拟禁进口中国光模块 · 点名第一大仓
    赛道)—— 六个关键词在中文聚合源查 36 小时返 **0 条**,而那个 0 被读成了「事件不存在」,
    据此给出 8/10 置信度的错误结论。批3 把外媒接进了 MCP 按需通道,但 **fetch 链没有** ——
    也就是说只有「有人想起来去查」时才看得见,夜里发的东西早上才被发现。

    ⚠️ **为什么是 60min 不是 5min**(与主快讯 job 分开的理由):路透 sitemap 的 `lastmod`
    是**小时级**刷新,5 分钟拉一次既拿不到新东西也不礼貌;彭博 RSS 同理。
    分成独立 job 而不是并进 5min 链,就是为了让两条链各按各的源特性走。

    ⚠️ **中英关键词桥接必须走**:全系统关键词表是中文、外媒标题是英文,不桥接则**恒不命中**
    = 接了等于没接,而且是静默的(同 sina 无标题列那个坑)。命中回填**中文原词**。

    🔴 **DEC-230 §6.23(2026-09-17)订正「消费方零改动」这句** —— 它是错的:机器读方**没有一个读
    `matched_keywords`**,全按 `matched_codes` 落票、拿中文词表匹配 `title + content`;而外媒行的
    `matched_codes` 30 天 2.6 万条 **0 条非空**(认票按中文简称找)⇒ 外媒在触发链上完全不可见。
    现在:认票走 `news_entities`(iFinD 英文名 + 审核简称),读方匹配文本走
    `news_bilingual.match_text`(外媒行追加中文规范词);标签也换成词边界匹配
    (原子串匹配「ban」命中 bank,「禁令」标签 30 天 1,375 条几乎全是误报)。

    ⚠️ **没有正文**:彭博 `content` = RSS 英文导语(约一两句 · 2026-10-04 现查近 30 天 99% 非空 · 「description 常空」是
    当初没试)· 路透 sitemap 只有标题 ⇒ `content` 位放原文链接 ⇒ 定位是「外媒有没有在说这件事」的哨兵,不冒充正文。
    """
    from src.core.news_bilingual import ALL_TERMS, match_keywords
    from src.fetch.foreign_news import FOREIGN_SOURCES
    from src.fetch.news_entities import (
        MIN_ENGLISH_NAMES,
        extract_codes_by_en_name,
        get_en_alias_index,
    )

    ok_sources: list[str] = []
    failed_sources: dict[str, str] = {}
    # 0134(阶段 0 E)· 元组扩为 (title, body, url, ts, source)
    merged: dict[str, tuple[str, str | None, str | None, datetime, str]] = {}
    raw_rows = 0
    now = time.time()
    for src_name, fetch_fn in FOREIGN_SOURCES.items():
        if now < _NEWS_SOURCE_COOLDOWN_UNTIL.get(src_name, 0.0):
            failed_sources[src_name] = "cooldown"
            continue
        try:
            rows = _fetch_df_with_timeout(fetch_fn, timeout_s=12.0)
        except FuturesTimeout:
            _NEWS_SOURCE_COOLDOWN_UNTIL[src_name] = now + _NEWS_SOURCE_COOLDOWN_S
            failed_sources[src_name] = "timeout"
            logger.warning(f"fetch_foreign_news_hourly · {src_name} 超时 12s · 冷却 1h")
            continue
        except Exception as e:  # noqa: BLE001 · 单源失败隔离(另一源照常入库)
            failed_sources[src_name] = type(e).__name__
            logger.warning(
                f"fetch_foreign_news_hourly · {src_name} fail · {type(e).__name__}: {e!s:.120}"
            )
            continue
        if not rows:
            failed_sources[src_name] = "empty"
            continue
        ok_sources.append(src_name)
        raw_rows += len(rows)
        for r in rows:
            title = str(r.get("title") or "").strip()
            if not title:
                continue
            h = _cls_title_hash(title)
            ts = r.get("ts")
            prev = merged.get(h)
            if prev is None or ts < prev[3]:
                merged[h] = (title, r.get("body"), r.get("url") or None, ts, src_name)

    if not merged:
        logger.warning(
            f"fetch_foreign_news_hourly · 无数据 · ok={ok_sources} failed={failed_sources}"
        )
        return {"fetched": 0, "sources_ok": ok_sources, "sources_failed": failed_sources}

    dyn_kws = _dynamic_watch_keywords()
    # ⚠️ 词表 = 静态宏观词 ∪ 动态持仓/方向名 ∪ **桥接表的全部中文键**。
    # 第三项不是可选项 —— 首跑真核:静态表 31 个词(降准/降息/央行/美联储/FOMC…)
    # 与桥接表 16 个词(光模块/禁令/出口管制/实体清单/制裁/关税/数据中心/半导体/芯片/稀土…)
    # **交集为 0** ⇒ 桥接一次都不会触发,89 条英文标题的 matched_keywords 全空,
    # 「接了等于没接,而且是静默的」。批3 的 MCP 路径没暴露这个坑,是因为那条路的关键词
    # 由裁决庭当场传进来(它传的正是这 16 个);fetch 链用的是另一张宏观向的表。
    # 只加进**本 job 自己的**词表:中文 5min 链一个字不动(零回归)。
    all_kws = list(dict.fromkeys([*_CLS_TG_KEYWORDS, *dyn_kws, *ALL_TERMS]))
    en_index = get_en_alias_index()
    with_codes = 0
    upserted = 0
    skipped_dup = 0
    matched_n = 0
    with_body = 0
    try:
        with db_session() as conn:
            cur = conn.cursor()
            for title, body, url, pub_ts, src in sorted(merged.values(), key=lambda x: x[3]):
                # 🔴 0134(阶段 0 E)· 匹配面从「标题」扩到「标题 + 正文」——
                # 此前第二参恒传 ""(那时以为外媒没有正文),而彭博 description 实测 40/40 非空、
                # median 231 字符。中文行一直是 title+content 匹配,外媒只匹配标题 = 结构性不对称。
                # 路透侧 body 恒 None ⇒ 它仍是标题匹配,**这个不对称是真的,不掩盖**
                # (source 列让下游一眼看得出哪家有正文)。
                kws = match_keywords(all_kws, title, body or "")
                if kws:
                    matched_n += 1
                if body:
                    with_body += 1
                # 🔴 认票按**英文名**(DEC-230 §6.23)· 中文简称索引在英文报道里恒找不到
                codes = extract_codes_by_en_name(f"{title} {body or ''}", en_index)
                if codes:
                    with_codes += 1
                cur.execute(
                    """
                    INSERT INTO cls_telegraph
                    (publish_ts, title, content, matched_keywords, matched_codes, title_hash,
                     source, seen_in, url)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (title_hash, publish_ts) DO NOTHING
                    """,
                    (
                        pub_ts,
                        title[:1000],
                        (body[:5000] if body else None),
                        kws,
                        codes,
                        _cls_title_hash(title),
                        src,
                        [src],
                        url,
                    ),
                )
                if cur.rowcount > 0:
                    upserted += 1
                else:
                    skipped_dup += 1
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"fetch_foreign_news_hourly · PG insert failed · {type(e).__name__}: {e!s:.150}"
        )
        return {"fetched": raw_rows, "upserted": upserted, "pg_insert_failed": True}

    logger.info(
        f"fetch_foreign_news_hourly ok · sources_ok={ok_sources} failed={failed_sources} "
        f"raw={raw_rows} deduped={len(merged)} 关键词命中={matched_n} "
        f"带正文={with_body}/{len(merged)}(彭博有 · 路透 401 墙恒无)· 认出票={with_codes} · "
        f"upserted={upserted} dup={skipped_dup} · 英文名录 {en_index.english_names} 家"
    )
    if not ok_sources:
        logger.warning(
            "fetch_foreign_news_hourly · **两个外媒源本轮全不可用** ⇒ "
            "这一小时的「外媒没说」不构成 negative evidence(ISSUE-14 同型)"
        )
    result: dict[str, object] = {
        "fetched": raw_rows,
        "sources_ok": ok_sources,
        "sources_failed": failed_sources,
        "deduped": len(merged),
        "keyword_hits": matched_n,
        "with_body": with_body,
        "with_codes": with_codes,
        "english_names": en_index.english_names,
        "upserted": upserted,
        "skipped_dup": skipped_dup,
    }
    if en_index.english_names < MIN_ENGLISH_NAMES:
        # 名录没灌 / 读不到 ⇒ 外媒认票只剩审核简称 —— 不许静默(registry 软失败告警)
        result["error"] = (
            f"英文公司名录只有 {en_index.english_names} 家(健康线 {MIN_ENGLISH_NAMES})· "
            "外媒认票退化为审核简称 · 跑 `python -m src.fetch.news_entities --refresh`"
        )
    return result


# ============================================================
# compute_seat_relay_chains_eod · 已归档退役(审计 H 组 · 2026-06-17 ·用户拍板)
# ============================================================
# seat_relay_chains 517 行全 chain_depth=1(单跳半残)· 建在营业部级 actions.seat_id(非游资名)·
# 0 live reader / 0 FK / 0 view · 游资接力判读改靠 hot_money_detail 每日 hm_name 序列
# (真游资名级 · 含章盟主等 · LLM 推理 · query_hot_money_detail)。
# job + 表已退役:migration 0085 DROP seat_relay_chains(铁律35 downgrade 可逆)·
# 详 docs/FULL_SYSTEM_AUDIT_2026-06-17_REPORT.md 附录 + 执行单 H 组。traders/seats 保留(非空壳·有 readers+FK)。


# ============================================================
# DEC-085 v8 NEW(2026-05-28 · Step 11)· missed_opportunity_watch
# 7 天回看 candidate_pool 早期标(entry_stage 1/2)实际涨幅
# 期望值机器使命(载体不静默 · 买点与卖点同为机会 · 哲学 7 · DEC-128)· 让系统从历史漏机会学习 · 不重复犯错
# ============================================================


# v8 钦定 missed_opportunity threshold(2026-05-28 · Step 11)
# ⚠️ 2026-08-10用户当场拍板 50.0 → 35.0 · 重大变更需当场拍板 · 不允许凭感觉改回
# 真因不是口径错(口径复核过是**真 7 日区间**:110 只 day_gap 全部 =7 天,顶部 47.31%
# —— 单日涨 47% 在 A 股物理上不可能,2026-08-09 周复盘报的「口径是单日涨幅」是**误报**),
# 而是**阈值定在了分布上尾之外**:真分布 @2026-08-09 max=47.31 / p99=46.35 / p95=32.07,
# ⇒ ≥50% 命中 0 只,且 **连续 20 期(整整一个月)HIGH 一次都没响过**。
# 「载体不静默 · 买点与卖点同为机会」是哲学层第 7 条,最高档警报器恒不亮 = 仪器坏在最贵的那一端。
# 35.0 的定法:今日命中 3 只(最上面 ~3%),既能真响又不至于天天响;MED 20 / LOW 10 不动。
_MISSED_OPP_HIGH_PCT = 35.0  # 7 天涨幅 >+35% → HIGH 严重漏机会(原 50.0 · 见上)
_MISSED_OPP_MED_PCT = 20.0  # 7 天涨幅 >+20% → MED 中度漏机会
_MISSED_OPP_LOW_PCT = 10.0  # 7 天涨幅 >+10% → LOW 轻度漏机会
_MISSED_OPP_LOOKBACK_DAYS = 7


def _detect_missed_opportunity(
    today: date_type,
    lookback_days: int = _MISSED_OPP_LOOKBACK_DAYS,
) -> dict[str, Any]:
    """v8 漏机会检测 · 7 天回看 candidate_pool 早期标实际涨幅 + HIGH/MED/LOW 分级

    ⚠️ DEC-158 D3 治本(2026-07-04)· 废窄尺恒 0 假安心:旧口径 `added_at >= 7d`
    只看「近 7 天新加入」的早期标(新加入的还没时间涨 → 恒报 0 · 审计实证)。
    新口径 = 在池全部 active 层 stage1/2(不限入池时间 · tracking_tier 过滤联动 C2)
    的 7 日涨幅 —— 尺子对着真实观察面。A10 反思 30 天聚合(宽尺)另段接 evening。

    1. query candidate_pool active 层 stage_1/stage_2(全量 · 不限 added_at)
    2. for each candidate · query daily_quotes 当前 vs 7 天前价格
    3. 涨幅 ≥50% → HIGH · ≥20% → MED · ≥10% → LOW · 其他 → none
    4. 返聚合 dict · 写 intraday_analysis 三层 JSONB
    """
    from src.db.pool import db_session

    sql = """
        WITH early AS (
            SELECT code, name, entry_stage, added_at
            FROM candidate_pool
            WHERE removed_at IS NULL
              -- 🔴 2026-08-30 拍板 #16 治本:删掉 `AND tracking_tier = 'active'`。
              --    那道过滤把 **94 只 dormant 候选**挡在漏机会检测之外,而
              --    「30 天没催化、没人看」正是**漏掉的机会最可能藏的地方** ——
              --    用「没人看」当「不用看」的判据,是「载体不静默 · 买点与卖点同为机会」的直接反面。
              --    ⚠️ 与 DEC-158 D3 治的是同一个病(窄尺恒 0 假安心),只是尺子换了一维:
              --    那次窄在**时间**(只看近 7 天新加入),这次窄在**层级**(只看 active 层)。
              AND entry_stage IN ('stage_1_germination', 'stage_2_diffusion')
        ),
        recent_quote AS (
            SELECT DISTINCT ON (code) code, trade_date, close
            FROM daily_quotes
            WHERE trade_date >= %(recent_lo)s
              AND code IN (SELECT code FROM early)
            ORDER BY code, trade_date DESC
        ),
        old_quote AS (
            -- 🔴 ISSUE-0823R(2026-08-28 修):起点必须取 `max(入池日, 回看窗起点)`。
            --    原来只按回看窗取 ⇒ **入池不满 N 天的标会把入池前的涨幅算进去**,
            --    制造**假阳性漏机会**。实证:002192 融捷股份 08-18 18:30 入池、08-21 被判
            --    LOW,而从入池日收盘 70.62 到 08-21 收盘 72.51 **只有 +2.68%%** ——
            --    那条 LOW 是窗口错配,不是真漏。
            --    ⚠️ 为什么非修不可:漏机会读数是**喂回 calibration 的输入**,
            --    假阳性会让「系统在漏」这个判断本身失真 —— 错的方向还正好是
            --    「看起来漏得更多」,会推着系统去放宽本不该放宽的闸。
            --    ⚠️ 实现要点:取「有效起点**当天或之后的第一根**」(ASC),不是「回看窗内最后一根」
            --    (DESC)。第一版我按 DESC + 加一条 `>= added_at` 过滤,结果对**入池不满 N 天**
            --    的票会把区间打空 ⇒ 返 NULL 计进 `none_count` —— 那等于把「涨了 2.68%%」
            --    变成「不知道」,比原来的假阳性只好一点点。正解是把起点抬到
            --    `GREATEST(入池日, 回看窗起点)` 再取第一根,读数才是**它在池里真涨了多少**。
            SELECT DISTINCT ON (dq.code) dq.code, dq.close AS close_old
            FROM daily_quotes dq
            JOIN early e2 ON e2.code = dq.code
            -- 🔴 2026-10-09(长假普查 A5):回看起点按交易日下沿(`old_lo` · Python 侧 `lookback_floor`)——
            --    原 `CURRENT_DATE − 7 天` 在国庆后首日窗口里只剩当天一根 K 线 ⇒ old == recent、涨幅恒 0
            --    (10-08 high/med/low 全 0 · 50 只全判「未漏」= 本函数自己警告过的「恒 0 假安心」)。
            WHERE dq.trade_date >= GREATEST(e2.added_at::date, %(old_lo)s)
              AND dq.trade_date <= CURRENT_DATE
            ORDER BY dq.code, dq.trade_date ASC
        )
        SELECT
            e.code,
            e.name,
            e.entry_stage,
            e.added_at,
            rq.close AS current_close,
            oq.close_old,
            CASE
                WHEN oq.close_old > 0 THEN
                    ROUND(((rq.close / oq.close_old) - 1) * 100, 2)
                ELSE NULL
            END AS pct_lookback
        FROM early e
        LEFT JOIN recent_quote rq ON rq.code = e.code
        LEFT JOIN old_quote oq ON oq.code = e.code
    """
    candidates: list[dict[str, Any]] = []
    with db_session() as conn:
        from src.calendar.trade_calendar import lookback_floor

        cur = conn.execute(
            sql,
            {
                "days": lookback_days,
                "window_days": lookback_days + 10,
                "recent_lo": lookback_floor(today, 3),
                "old_lo": lookback_floor(today, lookback_days),
            },
        )
        candidates = [dict(row) for row in cur.fetchall()]

    # 🔴 2026-08-28(ISSUE-0823R 同批):`no_data_count` 从 `none_count` 里**拆出来**。
    #    原来两件事共用一个计数器:「涨幅 <10%(真的没漏)」与「取不到价(不知道漏没漏)」。
    #    合在一起的后果是**数据断供会长得像「什么都没漏」** —— 而这正是本系统最怕的那个方向
    #    (载体不静默 · 买点与卖点同为机会 · 哲学 7)。现查 @2026-08-28:111 候选里 109 落在 <10% 档、
    #    取不到价 0 个 ⇒ 拆开之后这两个数第一次能各自说话。
    high_count, med_count, low_count, none_count, no_data_count = 0, 0, 0, 0, 0
    high_list: list[dict[str, Any]] = []
    med_list: list[dict[str, Any]] = []
    low_list: list[dict[str, Any]] = []
    for c in candidates:
        pct = c.get("pct_lookback")
        if pct is None:
            no_data_count += 1
            continue
        pct_f = float(pct)
        item = {
            "code": c["code"],
            "name": c.get("name"),
            "entry_stage": c.get("entry_stage"),
            "pct_lookback": pct_f,
        }
        if pct_f >= _MISSED_OPP_HIGH_PCT:
            high_count += 1
            high_list.append(item)
        elif pct_f >= _MISSED_OPP_MED_PCT:
            med_count += 1
            med_list.append(item)
        elif pct_f >= _MISSED_OPP_LOW_PCT:
            low_count += 1
            low_list.append(item)
        else:
            none_count += 1
    return {
        "review_date": today.isoformat(),
        "lookback_days": lookback_days,
        "total_candidates": len(candidates),
        "high_count": high_count,
        "med_count": med_count,
        "low_count": low_count,
        "none_count": none_count,
        # 取不到价 ≠ 没漏(见上方计数器拆分注释)· 非 0 时该查数据面,不该读成「安全」
        "no_data_count": no_data_count,
        "high_list": high_list,
        "med_list": med_list,
        "low_list": low_list,
    }


def _aggregate_missed_reflections_30d() -> list[dict[str, Any]]:
    """DEC-158 D3 · A10 反思 30 天聚合(GROUP BY blocked_by × track)· evening Phase 0.5 主读.

    治「watch 窄尺恒 0 vs A10 宽尺 127 条双尺分裂」:踏空集中在哪条拦截原因一查即知。
    老行无 blocked_by(D3 前写入)归 unclassified(诚实 · 随新写累积细化)。
    """
    from src.db.pool import db_session

    sql = """
        SELECT COALESCE(applicable_setup->>'blocked_by', 'unclassified') AS blocked_by,
               COALESCE(applicable_setup->>'track', '?') AS track,
               COUNT(*) AS n
        FROM reflections
        WHERE failure_pattern = 'missed_opportunity'
          AND created_at >= now() - interval '30 days'
          -- 2026-09-28(DEC-256):误把持仓 hold 记成踏空的 67 条已标 superseded,不再进聚合
          AND status <> 'superseded'
        GROUP BY 1, 2 ORDER BY n DESC
    """
    try:
        with db_session() as conn, conn.execute(sql) as cur:
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 聚合失败不阻塞主体
        logger.warning(f"missed_reflections_agg · {type(e).__name__}: {e!s:.120}")
        return []


def _write_missed_opportunity_pg(
    today: date_type,
    detection: dict[str, Any],
    reflect: dict[str, Any] | None = None,
    reflections_agg: list[dict[str, Any]] | None = None,
) -> int:
    """写 intraday_analysis 一行 · task_id='missed_opportunity_watch' · 三层 JSONB"""
    from src.db.pool import db_session

    data_layer = {
        "total_candidates": detection["total_candidates"],
        "candidates_high": detection["high_list"],
        "candidates_med": detection["med_list"],
        "candidates_low": detection["low_list"],
    }
    analysis_layer = {
        "high_count": detection["high_count"],
        "med_count": detection["med_count"],
        "low_count": detection["low_count"],
        "none_count": detection["none_count"],
        "lookback_days": detection["lookback_days"],
        "thresholds": {
            "HIGH": f">={_MISSED_OPP_HIGH_PCT}%",
            "MED": f">={_MISSED_OPP_MED_PCT}%",
            "LOW": f">={_MISSED_OPP_LOW_PCT}%",
        },
        "reflections_agg_30d": reflections_agg or [],
        "auto_reflect": reflect or {},
    }
    meta_layer = {
        "version": "v8.1",
        "dec": "DEC-085 Step 11 + DEC-158 D3(废窄尺恒0 · 宽尺聚合接通)",
        "purpose": "期望值机器使命(DEC-128)· 漏机会回看(在池全量早期标)+ 30 天踏空聚合",
    }
    sql = """
        INSERT INTO intraday_analysis
            (date, task_id, category, scope, themes, stock_codes,
             data_layer, analysis_layer, meta_layer, confidence,
             data_freshness, source_type)
        VALUES (%(date)s, 'missed_opportunity_watch', 'anomaly', 'global',
                NULL, %(codes)s,
                %(data)s, %(analysis)s, %(meta)s,
                10, 'L1', 'local_fetch')
    """
    all_codes = [
        c["code"] for c in (detection["high_list"] + detection["med_list"] + detection["low_list"])
    ]
    with db_session() as conn:
        conn.execute(
            sql,
            {
                "date": today,
                "codes": Jsonb(all_codes),
                "data": Jsonb(data_layer),
                "analysis": Jsonb(analysis_layer),
                "meta": Jsonb(meta_layer),
            },
        )
    return 1


_AUTO_REFLECT_T5_ALPHA_PCT = 5.0
_AUTO_REFLECT_DAILY_LIMIT = 10  # 单日最多写 10 条(取最严重 · 防灌爆)
_AUTO_REFLECT_LOOKBACK_DAYS = 30

# 候选侧「看了没买」的决策(decision_class='candidate_verdict' · action observe ∪ 0101 前折叠成 hold 的旧行)·
# raw action 走 source_chain 精筛 · 🔴 2026-09-28 起持仓侧(portfolio_action / 决策时已持有)一律不进(见 WHERE 注释)
# ⚠️ DEC-158 D3(2026-07-04)· 加 holding_horizon + 武装状态(blocked_by 结构化推断用)·
# COUNT(*) OVER () 供「今日截断 · 实际合格 N 条」透明输出(日限 10 保留 · 不再静默截)
_AUTO_REFLECT_SQL = f"""
    SELECT d.decision_id, d.stock_code,
           COALESCE(s.name, d.stock_code) AS name,
           d.source_chain->>'p0_1_action' AS raw_action,
           d.action_type::text AS action_type,
           d.confidence, COALESCE(d.t5_alpha_x, d.t5_alpha) AS t5_alpha, d.task_id, d.holding_horizon,
           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date AS cn_day,
           d.entry_stage_at_decision AS entry_stage,
           -- 🔴 W8(DEC-338):夜里不再挂买入执行腿 ⇒ 「武装过」只剩观察腿(tier='advisory' · 研究票确认位 · 只推信息卡)可判
           EXISTS (SELECT 1 FROM trigger_ledger tl
                   WHERE tl.source_decision_id = d.decision_id AND tl.tier = 'advisory') AS was_armed,
           COUNT(*) OVER () AS total_eligible
    FROM decision_observations d
    LEFT JOIN stocks s ON s.code = d.stock_code
    WHERE d.domain = 'stocks'
      AND d.voided_at IS NULL
      -- 🔴 2026-09-28 · 只认候选侧:踏空 = 「看了没买、其后跑赢」;持仓 hold 是拿着的票涨了,不是踏空。
      -- 实证:08-08 起 33 条自动反思里 32 条是 portfolio_action 的持仓 hold(例 XXXXXX 反思 b2420eab),候选侧只 1 条
      AND d.decision_class = 'candidate_verdict'
      -- 2026-09-28 · 候选侧的落库形态 = observe(0101 起)∪ hold(0101 前 observe / watch_add 折叠成 hold 的旧行);
      -- 原写法只认 hold ⇒ 0101 之后的候选 observe 一条都进不来,这是 32/33 全是持仓行的另一半原因
      AND d.action_type IN ('observe', 'hold')
      -- 2026-09-28 · 双保险:决策时已持有该票(position_before 大于 0)⇒ 不是踏空,不论 decision_class 怎么标
      -- (LLM 可显式传 decision_class · 实证 XXXXXX 决策 d446f02d 08-05 持仓 hold 被标成 candidate_verdict)
      AND COALESCE(d.position_before, 0) <= 0
      -- ⚠️ DEC-173 批3 A1 反向面(ISSUE-23 · 2026-08-08)· **T+1 降级减仓排除在「踏空」之外**:
      -- 那类行的 action 也是 'hold',但它判的是**减仓**;涨了叫「卖飞」不叫「踏空」,
      -- 教训模板(未升级 trial / 信心闸 / 名额 / 未武装)整段是买入侧框架,套上去是错的分类。
      -- 它改走 reflections.UNREFLECTED_FAILED_SELECT_SQL 的**卖出臂**(同批已改行级判据)。
      AND NOT {_SELL_SIDE_ROW_D}
      AND COALESCE(d.actually_executed, FALSE) = FALSE
      -- DEC-272 ④⑤(0288):踏空读新尺(开盘入场 · 市值匹配)· 新尺未回填才退回旧尺(沪深300)
      AND COALESCE(d.t5_alpha_x, d.t5_alpha) > %(threshold)s
      AND d.decision_date >= CURRENT_DATE - %(lookback)s::int
      AND NOT EXISTS (SELECT 1 FROM reflections r WHERE r.decision_id = d.decision_id)
    ORDER BY COALESCE(d.t5_alpha_x, d.t5_alpha) DESC
    LIMIT %(limit)s
"""


def _infer_blocked_by(row: dict[str, Any]) -> str:
    """DEC-158 D3 · 拦截原因粗分枚举(诚实分类 · 推不出即 unclassified 不硬编).

    armed_not_fired = 挂了观察腿但市场没到确认位(🔴 W8 · DEC-338 起只剩观察腿可判:观察腿只推信息卡、不是买单,
    「没到价」说的是确认位没到,不是「单子挂着没成交」;枚举值照旧,历史行里的买入执行腿那一半照留只读)·
    unclassified = 决策时 veto 原因未结构化落库(占大头也如实 · 细化靠 veto_rules 账本)。
    🔴 2026-10-18(审计 E-2):`low_confidence`(信心 <6 ⇒「信心闸压制」)撤 —— 信心已降为输入、不进闸不进排序
    (DEC-214 / DEC-218 ⑨),再这样归因 = 把踏空记到一道不存在的闸上;历史行里的 `low_confidence` 照留(只读)。
    """
    if row.get("was_armed"):
        return "armed_not_fired"
    return "unclassified"


def _auto_reflect_missed_opportunities(today: date_type) -> dict[str, Any]:
    """DEC-128 A10 · 踏空自动反思(观察未执行 t5_alpha>5% → 机器写 reflection · 0 LLM)

    把「踏空」做成可度量学习闭环(原口号「漏机会比骚扰严重 100 倍」已由 DEC-218 ⑨「买点卖点同为机会」取代):reflections 表(DEC-090 基建已 ship)
    + failure_pattern='missed_opportunity' + created_by='system_auto'(alembic 0077)。
    去重:NOT EXISTS reflections(每决策一次)· 单日 ≤10 条取最严重 · skill-81/04
    决策前 query_reflections 自动读到踏空教训。失败单条隔离不阻塞主 job。
    🔴 2026-09-28 起只认候选侧(`candidate_verdict` · 决策时未持有)—— 持仓 hold 涨了不叫踏空(判据见 SQL 注释)。
    """
    from src.db import reflections as refl_db
    from src.db.pool import db_session

    written = 0
    try:
        with (
            db_session() as conn,
            conn.execute(
                _AUTO_REFLECT_SQL,
                {
                    "threshold": _AUTO_REFLECT_T5_ALPHA_PCT,
                    "lookback": _AUTO_REFLECT_LOOKBACK_DAYS,
                    "limit": _AUTO_REFLECT_DAILY_LIMIT,
                },
            ) as cur,
        ):
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 反思扫描失败不阻塞 missed_opp 主体
        logger.warning(f"auto_reflect · 扫描失败 · {type(e).__name__}: {e!s:.120}")
        return {"written": 0, "total_eligible": 0, "truncated": 0}
    # DEC-158 D3 · 日限截断透明(no silent caps):合格 N > 限 10 → 显式 log
    total_eligible = int(rows[0]["total_eligible"]) if rows else 0
    if total_eligible > _AUTO_REFLECT_DAILY_LIMIT:
        logger.warning(
            f"auto_reflect · 今日截断:实际合格 {total_eligible} 条 > 日限 "
            f"{_AUTO_REFLECT_DAILY_LIMIT}(取 t5_alpha 最严重 · 其余次日续写)"
        )
    for r in rows:
        # 2026-09-28 · 候选 observe 行现在进得来;source_chain 缺 p0_1_action 时退回真 action,不再一律印成 hold
        raw = r.get("raw_action") or r.get("action_type") or "observe"
        lesson = (
            f"踏空自动反思(DEC-128 A10 机器生成 {today.isoformat()}):"
            f"{r['stock_code']} {r['name']} 在 {r['cn_day']} 被 {r.get('task_id') or '未知任务'} "
            f"标为 {raw}(信心 {r.get('confidence')})后未执行,其后 t5_alpha "
            f"+{float(r['t5_alpha']):.2f}%(>{_AUTO_REFLECT_T5_ALPHA_PCT}% 阈值)显著跑赢基准。"
            # 🔴 2026-10-18(审计 E-2):原列「信心闸 / 拥挤 / 名额」三道已撤的闸 + 「漏机会比骚扰严重 100 倍」(DEC-218 ⑨ 已取代)
            f"复盘当时没买的原因(段位判断 / 默认先验 · 可推翻 / 红旗 hard / 程序底线 / 观察腿没到确认位);"
            f"白天执行官买没买、为什么没买看机会账执行官四格(DEC-338);"
            f"若属先验误拦,周会念读数写提案(DEC-289 P6)。买点与卖点同为机会(哲学 7 · DEC-218 ⑨)。"
        )
        setup: dict[str, Any] = {"code": r["stock_code"], "domain": "stocks"}
        if r.get("entry_stage"):
            setup["stage"] = str(r["entry_stage"])
        setup["blocked_by"] = _infer_blocked_by(r)
        if r.get("holding_horizon"):
            setup["track"] = str(r["holding_horizon"])
        if r.get("task_id"):
            setup["task"] = str(r["task_id"])
        try:
            refl_db.insert_reflection(
                failure_pattern="missed_opportunity",
                lesson_text=lesson,
                confidence_1_10=4,
                status="observation",  # 机器观察不是教训 · 不默认进决策路径(0118)
                created_by="system_auto",
                applicable_setup=setup,
                decision_id=str(r["decision_id"]),
            )
            written += 1
        except Exception as e:  # noqa: BLE001 · 单条失败隔离
            logger.warning(
                f"auto_reflect · {r['stock_code']} 写入失败 · {type(e).__name__}: {e!s:.120}"
            )
            continue
    if written:
        logger.info(f"auto_reflect_missed_opportunities · written={written}(A10 踏空闭环)")
    falsified = _falsify_contradicted_observations()
    return {
        "written": written,
        "total_eligible": total_eligible,
        "truncated": max(0, total_eligible - _AUTO_REFLECT_DAILY_LIMIT),
        "falsified_by_t20": falsified,
    }


_FALSIFY_SQL = """
UPDATE reflections r
SET status = 'falsified',
    -- ⚠️ 百分号必须双写 —— psycopg 把裸的那个字符当占位符起始,**连 SQL 注释里的也算**
    -- (本文这行第一版就因为注释里写了一个裸的而整条 SQL 挂掉);
    -- 而本函数的 try/except 会把 ProgrammingError 吞成「复核了 0 条」= 静默失效。
    status_note = '写入时按 t5_alpha ' || to_char(COALESCE(d.t5_alpha_x, d.t5_alpha), 'FM999990.00') ||
                  '%% 判「踏空」,t20_alpha ' || to_char(COALESCE(d.t20_alpha_x, d.t20_alpha), 'FMN') ||
                  '%% 已把它推翻 —— 该票 20 日后跑输基准,当时不买是对的。' ||
                  '(auto_reflect t20 复核 · ' || %(today)s || ')'
FROM decisions d
WHERE d.decision_id = r.decision_id
  AND r.status = 'observation'
  AND r.failure_pattern = 'missed_opportunity'
  -- DEC-272 ④⑤:复核同读新尺(未回填退旧尺)
  AND COALESCE(d.t20_alpha_x, d.t20_alpha) IS NOT NULL
  AND COALESCE(d.t20_alpha_x, d.t20_alpha) < 0
RETURNING r.id
"""


def _falsify_contradicted_observations() -> int:
    """t20 回填后复核踏空观察:被推翻的如实标 falsified,不留着当教训(0 LLM).

    ## 为什么必须有这一步

    踏空判据是 **t5_alpha > 5%**,写完就不再回头看。2026-08-09 全量真核:
    187 条踏空条里 **48 条(31%)t20 已转负** —— 也就是「t5 涨了判你踏空,t20 它反而
    跑输了」。这 48 条当时以 confidence 7 的身份留在库里,而 `query_reflections` 按
    confidence 降序端给持仓法庭和 skill-04 决策门 ⇒ **系统在拿被证伪的后视镜教自己追高**。

    只写不复核 = 教训库只会朝一个方向长偏。复核不是洁癖,是让这条闭环真的闭上。
    """
    from src.db.pool import db_session

    try:
        with (
            db_session() as conn,
            conn.execute(_FALSIFY_SQL, {"today": today_cn().isoformat()}) as cur,
        ):
            n = len(cur.fetchall())
    except Exception as e:  # noqa: BLE001 · 复核失败不阻塞主 job(旁路范式)
        logger.warning(f"auto_reflect · t20 复核失败 · {type(e).__name__}: {e!s:.120}")
        return 0
    if n:
        logger.info(f"auto_reflect · t20 复核把 {n} 条踏空观察标为 falsified(不再以教训身份服役)")
    return n


@scheduled_job(
    trigger="cron",
    operation="missed_opportunity_watch",
    trading_day_only=True,
    # ⚠️ DEC-171 批1⑤(2026-08-01)· 22:30→19:25 前移(preflight_I §3.2:v4 消费者=复盘官
    # 段4[20:30 研究会内];输入=daily_quotes 15:30 + tn_returns 16:00 已齐)
    hour=19,
    minute=25,
    day_of_week="mon-fri",
)
def job_missed_opportunity_watch() -> dict[str, object]:
    """v8 漏机会监控 · 工作日 22:30 · 7 天回看 candidate_pool 早期标

    DEC-085 Step 11 NEW · 期望值机器使命(载体不静默 · 买点与卖点同为机会 · 哲学 7 · DEC-128)· 让系统从历史漏机会学习不重复犯错
    DEC-128 A10 NEW · 附加踏空自动反思(观察未执行 t5_alpha>5% → reflections 机器写)
    """
    today = today_cn()
    detection = _detect_missed_opportunity(today, lookback_days=_MISSED_OPP_LOOKBACK_DAYS)
    # DEC-158 D3 · 先反思后写行(行内含 30 天聚合 + 截断透明 · evening 一行读全)
    reflect = _auto_reflect_missed_opportunities(today)
    agg = _aggregate_missed_reflections_30d()
    inserted = _write_missed_opportunity_pg(today, detection, reflect=reflect, reflections_agg=agg)
    logger.info(
        f"missed_opportunity_watch · total={detection['total_candidates']} "
        f"HIGH={detection['high_count']} MED={detection['med_count']} "
        f"LOW={detection['low_count']} inserted={inserted} "
        f"auto_reflected={reflect['written']}/{reflect['total_eligible']} "
        f"agg_groups={len(agg)}"
    )
    return {
        "total_candidates": detection["total_candidates"],
        "high_count": detection["high_count"],
        "med_count": detection["med_count"],
        "low_count": detection["low_count"],
        "inserted": inserted,
        "auto_reflected": reflect["written"],
        "auto_reflect_eligible": reflect["total_eligible"],
        "auto_reflect_truncated": reflect["truncated"],
    }


__all__ = [
    "ANOMALY_MILD_PCT_THRESHOLD",
    "ANOMALY_STRONG_PCT_THRESHOLD",
    "DILUTION_HIGH_THRESHOLD",
    "DILUTION_LOW_THRESHOLD",
    "EXPECTED_FETCH_COUNTS_AT_1830",
    "REGIME_BEAR_THRESHOLD",
    "REGIME_BULL_THRESHOLD",
    "_AKSHARE_ALERT_THRESHOLD",
    "_classify_board",
    "_compute_regime",
    "_read_today_board_rows",
    "_read_today_fetch_counts",
    "_reset_akshare_failure_counter",
    "_safe_akshare_call",
    "_detect_stale_pg_tables",
    "_get_retry_callable",
    "_list_today_fail_tasks",
    "job_auto_backfill_eod",
    "job_daily_fetch_health_report",
    "job_morning_backfill",
    "job_regime_check",
    "job_regime_context_build",
    "build_regime_context",
    "_build_meta_layer",
    "_calc_per_stock_dilution",
    "_classify_anomalies",
    "_read_latest_holdings_snapshot",
    "_read_today_lhb_actions",
    "insert_local_fetch",
    "endgame_layer",
    "job_fetch_insider_trades_eod",
    "job_fetch_limit_up_15min",
    "limit_up_layer",
    "job_fetch_share_pledge_weekly",
    "job_fetch_southbound_flow_eod",
    # DEC-085 v8 Step 11 NEW(2026-05-28)· missed_opportunity_watch
    "_detect_missed_opportunity",
    "_write_missed_opportunity_pg",
    "job_missed_opportunity_watch",
]
