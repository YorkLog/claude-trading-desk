# 数据资产 × 消费方矩阵(267 表 + 10 view)

> 🤖 **机器生成 · 请勿手改** —— 改了下次跑就没了。
> 生成命令 `uv run python scripts/gen_system_map.py` · 生成时刻 2026-12-04 18:05
> 判断性内容(为什么这么设计 / 边界在哪)写在 `docs/MAP-*.md`,不写这里。


**列义**:`写方`=代码里 INSERT/UPDATE 它的文件 · `代码读`=**只读不写**它的 job/模块(2026-09-03 补 · 此前主表只有 MCP 读 ⇒ 只被 job 读的表看着像零消费方)· `MCP 读`=会 SELECT 它的 MCP 工具 · `本地读` 含一跳(调用了 src 里直读该表的函数的模块 · 2026-10-02)·
**`📦`=被 `evidence_pack.py` 读 ⇒ 20:08 渲染进证据包 ⇒ 20:30 裁决庭看得到(日常主通道)** ·
`L1/L2/L3`=定时任务 spec(含 `_shared`)/ 定时任务 stub 文本 / 打包进插件的技能簇里提到它(或提到读它的 MCP 工具) · 不算 `_archive` / `_retired` / 未打包件 / evals,也不算只在说「它已退役 / 冻结 / 别当现役」的那一行(AUDIT-2026-10-29 A10)。

⭐ **2026-08-29 改判:标记本身带上裁定结果**(DEC-203 第 4 步③)。
此前主表的 🔴 只表示「📦 与 L1/L2/L3 全空」= 一个**事实**,而「该不该修」的裁定
在下面另一节 —— 于是每次读这张表的人都得先跨节交叉引用,**否则就会把 52 个 🔴 当成 52 条待办**。
实测:2026-08-29 逐张裁定后**真需行动的是 0 张**,而主表照样打着 52 个 🔴。

| 标记 | 含义 |
|---|---|
| 🔴 | **真无读方,需要行动** —— 四条路径全无 ∧ 无本地读方 ∧ 非基础设施/镜像/备份/停采 |
| ⚪ | 四条路径全无,但**已裁定为正确状态**(基础设施 / `ifind_*` 镜像 / `_bak` 备份 / 有意停采 / 本地规则层在用)· 具体依据见下方逐张裁定表 |
| (空) | LLM 至少有一条路径能看到它 |

判读方法见 [`../MAP-DATA.md`](../MAP-DATA.md) §2 的七类解构表。

