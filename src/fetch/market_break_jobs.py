"""休市段停机两班(2026-10-16 · 用户:(略))

- `break_eve`(交易日 20:22 · 只在 L 当天动):先跑政策表里 `advance` 的(持仓 / 净值快照),等此刻在跑的 job
  跑完,推一张「可以关机」卡(复市前一天几点起开机 · 开机后补跑哪些)。
- `break_catchup`(每 10 分钟 · 只在 P 当天开机后、或 P 没开机而复市日 08:40 前动 · 一个休市段只跑一次):
  先按最后交易日复检一遍过期表(`morning_backfill` 同一个函数 · P 的「上一交易日」就是 L),再按政策表顺序
  补跑停机窗里真落进来的 `defer` job。成败统一进返回体(有失败 ⇒ 一张软失败卡)。

日历单一真相 `src/core/market_break.py` · 政策单一真相 `src/scheduler/market_break_policy.py`。
两班都调各 job 的**原函数**(不经调度包装):包装会按「今天是不是交易日」与停机窗把它们挡掉。
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.market_break import (
    BJ,
    P_BOOT,
    break_of,
    is_last_before_break,
    span_days,
    window,
)
from src.core.time_utils import now_cn, today_cn, trading_day_or_none
from src.scheduler.market_break_policy import ADVANCE, DEFER, ops_with
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
STATE_PATH = ROOT / "var" / "state" / "market_break_catchup.json"
#: P 没开机时,复市日几点前还补(晚于此 ⇒ 盘前作战链已起,补跑让位 · 漏的由开机漏跑卡点名)
LATE_BOOT_DEADLINE = dt_time(8, 40)
#: 「可以关机」卡等在途 job 跑完的上限(秒)
EVE_WAIT_S = 600


# ── 停机窗里真落进来的 defer job(按各 job 自己的 cron 算 · 与盘点脚本同一算法)──
_NON_TRIGGER_KW = ("misfire_grace_time", "coalesce", "max_instances", "jitter", "next_run_time")


def fires_in(job: Any, start: datetime, end: datetime) -> list[datetime]:
    """registry 里一个 job 在 `[start, end)` 内的 fire 时刻(cron / interval · trading_day_only 非交易日不算)."""
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger

    kw = {k: v for k, v in dict(job.trigger_kwargs).items() if k not in _NON_TRIGGER_KW}
    if job.trigger == "cron":
        trig: Any = CronTrigger(timezone=BJ, **kw)
    elif job.trigger == "interval":
        trig = IntervalTrigger(timezone=BJ, start_date=start, **kw)
    else:
        return []
    out: list[datetime] = []
    prev: datetime | None = None
    cur = start - timedelta(microseconds=1)
    for _ in range(20_000):
        nxt = trig.get_next_fire_time(prev, cur)
        if nxt is None or nxt >= end:
            break
        if not (job.trading_day_only and trading_day_or_none(nxt.date()) is False):
            out.append(nxt)
        prev, cur = nxt, nxt + timedelta(seconds=1)
    return out


def deferred_in_window(last: date, pre_open: date, jobs: list[Any] | None = None) -> list[str]:
    """本休市段停机窗里至少落进一班的 `defer` job(按政策表顺序)."""
    from src.scheduler.registry import collect_registered

    start, end = window(last, pre_open)
    by_op = {j.operation: j for j in (jobs if jobs is not None else collect_registered())}
    return [op for op in ops_with(DEFER) if op in by_op and fires_in(by_op[op], start, end)]


# ── 需要改参数的补跑(其余调原函数)──
def _ann_nontrading_span(last: date, pre_open: date) -> dict[str, Any]:
    """停机期间每个非交易日(P 自己那两班照常 ⇒ 不含 P)按公告日各补取一遍."""
    from src.fetch.tushare_supplement import ann_date_tables, supplement_table

    days = [d for d in span_days(last, pre_open) if d != pre_open]
    out: dict[str, Any] = {}
    for d in days:
        for name in ann_date_tables():
            try:
                r = supplement_table(name, target_date=d)
                out[f"{name}@{d}"] = r.get("status")
            except Exception as e:  # noqa: BLE001 · 单表单日不阻塞
                out[f"{name}@{d}"] = f"fail: {type(e).__name__}: {e!s:.80}"
    fail = [k for k, v in out.items() if str(v).startswith("fail")]
    return {
        "days": [str(d) for d in days],
        "tables": len(out),
        **({"error": f"失败 {fail}"} if fail else {}),
    }


def _research_reports_span(last: date, pre_open: date) -> dict[str, Any]:
    """研报回看窗放大到 L 前一天起(原 2 天回看在周日只看得到周六周日)."""
    from src.fetch.intel_jobs import (
        _fetch_research_reports_market_wide,
        upsert_research_report_records,
    )

    lookback = (pre_open - last).days + 2
    records = _fetch_research_reports_market_wide(lookback_days=lookback)
    if not records:
        return {"fetched": 0, "lookback_days": lookback}
    return {"lookback_days": lookback, **upsert_research_report_records(records)}


def _chip_persona_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.chip_persona import run_chip_persona_supplement

    return run_chip_persona_supplement(last)


def _benchmark_retry_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.benchmark_jobs import run_benchmark_retry

    return dict(run_benchmark_retry(last))


def _tushare_late_retry_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.intel_jobs import run_tushare_late_retry

    return dict(run_tushare_late_retry(last))


def _completeness_retry_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.tushare_supplement import run_completeness_retry

    return run_completeness_retry(last)


# DEC-341 包 E1:四个夜里的读数作业不带日期时按 today 算,而开机补跑那天(P)多半不是交易日 ⇒ 一律按 L 算
def _market_dims_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.market_dims import run_market_dims

    return dict(run_market_dims(last))


def _path_base_rate_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.path_base_rate import run_path_base_rate

    return dict(run_path_base_rate(last))


def _external_map_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.external_map import run_external_map

    return dict(run_external_map(last))


def _reg_line_close_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.fetch.reg_line import run_reg_line

    return dict(run_reg_line(last, edition="close"))


# 派工单 R3 §3:跷跷板对作业按 today 算 ⇒ 开机补跑按 L 算(同一个本体 `run_seesaw_pairs` · 同日整日重写 · 幂等)
def _seesaw_pairs_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.db.pool import db_session
    from src.fetch.seesaw_pairs import run_seesaw_pairs

    with db_session() as conn:
        res = run_seesaw_pairs(conn, last)
        conn.commit()
    return dict(res)


# DEC-341 包 B1:滚动门槛现值作业不带日期时按 today 算 ⇒ 开机补跑按 L 算(同一个本体 · 幂等 · 同日同键同桶整行覆盖)
def _rolling_thresholds_for_last(last: date, pre_open: date) -> dict[str, Any]:  # noqa: ARG001
    from src.analytics.rolling_thresholds import job_body

    return dict(job_body(last))


#: 补跑清单末尾固定再跑的(在前面全部补数之后 · 已在清单里不重复)。
#: `refresh_tn_returns`(交易日 16:00 · 决策 T+N 回填)—— 2026-10-25 周会 `#1001`:段前最后交易日数据晚到
#:   (行情池烧穿 ⇒ 当日收盘晚上才由应急源补进)时 16:00 那班吃不到当日收盘,下一班要到复市日 16:00,
#:   而周日夜庭的自评页 / 段 C 与周会都在那之前读 T+1;10-25 手动补跑新填新尺 T+1 213 格(10-22 批补 139 · 10-23 批 74 · 回执 `t1_return_x: 213`)。
#:   工作日不受影响(次日 16:00 早于当晚 00:01 开庭)⇒ 只在休市段补跑里补这一班。
#:   2026-10-26 起烧穿日 17:20 `tushare_backup` 补进当日收盘行后已同晚重算四张派生账(`REDERIVE_AFTER_QUOTES_FILL`);
#:   这一班留作兜底(补行晚于 20:20 · 段前日提前关机 · 当晚重算失败)。
CATCHUP_TAIL: tuple[str, ...] = ("refresh_tn_returns",)


SPECIAL_HANDLERS: dict[str, Callable[[date, date], Any]] = {
    "tushare_supplement_ann_nontrading": _ann_nontrading_span,
    "fetch_research_reports_eod": _research_reports_span,
    "chip_persona_supplement": _chip_persona_for_last,
    # 🔴 2026-10-18(审计 A-4):L 晚间三个补跑档按 L 取数(P 当天 today 是非交易日)
    "fetch_benchmark_quotes_eod_retry": _benchmark_retry_for_last,
    "tushare_supplement_late_retry": _tushare_late_retry_for_last,
    "tushare_supplement_completeness_retry": _completeness_retry_for_last,
    # DEC-341 包 E1:夜里四个读数作业按 L 补
    "market_dims": _market_dims_for_last,
    "path_base_rate": _path_base_rate_for_last,
    "external_map": _external_map_for_last,
    "reg_line_close": _reg_line_close_for_last,
    # 派工单 R3 §3:跷跷板对按 L 补(排在滚动门槛之前 · 顺序以 BREAK_POLICY 为准)
    "seesaw_pairs": _seesaw_pairs_for_last,
    # DEC-341 包 B1:滚动门槛现值按 L 补
    "rolling_thresholds": _rolling_thresholds_for_last,
}


def _raw(job: Any) -> Callable[[], Any]:
    return getattr(job.func, "__wrapped__", job.func)


def _run_one(op: str, job: Any | None, last: date, pre_open: date) -> dict[str, Any]:
    """跑一个 op(处理函数或原函数)· 返 {ok, took_s, result | error}.

    🔴 全盘复盘 12-03 C-4(M120):补跑的那一次**在原作业名下**也写一行回执(`detail.via = break_catchup` · 带休市段)——
    原来只记在 `break_catchup` 名下,按原作业名数回执的检查对 7 个周末作业报假缺(W7a 表里两个判「没人用」一个判「存疑」是误判)。"""
    from datetime import UTC

    from src.db.job_receipts import begin_collect, end_collect

    started = datetime.now(UTC)
    slot, token = begin_collect()
    try:
        out = _run_one_inner(op, job, last, pre_open)
    finally:
        end_collect(token)
    if job is not None or op in SPECIAL_HANDLERS:
        _catchup_receipt(op, started, out, slot, last, pre_open)
    return out


def _catchup_receipt(
    op: str,
    started: datetime,
    out: dict[str, Any],
    slot: dict[str, Any],
    last: date,
    pre_open: date,
) -> None:
    """原作业名下的一行回执(fail-open · 写不进只留日志 · 与调度器装饰器同一个写口同一个开关)."""
    from src.scheduler.registry import _write_receipt

    status = "ok" if out.get("ok") else "fail"
    _write_receipt(
        op,
        started_at=started,
        status=status,
        slot=slot,
        via="break_catchup",
        break_last=str(last),
        break_pre_open=str(pre_open),
        error=out.get("error"),
    )


def _run_one_inner(op: str, job: Any | None, last: date, pre_open: date) -> dict[str, Any]:
    from src.scheduler.registry import _detect_soft_fail

    t0 = time.perf_counter()
    try:
        if op in SPECIAL_HANDLERS:
            res = SPECIAL_HANDLERS[op](last, pre_open)
        elif job is None:
            return {"ok": False, "error": "不在册(政策表过期?)"}
        else:
            res = _raw(job)()
        soft = _detect_soft_fail(res)
        out: dict[str, Any] = {"ok": soft is None, "took_s": round(time.perf_counter() - t0, 1)}
        if soft is not None:
            out["error"] = str(soft)[:200]
        return out
    except Exception as e:  # noqa: BLE001 · 一个失败不挡后面
        logger.exception(f"market_break · {op} 补跑失败")
        return {
            "ok": False,
            "took_s": round(time.perf_counter() - t0, 1),
            "error": f"{type(e).__name__}: {e!s:.160}",
        }


# ── 补跑班 ──
def _load_state() -> dict[str, Any]:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )


def catchup_target(now: datetime) -> tuple[date, date] | None:
    """此刻该补哪个休市段:P 当天开机后 ⇒ 本段;复市日 08:40 前且昨天是 P ⇒ 昨天那段(P 没开机)· 否则 None."""
    today = now.astimezone(BJ).date()
    b = break_of(today)
    if b is not None and today == b[1] and now.astimezone(BJ).time() >= P_BOOT:
        return b
    if trading_day_or_none(today) is True and now.astimezone(BJ).time() < LATE_BOOT_DEADLINE:
        yb = break_of(today - timedelta(days=1))
        if yb is not None and yb[1] == today - timedelta(days=1):
            return yb
    return None


def run_catchup(last: date, pre_open: date, *, jobs: list[Any] | None = None) -> dict[str, Any]:
    """补跑一个休市段:先按 L 复检过期表,再按政策表顺序补 defer(纯编排 · 写状态由调用方)."""
    from src.scheduler.registry import collect_registered

    reg = jobs if jobs is not None else collect_registered(include_disabled=False)
    by_op = {j.operation: j for j in reg}
    ops = ["morning_backfill", *deferred_in_window(last, pre_open, reg)]
    ops += [op for op in CATCHUP_TAIL if op not in ops]
    results: dict[str, Any] = {}
    for op in ops:
        logger.info(f"market_break · 补跑 {op}(休市段 {last} → {pre_open})")
        results[op] = _run_one(op, by_op.get(op), last, pre_open)
    failed = [op for op, r in results.items() if not r.get("ok")]
    out: dict[str, Any] = {
        "last": str(last),
        "pre_open": str(pre_open),
        "ran": ops,
        "results": results,
    }
    if failed:
        # 2026-11-08:原文只列作业名 ⇒ 10-18 ~ 11-08 四个周日都报「['morning_backfill']」而原因要翻日志;每个失败带上它自己的 error
        why = " | ".join(f"{op}: {str(results[op].get('error') or '?')[:160]}" for op in failed)
        out["error"] = f"休市段补跑 {len(failed)}/{len(ops)} 个失败 · {failed} · {why}"
    return out


@scheduled_job(trigger="interval", operation="break_catchup", minutes=10)
def job_break_catchup() -> dict[str, Any] | None:
    """每 10 分钟 · 复市前一天开机后补跑停机窗里落进来的任务(一个休市段一次 · 见模块头)."""
    target = catchup_target(now_cn())
    if target is None:
        return None
    last, pre_open = target
    state = _load_state()
    if str(pre_open) in state:
        return None
    state[str(pre_open)] = {"started_at": now_cn().isoformat(timespec="seconds"), "last": str(last)}
    _save_state(state)  # 先占位:补跑中途进程被杀也不会每 10 分钟从头再跑一遍(漏的由日志与卡点名)
    out = run_catchup(last, pre_open)
    state = _load_state()
    state[str(pre_open)] = {
        **state.get(str(pre_open), {}),
        "done_at": now_cn().isoformat(timespec="seconds"),
        "ran": out["ran"],
        "failed": [op for op, r in out["results"].items() if not r.get("ok")],
    }
    _save_state(state)
    logger.info(f"market_break · 休市段 {last} → {pre_open} 补跑完成 · {len(out['ran'])} 个")
    return out


# ── L 当天停机前一班 ──
def _inflight_now(exclude: str) -> list[str]:
    """此刻还在跑的 job(读调度器日志整份的 job 事件行 · 与部署脚本同一判据与读面)· 读不到 ⇒ 空."""
    try:
        from scripts.deploy_prod_migration import _inflight_texts, inflight_jobs

        return [j for j in inflight_jobs(_inflight_texts(), now=datetime.now(BJ)) if j != exclude]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"market_break · 读在途 job 失败 · {type(e).__name__}: {e!s:.120}")
        return []


def ready_card_lines(
    last: date, pre_open: date, advanced: dict[str, Any], deferred: list[str], inflight: list[str]
) -> list[str]:
    """「可以关机」卡正文(纯函数)."""
    wd = "一二三四五六日"[pre_open.weekday()]
    adv = " · ".join(f"{op} {'✅' if r.get('ok') else '❌'}" for op, r in advanced.items()) or "无"
    lines = [
        f"**{pre_open:%m-%d}(周{wd}){P_BOOT:%H:%M} 起开机**:开机后约 10~20 分钟自动补跑 {len(deferred)} 个停机期间的任务",
        f"停机前已先跑:{adv}",
    ]
    if inflight:
        lines.append(f"⚠️ 还有 {len(inflight)} 个在跑:{' · '.join(inflight[:8])} —— 等它们跑完再关")
    if deferred:
        order = ops_with(DEFER)
        first_weekly = (
            order.index("trader_stats_weekly") if "trader_stats_weekly" in order else len(order)
        )
        tail = [op for op in deferred if op in order and order.index(op) < first_weekly]
        lines.append(
            f"补跑:最后交易日晚间收尾 {len(tail)} 个(公告 / 研报 / 互动问答 / 筹码复核 / 一致看多重算等)· "
            f"周 / 月任务与运维 {len(deferred) - len(tail)} 个(含周备份 → NAS)· 完整清单进当天 18:20 运维日报"
        )
    lines.append(f"周锚轻会 / 周会 / 夜链在 {pre_open:%m-%d} 照常(电脑开着即可)")
    return lines


@scheduled_job(trigger="cron", operation="break_eve", trading_day_only=True, hour=20, minute=22)
def job_break_eve() -> dict[str, Any] | None:
    """交易日 20:22 · 段前最后交易日停机前:先跑 advance、等在途跑完、推「可以关机」卡(见模块头)."""
    today = today_cn()
    if not is_last_before_break(today):
        return None
    b = break_of(today)
    if b is None:
        return None
    last, pre_open = b
    from src.scheduler.registry import collect_registered

    by_op = {j.operation: j for j in collect_registered()}
    advanced = {op: _run_one(op, by_op.get(op), last, pre_open) for op in ops_with(ADVANCE)}
    deadline = time.monotonic() + EVE_WAIT_S
    inflight = _inflight_now("break_eve")
    while inflight and time.monotonic() < deadline:
        time.sleep(30)
        inflight = _inflight_now("break_eve")
    deferred = deferred_in_window(last, pre_open)
    lines = ready_card_lines(last, pre_open, advanced, deferred, inflight)
    status = "not_sent"
    try:
        from src.feishu.alerts import _safe_send
        from src.feishu.cards import CardPayload

        payload = CardPayload(
            template="D",
            urgency="normal",
            title=(
                "🌙 收盘链已跑完 · 可以关机"
                if not inflight
                else "🌙 收盘链快跑完 · 等在跑的结束再关机"
            ),
            info_lines=lines,
            guidance=[
                "关机前不用做别的;开机后补跑是自动的,完成情况进当天 18:20 运维日报",
                "这周不想关机也没关系:停机窗里的任务照样按同一张表跳过 / 补跑",
            ],
            project_action_block="🌙 休市段停机(0-LLM)",
            priority="normal",
        )
        status = str(_safe_send(payload, f"break_ready:{last}"))
    except Exception as e:  # noqa: BLE001 · 卡推不出去不影响停机
        logger.error(f"market_break · 「可以关机」卡推送失败 · {type(e).__name__}: {e!s:.150}")
    failed_adv = [op for op, r in advanced.items() if not r.get("ok")]
    out: dict[str, Any] = {
        "last": str(last),
        "pre_open": str(pre_open),
        "advanced": advanced,
        "deferred": deferred,
        "inflight": inflight,
        "card": status,
    }
    if failed_adv:
        out["error"] = f"停机前先跑失败 {failed_adv}"
    return out


__all__ = [
    "SPECIAL_HANDLERS",
    "catchup_target",
    "deferred_in_window",
    "fires_in",
    "job_break_catchup",
    "job_break_eve",
    "ready_card_lines",
    "run_catchup",
]
