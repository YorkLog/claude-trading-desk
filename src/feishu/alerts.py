"""系统级告警语法糖(A-8.5 阶段 3 v3 · 三告警接入点统一入口 · RFC 003 v0.3 + DEC-039 + RFC 002)

三告警:
- alert_data_source_all_failed · `intel_jobs._safe_akshare_call` 多后端全挂(应急 / 期货 / 新闻类残留的 akshare 调用)·
  ⚠️ **只报不挡**(系统没有「不接受新决策」那道闸)· DEC-230 起 fallback 链路由与 `source_state` 状态位已删
- alert_mcp_unhealthy · L-A7-01 · MCP server 启动器缺失 / Claude Desktop 配缺
- alert_pg_unreachable · L-A3-03 · PG health check 失败

设计(2026-04-26 RFC 003 v0.3 + 2026-04-25 RFC 002 钦定 · 红线 9 + 哲学层第 8 条):
- 三告警都构造 D 模板完整三层(信息 + 指引 + project_action_block)· **不再用 no_silent_mode=True 强制中断短卡**
- D 模板视觉差异化(emoji ⛔ + header red)· 但触发权 / 指引层 / 静默策略全平等
- 系统不做时段静默 · 静默是用户那一侧的事(手机静音 / 飞书勿扰)
- 内置 1 小时节流(同 alert_key 1h 内只发 1 次)· 防消息淹没 · 真急事走规则引擎独立模板
- send_card 失败被吞 · 告警失败的失败再告警 = 死循环 · 不允许冒泡
- 调用方传具体 error / 上下文 · 告警卡 info_lines 自带定位信息

A-8.5 阶段 3 v3 改动(RFC 003 v0.3 决策 D2):
- `actions: list[str]` 字段已删 · 替换为 `project_action_block: str` 必填
- 三告警 project_action_block **退化版**:只填"⚡ 直接命令"段(slash 命令清单)·
  **不填** NEW/EXISTING / Project 名 / Project URL / D8 5 大准确性提示 ·
  理由:系统级告警是"基础设施异常 · 直接执行命令修复" · 不是"进 Project 跟 Claude 分析" ·
  D8.5 软约束承认(见 DEC-046 升级 C):告警卡跟决策卡的 project_action_block 用法不同

节流约束(2026-06-24 P2-2 升级 · 跨进程持久 · D3-01/D5-01 治本):
- 进程内存快路径 + .state/alert_throttle.json 跨进程持久(治 watchdog 短命进程内存清空致节流失效)
- 🔴 fail-open:节流文件读/写失败一律放行(宁多发不静默 · 红线 9)
- 测试用 reset_throttle_for_test 清状态(内存 + .state 文件)

依赖关系:
- intel_jobs / mcp_health_check / db_health 调本模块 → send_card → push_card
- 调用方失败 send_card 的网络错由 dispatch 自动入队 · 调用方不感知
- 调用方失败 send_card 的永久错(凭据 / 4xx / 30KB 超限) → except 静默 · logger.error 已写
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
from datetime import UTC, datetime, timedelta, timezone
from datetime import time as dtime
from pathlib import Path
from threading import Lock
from typing import Any

from src.core.exceptions import FeishuPushFailedError
from src.core.logging import get_logger
from src.feishu.cards import CardPayload, CardUrgency
from src.feishu.dispatch import CALLER_WRITES_HISTORY, send_card
from src.feishu.tiers import ROUTED_STATUSES as _ROUTED_STATUSES

logger = get_logger("feishu")

_ALERT_THROTTLE_SEC = 3600  # 1 小时同 key 不重复
# 节流持久层 GC 保留期 · 必须 ≥ 全系统最大节流窗(24h)× 2(ISSUE-0819B:曾为 2h ⇒
# 一切 >2h 窗的跨进程节流结构性失效)。新增更长窗口的 key 时本值要 ≥ 那个窗 × 2。
_THROTTLE_GC_KEEP_SEC = 48 * 3600
_last_alert_at: dict[str, datetime] = {}
_lock = Lock()

# 批 4 P1-4(2026-05-30 · 红线 9 真实风险治本):告警投递持久化 + 带外兜底
# 真因:旧 _safe_send 失败只 logger.error · 历史仅进程内存 LRU + 日志 · PG 真挂 + 飞书永久错
# 并发时用户收不到任何告警(静默失败)。治本:每次投递落 PG alert_history(与节流解耦)·
# 连续 N 次失败再叠加 OS 文件标记(带外兜底 · PG+飞书同挂时唯一可见信号)。
_FAILURE_MARKER_THRESHOLD = 3  # 连续 N 次投递失败 → 写 OS 文件带外标记
_consecutive_failures = 0  # 进程内连续投递失败计数(_lock 保护)

# 批 4 P1-4 安全(2026-05-30 · security review):error_detail 落 PG/OS 文件前脱敏 ·
# 防飞书凭据片段(cli_/ou_ app_id/open_id · client.py 占位检测路径带 val[:30] · 或长 token)
# 进 alert_history(PG 明文)/ OS 标记文件(明文)durable 存储。日志层不动(已知敏感)。
_SECRET_RE = re.compile(r"cli_[A-Za-z0-9]{6,}|ou_[A-Za-z0-9]{6,}|[A-Za-z0-9]{32,}")


#: `error_detail` 落库上限(脱敏后)· 它是「一句异常」不是正文,500 字够定位
#: ⚠️ PLAN 1.9 / DEC-210:这个截断**原来长在 `_redact_secrets` 里** ⇒ 顺手把 `body` 也截到 500,
#:   而 `body` 自己的上限 `_BODY_MAX_CHARS=4000` 因此**从来没生效过**(:193 先过脱敏再切 4000,
#:   500 那刀更短,永远赢)。实测代价:18:20 运维日报存档被截,09-01 四条 job 崩溃
#:   「上没上过卡」在台账上不可核。⇒ 脱敏函数只做脱敏,截断由各自的调用点按各自的语义定。
_ERROR_DETAIL_MAX_CHARS = 500


def _redact_secrets(text: str | None) -> str | None:
    """脱敏 · 飞书凭据 / 长 token → [REDACTED] · 防进 alert_history / OS 标记.

    🔴 **只脱敏,不截断**(PLAN 1.9):截断是调用点的语义(`body` 4000 / `error_detail` 500),
    混在这里会让更短的那把刀静默盖掉更长的那个上限 —— 实测已发生过一次,见上方常量注释。
    """
    if not text:
        return text
    return _SECRET_RE.sub("[REDACTED]", text)


def _should_send(alert_key: str) -> bool:
    """节流检查 · 1 小时内同 key 只放行第一次(跨进程持久 · 见 _throttle_check)"""
    return _throttle_check(alert_key, _ALERT_THROTTLE_SEC)


def _state_dir() -> Path:
    """OS 带外标记目录 · 默认 <项目根>/.state · CHINA_INVEST_STATE_DIR 可覆盖(测试隔离)"""
    override = os.environ.get("CHINA_INVEST_STATE_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent.parent / ".state"


def _failure_marker_path() -> Path:
    return _state_dir() / "alert_delivery_failures.json"


# ⚠️ 2026-06-24 审计修复批 P2-2(D3-01/D5-01 治本)· 告警节流跨进程持久化
# 真因:旧节流只存进程内存 _last_alert_at · 但 self_healed/scheduler_dead 的调用方
# (ensure_scheduler_up.py / check_scheduler_alive.py)是 OS Task Scheduler 每 3min/1h 起的
# 独立短命进程 · 每 run 内存字典必空 → 1h 节流对 watchdog 告警完全失效(06-24 17min 推 3 张自愈卡)。
# 治本:节流时间戳落 .state/alert_throttle.json · 跨进程跨 run 生效。🔴 全程 fail-open:
# 读/写失败一律放行(宁多发不静默 · 红线9)· 内存仍作同进程快路径缓存。
def _throttle_marker_path() -> Path:
    return _state_dir() / "alert_throttle.json"


def _read_throttle_ts(alert_key: str) -> datetime | None:
    """读 .state 持久节流时间戳 · 任何错误返 None(fail-open · 不因判重 IO 错而静默告警)"""
    path = _throttle_marker_path()
    try:
        if not path.exists():
            return None
        loaded = json.loads(path.read_text(encoding="utf-8"))
        raw = loaded.get(alert_key) if isinstance(loaded, dict) else None
        return datetime.fromisoformat(raw) if isinstance(raw, str) else None
    except (OSError, ValueError, TypeError):
        return None


def _record_throttle_ts(alert_key: str, now: datetime) -> None:
    """写 .state 持久节流时间戳 + GC 过期项 · 失败只 debug 不冒泡(已放行 · fail-open)"""
    path = _throttle_marker_path()
    try:
        data: dict[str, str] = {}
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, ValueError):
                data = {}
        cutoff = now.timestamp() - _THROTTLE_GC_KEEP_SEC  # GC:丢超过最大窗口双倍的旧项
        pruned: dict[str, str] = {}
        for key, raw in data.items():
            try:
                if datetime.fromisoformat(raw).timestamp() >= cutoff:
                    pruned[key] = raw
            except (TypeError, ValueError):
                continue
        pruned[alert_key] = now.isoformat()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.parent / (path.name + ".tmp")
        tmp.write_text(json.dumps(pruned), encoding="utf-8")
        tmp.replace(path)  # 原子替换(同卷 · Windows os.replace 原子)
    except OSError as e:
        logger.debug(f"alert · 节流落盘失败(fail-open · 不影响告警)· {type(e).__name__}: {e}")


def _throttle_check(alert_key: str, window_sec: int) -> bool:
    """统一节流 · 进程内存快路径 + .state 跨进程持久(短命 watchdog 进程跨 run 生效)· fail-open"""
    now = datetime.now(UTC)
    with _lock:
        last_mem = _last_alert_at.get(alert_key)
        if last_mem is not None and (now - last_mem).total_seconds() < window_sec:
            return False
        last_file = _read_throttle_ts(alert_key)
        if last_file is not None and (now - last_file).total_seconds() < window_sec:
            _last_alert_at[alert_key] = last_file  # 同步进程内缓存
            return False
        _last_alert_at[alert_key] = now
    _record_throttle_ts(alert_key, now)  # 锁外落盘 · 失败 fail-open(已放行)
    return True


#: 正文落库上限 —— 够诊断即可,不做全文归档(alert_history 是台账不是日志)·
#: 🔴 2026-10-30 4000 → 12000:「🗺 今日作战面」卡常态 4.8k 字(14 天 6 张顶格),被截掉的正是尾部梯队 / 哨兵三槽 ——
#:    台账里那张卡少一段而读的人不知道(读方 = 执行官按卡号读正文〔`query_pushed_cards(ids=…)` · 10-30 前用临时 SQL〕· 运维日报 `last_body` · 审计);
#:    超限仍截,但标明原文字数
_BODY_MAX_CHARS = 12000


def clip_body(text: str, limit: int = _BODY_MAX_CHARS) -> str:
    """正文落库截断(纯函数):不超限原样;超限截到 limit 并在末尾标「…(截断 · 原文 N 字)」(标记计入 limit)."""
    if len(text) <= limit:
        return text
    mark = f"\n…(截断 · 原文 {len(text):,} 字)"
    if limit <= len(mark):  # 上限比标记还短(调用方自定的极小值)⇒ 硬截,保证不超限
        return text[: max(0, limit)]
    return text[: limit - len(mark)] + mark


# ══════════════════════════════════════════════════════════════════════════
# PLAN 8.4 / DEC-210(L6 F-06)· **演练闸**:演练期的落库只许打测试库
#
# ## 它治什么
#
# 2026-08-30 13:12,DEC-160 改判当天的一次**手工演练**把两行 `cowork_stuck`
# (正文「STUCK · 已 352min / 已 1312min」· 非 checkpoint 时刻 · 短正文)写进了
# **生产** `alert_history`。代价不是那两行本身,是它们把「近 14/30 天 cowork_stuck 行数」
# 这个 KPI 灌大,而**读 KPI 的人分不出哪两行是假的**。
#
# ## 🔴 为什么闸装在这里,而不是只装在 pytest 侧
#
# 本轮先把守卫做在 `tests/conftest.py` —— 它**只在 pytest 进程内生效**,
# 而 08-30 那次是手工演练(REPL / 一次性脚本),根本不经过 pytest。
# 一道拦不到真实犯案现场的守卫,和没有守卫长得一模一样(铁律 38⑤)。
# ⇒ 判据下沉到落库本体,由**显式 opt-in 的环境变量**触发:
#   · `CHINA_INVEST_DRILL=1`(演练纪律:演练前先置位)∧ 目标库 = 生产 ⇒ **raise**;
#   · 未置位 = 生产运行时**行为零变化**(零号铁律:防呆不改变正常生产行为)。
# 判据本体 `assert_alert_history_target_is_test_db` 与 pytest 侧**共用这一处**
# (`tests/conftest` 改成调它),不留第二份真相。
# ══════════════════════════════════════════════════════════════════════════

#: 演练开关(显式 opt-in · 未置位则本闸完全 inert)
DRILL_ENV = "CHINA_INVEST_DRILL"


def assert_alert_history_target_is_test_db(alert_key: str = "", *, why: str = "演练") -> None:
    """目标库 = 生产 ⇒ 硬 raise(判据本体 · 演练闸与 pytest 守卫共用一处真相)."""
    from src.db import db_safety as _dbs
    from src.db.db_safety import PROD_DB_NAME

    # 新旧混跑:进程里已载入的旧 `db_safety` 没有统一读口 ⇒ 按「目标是生产」处理(演练闸往拒的方向错 · fail-safe)
    _reader = getattr(_dbs, "db_name_from_env", None)
    target = _reader() if _reader else PROD_DB_NAME
    if target != PROD_DB_NAME:
        return
    raise RuntimeError(
        f"[PLAN 8.4 {why}闸] 拒绝把 alert_history 行(alert_key={alert_key!r})写进**生产库** "
        f"{PROD_DB_NAME!r}。请设 CHINA_INVEST_DB_NAME 指向测试库(china_invest_test · 工作树为 china_invest_test_<8 位十六进制>)"
        f"(并让 .state 走 CHINA_INVEST_STATE_DIR)。\n"
        f"  根因:2026-08-30 手工演练两行「STUCK · 已 352min / 已 1312min」落进生产台账,"
        f"把 cowork_stuck 的 KPI 灌大,而读 KPI 的人分不出哪两行是假的(L6 F-06)。"
    )


def _guard_drill_write(alert_key: str) -> None:
    """演练闸:`CHINA_INVEST_DRILL=1` 时落库只许打测试库 · 未置位则**完全 inert**."""
    from src.db.db_safety import _truthy  # 「什么算置位」的单一真相(别在这里再定义一套)

    if _truthy(os.environ.get(DRILL_ENV)):
        assert_alert_history_target_is_test_db(alert_key)


def _write_alert_history_row(
    payload: CardPayload,
    alert_key: str,
    delivery_status: str,
    error_detail: str | None,
    falsify_condition: dict[str, Any] | None = None,
) -> None:
    """落 PG alert_history 一行 · 失败抛(raises)· 真测/集成直调本函数验证真写入

    批 4 P1-4(2026-05-30)· 与节流(进程内存 LRU)解耦 · durable 投递审计。

    ⚠️ 0131(2026-08-15)· **加存 `body`**:此前只存 title,而任务名/明细全在 `info_lines` 里
    ⇒ 台账记了 1072 条告警却答不出「报的是什么」(实测:查 cowork_stuck 报的是哪个任务,
    台账与日志两条路都断,最后靠手动重跑扫描函数才查出来)。正文照样走 `_redact_secrets` 脱敏。

    🔴 PLAN 8.4 · 第一行是**演练闸**(`CHINA_INVEST_DRILL=1` 时禁打生产库)· 未置位零影响。
    """
    _guard_drill_write(alert_key)
    from src.db.pool import db_session

    joined = "\n".join(str(x) for x in payload.info_lines)
    body = clip_body(_redact_secrets(joined) or "")
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO alert_history
                (alert_key, title, template, urgency, priority, delivery_status, error_detail,
                 body, falsify_condition)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                alert_key,
                str(payload.title),
                str(payload.template),
                str(payload.urgency),
                # 0160(§2.A 语义解耦):urgency 管颜色 · priority 管标题前缀,两维都进台账,
                # 否则解耦后台账读数与卡面相反(下轮审计会得出反向结论)
                str(payload.priority),
                delivery_status,
                error_detail,
                body,
                json.dumps(falsify_condition, ensure_ascii=False) if falsify_condition else None,
            ),
        )


def _persist_alert_attempt(
    payload: CardPayload,
    alert_key: str,
    delivery_status: str,
    error_detail: str | None,
    falsify_condition: dict[str, Any] | None = None,
) -> None:
    """防御封装 · 落 PG alert_history · 任何异常(含 PG 真挂)只 log 不冒泡

    告警的告警不允许冒泡(死循环)· PG 写不进时由 _track_delivery_outcome 的 OS 文件兜底。

    🔴 PLAN 8.4 · 演练闸**必须跑在 try 之外**:下面那个 `except Exception` 会把闸的红
    吞成一行 log ⇒ 演练照样写进生产台账,而屏幕上只多一行「落库失败」。
    一道被自己的兜底吞掉的守卫,和没有守卫长得一模一样(铁律 38⑤)。
    未置位 `CHINA_INVEST_DRILL` 时本行完全 inert(生产行为零变化)。
    """
    _guard_drill_write(alert_key)
    try:
        _write_alert_history_row(
            payload, alert_key, delivery_status, error_detail, falsify_condition
        )
    except Exception as e:  # noqa: BLE001 · PG 挂时不冒泡 · 走 OS 文件带外兜底
        # 🔴 DEC-287 G-1:三档路由的两个新结局词(`routed_panel` / `routed_file`)要 0301 放宽 CHECK ——
        #    代码先部署、迁移没跑 ⇒ 写入被约束拒 ⇒ 这一行丢 ⇒ 作战台事件流唤不醒执行官(0293 同型事故)。
        #    ⇒ 回落成 `digest_only`(语义最近:没推飞书)再写一次,结局词塞进 error_detail,行不丢。
        from src.feishu.tiers import ROUTED_STATUSES

        err: Exception = e
        if delivery_status in ROUTED_STATUSES:
            try:
                _write_alert_history_row(
                    payload,
                    alert_key,
                    "digest_only",
                    (
                        f"{delivery_status}(CHECK 未放宽 · 0301 未迁 · 回落 digest_only)· "
                        f"{error_detail or ''}"
                    )[:_ERROR_DETAIL_MAX_CHARS],
                    falsify_condition,
                )
                return
            except Exception as e2:  # noqa: BLE001
                err = e2
        logger.error(
            f"alert · alert_history 落库失败 alert_key={alert_key} "
            f"status={delivery_status} err={type(err).__name__}: {err}"
        )


def _track_delivery_outcome(alert_key: str, delivery_status: str, error_detail: str | None) -> None:
    """连续失败带外兜底 · send 成功清零 · 连续 N 次失败写 OS 文件标记

    红线 9 兜底:PG + 飞书同时挂时 · alert_history 也写不进 · OS 文件是唯一可见信号。
    """
    global _consecutive_failures
    with _lock:
        if delivery_status == "sent":
            _consecutive_failures = 0
            return
        _consecutive_failures += 1
        count = _consecutive_failures
    if count < _FAILURE_MARKER_THRESHOLD:
        return
    # 带外兜底:写 OS 文件标记(本身防御 · 不冒泡)
    try:
        marker = _failure_marker_path()
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps(
                {
                    "consecutive_failures": count,
                    "last_alert_key": alert_key,
                    "last_status": delivery_status,
                    "last_error": error_detail,
                    "last_at": datetime.now(UTC).isoformat(),
                    "note": "告警连续投递失败 · 飞书+PG 可能同时挂 · 人工排查 logs/feishu-*.log",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        logger.error(f"alert · 连续 {count} 次投递失败 · 已写 OS 带外标记 {marker} · 红线 9 兜底")
    except Exception as e:  # noqa: BLE001 · 带外兜底本身失败也不冒泡
        logger.error(f"alert · OS 带外标记写失败 err={type(e).__name__}: {e}")


# ════════════════════════════════════════════════════════════════
# §2.B(PLAN-2026-08-20 · 2026-08-21 用户拍板 R4)· digest_only 通用分流层
#
# 治什么:14 天 urgent 卡 220 张而真执行卡只有 1 张(信噪比 1:139)。运维族告警
# 逐条即时推,把「红卡」贬值成背景噪声 —— 真到价执行卡混在里面无从分辨。
#
# 怎么治(DEC-171 决议 7「合并同类运维告警为日度汇总卡 + P0 即时推 = 载体收敛非静默」):
# - `_DIGEST_ONLY_PREFIXES` 名单内的 key:不即时推,落 alert_history(delivery_status=
#   'digest_only')· 18:20 运维日报逐条列出「报了几次 + 最后一条正文」—— **零静默**
#   (红线 9:每条都可见,变的是载体不是数量;v7.1 铁律 3 禁的是数量截断,这里没有)。
# - 名单外的 key:同 (alert_key, 北京当日) 第 2 次起转 digest(通用降频兜底)。
# - `_NEVER_DIGEST_PREFIXES`:执行链 + 真 P0 + 日报本体 + 自治收敛者 —— 永不分流。
# - 🔴 全程 fail-open:分流判定任何失败 → 照推(宁多勿漏 · PLAN §6 失败模式 #9)。
# ════════════════════════════════════════════════════════════════

#: 永不分流(即时推)· 前缀匹配。三类:
#  ① 执行链(漏推=事故 · 每交易日各一张,降频无意义):trigger_exec 族 / 卡二 / 卡三 /
#     fired 无终态提醒(DEC-171「决议必达终态」疫苗)/ 做T 止损退潮(执行侧)
#  ② 真 P0(基础设施断 = 全链停摆):pg / mcp / data_source / scheduler_dead
#  ③ 自治收敛者(函数内已有语义更准的去重/分流逻辑,通用层再叠会误吞「新事件即时推」):
#     orphan_output(failed 即推其余 digest)/ anomaly_intraday(§2.C 事件级去重)/
#     guard_unprotected(状态变化门)/ ops_digest(digest 的载体自己不能进 digest)
#     🔴 DEC-218 D4(2026-09-04):`cowork_stuck` / `funnel_pipeline_broken` / `cowork_session_death` /
#     `cowork_makeup_checklist` 四张卡随六看门收一**整体退役**;夜链死活只剩 `night_chain_status`
#     一天一张(08:50)+ 18:20 日报段,首推即时、通用同日降频对它天然不生效,不必进本表。
_NEVER_DIGEST_PREFIXES: tuple[str, ...] = (
    "trigger_exec",  # 含 trigger_exec / trigger_exec_review
    "trigger_card2",
    "trigger_card3",
    "trigger_stale_fired",
    # ⚠️ PLAN 1.8 第三小项由 1.9 承接(2026-09-03 · 两条分支不同时动这两张表)·
    #   `trigger_merge` 从 `_DIGEST_ONLY_PREFIXES` 挪到这里 = **归第 ① 组执行链**。
    #   它每响一次的含义是「同一只票同价并存两条活腿、其中一条是照做卡」—— 那是执行链风险,
    #   不是运维噪声;进日报等于压到次日 18:20 才可见,而风险发生在当天盘中。
    #   1.8 写入侧(同价庭腿跳过物化)上线后它会变罕见 ⇒ 即时推的噪声成本同步降到近 0。
    #   与 DEC-171 决议 7 不冲突:那条收敛的是**重复的运维告警**,不是执行链事件。
    #   ⚠️ 路由只认 alert_key 前缀(`_safe_send` 只有 force_digest 没有 force_immediate)
    #   ⇒ 调用侧改不动这件事,只能在这张表上改。
    "trigger_merge",
    # 🔴 DEC-283(2026-10-11 · 合入前复核 P1-3):执行官卡族 = 执行链 —— 同一到价先「等」再「买」是两张同键卡,
    #   第二张被通用降频吞进日报 = 用户手机收不到买入指令(`desk_verdict:{arrival_id}` · `desk_directive:{decision_id}`)
    "desk_verdict",
    "desk_directive",
    # 🪦 W7b B7:`desk_offlist`(夜里名单外拍板码卡 · DEC-289 P8 退役)早没有拼卡处 ⇒ 摘掉
    "desk_gear",
    # 🔴 2026-11-12 全面审计(走查二 · 中 4):到价腿 90 秒执行官没裁 ⇒ `arrival_router.push_timeouts` 推的「执行官未裁」卡 = 执行链 ——
    #   卖出腿 P0 `desk_unruled_sell:<arrival_id>`(原先只靠键里带 arrival_id 每次唯一躲过通用降频,键一改成按票按天就被吞进日报);
    #   看窗到期沿用原执行卡键:`trigger_exec*`(上一行已在)· 用例钉住两种键永不分流
    #   🪦 W7b B7:「到过未触发」`trigger_touch:<码>:<型>:<价>` 随夜里买入腿退场(W5j 删了拼卡处)⇒ 摘掉
    "desk_unruled_sell",
    # 🔴 2026-11-12(钱的路径 cc19113d7 · walk-3 F5):成交记账时现金流水写失败的 P0 卡(`record_decision._cash_ledger_alarm` ·
    #   键 `cash_ledger_fail:<decision_id>`)= 账本对不上 —— 进日报就是次日 18:20 才知道,后续买单的现金上限已读到虚高的钱
    "cash_ledger_fail",
    # 🔴 2026-11-16 R1:市场亏钱闸锁上 / 放开(`loss_gate_lock:{YYYYMMDDHHMM}` · `loss_gate_release:{YYYYMMDDHHMM}` · 一次一张 ·
    #   同一天可多次锁放 · 改的是今天能不能新开仓与加仓)· 取代 DEC-303 M2 / M3 的 `ice_release` / `quick_gate_release` 两族(不再产新卡)
    "loss_gate_lock",
    "loss_gate_release",
    # DEC-320 F + 2026-11-06:停手线回到线内 / 再次触及(键带 HHMM · 改的是今天能不能新开仓 · 11-06 11:10 放开卡被同键降频吞)
    "floor_release",
    "floor_recross",
    "intraday_ebb",
    "pg_unreachable",
    "mcp:",
    "data_source:",
    "scheduler_dead",
    # 🪦 W7b B7:`plan_vetoed:<code>`(「预案自动撤销」卡 · 存活核否决买单)随夜里不再出买单退场 —— W5j 删了拼卡处 ⇒ 摘掉
    "orphan_output",
    "anomaly_intraday",
    "guard_unprotected",
    "ops_digest",
    # DEC-287 G-1 ① / D.11(2026-10-14):P0 即时手机卡 —— 日报改「只进文件」后真要人立刻动的几类(模块自带同日去重)
    "p0_now",
)

#: 直接进日报(不即时推)· PLAN §2.B 权威表「digest_only」行 + DEC-171 决议 7 运维族。
#  job_soft_fail 特例:连续 3 日同 operation → 升 normal 即时(_soft_fail_escalated)。
_DIGEST_ONLY_PREFIXES: tuple[str, ...] = (
    "orphan_triggers",
    # `trigger_merge` 已于 PLAN 1.8/1.9(2026-09-03)移入 `_NEVER_DIGEST_PREFIXES`(执行链组)·
    # 别再加回来:两张表都命中时 NEVER 先判,加回来只会留下一条互相矛盾的死登记。
    "trigger_reminder",
    "output_naming_anomaly",
    "skills_transcript_audit",  # 含 _blind
    "instructions_drift",
    "postflight_final_fail",
    "daily_fetch_health",
    "job_soft_fail",
    # 🔴 PLAN 1.9 / DEC-210(拍板 2026-09-02)· `job_fail:<op>` = **硬崩溃**(job 抛异常)。
    #   在此之前 `registry.wrapped` 的 except 分支只 log + raise ⇒ `alert_history` 14 天
    #   **0 条 job_fail 行**,而同期真有四个 job 各崩过(t_plan_job / signal_rd_monthly /
    #   (⚠️ `signal_rd_monthly` 已随 DEC-170 信号研发链整条退役 · 2026-09-03 —— 这里留的是**当时的事故证据**,别去找那个 job)
    #   unexecuted_exec_reminder / winrate_strata)。荒谬处在于:**软失败反而有卡 + 3 日升级,
    #   硬崩溃一声不吭** —— 越严重越安静。
    #   进 digest 而不是即时推,是因为硬崩溃常成串(一个 job 每天同一时刻崩)⇒ 首日进
    #   18:20 日报,**3 日窗内出现 ≥2 个不同自然日就升即时**(与 job_soft_fail 同一套判据):
    #   偶发不吵,连着崩必须响。红线 9 不静默:digest 是换载体,不是截断。
    "job_fail",
    "direction_health",
    "exec_demoted_direction",
    "exec_cap_demoted",
    "exec_demoted_phase",
)


#: 🧰 运维日报里**只记投递账、不重印正文**的业务卡族(2026-09-23 · 日报 HTML 化)· 前缀匹配。
#
#  治什么:18:20 日报的【告警】段此前把 24h 内**每一张**推过的卡都当告警逐条列(键 + 最后正文两行),
#  09-23 实测 112 行台账 / 104 个键,其中 ~90 张是盘中涨停池 / 放量 / 异动 / 扳机 / Cowork 终稿这类
#  **已经作为独立卡送达过**的业务卡 ⇒ 日报 535 行分 11 张卡,四分之三是重印,真运维信号淹在里面。
#
#  规则(`src/fetch/ops_digest_html.classify_alert_key` 按这个顺序判):
#    ① `ops_digest` 前缀 = 日报自身(只印一行「上一份 N 张 · 投递态」);
#    ② `_DIGEST_ONLY_PREFIXES` 命中 = 运维族 · **它们没有独立卡,日报是唯一出口 ⇒ 必须全文印**;
#    ③ 本表命中 = 业务卡族 · 每张都已独立送达 ⇒ 日报只记「几张 · 送达态 · 首末时刻 · 最后一张标题」,
#       HTML 附件里逐张列标题与投递态(一键可达 · DEC-171 决议 12);
#    ④ 都不命中 = **默认按运维族全文印**(观测层默认朝多报偏 · 新告警键不会因为没登记而被摘要掉)。
#  ⚠️ 不是数量截断(v7.1 铁律 3):业务卡本体当天已推,日报少的是**重复**;投递失败的那张照样拉红。
_BUSINESS_CARD_PREFIXES: tuple[str, ...] = (
    "desk_",  # 🎯 执行官指令 / 到价裁定 / 改档(DEC-283 · 每张当天已独立送达)
    "auto_sell_withdrew",  # 🎯 机器代卖撤了挂单让路 · 余量没有挂单(叫醒执行官的事件 · 2026-11-12 · 业务卡不是运维告警)
    "limit_watch",  # 🔥 盘中涨停池(DEC-233 事实卡 · 每 5 分钟一张)
    "volume_surge",  # 📈 盘中放量候选
    "anomaly_intraday",  # 持仓+候选异动(§2.C 事件级去重)
    "board_refresh",  # 行动面状态刷新
    "trigger_advisory",  # 📍 研究锚位到价(观察腿)
    "trigger_exec",  # ⚡ 执行卡(含 trigger_exec_review)
    "trigger_card2",  # 🔔 竞价扳机 09:26
    "trigger_card3",  # 🔔 尾盘扳机 14:48
    "trigger_stale_fired",
    "trigger_merge",  # 🔗 同码同向多武装方(执行链)
    "trigger_freeze",  # 🧊 利空公告冻结
    "unexec_exec_reminder",  # ⏰ 尾盘窗前未回报执行
    "rearm_court_escalate",  # ⚖️ 复位 3 次仍未成交
    "intraday_ebb",  # 🌊 退潮止盈
    "opportunity_audit",  # 📡 机会捕获对账(独立卡 · 日报另有对账段)
    "ipo_calendar_daily",  # 📅 今日可申购新股
    "shadow_t",  # 🧪 影子做T
    "execution_voided",  # ↩️ 成交冲正确认
    "card:",  # Cowork 任务终稿 / 分段卡(A/C/F …)· 推送器发的
    # 🔴 DEC-287 L11(2026-10-13 · L11 §0 第 6 条):漏登的五族 —— 10-13「运维告警 24h · 23 类」里 18 类是它们
    "intraday_fact",  # 🧭 盘中事实卡(30 天 219 张 · 全系统最大族)
    "holder_transfer",  # 🏛 持仓实控人 / 控股股东转让结果阶段(审计 D-4 · 2026-10-18)
    "trigger_reminder",  # 久未触发腿提醒(digest_only · 投资读数不是运维告警)
    "exec_cap_demoted",  # executable 上限降级(digest_only · 同上)
    # DEC-287 L-5 三张新卡(手机档 · W7b 换对象 · 键沿用)
    "battle_face",  # 🗺 晨间底图卡
    "mainline_headline",  # 🧭 研判场线卡首屏
    "close_page",  # 📕 收盘一页
    "council_headline",  # ⚖️ 庭结论(D.12 M6 · 庭终稿十秒摘要 + 环境档 · 持仓剧本 · 恐慌半仓)
    # 2026-10-14 · W2-1 交回:投研对话推的起底 / 观察卡(`research_dialogue:<码>:<日>` · 10-09 真样本)
    #   漏登 ⇒ 被当运维族进日报「运维告警」段 + 进【自检上次真响】分母(它的沉默说的是没人开投研对话,不是检查器死)
    "research_dialogue",
)


#: 走「3 日窗 ≥2 个不同自然日 ⇒ 升即时」的 job 失败前缀(软失败 + PLAN 1.9 加的硬崩溃)
_ESCALATING_JOB_FAIL_PREFIXES: tuple[str, ...] = ("job_soft_fail", "job_fail")


def _soft_fail_escalated(alert_key: str) -> bool:
    """job 失败升级判据:滚动 3 天窗内同 operation 已出现 ≥2 个**不同自然日**的台账行
    → 不再是偶发,升即时推。查询失败按未升级(留在 digest · 信息不丢)。

    ⚠️ 名字带 soft 是历史(2026-06-05 立时只有软失败);PLAN 1.9 起 `job_fail:<op>`
    共用同一套判据 —— 前缀集见 `_ESCALATING_JOB_FAIL_PREFIXES`。

    ⚠️ 刻意的近似(2026-08-21 复核确认 · 偏差方向 = 提早升级 · 与红线 9 宁多勿漏同向):
    ① 窗内行含**当日早前行** ⇒ 同 operation 一日多 fire 时第 2 个自然日即可升级;
    ② 「不同自然日」不要求**连续**(隔一日复发同样计入)—— 间歇性复发本就该升级。
    """
    try:
        from src.db.pool import db_session

        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(DISTINCT (created_at AT TIME ZONE 'Asia/Shanghai')::date) AS d "
                "FROM alert_history WHERE alert_key = %s "
                "  AND created_at > now() - interval '3 days'",
                (alert_key,),
            )
            row = cur.fetchone()
            if row is None:
                return False
            d = int(row.get("d") or 0) if isinstance(row, dict) else int(row[0] or 0)
        return d >= 2
    except Exception as e:  # noqa: BLE001 · 判定失败留在 digest(信息在日报,不丢)
        logger.debug(f"alert · soft_fail 升级判定失败(留 digest)· {type(e).__name__}: {e}")
        return False


INTRADAY_CRITICAL_JOB_OPS: frozenset[str] = frozenset(
    {
        "intraday_readings_job",
        "intraday_readings_open",  # DEC-303 S2 · 09:31 / 09:33 开盘两轮(同一写方)
        "trigger_scan",
        "trigger_scan_exec_1min",
        "trigger_scan_auction",
        "auction_trigger",
        "close_trigger",
        "intraday_readiness",
        "endgame_readiness",
        "intraday_fact_card",
        "intraday_limit_watch",
    }
)
#: 交易时段(北京)· 只在交易日这段内即时推
_INTRADAY_PUSH_WINDOW = (dtime(9, 15), dtime(15, 0))


def intraday_critical_crash(alert_key: str, now: datetime | None = None) -> bool:
    """`job_fail:<op>` ∧ op ∈ 盘中关键集 ∧ 交易日 09:15~15:00 ⇒ True(纯判定 · 日历读不到按交易日算 = 宁多勿漏)."""
    if not alert_key.startswith("job_fail:"):
        return False
    if alert_key.split(":", 1)[1] not in INTRADAY_CRITICAL_JOB_OPS:
        return False
    from src.core.time_utils import now_cn

    n = now or now_cn()
    if not (_INTRADAY_PUSH_WINDOW[0] <= n.time() <= _INTRADAY_PUSH_WINDOW[1]):
        return False
    try:
        from src.calendar import trade_calendar as _tc

        if not _tc._CALENDAR_IN_MEMORY:
            _tc.load_calendar_into_memory([n.year])
        return bool(_tc.is_trading_day(n.date()))
    except Exception:  # noqa: BLE001 · 判不出交易日 ⇒ 按交易日(红线 9 宁多勿漏)
        return True


def _digest_route(alert_key: str) -> bool:
    """§2.B 分流判定 · True = 收敛进日报(digest_only)· False = 照推 · 🔴 fail-open."""
    if any(alert_key.startswith(p) for p in _NEVER_DIGEST_PREFIXES):
        return False
    if intraday_critical_crash(alert_key):
        # 当日首次即时推,同日再崩走下面的通用降频(进日报)
        return _already_logged_today(alert_key)
    if any(alert_key.startswith(p) for p in _DIGEST_ONLY_PREFIXES):
        # job 失败特例:3 日窗内 ≥2 个不同自然日同 operation → 升即时(卡面 urgency 由函数侧定)
        # ⚠️ PLAN 1.9:两个前缀都要在这里 —— 只写 job_soft_fail 会让**硬崩溃永远升不了级**,
        #    那正好把「越严重越安静」从「零告警」换成「永远只在日报里」,病没治。
        return not (
            alert_key.startswith(_ESCALATING_JOB_FAIL_PREFIXES) and _soft_fail_escalated(alert_key)
        )
    # 通用降频:同 (alert_key, 北京当日) 已有台账行(任何投递态)→ 本次转 digest。
    return _already_logged_today(alert_key)


def _already_logged_today(alert_key: str) -> bool:
    """同 (alert_key, 北京当日) 已有台账行(任何投递态)⇒ True · 判定走 alert_history(落库态 · 重启安全)
    · 查询失败 fail-open 返 False(照推 · 失败模式 #9)."""
    try:
        from src.db.pool import db_session

        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM alert_history WHERE alert_key = %s "
                "  AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = "
                "      (now() AT TIME ZONE 'Asia/Shanghai')::date LIMIT 1",
                (alert_key,),
            )
            return cur.fetchone() is not None
    except Exception as e:  # noqa: BLE001 · fail-open:判不出 = 照推(宁多勿漏 · 红线 9)
        logger.debug(f"alert · 通用降频判定失败(fail-open 照推)· {type(e).__name__}: {e}")
        return False