| 表 | 行数 | 最新 | 写方(代码) | 代码读 | MCP 读 | 📦 | L1 | L2 | L3 |
|---|---:|---|---|---|---|:-:|---|---|---:|
| `account_equity_daily` | 41 | 2026-12-04 | `desk_jobs.py` | `repair_voided_fill_ledger.py`, `main_driver.py`, `battle_plan.py` +15 | `desk_act`, `query_battle_plan`, `query_weekly_readings` |  | _shared, daily_council, endgame_plan | — | 4 |
| `accounts` | 4 | 2026-08-04 02:39:56 | `exec_card.py`, `accounts.py` | `fix_20260916_XXXXXX_void_repair.py`, `repair_voided_fill_ledger.py`, `battle_plan.py` +21 | `get_holding`, `get_holdings_summary`, `list_active_holdings` | 📦 | _shared, commodity_deep, commodity_screen | — | 10 |
| `actions` | 89,372 | 2026-12-03 | `rebuild_actions_from_lhb_inst.py`, `actions.py` | `intel_jobs.py`, `tushare_lhb.py`, `china_market.py` +2 | `get_cohort_history`, `get_trader_recent_actions`, `query_actions_by_scenario` |  | — | — | 2 |
| `active_directions` | 38 | 2026-11-09 00:35:26 | `fill_parallel_sector_codes.py`, `active_directions.py` | `chain_baseline_ages.py`, `line_seats.py`, `seed_constant_registry.py` +46 | `edit_direction_list_item`, `query_active_directions`, `query_direction_stage` | 📦 | _shared, commodity_deep, commodity_screen | — | 19 |
| `actual_controller_snapshot` | 26,435 | 2026-12-01 | `ifind_supplement.py`, `ifind_wencai.py` | `b6g_pg.py`, `b6g_pg2.py`, `game_state.py` +2 | `query_actual_controller` |  | — | — | 2 |
| ⚪ `adj_factor_bridge_backup` | 903,539 | 2026-09-17 | `rebase_adj_factor_seam.py` | — | — |  | — | — | — |
| `ah_premium_daily` | 27,650 | 2026-12-04 | `ifind_ah_premium.py` | `b6i_cm_pg.py`, `b6i_cm_pg2.py`, `evidence_pack.py` +1 | `get_ah_premium` | 📦 | — | — | 3 |
| ⚪ `alembic_version` | 1 | — | — | `test_db_admin.py` | — |  | — | — | — |
| `alert_history` | 5,938 | 2026-12-04 17:35:19 | `alerts.py`, `feishu_retry.py` | `desk_events.py`, `gen_system_map.py`, `intraday_card_merge_probe.py` +16 | `query_pushed_cards` |  | endgame_plan | — | 1 |
| ⚪ `announcement_event_history` | 3,642 | 2026-12-03 | `announcement_events.py` | `form_base_rate.py` | — |  | — | — | — |
| ⚪ `apscheduler_jobs` | 283 | — | — | — | — |  | — | — | — |
| `auction_snapshot_daily` | 1,504,535 | 2026-12-04 | `auction_archiver.py`, `auction_history.py` | `seed_constant_registry.py`, `b6i_ms_pg.py`, `catalyst_disposals.py` +9 | `get_auction_snapshot` | 📦 | — | — | 2 |
| `audit_opinion_annual` | 5,212 | 2026-08-27 19:54:16 | `backfill_audit_opinion.py` | `hard_facts.py`, `redflag_daily.py` | — |  | — | — | 1 |
| `baseline_picks_daily` | 44,600 | 2026-12-04 | `baseline_job.py` | `holdings_read.py` | `get_holding`, `get_holdings_summary`, `list_active_holdings` |  | _shared, commodity_deep, commodity_screen | — | 10 |
| `battle_plan_daily` | 27 | 2026-11-30 01:30:10 | `battle_plan.py`, `desk_act.py` | `env_gear_fast_lane_replay.py`, `seed_constant_registry.py`, `board_lifecycle.py` +26 | `desk_act`, `get_holding`, `get_holdings_summary` |  | _shared, commodity_deep, commodity_screen | 1 | 21 |
| `benchmark_quotes` | 87,338 | 2026-12-04 | `benchmark_quotes.py`, `benchmark_jobs.py` | `env_gear_replay.py`, `probe_insider_disposal_forward.py`, `probe_margin_kill_beta_neutral.py` +60 | `query_benchmark_quotes`, `query_weekly_readings`, `record_market_state_ruling` |  | mainline_review, weekly_review | — | 7 |
| `block_trade_daily_summary` | 4,694 | 2026-12-04 | `ifind_block_trade.py`, `tushare_backup.py` | `query_intraday.py` | `query_block_trade_summary` |  | — | — | 1 |
| `block_trade_history` | 17,220 | 2026-12-04 | `ifind_block_trade.py`, `tushare_backup.py` | `cycle_readings.py`, `chip_persona.py`, `consensus_job.py` +8 | `get_block_trade_history`, `get_block_trade_today`, `query_block_trade_history` | 📦 | — | — | 3 |
| ⚪ `board_cross_day_daily` | 46,020 | 2026-12-03 | `cross_day_readings.py` | `mainline_degree.py`, `desk_act.py`, `board_objects.py` | — |  | — | — | — |
| `book_ledger_daily` | 54 | 2026-12-04 | `scorecards_job.py` | `rd_e2_backfill.py`, `scorecard_pages.py`, `scorecards_cards.py` | `query_scorecards` |  | weekly_review | — | — |
| `broker_recommend_monthly` | 1,820 | — | — | `b6g_pg.py`, `b6g_pg2.py`, `query_intraday.py` | `query_broker_recommend` |  | — | — | 1 |
| `candidate_pool` | 1,165 | — | `c_round_prod_fixups.py`, `d_round_candidate_pool_fixups.py` | `backfill_top_10_shareholders.py`, `execute_pool_gc_approved.py`, `prereg_daot_gate_holdout.py` +38 | `get_cls_telegraph`, `list_candidate_pool`, `record_decision` | 📦 | _shared, commodity_deep, commodity_screen | — | 20 |
| `capital_flow_dc_daily` | 4,547,413 | 2026-12-04 | — | `evidence_pack.py`, `ifind_capflow.py`, `two_source_parity.py` | `query_stock_dimensions` | 📦 | industry_chain_research, mainline_review | — | 2 |
| `capital_flows` | 11 | 2026-11-11 20:26:18 | `accounts.py` | `repair_voided_fill_ledger.py`, `battle_plan.py`, `desk_act.py` +11 | `desk_act`, `query_battle_plan`, `record_capital_flow` |  | _shared, daily_council, endgame_plan | — | 4 |
| `card_judgement` | 195 | — | `card_judgement.py`, `night_settlement.py` | `desk_events.py`, `line_seats.py`, `seed_constant_registry.py` +16 | `query_object_card`, `query_reg_line`, `query_weekly_readings` |  | daily_council, endgame_plan, mainline_review | — | 2 |
| `cash_ledger` | 71 | 2026-12-04 11:28:45 | `fix_20260916_XXXXXX_void_repair.py`, `accounts.py` | `dec173_backfill_holdings_ledger.py`, `desk_act.py`, `holdings_ledger.py` +2 | `query_cash_ledger`, `record_decision`, `void_execution` |  | _shared, commodity_deep, commodity_screen | — | 19 |
| `catalyst_disposals` | 169 | 2026-11-30 | `catalyst_disposals.py` | `holding_readings.py`, `book_basis.py`, `desk_act.py` +3 | `desk_act` |  | _shared, daily_council, endgame_plan | — | 2 |
| `catalyst_facts` | 97,209 | 2026-12-03 | `catalyst_facts.py` | `seed_constant_registry.py`, `emergent_candidates.py`, `evidence_pack_render.py` +2 | — | 📦 | weekly_review | — | 1 |
| `chem_price_daily` | 5,312 | — | `ifind_chem_price_edb.py` | — | — |  | — | — | 1 |
| `china_macro_monthly` | 616 | 2026-11-01 | `ifind_macro_edb.py` | `regime_context_build.py`, `macro.py`, `query_intraday.py` | `get_china_macro`, `query_china_macro` |  | — | — | 5 |
| `chip_cost_tushare_daily` | 9,098,251 | 2026-12-03 | — | `line_seats.py`, `seed_constant_registry.py`, `b7_lm_pg_mainline.py` +21 | `query_chip_distribution`, `query_redflags`, `query_stock_dimensions` | 📦 | daily_council, endgame_plan, industry_chain_research | — | 5 |
| `chip_dist_tushare_daily` | 8,093,116 | 2026-12-03 | — | `game_state.py`, `ops_digest.py`, `tushare_dimensions.py` | — |  | — | — | 1 |
| ⚪ `chip_distribution_daily` | 2,423,826 | 2026-11-06 | `ifind_chips.py` | `ops_digest.py`, `tushare_dimensions.py` | — |  | — | — | — |
| `chip_persona_daily` | 67,803 | 2026-12-03 | `chip_persona.py` | `backfill_consensus.py`, `probe_persona_weight_ablation.py`, `replay_auction_persona.py` +12 | `query_quick_review` | 📦 | _shared, endgame_plan | — | 3 |
| `cls_telegraph` | 414,325 | 2026-12-04 18:04:38 | `intel_jobs.py`, `news_entities.py` | `check_catalyst_keyword_health.py`, `replay_foreign_news_triggers.py`, `seed_constant_registry.py` +13 | `get_cls_telegraph`, `query_cluster_phase_overrides` |  | _shared, endgame_plan, mainline_review | — | 5 |
| ⚪ `cls_telegraph_backfill_bak_20260719` | 9,937 | 2026-07-19 17:05:59 | — | — | — |  | — | — | — |
| `cluster_phase_override` | 77 | 2026-11-27 | `cluster_phase_override.py` | `court_prerank.py`, `query_intraday.py` | `query_cluster_phase_overrides` |  | weekly_review | — | — |
| ⚪ `code_facts` | 12 | — | `code_facts.py` | `seed_wiring_registry.py`, `wiring_audit.py` | — |  | — | — | — |
| ⚪ `column_fill_snapshot` | 129,979 | — | `data_vitals.py` | `seed_constant_registry.py` | — |  | — | — | — |
| `company_announcement` | 27,245 | 2026-12-05 | `announcement_job.py`, `event_sentinel.py` | `seed_constant_registry.py`, `form_base_rate.py`, `hard_facts.py` +10 | `get_cls_telegraph`, `query_cluster_phase_overrides`, `search_announcement` | 📦 | _shared, daily_council, endgame_plan | — | 8 |
| `company_profile` | 5,587 | 2026-12-01 04:01:47 | `company_employees.py`, `news_entities.py` | `replay_foreign_news_triggers.py`, `security_resolve.py`, `stocks.py` +2 | `get_company_profile`, `query_company_profile`, `resolve_security` |  | _shared | — | 3 |
| `concept_flow_history` | 57,709 | 2026-12-03 | `ifind_capflow.py` | `evidence_pack.py`, `intel_jobs.py`, `query_intraday.py` | `query_concept_flow` | 📦 | _shared, industry_chain_research, weekly_review | — | 2 |
| ⚪ `consensus_history` | 31,125 | 2026-12-04 | `update_consensus_tracking.py` | `early_footprint.py`, `redflag_daily.py` | — |  | — | — | — |
| `consensus_report_rc` | 642,340 | 2026-12-02 | `consensus_rc.py` | `seed_constant_registry.py`, `b6f_pg_earn.py`, `consensus_forward.py` +3 | `query_consensus_revision` | 📦 | daily_council | — | 3 |
| `constant_registry` | 821 | 2026-12-04 17:51:58 | `c_round_prod_fixups.py`, `register_constant_change.py` | `seed_wiring_registry.py`, `ops_digest.py`, `recheck_eval.py` +1 | `query_constant_registry` |  | weekly_review | — | 2 |
| `coverage_universe` | 112 | — | `active_directions.py` | `tushare_dimensions.py` | `edit_direction_list_item`, `query_active_directions`, `record_active_direction` |  | _shared, endgame_plan, industry_chain_research | — | 2 |
| `daily_basic_daily` | 9,158,099 | 2026-12-04 | `ifind_history_drip.py`, `tushare_eod_fill.py` | `env_gear_replay.py`, `probe_insider_disposal_forward.py`, `probe_margin_kill_beta_neutral.py` +35 | `get_company_profile`, `get_industry_members`, `get_stock_daily` | 📦 | _shared, daily_council, endgame_plan | — | 7 |
| `daily_quotes` | 9,220,689 | 2026-12-04 | `backfill_adj_factor_tushare.py`, `deepen_tushare_history.py` | `audit_intraday_bars_integrity.py`, `backfill_consensus.py`, `backfill_main_driver.py` +180 | `classify_stage`, `edit_direction_list_item`, `get_cls_telegraph` | 📦 | _shared, commodity_deep, commodity_screen | 1 | 21 |
| `daily_regime` | 138 | 2026-12-03 | `intel_jobs.py` | `recompute_regime_analogies.py`, `evidence_pack_render.py` | `query_regime` | 📦 | industry_chain_research | — | 2 |
| ⚪ `data_quality_tier` | 93 | 2026-09-18 15:43:10 | `seed_data_quality_tier.py` | `ops_digest.py` | — |  | — | — | — |
| ⚪ `data_vitals_finding` | 305 | 2026-12-03 21:53:18 | `data_vitals.py` | — | — |  | — | — | — |
| `decision_winrate_strata` | 113,523 | — | `decision_winrate_strata.py` | `backfill_st_limit_rule_20260706.py`, `c_round_closeout_check.py`, `probe_strata_effective_flip.py` +4 | `query_winrate_strata` |  | _shared, weekly_review | — | 3 |
| `decisions` | 14,421 | 2026-12-04 11:28:45 | `fix_20260916_XXXXXX_void_repair.py`, `purge_eod_external_account_contamination_2026-06-14.py` | `agent_e_retention_backtest.py`, `backfill_holding_cycles_horizon.py`, `backfill_st_limit_rule_20260706.py` +91 | `desk_act`, `get_actual_controller`, `get_ah_premium` | 📦 | _shared, commodity_deep, commodity_screen | 1 | 21 |
| ⚪ `design_usage_ledger` | 30 | 2026-11-18 | — | `seed_constant_registry.py` | — |  | — | — | — |
| `desk_arrival_pending` | 79 | 2026-12-04 | `arrival_router.py`, `desk_act.py` | `desk_events.py`, `seed_constant_registry.py`, `battle_plan.py` +16 | `desk_act`, `manage_trigger`, `query_battle_plan` |  | _shared, commodity_deep, commodity_screen | — | 20 |
| `desk_conditions` | 1,644 | 2026-11-30 | `desk_conditions.py`, `desk_conditions_watch.py` | `desk_act.py`, `desk_initiative.py`, `opportunity_audit_job.py` +3 | `desk_act`, `get_actual_controller`, `get_cls_telegraph` |  | _shared, daily_council, endgame_plan | — | 10 |
| `desk_directives` | 149 | 2026-12-04 | `desk_act.py`, `desk_fill.py` | `desk_events.py`, `rd_e2_backfill.py`, `review_shadow_t.py` +44 | `desk_act`, `manage_trigger`, `query_battle_plan` | 📦 | _shared, commodity_deep, commodity_screen | 1 | 20 |
| `desk_gate_rejections` | 11 | 2026-11-30 | `desk_rejections.py` | `dash_endgame_data.py` | `desk_act`, `query_battle_plan`, `record_decision` |  | _shared, commodity_deep, commodity_screen | — | 20 |
| `desk_initiative_answers` | 9 | 2026-11-30 | `desk_initiative.py` | `battle_plan.py`, `desk_act.py`, `load.py` +6 | `desk_act` |  | _shared, daily_council, endgame_plan | — | 2 |
| `desk_pass_ledger` | 3,016 | 2026-12-04 | `desk_act.py`, `line_pulse.py` | `desk_events.py`, `seed_constant_registry.py`, `lines.py` +11 | `desk_act`, `query_three_section_ledger`, `query_volume_surge` |  | _shared, daily_council, endgame_plan | — | 3 |
| `desk_quick_check_rejections` | 12 | 2026-11-30 | `record_decision.py` | `desk_rejections.py`, `lines.py`, `dash_endgame_data.py` +3 | `desk_act`, `query_battle_plan`, `query_three_section_ledger` |  | _shared, commodity_deep, commodity_screen | — | 20 |
| ⚪ `desk_watch_names` | 151 | 2026-11-30 | `card_judgement.py`, `desk_act.py` | `catalyst_disposals.py`, `lines.py`, `desk_jobs.py` +5 | — |  | — | — | — |
| `direction_segment_lifecycle_daily` | 4,163 | 2026-12-03 | `segment_lifecycle_job.py` | `seed_constant_registry.py` | — |  | mainline_review, weekly_review | — | — |
| `direction_stage_daily` | 1,083 | 2026-12-04 | `active_directions.py`, `direction_snapshot.py` | `key_stock_rotation.py`, `council_vs_research.py`, `opportunity_audit_job.py` +3 | `query_direction_stage` |  | mainline_review | — | — |
| `disclosure_date` | 22,187 | 2026-12-01 18:10:19 | `disclosure_date.py` | `seed_constant_registry.py`, `b6f_pg_earn.py`, `hard_facts.py` +4 | — | 📦 | — | — | 2 |
| `dividend_events` | 81,939 | 2026-12-03 | — | `evidence_pack.py`, `exright_shift.py`, `ignition_watch_materialize.py` +6 | `query_dividend_events` | 📦 | — | — | — |
| `driver_board_lifecycle_daily` | 24,325 | 2026-12-03 | `driver_board_lifecycle_job.py` | `seed_constant_registry.py`, `board_lifecycle.py` | `record_decision` |  | _shared, commodity_deep, commodity_screen | — | 19 |
| `early_footprint_scores` | 65,907 | — | `early_footprint_scores.py` | `seed_constant_registry.py`, `seed_weight_groups_registry.py`, `weight_ablation_job.py` +1 | `get_early_footprint`, `query_early_footprint` |  | industry_chain_research, weekly_review | — | — |
| `earnings_express` | 98 | 2026-11-06 | — | `b6f_pg_earn.py`, `four_price_readings.py`, `consensus_forward.py` +3 | `query_earnings_express` | 📦 | weekly_review | — | 2 |
| `earnings_forecast` | 2,085 | 2026-12-02 17:00:08 | `ifind_earnings_forecast.py` | `seed_constant_registry.py`, `b6f_pg_earn.py`, `four_price_readings.py` +8 | `query_earnings_forecast` | 📦 | — | — | 2 |
| `emergent_candidates_daily` | 113 | 2026-12-03 | `emergent_candidates.py`, `market_state.py` | `line_seats.py`, `seed_constant_registry.py`, `line_leader_ruling.py` +5 | — | 📦 | mainline_review | — | — |
| `env_gear_daily` | 73 | 2026-12-03 | `env_gear_store.py` | `env_gear_fast_lane_replay.py`, `seed_constant_registry.py`, `rolling_thresholds.py` +19 | `desk_act`, `query_battle_plan`, `query_weekly_readings` |  | _shared, daily_council, endgame_plan | 1 | 5 |
| `env_intraday_state` | 40 | 2026-12-04 | `env_gear_store.py` | `backfill_sentiment_phase_dec330.py`, `battle_plan.py`, `desk_act.py` +11 | `desk_act`, `query_battle_plan` |  | _shared, daily_council, endgame_plan | — | 4 |
| `eps_shadow_ledger` | 296 | 2026-11-30 18:12:00 | `eps_shadow_ledger.py` | — | — |  | _shared, weekly_review | — | — |
| ⚪ `etf_basket_daily` | 98,946 | 2026-12-04 | — | `chip_persona.py`, `game_state.py` | — |  | — | — | — |
| `etf_daily_quotes` | 1,180,997 | 2026-12-03 | `etf_daily_quotes.py` | `repair_voided_fill_ledger.py`, `desk_act.py`, `desk_floors.py` +10 | `desk_act`, `manage_trigger`, `query_battle_plan` | 📦 | _shared, commodity_deep, commodity_screen | — | 20 |
| `etf_fund_daily` | 888,495 | 2026-12-03 | `ifind_etf_fund.py` | `env_gear_replay.py`, `env_gear_fast_lane_replay.py`, `replay_gate.py` +14 | `query_etf_fund_daily`, `query_weekly_readings` |  | weekly_review | — | 1 |
| `etf_quote_daily` | 3,855 | 2026-12-03 | `etf_quote_fetch.py` | `rd_e2_backfill.py`, `b6j_dh_pg1.py`, `b6j_dh_pg2.py` +4 | — | 📦 | — | — | 1 |
| `event_calendar` | 72 | 2026-12-02 08:25:01 | `event_calendar.py` | `seed_constant_registry.py`, `chain_night_pages.py`, `event_calendar_machine.py` +4 | `query_event_calendar` |  | mainline_review | — | — |
| `event_inbox` | 1,504 | 2026-12-04 | `close_trigger.py`, `event_sentinel.py` | `desk_events.py`, `builders.py`, `seed_constant_registry.py` +7 | `query_event_inbox`, `query_pending_rulings` |  | _shared, daily_council, endgame_plan | — | 2 |
| `evidence_pack_daily` | 37,331 | 2026-12-03 | `evidence_pack.py` | `collect_expected_set_baseline.py`, `announcement_job.py`, `evidence_pack_render.py` +1 | — | 📦 | — | — | 1 |
| `evidence_pack_manifest` | 99 | 2026-12-03 | `evidence_pack.py` | `seed_wiring_registry.py`, `evidence_pack_render.py`, `ops_digest.py` | — | 📦 | — | — | — |
| `exchange_alert_daily` | 4,357 | 2026-12-04 | — | `seed_constant_registry.py`, `hard_facts.py`, `evidence_pack.py` +5 | `query_stock_dimensions` | 📦 | industry_chain_research, mainline_review | — | — |
| `exit_quality_daily` | 466 | 2026-12-04 16:10:00 | `exit_quality.py` | `seed_constant_registry.py`, `b6h_pg.py`, `b6h_pg2.py` +8 | `get_holding`, `get_holdings_summary`, `list_active_holdings` | 📦 | _shared, commodity_deep, commodity_screen | — | 21 |
| ⚪ `external_link_daily` | 153,450 | — | `external_map.py` | `scorecards_cards.py` | — |  | — | — | — |
| ⚪ `fact_disputes` | 0 | — | `fact_disputes.py` | — | — |  | — | — | — |
| ⚪ `fact_polarity_rulings` | 38 | — | `catalyst_disposals.py` | `holding_readings.py`, `book_basis.py`, `readiness_sentinel_job.py` | — |  | — | — | — |
| `financial_statements` | 104,209 | 2026-12-02 17:00:14 | `backfill_balance_sheet.py`, `backfill_financial_capex.py` | `seed_constant_registry.py`, `seed_constant_registry_v6a.py`, `b6f_pg_earn.py` +14 | `query_financial_statements`, `query_form_base_rate`, `record_decision` | 📦 | _shared, commodity_deep, commodity_screen | — | 21 |
| `forward_calibration_daily` | 24,455 | — | `forward_calibration_job.py` | `seed_constant_registry.py` | — |  | _shared, endgame_plan | — | 7 |
| ⚪ `forward_returns_daily` | 278,388 | 2026-12-03 | `forward_returns.py` | `seed_constant_registry.py`, `fill_facts.py`, `desk_selfcheck.py` +5 | — |  | — | — | — |
| `fund_portfolio_quarterly` | 1,852,978 | 20261027 | — | `b6g_pg.py`, `b6g_pg2.py`, `fund_portfolio.py` +2 | `query_fund_crowding` |  | daily_council | — | 2 |
| `fund_sector_allocation_quarterly` | 93 | 20260930 | `fund_sector_allocation.py` | `seed_constant_registry.py`, `sector_accumulation.py`, `query_intraday.py` | `query_fund_crowding` |  | daily_council | — | 2 |
| `futures_basis_daily` | 9,449 | 2026-12-03 | `backfill_dec070_p1234.py` | `b6k_cf_pg1.py`, `b6k_cf_pg2.py`, `evidence_pack_render.py` +2 | `get_basis_anomaly_check`, `get_cftc_cot`, `get_czce_position_rank` | 📦 | commodity_deep, commodity_screen, daily_council | — | 2 |
| `futures_daily_archive` | 24,604 | 2026-12-04 | `backfill_futures_daily.py`, `index_futures_basis.py` | `b6k_cf_pg1.py`, `b6k_cf_pg2.py`, `b6k_cf_pg3.py` +4 | `query_futures_daily` | 📦 | — | — | 2 |
| `futures_news_archive` | 1,662 | 2026-10-13 20:16:15 | — | `external_markets.py`, `futures_market.py` | `get_futures_news_archive` |  | — | — | 2 |
| `futures_position_rank_archive` | 654,438 | 2026-10-13 | `commodity_futures_archive.py` | `backfill_cffex_position_rank.py`, `b6k_cf_pg1.py`, `b6k_cf_pg2.py` +2 | `get_position_rank_history` |  | — | — | 2 |
| `futures_quotes_archive` | 1,200 | 2026-10-13 16:55:31 | — | `external_markets.py`, `futures_market.py` | `get_futures_quotes_archive` |  | — | — | 2 |
| ⚪ `ggt_top10_daily` | 140 | 2026-06-22 | — | — | — |  | — | — | — |
| ⚪ `handoff_registry` | 22 | 2026-11-24 01:28:46 | `seed_handoff_registry.py`, `handoff_registry.py` | `handoff_check_job.py` | — |  | — | — | — |
| `hard_facts` | 15,109 | 2026-12-04 07:10:00 | `hard_facts.py` | `seed_constant_registry.py`, `holding_readings.py`, `book_basis.py` +8 | `desk_act`, `query_redflags`, `record_line_ruling` |  | _shared, daily_council, endgame_plan | — | 4 |
| `hog_inventory_monthly` | 244 | 2026-09-10 21:25:45 | `backfill_dec070_p1234.py` | `b6k_cf_pg1.py`, `b6k_cf_pg2.py`, `query_intraday.py` | `query_hog_inventory` |  | lh_pig_deep | — | 2 |
| `holder_trade` | 7,858 | 2026-12-04 17:21:43 | — | `seed_constant_registry.py`, `seed_constant_registry_v6a.py`, `b6g_pg.py` +7 | `query_holder_trade` | 📦 | — | — | 3 |
| `holder_transfer_events` | 750 | 2026-12-03 | `holder_transfer_scan.py` | `governance_pg.py`, `hard_facts.py`, `evidence_pack_render.py` +1 | `get_holder_transfers` | 📦 | — | — | 1 |
| ⚪ `holding_basket` | 1 | 2026-12-04 05:59:07 | `holding_basket.py` | `trade_ruler.py` | — |  | — | — | — |
| ⚪ `holding_basket_daily` | 1 | 2026-12-03 | `holding_basket.py` | — | — |  | — | — | — |
| `holding_cycles` | 41 | — | `backfill_holding_cycles_horizon.py`, `dec173_backfill_holdings_ledger.py` | `c_round_closeout_check.py`, `rd_e2_backfill.py`, `seed_constant_registry.py` +7 | `get_holding`, `get_holdings_summary`, `list_active_holdings` |  | _shared, commodity_deep, commodity_screen | — | 10 |
| ⚪ `holding_expect_settlement` | 30 | — | `expect_settlement.py` | `seed_constant_registry.py`, `load.py`, `dash_endgame_data.py` +1 | — |  | — | — | — |
| ⚪ `holding_next_day_expect` | 4 | 2026-11-30 11:24:05 | `expect_settlement.py` | `load.py`, `night_base_map.py` | — |  | — | — | — |
| ⚪ `holding_readings_tick` | 476 | 2026-12-04 | `holding_readings.py` | `seed_constant_registry.py`, `load.py`, `dash_endgame_data.py` | — |  | — | — | — |
| `holding_thesis` | 19 | 2026-11-30 11:24:07 | `dec173_backfill_thesis_kill_state.py`, `holding_divergence.py` | `d_round_candidate_pool_fixups.py`, `execution_book.py`, `hold_terminal.py` +12 | `list_holding_theses`, `query_pending_rulings`, `record_execution` |  | _shared, daily_council, endgame_plan | — | 6 |
| `holdings` | 37 | — | `c_round_prod_fixups.py`, `dec173_backfill_holdings_ledger.py` | `backfill_top_10_shareholders.py`, `c_round_closeout_check.py`, `d_round_candidate_pool_fixups.py` +102 | `desk_act`, `get_cls_telegraph`, `get_holding` | 📦 | _shared, commodity_deep, commodity_screen | 1 | 21 |
| `holdings_eod_snapshot` | 147 | 2026-12-03 | `holdings_snapshot.py` | `exposure_series.py`, `dash_endgame_data.py` | `query_exposure_series` |  | weekly_review | — | — |
| `hot_keywords_daily` | 11,387 | 2026-12-03 | `game_state.py` | `consensus_job.py`, `game_state.py`, `sector_accumulation.py` +1 | `query_hot_keywords` |  | — | — | 5 |
| `hot_money_detail` | 4,319 | 2026-12-03 | — | `cycle_readings.py`, `hot_money.py`, `lhb_pg.py` +10 | `query_hot_money_detail`, `query_hot_money_list`, `query_lhb_inst_detail` | 📦 | mainline_review | — | 6 |
| `hot_money_detail_ts` | 231,724 | 2026-12-03 | — | `b10_hm_pg_ts_winrate.py`, `cycle_readings.py`, `hot_money.py` +9 | `query_hot_money_detail`, `query_lhb_inst_detail`, `query_stock_dimensions` | 📦 | industry_chain_research, mainline_review | — | 6 |
| `hot_rank_daily` | 580,503 | 2026-12-04 | — | `b6i_mi_pg_hot.py`, `cycle_readings.py`, `chip_persona.py` +6 | `query_hot_rank` | 📦 | — | — | 8 |
| `hot_rank_em_daily` | 22,752 | 2026-12-04 | `em_hot_rank.py` | `cycle_readings.py`, `evidence_pack.py` | — | 📦 | — | — | 1 |
| ⚪ `ifind_ah_premium_daily` | 0 | — | — | — | — |  | — | — | — |
| `ifind_individual_capital_flow_daily` | 772,023 | 2026-12-03 | `ifind_capflow.py` | `seed_constant_registry.py`, `b6i_ms_pg.py`, `cycle_readings.py` +12 | `get_main_capital_flow`, `query_individual_capital_flow`, `query_redflags` | 📦 | daily_council, endgame_plan | — | 6 |
| ⚪ `ifind_industry_index_history` | 0 | — | — | — | — |  | — | — | — |
| ⚪ `ifind_small_cap_ranking_daily` | 710,579 | 2026-12-04 | — | `query_intraday.py` | `query_small_cap_ranking` |  | — | — | — |
| ⚪ `ifind_wc_call_daily` | 1,123 | — | `ifind_http.py` | `ops_digest_desk.py`, `p0_now.py` | — |  | — | — | — |
| `ignition_cluster_leads` | 21,996 | 2026-12-03 | `ignition_cluster_leads.py` | `seed_constant_registry.py`, `evidence_pack.py`, `evidence_pack_render.py` | — | 📦 | mainline_review | — | 1 |
| `ignition_evidence_ledger` | 8,899 | 2026-12-03 | `ignition_evidence_ledger.py` | `emergent_candidates.py`, `holdings_read.py` | `query_evidence_kind_ledger` |  | weekly_review | — | — |
| `index_futures_basis_daily` | 1,849 | 2026-12-03 | `index_futures_basis.py` | `b6k_cf_pg1.py`, `b6k_cf_pg2.py`, `market_dims.py` +1 | `get_index_futures_basis` |  | — | — | 2 |
| ⚪ `index_membership_monthly` | 3,700 | — | `index_membership.py` | — | — |  | — | — | — |
| ⚪ `index_option_iv_daily` | 2,901 | 2026-12-03 | `index_option_iv.py` | `rd_e2_backfill.py`, `rolling_thresholds.py`, `market_dims.py` +2 | — |  | — | — | — |
| `index_valuation_daily` | 7,789 | 2026-12-04 | `ifind_sw_index.py` | `env_gear_replay.py`, `env_gear_fast_lane_replay.py`, `replay_gate.py` +4 | `query_index_valuation` |  | — | — | 4 |
| `industry_flow_history` | 76,372 | 2026-12-03 | `ifind_capflow.py` | `seed_constant_registry.py`, `seed_constant_registry_v6a.py`, `evidence_pack_render.py` +1 | `query_industry_flow` | 📦 | _shared, industry_chain_research, weekly_review | — | 2 |
| `insider_trades_history` | 153,713 | 2026-12-04 17:43:15 | `backfill_dec070_p0.py`, `intel_jobs.py` | `probe_insider_disposal_forward.py`, `b6g_pg.py`, `governance_pg.py` +4 | `get_insider_trades`, `query_insider_trades` | 📦 | — | — | 4 |
| `institution_survey` | 129,899 | 2026-12-03 18:32:10 | — | `pre_ignition_footprint_baserate.py`, `seed_constant_registry.py`, `cycle_readings.py` +8 | `query_institution_survey` | 📦 | industry_chain_research | — | 2 |
| `intraday_analysis` | 75,463 | 2026-12-04 | `attention_budget.py`, `broad_pulse.py` | `backfill_st_limit_rule_20260706.py`, `check_scheduler_alive.py`, `desk_events.py` +52 | `desk_act`, `get_intraday_analysis`, `manage_trigger` | 📦 | _shared, commodity_deep, commodity_screen | — | 21 |
| `intraday_bars_daily` | 51,751,084 | 2026-12-04 | `intraday_bars_archive.py` | `audit_intraday_bars_integrity.py`, `backfill_st_limit_rule_20260706.py`, `endgame_pm_backtest.py` +33 | `get_stock_intraday`, `query_exit_quality`, `query_intraday_path` | 📦 | _shared, endgame_plan, weekly_review | — | 4 |
| `intraday_readings_5min` | 98,282 | 2026-12-04 | `intraday_readings.py` | `backfill_st_limit_rule_20260706.py`, `review_shadow_t.py`, `seed_constant_registry.py` +15 | `get_large_order_tick`, `query_intraday_readings` |  | daily_council, endgame_plan | — | 6 |
| `investor_qa` | 37,743 | 2026-12-03 22:44:54 | — | `investor_qa.py`, `night_chain_jobs.py`, `query_intraday.py` | `query_investor_qa` |  | _shared, daily_council | — | 1 |
| ⚪ `job_run_receipts` | 39,201 | — | `job_receipts.py` | `seed_constant_registry.py`, `desk_face_cards.py`, `job_fail_streak.py` +3 | — |  | — | — | — |
| ⚪ `large_order_flow_5m` | 718,445 | 2026-12-04 | `large_order_flow.py` | — | — |  | — | — | — |
| ⚪ `ledger_row_versions` | 5,064 | 2026-12-04 | `ledger_versions.py` | `env_gear_store.py`, `theme_cluster.py`, `lines.py` +3 | — |  | — | — | — |
| `lhb_inst` | 93,932 | 2026-12-03 | — | `rebuild_actions_from_lhb_inst.py`, `seed_constant_registry.py`, `cycle_readings.py` +13 | `query_lhb_inst_detail` | 📦 | mainline_review | — | 7 |
| `lhb_list` | 9,373 | 2026-12-03 | `tushare_lhb.py` | `cycle_readings.py`, `candidate_pool.py`, `lhb_pg.py` +11 | `get_lhb_detail`, `query_hot_money_detail`, `query_lhb_inst_detail` | 📦 | industry_chain_research, mainline_review | — | 8 |
| `limit_cpt_daily` | 14,160 | 2026-12-04 | `ifind_limit_pool.py` | `limit_list.py`, `market_mainline_daily.py`, `sector_state.py` +1 | `query_limit_cpt_daily` |  | — | — | 3 |
| `limit_list_daily` | 94,685 | 2026-12-04 | `ifind_limit_pool.py`, `limit_open_times_check.py` | `backfill_main_driver.py`, `backfill_phase_history.py`, `backfill_sentiment_phase_dec330.py` +68 | `get_board_trade`, `query_cluster_phase_overrides`, `query_limit_list_daily` | 📦 | _shared, commodity_deep, commodity_screen | — | 19 |
| `limit_list_ths_daily` | 57,435 | 2026-12-04 | — | `ifind_limit_pool.py`, `ops_digest.py`, `tushare_dimensions.py` | `get_board_trade` |  | endgame_plan | — | 2 |
| ⚪ `line_auction_confirm_daily` | 19 | 2026-11-23 | — | `seed_constant_registry.py` | — |  | — | — | — |
| `line_leader_ruling` | 91 | 2026-11-27 | `line_leader_ruling.py`, `market_state.py` | `ths_boards.py`, `line_burst.py`, `chain_night_pages.py` +6 | — | 📦 | — | — | — |
| `line_member_tick` | 203,975 | 2026-12-04 | `member_entry_fit.py`, `member_facts.py` | `seed_constant_registry.py`, `holding_readings.py`, `rolling_thresholds.py` +31 | `query_object_card`, `record_battle_plan`, `record_line_ruling` |  | _shared, daily_council, endgame_plan | 1 | 4 |
| `line_state_ruling` | 3 | 2026-11-27 | `line_state_ruling.py` | `seed_constant_registry.py`, `dash_endgame_data.py`, `scorecards_cards.py` | `query_scorecards`, `record_line_ruling` |  | _shared, endgame_plan, mainline_review | — | 2 |
| `line_tick_5min` | 31,196 | 2026-12-04 | `line_facts.py` | `seed_constant_registry.py`, `holding_readings.py`, `mainline_degree.py` +34 | `desk_act`, `manage_trigger`, `query_battle_plan` |  | _shared, daily_council, endgame_plan | 1 | 6 |
| `macro_leverage_yearly` | 87 | 2026-12-02 05:10:00 | `macro_leverage_edb.py` | `query_intraday.py` | `query_macro_leverage` |  | — | — | 1 |
| `main_business_segment` | 405,925 | 2026-12-04 17:21:07 | — | `b6g_pg.py`, `b6g_pg2.py`, `main_business.py` +3 | `get_company_profile`, `query_main_business_segment` |  | _shared | — | 3 |
| `mainline_member_ledger` | 4,855 | 2026-12-04 | `payoff_ledger.py` | `tushare_backup.py`, `holdings_read.py` | `query_member_ledger` |  | weekly_review | — | 1 |
| `mainline_scout_ledger` | 1,545 | 2026-11-30 00:31:17 | `mainline_scout.py` | `seed_wiring_registry.py`, `evidence_pack_render.py`, `holdings_read.py` +1 | `query_scout_ledger`, `record_scout_eval` | 📦 | industry_chain_research, mainline_review, weekly_review | — | 2 |
| `margin_detail_daily` | 2,348,981 | 2026-12-03 | `ifind_margin.py` | `probe_margin_kill_beta_neutral.py`, `b6j_dh_pg1.py`, `b6j_dh_pg2.py` +10 | `query_margin` | 📦 | — | — | 5 |
| `margin_summary_daily` | 1,676 | 2026-12-03 | `ifind_margin.py` | `env_gear_replay.py`, `env_gear_fast_lane_replay.py`, `replay_gate.py` +12 | `query_margin` |  | — | — | 5 |
| `market_capital_flow_daily` | 145 | 2026-12-03 | `ifind_capflow.py` | `market_capital_flow.py`, `intel_jobs.py`, `two_source_parity.py` +1 | `query_market_capital_flow` |  | — | — | 1 |
| ⚪ `market_dims_daily` | 4,550 | 2026-12-03 | `market_dims.py` | `mainline_degree.py`, `playbook.py`, `holdings_read.py` | `query_market_dims` |  | — | — | — |
| ⚪ `market_flow_dc_daily` | 51 | 2026-12-04 | — | `two_source_parity.py` | — |  | — | — | — |
| `market_fuse_daily` | 165 | 2026-12-04 | `market_fuse.py` | `auction_trigger.py`, `close_trigger.py`, `evidence_pack.py` | — | 📦 | endgame_plan | — | 1 |
| `market_game_state_daily` | 166 | 2026-12-03 | `game_state.py` | `seed_constant_registry.py`, `style_headwind.py`, `evidence_pack_render.py` +5 | `query_market_game_state` | 📦 | — | — | 2 |
| 🔴 `market_game_state_versions` | 0 | — | `game_state.py` | — | — |  | — | — | — |
| `market_mainline_daily` | 1,743 | 2026-12-04 | `market_mainline_daily.py` | `backfill_sentiment_phase_dec330.py`, `court_prerank_backtest.py`, `endgame_pm_backtest.py` +52 | `query_cluster_phase_overrides`, `query_line_attribution`, `query_redflags` | 📦 | _shared, commodity_deep, commodity_screen | — | 19 |
| ⚪ `market_mainline_degree` | 74 | 2026-12-04 | `mainline_degree.py` | `seed_constant_registry.py`, `scorecards_cards.py`, `trade_ruler.py` | — |  | — | — | — |
| `market_snapshot_5min` | 2,508,452 | 2026-12-04 | `market_snapshot.py` | `seed_constant_registry.py`, `holding_readings.py`, `rolling_thresholds.py` +18 | `record_battle_plan` |  | _shared, daily_council, mainline_review | 1 | — |
| `market_state_daily` | 17 | 2026-12-03 | `market_state.py` | `rd_e2_backfill.py`, `seed_constant_registry.py`, `battle_plan.py` +7 | `query_battle_plan`, `record_market_state_ruling` | 📦 | _shared, daily_council, endgame_plan | — | 4 |
| ⚪ `mcp_tool_probe_log` | 233 | — | `prune_stale_mcp_probe_rows.py`, `mcp_tool_probe.py` | `ops_digest.py` | — |  | — | — | — |
| `mechanical_precheck_daily` | 12,226 | 2026-12-04 | `mechanical_precheck.py` | `seed_constant_registry.py`, `b6i_cm_pg.py`, `hold_terminal.py` +11 | `query_pending_rulings` | 📦 | _shared, daily_council, endgame_plan | — | 2 |
| ⚪ `micro_proxy_snapshot` | 2,000 | 2026-12-01 | `micro_proxy.py` | `chip_persona.py`, `market_fuse.py` | — |  | — | — | — |
| `moneyflow_l2_daily` | 8,915,100 | 2026-12-04 | — | `seed_constant_registry.py`, `evidence_pack.py`, `game_state.py` +2 | `query_stock_dimensions` | 📦 | industry_chain_research, mainline_review | — | 2 |
| `nav_eod_snapshot` | 199 | 2026-12-03 | `repair_voided_fill_ledger.py`, `holdings_snapshot.py` | `replay_stop.py`, `exposure_series.py`, `desk_face_cards.py` +1 | `query_exposure_series` |  | daily_council, weekly_review | — | — |
| `night_chain_runs` | 461 | 2026-11-30 15:30:00 | `night_chain_runs.py` | `pending_rulings.py`, `alerts.py`, `night_chain_status.py` | — |  | weekly_review | — | — |
| `object_card_night` | 1,377 | — | `object_cards.py` | `seed_constant_registry.py`, `card_judgement.py`, `catalyst_disposals.py` +7 | `query_object_card`, `record_card_judgement` |  | daily_council, endgame_plan, mainline_review | — | 2 |
| `object_rejudge_facts` | 52 | 2026-11-30 | `line_state_ruling.py` | — | `record_line_ruling` |  | _shared, endgame_plan, mainline_review | — | 2 |
| `object_role_ruling` | 0 | — | `line_state_ruling.py` | `dash_endgame_data.py`, `scorecards_cards.py` | `query_scorecards`, `record_line_ruling` |  | _shared, endgame_plan, mainline_review | — | 2 |
| `opportunity_audit_daily` | 11,989 | 2026-12-04 | `opportunity_audit_job.py` | `seed_constant_registry.py`, `b6h_pg2.py` | — |  | weekly_review | — | 1 |
| `opportunity_baseline_daily` | 784 | 2026-12-04 | `opportunity_ledger.py` | `rd_e2_backfill.py`, `weekly_readings.py`, `dash_endgame_data.py` +3 | `query_weekly_readings` |  | daily_council, weekly_review | — | — |
| `opportunity_class_build_daily` | 70 | 2026-12-04 | `opportunity_ledger_classes.py` | `close_page_ledger.py`, `unanswered_in_view.py` | — |  | weekly_review | — | — |
| `opportunity_ledger_daily` | 4,166 | 2026-12-04 | `opportunity_ledger.py` | `rd_e2_backfill.py`, `seed_constant_registry.py`, `weekly_readings.py` +7 | `query_weekly_readings` |  | daily_council, night_chain_trunk, weekly_review | — | — |
| ⚪ `ops_pause` | 5 | 2026-10-29 04:30:01 | `ops_pause.py` | `ops_pause.py`, `ops_digest.py`, `p0_now.py` | — |  | — | — | — |
| 🔴 `option_contract_daily` | 91,956 | 2026-10-13 | — | — | — |  | — | — | — |
| `overnight_fact_list` | 456 | 2026-12-04 | `catalyst_disposals.py` | `load.py`, `night_base_map.py`, `readiness_sentinel_job.py` | — |  | overnight_sentinel | — | — |
| ⚪ `path_base_rate_daily` | 70,993 | — | `path_base_rate.py` | `holdings_read.py` | `query_path_base_rate` |  | — | — | — |
| `pending_work` | 1,391 | 2026-12-03 21:53:19 | `c_round_prod_fixups.py`, `register_first_use_points.py` | `audit_meta_files.py`, `code_handoff_scan.py`, `data_vitals.py` +6 | `manage_pending_work`, `query_pending_work` |  | _shared, daily_council, industry_chain_research | — | 9 |
| `playbook_outcomes` | 1,084 | 2026-12-03 19:10:00 | `retire_legacy_triggers.py`, `close_trigger.py` | `probe_ev_term_discrimination.py`, `b6h_pg.py`, `b6h_pg2.py` +3 | `get_holding`, `get_holdings_summary`, `list_active_holdings` |  | _shared, commodity_deep, commodity_screen | — | 10 |
| `playbook_row_settlement` | 216 | — | `playbook.py` | `scorecards_cards.py` | — |  | weekly_review | — | — |
| ⚪ `playbook_versions` | 10 | — | `playbook.py` | `dash_endgame_data.py`, `final_pages_data.py`, `night_base_map.py` +4 | — |  | — | — | — |
| ⚪ `pledge_holder_latest` | 6,478 | 2026-12-04 17:35:00 | `tushare_pledge_holder.py` | `hard_facts.py`, `redflag_daily.py` | — |  | — | — | — |
| `pledge_stat_weekly` | 37,838 | 2026-11-30 19:40:06 | — | `seed_constant_registry.py`, `seed_constant_registry_v6a.py`, `b6g_pg.py` +5 | — | 📦 | — | — | 2 |
| `reading_usage_ledger` | 100 | 2026-11-30 | `reading_usage.py` | `seed_constant_registry.py`, `weekly_readings.py`, `ops_digest.py` | `query_weekly_readings` |  | weekly_review | — | — |
| `recommendation_outcomes` | 203 | 2026-11-17 | — | `reflections.py` | `record_reflection` |  | _shared, daily_council, weekly_review | — | 3 |
| `redflag_daily` | 6,133,341 | — | `purge_prod_test_stock_row_490.py`, `redflag_daily.py` | `backfill_st_limit_rule_20260706.py`, `redflag_gate.py`, `f0_nomination.py` +4 | `query_pending_rulings`, `query_redflags` |  | _shared, daily_council, endgame_plan | — | 6 |
| `reflections` | 746 | 2026-11-30 19:25:00 | `reflections.py`, `intel_jobs.py` | `evidence_pack.py`, `query_decisions.py` | `query_reflections`, `record_reflection` | 📦 | _shared, daily_council, weekly_review | — | 3 |
| ⚪ `reg_line_backdrop` | 3 | — | `reg_line.py` | — | — |  | — | — | — |
| `reg_line_evidence` | 16,394 | 2026-12-04 | `reg_line.py` | `desk_events.py`, `book_basis.py`, `initiative_wake.py` +3 | `query_reg_line` |  | — | — | 1 |
| `regime_context` | 127 | 2026-12-04 | `regime_context.py` | `b6j_dh_pg1.py`, `b6j_dh_pg2.py`, `final_dashboard_data.py` +3 | `query_regime_context` | 📦 | industry_chain_research | — | 4 |
| `repurchase_announcements` | 6,805 | 2026-12-04 17:21:42 | — | `seed_constant_registry.py`, `b6g_pg.py`, `governance_pg.py` +5 | `query_repurchase` | 📦 | — | — | 2 |
| `research_call_ledger` | 828 | 2026-11-30 19:06:00 | `research_call_ledger.py` | `seed_constant_registry.py`, `holdings_read.py`, `ledger_read.py` | `query_research_scorecard` |  | industry_chain_research, mainline_review, weekly_review | — | 1 |
| `research_reports` | 18,593 | 2026-12-03 21:30:02 | `intel_jobs.py` | `update_consensus_tracking.py`, `seed_constant_registry.py`, `b6g_pg.py` +9 | `query_research_reports` |  | daily_council, industry_chain_research | — | 3 |
| ⚪ `rolling_threshold_daily` | 10,158 | — | `rolling_thresholds.py` | `seed_constant_registry.py` | — |  | — | — | — |
| `rule_budget_snapshot` | 373 | — | `rule_budget.py` | `query_intraday.py` | `query_rule_budget` |  | _shared, weekly_review | — | 1 |
| `rule_registry` | 0 | — | — | — | — |  | system_maintenance | — | — |
| ⚪ `ruler_event_daily` | 999 | 2026-12-04 | `scorecards_job.py` | `rd_e2_backfill.py`, `seed_constant_registry.py`, `scorecards_cards.py` | — |  | — | — | — |
| `ruler_scorecard_daily` | 90 | — | `scorecards_job.py` | `rd_e2_backfill.py`, `scorecard_pages.py`, `scorecards_cards.py` | `query_scorecards` |  | weekly_review | — | — |
| `ruling_judgement_daily` | 1,214 | 2026-11-30 | `scorecards_cards.py` | `seed_constant_registry.py` | `query_scorecards` |  | weekly_review | — | — |
| `scorecard_cells_daily` | 1,848 | — | `scorecards_cards.py` | `scorecards_job.py` | `query_scorecards` |  | weekly_review | — | — |
| `seasoned_offering` | 1,248 | 2026-12-04 17:21:54 | — | `evidence_pack.py`, `game_state.py` | `query_stock_dimensions` | 📦 | industry_chain_research, mainline_review | — | — |
| `seat_tags` | 6 | 2026-08-01 17:17:46 | — | `seed_constant_registry.py`, `pending_rulings.py`, `chip_persona.py` +1 | — | 📦 | — | — | — |
| `seats` | 4,720 | — | `lhb_writer.py`, `traders.py` | `rebuild_actions_from_lhb_inst.py`, `actions.py`, `chip_persona.py` +2 | `get_cohort_history`, `get_top_tier_list`, `get_trader_profile` |  | — | — | 2 |
| ⚪ `sector_accumulation_daily` | 27,968 | 2026-12-03 | `sector_accumulation.py` | `seed_constant_registry.py`, `ops_digest.py` | — |  | — | — | — |
| `sector_state_daily` | 43,976 | 2026-12-03 | `sector_state.py` | `m3_sector_accumulation_replay.py`, `research_dimensions.py`, `emergent_candidates.py` +5 | `query_sector_radar` | 📦 | industry_chain_research, mainline_review | — | — |
| `sector_taxonomy_map` | 736 | — | `sector_taxonomy.py` | `seed_constant_registry.py`, `evidence_pack_render.py`, `ops_digest.py` +2 | `rule_sector_taxonomy` | 📦 | industry_chain_research, mainline_review | — | — |
| ⚪ `seesaw_pairs_daily` | 600 | 2026-12-03 | `seesaw_pairs.py` | `seed_constant_registry.py`, `line_facts.py`, `market_break_jobs.py` +2 | — |  | — | — | — |
| `sentiment_phase_daily` | 967 | 2026-12-04 | `backfill_phase_history.py`, `sentiment_phase.py` | `backfill_sentiment_phase_dec330.py`, `seed_constant_registry.py`, `verify_dec199_day1.py` +16 | `query_sentiment_phase`, `record_decision`, `record_market_state_ruling` | 📦 | _shared, commodity_deep, commodity_screen | — | 19 |
| `shadow_t_regime_daily` | 45 | 2026-12-04 | `shadow_t.py` | `seed_constant_registry.py`, `tactic_digest.py` | — |  | — | — | 1 |
| `shadow_t_signals` | 95 | 2026-12-03 | `shadow_t.py` | `review_shadow_t.py`, `seed_constant_registry.py`, `tactic_digest.py` | — |  | — | — | 1 |
| `share_float_unlock` | 868,696 | 2026-12-04 17:21:37 | `backfill_share_float.py` | `seed_constant_registry.py`, `seed_constant_registry_v6a.py`, `hard_facts.py` +8 | `query_share_float_unlock` | 📦 | — | — | 1 |
| `share_pledge_history` | 3,664,001 | 2026-11-29 | `backfill_dec070_p0.py`, `intel_jobs.py` | `query_intraday.py` | `query_share_pledge` |  | — | — | 3 |
| `shareholders_history` | 51,334 | 2026-12-04 | `backfill_shareholders.py`, `backfill_top_10_shareholders.py` | `pre_ignition_footprint_baserate.py`, `b6g_pg.py`, `b6g_pg2.py` +15 | `query_shareholders_history` | 📦 | — | — | 3 |
| `shortlist_daily` | 23,717 | 2026-12-03 | `shortlist.py` | `backfill_shortlist_nontrading_tn.py`, `backfill_st_limit_rule_20260706.py`, `seed_constant_registry.py` +15 | — | 📦 | — | — | — |
| ⚪ `southbound_cum_backfill_bak_20260719` | 2,672 | 2026-07-16 | — | — | — |  | — | — | — |
| `southbound_flow_daily` | 2,765 | 2026-12-03 | `backfill_dec070_p0.py`, `intel_jobs.py` | `b6i_cm_pg.py`, `b6i_cm_sb5.py`, `b6i_mi_pg_sb.py` +2 | `query_southbound_flow` |  | — | — | 3 |
| ⚪ `stk_account_weekly` | 192 | — | — | — | — |  | — | — | — |
| `stk_limit_daily` | 800,649 | 2026-12-04 | — | `backfill_st_limit_rule_20260706.py`, `synth_snapshot_from_1min.py`, `forward_returns.py` +12 | `query_limit_daily`, `query_weekly_readings` | 📦 | weekly_review | — | 1 |
| `stk_managers_roster` | 128,265 | 20261203 | — | `query_intraday.py` | `query_managers_roster` |  | — | — | 2 |
| `stk_surv_records` | 164,547 | — | — | `b6g_pg.py`, `b6g_pg2.py`, `cycle_readings.py` +3 | `query_stk_surv` | 📦 | industry_chain_research | — | 2 |
| ⚪ `stock_benchmark_map` | 447 | 2026-09-13 07:30:58 | `benchmark_map_build.py` | `b6i_cm_pg.py` | — |  | — | — | — |
| `stock_consensus_daily` | 681,986 | 2026-12-03 | `consensus_job.py` | `seed_constant_registry.py`, `battle_plan.py`, `desk_quick_review.py` +5 | `query_quick_review`, `record_battle_plan` |  | _shared, daily_council, endgame_plan | 1 | 3 |
| ⚪ `stock_cross_day_daily` | 289,932 | 2026-12-03 | `cross_day_readings.py` | `mainline_degree.py`, `main_driver_job.py` | — |  | — | — | — |
| `stock_game_state_daily` | 50,573 | 2026-12-03 | `backfill_strong_cost_split.py`, `game_state.py` | `backfill_consensus.py`, `seed_constant_registry.py`, `desk_quick_review.py` +23 | `query_game_state`, `query_quick_review` | 📦 | _shared, daily_council, endgame_plan | — | 9 |
| `stock_line_ruling` | 1,211 | 2026-11-30 | `line_ruling.py` | `line_state_ruling.py`, `lines.py`, `dash_endgame_data.py` +5 | `query_cluster_phase_overrides`, `query_line_attribution`, `query_scorecards` |  | _shared, endgame_plan, mainline_review | — | 2 |
| `stock_main_driver_daily` | 424,090 | 2026-12-03 | `main_driver_job.py` | `seed_constant_registry.py`, `main_driver.py`, `board_lifecycle.py` +9 | `query_cluster_phase_overrides`, `query_line_attribution`, `query_quick_review` |  | _shared, commodity_deep, commodity_screen | — | 20 |
| `stock_structure_price` | 248,843 | 2026-12-04 | `backfill_strong_cost_split.py`, `structure_price_job.py` | `desk_act.py`, `desk_quick_review.py`, `cross_day_readings.py` +2 | `query_quick_review` |  | _shared, endgame_plan | — | 3 |
| `stocks` | 5,951 | 2026-12-04 09:05:01 | `audit_write_only_columns.py`, `backfill_stock_meta_tushare.py` | `backfill_audit_opinion.py`, `backfill_st_limit_rule_20260706.py`, `calibrate_radar_thresholds.py` +136 | `desk_act`, `get_ah_premium`, `get_cls_telegraph` | 📦 | _shared, commodity_deep, commodity_screen | — | 21 |
| `sw_industry_daily` | 352,487 | 2026-12-04 | `ifind_sw_index.py` | `backfill_sw_daily_tushare.py`, `env_gear_replay.py`, `env_gear_fast_lane_replay.py` +10 | `query_sw_industry_valuation` | 📦 | — | — | 4 |
| `sw_industry_member` | 5,585 | — | `ifind_sw_index.py` | `backfill_sw_daily_tushare.py`, `style_headwind.py`, `industry.py` +8 | `get_industry_members`, `query_fund_crowding`, `rule_sector_taxonomy` | 📦 | daily_council, mainline_review | — | 3 |
| `swine_spot_archive` | 291 | 2026-10-13 | — | `b6k_cf_pg1.py`, `external_markets.py`, `futures_market.py` | `get_swine_spot_archive` |  | — | — | 2 |
| ⚪ `system_config` | 0 | — | — | — | — |  | — | — | — |
| `t1_gene_daily` | 384,117 | 2026-12-03 | `t1_fast_lane.py` | `backfill_st_limit_rule_20260706.py`, `verify_dec199_day1.py`, `direction_ignition.py` +1 | `query_redflags` | 📦 | daily_council, endgame_plan | — | 2 |
| `t1_qualifier_daily` | 296,062 | 2026-12-04 | `t1_fast_lane.py` | `endgame_pm_backtest.py`, `verify_dec199_day1.py`, `direction_ignition.py` +6 | `query_redflags`, `query_t1_qualifier` | 📦 | daily_council, endgame_plan, industry_chain_research | — | 2 |
| `tdx_board_daily` | 144,093 | 2026-12-03 | — | `research_dimensions.py`, `evidence_pack_render.py`, `query_intraday.py` | `query_tdx_board` | 📦 | industry_chain_research | — | — |
| `tdx_board_index` | 614 | 2026-12-03 | — | `research_dimensions.py`, `sector_taxonomy.py`, `evidence_pack_render.py` +2 | `query_tdx_board`, `rule_sector_taxonomy` | 📦 | industry_chain_research, mainline_review | — | — |
| `tdx_stock_daily` | 9,080,110 | 2026-12-03 | — | `evidence_pack.py`, `large_order_flow.py` | `query_individual_capital_flow`, `query_stock_dimensions` | 📦 | industry_chain_research, mainline_review | — | 6 |
| `tech_factor_daily` | 9,450,385 | 2026-12-03 | — | `seed_constant_registry.py`, `ops_digest.py`, `redflag_daily.py` +1 | `query_stock_dimensions` |  | industry_chain_research, mainline_review | — | — |
| `theme_cluster` | 5 | 2026-11-30 00:32:48 | `theme_cluster.py` | `seed_constant_registry.py` | — |  | mainline_review | — | — |
| ⚪ `theme_cluster_pool` | 84 | 2026-12-01 | `theme_cluster.py` | `seed_constant_registry.py`, `cluster_proposals.py` | — |  | — | — | — |
| ⚪ `theme_cluster_proposal_daily` | 3 | 2026-12-03 | `cluster_proposals.py` | `line_seats.py`, `seed_constant_registry.py`, `theme_cluster.py` +2 | — |  | — | — | — |
| ⚪ `theme_cluster_ruling_log` | 33 | 2026-11-30 00:51:42 | `theme_cluster.py` | `dash_endgame_data.py`, `night_base_map.py`, `scorecards_cards.py` | — |  | — | — | — |
| `ths_concept_daily` | 170,654 | 2026-12-03 | `ifind_boards.py`, `tushare_backup.py` | `backfill_main_driver.py`, `main_driver.py`, `board_movers.py` +9 | `get_board_trade`, `query_industry_index`, `query_theme_index` | 📦 | endgame_plan, weekly_review | — | 3 |
| `ths_concept_index` | 1,148 | — | `concept_taxonomy.py`, `ifind_boards.py` | `backfill_main_driver.py`, `fill_parallel_sector_codes.py`, `m3_sector_accumulation_replay.py` +29 | `get_auction_snapshot`, `get_board_trade`, `get_industry_members` | 📦 | _shared, daily_council, endgame_plan | — | 15 |
| `ths_concept_member` | 94,384 | — | `ifind_boards.py` | `m3_sector_accumulation_replay.py`, `seed_constant_registry.py`, `main_driver.py` +31 | `desk_act`, `get_auction_snapshot`, `get_board_trade` | 📦 | _shared, daily_council, endgame_plan | — | 14 |
| `top10_floatholders_periodic` | 69,170 | 20261113 | — | `cycle_readings.py`, `chip_persona.py`, `evidence_pack.py` +1 | — | 📦 | — | — | 2 |
| ⚪ `top10_holders_periodic` | 14,690 | 20261113 | — | `chip_persona.py` | — |  | — | — | — |
| `trade_calendar` | 970 | 2027-12-31 | `trade_calendar.py` | `backfill_cffex_position_rank.py`, `backfill_main_driver.py`, `backfill_segment_lifecycle.py` +80 | `desk_act`, `get_actual_controller`, `get_ah_premium` | 📦 | _shared, commodity_deep, commodity_screen | 1 | 21 |
| `trade_plans` | 253 | 2026-11-30 | `audit_unwritten_columns.py`, `holding_stops.py` | `d_round_candidate_pool_fixups.py`, `seed_constant_registry.py`, `seed_wiring_registry.py` +27 | `list_trade_plans`, `manage_trigger`, `query_falsifier_scorecard` | 📦 | _shared, commodity_deep, commodity_screen | — | 19 |
| `trade_ruler_daily` | 25 | 2026-12-04 | `trade_ruler.py` | `exit_quality.py`, `scorecards_cards.py` | — |  | weekly_review | — | — |
| `trader_stats_weekly` | 1,120 | — | `trader_stats.py` | `cycle_readings.py`, `evidence_pack.py`, `stock_card_cells.py` | — | 📦 | — | — | 2 |
| `traders` | 54 | 2026-04-27 19:19:06 | `traders.py` | `rebuild_actions_from_lhb_inst.py`, `lhb_writer.py`, `chip_persona.py` +3 | `get_top_tier_list`, `get_trader_profile`, `query_actions_by_scenario` |  | — | — | 3 |
| `trigger_ledger` | 2,042 | — | `holding_stops.py`, `trade_plans.py` | `d_round_candidate_pool_fixups.py`, `gate19_break_replay.py`, `probe_ev_term_discrimination.py` +51 | `desk_act`, `list_trigger_ledger`, `manage_trigger` | 📦 | _shared, commodity_deep, commodity_screen | — | 20 |
| ⚪ `tushare_backup_daily` | 204 | 2026-12-03 | `tushare_backup.py` | `ops_digest.py` | — |  | — | — | — |
| `unanswered_in_view_daily` | 657 | 2026-11-30 | `unanswered_in_view.py` | `dash_endgame_data.py`, `close_page_ledger.py`, `desk_face_cards.py` +2 | — |  | weekly_review | — | — |
| ⚪ `us_daily_archive` | 497,723 | 2026-12-03 | `us_daily_archive.py` | `external_map.py`, `us_daily_archive.py`, `us_market.py` | — |  | — | — | — |
| ⚪ `us_daily_archive_progress` | 40 | 2026-12-03 | `us_daily_archive.py` | `us_daily_archive.py` | — |  | — | — | — |
| ⚪ `valuation_local_daily` | 3,828,312 | 2026-12-03 | `valuation_local.py` | `ifind_sw_index.py` | — |  | — | — | — |
| ⚪ `valuation_pit_fundamentals` | 84,790 | — | `valuation_local.py` | — | — |  | — | — | — |
| ⚪ `vendor_call_failure_daily` | 189 | — | `vendor_fail_ledger.py` | — | — |  | — | — | — |
| `volume_surge_daily` | 590 | 2026-12-04 | `volume_surge_watch.py` | `close_trigger.py`, `holdings_read.py` | `get_holding`, `get_holdings_summary`, `list_active_holdings` |  | _shared, commodity_deep, commodity_screen | — | 10 |
| ⚪ `wiring_registry` | 51 | 2026-10-12 02:50:20 | `wiring.py` | `check_wiring_gate.py`, `seed_constant_registry.py`, `seed_wiring_registry.py` +2 | — |  | — | — | — |
| ⚪ `user_hints` | 2 | 2026-11-30 | `user_hints.py` | `book_basis.py`, `battle_plan.py`, `desk_initiative.py` +4 | — |  | — | — | — |

