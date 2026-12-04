"""战术事件识别(DEC-283 S4 · 2026-10-12)· 0-LLM 盘中 job:**程序算事件、执行官判成立**.

## 它做什么(一句话)

交易日盘中每 5 分钟,对**盯盘面(`line_member_tick` 最新一拍的票)∪ 持仓**逐只读 1 分钟 bar(+ 日线上下文 + 09:25:40 竞价全景),
按蓝图 §11.2 的 ①~④ 买法(现行六种 · DEC-300 B-3;⑤ 锁仓回封由 ① 事件的 `reseal` 态覆盖)+ D4 卖出纪律算六类**机械事件**,落 `intraday_analysis(task_id='tactic_events')`,
由 `scripts/desk/desk_events.py` 读成 `TACTIC …` 事件行唤醒作战台执行官。

🔴 **事件 = 机械条件已满足的提示,不是指令**。执行官把它对到剧本哪一条再决定(K6 引用式五件套照旧);
本 job **永不产判断、永不下单、不推飞书新卡**(红线 8 · DEC-171 · 载体收敛:执行官看到再决定发不发指令)。

| # | 事件 `event_type` | 对象 | 状态 `state`(同票同类当天只推一次 · 状态变化再推) |
|---|---|---|---|
| ① | `leader_divergence` 龙头分歧 | 盯盘面成员(线内龙头 = 成员表角色 `leader` ∪ 线表 `leader_code`) | `blowup` 盘中炸板 · `reseal` 炸板后回封 · `absorb` 回踩支撑后承接 |
| ② | `lps_pullback` 首板后缩量回踩(维科夫 LPS)| 近 1~10 日有放量真封首板(非一字) | `hold` 缩量回踩到点火位上方且不破 · `broken` 盘中跌破点火位 |
| ③ | `spring` 弱转强(维科夫 Spring)| 昨日断板 / 首阴 | `reclaim` 下探不破昨低且 30 分钟内收回 · `broken` 跌破昨低 · `timeout` 10:00 前没收回 |
| ④ | `tail_confirm` 尾盘确认 | 盯盘面 ∪ 持仓(14:30 后)| `confirm` 站稳 · `sneak` 14:45 后 3 分钟急拉(尾盘偷袭) |
| ⑤ | `sow_break` 放量破位(维科夫 SOW)| 盯盘面 ∪ 持仓 | `<关键位名>[+…]` 已放量跌破的关键位集合(只增不减 · 关键位 = 止损 · 点火位 · 昨低 · 20 日前低) |
| ⑥ | `auction_miss` 竞价不及预期 | 持仓(持仓剧本 `auction.miss`)| `miss` |
| ⑦ | `first_seal` 线内龙头首封 | 线内龙头 | `sealed` 当天第一次封板(还没炸过) |
| ⑧ | `breakout` 突破起步 | 盯盘面 ∪ 持仓 | `platform` / `prev_high` 放量突破日内平台或昨日最高、未封板 |

🔴 W2b(DEC-338 · 2026-11-23):对象从「清单 ∪ 梯队 ∪ 盯盘面线成员 ∪ 持仓」改成「盯盘面(`line_member_tick` 最新一拍)∪ 持仓」;
判据常量一个不改。事件出事件流时映射成 W0-SPEC §1.8 的名字(`wake_name`);答法一律按叫醒面名单 `line_pulse.answer_of`
(包 B2:龙头首封 · 龙头回封这类做不了的买法只进定时一页 · 买点形态在打法表候选池 / 持仓簇里买得到才必答 · 持仓的放量破位 /
竞价不及是必读)。另给成员表一个「截至某一刻」的形态读口 `forms_asof(conn, trade_date, as_of, codes)`(只读库)。

🔴 全盘复盘 12-03 B-5 / B-12:**形态圈**(`form_circle` · 分钟盯盘摘要行 `circle.codes`)的票不再逐只取 1 分钟线 —— 用分钟盯盘同一份
分钟快照拼成分钟线(`minute_forms.bars_from_series`);买点那几类叫醒(承接 `absorb_held` · 弱转强 `weak_to_strong` · 突破 `breakout_start` ·
趋势回踩 `trend_pullback` · 逆向止跌 `contra_stop_fall` = `minute_forms.MINUTE_BUY_WAKES`)改由分钟盯盘每一拍写完快照之后算并落事件,
本作业不再推它们(五个形态格照算 · 炸板 / 回封 / 首封 / 尾盘 / 破位 / 竞价不及 / 回封窗照推)。剧本战法那几支死分支(`role.tactic` ·
DEC-338 夜里清单退役后恒空)已删;突破格分钟线不足 20 根 ⇒ `unknown`、量比门槛接「放量不涨」同一个滚动键。

另附**维科夫「努力与结果」读数**(每票每轮 · 不单独成事件):`effort_no_result` 放量不涨 · `quiet_pullback` 缩量回踩
(附在每条事件的 `data_layer.wyckoff` 与每轮摘要行)。

## 落库(不新建表 · 不写迁移)

- **事件行**:`category='anomaly'` · `scope='individual'` · `stock_codes=[code]` · `data_layer` = 读数(带时点)·
  `analysis_layer` = `{event_type, state, label, summary, conditions, role}` · `source_type='local_fetch'`。
- **摘要行**(每轮一行):`category='summary'` · `scope='global'` · 逐票读数(含维科夫两读数)+ 缺数原因 + 剧本竞价档解析不出的清单。
- 去重:同 `(code, event_type)` 当天**最近一次已推的 state** 与本轮相同 ⇒ 不推;本轮判不出(读数缺 / 条件不满足)⇒ 不推、不清状态。

## 读数缺 ⇒ 不出事件、不报错

每个判据纯函数在它的**核心读数**缺任一时返 None(不猜)。环境读数(簇内成员行情 · 市场炸板率 · 环境档)缺 ⇒
在 `conditions` 里记 `None`(未知)而不拦 —— 已知不满足才拦(蓝图「全部满足」里能核的都核)。

## 数据从哪来

- 1 分钟 bar:`ifind_adapter.get_ifind().fetch_intraday_incremental(code, d, '1min')`(同进程缓存与读数 job 共享 · 只取增量)。
  09:30 那一根 = 开盘集合竞价(O=H=L=C · 历史档 `intraday_bars_daily` 同形)。
- 日线上下文:`daily_quotes`(前收按复权因子折到当日口径 · 与 R3 断板判据同一处理)。
- 竞价:`intraday_analysis(task_id='auction_panorama')`(09:25:40 · `desk_jobs.run_auction_panorama`)。
- 主线簇:`market_mainline_daily` 最近一个数据日(< 今天)· 簇内成员现价走 `ifind_realtime.quotes`(一轮一次)。
- 市场炸板率:`intraday_readings_5min.mkt_blowup_rate` 当日最新一行。环境档:`battle_plan_daily.gear_effective`。

⚠️ DEC-283 钦定(2026-10-11 · S4)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md · 蓝图 §5 / §11.2
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any, NamedTuple

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import injected_clock, now_cn
from src.fetch.direction_phase_leg_guard import SPLIT_EPS
from src.fetch.minute_forms import (
    BREAKOUT_MIN_BARS,
    EV_ABSORB_FIRST,
    EV_CONTRA,
    EV_TREND,
    MINUTE_BUY_WAKES,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 价位比较的浮点容差(元 · 最小变动价位 0.01 的一半)—— 只用在「到没到某个价」的等值比较(涨停价 · 越过平台高 / 前高 ·
#:   执行官写的死线价)· 不是判据(两位小数的价按浮点比时防 9.999999 ≠ 10.0)
PX_TICK_EPS = 0.005


def below_level(px: float, level: float) -> bool:
    """跌破关键位(纯函数)⇒ 价 < 关键位 × (1 − `SPLIT_EPS`)。🔴 12-03 B-14(M148 ③):关键位「破 / 守住 / 收回」的容差按登记的
    **相对比例**用(常数登记 `direction_phase_leg_guard.SPLIT_EPS` = 0.005 · 「破断板日最低 / 收回的价格容差(相对比例)」)——
    修前当 0.005 元用(`lo < level − 0.005`)· 名实不一。"""
    return px < level * (1.0 - SPLIT_EPS)


TASK_ID = "tactic_events"

EV_LEADER = "leader_divergence"
EV_LPS = "lps_pullback"
EV_SPRING = "spring"
EV_TAIL = "tail_confirm"
EV_SOW = "sow_break"
EV_AUCTION = "auction_miss"
EV_FIRST_SEAL = "first_seal"
EV_BREAKOUT = "breakout"
EVENT_TYPES: tuple[str, ...] = (
    EV_LEADER,
    EV_LPS,
    EV_SPRING,
    EV_TAIL,
    EV_SOW,
    EV_AUCTION,
    EV_FIRST_SEAL,
    EV_BREAKOUT,
)
#: 包 B2 第二段 B2-3 / 「补」第 2 条:两类形态直接读成员表那一拍的格(不走 1 分钟线判据)——
#:   回封窗 = 成员表 `buyability='reseal_window'`(开板后回封 10 分钟内 · 可挂单排队 · 包 B1 `member_facts.buyability_of`);
#:   不创新低 / 止跌 = 成员表 `form_no_new_low='yes'`(包 B1 形态格)。态 = 「这一段从哪一拍起」⇒ 出去再进来 = 新的一条
EV_RESEAL_WINDOW = "reseal_window"
EV_NO_NEW_LOW = "no_new_low"
#: 「买得到的买点」那几类(叫醒面的事件名 · 范围 `pool_buyable` ⇒ 必答 · 范围外 ⇒ 进定时一页 · `line_pulse.SCOPED_MUST_ANSWER`)·
#:   🔴 12-03 B-10:② 买点只留五个名字(① 分歧低吸 · ② 首板后回踩 · ⑥ 承接 = `absorb_held` · ⑩ 趋势回踩 · ③ 弱转强 ·
#:   ⑯ 突破后回踩与 ⑦ 半路 = `breakout_start` · ⑤ 回封窗)—— 不创新低与尾盘确认挪进 `DIGEST_BUY_FORMS`(只进定时一页)
BUY_FORM_WAKES: frozenset[str] = frozenset(
    {
        "absorb_held",
        "trend_pullback",
        "weak_to_strong",
        "breakout_start",
        EV_RESEAL_WINDOW,
    }
)
#: 形态读数照出、但**只进定时一页**的买点形态(12-03 B-10):回落守住(只是读数)· 尾盘确认(不是默认买法)
DIGEST_BUY_FORMS: frozenset[str] = frozenset({EV_NO_NEW_LOW, "tail_confirm"})
#: 范围里认的角色(12-03 B-10 ②「点名要做的对象的龙头与前排」· `member_facts.ROLES_CLOSED` 的值 · 核心池同名)
SCOPE_ROLES: frozenset[str] = frozenset({"leader", "front"})
EVENT_CN: dict[str, str] = {
    EV_LEADER: "① 龙头分歧",
    EV_LPS: "② 首板后缩量回踩(LPS)",
    EV_SPRING: "③ 弱转强(Spring)",
    EV_TAIL: "④ 尾盘确认",
    EV_SOW: "⑤ 放量破位(SOW)",
    EV_AUCTION: "⑥ 竞价不及预期",
    EV_FIRST_SEAL: "⑦ 线内龙头首封",
    EV_BREAKOUT: "⑧ 突破起步",
    EV_RESEAL_WINDOW: "⑨ 回封窗(可挂单)",
    EV_NO_NEW_LOW: "回落守住(只是读数)",  # 12-03:显示名改(事件键 no_new_low 不改)
}

# ══ 判据常量(判据五件:① 定义 / ② 口径 / ③ 初值来源〔带数字与 n〕/ ④ 修正触发 · ⑤ 变更日志住 `constant_registry`)══
#
# 登记由主会话统一走 `seed_constant_registry`(本模块不改种子)· 改参走 `register_constant_change.py`(铁律 50)。
# 回放底座(下文「回放」):`intraday_bars_daily` iFinD 1min · 2025-09-10~2026-10-09 · 614 只可执行面票(持仓 / 预案 / 观察面
# 历史并集 · **不是全市场随机样本**)× 258 交易日 · 用本模块同一份纯函数逐 5 分钟回放(只读生产库)。
# 这些回放只用来定「阈值落在分布的哪里 / 事件多常见」,**不拿来证明战法赚钱**(DEC-283 §1)。
#
# 口径约定:
# - 量能一律用**时段校正量比**(`rvol`)= 窗口实际成交量 ÷(近 5 日日均量 × 该窗口的时段量能占比)。
#   A 股开盘半小时成交占全天约 30%,不校正时段的「量比」在早盘恒偏大、午后恒偏小。
# - 盘中「距离 / 涨跌」类阈值**不按板幅折算**:回放实测 20% 板 5 分钟 |涨跌| 的 P75 只是主板的 1.19 倍
#   (0.387% vs 0.324%),按板幅 ×2 会把 20% 板的带宽放宽一倍;只有「以一个板幅计」的阈值(首阴连涨段)按板幅折算。

#: 时段量能剖面(9 段 · 全天成交量平均占比)· 口径 = 1 分钟 bar 成交量(股)/ 当日 Σ · 段内按分钟均摊。
#: 初值来源:回放底座完整 9 段的票日 n=126,682 段均值。修正触发:每季重算,任一段均值相对变化 > 20% ⇒ 改。
VOLUME_PROFILE: tuple[tuple[str, str, float], ...] = (
    ("09:30", "09:30", 0.0074),  # 开盘集合竞价那一根(单独一段)
    ("09:31", "10:00", 0.3021),
    ("10:01", "10:30", 0.1415),
    ("10:31", "11:00", 0.0968),
    ("11:01", "11:30", 0.0750),
    ("13:01", "13:30", 0.0930),
    ("13:31", "14:00", 0.0781),
    ("14:01", "14:30", 0.0794),
    ("14:31", "15:00", 0.1267),
)
#: 日均量回看交易日数(与读数表 `avg_min_volume_lots` 同窗 · 不另立)
AVG_VOL_LOOKBACK_TD = 5

#: 「附近」带宽(%,不折算):回踩低点距支撑位(分时均价 / 昨收 / 昨低 / 5·10 日线)在此带内 = 回踩到位。
#: 初值来源:回放 5 分钟 |涨跌| 主板 P50 0.158% / P75 0.324%(n=913,586)⇒ 2 × P75 ≈ 0.65 取 0.6(「附近」= 不超过两根 5 分钟常态波动)。
#: 修正触发:周会念 ① absorb / ② hold 事件里 `supports_tested` 的分布,若某周 > 80% 事件只靠 vwap 一项命中 ⇒ 复审(带宽太宽会让均价线恒命中)。
SUPPORT_BAND_PCT = 0.6
#: 「N 分钟不再创新低」(蓝图 §11.2 ① 买点原文 · R4 拍板)
NO_NEW_LOW_MIN = 5

#: ② 首板距今窗口(交易日 · 含两端 · 蓝图 §11.2「近 1~10 个交易日」· 与 T≤10 同窗)
LPS_IGNITION_MIN_TD = 1
LPS_IGNITION_MAX_TD = 10
#: ② 首板前「平台」回看交易日数(平台上沿 = 首板前 N 日最高收盘 · 逻辑锚点:与 T≤10 同窗)
LPS_PLATFORM_TD = 10
#: ② 回到点火位上方 0~N%(蓝图原文)
LPS_ABOVE_MAX_PCT = 3.0
#: ② 缩量:今日成交节奏 ≤ 首板日量 × 本值(蓝图「回踩日量 ≤ 首板日量 50%」· 盘中按时段剖面把已成交量折成全天节奏)
LPS_IGN_VOL_FRAC = 0.5
#: ② 缩量(或):时段校正量比 < 本值(蓝图「或量比 <0.6」)
LPS_RVOL_MAX = 0.6

#: ③ 首阴前至少连涨几日(逻辑锚点:「首阴」= 连涨后的第一根阴线 · 2 日是最短的「连涨」)
SPRING_FIRST_YIN_UP_DAYS = 2
#: ③ 连涨段累计涨幅 ≥ 本值(%,主板值 · **按板幅折算** = 一个板幅)—— 只认「强势票的第一根阴线」。
#: 初值来源:全市场主板日线 2024-03~2026-10 n=1,988,437 票日:只要「连涨 2 日后收阴收跌」占 10.0%(太常见 · 不是事件),
#: 加「连涨段累计 ≥ 10%」后占 1.06%(n=21,159)。修正触发:周会念 ③ 事件数,某周清单 ∪ 持仓里 first_yin 对象占比 > 30% ⇒ 复审。
SPRING_FIRST_YIN_RUN_PCT = 10.0
#: ③ 低点后 N 分钟内收回(蓝图原文)
SPRING_RECLAIM_MAX_MIN = 30
#: ③ 收回须在此时刻前(蓝图「10:00 前没收回 ⇒ 放弃」)
SPRING_DEADLINE_HM = "10:00"
SPRING_PM_FROM_HM = "13:00"
SPRING_PM_UNTIL_HM = "14:57"

#: ④ 尾盘确认起点(蓝图「14:30 之后」)
TAIL_FROM_HM = "14:30"
#: ④ 现价在日内区间上 20%(蓝图原文)
TAIL_RANGE_POS_MIN = 0.8
#: ④ 分时「多数时间」在均价线上方(> 一半)
TAIL_ABOVE_VWAP_MIN = 0.5
#: ④ 尾盘偷袭:14:45 后 3 分钟内急拉 > 3%(蓝图原文)。回放核:> 3% 的票日 n=43 次日开盘均 −1.85%,其余 −0.11%
#: (n=75,082);> 2% 时 n=150 · −1.72% ⇒ 「次日常低开」成立。修正触发:生产事件攒到 n ≥ 30 后若次日开盘均值 ≥ 0 ⇒ 复审。
SNEAK_FROM_HM = "14:45"
SNEAK_WINDOW_MIN = 3
SNEAK_PCT = 3.0
#: ④ / ① 簇内成员至少几只有行情才算「板块中位 / 簇内集体」读数(逻辑锚点:3 只才谈得上中位与「集体」)
SECTOR_MIN_N = 3

#: ⑤ 放量破位:破位那根(含)往前 5 分钟的时段校正量比 ≥ 本值 = 「放量」(= 该时段常态量的 2 倍 · 与系统「放量」
#: `ignition.BREAKOUT_VOL_RATIO_MIN` 同一倍数)。初值核:回放主板跌破昨低 n=35,789 次,首破那根量比 P50 1.43 / P70 2.03 / P90 3.54
#: ⇒ 约 31% 的破位算「放量」。⚠️ 同一回放里放量破位到收盘 +0.22% vs 缩量破位 +0.15%(不比缩量更弱)⇒ 这是 D4 卖出纪律的触发器,
#: 不是预测信号。修正触发:周会念 ⑤ 事件后持仓 T+1 表现,连续 4 周与「破位 = 弱」方向相反 ⇒ 复审。
SOW_RVOL_MIN = 2.0
SOW_WINDOW_MIN = 5

AUCTION_BLAST_PCTILE = 0.9

#: 维科夫「努力与结果」:15 分钟窗
WYCKOFF_WINDOW_MIN = 15
#: 放量不涨:窗口时段校正量比 ≥ EFFORT_RVOL_MIN ∧ |窗口涨跌| ≤ RESULT_FLAT_PCT。
#: 初值来源:回放主板 15 分钟窗 n=157,914:量比 P95 2.12(20% 板 2.07)· |涨跌| P50 0.26%(20% 板 0.32%)⇒ 2.0 / 0.3%,
#: 命中 1.7% 的窗;其后 30 分钟 −0.00% vs 全体 +0.01%(几乎无差)⇒ 只是状态描述。修正触发:季度重算分位,P95 / P50 漂 > 20% ⇒ 改。
EFFORT_RVOL_MIN = 2.0
RESULT_FLAT_PCT = 0.3
#: 缩量回踩:窗口跌幅 ≥ PULLBACK_MIN_PCT ∧ 窗口时段校正量比 ≤ QUIET_RVOL_MAX。
#: 初值来源:同上 n=157,914:15 分钟涨跌 P10 −0.63%(20% 板 −0.75%)· 量比 P30 0.55 ⇒ 0.6% / 0.55,命中 2.2% 的窗。
#: ⚠️ 回放里缩量回踩其后 30 分钟 −0.03% · 到收盘 +0.02%,放量回落反而 +0.02% / +0.12%(n=13,685)⇒ 盘中 15 分钟尺度上
#: 「缩量回踩 = 没人卖」不等于「接着涨」,执行官只当读数用。修正触发:同上。
PULLBACK_MIN_PCT = 0.6
QUIET_RVOL_MAX = 0.55

#: 盘中运行窗(北京)· 09:27 只做 ⑥(竞价全景 09:25:40 已出 · 09:26 开盘指令表之后的机器交叉核)
RUN_WINDOWS: tuple[tuple[time, time], ...] = (
    (time(9, 27), time(11, 32)),
    (time(13, 2), time(14, 57)),
)

#: ⑤ 关键位优先序(卡面印法 · 也是 state 的拼接序)
SOW_LEVEL_ORDER: tuple[str, ...] = ("stop", "ignition", "yday_low", "prev20_low")
SOW_LEVEL_CN: dict[str, str] = {
    "stop": "止损位",
    "ignition": "点火位",
    "yday_low": "昨日最低",
    "prev20_low": "20 日最低",
}


# ══ 纯函数 · bar 与时段剖面 ═══════════════════════════════════════════════


class Bar(NamedTuple):
    hm: str  # "HH:MM"
    o: float
    h: float
    l: float  # noqa: E741
    c: float
    v: float


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _hm_of(raw: Mapping[str, Any]) -> str | None:
    t = raw.get("datetime")
    if t:
        s = str(t)
        return s[11:16] if len(s) >= 16 else None
    bt = raw.get("bar_time") or raw.get("hm")
    if bt is None:
        return None
    if isinstance(bt, time):
        return bt.strftime("%H:%M")
    s = str(bt)
    return s[:5] if len(s) >= 5 and s[2] == ":" else None


def to_bars(raw: Iterable[Mapping[str, Any]]) -> tuple[Bar | None, list[Bar]]:
    """原始 1 分钟 bar(adapter `datetime` / 库表 `bar_time`)→ (开盘竞价那一根, 连续竞价 bar 升序)· 纯函数.

    价缺的 bar 丢弃(不补);同一分钟多根取最后一根;09:30 之前、15:00 之后的丢弃。
    """
    by_hm: dict[str, Bar] = {}
    for r in raw or []:
        hm = _hm_of(r)
        c = _f(r.get("close"))
        if hm is None or c is None or c <= 0 or hm < "09:30" or hm > "15:00":
            continue
        o, h, lo = _f(r.get("open")), _f(r.get("high")), _f(r.get("low"))
        v = _f(r.get("volume")) or 0.0
        by_hm[hm] = Bar(
            hm,
            o if o and o > 0 else c,
            max(h, c) if h and h > 0 else c,
            min(lo, c) if lo and lo > 0 else c,
            c,
            max(v, 0.0),
        )
    auction = by_hm.pop("09:30", None)
    return auction, [by_hm[k] for k in sorted(by_hm)]


def _hm_min(hm: str) -> int:
    return int(hm[:2]) * 60 + int(hm[3:5])


def minute_share(hm: str) -> float:
    """这一分钟在全天成交量里的期望占比(`VOLUME_PROFILE` 段内均摊)· 午休 / 盘外 ⇒ 0."""
    m = _hm_min(hm)
    for a, b, share in VOLUME_PROFILE:
        ma, mb = _hm_min(a), _hm_min(b)
        if ma <= m <= mb:
            return share / (mb - ma + 1)
    return 0.0


def rvol(bars: Sequence[Bar], avg_vol: float | None) -> float | None:
    """一段 bar 的时段校正量比 = Σ量 ÷(日均量 × Σ该段分钟期望占比)· 日均量缺 / 期望为 0 ⇒ None."""
    if not bars or not avg_vol or avg_vol <= 0:
        return None
    exp = avg_vol * sum(minute_share(b.hm) for b in bars)
    if exp <= 0:
        return None
    return sum(b.v for b in bars) / exp


def _pct(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b <= 0:
        return None
    return (a / b - 1.0) * 100.0


def _band(main_board_pct: float, limit_pct: float | None) -> float:
    from src.db.ignition import scaled_pct

    return scaled_pct(main_board_pct, limit_pct)


STAT_KEYS: tuple[str, ...] = (
    "now_hm",
    "price",
    "open",
    "pct",
    "open_pct",
    "vwap",
    "vwap_rel",
    "day_high",
    "day_low",
    "high_hm",
    "low_hm",
    "range_pos",
    "above_vwap_share",
    "cum_vol",
    "rvol_day",
    "rvol_5",
    "ret_5",
    "rvol_15",
    "ret_15",
    "minutes_since_low",
    "up_vol_since_low",
    "down_vol_since_low",
    "vwap_at_low",
    "pullback_low",
    "pullback_low_hm",
    "minutes_since_pullback_low",
    "vwap_at_pullback_low",
    "up_vol_since_pullback_low",
    "down_vol_since_pullback_low",
    "n_bars",
)


def _up_down_vol(seq: Sequence[Bar], i0: int) -> tuple[float, float]:
    """`i0` 之后:收盘上涨分钟的量合计 · 收盘下跌分钟的量合计(平盘分钟不计)."""
    up_v = down_v = 0.0
    for k in range(i0 + 1, len(seq)):
        if seq[k].c > seq[k - 1].c:
            up_v += seq[k].v
        elif seq[k].c < seq[k - 1].c:
            down_v += seq[k].v
    return up_v, down_v


def intraday_stats(
    auction: Bar | None,
    bars: Sequence[Bar],
    *,
    prev_close: float | None,
    avg_vol: float | None,
) -> dict[str, Any]:
    """1 分钟路径 → 读数(纯函数 · 缺则 None)· `bars` = 连续竞价 bar 升序(不含 09:30 竞价那根)."""
    out: dict[str, Any] = dict.fromkeys(STAT_KEYS)
    seq: list[Bar] = ([auction] if auction is not None else []) + list(bars)
    if not seq:
        return out
    cum_pv = cum_v = 0.0
    vw_by_i: list[float] = []
    for b in seq:
        cum_pv += b.c * b.v
        cum_v += b.v
        vw_by_i.append(cum_pv / cum_v if cum_v > 0 else b.c)
    price = seq[-1].c
    lo = min(b.l for b in seq)
    hi = max(b.h for b in seq)
    i_low = next(i for i, b in enumerate(seq) if b.l <= lo)
    i_high = next(i for i, b in enumerate(seq) if b.h >= hi)
    out.update(
        now_hm=seq[-1].hm,
        price=price,
        open=auction.c if auction is not None else seq[0].o,
        vwap=round(vw_by_i[-1], 4),
        day_high=hi,
        day_low=lo,
        high_hm=seq[i_high].hm,
        low_hm=seq[i_low].hm,
        minutes_since_low=len(seq) - 1 - i_low,
        vwap_at_low=round(vw_by_i[i_low], 4),
        cum_vol=cum_v,
        n_bars=len(bars),
    )
    out["pct"] = _pct(price, prev_close)
    out["open_pct"] = _pct(out["open"], prev_close)
    out["vwap_rel"] = _pct(price, vw_by_i[-1])
    out["range_pos"] = (price - lo) / (hi - lo) if hi > lo else None
    off = 1 if auction is not None else 0
    if bars:
        above = sum(1 for k, b in enumerate(bars) if b.c >= vw_by_i[k + off] - 1e-9)
        out["above_vwap_share"] = above / len(bars)
    out["up_vol_since_low"], out["down_vol_since_low"] = _up_down_vol(seq, i_low)
    # 回踩低点 = 日内最高之后的最低(「回踩」必须先有高点再回落 · 开盘即最低的一路上涨不算回踩)
    if i_high + 1 < len(seq):
        tail = seq[i_high + 1 :]
        plo = min(b.l for b in tail)
        i_pl = i_high + 1 + next(k for k, b in enumerate(tail) if b.l <= plo)
        out.update(
            pullback_low=plo,
            pullback_low_hm=seq[i_pl].hm,
            minutes_since_pullback_low=len(seq) - 1 - i_pl,
            vwap_at_pullback_low=round(vw_by_i[i_pl], 4),
        )
        out["up_vol_since_pullback_low"], out["down_vol_since_pullback_low"] = _up_down_vol(
            seq, i_pl
        )
    out["rvol_day"] = rvol(seq, avg_vol)
    for w in (SOW_WINDOW_MIN, WYCKOFF_WINDOW_MIN):
        if len(bars) >= w:
            win = list(bars[-w:])
            out[f"rvol_{w}"] = rvol(win, avg_vol)
            base = (
                bars[-w - 1].c
                if len(bars) > w
                else (auction.c if auction is not None else win[0].o)
            )
            out[f"ret_{w}"] = _pct(price, base)
    return out


#: 维科夫四个门槛的滚动键(派工单 E2-4 · `rolling_thresholds.REGISTRY` · 缺省 = 上面四个常量)
WYCKOFF_KEYS: dict[str, str] = {
    "effort_rvol_min": "form.effort_rvol_min",
    "result_flat_pct": "form.result_flat_pct",
    "pullback_min_pct": "form.pullback_min_pct",
    "quiet_rvol_max": "form.quiet_rvol_max",
}


def wyckoff_defaults() -> dict[str, float]:
    return {
        "effort_rvol_min": EFFORT_RVOL_MIN,
        "result_flat_pct": RESULT_FLAT_PCT,
        "pullback_min_pct": PULLBACK_MIN_PCT,
        "quiet_rvol_max": QUIET_RVOL_MAX,
    }


# rule:meta.rolling_thresholds
def wyckoff_thresholds(conn: Any, as_of: datetime | date | None) -> dict[str, Any]:
    """维科夫四个门槛此刻的值(读 calc_date < 今天那一行 · 读不到 ⇒ 四个常量)⇒ {四个键: 值, '_basis': {…}, '_source': 一句}."""
    from src.analytics.rolling_thresholds import basis_zh, current_with_basis

    out: dict[str, Any] = {}
    bases: dict[str, str] = {}
    for k, key in WYCKOFF_KEYS.items():
        out[k], bases[k] = current_with_basis(key, wyckoff_defaults()[k], conn=conn, as_of=as_of)
    out["_basis"] = bases
    out["_source"] = basis_zh(bases)
    return out


def wyckoff_readings(
    st: Mapping[str, Any], thresholds: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """维科夫「努力与结果」两读数(纯函数 · 15 分钟窗 · 缺则 None).

    - `effort_no_result` 放量不涨:窗口时段校正量比 ≥ EFFORT_RVOL_MIN ∧ |窗口涨跌| ≤ RESULT_FLAT_PCT
    - `quiet_pullback` 缩量回踩:窗口跌幅 ≥ PULLBACK_MIN_PCT∧ 窗口时段校正量比 ≤ QUIET_RVOL_MAX
    """
    rv, ret = _f(st.get(f"rvol_{WYCKOFF_WINDOW_MIN}")), _f(st.get(f"ret_{WYCKOFF_WINDOW_MIN}"))
    out: dict[str, Any] = {
        "window_min": WYCKOFF_WINDOW_MIN,
        "rvol": None if rv is None else round(rv, 2),
        "ret_pct": None if ret is None else round(ret, 2),
        "effort_no_result": None,
        "quiet_pullback": None,
    }
    if rv is None or ret is None:
        return out
    th = wyckoff_defaults()
    if thresholds:  # 派工单 E2 读方换滚动:只换门槛 · 判法不变 · 不给 ⇒ 四个常量(与原来逐位相同)
        th.update({k: float(v) for k, v in thresholds.items() if k in th and _f(v) is not None})
        out["thresholds"] = {**th, "source": thresholds.get("_source")}
    flat, pull = (
        th["result_flat_pct"],
        th["pullback_min_pct"],
    )  # 盘中噪声类阈值不按板幅折算(见常量口径说明)
    out["effort_no_result"] = bool(rv >= th["effort_rvol_min"] and abs(ret) <= flat)
    out["quiet_pullback"] = bool(ret <= -pull and rv <= th["quiet_rvol_max"])
    return out


# ══ 纯函数 · 日线上下文 ═══════════════════════════════════════════════════


def limit_price(prev_close: float | None, pct: float | None, *, up: bool = True) -> float | None:
    """交易所涨 / 跌停价 = 前收 × (1 ± 板幅) 四舍五入到分 · 认不出板 / 无限制 ⇒ None."""
    if prev_close is None or prev_close <= 0 or pct is None or not (0 < pct < 1):
        return None
    k = Decimal(1) + Decimal(str(pct)) if up else Decimal(1) - Decimal(str(pct))
    return float((Decimal(str(prev_close)) * k).quantize(Decimal("0.01"), ROUND_HALF_UP))


def _prev_close_adj(row: Mapping[str, Any], prev: Mapping[str, Any] | None) -> float | None:
    """前一日收盘折到 `row` 当日口径(复权因子比 · 除权日不被假跳空骗 · 与 R3 `_SQL_LEADER_QUOTES` 同法)."""
    if not prev:
        return None
    pc = _f(prev.get("close"))
    if pc is None:
        return None
    af, paf = _f(row.get("adj_factor")), _f(prev.get("adj_factor"))
    if af and paf and af > 0 and paf > 0:
        return pc * paf / af
    return pc


def is_limit_close(
    row: Mapping[str, Any], prev: Mapping[str, Any] | None, pct: float | None
) -> bool | None:
    """这一日是否收在涨停价(纯函数)· 前收 / 板幅缺 ⇒ None(不猜)."""
    lim = limit_price(_prev_close_adj(row, prev), pct)
    c = _f(row.get("close"))
    if lim is None or c is None:
        return None
    return c >= lim - PX_TICK_EPS


def _is_one_word(row: Mapping[str, Any]) -> bool:
    o, h, lo, c = (_f(row.get(k)) for k in ("open", "high", "low", "close"))
    return o is not None and o == h == lo == c


def find_first_board(
    daily_desc: Sequence[Mapping[str, Any]], pct: float | None
) -> dict[str, Any] | None:
    """② 最近一次「放量真封首板(非一字)」· `daily_desc` index 0 = 昨天 · 纯函数.

    - 首板 = 当日收涨停 ∧ 前一日没收涨停(前一日判不出 ⇒ 不认)· 非一字(O=H=L=C 不算)
    - 放量 = 当日量 ≥ `ignition.BREAKOUT_VOL_RATIO_MIN` × 前 20 日均量(系统现成的「放量」定义 · 不另立)· 前 10 日不足 ⇒ 不认
    - 点火位 = max(首板日开盘, 首板前 `LPS_PLATFORM_TD` 日最高收盘);平台上沿 ≥ 首板收盘(首板没突破平台)⇒ 只取开盘价并标注
    - 距今 `LPS_IGNITION_MIN_TD`~`LPS_IGNITION_MAX_TD` 个交易日内取最近一次
    """
    from src.db.ignition import BREAKOUT_VOL_RATIO_MIN

    n = len(daily_desc)
    for i in range(LPS_IGNITION_MIN_TD - 1, min(LPS_IGNITION_MAX_TD, n - 1)):
        row, prev = daily_desc[i], daily_desc[i + 1]
        if is_limit_close(row, prev, pct) is not True:
            continue
        prev2 = daily_desc[i + 2] if i + 2 < n else None
        if is_limit_close(prev, prev2, pct) is not False:
            continue
        if _is_one_word(row):
            continue
        vols = [_f(r.get("volume")) for r in daily_desc[i + 1 : i + 21]]
        vols_ok = [v for v in vols if v is not None and v > 0]
        v0 = _f(row.get("volume"))
        if len(vols_ok) < 10 or v0 is None:
            continue
        if v0 < BREAKOUT_VOL_RATIO_MIN * (sum(vols_ok) / len(vols_ok)):
            continue
        o, c = _f(row.get("open")), _f(row.get("close"))
        if o is None or c is None:
            continue
        plat = [_f(r.get("close")) for r in daily_desc[i + 1 : i + 1 + LPS_PLATFORM_TD]]
        plat_ok = [p for p in plat if p is not None]
        top = max(plat_ok) if plat_ok else None
        above = top is not None and top >= c
        level = o if (top is None or above) else max(o, top)
        return {
            "date": str(row.get("trade_date")),
            "dist_td": i + 1,
            "open": o,
            "close": c,
            "volume": v0,
            "vol_x_ma20": round(v0 / (sum(vols_ok) / len(vols_ok)), 2),
            "platform_top": top,
            "platform_above_board": above,
            "level": round(level, 3),
            # 之后(到昨天为止)有没有已经回踩到点火位上方 N% 以内过 ⇒ 不是第一次回踩(蓝图「优先第一次回踩」· 只印)
            "first_pullback": not any(
                (_f(r.get("low")) or 1e18) <= level * (1 + LPS_ABOVE_MAX_PCT / 100.0)
                for r in daily_desc[:i]
            ),
        }
    return None


def spring_precondition(
    daily_desc: Sequence[Mapping[str, Any]], pct: float | None
) -> tuple[str | None, int]:
    """③ 昨日断板 / 首阴(纯函数)· 返 (态 ∈ break / first_yin / None, 断板前连板数).

    - 断板 = 前天收涨停 ∧ 昨天没收涨停(连板数 = 前天往前连续收涨停的天数)
    - 首阴 = 昨天收阴(收 < 开)且收跌 ∧ 之前连涨 ≥ `SPRING_FIRST_YIN_UP_DAYS` 日(收盘逐日抬高)
      ∧ 连涨段累计涨幅 ≥ `SPRING_FIRST_YIN_RUN_PCT`(板幅折算 · 只认强势票的第一根阴线)
    """
    n = len(daily_desc)
    if n < 3:
        return None, 0
    t1, t2 = daily_desc[0], daily_desc[1]
    if is_limit_close(t2, daily_desc[2], pct) is True and is_limit_close(t1, t2, pct) is False:
        boards = 0
        for i in range(1, n - 1):
            if is_limit_close(daily_desc[i], daily_desc[i + 1], pct) is True:
                boards += 1
            else:
                break
        return "break", boards
    o1, c1, c2 = _f(t1.get("open")), _f(t1.get("close")), _f(t2.get("close"))
    if o1 is None or c1 is None or c2 is None or not (c1 < o1 and c1 < c2):
        return None, 0
    up = 0  # 前天往前的连涨日数(收盘逐日抬高)
    for i in range(1, n - 1):
        a, b = _f(daily_desc[i].get("close")), _f(daily_desc[i + 1].get("close"))
        if a is None or b is None or a <= b:
            break
        up += 1
    if up < SPRING_FIRST_YIN_UP_DAYS:
        return None, 0
    base = _f(daily_desc[1 + up].get("close"))
    run = _pct(c2, base)
    if run is not None and run >= _band(SPRING_FIRST_YIN_RUN_PCT, pct):
        return "first_yin", 0
    return None, 0


def day_context(
    code: str, name: str | None, d: date, daily_desc: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """日线上下文(纯函数 · `daily_desc` = 今天之前的日线 DESC · index 0 = 昨天)."""
    from src.core.board_rules import limit_pct as _limit_pct

    pct = _limit_pct(code, name or None, d)
    if pct is not None and not (0 < pct < 1):
        pct = None
    t1 = daily_desc[0] if daily_desc else {}
    prev_close = _f(t1.get("close"))
    vols = [_f(r.get("volume")) for r in daily_desc[:AVG_VOL_LOOKBACK_TD]]
    vols_ok = [v for v in vols if v is not None and v > 0]
    closes = [_f(r.get("close")) for r in daily_desc[:10]]
    lows20 = [_f(r.get("low")) for r in daily_desc[:20]]
    spring_pre, boards = spring_precondition(daily_desc, pct)

    def _ma(k: int) -> float | None:
        xs = [c for c in closes[:k] if c is not None]
        return round(sum(xs) / k, 4) if len(xs) == k else None

    lows_ok = [x for x in lows20 if x is not None]
    return {
        "limit_pct": pct,
        "prev_close": prev_close,
        "prev_open": _f(t1.get("open")),
        "prev_high": _f(t1.get("high")),
        "prev_low": _f(t1.get("low")),
        "prev_volume": _f(t1.get("volume")),
        "avg_vol": (sum(vols_ok) / len(vols_ok)) if len(vols_ok) >= 3 else None,
        "ma5": _ma(5),
        "ma10": _ma(10),
        "prev20_low": min(lows_ok) if len(lows_ok) >= 10 else None,
        "limit_up": limit_price(prev_close, pct, up=True),
        "limit_down": limit_price(prev_close, pct, up=False),
        "spring_pre": spring_pre,
        "prev_boards": boards,
        "ignition": find_first_board(daily_desc, pct),
    }


# ══ 纯函数 · 六类判据 ═════════════════════════════════════════════════════


@dataclass
class Hit:
    """一条候选事件(判据纯函数的产出 · 去重前)."""

    code: str
    event_type: str
    state: str
    summary: str
    readings: dict[str, Any] = field(default_factory=dict)
    conditions: dict[str, Any] = field(default_factory=dict)


def _r(x: Any, nd: int = 2) -> Any:
    v = _f(x)
    return None if v is None else round(v, nd)


def _known_false(conds: Mapping[str, Any]) -> list[str]:
    return [k for k, v in conds.items() if v is False]


def limit_path(bars: Sequence[Bar], limit_up: float | None) -> dict[str, Any] | None:
    """涨停路径(纯函数):触板几次 · 炸板几次 · 现在封没封 · 首次触板时刻 · 涨停价缺 ⇒ None."""
    if not bars or limit_up is None:
        return None
    from src.fetch.intraday_readings import compute_limit_readings

    r = compute_limit_readings([{"high": b.h, "close": b.c} for b in bars], limit_px=limit_up)
    first = next((b.hm for b in bars if b.h >= limit_up - 1e-9), None)
    return {
        "blowup_cnt": r.get("blowup_cnt"),
        "sealed_now": r.get("sealed_now"),
        "touched": r.get("touched_limit"),
        "first_touch_hm": first,
    }


# rule:face.form_circle
def _above_prev_low(
    lo: float | None, pl: float | None, st: Mapping[str, Any], band: float
) -> tuple[bool | None, str | None]:
    """① 的「不破昨低」(纯函数)⇒ (是 / 否 / 判不了, 依据一句 · 1 分钟线那一路为 None).

    1 分钟线那一路(`st` 没有 `true_day_low`)⇒ 回踩低点就是真低 ⇒ 直接比。分钟快照那一路(评审 events S5 · 拼出来的分钟线低点
    只是拍点价,分钟内刺穿看不见)用快照累计日低(真日低)兜:真日低不破昨低 ⇒ 回踩那段一定没破;回踩那段刷新了日低(精确)⇒
    直接比;真日低在昨低下方、却是日内最高**之前**留下的(早盘下探)⇒ 回踩那段的真低看不见 —— 拍点回踩低离昨低不到两个支撑带宽
    ⇒ 判不了(不当是 · 方向 = 不把假回踩判成立);离得更远(看不见的分钟内刺穿要超过两个带宽)⇒ 是(早盘破过昨低、拉到涨停后
    回踩远在昨低上方的那一类,与 1 分钟线那一路同判)。"""
    if pl is None or lo is None:
        return None, None
    tdl = _f(st.get("true_day_low"))
    if tdl is None:
        return not below_level(lo, pl), None
    if not below_level(tdl, pl):
        return True, f"真日低 {tdl} 不破昨低 {pl}"
    if st.get("pullback_low_exact"):
        return not below_level(lo, pl), f"回踩刷新日低 {lo}(精确)"
    far = pl * (1.0 + 2.0 * band / 100.0)
    if lo >= far:
        return True, f"真日低 {tdl} 在昨低下方(早盘)· 回踩拍点低 {lo} 离昨低 ≥ 2 个支撑带宽"
    return (
        None,
        f"真日低 {tdl} 在昨低 {pl} 下方 · 回踩拍点低 {lo} 离昨低不到 2 个支撑带宽 · 分钟内低看不见 ⇒ 判不了",
    )


def judge_leader(
    code: str,
    st: Mapping[str, Any],
    ctx: Mapping[str, Any],
    role: Mapping[str, Any],
    bars: Sequence[Bar],
    *,
    cluster: Mapping[str, Any] | None = None,
) -> Hit | None:
    """① 龙头分歧(纯函数).

    对象:线内龙头 ∪ 盯盘面线成员(`in_line` · S4)。状态优先级 `reseal` > `absorb` > `blowup`:
    - `blowup` 盘中炸板:触板后收盘跌破 涨停价 ×(1 − 0.5%)且现在没封(与读数表 `blowup_cnt` 同口径)
    - `reseal` 炸板后回封(封着的票不是买点 ⇒ 先于承接)
    - `absorb` ① 分歧低吸(蓝图 §11.2 ① 买点 ②):有分歧背景(今日炸板)∧ **回踩低点**(日内最高之后的最低 ——
      开盘即最低的一路上涨不算回踩)落在 分时均价 / 昨收 / 昨低 ± 带宽 ∧ 不破昨低 ∧ 回踩低点后 ≥ `NO_NEW_LOW_MIN` 分钟
      不再创新低 ∧ 回踩低点后下跌分钟量 < 上涨分钟量 ∧ 现在没封板;
      簇内集体走弱(跌停 ≥2 · 或触板成员炸板率 ≥ 环境档炸板潮线)已知成立 ⇒ 不出(蓝图买点 ③)
    """
    if not (role.get("is_leader") or role.get("in_line")):
        # DEC-303 S4:已确认线成员同样判(没触过板 ⇒ 下面 blow 为空 ⇒ 不出事件)。
        # 🪦 12-03 B-5:剧本战法 ① / ⑤(`role.tactic` = leader_dip / consensus_lock)那一支随 DEC-338 夜里清单退役成了死分支
        #    (`build_roles` 恒给不出战法)⇒ 删;⑥ 承接不再只认「今天炸过板」—— 开盘后第一次回踩站回分时均价且缩量另由
        #    `minute_forms.judge_absorb_first` 对形态圈全部票按分钟报价认
        return None
    if st.get("price") is None:
        return None
    lp = limit_path(bars, _f(ctx.get("limit_up")))
    blow = (lp or {}).get("blowup_cnt")
    sealed = (lp or {}).get("sealed_now")
    band = SUPPORT_BAND_PCT
    lo = _f(st.get("pullback_low"))
    supports = {
        "vwap": _f(st.get("vwap_at_pullback_low")),
        "prev_close": _f(ctx.get("prev_close")),
        "prev_low": _f(ctx.get("prev_low")),
    }
    tested = [
        k for k, v in supports.items() if v and lo is not None and abs(lo / v - 1) * 100 <= band
    ]
    collapse: bool | None = None
    if cluster:
        ld, tb, bl = cluster.get("limit_down_n"), cluster.get("touched_n"), cluster.get("blown_n")
        if ld is not None and tb is not None and bl is not None:
            from src.analytics.env_gear import BLOWUP_LOSS_MIN

            collapse = bool(ld >= 2 or (tb >= SECTOR_MIN_N and bl / tb >= BLOWUP_LOSS_MIN))
    readings = {
        "pct": _r(st.get("pct")),
        "price": st.get("price"),
        "day_high": st.get("day_high"),
        "high_hm": st.get("high_hm"),
        "pullback_low": lo,
        "pullback_low_hm": st.get("pullback_low_hm"),
        "vwap_at_pullback_low": st.get("vwap_at_pullback_low"),
        "prev_close": ctx.get("prev_close"),
        "prev_low": ctx.get("prev_low"),
        "limit_up": ctx.get("limit_up"),
        "limit_path": lp,
        "minutes_since_pullback_low": st.get("minutes_since_pullback_low"),
        "up_vol_since_pullback_low": st.get("up_vol_since_pullback_low"),
        "down_vol_since_pullback_low": st.get("down_vol_since_pullback_low"),
        "support_band_pct": round(band, 2),
        "cluster": dict(cluster) if cluster else None,
    }
    if st.get("true_day_low") is not None:
        readings["true_day_low"] = st.get("true_day_low")
        readings["pullback_low_exact"] = st.get("pullback_low_exact")
    if blow and sealed:
        return Hit(
            code,
            EV_LEADER,
            "reseal",
            f"炸板 {blow} 次后回封(首次触板 {(lp or {}).get('first_touch_hm')})",
            readings,
            {"blowup_cnt": blow, "sealed_now": True},
        )
    context = bool(blow)
    msl = st.get("minutes_since_pullback_low")
    upv = _f(st.get("up_vol_since_pullback_low"))
    dnv = _f(st.get("down_vol_since_pullback_low"))
    pl = _f(ctx.get("prev_low"))
    above_pl, above_pl_basis = _above_prev_low(lo, pl, st, band)
    if above_pl_basis is not None:
        readings["above_prev_low_basis"] = above_pl_basis
    conds = {
        "divergence_context": context,
        "tested_support": None if lo is None else bool(tested),
        "above_prev_low": above_pl,
        "no_new_low": None if msl is None else msl >= NO_NEW_LOW_MIN,
        "absorption": None if (upv is None or dnv is None) else (upv > 0 and dnv < upv),
        "not_sealed": not bool(sealed),
        "cluster_not_collapsing": None if collapse is None else not collapse,
    }
    core = ("divergence_context", "tested_support", "above_prev_low", "no_new_low", "absorption")
    if all(conds[k] is True for k in core) and not _known_false(conds):
        return Hit(
            code,
            EV_LEADER,
            "absorb",
            f"承接:回踩低 {lo} @{st.get('pullback_low_hm')} 落在{'/'.join(tested)}附近 · 不破昨低 · "
            f"{msl} 分钟未创新低 · 下跌分钟量 < 上涨分钟量",
            readings,
            {**conds, "supports_tested": tested},
        )
    if blow:
        return Hit(
            code,
            EV_LEADER,
            "blowup",
            f"盘中炸板 {blow} 次 · 现 {_r(st.get('pct'))}%(首次触板 {(lp or {}).get('first_touch_hm')})",
            readings,
            conds,
        )
    return None


def judge_lps(
    code: str, st: Mapping[str, Any], ctx: Mapping[str, Any], role: Mapping[str, Any]
) -> Hit | None:
    """② 首板后缩量回踩(维科夫 LPS · 纯函数).

    对象:近 1~10 日放量真封首板(`ctx.ignition`)。
    - `broken` 盘中跌破点火位(日内最低 < 点火位 − 容差 · 放弃条款「收盘跌破点火位」的盘中预警)
    - `hold` 不破点火位 ∧ 现价在点火位上方 0~3%或 5 / 10 日线 ± 带宽(且在点火位上方)∧
      缩量(今日节奏 ≤ 首板日量 × 50% 或 时段校正量比 < 0.6)∧ ≥ `NO_NEW_LOW_MIN` 分钟不再创新低 ∧ 现价未封涨停
    """
    ign = ctx.get("ignition")
    if not ign:
        return None
    level = _f(ign.get("level"))
    price, lo = _f(st.get("price")), _f(st.get("day_low"))
    if level is None or price is None or lo is None:
        return None
    readings: dict[str, Any] = {
        "ignition": dict(ign),
        "price": price,
        "day_low": lo,
        "low_hm": st.get("low_hm"),
        "pct": _r(st.get("pct")),
        "dist_to_level_pct": _r(_pct(price, level)),
        "ma5": ctx.get("ma5"),
        "ma10": ctx.get("ma10"),
        "rvol_day": _r(st.get("rvol_day")),
    }
    if below_level(lo, level):
        return Hit(
            code,
            EV_LPS,
            "broken",
            f"盘中跌破点火位 {level}(低 {lo} @{st.get('low_hm')} · 首板 {ign.get('date')} 距 {ign.get('dist_td')} 日)",
            readings,
            {"above_level": False},
        )
    cum, rv = _f(st.get("cum_vol")), _f(st.get("rvol_day"))
    fb_vol = _f(ign.get("volume"))
    share = None
    if st.get("now_hm"):
        share = sum(minute_share(b) for b in _minutes_upto(str(st["now_hm"])))
    pace = (cum / share / fb_vol) if (cum is not None and share and fb_vol) else None
    readings["pace_vs_ignition_day"] = _r(pace)
    above_max = LPS_ABOVE_MAX_PCT
    band = SUPPORT_BAND_PCT
    near_level = level <= price <= level * (1 + above_max / 100.0)
    near_ma = any(
        m is not None and price >= level and abs(price / m - 1) * 100 <= band
        for m in (_f(ctx.get("ma5")), _f(ctx.get("ma10")))
    )
    shrink: bool | None
    if pace is None and rv is None:
        shrink = None
    else:
        shrink = bool(
            (pace is not None and pace <= LPS_IGN_VOL_FRAC)
            or (rv is not None and rv < LPS_RVOL_MAX)
        )
    lu = _f(ctx.get("limit_up"))
    msl = st.get("minutes_since_low")
    conds = {
        "above_level": True,
        "near_level_or_ma": near_level or near_ma,
        "volume_shrink": shrink,
        "no_new_low": None if msl is None else msl >= NO_NEW_LOW_MIN,
        "not_sealed": None if lu is None else price < lu - PX_TICK_EPS,
        "first_pullback": ign.get("first_pullback"),
        "heavy_volume_warning": None if rv is None else rv > 1.0,
    }
    core = ("near_level_or_ma", "volume_shrink", "no_new_low")
    if all(conds[k] is True for k in core) and conds["not_sealed"] is not False:
        where = f"点火位上方 {readings['dist_to_level_pct']}%" if near_level else "5/10 日线附近"
        return Hit(
            code,
            EV_LPS,
            "hold",
            f"缩量回踩不破点火位 {level}({where} · 节奏/首板 {readings['pace_vs_ignition_day']} · "
            f"量比 {readings['rvol_day']} · 首板 {ign.get('date')} 距 {ign.get('dist_td')} 日)",
            readings,
            conds,
        )
    return None


def _minutes_upto(now_hm: str) -> list[str]:
    """09:30 到 now_hm(含)的交易分钟标签(午休除外)."""
    out: list[str] = []
    end = _hm_min(now_hm)
    for a, b, _ in VOLUME_PROFILE:
        for m in range(_hm_min(a), _hm_min(b) + 1):
            if m <= end:
                out.append(f"{m // 60:02d}:{m % 60:02d}")
    return out


def spring_window_reclaim(
    all_bars: Sequence[Bar], pc: float, *, start_hm: str, end_hm: str
) -> dict[str, Any] | None:
    """③ 的同一把尺在 [start_hm, end_hm] 这段窗里判一次(纯函数 · C3 午后版本):窗内下探到昨收下方 ∧ 低点后首次「收盘站上昨收
    或分时均价(全天累计)」在低点后 ≤ `SPRING_RECLAIM_MAX_MIN` 分钟 ∧ 收回段每分钟量 < 下探段每分钟量 ⇒ 读数;否则 None.
    关键位不破由调用方先核(全天日低)。"""
    seq = [b for b in all_bars if b.hm <= end_hm]
    win = [i for i, b in enumerate(seq) if b.hm >= start_hm]
    if not win:
        return None
    lo_w = min(seq[i].l for i in win)
    if not below_level(lo_w, pc):
        return None
    i_low = next(i for i in win if seq[i].l <= lo_w)
    cum_pv = cum_v = 0.0
    vw: list[float] = []
    for b in seq:
        cum_pv += b.c * b.v
        cum_v += b.v
        vw.append(cum_pv / cum_v if cum_v > 0 else b.c)
    j_rec = next(
        (
            j
            for j in range(i_low + 1, len(seq))
            if not below_level(seq[j].c, pc) or seq[j].c >= vw[j] - 1e-9
        ),
        None,
    )
    if j_rec is None:
        return None
    mins = _hm_min(seq[j_rec].hm) - _hm_min(seq[i_low].hm)
    dip = [seq[i] for i in win if i <= i_low]
    rec = seq[i_low + 1 : j_rec + 1]
    if mins > SPRING_RECLAIM_MAX_MIN or not dip or not rec:
        return None
    dip_rate = sum(b.v for b in dip) / len(dip)
    rec_rate = sum(b.v for b in rec) / len(rec)
    if not rec_rate < dip_rate:
        return None
    return {
        "dip_low": lo_w,
        "dip_low_hm": seq[i_low].hm,
        "reclaim_hm": seq[j_rec].hm,
        "reclaim_close": seq[j_rec].c,
        "reclaim_to": "昨收" if not below_level(seq[j_rec].c, pc) else "分时均价",
        "reclaim_minutes": mins,
        "dip_vol_per_min": round(dip_rate, 1),
        "reclaim_vol_per_min": round(rec_rate, 1),
    }


def judge_spring(
    code: str,
    st: Mapping[str, Any],
    ctx: Mapping[str, Any],
    role: Mapping[str, Any],
    auction: Bar | None,
    bars: Sequence[Bar],
    *,
    now_hm: str,
) -> Hit | None:
    """③ 弱转强(维科夫 Spring · 纯函数).

    对象:昨日断板 / 首阴(`ctx.spring_pre`)。关键位 = 昨日最低价(🪦 12-03 B-5:剧本战法 ③ 那一支随夜里清单退役 · 死分支已删)。
    - `broken` 日内最低跌破关键位(全天任何时刻 · 收回之后再破也报 —— 那是状态变化)
    - `reclaim` 10:00 前:低开或下探到昨收下方 ∧ 不破关键位 ∧ 低点后首次「收盘站上昨收或分时均价」的那根在
      低点后 ≤ 30 分钟且不晚于 10:00 ∧ 收回段每分钟量 < 下探段每分钟量(收回不靠放量)
    - `timeout` 10:00 前下探过、但到 10:00 没有在 30 分钟内收回(放弃条款)
    形态只看 10:00 及之前的路径(之后创新低不改判 —— 判据冻结在蓝图写的窗口里);
    10:00 前一直在昨收上方 ⇒ 不是这个形态 ⇒ 无事件;收回了但收回段放量 ⇒ 不确认、也不算超时 ⇒ 无事件。
    """
    if not ctx.get("spring_pre"):
        return None
    key, pc = _f(ctx.get("prev_low")), _f(ctx.get("prev_close"))
    lo = _f(st.get("day_low"))
    if key is None or pc is None or lo is None or not bars:
        return None
    deadline = SPRING_DEADLINE_HM
    seq: list[Bar] = [
        b for b in ([auction] if auction is not None else []) + list(bars) if b.hm <= deadline
    ]
    readings: dict[str, Any] = {
        "precondition": ctx.get("spring_pre"),
        "prev_boards": ctx.get("prev_boards"),
        "key_level": key,
        "prev_close": pc,
        "day_low": lo,
        "low_hm": st.get("low_hm"),
        "open_pct": _r(st.get("open_pct")),
        "pct": _r(st.get("pct")),
        "ma5": ctx.get("ma5"),
    }
    if below_level(lo, key):
        return Hit(
            code,
            EV_SPRING,
            "broken",
            f"下探跌破关键位(昨低 {key} · 今低 {lo} @{st.get('low_hm')})",
            readings,
            {"above_key": False},
        )
    if now_hm >= SPRING_PM_FROM_HM:
        # 🔴 C3 午后版本(同一把尺 · 窗换成下午):午后下探到昨收下 ∧ 不破关键位 ∧ 30 分钟内收回 ∧ 收回段量更轻
        all_bars: list[Bar] = ([auction] if auction is not None else []) + list(bars)
        pm = spring_window_reclaim(
            all_bars, pc, start_hm=SPRING_PM_FROM_HM, end_hm=min(now_hm, SPRING_PM_UNTIL_HM)
        )
        if pm is not None:
            return Hit(
                code,
                EV_SPRING,
                "reclaim_pm",
                f"午后下探不破昨低 {key}(低 {pm['dip_low']} @{pm['dip_low_hm']})· {pm['reclaim_hm']} 收回"
                f"{pm['reclaim_to']}({pm['reclaim_minutes']} 分钟 · 收回段量更轻)",
                {**readings, **pm},
                {
                    "above_key": True,
                    "dipped_below_prev_close": True,
                    "reclaim_within_min": True,
                    "reclaim_lighter_volume": True,
                    "window": f"{SPRING_PM_FROM_HM}~{SPRING_PM_UNTIL_HM}",
                },
            )
    if not seq:
        return None
    lo_pre = min(b.l for b in seq)
    if not below_level(lo_pre, pc):
        return None
    i_low = next(i for i, b in enumerate(seq) if b.l <= lo_pre)
    cum_pv = cum_v = 0.0
    vw: list[float] = []
    for b in seq:
        cum_pv += b.c * b.v
        cum_v += b.v
        vw.append(cum_pv / cum_v if cum_v > 0 else b.c)
    j_rec = next(
        (
            j
            for j in range(i_low + 1, len(seq))
            if not below_level(seq[j].c, pc) or seq[j].c >= vw[j] - 1e-9
        ),
        None,
    )
    readings["dip_low"] = lo_pre
    readings["dip_low_hm"] = seq[i_low].hm
    in_time = False
    if j_rec is not None:
        mins = _hm_min(seq[j_rec].hm) - _hm_min(seq[i_low].hm)
        in_time = mins <= SPRING_RECLAIM_MAX_MIN
        dip = seq[: i_low + 1]
        rec = seq[i_low + 1 : j_rec + 1]
        dip_rate = sum(b.v for b in dip) / len(dip)
        rec_rate = sum(b.v for b in rec) / len(rec)
        conds = {
            "above_key": True,
            "dipped_below_prev_close": True,
            "reclaim_within_min": in_time,
            "reclaim_before_deadline": True,
            "reclaim_lighter_volume": rec_rate < dip_rate,
        }
        readings.update(
            reclaim_hm=seq[j_rec].hm,
            reclaim_close=seq[j_rec].c,
            reclaim_minutes=mins,
            dip_vol_per_min=round(dip_rate, 1),
            reclaim_vol_per_min=round(rec_rate, 1),
        )
        if all(v is True for v in conds.values()):
            return Hit(
                code,
                EV_SPRING,
                "reclaim",
                f"下探不破昨低 {key}(低 {lo_pre} @{seq[i_low].hm})· {seq[j_rec].hm} 收回"
                f"{'昨收' if not below_level(seq[j_rec].c, pc) else '分时均价'}({mins} 分钟 · 收回段量更轻)",
                readings,
                conds,
            )
    if now_hm >= deadline and not in_time:
        return Hit(
            code,
            EV_SPRING,
            "timeout",
            f"{deadline} 前没收回(昨收 {pc} · 下探低 {lo_pre} @{seq[i_low].hm} · 现 {_r(st.get('pct'))}%)",
            readings,
            {"above_key": True, "reclaimed_in_time": False},
        )
    return None


def judge_tail(
    code: str,
    st: Mapping[str, Any],
    ctx: Mapping[str, Any],
    role: Mapping[str, Any],
    bars: Sequence[Bar],
    *,
    now_hm: str,
    sector: Mapping[str, Any] | None = None,
    mkt_blowup_rate: float | None = None,
    gear: str | None = None,
) -> Hit | None:
    """④ 尾盘确认(纯函数 · 盯盘面 ∪ 持仓 · 14:30 后).

    - 已涨停封死 ⇒ 无事件(放弃条款)
    - `sneak` 14:45 后任一 3 分钟窗收盘涨幅 > 3%⇒ 尾盘偷袭(放弃条款 · 次日常低开)
    - `confirm` 涨幅 > 0 ∧ 现价在日内区间上 20% ∧ 分时多数时间在均价上方;
      环境(已知不满足才拦):涨幅 > 所在板块中位 · 簇当天有封板 · 市场炸板率 < 环境档炸板潮线;
      环境档只印在 `readings['gear']`、不进成立条件(`tail_confirm.gear_not_switch` · 档位只管钱)
    """
    if now_hm < TAIL_FROM_HM:
        return None
    price, pct = _f(st.get("price")), _f(st.get("pct"))
    rp, av = _f(st.get("range_pos")), _f(st.get("above_vwap_share"))
    if price is None or pct is None or rp is None or av is None:
        return None
    lu = _f(ctx.get("limit_up"))
    if lu is not None and price >= lu - PX_TICK_EPS:
        return None
    sneak_lim = SNEAK_PCT
    sneak = max_rise_after(bars, SNEAK_FROM_HM, SNEAK_WINDOW_MIN)
    readings: dict[str, Any] = {
        "pct": _r(pct),
        "range_pos": _r(rp),
        "above_vwap_share": _r(av),
        "vwap_rel": _r(st.get("vwap_rel")),
        "sneak_max_rise_pct": _r(sneak),
        "sector": dict(sector) if sector else None,
        "mkt_blowup_rate": mkt_blowup_rate,
        "gear": gear,
    }
    if sneak is not None and sneak > sneak_lim:
        return Hit(
            code,
            EV_TAIL,
            "sneak",
            f"尾盘偷袭:{SNEAK_FROM_HM} 后 {SNEAK_WINDOW_MIN} 分钟急拉 {_r(sneak)}% > {round(sneak_lim, 1)}%(放弃条款)",
            readings,
            {"sneak": True},
        )
    from src.analytics.env_gear import BLOWUP_LOSS_MIN

    med = _f((sector or {}).get("median_pct"))
    newlim = (sector or {}).get("sealed_n")
    conds = {
        "pct_positive": pct > 0,
        "range_top": rp >= TAIL_RANGE_POS_MIN,
        "mostly_above_vwap": av > TAIL_ABOVE_VWAP_MIN,
        "beats_sector_median": None if med is None else pct > med,
        "cluster_new_limit": None if newlim is None else newlim >= 1,
        "no_blowup_wave": None if mkt_blowup_rate is None else mkt_blowup_rate < BLOWUP_LOSS_MIN,
    }
    if all(
        conds[k] is True for k in ("pct_positive", "range_top", "mostly_above_vwap")
    ) and not _known_false(conds):
        unk = [k for k, v in conds.items() if v is None]
        return Hit(
            code,
            EV_TAIL,
            "confirm",
            f"尾盘站稳:涨 {_r(pct)}% · 区间位置 {_r(rp)} · 均价上方 {round(av * 100)}% 时间"
            + (f" · 未核:{'/'.join(unk)}" if unk else ""),
            readings,
            conds,
        )
    return None


def judge_first_seal(
    code: str,
    st: Mapping[str, Any],
    ctx: Mapping[str, Any],
    role: Mapping[str, Any],
    bars: Sequence[Bar],
) -> Hit | None:
    """⑦ 线内龙头当天首次封板(纯函数 · W2b):线内龙头 ∧ 现在封着 ∧ 今天还没炸过(炸过再封是 ① 的 `reseal`).

    涨停路径与 ① 同一把尺(`limit_path` · 读数表 `blowup_cnt` 同口径)· 同票同类当天只推一次(`dedupe`)。"""
    if not role.get("is_leader") or st.get("price") is None:
        return None
    lp = limit_path(bars, _f(ctx.get("limit_up")))
    if not lp or not lp.get("sealed_now") or (lp.get("blowup_cnt") or 0) > 0:
        return None
    return Hit(
        code,
        EV_FIRST_SEAL,
        "sealed",
        f"线内龙头首次封板(首次触板 {lp.get('first_touch_hm')} · 还没炸过)",
        {
            "price": st.get("price"),
            "limit_up": ctx.get("limit_up"),
            "limit_path": lp,
            "pct": _r(st.get("pct")),
        },
        {"is_leader": True, "sealed_now": True, "blowup_cnt": 0},
    )


def judge_breakout(
    code: str,
    st: Mapping[str, Any],
    ctx: Mapping[str, Any],
    role: Mapping[str, Any],
    bars: Sequence[Bar],
    *,
    rvol_min: float | None = None,
) -> Hit | None:
    """⑧ 突破起步(纯函数 · W2b):最近 `SOW_WINDOW_MIN` 分钟放量(时段校正量比 ≥ `rvol_min` · 🔴 12-03 B-5:接「放量不涨」同一个
    滚动键 `form.effort_rvol_min` 的当拍值 · 不给 ⇒ `EFFORT_RVOL_MIN`)把现价推过 **日内平台**(窗前的日内最高 · 窗前至少
    `WYCKOFF_WINDOW_MIN` 根 bar 才算有平台)或 **前高**(昨日最高 · 窗前还没越过)· 现价未封涨停(封了就不是起步)。
    读数缺 ⇒ None;分钟线不足 `BREAKOUT_MIN_BARS` 根 ⇒ None(形态格印 `unknown` 不印「否」· `forms_of`)。"""
    if len(bars) < BREAKOUT_MIN_BARS:
        return None
    price, rv = _f(st.get("price")), _f(st.get(f"rvol_{SOW_WINDOW_MIN}"))
    if price is None or rv is None:
        return None
    lu = _f(ctx.get("limit_up"))
    if lu is not None and price >= lu - PX_TICK_EPS:
        return None
    before = bars[:-SOW_WINDOW_MIN]
    plat_hi = max(b.h for b in before)
    prev_hi = _f(ctx.get("prev_high"))
    kinds: list[str] = []
    if price > plat_hi + PX_TICK_EPS:
        kinds.append("platform")
    if prev_hi is not None and price > prev_hi + PX_TICK_EPS and plat_hi <= prev_hi + PX_TICK_EPS:
        kinds.append("prev_high")
    readings = {
        "price": price,
        "platform_high": plat_hi,
        "prev_high": prev_hi,
        f"rvol_{SOW_WINDOW_MIN}": _r(rv),
        "pct": _r(st.get("pct")),
        "limit_up": lu,
    }
    th = float(rvol_min) if rvol_min is not None else EFFORT_RVOL_MIN
    readings["rvol_min"] = round(th, 3)
    conds = {"volume": rv >= th, "above_level": bool(kinds), "not_sealed": True}
    if not kinds or rv < th:
        return None
    what = " / ".join(
        {"platform": f"日内平台 {plat_hi}", "prev_high": f"昨日最高 {prev_hi}"}[k] for k in kinds
    )
    return Hit(
        code,
        EV_BREAKOUT,
        "+".join(kinds),
        f"放量突破 {what}(近 {SOW_WINDOW_MIN} 分钟量比 {_r(rv)} · 现 {price} · 未封板)",
        readings,
        conds,
    )


def max_rise_after(bars: Sequence[Bar], from_hm: str, window: int) -> float | None:
    """`from_hm` 起(含该分钟收盘作基准)任一 `window` 分钟窗的最大收盘涨幅 %(纯函数)· 窗不足 ⇒ None."""
    idx = [i for i, b in enumerate(bars) if b.hm >= from_hm]
    if not idx:
        return None
    best: float | None = None
    for j in idx:
        k = j - window
        if k < idx[0] or k < 0:
            continue
        r = _pct(bars[j].c, bars[k].c)
        if r is not None and (best is None or r > best):
            best = r
    return best


def sow_levels(ctx: Mapping[str, Any], role: Mapping[str, Any]) -> dict[str, float]:
    """⑤ 关键位(纯函数):止损位(剧本 / 持仓剧本)· 点火位 · 买点下沿 · 20 日最低 · 昨日最低(有条件)· 缺的不列.

    昨日最低只在它**是关键位**时列入:龙头(「跌破昨日最低价」)/ 断板·首阴对象(关键位 = 昨低)· 🪦 剧本战法那一支(死分支)12-03 B-5 删。
    回放:主板票日里 46% 盘中跌破过昨低、其中 66% 有一根 5 分钟量比 ≥ 2 ⇒ 对普通持仓它约 31% 的票日都会响,不是关键位而是日常波动。
    🔴 W2b:止损位只认持仓剧本的(夜里买单的剧本止损随买单退)· 买区下沿那一位随买区退。
    """
    yday_key = bool(role.get("is_leader") or ctx.get("spring_pre"))
    lv: dict[str, float | None] = {
        "stop": _f(role.get("holding_stop")),
        "ignition": _f((ctx.get("ignition") or {}).get("level")),
        "yday_low": _f(ctx.get("prev_low")) if yday_key else None,
        "prev20_low": _f(ctx.get("prev20_low")),
    }
    return {k: v for k, v in lv.items() if v is not None and v > 0}


def sow_breaks(
    bars: Sequence[Bar], levels: Mapping[str, float], avg_vol: float | None
) -> dict[str, dict[str, Any]]:
    """⑤ 当日已发生的放量破位(纯函数 · 只增不减):某根收盘 < 关键位 − 容差 ∧ 截至该根 5 分钟时段校正量比 ≥ 阈值."""
    out: dict[str, dict[str, Any]] = {}
    if not bars or not levels or not avg_vol:
        return out
    for j, b in enumerate(bars):
        for name, lv in levels.items():
            if name in out or not below_level(b.c, lv):
                continue
            rv = rvol(bars[max(0, j - SOW_WINDOW_MIN + 1) : j + 1], avg_vol)
            if rv is not None and rv >= SOW_RVOL_MIN:
                out[name] = {"hm": b.hm, "close": b.c, "level": lv, "rvol_5": round(rv, 2)}
    return out


def judge_sow(
    code: str,
    st: Mapping[str, Any],
    ctx: Mapping[str, Any],
    role: Mapping[str, Any],
    bars: Sequence[Bar],
) -> Hit | None:
    """⑤ 放量破位(维科夫 SOW · 纯函数)· state = 已放量跌破的关键位集合(按优先序拼接 · 新位被破才变)."""
    avg = _f(ctx.get("avg_vol"))
    levels = sow_levels(ctx, role)
    if not bars or not avg or not levels:
        return None
    br = sow_breaks(bars, levels, avg)
    if not br:
        return None
    names = [k for k in SOW_LEVEL_ORDER if k in br]
    first = br[names[0]]
    return Hit(
        code,
        EV_SOW,
        "+".join(names),
        "放量跌破 "
        + " · ".join(
            f"{SOW_LEVEL_CN[k]} {br[k]['level']}(@{br[k]['hm']} 量比 {br[k]['rvol_5']})"
            for k in names
        )
        + f" · 现 {_r(st.get('pct'))}%",
        {"breaks": br, "levels": dict(levels), "pct": _r(st.get("pct")), "price": st.get("price")},
        {"volume_break": True, "first_break_hm": first["hm"]},
    )


_NUM = r"([+\-]?\s*\d+(?:\.\d+)?)\s*%"
_MISS_PATTERNS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"(?:<=|<|≤)\s*" + _NUM), 1),
    (re.compile(r"(?:低于|不足|小于|不到|未达|未到)\s*" + _NUM), 1),
    (re.compile(r"低开\s*(?:超过|大于|>=|≥|>)?\s*(\d+(?:\.\d+)?)\s*%"), -1),
    (re.compile(r"(?:跌幅|下跌|跌)\s*(?:超过|大于|>=|≥|>)\s*(\d+(?:\.\d+)?)\s*%"), -1),
)
_MISS_NO_NUMBER = re.compile(r"低开|绿盘|翻绿|平开以下")
_BLAST = re.compile(r"爆量|放量")


def parse_miss_tier(text: Any) -> tuple[float | None, bool]:
    """剧本竞价 `miss` 档一句 → (竞价涨幅低于多少 % 算不及预期, 是否写了「爆量 / 放量」)· 纯函数 · 解析不出 ⇒ (None, …).

    认的写法:「< −2%」「≤-1.5%」「低于 −2%」「不足 0%」「低开超过 2%」「跌超过 3%」;只写「低开 / 绿盘」⇒ 0%。
    多个数取第一个命中的;全角 / 减号(− -)先归一。
    """
    s = str(text or "")
    if not s.strip():
        return None, False
    s = (
        s.replace("−", "-")
        .replace("－", "-")
        .replace("％", "%")
        .replace("＜", "<")
        .replace("≦", "≤")
    )
    blast = bool(_BLAST.search(s))
    for pat, sign in _MISS_PATTERNS:
        m = pat.search(s)
        if m:
            v = float(m.group(1).replace(" ", ""))
            return (v if sign > 0 else -abs(v)), blast
    if _MISS_NO_NUMBER.search(s):
        return 0.0, blast
    return None, blast


_RULER_LABEL = {
    "peer_prev_limit_up": "昨日涨停同类",
    "own": "本票历史",
    "market": "全市场",
    "market_peer_short": "全市场(昨日涨停同类不足)",
}


def blast_ruler(auc: Mapping[str, Any]) -> tuple[str, float | None]:
    """⑥ 判爆量用哪把尺(纯函数)· 返 (尺名, 分位).

    昨日涨停 ⇒ 同类分位(同类不足 ⇒ 退回全市场并标明);**不用本票历史** —— 本票存档大多是普通日,
    首板次日和自己比同样天然偏高(与全市场分位同一个偏差)。非昨日涨停 ⇒ 本票历史(≥20 日)> 全市场。
    """
    if auc.get("prev_limit_up"):
        peer = _f(auc.get("ratio_pctile_peer"))
        if peer is not None:
            return "peer_prev_limit_up", peer
        return "market_peer_short", _f(auc.get("ratio_pctile_market"))
    own = _f(auc.get("ratio_pctile_own"))
    if own is not None:
        return "own", own
    return "market", _f(auc.get("ratio_pctile_market"))


def judge_auction(
    code: str, role: Mapping[str, Any], auc: Mapping[str, Any] | None
) -> tuple[Hit | None, str | None]:
    """⑥ 竞价不及预期(纯函数)· 返 (事件, 解析不出时的说明).

    持仓剧本 `auction.miss`(🔴 W2b:清单剧本那一半随夜里买单退):竞价涨幅 < 档位阈值 ⇒ `miss`;
    档位写了「爆量 / 放量」且竞价额 / 昨日额的同类分位(`blast_ruler`)≥ `AUCTION_BLAST_PCTILE` ⇒ 也算 `miss`。
    竞价读数缺 ⇒ 无事件;档位一句解析不出数也没写爆量 ⇒ 无事件 + 说明(摘要行列出)。
    """

    def _has_miss(t: Any) -> bool:
        return isinstance(t, Mapping) and bool(
            t.get("miss") or t.get("miss_px") is not None or t.get("miss_price") is not None
        )

    tiers = role.get("holding_auction")
    if not isinstance(tiers, Mapping) or not _has_miss(tiers):
        return None, None
    if not auc:
        return None, None
    ap = _f(auc.get("auction_pct"))
    ruler, pctl = blast_ruler(auc)
    thr, blast_clause = parse_miss_tier(tiers.get("miss"))
    # 剧本可选数值字段 `miss_below_pct`(2026-10-12用户拍板)优先于从文字档里解析出的数
    num = tiers.get("miss_below_pct")
    if isinstance(num, (int, float)) and not isinstance(num, bool):
        thr = float(num)
    # 🔴 2026-11-09(整链设计稿 §11.1 · P2 写口):买入剧本的不及档改成**死线价** `miss_px`(旧同义 `miss_price`)+ `miss_ref`
    #    (引证伪 / 止损 / 关键位)⇒ 有死线价就按竞价价 < 死线判(优先于百分比);没有才走旧的百分比 / 文字
    dead = _f(tiers.get("miss_px") if tiers.get("miss_px") is not None else tiers.get("miss_price"))
    aprice = _f(auc.get("auction_price"))
    if dead is None and thr is None and not blast_clause:
        return None, f"{code} miss 档「{str(tiers.get('miss'))[:40]}」解析不出阈值"
    if dead is not None:
        below = None if aprice is None else aprice < dead - PX_TICK_EPS
    else:
        below = None if (thr is None or ap is None) else ap < thr
    blast = None if (not blast_clause or pctl is None) else pctl >= AUCTION_BLAST_PCTILE
    readings = {
        "auction_pct": ap,
        "miss_below_pct": thr,
        "miss_px": dead,
        "miss_ref": tiers.get("miss_ref"),
        "auction_price": aprice,
        "miss_text": str(tiers.get("miss") or "")[:80],
        "amount_ratio_vs_prev_day": auc.get("amount_ratio_vs_prev_day"),
        "ratio_pctile_market": _f(auc.get("ratio_pctile_market")),
        "ratio_pctile_own": auc.get("ratio_pctile_own"),
        "ratio_pctile_peer": auc.get("ratio_pctile_peer"),
        "blast_ruler": ruler,
        "blast_clause": blast_clause,
        "tier_source": "holding_script",
    }
    if below or blast:
        why = []
        if below and dead is not None:
            why.append(
                f"竞价 {aprice} < 剧本死线 {dead}(miss_ref={tiers.get('miss_ref') or '?'} · 论点死线)"
            )
        elif below:
            why.append(f"竞价 {_r(ap)}% < 剧本 miss 档 {thr}%")
        if blast:
            why.append(
                f"竞价爆量(额比{_RULER_LABEL[ruler]}分位 {_r(pctl)} ≥ {AUCTION_BLAST_PCTILE})"
            )
        return Hit(
            code,
            EV_AUCTION,
            "miss",
            " · ".join(why),
            readings,
            {"below_tier": below, "blast": blast},
        ), None
    return None, None


# ══ 纯函数 · 一只票一轮 + 去重 ═══════════════════════════════════════════════


def collect_hits(
    code: str,
    *,
    role: Mapping[str, Any],
    ctx: Mapping[str, Any],
    auction_bar: Bar | None,
    bars: Sequence[Bar],
    now_hm: str,
    auc: Mapping[str, Any] | None = None,
    cluster: Mapping[str, Any] | None = None,
    mkt_blowup_rate: float | None = None,
    gear: str | None = None,
    wyckoff: Mapping[str, Any] | None = None,
) -> tuple[list[Hit], dict[str, Any], list[str]]:
    """一只票一轮:六类判据全跑(纯函数)· 返 (候选事件, 本票读数, 说明)· `wyckoff` = 维科夫四个门槛(不给 ⇒ 常量)."""
    notes: list[str] = []
    hits: list[Hit] = []
    h6, note = judge_auction(code, role, auc)
    if h6:
        hits.append(h6)
    if note:
        notes.append(note)
    st = intraday_stats(
        auction_bar, bars, prev_close=_f(ctx.get("prev_close")), avg_vol=_f(ctx.get("avg_vol"))
    )
    wy = wyckoff_readings(st, wyckoff)
    if bars:
        for h in (
            judge_leader(code, st, ctx, role, bars, cluster=cluster),
            judge_lps(code, st, ctx, role),
            judge_spring(code, st, ctx, role, auction_bar, bars, now_hm=now_hm),
            judge_tail(
                code,
                st,
                ctx,
                role,
                bars,
                now_hm=now_hm,
                sector=cluster,
                mkt_blowup_rate=mkt_blowup_rate,
                gear=gear,
            ),
            judge_sow(code, st, ctx, role, bars),
            judge_first_seal(code, st, ctx, role, bars),
            judge_breakout(
                code, st, ctx, role, bars, rvol_min=_f((wyckoff or {}).get("effort_rvol_min"))
            ),
        ):
            if h is not None:
                hits.append(h)
    reading = {
        **{k: (_r(v, 4) if isinstance(v, float) else v) for k, v in st.items()},
        "wyckoff": wy,
        "prev_close": ctx.get("prev_close"),
        "prev_low": ctx.get("prev_low"),
        "limit_up": ctx.get("limit_up"),
        "avg_vol": ctx.get("avg_vol"),
        "spring_pre": ctx.get("spring_pre"),
        "ignition_level": (ctx.get("ignition") or {}).get("level"),
    }
    for h in hits:
        h.readings.setdefault("wyckoff", wy)
        h.readings.setdefault("now_hm", st.get("now_hm") or now_hm)
    return hits, reading, notes


def dedupe_state(h: Hit) -> str:
    """去重用的态(纯函数 · W2b 回修 3 · 评审 C.2):龙头分歧的炸板 / 回封带上当天炸板次数(`blowup#2` · `reseal#2`).

    两拍引擎之间「回封 → 再炸」会让候选态仍是 `blowup`、与上一条已推的同态而被吞;带上次数 ⇒ 第二次炸板 / 第二次回封是新的一条。
    事件行的 `state` 本身不变(写口按 `state='reseal'` 认回封排队)· 次数读不到 ⇒ 照旧用 `state`。"""
    if h.event_type == EV_LEADER and h.state in ("blowup", "reseal"):
        n = _f((h.readings.get("limit_path") or {}).get("blowup_cnt"))
        if n:
            return f"{h.state}#{int(n)}"
    return h.state


def dedupe(hits: Iterable[Hit], emitted: Mapping[tuple[str, str], str]) -> list[Hit]:
    """同票同类当天只推一次 · 状态变化再推(纯函数):与当天最近一次已推的去重态(`dedupe_state`)相同 ⇒ 丢."""
    out: list[Hit] = []
    seen = dict(emitted)
    for h in hits:
        k = (h.code, h.event_type)
        ds = dedupe_state(h)
        if seen.get(k) == ds:
            continue
        seen[k] = ds
        out.append(h)
    return out


#: 🔴 2026-11-09 叫醒去重(作战台设计 C2):这几类形态「离开后再回来 ∧ 距上次推 ≥ `minute_watch.REARM_MIN_GAP_MIN` 分钟」可再推一次
#:   (放量破位 `sow_break` 的态是「已破关键位集合 · 只增不减」· 竞价不及预期一天一次 —— 不在此列)
REARM_EVENT_TYPES: frozenset[str] = frozenset(
    {EV_LEADER, EV_LPS, EV_SPRING, EV_TAIL, EV_BREAKOUT, EV_TREND, EV_CONTRA}
)
#: 🔴 W2b 回修 4(评审 D)→ 主会话调整 1:同一对象同一类叫醒事件(按事件流里的名字)至少隔 `minute_watch.REARM_MIN_GAP_MIN` 分钟才再叫,
#:   **只施于「可不答」的形态事件**(突破态 `platform` ↔ `platform+prev_high` 来回互换这类「盘面没实质变化的来回叫」)。
#:   必答 / 必读的事件不按时间间隔限,只按状态去重(`dedupe_state` 带炸板次数:第二次回封 = 次数加一 = 新的一条;回封后的买入窗只有
#:   10 分钟,不能等 15 分钟)。隔不够的那一拍不记已推,下一拍仍是「状态变了」再试(过了 15 分钟还成立就叫 · 不丢)。
GAP_EVENT_TYPES: frozenset[str] = REARM_EVENT_TYPES | {EV_FIRST_SEAL}


# rule:desk.rearm_dedupe
def gap_blocked(
    h: Hit,
    role: Mapping[str, Any],
    last_at: Mapping[tuple[str, str], datetime],
    now: datetime,
) -> bool:
    """「可不答」的这一条离同一对象同一类(事件流名字)上一次叫醒不足 15 分钟 ⇒ True(纯函数 · 必答 / 必读一律 False)."""
    from src.fetch.line_pulse import ANSWER_DIGEST, ANSWER_MAY, answer_of
    from src.fetch.minute_watch import REARM_MIN_GAP_MIN

    if h.event_type not in GAP_EVENT_TYPES:
        return False
    w = wake_name(h.event_type, h.state, role)
    # 包 B2:只进定时一页的(龙头首封 · 秒级回封 · 范围外的买点形态)同样隔 15 分钟 —— 来回互换的态不该把一页刷满
    if answer_of(w, wake_scope(h, role)) not in (ANSWER_MAY, ANSWER_DIGEST):
        return False
    t = last_at.get((h.code, w))
    return t is not None and now - t < timedelta(minutes=REARM_MIN_GAP_MIN)


# rule:desk.rearm_dedupe
def rearm_dedupe(
    hits: Iterable[Hit],
    emitted: Mapping[tuple[str, str], str],
    rearm: dict[str, dict[str, Any]],
    *,
    judged: set[str],
    now_hm: str,
    vetoed: Mapping[str, frozenset[str] | None] | set[str] | None = None,
    blocked: Callable[[Hit], bool] | None = None,
) -> list[Hit]:
    """C2 去重(纯函数 · 就地更新 `rearm`):先照 `dedupe`(状态变化照推);同态的,在 `REARM_EVENT_TYPES` 里且这形态**离开过**
    (中间某一轮判得出而没出这一态)、距上次推 ≥ 15 分钟 ⇒ 再推一次(「同一形态离开后再回来」)。

    `rearm` = {'码|类|态': {last_fire, off}}(调用方从上一轮摘要行带过来、落进本轮摘要行);`judged` = 本轮读数齐、真判过的码
    (读数缺的那一轮不算「离开」);`vetoed` = 今天用户否过的买单 {码: 否过的入场类别}(`vetoed_kinds`)⇒ 同一类重来的那一次不再推(第一次照推 ·
    另一类买点照叫 · 12-03 B-10 · #1414)。"""
    from src.fetch.minute_watch import rearm_step

    hits = list(hits)
    for (
        (c, et),
        st,
    ) in emitted.items():  # 进程重启 / 摘要行缺 ⇒ 今天推过的照「推过 · 时刻未知」记(不重复推第一次)
        if et in REARM_EVENT_TYPES:
            rearm.setdefault(f"{c}|{et}|{st}", {"last_fire": "?", "off": False})
    on_now = {f"{h.code}|{h.event_type}|{dedupe_state(h)}" for h in hits}
    for k in list(rearm):
        code = k.split("|", 1)[0]
        if k not in on_now and code in judged:
            rearm[k] = rearm_step(rearm[k], False, now_hm)[1]
    first = dedupe(hits, emitted)
    first_ids = {id(h) for h in first}
    out: list[Hit] = []
    for h in hits:
        k = f"{h.code}|{h.event_type}|{dedupe_state(h)}"
        if blocked is not None and blocked(h):
            continue  # W2b 回修 4:隔不够 15 分钟 ⇒ 这一拍不叫、不记已推(下一拍再试)
        if id(h) in first_ids:
            rearm[k] = {"last_fire": now_hm, "off": False}
            out.append(h)
            continue
        if h.event_type not in REARM_EVENT_TYPES:
            continue
        prev = rearm.get(k) or {"last_fire": "?", "off": False}
        fire, rearm[k] = rearm_step(prev, True, now_hm)
        if fire and not veto_blocks(h, vetoed):
            out.append(h)
    return out


def vetoed_kinds(rows: Iterable[Mapping[str, Any]]) -> dict[str, frozenset[str] | None]:
    """今天否过的买单行 `{code, entry_class}` ⇒ {码: 否过的入场类别 · None = 认不出是哪一类}(纯函数 · 12-03 B-10 · #1414)."""
    out: dict[str, set[str] | None] = {}
    for r in rows:
        c = str(r.get("code") or "")
        if not c:
            continue
        ec = str(r.get("entry_class") or "").strip()
        if not ec or out.get(c, set()) is None:
            out[c] = None  # 有一张认不出类别 ⇒ 这只票按现行(重来的那一次一律不再叫)
            continue
        cur = out.setdefault(c, set())
        if cur is not None:
            cur.add(ec)
    return {c: (None if v is None else frozenset(v)) for c, v in out.items()}


def veto_blocks(h: Hit, vetoed: Mapping[str, frozenset[str] | None] | set[str] | None) -> bool:
    """重来的这一次(同一形态离开后再回来)要不要因「今天否过这只」压住(纯函数 · 12-03 B-10 · #1414)·
    🔴 只压**同一类**买点:否过的票出现另一类买点照叫;否过的那张认不出类别 / 这一条认不出类别 ⇒ 照现行压住(不改动作)。
    旧调用方传的是码的集合 ⇒ 照现行(码在里面就压)。"""
    from src.fetch.line_pulse import entry_classes_of

    if not vetoed or h.code not in vetoed:
        return False
    if not isinstance(vetoed, Mapping):
        return True
    kinds = vetoed.get(h.code)
    mine = entry_classes_of(wake_name(h.event_type, h.state, {}), h.event_type)
    if kinds is None or not mine:
        return True
    return bool(mine & kinds)


# ══ 读库 / 写库 ═══════════════════════════════════════════════════════════

_SQL_HOLDINGS = (
    "SELECT code, name FROM holdings WHERE account_id = 'main' AND closed_at IS NULL "
    "AND COALESCE(quantity_shares, 0) > 0"
)
_SQL_DAILY = """
SELECT code, trade_date, open, high, low, close, volume, adj_factor FROM (
  SELECT q.*, row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
  FROM daily_quotes q WHERE code = ANY(%(codes)s) AND trade_date < %(d)s
) t WHERE rn <= %(n)s ORDER BY code, trade_date DESC
"""
#: 🔴 W2b 回修 1:竞价全景同一个 task 后面还跟两条定点事件行(`auction_table` · `panic_leg_due` · category='anomaly')
#:   ⇒ 只认摘要行,否则读到事件行、持仓竞价段为空、`holding_auction_miss` 永远不出
_SQL_AUCTION = (
    "SELECT data_layer FROM intraday_analysis WHERE date = %(d)s AND task_id = 'auction_panorama' "
    "AND category = 'summary' ORDER BY id DESC LIMIT 1"
)
_SQL_MKT_BLOWUP = (
    "SELECT mkt_blowup_rate FROM intraday_readings_5min WHERE trade_date = %(d)s "
    "AND mkt_blowup_rate IS NOT NULL ORDER BY ts DESC LIMIT 1"
)
#: 当天每只票每类最近一条已推的去重态(W2b 回修 3 起写 `analysis_layer.dedupe_state` · 旧行没有 ⇒ 用 `state`)
_SQL_EMITTED = f"""
SELECT DISTINCT ON (code, et) code, et, st FROM (
  SELECT id, stock_codes->>0 AS code, analysis_layer->>'event_type' AS et,
         COALESCE(analysis_layer->>'dedupe_state', analysis_layer->>'state') AS st
  FROM intraday_analysis WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly'
) t ORDER BY code, et, id DESC
"""
_SQL_LAST_REARM = f"""
SELECT analysis_layer->'rearm' AS x FROM intraday_analysis
WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary' AND analysis_layer ? 'rearm'
ORDER BY id DESC LIMIT 1
"""
#: 当天每只票每个叫醒名字最近一次叫醒的时刻(W2b 回修 4 · 同对象同类 15 分钟间隔)
_SQL_LAST_WAKE_AT = f"""
SELECT DISTINCT ON (code, ev) code, ev, at FROM (
  SELECT id, stock_codes->>0 AS code, analysis_layer->'wake'->>'event' AS ev, data_layer->>'at' AS at
  FROM intraday_analysis WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly' AND analysis_layer ? 'wake'
) t ORDER BY code, ev, id DESC
"""
#: 今天用户否过的买入指令码(C2 再推排除 · 认同方向只否时点的不算 · 与 DEC-287 H-3 同向)
_SQL_VETOED_BUYS = """
SELECT DISTINCT code, basis_readings->>'entry_class' AS entry_class FROM desk_directives
WHERE trade_date = %(d)s AND user_response = 'vetoed' AND NOT COALESCE(timing_only, false)
  AND action IN ('buy', 'add', 'add_50', 'add_100', 'conditional_buy')
"""
_SQL_INSERT = f"""
INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer,
    analysis_layer, meta_layer, confidence, data_freshness, source_type, written_at)
VALUES (%(d)s, '{TASK_ID}', %(category)s, %(scope)s, NULL, %(codes)s, %(data)s, %(analysis)s, %(meta)s,
    NULL, 'L1', 'local_fetch', COALESCE(%(w)s::timestamptz, clock_timestamp()))
RETURNING id
"""
#: 每条事件 / 摘要行的 meta_layer(本地 fetch 惯例 · `intel_jobs._build_meta_layer` 同形 · 0-LLM 无推理)
_FALSIFY = (
    "事件是机械条件的提示不是判断:判据纯函数只认 1 分钟 bar / 日线 / 竞价全景读数,任一核心读数缺即不出事件;"
    "环境读数(簇内行情 · 市场炸板率 · 环境档)缺记为未知不拦;执行官须把事件对到剧本条款再决定 · 本 job 永不下单(红线 8)"
)


def _rows(conn: Any, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params or {}))
        return [dict(r) for r in cur.fetchall()]


