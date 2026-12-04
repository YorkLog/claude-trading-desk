"""trade_plans 预案聚合头 PG 访问层(DEC-171 批2 · P0-1 合成案)

⚠️ DEC-171 钦定(2026-08-01)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/redesign-2026-08/PROPOSAL.md §4.1 P0-1 + design_B §6 + review_R1 §3

契约(全部 R1/preflight 钦定,勿凭感觉改):
1. **upsert 冲突语义(R1 §3 行2 钦定)**:UNIQUE(trade_date,account_id,code,side) 命中时
   现存 status ∈ ('provisional','born') → 覆盖更新(relay 重跑合法);已非 born(哨兵/
   扳机动过)→ 拒绝并 WARNING(防 relay 用旧裁决覆盖已 armed 预案)。
2. **→executed 仅机械口(preflight §4.5 ⑧ · phantom 防护)**:actor 白名单 enforce,
   LLM 会话永远不许直标 executed —— 否则 phantom 从 holdings 换壳到 trade_plans 复活。
3. **卖出预案 fail-open(R1 §6 P0-2)**:sell/reduce 侧初始 status 允许直接 'armed'
   (20:30 研究会即武装,哨兵只有撤销权无激活义务;哨兵断流日卖出保护不真空)。
4. **veto 词表 = overnight_* 四类(R1 矛盾 #2 裁定)**:MCP 层 enforce 前缀,本层存 TEXT。
5. 行访问 cursor 级 dict_row 收口(铁律 26 对偶条款:本模块将被 MCP tuple conn 与
   scheduler dict_row pool 双端消费)。
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any

from psycopg.rows import dict_row, tuple_row

from src.core.logging import get_logger
from src.db.trigger_ledger import LIVE_OR_PENDING_SQL, PLAN_ARMING_ACTORS

logger = get_logger("db")

_VALID_SIDES = ("buy", "add", "sell", "reduce")
_VALID_ORIGINS = (
    "position_court",
    "opportunity_court",
    "endgame_plan",
    "sentinel_fallback",
    "user_adhoc",
)
_VALID_TRACKS = ("core", "swing", "t1")
# 初始态:armed(卖出 fail-open)· 🪦 provisional(轻档案待哨兵核)/ born(买入常规)DEC-338 起不再有新行
#   (W5n 第 7 组:买入预案退场 · 状态定义留着读历史行 —— 活态集 / 迁移起点集照旧认它们,入口关掉)
_VALID_INITIAL_STATUS = ("armed",)
_RETIRED_INITIAL_STATUS = ("provisional", "born")
_OVERWRITABLE_STATUS = ("provisional", "born")
#: 买入侧预案写口退场的指路句(DEC-338 · W5n 第 7 组 · 与 `trade_plan_tools.BUY_SIDE_RETIRED_MSG` 同一件事的共用层那一道)
BUY_SIDE_PLAN_RETIRED_MSG = (
    "买入侧预案(side=buy / add)已退役(DEC-338 起退场:夜里不再出买单)—— `upsert_plan` 不再落买入侧新行;"
    "买入只有执行官白天的指令一条路(`record_decision` · reason_class='desk_entry' · 恐慌日的宽基也是 · 当天尾盘按逆向账买)"
)

TERMINAL_STATUS: tuple[str, ...] = (
    "expired",
    "executed",
    "vetoed",
    "unchecked",
    "expired_recourt_pending",
)

#: 终态集的 SQL 片段(`status NOT IN (...)` 用)· 🔴 **四处消费方共用这一份**:
#: `ON CONFLICT` 谓词(必须与索引 `uq_trade_plans_live_identity` 逐字同源)/
#: `trigger_ledger.has_live_plan` / `close_trigger` 两处。
#: 加状态值时只改上面那个元组 —— 此前四处各写一遍字符串,漏一处的表现是
#: **某类单静默占席位**(不报错、不变红)。
TERMINAL_STATUS_SQL_IN: str = ", ".join(f"'{s}'" for s in TERMINAL_STATUS)
#: 活态 = 非终态(读方用 · 别再各处硬写状态串)
LIVE_STATUS: tuple[str, ...] = ("provisional", "born", "armed", "triggered", "partial")
#: 落到 `partial` 单上即收为 `executed` 的终态申请(矩阵 G13 · `transition_plan` 前置分支)
_PARTIAL_SETTLES_AS_EXECUTED: tuple[str, ...] = ("expired", "vetoed", "expired_recourt_pending")

#: 日终复位专属 actor(DEC-211 §1.2 · `triggered → armed`)· 与 `PLAN_ARMING_ACTORS` **正交**。
#: 它不是「放行方」也不是「造腿方」—— 它做的是**收盘核对**:响过一次、当日没成交、
#: 单还没到期 ⇒ 把腿放回去等下一次。放行权(born→armed)一格都不给它。
_EOD_RESET_ACTORS: tuple[str, ...] = ("eod_sweep",)

# 状态迁移白名单:to_status → **一组规则**,每条规则 = (合法 from 集, 合法 actor 集)
# preflight §4.5 ⑧:→executed/partial 仅机械口;→triggered 仅三扳机;→vetoed/armed 仅哨兵。
#
# 🔴 **为什么是「一组规则」而不是一对 (from集, actor集)**(2026-09-02 · DEC-211 §1.2 改)
#
# 一对的写法把 from 与 actor 变成**笛卡尔积**:表里每多一个 from、每多一个 actor,
# 就自动多开出一批**谁也没裁过的边**。DEC-211 要加的 `triggered → armed`(日终复位 ·
# actor `eod_sweep`)如果并进 `armed` 那一对里,一次就白送两条:
#   ① `eod_sweep` 能把 `born` 直接推 `armed` = **绕过哨兵 fail-closed**
#      (「买入侧预案初始 status 不允许 armed,须经哨兵放行」是 DEC-171 的核心闸 · 夜里买入预案与哨兵放行已随 DEC-338 退役);
#   ② 任何放行方(哨兵 / t_plan_job)能把 `triggered` 拉回 `armed` = 绕过「当日无成交」判据。
# 两条现在都没有调用方 —— 但**白名单写得比真实权限宽,就是下一个人会踩的坑**
# (2026-09-01 `t_plan_job` 全崩正是「白名单与真实权限不一致」的同型)。
# ⇒ 复位单独一条规则,from 集恒 = ('triggered',),actor 集恒 = ('eod_sweep',)。
_TRANSITIONS: dict[str, tuple[tuple[tuple[str, ...], tuple[str, ...]], ...]] = {
    "armed": (
        (
            ("provisional", "born"),
            # 🔴 PLAN 1.1 / DEC-210:这里**不许再抄一份 actor 名单**。真源是
            # `trigger_ledger.PLAN_ARMING_ACTORS`(那边还钉了「造腿方 vs 只放行方」的分类)。
            # 抄一份的代价实测过:v6 组T 把 `t_plan_job` 加在这里、没加进 armer 白名单 ⇒
            # 06:40 每天走到 `_arm_one` 硬拒,2026-09-01 起做T 落腿 0。
            # t_plan_job 为什么要自放行:常规放行方哨兵跑在 06:15,早于 t_plan_job(06:40)⇒
            # 它当日产的腿没有任何机制会 arm,而做T 腿 expiry=当日 ⇒ 会静默作废(旧 spec
            # ISSUE-43 收编的同一时序理由,宿主机械化随迁)。只许 arm 自己本次产的腿,
            # 授权链在 T_GRANT(裁决庭)—— 非无闸放行。
            PLAN_ARMING_ACTORS,
        ),
        (("triggered",), _EOD_RESET_ACTORS),
    ),
    "vetoed": (
        (
            ("provisional", "born", "armed", "triggered"),
            # DEC-283:上午场同为执行官(`playbook_abandon:` 按剧本当场放弃 · 买入放弃已随 DEC-338 退役)
            ("overnight_sentinel", "plan_sweep", "endgame_plan", "endgame_plan_am"),
        ),
    ),
    # 🔴 2026-10-09:`trigger_ledger` = 唯一开火函数 `mark_fired` 内的翻单(台账腿 executable ∧ 有 playbook_id);
    #    `auction_trigger` / `close_trigger` 仍各自翻**只住 plan.legs 的窗口腿**(那些腿不经过台账)。
    "triggered": (
        (("armed",), ("auction_trigger", "close_trigger", "trigger_scan", "trigger_ledger")),
    ),
    # 🔴 DEC-211 §1.3 / PLAN 2.9(2026-09-02)· from 集补 `born` / `provisional`。
    #   两条理由:
    #   ① **前提已满足就是最强的终态**:用户在券商端先成交、事后 `user_dialogue` 补录时,
    #      那张还没被哨兵放行(已随 DEC-338 退役)的 born 单该是 `executed`,不是挂到过期再被报成
    #      missing_carrier / stuck(它已经买到了)。
    #   ② **这张表原来在说谎**:`mark_executed_for_fill` 的精确链分支(走 decision_id)
    #      早就在 UPDATE 里写着 `status IN ('armed','triggered','partial','born','provisional')`
    #      —— 裸 UPDATE 不查本表,于是「表里没有的边,代码里天天在走」。补齐是把它对上。
    "executed": (
        (
            ("triggered", "partial", "armed", "born", "provisional"),
            ("record_execution", "eod_sweep"),
        ),
    ),
    # 🔴 2026-10-09(「腿 × 情况」矩阵 G13):分批单(腿带 `position_split_pct` · 60/40、50/50;卖单「强势减半 +
    #    止损清余仓 + 时间腿」)成交一条腿 ⇒ `partial`,余腿继续等 · 最后一条成交才 `executed`(`mark_executed_for_fill`)。
    #    from 集与 `executed` 同理补 born / provisional(PLAN 2.9:自主成交常发生在哨兵放行之前 · 哨兵放行已随 DEC-338 退役)。
    "partial": ((("provisional", "born", "armed", "triggered"), ("record_execution",)),),
    "expired": (
        (
            ("provisional", "born", "armed", "triggered", "partial"),
            ("eod_sweep", "research_court"),
        ),
    ),
    # unchecked = 扳机故障日没人去核(R1 §1.5:区别于 expired=条件未满足)
    "unchecked": ((("armed",), ("eod_sweep",)),),
    # 🔴 DEC-214 C-4(2026-09-03 · PLAN 5.5)· 庭缺席日机械终态。
    #   from 集 = 全部活态(承诺到期了,不管这条腿走到哪一步都该停);
    #   actor 只给 `eod_sweep`(15:25 那一趟)—— **不给任何 LLM 口**:
    #   机器只负责「不让一条到期的腿继续 armed」,永不替用户选 exit 还是 renew(哲学 1)。
    #   ⚠️ 与 `expired` 的区别:`expired` 说的是「窗口过了、条件没满足」;
    #      本状态说的是「**承诺到期了而且没人裁**」—— 后者要人补一个终态,前者不用。
    "expired_recourt_pending": (
        (("provisional", "born", "armed", "triggered", "partial"), ("eod_sweep",)),
    ),
}


#: 血缘新鲜度告警线(交易日)· ISSUE `#269` / DEC-171 批2
#:
#: 🔴 **这个数是实测定出来的,不是拍脑袋**(2026-08-28 现查 `trade_plans ⋈ decisions` 全表):
#: 正常血缘的 `trade_date − decision_date` **全部 = 1 个交易日**
#: (日历日看着有 1/2/3 三种,是因为周五庭 → 周一单 = 3 个日历日但只隔 1 个交易日);
#: 而 08-27 庭那批异常是 **4 / 7 / 22 / 52 个交易日**(601899 挂到 06-15 的 conditional_buy)。
#: ⇒ 线画在 3 是「正常态 ×3 的余量」:长假(国庆/春节)后开庭仍只隔 1 个交易日,
#: 真正会超线的只有「拿旧决策当血缘」这一种病。
_LINEAGE_STALE_TRADING_DAYS = 3
#: 日历表未覆盖该窗口时的降级线(日历日)· 3 个交易日最坏情形 ≈ 一个长周末 + 假期
_LINEAGE_STALE_CALENDAR_DAYS = 7


def _validate_lineage(
    conn: Any, *, source_decision_id: str, code: str, trade_date: date
) -> str | None:
    """血缘三查 · 硬错 raise / 陈旧返回一行留痕(ISSUE `#269` · 2026-08-28).

    ## 它治什么

    `trade_plans.source_decision_id` 是 `NOT NULL`,但**无 FK、无同码校验、无新鲜度校验**
    ⇒ 「哪条判断产生了这张单」在数据层可以是一个**任意的** UUID,而没有任何东西会说话。
    08-27 庭的 5 张单就全部把血缘挂到了 6/31/74 天前的旧决策上
    (根因是 0827B 数字型 code 写不进 `decisions`,庭拿不到新 decision_id 就退而取旧的)。

    受影响的下游至少四处,**每一处都会静默给出错的答案**:
    ① `autopair_by_decision` 用同 `source_decision_id` 判「同生共死」——
       挂到同一条旧决策的两张单会被误配成一对;
    ② `_decision_first_target` 拿它做 RR 复算的目标价兜底 —— 取到 74 天前的目标价;
    ③ 成交回报精确挂链(`_attach_execution` 走 `source_decision_id IN (...)`);
    ④ 归因/校准/payoff 把今天的下注记到 6 月那条决策名下。

    ## 三条判据为什么这样分档(硬 / 硬 / 软)

    - **不存在 ⇒ 硬拒**:NOT NULL 只保证「非空」,保证不了「指向真东西」。
      不加 FK 是沿用 `holding_thesis`(migration 0095)的既有取舍——`decisions` 行可被 void,
      FK 会把 void 变成删不掉;但**写入当刻**必须存在,这一点 FK 与代码校验等价。
    - **异码 ⇒ 硬拒**:跨码血缘没有任何合法情形,它只可能是 bug。
    - **陈旧 ⇒ 软留痕**:合法的长命 `conditional_buy` 确实可能隔几天才武装
      ⇒ 拒收会**少下注**(反怯懦第 ④ 条:执行侧的不确定性不得反向传导进建议侧)。
      改为写进 `applied_rules` 让庭自己看见 —— 这正是交接件建议的 (c) 档。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        try:
            src_uuid = uuid.UUID(str(source_decision_id))
        except (ValueError, AttributeError, TypeError) as e:
            raise ValueError(f"source_decision_id 须为 UUID · 收到 {source_decision_id!r}") from e
        cur.execute(
            "SELECT stock_code, decision_date::date AS d, action_type, task_id "
            "FROM decisions WHERE decision_id=%s",
            (str(src_uuid),),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError(
                f"source_decision_id {src_uuid} 在 decisions 里不存在 —— "
                f"血缘必须指向一条真判断(先 record_decision 再 record_trade_plan)"
            )
        if str(row["stock_code"]) != str(code):
            raise ValueError(
                f"血缘异码:source_decision_id {src_uuid} 是 {row['stock_code']} 的决策,"
                f"本单是 {code} —— 跨码血缘无合法情形"
            )
        # 新鲜度:按**交易日**算(日历日会把周五庭→周一单误报成 3 天)
        cur.execute(
            "SELECT count(*) FILTER (WHERE is_trading_day) AS td, count(*) AS anyd "
            "FROM trade_calendar WHERE trade_date > %s AND trade_date <= %s",
            (row["d"], trade_date),
        )
        gap_row = cur.fetchone() or {}
        covered = int(gap_row.get("anyd") or 0) > 0
        if covered:
            gap, unit, line = int(gap_row.get("td") or 0), "交易日", _LINEAGE_STALE_TRADING_DAYS
        else:
            gap = (trade_date - row["d"]).days
            unit, line = "日历日", _LINEAGE_STALE_CALENDAR_DAYS
        if gap > line:
            return (
                f"lineage_stale: 血缘决策 {row['d']}({row['action_type']}"
                f"@{row['task_id']})距本单 {gap} 个{unit} > {line} —— "
                f"请确认这张单确实由那条判断产生,而不是拿旧决策顶位(ISSUE #269)"
            )
    return None


def upsert_plan(
    conn: Any,
    *,
    trade_date: date,
    account_id: str,
    code: str,
    side: str,
    origin: str,
    source_decision_id: str,
    thesis: str,
    legs: list[dict[str, Any]],
    expiry: date,
    track: str | None = None,
    target_position_pct: float | None = None,
    applied_rules: list[Any] | None = None,
    status: str = "armed",
    pipeline: str = "main",
    pair_id: str | None = None,
    falsifier: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """写入/覆盖一张预案聚合头(R1 §3 行2 冲突语义).

    `falsifier`(DEC-235 · 0258):下单夜庭写死的唯一证伪条件(形状已由
    `plan_falsifier.normalize_falsifier` 归一 · 本层只落列不再校验)。

    `pair_id`(0140 不变量②):**两张必须同生共死的单**填同一个 id
    ⇒ 其中一张被哨兵 `vetoed` 时,另一张自动一起否决(见 `transition_plan`)。

    🔴 **谁该填**:任何一次建出「一条腿否掉、另一条就不该单独存在」的**两张单**的地方。
    真核 @2026-08-16 —— ISSUE-47 那对(`012e1bd5` reduce / `c42d9dba` buy)
    **都是 `pipeline='main'`、`origin='user_adhoc'`**,不是 `intraday_t`;
    而 `intraday_t` 全历史只有 1 行(DEC-176 §4.1 之后 `zheng_t` 的收敛由 14:48 扳机做、
    `dao_t` 卖出即终态 ⇒ **当前做T 设计根本不产生配对两张 plan**)。
    ⇒ **写方是 `record_trade_plan` 的调用方(裁决庭 / ad-hoc),不是某一个任务。**

    返回 {"plan_id": str, "action": "inserted"|"updated"} 或
    {"plan_id": str, "action": "rejected", "existing_status": str}(非 born 冲突)。
    """
    if side not in _VALID_SIDES:
        raise ValueError(f"side 非法: {side}(合法 {_VALID_SIDES})")
    if origin not in _VALID_ORIGINS:
        raise ValueError(f"origin 非法: {origin}(合法 {_VALID_ORIGINS})")
    if track is not None and track not in _VALID_TRACKS:
        raise ValueError(f"track 非法: {track}")
    if side in ("buy", "add"):
        # 🪦 DEC-338(W5n 第 7 组):买入预案退场 —— 原「买入侧只许 born 起步、须经哨兵放行(fail-closed)」随放行一起退;
        #    共用层这一道与 `record_trade_plan_impl` 入口那一道同一件事(任何写方都落不进买入侧新行)
        raise ValueError(BUY_SIDE_PLAN_RETIRED_MSG)
    if status in _RETIRED_INITIAL_STATUS:
        raise ValueError(
            f"初始 status {status!r} 已退役(DEC-338 起退场):`provisional` / `born` 是买入预案专用的未放行两态,"
            "不再有新行(历史行照读);卖出预案生来 armed"
        )
    if status not in _VALID_INITIAL_STATUS:
        raise ValueError(f"初始 status 非法: {status}(合法 {_VALID_INITIAL_STATUS})")
    if not legs or not isinstance(legs, list):
        raise ValueError("legs 必须为非空 list(0 腿直接 buy 用 leg='open_range' 表达)")

    # ISSUE #269 血缘三查:不存在/异码硬拒,陈旧写进 applied_rules 让庭看得见。
    # 🔴 放在**所有**写方共用的这一层(不是只放 MCP 入口)—— 现有写方两个:
    #    `record_trade_plan_impl`(庭/ad-hoc)与 `t_plan_job._persist`(做T),
    #    只堵一个等于没堵。
    stale_note = _validate_lineage(
        conn, source_decision_id=source_decision_id, code=code, trade_date=trade_date
    )
    if stale_note:
        logger.warning("[trade_plans] {} code={}", stale_note, code)
        applied_rules = [*(applied_rules or []), stale_note]

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            INSERT INTO trade_plans
                (trade_date, account_id, code, side, origin, source_decision_id,
                 thesis, track, target_position_pct, status, legs, applied_rules, expiry,
                 pipeline, pair_id, falsifier, direction_key)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                    -- 🔴 2026-10-09:0207 加列后从没有写方(141 张单 0 张有值)⇒ 存活核「方向退役撤 /
                    --    轮出进庭」从没能求值。所有写口共用这一层 ⇒ 在这里从源决策派生(写不出留 NULL)
                    (SELECT d.direction_key FROM decisions d WHERE d.decision_id = %s::uuid))
            -- 0140:唯一键改 partial(终态不占席位)⇒ 冲突目标由**约束名**改为
            -- 「列 + 索引谓词」推断。谓词必须与 uq_trade_plans_live_identity 逐字同源。
            -- 🔴 2026-09-03 · 0218 给索引谓词加了 expired_recourt_pending ⇒ 这里**必须跟**,
            --    否则 PG 推断不出目标(报错)或推到旧索引上(更坏:静默走另一把钥匙)。
            --    改成引用 TERMINAL_STATUS_SQL_IN 之后,"逐字同源"由构造保证而不是靠人记。
            ON CONFLICT (trade_date, account_id, code, side, pipeline)
                WHERE status NOT IN (__TERMINAL_IN__)
            DO NOTHING
            RETURNING plan_id
            """.replace("__TERMINAL_IN__", TERMINAL_STATUS_SQL_IN),
            (
                trade_date,
                account_id,
                code,
                side,
                origin,
                source_decision_id,
                thesis,
                track,
                target_position_pct,
                status,
                json.dumps(legs, ensure_ascii=False),
                json.dumps(applied_rules, ensure_ascii=False) if applied_rules else None,
                expiry,
                pipeline,
                pair_id,
                json.dumps(falsifier, ensure_ascii=False) if falsifier else None,
                source_decision_id,
            ),
        )
        row = cur.fetchone()
        if row is not None:
            pid = str(row["plan_id"])
            # 不变量② 机械写方:同一决策的一买一卖自动同 pair_id(见 autopair_by_decision)
            autopair_by_decision(conn, pid)
            return {"plan_id": pid, "action": "inserted"}

        # 冲突:读现存行裁定覆盖 or 拒绝(R1 §3 行2)
        # ⚠️ DEC-175 §6.3:WHERE 必须带 pipeline —— 唯一键已含它,不带会读到**另一条
        #   流水线**的行,从而拿着做T 腿的 status 去裁决主线腿该不该覆盖(反之亦然)。
        # ⚠️ 0140:必须只读**活单** —— 否则 partial 索引放行了插入路径,这里却读到一张
        #   终态行并按它裁定「拒绝覆盖」,等于把刚拆掉的那道墙用代码又砌回去
        #   (partial 索引下同键可以同时存在 1 张活单 + N 张终态行)。
        cur.execute(
            """
            SELECT plan_id, status FROM trade_plans
            WHERE trade_date=%s AND account_id=%s AND code=%s AND side=%s AND pipeline=%s
              AND status = ANY(%s)
            """,
            (trade_date, account_id, code, side, pipeline, list(LIVE_STATUS)),
        )
        existing = cur.fetchone()
        if existing is None:  # 并发窗口极端情形:重试一次由调用方决定
            raise RuntimeError("upsert_plan 冲突后读不到现存行(并发异常)")
        if existing["status"] not in _OVERWRITABLE_STATUS:
            logger.warning(
                "[trade_plans] 拒绝覆盖:{} {} {} 现存 status={}(已被哨兵/扳机推进,"
                "R1 §3 行2 · relay 旧裁决不得覆盖)",
                trade_date,
                code,
                side,
                existing["status"],
            )
            return {
                "plan_id": str(existing["plan_id"]),
                "action": "rejected",
                "existing_status": existing["status"],
            }
        cur.execute(
            """
            UPDATE trade_plans SET
                origin=%s, source_decision_id=%s, thesis=%s, track=%s,
                target_position_pct=%s, status=%s, legs=%s, applied_rules=%s,
                expiry=%s, pair_id=COALESCE(%s, pair_id), falsifier=%s,
                direction_key=COALESCE(
                    (SELECT d.direction_key FROM decisions d WHERE d.decision_id = %s::uuid),
                    direction_key),
                updated_at=now()
            WHERE plan_id=%s
            """,
            (
                origin,
                source_decision_id,
                thesis,
                track,
                target_position_pct,
                status,
                json.dumps(legs, ensure_ascii=False),
                json.dumps(applied_rules, ensure_ascii=False) if applied_rules else None,
                expiry,
                # COALESCE:重跑不传 pair_id 时不许把已配对的单**解绑**
                # (解绑是静默的,而后果是配对腿又变回可以各活各的)
                pair_id,
                json.dumps(falsifier, ensure_ascii=False) if falsifier else None,
                source_decision_id,
                existing["plan_id"],
            ),
        )
        pid = str(existing["plan_id"])
        autopair_by_decision(conn, pid)
        return {"plan_id": pid, "action": "updated"}


#: 买侧 / 卖侧的划分 —— 🔴 **配对判据必须是「买侧↔卖侧」,不是「side 不同」**。
#: 现查 @2026-08-18:同 `source_decision_id` 跨 side 的 4 组里,有一组是 `reduce/sell`
#: —— **两条同为卖侧的减仓腿,不是配对腿**,按「side 不同」自动配会把它误配。
_BUY_SIDES = ("buy", "add")
_SELL_SIDES = ("sell", "reduce")


def autopair_by_decision(conn: Any, plan_id: str) -> str | None:
    """不变量② 的**机械写方**:同一个决策产出的一买一卖 ⇒ 自动填同一个 `pair_id`.

    返回配上的 `pair_id`,没配上返 None。

    ## 为什么这件事必须在机械层做

    `pair_id` 的入参面**一直是通的**(`record_trade_plan` 签名与 description 都有它),
    缺的是**没有任何一处告诉调用方要传** ⇒ 全表 51 张单 `pair_id` **0 张有值**
    ⇒ 不变量②(配对腿原子性)的联动代码在 `transition_plan` 里躺着**永不执行**,
    而 ISSUE-47 那种「否了买回腿、卖腿还挂着 ⇒ **裸减仓单**」会原样复发。
    (与 ISSUE-0818A 是同型的另一半:那次是「闸要键而入参面没有」,
     这次是「入参面有键而没人被告知要传」。)

    🔴 **为什么不靠加一条 spec 指令**:`intraday_t_plan` 已超预算(15,711 / 8,000),
    而铁律 36.1 明写「删不动又必须加时 → 把新内容放进**机械层**零预算落地」。
    更要紧的是:靠 LLM 记得传,属于「高频 + 低注意力 + 零机器面」⇒ **漏是必然的**
    (铁律 43.2:答案是「人记得」就换载体,不是加纪律)。

    ## 判据为什么是 `source_decision_id`(而不是猜意图)

    机器猜不出「这两张是不是同生共死」——**但同一个决策产出的一买一卖,那就是定义本身**。
    现查 @2026-08-18 三条支撑:
    ① ISSUE-47 那对(`012e1bd5` reduce / `c42d9dba` buy)**共享 `source_decision_id`
       `466664af`** ⇒ 本判据抓得住那个真实病例;
    ② 全表 51 张单 `source_decision_id` **100% 填充**(不是可选字段);
    ③ 同 decision 跨 side 的 4 组**每组恰好 2 张**,没有需要消歧的复杂形态。

    ## 三条保守约束(宁可不配,不许错配)

    - **买侧恰好 1 张 ∧ 卖侧恰好 1 张**才配。多于 1 张 ⇒ 不配 + 记日志
      (分批建仓会出现同侧多张,那时哪两张配对是**意图**,机器不该猜)。
    - 只看**活单**(`LIVE_STATUS`)—— 终态单不该被重新绑上同生共死关系。
    - **显式传的 `pair_id` 优先**:本函数只在两边都为空时才写,永不覆盖。

    ⚠️ **cursor 级 `dict_row` 收口是硬要求**(铁律 26 对偶条款):本模块被 **MCP 的 tuple conn
    与 scheduler 的 dict_row pool 双端消费**,函数体里裸 `conn.cursor()` 在 tuple 那端会
    直接 `TypeError`。本函数第一版就漏了它,而配套集成测试**第一次跑就抓到** ——
    那正是那条对偶条款存在的全部理由。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT p.plan_id, p.side, p.pair_id
              FROM trade_plans p
              JOIN trade_plans me ON me.plan_id = %s
                                 AND me.source_decision_id IS NOT NULL
                                 AND p.source_decision_id = me.source_decision_id
             WHERE p.status = ANY(%s)
            """,
            (plan_id, list(LIVE_STATUS)),
        )
        rows = [dict(r) for r in cur.fetchall()]
        buys = [r for r in rows if r["side"] in _BUY_SIDES]
        sells = [r for r in rows if r["side"] in _SELL_SIDES]
        if len(buys) != 1 or len(sells) != 1:
            if rows and (buys and sells):
                logger.info(
                    "[trade_plans] autopair 跳过:同 decision 活单 买{}/卖{}(非 1:1)"
                    " —— 哪两张配对是意图,机器不猜",
                    len(buys),
                    len(sells),
                )
            return None
        existing = buys[0]["pair_id"] or sells[0]["pair_id"]
        if buys[0]["pair_id"] and sells[0]["pair_id"]:
            return str(existing)  # 已配好(可能是显式传的)· 不动
        pid = str(existing) if existing else str(uuid.uuid4())
        cur.execute(
            "UPDATE trade_plans SET pair_id=%s, updated_at=now() "
            "WHERE plan_id = ANY(%s) AND pair_id IS NULL",
            (pid, [buys[0]["plan_id"], sells[0]["plan_id"]]),
        )
        logger.info(
            "[trade_plans] autopair 配对成功 pair_id={} · buy={} sell={}(同 source_decision_id)",
            pid,
            buys[0]["plan_id"],
            sells[0]["plan_id"],
        )
        return pid


def sync_plan_expiry(conn: Any, plan_id: str) -> str | None:
    """🔴 不变量① · **载体单不得死在活腿之前**:`plan.expiry := max(plan.expiry, 活腿 max expiry)`.

    返回被**抬高**后的 expiry(ISO 串);无需抬高 / 无活腿 / 单已终态 → None。

    ## 🔴 单向 —— 只抬不降(这一段是防回归的,方向别改)

    我的第一版写的是 `plan.expiry := max(活腿 expiry)`(双向对齐),**在 ship 前被实测推翻**:

    真核 @2026-08-16 那「5 条不一致」全部是 `tier='executable'`,
    `#1357/#1362/#1365` armed 08-12 → expiry 08-19、`#1377/#1379` armed 08-14 → 08-21,
    正好是 `_cap_executable_expiry` 的 **`min(武装方给的, 武装日 + 5 交易日)`**
    (`EXECUTABLE_EXPIRY_TRADING_DAYS = 5`)。

    ⇒ **那不是漂移,是刻意的武装上限。** 两个 expiry 是**两个不同的概念**共用了一个词:
      - `trigger.expiry`(executable)= **这条扳机武装多久**,5 交易日后须按新数据重武装
      - `plan.expiry` = **这个预案/thesis 有效多久**(法庭定 · 可以是三周后)

    双向对齐会把 5 天的武装上限**传播成预案寿命** ⇒ 法庭定到 09-11 的单会在 08-19 死掉。
    **那不是修复,是把一个正确的设计毁掉。**

    ## 那么 ISSUE-46 的病到底是哪一半

    只有 `trigger.expiry > plan.expiry` 那一半:法庭把腿续期到 08-21,
    而载体单 08-12 到期 ⇒ `eod_sweep` 按 plan 口径把单 expire 掉、连带 disarm 那条腿
    ⇒ XXXXXX 那个 N 的 core 仓**半天没有任何机器保护**。
    ISSUE-46 建议① 的原文正是「晚则拒收或**自动抬 plan expiry**」—— **抬,不是降。**

    ## 为什么由 plan 让步而不是拒收腿

    法庭改腿是**已经作出的裁决**;拒收等于让载体层否决裁决庭(方向反了)。
    载体应当自动让位到能装下这条腿为止。

    ⚠️ 0140 / DEC-187 · 重大变更需用户当场拍板 · 不允许凭感觉删除
    """
    from src.db.trigger_ledger import LIVE_OR_PENDING_SQL

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            UPDATE trade_plans p
            SET expiry = sub.max_exp, updated_at = now()
            FROM (SELECT max(expiry) AS max_exp FROM trigger_ledger
                  WHERE playbook_id = %(pid)s AND expiry IS NOT NULL AND {LIVE_OR_PENDING_SQL}) sub
            WHERE p.plan_id = %(pid)s
              AND sub.max_exp IS NOT NULL
              -- 🔴 只抬不降(用严格大于,**不要**换成「不相等」类比较)。腿短于单是
              --    executable 5 交易日武装上限的正常形态(见 docstring),
              --    按它降 plan = 把预案寿命砍成 5 天。
              --    ⚠️ 本注释刻意不写出那个被禁的比较符字面量 —— 源文本守卫会被它打中
              --    (铁律 38④ · 本轮第五次,五次全在同一天)。
              AND sub.max_exp > p.expiry
              AND p.status = ANY(%(live)s)
            RETURNING p.expiry
            """,  # noqa: S608 · 拼接项是本仓模块级常量(非用户输入 · 无注入面)
            {"pid": plan_id, "live": list(LIVE_STATUS)},
        )
        row = cur.fetchone()
    if row is None:
        return None
    logger.info(
        f"plan_expiry_raised · plan={plan_id} → {row['expiry']}"
        f"(载体让位给已续期的活腿 · 不变量① · **只抬不降**)"
    )
    return str(row["expiry"])