## LLM 四条路径全无:69 / 267 张 —— **逐张裁定**

🔴 **其中真正需要行动的:2 张**(主表里打 🔴 的就是这几张;
其余零消费方标 ⚪ = **已裁定为正确状态**)。
把它们一起当待办会淹掉真正那几张 —— 2026-08-29 实测 52 张里真需处理的是 **0 张**。

| 表 | 行数 | 裁定 | 依据 |
|---|---:|---|---|
| `market_game_state_versions` | 0 | 🔴 待裁定 | 四条路径全无 + 无本地读方 —— 接线 or 登记不接(禁「以后再说」) |
| `option_contract_daily` | 91,956 | 🔴 待裁定 | 四条路径全无 + 无本地读方 —— 接线 or 登记不接(禁「以后再说」) |
| `adj_factor_bridge_backup` | 903,539 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `announcement_event_history` | 3,642 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `board_cross_day_daily` | 46,020 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `code_facts` | 12 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `column_fill_snapshot` | 129,979 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `consensus_history` | 31,125 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `data_quality_tier` | 93 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `data_vitals_finding` | 305 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `design_usage_ledger` | 30 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `desk_watch_names` | 151 | 本地规则层在用 | 8 个模块读 · 规则层数据本就不进 LLM |
| `etf_basket_daily` | 98,946 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `external_link_daily` | 153,450 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `fact_disputes` | 0 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `fact_polarity_rulings` | 38 | 本地规则层在用 | 4 个模块读 · 规则层数据本就不进 LLM |
| `forward_returns_daily` | 278,388 | 本地规则层在用 | 8 个模块读 · 规则层数据本就不进 LLM |
| `handoff_registry` | 22 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `holding_basket` | 1 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `holding_basket_daily` | 1 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `holding_expect_settlement` | 30 | 本地规则层在用 | 5 个模块读 · 规则层数据本就不进 LLM |
| `holding_next_day_expect` | 4 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `holding_readings_tick` | 476 | 本地规则层在用 | 4 个模块读 · 规则层数据本就不进 LLM |
| `ifind_wc_call_daily` | 1,123 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `index_membership_monthly` | 3,700 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `index_option_iv_daily` | 2,901 | 本地规则层在用 | 6 个模块读 · 规则层数据本就不进 LLM |
| `job_run_receipts` | 39,201 | 本地规则层在用 | 7 个模块读 · 规则层数据本就不进 LLM |
| `large_order_flow_5m` | 718,445 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `ledger_row_versions` | 5,064 | 本地规则层在用 | 7 个模块读 · 规则层数据本就不进 LLM |
| `line_auction_confirm_daily` | 19 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `market_flow_dc_daily` | 51 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `market_mainline_degree` | 74 | 本地规则层在用 | 4 个模块读 · 规则层数据本就不进 LLM |
| `mcp_tool_probe_log` | 233 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `micro_proxy_snapshot` | 2,000 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `ops_pause` | 5 | 本地规则层在用 | 4 个模块读 · 规则层数据本就不进 LLM |
| `playbook_versions` | 10 | 本地规则层在用 | 8 个模块读 · 规则层数据本就不进 LLM |
| `pledge_holder_latest` | 6,478 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `reg_line_backdrop` | 3 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `rolling_threshold_daily` | 10,158 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `ruler_event_daily` | 999 | 本地规则层在用 | 4 个模块读 · 规则层数据本就不进 LLM |
| `sector_accumulation_daily` | 27,968 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `seesaw_pairs_daily` | 600 | 本地规则层在用 | 6 个模块读 · 规则层数据本就不进 LLM |
| `stock_benchmark_map` | 447 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `stock_cross_day_daily` | 289,932 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `theme_cluster_pool` | 84 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `theme_cluster_proposal_daily` | 3 | 本地规则层在用 | 6 个模块读 · 规则层数据本就不进 LLM |
| `theme_cluster_ruling_log` | 33 | 本地规则层在用 | 3 个模块读 · 规则层数据本就不进 LLM |
| `top10_holders_periodic` | 14,690 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `tushare_backup_daily` | 204 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `us_daily_archive` | 497,723 | 本地规则层在用 | 4 个模块读 · 规则层数据本就不进 LLM |
| `us_daily_archive_progress` | 40 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `valuation_local_daily` | 3,828,312 | 本地规则层在用 | 2 个模块读 · 规则层数据本就不进 LLM |
| `valuation_pit_fundamentals` | 84,790 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `vendor_call_failure_daily` | 189 | 本地规则层在用 | 1 个模块读 · 规则层数据本就不进 LLM |
| `wiring_registry` | 51 | 本地规则层在用 | 6 个模块读 · 规则层数据本就不进 LLM |
| `user_hints` | 2 | 本地规则层在用 | 8 个模块读 · 规则层数据本就不进 LLM |
| `alembic_version` | 1 | 登记不接 | 基础设施表 · LLM 本就不该读 |
| `apscheduler_jobs` | 283 | 登记不接 | 基础设施表 · LLM 本就不该读 |
| `chip_distribution_daily` | 2,423,826 | 登记不接 | retired=true(失权/退役) |
| `cls_telegraph_backfill_bak_20260719` | 9,937 | 登记不接 | 备份表 |
| `ggt_top10_daily` | 140 | 登记不接 | eod_slot=none(2026-06-17 拍板(略)· 0 reader 省 quota) |
| `ifind_ah_premium_daily` | 0 | 登记不接 | 镜像表 · 读方读主表 `ah_premium_daily` |
| `ifind_industry_index_history` | 0 | 登记不接 |用户2026-10-14 拍板登记不接(不删)· 板块指数日 K 由 `ths_concept_daily` 供数(1,661 个 `.TI` · 2025-01 起 · DEC-230 D3 `query_industry_index` 读它)· 本表 0018 建后从无写方 |
| `southbound_cum_backfill_bak_20260719` | 2,672 | 登记不接 | 备份表 |
| `stk_account_weekly` | 192 | 登记不接 | eod_slot=none(2026-06-17 拍板(略)· 0 reader 省 quota) |
| `system_config` | 0 | 登记不接 | 基础设施表 · LLM 本就不该读 |
| `ifind_small_cap_ranking_daily` | 710,579 | 本地规则层在用 + ad-hoc 通道 | 1 个模块**日常读**(断供会影响决策面)· 另有 MCP query_small_cap_ranking 供人问 |
| `market_dims_daily` | 4,550 | 本地规则层在用 + ad-hoc 通道 | 4 个模块**日常读**(断供会影响决策面)· 另有 MCP query_market_dims 供人问 |
| `path_base_rate_daily` | 70,993 | 本地规则层在用 + ad-hoc 通道 | 2 个模块**日常读**(断供会影响决策面)· 另有 MCP query_path_base_rate 供人问 |

