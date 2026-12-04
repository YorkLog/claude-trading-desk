"""盘中作战台两场(上午场 `endgame_plan_am` · 下午场 `endgame_plan`)终稿 HTML 数据看板 · 数据层(2026-09-28 · DEC-255 推广 ·
2026-11-12 展示面重做加执行官制四块 · 0-LLM · 只读).

## 它补的是什么

两槽每个交易日 T 各写一份终稿(am `endgame_plan-<T>-am-final.md` · pm `endgame_plan-<T>-final.md`),终稿网页
(`final_pages_data.gather` 取本模块 `build_endgame_dashboard` 的结果 · `final_pages_kinds` 排版)从这里拿库里的读数。
终稿是 LLM 写的散文 —— 现价、腿响没响、几点响的,都可能抄错或写完后又变了。⇒ **每个数都从 PG 读**,绝不从终稿
markdown 里抠;读不到的一律 `None`(网页印「—」),不猜、不补、不拿别的数顶替。

## 🔴 边界(共用读法在 `final_dashboard_data` · 见它的模块头)

- **只读**:自开会话 `SET TRANSACTION READ ONLY`;每段取数一层 SAVEPOINT,一段读挂只让那一段缺位(`notes` 记一句中文)。
- 🔴 **不读也不输出任何 confidence**:SQL 一个都不选;LLM 写进 PG 的一句话(段位依据 / 撤腿依据 / 事件裁定)印上卡面
  之前过 `scrub_text`,把「置信 / 信心 N / confidence」子句删掉(卡面禁显 · CLAUDE.md v7.1 第 4 条)。
- 0-LLM · 不写库 · 不推卡 · 不判断:只把两槽与机器已落库的事实搬上卡面(红线 8)。

## 哪一槽(`slot` 参数 → 槽)

渲染器对 am 终稿传 `slot="am 槽 10:00"`、对 pm 终稿传 `""` ⇒ **含 `am` 即 am 槽**(task_id `endgame_plan_am`),
否则 pm 槽(`endgame_plan`)。文件名日期 = 交易日 T。am 看板**不看 pm 槽的任何行**(as-of);pm 看板把 am 槽的议案数 /
段位当背景并排印(spec §0.3:pm 只许在 am 的收紧上再收紧)。

## as-of 截点(槽感知)

截点 = **本槽在 PG 里最后一笔写入的时刻**:本槽 task_id 的决策行 · `event_inbox.consumed_by = 本槽` · 作战台四张账本场写的行
(`desk_directives` / `desk_pass_ledger` / `desk_quick_check_rejections` 按 task_id · `desk_arrival_pending` 按 `verdict_by`)· 本槽半日窗内的
盘中撤腿(`veto_rule` 前缀 `distribution:` / `hard_red_flag:`)· 收紧(`mechanical_checks.tightened_at`)· 两槽产单
(`origin='endgame_plan'`)。后三类写入不带任务名,只能按时刻归槽 ⇒ 以午休 13:00 为界分 am / pm 半日窗。
一笔都没有(静默日)⇒ 退回名义截点 am 10:30 / pm 14:30(两槽 10:00 / 14:00 开跑,终稿通常半小时内落盘);上限 T 15:00。

为什么不用固定 10:45 / 15:00:固定截点会把槽写完之后的读数与扳机结果(尤其 pm 之后 14:48 尾盘扳机)印进看板,
回看时看板与终稿讲的不是同一刻;以「槽自己最后一笔写入」为准,即时渲染与事后重渲落在同一刻。

- 截点**含本刻**(截点就是本槽最后一笔写入 ⇒ 那一笔算已发生)。截点只管**机器状态**(读数行 · 腿截点前响没响 · 成交回报 ·
  入场带首版时刻):腿 `fired_at` 在截点后 ⇒ 截点时仍在途,
  `later` 如实写「截点后 hh:mm 触发」;预案截点后才进终态 ⇒ 截点时按「当日是否已有腿响」判 triggered / armed,并带 `later`。
- 撤防 / 取代没有时间戳 ⇒ 回看旧日时,截点后才撤的**非预案**腿不在「在途」里(宁缺不错;即时渲染时恰好精确)。
- 日线口径(近 30 日收盘 · 持仓快照 · 情绪相位 / regime)一律取 T 的**前一交易日**(T 当日收盘此刻还没有)。

## 字段 → 表.列(单一真相各在哪)

| 字段 | 来源 |
|---|---|
| `prev_trade_day` | `max(daily_quotes.trade_date) < T`(31 日内;更久无行 ⇒ None) |
| `context.*` | 共用读法 `final_dashboard_data._context`:`sentiment_phase_daily` / `regime_context` ≤ 前一交易日(显示标签)|
| 持仓面 | `holdings_eod_snapshot.positions`(main · 前一交易日 22:50 快照 = 进入 T 时的持仓);缺 ⇒ `holdings.list_active` 现值 + note |
| `day_pnl`(A / F1 · 今天盈亏两个数)| 起点 = `account_equity_daily`(前一交易日 eod_close · `detail[].shares` 昨收股数 · `price` 昨收 · `equity` 百分比分母);截点前的成交(下一行「今日成交」· 11-12 起机器记、之前回报 · 同一记账路径同一处理)按时序加减:卖出先扣昨收带进来的(成交价对昨收)、不够再扣今天买进的(成交价对买入价)= **已了结 · 当日**;截点时还在手的 = 昨收带进来剩下的 ×(截点现价 − 昨收)+ 今天买进剩下的 ×(截点现价 − 成交价)= **在手 · 当日浮动**;缺哪样 ⇒ 那个数 None + `missing` 写缺什么(合计里任何一只算不出 ⇒ 合计 None)|
| 今日成交 | `decisions` 成交事实行(`decision_class='execution'` · `source_chain.price / quantity_shares / quantity_pct`)∪ `update_log` 的 `dec128_execution` 条目(`record_execution`)· 截点前回报 |
| 现价 / 今日涨跌 / VWAP 偏离 | `intraday_readings_5min`(T · `ts ≤ 截点` 每票最新一行 · `stale_minutes` = 距当轮最新批次的分钟数)|
| 市场涨跌停 | 同表 `mkt_limit_up_cnt / mkt_limit_down_cnt`(炸板率 / 涨跌家数盘中无源 · 恒 NULL · 不印)|
| 保护位 / 执行止损 | 共用读法 `final_dashboard_data._SQL_SELL_LEVELS` + `_pick_protect_and_stop`(截点仍活)|
| 兑现锚 | 共用读法 `final_dashboard_data._SQL_REALIZE_KEY`(`target_prices.realize_target` 单键 · 截点前)|
| 夜庭段 | `decisions.cycle_phase`:该码 T 09:15 前最新一条(与就绪包「昨夜段」同取法 · 加 as-of)|
| 本槽议案 | `decisions`(task_id = 本槽 · 未作废 · 幂等键日期 = T;无键按北京日期 · spec §0.5 补跑沿用被补那日)· `update_log` 的 `dec218_reason_class` / `dec218_cycle_phase_basis` |
| 母裁决 | `decisions`(`parent_decision_id`)· 原始动作优先 `dec122_raw_action` |
| 预案 | `trade_plans`(T ∈ [trade_date, expiry] · 截点前建 · 活的或 T 开盘后才进终态)∪ 挂在本槽议案 / 母裁决名下的 |
| 腿 | 预案腿走共用读法 `final_dashboard_data.resolve_legs`(台账腿 / 预案内联腿);另收台账里当日截点前已触发 / 截点时在途的腿;内联腿「已触发」= `legs[i].last_check` 当日 pass(扳机核对痕迹 · `close_trigger._leg_passed_today` 同判据)|
| 本槽撤腿 | `trade_plans.status='vetoed'` ∧ `veto_rule` 前缀 ∈ `INTRADAY_VETO_RULE_PREFIXES` ∧ `updated_at` 在本槽半日窗 |
| 尾盘直入(pm)| `trade_plans`(`origin='endgame_plan'` ∧ side buy/add ∧ trade_date = T ∧ 非 vetoed · 截点前建)· 🔴 DEC-283 K10 起**无张数上限**(原写口计数函数与 ≤2 常量已删 · 底线由快核守)|
| 事件收件箱 | `event_inbox`(`consumed_by` = 本槽 · T)· 裁定 = `payload.disposition`;截点时仍未消化的条数 |
| 名字 / 收盘 | `stocks.name` / `daily_quotes.close`(不复权原价 · 与触发价同一价基 · ≤ 前一交易日 · 近 30 个交易日)|

## 作战台 · 执行官制(`desk` 段 · 2026-11-12 展示面重做 · DEC-338 W7a 换对象 · A 总览 / B 线 → 票 / C 指令账 / D 到价裁定 / E 叫醒与放过)

新表一律 `to_jsonb(行)` 读(今晚才加的列 / 旧库没有的列 ⇒ 键缺 ⇒ 那格「—」,不让整段读挂);每段一层 SAVEPOINT,读挂记进
`desk.errors[段]`(那一块印「本块取数失败:<原因>」)。全部按截点 as-of;每行带 `slot`(写方是两场之一按 task_id,机器行按 13:00 前后),
下午场看板把上午场的行当背景折叠。直接成交期(`FILL_ERA_DAY` 2026-11-12)之前指令没有成交状态 ⇒ `fill_known=False`,排版印「—†」。

| 字段 | 来源 |
|---|---|
| `desk.plan` / `gear` | `battle_plan_daily`(当日一行 · 环境档 = 顺势账预算 · 持仓剧本)· 有效档 = 夜里定档 + 截点前 `gear_log` 盘中改档(截点后的进 `later`)|
| `desk.directives` | `desk_directives`(依据类 · `basis_readings` 四样读数与意图 · 快核 · `price_trace.range` 区间 · `fill_status` / `filled_at` / `fill_price`)⋈ `decisions`(股数 · 价 · 撤回 `desk_withdraw` · 改挂取代 · 直接成交期之前的回报成交 `dec128_execution`)· 机器代卖 = `task_id='desk_unruled_auto_sell'` |
| `desk.arrivals` | `desk_arrival_pending`(裁定 · 用时 = `verdict_at − fired_at` · 首裁 `facts.first_verdict` · 机器代卖 `facts.auto_sell` · 暂不卖后再交 `facts.rehand_of` 链)|
| `desk.wakes` | `intraday_analysis`(`tactic_events` / `minute_watch` / `line_pulse` / `auction_panorama` 事件行 / `trigger_scan` 研究票点火 · anomaly · 机器行)· 事件名 = `analysis_layer.wake.event`(W0-SPEC §1.8)· 要不要答 = `wake.answer` · 回答 = `desk_pass_ledger`(`event_ref` 点名 / 理由里写事件号)· 事件前 `ANSWER_LEAD_MIN` ~ 后 `ANSWER_WINDOW_MIN` 分钟同票的指令 / 到价裁定;线脉搏 task 记的 unexplained 是「没答」|
| `desk.timeline`(G)| 当天每个决定按时间排(`decision_timeline` · 纯函数):指令(买入 = 入场类别 · 五行 · `price_trace.cited` 所引读数他写的值对真值过没过)· 放过(带读数 · 线脉搏机器记的没答不算)· 被拦(底线 · 所引读数核对 = 拒单行的行级 `facts.cited` · 写口只写这里)|
| `desk.opportunity`(H)| `opportunity_ledger_daily` / `opportunity_baseline_daily`(当日 · 收盘后 15:10 建 · 建于截点之后照印并标明)|
| `desk.passes_other` / `rejections` | 不对应单条事件的放过(尾盘必答 `tail#` · 按线写)· `desk_quick_check_rejections`(底线键 → `FLOOR_ZH`)|
| `desk.surface`(B)| 当下最强的线 → 线内成员表(`src/desk_panel/lines.py::load_surface` → `surface_view` · 本地面板同一个推导):线 = `line_facts.strongest_lines`(截点 as-of · 最强 10 条 · 唯一排序)∪ 持仓所在的线 · 线头读数 = `line_tick_5min` 截点前最后一拍(封板 / 炸板 / 近 15 分钟新增封板 / 线状态 / 龙头)· 成员 = `line_member_tick` 截点前最后一拍(角色 → 首封名次 → 涨幅 · 不截断)· 夜里判断 = `card_judgement`(线卡 / 票卡)· 执行官最新结论 = 截点前最后一条指令 / 放过 / 点名观察 / 被拦 |

## 新系统几块(派工单 F2-1 · 2026-11-27 · `desk.newsys` 段 · `newsys_reads` 一处取 · 每段一层 SAVEPOINT · 读挂只让那一段缺)

| 字段 | 来源(只调上游给的读口 · 没有读口的写只读 SQL 并在这里点名)|
|---|---|
| `newsys.playbook` / `pb_versions` | 只读 SQL `_SQL_PB_ASOF` + `playbook_asof`(按截点截版 · `playbook.snapshot_block` 同形状)· `night_base_map.playbook_revisions`(改前 → 改后)· 复核「还成立」那一句 = `playbook_versions.still_holds_reading`(只读 SQL)· 路径预案此刻命中 = `playbook.eval_cond`(纯读 · 线表 / 成员表截点前)|
| `newsys.initiative` | 包 D `desk_initiative.answers_of` · `unanswered(…, 本场, 截点)` · 该答 = `INITIATIVE_POINTS` ∩ 本场 ∩ ≤ 截点 |
| `newsys.conditions` / `hints` / `disputes` / `polarity` | 包 D `desk_conditions.of_day` · `user_hints.active_targets` · `fact_disputes.of_day` · `catalyst_disposals.of_day(…).polarity_log` |
| `newsys.panic_grid` / `panic_half` | 包 A `panic_grid_intraday.panic_grid_today(…, 截点)` · 包 B2 `desk_jobs.panic_half_positions`(账户卡 `account.panic_half` 同一个函数)|
| `newsys.boards` / `states` / `clusters` / `seesaw` | 包 B1 `line_facts.strength_board` / `capacity_board`(截点)· `desk_floors.object_state` 两栏(`night_base_map.object_state_pairs`)· `theme_cluster` 核心池(`night_base_map.cluster_view`)· `seesaw_pairs.live_spread` |
| `newsys.rulings` | 当天每一次改写(只读 SQL:`line_state_ruling` · `stock_line_ruling` · `object_role_ruling` 当天 · 截点前)· 之后 30 分钟内同对象上的买入 = 指令账同对象 / 同票 + `price_trace.rejudged_within_30m` |
| `newsys.exits` / `hold_readings` / `expect_settle` | `night_base_map.holding_exits`(两种止损 · 复核点 · 生效日 · 次日预期表)· `holding_readings_tick`(每仓截点前最后一拍 · 只读 SQL)· `holding_expect_settlement`(for_date = 今天 · 截点前结算 · 只读 SQL)|
| `newsys.ledger` / `handover` / `digests` | 包 B2 `attention_budget.wake_ledger(…, session=本场)` · `handover_of` · `digest_page.pages_of`(截点前)|
| `newsys.opp_classes` | 包 E2 `close_page_ledger.ledger_summary`(七类各自建没建 · 没建的写等谁)|
| 指令新几格 | `desk_directives` 整行 `to_jsonb`(`book` · `book_effective` · `book_basis` · `stop_basis` · `basis_readings.risk.{conviction, stop_anchor, stop_note, hold_today}` · `price_trace.{book, stop_anchor, rejudged_within_30m, next_day_plan}` · 快核回执 `facts.{sizing, holdings_cap}`)|
| 被拦两张表 | `desk_quick_check_rejections`(快核拒)∪ `desk_gate_rejections`(写口闸拒 · 包 A)|
| 放过新几格 | `desk_pass_ledger.{buy_if, blocked_by, condition_id}`(包 D · 只读 SQL 并到放过行)· 条件后来变没变 = 那条登记条件的状态 |

🔴 B2 / E2 第二段还没有的格(买得到的买点 `wake.buyable` · 主动出手时点事件 `initiative_point` · 尾盘窗三件事 · 机会账 ④ ~ ⑦ 类 ·
记分卡 ②④ · 滚动门槛 · 状态重判 / 初判裁状态 / 复核点 / 跷跷板翻转 / 回落守住 / 观察腿形态成立的叫醒)读不到时印「未建(等 …)」,不在这里算。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ
from src.db.pool import db_session

# 指令账 / 到价账的中文词表与 confidence 清洗在 `src/desk_panel/waiting.py`(本地作战面板同一份 · 面板进程不许 import 飞书栈);
# B 块「当下最强的线 → 线内成员表」的取数与推导在 `src/desk_panel/lines.py`(面板同一个 · 不写第二套 · DEC-338 W7a)
from src.desk_panel.waiting import (
    BASIS_KIND_ZH,
    DESK_ACTION_ZH,
    DESK_BUY_ACTIONS,
    FILL_ZH,
    LEG_KIND_ZH,
    UNRULED_SELL_TASK,
    parse_ts,
    when,
)
from src.desk_panel.waiting import scrub_text as _scrub_text
from src.feishu.dash_cards import withdrew_remainder_of
from src.feishu.dash_kit import status_zh
from src.feishu.final_dashboard_data import (
    _CLOSES_LOOKBACK_DAYS,
    _SQL_CLOSES,
    _SQL_NAMES,
    _SQL_REALIZE_KEY,
    _SQL_SELL_LEVELS,
    CLOSES_N,
    _context,
    _in_error,
    _int,
    _num,
    _origins,
    _pick_protect_and_stop,
    _px,
    _q,
    leg_label,
    price_bounds,
    resolve_leg,
    resolve_legs,
    row_verdict,
    verdict_label,
)

logger = get_logger("feishu")

_ACCOUNT = "main"
#: 槽 → Layer 2 task_id(spec 头:同一份 spec、两个条目)
SLOT_TASK: dict[str, str] = {"am": "endgame_plan_am", "pm": "endgame_plan"}
SLOT_LABEL: dict[str, str] = {"am": "am 槽 10:00", "pm": "pm 槽 14:00"}
#: 槽名义截点(槽在 PG 里一笔都没写时退回它 · 10:00 / 14:00 开跑 + 半小时)
_NOMINAL_CUTOFF: dict[str, time] = {"am": time(10, 30), "pm": time(14, 30)}
#: 上下午分界:撤腿 / 收紧 / 两槽产单不带任务名,只能按时刻归槽
_NOON = time(13, 0)
#: 夜庭段的「夜」:T 开盘前(集合竞价 09:15 起)最后一条带段位的决策
_DAY_OPEN = time(9, 15)
#: 截点上限(收盘)
_CLOSE = time(15, 0)
_DATA_DAY_LOOKBACK_DAYS = 31
#: 读数停更判据(与 `intraday_readings.STALE_READING_MIN` 同值 · #689)
STALE_MIN = 15
#: 盘中撤腿两类前缀(取自 `trade_plan_tools.INTRADAY_VETO_RULE_PREFIXES` 里撤腿的那两类 · 另两类 `playbook_*` 已退场;SQL 里用 LIKE 前缀)
_INTRADAY_VETO_PREFIXES = ("distribution:", "hard_red_flag:")

#: 盘中动作依据类五选一(`record_decision.ReasonClassLiteral` · 闸门 21)→ 中文 · 查不到原样印
REASON_ZH: dict[str, str] = {
    "pre_registered": "读数腿命中",
    "hard_red_flag": "硬红旗",
    "distribution": "派发",
    "carrier_conversion": "载体转换",
    "upstream_fact_check": "上游事实补核",
}
#: 事件收件箱类型 → 中文(`event_sentinel` / `direction_phase_leg_guard` 写方词表 · 查不到原样印)
EVENT_ZH: dict[str, str] = {
    "position_move": "持仓急动",
    "plan_move": "预案票急动",
    "sector_spike": "板块异动",
    "cls_urgent": "快讯加急",
    "policy_urgent": "政策加急",
    "plan_review": "预案复核",
}
EVENT_KIND_ZH: dict[str, str] = {"ladder_leader": "梯队龙头", "limit_wave": "涨停潮"}
#: 无腿名的台账腿按武装方起名(`trigger_ledger` 武装方白名单 · 查不到走 `leg_label`)
ARMER_LEG_LABELS: dict[str, str] = {
    "position_guard": "残仓保护位",
    "profit_guard": "浮盈保护腿",  # DEC-278 ④ R1(挂卖出单 · executable · 卖一半)
    "kill_materialize": "证伪腿",
    "unlock_materialize": "解禁日历腿",
    "dossier_gate": "档案价位观察腿",
    "ignition_watch_materialize": "点火观察腿",
}
_KILL_LEG_RE = re.compile(r"^kill_(\d+)$")

#: 预案活着的状态(`trade_plans` 状态机 · 其余为终态)
_LIVE_PLAN = frozenset({"born", "provisional", "armed", "triggered", "partial"})
#: 预案进看板输出的键(持仓卡 / 议案卡 / 无议案动作卡同一份 · `plan_view` 里的 datetime 等内部键不出)
_PLAN_OUT_KEYS = (
    "plan_id",
    "side",
    "origin",
    "status",
    "status_asof",
    "later",
    "veto_rule",
    "updated_hhmm",
    "trade_date",
    "expiry",
    "target_pct",
)
#: 腿「在途」的状态(截点时)
_ARMED_STATES = frozenset({"armed", "pending_arm", "born", "provisional"})

# ── 作战台 · 执行官制(B~E 块)常量 ──
#: DEC-332 执行官直接成交期起点:之前的指令没有成交状态(`desk_directives.fill_status` 空)⇒ 那几格印「—†」
FILL_ERA_DAY = date(2026, 11, 12)
#: 卖出腿到价执行官没裁 ⇒ 机器照腿代卖的指令行 task_id `UNRULED_SELL_TASK`(词表在 `src/desk_panel/waiting.py` · 上面 import ·
#:   那批合入生产库之前一行都没有 ⇒ 计数格印「—†」)· 买入侧动作 / 动作 / 依据类 / 成交状态 / 腿类的中文同在那里
#: 叫醒事件的写方(= 包 B2 `line_pulse.MUST_ANSWER_TASKS` 那几个 · 宽基脉搏不叫醒 · `desk_conditions` 登记条件成立(包 D)·
#:   `desk_wake` 恐慌格 / 主动出手时点 · `trigger_scan` 只认研究票点火与盘中硬催化两类 · `auction_panorama` 只认事件行 —— 见 `_SQL_DESK_WAKES` 的过滤)
WAKE_TASKS = (
    "tactic_events",
    "minute_watch",
    "line_pulse",
    "auction_panorama",
    "trigger_scan",
    "desk_conditions",
    "desk_wake",
)
ANSWER_LEAD_MIN = 5
ANSWER_WINDOW_MIN = 60
#: 执行官主动性(`desk_act._INITIATIVE_CN` 现行那几个 · 已停产的历史值原样印)
INITIATIVE_ZH: dict[str, str] = {
    "desk_entry": "盘中买入",
    "add_intraday": "盈利仓加仓",
    "rotation": "换仓",
    "conservative": "保守",
}
#: `basis_readings` 的键 → 中文(四样读数 `desk_act.DISCRETION_READING_LABELS` 同词 · 其余是硬条款 / 坚持 / 读数变化的键)
READING_ZH: dict[str, str] = {
    "tape_absorb": "分时承接",
    "big_order_dir": "大单方向",
    "sector_strength": "板块强度",
    "order_book": "十档",
    "intent": "意图",
    "condition_met": "条件成立",
    "user_words": "用户原话",
    "desk_view": "执行官意见",
    "readings": "读数",
}
#: 硬条款读数的几个短键(拼成一句「stop below 79.9 · 读数 79.86 @09:31」)
_HARD_KEYS = ("ref", "op", "value", "observed", "at", "market_ref", "market_value")
_OP_ZH = {"below": "跌破", "above": "突破", "close_below": "收破", "close_above": "收上"}
#: 到价裁定(`arrival_router.VERDICT_LABELS` 的值)→ 中文
ARRIVAL_VERDICT_ZH: dict[str, str] = {
    "buy": "买",
    "sell": "卖",
    "watch": "看",
    "abandon": "放弃",
    "hold": "暂不卖",
    "wait": "等(已退役)",
}
ARRIVAL_STATUS_ZH: dict[str, str] = {
    "awaiting_ai": "待执行官裁",
    "watching": "看窗中",
    "ai_resolved": "已裁",
    "timeout_pushed": "超时(没裁 ⇒ 不成交)",
    "expired": "过期",
}
PATH_ZH: dict[str, str] = {
    "intraday": "盘中",
    "auction": "竞价",
    "close": "尾盘",
    "near_miss": "到过未触发",
}
#: 快核底线键 → 中文(面板同一张 · `src/desk_panel/lines.py::FLOOR_ZH` · 查不到原样印)
from src.desk_panel.lines import FLOOR_ZH, cited_text, rejection_cited  # noqa: E402


#: 叫醒事件名(W0-SPEC §1.8 · W2b 回执事件表)→ 中文 · 线那一族取 `line_pulse.EVENT_CN`(一处)· 旧行的 `line_pulse` / `tactic` 照认
def _wake_event_zh() -> dict[str, str]:
    from src.fetch.line_pulse import EVENT_CN

    return {
        **EVENT_CN,
        "leader_first_seal": "龙头首封",
        "leader_blowup": "龙头炸板",
        "leader_reseal": "龙头回封",
        "member_blowup": "成员炸板",
        "member_reseal": "成员回封",
        "absorb_held": "承接住",
        "ignition_broken": "点火位跌破",
        "weak_to_strong": "弱转强",
        "weak_to_strong_failed": "弱转强没成",
        "breakout_start": "突破起",
        "tail_confirm": "尾盘确认",
        "tail_sneak": "尾盘偷袭",
        "sow_break": "放量破位",
        "research_ignition": "研究票点火(观察腿到价)",
        "catalyst_hit": "盘中硬催化",
        "no_new_low": "回落守住",
        "reseal_window": "回封窗",
        "condition_met": "登记条件成立",
        "initiative_point": "主动出手时点",
        "panic_grid": "恐慌格成立",
        "panic_topup": "恐慌半仓补不补",
        "state_rejudge": "状态重判",
        "line_state_initial": "机器初判派发确认(模型没裁)",
        "review_point": "复核点到了",
        "seesaw_flip": "跷跷板翻转",
        "holding_underperform": "持仓该强不强",
        "holding_positive": "持仓正面事件",
        "holding_expect_miss": "持仓次日不及",
        "holding_structure_broken": "当天买入仓已破结构位(读数)",
        "holding_sow_break": "持仓放量破位",
        "holding_auction_miss": "持仓竞价不及",
        "holding_blowup": "持仓炸板",
        "holding_gap_fade": "持仓高开走弱",
        "holding_level": "持仓到价位",
        "holding_seal_weakening": "持仓封单骤减",
        "directive_px": "在途买单离开限价又落回",
        "auction_table": "竞价表",
        "panic_leg_due": "夜里那条宽基腿的到点叫醒(已退役 · 旧行)",
        "tail_window": "尾盘窗",
        "line_pulse": "线脉搏(旧行)",
        "tactic": "战法事件(旧行)",
    }


WAKE_EVENT_ZH: dict[str, str] = _wake_event_zh()

# ════════════════════════════════════ SQL(全部只读 · 不选任何 confidence 类列 · 每条带 eg: 标签便于排障) ════════════════════════════════════

#: 🔴 主查询(失败就抛 —— 那不是「本槽没写」,不能伪装成 None)· 取两天窗,归属交 `attribute_slot_rows`
_SQL_SLOT_ROWS = """/* eg:slot_rows */
SELECT d.decision_id::text AS decision_id, d.task_id, d.stock_code AS code,
       d.action_type::text AS action_type, d.decision_class, d.cycle_phase,
       d.parent_decision_id::text AS parent_id, d.created_at, d.idempotency_key,
       d.size_hint, d.target_position_pct, d.realize_window_td, d.realize_basis, d.update_log
  FROM decisions d
 WHERE d.task_id = ANY(%(tasks)s) AND d.voided_at IS NULL
   AND d.created_at >= %(lo)s AND d.created_at < %(hi)s
 ORDER BY d.created_at, d.decision_id