def _pair_siblings(conn: Any, plan_id: str) -> list[dict[str, Any]]:
    """同 `pair_id` 的其它**活单**(不变量② 的抓手 · 无 pair_id 返空)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT s.plan_id, s.code, s.side, s.status
            FROM trade_plans s
            JOIN trade_plans me ON me.plan_id = %s AND me.pair_id IS NOT NULL
            WHERE s.pair_id = me.pair_id AND s.plan_id <> me.plan_id AND s.status = ANY(%s)
            """,
            (plan_id, list(LIVE_STATUS)),
        )
        return [dict(r) for r in cur.fetchall()]


def transition_plan(
    conn: Any,
    plan_id: str,
    *,
    to_status: str,
    actor: str,
    veto_rule: str | None = None,
    at: Any = None,
) -> bool:
    """状态迁移(白名单 enforce + WHERE from 集幂等 · rowcount=0 → False).

    `at`(只对 →triggered 有用):触发时刻 —— 开火的腿已有自己的时刻(`mark_fired` 的 `fired_at`)⇒ 单的 `triggered_at` 盖同一个,
    不另取库的 now()(全盘复盘 12-03 批 1:两个时钟在补录 / 重放 / 固定日期的用例里错开 ⇒ 15:25 复位按「触发日 ≤ 今天」找不到这张单);
    缺省 ⇒ now()(行为不变)。

    preflight §4.5 ⑧:→executed 仅机械 armer;终态行永不复活(from 集天然拒绝)。
    """
    if to_status not in _TRANSITIONS:
        raise ValueError(f"to_status 非法: {to_status}")
    # 🔴 DEC-211 §1.2:**先按 actor 选规则,再拿那条规则的 from 集** —— 不是把两个集合
    #   叉乘。同一个 to_status 下不同 actor 的合法起点可以不同(如 `armed`:放行方只许从
    #   provisional/born 来,日终复位只许从 triggered 来),叉乘会白送谁也没裁过的边。
    rules = _TRANSITIONS[to_status]
    rule = next((r for r in rules if actor in r[1]), None)
    if rule is None:
        raise PermissionError(
            f"actor '{actor}' 无权迁移到 '{to_status}'"
            f"(合法 {sorted({a for _f, acts in rules for a in acts})} · "
            "preflight §4.5 ⑧ phantom 防护)"
        )
    allowed_from = rule[0]
    if to_status == "vetoed" and not veto_rule:
        raise ValueError("vetoed 必须带 veto_rule(overnight_* 四类,MCP 层核前缀)")

    # 🔴 2026-10-09(矩阵 G13)· **部分成交单的收口 = executed**:否决 / 到期 / 庭处置 / 无人裁到期 落到一张 `partial`
    #    单上时,已成交的那几条腿是事实、不会因为余腿被撤而「没发生」⇒ 单收为 `executed`(veto_rule 照记撤余腿的原因),
    #    余腿:否决 ⇒ 本处同事务撤;到期 / 庭处置 ⇒ 调用方照旧撤(15:25 ③ / court_dispose_plan)。
    #    记成 expired / vetoed 会让执行率与反事实台账把「买到了一半」算成「没买」。
    #    ⚠️ 不做配对联动:配对单(做T 卖 + 买回)一侧已部分成交时,另一侧正是要把成交那部分配平的腿,不能跟着撤。
    if to_status in _PARTIAL_SETTLES_AS_EXECUTED:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE trade_plans SET status='executed', veto_rule=COALESCE(%s, veto_rule), "
                "updated_at=now() WHERE plan_id=%s AND status='partial'",
                (veto_rule, plan_id),
            )
            settled = cur.rowcount > 0
        if settled:
            n_legs = 0
            if to_status == "vetoed":
                n_legs = _veto_live_legs_of_plan(
                    conn, plan_id, f"部分成交单余腿随否决撤 · {(veto_rule or '')[:300]}"
                )
            logger.warning(
                f"[trade_plans] partial 单收口 {plan_id} · 申请 {to_status} by {actor} ⇒ executed"
                f"(已成交部分是结局 · 矩阵 G13)· 余腿同撤 {n_legs}"
            )
            return True

    with conn.cursor() as cur:
        stamp = (
            ", triggered_at=COALESCE(triggered_at, COALESCE(%s::timestamptz, now()))"
            if to_status == "triggered"
            else ""
        )
        if to_status == "armed" and actor in _EOD_RESET_ACTORS:
            stamp = ", triggered_at=NULL"
        params: tuple[Any, ...] = (to_status, veto_rule)
        if to_status == "triggered":
            params += (at,)
        cur.execute(
            f"""
            UPDATE trade_plans
            SET status=%s, veto_rule=COALESCE(%s, veto_rule), updated_at=now(){stamp}
            WHERE plan_id=%s AND status = ANY(%s)
            """,  # noqa: S608 · stamp 为本函数内三选一的字面量,无外部输入(触发时刻走参数)
            (*params, plan_id, list(allowed_from)),
        )
        ok = cur.rowcount > 0
    if not ok:
        logger.info(
            "[trade_plans] 迁移未生效(幂等/非法 from):plan={} → {} by {}",
            plan_id,
            to_status,
            actor,
        )
        return ok

    if to_status == "vetoed":
        for sib in _pair_siblings(conn, plan_id):
            paired_rule = (
                f"pair_veto(ISSUE-47):配对腿 {plan_id} 被否 · 原因 {(veto_rule or '')[:200]}"
            )
            if transition_plan(
                conn, str(sib["plan_id"]), to_status="vetoed", actor=actor, veto_rule=paired_rule
            ):
                # 🔴 2026-10-09(「腿 × 情况」矩阵 G12):配对单的**活腿同一事务否决** —— 原来只翻单状态,
                #   腿要等次日 15:25 清扫 ③ 才撤 ⇒ 20:14 存活核 / 盘前哨兵否掉的单,其配对单的腿在 09:26
                #   竞价窗还是活的,照样能推执行卡(主单那一侧 `review_trade_plan(veto)` 本来就同事务撤腿)。
                n_legs = _veto_live_legs_of_plan(conn, str(sib["plan_id"]), paired_rule)
                logger.warning(
                    f"pair_veto_propagated · {sib['code']} {sib['side']} "
                    f"plan={sib['plan_id']} 随配对腿一起否决 · 活腿 {n_legs} 条同撤(不变量② · 防裸单)"
                )
    return ok