def _safe_send(
    payload: CardPayload,
    alert_key: str,
    falsify_condition: dict[str, Any] | None = None,
    *,
    force_digest: bool = False,
) -> str:
    """统一兜底 · send_card 任何异常都 catch · 记日志不冒泡

    批 4 P1-4 治本(2026-05-30 · 红线 9):告警投递不再只 logger.error ·
    - 每次投递(成功/失败都落)→ PG alert_history(与节流进程内存解耦 · durable 审计)
    - 连续 N 次失败 → OS 文件带外标记(PG+飞书同时挂时唯一可见信号)
    - 2026-08-20(AUDIT B1/B5):返回 delivery_status('sent'/'failed_*'),供卡二/卡三
      这类「执行链关键卡」把推送失败标进 job 返回值(`*_failed=True` → registry 软失败告警)。
      既有调用方全部忽略返回值 · 向后兼容。
    - 2026-08-21(§2.B):入口过 `_digest_route` 通用分流 —— 命中则不推卡、落
      `digest_only` 台账行(18:20 日报承载 · 载体收敛非静默),返回 'digest_only'。
    """
    if force_digest or _digest_route(alert_key):
        _persist_alert_attempt(payload, alert_key, "digest_only", None, falsify_condition)
        logger.info(f"alert · §2.B 分流 digest_only · alert_key={alert_key} · 18:20 日报列出")
        return "digest_only"
    delivery_status = "sent"
    error_detail: str | None = None
    try:
        # ISSUE #262:本函数下面自己写 alert_history(行更全 —— 带 falsify_condition
        # 与 digest 分流)⇒ 告诉 dispatch 别再写一行,否则同一次投递两条台账。
        # 🔴 W1-3(2026-09-11 · N1):`send_card` 现在返回结局串 —— 瞬时错 / 熔断入队**不是 sent**,
        #    台账先落 `queued_*`,终态由 `feishu_retry` 四个出口按 `alert_key` 回写
        #    (`queue_alert_key` 就是为了让 daemon 找得到这一行)。09-11 14:01 两张 P0 卡的病根。
        _outcome = send_card(
            payload, history_alert_key=CALLER_WRITES_HISTORY, queue_alert_key=alert_key
        )
        if _outcome in ("queued_transient", "queued_breaker_open"):
            delivery_status = _outcome
            error_detail = f"{_outcome} · 入队待 feishu_retry 重试(终态由 daemon 回写本行)"
        elif _outcome in _ROUTED_STATUSES:
            # DEC-287 G-1 三档路由:面板 / 文件档不推飞书 · 台账照落(换载体不砍数量)
            from src.feishu.tiers import explain as _tier_explain

            delivery_status = _outcome
            error_detail = f"tier · {_tier_explain(alert_key, payload.title)}"
    except FeishuPushFailedError as e:
        delivery_status = "failed_permanent"
        error_detail = f"FeishuPushFailedError: {e.root_cause}"
        logger.error(f"alert · send_card 永久错 alert_key={alert_key} root_cause={e.root_cause}")
    except Exception as e:  # noqa: BLE001 · 告警失败不允许冒泡到调用方业务
        delivery_status = "failed_unexpected"
        error_detail = f"{type(e).__name__}: {e}"
        logger.error(f"alert · send_card 意外错 alert_key={alert_key} err={type(e).__name__}: {e}")

    # 批 4 P1-4:落 durable 存储前脱敏 error_detail(防凭据片段进 PG/OS 文件 · security review)
    # PLAN 1.9:截断在这里显式做(脱敏函数不再兼职截断 · 见 `_ERROR_DETAIL_MAX_CHARS` 注释)
    _redacted = _redact_secrets(error_detail)
    error_detail = _redacted[:_ERROR_DETAIL_MAX_CHARS] if _redacted else _redacted
    # 批 4 P1-4:落 PG alert_history(send 成功/失败都落)+ 连续失败带外兜底(均防御 · 不冒泡)
    _persist_alert_attempt(payload, alert_key, delivery_status, error_detail, falsify_condition)
    # W1-3:入队不算连续失败(带外 OS 标记的语义不变 —— 它答的是「飞书 + PG 同时挂」,daemon 还在接力)
    _track_delivery_outcome(
        alert_key,
        "sent"
        if delivery_status.startswith("queued_") or delivery_status in _ROUTED_STATUSES
        else delivery_status,
        error_detail,
    )
    # 0131 阶段 0 C(2026-08-15)· 带自证伪条件的告警注册进 0130 回路 ⇒ 到期机械判真假,
    # 假阳性率从「拍脑袋」变成「有分母的数」。**best-effort**:遥测写失败不得影响告警本身。
    return delivery_status


