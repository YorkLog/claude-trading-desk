"""触发器台账 PG 访问层(DEC-158 Batch B · trigger_ledger 单一真相 + JSONB 镜像双写)

⚠️ DEC-158 钦定(2026-07-04 ·用户拍板)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/proposals/DEC-158-PLAN-execution-chain-overhaul-2026-07-04.md §4 Batch B

设计(施工单 B1/B2):
- **台账为主**:trigger_ledger 是触发器全生命周期唯一真相(armed→fired/expired/disarmed/
  replaced · fired 行永久留存 + disposed_at 处置登记 · 51.5% 死触发器治本)。
- **镜像双写**:candidate_pool.armed_triggers JSONB 由本模块从台账重建(armed + fired
  未处置)供旧读方(trigger_scan `list_armed_candidates` + LLM `list_candidate_pool`)·
  镜像项带 trigger_id(读方切换 ledger 放收口段 · 铁律 35 两段式本案不做)。
- **合并语义**:武装按 (code, armed_by, trigger_type) 幂等 upsert(partial UNIQUE
  `uq_trigger_ledger_armed_identity` WHERE status='armed')· 多武装方并存 · 废整组
  COALESCE 覆盖(07-03 lhb 武装被 r1_leader 抹掉实证)。
- 状态机:armed → fired / expired / disarmed / replaced(终态 · fired 可另记 disposed_at
  不改 status)· 非法迁移在 SQL WHERE status='armed' 层面自然拒绝(rowcount=0)。

⚠️ DEC-164 · armed_triggers JSONB contract 收口钦定(2026-07-12 · DEC-163 批 3 并入):
1. **镜像键名映射**:镜像 JSONB 键 `type` ↔ 台账列 `trigger_type`(LLM 写入 shape 历史契约 ·
   全部读方[_trigger_matches/LLM]读 `type`)· `sync_mirror._mirror_item` 是**唯一转换点** ·
   禁止改键名对齐列名(牵连 LLM shape + 扫描面 + pusher · 收益为负)。
2. **镜像 shape 单代化**:镜像项 shape 唯一权威 = `_mirror_item`(三代 · 含 trigger_id + 执行包
   6 字段)· 2026-07-12 已全量 sync_mirror 重建(68 项旧 shape 清零)· 任何读方不得再兼容
   无 trigger_id 的一代 shape(adopt 安全网兜底错位窗)。
3. **confirm 两用途契约**:`confirm` 列 = 人类可读确认条件(武装时写)+ 审计尾(降级/改价等
   机器事件以 `[YYYY-MM-DD ...]` 方括号段追加)· fire 判定**从不解析 confirm**(D4 纯函数只
   比价格);**机器可核对的结构化条件唯一容身处 = mechanical_checks JSONB**(_evaluate_
   mechanical_checks 消费)· 不为"拆列"加 migration(Q4d 设计自律:法典只减不增)。
4. **candidate_pool PK=code 单行 vs 账户维**:登记为已知限制(打板 sleeve 与主账户共享池行 ·
   台账以 armed_by/track 区分 · 无 account 列)· 改 PK = 破坏性工程 · DEC-163 批 5 后再评估。
5. **三套止损语义**(权威):执行包 `stop_price` = 入场初始止损(fired 执行卡显示)/
   `position_guard` = 持仓动态保护(峰值-15%/MA20 只升不降 + 除权重置补丁对 · 本文件
   `raise_armed_value` DB 层 enforce + src/fetch/position_guard.py · 勿动)/
   `decisions.stop_loss_trigger` = 决策记录字段(下注单落账)· 三者各司其职不合并。
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session, transactional
from src.db.trigger_lint import (
    derive_price_line_value,
    leg_type_conflict,
    lint_trigger_conditions,
)

# ⚠️ 2026-07-19 P0-1 治本(修复计划批3 · verify_v1/verify_g1/ARB-2)· 行访问 cursor 级 dict_row 收口:
# 本模块被 **双端消费** —— scheduler 侧 pool(db_session · connection 级 dict_row)与 MCP 侧
# record_decision(psycopg.connect 无 row_factory · **tuple 行**)。原 `cast(dict, row)["col"]`
# 写法在 tuple 连接上 TypeError(全周 20 会话 153 次 'tuple indices' · 武装链 07-04 起零成功 ·
# 炸点 sync_mirror:195 / _count_other_armed_executables:227 / _arm_one:372)。
# 治本 = 每个取行 cursor 显式 `conn.cursor(row_factory=dict_row)`(任意连接行为一致 · 函数级收口)·
# 纯 UPDATE/rowcount 处保留 conn.execute(行工厂无关)。守卫:tests/unit/test_db_row_access_convention.py。
# 不动:幂等键/ON CONFLICT/DEC-161 B2 降级语义/_mirror_item shape(DEC-164)/cap 推卡时点(NEW-5)。

logger = get_logger("db")

_VALID_TYPES = ("above", "below", "event")

# 镜像收录的状态:armed(待触发)+ fired 未处置(evening/morning 必须看见 · B4 硬闸对象)
_MIRROR_STATUSES = ("armed", "fired")


def court_down_leg_live_pred(code_expr: str, since_expr: str) -> str:
    """庭裁 executable 下行腿「在场」的 SQL 谓词(别名 `t`)· 闸门 19 与 `driver_weak_break` 共用的单一真相.

    在场 = armed / pending_arm,或已 fired 而之后庭**没有再武装过**同类腿(刚触发、还没被新腿接替的那条)。
    🔴 `#1104 ①`(2026-11-06):原写法对本周期内 armed / fired / pending_arm 取 `max(value)`,fired 不分新旧 ⇒
    XXXXXX 08-31 早已触发的 405 / 385 一直留在 max 里,而在场的是 11-05 武装的 N(#4187)——
    `driver_weak_break` 每晚印「破保护位 405」、闸门 19 对它恒判已破位。被接替的判法 = 存在一条
    `armed_at` 晚于这条 `fired_at` 的庭裁 executable 下行腿(不论那条后来是什么状态:庭重裁过就算接替)。
    `code_expr` / `since_expr` 是调用方的 SQL 表达式(票代码 · 本周期起点,可为 NULL)。
    """
    court_leg = "{a}.trigger_type = 'below' AND {a}.tier = 'executable' AND {a}.armed_by <> 'position_guard'"
    return f"""t.code = {code_expr} AND {court_leg.format(a="t")} AND t.value IS NOT NULL
      AND t.status IN ('armed', 'fired', 'pending_arm')
      AND ({since_expr} IS NULL OR t.armed_at >= {since_expr})
      AND NOT (t.status = 'fired' AND EXISTS (
          SELECT 1 FROM trigger_ledger n
           WHERE n.code = t.code AND {court_leg.format(a="n")} AND n.armed_at > t.fired_at))"""


EXECUTABLE_EXPIRY_TRADING_DAYS = 5  # executable 到期上限 = 5 交易日(advisory 保持 14 自然日)
# executable 必备执行包字段(缺**不可推导**字段 → 降级 advisory · B2「最安全语义」:不丢触发不崩
# record_decision 事务)。
# 🔴 ISSUE-42 治本第二段(2026-08-19):原判据 6 字段缺任一即降级,而其中两个是**可机械推导**的
# —— #1343/44/45 三条做T买腿只缺 valid_window 就丢了执行卡(照做卡 vs 信息卡在盯盘那一刻是两种
# 行为)。改为:可推导字段在 _arm_one 内先补默认(valid_window→'today' 当日 · mechanical_checks→{}
# 无附加旋钮,fire 判定语义等价:_evaluate_mechanical_checks 本就 `mc or {}`);只有真正不可推导的
# 字段(仓位/止损/轨道/source_decision_id —— 编不出数、编错比降级更危险)缺失才降级,且降级
# 原因按 DEC-164 #3 审计尾契约追进 confirm(卡面可见)+ mechanical_checks.tier_downgrade(SQL 可查)。
_EXEC_REQUIRED = (
    "suggested_position_pct",
    "stop_price",
    "track",
    "source_decision_id",
)
# executable 可推导字段 → 默认值(缺时补齐不降级 · 补齐动作留痕进 mechanical_checks.exec_defaults)
_EXEC_DEFAULT_VALID_WINDOW = "today"  # 有效期默认当日
#: 🔴 `valid_window` 闭集(与 DB `ck_trigger_ledger_valid_window` 逐字同集 · 最近一次改 = 0277 · 守卫
#:    `tests/unit/fetch/test_dec257_research_window_and_legs.py` 钉「代码闭集 == 最新迁移的 CHECK 集合」)
VALID_WINDOWS: tuple[str, ...] = ("session", "today", "t+1_auction", "t+1_tail", "session_reprice")


_NEUTRAL_PHRASES = ("买卖", "买入卖出", "买进卖出")


def _is_buy_side(action_on_fire: Any) -> bool:
    """触发器是否买入侧(B4 撤防/孤儿判定用 · 纯函数).

    买入侧 = 触发即评估买入(r1_leader 回调/突破 · evening conditional_buy)。
    卖出侧 = action_on_fire 含 sell/reduce/trim/清/减/止损 关键词(position_guard trailing 等)。
    缺 action_on_fire → 默认买入侧(r1_leader/evening 武装天然买入侧 · 保守含入撤防面)。

    ⚠️ 匹配前先剔 `_NEUTRAL_PHRASES`(见上方注释)—— 否则「不预授权任何买卖」这句
    **系统自己的规范用语**会让每一条规范书写的买入侧提醒腿被判成卖出腿。
    """
    if not action_on_fire:
        return True
    txt = str(action_on_fire).lower()
    for phrase in _NEUTRAL_PHRASES:
        txt = txt.replace(phrase, "")
    sell_markers = ("sell", "reduce", "trim", "清仓", "减仓", "止损", "离场", "卖")
    return not any(m in txt for m in sell_markers)


def arm_side_of(action_on_fire: Any) -> str:
    """武装腿方向('buy'/'sell')· 幂等键第 4 维(DEC-173)· 与 _is_buy_side 同一判据.

    ⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
    详见 docs/decisions/DEC-173-post-v4-week1-fixes.md
    0114 migration 的回填 SQL 与本函数的 sell 标记表**必须逐字同步**。
    """
    return "buy" if _is_buy_side(action_on_fire) else "sell"


# advisory 观察腿的默认 action 文案(PLAN 1.5 / DEC-210 · 与生产 #1606 逐字同款)。
# 三件事在一句话里说清:① 它是信息卡不是执行卡 ② 不预授权任何买卖 ③ 授权面归机会法庭。
# ⚠️ 中性词「买卖」在 `_NEUTRAL_PHRASES` 里会先被剔除 ⇒ 本文案判 `arm_side='buy'`,
#    与「action 为空默认买侧」完全一致(补文案不改方向)。
ADVISORY_DEFAULT_ACTION = "advisory 信息卡 → 交 daily_council 机会法庭重评 · 不预授权任何买卖"


# ════════════════ 扫描器共用的买卖方向判法(W5j 回修 1 · 2026-11-23) ════════════════
#
# 病:09:26 竞价(`auction_trigger._is_sell_action`)、到价扫描(`trigger_scan` 看文案 `_is_buy_side`)、
#    14:48 尾盘(`close_trigger._sell_leg`)各一套判法 —— 后两者不剔「买卖」、不认「离场」,同一条腿三处能判成三个方向;
#    而「筛掉可执行买腿」是静默的,判错一条卖出腿 = 止损不触发且没有任何报错。
# 治:三个扫描器只调下面这一个函数。判据次序:腿型 → 写方 → `arm_side`(武装时由 `arm_side_of` 写死)→ 文案。
#    `_is_buy_side` / `arm_side_of` 与它们的标记词表(DEC-173)一个字没动,只是被当作最后一层。
#
#: 卖出类腿型(`trigger_ledger.leg` 闭集 · 迁移 0290 的 CHECK 集里属卖出侧的那几种 ∪ 预案窗口腿 `auction_exit`)·
#: 另外 `kill_<N>` 腿(论点证伪条款 · 0210 的正则)也是卖出侧,在函数里按前缀认
SELL_LEG_KINDS: frozenset[str] = frozenset(
    {
        "conditional_exit",
        "strength_exit",
        "relay_exit",
        "profit_guard",
        "intraday_stop",
        "overnight_stop",
        "tail_exit",
        "auction_exit",
        # 派工单 C 组 C2(迁移 0346):灾难止损腿(成交价 − k × ATR20 · 盘中一碰 · 没裁全清)
        "disaster_stop",
    }
)

# ── 派工单 C(DEC-341 · 出场与持仓)· 腿的生效日与两种止损 · 复核点 ────────────────────────────────
#: 灾难止损腿名(迁移 0346 进 `ck_trigger_ledger_leg`)· 与结构止损(`conditional_exit`)各管各的 · 一仓一条
DISASTER_STOP_LEG = "disaster_stop"
#: 结构止损腿名(执行官写的 `stop_loss_trigger` · 加仓只收紧这一条的价)
STRUCTURE_STOP_LEG = "conditional_exit"
#: `mechanical_checks.exit_structure.role`:结构止损 = `stop`(旧名照用 · 读方 `desk_fill._FULL_ROLES` 认)· 灾难止损 = `disaster`
#: · 复核点 = `realize`(兑现腿旧名照用 · 到价行与卡面类别标 `review_point`)
DISASTER_ROLE = "disaster"
#: 结构止损的三种口径(`stop_basis` · 规则 `stop.two_kinds`)→ 腿上 `mechanical_checks.stop_basis` 写的值:
#:   `hold_15m` 跌破后 `STRUCT_STOP_HOLD_MIN` 分钟没收回(缺省)· `close` 收盘在其下(14:48 按收盘价核 · 现成机制)·
#:   `touch` 盘中一碰(落成现行口径 `intraday`)
STOP_BASIS_INPUTS: tuple[str, ...] = ("hold_15m", "close", "touch")
STOP_BASIS_DEFAULT_STRUCTURE = "hold_15m"
STOP_BASIS_TO_LEG: dict[str, str] = {"hold_15m": "hold_15m", "close": "close", "touch": "intraday"}
STRUCT_STOP_HOLD_MIN = 15
#: 🔴 A 类(派工单 C §1 C3.2 · W0-SPEC §4.0 写死):复核点到价执行官没裁 ⇒ 机器兜底卖持仓的这个比例
#:   (按板别最小申报单位向下取整 · 不足一手不卖并在卡上说明)· 腿上原先写的「卖 50%」不再是兜底口径
REVIEW_POINT_DEFAULT_SELL_FRAC = 1.0 / 3.0
#: 到价行 / 卡面的类别名(`desk_arrival_pending.facts.category` · 事件流读它)
REVIEW_POINT_CATEGORY = "review_point"
#: 清仓关腿的原因(派工单 C 组 C4 · 台账 #1308)
POSITION_CLOSED_REASON = "position_closed"


# rule:desk.stop_one_effective
def effective_on(effective_from: Any, today_iso: str) -> bool:
    """腿在 `today_iso` 这一天是否已生效(纯函数)· 生效日为空 = 已生效(历史行 · 口径变更日 2026-11-27).

    `effective_from` 可以是 date / ISO 串(镜像项)/ None;读不出的串按已生效(不让坏值把保护腿静默掉 —— 写口只写 date)。
    """
    if effective_from in (None, ""):
        return True
    s = effective_from.isoformat() if isinstance(effective_from, date) else str(effective_from)
    s = s[:10]
    if len(s) != 10:
        return True
    return s <= str(today_iso)[:10]


#: SQL 片段:腿在某一天已生效(表别名 `t` · 参数是一个 SQL 日期表达式)
def effective_sql(day_expr: str, alias: str = "t") -> str:
    return f"({alias}.effective_from IS NULL OR {alias}.effective_from <= {day_expr})"


def stop_clause_text(price: Any, basis_in: str | None) -> str:
    """结构止损的证伪句(纯函数 · 证伪句与腿同口径 · 派工单 C 组 C2.5).

    `close` ⇒「收盘在 X 之下」· `hold_15m` ⇒「跌破 X 后 15 分钟没收回」· `touch` / `intraday` ⇒「盘中触及 X」;
    口径读不出 ⇒ 按缺省 `hold_15m`。
    """
    b = str(basis_in or STOP_BASIS_DEFAULT_STRUCTURE).strip().lower()
    try:
        px = f"{float(price):g}"
    except (TypeError, ValueError):
        px = str(price)
    if b == "close":
        return f"收盘在 {px} 之下"
    if b in ("touch", "intraday"):
        return f"盘中触及 {px}"
    return f"跌破 {px} 后 {STRUCT_STOP_HOLD_MIN} 分钟没收回"


#: 腿上记 `hold_15m` 计时状态的键(`mechanical_checks.struct_hold` · 扫描作业重启不丢)
STRUCT_HOLD_KEY = "struct_hold"
#: 🔴 派工单 CFIX 第 8 条 · 「连续」的断拍上限(连续竞价分钟 · B 类常数 · 起步 3):上一次看到在线下(`last_below_at`)到这一拍
#:   隔了超过这么多分钟(行情缺 / 漏拍 · 中间可能回到过线上)⇒ 不能再说「连续」⇒ 从这一拍重计(扫描每分钟一拍 · 连丢三拍)
STRUCT_HOLD_MAX_GAP_MIN = 3


# rule:stop.two_kinds
def hold_minutes_of(leg: dict[str, Any]) -> int | None:
    """这条腿是不是「跌破后 N 分钟没收回才算到价」的结构止损 · 是 ⇒ N · 否 ⇒ None(纯函数).

    认法:卖出下穿腿 ∧ `mechanical_checks.stop_basis == 'hold_15m'`;N 取腿上 `mechanical_checks.hold_min`(缺 ⇒ `STRUCT_STOP_HOLD_MIN`)。
    """
    mc = leg.get("mechanical_checks")
    if isinstance(mc, str):
        try:
            mc = json.loads(mc)
        except ValueError:
            mc = None
    if not isinstance(mc, dict) or str(mc.get("stop_basis") or "").lower() != "hold_15m":
        return None
    if str(leg.get("type") or leg.get("trigger_type") or "") != "below":
        return None
    try:
        n = int(mc.get("hold_min") or STRUCT_STOP_HOLD_MIN)
    except (TypeError, ValueError):
        n = STRUCT_STOP_HOLD_MIN
    return max(1, n)


# rule:stop.two_kinds
def hold_gate_step(
    state: dict[str, Any] | None, *, below: bool, now: datetime, hold_min: int
) -> tuple[bool, dict[str, Any] | None, str]:
    """`hold_15m` 结构止损的计时(纯函数)→ (这一拍算不算到价, 新状态, 说明).

    - 现价在线上(`below=False`)⇒ 清零(状态 None)· 不到价;
    - 首次跌破 ⇒ 记 `below_since` = 这一拍 · 不到价;
    - 一直在线下 ⇒ 从 `below_since` 到这一拍的**连续竞价分钟**(午休 · 收盘后不计 · `session_minutes_between`)≥ `hold_min` ⇒ 到价;
      否则不到价(说明里印已跌破几分钟)。
    状态读不出(坏值)按首次跌破处理(从这一拍重计 · 不把坏值当已满)。
    🔴 派工单 CFIX 第 1 条:`below_since` 不是今天(北京日)⇒ 从这一拍重计 —— 跨日不续计时(隔夜之后是新的一天,
    竞价开在线上本来就该清零;修前昨天 13:40 记的时点被复位带进新腿,次日 09:31 一拍就按 81 分钟到价)。
    🔴 派工单 CFIX 第 8 条:`now − last_below_at` 超过 `STRUCT_HOLD_MAX_GAP_MIN` 个连续竞价分钟(断拍)⇒ 从这一拍重计
    (修前 `last_below_at` 只写不读:10:00 跌破 · 10:04 ~ 10:13 缺价 · 10:14 再破 ⇒ 仍按 10:00 起算、10:15 就满)。
    `last_below_at` 读不出 / 晚于这一拍 ⇒ 不当断拍(只核 `below_since`)。
    """
    from src.core.time_utils import _CN_TZ
    from src.mcp_shared.trading_session import session_minutes_between

    if not below:
        return False, None, ("收回到结构位上 · 计时清零" if state else "")
    since_s = (state or {}).get("below_since")
    since: datetime | None = None
    if since_s:
        try:
            since = datetime.fromisoformat(str(since_s))
        except (TypeError, ValueError):
            since = None
    if since is not None and (
        since.tzinfo is None or since.astimezone(_CN_TZ).date() != now.astimezone(_CN_TZ).date()
    ):
        since = None  # 跨日 / 不带时区(说不清是哪天)⇒ 当首次跌破
    gap_why = ""
    if since is not None and since <= now:
        try:
            last = datetime.fromisoformat(str((state or {}).get("last_below_at")))
        except (TypeError, ValueError):
            last = None
        if last is not None and last.tzinfo is not None and since <= last <= now:
            gap = session_minutes_between(last, now)
            if gap > STRUCT_HOLD_MAX_GAP_MIN + 1e-9:
                gap_why = (
                    f"断拍 {gap:.0f} 分钟(上次看到在线下 {last.astimezone(_CN_TZ):%H:%M} · > {STRUCT_HOLD_MAX_GAP_MIN} 分钟"
                    " · 中间可能回到过线上)⇒ 从这一拍重计 · "
                )
                since = None
    if since is None or since > now:
        return (
            False,
            {
                "below_since": now.isoformat(timespec="seconds"),
                "last_below_at": now.isoformat(timespec="seconds"),
            },
            f"{gap_why}首次跌破 · 记时点 {now:%H:%M} · 满 {hold_min} 分钟没收回才算到价",
        )
    mins = session_minutes_between(since, now)
    new_state = {**(state or {}), "last_below_at": now.isoformat(timespec="seconds")}
    if mins + 1e-9 >= hold_min:
        return True, new_state, f"自 {since:%H:%M} 跌破后 {mins:.0f} 分钟没收回(≥{hold_min})⇒ 到价"
    return (
        False,
        new_state,
        f"自 {since:%H:%M} 跌破 · 已 {mins:.0f} 分钟(满 {hold_min} 分钟才算到价)",
    )


# rule:stop.two_kinds
def struct_hold_step(
    conn: psycopg.Connection[Any], *, trigger_id: int, below: bool, now: datetime, hold_min: int
) -> tuple[bool, str]:
    """台账一条 `hold_15m` 腿走一拍计时(读腿上的状态 → `hold_gate_step` → 写回)· 返 (到价, 说明).

    状态住 `trigger_ledger.mechanical_checks.struct_hold`(只认这一行 · 不读镜像)⇒ 扫描作业重启不丢计时;
    只对 `status='armed'` 的腿写。读写失败 ⇒ (False, 原因)(不让一次库错把止损误判成到价 · 下一拍重核)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT mechanical_checks -> %s AS st FROM trigger_ledger WHERE trigger_id = %s AND status = 'armed'",
            (STRUCT_HOLD_KEY, trigger_id),
        )
        row = cur.fetchone()
    if row is None:
        return False, "腿不在 armed"
    st = row.get("st")
    if isinstance(st, str):
        try:
            st = json.loads(st)
        except ValueError:
            st = None
    fire, new_state, why = hold_gate_step(
        st if isinstance(st, dict) else None, below=below, now=now, hold_min=hold_min
    )
    if new_state != (st if isinstance(st, dict) else None):
        conn.execute(
            "UPDATE trigger_ledger SET mechanical_checks = CASE WHEN %(st)s::jsonb IS NULL "
            "THEN COALESCE(mechanical_checks, '{}'::jsonb) - %(k)s "
            "ELSE jsonb_set(COALESCE(mechanical_checks, '{}'::jsonb), ARRAY[%(k)s], %(st)s::jsonb, true) END "
            "WHERE trigger_id = %(tid)s AND status = 'armed'",
            {
                "st": json.dumps(new_state, ensure_ascii=False) if new_state is not None else None,
                "k": STRUCT_HOLD_KEY,
                "tid": trigger_id,
            },
        )
    return fire, why