def _veto_live_legs_of_plan(conn: Any, plan_id: str, reason: str) -> int:
    """单被否决 ⇒ 名下活腿(armed / pending_arm)同一事务 → vetoed + 镜像同步 · 返条数(矩阵 G12)."""
    from src.db.trigger_ledger import sync_mirror  # 局部 import:trigger_ledger 反向依赖本模块

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trigger_ledger SET status = 'vetoed', disarm_reason = %s "
            "WHERE playbook_id = %s::uuid AND status IN ('armed', 'pending_arm') RETURNING code",
            (str(reason)[:500], plan_id),
        )
        rows = cur.fetchall()
    for c in sorted({str(r["code"]) for r in rows}):
        sync_mirror(conn, c)
    return len(rows)


def settle_plan_if_legs_dead(
    conn: Any,
    plan_id: str,
    *,
    reason: str,
    actor: str = "research_court",
) -> dict[str, Any] | None:
    """🔴 `#622`(2026-09-16)· 腿级终态联动的**判据单一真相**:活单 ∧ 名下有台账腿 ∧ 无一条仍活 ⇒ 单终态.

    「仍活」= `armed / pending_arm / fired`(fired 腿等 15:25 日终复位重武装 · DEC-211 §1.2,
    plan 此时是 `triggered`,不能因为另一条腿被撤就把整张单收掉)。
    名下**没有**台账腿的单(整单只有竞价 / 尾盘窗口腿)不判 —— 那些腿住 plan.legs,不在本表,
    本函数看不见它们的死活(与 `dead_leg_live_plan` 只判带 trigger_id 的腿同一条理由)。
    终态走 `court_dispose_plan`(expired + court_ruling 留痕 + 残余腿关闭),不另起一条边。
    返 `court_dispose_plan` 的回执;不满足判据 ⇒ None(幂等 · 可反复调)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT p.plan_id::text AS plan_id, p.code, p.status,
                   (SELECT count(*) FROM trigger_ledger g WHERE g.playbook_id = p.plan_id) AS n_legs,
                   (SELECT count(*) FROM trigger_ledger g WHERE g.playbook_id = p.plan_id
                      AND (g.status IN ('armed', 'pending_arm')
                           -- 🔴 2026-10-09(矩阵 G4):fired 只在**未处置**时算活(等 15:25 复位);
                           --   已盖处置章的 fired 是历史 —— 复位过的有新腿接班,没复位的(人裁 dispose / 单到期)就是死腿
                           OR (g.status = 'fired' AND g.disposed_at IS NULL))) AS n_live
              FROM trade_plans p
             WHERE p.plan_id = %s::uuid
            """,
            (plan_id,),
        )
        row = cur.fetchone()
    if row is None or str(row["status"]) not in LIVE_STATUS:
        return None
    if int(row["n_legs"] or 0) == 0 or int(row["n_live"] or 0) > 0:
        return None
    res = court_dispose_plan(
        conn,
        plan_id,
        ruling=(
            # ⚠️ 前缀 = `plan_falsifier.LEG_TERMINAL_RULING_PREFIX`(庭改尺读数据此排除机械收口 · 改文案先改那里 · 测试钉住)
            "腿级终态联动(#622 · DEC-171 决议必达终态):名下台账腿已全部终态,单随之收口 · "
            + str(reason or "")[:600]
        ),
        actor=actor,
    )
    logger.warning(
        f"plan_settled_by_dead_legs · {row['code']} plan={str(plan_id)[:8]} "
        f"{row['status']} → expired(名下 {row['n_legs']} 条台账腿无一仍活 · #622)"
    )
    return res