def send_card_with_history(payload: CardPayload, alert_key: str) -> str:
    """公开入口:发送卡片并落 alert_history 台账 · 返 delivery_status(2026-08-20 · AUDIT B1)

    给不走告警语义、但属于**执行链关键卡**的推送用(卡二 09:26 / 卡三 14:48):
    此前它们走 dispatch.send_card 裸发 ⇒ 全系统唯一两张查不到投递台账的卡,
    90 天日志过期后彻底无从追溯「到底推没推」。⚠️ 不做节流(_should_send)——
    扳机卡每交易日各一张,节流没有意义,漏推才是事故。
    """
    return _safe_send(payload, alert_key)


def alert_data_source_all_failed(
    operation: str,
    last_error: str,
    chain: tuple[str, ...] | list[str] | None = None,
) -> None:
    """akshare 多后端全挂 · 告警 —— ⚠️ **它不挡任何决策**

    唯一调用方 = `intel_jobs._safe_akshare_call`(连续 `silent_threshold` 次整轮全挂才发)。
    DEC-230(2026-09-17)起 fallback 链路由与 `source_state` 状态位整体删除 ⇒ 卡面不再有「整体状态位」那一行。

    🔴 **卡面曾印两句系统做不到的话**(2026-09-09 用户追问(略)挖出):
    **① 「降级监控持仓 · 不接受新决策」= 纯文案,没有对应的闸** —— 裁决庭 / 研判场 / 扳机 /
    `record_decision` / `trigger_scan` 零处读它。**而卡面文字本身会进 LLM 的上下文**,一句「不接受新决策」
    可能让读到它的分析侧自我设限,那才是它真实的危害面(DEC-104 治过同款病,只治了一个调用点)。
    **② 「L2 (18:45) + L3 (次晨 6:45) 已自动 backfill 兜底」对多数链是假的** —— L2 覆盖面 =
    `intel_jobs._get_retry_callable` 的 mapping,不在里面的 task 没有任何 retry / backfill。
    **一个假的安心比没有安心更坏**:它让人不去补那份真的缺了的数据。
    ⇒ 改为**按真相源现算**,没兜底的链如实印「本链无 backfill,今天缺的不会自愈」;
    不硬写「哪些链有兜底」的清单(会和 `_get_retry_callable` 各自演化 · 铁律 40.3 #1 / 46.2 ①ⓓ)。

    ⚠️ 2026-05-07 修订:chain 参数动态显示真 chain(单链就说「单链耗尽」,不误报「三家全挂」);
    删掉全仓 0 实现的 `/source-status` 死命令。
    ⚠️ 2026-05-18 修订:grep 文案改 operation-driven —— 日志 literal 各路径不同
    (`intel_jobs`:`all backends failed` · `lhb_writer`:`SILENT GAP DETECTED`),按 operation 名 grep 全涵盖。
    """
    alert_key = f"data_source:{operation}"
    if not _should_send(alert_key):
        return

    # 真 chain 显示(动态 · 不再硬编码三家)
    chain_str = " → ".join(chain) if chain else "未知 chain"
    chain_count = len(chain) if chain else 0
    chain_desc = (
        f"{chain_count} 家全挂" if chain_count > 1 else f"单链(仅 {chain[0] if chain else '?'})耗尽"
    )

    # ── L2/L3 兜底承诺:**按真相源现算,不硬写清单**(铁律 40.3 #1 / 46.2 ①ⓓ)──
    # L2(18:45 auto_backfill_eod)只重跑 `_get_retry_callable` mapping 里的 task_id;
    # 不在里面的 operation 一次都不会被重跑 —— 而卡面此前对**所有**链无条件印「已兜底」。
    # 🔑 operation 名与 task_id 可能差一个 `_eod` 后缀 ⇒ 两种形态都问一遍,别因命名差异误判成「有兜底」。
    try:
        from src.fetch.intel_jobs import _get_retry_callable

        has_backfill = any(
            _get_retry_callable(k) is not None for k in (operation, f"{operation}_eod")
        )
    except Exception:  # noqa: BLE001 — 问不到就**不许**印兜底承诺(fail-safe 偏向不承诺)
        has_backfill = False
    backfill_line = (
        "🛡️ L2 18:45 / L3 次晨 6:45 会自动重跑本 task · 数据可望补回"
        if has_backfill
        else "⚠️ **本链无 L2/L3 backfill**(不在 `_get_retry_callable` 覆盖面)· "
        "今天缺的这段**不会自愈**,要补得人工跑"
    )

    # 2026-07-19 TZ3-2 · 日志文件名指引用【机器本地日期】(与 loguru sink {time:YYYYMMDD} 同钟 ·
    # 原 UTC 日期在机器本地 00:00-10:00(UTC+10 · 北京 22:00-08:00)窗指向前一天日志文件 · 指引失准)。
    # ⚠️ 只改指引文本拼接的日期来源 · 不动 sink(18 MCP 进程共写 · DEC-162 P2-6 否决改 sink 变体)。
    today_yyyymmdd = datetime.now().strftime("%Y%m%d")
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title=f"数据源全挂 · {operation}",
        info_lines=[
            f"链耗尽 · chain=[{chain_str}] · {chain_desc}",
            f"operation: {operation}",
            f"last_error: {last_error[:200]}",
            backfill_line,
        ],
        guidance=[
            f"看 `logs/fetch-{today_yyyymmdd}.log` 搜 operation 名 '{operation}' 找 root_cause "
            "(intel_jobs 日志句为 'all backends failed' · grep operation 名即可)",
            "如 ConnectionError / RemoteDisconnected · 多为东方财富后端反爬限流(L-A6-01)· "
            "_safe_akshare_call 已 retry 2 次(共 3 次尝试)· em 反爬窗口 5-10 min 通常自愈",
            "如 token 过期 · 跑 `uv run python scripts/setup_secrets.py --key tushare_token` 复核",
            (
                "**盘中间歇挂不必慌**:L2 18:45 EOD 自动 retry · L3 次晨 6:45 兑底之兑底"
                if has_backfill
                else "⚠️ **本链不在 L2/L3 覆盖面** —— 别按「过一会儿自己好」处理:"
                "先按上面 grep 找 root_cause,补数要人工跑对应 job"
            ),
        ],
        project_action_block=(
            "⚡ **直接执行命令**(系统级告警 · 不进 Project · 修复后告警自动解除)\n\n"
            "```\n"
            "# 看真 root_cause(按 operation 名 grep)\n"
            f"grep '{operation}' logs/fetch-{today_yyyymmdd}.log | tail -30\n"
            "\n"
            "# 看 retry 历史(literal 'attempt' / 'retry 用尽' / 'recovered')\n"
            f"grep -E 'attempt|retry 用尽|recovered' logs/fetch-{today_yyyymmdd}.log | "
            f"grep '{operation}' | tail -20\n"
            "\n"
            "# 复核 keyring tushare_token(如有积分版)\n"
            "uv run python scripts/setup_secrets.py --key tushare_token\n"
            "\n"
            "# 复核 MCP 状态(如告警同步 MCP 异常)\n"
            "uv run python scripts/mcp_health_check.py\n"
            "```\n\n"
            "🔧 持续全挂时的人工动作:\n"
            "- 检查国内出口网络 / 路由 / VPN(akshare 走东方财富后端 · 反爬限流敏感)\n"
            "- 等 5-10 分钟后东方财富反爬窗口过去再观察(_safe_akshare_call 自动 retry 已覆盖)\n"
            f"- 看 `logs/fetch-{today_yyyymmdd}.log` 找 root_cause\n\n"
            + (
                "🛡️ **盘中间歇挂不必紧张**:`intel_jobs` 路径 silent_threshold=6 连续挂才告警 · "
                "L2/L3 自动 backfill 已兑底 · 次日决策数据完整性能恢复"
                if has_backfill
                else "⚠️ **本链无 L2/L3 兜底,今天缺的这段不会自愈。**\n补数要人工跑对应 job。"
            )
        ),
    )
    _safe_send(payload, alert_key)