def stop_clause_condition(price: float, basis_in: str | None) -> dict[str, Any]:
    """证伪子句的机器条件(与 `stop_clause_text` 同口径 · `holding_thesis.kill_conditions_from_clauses` 读 metric / op / value)."""
    b = str(basis_in or STOP_BASIS_DEFAULT_STRUCTURE).strip().lower()
    if b == "close":
        return {"metric": "close", "op": "<", "value": float(price)}
    cond: dict[str, Any] = {"metric": "price", "op": "<", "value": float(price)}
    if b not in ("touch", "intraday"):
        cond["hold_min"] = STRUCT_STOP_HOLD_MIN
    return cond


#: 只产卖出侧腿的写方(`_V3_ARMER_WHITELIST` 里这几位只给持仓挂保护 / 兑现 / 离场 / 证伪 / 抛压日历腿 · 现查 2026-11-23):
#: `position_guard` 持仓 trailing · `profit_guard` 浮盈保护卖一半 · `overnight_guard` 次日隔夜止损 ·
#: `kill_materialize` 论点 kill 条款 · `unlock_materialize` 持仓解禁抛压(event 腿 · 文案「退出侧风险监控」无卖出标记词)·
#: `sentinel_fallback` 哨兵断流日代产(限 below 止损型)
SELL_ONLY_ARMERS: frozenset[str] = frozenset(
    {
        "position_guard",
        "profit_guard",
        "overnight_guard",
        "kill_materialize",
        "unlock_materialize",
        "sentinel_fallback",
    }
)


class LegSideVerdict(NamedTuple):
    """`judge_leg_side` 的结果(只读)."""

    side: str  # sell / buy / unknown
    basis: str  # leg_kind / armer / arm_side / text / no_text
    retired_buy: bool  # executable ∧ side=='buy'(要退场的可执行买腿)
    eval_side: str  # 扫描器求值 / 印卡用的方向(sell / buy)


def judge_leg_side(row: dict[str, Any]) -> LegSideVerdict:
    """台账腿 / 镜像项的买卖方向(纯函数 · 09:26 竞价 · 盘中到价扫描 · 14:48 尾盘三个扫描器共用这一个).

    - `side` ∈ `sell` / `buy` / `unknown`;`basis` 说是凭什么判的(`leg_kind` / `armer` / `arm_side` / `text` / `no_text`):
      ① 腿型在 `SELL_LEG_KINDS` 或是 `kill_<N>` ⇒ sell;② 写方在 `SELL_ONLY_ARMERS` ⇒ sell(这两条压过 `arm_side`:
      写错的 `arm_side='buy'` 不会把保护腿判成买腿);③ `arm_side='sell'` ⇒ sell;④ 文案为空 ⇒ unknown
      (写口对空文案落的 `arm_side='buy'` 只是缺省值,不是判断 · 判不清不筛);⑤ `arm_side='buy'` ⇒ buy;
      ⑥ 没有 `arm_side`(镜像旧形状 · 扩键前同步的)⇒ 按写口落 `arm_side` 的同一判据 `arm_side_of(文案)` 现算。
    - `retired_buy` = executable ∧ side=='buy' —— 夜里不再武装的可执行买腿:三个扫描器都不让它到价、不求值、不上卡。
    - `eval_side` = 扫描器拿来求值 / 印卡的方向:sell / buy 照 `side`;unknown 时 executable ⇒ sell(可执行腿里只剩卖出腿,
      判不清时按保护腿求值,T+1 等卖出闸照过)、观察档 ⇒ buy(观察腿本来就是买入方向的信息行)。
    """
    tier = str(row.get("tier") or "advisory")
    leg = str(row.get("leg") or "")
    armed_by = str(row.get("armed_by") or "")
    arm_side = str(row.get("arm_side") or "").strip().lower()
    text = str(row.get("action_on_fire") or "").strip()
    if leg in SELL_LEG_KINDS or leg.startswith("kill_"):
        side, basis = "sell", "leg_kind"
    elif armed_by in SELL_ONLY_ARMERS:
        side, basis = "sell", "armer"
    elif arm_side == "sell":
        side, basis = "sell", "arm_side"
    elif not text:
        side, basis = "unknown", "no_text"
    elif arm_side == "buy":
        side, basis = "buy", "arm_side"
    else:
        side, basis = arm_side_of(text), "text"
    executable = tier == "executable"
    unknown_side = "sell" if executable else "buy"
    eval_side = unknown_side if side == "unknown" else side
    return LegSideVerdict(side, basis, executable and side == "buy", eval_side)


def _advisory_action_or_default(action_on_fire: str | None, tier: str) -> str | None:
    """advisory 腿的 action 为空时补默认文案(纯函数 · PLAN 1.5).

    只对 `tier='advisory'` 且文本为空/纯空白生效;executable 与已有文案原样返回。
    """
    if tier != "advisory":
        return action_on_fire
    if str(action_on_fire or "").strip():
        return action_on_fire
    return ADVISORY_DEFAULT_ACTION


def _executable_missing_fields(
    suggested_position_pct: float | None,
    stop_price: float | None,
    valid_window: str | None,
    mechanical_checks: dict[str, Any] | None,
    track: str | None,
    source_decision_id: str | None,
) -> list[str]:
    """executable 执行包缺哪些字段(B2 · 缺**不可推导**字段才不达 executable 门槛)· 纯函数可单测.

    🔴 ISSUE-42 治本第二段(2026-08-19):valid_window / mechanical_checks 是可推导字段
    (_arm_one 内先补默认 'today' / {}),不再进缺字段清单;mechanical_checks={} 视为「有 ·
    无附加旋钮」(fire 判定 `mc or {}` 语义等价)。不可推导 4 字段见 _EXEC_REQUIRED。
    """
    vals = {
        "suggested_position_pct": suggested_position_pct,
        "stop_price": stop_price,
        "track": track,
        # record_execution 闭环强依赖 decision_id(§1.3 断点治本)· 缺 = 无法闭环 → 不达 executable
        "source_decision_id": source_decision_id,
    }
    return [k for k, v in vals.items() if v is None]


def _lookup_plan_lineage(
    conn: psycopg.Connection[Any], code: str, arm_side: str
) -> dict[str, Any] | None:
    """直挂路血缘回查:该 code 同向最近活预案的 (track, source_decision_id).

    🔴 DEC-198 / pending#230(2026-08-21):这两个是**纯血缘字段**(编不错 · 全表
    `source_decision_id` 100% 填充),缺失只发生在不经 record_trade_plan 的直挂路
    ⇒ 回查补默认优于降级丢执行卡。查不到(该 code 无同向活预案)返 None,调用方照旧降级。
    """
    sides = ("buy", "add") if arm_side == "buy" else ("sell", "reduce")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT track, source_decision_id FROM trade_plans
            WHERE code = %s AND side = ANY(%s)
              AND status IN ('provisional', 'born', 'armed', 'triggered', 'partial')
            ORDER BY plan_id DESC LIMIT 1
            """,
            (code, list(sides)),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def _add_trading_days(base: date, n: int, conn: Any | None = None) -> date:
    """base 日 + n 个交易日 · 有 `conn` 走 `trade_calendar`(精确),否则跳周末近似.

    🔴 **2026-09-02 · DEC-211 §1.2 / PLAN 2.7:加 `conn` 路**。
    只跳周末的版本**把长假当成交易日**:2026-09-30 武装 + 5「交易日」= 10-07,
    而 10-01~10-07 是国庆休市 —— 那条腿会在**假期里**到期,节后开盘第一天它已经不在了。
    (同型病 `trading_days.realize_deadline` 2026-08-29 已经治过一次,判据在那边;
    这里不再造第二套日历算法,直接调它 —— 一个算法两份实现是本项目第一号病。)

    ⚠️ **降级范式沿用 `trading_days`**:日历表覆盖不到(`basis != 'trade_calendar'`)时退回
    跳周末近似,**不用它的 ×1.4 自然日近似** —— 本函数的用途是「到期上限」,
    跳周末是**更保守**的那一侧(算出来的日期更早),而 ×1.4 会给出更晚的日期。
    保守方向不能因为降级而反转。`china_invest_test` 的 `trade_calendar` 是空表,
    所以测试里走的正是这条降级路(与改动前逐字同结果)。
    """
    if conn is not None and n >= 1:
        try:
            from src.db.trading_days import realize_deadline as _rd

            d, basis = _rd(conn, start=base, window_td=n)
            if d is not None and basis == "trade_calendar":
                return d
        except Exception as e:  # noqa: BLE001 · 日历读不到绝不拖垮武装,降级到跳周末近似
            logger.warning(f"trigger_ledger · trade_calendar 读取失败,退跳周末近似 · {e!s:.120}")
    d = base
    added = 0
    while added < n:
        d = d + timedelta(days=1)
        if d.weekday() < 5:  # 0-4 = Mon-Fri
            added += 1
    return d


def _cap_executable_expiry(
    expiry: str | None, armed_at: str | None, conn: Any | None = None
) -> str:
    """**无主** executable 腿的到期上限 = min(武装方给的, 武装日 + 5 交易日)· 缺则取上限.

    🔴 **2026-09-02 · DEC-211 §1.2 / PLAN 2.7:本函数退为「无主腿」的上限校验。**

    寿命合一之后,**挂在预案下的腿由 plan 的寿命管**(`expiry := plan.expiry`),
    本函数一律不碰它们(`_arm_one(plan_governed=True)`)。原因是这里曾经同时扮演两个角色:
      - `trigger.expiry`(executable)= 这条扳机武装多久 ⇒ 5 交易日后按新数据重武装;
      - `plan.expiry` = 这个 thesis 有效多久(庭定)。
    两者共用一个 min() 的后果是**腿总比单短**(真核 @2026-08-16 那「5 条不一致」全是它),
    于是 `dead_leg_live_plan` 天天有活干:单还 armed、腿已过期,卡面写着「在等触发」
    而机械层不会再动 = 假的可执行性。⇒ 寿命只留一个时钟,在 plan 上。

    仍然保留的那一半:**没有 plan 兜底的 executable 腿**(如 endgame t1 self-arm 直入腿)
    不许无限陈化,5 交易日上限照旧。
    ⚠️ 截断时**必须留痕**:静默把腿改短正是上面那个病看不见的原因。
    """
    base = today_cn()
    if armed_at:
        try:
            base = date.fromisoformat(str(armed_at)[:10])
        except ValueError:
            base = today_cn()
    max_exp = _add_trading_days(base, EXECUTABLE_EXPIRY_TRADING_DAYS, conn)
    if expiry is None:
        return max_exp.isoformat()
    try:
        exp_d = date.fromisoformat(str(expiry)[:10])
    except ValueError:
        return max_exp.isoformat()
    if exp_d > max_exp:
        logger.warning(
            f"trigger_ledger · 无主 executable 腿到期 {exp_d} 超上限(武装日 {base} + "
            f"{EXECUTABLE_EXPIRY_TRADING_DAYS} 交易日 = {max_exp})⇒ 截断 · "
            "挂在预案下的腿不走这条路(寿命归 plan · DEC-211 §1.2)"
        )
    return min(exp_d, max_exp).isoformat()


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


MIRROR_COLS: tuple[str, ...] = (
    "trigger_id",
    "code",
    "trigger_type",
    "value",
    "confirm",
    "expiry",
    "action_on_fire",
    "armed_by",
    "armed_at",
    "status",
    "fired_at",
    "fired_price",
    "tier",
    "suggested_position_pct",
    "stop_price",
    "valid_window",
    "mechanical_checks",
    "track",
    "playbook_id",
    "leg",
    "template_id",
    "source_decision_id",
    # W5j 回修 1(2026-11-23):方向列进镜像 —— 到价扫描读的是镜像,`judge_leg_side` 要拿台账武装时写死的方向,
    #   不再只能从文案反推。三处用 `_cols` 的都是 SELECT(`sync_mirror` · `list_armed_for_holdings` · `list_armed_orphans`),
    #   没有 INSERT 跟着变;扩键前同步的旧镜像缺这个键 ⇒ `judge_leg_side` 按写口同一判据现算(下一次 `sync_mirror` 补上)
    "arm_side",
    # 派工单 C 组 C1(0346):生效日进镜像 —— 三路扫描面(镜像 · 持仓 · 孤儿腿)都按它跳过「生效日 > 今天」的腿
    "effective_from",
)


def _cols(prefix: str = "") -> str:
    return ", ".join(f"{prefix}{c}" for c in MIRROR_COLS)


def _mirror_item(row: dict[str, Any]) -> dict[str, Any]:
    """台账行 → 旧 JSONB 触发器形状(兼容 trigger_scan._trigger_matches + LLM 读方)+ 台账字段."""
    return {
        "trigger_id": row.get("trigger_id"),
        "type": row.get("trigger_type"),
        "value": _num(row.get("value")),
        "confirm": row.get("confirm"),
        "expiry": _iso(row.get("expiry")),
        "action_on_fire": row.get("action_on_fire"),
        "armed_by": row.get("armed_by"),
        "armed_at": _iso(row.get("armed_at")),
        "fired_at": _iso(row.get("fired_at")),
        "fired_price": _num(row.get("fired_price")),
        "status": row.get("status"),
        # DEC-161 B1 · 执行包字段进镜像(LLM/trigger_scan 读方按 tier 分流 · B3)
        "tier": row.get("tier"),
        "suggested_position_pct": _num(row.get("suggested_position_pct")),
        "stop_price": _num(row.get("stop_price")),
        "valid_window": row.get("valid_window"),
        "mechanical_checks": row.get("mechanical_checks"),
        "track": row.get("track"),
        # DEC-171 批2 · 预案腿三键进镜像(四代 shape · DEC-164 shape 单代化:
        # 本次扩键当晚已全量 sync_mirror 重建,读方无需兼容三代 shape)
        "playbook_id": str(row["playbook_id"]) if row.get("playbook_id") else None,
        "leg": row.get("leg"),
        "template_id": row.get("template_id"),
        # ⚠️ 批2 A-1(2026-08-09)· `source_decision_id` 进镜像 —— 这是 A-2 的**上游**:
        #   执行卡原本只写「执行后走 record_execution 回报」却不给 decision_id,
        #   成交后 Cowork 侧 LLM 不知道传什么 ⇒ 只能新开一条 user_dialogue 记账 ⇒
        #   trade_plans 永远等不到回写(生产真核 @2026-08-09:executed **历史 0**)。
        #   扩键后需全量 sync_mirror 重建一次(同 DEC-164 shape 单代化纪律)。
        "source_decision_id": (
            str(row["source_decision_id"]) if row.get("source_decision_id") else None
        ),
        # W5j 回修 1 · 方向进镜像(扫描器共用判法 `judge_leg_side` 读它)
        "arm_side": row.get("arm_side"),
        # 派工单 C 组 C1 · 生效日(空 = 已生效)
        "effective_from": _iso(row.get("effective_from")),
    }


def sync_mirror(conn: psycopg.Connection[Any], code: str) -> int:
    """从台账重建 candidate_pool.armed_triggers 镜像(armed + fired 未处置)· 返镜像条数.

    fired 已处置(disposed_at 非空)/ expired / disarmed / replaced 不进镜像(台账可查)·
    镜像空 → 列置 NULL(旧读方 `armed_triggers IS NOT NULL` 语义不变)。
    仅在池行可写(removed_at IS NULL 不强求:镜像跟随台账 · 池外行 UPDATE 0 行无害)。
    """
    # 2026-07-19 P0-1 · cursor 级 dict_row(原 dict(tuple) 在 tuple 连接上必炸 · NEW-1 第三断点)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT {_cols()} "  # 批2 A-1 · 回报凭据进镜像(列清单 = MIRROR_COLS 单一真相)
            "FROM trigger_ledger "
            "WHERE code = %s AND (status = 'armed' OR (status = 'fired' AND disposed_at IS NULL)) "
            "ORDER BY trigger_id",
            (code,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    items = [_mirror_item(r) for r in rows]
    payload = json.dumps(items, ensure_ascii=False) if items else None
    conn.execute(
        "UPDATE candidate_pool SET armed_triggers = %s::jsonb WHERE code = %s",
        (payload, code),
    )
    return len(items)


def _identity_already_executable(
    conn: psycopg.Connection[Any], code: str, armed_by: str, trigger_type: str, arm_side: str
) -> bool:
    """该武装身份是否已有 armed executable 行(原 B2 cap 判定的一半 · 🪦 上限 2026-10-14 随 DEC-287 退役后只剩行工厂矩阵测试在用).

    2026-07-19 P0-1 · fetchone() is not None 本身行工厂无关(agnostic)· 保留 conn.execute。
    ⚠️ DEC-173:身份口径随幂等键同步加 arm_side(否则买入腿会被自己的卖出腿当成「已存在」
    而免掉 cap 计数 · 两侧口径必须与 ON CONFLICT 一致)。
    """
    with conn.execute(
        "SELECT 1 FROM trigger_ledger WHERE code=%s AND armed_by=%s AND trigger_type=%s "
        "AND arm_side=%s AND status='armed' AND tier='executable' LIMIT 1",
        (code, armed_by, trigger_type, arm_side),
    ) as cur:
        return cur.fetchone() is not None


def _count_other_armed_executables(
    conn: psycopg.Connection[Any], code: str, armed_by: str, trigger_type: str, arm_side: str
) -> int:
    """全系统 armed executable **买腿**计数(排除当前武装身份 · 原 B2 cap 判定 · 🪦 上限 2026-10-14 随 DEC-287 退役后只剩行工厂矩阵测试在用).

    2026-07-19 P0-1 · cursor 级 dict_row(原 :227 = executable 路径首炸点 · 07-17 600183 现场)。
    ⚠️ DEC-173 · 身份口径加 arm_side(同上)。
    🔴 DEC-278 ②(2026-10-09用户拍板):上限只管买入腿 —— 卖腿(持仓止损 / 兑现 / 时间腿)
    既不受限也不占位。实证:XXXXXX 09:35 成交钩子建的止损 N / 兑现 N 两腿,因当日 10 张庭买单
    把 12 个位占满被降成 advisory(真跌破时只出信息卡),降级卡还只进了日度汇总。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT count(*) AS n FROM trigger_ledger WHERE status='armed' AND tier='executable' "
            "AND arm_side='buy' "
            "AND NOT (code=%s AND armed_by=%s AND trigger_type=%s AND arm_side=%s)",
            (code, armed_by, trigger_type, arm_side),
        )
        row = cur.fetchone()
    return int(row["n"]) if row else 0


# ⚠️ DEC-171 批 2(2026-08-02)· v4 armer 白名单(design_C §5.2-2:武装权收口 · 五庭并立
#   根子=武装权散落 13 armer)· sentinel_fallback 仅限 below 止损型+断流日(R1 矛盾 #9)。
# 批 2 全 log-only(白名单外 WARNING 不拒),切换日 _V3_ARMER_ENFORCE 改 "hard" 转硬闸。
_V3_ARMER_WHITELIST = frozenset(
    {
        "research_court",  # daily_council 持仓/机会法庭
        "tail_planner",  # endgame_plan 尾盘预案
        "overnight_guard",  # tail_entry executed 当晚自动武装次日 overnight_stop
        "position_guard",  # 持仓 trailing(现役 · 链无关)
        # ⚠️ DEC-278 ④(2026-10-09 ·用户拍板 R1 方向 + 全历史回测定参)· **唯一产 executable 的机器武装方**,
        #   与上面「只产 advisory」的几位不同,所以三条理由逐条写:
        #   ① 它不产新判断:规则与三个参数(激活线 / k / 卖一半)由用户拍板、写死在 `profit_guard` 常量里,
        #      机器只代入本周期峰值与 ATR —— 与成交钩子按决策落出场腿(DEC-213 §1.1)同性质:**拍板时就预授权了**;
        #   ② 腿挂在该票**活着的卖出单**名下(`playbook_id` · 载体唯一 · DEC-211),没有卖出单就不挂;
        #   ③ 它只卖**已持仓的一半**(保护,不开新仓),响了仍是推卡、人下单(人在环中不变)。
        "profit_guard",  # R1 浮盈保护腿(0 LLM · executable · 挂卖出单)
        # ⚠️ DEC-173 收尾批(2026-08-08 · **用户当场拍板方案 A** 后加入 · 铁律11 已核 DEC-171
        # 决议 9「武装方收口五白名单」)· 这条不是「发现类 job 自建进场腿」那种被排除的情形:
        #   ① 只产 **advisory**(信息卡),硬编码不接受入参 —— 决议 2「唯一裁决点」不受影响
        #   ② **不产新判断**:阈值与方向逐字取自 `holding_thesis.kill_conditions`,
        #      机器一个数都不改(方向词不唯一就不挂,宁缺勿反)
        #   ③ 它武装的是**这只票自己的论点证伪条件**,不是外加的价格线 ——
        #      所以 core 轨「不给价格止损」的退出铁律不破
        # 拍板背景:core 轨持仓 15 条 kill 全靠每晚 LLM 人工核,任务一断就整天没人看。
        "kill_materialize",  # 论点 kill → advisory 腿(0 LLM · 只读论点不改论点)
        # ⚠️ G-1(2026-08-21 · AUDIT-2026-08-21 §2 · PLAN 晚4)· kill_materialize 的**解禁日历**
        # 同族件,三条豁免理由逐条对得上:
        #   ① 只产 **advisory event 腿**(硬编码不接受入参;event 型 trigger_scan 跳过比价
        #      永不 fire)—— 它是法庭 S2 kill 核对的台账材料,不是行动信号,不误触哨兵否决
        #   ② **不产新判断**:解禁日/股数/占比全来自 share_float_unlock(交易所披露日历),
        #      阈值 >15% 流通是审计拍板判据,机器一个数都不改
        #   ③ 它武装的是**客观抛压日历事实**,卖不卖仍归当晚夜链庭段 A(持仓法庭)
        # 治的缺陷:40,955 行未来解禁在库而 kill 侧零腿 —— 大解禁只以证据包两字符出现,
        # 法庭每晚必读的 ledger 面看不见它。
        "unlock_materialize",  # 解禁日历 → advisory event 腿(0 LLM · 只读交易所日历)
        # 🪦 `dossier_gate`(R7 档案价位否决 → advisory 买入侧观察腿 · 2026-08-17 入白名单)2026-10-29 移出:宿主覆盖档案随 v6 切换
        #    退役(2026-08-27 · `scripts/v6_cutover_cleanup.py` ① 把 armed 腿全部 disarm 并转录复活条件),全仓再无造腿方;
        #    留在白名单 = 给一个已退役载体留着武装权。历史行的标签(`dash_endgame_data`)与孤儿判据(`_NON_DIRECTION_ARMERS`)照旧认它。
        # ⚠️ 2026-09-08 · `kill_materialize` 的**研究侧镜像**,三条豁免理由逐条对得上:
        #   ① 只产 **advisory**(tier 硬编码,不接受入参覆盖)—— 决议 2「唯一裁决点」不受影响;
        #      触发后的动作只是「把这条研究层论点推进机会法庭,按兑现两问(DEC-214 / DEC-289 P6)重评」,不预授权买卖
        #   ② **不产新判断**:价位逐字取自 `active_directions.key_stocks[].breakout_confirm_price`
        #      (LLM 自己写下的点火位),机器一个数都不改;**缺确认位就不产腿**(不拿甜点价顶替)
        #   ③ 它武装的是**方向图自己那条论点的点火位**,不是外加的价格线 ——
        #      而且 **DEC-214 §1.5 本来就要求它存在**:「方向图每条 T>10 论点有 advisory 观察腿
        #      —— 没有它研究层就真的没有下注通道」
        # 🔴 **它不是「发现类 job 自建进场腿」**(即上面 `r1_leader_discovery` 被排除的那一类):
        #    它一只票都不发现 —— 腿的清单本来就由 `record_active_direction` 算好并以
        #    `next_action` 文字**要求 LLM 逐条武装**,本 job 只是把那个人工动作换成机器面。
        # 治的缺陷(2026-09-08 现查):52 只 active key_stock 有确认位,而挂上腿的只有 **6** 只
        #    ⇒ **45 条纯研究层论点点火了也不会被推上庭**,而所有检查全绿(铁律 43.1 高危三特征:
        #    跨载体 + 中间有人工动作 + 断了不报错)。
        "ignition_watch_materialize",  # 方向图点火位 → advisory 观察腿(0 LLM · 只读方向图不改方向图)
        "user_adhoc",  #用户ad-hoc 对话
        "sentinel_fallback",  # 哨兵断流日代产(限 below 止损型)
        # ⚠️ PLAN 1.1 / DEC-210(2026-09-03)· v6 组T 宿主机械化(2026-08-27)时
        # `trade_plans._TRANSITIONS['armed']` 加了 `t_plan_job`,**这张白名单没跟着加** ⇒
        # 06:40 每天走到 `_arm_one` 硬拒,2026-09-01 起做T 落腿 0(`t_grant_daily` 有行
        # 而 `armed_by ilike 't_plan%'` = 0)。三条豁免理由与 kill/unlock/dossier 同款:
        #   ① 只在**当日授权令**(T_GRANT · 裁决庭签发)的额度内产腿,不接受入参覆盖
        #   ② **不产新判断**:价位由授权令的 max_pct / slice 与当日行情机械算出,
        #      方向逐字取自既定减仓单(倒T)或授权令(正T),机器一个数都不改
        #   ③ 它武装的是**裁决庭已经批过的那笔做T 本身**,不是新开一个方向
        # 时序理由(为什么必须自放行):常规放行方哨兵跑 06:15,早于 t_plan_job(06:40),
        # 而做T 腿 expiry=当日 ⇒ 没有任何机制会 arm 它,不自放行就静默作废。
    }
)
_V3_ARMER_ENFORCE = "hard"  # 2026-08-02 转硬(用户拍板:存量已退役 · 切换日=08-03 · runbook C5)

