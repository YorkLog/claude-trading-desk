"""T+N 回报回填核心(P1 学习闭环总闸 · DEC-087 · 2026-05-30)

提案 WINRATE_OPTIMIZATION_2026-05-30.md P1 总闸:把每个决策 / 游资动作变成真实结果数据点。
脚手架早已就位(migration 0005 注释"给 refresh_tn_returns.py 用 · 24/7 可跑 红线安全")·
唯独这个编排没写 → 学习闭环断接缝。本模块补上。

回填两条线(代码 docstring 即真相 · 见 decisions.py:316 / actions.py:209):
- decisions 线:update_tn(tn_return + **alpha**=个股 ret − 沪深300 ret)· 解锁 backtest 真先验(1c)
- actions 线:update_tn_returns(tn_return + **status**)· 解锁游资 / trader 胜率(skill-24/65/68)
- recommendation_outcomes 已冻结(写方随 W5j 删 · 原作业 outcome_review DEC-342 整件删)· 本模块不碰
- 🔴 DEC-272(2026-10-07 · 量尺体检 #2)· decisions 第三把尺 `*_x`:**决策时刻之后第一个可成交开盘**入场 →
  第 N 个交易日收盘(t1 / t5 / t10 / t20 + 逐笔承诺窗 realize),减**按总市值分档**的指数同窗收益。
  旧 `t{N}_return / t{N}_alpha / realize_*`(决策日收盘基 · 沪深300)一格不动、照旧回填;新尺口径单一真相
  `src.core.open_entry`,写方 `src.fetch.size_matched_alpha.refresh_decisions_open_entry`(只写 `*_x` 列)。
  为什么:庭 ~01:30 落库、最早 09:30 才能成交,旧尺却以当天 15:00 收盘为基 —— 买入侧 87 笔两基价收益差中位 3.25 个百分点、
  旧尺平均偏乐观 +1.03 个百分点;沪深300 当基准又把小盘风格混进超额(7 月 −7.48% vs 中证1000 −20.29%)。

关键正确性(零号铁律亲核):
- @transactional 自动注入 conn → update_tn / update_tn_returns 调用**不传 conn**(每行独立事务)
- decisions.decision_date 是 timestamptz(UTC aware)· daily_quotes.trade_date 是北京交易日 ·
  必须 astimezone(_CN_TZ).date() 转换(防错位 1 天 · DEC-047 时区钦定)
- actions.trade_date 是纯 DATE(无时区)· 直接 fromisoformat
- 单位:return + alpha 全**百分数**(随 daily_quotes.get_tn_return_and_status 的 *100)· 全链自洽
- get_tn_return_and_status 用 daily_quotes 表自身当交易日历(OFFSET n-1)· 未到日返 (None,suspended)
- base_date 非交易日(周末/节假日决策)→ trade_calendar 懒顺延下一交易日为基准 ·
  t1=基准日次一交易日 · 无 look-ahead(2026-06-11 · 治周日决策 t1/t5/t20 恒 NULL 永久盲区)

红线落实:纯数据无 LLM(红线 7/8 安全)· 24/7 可跑不写时段判断(红线 9)· 单行失败不阻断整批

⚠️ DEC-087 钦定(2026-05-30)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-087-winrate-p1-tn-returns-closed-loop-2026-05-30.md
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, cast

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ
from src.db import actions, benchmark_quotes, daily_quotes, decisions
from src.db.pool import db_session
from src.fetch import size_matched_alpha
from src.fetch.benchmark_jobs import ALPHA_BENCHMARK_CODE
from src.scheduler.registry import scheduled_job

logger = get_logger("db")

# tn_field → 交易日偏移
TN_FIELD_DAYS: dict[str, int] = {"t1": 1, "t5": 5, "t20": 20}

VALID_TARGETS: tuple[str, ...] = ("decisions", "actions")


def _decision_date_to_cn(iso_str: str) -> _dt.date | None:
    """decisions.decision_date(UTC aware ISO)→ 北京交易日 date

    防错位 1 天(DEC-047):evening 07:30 北京 = 前一日 23:30 UTC · 转北京才是正确交易日。
    已核实写入均 UTC aware(record_decision MCP 用 PG NOW() timestamptz · 2026-05-10 真测
    纠正过 8h 暗坑;decisions.insert 用 datetime.now(UTC))· naive 兜底当 UTC 仅防御 ·
    纯 date str 直接解析。
    """
    if not iso_str:
        return None
    try:
        dt = _dt.datetime.fromisoformat(iso_str)
    except ValueError:
        try:
            return _dt.date.fromisoformat(iso_str[:10])
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.UTC)
    return dt.astimezone(_CN_TZ).date()


def _date_from_iso(s: str) -> _dt.date | None:
    """actions.trade_date(纯 DATE ISO · 无时区)→ date"""
    if not s:
        return None
    try:
        return _dt.date.fromisoformat(s[:10])
    except ValueError:
        return None


_MAX_ROLL_FORWARD_DAYS = 15  # 最长法定假期 ~9 自然日 · 超出视为日历覆盖异常


def _effective_base_date(
    base_date: _dt.date, cache: dict[_dt.date, _dt.date | None]
) -> _dt.date | None:
    """非交易日 base 顺延到首个 >= 它的交易日(周末决策 T+N 永久盲区修复 · 2026-06-11)

    历史盲区:周日 weekly_review/sunday_briefing 决策 base_date 当日无 daily_quotes 行 →
    get_tn_return_and_status 恒返 (None,'suspended') → t1/t5/t20 恒 NULL 永不进学习闭环
    (实证 49 条 / N 决策)。
    口径(前向顺延):周日决策信息集 = 周一盘前决策 → base=顺延日(周一)收盘 ·
    t1=其次一交易日 · 无 look-ahead · 与既有"盘前决策 base=当日收盘"口径一致。
    交易日自反(MIN>=返自身)· trade_calendar 无覆盖/顺延>15 天 → None(skip 等周日
    22:00 trade_calendar_sync 扩年后自愈)。cache 为单次 run 局部 dict(禁 lru_cache:
    调度进程长驻 · 日历后补时 None 不能被永久缓存)。
    """
    if base_date in cache:
        return cache[base_date]
    eff: _dt.date | None = None
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT MIN(trade_date) AS d FROM trade_calendar"
                " WHERE trade_date >= %s AND is_trading_day",
                (base_date,),
            ) as cur,
        ):
            row = cur.fetchone()
            d = cast(dict, row).get("d") if row else None
        if isinstance(d, _dt.date):
            if (d - base_date).days <= _MAX_ROLL_FORWARD_DAYS:
                eff = d
            else:
                logger.warning(
                    f"effective_base {base_date}->{d} 超 {_MAX_ROLL_FORWARD_DAYS} 天 · "
                    "日历覆盖异常 skip"
                )
    except Exception as e:  # noqa: BLE001 · 日历查询失败 → None(skip 等下次 · 不阻断整批)
        logger.warning(f"_effective_base_date({base_date}) failed · {type(e).__name__}: {e}")
    cache[base_date] = eff
    return eff


def _refresh_decisions_tn(
    tn_field: str, n: int, lookback_days: int, dry_run: bool
) -> dict[str, int]:
    """回填 decisions 单 tn_field 的 return + alpha(alpha=个股 ret − 沪深300 ret · 百分数)

    return 与 alpha 解耦回填:个股数据先到则先填 return(alpha=None)· 待 benchmark EOD
    补全该 base_date 指数后 · 下次重跑自愈填 alpha(find_unfilled 用 alpha IS NULL 仍选中)。
    bench_missing 计数暴露 benchmark 空洞(seed 不全 / 决策日早于 benchmark 起点)便于诊断。
    """
    pending = decisions.find_unfilled_tn_pending(tn_field, lookback_days=lookback_days)
    filled = skipped = alpha_filled = bench_missing = 0
    eff_cache: dict[_dt.date, _dt.date | None] = {}
    for item in pending:
        code = item["stock_code"]
        base_date = _decision_date_to_cn(item["decision_date"])
        if not code or base_date is None:
            skipped += 1
            continue
        ret, _status = daily_quotes.get_tn_return_and_status(code, base_date, n)
        if ret is None:
            # 周末/节假日决策懒顺延(2026-06-11 · 首查失败才查日历 · 交易日行为零回归)
            eff = _effective_base_date(base_date, eff_cache)
            if eff is not None and eff != base_date:
                base_date = eff  # 顺延后下方 bench 自动用同一 eff · alpha 对齐
                ret, _status = daily_quotes.get_tn_return_and_status(code, base_date, n)
        if ret is None:
            skipped += 1  # 未到日 / 真停牌 / 日历无覆盖(decisions 无 status 列 · 跳过等下次)
            continue
        bench_ret = benchmark_quotes.get_benchmark_tn_return(ALPHA_BENCHMARK_CODE, base_date, n)
        if bench_ret is not None:
            alpha: float | None = round(ret - bench_ret, 4)
            alpha_filled += 1
        else:
            alpha = None
            bench_missing += 1  # benchmark 空洞 · return 照填 · alpha 待补全后自愈
        if not dry_run:
            decisions.update_tn(
                item["decision_id"], tn_field=tn_field, tn_return=ret, tn_alpha=alpha
            )
        filled += 1
    if bench_missing:
        logger.warning(
            f"refresh_tn · {tn_field} · {bench_missing} 行 ret 有值但 benchmark "
            f"{ALPHA_BENCHMARK_CODE} 缺数据 → alpha=None(benchmark seed 补全后下次自愈)"
        )
    return {
        "pending": len(pending),
        "filled": filled,
        "skipped": skipped,
        "alpha_filled": alpha_filled,
        "bench_missing": bench_missing,
    }


def _refresh_decisions_realize_alpha(lookback_days: int, dry_run: bool) -> dict[str, int]:
    """回填 `decisions.realize_return / realize_alpha` —— **逐笔按它自己承诺的窗**(PLAN 7.1).

    ## 与 `_refresh_decisions_tn` 的唯一结构差异

    tn 版的窗长 `n` 是**函数参数**(来自 `TN_FIELD_DAYS` 这个全表统一的 dict);
    本函数的 `n` 来自**每一行自己的 `realize_window_td`** ——
    所以它进不了那个 dict 循环,只能平行写一个。

    治 AUDIT §5.2 **M7**:「三尺子(t1/t5/t20)是 DEC-128 三轨时代的,DEC-203 换了承诺语义
    没换尺子」⇒ 一笔承诺 10 日兑现的下注被 t5 量、承诺 3 日的被 t1 量。
    **尺子等于承诺**,承诺才第一次可被证伪。

    其余逻辑与 tn 版逐字同源(**刻意的**,不是复制粘贴偷懒):
    · 周末/节假日决策的 base_date 懒顺延(首查失败才查日历 · 交易日行为零回归)
    · return 与 alpha **解耦回填** —— 个股数据先到就先填 return(alpha=None),
      benchmark 补全后下次重跑自愈(`find_unfilled_realize_pending` 用「成对判空」仍选中)
    · `bench_missing` 计数暴露 benchmark 空洞,便于诊断而不是静默

    ⚠️ **未到期的行会走 `skipped`**:`get_tn_return_and_status` 对未到日返 None,
    与「真停牌」「日历无覆盖」共用同一个出口 —— 这三种在计数上不可分,是 tn 版就有的既有形态,
    本函数照搬(要分开需要给那个函数加状态位,属另一步)。
    """
    pending = decisions.find_unfilled_realize_pending(lookback_days=lookback_days)
    filled = skipped = alpha_filled = bench_missing = no_window = 0
    eff_cache: dict[_dt.date, _dt.date | None] = {}
    for item in pending:
        code = item["stock_code"]
        n = int(item.get("realize_window_td") or 0)
        base_date = _decision_date_to_cn(item["decision_date"])
        if not code or base_date is None:
            skipped += 1
            continue
        if n <= 0:
            # SQL 已筛 realize_window_td IS NOT NULL;这里兜 0 值(理论上不该有)
            no_window += 1
            continue
        ret, _status = daily_quotes.get_tn_return_and_status(code, base_date, n)
        if ret is None:
            eff = _effective_base_date(base_date, eff_cache)
            if eff is not None and eff != base_date:
                base_date = eff  # 顺延后 bench 用同一 eff · alpha 对齐
                ret, _status = daily_quotes.get_tn_return_and_status(code, base_date, n)
        if ret is None:
            skipped += 1  # 未到日 / 真停牌 / 日历无覆盖 —— 跳过等下次
            continue
        bench_ret = benchmark_quotes.get_benchmark_tn_return(ALPHA_BENCHMARK_CODE, base_date, n)
        if bench_ret is not None:
            alpha: float | None = round(ret - bench_ret, 4)
            alpha_filled += 1
        else:
            alpha = None
            bench_missing += 1  # benchmark 空洞 · return 照填 · alpha 待补全后自愈
        if not dry_run:
            decisions.update_realize_alpha(
                item["decision_id"], realize_return=ret, realize_alpha=alpha
            )
        filled += 1
    if bench_missing:
        logger.warning(
            f"refresh_realize_alpha · {bench_missing} 行 ret 有值但 benchmark "
            f"{ALPHA_BENCHMARK_CODE} 缺数据 → alpha=None(benchmark seed 补全后下次自愈)"
        )
    if no_window:
        logger.warning(
            f"refresh_realize_alpha · {no_window} 行 realize_window_td ≤ 0 —— "
            "SQL 已筛 IS NOT NULL,出现 0 值说明写侧有路径写了 0(闸门 15 应拦住 ge=1)"
        )
    return {
        "pending": len(pending),
        "filled": filled,
        "skipped": skipped,
        "alpha_filled": alpha_filled,
        "bench_missing": bench_missing,
        "no_window": no_window,
    }


def _refresh_actions_tn(tn_field: str, n: int, lookback_days: int, dry_run: bool) -> dict[str, int]:
    """回填 actions 单 tn_field 的 return + status(游资 / trader 胜率源)"""
    pending = actions.find_unfilled_tn_pending(tn_field, lookback_days=lookback_days)
    filled = skipped = 0
    eff_cache: dict[_dt.date, _dt.date | None] = {}
    for item in pending:
        code = item["stock_code"]
        base_date = _date_from_iso(item["trade_date"])
        if not code or base_date is None:
            skipped += 1
            continue
        ret, status = daily_quotes.get_tn_return_and_status(code, base_date, n)
        # 非交易日 base 懒顺延(2026-06-11 · 对称防御 · LHB trade_date 恒交易日 · 当前 0 受影响)
        if ret is None and status == daily_quotes.TN_STATUS_SUSPENDED:
            eff = _effective_base_date(base_date, eff_cache)
            if eff is not None and eff != base_date:
                base_date = eff
                ret, status = daily_quotes.get_tn_return_and_status(code, base_date, n)
        # suspended = 未到日 / base 日停牌 → 跳过等下次(复牌或到日后补)
        # delisted(ret=None,status=delisted)→ 写入(从此 filled · 不再每日重试)· normal/limit_* → 写
        if ret is None and status == daily_quotes.TN_STATUS_SUSPENDED:
            skipped += 1
            continue
        if not dry_run:
            actions.update_tn_returns(
                item["action_id"], tn_field=tn_field, tn_return=ret, tn_status=status
            )
        filled += 1
    return {"pending": len(pending), "filled": filled, "skipped": skipped}


def refresh_tn_returns(
    *,
    lookback_days: int = 60,
    tn_fields: list[str] | None = None,
    targets: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """回填 decisions + actions 的 T+1/T+5/T+20 return(+ decisions alpha)· 学习闭环总闸

    lookback_days: 回看窗口(默认 60 · 覆盖已满 20 交易日的旧决策 · 已 filled 的被 IS NULL 过滤)
    tn_fields: None = ['t1','t5','t20'] · targets: None = ['decisions','actions']
    dry_run: True 只统计不写库

    返回:{tn_field: {decisions: {...}, actions: {...}}, "dry_run": bool}
    + targets 含 decisions 时另有 `realize`(逐笔窗)与 `open_entry`(DEC-272 开盘入场 · 市值匹配 `*_x`)两键
    纯数据 · 红线安全 · 单行失败由底层 helper 吞(返 None/不抛)· 不阻断整批
    """
    fields = tn_fields or list(TN_FIELD_DAYS)
    tgts = targets or list(VALID_TARGETS)
    bad_fields = [f for f in fields if f not in TN_FIELD_DAYS]
    if bad_fields:
        raise ValueError(f"tn_fields 必须 in {tuple(TN_FIELD_DAYS)} · got {bad_fields}")
    bad_targets = [t for t in tgts if t not in VALID_TARGETS]
    if bad_targets:
        raise ValueError(f"targets 必须 in {VALID_TARGETS} · got {bad_targets}")

    stats: dict[str, Any] = {"dry_run": dry_run, "lookback_days": lookback_days}
    for tn in fields:
        n = TN_FIELD_DAYS[tn]
        tn_stat: dict[str, Any] = {}
        if "decisions" in tgts:
            tn_stat["decisions"] = _refresh_decisions_tn(tn, n, lookback_days, dry_run)
        if "actions" in tgts:
            tn_stat["actions"] = _refresh_actions_tn(tn, n, lookback_days, dry_run)
        stats[tn] = tn_stat
        logger.info(f"refresh_tn_returns · {tn}(n={n}) {tn_stat}")

    # 🔴 PLAN 7.1 · 到期日尺(逐笔窗)—— **不在上面那个循环里**,因为它的窗长不是
    # `TN_FIELD_DAYS` 里的固定数,而是每一行自己的 `realize_window_td`。
    # 挂在这里而不是另起一个 job:它与 tn 共用同一批基础设施
    # (`daily_quotes.get_tn_return_and_status` / `benchmark_quotes` / 懒顺延缓存),
    # 且同一时刻跑能保证两把尺量的是同一天的行情快照 —— 分开跑会让
    # 「realize_alpha 与 t5_alpha 差多少」这个对照混进一天的行情差。
    if "decisions" in tgts:
        stats["realize"] = {"decisions": _refresh_decisions_realize_alpha(lookback_days, dry_run)}
        logger.info(f"refresh_tn_returns · realize(逐笔窗) {stats['realize']}")
        # 🔴 DEC-272 · 第三把尺(开盘入场 + 市值匹配 · `*_x`)—— 同一时刻跑,与旧尺量同一天的行情快照;
        #   它一次算齐全部窗(t1/t5/t10/t20 + realize),不随 `tn_fields` 过滤。DB 错照常传播(L6 · scheduler 记 job_fail);
        #   旧尺两步在它之前已逐行提交,它失败不回滚旧列。
        stats["open_entry"] = _refresh_decisions_open_entry(lookback_days, dry_run)
        logger.info(f"refresh_tn_returns · open_entry(开盘入场 · 市值匹配) {stats['open_entry']}")
    return stats


def _refresh_decisions_open_entry(lookback_days: int, dry_run: bool) -> dict[str, Any]:
    """decisions `*_x` 滚动回填(DEC-272 · 口径见 `src.core.open_entry`)· 薄包装便于单测替身."""
    return size_matched_alpha.refresh_decisions_open_entry(
        lookback_days=lookback_days, dry_run=dry_run
    )


@scheduled_job(
    trigger="cron",
    operation="refresh_tn_returns",
    trading_day_only=True,
    hour=16,
    minute=0,  # daily_quotes EOD 15:30 + benchmark 15:40 后 · 数据齐再回填
    day_of_week="mon-fri",
)
def job_refresh_tn_returns() -> dict[str, object]:
    """每交易日 16:00 · 回填 decisions + actions T+N return/alpha(学习闭环总闸 EOD)"""
    stats = refresh_tn_returns()
    logger.info(f"job_refresh_tn_returns done · {stats}")
    return stats


__all__ = [
    "TN_FIELD_DAYS",
    "job_refresh_tn_returns",
    "refresh_tn_returns",
]
