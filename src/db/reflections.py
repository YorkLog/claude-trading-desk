"""reflections 表 PG 访问层(P2-1d 失败反思学习闭环 · DEC-090 · 2026-05-30)

模块定位:
- 学习闭环第四块:失败反思(Reflexion/FinCon · 去掉反思闭环掉 ~1.5 Sharpe)
- insert_reflection:写概念化教训(pool 版 · @transactional)· ⚠️ DEC-110 C2 真核:record_reflection MCP
  实走 record_decision.py 直连版(psycopg.connect tuple-row)· 本 pool 版 0 生产 caller(仅单测)·
  供未来 scheduler/job 进程复用 · 两版共享 REFLECTION_INSERT_SQL 单一真相(去留待用户)
- query_reflections_by_setup:决策前查同类失败教训(skill-04/81 经 query_reflections MCP 调)
- find_unreflected_failed_decisions:失败决策识别(纯 SQL 无 LLM · 红线 8 数据准备侧)

设计取舍(防"凭感觉" · 防"提前抽象"):
- 跟 src/db/benchmark_quotes.py / decisions.py 范式一致(pool · @transactional 写 · helper 读返 []/None)
- applicable_setup 泛化 setup({code?,stage?,theme?,domain?})· part C LLM 概念化产出
  (decisions 表无 entry_stage/theme 列)· query 走 JSONB @> containment(GIN 索引)
- 失败识别 standalone(_aggregate_outcome_dimensions 算的是 by-stage 胜率聚合 · 非失败识别 · 不复用)
- decision_id 逻辑 join decisions.decision_id · 无硬 FK(镜像 recommendation_outcomes · 0026 避跨表耦合)

红线落实:
- 红线 9 · 读 helper 缺数据返 []/None · 不抛 · 不写时段判断
- 红线 7 · 无 anthropic / openai · 纯 SQL
- 红线 8 · find_unreflected_failed_decisions 纯 SQL 无 LLM(概念化是 part C用户触发 task)

⚠️ DEC-090 钦定(2026-05-30)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-090-winrate-p2-1d-failure-reflection-2026-05-30.md
"""

from __future__ import annotations

import datetime as _dt
import json as _json
from typing import Any, cast

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.db.action_semantics import NO_DIRECTION_SQL_IN, sell_side_row_sql
from src.db.pool import db_session, transactional

logger = get_logger("db")

# DEC-173 批3 A1 · 行级卖侧判据(卖侧 6 action ∪ T+1 降级减仓)· 本文件三处引用同一份渲染
_SELL_SIDE_ROW = sell_side_row_sql("d")


FAILURE_PATTERNS: tuple[str, ...] = (
    "entry_stage_weight_error",
    "fundamental_signal_miss",
    "technical_overfit",
    "sentiment_trap",
    "liquidity_trap",
    "external_shock",
    "missed_opportunity",  # DEC-128 A10 · 观察未执行 t5_alpha>5% 自动反思
    # ⚠️ DEC-172(2026-08-04 · alembic 0111)· 执行断层:判断没错但没落成交
    #   (kill 命中未卖 / 预案有终态无 / fired 未处置)· 与认知类失败严格分开
    "execution_gap",
    # 🔴 DEC-213 §1.4 / PLAN 4.13(2026-09-03 · 0214 · B 轮总控与 CHECK 同批登记)· 卖出侧与进场位置的
    #    失败形态 —— 此前全被迫归入 fundamental_signal_miss / execution_gap(lane-L7 F-06)。
    #    语义与 exit_quality_daily 列的对应见 0214 迁移 docstring;三份镜像 = 本元组 ↔ CHECK ↔ 两处 MCP Literal。
    "exit_too_early",  # 卖了以后又涨(post_exit_t5/t10/t20 显著为正)
    "profit_giveback",  # 到过目标/峰值没兑现,回吐了(giveback_pct 高 · capture_ratio 低)
    "capitulation_exit",
    # 追高进场 · 🔴 DEC-298 / DEC-303 起只指没有资金意图依据的追价(原「栏杆外追价」那一半随买区栏杆 DEC-338 已退役)——
    #   pre5 高 / 距点火 0~3 日本身不算:五行写明资金意图的强势买入失败按真实原因归类,原口径 pre5 > 板幅追高线 / 距点火 0~3 日只作读数
    #   (与 query_decisions 工具说明同一口径)
    "chase_entry",
)
CREATED_BY_VALUES: tuple[str, ...] = ("decision_learning_llm", "user_manual", "system_auto")
# DEC-173 收尾批 E(2026-08-09 · alembic 0118)· 教训身份三态 + 被取代态
REFLECTION_STATUSES: tuple[str, ...] = ("active", "observation", "falsified", "superseded")
LESSON_MIN_LEN: int = 50  # 反偷懒硬底 · 对齐 DB CHECK char_length(lesson_text)>=50

# DEC-110 C2(2026-06-03)· reflections INSERT SQL 单一真相
# 本 pool 版 insert_reflection + record_decision.py MCP 直连版 insert_reflection 都用此常量
# (两版连接架构不同[pool dict-row vs MCP psycopg.connect tuple-row]· SQL 共享 · schema 变只改这一处)
# ⚠️ DEC-173 收尾批 E(0118)· `status` 随写入定身份:机器模板条出生即 'observation',
# 人/LLM 写的机制级教训才是 'active'。不给默认值靠调用方传 —— 「这是教训还是观察」
# 是写的人该回答的问题,不该由数据库默认值替他答。
REFLECTION_INSERT_SQL = """
    INSERT INTO reflections
        (decision_id, failure_pattern, lesson_text, applicable_setup,
         confidence_1_10, created_by, status)
    VALUES (%(decision_id)s, %(failure_pattern)s, %(lesson_text)s, %(applicable_setup)s,
            %(confidence_1_10)s, %(created_by)s, %(status)s)
    RETURNING id
"""

GIVEBACK_FAILURE_PCT = 12.7