# ⚠️ DEC-172 钦定(2026-08-04)· ISSUE-05 治本 · 重大变更需用户当场拍板
# 白名单收的是**武装身份(armer)**,不是任务名;但两条路径把**任务名**直接当 armer 传:
#   ① record_decision 的 armed_triggers 路径:armed_by_default = input_data.task_id
#      → 'daily_council' 被硬拒(2026-08-03 现场:研究会给观察票挂触发价直接被拒,
#        绕道 record_trade_plan(origin='opportunity_court') 才成功)。
#   ② ad-hoc 对话侧手写 'user_dialogue' —— 白名单里是 'user_adhoc',一字之差同样被拒。
# 治法不是放宽白名单(那会让武装权重新散落),而是**在闸门前把任务名归一到身份**:
#   任务名 → 它在五庭里的武装身份。归一表之外的仍然拒(收口语义不变)。
# 详见 docs/decisions/DEC-172-v4-firstday-gaps.md
_ARMER_TASK_ALIASES = {
    "daily_council": "research_court",  # 日终研究会两庭
    "position_court": "research_court",
    "opportunity_court": "research_court",
    "endgame_plan": "tail_planner",  # 作战台下午场(DEC-283 起两场同为执行官)
    "endgame_plan_am": "tail_planner",  # 🔴 DEC-283 K10 · 作战台上午场(执行官)· 与下午场同一造腿身份
    "overnight_sentinel": "sentinel_fallback",  # 哨兵断流日代产(仍受 below 限型约束)
    "user_dialogue": "user_adhoc",  # ad-hoc 对话历史别名
    "user_chat": "user_adhoc",
    "chat_consultation": "user_adhoc",
    "project_dialogue": "user_adhoc",
}


# ⚠️ PLAN 1.1 / DEC-210(2026-09-03)· **能把预案推进 `armed` 的 actor 的单一真源**。
# `trade_plans._TRANSITIONS['armed']` 直接 import 本元组,不许再抄一份 —— 抄一份正是
# 2026-09-01 `t_plan_job` 每天硬崩的根因(那边写了、这边没写,同一个 job 两侧口径不一致)。
#
# 每个成员必须落进**恰好一个**桶,否则 `unclassified_plan_arming_actors()` 会报出来:
#   - **造腿方**:会调 `_arm_one` 自建腿 ⇒ `normalize_armer(actor)` 必 ∈ `_V3_ARMER_WHITELIST`
#   - **只放行方**:只把已存在的 `pending_arm` 腿 UPDATE 成 `armed`(腿是别人按自己的
#     身份造的)⇒ 登记进 `PLAN_RELEASE_ONLY_ACTORS`,**不给造腿权**(DEC-171 决议 9 武装权收口)
PLAN_ARMING_ACTORS: tuple[str, ...] = (
    "user_adhoc",
    # `#848`(2026-10-09):pm 槽 §4 自放行(DEC-199 · `_SELF_ARM_TASKS`)记真名 —— 原只能不带 actor 走默认,
    #   放行被记成 overnight_sentinel ⇒ pm 自放行与哨兵放行(已随 DEC-338 退役)分不开。`normalize_armer` 别名到造腿身份 tail_planner(本就在白名单)。
    #   `review_trade_plan_impl` 核:只许放行 origin='endgame_plan' ∧ trade_date=今日 的单。
    "endgame_plan",
    # 🔴 DEC-283 K10(2026-10-11):上午场也是执行官 ⇒ 放行自己当日产的单(`review_trade_plan_impl` 核 origin='endgame_plan' ∧ 今日)
    "endgame_plan_am",
)

#: 上面这些 actor 里「只放行、不造腿」的那些(登记即分类 · 见 PLAN_ARMING_ACTORS 注释)。
#: 造腿走 `record_trade_plan_impl` → `_arm_one`(按**建单方**身份)→ 降 `pending_arm`;
#: 放行方只做 `UPDATE trigger_ledger SET status='armed' WHERE status='pending_arm'`。
#: 🪦 原唯一成员 `sentinel_watchdog`(09:00 机械放行档)DEC-338 起随放行退场 ⇒ 空(分类守卫照跑)
PLAN_RELEASE_ONLY_ACTORS: tuple[str, ...] = ()

#: 买入入场类腿型(台账腿型闭集 · 迁移 0290 `ck_trigger_ledger_leg` 的 CHECK 集现查 2026-11-23:里面不属 `SELL_LEG_KINDS`、
#: 不是 `kill_<N>`、也不是观察档 `challenge_watch` 的入场腿)· W5n 回修 R1:可执行腿是这几种 ⇒ 不看文案,一律当买腿拒收
BUY_LEG_KINDS: frozenset[str] = frozenset(
    {"auction_entry", "pullback_entry", "tail_entry", "breakout_entry", "sweet", "retest_entry"}
)

#: 🪦 可执行买入腿退场的指路句(DEC-338 · W5n 第 7 组)· `_arm_one` 拒收时原样抛
EXECUTABLE_BUY_LEG_RETIRED_MSG = (
    "可执行买入腿(tier='executable' ∧ 买入方向)已退役(DEC-338 起退场:夜里不再出买单,台账不再挂到价买入执行腿)—— "
    "买入只有执行官白天的指令一条路(`record_decision` · reason_class='desk_entry' · 可成交即由机器记成交);"
    "研究票的观察腿照旧挂(tier='advisory' · 只推信息卡)"
)
#: W5n 回修 R1:可执行腿判不出买卖方向(空文案 · 非卖出腿型 · 非卖出写方)⇒ 拒收的指路句
EXECUTABLE_LEG_SIDE_UNKNOWN_MSG = (
    "可执行腿判不出买卖方向(没有 action_on_fire 文案 · 腿型不是卖出腿 · 写方不是只产卖出腿的那几位)—— "
    "卖出腿请写 action_on_fire='sell'(或用卖出腿型 intraday_stop / conditional_exit / strength_exit …);"
    "可执行买入腿已退役(DEC-338)"
)


# DEC-173 · 硬拒 armer 的 CRITICAL 去重集(每进程每身份一条 · 见 _check_armer_whitelist)
_REJECTED_ARMERS_SEEN: set[str] = set()


def normalize_armer(armed_by: str | None) -> str:
    """任务名 → 武装身份归一(DEC-172)· 已是身份的原样返回 · 未知原样返回(交白名单拒)."""
    key = str(armed_by or "").strip()
    return _ARMER_TASK_ALIASES.get(key, key)


def unclassified_plan_arming_actors(actors: Iterable[str] | None = None) -> tuple[str, ...]:
    """返回既不是合法武装身份、也没登记为只放行方的 actor(空元组 = 两张表同源).

    PLAN 1.1 守卫的可调用形态 —— 单测既用真集合断言空,也喂一个假身份验证它会响
    (铁律 38⑤ 反向自测)。
    """
    pool = PLAN_ARMING_ACTORS if actors is None else actors
    return tuple(
        a
        for a in pool
        if a not in PLAN_RELEASE_ONLY_ACTORS and normalize_armer(a) not in _V3_ARMER_WHITELIST
    )


def _check_armer_whitelist(armed_by: str, trigger_type: str, action_on_fire: str | None) -> None:
    """armer 白名单检查(批 2 log-only · 切换日 hard)· hard 模式外加 sentinel_fallback 限型"""
    if armed_by in _V3_ARMER_WHITELIST:
        if (
            _V3_ARMER_ENFORCE == "hard"
            and armed_by == "sentinel_fallback"
            and trigger_type != "below"
        ):
            raise ValueError(
                "sentinel_fallback 仅限 below 止损型触发器(R1 矛盾 #9 裁定 · 断流日只保护不进攻)"
            )
        return
    msg = (
        f"[armer 白名单] armed_by={armed_by!r} 不在 v4 白名单 {sorted(_V3_ARMER_WHITELIST)}"
        f"(定时任务传自己的 task_id,按归一表 {sorted(_ARMER_TASK_ALIASES)} 映射到身份 · DEC-172;"
        "对话面〔作战台 / 投研对话〕**不传 task_id**,按 source 归 user_adhoc —— 别把归一表里的名字当 task_id 传,"
        "闸门 10 会拒〔#857〕;白名单外身份请走研究会/预案通道武装)"
    )
    if _V3_ARMER_ENFORCE == "hard":
        # ⚠️ DEC-173(2026-08-08)· 硬拒必须留 CRITICAL 一条:
        # 硬拒 = 「某个配置好的武装方被锁在门外」,这**永远是配置错**,不是正常业务分支。
        # 而 raise 出去的 ValueError 会被上游的单股失败隔离(funnel_jobs r1_leader)吞成
        # WARNING —— r1_leader 因此静默零武装 5 个交易日无人察觉。CRITICAL 进日志告警面,
        # 按 armer 去重(每进程每身份一条),不制造 35 条/天的噪声。
        if armed_by not in _REJECTED_ARMERS_SEEN:
            _REJECTED_ARMERS_SEEN.add(armed_by)
            logger.critical(
                f"{msg} · ⚠️ 该身份本进程首次被硬拒 —— 若它是现役武装方(本地 job / 在跑的 "
                "LLM 任务),说明白名单漏登记,其触发器**全部没有落台账**,请立即核"
            )
        raise ValueError(msg)
    logger.warning(msg)


LIVE_OR_PENDING_SQL = "status IN ('armed', 'pending_arm')"


def mc_trigger_price_sync_sql(param: str) -> str:
    """改 `value` 时同步 `mechanical_checks.all[]` 里**同方向的触发线**的 SQL 表达式 · 全仓唯一写法.

    ⭐ ISSUE-0820H(2026-08-20):一条腿身上有两个价 —— `value`(台账 / 卡面)与 `mechanical_checks.all[]`
    里 `metric='price'` 的条件(机器核对)。只改 `value` ⇒ 机器实际盯的是另一个价(实证 #1389 账面 N /
    机器 11.86 · #1365 账面 192 / 机器 190)。🔴 2026-09-18 复发:盘中复核两槽的 `tighten` 与 `shift_anchor`
    两条改价路径各自手写 UPDATE、都没同步 ⇒ XXXXXX #1603 棘轮收紧到 N 而机器仍按 ≤N 核(`issue_verify`
    09-17 18:10 已报「疑似回归」)。⇒ 三条写路共用本函数。

    只同步**与触发方向同向**的价格条件(above ↔ `>=`/`>` · below ↔ `<=`/`<`):同一条腿上反向的价格条件是
    **另一件事**(突破腿的追高上限 `<= 189` · 实证 002281 #2313),改价时跟着一起改 = 把上限抹成触发价。
    `all` 缺失 / 不是数组 / 空数组 ⇒ 原样返回(`jsonb_agg` 对空集返 NULL,不判会把整格抹成 NULL)。

    用法:`SET value = %(v)s, mechanical_checks = <本表达式>`,`param` = 新触发价的具名参数名;UPDATE 的
    目标行须有 `mechanical_checks` 与 `trigger_type` 两列(本表)。
    """
    return (
        "CASE WHEN jsonb_typeof(mechanical_checks->'all') = 'array' "
        "AND jsonb_array_length(mechanical_checks->'all') > 0 THEN "
        "jsonb_set(mechanical_checks, '{all}', ("
        "  SELECT jsonb_agg(CASE WHEN c->>'metric' = 'price' AND c->>'op' = ANY("
        "    CASE trigger_type WHEN 'above' THEN ARRAY['>=','>'] "
        "                      WHEN 'below' THEN ARRAY['<=','<'] ELSE ARRAY[]::text[] END) "
        f"    THEN jsonb_set(c, '{{value}}', to_jsonb(%({param})s::numeric)) ELSE c END ORDER BY ord) "
        "  FROM jsonb_array_elements(mechanical_checks->'all') WITH ORDINALITY AS t(c, ord))) "
        "ELSE mechanical_checks END"
    )


#: 庭对一条腿的三选一裁决分类(AUDIT-2026-08-31 A-16 · migration 0200)· **本表的单一真相**
#: 写口 `manage_trigger(operation='court_ruling', ruling_kind=…)` 与判据
#: `pending_rulings.LEDGER_CHECKS['court_rearm_unfilled']` 都读它;
#: migration 0200 的 CHECK 约束按惯例保留自己的字面量(迁移必须是冻结快照),
#: 两处一致性由 `test_court_ruling_kind_enum_matches_migration` 钉住。
#: ⚠️ 加值要同步改 CHECK 约束(新写一个 migration),否则新值写库时被 DB 拒。
COURT_RULING_KINDS: tuple[str, ...] = ("rearm_same", "rearm_changed", "dispose", "hold_as_is")
#: 期望「裁完之后应该出现一条活腿」的那两个 —— 只有它们进 `court_rearm_unfilled` 队列
COURT_RULING_KINDS_EXPECTING_LEG: tuple[str, ...] = ("rearm_same", "rearm_changed")


def _strip_dead_metric_conds(
    code: str, valid_window: str | None, mc: dict[str, Any] | None
) -> dict[str, Any] | None:
    """剥掉「挂了也永远不会触发」的条件 + 原文留痕(批2 B-1/B-3 · 判据 = lint_tail_metrics 单一真相).

    ⚠️ 不是拒收(DEC-161 B2 降级不崩事务)· 也不是静默丢弃:
    原文进 `dead_metric_stripped`,问题串进 `dead_metric_notes` —— 体检⑨ 与卡面都读得到。
    静默丢弃比留着坏条件更坏:留着至少体检扫得出,丢了就谁都不知道曾经有过。
    """
    from src.fetch.plan_triggers import lint_tail_metrics

    if not isinstance(mc, dict) or "all" not in mc:
        return mc
    leg_kind = "auction" if str(valid_window or "") == "t+1_auction" else None
    problems = lint_tail_metrics(mc, leg_kind)
    if not problems:
        return mc
    out = dict(mc)
    out["dead_metric_stripped"] = out.pop("all")
    out["dead_metric_notes"] = problems
    logger.warning(f"trigger_ledger · {code} 机械条件剥离(永不触发)· {problems}")
    return out


# rule:holding.protection_rolls_daily
def _lot_rounded_shares(code: str, mc: dict[str, Any] | None) -> dict[str, Any] | None:
    """`mechanical_checks.exit_structure.shares` 非整手 ⇒ 按板别向下取整并记 `shares_lot`(纯函数 · 整手 / 没写股数 ⇒ 原样)."""
    from src.core.position_format import lot_round_shares

    es = (mc or {}).get("exit_structure") if isinstance(mc, dict) else None
    if not isinstance(es, dict) or es.get("shares") in (None, ""):
        return mc
    q, why = lot_round_shares(code, es.get("shares"))
    if why is None:
        return mc
    if q <= 0:
        # 🔴 派工单 CFIX 第 7 条:写了股数而取整后是 0(不足一手 / 读不出)⇒ 写口拒收 —— 落成 0 = 读方当「没写股数」
        #    ⇒ 止损角色的腿没裁机器全清(把「卖 50 股」变成清仓)
        raise ValueError(
            f"腿上写的卖出股数不足一手 / 读不出 · {code} `exit_structure.shares`={es.get('shares')!r}:{why}"
            "(落成 0 会被当成「没写股数」⇒ 止损腿没裁时机器全清)—— 改成整手股数,或不写股数改写比例 `split_pct`"
        )
    return {
        **(mc or {}),
        "exit_structure": {
            **es,
            "shares": q,
            "shares_lot": {"from": es.get("shares"), "to": q, "note": why},
        },
    }