#: 2026-10-09 检查优化官 ⑥(a)(卖出侧审视 §5 R5):同花顺价位线只在盘前导出(`ths_desk_sync` · 同花顺开着时
#: 写板块文件会被云同步覆盖 ⇒ 盘中不补导 · `docs/THS_DESK.md` §4 / §5)⇒ 盘中新建 / 改价的卖腿只在本卡上。
BOARD_REFRESH_THS_STALE_LINE = (
    "📌 **同花顺板块价位未随之更新 · 以本卡为准**:同花顺自选板块 / 预案价位线只在盘前导出一次"
    "(同花顺开着时写不进去,会被云同步覆盖),本卡里「💲 卖腿改价」「➕ 新增 · 价位 / 目标」那几行"
    "在同花顺上还是旧线或 0;次日盘前自动同步"
)


def alert_board_status_refresh(changes: list[str], *, as_of: str, ths_stale: bool = False) -> None:
    """🔄 **行动面状态刷新**(PLAN B1-5 · 治「静态快照不自知过期」).

    卡一「今日预案」是 08:50 前后推的一张**静态**卡:09:30 扳机 fire、
    或保护腿被撤/击穿之后,**板上那一行仍然写着 `armed`**,而飞书卡推出去就不能改。

    🔑 它答的不是「这一腿 fire 了去下单」(那是扳机自己的执行卡),
       而是「**今早那张板,现在还有哪几行是真的**」。

    ⚠️ **有变才推**:无变化零推送。每 5 分钟重推整张板会训练人忽略这个信道 ——
       那不是 v7.1 违规 #3 说的「按数量截断」,那是**别造噪声**(两回事)。
    """
    alert_key = f"board_refresh:{as_of}"
    payload = CardPayload(
        template="D",
        urgency="normal",
        title=f"行动面状态刷新 · {as_of} · {len(changes)} 处变更",
        info_lines=[
            f"今早晨间底图卡上的腿状态**已过期** —— 截至 {as_of} 的真实状态变更如下:",
            *[f"　{c}" for c in changes[:20]],
            *([f"　…… 另有 {len(changes) - 20} 处(见台账)"] if len(changes) > 20 else []),
            *([BOARD_REFRESH_THS_STALE_LINE] if ths_stale else []),
            "🔑 本卡**不产判断、不下单**(0-LLM 纯状态转移 · DEC-171):"
            "到价腿先交执行官裁(DEC-332),状态由扳机自己写。",
        ],
        guidance=[
            "`fired` 的腿 ⇒ 已交执行官裁(看它的到价卡)",
            "`disarmed` / `expired` 的腿 ⇒ 晨间底图卡上那一行**已不成立**(这条腿不会再到价)",
            "保护腿变化 ⇒ 该仓的下行保护换了位置或没了,按持仓法庭口径核",
        ],
        project_action_block=(
            "⚡ **直接执行命令**(系统级 · 不进 Project)\n\n"
            "```\n"
            "SELECT trigger_id, code, status, tier, arm_side, armed_by, fired_at\n"
            "FROM trigger_ledger WHERE status IN ('armed','fired')\n"
            "  AND (fired_at::date = CURRENT_DATE OR status='armed') ORDER BY code;\n"
            "```"
        ),
    )
    _safe_send(payload, alert_key)


def alert_mcp_unhealthy(missing_servers: list[str]) -> None:
    """L-A7-01 · MCP 启动器缺失 / Claude Desktop 配缺 · 提醒用户手动重启

    A-8.5 阶段 3 v3(RFC 003 v0.3 决策 D2):
    - `actions` 字段已删 · 改 project_action_block 退化版(系统级 · 不进 Project)
    """
    if not missing_servers:
        return
    alert_key = f"mcp:{','.join(sorted(missing_servers))}"
    if not _should_send(alert_key):
        return
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title="MCP 健康异常",
        info_lines=[
            f"以下 MCP 异常:{', '.join(missing_servers)}",
            "stdio MCP 由 Claude Desktop 拉起 · 系统无法自动重启(L-A7-01)",
            "cfg_missing = 在册 server 未登记 · cfg_stale = 登记的条目指向退役 / 不存在的启动器",
            "⚠️ 应用运行中会按内存旧配置整份回写(2026-10-03 实证)⇒ 先完全退出应用再同步",
        ],
        guidance=[
            "1. 完全退出 Claude Desktop(含托盘后台进程)",
            "2. PowerShell 里跑 `uv run python scripts/sync_mcp_config_msix.py` · 同步最新启动器到两份配置",
            "3. 再打开 Claude Desktop · 跑 `uv run python scripts/mcp_health_check.py` 复核全绿",
        ],
        project_action_block=(
            "⚡ **顺序很重要**(系统级告警 · 不进 Project · 修复后告警自动解除):"
            "**先完全退出 Claude Desktop**(运行中的应用会按内存旧配置整份回写 · 2026-10-03 实证),再在 PowerShell 跑\n\n"
            "```\n"
            "uv run python scripts/sync_mcp_config_msix.py     # 同步最新启动器\n"
            "```\n\n"
            "然后打开 Claude Desktop,再跑 `uv run python scripts/mcp_health_check.py` 复核全绿"
        ),
    )
    _safe_send(payload, alert_key)


def alert_pg_unreachable(error: str, took_ms: float) -> None:
    """L-A3-03 · PG 不可达 · 系统所有写入 / 读取都会挂

    A-8.5 阶段 3 v3(RFC 003 v0.3 决策 D2):
    - `actions` 字段已删 · 改 project_action_block 退化版(系统级 · 不进 Project)

    ⚠️ 2026-05-07 真核修订:
    - 原引导硬编码 PowerShell `Get-Service / Start-Service` · 跨环境破(Linux 用 systemctl)
    - 真治本:加注 OS 标记 · Windows 走 Get-Service · Linux 走 systemctl status postgresql
    """
    alert_key = "pg_unreachable"
    if not _should_send(alert_key):
        return
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title="PostgreSQL 不可达",
        info_lines=[
            f"PG health check 失败 · took_ms={took_ms:.0f}",
            f"error: {error[:200]}",
            "**系统所有写入 / 读取都会挂**",
            "请人工检查 PG 服务状态 / 凭据管理器",
        ],
        guidance=[
            "1. **Windows**:`Get-Service postgresql*` 看服务在不在跑",
            "   **Linux**:`systemctl status postgresql` 看服务状态",
            "2. 服务停了:Windows `Start-Service postgresql-x64-16` / Linux `systemctl start postgresql`",
            "3. 服务在跑但仍不通:跑 `uv run python scripts/setup_secrets.py --key pg_password` 复核密码",
        ],
        project_action_block=(
            "⚡ **直接执行命令**(系统级告警 · 不进 Project · 修复后告警自动解除)\n\n"
            "```powershell\n"
            "# Windows\n"
            "Get-Service postgresql*                                        # 查 PG 服务状态\n"
            "Start-Service postgresql-x64-16                                # 服务停了重启\n"
            "```\n"
            "```bash\n"
            "# Linux(如部署到云端)\n"
            "systemctl status postgresql                                    # 查 PG 服务状态\n"
            "systemctl start postgresql                                     # 服务停了重启\n"
            "```\n"
            "```\n"
            "uv run python scripts/setup_secrets.py --key pg_password       # 复核密码\n"
            "```\n\n"
            "🔧 检查链:服务在跑 → 凭据正确 → pg_hba.conf 允许 localhost → 防火墙不拦 5432"
        ),
    )
    _safe_send(payload, alert_key)


def alert_disk_space_low(disks: list[dict[str, Any]], crit_bytes: int) -> None:
    """磁盘余量低于危险线(2026-10-16 D 盘写满实证)· 当日同盘首次即时推,之后进 18:20 日报(§2.B 通用降频)."""
    for d in disks:
        alert_key = f"disk_space_low:{d.get('drive')}"
        if not _should_send(alert_key):
            continue
        free_gb = int(d.get("free") or 0) / (1 << 30)
        payload = CardPayload(
            template="D",
            urgency="urgent",
            title=f"磁盘 {d.get('drive')} 只剩 {free_gb:.1f} GB",
            info_lines=[
                f"低于危险线 {crit_bytes >> 30} GB · PG 数据目录与仓库同在此盘",
                "**写满 ⇒ 全系统写库失败**(2026-10-16 16:5x 实证:PG `DiskFull`,调度器 `disk I/O error`)",
            ],
            guidance=[
                "1. 先清可重建的:完成的 worktree 里的 `.venv`(`uv sync` 可重建)· `logs/` 旧日志",
                "2. 别动 PG 数据目录里的任何文件(删了 = 数据库损坏)",
                "3. 清完仍紧张 ⇒ 挪走本盘的个人大文件,或给数据库换更大的盘",
            ],
            project_action_block=(
                "⚡ **系统级告警 · 不进 Project**(余量回到危险线以上后不再推)\n\n"
                "```bash\n"
                "df -h /d    # 看余量\n"
                "```"
            ),
        )
        _safe_send(payload, alert_key)


def alert_orphan_output(*, findings: list[Any]) -> None:
    """📦 误投产物巡检告警(ISSUE-0814A/0815AB2 治本 · src/scheduler/orphan_output_patrol.py)

    `findings` = list[OrphanOutput](鸭子类型:.path/.task_id/.ymd/.action/.detail)·
    形参不做 import 以免与 patrol 形成循环依赖。

    🔴 分流理由(对齐 DEC-171 决议 7 载体收敛 · **不是** v7.1 铁律 3 禁止的数量截断):
    - `recovered`:产物已归位,pusher 下一轮(≤60s)照常推达 ⇒ **内容没丢**,
      「LLM 又写错目录」是运维事实 → 18:20 日报。此处即时推等于对同一件事推两张卡。
    - `stale`:超出补推窗的真丢失 ⇒ 日报持续摆出来待人裁(与 ISSUE-0815AC 的
      `undelivered.db` 同口径:不静默、不自动清、由人判内容是否已被后续链路覆盖)。
    - `failed`:产物存在却救不回来 = 内容**真的送不到** ⇒ 即时推,这是唯一的 P0。
    """
    recovered = [f for f in findings if f.action == "recovered"]
    stale = [f for f in findings if f.action == "stale"]
    failed = [f for f in findings if f.action == "failed"]
    dupes = [f for f in findings if f.action == "duplicate"]
    if not (recovered or stale or failed):
        return
    alert_key = "orphan_output"
    info_lines = [
        "📦 scheduled task 产物写进了**推送机器人不扫的目录** · 本 job 已机械处置:",
        f"归位 {len(recovered)} · 超窗未送达 {len(stale)} · 归位失败 {len(failed)}"
        + (f" · 已送达副本 {len(dupes)}(不处置)" if dupes else ""),
    ]
    for label, group in (
        ("✅ 已归位(≤60s 内推达)", recovered),
        ("🔴 超窗未送达(待人裁)", stale),
        ("⛔ 归位失败", failed),
    ):
        if not group:
            continue
        info_lines.append(f"**{label}**:")
        for f in group[:10]:
            info_lines.append(f"  · {f.task_id} {f.ymd} · {f.path} · {f.detail}")
        if len(group) > 10:
            info_lines.append(f"  · …另 {len(group) - 10} 份(全量见日志 orphan_output_patrol)")
    payload = CardPayload(
        template="D",
        urgency="urgent" if failed else "normal",
        title=(
            f"📦 误投产物巡检 · 归位 {len(recovered)}"
            + (f" · 超窗 {len(stale)}" if stale else "")
            + (f" · ⛔ 失败 {len(failed)}" if failed else "")
        ),
        info_lines=info_lines,
        guidance=[
            "1. 归位类**无需动作** —— 产物已进 WATCH_DIR,pusher 下一轮即推",
            "2. 反复出现同一 task ⇒ 该 Project 的 INSTRUCTIONS「报告文件一律存 outputs/」"
            "把 scheduled task 产物也指错了(ISSUE-0814A 根因)· 需改规则文本走用户拍板",
            "3. 超窗未送达 = 真丢失 · 判内容是否已被后续链路覆盖(同 undelivered.db 处置口径)",
        ],
        project_action_block=(
            "⚡ **直接命令**(0-LLM 机械巡检 · 每 60s 随 cowork_outputs_pusher 跑)\n\n"
            "```bash\n"
            'uv run python -c "from src.scheduler.orphan_output_patrol import run_orphan_patrol; '
            'print(run_orphan_patrol(dry_run=True))"\n'
            "```"
        ),
        freshness_grade="realtime",
    )
    if failed:
        _safe_send(payload, alert_key)
        return
    _persist_alert_attempt(payload, alert_key, "digest_only", None)
    logger.info(
        f"alert · orphan_output 收敛为 digest_only(归位 {len(recovered)} / 超窗 {len(stale)})· "
        f"18:20 运维日报会列出"
    )