#: 盯盘面 = `line_member_tick` 截至此刻最新一拍的票(W2a 写:最强若干条线的成员 ∪ 持仓 ∪ 执行官点名)· W0-SPEC §1.4
#:   🔴 12-03 B-10:另带 `entry_fit`(B-2 那一组填 · 迁移 0356 列)—— 用 `to_jsonb(行)` 取,列还没迁上来的库读到空(当「不限」)而不是报错
_SQL_SURFACE = """
SELECT code, line_key, role, surface_reason, tick_ts, cluster_key, board_keys, buyability, form_no_new_low,
       to_jsonb(lmt) -> 'entry_fit' AS entry_fit
  FROM line_member_tick lmt
 WHERE trade_date = %(d)s
   AND tick_ts = (SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(t)s)
"""
#: 每条线此刻的龙头(`line_tick_5min.leader_code` · 截至此刻最新一拍)· 🔴 包 B2 第二段:只认原因词线 —— 簇 / 板块行的
#:   `leader_code` 也是成员票,不加过滤会多认几个「龙头」(包 B1 回执第三节)
_SQL_LINE_LEADERS = """
SELECT DISTINCT ON (line_key) line_key, line_name, leader_code FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_ts <= %(t)s AND object_kind = 'reason'
 ORDER BY line_key, tick_ts DESC
"""
#: 成员表两类形态格当天的历史(回封窗 · 不创新低 · 判「这一段从哪一拍起」)
_SQL_MEMBER_FORM_HIST = """
SELECT code, tick_ts, buyability, form_no_new_low FROM line_member_tick
 WHERE trade_date = %(d)s AND tick_ts <= %(t)s AND code = ANY(%(codes)s)
 ORDER BY code, tick_ts DESC
"""