"""
#: 当日有没有任何盘中痕迹(本槽零写入时判「整板有没有东西可看」· 非交易日 ⇒ 全假 ⇒ None)
_SQL_TRACE = """/* eg:trace */
SELECT EXISTS (SELECT 1 FROM intraday_readings_5min WHERE trade_date = %(d)s) AS readings,
       EXISTS (SELECT 1 FROM trigger_ledger WHERE fired_at >= %(lo)s AND fired_at < %(hi)s) AS fired,
       EXISTS (SELECT 1 FROM trade_plans WHERE trade_date = %(d)s) AS plans,
       EXISTS (SELECT 1 FROM event_inbox WHERE consumed_by = %(task)s
                 AND consumed_at >= %(lo)s AND consumed_at < %(hi)s) AS events
"""
#: 本槽不带任务名的写入(撤腿 / 收紧 / 产单)在半日窗里的最后一刻 + 本槽消化收件箱的最后一刻 · 截点用
_SQL_SLOT_WRITES = """/* eg:slot_writes */
SELECT
  (SELECT max(e.consumed_at) FROM event_inbox e
    WHERE e.consumed_by = %(task)s AND e.consumed_at >= %(lo)s AND e.consumed_at < %(hi)s) AS events_at,
  (SELECT max(p.updated_at) FROM trade_plans p
    WHERE p.status = 'vetoed'
      AND (p.veto_rule LIKE 'distribution:%%' OR p.veto_rule LIKE 'hard_red_flag:%%')
      AND p.updated_at >= %(half_lo)s AND p.updated_at < %(half_hi)s) AS veto_at,
  (SELECT max(p.created_at) FROM trade_plans p
    WHERE p.origin = 'endgame_plan' AND p.created_at >= %(half_lo)s AND p.created_at < %(half_hi)s) AS plan_at,
  (SELECT max(x.ts) FROM (
      -- CASE 保证先核形态再转型(AND 两侧的求值顺序 PG 不保证)
      SELECT CASE WHEN (t.mechanical_checks->>'tightened_at') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}'
                  THEN (t.mechanical_checks->>'tightened_at')::timestamptz END AS ts
        FROM trigger_ledger t WHERE t.mechanical_checks ? 'tightened_at') x
    WHERE x.ts >= %(half_lo)s AND x.ts < %(half_hi)s) AS tighten_at
"""
_SQL_PREV_DAY = """/* eg:prev_day */
SELECT max(trade_date) AS d FROM daily_quotes
 WHERE trade_date < %(d)s AND trade_date >= %(lo)s
"""
_SQL_SNAPSHOT = """/* eg:snapshot */
SELECT snapshot_date, positions FROM holdings_eod_snapshot
 WHERE account_id = %(acct)s AND snapshot_date = %(d)s
"""
#: 前一交易日收盘的逐票股数与权益(`account_equity_daily` · eod_close · 今天盈亏两个数的起点:昨收带进来几股 · 百分比的分母)
_SQL_PREV_EQUITY = """/* eg:prev_equity */
SELECT e.trade_date, e.equity, e.detail FROM account_equity_daily e
 WHERE e.account_id = %(acct)s AND e.trade_date = %(d)s
"""
#: 成交事实行(用户自主成交走 record_decision 的 execution 通道 · 截点前回报)
_SQL_FILLS_EXEC = """/* eg:fills_exec */
SELECT d.decision_id::text AS decision_id, d.stock_code AS code, d.action_type::text AS action_type,
       d.created_at AS reported_at, d.source_chain->>'price' AS price,
       d.source_chain->>'quantity_shares' AS shares, d.source_chain->>'quantity_pct' AS qty_pct
  FROM decisions d
 WHERE d.decision_class = 'execution' AND d.voided_at IS NULL AND d.domain = 'stocks'
   AND d.created_at >= %(lo)s AND d.created_at <= %(cut)s
 ORDER BY d.created_at, d.decision_id
"""
#: `record_execution` 回写的执行条目(update_log · 冲正过的带 voided_at 不算)· 日期先粗筛,截点在 python 侧按回报时刻判
_SQL_FILLS_REC = """/* eg:fills_rec */
SELECT d.decision_id::text AS decision_id, d.stock_code AS code, d.action_type::text AS action_type,
       e.value->>'executed_at' AS executed_at, e.value->>'recorded_at' AS recorded_at,
       e.value->>'fill_price' AS price, e.value->>'quantity_shares' AS shares,
       e.value->>'quantity_pct' AS qty_pct
  FROM decisions d,
       jsonb_array_elements(CASE WHEN jsonb_typeof(d.update_log) = 'array'
                                 THEN d.update_log ELSE '[]'::jsonb END) AS e(value)
 WHERE d.actually_executed IS TRUE AND d.domain = 'stocks'
   AND e.value->>'audit' = 'dec128_execution' AND e.value->>'voided_at' IS NULL
   AND (left(COALESCE(e.value->>'recorded_at', ''), 10) = %(dstr)s
        OR left(COALESCE(e.value->>'executed_at', ''), 10) = %(dstr)s)
"""
#: 母裁决 / 预案来源裁决(兑现单键只挂买入侧腿 · 原始动作优先庭写口 `dec122_raw_action`)
_SQL_DECISIONS_BY_ID = """/* eg:decisions_by_id */
SELECT d.decision_id::text AS decision_id, d.task_id, d.stock_code AS code,
       d.action_type::text AS action_type, d.decision_class, d.cycle_phase, d.created_at,
       d.size_hint, d.target_position_pct, d.realize_window_td, d.realize_basis,
       d.target_prices->>'realize_target' AS realize_target,
       (SELECT x.e->>'raw_action'
          FROM jsonb_array_elements(
                 CASE WHEN jsonb_typeof(d.update_log) = 'array' THEN d.update_log
                      ELSE '[]'::jsonb END) WITH ORDINALITY AS x(e, i)
         WHERE x.e->>'audit' = 'dec122_raw_action'
         ORDER BY x.i DESC LIMIT 1) AS raw_action
  FROM decisions d
 WHERE d.decision_id = ANY(%(ids)s::uuid[])
"""
#: 夜庭段(就绪包「昨夜段」同取法:该码最近一条带 cycle_phase 的决策 · 加 T 开盘前截点)
_SQL_NIGHT_PHASE = """/* eg:night_phase */
SELECT DISTINCT ON (d.stock_code) d.stock_code AS code, d.cycle_phase, d.task_id, d.created_at
  FROM decisions d
 WHERE d.stock_code = ANY(%(codes)s) AND d.voided_at IS NULL AND d.domain = 'stocks'
   AND d.cycle_phase IS NOT NULL AND d.created_at < %(before)s
 ORDER BY d.stock_code, d.created_at DESC, d.decision_id DESC
"""
#: 预案:T 在 [trade_date, expiry] 内、截点前建、活的或 T 开盘后才进终态(`on_day`)∪ 挂在本槽议案 / 母裁决名下的
_SQL_PLANS = """/* eg:plans */
SELECT x.* FROM (
  SELECT p.plan_id::text AS plan_id, p.trade_date, p.code, p.side, p.origin,
         p.source_decision_id::text AS decision_id, p.status, p.veto_rule, p.legs, p.expiry,
         p.created_at, p.updated_at, p.triggered_at, p.target_position_pct,
         (p.trade_date <= %(d)s AND (p.expiry IS NULL OR p.expiry >= %(d)s)
          AND (p.status IN ('born', 'provisional', 'armed', 'triggered', 'partial')
               OR p.updated_at >= %(open)s)) AS on_day
    FROM trade_plans p
   WHERE p.created_at <= %(cut)s
) x
 WHERE x.on_day OR x.decision_id = ANY(%(ids)s::text[])
 ORDER BY x.created_at, x.plan_id
"""
#: 台账腿:当日截点前已触发 / 截点时在途(`on_day`)∪ 预案引用的 / 预案名下的 / 挂在议案与母裁决名下的
_SQL_LEGS = """/* eg:legs */
SELECT x.* FROM (
  SELECT t.trigger_id, t.code, t.trigger_type, t.value, t.status, t.tier, t.arm_side, t.leg,
         t.action_on_fire, t.armed_by, t.armed_at, t.fired_at, t.fired_price, t.disposed_at, t.stop_price,
         t.valid_window, t.mechanical_checks, t.expiry,
         t.playbook_id::text AS plan_id, t.source_decision_id::text AS decision_id,
         (t.armed_at <= %(cut)s AND (
              (t.fired_at >= %(lo)s AND t.fired_at <= %(cut)s)
           OR ((t.expiry IS NULL OR t.expiry >= %(d)s)
               AND (t.status IN ('armed', 'pending_arm')
                    OR (t.status = 'fired' AND t.fired_at > %(cut)s))))) AS on_day
    FROM trigger_ledger t
) x
 WHERE x.on_day OR x.trigger_id = ANY(%(tids)s::bigint[])
    OR x.plan_id = ANY(%(pids)s::text[]) OR x.decision_id = ANY(%(dids)s::text[])
 ORDER BY x.trigger_id
"""
#: 读数表:每票截点前最新一行 + 距当轮最新批次的分钟数(与 `intraday_readings.latest_rows` 同口径 · 加截点)
_SQL_READINGS = """/* eg:readings */
WITH last AS (
    SELECT max(ts) AS batch_ts FROM intraday_readings_5min
     WHERE trade_date = %(d)s AND ts <= %(cut)s
)
SELECT DISTINCT ON (r.code) r.code, r.ts, r.price, r.pct_change, r.vwap_rel, r.big_net_day,
       r.buy_sell_ratio, r.seal_ratio, r.blowup_cnt, r.boards, r.lvl_prev_close,
       (extract(epoch FROM (last.batch_ts - r.ts)) / 60)::int AS stale_minutes
  FROM intraday_readings_5min r, last
 WHERE r.trade_date = %(d)s AND r.ts <= %(cut)s AND r.code = ANY(%(codes)s)
 ORDER BY r.code, r.ts DESC
"""
_SQL_MARKET = """/* eg:market */
SELECT ts, mkt_limit_up_cnt, mkt_limit_down_cnt FROM intraday_readings_5min
 WHERE trade_date = %(d)s AND ts <= %(cut)s
   AND (mkt_limit_up_cnt IS NOT NULL OR mkt_limit_down_cnt IS NOT NULL)
 ORDER BY ts DESC LIMIT 1
"""
_SQL_EVENTS = """/* eg:events */
SELECT e.event_id, e.detected_at, e.consumed_at, e.event_type, e.code, e.sector, e.direction,
       e.payload->>'kind' AS kind, e.payload->>'boards' AS boards, e.payload->>'pct_chg' AS pct_chg,
       e.payload->>'price' AS price, e.payload->>'title' AS title, e.payload->>'topic' AS topic,
       e.payload->>'from_count' AS from_count, e.payload->>'to_count' AS to_count,
       e.payload->>'disposition' AS disposition
  FROM event_inbox e
 WHERE e.consumed_by = %(task)s AND e.consumed_at >= %(lo)s AND e.consumed_at < %(hi)s
 ORDER BY e.detected_at, e.event_id
"""
_SQL_EVENTS_PENDING = """/* eg:events_pending */
SELECT count(*) AS n FROM event_inbox
 WHERE trade_date = %(d)s AND detected_at <= %(cut)s
   AND (consumed_at IS NULL OR consumed_at > %(cut)s)
"""

# ── 作战台 · 执行官制(2026-11-12 展示面重做 · B~E 块)· 新表一律 `to_jsonb(行)`:列缺(旧库 / 今晚才加的列)⇒ 键缺 ⇒ 那格「—」,不让整段读挂 ──

#: 本场作战台写入的最后一刻(指令 · 放过 · 到价裁定 · 快核拒)· 截点同一约定「本场最后一笔写入」
_SQL_DESK_WRITES = """/* eg:desk_writes */
SELECT
  (SELECT max(x.created_at) FROM desk_directives x WHERE x.trade_date = %(d)s AND x.task_id = %(task)s) AS dir_at,
  (SELECT max(x.created_at) FROM desk_pass_ledger x WHERE x.trade_date = %(d)s AND x.task_id = %(task)s) AS pass_at,
  (SELECT max(x.verdict_at) FROM desk_arrival_pending x WHERE x.trade_date = %(d)s AND x.verdict_by = %(task)s) AS arr_at,
  (SELECT max(x.created_at) FROM desk_quick_check_rejections x
    WHERE x.trade_date = %(d)s AND x.task_id = %(task)s) AS rej_at
"""
#: 当日作战计划(`query_battle_plan` 同一行 · 整行转 JSON:列缺 ⇒ 键缺)
_SQL_BATTLE_PLAN = """/* eg:battle_plan */
SELECT to_jsonb(b) AS j FROM battle_plan_daily b WHERE b.plan_date = %(d)s
"""
#: 当日指令账(`battle_plan_snapshot.directives` 同口径:改挂取代 / 执行官撤回 / 成交冲正分开认)+ 指令那条决策的股数与价 +
#: 直接成交期之前的成交回报(`record_execution` 把指令那条决策自己置成交 · update_log `dec128_execution`)
_SQL_DESK_DIRECTIVES = """/* eg:desk_directives */
SELECT to_jsonb(dd) - 'user_ack' AS dd, d.action_type::text AS action_type,
       COALESCE(d.t_isolated, false) AS t_isolated, d.voided_at, d.void_reason,
       d.source_chain->>'quantity_shares' AS sc_shares, d.source_chain->>'price' AS sc_price,
       d.source_chain->>'quantity_pct' AS sc_pct,
       (SELECT e FROM jsonb_array_elements(CASE WHEN jsonb_typeof(d.update_log) = 'array'
                                                THEN d.update_log ELSE '[]'::jsonb END) e
         WHERE e->>'audit' = 'desk_withdraw' ORDER BY e->>'at' DESC LIMIT 1) AS withdraw,
       (SELECT jsonb_agg(e ORDER BY e->>'recorded_at')
          FROM jsonb_array_elements(CASE WHEN jsonb_typeof(d.update_log) = 'array'
                                         THEN d.update_log ELSE '[]'::jsonb END) e
         WHERE e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL) AS reported_fills
  FROM desk_directives dd LEFT JOIN decisions d ON d.decision_id = dd.decision_id
 WHERE dd.trade_date = %(d)s
 ORDER BY dd.created_at
"""
_SQL_DESK_ARRIVALS = """/* eg:desk_arrivals */
SELECT to_jsonb(a) - 'card' AS a FROM desk_arrival_pending a
 WHERE a.trade_date = %(d)s ORDER BY a.arrival_id
"""
_SQL_DESK_PASSES = """/* eg:desk_passes */
SELECT p.id, p.task_id, p.line_key, p.event_ref, p.codes, p.kind, p.reason, p.readings, p.created_at
  FROM desk_pass_ledger p WHERE p.trade_date = %(d)s ORDER BY p.id
"""
#: 放过账新三列(包 D · 迁移 0348:哪条读数变了就买 `buy_if` · 被哪道闸拦 `blocked_by` · 自动登记的条件号)· 单独一条 · 列缺只让这一段缺
_SQL_DESK_PASS_EXTRAS = """/* eg:desk_pass_extras */
SELECT p.id, p.buy_if, p.blocked_by, p.condition_id FROM desk_pass_ledger p WHERE p.trade_date = %(d)s
"""
#: 放过账「哪本账」一列(记分那一路迁移 0353 加 `desk_pass_ledger.book` · 顺势 / 逆向 / 事件 · 可空)· 先看列在不在 ⇒ 不在就不读(不报错 · 卡上印「没标哪本账」)
_SQL_DESK_PASS_BOOK_COL = """/* eg:desk_pass_book_col */
SELECT 1 AS ok FROM information_schema.columns
 WHERE table_schema = current_schema() AND table_name = 'desk_pass_ledger' AND column_name = 'book' LIMIT 1
"""
_SQL_DESK_PASS_BOOK = """/* eg:desk_pass_book */
SELECT p.id, p.book FROM desk_pass_ledger p WHERE p.trade_date = %(d)s
"""
#: 写口闸拒(包 A · `desk_gate_rejections` · 与快核拒并排两张表 · 读口 `desk_rejections.rejections_of` 同两表)
_SQL_DESK_GATE_REJECTIONS = """/* eg:desk_gate_rejections */
SELECT g.id, g.task_id, g.code, g.action, g.side, g.gate_key, g.receipt, g.basis_kind, g.user_insist, g.created_at,
       g.args_digest
  FROM desk_gate_rejections g WHERE g.trade_date = %(d)s ORDER BY g.id
"""
_SQL_DESK_REJECTIONS = """/* eg:desk_rejections */
SELECT r.id, r.task_id, r.code, r.action, r.pct, r.reasons, r.facts, r.created_at
  FROM desk_quick_check_rejections r WHERE r.trade_date = %(d)s ORDER BY r.id
"""
#: 叫醒事件(战术事件 · 分钟盯盘 · 线脉搏的机器行 · 作战台事件流 TACTIC / LINE_PULSE 同源)· 不选 confidence 列 ·
#: `created_at` 无时区 = 北京墙钟(按日期取、截点在 python 侧判)
_SQL_DESK_WAKES = """/* eg:desk_wakes */
SELECT ia.id, ia.task_id, ia.created_at, ia.stock_codes,
       ia.analysis_layer->>'event_type' AS event_type, ia.analysis_layer->>'state' AS state,
       ia.analysis_layer->>'label' AS label, ia.analysis_layer->>'summary' AS summary,
       ia.analysis_layer->>'name' AS ev_name, ia.analysis_layer->>'line_key' AS line_key,
       ia.analysis_layer->>'path' AS path, ia.analysis_layer->'role'->>'line_name' AS role_line,
       ia.analysis_layer->'wake' AS wake
  FROM intraday_analysis ia
 WHERE ia.date = %(d)s AND ia.category = 'anomaly' AND ia.task_id = ANY(%(tasks)s)
   AND ia.source_type = 'local_fetch'
   AND (ia.task_id <> 'trigger_scan' OR ia.analysis_layer->>'event_type' IN ('research_ignition', 'catalyst_hit'))
 ORDER BY ia.id
"""
#: 机会账当日(W3 · 收盘后 15:10 建 · 20:40 补算 · 盘面给过什么 对 执行官做了什么)· 只读
_SQL_OPPORTUNITY = """/* eg:opportunity */
SELECT trade_date, line_key, code, moment, line_rank, role, moment_ts, moment_price, ret_to_close, ret_to_o1,
       ret_to_c1, ret_to_c3, o1_buyable, desk_outcome, entry_class, cell_missing, built_at,
       to_jsonb(o)->>'source_class' AS source_class
  FROM opportunity_ledger_daily o WHERE trade_date = %(d)s ORDER BY line_rank NULLS LAST, line_key, code, moment
"""
_SQL_OPPORTUNITY_BASE = """/* eg:opportunity_base */
SELECT line_key, baseline, codes, entry_ts, ret_to_close, ret_to_o1, ret_to_c1, ret_to_c3, applicable, note, built_at
  FROM opportunity_baseline_daily WHERE trade_date = %(d)s ORDER BY line_key, baseline
"""
#: 🔴 2026-11-16 R1 · 市场亏钱闸当天的经过:盘中锁存态 + 放行记录(`quick_gate_readings.releases` · 开盘锁的放行也在这里)+
#:   开盘锁有没有(服务这天的 `env_gear_daily.quick_gate_close`)· 恒返一行(盘中行缺 ⇒ 盘中列为 NULL · 开盘锁照读)
_SQL_ENV_INTRADAY = """/* eg:env_intraday */
SELECT e.quick_gate_hit, e.quick_gate_at, e.quick_gate_readings, e.last_loss_n, e.last_at,
       (SELECT g.quick_gate_close FROM env_gear_daily g WHERE g.for_trade_date = %(d)s
         ORDER BY g.as_of_date DESC LIMIT 1) AS open_close
  FROM (SELECT 1) AS one LEFT JOIN env_intraday_state e ON e.trade_date = %(d)s