# rule:desk.stop_one_effective
def _arm_one(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    trigger_type: str,
    value: float | None,
    confirm: str | None,
    expiry: str | None,
    action_on_fire: str | None,
    armed_by: str,
    armed_at: str | None = None,
    source_decision_id: str | None = None,
    tier: str = "advisory",
    suggested_position_pct: float | None = None,
    stop_price: float | None = None,
    valid_window: str | None = None,
    mechanical_checks: dict[str, Any] | None = None,
    track: str | None = None,
    leg: str | None = None,
    plan_governed: bool = False,
    realize_basis: str | None = None,
    cap_exempt: bool = False,  # 🪦 DEC-287(2026-10-14)上限退役后无效 · 留形参给 close_trigger 复位路径签名兼容
    effective_from: str | date | None = None,
) -> int:
    """单触发器幂等 upsert(合并键 code+armed_by+trigger_type+arm_side+leg WHERE status='armed')· 返 trigger_id.

    🔴 **`leg` 必须在 INSERT 时就带上(2026-08-18 · ISSUE-0817K · migration 0156)**:
    它是幂等键的第 5 维。原先 `leg` 由调用方在 `_arm_one` 返回**之后**用一条 UPDATE 补写,
    ⇒ INSERT 那一刻 `leg` 恒为 NULL、`COALESCE(leg,'')` 恒为 `''`
    ⇒ **同一张预案的两条腿在插入时仍然撞同一把钥匙**,第二条会 DO UPDATE 掉第一条。
    换句话说:只改索引不改这里,修复看起来做完了而**行为一个字没变** —— 而且不报错。

    同键已有 armed 行 → 原行原地更新(价/确认/到期刷新 · trigger_id 不变 · fired 历史不动)。
    event 型非数字 value 由调用方并入 confirm(本层 value 只收数字 · 表列 NUMERIC)。
    ⚠️ 2026-07-05 统一修改批:重武装 armed_at 保留首武装时点(原 EXCLUDED 刷新使
    DEC-144 P3-9 时间衰减提醒[armed ≥7 天未触发复核]对每日重建行永不生效)。
    ⚠️ DEC-161 B1(2026-07-11):加执行包 6 列(tier/仓位%/止损/有效窗/机械核对项/轨道)·
    重武装同 EXCLUDED 刷新(executable 每次武装写足新执行包 · advisory 默认全 NULL)。
    ⚠️ DEC-212 §1.4(2026-09-03 · PLAN 3.5 / 3.9):**买腿**落 `ignition_date` /
    `ignition_ref_price` 两列 + `mechanical_checks.ignition` 留痕;`above` 买腿再过一道
    机械资格(降腿只剩跌势两条:价 ≤ MA20 · pre5 < 下限〔全市场首板 p10 · 按板幅分组〕;pre5 超上限与距点火 >10 只印 · DEC-298 R-1),不合格 ⇒ 降 advisory +
    `mechanical_checks.breakout_quality`(判据单一真相 `src.db.ignition`)。
    ⚠️ DEC-234 C1(2026-09-19):`realize_basis='theme_ignition'` 的腿上限 2.5 板 · MA20 只印;basis 由调用方传或按
    `source_decision_id` 从 `decisions` 查(三条写路同判)。
    """
    if trigger_type not in _VALID_TYPES:
        raise ValueError(f"trigger_type must be in {_VALID_TYPES} · got {trigger_type!r}")
    if not armed_by:
        raise ValueError("armed_by 必填(台账治 armed_by unknown 13 · 不允许匿名武装)")
    # 🔴 派工单 CFIX 第 1 条:新挂的腿(复位 · 补腿 · 换单带入 · 重武装都汇到这里)一律不收带进来的 `hold_15m` 计时状态 ——
    #   计时只属于那一条 armed 腿自己的那一段跌破(15:25 复位整包抄 `mechanical_checks` ⇒ 次日一拍就按昨天的时点到价)
    if isinstance(mechanical_checks, dict) and STRUCT_HOLD_KEY in mechanical_checks:
        mechanical_checks = {k: v for k, v in mechanical_checks.items() if k != STRUCT_HOLD_KEY}
    # ⚠️ DEC-172(2026-08-04)· 任务名 → 武装身份归一(ISSUE-05:'daily_council' /
    #   'user_dialogue' 这类**任务名**被当 armer 传进来,一律先归一再过闸;
    #   归一表之外的仍然拒 —— 收口语义不变,只是不再因为称呼不同而误杀合法武装方)
    armed_by = normalize_armer(armed_by)
    # DEC-171 批 2 · v4 armer 白名单(log-only · 切换日转 hard)
    _check_armer_whitelist(armed_by, trigger_type, action_on_fire)
    # ⚠️ DEC-162 P2-7(2026-07-12)· 执行包枚举非法 → 降级 advisory 不 raise(与 B2 缺字段降级对称):
    #   trigger_type/armed_by 是结构性必填(fail-fast 合理)· 但 tier/track/valid_window 来自 LLM 武装,
    #   一个拼写 typo 若 raise 会回滚 record_decision 整事务丢决策(正是 B2 要避免的)→ 降级到 advisory
    #   (丢的只是 executable 身份 + 该 optional 字段 · 触发+决策保住)· 闸门 15b 未前置校验这三字段。
    if tier not in ("executable", "advisory"):
        logger.warning(
            f"trigger_ledger · {code} 非法 tier {tier!r} → 降级 advisory(B2 降级不崩事务 · "
            f"armed_by={armed_by})"
        )
        tier, track, valid_window = "advisory", None, None
    if track is not None and track not in ("core", "swing", "t1"):
        logger.warning(
            f"trigger_ledger · {code} 非法 track {track!r} → 执行包不完整 · 降级 advisory(B2)"
        )
        tier, track = "advisory", None
    # DEC-171 批 2 · +t+1_tail(尾盘扳机独占窗 · 0109 已同步 DB CHECK)
    # DEC-257 ② · +session_reprice(回踩腿每日按前收 −3% 重定价 · 回踩腿已随 DEC-338 退役、窗口值留在闭集里对齐 DB CHECK · 0277 同步 DB CHECK · 闭集单一真相 `VALID_WINDOWS`)
    if valid_window is not None and valid_window not in VALID_WINDOWS:
        logger.warning(
            f"trigger_ledger · {code} 非法 valid_window {valid_window!r} → 降级 advisory(B2)"
        )
        tier, valid_window = "advisory", None
    arm_side = arm_side_of(action_on_fire)
    # 🪦 DEC-338(W5n 第 7 组)· 可执行买入腿已退役:拒收并指路(**不降级**:降成 advisory 会让写入方以为执行档挂上了)。
    #    W5n 回修 R1:买卖方向只经一个判法 —— 三个扫描器共用的 `judge_leg_side`(腿型 / 写方压过文案 · 空文案 = 判不出);
    #    另加腿型硬判:`BUY_LEG_KINDS` 里的入场腿不看文案一律当买(文案带「止损」也不放)。
    #    判成 sell ⇒ 放行;buy / 买入腿型 ⇒ 退役指路;unknown ⇒ 「写 action_on_fire='sell'」指路。advisory 一律不受影响。
    if tier == "executable":
        _side = judge_leg_side(
            {
                "tier": tier,
                "leg": leg,
                "armed_by": armed_by,
                "arm_side": arm_side,
                "action_on_fire": action_on_fire,
            }
        )
        if str(leg or "") in BUY_LEG_KINDS or _side.side == "buy":
            logger.warning(
                f"trigger_ledger · {code} 可执行买入腿拒收(DEC-338)· armed_by={armed_by} leg={leg} · {trigger_type}"
                f" · 判据 {_side.basis}"
            )
            raise ValueError(
                f"{EXECUTABLE_BUY_LEG_RETIRED_MSG}(收到 {code} leg={leg} · armed_by={armed_by})"
            )
        if _side.side != "sell":
            logger.warning(
                f"trigger_ledger · {code} 可执行腿判不出买卖方向 ⇒ 拒收 · armed_by={armed_by} leg={leg} · {trigger_type}"
            )
            raise ValueError(
                f"{EXECUTABLE_LEG_SIDE_UNKNOWN_MSG}(收到 {code} leg={leg} · armed_by={armed_by})"
            )
    # 🔴 `#625`(2026-09-16)· **价格腿的触发价与触发方向同源**(判据与理由见 `trigger_lint.derive_price_line_value`)
    #   09-14 603267 #2141/#2142:方向从 `mechanical_checks` 的算子推出、价却只读顶层 `trigger_price`
    #   ⇒ 「有方向没有价」的 executable 腿,`_trigger_matches` 对 `value is None` 恒 False,50 分钟零响应。
    #   三条写路(record_trade_plan / arm_from_jsonb / shift_anchor)在此汇合 ⇒ 补在这里,另两条入口自动同判。
    #   取到 ⇒ 用它并留痕 `value_derived_from`;取不到 ⇒ 硬拒(价格腿没有价 = 永不 fire,降级救不了它)。
    if trigger_type in ("above", "below") and value is None:
        _derived, _why = derive_price_line_value(trigger_type, mechanical_checks)
        if _derived is None:
            msg = (
                f"价格腿缺触发价拒收(#625)· {code} {trigger_type} side={arm_side} armed_by={armed_by}:"
                f"腿顶层没有 `trigger_price`/`value`,且{_why} —— 这条腿永远不会 fire"
                "(09-14 603267 #2141 就是这样 50 分钟零响应)。请给 `trigger_price`,"
                "或在 `mechanical_checks.all` 里恰写一条同向 `price` 条款(机器从它取触发价)。"
            )
            logger.critical(msg)
            raise ValueError(msg)
        value = float(_derived)
        mechanical_checks = {**(mechanical_checks or {}), "value_derived_from": _why}
        logger.warning(
            f"trigger_ledger · {code} {trigger_type} 腿顶层缺触发价 ⇒ 取自 {_why}(#625 同源取值)"
        )
    if problems := lint_trigger_conditions(
        trigger_type=trigger_type,
        value=value,
        arm_side=arm_side,
        mechanical_checks=mechanical_checks,
    ):
        msg = (
            f"触发器条件 lint 拒收(DEC-173 A2)· {code} {trigger_type} {value} "
            f"side={arm_side} armed_by={armed_by}:\n- " + "\n- ".join(problems)
        )
        # 硬拒必须留 CRITICAL 一条(同 armer 白名单硬拒的先例):被拒 = 有人正在写永不成交单,
        # 那永远值得看见;上游单股失败隔离会把 ValueError 吞成 WARNING。
        logger.critical(msg)
        raise ValueError(msg)
    # 🔴 2026-10-04 全链演练修复项 1 · 腿型 ↔ 方向矛盾硬拒(三条写路在此汇合 · 判据单一真相 trigger_lint)
    #    #2694 突破腿落成 below(开盘即买)· #2697 甜点腿落成 above(追高)—— 写反的腿降级救不了。
    if why := leg_type_conflict(leg, trigger_type):
        msg = f"触发器腿型 lint 拒收 · {code} leg={leg} side={arm_side} armed_by={armed_by}:{why}"
        logger.critical(msg)
        raise ValueError(msg)
    # ⚠️ 批2 B-3(2026-08-09)· metric lint 收成 **trigger_ledger 写入的咽喉**:
    #   三条写路(record_trade_plan / arm_from_jsonb / shift_anchor)在此汇合,判据只此一份。
    #   原先只有 `record_trade_plan` 那条路挂了校验,另两条**照样写得进坏 metric**
    #   —— 同一条规矩挂在其中一个入口上 = 另外两个入口是敞的(全批在治的病)。
    #   与上面的条件方向 lint 顺序**不可换**:方向 lint 先跑(它要看完整条件集),
    #   本段后跑(剥离后条件变少,方向 lint 会漏判)。
    #   降级不硬拒(批2 B-1 · DEC-161 B2「降级不崩事务」):假护栏不落库,价格线腿照常武装。
    mechanical_checks = _strip_dead_metric_conds(code, valid_window, mechanical_checks)
    # 🔴 派工单 C 组 C4.3(台账 #1307 / #1333):腿上写死的卖出股数(`exit_structure.shares`)武装时按板别最小申报单位
    #    **向下**取整(主板 / 创业板 100 股整数倍 · 科创板 / 北交所 1 股递增)并留痕 `shares_lot` —— 非整手股数到了也卖不成
    #    (取整只经 `position_format.lot_round_shares` 一个函数 · 卡面量行与代卖同一套)
    mechanical_checks = _lot_rounded_shares(code, mechanical_checks)
    if tier == "executable":
        # 🔴 ISSUE-42 治本第二段(2026-08-19)· 可推导字段先补默认,不再一缺就降级:
        #   #1343/44/45 三条做T买腿只缺 valid_window 就被降成 advisory(照做卡变信息卡)。
        #   valid_window 缺 → 默认 'today'(有效期默认当日);mechanical_checks 缺/空 → {}
        #   (无附加旋钮 · fire 判定 _evaluate_mechanical_checks 本就 `mc or {}` 语义等价)。
        #   补齐动作留痕进 mechanical_checks.exec_defaults(元信息键 · 求值面只读旋钮键与
        #   'all',不受影响)—— 生产方能看见自己漏写了什么。
        exec_defaults: list[str] = []
        if valid_window is None:
            valid_window = _EXEC_DEFAULT_VALID_WINDOW
            exec_defaults.append("valid_window=today")
        if not mechanical_checks:
            mechanical_checks = {}  # 无附加机械旋钮(价格条件本身仍机械核对)
            exec_defaults.append("mechanical_checks={}")
        # 🔴 DEC-198 / pending#230(2026-08-21 · PLAN §3.5)· B4 四硬门三分处置:
        #   ① track / source_decision_id = 纯血缘字段(主路 record_trade_plan 本就传)——缺失
        #     只发生在直挂路(arm_from_jsonb 等),从该 code 同向最近活预案回查补默认(血缘
        #     编不错 · 查不到才降级),留痕 exec_defaults(ISSUE-42 同款范式);
        #   ② suggested_position_pct **卖出侧豁免**:保护/减仓腿的量 = plan.target_position_pct
        #     与持仓现值在 fire 时即时推,arm 时不可知(#1379 三次降级的真因)· 买入侧保持硬门;
        #   ③ stop_price **保持硬门**:几何闸时代它是 RR 的分母,没有止损价的执行卡连资格
        #     都算不出,降级 advisory 是正确行为。
        if track is None or source_decision_id is None:
            _lineage = _lookup_plan_lineage(conn, code, arm_side)
            if _lineage:
                if track is None and _lineage.get("track"):
                    track = str(_lineage["track"])
                    exec_defaults.append(f"track={track}(血缘回查活预案)")
                if source_decision_id is None and _lineage.get("source_decision_id"):
                    source_decision_id = str(_lineage["source_decision_id"])
                    exec_defaults.append("source_decision_id=血缘回查活预案")
        _sell_pct_waived = arm_side == "sell" and suggested_position_pct is None
        if _sell_pct_waived:
            exec_defaults.append("suggested_position_pct=卖侧豁免(量按预案目标权重 fire 时即时推)")
        if exec_defaults:
            mechanical_checks = dict(mechanical_checks)
            mechanical_checks["exec_defaults"] = exec_defaults
            logger.info(
                f"trigger_ledger · {code} executable 可推导字段补默认 {exec_defaults}"
                f"(armed_by={armed_by} · ISSUE-42:不再因可推导字段缺失丢执行卡)"
            )
        missing = _executable_missing_fields(
            suggested_position_pct,
            stop_price,
            valid_window,
            mechanical_checks,
            track,
            source_decision_id,
        )
        if _sell_pct_waived:  # #230 卖侧豁免(纯函数保持四字段判定 · 豁免在调用层)
            missing = [m for m in missing if m != "suggested_position_pct"]
        if missing:
            logger.warning(
                f"trigger_ledger · {code} executable 降级 advisory · 降级原因=缺 {missing} "
                f"(armed_by={armed_by} · B2 最安全语义:不丢触发不崩 record_decision 事务)"
            )
            tier = "advisory"
            # 🔴 ISSUE-42 治本第二段(2026-08-19)· 降级原因上卡面:按 DEC-164 #3 审计尾契约
            #   (「降级/改价等机器事件以 [YYYY-MM-DD ...] 方括号段追加进 confirm」)——
            #   confirm 是镜像/执行卡/台账读方都渲染的人类可读列,降级不再只活在日志里。
            _tail = f"[{today_cn().isoformat()} executable→advisory 降级原因=缺{','.join(missing)}]"
            if _tail not in (confirm or ""):
                confirm = (" · ".join(x for x in (confirm, _tail) if x))[:2000]
            # 🔴 ISSUE-42 治本(2026-08-16)· **把降级理由落进行里,不只打日志**。
            #   ISSUE-42 登记为「买入侧 `pullback_entry` 恒写 advisory ⇒ 待裁:代码缺口 vs 设计意图」。
            #   真核 4 条做T 买入腿后答案是**都不是**:#1353 缺 `suggested_position_pct`+`stop_price`,
            #   #1343/44/45 缺 `valid_window` —— **每次恰好缺一两个字段,降级机制如实降了级**,
            #   而那条 WARNING **没有任何读方** ⇒ 表现成「恒 advisory 的神秘默认值」。
            #   ⇒ 缺的不是判据,是**这条信息到不了任何人眼前**。落进 mechanical_checks 后:
            #   台账/日报可 SQL 查、生产方下次能看见自己缺了什么,「待裁」也就不用裁了。
            #   ⚠️ 只加键不动既有键:mechanical_checks 是机械核对的载体,降级理由是它的元信息。
            mechanical_checks = dict(mechanical_checks or {})
            mechanical_checks["tier_downgrade"] = {
                "from": "executable",
                "to": "advisory",
                "missing": list(missing),
                "armed_by": armed_by,
            }
        # 🪦 原第二道降级分支「executable 买腿上限 12 已满 ⇒ 降 advisory + 推卡」于 2026-10-14 随 `EXECUTABLE_ARMED_CAP` 退役
        #    (DEC-287 · 见模块顶部墓碑)· `cap_exempt` 形参保留只为签名兼容(`close_trigger` 日终复位仍传 True · 现已无效)
    # ── 🔴 DEC-212 §1.4 / PLAN 3.5 + 3.9 · 点火两列 + above 买腿机械资格 ──────────
    #   载体唯一:三条写路(record_trade_plan / arm_from_jsonb / shift_anchor)在 `_arm_one`
    #   汇合 ⇒ 判据挂在这里,另两条入口自动同判(与上方 metric lint「咽喉一处修」同款)。
    #   ① 两列只对**买腿**落:它们答的是「这条腿从哪次点火起」(距点火天数与离点火位 = 庭必答读数 · DEC-298),
    #      卖腿问的是别的问题,给它填两列只是噪声。
    #   ② above 买腿资格判读落 `mechanical_checks.breakout_quality`(卡面印原因)· 🪦 「不合格 ⇒ executable 降 advisory」
    #      DEC-338 起退场(可执行买入腿入口拒收)· 判据与取向见 `ignition.breakout_qualification`。
    #   ③ 读失败绝不拖垮武装事务:savepoint 隔离 + 兜底放行(闸坏不阻塞主链 · 批2 C-3 范式)。
    ignition_date: str | None = None
    ignition_ref_price: float | None = None
    if arm_side == "buy":
        try:
            from src.db.ignition import entry_context

            with conn.transaction():
                _ctx = entry_context(conn, code, today_cn())
        except Exception as e:  # noqa: BLE001 · 点火读失败 = 少两列留痕,不改武装结果
            logger.warning(
                f"trigger_ledger · {code} 点火读取失败(两列留空 · 资格不判 · 不阻塞武装)· "
                f"{type(e).__name__}: {e!s:.120}"
            )
            _ctx = None
        if _ctx is not None:
            ignition_date = (
                _ctx.ignition_date.isoformat() if _ctx.ignition_date is not None else None
            )
            ignition_ref_price = _ctx.ignition_ref_price
            mechanical_checks = dict(mechanical_checks or {})
            mechanical_checks["ignition"] = _ctx.ledger_payload()
            if trigger_type == "above":
                # DEC-234 C1 · theme_ignition 腿的放宽要知道母决策的 realize_basis;调用方没传就按 source_decision_id 查
                _rb = realize_basis
                if _rb is None and source_decision_id:
                    try:
                        with conn.transaction():
                            _rbr = conn.execute(
                                "SELECT realize_basis FROM decisions WHERE decision_id = %s",
                                (source_decision_id,),
                            ).fetchone()
                        if _rbr is not None:
                            _rb = _rbr.get("realize_basis") if isinstance(_rbr, dict) else _rbr[0]
                    except Exception as e:  # noqa: BLE001 · 查不到按常规 basis 判(不放宽 · 不阻塞)
                        logger.warning(
                            f"trigger_ledger · {code} realize_basis 读取失败(D2 按常规判)· {type(e).__name__}: {e!s:.100}"
                        )
                _bq_verdict, _bq_why = _ctx.breakout(realize_basis=_rb)
                mechanical_checks["breakout_quality"] = {
                    "verdict": _bq_verdict,
                    "reasons": _bq_why,
                    "realize_basis": _rb,
                    "limit_pct": _ctx.limit_pct,
                    # 判据三个入参一并落库:周会读突破资格桶的趋势时不必回头重算行情
                    "close": _ctx.close_qfq,
                    "ma20": None if _ctx.ma20 is None else round(_ctx.ma20, 4),
                    "pre5_pct": None if _ctx.pre5_pct is None else round(_ctx.pre5_pct, 2),
                    "dist_ignition_td": _ctx.dist_ignition_td,
                }
                # DEC-289 P6:母决策按推翻协议推翻了 breakout_quality ⇒ 留痕(观察腿照旧带这一格 · 卡面 / 读口照读)
                if _bq_verdict == "unqualified" and source_decision_id:
                    from src.db.override_read import decision_override_of

                    if "breakout_quality" in decision_override_of(conn, source_decision_id):
                        mechanical_checks["breakout_quality"]["override"] = True
                # 🪦 「资格不合格 ⇒ executable 降 advisory」(DEC-212 §1.4 / PLAN 3.9)DEC-338 起退场(W5n 第 7 组):
                #    可执行买入腿(已随 DEC-338 退役)在本函数入口已拒收,降档永远走不到;资格判读照写进 `mechanical_checks.breakout_quality`。
    # 🔴 DEC-211 §1.2 / PLAN 2.7 · 寿命合一:**挂在预案下的腿由 plan 的寿命管**,
    #   `expiry` 进来时已经 = `plan.expiry`(`record_trade_plan_impl` 传的就是它),这里不许再截。
    #   截了的后果是腿恒短于单 ⇒ 单还 armed 而腿已过期 = 假的可执行性(`dead_leg_live_plan`)。
    #   无主 executable 腿(endgame t1 self-arm 直入腿)仍受 5 交易日上限,它没有别的时钟兜底。
    if tier == "executable" and not plan_governed:
        expiry = _cap_executable_expiry(expiry, armed_at, conn)  # B2 · 无主腿 5 交易日上限
    action_on_fire = _advisory_action_or_default(action_on_fire, tier)
    if value is not None and tier == "advisory" and not plan_governed:
        with conn.cursor(row_factory=dict_row) as dcur:
            dcur.execute(
                """
                SELECT trigger_id, armed_by, confirm FROM trigger_ledger
                WHERE code = %s AND trigger_type = %s AND status = 'armed'
                  AND armed_by <> %s AND value = %s AND arm_side = %s
                ORDER BY trigger_id ASC LIMIT 1
                """,
                (code, trigger_type, armed_by, value, arm_side),
            )
            dup = dcur.fetchone()
        if dup is not None:
            # 带上并进来时的价(2026-09-28):所有者之后改价(同幂等键 upsert 不含价)时,标注仍说得清「对方要的是哪个价」
            note = f"co-armed:{armed_by}@{value:g}"
            confirm_old = str(dup.get("confirm") or "")
            if note not in confirm_old:
                new_confirm = " · ".join(x for x in (confirm_old, note) if x)
                conn.execute(
                    "UPDATE trigger_ledger SET confirm = %s WHERE trigger_id = %s",
                    (new_confirm[:2000], dup["trigger_id"]),
                )
            logger.info(
                f"trigger_ledger · {code} {trigger_type}@{value} 已由 {dup['armed_by']} 武装"
                f"(#{dup['trigger_id']})· {armed_by} 去重合并不建新行(A22-P3-2)"
            )
            return int(dup["trigger_id"])
    # 2026-07-19 P0-1 · cursor 级 dict_row(原 :372 = advisory 路径炸点 · 幂等键/ON CONFLICT 不动)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
        INSERT INTO trigger_ledger
            (code, trigger_type, value, confirm, expiry, action_on_fire,
             armed_by, armed_at, status, source_decision_id, arm_side,
             tier, suggested_position_pct, stop_price, valid_window, mechanical_checks, track,
             leg, ignition_date, ignition_ref_price, effective_from)
        VALUES (%(code)s, %(ttype)s, %(value)s, %(confirm)s, %(expiry)s::date,
                %(aof)s, %(armed_by)s, COALESCE(%(armed_at)s::timestamptz, now()),
                'armed', %(sdid)s, %(side)s,
                %(tier)s, %(spp)s, %(stop)s, %(vw)s, %(mc)s::jsonb, %(track)s,
                %(leg)s, %(ig_date)s::date, %(ig_ref)s, %(eff)s::date)
        ON CONFLICT (code, armed_by, trigger_type, arm_side, COALESCE(leg, '')) WHERE status = 'armed'
        DO UPDATE SET
            value = EXCLUDED.value,
            -- 🔴 2026-09-28 · 保住 A22-P3-2 的「co-armed:<他方>」标注:他方同价腿并进本行时在 confirm 尾部留的痕,
            --    原先被所有者每晚重挂的 `confirm = EXCLUDED.confirm` 抹掉 ⇒「审计可溯」只活到下一次重挂
            --    (600096 #1678:09-09 庭的观察腿并进来,之后痕迹全无,只能靠转录反推)。新 confirm 自带标注时不重复拼。
            confirm = CASE
                WHEN trigger_ledger.confirm LIKE '%%co-armed:%%'
                     AND COALESCE(EXCLUDED.confirm, '') NOT LIKE '%%co-armed:%%'
                THEN left(concat_ws(' · ', EXCLUDED.confirm,
                                    substring(trigger_ledger.confirm FROM 'co-armed:.*$')), 2000)
                ELSE EXCLUDED.confirm
            END,
            expiry = EXCLUDED.expiry,
            action_on_fire = EXCLUDED.action_on_fire,
            armed_at = trigger_ledger.armed_at,
            source_decision_id = COALESCE(EXCLUDED.source_decision_id,
                                          trigger_ledger.source_decision_id),
            tier = EXCLUDED.tier,
            suggested_position_pct = EXCLUDED.suggested_position_pct,
            stop_price = EXCLUDED.stop_price,
            valid_window = EXCLUDED.valid_window,
            mechanical_checks = EXCLUDED.mechanical_checks,
            track = EXCLUDED.track,
            -- 🔴 DEC-212 §1.4:重武装 = 重新机械判读一次,**EXCLUDED 直接覆盖不 COALESCE**。
            --    COALESCE 会把一个已滑出 60 日窗的旧点火日永久留在行里 ⇒ 同一列里出现两种
            --    坐标(「本次读到的」与「某次读到过的」),而下游 `距点火 ≤10` 分不出是哪种。
            --    列语义写死为「本次武装时 60 日窗内最近一次点火」,读不到就是 NULL(如实)。
            ignition_date = EXCLUDED.ignition_date,
            ignition_ref_price = EXCLUDED.ignition_ref_price,
            -- 派工单 C 组 C1(0346):生效日只由写方明给(成交钩子 = 次一交易日)· 重武装没给 ⇒ 保留原值(不把未生效的腿改成即刻生效)
            effective_from = COALESCE(EXCLUDED.effective_from, trigger_ledger.effective_from)
        RETURNING trigger_id
        """,
            {
                "code": code,
                "ttype": trigger_type,
                "value": value,
                "confirm": confirm,
                "expiry": expiry,
                "aof": action_on_fire,
                "armed_by": armed_by,
                "armed_at": armed_at,
                "sdid": source_decision_id,
                "side": arm_side,
                "tier": tier,
                "spp": suggested_position_pct,
                "stop": stop_price,
                "vw": valid_window,
                "mc": (
                    json.dumps(mechanical_checks, ensure_ascii=False) if mechanical_checks else None
                ),
                "track": track,
                "leg": leg,
                # DEC-212 §1.4 · 点火时点 + 位置(买腿才有值 · 卖腿恒 None)
                "ig_date": ignition_date,
                "ig_ref": ignition_ref_price,
                "eff": (
                    effective_from.isoformat()
                    if isinstance(effective_from, date)
                    else (str(effective_from)[:10] if effective_from else None)
                ),
            },
        )
        row = cur.fetchone()
    assert row is not None  # INSERT ... RETURNING 恒返一行(ON CONFLICT DO UPDATE 亦然)
    return int(row["trigger_id"])


def arm_from_jsonb(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    triggers: list[dict[str, Any]],
    default_armed_by: str,
    source_decision_id: str | None = None,
) -> list[int]:
    """LLM JSONB 风格触发器数组 → 台账逐条 upsert + 镜像同步 · 返 trigger_id 列表.

    record_decision 武装路径(evening/lhb/narrative 等)与 r1_leader 共用。
    event 型文字 value → value=None + 'event:<文字>' 前置进 confirm(表列 NUMERIC 契约)。
    """
    ids: list[int] = []
    for trig in triggers or []:
        if not isinstance(trig, dict):
            continue
        raw_value = trig.get("value")
        value = _num(raw_value)
        confirm = trig.get("confirm")
        if raw_value is not None and value is None:
            confirm = " · ".join(x for x in (f"event:{raw_value}", confirm) if x)
        mc = trig.get("mechanical_checks")
        ids.append(
            _arm_one(
                conn,
                code=code,
                trigger_type=str(trig.get("type") or trig.get("trigger_type") or "event"),
                value=value,
                confirm=confirm,
                expiry=(str(trig.get("expiry"))[:10] if trig.get("expiry") else None),
                action_on_fire=trig.get("action_on_fire"),
                armed_by=str(trig.get("armed_by") or default_armed_by),
                armed_at=_iso(trig.get("armed_at")),
                # 2026-10-09(矩阵 · 回踩提醒腿血缘):项内带了 source_decision_id 的优先(06:40 `unknown_pullback_watch`
                #   每条腿指向各自的庭裁决行,原来被函数参数的 None 盖掉 ⇒ 卡面「段位 / 兑现依据 / decision_id」读不回去)
                source_decision_id=(trig.get("source_decision_id") or source_decision_id),
                # DEC-161 B1 · 执行包字段透传(缺省 advisory + NULL · executable 由武装方写足)
                tier=str(trig.get("tier") or "advisory"),
                suggested_position_pct=_num(trig.get("suggested_position_pct")),
                stop_price=_num(trig.get("stop_price")),
                valid_window=(str(trig["valid_window"]) if trig.get("valid_window") else None),
                mechanical_checks=(mc if isinstance(mc, dict) else None),
                track=(str(trig["track"]) if trig.get("track") else None),
                # 🔴 pending_work #326(2026-09-03 总控裁定 · migration 0210)· **幂等键第 5 维透传**。
                #   `_arm_one` 早有 `leg` 形参、`ON CONFLICT` 也是 `COALESCE(leg,'')`,唯独这一格
                #   没接上 ⇒ 走本函数武装的腿 `leg` 恒 NULL,同 (code, armed_by, type, side)
                #   的第二条**原地覆写第一条**(kill 腿两条同向条款只剩一条,而 thesis 里有两条)。
                #   0156 那次修的是「INSERT 之后再 UPDATE 补 leg」的调用方;本函数是**另一条**
                #   同型路径,当时没被扫到 —— 同一个病第二个入口。
                #   ⚠️ 纯 additive:现无任何调用方在 trigger dict 里放 `leg` 键(2026-09-03 全仓
                #   grep `"leg":` 的几处都不经本函数),没传就还是 None = 老行为逐字不变。
                leg=(str(trig["leg"]) if trig.get("leg") else None),
            )
        )
    sync_mirror(conn, code)
    return ids


def replace_for_armer(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    armed_by: str,
    triggers: list[dict[str, Any]],
) -> dict[str, int]:
    """某武装方对某 code 的每日重建:只动自己 armed 行 · 他方武装 + fired 历史不碰(B2).

    - 新组逐条幂等 upsert(同 type+方向 原地刷新 · trigger_id 稳定)
    - 自己旧 armed 行中 (type,方向) 不在新组 → status='replaced'(归档不删)
    - 新组为空 → 自己全部 armed 行 replaced(研究价撤了就不留幽灵触发器)

    ⚠️ DEC-173(2026-08-08)· 退役范围按**方向分区**:新组里没有出现过的方向一律不碰。
    即「只挂买入腿的日更」永远不会退役自己的卖出止损腿 —— 退役是「我今天不要这条了」,
    不该由「我今天只重建了买入侧」推出。(0114 前靠 type 恰好同名侥幸不被误伤,不是设计。)
    """
    ids = []
    new_keys: list[str] = []
    new_sides: list[str] = []
    for trig in triggers or []:
        if isinstance(trig, dict) and trig.get("type"):
            side = arm_side_of(trig.get("action_on_fire"))
            new_keys.append(f"{trig['type']}|{side}")
            new_sides.append(side)
    if triggers:
        ids = arm_from_jsonb(conn, code=code, triggers=triggers, default_armed_by=armed_by)
    # 2026-07-05 统一修改批:replaced 行填 superseded_by=接任批首 id(0090 设计列此前 0 写方 ·
    # 审计链可从归档行找到接任触发器;新组为空=退役无接任 · 保持 NULL)
    successor = ids[0] if ids else None
    # 新组为空 = 整组退役(原语义不变:两个方向都清);非空则只清出现过的方向
    sides_scope = sorted(set(new_sides)) if new_sides else ["buy", "sell"]
    with conn.execute(
        "UPDATE trigger_ledger SET status = 'replaced', superseded_by = %s "
        "WHERE code = %s AND armed_by = %s AND status = 'armed' "
        "AND arm_side = ANY(%s) "
        "AND NOT (trigger_type || '|' || arm_side = ANY(%s))",
        (successor, code, armed_by, sides_scope, new_keys or [""]),
    ) as cur:
        replaced = cur.rowcount
    sync_mirror(conn, code)
    return {"armed": len(ids), "replaced": replaced}


# rule:stop.two_kinds
def mark_fired(
    conn: psycopg.Connection[Any],
    *,
    trigger_id: int | None = None,
    code: str | None = None,
    armed_by: str | None = None,
    trigger_type: str | None = None,
    action_on_fire: str | None = None,
    fired_price: float | None,
    fired_at: str | None = None,
    promote_plan: bool = True,
) -> int | None:
    """armed → fired(fired_at/fired_price 落台账)· 优先 trigger_id · 缺则按武装身份定位.

    🔴 **2026-10-09 · 「腿响 ⇒ 载体单翻 triggered」收进这里(唯一开火函数)**:executable 腿 ∧ 有 `playbook_id`
    ⇒ 同一事务 `transition_plan(armed → triggered)`。此前这件事分散写在各开火入口里,哪个入口漏写哪个就坏:
    `#534`(09-10 · 盘中扫描补)· `#847`(10-08 · 每分钟扫描取腿漏列)· 10-08 夜 14:48 尾盘台账腿(XXXXXX #1603
    响了没卖、单仍 armed ⇒ 15:25 日终复位找不到它、腿第二天不再响)· 09:26 竞价扳机台账腿(隔夜止损 / 到期腿 /
    竞价买腿,夜里庭的那种已随 DEC-338 退役)同样只 `mark_fired`。收进这里之后所有入口(含以后新加的)自动带上;advisory 腿是信息卡,不动单;
    `promote_plan=False` 只给历史回灌(`arm_from_jsonb` 收养旧 fired 项 · 那是过去的事,不该改今天的单)。

    身份 fallback 服务过渡期镜像项无 trigger_id 的旧触发器(0090 回灌前武装的)。
    返命中的 trigger_id · 未命中(已非 armed / 不存在)返 None(调用方决定告警与否)。

    ⚠️ DEC-173(2026-08-08)· **身份 fallback 必须带方向 + 单行封顶**:
    0114 之前 `(code, armed_by, trigger_type)` 有唯一键兜底,这条 UPDATE 最多命中 1 行;
    加 `arm_side` 后同键可并存买卖两行,**原写法会把两行一起标 fired**(一条买入腿触发
    顺手把卖出止损也标成已触发),而 `RETURNING` 只回第一行 id ⇒ 静默。这正是本 DEC 要治的
    「静默摧毁」换了个入口。治法:① 传 `action_on_fire` 则按方向锁定;② 无论如何**只更新一行**
    (子查询 LIMIT 1),多行候选时取最早武装的并留 WARNING —— 宁可少标一条也绝不误标止损。
    """
    ts = fired_at or now_cn().isoformat(timespec="seconds")
    # 🔴 派工单 CFIX 第 1 条:开火那一刻清掉 `hold_15m` 计时(`struct_hold` 只对 armed 腿有意义 · 留在 fired 腿上会被
    #   15:25 复位整包带进新腿 ⇒ 次日一拍就按昨天的时点到价)
    _clear_hold = (
        f"mechanical_checks = COALESCE(mechanical_checks, '{{}}'::jsonb) - '{STRUCT_HOLD_KEY}'"
    )
    if trigger_id is not None:
        sql = (
            "UPDATE trigger_ledger SET status='fired', fired_at=%(ts)s::timestamptz, "
            f"fired_price=%(price)s, {_clear_hold} WHERE trigger_id=%(tid)s AND status='armed' "
            "RETURNING trigger_id"
        )
        params: dict[str, Any] = {"ts": ts, "price": fired_price, "tid": trigger_id}
    else:
        if not (code and armed_by and trigger_type):
            raise ValueError("mark_fired 需 trigger_id 或 (code+armed_by+trigger_type) 完整身份")
        side = arm_side_of(action_on_fire) if action_on_fire is not None else None
        # DEC-173 · 多行候选时先告警(方向缺失 → 无法锁定是哪条腿)
        if side is None:
            with conn.cursor(row_factory=dict_row) as ccur:
                ccur.execute(
                    "SELECT count(*) AS n FROM trigger_ledger WHERE code=%s AND armed_by=%s "
                    "AND trigger_type=%s AND status='armed'",
                    (code, armed_by, trigger_type),
                )
                crow = ccur.fetchone()
            if crow is not None and int(crow["n"]) > 1:
                logger.warning(
                    f"trigger_ledger.mark_fired · {code}/{armed_by}/{trigger_type} 同键 "
                    f"{crow['n']} 行 armed(买卖并存)但调用方未传 action_on_fire · "
                    "只标最早武装的一行(绝不批量标 fired · DEC-173)"
                )
        sql = (
            "UPDATE trigger_ledger SET status='fired', fired_at=%(ts)s::timestamptz, "
            f"fired_price=%(price)s, {_clear_hold} WHERE trigger_id = ("
            "  SELECT trigger_id FROM trigger_ledger"
            "  WHERE code=%(code)s AND armed_by=%(ab)s AND trigger_type=%(tt)s"
            "    AND status='armed' AND (%(side)s::text IS NULL OR arm_side=%(side)s)"
            "  ORDER BY armed_at ASC, trigger_id ASC LIMIT 1"
            ") RETURNING trigger_id"
        )
        params = {
            "ts": ts,
            "price": fired_price,
            "code": code,
            "ab": armed_by,
            "tt": trigger_type,
            "side": side,
        }
    # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :499/:503 · adopt/收养路径 tuple 可达)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    if row is None:
        return None
    fired_id = int(row["trigger_id"])
    with conn.cursor(row_factory=dict_row) as cur2:
        cur2.execute(
            "SELECT code, playbook_id, tier FROM trigger_ledger WHERE trigger_id = %s", (fired_id,)
        )
        crow = cur2.fetchone()
    if crow is not None:
        if promote_plan and crow.get("playbook_id") and str(crow.get("tier") or "") == "executable":
            _promote_plan_on_fire(
                conn, str(crow["playbook_id"]), str(crow["code"]), fired_id, at=ts
            )
        sync_mirror(conn, str(crow["code"]))
    return fired_id


def record_check(conn: psycopg.Connection[Any], trigger_id: int, result: str) -> None:
    """单腿核对痕迹 → `last_check_at` / `last_check_result`(纯观测 · 不改状态 · 失败只 WARNING).

    🔴 2026-10-09(「腿 × 情况」矩阵 G15):09:26 竞价 / 14:48 尾盘扳机的**台账腿**分支原来不写任何核对痕迹 ——
    没响的那条腿在账上和「根本没被核」长得一样(盘中扫描 `#449` 早就补了这两列,两个专属扳机漏了)。
    """
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE trigger_ledger SET last_check_at = now(), last_check_result = %s WHERE trigger_id = %s",
                (str(result)[:200], int(trigger_id)),
            )
    except Exception as e:  # noqa: BLE001 · 观测写失败绝不影响扳机
        logger.warning(
            f"trigger_ledger.record_check · #{trigger_id} 记账失败 · {type(e).__name__}: {e!s:.100}"
        )


def _promote_plan_on_fire(
    conn: psycopg.Connection[Any], plan_id: str, code: str, fired_id: int, *, at: Any = None
) -> bool:
    """executable 腿 fire ⇒ 载体单 armed → triggered(`mark_fired` 内调 · 失败只 WARNING 不拖 fire)."""
    from src.db.trade_plans import transition_plan  # 局部 import:trade_plans 反向依赖本模块

    try:
        # 单的触发时刻 = 这条腿开火的时刻(同一个时钟 · 全盘复盘 12-03 批 1)
        return bool(
            transition_plan(conn, plan_id, to_status="triggered", actor="trigger_ledger", at=at)
        )
    except Exception as e:  # noqa: BLE001 · 翻状态失败不影响 fire 本身(腿已落台账)
        logger.warning(
            f"trigger_ledger.mark_fired · {code} #{fired_id} plan {plan_id[:8]} → triggered 失败 · "
            f"{type(e).__name__}: {e!s:.120}"
        )
        return False


def mark_disposed(conn: psycopg.Connection[Any], *, trigger_id: int, disposed_action: str) -> bool:
    """fired 行登记处置(status 不变 · fired 历史永久留存)· 处置后退出镜像."""
    if not disposed_action:
        raise ValueError("disposed_action 必填(处置动作要可审计)")
    # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :520)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger SET disposed_at = now(), disposed_action = %s "
            "WHERE trigger_id = %s AND status = 'fired' AND disposed_at IS NULL "
            "RETURNING code",
            (disposed_action, trigger_id),
        )
        row = cur.fetchone()
    if row is None:
        return False
    sync_mirror(conn, str(row["code"]))
    return True


def _settle_plans_after_leg_terminal(
    conn: psycopg.Connection[Any], playbook_ids: Iterable[Any], *, reason: str
) -> list[str]:
    """🔴 `#622`(2026-09-16)· **腿级终态 → 载体单终态联动**(DEC-171「决议必达终态」的另一半).

    病:09-13 段 C 对 002636 `cb62625e` 两腿 `manage_trigger(court_ruling dispose)` + `disarm`,
    plan 仍 `armed` ⇒ 次日 `dead_leg_live_plan` 照报,哨兵只能再 veto 一次把状态补上。
    此前只有「plan → 腿」一个方向的联动(`court_dispose_plan` / `veto` 会关腿),
    「腿 → plan」没有 —— 庭手里两支笔(`review_trade_plan(court_dispose)` 要 plan_id、
    `manage_trigger` 要 trigger_id),用哪支取决于它先看到哪个 id,用后者时 plan 就悬着。
    ⇒ 任何一条腿走到终态时,顺手问一句「这张单还有活腿吗」;没有 ⇒ 单随之终态。
    判据在 `trade_plans.settle_plan_if_legs_dead`(单一真相);每张单一个 savepoint,
    联动失败只 warning,不拖垮撤防本身。
    """
    settled: list[str] = []
    for pid in sorted({str(p) for p in playbook_ids if p}):
        try:
            from src.db.trade_plans import settle_plan_if_legs_dead

            with conn.transaction():
                res = settle_plan_if_legs_dead(conn, pid, reason=reason)
        except Exception as e:  # noqa: BLE001 · 联动失败不拖垮撤防(撤防本身已落库)
            logger.warning(
                f"trigger_ledger · plan {pid[:8]} 腿级终态联动失败(不阻塞撤防)· "
                f"{type(e).__name__}: {e!s:.160}"
            )
            continue
        if res:
            settled.append(pid)
    return settled


def disarm(conn: psycopg.Connection[Any], *, trigger_id: int, reason: str) -> bool:
    """armed / pending_arm → disarmed(必带 reason · evening「撤防」从声明变真落库 · B3).

    ⚠️ 2026-09-16(`#622` 同批):WHERE 从 `status='armed'` 放宽到 `LIVE_OR_PENDING_SQL` ——
    `manage_trigger` 的 description 早就写着「活腿 = armed **或 pending_arm** 可 disarm」
    (0824E/0818F:庭当晚落的腿是 pending_arm,发现要撤必须当晚可自愈),而本函数一直只收 armed
    ⇒ description 与代码分裂,`trade_plan_tools._retire_superseded_legs` 为此绕开本函数直接 UPDATE。
    撤防成功后做腿级终态联动(`_settle_plans_after_leg_terminal`)。
    """
    if not reason:
        raise ValueError("disarm 必带 reason(撤防要可审计 · MCP 层 enforce ≥20 字)")
    # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :536)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger SET status = 'disarmed', disarm_reason = %s "
            f"WHERE trigger_id = %s AND {LIVE_OR_PENDING_SQL} RETURNING code, playbook_id",
            (reason, trigger_id),
        )
        row = cur.fetchone()
    if row is None:
        return False
    sync_mirror(conn, str(row["code"]))
    _settle_plans_after_leg_terminal(conn, [row.get("playbook_id")], reason=reason)
    return True


def disarm_all_for_code(conn: psycopg.Connection[Any], *, code: str, reason: str) -> int:
    """某 code 的活腿(armed / pending_arm)批量撤防(fired 历史不动)· 返撤防条数 · 镜像同步.

    ⚠️ 2026-07-05 统一修改批:治 watch_remove 出池不撤防 —— armed 行滞留在扫描面
    (池∪持仓)之外,dashboard 仍显示「武装中」但永远无人盯(假可控 · 与 DEC-158 治
    黑箱目标相悖);出池即撤防 · reason 落账可审计。
    撤防后对涉及的载体单做腿级终态联动(`#622`)。

    🔴 2026-10-09(「腿 × 情况」矩阵 G9)两处订正:
    ① 原只撤 `armed` ⇒ 未放行的 `pending_arm` 腿留着,次晨哨兵一放行它就活了(出池的票照样推卡);
    ② 原连**持仓的卖出侧腿**一起撤 ⇒ 对一只还拿着的票做「出候选池」,止损 / 保护腿全没了(持仓裸奔)。
       出池说的是「不再想买」,不是「不护仓」—— 与 `disarm_orphan_protection_legs` 同一条判据:
       **卖出侧的前提是「有仓」,买入侧的前提是「没仓」**。有仓时卖出侧腿保留。
    """
    if not reason:
        raise ValueError("disarm_all_for_code 必带 reason(批量撤防要可审计)")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger t SET status = 'disarmed', disarm_reason = %s "
            f"WHERE t.code = %s AND t.{LIVE_OR_PENDING_SQL} "
            "  AND (COALESCE(t.arm_side, '') <> 'sell' OR NOT EXISTS ("
            "       SELECT 1 FROM holdings h WHERE h.code = t.code AND h.closed_at IS NULL)) "
            "RETURNING playbook_id",
            (reason, code),
        )
        rows = cur.fetchall()
    n = len(rows)
    sync_mirror(conn, code)
    if rows:
        _settle_plans_after_leg_terminal(conn, [r.get("playbook_id") for r in rows], reason=reason)
    return n


# 🔴 B4 · `demote_executables_to_advisory`(DEC-161 B4 方向健康 alert 联动降档)
#    已于 2026-08-28 退役 —— **与 A3 相位降档同型同因,晚七天走同一条路**。
#
#    三条互相独立的依据(不是「我觉得」):
#    ① **它违反自己宿主模块的章程**:`direction_health.py` 模块头(DEC-158 C5 · 2026-07-04 拍板)
#       白纸黑字写「任一异常 → 方向健康卡 · 建议周中手动复研 · **人在环:告警不自动改方向**」;
#       `industry_chain_research/SKILL.md:130` 复述同一句。B4(2026-07-11)在一周后
#       给同一个 alert 挂了一个「自动改执行档位」的动作 —— 两条拍板正面冲突。
#    ② **它冗余于一个更好的机制**:B3(同一份 DEC-161)已在 **fire 那一刻**做四项机械核对,
#       第④项就是 `direction_health 非 alert`(`trigger_scan_job.py:919` 现役),不过则出
#       **复核卡**而非执行卡,且当时的 `SOFT_GATES.md:117`(2026-09-05 已归档 · DEC-218 D11)明写「**非否决**」。
#       ⇒ 同一个信号,B3 在正确的时刻、按票、带数字、显式非否决;
#         B4 提前数小时、按方向连坐、静默改档、卡面只显 advisory 不显成因。**留强的那个。**
#    ③ **A3 的退役理由逐字适用**:「降档把庭裁的『照做卡』无声改成『看一眼卡』——
#       执行档位是庭的裁量,机器不该收走」。A3 因此退役,B4 只是换了个触发源。
#
#    🔴 **2026-08-28 的实况证据(它今天做错了一次)**:18:20 两条 alert 的成因分别是
#    `688300 越离场价 187(无人复核)` 与 `002407 越自标目标价 33.75` —— **纯记账类越价待复核**,
#    不是方向条件恶化;而 002407 的 33.75 **前一晚已被研判场裁定「被 08-17 中报净利 +897% 作废」
#    并列 P0 重定锚**。⇒ 用一个已作废的锚,把**整条链所有 key_stocks** 的买入执行档位降级,
#    连坐到昨夜刚下注、与该锚毫无关系的 300308(它是那张单**唯一**的腿)。
#
#    **陈化担忧另有专属机制**:`EXECUTABLE_EXPIRY_TRADING_DAYS=5`(`EXECUTABLE_ARMED_CAP` 已于 2026-10-14 随 DEC-287 退役)
#    —— 那才是「executable 不许陈化」的正确闸,B4 不是。
#    信号一分不少:B3 fire 时核对 + 18:20 方向健康卡 + ops 日报 + 当晚裁决庭
#    (mainline_review 以 direction_health 读数为①②底稿)。
#    恢复本机制须用户拍板。函数体见 git 历史(本文件 2026-08-28 前版本)。




#: 🔴 2026-08-19 · 宿主不是「方向地图」的 armer —— 它们挂的腿**设计上就独立于 key_stocks**,
#:   拿 key_stocks 当全集判它们 = 结构性误报(实测 4/5「孤儿」全是误报):
#:   dossier_gate = R7 档案等价腿(宿主是覆盖档案 · 档案价到了才复活重研,与方向名单无关)。
#:   (kill_materialize / position_guard 挂卖出侧,本就被 _is_buy_side 滤掉,不必列。)
_NON_DIRECTION_ARMERS = frozenset({"dossier_gate"})


def list_orphan_armed_buyside(active_codes: set[str]) -> list[dict[str, Any]]:
    """B4(DEC-161 · 2026-08-19 判据升级)· armed 买入侧触发器里**真无宿主**的孤儿.

    🔴 2026-08-19 升级(AUDIT-2026-08-19 议题3 B5 现查):原判据「code 不在 active 方向
    key_stocks」是 07-11 的宇宙观 —— 当时主 armer 是方向驱动的 r1_leader;v4 后庭单
    (research_court)成主 armer 而庭的入围面(F0 多源入围 · 写此注时八源,DEC-199 起九源)
    ⊋ 方向 key_stocks ⇒ 三类结构性误报:
    ① **有非终态 plan 挂着的腿**(#1362 实证:plan 还 armed 就被报孤儿 —— 有活宿主定义上
      不是孤儿);② `dossier_gate` R7 等价腿(宿主=档案,000595/600330 实证);
    ③ code 在 active 候选池(池 = 机器盯盘宇宙 · #206 拍板语义)。
    升级后「孤儿」= 买入侧 armed ∧ 无活 plan ∧ 非档案腿 ∧ 不在(key_stocks ∪ 候选池 ∪ 持仓)。
    不撤防(只提醒进处置清单 · 处置权在 daily_council 段1/pending_rulings,evening 已退役)·
    卖出侧(trailing 保护)不算孤儿(_is_buy_side 过滤)。
    返 [{trigger_id, code, name, armed_by, trigger_type, value, tier}] · 读侧降级不冒泡(红线9 兜底)。
    """
    from src.db.trade_plans import TERMINAL_STATUS_SQL_IN as _TERMINAL_IN

    sql = (
        "SELECT tl.trigger_id, tl.code, COALESCE(s.name, tl.code) AS name, tl.armed_by, "
        "tl.trigger_type, tl.value, tl.tier, tl.action_on_fire, "
        # ① 活 plan = 有宿主:plan 非终态即算(与 uq_trade_plans_live_identity 同口径)
        # 🔴 2026-09-03 · DEC-214 C-4:终态集加了 expired_recourt_pending ⇒ 这里改**引用**
        #    单一真相 `trade_plans.TERMINAL_STATUS_SQL_IN`,不再抄一份字符串。
        #    不跟的后果:到期未裁的单会被报成「有活宿主」⇒ 它的腿看起来还该 fire。
        "EXISTS (SELECT 1 FROM trade_plans p WHERE p.plan_id = tl.playbook_id "
        f"  AND p.status NOT IN ({_TERMINAL_IN})) AS has_live_plan, "
        # ③ 候选池 = 机器盯盘宇宙(#206:removed_at IS NULL 即 active)
        "EXISTS (SELECT 1 FROM candidate_pool cp WHERE cp.code = tl.code "
        "  AND cp.removed_at IS NULL) AS in_pool, "
        "EXISTS (SELECT 1 FROM holdings h WHERE h.code = tl.code "
        "  AND h.closed_at IS NULL) AS in_holdings "
        "FROM trigger_ledger tl LEFT JOIN stocks s ON s.code = tl.code "
        "WHERE tl.status = 'armed' ORDER BY tl.tier DESC, tl.code, tl.trigger_id"
    )
    try:
        # 2026-07-19 P0-1 · cursor 级 dict_row(统一收口 · pool 连接上幂等)
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql)
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读侧降级不冒泡(调用方兜底)
        logger.warning(f"trigger_ledger.list_orphan_armed_buyside failed · {type(e).__name__}: {e}")
        return []
    out: list[dict[str, Any]] = []
    for r in rows:
        if str(r["code"]) in active_codes:
            continue
        if not _is_buy_side(r.get("action_on_fire")):
            continue
        # 2026-08-19 升级三滤(顺序按代价:布尔已算好,零额外查询)
        if r.get("has_live_plan") or r.get("in_pool") or r.get("in_holdings"):
            continue
        if str(r.get("armed_by") or "") in _NON_DIRECTION_ARMERS:
            continue
        out.append(
            {
                "trigger_id": int(r["trigger_id"]),
                "code": str(r["code"]),
                "name": str(r.get("name") or r["code"]),
                "armed_by": str(r.get("armed_by") or "unknown"),
                "trigger_type": str(r.get("trigger_type") or ""),
                "value": _num(r.get("value")),
                "tier": str(r.get("tier") or "advisory"),
            }
        )
    return out


_MERGE_MIN_GAP_PCT = 2.0


def list_multi_armer_conflicts() -> list[dict[str, Any]]:
    """重复载体:同码同向同型**同价**的活腿 ≥2 条(合并提醒源 · DEC-161 B5 → DEC-211 §1.1 改判据).

    🔴 **2026-09-02 · DEC-211 §1.1 / PLAN 2.4:判据从「跨 armer」改成 `(code, type, side, value)`。**

    旧判据 `HAVING count(DISTINCT armed_by) > 1` 有两个洞,而 09-01 那次两卡矛盾**两个都踩了**:
    ① **同 armer 也能重复** —— B2 幂等键含 `leg` 维(0156),同一个 armer 的 `sweet` 与
       `pullback_entry` 两条腿同价时是两行、不撞键,旧判据的 `DISTINCT armed_by` 恒 =1 ⇒ 不报;
    ② **不分方向** —— 旧口径按 `(code, trigger_type)` 分组,买入腿与止损腿会被拼进同一组
       (DEC-173 之后方向已是幂等键第 4 维,而这里没跟上)⇒ 报的是假重复,真重复被稀释。

    改后直接问「**同一个价位上有没有两条同向同型的活腿**」—— 这正是重复载体的定义,
    与谁武装的无关(#1604 `research_court` 直挂 vs #1605 预案腿,同价 27.20,同为买侧 below)。

    ⚠️ 写入侧已由 `trade_plan_tools._retire_direct_arm_siblings` 治本(同源直挂腿落腿即让位);
    本函数是**兜底提醒**,捞的是跨裁决 / 跨 job 的重复(它们没有共同的 `source_decision_id`,
    写入侧收不了口)。恒 0 不是预期读数 —— 分层挂价(见下)本来就会被豁免掉。

    价位分层豁免保留:同价(diff=0)必报;`_is_price_clustered` 对**组内同价**恒 True,
    故本判据下它只在「组里混了无价 event 腿」时起额外作用。

    供 lifecycle 16:20 合并提醒(不撤防 · 处置权在 daily_council 段1)· 读侧降级不冒泡。
    返 [{code, name, trigger_type, armers, arm_side, value, leg_n}]
    —— 🔴 前四键是 `feishu.alerts.alert_trigger_merge_candidates` 的读方契约,**不许改名**。
    """
    sql = (
        "SELECT tl.code, COALESCE(s.name, tl.code) AS name, tl.trigger_type, "
        "tl.arm_side, tl.value, count(*) AS leg_n, "
        "array_agg(DISTINCT tl.armed_by ORDER BY tl.armed_by) AS armers, "
        "array_agg(tl.value) AS leg_values "
        "FROM trigger_ledger tl LEFT JOIN stocks s ON s.code = tl.code "
        # 🔴 只看 armed:pending_arm 腿对读方是「不存在」(批2 B-4 口径),
        #    它与自己那张 plan 的腿同价是**正常形态**,报它就是天天误报。
        "WHERE tl.status = 'armed' "
        # 同价判据要求 value 可比;event 型无价腿单独成组没有意义 ⇒ 不进本判据
        # (event 腿的重复由 orphan_leg / dup_carrier_same_source 那两项管)
        "  AND tl.value IS NOT NULL "
        "GROUP BY tl.code, s.name, tl.trigger_type, tl.arm_side, tl.value "
        "HAVING count(*) > 1 "
        "ORDER BY tl.code, tl.trigger_type, tl.arm_side"
    )
    try:
        # 2026-07-19 P0-1 · cursor 级 dict_row(统一收口 · pool 连接上幂等)
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql)
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读侧降级不冒泡
        logger.warning(
            f"trigger_ledger.list_multi_armer_conflicts failed · {type(e).__name__}: {e}"
        )
        return []
    return [
        {
            "code": str(r["code"]),
            "name": str(r.get("name") or r["code"]),
            "trigger_type": str(r.get("trigger_type") or ""),
            "armers": [str(a) for a in (r.get("armers") or [])],
            "arm_side": str(r.get("arm_side") or ""),
            "value": float(r["value"]) if r.get("value") is not None else None,
            "leg_n": int(r.get("leg_n") or 0),
        }
        for r in rows
        if _is_price_clustered(r.get("leg_values"))
    ]


def _is_price_clustered(leg_values: Any) -> bool:
    """组内触发价是否「贴近」(最小相邻差 < _MERGE_MIN_GAP_PCT%)—— 贴近才是真重复.

    分层保护(价位彼此拉开)豁免;含无价腿(event 型)如实保留提醒(混入价格组本身可疑)。
    """
    vals = sorted(float(v) for v in (leg_values or []) if v is not None)
    if len(vals) < len(list(leg_values or [])):
        return True  # 有无价腿混在价格组 → 保留提醒
    if len(vals) < 2:
        return True  # 组该有 ≥2 armer;价不足 2 个说明数据异常,保守保留
    min_gap = min((b - a) / a * 100.0 for a, b in zip(vals, vals[1:], strict=False) if a > 0)
    return min_gap < _MERGE_MIN_GAP_PCT


def plan_close_below_price(falsifier: Any) -> float | None:
    """预案 price 型「收盘跌破 X」证伪线的价(纯函数 · 不是该型 ⇒ None)."""
    if not isinstance(falsifier, dict):
        return None
    if falsifier.get("kind") != "price" or falsifier.get("op") != "close_below":
        return None
    raw = falsifier.get("value")
    try:
        v = float(raw) if raw is not None else 0.0
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def buy_entry_floor(stop_price: Any, falsifier_price: Any) -> float | None:
    """买入腿入场价的下沿 = max(腿止损, 预案「收盘跌破」证伪线)(纯函数 · 都缺 ⇒ None)."""
    vals: list[float] = []
    for v in (stop_price, falsifier_price):
        try:
            f = float(v) if v is not None else None
        except (TypeError, ValueError):
            f = None
        if f is not None and f > 0:
            vals.append(f)
    return max(vals) if vals else None


def buy_entry_floor_violation(entry: Any, floor: Any) -> str | None:
    """买入价 ≤ 止损 / 证伪线 ⇒ 返一句原因(纯函数 · `#854` 同族不变量的**唯一判据**)· 合规 / 缺数 ⇒ None.

    🔴 为什么是全仓一条:603188 #2778(2026-10-09)由 06:50 回踩重定价把买价 5.20 改到 4.86,而腿止损与
    预案证伪都是 4.88 ⇒ 一成交即在止损线下。能改买价的写口有六条(庭落腿 / 回踩重定价 / manage_trigger 改价 /
    shift_anchor / tighten / 除权平移),原先没有一条共用的不变量,只修一处 = 另外五处照样能写出同一个矛盾。
    写口(LLM / 人)⇒ 拒收并给改法;机械写口(回踩重定价)⇒ 退默认价或保持原价;执行卡最后一眼印醒目行。
    """
    try:
        e = float(entry) if entry is not None else None
        fl = float(floor) if floor is not None else None
    except (TypeError, ValueError):
        return None
    if e is None or fl is None or e <= 0 or fl <= 0 or e > fl:
        return None
    return (
        f"买入价 {e:g} ≤ 止损 / 证伪线 {fl:g}(一成交即在止损线下 · 收盘不回 {fl:g} 即证伪 + 止损)"
    )


_SQL_LEG_FLOOR = """
SELECT t.action_on_fire, t.stop_price, p.falsifier
  FROM trigger_ledger t LEFT JOIN trade_plans p ON p.plan_id = t.playbook_id
 WHERE t.trigger_id = %s
"""


def assert_buy_entry_above_floor(conn: Any, *, trigger_id: int, new_value: Any) -> None:
    """改价写口的不变量闸(`#854` 同族)· 买入腿新价 ≤ max(腿止损, 预案收盘跌破线) ⇒ ValueError(带改法)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LEG_FLOOR, (trigger_id,))
        row = cur.fetchone()
    if not row or not _is_buy_side(row.get("action_on_fire")):
        return
    why = buy_entry_floor_violation(
        new_value,
        buy_entry_floor(row.get("stop_price"), plan_close_below_price(row.get("falsifier"))),
    )
    if why:
        raise ValueError(
            f"#{trigger_id} {why} —— 拒收。改法:买价写在止损 / 证伪线之上;"
            "本意是更低的买点 ⇒ 先把止损 / 证伪线一起下移(重落预案),不能只改买价(#854 同族不变量)"
        )


def update_armed_field(
    conn: psycopg.Connection[Any],
    *,
    trigger_id: int,
    reason: str,
    new_value: float | None = None,
    new_expiry: str | None = None,
) -> bool:
    """活腿改触发价 / 到期日(B3 update_price / update_expiry 共用)· 审计进 confirm.

    可改 = `LIVE_OR_PENDING_SQL`(armed + pending_arm · fired/expired/disarmed 历史不可篡改)。
    v6-C 0824E 治本(2026-08-27 · 参考 ISSUE-0818F disarm 同型先例):原仅 armed 可改 ⇒
    裁决庭当晚落的腿是 pending_arm(哨兵放行前 · 哨兵放行已随 DEC-338 退役),发现 expiry/价格要改时**当晚无法自愈**,
    只能写条子请明早哨兵 arm 后代改 —— 漏改则腿静默先于预案作废。pending_arm 对**读方**
    是「不存在」,但对**作者**必须可修(修自己刚落的参数不是篡改历史)。
    """
    if not reason:
        raise ValueError("update 必带 reason(改价/改期要可审计 · MCP 层 enforce ≥20 字)")
    if new_value is None and new_expiry is None:
        raise ValueError("new_value / new_expiry 至少给一个")
    # ⚠️ 2026-07-05 统一修改批(用户拍板):position_guard 保护行禁下调 ——
    # 机器 trailing 只升不降,人工下调次日会被 raise 静默拉回(假可控);
    # 需放宽保护位 → manage_trigger disarm(理由落账)· 次日 19:05 机器按新数据重武装
    if new_value is not None:
        # `#854` 同族:买入腿新价不许 ≤ 止损 / 证伪线(全仓唯一判据 `buy_entry_floor_violation`)
        assert_buy_entry_above_floor(conn, trigger_id=trigger_id, new_value=new_value)
        # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :741 · 原 .get 在 tuple 行上 AttributeError)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT armed_by, value FROM trigger_ledger "
                f"WHERE trigger_id = %s AND {LIVE_OR_PENDING_SQL}",
                (trigger_id,),
            )
            cur_row = cur.fetchone()
        if cur_row is not None:
            row_d = cur_row
            old_v = row_d.get("value")
            if (
                str(row_d.get("armed_by")) == "position_guard"
                and old_v is not None
                and float(new_value) < float(old_v)
            ):
                raise ValueError(
                    f"position_guard 保护行禁下调(现值 {old_v} → 请求 {new_value})· "
                    f"trailing 只升不降 · 需放宽走 disarm(reason 落账)· 次日 19:05 机器重武装"
                )
    sets = []
    params: dict[str, Any] = {"tid": trigger_id}
    audit_bits = []
    if new_value is not None:
        sets.append("value = %(nv)s")
        params["nv"] = new_value
        audit_bits.append(f"改价→{new_value}")
        # ⭐ ISSUE-0820H:改价必须同步 `mechanical_checks.all[]` 里的触发线 —— 写法唯一住在 `mc_trigger_price_sync_sql`
        sets.append(f"mechanical_checks = {mc_trigger_price_sync_sql('nv_mc')}")
        params["nv_mc"] = new_value
    if new_expiry is not None:
        sets.append("expiry = %(ne)s::date")
        params["ne"] = new_expiry
        audit_bits.append(f"改期→{new_expiry}")
    audit = f"[{now_cn().date().isoformat()} {' · '.join(audit_bits)}:{reason}]"
    params["audit"] = audit
    sql = (
        "UPDATE trigger_ledger SET "
        + ", ".join(sets)
        + ", confirm = concat_ws(' ', confirm, %(audit)s::text) "
        # 0140 不变量① · 同批取 playbook_id:改期后要把载体单的 expiry 同步过去
        # v6-C 0824E:armed → LIVE_OR_PENDING(pending_arm 当晚可自愈 · 终态仍不可篡改)
        f"WHERE trigger_id = %(tid)s AND {LIVE_OR_PENDING_SQL} RETURNING code, playbook_id"
    )
    # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :775)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    if row is None:
        return False
    sync_mirror(conn, str(row["code"]))
    if new_expiry is not None and row.get("playbook_id"):
        from src.db.trade_plans import sync_plan_expiry

        sync_plan_expiry(conn, str(row["playbook_id"]))
    return True


def update_position_pct(
    conn: psycopg.Connection[Any],
    *,
    trigger_id: int,
    new_pct: float,
    reason: str,
) -> dict[str, Any]:
    """活腿补/改 `suggested_position_pct` · 字段齐则自动升回 executable(v6-C 0820-① · 2026-08-27).

    病(XXXXXX #1379 实证):卖出保护腿因缺一个仓位数字被 B2 降级 advisory,而
    `manage_trigger` **没有补该字段的操作口** ⇒ 该仓永久无 executable 保护(保护变提醒)。
    降级是自动的(B2 最安全语义 · 正确),**升回也必须机械**:字段补齐 = 降级原因消失。

    升回三条件(全满足才升 · 否则只补字段如实报):
    ① 腿 tier='advisory' 且 mechanical_checks.tier_downgrade 存在(是被降级的,不是原生 advisory
      —— 原生 advisory 是「未达标必须武装触发器」的产物,升它 = 绕过裁决);
    ② 补后 `_EXEC_REQUIRED` 四字段全齐;
    (原 ③「executable armed 总数 < 上限」随 `EXECUTABLE_ARMED_CAP` 退役 · DEC-287 2026-10-14)。
    审计:confirm 追 [日期 补仓位→X:reason] · 升回留痕 mechanical_checks.tier_restored。
    """
    if not reason or len(reason.strip()) < 10:
        raise ValueError("update_position_pct 必带 reason ≥10 字(补字段要可审计)")
    if new_pct is None or not 0 < float(new_pct) <= 1:
        raise ValueError(f"suggested_position_pct 须 ∈ (0, 1] 小数 · 收到 {new_pct!r}")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, tier, armed_by, trigger_type, arm_side, stop_price, track, "
            "source_decision_id, mechanical_checks FROM trigger_ledger "
            f"WHERE trigger_id=%s AND {LIVE_OR_PENDING_SQL}",
            (trigger_id,),
        )
        row = cur.fetchone()
        if row is None:
            return {"trigger_id": trigger_id, "action": "noop", "note": "非活腿(终态不可改)"}
        audit = f"[{now_cn().date().isoformat()} 补仓位→{new_pct}:{reason.strip()[:120]}]"
        mc = dict(row.get("mechanical_checks") or {})
        was_downgraded = str(row.get("tier")) == "advisory" and "tier_downgrade" in mc
        restore = False
        if was_downgraded:
            # 补后四字段齐?(suggested_position_pct 本次在补 · 其余三个读行)
            others_ok = all(
                row.get(f) is not None for f in ("stop_price", "track", "source_decision_id")
            )
            if others_ok:
                restore = True  # 上限复核已随 EXECUTABLE_ARMED_CAP 退役(DEC-287 · 2026-10-14)
        if restore:
            mc["tier_restored"] = {
                "from": "advisory",
                "to": "executable",
                "filled": "suggested_position_pct",
                "at": now_cn().isoformat(),
            }
            cur.execute(
                "UPDATE trigger_ledger SET suggested_position_pct=%s, tier='executable', "
                "mechanical_checks=%s::jsonb, confirm=concat_ws(' ', confirm, %s::text) "
                "WHERE trigger_id=%s RETURNING code",
                (
                    float(new_pct),
                    json.dumps(mc, ensure_ascii=False),
                    audit + "[升回 executable:降级原因已消除]",
                    trigger_id,
                ),
            )
        else:
            cur.execute(
                "UPDATE trigger_ledger SET suggested_position_pct=%s, "
                "confirm=concat_ws(' ', confirm, %s::text) "
                "WHERE trigger_id=%s RETURNING code",
                (float(new_pct), audit, trigger_id),
            )
        out = cur.fetchone()
    if out:
        sync_mirror(conn, str(out["code"]))
    note = (
        "已升回 executable(字段齐 · cap 内)"
        if restore
        else (
            "已补字段 · 未升级("
            + (
                "cap 满或其余必备字段仍缺"
                if was_downgraded
                else "原生 advisory 腿 · 升级须走裁决庭重挂"
            )
            + ")"
        )
    )
    return {
        "trigger_id": trigger_id,
        "action": "position_pct_updated",
        "tier_restored": restore,
        "note": note,
    }