def alert_regime_history_gap(missing_dates: list[Any]) -> None:
    """⚠️ daily_regime 缺 N 天历史待回填 · 准确非 urgent 卡(grey · 不吓人)

    ⚠️ 2026-06-01 治本(P1 误导红卡 · 数据源全挂措辞)· regime_check missing_dates 分支
    真因:regime_check(06:00)扫 last 7 trading days 发现 daily_regime 缺 N 行历史 ·
      旧版调 alert_data_source_all_failed(operation='regime_check_missing_dates_N') · 该函数发
      URGENT 红卡"数据源全挂 · Round 1 A1 触发 · 降级监控持仓 · 不接受新决策" —— 语义错:
      live 采集 / 实时数据正常,仅历史 regime 行缺(回测 / 对照缺基线)· 每交易日 06:00 吓用户。
    治本:新 alert · grey(urgency='low')· title 直说"缺 N 天历史待回填" · body 澄清不影响当日
      实时决策 + 给回填命令 · 对齐 ifind_supplement.py 治本(数据源全挂误导红卡 = 纯骚扰)精神。
    红线 9:仍然 alert(不静默吞)· 只是准确 + 非 urgent。
    详见 git log + ifind_supplement.py:246 同款治本注释。

    Args:
        missing_dates: 缺失的 daily_regime trading days(date 对象列表 · 按时间升序)
    """
    if not missing_dates:
        return
    n = len(missing_dates)
    dates_str = ", ".join(str(d) for d in missing_dates)
    alert_key = f"regime_history_gap:{dates_str}"
    if not _should_send(alert_key):
        return

    payload = CardPayload(
        template="D",
        urgency="low",  # grey header · 历史回填提醒 · 非 urgent(对齐 _URGENCY_TO_HEADER_COLOR)
        title=f"⚠️ daily_regime 缺 {n} 天历史待回填",
        info_lines=[
            f"daily_regime 真核缺 {n} 行历史:{dates_str}",
            "**仅历史 regime 行缺**(回测 / 对照缺基线)· **不影响当日实时决策**",
            "本卡只说 daily_regime **历史行**缺 · 不是采集面故障判断",
            "真因:cron fire 时 daily_quotes EOD 真核未入库 → review_date 当天 regime 没写成",
        ],
        guidance=[
            # ⚠️ DEC-105(2026-06-01)· backfill_daily_regime.py 已真建(scripts/one_time/)·
            # daily_quotes 通常已有数据(本场景:05-25/05-28 各 5205+ 行)→ 直接跑 regime 回填脚本
            # 即可补齐(从已有 quotes 算 regime · 幂等 ON CONFLICT)· 无需等下次 cron。
            # 仅当 daily_quotes 也缺时才先回填 quotes(上游真因)。对齐"命令必指真存在脚本"(铁律 14)。
            "1. **直接回填 daily_regime**(daily_quotes 已有数据时 · 最常见):"
            "`uv run python scripts/one_time/backfill_daily_regime.py --dates <缺失日逗号列表>`",
            "2. 仅当 daily_quotes 也缺时 · 先回填上游:"
            "`uv run python -m src.fetch.ifind_eod --start <最早日> --end <最晚日>`(DEC-230 iFinD 单写方)· 再跑步骤 1",
            "3. 非紧急 · 历史 regime 仅供回测 / 相似日对照 · 当日漏斗实时决策不依赖此表",
        ],
        project_action_block=(
            "⚡ **直接执行命令**(历史回填 · 不进 Project · 非紧急 · 回填后告警自动解除)\n\n"
            "```\n"
            "# 1 · 直接回填 daily_regime(daily_quotes 已有数据时 · DEC-105 新建脚本 · 幂等)\n"
            f"uv run python scripts/one_time/backfill_daily_regime.py --dates {dates_str}\n"
            "\n"
            "# 2 · 仅当 daily_quotes 也缺时 · 先回填上游再跑步骤 1\n"
            "uv run python -m src.fetch.ifind_eod "
            "--start <最早日> --end <最晚日>\n"
            "```\n\n"
            "🔧 反复缺同一天时:检查 daily_quotes EOD 入库时序 · regime_check 06:00 fire 前 "
            "daily_quotes 真核须已入库(L2 18:45 / L3 次晨 6:45 backfill 兜底)"
        ),
        freshness_grade="rolling",  # 历史回测基线 · L4-L5 滚动(非 realtime)
    )
    _safe_send(payload, alert_key)


def alert_jobs_unregistered(missing_modules: list[str], declared_n: int) -> None:
    """🔴 **有 `@scheduled_job` 却没进注册表的模块 —— 它们从此永不 fire**(pending_work#266).

    ## 为什么这条必须**即时推**而不是进 18:20 日报

    `scripts/scheduler/main.py::_verify_no_unregistered_jobs` 2026-08-15 建成,
    检出率 **100%**、可见率 **0%** —— 它唯一的出口是 `logger.critical`。
    2026-08-27 晚它**连吼两次、精确点名两个文件**(`system_map_nightly` / `expected_set_check`),
    **而没有一个人看见**;是有人为了另一件事去查 live jobstore 才发现的,间隔约 1.5 小时。
    DEC-173 §16 给这种形态起过名字:「检出了但没人看得见」。

    🔑 判「即时推 vs 进日报」的依据是**后果的时间尺度**:漏登意味着某个 job
    **从此永远不运行**,而不是「今天这一次没跑好」。等到次日 18:20 日报,
    中间的每一次调度窗口都已经永久错过 ⇒ 当天可见性要求最高。

    ⚠️ 与「停用」分开:`enabled=False` 的模块**不算漏登**(后果相同但处置相反 ——
    一个要加进 import 清单,一个是有意关掉)。这个区分在检出侧已经做了
    (`collect_registered(include_disabled=True)`),本函数只负责把结果送出去。
    """
    alert_key = "jobs_unregistered"
    if not _should_send(alert_key):
        return
    today_yyyymmdd = datetime.now().strftime("%Y%m%d")
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title=f"⛔ job 漏登 · {len(missing_modules)} 个模块**永不 fire**",
        info_lines=[
            f"源码含 `@scheduled_job` 的模块 {declared_n} 个,其中 "
            f"**{len(missing_modules)} 个未进注册表**:",
            *[f"· `{m}`" for m in missing_modules[:10]],
            *(["· …(其余见日志)"] if len(missing_modules) > 10 else []),
            "🔴 后果不是「今天没跑好」,是**从此每一次调度窗口都会被跳过** —— "
            "而 job 本身不会报任何错(它压根没被注册,没有东西去执行它)。",
            "⚠️ 这与「有意停用(`enabled=False`)」不同:停用不会出现在本清单里。",
        ],
        guidance=[
            "治法:把点名的模块加进 `scripts/scheduler/main.py` 的 `from src.fetch import (...)` 清单",
            f"复核:`grep 'job 漏登自检' logs/scheduler-{today_yyyymmdd}.log | tail -5`",
            "加完重启 scheduler(pm2)· 重启后自检应打印「✅ 源码 N 个模块全部已注册」",
        ],
        project_action_block=(
            "⚡ **直接执行命令**(系统级告警 · 不进 Project)\n\n"
            "```\n"
            f"grep 'job 漏登自检' logs/scheduler-{today_yyyymmdd}.log | tail -5\n"
            "```\n\n"
            "🔧 加进 import 清单后重启 scheduler;自检在**每次启动**时跑,重启即可验证。"
        ),
    )
    _safe_send(payload, alert_key)


