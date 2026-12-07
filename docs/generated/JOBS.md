# 本地 0-LLM job 注册表(在册 287 · 启用 284 · 停用 3)

> 🤖 **机器生成 · 请勿手改** —— 改了下次跑就没了。
> 生成命令 `uv run python scripts/gen_system_map.py` · 生成时刻 2026-12-06 18:05
> 判断性内容(为什么这么设计 / 边界在哪)写在 `docs/MAP-*.md`,不写这里。


## cron(按北京时刻)

| 时刻 | 哪几天(月 · 月内日 · 星期) | 交易日限 | operation | 模块 |
|---|---|:-:|---|---|
| 0-17,20-23:*/5 | * |  | `night_readiness` | `fetch.night_chain_jobs` |
| 0-9,20-23:*/2 | daily |  | `object_cards_backfill` | `fetch.object_cards_backfill` |
| 0:03 | mon |  | `post_quota_reset_fill` | `fetch.post_quota_reset` |
| 0-9,16-23:5,35 | daily |  | `account_equity_late_refresh` | `fetch.desk_jobs` |
| 0:40 | mon |  | `ifind_concept_boards` | `fetch.ifind_boards` |
| 3:00 | daily |  | `mcp_data_probe` | `scheduler.mcp_data_probe` |
| 3:30 | daily |  | `prune_dup_logs` | `scheduler.ops_jobs` |
| 4:00 | sun |  | `errors_db_compact` | `scheduler.ops_jobs` |
| 4:00 | 每月 1 日 |  | `ifind_supplement_slot3` | `fetch.ifind_supplement` |
| 4:45 | sun |  | `silent_fail_verify_weekly` | `scheduler.silent_fail_verify` |
| 5:10 | 每月 2 日 |  | `refresh_macro_leverage_edb` | `fetch.macro_leverage_edb` |
| 5:20 | 每月 3 日 |  | `fill_top10_float_concentration` | `fetch.ifind_wencai` |
| 6:00 | daily |  | `chain_archive` | `fetch.chain_archive_job` |
| 6:20 | mon-fri | ✅ | `kill_materialize_0620` | `fetch.kill_materialize` |
| 6:30 | mon-fri | ✅ | `ignition_watch_materialize` | `fetch.ignition_watch_materialize` |
| 6:30 | mon-fri | ✅ | `morning_backfill` | `fetch.intel_jobs` |
| 6:30 | sun |  | `weekly_pg_dump` | `scheduler.runtime_jobs` |
| 6:50 | mon-fri | ✅ | `overnight_opportunity_scan` | `fetch.overnight_scan` |
| 6:55 | mon-fri | ✅ | `exright_shift` | `fetch.exright_shift` |
| 6:55 | mon-fri | ✅ | `regime_check` | `fetch.intel_jobs` |
| 6:57 | mon-fri | ✅ | `sentinel_precheck` | `fetch.readiness_sentinel_job` |
| 7-9:0,15,30,45 | daily | ✅ | `margin_first_ready` | `fetch.margin_first_ready` |
| 7-8:*/5 | mon-fri | ✅ | `sentinel_precheck_incremental` | `fetch.readiness_sentinel_job` |
| 7-9:* | mon-fri | ✅ | `ths_desk_sync` | `fetch.ths_desk_sync_job` |
| 7:10 | daily |  | `hard_facts_morning` | `fetch.hard_facts_job` |
| 7:20 | mon-fri | ✅ | `object_cards_morning` | `fetch.object_cards` |
| 7:20 | daily |  | `workaround_counter` | `fetch.workaround_counter` |
| 8:00 | daily |  | `ifind_token_monitor` | `fetch.ifind_token_monitor` |
| 8:05 | daily |  | `tushare_token_monitor` | `fetch.tushare_token_monitor` |
| 8:10 | daily | ✅ | `fetch_ifind_margin_early` | `fetch.ifind_margin` |
| 8:10 | * |  | `skills_transcript_audit` | `scheduler.skills_transcript_audit` |
| 8:25 | mon-fri | ✅ | `ipo_calendar` | `fetch.ipo_calendar` |
| 8:30 | mon-fri | ✅ | `fetch_large_orders_preopen` | `fetch.large_orders_job` |
| 8:40 | mon-fri | ✅ | `fetch_ifind_etf_fund_am` | `fetch.ifind_etf_fund` |
| 8:40 | daily |  | `fill_flow_dc_catchup` | `fetch.ifind_capflow` |
| 8:50 | mon-fri | ✅ | `held_protection_roll_am` | `scheduler.trigger_scan_job` |
| 8:50 | * |  | `night_chain_status` | `fetch.night_chain_status` |
| 9-14:*/5 | mon-fri | ✅ | `board_status_refresh` | `fetch.board_status_refresh` |
| 9-14:* | mon-fri | ✅ | `broad_pulse` | `fetch.broad_pulse` |
| 9-15:* | mon-fri | ✅ | `desk_arrival_timeouts` | `fetch.desk_jobs` |
| 9-15:* | mon-fri | ✅ | `desk_auto_fill` | `fetch.desk_auto_fill` |
| 9-11,13-15:* | mon-fri | ✅ | `desk_conditions_watch` | `fetch.desk_conditions_watch` |
| 9-14:* | mon-fri | ✅ | `desk_wake_points` | `fetch.desk_jobs` |
| 9:00 | 4,10 月 · 每月 1-10 日 |  | `dst_cron_reminder_dispatch` | `fetch.dst_cron_reminders` |
| 9-14:*/5 | mon-fri | ✅ | `etf_snapshot_tick` | `fetch.etf_snapshot` |
| 9-14:*/15 | mon-fri | ✅ | `fetch_limit_up_15min` | `fetch.intel_jobs` |
| 9-14:*/5 | mon-fri | ✅ | `intraday_readings_job` | `fetch.intraday_readings_job` |
| 9-14:* | mon-fri | ✅ | `line_pulse_tick` | `fetch.line_pulse` |
| 9-14:* | mon-fri | ✅ | `minute_watch` | `fetch.minute_watch` |
| 9:00 | daily |  | `schedule_reconcile` | `fetch.schedule_reconcile` |
| 9:00 | mon-fri | ✅ | `sentinel_card_guard` | `fetch.council_watchdog` |
| 9-14:*/5 | mon-fri | ✅ | `structure_price_live` | `fetch.structure_price_job` |
| 9-15:0,15,30,45 | mon-fri | ✅ | `sync_holdings_current_price` | `fetch.intraday_jobs` |
| 9-14:*/5 | mon-fri | ✅ | `trigger_scan` | `scheduler.trigger_scan_job` |
| 9-14:1-4,6-9,11-14,16-19,21-24,26-29,31-34,36-39,41-44,46-49,51-54,56-59 | mon-fri | ✅ | `trigger_scan_exec_1min` | `scheduler.trigger_scan_job` |
| 9-14:2-59/5 | mon-fri | ✅ | `intraday_fact_card` | `fetch.intraday_fact_card` |
| 9-14:2-57/5 | mon-fri | ✅ | `tactic_events` | `fetch.tactic_events` |
| 9-14:3-58/5 | mon-fri | ✅ | `line_pulse` | `fetch.line_pulse` |
| 9:05 | mon-fri | ✅ | `fetch_large_orders_preopen_retry` | `fetch.large_orders_job` |
| 9:05 | mon-fri | ✅ | `refresh_stock_names_preopen` | `fetch.intel_jobs` |
| 9:15 | mon-fri | ✅ | `ops_desk_readiness` | `fetch.readiness_packs_job` |
| 9:20 | daily | ✅ | `fetch_ifind_margin_am` | `fetch.ifind_margin` |
| 9:25 | mon-fri | ✅ | `auction_panorama` | `fetch.desk_jobs` |
| 9:26 | mon-fri | ✅ | `auction_trigger` | `fetch.auction_trigger` |
| 9:27 | mon-fri | ✅ | `catalyst_money_confirm` | `fetch.catalyst_money_confirm` |
| 9:27 | mon-fri | ✅ | `trigger_scan_auction` | `scheduler.trigger_scan_job` |
| 9:30 | sun |  | `fund_sector_allocation` | `fetch.fund_sector_allocation` |
| 9:30,31,33,34,35,36,38,39,40,41,43,44,45,46,48,49,50,51,53,54,55,56,58,59 | mon-fri | ✅ | `intraday_limit_watch_open` | `fetch.intraday_limit_watch` |
| 9,18:30 | * |  | `tushare_supplement_ann_nontrading` | `fetch.tushare_supplement` |
| 9:31,33 | mon-fri | ✅ | `intraday_readings_open` | `fetch.intraday_readings_job` |
| 9,19,22:55 | * |  | `ifind_earnings_forecast_gapfill` | `fetch.ifind_earnings_forecast` |
| 9:55 | mon-fri | ✅ | `intraday_readiness` | `fetch.readiness_packs_job` |
| 10:00 | mon-fri | ✅ | `intraday_limit_watch_open_ten` | `fetch.intraday_limit_watch` |
| 10:00 | mon-fri | ✅ | `sentiment_phase_rt_1000` | `fetch.sentiment_phase` |
| 10:00 | sat |  | `trader_stats_weekly` | `fetch.trader_stats` |
| 10:30 | sat |  | `reg_line_backdrop` | `fetch.reg_line` |
| 11:35 | mon-fri | ✅ | `line_pulse_close_am` | `fetch.line_pulse` |
| 13:30 | mon-fri | ✅ | `sentiment_phase_rt_1330` | `fetch.sentiment_phase` |
| 13:55 | mon-fri | ✅ | `endgame_readiness` | `fetch.readiness_packs_job` |
| 14:33 | mon-fri | ✅ | `market_fuse_intraday` | `fetch.market_fuse` |
| 14:35 | mon-fri | ✅ | `unexecuted_exec_reminder` | `fetch.close_trigger` |
| 14:37 | mon-fri | ✅ | `reg_line_tail` | `fetch.reg_line` |
| 14:40 | mon-fri | ✅ | `panic_grid_intraday` | `fetch.panic_grid_intraday` |
| 14:48 | mon-fri | ✅ | `close_trigger` | `fetch.close_trigger` |
| 15:02 | mon-fri | ✅ | `line_pulse_close_pm` | `fetch.line_pulse` |
| 15:05 | mon-fri | ✅ | `fetch_limit_up_final` | `fetch.intel_jobs` |
| 15:10 | mon-fri | ✅ | `close_page` | `fetch.desk_face_cards` |
| 15:10 | mon-fri | ✅ | `opportunity_ledger_close` | `fetch.opportunity_ledger` |
| 15:12 | mon-fri | ✅ | `sentiment_phase_intraday` | `fetch.sentiment_phase` |
| 15:25 | mon-fri | ✅ | `plan_eod_sweep` | `fetch.close_trigger` |
| 15:30 | mon-fri | ✅ | `fetch_daily_quotes_eod` | `fetch.ifind_eod` |
| 15:35 | mon-fri | ✅ | `t1_qualifier_final` | `fetch.t1_fast_lane` |
| 15:40 | daily | ✅ | `auction_history_eod` | `fetch.auction_history` |
| 15:40 | mon-fri | ✅ | `fetch_benchmark_quotes_eod` | `fetch.benchmark_jobs` |
| 15:45 | mon-fri | ✅ | `account_equity_eod` | `fetch.desk_jobs` |
| 16:00 | mon-fri | ✅ | `ifind_supplement_slot1` | `fetch.ifind_supplement` |
| 16:00 | mon-fri | ✅ | `refresh_tn_returns` | `fetch.tn_returns_backfill` |
| 16:05 | mon-fri | ✅ | `fetch_ifind_limit_pool` | `fetch.ifind_limit_pool` |
| 16:05 | mon-fri | ✅ | `payoff_ledger` | `fetch.payoff_ledger` |
| 16:10 | daily |  | `direction_snapshot` | `fetch.direction_snapshot` |
| 16:10 | mon-fri | ✅ | `exit_quality` | `fetch.exit_quality` |
| 16,19:10 | mon-fri | ✅ | `index_futures_basis_eod` | `fetch.index_futures_basis` |
| 16:15 | mon-fri | ✅ | `winrate_strata` | `fetch.winrate_strata` |
| 16:20 | mon-fri | ✅ | `day_stop_attribution` | `fetch.day_stop_attribution` |
| 16:20 | mon-fri | ✅ | `market_mainline_daily` | `fetch.market_mainline_daily` |
| 16:20 | mon-fri | ✅ | `trigger_ledger_lifecycle` | `scheduler.trigger_scan_job` |
| 16:25 | mon-fri | ✅ | `intraday_bars_archive` | `fetch.intraday_bars_archive` |
| 16:30 | mon-fri | ✅ | `fetch_ifind_block_trade` | `fetch.ifind_block_trade` |
| 16:30 | mon-fri | ✅ | `fetch_large_orders_eod` | `fetch.large_orders_job` |
| 16,17,19:35 | mon-fri | ✅ | `fetch_ifind_limit_pool_retry` | `fetch.ifind_limit_pool` |
| 16,21:35 | mon-fri | ✅ | `fetch_southbound_flow_eod` | `fetch.intel_jobs` |
| 16:40 | daily |  | `instructions_drift_check` | `fetch.instructions_drift` |
| 16:40 | mon-fri | ✅ | `intraday_bars_gapfill` | `fetch.intraday_bars_backfill` |
| 16:45 | mon-fri | ✅ | `intraday_bars_index_daily` | `fetch.intraday_bars_backfill` |
| 17:00 | mon-fri | ✅ | `fetch_ifind_ah_premium` | `fetch.ifind_ah_premium` |
| 17:00 | mon-fri | ✅ | `tushare_supplement_eod` | `fetch.tushare_supplement` |
| 17:10 | mon-fri | ✅ | `fetch_ifind_boards` | `fetch.ifind_boards` |
| 17:10 | mon-fri | ✅ | `futures_daily_archive_eod` | `scheduler.runtime_jobs` |
| 17:15 | mon-fri | ✅ | `company_announcement` | `fetch.announcement_job` |
| 17:15 | mon-fri | ✅ | `fetch_hot_rank_ifind` | `fetch.intel_jobs` |
| 17:16 | mon-fri | ✅ | `fetch_hot_rank_em` | `fetch.em_hot_rank` |
| 17,19:20 | mon-fri | ✅ | `basic_pool_fallback` | `fetch.ifind_eod` |
| 17:20 | daily |  | `sector_taxonomy_map` | `fetch.sector_taxonomy_job` |
| 17:20 | mon-fri | ✅ | `tushare_backup_reconcile` | `fetch.tushare_backup` |
| 17:25 | mon-fri | ✅ | `fetch_ifind_sw_index` | `fetch.ifind_sw_index` |
| 17:30 | mon-fri | ✅ | `refresh_stock_names` | `fetch.intel_jobs` |
| 17:30 | sun |  | `weight_ablation` | `fetch.weight_ablation_job` |
| 17:35 | mon-fri | ✅ | `opportunity_audit` | `fetch.opportunity_audit_job` |
| 17:35 | mon-fri | ✅ | `tushare_pledge_holder` | `fetch.tushare_pledge_holder` |
| 17:40 | mon-fri | ✅ | `fetch_insider_trades_eod` | `fetch.intel_jobs` |
| 17,21:45 | mon-fri | ✅ | `fetch_benchmark_quotes_eod_retry` | `fetch.benchmark_jobs` |
| 17:50 | daily |  | `constants_check` | `fetch.constants_job` |
| 18:00 | mon-fri | ✅ | `consensus_snapshot_daily` | `scripts.scheduler.update_consensus_tracking` |
| 18:00 | sun |  | `council_vs_research` | `fetch.council_vs_research` |
| 18:00 | mon-fri | ✅ | `frozen_baseline` | `fetch.baseline_job` |
| 18:00 | mon-fri | ✅ | `regime_context_build` | `fetch.intel_jobs` |
| 18:05 | daily |  | `fetch_ifind_macro_edb` | `fetch.ifind_macro_edb` |
| 18:05 | mon-sun |  | `mcp_tool_probe` | `scheduler.mcp_tool_probe` |
| 18:05 | mon-fri | ✅ | `scorecards_eod` | `fetch.scorecards_job` |
| 18:05 | daily |  | `system_map_nightly` | `fetch.system_map_nightly` |
| 18:05 | daily | ✅ | `trigger_mirror_reconcile` | `fetch.trigger_mirror_reconcile` |
| 18:07 | daily |  | `fetch_ifind_chem_price_edb` | `fetch.ifind_chem_price_edb` |
| 18:10 | daily |  | `disclosure_date_daily` | `fetch.disclosure_date` |
| 18:10 | daily |  | `issue_verify` | `fetch.issue_verify` |
| 18:12 | * |  | `eps_shadow_ledger` | `fetch.eps_shadow_ledger` |
| 18:12 | daily |  | `handoff_check` | `fetch.handoff_check_job` |
| 18:14 | daily |  | `dead_object_scan` | `fetch.dead_object_scan` |
| 18:15 | mon-fri | ✅ | `reading_usage_ledger` | `fetch.reading_usage` |
| 18:15 | daily |  | `wiring_audit` | `fetch.wiring_audit` |
| 18:20 | mon-fri | ✅ | `holder_transfer_scan` | `fetch.holder_transfer_scan` |
| 18:20 | daily |  | `ops_digest` | `fetch.ops_digest` |
| 18:27 | daily |  | `event_calendar_machine` | `fetch.event_calendar_machine` |
| 18:30 | mon-fri | ✅ | `daily_fetch_health_report` | `fetch.intel_jobs` |
| 18,21:30 | mon-fri | ✅ | `etf_daily_quotes` | `fetch.etf_daily_quotes` |
| 18:30 | mon-fri | ✅ | `osint_institution_survey_eod` | `fetch.osint_supplement` |
| 18:35 | mon-fri | ✅ | `data_vitals_1835` | `fetch.data_vitals` |
| 18:40 | sun |  | `refresh_company_english_names` | `fetch.news_entities` |
| 18:40 | sun |  | `shadow_t_review` | `scheduler.shadow_t_review_job` |
| 18:45 | mon-fri | ✅ | `auto_backfill_eod` | `fetch.intel_jobs` |
| 18:45 | mon |  | `index_membership_refresh` | `fetch.index_membership` |
| 18:50 | daily | ✅ | `forward_calibration` | `fetch.forward_calibration_job` |
| 18:50 | sun |  | `mainline_entry_score` | `fetch.mainline_entry_score` |
| 19:00 | sun |  | `candidate_pool_gc` | `fetch.pool_gc` |
| 19:00 | mon-fri | ✅ | `fetch_eod_lhb` | `fetch.tushare_lhb` |
| 19:05 | mon-fri | ✅ | `position_guard` | `fetch.position_guard` |
| 19-22:06 | daily |  | `research_call_ledger` | `fetch.research_call_ledger` |
| 19:10 | mon-fri | ✅ | `playbook_outcomes_backfill` | `fetch.close_trigger` |
| 19:10 | sun |  | `rule_budget_audit` | `fetch.rule_budget` |
| 19:15 | mon-fri | ✅ | `ledger_health` | `fetch.ledger_health` |
| 19:20 | mon-fri | ✅ | `kill_materialize` | `fetch.kill_materialize` |
| 19,21:25 | mon-fri | ✅ | `index_option_iv` | `fetch.index_option_iv` |
| 19:25 | mon-fri | ✅ | `missed_opportunity_watch` | `fetch.intel_jobs` |
| 19:25 | mon-fri | ✅ | `valuation_local` | `fetch.valuation_local` |
| 19:30 | mon-fri | ✅ | `fetch_ifind_capflow` | `fetch.ifind_capflow` |
| 19:30 | mon-fri | ✅ | `position_risk_watch` | `fetch.position_risk_watch` |
| 19:35 | mon-fri | ✅ | `limit_open_times_check` | `fetch.limit_open_times_check` |
| 19:40 | mon-fri | ✅ | `fetch_hot_money_ifind` | `fetch.intel_jobs` |
| 19:40 | daily | ✅ | `fetch_ifind_margin_pm` | `fetch.ifind_margin` |
| 19:40 | mon-fri | ✅ | `tushare_backup_reconcile_boards` | `fetch.tushare_backup` |
| 19:40 | mon-fri | ✅ | `tushare_supplement_evening` | `fetch.tushare_supplement` |
| 19:45 | mon-fri | ✅ | `cross_day_readings` | `fetch.cross_day_readings` |
| 19:45 | mon-fri | ✅ | `etf_quote_fetch` | `fetch.etf_quote_fetch` |
| 19:45 | mon-fri | ✅ | `limit_pool_tushare_fallback` | `fetch.ifind_limit_pool` |
| 19:47 | mon-fri | ✅ | `evening_backfill` | `fetch.intel_jobs` |
| 19:48 | daily |  | `sandbox_skill_drift` | `scheduler.sandbox_skill_drift` |
| 19:50 | mon-fri | ✅ | `benchmark_style_indices_eod` | `fetch.benchmark_style_indices` |
| 19:50 | mon-fri | ✅ | `consensus_rc_daily` | `fetch.consensus_rc` |
| 19:50 | mon-fri | ✅ | `fetch_ifind_etf_fund` | `fetch.ifind_etf_fund` |
| 19:50 | mon-fri | ✅ | `fill_board_flow_dc` | `fetch.ifind_capflow` |
| 19:50 | daily |  | `job_registration_drift` | `scheduler.job_registration_drift` |
| 19:50 | mon-fri | ✅ | `mainline_close` | `fetch.mainline_close_job` |
| 19:50 | daily |  | `mcp_version_drift` | `scheduler.mcp_version_drift` |
| 19:50 | mon-fri | ✅ | `t1_gene_daily` | `fetch.t1_fast_lane` |
| 19:52 | daily |  | `hot_keywords_daily` | `fetch.hot_keywords` |
| 19:54 | daily |  | `market_game_state` | `fetch.game_state` |
| 19:55 | daily |  | `chain_archive_eve` | `fetch.chain_archive_job` |
| 19:55 | mon-fri | ✅ | `early_footprint_scoring` | `fetch.early_footprint` |
| 19:56 | mon-fri | ✅ | `regime_context_rebuild_evening` | `fetch.intel_jobs` |
| 19:57 | daily |  | `stock_game_state` | `fetch.game_state` |
| 19,23:58 | daily |  | `catalyst_facts_build` | `fetch.catalyst_facts` |
| 19:58 | daily |  | `restructuring_scan` | `fetch.restructuring_scan` |
| 19:59 | mon-fri | ✅ | `revisit_watch` | `fetch.revisit_watch` |
| 20:00 | mon-fri | ✅ | `fetch_ifind_block_trade_recheck` | `fetch.ifind_block_trade` |
| 20:00 | sat |  | `fetch_share_pledge_weekly` | `fetch.intel_jobs` |
| 20:00 | 每月 1-7 日 | ✅ | `micro_proxy_snapshot` | `fetch.micro_proxy` |
| 20:00 | mon-fri | ✅ | `sentiment_phase_verify` | `fetch.sentiment_phase` |
| 20:01 | mon-fri | ✅ | `market_panorama` | `fetch.market_panorama` |
| 20:02 | mon-fri | ✅ | `market_mainline_daily_final` | `fetch.market_mainline_daily` |
| 20:03 | mon-fri | ✅ | `chip_persona_score` | `fetch.chip_persona` |
| 20:03 | mon-fri | ✅ | `driver_board_lifecycle_daily` | `fetch.driver_board_lifecycle_job` |
| 20:03 | * |  | `research_layer_fill` | `fetch.research_layer_fill` |
| 20:04 | mon-fri | ✅ | `market_state` | `fetch.market_state` |
| 20:04 | mon-fri | ✅ | `sector_state_job` | `fetch.sector_state` |
| 20:05 | mon-fri | ✅ | `main_driver_daily` | `fetch.main_driver_job` |
| 20:05 | mon-fri | ✅ | `market_fuse_verified` | `fetch.market_fuse` |
| 20:05 | mon-fri | ✅ | `redflag_daily_job` | `fetch.redflag_daily` |
| 20:05 | mon-fri | ✅ | `segment_lifecycle_daily` | `fetch.segment_lifecycle_job` |
| 20:05 | daily | ✅ | `stock_consensus_daily` | `fetch.consensus_job` |
| 20:06 | mon-fri | ✅ | `sector_accumulation_daily` | `fetch.sector_accumulation` |
| 20:06 | * |  | `structure_price_night` | `fetch.structure_price_job` |
| 20:08 | mon-fri | ✅ | `evidence_pack_build` | `fetch.evidence_pack` |
| 20:08 | * |  | `evidence_pack_build_offday` | `fetch.evidence_pack` |
| 20:10 | mon-fri | ✅ | `cluster_proposals` | `fetch.cluster_proposals` |
| 20:10 | daily |  | `consensus_rc_backfill_drip` | `fetch.consensus_rc` |
| 20,21:10 | daily |  | `court_prerank` | `fetch.court_prerank` |
| 20:10 | sun |  | `fetch_ifind_margin_sun` | `fetch.ifind_margin` |
| 20:12 | * |  | `ignition_cluster_leads` | `fetch.ignition_cluster_leads` |
| 20:14 | * |  | `kill_precheck` | `fetch.kill_precheck_job` |
| 20:15 | * |  | `evidence_pack_render_late` | `fetch.evidence_pack_render` |
| 20:17 | daily |  | `ignition_evidence_ledger` | `fetch.ignition_evidence_ledger` |
| 20:19 | mon-fri | ✅ | `emergent_candidates` | `fetch.emergent_candidates` |
| 20:20 | mon-fri | ✅ | `evidence_pack_retry` | `fetch.evidence_pack` |
| 20:20 | mon-fri | ✅ | `holding_basket_daily` | `fetch.holding_basket` |
| 20:20 | mon-fri | ✅ | `tushare_backup_reconcile_late` | `fetch.tushare_backup` |
| 20:22 | daily | ✅ | `break_eve` | `fetch.market_break_jobs` |
| 20:25 | mon-fri | ✅ | `night_settlement` | `fetch.night_settlement` |
| 20:32 | mon-fri | ✅ | `seesaw_pairs` | `fetch.seesaw_pairs` |
| 20:35 | mon-fri | ✅ | `forward_returns_daily` | `fetch.forward_returns_job` |
| 20:40 | 每月 2 日 |  | `company_employees_monthly` | `fetch.company_employees` |
| 20:40 | mon-fri | ✅ | `opportunity_ledger_refill` | `fetch.opportunity_ledger` |
| 20:45 | daily |  | `fetch_share_pledge_retry` | `fetch.intel_jobs` |
| 20:45 | mon-fri | ✅ | `rolling_thresholds` | `fetch.seesaw_pairs` |
| 20:50 | daily |  | `announcement_events_daily` | `fetch.announcement_events` |
| 21:00 | sat |  | `shareholders_refresh_weekly` | `fetch.shareholders_refresh` |
| 21:05 | mon-fri | ✅ | `fetch_eod_lhb_recheck` | `fetch.tushare_lhb` |
| 21:10 | daily |  | `ifind_history_drip` | `fetch.ifind_history_drip` |
| 21:15 | daily |  | `main_driver_daily_late` | `fetch.main_driver_job` |
| 21:25 | mon-fri | ✅ | `path_base_rate` | `fetch.path_base_rate` |
| 21:30 | mon-fri | ✅ | `external_map` | `fetch.external_map` |
| 21:30 | mon-fri | ✅ | `fetch_ifind_etf_fund_2130` | `fetch.ifind_etf_fund` |
| 21:30 | mon-fri | ✅ | `fetch_research_reports_eod` | `fetch.intel_jobs` |
| 21:30 | mon-fri | ✅ | `tushare_supplement_late_retry` | `fetch.intel_jobs` |
| 21:40 | mon-fri | ✅ | `tushare_supplement_completeness_retry` | `fetch.tushare_supplement` |
| 21:45 | mon-fri | ✅ | `reg_line_close` | `fetch.reg_line` |
| 21:50 | mon-fri | ✅ | `chip_persona_supplement` | `fetch.chip_persona` |
| 21:50 | mon-fri | ✅ | `data_vitals_2150` | `fetch.data_vitals` |
| 22,23,0-17:*/5 | daily |  | `evidence_pack_refresh` | `fetch.night_chain_jobs` |
| 22:00 | daily |  | `stock_game_state_recompute` | `fetch.game_state` |
| 22:00 | sun |  | `trade_calendar_sync` | `scheduler.ops_jobs` |
| 22:05 | daily | ✅ | `stock_consensus_recompute` | `fetch.consensus_job` |
| 22:10 | mon-fri | ✅ | `market_dims` | `fetch.market_dims` |
| 22:30 | mon-fri | ✅ | `osint_investor_qa_eod` | `fetch.osint_supplement` |
| 22:40 | mon-fri | ✅ | `company_announcement_late` | `fetch.announcement_job` |
| 22:50 | * |  | `evening_delta_pack` | `fetch.night_chain_jobs` |
| 22:50 | mon-fri | ✅ | `holdings_eod_snapshot` | `fetch.holdings_snapshot` |
| 22:52 | mon-fri | ✅ | `nav_eod_snapshot` | `fetch.holdings_snapshot` |
| 22:54 | mon-fri | ✅ | `invest_readings_after_nav` | `fetch.ops_digest` |
| 23:05 | daily |  | `hard_facts_nightly` | `fetch.hard_facts_job` |
| 23:20 | mon-fri | ✅ | `fetch_ifind_etf_fund_2320` | `fetch.ifind_etf_fund` |
| 23:35 | * |  | `evidence_pack_pre_mr_rebuild` | `fetch.night_chain_jobs` |
| 23:35 | daily |  | `market_game_state_late` | `fetch.game_state` |
| 23:40 | daily |  | `object_cards_night` | `fetch.object_cards` |
| :*/15 | daily |  | `cowork_slot_watchdog` | `scheduler.cowork_slot_watchdog` |