def raise_armed_value(conn: psycopg.Connection[Any], *, trigger_id: int, new_value: float) -> bool:
    """armed 行触发价**只升不降**(DEC-158 C8 · position_guard trailing 永不下移 DB 层 enforce).

    WHERE value < new_value:新值更低 → 0 行(拒绝下移)· 返 False。
    与 update_armed_field 的区别:不写 confirm 审计尾巴(guard 每日重算 · confirm 会无限膨胀)·
    trailing 语义本身就是审计(armed_at 起点 + value 单调上移)。
    ⚠️ 本函数**不同步** mechanical_checks(guard 腿设计上是纯价格线、无 mc.all)——
    若未来给 guard 腿加 price 条目,必须同步照 update_armed_field 的 0820H 段做,否则两价分裂。
    """
    # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :794)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger SET value = %(nv)s "
            "WHERE trigger_id = %(tid)s AND status = 'armed' "
            "AND (value IS NULL OR value < %(nv)s) RETURNING code",
            {"nv": new_value, "tid": trigger_id},
        )
        row = cur.fetchone()
    if row is None:
        return False
    sync_mirror(conn, str(row["code"]))
    return True


def set_armed_confirm(conn: psycopg.Connection[Any], *, trigger_id: int, confirm: str) -> bool:
    """armed 行 confirm **整体替换**(不追加)· 治「文案与落库值互相矛盾」(DEC-173 收尾).

    ⚠️ 与 `update_armed_field` 的追加式审计尾巴是两码事,也不违反 `raise_armed_value`
    docstring 里「不写 confirm 防无限膨胀」的原意 —— 那条防的是**追加**;本函数每次
    重新生成一个定长串**覆盖**旧值,长度不随天数增长。

    为什么必须有(2026-08-08 真核):`raise_armed_value` 只改 `value` 不改 `confirm`,
    于是 armed 行每上移一次,文案就离落库值更远一步。实测 #1316(XXXXXX)文案写
    max(N×N, N)=N、落库 N,**差 24%**;#1285(XXXXXX)同病。
    这两行 08-07 之前武装,position_guard 的新文案只在**首次武装**分支写 ⇒ 走 raise
    分支的行永远拿不到修复,confirm 会一直骗人到该行 fire 为止。
    """
    text = (confirm or "").strip()
    if not text:
        raise ValueError("confirm 不能为空串(要么给真文案,要么不调本函数)")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger SET confirm = %(c)s "
            "WHERE trigger_id = %(tid)s AND status = 'armed' RETURNING code",
            {"c": text[:2000], "tid": trigger_id},
        )
        row = cur.fetchone()
    if row is None:
        return False
    sync_mirror(conn, str(row["code"]))
    return True