#: 卖出决策 ↔ 已归档周期的对齐窗(日历日)· **两个方向都要留**:成交回报可能补录
#: (decision 晚于 closed_on · eod_log 3.1b),而庭的卖出裁决又早于成交一天。
#: ⚠️ 窗内若有同码的另一个周期会一并命中 —— 这是**分诊队列**不是判决:
#: 宁可多写一条教训,也不要漏掉「卖得对但卖得晚」那一类(哲学 7 · 漏比骚扰贵 100 倍)。
GIVEBACK_MATCH_WINDOW_DAYS = 5

# 该卖出决策对应周期的**距峰回吐**(对不上 / 没算出 = NULL · 不猜)。
# 三处共用同一份表达式(SELECT 列 / WHERE 臂 / ORDER BY 键)—— 一把尺子,不是三把。
_CYCLE_GIVEBACK_SCALAR = f"""(
            SELECT max(eq.giveback_pct) FROM exit_quality_daily eq
             WHERE eq.code = d.stock_code
               AND eq.account_id = coalesce(d.account_id, 'main')
               AND eq.cycle_state = 'closed'
               AND eq.measurable
               AND eq.closed_on BETWEEN
                     (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date
                     - {GIVEBACK_MATCH_WINDOW_DAYS}
                 AND (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date
                     + {GIVEBACK_MATCH_WINDOW_DAYS}
        )"""

_BATCH_GIVEBACK_SCALAR = """(
            SELECT max((pk.peak - e.px * COALESCE(rt.ratio, 1)) / NULLIF(pk.peak, 0) * 100)
              FROM (
                    SELECT COALESCE(h.cycle_opened_at, h.first_added_at)::date AS opened_on,
                           h.cost_basis_history AS hist
                      FROM holdings h
                     WHERE h.code = d.stock_code AND h.account_id = coalesce(d.account_id, 'main')
                    UNION ALL
                    SELECT hc.opened_at::date, hc.cost_basis_history
                      FROM holding_cycles hc
                     WHERE hc.code = d.stock_code AND hc.account_id = coalesce(d.account_id, 'main')
                   ) c
              CROSS JOIN LATERAL (
                    SELECT (x->>'price')::numeric AS px, left(x->>'date', 10)::date AS ds
                      FROM jsonb_array_elements(COALESCE(c.hist, '[]'::jsonb)) x
                     WHERE x->>'decision_id' = d.decision_id::text
                       AND regexp_replace(COALESCE(x->>'action', ''), '^.*:', '')
                           NOT IN ('phantom_purge', 'corporate_action')
                       AND (CASE WHEN jsonb_typeof(x->'price') = 'number'
                                 THEN (x->>'price')::numeric END) > 0
                       AND COALESCE(x->>'date', '') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}'
                   ) e
              CROSS JOIN LATERAL (
                    SELECT max(q.close) AS peak FROM daily_quotes_qfq q
                     WHERE q.code = d.stock_code AND q.trade_date >= c.opened_on AND q.trade_date < e.ds
                   ) pk
              LEFT JOIN LATERAL (
                    -- ≤ 卖出日最近一行的 qfq_ratio(与 `exit_quality._TARGET_RATIO_SQL` 同口径 · 写成 max 日期子查询:
                    --   COUNT 版守卫不许 SQL 里出现截断关键字)
                    SELECT q2.qfq_ratio AS ratio FROM daily_quotes_qfq q2
                     WHERE q2.code = d.stock_code
                       AND q2.trade_date = (
                           SELECT max(q3.trade_date) FROM daily_quotes_qfq q3
                            WHERE q3.code = d.stock_code AND q3.trade_date <= e.ds
                              AND q3.qfq_ratio IS NOT NULL)
                   ) rt ON true
        )"""

_GIVEBACK_SCALAR = f"GREATEST({_CYCLE_GIVEBACK_SCALAR}, {_BATCH_GIVEBACK_SCALAR})"

_CANDIDATE_WATCH_ROW = """(
            d.action_type = 'hold' AND d.decision_class = 'candidate_verdict'
            AND NOT EXISTS (
                SELECT 1 FROM holdings h
                 WHERE h.code = d.stock_code AND h.account_id = coalesce(d.account_id, 'main')
                   AND h.first_added_at <= d.decision_date
                   AND (h.closed_at IS NULL OR h.closed_at > d.decision_date))
            AND NOT EXISTS (
                SELECT 1 FROM holding_cycles hc
                 WHERE hc.code = d.stock_code AND hc.account_id = coalesce(d.account_id, 'main')
                   AND hc.opened_at <= d.decision_date AND hc.closed_at > d.decision_date)
        )"""

# DEC-122 批3-4 + 收尾 P1(2026-06-11)· 失败决策识别 SELECT SQL 单一真相(DEC-110 C2 同手法)
# 本 pool 版 find_unreflected_failed_decisions + query_decisions MCP query_unreflected_failures_pg
# 共用此常量(两版连接/错误契约不同[pool 吞错返 [] vs MCP bubble MCPServerError]· SQL 共享)
# ⚠️ 判据变更只改这一处 · 两侧单测以对象同一性(is)断言防字符串漂移
# 历史教训:DEC-122 只修了本文件函数 · MCP 侧 inline 旧判据漂移 → 失败宇宙 1 行 vs 176 行
# ⚠️ DEC-146(2026-06-21)· 卖侧/无方向 action 集合走 src.db.action_semantics 单一真相
#   (SELL_SIDE_SQL_IN 6 项含 residual / NO_DIRECTION_SQL_IN 含 switch · 跨管线收敛防漂移 · 详 DEC-146)。
#   switch=换股无方向 · 与 phantom_purge 同列整行排除(原仅排 phantom_purge 是 switch 口径分裂)。
# 🔴 DEC-272 ④⑤(2026-10-07 · 0288):失败判据 / 排序 / 簇损失一律读**新尺**(下一个可成交开盘入场 · 减市值匹配指数);
#   新尺格还没回填(次日开盘才入场 ⇒ 比旧尺晚熟一天)才退回旧尺(决策日收盘 · 减沪深300)—— 每行各用它能拿到的最好那把尺,
#   一处定义、下面三条 SQL 共用(改尺不会两边走样)。
_A1 = "COALESCE(d.t1_alpha_x, d.t1_alpha)"
_A5 = "COALESCE(d.t5_alpha_x, d.t5_alpha)"
_A20 = "COALESCE(d.t20_alpha_x, d.t20_alpha)"
_DESK_FILL_PX = """(SELECT max(dd.fill_price) FROM desk_directives dd WHERE dd.decision_id = d.decision_id
        AND dd.fill_status = 'filled' AND dd.fill_price > 0
        AND dd.action IN ('buy', 'add', 'add_50', 'add_100', 'conditional_buy'))"""