def court_dispose_plan(
    conn: Any,
    plan_id: str,
    *,
    ruling: str,
    actor: str = "research_court",
) -> dict[str, Any]:
    """裁决庭给悬空预案盖终态章(DEC-173 批4 · 08-06 ISSUE-A / ISS-A / ISS-I 同族).

    与 `trigger_ledger` 的 `court_ruling`(0115)同形:**机械章与人裁章正交并存**——
    `status` 记「机器把它归到哪一档」,`court_ruling` 记「人为什么这么裁」。
    二选一 = 又一次把两码事挤进一个字段(ISSUE-21 已经吃过一次这个亏)。

    只做终态化,**不产生新裁决**:要重新下单是裁决庭另调 record_trade_plan 的事。
    名下 armed 腿同步 disarmed(留 disarm_reason 指回本次人裁,不静默)。

    🔴 2026-09-02 · PLAN 1.6 / DEC-210(L3 F-04)· **同源直挂腿一并处置**。
    原口径只 disarm `playbook_id = 本单` 的腿,而 `record_decision(armed_triggers)` 直挂路
    产的腿 `playbook_id IS NULL`(DEC-128 A4 与 DEC-171 两代契约叠加 · L3 F-03)——
    ⇒ 庭 08-30 处置 XXXXXX 的预案 `3c68e39c` 时,**同一条裁决**的直挂腿 `#1548` 原样存活,
    两天后 09-01 14:48 在卡三上印出「✅【激活】买入 XXXXXX」。
    ⇒ 判据用 `source_decision_id`(同「一次裁决」的唯一可靠链接,全表 100% 填充 ·
    `autopair_by_decision` 用的也是它),覆盖 `playbook_id IS NULL` 的活腿。
    """
    text = (ruling or "").strip()
    if len(text) < 10:
        raise ValueError(
            f"court_ruling ≥10 字(人裁章要可审计 · 「决议必达终态」的终态得说得出理由)· got {len(text)}"
        )
    ok = transition_plan(conn, plan_id, to_status="expired", actor=actor)
    if not ok:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT status FROM trade_plans WHERE plan_id::text = %s", (str(plan_id),))
            row = cur.fetchone()
        cur_status = str(row["status"]) if row else None
        why = (
            f"already_terminal:{cur_status}(终态单不占同标同向席位 · 无需再处置)"
            if cur_status in TERMINAL_STATUS
            else ("plan_not_found" if cur_status is None else f"no_transition_from:{cur_status}")
        )
        return {"plan_id": plan_id, "action": "noop", "legs_disarmed": 0, "why": why}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE trade_plans SET court_ruling=%s, court_ruling_at=now() WHERE plan_id=%s",
            (text[:2000], plan_id),
        )
        cur.execute(
            "UPDATE trigger_ledger SET status='disarmed', "
            # 批2 B-4:含 pending_arm(未放行腿也必须随裁决庭处置到终态)
            f"disarm_reason=%s WHERE playbook_id=%s AND {LIVE_OR_PENDING_SQL} "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM trade_plans other "
            "  WHERE other.plan_id::text <> %s "
            "    AND other.status IN ('born','provisional','armed','triggered','partial') "
            "    AND other.legs @> jsonb_build_array("
            "          jsonb_build_object('trigger_id', trigger_ledger.trigger_id))"
            ") RETURNING code",
            (f"court_dispose(DEC-173 批4):{text[:400]}", plan_id, plan_id),
        )
        legs = cur.fetchall()
        # 🔴 PLAN 1.6:同 `source_decision_id` 的 **playbook-less 活腿**(直挂路产物)一并处置。
        #   ⚠️ 同码限定(`code = 本单 code`):`source_decision_id` 理论上可跨码(血缘校验只
        #   保证「决策存在且同码」),多一道同码闸不会漏本单的腿,却能挡住任何异码误伤。
        #   ⚠️ 只碰 `playbook_id IS NULL` 的腿:挂在**别的**预案下的腿归那张单的处置管,
        #   本函数一个字都不该动(共腿保护同一条道理)。
        cur.execute(
            "UPDATE trigger_ledger t SET status='disarmed', disarm_reason=%s "
            f"WHERE t.playbook_id IS NULL AND {LIVE_OR_PENDING_SQL} "
            "  AND t.source_decision_id = (SELECT p.source_decision_id FROM trade_plans p "
            "                              WHERE p.plan_id=%s) "
            "  AND t.code = (SELECT p.code FROM trade_plans p WHERE p.plan_id=%s) "
            "RETURNING trigger_id, code",
            (
                f"court_dispose 同源直挂腿(PLAN 1.6 · 预案 {plan_id}):{text[:300]}",
                plan_id,
                plan_id,
            ),
        )
        orphan_legs = [dict(r) for r in cur.fetchall()]
        cur.execute(
            f"SELECT count(*) AS n FROM trigger_ledger WHERE playbook_id=%s AND {LIVE_OR_PENDING_SQL}",
            (plan_id,),
        )
        shared_kept = int(cur.fetchone()["n"])
    from src.db.trigger_ledger import sync_mirror  # 局部 import:trigger_ledger 反向依赖本模块

    for c in sorted({str(r["code"]) for r in legs} | {str(r["code"]) for r in orphan_legs}):
        sync_mirror(conn, c)
    if orphan_legs:
        logger.warning(
            f"trade_plans · court_dispose {plan_id} 顺带处置同源直挂腿 "
            f"{[r['trigger_id'] for r in orphan_legs]}(PLAN 1.6 · 原先它们会活过庭裁)"
        )
    return {
        "plan_id": plan_id,
        "action": "court_disposed",
        "legs_disarmed": len(legs),
        "legs_shared_kept": shared_kept,
        "orphan_legs_disarmed": len(orphan_legs),
        "orphan_trigger_ids": [int(r["trigger_id"]) for r in orphan_legs],
        "codes": sorted({str(r["code"]) for r in legs} | {str(r["code"]) for r in orphan_legs}),
    }