def list_armed_for_holdings(*, exclude_codes: set[str] | None = None) -> list[dict[str, Any]]:
    """活跃持仓 code 的台账 armed 触发器(DEC-158 C8 · trigger_scan 扫描面扩 holdings).

    治扫描盲区:持仓 code 不在 candidate_pool 时 sync_mirror UPDATE 0 行 →
    `list_armed_candidates`(只扫池)捞不到 position_guard 触发器。本函数直读台账
    JOIN holdings(closed_at IS NULL)· 返回与 list_armed_candidates 同形
    [{code, name, armed_triggers:[镜像项]}] · exclude_codes = 池扫描已覆盖的 code(去重)。
    """
    # ⚠️ DEC-162 P1-3(2026-07-12)· 补 B1 执行包 6 列(治持仓扫描面 executable 被误降 advisory):
    #   缺列 → _mirror_item 读到 None → _dispatch_fired 按 str(None or 'advisory') 分流 →
    #   evening 对持仓武装的 executable 卖出/加仓触发器 fired 只出信息卡不出执行卡(B3 承诺失效)。
    sql = (
        f"SELECT {_cols('tl.')}, "  # 列清单 = MIRROR_COLS(与 sync_mirror 同源 · 2026-10-08 补漏四列)
        "COALESCE(s.name, h.name, tl.code) AS name "
        "FROM trigger_ledger tl "
        "JOIN holdings h ON h.code = tl.code AND h.closed_at IS NULL "
        "LEFT JOIN stocks s ON s.code = tl.code "
        "WHERE tl.status = 'armed' "
        "ORDER BY tl.code, tl.trigger_id"
    )
    excl = exclude_codes or set()
    grouped: dict[str, dict[str, Any]] = {}
    try:
        # 2026-07-19 P0-1 · cursor 级 dict_row(统一收口 · pool 连接上幂等)
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql)
            for r in cur.fetchall():
                row = dict(r)
                code = str(row["code"])
                if code in excl:
                    continue
                slot = grouped.setdefault(
                    code, {"code": code, "name": str(row.get("name") or code), "armed_triggers": []}
                )
                slot["armed_triggers"].append(_mirror_item(row))
        return list(grouped.values())
    except Exception as e:  # noqa: BLE001 · 读侧降级不冒泡(扫描主循环兜底)
        logger.warning(f"trigger_ledger.list_armed_for_holdings failed · {type(e).__name__}: {e}")
        return []