def build_roles(
    plan: Mapping[str, Any] | None,
    holdings: Sequence[Mapping[str, Any]],
    members: Mapping[str, Mapping[str, Any]],
    lines: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """盯盘面(`line_member_tick` 最新一拍的票)∪ 持仓 → {code: role}(纯函数 · W2b).

    线内龙头 = 成员表角色 `leader` ∪ 线表此刻的 `leader_code`;持仓带持仓剧本(`plan.holdings_scripts`)的竞价档与止损 ——
    `plan` 只读持仓剧本这一段,夜里的清单 / 梯队不再是对象。"""
    info = {str(k): dict(v) for k, v in (lines or {}).items()}
    leaders = {str(v["leader_code"]) for v in info.values() if v.get("leader_code")}
    roles: dict[str, dict[str, Any]] = {}
    for c, m in members.items():
        lk = m.get("line_key")
        roles[str(c)] = {
            "in_line": True,
            "line_key": lk,
            "line_name": (info.get(str(lk)) or {}).get("line_name"),
            "member_role": m.get("role"),
            "surface_reason": m.get("surface_reason"),
            "entry_fit": m.get("entry_fit"),
        }
    scripts = {
        str(s.get("code")): s
        for s in (plan or {}).get("holdings_scripts") or []
        if isinstance(s, Mapping)
    }
    for h in holdings:
        c = str(h.get("code") or "")
        if not c:
            continue
        r = roles.setdefault(c, {"in_line": False})
        sc = scripts.get(c) or {}
        r.update(holding=True, holding_auction=sc.get("auction"), holding_stop=sc.get("stop"))
    for c, r in roles.items():
        r.setdefault("holding", False)
        r["is_leader"] = r.get("member_role") == "leader" or c in leaders
    return roles


# ── 出事件流的名字(W0-SPEC §1.8 · 引擎内部的类名不动)──────────────────────

#: 不在 §1.8 表里、W2b 提给主会话确认的名字:非龙头成员的炸板 / 回封 · LPS 跌破点火位 · 弱转强失败 · 尾盘偷袭 · 放量破位
WAKE_NAMES_PROPOSED: frozenset[str] = frozenset(
    {
        "member_blowup",
        "member_reseal",
        "ignition_broken",
        "weak_to_strong_failed",
        "tail_sneak",
        "sow_break",
        "holding_sow_break",
    }
)


def wake_name(event_type: str, state: str, role: Mapping[str, Any]) -> str:
    """引擎事件(类 · 态)→ 叫醒面的事件名(纯函数)."""
    holding = bool(role.get("holding"))
    leader = bool(role.get("is_leader"))
    st = str(state or "")
    if event_type == EV_LEADER:
        if st == "absorb":
            return "absorb_held"
        base = "reseal" if st == "reseal" else "blowup"
        return f"leader_{base}" if leader else f"member_{base}"
    if event_type == EV_LPS:
        return "absorb_held" if st == "hold" else "ignition_broken"
    if event_type == EV_SPRING:
        return "weak_to_strong" if st.startswith("reclaim") else "weak_to_strong_failed"
    if event_type == EV_TAIL:
        return "tail_confirm" if st == "confirm" else "tail_sneak"
    if event_type == EV_SOW:
        return "holding_sow_break" if holding else "sow_break"
    if event_type == EV_AUCTION:
        return "holding_auction_miss"
    if event_type == EV_FIRST_SEAL:
        return "leader_first_seal"
    if event_type == EV_BREAKOUT:
        return "breakout_start"
    # 🔴 12-03 B-5 / B-12:分钟报价算的三类(写方 `minute_forms` · 分钟盯盘那一拍)
    if event_type == EV_ABSORB_FIRST:
        return "absorb_held"
    if event_type in (EV_TREND, EV_CONTRA):
        return event_type
    return event_type


def ruler_recent(form: str) -> str | None:
    """这把尺(买点形态 · 叫醒面的事件名 `absorb_held` / `breakout_start` / `weak_to_strong` / `reseal_window` /
    `no_new_low` / `tail_confirm`)近期的表现一句(派工单 B2-3.2 · 规则 `score.four_scorecards`)⇒ 事件行尾印它.

    实现在记分侧(包 E2 · `scorecards_job.ruler_recent`:近 20 日发出几次 · 之后表现 · 分得开 / 分不开)· 认不出 / 没有记分行 / 读不到 ⇒ None(不印 · 不编数)。"""
    try:
        from src.fetch.scorecards_job import ruler_recent as _recent

        return _recent(form)
    except Exception as e:  # noqa: BLE001 · 只是事件行尾一句 · 读不到不印(事件照推)
        logger.warning(f"tactic_events · ruler_recent 读不到 · {type(e).__name__}: {e!s:.100}")
        return None


# rule:desk.capability_boundary
def wake_scope(h: Hit, role: Mapping[str, Any]) -> list[str]:
    """这条票事件此刻成立的范围标(纯函数 · `line_pulse.SCOPES`):买点那几类(`BUY_FORM_WAKES`)∧ 票在范围里(打法表三本账
    候选池点名的票与对象成员 ∪ 持仓所在簇的核心池 · `role.pool_why`)∧ 此刻买得到(`role.buyable is True`)⇒ `pool_buyable`.

    🔴 12-03 B-3:候选不合格(走不掉类硬旗 · 封死 · `role.unqualified`)的 `buyable` 恒为 False ⇒ 不升必答(进定时一页 · 写哪面旗);
    今天装不下(`role.no_room` · 只数满 / 同一对象已 2 只)照升必答,另加 `no_room` 标(答一句换不换仓)。"""
    from src.fetch.line_pulse import SCOPE_NO_ROOM, SCOPE_POOL_BUYABLE

    w = wake_name(h.event_type, h.state, role)
    if (
        w in BUY_FORM_WAKES
        and role.get("pool_why")
        and role.get("buyable") is True
        and scope_fit(h, role)[0]
    ):
        return [SCOPE_POOL_BUYABLE] + ([SCOPE_NO_ROOM] if role.get("no_room") else [])
    return []


#: 候选不合格:此刻封死(可买性 `sealed`)那一面的人话(12-03 B-3 ①)
UNQUALIFIED_SEALED = "封死"
#: 走不掉类硬旗命中行(快速复核底线段 `floors.red_flag_hard_detail` 的 `flag_id` · 与写口闸门 18 同一个判据)⇒ 人话(12-03 B-3 ①)
UNQUALIFIED_FLAG_CN: dict[str, str] = {
    "st_delist": "ST",
    "investigation": "立案",
    "audit_opinion": "审计意见无法表示或否定",
}
#: 「今天装不下」认的快核键(12-03 B-3 ② · 「买 1 手」试算命中这两道之一):只数上限已满 · 同一对象已 2 只
NO_ROOM_KEYS: tuple[str, ...] = ("max_holdings", "same_line")


def unqualified_of(
    hard_hits: Sequence[Mapping[str, Any]] | None,
    buyability: str | None = None,
    name: str | None = None,
) -> str | None:
    """候选不合格 ⇒ 哪面旗的人话(纯函数 · 12-03 B-3 ①)· 合格 / 判不了 ⇒ None.

    `hard_hits` = 走不掉类硬旗的命中行(快速复核底线段 `floors.red_flag_hard_detail` · 那里调的是写口闸门 18 同一个判据,
    本模块不另写):退市 / ST(按当天简称 · 简称带「退」⇒ 退市)· 净资产为负(商誉行 `basis=insolvent` 归退市 / ST 那一面)·
    立案 · 审计意见无法表示或否定;`buyability='sealed'`(此刻封死)也算。`name` = 当天简称(命中行没带简称时用它认退市)。🔴 硬旗缺数据(`missing` / 批次缺 · 不在命中行里)
    **不算**不合格(照现行「缺数据必答」)· 命中行读不到(None)⇒ 只看封死。"""
    labels: list[str] = []
    for r in list(hard_hits or []):
        fid = str((r or {}).get("flag_id") or "")
        det = (r or {}).get("detail")
        det = det if isinstance(det, Mapping) else {}
        if fid == "st_delist" and (
            det.get("from_flag") == "goodwill" or det.get("basis") == "insolvent"
        ):
            lab = "净资产为负"
        elif fid == "st_delist" and "退" in str(
            det.get("name") or name or det.get("batch_name") or ""
        ):
            lab = "退市"
        else:
            lab = UNQUALIFIED_FLAG_CN.get(fid, fid or "硬旗")
        if lab not in labels:
            labels.append(lab)
    if str(buyability or "") == "sealed" and UNQUALIFIED_SEALED not in labels:
        labels.append(UNQUALIFIED_SEALED)
    return " · ".join(labels) or None


def floors_of(
    conn: Any, code: str, d: date, quotes: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any] | None:
    """一只票的底线两样(只读 · 12-03 B-3):走不掉类硬旗命中行 + 「买 1 手」快核试算(只数上限 · 同一对象两只等)——
    调快速复核的底线段(`desk_quick_review.review_one(floors_only=True)` · 与写口闸门 18 / 快核同一个判据 · 本模块不另写),
    行情用这一拍已取到的(不逐只再打实时口)· 读失败 ⇒ None(调用方当判不了:不算不合格 · 不标装不下)."""
    from src.db.desk_quick_review import review_one

    def _q(cs: Sequence[str]) -> dict[str, dict[str, Any]]:
        return {str(c): dict(quotes[c]) for c in cs if c in quotes}

    with conn.transaction():  # 保存点:任何一段读坏不毒化这一轮
        r = review_one(conn, code, d, None, None, None, floors_only=True, quote_fn=_q)
    if not isinstance(r, Mapping):
        return None
    return {**dict(r.get("floors") or {}), "name": r.get("name")}


def no_room_of(floors: Mapping[str, Any] | None) -> list[dict[str, Any]] | None:
    """「买 1 手」试算里命中「今天装不下」那几道(`NO_ROOM_KEYS` · 只数上限已满 / 同一对象已 2 只)⇒ [{key, msg}](空 = 装得下)·
    试算读不到 ⇒ None(判不了 · 不标装不下)(纯函数 · 12-03 B-3 ②)."""
    trial = (floors or {}).get("quick_check_trial")
    if not isinstance(trial, Mapping):
        return None
    return [
        {"key": str(f.get("key")), "msg": str(f.get("msg") or "")}
        for f in (trial.get("fails") or [])
        if isinstance(f, Mapping) and f.get("key") in NO_ROOM_KEYS
    ]


def judge_candidates(
    codes: Sequence[str],
    roles: dict[str, dict[str, Any]],
    *,
    floors_fn: Callable[[str], Mapping[str, Any] | None],
    buyable_fn: Callable[[str], tuple[bool, str, dict[str, Any]]],
    errs: dict[str, str],
) -> None:
    """范围里出了买点的票 ⇒ 两种「买不了」分开装进角色(就地更新 `roles` · 12-03 B-3 · M143 · M081):

    ① **候选不合格**(走不掉类硬旗 · 封死)⇒ `unqualified` + `buyable=False`(不标买得到 · 不推必答 · 事件进定时一页写哪面旗)——
       先判它:一只票既不合格又装不下 ⇒ 按不合格,不再看装不装得下;
    ② 合格 ⇒ 此刻买不买得到(`buyable_fn` = `buyable_of`)· 买得到 ⇒ **今天装不装得下**(「买 1 手」试算的只数上限 /
       同一对象两只 · `no_room_of`)⇒ 装不下的照推必答,`no_room` = 命中的那几道(答一句换不换仓)。
    底线两样读不到(`floors_fn` 返 None / 抛)⇒ 硬旗当缺数据(不算不合格)· 装不装得下判不了(不标)· 记 `errs`。"""
    for c in codes:
        try:
            fl = floors_fn(c)
        except Exception as e:  # noqa: BLE001 · 底线读不到 = 缺数据 ⇒ 不算不合格 · 不标装不下
            errs.setdefault("floors", f"{c} {type(e).__name__}: {e!s:.80}(按缺数据)")
            fl = None
        bad = unqualified_of((fl or {}).get("red_flag_hard_detail"), name=(fl or {}).get("name"))
        if bad:
            roles[c].update(
                buyable=False,
                unqualified=bad,
                buyable_why=f"不合格 · {bad}(走不掉类硬旗 · 不推必答)",
                buyable_basis={"unqualified": bad, "red_flag": (fl or {}).get("red_flag")},
            )
            continue
        ok, why, basis = buyable_fn(c)
        sealed = unqualified_of(None, str(basis.get("buyability") or ""))
        if sealed:
            roles[c].update(
                buyable=False,
                unqualified=sealed,
                buyable_why=f"不合格 · {sealed}({why})",
                buyable_basis=basis,
            )
            continue
        roles[c].update(buyable=ok, buyable_why=why, buyable_basis=basis)
        if not ok:
            continue
        nr = no_room_of(fl)
        if nr is None and fl is not None:
            errs.setdefault("no_room", f"{c} 「买 1 手」试算读不到 ⇒ 装不装得下判不了(不标)")
        if nr:
            roles[c]["no_room"] = nr


# rule:book.contra
def member_form_hits(hist: Mapping[str, Sequence[Mapping[str, Any]]], now_hm: str) -> list[Hit]:
    """成员表两类形态格 → 候选事件(纯函数 · `hist` = {码: 当天各拍 新 → 旧}):最新一拍 `buyability='reseal_window'` ⇒
    回封窗;`form_no_new_low='yes'` ⇒ 不创新低。态 = `on@<这一段起点 HH:MM>`(去重按态 ⇒ 同一段只推一次 · 出去再进来再推)."""
    out: list[Hit] = []
    for code, rows in hist.items():
        if not rows:
            continue
        for et, col, want, what in (
            (EV_RESEAL_WINDOW, "buyability", "reseal_window", "开板后回封 10 分钟内(可挂单排队)"),
            (EV_NO_NEW_LOW, "form_no_new_low", "yes", "不创新低 / 止跌成立"),
        ):
            if str(rows[0].get(col) or "") != want:
                continue
            start: Any = None
            for r in rows:
                if str(r.get(col) or "") != want:
                    break
                start = r.get("tick_ts")
            if not isinstance(start, datetime):
                continue
            hm = _as_bj(start).strftime("%H:%M")
            out.append(
                Hit(
                    code=str(code),
                    event_type=et,
                    state=f"on@{hm}",
                    summary=f"{code} {what}(成员表 · 这一段 {hm} 起 · 读到 {now_hm})",
                    readings={col: want, "since": hm, "now_hm": now_hm},
                    conditions={col: want},
                )
            )
    return out


# rule:desk.capability_boundary
def pool_scope(
    conn: Any,
    d: date,
    now: datetime,
    members: Mapping[str, Mapping[str, Any]],
    holdings: Sequence[Mapping[str, Any]],
    notes: list[str],
    *,
    detail: dict[str, dict[str, Any]] | None = None,
    books: Mapping[str, Any] | None = None,
) -> dict[str, str]:
    """打法表点名牵出来的票(派工单 B2-3.1)⇒ {码: 为什么}:打法表三本账候选池点名的票 ∪ 点名对象(线 / 簇 / 板块)此刻在盯盘面上的
    成员 ∪ 点名的簇的核心池 ∪ 持仓所在簇的核心池 —— 这一圈照旧取 1 分钟线(形态读数不因范围收窄而少)。任何一段读不到 ⇒ 那一段空并写 notes.

    🔴 12-03 B-10:`detail` 给了 ⇒ 每只票另记 `{why, books(经哪本账点名), roles(经哪个角色进来:成员表角色 / 核心池角色),
    direct(候选池直接点名的票), holding_cluster(只因持仓所在簇进来)}`,② 买点必答的范围由调用方按它收窄(没关的那几本账 · 龙头与前排 ·
    `entry_fit` · `scope_fit`)。`books` = `line_pulse.playbook_books` 的结果(没给 ⇒ 这里读)。"""
    from src.db import theme_cluster as tc
    from src.fetch.line_pulse import playbook_books

    bk = books if books is not None else playbook_books(conn, d, notes)
    key_books: dict[str, set[str]] = {str(k): set(v) for k, v in (bk.get("keys") or {}).items()}
    code_books: dict[str, set[str]] = {str(k): set(v) for k, v in (bk.get("codes") or {}).items()}
    keys = set(key_books)
    out: dict[str, str] = {}
    det: dict[str, dict[str, Any]] = detail if detail is not None else {}

    def _note(
        c: str, why: str, *, books_: set[str], role: Any = None, direct: bool = False
    ) -> None:
        out.setdefault(c, why)
        x = det.setdefault(
            c,
            {"why": why, "books": set(), "roles": set(), "direct": False, "holding_cluster": True},
        )
        x["books"] |= books_
        if role:
            x["roles"].add(str(role))
        x["direct"] = x["direct"] or direct
        if books_ and x["holding_cluster"]:
            x["holding_cluster"] = False
            x["why"] = why  # 先只因持仓所在簇进来、后又被打法表点名 ⇒ 为什么改记打法表那一条

    for c in sorted(code_books):
        _note(c, "打法表候选池点名的票", books_=code_books[c], direct=True)
    for c, m in members.items():
        hit = {str(m.get("line_key") or ""), str(m.get("cluster_key") or "")} | {
            str(b) for b in (m.get("board_keys") or []) if b
        }
        ks = sorted(x for x in hit & keys if x)
        if ks:
            bs = set().union(*(key_books[k] for k in ks))
            _note(str(c), f"打法表点名的对象 {ks[0]} 的成员", books_=bs, role=m.get("role"))
    hold_cl: dict[str, str] = {}
    for c, m in members.items():
        if m.get("surface_reason") == "holding" and m.get("cluster_key"):
            hold_cl.setdefault(str(m["cluster_key"]), str(c))
    for h in holdings:
        c = str(h.get("code") or "")
        if not c or c in members:
            continue
        ck: str | None = None
        try:
            with conn.transaction():
                ck = tc.cluster_of_code(conn, c, now)
        except Exception as e:  # noqa: BLE001 · 簇读不到 ⇒ 这只持仓的簇核心池这一段空
            notes.append(f"持仓 {c} 所在簇读不到({type(e).__name__})")
        if ck:
            hold_cl.setdefault(str(ck), c)
    want = [
        (k, f"打法表点名的簇 {k} 的核心池", key_books[k])
        for k in sorted(keys)
        if k.startswith("cluster:")
    ]
    want += [(k, f"持仓 {hc} 所在簇 {k} 的核心池", set[str]()) for k, hc in sorted(hold_cl.items())]
    for ck2, why, bs2 in want:
        try:
            with conn.transaction():
                pool = tc.pool_of(conn, ck2, now)
        except Exception as e:  # noqa: BLE001 · 核心池读不到 ⇒ 这个簇这一段空
            notes.append(f"{ck2} 核心池读不到({type(e).__name__})")
            continue
        for p in pool:
            _note(str(p["code"]), why, books_=bs2, role=p.get("role"))
    return out


def scope_fit(h: Hit, role: Mapping[str, Any]) -> tuple[bool, str]:
    """② 买点必答的范围(纯函数 · 12-03 B-10 · 行为表「形态圈里、打法表当拍那几行点名要做的对象的龙头与前排,且 `entry_fit`
    含这一类」)⇒ (在不在范围, 不在时一句为什么).

    - `role.pool_why` 空 ⇒ 不在(打法表没点名 · 或只经关着的那本账 / 持仓所在簇进来 · `role.pool_off_why` 写哪一种);
    - 候选池直接点名的票 ⇒ 不看角色;否则角色(成员表角色 ∪ 核心池角色 ∪ 线内龙头)含龙头 / 前排 ⇒ 在;中军只在 `entry_fit`
      明写含这一类时算(B-2:有趋势的中军走 ⑩ 趋势回踩);跟风 / 弹性 / 补涨候选 ⇒ 不在;角色一个都判不了 ⇒ 不缩(在);
    - `entry_fit` 读不到(列还没人填)⇒ 不限;填了 ⇒ 要含这一条的入场类别(`line_pulse.entry_classes_of`)—— 没有例外:
      🔴 主会话裁定(12-03 · 回执 §7 第 1 条):龙头与前排的 `entry_fit` 含 ⑤ 回封窗(`member_entry_fit.FIT_RESEAL`)⇒ 回封窗
      照这一列缩(中军 / 跟风的回封窗不升必答);原先「这一列没说到的类别不缩」那条例外已删。"""
    from src.fetch.line_pulse import entry_classes_of, entry_fit_classes

    if not role.get("pool_why"):
        return False, str(
            role.get("pool_off_why") or "不在打法表当拍点名要做的对象里(范围外 · 进定时一页)"
        )
    w = wake_name(h.event_type, h.state, role)
    classes = entry_classes_of(w, h.event_type)
    fit = entry_fit_classes(role.get("entry_fit"))
    fit_has = fit is not None and bool(classes & fit)
    if not role.get("pool_direct"):
        rs = {str(x) for x in (role.get("pool_roles") or []) if x}
        if role.get("member_role"):
            rs.add(str(role["member_role"]))
        if role.get("is_leader"):
            rs.add("leader")
        known = rs - {"unknown", "None"}
        if not known & SCOPE_ROLES and known and not ("core" in known and fit_has):
            return False, f"角色 {' / '.join(sorted(known))} 不是龙头前排(范围外 · 进定时一页)"
    if fit is not None and not fit_has:
        return (
            False,
            f"entry_fit 不含这一类({' / '.join(sorted(classes)) or '认不出类别'} · 范围外 · 进定时一页)",
        )
    return True, ""


def split_pool(
    pool_all: Mapping[str, str],
    detail: Mapping[str, Mapping[str, Any]],
    books: Mapping[str, Any],
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """打法表点名牵出来的那一圈 ⇒ (② 买点必答的范围 {码: 为什么}, {码: 写进角色的几格})(纯函数 · 12-03 B-10).

    只留经**没关的那几本账**点名进来的(`line_pulse.book_on` · 顺势账关的那张表 ⇒ 顺势账点名的对象不进范围 · 打法表读不到 ⇒
    当开着);只因持仓所在簇的核心池进来的不进范围。进范围的写 `pool_why` / `pool_books` / `pool_roles` / `pool_direct`
    (角色与 `entry_fit` 由 `scope_fit` 另核);不进的写 `pool_off_why`(事件行上那一句为什么不是必答)。"""
    from src.fetch.line_pulse import book_on

    pool: dict[str, str] = {}
    out: dict[str, dict[str, Any]] = {}
    for c, why in pool_all.items():
        x = detail.get(c) or {}
        bs = sorted(x.get("books") or ())
        on = [b for b in bs if book_on(books, b)]
        if on:
            pool[c] = str(x.get("why") or why)
            out[c] = {
                "pool_why": pool[c],
                "pool_books": on,
                "pool_roles": sorted(str(r) for r in x.get("roles") or ()),
                "pool_direct": bool(x.get("direct")),
            }
        else:
            out[c] = {
                "pool_off_why": (
                    f"只经关着的账点名({' / '.join(bs)} 关 · 范围外 · 进定时一页)"
                    if bs
                    else f"{why}(不是打法表点名 · 范围外 · 进定时一页)"
                )
            }
    return pool, out


# rule:desk.capability_boundary
# rule:desk.pass_must_record
# rule:gates.default_block_overridable
def buyable_of(
    conn: Any,
    code: str,
    role: Mapping[str, Any],
    quote: Mapping[str, Any] | None,
    member_row: Mapping[str, Any] | None,
    now: datetime,
) -> tuple[bool, str, dict[str, Any]]:
    """此刻买不买得到、有没有被硬拦(派工单 B2-3.1)⇒ (买得到?, 一句为什么, 依据):可买性 ∈ `scorecards.BUYABLE_STATES`
    (不在涨停价封死 · 不跌停 · 不停牌 · 回封窗算)∧ 卖一有量(读不到不拦 · 写明)∧ 所认对象此刻不是题材簇 / 原因词线的派发确认
    (`desk_floors.object_state_strict` · 有效的模型裁定优先 · 改写过就按改写)· 🔴 12-03 B-14:板块派发确认不判买不到 ——
    照标买得到,依据里带 `must_reading`(事件行印「板块派发确认 · 必答读数」)."""
    from src.analytics.scorecards import BUYABLE_STATES
    from src.db.desk_floors import object_state_strict
    from src.fetch.member_facts import buyability_of

    basis: dict[str, Any] = {}
    st = buyability_of(quote, [], now) if quote else "unknown"
    mst = str((member_row or {}).get("buyability") or "") or None
    if st == "sealed" and mst == "reseal_window":
        st = "reseal_window"  # 行情一拍看不出回封时刻 ⇒ 成员表那一拍的回封窗为准
    if st == "unknown" and mst:
        st = mst
    basis["buyability"] = st
    if st not in BUYABLE_STATES:
        return False, f"可买性 {st}(此刻买不到)", basis
    if st == "reseal_window":
        # 🔴 12-03 B-5 ⑤(M144 · M011):只秒级回封做不了 —— 与写口放开涨停价下单同一个判据(`minute_forms.reseal_window_now`)
        from src.fetch.minute_forms import reseal_window_now

        try:
            with conn.transaction():
                ok_rw, why_rw, b_rw = reseal_window_now(conn, code, now)
        except Exception as e:  # noqa: BLE001 · 秒级判不了 ⇒ 照成员表回封窗(不改动作)
            ok_rw, why_rw, b_rw = None, f"回封窗复核读不到({type(e).__name__})", {}
        basis["reseal"] = {k: (str(v) if k == "member_tick" else v) for k, v in b_rw.items()}
        if ok_rw is False and b_rw.get("seconds_reseal") is True:
            return False, why_rw, basis
    ask = _f((quote or {}).get("ask1_hand"))
    basis["ask1_hand"] = ask
    if ask is not None and ask <= 0:
        return False, "卖一没有挂单(此刻买不到)", basis
    try:
        with conn.transaction():
            o = object_state_strict(conn, code, role.get("line_key"), now)
    except Exception as e:  # noqa: BLE001 · 状态读不到 ⇒ 不标买得到(写明 · 不当没被拦)
        return False, f"所认对象状态读不到({type(e).__name__})", basis
    if o is None:
        return False, "认不出所属对象(状态判不了)", basis
    basis.update(object=o.get("trigger_key"), state=o.get("state"), state_source=o.get("source"))
    must_reading = ""
    if str(o.get("state")) == "distribution":
        from src.core.quick_check import BOARD_DISTRIBUTION_MUST_READING, distribution_must_answer

        if not distribution_must_answer(o.get("trigger_key")):
            return (
                False,
                f"所认对象 {o.get('trigger_key')} 派发确认({o.get('source')})· 默认拦(可改判)",
                basis,
            )
        # 🔴 12-03 B-14:板块派发确认 = 必答读数(不拦 · 不判不合格)⇒ 照推,事件行印这一句(买的话第 ① 行写 line.distribution_ack)
        basis["must_reading"] = BOARD_DISTRIBUTION_MUST_READING
        must_reading = (
            f" · {BOARD_DISTRIBUTION_MUST_READING}(买的话第 ① 行写 line.distribution_ack)"
        )
    tail = "" if ask is not None else " · 卖一读不到(不拦)"
    return (
        True,
        f"可买性 {st} · 对象 {o.get('trigger_key')} {o.get('state')}{must_reading}{tail}",
        basis,
    )


# rule:desk.pass_must_record
# rule:desk.capability_boundary
def wake_block(h: Hit, role: Mapping[str, Any], name: str | None) -> dict[str, Any]:
    """事件行 `analysis_layer.wake`(对象 · 要不要答 · 范围标 · 再叫规则)· 只叫醒、只带读数."""
    from src.fetch.line_pulse import (
        ANSWER_MUST,
        NO_ROOM_ANSWER,
        NO_ROOM_LABEL,
        SCOPE_NO_ROOM,
        answer_of,
    )
    from src.fetch.minute_watch import REARM_MIN_GAP_MIN

    w = wake_name(h.event_type, h.state, role)
    scope = wake_scope(h, role)
    ans = answer_of(w, scope)
    buy: dict[str, Any] = {}
    if w in BUY_FORM_WAKES or w in DIGEST_BUY_FORMS:
        fit, fit_why = scope_fit(h, role) if w in BUY_FORM_WAKES else (False, "")
        out_why = (
            "只进定时一页(回落守住只是读数 · 尾盘确认不是默认买法 · 12-03 B-10)"
            if w in DIGEST_BUY_FORMS
            else fit_why
        )
        buy = {
            # 只有范围里的 ② 买点才标买得到(不创新低 / 尾盘确认 / 范围外的形态 ⇒ False · 放过它们不用写 buy_if)
            "buyable": role.get("buyable") is True and fit,
            "buyable_why": role.get("buyable_why") if fit else out_why,
            "buyable_basis": role.get("buyable_basis"),
            "pool_why": role.get("pool_why"),
            "ruler": ruler_recent(w),
        }
        if w in BUY_FORM_WAKES and not fit:
            buy["scope_why"] = fit_why
        # 🔴 12-03 B-3:两种「买不了」各自一个标 —— 候选不合格写哪面旗(进定时一页)· 今天装不下照推必答、答一句换不换仓
        if role.get("unqualified"):
            buy["unqualified"] = f"不合格 · {role['unqualified']}"
        # 🔴 12-03 B-14:板块派发确认 = 必答读数(不是第三个「买不了」桶 · 照推)· 事件行另印一格
        _mr = (role.get("buyable_basis") or {}).get("must_reading")
        if _mr:
            buy["must_reading"] = _mr
        if role.get("no_room") and SCOPE_NO_ROOM in scope:
            buy["no_room"] = {
                "label": NO_ROOM_LABEL,
                "keys": [str(x.get("key")) for x in role["no_room"]],
                "line": " · ".join(str(x.get("msg") or x.get("key")) for x in role["no_room"]),
                "answer": NO_ROOM_ANSWER,
            }
    return {
        **buy,
        "event": w,
        "object": {
            "kind": "holding" if role.get("holding") else "stock",
            "key": h.code,
            "name": name,
            "line_key": role.get("line_key"),
            "line_name": role.get("line_name"),
        },
        "must_answer": ans == ANSWER_MUST,
        "answer": ans,
        "scope": scope,
        "rearm": (
            f"离开过且距上次 ≥{REARM_MIN_GAP_MIN} 分钟再成立可再叫"
            if h.event_type in REARM_EVENT_TYPES
            else "状态变一次叫一次"
        ),
    }


# ── 形态五格(成员表「买点摘要」· W0-SPEC §1.4)────────────────────────────

#: 五个形态格 ← 引擎的哪几类事件(类 · 态)算「成立」
FORM_OF_HITS: dict[str, tuple[tuple[str, str | None], ...]] = {
    "form_reseal": ((EV_LEADER, "reseal"),),
    "form_absorb": ((EV_LEADER, "absorb"), (EV_LPS, "hold")),
    "form_weak_to_strong": ((EV_SPRING, "reclaim"), (EV_SPRING, "reclaim_pm")),
    "form_breakout": ((EV_BREAKOUT, None),),
    "form_tail": ((EV_TAIL, "confirm"),),
}
FORM_KEYS: tuple[str, ...] = tuple(FORM_OF_HITS)


def forms_of(
    hits: Iterable[Hit], *, judged: bool, now_hm: str, n_bars: int | None = None
) -> dict[str, str]:
    """一只票这一拍的五个形态格(纯函数):`yes` 成立 / `no` 判过而不成立 / `unknown` 判不了(1 分钟线缺 · 尾盘形态 14:30 前 ·
    🔴 12-03 B-5:突破格分钟线不足 `BREAKOUT_MIN_BARS` 根 ⇒ `unknown` 不印「否」· M065 · M140)."""
    got = {(h.event_type, h.state) for h in hits}
    out: dict[str, str] = {}
    for k, pats in FORM_OF_HITS.items():
        hit = any(
            (et, st) in got or (st is None and any(e == et for e, _s in got)) for et, st in pats
        )
        if hit:
            out[k] = "yes"
        elif (
            not judged
            or (k == "form_tail" and now_hm < TAIL_FROM_HM)
            or (k == "form_breakout" and n_bars is not None and n_bars < BREAKOUT_MIN_BARS)
        ):
            out[k] = "unknown"
        else:
            out[k] = "no"
    return out


#: 🔴 12-03 B-14(M090):形态格「判不了」(`unknown`)占这一拍全部形态格的比例超过它 ⇒ 出形态格的那个作业回执 `degraded=true`
#:   并写比例(修前回执照样全 ok)· 判据五件:① 定义 = 这一拍判不了的格 ÷ (成立 + 不成立 + 判不了)的格(结构上本就不判的不算:
#:   尾盘确认 14:30 前 · 竞价拍 · 停牌 / 封死 / 跌停)② 口径 = 一拍一算(战术事件 5 分钟一拍 · 分钟盯盘 1 分钟一拍)③ 初值来源 =
#:   生产只读口 @12-03 现查战术事件摘要行 10:30 ~ 10:40 两拍的承接格:判不了占比 11-27 77% / 73% · 11-30 19% / 19% ·
#:   12-01 87% / 87% · 12-02 88% / 87% · 12-03 92% / 91%(11-30 是有底图、判过八成的正常日 · 其余是夜链停 / 底图缺的日子)⇒ 取两簇
#:   之间的 0.5 ④ 修正触发 = 正常日(有底图)也连续 3 天报降级 / 降级日没有对应的取数缺口 ⇒ 复审 ⑤ B 类(运维旗 · 不进任何判定)
FORMS_DEGRADED_SHARE = 0.5


def forms_unknown_share(
    cells: Mapping[str, Mapping[str, Any]], keys: Sequence[str]
) -> tuple[float | None, int, int]:
    """形态格判不了的占比(纯函数)⇒ (占比 0~1 · 判不了的格数 · 计入的格数)· 只数值是 yes / no / unknown 的格(n/a 等不计)· 一格都没有 ⇒ None."""
    n = u = 0
    for f in cells.values():
        for k in keys:
            v = (f or {}).get(k)
            if v in ("yes", "no", "unknown"):
                n += 1
                u += v == "unknown"
    return (None if n == 0 else round(u / n, 4)), u, n


def note_forms_degraded(share: float | None, n_unknown: int, n_cells: int, where: str) -> bool:
    """判不了占比超过 `FORMS_DEGRADED_SHARE` ⇒ 往这一拍作业回执记 `degraded=true` 与比例(`job_receipts.note_receipt`)⇒ 返降没降级.

    没超 ⇒ 不写回执字段(高频作业照心跳降频 · 不为「没降级」每拍多写一行);不在作业装饰器里跑 ⇒ 只返结果。"""
    if share is None or share <= FORMS_DEGRADED_SHARE:
        return False
    try:
        from src.db.job_receipts import note_receipt

        note_receipt(
            degraded=True,
            forms_unknown_share=share,
            forms_unknown_n=n_unknown,
            forms_cells_n=n_cells,
            forms_degraded_where=where,
        )
    except Exception as e:  # noqa: BLE001 · 回执记不上不拖累作业(如实记日志)
        logger.warning(f"{where} · 形态格降级旗没记上 · {type(e).__name__}: {e!s:.80}")
    return True


def _hits_brief(hits: Iterable[Hit]) -> list[dict[str, Any]]:
    return [{"event_type": h.event_type, "state": h.state, "summary": h.summary} for h in hits]


_SQL_DB_BARS = """
SELECT code, bar_time, open, high, low, close, volume FROM intraday_bars_daily
 WHERE trade_date = %(d)s AND granularity = '1min' AND code = ANY(%(c)s) AND bar_time <= %(t)s
 ORDER BY code, bar_time
"""
_SQL_ENGINE_SUMMARY = f"""
SELECT data_layer->'per_code' AS per, data_layer->>'at' AS at FROM intraday_analysis
 WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary' AND created_at <= %(t)s
 ORDER BY created_at DESC, id DESC LIMIT 1
"""
_SQL_MKT_BLOWUP_ASOF = (
    "SELECT mkt_blowup_rate FROM intraday_readings_5min WHERE trade_date = %(d)s "
    "AND mkt_blowup_rate IS NOT NULL AND ts <= %(t)s ORDER BY ts DESC LIMIT 1"
)


def _as_bj(dt: datetime) -> datetime:
    from zoneinfo import ZoneInfo

    bj = ZoneInfo("Asia/Shanghai")
    return dt.replace(tzinfo=bj) if dt.tzinfo is None else dt.astimezone(bj)


def forms_asof(
    conn: Any, trade_date: date, as_of: datetime, codes: Iterable[str]
) -> dict[str, Any]:
    """截至 `as_of` 每只票的五个形态格 + 引擎这一拍算出的整套读数(纯函数 · 只读库里时间戳 ≤ as_of 的行 · 给 W2a 成员表用).

    返 `{code: {form_reseal, form_absorb, form_weak_to_strong, form_breakout, form_tail, basis, as_of, reading, hits, missing?, why?}}`,
    前五格 ∈ yes / no / unknown;**其余读数键摊平在同一层**(🔴 W2b 回修 2 · 评审必改 2:W2a 的适配把五格之外的键整体搬进成员表
    `form_detail` 列 ⇒ 再包一层 `form_detail` 会落成 `{"form_detail": {…}}`、读 `form_detail.reading` 读空)。取数两路(都走库 · 不读进程里的分钟线缓存):
    ① 库里有这只票当天截至 `as_of` 的 1 分钟线(`intraday_bars_daily` · 盘后归档 / 回放库)⇒ 用引擎同一组判据纯函数现算(`basis='bars_db'`);
    ② 没有(盘中当天还没归档)⇒ 读引擎截至 `as_of` 最近一拍摘要行里这只票的形态格与读数(`basis='engine_summary'`);
    两路都没有 ⇒ 五格 `unknown` · `missing='not_collected'`。"""
    want = sorted({str(c) for c in codes if c})
    if not want:
        return {}
    t = _as_bj(as_of)
    hm = t.strftime("%H:%M")
    out: dict[str, Any] = {}
    rows = _rows(conn, _SQL_DB_BARS, {"d": trade_date, "c": want, "t": t.time()})
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(str(r["code"]), []).append(r)
    have = sorted(by)
    if have:
        names = {
            str(r["code"]): str(r.get("name") or "")
            for r in _rows(
                conn, "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": have}
            )
        }
        daily: dict[str, list[dict[str, Any]]] = {}
        for r in _rows(conn, _SQL_DAILY, {"codes": have, "d": trade_date, "n": 35}):
            daily.setdefault(str(r["code"]), []).append(r)
        leaders = {
            str(r["leader_code"])
            for r in _rows(conn, _SQL_LINE_LEADERS, {"d": trade_date, "t": t})
            if r.get("leader_code")
        }
        mk = _rows(conn, _SQL_MKT_BLOWUP_ASOF, {"d": trade_date, "t": t})
        mkt = _f(mk[0].get("mkt_blowup_rate")) if mk else None
        wyk = wyckoff_thresholds(conn, t)
        for c in have:
            ctx = day_context(c, names.get(c), trade_date, daily.get(c) or [])
            role = {"in_line": True, "is_leader": c in leaders, "holding": False}
            auction_bar, bars = to_bars(by[c])
            hits, reading, _n = collect_hits(
                c,
                role=role,
                ctx=ctx,
                auction_bar=auction_bar,
                bars=bars,
                now_hm=hm,
                mkt_blowup_rate=mkt,
                wyckoff=wyk,
            )
            out[c] = {
                **forms_of(hits, judged=bool(bars), now_hm=hm, n_bars=len(bars)),
                "basis": "bars_db",
                "as_of": t.isoformat(timespec="seconds"),
                "reading": json.loads(json.dumps(reading, ensure_ascii=False, default=str)),
                "hits": _hits_brief(hits),
            }
    rest = [c for c in want if c not in out]
    if rest:
        srow = (_rows(conn, _SQL_ENGINE_SUMMARY, {"d": trade_date, "t": t}) or [{}])[0]
        per = dict(srow.get("per") or {})
        for c in rest:
            x = per.get(c) or {}
            fm = x.get("forms") if isinstance(x, Mapping) else None
            if isinstance(fm, Mapping):
                out[c] = {
                    **{
                        k: (str(fm.get(k)) if fm.get(k) in ("yes", "no") else "unknown")
                        for k in FORM_KEYS
                    },
                    "basis": "engine_summary",
                    "as_of": srow.get("at"),
                    "reading": x.get("reading") or {},
                    "hits": x.get("hits") or [],
                }
            else:
                out[c] = {
                    **dict.fromkeys(FORM_KEYS, "unknown"),
                    "basis": "none",
                    "as_of": None,
                    "reading": {},
                    "hits": [],
                    "missing": "not_collected",
                    "why": "库里没有这只票截至此刻的 1 分钟线,战术事件这一拍也没判过它",
                }
    return out


def cluster_context(
    code: str, members: Iterable[str], quotes: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any] | None:
    """簇内成员(不含本票)的实时读数:涨幅中位 · 封板数 · 跌停数 · 触板数 · 炸板数(纯函数 · 有行情 < SECTOR_MIN_N ⇒ None)."""
    from src.fetch.ifind_realtime import limit_state

    pcts: list[float] = []
    sealed = ldn = touched = blown = 0
    for m in members:
        if m == code:
            continue
        q = quotes.get(m)
        if not q:
            continue
        p = _f(q.get("change_pct"))
        if p is None:
            continue
        pcts.append(p)
        s = limit_state(dict(q))
        if s == "up_sealed":
            sealed += 1
            touched += 1
        elif s == "up_broken":
            touched += 1
            blown += 1
        elif s == "down_sealed":
            ldn += 1
    if len(pcts) < SECTOR_MIN_N:
        return None
    return {
        "n": len(pcts),
        "median_pct": round(median(pcts), 2),
        "sealed_n": sealed,
        "limit_down_n": ldn,
        "touched_n": touched,
        "blown_n": blown,
    }


def _auction_by_code(layer: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(layer, Mapping):
        return out
    for key in ("holdings",):  # W2b:竞价全景不再有清单 / 梯队行 · 竞价不及只剩持仓那一半
        for r in layer.get(key) or []:
            if isinstance(r, Mapping) and r.get("code"):
                out[str(r["code"])] = dict(r)
    return out


_SQL_NAMED = "SELECT code FROM desk_watch_names WHERE trade_date = %(d)s AND created_at <= %(t)s"
#: 🔴 12-03 B-12:分钟盯盘最近一拍记的形态圈(`analysis_layer.circle.codes` · 写方 `minute_watch.run_minute_watch`)
_SQL_CIRCLE_LATEST = """
SELECT analysis_layer->'circle'->'codes' AS codes FROM intraday_analysis
 WHERE date = %(d)s AND task_id = 'minute_watch' AND category = 'summary' AND analysis_layer ? 'circle'
 ORDER BY id DESC LIMIT 1
"""


def circle_codes_latest(conn: Any, d: date) -> set[str]:
    """分钟盯盘最近一拍记的形态圈(B-12 · 这一圈的票不再逐只取 1 分钟线)· 没有 ⇒ 空集."""
    got = _rows(conn, _SQL_CIRCLE_LATEST, {"d": d})
    codes = (got[0] if got else {}).get("codes")
    return {str(c) for c in codes} if isinstance(codes, list) else set()


def minute_codes(
    conn: Any, d: date, now: datetime, holdings: Iterable[str]
) -> tuple[set[str], str | None]:
    """这一拍逐只取 1 分钟线的票(有界 · W2b 回修 5):W2a `watch_surface.minute_universe`(最强 10 条线每条按角色序前 8 只
    ∪ 持仓 ∪ 执行官点名)∪ 持仓 ∪ 点名 · 返 (码集, 降级原因 | None)。导入不到 / 失败 ⇒ 只取持仓 ∪ 点名并写明降级。
    其余盯盘面的票不取分钟线:形态读数只按快照的拍算(行情一次批量取),算不了的格写 `unknown`。"""
    base = {str(c) for c in holdings}
    try:
        with conn.transaction():
            base |= {str(r["code"]) for r in _rows(conn, _SQL_NAMED, {"d": d, "t": now})}
    except Exception as e:  # noqa: BLE001 · 点名表读不到 ⇒ 只少点名这一半
        logger.warning(f"tactic_events · 点名表读不到 · {type(e).__name__}: {e!s:.80}")
    try:
        from src.fetch.watch_surface import (  # type: ignore[attr-defined,unused-ignore]
            minute_universe,
        )
    except ImportError:
        why = "watch_surface.minute_universe 还没合入(W2a)⇒ 分钟线只取持仓 ∪ 点名(降级)"
        logger.warning(f"tactic_events · {why}")
        return base, why
    try:
        with conn.transaction():
            got = {str(c) for c in (minute_universe(conn, d, now) or [])}
    except Exception as e:  # noqa: BLE001 · W2a 那一半挂了 ⇒ 降级(只取持仓 ∪ 点名)
        why = f"minute_universe 失败({type(e).__name__}: {e!s:.60})⇒ 分钟线只取持仓 ∪ 点名(降级)"
        logger.warning(f"tactic_events · {why}")
        return base, why
    return got | base, None


def _default_bars(code: str, d: date) -> list[dict[str, Any]]:
    from src.fetch.ifind_adapter import get_ifind

    router = get_ifind()
    fn = getattr(router, "fetch_intraday_incremental", None) or router.fetch_intraday
    return [dict(b) for b in fn(code, d, "1min")]


def _default_quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    from src.fetch.ifind_realtime import quotes

    return quotes(codes)


def _meta(reasoning: str, citations: dict[str, int]) -> dict[str, Any]:
    return {
        "reasoning": reasoning,
        "falsification": _FALSIFY,
        "citations": citations or {"tactic_events": 0},
        "training_data_pct": 0.0,
    }


def in_run_window(t: time) -> bool:
    """按**分钟**判窗(右端含 · 与 `intraday_readings_job.in_window` 同病同修 · 2026-10-14):
    11:32 / 14:57 两轮(读数表 11:30 / 14:55 之后 2 分钟)带秒比会被判窗外 ⇒ 当日最后一张战术摘要停在 14:52。"""
    m = t.replace(second=0, microsecond=0)
    return any(a <= m <= b for a, b in RUN_WINDOWS)


def run_tactic_events(
    conn: Any,
    now: datetime,
    *,
    bars_fn: Callable[[str, date], list[dict[str, Any]]] | None = None,
    quotes_fn: Callable[[list[str]], dict[str, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """一轮:收盯盘面 ∪ 持仓 → 逐只算八类事件 → 去重 → 事件行 + 摘要行(调用方提交事务)· 每步失败只记原因,不拖垮整轮."""
    from src.db.desk_floors import battle_plan_row

    d = now.date()
    now_hm = now.strftime("%H:%M")
    errs: dict[str, str] = {}
    plan = battle_plan_row(conn, d)  # 只读持仓剧本(holdings_scripts · 竞价档 · 止损)
    holdings = _rows(conn, _SQL_HOLDINGS)
    members: dict[str, dict[str, Any]] = {}
    lines: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction():
            members = {str(r["code"]): r for r in _rows(conn, _SQL_SURFACE, {"d": d, "t": now})}
            lines = {
                str(r["line_key"]): r for r in _rows(conn, _SQL_LINE_LEADERS, {"d": d, "t": now})
            }
    except Exception as e:  # noqa: BLE001 · 成员表读不到 ⇒ 只算持仓(记一笔)
        errs["surface"] = f"{type(e).__name__}: {e!s:.80}"
    if not members:
        errs.setdefault("surface", "line_member_tick 截至此刻没有一拍(W2a 成员表没落)⇒ 只算持仓")
    roles = build_roles(plan, holdings, members, lines)
    # 包 B2 第二段 B2-3:「买得到的买点」的票范围(打法表候选池 ∪ 点名对象成员 ∪ 簇核心池)· 不在盯盘面上的也进来算
    # 🔴 12-03 B-10:这一圈照旧全取 1 分钟线(`pool_all`);② 买点必答的范围(`pool`)只留打法表当拍没关的那几本账点名的 ——
    #   顺势账关的那张表 ⇒ 顺势账点名的对象不进范围;只因持仓所在簇进来的不进范围;角色与 entry_fit 在 `scope_fit` 里另核
    from src.fetch.line_pulse import playbook_books

    pool_notes: list[str] = []
    pool_all: dict[str, str] = {}
    pool_detail: dict[str, dict[str, Any]] = {}
    pb_books: dict[str, Any] = {"readable": False, "open": {}, "keys": {}, "codes": {}}
    try:
        pb_books = playbook_books(conn, d, pool_notes)
        pool_all = pool_scope(
            conn, d, now, members, holdings, pool_notes, detail=pool_detail, books=pb_books
        )
    except Exception as e:  # noqa: BLE001 · 范围读不到 ⇒ 这一轮没有票升必答(记一笔 · 不当没有)
        errs["pool_scope"] = f"{type(e).__name__}: {e!s:.80}"
    if pool_notes:
        errs["pool_scope_notes"] = " ‖ ".join(pool_notes)[:400]
    pool, pool_roles = split_pool(pool_all, pool_detail, pb_books)
    for c in pool_all:
        roles.setdefault(c, {"in_line": False, "holding": False, "is_leader": False}).update(
            pool_roles[c]
        )
    if not roles:
        return {"codes": 0, "events": 0, "skipped": "盯盘面与持仓都为空", "errors": errs}
    codes = sorted(roles)
    names = {
        str(r["code"]): str(r.get("name") or "")
        for r in _rows(conn, "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": codes})
    }
    for hd in holdings:
        names.setdefault(str(hd["code"]), str(hd.get("name") or ""))
    daily: dict[str, list[dict[str, Any]]] = {}
    for r in _rows(conn, _SQL_DAILY, {"codes": codes, "d": d, "n": 35}):
        daily.setdefault(str(r["code"]), []).append(r)
    ctxs = {c: day_context(c, names.get(c), d, daily.get(c) or []) for c in codes}
    auc_rows = _auction_by_code((_rows(conn, _SQL_AUCTION, {"d": d}) or [{}])[0].get("data_layer"))
    mkt = _rows(conn, _SQL_MKT_BLOWUP, {"d": d})
    mkt_blowup = _f(mkt[0].get("mkt_blowup_rate")) if mkt else None
    gear = str((plan or {}).get("gear_effective") or "") or None
    try:  # 维科夫四个门槛(派工单 E2 读方换滚动 · 读不到 ⇒ 常量 · 一轮只取一次)
        wyk: dict[str, Any] | None = wyckoff_thresholds(conn, now)
    except Exception as e:  # noqa: BLE001
        errs["wyckoff_thresholds"] = f"{type(e).__name__}: {e!s:.100}"
        wyk = None
    continuous = now_hm >= "09:31"
    members_by_line: dict[str, set[str]] = {}
    for c, m in members.items():
        if m.get("line_key"):
            members_by_line.setdefault(str(m["line_key"]), set()).add(c)
    quotes: dict[str, dict[str, Any]] = {}
    if continuous:
        try:
            quotes = dict((quotes_fn or _default_quotes)(codes))
        except Exception as e:  # noqa: BLE001
            errs["quotes"] = f"{type(e).__name__}: {e!s:.80}"
    emitted = {(r["code"], r["et"]): r["st"] for r in _rows(conn, _SQL_EMITTED, {"d": d})}
    # 🔴 W2b 回修 5:分钟线只取有界的那一圈(最强 10 条线前 8 只 ∪ 持仓 ∪ 点名)· 其余盯盘面的票只按快照的拍算
    minute_set, minute_degraded = minute_codes(conn, d, now, [str(h["code"]) for h in holdings])
    if minute_degraded:
        errs["minute_universe"] = minute_degraded
    # 包 B2 第二段:范围里的票也取 1 分钟线(承接 / 弱转强 / 突破的判据要分钟线 · 不取 ⇒ 范围里的票永远不会升必答)
    minute_set |= set(pool_all)
    # 🔴 12-03 B-12:形态圈的票不再逐只取 1 分钟线 —— 用分钟盯盘同一份快照拼(`minute_forms.series_for` · 同一进程共用缓存);
    #   它们的买点(承接 · 弱转强 · 突破 · 趋势回踩 · 逆向止跌)改由分钟盯盘那一拍算、本作业不再推(形态格照算 · 其余事件照推)
    snap_series: dict[str, list[Any]] = {}
    if continuous:
        try:
            from src.fetch.minute_forms import series_for

            with conn.transaction():
                circ = circle_codes_latest(conn, d) & set(codes)
                if circ:
                    snap_series = series_for(conn, d, sorted(circ))
        except Exception as e:  # noqa: BLE001 · 快照读不到 ⇒ 这一圈照旧取 1 分钟线(记一笔 · 不当没有)
            errs["form_circle"] = f"{type(e).__name__}: {e!s:.80}"
            snap_series = {}
    all_hits: list[Hit] = []
    per_code: dict[str, Any] = {}
    bars_n: dict[str, int] = {}
    notes: list[str] = []
    for c in codes:
        role, ctx = roles[c], ctxs[c]
        auction_bar: Bar | None = None
        bars: list[Bar] = []
        src = "not_yet"
        if continuous and snap_series.get(c):
            from src.fetch.minute_forms import bars_from_series

            bars = bars_from_series(snap_series[c])
            src = f"snap:{len(bars)}" if bars else "missing:snap_empty"
        elif continuous and c not in minute_set:
            src = "snapshot_only"  # 不在分钟线那一圈 ⇒ 不取 1 分钟线(形态格判不了的写 unknown)
        elif continuous:
            try:
                auction_bar, bars = to_bars((bars_fn or _default_bars)(c, d))
                src = f"ok:{len(bars)}" if bars else "missing:empty"
            except Exception as e:  # noqa: BLE001 · 单票取数失败只标
                src = f"missing:{type(e).__name__}"
        bars_n[c] = len(bars)
        q = quotes.get(c) or {}
        if _f(q.get("limit_up")):  # 交易所给的涨跌停价优先(新股 / ST / 除权日更准)
            ctx = {**ctx, "limit_up": _f(q.get("limit_up")), "limit_down": _f(q.get("limit_down"))}
        cl = (
            cluster_context(c, members_by_line.get(str(role.get("line_key") or ""), set()), quotes)
            if quotes
            else None
        )
        hits, reading, nts = collect_hits(
            c,
            role=role,
            ctx=ctx,
            auction_bar=auction_bar,
            bars=bars,
            now_hm=now_hm,
            auc=auc_rows.get(c),
            cluster=cl,
            mkt_blowup_rate=mkt_blowup,
            gear=gear,
            wyckoff=wyk,
        )
        notes += nts
        per_code[c] = {
            "name": names.get(c),
            "role": {
                k: role.get(k)
                for k in (
                    "holding",
                    "is_leader",
                    "in_line",
                    "line_key",
                    "member_role",
                    "surface_reason",
                )
            },
            "bars": src,
            "reading": reading,
            # W2b:这一拍五个形态格 + 判出的候选事件(去重前)—— `forms_asof` 盘中读这一份(成员表「买点摘要」)
            "forms": forms_of(
                hits, judged=src.startswith(("ok", "snap:")), now_hm=now_hm, n_bars=len(bars)
            ),
            "hits": _hits_brief(hits),
            "missing": [k for k in ("prev_close", "avg_vol", "limit_up") if ctx.get(k) is None],
        }
        all_hits += hits
    # 包 B2 第二段:成员表两类形态格(回封窗 · 不创新低)⇒ 候选事件(盯盘面全部票 · 范围外的照出、进定时一页)
    try:
        with conn.transaction():
            hist: dict[str, list[dict[str, Any]]] = {}
            for r in _rows(
                conn, _SQL_MEMBER_FORM_HIST, {"d": d, "t": now, "codes": sorted(members)}
            ):
                hist.setdefault(str(r["code"]), []).append(r)
        all_hits += member_form_hits(hist, now_hm)
    except Exception as e:  # noqa: BLE001 · 成员表历史读不到 ⇒ 这一轮没有这两类(记一笔)
        errs["member_forms"] = f"{type(e).__name__}: {e!s:.80}"
    # 🔴 12-03 B-12:买点那几类改由分钟盯盘那一拍写(`minute_forms.MINUTE_BUY_WAKES` · `line_pulse.EVENT_WRITERS` 同步)⇒ 本作业不推
    #   (上面的形态格照算;回封窗仍由本作业按成员表那一格推)
    all_hits = [
        h
        for h in all_hits
        if wake_name(h.event_type, h.state, roles.get(h.code) or {}) not in MINUTE_BUY_WAKES
    ]
    # 包 B2 第二段 B2-3:范围里的票出了买点那几类 ⇒ 此刻买不买得到(可买性 · 卖一 · 所认对象状态)写进角色(范围标与事件行都读它)
    # 🔴 12-03 B-3:两种「买不了」不混桶 —— 候选不合格(走不掉类硬旗 · 封死)不推必答;今天装不下(只数满 · 同一对象两只)照推、标出来
    judge_candidates(
        sorted(
            {
                h.code
                for h in all_hits
                if h.code in pool
                and wake_name(h.event_type, h.state, roles[h.code]) in BUY_FORM_WAKES
                and scope_fit(h, roles[h.code])[0]
            }
        ),
        roles,
        floors_fn=lambda c: floors_of(conn, c, d, quotes),
        buyable_fn=lambda c: buyable_of(conn, c, roles[c], quotes.get(c), members.get(c), now),
        errs=errs,
    )
    # 🔴 C2(2026-11-09):同一形态离开后再回来(距上次推 ≥15 分钟)可再推 · 去重状态从上一轮摘要行带过来、落进本轮摘要行
    rearm: dict[str, dict[str, Any]] = {}
    vetoed: dict[str, frozenset[str] | None] = {}
    try:
        with conn.transaction():
            for r in _rows(conn, _SQL_LAST_REARM, {"d": d}):
                rearm = {
                    str(k): dict(v) for k, v in (r.get("x") or {}).items() if isinstance(v, dict)
                }
            vetoed = vetoed_kinds(_rows(conn, _SQL_VETOED_BUYS, {"d": d}))
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 按今天推过的(emitted)起算 · 不重复推第一次
        errs["rearm"] = f"{type(e).__name__}: {e!s:.80}"
    judged = {
        c for c, v in per_code.items() if str(v.get("bars") or "").startswith(("ok", "snap:"))
    }
    last_at: dict[tuple[str, str], datetime] = {}
    try:
        with conn.transaction():
            for r in _rows(conn, _SQL_LAST_WAKE_AT, {"d": d}):
                try:
                    last_at[(str(r["code"]), str(r["ev"]))] = _as_bj(
                        datetime.fromisoformat(str(r["at"]))
                    )
                except (TypeError, ValueError):
                    continue
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不加间隔(照旧状态变了就叫 · 宁多不漏)
        errs["last_wake_at"] = f"{type(e).__name__}: {e!s:.80}"
    fresh = rearm_dedupe(
        all_hits,
        emitted,
        rearm,
        judged=judged,
        now_hm=now_hm,
        vetoed=vetoed,
        blocked=lambda h: gap_blocked(h, roles[h.code], last_at, now),
    )
    # DEC-303 S4:回封事件附封单(回封那一刻买一挂单 · 手)与读数表最近一拍大单净额(开板 / 回封时谁在动)
    for h in fresh:
        if h.event_type == EV_LEADER and h.state == "reseal":
            q = quotes.get(h.code) or {}
            h.readings["seal_bid1_hand"] = q.get("bid1_hand")
            try:
                fr = _rows(
                    conn,
                    "SELECT ts, big_net_5m, big_net_day FROM intraday_readings_5min WHERE code = %(c)s "
                    "AND trade_date = %(d)s ORDER BY ts DESC LIMIT 1",
                    {"c": h.code, "d": d},
                )
                h.readings["flow_latest"] = (
                    {k: (str(v) if k == "ts" else _f(v)) for k, v in fr[0].items()} if fr else None
                )
            except Exception as e:  # noqa: BLE001 · 读不到只少这一段
                h.readings["flow_latest"] = None
                errs["reseal_flow"] = f"{type(e).__name__}: {e!s:.80}"
    ids: list[int] = []
    for h in fresh:
        role = roles[h.code]
        wk = wake_block(h, role, names.get(h.code))
        row = _rows(
            conn,
            _SQL_INSERT,
            {
                "d": d,
                "w": injected_clock(
                    now
                ),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
                "category": "anomaly",
                "scope": "individual",
                "codes": Jsonb([h.code]),
                "data": Jsonb(
                    json.loads(
                        json.dumps(
                            {
                                "source": "mcp_real",
                                "at": now.isoformat(timespec="seconds"),
                                **h.readings,
                            },
                            ensure_ascii=False,
                            default=str,
                        )
                    )
                ),
                "analysis": Jsonb(
                    {
                        "event_type": h.event_type,
                        "label": EVENT_CN[h.event_type],
                        "state": h.state,
                        "dedupe_state": dedupe_state(h),
                        "name": names.get(h.code),
                        "summary": h.summary,
                        "conditions": json.loads(
                            json.dumps(h.conditions, ensure_ascii=False, default=str)
                        ),
                        "role": {
                            k: role.get(k)
                            for k in (
                                "holding",
                                "is_leader",
                                "in_line",
                                "line_key",
                                "line_name",
                                "member_role",
                            )
                        },
                        "line_key": role.get("line_key"),
                        "codes": [h.code],
                        "prev_state": emitted.get((h.code, h.event_type)),
                        "wake": wk,
                        "semantics": "机械条件已满足的提示 · 只带读数 · 不是指令 · 买不买归执行官(DEC-338)",
                    }
                ),
                "meta": Jsonb(
                    _meta(
                        f"{EVENT_CN[h.event_type]} · {h.state} · 0-LLM 判据纯函数",
                        {"bars_1min": bars_n.get(h.code, 0)},
                    )
                ),
            },
        )
        ids.append(int(row[0]["id"]))
    _rows(
        conn,
        _SQL_INSERT,
        {
            "d": d,
            "w": injected_clock(now),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
            "category": "summary",
            "scope": "global",
            "codes": Jsonb(codes),
            "data": Jsonb(
                json.loads(
                    json.dumps(
                        {
                            "source": "mcp_real",
                            "at": now.isoformat(timespec="seconds"),
                            "per_code": per_code,
                            "mkt_blowup_rate": mkt_blowup,
                            "gear": gear,
                            "auction_rows": len(auc_rows),
                            "surface_n": len(members),
                            "minute_n": len(minute_set & set(codes)),
                            "minute_degraded": minute_degraded,
                            "pool_n": len(pool),
                            "pool": pool,
                            "pool_all_n": len(pool_all),
                            "books_open": pb_books.get("open"),
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                )
            ),
            "analysis": Jsonb(
                {
                    "n_codes": len(codes),
                    "candidates": len(all_hits),
                    "pushed": len(fresh),
                    "pushed_ids": ids,
                    "notes": notes,
                    "errors": errs,
                    # C2 叫醒去重状态('码|类|态': {last_fire, off})
                    "rearm": rearm,
                }
            ),
            "meta": Jsonb(
                _meta(
                    f"战术事件一轮 · {len(codes)} 只 · 新推 {len(fresh)} 条", {"codes": len(codes)}
                )
            ),
        },
    )
    logger.info(
        f"tactic_events · @{now_hm} codes={len(codes)} candidates={len(all_hits)} pushed={len(fresh)}"
    )
    # 🔴 12-03 B-14(M090):形态格判不了占比 > FORMS_DEGRADED_SHARE ⇒ 本拍作业回执 degraded=true 并写比例(尾盘确认 14:30 前不计)
    fk = [k for k in FORM_KEYS if not (k == "form_tail" and now_hm < TAIL_FROM_HM)]
    f_share, f_u, f_n = forms_unknown_share(
        {c: (v or {}).get("forms") or {} for c, v in per_code.items()}, fk
    )
    f_deg = note_forms_degraded(f_share, f_u, f_n, "tactic_events")
    return {
        "codes": len(codes),
        "candidates": len(all_hits),
        "events": len(fresh),
        "forms_unknown_share": f_share,
        "forms_degraded": f_deg,
        "notes": notes,
        "errors": errs,
    }


@scheduled_job(
    trigger="cron",
    operation="tactic_events",  # 字面量(`job_registration_drift` 静态扫描只认字面量)· = TASK_ID
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-14",
    minute="2-57/5",
    max_instances=1,
    coalesce=True,
)
def job_tactic_events(now: datetime | None = None) -> dict[str, Any]:
    """交易日 09:27~11:32 / 13:02~14:57 每 5 分钟(读数表之后 2 分钟)· 盯盘面 ∪ 持仓八类战术事件(DEC-283 S4 · DEC-338 W2b)."""
    from src.db.pool import db_session

    n = now or now_cn()
    if not in_run_window(n.time()):
        return {"skipped": "outside_window"}
    try:
        with db_session() as conn:
            out = run_tactic_events(conn, n)
            conn.commit()
            return out
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"tactic_events · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


__all__ = [
    "EVENT_CN",
    "EVENT_TYPES",
    "TASK_ID",
    "Bar",
    "Hit",
    "FORM_KEYS",
    "build_roles",
    "forms_asof",
    "forms_of",
    "judge_breakout",
    "judge_first_seal",
    "wake_name",
    "NO_ROOM_KEYS",
    "UNQUALIFIED_SEALED",
    "floors_of",
    "judge_candidates",
    "scope_fit",
    "split_pool",
    "vetoed_kinds",
    "veto_blocks",
    "DIGEST_BUY_FORMS",
    "SCOPE_ROLES",
    "no_room_of",
    "unqualified_of",
    "cluster_context",
    "collect_hits",
    "day_context",
    "dedupe",
    "dedupe_state",
    "find_first_board",
    "gap_blocked",
    "minute_codes",
    "rearm_dedupe",
    "intraday_stats",
    "job_tactic_events",
    "judge_auction",
    "judge_leader",
    "judge_lps",
    "judge_sow",
    "judge_spring",
    "judge_tail",
    "limit_price",
    "parse_miss_tier",
    "run_tactic_events",
    "rvol",
    "spring_precondition",
    "to_bars",
    "wyckoff_readings",
]