def _fill_adj(n: str) -> str:
    """tN 的买入臂超额:有执行官盘中成交 ⇒ 按成交价的版本(任一缺 ⇒ NULL)· 否则开盘入场尺 · 再否则旧尺."""
    adj = f"d.{n}_alpha_x + (1 + d.{n}_return_x / 100.0) * (d.entry_open_x / NULLIF({_DESK_FILL_PX}, 0) - 1) * 100"
    return f"COALESCE({adj}, d.{n}_alpha_x, d.{n}_alpha)"


_A5_BUY = _fill_adj("t5")
_A20_BUY = _fill_adj("t20")
# 🔴 全盘复盘 12-03 C-4(#1395 ①):买入臂中期判据看**自报兑现窗** —— 兑现窗 ≤ 10 ⇒ 用兑现窗自己的超额(`realize_alpha_x` ·
#   没熟 ⇒ NULL 不命中)代替 t20;没报兑现窗 / > 10 ⇒ 照旧 t20(600261 兑现窗 3 日 · 原来只因 t20 −8.98 入队)
_MID_BUY_FAIL = (
    f"(CASE WHEN d.realize_window_td BETWEEN 1 AND 10 THEN COALESCE(d.realize_alpha_x, d.realize_alpha) < 0 "
    f"ELSE {_A20_BUY} < 0 END)"
)

_OWN_ENTRY_FILTER = """
                       AND regexp_replace(COALESCE(hx->>'action', ''), '^.*:', '')
                           NOT IN ('phantom_purge', 'corporate_action')
                       AND jsonb_typeof(hx->'price') = 'number' AND (hx->>'price')::numeric > 0
                       AND COALESCE(hx->>'date', '') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}'"""
_ENTRY_SHARES = (
    "CASE WHEN jsonb_typeof(hx->'quantity_shares') = 'number' AND (hx->>'quantity_shares')::numeric > 0 "
    "THEN (hx->>'quantity_shares')::numeric ELSE 1 END"
)
_OWN_FILL_PROFITABLE = f"""(
            EXISTS (
                SELECT 1
                  FROM holding_cycles hc
                 CROSS JOIN LATERAL (
                       SELECT sum((hx->>'price')::numeric * {_ENTRY_SHARES}) / NULLIF(sum({_ENTRY_SHARES}), 0) AS fill_px,
                              max(left(hx->>'date', 10)::date) AS fill_ds
                         FROM jsonb_array_elements(COALESCE(hc.cost_basis_history, '[]'::jsonb)) hx
                        WHERE hx->>'decision_id' = d.decision_id::text
                       AND COALESCE((hx->>'qty_pct')::numeric, 0) > 0{_OWN_ENTRY_FILTER}
                   ) own
                 CROSS JOIN LATERAL (
                       SELECT sum((hx->>'price')::numeric * {_ENTRY_SHARES}) / NULLIF(sum({_ENTRY_SHARES}), 0) AS sell_px
                         FROM jsonb_array_elements(COALESCE(hc.cost_basis_history, '[]'::jsonb)) hx
                        WHERE COALESCE((hx->>'qty_pct')::numeric, 0) < 0
                       AND left(hx->>'date', 10)::date > own.fill_ds{_OWN_ENTRY_FILTER}
                   ) sells
                 WHERE hc.code = d.stock_code AND hc.account_id = coalesce(d.account_id, 'main')
                   AND hc.closed_at IS NOT NULL
                   AND own.fill_px IS NOT NULL AND sells.sell_px >= own.fill_px)
        )"""

#: 决策日之后各笔卖出的成交均价(决策时周期正开着 · 之后清完)· 取不到 ⇒ NULL(不豁免)· 不是 f-string(里面有 `{` `}`? 无 · 但保持常量)
_LATER_SELL_AVG_PX = """(
            SELECT sum((hx->>'price')::numeric * (hx->>'quantity_shares')::numeric)
                   / NULLIF(sum((hx->>'quantity_shares')::numeric), 0)
              FROM holding_cycles hc
              CROSS JOIN LATERAL jsonb_array_elements(COALESCE(hc.cost_basis_history, '[]'::jsonb)) hx
             WHERE hc.code = d.stock_code AND hc.account_id = coalesce(d.account_id, 'main')
               AND hc.closed_at IS NOT NULL
               AND hc.opened_at <= d.decision_date AND d.decision_date < hc.closed_at
               AND regexp_replace(COALESCE(hx->>'action', ''), '^.*:', '')
                   NOT IN ('phantom_purge', 'corporate_action')
               AND jsonb_typeof(hx->'price') = 'number' AND jsonb_typeof(hx->'quantity_shares') = 'number'
               AND (hx->>'quantity_shares')::numeric > 0
               AND COALESCE((hx->>'qty_pct')::numeric, 0) < 0
               AND COALESCE(hx->>'date', '') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}'
               AND left(hx->>'date', 10)::date > (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date
        )"""
_SELL_TERMINAL_NOT_WORSE = f"({_LATER_SELL_AVG_PX} <= d.entry_open_x)"

_QUEUE_DECISION_IDS = """(
        SELECT x.decision_id
          FROM decision_observations o
          JOIN decisions x ON x.decision_id = ANY(o.version_ids)
         WHERE x.decision_id = o.decision_id OR x.actually_executed IS TRUE
    )"""

