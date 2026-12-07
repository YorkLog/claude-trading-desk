#!/usr/bin/env python
"""APScheduler 主进程入口(A-5 · DEC-022)

启动:
    uv run python scripts/scheduler/main.py

行为:
- 加载 trade_calendar 到内存(当前年度)· 失败 fail-fast
- import src.scheduler.runtime_jobs 触发 @scheduled_job 注册
- 构造 BackgroundScheduler + register_all + start
- 写 .state/scheduler.pid(运行时状态)
- 前台阻塞等待 SIGINT / SIGTERM · 干净 stop

干净停止:
- Ctrl+C → SIGINT → scheduler.shutdown(wait=True)· 清 pid
- SIGTERM(kill `PID)→ 同上

Exit codes:
- 0 · 正常退出
- 1 · 交易日历加载失败(fail-fast)
- 2 · scheduler 构造 / 启动失败
- 3 · B-2.3 hook_runtime 初始化失败(yaml 加载失败 / 致命)
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import os
import signal
import sys
import time
from pathlib import Path
from types import FrameType

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# Windows Task Scheduler / watchdog spawn 默认 cwd 非 project root · config 相对路径读不到(L-A5-06)
os.chdir(ROOT)

from src.core.win32_boot_guard import install_boot_guards  # noqa: E402

install_boot_guards()

for _proxy_env in (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
):
    os.environ.pop(_proxy_env, None)

# ⚠️ 2026-06-24 P2-1(DEC-147 治本补全 · 真测坐实)· 仅 pop 代理 env 在 Windows 不够:
#   urllib getproxies() = getproxies_environment() or getproxies_registry() · pop env 后若启动 shell
#   也无 NO_PROXY · getproxies_environment() 返空 → 回落读【注册表系统代理】(VPN/v2ray 写的
#   127.0.0.1:10808)→ requests/akshare 仍走死代理 → em ProxyError + 飞书 open.feishu.cn 证书被
#   MITM 换证(2026-06-24 真测:pop-only 后 getproxies() 仍返 127.0.0.1:10808 · em 80 ProxyError +
#   飞书入站整周 SSL Hostname mismatch 同一根因)。治本:设 NO_PROXY=* · ① getproxies_environment()
#   非空 → 不回落注册表 · ② requests should_bypass_proxies 对所有 host 返 True → 强制直连。
#   NO_PROXY=* 是【通配绕过】非 DEC-147 §2 拒绝的【逐域白名单】(无漏域问题)· scheduler 0 境外
#   fetch → 全直连正确。🔴 绝不用 verify=False 关 TLS 校验(那会永久接受任意假证书 = 真安全降级)。
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

# ⚠️ 2026-06-24 P2-4(D7-04 信噪比治本)· 仅 scheduler 开控制台双轨:INFO→stdout(pm2 out.log)·
#   WARNING+→stderr(pm2 err.log)→ err.log 回归"只放异常"(原 99.6% INFO 心跳淹没真 ERROR)。
#   必须在 from src.core.logging 之前设(首次 get_logger 触发 configure() 读此 env)。
#   🔴 仅 scheduler 设此 env · stdio MCP 进程绝不设(其 stdout 是 JSON-RPC 协议通道 · 写日志搞坏 server)。
os.environ.setdefault("CHINA_INVEST_LOG_CONSOLE_SPLIT", "1")

from src.calendar import load_calendar_into_memory  # noqa: E402
from src.core.logging import get_logger, intercept_stdlib_logging  # noqa: E402
from src.core.time_utils import today_cn  # noqa: E402

logger = get_logger("db")

# ⚠️ DEC-161 G7①(2026-07-11)· 把 APScheduler 内部 stdlib logging(misfire/max_instances skip)
#   转发进 loguru → logs/db-*.log 可见(治 fetch_auction_1min skip 被静默瞒过 · G5 根因之一)。
intercept_stdlib_logging(["apscheduler"])

STATE_DIR = ROOT / ".state"
PID_FILE = STATE_DIR / "scheduler.pid"

_shutdown_requested = False


LOCK_FILE = STATE_DIR / "scheduler.lock"
#: 进程生命周期内一直持有的锁文件句柄(不许关 · 关了锁就放了)
_LOCK_FH = None


def _acquire_os_lock() -> bool:
    """操作系统级独占锁(Windows `msvcrt.locking` · POSIX `fcntl.flock`)· 拿到 ⇒ True 并终身持有.

    🔴 为什么不用「PID 文件 + PID 活没活」(2026-09-27 事故 · 见 `_check_singleton_or_die`):PID 会被复用,
    关机前的调度器 PID 开机后被别的进程拿到 ⇒ 「活着」恒真 ⇒ 永久拒启;而想靠查命令行核身份,
    在 pm2(`pythonw` 无控制台)里起 powershell 查回来是**空串**(实测)⇒ 身份也查不准。
    OS 锁的持有者一死锁就自动释放 —— 不存在复用问题,也不用起子进程。
    """
    global _LOCK_FH
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK_FILE, "a+b")  # noqa: SIM115 · 句柄必须活到进程结束
    try:
        if sys.platform == "win32":  # mypy 只按 sys.platform 收窄平台分支(os.name 不行)
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return False
    _LOCK_FH = fh
    return True


def _check_singleton_or_die() -> None:
    """⚠️ 2026-04-28 b2-hotfix · 单例锁(防双启动)· 🔴 2026-09-27 起 = 操作系统独占锁(`.state/scheduler.lock`)

    - 拿到 OS 锁 ⇒ 本进程是唯一调度器(任何旧持有者都已死 · 锁随进程释放)⇒ 照常启动;
      `.state/scheduler.pid` 只作「当前是谁」的**记录**(告警卡 / 人工排查读它),不再参与判断。
    - 拿不到 ⇒ 另一个活着的调度器持有 ⇒ 拒绝启动 · 退出 4(防双 scheduler 同时跑)。

    历史背景:2026-04-28 真生产发现 PID 32124 (.venv) + PID 49512 (Python312) 同时跑 · Hook_46 推送翻倍
    详见 docs/archive/known_limitations.md(2026-08-12 退役归档) L-B2-54

    🔴 2026-09-27 事故(DEC-252 收尾时发现):本机关机前调度器 PID=3016 写进锁文件;09-27 11:17(北京)开机后
    **3016 被 Cowork 拉起的 china-market MCP 进程复用** ⇒ 旧判据「PID 活着」恒真 ⇒ 调度器每次启动都拒启,
    pm2 每 ~9 秒重拉、7 小时 1,018 次;而锁检查排在 `sch.start()` 之后,每个被拒的进程退出前已跑了当刻到期的 job
    ⇒ 一整天 job 在「起一个跑完就死」的状态下断续执行。治:① OS 锁取代 PID 判活;② `main()` 在 `build_scheduler()` 之前先过本检查。
    守卫 `tests/unit/scheduler/test_scheduler_singleton_oslock.py`。
    """
    if _LOCK_FH is not None:
        return  # 本进程已持有(`_write_pid` 二次调用)
    if not _acquire_os_lock():
        try:
            existing = PID_FILE.read_text(encoding="utf-8").strip()
        except OSError:
            existing = "?"
        print(
            f"[fatal] scheduler 已在运行(OS 锁被占用 · 记录 PID={existing})· "
            f"如需重启请先停旧进程(pm2 restart china-invest-scheduler 或 taskkill /PID {existing} /F)",
            file=sys.stderr,
        )
        logger.error(
            f"scheduler singleton lock · {LOCK_FILE} held by another live scheduler "
            f"(recorded pid={existing}) · refuse to start"
        )
        sys.exit(4)


def _write_pid() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    # ⚠️ 2026-04-28 b2-hotfix · 单例锁前置检查(防双启动)
    _check_singleton_or_die()
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    logger.info(f"scheduler pid written: {PID_FILE} pid={os.getpid()}")


def _clear_pid() -> None:
    if PID_FILE.exists():
        PID_FILE.unlink(missing_ok=True)
        logger.info("scheduler pid file cleared")


def _signal_handler(signum: int, _frame: FrameType | None) -> None:
    global _shutdown_requested
    logger.info(f"scheduler received signal {signum} · shutting down")
    _shutdown_requested = True


def _verify_no_unregistered_jobs(registered_n: int) -> None:
    """源码里的 `@scheduled_job` 数 vs 真注册数 —— 不一致必须吼出来,不许静默.

    ⚠️ 2026-08-15 新增(0128 施工实证:新 job 漏 import ⇒ 永不 fire 且无任何告警)。
    只读源码计数,不 import,零副作用。失败只 log 不影响启动(自检不许拖垮主服务)。
    """
    try:
        # 🔴 pending_work#372(2026-09-05 · DEC-218 步 12)· 粒度从「模块」降到「job(operation)」,
        #    判据与 19:50 日跑 `job_registration_drift` **同一份**(两处不一致会让两个读数无法对照):
        #    模块粒度下,往已在册模块里加第二个 `@scheduled_job`(如 09-04 往 readiness_packs_job 加
        #    `intraday_readiness`)它看不见 —— 模块早就 import 了,新 job 只要 operation 没进注册表就永不 fire。
        #    沿用两条纪律:`include_disabled=True`(停用 ≠ 漏登)· 全中即口径错(下方有效性门)。
        from src.scheduler.job_registration_drift import (
            declared_job_operations,
            live_job_operations,
        )

        declared = declared_job_operations()
        live_mods = live_job_operations()
        missing = sorted(declared - live_mods)
        # 🔴 **探测器自身的有效性门**(2026-08-29 收口轮 · 实测两次假 CRITICAL)
        #
        # errors.db 里躺着两条:「源码含 @scheduled_job 的模块有 **93** 个,但以下 **93** 个
        # 未进注册表」/「**94** 个里 **94** 个」—— **全中即口径错**:一个真的漏登
        # 不可能同时漏掉每一个模块。真因是本函数在**注册表还是空的**上下文里跑了
        # (直接跑本文件、或 import 清单没执行完就调到这里)。
        #
        # 🔑 铁律 39.2:**数字过于整齐先怀疑自己的口径**;方法纪律:探测器读不到时
        # 要让**整个结论作废**,不是照常报红 —— 因为「查不到」和「真的没有」长得一模一样,
        # 而这里它长成了最刺眼的那一种(CRITICAL + urgent 推卡)。
        # **两条假 CRITICAL 足以让人开始忽略这个告警**,而它是「某 job 从此永不运行」的唯一出口。
        if declared and missing and len(missing) == len(declared):
            logger.warning(
                f"job 漏登自检 · **本次结论作废**:声明 {len(declared)} 个模块而 {len(missing)} 个"
                f"全部判缺 —— 注册表为空(live_mods={len(live_mods)})⇒ 自检跑在了错误的上下文里,"
                f"不是真漏登。**不推卡、不报 CRITICAL**(假红比不报更坏)"
            )
        elif missing:
            logger.critical(
                f"🔴 job 漏登自检 · 源码声明 @scheduled_job 的 job 有 {len(declared)} 个(module::operation),"
                f"但以下 {len(missing)} 个**未进注册表 ⇒ 它们永不 fire**:{missing} · "
                f"治法:模块漏 import ⇒ 加进 scripts/scheduler/main.py 的 import 清单;"
                f"模块已在册 ⇒ 是进程跑着旧代码,重启 scheduler"
            )
            # 🔴 **2026-08-29(pending_work#266)· 补投递面** —— 本自检 2026-08-15 建成,
            #    检出率 100% / **可见率 0%**:唯一出口是上面那行 `logger.critical`。
            #    2026-08-27 晚它连吼两次、精确点名两个文件,**没有一个人看见**
            #    (是有人为另一件事去查 live jobstore 才发现的,间隔约 1.5 小时)。
            #    DEC-173 §16 给这形态起过名:「检出了但没人看得见」。
            # 用 urgent 即时推而不是进 18:20 日报:漏登意味着某 job **从此永不运行**,
            #    等到次日日报,中间每一次调度窗口都已永久错过。
            # ⚠️ 告警失败不许拖垮启动(与本函数既有纪律一致:自检不许拖垮主服务)。
            try:
                from src.feishu.alerts import alert_jobs_unregistered

                alert_jobs_unregistered(missing, len(declared))
            except Exception as alert_err:  # noqa: BLE001 · 告警坏不阻塞启动
                logger.warning(
                    f"job 漏登告警发送失败(不影响启动)· "
                    f"{type(alert_err).__name__}: {alert_err!s:.120}"
                )
        else:
            logger.info(
                f"job 漏登自检 ✅ · 源码 {len(declared)} 个模块全部已注册 · 共 {registered_n} job"
            )
    except Exception as e:  # noqa: BLE001 · 自检不许拖垮启动
        logger.warning(f"job 漏登自检失败(不影响启动)· {type(e).__name__}: {e!s:.150}")


def calendar_years_to_load(today: _dt.date, cache_dir: Path | None = None) -> list[int]:
    """启动载哪几年的交易日历 = 上一年 · 当年 · 下一年(按北京日期 · W1a)· 当年必载(yaml 缺 ⇒ 照旧 fail-fast);
    邻年 yaml 不在就不载(跨年搜索到那一年才 raise · 不挡启动)."""
    from src.calendar.trade_calendar import CACHE_DIR

    d = cache_dir or CACHE_DIR
    y = today.year
    return [x for x in (y - 1, y, y + 1) if x == y or (d / f"trade_calendar_{x}.yaml").exists()]


def main() -> int:
    # P3-1 治本(2026-05-29 上线后审计)· Windows GBK 控制台/pm2 日志乱码 → stdout/stderr 强制 UTF-8
    for _stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            _stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    # Step 1 · 加载交易日历(fail-fast · 不允许无日历启动)
    # 🔴 W1a(2026-11-23 · B2 §10):原来只载 OS 本地日期的当年 ⇒ 跨年 next / prev 搜索与未载年份 is_trading_day raise;
    #    改成北京日期的「上一年 · 当年 · 下一年」(当年必载 · 邻年 yaml 不在就不载,不挡启动)
    try:
        summary = load_calendar_into_memory(calendar_years_to_load(today_cn()))
        logger.info(f"calendar loaded · {summary}")
    except Exception as e:
        logger.error(f"calendar load failed: {type(e).__name__}: {e}")
        print(
            f"[fatal] calendar load failed: {e} · "
            f"先跑 `uv run python scripts/scheduler/sync_trade_calendar.py`",
            file=sys.stderr,
        )
        return 1

    # Step 2 · 触发 registry(import 即注册)
    # A-6 · import fetch 模块 · 触发 @scheduled_job 注册(7 个 job)
    from scripts.scheduler import (  # noqa: F401
        update_consensus_tracking,  # noqa: F401 · DEC-109 P1c · consensus 每日 EOD 18:00 拍快照(治 writer 双断)
    )
    from src.fetch import (  # noqa: F401
        announcement_events,  # noqa: F401 · 2026-11-01 设计稿 A13 · 增持 / 终止定增公告事件
        announcement_job,  # noqa: F401 · B2 数据源单一主源(2026-08-29)· 公司公告 17:15(iFinD report_query 主源 · 0 LLM)· 治「§1.6 公告读的是财联社快讯」——快讯是新闻不是披露,而「官方公告拿不到」那条结论是从我们的接线推出来的,真调即推翻
        auction_history,  # noqa: F401 · 2026-11-01 · 全市场集合竞价补进存档 每交易日 15:40(竞价全景本票分位)
        auction_trigger,  # noqa: F401 · DEC-171 批2③ · 竞价扳机 09:26 两阶段(批1 存档并入第一阶段 + 预案机械核对→卡二 · auction_archiver 独立注册已摘)
        baseline_job,
        benchmark_jobs,  # noqa: F401 · DEC-087 P1 · 宽基指数日线 EOD 15:40(alpha 基准源)
        benchmark_map_build,  # noqa: F401 · 0128(2026-08-15)· 个股→行业对照物映射重建 周日 07:30(0 LLM)
        benchmark_style_indices,  # noqa: F401 · DEC-321 · 风格 / 规模六指数日线 19:50(tushare index_daily · 零 iFinD)
        board_status_refresh,  # noqa: F401 · PLAN-2026-09-08 B1-5 · 行动面状态刷新 09-14 */5(0 LLM · 治「卡一 08:50 静态快照不自知过期」· **有变才推**,无变化零推送)
        broad_pulse,  # noqa: F401 · #948(2026-10-16 用户作战台提出)· 宽基脉搏 交易时段每分钟(:20 秒 · 国家队七只旗舰 ETF 5 分钟量能倍数 vs 20 日同时段 · 沪深300 分时拐点 · 保险丝护盘判据 14:30 后滚动 · 落 intraday_analysis(task_id='broad_pulse') · 作战台事件流 BROAD_PULSE 唤醒 + PATROL READINGS「宽基」段 · 0 LLM 不推卡 · 只印读数不进闸)
        catalyst_facts,  # noqa: F401 · DEC-287 L-4(2026-10-14)· 催化事实表归并 19:58(公告 / 快讯 / 研报 / 政策 / 龙虎榜 × 强中弱 · 进证据包 F0 兑现线索格「催」· 不加权)
        catalyst_money_confirm,  # noqa: F401 · DEC-341 派工单 D · 落对象竞价后补资金确认 09:27 交易日(只读竞价存档 · 0 LLM)
        chain_archive_job,  # noqa: F401 · 2026-08-17 R2 · chain.md 草稿归档 KB 06:00(0-LLM 结构校验+拷贝+git commit · 治「归档是人工环节 ⇒ 断 44 天而所有自检全绿」· 归档与 commit 解耦:commit 失败不阻塞研究链)
        chip_persona,  # noqa: F401 · DEC-171 批1④ · 五主体筹码性格标签 20:03(散户/游资/机构/量化/宽基ETF · 0 LLM · ⚠️ 第五主体 `nt` 中文名 DEC-177 已由「国家队」改为「宽基ETF」:它是宽基 ETF 活跃度,不是汇金持仓)
        close_trigger,  # noqa: F401 · DEC-171 批2③ · 尾盘扳机 14:48(→卡三)+ 预案清扫 15:25(unchecked 区分)+ 反事实回填 19:10(playbook_outcomes 唯一写方)
        cluster_proposals,  # noqa: F401 · DEC-341 包 B1 · 簇提议 + 核心池机器初归 交易日 20:10(主线页晚版之后 · 0 LLM · 只提议 · 研判场逐个认)
        company_employees,  # noqa: F401 · 2026-11-01 设计稿 A13 · 公司员工人数月度
        concept_taxonomy,  # noqa: F401 · 2026-08-30 · 概念派生分类(0 LLM)· DEC-230 D3 起由板块写方写完当场调用(无独立排班)· 治「假共振」:type='N' 里 24.4% 的成分关系不是产业题材(融资融券覆盖全市场 71.6%)
        consensus_job,  # noqa: F401 · DEC-289 W6(2026-10-16)· 一致看多形态 + 失效信号 ⓐ~ⓔ 20:05 + 22:05 重算(主线终版 20:02 后 · 证据包 20:08 前 · 0 LLM · 只印读数不进闸 · 渲染 `render_consensus_lines` 交总控接证据包)
        consensus_rc,  # noqa: F401 · DEC-177 · 券商盈利预测明细 19:50(一致预期上修真时序 · 0 LLM)
        constants_job,  # noqa: F401 · 0133(2026-08-15)· 常量双轨遥测 17:50(注册表重算 × 生产探针互核 · 三向验收 · 阶段 0 D 项 · 机器②)
        council_vs_research,  # noqa: F401 · DEC-257(2026-09-29)· 研究选票 vs 庭 周会常驻读数 周日 18:00(0 LLM · 只念不裁 · 周会 §4 ⑦ 读)
        council_watchdog,  # noqa: F401 · 哨兵卡一兜底 07:25(DEC-211 §1.4 · R1 §1.3)· 机械放行档已随夜里买单退役(DEC-338)· DEC-218 D4:04:30 假终态兜底已删
        court_prerank,  # noqa: F401 · DEC-243 D1(2026-09-25)· 庭前 0-LLM 机械预裁 · 开庭夜 20:10 / 21:10 / 01:10 · 每票一行 source='mechanical'(不进胜率分母)· top-12 必裁
        cross_day_readings,  # noqa: F401 · DEC-342 批 1(全盘复盘 12-03 路 A · C1)· 票与板块跨日读数 19:45 交易日(前复权 · 只追加 · 早于 20:05 主驱动)
        data_vitals,  # noqa: F401 · AUDIT-2026-10-30 T9 · 数据完整性仪表 18:35 + 21:50(全表逐列基线 L1 填充 / 行数 / 缺日 + L2 值域 · 只报新增 · 连续 3 日升级 · 红项自动转待办 · tushare 日志失败账同拍 · 0 LLM)
        day_stop_attribution,  # noqa: F401 · #991 ⓑ(2026-10-22)· 停手线触发来源 16:20(按持仓来源拆当日盈亏 · 全市场等权 · 快闸状态 · 只记不闸)→ 18:20 日报一行 · recheck_eval 数「触发而市场不弱」
        dead_object_scan,  # noqa: F401 · AUDIT-2026-10-29 M6 · 死对象扫描 18:14(停用 job 回滚窗到期 / 自检台账孤儿行 / 测试死对象 ⇒ 自动转待办 · 系统维护会处置 · 0 LLM)
        design_usage_ledger,  # noqa: F401 · 整链 1.10(DEC-331 · 2026-11-09)· 「用没用」账 18:15 交易日(新元素每天改了几个动作 · 连续 10 个交易日 0 ⇒ 18:20 日报列死件候选 · 不自动删)
        desk_auto_fill,  # noqa: F401 · DEC-332 §5.1(2026-11-11 用户拍板 · 执行官直接成交期)· 挂单扫 交易日 09:25~15:01 每分钟(在途指令按行情核可成交 ⇒ 走唯一记账路径记成交 · 挂着写原因 · 15:01 收盘竞价核一次后过期 · 0 LLM · 不下真实委托)
        desk_conditions_watch,  # noqa: F401 · DEC-341 派工单 D · 执行官登记的条件每分钟盯(成立 ⇒ WAKE condition_met 必答事件行 · 0 LLM)
        desk_face_cards,  # noqa: F401 · DEC-287 L-5(2026-10-14)· 三张新卡:今日作战面(推送器 / 09:00 兜底调)· 研判场结论首屏(推送器调)· 15:10 收盘一页(本模块 job)
        desk_jobs,  # noqa: F401 · DEC-283(2026-10-11)· 短线作战台 0-LLM 三件:到价交执行官 90 秒超时直推(15 秒扫)· 09:25:40 竞价全景 · 15:45 日终权益(停手线基准)
        direction_health,  # noqa: F401 · DEC-158 C5 · 方向健康对账 18:20(4 项 · 告警卡 + dashboard 区块④ · 0 LLM)
        direction_phase_leg_guard,  # noqa: F401 · DEC-229 ①(2026-09-16)· 派发方向在途 executable 买腿降 advisory + plan_review · 每 15 分钟 22:00~09:59(只降不撤不自动升回)
        direction_snapshot,  # noqa: F401 · 0198(2026-08-30)· 主线名单逐日快照 16:10(0 LLM · 只快照不判断 · 不推卡)· 建它的唯一理由是**单向门**:active_directions 是当前态表,名单一改历史永久不可回补 ⇒ 「研判场选的名单好不好」与「庭从名单里挑得好不好」结构上分不开
        disclosure_date,  # noqa: F401 · DEC-178 · 财报预约披露日历 18:10(证据包 seg6 唯一「未来事件」源 · 治「下注前看不到后天出财报」· 0 LLM)
        driver_board_lifecycle_job,  # noqa: F401 · DEC-292(2026-10-16)· 主驱动板块双轴生命周期 20:03 交易日(全部可当主驱动的同花顺板块 · 与环节谱同一套纯函数 · driver_board_lifecycle_daily · 0 LLM · 只出读数 · 持仓法庭必办项 driver_weak_break 读它)
        dst_cron_reminders,  # noqa: F401 · DEC-156 · 海外夏令时切换提醒 4/10月首周日(Cowork cron 需手动±1h · 0 LLM 仅提醒)
        early_footprint,  # noqa: F401 · DEC-109 P1c · 吸筹/领先脚印 EOD 19:55 打分(DEC-171 批1⑤ 前移 · 纯 SQL 6 源)
        em_hot_rank,  # noqa: F401 · DEC-287 F-3 / W2-5(2026-10-14)· 东财个股人气榜 17:16(榜单前 100 + 证据包宇宙逐票名次 → hot_rank_em_daily · DEC-230 单源例外只为人气榜开 · 拥挤读数不定段 · 0 LLM)
        emergent_candidates,  # noqa: F401 · 整链 1.4(DEC-331)· 冒头候选 20:19 交易日(主线页前 3 名之外:第 4~10 名且名次上升 ∪ 第 10 名之外有冒头读数的线 · 每条按来源印查准 · 研判场挑 EMERGENT 名单 · 0 LLM)
        eps_shadow_ledger,  # noqa: F401 · DEC-144 §5 ② 票级接全(2026-09-18)· 系统自测 EPS 影子对账 18:12(0 LLM · 快照 system_eps_forward × 券商同财年中位 × 年报/快报实际 · 写 var/outputs/eps_shadow-latest.md 给周会 §3 · 信心计不是闸)
        etf_daily_quotes,  # noqa: F401 · 2026-11-01 DEC-323 · 全部场内 ETF 日线
        etf_quote_fetch,  # noqa: F401 · DEC-171 批1④ · 4 旗舰 ETF 日行情 19:45(tushare fund_daily · 消费方=persona nt + fuse 护盘B)
        etf_snapshot,  # noqa: F401 · DEC-341 派工单 E1 · 线 ETF 与宽基 ETF 每拍快照价 交易时段每 5 分钟 :20 秒(全 A 快照不掺 ETF · 同一拍落 market_snapshot_5min · 机会账尾盘买线 ETF 基线读它 · 台账 #1311 · 0 LLM)
        event_calendar_machine,  # noqa: F401 · 重大修复 W1a(2026-11-23)· 事件日历机器行 18:27(股指期货 / 期权交割日 · 指数调样按规则推算 · 财报披露密集日计数 → event_calendar · recorded_by=machine_calendar)
        event_sentinel,  # noqa: F401 · DEC-171 批2③ · 盘中机械事件哨兵 5min(P0-4 · 持仓/预案急动+cls 加急→event_inbox+C 卡 · sector_spike 首发未接)
        evidence_pack,  # noqa: F401 · DEC-171 批1④ · 证据包七段 20:08 + 重试 20:20(manifest 三态 · 0 LLM)
        evidence_pack_render,  # noqa: F401 · DEC-217 同批 · job_evidence_pack_render_late 20:15 纯重渲
        exit_quality,  # noqa: F401 · DEC-213 §1.4 / PLAN 4.10(2026-09-03 · B 轮 W4-A)· 出场质量量尺 16:10(payoff_ledger 16:05 之后同源同窗)· 开仓中每日一行 + 归档一行终态 ⇒ exit_quality_daily;读方 = 证据包每票页 + 日报持仓段
        exright_shift,  # noqa: F401 · 2026-10-04 情况矩阵 · 除权日 06:55 盘前机械平移(持仓股数 / 成本 · 论点价位 kill · 活价格腿 · 派息出对账提醒 · 0 LLM)
        external_map,  # noqa: F401 · DEC-341 派工单 E1 · 外盘映射底图 21:30 交易日(外盘序列 × 同花顺行业板块 · 近 20 / 120 个配对日相关与弹性 · 隔夜对次日 · 读函数 overnight_lines 交哨兵预核包 · 0 LLM)
        forward_calibration_job,  # noqa: F401 · DEC-289 W7(2026-10-16)· 前瞻校准表 18:50 全量重算(画像 / 一致看多形态 / 失效条数 / 主驱动 / 弹性 × T+1 / T+5 超额 · 按日聚类 t · 只印读数不进任何闸 · 徽章 `render_calibration_badge`)
        forward_returns_job,  # noqa: F401 · 重大修复 W1a(2026-11-23)· 前向收益 20:35(当日 + 补近 10 个交易日 · 复权只用因子比值 · 第 N 日按交易日历 · W0-SPEC §1.11)
        fund_sector_allocation,  # noqa: F401 · DEC-263 E3(2026-10-03 · 批 6)· 公募行业配置表 周日 09:30(申万一级超配倍数 · 画像格第一行)
        game_state,  # noqa: F401 · DEC-261(2026-10-02 · 批 3)· 市场级七格 19:54 + 票级博弈状态表 19:57(0-LLM · 读数不进闸)
        handoff_check_job,  # noqa: F401 · PLAN 阶段0.1(2026-08-17)· 交接边日跑核 18:12(四条判据:新鲜度/分布退化/零消费方/量级断言 · 夹在 issue_verify 18:10 与运维日报 18:20 之间 · 治「变形边」—— 边通着而值变了,0150 五问一条都抓不到)
        hard_facts_job,  # noqa: F401 · 重大修复 W1a(2026-11-23)· 硬事实 23:05 + 次晨 07:10(公告标题 · 异动 · 解禁 · 披露日 · 质押 · 控股权转让 · 审计意见 → hard_facts · 词表唯一真相 veto_class · W0-SPEC §1.10)
        holder_transfer_scan,
        holding_basket,  # noqa: F401 · DEC-342 批 1(路 A · B4)· 持仓篮子每晚一行 20:20 交易日(只出读数)
        holdings_snapshot,  # noqa: F401 · DEC-122 批5-8 · 持仓 EOD 快照 22:50(纯数据零告警 · 6/30 评估底座)
        hot_keywords,  # noqa: F401 · DEC-261(2026-10-02 · 批 3)· 东财个股热搜概念热度落表 19:52(弱手接盘度第 ④ 件)
        ifind_ah_premium,  # noqa: F401 · DEC-230(2026-09-17)· AH 溢价 iFinD 问财单写 17:00(全部两地上市对 · 汇率取 iFinD 折算)· 取代 akshare 东财 AH 榜 + 手工 30 对 + 写死汇率 0.91
        ifind_block_trade,  # noqa: F401 · DEC-230 D7(2026-09-17)· 大宗交易逐笔 p02152 + 市场汇总 p02317 iFinD 单写 16:30 + 20:00 复核(0 LLM)· 取代 06:30 akshare 逐笔回补脚本 / 16:30 tushare 逐笔聚合头 / akshare 汇总应急
        ifind_boards,  # noqa: F401 · DEC-230 D3(2026-09-17)· 同花顺板块目录 / 成分 / 日 K iFinD 单写 17:10 + iFinD 独有概念板块 周一 00:40(配额重置后 · 0 LLM)· 取代 tushare ths_index/ths_member/ths_daily 与 akshare 行业 K 线
        ifind_capflow,  # noqa: F401 · DEC-230 D2(2026-09-17)· 资金流三层 iFinD 单写 19:30(个股 p02026 → 大盘全 A 求和 → 行业 / 概念成分求和)· 取代 akshare 30 分钟三档 / tushare 四表 / 池表投影 / 19:40 覆盖 job / 主源覆盖复核
        ifind_chem_price_edb,  # noqa: F401 · #949(2026-10-22)· 化工产品现货价(生意社基准价 / 同花顺周度)iFinD EDB 每日 18:07 近 60 天 upsert(0 LLM)· 证据包方向页「上游读数」列
        ifind_chips,  # noqa: F401 · DEC-230 D7(2026-09-17)iFinD 问财筹码 18:40 + 21:40 · 🔴 2026-11-06 两班 enabled=False(换回 tushare cyq_perf 19:40 单写 · 回滚期至 12-06 · 在册不注入)
        ifind_earnings_forecast,  # noqa: F401 · 2026-10-12 用户拍板 · 业绩预告 iFinD 问财补源 09:55 / 19:55 / 22:55(含非交易日 · 只补 tushare 缺的行 · 永不覆盖 · 行标 ifind · 0 LLM)
        ifind_eod,  # noqa: F401 · DEC-230 D1(2026-09-17)· iFinD 收盘行情单写方 15:30(daily_quotes / daily_basic_daily / stk_limit_daily · 取代 tushare 头 → 东财 → 新浪 → 腾讯补估值四段换头链)
        ifind_etf_fund,  # noqa: F401 · DEC-230(2026-09-17)· 场内 ETF 净值 / 规模 / 份额 问财单写 19:50 + 08:40(etf_fund_daily 全表 + 旗舰 fd_share)· 取代 16:00 基础接口只写规模 + 06:30 东财补净值两写方拼表 · 治旧份额序列整体晚一天
        ifind_history_drip,  # noqa: F401 · DEC-230 原则 4(2026-09-17)· iFinD 历史整段重取 每天 21:10(个股资金流缺口日 → 个股估值时点历史 · 服务器侧基础池预算硬闸 · 0 LLM)
        ifind_limit_pool,  # noqa: F401 · DEC-230 D4(2026-09-17)· 涨跌停池 + 板块连板天梯 iFinD 问财单写 16:05(0 LLM)· 取代 tushare limit_list_d / 开盘啦 kpl_list 聚合
        ifind_macro_edb,  # noqa: F401 · DEC-230 D8(2026-09-17)· 宏观 CPI / PPI / M2 / GDP 当季同比 iFinD EDB 每日 18:05 近 400 天 upsert(0 LLM)· 取代 tushare cn_cpi / cn_ppi / cn_m / cn_gdp
        ifind_margin,  # noqa: F401 · DEC-230 D7(2026-09-17)· 两融逐只(股票 + ETF)+ 交易所汇总 iFinD 问财单写 09:20 / 19:40 补最近 4 个交易日缺口(T+1 · 0 LLM)· 取代 tushare margin_detail / margin 19:40 evening 槽
        ifind_supplement,  # noqa: F401 · DEC-073 · iFinD supplement slot1/2/3(DEC-122 批4 收缩 18→9 表 · ths_bd 低频)
        ifind_sw_index,  # noqa: F401 · DEC-230 D3-B/C(2026-09-17)· 申万成员(问财)/ 申万日线(ths_hq .SL)/ 申万与宽基估值成分求和 17:25(0 LLM)· 取代 tushare index_member_all / sw_daily / index_dailybasic
        ifind_token_monitor,  # noqa: F401 · DEC-073 · refresh_token 5/3/1d expire alert(DEC-122 批4 · 保活理由=L2 三工具)
        ifind_wencai,  # noqa: F401 · #487/#491 · 问财口两个 job:龙虎榜席位游资标签 19:52 · 股权集中度每月 3 日 05:20(前十大流通股东持股比例合计 · 全市场 5,569 只)
        ignition_cluster_leads,  # noqa: F401 · 2026-08-30 · 点火线索簇面 20:12(0 LLM)· DEC-203 反馈回路的落点(点火池−研究池 差集 → 环节级簇 → **研判场**新簇立项位)· 同批拆掉 f0_nomination 的主线外机械发现闸(F0 不否决不提权 · 用户拍板)
        ignition_evidence_ledger,  # noqa: F401 · 2026-10-07 #827 · DEC-227 点火榜证据 kind 前向收益账 20:17(研究面全员 · tN 由 payoff_ledger 16:05 回填)
        ignition_watch_materialize,  # noqa: F401 · 2026-09-08 · 方向图观察腿 0-LLM 物化 23:50 · 治 DEC-214 §1.5 验收判据没达成(现查 52 只有确认位而只有 6 只挂上腿 ⇒ 45 条纯研究层论点点火了也不会被推上庭)· 真根因是载体错配:工具把腿以文字返给 LLM 让它逐条手动武装(铁律 43.1 高危三特征全中)
        index_futures_basis,  # noqa: F401 · pending_work#192(2026-08-18)· 期指近月基差 16:10(逐合约日线→futures_daily_archive + 年化贴水→index_futures_basis_daily · 0 LLM · 只落库不产判断)
        index_membership,  # noqa: F401 · 数据彻查 T4 · 宽基成分快照 周一 18:45(tushare index_weight · nt 信号读)
        index_option_iv,  # noqa: F401 · 2026-11-01 DEC-323 · 股指期权近月平值隐波
        instructions_drift,  # noqa: F401 · DEC-159 方案B · UI 粘贴层 vs git 对账 16:40(第9层载体防再漂 · 漂移推卡)
        intel_jobs,  # noqa: F401 · DEC-068 起的日内 / 日频采集与运维 job 集(DEC-230 起全部 iFinD 单源 · 新闻类除外)
        intraday_bars_archive,  # noqa: F401 · DEC-176 §6 · 日内 K 线归档 16:25(当日增量 · 0 LLM)
        intraday_bars_backfill,  # noqa: F401 · DEC-177 · 观察面日内历史增量补齐 16:40(新票进池次日自动补 · 0 LLM)
        intraday_fact_card,  # noqa: F401 · DEC-245 D8.1(2026-09-26)· 盘中事实卡宿主 每 5 分钟 :02 档 09:02~14:57(涨停池 / 放量 / 事件哨兵 / 异动 四段 + 入场带第五段合一张 · 无新事件的段印一行 · 不截断 · 四个原 job enabled=False 可回滚)
        intraday_jobs,  # noqa: F401 · auction_1min / eod_lhb(holdings_5min 已退 · DEC-218 ⑧-3)
        intraday_limit_watch,  # noqa: F401 · DEC-233 Q4(2026-09-19)· 盘中涨停池事实卡 每 5 分钟 09:35~14:55(iFinD 今日池 → 同一套聚簇 → 新首板 / 二板 / 炸板 / 龙头变化 · 只印不武装不下单)
        intraday_readings_job,  # noqa: F401 · DEC-218 ⑧-3 · 三类票 5 分钟读数表写方
        ipo_calendar,
        issue_verify,  # noqa: F401 · 2026-08-16 · 台账判据体检 18:10(逐条跑 ISSUE 的 verify: 判据 → 疑似已修清单 · 刻意排在 18:20 运维日报前 · 治「台账零机器面 ⇒ 状态只在发现那一刻被写一次」· DESIGN-2026-08-17 问题二)
        kill_materialize,  # noqa: F401 · DEC-173 收尾批(用户拍板方案A)· 论点 kill → advisory 腿 19:20(只产信息卡不产照做卡 · 阈值方向全取论点原文 · 公告类转逐码盯词交哨兵)
        kill_precheck_job,  # noqa: F401 · v6 组T(2026-08-27)· 持仓 kill 机械预核 **20:14**(DEC-211 §1.3 由 20:10 挪开 · 避开 20:08 证据包与 20:10 sector_state)· T2-③ 红旗门持仓侧对偶 · price/capital/announcement/logic 四分类 · PG kill_evening + 庭读物 md · 逻辑证伪类留 LLM
        large_orders_job,  # noqa: F401 · 16:30 大单 EOD
        ledger_health,  # noqa: F401 · DEC-173 · 持仓账本七项体检 19:15(周期截断/流水倍数/卖出缺股数/轨道漂移/论点缺行/触发方向矛盾/裁决悬空 · 只报不改)
        limit_open_times_check,  # noqa: F401 · 2026-11-01 设计稿 A12 · 开板次数两家对账
        line_auction_confirm,  # noqa: F401 · 整链 1.1(DEC-331)· 现在只剩线竞价三个数的算法 line_stats(09:25:40 线事实构建调)· 09:26 确认表与 09:26:30 兜底作业 DEC-338 已退役 · 模块已无作业注册 · 0 LLM
        line_pulse,  # noqa: F401 · DEC-289 W18 / W20(2026-10-16)· 线脉搏 0-LLM 交易时段每 5 分钟(3-58/5 · 线事件只看盘面,授权线随夜里买单退役 · DEC-338 · surge / diverge / ebb 进 desk_events · 放过账 unexplained 机器记)
        macro_leverage_edb,  # noqa: F401 · B4-7(2026-09-08)· 宏观杠杆率 EDB 刷新 每月 2 日 05:10 · 治「三张 EDB 表从 slot3 摘掉之后没有任何东西再更新它们」——`macro_leverage_yearly` 因此停更 21 个月
        main_driver_job,  # noqa: F401 · DEC-289 W1(2026-10-16)· 主驱动板块 20:05 交易日 + 21:15 开庭夜补跑(票所属同花顺概念 / 行业里 20 日联动最高者 + ρ / β · 涨停原因优先 · stock_main_driver_daily · 0 LLM · 只印读数)
        mainline_close_job,  # noqa: F401 · DEC-342 批 1(路 A · A1)· 主线度收盘行 19:50 交易日(算法在 src/analytics/mainline_degree · 20:45 滚动门槛取样读它)
        mainline_entry_score,  # noqa: F401 · DEC-253(2026-09-27)· 主线页次日开盘入场读数 + 高潮龙头通道记分 周日 18:50(0 LLM · 周会读)
        margin_first_ready,  # noqa: F401 · 2026-11-01 · 两融官网首发时刻自量
        market_break_jobs,  # noqa: F401 · 2026-10-16 休市段停机:L 20:22 停机前先跑快照 + 「可以关机」卡 · P 开机后补跑停机窗里的周任务 / 收尾任务(0 LLM · 日历 src/core/market_break · 政策表 src/scheduler/market_break_policy)
        market_dims,  # noqa: F401 · DEC-341 派工单 E1 · 市场十维读数 22:10 交易日(今天的值 · 近 20 / 120 日分位 · 两窗差 · 只印读数不出结论词 · 0 LLM)
        market_fuse,  # noqa: F401 · DEC-171 批1④ · 大盘保险丝双槽 14:33/20:05(量化踩踏×国家队护盘 · 不自动砍仓)
        market_mainline_daily,  # noqa: F401 · DEC-233(2026-09-19)· 市场主线日表 16:20 + 20:02(当日真涨停池按概念 + 涨停原因聚簇 · 家数 / 连板 / 龙头辨识度 / 第几天 / 昨停溢价 / 情绪周期读数 · 证据包「市场主线页」与 opportunity_audit 视野池读 · 只摆读数不给结论)
        market_panorama,  # noqa: F401 · DEC-270 ⑤(2026-10-04)· 市场全景读数 20:01(六轴 + 龙头接力快读数 + 状态档 × 各打法表现 全史 / 近 120 日 · 0 LLM · 证据包 / 就绪包 / 预裁留席行读)· DEC-283 起尾部写环境档机器锚 env_gear_daily(风险上限,不是预测)
        market_state,  # noqa: F401 · 整链 1.3 / 1.6(DEC-331)· 市场两层状态 20:04 交易日(机器标签 · 近 10 日平滑 · 冒头名额 / 盯盘宽度两列 DEC-338 起停写)+ 上一夜线判断 / 冒头候选结算 · 0 LLM
        micro_proxy,  # noqa: F401 · DEC-171 批1④ · 微盘代理集月快照 每月1-7日 20:00(市值最小400 自建 proxy)
        minute_watch,  # noqa: F401 · 2026-10-14 用户拍板 · 分钟盯盘 交易时段每分钟(持仓 ∪ 清单快照 + 持仓炸板 / 高开走弱事件 · 落 intraday_analysis(task_id='minute_watch') · 作战台事件流同 TACTIC 唤醒 · 0 LLM 不推卡)
        news_entities,  # noqa: F401 · DEC-230 §6.23(2026-09-17)· 外媒认票名录:全 A 公司英文名 问财周日 18:40 刷新(company_profile.english_name 唯一写方 · 0 LLM)
        night_chain_jobs,  # noqa: F401 · v6 组T(2026-08-27)· 夜链 0-LLM 编排:night_readiness 20:20-21:55/5min(核雷达+红旗+证据包→就绪 json)+ evening_delta_pack 22:50(研报/投关/公告增量→庭读物)+ evidence_pack_refresh 22:00-次日17:55/5min(MR_STATUS DONE → 重建重渲 F0 · 庭日翻日前都轮询 · 2026-10-14)· memo_batch_trigger 已随备忘批退役(DEC-218 D2/D4)
        night_chain_status,  # noqa: F401 · DEC-218 D4(2026-09-04)· 夜链状态 08:50:六看门收一 —— 读三份终稿首行 / 各槽「一行退」/ 会话死因串 → night_chain_runs 账本 + 限额停摆登记 + 期望集合 A 面 → 一张 D 类卡;18:20 日报接
        night_settlement,  # noqa: F401 · 重大修复 W3(2026-11-23)· 夜里结算 20:25 交易日(判断栏 strong_if / weak_if / dead_line 逐条对当天线 × 时刻 / 成员表判 成立 · 不成立 · 判不出 → card_judgement.settlement · 只念读数不改规则 · 三个读数进次日市场卡 · W0-SPEC §1.6 · 0 LLM)
        object_cards,  # noqa: F401 · 重大修复 W3(2026-11-23)· 四张对象卡夜版 23:40 每晚 + 交易日 07:20(账户 · 市场 · 线 · 票 → object_card_night · 夜链跑不跑都出 · 判断栏读时并上 · W0-SPEC §1.5 · 0 LLM)
        object_cards_backfill,  # noqa: F401 · 台账 #1291(2026-11-24)· 夜版票卡 / 线卡补建 北京 20:00 ~ 次日 09:20 每 2 分钟(线卡 roles ∪ 票卡判断栏的票缺夜版票卡就补 · 写了线卡判断栏的线缺夜版线卡就补 · R11 · 逐只提交 · 整份建卡在跑时等它落库 · 写口不再同步建 · 0 LLM)
        opportunity_audit_job,  # noqa: F401 · v6 组B(2026-08-27)· 机会捕获对账 15:40(RM3:top movers 三问五归因 · 同飞检测器 · miss 独立推卡 + 恒0报疑)
        opportunity_ledger,  # noqa: F401 · 重大修复 W3(2026-11-23)· 机会账 15:10 当日 + 20:40 补算近 4 个交易日(当天最强的线 × 线内前排 × 买得到的时刻 · 之后表现只经 forward_from_price · 四条朴素基线 · 未扣费是上界 · W0-SPEC §1.9 · 0 LLM)
        ops_digest,  # noqa: F401 · 0131/0132(2026-08-15)· 日度运维汇总卡 18:20(DEC-171 决议 7 唯一运维载体 · 接 alert_history/errors.db/undelivered.db 三源(claims 回路随 DEC-218 D9 退役))
        osint_supplement,  # noqa: F401 · DEC-121 · OSINT 产业验证(互动易 22:30 + 机构调研 18:30)
        overnight_scan,  # noqa: F401 · PLAN-2026-08-20 R5-4(2026-08-21)· 隔夜机会增量扫描 06:05(持仓∪候选池晚间利好粗筛 · 0 LLM · 哨兵卡一「隔夜机会」段唯一数据源 · 治「风险侧活机会侧死」的隔夜镜像)
        p0_now,  # noqa: F401 · DEC-287 G-1 ① / D.11(2026-10-14)· P0 即时手机卡 每 30 分钟 24/7(CRITICAL · 额度 · 停手线 · 跑旧代码 · 即将到期 · 每类同日一张)
        panic_grid_intraday,  # noqa: F401 · DEC-341(2026-11-26 · 整体修复包 A)· 盘中恐慌格 交易日 14:40(中证 1000 盘中跌幅 ∧ IM 隐波日变 · 判法同夜里 money_structure.is_panic · 落 intraday_analysis task_id='panic_grid' 一行事实 · 可重入 · 0 LLM · 不下单)
        path_base_rate,  # noqa: F401 · DEC-341 派工单 E1 · 路径基率 21:25 交易日(指数按怎么开 × 量能 × 情绪 × 昨天形状 · 个股侧复用标准基率工具 · 只作背景 · 0 LLM)
        payoff_ledger,
        pool_gc,  # noqa: F401 · DEC-171 批1④ · 候选池 TTL 治理 周日 19:00(安全闸:active>150 强制 dry-run 零写库 · 一次性清理走周末用户批准)
        position_guard,  # noqa: F401 · DEC-158 C8 · 主仓 swing trailing 保护 19:05(峰值-15%/MA20 只升不降 · 弹卡不自动卖)
        position_risk_watch,  # noqa: F401 · DEC-109 P4 · 持仓风险/时间止损 EOD 22:45 扫描(漏斗3 双闸砍仓兜底 · 代码层 enforce)
        post_quota_reset,  # noqa: F401 · 2026-11-01 设计稿 A9 · 行情池重置后补缺
        public_site_export,
        readiness_packs_job,  # noqa: F401 · v6 组T(2026-08-27)· 作战台就绪包 09:15(var/ops_desk/ · armed 全量/持仓保护位/雷达晨态[昨日EOD]/相位/昨夜摘要/条件单参数块 · 头部铁规:快照仅冷启动,状态类强制现查)+ 尾盘就绪包 13:55(fired 未处置置顶/做T 未平预告/t1 资格/event_inbox 未消化/现价 vs 保护位)
        readiness_sentinel_job,  # noqa: F401 · v6 组T(2026-08-27)· 哨兵机械预核包 05:58(停牌 tfp 实时/美股期货两档降档/gap 跳空腿级预判/kill 隔夜比对/公告存在性 · PG sentinel_am + md · 公告语义与 veto 裁量留哨兵 LLM)
        reading_usage,  # noqa: F401 · 重大修复 W3(2026-11-23)· 读数用没用账 18:15 交易日(指令账 price_trace.cited · 放过账读数 · 写口不符拒单 ⇒ reading_usage_ledger 支持 / 反对 / 不符 / 缺位四种计数 · unused_readings 近 N 周没人引的读数 · 接替退役的 design_usage_ledger · 0 LLM)
        redflag_daily,  # noqa: F401 · v6 组A(2026-08-27)· 机械红旗门 20:05 全市场三态旗(旗数以 FLAG_FUNCS 为单一真相 · AUDIT §2 分层 · 闸门 18 读 severity+state · 每旗独立落盘)
        reg_line,  # noqa: F401 · DEC-341 派工单 E1 · 控线证据单 收盘版 21:35 / 尾盘版 14:35 交易日 + 历史回看 周六 10:30(区间口径偏离值 · 上限价 · 窗口日历 · 五条指纹 · 只交名单不叫醒 · 0 LLM)
        research_call_ledger,  # noqa: F401 · DEC-293(2026-10-18)· 研究预判机器账 19:06(研判场最强票 / 主攻线 / PREDICT 行 / 庭买入 · 复权收盘 T+1 / T+w 结算 · 只是量尺)
        research_layer_fill,  # noqa: F401 · DEC-263 E1 / E3(2026-10-03 · 批 6)· 20:03 腿价机器兜底 + 目标三源 + 方向画像格(19:57 博弈表后 · 20:08 包前)
        restructuring_scan,  # noqa: F401 · DEC-229 ③(2026-09-16)· 重组 / 资产注入 / 控制权变更线索 19:58(全市场近 5 日快讯主体码 · 证据包一页 · 只摆事实)
        revisit_watch,  # noqa: F401 · DEC-158 C1 · 高确信断档回访 22:15(top5 → evening Phase 0.52 必读)
        rule_budget,  # noqa: F401 · DEC-171 批1④ · 规则预算审计 周日 19:10(8k/任务 zero-sum · 批1 基线模式出 19 万字符账供批3 大赦)
        schedule_reconcile,  # noqa: F401 · DEC-171 批1① · Cowork 时刻表对账+DST 哨兵 每日 09:00 含周末(cron=本地墙钟取证 · 漂移>30min 告警 · 切换前 7 天新 cron 清单卡 · 0 LLM)
        scorecards_job,  # noqa: F401 · DEC-341 派工单 E2 · 记分作业 18:05 交易日(尺子记分卡 · 三本账各记自己的账 · 三本账读得到吗 · 回看近 7 个交易日补到期的格 · 读数不是开关 · 0 LLM)
        sector_accumulation,  # noqa: F401 · DEC-287 M-3(2026-10-14 · W1-F F.3)· 板块吸筹日表 20:06(雷达 20:04 后 · 证据包 20:08 前 · 0 LLM · 证据包「板块吸筹页」/ 就绪包 / 首屏卡读 · 只印读数)
        sector_state,  # noqa: F401 · v6 组A(2026-08-27)· 轮动雷达 20:10 四态+翻转推卡(90 行业+387 概念 · 实验② 预注册阈值 · partial-day 守卫)
        sector_taxonomy_job,  # noqa: F401 · DEC-287 M-2(2026-10-14 · W1-F F.2)· 三套分类对照表 17:20(板块目录 17:10 后 · 成员重叠 ≥60% 自动对 · ruled 行不覆盖 · 0 LLM · 证据包主线页「裁对照」块 / 吸筹页人话名读)
        seesaw_pairs,  # noqa: F401 · DEC-341 包 B1 · 跷跷板对 20:20 + 滚动门槛现值 20:30 交易日(同一模块两个作业 · 0 LLM · 只出读数)
        segment_lifecycle_job,  # noqa: F401 · DEC-289 W5(2026-10-16)· 环节双轴生命周期 20:05(资金流 19:30 / 涨停池兜底 19:45 后 · 证据包 20:08 前 · 0 LLM · 只印读数 · 证据包方向信号页「环节谱」块)
        sentiment_phase,  # noqa: F401 · DEC-163 批3 · 情绪五相状态机双槽 15:12 实时 + 20:00 真值复核(0 LLM · 调制信封/哨兵/兑现窗)
        shareholders_refresh,  # noqa: F401 · DEC-109 P6 · 股东户数(命门②)增量保鲜 周六21:00(F-04 治本 · 7 月 Q2 自动入库)
        structure_price_job,  # noqa: F401 · DEC-289 W21(2026-10-16)· 结构价 夜价 20:06 + 盘中现价每 5 分钟(夜价 ‖ 现价 · 执行官快审包 / 价位留痕读)
        system_map_nightly,  # noqa: F401 · v6 组E(2026-08-27)· 生成物 nightly 18:05(8 份 docs/generated 刷新 + dec_index_check 三格夜核 + git 卫生提交 · 治「靠人记得跑 ⇒ stale 6 天 ⇒ 切换周对着一张旧地图对账」)
        t1_fast_lane,  # noqa: F401 · DEC-199(2026-08-21 晚3)· t1 基因表 17:40 全市场 + 资格单终版 15:35(盘中首版由 event_sentinel 每 5min 物化 · 0 LLM 纯事实)
        tactic_events,  # noqa: F401 · DEC-283 第二档 S4(2026-10-12)· 战术事件 0-LLM 交易时段每 5 分钟(2-57/5 · 清单 ∪ 持仓 · 程序算事件、执行官判成立 · 落 intraday_analysis(task_id='tactic_events'))
        # DEC-109 Phase 6 退役(2026-06-02 · 用户拍板):second_level_window(auction_tail_30sec/
        # open_moment_3sec)2 job 每日 9:24:30/9:30 拉全 A ~5500×34 次写 var/realtime_ticks · 供已删
        # Hook46/35 · 现 0 消费 · 漏斗跑在 9:25 之前喂不进当日 · 9:25 是用户人在环中集合竞价拍板 →
        # 纯浪费(F-08)· 模块 + 2 测试已删 · 详 docs/decisions/DEC-109-*.md
        ths_desk_sync_job,
        tn_returns_backfill,  # noqa: F401 · DEC-087 P1 · T+N 回填 16:00(学习闭环总闸)
        trader_stats,  # noqa: F401 · DEC-163 批4 · 游资 30 天定量画像 周六 10:00(纯 PG · 出口确认非入场跟随)
        trigger_mirror_reconcile,  # noqa: F401 · pending_work#358 · 触发器镜像对账+自愈 18:05
        tushare_backup,  # noqa: F401 · DEC-245 W4(2026-09-26 · 拍板 6)· 四项事实类 tushare 日更备源核对 + 补缺 17:20 / 20:20(收盘行情 / 大宗 / 板块日 K / 全 A 宇宙 · iFinD 主源不动 · 只写认证列 ON CONFLICT DO NOTHING · 账 tushare_backup_daily → 18:20 日报)
        tushare_lhb,  # noqa: F401 · 2026-11-06 用户拍板 · 龙虎榜 tushare 单写 19:00 + 21:05 同源复取(lhb_list / lhb_inst / actions · top_list / top_inst 全市场各一次 · 取代 DEC-230 D4 问财单写 · 问财那一路实扣行情池)
        tushare_pledge_holder,  # noqa: F401 · 2026-09-23(`#747` ② · 用户拍板事实类用 tushare · DEC-230 §9)· 控股股东 / 大股东**持股口径**质押比 每交易日 17:35(pledge_detail 每票每股东最新公告行 · 研究面宇宙 · 红旗 20:05 第二腿的数据面 · 表未建 ⇒ 回执 skipped 不抛)
        tushare_supplement,  # noqa: F401 · DEC-117 · tushare 付费主源 supplement EOD 17:00 + 晚间 19:40 第二轮(DEC-122 批1-1 · 7 张晚间发布表)
        tushare_token_monitor,  # noqa: F401 · DEC-122 批2-3 · tushare token live 探针 每日 08:05(20+ 表唯一来源单点监控)
        us_daily_archive,
        valuation_local,  # noqa: F401 · DEC-241 W1 拍板 1(2026-09-25)· 估值本地复算 每交易日 19:25(pe_ttm / pb / ps_ttm / dv_ttm 按公告日时点从 tushare 财报 + 分红全史复算 → valuation_local_daily · 写回 daily_basic_daily 非 iFinD 行标 local · 当日与 iFinD 行对账 · 0 iFinD 配额)
        volume_surge_watch,  # noqa: F401 · DEC-229 ④ T1(2026-09-16)· 盘中放量突破候选信息卡 每 5 分钟 09:35~14:55(量比 ≥2 ∧ 涨幅 ≥3% 首版 · 不武装不下单)
        weight_ablation_job,  # noqa: F401 · ISSUE-0817C ④(2026-09-18)· 权重置零遥测 每周日 17:30(chip_persona 五组 + early_footprint.WEIGHTS 逐维置零 → probe_value 进轨2 · 排在 17:50 常量遥测前)
        winrate_strata,  # noqa: F401 · DEC-109 P5 · 分层胜率证伪仪器 EOD 16:15(早期vs主流/龙头早期vs跟随 + 仓位校准)
        wiring_audit,  # noqa: F401 · 0173/0174(2026-08-29 用户拍板)· 接线体检 18:15(逐条跑 wiring_registry 探针 → 机械定状态 · 紧挨 ops_digest 18:20 之前 ⇒ 卡面读到的一定是当天状态 · 治「每条连接都是单边声明、没有机制强制两边都在动」)
        workaround_counter,  # noqa: F401 · AUDIT-2026-10-29 M2 · 绕路计数器 07:20(近 24h 会话转录 · 固定绕开写法 / 同一报错首行 / 「不是本次」措辞 · 新出现或连续 3 天 ⇒ 自动转待办 · 0 LLM)
    )

    # 2026-05-09 DEC-065 钦定 · Hook 全砍 · ~50 task 改用 Cowork scheduled task
    # 原 src/hooks/ + src/scheduler/{hook_wrappers,hook_runtime,cron_dispatcher,throttle*}.py 物理删
    # 详见 master_plan_v2.md 第 26 章 + DEC-065
    from src.scheduler import (  # noqa: F401
        build_scheduler,
        cowork_pusher_job,  # noqa: F401 · v4 BUG 13 · cowork outputs 推飞书 60s interval
        cowork_slot_watchdog,  # noqa: F401 · W1-7(2026-09-11 · N5)· Cowork 槽未起跑 P0 · 每 15 分钟
        # —— 排在 20:08 证据包 / 20:30 裁决庭**之前**报,此时重启还来得及;
        #    链跑完再报 = 只是告诉你今晚那些决策用的是旧代码。只报不动(红线8)。
        #    🔴 **为什么非有这一班**:20:08 建包时 20:10 预核 / 20:12 新簇当天还是空的,
        #    而 22:00 起的 `evidence_pack_refresh` 有「研判场未收工不重渲」前置闸 ⇒ 只服务庭。
        #    新簇的设计消费方是**研判场(20:30 读包)** ⇒ 不加这一班,它永远看不见。
        #    ⚠️ 2026-09-03 首夜实测:本模块**没进本清单** ⇒ job 压根不存在,
        #    而 `JOBS.md` 已经把它列出来了、spec 也写着「09-03 起有这个通道」
        #    ⇒ 研判场 ckpt 当晚如实报 `DEP_MISSING`「通道未如期出现」。
        #    🔑 **代码有、spec 有、`JOBS.md` 有,而运行中的进程没有** —— 见下方守卫。
        # ⚠️ etl_jobs(stocks_derived_weekly)已退役删(审计 I 组 2026-06-17 · 7/8 衍生列恒 None · R1 现算 daily_quotes · 0 reader)
        feishu_retry,  # noqa: F401 · A-8 · 飞书重试 daemon 10s interval
        # ⚠️ 2026-08-30 订正:原注释写「r1_physical_filter + r4_aggregate」—— **两个都已不注册**
        #    (r4_aggregate 的 @scheduled_job 随 DEC-085 v8 cutover 移除 · r1_physical_filter
        #     在 v6 有意废止)。import 本身仍然必要,但**理由换了**:本模块现在注册的是
        #    下面 4 个 cowork watchdog。照旧注释找 job 会找不到,而找不到就会有人以为
        #    这行 import 是死的 —— 那正是「注释点名的东西没了、import 却还在」的形状。
        # ⚠️ PLAN 8.2(2026-09-03)· 本行**不再逐个点名 job** —— 上面那段注释刚说过
        #    「注释点名的东西没了、import 却还在」的病,而它自己在下一次加 job 时就会犯:
        #    8.2 加 `cowork_makeup_checklist` 时这条清单当场过期。清单的单一真相是
        #    `docs/generated/JOBS.md`(机器生成)与 `reg.collect_registered()`(运行期)。
        funnel_jobs,  # noqa: F401 · 本模块注册若干 cowork watchdog 类 job(清单 → generated/JOBS.md)
        job_registration_drift,  # noqa: F401 · 2026-09-03 · job 漏登**日跑** 19:50(启动自检抓不到「改了没重启」)
        mcp_data_probe,  # noqa: F401 · DEC-129 §11.4 A · MCP 数据级探针 每日 03:00(补 health_check 数据级盲区)
        mcp_health_check,  # noqa: F401 · A-7 · MCP 健康检查 1min interval
        mcp_tool_probe,  # noqa: F401 · pending_work#217(2026-08-18)· MCP 全量读工具真调健康 18:05(三态 ok/broken/skipped · skipped 不许渲染成 ok · 进 18:20 日报)
        mcp_version_drift,  # noqa: F401 · 批7 5.9(2026-08-10)· 每天 19:50 核「MCP 源码改了但进程没重启」
        #    —— `candidate_pool.armed_triggers` ↔ `trigger_ledger` 静默走样(首跑 16 只在漂)。
        ops_jobs,  # noqa: F401 · 2026-05-12 DEC-067 · errors_compact + backup_skills + trade_cal
        prune_stale_jobs,  # DEC-085 v8 P1-1 · start() 后清幽灵 job(r4_aggregate 等持久化残留)
        register_all,
        runtime_jobs,  # noqa: F401 · 3 运维 job · mirror / dump / health_check
        sandbox_skill_drift,  # noqa: F401 · 2026-09-03 · 沙箱技能三方漂移日跑 19:48
        shadow_t_review_job,  # noqa: F401 · #864(2026-10-12)· 影子做T 两本账周度产物 周日 18:40(周会 19:30 前 · 0-LLM)
        silent_fail_verify,  # noqa: F401 · 2026-05-12 L-2026-05-12-04 lesson · 周日 4:45 scan
        skills_transcript_audit,  # noqa: F401 · 2026-07-19 P1-1/P1-2 · 会话转录 vs PG 自报 skills 对账 每日 08:10(纯只读遥测 · verify_v6_skills_telemetry)
        #    —— 把「批次静默全失败」变成一条日报行 + 隔离坏 payload。18:20 日报之前跑。
        trigger_scan_job,  # noqa: F401 · DEC-128 A4/N6 · armed_triggers 盘中触发扫描 5min(0 LLM · C 类机会卡)
    )

    # Step 3 · 构造 + 注册 + 启动
    # 🔴 2026-09-27:单例锁**先于** `sch.start()` 过 —— 此前它只在 start 之后的 `_write_pid()` 里跑,
    #    被拒的进程退出前已把当刻到期的 job 跑了一遍(09-27 一天 1,018 次拒启 = 1,018 次半截调度 · 见 `_check_singleton_or_die`)。
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _check_singleton_or_die()
    try:
        sch = build_scheduler()
        count = register_all(sch)
        sch.start()
        logger.info(f"scheduler started · {count} jobs registered")

        _verify_no_unregistered_jobs(count)

        # ⚠️ DEC-085 v8 P1-1 治本(2026-05-29 上线后审计)· start() 后对账清幽灵 job
        # 持久化 SQLAlchemyJobStore 会残留已废 job(如 r4_aggregate v8 已废仍 20:30 fire)·
        # 必须 start() 之后调(此时持久化 job 已载入内存 · get_jobs() 才能见)
        pruned = prune_stale_jobs(sch)
        if pruned:
            logger.warning(f"scheduler reconcile · pruned {len(pruned)} stale jobs: {pruned}")

        # ⚠️ DEC-161 A2(2026-07-11)· 启动一次性 Cowork Layer2 解析诊断(daemon 运行态钉根因)
        # cowork_stuck_watchdog + instructions_drift 从上线起 daemon 态 100% 失明(§1.1)· 静态排查
        # (env/owner/ACL/interpreter)全干净无法复现 → 启动即打全链路 trace(不等 :40 cron)。
        try:
            from src.scheduler.funnel_jobs import _log_cowork_layer2_diag

            _log_cowork_layer2_diag("startup")
        except Exception as e:  # noqa: BLE001 · 诊断绝不阻塞启动
            logger.error(f"cowork_layer2 startup diag failed (non-fatal): {type(e).__name__}: {e}")

        # 2026-05-02 L-B7-05 · ws_enabled=true 时启 WebSocket 长连接(卡片按钮回调)
        try:
            from src.scheduler.feishu_collab_jobs import start_ws_if_enabled

            ws_thread = start_ws_if_enabled()
            if ws_thread is not None:
                logger.info(f"feishu ws_client started thread={ws_thread.name}")
        except Exception as e:
            logger.error(f"feishu ws_client start failed (non-fatal): {type(e).__name__}: {e}")
    except Exception as e:
        logger.error(f"scheduler start failed: {type(e).__name__}: {e}")
        return 2

    _write_pid()
    signal.signal(signal.SIGINT, _signal_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _signal_handler)

    print(f"[scheduler] started pid={os.getpid()} · jobs={count} · Ctrl+C to stop")
    for j in sch.get_jobs():
        print(f"  - {j.id} · next_run={j.next_run_time}")

    try:
        from src.fetch.gap_selfheal import run_gap_selfheal

        heal = run_gap_selfheal()
        if heal.get("gaps"):
            logger.warning(f"启动自愈 · 缺口体检 {heal.get('gaps')} · 已补 {heal.get('filled')}")
        # 🔴 板块塌陷单独报(2026-08-29)· **不能被上面那个 else 吞掉**:
        #    整板块缺失在「按全表行数」的判据下是隐形的(北交所曾连续 18 个月零行而
        #    每天都在打印「无整日缺口」)—— 只报 `gaps` 就是继续打印那句假绿。
        if heal.get("board_gaps"):
            logger.error(f"启动自愈 · **板块覆盖塌陷** {heal.get('board_gaps')} · 只报不补,需人裁")
        if not heal.get("gaps") and not heal.get("board_gaps"):
            logger.info("启动自愈 · 近 30 交易日无整日缺口、无板块塌陷")
    except Exception as e:  # noqa: BLE001 · 自愈失败不阻断启动
        logger.error(f"启动自愈失败(non-fatal): {type(e).__name__}: {e}")

    # Step 4 · 前台阻塞(台账 #1356 ①:每 PROBE_EVERY_S 秒直连探一次库 · 断过又恢复 ⇒ 进程自退由 pm2 拉起)
    from src.scheduler.db_watchdog import PROBE_EVERY_S, DbWatch, exit_for_restart

    _db_watch, _last_probe = DbWatch(), time.monotonic()
    try:
        while not _shutdown_requested:
            time.sleep(1)
            if time.monotonic() - _last_probe >= PROBE_EVERY_S:
                _last_probe = time.monotonic()
                _why = _db_watch.tick()
                if _why:
                    exit_for_restart(sch, _why, _clear_pid)
    finally:
        sch.shutdown(wait=True)
        # DEC-065 砍 Hook · 原 shutdown_runtime() 已废
        _clear_pid()
        logger.info("scheduler stopped cleanly")
        print("[scheduler] stopped cleanly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
