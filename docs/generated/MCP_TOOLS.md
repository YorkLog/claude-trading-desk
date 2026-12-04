# MCP 工具 × 读写的表(共 220 工具 / 5 本仓 server)

> 🤖 **机器生成 · 请勿手改** —— 改了下次跑就没了。
> 生成命令 `uv run python scripts/gen_system_map.py` · 生成时刻 2026-12-04 18:05
> 判断性内容(为什么这么设计 / 边界在哪)写在 `docs/MAP-*.md`,不写这里。


> DEC-265(2026-10-03)起生产进程面 = 5 个合并 server(工具名不改只换前缀);退役模块原文在 `src/mcp_servers/_retired/`。
> 读口**实际返回的字段名**与**默认参调用体量**(机器采样)见 `MCP_RETURNS.md`。


> `desc#` = description 全文 sha1 前 8 位 · 长度 —— description 是 LLM 真读的契约,
> 漂了没有测试会红(铁律 40.3 #4);哈希变化会出现在本文件的 git diff 里 = 漂移可见。

## `china_market`(36 工具)· 调用名前缀 `mcp__china-invest-china-market__`

| 工具 | 读表 | 写表 | desc# |
|---|---|---|---|
| `classify_stage` | `daily_quotes` | — | `57f47336`·284 |
| `download_research_pdf` | —(外部 API) | — | `64b182c6`·252 |
| `get_actual_controller` | `decisions`, `desk_conditions`, `trade_calendar` | `desk_conditions` | `24145b49`·593 |
| `get_announcement_body` | —(外部 API) | — | `1d7e747c`·765 |
| `get_auction_cancel_rate` | `decisions`, `trade_calendar` | — | `3bf8f16f`·382 |
| `get_auction_snapshot` | `auction_snapshot_daily`, `decisions`, `ths_concept_index`, `ths_concept_member`, `trade_calendar` | — | `8d9b2c45`·387 |
| `get_block_trade_history` | `block_trade_history`, `decisions`, `trade_calendar` | — | `0216030d`·222 |
| `get_block_trade_today` | `block_trade_history` | — | `5dd597a9`·457 |
| `get_board_trade` | `decisions`, `limit_list_daily`, `limit_list_ths_daily`, `ths_concept_daily`, `ths_concept_index`, `ths_concept_member`, `trade_calendar` | — | `3cb71583`·623 |
| `get_cls_telegraph` | `candidate_pool`, `cls_telegraph`, `company_announcement`, `daily_quotes`, `decisions`, `desk_conditions`, `holdings`, `stocks`, `trade_calendar` | `desk_conditions` | `acc27848`·1154 |
| `get_cohort_history` | `actions`, `decisions`, `seats`, `stocks`, `trade_calendar` | — | `309b274e`·527 |
| `get_company_profile` | `company_profile`, `daily_basic_daily`, `main_business_segment`, `stocks` | — | `a92739e6`·774 |
| `get_consensus_eps` | `daily_quotes`, `decisions`, `trade_calendar` | `ifind_wc_call_daily` | `5766bb4b`·466 |
| `get_financial_statement` | —(外部 API) | — | `c57b405b`·283 |
| `get_holder_transfers` | `decisions`, `holder_transfer_events`, `trade_calendar` | — | `17b0eb47`·1036 |
| `get_industry_members` | `daily_basic_daily`, `stocks`, `sw_industry_member`, `ths_concept_index`, `ths_concept_member` | — | `24d1f8e2`·789 |
| `get_insider_trades` | `decisions`, `desk_conditions`, `insider_trades_history`, `trade_calendar` | `desk_conditions` | `00836e7a`·1410 |
| `get_large_order_tick` | `intraday_readings_5min` | — | `84738ae7`·880 |
| `get_large_orders` | `decisions`, `ths_concept_index`, `ths_concept_member`, `trade_calendar` | — | `832c75dc`·858 |
| `get_lhb_detail` | `lhb_list`, `ths_concept_index`, `ths_concept_member` | — | `d563e5c2`·1027 |
| `get_main_capital_flow` | `ifind_individual_capital_flow_daily`, `ths_concept_index`, `ths_concept_member` | — | `5e4ddd6c`·491 |
| `get_order_book_5levels` | —(外部 API) | — | `d20e5de1`·660 |
| `get_realtime_quote_extended` | `daily_quotes` | — | `11133dd7`·2069 |
| `get_research_reports` | `decisions`, `trade_calendar` | — | `4df87ac7`·401 |
| `get_sector_rotation` | `daily_quotes`, `stocks`, `ths_concept_index`, `ths_concept_member` | `stocks` | `b4514e5f`·488 |
| `get_share_pledge_status` | `decisions`, `desk_conditions`, `trade_calendar` | `desk_conditions` | `b9dab5bf`·373 |
| `get_small_cap_ranking` | `daily_quotes`, `stocks` | `stocks` | `f132ba55`·508 |
| `get_stock_daily` | `daily_basic_daily`, `daily_quotes`, `ths_concept_index`, `ths_concept_member` | — | `c16c8f10`·308 |
| `get_stock_intraday` | `decisions`, `intraday_bars_daily`, `ths_concept_index`, `ths_concept_member`, `trade_calendar` | — | `0095a7a1`·416 |
| `get_theme_sentiment` | `daily_quotes`, `stocks`, `ths_concept_index`, `ths_concept_member` | `stocks` | `b574ae4a`·640 |
| `get_top_tier_list` | `seats`, `traders` | — | `c23ed923`·303 |
| `get_trader_profile` | `seats`, `traders` | — | `92301cf6`·199 |
| `get_trader_recent_actions` | `actions`, `decisions`, `stocks`, `trade_calendar` | — | `fbdfdbe2`·117 |
| `health_ping` | `decisions`, `trade_calendar` | — | `b88aa67f`·174 |
| `query_actions_by_scenario` | `actions`, `decisions`, `stocks`, `trade_calendar`, `traders` | — | `f451111c`·412 |
| `search_announcement` | `candidate_pool`, `company_announcement`, `decisions`, `holdings`, `ths_concept_index`, `ths_concept_member`, `trade_calendar` | — | `043a446d`·1430 |

## `external_markets`(27 工具)· 调用名前缀 `mcp__china-invest-external-markets__`

| 工具 | 读表 | 写表 | desc# |
|---|---|---|---|
| `get_ah_premium` | `ah_premium_daily`, `decisions`, `stocks`, `trade_calendar` | — | `60e2155d`·507 |
| `get_basis_anomaly_check` | `futures_basis_daily` | — | `3b5332d6`·1239 |
| `get_cftc_cot` | `futures_basis_daily` | — | `7e2be6c2`·462 |
| `get_china_macro` | `china_macro_monthly` | — | `4c17d6f3`·549 |
| `get_czce_position_rank` | `decisions`, `futures_basis_daily`, `trade_calendar` | — | `300a30e7`·224 |
| `get_dce_position_rank` | `decisions`, `futures_basis_daily`, `trade_calendar` | — | `df423ad1`·609 |
| `get_fred_series` | —(外部 API) | — | `818d3231`·535 |
| `get_futures_inventory` | —(外部 API) | — | `24e9b75b`·345 |
| `get_futures_main_quotes` | `futures_basis_daily` | — | `499dbc70`·347 |
| `get_futures_minute_quotes` | `futures_basis_daily` | — | `de9ac998`·470 |
| `get_futures_news_archive` | `futures_news_archive` | — | `96e84646`·821 |
| `get_futures_quotes_archive` | `futures_quotes_archive` | — | `90e12719`·439 |
| `get_global_futures_spot` | `futures_basis_daily` | — | `3a10ca71`·666 |
| `get_hk_stock_daily` | —(外部 API) | — | `8cdd435a`·522 |
| `get_hog_inventory` | —(外部 API) | — | `91d898ab`·555 |
| `get_index_futures_basis` | `futures_basis_daily`, `index_futures_basis_daily` | — | `e23f38ee`·925 |
| `get_position_rank_history` | `futures_position_rank_archive` | — | `03b9949b`·813 |
| `get_position_rank_sum` | `decisions`, `futures_basis_daily`, `trade_calendar` | — | `e84e33f3`·504 |
| `get_sec_filings` | —(外部 API) | — | `c0aa6bcd`·271 |
| `get_shfe_position_rank` | `decisions`, `futures_basis_daily`, `trade_calendar` | — | `9e27d1ba`·223 |
| `get_southbound_flow` | —(外部 API) | — | `a7df7ad9`·198 |
| `get_swine_spot_archive` | `swine_spot_archive` | — | `2f3a40ed`·485 |
| `get_swine_spot_prices` | —(外部 API) | — | `955e793d`·377 |
| `get_treasury_futures` | —(外部 API) | — | `a108742b`·345 |
| `get_us_stock_daily` | `decisions`, `trade_calendar` | — | `e3229440`·846 |
| `health_ping` | `decisions`, `trade_calendar` | — | `b88aa67f`·174 |
| `search_us_peers` | —(外部 API) | — | `cc7bee92`·229 |

## `ledger_read`(44 工具)· 调用名前缀 `mcp__china-invest-ledger-read__`

| 工具 | 读表 | 写表 | desc# |
|---|---|---|---|
| `get_decision` | `decisions` | — | `4e1403f4`·262 |
| `get_holding` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `volume_surge_daily` | — | `7e0d853d`·780 |
| `get_holdings_summary` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `volume_surge_daily` | — | `d5fc5114`·669 |
| `health_ping` | `decisions`, `trade_calendar` | — | `b88aa67f`·174 |
| `list_active_holdings` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `volume_surge_daily` | — | `ba048bd2`·4276 |
| `list_candidate_pool` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `candidate_pool`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `volume_surge_daily` | — | `5e28de94`·1712 |
| `list_early_candidates` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `volume_surge_daily` | — | `7306b671`·1120 |
| `list_holding_theses` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holding_thesis`, `holdings`, `playbook_outcomes`, `stocks`, `volume_surge_daily` | — | `a312b64a`·2669 |
| `list_trade_plans` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trade_plans`, `volume_surge_daily` | — | `feaba4dc`·1576 |
| `list_trigger_ledger` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trigger_ledger`, `volume_surge_daily` | — | `5e267c9e`·2666 |
| `query_battle_plan` | `account_equity_daily`, `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `capital_flows`, `daily_quotes`, `decisions`, `desk_arrival_pending`, `desk_directives`, `desk_gate_rejections`, `desk_quick_check_rejections`, `env_gear_daily`, `env_intraday_state`, `etf_daily_quotes`, `exit_quality_daily`, `holding_cycles`, `holdings`, `intraday_analysis`, `line_tick_5min`, `market_state_daily`, `playbook_outcomes`, `stocks`, `ths_concept_member`, `trade_calendar`, `trigger_ledger`, `volume_surge_daily` | `env_gear_daily` | `c43dd5f4`·2594 |
| `query_cash_ledger` | `cash_ledger`, `holdings` | — | `51f5236e`·351 |
| `query_decision_aggregates` | `decisions` | — | `b59a38d6`·1826 |
| `query_decision_prior` | —(外部 API) | — | `3ff2a31a`·1131 |
| `query_decisions` | `decisions` | — | `f6809a31`·3402 |
| `query_direction_stage` | `active_directions`, `decisions`, `direction_stage_daily`, `trade_calendar` | `active_directions`, `direction_stage_daily` | `6c9eef45`·1688 |
| `query_divergence_scorecard` | `decisions`, `stocks`, `trade_calendar` | — | `755accfe`·886 |
| `query_event_calendar` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `event_calendar`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trade_calendar`, `volume_surge_daily` | — | `789596b0`·624 |
| `query_event_inbox` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `event_inbox`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trade_calendar`, `volume_surge_daily` | `company_announcement` | `5b6c32ef`·893 |
| `query_evidence_kind_ledger` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `ignition_evidence_ledger`, `playbook_outcomes`, `stocks`, `trade_calendar`, `volume_surge_daily` | — | `103494be`·694 |
| `query_exit_quality` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `desk_directives`, `exit_quality_daily`, `holding_cycles`, `holdings`, `intraday_bars_daily`, `playbook_outcomes`, `stocks`, `volume_surge_daily` | `exit_quality_daily` | `4ec73ee9`·2394 |
| `query_external_map` | `decisions`, `trade_calendar` | `external_link_daily` | `eb202ef4`·661 |
| `query_falsifier_scorecard` | `decisions`, `stocks`, `trade_plans` | — | `6142155c`·871 |
| `query_frozen_baseline` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trade_calendar`, `volume_surge_daily` | — | `4879bb5e`·950 |
| `query_market_dims` | `decisions`, `market_dims_daily`, `trade_calendar` | `market_dims_daily` | `199cffa3`·711 |
| `query_member_ledger` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `mainline_member_ledger`, `playbook_outcomes`, `stocks`, `trade_calendar`, `volume_surge_daily` | — | `f5ea5f82`·1022 |
| `query_object_card` | `card_judgement`, `decisions`, `line_member_tick`, `object_card_night`, `stocks`, `trade_calendar` | `object_card_night` | `1e9ebd9b`·2786 |
| `query_path_base_rate` | `decisions`, `path_base_rate_daily`, `trade_calendar` | `path_base_rate_daily` | `0ecc1637`·622 |
| `query_pending_rulings` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `desk_arrival_pending`, `desk_directives`, `event_inbox`, `exit_quality_daily`, `holding_cycles`, `holding_thesis`, `holdings`, `mechanical_precheck_daily`, `playbook_outcomes`, `redflag_daily`, `stocks`, `trade_plans`, `trigger_ledger`, `volume_surge_daily` | — | `90f684b2`·3789 |
| `query_pending_work` | `pending_work` | `pending_work` | `dfbd8366`·1525 |
| `query_playbook_outcomes` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trigger_ledger`, `volume_surge_daily` | — | `48e571a3`·1886 |
| `query_pushed_cards` | `accounts`, `alert_history`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trade_calendar`, `volume_surge_daily` | — | `9529c48c`·775 |
| `query_quick_review` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `chip_persona_daily`, `daily_basic_daily`, `daily_quotes`, `decisions`, `desk_directives`, `etf_daily_quotes`, `exit_quality_daily`, `holding_cycles`, `holdings`, `intraday_analysis`, `playbook_outcomes`, `stock_consensus_daily`, `stock_game_state_daily`, `stock_main_driver_daily`, `stock_structure_price`, `stocks`, `trade_calendar`, `trigger_ledger`, `volume_surge_daily` | — | `9c0d6322`·2181 |
| `query_reflections` | `reflections` | — | `613fcfb0`·1883 |
| `query_reg_line` | `card_judgement`, `decisions`, `reg_line_evidence`, `trade_calendar` | `reg_line_evidence` | `a40135b1`·537 |
| `query_research_scorecard` | `decisions`, `research_call_ledger`, `trade_calendar` | `research_call_ledger` | `e593d30d`·1208 |
| `query_scorecards` | `book_ledger_daily`, `decisions`, `line_state_ruling`, `line_tick_5min`, `object_role_ruling`, `ruler_scorecard_daily`, `ruling_judgement_daily`, `scorecard_cells_daily`, `stock_line_ruling`, `trade_calendar` | `ruling_judgement_daily` | `84e351cd`·1366 |
| `query_scout_ledger` | `mainline_scout_ledger` | — | `7d3b4ca6`·1206 |
| `query_t1_qualifier` | `decisions`, `limit_list_daily`, `t1_qualifier_daily`, `trade_calendar` | `t1_qualifier_daily` | `1e330762`·1879 |
| `query_three_section_ledger` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `desk_arrival_pending`, `desk_directives`, `desk_pass_ledger`, `desk_quick_check_rejections`, `exit_quality_daily`, `holding_cycles`, `holdings`, `intraday_analysis`, `intraday_bars_daily`, `limit_list_daily`, `playbook_outcomes`, `stocks`, `trade_calendar`, `trade_plans`, `trigger_ledger`, `volume_surge_daily` | `playbook_outcomes` | `e5721f93`·1160 |
| `query_unreflected_failures` | —(外部 API) | — | `f34774dd`·2736 |
| `query_volume_surge` | `accounts`, `baseline_picks_daily`, `battle_plan_daily`, `daily_quotes`, `decisions`, `desk_arrival_pending`, `desk_directives`, `desk_pass_ledger`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `stocks`, `trade_calendar`, `trade_plans`, `trigger_ledger`, `volume_surge_daily` | — | `bbf95d42`·965 |
| `query_weekly_readings` | `account_equity_daily`, `battle_plan_daily`, `benchmark_quotes`, `card_judgement`, `daily_quotes`, `decisions`, `desk_arrival_pending`, `desk_directives`, `env_gear_daily`, `etf_daily_quotes`, `etf_fund_daily`, `holding_cycles`, `intraday_bars_daily`, `opportunity_baseline_daily`, `opportunity_ledger_daily`, `reading_usage_ledger`, `stk_limit_daily`, `stocks`, `trade_calendar` | — | `6c9bcecd`·4192 |
| `query_winrate_strata` | `decision_winrate_strata`, `decisions`, `trade_calendar` | — | `3582e8e0`·3687 |

## `query_intraday`(79 工具)· 调用名前缀 `mcp__china-invest-query-intraday__`

| 工具 | 读表 | 写表 | desc# |
|---|---|---|---|
| `adhoc_readonly_sql` | —(外部 API) | — | `66600777`·2247 |
| `get_early_footprint` | `early_footprint_scores` | — | `f7fe176f`·416 |
| `get_intraday_analysis` | `intraday_analysis` | — | `6cb82e14`·243 |
| `health_ping` | `decisions`, `trade_calendar` | — | `b88aa67f`·174 |
| `query_active_directions` | `active_directions`, `coverage_universe`, `daily_quotes` | `coverage_universe` | `edfc348c`·2552 |
| `query_actual_controller` | `actual_controller_snapshot` | — | `f97f0580`·448 |
| `query_alpha158_factors` | `daily_quotes` | — | `923f0eee`·695 |
| `query_benchmark_quotes` | `benchmark_quotes` | — | `59d58ddd`·645 |
| `query_block_trade_history` | `block_trade_history`, `decisions`, `trade_calendar` | — | `fbd0e631`·532 |
| `query_block_trade_summary` | `block_trade_daily_summary` | — | `37719ab8`·401 |
| `query_broker_recommend` | `broker_recommend_monthly` | — | `6864535e`·348 |
| `query_china_macro` | `china_macro_monthly` | — | `9a5ef0e2`·813 |
| `query_chip_distribution` | `chip_cost_tushare_daily` | — | `81e8c681`·726 |
| `query_cluster_phase_overrides` | `cls_telegraph`, `cluster_phase_override`, `company_announcement`, `daily_quotes`, `intraday_analysis`, `limit_list_daily`, `market_mainline_daily`, `stock_line_ruling`, `stock_main_driver_daily`, `stocks` | — | `3e118d22`·780 |
| `query_company_profile` | `company_profile`, `stocks` | — | `289a8a11`·438 |
| `query_concept_flow` | `concept_flow_history`, `ths_concept_index`, `trade_calendar` | — | `3704dd26`·2504 |
| `query_consensus_revision` | `consensus_report_rc`, `daily_basic_daily` | — | `5fdcf1f0`·2604 |
| `query_constant_registry` | `constant_registry` | — | `f3c0b04f`·1166 |
| `query_daily_basic` | `daily_basic_daily` | — | `2ff8ca25`·2278 |
| `query_daily_quotes` | `daily_quotes` | — | `a477d98b`·2014 |
| `query_dividend_events` | `dividend_events` | — | `c185bc88`·364 |
| `query_early_footprint` | `early_footprint_scores` | — | `169bba6c`·1309 |
| `query_earnings_express` | `earnings_express` | — | `23420259`·607 |
| `query_earnings_forecast` | `earnings_forecast` | — | `8ef9c315`·747 |
| `query_etf_fund_daily` | `decisions`, `etf_fund_daily`, `trade_calendar` | — | `4e02918d`·620 |
| `query_exposure_series` | `holdings_eod_snapshot`, `nav_eod_snapshot` | — | `9e2d3768`·749 |
| `query_financial_statements` | `financial_statements` | — | `488794d2`·1376 |
| `query_form_base_rate` | `daily_quotes`, `financial_statements` | — | `343b6bd9`·1436 |
| `query_fund_crowding` | `daily_quotes`, `fund_portfolio_quarterly`, `fund_sector_allocation_quarterly`, `stocks`, `sw_industry_member` | `fund_sector_allocation_quarterly` | `4d050bf9`·1537 |
| `query_futures_basis` | `decisions`, `futures_basis_daily`, `trade_calendar` | — | `03022d53`·345 |
| `query_futures_daily` | `futures_daily_archive` | — | `42ac75c8`·675 |
| `query_game_state` | `stock_game_state_daily` | — | `a4266255`·2902 |
| `query_hog_inventory` | `hog_inventory_monthly` | — | `9f182c13`·1222 |
| `query_holder_trade` | `holder_trade` | — | `e1fcf7d3`·1149 |
| `query_hot_keywords` | `hot_keywords_daily` | — | `a29369e6`·389 |
| `query_hot_money_detail` | `hot_money_detail`, `hot_money_detail_ts`, `lhb_list` | — | `c9123057`·1044 |
| `query_hot_money_list` | `hot_money_detail` | — | `d640f7eb`·715 |
| `query_hot_rank` | `hot_rank_daily` | — | `dae2f98c`·795 |
| `query_index_valuation` | `index_valuation_daily` | — | `4ace5cb7`·939 |
| `query_individual_capital_flow` | `ifind_individual_capital_flow_daily`, `intraday_analysis`, `tdx_stock_daily` | — | `389ac71b`·1844 |
| `query_industry_flow` | `industry_flow_history`, `trade_calendar` | — | `f97f4d79`·2322 |
| `query_industry_index` | `ths_concept_daily`, `ths_concept_index` | — | `47e7f252`·413 |
| `query_insider_trades` | `decisions`, `insider_trades_history`, `trade_calendar` | — | `025c0495`·1909 |
| `query_institution_survey` | `institution_survey` | — | `47b138e6`·1330 |
| `query_intraday` | `decisions`, `intraday_analysis`, `trade_calendar` | — | `ed83e29e`·751 |
| `query_intraday_path` | `intraday_bars_daily` | — | `da63510e`·1088 |
| `query_intraday_readings` | `decisions`, `intraday_analysis`, `intraday_readings_5min`, `ths_concept_index`, `ths_concept_member`, `trade_calendar` | `intraday_analysis` | `4bc63124`·1808 |
| `query_investor_qa` | `investor_qa` | — | `3844f107`·895 |
| `query_lhb_inst_detail` | `hot_money_detail`, `hot_money_detail_ts`, `lhb_inst`, `lhb_list` | — | `434fc6a7`·1356 |
| `query_lhb_list` | `lhb_list` | — | `7664563e`·1801 |
| `query_limit_cpt_daily` | `limit_cpt_daily` | — | `8d620a6a`·678 |
| `query_limit_daily` | `decisions`, `stk_limit_daily`, `trade_calendar` | — | `f1fa9ba8`·310 |
| `query_limit_list_daily` | `limit_list_daily` | — | `329f19ba`·964 |
| `query_line_attribution` | `active_directions`, `daily_quotes`, `decisions`, `holdings`, `limit_list_daily`, `market_mainline_daily`, `stock_line_ruling`, `stock_main_driver_daily`, `stocks`, `trade_calendar` | — | `6030d16a`·1465 |
| `query_macro_leverage` | `macro_leverage_yearly` | — | `6cd999a3`·391 |
| `query_main_business_segment` | `main_business_segment` | — | `a1836cff`·2531 |
| `query_managers_roster` | `stk_managers_roster` | — | `ce2a2e7b`·390 |
| `query_margin` | `margin_detail_daily`, `margin_summary_daily` | — | `1e0bbf38`·360 |
| `query_market_capital_flow` | `market_capital_flow_daily` | — | `0d29ac08`·640 |
| `query_market_game_state` | `market_game_state_daily` | — | `7b824af8`·819 |
| `query_redflags` | `active_directions`, `chip_cost_tushare_daily`, `decisions`, `hard_facts`, `ifind_individual_capital_flow_daily`, `limit_list_daily`, `market_mainline_daily`, `redflag_daily`, `stocks`, `t1_gene_daily`, `t1_qualifier_daily`, `ths_concept_member`, `trade_calendar` | — | `44010f9b`·1460 |
| `query_regime` | `daily_regime` | — | `145b1b81`·305 |
| `query_regime_context` | `regime_context` | — | `84a89c1d`·821 |
| `query_repurchase` | `repurchase_announcements` | — | `ca68bcad`·568 |
| `query_research_reports` | `research_reports` | — | `432787c7`·1965 |
| `query_rule_budget` | `rule_budget_snapshot` | — | `39bcd6df`·709 |
| `query_sector_radar` | `sector_state_daily` | — | `3e0b0ac9`·1189 |
| `query_sentiment_phase` | `sentiment_phase_daily` | — | `5d254087`·1407 |
| `query_share_float_unlock` | `share_float_unlock` | — | `7169db68`·1112 |
| `query_share_pledge` | `share_pledge_history` | — | `c9a6debd`·908 |
| `query_shareholders_history` | `shareholders_history` | — | `934fc1b0`·456 |
| `query_small_cap_ranking` | `ifind_small_cap_ranking_daily`, `stocks` | — | `09399040`·688 |
| `query_southbound_flow` | `southbound_flow_daily` | — | `7f31a48d`·1285 |
| `query_stk_surv` | `stk_surv_records` | — | `6dfc6a2d`·315 |
| `query_stock_dimensions` | `capital_flow_dc_daily`, `chip_cost_tushare_daily`, `exchange_alert_daily`, `hot_money_detail_ts`, `moneyflow_l2_daily`, `seasoned_offering`, `tdx_stock_daily`, `tech_factor_daily` | — | `3551ea73`·1593 |
| `query_sw_industry_valuation` | `sw_industry_daily` | — | `61c368a9`·735 |
| `query_tdx_board` | `tdx_board_daily`, `tdx_board_index` | — | `f56fd9b4`·747 |
| `query_theme_index` | `ths_concept_daily`, `ths_concept_index`, `ths_concept_member` | — | `013dca9f`·478 |
| `resolve_security` | `company_profile`, `stocks` | — | `f3ee1faf`·859 |

## `record_decision`(34 工具)· 调用名前缀 `mcp__china-invest-record-decision__`

| 工具 | 读表 | 写表 | desc# |
|---|---|---|---|
| `append_direction_delta` | —(外部 API) | — | `31b338d8`·648 |
| `consume_direction_deltas` | —(外部 API) | — | `91af60a8`·620 |
| `consume_event_inbox` | —(外部 API) | `event_inbox` | `84d6f95c`·673 |
| `desk_act` | `account_equity_daily`, `battle_plan_daily`, `capital_flows`, `catalyst_disposals`, `decisions`, `desk_arrival_pending`, `desk_conditions`, `desk_directives`, `desk_gate_rejections`, `desk_initiative_answers`, `desk_pass_ledger`, `desk_quick_check_rejections`, `env_gear_daily`, `env_intraday_state`, `etf_daily_quotes`, `hard_facts`, `holdings`, `intraday_analysis`, `line_tick_5min`, `stocks`, `ths_concept_member`, `trade_calendar`, `trigger_ledger` | `battle_plan_daily`, `catalyst_disposals`, `decisions`, `desk_arrival_pending`, `desk_conditions`, `desk_directives`, `desk_initiative_answers`, `desk_pass_ledger`, `desk_watch_names`, `env_gear_daily`, `fact_polarity_rulings` | `f5077491`·4538 |
| `edit_direction_list_item` | `active_directions`, `coverage_universe`, `daily_quotes` | `active_directions`, `coverage_universe` | `8b6a06fd`·1537 |
| `health_ping` | `decisions`, `trade_calendar` | — | `b88aa67f`·174 |
| `manage_pending_work` | `pending_work` | `pending_work` | `bdfe62f9`·2457 |
| `manage_trigger` | `decisions`, `desk_arrival_pending`, `desk_directives`, `etf_daily_quotes`, `holdings`, `intraday_analysis`, `line_tick_5min`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `candidate_pool`, `trade_plans`, `trigger_ledger` | `3ff93fbc`·2146 |
| `mark_fast_track` | —(外部 API) | — | `0f5cdc48`·507 |
| `record_active_direction` | `active_directions`, `coverage_universe`, `daily_quotes`, `decisions`, `market_mainline_daily`, `stocks`, `trade_calendar` | `active_directions`, `coverage_universe`, `direction_stage_daily` | `2437037e`·8867 |
| `record_battle_plan` | `battle_plan_daily`, `daily_quotes`, `decisions`, `desk_directives`, `env_gear_daily`, `holdings`, `line_member_tick`, `line_tick_5min`, `market_snapshot_5min`, `stock_consensus_daily`, `trade_calendar` | `env_gear_daily` | `8d16a5db`·2538 |
| `record_capital_flow` | `accounts`, `capital_flows`, `decisions`, `holdings`, `trade_calendar` | `accounts`, `capital_flows` | `ae4899cf`·575 |
| `record_card_judgement` | `card_judgement`, `decisions`, `object_card_night`, `trade_calendar` | `card_judgement`, `desk_watch_names` | `ff642d8d`·1505 |
| `record_cluster_phase_override` | —(外部 API) | — | `30cc4038`·849 |
| `record_cluster_ruling` | `decisions`, `trade_calendar` | — | `0a6f7fe4`·1393 |
| `record_decision` | `active_directions`, `battle_plan_daily`, `candidate_pool`, `cash_ledger`, `daily_quotes`, `decisions`, `desk_arrival_pending`, `desk_directives`, `desk_gate_rejections`, `desk_quick_check_rejections`, `driver_board_lifecycle_daily`, `etf_daily_quotes`, `exit_quality_daily`, `financial_statements`, `holdings`, `intraday_analysis`, `limit_list_daily`, `market_mainline_daily`, `sentiment_phase_daily`, `stock_main_driver_daily`, `stocks`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `candidate_pool`, `decisions`, `desk_arrival_pending`, `desk_directives`, `desk_gate_rejections`, `desk_quick_check_rejections` | `e2f03251`·6392 |
| `record_event_calendar` | `decisions`, `trade_calendar` | `event_calendar` | `18d78089`·815 |
| `record_execution` | `accounts`, `candidate_pool`, `daily_quotes`, `decisions`, `desk_directives`, `etf_daily_quotes`, `exit_quality_daily`, `holding_thesis`, `holdings`, `stocks`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `candidate_pool`, `decisions`, `desk_directives`, `holding_thesis`, `holdings`, `trigger_ledger` | `4553926e`·1482 |
| `record_intraday_analysis` | `intraday_analysis` | `intraday_analysis` | `11666706`·1323 |
| `record_line_leader` | —(外部 API) | — | `4726c1e8`·881 |
| `record_line_ruling` | `decisions`, `hard_facts`, `intraday_analysis`, `line_member_tick`, `line_state_ruling`, `line_tick_5min`, `market_mainline_daily`, `object_rejudge_facts`, `object_role_ruling`, `stock_line_ruling`, `ths_concept_index`, `ths_concept_member`, `trade_calendar` | `line_state_ruling`, `object_rejudge_facts`, `object_role_ruling` | `842eee53`·1573 |
| `record_market_state_ruling` | `benchmark_quotes`, `decisions`, `env_gear_daily`, `intraday_analysis`, `limit_list_daily`, `market_state_daily`, `sentiment_phase_daily`, `trade_calendar` | `market_state_daily` | `63d45dd4`·669 |
| `record_reflection` | `daily_quotes`, `decisions`, `desk_directives`, `exit_quality_daily`, `holding_cycles`, `holdings`, `playbook_outcomes`, `recommendation_outcomes`, `reflections`, `stocks`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `reflections` | `680fd8e6`·2329 |
| `record_scout_eval` | `decisions`, `mainline_scout_ledger`, `trade_calendar` | `mainline_scout_ledger` | `9f366ba1`·1842 |
| `record_trade_plan` | `daily_quotes`, `decisions`, `desk_arrival_pending`, `desk_directives`, `etf_daily_quotes`, `holding_thesis`, `holdings`, `limit_list_daily`, `market_mainline_daily`, `trade_plans`, `trigger_ledger` | `candidate_pool`, `holding_thesis`, `trade_plans`, `trigger_ledger` | `dc89de43`·1878 |
| `review_trade_plan` | `decisions`, `desk_arrival_pending`, `desk_directives`, `etf_daily_quotes`, `holdings`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `candidate_pool`, `trade_plans`, `trigger_ledger` | `49b34d58`·1052 |
| `rule_sector_taxonomy` | `active_directions`, `sector_taxonomy_map`, `sw_industry_member`, `tdx_board_index`, `ths_concept_index`, `ths_concept_member` | `sector_taxonomy_map` | `89706855`·727 |
| `set_account_cash` | `accounts`, `decisions`, `holdings`, `trade_calendar` | `accounts`, `cash_ledger` | `f98963e1`·270 |
| `set_holding_divergence` | `daily_quotes`, `decisions`, `exit_quality_daily`, `holding_thesis`, `holdings`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `holding_thesis` | `28655b1f`·966 |
| `update_holding_kill_condition` | `battle_plan_daily`, `daily_quotes`, `decisions`, `desk_directives`, `env_gear_daily`, `etf_daily_quotes`, `exit_quality_daily`, `holdings`, `stocks`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `env_gear_daily` | `853b479e`·2673 |
| `update_key_stock_prices` | —(外部 API) | — | `392c2f12`·1959 |
| `update_parallel_sector_status` | `active_directions`, `coverage_universe`, `daily_quotes` | `active_directions`, `coverage_universe` | `87d12ca2`·794 |
| `upsert_holding_thesis` | `battle_plan_daily`, `daily_quotes`, `decisions`, `desk_directives`, `env_gear_daily`, `etf_daily_quotes`, `exit_quality_daily`, `holding_thesis`, `holdings`, `stocks`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `env_gear_daily`, `holding_thesis` | `c5a78026`·4099 |
| `void_execution` | `cash_ledger`, `daily_quotes`, `decisions`, `desk_directives`, `exit_quality_daily`, `holding_cycles`, `holding_thesis`, `holdings`, `trade_calendar`, `trade_plans`, `trigger_ledger` | `cash_ledger`, `decisions`, `desk_directives`, `holding_cycles`, `holdings` | `f1c8b8e6`·679 |