def get_plan(conn: Any, plan_id: str) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM trade_plans WHERE plan_id=%s", (plan_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def list_plans_for_date(
    conn: Any,
    trade_date: date,
    *,
    statuses: tuple[str, ...] | None = None,
    include_open_expiry: bool = True,
) -> list[dict[str, Any]]:
    """取某执行日的预案(扳机/哨兵/卡渲染共用读口).

    include_open_expiry=True 时含 trade_date 之前 born/armed 且 expiry 未到的多日腿
    (sweet 腿 valid_window ≤5 交易日)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        if include_open_expiry:
            cur.execute(
                """
                SELECT * FROM trade_plans
                WHERE (trade_date=%s OR (trade_date<%s AND expiry>=%s))
                  AND (%s::text[] IS NULL OR status = ANY(%s))
                ORDER BY trade_date, code
                """,
                (
                    trade_date,
                    trade_date,
                    trade_date,
                    list(statuses) if statuses else None,
                    list(statuses) if statuses else None,
                ),
            )
        else:
            cur.execute(
                """
                SELECT * FROM trade_plans
                WHERE trade_date=%s
                  AND (%s::text[] IS NULL OR status = ANY(%s))
                ORDER BY code
                """,
                (
                    trade_date,
                    list(statuses) if statuses else None,
                    list(statuses) if statuses else None,
                ),
            )
        return [dict(r) for r in cur.fetchall()]


def record_leg_check(
    conn: Any,
    plan_id: str,
    leg_index: int,
    *,
    result: str,
    checked_at_iso: str,
) -> bool:
    """扳机腿级核对痕迹(legs[i].last_check 覆盖写 · design_C「放弃≠作废,留当日核对痕迹」).

    非状态迁移(不走 actor 白名单):只写 JSONB 痕迹,plan.status 由 transition_plan 管。
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE trade_plans
            SET legs = jsonb_set(
                    legs,
                    ARRAY[%s::text, 'last_check'],
                    jsonb_build_object('result', %s::text, 'at', %s::text),
                    true),
                updated_at = now()
            WHERE plan_id = %s AND jsonb_array_length(legs) > %s
            """,
            (str(leg_index), result, checked_at_iso, plan_id, leg_index),
        )
        return cur.rowcount > 0


#: #787 · 兜底匹配认「腿命中」的价位容差(成交价与某腿触发价的相对差)
FILL_LEG_PRICE_TOL = 0.01


def fill_hits_plan(
    *,
    plan_status: str,
    leg_rows: list[dict[str, Any]],
    fill_price: float | None,
    tol: float = FILL_LEG_PRICE_TOL,
) -> bool:
    """成交是否「命中」这张预案(纯函数 · #787 2026-10-02).

    命中 ⟺ 预案已 `triggered` / `partial`(机械扳机真响过)∨ 任一腿 `trigger_ledger.status='fired'` 或 `fired_at` 非空
    ∨ 成交价落在任一腿触发价 ±tol 内(腿还没响,但人按那个价位做了)。
    🔴 **`fill_price` 缺 ⇒ 命中**(2026-10-02 批 2 订正批 0 的「只认前两条」):没有成交价就**无法用腿价证伪**这笔成交
    不属于这张单,此时退回 DEC-211 §1.3 的窗口语义(同码同向 + 成交日在窗内的唯一候选即挂 —— 自主买入常发生在
    哨兵放行(已随 DEC-338 退役)之前,单还是 born,连不上就会被 `stuck_born` 报成「没人办」)。#787 治的是**有价却不在任何腿上**
    (4e1c109e:成交 206.49 vs 腿 182.36 / 257.0)—— 有价才核腿,无价不冤枉 DEC-211 的契约。
    腿行为空 + 有价 ⇒ 只认预案状态。
    """
    if plan_status in ("triggered", "partial"):
        return True
    for r in leg_rows:
        if str(r.get("status") or "") == "fired" or r.get("fired_at") is not None:
            return True
    if fill_price is None:
        return True
    for r in leg_rows:
        v = r.get("value")
        if v is not None:
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if fv > 0 and abs(fv - float(fill_price)) / fv <= tol:
                return True
    return False


def mark_executed_for_fill(
    conn: Any,
    *,
    code: str,
    side_group: str,
    fill_date: date,
    decision_id: str | None = None,
    fill_price: float | None = None,
    detail: list[dict[str, Any]] | None = None,
) -> int:
    """成交回报 → 预案落 executed / partial(actor 固定机械口)· 返回连上的单数.

    🔴 2026-10-09(「腿 × 情况」矩阵 G13):原先一律写 `executed` ⇒ 分批单(腿带 `position_split_pct`)第一份成交即整单
    「执行完」,第二份的腿还会响、卡照推,而成交挂不回来;卖单「强势减半」成交后,护余仓的止损腿响过一次就死
    (单不在 armed / partial,15:25 不复位)、时间腿 `tail_exit` 被 14:48 扳机漏核。现在:成交**消耗**它命中的那条腿
    (`pick_consumed_leg`),同单还有余腿 ⇒ `partial`;卖单清仓 ⇒ `executed` 并撤同单余腿(`fill_settlement`)。
    `detail` 传入列表时逐单追加执迹(回执用)。

    side_group: 'buy' → 匹配 buy/add 预案;'sell' → 匹配 sell/reduce。

    🔴 #787(2026-10-02)· 兜底分支 ② 从「窗口内唯一候选即标」收紧为「唯一候选 **且腿命中**」(`fill_hits_plan`):
    09-29 XXXXXX用户自主做T N×2700(`source=user_dialogue` · 无 parent)落进持仓法庭预案 4e1c109e
    「225 卖 50% / 182.36 全清」的窗口,两腿都没触发、价位也对不上,却被标 executed ⇒ 预案执行率虚增、
    自主操作被记成「照系统做」。腿没命中就返 0,由调用方把候选列进 `execution_unlinked` 交庭段 1 认领。

    ⚠️ 批2 A-2(2026-08-09)· 加 `decision_id` **精确链优先**,并对多候选**拒绝盲标**:

    ## 生产真核 @2026-08-09 18:10 —— 本函数写对了,但**从来没跑过**

        decisions 里 decision_class='execution' 且 actually_executed 的 15 条
          → 走 record_execution(update_log 有 dec128_execution)的:**0 条**
          → 15/15 全部经 record_decision 直接落库

    ⇒ `trade_plans.status='executed'` **历史 0** 的真因不是「没有回写接线」(接线在
      `record_execution` 里,写得也对),是**成交的那条写路上没挂这个钩子** ——
      同一件事两条写路、只有一条挂了钩子,正是本轮全批在治的病。
      (FIXPLAN H-1 的归因先后被订正三次:①「走错工具」错 → ②「没有接线」也不准 →
       ③ **接线在、挂错了写路**。)

    ## 为什么多候选时一条都不标

    真核:XXXXXX 08-07 一笔 sell 同时落在 `e0579d6e` 与 `9e249ce8` 两张 sell 预案的窗口里。
    盲标两张 = 用一笔成交声称两张预案都执行了 —— 那是**往账本里写假话**,
    而这张账的下游是反事实台账与转化率 KPI。
    ⇒ 多候选时返 0 并由调用方登记 `execution_unlinked` 让裁决庭段1 认领(有读方,不是只写日志)。
    """
    sides = ("buy", "add") if side_group == "buy" else ("sell", "reduce")
    if decision_id:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT plan_id::text AS plan_id FROM trade_plans
                WHERE status IN ('armed','triggered','partial','born','provisional')
                  AND side = ANY(%s)
                  AND source_decision_id IN (
                      SELECT %s::uuid
                      UNION SELECT parent_decision_id FROM decisions WHERE decision_id=%s::uuid
                  )
                """,
                (list(sides), decision_id, decision_id),
            )
            exact = [str(r["plan_id"]) for r in cur.fetchall()]
        n = 0
        for pid in exact:
            res = _settle_fill_on_plan(
                conn, pid, side_group=side_group, fill_price=fill_price, decision_id=decision_id
            )
            if res is not None:
                n += 1
                if detail is not None:
                    detail.append(res)
        if n:
            return n
    # ② 兜底:同 code + 方向相容 + 成交日在窗口内。**候选 ≠1 张一律不写**(见 docstring)
    # 🔴 DEC-211 §1.3 / PLAN 2.9(2026-09-02)· 状态集补 `born`(与精确链分支对齐):
    #   自主买入是**主要成交形态**(7-8 月 15 笔真实成交全部 `source='user_dialogue'`),
    #   而它常发生在哨兵放行(已随 DEC-338 退役)之前 —— 单还是 born。此前兜底分支不认 born ⇒ 那笔成交连不上单,
    #   单继续挂着直到过期,还会被 `stuck_born` / `missing_carrier` 报成「没人办」,
    #   而真相是**它已经买到了**。`provisional` 同理(轻档案小仓语义,同样可能先成交)。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT plan_id, status, legs FROM trade_plans
            WHERE code=%s AND side = ANY(%s)
              AND status IN ('armed','triggered','partial','born','provisional')
              AND trade_date <= %s AND expiry >= %s
            """,
            (code, list(sides), fill_date, fill_date),
        )
        candidates = list(cur.fetchall())
    if len(candidates) != 1:
        return 0
    cand = candidates[0]
    leg_ids = [
        int(lg["trigger_id"])
        for lg in (cand.get("legs") or [])
        if isinstance(lg, dict) and lg.get("trigger_id") is not None
    ]
    leg_rows: list[dict[str, Any]] = []
    if leg_ids:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trigger_id, status, fired_at, value FROM trigger_ledger WHERE trigger_id = ANY(%s)",
                (leg_ids,),
            )
            leg_rows = list(cur.fetchall())
    if not fill_hits_plan(
        plan_status=str(cand.get("status") or ""), leg_rows=leg_rows, fill_price=fill_price
    ):
        return 0  # #787 · 窗口内唯一候选但腿没命中 ⇒ 不盲标;调用方列 execution_unlinked
    res = _settle_fill_on_plan(
        conn,
        str(cand["plan_id"]),
        side_group=side_group,
        fill_price=fill_price,
        decision_id=decision_id,
    )
    if res is None:
        return 0
    if detail is not None:
        detail.append(res)
    return 1


#: 成交消耗腿的处置章 / 撤腿原因前缀(15:25 清扫 ① 据此认出「这张单今天的成交已逐腿记账」· 矩阵 G13)
FILL_CONSUMED_PREFIX = "fill:"


#: 作战台指令的到价来历(B-8 ④ · M022):`desk_directives.arrival_id` ⇒ 那一条到价行指向的台账腿
_SQL_DIRECTIVE_ARRIVAL_LEG = """
SELECT d.arrival_id, a.trigger_id FROM desk_directives d
LEFT JOIN desk_arrival_pending a ON a.arrival_id = d.arrival_id
WHERE d.decision_id = %s::uuid
"""

#: `pick_consumed_leg(arrival=…)` 的「这笔不是作战台指令 / 没查」(老路径 · 照旧按已响优先)
NO_DIRECTIVE = object()


def directive_arrival_leg(conn: Any, decision_id: str | None) -> Any:
    """这笔成交的指令答的是哪条到价腿(B-8 ④ · M022)⇒ trigger_id(int)· 作战台指令但不是答到价的 ⇒ None ·
    不是作战台指令 / 查不了 ⇒ `NO_DIRECTIVE`(调用方走老规则)."""
    if not decision_id:
        return NO_DIRECTIVE
    try:
        with (
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):  # 保存点:读失败不毒主事务
            cur.execute(_SQL_DIRECTIVE_ARRIVAL_LEG, (decision_id,))
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 查不了 ⇒ 老规则(不把读失败当「自主卖」)
        logger.warning(f"trade_plans · 指令到价腿查不了 · {type(e).__name__}: {e!s:.100}")
        return NO_DIRECTIVE
    if row is None:
        return NO_DIRECTIVE
    tid = row.get("trigger_id")
    return None if tid is None else int(tid)


def pick_consumed_leg(
    leg_rows: list[dict[str, Any]],
    fill_price: float | None,
    *,
    tol: float = FILL_LEG_PRICE_TOL,
    arrival: Any = NO_DIRECTIVE,
) -> dict[str, Any] | None:
    """一笔成交消耗了这张单的哪条台账腿(纯函数 · 矩阵 G13).

    🔴 全盘复盘 12-03 B-8 ④(M022):作战台指令先认 `desk_directives.arrival_id` 指向的腿(`arrival` = 那条腿的
    trigger_id · 在这张单的腿里就是它);是作战台指令但**不是答到价**的(`arrival=None` · 自主减仓 `reading_shift` 等)⇒
    只按价近(已响与活腿一起 · ±tol 内取最近)—— 不再按「已响优先」把一笔自主卖挂到一条刚被裁成「暂不卖」的复核点名下
    (XXXXXX 11-27 自减 N 股被记成消耗复核点 #76 · XXXXXX 12-01 结构止损代卖被挂到隔夜腿 #5445)。
    不是作战台指令(`arrival=NO_DIRECTIVE` · 老写路)⇒ 照旧:
    ① 已响未处置的腿优先(扳机真响过、人照着做了)· 有成交价取触发价最近的一条,无价取最近响的一条;
    ② 没有已响腿 ⇒ 活腿(armed / pending_arm)里触发价在成交价 ±tol 内的最近一条(腿还没响、人按那个价先做了 ——
       不消耗它,它之后会再响一次,对一份已经买到的份额再推一张执行卡);
    ③ 都不中 ⇒ None(成交与任何一条台账腿对不上 · 余腿全部保留,判断交人)。
    """
    fired = [
        r
        for r in leg_rows
        if str(r.get("status") or "") == "fired" and r.get("disposed_at") is None
    ]

    def _dist(r: dict[str, Any]) -> float:
        try:
            return abs(float(r.get("value")) - float(fill_price))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return float("inf")

    if arrival is not NO_DIRECTIVE:
        if arrival is not None:
            hit = [
                r
                for r in leg_rows
                if r.get("trigger_id") is not None and int(r["trigger_id"]) == int(arrival)
            ]
            if hit:
                return hit[0]
        # 自主卖 / 到价腿不在这张单上 ⇒ 只按价近(已响与活腿 · ±tol)
        if fill_price is None:
            return None
        cand = []
        for r in leg_rows:
            st = str(r.get("status") or "")
            if not (
                st in ("armed", "pending_arm") or (st == "fired" and r.get("disposed_at") is None)
            ):
                continue
            try:
                fv = float(r.get("value"))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            if fv > 0 and abs(fv - float(fill_price)) / fv <= tol:
                cand.append(r)
        return min(cand, key=_dist) if cand else None
    if fired:
        if fill_price is not None:
            return min(fired, key=_dist)
        return max(fired, key=lambda r: str(r.get("fired_at") or ""))
    if fill_price is None:
        return None
    near: list[dict[str, Any]] = []
    for r in leg_rows:
        if str(r.get("status") or "") not in ("armed", "pending_arm"):
            continue
        try:
            fv = float(r.get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if fv > 0 and abs(fv - float(fill_price)) / fv <= tol:
            near.append(r)
    return min(near, key=_dist) if near else None


def fill_settlement(
    *,
    side_group: str,
    live_ledger_left: int,
    resident_left: int,
    position_open: bool,
) -> str:
    """成交后这张单该落哪一格(纯函数 · 矩阵 G13)· 返 'executed' / 'partial'.

    - 卖单且仓已清 ⇒ executed(余腿的前提「有仓」已消失,调用方同事务撤);
    - 还有余腿(台账活腿或住 plan.legs 的窗口 / 时间腿)⇒ partial(分批单的下一份继续等;卖单的止损 / 时间腿护余仓);
    - 否则 executed。
    """
    if side_group == "sell" and not position_open:
        return "executed"
    if live_ledger_left > 0 or resident_left > 0:
        return "partial"
    return "executed"


def _settle_fill_on_plan(
    conn: Any,
    plan_id: str,
    *,
    side_group: str,
    fill_price: float | None,
    decision_id: str | None,
) -> dict[str, Any] | None:
    """一笔已连上的成交落到一张单上(矩阵 G13):消耗命中的腿 → 判 partial / executed → 卖单清仓撤余腿.

    返回执迹 {plan_id, status, consumed_leg, legs_left, legs_closed};单已不在活态 ⇒ None。
    """
    from src.db.trigger_ledger import mark_disposed, sync_mirror  # 局部 import:反向依赖

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT plan_id::text AS plan_id, code, account_id, status, legs FROM trade_plans "
            "WHERE plan_id = %s::uuid",
            (plan_id,),
        )
        plan = cur.fetchone()
    if plan is None or str(plan["status"]) not in LIVE_STATUS:
        return None
    legs = [lg for lg in (plan.get("legs") or []) if isinstance(lg, dict)]
    ids = [int(lg["trigger_id"]) for lg in legs if lg.get("trigger_id") is not None]
    resident_n = sum(1 for lg in legs if lg.get("trigger_id") is None)
    rows: list[dict[str, Any]] = []
    if ids:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trigger_id, status, value, fired_at, disposed_at FROM trigger_ledger "
                "WHERE trigger_id = ANY(%s)",
                (ids,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    consumed = pick_consumed_leg(rows, fill_price, arrival=directive_arrival_leg(conn, decision_id))
    live = [
        r
        for r in rows
        if str(r["status"]) in ("armed", "pending_arm")
        or (str(r["status"]) == "fired" and r.get("disposed_at") is None)
    ]
    left = [
        r for r in live if consumed is None or int(r["trigger_id"]) != int(consumed["trigger_id"])
    ]
    # 窗口 / 时间腿(住 plan.legs · 台账无行)认不出被哪笔成交消耗:没有台账腿被消耗时视为这笔成交吃掉其中一条
    resident_left = resident_n - (1 if consumed is None and resident_n > 0 else 0)
    position_open = True
    if side_group == "sell":
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL",
                (plan["code"], plan["account_id"]),
            )
            position_open = cur.fetchone() is not None
    target = fill_settlement(
        side_group=side_group,
        live_ledger_left=len(left),
        resident_left=resident_left,
        position_open=position_open,
    )
    px = fill_price if fill_price is not None else "—"
    tag = f"{FILL_CONSUMED_PREFIX}executed(decision {decision_id or '—'} @{px})"
    if consumed is not None:
        tid = int(consumed["trigger_id"])
        if str(consumed["status"]) == "fired":
            mark_disposed(conn, trigger_id=tid, disposed_action=tag[:200])
        else:  # 腿还没响、人按那个价先做了 ⇒ 撤掉,免得它之后对已买到的份额再推一张执行卡
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE trigger_ledger SET status='disarmed', disarm_reason=%s, "
                    "last_check_at=now(), last_check_result=%s "
                    "WHERE trigger_id=%s AND status IN ('armed','pending_arm')",
                    (tag[:500], tag[:200], tid),
                )
    closed = 0
    closed_ids: list[int] = []
    if side_group == "sell" and not position_open:
        # 仓已清 ⇒ 同单余下的卖腿前提消失(共腿保护同 court_dispose_plan:别的活单还引用的腿不动)
        with conn.cursor(row_factory=tuple_row) as cur:
            cur.execute(
                "UPDATE trigger_ledger SET status='disarmed', disarm_reason=%s "
                "WHERE playbook_id = %s::uuid AND status IN ('armed','pending_arm') "
                "AND NOT EXISTS (SELECT 1 FROM trade_plans other "
                "  WHERE other.plan_id::text <> %s "
                "    AND other.status IN ('born','provisional','armed','triggered','partial') "
                "    AND other.legs @> jsonb_build_array("
                "          jsonb_build_object('trigger_id', trigger_ledger.trigger_id))) "
                "RETURNING trigger_id",
                (
                    f"{FILL_CONSUMED_PREFIX}清仓后同单余腿(前提「有仓」已消失 · 矩阵 G13)",
                    plan_id,
                    plan_id,
                ),
            )
            closed_ids = [int(r[0]) for r in cur.fetchall()]
            closed = len(closed_ids)
    if target != str(plan["status"]):
        transition_plan(conn, plan_id, to_status=target, actor="record_execution")
    if consumed is not None or closed:
        sync_mirror(conn, str(plan["code"]))
    # `from_status` / `consumed_kind` / `closed_ids` 是撤回记录:成交被冲正(`void_execution`)时按它逐项还原
    out: dict[str, Any] = {
        "plan_id": plan_id,
        "status": target,
        "from_status": str(plan["status"]),
        "consumed_leg": int(consumed["trigger_id"]) if consumed is not None else None,
        "consumed_kind": str(consumed["status"]) if consumed is not None else None,
        "legs_left": len(left) + max(resident_left, 0),
        "legs_closed": closed,
        "closed_ids": closed_ids,
    }
    logger.info(f"[trade_plans] 成交落单 {plan['code']} {out}")
    return out


def undo_fill_links(conn: Any, links: list[dict[str, Any]], *, reason: str) -> list[str]:
    """成交被冲正 ⇒ 按成交当时落下的撤回记录逐项还原(矩阵「撤销成交」格 · `void_execution` 同事务调).

    `links` = `_settle_fill_on_plan` 的执迹(`record_decision._link_fill_to_plan` 记进成交决策的 update_log)。逐项:
    ① 单:**现状仍是这笔成交落成的状态**才退回 `from_status`(之后又被别的成交 / 人裁推进过 ⇒ 不动,回执点名交人);
    ② 被消耗的腿:已响的去掉 `fill:` 处置章(回到「响过未处置」· 重报成交时会被再次消耗);没响就被撤的恢复 armed;
    ③ 清仓连带撤的余腿恢复 armed。恢复 armed 前核:仍是本次 `fill:` 撤的 · 未过期 · 身份未被别的 armed 腿占。
    这条退回不走 `_TRANSITIONS`(那张表管的是向前的状态机;冲正是「那笔成交从没发生」,退回是对账,不是迁移)。
    返回回执句列表。
    """
    from src.db.trigger_ledger import sync_mirror  # 局部 import:反向依赖

    notes: list[str] = []
    codes: set[str] = set()
    like = f"{FILL_CONSUMED_PREFIX}%"
    restore_sql = (
        "UPDATE trigger_ledger t SET status='armed', disarm_reason=NULL "
        "WHERE t.trigger_id = %s AND t.status = 'disarmed' AND t.disarm_reason LIKE %s "
        "  AND (t.expiry IS NULL OR t.expiry >= CURRENT_DATE) "
        "  AND NOT EXISTS (SELECT 1 FROM trigger_ledger o WHERE o.status = 'armed' "
        "      AND o.trigger_id <> t.trigger_id AND o.code = t.code AND o.armed_by = t.armed_by "
        "      AND o.trigger_type = t.trigger_type AND o.arm_side IS NOT DISTINCT FROM t.arm_side "
        "      AND COALESCE(o.leg, '') = COALESCE(t.leg, '')) "
        "RETURNING code"
    )
    for ln in links:
        pid = str(ln.get("plan_id") or "")
        if not pid:
            continue
        to_st, from_st = str(ln.get("status") or ""), str(ln.get("from_status") or "")
        with conn.cursor(row_factory=tuple_row) as cur:
            if from_st and to_st and from_st != to_st:
                cur.execute(
                    "UPDATE trade_plans SET status=%s, updated_at=now() "
                    "WHERE plan_id=%s::uuid AND status=%s RETURNING code",
                    (from_st, pid, to_st),
                )
                row = cur.fetchone()
                if row is None:
                    notes.append(
                        f"⚠️ 预案 {pid[:8]} 已不在 {to_st}(之后被推进过)· 未退回 {from_st} · 请人工核"
                    )
                else:
                    codes.add(str(row[0]))
                    notes.append(f"预案 {pid[:8]} {to_st} → {from_st}(成交冲正 · 退回成交前状态)")
            tid = ln.get("consumed_leg")
            if tid is not None:
                if ln.get("consumed_kind") == "fired":
                    cur.execute(
                        "UPDATE trigger_ledger SET disposed_at=NULL, disposed_action=NULL "
                        "WHERE trigger_id=%s AND status='fired' AND disposed_action LIKE %s "
                        "RETURNING code",
                        (int(tid), like),
                    )
                else:
                    cur.execute(restore_sql, (int(tid), like))
                row = cur.fetchone()
                if row is not None:
                    codes.add(str(row[0]))
                    notes.append(f"腿 #{tid} 撤回成交消耗")
                else:
                    notes.append(f"⚠️ 腿 #{tid} 未能撤回(已过期 / 身份被占 / 已被处置)· 请人工核")
            for cid in ln.get("closed_ids") or []:
                cur.execute(restore_sql, (int(cid), like))
                row = cur.fetchone()
                if row is not None:
                    codes.add(str(row[0]))
                    notes.append(f"清仓连带撤的腿 #{cid} 恢复 armed")
                else:
                    notes.append(f"⚠️ 清仓连带撤的腿 #{cid} 未能恢复(已过期 / 身份被占)· 请人工核")
    for c in sorted(codes):
        sync_mirror(conn, c)
    if notes:
        logger.warning(f"[trade_plans] 成交冲正撤回 · {reason[:80]} · " + " / ".join(notes))
    return notes


def unlinked_fill_candidates(
    conn: Any, *, code: str, side_group: str, fill_date: date
) -> list[dict[str, Any]]:
    """成交连不上唯一预案时的候选清单(批2 A-2 · 供 `execution_unlinked` 必办队列行).

    只在 `mark_executed_for_fill` 返 0 且确有候选时有意义 —— 返回空列表 = 这是一笔**计划外成交**
    (那属于人机分歧的范畴,由批2 C-4 的分歧登记承接,不在这里重复报)。
    """
    sides = ("buy", "add") if side_group == "buy" else ("sell", "reduce")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT plan_id, code, side, status, trade_date, expiry, track, source_decision_id
            FROM trade_plans
            WHERE code=%s AND side = ANY(%s)
              -- 🔴 与 `mark_executed_for_fill` ② **逐字同集**(含 born/provisional · PLAN 2.9):
              -- 两处不一致的后果不是少报,是**报错话** —— 那边认得出候选却返 0(多候选),
              -- 这边认不出 ⇒ 返空 ⇒ 被当成「计划外成交」静默掉,必办队列里一行都没有。
              AND status IN ('armed','triggered','partial','born','provisional')
              AND trade_date <= %s AND expiry >= %s
            ORDER BY trade_date DESC
            """,
            (code, list(sides), fill_date, fill_date),
        )
        return [dict(r) for r in cur.fetchall()]
