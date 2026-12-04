"""线事件(重大修复 W2b · DEC-338 · 2026-11-23 · 0-LLM)· 线起 / 成形 / 扩散 / 分歧 / 退 / 线状态变,机器先看见、执行官再判.

## 为什么改

原来叫醒执行官的线事件一大半来自夜里的名单(DEC-338 已退役):授权线(作战计划 `lines[]`)的「确认」事件、门槛读梯队转正条件、
已退役的授权线的昨夜种子。夜里没点名的线盘面再强也只当「盘中新线」,11-17 半导体 / 算力几条线走出来他没被叫。
这次夜里不再出名单 ⇒ 线事件只看盘面:**线的集合与每条线几家封、几家炸一律读 `line_tick_5min`**
(W2a 写 · 一个事实一个出处 · 本模块不再从涨停池快照自己数),板块的早期读数读 S0 板块强度榜
(`intraday_analysis(task_id='s0_readings_5min')` · `market.board_strength_top`)。

## 六种事件(W0-SPEC §5 行为表四 · 触发条件逐字照表)

| 事件 | 触发(机器) | 要不要答 | 再叫 |
|---|---|---|---|
| `line_rise` 线起 | S0 板块强度榜(概念 / 行业各自的成分等权强度榜)某板块连续两拍排进前 `RISE_BOARD_TOP_N` 且这一拍成员上涨占比 ≥ `RISE_UP_SHARE_MIN`(键 `board:<板块名>`);或同一原因词 `RISE_REASON_MIN_SEALED` 家封板(`line_tick_5min` 的 `reason:` 线 · `n_sealed`) | 可不答 | 离开(掉出条件)且距上次 ≥15 分钟再成立可再叫(`minute_watch.rearm_step`) |
| `line_formed` 线成形 | 封板家数两拍(相隔 ≥ `minute_watch.SNAP_PAIR_MIN_GAP_SEC` 秒)都达到线规模门槛(`line_scale.need` · 老线按近 5 日峰值 × 0.3 × 此刻累积系数;峰值算不出的新线兜底 `LINE_CONFIRM_UP_DEFAULT` 家) | **必答** | 同上 |
| `line_spread` 扩散 | 近 15 分钟新增封板 ≥ `PULSE_SURGE_MIN_NEW_UP`(`line_tick_5min.n_new_sealed_15m`) | **必答** | 同上 |
| `line_diverge` 分歧 | 近 15 分钟新炸(本拍炸板家数 − 15 分钟前那一拍)≥ `PULSE_DIVERGE_MIN_NEW_Z` 且多于新封 | **必答** | 状态变一次叫一次 |
| `line_fade` 退 | 封板家数较今日峰值少 ≥ `PULSE_EBB_MIN_LOST` | **必答** | 状态变一次叫一次 |
| `line_state_change` 线状态变 | `line_tick_5min.line_state` 在 ok / 待分流 / 派发确认 之间变了(判法 = W2a 照 `line_state.py` 原样)· 变成待分流 / 派发确认的那条同时带 `floor_state=true`(状态读数 · 不是拦:待分流 = 必答读数〔第 ① 行多答一条〕· 派发确认 = 题材簇 / 原因词线默认拦可改判 · 板块必答读数 · 12-03 B-14)· 这条线上有持仓 ⇒ 每只持仓另出 `holding_line_state` | 必读 | 状态变一次叫一次 |

🔴 **数不出不当 0**:`line_tick_5min` 那一拍某格是 `NULL`(涨停池快照缺 / 过期 ⇒ `not_collected`)⇒ 这一拍对用到它的事件
「判不了」:不出事件、不算「离开」、也不当 0 家去出 `line_fade`。
线 ETF 脉冲(`etf_amount_ratio_5m ≥ broad_pulse.LINE_ETF_SURGE_RATIO`)不单独叫醒,只在同一拍这条线另有
`line_formed` / `line_spread` / `line_state_change` 时随那条事件带出(`etf_pulse=true` · W0-SPEC §5 表下第二条)。

## 纯函数与作业层

- `build_line_events(conn, trade_date, as_of) -> dict`:截至 `as_of` 的纯函数(只读时间戳 ≤ as_of 的行 · 不读墙钟 ·
  不调行情口 · 不自己取连接)—— 从当天第一拍起按拍重放状态机,返回到 `as_of` 为止出过的全部事件(`wake_events`)与此刻各线
  (`lines`)· 登进回放 `w2b.line_events`。
- `run_line_pulse(now)`:作业层 —— 调构建函数,把还没落过的事件(同一条线 · 同一事件 · 同一拍只落一次)写进
  `intraday_analysis(task_id='line_pulse', category='anomaly')`,再写一行与旧形状同形的摘要行(面板与网页在读 · 展示包切到新表前照写)。

## 只印不武装

不武装腿、不下单、不推飞书卡、不产判断(红线 8);事件是「机械条件已满足」的提示,买不买、买谁归执行官。

⚠️ DEC-338(重大修复)· 事件只叫醒、只带读数 · 对象是线和持仓,不是夜里的名单
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import as_cn, injected_clock, now_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "line_pulse"
#: 旧行的 event_type(10-16 ~ 11-23 · surge / diverge / fade / confirm 四态都住这一个类型里 · 读旧行照认)
EVENT_TYPE = "line_pulse"

#: 15 分钟窗(线 15 分钟流量读数 · 「近 15 分钟新增封板」与「新炸」同一个窗)
PULSE_WINDOW_MIN = 15
#: 扩散:近 15 分钟新封至少几家(1 家是个股行为,2 家起才是线在动 · 逻辑初值 · 沿用)
PULSE_SURGE_MIN_NEW_UP = 2
#: 分歧:近 15 分钟新炸至少几家(且多于新封 · 沿用)
PULSE_DIVERGE_MIN_NEW_Z = 2
#: 退:封板家数较今日峰值至少少几家(沿用 · 原「新炸 + 回落」同一个数)
PULSE_EBB_MIN_LOST = 2
#: 盘中新线须当前封板至少几家(只服务下面留给后面的包删的 `merge_lines`)
PULSE_NEW_LINE_MIN_UP = 3
#: 必答事件推出后多少分钟内既无买入指令也无放过 ⇒ 机器记 unexplained(W20 · 沿用)
PASS_EXPLAIN_MIN = 10
#: 🔴 12-03 B-11(M086):一条事件「推出」的时刻 = 事件行**写完**那一刻(`intraday_analysis.written_at` · 迁移 0356 · clock_timestamp)·
#:   不是作业开跑那一刻(`created_at` · 10:03:00 开跑的那一拍可能 10:03:40 才写完);迁移前的旧行没有 written_at ⇒ 退 created_at
#:   (北京墙钟 · 不带时区的列按北京读)。机器记未解释 · 必答台账 · 交下一场都按它计时。
WRITTEN_AT_SQL = "COALESCE(written_at, created_at AT TIME ZONE 'Asia/Shanghai')"
#: 一行放过账算不算回答了这条必答(`answered_at` · 执行官放过两处同一句):事件号对上 ∨(不是批量放过 ∧(线键对上 ∨ 票对上))——
#:   🔴 评审 events M1(12-04):批量放过的行(`batch_ref` 非空)只答到它列在 items 里的事件,不顺带把同线别的必答也算答了
_PASS_ANSWERS_SQL = (
    "((%(ref)s::text IS NOT NULL AND event_ref = %(ref)s) "
    "OR (batch_ref IS NULL AND ((%(lk)s::text IS NOT NULL AND line_key = %(lk)s) OR codes && %(c)s::text[])))"
)
#: 放过账核的回看跨度(分钟 · 覆盖 job 偶尔漏一两拍)
PASS_CHECK_SPAN_MIN = 30
#: 线脉搏自己的运行窗(北京 · 按分钟比 · 右端含)。作业跑在 :x3:30(等读数作业 :x0 / :x5 那一拍落库),
#: 所以每个时段最后一拍落在收盘后几分钟:11:30 那拍 ⇒ 11:33:30 · 14:55 那拍 ⇒ 14:58:30。
#: 不借分钟盯盘的 `minute_watch.RUN_WINDOWS`(09:31–11:30 / 13:00–14:57):借它时这两拍被跳过 ⇒
#: 11:30 与 14:55 两拍线表不出线事件、14:58:30 不核尾盘未答(集成评审 N5)。午休(11:34 起)与收盘后不跑。
RUN_WINDOWS: tuple[tuple[time, time], ...] = (
    (time(9, 31), time(11, 33)),
    (time(13, 0), time(14, 58)),
)
#: 事件附带的线内前排最多几只
RANK_MAX = 12
#: 峰值算不出的线(没有页史的新线)线成形门槛兜底几家(沿用 DEC-303 S3 初值 6 · 判据五件已登 `constant_registry`)
LINE_CONFIRM_UP_DEFAULT = 6
#: 摘要行每条线带的前排只数
SUMMARY_FRONT_N = 10

# ══ 行为表四新出现的阈值(判据五件登 `scripts/seed_constant_registry.py` · 直接上线 · 不先观察)══
#: 线起:板块强度榜前几名(概念榜 / 行业榜各自排)· ③ 初值 = W0-SPEC §5「板块分钟强度榜前 5」原文(主会话定 · 不是算出来的)
RISE_BOARD_TOP_N = 5
#: 线起:这一拍板块成分上涨占比至少多少(S0 `up_share` · 0~1)· ③ 初值 = W0-SPEC §5「上涨占比 ≥70%」原文
RISE_UP_SHARE_MIN = 0.70
#: 线起:同一原因词几家封板(`line_tick_5min.n_sealed` · `reason:` 线)· ③ 初值 = W0-SPEC §5「同一原因词 2 家封板」原文
RISE_REASON_MIN_SEALED = 2

EV_RISE = "line_rise"
EV_FORMED = "line_formed"
EV_SPREAD = "line_spread"
EV_DIVERGE = "line_diverge"
EV_FADE = "line_fade"
EV_STATE = "line_state_change"
EV_HOLDING_STATE = "holding_line_state"
LINE_EVENTS: tuple[str, ...] = (EV_RISE, EV_FORMED, EV_SPREAD, EV_DIVERGE, EV_FADE, EV_STATE)
EVENT_CN: dict[str, str] = {
    EV_RISE: "线起",
    EV_FORMED: "线成形",
    EV_SPREAD: "线扩散",
    EV_DIVERGE: "线分歧",
    EV_FADE: "线退",
    EV_STATE: "线状态变",
    EV_HOLDING_STATE: "持仓所在线状态变",
    "state_rejudge": "裁过的状态遇新硬事实 · 重判",
    "line_state_initial": "机器初判派发确认 · 先裁状态",
    "review_point": "夜里写的条件成立 · 重判",
    "seesaw_flip": "跷跷板大翻转",
    "trend_pullback": "趋势回踩",
    "contra_stop_fall": "逆向候选止跌",
    "holding_basket_weak": "持仓篮子 / 票转弱",
}
#: 线状态的人话(`line_tick_5min.line_state` · W0-SPEC §1.4)
LINE_STATE_CN: dict[str, str] = {
    "ok": "正常",
    "pending_split": "待分流",
    "distribute_confirmed": "派发确认",
    "unknown": "判不出",
}
_KNOWN_STATES = frozenset({"ok", "pending_split", "distribute_confirmed"})
#: 变成这两态 ⇒ 事件带 `floor_state=true`(状态读数 · M146 订正):待分流只要多答读数、不拦(五行第 ① 行 ≥2 条);
#:   派发确认 = 题材簇 / 原因词线默认拦(可 record_line_ruling 改判)· 板块派发确认必答读数不拦(12-03 B-14 · `quick_check`)
FLOOR_STATES = frozenset({"pending_split", "distribute_confirmed"})

# ══ 叫醒面名单(包 B2 · 12-03 B-10 起必答只留五种 · 规则 `desk.capability_boundary` / `desk.pass_must_record` · 一处)══════════════════════════
#
# 五种答法:必答(买或放过二选一 · 10 分钟没答 ⇒ 机器记「未解释」)· 必读(读完记一行)· 可不答(值得动再动)·
# 进定时一页(不单独叫醒 · 汇进 `PAGE digest`)· 逐条必答(尾盘窗清单)。
# **必答只留五种**(全盘复盘 12-03 B-10 · 规则 `desk.pass_must_record`):① 持仓的事 ② 形态圈里点名对象龙头前排的买点
# (entry_fit 含这一类 · 先分候选不合格 / 今天装不下两桶)③ 明说盯与主动出手时点登记的条件成立 ④ 主动出手时点与恐慌仓补半
# ⑤ 恐慌格 · 事件账硬催化 · 研究点火 · 逆向候选止跌与跷跷板大翻转。其余强弱事件进定时一页;
# 做不了的买法(排板 · 首封 · 秒级回封)只进定时一页。事件名不在任何一张名单里 ⇒ 按必读处理并由事件流打告警行(不静默降级)。

ANSWER_MUST = "必答"
ANSWER_READ = "必读"
ANSWER_MAY = "可不答"
ANSWER_DIGEST = "进定时一页"
ANSWER_EACH = "逐条必答"
ANSWERS: tuple[str, ...] = (ANSWER_MUST, ANSWER_READ, ANSWER_MAY, ANSWER_DIGEST, ANSWER_EACH)

#: 范围标(事件行 `analysis_layer.wake.scope` · 写方按当下事实标 · 决定「条件必答」那几类升不升必答)
SCOPE_HOLDING = "holding"  # 对象是持仓所在的对象(线 / 簇 / 板块)
SCOPE_PLAYBOOK = "playbook"  # 对象是打法表三本账候选池点名的对象(包 D `playbook.pool_objects`)
SCOPE_POOL_BUYABLE = (
    "pool_buyable"  # 票在候选池或持仓所在簇的核心池 ∧ 此刻买得到没被硬拦(`buyable=true`)
)
SCOPE_FORM_OK = "form_ok"  # 研究观察腿到价 ∧ 当天买点形态成立
SCOPE_EVENT_BOOK = "event_book"  # 打法表事件账开着(或打法表读不到 · 不静默降级)
#: 🔴 12-03 B-3 ②:票在范围里、买得到,但**今天装不下**(只数上限已满 · 同一对象已 2 只 · 快核同一个判据)—— 照推必答,
#:   标「值得买 · 今天装不下」;答法只要一句「换不换仓」(放过账 `kind='no_room'`)· 一条答完,同一拍及之后到持仓变化前的
#:   「装不下」必答都算答了(`answered_at`)· 这个标不升也不降答法(升必答的仍是 `pool_buyable`)
SCOPE_NO_ROOM = "no_room"
#: 🔴 12-03 B-10:逆向账开着(打法表当前版 `books.contra.open` ≠ off · 打法表读不到 ⇒ 当开着 · 不静默降级)⇒
#:   ⑤ 逆向候选止跌(`contra_stop_fall`)与跷跷板大翻转(`seesaw_flip`)升必答;关着 ⇒ 进定时一页
SCOPE_CONTRA_BOOK = "contra_book"
SCOPES: frozenset[str] = frozenset(
    {
        SCOPE_HOLDING,
        SCOPE_PLAYBOOK,
        SCOPE_POOL_BUYABLE,
        SCOPE_FORM_OK,
        SCOPE_EVENT_BOOK,
        SCOPE_NO_ROOM,
        SCOPE_CONTRA_BOOK,
    }
)
#: 「今天装不下」那一条在事件行上的标(事件流照印)
NO_ROOM_LABEL = "值得买 · 今天装不下"
#: 「今天装不下」的答法(一句换不换仓 · 不逐条写放过)
NO_ROOM_ANSWER = (
    "答一句换不换仓:「换 · 卖 <持仓码> · 因为…」或「不换 · 因为…」"
    "(desk_act op=pass · event_ref=这条 · 一条答完同一拍及之后到持仓变化前的装不下都算答了)"
)

#: 🔴 12-03 B-10:必答只留五种(行为表 `BEHAVIOR-B.md` B-10 · 规则 `desk.pass_must_record` · M111)——
#:   ① 持仓的事 ② 形态圈里打法表当拍点名要做的对象的龙头与前排出现买点(且 `entry_fit` 含这一类 · 先过 B-3)
#:   ③ 自己登记的条件成立 ④ 固定时点 ⑤ 逆向与事件;其余全部进定时一页(照推不静默 · 红线 9)。
#:   `line_pulse.MUST_ANSWER_EVENTS` · `SCOPED_MUST_ANSWER` · `tactic_events.wake_scope` 同一口径;到价腿另走到价路由(不在事件行里)。
#: 无条件必答 · 10 分钟没答 ⇒ 机器记「未解释」
MUST_ANSWER_EVENTS: frozenset[str] = frozenset(
    {
        # ① 持仓的事(写方 `minute_watch` / `holding_readings` / 线脉搏 · 规则 `holding.underperform_peers` ·
        #   `holding.positive_events` · `holding.next_day_three_branches`)
        "holding_underperform",
        "holding_positive",
        "holding_expect_miss",
        EV_HOLDING_STATE,  # 持仓篮子 / 所属对象状态变
        # 12-03 B-9 持仓转弱(篮子派发确认 · 票转弱 · 事件账催化推翻 ⇒ 必答走或留)· 篮子进待分流只是提醒:写方
        #   `minute_watch._wake` 按这一条的理由把它写成必读(12-04 验收 D2)· 判据由 B-9 出
        "holding_basket_weak",
        # ③ 自己登记的条件成立(写方包 D `desk_conditions_watch` · 只有明说「盯」与主动出手时点 `wait` 才登记 · B-11)
        "condition_met",
        # ④ 固定时点(主动出手时点 · 有恐慌仓时次日补另一半)
        "initiative_point",
        "panic_topup",
        # ⑤ 逆向与事件:恐慌格(14:40 · 规则 `etf.beta_rebound`)
        "panic_grid",
        # 🪦 恐慌仓到期 `panic_exit_due`:B-9 改成第 3 个交易日 14:30 的复核点(`review_point` · 只对持仓)后退役 ⇒ 见 `RETIRED_EVENTS`
    }
)
#: 条件必答:{事件: (升必答的范围标, 不在范围时的答法)}(写方把当下成立的范围标写进 `wake.scope`)
SCOPED_MUST_ANSWER: dict[str, tuple[frozenset[str], str]] = {
    # ① 持仓的事里只对持仓所在对象的那几类(对别的对象 ⇒ 进定时一页 · B-10「非持仓对象进定时一页」)
    "review_point": (frozenset({SCOPE_HOLDING}), ANSWER_DIGEST),
    "state_rejudge": (frozenset({SCOPE_HOLDING}), ANSWER_DIGEST),
    "line_state_initial": (frozenset({SCOPE_HOLDING}), ANSWER_DIGEST),
    # ② 买点(写方 分钟盯盘 `minute_forms` · 回封窗 = 战术事件 · 范围 = 打法表当拍没关的那几本账点名对象的龙头与前排 ∧ entry_fit 含这一类 ∧ 合格且买得到 ·
    #   装不下的照升、另带 `no_room` 标 · B-3)· 范围外同形态只进定时一页
    "absorb_held": (
        frozenset({SCOPE_POOL_BUYABLE}),
        ANSWER_DIGEST,
    ),  # ① 分歧低吸 · ② 首板后回踩 · ⑥ 承接
    "trend_pullback": (frozenset({SCOPE_POOL_BUYABLE}), ANSWER_DIGEST),  # ⑩ 趋势回踩(B-5 新)
    "weak_to_strong": (frozenset({SCOPE_POOL_BUYABLE}), ANSWER_DIGEST),  # ③
    "breakout_start": (frozenset({SCOPE_POOL_BUYABLE}), ANSWER_DIGEST),  # ⑯ 突破后回踩 · ⑦ 半路
    "reseal_window": (frozenset({SCOPE_POOL_BUYABLE}), ANSWER_DIGEST),  # ⑤ 回封窗
    # ⑤ 逆向与事件(研究观察腿到价且形态成立 · 事件账开着的盘中硬催化 · 逆向账开着的逆向候选止跌 / 跷跷板大翻转)
    "research_ignition": (frozenset({SCOPE_FORM_OK}), ANSWER_MAY),
    "catalyst_hit": (frozenset({SCOPE_EVENT_BOOK}), ANSWER_READ),
    "contra_stop_fall": (
        frozenset({SCOPE_CONTRA_BOOK}),
        ANSWER_DIGEST,
    ),  # B-5 / B-9 新事件名 · 判据由那一组出
    "seesaw_flip": (frozenset({SCOPE_CONTRA_BOOK}), ANSWER_DIGEST),
}
#: 五种必答各自是哪几个事件(上面两份名单的同一份分组 · 与两份名单注释里的 ①~⑤ 同序 · 规则 `desk.pass_must_record`)——
#:   作战台终稿网页按它分栏(`dash_endgame_data.wake_case` 只读这里 · 不另写一份);用例钉:两份名单里的每个事件恰好归一种
MUST_ANSWER_CASES: dict[str, frozenset[str]] = {
    "holding": frozenset(
        {
            "holding_underperform",
            "holding_positive",
            "holding_expect_miss",
            EV_HOLDING_STATE,
            "holding_basket_weak",
            "review_point",
            "state_rejudge",
            "line_state_initial",
        }
    ),
    "buyable": frozenset(
        {"absorb_held", "trend_pullback", "weak_to_strong", "breakout_start", "reseal_window"}
    ),
    "condition": frozenset({"condition_met"}),
    "initiative": frozenset({"initiative_point", "panic_topup"}),
    "contra_event": frozenset(
        {"panic_grid", "research_ignition", "catalyst_hit", "contra_stop_fall", "seesaw_flip"}
    ),
}
#: 「必读」的事件(持仓 · 底线 · 线状态 · 定点表)—— 不记未解释,但不是「可不答」的线索
MUST_READ_EVENTS: frozenset[str] = frozenset(
    {
        EV_STATE,
        "holding_blowup",
        "holding_gap_fade",
        "holding_level",
        "holding_seal_weakening",
        "holding_auction_miss",
        "holding_sow_break",
        # 派工单 C 组 C1(#1355):当天买入的仓价破结构位(腿次一交易日才生效 · 只是读数)
        "holding_structure_broken",
        "directive_px",
        "auction_table",
        # 定时一页(`PAGE digest` · 写方 desk_jobs `desk_wake_points` · task_id='digest_page' 摘要行)
        "digest_page",
        # 宽基脉搏(没有 wake 块 · 事件流印 `BROAD_PULSE …`)
        "broad_pulse",
    }
)
#: 「可不答」(单条叫醒 · 值得动再动):对象起、炸板、成员回封、各类失败信号
MAY_SKIP_EVENTS: frozenset[str] = frozenset(
    {
        EV_RISE,
        "leader_blowup",
        "member_blowup",
        "member_reseal",
        "sow_break",
        "ignition_broken",
        "weak_to_strong_failed",
        "tail_sneak",
    }
)
#: 只进定时一页(不单独叫醒):做不了的买法(秒级回封 · 首封 · 排板)· 12-03 B-10:线成形 / 扩散 / 分歧 / 退(对象状态变了不是
#:   某只票到了买点 · 持仓所在对象的状态变另有 `holding_line_state`)· 回落守住(`no_new_low` · 只是读数 · 不再是任何必答)·
#:   尾盘确认(`tail_confirm` · 不是默认买法)
DIGEST_EVENTS: frozenset[str] = frozenset(
    {
        "leader_reseal",
        "leader_first_seal",
        EV_FORMED,
        EV_SPREAD,
        EV_DIVERGE,
        EV_FADE,
        "no_new_low",
        "tail_confirm",
    }
)
#: 退场的事件名(包 B2 · 派工单 B2-1.3):恐慌腿改白天尾盘由执行官下 ⇒ 夜里腿的到点叫醒与它的兜底都退
#:   🔴 12-03 B-9:恐慌仓到期 `panic_exit_due` 改成第 3 个交易日 14:30 的复核点(`review_point`)⇒ 叫醒退场(写方 `desk_jobs` 不再调)
RETIRED_EVENTS: frozenset[str] = frozenset({"panic_leg_due", "panic_exit_due"})

#: 每个事件名的写方(`intraday_analysis.task_id`)· 用例钉「必答名单里每一类的写方都在机器记未解释认的任务名单里」
EVENT_WRITERS: dict[str, str] = {
    **dict.fromkeys((EV_RISE, EV_FORMED, EV_SPREAD, EV_DIVERGE, EV_FADE, EV_STATE), TASK_ID),
    EV_HOLDING_STATE: TASK_ID,
    "review_point": TASK_ID,
    "state_rejudge": TASK_ID,
    "line_state_initial": TASK_ID,
    "seesaw_flip": TASK_ID,
    **dict.fromkeys(
        (
            "leader_first_seal",
            "leader_blowup",
            "leader_reseal",
            "member_blowup",
            "member_reseal",
            "ignition_broken",
            "weak_to_strong_failed",
            "reseal_window",
            "no_new_low",
            "tail_confirm",
            "tail_sneak",
            "sow_break",
            "holding_sow_break",
            "holding_auction_miss",
        ),
        "tactic_events",
    ),
    **dict.fromkeys(
        (
            "holding_blowup",
            "holding_gap_fade",
            "holding_level",
            "holding_seal_weakening",
            "holding_structure_broken",
            "holding_underperform",
            "holding_positive",
            "holding_expect_miss",
            "directive_px",
            # 🔴 12-03 B-12:形态圈的买点改由分钟盯盘那一拍算(`minute_forms.MINUTE_BUY_WAKES` · 战术事件不再写这几类)
            "absorb_held",
            "weak_to_strong",
            "breakout_start",
            "trend_pullback",
            "contra_stop_fall",
        ),
        "minute_watch",
    ),
    "auction_table": "auction_panorama",
    "panic_topup": "auction_panorama",
    "panic_grid": "desk_wake",
    "initiative_point": "desk_wake",
    "digest_page": "digest_page",
    "condition_met": "desk_conditions",
    "research_ignition": "trigger_scan",
    "catalyst_hit": "trigger_scan",
    "broad_pulse": "broad_pulse",
    # 12-03 B-10 新事件名(判据由 B-5 / B-9 那两组出 · 趋势回踩 / 逆向止跌的写方 = 分钟盯盘 · 见上)
    "holding_basket_weak": "minute_watch",
}


# rule:desk.capability_boundary
def is_listed(event: str) -> bool:
    """事件名在不在任何一张名单里(纯函数)· 不在 ⇒ 事件流打一行告警并按必读处理(派工单 B2-1.4)."""
    e = str(event or "")
    return (
        e in MUST_ANSWER_EVENTS
        or e in SCOPED_MUST_ANSWER
        or e in MUST_READ_EVENTS
        or e in MAY_SKIP_EVENTS
        or e in DIGEST_EVENTS
        or e == "tail_window"
    )


#: 🔴 12-03 B-10:买点事件 ⇒ 它对应的入场类别(`opportunity_ledger.ENTRY_CLASSES` 的键)—— 范围里的「entry_fit 含这一类」按它核;
#:   否过的票只压同一类买点的再叫(#1414 · 另一类买点照叫)也按它认。`absorb_held` 按引擎的类再细分(龙头分歧承接 ⇒ ① ·
#:   首板后回踩 ⇒ ② · 其余承接 ⇒ ⑥);认不出 ⇒ 空(不是买点类)
WAKE_ENTRY_CLASSES: dict[str, tuple[str, ...]] = {
    "absorb_held": ("leader_dip", "first_board_pullback", "absorb"),
    "trend_pullback": ("core_trend",),
    "weak_to_strong": ("weak_to_strong",),
    "breakout_start": ("breakout_pullback", "breakout_midway"),
    "reseal_window": ("reseal",),
    "leader_reseal": ("reseal",),
    "member_reseal": ("reseal",),
    "tail_confirm": ("tail_confirm",),
    "leader_first_seal": ("first_seal",),
    "contra_stop_fall": ("oversold_reversal",),
}
#: `absorb_held` 按引擎事件类细分(`tactic_events.EV_LEADER` / `EV_LPS` 的值 · 这里写字面量免循环导入)
_ABSORB_BY_ENGINE: dict[str, tuple[str, ...]] = {
    "leader_divergence": ("leader_dip",),
    "lps_pullback": ("first_board_pullback",),
}
#: 入场类别的圈号(战法簇读法表 ① ~ ㉑ 的顺序)⇒ 键 —— `line_member_tick.entry_fit` 写圈号或键都认(B-2 那一组定写法)
ENTRY_CLASS_BY_NO: dict[str, str] = dict(
    zip(
        "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳㉑",
        (
            "leader_dip",
            "first_board_pullback",
            "weak_to_strong",
            "tail_confirm",
            "reseal",
            "absorb",
            "breakout_midway",
            "launch_second",
            "leader_second_wave",
            "core_trend",
            "catch_up",
            "ice_repair_first",
            "event_first_day",
            "line_basket_etf",
            "first_seal",
            "breakout_pullback",
            "panic_index_etf",
            "panic_resilient_core",
            "oversold_reversal",
            "seesaw_other_side",
            "line_control",
        ),
        strict=True,
    )
)


def entry_classes_of(event: str, engine_type: str | None = None) -> frozenset[str]:
    """叫醒面的事件名(+ 引擎的类)⇒ 这一条对应的入场类别键(纯函数 · 认不出 ⇒ 空集)."""
    e = str(event or "")
    if e == "absorb_held" and engine_type in _ABSORB_BY_ENGINE:
        return frozenset(_ABSORB_BY_ENGINE[str(engine_type)])
    if e == "absorb_held" and engine_type:
        return frozenset({"absorb"})
    return frozenset(WAKE_ENTRY_CLASSES.get(e, ()))


def entry_fit_classes(entry_fit: Any) -> frozenset[str] | None:
    """成员表 `entry_fit`(圈号或键的列表)⇒ 键集合(纯函数)· 读不到(None / 不是列表)⇒ None = **不限**
    (列还没人填时别把空当「不含」· B-2 那一组填上后自动生效);空列表 ⇒ 空集(跟风 · 哪一类都不含)。"""
    if not isinstance(entry_fit, (list, tuple)):
        return None
    out: set[str] = set()
    for x in entry_fit:
        k = str(x or "").strip()
        out.add(ENTRY_CLASS_BY_NO.get(k, k))
    return frozenset(k for k in out if k)


def playbook_books(conn: Any, trade_date: date, notes: list[str]) -> dict[str, Any]:
    """打法表当前版的三本账开关与候选池(只读 · 12-03 B-10)⇒ `{readable, open: {账: on/half/off/None}, keys: {对象键: {账}},
    codes: {票码: {账}}}` · 读不到 ⇒ `readable=False` 且三个空表(写 notes · 不当没有)."""
    from src.db.playbook import BOOKS, current

    out: dict[str, Any] = {"readable": False, "open": {}, "keys": {}, "codes": {}}
    try:
        with conn.transaction():
            cur_v = current(conn, trade_date)
    except Exception as e:  # noqa: BLE001 · 打法表读不到 ⇒ 范围按空 · 开关按「读不到」(写 notes)
        notes.append(f"打法表读不到({type(e).__name__}: {e!s:.60})⇒ 三本账开关与点名按读不到")
        return out
    body = (cur_v or {}).get("body") or {}
    if not cur_v:
        notes.append(f"{trade_date} 没有打法表 ⇒ 三本账开关与点名按读不到")
        return out
    out["readable"] = True
    _bk, _pl = body.get("books"), body.get("pools")
    books: Mapping[str, Any] = _bk if isinstance(_bk, Mapping) else {}
    pools: Mapping[str, Any] = _pl if isinstance(_pl, Mapping) else {}
    for b in BOOKS:
        _row = books.get(b)
        row: Mapping[str, Any] = _row if isinstance(_row, Mapping) else {}
        out["open"][b] = row.get("open") if row else None
        for it in pools.get(b) or []:
            if not isinstance(it, Mapping) or not it.get("key"):
                continue
            k = str(it["key"])
            tgt = out["codes"] if it.get("kind") == "stock" else out["keys"]
            tgt.setdefault(k, set()).add(b)
    return out


def book_on(books: Mapping[str, Any], book: str) -> bool:
    """这本账此刻算不算开着(纯函数)· 打法表读不到 / 这本账没写开关 ⇒ 当开着(不静默降级)· 只有明写 `off` 才算关."""
    if not books.get("readable"):
        return True
    return (books.get("open") or {}).get(book) != "off"


def must_answer_capable(event: str) -> bool:
    """这类事件可能是必答吗(无条件必答 ∪ 条件必答)· 机器记未解释只核这几类."""
    return event in MUST_ANSWER_EVENTS or event in SCOPED_MUST_ANSWER


# rule:desk.capability_boundary
def answer_of(event: str, scopes: Iterable[str] = ()) -> str:
    """一个事件要不要答(纯函数):必答 / 必读 / 可不答 / 进定时一页 / 逐条必答.

    `scopes` = 写方此刻成立的范围标(`SCOPES`)· 条件必答的那几类只在范围标对上时是必答,否则取名单给的答法。
    🔴 不在任何名单里的事件名 ⇒ **必读**(原先默认「可不答」= 新事件名忘了登记就静默降级 · 派工单 B2-1.4)。"""
    e = str(event or "")
    if e in MUST_ANSWER_EVENTS:
        return ANSWER_MUST
    if e in SCOPED_MUST_ANSWER:
        need, fallback = SCOPED_MUST_ANSWER[e]
        return ANSWER_MUST if need & set(scopes or ()) else fallback
    if e in MUST_READ_EVENTS:
        return ANSWER_READ
    if e in MAY_SKIP_EVENTS:
        return ANSWER_MAY
    if e in DIGEST_EVENTS:
        return ANSWER_DIGEST
    if e == "tail_window":
        return ANSWER_EACH
    return ANSWER_READ


#: 再叫规则的人话(事件行原样带出 · 执行官一眼看出这一条会不会再来)
REARM_TEXT: dict[str, str] = {
    EV_RISE: "离开过且距上次 ≥15 分钟再成立可再叫",
    EV_FORMED: "离开过且距上次 ≥15 分钟再成立可再叫",
    EV_SPREAD: "离开过且距上次 ≥15 分钟再成立可再叫",
    EV_DIVERGE: "状态变一次叫一次",
    EV_FADE: "状态变一次叫一次",
    EV_STATE: "状态变一次叫一次",
    EV_HOLDING_STATE: "状态变一次叫一次",
    "state_rejudge": "同一对象同一次状态变化一次(同一拍同一类事实按对象并成一条 · #1405)",
    "line_state_initial": "同一对象同一段一次(出去再进来再叫)",
    "review_point": "同一对象同一条条件一天一次",
    "seesaw_flip": "同一对一拍一次(小翻转只进定时一页)",
}


def _replay_register(name: str) -> Any:
    """登进回放构建函数表(`scripts.replay.builders.register`)· 表模块不在 / 已登过(模块重载)⇒ 原样返回函数(不拖垮导入)."""
    try:
        from scripts.replay.builders import BUILDERS, register
    except Exception as e:  # noqa: BLE001 · 回放脚手架不在(装机环境)⇒ 不登记(出声 · 不拖垮导入)
        logger.warning(
            f"{TASK_ID} · 回放构建函数表读不到 · {name} 不登记 · {type(e).__name__}: {e!s:.80}"
        )
        return lambda fn: fn
    if name in BUILDERS:
        return lambda fn: fn
    return register(name)


# ══ 纯函数 · 一条线一拍一拍地走状态机 ═══════════════════════════════════════


def _hm(ts: Any) -> str:
    """时刻 → 北京 'HH:MM'(aware 转北京;naive 当北京)."""
    if isinstance(ts, datetime):
        t = as_cn(ts) if ts.tzinfo is not None else ts
        return t.strftime("%H:%M")
    return str(ts or "")[11:16]


#: 北京时区(库里 `intraday_analysis.created_at` 是不带时区的列 · 存的是北京时刻 ⇒ 读出来补上北京时区再比)
_BJ = ZoneInfo("Asia/Shanghai")


def _bj(v: Any) -> datetime | None:
    """库里读出的时刻 → 带北京时区的时刻(不带时区的列按北京时刻读 · 不是本机时刻)· 读不出 ⇒ None."""
    if not isinstance(v, datetime):
        return None
    return v.replace(tzinfo=_BJ) if v.tzinfo is None else v


def _int(v: Any) -> int | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def need_at(peak: int | None, ts: Any) -> tuple[int, str]:
    """这条线在这一拍要多少家封板才算达到线规模(纯函数 · `line_scale` 现成算法 · 峰值算不出 ⇒ 新线兜底)."""
    from src.analytics import line_scale as ls

    t = (
        as_cn(ts).time()
        if isinstance(ts, datetime) and ts.tzinfo is not None
        else (ts.time() if isinstance(ts, datetime) else time(15, 0))
    )
    n = ls.need(peak, t)
    if n is None:
        return (
            LINE_CONFIRM_UP_DEFAULT,
            f"新线兜底 {LINE_CONFIRM_UP_DEFAULT} 家(没有页史 · 峰值算不出)",
        )
    return n, ls.need_text(peak, t)


# rule:desk.line_count_two_snaps(线成形 / 扩散叫醒的两拍口径)
def _pair_tick(prev: Sequence[Mapping[str, Any]], ts: datetime) -> Mapping[str, Any] | None:
    """两拍口径:`ts` 之前、相隔 ≥ `SNAP_PAIR_MIN_GAP_SEC` 秒的最近一拍(纯函数 · 没有 ⇒ None)."""
    from src.fetch.minute_watch import SNAP_PAIR_MIN_GAP_SEC

    for p in reversed(prev):
        pt = p.get("tick_ts")
        if isinstance(pt, datetime) and (ts - pt).total_seconds() >= SNAP_PAIR_MIN_GAP_SEC:
            return p
    return None


def _window_ref(prev: Sequence[Mapping[str, Any]], ts: datetime) -> Mapping[str, Any] | None:
    """15 分钟窗的起点:`ts − PULSE_WINDOW_MIN` 分钟及之前最近一拍(纯函数 · 没有 ⇒ None = 开盘基线)."""
    edge = ts - timedelta(minutes=PULSE_WINDOW_MIN)
    for p in reversed(prev):
        pt = p.get("tick_ts")
        if isinstance(pt, datetime) and pt <= edge:
            return p
    return None


def new_broken_15m(row: Mapping[str, Any], ref: Mapping[str, Any] | None) -> int | None:
    """近 15 分钟新炸(纯函数):本拍炸板家数 − 窗起点那一拍(没有那一拍 ⇒ 开盘基线 0)· 任一格数不出 ⇒ None(判不了)."""
    now_b = _int(row.get("n_broken"))
    if now_b is None:
        return None
    if ref is None:
        return now_b
    then_b = _int(ref.get("n_broken"))
    if then_b is None:
        return None
    return max(0, now_b - then_b)


def _step(prev: Mapping[str, Any] | None, on: bool, hm: str) -> tuple[bool, dict[str, Any]]:
    from src.fetch.minute_watch import rearm_step

    return rearm_step(prev, on, hm)


def detect_tick_events(
    ticks: Sequence[Mapping[str, Any]],
    *,
    peak5: int | None = None,
) -> list[dict[str, Any]]:
    """一条线当天的各拍(时间升序 · `line_tick_5min` 行)→ 每拍出了哪些事件(纯函数 · 只看到这一拍为止的行).

    返 `[{event, tick_ts, row, trigger}]`;`trigger` = 为什么出(门槛 · 两拍家数 · 新炸 · 峰值 …)。读数格数不出 ⇒ 该事件这一拍判不了。"""
    out: list[dict[str, Any]] = []
    st_rise: dict[str, Any] = {}
    st_formed: dict[str, Any] = {}
    st_spread: dict[str, Any] = {}
    diverge_on = False
    fade_on = False
    last_state = "ok"
    peak_today: int | None = None
    seen: list[Mapping[str, Any]] = []
    for row in ticks:
        ts = row.get("tick_ts")
        if not isinstance(ts, datetime):
            continue
        hm = _hm(ts)
        n = _int(row.get("n_sealed"))
        if n is not None:
            peak_today = n if peak_today is None else max(peak_today, n)
        key = str(row.get("line_key") or "")
        # ① 线起(reason: 线 · 同一原因词 N 家封板)
        if n is not None and key.startswith("reason:"):
            fire, st_rise = _step(st_rise, n >= RISE_REASON_MIN_SEALED, hm)
            if fire:
                out.append(
                    {
                        "event": EV_RISE,
                        "tick_ts": ts,
                        "row": row,
                        "trigger": {"n_sealed": n, "min_sealed": RISE_REASON_MIN_SEALED},
                    }
                )
        # ② 线成形(两拍 · 相隔 ≥270 秒 · 都达到线规模门槛)
        pair = _pair_tick(seen, ts)
        pn = _int(pair.get("n_sealed")) if pair is not None else None
        if n is not None and (pair is None or pn is not None):
            need_now, why = need_at(peak5, ts)
            if pair is None:
                on = False
                need_then = None
            else:
                need_then, _w = need_at(peak5, pair.get("tick_ts"))
                on = n >= need_now and pn is not None and pn >= need_then
            fire, st_formed = _step(st_formed, on, hm)
            if fire:
                out.append(
                    {
                        "event": EV_FORMED,
                        "tick_ts": ts,
                        "row": row,
                        "trigger": {
                            "n_sealed": n,
                            "need": need_now,
                            "need_basis": why,
                            "pair_tick": _hm(pair.get("tick_ts")) if pair else None,
                            "pair_n_sealed": pn,
                            "pair_need": need_then,
                            "peak5": peak5,
                        },
                    }
                )
        # ③ 扩散(近 15 分钟新增封板)
        nn = _int(row.get("n_new_sealed_15m"))
        if nn is not None:
            fire, st_spread = _step(st_spread, nn >= PULSE_SURGE_MIN_NEW_UP, hm)
            if fire:
                out.append(
                    {
                        "event": EV_SPREAD,
                        "tick_ts": ts,
                        "row": row,
                        "trigger": {"n_new_sealed_15m": nn, "min_new": PULSE_SURGE_MIN_NEW_UP},
                    }
                )
        # ④ 分歧(近 15 分钟新炸 ≥2 且多于新封)· 状态变一次叫一次
        nb = new_broken_15m(row, _window_ref(seen, ts))
        if nb is not None and nn is not None:
            on = nb >= PULSE_DIVERGE_MIN_NEW_Z and nb > nn
            if on and not diverge_on:
                out.append(
                    {
                        "event": EV_DIVERGE,
                        "tick_ts": ts,
                        "row": row,
                        "trigger": {
                            "new_broken_15m": nb,
                            "n_new_sealed_15m": nn,
                            "min_new_broken": PULSE_DIVERGE_MIN_NEW_Z,
                        },
                    }
                )
            diverge_on = on
        # ⑤ 退(封板家数较今日峰值少 ≥2)· 状态变一次叫一次 · 数不出不当 0
        if n is not None and peak_today is not None:
            on = peak_today - n >= PULSE_EBB_MIN_LOST
            if on and not fade_on:
                out.append(
                    {
                        "event": EV_FADE,
                        "tick_ts": ts,
                        "row": row,
                        "trigger": {
                            "n_sealed": n,
                            "peak_today": peak_today,
                            "min_lost": PULSE_EBB_MIN_LOST,
                        },
                    }
                )
            fade_on = on
        # ⑥ 线状态变(ok / 待分流 / 派发确认 · 判不出那一拍不算变)
        s = str(row.get("line_state") or "unknown")
        if s in _KNOWN_STATES:
            if s != last_state:
                out.append(
                    {
                        "event": EV_STATE,
                        "tick_ts": ts,
                        "row": row,
                        "trigger": {
                            "from": last_state,
                            "to": s,
                            "floor_state": s in FLOOR_STATES,
                            "state_classes": row.get("state_classes"),
                        },
                    }
                )
            last_state = s
        seen.append(row)
    return out


def board_tops(round_layer: Mapping[str, Any] | None) -> dict[str, tuple[int, float | None]]:
    """S0 一拍的板块强度榜 → {板块名: (名次, 上涨占比 0~1)}(纯函数 · 概念榜与行业榜各自排 · 两榜都有取靠前的名次)."""
    sec = (round_layer or {}).get("sectors") or {}
    cols = list(sec.get("columns") or [])
    i_name = cols.index("name") if "name" in cols else 1
    i_up = cols.index("up_share") if "up_share" in cols else 4
    out: dict[str, tuple[int, float | None]] = {}
    for kind in ("concept_top", "industry_top"):
        for rank, cellrow in enumerate(sec.get(kind) or [], start=1):
            if not isinstance(cellrow, list | tuple) or len(cellrow) <= max(i_name, i_up):
                continue
            name = str(cellrow[i_name] or "").strip()
            if not name:
                continue
            up = _num(cellrow[i_up])
            if name not in out or rank < out[name][0]:
                out[name] = (rank, up)
    return out


def detect_board_rises(rounds: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """S0 各拍(时间升序 · `{ts, tops}`)→ 板块「线起」(纯函数):连续两拍进前 N ∧ 这一拍上涨占比 ≥ 下限 · 再叫照 `rearm_step`."""
    out: list[dict[str, Any]] = []
    st: dict[str, dict[str, Any]] = {}
    prev_tops: dict[str, tuple[int, float | None]] | None = None
    for r in rounds:
        ts = r.get("ts")
        if not isinstance(ts, datetime):
            continue
        tops = dict(r.get("tops") or {})
        hm = _hm(ts)
        names = set(tops) | set(st)
        for name in sorted(names):
            cur = tops.get(name)
            prev = (prev_tops or {}).get(name)
            on = bool(
                cur is not None
                and prev is not None
                and cur[0] <= RISE_BOARD_TOP_N
                and prev[0] <= RISE_BOARD_TOP_N
                and cur[1] is not None
                and cur[1] >= RISE_UP_SHARE_MIN
            )
            fire, st[name] = _step(st.get(name), on, hm)
            if fire:
                out.append(
                    {
                        "event": EV_RISE,
                        "tick_ts": ts,
                        "board": name,
                        "trigger": {
                            "rank": cur[0] if cur else None,
                            "prev_rank": prev[0] if prev else None,
                            "up_share": cur[1] if cur else None,
                            "top_n": RISE_BOARD_TOP_N,
                            "up_share_min": RISE_UP_SHARE_MIN,
                        },
                    }
                )
        prev_tops = tops
    return out


# ── 读数格(事件只带读数 · 每格是 W0-SPEC §1.1 的形状 · 键名与单位照读数字典)──

#: 事件带出的线读数(`line_tick_5min` 的列 → 读数字典键 `line.<列>`)
LINE_READING_COLS: tuple[str, ...] = (
    "n_members",
    "n_sealed",
    "n_broken",
    "n_resealed",
    "n_new_sealed_15m",
    "n_limit_down",
    "member_pct_median",
    "member_up_share",
    "amount_ratio_same_time",
    "leader_code",
    "leader_state",
    "line_state",
    "state_classes",
    "etf_code",
    "etf_amount_ratio_5m",
    "etf_rel_strength",
)


def line_cells(row: Mapping[str, Any], trade_date: date, as_of: datetime) -> dict[str, Any]:
    """一拍 `line_tick_5min` 行 → {读数字典键: 读数格}(纯函数 · 缺位照行上 `cell_missing` 写缺失语义 · 不写 0)."""
    from src.core import reading_dictionary as rd
    from src.mcp_shared.cells import CELL_MISSING, cell

    miss = dict(row.get("cell_missing") or {})
    src = str(row.get("source") or "").strip()
    source = f"line_tick_5min/{src}" if src else "line_tick_5min"
    ts = row.get("tick_ts")
    out: dict[str, Any] = {}
    for col in LINE_READING_COLS:
        key = f"line.{col}"
        unit = rd.unit_of(key) or "n/a"
        v = row.get(col)
        if isinstance(v, list | dict) and unit != "n/a":
            v = None
        if col == "line_state" and v == "unknown":
            v = None
        if v is None:
            m = str(miss.get(col) or "")
            if m not in CELL_MISSING:
                vals = rd.missing_values(key)
                m = vals[0] if vals else "unknown"
            if m == "true_zero":
                m = "unknown"
            out[key] = cell(None, unit, trade_date, ts, source, m, now=as_of)
            continue
        if unit == "count":
            v = int(v)
        elif unit not in ("n/a", "bool", "time_of_day"):
            v = float(v)
        basis = row.get("amount_ratio_basis") if col == "amount_ratio_same_time" else None
        out[key] = cell(v, unit, trade_date, ts, source, None, basis=basis, now=as_of)
    return out


def etf_pulse_at(
    broad_rows: Sequence[Mapping[str, Any]], etf_code: Any, ts: datetime
) -> bool | None:
    """这一拍这条线的映射 ETF 在不在放量(纯函数)· 判法归宽基脉搏(`broad_pulse.line_etf_flow` 的 `surging` · 门槛只住那一处):
    取 `ts` 之后 2 分钟内(同一拍)最近一行宽基摘要 · 没有映射 ETF / 那一行没有这只 ETF ⇒ None(判不了 · 不当没放量)."""
    if not etf_code:
        return None
    edge = ts + timedelta(seconds=120)
    got: Mapping[str, Any] | None = None
    for r in broad_rows:
        at = _bj(r.get("created_at"))
        if at is not None and at <= edge:
            got = r
    per = ((got or {}).get("per") or {}).get(str(etf_code))
    if not isinstance(per, Mapping) or "surging" not in per:
        return None
    return bool(per.get("surging"))


_ROLE_ORDER = {"leader": 0, "front": 1, "core": 2, "follower": 3, "unknown": 4}
_ROLE_CN = {
    "leader": "龙头",
    "front": "前排",
    "core": "中军",
    "follower": "补涨",
    "unknown": "角色未定",
}
_BUY_CN = {
    "sealed": "封死",
    "open": "开着",
    "reseal_window": "回封窗",
    "limit_down": "跌停",
    "suspended": "停牌",
    "unknown": "判不出",
}


def front_members(rows: Iterable[Mapping[str, Any]], n: int = 5) -> list[dict[str, Any]]:
    """一条线这一拍的成员行(`line_member_tick`)→ 前排(纯函数):角色(龙头 → 前排 → 中军 → 补涨)→ 首封名次 → 涨幅."""

    def _k(r: Mapping[str, Any]) -> tuple[int, int, float, str]:
        sr = _int(r.get("seal_rank"))
        pct = _num(r.get("pct_change"))
        return (
            _ROLE_ORDER.get(str(r.get("role") or "unknown"), 4),
            sr if sr is not None else 999,
            -(pct if pct is not None else -999.0),
            str(r.get("code") or ""),
        )

    out = []
    for r in sorted(rows, key=_k)[:n]:
        out.append(
            {
                "code": str(r.get("code") or ""),
                "role": str(r.get("role") or "unknown"),
                "pct_change": _num(r.get("pct_change")),
                "buyability": str(r.get("buyability") or "unknown"),
                "seal_rank": _int(r.get("seal_rank")),
            }
        )
    return out


def _front_text(front: Sequence[Mapping[str, Any]]) -> str:
    bits = []
    for f in front[:3]:
        pct = f.get("pct_change")
        bits.append(
            f"{f['code']}{_ROLE_CN.get(str(f.get('role')), '')}"
            + (f"{float(pct):+.1f}%" if pct is not None else "")
            + f"·{_BUY_CN.get(str(f.get('buyability')), '?')}"
        )
    return " ".join(bits)


def _fmt_n(v: Any) -> str:
    return "缺" if v is None else str(v)


def event_summary(ev: Mapping[str, Any], name: str) -> str:
    """一条线事件的一句话(纯渲染 · 只说读数 · 不说买不买)."""
    e, tr, row = ev["event"], ev.get("trigger") or {}, ev.get("row") or {}
    obj = ev.get("object") or {}
    lvl = (
        f"封 {_fmt_n(_int(row.get('n_sealed')))} · 炸 {_fmt_n(_int(row.get('n_broken')))}"
        f" · 回封 {_fmt_n(_int(row.get('n_resealed')))} · 线内跌停 {_fmt_n(_int(row.get('n_limit_down')))}"
        f" · 线状态 {LINE_STATE_CN.get(str(row.get('line_state') or 'unknown'), row.get('line_state'))}"
    )
    if e == EV_RISE and ev.get("board"):
        up = tr.get("up_share")
        return (
            f"板块「{ev['board']}」连续两拍进强度榜前 {tr.get('top_n')}(上一拍第 {tr.get('prev_rank')} · 这一拍第 {tr.get('rank')})"
            + (f" · 上涨占比 {float(up):.0%}" if up is not None else "")
            + " · 还没成簇(板块键 · 不是线键)"
        )
    head = {
        EV_RISE: f"{name} 线起:同一原因词 {tr.get('n_sealed')} 家封板(≥{tr.get('min_sealed')})",
        EV_FORMED: (
            f"{name} 线成形:两拍封板 {tr.get('pair_n_sealed')}@{tr.get('pair_tick')} → {tr.get('n_sealed')}"
            f" 都达到门槛({tr.get('need_basis')})"
        ),
        EV_SPREAD: f"{name} 线扩散:近 {PULSE_WINDOW_MIN} 分钟新封 {tr.get('n_new_sealed_15m')} 家",
        EV_DIVERGE: (
            f"{name} 线分歧:近 {PULSE_WINDOW_MIN} 分钟新炸 {tr.get('new_broken_15m')} 家 > 新封 {tr.get('n_new_sealed_15m')} 家"
        ),
        EV_FADE: f"{name} 线退:封板 {tr.get('n_sealed')} 家 · 今日峰值 {tr.get('peak_today')} 家",
        EV_STATE: (
            f"{name} 线状态 {LINE_STATE_CN.get(str(tr.get('from')), tr.get('from'))} → "
            f"{LINE_STATE_CN.get(str(tr.get('to')), tr.get('to'))}"
            + ("(底线:本线买入被拦)" if tr.get("floor_state") else "")
        ),
        # 🔴 W2b 回修 6(评审 H):持仓那一条也写「从什么状态变到什么状态」
        EV_HOLDING_STATE: (
            f"持仓 {obj.get('key')} 所在线「{obj.get('line_name') or obj.get('line_key') or name}」线状态 "
            f"{LINE_STATE_CN.get(str(tr.get('from')), tr.get('from'))} → "
            f"{LINE_STATE_CN.get(str(tr.get('to')), tr.get('to'))}"
            + ("(底线:本线买入被拦)" if tr.get("floor_state") else "")
        ),
    }.get(e, f"{name} {e}")
    out = f"{head} ‖ {lvl}"
    if ev.get("etf_pulse"):
        r5 = _num(row.get("etf_amount_ratio_5m"))
        out += f" ‖ 线 ETF {row.get('etf_code')} 放量(宽基脉搏判)" + (
            f" · 5 分钟额 {r5:.1f} 倍(20 日同时段)" if r5 is not None else " · 倍数这一拍没进线表"
        )
    front = ev.get("front") or []
    if front:
        out += f" · 前排 {_front_text(front)}"
    return out


# ══ 读库(构建函数只读时间戳 ≤ as_of 的行)══════════════════════════════════

_SQL_TICKS = """
SELECT line_key, tick_ts, tick_kind, cluster_id, line_name, n_members, n_members_ruled, n_members_inferred,
       n_sealed, n_broken, n_resealed, n_new_sealed_15m, n_limit_down, member_pct_median, member_up_share,
       amount_ratio_same_time, amount_ratio_basis, leader_code, leader_state, etf_code, etf_rel_strength,
       etf_amount_ratio_5m, state_classes, line_state, cell_missing, source, object_kind
  FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_ts <= %(t)s AND tick_kind = 'regular'
 ORDER BY tick_ts, line_key