## 列字典覆盖(W8 · `config/data_dictionary.yaml` · DEC-250)

登记 **165 / 267** 表(事实 32 · 模型 36 · 系统自算 97)· 应急认证列 4 表 · 第二家供应商对账 6 表

> 列定义的单一真相 = migration `COMMENT`(PG `col_description` 现读),字典只补 PG 没有的:机器可读单位 / 口径修正 / 人话名(§A)。
> `since` = 口径起点日(读跨那天的序列先看 `MAP-DATA` §3.2)· `parity` = 只核对不替换的第二家供应商与对账数 · `认证列` = DEC-231 应急许写列。

| 表 | 性质 | 认证写方 | 口径起点 | 第二家供应商 · 对账数 · 测试 | 应急认证列 | 字典补列 / PG 注释列 / PG 列 |
|---|---|---|---|---|---|---:|
| `account_equity_daily` | 系统自算 | system | 2026-10-11 | — | — | 2 / 0 / 11 |
| `accounts` | 系统自算 | system | 2026-06-15 | — | — | 2 / 0 / 5 |
| `actions` | 系统自算 | system | 2026-11-09 | — | — | 0 / 0 / 19 |
| `actual_controller_snapshot` | 事实 | ifind | 2026-08-29 | — | — | 0 / 9 / 17 |
| `announcement_event_history` | 事实 | cninfo | 2024-01-01 | — | — | 2 / 2 / 7 |
| `auction_snapshot_daily` | 事实 | ifind | 2026-08-01 | — | — | 0 / 8 / 11 |
| `battle_plan_daily` | 模型 | system | 2026-10-11 | — | — | 10 / 6 / 23 |
| `block_trade_history` | 事实 | ifind | 2026-09-17 | — | — | 1 / 10 / 14 |
| `board_cross_day_daily` | 系统自算 | system | 2026-12-03 | — | — | 7 / 7 / 14 |
| `book_ledger_daily` | 系统自算 | system | 2026-11-27 | — | — | 4 / 15 / 17 |
| `capital_flow_dc_daily` | 模型 | tushare | 2026-09-25 | — | — | 5 / 1 / 16 |
| `card_judgement` | 模型 | system | 2026-11-23 | — | — | 2 / 2 / 8 |
| `catalyst_disposals` | 模型 | system | 2026-11-27 | — | — | 2 / 16 / 22 |
| `catalyst_facts` | 系统自算 | system | 2026-10-14 | — | — | 3 / 3 / 11 |
| `chem_price_daily` | 事实 | ifind | 2026-10-22 | — | — | 2 / 2 / 10 |
| `chip_cost_tushare_daily` | 模型 | tushare | 2026-09-24 | vs `chip_distribution_daily` · 2026-09-24 · 同日双有 5,557 码 · 获利盘相关 0.918 · 中位差 +1.3pp · |差| 中位 6.3pp;换源前最后一段 2026-10-09 ~ 11-06(21 个交易日 · 116,922 对)获利盘相关 0.896 · 中位差 +2.7pp(本表高)· |差| 中位 5.2pp · 逐日中位差 0.8~9.5pp(涨势日差得大)· 宽度(新式 vs iFinD 旧式)相关 0.52 ⇒ 不同一个量,分位只在本表序列内算 · `tests/unit/fetch/test_vendor_parity_chip_cost_tushare_daily.py` | — | 9 / 7 / 13 |
| `chip_dist_tushare_daily` | 模型 | tushare | 2026-09-24 | — | — | 2 / 2 / 6 |
| `chip_distribution_daily` | 模型 | ifind | 2026-09-17 | — | — | 1 / 12 / 13 |
| `chip_persona_daily` | 系统自算 | system | 2026-08-01 | — | — | 8 / 8 / 11 |
| `cluster_phase_override` | 系统自算 | system | 2026-09-24 | — | — | 0 / 2 / 10 |
| `column_fill_snapshot` | 系统自算 | system | 2026-10-31 | — | — | 2 / 5 / 12 |
| `concept_flow_history` | 系统自算 | ifind | 2026-05-06 | vs `capital_flow_dc_daily` · 09-17/18/21/22 四日 · 概念 389:Pearson 0.967~0.996 · |iFinD|≥5 亿同号 97.7%~99.5% · 量级中位比 0.94~1.18(东财 / iFinD) · `tests/unit/fetch/test_vendor_parity_board_flow_dc_sum.py` | — | 2 / 10 / 12 |
| `consensus_history` | 事实 | ifind | 2026-05-06 | — | — | 7 / 8 / 19 |
| `constant_registry` | 系统自算 | system | 2026-08-15 | — | — | 5 / 16 / 21 |
| `daily_basic_daily` | 事实 | ifind | 2026-09-17 | — | 13 列(tushare) | 5 / 19 / 20 |
| `daily_quotes` | 事实 | ifind | 2026-09-17 | — | 6 列(tushare) | 3 / 1 / 16 |
| `daily_regime` | 系统自算 | system | 2026-05-18 | — | — | 5 / 0 / 6 |
| `data_vitals_finding` | 系统自算 | system | 2026-10-31 | — | — | 0 / 1 / 12 |
| `decision_winrate_strata` | 系统自算 | system | 2026-06-02 | — | — | 12 / 21 / 24 |
| `decisions` | 系统自算 | system | 2026-05-12 | — | — | 18 / 39 / 121 |
| `design_usage_ledger` | 系统自算 | system | 2026-11-10 | — | — | 1 / 0 / 5 |
| `desk_arrival_pending` | 系统自算 | system | 2026-10-11 | — | — | 3 / 2 / 23 |
| `desk_conditions` | 模型 | system | 2026-11-27 | — | — | 2 / 16 / 25 |
| `desk_directives` | 模型 | system | 2026-10-11 | — | — | 20 / 18 / 33 |
| `desk_gate_rejections` | 系统自算 | system | 2026-11-26 | — | — | 8 / 4 / 14 |
| `desk_initiative_answers` | 模型 | system | 2026-11-27 | — | — | 1 / 5 / 10 |
| `desk_pass_ledger` | 模型 | system | 2026-10-16 | — | — | 10 / 6 / 16 |
| `desk_quick_check_rejections` | 系统自算 | system | 2026-10-14 | — | — | 3 / 3 / 9 |
| `direction_segment_lifecycle_daily` | 系统自算 | system | 2026-10-16 | — | — | 16 / 0 / 20 |
| `driver_board_lifecycle_daily` | 系统自算 | system | 2026-10-16 | — | — | 9 / 3 / 18 |
| `earnings_express` | 事实 | tushare | 2026-04-11 | — | — | 1 / 8 / 14 |
| `earnings_forecast` | 事实 | tushare | 2026-06-05 | vs `earnings_forecast(同表 source_vendor='tushare' 行)` · 2026-10-12 · 2026 中报 4 只(600176 / 688177 / 688290 / 688265)· 公告日 4/4 · 变动幅度 8/8 逐位 · 预告净利 8/8 与上年同期 4/4 换算后 ±0.01% · 类型原词 0/4 → 映射后 4/4 · `tests/unit/fetch/test_vendor_parity_earnings_forecast.py` | — | 6 / 12 / 13 |
| `emergent_candidates_daily` | 系统自算 | system | 2026-11-10 | — | — | 1 / 0 / 9 |
| `env_gear_daily` | 系统自算 | system | 2026-10-11 | — | — | 7 / 1 / 16 |
| `env_intraday_state` | 系统自算 | system | 2026-10-11 | — | — | 3 / 0 / 11 |
| `etf_basket_daily` | 事实 | tushare | 2026-09-24 | — | — | 2 / 9 / 14 |
| `etf_daily_quotes` | 事实 | tushare | 2024-01-02 | — | — | 3 / 0 / 14 |
| `etf_fund_daily` | 事实 | ifind | 2024-01-02 | — | — | 2 / 5 / 11 |
| `event_calendar` | 模型 | system | 2026-11-10 | — | — | 0 / 2 / 10 |
| `exchange_alert_daily` | 事实 | tushare | 2026-09-24 | — | — | 0 / 7 / 11 |
| `exit_quality_daily` | 系统自算 | system | 2026-11-23 | — | — | 3 / 19 / 34 |
| `external_link_daily` | 系统自算 | system | 2026-11-26 | — | — | 3 / 18 / 18 |
| `fact_disputes` | 模型 | system | 2026-11-27 | — | — | 0 / 0 / 11 |
| `fact_polarity_rulings` | 模型 | system | 2026-11-27 | — | — | 3 / 8 / 9 |
| `financial_statements` | 事实 | tushare | 2026-06-05 | — | — | 2 / 19 / 23 |
| `forward_calibration_daily` | 系统自算 | system | 2026-10-16 | — | — | 9 / 1 / 15 |
| `forward_returns_daily` | 系统自算 | system | 2026-11-23 | — | — | 10 / 15 / 15 |
| `fund_portfolio_quarterly` | 事实 | tushare | 2026-06-29 | — | — | 2 / 10 / 10 |
| `fund_sector_allocation_quarterly` | 系统自算 | system | 2026-10-03 | — | — | 4 / 8 / 12 |
| `hard_facts` | 系统自算 | system | 2026-11-23 | — | — | 3 / 13 / 13 |
| `holding_basket` | 系统自算 | system | 2026-12-03 | — | — | 4 / 10 / 14 |
| `holding_basket_daily` | 系统自算 | system | 2026-12-03 | — | — | 8 / 12 / 18 |
| `holding_expect_settlement` | 系统自算 | system | 2026-11-27 | — | — | 9 / 0 / 12 |
| `holding_next_day_expect` | 模型 | system | 2026-11-27 | — | — | 6 / 0 / 10 |
| `holding_readings_tick` | 系统自算 | system | 2026-11-27 | — | — | 25 / 20 / 30 |
| `holding_thesis` | 模型 | system | 2026-07-12 | — | — | 2 / 3 / 11 |
| `holdings` | 系统自算 | system | 2026-04-26 | — | — | 19 / 13 / 28 |
| `hot_keywords_daily` | 事实 | akshare | 2026-09-30 | — | — | 2 / 3 / 8 |
| `hot_money_detail` | 模型 | ifind | 2026-09-17 | — | — | 0 / 9 / 10 |
| `hot_money_detail_ts` | 模型 | tushare | 2026-09-24 | vs `hot_money_detail` · 2026-09-24 · tushare 244 行 vs iFinD 28 · 交集 15 · 净额一致 14/15 · `tests/unit/fetch/test_vendor_parity_hot_money_detail_ts.py` | — | 3 / 6 / 11 |
| `hot_rank_em_daily` | 模型 | akshare | 2026-10-14 | — | — | 7 / 7 / 11 |
| `ifind_individual_capital_flow_daily` | 模型 | ifind | 2026-05-06 | — | — | 1 / 15 / 17 |
| `ignition_evidence_ledger` | 系统自算 | system | 2026-10-07 | — | — | 7 / 8 / 27 |
| `index_membership_monthly` | 事实 | tushare | 2026-10-31 | — | — | 1 / 1 / 5 |
| `index_option_iv_daily` | 系统自算 | tushare | 2023-01-01 | — | — | 3 / 0 / 10 |
| `index_valuation_daily` | 模型 | tushare | 2026-09-25 | — | — | 1 / 9 / 10 |
| `industry_flow_history` | 系统自算 | ifind | 2026-05-06 | vs `capital_flow_dc_daily` · 09-17/18/21/22 四日 · 行业 347:Pearson 0.964~0.996 · |iFinD|≥5 亿同号 96.0%~100% · 量级中位比 0.99~1.13 · `tests/unit/fetch/test_vendor_parity_board_flow_dc_sum.py` | — | 2 / 13 / 15 |
| `insider_trades_history` | 事实 | tushare | 2026-09-10 | — | — | 3 / 7 / 12 |
| `intraday_analysis` | 系统自算 | system | 2026-05-15 | — | — | 1 / 1 / 15 |
| `intraday_readings_5min` | 系统自算 | system | 2026-09-05 | — | — | 5 / 3 / 43 |
| `job_run_receipts` | 系统自算 | system | 2026-11-23 | — | — | 3 / 10 / 10 |
| `large_order_flow_5m` | 事实 | ifind | 2026-10-12 | — | — | 8 / 15 / 15 |
| `ledger_row_versions` | 系统自算 | system | 2026-12-03 | — | — | 0 / 6 / 8 |
| `lhb_inst` | 事实 | tushare | 2026-11-09 | — | — | 1 / 12 / 13 |
| `lhb_list` | 事实 | tushare | 2026-11-09 | — | — | 4 / 16 / 17 |
| `limit_list_daily` | 事实 | ifind | 2026-09-17 | — | — | 1 / 20 / 22 |
| `limit_list_ths_daily` | 事实 | tushare | 2026-09-24 | vs `limit_list_daily` · 2026-09-24 · 同花顺 51 / iFinD 52 / 交集 51 · 封单额 51/51(0.5% 容差)· 板数 46/51 · 开板次数 23/29(口径不同 · 只印) · `tests/unit/fetch/test_vendor_parity_limit_list_ths.py` | — | 3 / 12 / 20 |
| `line_auction_confirm_daily` | 系统自算 | system | 2026-11-10 | — | — | 5 / 1 / 15 |
| `line_leader_ruling` | 模型 | system | 2026-10-28 | — | — | 4 / 6 / 16 |
| `line_member_tick` | 系统自算 | system | 2026-11-23 | — | — | 36 / 37 / 56 |
| `line_state_ruling` | 模型 | system | 2026-11-27 | — | — | 5 / 11 / 18 |
| `line_tick_5min` | 系统自算 | system | 2026-11-23 | — | — | 28 / 45 / 66 |
| `mainline_member_ledger` | 系统自算 | system | 2026-08-27 | — | — | 4 / 4 / 20 |
| `margin_detail_daily` | 事实 | ifind | 2026-09-17 | — | 8 列(tushare) | 8 / 12 / 12 |
| `market_capital_flow_daily` | 系统自算 | ifind | 2026-09-17 | — | — | 1 / 16 / 17 |
| `market_dims_daily` | 系统自算 | system | 2026-11-26 | — | — | 8 / 19 / 19 |
| `market_flow_dc_daily` | 模型 | tushare | 2026-09-25 | — | — | 5 / 1 / 17 |
| `market_game_state_daily` | 系统自算 | system | 2026-09-30 | — | — | 9 / 14 / 17 |
| `market_game_state_versions` | 系统自算 | system | 2026-12-03 | — | — | 3 / 0 / 7 |
| `market_mainline_daily` | 系统自算 | system | 2026-09-19 | — | — | 10 / 12 / 45 |
| `market_mainline_degree` | 系统自算 | system | 2026-12-03 | — | — | 5 / 8 / 14 |
| `market_snapshot_5min` | 事实 | ifind | 2026-11-23 | — | — | 12 / 5 / 18 |
| `market_state_daily` | 系统自算 | system | 2026-11-10 | — | — | 4 / 2 / 13 |
| `micro_proxy_snapshot` | 系统自算 | system | 2026-08-01 | — | — | 0 / 3 / 5 |
| `moneyflow_l2_daily` | 模型 | tushare | 2026-09-24 | — | — | 7 / 18 / 22 |
| `night_chain_runs` | 系统自算 | system | 2026-09-04 | — | — | 4 / 12 / 16 |
| `object_card_night` | 系统自算 | system | 2026-11-23 | — | — | 2 / 2 / 6 |
| `object_rejudge_facts` | 系统自算 | system | 2026-11-27 | — | — | 2 / 0 / 10 |
| `object_role_ruling` | 模型 | system | 2026-11-27 | — | — | 2 / 0 / 18 |
| `opportunity_audit_daily` | 系统自算 | system | 2026-11-23 | — | — | 2 / 3 / 12 |
| `opportunity_baseline_daily` | 系统自算 | system | 2026-11-23 | — | — | 1 / 0 / 12 |
| `opportunity_class_build_daily` | 系统自算 | system | 2026-11-27 | — | — | 1 / 3 / 6 |
| `opportunity_ledger_daily` | 系统自算 | system | 2026-11-23 | — | — | 19 / 12 / 26 |
| `overnight_fact_list` | 系统自算 | system | 2026-11-27 | — | — | 1 / 0 / 12 |
| `path_base_rate_daily` | 系统自算 | system | 2026-11-26 | — | — | 1 / 14 / 14 |
| `playbook_outcomes` | 系统自算 | system | 2026-10-12 | — | — | 3 / 7 / 22 |
| `playbook_row_settlement` | 系统自算 | system | 2026-11-27 | — | — | 2 / 6 / 10 |
| `playbook_versions` | 模型 | system | 2026-11-27 | — | — | 4 / 14 / 16 |
| `reading_usage_ledger` | 系统自算 | system | 2026-11-23 | — | — | 3 / 0 / 8 |
| `reg_line_backdrop` | 系统自算 | system | 2026-11-26 | — | — | 1 / 7 / 7 |
| `reg_line_evidence` | 系统自算 | system | 2026-11-26 | — | — | 3 / 15 / 15 |
| `regime_context` | 系统自算 | system | 2026-05-30 | — | — | 11 / 14 / 15 |
| `research_call_ledger` | 系统自算 | system | 2026-10-18 | — | — | 8 / 9 / 29 |
| `research_reports` | 事实 | eastmoney | 2026-05-16 | — | — | 1 / 8 / 15 |
| `rolling_threshold_daily` | 系统自算 | system | 2026-11-27 | — | — | 1 / 6 / 13 |
| `ruler_event_daily` | 系统自算 | system | 2026-11-27 | — | — | 4 / 11 / 17 |
| `ruler_scorecard_daily` | 系统自算 | system | 2026-11-27 | — | — | 3 / 9 / 13 |
| `ruling_judgement_daily` | 系统自算 | system | 2026-11-27 | — | — | 2 / 10 / 18 |
| `scorecard_cells_daily` | 系统自算 | system | 2026-11-27 | — | — | 2 / 6 / 11 |
| `seasoned_offering` | 事实 | tushare | 2026-09-24 | — | — | 5 / 16 / 28 |
| `sector_accumulation_daily` | 系统自算 | system | 2026-10-14 | — | — | 14 / 11 / 46 |
| `sector_state_daily` | 系统自算 | system | 2026-08-27 | — | — | 7 / 0 / 12 |
| `sector_taxonomy_map` | 系统自算 | system | 2026-10-14 | — | — | 4 / 5 / 27 |
| `seesaw_pairs_daily` | 系统自算 | system | 2026-11-27 | — | — | 2 / 6 / 13 |
| `sentiment_phase_daily` | 系统自算 | system | 2026-07-12 | — | — | 9 / 11 / 12 |
| `shadow_t_regime_daily` | 系统自算 | system | 2026-09-28 | — | — | 2 / 5 / 7 |
| `shadow_t_signals` | 系统自算 | system | 2026-09-05 | — | — | 0 / 1 / 19 |
| `shortlist_daily` | 系统自算 | system | 2026-08-14 | — | — | 5 / 36 / 57 |
| `southbound_flow_daily` | 事实 | tushare | 2026-09-10 | — | — | 4 / 6 / 8 |
| `stk_limit_daily` | 事实 | ifind | 2026-09-17 | — | 2 列(tushare) | 2 / 4 / 6 |
| `stock_consensus_daily` | 系统自算 | system | 2024-02-01 | — | — | 7 / 0 / 10 |
| `stock_cross_day_daily` | 系统自算 | system | 2026-12-03 | — | — | 15 / 18 / 26 |
| `stock_game_state_daily` | 系统自算 | system | 2026-09-30 | — | — | 48 / 58 / 59 |
| `stock_line_ruling` | 模型 | system | 2026-10-26 | — | — | 0 / 11 / 22 |
| `stock_main_driver_daily` | 系统自算 | system | 2026-10-16 | — | — | 12 / 1 / 15 |
| `stock_structure_price` | 系统自算 | system | 2026-10-16 | — | — | 5 / 0 / 15 |
| `sw_industry_daily` | 模型 | tushare | 2026-09-25 | — | — | 1 / 9 / 10 |
| `t1_qualifier_daily` | 系统自算 | system | 2026-08-21 | — | — | 0 / 11 / 14 |
| `tdx_board_daily` | 模型 | tushare | 2026-09-24 | — | — | 4 / 17 / 40 |
| `tdx_board_index` | 事实 | tushare | 2026-09-24 | — | — | 2 / 5 / 9 |
| `tdx_stock_daily` | 模型 | tushare | 2026-09-24 | — | — | 5 / 15 / 20 |
| `tech_factor_daily` | 模型 | tushare | 2026-09-24 | — | — | 4 / 38 / 42 |
| `theme_cluster` | 模型 | system | 2026-11-27 | — | — | 1 / 5 / 14 |
| `theme_cluster_pool` | 模型 | system | 2026-11-27 | — | — | 2 / 5 / 11 |
| `theme_cluster_proposal_daily` | 系统自算 | system | 2026-11-27 | — | — | 3 / 7 / 11 |
| `theme_cluster_ruling_log` | 模型 | system | 2026-11-27 | — | — | 0 / 0 / 9 |
| `trade_ruler_daily` | 系统自算 | system | 2026-12-03 | — | — | 8 / 30 / 48 |
| `trigger_ledger` | 系统自算 | system | 2026-07-04 | — | — | 18 / 17 / 39 |
| `tushare_backup_daily` | 系统自算 | system | 2026-09-26 | — | — | 0 / 9 / 11 |
| `unanswered_in_view_daily` | 系统自算 | system | 2026-11-27 | — | — | 1 / 6 / 11 |
| `us_daily_archive` | 事实 | tushare | 2026-10-18 | — | — | 4 / 5 / 13 |
| `us_daily_archive_progress` | 系统自算 | system | 2026-10-18 | — | — | 0 / 1 / 7 |
| `vendor_call_failure_daily` | 系统自算 | system | 2026-10-31 | — | — | 0 / 1 / 10 |
| `volume_surge_daily` | 系统自算 | system | 2026-09-25 | — | — | 4 / 6 / 19 |
| `user_hints` | 模型 | system | 2026-11-27 | — | — | 0 / 3 / 8 |
