"""夜链状态(DEC-218 D4 · 六看门收一 · 0-LLM · 08:50 一张 D 类卡 + 18:20 日报接)

## 它接替什么(§4.2 · 全部已删)

`council_final_state_guard` 04:30(写假终态)· `memo_batch_trigger`(半成品叫醒下游)·
`expected_set_check` 05:10 · `cowork_stuck_watchdog` · `cowork_death_scan` ·
`cowork_makeup_checklist` · `cowork_morning_watchdog` · `cowork_endgame_watchdog`。
多时槽自愈(D1)之后「卡死」「补跑清单」两个概念消失,剩下两件事:**链完成度**与**限额停摆登记**。

## 🔴 它永远不写终态

本模块只**读**三份终稿的首行、各槽的「一行退」产物、会话 json 的死因串;
`SEG_STATUS:` / `MR_STATUS:` 的 DONE 行**只能由 LLM 任务自己写**
(D14 第 4 条 · `tests/unit/test_no_fabricated_terminal_state.py` 守着这句)。
链没跑完就如实写「没跑完」——「没跑」看起来像「跑了」正是 08-02 与 09-01 两次事故的根。

## 产物合约(阶段 3 spec 按这里写 · 一处定义)

| 产物 | 路径 | 首行 |
|---|---|---|
| 终稿 | `var/cowork_outputs/<task>-<日>-final.md`(D13)· 哨兵 `-card1*.md` / 尾盘 `-plan.md` 仍兼容;`-summary.md` 已退役(2026-09-11 · 上游自 D13 起只产 `-final.md`)| 研判场 `MR_STATUS:` · 庭 `SEG_STATUS:` 各带 `ts=<ISO>`(`summary_ts_fresh` 判新鲜) |
| 一行退 | `var/cowork_outputs/_work/<task>-<庭日>-retreat-<HHMM>[-<main|retry>].md`(HHMM = 北京墙钟 · 主干两槽带槽名后缀 · 10-18) | `RETREAT: <上游未 DONE / ckpt 已 DONE / 心跳 20 分钟内有更新>` |
| ckpt | `var/cowork_outputs/_work/<task>-<庭日>-ckpt.md` | 每完成一个子代理 append 一行 `HEARTBEAT <ISO>` |

`<日>`:研判场 / 庭 = **庭日**(`court_day()` · 北京 <18:00 归昨天);哨兵 / 尾盘两槽 = **庭日次日**(执行日)。

## 槽怎么数(DEC-258 · 2026-10-02 起期望槽来自 yaml,不再反读注册表 cron)

`config/schedule_expected.yaml` 里该任务 `cron` 的小时列表 = 槽(slot_no 1 起 · 按北京时刻排序);
enabled 真值读该任务 `runner` 对应的注册表(`task_runner_registry` · Cowork / Claude Code 两套同构);
每个槽对应一个定时会话(`scheduledTaskId` = 任务名 · `createdAt` 落在槽期望时刻 ±90 分钟)。手动补跑 = slot 0。
两套调度器都会因全局并发上限**跳过**一个槽(注册表 `recordedSkips[task].at`)—— 跳过时刻与期望时刻对得上
⇒ `skipped_limit`(合法状态 · 不是 `absent` · 看门狗不推 P0);对不上就如实 `absent`,不猜。
verdict 值域见 `VERDICTS`(0222:刻意不上 DB CHECK · 读方须容未知值)。每行带 `runner`(0278)。

## 任务 ≠ 段(DEC-260 · 2026-10-02 批 1 · 夜链主干合一)

`NIGHT_TASKS` / `DAY_TASKS` 里的名字从此是**段(产物)**:谁的终稿、首行什么前缀(`TERMINAL_SPECS`)。
**槽按任务记、终稿按段核**:yaml 里任务可声明 `segments: [mainline_review, daily_council]`(合一任务 `night_chain_trunk`),
一比一任务不声明 = 自己产自己(行为与 DEC-258 前一字不差)。`task_plans()` 把两者统一成 `TaskPlan(task, segments, aux, shadow)`:
- `aux` = `retry_of` 指向它的重试槽任务(`night_chain_trunk_retry` 06:30 UTC+11)—— 它的 fire 时刻并进父任务槽列表(slot_no 顺排),
  会话按两个 taskId 都扫;账本一夜一行主槽 + 一行重试槽,**不单列任务**;
- `shadow` = 干跑影子(切换前):槽照观测、终稿看它自己 `_work/<task>-<庭日>-final.md` 的 `TRUNK_STATUS:` 行、**不进 urgent、
  看门狗不推 P0、不认领任何段**(段的产物仍由一比一任务负责,两套并行到「两夜一致再切换」)。
切换 = yaml 把 `shadow` 去掉、一比一两任务移 `ignore` + 注册表停用;本模块零改动(读方按计划走 · 铁律 31 v5 同款「读方参数化」)。

## 🪦 候选面机械核与 🧷 梯队段(W5j · 2026-11-23 退场)

原:庭收工后 08:50 卡与 18:20 日报段再核庭日 `candidate_verdict` ⊆ 候选面 / 必答面每只有决策或落选行
(`src/fetch/court_face_check.py` · N3 常驻化 + ISSUE-0823J · 2026-09-18),以及「研判场定了主攻 ∧ 庭日作战计划 `lines`
为空 ⇒ 红」的梯队段(`#981` · 2026-10-20)。两段的对象都是夜里庭的买入候选与线内梯队(重大修复「夜里不再出买单」·
盘点 K23 / C24),随夜里买单退场从本卡摘掉;`court_face_check` 模块本身照留(庭收尾自检 `postflight_check` 调它的
`postflight_coverage` · 预裁 `court_prerank` 读 `parse_board` / `parse_seats`)。`build_status(with_selfcheck=True)` 只剩 🪞 自评一段(原参数名
`with_court_face`)。

## 期望集合差集(接替 `expected_set_check` 的 A 面)

只保留「基线里交易日恒有的行类,庭日归零即报」这一面;B 面(v6 新链期望)/ C 面(证据包段级)/
D 面(做T 仪表回执)随各自载体退役 —— 输入覆盖表(D10)与首夜判据(§6.2)接它们的活。
🔴 旧基线(08-20~26 旧链快照)对账的是不存在的行类 ⇒ 基线**没有 `chain: dec218` 标记就不对账**,
卡上明写「待重采」(`scripts/collect_expected_set_baseline.py`)。
「每天必有」= 基线窗 ≥ `EXPECTED_SET_MIN_BASELINE_TD` 个交易日里出现率 ≥ `EXPECTED_SET_MIN_PRESENCE`,
且不在 `NOT_DAILY_ROW_CLASSES`(事件型 · 写理由)—— 10-13 F7:原「窗内 ≥3 天」配 3 天基线窗,
有意停用的写方与事件型表天天报归零,卡自 09-25 起每个交易日假红。
另两张随代码走的名单(10-15):停写表 `src.fetch.stopped_writers.STOPPED_WRITER_TABLES`(写方 job 在册且 `enabled=False` ⇒ 不对账 · 改回启用自动回来 ·
11-16 起与 `data_vitals` 共用同一份停写口径)·
`LATE_ROW_CLASSES`(T+1 才落 ⇒ 查庭日前一交易日)—— 重采基线冲不掉它们,停用 / 晚到不必等 10 个交易日滚出基线窗。
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import court_day, now_cn
from src.db.night_chain_runs import query_runs, upsert_run
from src.db.pool import db_session
from src.fetch.night_chain_jobs import _is_council_night, summary_ts_fresh
from src.fetch.stopped_writers import stopped_writer_tables, task_stopped_products
from src.scheduler.funnel_jobs import _COWORK_BJ_TZ, _cron_dow_matches
from src.scheduler.registry import scheduled_job
from src.scheduler.task_runner_registry import (
    DEFAULT_RUNNER,
    RUNNER_COWORK,
    RUNNERS,
    Expected,
    load_expected,
    read_registry,
    recorded_skips,
    scan_scheduled_sessions,
)

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = _ROOT / "var" / "cowork_outputs"
BASELINE_PATH = _ROOT / "config" / "expected_set_baseline.json"
#: 基线必须带的链标记 —— 没有它 = 旧链快照,不对账(卡上写「待重采」)
BASELINE_CHAIN = "dec218"

# 🔴 期望集合「每天必有」判据(10-13 盯盘 F7 · 判据五件登记 `constant_registry`)
#    原判据 = 基线窗内 ≥3 个交易日有写入,而基线窗只有 3 个交易日(09-08~10)⇒ 两病叠加:
#    ① 之后有意停用的写方(09-25 job 审计停的 4 个 intraday_analysis 写方 · DEC-283 后只在出指令时写的上午场)
#       永远在「必有」名单;② 不定期 / 事件型表(月度宏观 · 分红公告 · 股票表更新 · 保护腿武装)3 天里碰巧天天有
#       ⇒ 08:50 夜链状态卡自 09-25 起每个交易日 🔴「有断点」(7~9 项 · 名单大同小异),真断点被淹没(DEC-196 死法)。
#    ⇒ 窗口至少 10 个交易日 + 出现率 ≥80%(容基线窗里两天真断供:09-23/24 · 09-30 涨停池 / 概念资金流等 12 张
#       每日必写表各断两天、次日补写 —— 「N−1 天」会把它们踢出监控)+ 下面这张事件型名单显式不对账(写理由)。
#: 基线窗至少多少个交易日才对账(少于它 ⇒ 卡上写「基线太短 · 重采」· 不对账)
EXPECTED_SET_MIN_BASELINE_TD: int = 10
#: 行类在基线窗内的出现率(有写入的交易日 ÷ 窗内交易日)至少多少才算「每天必有」
EXPECTED_SET_MIN_PRESENCE: float = 0.8
#: 按设计不是每天都有写入的行类(事件型 / 不定期)—— 出现率再高也不对账;**加一行必须写为什么**
#: (这张表随代码走,重采基线不会把它冲掉;键 = 表名或「表.分类值」,与 `check_expected_set` 的 key 同形)
NOT_DAILY_ROW_CLASSES: dict[str, str] = {
    "dividend_events": "分红公告按公告日分桶 · 事件型(非分红季常有零公告日 · 10-12 实例)",
    "holder_transfer_events": "股东转让公告按公告日分桶 · 事件型(日均约 3 条)",
    "pledge_holder_latest": "表无写入时间列 ⇒ 按质押公告日分桶 · 事件型(09-14~30 基线样本外对 10-08/09/12 连报归零 · 写方 17:35 每天照跑)",
    "main_business_segment": "主营构成随财报 / 公司资料更新才写 · 事件型",
    "financial_statements": "财报随披露季写 · 事件型",
    "china_macro_monthly": "月度宏观 · 一月一批(09-08 一次进 2,655 行)",
    "stocks": "updated_at 只在新股 / 改名 / 退市时动 · 事件型",
    "trigger_ledger.position_guard": "保护位腿只在新仓或保护位上移时武装 · 无新高的日子本来就 0(10-12 实例)",
    "trigger_ledger.research_court": "庭当夜挂研究腿才有 · 事件型",
    "event_inbox.position_move": "持仓异动才写 · 事件型",
    "trade_plans.opportunity_court": "机会法庭出买单才写 · 事件型",
    "alert_history.H": "执行官到价 / 裁定卡(desk_arrival / desk_verdict)· 无到价的日子 0",
    "decisions.endgame_plan_am": "DEC-283 起上午场只在出指令时写决策 · 事件型",
    "decisions.endgame_plan": "DEC-283 起下午场只在出指令时写决策 · 事件型",
    "pending_work": "会话登记待办才写 · 事件型",
    "reflections": "庭有失败案例要反思才写 · 事件型",
    "decisions.daily_council": (
        "DEC-338 起庭夜里不出买单,只在持仓法庭有裁决要落时写决策 · 事件型(庭日 11-25 实例:夜链跑完、0 行);"
        "表上没有庭日列,按 created_at 数到的又是前一夜的行(台账 #1298)⇒ 不对账;每只持仓有没有被答由作战计划写口的持仓剧本覆盖核守"
    ),
}
LATE_ROW_CLASSES: dict[str, str] = {
    "margin_detail_daily": "两融明细 T+1 09:20 才落(fetch_ifind_margin_am 补今天之前缺的交易日)",
    "margin_summary_daily": "两融汇总 T+1 09:20 才落(同一 job 同一批)",
}
#: 🔴 按**数据日列**对账的表(写入时刻不等于数据日 ⇒ 按 `created_at` 数会把「这天的数在」数成 0)· 键 = 表名 ·
#:    值 = (数据日列, 为什么)· **加一行必须写为什么**(10-27 18:20 日报 · 庭日 10-26「行类归零 3/99」里两类是这一型):
DATA_DAY_ROW_CLASSES: dict[str, tuple[str, str]] = {
    "market_mainline_daily": (
        "trade_date",
        "DEC-306 起研判场收工后 01:1x `rebuild_after_rulings` 整日替换庭日的页 ⇒ 行的 created_at 全落次日"
        "(10-26 页 11 行 created 10-27 01:15)· 每个庭日按 created_at 都是 0",
    ),
    "futures_basis_daily": (
        "snapshot_date",
        "晨班 06:30 写上一交易日;周五的数在周末停机补跑里写(DEC-290 · 10-23 的 54 行 created 10-25)"
        "⇒ 周一庭日按 created_at 恒 0(10-19 / 10-26 两张卡实证)",
    ),
    # 🔴 台账 #1298(2026-11-26):夜链 11-01 起在庭日**次日** 00:10 之后才跑 ⇒ 下面五类按 created_at / recorded_at
    #    数到的是**前一夜**的行(11-10 ~ 11-24 十张卡:报不报归零与「前一夜有没有开庭」逐日对得上,与当夜无关)
    "evidence_pack_daily": (
        "trade_date",
        "证据包按庭日记、行在次日凌晨机械就绪时建(庭日 11-24 的 637 行 created 11-25 01:11)",
    ),
    "ignition_cluster_leads": (
        "trade_date",
        "与证据包同一批建(庭日 11-24 的 326 行 created 11-25 01:11)",
    ),
    "chip_persona_daily": (
        "trade_date",
        "20:03 机械班与夜里机械就绪各写一批 · 同一庭日的行横跨两个日历日(庭日 11-24:20:03 ~ 次日 01:10)",
    ),
    "mainline_scout_ledger": (
        "eval_date",
        "研判场在庭日次日凌晨写(庭日 11-24 的 23 行 created 11-25 00:31)",
    ),
    "night_chain_runs": (
        "court_day",
        "夜链槽位台账按庭日记、行在次日 00:00 之后才建(庭日 11-24 的 7 行 recorded 11-25 00:00 起)",
    ),
}
#: 🔴 按**服务日**(= 庭日的下一交易日)对账的表(台账 #1298 同族):庭日 D 的夜链在 D 之后的凌晨写「下一交易日」的行,
#:    按 created_at = 庭日 数到的是前一夜那一行 · 键 = 表名 · 值 = (服务日列, 为什么)· **加一行必须写为什么**
SERVICE_DAY_ROW_CLASSES: dict[str, tuple[str, str]] = {
    "battle_plan_daily": (
        "plan_date",
        "作战计划一天一行、按服务日记(plan_date 11-25 的行 created 11-25 01:17 = 庭日 11-24 的夜链写的)",
    ),
}


def expected_row_classes(baseline: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """基线里哪些行类算「每天必有」(纯函数)· 返 (要对账的行类, 被事件型名单跳过的 key).

    出现率 = 基线窗内有写入的交易日 ÷ 窗内交易日数;`__ALL__` 合计行不对账(分类行已覆盖)。
    """
    trading = list(baseline.get("trading_days_in_window", []))
    n_td = len(trading)
    need = EXPECTED_SET_MIN_PRESENCE * n_td
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    for rc in baseline.get("row_classes", []):
        if rc.get("class_val") == "__ALL__":
            continue
        daily = rc.get("daily", {})
        k = sum(1 for d in trading if (daily.get(d) or 0) > 0)
        if n_td == 0 or k < need:
            continue
        key = row_class_key(rc)
        if key in NOT_DAILY_ROW_CLASSES:
            skipped.append(key)
            continue
        out.append(rc)
    return out, skipped


def row_class_key(rc: dict[str, Any]) -> str:
    """行类显示键 = 表名(有分类值时「表.分类值」)· 与 `NOT_DAILY_ROW_CLASSES` 的键同形."""
    return f"{rc['table']}" + (f".{rc['class_val']}" if rc.get("class_val") else "")


#: 夜链三任务(庭日晚 → 次日晨)与白天两槽(追加拍板 ⑧ · 18:20 日报接)
NIGHT_TASKS: tuple[str, ...] = ("mainline_review", "daily_council", "overnight_sentinel")
DAY_TASKS: tuple[str, ...] = ("endgame_plan_am", "endgame_plan")
ALL_TASKS: tuple[str, ...] = NIGHT_TASKS + DAY_TASKS

#: `night_chain_runs.verdict` 值域(单一真相 · DB 侧刻意不上 CHECK)
VERDICTS: tuple[str, ...] = (
    "done",  # 终稿在且是那一晚的,本槽是最后一个活会话
    "superseded",  # 本槽没死没退没写终稿,更晚的槽收工了 ⇒ 被接上(D1 多时槽自愈的形状)
    "bailed",  # 本槽写了「一行退」(开场三问任一为退)
    "running",  # 会话活着(心跳 / lastActivity 20 分钟内)· 无终稿无退
    "silent",  # 会话停了、无终稿无退 —— 静默无产出(最毒的一类 · 与 done 长得像)
    "dead",  # 会话 json 带 error(死因串进 cause)
    "absent",  # 期望槽无会话(该 fire 没 fire)
    "pending",  # 期望时刻还没到(手动中途跑才会见到)
    "unknown",  # 会话面不可读 —— 「没查成」≠「查了没有」(铁律 43.1)
    "skipped_limit",  # 调度器因全局并发上限跳过这个槽(注册表 recordedSkips 对得上期望时刻 · DEC-258 A2 · 合法 · 不推 P0)
    "voided_carrier_incident",  # 载体事故的人工终态(09-25 自动搬云 / 10-02 唤醒补火 · 一次性脚本写 · UPSERT 不降级)
    # 🔴 2026-10-18(旧设计残留审计):期望槽在 cron 改版中被撤(09-18 v6 庭 / 哨兵多槽 · 10-13 DEC-287 C′-4 两场第二三槽与哨兵第二槽)
    #    ⇒ 改版前已登记成 pending 的行再无观测去改判,永久 pending,周表 30 日窗里被读成「缺席」· 人工终态 · UPSERT 不降级
    "slot_retired",
)
#: 跳过记录与期望时刻的匹配容差:注册表 `at` 是 daemon 判定跳过的那一刻,略晚于 cron 时刻(jitter 1~11 分钟)
SKIP_MATCH_EARLY_MIN = 5

#: D1:观测侧判活窗 —— ckpt 心跳 ∪ 会话 lastActivity 20 分钟内有更新 ⇒ 判 running(只用于状态卡,不是 LLM 会话的退场判据 · C′-4 起 HEARTBEAT 是续跑断点不是判活依据 · 两槽同时起跑另由锁文件管)
HEARTBEAT_STALE_MIN = 20
#: 会话 `createdAt` 与槽期望时刻的匹配容差(分钟)· daemon jitter 实测 1~11 分钟,留够重启迟到
SLOT_MATCH_TOL_MIN = 90

_CN = _COWORK_BJ_TZ
_HEARTBEAT_RE = re.compile(r"^\s*HEARTBEAT\s+(\S+)", re.M)
# 2026-10-18(审计 B-2):夜链主干两槽退场文件带槽名后缀 `-retreat-<HHMM>-<main|retry>.md`(同分钟两槽各退一份不撞名)
_RETREAT_HHMM_RE = re.compile(r"-retreat-(\d{2})(\d{2})(?:-[a-z_]+)?\.md$")
#: 白天两场的产物文件名不按任务名起(两个任务共用 `endgame_plan` 前缀 + 场次段)· ckpt / 一行退都按它找
#: (2026-10-11 订正:此前按 `{task}-{d}-ckpt*` 找 ⇒ 两槽心跳从没被读到;一行退不带场次 ⇒ am 的退被 pm 认领)
_DAY_FILE_STEM: dict[str, str] = {
    "endgame_plan_am": "endgame_plan-{ds}-am",
    "endgame_plan": "endgame_plan-{ds}-pm",
}


def _retreat_globs(task: str, ds: str) -> tuple[str, ...]:
    """一行退文件的 glob · 白天两场带场次段;下午场另认旧名(不带场次 · DEC-279 前的产物)."""
    if task in _DAY_FILE_STEM:
        stem = _DAY_FILE_STEM[task].format(ds=ds)
        legacy = (f"{task}-{ds}-retreat*.md",) if task == "endgame_plan" else ()
        return (f"{stem}-retreat*.md", *legacy)
    return (f"{task}-{ds}-retreat*.md",)


@dataclass
class TerminalSpec:
    """一份终稿在哪、首行怎么判(过渡期两种命名并列 · 新名在前)."""

    globs: tuple[str, ...]
    status_prefix: str | None  # None = 只看存在
    on_next_day: bool  # True = 文件名用庭日次日(哨兵 / 尾盘)


TERMINAL_SPECS: dict[str, TerminalSpec] = {
    "mainline_review": TerminalSpec(("mainline_review-{d}-final.md",), "MR_STATUS:", False),
    "daily_council": TerminalSpec(("daily_council-{d}-final.md",), "SEG_STATUS:", False),
    "overnight_sentinel": TerminalSpec(
        ("overnight_sentinel-{d}-final.md", "overnight_sentinel-{d}-card1*.md"), None, True
    ),
    "endgame_plan_am": TerminalSpec(("endgame_plan-{d}-am-final.md",), None, True),
    "endgame_plan": TerminalSpec(
        ("endgame_plan-{d}-final.md", "endgame_plan-{d}-plan.md"), None, True
    ),
    # DEC-260 · 合一任务自己的收工行(`_work/` 里 · 推送器不扫):干跑影子期按它判 done;切换后由两段终稿判,这行只作佐证
    "night_chain_trunk": TerminalSpec(
        ("_work/night_chain_trunk-{d}-final.md",), "TRUNK_STATUS:", False
    ),
}


@dataclass(frozen=True)
class TaskPlan:
    """一条要观测的任务 · 它产哪些段 · 挂着哪些重试槽 · 是不是干跑影子(DEC-260)."""

    task: str
    segments: tuple[str, ...]
    aux: tuple[str, ...] = ()
    shadow: bool = False


def task_plans(
    products: tuple[str, ...], crons: dict[str, dict[str, Any]] | None
) -> list[TaskPlan]:
    """产物清单 + 期望表 → 观测计划(纯函数).

    顺序 = 产物顺序:每个产物找它的生产任务(期望表里非影子、非重试、`segments` 含它的任务;没有 ⇒ 同名一比一),
    同一生产任务只出现一次(它名下的产物按产物顺序收齐);影子任务追加在末尾(`segments=()` · 不认领产物)。
    `crons=None`(期望表读不到)⇒ 全部一比一(与 DEC-258 前同形)。
    """
    crons = crons or {}
    plans: list[TaskPlan] = []
    seen: set[str] = set()

    def _aux(parent: str) -> tuple[str, ...]:
        return tuple(sorted(n for n, c in crons.items() if c.get("retry_of") == parent))

    for p in products:
        if p in seen:
            continue
        producer = next(
            (
                n
                for n, c in crons.items()
                if not c.get("shadow") and not c.get("retry_of") and p in (c.get("segments") or ())
            ),
            None,
        )
        if producer is None:
            plans.append(TaskPlan(p, (p,), _aux(p)))
            seen.add(p)
            continue
        segs = tuple(x for x in products if x in (crons[producer].get("segments") or ()))
        plans.append(TaskPlan(producer, segs, _aux(producer)))
        seen.update(segs)
    for n, c in crons.items():
        if c.get("shadow") and not c.get("retry_of"):
            plans.append(TaskPlan(n, (), _aux(n), shadow=True))
    return plans


@dataclass
class SlotObs:
    task: str
    slot_no: int
    expected_at: datetime | None
    verdict: str
    session_id: str | None = None
    fired_at: datetime | None = None
    last_activity: datetime | None = None
    heartbeat_last: datetime | None = None
    bail_reason: str | None = None
    final_path: str | None = None
    cause: str | None = None
    error: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)
    runner: str | None = None  # 哪套调度器(0278 · `task_runner_registry.RUNNERS`)


# ────────────────────────────── 日期与窗口 ──────────────────────────────


def report_court_day(now: datetime | None = None) -> date:
    """本次汇报的是哪个庭日的链 · 18:00 前 = `court_day()`;18:00 后 = 昨晚那条(今晚的还没开)."""
    n = now or now_cn()
    d = court_day(n)
    return d - timedelta(days=1) if n.hour >= 18 else d


def task_window(task: str, court_d: date) -> tuple[datetime, datetime]:
    """该任务在庭日 D 的会话窗(北京):夜链 [D 18:00, D+1 12:00) · 白天两场 [D+1 08:30, D+1 15:30).

    DEC-279(2026-10-11 · 盘中作战台常驻):上午场 08:40 起跑(应用起跑延迟后约 08:50 开场 · 09:15 竞价前完成冷启动)
    ⇒ 窗起点从 09:00 提到 08:30,否则 08:50 的会话落在窗外、上午场被判「未注册」且看门狗永不报(漏报)。
    """
    d0 = datetime.combine(court_d, datetime.min.time(), tzinfo=_CN)
    if task in DAY_TASKS:
        return d0 + timedelta(days=1, hours=8, minutes=30), d0 + timedelta(
            days=1, hours=15, minutes=30
        )
    return d0 + timedelta(hours=18), d0 + timedelta(days=1, hours=12)


def file_day(task: str, court_d: date) -> date:
    """产物文件名用的日期:研判场 / 庭 = 庭日;哨兵 / 尾盘 = 庭日次日."""
    spec = TERMINAL_SPECS.get(task)
    return court_d + timedelta(days=1) if (spec and spec.on_next_day) else court_d


# ────────────────────────────── 终稿 / 一行退 / 心跳 ──────────────────────────────


def terminal_state(
    task: str, court_d: date, *, outputs_dir: Path = OUTPUTS_DIR
) -> tuple[bool, Path | None, str]:
    """终稿在不在、是不是那一晚的 · 返 (fresh, path, why)· 判据本体 = `summary_ts_fresh`."""
    spec = TERMINAL_SPECS.get(task)
    if spec is None:
        return False, None, f"{task} 无终稿合约"
    d = file_day(task, court_d).strftime("%Y%m%d")
    whys: list[str] = []
    for g in spec.globs:
        for p in sorted(outputs_dir.glob(g.format(d=d))):
            if spec.status_prefix is None:
                return True, p, p.name
            fresh, why = summary_ts_fresh(p, court_d, status_prefix=spec.status_prefix)
            if fresh:
                return True, p, why
            whys.append(why)
    return False, None, (" / ".join(whys) if whys else "终稿不存在")


def retreat_files(
    task: str, court_d: date, *, outputs_dir: Path = OUTPUTS_DIR
) -> list[tuple[datetime | None, str, Path]]:
    """「一行退」产物 · 返 [(北京时刻 · 由文件名 HHMM 或 mtime, 首行, path)]."""
    d = file_day(task, court_d)
    ds = d.strftime("%Y%m%d")
    out: list[tuple[datetime | None, str, Path]] = []
    for base in (outputs_dir / "_work", outputs_dir):
        for p in sorted(p for g in _retreat_globs(task, ds) for p in base.glob(g)):
            when: datetime | None = None
            m = _RETREAT_HHMM_RE.search(p.name)
            if m:
                hh, mm = int(m.group(1)), int(m.group(2))
                spec = TERMINAL_SPECS.get(task)
                run_day_named = task in DAY_TASKS or bool(spec and spec.on_next_day)
                day = d if (run_day_named or hh >= 18) else d + timedelta(days=1)
                when = datetime.combine(day, datetime.min.time(), tzinfo=_CN).replace(
                    hour=hh, minute=mm
                )
            else:
                try:
                    when = datetime.fromtimestamp(p.stat().st_mtime, tz=_CN)
                except OSError:
                    when = None
            try:
                first = next(
                    (
                        ln.strip()
                        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()
                        if ln.strip()
                    ),
                    "",
                )
            except OSError:
                first = ""
            out.append((when, first[:300], p))
    return out


def heartbeat_last(task: str, court_d: date, *, outputs_dir: Path = OUTPUTS_DIR) -> datetime | None:
    """ckpt 里最后一行 `HEARTBEAT <ISO>`(找不到 / 解析不出 ⇒ None · 不猜)."""
    return heartbeat_last_on(task, file_day(task, court_d), outputs_dir=outputs_dir)


def heartbeat_last_on(
    task: str, file_d: date, *, outputs_dir: Path = OUTPUTS_DIR
) -> datetime | None:
    """同 `heartbeat_last`,但直接给产物文件日(白天两场 = 交易日当天 · 14:48 卡三判「下午场在不在」用)."""
    ds = file_d.strftime("%Y%m%d")
    best: datetime | None = None
    stem = _DAY_FILE_STEM.get(task, task + "-{ds}").format(ds=ds)
    for g in (f"_work/{stem}-ckpt*.md", f"{stem}-ckpt*.md", f"{stem}.ckpt.md"):
        for p in outputs_dir.glob(g):
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for m in _HEARTBEAT_RE.finditer(text):
                try:
                    ts = datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
                except ValueError:
                    continue
                ts = ts.astimezone(_CN) if ts.tzinfo else ts.replace(tzinfo=_CN)
                if best is None or ts > best:
                    best = ts
    return best


# ────────────────────────────── Layer 2 槽 · 会话 ──────────────────────────────


def read_expected_crons(expected: Expected | None = None) -> dict[str, dict[str, Any]] | None:
    """{task: {cron, enabled, runner, registry}} · 期望表读不到返 None(「没查成」要能分辨 · 不返空 dict).

    DEC-258:**cron 来自 `schedule_expected.yaml`**(单一真相),`enabled` 读该任务 runner 的注册表;
    注册表读不到 ⇒ `enabled=None` + `registry='unreadable'`(期望槽照算 —— 时刻表是我们自己定的,
    注册表只答「它还开着没」);任务不在注册表 ⇒ `registry='unregistered'`。
    """
    try:
        exp = expected if expected is not None else load_expected()
    except Exception as e:  # noqa: BLE001 · 期望表读不到 = 配置事故,如实返 None
        logger.warning(f"night_chain_status · 期望表读不到 · {type(e).__name__}: {e}")
        return None
    regs_by_runner = {r: read_registry(r) for r in RUNNERS}
    out: dict[str, dict[str, Any]] = {}
    for name, et in exp.tasks.items():
        regs = regs_by_runner.get(et.runner)
        if regs is None:
            registry, enabled = "unreadable", None
        elif name not in regs:
            registry, enabled = "unregistered", False
        else:
            registry, enabled = "ok", regs[name].enabled
        out[name] = {
            "cron": et.cron or "",
            "enabled": enabled,
            "runner": et.runner,
            "registry": registry,
            # DEC-260 · 任务 → 段 / 影子 / 重试槽(`task_plans` 读)
            "segments": list(et.segments),
            "shadow": et.shadow,
            "retry_of": et.retry_of,
        }
    return out


def read_layer2_crons(reg_path: Path | None = None) -> dict[str, dict[str, Any]] | None:
    """兼容名(2026-10-02 前的读法)· 现 = `read_expected_crons()`;`reg_path` 已无意义(cron 不再反读注册表)."""
    return read_expected_crons()


def _expand_hours(field_s: str) -> list[int] | None:
    """cron 小时字段 → 小时列表 · `*` / 步长写法返 None(夜链槽必须是显式列表)."""
    hours: list[int] = []
    for part in field_s.split(","):
        part = part.strip()
        if not part or part in ("*", "?") or "/" in part:
            return None
        if "-" in part:
            a, _, b = part.partition("-")
            try:
                hours.extend(range(int(a), int(b) + 1))
            except ValueError:
                return None
        else:
            try:
                hours.append(int(part))
            except ValueError:
                return None
    return sorted(set(hours))


def cron_fires_in_window(
    cron: str, start_bj: datetime, end_bj: datetime, *, local_tz: tzinfo | None = None
) -> list[datetime]:
    """一条 Layer 2 cron(机器本地墙钟 · DEC-157 TZ-02)在北京窗 [start, end) 内的 fire 时刻 · 升序.

    `local_tz=None` = 机器本地时区(与 Cowork daemon 一致);测试注入固定 offset 保确定性。
    """
    fields = (cron or "").split()
    if len(fields) < 5:
        return []
    minute_s, hour_s, _dom, _mon, dow_s = fields[:5]
    hours = _expand_hours(hour_s)
    try:
        minute = int(minute_s)
    except ValueError:
        return []
    if hours is None:
        return []
    tz = local_tz if local_tz is not None else datetime.now().astimezone().tzinfo
    lo = start_bj.astimezone(tz).date() - timedelta(days=1)
    hi = end_bj.astimezone(tz).date() + timedelta(days=1)
    out: list[datetime] = []
    d = lo
    while d <= hi:
        if _cron_dow_matches(dow_s, d.isoweekday() % 7):
            for h in hours:
                try:
                    local_dt = datetime(d.year, d.month, d.day, h, minute, tzinfo=tz)
                except ValueError:
                    continue
                bj = local_dt.astimezone(_CN)
                if start_bj <= bj < end_bj:
                    out.append(bj)
        d += timedelta(days=1)
    return sorted(out)


def scan_sessions(
    task: str,
    start_bj: datetime,
    end_bj: datetime,
    *,
    base: Path | None = None,
    runner: str | None = None,
) -> list[dict[str, Any]] | None:
    """该任务在窗内的定时会话(按 createdAt 升序)· 会话目录不可读返 None.

    DEC-258:本体搬进 `task_runner_registry.scan_scheduled_sessions`(两套载体同构 · runner 作参数);
    读的是 session `local_*.json`(只读):`scheduledTaskId` = 任务名 · `createdAt` / `lastActivityAt`
    epoch 毫秒 · `error` / `errorAt` 只在死亡时出现。`runner=None` 按 Cowork 语义(旧读法 · 测试注入 base 时)。
    """
    return scan_scheduled_sessions(runner or RUNNER_COWORK, task, start_bj, end_bj, base=base)


def classify_cause(error: str | None, *, at: datetime | None = None) -> str | None:
    """死因串 → 机械归因:quota(限额 · 复用 `ops_pause.parse_quota_reset` 单一真相)/ api_529 / error."""
    if not error:
        return None
    from src.db.ops_pause import parse_quota_reset

    if parse_quota_reset(error, now=at or now_cn()) is not None:
        return "quota"
    low = error.lower()
    if "529" in low or "overloaded" in low:
        return "api_529"
    return "error"


# ────────────────────────────── 判定 ──────────────────────────────


def observe_task(
    task: str,
    court_d: date,
    *,
    now_bj: datetime,
    crons: dict[str, dict[str, Any]] | None,
    outputs_dir: Path = OUTPUTS_DIR,
    sessions: list[dict[str, Any]] | None = None,
    local_tz: tzinfo | None = None,
    skips: list[datetime] | None = None,
    segments: tuple[str, ...] | None = None,
    aux: tuple[str, ...] = (),
    shadow: bool = False,
) -> tuple[list[SlotObs], dict[str, Any]]:
    """一个任务在一个庭日的全部槽 · 返 (槽观测列表, 任务级摘要)· 纯观测,不写库不推卡.

    `crons[task]` = {cron, enabled, runner?, registry?}(`read_expected_crons`);`skips` = 该任务在注册表
    `recordedSkips` 里的跳过时刻(北京)—— 与期望时刻对得上的无会话槽判 `skipped_limit`(DEC-258 A2)。
    DEC-260:`segments` = 它产哪些段的终稿(None = 自己);`aux` = 重试槽任务名(fire 时刻并进槽列表 · 会话一起扫);
    `shadow` = 干跑影子(终稿看它自己的 `TRUNK_STATUS:` 行 · 不认领段)。`sessions` 传入时须已含 aux 的会话。
    """
    segs = tuple(segments) if segments else (task,)
    start, end = task_window(task if task in DAY_TASKS else segs[0], court_d)
    info: dict[str, Any] = {
        "task": task,
        "window": (start.isoformat(), end.isoformat()),
        "segments": list(segs) if not shadow else [],
        "aux": list(aux),
        "shadow": shadow,
    }
    if shadow:
        fresh, fpath, why = terminal_state(task, court_d, outputs_dir=outputs_dir)
        seg_states: dict[str, dict[str, Any]] = {}
    else:
        seg_states = {}
        fresh, fpath, whys = True, None, []
        for seg in segs:
            f, p, w = terminal_state(seg, court_d, outputs_dir=outputs_dir)
            seg_states[seg] = {"fresh": f, "why": w, "path": str(p) if p else None}
            fresh = fresh and f
            if p is not None:
                fpath = p
            whys.append(f"{seg}:{w}" if len(segs) > 1 else w)
        why = " · ".join(whys)
    info["terminal_fresh"] = fresh
    info["terminal_why"] = why
    info["segment_states"] = seg_states
    final_path = str(fpath) if fpath else None

    registered = crons.get(task) if crons else None
    runner = (registered or {}).get("runner") or DEFAULT_RUNNER
    info["runner"] = runner

    def _fires(reg: dict[str, Any] | None) -> list[datetime]:
        if not reg or not reg.get("cron"):
            return []
        return cron_fires_in_window(str(reg["cron"]), start, end, local_tz=local_tz)

    if crons is None:
        info["layer2"] = "unreadable"  # 期望表读不到(DEC-258 起 cron 来自 yaml)
        expected: list[datetime] = []
    elif registered is None:
        info["layer2"] = "unregistered"
        expected = []
    elif registered.get("registry") == "unreadable" or registered.get("enabled") is None:
        # 注册表读不到 ≠ 任务没了:时刻表是我们自己定的,期望槽照算;只是「它还开着没」答不出
        info["layer2"] = "registry_unreadable"
        expected = _fires(registered)
    elif registered.get("registry") == "unregistered":
        # yaml 有、声明 runner 的注册表没有(DEC-258 切换期:任务还没在 Claude Code 建)⇒ 分得开「没建」与「停用」
        info["layer2"] = "unregistered_in_registry"
        expected = []
    elif not registered.get("enabled"):
        info["layer2"] = "disabled"
        expected = []
    else:
        info["layer2"] = "ok"
        expected = _fires(registered)
    # DEC-260 · 重试槽任务的 fire 时刻并进父任务槽列表(只认 enabled 且注册表可读的重试槽;停用 / 未建的不算槽)
    for a in aux:
        areg = (crons or {}).get(a)
        if areg and areg.get("enabled") and areg.get("registry") == "ok":
            expected.extend(_fires(areg))
    expected = sorted(set(expected))
    info["expected_slots"] = [t.isoformat() for t in expected]

    hb_candidates = [heartbeat_last(x, court_d, outputs_dir=outputs_dir) for x in (task, *segs)]
    hb = max([t for t in hb_candidates if t is not None], default=None)
    retreats: list[tuple[datetime | None, str | None, Path]] = []
    for name_ in dict.fromkeys((task, *(segs if not shadow else ()))):
        retreats.extend(retreat_files(name_, court_d, outputs_dir=outputs_dir))

    slots = [SlotObs(task, i + 1, t, "pending", runner=runner) for i, t in enumerate(expected)]
    sess_unreadable = sessions is None
    sess = sessions or []
    manual: list[dict[str, Any]] = []
    tol = timedelta(minutes=SLOT_MATCH_TOL_MIN)
    for s in sess:
        # 会话归**它之前(或提前 ≤tol)那个还没被认领的槽**:daemon 睡醒补发的迟到 fire 仍是那个槽,
        # 不是「手动补跑」(09-04 实测:哨兵 06:15 槽 10:06 才 fire · 那就是槽 1 迟到 231 分钟)。
        cands = [
            slot
            for slot in slots
            if slot.session_id is None
            and slot.expected_at is not None
            and slot.expected_at <= s["created_at"] + tol
        ]
        if not cands:
            manual.append(s)
            continue
        past = [x for x in cands if x.expected_at <= s["created_at"]]  # type: ignore[operator]
        best = (
            max(past, key=lambda x: x.expected_at)  # type: ignore[arg-type, return-value]
            if past
            else min(cands, key=lambda x: x.expected_at)  # type: ignore[arg-type, return-value]
        )
        best.session_id = s["session_id"]
        best.fired_at = s["created_at"]
        best.last_activity = s["last_activity"]
        best.error = s["error"]
        best.detail["error_at"] = s["error_at"].isoformat() if s["error_at"] else None
        late = s["created_at"] - best.expected_at  # type: ignore[operator]
        if late > tol:
            best.detail["late_min"] = int(late.total_seconds() // 60)
    if manual:
        # 手动补跑 = slot 0(唯一键只留一行 ⇒ 记最后一次,其余点名在 detail)
        m = manual[-1]
        s0 = SlotObs(
            task,
            0,
            None,
            "pending",
            m["session_id"],
            m["created_at"],
            m["last_activity"],
            runner=runner,
        )
        s0.error = m["error"]
        s0.detail["error_at"] = m["error_at"].isoformat() if m["error_at"] else None
        s0.detail["other_manual"] = [x["session_id"] for x in manual[:-1]]
        slots.append(s0)

    # 一行退 → 就近会话(每份退最多认领一次)
    with_session = [x for x in slots if x.session_id is not None]
    for when, first, p in retreats:
        target: SlotObs | None = None
        if when is not None and with_session:
            cands = [x for x in with_session if x.bail_reason is None and x.fired_at is not None]
            if cands:
                target = min(cands, key=lambda x: abs(x.fired_at - when))  # type: ignore[operator]
        if target is None:
            cands = [x for x in with_session if x.bail_reason is None]
            target = cands[0] if cands else None
        if target is not None:
            target.bail_reason = first or p.name
            target.detail["retreat_file"] = p.name

    live = [x for x in with_session if not x.error and x.bail_reason is None]
    last_live = max(live, key=lambda x: x.fired_at or now_bj) if live else None
    skip_tol_lo = timedelta(minutes=SKIP_MATCH_EARLY_MIN)
    skip_tol_hi = timedelta(minutes=SLOT_MATCH_TOL_MIN)
    for x in slots:
        x.heartbeat_last = hb
        if x.session_id is None:
            if sess_unreadable:
                x.verdict = "unknown"
            elif x.expected_at is not None and x.expected_at > now_bj:
                x.verdict = "pending"
            else:
                # DEC-258 A2:调度器全局并发上限会直接跳过槽(两套都会)。注册表记了跳过时刻
                # 且与期望时刻对得上 ⇒ `skipped_limit`(合法 · 不推 P0);对不上就如实 absent,不猜。
                hit = next(
                    (
                        at
                        for at in (skips or [])
                        if x.expected_at is not None
                        and x.expected_at - skip_tol_lo <= at <= x.expected_at + skip_tol_hi
                    ),
                    None,
                )
                if hit is not None:
                    x.verdict = "skipped_limit"
                    x.detail["skip_at"] = hit.isoformat(timespec="minutes")
                else:
                    x.verdict = "absent"
            continue
        if x.error:
            x.verdict = "dead"
            x.cause = classify_cause(x.error, at=x.fired_at)
        elif x.bail_reason is not None:
            x.verdict = "bailed"
        elif fresh:
            x.verdict = "done" if x is last_live else "superseded"
            if x is last_live:
                x.final_path = final_path
        else:
            last_seen = max(
                [t for t in (x.last_activity, hb) if t is not None] or [x.fired_at or now_bj]
            )
            alive = (now_bj - last_seen) <= timedelta(minutes=HEARTBEAT_STALE_MIN)
            x.verdict = "running" if alive else "silent"
    slots.sort(key=lambda x: (x.slot_no == 0, x.slot_no))

    info["status"] = task_status(slots, terminal_fresh=fresh, sessions_unreadable=sess_unreadable)
    info["final_path"] = final_path
    return slots, info


def task_status(
    slots: list[SlotObs], *, terminal_fresh: bool, sessions_unreadable: bool = False
) -> str:
    """任务级一格:done / running / bailed / dead / silent / absent / unknown / unregistered."""
    if terminal_fresh:
        return "done"
    verdicts = [x.verdict for x in slots]
    if not verdicts:
        return "unknown" if sessions_unreadable else "unregistered"
    for v in ("running", "silent", "dead"):
        if v in verdicts:
            return v
    if verdicts and all(v in ("bailed", "pending") for v in verdicts) and "bailed" in verdicts:
        return "bailed"
    # 全部槽都被并发跳过(或跳过 + 退 / 未到)且没有一槽真跑 ⇒ 任务级 skipped_limit(开庭夜仍算未收工 ⇒ urgent)
    if (
        verdicts
        and all(v in ("skipped_limit", "bailed", "pending") for v in verdicts)
        and "skipped_limit" in verdicts
    ):
        return "skipped_limit"
    if "unknown" in verdicts:
        return "unknown"
    if all(v == "pending" for v in verdicts):
        return "pending"
    return "absent"


# ────────────────────────────── 限额停摆 · 期望集合 ──────────────────────────────


def register_quota_pauses(slots: list[SlotObs]) -> dict[str, Any] | None:
    """死因串里的限额死 ⇒ `ops_pause` 登记一次(同窗去重在 `declare_quota_pause` 内)· 失败只 log."""
    for x in slots:
        if x.verdict != "dead" or x.cause != "quota" or not x.error:
            continue
        try:
            from src.db.ops_pause import declare_quota_pause

            got = declare_quota_pause(cause=x.error, now=x.fired_at or now_cn())
        except Exception as e:  # noqa: BLE001 · 登记失败不反噬状态卡(账本已留痕)
            logger.warning(
                f"night_chain_status · 限额停摆登记失败 · {type(e).__name__}: {e!s:.120}"
            )
            return None
        if got is None:
            continue
        logger.warning(
            f"night_chain_status · 限额停摆{'登记' if got.get('created') else '已在册'} · "
            f"至 {got.get('paused_until')} · 触发例 {x.task} slot{x.slot_no} · {x.error[:80]}"
        )
        # 🔴 AUDIT-2026-09-16 N6(`#652`):登记的那一刻就推 P0 —— 09-16 04:45 这里已经认出
        #    限额死因并登记了停摆,但只写了一行 WARNING,飞书侧第一张告知是 08:50 夜链状态卡,
        #    中间 4 小时零推卡。「机器认出了、没有说出来」= 铁律 43.2 的形状。
        #    只在 `created=True`(新窗)推一次;同窗再遇到 dead 例不重推(6 例死亡 ≠ 6 张卡)。
        pushed = _push_quota_pause_card(got, x) if got.get("created") else "dup"
        return {**got, "task": x.task, "slot_no": x.slot_no, "card": pushed}
    return None


def _push_quota_pause_card(got: dict[str, Any], x: SlotObs) -> str:
    """限额停摆新窗 ⇒ 一张 P0(urgent)· `alert_key = quota_pause:<到期时刻>` 同窗幂等 · 失败只 log."""
    try:
        from src.feishu.alerts import _safe_send
        from src.feishu.cards import CardPayload

        until = got.get("paused_until")
        until_txt = (
            f"{until.astimezone(_CN):%m-%d %H:%M}(北京)"
            if isinstance(until, datetime)
            else str(until or "?")
        )
        key_ts = f"{until.astimezone(_CN):%Y%m%d%H%M}" if isinstance(until, datetime) else "na"
        payload = CardPayload(
            template="D",
            urgency="urgent",
            priority="urgent",  # 本系统 P0 = HookPriority "urgent"
            title=f"⛔ 账号限额停摆 · 至 {until_txt} · {x.task} #{x.slot_no} 起跑即死",
            info_lines=[
                f"死因(会话自报):{(x.error or '')[:120]}",
                f"触发例:{x.task} #{x.slot_no}"
                + (f" · fire {x.fired_at.astimezone(_CN):%m-%d %H:%M}" if x.fired_at else ""),
                f"停摆窗:全部 LLM 定时任务 → {until_txt}(`ops_pause` · declared_by=quota_parser)",
                "此窗内所有 LLM 槽都会起跑即死;0-LLM 机械线(扳机 / 哨兵预核 / 卡一兜底 / 日报)照跑。",
            ],
            guidance=[
                "1. 限额是账号级,系统无能为力;**到期前不必重启、不必手动补跑**(红线 8)",
                "2. 到期后第一个槽自动接手;庭死一天的候选面由 `dead_court_inheritance` 端上下一庭",
                "3. 若 `paused_until` 明显不对(解析错),`uv run python -m src.fetch.night_chain_status` 现算",
            ],
            project_action_block=(
                "⛔ **限额停摆登记即推**(AUDIT-2026-09-16 N6 · `pending_work #652`)\n\n"
                f"账本:`ops_pause` declared_by=quota_parser · `night_chain_runs` "
                f"task={x.task} slot_no={x.slot_no} verdict=dead cause=quota"
            ),
            freshness_grade="realtime",
        )
        return _safe_send(payload, f"quota_pause:{key_ts}")
    except Exception as e:  # noqa: BLE001 · 推卡失败不反噬登记(账本已留痕)
        logger.warning(
            f"night_chain_status · 限额停摆 P0 推卡失败 · {type(e).__name__}: {e!s:.120}"
        )
        return "failed"


def _is_trading(d: date) -> bool | None:
    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT 1 FROM trade_calendar WHERE trade_date = %s", (d,)
            ).fetchone()
            return row is not None
    except Exception as e:  # noqa: BLE001 · 判不出就说判不出
        logger.warning(f"night_chain_status · 交易日判定失败 · {type(e).__name__}: {e}")
        return None


def check_expected_set(court_d: date, *, baseline_path: Path = BASELINE_PATH) -> dict[str, Any]:
    """期望集合 A 面(行类归零)· 只对带 `chain: dec218` 的基线对账 · 三态分得开."""
    try:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return {"status": "unavailable", "why": f"基线读不到 {type(e).__name__}"}
    if baseline.get("chain") != BASELINE_CHAIN:
        return {
            "status": "old_baseline",
            "collected_at": str(baseline.get("collected_at") or "?"),
            "why": "基线是旧链快照(无 chain=dec218 标记)· 首夜后 3 个交易日重采 "
            "`scripts/collect_expected_set_baseline.py`",
        }
    window = baseline.get("window") or {}
    window_txt = f"{window.get('start', '?')}~{window.get('end', '?')}"
    n_td = len(baseline.get("trading_days_in_window", []))
    if n_td < EXPECTED_SET_MIN_BASELINE_TD:
        return {
            "status": "old_baseline",
            "collected_at": str(baseline.get("collected_at") or "?"),
            "why": f"基线窗 {window_txt} 只有 {n_td} 个交易日(< {EXPECTED_SET_MIN_BASELINE_TD})"
            "· 出现率判不出谁每天必有 · 重采 `scripts/collect_expected_set_baseline.py`",
        }
    trading = _is_trading(court_d)
    if trading is None:
        return {"status": "unavailable", "why": "交易日判不出"}
    if not trading:
        return {"status": "non_trading"}
    from psycopg import sql
    from psycopg.errors import UndefinedTable

    targets, not_daily = expected_row_classes(baseline)
    stopped_map = stopped_writer_tables()
    # 台账 M052:产它的 LLM 任务全部停用 ⇒ 「任务停用 · 不判」(启用后自动回到对账面)
    task_stopped_map = task_stopped_products()
    gone: list[str] = []
    stale: list[str] = []
    stopped: list[str] = []
    task_stopped: list[str] = []
    late_n = 0
    checked = 0
    try:
        with db_session() as conn:
            conn.execute("SET TIME ZONE 'Asia/Shanghai'")
            conn.execute("SET statement_timeout = 60000")
            prev = conn.execute(
                "SELECT max(trade_date) AS d FROM trade_calendar WHERE trade_date < %s", (court_d,)
            ).fetchone()
            prev_td: date | None = prev["d"] if prev else None
            for rc in targets:
                key = row_class_key(rc)
                if rc["table"] in stopped_map:
                    stopped.append(key)
                    continue
                if key in task_stopped_map or rc["table"] in task_stopped_map:
                    task_stopped.append(key)
                    continue
                checked += 1
                day = court_d
                if rc["table"] in LATE_ROW_CLASSES and prev_td is not None:
                    day, late_n = prev_td, late_n + 1
                _dd = DATA_DAY_ROW_CLASSES.get(rc["table"])
                _sd = SERVICE_DAY_ROW_CLASSES.get(rc["table"])
                tbl, tcol = (
                    sql.Identifier(rc["table"]),
                    sql.Identifier((_sd or _dd or (rc["time_col"],))[0]),
                )
                # 服务日类:对「庭日之后的第一个交易日」那一行(同一条语句里现查交易日历 · 不靠调用方算日历)
                day_expr = (
                    sql.SQL("(SELECT min(trade_date) FROM trade_calendar WHERE trade_date > %s)")
                    if _sd
                    else sql.SQL("%s")
                )
                try:
                    if rc.get("class_col") and rc.get("class_val"):
                        q = sql.SQL(
                            "SELECT count(*) AS n FROM {t} WHERE ({c})::date = {d} AND ({k})::text = %s"
                        ).format(t=tbl, c=tcol, d=day_expr, k=sql.Identifier(rc["class_col"]))
                        row = conn.execute(q, (day, rc["class_val"])).fetchone()
                    else:
                        q = sql.SQL("SELECT count(*) AS n FROM {t} WHERE ({c})::date = {d}").format(
                            t=tbl, c=tcol, d=day_expr
                        )
                        row = conn.execute(q, (day,)).fetchone()
                    n = int(row["n"]) if row else 0
                except UndefinedTable:
                    conn.rollback()
                    stale.append(rc["table"])
                    continue
                except Exception as e:  # noqa: BLE001 · 其它查询失败按归零如实报
                    conn.rollback()
                    gone.append(f"{key}(查询失败 {type(e).__name__})")
                    continue
                if n <= 0:
                    gone.append(key if day == court_d else f"{key}(查前一交易日 {day})")
    except Exception as e:  # noqa: BLE001 · 整段查不成 ⇒ 三态之一,不假装全绿
        return {"status": "unavailable", "why": f"{type(e).__name__}: {e!s:.100}"}
    return {
        "status": "gone" if gone else "ok",
        "checked": checked,
        "gone": gone[:30],
        "stale": sorted(set(stale))[:10],
        "window": window_txt,
        "not_daily_n": len(not_daily),
        "stopped": stopped,
        "task_stopped": task_stopped,
        "late_n": late_n,
    }


def check_selfchecks(court_d: date) -> dict[str, Any]:
    """庭自评 + 执行官自评的反向提示(设计稿 DESIGN-2026-10-20 M3 · 08:50 卡一行)· 读失败 ⇒ unavailable(不印成绿).

    读数不是闸:反向只在卡面标 🔴,不升 urgent(urgent = 夜链 / 写口断了,这里是判断在反向)。
    """
    from src.fetch import court_selfcheck as _cs
    from src.fetch import desk_selfcheck as _ds

    try:
        with db_session() as conn:
            court = _cs.summarize(_cs.fetch_rows(conn, court_d))
            desk = _ds.summarize(_ds.fetch_rows(conn, court_d))
    except Exception as e:  # noqa: BLE001 · 查不成 ⇒ 三态之一
        return {"status": "unavailable", "why": f"{type(e).__name__}: {e!s:.100}"}
    court_rv = _cs.reversal_line(court)
    desk_rv = [x for x in _ds.reversal_lines(desk) if x.startswith("🔴")]
    return {
        "status": "red" if (court_rv or desk_rv) else "ok",
        "court": court_rv.replace("**", "") if court_rv else None,
        "desk": [x.replace("**", "") for x in desk_rv],
        "court_nights": len(court.get("nights") or []),
        "desk_days": len(desk.get("days") or []),
    }


def render_selfcheck_lines(res: dict[str, Any] | None) -> list[str]:
    """`check_selfchecks` → 卡面行(读数 · 不改 urgent)."""
    if not res:
        return []
    st = res.get("status")
    if st == "unavailable":
        return [f"🪞 自评:⚠️ 没算成({res.get('why')})—— 不是「没有反向」"]
    if st == "ok":
        return [
            f"🪞 自评:✅ 庭近 {res.get('court_nights')} 晚 · 执行官近 {res.get('desk_days')} 个有动作的交易日 —— 没有一类判断在反向"
        ]
    out = ["🪞 自评:🔴 有判断在反向(读数不是闸 · 庭段 B 首行 / 执行官纪要第一条必答)"]
    if res.get("court"):
        out.append(f"  · 庭:{res['court']}")
    out += [f"  · 执行官:{x}" for x in res.get("desk") or []]
    return out


# ────────────────────────────── 编排 ──────────────────────────────


def build_status(
    court_d: date,
    *,
    now_bj: datetime | None = None,
    tasks: tuple[str, ...] = ALL_TASKS,
    outputs_dir: Path = OUTPUTS_DIR,
    sessions_base: Path | None = None,
    crons: dict[str, dict[str, Any]] | None | Any = ...,
    local_tz: tzinfo | None = None,
    with_expected_set: bool = True,
    with_selfcheck: bool = False,
) -> dict[str, Any]:
    """观测一个庭日的全链(纯读)· 返 {court_day, tasks:{task: info}, slots:[…], pause, expected_set[, selfcheck]}.

    🪦 W5j(2026-11-23):候选面机械核(`court_face`)与梯队段(`plan_lines`)随夜里买单退场删;
    `with_selfcheck`(原名 `with_court_face`)只剩 🪞 自评一段 —— 默认不开(`cowork_slot_watchdog` 每 15 分钟那一路不读)。
    """
    now_bj = now_bj or now_cn()
    if crons is ...:
        crons = read_expected_crons()
    out: dict[str, Any] = {
        "court_day": court_d.isoformat(),
        "observed_at": now_bj.isoformat(timespec="minutes"),
        "council_night": _is_council_night(court_d),
        "layer2_readable": crons is not None,  # DEC-258 起 = 期望表(yaml)读到了
        "registry_unreadable": sorted(
            {
                str(v.get("runner"))
                for v in (crons or {}).values()
                if v.get("registry") == "unreadable"
            }
        ),
        "tasks": {},
        "slots": [],
    }
    all_slots: list[SlotObs] = []
    sessions_blind = False
    skips_cache: dict[str, dict[str, list[datetime]]] = {}
    plans = task_plans(tasks, crons)
    out["plans"] = [
        {"task": p.task, "segments": list(p.segments), "aux": list(p.aux), "shadow": p.shadow}
        for p in plans
    ]
    for plan in plans:
        task = plan.task
        segs = plan.segments or (task,)
        start, end = task_window(task if task in DAY_TASKS else segs[0], court_d)
        runner = str(((crons or {}).get(task) or {}).get("runner") or DEFAULT_RUNNER)
        sessions = scan_sessions(task, start, end, base=sessions_base, runner=runner)
        if sessions is None:
            sessions_blind = True
        # DEC-260 · 重试槽任务的会话一起扫(同 runner · 归到父任务的槽)
        for a in plan.aux:
            a_runner = str(((crons or {}).get(a) or {}).get("runner") or runner)
            a_sess = scan_sessions(a, start, end, base=sessions_base, runner=a_runner)
            if a_sess:
                sessions = sorted([*(sessions or []), *a_sess], key=lambda x: x["created_at"])
        if runner not in skips_cache:
            skips_cache[runner] = recorded_skips(runner) or {}
        skips = list(skips_cache[runner].get(task) or [])
        for a in plan.aux:
            skips.extend(skips_cache[runner].get(a) or [])
        slots, info = observe_task(
            task,
            court_d,
            now_bj=now_bj,
            crons=crons,
            outputs_dir=outputs_dir,
            sessions=sessions,
            local_tz=local_tz,
            skips=skips,
            segments=plan.segments or None,
            aux=plan.aux,
            shadow=plan.shadow,
        )
        for x in slots:
            if len(segs) > 1 or plan.shadow:
                x.detail["segments"] = {
                    k: ("done" if v.get("fresh") else "pending")
                    for k, v in info["segment_states"].items()
                }
                if plan.shadow:
                    x.detail["shadow"] = True
        out["tasks"][task] = info
        # 段别名:`status["tasks"]["mainline_review"]` 在合一后仍答得出「这段收工了没」(读方不必知道谁产它)
        if len(segs) > 1:
            for seg in segs:
                st = info["segment_states"].get(seg) or {}
                out["tasks"][seg] = {
                    "task": seg,
                    "alias_of": task,
                    "status": "done" if st.get("fresh") else str(info.get("status") or "unknown"),
                    "terminal_fresh": bool(st.get("fresh")),
                    "terminal_why": st.get("why"),
                    "final_path": st.get("path"),
                    "runner": info.get("runner"),
                    "layer2": info.get("layer2"),
                }
        all_slots.extend(slots)
    out["sessions_readable"] = not sessions_blind
    out["slots"] = all_slots
    out["pause"] = register_quota_pauses(all_slots)
    out["expected_set"] = check_expected_set(court_d) if with_expected_set else None
    if with_selfcheck:
        out["selfcheck"] = check_selfchecks(court_d)
    return out


def persist(status: dict[str, Any]) -> int:
    """把槽观测落 `night_chain_runs`(唯一写方)· 返写成的行数."""
    court_d = date.fromisoformat(status["court_day"])
    n = 0
    for x in status.get("slots") or []:
        ok = upsert_run(
            court_day=court_d,
            task=x.task,
            slot_no=x.slot_no,
            verdict=x.verdict,
            slot_expected_at=x.expected_at,
            fired_at=x.fired_at,
            bail_reason=x.bail_reason,
            heartbeat_last=x.heartbeat_last,
            final_path=x.final_path,
            session_id=x.session_id,
            cause=x.cause,
            detail={**x.detail, **({"error": x.error} if x.error else {})} or None,
            runner=x.runner,
        )
        n += int(ok)
    return n


_ICON = {
    "done": "✅",
    "running": "🟡",
    "bailed": "↩️",
    "dead": "💀",
    "silent": "🔇",
    "absent": "❌",
    "unknown": "❓",
    "unregistered": "—",
    "pending": "⏳",
    "skipped_limit": "⏭️",
    "voided_carrier_incident": "🧹",
    "slot_retired": "🪦",
}


def _slot_txt(x: SlotObs) -> str:
    when = x.expected_at or x.fired_at
    t = f"{when.astimezone(_CN):%H:%M}" if when else "手动"
    extra = ""
    if x.cause:
        extra = f"·{x.cause}"
    elif x.bail_reason:
        extra = f"·{x.bail_reason[:40]}"
    # W1-7(2026-09-11 · N5):迟到分钟必须上卡 —— 09-11 am 槽晚跑 181 分钟,账本 detail 里有、卡面上没有
    late = x.detail.get("late_min") if isinstance(x.detail, dict) else None
    if isinstance(late, int) and late > 0:
        extra += f"·迟{late}min"
    return f"#{x.slot_no} {t} {x.verdict}{extra}"


_POSTFLIGHT_LOG = _ROOT / "var" / "cowork_outputs" / "_postflight_telemetry.log"


def _postflight_verdict(task: str, court_day_iso: str | None) -> str | None:
    """终稿的 postflight 结论(host 推送器遥测最后一行 · `PASS` / `FAIL[…]` / `FINAL:…`)· 读不到返 None.

    2026-09-18:四份夜链终稿首次有 manifest,而遥测此前只写 `_postflight_telemetry.log`(D5 出口病:
    查了没人看)。庭日的研判场 / 庭按庭日,哨兵 / 两槽按执行日(庭日次日)。只读不判。
    """
    if not court_day_iso:
        return None
    try:
        d0 = date.fromisoformat(court_day_iso)
    except ValueError:
        return None
    # 🔴 只认**这个任务这一轮**的产物日期(`file_day`:研判场 / 庭 = 庭日 · 哨兵 / 白天两场 = 庭日次日)。
    #    原先庭日与次日两个日期都认 ⇒ 白天两场在还没起跑的 08:50 就印出「postflight:PASS」——
    #    那是**前一天**同一场的终稿(文件名带庭日),不是今天的(主稿 §10 没查清的第 5 件 · 2026-11-26 查实)
    ymd = file_day(task, d0).strftime("%Y%m%d")
    try:
        if not _POSTFLIGHT_LOG.exists():
            return None
        hit: str | None = None
        for ln in _POSTFLIGHT_LOG.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = [x.strip() for x in ln.split(" · ")]
            if len(parts) < 4 or parts[1] != task:
                continue
            fname = parts[2]
            if ymd not in fname or "final" not in fname:
                continue
            hit = parts[3]
        return hit
    except OSError as e:
        logger.warning(
            f"night_chain_status · {task} postflight 日志读失败 ⇒ 状态卡该行不印 postflight 后缀 · "
            f"{type(e).__name__}: {e!s:.100}"
        )
        return None


def _es_basis(es: dict[str, Any]) -> str:
    """期望集合行尾的口径一句:基线窗 + 判据 + 事件型跳过数(读卡的人知道「必有」是怎么定的)."""
    if not es.get("window"):
        return ""
    stopped = es.get("stopped") or []
    task_stopped = es.get("task_stopped") or []
    return (
        f"(基线 {es['window']} · 出现率 ≥{EXPECTED_SET_MIN_PRESENCE:.0%} 算必有"
        f" · 事件型 {es.get('not_daily_n', 0)} 类不对账"
        + (f" · 写方已停 {len(stopped)} 类不对账:{'; '.join(stopped[:6])}" if stopped else "")
        + (
            f" · 任务停用 · 不判 {len(task_stopped)} 类:{'; '.join(task_stopped[:6])}"
            if task_stopped
            else ""
        )
        + (f" · T+1 才落 {es['late_n']} 类查前一交易日" if es.get("late_n") else "")
        + ")"
    )


def pause_recovered_suffix(
    pause: dict[str, Any], status: dict[str, Any], *, now: datetime | None = None
) -> str:
    """限额停摆行的尾注(纯函数 · B1 · 2026-10-22):停摆已过期 ∧ 触发它的任务已收工 ⇒「已过期 · 已补跑收工」.

    10-22:01:40 撞周限额 → 05:03 补跑 → 05:46 收工;`night_chain_status` 每 15 分钟对那次死重登停摆(幂等),
    08:50 卡照印「⏸ 限额停摆已在册 · 至 05:00」不注明已恢复 —— 读起来像还在停(真历史 · 只是缺后半句)。
    """
    until = pause.get("paused_until")
    try:
        u = until if isinstance(until, datetime) else datetime.fromisoformat(str(until))
    except (TypeError, ValueError):
        return ""
    n = now or now_cn()
    if u.tzinfo is None:
        u = u.replace(tzinfo=n.tzinfo)
    if u > n:
        return ""
    task = str(pause.get("task") or "")
    info = (status.get("tasks") or {}).get(task) or {}
    if str(info.get("status") or "") == "done":
        return " · ✅ 已过期 · 该任务已补跑收工(终稿在 · 这一行是历史)"
    return " · 已过期(该任务尚未收工 · 看上面那一行)"


def render_lines(
    status: dict[str, Any], *, tasks: tuple[str, ...] = ALL_TASKS, now: datetime | None = None
) -> tuple[list[str], str]:
    """卡面 / 日报共用的行 · 返 (lines, 'normal'|'urgent')."""
    lines: list[str] = []
    urgent = False
    council_night = bool(status.get("council_night"))
    if not status.get("layer2_readable"):
        lines.append(
            "⚠️ 期望表 schedule_expected.yaml 不可读 ⇒ 槽期望未知(会话面照读)· 这不是「全正常」"
        )
    if status.get("registry_unreadable"):
        lines.append(
            "⚠️ 注册表不可读:"
            + " / ".join(status["registry_unreadable"])
            + " ⇒ enabled 真值未知(期望槽按 yaml 照算)"
        )
    if not status.get("sessions_readable"):
        lines.append("⚠️ 定时会话目录不可读 ⇒ 槽 verdict=unknown(「没查成」≠「查了没有」)")
        urgent = True
    by_task: dict[str, list[SlotObs]] = {}
    for x in status.get("slots") or []:
        by_task.setdefault(x.task, []).append(x)
    # DEC-260 · 按观测计划印(合一任务一行带段态 · 影子任务一行 🧪 不 urgent);没有 plans(旧 status 形状)就按产物印
    plan_rows: list[tuple[str, tuple[str, ...], bool]] = [
        (str(p["task"]), tuple(p.get("segments") or ()), bool(p.get("shadow")))
        for p in (status.get("plans") or [])
        if str(p["task"]) in (status.get("tasks") or {})
    ]
    if not plan_rows:
        plan_rows = [(t, (t,), False) for t in tasks]
    for task, segs, shadow in plan_rows:
        info = (status.get("tasks") or {}).get(task) or {}
        st = str(info.get("status") or "unknown")
        icon = "🧪" if shadow else _ICON.get(st, "❓")
        slots = by_task.get(task, [])
        slot_txt = " · ".join(_slot_txt(x) for x in slots) if slots else "无槽"
        if len(segs) > 1:
            seg_txt = " / ".join(
                f"{seg} {'✅' if (info.get('segment_states') or {}).get(seg, {}).get('fresh') else '⏳'}"
                for seg in segs
            )
            slot_txt = f"{slot_txt} · 段 {seg_txt}"
        if shadow:
            slot_txt = f"干跑影子(不进告警 · 产物在 _work/) · {slot_txt}"
        if info.get("layer2") == "unregistered":
            slot_txt = "期望表未登记" + (f" · {slot_txt}" if slots else "")
        elif info.get("layer2") == "unregistered_in_registry":
            slot_txt = f"🔴 {info.get('runner') or '?'} 注册表未建此任务" + (
                f" · {slot_txt}" if slots else ""
            )
            urgent = True
        elif info.get("layer2") == "disabled":
            slot_txt = f"{info.get('runner') or '?'} 注册表已停用" + (
                f" · {slot_txt}" if slots else ""
            )
        line = f"{icon} `{task}` {st} · {slot_txt}"
        pf_verdict = _postflight_verdict(task, status.get("court_day"))
        if pf_verdict:
            line += f" · postflight:{pf_verdict}"
        seat = (status.get("desk_seats") or {}).get(task)
        if task in DAY_TASKS and seat is not None:
            # 🔴 DEC-287 G-3:白天两场是常驻执行官 —— 在不在场读它留下的账(指令 / 到价裁定 / 90 秒未裁),
            #    不再印「终稿:终稿不存在」(08:50 时两场还没开 / 终稿收场才写 · 那是产物代理 · M2 族)
            line += f" · {seat}"
        elif st != "done" and info.get("terminal_why") and st not in ("unregistered",):
            line += f" · 终稿:{str(info['terminal_why'])[:60]}"
        lines.append(line)
        if (
            not shadow
            and any(seg in NIGHT_TASKS for seg in segs)
            and council_night
            and st not in ("done", "pending", "unregistered")
        ):
            urgent = True
    pause = status.get("pause")
    if pause:
        lines.append(
            f"⏸ 限额停摆{'已登记' if pause.get('created') else '已在册'} · 至 {pause.get('paused_until')} · "
            f"触发例 `{pause.get('task')}` slot{pause.get('slot_no')}"
            + pause_recovered_suffix(pause, status, now=now)
        )
    es = status.get("expected_set")
    if es:
        st = es.get("status")
        if st == "old_baseline":
            lines.append(
                f"📐 期望集合:未对账 —— {es.get('why')}(基线采于 {es.get('collected_at')})"
            )
        elif st == "non_trading":
            lines.append("📐 期望集合:非交易日不对账")
        elif st == "unavailable":
            lines.append(f"📐 期望集合:本轮没查成 —— {es.get('why')}(不是全绿)")
        elif st == "gone":
            urgent = True
            g = es.get("gone") or []
            lines.append(
                f"📐 期望集合:🔴 行类归零 {len(g)}/{es.get('checked')}:{'; '.join(g[:8])}"
                + (f" · 基线过期表 {es.get('stale')}" if es.get("stale") else "")
                + _es_basis(es)
            )
        else:
            lines.append(
                f"📐 期望集合:✅ {es.get('checked')} 行类全有行"
                + (f" · 基线过期表 {es.get('stale')}(重采)" if es.get("stale") else "")
                + _es_basis(es)
            )
    # 🪦 W5j:⚖️ 候选面机械核 / 🧷 梯队两段随夜里买单退场删
    lines.extend(render_selfcheck_lines(status.get("selfcheck")))  # 读数 · 不升 urgent
    return lines, ("urgent" if urgent else "normal")


def chain_broken(status: dict[str, Any]) -> bool:
    """夜链**真断点**(纯函数 · DEC-287 G-3):开庭夜的夜链段(研判场 / 庭 / 哨兵)有未收工的,或会话面不可读.

    与 `render_lines` 的 urgent 分开:期望集合「行类归零」/ 候选面机械核红是**读数异常**,不是夜链断了 ——
    10-13 实证:30 天 15/16 夜卡标题「🔴 有断点」,而三段全 done、红来自期望集合基线过期行(已停 job 的行类)
    与候选面机械核;同日日报【夜链状态】段 ✅。同一事实两个裁定的病根是「断点」一词兼了两件事。
    """
    if not status.get("sessions_readable", True):
        return True
    if not status.get("council_night"):
        return False
    for p in status.get("plans") or [{"task": t, "segments": [t]} for t in NIGHT_TASKS]:
        segs = tuple(p.get("segments") or (p.get("task"),))
        if p.get("shadow") or not any(seg in NIGHT_TASKS for seg in segs):
            continue
        st = str(((status.get("tasks") or {}).get(str(p.get("task"))) or {}).get("status") or "")
        if st and st not in ("done", "pending", "unregistered"):
            return True
    return False


def chain_not_run(status: dict[str, Any]) -> list[str]:
    """开庭夜里**没跑**的夜链任务名(纯函数):任务级 `unregistered` = 注册表停用 / 没注册 · 这一夜没有起跑记录.

    2026-11-12 实证(卡 5047):四个任务全停用、夜链没跑,`chain_broken` 不算它断点,标题就落进「✅ 收工」。
    """
    if not status.get("sessions_readable", True) or not status.get("council_night"):
        return []
    out: list[str] = []
    for p in status.get("plans") or [{"task": t, "segments": [t]} for t in NIGHT_TASKS]:
        segs = tuple(p.get("segments") or (p.get("task"),))
        st = ((status.get("tasks") or {}).get(str(p.get("task"))) or {}).get("status")
        if not p.get("shadow") and any(s in NIGHT_TASKS for s in segs) and st == "unregistered":
            out.append(str(p.get("task")))
    return out


def chain_verdict_text(status: dict[str, Any]) -> str:
    """日报【夜链状态】段末行(纯函数 · 与 08:50 卡标题同一判法):有断点 / 没跑 / 无."""
    if chain_broken(status):
        return "🔴 有(夜链段未收工 · 见上)"
    idle = chain_not_run(status)
    return f"⏸ 没跑(任务停用:{' · '.join(idle)})" if idle else "无(三段收工)"


def attach_desk_seats(status: dict[str, Any], court_d: date) -> None:
    """白天两场的座位读数(`desk_seat` · 读指令账 / 裁定账)挂进 status · 读失败只少这一格."""
    try:
        from src.db.pool import db_session
        from src.fetch.desk_seat import SESSIONS, seat_line, seat_readings

        seats: dict[str, str] = {}
        with db_session() as conn:
            for sess, task in SESSIONS.items():
                line, _warn = seat_line(seat_readings(conn, file_day(task, court_d), sess), "")
                seats[task] = line.lstrip("· ").strip()
        status["desk_seats"] = seats
    except Exception as e:  # noqa: BLE001
        logger.warning(f"night_chain_status · 座位读数失败 · {type(e).__name__}: {e!s:.100}")


WEEK_FILE = _ROOT / "var" / "outputs" / "night_chain_week-latest.md"
#: 周表列最近几个**开庭夜**(一周 5 个交易日前夜 + 余量)· 2026-10-07 周会 S3 核出:原按「近 8 个日历庭日」切,
#: 国庆 7 天把上一周的开庭夜整批挤出窗(09-27 / 09-28 丢失,含 09-28 `mainline_review` 槽 1 absent)⇒ 改按开庭夜计数
WEEK_COUNCIL_NIGHTS = 7
#: 取账本的日历回看窗(只是查询上界 · 要盖住春节 / 国庆这类长假)
WEEK_LOOKBACK_DAYS = 30


def _as_date(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def render_week_lines(runs: list[dict[str, Any]], *, court_d: date) -> list[str]:
    """账本 `night_chain_runs` 近 N 庭日 · 任务 × 槽 一行一格(纯函数 · 给周会 / 人读).

    🔴 `#771`(2026-09-28)· **非开庭夜的行不列**(`_is_council_night` · DEC-239 D11):期望槽只来自 Layer 2 cron
    (夜链三任务 `* * *` · 两槽 `1-5`),cron 不认节假日 ⇒ 看门狗曾把 09-19 / 09-24 / 09-26 各 7 槽记成 `absent`
    (09-27 11:45 还据此推了 7 张假 P0)。账本行**不删**,这里只是不列,并把略去几行、哪几个庭日写在表头 —— 不静默丢。
    """
    council: dict[str, bool] = {}
    hidden: dict[str, int] = {}
    by_day: dict[str, list[dict[str, Any]]] = {}
    for r in runs:
        key = str(r["court_day"])
        if key not in council:
            council[key] = _is_council_night(_as_date(r["court_day"]))
        if not council[key]:
            hidden[key] = hidden.get(key, 0) + 1
            continue
        by_day.setdefault(key, []).append(r)
    # 只留最近 WEEK_COUNCIL_NIGHTS 个开庭夜;略去行也只数这段里的(更早的不进表也不进表头)
    keep = sorted(by_day, reverse=True)[:WEEK_COUNCIL_NIGHTS]
    by_day = {k: by_day[k] for k in keep}
    if keep:
        hidden = {k: v for k, v in hidden.items() if k >= min(keep)}
    lines = [
        f"# 夜链 / 两槽 LLM 任务账本 · 近 {WEEK_COUNCIL_NIGHTS} 个开庭夜(截至庭日 {court_d} · 账本回看 {WEEK_LOOKBACK_DAYS} 天)",
        "",
        "> 唯一写方 `night_chain_status`(08:50 + 每 15 分钟 `cowork_slot_watchdog` 补评)· verdict 值域 "
        "`done / superseded / bailed / running / silent / dead / absent / pending / unknown / skipped_limit / "
        "voided_carrier_incident / slot_retired` · **`dead(cause=quota)` = 账号周限额停摆(登记那一刻已推 P0)· `absent` = 期望槽没 fire "
        "· `slot_retired` 🪦 = 这个槽在 cron 改版中被撤(不是缺席 · 不计出勤)"
        "(过宽限即推 P0『槽未起跑』)· `skipped_limit` = 调度器并发上限跳过(合法 · 不推 P0 · DEC-258)** · "
        "`载体` = 哪套调度器(cowork / claude_code · DEC-258 起现役 = claude_code)· 这份文件是给周会 §3 读的账本切片,不是新判断。",
    ]
    if hidden:
        lines.append(
            "> 非开庭夜(庭日次一日历日非交易日 · DEC-239 D11)不对账、不列:已略去 "
            f"{sum(hidden.values())} 行("
            + " · ".join(f"{k} ×{v}" for k, v in sorted(hidden.items(), reverse=True))
            + ")—— 那几夜没有庭、次日白天两槽也不跑,期望槽只是 Layer 2 cron 不认节假日的产物,`absent` 不是故障(`#771`)。"
        )
    lines += [
        "",
        "| 庭日 | 任务 | 槽 | 载体 | 期望 | fire | verdict | 死因 / 一行退 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for day in sorted(by_day, reverse=True):
        for r in sorted(by_day[day], key=lambda x: (str(x["task"]), int(x["slot_no"] or 0))):
            exp = r.get("slot_expected_at")
            fired = r.get("fired_at")
            why = r.get("cause") or r.get("bail_reason") or ""
            exp_txt = exp.strftime("%H:%M") if isinstance(exp, datetime) else str(exp or "—")
            fired_txt = fired.strftime("%H:%M") if isinstance(fired, datetime) else "—"
            runner_txt = str(r.get("runner") or "—")
            lines.append(
                f"| {day} | `{r['task']}` | {r['slot_no']} | {runner_txt} | {exp_txt} | {fired_txt} | "
                f"{_ICON.get(str(r['verdict']), '❓')} {r['verdict']} | {str(why)[:60]} |"
            )
    if not runs:
        lines.append(
            "| — | — | — | — | — | — | 账本近 N 日无行(不是全正常:先核 08:50 有没有跑) | — |"
        )
    elif not by_day:
        lines.append(
            "| — | — | — | — | — | — | 近 N 日账本只有非开庭夜的行(已略去 · 见表头)—— 窗内没有开庭夜 | — |"
        )
    return lines


def write_week_file(*, court_d: date, path: Path | None = None) -> str | None:
    from src.db.night_chain_runs import retire_stale_pending

    retire_stale_pending(now_cn())  # `#1080` ⑥:撤掉的槽不在周表里永久 pending
    return _write_week_file(court_d=court_d, path=path)


def _write_week_file(*, court_d: date, path: Path | None = None) -> str | None:
    """把近 N 庭日账本切片写成周会可 Read 的文件(`#716` · 2026-09-21).

    🔴 为什么要有这个文件:`weekly_review` 2026-09-20 §3 靠翻 `_work/` 与根目录**推断**「09-16 白天三任务
    簇状缺席 · 任何告警面都不可见」,而账本 `night_chain_runs` 早已把那三槽记成 `dead(cause=quota)`、
    限额停摆 P0 当时就推了(`#652` 疫苗)—— 缺的不是告警,是**周会读不到账本**(沙箱无 PG 直读口)。
    文件面与 `skill_scorecard-latest.md` / `eps_shadow-latest.md` 同型。写失败只 warning(它是读口不是主链)。
    `path=None` ⇒ 调用时读模块常量 `WEEK_FILE`(测试 monkeypatch 它到 tmp_path;默认参数在定义时求值会绕过 monkeypatch)。
    """
    from src.db.night_chain_runs import query_runs

    out = path if path is not None else WEEK_FILE
    try:
        runs = query_runs(days=WEEK_LOOKBACK_DAYS)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(render_week_lines(runs, court_d=court_d)) + "\n", encoding="utf-8")
        return str(out)
    except Exception as e:  # noqa: BLE001 · 读口文件写失败不打翻 08:50 主链
        logger.warning(f"night_chain_status · 周表文件写失败 · {type(e).__name__}: {e!s:.120}")
        return None


def run_night_chain_status(
    court_d: date | None = None, *, now: datetime | None = None, push: bool = True
) -> dict[str, Any]:
    """08:50 主入口:观测 → 落账 → 一张 D 类卡 · 非开庭夜(庭日次一日历日非交易日 · DEC-239 D11)skip(仍刷周表文件 · #771 a)."""
    n = now or now_cn()
    d = court_d or report_court_day(n)
    if not _is_council_night(d):
        # 🔴 #771 a(2026-09-28)· skip 也刷新周表文件:原来 skip 在写文件之前返回 ⇒ 周末 / 长假里
        #    `night_chain_week-latest.md` 停在节前那一版,周会读到的是过期 verdict(文件自己不会说它旧了)。
        return {
            "status": "skip",
            "why": f"庭日 {d} 非开庭夜(次一日历日非交易日 · DEC-239 D11)",
            "week_file": write_week_file(court_d=d),
        }
    status = build_status(d, now_bj=n, with_selfcheck=True)
    rows = persist(status)
    attach_desk_seats(status, d)  # DEC-287 G-3
    lines, urgency = render_lines(status)
    broken = chain_broken(status)
    summary = {t: (status["tasks"].get(t) or {}).get("status") for t in ALL_TASKS}
    logger.info(f"night_chain_status · 庭日 {d} · {summary} · 落账 {rows} 行 · {urgency}")
    week_file = write_week_file(court_d=d)
    pushed = None
    if push:
        try:
            from src.feishu.alerts import alert_night_chain_status

            pushed = alert_night_chain_status(
                court_d=d, lines=lines, urgency=urgency, broken=broken, idle=chain_not_run(status)
            )
        except Exception as e:  # noqa: BLE001 · 推卡失败不吞:进返回值,registry 软失败告警接
            logger.error(f"night_chain_status · 推卡失败 · {type(e).__name__}: {e!s:.150}")
            pushed = f"failed_{type(e).__name__}"
    return {
        "status": "ok",
        "court_day": d.isoformat(),
        "tasks": summary,
        "rows": rows,
        "urgency": urgency,
        "broken": broken,
        "pushed": pushed,
        "week_file": week_file,
        "pause": (status.get("pause") or {}).get("paused_until"),
        "expected_set": (status.get("expected_set") or {}).get("status"),
    }


@scheduled_job(
    trigger="cron",
    operation="night_chain_status",
    trading_day_only=False,  # 开庭夜 = 次一日历日是交易日(DEC-239 D11)· 函数内按庭日自判
    hour=8,
    minute=50,
    day_of_week="*",
)
def job_night_chain_status() -> dict[str, Any]:
    """每日 08:50 · 昨夜三任务各槽的 fire 与终态 + 限额停摆登记 + 期望集合差集 → 一张 D 类卡(DEC-218 D4)."""
    return run_night_chain_status()


def render_digest_section(now: datetime | None = None) -> list[str]:
    """18:20 运维日报的「夜链状态」段(读账本 + 白天两槽现算 · 降级不毁整卡)."""
    n = now or now_cn()
    d = report_court_day(n)
    lines = [f"──────────\n🌙 **夜链状态 · 庭日 {d}**"]
    if not _is_council_night(d):
        # 🔴 #771 b(2026-09-28)· 非开庭夜不观测、不落账。原写「白天两槽如下」后照样 build_status + persist:
        #    期望槽只来自 Layer 2 cron(夜链三任务 `* * *` · 两槽 `1-5`),cron 不认节假日 ⇒ 09-19 / 09-24 / 09-26
        #    各 7 槽被记成 `absent`。庭日 d 的白天两槽在 d+1 —— d 非开庭夜 ⟺ d+1 非交易日 ⟺ 那天两槽本就不跑,
        #    所以这一判覆盖全部五个任务;交易日的两槽永远落在开庭夜庭日下(d+1 是交易日),覆盖不受影响。
        lines.append(
            f"庭日 {d} 非开庭夜(次一日历日非交易日 · DEC-239 D11)· 不对账不落账 —— "
            "那一夜三任务与次日白天两槽的缺席是设计,不是故障"
        )
        return lines
    try:
        status = build_status(d, now_bj=n, with_expected_set=False, with_selfcheck=True)
        persist(status)
        attach_desk_seats(status, d)  # DEC-287 G-3:与 08:50 卡同一判据(座位读账 · 断点只认夜链段)
        body, _ = render_lines(status)
        lines.extend(body)
        lines.append("夜链断点:" + chain_verdict_text(status))
    except Exception as e:  # noqa: BLE001 · 日报段降级如实报,不伪装成「全正常」
        lines.append(f"⚠️ 夜链状态本轮没查成 —— {type(e).__name__}: {e!s:.100}")
        rows = query_runs(court_day=d)
        if rows:
            lines.append(
                "账本里 08:50 那班的读数:"
                + " · ".join(f"{r['task']}#{r['slot_no']} {r['verdict']}" for r in rows)
            )
    return lines


def _slot_public(x: SlotObs) -> dict[str, Any]:
    d = asdict(x)
    for k in ("expected_at", "fired_at", "last_activity", "heartbeat_last"):
        v = d.get(k)
        d[k] = v.isoformat(timespec="minutes") if isinstance(v, datetime) else v
    return d


if (
    __name__ == "__main__"
):  # pragma: no cover · 手动看一眼:uv run python -m src.fetch.night_chain_status
    import argparse
    import sys

    ap = argparse.ArgumentParser()
    ap.add_argument("--court-day", default=None)
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--persist", action="store_true")
    a = ap.parse_args()
    _d = date.fromisoformat(a.court_day) if a.court_day else report_court_day()
    _st = build_status(_d, with_selfcheck=True)
    if a.persist:
        print(f"落账 {persist(_st)} 行")
    _lines, _urg = render_lines(_st)
    print(f"庭日 {_d} · {_urg}")
    print("\n".join(_lines))
    print(json.dumps([_slot_public(x) for x in _st["slots"]], ensure_ascii=False, indent=1))
    if a.push:
        from src.feishu.alerts import alert_night_chain_status

        print(alert_night_chain_status(court_d=_d, lines=_lines, urgency=_urg))
    sys.exit(0)


__all__ = [
    "ALL_TASKS",
    "BASELINE_CHAIN",
    "DAY_TASKS",
    "NIGHT_TASKS",
    "VERDICTS",
    "SlotObs",
    "build_status",
    "check_expected_set",
    "cron_fires_in_window",
    "job_night_chain_status",
    "observe_task",
    "persist",
    "read_expected_crons",
    "render_digest_section",
    "render_lines",
    "report_court_day",
    "run_night_chain_status",
    "task_status",
    "terminal_state",
]