_UNREFLECTED_BODY = f"""
    FROM decisions d
    LEFT JOIN recommendation_outcomes ro ON ro.decision_id = d.decision_id
    LEFT JOIN stocks s ON s.code = d.stock_code
    WHERE d.decision_id IN {_QUEUE_DECISION_IDS}
      AND d.domain = %(domain)s
      AND d.decision_date >= %(cutoff)s
      -- DEC-122 批3-4 失败判据(方向感知 · 收尾审计 P1 修 2026-06-10):
      -- 初版无 action 区分 → 正确卖出(卖后大跌)被当失败入队且排最前 · 真卖飞永不入队。
      -- 买入/持有臂:t5_alpha < -3 OR t20_alpha < 0(追高毁 alpha / 中期跑输)
      -- 卖出/减仓臂:t5_alpha > +3 OR t20_alpha > 0(卖飞 · 卖后反而显著跑赢)
      -- 补充臂:recommendation_outcomes.win=false(evening 专属口径 · 历史保留)
      -- 无方向(phantom_purge 数据卫生 + switch 换股 · DEC-146)整体排除 · NULL 不命中 = 未熟诚实跳过
      -- ⚠️ DEC-173 批3 A1(ISSUE-23 · 2026-08-08)· 卖侧判据从「只看 action_type」升级为**行级**:
      -- T+1 阻断日的减仓裁决落库形态 = action 'hold' + target_position_pct 实质性下调,
      -- 老写法把它归进买入臂 ⇒「减仓后大涨」= 卖飞,却按买入臂判据(t5<-3)永不入队。
      -- ⚠️ DEC-213 §1.4(2026-09-03 · W4-B)· 卖出臂第二判据 **回吐**:方向对但没落袋。
      -- 上面那条卖出臂只认「卖飞」(卖完还涨),而 DEC-123 的卖侧 win 只判方向 ⇒
      -- 「到过 135 卖在 110」在账上是 win,永不入队(L7 F-01)。回吐 >= 基线均值即入队。
      AND d.action_type NOT IN {NO_DIRECTION_SQL_IN}
      -- 台账 #1136 ①:没有在场持仓的候选侧 hold(观察 / 挂提醒腿)不是多头仓位,整行不进
      AND NOT {_CANDIDATE_WATCH_ROW}
      AND (
          (NOT {_SELL_SIDE_ROW}
           AND ({_A5_BUY} < -3 OR {_MID_BUY_FAIL})
           -- 台账 #1240 ①:这张单自己有成交 ∧ 之后卖出均价不低于它的成交价 ⇒ 它自己是赚的 · 清仓之后的窗口尾巴不是它的账
           AND NOT {_OWN_FILL_PROFITABLE})
          OR
          ({_SELL_SIDE_ROW}
           AND ({_A5} > 3 OR {_A20} > 0)
           -- 台账 #1240 ①:之后实际卖得不比这张单的卖点高 ⇒ 方向对 · 窗口尾落在反弹日不算卖飞
           AND NOT COALESCE({_SELL_TERMINAL_NOT_WORSE}, FALSE))
          OR
          ({_SELL_SIDE_ROW}
           AND {_GIVEBACK_SCALAR} >= {GIVEBACK_FAILURE_PCT})
          OR ro.win = false
      )
      AND NOT EXISTS (
          -- 🔴 2026-09-28(DEC-256):superseded 行不算「已反思」—— 踏空自动反思曾把持仓 hold 误记成踏空(67 条 ·
          --    08-08 起 32/33 是持仓 hold)· 标 superseded 后,这些决策若真失败(16 条 t20<0)要能回到失败队列
          SELECT 1 FROM reflections r WHERE r.decision_id = d.decision_id AND r.status <> 'superseded'
      )
"""

UNREFLECTED_FAILED_SELECT_SQL = f"""
    SELECT d.decision_id, d.stock_code, d.decision_date, d.confidence, d.domain,
           d.candidate_source, s.name AS stock_name,
           {_A1} AS t1_alpha, {_A5} AS t5_alpha, {_A20} AS t20_alpha,
           ro.win, ro.t1_return_pct, ro.t20_return_pct, ro.date AS outcome_date,
           -- DEC-213 §1.4:进队理由要看得见 —— 没有这一列,LLM 只会看到一条「方向对」的卖出
           {_GIVEBACK_SCALAR} AS exit_giveback_pct,
           -- `#1075` ②(2026-11-02):腿被庭 court_dispose 撤过(多是同夜被 observe 覆盖)⇒ 没成交过,教训归判断不归执行
           EXISTS (SELECT 1 FROM trigger_ledger tl WHERE tl.source_decision_id = d.decision_id
                   AND tl.disarm_reason LIKE 'court_dispose%%') AS legs_court_disposed
{_UNREFLECTED_BODY}
    -- 最差优先(按方向折算失败程度 · 买入侧越负越差 · 卖出侧越正越差)
    -- ⚠️ DEC-173 批4 F2(ISSUE-M · 2026-08-08):排序基准从「只看 t5」升级为
    -- **两个周期取更差的那个**(买入侧 LEAST / 卖出侧 GREATEST)。
    -- 实证:600877 电科芯片 2026-06-24 conditional_buy(「等定增预案」thesis)
    -- t5_alpha **+8.07** 但 t20_alpha **−23.64** —— 只看 t5 时它按 −8.07 排,
    -- 在 717 条未反思失败里名列 **701/717**,永远排不到,于是这条教训一直没被写下来
    -- (08-06 再遇同一只票、同一套 thesis 时只能翻原始决策现查)。
    -- 换成 worst-of 后它排到 130/717。**「当时看着对、后来死掉」恰恰是最值钱的一类教训**,
    -- 而旧排序对这一类有系统性偏盲(t5 越好越排后面)。
    -- LEAST/GREATEST 在 PG 里忽略 NULL(全 NULL 才返 NULL)⇒ 单周期未熟不影响另一周期入队。
    -- ⚠️ DEC-213 §1.4:排序键也要看见回吐,否则「卖得对但卖得晚」进得来却永远排在队尾
    -- (= F2 那个病换身衣服:艾力斯的 GREATEST(t5,t20) 是负的,200 条 LIMIT 里它永远露不出头)。
    -- GREATEST 在 PG 里忽略 NULL(全 NULL 才返 NULL)⇒ 两个口径谁缺都不影响另一个。
    ORDER BY GREATEST(
                 (CASE WHEN {_SELL_SIDE_ROW}
                  THEN GREATEST({_A5}, {_A20})
                  ELSE -LEAST({_A5}, {_A20}) END),
                 (CASE WHEN {_SELL_SIDE_ROW} THEN {_GIVEBACK_SCALAR} END)
             ) DESC NULLS LAST
    LIMIT %(limit)s
"""