"""

# ════════════════════════════════════ 纯函数(单测直接调) ════════════════════════════════════


def slot_of(slot: str | None) -> str:
    """渲染器传来的槽标签 → `am` / `pm`(含 am 即 am 槽 · 其余一律 pm 槽)."""
    return "am" if "am" in str(slot or "").lower() else "pm"


def key_day(key: Any) -> date | None:
    """幂等键 `<task_id>:<YYYYMMDD>:<code>:<action>:<hash8>` 的日期段 · 两种写法都认 · 解析不了 ⇒ None."""
    parts = str(key or "").split(":")
    if len(parts) < 2:
        return None
    raw = parts[1].strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def hhmm(v: Any) -> str | None:
    ts = parse_ts(v)
    return ts.strftime("%H:%M") if ts else None


def stamp(v: Any) -> str | None:
    """`MM-DD HH:MM`(母裁决多在前一夜 · 日期必须印出来)."""
    ts = parse_ts(v)
    return ts.strftime("%m-%d %H:%M") if ts else None


def attribute_slot_rows(rows: Iterable[Mapping[str, Any]], day: date) -> list[dict[str, Any]]:
    """两槽行归属交易日:幂等键日期 = T ⇒ 归 T(spec §0.5 补跑沿用被补那日);无可解析键 ⇒ 按北京日期."""
    out: list[dict[str, Any]] = []
    for r in rows:
        kd = key_day(r.get("idempotency_key"))
        if kd is not None:
            if kd == day:
                out.append(dict(r))
            continue
        ca = parse_ts(r.get("created_at"))
        if ca is not None and ca.date() == day:
            out.append(dict(r))
    return out


def log_entries(update_log: Any, audit: str) -> list[Mapping[str, Any]]:
    if not isinstance(update_log, list):
        return []
    return [e for e in update_log if isinstance(e, Mapping) and e.get("audit") == audit]


def reason_class_of(update_log: Any) -> str | None:
    """盘中动作依据类(`dec218_reason_class` 最后一条)."""
    hits = log_entries(update_log, "dec218_reason_class")
    rc = hits[-1].get("reason_class") if hits else None
    return str(rc) if rc else None


def phase_basis_of(update_log: Any) -> list[str]:
    """段位依据(`dec218_cycle_phase_basis` 最后一条的 basis 列表 · 只收字符串)."""
    hits = log_entries(update_log, "dec218_cycle_phase_basis")
    basis = hits[-1].get("basis") if hits else None
    return (
        [str(b) for b in basis if isinstance(b, str) and b.strip()]
        if isinstance(basis, list)
        else []
    )


def raw_action_of(update_log: Any) -> str | None:
    hits = log_entries(update_log, "dec122_raw_action")
    ra = hits[-1].get("raw_action") if hits else None
    return str(ra) if ra else None


def reason_label(rc: str | None) -> str | None:
    return REASON_ZH.get(str(rc), str(rc)) if rc else None


# 🔴 卡面禁显 confidence(CLAUDE.md v7.1 第 4 条):LLM 写进 PG 的依据 / 裁定文本常带「置信 6→5」「(置信 5)」——
#    印上卡面之前删掉那一个子句。清洗的正则与判法在 `src/desk_panel/waiting.py::scrub_text`(本看板与本地作战面板共用 · 只此一处)。
# rule:confidence.input_only
def scrub_text(s: Any, limit: int | None = None) -> str | None:
    """LLM 写进 PG 的一句话 → 卡面可印形态:删掉 confidence 子句 · 折叠空白 · 超长截断加「…」· 空 ⇒ None."""
    return _scrub_text(s, limit)


def slot_cutoff(day: date, slot: str, writes: Iterable[Any]) -> tuple[datetime, str]:
    """截点 = 本槽最后一笔写入(上限 T 15:00)· 一笔都没有 ⇒ 名义截点 · 返 (截点, 依据 `slot_last_write` / `nominal`)."""
    cands = [ts for w in writes if (ts := parse_ts(w)) is not None]
    cap = datetime.combine(day, _CLOSE, tzinfo=_CN_TZ)
    if cands:
        return min(max(cands), cap), "slot_last_write"
    return datetime.combine(day, _NOMINAL_CUTOFF[slot], tzinfo=_CN_TZ), "nominal"


def half_window(day: date, slot: str) -> tuple[datetime, datetime]:
    """不带任务名的写入(撤腿 / 收紧 / 产单)按时刻归槽:am = [T 09:15, T 13:00) · pm = [T 13:00, T+1 00:00)."""
    if slot == "am":
        return (
            datetime.combine(day, _DAY_OPEN, tzinfo=_CN_TZ),
            datetime.combine(day, _NOON, tzinfo=_CN_TZ),
        )
    return (
        datetime.combine(day, _NOON, tzinfo=_CN_TZ),
        datetime.combine(day + timedelta(days=1), time(0), tzinfo=_CN_TZ),
    )


def leg_display_label(leg: Any, tier: Any, armed_by: Any) -> str | None:
    """腿名 → 中文:有腿名走 `final_dashboard_data.leg_label`(`kill_<n>` ⇒ 证伪腿 n);无名台账腿按武装方起名(残仓保护位 ≠ 观察腿)."""
    if leg:
        m = _KILL_LEG_RE.match(str(leg))
        return f"证伪腿 {m.group(1)}" if m else leg_label(str(leg), str(tier or "") or None)
    if armed_by and str(armed_by) in ARMER_LEG_LABELS:
        return ARMER_LEG_LABELS[str(armed_by)]
    return leg_label(None, str(tier or "") or None)


def ledger_leg_state(
    trig: Mapping[str, Any], *, lo: datetime, cutoff: datetime, day: date
) -> dict[str, Any]:
    """台账腿截点时的状态:`fired_at` ∈ [T 00:00, 截点] ⇒ 今日已触发;`fired_at` > 截点 ⇒ 截点时仍在途 + later;其余取台账现值."""
    st = str(trig.get("status") or "") or None
    fa = parse_ts(trig.get("fired_at"))
    if fa is not None:
        if lo <= fa <= cutoff:
            return {
                "status": "fired",
                "fired_today": True,
                "fired_at": when(fa, day),
                "fired_price": _px(trig.get("fired_price")),
                "later": None,
            }
        if fa > cutoff:
            return {
                "status": "armed",
                "fired_today": False,
                "fired_at": None,
                "fired_price": None,
                "later": f"截点后 {when(fa, day)} 触发",
            }
        if st == "fired":  # 更早的日子响过、至今未重挂
            return {
                "status": "fired",
                "fired_today": False,
                "fired_at": when(fa, day),
                "fired_price": _px(trig.get("fired_price")),
                "later": None,
            }
    return {
        "status": st,
        "fired_today": False,
        "fired_at": None,
        "fired_price": None,
        "later": None,
    }


def inline_leg_check(
    plan_leg: Mapping[str, Any], *, lo: datetime, cutoff: datetime, day: date
) -> dict[str, Any]:
    """预案内联腿(竞价 / 尾盘 · 无台账行)的扳机核对痕迹 `last_check`:当日截点前 pass ⇒ 已触发;截点后 pass ⇒ later;
    当日截点前核过未过 ⇒ `check` 一句(核对痕迹是覆盖写,只认它自己的时刻)."""
    lc = plan_leg.get("last_check")
    out: dict[str, Any] = {
        "status": None,
        "fired_today": False,
        "fired_at": None,
        "later": None,
        "check": None,
    }
    if not isinstance(lc, Mapping):
        return out
    at = parse_ts(lc.get("at"))
    res = str(lc.get("result") or "")
    if at is None:
        return out
    if res.startswith("pass"):
        if lo <= at <= cutoff:
            out.update(status="fired", fired_today=True, fired_at=when(at, day))
        elif at > cutoff:
            out["later"] = f"截点后 {when(at, day)} 触发"
    elif lo <= at <= cutoff and res:
        out["check"] = f"{when(at, day)} 核对未过"
    return out


def plan_status_asof(
    plan: Mapping[str, Any], *, cutoff: datetime, fired_today: bool, day: date
) -> tuple[str | None, str | None]:
    """预案截点时的状态 → (状态, later):截点后才进终态 ⇒ 截点时按当日是否已有腿响判 triggered / armed;
    活单当日有腿响 ⇒ triggered(日终复位会把它拨回 armed · `triggered_at` 同时清空,只能看腿)。"""
    st = str(plan.get("status") or "") or None
    upd = parse_ts(plan.get("updated_at"))
    if st and st not in _LIVE_PLAN and upd is not None and upd > cutoff:
        return ("triggered" if fired_today else "armed"), f"截点后 {when(upd, day)} {status_zh(st)}"
    if st in ("armed", "triggered", "partial"):
        if fired_today:
            return ("partial" if st == "partial" else "triggered"), None
        trg = parse_ts(plan.get("triggered_at"))
        if st == "triggered" and trg is not None and trg > cutoff:
            return "armed", f"截点后 {when(trg, day)} 触发"
    return st, None


def leg_kind(status: str | None, fired_today: bool) -> str:
    """腿在 C 表里的归类:今日已触发 fired / 截点时在途 armed / 其余(终态 / 更早响过)closed."""
    if fired_today:
        return "fired"
    if status in _ARMED_STATES or status in ("triggered", "partial"):
        return "armed"
    return "closed"


def leg_op(
    trig: Mapping[str, Any] | None,
    leg: Mapping[str, Any],
    plan_leg: Mapping[str, Any] | None = None,
) -> str | None:
    """触发方向符号:台账腿按 `trigger_type`(above ⇒ ≥ · below ⇒ ≤ · event ⇒ 事件);
    内联腿有带 ⇒ 区间;只有一侧价界 ⇒ 按机械条款的方向(`price_bounds` · 求值器同一张量表);写死价 ⇒ 触发。"""
    if trig is not None:
        tt = str(trig.get("trigger_type") or "")
        return {"above": "≥", "below": "≤", "event": "事件"}.get(tt, tt or None)
    if leg.get("entry_low") is not None and leg.get("entry_high") is not None:
        return "区间"
    if plan_leg is None or leg.get("entry") is None:
        return None
    if _num(plan_leg.get("trigger_price")) is not None:
        return "触发"
    lows, highs = price_bounds(plan_leg.get("mechanical_checks"))
    if lows and not highs:
        return "≥"
    if highs and not lows:
        return "≤"
    return None


def event_reading(ev: Mapping[str, Any]) -> str | None:
    """事件行的读数一句(只拼 payload 里的数 · 缺就 None)."""
    kind = str(ev.get("kind") or "")
    et = str(ev.get("event_type") or "")
    if et in ("position_move", "plan_move"):
        pct, px = _num(ev.get("pct_chg")), _num(ev.get("price"))
        bits = []
        if pct is not None:
            bits.append(f"{pct:+.2f}%")
        if px is not None:
            bits.append(f"@{px:,.2f}")
        return " ".join(bits) or None
    if kind == "ladder_leader":
        b = _int(ev.get("boards"))
        return f"{b} 板" if b is not None else None
    if kind == "limit_wave":
        a, b = _int(ev.get("from_count")), _int(ev.get("to_count"))
        return f"涨停 {a}→{b}" if a is not None and b is not None else None
    if et in ("policy_urgent", "cls_urgent"):
        return scrub_text(ev.get("title") or ev.get("topic"), 36)
    return None


def event_type_label(ev: Mapping[str, Any]) -> str:
    kind = str(ev.get("kind") or "")
    if kind in EVENT_KIND_ZH:
        return EVENT_KIND_ZH[kind]
    et = str(ev.get("event_type") or "")
    return EVENT_ZH.get(et, et or "—")


#: 成交方向:买入侧动作(决策 `action_type` / 原始动作)· 卖出侧动作 · 两边都不是 ⇒ 方向认不出(那笔算不了 · 不猜)
FILL_BUY_ACTIONS = frozenset(
    {"buy", "add", "add_50", "add_100", "conditional_buy", "strong_buy", "add_position"}
)
#: 卖出侧 = `dash_cards.is_sell_action`(裁决动作 ∪ 指令写口动作 · 唯一一处)


def fill_side(action_type: Any) -> str | None:
    a = str(action_type or "")
    if a in FILL_BUY_ACTIONS:
        return "buy"
    from src.feishu.dash_cards import is_sell_action

    if is_sell_action(a):
        return "sell"
    return None


def day_pnl_by_code(
    code: str,
    *,
    carried: int | None,
    prev_close: float | None,
    last: float | None,
    fills: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """一只票今天的盈亏两个数(截点前的成交按时序加减仓位 · 纯函数):

    - **在手 · 当日浮动** = 昨收带进来还剩的股 ×(截点现价 − 昨收)+ 今天买进还剩的每一笔 ×(截点现价 − 成交价);
    - **已了结 · 当日** = 今天卖出的股:先从昨收带进来的扣(按成交价对昨收),不够再从今天买进的按先后扣(按成交价对买入价 · 当日做T)。

    `carried` = 前一交易日收盘股数(`account_equity_daily.detail` · 没这只 = 0 · 整行缺 = None)。算不出的那个数 = None,
    `missing` 写缺什么(缺昨收股数 / 成交缺股数或价 / 方向认不出 / 卖超了 / 缺昨收价 / 缺截点现价);在手 0 股时浮动 = 0(不需要现价)。"""
    missing: list[str] = []
    if carried is None:
        missing.append("缺前一交易日收盘股数(account_equity_daily)")
    held = int(carried or 0)
    lots: list[list[float]] = []  # [股数, 买入价]
    realized: float | None = 0.0
    broken = False  # 有一笔成交用不了 / 卖超了 ⇒ 截点时在手几股都说不准 ⇒ 两个数都不算
    sold = bought = 0
    for f in fills:
        side, sh, px = fill_side(f.get("action_type")), _int(f.get("shares")), _num(f.get("price"))
        if side is None:
            missing.append(f"一笔成交买卖方向认不出({f.get('action_type') or '—'})")
            broken = True
            continue
        if sh is None or sh <= 0:
            missing.append("一笔成交缺股数(只回报了比例)")
            broken = True
            continue
        if px is None:
            missing.append("一笔成交缺成交价")
            broken = True
            continue
        if side == "buy":
            bought += sh
            lots.append([float(sh), float(px)])
            continue
        sold += sh
        take = min(sh, held)
        if take:
            if prev_close is None:
                missing.append("缺昨收价")
                realized = None
            elif realized is not None:
                realized += take * (px - prev_close)
            held -= take
        rest = sh - take
        while rest > 0 and lots:
            k = min(rest, int(lots[0][0]))
            if realized is not None:
                realized += k * (px - lots[0][1])
            lots[0][0] -= k
            rest -= k
            if lots[0][0] <= 0:
                lots.pop(0)
        if rest > 0:
            missing.append("卖出股数超过昨收持仓 + 今天买入(账对不上)")
            broken = True
    in_hand = held + int(sum(x[0] for x in lots))
    floating: float | None
    if carried is None or broken:
        floating = None
    elif in_hand == 0:
        floating = 0.0
    elif last is None:
        missing.append("缺截点现价(盘中读数)")
        floating = None
    elif held and prev_close is None:
        if "缺昨收价" not in missing:
            missing.append("缺昨收价")
        floating = None
    else:
        floating = held * (last - float(prev_close or 0)) + sum(s * (last - p) for s, p in lots)
    if carried is None or broken:
        realized = None
    return {
        "code": code,
        "carried_shares": carried,
        "in_hand_shares": None if carried is None or broken else in_hand,
        "bought_shares": bought,
        "sold_shares": sold,
        "n_fills": len(fills),
        "float_pnl": round(floating, 2) if floating is not None else None,
        "realized_pnl": round(realized, 2) if realized is not None else None,
        "missing": list(dict.fromkeys(missing)),
    }


def day_pnl_total(
    by_code: Mapping[str, Mapping[str, Any]], prev_equity: float | None
) -> dict[str, Any]:
    """全部票合计(任何一只算不出 ⇒ 那个合计 None · 不拿一部分冒充全体)· 百分比 = 对前一交易日收盘权益."""

    def tot(key: str) -> float | None:
        vals = [r.get(key) for r in by_code.values()]
        return None if any(v is None for v in vals) else round(sum(float(v or 0) for v in vals), 2)

    fl, rz = tot("float_pnl"), tot("realized_pnl")
    eq = prev_equity if prev_equity and prev_equity > 0 else None
    miss = [f"{c} {m}" for c, r in by_code.items() for m in r.get("missing") or []]
    return {
        "float_pnl": fl,
        "realized_pnl": rz,
        "float_pct": round(fl / eq * 100.0, 2) if fl is not None and eq else None,
        "realized_pct": round(rz / eq * 100.0, 2) if rz is not None and eq else None,
        "in_hand_n": sum(1 for r in by_code.values() if (r.get("in_hand_shares") or 0) > 0),
        "sold_n": sum(1 for r in by_code.values() if r.get("sold_shares")),
        "prev_equity": prev_equity,
        "missing": miss + ([] if eq else ["缺前一交易日收盘权益(百分比算不了)"]),
    }


# ════════════════════════════════════ 作战台 · 执行官制 · 纯函数(B~E 块 · 单测直接调) ════════════════════════════════════


def _js(v: Any) -> Any:
    """JSONB 读回来可能是 str(旧驱动 / 测试桩)⇒ 解析;解析不了原样返."""
    if isinstance(v, str):
        import json

        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _dict(v: Any) -> dict[str, Any]:
    v = _js(v)
    return dict(v) if isinstance(v, Mapping) else {}


def _list(v: Any) -> list[Any]:
    v = _js(v)
    return list(v) if isinstance(v, list) else []


def row_slot(task_id: Any, ts: Any) -> str:
    """一行归哪一场:写方是两场之一 ⇒ 按 task_id;机器行(代卖 · 叫醒事件 · 线脉搏记的没答)⇒ 按时刻(13:00 前 = 上午场 · 同 `half_window`)."""
    t = str(task_id or "")
    if t == SLOT_TASK["am"]:
        return "am"
    if t == SLOT_TASK["pm"]:
        return "pm"
    at = parse_ts(ts)
    return "am" if at is not None and at.time() < _NOON else "pm"


def gear_asof(plan: Mapping[str, Any], cutoff: datetime) -> dict[str, Any]:
    """环境档三层(机器锚 · 夜里定 · 截点时有效)· 有效档 = 夜里定档 + 截点前盘中改档(`gear_log` intraday_up / down)按时序叠上去."""
    from src.analytics.env_gear import GEAR_CAP_PCT, gear_label

    night = str(plan.get("gear") or "") or None
    eff = night
    changes: list[dict[str, Any]] = []
    later: list[str] = []
    for e in _list(plan.get("gear_log")):
        if not isinstance(e, Mapping) or str(e.get("kind")) not in ("intraday_up", "intraday_down"):
            continue
        at = parse_ts(e.get("at"))
        to = str(e.get("to") or "") or None
        if at is None or to is None:
            continue
        if at > cutoff:
            later.append(
                f"截点后 {hhmm(at)} {'上调' if e.get('kind') == 'intraday_up' else '下调'}到 {gear_label(to)}"
            )
            continue
        eff = to
        reasons = [t for r in _list(e.get("reasons")) if (t := scrub_text(r, 140)) is not None]
        changes.append(
            {
                "at": hhmm(at),
                "dir": "up" if e.get("kind") == "intraday_up" else "down",
                "from_label": gear_label(e.get("from")),
                "to_label": gear_label(to),
                "reasons": reasons,
            }
        )
    cap = GEAR_CAP_PCT.get(str(eff or ""))
    return {
        "machine": plan.get("machine_gear"),
        "machine_label": gear_label(plan.get("machine_gear")) if plan.get("machine_gear") else None,
        "night": night,
        "night_label": gear_label(night) if night else None,
        "effective": eff,
        "effective_label": gear_label(eff) if eff else None,
        "cap_pct": round(cap * 100.0, 1) if cap is not None else None,
        "changes": changes,
        "later": later,
        "reasons": [
            t for r in _list(plan.get("gear_reasons")) if (t := scrub_text(r, 160)) is not None
        ],
    }


def fill_asof(
    dd: Mapping[str, Any], *, cutoff: datetime, day: date
) -> tuple[str | None, float | None, str | None, str | None]:
    """指令截点时的成交状态 → (状态, 成交价, 时刻, later)· 状态空(直接成交期之前的行)⇒ 全 None.

    截点后才成交 / 才过期 / 才撤 ⇒ 截点时是「挂单中」,`later` 写清后来怎样(与腿的 as-of 同一口径)。"""
    fs = str(dd.get("fill_status") or "") or None
    if fs is None:
        return None, None, None, None
    fa = parse_ts(dd.get("filled_at"))
    fsa = parse_ts(dd.get("fill_status_at")) or fa
    px = _px(dd.get("fill_price"))
    if fs == "filled":
        if fa is not None and fa > cutoff:
            return (
                "resting",
                None,
                None,
                f"截点后 {when(fa, day)} 成交" + (f" @{px:g}" if px else ""),
            )
        return "filled", px, when(fa, day), None
    if fs == "voided":  # 成交被冲正(记账更正 · 不是撤单)
        if fsa is not None and fsa > cutoff:
            return "filled", px, when(fa, day), f"截点后 {when(fsa, day)} 成交已冲正"
        return "voided", px, when(fsa, day), None
    if fs in ("expired_unfilled", "withdrawn"):
        if fsa is not None and fsa > cutoff:
            return "resting", None, None, f"截点后 {when(fsa, day)} {FILL_ZH.get(fs, fs)}"
        return fs, None, when(fsa, day), None
    return fs, None, None, None


def basis_reading_lines(kind: Any, readings: Any) -> list[tuple[str, str]]:
    """指令依据读数 → [(标签, 一句)]:四样读数 + 意图 · 硬条款拼成一句(条款 · 比较 · 条款值 · 读数 · 时点)· 其余键原样.

    LLM 写的句子一律过 `scrub_text`(卡面禁显 confidence)· 空 ⇒ []。"""
    br = _dict(readings)
    if not br:
        return []
    if br.get("entry_class") or isinstance(br.get("line"), Mapping):
        return five_line_readings(br)
    out: list[tuple[str, str]] = []
    hard = [k for k in _HARD_KEYS if br.get(k) not in (None, "")]
    if hard:
        bits: list[str] = []
        if br.get("ref"):
            bits.append(f"条款 {br['ref']}")
        if br.get("op") or br.get("value") is not None:
            bits.append(
                f"{_OP_ZH.get(str(br.get('op') or ''), br.get('op') or '')} {br.get('value', '')}".strip()
            )
        if br.get("observed") is not None:
            bits.append(f"读数 {br['observed']}")
        if br.get("at"):
            bits.append(f"@{br['at']}")
        if br.get("market_value") is not None:
            bits.append(f"现价 {br['market_value']}")
        if "machine_checked" in br or "market_checked" in br:
            bits.append(
                "机器已核"
                if br.get("machine_checked") or br.get("market_checked")
                else "机器未核(卖出档只核引了哪条)"
            )
        out.append(("硬条款", " · ".join(b for b in bits if b)))
    skip = {*(_HARD_KEYS), "machine_checked", "market_checked"}
    for k, v in br.items():
        if k in skip or v in (None, "", [], {}):
            continue
        if isinstance(v, list):
            txt = ";".join(t for x in v if (t := scrub_text(x, 200)) is not None)
        elif isinstance(v, Mapping):
            txt = ";".join(f"{kk} {vv}" for kk, vv in v.items() if vv not in (None, ""))
            txt = scrub_text(txt, 200) or ""
        else:
            txt = scrub_text(v, 240) or ""
        if txt:
            out.append((READING_ZH.get(str(k), str(k)), txt))
    return out


def _rd_one(r: Any) -> str:
    """一条读数一句 = 面板同一个函数(`lines.reading_text` · 人话名 · null 按缺失语义 · 没 key 的机器对照印它自己的键名)."""
    from src.desk_panel.lines import reading_text

    return reading_text(r)


def five_line_readings(br: Mapping[str, Any]) -> list[tuple[str, str]]:
    """买入五行(W0-SPEC §1.7 · `basis_readings`)→ [(标签, 一句)]:③ 入场类别 · ① 线 · ② 票 · ④ 风险 · ⑤ 反向 · 距离 · 首封 · 缺位."""
    from src.desk_panel.lines import entry_text

    out: list[tuple[str, str]] = [
        ("③ 入场类别", entry_text(br.get("entry_class")).removeprefix("入场类别 "))
    ]
    ln = _dict(br.get("line"))
    if ln:
        rds = ";".join(_rd_one(r) for r in _list(ln.get("readings")))
        out.append(("① 线", str(ln.get("line_key") or "—") + (f" · {rds}" if rds else "")))
    st = _dict(br.get("stock"))
    if st:
        bits = [f"角色 {st.get('role') or '—'}", f"段 {st.get('cycle_phase') or '—'}"]
        if st.get("confirm_form"):
            bits.append(f"确认形态 {st['confirm_form']}")
        rds = ";".join(_rd_one(r) for r in _list(st.get("readings")))
        out.append(("② 票", " · ".join(bits) + (f" · {rds}" if rds else "")))
    rk = _dict(br.get("risk"))
    if rk:
        bits = [
            f"驱动 {rk['driver']}" if rk.get("driver") else "",
            f"兑现窗 {rk['window_td']} 日" if rk.get("window_td") is not None else "",
            scrub_text(rk.get("size_note"), 120) or "",
        ]
        out.append(("④ 风险", " · ".join(b for b in bits if b)))
    ct = _dict(br.get("counter"))
    if ct:
        bits = [
            _rd_one(ct.get("reading")) if ct.get("reading") else "",
            scrub_text(ct.get("note"), 160) or "",
        ]
        out.append(("⑤ 反向", " · ".join(b for b in bits if b)))
    ds = _dict(br.get("distance"))
    if ds:
        out.append(("距离", " · ".join(f"{k} {v}" for k, v in ds.items())))
    fs = _dict(br.get("first_seal"))
    if fs:
        out.append(("首封", " · ".join(f"{k} {v}" for k, v in fs.items())))
    gaps = [g for g in _list(br.get("gaps")) if isinstance(g, Mapping)]
    if gaps:
        out.append(
            ("缺位", ";".join(f"缺 {g.get('missing')} · 改读 {g.get('instead')}" for g in gaps))
        )
    return out


def decision_timeline(
    dirs: Sequence[Mapping[str, Any]] | None,
    passes: Sequence[Mapping[str, Any]] | None,
    rejs: Sequence[Mapping[str, Any]] | None,
    names: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]] | None:
    """当天每个决定按时间排(纯函数 · 截点前 · 全列不截断):买入指令(入场类别 · 五行 · 所引读数与机器核对结果)·
    卖出侧指令 · 放过(不买 · 带读数 · 线脉搏机器记的「没答」不算他的决定)· 被拦(快核 / 写口 · 哪条底线 · 所引读数不符的那几条)。
    三段任一读挂 ⇒ None(整块印失败 · 不当成没有)。"""
    if dirs is None or passes is None or rejs is None:
        return None
    out: list[dict[str, Any]] = []
    for d in dirs:
        is_buy = d.get("side") == "buy"
        out.append(
            {
                "at": d.get("at"),
                "sort": str(d.get("at_sort") or ""),
                "slot": d.get("slot"),
                "kind": "buy" if is_buy else "sell",
                "code": d.get("code"),
                "name": d.get("name"),
                "line_key": d.get("line_key"),
                "book": d.get("book"),
                "book_effective": d.get("book_effective"),
                "what": str(d.get("action_label") or "—")
                + (f" · 入场类别 {d['entry_class']}" if d.get("entry_class") else "")
                + (f" · {d['fill_label']}" if d.get("fill_label") else ""),
                "readings": [f"{k} {t}" for k, t in d.get("readings") or []],
                "cited": [cited_text(c) for c in d.get("cited") or []],
                "check": d.get("quick_line"),
            }
        )
    for p in passes:
        if p.get("machine"):
            continue
        at = p.get("at_dt")
        pcodes = [str(c) for c in p.get("codes") or []]
        out.append(
            {
                "at": p.get("at"),
                "sort": at.isoformat() if isinstance(at, datetime) else "",
                "slot": p.get("slot"),
                "kind": "pass",
                "code": " ".join(pcodes) or None,
                "name": (names or {}).get(pcodes[0])
                if len(pcodes) == 1
                else None,  # 一只 ⇒ 真名;多只只列码
                "line_key": p.get("line_key"),
                "what": "不买(放过)" + (f" · {p['event_ref']}" if p.get("event_ref") else ""),
                "book": None,
                "book_effective": None,
                "readings": [
                    p.get("reason") or "—",
                    *[_rd_one(r) for r in p.get("readings") or []],
                ],
                "cited": [],
                "check": None,
            }
        )
    for r in rejs:
        cited = [cited_text(c) for c in r.get("cited") or [] if isinstance(c, Mapping)]
        out.append(
            {
                "at": r.get("at"),
                "sort": str(r.get("at_sort") or ""),
                "slot": r.get("slot"),
                "kind": "blocked",
                "code": r.get("code"),
                "name": r.get("name"),
                "line_key": r.get("line_key"),
                "book": r.get("book"),
                "book_effective": None,
                "source": r.get("source"),
                "what": f"{r.get('action') or '—'}被拦 · "
                + " · ".join(str(f.get("label")) for f in r.get("floors") or []),
                "readings": [str(f.get("msg")) for f in r.get("floors") or [] if f.get("msg")],
                "cited": cited,
                "check": None,
            }
        )
    out.sort(key=lambda x: x["sort"])
    return out


def opportunity_view(
    rows: Sequence[Mapping[str, Any]] | None,
    baselines: Sequence[Mapping[str, Any]] | None,
    *,
    cutoff: datetime,
    names: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """机会账当日一屏(纯函数):五格(买了 / 放过 / 被拦 / 没看见 / 无人值守)各几次 · 四条朴素基线并排 · 逐行全列 · 建于截点之后照印并标明.

    读挂 ⇒ None;没有行 ⇒ `empty=True`(收盘后 15:10 才建)。收益格空 ⇒ 读 `cell_missing`(缺失语义 · 不写 0)。"""
    from src.desk_panel.lines import missing_text

    if rows is None or baselines is None:
        return None
    outs = ("bought", "passed", "blocked", "unseen", "unattended")
    counts = {k: sum(1 for r in rows if r.get("desk_outcome") == k) for k in outs}
    built = [parse_ts(r.get("built_at")) for r in [*rows, *baselines]]
    built_at = max((b for b in built if b is not None), default=None)

    def ret(r: Mapping[str, Any], col: str) -> str:
        v = _num(r.get(col))
        return f"{v * 100:+.2f}%" if v is not None else missing_text(r, col)

    return {
        "empty": not rows and not baselines,
        "counts": counts,
        "built_at": built_at.strftime("%H:%M") if built_at else None,
        "after_cutoff": bool(built_at and built_at > cutoff),
        "rows": [
            {
                "line_key": r.get("line_key"),
                "code": r.get("code"),
                "name": (names or {}).get(str(r.get("code") or "")),
                "moment": r.get("moment"),
                "role": r.get("role"),
                "at": when(r.get("moment_ts"), cutoff.date()) if r.get("moment_ts") else None,
                "price": _px(r.get("moment_price")),
                "rets": {
                    c: ret(r, c) for c in ("ret_to_close", "ret_to_o1", "ret_to_c1", "ret_to_c3")
                },
                "outcome": r.get("desk_outcome"),
                "entry_class": r.get("entry_class"),
                "source_class": r.get("source_class") or "core_pool",
            }
            for r in rows
        ],
        "baselines": [
            {
                "line_key": b.get("line_key"),
                "baseline": b.get("baseline"),
                "codes": list(b.get("codes") or []),
                "applicable": bool(b.get("applicable", True)),
                "note": scrub_text(b.get("note"), 120),
                "rets": {
                    c: (f"{v * 100:+.2f}%" if (v := _num(b.get(c))) is not None else "—")
                    for c in ("ret_to_close", "ret_to_o1", "ret_to_c1", "ret_to_c3")
                },
            }
            for b in baselines
        ],
    }


def directive_view(r: Mapping[str, Any], *, cutoff: datetime, day: date) -> dict[str, Any] | None:
    """指令账一行(`_SQL_DESK_DIRECTIVES` 的行)→ 看板行 · 截点后才发的 ⇒ None(as-of)."""
    dd = _dict(r.get("dd"))
    created = parse_ts(dd.get("created_at"))
    if created is None or created > cutoff:
        return None
    action = str(dd.get("action") or "") or None
    is_buy = action in DESK_BUY_ACTIONS
    t_iso = bool(r.get("t_isolated"))
    task = str(dd.get("task_id") or "") or None
    pt = _dict(dd.get("price_trace"))
    qc = _dict(dd.get("quick_check"))
    facts = _dict(qc.get("facts"))
    rng = _dict(pt.get("range"))
    lo, hi = _px(rng.get("lo")), _px(rng.get("hi"))
    px = _px(pt.get("used"))
    if px is None:
        px = _px(facts.get("ref_price"))
    if px is None:
        px = _px(r.get("sc_price"))
    shares = _int(_num(r.get("sc_shares")))
    if shares is None:
        shares = _int(_num(facts.get("shares")))
    # 撤回 / 改挂取代(battle_plan_snapshot 同口径)· 两样都按截点判
    wd = _dict(r.get("withdraw"))
    void_reason = str(r.get("void_reason") or "")
    voided_at = parse_ts(r.get("voided_at"))
    withdrawn_at = parse_ts(wd.get("at")) if wd else None
    is_withdraw = voided_at is not None and void_reason.startswith("desk_withdraw")
    wd_at = withdrawn_at or voided_at
    withdrawn = is_withdraw and wd_at is not None and wd_at <= cutoff
    superseded = (
        voided_at is not None
        and not is_withdraw
        and str(dd.get("fill_status") or "") != "voided"
        and voided_at <= cutoff
    )
    fs, fpx, fat, flater = fill_asof(dd, cutoff=cutoff, day=day)
    if withdrawn:
        fs = "withdrawn"
    elif is_withdraw and wd_at is not None:
        flater = (flater + " · " if flater else "") + f"截点后 {when(wd_at, day)} 撤回"
    reported = [
        {
            "at": when(e.get("executed_at") or e.get("recorded_at"), day),
            "price": _px(e.get("fill_price")),
            "shares": _int(_num(e.get("quantity_shares"))),
        }
        for e in _list(r.get("reported_fills"))
        if isinstance(e, Mapping)
        and (rt := parse_ts(e.get("recorded_at") or e.get("executed_at"))) is not None
        and rt <= cutoff
    ]
    kind = str(dd.get("basis_kind") or "") or None
    nsys = directive_newsys(dd, pt, facts)
    return {
        **nsys,
        "decision_id": str(dd.get("decision_id") or "") or None,
        "slot": row_slot(task, created),
        "task_id": task,
        "auto_sell": task == UNRULED_SELL_TASK,
        "at": when(created, day),
        "at_sort": created.isoformat(),
        "code": str(dd.get("code") or ""),
        "action": action,
        "action_label": DESK_ACTION_ZH.get(str(action), str(action or "—")),
        "side": "buy" if is_buy else "sell",
        "is_t": t_iso,
        "range": {"lo": lo, "hi": hi, "direction": scrub_text(rng.get("direction_cn"), 30)}
        if lo is not None and hi is not None
        else None,
        "price": px,
        "shares": shares,
        "basis_kind": kind,
        "basis_label": BASIS_KIND_ZH.get(str(kind), str(kind)) if kind else None,
        "playbook_ref": scrub_text(dd.get("playbook_ref"), 60),
        "initiative": INITIATIVE_ZH.get(str(dd.get("initiative_kind") or "")),
        "readings": basis_reading_lines(kind, dd.get("basis_readings")),
        # DEC-338 · 买入五行的入场类别与机器核对结果(`price_trace.entry_class` · `cited` · `sizing` · W4d 写)
        "entry_class": str(pt.get("entry_class") or "") or None,
        "cited": [c for c in _list(pt.get("cited")) if isinstance(c, Mapping)],
        "sizing": _dict(pt.get("sizing")) or None,
        "line_key": str(_dict(_dict(dd.get("basis_readings")).get("line")).get("line_key") or "")
        or None,
        "quick_ok": qc.get("ok") if isinstance(qc.get("ok"), bool) else None,
        "quick_line": scrub_text(qc.get("line"), 160),
        "arrival_id": _int(dd.get("arrival_id")),
        "fill_status": fs,
        # 写方有没有给这条指令记成交状态(直接成交期起 · 撤回是另一回事:决策作废也会让上面的 fs 成「撤回」)
        "fill_tracked": bool(dd.get("fill_status")),
        # 买单当日失效印原因(`fill_detail.reason_cn` · 价到止损之下 / 首封封死 … · 回修第一轮 H3 · 评审 R4)
        "fill_label": (
            FILL_ZH.get(str(fs), str(fs))
            + (
                f"({why})"
                if fs == "expired_unfilled"
                and is_buy
                and (why := scrub_text(_dict(dd.get("fill_detail")).get("reason_cn"), 80))
                else ""
            )
        )
        if fs
        else None,
        "fill_price": fpx,
        "fill_at": fat,
        "fill_later": flater,
        "fill_rest_reason": scrub_text(_dict(dd.get("fill_detail")).get("reason_cn"), 80),
        "withdrawn": withdrawn,
        "withdraw_reason": scrub_text(wd.get("reason"), 100) if withdrawn else None,
        "withdrawn_at": when(wd_at, day) if withdrawn else None,
        "superseded": superseded,
        "user_insist": kind == "user_insist",
        "reported_fills": reported,
    }


def directive_newsys(
    dd: Mapping[str, Any], pt: Mapping[str, Any], facts: Mapping[str, Any]
) -> dict[str, Any]:
    """指令账一行的新系统几格(纯函数 · 包 A 的入参与快核回执 · 列缺 ⇒ 键缺 ⇒ None):哪本账(写的 / 核过后实际按哪本 ·
    核不过的原因)· 把握档 · 止损锚(种类 · 他写的倍数 · 机器真值)· 结构止损口径 · 上午买入「靠什么扛到收盘」·
    四个上限数与哪个在起作用(`facts.sizing` = `position_sizing.share_cap`)· 持仓只数上限 · 次日预期表三支 · 改判后 30 分钟内买入."""
    from src.db.expect_settlement import branches_from_next_day_plan

    br = _dict(dd.get("basis_readings"))
    risk = _dict(br.get("risk"))
    sa = _dict(risk.get("stop_anchor"))
    chk = _dict(pt.get("stop_anchor"))
    bc = _dict(pt.get("book"))
    sizing = _dict(facts.get("sizing"))
    hc = facts.get("holdings_cap")
    hcap = dict(hc) if isinstance(hc, Mapping) else None
    book = str(dd.get("book") or bc.get("book") or "") or None
    eff = (
        str(
            dd.get("book_effective")
            or bc.get("book_effective")
            or facts.get("book_effective")
            or ""
        )
        or None
    )
    return {
        "book": book,
        "book_effective": eff,
        "book_why": scrub_text(bc.get("why"), 160) if bc else None,
        "book_basis": _dict(dd.get("book_basis")) or None,
        "conviction": str(risk.get("conviction") or "") or None,
        "stop_anchor": (
            {
                "kind": sa.get("kind") or chk.get("kind"),
                "cited": _num(sa.get("atr_multiple")) if sa else _num(chk.get("cited")),
                "truth": _num(chk.get("truth")),
                "checked": chk.get("checked"),
            }
            if (sa or chk)
            else None
        ),
        "stop_note": scrub_text(risk.get("stop_note"), 160),
        "stop_basis": str(dd.get("stop_basis") or risk.get("stop_basis") or "") or None,
        "hold_today": scrub_text(risk.get("hold_today"), 200),
        "share_cap": (
            {
                "risk_room_pct": _num(sizing.get("risk_room_pct")),
                "single_room_pct": _num(sizing.get("single_room_pct")),
                "gear_room_pct": _num(sizing.get("gear_room_pct")),
                "lot": _int(sizing.get("lot")),
                "max_shares": _int(sizing.get("max_shares")),
                "binding": sizing.get("binding"),
                "binding_cn": sizing.get("binding_cn"),
            }
            if sizing
            else None
        ),
        "holdings_cap": hcap,
        "next_day": branches_from_next_day_plan(pt.get("next_day_plan")) or None,
        "rejudged": pt.get("rejudged_within_30m") is True,
    }


def _rehand_counts(arrivals: Sequence[Mapping[str, Any]]) -> dict[int, int]:
    """暂不卖后再交的次数:沿 `facts.rehand_of` 链往回数到根(根 = 第一次到价)· {到价号: 这一行之后又再交了几次}."""
    parent: dict[int, int] = {}
    for a in arrivals:
        aid = _int(a.get("arrival_id"))
        of = _int(_dict(a.get("facts")).get("rehand_of"))
        if aid is not None and of is not None:
            parent[aid] = of
    out: dict[int, int] = {}
    for child in parent:
        node, seen = child, set()
        while node in parent and node not in seen:
            seen.add(node)
            node = parent[node]
            out[node] = out.get(node, 0) + 1
    return out


def arrival_view(
    a: Mapping[str, Any], *, cutoff: datetime, day: date, rehand_n: int = 0
) -> dict[str, Any] | None:
    """到价裁定账一行 · 截点后才到价 ⇒ None · 截点后才裁 ⇒ 截点时「待裁」+ later."""
    fired = parse_ts(a.get("fired_at"))
    if fired is None or fired > cutoff:
        return None
    facts = _dict(a.get("facts"))
    verdict = str(a.get("verdict") or "") or None
    vat = parse_ts(a.get("verdict_at"))
    verdict0, vat0 = verdict, vat  # 截点前后改写之前的原值(到期之后的回答按截点判用)
    later = None
    if verdict and vat is not None and vat > cutoff:
        later = f"截点后 {when(vat, day)} 裁 {ARRIVAL_VERDICT_ZH.get(verdict, verdict)}"
        verdict, vat = None, None
    status = str(a.get("status") or "") or None
    pushed = parse_ts(a.get("pushed_at"))
    timeout = status == "timeout_pushed" and (pushed is None or pushed <= cutoff)
    fv = _dict(facts.get("first_verdict"))
    first = str(fv.get("verdict") or "") or None
    fv_at = parse_ts(fv.get("at"))
    if first and fv_at is not None and fv_at > cutoff:
        first = None
    asell = _dict(facts.get("auto_sell"))
    asell_at = parse_ts(asell.get("at"))
    auto_sell = asell if asell and (asell_at is None or asell_at <= cutoff) else None
    used_s = int((vat - fired).total_seconds()) if vat is not None else None
    # 🔴 2026-11-16(B 路追加 · R3②):到期(timeout_pushed)之后执行官答过什么 —— 只认截点前的回答(补判不买 / 尾盘必答 /
    #    晚裁)· 与收盘一页同一个 `arrival_router.late_answer` / `timeout_status_text`(用户两边对着看 · 说法要一样)
    after_label: str | None = None
    answered_after = False
    if timeout:
        from src.core.arrival_router import late_answer, timeout_status_text

        la = [
            x
            for x in (facts.get("late_answers") or [])
            if isinstance(x, dict) and (parse_ts(x.get("at")) or cutoff) <= cutoff
        ]
        probe = {
            "status": "timeout_pushed",
            "side": a.get("side"),
            "verdict": verdict0 if (vat0 is None or vat0 <= cutoff) else (first or None),
            "verdict_at": vat0 if (vat0 is not None and vat0 <= cutoff) else None,
            "verdict_reason": a.get("verdict_reason"),
            "pushed_at": pushed,
            "decision_id": a.get("decision_id"),
            "facts": {"first_verdict": fv, "late_answers": la},
        }
        answered_after = late_answer(probe) is not None
        after_label = timeout_status_text(probe)
    if verdict:
        kind = verdict
    elif timeout:
        kind = "timeout"
    else:
        kind = "pending"
    if kind == "pending" and status not in ("awaiting_ai", "watching"):
        # 截点时这条还在等执行官裁(现状是截点之后的结果 · 只作附注,不当截点时的状态印)
        if status:
            now_lab = ARRIVAL_STATUS_ZH.get(status, status)
            later = (later + " · " if later else "") + f"现状:{now_lab}"
        status = "awaiting_ai"
    return {
        "arrival_id": _int(a.get("arrival_id")),
        "slot": row_slot(a.get("verdict_by"), fired),
        "code": str(a.get("code") or ""),
        "at": when(fired, day),
        "at_sort": fired.isoformat(),
        "side": str(a.get("side") or "") or None,
        "leg_kind": str(a.get("leg_kind") or "") or None,
        "leg_label": LEG_KIND_ZH.get(str(a.get("leg_kind") or ""), str(a.get("leg_kind") or "腿")),
        # 包 C:到价行 `facts.category` ∈ structure_stop / disaster_stop / review_point(旧行没有 ⇒ None · 按腿名印)
        "category": str(facts.get("category") or "") or None,
        "stop_basis": str(facts.get("stop_basis") or "") or None,
        "leg": leg_display_label(a.get("leg"), None, None) if a.get("leg") else None,
        "path": PATH_ZH.get(str(a.get("path") or ""), str(a.get("path") or "") or None),
        "fired_price": _px(a.get("fired_price")),
        "verdict": verdict,
        "verdict_label": ARRIVAL_VERDICT_ZH.get(str(verdict), str(verdict)) if verdict else None,
        "first_verdict_label": ARRIVAL_VERDICT_ZH.get(first, first)
        if first and first != verdict
        else None,
        "verdict_at": when(vat, day),
        "verdict_at_sort": vat.isoformat() if vat is not None else None,
        "verdict_reason": scrub_text(a.get("verdict_reason"), 400) if verdict else None,
        "used_s": used_s,
        "status": status,
        "status_label": ARRIVAL_STATUS_ZH.get(str(status), str(status)) if status else None,
        "kind": kind,
        "timeout_at": when(pushed, day) if timeout else None,
        "expired": bool(timeout),
        "answered_after": answered_after,
        "after_label": after_label,
        "decision_id": str(a.get("decision_id") or "") or None,
        "auto_sell": {
            "status": str(auto_sell.get("status") or "") or None,
            "note": scrub_text(auto_sell.get("note"), 160),
            "did": str(auto_sell.get("did") or "")[:8] or None,
            # 没裁 ⇒ 机器照腿办卖了几股(结构止损按腿上比例 · 灾难止损全清 · 复核点兜底三分之一 · 包 C)
            "shares": _int(_num(auto_sell.get("shares"))),
            # D11:代卖先撤了到不了价的在途卖单、撤掉的比代卖的多 ⇒ 余量现在没有挂单(旧行没有这个键 ⇒ None)
            "withdrew_remainder": withdrew_remainder_of(auto_sell),
            "quote_stale": auto_sell.get("quote_stale")
            or None,  # 报价过期那一拍:状态词如实写(不印「在途」)
        }
        if auto_sell
        else None,
        "rehand_of": _int(facts.get("rehand_of")),
        "rehand_n": int(rehand_n),
        "later": later,
    }


def wake_kind(
    event_type: Any, state: Any, task_id: Any, wake: Mapping[str, Any] | None = None
) -> str:
    """叫醒事件 → 事件名(E 块分组键):带 `analysis_layer.wake` 的行(W2b 起各写方都写)= `wake.event`(W0-SPEC §1.8 的名字);
    没有 wake 块的旧行(读旧日子)⇒ 原 `event_type`(线脉搏旧行 ⇒ `line_pulse`)。"""
    ev = str((wake or {}).get("event") or "")
    if ev:
        return ev
    et = str(event_type or "")
    if et == "line_pulse" or str(task_id or "") == "line_pulse":
        return "line_pulse"
    del state
    return et or "tactic"


def wake_family(kind: Any) -> str:
    """事件名 → 族(线 · 票 · 持仓 · 定点 · 在途 · 旧行)· 行为表四的分族."""
    k = str(kind or "")
    if k.startswith("line_") or k == "holding_line_state":
        return "line" if k != "holding_line_state" else "holding"
    if k.startswith("holding_"):
        return "holding"
    if k in ("auction_table", "panic_leg_due", "tail_window", "panic_grid", "panic_topup"):
        return "fixed"
    if k in ("state_rejudge", "review_point", "seesaw_flip"):
        return "line"
    if k == "condition_met":
        return "condition"
    if k == "initiative_point":
        return "initiative"
    if k == "directive_px":
        return "transit"
    if k in WAKE_EVENT_ZH:
        return "stock"
    return "legacy"


def _must_now(kind: str, wk: Mapping[str, Any]) -> bool:
    """这一条此刻是不是必答(纯函数):无条件必答 ⇒ 是;条件必答 ⇒ 写方写在 wake 块里的答法为准(必答 / 装不下那一句),
    没写 ⇒ 按范围标现判(`line_pulse.answer_of` · 叫醒面一处)."""
    from src.fetch.line_pulse import ANSWER_MUST, NO_ROOM_ANSWER, SCOPED_MUST_ANSWER, answer_of

    if kind not in SCOPED_MUST_ANSWER:
        return True
    ans = str(wk.get("answer") or "")
    if ans:
        return ans in (ANSWER_MUST, NO_ROOM_ANSWER)
    return answer_of(kind, [str(x) for x in _list(wk.get("scope"))]) == ANSWER_MUST


def wake_case(kind: Any, wake: Mapping[str, Any] | None = None) -> str:
    """叫醒事件 → 五种必答情形之一(纯函数 · 分组只读 `line_pulse.MUST_ANSWER_CASES`):① 持仓的事 · ② 买得到的买点 ·
    ③ 条件成立 · ④ 主动出手时点 · ⑤ 逆向与事件 · 其余.

    条件必答的那几类只在这一条确是必答(写方的答法 / 范围标)时进它那一栏,范围外的进「其余」;不在五种里的持仓事件
    (`holding_*` 必读那几类)与对象是持仓的(`wake.object.kind = 'holding'`)进「持仓的事」。"""
    from src.fetch.line_pulse import MUST_ANSWER_CASES

    k = str(kind or "")
    wk = wake or {}
    for case, events in MUST_ANSWER_CASES.items():
        if k in events and _must_now(k, wk):
            return case
    if k.startswith("holding_") or _dict(wk.get("object")).get("kind") == "holding":
        return "holding"
    return "other"


def wake_answer_need(kind: Any, wake: Mapping[str, Any] | None = None) -> str:
    """要不要答(必答 / 逐条必答 / 必读 / 可不答)· 写方写在 wake 块里的为准,没有 ⇒ `line_pulse.answer_of`(叫醒面一处)."""
    ans = str((wake or {}).get("answer") or "")
    if ans:
        return ans
    from src.fetch.line_pulse import answer_of

    return answer_of(str(kind or ""))


def event_ref_of(task_id: Any, ev_id: Any, event: Any = None) -> str:
    """事件号(事件流行尾原样 · 放过账 `event_ref` 同写法)· 前缀只认包 B2 一处的两张表(`line_pulse.EVENT_REF_PREFIX` ·
    `EVENT_REF_PREFIX_BY_EVENT`:研究票点火 / 盘中催化 `research#` · 恐慌格 `panic#` · 主动出手时点 `init#`)."""
    from src.fetch.line_pulse import EVENT_REF_PREFIX, EVENT_REF_PREFIX_BY_EVENT

    t = str(task_id or "")
    pre = EVENT_REF_PREFIX_BY_EVENT.get(str(event or "")) or EVENT_REF_PREFIX.get(t, "tactic")
    return f"{pre}#{ev_id}"


def _ref_in_text(ref: str, text: Any) -> bool:
    return bool(re.search(rf"{re.escape(ref)}(?!\d)", str(text or "")))


def wake_answer(
    ev: Mapping[str, Any],
    *,
    passes: Sequence[Mapping[str, Any]],
    directives: Sequence[Mapping[str, Any]],
    arrivals: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """一条叫醒事件 → 执行官的回答(按先后):放过账点名这条事件(`event_ref` 或理由里写了事件号)·
    时窗内同票的指令 / 到价裁定。都没有 ⇒ []。机器 10 分钟后记的 unexplained(task_id='line_pulse')是「没答」,不算回答 ——
    单列 `kind='machine_unexplained'`。各入参已按截点筛好(`at_dt` 为北京 aware datetime)."""
    ref = str(ev.get("ref") or "")
    at = ev.get("at_dt")
    codes = {str(c) for c in ev.get("codes") or []}
    out: list[dict[str, Any]] = []
    for p in passes:
        if str(p.get("event_ref") or "") == ref or (
            not str(p.get("event_ref") or "").startswith(("tactic#", "pulse#"))
            and _ref_in_text(ref, p.get("reason"))
        ):
            machine = str(p.get("task_id") or "") == "line_pulse"
            out.append(
                {
                    "kind": "machine_unexplained" if machine else "pass",
                    "at": p.get("at"),
                    "at_dt": p.get("at_dt"),
                    "text": p.get("reason"),
                    "pass_id": p.get("id"),
                    "buy_if": p.get("buy_if"),
                    "blocked_by": p.get("blocked_by"),
                    "condition_id": p.get("condition_id"),
                }
            )
    if isinstance(at, datetime) and codes:
        lo, hi = at - timedelta(minutes=ANSWER_LEAD_MIN), at + timedelta(minutes=ANSWER_WINDOW_MIN)
        for d in directives:
            dt = parse_ts(d.get("at_sort"))
            if dt is not None and lo <= dt <= hi and str(d.get("code")) in codes:
                out.append(
                    {
                        "kind": "acted",
                        "at": d.get("at"),
                        "at_dt": dt,
                        "text": f"指令 {d.get('action_label')} {d.get('code')}"
                        + (f" · {d.get('fill_label')}" if d.get("fill_label") else ""),
                    }
                )
        for a in arrivals:
            vt = parse_ts(a.get("verdict_at_sort"))
            if (
                vt is not None
                and lo <= vt <= hi
                and str(a.get("code")) in codes
                and a.get("verdict")
            ):
                out.append(
                    {
                        "kind": "acted",
                        "at": a.get("verdict_at"),
                        "at_dt": vt,
                        "text": f"到价裁定 {a.get('verdict_label')} {a.get('code')}",
                    }
                )
    out.sort(key=lambda x: (x.get("at_dt") or datetime.max.replace(tzinfo=_CN_TZ)).isoformat())
    return out


# ════════════════════════════════════ 取数(只读 · 每段一层 SAVEPOINT) ════════════════════════════════════


def _guarded[T](
    conn: Any, notes: list[str], what: str, fn: Callable[[], T]
) -> tuple[bool, T | None]:
    """一段取数一层 SAVEPOINT:挂了回滚到保存点 + 记一句 note · 返 (False, None) —— 读挂 ≠ 读到空(同 `final_dashboard_data._guarded`)."""
    try:
        with conn.transaction():
            out = fn()
            if _in_error(conn):
                raise RuntimeError("被调函数吞了异常,事务已中止")
        return True, out
    except Exception as e:  # noqa: BLE001 · 看板是旁路:一段缺位只让那一段印「—」
        logger.warning(f"dash_endgame_data · {what} 读取失败 · {type(e).__name__}: {e!s:.160}")
        notes.append(f"{what}:读取失败({type(e).__name__})· 本段按缺位处理")
        return False, None


def build_endgame_dashboard(
    day: date, *, slot: str = "", conn: Any = None
) -> dict[str, Any] | None:
    """交易日 `day` 某一槽的看板字典(键见模块 docstring 与 `_build`)· 当日零盘中痕迹 ⇒ None.

    `conn` 不给 ⇒ 自开会话并 `SET TRANSACTION READ ONLY`;给了 ⇒ 用调用方的连接与事务(测试注入)。
    主查询(本槽决策行)与当日痕迹查询失败会抛;其余各段失败只让该段缺位并记 `notes`。
    """
    s = slot_of(slot)
    if conn is not None:
        return _build(conn, day, s)
    with db_session() as c:
        c.execute("SET TRANSACTION READ ONLY")
        return _build(c, day, s)


def _day_bounds(day: date) -> tuple[datetime, datetime, datetime]:
    lo = datetime.combine(day, time(0), tzinfo=_CN_TZ)
    return lo, lo + timedelta(days=1), datetime.combine(day, _DAY_OPEN, tzinfo=_CN_TZ)


def _positions(
    conn: Any, prev_day: date | None, notes: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """进入 T 时的持仓 = 前一交易日 22:50 快照(`holdings_eod_snapshot` · `list_active()` 派生落库);
    缺快照才退回 `list_active('main')` 现值(回看旧日时是今天的持仓 · 明写进 `holdings_source` 与 `notes`)。"""
    if prev_day is not None:
        ok, rows = _guarded(
            conn,
            notes,
            "持仓快照",
            lambda: _q(conn, _SQL_SNAPSHOT, {"acct": _ACCOUNT, "d": prev_day}),
        )
        if ok and rows and isinstance(rows[0].get("positions"), list):
            out = [
                {
                    "code": str(p["code"]),
                    "weight": _num(p.get("position_size")),
                    "weight_basis": "eod_snapshot",
                    "cost": _num(p.get("cost_price")),
                    "close": _num(p.get("close")),
                }
                for p in rows[0]["positions"]
                if isinstance(p, Mapping) and p.get("code")
            ]
            return out, {"basis": "eod_snapshot", "as_of": prev_day.isoformat()}
    from src.db.holdings import list_active

    ok, live = _guarded(conn, notes, "持仓现值", lambda: list_active(account_id=_ACCOUNT))
    notes.append(
        f"持仓:前一交易日快照缺(holdings_eod_snapshot · {prev_day.isoformat() if prev_day else '前一交易日不明'})"
        " ⇒ 读 list_active 现值 —— 回看旧日时是今天的持仓,不是当日开盘前的"
    )
    out = [
        {
            "code": str(r.get("code") or ""),
            "weight": _num(r.get("position_size")),
            "weight_basis": str(r.get("position_size_basis") or "fallback"),
            "cost": _num(r.get("cost_price")),
            "close": None,
        }
        for r in (live or [])
        if r.get("code")
    ]
    return out, {"basis": "list_active_live", "as_of": None}


def _fills(
    conn: Any, day: date, lo: datetime, cutoff: datetime, notes: list[str]
) -> list[dict[str, Any]] | None:
    """截点前回报的成交事实(两条通道合一 · 按回报时刻排序)· 读挂 ⇒ None(≠ 今天没成交)."""
    ok1, exec_rows = _guarded(
        conn, notes, "成交回报", lambda: _q(conn, _SQL_FILLS_EXEC, {"lo": lo, "cut": cutoff})
    )
    ok2, rec_rows = _guarded(
        conn,
        notes,
        "成交回报(record_execution)",
        lambda: _q(conn, _SQL_FILLS_REC, {"dstr": day.isoformat()}),
    )
    if not (ok1 and ok2):
        return None
    out: list[dict[str, Any]] = []
    for r in exec_rows or []:
        rep = parse_ts(r.get("reported_at"))
        out.append(_fill_row(r, rep, None, day))
    for r in rec_rows or []:
        rep = parse_ts(r.get("recorded_at")) or parse_ts(r.get("executed_at"))
        if rep is None or not (lo <= rep <= cutoff):
            continue
        out.append(_fill_row(r, rep, parse_ts(r.get("executed_at")), day))
    out.sort(key=lambda f: (f.get("reported_sort") or "", f.get("decision_id") or ""))
    return out


def _fill_row(
    r: Mapping[str, Any], reported: datetime | None, executed: datetime | None, day: date
) -> dict[str, Any]:
    act = str(r.get("action_type") or "") or None
    return {
        "decision_id": r.get("decision_id"),
        "code": str(r.get("code") or ""),
        "action_type": act,
        "action_label": verdict_label(act),
        "price": _px(r.get("price")),
        "shares": _int(_num(r.get("shares"))),
        "qty_pct": round(x * 100.0, 2) if (x := _num(r.get("qty_pct"))) is not None else None,
        "reported_at": when(reported, day),
        "executed_at": when(executed, day),
        "reported_sort": reported.isoformat() if reported else None,
    }


def _build(conn: Any, day: date, slot: str) -> dict[str, Any] | None:
    task = SLOT_TASK[slot]
    lo, hi, day_open = _day_bounds(day)
    tasks = [task] if slot == "am" else [SLOT_TASK["am"], SLOT_TASK["pm"]]
    # 🔴 主查询(失败就抛):两天窗 —— 补跑沿用被补那日的幂等键(spec §0.5),归属交 `attribute_slot_rows`
    rows = attribute_slot_rows(
        _q(conn, _SQL_SLOT_ROWS, {"tasks": tasks, "lo": lo, "hi": hi + timedelta(days=1)}), day
    )
    own = [r for r in rows if r.get("task_id") == task]
    other = [r for r in rows if r.get("task_id") != task]  # pm 看板里的 am 槽行(am 看板恒空)
    if not own:
        tr = _q(conn, _SQL_TRACE, {"d": day, "lo": lo, "hi": hi, "task": task})
        if not tr or not any(bool(v) for v in tr[0].values()):
            return None
    notes: list[str] = []

    # ── 截点 ──
    half_lo, half_hi = half_window(day, slot)
    ok, wrows = _guarded(
        conn,
        notes,
        "本槽写入时刻",
        lambda: _q(
            conn,
            _SQL_SLOT_WRITES,
            {"task": task, "lo": lo, "hi": hi, "half_lo": half_lo, "half_hi": half_hi},
        ),
    )
    writes: list[Any] = [r.get("created_at") for r in own]
    if ok and wrows:
        writes += list(wrows[0].values())
    # 作战台四张账(指令 · 放过 · 到价裁定 · 快核拒)本场的写入也算「本场最后一笔写入」(执行官制 · 2026-11-12 展示面重做)
    ok, dwrows = _guarded(
        conn,
        notes,
        "本场作战台写入时刻",
        lambda: _q(conn, _SQL_DESK_WRITES, {"d": day, "task": task}),
    )
    if ok and dwrows:
        writes += list(dwrows[0].values())
    cutoff, cutoff_basis = slot_cutoff(day, slot, writes)

    # ── 前一交易日 · 背景标签 · 持仓 ──
    ok, prow = _guarded(
        conn,
        notes,
        "前一交易日",
        lambda: _q(
            conn,
            _SQL_PREV_DAY,
            {"d": day, "lo": day - timedelta(days=_DATA_DAY_LOOKBACK_DAYS)},
        ),
    )
    pd_raw = prow[0].get("d") if prow else None
    prev_day = pd_raw if isinstance(pd_raw, date) else None
    if ok and prev_day is None:
        notes.append(
            f"前一交易日:{_DATA_DAY_LOOKBACK_DAYS} 天内 daily_quotes 无行 ⇒ 日线类格(走势 / 快照)全缺"
        )
    context = _context(conn, prev_day, notes)
    positions, holdings_source = _positions(conn, prev_day, notes)
    fills = _fills(conn, day, lo, cutoff, notes)
    # ── 今天盈亏两个数的起点:前一交易日收盘逐票股数 / 收盘价 / 权益(读挂或没有那一行 ⇒ 昨收股数不知道 ⇒ 两个数都印「—」)──
    eq_row: dict[str, Any] | None = None
    if prev_day is not None:
        ok, erows = _guarded(
            conn,
            notes,
            "前一交易日收盘权益",
            lambda: _q(conn, _SQL_PREV_EQUITY, {"acct": _ACCOUNT, "d": prev_day}),
        )
        eq_row = erows[0] if ok and erows else None
    carried_by_code: dict[str, int] | None = None
    eq_close: dict[str, float] = {}
    if eq_row is not None:
        carried_by_code = {}
        for x in _list(eq_row.get("detail")):
            if isinstance(x, Mapping) and x.get("code") and _int(_num(x.get("shares"))) is not None:
                carried_by_code[str(x["code"])] = int(_num(x.get("shares")) or 0)
                # 只认收盘价口径的那一格(缺收盘价时写方会退到别的价 ⇒ 不拿它当昨收)
                if (
                    str(x.get("basis") or "close") == "close"
                    and (px := _px(x.get("price"))) is not None
                ):
                    eq_close[str(x["code"])] = px

    # ── 持仓码:快照 ∪ 截点前成交回报里的买入(当日新开仓)──
    pos_by_code = {p["code"]: p for p in positions}
    hold_codes = [p["code"] for p in positions]
    for f in fills or []:
        if (
            f["code"]
            and f["code"] not in hold_codes
            and str(f.get("action_type") or "") in ("buy", "add", "conditional_buy", "switch")
        ):
            hold_codes.append(f["code"])

    # ── 母裁决 · 预案 · 腿 ──
    own_ids = [str(r["decision_id"]) for r in own if r.get("decision_id")]
    parent_ids = sorted(
        {str(r["parent_id"]) for r in [*own, *other] if r.get("parent_id")} - set(own_ids)
    )
    link_ids = sorted({*own_ids, *parent_ids})
    ok, plan_rows = _guarded(
        conn,
        notes,
        "预案",
        lambda: _q(conn, _SQL_PLANS, {"d": day, "open": day_open, "cut": cutoff, "ids": link_ids}),
    )
    plans_ok = ok
    plans: list[dict[str, Any]] = [dict(p) for p in plan_rows or []]
    src_ids = sorted({str(p["decision_id"]) for p in plans if p.get("decision_id")} | set(link_ids))
    decisions_by_id: dict[str, dict[str, Any]] = {}
    if src_ids:
        ok, drows = _guarded(
            conn,
            notes,
            "母裁决 / 预案来源裁决",
            lambda: _q(conn, _SQL_DECISIONS_BY_ID, {"ids": src_ids}),
        )
        decisions_by_id = {str(r["decision_id"]): dict(r) for r in drows or []}
    tids: set[int] = set()
    for p in plans:
        for pl in p.get("legs") or []:
            if isinstance(pl, Mapping):
                for k in ("trigger_id", "rearmed_from"):
                    v = _int(pl.get(k))
                    if v is not None:
                        tids.add(v)
    ok, trows = _guarded(
        conn,
        notes,
        "台账腿",
        lambda: _q(
            conn,
            _SQL_LEGS,
            {
                "d": day,
                "lo": lo,
                "cut": cutoff,
                "tids": sorted(tids),
                "pids": [str(p["plan_id"]) for p in plans],
                "dids": link_ids,
            },
        ),
    )
    legs_ok = ok
    triggers_by_id = {int(t["trigger_id"]): dict(t) for t in trows or [] if t.get("trigger_id")}
    leg_rows, plan_view = _assemble_legs(
        plans, triggers_by_id, decisions_by_id, day=day, lo=lo, cutoff=cutoff
    )

    # ── 码全集 · 名字 · 收盘 · 读数 ──
    prop_codes = sorted({str(r["code"]) for r in own if r.get("code")})
    leg_codes = {str(lg["code"]) for lg in leg_rows if lg.get("code")}
    ok, events = _events(conn, day, lo, hi, cutoff, task, notes)
    cut_hhmm = cutoff.strftime("%H:%M")
    ev_codes = {str(e["code"]) for e in (events or {}).get("rows", []) if e.get("code")}
    # ── 作战台 · 执行官制(B~E 块原始行)──
    desk_raw = _desk_fetch(conn, notes, day=day, cutoff=cutoff, held_codes=hold_codes)
    desk_all, desk_spark = desk_codes(desk_raw)
    all_codes = sorted(
        {
            *hold_codes,
            *prop_codes,
            *leg_codes,
            *ev_codes,
            *desk_all,
            *(carried_by_code or {}),
            *(f["code"] for f in fills or []),
        }
        - {""}
    )
    ok, name_rows = _guarded(
        conn, notes, "股票名", lambda: _q(conn, _SQL_NAMES, {"codes": all_codes})
    )
    names = {str(r["code"]): r.get("name") for r in name_rows or []}
    # 事件行的名字同样只认 stocks.name(payload 里的 name 不用)
    for e in (events or {}).get("rows", []):
        e["name"] = names.get(str(e.get("code") or "")) if e.get("code") else None
    series_codes = sorted({*hold_codes, *prop_codes, *desk_spark})
    closes: dict[str, list[list[Any]]] = {}
    if prev_day is not None and series_codes:
        ok, crows = _guarded(
            conn,
            notes,
            "收盘序列",
            lambda: _q(
                conn,
                _SQL_CLOSES,
                {
                    "codes": series_codes,
                    "d": prev_day,
                    "lo": prev_day - timedelta(days=_CLOSES_LOOKBACK_DAYS),
                    "n": CLOSES_N,
                },
            ),
        )
        for r in crows or []:
            px = _num(r.get("close"))
            if px is not None and isinstance(r.get("trade_date"), date):
                closes.setdefault(str(r["code"]), []).append([r["trade_date"].isoformat(), px])
    readings: dict[str, dict[str, Any]] = {}
    readings_ok = True
    if all_codes:
        readings_ok, rrows = _guarded(
            conn,
            notes,
            "盘中读数",
            lambda: _q(conn, _SQL_READINGS, {"d": day, "cut": cutoff, "codes": all_codes}),
        )
        readings = {str(r["code"]): _reading(r, day) for r in rrows or []}
    ok, mrows = _guarded(
        conn, notes, "市场涨跌停", lambda: _q(conn, _SQL_MARKET, {"d": day, "cut": cutoff})
    )
    market = (
        {
            "limit_up": _int(mrows[0].get("mkt_limit_up_cnt")),
            "limit_down": _int(mrows[0].get("mkt_limit_down_cnt")),
            "ts": hhmm(mrows[0].get("ts")),
        }
        if ok and mrows
        else None
    )

    desk = _desk_assemble(
        desk_raw,
        day=day,
        slot=slot,
        cutoff=cutoff,
        names=names,
        closes=closes,
        readings=readings,
    )
    # ── 新系统几块(派工单 F2-1 · 每段一层 SAVEPOINT)──
    desk["newsys"] = newsys_reads(
        conn, notes, day=day, slot=slot, cutoff=cutoff, hold_codes=hold_codes, desk=desk
    )

    # ── 距现价(腿 / 入场带)──
    for lg in leg_rows:
        rd = readings.get(str(lg.get("code") or ""))
        lg["last"] = rd.get("price") if rd else None
        ref = lg.get("entry") if lg.get("entry") is not None else lg.get("entry_high")
        lg["dist_pct"] = _dist(lg["last"], ref)
        lg["name"] = names.get(str(lg.get("code") or ""))

    # ── A · 持仓 ──
    holdings = _holdings_block(
        conn,
        notes,
        day=day,
        cutoff=cutoff,
        hold_codes=hold_codes,
        pos_by_code=pos_by_code,
        names=names,
        closes=closes,
        readings=readings,
        leg_rows=leg_rows,
        plan_view=plan_view,
        fills=fills,
        own=own,
        other=other,
        day_open=day_open,
    )

    # ── 今天的盈亏两个数(在手 · 当日浮动 ‖ 已了结 · 当日)· 截点前的成交按时序加减仓位 ──
    day_pnl = _day_pnl(
        hold_codes=hold_codes,
        carried_by_code=carried_by_code,
        eq_close=eq_close,
        eq_row=eq_row,
        readings=readings,
        closes=closes,
        fills=fills,
    )
    for h in holdings:
        h["day_pnl"] = day_pnl["by_code"].get(h["code"])

    # ── B · 本槽议案 ──
    night = _night_phases(conn, notes, [*hold_codes, *prop_codes], day_open)
    for h in holdings:
        np_ = night.get(h["code"]) if night is not None else None
        h["night_phase"] = (np_ or {}).get("cycle_phase")
        h["night_phase_task"] = (np_ or {}).get("task_id")
    proposals = _proposals(
        own,
        day=day,
        slot=slot,
        names=names,
        closes=closes,
        readings=readings,
        decisions_by_id=decisions_by_id,
        plan_view=plan_view,
        leg_rows=leg_rows,
        night=night,
        legs_ok=plans_ok and legs_ok,
    )
    # 本槽撤腿:盘中两类前缀 ∧ 进终态的时刻落在本槽半日窗(撤腿不带任务名 · 按时刻归槽)
    veto_ids = {
        pv["plan_id"]
        for pv in plan_view.values()
        if pv["status"] == "vetoed"
        and pv.get("veto_rule_raw_prefix") in {p.rstrip(":") for p in _INTRADAY_VETO_PREFIXES}
        and (upd := parse_ts(pv.get("updated_at"))) is not None
        and half_lo <= upd <= cutoff
    }
    slot_plan_ids = {
        pv["plan_id"]
        for pv in plan_view.values()
        if pv.get("origin") == "endgame_plan"
        and (ca := parse_ts(pv.get("created_at"))) is not None
        and half_lo <= ca <= cutoff
    }
    linked_plan_ids = {pid for p in proposals for pid in p.get("plan_ids") or []}
    orphan_actions = [
        _orphan_action(plan_view[pid], names=names, closes=closes, readings=readings)
        for pid in sorted((veto_ids | slot_plan_ids) - linked_plan_ids)
    ]
    hold_by_code = {h["code"]: h for h in holdings}
    # 本场决策行里是执行官指令的那几条已在 C 指令账里(同一条 decision)⇒ 标出来,排版只把非指令行并进 C 的「其余落库动作」
    directive_ids = {str(d.get("decision_id")) for d in desk.get("directives") or []}
    for p in proposals:
        p["is_directive"] = str(p.get("decision_id") or "") in directive_ids
    for p in proposals:  # 议案卡上的「本槽撤腿」标记(同一张单可能挂在母裁决名下)
        p["slot_vetoed"] = any(pid in veto_ids for pid in p.get("plan_ids") or [])
        hh = hold_by_code.get(p["code"])  # 议案对象是持仓 ⇒ 走势叠持仓的保护位 / 成本 / 兑现锚
        p["hold_levels"] = dict(hh["levels"]) if hh else None
        p["hold_cost"] = hh["cost"] if hh else None
    tightened = [
        lg
        for lg in leg_rows
        if (tat := parse_ts(lg.get("tightened_at"))) is not None and half_lo <= tat <= cutoff
    ]

    # ── C · 腿与扳机(当日截点前已触发 / 截点时在途 / 今日在场预案的腿)──
    c_legs = [lg for lg in leg_rows if lg.get("on_day")]
    c_legs.sort(key=_leg_sort_key)

    # ── 计数 ──
    tail = _tail_count(plans, day, cutoff) if slot == "pm" else None
    fired = [lg for lg in c_legs if lg["kind"] == "fired"]
    armed = [lg for lg in c_legs if lg["kind"] == "armed"]
    counts: dict[str, Any] = {
        "holdings": len(holdings),
        "proposals": len(proposals),
        "other_slot_proposals": len(other) if slot == "pm" else None,
        "vetoes": len(veto_ids) if plans_ok else None,
        "tightened": len(tightened) if legs_ok else None,
        "distribute_up": sum(
            1
            for p in proposals
            if p.get("cycle_phase") == "distribute" and p.get("prior_phase") != "distribute"
        ),
        "fired": len(fired),
        "fired_exec": sum(1 for lg in fired if lg.get("tier") == "executable"),
        "fired_undisposed": sum(1 for lg in fired if lg.get("undisposed")),
        "armed": len(armed),
        "armed_exec": sum(1 for lg in armed if lg.get("tier") == "executable"),
        "closed": sum(1 for lg in c_legs if lg["kind"] == "closed"),
        "events": len(events["rows"]) if events is not None else None,
        "events_pending": events.get("pending") if events is not None else None,
        "fills": len(fills) if fills is not None else None,
        "tail_plans": tail,
        "tail_cap": _tail_cap() if slot == "pm" else None,
    }
    readings_ts = max(
        (str(r["ts_hhmm"]) for r in readings.values() if r.get("ts_hhmm")), default=None
    )
    return {
        "trade_day": day.isoformat(),
        "slot": slot,
        "slot_label": SLOT_LABEL[slot],
        "task_id": task,
        "prev_trade_day": prev_day.isoformat() if prev_day else None,
        # 页头胶囊「数据日」:两槽的数是两层 —— 日线到前一交易日收盘 + 盘中读数到截点前最新一轮
        "data_day": (
            f"{prev_day.isoformat() if prev_day else '—'} 收盘 · "
            + (f"盘中 {readings_ts}" if readings_ts else f"截点 {cut_hhmm}(盘中读数缺)")
        ),
        "as_of": cutoff.isoformat(timespec="seconds"),
        "as_of_hhmm": cut_hhmm,
        "as_of_basis": cutoff_basis,
        "readings_ts": readings_ts,
        "readings_ok": readings_ok,
        "context": context,
        "market": market,
        "holdings_source": holdings_source,
        "holdings": holdings,
        "day_pnl": day_pnl,
        "proposals": proposals,
        "orphan_actions": orphan_actions,
        "legs": c_legs if legs_ok else None,
        "events": events,
        "fills": fills,
        "counts": counts,
        "desk": desk,
        "notes": notes,
    }


def _day_pnl(
    *,
    hold_codes: Sequence[str],
    carried_by_code: Mapping[str, int] | None,
    eq_close: Mapping[str, float],
    eq_row: Mapping[str, Any] | None,
    readings: Mapping[str, Mapping[str, Any]],
    closes: Mapping[str, list[list[Any]]],
    fills: Sequence[Mapping[str, Any]] | None,
) -> dict[str, Any]:
    """逐票 + 合计的今天盈亏两个数(`day_pnl_by_code` / `day_pnl_total`)· 票 = 持仓卡的票 ∪ 昨收带进来的 ∪ 今天有成交的."""
    codes = sorted(
        {
            *hold_codes,
            *(carried_by_code or {}),
            *(str(f.get("code")) for f in fills or [] if f.get("code")),
        }
    )
    by_code: dict[str, dict[str, Any]] = {}
    for c in codes:
        rd = readings.get(c) or {}
        ser = closes.get(c) or []
        prev_close = eq_close.get(c) or rd.get("prev_close") or (ser[-1][1] if ser else None)
        if fills is None:
            by_code[c] = {
                "code": c,
                "carried_shares": (carried_by_code or {}).get(c)
                if carried_by_code is not None
                else None,
                "in_hand_shares": None,
                "bought_shares": None,
                "sold_shares": None,
                "n_fills": None,
                "float_pnl": None,
                "realized_pnl": None,
                "missing": ["成交回报读取失败"],
            }
            continue
        by_code[c] = day_pnl_by_code(
            c,
            carried=None if carried_by_code is None else int(carried_by_code.get(c, 0)),
            prev_close=_num(prev_close),
            last=_num(rd.get("price")),
            fills=[f for f in fills if str(f.get("code")) == c],
        )
    eq = _num((eq_row or {}).get("equity"))
    out = day_pnl_total(by_code, eq)
    if eq_row is None:
        out["missing"] = [
            "缺前一交易日收盘权益行(account_equity_daily)⇒ 昨收股数不知道",
            *out["missing"],
        ]
    out["by_code"] = by_code
    out["readings_ts"] = max(
        (str(readings[c].get("ts_hhmm")) for c in codes if (readings.get(c) or {}).get("ts_hhmm")),
        default=None,
    )
    return out


def _reading(r: Mapping[str, Any], day: date) -> dict[str, Any]:
    stale = _int(r.get("stale_minutes"))
    return {
        "price": _px(r.get("price")),
        "day_pct": round(x, 2) if (x := _num(r.get("pct_change"))) is not None else None,
        "vwap_rel": round(x, 2) if (x := _num(r.get("vwap_rel"))) is not None else None,
        "big_net_day": round(x, 2) if (x := _num(r.get("big_net_day"))) is not None else None,
        "seal_ratio": _num(r.get("seal_ratio")),
        "blowup_cnt": _int(r.get("blowup_cnt")),
        "boards": _int(r.get("boards")),
        "prev_close": _px(r.get("lvl_prev_close")),
        "ts_hhmm": hhmm(r.get("ts")),
        "stale_minutes": stale,
        "stale": stale is not None and stale >= STALE_MIN,
    }


def _dist(price: Any, level: Any) -> float | None:
    p, lv = _num(price), _num(level)
    if p is None or lv is None or p <= 0:
        return None
    return round((lv / p - 1.0) * 100.0, 2)


def _events(
    conn: Any, day: date, lo: datetime, hi: datetime, cutoff: datetime, task: str, notes: list[str]
) -> tuple[bool, dict[str, Any] | None]:
    ok, rows = _guarded(
        conn,
        notes,
        "事件收件箱",
        lambda: _q(conn, _SQL_EVENTS, {"task": task, "lo": lo, "hi": hi}),
    )
    if not ok:
        return False, None
    ok_p, prow = _guarded(
        conn,
        notes,
        "事件收件箱 · 未消化",
        lambda: _q(conn, _SQL_EVENTS_PENDING, {"d": day, "cut": cutoff}),
    )
    out_rows: list[dict[str, Any]] = []
    for e in rows or []:
        out_rows.append(
            {
                "event_id": _int(e.get("event_id")),
                "detected_at": when(e.get("detected_at"), day),
                "consumed_at": when(e.get("consumed_at"), day),
                "event_type": e.get("event_type"),
                "kind": e.get("kind"),
                "type_label": event_type_label(e),
                "code": str(e["code"]) if e.get("code") else None,
                "sector": e.get("sector"),
                "direction": e.get("direction") or None,
                "reading": event_reading(e),
                "disposition": scrub_text(e.get("disposition"), 160),
            }
        )
    pending = _int(prow[0].get("n")) if ok_p and prow else None
    return True, {"rows": out_rows, "pending": pending}


def _assemble_legs(
    plans: list[dict[str, Any]],
    triggers_by_id: Mapping[int, Mapping[str, Any]],
    decisions_by_id: Mapping[str, Mapping[str, Any]],
    *,
    day: date,
    lo: datetime,
    cutoff: datetime,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """全部进看板的腿(去重 · 截点时状态)+ 预案视图 {plan_id: {… legs(索引) · 截点时状态}}.

    预案腿走 `final_dashboard_data.resolve_legs`(按预案顺序一一对应 Mapping 腿 · 台账腿的号跟「实际读的那一行」走);
    其余台账行(当日已触发 / 在途 / 挂在议案名下)用 `resolve_leg(None, t)` 单独成腿。
    """
    leg_rows: list[dict[str, Any]] = []
    seen_tids: set[int] = set()
    plan_view: dict[str, dict[str, Any]] = {}
    for p in plans:
        pid = str(p["plan_id"])
        src = decisions_by_id.get(str(p.get("decision_id") or "")) or {}
        target = _px(src.get("realize_target"))
        plan_side = str(p.get("side") or "")
        side = "buy" if plan_side in ("buy", "add") else ("sell" if plan_side else None)
        # resolve_legs 只收 Mapping 腿、按顺序一一产出(之后才追加非预案腿 —— 这里传空,不会有)
        mlegs = [pl for pl in p.get("legs") or [] if isinstance(pl, Mapping)]
        resolved = resolve_legs(p, triggers_by_id, [], cutoff=cutoff, target=target)
        staged: list[
            tuple[Mapping[str, Any], dict[str, Any], Mapping[str, Any] | None, dict[str, Any]]
        ] = []
        fired_today = False
        for pl, lg in zip(mlegs, resolved, strict=False):
            trig = (
                triggers_by_id.get(lg["trigger_id"]) if lg.get("trigger_id") is not None else None
            )
            if trig is not None:
                st = ledger_leg_state(trig, lo=lo, cutoff=cutoff, day=day)
            elif pl.get("trigger_id") is None:
                st = inline_leg_check(pl, lo=lo, cutoff=cutoff, day=day)
            else:  # 引了台账号却查不到行(或读挂)⇒ 状态缺,不猜
                st = {"status": None, "fired_today": False, "fired_at": None, "later": None}
            fired_today = fired_today or bool(st.get("fired_today"))
            staged.append((pl, lg, trig, st))
        p_status, p_later = plan_status_asof(p, cutoff=cutoff, fired_today=fired_today, day=day)
        view_legs: list[dict[str, Any]] = []
        for pl, lg, trig, st in staged:
            row = _leg_row(
                lg,
                trig,
                st,
                code=str(p.get("code") or ""),
                day=day,
                lo=lo,
                cutoff=cutoff,
                plan_leg=pl if trig is None else None,
            )
            row.update(plan_id=pid, plan_origin=p.get("origin"), on_day=bool(p.get("on_day")))
            if trig is None:
                row["side"] = side
                if not row["fired_today"]:  # 内联腿没响 ⇒ 状态随预案(截点时)
                    row["status"] = "armed" if p_status in ("triggered", "partial") else p_status
                    row["later"] = row.get("later") or p_later
                    if row["status"] not in _ARMED_STATES and not p_later:
                        # 截点前预案已进终态(否决 / 过期 / 成交)⇒ 印那一刻(预案 updated_at)
                        row["closed_at"] = when(p.get("updated_at"), day)
            elif row["status"] not in _ARMED_STATES and not row["fired_today"] and p_later:
                # 台账腿随预案一起被否决 / 撤防(腿上无时间戳)⇒ 截点后才发生的,按预案的 later 回到在途
                if p_status in ("armed", "triggered", "partial") and row["status"] in (
                    "vetoed",
                    "disarmed",
                    "expired",
                ):
                    row["status"], row["later"] = "armed", p_later
            row["kind"] = leg_kind(row["status"], row["fired_today"])
            if row.get("trigger_id") is not None:
                seen_tids.add(int(row["trigger_id"]))
            view_legs.append(row)
            leg_rows.append(row)
        plan_view[pid] = {
            "plan_id": pid,
            "code": str(p.get("code") or ""),
            "side": plan_side or None,
            "origin": p.get("origin"),
            "decision_id": p.get("decision_id"),
            "status": str(p.get("status") or "") or None,
            "status_asof": p_status,
            "later": p_later,
            "veto_rule": scrub_text(p.get("veto_rule"), 140),
            "veto_rule_raw_prefix": str(p.get("veto_rule") or "").split(":", 1)[0] or None,
            "updated_at": p.get("updated_at"),
            "updated_hhmm": when(p.get("updated_at"), day),
            "created_at": p.get("created_at"),
            "trade_date": p["trade_date"].isoformat()
            if isinstance(p.get("trade_date"), date)
            else None,
            "expiry": p["expiry"].isoformat() if isinstance(p.get("expiry"), date) else None,
            "target_pct": round(x * 100.0, 2)
            if (x := _num(p.get("target_position_pct"))) is not None
            else None,
            "on_day": bool(p.get("on_day")),
            "legs": view_legs,
        }
    for tid in sorted(triggers_by_id):
        if tid in seen_tids:
            continue
        t = triggers_by_id[tid]
        armed = parse_ts(t.get("armed_at"))
        if armed is not None and armed > cutoff:
            continue  # 截点后才武装的非预案腿不进看板(预案腿的重挂回溯由 resolve_legs 管)
        lg = resolve_leg(None, t)
        st = ledger_leg_state(t, lo=lo, cutoff=cutoff, day=day)
        row = _leg_row(lg, t, st, code=str(t.get("code") or ""), day=day, lo=lo, cutoff=cutoff)
        row.update(plan_id=None, plan_origin=None, on_day=bool(t.get("on_day")))
        row["kind"] = leg_kind(row["status"], row["fired_today"])
        leg_rows.append(row)
    return leg_rows, plan_view


def _leg_row(
    lg: Mapping[str, Any],
    trig: Mapping[str, Any] | None,
    st: Mapping[str, Any],
    *,
    code: str,
    day: date,
    lo: datetime,
    cutoff: datetime,
    plan_leg: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    row = dict(lg)
    row["code"] = code or (str(trig.get("code")) if trig and trig.get("code") else "")
    row["status"] = st.get("status")
    row["fired_today"] = bool(st.get("fired_today"))
    row["fired_at"] = st.get("fired_at")
    row["fired_price"] = st.get("fired_price")
    row["later"] = st.get("later")
    row["check"] = st.get("check")
    row["closed_at"] = None  # 内联腿随预案进终态的时刻(`_assemble_legs` 补)
    row["op"] = leg_op(trig, row, plan_leg)
    if row["op"] == "事件":  # 事件型腿(解禁日 / 公告)没有价位 · 台账 value 占位 0 不是价
        row["entry"] = None
    row["armed_by"] = trig.get("armed_by") if trig else None
    row["label"] = leg_display_label(
        row.get("leg"), row.get("tier"), trig.get("armed_by") if trig else None
    ) or row.get("label")
    if trig is not None:
        # 买卖方向只经 `judge_leg_side`(腿型 / 写方压过 arm_side · 误标成 buy 的保护腿照样是卖 · 回修第一轮 H3 · 评审 R6)
        from src.db.trigger_ledger import judge_leg_side

        row["side"] = judge_leg_side(dict(trig)).eval_side
        disposed = parse_ts(trig.get("disposed_at"))
        row["undisposed"] = row["fired_today"] and (disposed is None or disposed > cutoff)
        mc = trig.get("mechanical_checks")
        tat = parse_ts(mc.get("tightened_at")) if isinstance(mc, Mapping) else None
        # 收紧留痕(`review_trade_plan(action='tighten')` 写 tightened_at / tighten_from)· 截点后才收紧的不算
        keep = tat is not None and lo <= tat <= cutoff
        row["tightened_at"] = tat.isoformat(timespec="seconds") if keep and tat else None
        row["tightened"] = (
            f"{when(tat, day)} 收紧 ← {fmt_num(mc.get('tighten_from'))}"
            if keep and isinstance(mc, Mapping)
            else None
        )
    else:
        row["side"] = None
        row["undisposed"] = False
        row["tightened_at"] = None
        row["tightened"] = None
    return row


def fmt_num(v: Any) -> str:
    x = _num(v)
    return f"{x:,.2f}" if x is not None else "—"


def _leg_sort_key(lg: Mapping[str, Any]) -> tuple[Any, ...]:
    """C 表排序:已触发(按时刻)→ 在途可执行 → 在途提示 / 观察 → 终态;同档里卖出侧(持仓的保护)在前."""
    kind_rank = {"fired": 0, "armed": 1, "closed": 2}.get(str(lg.get("kind")), 3)
    exec_rank = 0 if lg.get("tier") == "executable" else 1
    side_rank = 0 if lg.get("side") == "sell" else 1
    return (
        kind_rank,
        str(lg.get("fired_at") or "") if kind_rank == 0 else "",
        exec_rank,
        side_rank,
        str(lg.get("code") or ""),
        _int(lg.get("trigger_id")) or 0,
    )


def _night_phases(
    conn: Any, notes: list[str], codes: Sequence[str], day_open: datetime
) -> dict[str, dict[str, Any]] | None:
    cs = sorted({c for c in codes if c})
    if not cs:
        return {}
    ok, rows = _guarded(
        conn,
        notes,
        "夜庭段",
        lambda: _q(conn, _SQL_NIGHT_PHASE, {"codes": cs, "before": day_open}),
    )
    if not ok:
        return None
    return {str(r["code"]): dict(r) for r in rows or []}


def _holdings_block(
    conn: Any,
    notes: list[str],
    *,
    day: date,
    cutoff: datetime,
    hold_codes: list[str],
    pos_by_code: Mapping[str, Mapping[str, Any]],
    names: Mapping[str, Any],
    closes: Mapping[str, list[list[Any]]],
    readings: Mapping[str, Mapping[str, Any]],
    leg_rows: list[dict[str, Any]],
    plan_view: Mapping[str, Mapping[str, Any]],
    fills: list[dict[str, Any]] | None,
    own: list[dict[str, Any]],
    other: list[dict[str, Any]],
    day_open: datetime,
) -> list[dict[str, Any]]:
    if not hold_codes:
        return []
    levels_by_code: dict[str, dict[str, Any]] = {}
    ok, lrows = _guarded(
        conn,
        notes,
        "持仓保护位 / 止损腿",
        lambda: _q(
            conn,
            _SQL_SELL_LEVELS,
            {"codes": hold_codes, "cut": cutoff, "cut_day": cutoff.date()},
        ),
    )
    if ok:
        levels_by_code = _pick_protect_and_stop(lrows or [])
    ok, krows = _guarded(
        conn,
        notes,
        "兑现单键",
        lambda: _q(conn, _SQL_REALIZE_KEY, {"codes": hold_codes, "cut": cutoff}),
    )
    realize_by_code = {str(r["code"]): r for r in krows or []}
    origins = _origins(conn, notes)
    from src.db.holdings import ORIGIN_UNKNOWN_LABEL, origin_label

    legs_by_tid = {int(lg["trigger_id"]): lg for lg in leg_rows if lg.get("trigger_id") is not None}
    out: list[dict[str, Any]] = []
    for code in hold_codes:
        pos = pos_by_code.get(code) or {}
        rd = readings.get(code) or {}
        cost = _px(pos.get("cost"))
        ser = list(closes.get(code) or [])
        prev_close = rd.get("prev_close") or (ser[-1][1] if ser else None) or _px(pos.get("close"))
        last = rd.get("price")
        mark = last if last is not None else prev_close
        pnl = (
            round((float(mark) / cost - 1.0) * 100.0, 2)
            if mark is not None and cost is not None and cost > 0
            else None
        )
        lv = levels_by_code.get(code) or {}
        rk = realize_by_code.get(code) or {}
        # 今日在场的预案(该码)+ 今日截点前已触发、不在预案里的台账腿
        code_plans = [pv for pv in plan_view.values() if pv["code"] == code and pv.get("on_day")]
        plan_legs = [lg for pv in code_plans for lg in pv["legs"]]
        in_plan = {id(lg) for lg in plan_legs}
        extra_fired = [
            lg
            for lg in leg_rows
            if lg.get("code") == code
            and lg["kind"] == "fired"
            and lg.get("plan_id") is None
            and id(lg) not in in_plan
        ]
        exit_plan = next(
            (
                pv
                for pv in code_plans
                if pv.get("side") in ("sell", "reduce")
                and pv.get("status_asof") in _LIVE_PLAN
                and pv.get("target_pct") is not None
            ),
            None,
        )
        own_rows = [r for r in own if r.get("code") == code]
        other_rows = [r for r in other if r.get("code") == code]
        org = (origins or {}).get(code) if origins is not None else None
        origin = str(org["origin"]) if org and org.get("origin") else None
        protect_leg = legs_by_tid.get(_int(lv.get("protect_trigger_id")) or -1)
        out.append(
            {
                "code": code,
                "name": names.get(code),
                "origin": origin,
                "origin_label": (
                    origin_label(origin, _num((org or {}).get("system_share")))
                    if origins is not None
                    else ORIGIN_UNKNOWN_LABEL
                ),
                "weight_pct": round(w * 100.0, 2)
                if (w := _num(pos.get("weight"))) is not None
                else None,
                "weight_basis": pos.get("weight_basis"),
                "new_today": code not in pos_by_code,
                "cost": cost,
                "prev_close": _px(prev_close),
                "last": last,
                "last_ts": rd.get("ts_hhmm"),
                "stale_minutes": rd.get("stale_minutes"),
                "stale": bool(rd.get("stale")),
                "day_pct": rd.get("day_pct"),
                "vwap_rel": rd.get("vwap_rel"),
                "big_net_day": rd.get("big_net_day"),
                "pnl_pct": pnl,
                "levels": {
                    "protect": lv.get("protect"),
                    "stop": lv.get("stop"),
                    "realize": _px(rk.get("tgt")),
                },
                "level_refs": {
                    "protect_trigger_id": lv.get("protect_trigger_id"),
                    "protect_fired_today": bool(protect_leg and protect_leg.get("fired_today")),
                    "stop_trigger_id": lv.get("stop_trigger_id"),
                    "realize_decision_id": rk.get("decision_id"),
                },
                "plans": [{k: pv.get(k) for k in _PLAN_OUT_KEYS} for pv in code_plans],
                "exit_target_pct": exit_plan.get("target_pct") if exit_plan else None,
                "legs": plan_legs + extra_fired,
                "fired_today": sum(1 for lg in [*plan_legs, *extra_fired] if lg.get("fired_today")),
                "fills": [f for f in fills or [] if f["code"] == code],
                "slot_phase": own_rows[-1].get("cycle_phase") if own_rows else None,
                "slot_decision_ids": [str(r["decision_id"]) for r in own_rows],
                "am_phase": other_rows[-1].get("cycle_phase") if other_rows else None,
                "closes": ser,
                "intraday": (
                    {"ts": f"{day.isoformat()} {rd['ts_hhmm']}", "price": last}
                    if last is not None and rd.get("ts_hhmm")
                    else None
                ),
            }
        )
    out.sort(key=lambda h: (h["weight_pct"] is None, -(h["weight_pct"] or 0.0), h["code"]))
    return out


def _proposals(
    own: list[dict[str, Any]],
    *,
    day: date,
    slot: str,
    names: Mapping[str, Any],
    closes: Mapping[str, list[list[Any]]],
    readings: Mapping[str, Mapping[str, Any]],
    decisions_by_id: Mapping[str, Mapping[str, Any]],
    plan_view: Mapping[str, Mapping[str, Any]],
    leg_rows: list[dict[str, Any]],
    night: Mapping[str, Mapping[str, Any]] | None,
    legs_ok: bool,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in own:
        code = str(r.get("code") or "")
        did = str(r.get("decision_id") or "")
        pid = str(r.get("parent_id") or "") or None
        ul = r.get("update_log")
        row = {**r, "raw_action": raw_action_of(ul)}
        verdict = row_verdict(row)
        parent = decisions_by_id.get(pid or "") if pid else None
        p_verdict = row_verdict(parent) if parent else None
        linked = {did, pid} - {None, ""}
        plans = [pv for pv in plan_view.values() if str(pv.get("decision_id") or "") in linked]
        plan_leg_ids = {id(lg) for pv in plans for lg in pv["legs"]}
        extra = [
            lg
            for lg in leg_rows
            if lg.get("plan_id") is None
            and id(lg) not in plan_leg_ids
            and str(lg.get("decision_id") or "") in linked
            and lg["kind"] in ("fired", "armed")
        ]
        rd = readings.get(code) or {}
        prior = (parent or {}).get("cycle_phase") or ((night or {}).get(code) or {}).get(
            "cycle_phase"
        )
        rw = _int(r.get("realize_window_td"))
        if rw is None and parent:
            rw = _int(parent.get("realize_window_td"))
        out.append(
            {
                "decision_id": did or None,
                "code": code,
                "name": names.get(code),
                "task_id": r.get("task_id"),
                "created_hhmm": when(r.get("created_at"), day),
                "verdict": verdict,
                "verdict_label": "议案" if verdict == "observe" else verdict_label(verdict),
                "action_type": r.get("action_type"),
                "decision_class": r.get("decision_class"),
                "reason_class": reason_class_of(ul),
                "reason_label": reason_label(reason_class_of(ul)),
                "cycle_phase": r.get("cycle_phase"),
                "prior_phase": prior,
                "prior_phase_source": "parent" if (parent or {}).get("cycle_phase") else "night",
                "phase_basis": [
                    t for b in phase_basis_of(ul)[:3] if (t := scrub_text(b, 110)) is not None
                ],
                "parent": (
                    {
                        "decision_id": pid,
                        "task_id": parent.get("task_id"),
                        "verdict": p_verdict,
                        "verdict_label": verdict_label(p_verdict),
                        "decision_class": parent.get("decision_class"),
                        "cycle_phase": parent.get("cycle_phase"),
                        "created_at": stamp(parent.get("created_at")),
                        "size_hint_pct": round(x * 100.0, 2)
                        if (x := _num(parent.get("size_hint"))) is not None
                        else None,
                        "realize_target": _px(parent.get("realize_target")),
                    }
                    if parent
                    else ({"decision_id": pid} if pid else None)
                ),
                "size_hint_pct": round(x * 100.0, 2)
                if (x := _num(r.get("size_hint"))) is not None
                else None,
                "realize_window_td": rw,
                "plan_ids": [pv["plan_id"] for pv in plans],
                "plans": [{k: pv.get(k) for k in _PLAN_OUT_KEYS} for pv in plans],
                "legs": ([lg for pv in plans for lg in pv["legs"]] + extra) if legs_ok else None,
                "last": rd.get("price"),
                "last_ts": rd.get("ts_hhmm"),
                "day_pct": rd.get("day_pct"),
                "vwap_rel": rd.get("vwap_rel"),
                "stale": bool(rd.get("stale")),
                "closes": list(closes.get(code) or []),
                "intraday": (
                    {"ts": f"{day.isoformat()} {rd['ts_hhmm']}", "price": rd.get("price")}
                    if rd.get("price") is not None and rd.get("ts_hhmm")
                    else None
                ),
            }
        )
    return out


def _orphan_action(
    pv: Mapping[str, Any],
    *,
    names: Mapping[str, Any],
    closes: Mapping[str, list[list[Any]]],
    readings: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """本槽的撤腿 / 产单没有配套议案行(闸门 21 要求配套 · 缺了如实摆出来)."""
    code = str(pv.get("code") or "")
    rd = readings.get(code) or {}
    return {
        "code": code,
        "name": names.get(code),
        "kind": "veto" if pv.get("status") == "vetoed" else "plan",
        "plan": {k: pv.get(k) for k in _PLAN_OUT_KEYS},
        "legs": list(pv.get("legs") or []),
        "last": rd.get("price"),
        "day_pct": rd.get("day_pct"),
        "last_ts": rd.get("ts_hhmm"),
        "closes": list(closes.get(code) or []),
    }


def _tail_count(plans: Sequence[Mapping[str, Any]], day: date, cutoff: datetime) -> int:
    """下午场当日盘中买单张数(截点前建 · 非 vetoed · DEC-283 K10 起只计数不设上限 · 原写口计数函数已删)."""
    return sum(
        1
        for p in plans
        if p.get("origin") == "endgame_plan"
        and str(p.get("side") or "") in ("buy", "add")
        and p.get("trade_date") == day
        and str(p.get("status") or "") != "vetoed"
    )


def _tail_cap() -> int | None:
    """盘中买单张数上限 —— 🔴 DEC-283 K10 起**没有张数上限**(DEC-199 ≤2 张退役 · 底线由快核守)⇒ 恒 None(卡面不印分母)."""
    return None


# ════════════════════════════════════ 作战台 · 执行官制 · 取数与组装(B~E 块) ════════════════════════════════════


def _guarded_err[T](
    conn: Any,
    notes: list[str],
    errors: dict[str, str],
    key: str,
    what: str,
    fn: Callable[[], T],
) -> T | None:
    """同 `_guarded`,另把错因记进 `errors[key]`(那一块印「本块取数失败:<原因>」· 读挂 ≠ 读到空)."""
    try:
        with conn.transaction():
            out = fn()
            if _in_error(conn):
                raise RuntimeError("被调函数吞了异常,事务已中止")
        return out
    except Exception as e:  # noqa: BLE001 · 看板是旁路:一段缺位只让那一段印失败
        first = (str(e).strip().splitlines() or [""])[0]
        logger.warning(f"dash_endgame_data · {what} 读取失败 · {type(e).__name__}: {first:.160}")
        notes.append(f"{what}:读取失败({type(e).__name__})· 本段按缺位处理")
        errors[key] = f"{what} · {type(e).__name__}: {first[:160]}"
        return None


def _desk_fetch(
    conn: Any,
    notes: list[str],
    *,
    day: date,
    cutoff: datetime | None = None,
    held_codes: Sequence[str] = (),
) -> dict[str, Any]:
    """作战台各表当日的原始行(只读 · 每段一层 SAVEPOINT)· 读挂的段 = None + `errors[段]`;截点在组装时判.

    B 块「当下最强的线 → 线内成员表」= `src/desk_panel/lines.py::load_surface`(本地面板同一个取数 · 截至本场截点)。"""
    errors: dict[str, str] = {}
    raw: dict[str, Any] = {"errors": errors}

    def get(
        key: str, what: str, sql: str, params: Mapping[str, Any]
    ) -> list[dict[str, Any]] | None:
        return _guarded_err(conn, notes, errors, key, what, lambda: _q(conn, sql, params))

    prow = get("plan", "作战计划", _SQL_BATTLE_PLAN, {"d": day})
    raw["plan"] = None if prow is None else (_dict(prow[0].get("j")) if prow else {})
    raw["directives"] = get("directives", "指令账", _SQL_DESK_DIRECTIVES, {"d": day})
    arr_rows = get("arrivals", "到价裁定", _SQL_DESK_ARRIVALS, {"d": day})
    raw["arrivals"] = None if arr_rows is None else [_dict(r.get("a")) for r in arr_rows]
    raw["passes"] = get("passes", "放过账", _SQL_DESK_PASSES, {"d": day})
    raw["rejections"] = get("rejections", "快核拒", _SQL_DESK_REJECTIONS, {"d": day})
    raw["gate_rejections"] = get(
        "gate_rejections", "写口闸拒", _SQL_DESK_GATE_REJECTIONS, {"d": day}
    )
    raw["pass_extras"] = get("pass_extras", "放过账新三列", _SQL_DESK_PASS_EXTRAS, {"d": day})
    bcol = get("pass_book", "放过账哪本账一列(在不在)", _SQL_DESK_PASS_BOOK_COL, {})
    raw["pass_book"] = (
        get("pass_book", "放过账哪本账", _SQL_DESK_PASS_BOOK, {"d": day}) if bcol else None
    )
    raw["wakes"] = get("wakes", "叫醒事件", _SQL_DESK_WAKES, {"d": day, "tasks": list(WAKE_TASKS)})
    raw["opp_rows"] = get("opportunity", "机会账", _SQL_OPPORTUNITY, {"d": day})
    raw["opp_base"] = get("opportunity", "机会账基线", _SQL_OPPORTUNITY_BASE, {"d": day})
    erow = get("env", "盘中快闸读数", _SQL_ENV_INTRADAY, {"d": day})
    raw["env"] = None if erow is None else (erow[0] if erow else {})
    raw["surface"] = None
    if cutoff is not None:
        from src.desk_panel.lines import load_surface

        raw["surface"] = _guarded_err(
            conn,
            notes,
            errors,
            "surface",
            "线表 / 成员表",
            lambda: load_surface(conn, day, cutoff, held_codes=list(held_codes)),
        )
    return raw


def desk_codes(raw: Mapping[str, Any]) -> tuple[set[str], set[str]]:
    """作战台各段涉及的票码 → (全部 · 要画走势的)· B 块成员的真名由 `load_surface` 自己取(不画走势 ⇒ 第二项恒空)."""
    allc: set[str] = set()
    for r in raw.get("directives") or []:
        c = _dict(r.get("dd")).get("code")
        if c:
            allc.add(str(c))
    for key in ("arrivals", "rejections", "gate_rejections"):
        for r in raw.get(key) or []:
            if r.get("code"):
                allc.add(str(r["code"]))
    for r in raw.get("wakes") or []:
        codes = _list(r.get("stock_codes"))
        if str(r.get("task_id")) != "line_pulse":  # 线脉搏前排码在事件读数里已带名字 · 不逐只查
            allc.update(str(c) for c in codes if c)
    # G 时间线的放过(一只码 ⇒ 真名)· H 机会账逐行的票(真名只认 stocks)
    for r in raw.get("passes") or []:
        allc.update(str(c) for c in _list(r.get("codes")) if c)
    for r in raw.get("opp_rows") or []:
        if r.get("code"):
            allc.add(str(r["code"]))
    return {c for c in allc if re.fullmatch(r"\d{6}", c)}, set()


def _desk_assemble(
    raw: Mapping[str, Any],
    *,
    day: date,
    slot: str,
    cutoff: datetime,
    names: Mapping[str, Any],
    closes: Mapping[str, list[list[Any]]],
    readings: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """原始行 → 看板 `desk` 段(A 计数 · B 线 → 票 · C 指令账 · D 到价裁定 · E 叫醒与放过 / 快核拒)· 全部按截点 as-of."""
    errors = dict(raw.get("errors") or {})
    fill_era = day >= FILL_ERA_DAY
    plan_raw = raw.get("plan")
    plan: dict[str, Any] = dict(plan_raw or {})

    # ── C · 指令账(全天截点前 · 带场次)──
    dirs: list[dict[str, Any]] | None = None
    if raw.get("directives") is not None:
        dirs = [v for r in raw["directives"] if (v := directive_view(r, cutoff=cutoff, day=day))]
        for d in dirs:
            d["name"] = names.get(d["code"])
    # ── D · 到价裁定 ──
    arrs: list[dict[str, Any]] | None = None
    if raw.get("arrivals") is not None:
        rn = _rehand_counts(raw["arrivals"])
        arrs = [
            v
            for a in raw["arrivals"]
            if (
                v := arrival_view(
                    a, cutoff=cutoff, day=day, rehand_n=rn.get(_int(a.get("arrival_id")) or -1, 0)
                )
            )
        ]
        for a in arrs:
            a["name"] = names.get(a["code"])
    # ── 放过账(截点前)──
    passes: list[dict[str, Any]] | None = None
    pex = {_int(x.get("id")): x for x in raw.get("pass_extras") or []}
    pbk = {_int(x.get("id")): x.get("book") for x in raw.get("pass_book") or []}
    if raw.get("passes") is not None:
        passes = []
        for p in raw["passes"]:
            at = parse_ts(p.get("created_at"))
            if at is None or at > cutoff:
                continue
            passes.append(
                {
                    "id": _int(p.get("id")),
                    "task_id": p.get("task_id"),
                    "slot": row_slot(p.get("task_id"), at),
                    "at": when(at, day),
                    "at_dt": at,
                    "line_key": p.get("line_key"),
                    "event_ref": str(p.get("event_ref") or "") or None,
                    "codes": [str(c) for c in _list(p.get("codes"))],
                    "kind": p.get("kind"),
                    "machine": str(p.get("task_id") or "") == "line_pulse",
                    "reason": scrub_text(p.get("reason"), 600),
                    "readings": [x for x in _list(p.get("readings")) if isinstance(x, Mapping)],
                    # 包 D:哪条读数变了就买 · 被哪道闸拦 · 自动登记的条件号(放过账新三列 · 读不到 ⇒ 键 None)
                    "buy_if": _dict(pex.get(_int(p.get("id")), {}).get("buy_if")) or None,
                    "blocked_by": (pex.get(_int(p.get("id")), {}) or {}).get("blocked_by"),
                    "condition_id": _int(
                        (pex.get(_int(p.get("id")), {}) or {}).get("condition_id")
                    ),
                    "extras_read": raw.get("pass_extras") is not None,
                    # 放过记在哪本账(迁移 0353 `desk_pass_ledger.book` · 列没有 / 空 ⇒ None 印「没标哪本账」)
                    "book": pbk.get(_int(p.get("id"))) or None,
                }
            )
    # ── 快核拒 ──
    rejs: list[dict[str, Any]] | None = None
    if raw.get("rejections") is not None:
        rejs = []
        for r in raw["rejections"]:
            at = parse_ts(r.get("created_at"))
            if at is None or at > cutoff:
                continue
            floors = [
                {
                    "key": str(x.get("key") or ""),
                    "label": FLOOR_ZH.get(str(x.get("key") or ""), str(x.get("key") or "—")),
                    "msg": scrub_text(x.get("msg"), 240),
                }
                for x in _list(r.get("reasons"))
                if isinstance(x, Mapping)
            ]
            rejs.append(
                {
                    "source": "quick_check",
                    "id": _int(r.get("id")),
                    "slot": row_slot(r.get("task_id"), at),
                    "at": when(at, day),
                    "at_sort": at.isoformat(),
                    "code": str(r.get("code") or ""),
                    "name": names.get(str(r.get("code") or "")),
                    "action": DESK_ACTION_ZH.get(
                        str(r.get("action") or ""), str(r.get("action") or "—")
                    ),
                    "pct": round(x * 100.0, 2) if (x := _num(r.get("pct"))) is not None else None,
                    "floors": floors,
                    # 写口把所引读数的核对结果存在拒单行的行级 facts.cited(回修第一轮 H2)
                    "cited": rejection_cited(r),
                    # 快核回执 facts.book_effective = 这一单按哪本账过的闸(包 A)
                    "book": str(_dict(r.get("facts")).get("book_effective") or "") or None,
                }
            )
    gate_rejs: list[dict[str, Any]] | None = None
    if raw.get("gate_rejections") is not None:
        gate_rejs = []
        for r in raw["gate_rejections"]:
            at = parse_ts(r.get("created_at"))
            if at is None or at > cutoff:
                continue
            key = str(r.get("gate_key") or "")
            gate_rejs.append(
                {
                    "source": "write_gate",
                    "id": _int(r.get("id")),
                    "slot": row_slot(r.get("task_id"), at),
                    "at": when(at, day),
                    "at_sort": at.isoformat(),
                    "code": str(r.get("code") or ""),
                    "name": names.get(str(r.get("code") or "")),
                    "action": DESK_ACTION_ZH.get(
                        str(r.get("action") or ""), str(r.get("action") or "—")
                    ),
                    "pct": None,
                    "gate_key": key or None,
                    "user_insist": bool(r.get("user_insist")),
                    "book": str(_dict(r.get("args_digest")).get("book") or "") or None,
                    "line_key": str(_dict(r.get("args_digest")).get("line_key") or "") or None,
                    "floors": [
                        {
                            "key": key,
                            "label": FLOOR_ZH.get(key, key or "写口闸"),
                            "msg": scrub_text(r.get("receipt"), 240),
                        }
                    ],
                    "cited": [],
                }
            )
    # ── 叫醒事件(截点前)+ 回答 ──
    wakes: list[dict[str, Any]] | None = None
    if raw.get("wakes") is not None:
        wakes = []
        for w in raw["wakes"]:
            at = parse_ts(w.get("created_at"))
            if at is None or at > cutoff:
                continue
            wk = _dict(w.get("wake"))
            kind = wake_kind(w.get("event_type"), w.get("state"), w.get("task_id"), wk)
            codes = [str(c) for c in _list(w.get("stock_codes")) if c]
            lk = str(w.get("line_key") or "") or None
            obj = _dict(wk.get("object"))
            ev = {
                "id": _int(w.get("id")),
                "ref": event_ref_of(w.get("task_id"), w.get("id"), kind),
                "task_id": w.get("task_id"),
                "slot": row_slot(None, at),
                "at": when(at, day),
                "at_dt": at,
                "kind": kind,
                "kind_label": WAKE_EVENT_ZH.get(kind, kind),
                "family": wake_family(kind),
                "answer": wake_answer_need(kind, wk),
                "label": scrub_text(w.get("label"), 40),
                "state": w.get("state"),
                "codes": codes,
                "line_key": lk,
                "target": scrub_text(obj.get("line_name") or w.get("ev_name"), 40)
                if wake_family(kind) == "line"
                else None,
                "summary": scrub_text(w.get("summary"), 600),
                # 五种必答情形(E 块分栏)· 写方标的「此刻买得到」(包 B2 第二段 · 没标 ⇒ None 印未建)· 范围标 · 条件号
                "case": wake_case(kind, wk),
                "buyable": wk.get("buyable") if isinstance(wk.get("buyable"), bool) else None,
                "buyable_why": scrub_text(wk.get("buyable_why"), 120),
                # 这把尺最近准不准(写方带在事件行 · 包 B2 读 E2 `ruler_recent`)· 没带 ⇒ None 不印
                "ruler": scrub_text(wk.get("ruler"), 160),
                "scope": [str(x) for x in _list(wk.get("scope"))],
                "condition_id": _int(wk.get("condition_id")),
                "object_key": str(obj.get("key") or "") or None,
                "object_kind": str(obj.get("kind") or "") or None,
            }
            wakes.append(ev)
        for ev in wakes:
            ev["answers"] = wake_answer(
                ev,
                passes=passes or [],
                directives=dirs or [],
                arrivals=arrs or [],
            )
            human = [x for x in ev["answers"] if x["kind"] != "machine_unexplained"]
            if any(x["kind"] == "pass" for x in human):
                ev["answer_kind"] = "pass"
            elif human:
                ev["answer_kind"] = "acted"
            elif ev["answer"] in ("必答", "逐条必答"):
                ev["answer_kind"] = "none"
            else:
                ev["answer_kind"] = "info"  # 必读 / 可不答:没答不记未解释(行为表四)
    matched_pass_ids = {
        x.get("pass_id") for ev in wakes or [] for x in ev.get("answers") or [] if x.get("pass_id")
    }
    passes_other = [p for p in passes or [] if p["id"] not in matched_pass_ids]
    # ── B · 当下最强的线 → 线内成员表(本地面板同一个推导 · `src/desk_panel/lines.py`)──
    groups: dict[str, Any] | None = None
    if raw.get("surface") is not None:
        from src.desk_panel.lines import surface_view

        groups = surface_view(raw["surface"], day=day)
    # ── 当天每个决定的时间线(买或不买 · 所引读数与机器核对结果)· 机会账当日一屏 ──
    all_rejs = None if rejs is None else [*rejs, *(gate_rejs or [])]
    timeline = decision_timeline(dirs, passes, all_rejs, names)
    opportunity = opportunity_view(
        raw.get("opp_rows"), raw.get("opp_base"), cutoff=cutoff, names=names
    )
    # ── A · 计数(本场 · 截点前)──
    own = lambda rows: [r for r in rows or [] if r.get("slot") == slot]  # noqa: E731
    counts = desk_counts(
        own(dirs) if dirs is not None else None,
        own(arrs) if arrs is not None else None,
        own(rejs) if rejs is not None else None,
        own(wakes) if wakes is not None else None,
        fill_era=fill_era,
    )
    # 本场截点前的放过账条数(执行官自己写的 · 机器代记的「未解释」另一格)· 读挂 ⇒ 不给键(网页不印那一行 · 不印 0)
    if passes is not None:
        mine = own(passes)
        counts["passes"] = sum(1 for x in mine if not x["machine"])
        counts["passes_machine"] = sum(1 for x in mine if x["machine"])
    env = raw.get("env")
    qg_at = parse_ts((env or {}).get("quick_gate_at"))
    ice = _dict(plan.get("ice_lock"))
    gate = loss_gate_story(env, plan.get("ice_lock"), cutoff=cutoff, day=day)
    return {
        "fill_era": fill_era,
        "errors": errors,
        "plan": (
            {
                "has_plan": bool(plan),
                "court_day": str(plan.get("court_day") or "")[:10] or None,
                "version": _int(plan.get("version")),
                "updated_at": stamp(plan.get("updated_at")),
                "gear": gear_asof(plan, cutoff) if plan else None,
                "portfolio_line": scrub_text(plan.get("portfolio_line"), 400),
                "n_holding_scripts": len(_list(plan.get("holdings_scripts"))),
                "ice_lock": (
                    {
                        "released": bool(ice.get("released")),
                        "at": when(ice.get("at"), day) if ice.get("at") else None,
                        "path": ice.get("path"),
                    }
                    if ice
                    else None
                ),
            }
            if plan_raw is not None
            else None
        ),
        "quick_gate": (
            {
                "hit": bool(env.get("quick_gate_hit")) and (qg_at is None or qg_at <= cutoff),
                "at": when(qg_at, day) if qg_at is not None and qg_at <= cutoff else None,
                "loss_n": _int(env.get("last_loss_n")),
            }
            if env is not None
            else None
        ),
        # 🔴 2026-11-16 R1 · 市场亏钱闸今天的经过(开盘锁有没有 · 几点放 · 盘中锁了几次各几点锁几点放 · 截点锁着没有)
        "loss_gate": gate,
        "surface": groups,
        "timeline": timeline,
        "opportunity": opportunity,
        "directives": dirs,
        "arrivals": arrs,
        "wakes": wakes,
        "passes_other": passes_other if passes is not None else None,
        "rejections": rejs,
        "gate_rejections": gate_rejs,
        "counts": counts,
    }


# ════════════════════════════════════ 新系统几块(派工单 F2-1 · 2026-11-27)════════════════════════════════════

#: 截点时的打法表当前版(as-of · 截点后又改的版不算 · `playbook.current` 没有截点 ⇒ 只读 SQL)
_SQL_PB_ASOF = """/* eg:pb_asof */
SELECT plan_date, version, kind, written_by, written_at, body, changed_rows, rows_same_as_prev, no_night_version,
       still_holds_reading, note
  FROM playbook_versions WHERE plan_date = %(d)s ORDER BY version
