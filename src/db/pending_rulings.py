"""「决议必达终态」判据的**单一真相**(DEC-173 · 0 LLM · 纯 SQL 常量)

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md

## 为什么单独一个模块

「悬空裁决」有两个消费方 —— MCP 读工具 `query_pending_rulings`(裁决庭/哨兵开场必调)
与本地 0-LLM 体检 job `ledger_health.ruling_orphaned`(每交易日 19:15)。
两处若各写一套判据,迟早出现「工具说有、体检说没有」的自相矛盾 ——
**这正是 DEC-173 全批要治的病(同一个概念两处权威定义,例:pe_static / exit_price)**,
不能在治它的同一批里自己再造一个。故判据只此一份,两边 import。

判据本体的两个要点(改动必须同时想清楚这两条):
1. **载体判定按「同票同向」而非「同 decision_id」**:一场研究会常对同一只票写多条裁决行
   (段0/段1/段4),载体只挂在其中一行上 —— 按 decision_id 严格匹配会把兄弟行全报成悬空。
2. **T+1 降级面**:A 股当日买入禁卖(闸门7)时,当晚裁出的减仓只能记成 `action='hold'`
   + `target_position_pct`(闸门14 又不许 hold 带 evidence_tag)—— 两道闸门交集处的语义黑洞。
   08-06 某股那笔正是这样落的库。**只按 action 扫会整类漏掉。**
   实质性门槛(相对降幅 ≥10% 且绝对 ≥0.5pp)区分「真减仓裁决」与「维持现权重、目标数因
   价格漂移比当前略低」—— 无门槛会把每晚的 hold 全捞进来,噪声淹没真件。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from src.analytics.kill_dynamic_refs import DYNAMIC_REF_PATTERN
from src.core.time_utils import PREV_COURT_NIGHT_START_SQL
from src.db.trade_plans import TERMINAL_STATUS_SQL_IN

# ⚠️ 逐值取自 PG `action_type_enum` 真核(2026-08-08)· 不凭印象写:
#   真枚举 = buy/sell/reduce_30/reduce_50/residual/clear/hold/switch/short_sell/
#            cover_short/phantom_purge/conditional_buy/observe/reject
#   **没有 trim / cover_partial**(那是 spec 文本里的说法 · 与 DB 不同 —— 同 ISSUE-03 族)。
#   `switch` 不列入:换股是双向动作,不必然产生卖出载体义务。
SELL_SIDE_ACTIONS: list[str] = [
    "sell",
    "reduce_30",
    "reduce_50",
    "residual",
    "clear",
    "cover_short",
]

#: 🔴 DEC-327 A-4(2026-11-05)· 证伪「首次命中」的单一口径(必办队列与证据包「上行证伪汇总表」共用 · 别名 `m` = 本班预核行):
#:   之前某班已命中、且那班之后到本班之前庭开过庭(落过任一 daily_council 行)⇒ 那晚的汇总节已答过,本班不再挂;
#:   庭没收工的那晚(11-04 断网同型)不算答过 ⇒ 照挂到庭真开庭为止。
VERDICT_FALSIFIED_FIRST_HIT_SQL = """NOT EXISTS (
              SELECT 1 FROM mechanical_precheck_daily m0
               WHERE m0.scope = 'verdict_falsifier' AND m0.item_key = m.item_key
                 AND m0.verdict = 'hit' AND m0.trade_date < m.trade_date
                 AND EXISTS (
                     SELECT 1 FROM decisions c
                      WHERE c.task_id = 'daily_council' AND c.voided_at IS NULL
                        AND c.created_at > m0.created_at AND c.created_at < m.created_at))"""

#: 🔴 F8(2026-10-13)· 「已办」出口(别名 `m` = 本班预核行):预核行写入之后同票又有一条票级裁决(庭 / 两场作战台 · 未作废)⇒ 已答、退出 ——
#:   与求值器 `verdict_falsifier_eval._SQL_VERDICTS`「之后又裁过 ⇒ 旧行退出」同一口径;不靠 parent 前缀(庭漏传 parent 也算答了);
#:   机械预裁(`court_prerank`)不算。真库用例 `tests/integration/test_f8_verdict_falsified_answered.py`。
VERDICT_FALSIFIED_ANSWERED_SQL = """NOT EXISTS (
              SELECT 1 FROM decisions x
               WHERE x.stock_code = m.code AND x.domain = 'stocks'
                 AND x.decision_class = 'candidate_verdict' AND x.voided_at IS NULL
                 AND x.task_id IN ('daily_council', 'endgame_plan', 'endgame_plan_am')
                 AND x.created_at > m.created_at)"""


def verdict_falsified_where_sql(asof: str | None = None) -> str:
    """必办队列 `verdict_falsified` 与证据包「上行证伪汇总表」共用的行口径(别名 `m` = 预核行 · DEC-327 A-4 · 单一真相).

    四条全在这里,两边只 import:最近一班命中 ∧ 那一班不早于锚日 − 3 ∧ 首次命中(`VERDICT_FALSIFIED_FIRST_HIT_SQL`)∧ 未办(`VERDICT_FALSIFIED_ANSWERED_SQL`)。
    - `asof=None` ⇒ 按「现在」:最近一班不设上限、锚日 = `CURRENT_DATE`(必办队列 · 体检 SQL 无参执行,不能带占位符)
    - `asof=<SQL 表达式>`(如 `%(t)s::date`)⇒ 按「那天」:≤ 那天的最近一班、锚日 = 那天(证据包按庭日渲染)

    🔴 #1106(2026-11-12)· 原汇总表只抄了前一条与首次命中,漏了「近 3 天」与「已办」两条 ⇒ 庭当夜对同票落了新裁决后,
    队列已退出而汇总表照列;20:14 那一班之后求值器停跑 3 天以上,队列已空而汇总表照列旧班。真库用例
    `tests/integration/test_1106_falsified_first_hit_parity.py` 同一份造数两边逐条对拍。
    """
    cap = f" AND trade_date <= {asof}" if asof else ""
    anchor = asof or "CURRENT_DATE"
    return (
        "m.scope = 'verdict_falsifier' AND m.verdict = 'hit'\n"
        "          AND m.trade_date = (SELECT MAX(trade_date) FROM mechanical_precheck_daily\n"
        f"                               WHERE scope = 'verdict_falsifier'{cap})\n"
        f"          AND m.trade_date >= {anchor} - 3\n"
        f"          AND {VERDICT_FALSIFIED_FIRST_HIT_SQL}\n"
        f"          AND {VERDICT_FALSIFIED_ANSWERED_SQL}"
    )


#: 卖出侧动作的 SQL `IN (...)` 片段 —— 供**无参执行**的体检 SQL 内联用(`LEDGER_CHECKS`)。
#: 🔴 为什么要它:`ledger_check_sql()` 的两个消费方(`_ledger_health_rows` / `ledger_health._CHECKS`)
#:   都是 `cur.execute(sql)` **不传参**,所以体检 SQL 里不能出现 `%(...)s` 占位符;
#:   而卖出侧动作清单必须与 `SELL_SIDE_ACTIONS` **同源**(它是本文件的单一真相)。
#:   ⇒ 从常量派生字面量,而不是在 SQL 里手抄第二份清单。
_SELL_ACTIONS_SQL_IN: str = ", ".join(f"'{a}'" for a in SELL_SIDE_ACTIONS)

# ── T+1 降级减仓判据的数值门槛(单一真相 · SQL 与 Python 两侧同源)────────────────
# ⚠️ DEC-173 批3 A1(ISSUE-23)· 本判据从「悬空裁决」一处扩用到**胜负方向**一处:
#   同一条 hold 行,既要被 query_pending_rulings/ledger_health 认成「待办的减仓裁决」,
#   也要被 winrate_strata/校准/影子仓认成「卖侧」。两处若各写一份门槛 = 同一概念两处定义
#   = DEC-173 全批要治的病。故门槛只此一份,SQL 走 t1_deferred_reduce_sql()、
#   Python 走 is_t1_deferred_reduce(),两者由 tests/unit/test_dec173_t1_deferred_reduce.py 对拍。
# 门槛口径:position_before / target_position_pct 均为 **0-1 分数**(0.0549 = 5.49% · 2026-08-08 真核值域)。
T1_DEFERRED_REDUCE_REL_MAX = 0.90  # 相对降幅 ≥10%(target ≤ before × 0.90)
T1_DEFERRED_REDUCE_ABS_MIN = 0.005  # 绝对降幅 ≥0.5pp(before − target ≥ 0.005)


def t1_deferred_reduce_sql(alias: str | None = "d") -> str:
    """渲染「T+1 降级减仓」SQL 判据(alias=None 时不加表前缀)。

    ⚠️ 常量内联进 SQL 字面量 —— 两个门槛都是本模块的模块级 float 常量(非用户输入 · 无注入面)。
    """
    a = f"{alias}." if alias else ""
    return (
        f"({a}action_type::text = 'hold'"
        f" AND {a}target_position_pct IS NOT NULL"
        f" AND {a}position_before IS NOT NULL"
        f" AND {a}target_position_pct <= {a}position_before * {T1_DEFERRED_REDUCE_REL_MAX}"
        f" AND {a}position_before - {a}target_position_pct >= {T1_DEFERRED_REDUCE_ABS_MIN})"
    )


def is_t1_deferred_reduce(
    action_type: object, target_position_pct: object, position_before: object
) -> bool:
    """行级判定:这条 hold 其实是被 T+1 推迟的减仓吗?(与 t1_deferred_reduce_sql 同判据)

    非 hold / 缺任一权重 / 降幅不够门槛 → False(缺列与「不是」不可区分是**故意**的:
    调用方必须保证 SELECT 出这两列 · 由 tests 源文本守卫钉死各读侧 SQL,详 A1 交付说明)。
    """
    if str(action_type) != "hold":
        return False
    if target_position_pct is None or position_before is None:
        return False
    try:
        tgt = float(target_position_pct)  # type: ignore[arg-type]
        before = float(position_before)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return tgt <= before * T1_DEFERRED_REDUCE_REL_MAX and before - tgt >= T1_DEFERRED_REDUCE_ABS_MIN


# 卖出侧裁决 + T+1 降级面(hold + 目标权重实质性下调)· 参数 %(days)s / %(sell_actions)s / %(limit)s
PENDING_RULINGS_SQL = f"""
SELECT d.decision_id, d.created_at, d.stock_code AS code, s.name, d.action_type,
       d.task_id, d.target_position_pct, d.position_before,
       -- 🔴 DEC-215 §1.3 / PLAN 6.6-6.7 · 列改名 `position_size` → `intent_pct`。
       --    ⚠️ **这里读的确实是意图列,不是笔误**:本面把它与 `target_position_pct`
       --    (庭写的目标权重)并排给 LLM 看,两者**同为意图尺度所以可比**;
       --    换成派生真占比会让「裁决说减到 5pct,现在还在 13pct」这类对照变成拿两把尺子量。
       --    改名之后这层语义在**列名上就写着**,不必再靠注释守(那已复发三次)。
       h.quantity_shares, h.intent_pct, h.holding_horizon,
       -- 2026-08-31(DEC-209)· 判据从**当前状态**改成**历史事实**。
       -- ⚠️ 本段刻意不写百分号:psycopg 在 SQL 注释里照样解析占位符(铁律 38 第三条),
       --    裸百分号会让整条查询抛 incomplete placeholder。数字一律写 pct。
       --
       -- 病:原判据 `status NOT IN ('expired','vetoed','executed')` 问的是「**现在**有没有
       -- 活载体」,而本项要答的是「这条决议**有没有被人派过单**」——那是历史事实不是当前状态。
       -- 两者必然在一处分叉:`close_trigger._sweep_with_conn` 每天 15:25 会把**当日 triggered
       -- 未成交**的预案收走(2026-08-31 当时是转 `expired`;DEC-211 §1.2 起改为复位回 `armed`
       -- 并清 `triggered_at` —— 口径变了,但「当晚它已不在 triggered 上」这一点没变),
       -- 于是**一张当天正常触发、正常推卡的预案,当晚就被本判据读成「从来没有载体」**。
       --
       -- 实证(2026-08-31 真核):XXXXXX decision `446ca1cf` 目标权重 5pct → plan `ea185dcb`,
       -- 两条腿当天 09:26 / 14:48 **全部 pass 且全部推卡**(飞书 alert 1558/1600 卖出激活),
       -- 15:25 转 expired,15:41 eod_log 调本工具 ⇒ 报 missing_carrier「无任何载体承接」。
       -- 二阶后果更贵:裁决庭见 missing_carrier 就补载体 ⇒ **XXXXXX 八月建了 9 张减仓单
       -- (8 张出自 position_court),4 张真触发过,而仓位至今 13.19pct** —— 自我维持的循环:
       -- 履职 → 转终态 → 被读成「没载体」→ 再建一张。plan 自己的 note 写着「本票 08-10
       -- 以来 5 张同向减仓单全灭,共因是**载体寿命**而非价格」:症状看见 5 次,根因在这行 SQL。
       --
       -- ⇒ 只排除 `vetoed`(载体被庭否决 = 等于没派过单);`expired`/`executed`/`unchecked`
       --    一律算**承接过**。载体自身的毛病(空转腿 / 死腿 / 到期没触发)归 dead_leg、
       --    orphan_leg、leg_never_fires 那几项管 —— **本项只答「有没有人派过单」**。
       (SELECT count(*) FROM trade_plans tp
         WHERE tp.code = d.stock_code
           AND tp.status <> 'vetoed'
           AND tp.side IN ('sell', 'reduce', 'trim', 'clear', 'reduce_50', 'reduce_30')
           AND tp.trade_date >= d.created_at::date) AS plan_n,
       -- 同上:腿只要**为这条决议建过**就算承接(`armed_at` 窗口已保证归属),不要求此刻仍
       -- `armed` —— 一条响过的腿是「派过单」的最强证据,不是「没派单」。
       (SELECT count(*) FROM trigger_ledger tl
         WHERE tl.code = d.stock_code AND tl.arm_side = 'sell'
           AND tl.armed_at >= d.created_at - interval '6 hours') AS sell_trigger_n,
       -- 🔴 2026-09-08 治本 · 载体第三面:**滚存复述**型裁决(pending_work #475 / #480)。
       --
       -- 病:上面两个子查询的时间锚都钉在**这条裁决自己的诞生时刻**
       -- (`tp.trade_date >= d.created_at::date` / `tl.armed_at >= d.created_at - 6h`)。
       -- 那个锚对「新指令」是对的 —— 问「有没有人**为它**派过单」。
       -- 但庭每晚会**复述同一个目标权重**(仓没动、判断没变 ⇒ 照写一条 hold + 同一个
       -- target_position_pct),而载体是**首夜**那一条建的 ⇒ 载体的生日早于今晚这条裁决
       -- ⇒ 两个子查询双双为 0 ⇒ **每晚多一条假阳性,而仓位其实全程被一张活单罩着**。
       --
       -- 实证(2026-09-08 18:15 真跑本 SQL · 4 条 pending **全部**是这一型,真缺口 0 条):
       --   `1e47aaff` 09-08 XXXXXX 目标 8.0pct  ← 活载体 `ad6599c5` armed 09-03 到期 09-30 目标 8.0pct
       --   `af998615` 09-08 XXXXXX 目标 9.5pct  ← 活载体 `e1461786` armed 09-01 到期 09-30 目标 9.5pct
       --   `c1c7b2bc` 09-08 XXXXXX 目标 5.0pct  ← 活载体 `cff2a76d` armed 09-03 到期 09-30 目标 5.0pct
       --   `ce6950d9` 09-07 XXXXXX 目标 5.0pct  ← 同上一张
       -- ⚠️ **两条台账的机理陈述都要订正**:`#475` 写「判据按 decision_id 找载体」——
       --   本文件抬头第 1 点早就写死了「按同票同向而非同 decision_id」,SQL 也确实
       --   `tp.code = d.stock_code`。真根因是**时间锚**,不是匹配键。
       --   `#480` 写「300137 目标 5.0pct 确实零 armed 预案」= 真缺口 —— 现查 `cff2a76d`
       --   就是 armed 的;那一晚**没有**真缺口,4 条全是噪声。
       --
       -- 判据 = 系统**已有**的「一个预案」身份定义,不另造第二套(`trade_plans.py` :50
       --用户2026-09-07 拍板:(略)):
       --   同 code ∧ 卖出侧 ∧ **此刻仍活着**(非终态 ∧ 未过期)∧ 目标权重不比本裁决浅。
       -- ⚠️ 为什么是「不比裁决浅」而不是「相等」:庭复述时目标数会随价格微漂
       --   (真核 300502 连三夜 0.143693 / 0.140304 / 0.141390)。严格相等 ⇒ 漂一点点就
       --   重新报假阳性 ⇒ 庭见「无载体」再建一张 = **XXXXXX 八月 9 张减仓单**那个自我维持
       --   循环换个形态复发。容差直接复用本模块**已有**的实质性门槛
       --   `T1_DEFERRED_REDUCE_ABS_MIN`(0.5pp)—— 它的定义原文就是「区分真减仓裁决与
       --   目标数因价格漂移比当前略低」,正是此处要区分的同一件事,不是新拍的数。
       -- ⇒ 真收紧(如 9.5pct → 5.0pct)差 4.5pp > 0.5pp ⇒ **照报**,一个字没放宽。
       -- ⚠️ 与上面两面的分工:那两面问「有没有人为它派过单」(历史事实 · expired 也算),
       --   本面问「此刻有没有一张活单已经在办同一件事」⇒ 本面**必须要求活态**,
       --   否则一张三天前就过期的单会把今晚的复述静默销掉。
       (SELECT count(*) FROM trade_plans tp
         WHERE tp.code = d.stock_code
           AND tp.status NOT IN ({TERMINAL_STATUS_SQL_IN})
           AND tp.expiry >= CURRENT_DATE
           AND tp.side IN ('sell', 'reduce', 'trim', 'clear', 'reduce_50', 'reduce_30')
           AND tp.target_position_pct IS NOT NULL
           AND d.target_position_pct IS NOT NULL
           AND tp.target_position_pct
               <= d.target_position_pct + {T1_DEFERRED_REDUCE_ABS_MIN}) AS restated_carrier_n,
       -- 🔴 **第四面 · 「庭显式撤回」**(`pending_work #483` · 2026-09-08 · `#475` 修法 (b))
       --
       -- 前三面都在问「有没有人**接**这条裁决」,第四类终态问的是另一件事:
       -- **「这条裁决还要不要了」** —— 一条**真**悬空裁决(庭裁了买/卖、确实零载体零成交),
       -- 若庭后来判定「已经不要了」,此前**没有任何写口能给它盖终态**:
       -- `review_trade_plan(court_dispose)` 要 `plan_id`、`manage_trigger(court_ruling)` 要
       -- `trigger_id`,而 missing_carrier 按定义两者皆无。
       -- ⇒ 现状是靠 `days_back`(MCP 默认 3 / `ledger_health` 7)把它**熬出窗口**
       -- = **靠遗忘不是靠销账**,与 DEC-171「决议必达终态」直接冲突
       -- (XXXXXX 那 25 条卖出令立的正是这条疫苗)。
       --
       -- **不新造机制**(台账明写「别和 DEC-213 §1.2 的显式 supersede 各造一套」):
       -- 复用**已经存在**的两个原语 —— `decisions.parent_decision_id` + `action_type='reject'`。
       -- 判据要求**两者同时成立**且子决策晚于父裁决:
       --   · 只有 `reject` 而无 parent = 现存的常规用法(「这个候选我不做」· 13 行里 12 行如此),
       --     它**不销任何东西**;
       --   · 指着某条裁决说 reject = 「那条指令我撤回」,这才是终态。
       -- ⇒ 语义不重叠、不需要新列、不需要新工具,`record_decision` 现有写口即可表达。
       (SELECT count(*) FROM decisions x
         WHERE x.parent_decision_id = d.decision_id
           AND x.action_type::text = 'reject'
           AND x.created_at >= d.created_at) AS court_withdrawn_n,
       -- 🔴 2026-10-13 · 第五面「分歧态下的作战计划持仓剧本」(pending_work #897 · DEC-283 × DEC-236)。
       --
       -- 病:持仓分歧态 open 时,`record_trade_plan` 对本仓 origin=position_court 的卖出 / 减仓
       -- 预案**整单拒收**(divergence_release 只收 kill_hit / user_agreed)⇒ 庭的减仓裁决**没有
       -- 任何预案能落**;DEC-283 起它唯一的合法载体是作战计划 `holdings_scripts[].sell_plan`
       -- (DEC-285 ② 必填 · 白天执行官按条下指令)。前四面都不认这个载体 ⇒ 每夜一条庭无法
       -- 处置的必办行(实证 10-12 夜庭 XXXXXX reduce_30 → 16pct `db1517ec` · 分歧 open)。
       --
       -- 判据(庭登记时的建议原样 · 刻意收窄):分歧 open ∧ 裁决之后(含当夜)有作战计划给本仓
       -- 写了非空 sell_plan。⚠️ **不放宽到「有 sell_plan 就算」**:无分歧时庭照常能建预案,
       -- 那时只认剧本会让「该建的机械腿没建」从此无人看见。
       (SELECT count(*) FROM battle_plan_daily bp
          CROSS JOIN LATERAL jsonb_array_elements(
              CASE WHEN jsonb_typeof(bp.holdings_scripts) = 'array'
                   THEN bp.holdings_scripts ELSE '[]'::jsonb END) hs
         WHERE bp.plan_date >= (d.created_at AT TIME ZONE 'Asia/Shanghai')::date
           AND hs->>'code' = d.stock_code
           AND jsonb_typeof(hs->'sell_plan') = 'array'
           AND jsonb_array_length(hs->'sell_plan') > 0
           AND EXISTS (SELECT 1 FROM holding_thesis ht
                        WHERE ht.code = d.stock_code AND ht.status = 'active'
                          AND ht.divergence->>'state' = 'open')) AS battle_script_carrier_n,
       -- 🔴 2026-08-30 治本 · 「已被成交了结」也是一种终态,而且是最强的那种。
       --
       -- 病:本面此前只问「有没有**载体**」,不问「这条裁决**是不是已经被执行掉了**」。
       -- 实证 XXXXXX 某股:08-03/04/05 三条 reduce_50 全无载体 ⇒ 三条都进队;
       -- 而 08-06 15:48 该仓**整仓清掉**(decision 6c9f264d · decision_class='execution' ·
       -- user_dialogue),减半的目标被**超额完成**。三条裁决自那一刻起客观已了结,
       -- 队列却照报 —— 只是靠 days_back 默认 3 天把它们熬出窗口,不是靠销账。
       -- ⇒ 「无载体」与「无终态」被当成了同一件事,而它们不是:
       --   人直接在券商端卖掉 = 没有载体但有终态,这条路径**完全合法**(DEC-332 前的人执行期 · 现执行官指令即成交)。
       --
       -- 判据两条(任一即算了结 · 都要求发生在**该裁决之后**,防止拿更早的成交去销新裁决):
       --   ① 同 code 之后有 decision_class='execution' 的卖出侧回报;
       --   ② 同 code 的持仓在该裁决之后被 closed(清仓 = 比任何 reduce 都彻底)。
       -- ⚠️ 刻意**不比对数量/目标权重是否达标** —— 那需要成交明细逐笔配平,
       --    是 `execution_unlinked` 那条线的活;本面只判「还该不该催」。
       -- 🔴 2026-08-31 补账户对齐 —— 首版两条子查询都只按 `code` 相关,而
       --    `holdings` 主键是 `(account_id, code)`(migration 0078),`intraday_catalyst`
       --    是真实存在的 100 万打板 sleeve(migration 0087 · decisions/holdings 均有 FK)
       --    ⇒ 平掉打板 sleeve 的 t1 仓,会把 `main` 账户上一条 reduce 裁决一起销掉。
       --    ⚠️ `decisions.account_id` 对期货/生猪域是 NULL(0078 只回填了 stocks='main')
       --    ⇒ 两侧统一 COALESCE 到 'main',而不是写 `=`(NULL = NULL 为 NULL,会静默漏判)。
       (SELECT count(*) FROM decisions x
         WHERE x.stock_code = d.stock_code
           AND COALESCE(x.account_id, 'main') = COALESCE(d.account_id, 'main')
           AND x.decision_class = 'execution'
           AND x.action_type::text = ANY(%(sell_actions)s)
           AND x.created_at >= d.created_at) AS settled_exec_n,
       (SELECT count(*) FROM holdings hc
         WHERE hc.code = d.stock_code
           AND hc.account_id = COALESCE(d.account_id, 'main')
           AND hc.closed_at IS NOT NULL
           AND hc.closed_at >= d.created_at) AS settled_closed_n
FROM decisions d
LEFT JOIN stocks s ON s.code = d.stock_code
LEFT JOIN holdings h ON h.code = d.stock_code AND h.closed_at IS NULL
WHERE d.created_at >= now() - make_interval(days => %(days)s)
  AND d.decision_class <> 'execution'
  -- 🔴 2026-10-14 · 盘中执行官指令不是裁决(DEC-283 D7 · 指令本体 = decisions 行 + 指令账 `desk_directives`)。
  --    病:10-14 上午场卖 XXXXXX 指令 `70e731ab` 被本面报成 missing_carrier,而该仓的庭裁决载体
  --    (position_court 预案 138b2ea0 · close 腿 + 条件腿)全在位 —— 指令是**执行那条裁决的动作**,
  --    它的终态住指令账(`user_response` followed / vetoed / no_reply · 段 C 打分),不住预案台账。
  --    不排除 ⇒ 庭每晚见「无载体」就再补一张减仓单 = XXXXXX 八月 9 张减仓单那个自我维持循环换个入口复发。
  AND NOT EXISTS (SELECT 1 FROM desk_directives dd WHERE dd.decision_id = d.decision_id)
  AND (
        d.action_type::text = ANY(%(sell_actions)s)
        OR {t1_deferred_reduce_sql("d")}
      )
ORDER BY d.created_at DESC
LIMIT %(limit)s
"""


def is_ruling_discharged(row: Mapping[str, Any]) -> bool:
    """一行 `PENDING_RULINGS_SQL` 结果**是否已达终态** · 两个消费方共用的单一判据.

    🔴 **2026-08-31 建 · 它治的是一次真实的口径分裂,不是预防性抽象。**

    `PENDING_RULINGS_SQL` 有两个消费方:
    · `holdings_read.query_pending_rulings_pg`(MCP 工具 + 18:20 运维日报);
    · `ledger_health.ruling_orphaned`(19:15 本地 0-LLM 体检)。
    本文件抬头(:8)早就写死了纪律 ——「两处若各写一份门槛 = 同一概念两处定义
    = DEC-173 全批要治的病」,而 2026-08-30 加 `settled_*` 两列时**只改了前一个消费方**:
    体检侧仍只减载体 ⇒ 同一条被券商端成交了结的裁决,**工具说没有、体检说有**,
    而且能不一致地并存 7 天(体检窗 `days=7`)。这正是那句注释预言过的形状。

    ⇒ 判据从此只此一份,两边 import。**新增终态形态时改这里,两个消费方自动同步。**

    终态两类(任一成立即算了结):
    - **有载体** —— `trade_plans` 或卖出侧 `trigger_ledger` 腿承接了它
      (载体自身的终态由 `playbook_outcomes` 结算,不在本面重复催);
    - **已被成交/清仓了结** —— 同账户同票在该裁决**之后**有卖出侧成交回报,
      或该仓被 closed。人直接在券商端卖掉 = 没有载体但有终态,**这条路径完全合法**
      (DEC-332 起机器按执行官指令记成交 · 系统不下真实委托)。

    ⚠️ **刻意不比数量/目标权重**(用户2026-08-31 拍板维持):逐笔配平是另一条线的活。
    代价是「一笔小额卖出销掉一条 reduce_50」在本面无痕 ⇒ 已由
    `LEDGER_CHECKS['ruling_settled_shortfall']`(`queue=False` · 只进周会存量档)接住。
    """
    # 🔴 DEC-211 §1.1 / PLAN 2.11(2026-09-02)· 加**方向中立**的 `trigger_n`。
    #   买入侧那一面(`MISSING_CARRIER_BUY_SQL`)数的是买侧腿,塞进 `sell_trigger_n` 会让
    #   字段名说假话;而判据必须只此一份(本函数的 docstring 就是为这条立的)⇒ 加一个中立键,
    #   老行没有它 ⇒ 恒 0 ⇒ 卖出侧那一面一个字都不受影响。
    #   ⚠️ **advisory 观察腿也算载体**(CLAUDE.md 系统使命段「必须落预案腿,advisory 观察腿亦可」):
    #     本函数只问「有没有人接这条裁决」,不问接得够不够硬 —— 那是 tier 的事。
    # 🔴 2026-09-08(pending_work #475 / #480)· 第三面 `restated_carrier_n` = **滚存复述**。
    #   前两面的时间锚钉在裁决自己的诞生时刻 ⇒ 庭跨夜复述同一目标权重时,首夜建的活单
    #   两面都看不见。判据与容差的完整理由写在 `PENDING_RULINGS_SQL` 该子查询上方
    #   (唯一全文 · 此处不复制)。老行没有这个键 ⇒ 恒 0 ⇒ 加它不改变任何既有行为。
    # 🔴 2026-09-08(pending_work #483)· 第四类终态 `court_withdrawn_n` = **庭显式撤回**。
    #   前三面问「有没有人接」,它问「还要不要了」—— 一条真悬空裁决若庭判定「不要了」,
    #   此前没有任何写口能盖终态,只能靠 `days_back` 熬出窗口(= 靠遗忘不是靠销账,
    #   与 DEC-171「决议必达终态」冲突)。判据与「为什么不新造机制」写在
    #   `PENDING_RULINGS_SQL` 该子查询上方(唯一全文)。老行没有这个键 ⇒ 恒 0 ⇒ 不改变既有行为。
    # 🔴 2026-10-13(pending_work #897)· 第五面 `battle_script_carrier_n` = **分歧态下的作战计划持仓剧本**。
    #   分歧 open 时卖出侧预案被 DEC-236 闸整单拒收,庭的减仓裁决唯一能落的载体是作战计划的
    #   `sell_plan`(DEC-283 · DEC-285 ②)。判据与「为什么只在分歧 open 时认」写在
    #   `PENDING_RULINGS_SQL` 该子查询上方(唯一全文)。老行没有这个键 ⇒ 恒 0 ⇒ 不改变既有行为。
    carrier_n = (
        int(row.get("plan_n") or 0)
        + int(row.get("sell_trigger_n") or 0)
        + int(row.get("trigger_n") or 0)
        + int(row.get("restated_carrier_n") or 0)
        + int(row.get("battle_script_carrier_n") or 0)
    )
    return carrier_n > 0 or int(row.get("court_withdrawn_n") or 0) > 0 or is_settled_by_fill(row)


def is_settled_by_fill(row: Mapping[str, Any]) -> bool:
    """「**被成交 / 清仓了结**」那一半判据 —— `is_ruling_discharged` 的第二类,单独可调。

    🔴 DEC-213 §1.1 / PLAN 4.4(2026-09-03)· 提出来的理由与 `is_ruling_discharged`
    当初被提出来的理由**一模一样**:第三个消费方来了。

    出场结构上线后,卖出侧预案的寿命 = `realize_deadline`(不再当日死),于是
    `plan_survival` 存活核每天都要回答一句「这张卖出单是不是已经被成交了结了」——
    若它自己再写一份「有没有卖出成交」的判据,就又是同一概念两处定义
    (本文件抬头 :8 那条纪律,2026-08-30 已经栽过一次:工具说没有、体检说有,
    还能不一致地并存 7 天)。⇒ 判据只此一份,三个消费方 import 同一个函数。

    ⚠️ 与 `still_held is False`(前提消失)是**两件事**:清仓了 ⇒ 两者都成立;
    只兑现了 50% ⇒ 仓还在(前提没消失)但这条裁决已被成交承接(本函数为真)。
    """
    return int(row.get("settled_exec_n") or 0) + int(row.get("settled_closed_n") or 0) > 0


#: 判据用的中间计数列 —— **不外泄给 LLM**(两个读方 pop 它们之后才把行交出去)。
#: 🔴 2026-09-08 建 · 它治的是一个**已经成形的**复制品:`holdings_read` 里买入侧与卖出侧
#:   **各手抄了一份**要 pop 的键名元组(:2159 / :2317),而且两份内容还不一样。加第三面
#:   `restated_carrier_n` 时若照抄第三遍,下一个人加第四面必漏其中一处 —— 漏的表现不是
#:   报错,是**一个判据中间量静默出现在给庭看的行里**(同本文件抬头那条纪律的形状)。
#: ⇒ 清单只此一份,两个读方 import;新增判据列时**只改这里**。
#: ⚠️ 两侧并集即可:`pop(k, None)` 对不存在的键是安全的,而分成两份正是要治的病。
JUDGE_ONLY_KEYS: tuple[str, ...] = (
    "plan_n",
    "sell_trigger_n",
    "trigger_n",
    "restated_carrier_n",
    "battle_script_carrier_n",
    "court_withdrawn_n",
    "settled_exec_n",
    "settled_closed_n",
)


# ────────────────────────────────────────────────────────────
# 悬空**买入**裁决(🔴 DEC-211 §1.1 / PLAN 2.11 · 2026-09-02)
# ────────────────────────────────────────────────────────────
# 上面那面是**卖出侧专用**(`SELL_SIDE_ACTIONS` · `tp.side IN (sell…)` · `tl.arm_side='sell'`)。
#
# 🔴 **为什么现在必须补买入侧**:PLAN 2.2 把闸门 15 对庭的 `conditional_buy` 松掉了
#   (载体唯一 ⇒ 庭的载体是预案腿,不该被写口逼着直挂触发器)。松掉之前,「庭裁了却没有
#   任何载体」这一态至少会被**写口 raise** 挡住;松掉之后,买入侧**没有任何探针会报** ——
#   PLAN 2.2 / DEC-211 §1.1 原文写的「载体义务由 `missing_carrier` 探针承接」在施工时
#   现查**不成立**(那一面只数卖出侧),故本项按总控 2026-09-02 裁定新增。
#
# 判据(与卖出侧那面同形,只换方向):
#   `conditional_buy` 裁决 ∧ 无买入侧预案 ∧ 无买侧腿 ∧ 之后无买入成交。
# ⚠️ **advisory 观察腿算载体**:`record_decision(armed_triggers)` 落的观察腿是合法承接
#   (CLAUDE.md 系统使命段)⇒ 有它就不报。本项要抓的是「一条腿都没有」,不是「腿不够硬」。
MISSING_CARRIER_BUY_SQL = f"""
SELECT d.decision_id, d.created_at, d.stock_code AS code, s.name, d.action_type,
       d.task_id, d.target_position_pct, d.position_before,
       -- 🔴 DEC-215 §1.3 / PLAN 6.6-6.7 · 列改名 `position_size` → `intent_pct`。
       --    ⚠️ **这里读的确实是意图列,不是笔误**:本面把它与 `target_position_pct`
       --    (庭写的目标权重)并排给 LLM 看,两者**同为意图尺度所以可比**;
       --    换成派生真占比会让「裁决说减到 5pct,现在还在 13pct」这类对照变成拿两把尺子量。
       --    改名之后这层语义在**列名上就写着**,不必再靠注释守(那已复发三次)。
       h.quantity_shares, h.intent_pct, h.holding_horizon,
       -- 载体① 买入侧预案:只排除 `vetoed`(被庭否 = 等于没派过单)· 其余一律算承接过。
       -- 口径与卖出侧那面逐字同源(DEC-209:问的是「有没有人派过单」这个**历史事实**,
       -- 不是「此刻还活着吗」)。
       (SELECT count(*) FROM trade_plans tp
         WHERE tp.code = d.stock_code
           AND tp.status <> 'vetoed'
           AND tp.side IN ('buy', 'add')
           AND tp.trade_date >= d.created_at::date) AS plan_n,
       -- 载体② 买侧腿(**含 advisory 观察腿** · 见上方注释)
       -- 🔴 **但排除 `ignition_watch_materialize`**(2026-09-08 ·用户追问(略)时抓到):
       --    本函数问的是「**有没有人接这条裁决**」,而那个 0-LLM 班是给方向图**全部** key_stock
       --    无差别挂研究层观察腿的(DEC-214 §1.5 要求 · 当日从 6 条补到 52 条),
       --    **跟这条裁决存不存在毫无关系**。不排除的话:任何一条落在方向 key_stock 上的
       --    `conditional_buy`,哪怕庭一条载体都没建,也会凭空显得「有人接了」⇒ 本探针静默。
       --    实证(2026-09-08 现查):XXXXXX 那条 `conditional_buy` 的 trigger_n=4,**其中 2 条是它挂的**
       --    (那一条另有 2 条真载体所以结论没变 —— 但下一条零载体的裁决就会被它盖住)。
       --    ⚠️ 这是**假阴性**:探针绿着而裁决无人承接 —— 比假阳性贵得多(它不吵,所以没人会去看)。
       (SELECT count(*) FROM trigger_ledger tl
         WHERE tl.code = d.stock_code AND tl.arm_side = 'buy'
           AND tl.armed_by IS DISTINCT FROM 'ignition_watch_materialize'
           AND tl.armed_at >= d.created_at - interval '6 hours') AS trigger_n,
       -- 载体③ **滚存复述**(与卖出侧那面逐条同源 · 只换方向 · 2026-09-08)。
       -- 病因、实证与容差理由**全文在卖出侧那一段**,这里不复制(复制必漂 · 铁律 40.3 #1):
       -- 两个时间锚都钉在本裁决的诞生时刻 ⇒ 庭跨夜复述同一个 `conditional_buy` 目标权重时,
       -- 首夜建的那张活单看不见 ⇒ 假阳性。买入侧此刻队列虽只 1 条且已 discharged
       -- (`23e8ea3d` 09-08 XXXXXX 有当日新建的 `0d2eda6c`),但**机理与卖出侧一字不差**,
       -- 只是 `conditional_buy` 目前没有跨夜复述的样本 —— 等出现再修 = 又一次「症状驱动」。
       -- 方向反过来:买入侧「不比裁决浅」= 载体目标**不低于**裁决目标(建得不比要求少)。
       (SELECT count(*) FROM trade_plans tp
         WHERE tp.code = d.stock_code
           AND tp.status NOT IN ({TERMINAL_STATUS_SQL_IN})
           AND tp.expiry >= CURRENT_DATE
           AND tp.side IN ('buy', 'add')
           AND tp.target_position_pct IS NOT NULL
           AND d.target_position_pct IS NOT NULL
           AND tp.target_position_pct
               >= d.target_position_pct - {T1_DEFERRED_REDUCE_ABS_MIN}) AS restated_carrier_n,
       -- 第四面「庭显式撤回」· 判据与理由**全文在卖出侧那一段**,这里不复制(铁律 40.3 #1)
       (SELECT count(*) FROM decisions x
         WHERE x.parent_decision_id = d.decision_id
           AND x.action_type::text = 'reject'
           AND x.created_at >= d.created_at) AS court_withdrawn_n,
       -- 终态:该裁决之后有**买入侧**成交回报 ⇒ 已经买到了,不该再催
       -- (自主买入是主要成交形态 · 见 PLAN 2.9;账户对齐口径同卖出侧那面)
       (SELECT count(*) FROM decisions x
         WHERE x.stock_code = d.stock_code
           AND COALESCE(x.account_id, 'main') = COALESCE(d.account_id, 'main')
           AND x.decision_class = 'execution'
           AND x.action_type::text IN ('buy', 'conditional_buy')
           AND x.created_at >= d.created_at) AS settled_exec_n
FROM decisions d
LEFT JOIN stocks s ON s.code = d.stock_code
LEFT JOIN holdings h ON h.code = d.stock_code AND h.closed_at IS NULL
WHERE d.created_at >= now() - make_interval(days => %(days)s)
  AND d.decision_class <> 'execution'
  AND d.action_type::text = 'conditional_buy'
ORDER BY d.created_at DESC
LIMIT %(limit)s
"""

# ────────────────────────────────────────────────────────────
# 进庭必办的**方向复核**(DEC-211 §1.3 · event_inbox 通道 · 2026-09-02)
# ────────────────────────────────────────────────────────────
# 存活核(`src/fetch/plan_survival.py` · W2-B)对**要判断**的那几类不机械撤,写一条
# `event_inbox(event_type='plan_review')` 进庭必办:key_stocks 昨在今不在(资金轮出)、
# 论点证伪等。本段只做**读方** —— 「写了没人读」正是本轮全批在治的病。
PLAN_REVIEW_SQL = """
SELECT e.event_id, e.trade_date, e.detected_at, e.code, s.name, e.direction, e.payload
FROM event_inbox e
LEFT JOIN stocks s ON s.code = e.code
WHERE e.event_type = 'plan_review'
  AND e.consumed_at IS NULL
  AND e.trade_date >= CURRENT_DATE - make_interval(days => %(days)s)
ORDER BY e.detected_at DESC
LIMIT %(limit)s
"""

PLAN_SELL_SIDES: list[str] = ["sell", "reduce", "trim", "clear", "reduce_30", "reduce_50"]
PLAN_NON_TERMINAL_STATUS: list[str] = ["provisional", "born", "armed", "triggered", "partial"]

#: 上面两张清单的 SQL `IN (...)` 片段 —— 供**无参执行**的体检 SQL 内联(同 `_SELL_ACTIONS_SQL_IN`
#: 的理由:`ledger_check_sql()` 的两个消费方都是 `cur.execute(sql)` 不传参)。
#: 🔴 派生而不是手抄:枚举的单一真相是上面两行,SQL 里出现第二份 = 下次加状态时必漂。
_PLAN_SELL_SIDES_SQL_IN: str = ", ".join(f"'{x}'" for x in PLAN_SELL_SIDES)
_PLAN_LIVE_SQL_IN: str = ", ".join(f"'{x}'" for x in PLAN_NON_TERMINAL_STATUS)

STUCK_PLANS_SQL = """
SELECT tp.plan_id, tp.code, s.name, tp.side, tp.origin, tp.status, tp.track,
       tp.trade_date, tp.expiry, tp.triggered_at, tp.target_position_pct,
       tp.source_decision_id, tp.court_ruling,
       (h.code IS NOT NULL) AS still_held,
       CASE
         WHEN tp.status = 'triggered'
              AND (tp.triggered_at IS NULL OR tp.triggered_at::date < %(today)s)
           THEN 'stuck_triggered'
         -- 🔴 DEC-211 §1.4 / PLAN 2.11:born 单跨日仍没被放行(而它还没到期)。
         --   0120「pending_arm 对读方 = 不存在」正确地把未放行腿挡在扫描面外,副作用是
         --   born 单在**全部**体检面上都长得像「有活腿的健康单」(L3 F-02 / Q3)——
         --   哨兵 12 个交易日缺席 3 次,那几天的 born 单没有任何机制会推进它们。
         WHEN tp.status = 'born'
              AND tp.trade_date < %(today)s AND tp.expiry >= %(today)s
           THEN 'stuck_born'
         ELSE 'premise_gone'
       END AS stuck_kind,
       GREATEST(0, %(today)s - COALESCE(tp.triggered_at::date, tp.trade_date)) AS stuck_days
FROM trade_plans tp
LEFT JOIN stocks s ON s.code = tp.code
LEFT JOIN holdings h ON h.code = tp.code AND h.closed_at IS NULL
WHERE tp.court_ruling IS NULL
  AND (
        (tp.status = 'triggered'
         AND (tp.triggered_at IS NULL OR tp.triggered_at::date < %(today)s))
     OR (tp.status = 'born'
         AND tp.trade_date < %(today)s AND tp.expiry >= %(today)s)
     OR (tp.side = ANY(%(sell_sides)s)
         AND tp.status = ANY(%(non_terminal)s)
         AND h.code IS NULL)
      )
ORDER BY stuck_days DESC, tp.trade_date
LIMIT %(limit)s
"""

DEAD_LEG_PLANS_SQL = """
SELECT tp.plan_id, tp.code, s.name, tp.side, tp.status, tp.track,
       tp.trade_date, tp.expiry, tp.legs
FROM trade_plans tp
LEFT JOIN stocks s ON s.code = tp.code
WHERE tp.status = ANY(%(non_terminal)s)
ORDER BY tp.trade_date DESC
LIMIT %(limit)s
"""

# ────────────────────────────────────────────────────────────
# 空转腿(批2 B-3 · 2026-08-09)· **探测面补 `trigger_ledger`**
# ────────────────────────────────────────────────────────────
# 上面那段只 `FROM trade_plans`,而**盘中价格腿的条件根本不住在那**:
# P0-1 分流后 sweet/pullback_entry/intraday_stop/conditional_exit 的
# `mechanical_checks` 住 `trigger_ledger`,plan 的 legs 里只剩一个 `trigger_id` 引用。
# ⇒ 体检⑨ 从设计上就看不见 ledger 腿(不是漏写一行 SQL,是探测面选错了表)。
#
# ⚠️ **只扫 `status='armed'`** —— 与 FIXPLAN 的「2→7」口径不同,这是刻意的:
#   「永远不会响」只对**还会被扫的腿**成立。`fired` 已经响过、`disarmed` 已经解除,
#   把终态腿算进「空转」是把历史当现状(真核 @2026-08-09 17:29:带 `all` 的 ledger 腿
#   disarmed 4 / fired 4 / armed **1**;若照 FIXPLAN 全算会报 9 条,其中 8 条无事可做)。
#   报一条无事可做的命中 = 训练读的人忽略这张表,比不报更坏。
DEAD_LEG_LEDGER_SQL = """
SELECT tl.trigger_id, tl.code, s.name, tl.arm_side AS side, tl.status, tl.track,
       tl.armed_at::date AS trade_date, tl.expiry, tl.leg, tl.valid_window,
       tl.playbook_id, tl.mechanical_checks
FROM trigger_ledger tl
LEFT JOIN stocks s ON s.code = tl.code
WHERE tl.status = 'armed' AND tl.mechanical_checks ? 'all'
ORDER BY tl.trigger_id DESC
LIMIT %(limit)s
"""


_PRICE_METRIC_NAMES_SQL = (
    "('price', 'close_price', 'close', 'closing_price', 'last_price', 'current_price')"
)
#: ISSUE-0823C2 · 词表串与 Python 侧同源(`~*` = ARE 大小写不敏感;这一串用到的 `\d` / `\s` / 前后视两边等价)
_KILL_FROZEN_DYNAMIC_REF_SQL = f"""
        SELECT ht.code AS code,
               'kill 阈值由动态量冻出(论点 ' || ht.status || ' · metric ' || COALESCE(c->>'metric', '') ||
               ' · 阈 ' || COALESCE(c->>'threshold', '?') || '):' ||
               left(COALESCE(c->>'condition', ''), 60) AS details
        FROM holding_thesis ht,
             jsonb_array_elements(COALESCE(ht.kill_conditions, '[]'::jsonb)) c
        WHERE ht.status IN ('active', 'killed')
          AND COALESCE(c->>'status', 'pending') = 'pending'
          AND COALESCE(c->>'metric_ref', '') = ''
          AND c->>'metric' IN {_PRICE_METRIC_NAMES_SQL}
          AND COALESCE(c->>'threshold', '') ~ '^[0-9]*[.]?[0-9]+$'
          AND COALESCE(c->>'condition', '') ~* '{DYNAMIC_REF_PATTERN}'
"""

#: 🔴 2026-11-12 独立评审(钱的路径):卖出侧到价没卖成 ⇒ 当晚庭必办(`LEDGER_CHECKS['sell_arrival_unsold']`)。
#:   到价行 `desk_arrival_pending`:卖出侧 · 没有最终裁定(`decision_id` 空 ∧ `verdict` 空或 `watch` —— 裁「看」而看窗到期
#:   没再裁照收;暂不卖 `hold` / 落了卖出指令的是终态,不列)· 机器代卖也没卖成,六种(`sell_state`):
#:   `after_close` 15:00 之后才轮到 · `inflight` 被在途卖单占满到收盘 · `failed` 代卖失败(只有 `facts.auto_sell_fail` 没有终态)·
#:   `t1` 止损到价而仓是当天买的、卖不了 · `expired` 代卖单落了却挂到收盘过期(指令 `fill_status='expired_unfilled'` ·
#:   如跌停封死排队到收盘)· 价回到触发价之上已清(`cleared`)不列;
#:   低项 M3:`no_shares`(腿上没写卖多少 ⇒ 机器没法卖)与 `review`(庭写的条件没过 ⇒ 没卖)也进,行里各写一句原因;
#:   只认当天已收盘的(盘中 inflight / failed 每拍还在重试)· 仓还在(`holdings` 未平 ∧ 股数 > 0)·
#:   已办 = 到价之后同票有一条未作废的 daily_council **持仓侧**裁决(低项 M4:`decision_class='portfolio_action'` ∧
#:   `action_type` ∈ 持有 / 卖 / 减 / 清 / 残仓 —— 买入侧的观察 / 否 / 条件买不算)。窗口 = 近 7 个自然日(周末开庭照扫到周五)。
SELL_ARRIVAL_UNSOLD_SQL = """
WITH a AS (
  SELECT p.arrival_id, p.trade_date, p.code, p.trigger_id, p.leg, p.leg_kind, p.fired_at, p.fired_price, p.facts,
         p.verdict,
         CASE
           WHEN dd.fill_status = 'expired_unfilled' THEN 'expired'
           ELSE COALESCE(p.facts->'auto_sell'->>'status',
                         CASE WHEN p.facts ? 'auto_sell_fail' THEN 'failed' END)
         END AS sell_state
    FROM desk_arrival_pending p
    LEFT JOIN desk_directives dd
      ON dd.decision_id::text = p.facts->'auto_sell'->>'did'
   WHERE p.side = 'sell'
     AND p.decision_id IS NULL AND (p.verdict IS NULL OR p.verdict = 'watch')
     AND p.trade_date >= (now() AT TIME ZONE 'Asia/Shanghai')::date - 7
     AND (p.trade_date < (now() AT TIME ZONE 'Asia/Shanghai')::date
          OR (now() AT TIME ZONE 'Asia/Shanghai')::time >= time '15:00')
)
SELECT a.code, a.arrival_id::text AS check_key_item,
       '卖出侧到价没卖成 · ' || a.trade_date::text || ' '
       || to_char(a.fired_at AT TIME ZONE 'Asia/Shanghai', 'HH24:MI')
       || ' 到价 · 腿 ' || COALESCE(a.leg_kind, '?') || ' / ' || COALESCE(a.leg, '?')
       || ' · 触发价 ' || COALESCE(tl.value::text, '—') || ' · 到价价 ' || COALESCE(a.fired_price::text, '—')
       || CASE WHEN a.verdict = 'watch' THEN ' · 执行官裁过「看」、看窗到期没再裁' ELSE '' END
       || ' · 没卖成:' || CASE a.sell_state
            WHEN 'after_close' THEN '15:00 之后才轮到代卖(已收盘 · 未成交)'
            WHEN 'inflight' THEN '被在途卖单占满到收盘(那张也没卖成)'
            WHEN 't1' THEN '仓是当天买的、今日不可卖(T+1)'
            WHEN 'no_shares' THEN '腿上没写卖多少 ⇒ 机器没法代卖('
                 || left(COALESCE(a.facts->'auto_sell'->>'basis', a.facts->'auto_sell'->>'note', '—'), 40) || ')'
            WHEN 'review' THEN '庭写的条件没过(执行复核卡)⇒ 机器没代卖('
                 || left(COALESCE(a.facts->'auto_sell'->>'note', '—'), 50) || ')'
            WHEN 'expired' THEN '代卖单挂到收盘未成交(最后一拍:'
                 || left(COALESCE(a.facts->'auto_sell'->>'note', '—'), 40) || ')'
            ELSE '机器代卖失败 ' || COALESCE(a.facts->'auto_sell_fail'->>'n', '?') || ' 次('
                 || left(COALESCE(a.facts->'auto_sell_fail'->>'last_err', ''), 60) || ')'
          END
       || ' · 到价 #' || a.arrival_id::text
       || ' · 段 A 对这只仓答终态(卖 / 减 / 维持并写读数 · 明日剧本照写)即清除' AS details
  FROM a
  LEFT JOIN trigger_ledger tl ON tl.trigger_id = a.trigger_id
 WHERE a.sell_state IN ('after_close', 'inflight', 'failed', 't1', 'expired', 'no_shares', 'review')
   AND EXISTS (
         SELECT 1 FROM holdings h
          WHERE h.code = a.code AND h.account_id = 'main' AND h.closed_at IS NULL
            AND COALESCE(h.quantity_shares, 0) > 0)
   AND NOT EXISTS (
         SELECT 1 FROM decisions d
          WHERE d.stock_code = a.code AND d.task_id = 'daily_council'
            AND d.voided_at IS NULL AND d.created_at > a.fired_at
            AND d.decision_class = 'portfolio_action'
            AND d.action_type::text IN ('hold', 'sell', 'reduce_30', 'reduce_50', 'clear', 'residual'))
 ORDER BY a.trade_date DESC, a.code, a.arrival_id
"""


#: 🔴 #895(2026-10-13 · 判据五件登记 `constant_registry`)· 席位白名单「空转」判据(`LEDGER_CHECKS['seat_tag_dead_pattern']`)
#: 下限:无命中天数低于它一律不报(= 原判据整条 · 高频席位的阈值就停在这里)
SEAT_TAG_DEAD_MIN_DAYS: int = 30
#: 尾概率:按该 pattern 自身日均上榜率 λ,连 t 天 0 命中的泊松概率 exp(−λt) 低于它才算空转
SEAT_TAG_DEAD_TAIL_P: float = 0.01
#: 频率样本下限:窗口内上榜日少于它 ⇒ λ 估不出 ⇒ 退回下限
SEAT_TAG_DEAD_MIN_HIT_DAYS: int = 3
_SEAT_TAG_DEAD_NEG_LN_P: float = -math.log(SEAT_TAG_DEAD_TAIL_P)


LEDGER_CHECKS: dict[str, dict[str, Any]] = {
    "hm_divergence_open": {
        "desc": "人机分歧态 open 的持仓(庭裁与用户论点相反 · 卖出预案已收口 · 等 kill 实锤或用户认同)",
        "queue": False,
        "why": (
            "XXXXXX:庭裁减到 5% 22 天、卖腿响 14 次零成交、用户两笔逆向加仓 ⇒ 双方都合规而无终态。"
            "分歧态是「人不认同庭裁」的席位:open 时 record_trade_plan 对本仓卖出侧拒收(divergence_release 才放行)。"
            "处置不在这里:庭段 A 每晚在 list_holding_theses.divergence 上必答,周会 query_divergence_scorecard 念谁对。"
        ),
        "sql": __import__(
            "src.db.holding_divergence", fromlist=["HM_DIVERGENCE_OPEN_SQL"]
        ).HM_DIVERGENCE_OPEN_SQL,
    },
    "verdict_falsified": {
        "desc": "候选裁决被证伪:昨 observe / reject 的结构化证伪子句首次被机械命中(价越线 / 本票断板 / 簇散)· 庭终稿「上行证伪汇总」两问作答(DEC-327 A-4)",
        "queue": True,
        "why": (
            "P0-a:庭的「观察」此前永远不被证伪 —— 002487 09-28 写「若 09-30 放量越 45 则属错失」,10-01 +7.8% 越线,次夜零字。"
            "DEC-262 C1 把证伪写成结构(decisions.verdict_falsifier · 与预案 falsifier 同形)并每晚 20:14 用同一求值器判;"
            "命中 = 原判断被推翻的机械证据;DEC-327 A-4 起不逐只答:庭终稿 `## 上行证伪汇总` 一节答两问"
            "(① 这批有没有共同的错法 ② 有没有哪只今天仍值得买 · 值得就当普通候选正常裁),不必逐只落新行。"
            "庭对同票落了新的票级裁决即算已答、本行退出(不等下一班 20:14)。"
        ),
        "sql": """
        SELECT m.code AS code,
               '裁决 ' || m.item_key || ' ' || COALESCE(m.detail->>'action', '?') || '(庭日 ' || COALESCE(m.detail->>'court_day', '?') || ')被证伪:' ||
               COALESCE(m.detail->>'judge', '') || ' · 解判读数:' || COALESCE(left(m.detail->>'resolver', 60), '—') AS details
        FROM mechanical_precheck_daily m
        -- 🔴 DEC-327 A-4:最近一班 ∧ 近 3 天 ∧ 首次命中(之前命中且庭随后开过庭才退出 · 庭没收工那晚照挂)∧ 未办
        --    行口径单一真相 = verdict_falsified_where_sql(证据包上行证伪汇总表同一个函数 · #1106)
        WHERE """
        + verdict_falsified_where_sql()
        + """
        ORDER BY m.code
        """,
    },
    # 🔴 DEC-292(2026-10-16 · 设计稿 §11 S3「持仓法庭接主驱动板块」· 设计拍板后施工方案漏排 · 本批补上)·
    #    持仓的主驱动板块弱(下行 / 退潮 / 沉寂 · 确认态)∧ 票最近 2 日收盘破关键位(闸门 19 同口径)⇒ 庭必须给终态。
    #    终态 = 显式裁定:hold 并写明为何仍持有(带读数)/ 减 / 清 —— **不是自动卖**。已办 = 末根破位日收盘后庭落过该票裁决。
    #    无明确驱动的个股行情票不进本项(没有板块可依 · 靠票级段位与止损 · 如实边界)。SQL 单一真相在 `src/db/board_lifecycle.py`。
    "driver_weak_break": {
        "desc": "持仓的主驱动板块弱(下行 / 退潮 / 沉寂)且票连续 2 日收盘破关键位 ⇒ 庭必须给终态(hold 写明理由 / 减 / 清)",
        "queue": True,
        "why": (
            "设计稿 DESIGN-2026-10-16 §11:「光模块链 13/13 下跌却标 unknown、派发段终态规则不触发」—— 票自己的段位判不出派发,"
            "而它所在的那组票已经在跌、它也跌破了关键位,此前没有任何东西逼庭对这种仓表态。"
            "板块态 = `driver_board_lifecycle_daily`(交易日 20:03 · 与环节谱同一套双轴纯函数 · 算在主驱动板块上);"
            "关键位与破位口径 = 闸门 19(庭 executable 下行腿 → position_guard 棘轮 → MA20 · 连续 2 日收盘)。"
            "庭对该票落任一条未作废裁决即算已办(hold 必须写明为何板块弱且破位仍持有)。"
        ),
        "sql": __import__(
            "src.db.board_lifecycle", fromlist=["DRIVER_WEAK_BREAK_SQL"]
        ).DRIVER_WEAK_BREAK_SQL,
    },
    "orphan_leg": {
        "desc": (
            "孤儿腿:`trigger_ledger` 里还活着,而它所属 plan 的 `legs` 已经不认它了"
            "(裁决庭同晚改了主意、覆盖了预案,上一版的腿没跟着退役)"
        ),
        "queue": True,
        "why": (
            "🔴 后果不是「多一条没用的腿」,是**整张单一条腿都挂不上**:"
            "哨兵按 `playbook_id` 批量转 `armed`,同名的几条会同时进 "
            "`uq_trigger_ledger_armed_identity`(partial · WHERE status='armed')⇒ 撞唯一键 "
            "⇒ 一条冲突整条事务回滚 ⇒ plan 永远停在 `born`,而台账上几行都在、看着像挂好了。"
            "实况:300308 2026-08-18 夜被覆盖三次(947→900→855),次日一条进场腿都没在盯盘。"
            "⚠️ `pending_arm` 的行**不在那个 partial index 里**,所以覆盖期间不会报冲突 —— "
            "病是在哨兵放行(已随 DEC-338 退役 · 旧单照此判)的那一刻才爆的。"
            "处置:写入侧已由 `trade_plan_tools._retire_superseded_legs` 治本"
            "(覆盖时把不在新 legs 里的活腿转 `replaced` + `superseded_by`);"
            "本项是**兜底**,若仍有命中说明出现了新的产腿路径,按同语义收口。"
            "⚠️ 恒 0 是预期读数 —— 长期 0 时先核判据本身还活着"
            "(`tests/integration/test_issue0817k_superseded_legs.py` 有反向自测)"
        ),
        "sql": """
        SELECT p.code AS code,
               '#' || g.trigger_id || ' ' || COALESCE(g.leg, '?') || '@' || g.value ||
               ' 仍 ' || g.status || ',而 plan ' || left(p.plan_id::text, 8) ||
               '(' || p.status || ')的 legs 只认 ' ||
               COALESCE((SELECT string_agg('#' || (e->>'trigger_id'), ' ')
                           FROM jsonb_array_elements(p.legs) e
                          WHERE e ? 'trigger_id'), '(无)') AS details
        FROM trade_plans p
        JOIN trigger_ledger g ON g.playbook_id = p.plan_id
        WHERE g.status IN ('armed', 'pending_arm')
          -- legs 为空不判:那是「还没写腿」或「整单都是不进 ledger 的腿」(如 auction 价带腿),
          -- 两者都不是孤儿。宁可漏报不误报 —— 误报会让这一项变成没人看的常态红。
          AND jsonb_array_length(COALESCE(p.legs, '[]'::jsonb)) > 0
          AND NOT (g.trigger_id = ANY(
                (SELECT COALESCE(array_agg((e->>'trigger_id')::bigint)
                          FILTER (WHERE e ? 'trigger_id'), '{}')
                   FROM jsonb_array_elements(p.legs) e)::bigint[]))
        """,
    },
    "dead_leg_live_plan": {
        "desc": (
            "死腿活单:plan 还是活的,而它**带 trigger_id 的腿已全部终态/过期** "
            "⇒ 台账显示在等触发,机械层其实已经不会再触发"
        ),
        "queue": True,
        "why": (
            "🔴 后果是**假的可执行性**:卡面与台账都显示「价到了就会响」,而那条腿已经 "
            "fired/expired/disarmed,机械层不会再有任何动作。它与 `orphan_leg` 互补 —— "
            "那一项漏报会让整张单挂不上腿,本项漏报会让人以为腿挂着。"
            "实况:XXXXXX `16d9caf4` 带死腿 `#1453` 显示 armed 4 个交易日,"
            "期间价格连续 5 日在触发价之下而零触发。"
            "处置:庭裁三选一 —— 重挂新腿 / `court_dispose` 收口 / 显式认定不需要机器腿。"
            "⚠️ 只判**带 trigger_id 的腿**:纯人工盯盘腿(如 auction_exit 无 trigger)"
            "本来就不靠机械触发,判它是误报。"
        ),
        "sql": """
        SELECT p.code AS code,
               'plan ' || left(p.plan_id::text, 8) || '(' || p.status ||
               ' · expiry ' || p.expiry || ')带 trigger 的腿已全部终态:' ||
               COALESCE((SELECT string_agg('#' || g2.trigger_id || '=' || g2.status, ' ')
                           FROM trigger_ledger g2
                          WHERE g2.trigger_id = ANY(
                                (SELECT COALESCE(array_agg((e->>'trigger_id')::bigint)
                                          FILTER (WHERE e ? 'trigger_id'), '{}')
                                   FROM jsonb_array_elements(p.legs) e)::bigint[])),
                        '(无)') AS details
        FROM trade_plans p
        -- 🔴 DEC-211 §1.4 / PLAN 2.11(2026-09-02 · L3 Q3)· **只判已放行的单**。
        --   born / provisional 单的腿**本来就该是** `pending_arm`(等哨兵放行 · 哨兵放行已随 DEC-338 退役),
        --   把它们端进本项 = 每天把当晚所有新单报成「死腿活单」= 假阳性风暴。
        --   它们归 `stuck_born` 那一项管(判据:跨日仍未放行且未到期)。
        WHERE p.status IN ('armed', 'triggered', 'partial')
          AND p.expiry >= CURRENT_DATE
          -- 至少有一条带 trigger_id 的腿(纯人工腿单不判 · 宁可漏报不误报)
          AND EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(p.legs, '[]'::jsonb)) e
                       WHERE e ? 'trigger_id')
          -- 且没有任何一条腿的 trigger 还活着
          -- 🔴 DEC-211 §1.4 / PLAN 2.11(L3 Q3)· 活腿集合**排除 `pending_arm`**:
          --   单已经放行了,而它名下某条腿还停在 `pending_arm`(如 09:00 机械放行档〔已随 DEC-338 退役〕因隔夜
          --   公告未核而 hold 住的竞价腿),**机械层对那条腿什么都不会做** ——
          --   把它算成「活腿」正是「假的可执行性」的另一种形态(卡面显示在等触发,其实在等人)。
          --   ⇒ 这类单要么由哨兵/庭显式解 hold,要么重挂新腿,总之得有人看见。
          AND NOT EXISTS (
                SELECT 1 FROM trigger_ledger g
                 WHERE g.status = 'armed'
                   AND g.trigger_id = ANY(
                       (SELECT COALESCE(array_agg((e->>'trigger_id')::bigint)
                                 FILTER (WHERE e ? 'trigger_id'), '{}')
                          FROM jsonb_array_elements(p.legs) e)::bigint[]))
        """,
    },
    # 🔴 2026-08-31 · AUDIT-2026-08-31 A-16 · 与上面两项同族的**第三个方向**:
    #   `orphan_leg`          腿活着而 plan 不认它
    #   `dead_leg_live_plan`  plan 活着而它的腿**全部**死了
    #   `court_rearm_unfilled` 庭裁了「重挂」而**新腿从没出现** ← 本项
    #
    #   为什么前两项都盖不住它:601899 plan `918654a2` 有两条腿 ——
    #   `#1585`(above 突破腿 · armed)与 `#1586`(below 甜点腿 · fired/disposed)。
    #   plan 不是「腿全死了」(还有 #1585 活着)⇒ `dead_leg_live_plan` 结构上不响;
    #   `#1586` 也没被 plan 遗弃(legs 里还指着它)⇒ `orphan_leg` 也不响。
    #   而事实是:庭 08-31 02:23 裁「①按原腿重新武装」,**没有任何腿被重新武装**,
    #   08-31 全天 34.10 甜点区无腿承接,盘前卡靠人读出来(冲突②),机器一声没吭。
    #
    #   判据零文本解析(靠 0200 的 `court_ruling_kind`),且**只判 rearm_***:
    #   `dispose` 本来就不该有新腿,`hold_as_is` 明说不产生新腿 —— 判它们是误报。
    # 🔴 2026-09-02 · DEC-211 §1.1 / PLAN 2.4 · **载体唯一**的兜底探针(写入侧治本的对偶)。
    #   写入侧已由 `trade_plan_tools._retire_direct_arm_siblings` 收口(落腿即让同源直挂腿退位);
    #   本项捞它**够不着**的三类:① 整单只有竞价腿(没有接任者可指,退位无处可去)、
    #   ② 预案建完**之后**才又落的直挂腿(晚到的第二个载体)、③ 09-02 之前的存量。
    "dup_carrier_same_source": {
        "desc": (
            "重复载体:**同一条裁决**同时挂着预案与直挂腿(`playbook_id IS NULL`)"
            "⇒ 预案层的寿命 / 哨兵放行(已随 DEC-338 退役)/ 同标同向唯一三条契约只管得住其中一条"
        ),
        "queue": True,
        "why": (
            "🔴 后果是**同一笔下注给出两张互相矛盾的卡**:09-01 000807 `#1604`(直挂 · 无 plan · "
            "`mechanical_checks={}`)09:30 fired 推「可直接执行」执行卡,而同价 27.20 的预案腿 "
            "`#1605` 当时还是 `pending_arm`,09:26 卡二写着「未放行」。人看到的是两条相反的指令。"
            "更贵的是**寿命失配**:直挂腿不归任何 plan 管 —— plan 到期 / 被庭处置 / 被存活核撤销时"
            "它都原样活着(`#1548` 实证:庭 08-30 处置了预案,那条腿两天后 09-01 14:48 照样在"
            "卡三上印出「✅【激活】买入」)。"
            "判据只认**同向**(`arm_side`):预案的止损腿与直挂的进场腿不是重复载体,方向不同就是"
            "两件事(DEC-173 之后方向已是幂等键第 4 维)。"
            "处置三选一:① 直挂腿本就是该裁决的观察腿 ⇒ `manage_trigger disarm`(理由落账)"
            "② 它才是真载体而预案是废单 ⇒ `court_dispose` 收口预案 "
            "③ 两者其实是两条裁决 ⇒ 把晚的那条重新 `record_decision` 拿自己的 `source_decision_id`。"
            "⚠️ **恒 0 不是预期读数**:写入侧只收口「建预案那一刻已经存在的同源直挂腿」,"
            "本项每多出一条都说明有新的产腿路径绕过了预案层 —— 反向自测见 "
            "`tests/integration/test_dec211_dup_carrier_probe.py`。"
        ),
        "sql": f"""
        SELECT t.code AS code,
               '#' || t.trigger_id || ' [' || COALESCE(t.tier, 'advisory') || '] ' ||
               t.arm_side || '@' || COALESCE(t.value::text, 'event') ||
               ' 直挂腿(playbook_id 空)与预案 ' || left(p.plan_id::text, 8) ||
               '(' || p.status || ' · ' || p.side || ')同源同向并存 · 裁决 ' ||
               left(t.source_decision_id::text, 8) AS details
        FROM trigger_ledger t
        JOIN trade_plans p
          ON p.source_decision_id = t.source_decision_id
         AND p.code = t.code
         AND p.status IN ({_PLAN_LIVE_SQL_IN})
        WHERE t.playbook_id IS NULL
          AND t.status IN ('armed', 'pending_arm')
          AND t.source_decision_id IS NOT NULL
          -- 方向对齐:plan.side 是下单口径(sell/reduce/...),腿的 arm_side 只有 buy/sell 两值。
          -- 单一真相 = 本文件常量 `PLAN_SELL_SIDES`,不在 SQL 里手抄第二份清单。
          AND t.arm_side = CASE WHEN p.side IN ({_PLAN_SELL_SIDES_SQL_IN})
                                THEN 'sell' ELSE 'buy' END
        ORDER BY t.code, t.trigger_id
        """,
    },
    "ignition_reached_await_court": {
        "desc": (
            "已到达 · 等庭:方向图 key_stock 的触发价(`breakout_confirm_price`)≤ 昨收,"
            "而近 5 个交易日没有该 code 的 `candidate_verdict`、今日也无 fast_track ——"
            "观察腿**不重挂、不抬价**(DEC-228 ② · 2026-09-11用户拍板),庭必答 —— 写这只票的票卡判断栏,"
            "或给观察 / 否(夜里不再出买入裁决 · DEC-338;腿当天开火时另有 `research_ignition` 叫醒执行官)"
        ),
        "queue": True,
        "why": (
            "🔴 病(AUDIT-2026-09-11 N7):`ignition_watch_materialize` 每晨按确认价重挂 advisory 观察腿,"
            "昨收已在线上的照挂 ⇒ 09:30 齐响(09-11 一次 8 条;XXXXXX / 300308 / XXXXXX / 600967 各连响 3 天同价)"
            "——「一条永远在响、永远没人接的铃」,点火语义退化成开盘价高于某数。"
            "抬价 = 发明一个没有研究依据的新锚(与 DEC-133 冲突)并把观察腿变成追涨线,所以不抬。"
            "处置:庭对该 code 写了票卡判断栏(`card_judgement` · DEC-338)或出任一 verdict(observe / reject · 历史上的 buy 也算)即清除;"
            "价格回落到触发价以下也清除(再次上穿是新事件,照常挂腿)。**没有第三种「一直挂着」的状态**。"
            "⚠️ 同一 code 在多条方向上各有确认价 ⇒ 按最低那条报一行。"
        ),
        "sql": """
        WITH td5 AS (
          SELECT trade_date AS since FROM trade_calendar
           WHERE is_trading_day AND trade_date < CURRENT_DATE
           ORDER BY trade_date DESC OFFSET 4 LIMIT 1
        ), ks AS (
          SELECT ad.direction_key,
                 e->>'code' AS code,
                 (e->>'breakout_confirm_price')::numeric AS confirm
            FROM active_directions ad,
                 jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) e
           WHERE ad.status = 'active'
             AND COALESCE(e->>'code', '') <> ''
             AND (e->>'breakout_confirm_price') ~ '^[0-9]+(\\.[0-9]+)?$'
        ), px AS (
          SELECT DISTINCT ON (q.code) q.code, q.close, q.trade_date
            FROM daily_quotes q
           WHERE q.code IN (SELECT code FROM ks) AND q.trade_date < CURRENT_DATE
             AND q.close IS NOT NULL
           ORDER BY q.code, q.trade_date DESC
        )
        SELECT DISTINCT ON (ks.code) ks.code AS code,
               ks.direction_key || ' 触发价 ' || ks.confirm::text || ' ≤ 昨收 ' || px.close::text ||
               '(' || px.trade_date::text || ')· 近 5 个交易日无 candidate_verdict · 今日无 fast_track' ||
               ' ⇒ 已到达(庭必答 · 不重挂不抬价 · 清除 = 庭写票卡判断栏 / 出观察或否 / 价格回落到触发价以下)' AS details
          FROM ks
          JOIN px ON px.code = ks.code
          CROSS JOIN td5
         WHERE px.close >= ks.confirm
           AND NOT EXISTS (
                 SELECT 1 FROM decisions d
                  WHERE d.stock_code = ks.code
                    AND d.decision_class = 'candidate_verdict'
                    AND COALESCE(d.source, '') <> 'mechanical'  -- DEC-243:机械预裁行不算庭出 verdict
                    AND d.decision_date >= td5.since
           )
           -- DEC-338(接缝批 2026-11-23):庭不再出买入裁决 ⇒ 它对一只到达的研究票的回答 = 票卡判断栏
           AND NOT EXISTS (
                 SELECT 1 FROM card_judgement cj
                  WHERE cj.kind = 'stock' AND cj.object_key = ks.code
                    AND cj.service_date >= td5.since
           )
           AND NOT EXISTS (
                 SELECT 1 FROM candidate_pool cp
                  WHERE cp.code = ks.code
                    AND cp.early_signals->>'fast_track_date' = CURRENT_DATE::text
           )
         ORDER BY ks.code, ks.confirm
        """,
    },
    "dead_court_inheritance": {
        "desc": (
            "庭死继承:上一庭日的裁决庭没有任何一槽 done(dead·quota / silent / 全 bailed),"
            "而那一夜研判场为本庭标的 `fast_track_date` 票至今无 `candidate_verdict` ——"
            "本庭段 B 把它们当候选面第一项照裁(AUDIT-2026-09-16 N7 · `pending_work #653`)"
        ),
        "queue": True,
        "why": (
            "🔴 病(2026-09-16 实证):09-15 庭日裁决庭三槽 bailed / dead·quota / dead·quota,"
            "研判场 09-15 夜 `mark_fast_track(fast_track_date='2026-09-16')` 的 603186 / 002897 "
            "按庭 spec「`fast_track_date` 命中今日(运行日)」读取 ⇒ 09-17 早庭读不到,"
            "两只建议进庭的票**无声过窗**;同型 09-11(`#616`)。"
            "判据:`night_chain_runs` 上一庭日 `daily_council` 无 done/running/superseded 行 ∧ "
            "`candidate_pool.early_signals.fast_track_date` 落在 (上一庭日, 今日) 开区间 ∧ "
            "该 code 自标记日起无 `candidate_verdict`。处置:段 B 对该 code 出任一 verdict 即清除;"
            "庭日正常开庭(有 done 行)时本项恒 0 行 —— **0 不是「没查」,是上一庭开了**。"
        ),
        "sql": """
        WITH cur AS (
          SELECT CASE
                   WHEN (now() AT TIME ZONE 'Asia/Shanghai')::time < time '18:00'
                     THEN (SELECT max(trade_date) FROM trade_calendar
                            WHERE is_trading_day
                              AND trade_date < (now() AT TIME ZONE 'Asia/Shanghai')::date)
                   ELSE (SELECT max(trade_date) FROM trade_calendar
                            WHERE is_trading_day
                              AND trade_date <= (now() AT TIME ZONE 'Asia/Shanghai')::date)
                 END AS court_d
        ), prev AS (
          SELECT max(tc.trade_date) AS d
            FROM trade_calendar tc, cur
           WHERE tc.is_trading_day AND tc.trade_date < cur.court_d
        ), dead AS (
          SELECT r.court_day,
                 string_agg(DISTINCT COALESCE(r.verdict, '?') || COALESCE('·' || r.cause, ''), ' / ')
                   AS verdicts
            FROM night_chain_runs r, prev
           WHERE r.task = 'daily_council' AND r.court_day = prev.d
           GROUP BY r.court_day
          HAVING bool_and(COALESCE(r.verdict, '') NOT IN ('done', 'running', 'superseded'))
        ), ft AS (
          SELECT cp.code,
                 (cp.early_signals->>'fast_track_date')::date AS ftd,
                 left(COALESCE(cp.early_signals->>'fast_track_reason', ''), 60) AS why
            FROM candidate_pool cp, dead
           WHERE cp.removed_at IS NULL
             AND (cp.early_signals->>'fast_track_date') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
             AND (cp.early_signals->>'fast_track_date')::date > dead.court_day
             AND (cp.early_signals->>'fast_track_date')::date
                 < (now() AT TIME ZONE 'Asia/Shanghai')::date
        )
        SELECT ft.code AS code,
               '上一庭日 ' || dead.court_day::text || ' 裁决庭未开庭(' || dead.verdicts || ')⇒ '
               || '继承 fast_track(标记日 ' || ft.ftd::text || ' · ' || ft.why || ')'
               || ' · 标记日起无 candidate_verdict ⇒ 本庭段 B 当候选面第一项照裁' AS details
          FROM ft, dead
         WHERE NOT EXISTS (
                 SELECT 1 FROM decisions d
                  WHERE d.stock_code = ft.code
                    AND d.decision_class = 'candidate_verdict'
                    AND COALESCE(d.source, '') <> 'mechanical'  -- DEC-243:机械预裁行不算庭出 verdict
                    AND d.decision_date >= ft.ftd
               )
         ORDER BY ft.code
        """,
    },
    "slot_motion_unanswered": {
        "desc": (
            "两槽议案未答:盘中复核两槽(endgame_plan_am / endgame_plan)落的 observe 议案"
            "(带 parent_decision_id · 闸门 21),其后没有任何一条 daily_council 决策以 parent 指回它"
            "(或指回同码同夜的兄弟议案)⇒ 议案停在文字上 —— 段 A 开场逐条答终态(`pending_work #607` / `#621②`)"
        ),
        "queue": True,
        "why": (
            "🔴 病(weekly_review 2026-09-13 实证):09-07~09-11 两槽落 13 条议案,当晚段 A 应答的 11 条只有 5 条"
            "在庭行上看得到终态,其余 6 条在其后任何一夜既不是 parent 也未被点名 ⇒ 违 DEC-171「决议必达终态」;"
            "同型 `#621②`:庭 spec 原写 `query_decisions(days_back=1)` 取议案,周一 / 节后必空窗 —— 日历不该由 spec 算。"
            "判据:议案 = task_id ∈ 两槽 ∧ action_type='observe' ∧ parent_decision_id 非空 ∧ decision_date 在最近 5 个交易日内;"
            "已答 = 存在 daily_council 决策 parent_decision_id = 议案 id,或 = 同码同日同槽的兄弟议案 id;"
            "该票若在议案之后已清仓(holdings.closed_at > 议案时刻)不再催。处置:段 A 那行 `parent_decision_id=<议案 id>`"
            "即清除 —— **逐行指回**:同码同日**同槽**的兄弟议案指任一条即可,am / pm 是两个槽,跨槽的要各指各的"
            "(`#702` 2026-09-17 实证:XXXXXX 指了 pm 的 a382f215 之后,am 的 2456e061 仍在队列);"
            "0 行 = 两槽近 5 个交易日的议案都已答或没有议案。"
        ),
        "sql": """
        WITH td AS (
          SELECT trade_date FROM trade_calendar
           WHERE is_trading_day AND trade_date <= (now() AT TIME ZONE 'Asia/Shanghai')::date
           ORDER BY trade_date DESC LIMIT 5
        ), motions AS (
          SELECT m.decision_id, m.stock_code, m.task_id, m.decision_date, m.created_at
            FROM decisions m
           WHERE m.task_id IN ('endgame_plan_am', 'endgame_plan')
             AND m.action_type = 'observe'
             AND m.parent_decision_id IS NOT NULL
             AND m.decision_date >= (SELECT min(trade_date) FROM td)
        )
        SELECT mo.stock_code AS code,
               '两槽议案未答 · ' || mo.task_id || ' @' || mo.decision_date::text
               || ' · 议案 id ' || left(mo.decision_id::text, 8)
               || ' · 段 A 那行 parent_decision_id 指回它即清除' AS details
          FROM motions mo
         WHERE NOT EXISTS (
                 SELECT 1 FROM decisions dc
                  WHERE dc.task_id = 'daily_council'
                    AND dc.created_at > mo.created_at
                    AND (dc.parent_decision_id = mo.decision_id
                         OR dc.parent_decision_id IN (
                              SELECT sib.decision_id FROM motions sib
                               WHERE sib.stock_code = mo.stock_code
                                 AND sib.decision_date = mo.decision_date))
               )
           AND NOT EXISTS (
                 SELECT 1 FROM holdings h
                  WHERE h.code = mo.stock_code AND h.closed_at IS NOT NULL
                    AND h.closed_at > mo.created_at
               )
         ORDER BY mo.decision_date DESC, mo.stock_code
        """,
    },
    "court_rearm_unfilled": {
        "desc": (
            "重挂未落地:庭裁了 `rearm_same`/`rearm_changed`(要重新武装),"
            "而裁决之后该票**没有出现任何活腿** ⇒ 决议停在文字上"
        ),
        "queue": True,
        "why": (
            "🔴 「决议必达终态」(CLAUDE.md 真不动清单 · DEC-171 契约级疫苗)在**卖出侧**有 "
            "`guard_breached_no_leg` 等机械核对,**买入侧的「重新武装」此前零核对** —— "
            "庭写了裁决就算完,没有任何东西检查那条新腿到底挂上没有。"
            "实况:601899 `#1586` 甜点腿 2026-08-31 02:23 裁「①按原腿重新武装」,"
            "当日全天 34.10 区间无腿承接,而 plan 的 sweet 腿仍指向这条已 fired/disposed 的死腿。"
            "处置:补挂新腿(裁什么挂什么)· 或改判 `dispose`/`hold_as_is` 并写明为什么不重挂。"
            "⚠️ 只判 `court_ruling_kind` 为 `rearm_*` 的行 —— `dispose` 不该有新腿、"
            "`hold_as_is` 明说不产生新腿,判它们是误报;`NULL`(本列上线前的旧行)一律跳过。"
        ),
        "sql": """
        SELECT g.code AS code,
               '#' || g.trigger_id || '(' || g.status || ' · ' || g.trigger_type || ' ' ||
               COALESCE(g.value::text, '—') || ')庭 ' ||
               to_char(g.court_ruling_at, 'MM-DD HH24:MI') || ' 裁 ' || g.court_ruling_kind ||
               ',但此后该票无任何活腿' AS details
        FROM trigger_ledger g
        -- 值域单一真相 = `trigger_ledger.COURT_RULING_KINDS_EXPECTING_LEG`
        -- (SQL 里只能内联字面量;两处一致性由 test_court_ruling_kind_enum_matches_migration 钉住)
        WHERE g.court_ruling_kind IN ('rearm_same', 'rearm_changed')
          AND g.court_ruling_at IS NOT NULL
          -- 本腿自己已终态(还活着就谈不上「要重挂」)
          AND g.status NOT IN ('armed', 'pending_arm')
          -- 🔴 2026-10-11 全量复审(⑬ 清仓收口的兄弟面):卖侧腿的「重挂」只对还有持仓的票有意义 ——
          --    XXXXXX 10-09 已清仓,09-17 庭裁重挂的止损腿 #1623 仍被端进庭必办
          AND NOT (
                COALESCE(g.arm_side, '') = 'sell'
                AND NOT EXISTS (
                    SELECT 1 FROM holdings h
                     WHERE h.code = g.code AND h.closed_at IS NULL
                       AND COALESCE(h.quantity_shares, 0) > 0
                )
          )
          -- 裁决之后该票没有出现任何活腿(不要求同腿型 —— ② 本来就可以换腿型)
          AND NOT EXISTS (
                SELECT 1 FROM trigger_ledger g2
                 WHERE g2.code = g.code
                   AND g2.status IN ('armed', 'pending_arm')
                   AND g2.armed_at >= g.court_ruling_at
          )
        """,
    },
    "cycle_truncated": {
        "desc": "周期截断:建仓日早于账本最早一笔,且没有对应的归档周期(整段历史被擦写)",
        "queue": False,
        "why": "0115 前存量的历史不可重建 · 周会批量结清,不进每日必办",
        "sql": """
        SELECT h.code AS code,
               'first_added=' || h.first_added_at::date || ' 早于账本最早 ' ||
               (SELECT min(x->>'date') FROM jsonb_array_elements(h.cost_basis_history) x) AS details
        FROM holdings h
        WHERE h.closed_at IS NULL
          AND jsonb_array_length(h.cost_basis_history) > 0
          AND h.first_added_at::date <
              (SELECT min((x->>'date')::date) FROM jsonb_array_elements(h.cost_basis_history) x)
          AND NOT EXISTS (
              SELECT 1 FROM holding_cycles hc
              WHERE hc.code = h.code AND hc.account_id = h.account_id
                AND hc.closed_at::date <=
                    (SELECT min((x->>'date')::date) FROM jsonb_array_elements(h.cost_basis_history) x)
          )
        """,
    },
    "ledger_ratio": {
        "desc": "流水倍数异常:单周期回笼/投入 >3 或 <0.2(疑似漏记买入笔或金额录错)",
        "queue": False,
        "why": "0115 前存量流水口径 · 周会批量结清,不进每日必办",
        "sql": """
        SELECT code,
               'cycle#' || cycle_seq || ' 投入 ' || round(total_invested) ||
               ' 回笼 ' || round(total_recovered) ||
               ' 倍数 ' || round(total_recovered / NULLIF(total_invested, 0), 2) AS details
        FROM holding_cycles
        WHERE total_invested > 0 AND ledger_gap_n = 0
          AND (total_recovered / total_invested > 3 OR total_recovered / total_invested < 0.2)
          AND strpos(COALESCE(note, ''), 'ipo_lottery') = 0
        """,
    },
    "sell_no_shares": {
        "desc": "卖出缺股数:cost_basis_history 减仓/清仓笔无 quantity_shares(只能靠除法反推)",
        "queue": False,
        "why": "0115 前存量缺列 · 周会批量结清,不进每日必办",
        "sql": """
        SELECT h.code AS code, count(*)::text || ' 笔卖出无股数' AS details
        FROM holdings h, jsonb_array_elements(h.cost_basis_history) e
        WHERE h.closed_at IS NULL
          AND (e->>'action') ~ '(sell|clear|trim|reduce|cover)'
          AND (e->'quantity_shares' IS NULL OR e->>'quantity_shares' = 'null')
        GROUP BY h.code
        """,
    },
    # 🔴 2026-08-31(用户当场拍板)· `settled` 销账的**对偶面**。
    #
    # 本轮把「已被成交了结的裁决不再催」接进 `PENDING_RULINGS_SQL`,判据**刻意不比数量**
    # (逐笔配平是另一条线的活)。代价很具体:一笔 100 股的卖出,足以把一条 `reduce_50`
    # 永久销掉,而仓位几乎没动。
    # ⚠️ 原注释把兜底指给了 `execution_unlinked` —— **那条线接不住**:它的主循环写着
    # `if not cands: continue`(无候选预案就跳过),而 `missing_carrier` 按定义就没有预案。
    # ⇒ 不补这一项的话,「销了但没做到」在系统里**一点痕迹都不会留**。
    #
    # `queue=False` 是刻意的:它**不进每日必办**(那会退回天天催,正是 settled 要治的病),
    # 只进周会存量档 —— 问的是「我们的裁决有多少是打了折执行的」,那是校准问题不是催办问题。
    # ⚠️ **口径如实标注**:这里比的是 `holdings.intent_pct`(表列 = 建仓**意图**比例 ·
    # DEC-215 §1.3 起的新列名,旧名 `position_size`)与 `target_position_pct`(庭写的目标权重),
    # **两者同为意图尺度所以可比**;它**不是** DEC-132 读时派生的真占比。
    # 本项是 advisory 存量档、不进任何闸,因此不在 SQL 里另写一份派生公式
    # (那才会制造「同一概念两份实现」)。
    # 容差 2pp:目标附近的小残差不算打折,只端真正没动的。
    "ruling_settled_shortfall": {
        "desc": "裁决已被成交销账,但仓位仍显著高于目标权重(执行打了折 · 意图口径比对)",
        "queue": False,
        "why": (
            "`settled` 判据刻意不比数量(逐笔配平属 execution_unlinked 那条线,"
            "而它对无载体裁决结构上接不住)⇒ 一笔小额卖出就能销掉一条 reduce_50。"
            "本项把「销了但没做到」留痕进周会存量档,**不进每日必办**(天天催正是 settled 要治的病)。"
            "读法:它答的是「我们的裁决有多少是打折执行的」= 校准问题,不是催办问题。"
        ),
        "sql": f"""
        SELECT d.stock_code AS code,
               'ruling ' || left(d.decision_id::text, 8) || '(' || d.action_type ||
               ' @' || d.created_at::date || ')已被成交销账,而当前仓位 ' ||
               round(h.intent_pct * 100, 2)::text || 'pct 仍高于目标 ' ||
               round(d.target_position_pct * 100, 2)::text || 'pct(意图口径)' AS details
        FROM decisions d
        JOIN holdings h
          ON h.code = d.stock_code
         AND h.account_id = COALESCE(d.account_id, 'main')
         AND h.closed_at IS NULL
        WHERE d.decision_class <> 'execution'
          AND d.action_type::text IN ({_SELL_ACTIONS_SQL_IN})
          AND d.target_position_pct IS NOT NULL
          AND h.intent_pct IS NOT NULL
          AND h.intent_pct > d.target_position_pct + 0.02
          AND d.created_at >= now() - interval '30 days'
          AND EXISTS (
              SELECT 1 FROM decisions x
              WHERE x.stock_code = d.stock_code
                AND COALESCE(x.account_id, 'main') = COALESCE(d.account_id, 'main')
                AND x.decision_class = 'execution'
                AND x.action_type::text IN ({_SELL_ACTIONS_SQL_IN})
                AND x.created_at >= d.created_at
          )
        """,
    },
    "realize_target_split": {
        "desc": "兑现价分裂:单键 realize_target 与兑现腿 / 方向图目标价不一致(DEC-213 §1.2)",
        "queue": True,
        "why": (
            "DEC-213 §1.2 钦定 `decisions.target_prices.realize_target` 是**单键**,"
            "兑现腿 / 度量 / 卡面只读它 —— 三处各写各的,等于**兑现窗判定要看运气读到哪一处**。"
            "🔴 处置**不是**把单键改成别处那个数:单键锁定在买入落库那一刻,"
            "上修只能走显式 supersede + 记一次「兑现价上修」事件行(= 一次兑现失败)。"
            "正常处置 = 把 above 兑现腿 / 方向图 `target_price` 按单键重挂。"
            "⚠️ 本项**不核** `holding_thesis` 那一面(它的兑现价写在中文散文里,机器读不出来)。"
            "ℹ️ 中继兑现位(DEC-255 P2 后半)用腿名 `relay_exit` 挂(0285 · `#784`):它定义上就低于单键,不进本核;"
            "同一张 armed 卖出预案可同时挂 `relay_exit` + `strength_exit`(`record_trade_plan` 追加腿)。"
            "ℹ️ 价位低于持仓成本的卖出上穿腿 = 止损后的反抽清仓,不是兑现腿,不进本核(`#995` · 2026-10-23)。"
            "🔴 只核**有持仓 ∨ 有未终结预案**的票(`#843` · 2026-10-08):单键只在兑现窗判定里用,而兑现窗只对这两类存在;"
            "既无持仓也无活预案的票,单键属旧裁决 —— 周日 ICR 按研究结论改方向图目标价后它每周重新报红(10-07 夜 6 行里 4 行是这类)。"
        ),
        "sql": """
        WITH live AS (
            SELECT code FROM holdings WHERE closed_at IS NULL
            UNION
            SELECT code FROM trade_plans WHERE status NOT IN (__TERMINAL_IN__)
        ), key AS (
            SELECT DISTINCT ON (d.stock_code) d.stock_code AS code,
                   (d.target_prices->>'realize_target')::numeric AS tgt
            FROM decisions d
            WHERE d.domain = 'stocks' AND d.voided_at IS NULL
              AND d.target_prices ? 'realize_target'
              AND (d.target_prices->>'realize_target') ~ '^[0-9.]+$'
              AND d.stock_code IN (SELECT code FROM live)
            ORDER BY d.stock_code, d.decision_date DESC, d.created_at DESC
        ), leg AS (
            -- 🔴 **兑现腿 = 卖出侧的 above 腿**(2026-09-09 · `pending_work #501` 治本)
            --
            -- 病:本 CTE 原先只筛 `trigger_type='above'`,把**买入侧突破腿**也拉进来跟
            -- `realize_target`(卖出目标价)比价 —— 两个数**本来就该不一样**,于是恒假红。
            -- 实证 2026-09-09 现查:55 条 armed above 腿里 **53 条是 buy**
            -- (`ignition_watch_materialize` 43 + `research_court` 10),真兑现腿只有 2 条;
            -- 当日 3 行命中里 2 行是买腿(600150 #1947 `breakout_entry` 39.70 ·
            -- 688008 #1746 点火位观察腿 218.00)。
            -- 🔑 判据用**结构**(`arm_side`)不用 armer 白名单:白名单会烂 ——
            -- 换一个武装方(如 position_court)产的真兑现腿就会被静默漏掉,
            -- 而漏报比假红贵(假红看得见,漏报看不见)。
            -- `arm_side='sell' ∧ trigger_type='above'` **就是**兑现腿的定义
            -- (价格涨过 realize_target 卖 50% · DEC-213 §1.2),不需要第二个条件。
            -- 🔴 唯一的结构例外 = `leg='relay_exit'`(中继兑现腿 · DEC-255 P2 后半 · 0285 · `#784` 2026-10-03):
            --   它的价位**定义上**就在 (最新收盘, 单键) 之间,拿它比单键恒假红(09-28 XXXXXX 中继 225 vs 单键 257
            --   每晚复现)。这仍是结构判据(腿名闭集),不是 armer 白名单。
            -- 🔴 2026-10-08:成交钩子建的兑现腿 = 单键 ×(1−ε)(DEC-213 §1.1 限价回让 · ε 落在腿自己的
            --   `mechanical_checks.exit_structure.epsilon`)⇒ 期望值按腿上的 ε 折算,不复制常量(300890 #2776
            --   30.9445 = 31.10 × 0.995 被当成分裂 —— 每张成交钩子单都会这样误报)。无 ε 的腿 ⇒ 0 ⇒ 原口径。
            SELECT t.code, t.trigger_id, t.value,
                   COALESCE((t.mechanical_checks->'exit_structure'->>'epsilon')::numeric, 0) AS eps
            FROM trigger_ledger t
            WHERE t.trigger_type = 'above' AND t.arm_side = 'sell'
              AND COALESCE(t.leg, '') <> 'relay_exit'
              AND t.status IN ('armed', 'pending_arm')
              -- 🔴 2026-10-14 `pending_work #928`(同 `#441` 先例):庭 /用户对这条腿裁过 `hold_as_is`
              --    = 人裁「按原腿语义维持」⇒ 不再拿它比单键。实证 XXXXXX #2890 12.00 =用户10-11 自定
              --    「冲高 ≥12.00 减至 25%」的减仓腿(已盖 hold_as_is),单键 17.70 是买入锁定兑现价,
              --    两个数本来就不该相等 ⇒ 每夜进庭必办却清不掉。
              AND COALESCE(t.court_ruling_kind, '') <> 'hold_as_is'
              -- 🔴 2026-10-23 `pending_work #995`:兑现 = 成本之上卖出。价位低于持仓成本的卖出上穿腿是
              --    止损后的反抽清仓(10-22 夜 XXXXXX #3572 271.84 vs 成本 391.41 · 硬止损 284.69 已破),
              --    拿它比单键 525 恒假红、清仓前每晚重报 ⇒ 不进本核(结构判据 · 与 relay_exit 同类)。
              --    无持仓(只有活预案)的票没有成本可比 ⇒ 照旧核。
              AND NOT EXISTS (
                  SELECT 1 FROM holdings h
                  WHERE h.code = t.code AND h.closed_at IS NULL
                    AND h.cost_price IS NOT NULL AND t.value < h.cost_price
              )
        ), dirt AS (
            SELECT ad.direction_key, ks->>'code' AS code,
                   (ks->>'target_price')::numeric AS tgt
            FROM active_directions ad, jsonb_array_elements(ad.key_stocks) ks
            WHERE ad.status = 'active' AND ks->>'target_price' IS NOT NULL
              AND (ks->>'target_price') ~ '^[0-9.]+$'
        )
        SELECT k.code AS code,
               string_agg(DISTINCT x.txt, ' · ') AS details
        FROM key k
        JOIN LATERAL (
            SELECT '兑现腿 #' || leg.trigger_id || ' = ' || round(leg.value, 2)::text
                   || ' vs 单键 ' || round(k.tgt, 2)::text AS txt
            FROM leg WHERE leg.code = k.code
              AND abs(leg.value - k.tgt * (1 - leg.eps)) > k.tgt * 0.001
            UNION ALL
            SELECT '方向图 ' || dirt.direction_key || ' = ' || round(dirt.tgt, 2)::text
                   || ' vs 单键 ' || round(k.tgt, 2)::text AS txt
            FROM dirt WHERE dirt.code = k.code
              AND abs(dirt.tgt - k.tgt) > k.tgt * 0.001
        ) x ON true
        GROUP BY k.code, k.tgt
        """.replace("__TERMINAL_IN__", TERMINAL_STATUS_SQL_IN),
    },
    # 🔴 `pending_work #674`(2026-09-17 · 深度检查)· 上行兑现载体没人裁。
    #
    # DEC-213 成交出场腿(兑现 A / 止损 B)由**成交钩子**在买入成交那一刻落 ⇒ 钩子上线(09-02)
    # 前建的仓一条都没有;下行有 `position_guard` / 庭止损腿 + `guard_breached_no_leg` 必裁,**上行零核对**。
    # 09-16 庭三仓全中,而庭把它登记进 `pending_work`(owner=daily_council)—— 庭零调用
    # `query_pending_work`,那条端不上庭(`#445` 同型)⇒ 判据进本表,载体换成每日必办。
    # 终态口全是已有的:executable 兑现腿(`record_trade_plan`)或 `manage_trigger(court_ruling, hold_as_is)`。
    "holding_realize_carrier_unruled": {
        "desc": (
            "持仓兑现载体未裁:有兑现单键、价格没到过、兑现窗没到期,却没有活的 executable 上行卖出腿,"
            "庭也没有对现有上行卖腿裁过 `hold_as_is`(DEC-213 成交出场腿只对钩子上线后的成交自动落 · `#674`)"
        ),
        "queue": True,
        "why": (
            "🔴 病(09-16 庭实证 · 三仓全中):XXXXXX 兑现价 525 只有 kill_materialize 的 advisory #1617;"
            "XXXXXX 兑现价 N 无任何上行卖腿(已回吐 N);XXXXXX 兑现价 N 只有 advisory #1618 ——"
            "跌有机械载体、涨没有,处置效应被载体结构固化。"
            "判据:open 持仓 ∧ 本周期内锁定的兑现单键(与 `realize_target_split` 同一 key 取法)∧ "
            "`exit_quality_daily` 最新 open 行在锁价之后未 `target_touched`(锁价后到过 ⇒ 归 S5 必产终态;XXXXXX 首触 06-30 早于 09-03 锁价,不算)∧ 兑现窗未到期(到期 ⇒ 归 S5)"
            "∧ 无活的 executable `arm_side='sell' ∧ above` 腿 ∧ 无锁价之后对上行卖腿的 `court_ruling_kind='hold_as_is'`。"
            "处置(持仓法庭逐仓裁 · 不自动):① 按单键挂 executable 兑现腿(`record_trade_plan` · DEC-213 A 腿形态);"
            "② 认定现有 advisory 上行腿就是本仓兑现载体 ⇒ "
            "`manage_trigger(trigger_id, operation='court_ruling', ruling_kind='hold_as_is', reason=…)`;"
            "没有任何上行腿的仓先挂一条再按 ① / ② 裁 —— 无兑现载体必须是一个被裁决过的状态。"
        ),
        "sql": """
        WITH key AS (
            SELECT DISTINCT ON (d.stock_code) d.stock_code AS code,
                   (d.target_prices->>'realize_target')::numeric AS tgt,
                   d.decision_date AS locked_at
            FROM decisions d
            WHERE d.domain = 'stocks' AND d.voided_at IS NULL
              AND d.target_prices ? 'realize_target'
              AND (d.target_prices->>'realize_target') ~ '^[0-9.]+$'
            ORDER BY d.stock_code, d.decision_date DESC, d.created_at DESC
        ), eq AS (
            SELECT DISTINCT ON (code) code, target_touched, target_touched_on
            FROM exit_quality_daily
            WHERE cycle_state = 'open'
            ORDER BY code, as_of DESC
        ), up AS (
            SELECT t.code, t.trigger_id, t.tier, t.value, t.court_ruling_kind, t.court_ruling_at,
                   (t.status IN ('armed', 'pending_arm')
                    AND (t.expiry IS NULL
                         OR t.expiry >= (now() AT TIME ZONE 'Asia/Shanghai')::date)) AS live
            FROM trigger_ledger t
            WHERE t.arm_side = 'sell' AND t.trigger_type = 'above'
              -- 中继兑现腿(`relay_exit` · DEC-255 P2 后半)不是兑现载体:它只接单键之下的回吐,单键那一格仍要有腿或被裁过
              AND COALESCE(t.leg, '') <> 'relay_exit'
        )
        SELECT h.code AS code,
               '兑现单键 ' || round(k.tgt, 2)::text
               || '(锁于 ' || (k.locked_at AT TIME ZONE 'Asia/Shanghai')::date::text || ')'
               || ' · 活的上行卖腿:'
               || COALESCE((SELECT string_agg('#' || u.trigger_id || ' ' || u.tier || ' '
                                             || round(u.value, 2)::text, ' / ' ORDER BY u.trigger_id)
                              FROM up u WHERE u.code = h.code AND u.live), '无')
               || ' · 处置:挂 executable 兑现腿,或对现有上行腿 court_ruling(hold_as_is)' AS details
          FROM holdings h
          JOIN key k ON k.code = h.code
          LEFT JOIN eq ON eq.code = h.code
         WHERE h.closed_at IS NULL AND COALESCE(h.quantity_shares, 0) > 0
           AND k.locked_at >= COALESCE(h.cycle_opened_at, h.first_added_at, '-infinity'::timestamptz)
           -- 「到过」只认锁价之后:exit_quality 按整个持仓周期记首触(XXXXXX 首触 06-30,单键 09-03 才锁 257)
           AND NOT (COALESCE(eq.target_touched, FALSE)
                    AND eq.target_touched_on >= (k.locked_at AT TIME ZONE 'Asia/Shanghai')::date)
           AND (h.realize_deadline IS NULL
                OR h.realize_deadline >= (now() AT TIME ZONE 'Asia/Shanghai')::date)
           AND NOT EXISTS (SELECT 1 FROM up u
                            WHERE u.code = h.code AND u.live AND u.tier = 'executable')
           AND NOT EXISTS (SELECT 1 FROM up u
                            WHERE u.code = h.code AND u.live
                              AND u.court_ruling_kind = 'hold_as_is'
                              AND u.court_ruling_at >= k.locked_at)
         ORDER BY h.code
        """,
    },
    "horizon_drift": {
        "desc": (
            "轨道漂移:holdings.holding_horizon 与 trigger_ledger.track 不一致(两把尺子退出纪律相反)"
            " —— ⚠️ 历史项:三轨随 DEC-218 D5(2026-09-04)退役,两列都是历史标签,**不再进每日必办**"
        ),
        "queue": False,
        "why": (
            "⚠️ **DEC-218 D5 三轨退役后本项无对象**:`holding_horizon` 与 `track` 都是冻结的历史标签,"
            "不再驱动任何退出纪律(#569 不成立的原因)。以下为退役前原文,只作存档 —— "
            "同一只票同时挂着两条**互相排斥**的退出铁律(t1 = T+3 强制处置 / "
            "core = 动态估值退出、绝不因短期没涨砍仓)⇒ 哪天想卖都有理由、哪天想拿也都有理由 "
            "= 纪律失效;且胜率桶会同时污染两个轨。**持仓票以 holdings 为单一真相**。"
            "处置:裁定该票真轨后,不符的腿走 `review_trade_plan(action='court_dispose')` "
            "收口,或重挂正确 track 的腿"
        ),
        "sql": """
        SELECT h.code AS code,
               'holdings=' || COALESCE(h.holding_horizon, 'NULL') ||
               ' vs trigger#' || t.trigger_id || '.track=' || t.track AS details
        FROM holdings h JOIN trigger_ledger t ON t.code = h.code
        WHERE h.closed_at IS NULL AND t.status = 'armed' AND t.track IS NOT NULL
          -- 🔴 2026-10-11 全量复审:空 horizon 按 swing(与 191ca346「空 horizon / 空 track 一律按 swing」同一口径)——
          --    DEC-218 D5 后新仓 holding_horizon 恒空,而 10-08 起新出场腿 track 写 swing ⇒ 原判据把每只新仓永久判漂移
          AND COALESCE(h.holding_horizon, 'swing') <> t.track
          -- 🔴 pending_work #441(裁决庭 2026-09-06):庭对这条腿裁过 hold_as_is 仍每晚重入队 ——
          --    处置口(court_ruling)与判据(两列相等)不在同一字段上 ⇒ 认 hold_as_is 为有效终态
          AND COALESCE(t.court_ruling_kind, '') <> 'hold_as_is'
        """,
    },
    "one_shot_overdue": {
        "desc": (
            "一次性条款到期未办:`holding_thesis.kill_conditions` 里 kind='one_shot' 且仍 pending 的条款,"
            "`due_date` 已过而没有终态(satisfied / void)"
        ),
        "queue": True,
        "why": (
            "🔴 到期未办与未到期在读口长得一模一样(都是 pending)—— 没有这一项,一条「中报后第一场庭必须复核」"
            "可以躺过好几场庭而每场都以为「还没到那天」。"
            "处置:办掉 —— `update_holding_kill_condition(status='satisfied' 或 'void', note ≥10 字)`;"
            "或改期 —— `update_holding_kill_condition(due_date=…, reason=为什么延)`。"
            "⚠️ 不许为了消行把 kind 改成 persistent —— 那是把「办不办」问题改写成「没有到期」。"
        ),
        "sql": """
        SELECT ht.code AS code,
               'one_shot 到期未办 ' || (CURRENT_DATE - (c->>'due_date')::date) || ' 天(due ' ||
               (c->>'due_date') || ' · 论点 ' || ht.status || '):' ||
               left(COALESCE(c->>'condition', ''), 60) AS details
        FROM holding_thesis ht,
             jsonb_array_elements(COALESCE(ht.kill_conditions, '[]'::jsonb)) c
        WHERE ht.status IN ('active', 'killed')
          AND c->>'kind' = 'one_shot'
          AND COALESCE(c->>'status', 'pending') = 'pending'
          AND COALESCE(c->>'due_date', '') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
          AND (c->>'due_date')::date < CURRENT_DATE
        """,
    },
    "one_shot_undated": {
        "desc": (
            "一次性条款没有到期日:kind='one_shot' 且仍 pending,但 `due_date` 缺失或不是 ISO 日期"
            "(写口 2026-09-18 起拒收新的;这一项端的是存量)"
        ),
        "queue": True,
        "why": (
            "🔴 没有到期日的一次性条款,`one_shot_overdue` 永远看不见它 —— 它会一直以「未到期」的样子挂着。"
            "处置:补日期 —— `update_holding_kill_condition(due_date='YYYY-MM-DD', reason=…)`"
            "(日期是判断:按条款原文里的披露日 / 窗口末日 / 议案到期日定,不由代码猜);"
            "写不出日期的条款不是 one_shot ⇒ 同一调用改 kind='persistent' 并在 note 说明。"
            "存量 2026-09-18 现查 5 条(XXXXXX ×2 · XXXXXX ×2 · XXXXXX 已结算不计)—— 这一项办完就该恒 0。"
        ),
        "sql": """
        SELECT ht.code AS code,
               'one_shot 无 due_date(论点 ' || ht.status || '):' ||
               left(COALESCE(c->>'condition', ''), 60) AS details
        FROM holding_thesis ht,
             jsonb_array_elements(COALESCE(ht.kill_conditions, '[]'::jsonb)) c
        WHERE ht.status IN ('active', 'killed')
          AND c->>'kind' = 'one_shot'
          AND COALESCE(c->>'status', 'pending') = 'pending'
          AND NOT (COALESCE(c->>'due_date', '') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
        """,
    },
    # ── ISSUE-0823C2(2026-09-18 · 求值口 / 写口已接)· 价格型 kill 的阈值由动态量冻出 ─────────────────
    #   「收盘跌破 WAC 438.00 的 −15% = 372.30」:WAC 加减仓后会变,372.30 不会跟 ⇒ 一条会漂的 kill = 一条随时间
    #   自己失效的止损,失效时没有任何告警。治法(比值表达 `metric_ref`)已在写口 / 求值口接上,
    #   存量条款**由持仓法庭改写**(改写是判断:参照哪个量、比例多少),机器只负责让它每晚出现在庭眼前。
    #   词表与 Python 侧 `kill_dynamic_refs.DYNAMIC_REF_RE` **同一串**(真库 parity 测试钉两边一致)。
    "kill_frozen_dynamic_ref": {
        "desc": (
            "kill 阈值由动态量冻出:待办价格型条款原文里有筹码成本 / WAC / 均线 / VWAP / 动态保护位,"
            "而阈值是静态价且没有 `metric_ref`(比值表达)"
        ),
        "queue": True,
        "why": (
            "🔴 动态量之后漂了阈值不跟 —— 300395「跌破 cost_50pct 88.80」三天后两种读法结论相反;"
            "机械照旧拿收盘价比那个静态价,该条会**静默失效**。"
            "处置:改写成比值条款 —— `upsert_holding_thesis` 该条带 `metric_ref`(如 `close/weight_avg`;"
            "`close/cost_50pct` 中位成本也可 · 2026-11-06 筹码换 tushare 后有值)+ `direction` + 比值 `threshold`"
            "(文本变了 = 新条款),或 `update_holding_kill_condition(metric_ref='close/wac < 0.85', reason=…)` 只改那一格;"
            "显式维持静态价也行,但要在 note 写为什么(那就不再是「没人注意」)。"
            "⚠️ 不许为了消行把 metric 改成非价格型 —— 那是把「会漂」改写成「机械不核」。"
        ),
        "sql": _KILL_FROZEN_DYNAMIC_REF_SQL,
    },
    "thesis_missing": {
        "desc": "论点缺行:active 持仓在 holding_thesis 无 active 行(持仓法庭无 kill 清单可核)",
        "queue": True,
        "why": (
            "**段1 持仓法庭对这只票无 kill 清单可核** —— 而段1 的硬纪律是「只核 kill · "
            "无信号=维持」,没有 kill 清单等于这只票在裸奔(既不会被 kill,也没人敢动)。"
            "处置:段1 S1 当场补建最小纪律版(止损 −15% / 锚破位 / exclude 公告)"
            "走 `upsert_holding_thesis`"
        ),
        "sql": """
        SELECT h.code AS code,
               '仓位(意图口径)' || round(h.intent_pct * 100, 2) || '% 无 active thesis' AS details
        FROM holdings h
        WHERE h.closed_at IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM holding_thesis th
              WHERE th.code = h.code AND th.status = 'active'
          )
        """,
    },
    # 🔴 DEC-244 D6(DEC-239 D6 · 2026-09-25)· 持仓终态路径两项:昨庭命中名单(队列 · 段 A 开场看)+ hold 行缺四档(计数)
    "hold_motion_watch": {
        "desc": (
            "昨庭反死扛 / 反贪婪命中的持仓(hold 行 `update_log.dec244_hold_motion.hit=true`)—— 今夜若仍命中,"
            "段 A 应先出议案(减仓预案 origin=position_court 或 set_holding_divergence open)再落 hold;"
            "🔴 2026-10-14 起闸门 22 只贴档不强制议案(用户拍板 · W1-E E.1):没出议案 hold 行照收,写口回执提示并留痕 motion_missing"
        ),
        "queue": True,
        "why": (
            "🔴 病(审计件 09-25 §5):XXXXXX 本周期 −43% 每夜 hold 复述 ×14、XXXXXX ×15,反死扛 / 反贪婪只在 skill 散文里、"
            "hold 行 reasons 0/23 提及 ⇒ 机器守不了「连续 2 庭命中必出议案」(DEC-239 D6)。现在四档随 hold 行落 `update_log`,"
            "本队列 = 昨庭命中名单:0 行 = 昨庭无命中或昨庭没开;处置 = 今夜落 hold 前先二选一出议案(议案归用户拍 · 哲学 1);"
            "2026-10-14 起不出议案不再拒收(只贴档 · W1-E E.1),连续两庭仍无载体的行由写口 advisory + motion_missing 留痕说破"
        ),
        "sql": """
        WITH last AS (
          SELECT DISTINCT ON (d.stock_code) d.stock_code, d.decision_date, d.created_at, d.update_log
            FROM decisions d
           WHERE d.task_id = 'daily_council' AND d.domain = 'stocks' AND d.action_type = 'hold'
             AND d.voided_at IS NULL AND COALESCE(d.source, '') <> 'mechanical'
             AND d.created_at >= """
        + PREV_COURT_NIGHT_START_SQL
        + """
           ORDER BY d.stock_code, d.created_at DESC
        ), hit AS (
          SELECT l.stock_code, l.decision_date, l.created_at, e
            FROM last l, jsonb_array_elements(COALESCE(l.update_log, '[]'::jsonb)) e
           WHERE e->>'audit' = 'dec244_hold_motion' AND (e->>'hit')::boolean
        )
        SELECT h.stock_code AS code,
               '反死扛 / 反贪婪命中 · 连击 ' || COALESCE(h.e->>'streak', '1')
               -- 印庭日(开链那晚 · `court_day` 18:00 翻转口径)不印 decision_date:庭跨午夜落库,decision_date 是次日
               -- (10-27 实证:10-26 夜的庭在 10-27 夜的队列里印成「昨庭 @2026-10-27」,读着像今晚)
               || ' · 昨庭 @' || (((h.created_at AT TIME ZONE 'Asia/Shanghai') - interval '18 hours')::date)::text
               || '(stubborn=' || COALESCE(h.e->>'stubborn_grade', '—') || ' · greed=' || COALESCE(h.e->>'greed_grade', '—')
               || CASE WHEN COALESCE((h.e->>'motion_missing')::boolean, false) THEN ' · 昨庭未出议案(motion_missing · W1-E E.1)' ELSE '' END
               || ')· 今夜仍命中 ⇒ 先出议案(减仓预案 origin=position_court 或 set_holding_divergence open)再落 hold(闸门 22 · 2026-10-14 起只贴档不强制 · 不出议案写口提示)' AS details
          FROM hit h
          JOIN holdings ho ON ho.code = h.stock_code AND ho.closed_at IS NULL
         ORDER BY h.stock_code
        """,
    },
    # 🪦 DEC-245 8.3「保护线本周期击穿 ≥N 次必有终态」队列 `guard_breach_terminal` 整条删(DEC-342 · 12-03 死件确认:
    #    残仓保护腿改「成本线读数」后计数的武装方集合为空 ⇒ 恒 0 行 · 规则 `holding.cost_line_reading`)
    "hold_grade_missing": {
        "desc": "近 2 日段 A hold 行缺 stubborn_grade / greed_grade(DEC-244 D6 必填 · 缺 = 闸门 22 无从判 · 只计数不排队)",
        "queue": False,
        "why": (
            "四档没落 `update_log` 的 hold 行,机器判不了命中,「连续 2 庭必出议案」对它失效;本项计数进 18:20 日报,"
            "让漏答可见(0 = 近 2 日 hold 行全带四档,或近 2 日没开庭)"
        ),
        "sql": """
        SELECT d.stock_code AS code,
               'hold 行缺 stubborn_grade / greed_grade(段 A 必填 · DEC-244 D6)@' || d.decision_date::date::text AS details
          FROM decisions d
         WHERE d.task_id = 'daily_council' AND d.domain = 'stocks' AND d.action_type = 'hold'
           AND d.voided_at IS NULL AND COALESCE(d.source, '') <> 'mechanical'
           AND d.created_at >= now() - interval '2 days'
           AND NOT EXISTS (
                 SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
                  WHERE e->>'audit' = 'dec244_hold_motion'
                    AND (e->>'stubborn_grade' IS NOT NULL OR e->>'greed_grade' IS NOT NULL)
               )
         ORDER BY d.stock_code
        """,
    },
    "same_side_target_conflict": {
        "desc": "同标同向活单目标权重不一致:两张活 plan 指向不同目标权重(不是互斥腿,是两套裁决)",
        "queue": True,
        "why": (
            "同一只票同一方向挂着两个**不同的目标权重**,扳机各按各的执行 ⇒ 哪张先 fire 哪张说了算 = 纪律失效。"
            "同目标权重的两张(上下互斥腿)**不报**,那是一个预案的两条腿(XXXXXX 09-06 那对)。"
            "处置:段 C 对一张 `review_trade_plan(action='court_dispose')` 收口,或改目标权重使其一致"
        ),
        "sql": """
        SELECT tp.code AS code,
               tp.side || ' · ' || count(*) || ' 张活单 · 目标权重 ' ||
               string_agg(DISTINCT coalesce(tp.target_position_pct::text, 'NULL'), ' / ') AS details
        FROM trade_plans tp
        WHERE tp.status NOT IN (__TERMINAL_IN__)
        GROUP BY tp.code, tp.side
        HAVING count(DISTINCT coalesce(tp.target_position_pct, -1)) > 1
        """.replace("__TERMINAL_IN__", TERMINAL_STATUS_SQL_IN),
    },
    "trigger_contra": {
        "desc": (
            "触发器条件写反:kill 侧方向权重条款挂进场腿 · 或触发与确认方向相反(必 fired + 必不通过)"
        ),
        "queue": True,
        "why": (
            "条件写反 ⇒ **必然 fired 且必然不通过** ⇒ 这条腿既占着「已触发待处置」红区名额,"
            "又永远给不出保护。与空转腿(dead_leg)成对:那个是「永远不响」,这个是「响了也没用」。"
            "处置:按 details 指的方向重挂该腿(写入侧闸 `trigger_lint` 已挡新的,存量得裁决庭点头改)"
        ),
    },
    # 🔴 `#625`(2026-09-17)· 与 `trigger_contra` 同族:那个查「条件写反 ⇒ 必响必不通过」,
    #   本项查「价格腿没有价 ⇒ 永不响」。写入侧 `_arm_one` 已拦新写的(缺顶层 value 取唯一同向
    #   `price` 条款,取不到硬拒);本项扫存量 —— **恒 0 是预期读数**,长期 0 时先核判据还活着
    #   (`tests/integration/test_leg_terminal_family_0916.py` 种一条 NULL 腿必抓)。
    #   SQL 住 `trigger_lint.price_leg_no_value_sql`(与写入侧同源 · `ledger_check_sql` 路由)。
    "price_leg_no_value": {
        "desc": "价格腿缺触发价:above/below 活腿顶层 value 为 NULL ⇒ 扳机永不为真(09-14 603267 #2141)",
        "queue": True,
        "why": (
            "`_trigger_matches` 对 `value is None` 恒返 False ⇒ 这条腿挂着、卡面印着,**永远不会响** ——"
            "09-14 全账户唯一一张 executable 买入单就这样 50 分钟零响应。"
            "处置:`manage_trigger(update_price)` 补触发价,或 dispose 后按条款重挂;"
            "写入侧 `_arm_one` 已拒收新的,本项命中说明有绕过写口的写路,先找写路再补价"
        ),
    },
    "seat_tag_dead_pattern": {
        "desc": "席位白名单空转:seat_tags 某条 active pattern 按自身上榜频率已久无命中(下限 30 天 · 低频席位放宽 · #895)",
        "queue": True,
        "why": (
            "这条 pattern **等于不存在**:`classify_seat` 匹配不到只会静静返 `other`,两侧都不报错,"
            "于是该类席位在证据包里恒显 0 —— 看着「这票没有量化席位」,真相是「白名单认不出它」。"
            "最常见成因是**券商并购改名**(实发:国泰君安 → 国泰海通)或营业部撤并。"
            "处置:核实该席位是否还存在 —— 改名了就更新这行 pattern(用**真名的归一形**),"
            "撤销了就置 `active=false` 并在周会记一笔。**不要删行**(留着才知道当初为什么加它)。"
        ),
        "sql": f"""
        WITH nz AS (
          SELECT id, tag, pattern,
                 replace(replace(replace(replace(replace(pattern, ' ', ''),
                   '股份有限公司',''), '有限责任公司',''), '有限公司',''),
                   '证券营业部','营业部') AS p
          FROM seat_tags WHERE active
        ), hist AS (
          SELECT DISTINCT trade_date,
                 replace(replace(replace(replace(replace(exalter, ' ', ''),
                   '股份有限公司',''), '有限责任公司',''), '有限公司',''),
                   '证券营业部','营业部') AS s
          FROM lhb_inst WHERE trade_date >= CURRENT_DATE - 365
        ), win AS (
          SELECT min(trade_date) AS w0 FROM lhb_inst WHERE trade_date >= CURRENT_DATE - 365
        ), per AS (
          SELECT nz.id, nz.tag, nz.pattern, max(h.trade_date) AS last_hit,
                 count(DISTINCT h.trade_date) AS hit_days
          FROM nz LEFT JOIN hist h ON h.s LIKE '%%' || nz.p || '%%'
          GROUP BY nz.id, nz.tag, nz.pattern
        ), thr AS (
          -- 🔴 #895(2026-10-13)· 「空转」按 pattern 自己的上榜频率判,不是一刀切 30 天:
          --   低频量化席位(中信证券总部 · 06-05 起 130 天 10 个上榜日)30 天没上榜是常态,
          --   原判据每夜把它端上庭必办(#892 第 4 条已判误报而判据未改 ⇒ 夜夜复现)。
          --   dead_after = max(下限天数, 尾概率阈 ÷ 该 pattern 的日均上榜率)· 泊松:连 t 天 0 命中的概率
          --   exp(−λt) 低于 SEAT_TAG_DEAD_TAIL_P 才算空转;上榜日不足 SEAT_TAG_DEAD_MIN_HIT_DAYS ⇒ 频率估不出,
          --   退回下限(= 原判据)。高频席位(国泰君安改名那类)阈值落在下限 30 天上 ⇒ 原能力一个字不丢。
          SELECT per.*, win.w0,
                 CASE WHEN per.hit_days >= {SEAT_TAG_DEAD_MIN_HIT_DAYS}
                      THEN GREATEST({SEAT_TAG_DEAD_MIN_DAYS}::numeric,
                                    ceil({_SEAT_TAG_DEAD_NEG_LN_P:.4f}
                                         * (CURRENT_DATE - win.w0 + 1)::numeric / per.hit_days))
                      ELSE {SEAT_TAG_DEAD_MIN_DAYS}::numeric END AS dead_after
          FROM per, win
        )
        SELECT thr.pattern AS code,
               'tag=' || thr.tag || ' · '
               || COALESCE('末次命中 ' || thr.last_hit || '(' || (CURRENT_DATE - thr.last_hit) || ' 天前)',
                           '近一年 0 命中')
               || ' · 按自身频率(' || thr.w0 || ' 起 ' || thr.hit_days || ' 个上榜日)'
               || thr.dead_after || ' 天无命中才算空转 · 疑券商改名 / 营业部撤并' AS details
        FROM thr
        WHERE (thr.last_hit IS NULL OR CURRENT_DATE - thr.last_hit > thr.dead_after)
          -- 🔴 断供守卫:`lhb_inst` 近 30 天**一行都没有**时,「0 命中」说明的是**上游断供**,
          -- 不是 pattern 失效 —— 那种情况下本项会把全部 pattern 一次性报成空转(假阳性风暴),
          -- 而真正该报的是数据源故障。窗口空 ⇒ 本项整体不出行(数据缺位诚实 skip · 哲学7 C 分级)。
          AND EXISTS (SELECT 1 FROM lhb_inst WHERE trade_date >= CURRENT_DATE - 30)
        """,
    },
    "thesis_direction_stale": {
        "desc": "持仓论点正文引用的方向键已不含本票,且正文没提本票现属的方向(拆 / 并方向后正文没跟着改)",
        "queue": True,
        "why": (
            "论点正文是持仓法庭每晚读的那段话,也是段 A「依据」的来源:正文说它属旧方向,庭就会拿旧方向的段位 / 派发读数"
            "去想这只票(10-07 夜 XXXXXX 仍写「ai_compute_chain 光模块环」,而材料链判 distribute、光模块环 unknown)。"
            "处置:`upsert_holding_thesis(code, thesis_append='现属 <新方向键>(拆 / 并方向日期 · 依据)')` 只追加一句(不必整份回贴),论点实质与 kill 条款不动;"
            "正文一提新方向键本项即消行。判据只认 `active_directions.status='active'` 的 key_stocks。"
        ),
        "sql": """
        SELECT ht.code AS code,
               '持仓论点正文引用方向 ' || d_old.direction_key || ',而本票现属 ' ||
               string_agg(DISTINCT d_new.direction_key, ' / ') ||
               '(拆 / 并方向后正文没改)· 处置:upsert_holding_thesis(code, thesis_append=''现属 <新方向键>(日期 · 依据)'') 只追加一句(条款不动 · 补上即消行)' AS details
        FROM holding_thesis ht
        JOIN holdings h ON h.code = ht.code AND h.account_id = ht.account_id AND h.closed_at IS NULL
        JOIN active_directions d_old
          ON d_old.status = 'active' AND position(d_old.direction_key IN ht.thesis_text) > 0
         AND NOT EXISTS (
               SELECT 1 FROM jsonb_array_elements(COALESCE(d_old.key_stocks, '[]'::jsonb)) e
               WHERE e->>'code' = ht.code)
        JOIN active_directions d_new
          ON d_new.status = 'active' AND d_new.direction_key <> d_old.direction_key
         AND EXISTS (
               SELECT 1 FROM jsonb_array_elements(COALESCE(d_new.key_stocks, '[]'::jsonb)) e
               WHERE e->>'code' = ht.code)
         AND position(d_new.direction_key IN ht.thesis_text) = 0
        WHERE ht.status = 'active'
        GROUP BY ht.code, d_old.direction_key
        ORDER BY ht.code
        """,
    },
    # 🔴 2026-11-12 独立评审(钱的路径):卖出侧到价没裁、机器代卖也没卖成 ⇒ 卡面写「已收盘 · 未成交 · 明日开盘前重新评估」,
    #    可原先没有读方把它送进庭 ⇒ 第二天开盘那只仓没人答 —— 进必办,段 A 对这只仓必答终态
    "sell_arrival_unsold": {
        "desc": (
            "卖出侧到价没卖成:执行官没给最终裁定(没裁 / 裁「看」后到期没再裁)、机器代卖也没成(15:00 之后才轮到 `after_close` · "
            "被在途卖单占满到收盘 `inflight` · 代卖失败 `failed` · 当天买的仓卖不了 `t1` · 代卖单挂到收盘过期 `expired` · "
            "腿上没写卖多少 `no_shares` · 庭写的条件没过 `review`)"
            "而仓还在 ⇒ 段 A 对这只仓必答终态"
        ),
        "queue": True,
        "why": (
            "评审 11-12 #6:15:00 之后才轮到的代卖赶不上收盘集合竞价 ⇒ 不落指令,卡面写「明日开盘前重新评估」,"
            "可「明日开盘前」没有任何人被叫到 —— 第二天这只仓照旧挂着昨天的剧本开盘。行里带 票 · 腿类型 · 触发价 · 到价时刻 · "
            "为什么没卖成;庭段 A 对这只仓答终态(卖 / 减 / 维持并写读数),落下本仓的 daily_council **持仓侧**裁决即清除"
            "(买入侧的观察 / 否不算 · 低项 M4);"
            "仓已清 / 股数为 0 不再列 · 价回到触发价之上已清(`cleared`)不列;0 行 = 近 7 日卖出侧到价都卖成了、被裁了或已答过"
        ),
        "sql": SELL_ARRIVAL_UNSOLD_SQL,
    },
    # 🪦 `line_premise_unanswered`(DEC-311 ④ · 昨夜主攻线前提被推翻 ⇒ 庭 `premise_answers` 必答)DEC-338 起已删:
    #   唯一写方(20:14 线前提复盘)W5j 已删,夜里不再出线的授权;库里遗留的 `mechanical_precheck_daily(scope='line_premise')`
    #   hit 行只作历史,不再进必答队列(否则每晚列一条庭已无处可答的行)
}


def ledger_check_sql(key: str) -> str:
    """取体检项 SQL · `trigger_contra` / `price_leg_no_value` 走 `src/db/trigger_lint.py` 单一真相(不在此抄一份)."""
    if key == "trigger_contra":
        from src.db.trigger_lint import trigger_contra_sql

        return trigger_contra_sql()
    if key == "price_leg_no_value":
        from src.db.trigger_lint import price_leg_no_value_sql

        return price_leg_no_value_sql()
    return str(LEDGER_CHECKS[key]["sql"])


# 进每日必办队列的体检项(①②③ 是 0115 前存量 · 只进周会存量档)
QUEUED_LEDGER_CHECKS: tuple[str, ...] = tuple(k for k, v in LEDGER_CHECKS.items() if v["queue"])

__all__ = [
    "DEAD_LEG_LEDGER_SQL",
    "DEAD_LEG_PLANS_SQL",
    "LEDGER_CHECKS",
    "QUEUED_LEDGER_CHECKS",
    "SELL_ARRIVAL_UNSOLD_SQL",
    "is_ruling_discharged",
    "is_settled_by_fill",
    "ledger_check_sql",
    "MISSING_CARRIER_BUY_SQL",
    "PENDING_RULINGS_SQL",
    "PLAN_REVIEW_SQL",
    "PLAN_NON_TERMINAL_STATUS",
    "PLAN_SELL_SIDES",
    "STUCK_PLANS_SQL",
    "SELL_SIDE_ACTIONS",
    "T1_DEFERRED_REDUCE_ABS_MIN",
    "T1_DEFERRED_REDUCE_REL_MAX",
    "is_t1_deferred_reduce",
    "JUDGE_ONLY_KEYS",
    "t1_deferred_reduce_sql",
]