## interval

| 周期 | operation | 模块 |
|---|---|---|
| 10 分钟 | `break_catchup` | `src.fetch.market_break_jobs` |
| 1 分钟 | `cowork_outputs_pusher` | `src.scheduler.cowork_pusher_job` |
| 10 分钟 | `disk_space_guard` | `src.fetch.ops_digest` |
| 10s | `feishu_retry` | `src.scheduler.feishu_retry` |
| 5 分钟 | `fetch_cls_telegraph_5min` | `src.fetch.intel_jobs` |
| 1 小时 | `fetch_foreign_news_hourly` | `src.fetch.intel_jobs` |
| 5 分钟 | `health_check` | `src.scheduler.runtime_jobs` |
| 15 分钟 | `mcp_health_check` | `src.scheduler.mcp_health_check` |
| 30 分钟 | `p0_now_scan` | `src.fetch.p0_now` |
| 20 分钟 | `public_site_export` | `src.fetch.public_site_export` |
| 3660s | `us_daily_archive` | `src.fetch.us_daily_archive` |

## 已停用(在册 · 不注入 scheduler · `enabled=False` 改回 `True` 即回滚)

| operation | 模块 | 停用依据 + 功能去向 |
|---|---|---|
| `design_usage_ledger` | `fetch.design_usage_ledger` | DEC-338(重大修复 W3 · 2026-11-23):用没用账的十个元素(确认表过门 · 冒头槽 · 冒头叫醒 · 新爆线先验 …)都挂在随夜里买单退场的对象上 ⇒ 停写;功能去向 = 读数用没用账 `src/fetch/reading_usage.py`(作业 reading_usage_ledger 交易日 18:15 · 表 reading_usage_ledger · 读函数 unused_readings);表 design_usage_ledger 留作历史;W8 第 9 组起日报改读新账、本作业调的计数函数已是空壳(回滚 = revert 那一组提交) |
| `fetch_ifind_chips` | `fetch.ifind_chips` | 2026-11-06 用户拍板筹码换 tushare cyq_perf 单写(审计 AUDIT-2026-11-06 §3.1② / §3.3 · 这句问财每天实扣行情池 700 万~1,640 万点) ⇒ 首班功能迁到 19:40 `tushare_supplement_evening`(chip_cost_tushare_daily)· 复核班迁到 21:30 `tushare_supplement_late_retry` + 21:40 `tushare_supplement_completeness_retry` · 全部读方改读 chip_cost_tushare_daily · 回滚期至 2026-12-06(改回 True 即恢复) |
| `fetch_ifind_chips_recheck` | `fetch.ifind_chips` | 2026-11-06 用户拍板筹码换 tushare cyq_perf 单写(审计 AUDIT-2026-11-06 §3.1② / §3.3 · 这句问财每天实扣行情池 700 万~1,640 万点) ⇒ 首班功能迁到 19:40 `tushare_supplement_evening`(chip_cost_tushare_daily)· 复核班迁到 21:30 `tushare_supplement_late_retry` + 21:40 `tushare_supplement_completeness_retry` · 全部读方改读 chip_cost_tushare_daily · 回滚期至 2026-12-06(改回 True 即恢复) |