# 队列**真实总量**(LIMIT 之外)· DEC-173 批4 F2:治「静默截断被读成全部」。
# 现状实测:120 天窗口未反思失败 **717 条**,而 limit 上限只有 200 —— 调用方拿到 200 条
# 却没有任何字段告诉它「后面还有 517 条」。不报总量 = 队列长度不可度量 = 积压看不见。
# ⚠️ 与 SELECT 版共用 `_UNREFLECTED_BODY`(FROM+WHERE 只此一份 · 改判据不会两边走样)。
UNREFLECTED_FAILED_COUNT_SQL = f"SELECT count(*) AS n\n{_UNREFLECTED_BODY}"

UNREFLECTED_FAILED_CLUSTERS_SQL = f"""
    SELECT d.stock_code,
           max(s.name) AS stock_name,
           to_char(d.decision_date, 'IYYY-"W"IW') AS cluster_week,
           count(*) AS n_decisions,
           min(d.decision_date)::date AS first_date,
           max(d.decision_date)::date AS last_date,
           -- DEC-213 §1.4:损失口径与 SELECT 版排序同源(**一把尺子**)——
           -- 只算 alpha 会让「回吐型」簇的 loss_sum 恒为 0,于是它永远排在簇视图末尾。
           round(sum(GREATEST(
                     abs(COALESCE({_A20}, {_A5}, 0)),
                     COALESCE((CASE WHEN {_SELL_SIDE_ROW} THEN {_GIVEBACK_SCALAR} END), 0)
                 ))::numeric, 2) AS loss_sum,
           round(avg(COALESCE({_A20}, {_A5}))::numeric, 2) AS avg_alpha,
           (array_agg(d.decision_id ORDER BY
               abs(COALESCE({_A20}, {_A5}, 0)) DESC))[1] AS worst_decision_id
{_UNREFLECTED_BODY}
    GROUP BY d.stock_code, to_char(d.decision_date, 'IYYY-"W"IW')
    ORDER BY loss_sum DESC
    LIMIT %(limit)s
"""


RECURRENCE_N_KEY = "recurrence_n"
RECURRENCE_LOG_KEY = "recurrence_log"
RECURRENCE_LOG_MAX = 20
RECURRENCE_LESSON_HEAD = 120

ACTIVE_SAME_PAIR_SQL = """
    SELECT id, applicable_setup FROM reflections
     WHERE decision_id = %(decision_id)s AND failure_pattern = %(failure_pattern)s
       AND status = 'active'
     ORDER BY created_at ASC
     LIMIT 1
"""
#: 同一对 (decision_id, failure_pattern) 的「查 → 插 / 计数」串行化(事务级咨询锁 · commit / rollback 自动释放)
PAIR_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext(%(k)s))"
_RECURRENCE_UPDATE_SQL = """
    UPDATE reflections SET applicable_setup = %(setup)s WHERE id = %(id)s
"""

#: 分流探针:决策行 · 持仓来源 · 名下腿 fired 数 / 首次 fired · 之后有无卖出成交(两处口径)
EXECUTION_GAP_DIVERGENCE_SQL = f"""
    WITH d AS (
        SELECT d.decision_id, d.stock_code, COALESCE(d.account_id, 'main') AS account_id,
               d.action_type::text AS action_type,
               ({_SELL_SIDE_ROW} AND d.action_type::text <> 'short_sell') AS sell_side
          FROM decisions d
         WHERE d.decision_id = %(decision_id)s AND d.domain = 'stocks'
    ), plans AS (
        SELECT tp.plan_id FROM trade_plans tp, d WHERE tp.source_decision_id = d.decision_id
    ), legs AS (
        SELECT tl.trigger_id, tl.fired_at FROM trigger_ledger tl, d
         WHERE tl.fired_at IS NOT NULL
           AND COALESCE(tl.arm_side, '') <> 'buy'
           AND (tl.source_decision_id = d.decision_id
                OR tl.playbook_id IN (SELECT plan_id FROM plans))
    )
    SELECT d.decision_id::text AS decision_id, d.stock_code AS code, d.account_id,
           d.action_type, d.sell_side, o.origin,
           (SELECT count(*) FROM legs) AS fired_n,
           (SELECT min(fired_at) FROM legs) AS first_fired_at,
           EXISTS (SELECT 1 FROM playbook_outcomes po
                    WHERE po.outcome = 'executed'
                      AND (po.trigger_id IN (SELECT trigger_id FROM legs)
                           OR po.plan_id IN (SELECT plan_id FROM plans))) AS outcome_executed,
           EXISTS (SELECT 1 FROM decisions e
                    WHERE e.stock_code = d.stock_code
                      AND COALESCE(e.account_id, 'main') = d.account_id
                      AND e.actually_executed IS TRUE AND e.voided_at IS NULL
                      AND e.action_type::text IN ('sell', 'reduce_30', 'reduce_50')
                      AND e.decision_date >= (SELECT min(fired_at) FROM legs)) AS sell_fill_after_fire
      FROM d
      LEFT JOIN v_holding_origin o ON o.code = d.stock_code AND o.account_id = d.account_id
"""