"""
#: 当天每一次改写(状态 · 归属 · 角色 · 截点前 · 当天 00:00 起 = 盘中两场的改写;夜里研判场的不在这里)
_SQL_RULINGS = """/* eg:rulings */
SELECT 'state' AS kind, r.id, r.object_key, NULL::text AS code, r.state AS new_value, r.machine_state AS machine_value,
       r.ruled_by AS who, r.ruled_at AS at, r.evidence, r.falsifier, r.invalidated_at, r.invalid_reason
  FROM line_state_ruling r WHERE r.ruled_at >= %(lo)s AND r.ruled_at <= %(cut)s
UNION ALL
SELECT 'home', r.id, COALESCE(r.cluster_key, CASE WHEN r.is_none THEN 'none' END), r.code,
       COALESCE(r.cluster_key, CASE WHEN r.is_none THEN 'none' END), r.prev_cluster_key, r.source_task, r.created_at,
       COALESCE(r.readings, r.evidence), r.falsifier, r.invalidated_at, r.invalid_reason
  FROM stock_line_ruling r WHERE r.created_at >= %(lo)s AND r.created_at <= %(cut)s
UNION ALL
SELECT 'role', r.id, r.object_key, r.code, r.role, r.machine_role, r.ruled_by, r.ruled_at, r.evidence, r.falsifier,
       r.invalidated_at, r.invalid_reason
  FROM object_role_ruling r WHERE r.ruled_at >= %(lo)s AND r.ruled_at <= %(cut)s