def list_armed_orphans(*, exclude_codes: set[str] | None = None) -> list[dict[str, Any]]:
    """既不在候选池、又不是持仓的 code 的台账 armed 腿(`pending_work #536` 治本).

    ## 病:扫描面拿「候选池 ∪ 持仓」当「哪些票有 armed 腿」的**代理指标**

    `trigger_scan` 原本两路 —— `list_armed_candidates`(读 `candidate_pool.armed_triggers`
    镜像)+ `list_armed_for_holdings`(JOIN holdings)。**第三类 code 没人管**:
    2026-09-10 现查台账 armed **77 腿 / 65 票**,扫描面只覆盖 **47 腿 / 35 票**,
    面外 **30 腿 / 30 票 100% 是 `ignition_watch_materialize` 的 advisory 点火腿**
    (面外 executable = 0 ⇒ 执行侧当时未受影响)。

    🔑 代理失效的上游:`candidate_pool.source='leader_channel'`(active 方向 key_stocks 进池的
    唯一通道 · DEC-128 r1_leader 18:35)现存仅 **4 只**、最新 `added_at` **2026-08-10**,
    且 `r1_leader` 已随 DEC-171 v4 退役 ⇒ key_stocks 不再进池;而 2026-09-08 建
    `ignition_watch_materialize` 时假定它们在扫描面内。

    ## 后果:使命段那句「触发才进机会法庭」对这 30 条结构上不成立

    `ignition_watch_legs` 定义这条腿的唯一作用是「问这条长周期论点点火了没有」,
    `IGNITION_WATCH_ACTION` 写明 fire ⇒「研究层论点进机会法庭重评(DEC-214 C-1)」。
    活体标本 002636 金安国纪 #1719(above 72):2026-09-10 **涨停 +10%**、
    突破确认位 09:57 即越过,而台账整日 `armed`、`rule_engine` 全日零行。

    ⚠️ **不受影响的那一半要说清**(否则会高估严重性、过度修复):
    `evidence_pack_render.read_ignition_watch_codes` 读的是 `status='armed'` **不是 fired**
    ⇒ 埋伏席深研名额照常覆盖这 30 只。断的只有「点火即时上庭 + advisory 信息卡」这一层。

    ## 为什么补面而不是把 key_stocks 塞回候选池

    候选池是**下注面**,而 CLAUDE.md 使命段钦定(略)——
    塞回去会污染池语义,且 r1_leader 系主动退役,恢复需用户拍板。
    真值本来就住在 `trigger_ledger` 自己,按它算才是本来该有的判据。
    **现成同款**:`intraday_bars_backfill._SQL_UNIVERSE` 的观察面早已是四路 UNION
    且含 `trigger_ledger WHERE status='armed'` —— 同一系统里另一个 job 已经这么算了。

    返回与 `list_armed_candidates` / `list_armed_for_holdings` 同形
    [{code, name, armed_triggers:[镜像项]}]· `exclude_codes` = 前两路已覆盖的 code(去重)。
    """
    # 列清单与 list_armed_for_holdings 逐字同源(DEC-162 P1-3 的执行包 6 列一个都不能少 ——
    # 缺列 → _mirror_item 读到 None → _dispatch_fired 把 executable 误分流成 advisory)。
    sql = (
        f"SELECT {_cols('tl.')}, "  # 列清单 = MIRROR_COLS(与 sync_mirror 同源 · 2026-10-08 补漏四列)
        "COALESCE(s.name, tl.code) AS name "
        "FROM trigger_ledger tl "
        "LEFT JOIN stocks s ON s.code = tl.code "
        "WHERE tl.status = 'armed' "
        # 🔴 **刻意不写 `NOT EXISTS candidate_pool`**(2026-09-10 · 守卫测试逼出来的)
        #    路1 `list_armed_candidates` 读的是 `candidate_pool.armed_triggers` **镜像列**,
        #    不是池表本身。用池表去排除 ⇒ 「在池但镜像未同步」的码**两路都漏**:
        #    路1 因镜像空扫不到,路3 因它在池被排掉。而镜像 drift 是**已知会发生**的
        #    (`trigger_mirror_reconcile` 专治它,且那个 job 18:05 才跑、其判据 SQL 自述
        #     「只收在池的码」;2026-09-10 生产现查路1 报 51 腿而台账实为 47 ⇒ drift 4 条)。
        #    ⇒ 去重交给 `exclude_codes`(= 前两路**实际返回**的 code),这样第三路顺带
        #      兜住镜像 drift 造成的扫描盲区。持仓那一路读的是 holdings 真表不是镜像,
        #      所以下面这条 NOT EXISTS 留着当双保险(便宜且不会漏)。
        "  AND NOT EXISTS (SELECT 1 FROM holdings h "
        "                  WHERE h.code = tl.code AND h.closed_at IS NULL) "
        "ORDER BY tl.code, tl.trigger_id"
    )
    excl = exclude_codes or set()
    grouped: dict[str, dict[str, Any]] = {}
    try:
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql)
            for r in cur.fetchall():
                row = dict(r)
                code = str(row["code"])
                if code in excl:
                    continue
                slot = grouped.setdefault(
                    code, {"code": code, "name": str(row.get("name") or code), "armed_triggers": []}
                )
                slot["armed_triggers"].append(_mirror_item(row))
        return list(grouped.values())
    except Exception as e:  # noqa: BLE001 · 读侧降级不冒泡(与前两路同款 · 扫描主循环兜底)
        logger.warning(f"trigger_ledger.list_armed_orphans failed · {type(e).__name__}: {e}")
        return []


#: 庭腿 expiry 缺失时的补写窗口(交易日)· 与 executable 上限同数,理由同一条:
#: 「庭裁的进场/观察条件超过一周还没成立 = 结构位已变,该重审不是续命」(L3 F-06 / Q2)。
COURT_LEG_EXPIRY_TRADING_DAYS = EXECUTABLE_EXPIRY_TRADING_DAYS

#: 「前提是一次裁决」的武装身份 —— 只有这些身份的腿会被补 expiry(PLAN 1.6)。
#: ⚠️ **刻意窄**:`position_guard` / `kill_materialize` / `unlock_materialize` 的前提是
#: **持仓 / 交易所日历**,它们的 `expiry IS NULL` 是设计(见 `disarm_orphan_protection_legs`);
#: `dossier_gate` 的前提是档案 rearm 结构,寿命跟月度轮转走。要不要一并纳入是**另一个判断**,
#: 不在本步范围内(铁律 41:不折中,但也不顺手扩打击面)。
_COURT_ARMERS: tuple[str, ...] = ("research_court",)


def backfill_court_leg_expiry(conn: psycopg.Connection[Any], *, today_iso: str) -> list[int]:
    """给 `expiry IS NULL` 的**庭腿**按武装日 +5 交易日补 expiry(PLAN 1.6 · 返补写的 trigger_id).

    ## 病:永生腿(AUDIT-2026-09-02 · lane L3 F-04 尾段)

    `#1544` 603267(`research_court` · advisory · buy · **expiry / confirm 全 NULL** ·
    08-25 武装)到审计日仍 `armed`。三道出口对它**全部无效**:
      · `expire_stale` 的 `expiry IS NOT NULL` 把它跳过;
      · `disarm_orphan_protection_legs` 只撤 `arm_side='sell'`;
      · `court_dispose_plan` 只 disarm `playbook_id = 本单` 的腿,而它 playbook 为 NULL。
    ⇒ **没有任何机制能让它终态化**,它会一直挂在扫描面上,直到某天在一个早已不存在的
    前提上触发(#1548/#1552 就是同族腿真的触发到了执行卡上)。

    ## 🔴 为什么只补庭腿,不补所有 `expiry IS NULL`

    `position_guard`(移动止损)/ `kill_materialize`(论点 kill)产的腿**刻意不设 expiry**:
    kill 条件该与**持仓**同寿,给它一个日期反而会让保护在还持有时到期消失
    (`disarm_orphan_protection_legs` docstring 已论证过这一条,判据同源)。
    ⇒ 本函数按 `armed_by` 定域到庭腿:**它们的前提是一次裁决,而裁决有保鲜期**。
    现查(2026-09-02)`expiry IS NULL` 的活腿共 4 条:1 条庭腿(#1544)+ 3 条
    `kill_materialize` 持仓腿 —— 后者一条都不该动。

    ## 日期怎么算

    走 `trading_days.realize_deadline`(项目里交易日推算的**单一真相**,日历表覆盖不到时
    自己退自然日近似并标 basis)—— 不另写一份 +5td(铁律 36.3 / ISSUE-0815X)。
    补写动作按 DEC-164 #3 审计尾契约追进 `confirm`,卡面/台账读方都看得见它是补的。
    """
    from src.db.trading_days import realize_deadline

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trigger_id, code, armed_at::date AS armed_on, confirm "
            f"FROM trigger_ledger WHERE {LIVE_OR_PENDING_SQL} "
            "  AND expiry IS NULL AND armed_by = ANY(%s) "
            "ORDER BY trigger_id",
            (list(_COURT_ARMERS),),
        )
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return []
    try:
        today = date.fromisoformat(today_iso[:10])
    except ValueError:
        today = today_cn()
    done: list[int] = []
    for r in rows:
        base = r.get("armed_on") or today
        exp, basis = realize_deadline(conn, start=base, window_td=COURT_LEG_EXPIRY_TRADING_DAYS)
        if exp is None:  # 推不出日期就如实不补(下轮再试),绝不拿今天当到期日
            logger.warning(
                f"trigger_ledger · #{r['trigger_id']} {r['code']} expiry 补写失败(窗口推不出)"
            )
            continue
        note = f"[{today.isoformat()} expiry 补写={exp.isoformat()} 武装日+{COURT_LEG_EXPIRY_TRADING_DAYS}td/{basis} · PLAN 1.6 永生腿]"
        confirm_old = str(r.get("confirm") or "")
        new_confirm = (" · ".join(x for x in (confirm_old, note) if x))[:2000]
        conn.execute(
            "UPDATE trigger_ledger SET expiry = %s::date, confirm = %s WHERE trigger_id = %s",
            (exp.isoformat(), new_confirm, r["trigger_id"]),
        )
        done.append(int(r["trigger_id"]))
    if done:
        logger.warning(
            f"trigger_ledger · 永生腿补 expiry {len(done)} 条(PLAN 1.6):{done} "
            "—— 庭腿的前提是一次裁决,裁决有保鲜期"
        )
    return done


#: W5n 回修 R7(C11)/ 第二轮 S1(C13):「持有期保护腿」判据(**腿视角** SQL 片段 · 表别名 `t`):
#:   ① 只认 `status='armed'`(15:25 复位之后 · `pending_arm` 不豁免);
#:   ② 卖出方向 = `arm_side='sell'` 或腿型属卖出(`SELL_LEG_KINDS` · `kill_` 开头)—— 误标成 buy 的遗留止损腿也算;
#:   ③ below;④ 该票有未了结持仓(`closed_at IS NULL` ∧ 股数 > 0)且**腿的武装时刻不早于当前这段持仓的开仓时刻**
#:     (`holdings` 清仓再买回复用同一行:`cycle_opened_at` 在重开时置 now()、`first_added_at` 保留首次建仓 ⇒
#:     当前周期起点 = `COALESCE(cycle_opened_at, first_added_at)` · 上一段持仓遗留的旧价止损腿不豁免)。
#:   15:25 `close_trigger._held_sell_plan_sql` 是同一件事的单视角(②③④ 两句共用,不抄第二份)。
#: ② 卖出方向腿(表别名 `t`)
HELD_SELL_LEG_SQL = (
    "(t.arm_side = 'sell' OR t.leg IN ("
    + ", ".join(f"'{k}'" for k in sorted(SELL_LEG_KINDS))
    + ") OR left(COALESCE(t.leg, ''), 5) = 'kill_')"
)
HELD_CYCLE_ARM_LEAD_SQL = "interval '1 day'"
HELD_CURRENT_CYCLE_SQL = (
    "EXISTS (SELECT 1 FROM holdings h "
    "WHERE h.code = t.code AND h.closed_at IS NULL AND COALESCE(h.quantity_shares, 0) > 0 "
    f"AND t.armed_at >= COALESCE(h.cycle_opened_at, h.first_added_at) - {HELD_CYCLE_ARM_LEAD_SQL})"
)
#: ⑤ 只活一个执行窗的腿不算持有期保护腿(表别名 `t`)· 2026-11-23 集成评审(钱的路径 I-3)亲核补:
#:   19:05 隔夜低开腿 `overnight_stop`(`valid_window='t+1_auction'` · 只活次日竞价一档 · W0 行为表三)原来也满足 ①~④
#:   ⇒ 次日 16:20 被顺延、此后每天滚,一天的竞价止损成了常驻线(竞价扫描按 `valid_window` 读腿)。
#:   窗口腿(`t+1_auction` / `t+1_tail`)到期照常归档;持有期保护指盘中全程活着的那条止损腿。15:25 单视角同用这一句。
HELD_NOT_ONE_WINDOW_SQL = "COALESCE(t.valid_window, 'session') NOT IN ('t+1_auction', 't+1_tail')"
_HELD_PROTECTION_SQL = (
    f"t.status = 'armed' AND t.trigger_type = 'below' AND {HELD_SELL_LEG_SQL} "
    f"AND {HELD_NOT_ONE_WINDOW_SQL} AND {HELD_CURRENT_CYCLE_SQL}"
)


# rule:holding.protection_rolls_daily
def _roll_held_protection(
    cur: Any, *, cutoff_iso: str, inclusive: bool, target_iso: str, who: str
) -> set[str]:
    """持有期保护腿(`_HELD_PROTECTION_SQL`)到期日到了 `cutoff` ⇒ 顺延到 `target`,所属卖出侧出场单同步 · 返回动到的票码.

    `inclusive=True` ⇒ `expiry <= cutoff`(16:20 那一班:今天到期的也滚到下一个交易日);
    `inclusive=False` ⇒ `expiry < cutoff`(开盘前的补顺延:只滚已经过期的,滚到今天)。
    `held_over` 第一次写入记 `original_expiry` 与 `since`(只写一次),每次更新 `rolled_to`;
    `mechanical_checks` 不是 JSON 对象的行当空对象处理(不抛)。兑现承诺到期日 `decisions.realize_deadline` 不动。
    """
    from src.db.pending_rulings import (
        PLAN_SELL_SIDES,
    )  # 局部 import:pending_rulings → trade_plans → 本模块

    op = "<=" if inclusive else "<"
    cur.execute(
        "UPDATE trigger_ledger t SET expiry = %(nx)s::date, mechanical_checks = jsonb_set("
        "  CASE WHEN jsonb_typeof(t.mechanical_checks) = 'object' THEN t.mechanical_checks ELSE '{}'::jsonb END,"
        "  '{held_over}',"
        "  (CASE WHEN jsonb_typeof(t.mechanical_checks) = 'object'"
        "             AND jsonb_typeof(t.mechanical_checks -> 'held_over') = 'object'"
        "        THEN t.mechanical_checks -> 'held_over'"
        "        ELSE jsonb_build_object('original_expiry', t.expiry::text, 'since', %(d)s::text) END)"
        "  || jsonb_build_object('rolled_to', %(nx)s::text), true) "
        f"WHERE t.expiry IS NOT NULL AND t.expiry {op} %(d)s::date AND {_HELD_PROTECTION_SQL} "
        "RETURNING t.code, t.playbook_id",
        {"d": cutoff_iso, "nx": target_iso},
    )
    rolled = cur.fetchall()
    pids = sorted({str(r["playbook_id"]) for r in rolled if r.get("playbook_id")})
    if pids:
        cur.execute(
            "UPDATE trade_plans SET expiry = %(nx)s::date, updated_at = now() "
            f"WHERE plan_id = ANY(%(p)s::uuid[]) AND expiry {op} %(d)s::date AND side = ANY(%(s)s)",
            {"nx": target_iso, "p": pids, "d": cutoff_iso, "s": list(PLAN_SELL_SIDES)},
        )
    if rolled:
        logger.info(
            f"{who} · 持有期保护腿顺延 {len(rolled)} 条 → {target_iso}(C13 · 出场单同步 {len(pids)} 张)"
        )
    return {str(r["code"]) for r in rolled}


# rule:holding.protection_rolls_daily
@transactional(operation="trigger_ledger_roll_held_protection_catchup")
def roll_held_protection_catchup(conn: psycopg.Connection[Any], *, today_iso: str) -> list[str]:
    """开盘前的补顺延(接缝批 2026-11-23 · C13 的兜底):持有期保护腿的到期日**已经早于今天** ⇒ 顺延到今天 · 返回动到的票码.

    为什么要有:逐日顺延靠 16:20 那一班;某个交易日它没跑(机器睡了 / 进程停了 —— 漏跑检测只推卡不补跑),
    当天到期的保护腿次日 `expiry < 今天`,到价扫描整天不认它(`trigger_scan_job._trigger_matches`),要到次日 16:20 才滚回来。
    本函数在开盘前把这种腿滚到今天,让它今天盘中照常响;今天 16:20 那一班再照常滚到下一个交易日。
    只动「已过期还 armed」的持有期保护腿 —— 16:20 正常跑过的日子这里没有行可动(幂等)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        codes = _roll_held_protection(
            cur,
            cutoff_iso=today_iso,
            inclusive=False,
            target_iso=today_iso,
            who="roll_held_protection_catchup",
        )
    for code in sorted(codes):
        sync_mirror(conn, code)
    if codes:
        logger.warning(
            f"roll_held_protection_catchup · {sorted(codes)} 的保护腿到期日早于今天还 armed ⇒ 已顺延到 {today_iso}"
            "(昨天 16:20 那一班没跑成?)"
        )
    return sorted(codes)


# rule:holding.protection_rolls_daily
@transactional(operation="trigger_ledger_expire_stale")
def expire_stale(conn: psycopg.Connection[Any], *, today_iso: str) -> list[str]:
    """armed 且 **expiry ≤ today** → expired(归档不删)· 返受影响 code 列表(供镜像同步)· B6.

    🔴 W5n S1(C13)例外:持有期保护腿(`_HELD_PROTECTION_SQL`)不归档,`expiry` 顺延到下一个交易日(见函数体)。

    🔴 **边界是 `<=` 不是 `<`(AUDIT-2026-08-31 A-14 治本)**。

    唯一调用方 `job_trigger_ledger_lifecycle` 跑在 **16:20 收盘之后** ——
    此刻「有效期至 D」的腿在 D 这一天已经用完了,它就该归档。
    原判据 `expiry < today` 让它**活到次日 16:20**,于是**整整一个交易日**里
    台账与卡面都显示它 `armed / executable`,而它已经死了。
    实测:002458 `#1479` expiry 2026-08-28,08-31 仍 armed,并被当天盘前卡列进「买入侧 3 张」。
    (⚠️ 不是误触发风险 —— `trigger_scan_job` 自己会跳过 `expiry < today` 的腿;
     是**台账说谎**,而人照台账做决定。)

    ⚠️ **本函数的语义绑定「收盘后调用」**:若将来出现盘中调用方,`<=` 会当天就杀掉当天还有效的腿
    ⇒ 那时必须改成显式传 as_of 语义,不能直接复用。守卫 `test_expire_stale_boundary` 钉住这一点。

    🔴 2026-09-02 · PLAN 1.6 / DEC-210:先补 `expiry IS NULL` 的庭腿(见
    `backfill_court_leg_expiry`),再跑到期扫描 —— 否则「无 expiry」这条路径永远绕过本函数。
    """
    backfill_court_leg_expiry(conn, today_iso=today_iso)
    with conn.cursor(row_factory=dict_row) as cur:
        # 🔴 W5n 回修 R7(C11)→ 第二轮 S1(主会话裁定 C13 · 逐日顺延):持有期保护腿(判据 `_HELD_PROTECTION_SQL`)
        #    ∧ `expiry <= 今天` ⇒ 不归档,`expiry` 顺延到下一个交易日 —— 所有按 `expiry >= 今天` 认活腿的读方(到价扫描 ·
        #    换单带保护腿 · 止损收紧 · position_guard · 看板)不用另认一种「活着」。`held_over` 第一次写入记 `original_expiry`
        #    与 `since`(只写一次),每次顺延更新 `rolled_to`;`mechanical_checks` 不是 JSON 对象的行当空对象处理(不抛)。
        #    所属卖出侧出场单 `expiry <= 今天` ⇒ 同步顺延到同一天(腿与单寿命合一)。兑现承诺到期日
        #    `decisions.realize_deadline` 不动 ——「到期没人裁」照旧靠它进必办。兑现腿(above)/ 无持仓 / 上一段持仓的腿 /
        #    `pending_arm` / 买入观察腿照旧到期。
        from datetime import date as _date

        _next = _add_trading_days(_date.fromisoformat(today_iso), 1, conn).isoformat()
        _rolled_codes = _roll_held_protection(
            cur, cutoff_iso=today_iso, inclusive=True, target_iso=_next, who="expire_stale"
        )
        cur.execute(
            "UPDATE trigger_ledger t SET status = 'expired' "
            f"WHERE t.{LIVE_OR_PENDING_SQL} AND t.expiry IS NOT NULL AND t.expiry <= %(d)s::date "
            "RETURNING code, playbook_id",
            {"d": today_iso},
        )
        rows = cur.fetchall()
        codes = sorted({str(r["code"]) for r in rows})
        pids = [r["playbook_id"] for r in rows if r.get("playbook_id")]
    # 🔴 2026-10-09(矩阵 G4):腿到期后问一句「这张单还有活腿吗」—— 原来只有撤防(`disarm`)才联动,
    #   到期 / 撤孤儿保护腿不联动 ⇒ 腿死了单还 armed(`dead_leg_live_plan` 次晚才报)。
    if pids:
        _settle_plans_after_leg_terminal(
            conn, pids, reason="名下台账腿 16:20 到期归档(expire_stale)"
        )
    for code in sorted(set(codes) | _rolled_codes):  # 顺延的腿也同步镜像(扫描面读镜像里的 expiry)
        sync_mirror(conn, code)
    return codes


def disarm_orphan_protection_legs(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    """清仓后仍挂着的**持仓保护腿** → disarmed(ISSUE-0815Q(b) 真缺口 · 2026-08-16).

    ## 为什么 `expiry IS NULL` 本身不是缺陷

    `position_guard`(移动止损)/ `kill_materialize`(论点 kill)产的腿**刻意不设 expiry** ——
    kill 条件该与持仓同寿,给它一个日期反而会让保护在还持有时到期消失。
    `expire_stale` 里那句 `expiry IS NOT NULL` 就是为了避开它们,是对的。

    ## 真缺口:没有「清仓 → 撤防」这一头

    ⇒ 仓平了,这些腿**永远留在 armed**:既不会到期(无 expiry)、也没有任何钩子撤它们。
    实证形态 `_watch_codes` docstring 记过:XXXXXX / XXXXXX 两票 08-06 清仓后腿仍活着,
    把已清仓的票一直拉在监控集里。**它不报错,只是永远在那儿**,直到某天在一个
    早已不存在的前提上触发。

    ## 🔴 只撤卖出侧,买入侧一个字不动

    买入侧腿挂在无持仓票上是**正常且必要**的(XXXXXX 早已清仓,现在挂着 executable 进场腿)。
    一刀切会直接漏机会 —— 与 `_watch_codes` 收窄时的同一条判据,理由也同一条:
    **卖出侧的前提是「有仓」,买入侧的前提恰恰是「没仓」。**
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger t SET status = 'disarmed', "
            "    disarm_reason = '清仓后孤儿保护腿(无 expiry · 前提已消失)· ISSUE-0815Q(b)' "
            f"WHERE {LIVE_OR_PENDING_SQL} "
            "  AND t.expiry IS NULL "
            "  AND t.arm_side = 'sell' "
            "  AND NOT EXISTS (SELECT 1 FROM holdings h "
            "                   WHERE h.code = t.code AND h.closed_at IS NULL) "
            "RETURNING trigger_id, code, armed_by, playbook_id",
            (),
        )
        rows = [dict(r) for r in cur.fetchall()]
    # 2026-10-09(矩阵 G4):撤掉的若是预案腿,问一句「这张单还有活腿吗」(与 `disarm` 同一条联动)
    _pids = [r["playbook_id"] for r in rows if r.get("playbook_id")]
    if _pids:
        _settle_plans_after_leg_terminal(conn, _pids, reason="清仓后孤儿保护腿撤防(ISSUE-0815Q(b))")
    for code in sorted({str(r["code"]) for r in rows}):
        sync_mirror(conn, code)
    if rows:
        logger.warning(
            f"trigger_ledger · 撤防 {len(rows)} 条清仓后孤儿保护腿:"
            + "、".join(f"#{r['trigger_id']}({r['code']}/{r['armed_by']})" for r in rows)
        )
    return rows