# ---------- 共享 helpers ----------


def _to_str(v: Any) -> str | None:
    if v is None:
        return None
    return str(v)


def _to_iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, _dt.datetime | _dt.date):
        return v.isoformat()
    return str(v)


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _to_int(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _coerce_jsonb(v: Any) -> Any:
    """jsonb 列读出来可能是 str(需 parse)或已是 dict/list"""
    if v is None:
        return None
    if isinstance(v, str):
        try:
            return _json.loads(v)
        except (ValueError, TypeError):
            return v
    return v


def _row_to_reflection(row: dict) -> dict[str, Any]:
    """reflections 一行 → dict(ISO 序列化 datetime · jsonb parse)"""
    return {
        "id": _to_str(row.get("id")),
        "decision_id": _to_str(row.get("decision_id")),
        "failure_pattern": _to_str(row.get("failure_pattern")),
        "lesson_text": _to_str(row.get("lesson_text")),
        "applicable_setup": _coerce_jsonb(row.get("applicable_setup")),
        "confidence_1_10": _to_int(row.get("confidence_1_10")),
        "created_by": _to_str(row.get("created_by")),
        "created_at": _to_iso(row.get("created_at")),
        # 0118:身份随行返回 —— 消费侧要能一眼看出这是「真教训」还是「机器观察」
        "status": _to_str(row.get("status")) or "active",
        "status_note": _to_str(row.get("status_note")),
    }


# ---------- 写入 ----------


@transactional(operation="reflections_insert")
def insert_reflection(
    conn: psycopg.Connection[Any],
    *,
    failure_pattern: str,
    lesson_text: str,
    confidence_1_10: int,
    created_by: str,
    applicable_setup: dict[str, Any] | None = None,
    decision_id: str | None = None,
    status: str = "active",
) -> str:
    """写一条失败反思 · 返回新 reflection id(str)

    ⚠️ `status`(0118)· 'active'=真教训(默认 · 进决策路径)/ 'observation'=机器观察
    (踏空自动反思等模板条 · 不当教训端上桌)· 详见 query_reflections_by_setup docstring。

    ⚠️ DEC-110 C2:本 pool 版 0 生产 caller(record_reflection MCP 走 record_decision.py 直连版)·
    保留作 DEC-090 持久化层完整接口 + 单测守护 · SQL 走 REFLECTION_INSERT_SQL 单一真相。

    Python 层先校验(防御纵深 · DB CHECK 作 backstop · 给清晰错误):
    - failure_pattern ∈ 6 类 · created_by ∈ 2 类 · confidence_1_10 ∈ 1-10
    - lesson_text 字符数 >= 50(对齐 DB char_length · 中文 1 字符=1)
    校验失败抛 ValueError;DB 错误经 @transactional 包装 TransactionError(均不静默)。
    """
    if failure_pattern not in FAILURE_PATTERNS:
        raise ValueError(f"failure_pattern 必须 ∈ {FAILURE_PATTERNS} · got {failure_pattern!r}")
    if created_by not in CREATED_BY_VALUES:
        raise ValueError(f"created_by 必须 ∈ {CREATED_BY_VALUES} · got {created_by!r}")
    if status not in REFLECTION_STATUSES:
        raise ValueError(f"status 必须 ∈ {REFLECTION_STATUSES} · got {status!r}")
    if not isinstance(confidence_1_10, int) or isinstance(confidence_1_10, bool):
        raise ValueError(f"confidence_1_10 必须 int · got {type(confidence_1_10).__name__}")
    if not 1 <= confidence_1_10 <= 10:
        raise ValueError(f"confidence_1_10 必须 1-10 · got {confidence_1_10}")
    if not lesson_text or len(lesson_text) < LESSON_MIN_LEN:
        raise ValueError(
            f"lesson_text 必须 >= {LESSON_MIN_LEN} 字符(反偷懒)· got {len(lesson_text or '')}"
        )

    setup = applicable_setup if isinstance(applicable_setup, dict) else {}

    with conn.execute(
        REFLECTION_INSERT_SQL,
        {
            "decision_id": decision_id,
            "failure_pattern": failure_pattern,
            "lesson_text": lesson_text,
            "applicable_setup": Jsonb(setup),
            "confidence_1_10": confidence_1_10,
            "created_by": created_by,
            "status": status,
        },
    ) as cur:
        row = cur.fetchone()
    new_id = cast(dict, row).get("id") if row else None
    if new_id is None:
        raise RuntimeError("reflections INSERT 未返回 id")
    return str(new_id)


# ---------- 只读查询 ----------


def query_reflections_by_setup(
    *,
    code: str | None = None,
    stage: str | None = None,
    theme: str | None = None,
    domain: str | None = None,
    failure_pattern: str | None = None,
    limit: int = 10,
    include_observations: bool = False,
) -> list[dict[str, Any]]:
    """按 setup 查同类失败教训(决策前对照)

    匹配语义:applicable_setup JSONB @> {非 None 的 code/stage/theme/domain}(GIN 走索引)·
    全 None → @> '{}' 匹配全部(取最近高置信通用教训)。failure_pattern 是列 filter(可选)。
    排序 confidence_1_10 DESC, created_at DESC · limit clamp 1-50。
    红线 9:出错返 [] 不抛。

    ⚠️ DEC-173 收尾批 E(2026-08-09 · 0118)· **默认只出 `status='active'` 的真教训**:
    2026-08-09 逐条排查 234 条发现,187 条(80%)是「踏空自动反思」模板填空,而它们
    **固定写 confidence=7**,在 `confidence DESC` 排序里稳定压在人写的机制级教训前面 ——
    于是持仓法庭(daily_council 段1)、skill-04 决策最后一道门,每次读到的头几条
    大概率是「你当时该买的」。其中 **48 条已被 t20 证伪**(t5 涨判踏空、t20 反而跑输)。
    这不是噪声,是**朝买入侧的系统性偏置注入** —— 与哲学7 的反怯懦是两回事:
    反怯懦要的是「达标就别缩手」,不是「凡是涨过的都该买」。
    `include_observations=True` 才带上机器观察(踏空度量本身不动 · DEC-128 A10 钦定)。
    **`falsified` 永不返回** —— 已被数据推翻的东西没有以任何身份服役的理由。
    """
    limit = max(1, min(int(limit), 50))
    setup_filter: dict[str, Any] = {}
    for key, val in (("code", code), ("stage", stage), ("theme", theme), ("domain", domain)):
        if val is not None:
            setup_filter[key] = val

    where = ["applicable_setup @> %(setup)s"]
    params: dict[str, Any] = {"setup": Jsonb(setup_filter), "limit": limit}
    if failure_pattern is not None:
        where.append("failure_pattern = %(failure_pattern)s")
        params["failure_pattern"] = failure_pattern
    where.append(serviceable_status_sql(include_observations))

    sql = f"""
        SELECT id, decision_id, failure_pattern, lesson_text, applicable_setup,
               confidence_1_10, created_by, created_at, status, status_note
        FROM reflections
        WHERE {" AND ".join(where)}
        ORDER BY {REFLECTION_ORDER_SQL}
        LIMIT %(limit)s
    """
    try:
        with db_session() as conn, conn.execute(sql, params) as cur:
            return [_row_to_reflection(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"reflections.query_reflections_by_setup failed · {type(e).__name__}: {e}")
        return []


def serviceable_status_sql(include_observations: bool = False, alias: str = "") -> str:
    """「哪些教训还有服役资格」的 **单一真相**(读侧共用 · 批2 C-2 · 2026-08-09).

    ⚠️ DEC-173 收尾批 E 钦定(略)——
    `query_reflections` MCP 遵守了,而**证据包自己另写了一份 SQL、完全没有 status 字**
    (`evidence_pack.py:_SQL_REFLECTIONS`)。真跑 @2026-08-09 17:31:端上桌 133 行 / 86 只票,
    其中 **falsified 33 行** —— 已被 t20 推翻的「你当时该买的」照样上裁决庭的桌。
    同一条规矩两处定义、只有一处实现,正是本轮全批在治的病 ⇒ 判据收成这一份。
    """
    a = f"{alias}." if alias else ""
    return (
        f"{a}status IN ('active','observation')"
        if include_observations
        else f"{a}status = 'active'"
    )


REFLECTION_ORDER_SQL = "(status = 'active') DESC, created_at DESC"


def find_unreflected_failed_decisions(
    *,
    domain: str = "stocks",
    days_back: int = 120,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """失败决策识别(纯 SQL · 无 LLM · 红线 8 数据准备侧)

    ⚠️ DEC-122 批3-4(2026-06-10)· 失败判据主臂改 decisions.t_alpha(治 C2 盲区):
    旧版 JOIN recommendation_outcomes(全表 4 行 · t5/t20_return_pct 全 NULL 0 writer)→
    失败宇宙 = 4 行 = 覆盖 0.8% 决策 · **9-10 信心桶 t5 毁 alpha 的 69 个决策永不进反思
    队列**(高信心追高模式不可学习)。新主臂 = decisions 自身成熟 alpha:
        失败 = t5_alpha < -3 OR t20_alpha < 0(成熟行才有值 · 未熟 NULL 不命中 = 诚实)
    recommendation_outcomes 降为补充臂(LEFT JOIN · win=false 仍捞 · evening 专属口径保留)。
    失败宇宙从 4 行扩到全决策。

    ⚠️ DEC-213 §1.4(2026-09-03 · W4-B)· 卖出臂第二判据 **回吐**:
    DEC-123 卖侧 win 只判方向 ⇒「到过 135 卖在 110」是 win,旧卖出臂(卖飞)永远捞不到它。
    现加:同周期 `exit_quality_daily.giveback_pct >= GIVEBACK_FAILURE_PCT` 也算失败并入队,
    读数随行返 `exit_giveback_pct`(进队理由要看得见)。线的来历见该常量注释。

    🔴 **PLAN 7.5(2026-09-03)· 「reflection 可挂 exit_quality 数字」的裁定 = 不加列**。
    PLAN 那半句没说载体。三个选项里取零迁移的那个:
      (A) ✅ **队列侧已经把数字送到了写反思的人手上** —— `query_unreflected_failures`
          每行随身带 `exit_giveback_pct`,概念化时把它抄进 `lesson_text` 即可
          (spec 侧 weekly_review / eod_log 已写「触发词逐值映射」,同一段加一句);
      (B) ❌ 塞 `applicable_setup` JSONB —— 那个 dict 的语义是 `@>` setup filter,
          往里塞度量数字会污染它作为匹配键的用途;
      (C) ❌ 加真列 —— 为一个「抄一个数进正文」的需求发一次迁移,而 `exit_quality_daily`
          本来就是那个数的单一真相,加列等于给同一个数造第二份真相(铁律 33 同型)。

    排除已反思(NOT EXISTS reflections · 幂等 · re-run 安全)· 最差优先排序。
    供 part C decision_learning_task(LLM)读清单概念化(本函数不调 LLM)。
    红线 9:出错返 [] 不抛。
    """
    days_back = max(1, min(int(days_back), 365))
    limit = max(1, min(int(limit), 200))
    cutoff = _dt.datetime.now(_dt.UTC) - _dt.timedelta(days=days_back)

    # SQL = 模块级 UNREFLECTED_FAILED_SELECT_SQL 单一真相(2026-06-11 上移 · 判据注释见常量)
    try:
        with (
            db_session() as conn,
            conn.execute(
                UNREFLECTED_FAILED_SELECT_SQL,
                {"domain": domain, "cutoff": cutoff, "limit": limit},
            ) as cur,
        ):
            return [
                {
                    "decision_id": _to_str(cast(dict, r).get("decision_id")),
                    "stock_code": _to_str(cast(dict, r).get("stock_code")),
                    "stock_name": _to_str(cast(dict, r).get("stock_name")),
                    "decision_date": _to_iso(cast(dict, r).get("decision_date")),
                    "confidence": _to_int(cast(dict, r).get("confidence")),
                    "domain": _to_str(cast(dict, r).get("domain")),
                    "candidate_source": _to_str(cast(dict, r).get("candidate_source")),
                    "win": cast(dict, r).get("win"),
                    # DEC-122 批3-4 · 主臂 alpha(失败原因可见 · LLM 反思素材)
                    "t1_alpha": _to_float(cast(dict, r).get("t1_alpha")),
                    "t5_alpha": _to_float(cast(dict, r).get("t5_alpha")),
                    "t20_alpha": _to_float(cast(dict, r).get("t20_alpha")),
                    "t1_return_pct": _to_float(cast(dict, r).get("t1_return_pct")),
                    "t20_return_pct": _to_float(cast(dict, r).get("t20_return_pct")),
                    "outcome_date": _to_iso(cast(dict, r).get("outcome_date")),
                    # DEC-213 §1.4 · 卖出臂第二判据的读数(NULL = 对不上周期或没算出)
                    "exit_giveback_pct": _to_float(cast(dict, r).get("exit_giveback_pct")),
                    # `#1075` ②:腿被庭 court_dispose 撤过
                    "legs_court_disposed": bool(cast(dict, r).get("legs_court_disposed")),
                }
                for r in cur.fetchall()
            ]
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"reflections.find_unreflected_failed_decisions failed · {type(e).__name__}: {e}"
        )
        return []


# ---------- P3 · 幂等 + 分流(写口调 · 连接由调用方给 · 两种 row factory 都能用)----------


def lock_pair(conn: Any, decision_id: str, failure_pattern: str) -> None:
    """同一对 (decision_id, failure_pattern) 的写入串行化(事务级咨询锁 · 随 commit / rollback 释放)."""
    with conn.cursor() as cur:
        cur.execute(PAIR_LOCK_SQL, {"k": f"reflections:{decision_id}:{failure_pattern}"})


def find_active_same_pair(
    conn: Any, decision_id: str, failure_pattern: str
) -> dict[str, Any] | None:
    """(decision_id, failure_pattern) 已有的 **active** 反思(最早那条 · 无 ⇒ None)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            ACTIVE_SAME_PAIR_SQL, {"decision_id": decision_id, "failure_pattern": failure_pattern}
        )
        row = cur.fetchone()
    if not row:
        return None
    setup = _coerce_jsonb(row.get("applicable_setup"))
    return {"id": str(row["id"]), "applicable_setup": setup if isinstance(setup, dict) else {}}


def recurrence_setup(
    applicable_setup: dict[str, Any] | None,
    *,
    at: str,
    created_by: str,
    confidence_1_10: int,
    lesson_text: str,
) -> dict[str, Any]:
    """计数后的 `applicable_setup`(纯函数)· 原条算第 1 次 ⇒ 首次重报后 `recurrence_n = 2`;日志留最近 N 次."""
    setup = dict(applicable_setup or {})
    try:
        n_prev = int(setup.get(RECURRENCE_N_KEY) or 1)
    except (TypeError, ValueError):
        n_prev = 1
    n = n_prev + 1
    raw_log = setup.get(RECURRENCE_LOG_KEY)
    log = [e for e in raw_log if isinstance(e, dict)] if isinstance(raw_log, list) else []
    log.append(
        {
            "recurrence": n,
            "at": at,
            "created_by": created_by,
            "confidence_1_10": confidence_1_10,
            "lesson_head": str(lesson_text)[:RECURRENCE_LESSON_HEAD],
        }
    )
    setup[RECURRENCE_N_KEY] = n
    setup[RECURRENCE_LOG_KEY] = log[-RECURRENCE_LOG_MAX:]
    return setup


def bump_recurrence(conn: Any, reflection_id: str, setup: dict[str, Any]) -> None:
    """把 `recurrence_setup` 算好的 dict 写回原条(调用方持 `lock_pair` 锁 · 不 commit)."""
    with conn.cursor() as cur:
        cur.execute(_RECURRENCE_UPDATE_SQL, {"setup": Jsonb(setup), "id": reflection_id})


def probe_execution_gap_divergence(conn: Any, decision_id: str) -> dict[str, Any] | None:
    """分流探针(只读)· 决策不存在 / 非 stocks ⇒ None · 返 `EXECUTION_GAP_DIVERGENCE_SQL` 一行."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(EXECUTION_GAP_DIVERGENCE_SQL, {"decision_id": decision_id})
        row = cur.fetchone()
    return dict(row) if row else None


def is_human_machine_divergence(probe: dict[str, Any] | None) -> bool:
    """P3 分流判据(纯函数):卖出侧 ∧ origin='owner' ∧ 名下腿 fired ≥1 ∧ 之后两处都无卖出成交."""
    if not probe:
        return False
    return (
        bool(probe.get("sell_side"))
        and str(probe.get("origin") or "") == "owner"
        and int(probe.get("fired_n") or 0) > 0
        and not probe.get("outcome_executed")
        and not probe.get("sell_fill_after_fire")
    )


__all__ = [
    "ACTIVE_SAME_PAIR_SQL",
    "CREATED_BY_VALUES",
    "EXECUTION_GAP_DIVERGENCE_SQL",
    "FAILURE_PATTERNS",
    "GIVEBACK_FAILURE_PCT",
    "GIVEBACK_MATCH_WINDOW_DAYS",
    "LESSON_MIN_LEN",
    "RECURRENCE_LOG_KEY",
    "RECURRENCE_N_KEY",
    "REFLECTION_INSERT_SQL",
    "UNREFLECTED_FAILED_SELECT_SQL",
    "bump_recurrence",
    "find_active_same_pair",
    "find_unreflected_failed_decisions",
    "insert_reflection",
    "is_human_machine_divergence",
    "lock_pair",
    "probe_execution_gap_divergence",
    "query_reflections_by_setup",
    "recurrence_setup",
]
