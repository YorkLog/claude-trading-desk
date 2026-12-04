"""休市段停机 · 落进停机窗的定时 job 怎么办(单一真相 · 2026-10-16 · 日历见 `src/core/market_break.py`)

三种政策(没登记的 = `run`:照常,电脑开着就跑):

- `skip`  —— 停机窗内的这一班不跑。用于每天都跑的复算 / 体检 / 运维、非开庭夜本来就空转的夜链 0-LLM 层:
  复市前一天(P)自己那一班会覆盖,跳过不丢东西。
- `defer` —— 停机窗内不跑,P 开机后由 `break_catchup` 补跑**一次**(按本表顺序)。用于周任务 / 月任务、
  落在 P 开机前的凌晨任务、L 晚间 20:30 之后但能按「最后交易日 / 回看窗」补取的收尾任务。
- `advance` —— 停机窗内不跑,改由 L 当天 20:22 的 `break_eve` 在停机前先跑掉。用于口径死扣「当天」、
  输入当天早已齐全的快照类(持仓 / 净值)。

🔴 守卫 `tests/unit/test_market_break.py`:用周末(10-16 → 10-18)与国庆(09-30 → 10-07)两个样本停机窗算出
每个 cron job 会不会落进窗内,**落进来却没登记 ⇒ 红**(新加 job 时被逼着想清楚它在停机段怎么办);
本表登记了却已不在册 ⇒ 也红(防过期条目)。间隔型 job 不登记(开机下一轮自己就跑)。
"""

from __future__ import annotations

SKIP = "skip"
DEFER = "defer"
ADVANCE = "advance"
RUN = "run"
POLICIES = frozenset({SKIP, DEFER, ADVANCE, RUN})