#: 清仓即关腿的对象:这只票名下还活着的**卖出侧**腿(armed / pending_arm · 卖出方向 / 卖出腿型 / `kill_` / 只产卖出腿的写方 ·
#:   观察档保护腿也算)· 买入侧观察腿(研究票点火腿)不关 —— 买入侧的前提恰恰是「没仓」(`disarm_orphan_protection_legs` 同一条理由)
_SQL_CLOSE_CANDIDATES = (
    "SELECT t.trigger_id, t.leg, t.armed_by, t.status, t.tier, t.value, t.playbook_id::text AS playbook_id "
    "FROM trigger_ledger t "
    f"WHERE t.code = %(c)s AND t.{LIVE_OR_PENDING_SQL} AND ("
    "  t.arm_side = 'sell' OR t.leg = ANY(%(sell_legs)s) OR left(COALESCE(t.leg, ''), 5) = 'kill_'"
    "  OR t.armed_by = ANY(%(sell_armers)s)"
    ") ORDER BY t.trigger_id"
)


# rule:holding.protection_rolls_daily
def close_legs_on_position_closed(
    conn: psycopg.Connection[Any], *, code: str, reason: str = POSITION_CLOSED_REASON
) -> list[dict[str, Any]]:
    """一只票的持仓归零那一刻(卖出成交把股数卖光 · 同一事务)关掉它名下全部还活着的卖出腿 · 返回关了的腿(派工单 C 组 C4 · #1308).

    - 先核「此刻确实没有仓」(任一账户还有未平且股数 > 0 的行 ⇒ 一条都不关 · 返空):破坏性操作只在前提成立时做;
    - 先列出要关的是什么(`_SQL_CLOSE_CANDIDATES`)再按这张名单关:活腿(armed / pending_arm)⇒ `disarmed`
      (`disarm_reason` = `position_closed`)· 名单外的一条不碰;
    - 已开火、还没处置的那条(这次卖出就是它引起的)不在这里盖章:提交之后成交连预案(`_link_fill_to_plan`)按成交消耗它
      (`fill:` 章 · 单 → executed);连不上的由 15:25 清扫 ① 盖章,单由持仓清零收口(`plan_survival.settle_premise_gone`)置否决、不复位;
      出场单本身也不在这里收口(先收口会让提交之后的成交连不上单 ⇒ 误进 `execution_unlinked` 必办);
    - 同一事务(调用方 = 卖出成交记账)⇒ 任何一步抛错整笔回滚,关腿面不越过已处理的范围;之后任何扫描路
      (候选池镜像 · 持仓 · 孤儿腿 `list_armed_orphans`)都不再让它开火。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT 1 FROM holdings WHERE code = %s AND closed_at IS NULL "
            "AND COALESCE(quantity_shares, 0) > 0 LIMIT 1",
            (code,),
        )
        if cur.fetchone() is not None:
            return []
        cur.execute(
            _SQL_CLOSE_CANDIDATES,
            {
                "c": code,
                "sell_legs": sorted(SELL_LEG_KINDS),
                "sell_armers": sorted(SELL_ONLY_ARMERS),
            },
        )
        cands = [dict(r) for r in cur.fetchall()]
    if not cands:
        return []
    ids = [int(r["trigger_id"]) for r in cands]
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger SET status = 'disarmed', disarm_reason = %(r)s "
            f"WHERE trigger_id = ANY(%(ids)s) AND {LIVE_OR_PENDING_SQL} "
            "RETURNING trigger_id, leg, armed_by, playbook_id::text AS playbook_id",
            {"r": reason, "ids": ids},
        )
        closed = [{**dict(r), "how": "disarmed"} for r in cur.fetchall()]
    sync_mirror(conn, code)
    if closed:
        logger.info(
            f"trigger_ledger · {code} 清仓即关腿 {len(closed)} 条:"
            + "、".join(f"#{r['trigger_id']}({r.get('leg') or r.get('armed_by')})" for r in closed)
        )
    return closed


def list_ledger(
    *,
    status: str | None = None,
    code: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """台账读侧(holdings_read list_trigger_ledger / dashboard 渲染共用)· 独立会话."""
    clauses = ["1=1"]
    params: dict[str, Any] = {"limit": max(1, min(int(limit), 1000))}
    if status:
        clauses.append("status = %(status)s")
        params["status"] = status
    if code:
        clauses.append("code = %(code)s")
        params["code"] = code
    sql = (
        "SELECT trigger_id, code, trigger_type, value, confirm, expiry, action_on_fire, "
        "armed_by, armed_at, status, fired_at, fired_price, disposed_at, disposed_action, "
        "disarm_reason, superseded_by, source_decision_id, "
        # DEC-163 批 3 · 读方补列(交接 §2.1:执行包 6 列此前不出读侧 = executable 语义黑箱)
        "tier, suggested_position_pct, stop_price, valid_window, mechanical_checks, track, "
        "(expiry - CURRENT_DATE) AS days_to_expiry, arm_side "
        f"FROM trigger_ledger WHERE {' AND '.join(clauses)} "
        # 临期 executable 卖腿置顶(与 fired-未处置红区同级 · 二者都是「今天必须有人处置」)
        "ORDER BY (status = 'fired') DESC, "
        "(status = 'armed' AND tier = 'executable' AND arm_side = 'sell' "
        " AND expiry IS NOT NULL AND expiry - CURRENT_DATE <= 2) DESC, "
        "armed_at DESC, trigger_id DESC "
        "LIMIT %(limit)s"
    )
    try:
        # 2026-07-19 P0-1 · cursor 级 dict_row(统一收口 · pool 连接上幂等)
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读侧降级不冒泡(红线9 · 调用方各自兜底)
        logger.warning(f"trigger_ledger.list_ledger failed · {type(e).__name__}: {e}")
        return []


def list_fired_undisposed(
    *, fired_on: str | None = None, older_than_days: int | None = None
) -> list[dict[str, Any]]:
    """fired 且未处置的行(B4 postflight 硬闸 / B6 >7 天升级告警共用)· 独立会话.

    fired_on='YYYY-MM-DD' → 当日 fired;older_than_days=N → fired 已超 N 天仍未处置。
    """
    clauses = ["status = 'fired'", "disposed_at IS NULL"]
    params: dict[str, Any] = {}
    if fired_on:
        clauses.append("fired_at::date = %(fired_on)s::date")
        params["fired_on"] = fired_on
    if older_than_days is not None:
        clauses.append("fired_at < now() - make_interval(days => %(days)s)")
        params["days"] = int(older_than_days)
    sql = (
        "SELECT trigger_id, code, trigger_type, value, confirm, expiry, action_on_fire, "
        "armed_by, armed_at, fired_at, fired_price, tier "  # DEC-161 B5 · tier 供 3d/1d 分级陈化
        f"FROM trigger_ledger WHERE {' AND '.join(clauses)} ORDER BY fired_at"
    )
    try:
        # 2026-07-19 P0-1 · cursor 级 dict_row(统一收口 · pool 连接上幂等)
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"trigger_ledger.list_fired_undisposed failed · {type(e).__name__}: {e}")
        return []


def adopt_legacy_mirror_items(conn: psycopg.Connection[Any]) -> int:
    """收养过渡窗 JSONB-only 触发器(无 trigger_id 的镜像项)进台账 · 返收养条数.

    ⚠️ 铁律 35 错位窗补丁(DEC-158 B9):Cowork app 重启激活新 MCP 代码前,旧版
    record_decision 仍整组写 candidate_pool.armed_triggers(不落台账)。若不收养,
    任何 sync_mirror 重建都会把这些触发器丢掉。每日 lifecycle 收养一次;app 重启后
    新写全走台账 · 本函数自然归零。
    ⚠️ DEC-164 退役评估(2026-07-12 批 3 收口):真核 JSONB-only 残留 = 0(已自然归零)·
    但 DEC-163 批 4/5 仍有 ≥2 次 app 重启部署窗 · 本函数是错位窗唯一安全网(幂等 ·
    每日空转成本 ≈0)→ **裁定保留** · 退役推迟到 DEC-163 全批收口后再评估。
    ⚠️ DEC-163 批 5 终评(2026-07-12 全批收口):**钦定保留为部署窗常备安全网 · 不再列
    退役候审** —— 铁律 35 部署窗(app 重启)随任何后续 DEC 持续存在 · 错位窗风险恒在 ·
    幂等空转成本 ≈0 · 删码收益(~80 行)与安全网价值不对称。详 DEC-164 §2 终评注。

    收养规则:镜像项无 trigger_id 且台账无同身份 (code, armed_by|unknown, type) armed 行
    → upsert 进台账(带 fired_at 的按 fired 收养);已有同身份 armed 行 = 台账为权威 · 跳过。

    ⚠️ 孪生防重复三规则(2026-07-05 大排查 P1 治本 · 0090 回灌后镜像未重建实证):
    ① 镜像 fired 项 + 台账同身份 fired 行 = 0090 回灌孪生 → 跳过(否则 fired 45→~89 翻倍)
    ② 镜像项已过期(expiry < 北京今天)且台账有同身份任意行 → 跳过(否则终态行复活)
    ③ 所有 skip 分支也进 touched → sync_mirror 重建(治陈旧镜像旧价错 fire · XXXXXX 向量);
       未过期 + 无孪生的错位窗真触发器仍收养(铁律 35 语义不回归 · 测试守护)。
    """
    today_iso = today_cn().isoformat()
    # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :945)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, armed_triggers FROM candidate_pool "
            "WHERE armed_triggers IS NOT NULL AND jsonb_typeof(armed_triggers) = 'array'"
        )
        rows = [dict(r) for r in cur.fetchall()]
    adopted = 0
    touched: set[str] = set()
    for row in rows:
        code = str(row["code"])
        for item in row.get("armed_triggers") or []:
            if not isinstance(item, dict) or item.get("trigger_id") is not None:
                continue
            armed_by = str(item.get("armed_by") or "unknown")
            ttype = str(item.get("type") or "event")
            if ttype not in _VALID_TYPES:
                ttype = "event"
            # 2026-07-19 P0-1 · cursor 级 dict_row(防御面 :962)
            with conn.cursor(row_factory=dict_row) as chk:
                chk.execute(
                    "SELECT status, count(*) AS n FROM trigger_ledger WHERE code=%s "
                    "AND armed_by=%s AND trigger_type=%s GROUP BY status",
                    (code, armed_by, ttype),
                )
                twin_status = {str(r["status"]): int(r["n"]) for r in chk.fetchall()}
            if twin_status.get("armed"):
                touched.add(code)  # 台账权威 · 重建镜像替换陈旧项(规则③)
                continue
            if item.get("fired_at") and twin_status.get("fired"):
                touched.add(code)  # 规则① · 0090 回灌 fired 孪生
                continue
            item_expiry = str(item.get("expiry"))[:10] if item.get("expiry") else None
            if not item.get("fired_at") and item_expiry and item_expiry < today_iso and twin_status:
                touched.add(code)  # 规则② · 已过期且台账有同身份历史 = 权威
                continue
            raw_value = item.get("value")
            value = _num(raw_value)
            confirm = item.get("confirm")
            if raw_value is not None and value is None:
                confirm = " · ".join(x for x in (f"event:{raw_value}", confirm) if x)
            tid = _arm_one(
                conn,
                code=code,
                trigger_type=ttype,
                value=value,
                confirm=confirm,
                expiry=(str(item.get("expiry"))[:10] if item.get("expiry") else None),
                action_on_fire=item.get("action_on_fire"),
                armed_by=armed_by,
                armed_at=_iso(item.get("armed_at")),
            )
            if item.get("fired_at"):
                mark_fired(
                    conn,
                    trigger_id=tid,
                    fired_price=_num(item.get("fired_price")),
                    fired_at=_iso(item.get("fired_at")),
                    promote_plan=False,  # 历史回灌:过去的 fire 不改今天的单
                )
            adopted += 1
            touched.add(code)
    for code in sorted(touched):
        sync_mirror(conn, code)
    return adopted


# DEC-158 B4 · fired 未处置快照(文件桥:沙箱 postflight 纯 stdlib 连不上 PG · 读此文件对账)
_SNAPSHOT_PATH = (
    Path(__file__).resolve().parents[2] / "var" / "outputs" / "trigger_fired_undisposed.json"
)


def export_fired_undisposed_snapshot() -> int:
    """fired 未处置全量 → var/outputs/trigger_fired_undisposed.json(B4 postflight 文件桥).

    写方:trigger_scan(每 5 分钟)/ trigger_ledger_lifecycle(16:20)/ manage_trigger dispose
    (处置后立即刷新 · postflight 不误伤已处置)。返条数 · 失败不冒泡(读方按缺失跳过 + watchdog 管)。

    ⚠️ pytest 哨兵护栏:测试跑集成用例会调本函数 · 但本机 = 生产机 · 测试库数据绝不许
    覆盖生产 var/outputs 快照(同 conftest push_card 护栏范式)→ 测试期直接跳过。
    """
    import os as _os

    from src.db.db_safety import PYTEST_RUN_ENV

    if _os.environ.get(PYTEST_RUN_ENV) == "1":
        return -1
    try:
        items = list_fired_undisposed()
        payload = {
            "generated_at": now_cn().isoformat(timespec="seconds"),
            "date": now_cn().date().isoformat(),
            "items": [
                {
                    "trigger_id": r["trigger_id"],
                    "code": r["code"],
                    "trigger_type": r["trigger_type"],
                    "value": _num(r.get("value")),
                    "fired_at": _iso(r.get("fired_at")),
                    "fired_price": _num(r.get("fired_price")),
                    "armed_by": r.get("armed_by"),
                    "action_on_fire": r.get("action_on_fire"),
                    # DEC-163 批 3 · fired 快照补 tier(postflight 对账辨 executable 机器直通
                    # / advisory 处置两条线 · 交接 §2.1「fired 快照无 tier」)
                    "tier": r.get("tier"),
                }
                for r in items
            ],
        }
        _SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        _SNAPSHOT_PATH.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        return len(items)
    except Exception as e:  # noqa: BLE001 · 快照失败不阻塞主流程(postflight 按缺失跳过)
        logger.warning(f"trigger_ledger.export_fired_undisposed_snapshot failed · {e}")
        return -1


#: 🔴 集成评审 I-6(2026-11-23 · 契约哲学 3「止损盘中只收紧」):交易日北京这一段里,持有期保护腿(`_HELD_PROTECTION_SQL`)
#:   经 MCP 工具(`manage_trigger` · `review_trade_plan(court_dispose)`)放松 ⇒ 拒;收紧 · 非交易时段 · 别的腿 · 机器自己的路径不受影响
INTRADAY_TIGHTEN_ONLY_WINDOW: tuple[str, str] = ("09:15", "15:00")
LOOSEN_REFUSED = "止损盘中只收紧;要放松等夜里持仓法庭"


def held_protection_leg(conn: Any, trigger_id: int) -> dict[str, Any] | None:
    """这条腿是不是持仓的卖出侧向下保护腿(判据 = `_HELD_PROTECTION_SQL` · 不抄第二份)⇒ {trigger_id, code, value, expiry} | None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT t.trigger_id, t.code, t.value, t.expiry, t.suggested_position_pct FROM trigger_ledger t "
            f"WHERE t.trigger_id = %s AND {_HELD_PROTECTION_SQL}",
            (int(trigger_id),),
        )
        return cur.fetchone()


def in_tighten_only_window(now: datetime) -> bool:
    from src.core import time_utils as tu

    t = now.astimezone(tu._CN_TZ)
    lo, hi = INTRADAY_TIGHTEN_ONLY_WINDOW
    return tu.trading_day_or_none(t.date()) is not False and lo <= t.strftime("%H:%M") <= hi


def intraday_loosen_problem(
    conn: Any,
    *,
    trigger_id: int,
    operation: str,
    now: datetime,
    new_value: float | None = None,
    new_expiry: Any = None,
    hint: str = "用户明确坚持 ⇒ 带 user_insist={user_words, desk_view} 重交",
) -> str | None:
    """盘中对持仓保护腿的放松 ⇒ 拒收那一句(末尾带指路 `hint`);不是放松 / 不在窗口 / 不是持仓保护腿 ⇒ None.

    放松 = 撤腿(`disarm` · 人裁 dispose 撤防)· 线往下调(`update_price` 新值 < 现值)· 到期日缩到今天或更早(`update_expiry`)。"""
    if not in_tighten_only_window(now):
        return None
    leg = held_protection_leg(conn, trigger_id)
    if leg is None:
        return None
    today = now.date()
    loosen = None
    if operation in ("disarm", "court_dispose"):
        loosen = "撤掉这条止损腿"
    elif operation == "update_price" and new_value is not None and leg.get("value") is not None:
        if float(new_value) < float(leg["value"]):
            loosen = f"止损线往下调 {float(leg['value']):g} → {float(new_value):g}"
    elif operation == "update_position_pct" and new_value is not None:
        cur_pct = leg.get("suggested_position_pct")
        if cur_pct is not None and float(new_value) < float(cur_pct) - 1e-9:
            loosen = f"卖出比例调小 {float(cur_pct):g} → {float(new_value):g}"
    elif operation == "update_expiry" and new_expiry is not None:
        try:
            ne = date.fromisoformat(str(new_expiry)[:10])
        except ValueError:
            ne = None
        if ne is not None and ne <= today:
            loosen = f"到期日缩到 {ne}"
    if loosen is None:
        return None
    lo, hi = INTRADAY_TIGHTEN_ONLY_WINDOW
    return (
        f"{LOOSEN_REFUSED}(交易日 {lo} ~ {hi} · 持仓 {leg.get('code')} 的保护腿 #{leg.get('trigger_id')} "
        f"现线 {leg.get('value')} · 请求:{loosen});收紧(线上调 / 换一条更紧的止损腿)照做;{hint}"
    )


def remaining_protection_text(conn: Any, code: str) -> str:
    """撤 / 放松之后本仓下方还剩什么:这只票还 armed 的持有期保护腿逐条(腿号 · 线)· 一条都没有 ⇒ 照实说."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT t.trigger_id, t.value FROM trigger_ledger t "
            f"WHERE t.code = %s AND {_HELD_PROTECTION_SQL} ORDER BY t.value DESC NULLS LAST",
            (str(code),),
        )
        rows = cur.fetchall()
    if not rows:
        return f"本仓 {code} 下方已没有 armed 的保护腿(只剩快核底线与夜里持仓法庭)"
    return f"本仓 {code} 下方还剩保护腿:" + " · ".join(
        f"#{r['trigger_id']} 线 {r['value']}" for r in rows
    )


def note_user_loosen(
    conn: Any, *, trigger_id: int, what: str, readings: dict[str, str], now: datetime
) -> None:
    """用户坚持放松这条腿 ⇒ 留痕进这条腿的 `confirm`(原线 / 新线或撤 · 他的原话 · 执行官的建议 · 时刻)."""
    from src.core import time_utils as tu

    note = (  # 时刻按北京印(本机是本地时钟 · 不带时区的 astimezone() 会印成本机时间)
        f"[{now.astimezone(tu._CN_TZ).strftime('%Y-%m-%d %H:%M')}用户坚持放松:{what} · 原话:{readings.get('user_words')} · "
        f"执行官建议:{readings.get('desk_view')}]"
    )
    conn.execute(
        "UPDATE trigger_ledger SET confirm = concat_ws(' ', confirm, %s::text) WHERE trigger_id = %s",
        (note, int(trigger_id)),
    )


__all__ = [
    "INTRADAY_TIGHTEN_ONLY_WINDOW",
    "LOOSEN_REFUSED",
    "held_protection_leg",
    "in_tighten_only_window",
    "intraday_loosen_problem",
    "note_user_loosen",
    "remaining_protection_text",
    "SELL_LEG_KINDS",
    "SELL_ONLY_ARMERS",
    "LegSideVerdict",
    "judge_leg_side",
    "disarm_orphan_protection_legs",
    "adopt_legacy_mirror_items",
    "arm_from_jsonb",
    "disarm",
    "expire_stale",
    "export_fired_undisposed_snapshot",
    "list_armed_for_holdings",
    "list_armed_orphans",
    "list_fired_undisposed",
    "list_ledger",
    "list_multi_armer_conflicts",
    "list_orphan_armed_buyside",
    "mark_disposed",
    "mark_fired",
    "mc_trigger_price_sync_sql",
    "raise_armed_value",
    "replace_for_armer",
    "sync_mirror",
    "update_armed_field",
]