def alert_scheduler_dead(
    *,
    message: str,
    current_time: datetime,
    last_signal_at: datetime | None = None,
    delta_hours: float | None = None,
) -> None:
    """⛔ scheduler 真核 watchdog 检测 scheduler 死 12h+ · 飞书 alert

    2026-05-18 治本(用户钦定 · scheduler 5-07 至 5-18 死 11 天没人发现)
    watchdog 独立于 scheduler · OS 级 Task Scheduler 每 1h 触发 scripts/check_scheduler_alive.py
    1h throttle 防 spam · ⚠️ 2026-06-24 P2-2:throttle 已改 .state 跨进程持久(原"重启清空"注释错·
    短命 watchdog 进程内存每 run 清空会致 1h 节流失效刷屏 · 见 _throttle_check / 模块头节流约束)
    """
    alert_key = "scheduler_dead"
    if not _should_send(alert_key):
        return

    delta_str = f"{delta_hours:.1f}h" if delta_hours is not None else "?"
    title = f"⛔ scheduler watchdog · 检测到停摆 {delta_str}"
    info_lines = [
        f"⛔ {message}",
        f"当前时间:{current_time.isoformat()}",
    ]
    if last_signal_at is not None:
        info_lines.append(f"最后信号:{last_signal_at.isoformat()}")
    if delta_hours is not None:
        info_lines.append(f"停摆时长:{delta_hours:.1f} 小时(阈值 12h)")
    info_lines.append("信号源:intraday_analysis.created_at(fetch task 5-30 min 写)")
    info_lines.append(
        "**所有定时 task / cron / fetch / health 都已停 · 决策类 task 拿不到当日数据**"
    )

    guidance = [
        "1. **检查 scheduler 进程**:`pm2 list` 或 `Get-Process pythonw | Select-Object Id, StartTime`",
        "2. **看 PID 文件**:`Get-Content C:/trading-desk/.state/scheduler.pid`",
        "3. **看 last 50 行错误日志**:`Get-Content C:/trading-desk/logs/pm2-scheduler.err.log -Tail 50`",
        "4. **重启 scheduler**:`pm2 restart china-invest-scheduler`(PM2 钦定 · 见 ecosystem.config.js)",
        "5. **重启后 verify**:1h 内 fetch task 写 intraday_analysis · 下次 1h watchdog 不再 alert",
    ]
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title=title,
        info_lines=info_lines,
        guidance=guidance,
        project_action_block=(
            "⚡ **直接命令**(系统级 watchdog · 不进 Project · 修复后下次 watchdog 自动解除)\n\n"
            "```powershell\n"
            "# 1 · 检查进程\n"
            "pm2 list\n"
            "Get-Content C:/trading-desk/.state/scheduler.pid\n\n"
            "# 2 · 看错误日志(为什么挂)\n"
            "Get-Content C:/trading-desk/logs/pm2-scheduler.err.log -Tail 100\n\n"
            "# 3 · 重启(PM2 钦定 · ecosystem.config.js)\n"
            "pm2 restart china-invest-scheduler\n"
            "```\n\n"
            "📊 watchdog OS Task Scheduler 每 1h 跑 · 1h throttle 防 spam · "
            "信号源 intraday_analysis 真核 写入间隔(工作日 9-15 真核 5-30 min)"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


def alert_scheduler_crash_loop(
    *,
    app: str,
    restarts_delta: int,
    window_sec: int,
    err_tail: str,
    current_time: datetime,
) -> None:
    """🔴 调度器崩溃循环 · P0 即时(`scheduler_dead:crash_loop` 前缀永不进日报 · 1h 节流)(2026-09-27 事故).

    pm2 重启计数在 ~15 分钟内涨 ≥5 次 = 起一个死一个。此时 pm2 状态会在 online / waiting 之间来回、
    每个短命进程退出前还会跑几个到期 job(`job_end` 心跳新鲜)⇒ 自愈与陈旧度两条既有判据都判「健康」。
    """
    alert_key = f"scheduler_dead:crash_loop:{app}"
    if not _should_send(alert_key):
        return
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title=f"🔴 调度器崩溃循环 · {app} · {window_sec // 60} 分钟内重启 {restarts_delta} 次",
        info_lines=[
            f"pm2 `{app}` 重启计数 {window_sec // 60} 分钟内 +{restarts_delta}(起一个死一个 · job 只在每个短命进程里断续执行)",
            f"err 日志末行:{err_tail or '(读不到)'}",
            f"检出时间:{current_time.isoformat()}",
        ],
        guidance=[
            "先看 err 日志末行的死因;2026-09-27 那次是陈旧单例锁(已改 OS 锁 · 见 scripts/scheduler/main.py `_check_singleton_or_die`)",
            "若是锁:确认没有第二个调度器在跑后 `pm2 restart china-invest-scheduler`(避开禁重启窗)",
        ],
        project_action_block=(
            "```powershell\n"
            "pm2 ls\n"
            "Get-Content C:/trading-desk/logs/pm2-scheduler.err.log -Tail 40\n"
            "```"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


def alert_scheduler_self_healed(
    *,
    restarted_apps: list[str],
    current_time: datetime,
    down_detail: str = "",
) -> None:
    """✅ scheduler 自愈 watchdog 检测到 pm2 app 宕机并已自动重启 · 飞书事后知会(2026-06-24 · DEC-148)

    与 alert_scheduler_dead 互补(职责对偶):
    - alert_scheduler_dead = 数据陈旧度 12h 被动告警(需人工 restart · urgent 红卡)
    - 本通知 = 进程级 liveness 自愈**成功后**的事后告知(已自动 pm2 start · 仅让用户知情发生过)

    走 ensure_scheduler_up.py(OS Task Scheduler 每 3min)· app 非 online 即自动重启后调用。
    normal 灰卡(已自愈 · 不吓人)· alert_key 1h 节流(防同一故障窗口反复推)。
    """
    if not restarted_apps:
        return
    alert_key = "scheduler_self_healed"
    if not _should_send(alert_key):
        return

    info_lines = [
        f"✅ 检测到 pm2 app 宕机 · 已自动重启:{', '.join(restarted_apps)}",
        f"自愈时间:{current_time.isoformat()}",
        "机制:ensure_scheduler_up.py(OS Task Scheduler 每 3min · 独立于 scheduler/pm2)",
        "动作:pm2 start ecosystem.config.js(声明式权威 · 恢复其中声明的 app:scheduler / 作战面板 / 日志轮转)+ pm2 save",
    ]
    if down_detail:
        info_lines.append(f"宕机详情:{down_detail[:200]}")
    info_lines.append(
        "**已恢复 · 无需人工动作** · 若反复自愈请查 logs/pm2-scheduler.err.log 找崩溃根因"
    )

    payload = CardPayload(
        template="D",
        urgency="normal",  # 已自愈 · 灰卡不吓人
        title=f"✅ scheduler 自愈 · 已重启 {len(restarted_apps)} app",
        info_lines=info_lines,
        guidance=[
            "无需动作:进程级自愈 watchdog 已自动 pm2 start 恢复 · 下次 3min check 应全 online",
            "若同一窗口反复自愈(1h 内多次):查 `logs/pm2-scheduler.err.log -Tail 100` 找崩溃 root_cause",
            "信号源:pm2 jlist app status(非 online 即判宕)· 区别于 check_scheduler_alive 的数据陈旧度",
        ],
        project_action_block=(
            "⚡ **进程级自愈知会**(系统级 · 不进 Project · 已自动恢复)\n\n"
            "```powershell\n"
            "# 复核当前 pm2 状态\n"
            "pm2 list\n\n"
            "# 反复自愈时查崩溃根因\n"
            "Get-Content C:/trading-desk/logs/pm2-scheduler.err.log -Tail 100\n"
            "Get-Content C:/trading-desk/.state/scheduler_selfheal.log -Tail 30\n"
            "```\n\n"
            "📊 ensure_scheduler_up.py 每 3min 跑 · 1h throttle 防 spam · 进程 liveness 自愈"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


def _fmt_anomaly_line(s: dict[str, object], holding_codes: set[str]) -> str:
    """单行渲染 · §2.C:|pct| 降序调用方保证 · 持仓/候选标注."""
    arrow = "📈" if s.get("direction") == "up" else "📉"
    code = str(s.get("code", ""))
    tag = "[持仓]" if code in holding_codes else "[候选]"
    pct = s.get("pct_change", 0)
    close = s.get("close", "")
    return f"- {arrow} {tag} {code} · {pct:+.2f}% · 现价 {close}"


def anomaly_alert_key(new_events: list[dict[str, object]] | None, today: str) -> str:
    """异动卡节流 key(§2.C ③ 事件指纹 · 同批新事件 600s 防抖)· 独立卡与 DEC-245 宿主段共用一把尺."""
    if new_events:
        fp = hashlib.sha256(
            "|".join(sorted(str(e.get("code", "")) for e in new_events)).encode("utf-8")
        ).hexdigest()[:10]
        return f"anomaly_intraday:{today}:{fp}"
    return f"anomaly_intraday:{today}"


def _anomaly_pct_key(s: dict[str, object]) -> float:
    v: Any = s.get("pct_change")
    try:
        return abs(float(v or 0))
    except (TypeError, ValueError):
        return 0.0


def render_anomaly_lines(
    strong: list[dict[str, object]],
    mild: list[dict[str, object]],
    snapshot_time: str = "",
    *,
    new_events: list[dict[str, object]] | None = None,
    holding_codes: set[str] | None = None,
    snapshot_stale: bool = False,
) -> list[str]:
    """异动卡正文(纯函数 · §2.C ② 排序 |pct| 降序 + 「另 N 只」)· 独立卡与 DEC-245 宿主段共用."""
    holding_codes = holding_codes or set()
    strong_sorted = sorted(strong, key=_anomaly_pct_key, reverse=True)
    mild_sorted = sorted(mild, key=_anomaly_pct_key, reverse=True)
    info_lines = [f"snapshot 时点:{snapshot_time}"]
    if snapshot_stale:
        info_lines.append(
            "⚠️ 数据源时标异常:snapshot 时点领先当前时刻超一个 bar 粒度(上游快照时钟漂移 · 内容仍可读)"
        )
    if new_events:
        info_lines.append("**🆕 本卡触发事件(当日首见/翻转)**:")
        for e in sorted(new_events, key=_anomaly_pct_key, reverse=True)[:10]:
            kind = "方向翻转" if e.get("event") == "flip" else "新进强档"
            info_lines.append(f"{_fmt_anomaly_line(e, holding_codes)} · {kind}")
        if len(new_events) > 10:
            info_lines.append(f"　……另 {len(new_events) - 10} 只(全量见 PG anomaly 行)")
    info_lines.append(f"当前档位计数:强(|pct|>5%){len(strong)} 股 · 中(|pct|>3%){len(mild)} 股")
    if strong_sorted:
        info_lines.append("**强异动(|pct| 降序)**:")
        for s in strong_sorted[:10]:
            info_lines.append(_fmt_anomaly_line(s, holding_codes))
        if len(strong_sorted) > 10:
            info_lines.append(f"　……另 {len(strong_sorted) - 10} 只强档(全量见 PG anomaly 行)")
    if mild_sorted:
        info_lines.append("**中异动(|pct| 降序)**:")
        for s in mild_sorted[:10]:
            info_lines.append(_fmt_anomaly_line(s, holding_codes))
        if len(mild_sorted) > 10:
            info_lines.append(f"　……另 {len(mild_sorted) - 10} 只中档(全量见 PG anomaly 行)")
    return info_lines


def alert_anomaly_intraday(
    strong: list[dict[str, object]],
    mild: list[dict[str, object]],
    snapshot_time: str = "",
    *,
    new_events: list[dict[str, object]] | None = None,
    holding_codes: set[str] | None = None,
    snapshot_stale: bool = False,
) -> None:
    """fetch_anomaly_5min 触发 · 持仓 + 候选股异动推送 · §2.C 事件级改造(2026-08-21)

    §2.C 三件(PLAN-2026-08-20 · R4 拍板 · 原子):
    ① **事件级触发**:调用方比对当日已见集(首见)+ 上一条落库行(翻转 · ISSUE-0821I
       2026-08-21 起首见基准为全日集,边界震荡票不再反复「首见」),只在「当日首见强档新码 /
       监控码方向翻转」时传 `new_events` 非空 —— 本函数 new_events 空则不推
       (治 XXXXXX 同一行在 25 张卡里逐字出现 25 次的全量快照复读)。
    ② **排序 |pct| 降序 + 「另 N 只」**(旧版 [:10] 截断按 list 原序=代码升序,留下的是
       码最小的不是动最狠的)。
    ③ 节流 key 含**事件指纹**(新码集哈希)—— 同一批新事件 600s 防抖,新事件不被日级 key 误拦。

    urgency=normal(§2.B 重分类:异动是观察信息;持仓急动的 urgent 由 event_sentinel
    position_move 专卡承担,职责不重叠)。

    向后兼容:new_events=None(旧调用形态)退回「有异动即推」,节流 key 退回日级。
    """
    if not strong and not mild:
        return  # 0 异动 · 不推
    if new_events is not None and not new_events:
        return  # §2.C ① 事件级:无新事件 · 不推(PG 行照写 · 调用方负责)

    holding_codes = holding_codes or set()
    today = datetime.now().strftime("%Y-%m-%d")
    alert_key = anomaly_alert_key(new_events, today)
    if not _should_send_with_window(alert_key, window_sec=600):  # 10 分钟 throttle(防抖兜底)
        return

    count_strong = len(strong)
    count_mild = len(mild)
    title = f"持仓+候选异动 · 强 {count_strong} / 中 {count_mild} · {snapshot_time}"
    info_lines = render_anomaly_lines(
        strong,
        mild,
        snapshot_time,
        new_events=new_events,
        holding_codes=holding_codes,
        snapshot_stale=snapshot_stale,
    )

    guidance = [
        "异动 ≠ 买卖信号 · 仅供观察 · 持仓异动看 skill-40 健康度 · 候选异动看 skill-67 关注时机",
        "事件级触发(§2.C):当日首见强档新码/方向翻转才推 · 存量异动不复读(全量在 PG)",
        "持仓急动的即时红卡由盘中事件哨兵 position_move 专卡承担(职责不重叠)",
    ]
    payload = CardPayload(
        template="A",
        urgency="normal",
        title=title,
        info_lines=info_lines,
        guidance=guidance,
        project_action_block=(
            "⚡ **观察持仓 + 候选异动**(不进 Project · 仅信息层)\n\n"
            "```\n"
            "# SQL 查异动股完整 snapshot\n"
            "SELECT analysis_layer FROM intraday_analysis\n"
            "WHERE task_id='fetch_anomaly_5min' ORDER BY created_at DESC LIMIT 1;\n"
            "```\n\n"
            "📊 异动等级:strong > 5% / mild > 3% · 事件级去重(§2.C)· "
            "真急 alert 走盘中事件哨兵专卡"
        ),
        priority="high",  # 持仓+候选 hit · §2.A 后只管标题前缀标签
        event_tier="L2",  # 涨停 / 异动类
        freshness_grade="realtime",  # L1 实时
    )
    _safe_send(payload, alert_key)


KNOWN_DEGRADED_FETCH_TASKS: frozenset[str] = frozenset(
    {
        # ⚠️ 2026-08-21 · fetch_auction_1min 按「痊愈即清」出列:当年入单理由(em 反爬拖慢)
        #   已消失,今日 4-5/11 的真因 = DEC-161 G5 钦定 best-effort(单轮 97s 物理上限 5),
        #   job 本身零故障 —— 病是期望口径,已在 EXPECTED_FETCH_COUNTS_AT_1830 校 11→4。
        #   出列后它未来任何真软失败恢复 urgent(正是本名单注释要求的防豁免盲区)。
        # 🔴 2026-09-25 · `fetch_endgame_5min` 出列:job 已随 job 全面审计**停用**(产出零读方 · 每日 12 次全 A 实时拉取)
        #   ⇒ 名单为空。空 = 现在任何 fetch 软失败都 urgent,没有「已知恒态」的豁免 —— 这正是名单该有的常态。
    }
)


def _actions_line(actions_rows: int, actions_last: tuple[str, int] | None) -> str:
    """卡面「actions 入库」一句 · 说清 18:30 当日为 0 的原因(LHB 写方 19:00 才跑)并排上一交易日实数.

    实证(2026-10-20 ~ 30 现查):`actions` 每个交易日 19:00:01 ~ 19:00:04 一次写入 279 ~ 406 行 ⇒ 18:30 报表读 `trade_date = 今日` 结构上恒 0,
    20/20 张卡都是 0 ⇒ 读的人学会忽略它;而「上一交易日没有 LHB 入库」才是真异常,恒 0 的读数把它也遮住了。
    """
    if actions_last is None:
        return (
            f"actions 入库:今日 {actions_rows} 行(LHB 写方 19:00 才跑 · 18:30 读当日恒 0 属设计)"
            " · 上一交易日读数缺位(查询没成)"
        )
    d, n = actions_last
    tail = "" if n > 0 else " ⚠️ 上一交易日 LHB 没入库(actions 0 行)—— 查 19:00 龙虎榜写方"
    return (
        f"actions 入库:今日 {actions_rows} 行(LHB 写方 19:00 才跑 · 18:30 读当日恒 0 属设计)"
        f" · 上一有数交易日 {d} = {n} 行{tail}"
    )


def alert_daily_fetch_health(
    *,
    today: str,
    ok: int,
    partial: int,
    fail: int,
    actions_rows: int,
    health_rows: list[dict[str, object]],
    stale_tables: list[dict[str, object]] | None = None,
    col_nulls: list[dict[str, object]] | None = None,
    critical_scope: tuple[int, int] | None = None,
    actions_last: tuple[str, int] | None = None,
) -> None:
    """每晚 18:30 · daily fetch health 飞书推送 · DEC-068 silent fail 治本 B 2026-05-16

    `critical_scope` = (硬闸名单列数, 涉及表数)· 卡面「关键列」一句如实写分母(AUDIT-2026-10-30 T9:原写「全部在线内」,分母只有 3 列)。
    `actions_last` = (上一个有 LHB 入库的交易日, 行数)· 18:30 早于 19:00 LHB 写方,当日恒 0 属设计,卡面并排印上一交易日读数
    (原「actions 入库:0 行」20/20 张卡恒 0 ⇒ 无信息量 · 铁律 38⑤)。

    用户不可能盯 log · 一眼看 14 task 当日健康状态:
    - X task ok / Y task partial / Z task fail
    - 任何 silent fail 真核都暴露(coverage <50% = fail · 真核 push 到用户)

    Template E(定时类 · header grey)· urgency(DEC-122 批2-2 分级治本):
    - urgent · 存在【恒态名单外】的 fail(真新问题)或【非稀疏】表新鲜度断供
    - normal · fail=0 或 fail 全部 ⊆ KNOWN_DEGRADED_FETCH_TASKS(已知恒态 · 防狼来了)

    stale_tables(DEC-122 批2-1b):表级新鲜度断言发现(tushare/OSINT/主链 · 治 B4 盲区)

    不走 _should_send throttle(每日 1 次 真核 不会 spam)
    """
    stale_tables = stale_tables or []
    col_nulls = col_nulls or []
    fail_task_ids = {str(r.get("task_id")) for r in health_rows if r.get("status") == "fail"}
    unexpected_fails = fail_task_ids - KNOWN_DEGRADED_FETCH_TASKS
    nonsparse_stale = [s for s in stale_tables if not s.get("sparse")]
    # 关键列当日空值塌陷一律 urgent:它的后果不是「少一列」,是**下游静默退成 NULL**
    # ——2026-09-08 `adj_factor` 整日全空,换来的是一条 executable 买腿带着未核资格进执行窗。
    # (「主源占比」段已随 DEC-230 D2 删除:单一写方之后不再有双写表,主源掉线由各写方自己的软失败告警接住)
    urgency: CardUrgency = (
        "urgent" if (unexpected_fails or nonsparse_stale or col_nulls) else "normal"
    )
    title = (
        f"EOD fetch health · {today} · ok {ok} / partial {partial} / fail {fail}"
        + (f" / stale {len(stale_tables)}" if stale_tables else "")
        + (f" / 空列 {len(col_nulls)}" if col_nulls else "")
    )

    info_lines = [
        f"日期:{today}",
        f"总览:expected {ok + partial + fail} task · ok {ok} · partial {partial} · fail {fail}",
        _actions_line(actions_rows, actions_last),
    ]
    # 列详情(fail 优先 · 然后 partial · 然后 ok top 5)
    fail_rows = [r for r in health_rows if r.get("status") == "fail"]
    partial_rows = [r for r in health_rows if r.get("status") == "partial"]
    if fail_rows:
        info_lines.append("**FAIL(silent fail · 紧急关注)**:")
        for r in fail_rows:
            known_tag = "(已知恒态 · em 反爬)" if r["task_id"] in KNOWN_DEGRADED_FETCH_TASKS else ""
            info_lines.append(
                f"- ❌ {r['task_id']}:{r['actual']}/{r['expected']} ({r['coverage']:.0%}){known_tag}"
            )
    if partial_rows:
        info_lines.append("**PARTIAL(部分覆盖)**:")
        for r in partial_rows:
            info_lines.append(
                f"- ⚠️ {r['task_id']}:{r['actual']}/{r['expected']} ({r['coverage']:.0%})"
            )
    if not fail_rows and not partial_rows:
        # 🔴 **这句「无 silent fail」曾经在有断供的当天照样印**(2026-09-09 修 · 用户追问带出)
        #
        # 犯案:2026-09-08 的卡头写着「✅ 全 13 task 正常入库 · **无 silent fail**」,
        # 而同一张卡下面两行就列着 `individual_capital_flow_daily` 断供 ——
        # 那天该表整日 0 行,正是一次**教科书式的 silent fail**。
        # 根因:这句话只看 `health_rows`(13 个 task 的入库数),
        # 而**表级新鲜度是另一段算出来的,它的结果进不了这句结论**。
        # ⇒ 一张自我否定的卡,读的人只会记住抬头那个 ✅。
        #
        # 判据改成「两段都干净才敢说没事」;有断供时抬头就把它说出来,别让人往下翻。
        if stale_tables or col_nulls:
            what = " + ".join(
                x
                for x in (
                    f"{len(stale_tables)} 张表断供" if stale_tables else "",
                    f"{len(col_nulls)} 条关键列当日全空" if col_nulls else "",
                )
                if x
            )
            info_lines.append(
                f"⚠️ {len(health_rows)} task 入库数都正常,**但下方有 {what}** —— "
                f"task 计数看不见它们(表由别的 job 写 / 写方返 0 行也算 ok)"
            )
        else:
            info_lines.append(f"✅ 全 {len(health_rows)} task 正常入库 · 无 silent fail")
    # DEC-122 复审 B2-01 · 恒态名单痊愈可见化:名单是永久豁免(降 urgency)· 痊愈后留在
    # 名单 = 该 task 未来任何新故障都被静默降级(告警盲区)→ 当日 ok 即在卡上提示可清
    # (把 DEC-122 §7"痊愈即清"人工记忆项变成卡片可见信号)
    healed = [
        str(r["task_id"])
        for r in health_rows
        if r.get("task_id") in KNOWN_DEGRADED_FETCH_TASKS and r.get("status") == "ok"
    ]
    if healed:
        info_lines.append(
            f"💊 恒态降级名单已痊愈:{' / '.join(healed)} · 连续痊愈可从 "
            f"KNOWN_DEGRADED_FETCH_TASKS 删除(alerts.py · 防未来新故障被静默豁免)"
        )
    # DEC-122 批2-1b · 表级新鲜度断言段(tushare yaml 驱动 + OSINT + 核心主链 · 治 B4 盲区)
    if stale_tables:
        info_lines.append("**表级新鲜度断供(供给链监控)**:")
        for s in stale_tables:
            tag = "(稀疏表 · 静默期可能合法)" if s.get("sparse") else "(非稀疏 · 真断供)"
            kind = str(s.get("kind") or ("empty_table" if s.get("max_date") is None else "stale"))
            if kind == "query_failed":
                info_lines.append(
                    f"- 🧰 {s['table']}:**判据本身没查成**(不是断供)· {s.get('note')} · "
                    f"⇒ 先修判据(表名/列名/权限),别去查上游"
                )
            elif kind == "empty_table":
                info_lines.append(
                    f"- 🩸 {s['table']}:**表内一行都没有**(允许最老 {s.get('allowed_min')}){tag}"
                )
            else:
                info_lines.append(
                    f"- 🩸 {s['table']}:max={s.get('max_date')} < 允许 {s.get('allowed_min')}{tag}"
                )
    else:
        info_lines.append("✅ 表级新鲜度:iFinD 主写 / tushare 维度表 / OSINT 全部在允许滞后内")
    # 🔴 关键列当日空值段(2026-09-09 建)· 治「行在、值空、零告警」
    #    —— 行数判据与新鲜度判据都看不见这件事:行齐、日期新,而列是空的。
    if col_nulls:
        info_lines.append("**关键列当日空值塌陷(行在、值空)**:")
        for c in col_nulls:
            note = c.get("note")
            if note:
                info_lines.append(f"- 🩸 {c['table']}.{c['column']}:{note}")
            else:
                info_lines.append(
                    f"- 🩸 {c['table']}.{c['column']} @{c.get('date')}:"
                    f"非空 {c.get('filled')}/{c.get('rows')} = {c.get('fill_pct')}% · {c.get('why')}"
                )
    else:
        # 🔴 AUDIT-2026-10-30 T9:原写「关键列当日非空率:全部在线内」—— 分母只有 `CRITICAL_COLUMN_FILL` 那几列(约 3 列 / 2 表),
        #    读的人会当成全部关键列;如实写分母,并指到真正按全部列盯的那条(日报【数据完整性】· 18:35 / 21:50 两拍的逐列基线)
        if critical_scope:
            info_lines.append(
                f"✅ 硬闸名单 {critical_scope[0]} 列(涉 {critical_scope[1]} 表)当日非空率:都在线内"
                " —— 只代表这几列;其余带日期的表 × 全部列由 18:35 / 21:50 逐列基线盯(18:20 日报【数据完整性】)"
            )
        else:
            info_lines.append(
                "✅ 硬闸名单(`CRITICAL_COLUMN_FILL` 那几列)当日非空率:都在线内"
                " —— 只代表名单内的列;全表逐列基线见 18:20 日报【数据完整性】"
            )

    guidance = [
        "用户:不再需要盯 log · 18:30 daily summary 一眼看全貌",
        "fail task 常见真因(DEC-230 iFinD 单写后):iFinD 配额池烧穿(-4302)/ 问财限流 / tushare 迟发布 / PG check violation / 网络",
        "fail task 真核手动 追查:grep <task_id> logs/fetch-YYYYMMDD.log + SQL verify intraday_analysis",
        "partial 多数是 iFinD 配额或源端发布中途(当日 17:20 tushare 备源核对 + 21:40 补齐班会补 · 仍缺看 18:20 日报 W3 校准段)",
    ]
    payload = CardPayload(
        template="D",
        urgency=urgency,
        title=title,
        info_lines=info_lines,
        guidance=guidance,
        project_action_block=(
            "⚡ **EOD daily health 报表**(每日 18:30 推送 · 不进 Project)\n\n"
            "```\n"
            "# 查任一 fail task 完整日志\n"
            f"grep '<task_id>' logs/fetch-{today.replace('-', '')}.log | tail -20\n"
            "\n"
            "# SQL verify 真核 入库数\n"
            'uv run python -c "from src.db.pool import db_session; ..."\n'
            "```\n\n"
            "📊 fail 真核 任何 task → 系统已 push silent fail alert(连续 3 fail)"
        ),
        freshness_grade="realtime",
    )
    alert_key = f"daily_fetch_health:{today}"
    _safe_send(payload, alert_key)


def alert_job_soft_fail(operation: str, reason: str, took_ms: float, *, hard: bool = False) -> None:
    """⚠️ C7 治本(DEC-117 · 2026-06-05)· job 失败告警(软失败;`hard=True` 为硬崩溃)

    治"freshness 报 OK 但 fetch 在挂":fetch job 不抛异常、返 skipped_reason 含 error/failed 或
    *_failed=True 的结果(如旧 CLS 8 天 `{fetched:0, skipped_reason:ak-error}`)· registry wrapped
    检测 → 本告警。每 operation 1h 节流(软失败每 5min 复发也只推 1/h · 防 spam)。

    🔴 **`hard=True`(PLAN 1.9 / DEC-210 · 拍板 2026-09-02)= job 抛异常那一路。**
    在此之前 `registry.wrapped` 的 except 分支只 log + raise ⇒ `alert_history` 14 天 0 条
    `job_fail` 行,而同期真有四个 job 各崩过 —— **软失败有卡 + 3 日升级,硬崩溃一声不吭**,
    越严重越安静。复用本函数(不另起一套告警)是为了让两条路共用同一套节流 / 分流 / 升级判据:
    再造一份就是再造一个会各自漂的镜像。差别只有三处:alert_key 前缀 · 标题 · urgency
    (硬崩溃恒 urgent —— `KNOWN_DEGRADED_FETCH_TASKS` 的恒态降级说的是「反爬取不到数」,
    不是「代码抛异常」,拿它给崩溃降级会把真 bug 藏进已知噪声里)。
    """
    alert_key = f"{'job_fail' if hard else 'job_soft_fail'}:{operation}"
    if not _should_send(alert_key):
        return
    # ⚠️ P3-14 治本(历史负面自检 2026-06-24 · DEC-126 §10-6 登记未修)· 恒态降级:
    #   operation ∈ KNOWN_DEGRADED_FETCH_TASKS(已知反爬恒态)软失败 → normal(防"狼来了"刷红卡)·
    #   名单外 = urgent(真新问题)· 对齐 alert_daily_fetch_health 同名单逻辑 · 红线9 仍推卡只降级。
    urgency: CardUrgency = (
        "urgent" if hard or operation not in KNOWN_DEGRADED_FETCH_TASKS else "normal"
    )
    # 2026-07-19 TZ3-2 · 日志文件名指引用机器本地日期(与 loguru sink 同钟 · 同 :316 注)
    today_yyyymmdd = datetime.now().strftime("%Y%m%d")
    payload = CardPayload(
        template="D",
        urgency=urgency,
        title=f"{'🔴 Job 硬崩溃' if hard else '⚠️ Job 软失败'} · {operation}",
        info_lines=[
            f"operation: {operation}(抛异常 · 本次产出全无)"
            if hard
            else f"operation: {operation}(未抛异常 · 但返错误结果 · 旧逻辑只记 job_end=OK)",
            f"{'异常' if hard else '软失败标记'}: {reason[:200]}",
            f"took_ms: {took_ms}",
            "**硬崩溃**:job 整个没跑完 · 它该产的东西今天一件都没有(下游按缺件处理)"
            if hard
            else "**C7 freshness 盲区治本**:job 跑了但没产出真数据 · 关键表可能正 stale(先于 freshness 告警)",
        ],
        guidance=[
            f"看 `logs/fetch-{today_yyyymmdd}.log` 搜 '{operation}' 找软失败 root_cause",
            "fetch 类多为单源反爬/404/hang · 核数据源是否需 fallback / 换源 / 超时",
            "确认对应 PG 表 last-update 是否真 stale · 软失败常先于 freshness 告警暴露",
        ],
        project_action_block=(
            "⚡ **直接执行命令**(系统级告警 · 1h 节流 · 修复后自动解除)\n\n"
            "```\n"
            f"grep '{operation}' logs/fetch-{today_yyyymmdd}.log | tail -30\n"
            "```\n"
        ),
    )
    _safe_send(payload, alert_key)


def alert_instructions_drift(drifted: list[dict[str, object]]) -> None:
    """定时任务 stub 漂移告警(每日 1 次节流 · 2026-10-29 改实:Cowork 粘贴层分支撤后只剩 Code stub 对账).

    `~/.claude/scheduled-tasks/<task>/SKILL.md`(LLM 定时任务开场读的第一份文本)与 git 镜像
    `backups/layer1_stubs/` 不一致 = 有人改了 prompt 文件没同步快照,或快照改了没下发。
    """
    alert_key = "instructions_drift"
    if not _should_send(alert_key):
        return
    lines = [str(d.get("space")) for d in drifted[:10]]
    payload = CardPayload(
        template="D",
        urgency="normal",
        title=f"📋 定时任务 stub 漂移 · {len(drifted)} 项",
        info_lines=[
            "Code Layer1 stub(~/.claude/scheduled-tasks/<task>/SKILL.md)与 git 镜像 backups/layer1_stubs/ 不一致:",
            *lines,
            "影响:定时任务开场读到的 prompt 与 git 记录的那版不是同一份",
        ],
        guidance=[
            "以 git 为准 ⇒ 改 stub;以 stub 为准 ⇒ `uv run python scripts/sync_layer1_stubs.py --snapshot` 后提交",
            "同步后次日 16:40 本对账自动消警",
        ],
        project_action_block=(
            "📋 **对账**(铁律 40.1 · 改定时任务 prompt 文件必同步快照)\n\n"
            "```bash\nuv run python scripts/sync_layer1_stubs.py --check\n```"
        ),
    )
    _safe_send(payload, alert_key)


def alert_night_chain_status(
    *,
    court_d: Any,
    lines: list[str],
    urgency: str = "normal",
    broken: bool | None = None,
    idle: list[str] | None = None,
) -> str:
    """🌙 夜链状态卡(DEC-218 D4 · 六看门收一 · 08:50 一天一张 · 唯一的夜链死活载体).

    只**汇报**:三任务各槽 fire / 终态、限额停摆登记、期望集合差集(行由
    `night_chain_status.render_lines` 产,本函数不重算)。它不写终态、不触发任何定时任务
    (红线 8);补跑归用户,卡上只给(略)。
    `urgency='urgent'` = 开庭夜有夜链任务未收工 / 会话面不可读 / 行类归零。
    """
    key = f"night_chain_status:{str(court_d).replace('-', '')}"
    _u: CardUrgency = "urgent" if urgency == "urgent" else "normal"
    payload = CardPayload(
        template="D",
        urgency=_u,
        # DEC-287 G-3:「有断点」只认夜链段真没收工(`night_chain_status.chain_broken`);期望集合 / 候选面机械核红
        #    = 读数异常,标题另说(10-13:15/16 夜标「有断点」而三段全 done · 同日日报 ✅)。broken=None = 旧调用口径
        title=f"🌙 夜链状态 · 庭日 {court_d} · "
        + (
            ("🔴 有断点" if _u == "urgent" else "✅ 收工")
            if broken is None
            else (
                "🔴 有断点"
                if broken
                # idle = 停用 / 没注册的夜链任务:这一夜没有收工的终稿 ⇒ 说「没跑」不说「收工」(2026-11-12 卡 5047)
                else ("⏸ 没跑(任务停用)" if idle else "✅ 收工")
                + (" · ⚠️ 读数有红" if _u == "urgent" else "")
            )
        ),
        info_lines=list(lines) or ["(无读数)"],
        guidance=[
            "1. `done` = 终稿在且是那一晚的;`superseded` = 前一槽没声音、后一槽接上了(D1 多时槽自愈的正常形状)",
            "2. `silent` = 会话停了却无终稿无一行退 —— 最毒的一类,先看 `_work/<task>-<庭日>-ckpt.md` 停在哪一段",
            "3. `dead·quota` = 限额死,停摆窗已自动登记(`ops_pause`);补跑等窗口结束,**触发归用户(红线 8)**;"
            "`skipped_limit` = 调度器并发上限跳过(合法 · DEC-258);`runner` 列 = 哪套调度器(现役 claude_code)",
            "4. 补跑沿用**被补那晚的庭日**命名(`court_day()` 口径)· 补跑当日写日期 = 当晚 cron 场整场空转(09-02 实证)",
        ],
        project_action_block=(
            "🌙 **夜链状态**(DEC-218 D4 · 0-LLM 只读 · 不写终态)\n\n"
            "```bash\n"
            "uv run python -m src.fetch.night_chain_status            # 现算一遍(不推卡)\n"
            "psql -c \"SELECT task, slot_no, verdict, cause FROM night_chain_runs WHERE court_day = '<庭日>'\"\n"
            "```\n\n"
            "产物合约(终稿 / 一行退 / ckpt 心跳)见 `src/fetch/night_chain_status.py` 模块头。"
        ),
        freshness_grade="realtime",
    )
    return _safe_send(payload, key)


def alert_restart_in_key_window(
    *,
    apps: list[str],
    window: str,
    now_bj: datetime,
    killed_jobs: list[str] | None,
    all_windows: list[str] | None = None,
) -> None:
    """PLAN 8.5 / DEC-210(L6 F-10)· 禁重启窗内检出重启 → 知会卡(**只报不拦**).

    12 天 46 次调度器启动全部是施工部署,而 08-21 就写下的「禁重启窗」建议
    grep 全仓 0 命中 —— 它一次都没生效过(孤儿承诺)。
    `all_windows` = 调用方从窗口表现算的全部窗标签 —— 卡面**不再手写窗口**(2026-09-18 前手写的
    「09:15-15:10 / 20:00-20:35」漏了 09-09 补的 17:00 窗,窗口表一改卡面就说错)。
    本卡不加手续(拦 = 又一道会被绕过的手续),只把**代价**摆出来:
    APScheduler 的 `coalesce + misfire 300s` 只补 5 分钟内错过的 fire,
    **跑到一半被 kill 的 job 一个都不补** —— 下面列的就是那批。
    """
    alert_key = "scheduler_restart_in_window"
    if not _should_send(alert_key):
        return
    # 🔴 2026-09-09 · `killed_jobs` 改三态(`running_jobs_at`):
    #   None = **没查成**(日志不可读)· [] = **查了、没有** · [ids] = 被 kill 且不会被补。
    #   原文案「可能真没有,也可能日志没覆盖到那一刻」把两种情况写在一句里 ——
    #   写卡的人当时**知道这个歧义,只是把它写进了文案**而没修根因(两态实现都返 [])。
    #   现在根因已修,卡面就该说准:「没查成」与「查了没有」必须不一样
    #   (同 DEC-162 P3-6 sentinel / `_is_trading_day` 三态)。
    if killed_jobs is None:
        killed_line = "　· ⚠️ **未能读出**(今日 db 日志不可读)—— 这是「没查成」,**不是**「没有」"
    elif not killed_jobs:
        killed_line = "　· 无(已核 · 重启那一刻没有 job 在跑)"
    else:
        killed_line = "　· " + " / ".join(killed_jobs[:12])
    payload = CardPayload(
        template="D",
        urgency="normal",
        title=f"🔁 关键窗内重启 · {window}(北京 {now_bj:%H:%M})· {'/'.join(apps)}",
        info_lines=[
            f"检出 pm2 app 在**禁重启窗 {window}** 内被重启:{', '.join(apps)}",
            "重启那一刻**已起跑但没跑完**的 job(它们不会被补跑):",
            killed_line,
            "⚠️ APScheduler `coalesce=True + misfire 300s` 只补**5 分钟内错过的 fire**;"
            "**被 kill 在半途的 job 不补** —— 先例:20:06:53 那次重启吃掉 20:08 主 build,靠 retry 补回来",
        ],
        guidance=[
            "1. 本卡**不拦任何操作** —— 它只让代价可见(拦是另一道会被绕过的手续)",
            "2. 若刚才那次重启是施工部署:核一下上面这些 job 今天还需不需要补跑(`job_end` 缺的那些)",
            "3. 下次尽量避开禁重启窗(北京):"
            + (
                " / ".join(f"**{w}**" for w in all_windows)
                if all_windows
                else "见 `scripts/ensure_scheduler_up._RESTART_SENSITIVE_WINDOWS_BJ`"
            ),
        ],
        project_action_block=(
            "🔁 **禁重启窗**(PLAN 8.5 · 只读判据 · 不拦)\n\n"
            "```bash\n"
            "grep job_start logs/db-$(date +%%Y%%m%%d).log | tail -20\n"
            "```\n\n"
            "判据落点:`scripts/ensure_scheduler_up.py::check_restart_in_sensitive_window`。"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


def alert_execution_voided(
    decision_id: str,
    code: str | None,
    action: str,
    holdings_action: str,
    cash_reversed: bool,
) -> None:
    """DEC-158 E1 补(2026-07-05 统一修改批)· 冲正确认卡(best-effort · 账本级操作带外凭证).

    void_execution 返回体已含二次验证(用户对话内当场可见)· 本卡=飞书留痕(账本被改动
    的独立凭证 · 事后可查)· 失败不冒泡(void 主事务已 commit · 卡只是通知)。
    """
    alert_key = f"execution_voided:{decision_id}"
    if not _should_send(alert_key):
        return
    payload = CardPayload(
        template="B",
        urgency="normal",
        title=f"↩️ 成交冲正确认 · {code or '?'} {action}",
        info_lines=[
            f"decision_id: {decision_id}",
            f"holdings: {holdings_action}",
            f"cash 反向回补: {'✅ 已回补' if cash_reversed else '无 cash 行(未记过账)'}",
            "冲正档案: logs/void_archive/(冲正前快照)· decisions 行标 voided 不删",
        ],
        guidance=[
            "执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332);记错的成交要更正在作战台说(作战台的应急更正)",
            "对账: query_cash_ledger 看反向行 · list_active_holdings 看重算后持仓",
        ],
        project_action_block=(
            "↩️ **冲正已完成 · 无需操作**(本卡为账本变更带外凭证)\n\n"
            "如需更正:在作战台说(作战台的应急更正 · 同一账本)。"
        ),
    )
    _safe_send(payload, alert_key)


def _should_send_with_window(alert_key: str, *, window_sec: int) -> bool:
    """节流 · 自定义窗口(默认 alert 1h · anomaly 用 600s)· 跨进程持久(见 _throttle_check)"""
    return _throttle_check(alert_key, window_sec)


def alert_postflight_consecutive_fail(*, task_id: str, dates: list[str]) -> None:
    """⚙️ P2-3②(2026-07-19)· postflight 终评 FINAL 行连续 FAIL ≥3 交易日升级卡 · 每日≤1 张/task.

    真因(verify_v4 P2-3):endgame 07-13/14/16/17 四天全 FAIL[required_calls] · 遥测行只 append
    无消费方 · 无任何升级/接管机制。治本:pusher 终评(P2-2 FINAL 行)后判连续 FAIL(按交易日 ·
    周末无行不算断)· 达 3 天 → 本卡。独立标题(与「⛔ 漏斗 watchdog 环断」/「⏳ 会话卡死」区分 ·
    卡量叠加时不混淆)· normal 灰卡:任务在产出在推送 · 只是质检项连续多日不达标(修 spec /
    收尾时序问题 · 非漏斗断)。节流走 DEC-160 范式(per-day-per-task key + 24h 窗)。
    DEC-142 非阻断纪律:升级卡是提醒不是拦截。
    """
    bj_today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    alert_key = f"postflight_final_fail:{bj_today}:{task_id}"
    if not _should_send_with_window(alert_key, window_sec=86400):
        return
    payload = CardPayload(
        template="D",
        urgency="normal",
        title=f"⚙️ postflight 连续 FAIL · {task_id}",
        info_lines=[
            f"`{task_id}` 终评(FINAL 行)连续 {len(dates)} 个交易日 FAIL:{' / '.join(dates)}",
            "语义:任务在产出在推送(非环断)· 但质检项(required_calls/kb/checklist…)持续不达标",
            "查明细:var/cowork_outputs/_postflight_telemetry.log 该 task 各日最后一行 FINAL 段",
        ],
        guidance=[
            "FAIL[required_calls] 连续多日:核该任务 spec 的 calls json 收尾时序(§17.4)是否被烧预算跳过",
            "FAIL[kb/checklist]:回 Cowork session 看转录 · spec 教学是否被 LLM 系统性绕过",
            "修复后次日 FINAL:PASS 即自动不再升级(连续性断)",
        ],
        project_action_block=(
            "⚙️ **postflight 连续 FAIL 升级**(P2-3② · 每日≤1 张/task)\n\n"
            "```bash\n"
            f"grep '{task_id}' var/cowork_outputs/_postflight_telemetry.log | tail -10\n"
            "```"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


def alert_output_naming_anomaly(*, file_name: str, parsed_task: str) -> None:
    """📛 P1-3批C(2026-07-19)· 文件名契约 canary 软告警 · 每日≤1 张(DEC-160 节流范式).

    pusher 解析不出已知 task_id 的 .md(排除 DIAGNOSTIC_*/中文名杂文件)= 命名契约漂移前兆
    (07-14 型下划线漂移当时 5 天无人知 · 本 canary 让第三种漂移形态当日即响)。normal 灰卡 ·
    卡照推不拦(红线 9)· 只提醒契约面失守。
    """
    bj_today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    alert_key = f"output_naming_anomaly:{bj_today}"
    if not _should_send_with_window(alert_key, window_sec=86400):
        return
    payload = CardPayload(
        template="D",
        urgency="normal",
        title="📛 产物文件名契约漂移 canary",
        info_lines=[
            f"首个样本:`{file_name}`(解析出 task=`{parsed_task}` · 非已知任务)",
            "canonical 契约:<task>-YYYYMMDD-HHMM.md(Layer1 stub 教学行 · P1-3 批A)",
            "疑 stub Write 教学行又丢/LLM 漂移第三种命名形态 · 该文件遥测/v8 闸/watchdog 恐失配",
            "本卡每日最多 1 张 · 同日更多样本看 telemetry log 的 UNKNOWN_TASK 行",
        ],
        guidance=[
            "核 Layer1 stub:C:/Users/you/Documents/Claude/Scheduled/<task>/SKILL.md 末行 Write 教学",
            "grep UNKNOWN_TASK var/cowork_outputs/_postflight_telemetry.log 看当日全部样本",
        ],
        project_action_block=(
            "📛 **命名契约 canary**(P1-3批C · 每日≤1 张)\n\n"
            "```bash\n"
            "grep UNKNOWN_TASK var/cowork_outputs/_postflight_telemetry.log | tail -5\n"
            "```"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


def _guard_state_path() -> Path:
    return _state_dir() / "guard_unprotected_state.json"


def _guard_state_changed(current: set[str]) -> tuple[bool, set[str], set[str]]:
    """§2.B 状态变化门 · 返 (是否变化, 新增集, 已修复集)· 🔴 fail-open:读失败按「变化」照推."""
    prev: set[str] = set()
    path = _guard_state_path()
    try:
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("items"), list):
                prev = {str(x) for x in loaded["items"]}
    except (OSError, ValueError, TypeError):
        return True, current, set()  # 读不出上次状态 = 按变化处理(宁推勿漏)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.parent / (path.name + ".tmp")
        tmp.write_text(json.dumps({"items": sorted(current)}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        logger.debug(f"alert · guard 状态门落盘失败(fail-open)· {type(e).__name__}: {e}")
    return current != prev, current - prev, prev - current


def alert_position_guard_unprotected(rows: list[dict[str, Any]]) -> None:
    """⚠️ DEC-173 §4.3 连带必办项(2026-08-08 · 用户拍板 hard ratchet 时点名要求)·
    「保护位已击穿 · 无腿在位」运维卡(空则不发).

    为什么必须有这张卡:hard ratchet(击穿后不再重挂)把「该仓没有机器保护腿」从异常变成
    **常态分支**,而「无保护」是**看不见的** —— ISSUE-15(某股 14% 仓零保护)整整
    没人发现就是这个原因。不同批做 = 把 ISSUE-15 复制到 XXXXXX / XXXXXX 上。
    卡只报事实与去处,不替人决定(哲学1)。

    §2.B 状态变化门(2026-08-21 · R4「全表最被低估的一张」):
    - (code, reason) 集合与上次**不同**(新裸奔 / 已修复)→ 即时 urgent(§2.A 修渲染后真红)
    - 集合**不变** → 落 digest_only(18:20 日报列出「仍无保护第 N 天」)——
      同一事实每天一张 urgent 只会训练人忽略它,而它恰是最不该被忽略的一张。
    """
    if not rows:
        # 全部恢复保护也是状态变化 → 推一张「已全部恢复」不值一张即时卡,写进状态文件即可
        # (下次再出现裸奔时,变化门会因集合从空变非空而即时推)。
        # 2026-08-21 复核补:从「有裸奔」变「全清」时落一行 digest_only 台账 —— 18:20 日报
        # 可见「已全部恢复」,否则修复完成态在任何载体上都看不见(零即时卡不变)。
        changed, _added, resolved = _guard_state_changed(set())
        if changed and resolved:
            from src.core.time_utils import today_cn

            _persist_alert_attempt(
                CardPayload(
                    template="F",
                    urgency="normal",
                    title="持仓保护已全部恢复",
                    info_lines=[f"此前裸奔项已全部恢复保护:{', '.join(sorted(resolved))}"],
                    guidance=["无需动作 · 信息留痕(18:20 日报可见)"],
                    project_action_block="ℹ️ 状态恢复留痕 · 不进 Project · 无需执行任何命令",
                ),
                f"guard_all_clear:{today_cn().isoformat()}",
                "digest_only",
                None,
            )
        return
    current = {f"{r.get('code')}:{r.get('reason')}" for r in rows}
    # ⚠️ 已知顺序边(2026-08-21 复核标注 · 不重构):状态门在 _should_send 节流**之前**消费并
    # 前进状态 —— 同一自然日第二次调用(仅手动重跑会发生;job 每日 19:05 单 fire)且集合恰在
    # 两次之间变化时,该变化被节流拦卡、次日按「不变」进 digest。触发条件极窄且偏差方向是
    # 「少一张即时卡、信息仍在日报」,重构状态写入时序的回归风险大于收益。
    changed, added, resolved = _guard_state_changed(current)
    alert_key = f"guard_unprotected:{datetime.now(timezone(timedelta(hours=8))).date().isoformat()}"
    if not _should_send(alert_key):
        return
    # 🔴 DEC-213 §1.3 / PLAN 4.8(2026-09-03)· `ratchet_blocked` 这一类**已随
    #   hard ratchet 一起撤销**(拍板 DEC-210 B-1:击穿后照常重挂 · 退让留痕 retreat_log)。
    #   键留着是给**历史行**用的(旧日报/旧回执还带它);新回执不会再产生它。
    #   ⚠️ 文案必须跟着改 —— 一张说「hard ratchet 不再重挂」的卡在机制撤销后就是在骗人。
    reason_zh = {
        "ratchet_blocked": "(已退役分类 · 历史行)保护位被击穿 · 旧 hard ratchet 不再重挂",
        "no_armed_leg": "无 armed 保护腿(fired 未处置 / 已撤防 / 历史遗留)· **击穿已可重挂**",
        "no_data": "缺峰值 / ATR20 / 成本 · 本轮诚实跳过(算不出就不猜一个数)",
    }
    lines = []
    for r in rows[:10]:
        extra = ""
        if r.get("floor") is not None:
            extra = (
                f" · 本周期地板 {r.get('floor')}(自 {r.get('floor_since')})"
                f" vs 候选 {r.get('candidate')} · 差 {r.get('shortfall_pct')}%"
            )
        lines.append(
            f"{r.get('code')} · {reason_zh.get(str(r.get('reason')), r.get('reason'))}{extra}"
        )
    if len(rows) > 10:
        lines.append(f"……共 {len(rows)} 只")
    delta_line = ""
    if changed and (added or resolved):
        parts = []
        if added:
            parts.append(f"新增裸奔 {'、'.join(sorted(x.split(':')[0] for x in added))}")
        if resolved:
            parts.append(f"已恢复保护 {'、'.join(sorted(x.split(':')[0] for x in resolved))}")
        delta_line = "🔄 较上次变化:" + " · ".join(parts)
    payload = CardPayload(
        template="F",
        urgency="urgent",
        title=f"🛡️ {len(rows)} 只持仓当前无机器保护腿(DEC-213 §1.3)",
        info_lines=[
            "以下持仓(三轨退役后新仓按 swing 口径 · 历史 core / t1 行除外)**没有 armed 保护腿**,且全 armer 面也查不到活的下行保护腿:",
            *lines,
            *([delta_line] if delta_line else []),
            # 🔴 DEC-213 §1.3 / PLAN 4.8 · 口径改判 ⇒ 这句话必须跟着改:
            #   hard ratchet 撤销后「无保护」**不再是设计如此**,它现在只可能是数据面的洞。
            "🔴 **不再是「设计如此」**:hard ratchet 已随 DEC-210 B-1 改判,击穿后 "
            "position_guard 会照常重挂(退让留痕 retreat_log)⇒ 此刻仍无腿 = "
            "**峰值/ATR/成本缺数据,或 fired 未处置** · 每一条都该当天查,"
            "当晚持仓法庭仍需逐只出终态。",
        ],
        guidance=[
            "持仓法庭(段 A):对每只 breached_no_leg 三选一 —— ①显式裁决重挂更低位(写明理由)"
            "②减仓/清仓 ③认定该仓不需机器保护(如已转 core 轨)· 禁「今天先这样」",
            "读侧真值:list_active_holdings / get_holding 返 guard.status='breached_no_leg'",
        ],
        project_action_block=(
            "🛡️ **无保护腿**(DEC-173 §4.3)\n\n"
            "进 Claude Code「投研对话」(Code 标签页新会话说「开投研对话」) · 输入「持仓法庭:对 "
            + "、".join(str(r.get("code", "")) for r in rows[:8])
            + " 的无保护腿出终态(get_holding 看 guard 段)」"
        ),
        priority="high",
    )
    # §2.B 状态变化门:集合不变 → digest_only(日报「仍无保护」);变化 → 即时 urgent。
    # 本 key 在 _NEVER_DIGEST_PREFIXES(通用层不管它),分流责任全在这里。
    if not changed:
        _persist_alert_attempt(payload, alert_key, "digest_only", None)
        logger.info(
            f"alert · guard_unprotected 状态未变 · 收敛 digest_only · codes={sorted(current)}"
        )
        return
    _safe_send(payload, alert_key)


def alert_guard_ladder_raised(lifts: list[dict[str, Any]]) -> None:
    """📈 保护线**由成本地板托底**的抬线通知(卡面通知半句 · 拍板② 沿用).

    🔴 DEC-213 §1.3 / PLAN 4.8(2026-09-03)· 触发口径已换:原来是 P-1 浮盈阶梯
    (+15%→保本 / +25%→锁+10% / 每+10% 抬一档),那套阶梯**已被 ATR trailing 替代**;
    现在推本卡的情形是「ATR trailing 还在成本下方 ⇒ 保护位被**成本地板**顶上来」
    (DEC-213 §1.3「保护位 ≥ 成本」)。函数名保持不变以免动 12 处调用面与告警登记,
    **文案按现口径写** —— 名字旧不要紧,卡上印的字必须是真的。
    normal(不是执行事件 · 抬的是保护线不是卖出令)· 每日 ≤1 张。
    """
    if not lifts:
        return
    alert_key = f"guard_ladder:{datetime.now(timezone(timedelta(hours=8))).date().isoformat()}"
    if not _should_send(alert_key):
        return
    lines = []
    for x in lifts[:10]:
        cost = x.get("cost")
        peak = x.get("peak")
        gain = f"{(float(peak) / float(cost) - 1) * 100:+.1f}%" if cost and peak else "?"
        kind = "首武装" if x.get("kind") == "arm" else "上移"
        lines.append(
            f"{x.get('code')} · 峰值浮盈 {gain} → **成本地板** {x.get('ladder_floor')} 托底 · "
            f"保护腿{kind}至 **{x.get('to_value')}**(ATR trailing 仍在成本下方)"
        )
    payload = CardPayload(
        template="F",
        urgency="normal",
        title=f"📈 浮盈阶梯抬线 · {len(lifts)} 只保护腿上移(P-1)",
        info_lines=[
            "浮盈阶梯(P-1 · 2026-08-21 拍板)按峰值浮盈自动抬高保护腿:",
            *lines,
            "档位:+15%→保本 / +25%→锁+10% / 每+10% 再抬一档 · 只升不降(hard ratchet 同向)",
            "机器抬的是**保护线**不是卖出令 —— 跌破即到价,先交执行官裁;执行官没裁 ⇒ 机器照这条腿代卖(DEC-332 / DEC-334)",
        ],
        guidance=[
            "无需即时动作 · 庭可否决/改档(当晚持仓法庭段 A · manage_trigger 处置)",
            "推导串已写进该腿 confirm(get_holding 看 guard 段可复核公式与输入值)",
        ],
        project_action_block=(
            "📈 **阶梯抬线通知**(P-1 · 每日 ≤1 张)· 复核:进 Claude Code「投研对话」(Code 标签页新会话说「开投研对话」)"
            "Project · 输入「复核浮盈阶梯:list_trigger_ledger armed_by=position_guard」"
        ),
        priority="high",
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


# 🪦 DEC-338 最后一轮清扫:`alert_executable_flagged_by_direction`(方向 alert ⇒ executable 买入腿留痕卡 ·
#    `exec_flagged_direction:<日>`)无调用方(方向健康作业那一路已废止 · 夜里不再挂买入执行腿)⇒ 删。


def alert_trigger_merge_candidates(candidates: list[dict[str, Any]]) -> None:
    """DEC-161 B5(2026-07-11)· 跨 armer 同码同向合并提醒(每日 1 张 · 提醒不撤防 · 通胀治理)."""
    if not candidates:
        return
    alert_key = f"trigger_merge:{datetime.now(timezone(timedelta(hours=8))).date().isoformat()}"
    if not _should_send(alert_key):
        return
    lines = [
        f"{c.get('name')}({c.get('code')})· {c.get('trigger_type')} · 武装方 "
        f"{'/'.join(c.get('armers') or [])}"
        for c in candidates[:10]
    ]
    if len(candidates) > 10:
        lines.append(f"……共 {len(candidates)} 组")
    payload = CardPayload(
        template="D",
        urgency="low",
        title=f"🔗 触发器合并提醒 · {len(candidates)} 组同码同向多武装方(DEC-161 B5)",
        info_lines=[
            "以下 code+方向被多个武装方各挂一条(同码同向重复 · 通胀源)· 建议夜链庭(段 C 预案)或作战台 `manage_trigger disarm` 合并保最新锚:",
            *lines,
        ],
        guidance=[
            "B2 幂等保证同 armer 唯一 · 跨 armer 重复由此提醒(不自动合并 · 夜链庭 / 作战台处置)",
            "合并:保最优/最新一条 · 余下 manage_trigger disarm(理由落账)",
        ],
        project_action_block=(
            "🔗 触发器合并提醒(DEC-161 B5 通胀治理)· 夜链庭 / 作战台复核同码同向重复武装 · 保最新锚"
        ),
        priority="normal",
    )
    _safe_send(payload, alert_key)


# 🪦 `alert_executable_cap_demotion`(DEC-163 批 3「executable 上限 12 满 ⇒ 降级 advisory 必推卡」)于 2026-10-14 随
#    `trigger_ledger.EXECUTABLE_ARMED_CAP` 退役(DEC-287 接缝补丁 ① · W1-B)成死码,W1-E E.12 删除:唯一调用点
#    `trigger_ledger._arm_one` 的第二道降级分支已先删(那里留墓碑)。`exec_cap_demoted` 前缀仍留在
#    `_DIGEST_ONLY_PREFIXES`(防御:旧卡 / 旧键若有残留路径进日报不进即时流)。函数体见 git 历史。


# 🔴 A3 · `alert_executable_demoted_by_phase`(DEC-163 批 3 相位降档说明卡)已于
#    2026-08-21 随降档机制整链退役(DEC-198 · PLAN-2026-08-20 §3.2)。
#    `exec_demoted_phase` 前缀保留在 `_DIGEST_ONLY_PREFIXES`(防御:若有残留调用路径,
#    卡进日报不进即时流)。函数体见 git 历史。


def reset_throttle_for_test() -> None:
    """测试 teardown · 清节流状态(内存 + .state 持久)+ 连续失败计数(生产禁调)"""
    global _consecutive_failures
    with _lock:
        _last_alert_at.clear()
        _consecutive_failures = 0
    with contextlib.suppress(OSError):
        _throttle_marker_path().unlink(missing_ok=True)


__all__ = [
    "alert_anomaly_intraday",
    "alert_daily_fetch_health",
    "alert_data_source_all_failed",
    "alert_guard_ladder_raised",
    "alert_execution_voided",
    "alert_instructions_drift",
    "alert_job_soft_fail",
    "alert_mcp_unhealthy",
    "alert_night_chain_status",
    "alert_output_naming_anomaly",
    "alert_pg_unreachable",
    "alert_postflight_consecutive_fail",
    "alert_regime_history_gap",
    "alert_restart_in_key_window",
    "alert_scheduler_dead",
    "alert_scheduler_self_healed",
    "alert_trigger_merge_candidates",
    "reset_throttle_for_test",
]