#: op → 政策 · `defer` 段的插入顺序 = P 开机后补跑顺序(数据 → 衍生 → 周 / 月数据 → 周分析 → 运维)
BREAK_POLICY: dict[str, str] = {
    # ── advance:L 停机前先跑(口径死扣当天 · 输入 15:30 / 19:30 早已齐)──
    "holdings_eod_snapshot": ADVANCE,
    "nav_eod_snapshot": ADVANCE,
    # 第二轮 R13(2026-11-24):净值快照落库后重出投资读数件 ⇒ 跟着它先跑(`break_eve` 按本表顺序 · 净值快照在它前面 ⇒ 当天那一行已在)
    "invest_readings_after_nav": ADVANCE,
    # ── defer:P 开机后补跑一次(顺序即执行顺序)──
    "company_announcement_late": DEFER,  # 公告回看窗 = 5 自然日与交易日折算取更早 ⇒ 补 L 晚间 + 假期
    "tushare_supplement_ann_nontrading": DEFER,  # 停机期间每个非交易日按日补取一遍(处理函数)
    "fetch_research_reports_eod": DEFER,  # 回看窗放大到 L 前一天起(处理函数)
    "osint_investor_qa_eod": DEFER,  # 偏序 do_update · 重拉补已答
    # 隐波与 ETF 日线:幂等,错过按日期补(下一个交易日那班不回头)⇒ 开机补跑时补当天
    "post_quota_reset_fill": SKIP,  # 周一 00:03:停机窗多半不在周一凌晨 · 错过靠 16:45 与周内写方自愈
    "company_employees_monthly": DEFER,
    "margin_first_ready": SKIP,
    "fetch_eod_lhb_recheck": DEFER,  # 2026-11-06 原 `lhb_tushare_fill` · 目标日 = 最近交易日(处理函数)⇒ P 开机补跑即复取 L
    "fetch_ifind_margin_early": SKIP,
    "fetch_ifind_margin_sun": DEFER,
    "announcement_events_daily": DEFER,
    "limit_open_times_check": DEFER,
    "index_option_iv": DEFER,
    "etf_daily_quotes": DEFER,
    # 当晚份额没到就下一班 · 次晨 08:40 那班也会补 ⇒ 停机窗里不用补跑
    "fetch_ifind_etf_fund_2130": SKIP,
    "fetch_ifind_etf_fund_2320": SKIP,
    # 2026-11-06 筹码换源:`fetch_ifind_chips_recheck` 停用(不在册 ⇒ 不登记)· 筹码补齐归下方两个 tushare 补跑档(DEFER · 按 L 补)
    "chip_persona_supplement": DEFER,  # 目标日 = L(处理函数)
    "stock_consensus_recompute": DEFER,  # 取 ≤ 今天的最近交易日 = L
    # 🔴 2026-10-18(审计 A-4):L 晚间三个补跑档原登 SKIP「下一个交易日那班覆盖」—— 而 P 夜的夜链在下一个交易日之前,
    #    它们正是为「周日夜链读得到周五数据」造的(10-16 技术因子 3,654 / 5,567 行就是这么来的)⇒ 按 L 补(处理函数)· 排在周锚轻会(周锚日下午 · 接在 `system_maintenance` 之后 · 2026-10-29 起)要读的公告 / 研报 / 筹码 / 一致看多之后(E-11)
    "fetch_benchmark_quotes_eod_retry": DEFER,
    "tushare_supplement_late_retry": DEFER,
    "tushare_supplement_completeness_retry": DEFER,
    "fetch_southbound_flow_eod": DEFER,  # 2026-10-26 夜加 21:35 那班 · tushare 回看 14 日 + 东财近 5 日 ⇒ P 开机补一次即含 L
    # 🔴 DEC-315(2026-10-29 · 开机线 08:30 → 14:00):原登 SKIP 的前提「P 当天 08:40 那班自己补周末 / 长假的空数据」不成立了
    #    (P 08:40 也落进窗)⇒ 开机补跑一次(函数按 today = P 回看近几个交易日 ⇒ 含 L)· 排在周锚轻会 / 周会读这几天之前
    "fill_flow_dc_catchup": DEFER,
    # W1a 回修 9(2026-11-23):前向收益 20:35 —— 依赖 L 收盘行与 20:20 官方复权因子末拍(上游 tushare_backup_reconcile_late 20:20
    #    在停机线 20:30 之前照跑)· L 20:22 先跑会撞在末拍之前 ⇒ 不选 advance;P 开机补跑:P 非交易日当日建不出行,补近 10 个交易日那段
    #    把 L 整天建出(refill_only 对没有的行照插入)· 排在 L 数据补跑档之后
    "forward_returns_daily": DEFER,
    # W1a 回修 9:硬事实晚班 23:05 —— 上游公告晚班 company_announcement_late 是 DEFER(开机补 L 晚间 + 假期)⇒ 对齐 DEFER,排在它之后;
    #    回看窗在补跑时自动拉长到上一个交易日(L)起(`hard_facts_job.run_hard_facts`)⇒ 长假也不漏 L 晚间与假期里的公告
    "hard_facts_nightly": DEFER,
    # DEC-341 包 E1(2026-11-26):四个夜里的读数作业 21:20 ~ 21:45 落在停机线 20:30 之后,而复市前一晚的研判场要读
    #    最后一个交易日(L)的十维读数 · 路径基率 · 外盘映射 · 控线证据单 ⇒ 开机后按 L 补(处理函数 · 不按 today:P 多半不是交易日)。
    #    排在它们的上游之后:龙虎榜复核 · 隐波 · ETF 日线 · 指数重取 · tushare 晚班补数(交易所异动 · 涨跌停价)都在上面
    "market_dims": DEFER,
    "path_base_rate": DEFER,
    "external_map": DEFER,
    "reg_line_close": DEFER,
    # 派工单 R3 §3(2026-11-27):跷跷板对 20:32 —— 为了排在 tushare_backup_reconcile_late 20:20(补板块日线)之后挪过停机线 20:30,
    #    而复市前一晚研判场 / 次日叫醒面的跷跷板与滚动门槛的跷跷板键要读 L 那一晚的对 ⇒ 开机后按 L 补(处理函数 · 不按 today)·
    #    排在滚动门槛之前(滚动门槛的 seesaw.flip_change_pp 取样读它)
    "seesaw_pairs": DEFER,
    # DEC-341 包 B1(2026-11-27):滚动门槛现值(派工单 R3 §3 起 20:45 · 原 20:30)—— 落在停机线(L 当天 20:30)之后,而复市前一晚研判场 /
    #    次日快核与两张榜要读 L 那一晚的门槛(样本 = L 的线表 · 簇提议候选对 · 主线页 · 跷跷板对)⇒ 开机后按 L 补(处理函数 · 不按 today:
    #    P 多半不是交易日)· 上游簇提议 20:10 在停机线之前照常跑 · 跷跷板 20:32 在上一行先补
    "rolling_thresholds": DEFER,
    "trader_stats_weekly": DEFER,
    "fetch_share_pledge_weekly": DEFER,
    "shareholders_refresh_weekly": DEFER,
    "ifind_supplement_slot3": DEFER,
    "refresh_macro_leverage_edb": DEFER,
    "fill_top10_float_concentration": DEFER,
    "fund_sector_allocation": DEFER,
    "ifind_concept_boards": DEFER,
    "weight_ablation": DEFER,
    "council_vs_research": DEFER,
    "refresh_company_english_names": DEFER,
    "shadow_t_review": DEFER,
    "mainline_entry_score": DEFER,
    # DEC-341 包 E1:控线证据单的历史回看(周六 10:30 · 只作背景)—— 周六恒在停机窗里 ⇒ 开机补跑一次(函数自己按 today 回看)
    "reg_line_backdrop": DEFER,
    "candidate_pool_gc": DEFER,
    "rule_budget_audit": DEFER,
    "errors_db_compact": DEFER,
    "silent_fail_verify_weekly": DEFER,
    "weekly_pg_dump": DEFER,
    "trade_calendar_sync": DEFER,
    # 🔴 2026-10-18(审计 B-6):两份对账的读方是 P 当天 19:30 周会,「下一班覆盖」对它们不成立(08:10 那班周日永远在窗内)⇒ 补跑
    "skills_transcript_audit": DEFER,
    # AUDIT-2026-10-29 M2:绕路计数器 —— P 开机后补一次(读的是会话转录 · 停机期间没有开发会话也照样能数出「零」· 72h 窗不用 · 24h 窗由最近一班定)
    "workaround_counter": DEFER,
    "night_chain_status": DEFER,
    # 🔴 DEC-315:DST 切换提醒原登 SKIP「提醒类自带 3 天宽限,P 09:00 那班补发」—— P 09:00 现落窗 ⇒ 切换在周日时提醒会拖到
    #    周一 09:00(作战台上午场 08:40 已按旧时刻起跑)⇒ 开机补发(只在 4 / 10 月 1~10 日真落窗时才补 · 函数自带幂等)
    "dst_cron_reminder_dispatch": DEFER,
    # ── skip:非开庭夜本来就空转的夜链 0-LLM 层 ──
    "night_readiness": SKIP,
    "court_prerank": SKIP,
    "evidence_pack_refresh": SKIP,  # 每 5 分钟 · 开机后同日各班照跑 ⇒ 仍覆盖
    "account_equity_late_refresh": SKIP,  # 每 30 分钟 · 关机时录不进成交 · 开机后下一班照查
    # 🪦 `direction_phase_leg_guard`(派发簇买腿降档)随夜里买单退场删(W5j · 2026-11-23)⇒ 政策表同批摘
    "evening_delta_pack": SKIP,
    "ignition_cluster_leads": SKIP,
    "kill_precheck": SKIP,
    "evidence_pack_build_offday": SKIP,
    "evidence_pack_render_late": SKIP,
    "ignition_evidence_ledger": SKIP,
    "cowork_slot_watchdog": SKIP,  # 每 15 分钟 · 开机后同日各班照跑 ⇒ 仍覆盖
    # ── skip:每天都跑的复算(P 自己那班按最近交易日重算)──
    "fetch_share_pledge_retry": SKIP,
    "research_call_ledger": SKIP,  # 2026-10-18 · 回看 12 日收件 + 全量未结算行结算 ⇒ P 当天那班自然补齐
    "ifind_history_drip": SKIP,
    "main_driver_daily_late": SKIP,
    "stock_game_state_recompute": SKIP,
    "ifind_earnings_forecast_gapfill": SKIP,  # P 09:55 那班落窗 · P 19:55 / 22:55 两班照跑 ⇒ 仍覆盖
    "catalyst_facts_build": SKIP,
    "market_game_state": SKIP,
    "market_game_state_late": SKIP,  # DEC-342 批 1(路 A · A4):它补的是 23:20 ETF 份额那一版,而 `fetch_ifind_etf_fund_2320` 停机窗内本就跳过 ⇒ 没有新份额可补 · 复市前一天自己那一班覆盖
    "stock_game_state": SKIP,
    "restructuring_scan": SKIP,
    "research_layer_fill": SKIP,
    "structure_price_night": SKIP,
    "consensus_rc_backfill_drip": SKIP,
    "hot_keywords_daily": SKIP,
    "direction_snapshot": SKIP,
    "sector_taxonomy_map": SKIP,
    "disclosure_date_daily": SKIP,
    # W1a 回修 9:硬事实次晨 07:10 —— 停机窗里那几个早上由 P 开机补跑的晚班(hard_facts_nightly · 回看到 L)覆盖,P 当晚 23:05 照跑
    "hard_facts_morning": SKIP,
    # W1a 回修 9:事件日历机器行 18:27 —— 规则推算 + 披露日计数,幂等、只看「今天起 120 天」;上游 disclosure_date_daily 是 SKIP ⇒ 对齐 SKIP
    #    (P 开机后 18:27 那班照跑 ⇒ 复市前已刷新)
    "event_calendar_machine": SKIP,
    "eps_shadow_ledger": SKIP,
    "fetch_ifind_macro_edb": SKIP,
    "fetch_ifind_chem_price_edb": SKIP,
    "day_stop_attribution": SKIP,
    # ── skip:每天的体检 / 运维(下一班覆盖;提醒类自带 3 天宽限 · DEC-315 起 P 上午各班都落窗,
    #    要在 P 当天到的提醒改 defer 开机补发(见上 `dst_cron_reminder_dispatch`))──
    "mcp_data_probe": SKIP,
    "prune_dup_logs": SKIP,
    "chain_archive": SKIP,
    "chain_archive_eve": SKIP,  # 同上:停机窗里没人写稿 · P 当天 19:55 自己那班照跑
    "evidence_pack_pre_mr_rebuild": SKIP,  # 函数内本就只在开庭夜跑 · L 夜非开庭夜 · P 夜 23:35 在窗外照跑
    # 重大修复 W3(2026-11-23):对象卡夜版每晚服务「下一个交易日」⇒ 停机窗里 L 夜 / 假期夜那几班跳过不丢:P 夜 23:40 在窗外照跑、服务的就是复市日(次晨 07:20 那班也在窗外再出一次)
    "object_cards_night": SKIP,
    # 台账 #1291(2026-11-24):夜版票卡补建每 2 分钟一拍、只补「service_date ≥ 补建面起点」判断栏点到而缺卡的票
    #    (起点 `object_cards_backfill.surface_since`:北京 ≤ 09:20 今天 · 20:00 起明天)⇒ 停机窗里跳过不丢:
    #    开机后的下一拍(P 夜 20:00 起)照常补;停机窗里没人写判断栏,也就没有要补的
    "object_cards_backfill": SKIP,
    # 重大修复 W3:机会账补算班每次重建近 4 个交易日 ⇒ L 夜那一班落窗跳过不丢(复市日 20:40 那班回看窗盖住 L)
    "opportunity_ledger_refill": SKIP,
    "ifind_token_monitor": SKIP,
    "tushare_token_monitor": SKIP,
    "schedule_reconcile": SKIP,  # P 09:00 落窗 · 复市日 09:00 那班覆盖(注册表对账不是时效件;DST 切换日的提醒另由上面开机补发)
    "instructions_drift_check": SKIP,
    # AUDIT-2026-10-29 M6:死对象扫描 —— 每天都跑,复市前一天那一班覆盖(停机期间对象不会自己变)
    "dead_object_scan": SKIP,
    # AUDIT-2026-10-30 T9:全表逐列基线两拍 —— 每天都跑的体检,基线按「同钟点快照」比 · 复市前一天(P)自己那两拍照常跑 ⇒ 停机窗里跳过不丢;
    #    L 夜 21:50 落窗(电脑 20:30 起关)= 当天最后一拍退回 18:35 那拍(日报按「每个运行日最后一拍」取,见 `data_vitals.last_slot_present`)
    # 数据彻查 T4:宽基成分周更 · 幂等且一周一次,错过等下周一,成分不会几天内变
    "index_membership_refresh": SKIP,
    "data_vitals_1835": SKIP,
    "data_vitals_2150": SKIP,
    "constants_check": SKIP,
    "mcp_tool_probe": SKIP,
    "system_map_nightly": SKIP,
    "issue_verify": SKIP,
    "handoff_check": SKIP,
    "wiring_audit": SKIP,
    "ops_digest": SKIP,
    "sandbox_skill_drift": SKIP,
    "job_registration_drift": SKIP,
    "mcp_version_drift": SKIP,
}


def policy_of(operation: str) -> str:
    """该 job 在停机窗内的政策 · 没登记 = `run`."""
    return BREAK_POLICY.get(operation, RUN)


def ops_with(policy: str) -> list[str]:
    """某政策的全部 op(按登记顺序)."""
    return [op for op, p in BREAK_POLICY.items() if p == policy]


__all__ = ["ADVANCE", "BREAK_POLICY", "DEFER", "POLICIES", "RUN", "SKIP", "ops_with", "policy_of"]