"""
#: 成员表 · 持仓那几行另带它此刻所在的簇与上榜板块(包 B1 迁移 0347)⇒ 「持仓所在的对象」= 归属线 ∪ 簇 ∪ 板块
_SQL_MEMBERS = """
SELECT tick_ts, code, line_key, role, surface_reason, pct_change, buyability, seal_rank, cluster_key, board_keys
  FROM line_member_tick
 WHERE trade_date = %(d)s AND tick_ts <= %(t)s
 ORDER BY tick_ts, code
"""
#: 🔴 包 B2:线表同一拍里住着三类对象(`object_kind` ∈ reason 原因词线 · cluster 题材簇 · board 板块 · 包 B1 迁移 0347)——
#:   对象事件对每一个对象都出(作战台规格 `readings.line_confirm_expand`「簇 · 原因词线 · 板块 · 不由夜里的名单定」)⇒ 三类都读,
#:   事件对象带它的类;摘要行(旧形状 · 面板在读)只放原因词线。
OBJECT_KIND_OF: dict[str, str] = {"reason": "line", "cluster": "cluster", "board": "board"}


def holding_object_keys(m: Mapping[str, Any]) -> list[str]:
    """成员表一行持仓 → 它此刻所在的对象键(归属线 ∪ 它所在的题材簇 · 纯函数 · 空的不列).

    🔴 包 B2 第二段:上榜板块(`board_keys`)不算「持仓所在的对象」—— 一票一源(DEC-306):所属 = 票的归属线,
    挂名的线只印读数;与快核认对象同一个口径(`desk_floors.object_state_strict` = 第 ① 行 ∪ 归属线 ∪ 所在簇)。
    一只票挂在五六个板块里,板块的成形 / 扩散不因此升必答(第一段把板块也算进来 ⇒ 一只持仓能带出五六条必答)。"""
    keys = [str(m.get("line_key") or ""), str(m.get("cluster_key") or "")]
    return [k for k in dict.fromkeys(keys) if k]


# rule:desk.capability_boundary
# rule:readings.line_confirm_expand
def object_scope(
    key: str,
    ts: datetime,
    hold_at: Sequence[tuple[datetime, str, str]],
    member_ticks: Iterable[datetime],
    playbook_keys: Iterable[str] = (),
) -> list[str]:
    """一个对象在 `ts` 那一拍成立的范围标(纯函数):是持仓所在的对象 ⇒ `holding`(成员表那一拍 · 与 `_holdings_on_line`
    同一个认法)· 是打法表三本账候选池点名的对象 ⇒ `playbook`."""
    out = [SCOPE_HOLDING] if _holdings_on_line(hold_at, key, ts, member_ticks) else []
    if key in set(playbook_keys):
        out.append(SCOPE_PLAYBOOK)
    return out


# rule:desk.capability_boundary
def playbook_named(conn: Any, trade_date: date, notes: list[str]) -> tuple[set[str], set[str]]:
    """打法表当前版三本账候选池点名的 (对象键, 票码)(包 D `playbook.pool_objects`)· 读不到 ⇒ 两个空集并写 notes(不当没有)."""
    from src.db.playbook import pool_objects

    try:
        with conn.transaction():
            pools = pool_objects(conn, trade_date)
    except Exception as e:  # noqa: BLE001 · 打法表读不到 ⇒ 点名范围空(写进 notes · 持仓范围照判)
        notes.append(f"打法表候选池读不到({type(e).__name__}: {e!s:.60})⇒ 点名范围按空判")
        return set(), set()
    keys: set[str] = set()
    codes: set[str] = set()
    for items in pools.values():
        for it in items:
            k = str(it.get("key") or "")
            if not k:
                continue
            (codes if it.get("kind") == "stock" else keys).add(k)
    return keys, codes


#: 宽基脉搏摘要里的线 ETF 读数(`broad_pulse.line_etf_flow` · 每只带 `surging` = 窗内额 ÷ 20 日同时段过了宽基脉搏的线 ETF 门槛)
_SQL_BROAD_ETF = """
SELECT created_at, data_layer->'line_etf'->'per' AS per FROM intraday_analysis
 WHERE date = %(d)s AND task_id = 'broad_pulse' AND category = 'summary' AND created_at <= %(t)s
 ORDER BY created_at
