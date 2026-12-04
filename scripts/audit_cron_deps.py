#!/usr/bin/env python
"""同时段 cron 隐含依赖扫描(只读 · 2026-10-16 · 审计件 `docs/audits/AUDIT-2026-10-16-same-minute-cron-deps.md`)

找「上游 cron 写某表、下游 cron 读同一张表、下游在上游开跑后 0~180 秒内触发」的候选对,扣掉
`src/scheduler/job_dependencies.py` 已声明的依赖与本文件 `REVIEWED` 里逐对读过代码判良性的,剩下的 = **未审候选**。

读写识别沿用地图生成器(`scripts/gen_system_map.py` 的 `scan_sql` · 函数索引)+ 两跳调用 + `upsert(conn, "表", …)` 通用写法;
`intraday_analysis` 是按 task_id 分租的表 ⇒ 只在写方与读方点到同一个 task_id 时才配对(10:00 rt1000 那对就是这么抓到的)。

    uv run python scripts/audit_cron_deps.py            # 列未审候选(有 ⇒ exit 1)
    uv run python scripts/audit_cron_deps.py --all      # 连已声明 / 已审的一起列
    uv run python scripts/audit_cron_deps.py --selftest # 反向自测(造一对同秒读写 ⇒ 必须抓到)

⚠️ 判据无法区分的情况(如实):读写识别是静态文本 —— 动态拼表名 / 三跳以上的调用会漏;共享状态表(触发器台账 / 持仓 /
预案)上周期性 job 的并发读写不算「吃同一轮产出」,本工具把它们当候选列出、靠 `REVIEWED` 逐对判。
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: 配对窗:下游在上游开跑后多少秒内触发算候选(上游实测秒级居多 · 读数表最慢 94 s · 竞价扳机最慢 52 s)
WINDOW_S = 180
#: 样本日:交易日(周四)· 段前最后交易日(周五)· 复市前一天(周日)
SAMPLE_DAYS = (date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 18))
#: 按 task_id 分租的表:只在两边点到同一个 task_id 时配对
TENANT_TABLES = frozenset({"intraday_analysis"})
_UPSERT_RE = re.compile(r"""\(\s*(?:conn|cur|c|_conn)\s*,\s*["']([a-z_][a-z0-9_]*)["']""")
_TASK_RE = re.compile(r"""(?:task_id\s*(?:=|==|:)\s*|TASK_ID\s*=\s*)["']([a-z0-9_]+)["']""")

#: 逐对读过代码判良性的候选(writer, reader)→ 理由 · 2026-10-16 首扫逐对核
REVIEWED: dict[tuple[str, str], str] = {
    # ── 2026-11-27 · 派工单 R2 · 主会话新加的开盘前刷简称(refresh_stock_names_preopen 09:05)与三个同刻盘中作业 · 逐对读代码 ──
    (
        "refresh_stock_names_preopen",
        "intraday_readings_job",
    ): "读数作业 09:05 那一班在窗口外不干活(in_window · 09:31 起)⇒ 第一拍读 stocks.name 时已刷过"
    "(真依赖登在 job_dependencies:refresh_stock_names_preopen → intraday_readings_open)",
    (
        "refresh_stock_names_preopen",
        "minute_watch",
    ): "分钟盯盘 09:31 起才干活(in_run_window)· 09:05 那一拍 skipped ⇒ 读到的名已刷过",
    (
        "refresh_stock_names_preopen",
        "tactic_events",
    ): "战术事件 09:07 那一班在窗口外不干活(in_run_window)⇒ 读到的名已刷过",
    # ── 2026-11-27 · 派工单 R2 · 包 D:登记条件每分钟 :40 秒盯 ← 读数作业每 5 分钟一拍(轮询读方 · 不是同一轮依赖)──
    (
        "intraday_readings_job",
        "desk_conditions_watch",
    ): "登记条件读 line_tick_5min / line_member_tick 已提交的最新一拍 · "
    "按条件上次判过的那一拍往后判 ⇒ 晚一拍不丢、不重发(包 D 登记原文)",
    # ── 2026-11-27 · 包 B2 两个新盘中作业(line_pulse_tick 每 15 秒 · desk_wake_points 每分钟 :02)逐对读代码(登记原文 jobs.md ②)──
    (
        "line_pulse_tick",
        "intraday_readings_job",
    ): "读数作业不读线脉搏的事件行(方向反过来:线脉搏读读数作业的线表);"
    "同表 intraday_analysis 不同 task_id",
    ("line_pulse_tick", "intraday_readings_open"): "同上 · 开盘两轮读数不读线事件行",
    (
        "line_pulse",
        "line_pulse_tick",
    ): "两个作业落同一类事件行 · 落事件那一段同一把事务级咨询锁(EMIT_LOCK_KEY)里先读已落的去重键"
    "再插 ⇒ 同一秒也不重复发;line_pulse 的核未解释 / 摘要行 line_pulse_tick 不读",
    ("line_pulse_tick", "line_pulse"): "同上(反方向)· line_pulse 补发时读到落库即发已落的键就跳过",
    (
        "line_pulse_close_am",
        "line_pulse_tick",
    ): "收盘补核只写放过账与注意力预算行(task_id='attention_budget')· 落库即发不读",
    (
        "line_pulse_tick",
        "line_pulse_close_am",
    ): "收盘补核读必答事件行 · 11:35 时落库即发已过窗(11:34 止)· 11:30 那一拍的事件"
    "约 11:31 已落 ⇒ 补核读到的是落完的",
    (
        "line_pulse_tick",
        "line_pulse_close_pm",
    ): "落库即发 14:59 止 · 收盘补核 15:02 · 间隔 135 秒 · 14:55 那一拍的事件约 14:56:30 已落",
    ("line_pulse_tick", "panic_grid_intraday"): "恐慌格事实读宽基脉搏摘要与期权链 · 不读线事件行",
    ("panic_grid_intraday", "line_pulse_tick"): "落库即发不读恐慌格事实行",
    (
        "sync_holdings_current_price",
        "line_pulse_tick",
    ): "落库即发读成员表的持仓行(surface_reason='holding')· 不读 holdings.current_price",
    (
        "sync_holdings_current_price",
        "desk_wake_points",
    ): "定点叫醒读 holdings 两处:必答台账的作答核(按码与指令)· 恐慌仓到期"
    "(`desk_jobs.panic_positions_open` 只读 code / name / quantity_shares / cycle_opened_at / closed_at)· 都不读 current_price",
    (
        "desk_auto_fill",
        "desk_wake_points",
    ): "定点叫醒读 desk_directives 两处:注意力读数里「答了没」(按 created_at)· 恐慌仓到期认这一轮"
    "最早那笔恐慌买入的成交日(fill_status='filled')—— 当天刚成交的恐慌买入 td_held=0 ⇒ 不到期 · 同一分钟没读到的成交不改任何叫醒;"
    "09:00 那一分钟定点叫醒不干活(09:25 起)",
    (
        "tactic_events",
        "desk_wake_points",
    ): "定时一页读只进一页的事件行(截至这一刻已提交的)· 同一分钟没吃到的那几条进下一页(一页覆盖上一页以来)",
    (
        "auction_panorama",
        "desk_wake_points",
    ): "定点叫醒不读竞价全景 · 竞价全景 09:25:40 · 定点叫醒最早一页 10:00",
    # ── 2026-11-12 · 直接成交期新作业(DEC-332 / 334)带来的三对同刻候选 · 18:14 `system_map_nightly` 首次报 · 逐对读代码 ──
    (
        "sync_holdings_current_price",
        "desk_arrival_timeouts",
    ): "写方只改 holdings.current_price;读方(到价超时 / 代卖)读的是持股数与是否在仓(arrival_router._SQL_HELD_SHARES),"
    "价走实时口不读这一列;读方每 15 秒一拍,09:00 当日还没有到价行(最早 09:26)",
    (
        "desk_auto_fill",
        "account_equity_late_refresh",
    ): "09:05 在开盘前(session_phase=pre),挂单扫这一拍判不了任何成交;权益补算读的是收盘后补录的成交,"
    "且每 30 分钟一拍、漏读一拍下一拍补上",
    (
        "desk_arrival_timeouts",
        "close_page",
    ): "卖出侧到价的裁定截止最晚 14:59:30,收盘后才捡起的行在 15:00 后头几拍就标完「已收盘未成交」;"
    "15:10 收盘一页读的代卖 / 再交计数那时已定,同一秒真有改动也只影响卡面一个计数(当晚庭读库不读卡)",
    # ── 2026-10-18 · 旧设计残留审计 B-1 / A-1 / D-10 改时刻后逐对读代码 ──
    (
        "sentinel_precheck",
        "sentinel_precheck_incremental",
    ): "全量预核实测 18~22 s(10-14 ~ 10-16)< 间隔 180 s;增量缺全量包才补跑一次",
    (
        "direction_phase_leg_guard",
        "sentinel_precheck_incremental",
    ): "增量预核 07:00~08:55 每 5 分钟数据驱动 · 同分钟没吃到的撤防 / 降档下一轮(07:05)就吃到",
    (
        "sentinel_precheck_incremental",
        "direction_phase_leg_guard",
    ): "断板降腿只读台账腿状态与主线表 · 不读增量预核行",
    (
        "opportunity_audit",
        "tushare_pledge_holder",
    ): "两者都只读 market_mainline_daily(写方 16:20 / 20:02)· 17:35 无人写",
    (
        "evidence_pack_pre_mr_rebuild",
        "evidence_pack_refresh",
    ): "23:35 研判场未开工 ⇒ refresh 读不到研判场终稿首行完成标记 · 只返 waiting · 不渲染不写 shortlist",
    (
        "auction_trigger",
        "trigger_scan_auction",
    ): "分工不同腿型(竞价腿 vs 盘中到价腿)· 扳机最慢 52.5 s 仍早于 09:27",
    ("auction_trigger", "intraday_fact_card"): "事实卡每轮读状态 · 不吃扳机同一轮产出",
    (
        "desk_arrival_timeouts",
        "unexecuted_exec_reminder",
    ): "到价超时每 15 s 一轮的状态机 · 读方最多晚 15 s",
    ("desk_arrival_timeouts", "close_trigger"): "同上(15 s 状态机)",
    ("desk_arrival_timeouts", "plan_eod_sweep"): "同上(15 s 状态机)",
    # ── 2026-11-02 · 14:35 提醒卡并入执行官尾盘回答后新读 desk_pass_ledger ──
    (
        "line_pulse",
        "unexecuted_exec_reminder",
    ): (
        "提醒卡只读执行官写的 kind='explained' ∧ event_ref LIKE 'tail#%';线脉搏只写 kind='unexplained'"
        "(尾盘必答核查 ≥14:45 写 tail# 行 · 主攻线放过账任何时刻写 pulse# 行),结构上读不到它写的行"
    ),
    # ── 2026-10-19 · DEC-295 后到价超时新读 trade_plans.playbook(entry_deviation)带出的反向三对 ──
    (
        "auction_trigger",
        "desk_arrival_timeouts",
    ): "到价超时只读 trade_plans.playbook 的买区(DEC-295)· playbook 只由夜里 battle_plan 写,上游只改状态列;且只处理交执行官 ≥90 s 的旧到价行",
    ("close_trigger", "desk_arrival_timeouts"): "同上(读 playbook 不读状态列)",
    (
        "plan_eod_sweep",
        "desk_arrival_timeouts",
    ): "15:25 在到价超时扫描窗(09:15~15:10)外 ⇒ 那一班只返 outside_window",
    ("direction_health", "ops_digest"): "日报不读方向体检产出(两者只是都碰触发器台账)",
    # ── 2026-10-20 · 夜核 10-19 / 10-20 两晚 soft fail 的三对(监控会话逐对读后判良性)──
    (
        "direction_phase_leg_guard",
        "desk_arrival_timeouts",
    ): "09:00 在到价超时扫描窗(09:15~15:10)外 ⇒ 那一班只返 outside_window · 降腿写的台账要到 09:15 起才被读",
    (
        "minute_watch",
        "intraday_readiness",
    ): "分钟盯盘每分钟写一轮读数 · 就绪包读最近一轮 · 周期读写最多晚一分钟(就绪包本来就是 09:55 快照)",
    ("minute_watch", "endgame_readiness"): "同上(13:55 快照)",
    (
        "sync_holdings_current_price",
        "account_equity_eod",
    ): "15:45 已收盘 · 现价就是收盘价,同步先后不改数",
    ("sync_holdings_current_price", "ops_desk_readiness"): "09:15 未开盘 · 现价就是昨收",
    (
        "sync_holdings_current_price",
        "intraday_readings_job",
    ): "每 15 分钟现价同步 vs 读数表自己取实时价 · 不吃同步产出",
    ("sync_holdings_current_price", "minute_watch"): "同上(各自取实时价)",
    ("sync_holdings_current_price", "trigger_scan"): "扫描取实时价核到价 · 不吃同步产出",
    ("sync_holdings_current_price", "trigger_scan_exec_1min"): "同上",
    (
        "valuation_local",
        "missed_opportunity_watch",
    ): "漏机会巡检只用收盘价与 tn_returns · 不读估值复算的 PE / PB 列",
    (
        "payoff_ledger",
        "evidence_pack_refresh",
    ): "证据包重建只在研判场收工后(夜里)才动 · 16:05 那班空转",
    ("direction_snapshot", "evidence_pack_refresh"): "同上(夜里才重建)",
    (
        "research_layer_fill",
        "research_call_ledger",
    ): "预判账只读方向图 key_stocks 取篮子 · 重扫不重收 · 20:06 那班读到 20:03 前后都对,下一班再补",
    (
        "market_mainline_daily",
        "evidence_pack_refresh",
    ): "证据包重建只在当晚研判场 MR_STATUS DONE 后动(00:01 后)· 16:20 那班庭日研判场还没开 ⇒ 空转(10-26 实测 2 ms)",
    (
        "opportunity_audit",
        "evidence_pack_refresh",
    ): "同上:17:35 那班空转;opportunity_audit 只读主线页、不写它",
    (
        "tushare_backup_reconcile_late",
        "evidence_pack_retry",
    ): "建包补跑只在 20:08 未就绪时动;开庭夜研判场后重建会带上 20:20 补的行",
    ("evidence_pack_retry", "night_readiness"): "就绪轮询每 5 分钟 · 下一轮读到",
    ("stock_game_state_recompute", "night_readiness"): "同上(5 分钟轮询)",
    ("evidence_pack_build", "evidence_pack_build_offday"): "交易日 / 非交易日互斥 · 同一天只跑一个",
    ("evidence_pack_build_offday", "evidence_pack_build"): "同上",
    ("exright_shift", "regime_check"): "环境检查只算全 A 涨跌比例 · 不读触发器台账",
    (
        "evening_backfill",
        "regime_context_rebuild_evening",
    ): "已改:晚间班 19:47(job_dependencies 间隔型登记)",
    (
        "direction_phase_leg_guard",
        "ignition_watch_materialize",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    (
        "direction_phase_leg_guard",
        "morning_backfill",
    ): "晨班补跑不读触发器台账(静态识别经公共 helper 误连)",
    (
        "ignition_watch_materialize",
        "direction_phase_leg_guard",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    ("ignition_watch_materialize", "evidence_pack_refresh"): "证据包重建只在研判场收工后(夜里)才动",
    ("ignition_watch_materialize", "morning_backfill"): "晨班补跑不读触发器台账(静态识别误连)",
    (
        "direction_phase_leg_guard",
        "board_status_refresh",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    ("direction_phase_leg_guard", "fetch_limit_up_15min"): "涨停池不读触发器台账(静态识别误连)",
    (
        "direction_phase_leg_guard",
        "intraday_readings_job",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    (
        "direction_phase_leg_guard",
        "trigger_scan",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    (
        "direction_phase_leg_guard",
        "trigger_scan_exec_1min",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    (
        "direction_phase_leg_guard",
        "ops_desk_readiness",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    (
        "direction_phase_leg_guard",
        "intraday_fact_card",
    ): "共享状态表(触发器台账)· 方向段位守卫每 15 分钟改腿状态 vs 周期读方 · 不吃同一轮产出 · 下一轮读到",
    (
        "intraday_readings_job",
        "sentiment_phase_rt_1000",
    ): "读数表不写涨停池那一路 task_id(两边都只是读 fetch_limit_up_15min)· rt 等涨停池已声明",
    ("intraday_readings_job", "sentiment_phase_rt_1330"): "同上",
    (
        "line_pulse",
        "structure_price_live",
    ): "结构价读每分钟盘口那一路,不读线脉搏行(task_id 静态误配)",
    ("consensus_snapshot_daily", "regime_context_build"): "两者只碰股票名录(stocks)· 不吃对方产出",
    (
        "fetch_research_reports_eod",
        "tushare_supplement_late_retry",
    ): "静态识别经公共 helper 误连(reflections)· 两者互不读对方产出",
    ("tushare_supplement_late_retry", "fetch_research_reports_eod"): "同上",
    ("sync_holdings_current_price", "intraday_fact_card"): "事实卡自己取实时价 · 不吃现价同步产出",
    ("sync_holdings_current_price", "tactic_events"): "战术事件读 5 分钟读数表 · 不吃现价同步产出",
    ("sync_holdings_current_price", "close_trigger"): "尾盘扳机取实时价 · 不吃现价同步产出",
    (
        "intraday_fact_card",
        "intraday_readiness",
    ): "事实卡每 5 分钟写事件收件箱 · 就绪包读最近事件 · 周期读写不吃同一轮",
    ("intraday_fact_card", "endgame_readiness"): "同上",
    ("close_trigger", "board_status_refresh"): "共享状态表(预案 / 触发器台账)· 周期读方下一轮读到",
    ("close_trigger", "intraday_readings_job"): "同上",
    ("close_trigger", "trigger_scan"): "同上",
    ("stock_game_state", "night_readiness"): "就绪轮询每 5 分钟 · 下一轮读到",
    ("sector_state_job", "night_readiness"): "同上(5 分钟轮询)",
    ("evidence_pack_build", "night_readiness"): "同上(5 分钟轮询)",
    ("evidence_pack_build_offday", "night_readiness"): "同上(5 分钟轮询)",
    ("kill_precheck", "night_readiness"): "同上(5 分钟轮询)",
    # ── 2026-11-11 · 就绪守卫窗放开到 0-17 点(#1094)后白天同分钟的四对 · 逐对读代码 ──
    #    白天那几班 `court_day()` 18:00 前 = 昨晚庭日 ⇒ 核的是昨晚那份就绪文件,读的行情类表按昨晚的数据日
    (
        "sentinel_precheck",
        "night_readiness",
    ): (
        "两边碰的行不相交:预核包写 `mechanical_precheck_daily(scope='sentinel_am')`,就绪守卫只读 scope='kill_evening'"
        "(且只是信息项、不进 blocking)· 07:00 那班吃不吃到 06:57 的产出都不改就绪结论"
    ),
    (
        "sentinel_precheck_incremental",
        "night_readiness",
    ): "同上(增量预核同样只追加 scope='sentinel_am' 行)",
    (
        "fill_flow_dc_catchup",
        "night_readiness",
    ): (
        "补漏 08:40 只在近一交易日板块原本无行时重算那天雷达(`run_sector_state` 按板块类型逐类单事务 upsert · 只增不删 ⇒ 行数不降);"
        "就绪守卫只看 sector_state_daily 有没有行 / 是不是全 partial,不搬数据 —— 同分钟读到旧版 = 多带或少带一条 radar_partial 警告,"
        "带警告的 ready 与 blocked 每 5 分钟复核重写(08:45 就读到新版);夜链读方直接读 sector_state_daily、不从就绪文件取数 ⇒ 旧警告不带出旧数据"
    ),
    (
        "opportunity_audit",
        "night_readiness",
    ): (
        "静态识别经 `gap_selfheal.GAP_MIN_ROWS` 常量导入误连:opportunity_audit 只写 opportunity_audit_daily 与 intraday_analysis,"
        "不写 redflag_daily / sector_state_daily(写方 20:04~20:10)· 17:35 两表无人写"
    ),
    (
        "market_fuse_verified",
        "evidence_pack_build_offday",
    ): "非交易日建包时熔断复核(交易日限)不跑 · 互斥",
    # ── 2026-10-25 · DEC-303 开盘轮 / 线脉搏尾盘必答 + 解析器修复后现出的两对(逐对读代码 · 耗时取 10-2x 日志)──
    (
        "direction_phase_leg_guard",
        "intraday_readings_open",
    ): "09:30 腿守卫实测 50~75 ms < 60 s;开盘轮读台账只为列在途腿的票(`_SQL_ARMED`)· 没吃到的撤防下一拍(09:33)吃到",
    (
        "fetch_limit_up_15min",
        "intraday_readings_open",
    ): "09:30 涨停池实测约 1 s < 60 s;开盘轮 `_SQL_LIMIT_LAYER` 取当天最新一行 = 就是这一班",
    (
        "intraday_readings_job",
        "intraday_readings_open",
    ): "常规轮 09:30 在时段窗外(`WINDOWS` 从 09:31 起 ⇒ 一行退)· 结构上没有产出可吃",
    (
        "intraday_readings_open",
        "intraday_readings_job",
    ): "设计内:开盘轮写同一 task_id,09:35 常规轮把它当前几拍(跌停峰值 / ①b ①c 历史)· 副作用 = 9:35 那拍「连续两拍在线下」的前一拍是 09:33(隔 2 分钟)· 快闸 9:35 前不锁存 ⇒ 只影响冰点放行一拍(报告 INTRADAY-REPORT-2026-10-26 ③)",
    (
        "sync_holdings_current_price",
        "intraday_readings_open",
    ): "09:30 持仓价实测 0.4~0.6 s < 60 s;开盘轮只从 holdings 取码与股数,价格自己取实时",
    (
        "desk_arrival_timeouts",
        "line_pulse",
    ): "线脉搏读 desk_arrival_pending 只在尾盘必答核查(≥ TAIL_CHECK_FROM 14:45)且只认执行官写的 verdict='abandon';到价超时作业只改 status 不写 verdict",
    (
        "auction_trigger",
        "line_pulse",
    ): "线脉搏读 trade_plans / trigger_ledger 只在尾盘必答核查(≥14:45)· 09:28:30 那班结构上不读",
    (
        "close_trigger",
        "line_pulse",
    ): "14:48:30 尾盘必答读预案已关 / 今天只放弃标记 · 收盘扳机 14:48 实测 6.5~8 s < 30 s;漏的下一班 14:53:30 照核 · 只写放过账、不触发动作",
    (
        "auction_trigger",
        "trigger_scan_exec_1min",
    ): "1 分钟扫描 09:26 不在连续竞价(`_is_continuous_trading`)⇒ 一行退(实测 0.3~2 ms)· 竞价腿归 09:26 扳机 / 09:27 竞价扫描",
    (
        "close_trigger",
        "trigger_scan_exec_1min",
    ): "两边取腿互斥:扫描跳 t+1_tail、收盘口径腿 `stop_basis_gate` 拦现价触发;收盘扳机只取 t+1_tail 与收盘口径 executable 卖出腿 · 唯一交叉(收盘口径腿盘中破灾难闸)由 `mark_fired` 的 `WHERE status='armed'` 保证只一边成功",
    # ── 2026-11-08 · DEC-329 盘前大单补跑 / DEC-328 ③ 确认门等到时点 两批新边(11-08 18:05 system_map_nightly 软失败点名 · 监控会话逐对读代码)──
    (
        "direction_phase_leg_guard",
        "fetch_large_orders_preopen",
    ): (
        "补跑的取数面 `print_universe` 现算(持仓 ∪ 活腿 ∪ 作战计划)· 同秒没吃到降腿 / 撤腿 ⇒ 最多多补一只或漏一只;"
        "09:05 `fetch_large_orders_preopen_retry` 重算取数面、只补仍缺的 ⇒ 漏的那只照样补上"
    ),
    (
        "sentinel_precheck_incremental",
        "fetch_large_orders_preopen",
    ): "同上(增量预核只改腿状态 · 补跑 09:05 重算取数面兜住)",
    # ── 2026-11-11 · DEC-332 挂单扫 `desk_auto_fill`(每分钟 :00 · 09:25~15:15 窗外不连库)写 desk_directives 成交四列 ──
    #    共同前提:一张指令的成交四列 + `decisions.actually_executed` + 持仓 / 现金在**同一个事务**里落(`fill_row` →
    #    `execution_book.book_execution` → `mark_directive_filled` · 每张各自提交)⇒ 读方不会读到半张成交;只可能读到「这一拍之前」的状态
    (
        "desk_auto_fill",
        "minute_watch",
    ): (
        "分钟盯盘只读在途买入指令(`actually_executed=false`)判「价到了单没成交」唤醒(一单一天一次)· 同秒读到挂单扫还没提交的那张"
        " ⇒ 最多多一次唤醒,同一张随即在事件流报 DIRECTIVE_FILLED;盯盘不按它写任何状态(另读 user_response 否决码 · 挂单扫不写这列)"
    ),
    (
        "desk_auto_fill",
        "tactic_events",
    ): "战法事件只读 `user_response='vetoed'` 的买入码(C2 再叫醒排除)· 挂单扫只写成交四列,不写 user_response ⇒ 列不相交",
    (
        "desk_auto_fill",
        "line_pulse",
    ): (
        "线脉搏只读指令的发出事实(code / action / created_at / 未作废)判「答了没有」;挂单扫不新增、不作废指令"
        "(撤回走 desk_act)· 只改成交四列 ⇒ 同分钟读到哪一边答案都一样"
    ),
    (
        "desk_auto_fill",
        "unexecuted_exec_reminder",
    ): (
        "不良性已改:14:35 当日挂单未成交汇总改到 14:35:30(`second=30`)· 读 :00 那一拍落定后的状态;"
        "挂单扫一拍 = 一次批量取价 + 在途几张逐张记账(秒级)· 下一拍 14:36:00 才再写"
    ),
    (
        "desk_auto_fill",
        "close_trigger",
    ): (
        "不良性已改:卡三「正T 当日必平」(`ZHENG_T_OPEN_SQL`)改为同时认指令自身成交(P5a 评审 · 与 #1158 同病)⇒ 读的正是挂单扫写的成交;"
        "close_trigger 错开到 14:48:15(`second=15`)· 挂单扫 :00 那一拍(一次批量取价 + 在途几张逐张记账 · 秒级)先落、卡三后读;"
        "15 秒而非 30 秒是给 14:50:00 硬 deadline 留余量"
    ),
    (
        "desk_auto_fill",
        "plan_eod_sweep",
    ): "15:25 挂单扫在窗外(`in_run_window` 09:25~15:15 · 窗外不连库 · `run_fill_tick` 15:15 后也空转)⇒ 同分钟不写",
    # ── 2026-11-12 · 这四对是线脉搏新加的涨停池快照新鲜度核 `_limit_snap_gap`(读 task_id='intraday_limit_watch'
    #    的 max(created_at))让静态扫描给 line_pulse 记上了 `intraday_limit_watch` 这个租户字面量 —— 两边都只**读**那个租户、
    #    谁也不写它,配对是租户字面量交集带出来的;逐对读代码(下)。
    #    (当时「线确认再叫」两路叫醒 —— 线脉搏再叫与盯盘的本线开盘确认〔DEC-338 已退役〕—— 随夜里买单一并退场,下面只留两边都还在的读口说明)
    (
        "minute_watch",
        "line_pulse",
    ): (
        "线脉搏读分钟盯盘最近一行摘要的 `per_code` 涨幅(`_minute`)只给线内成员排序 / 昨夜龙头此刻状态 / 摘要前排用;"
        "线脉搏叫不叫只看涨停池快照的封板家数 ⇒ 读到这一分钟还是上一分钟的涨幅只差排序,不改叫不叫"
    ),
    (
        "line_pulse",
        "minute_watch",
    ): (
        "分钟盯盘读线脉搏的摘要行 `lines`(前排)与确认行 `expand_codes`(`watch_surface.load_surface`)只决定这一分钟取哪些票的行情;"
        "没读到 09:03:30 那拍 ⇒ 新扩进的成员晚一分钟进盯盘面(下一拍并集补上)⇒ 只差一分钟的取数时点,不改叫不叫"
    ),
    (
        "line_pulse",
        "intraday_readiness",
    ): (
        "09:55 盘中就绪包只读 `task_id` ∈ fetch_anomaly_5min / intraday_limit_watch / fetch_limit_up_15min 的行,不读线脉搏写的行;"
        "线脉搏只读 intraday_limit_watch(不写)⇒ 同表不同租户,先后无影响"
    ),
    (
        "line_pulse",
        "endgame_readiness",
    ): "同上(13:55 尾盘就绪包同一组读口 · 不读线脉搏写的行)",
    # ── 2026-12-03 · 台账 M103 / #1322 · 路 E E-14:系统地图作业每晚软失败的 23 对逐对读代码(全部良性 · 没有要改时刻的真依赖)──
    #    时长读数 = `job_run_receipts` 近 10 天(现查 @2026-12-03):auction_trigger p50 137 s / p95 380 s · intraday_readings_job
    #    p95 134 s(最长 580 s)· minute_watch p95 2.9 s(最长 189 s)· line_pulse p95 2.3 s · desk_auto_fill p95 < 1 s · close_trigger 最长 11 s
    (
        "held_protection_roll_am",
        "sentinel_precheck_incremental",
    ): "增量预核只认新票(`holdings` 与 `trade_plans` 的 code 集合 · readiness_sentinel_job 376 / 380 行);"
    "保护腿顺延 / 补挂只改已有持仓那几条腿的到期日与止损腿,不出新票;且 08:55 还有一轮",
    (
        "sentinel_precheck_incremental",
        "held_protection_roll_am",
    ): "增量预核追加新票时重跑的是 kill 腿 / 方向图观察腿物化;保护腿顺延与补挂只认持有期结构 / 灾难止损两类腿"
    "(`trigger_ledger.roll_held_protection_catchup` · `holding_stops.ensure_two_stops`)⇒ 两边改的是不同腿型",
    (
        "desk_auto_fill",
        "desk_arrival_timeouts",
    ): "09:00 两边都在窗外(挂单扫 09:25~15:15 · 到价超时 09:15~15:10);窗内两边都是轮询(1 分钟 / 15 秒),"
    "到价超时读的是已提交的在途卖单(`_SQL_INFLIGHT_SELLS` · resting 才算在途)—— 同一秒记成交前算在途 ⇒ 让路,记成交后不在途 ⇒ 下一拍按持股再核",
    (
        "minute_watch",
        "structure_price_live",
    ): "结构价 :40 秒读分钟盯盘**最新一拍**(structure_price_job 196 行)· 分钟盯盘 p95 2.9 s ⇒ 当分钟那拍早已落;"
    "偶发长拍(最长 189 s)时读到的是上一分钟那拍,下一个 5 分钟再刷",
    (
        "sync_holdings_current_price",
        "desk_auto_fill",
    ): "写方只改 holdings.current_price;挂单扫读 holdings 的 name / quantity_shares(desk_auto_fill 109 行 · desk_fill 490 行),"
    "价走实时口;09:00 那一拍挂单扫在窗外(09:25 起)",
    (
        "sync_holdings_current_price",
        "sentinel_card_guard",
    ): "哨兵卡兜底只用 holdings 判「这只还在仓」(closed_at IS NULL · council_watchdog 153 行)· 不读 current_price;09:00 未开盘",
    (
        "tactic_events",
        "account_equity_late_refresh",
    ): "静态配对的误配:权益补算(desk_jobs 1085~1100 行)只读 decisions / desk_directives / capital_flows,"
    "不读 intraday_analysis 的 tactic_events 行(同模块的定点叫醒才读事件行)",
    (
        "tactic_events",
        "desk_arrival_timeouts",
    ): "09:02 到价超时在窗外(09:15 起);窗内它只读到价待判表与指令账(arrival_router.push_timeouts),"
    "不读战术事件行(同模块别的作业读 · 静态配对误配)",
    (
        "line_pulse",
        "intraday_readings_job",
    ): "读数作业不读线脉搏写的事件行(方向反过来:线脉搏读读数作业的线表)· 同表 intraday_analysis 不同 task_id;"
    "且 09:05 那一班读数作业在窗外(09:31 起)",
    (
        "refresh_stock_names_preopen",
        "desk_auto_fill",
    ): "09:05 挂单扫在窗外(09:25 起)· 不读名;窗内读到的名已是 09:05 刷过的",
    (
        "desk_auto_fill",
        "auction_panorama",
    ): "挂单扫 09:25:00 那一拍 p95 < 1 s ⇒ 09:25:40 竞价全景开读时已提交;竞价全景按指令账取执行官点名的票码,"
    "不读成交状态(同一只票挂没挂上不改它取不取竞价)",
    (
        "auction_panorama",
        "desk_arrival_timeouts",
    ): "静态配对的误配:到价超时(arrival_router)不读 intraday_analysis 的竞价全景行 · 同模块(desk_jobs)里竞价全景自己读写它",
    (
        "auction_trigger",
        "minute_watch",
    ): "分钟盯盘 09:31 起才干活(RUN_WINDOWS);它读的腿只有「当天还没生效的结构止损腿」(effective_from > 今天 · 成交钩子挂),"
    "竞价扳机改的是竞价腿 / 到价状态,不碰这类腿;扳机长拍(p95 380 s)跨过 09:31 时也只影响它自己那几条腿",
    (
        "line_pulse",
        "intraday_readings_open",
    ): "开盘两轮读数(09:31 / 09:33)不读线脉搏写的事件行(同 line_pulse_tick → intraday_readings_open)",
    (
        "line_pulse",
        "line_pulse_close_am",
    ): "落库即发 11:33:30 那一拍 p95 2.3 s(最长 33 s)⇒ 11:35 午间补核开读时已落;补核读的是截至此刻已提交的事件行,"
    "同一事件已落的键补核跳过(同 line_pulse_tick → line_pulse_close_am)",
    (
        "intraday_readings_job",
        "line_pulse_close_am",
    ): "读数作业 11:35 那一班在窗外不干活(窗 09:31~11:30 · in_window)· 午间补核读的是 11:30 那一拍线表 ——"
    " 近 10 天 p95 134 s(11:32 前落)· 偶发长拍没落时读到 11:25 那一拍(补核照出 · 晚一拍)",
    (
        "line_pulse_close_am",
        "intraday_readings_job",
    ): "读数作业 11:35 那一班在窗外不干活;下一次 13:00 起 · 午间补核写的事件行它本来不读",
    (
        "line_pulse",
        "panic_grid_intraday",
    ): "恐慌格只读宽基脉搏摘要(task_id='broad_pulse' · 宽基脉搏作业写)与期权链;线脉搏写的是 task_id='line_pulse' 事件行 ——"
    "两模块都写着 broad_pulse 这个串(线脉搏是读它)是静态配对的误配",
    (
        "close_trigger",
        "minute_watch",
    ): "分钟盯盘只读「当天还没生效的结构止损腿」(effective_from > 今天);14:48 尾盘扳机改到价 / 重挂状态,不碰这类腿的生效日;"
    "且分钟盯盘每分钟一拍,晚一拍下一拍吃到",
    (
        "sync_holdings_current_price",
        "line_pulse_close_pm",
    ): "收盘补核读 holdings 的 code / name(line_pulse 1517 行)· 不读 current_price",
    (
        "fetch_daily_quotes_eod",
        "desk_arrival_timeouts",
    ): "15:30 在到价超时扫描窗(09:15~15:10)外 ⇒ 那一班只返 outside_window",
    (
        "fetch_daily_quotes_eod",
        "desk_auto_fill",
    ): "15:30 在挂单扫窗(09:25~15:15)外 ⇒ 不连库;当日未成交 15:00 已失效",
    (
        "desk_auto_fill",
        "account_equity_eod",
    ): "15:45 挂单扫在窗外(15:15 止)⇒ 不写指令账;15:45 权益读到的指令成交状态在 15:15 前已定",
    # ── 2026-12-04 · 全盘复盘批 2 路 B 并入后新出的 6 对(批 2 登记回填逐对读代码 · 全部良性)──
    (
        "desk_arrival_timeouts",
        "desk_wake_points",
    ): "恐慌宽基第 3 个交易日 14:30 复核点(`desk_jobs.write_panic_review_points`)读 `desk_arrival_pending` 只为去重"
    "(`trade_date` ∧ `facts->>'origin'='panic_review'` 的已有行 · 不看状态列);到价超时的 15 秒状态机只改状态与直推,"
    "不删行 ⇒ 读到状态变前还是变后,去重结果相同;同一只一天只出一行(`have` 集合)",
    (
        "desk_auto_fill",
        "line_pulse_tick",
    ): "线脉搏读 `desk_directives` 只在「今天装不下」一句的有效期核(`line_pulse._SQL_NO_ROOM_PASSES`:这句之后到事件写完那一刻之间有没有成交 ⇒ 持仓变没变),"
    "条件带 `filled_at ≤ 事件写完时刻` 的上界;挂单扫同一分钟刚成交的那一行这一拍没读到 ⇒ 这一句多算一拍「仍有效」,下一拍重核(只影响未解释记账早晚一分钟 · 不改叫不叫)",
    (
        "desk_auto_fill",
        "line_pulse_close_am",
    ): "同 desk_auto_fill → line_pulse_tick(11:35 午间补核读同一条 `_SQL_NO_ROOM_PASSES` · 挂单扫窗内 · 差一拍重核)",
    (
        "desk_auto_fill",
        "line_pulse_close_pm",
    ): "同 desk_auto_fill → line_pulse_tick(15:02 收盘补核读同一条 `_SQL_NO_ROOM_PASSES` · 15:02 挂单扫已过 15:00 失效点 · 当日未成交不会再变)",
    (
        "minute_watch",
        "tactic_events",
    ): "战术事件读分钟盯盘摘要行的逐票快照(`per_code` · 形态圈的票用同一份快照拼分钟线)与 `circle` 行;"
    "同一分钟里分钟盯盘那一行还没提交 ⇒ 读到上一分钟的快照,分钟线晚一根(下一个 5 分钟拍补上)⇒ 只差一根分钟线 · 不改判据",
    (
        "tactic_events",
        "minute_watch",
    ): "分钟盯盘与分钟形态只读 `task_id='minute_watch'` 的行(摘要 / 买点事件 / `forms_rearm` 去重状态),不读战术事件写的行 —— "
    "静态配对的误配(同表不同租户 · 先后无影响);买点事件的去重靠 `forms_rearm` 在分钟盯盘自己的摘要行里",
}


def _hop_rw(
    g: Any, idx: dict[str, str], tables: list[str], fn: str, text_of_job: str
) -> tuple[set[str], set[str], set[str]]:
    """job 函数体 + 模块常量 + 两跳 ⇒ (读表, 写表, task_id 字面量)."""
    tset = set(tables)

    def rw(text: str) -> tuple[set[str], set[str]]:
        r, w = g.scan_sql(text, tables)
        w |= {m.group(1) for m in _UPSERT_RE.finditer(text) if m.group(1) in tset}
        return r, w

    seg = idx.get(fn) or text_of_job
    body = seg.split(g._CONST_BLOB_SEP, 1)[0]
    r, w = rw(seg)
    tasks = set(_TASK_RE.findall(seg))
    seen = {fn}
    frontier = (g.called_names(body) | g._imported_src_names(body)) - seen
    for _ in range(2):
        nxt: set[str] = set()
        for nm in frontier:
            if nm in seen or nm not in idx:
                continue
            seen.add(nm)
            b = idx[nm].split(g._CONST_BLOB_SEP, 1)[0]
            rr, ww = rw(b)
            r |= rr
            w |= ww
            tasks |= set(_TASK_RE.findall(b))
            nxt |= g.called_names(b)
        frontier = nxt - seen
    return r, w, tasks


def candidates(
    jobs: Iterable[Any],
    rw: dict[str, tuple[set[str], set[str], set[str]]],
    fires: dict[str, list[datetime]],
    window_s: int = WINDOW_S,
) -> list[dict[str, Any]]:
    """(纯函数)候选对:上游写 T、下游读 T(分租表要同 task_id)、下游在上游某班开跑后 0~window_s 秒内触发."""
    out: list[dict[str, Any]] = []
    ops = sorted(fires)
    for a in ops:
        ra, wa, ta = rw.get(a, (set(), set(), set()))
        if not wa:
            continue
        for b in ops:
            if a == b:
                continue
            rb, _wb, tb = rw.get(b, (set(), set(), set()))
            shared = {t for t in wa & rb if t not in TENANT_TABLES or (ta & tb)}
            if not shared:
                continue
            best = None
            for fa in fires[a]:
                for fb in fires[b]:
                    dt = (fb - fa).total_seconds()
                    if 0 <= dt <= window_s and (best is None or dt < best[0]):
                        best = (dt, fa, fb)
            if best is not None:
                out.append(
                    {
                        "writer": a,
                        "reader": b,
                        "tables": sorted(shared),
                        "gap_s": int(best[0]),
                        "at": best[1],
                    }
                )
    return sorted(out, key=lambda x: (x["at"].time(), x["writer"], x["reader"]))


def scan() -> list[dict[str, Any]]:
    import scripts.gen_system_map as g
    from src.calendar import load_calendar_into_memory
    from src.core.market_break import BJ
    from src.fetch.market_break_jobs import fires_in
    from src.scheduler.job_source import jobs_from_source

    load_calendar_into_memory([d.year for d in SAMPLE_DAYS])
    tables = [t["name"] if isinstance(t, dict) else t for t in g.collect_tables()]
    idx = g.build_func_index()
    jobs = [j for j in jobs_from_source() if j.trigger == "cron"]
    fires: dict[str, list[datetime]] = {}
    for j in jobs:
        fs: list[datetime] = []
        for d in SAMPLE_DAYS:
            s = datetime(d.year, d.month, d.day, tzinfo=BJ)
            fs += fires_in(j, s, s + timedelta(days=1))
        if fs:
            fires[j.operation] = fs
    rw = {
        j.operation: _hop_rw(g, idx, tables, j.func_name, j.path.read_text(encoding="utf-8"))
        for j in jobs
        if j.operation in fires
    }
    return candidates(jobs, rw, fires)


def classify(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from src.scheduler.job_dependencies import DEPENDENCIES

    declared = {(d.upstream, d.downstream) for d in DEPENDENCIES}
    for c in cands:
        key = (c["writer"], c["reader"])
        c["status"] = (
            "declared" if key in declared else ("reviewed" if key in REVIEWED else "unreviewed")
        )
    return cands


def _selftest() -> int:
    from types import SimpleNamespace

    t0 = datetime(2026, 10, 15, 10, 0)
    rw = {
        "w": ({"x"}, {"t1"}, set()),
        "r": ({"t1"}, set(), set()),
        "late": ({"t1"}, set(), set()),
        "ia_w": (set(), {"intraday_analysis"}, {"aa"}),
        "ia_r": ({"intraday_analysis"}, set(), {"bb"}),
    }
    fires = {
        "w": [t0],
        "r": [t0],
        "late": [t0 + timedelta(seconds=600)],
        "ia_w": [t0],
        "ia_r": [t0],
    }
    got = {(c["writer"], c["reader"]) for c in candidates([SimpleNamespace()], rw, fires)}
    ok = ("w", "r") in got and ("w", "late") not in got and ("ia_w", "ia_r") not in got
    print(
        f"selftest {'PASS' if ok else 'FAIL'} · 抓到同秒读写 · 不抓 10 分钟后 · 分租表不同 task_id 不配对 · got={sorted(got)}"
    )
    return 0 if ok else 1


#: cron 作业的这些参数解析不出 ⇒ 本工具算出的触发时刻是错的(apscheduler 缺省补 0)
TIMING_KEYS = frozenset({"year", "month", "day", "week", "day_of_week", "hour", "minute", "second"})


def timing_blind() -> list[tuple[str, tuple[str, ...]]]:
    """时刻参数没解析出来的 cron 作业(2026-10-25:开盘轮 `minute` 曾被解析器静默丢 ⇒ 按 09:00 配了 8 对假候选)."""
    from src.scheduler.job_source import jobs_from_source

    return [
        (j.operation, tuple(k for k in j.unresolved_kwargs if k in TIMING_KEYS))
        for j in jobs_from_source()
        if j.trigger == "cron" and set(j.unresolved_kwargs) & TIMING_KEYS
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return _selftest()
    blind = timing_blind()
    for op, keys in blind:
        print(
            f"blind      {op} · 时刻参数 {','.join(keys)} 解析不出 ⇒ 本工具对它的触发时刻是错的(改成顶层常量)"
        )
    rows = classify(scan())
    shown = rows if a.all else [r for r in rows if r["status"] == "unreviewed"]
    for r in shown:
        print(
            f"{r['status']:<10} {r['at']:%H:%M:%S} {r['writer']} → {r['reader']} +{r['gap_s']}s · {','.join(r['tables'][:4])}"
        )
    n = sum(r["status"] == "unreviewed" for r in rows)
    print(
        f"候选 {len(rows)} · 已声明 {sum(r['status'] == 'declared' for r in rows)} · 已审良性 {sum(r['status'] == 'reviewed' for r in rows)} · 未审 {n} · 时刻解析不出 {len(blind)}"
    )
    return 1 if (n or blind) else 0


if __name__ == "__main__":
    sys.exit(main())
