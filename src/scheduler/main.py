"""APScheduler 主构造器(A-5 · DEC-022)

职责:
- build_scheduler() 构造配好的 BackgroundScheduler
  · SQLAlchemyJobStore · URL 复用 src.db.pool 的 keyring 读取逻辑(不硬编码密码)
  · timezone=Asia/Shanghai · coalesce=True / max_instances=1 / misfire_grace_time=300
  · executors threadpool max_workers=20
- register_all(sch) 把 registry.py 已注册的 RegisteredJob 批量注入 scheduler
  · replace_existing=True(幂等 · 重复注册同 id 覆盖)
  · 🔴 注册时**保留仍在宽限内、错过的 fire 时刻**(2026-09-08)——
    否则 replace_existing 会把它擦成「下一次」,`misfire_grace_time` 跨重启永不生效
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.util import utc_timestamp_to_datetime
from sqlalchemy import select

from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.scheduler.registry import collect_registered

logger = get_logger("db")


def _build_jobstore_url() -> str:
    """SQLAlchemy URL · 从 env + keyring 构造 · 不硬编码密码

    对齐 src.db.pool._build_conninfo 的环境变量族:
    - CHINA_INVEST_DB_HOST / PORT / USER / NAME
    """
    host = os.environ.get("CHINA_INVEST_DB_HOST", "127.0.0.1")
    port = os.environ.get("CHINA_INVEST_DB_PORT", "5432")
    user = os.environ.get("CHINA_INVEST_DB_USER", "china_invest")
    from src.db import db_safety as _dbs
    from src.db.db_safety import db_name_from_env  # A20 · 库名唯一读口

    dbname = db_name_from_env()
    # ⚠️ DEC-132 Phase A 防呆 · 台账 #1181 ①(2026-11-12):拼 jobstore 连接串之前过测试期守卫(pytest 期只许连本检出的测试库 ·
    #   生产运行时 inert)—— 原先只靠 conftest 强制环境变量;旧 `db_safety` 没有守卫函数(新旧混跑)⇒ 跳过
    guard = getattr(_dbs, "guard_not_prod_during_pytest", None)
    if guard is not None:
        guard(dbname)
    pw = get_secret("pg_password")
    return f"postgresql+psycopg://{user}:{pw}@{host}:{port}/{dbname}"


#: job_defaults 的 misfire 宽限(秒)· build_scheduler 与 register_all **同读这一处**
#  —— 两处各写一个 300 就会各自漂,而它们必须相等:`register_all` 判「这次错过的 fire
#  还在不在宽限内」用的,就是 APScheduler 随后判 misfire 的同一把尺。
DEFAULT_MISFIRE_GRACE_SEC = 300


def _overdue_next_run_times(scheduler: BackgroundScheduler, now: datetime) -> dict[str, datetime]:
    """读 jobstore 里**已经过期**的 next_run_time(在 start() 之前 · 不反序列化 job).

    ## 这个函数为什么存在(2026-09-08 · 09-07 `individual_capital_flow_daily` 整日缺口)

    `register_all` 对全部 job 一律 `add_job(replace_existing=True)`,而 APScheduler 的
    `_real_add_job` 对**新建的 Job 对象**走 `next_run_time =
    trigger.get_next_fire_time(None, now)`,再 `store.update_job()`
    ⇒ **把 jobstore 里那条「已经错过的 fire 时刻」无条件覆盖成下一次未来时刻**。

    后果:`misfire_grace_time` 只在「进程活着但线程忙」时有效,**跨重启永远不生效** ——
    持久化 jobstore 事实上退化成内存语义(只存 job 定义,不存调度进度)。

    实证:09-07 北京 15:45 的 `fetch_individual_cap_flow_eod` 落进 15:43:51~15:46:09
    这 ~2 分钟的重启空窗。重启只晚了 **69 秒 < grace 300s**,本该补跑,却一次没跑;
    且**全程无告警**(job 从未开始 ⇒ registry 的软失败与硬崩溃检测都只看已执行 job 的
    返回值/异常),表整日 0 行,靠第二天 `gap_selfheal` 才发现 —— 慢一天。

    ⚠️ **只读 · 失败即降级**:读不到就返 `{}`(= 回到本次修复前的行为)。
    这是「尽力保住一次 misfire」的增强,**绝不许成为 scheduler 启动的新故障源**。

    ⚠️ 直查 jobstore 的 `engine`/`jobs_t` 两列,不走公开的 `get_due_jobs()`:后者要
    反序列化 job(`_reconstitute_job` 需要 `self._scheduler`),而 jobstore 在 `start()`
    前还没绑 scheduler。官方没有「start 前读调度进度」的公开 API —— 这里只读
    `id` / `next_run_time`,不碰 `job_state`。
    """
    try:
        jobstore = scheduler._jobstores["default"]  # noqa: SLF001 · 见上 docstring
        stmt = select(jobstore.jobs_t.c.id, jobstore.jobs_t.c.next_run_time)
        with jobstore.engine.begin() as conn:
            rows = conn.execute(stmt).fetchall()
    except Exception as e:  # noqa: BLE001 · 只读增强绝不拖垮启动
        logger.warning(
            f"register_all · 读 jobstore 既有 next_run_time 失败 · "
            f"{type(e).__name__}: {e} · 本次不做 misfire 保留(降级 = 修复前行为)"
        )
        return {}
    out: dict[str, datetime] = {}
    for job_id, ts in rows:
        if ts is None:
            continue
        prev = utc_timestamp_to_datetime(float(ts))
        if prev is not None and prev <= now:
            out[str(job_id)] = prev.astimezone(now.tzinfo)
    return out


def build_scheduler() -> BackgroundScheduler:
    """构造配好的 BackgroundScheduler(未启动 · 调用方 sch.start() 启动)"""
    jobstore = SQLAlchemyJobStore(url=_build_jobstore_url())
    scheduler = BackgroundScheduler(
        jobstores={"default": jobstore},
        executors={"default": {"type": "threadpool", "max_workers": 20}},
        job_defaults={
            "coalesce": True,
            "max_instances": 1,
            "misfire_grace_time": DEFAULT_MISFIRE_GRACE_SEC,
        },
        timezone="Asia/Shanghai",
    )
    logger.info(
        "scheduler built · tz=Asia/Shanghai · coalesce=True · "
        "max_instances=1 · misfire_grace_time=300 · max_workers=20"
    )
    return scheduler


def _planned_break_miss(operation: str, when: datetime) -> bool:
    """`when` 落在休市段停机窗内 ∧ 该 job 政策不是 run ⇒ 计划内不跑(不恢复补跑 · 判不出 ⇒ False)."""
    try:
        from src.core.market_break import in_break_window
        from src.scheduler.market_break_policy import RUN, policy_of

        return policy_of(operation) != RUN and in_break_window(when)
    except Exception:  # noqa: BLE001 · 只读增强绝不拖垮启动
        return False


def register_all(scheduler: BackgroundScheduler) -> int:
    """把 registry 中所有已注册 job 批量注入 scheduler · 返回注册数

    🔴 **2026-09-08**:注册时**保留仍在宽限内的、错过的 fire 时刻**(见
    `_overdue_next_run_times` 的 docstring —— 09-07 那次整日缺口就死在这一行上)。
    显式传 `next_run_time=` 后,`_real_add_job` 的 `if not hasattr(job, "next_run_time")`
    不成立 ⇒ 不再重算 ⇒ 那个过期时刻真的落回 jobstore,`start()` 后由 APScheduler
    自己按 `misfire_grace_time` 判要不要补跑(补跑与否的裁量权仍在 APScheduler,
    这里只是**不再把证据擦掉**)。

    判据用的宽限 = 该 job 自己的 `misfire_grace_time`(registry 直通 kwargs),
    没写就用 `DEFAULT_MISFIRE_GRACE_SEC`;显式 `None` = APScheduler 语义的「不限」,
    照它的语义保留。**窗口有多宽由各 job 自己决定,本函数不另立一把尺。**
    """
    count = 0
    now = datetime.now(scheduler.timezone)
    overdue = _overdue_next_run_times(scheduler, now)
    recovered: list[str] = []
    for job in collect_registered():
        kwargs: dict[str, Any] = dict(job.trigger_kwargs)
        prev = overdue.get(job.operation)
        # `next_run_time` 已被 registry 显式指定时不覆盖 —— 那是调用方的明示意图
        # 🔴 2026-10-16 休市段停机:错过的那一次落在停机窗内 ∧ 政策不是 run ⇒ 计划内不跑(defer 归 `break_catchup`)
        if prev is not None and _planned_break_miss(job.operation, prev):
            prev = None
        if prev is not None and "next_run_time" not in kwargs:
            grace = kwargs.get("misfire_grace_time", DEFAULT_MISFIRE_GRACE_SEC)
            if grace is None or (now - prev).total_seconds() <= grace:
                kwargs["next_run_time"] = prev
                recovered.append(f"{job.operation}@{prev:%Y-%m-%d %H:%M:%S}")
        scheduler.add_job(
            func=job.func,
            trigger=job.trigger,
            id=job.operation,
            replace_existing=True,
            **kwargs,
        )
        logger.info(
            f"scheduler registered id={job.operation} trigger={job.trigger} "
            f"trading_day_only={job.trading_day_only} kwargs={kwargs}"
        )
        count += 1
    # 点名而不是只报个数:补跑是有副作用的,谁被补必须能从日志里逐个读出来
    if recovered:
        logger.warning(
            f"register_all · 保留 {len(recovered)} 个仍在宽限内、错过的 fire "
            f"(start() 后由 APScheduler 判是否补跑)· {recovered}"
        )
    # 🔴 2026-10-08:宽限**外**的过期 fire 原先在这里被静默丢弃(10-04 国庆笔记本睡眠 17 小时 ·
    #    五个周日 job 全漏 · 零告警)⇒ 点名上卡;运行中漏跑由 EVENT_JOB_MISSED 监听合批上卡。
    #    两条都只报不补、自身失败只记日志 —— 绝不许成为启动的新故障源。见 `missed_fires` docstring。
    try:
        from apscheduler.events import EVENT_JOB_MISSED

        from src.scheduler.missed_fires import MissedFireListener, classify_dropped, report_missed

        jobs = list(collect_registered())
        report_missed(
            classify_dropped(overdue, jobs, now, DEFAULT_MISFIRE_GRACE_SEC), source="restart"
        )
        scheduler.add_listener(
            MissedFireListener({j.operation for j in jobs if j.trigger == "cron"}),
            EVENT_JOB_MISSED,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"register_all · 错过 fire 探测未挂上 · {type(e).__name__}: {e!s:.150}")
    return count


def prune_stale_jobs(scheduler: BackgroundScheduler) -> list[str]:
    """移除持久化 jobstore 中已废弃(不在当前 registry)的幽灵 job · 返回移除的 id 列表

    ⚠️ DEC-085 v8.0 钦定(2026-05-29 · 上线后审计 P1-1)· 治本幽灵 cron job
    重大变更需用户当场拍板 · 不允许凭感觉删除
    详见 docs/decisions/DEC-085-systematic-upgrade-v8-2026-05-29.md + docs/FULL-ISSUE-REPORT-2026-05-29.md

    背景:SQLAlchemyJobStore 持久化 · register_all 只 add_job(replace_existing=True)·
    从不 remove 已废 job → pre-DEC-085 daemon run 写入的 r4_aggregate(v8.0 Step 25.D 已废)
    永久残留 PG apscheduler_jobs · 每次 start 被 APScheduler 加载照常 20:30 调度 ·
    写废 md 给 cowork_outputs_pusher 推废卡 + 漏斗语义混乱。
    治本:start() 后对账 · jobstore 中不在 collect_registered() 的 job 全 remove。

    ⚠️ 必须在 scheduler.start() 之后调用(持久化 job 在 start() 才载入内存 ·
    start() 前 get_jobs() 只见本次 pending 的 job · 看不到幽灵)。
    """
    valid_ids = {job.operation for job in collect_registered()}
    removed: list[str] = []
    for existing in scheduler.get_jobs():
        if existing.id not in valid_ids:
            scheduler.remove_job(existing.id)
            removed.append(existing.id)
            logger.warning(
                f"scheduler reconcile · removed stale job id={existing.id} "
                f"(not in registry · DEC-085 v8 P1-1 幽灵 job 治本)"
            )
    return removed


__all__ = [
    "DEFAULT_MISFIRE_GRACE_SEC",
    "build_scheduler",
    "prune_stale_jobs",
    "register_all",
]