"""
_SQL_S0 = """
SELECT data_layer->>'ts' AS ts, analysis_layer FROM intraday_analysis
 WHERE date = %(d)s AND task_id = 's0_readings_5min' AND (data_layer->>'ts')::timestamptz <= %(t)s
 ORDER BY (data_layer->>'ts')::timestamptz, id
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _ts(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return _bj(v)
    try:
        return _bj(datetime.fromisoformat(str(v)))
    except (TypeError, ValueError):
        return None


def scale_peaks(conn: Any, trade_date: date, cids: Mapping[str, Any]) -> dict[str, int]:
    """{线键: 近 5 个页日(< trade_date)归属涨停峰值}(`line_scale.peaks_for_lines` · 线跨日按身份认)· 读不出 ⇒ 缺键(门槛退新线兜底)."""
    from src.analytics import line_scale as ls

    want = {k: [int(c)] for k, c in cids.items() if c is not None}
    if not want:
        return {}
    # 只认当天之前的页(当天的页 16:20 才出 · 构建函数不许读 as_of 之后的行)· 先清进程内的页日记忆(回放库与生产库不混)
    ls._DAY_MEMO.clear()
    with conn.cursor(row_factory=dict_row) as cur:
        return ls.peaks_for_lines(cur, want, trade_date - timedelta(days=1))


@_replay_register("w2b.line_events")
def build_line_events(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """截至 `as_of` 的线事件(纯函数 · 只读 `line_tick_5min` / `line_member_tick` / S0 板块榜里时间戳 ≤ as_of 的行).

    返 `{wake_events: [...], lines: {线键: 此刻一行}, notes: [...]}`;每条事件带 `tick_ts`(哪一拍出的)· 作业层按
    (事件, 对象, 拍)只落一次。"""
    notes: list[str] = []
    ticks = _rows(conn, _SQL_TICKS, {"d": trade_date, "t": as_of})
    by_line: dict[str, list[dict[str, Any]]] = {}
    for r in ticks:
        by_line.setdefault(str(r["line_key"]), []).append(r)
    members = _rows(conn, _SQL_MEMBERS, {"d": trade_date, "t": as_of})
    broad = _rows(conn, _SQL_BROAD_ETF, {"d": trade_date, "t": as_of})
    mem_by_tick: dict[tuple[str, datetime], list[dict[str, Any]]] = {}
    hold_at: list[tuple[datetime, str, str]] = []
    member_ticks: set[datetime] = set()
    for m in members:
        lk = str(m.get("line_key") or "")
        mem_by_tick.setdefault((lk, m["tick_ts"]), []).append(m)
        member_ticks.add(m["tick_ts"])
        if m.get("surface_reason") == "holding":
            for k in holding_object_keys(m):
                hold_at.append((m["tick_ts"], str(m["code"]), k))
    peaks: dict[str, int] = {}
    try:
        with conn.transaction():
            peaks = scale_peaks(
                conn,
                trade_date,
                {
                    k: next((x.get("cluster_id") for x in v if x.get("cluster_id")), None)
                    for k, v in by_line.items()
                },
            )
    except Exception as e:  # noqa: BLE001 · 峰值读不出 = 门槛退新线兜底(不是家数缺位)
        notes.append(
            f"线规模峰值读不出({type(e).__name__})⇒ 门槛按新线兜底 {LINE_CONFIRM_UP_DEFAULT} 家"
        )
    pb_keys, pb_codes = playbook_named(conn, trade_date, notes)
    events: list[dict[str, Any]] = []
    for lk, rows in by_line.items():
        name = next((str(x["line_name"]) for x in reversed(rows) if x.get("line_name")), lk)
        kind = OBJECT_KIND_OF.get(str(rows[-1].get("object_kind") or "reason"), "line")
        for ev in detect_tick_events(rows, peak5=peaks.get(lk)):
            if kind == "board" and ev["event"] == EV_RISE:
                continue  # 板块线起按 S0 板块榜判(下面)· 线表板块行的「同一原因词 N 家封板」对板块不成话
            ev["object"] = {"kind": kind, "key": lk, "name": name}
            ev["scope"] = object_scope(lk, ev["tick_ts"], hold_at, member_ticks, pb_keys)
            ev["front"] = front_members(_latest_members(mem_by_tick, lk, ev["tick_ts"]), n=5)
            ev["etf_pulse"] = ev["event"] in (EV_FORMED, EV_SPREAD, EV_STATE) and bool(
                etf_pulse_at(broad, ev["row"].get("etf_code"), ev["tick_ts"])
            )
            events.append(ev)
            if ev["event"] == EV_STATE:
                for code in _holdings_on_line(hold_at, lk, ev["tick_ts"], member_ticks):
                    events.append(
                        {
                            "event": EV_HOLDING_STATE,
                            "tick_ts": ev["tick_ts"],
                            "row": ev["row"],
                            "trigger": dict(ev["trigger"]),
                            "object": {
                                "kind": "holding",
                                "key": code,
                                "name": code,
                                "line_key": lk,
                                "line_name": name,
                            },
                            "front": [],
                            "etf_pulse": False,
                            "scope": [SCOPE_HOLDING],
                        }
                    )
    rounds = []
    for r in _rows(conn, _SQL_S0, {"d": trade_date, "t": as_of}):
        ts = _ts(r.get("ts"))
        if ts is not None:
            rounds.append({"ts": ts, "tops": board_tops(r.get("analysis_layer"))})
    if not rounds:
        notes.append("S0 板块强度榜今天还没有一拍 ⇒ 板块线起判不了")
    for ev in detect_board_rises(rounds):
        ev["object"] = {"kind": "board", "key": f"board:{ev['board']}", "name": ev["board"]}
        ev["row"] = {}
        ev["front"] = []
        ev["etf_pulse"] = False
        events.append(ev)
    if not ticks:
        notes.append("line_tick_5min 今天截至此刻没有常规拍(W2a 读数作业没跑 / 没落)⇒ 线事件判不了")
    # 对象级四类(重判 · 机器初判先裁 · 复核点 · 跷跷板大翻转 · 包 B2 第二段)· 范围 = 此刻的持仓所在对象 ∪ 打法表点名的
    from src.fetch import object_wakes

    last_mt = max(member_ticks) if member_ticks else None
    h_keys = {k for t, _c, k in hold_at if t == last_mt}
    h_codes = {c for t, c, _k in hold_at if t == last_mt}
    obj_events, obj_notes = object_wakes.collect(
        conn,
        trade_date,
        as_of,
        scope_keys=h_keys | pb_keys,
        scope_codes=h_codes | pb_codes,
    )
    obj_events = merge_rejudge_events(obj_events)
    contra_on: bool | None = None
    for ev in obj_events:
        k = str(ev["object"]["key"])
        sc = ({SCOPE_HOLDING} if k in h_keys or k in h_codes else set()) | (
            {SCOPE_PLAYBOOK} if k in pb_keys or k in pb_codes else set()
        )
        if ev["event"] == "seesaw_flip":
            # 12-03 B-10 ⑤:跷跷板大翻转只在逆向账开着时必答(关着 ⇒ 进定时一页)
            if contra_on is None:
                contra_on = book_on(playbook_books(conn, trade_date, notes), "contra")
            if contra_on:
                sc.add(SCOPE_CONTRA_BOOK)
        ev["scope"] = sorted(sc)
    events.extend(obj_events)
    notes.extend(obj_notes)
    wake = [
        wake_event(ev, trade_date, as_of)
        for ev in sorted(events, key=lambda e: (e["tick_ts"], e["event"], e["object"]["key"]))
    ]
    latest = {
        lk: rows[-1]
        for lk, rows in by_line.items()
        if str(rows[-1].get("object_kind") or "reason") == "reason"
    }
    return {
        "wake_events": wake,
        "lines": {
            lk: {
                "line_name": r.get("line_name"),
                "tick_ts": r["tick_ts"].isoformat(),
                "n_sealed": _int(r.get("n_sealed")),
                "n_broken": _int(r.get("n_broken")),
                "line_state": r.get("line_state"),
            }
            for lk, r in latest.items()
        },
        "notes": notes,
    }


def _latest_members(
    mem_by_tick: Mapping[tuple[str, datetime], list[dict[str, Any]]], lk: str, ts: datetime
) -> list[dict[str, Any]]:
    """这条线在 `ts` 那一拍(没有 ⇒ 之前最近一拍)的成员行."""
    best: datetime | None = None
    for k_lk, k_ts in mem_by_tick:
        if k_lk == lk and k_ts <= ts and (best is None or k_ts > best):
            best = k_ts
    return list(mem_by_tick.get((lk, best), [])) if best is not None else []


# rule:holding.protection_rolls_daily
def _holdings_on_line(
    hold_at: Sequence[tuple[datetime, str, str]],
    lk: str,
    ts: datetime,
    member_ticks: Iterable[datetime],
) -> list[str]:
    """`ts` 那一拍(没有 ⇒ 之前最近一拍)成员表里归这条线的持仓(纯函数).

    🔴 派工单 C 组 C4(台账 #1337):「最近一拍」按**成员表整体**的拍认(`member_ticks` = 截至此刻成员表出现过的全部拍),
    不再在「带持仓标记的行」里找最近一拍 —— 原写法在清仓之后(成员表那一拍已没有持仓行)退回到清仓前最后一拍,
    把已清仓的票当持仓叫醒(11-25 XXXXXX 09:31 清仓,10:08 / 10:18 仍发 `holding_line_state`)。
    那一拍成员表里没有这条线的持仓行 ⇒ 空。
    """
    tss = [t for t in member_ticks if t <= ts]
    if not tss:
        return []
    last = max(tss)
    return sorted({c for t, c, k in hold_at if t == last and k == lk})


# rule:desk.rearm_dedupe
def merge_rejudge_events(events: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一对象同一次状态变化只叫一次(纯函数 · 12-03 B-10 · #1405):`state_rejudge` 按(对象 · 事实类 · 事实那一拍)并成一条 ——
    对象一次「封板归零」原先按被裁过的每只成员票各出一条(11-30 上午 光通信 09:45 一拍 6 条 · 华为 10:11 一拍 9 条);
    并后票码都留在这一条的 `trigger.codes` / `front` 里、事实号留在 `trigger.fact_ids`,去重键换成对象级(同一次变化之后的拍不再叫)。
    其余事件原样返回(顺序不变)。"""
    out: list[dict[str, Any]] = []
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    for ev in events:
        if ev.get("event") != "state_rejudge":
            out.append(ev)
            continue
        trig = dict(ev.get("trigger") or {})
        key = (
            str((ev.get("object") or {}).get("key") or ""),
            str(trig.get("trigger") or ""),
            str(trig.get("fact_at") or ev.get("tick_ts") or ""),
        )
        code = trig.get("code")
        if key not in merged:
            first = dict(ev)
            first["trigger"] = {
                **trig,
                "codes": [str(code)] if code else [],
                "fact_ids": [trig.get("fact_id")] if trig.get("fact_id") is not None else [],
            }
            first["front"] = list(ev.get("front") or [])
            first["dedupe"] = "state_rejudge|" + "|".join(key)
            merged[key] = first
            out.append(first)
            continue
        m = merged[key]
        if code and str(code) not in m["trigger"]["codes"]:
            m["trigger"]["codes"].append(str(code))
            m["front"].append({"code": str(code)})
        if trig.get("fact_id") is not None:
            m["trigger"]["fact_ids"].append(trig.get("fact_id"))
    for m in merged.values():
        n = len(m["trigger"]["codes"])
        if n > 1 and m.get("summary_text"):
            m["summary_text"] = (
                f"{m['summary_text']}(同一次变化涉及 {n} 只被裁过的票:{' · '.join(m['trigger']['codes'])})"
            )
    return out


def wake_event(ev: Mapping[str, Any], trade_date: date, as_of: datetime) -> dict[str, Any]:
    """构建函数里的一条事件 → 叫醒事件(纯函数 · 只带读数):名字 · 对象 · 要不要答 · 再叫规则 · 读数格 · 一句话.

    `ev['scope']` = 此刻成立的范围标(持仓所在对象 · 打法表点名)⇒ 条件必答的那几类按它定答法(`answer_of`)。"""
    obj = dict(ev["object"])
    row = ev.get("row") or {}
    e = str(ev["event"])
    scope = sorted(set(ev.get("scope") or ()))
    ans = answer_of(e, scope)
    return {
        "event": e,
        "label": EVENT_CN.get(e, e),
        "object": obj,
        "tick_ts": ev["tick_ts"].isoformat(),
        "at": _hm(ev["tick_ts"]),
        "must_answer": ans == ANSWER_MUST,
        "answer": ans,
        "scope": scope,
        "rearm": REARM_TEXT.get(e),
        "trigger": dict(ev.get("trigger") or {}),
        "readings": line_cells(row, trade_date, as_of) if row else {},
        "front": list(ev.get("front") or []),
        "etf_pulse": bool(ev.get("etf_pulse")),
        "floor_state": bool((ev.get("trigger") or {}).get("floor_state")),
        "summary": ev.get("summary_text")
        or event_summary(ev, str(obj.get("line_name") or obj.get("name") or obj["key"])),
        **({"dedupe": str(ev["dedupe"])} if ev.get("dedupe") else {}),
        **({"extra": dict(ev["wake_extra"])} if ev.get("wake_extra") else {}),
    }


def wake_key(w: Mapping[str, Any]) -> str:
    """一条叫醒事件的去重键:写方给了 `dedupe` ⇒ 用它(对象级四类 · 「一行一次 / 一段一次 / 一条条件一天一次」);
    否则 = 事件 · 对象 · 拍."""
    if w.get("dedupe"):
        return str(w["dedupe"])
    return f"{w['event']}|{(w.get('object') or {}).get('key')}|{w.get('tick_ts')}"


# ══ 作业层(取数之外的事:落事件行 · 摘要行 · 回执)═════════════════════════

_SQL_INSERT = """
INSERT INTO intraday_analysis (date, task_id, category, scope, stock_codes, themes, data_layer, analysis_layer,
    meta_layer, source_type, data_freshness, created_at, written_at)
VALUES (%(d)s, %(task)s, %(cat)s, %(scope)s, %(codes)s, %(themes)s, %(data)s, %(analysis)s, %(meta)s,
    'local_fetch', 'L1', %(at)s, COALESCE(%(w)s::timestamptz, clock_timestamp()))
RETURNING id
"""
_SQL_EMITTED_KEYS = f"""
SELECT analysis_layer->>'wake_key' AS k FROM intraday_analysis
 WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly' AND analysis_layer ? 'wake_key'
"""
#: 作业重启 / 漏跑后只补最近这么多分钟里出的事件(更早的拍已经过去 · 补推等于刷屏)
EMIT_LOOKBACK_MIN = PULSE_WINDOW_MIN


def _event_codes(w: Mapping[str, Any]) -> list[str]:
    obj = w.get("object") or {}
    if obj.get("kind") in ("holding", "stock"):
        return [str(obj.get("key"))]
    return [str(f["code"]) for f in w.get("front") or [] if f.get("code")]


def insert_wake(conn: Any, d: date, w: Mapping[str, Any], at: datetime) -> int:
    """落一条叫醒事件行(`category='anomaly'` · `analysis_layer.event_type` = 事件名 · `wake` 块 = 要不要答 / 对象 / 读数)."""
    obj = w.get("object") or {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_INSERT,
            {
                "d": d,
                "w": injected_clock(
                    at
                ),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
                "task": TASK_ID,
                "cat": "anomaly",
                "scope": "individual" if obj.get("kind") in ("holding", "stock") else "sector",
                "codes": Jsonb(_event_codes(w)),
                "themes": Jsonb([str(obj.get("line_name") or obj.get("name") or obj.get("key"))]),
                "data": Jsonb(
                    {
                        "source": "line_tick_5min",
                        "at": at.isoformat(timespec="seconds"),
                        "tick_ts": w.get("tick_ts"),
                        "readings": w.get("readings") or {},
                        "trigger": w.get("trigger") or {},
                        "front": w.get("front") or [],
                    }
                ),
                "analysis": Jsonb(
                    {
                        "event_type": w["event"],
                        "state": w["event"],
                        "label": w.get("label"),
                        "name": obj.get("line_name") or obj.get("name"),
                        "line_key": obj.get("line_key")
                        or (
                            obj.get("key")
                            if obj.get("kind") in ("line", "cluster", "board")
                            else None
                        ),
                        "codes": _event_codes(w),
                        "summary": w.get("summary"),
                        "wake_key": wake_key(w),
                        "wake": {
                            "event": w["event"],
                            "object": obj,
                            "must_answer": bool(w.get("must_answer")),
                            "answer": w.get("answer"),
                            "scope": list(w.get("scope") or []),
                            "rearm": w.get("rearm"),
                            "etf_pulse": bool(w.get("etf_pulse")),
                            "floor_state": bool(w.get("floor_state")),
                            **dict(w.get("extra") or {}),
                        },
                        "semantics": "机械条件已满足的提示 · 只带读数 · 不是指令 · 买不买、买谁归执行官(DEC-338)",
                    }
                ),
                "meta": Jsonb({"version": "v2", "dec": "DEC-338 W2b"}),
                "at": at,
            },
        )
        return int((cur.fetchone() or {}).get("id") or 0)


def _summary_lines(conn: Any, d: date, now: datetime, built: Mapping[str, Any]) -> dict[str, Any]:
    """摘要行 `data_layer.lines`(旧形状照写 · 面板与网页在读 · 线来自 `line_tick_5min` 最新一拍 · 授权线 DEC-338 已退役)."""
    mem = _rows(conn, _SQL_MEMBERS, {"d": d, "t": now})
    last_ts: dict[str, datetime] = {}
    for m in mem:
        lk = str(m.get("line_key") or "")
        if lk and (lk not in last_ts or m["tick_ts"] > last_ts[lk]):
            last_ts[lk] = m["tick_ts"]
    out: dict[str, Any] = {}
    for lk, ln in (built.get("lines") or {}).items():
        rows = [
            m for m in mem if str(m.get("line_key") or "") == lk and m["tick_ts"] == last_ts.get(lk)
        ]
        out[lk] = {
            "name": ln.get("line_name") or lk,
            "authorized": False,
            "n_codes": len(rows),
            "n_up": ln.get("n_sealed"),
            "n_z": ln.get("n_broken"),
            "line_state": ln.get("line_state"),
            "tick_ts": ln.get("tick_ts"),
            "codes": sorted(str(m["code"]) for m in rows),
            "front": [f["code"] for f in front_members(rows, n=SUMMARY_FRONT_N)],
            "cluster_keys": [lk] if lk.startswith("reason:") else [],
        }
    return out


def in_run_window(t: time) -> bool:
    """线脉搏的运行窗(`RUN_WINDOWS` · 按**分钟**判 · 右端含 · 带秒的触发时刻截到分钟再比)."""
    m = t.replace(second=0, microsecond=0)
    return any(a <= m <= b for a, b in RUN_WINDOWS)


# ══ 落库即发(包 B2 · 派工单 B2-7.1 · 台账 #1313)═════════════════════════════════
#
# 原来线事件只在 :x3:30 那一班算(读数作业 :x0 / :x5 开跑 · 整拍一个事务 · 实测 56 ~ 76 秒后才提交)⇒ 事件行最早在线表那一拍
# 之后 210 秒、提交之后 134 ~ 154 秒才写出。改:另起轮询作业 `line_pulse_tick`(每 `LINE_TICK_POLL_S` 秒),看到**已提交的**
# 线表 / S0 板块榜最新一拍前进了就立刻算线事件落行 —— 不把事件计算塞进读数作业那个事务(地图 M2 §5.4 · 派工单 §4);
# 去重键不变(`wake_key` = 事件 | 对象 | 拍),两个作业落事件那一段用同一把事务级咨询锁串行 ⇒ 不重复发。
# :x3:30 那一班(`line_pulse`)照旧:补发漏掉的 · 核未解释 · 核尾盘未答 · 摘要行。

#: 落库即发的轮询间隔(秒)· ③ 初值:读数作业提交时刻在一拍里散在 56 ~ 76 秒(11-26 实测)⇒ 15 秒一轮,事件行最晚在提交后
#:   15 秒多一点写出(≤ 60 秒的要求留四倍余量)· 与到价待裁超时扫描(`desk_arrival_timeouts` 每 15 秒)同一个节拍
LINE_TICK_POLL_S = 15
#: 落库即发的运行窗(北京 · 按分钟比 · 右端含):读数作业 11:30 那一拍约 11:31:10 提交、14:55 那一拍约 14:56:30 提交
LINE_TICK_WINDOWS: tuple[tuple[time, time], ...] = (
    (time(9, 31), time(11, 34)),
    (time(13, 0), time(14, 59)),
)
#: 两个作业落事件那一段的事务级咨询锁(`pg_advisory_xact_lock` · 提交即放)
EMIT_LOCK_KEY = 4_820_511_302
#: 本进程上一次算过的「已提交的最新一拍」{交易日: (线表最新常规拍, S0 板块榜最新一拍)}(重启丢了 ⇒ 重算一次 · 去重键兜住)
_BEAT_DONE: dict[date, tuple[str | None, str | None]] = {}

_SQL_LATEST_BEAT = """
SELECT (SELECT max(tick_ts) FROM line_tick_5min WHERE trade_date = %(d)s AND tick_kind = 'regular') AS t,
       (SELECT max((data_layer->>'ts')::timestamptz) FROM intraday_analysis
         WHERE date = %(d)s AND task_id = 's0_readings_5min') AS s
"""


def in_tick_window(t: time) -> bool:
    """落库即发的运行窗(`LINE_TICK_WINDOWS` · 按分钟判 · 右端含)."""
    m = t.replace(second=0, microsecond=0)
    return any(a <= m <= b for a, b in LINE_TICK_WINDOWS)


def latest_beat(conn: Any, d: date) -> tuple[str | None, str | None]:
    """已提交的最新一拍(线表常规拍 · S0 板块榜)· 两样都没有 ⇒ (None, None)."""
    got = _rows(conn, _SQL_LATEST_BEAT, {"d": d})
    r = got[0] if got else {}
    t, s = _ts(r.get("t")), _ts(r.get("s"))
    return (t.isoformat() if t else None, s.isoformat() if s else None)


def reset_beat_memo() -> None:
    """清本进程的「上一次算过的那一拍」(用例 · 回放用)."""
    _BEAT_DONE.clear()


# rule:readings.line_confirm_expand
def emit_new_events(conn: Any, d: date, n: datetime, built: Mapping[str, Any]) -> dict[str, Any]:
    """把构建函数算出的、还没落过的事件落行(同一条线 · 同一事件 · 同一拍只落一次)⇒ `{events: [...], stale_skipped?}`.

    先拿事务级咨询锁再读已落的去重键(两个作业同时算到同一拍 ⇒ 后到的那一个读到前一个已落的键 · 不重复发)。调用方提交。"""
    out: dict[str, Any] = {"events": []}
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (EMIT_LOCK_KEY,))
    have = {str(r["k"]) for r in _rows(conn, _SQL_EMITTED_KEYS, {"d": d})}
    edge = n - timedelta(minutes=EMIT_LOOKBACK_MIN)
    stale = 0
    for w in built.get("wake_events") or []:
        k = wake_key(w)
        if k in have:
            continue
        ts = _ts(w.get("tick_ts"))
        if ts is not None and ts < edge:
            stale += 1
            continue
        with conn.transaction():
            rid = insert_wake(conn, d, w, n)
        have.add(k)
        out["events"].append({"id": rid, "event": w["event"], "key": w["object"]["key"]})
    if stale:
        out["stale_skipped"] = stale
    return out


# rule:readings.line_confirm_expand
def run_line_pulse_tick(now: datetime | None = None) -> dict[str, Any]:
    """落库即发一轮(作业层 · 本函数提交):已提交的最新一拍前进了 ⇒ 算到此刻、落没落过的事件;没前进 ⇒ 跳过."""
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    n = now or now_cn()
    if not in_tick_window(n.time()):
        return {"skipped": "not_in_window"}
    d = n.date()
    with db_session() as conn:
        beat = latest_beat(conn, d)
        if beat == (None, None):
            return {"skipped": "no_beat_yet"}
        if _BEAT_DONE.get(d) == beat:
            return {"skipped": "no_new_beat", "beat": beat}
        built = build_line_events(conn, d, n)
        rec = emit_new_events(conn, d, n, built)
        conn.commit()
    _BEAT_DONE[d] = beat  # 提交成功才记「这一拍算过」(失败 ⇒ 下一轮重算)
    note_receipt(
        rows_written=len(rec["events"]),
        covers_date=d,
        source="line_tick_5min · line_member_tick · s0_readings_5min(已提交的最新一拍)",
    )
    rec.update(at=n.isoformat(timespec="seconds"), beat=beat)
    logger.info(f"{TASK_ID} · 落库即发 {n:%H:%M:%S} · 拍 {beat} · 新事件 {len(rec['events'])}")
    return rec


def poll_emit_at(committed_at: datetime, poll_s: int = LINE_TICK_POLL_S) -> datetime:
    """读数作业某一拍提交于 `committed_at` ⇒ 落库即发最早在哪一轮写出那一拍的事件(纯函数 · 轮询落在每分钟 0 / 15 / 30 / 45 秒)."""
    base = committed_at.replace(second=0, microsecond=0)
    k = 0
    while base + timedelta(seconds=k * poll_s) < committed_at:
        k += 1
    return base + timedelta(seconds=k * poll_s)


# rule:readings.line_confirm_expand
def run_line_pulse(now: datetime | None = None) -> dict[str, Any]:
    """一轮:构建函数算到此刻 → 没落过的事件落行 → 摘要行 → 回执(作业层 · 调用方不提交 · 本函数提交)."""
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    n = now or now_cn()
    if not in_run_window(n.time()):
        return {"skipped": "not_in_window"}
    d = n.date()
    rec: dict[str, Any] = {"at": n.isoformat(timespec="seconds"), "events": []}
    with db_session() as conn:
        built = build_line_events(conn, d, n)
        rec.update(emit_new_events(conn, d, n, built))
        try:
            with conn.transaction():
                rec["unexplained"] = check_unexplained(conn, d, n)
        except Exception as e:  # noqa: BLE001 · 放过账核挂了不拖垮线事件(下一拍再核)
            logger.warning(f"{TASK_ID} · 必答未解释核失败 · {type(e).__name__}: {e!s:.120}")
            rec["unexplained_error"] = f"{type(e).__name__}: {e!s:.120}"
        try:
            with conn.transaction():
                rec["tail_unanswered"] = check_tail_unanswered(conn, d, n)
        except Exception as e:  # noqa: BLE001 · 尾盘必答核挂了不拖垮线事件
            logger.warning(f"{TASK_ID} · 尾盘必答核失败 · {type(e).__name__}: {e!s:.120}")
            rec["tail_error"] = f"{type(e).__name__}: {e!s:.120}"
        lines = _summary_lines(conn, d, n, built)
        with conn.cursor() as cur:
            cur.execute(
                _SQL_INSERT,
                {
                    "d": d,
                    "w": injected_clock(n),
                    "task": TASK_ID,
                    "cat": "summary",
                    "scope": "global",
                    "codes": Jsonb(sorted({c for v in lines.values() for c in v["codes"]})[:200]),
                    "themes": Jsonb([v["name"] for v in lines.values()][:12]),
                    "data": Jsonb(
                        {
                            "source": "line_tick_5min",
                            "at": n.isoformat(timespec="seconds"),
                            "lines": lines,
                        }
                    ),
                    "analysis": Jsonb(
                        {
                            "states": {e["key"]: e["event"] for e in rec["events"]},
                            "n_events": len(rec["events"]),
                            "unexplained": rec.get("unexplained") or [],
                            "notes": built.get("notes") or [],
                        }
                    ),
                    "meta": Jsonb({"version": "v2", "dec": "DEC-338 W2b"}),
                    "at": n,
                },
            )
        conn.commit()
    note_receipt(
        rows_written=len(rec["events"]) + 1,
        covers_date=d if built.get("lines") else None,
        degraded=not built.get("lines"),
        source="line_tick_5min · line_member_tick · s0_readings_5min",
    )
    rec["lines"] = len(built.get("lines") or {})
    rec["notes"] = built.get("notes") or []
    logger.info(f"{TASK_ID} · {n:%H:%M} 线 {rec['lines']} · 新事件 {len(rec['events'])}")
    return rec


# ══ 第 2 组 · 「必答」与「未解释」· 尾盘窗(W0-SPEC §5 行为表四「要不要答」一列 · 表下第一条)═════════════════

#: 「必答」事件住哪几个写方(= `EVENT_WRITERS` 里所有可能必答的事件的写方 · 用例钉两处一致)· 事件行 `analysis_layer.wake.must_answer`
#: 🔴 包 B2:原先只认线脉搏 / 战术事件 / 竞价全景 ⇒ 分钟盯盘写的三类持仓必答(包 C)从来没被核过「未解释」
MUST_ANSWER_TASKS: tuple[str, ...] = (
    TASK_ID,
    "tactic_events",
    "minute_watch",
    "auction_panorama",
    "desk_wake",
    "desk_conditions",
    "trigger_scan",
)
#: 事件号前缀(事件流行尾原样 · 执行官放过时 `desk_act(op='pass', event_ref=…)` 带它 · 写口按行号认 · 前缀只是读法)
EVENT_REF_PREFIX: dict[str, str] = {
    TASK_ID: "pulse",
    "tactic_events": "tactic",
    "minute_watch": "tactic",
    "auction_panorama": "panic",
    "desk_wake": "panic",
    "desk_conditions": "tactic",
    "trigger_scan": "research",
}
#: 个别事件的前缀不随写方(主动出手时点的答法是 `initiative_answer` · 不走放过 ⇒ 前缀 `init#` 只作记号)
EVENT_REF_PREFIX_BY_EVENT: dict[str, str] = {"initiative_point": "init"}
#: 尾盘窗出清单的时刻(与 `desk_act.TAIL_CHECK_FROM` 14:45「仍有未答的再叫 · 机器记没答的」一前一后)
TAIL_WINDOW_FROM = time(14, 30)
#: 🔴 12-03 B-14(M114):尾盘窗「当天提名而全天没给买点」认的两种提名(主动出手时点那一条的 `act`)⇒ 清单里那一句
TAIL_NOMINATED_ACTS: dict[str, str] = {
    "wait": "答了等 · 条件没成立",
    "buy": "答了买 · 全天没下买单",
}
_BUY_ACTIONS = ("buy", "add", "add_50", "add_100", "conditional_buy")


def event_ref_of(task_id: str, event_id: int, event: str | None = None) -> str:
    """事件行 → 事件号(纯函数)· `pulse#<id>` 线 / 对象事件 · `tactic#<id>` 票事件 / 分钟盯盘 / 登记条件 ·
    `panic#<id>` 竞价表 · 恐慌格 · 恐慌仓补仓 · `research#<id>` 研究票点火 / 盘中催化 · `init#<id>` 主动出手时点."""
    pre = EVENT_REF_PREFIX_BY_EVENT.get(str(event or "")) or EVENT_REF_PREFIX.get(
        str(task_id), "tactic"
    )
    return f"{pre}#{int(event_id)}"


_SQL_HOLDINGS_ASOF = """
SELECT code, name FROM holdings
 WHERE account_id = 'main' AND COALESCE(quantity_shares, 0) > 0
   AND (closed_at IS NULL OR closed_at > %(t)s) AND (cycle_opened_at IS NULL OR cycle_opened_at <= %(t)s)
 ORDER BY code
"""
_SQL_HOLDING_LINES = """
SELECT DISTINCT ON (code) code, line_key FROM line_member_tick
 WHERE trade_date = %(d)s AND tick_ts <= %(t)s AND surface_reason = 'holding'
 ORDER BY code, tick_ts DESC
"""
#: 一个对象那一刻的成员票(原因词线按归属线 · 簇按成员表 `cluster_key` · 板块按 `board_keys` · 包 B2 第二段:簇 / 板块事件的
#:   成员原先一个都取不到 ⇒ 对成员票下的买入指令不算答了这条)· 与包 B1 `line_state_ruling.object_members` 同一个认法
_SQL_LINE_MEMBERS_ASOF = """
SELECT DISTINCT code FROM line_member_tick
 WHERE trade_date = %(d)s
   AND (line_key = %(k)s OR cluster_key = %(k)s OR %(k)s = ANY(COALESCE(board_keys, '{}')))
   AND tick_ts = (SELECT max(tick_ts) FROM line_member_tick
                   WHERE trade_date = %(d)s AND tick_ts <= %(t)s
                     AND (line_key = %(k)s OR cluster_key = %(k)s OR %(k)s = ANY(COALESCE(board_keys, '{}'))))
"""


def _tail_cutoff(trade_date: date) -> datetime:
    return datetime.combine(trade_date, TAIL_WINDOW_FROM, tzinfo=_BJ)


def _tail_data_cutoff(trade_date: date) -> datetime:
    """尾盘窗清单按哪一刻的线表排:**14:30 之前最后一拍**(截点 14:29:59 ⇒ 正常是 14:25 那一拍 · 集成评审 N6).

    清单在 14:30:00 ~ 14:30:30 就印给执行官,那时 14:30 这一拍线表还没落(读数作业约 14:30:50 才落)⇒ 印出的本来就是
    14:25 那拍;而 14:45 再叫 / 14:48:30 机器记未答重算时 14:30 那拍已在库里,原来按「≤ 14:30:00」取就换成了另一拍,
    清单可能变(他答的 5 条与被追问的 5 条不是同一份)。截点定在 14:30 之前 ⇒ 三处读到的都是同一拍、同一份清单。"""
    return _tail_cutoff(trade_date) - timedelta(seconds=1)


# rule:desk.tail_must_answer
def nominated_without_buypoint(
    conn: Any, trade_date: date, cut: datetime, held: Iterable[str] = ()
) -> list[dict[str, Any]]:
    """尾盘窗「当天提名而全天没给买点」那一栏(🔴 12-03 B-14 · M114 · 规格同一句由主会话改)= 当天主动出手时点**提名过**的票里
    到 `cut` 那一刻还没下过买入的:① 答了 `wait`、它登记的条件一条都没成立 ② 答了 `buy`、却一张买入指令都没下(全天没给到买点)
    ⇒ 问「要不要放到明天」(派工单 B2-5.1 · 包 D `desk_initiative.answers_of` + `desk_conditions.of_day` · 持仓那几只另在持仓一栏 ·
    不重复)。每只票带 `kinds`(`TAIL_NOMINATED_ACTS` 的键)。直接登记的条件 / 放过账 `buy_if` 的条件不进(行为表 M114 定的口径)。
    读不到 ⇒ 抛(调用方写缺 · 不当没有)."""
    from src.db.desk_conditions import of_day
    from src.db.desk_initiative import answers_of

    skip = {str(c) for c in held}
    conds = {int(c["condition_id"]): c for c in of_day(conn, trade_date)}
    out: dict[str, dict[str, Any]] = {}
    for a in answers_of(conn, trade_date):
        at = _bj(a.get("answered_at"))
        if at is None or at > cut:
            continue
        cids = [int(x) for x in (a.get("condition_ids") or [])]
        for pk in a.get("picks") or []:
            code = str((pk or {}).get("code") or "")
            act = str((pk or {}).get("act") or "")
            if not code or act not in TAIL_NOMINATED_ACTS or code in skip:
                continue
            mine = (
                [
                    conds[i]
                    for i in cids
                    if i in conds
                    and str((conds[i].get("target") or {}).get("key") or "") in (code, "")
                ]
                if act == "wait"
                else []
            )
            if any(c.get("status") == "met" and (_bj(c.get("met_at")) or cut) <= cut for c in mine):
                continue
            it = out.setdefault(
                code,
                {
                    "code": code,
                    "points": [],
                    "books": [],
                    "kinds": [],
                    "conditions": [],
                    "why": pk.get("why"),
                },
            )
            it["points"].append(str(a.get("point")))
            it["books"].append(str(pk.get("book")))
            if act not in it["kinds"]:
                it["kinds"].append(act)
            it["conditions"] += [
                {
                    "condition_id": c["condition_id"],
                    "text": c.get("text"),
                    "status": c.get("status"),
                }
                for c in mine
            ]
    if out:
        bought = {
            str(r["code"])
            for r in _rows(
                conn,
                "SELECT DISTINCT dd.code FROM desk_directives dd JOIN decisions x ON x.decision_id = dd.decision_id "
                "AND x.voided_at IS NULL WHERE dd.trade_date = %(d)s AND dd.code = ANY(%(c)s) AND dd.created_at <= %(t)s "
                "AND dd.action = ANY(%(acts)s)",
                {"d": trade_date, "c": sorted(out), "t": cut, "acts": list(_BUY_ACTIONS)},
            )
        }
        names = {
            str(r["code"]): r.get("name")
            for r in _rows(
                conn, "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": sorted(out)}
            )
        }
        for c in bought:
            out.pop(c, None)
        for c, it in out.items():
            it["name"] = names.get(c)
    return [out[c] for c in sorted(out)]


# rule:desk.tail_must_answer
@_replay_register("w2b.tail_window")
def build_tail_window(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """14:30 尾盘窗的必答清单(截至某一刻的纯函数 · 派工单 B2-5.1 · 规则 `desk.tail_must_answer`)只做三件事:
    **每只持仓**(去留与次日预期表)· **当天提名而全天没给买点的票**(`nominated_without_buypoint` · 要不要放到明天)·
    恐慌日的宽基留给 14:40(`panic_grid` 那一条 · 这里只写一句指路)。

    `as_of` 早于 14:30 ⇒ 空清单(还没到);晚于 ⇒ 清单不变:都按 14:30 那一刻认(14:30 印出 · 14:45 再叫 · 机器记没答的
    都对着同一份)。🪦 原先的「当下最强的 5 条线」一栏退场(做不了的线不该逼着逐条答 · 线的买点由买得到的买点与主动出手时点答)。"""
    cut = _tail_cutoff(trade_date)
    if as_of < cut:
        return {"wake_events": [], "holdings": [], "nominated": [], "notes": ["未到 14:30 尾盘窗"]}
    notes: list[str] = []
    data_cut = _tail_data_cutoff(trade_date)
    home = {
        str(r["code"]): str(r["line_key"] or "")
        for r in _rows(conn, _SQL_HOLDING_LINES, {"d": trade_date, "t": data_cut})
    }
    holds = [
        {
            "code": str(r["code"]),
            "name": r.get("name"),
            "line_key": home.get(str(r["code"])) or None,
        }
        for r in _rows(conn, _SQL_HOLDINGS_ASOF, {"t": cut})
    ]
    nominated: list[dict[str, Any]] = []
    try:
        with conn.transaction():
            nominated = nominated_without_buypoint(
                conn, trade_date, cut, [str(h["code"]) for h in holds]
            )
    except Exception as e:  # noqa: BLE001 · 提名读不到 ⇒ 这一栏空并写明(不当没有)
        notes.append(f"当天提名读不到({type(e).__name__}: {e!s:.60})⇒ 提名一栏缺")
    wake = {
        "event": "tail_window",
        "label": "尾盘窗",
        "object": {"kind": "tail", "key": f"tail#{trade_date:%Y%m%d}", "name": "尾盘窗"},
        "tick_ts": cut.isoformat(),
        "at": "14:30",
        "must_answer": True,
        "answer": answer_of("tail_window"),
        "rearm": "14:45 仍有未答的再叫一次",
        "holdings": holds,
        "nominated": [
            {
                "code": x["code"],
                "name": x.get("name"),
                "points": x["points"],
                "kinds": x.get("kinds") or [],
            }
            for x in nominated
        ],
        "summary": tail_window_text(holds, nominated)
        + (f"(缺:{' ‖ '.join(notes)})" if notes else ""),
    }
    return {"wake_events": [wake], "holdings": holds, "nominated": nominated, "notes": notes}


def tail_window_text(
    holds: Sequence[Mapping[str, Any]], nominated: Sequence[Mapping[str, Any]]
) -> str:
    """尾盘窗一句(纯渲染 · 只列对象 · 规则句在事件流的定点文案里)."""
    a = " · ".join(f"{h['code']}{h.get('name') or ''}" for h in holds) or "无持仓"
    b = (
        " · ".join(
            f"{x['code']}{x.get('name') or ''}(提名 {'/'.join(x.get('points') or [])} · "
            + " / ".join(TAIL_NOMINATED_ACTS.get(k, k) for k in (x.get("kinds") or ["wait"]))
            + ")"
            for x in nominated
        )
        or "没有"
    )
    return f"尾盘窗:持仓 {a}(留 / 减 / 清 + 明天的预期)‖ 当天提名而全天没给买点 {b}(放不放到明天)‖ 恐慌日宽基 → 14:40"


def _answered_codes_since(
    conn: Any, d: date, codes: Sequence[str], t0: datetime, t1: datetime, *, buy_only: bool
) -> bool:
    if not codes:
        return False
    # 🔴 #1017 评审 M2(W2b 改写时一度丢了 · 回修 7 补回):撤回 / 改挂掉的指令(`decisions.voided_at` 非空)不算「答了」
    sql = (
        "SELECT 1 FROM desk_directives dd JOIN decisions x ON x.decision_id = dd.decision_id "
        "AND x.voided_at IS NULL WHERE dd.trade_date = %(d)s AND dd.code = ANY(%(c)s) "
        "AND dd.created_at BETWEEN %(a)s AND %(b)s"
        + (" AND dd.action = ANY(%(acts)s)" if buy_only else "")
        + " LIMIT 1"
    )
    return bool(
        _rows(conn, sql, {"d": d, "c": list(codes), "a": t0, "b": t1, "acts": list(_BUY_ACTIONS)})
    )


def _passed_since(
    conn: Any,
    d: date,
    *,
    line_key: str | None,
    ref: str | None,
    codes: Sequence[str],
    t0: datetime,
    t1: datetime,
) -> bool:
    """执行官写的放过(`task_id` ≠ 线脉搏自己 · 写口可能把它改记 unexplained · 仍是回答)."""
    return bool(
        _rows(
            conn,
            "SELECT 1 FROM desk_pass_ledger WHERE trade_date = %(d)s AND task_id <> %(me)s "
            "AND created_at BETWEEN %(a)s AND %(b)s "
            f"AND {_PASS_ANSWERS_SQL} LIMIT 1",
            {"d": d, "me": TASK_ID, "a": t0, "b": t1, "lk": line_key, "ref": ref, "c": list(codes)},
        )
    )


def _tail_passed(
    conn: Any, d: date, *, key: str, line_key: str | None, t0: datetime, t1: datetime
) -> bool:
    """尾盘窗清单里这一个对象(一条线 / 一只持仓)有没有执行官写的放过 —— 只认**明确针对它**的行(集成评审 N12).

    `key` = 线键或持仓码:尾盘事件号指向它(`tail#YYYYMMDD:<key>` · 规格 §4 的写法 `event_ref='tail'` + `line_key` / `codes`
    落的就是这个号)算答过;线另认行上的线键就是这条线(14:30 之后对这条线的线事件写的放过也是对它的回答)。
    **只有票码交集不算**:持仓「留」的放过(`codes=[持仓码]`)不顺带把它所在的线算答过,线的放过(`codes` = 线成员)
    也不顺带把线内的持仓算答过(此前 `codes &&` 一并认 ⇒ 14:48:30 漏记那几条线)。"""
    return bool(
        _rows(
            conn,
            "SELECT 1 FROM desk_pass_ledger WHERE trade_date = %(d)s AND task_id <> %(me)s "
            "AND created_at BETWEEN %(a)s AND %(b)s "
            "AND (event_ref = %(ref)s OR (%(lk)s::text IS NOT NULL AND line_key = %(lk)s)) LIMIT 1",
            {
                "d": d,
                "me": TASK_ID,
                "a": t0,
                "b": t1,
                "ref": f"tail#{d:%Y%m%d}:{key}",
                "lk": line_key,
            },
        )
    )


def _insert_unexplained(
    conn: Any,
    d: date,
    *,
    line_key: str,
    ref: str,
    codes: Sequence[str],
    reason: str,
    readings: Mapping[str, Any],
    now: datetime,
) -> None:
    conn.execute(
        "INSERT INTO desk_pass_ledger (trade_date, task_id, line_key, event_ref, codes, kind, reason, readings, created_at) "
        "VALUES (%s, %s, %s, %s, %s, 'unexplained', %s, %s, %s)",
        (d, TASK_ID, line_key, ref, list(codes), reason, Jsonb(dict(readings)), now),
    )


#: 12-03 B-11(M086):按**写完那一刻**取窗与计时(`WRITTEN_AT_SQL`)· `pushed_at` 是带时区的时刻
_SQL_MUST_ANSWER = f"""
SELECT id, task_id, created_at, {WRITTEN_AT_SQL} AS pushed_at, analysis_layer AS al, data_layer AS dl
  FROM intraday_analysis
 WHERE date = %(d)s AND category = 'anomaly' AND task_id = ANY(%(tasks)s)
   AND analysis_layer->'wake'->>'must_answer' = 'true' AND {WRITTEN_AT_SQL} BETWEEN %(lo)s AND %(hi)s
 ORDER BY id
"""


def _event_codes_of_row(conn: Any, d: date, al: Mapping[str, Any], t1: datetime) -> list[str]:
    """一条必答事件的对象票:事件带的票 ∪(线 / 簇 / 板块事件)那一刻这个对象的成员 ∪(票 / 持仓事件)那只票本身."""
    wake = dict(al.get("wake") or {})
    obj = dict(wake.get("object") or {})
    got = {str(c) for c in (al.get("codes") or []) if c}
    got |= {str(c) for c in (obj.get("codes") or []) if c}
    if obj.get("kind") in ("stock", "holding") and obj.get("key"):
        got.add(str(obj["key"]))
    lk = str(al.get("line_key") or obj.get("line_key") or "")
    if obj.get("kind") in ("line", "cluster", "board") and lk:
        got |= {
            str(m["code"]) for m in _rows(conn, _SQL_LINE_MEMBERS_ASOF, {"d": d, "k": lk, "t": t1})
        }
    return sorted(got)


def wake_object_codes(
    conn: Any, d: date, al: Mapping[str, Any], t1: datetime
) -> tuple[list[str], str | None]:
    """一条必答事件 ⇒ (对象票, 对象 / 线键)(必答台账与机器记未解释同一个取法)."""
    obj = dict((al.get("wake") or {}).get("object") or {})
    lk = str(al.get("line_key") or obj.get("line_key") or "") or None
    return _event_codes_of_row(conn, d, al, t1), lk


#: 持仓的事 / 恐慌仓:答法不止买入(减 / 留 / 清 / 补都算答了)· 其余必答只认买入指令或放过
_ANY_DIRECTIVE_KINDS = frozenset({"holding"})


# rule:desk.initiative_points
# rule:holding.underperform_peers
# rule:holding.positive_events
# rule:desk.pass_must_record
def answered_at(
    conn: Any,
    d: date,
    al: Mapping[str, Any],
    *,
    ref: str,
    codes: Sequence[str],
    line_key: str | None,
    t0: datetime,
    t1: datetime,
    event: str | None = None,
) -> tuple[datetime | None, str | None]:
    """一条必答在 [t0, t1] 里最早的回答 ⇒ (时刻, 拿什么答的 `directive` / `pass`) · 没答 ⇒ (None, None).

    回答 = 对象票上未作废的指令(持仓的事任一方向 · 其余只认买入侧)∪ 执行官写的放过(同对象键 / 同事件号 / 票码有交集)。
    🔴 包 B2:原先一律只认买入指令 ⇒ 持仓「该强不强」答「减」(卖出指令)会被记成未解释。"""
    kind = str(((al.get("wake") or {}).get("object") or {}).get("kind") or "")
    if event == "initiative_point":
        # 包 B2 第二段(B2-4.2):主动出手时点的答法是 `desk_act(op='initiative_answer')`(包 D)· 不认指令 / 放过
        from src.db.desk_initiative import POINT_SESSION, answers_of, unanswered

        pt = str(((al.get("wake") or {}).get("object") or {}).get("point") or "")
        if pt not in POINT_SESSION or pt in unanswered(conn, d, POINT_SESSION[pt], t1):
            return None, None
        ats = [
            t
            for a in answers_of(conn, d)
            if str(a.get("point")) == pt and (t := _bj(a.get("answered_at"))) is not None
        ]
        return (min(ats) if ats else t1), "initiative_answer"
    best: tuple[datetime | None, str | None] = (None, None)
    if codes:
        sql = (
            "SELECT min(dd.created_at) AS t FROM desk_directives dd JOIN decisions x ON x.decision_id = dd.decision_id "
            "AND x.voided_at IS NULL WHERE dd.trade_date = %(d)s AND dd.code = ANY(%(c)s) "
            "AND dd.created_at BETWEEN %(a)s AND %(b)s"
            + ("" if kind in _ANY_DIRECTIVE_KINDS else " AND dd.action = ANY(%(acts)s)")
        )
        got = _rows(
            conn, sql, {"d": d, "c": list(codes), "a": t0, "b": t1, "acts": list(_BUY_ACTIONS)}
        )
        t = _bj((got[0] if got else {}).get("t"))
        if t is not None:
            best = (t, "directive")
    got = _rows(
        conn,
        "SELECT min(created_at) AS t FROM desk_pass_ledger WHERE trade_date = %(d)s AND task_id <> %(me)s "
        "AND created_at BETWEEN %(a)s AND %(b)s "
        f"AND {_PASS_ANSWERS_SQL}",
        {"d": d, "me": TASK_ID, "a": t0, "b": t1, "lk": line_key, "ref": ref, "c": list(codes)},
    )
    t = _bj((got[0] if got else {}).get("t"))
    if t is not None and (best[0] is None or t < best[0]):
        best = (t, "pass")
    if SCOPE_NO_ROOM in set((al.get("wake") or {}).get("scope") or ()):
        t = no_room_answered_at(conn, d, t0, t1, line_key=line_key, codes=codes)
        if t is not None and (best[0] is None or t < best[0]):
            best = (t, "no_room")
    return best


#: 「今天装不下」一句答完之后到哪一刻还算数:这之间有过成交(持仓变了)⇒ 之后再推的装不下要重答
_SQL_NO_ROOM_PASSES = """
SELECT p.created_at AS t,
       EXISTS (SELECT 1 FROM desk_directives dd
                WHERE dd.trade_date = %(d)s AND dd.fill_status = 'filled'
                  AND dd.filled_at > p.created_at AND dd.filled_at <= %(a)s)
    OR EXISTS (SELECT 1 FROM decisions x
                WHERE x.decision_class = 'execution' AND x.actually_executed IS TRUE AND x.voided_at IS NULL
                  AND x.created_at > p.created_at AND x.created_at <= %(a)s) AS changed
  FROM desk_pass_ledger p
 WHERE p.trade_date = %(d)s AND p.task_id <> %(me)s AND p.kind = 'no_room' AND p.created_at <= %(b)s
   AND ((%(lk)s::text IS NOT NULL AND p.line_key = %(lk)s) OR p.codes && %(c)s::text[])
 ORDER BY p.created_at
"""


def no_room_answered_at(
    conn: Any,
    d: date,
    t0: datetime,
    t1: datetime,
    *,
    line_key: str | None = None,
    codes: Sequence[str] = (),
) -> datetime | None:
    """一条「今天装不下」的必答(推出于 t0)在 t1 之前算不算答了 ⇒ 答了的时刻 · 没答 ⇒ None(12-03 B-3 ②).

    答法只要一句「换不换仓」(放过账 `kind='no_room'` · 不逐条写):[t0, t1] 里写的那一句 ⇒ 写下那一刻;t0 之前写的那一句,
    只要它之后到 t0 没有过成交(指令成交 · 成交回报 = 持仓变了)⇒ 推出那一刻就算答了(同一拍与之后到持仓变化前都认)。
    🔴 评审 events S4(12-04 主会话裁定):一句只盖**这个对象**(同一线键 ∨ 同一只票)—— 新对象的「装不下」照样必答
    (执行官要逐个对象考虑换不换仓 · 设计稿 5.4 ⑤)。"""
    rows = _rows(
        conn,
        _SQL_NO_ROOM_PASSES,
        {"d": d, "me": TASK_ID, "a": t0, "b": t1, "lk": line_key, "c": list(codes)},
    )
    after = [t for r in rows if (t := _bj(r.get("t"))) is not None and t >= t0]
    if after:
        return min(after)
    if any((_bj(r.get("t")) or t0) < t0 and not r.get("changed") for r in rows):
        return t0
    return None


# rule:desk.tail_must_answer
# rule:desk.pass_must_record
def check_unexplained(
    conn: Any, d: date, now: datetime, *, close_at: datetime | None = None
) -> list[dict[str, Any]]:
    """必答事件推出满 `PASS_EXPLAIN_MIN` 分钟、这个对象(或这只票)既无指令也无放过 ⇒ 放过账记一行 `unexplained`(每条只记一次).

    必答 = 事件行 `wake.must_answer = true` 且事件名可能必答(`must_answer_capable` · 无条件必答 ∪ 条件必答对上范围的);
    可不答 / 进定时一页的事件不记(有没有被看见由机会账的 `unseen` 一栏体现)。只核「窗刚满」那一段(满 10 分钟 ~ 再晚 30 分钟)。
    🔴 包 B2(台账 #1354 · 派工单 B2-7.2):只认**推出时离本场收工至少 `PASS_EXPLAIN_MIN` 分钟**的必答(`attention_budget.counts_for_unexplained`);
    收盘前最后那几分钟才推出的 = 「收盘拍 · 交下一场」,不记未解释(由下一场开场材料带出 · 下午场的交当晚复盘只读)。
    `close_at` 给了 = 时段收盘补核:核这一时段最后 40 分钟落行、留够了作答时间而到此刻仍没答的(已记过的按事件号跳过)。
    回答的认法 = `answered_at`(持仓的事任一方向的指令都算 · 其余认买入指令或放过)。"""
    from src.fetch.attention_budget import counts_for_unexplained

    out: list[dict[str, Any]] = []
    span = timedelta(minutes=PASS_EXPLAIN_MIN + PASS_CHECK_SPAN_MIN)
    rows = _rows(
        conn,
        _SQL_MUST_ANSWER,
        {
            "d": d,
            "tasks": list(MUST_ANSWER_TASKS),
            "lo": (close_at - span) if close_at else now - span,
            "hi": now if close_at else now - timedelta(minutes=PASS_EXPLAIN_MIN),
        },
    )
    for r in rows:
        al = dict(r.get("al") or {})
        wake = dict(al.get("wake") or {})
        ev = str(wake.get("event") or al.get("event_type") or "")
        if not must_answer_capable(ev):
            continue
        ref = event_ref_of(str(r["task_id"]), int(r["id"]), ev)
        # 12-03 B-11(M086):从事件写完那一刻起算(10:03 开跑、10:03:40 写完 ⇒ 10:13:40 才满 10 分钟)
        t0 = _bj(r.get("pushed_at")) or _bj(r["created_at"]) or now
        if not counts_for_unexplained(t0):
            continue  # 收盘拍 · 交下一场(#1354 · 不记未解释)
        if _rows(
            conn,
            "SELECT 1 FROM desk_pass_ledger WHERE trade_date = %(d)s AND task_id = %(me)s "
            "AND event_ref = %(ref)s LIMIT 1",
            {"d": d, "me": TASK_ID, "ref": ref},
        ):
            continue
        obj = dict(wake.get("object") or {})
        t1 = now if close_at else t0 + timedelta(minutes=PASS_EXPLAIN_MIN)
        codes, lk = wake_object_codes(conn, d, al, t1)
        if answered_at(conn, d, al, ref=ref, codes=codes, line_key=lk, t0=t0, t1=t1, event=ev)[0]:
            continue
        name = al.get("name") or obj.get("name") or lk or (codes[0] if codes else "?")
        _insert_unexplained(
            conn,
            d,
            line_key=lk or (codes[0] if codes else str(obj.get("key") or "?")),
            ref=ref,
            codes=codes,
            reason=(
                f"必答事件「{EVENT_CN.get(ev, wake.get('label') or ev)}」({name})"
                + (
                    f"推出后到 {close_at:%H:%M} 收盘既无买入指令也无放过记录(收盘补核"
                    if close_at
                    else f"推出后 {PASS_EXPLAIN_MIN} 分钟内既无买入指令也无放过记录("
                )
                + "机器记 · DEC-338 · 必答不是必买)"
            ),
            readings=dict((r.get("dl") or {}).get("trigger") or {}),
            now=now,
        )
        out.append({"event": ref, "line_key": lk, "codes": codes})
    return out


# rule:desk.tail_must_answer
def tail_unanswered(conn: Any, d: date, now: datetime) -> dict[str, Any]:
    """尾盘窗清单里到此刻还没答的(只读 · 事件流 14:45 再叫与机器记没答共用)· 返 {lines, holdings, targets}."""
    tw = build_tail_window(conn, d, now)
    cut = _tail_cutoff(d)
    todo_nom: list[dict[str, Any]] = []
    for x in tw.get("nominated") or []:
        if _answered_codes_since(conn, d, [x["code"]], cut, now, buy_only=True) or _tail_passed(
            conn, d, key=x["code"], line_key=None, t0=cut, t1=now
        ):
            continue
        todo_nom.append(x)
    todo_holds: list[dict[str, Any]] = []
    for h in tw["holdings"]:
        if _answered_codes_since(conn, d, [h["code"]], cut, now, buy_only=False) or _tail_passed(
            conn, d, key=h["code"], line_key=None, t0=cut, t1=now
        ):
            continue
        todo_holds.append(h)
    return {"nominated": todo_nom, "holdings": todo_holds, "targets": tw}


# rule:desk.tail_must_answer
# rule:desk.late_confirm
def check_tail_unanswered(conn: Any, d: date, now: datetime) -> list[str]:
    """14:45 起(`desk_act.TAIL_CHECK_FROM`),尾盘窗清单里还没答的提名票 / 持仓 ⇒ 放过账各记一行 `unexplained`
    (`event_ref='tail#YYYYMMDD:<票码>'` · 每个对象一天一行)· 返本拍新记的对象."""
    from src.db.desk_act import TAIL_CHECK_FROM, TAIL_PASS_LINE_KEY, TAIL_PASS_REF

    if now.strftime("%H:%M") < TAIL_CHECK_FROM:
        return []
    todo = tail_unanswered(conn, d, now)
    ref0 = f"{TAIL_PASS_REF}#{d:%Y%m%d}"
    have = {
        str(r["event_ref"])
        for r in _rows(
            conn,
            "SELECT event_ref FROM desk_pass_ledger WHERE trade_date = %(d)s AND task_id = %(me)s "
            "AND event_ref LIKE %(p)s",
            {"d": d, "me": TASK_ID, "p": ref0 + ":%"},
        )
    }
    out: list[str] = []
    for x in todo["nominated"]:
        ref = f"{ref0}:{x['code']}"
        if ref in have:
            continue
        _insert_unexplained(
            conn,
            d,
            line_key=TAIL_PASS_LINE_KEY,
            ref=ref,
            codes=[x["code"]],
            reason=(
                f"尾盘窗必答:当天提名的 {x['code']}{x.get('name') or ''}(提名 {'/'.join(x.get('points') or [])})"
                f"全天没给买点,到 {now:%H:%M} 既无买入指令也无「放到明天 / 不要了」一句(机器记 · 必答不是必买)"
            ),
            readings={},
            now=now,
        )
        out.append(x["code"])
    for h in todo["holdings"]:
        ref = f"{ref0}:{h['code']}"
        if ref in have:
            continue
        _insert_unexplained(
            conn,
            d,
            line_key=h.get("line_key") or TAIL_PASS_LINE_KEY,
            ref=ref,
            codes=[h["code"]],
            reason=f"尾盘窗必答:持仓 {h['code']} 到 {now:%H:%M} 既无留 / 减 / 清的指令也无一句(机器记 · 必答不是必卖)",
            readings={},
            now=now,
        )
        out.append(h["code"])
    return out


#: 两个时段的收盘时刻(收盘补核用 · 上午 11:30 · 下午 15:00)
SESSION_CLOSE_AM = time(11, 30)
SESSION_CLOSE_PM = time(15, 0)
#: 收盘补核那一拍的时刻:战术事件上午最后一拍 11:32 / 下午 14:57 之后(补核要盖住它们落的必答事件 · 判据五件见种子)
CLOSE_CHECK_AM = time(11, 35)
CLOSE_CHECK_PM = time(15, 2)
#: 上面两个时刻拆成的时 / 分整数 —— 只给下面两个作业的装饰器用。装饰器里写 `CLOSE_CHECK_AM.hour` 这种取属性的写法,
#: 静态读作业时刻的工具解析不出来(守卫 `test_job_source::test_no_live_cron_job_has_unresolved_timing`),所以要顶层整数常量;
#: 与上面两个时刻必须同值(本文件末尾导入期断言 + 用例钉)。改时刻 ⇒ 两处一起改。
_CLOSE_CHECK_AM_HOUR = 11
_CLOSE_CHECK_AM_MINUTE = 35
_CLOSE_CHECK_PM_HOUR = 15
_CLOSE_CHECK_PM_MINUTE = 2
if (
    CLOSE_CHECK_AM.hour,
    CLOSE_CHECK_AM.minute,
) != (_CLOSE_CHECK_AM_HOUR, _CLOSE_CHECK_AM_MINUTE) or (
    CLOSE_CHECK_PM.hour,
    CLOSE_CHECK_PM.minute,
) != (
    _CLOSE_CHECK_PM_HOUR,
    _CLOSE_CHECK_PM_MINUTE,
):
    raise RuntimeError(
        "line_pulse · 收盘补核的时 / 分整数与 CLOSE_CHECK_AM / _PM 不同值(两处要一起改)"
    )


def session_close_of(t: time) -> time | None:
    """此刻刚收的是哪一场(纯函数):11:30 ~ 13:00 ⇒ 上午场 · 15:00 之后 ⇒ 下午场 · 其余 ⇒ None(不在收盘后)."""
    if SESSION_CLOSE_AM <= t < time(13, 0):
        return SESSION_CLOSE_AM
    if t >= SESSION_CLOSE_PM:
        return SESSION_CLOSE_PM
    return None


def run_close_check(now: datetime | None = None) -> dict[str, Any]:
    """时段收盘补核(W2b 回修 3):收盘前最后 10 分钟落行的必答事件到收盘仍没答 ⇒ 放过账记 `unexplained`(作业层 · 本函数提交)."""
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    n = now or now_cn()
    close = session_close_of(n.time())
    if close is None:
        return {"skipped": "not_after_close"}
    d = n.date()
    close_at = datetime.combine(d, close, tzinfo=_BJ)
    session = "am" if close == SESSION_CLOSE_AM else "pm"
    budget: dict[str, Any] | None = None
    with db_session() as conn:
        got = check_unexplained(conn, d, n, close_at=close_at)
        conn.commit()
        # 包 B2(派工单 B2-7.3):收盘补核之后落这一场的注意力预算读数(只是读数 · 失败只少这一行)
        try:
            from src.fetch.attention_budget import write_session

            with conn.transaction():
                budget = write_session(conn, d, session, n)
            conn.commit()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"{TASK_ID} · 注意力预算读数没落 · {type(e).__name__}: {e!s:.150}")
    note_receipt(
        rows_written=len(got) + (1 if budget is not None else 0),
        covers_date=d,
        degraded=budget is None,
        source="intraday_analysis(必答事件)· desk_directives · desk_pass_ledger",
    )
    logger.info(f"{TASK_ID} · {close:%H:%M} 收盘补核 · 记未解释 {len(got)} 条")
    out: dict[str, Any] = {"close": f"{close:%H:%M}", "unexplained": got}
    if budget is not None:
        out["attention"] = {
            k: budget.get(k)
            for k in ("n_must", "n_answered", "n_unexplained", "n_handover", "n_pending")
        }
    return out


@scheduled_job(
    trigger="cron",
    operation="line_pulse_close_am",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=_CLOSE_CHECK_AM_HOUR,
    minute=_CLOSE_CHECK_AM_MINUTE,
)
def job_line_pulse_close_am() -> dict[str, Any]:
    """交易日 11:35 · 上午场收盘补核必答事件(战术事件最后一拍 11:32 之后)· W2b 回修 3."""
    return run_close_check()


@scheduled_job(
    trigger="cron",
    operation="line_pulse_close_pm",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=_CLOSE_CHECK_PM_HOUR,
    minute=_CLOSE_CHECK_PM_MINUTE,
)
def job_line_pulse_close_pm() -> dict[str, Any]:
    """交易日 15:02 · 下午场收盘补核必答事件(战术事件 / 分钟盯盘最后一拍 14:57 之后)· W2b 回修 3."""
    return run_close_check()


@scheduled_job(
    trigger="cron",
    operation="line_pulse",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-14",
    minute="3-58/5",
    second=30,
)
def job_line_pulse() -> dict[str, Any]:
    """每 5 分钟(:03 档 30 秒)· 线事件补发 · 核未解释 · 核尾盘未答 · 摘要行(读 `line_tick_5min` · DEC-338 W2b · 0-LLM)."""
    return run_line_pulse()


@scheduled_job(
    trigger="cron",
    operation="line_pulse_tick",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-14",
    minute="*",
    second="*/15",
    max_instances=1,
    coalesce=True,
)
def job_line_pulse_tick() -> dict[str, Any]:
    """交易日 09:31 ~ 11:34 · 13:00 ~ 14:59 每 15 秒 · 读数作业那一拍提交之后立刻出线事件(落库即发 · 包 B2 · 0-LLM)."""
    return run_line_pulse_tick()


# ══ 留给后面的包删(文件集之外还有人 import · WO-W2b「边界」· 本模块自己已不用)═════════════
#
# 读方(2026-11-24 现查 `git grep -w` · src / scripts):`scripts/desk/desk_events.py`(`STATE_CN` · 读旧行);
# 原「作战计划 → 授权线」那个纯函数随线级授权退场已删(DEC-338 · 2026-11-24 清旧名字收口 · 唯一调用方早已删);
# 下面其余的(`_u` · `_z` · `intraday_clusters` · `line_seeds` · `names_related` · `merge_lines` · `_line_seeds` ·
# `line_expand_members` · `line_expand_codes`)模块外已无生产调用方,只互相调;`merge_lines` 原登在规则
# `line.one_stock_one_source` 的 enforced_at,2026-11-24 清旧名字收口已连同 DEC §1.6 一起摘掉(函数本体留给后面的包删)。

#: 旧态 → 读法(旧行 surge / diverge / fade / confirm · `ebb` = 10-26 前的旧键)
STATE_CN = {
    "surge": "15 分钟扩散",
    "diverge": "15 分钟分歧",
    "fade": "15 分钟转弱",
    "ebb": "15 分钟转弱",
    "quiet": "平",
    "confirm": "确认",
    **EVENT_CN,
}
_STATE_CN = STATE_CN


def _u(snap: dict[str, Any] | None) -> set[str]:
    return {c for c, v in ((snap or {}).get("codes") or {}).items() if (v or {}).get("st") == "U"}


def _z(snap: dict[str, Any] | None) -> set[str]:
    return {c for c, v in ((snap or {}).get("codes") or {}).items() if (v or {}).get("st") == "Z"}


def intraday_clusters(snap: dict[str, Any] | None) -> dict[str, set[str]]:
    """快照票级认线 → {簇名: 成员(封 ∪ 炸)}(纯函数 · 一票一源)."""
    out: dict[str, set[str]] = {}
    for c, name in ((snap or {}).get("cluster_of") or {}).items():
        if name:
            out.setdefault(str(name), set()).add(str(c))
    return out


def line_seeds(
    auth: dict[str, dict[str, Any]],
    night_clusters: list[dict[str, Any]],
    homes: dict[str, Any] | None = None,
) -> dict[str, set[str]]:
    """授权线 `mainline:<id>` → 昨夜主线页同 id 簇的成员(纯函数 · 留给后面的包删)."""
    from src.analytics.line_scale import line_cluster_ids
    from src.db.line_key import _hits

    by_cid: dict[int, set[str]] = {}
    for c in night_clusters or []:
        cid = c.get("cluster_id")
        if cid is None:
            continue
        if homes is None:
            by_cid[int(cid)] = _hits(c)
        else:
            ck = str(c.get("cluster_key") or "")
            by_cid[int(cid)] = {x for x, h in homes.items() if h.cluster_key == ck}
    out: dict[str, set[str]] = {}
    for k, v in auth.items():
        if not v.get("authorized"):
            continue
        got = [by_cid[x] for x in line_cluster_ids(k, v.get("cluster_ids")) if x in by_cid]
        if got:
            out[k] = set().union(*got)
    return out


_NAME_SPLIT = re.compile(
    r"[/／·、+＋|｜,，;；&()（）]+"
)  # 全角 · 、,() 一律转义(铁律 38 / 10-18 全角守卫)


def names_related(line_name: str, cluster_name: str) -> bool:
    """线名与盘中簇名相关(纯函数):去空白后互为子串,或线名拆出的词(≥2 字)出现在簇名里."""
    a = re.sub(r"\s+", "", line_name or "")
    b = re.sub(r"\s+", "", cluster_name or "")
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    toks = (re.sub(r"\s+", "", x) for x in _NAME_SPLIT.split(line_name or ""))
    return any(len(x) >= 2 and x in b for x in toks)


def merge_lines(
    auth: dict[str, dict[str, Any]],
    clusters: dict[str, set[str]],
    cur: dict[str, Any] | None,
    stitch: Any,
    seeds: dict[str, set[str]] | None = None,
) -> dict[str, dict[str, Any]]:
    """已退役的授权线(DEC-338)∪ 盘中簇(纯函数 · 2026-11-24 现查零生产调用方 · 规则 `line.one_stock_one_source` 的执行点已在 `ff14ab49a` 摘掉 · 函数本体留给后面的包删)."""
    lines = {k: {**v, "codes": set(v["codes"]), "clusters": []} for k, v in auth.items()}
    up_now = _u(cur)
    active = up_now | _z(cur)
    seed = {k: set((seeds or {}).get(k) or ()) for k in lines}
    cl_of = {str(c): str(n) for c, n in ((cur or {}).get("cluster_of") or {}).items() if n}
    temp_keys = {
        str(e.get("name")): str(e.get("key"))
        for e in (cur or {}).get("temp_clusters") or []
        if isinstance(e, dict) and e.get("name") and e.get("key")
    }

    def _claims(k: str, name: str, mem: set[str]) -> bool:
        if set(auth[k]["codes"]) & mem:
            return True
        hit = len(seed[k] & mem)
        return hit > 0 and (
            2 * hit > len(mem) or names_related(str(auth[k].get("name") or ""), name)
        )

    for name, mem in clusters.items():
        host = next(
            (k for k, v in lines.items() if v.get("authorized") and _claims(k, name, mem)), None
        )
        if host is not None:
            lines[host]["codes"] |= mem
            lines[host]["clusters"].append(name)
            continue
        if len(mem & up_now) < PULSE_NEW_LINE_MIN_UP:
            continue
        reason_key = temp_keys.get(name) or (name if name.startswith("reason:") else None)
        key = stitch(name, mem) or reason_key or f"intraday:{name}"
        ln = lines.setdefault(
            key,
            {
                "name": name.split(":", 1)[1] if name.startswith("reason:") else name,
                "codes": set(),
                "listed": set(),
                "bench": [],
                "authorized": False,
                "clusters": [],
            },
        )
        ln["codes"] |= mem
        ln["clusters"].append(name)
    for k, v in lines.items():
        if v.get("authorized"):
            own = set(v["clusters"])
            v["codes"] |= {c for c in seed[k] & active if not cl_of.get(c) or cl_of[c] in own}
    return lines


def _line_seeds(conn: Any, auth: dict[str, dict[str, Any]], d: date) -> dict[str, set[str]]:
    """读昨夜主线页 → `line_seeds`(留给后面的包删)· 读不到 ⇒ 空."""
    if not any(str(k).startswith("mainline:") for k in auth):
        return {}
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date, cluster_id, cluster_key, cluster_name, labels, n_up, hit_codes FROM market_mainline_daily "
                "WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date < %s)",
                (d,),
            )
            prev = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 主线页读失败(昨夜种子为空)· {type(e).__name__}: {e!s:.100}")
        return {}
    from src.db.line_key import _hits, load_line_homes

    univ: set[str] = set()
    for c in prev:
        univ |= _hits(c)
    homes = load_line_homes(conn, prev, sorted(univ))
    return line_seeds(auth, prev, homes if homes is not None else {})


def stitch_score(r: dict[str, Any], p: dict[str, Any]) -> tuple[int, float] | None:
    """跨日缝合打分(`market_mainline_daily.stitch_score` 原样转出 · 签名不改 · W2a 认线用同一把尺)."""
    from src.fetch.market_mainline_daily import stitch_score as _score

    return _score(r, p)


def _stitcher(conn: Any, d: date) -> Any:
    """盘中簇 → 最近数据日市场主线 key(`stitch_score` 同一把尺)· 读不到 ⇒ 恒 None(留给后面的包删 · 认线归 W2a)."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT cluster_id, cluster_name, leader_code, hit_codes FROM market_mainline_daily "
                "WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date < %s)",
                (d,),
            )
            prev = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 主线页读失败(盘中新线不缝)· {type(e).__name__}: {e!s:.100}")
        prev = []

    def _f(name: str, mem: set[str]) -> str | None:
        r = {"cluster_name": name, "hit_codes": sorted(mem), "leader_code": None}
        best: tuple[tuple[int, float], Any] | None = None
        for p in prev:
            sc = stitch_score(r, p)
            if (
                sc is not None
                and p.get("cluster_id") is not None
                and (best is None or sc > best[0])
            ):
                best = (sc, p["cluster_id"])
        return f"mainline:{best[1]}" if best else None

    return _f


def line_expand_members(conn: Any, d: date) -> dict[str, dict[str, Any]]:
    """旧「确认」事件的扩容成员 → {code: {line_key, line_name}}(留给后面的包删 · 确认事件已退 ⇒ 新日子恒空 · 读旧行照读)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT data_layer->'expand_codes' AS e, analysis_layer->>'line_key' AS k, analysis_layer->>'name' AS nm "
            "FROM intraday_analysis WHERE task_id = %s AND category = 'anomaly' AND date = %s "
            "AND analysis_layer->>'state' = 'confirm' ORDER BY id",
            (TASK_ID, d),
        )
        out: dict[str, dict[str, Any]] = {}
        for r in cur.fetchall():
            for c in r.get("e") or []:
                if c:
                    out.setdefault(str(c), {"line_key": r.get("k"), "line_name": r.get("nm")})
    return out


def line_expand_codes(conn: Any, d: date) -> set[str]:
    """`line_expand_members` 的码集合(留给后面的包删)."""
    return set(line_expand_members(conn, d))


# 🪦 DEC-338 最后一轮清扫:四个调用即抛的占位(`expand_members` / `topup_expand` / `summary_front` /
#    `confirm_rearm_step`)连登记表执行点一起删(W2b 起没有任何人调)。


__all__ = [
    "ANSWERS",
    "ANSWER_DIGEST",
    "ANSWER_EACH",
    "ANSWER_MAY",
    "ANSWER_MUST",
    "ANSWER_READ",
    "DIGEST_EVENTS",
    "EVENT_CN",
    "EVENT_WRITERS",
    "LINE_EVENTS",
    "LINE_TICK_POLL_S",
    "MAY_SKIP_EVENTS",
    "MUST_ANSWER_CASES",
    "MUST_ANSWER_EVENTS",
    "MUST_ANSWER_TASKS",
    "MUST_READ_EVENTS",
    "RETIRED_EVENTS",
    "SCOPED_MUST_ANSWER",
    "SCOPES",
    "STATE_CN",
    "TASK_ID",
    "answer_of",
    "answered_at",
    "no_room_answered_at",
    "merge_rejudge_events",
    "entry_classes_of",
    "entry_fit_classes",
    "playbook_books",
    "book_on",
    "SCOPE_CONTRA_BOOK",
    "WAKE_ENTRY_CLASSES",
    "ENTRY_CLASS_BY_NO",
    "NO_ROOM_ANSWER",
    "NO_ROOM_LABEL",
    "SCOPE_NO_ROOM",
    "emit_new_events",
    "is_listed",
    "job_line_pulse_tick",
    "latest_beat",
    "must_answer_capable",
    "poll_emit_at",
    "run_line_pulse_tick",
    "wake_object_codes",
    "board_tops",
    "build_line_events",
    "build_tail_window",
    "check_tail_unanswered",
    "check_unexplained",
    "event_ref_of",
    "tail_unanswered",
    "detect_board_rises",
    "detect_tick_events",
    "front_members",
    "job_line_pulse",
    "job_line_pulse_close_am",
    "job_line_pulse_close_pm",
    "line_cells",
    "line_expand_codes",
    "line_expand_members",
    "merge_lines",
    "new_broken_15m",
    "run_close_check",
    "run_line_pulse",
    "session_close_of",
    "stitch_score",
    "wake_event",
    "wake_key",
]