ORDER BY at
"""
#: 持有期读数:每仓截点前最后一拍(包 C `holding_readings_tick`)
_SQL_HOLD_READINGS = """/* eg:hold_readings */
SELECT DISTINCT ON (code) code, tick_ts, line_key, role, pct_change, peer_basis, peer_n, peer_median_pct, rel_peer_pct,
       line_member_pct_median, line_rising, rel_index_pct, above_vwap_share, drawdown_from_high_pct, big_order_dir,
       weak_vs_peer, underperform_streak
  FROM holding_readings_tick WHERE trade_date = %(d)s AND tick_ts <= %(cut)s ORDER BY code, tick_ts DESC
"""
#: 次日预期表三支今天判到哪(包 C `holding_expect_settlement` · for_date = 今天 · 截点前那几次结算)
_SQL_EXPECT_SETTLE = """/* eg:expect_settle */
SELECT code, check_point, branch, source, if_text, verdict, detail, settled_at
  FROM holding_expect_settlement WHERE for_date = %(d)s AND settled_at <= %(cut)s ORDER BY code, settled_at, branch
"""


def playbook_asof(rows: Sequence[Mapping[str, Any]], cutoff: datetime) -> dict[str, Any]:
    """截点时的打法表(纯函数 · `playbook.snapshot_block` 同形状 · 截点后的版只记条数)⇒ {has_playbook, …字段平铺, version,
    kind, written_by, written_at, no_night_version, rows_same_as_prev, revisions[截点前], later_n} · 截点前一版都没有 ⇒
    `has_playbook=False` + `missing`."""
    from src.db.playbook import PLAYBOOK_FIELDS

    before = [r for r in rows if (t := parse_ts(r.get("written_at"))) is not None and t <= cutoff]
    later = len(rows) - len(before)
    revs = [
        {
            "version": r.get("version"),
            "kind": r.get("kind"),
            "written_by": r.get("written_by"),
            "written_at": r.get("written_at"),
            "changed_rows": list(r.get("changed_rows") or []),
            "note": r.get("note"),
            "still_holds_reading": r.get("still_holds_reading"),
        }
        for r in before
    ]
    if not before:
        return {
            "has_playbook": False,
            "missing": (
                "今天截点前没有打法表(夜链没写 · 执行官也还没写简版)"
                + (f" · 截点后才写了 {later} 版" if later else "")
            ),
            "revisions": [],
            "rows_same_as_prev": [],
            "later_n": later,
        }
    cur = before[-1]
    body = _dict(cur.get("body"))
    return {
        **{f: body.get(f) for f in PLAYBOOK_FIELDS},
        "has_playbook": True,
        "version": _int(cur.get("version")),
        "kind": cur.get("kind"),
        "written_by": cur.get("written_by"),
        "written_at": cur.get("written_at"),
        "no_night_version": bool(cur.get("no_night_version")),
        "rows_same_as_prev": list(cur.get("rows_same_as_prev") or []),
        "revisions": revs,
        "later_n": later,
    }


def path_hits(
    conn: Any, day: date, body: Mapping[str, Any], cutoff: datetime
) -> list[dict[str, Any]]:
    """路径预案每一支此刻成没成立(截点前任一拍成立 = 确认)⇒ [{idx, name, result, tick, value, why}] · 判法与面板同一个函数
    `desk_panel.load.path_hits`(包 D `playbook.eval_cond`)· 这里只把那一拍印成时刻."""
    from src.desk_panel.load import path_hits as _ph

    out = _ph(conn, day, body, cutoff)
    for r in out:
        if r.get("tick") is not None:
            r["tick"] = stamp(r.get("tick"))
    return out


def _after(at: Any, cutoff: datetime) -> bool:
    t = parse_ts(at)
    return t is not None and t > cutoff


def ruling_buys_after(
    rulings: Sequence[Mapping[str, Any]], dirs: Sequence[Mapping[str, Any]], *, minutes: int = 30
) -> list[dict[str, Any]]:
    """每一次改写之后 `minutes` 分钟内,同对象(五行第 ① 行对象键 = 改写对象)或同票(归属 / 角色改写)上有没有买入指令(纯函数)."""
    buys = [d for d in dirs if d.get("side") == "buy" and not d.get("superseded")]
    out: list[dict[str, Any]] = []
    for r in rulings:
        at = parse_ts(r.get("at"))
        hit: list[str] = []
        if at is not None:
            for d in buys:
                t = parse_ts(d.get("at_sort"))
                if t is None or not (at <= t <= at + timedelta(minutes=minutes)):
                    continue
                same_obj = r.get("object_key") and d.get("line_key") == r.get("object_key")
                same_code = r.get("code") and str(d.get("code")) == str(r.get("code"))
                if same_obj or same_code:
                    hit.append(
                        f"{d.get('at')} {d.get('action_label') or '买入'} {d.get('code')}"
                        + (" · 指令账标了改判后 30 分钟内买入" if d.get("rejudged") else "")
                    )
        out.append({**dict(r), "buys_after": hit})
    return out


def newsys_reads(
    conn: Any,
    notes: list[str],
    *,
    day: date,
    slot: str,
    cutoff: datetime,
    hold_codes: Sequence[str],
    desk: Mapping[str, Any],
) -> dict[str, Any]:
    """新系统几块的取数(派工单 F2-1 · 键见模块头「新系统几块」表 · 每段一层 SAVEPOINT · 读挂 ⇒ 那一段 None + `errors[段]`).

    只调上游包给的读口;截点 as-of(截点之后的版 / 答 / 条件变化只记条数或另标「截点后」)。"""
    from src.feishu import night_base_map as nbm

    errs: dict[str, str] = {}
    out: dict[str, Any] = {"errors": errs}

    def g(key: str, what: str, fn: Callable[[], Any]) -> Any:
        return _guarded_err(conn, notes, errs, key, what, fn)

    lo = datetime.combine(day, time(0, 0), tzinfo=_CN_TZ)
    hm = cutoff.astimezone(_CN_TZ).strftime("%H:%M")

    # 今天的打法表(截点时当前版 · 各版 · 改了哪几行 · 复核「还成立」· 路径预案此刻命中哪一支)
    pbr = g("playbook", "打法表各版", lambda: _q(conn, _SQL_PB_ASOF, {"d": day}))
    out["playbook"] = None if pbr is None else playbook_asof(pbr, cutoff)
    revs = g("playbook", "打法表改前 → 改后", lambda: nbm.playbook_revisions(conn, day))
    out["pb_diffs"] = (
        None if revs is None else [r for r in revs if not _after(r.get("written_at"), cutoff)]
    )
    pb = out["playbook"] or {}
    out["path_hits"] = (
        g("path_hits", "路径预案此刻命中", lambda: path_hits(conn, day, pb, cutoff))
        if pb.get("has_playbook")
        else []
    )

    # 主动出手时点(该答 = 本场到点的时点 · 答了 = 截点前有答法)
    from src.db import desk_initiative as di

    ans = g("initiative", "主动出手答法", lambda: di.answers_of(conn, day))
    due = [p for p in di.INITIATIVE_POINTS if di.POINT_SESSION.get(p) == slot and p <= hm]
    if ans is None:
        out["initiative"] = None
    else:
        mine = [
            a for a in ans if a.get("session") == slot and not _after(a.get("answered_at"), cutoff)
        ]
        done = {str(a.get("point")) for a in mine}
        out["initiative"] = {
            "due": due,
            "answered": [p for p in due if p in done],
            "missing": [p for p in due if p not in done],
            "answers": sorted(mine, key=lambda a: str(a.get("point"))),
            "other_session": [a for a in ans if a.get("session") != slot],
            "all_points": list(di.INITIATIVE_POINTS),
        }

    from src.db import catalyst_disposals as cd
    from src.db import desk_conditions as dcond
    from src.db import fact_disputes as fdis
    from src.db import user_hints as yh

    conds = g("conditions", "登记条件", lambda: dcond.of_day(conn, day))
    out["conditions"] = (
        None
        if conds is None
        else [
            {**c, "met_after_cutoff": _after(c.get("met_at"), cutoff)}
            for c in conds
            if not _after(c.get("created_at"), cutoff)
        ]
    )
    hints = g("hints", "用户提示", lambda: yh.active_targets(conn, day))
    out["hints"] = (
        None if hints is None else [h for h in hints if not _after(h.get("recorded_at"), cutoff)]
    )
    disp = g("disputes", "这个数取错了", lambda: fdis.of_day(conn, day))
    out["disputes"] = (
        None if disp is None else [x for x in disp if not _after(x.get("created_at"), cutoff)]
    )
    dsp = g("polarity", "落对象 · 正负面改判", lambda: cd.of_day(conn, day))
    if dsp is None:
        out["polarity"] = None
    else:
        pol: list[dict[str, Any]] = []
        for x in dsp:
            for e in _list(x.get("polarity_log")):
                if isinstance(e, Mapping) and not _after(e.get("at"), cutoff):
                    pol.append(
                        {
                            "disposal_id": x.get("disposal_id"),
                            "fact_ref": x.get("fact_ref"),
                            "title": x.get("title"),
                            "codes": x.get("codes"),
                            "target": x.get("target"),
                            **dict(e),
                        }
                    )
        out["polarity"] = pol
        out["catalysts"] = dsp

    # 恐慌格 · 恐慌半仓
    def _pg() -> dict[str, Any]:
        from src.fetch.panic_grid_intraday import panic_grid_today

        ok, row = panic_grid_today(conn, day, cutoff)
        return {"ok": bool(ok), "row": row}

    out["panic_grid"] = g("panic_grid", "恐慌格事实行", _pg)
    out["panic_half"] = g("panic_half", "恐慌半仓", lambda: nbm.panic_positions(conn, day))

    # 两张榜 · 状态两栏 · 簇核心池 · 跷跷板(截点那一拍)
    boards = g("boards", "两张榜", lambda: nbm.boards_view(conn, cutoff))
    out["boards"] = boards

    def _hold_objects() -> dict[str, dict[str, Any]]:
        from src.db.desk_floors import object_keys_of

        res: dict[str, dict[str, Any]] = {}
        for c in hold_codes:
            with conn.transaction():
                res[str(c)] = dict(object_keys_of(conn, str(c), cutoff) or {})
        return res

    hobj = g("hold_objects", "持仓所在对象", _hold_objects)
    out["hold_objects"] = hobj
    keys: set[str] = set()
    for b in ("strength", "capacity"):
        for r in [
            *((boards or {}).get(b, {}).get("rows") or []),
            *((boards or {}).get(b, {}).get("blocked") or []),
        ]:
            if r.get("object_key"):
                keys.add(str(r["object_key"]))
    for o in (hobj or {}).values():
        for k in (o.get("reason"), o.get("cluster"), *(o.get("boards") or [])):
            if k:
                keys.add(str(k))
    out["states"] = g("states", "对象状态两栏", lambda: nbm.object_state_pairs(conn, keys, cutoff))
    out["clusters"] = g("clusters", "簇与核心池", lambda: nbm.cluster_view(conn, day, cutoff))

    def _seesaw() -> list[dict[str, Any]]:
        from src.fetch.seesaw_pairs import live_spread

        return live_spread(conn, cutoff)

    out["seesaw"] = g("seesaw", "跷跷板对", _seesaw)

    # 改写记录(状态 · 归属 · 角色)· 之后 30 分钟内同对象上的买入
    rl = g("rulings", "当天改写", lambda: _q(conn, _SQL_RULINGS, {"lo": lo, "cut": cutoff}))
    out["rulings"] = None if rl is None else ruling_buys_after(rl, desk.get("directives") or [])

    # 持仓:两种止损 · 复核点 · 生效日 · 次日预期表 · 持有期读数 · 三支此刻判到哪
    hc = list(hold_codes)
    out["exits"] = (
        g(
            "exits",
            "两种止损 · 复核点",
            lambda: nbm.holding_exits(conn, hc, today=day, expect_day=day),
        )
        if hc
        else {}
    )
    hr = g(
        "hold_readings",
        "持有期读数",
        lambda: _q(conn, _SQL_HOLD_READINGS, {"d": day, "cut": cutoff}),
    )
    out["hold_readings"] = None if hr is None else {str(r["code"]): r for r in hr}
    es = g(
        "expect_settle",
        "次日预期表结算",
        lambda: _q(conn, _SQL_EXPECT_SETTLE, {"d": day, "cut": cutoff}),
    )
    if es is None:
        out["expect_settle"] = None
    else:
        by: dict[str, list[dict[str, Any]]] = {}
        for r in es:
            by.setdefault(str(r["code"]), []).append(dict(r))
        out["expect_settle"] = by

    # 必答台账(本场)· 收盘拍交下一场 · 定时一页
    def _ledger() -> list[dict[str, Any]]:
        from src.fetch.attention_budget import wake_ledger

        return wake_ledger(conn, day, cutoff, session=slot)

    out["ledger"] = g("ledger", "必答台账", _ledger)

    def _handover() -> list[dict[str, Any]]:
        from src.fetch.attention_budget import handover_of

        return [r for r in handover_of(conn, day, slot) if not _after(r.get("pushed_at"), cutoff)]

    out["handover"] = g("handover", "收盘拍 · 交下一场", _handover)

    def _digests() -> list[dict[str, Any]]:
        from src.fetch.digest_page import pages_of

        return [x for x in pages_of(conn, day) if not _after(x.get("created_at"), cutoff)]

    out["digests"] = g("digests", "定时一页", _digests)

    # 机会账七类(包 E2 第一段 ①②③ · ④~⑦ 记 not_built_yet + 等谁)
    def _opp() -> Any:
        from src.fetch.close_page_ledger import ledger_summary

        return ledger_summary(conn, day)

    out["opp_classes"] = g("opp_classes", "机会账七类", _opp)

    # 尾盘窗清单(包 B2 第二段:持仓 + 当天提名没给买点的票 · `line_pulse.nominated_without_buypoint`)
    def _tail() -> list[dict[str, Any]]:
        from src.fetch.line_pulse import nominated_without_buypoint

        return nominated_without_buypoint(conn, day, cutoff, list(hold_codes))

    out["tail_list"] = g("tail_list", "尾盘窗清单", _tail)

    # 记分卡 ① ② ④ · 滚动门槛并排 · 标签尺 · 打法表行级(包 E2 第二段 `scorecards_cards.card_lines` · 18:05 那一版 · 截到今天之前)
    def _cards() -> list[str]:
        from src.fetch.scorecards_cards import card_lines

        return card_lines(conn, day)

    out["score_cards"] = g("score_cards", "记分卡五张", _cards)
    names_more: set[str] = set()
    for o in (out.get("clusters") or {}).get("clusters") or []:
        names_more.update(str(p.get("code")) for p in o.get("pool") or [])
    out["names"] = (
        g("names", "股票名(新系统几块)", lambda: nbm.names_of(conn, names_more)) or {}
        if names_more
        else {}
    )
    return out


# rule:env.loss_gate
def loss_gate_story(
    env: Mapping[str, Any] | None, plan_ice_lock: Any, *, cutoff: datetime, day: date
) -> dict[str, Any] | None:
    """收盘页「市场亏钱闸」一格:今天这把闸的经过(纯函数 · 2026-11-16 R1 · 截点 `cutoff` 之后的事不算).

    读口与快核同一处(`env_gear_store.open_lock_release` / `quick_gate_releases`)⇒ 没有作战计划的日子开盘锁的放行照读得到:
    - `open` = None(服务这天的机器锚缺 · 读不准)/ {had · released_at(HH:MM · 截点前没放 = None)· how(人话)}
    - `intraday` = 盘中锁每一次 [{locked, released(None = 截点时还锁着)}](放行记录里有 `locked_at` 的各一次 + 现在锁着的那一次)
    - `locked` = 截点时这把闸锁着没有(开盘锁没放 ∨ 有一次盘中锁没放)
    `env` 是 None(盘中读数这一段取数挂了)⇒ None。
    """
    if env is None:
        return None
    from src.db.env_gear_store import open_lock_release, quick_gate_releases, release_how

    st = dict(env)
    oc = env.get("open_close")
    rec = open_lock_release(plan_ice_lock, st)
    rel_at = parse_ts((rec or {}).get("at"))
    released = rec is not None and (rel_at is None or rel_at <= cutoff)
    open_ = (
        None
        if oc is None
        else {
            "had": bool(oc),
            "released_at": (when(rel_at, day) or "?") if (oc and released) else None,
            "how": release_how(rec) if (oc and released) else None,
        }
    )
    events: list[dict[str, Any]] = []
    for r in quick_gate_releases(st):
        la, ra = parse_ts(r.get("locked_at")), parse_ts(r.get("at"))
        if la is None or la > cutoff:
            continue
        events.append(
            {"locked": when(la, day), "released": when(ra, day) if ra and ra <= cutoff else None}
        )
    qa = parse_ts(env.get("quick_gate_at"))
    if env.get("quick_gate_hit") and qa is not None and qa <= cutoff:
        events.append({"locked": when(qa, day), "released": None})
    locked = bool(open_ and open_["had"] and open_["released_at"] is None) or any(
        e["released"] is None for e in events
    )
    return {
        "open": open_,
        "intraday": events,
        "locked": locked,
        "loss_n": _int(env.get("last_loss_n")),
    }


def desk_counts(
    dirs: Sequence[Mapping[str, Any]] | None,
    arrs: Sequence[Mapping[str, Any]] | None,
    rejs: Sequence[Mapping[str, Any]] | None,
    wakes: Sequence[Mapping[str, Any]] | None,
    *,
    fill_era: bool,
) -> dict[str, Any]:
    """A 块计数(一场 · 截点前)· 读挂的段 ⇒ 那几格 None(印「—」不印 0)· 成交状态在直接成交期之前没有 ⇒ `fill_known=False`."""
    out: dict[str, Any] = {"fill_era": fill_era}
    if dirs is not None:
        # 🔴 2026-11-12 主会话定口径:计数走 `dash_cards.directive_counts`(作战台网页数据层 / 手机卡同一个函数)——
        #    机器代卖单列一格,不计入成交也不计入「发」;撤回、被改挂取代各一格,也不进「发」
        from src.feishu.dash_cards import directive_bucket, directive_counts

        n = directive_counts(dirs)
        sent = [d for d in dirs if directive_bucket(d) == "sent"]
        live = [d for d in dirs if not d.get("superseded")]
        out.update(
            directives=n["sent"],
            buy=sum(1 for d in sent if d.get("side") == "buy" and not d.get("is_t")),
            sell=sum(1 for d in sent if d.get("side") != "buy" and not d.get("is_t")),
            t=sum(1 for d in sent if d.get("is_t")),
            superseded=n["superseded"],
            fill_known=fill_era or any(d.get("fill_tracked") for d in live),
            withdrawn=n["withdrawn"],
            user_insist=n["user_insist"],
            auto_sell=n["auto_sell"],
            reported=sum(1 for d in sent if d.get("reported_fills")),
        )
        for fs in ("filled", "resting", "expired_unfilled", "voided"):
            out[fs] = n[fs]
    if arrs is not None:
        out["arrivals"] = len(arrs)
        for k in ("buy", "sell", "watch", "abandon", "hold", "timeout", "pending"):
            out[f"arr_{k}"] = sum(1 for a in arrs if a.get("kind") == k)
        out["arr_auto_sell"] = sum(1 for a in arrs if a.get("auto_sell"))
        # 2026-11-16 R3②:到期(含看窗到期)之后答过 / 一直没答分开数
        out["arr_expired"] = sum(1 for a in arrs if a.get("expired"))
        out["arr_expired_answered"] = sum(
            1 for a in arrs if a.get("expired") and a.get("answered_after")
        )
        out["arr_expired_open"] = out["arr_expired"] - out["arr_expired_answered"]
    if rejs is not None:
        out["rejections"] = len(rejs)
        tally: dict[str, int] = {}
        for r in rejs:
            for f in r.get("floors") or []:
                tally[f["label"]] = tally.get(f["label"], 0) + 1
        out["reject_floors"] = sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))
    if wakes is not None:
        out["wakes"] = len(wakes)
        for k in ("pass", "acted", "none", "info"):
            out[f"wake_{k}"] = sum(1 for w in wakes if w.get("answer_kind") == k)
    return out


__all__ = [
    "directive_newsys",
    "newsys_reads",
    "path_hits",
    "playbook_asof",
    "ruling_buys_after",
    "wake_case",
    "ARMER_LEG_LABELS",
    "EVENT_ZH",
    "FILL_ERA_DAY",
    "REASON_ZH",
    "SLOT_LABEL",
    "SLOT_TASK",
    "UNRULED_SELL_TASK",
    "WAKE_EVENT_ZH",
    "arrival_view",
    "attribute_slot_rows",
    "basis_reading_lines",
    "build_endgame_dashboard",
    "day_pnl_by_code",
    "day_pnl_total",
    "desk_codes",
    "desk_counts",
    "directive_view",
    "event_reading",
    "event_ref_of",
    "event_type_label",
    "fill_asof",
    "fill_side",
    "gear_asof",
    "half_window",
    "inline_leg_check",
    "key_day",
    "ledger_leg_state",
    "leg_display_label",
    "leg_kind",
    "phase_basis_of",
    "plan_status_asof",
    "reason_class_of",
    "reason_label",
    "row_slot",
    "scrub_text",
    "slot_cutoff",
    "slot_of",
    "wake_answer",
    "wake_answer_need",
    "wake_family",
    "wake_kind",
]
