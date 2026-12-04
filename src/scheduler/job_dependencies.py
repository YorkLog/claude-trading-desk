"""同时段 cron job 之间的**已知依赖**(下游要吃上游同一轮的产出)· 单一真相 · 2026-10-16

## 为什么有这张表

2026-10-16 一天撞了两次同型:① 10:00 / 13:30 盘中相位快照与涨停池 15 分钟槽同一秒触发,13 个交易日天天读上一槽;
② 17:20 基础池兜底与 tushare 应急收盘行同分钟,兜底 13.6 ms 判「收盘行未写」就走,下游申万估值空等 21 分钟。
两次都是「阈值 / 判据 / 写口单查全对,错在两条 cron 撞在一起而依赖没写」。全表扫描(同日 · 201 个 cron job ·
146 对候选读写交叉 · 逐对读代码)另抓到 2 对真依赖,其余是同表不同 task_id / 共享状态表 / 轮询读方 / 交易日与非交易日互斥。
审计件 `docs/audits/AUDIT-2026-10-16-same-minute-cron-deps.md`。

## 两种处理(守卫 `tests/unit/test_job_dependencies.py`)

- `wait`:下游代码里等上游这一轮落库(有上限 · 超时照跑并写明用的是哪一轮)—— 守卫核「等待标记(等待函数 / 等待上限常量)真在下游 job 函数体或它调的本模块函数里」。
- `gap`:下游触发时刻晚于上游至少 `min_gap_s` 秒(按真实 cron 在交易日 / 复市前一天两类日子上算)—— 守卫逐班核。

新加 / 改时刻的 job 若要吃另一个 job 当天的产出,往这里登记一条;改了时刻让间隔不够 ⇒ 守卫红。

## 两种关系各一个字段(W1a · 2026-11-23 · W0-SPEC §1.12 末条 · 作业依赖并成一处)

- `DEPENDENCIES`:**同分钟先后**(下游要吃上游同一轮的产出 · wait / gap)—— 上面那张;
- `REFILL_RECOMPUTE`:**补数后重算谁**(表越线 ⇒ `src/fetch/auto_refill.py` 重取该表后要重算哪些下游)—— 原住 `config/auto_refill.yaml`
  各表的 `downstream`(4 对 · 一对不丢)· 补数命令本身(`refill`)仍在 yaml。两者回答的不是同一件事,不合成一个字段。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Dep:
    upstream: str
    downstream: str
    what: str
    handling: str  # "wait" | "gap"
    #: handling=gap:下游至少晚上游几秒 · handling=wait:下游 job 函数体里必须调用的等待函数名
    min_gap_s: int = 0
    wait_fn: str = ""


DEPENDENCIES: tuple[Dep, ...] = (
    Dep(
        "cross_day_readings",
        "main_driver_daily",
        "票与板块跨日读数当晚行(19:45)→ 主驱动的跨日强势层读 `stock_cross_day_daily`(20:05 · `main_driver_job._SQL_CROSS_DAY_STRONG`)· DEC-342 批 1",
        "gap",
        min_gap_s=1200,
    ),
    Dep(
        "cross_day_readings",
        "mainline_close",
        "板块跨日读数当晚行(19:45)→ 主线度收盘行的板块趋势度(19:50)· DEC-342 批 1",
        "gap",
        min_gap_s=300,
    ),
    Dep(
        "fetch_ifind_etf_fund_2320",
        "market_game_state_late",
        "ETF 份额晚班(23:20)→ 市场博弈晚版用当日份额补算当日行(23:35)· DEC-342 批 1",
        "gap",
        min_gap_s=900,
    ),
    Dep(
        "mainline_close",
        "rolling_thresholds",
        "主线度收盘行(19:50)→ 滚动门槛的主线度 / 活跃成员取样(20:45)· DEC-342 批 1",
        "gap",
        min_gap_s=3300,
    ),
    Dep(
        "tushare_backup_reconcile_boards",
        "main_driver_daily",
        "烧穿夜 tushare 板块日 K 补缺(19:40 · tushare `ths_daily` 实测 ~19:00 才发布)→ 主驱动读 `ths_concept_daily`(20:05)· DEC-321",
        "gap",
        min_gap_s=1200,
    ),
    Dep(
        "tushare_backup_reconcile",
        "basic_pool_fallback",
        "行情池烧穿日 tushare 应急收盘行 → 估值 / 涨跌停价回落(要收盘行在)",
        "wait",
        wait_fn="_READY_WAIT_S",
    ),
    Dep(
        "fetch_limit_up_15min",
        "sentiment_phase_rt_1000",
        "涨停池 10:00 槽 → 盘中相位粗估(同一秒触发 · 13 天读上一槽)",
        "wait",
        wait_fn="_RT_SLOT_WAIT_S",
    ),
    Dep(
        "fetch_limit_up_15min",
        "sentiment_phase_rt_1330",
        "涨停池 13:30 槽 → 盘中相位粗估",
        "wait",
        wait_fn="_RT_SLOT_WAIT_S",
    ),
    Dep(
        "intraday_readings_job",
        "intraday_readiness",
        "5 分钟读数表 09:55 槽 → 盘中就绪包(同一秒触发 · 读数表 p90 51 s 最慢 94 s)",
        "wait",
        wait_fn="wait_readings_slot",
    ),
    Dep(
        "intraday_readings_job",
        "endgame_readiness",
        "5 分钟读数表 13:55 槽 → 尾盘就绪包",
        "wait",
        wait_fn="wait_readings_slot",
    ),
    Dep(
        "fetch_limit_up_15min",
        "intraday_readings_job",
        "涨停池 15 分钟槽 → 5 分钟读数表的涨停数 / 连板读数(:00 / :15 / :30 / :45 同一秒 · 涨停池最慢 3.4 s)",
        "wait",
        wait_fn="wait_limit_slot",
    ),
    # W7b B4(DEC-338 · 2026-11-23):收盘一页第一屏 = 当天机会账 ⇒ 等机会账作业这一轮落回执
    #   (`desk_face_cards._wait_opportunity_ledger` · 上限 `OPPORTUNITY_WAIT_S` 240 秒 · 超时照推并在卡上写明)
    Dep(
        "opportunity_ledger_close",
        "close_page",
        "机会账 15:10 当日那一轮 → 收盘一页 15:10(同一分钟触发 · 第一屏读当天机会账 · 等它的作业回执 ≤240 秒)",
        "wait",
        wait_fn="_wait_opportunity_ledger",
    ),
    # 🔴 DEC-338(W2a / W2b):方向反过来了 —— 读数作业每拍落「线 × 时刻」与成员表,线脉搏只读它们出线事件;
    #    原「线脉搏确认事件 → 读数池已确认线成员桶 / 冰点盘中放行读主攻线封板」那条边的两个读方都已退(读数作业不再读线脉搏)
    Dep(
        "intraday_readings_job",
        "line_pulse",
        "读数作业(:x0:00 / :x5:00)落这一拍的 line_tick_5min 与 line_member_tick → 线脉搏(:x3:30)读 ≤ 此刻最新一拍出线事件"
        "(读的那一拍在 210 s 前开跑 · 离下一拍开跑还有 90 s;一拍没落完 ⇒ 线脉搏读到上一拍,晚一拍不算错 · "
        "读数作业一拍的实测耗时待回放验收补)",
        "gap",
        min_gap_s=90,
    ),
    Dep(
        "intraday_readings_job",
        "tactic_events",
        "5 分钟读数表 → 战术事件(设计即「读数表之后 2 分钟」· 读数表最慢 94 s)",
        "gap",
        min_gap_s=110,
    ),
    # 开盘两轮(09:31 / 09:33 · 同一个 `run_intraday_readings`)同样落线表与成员表 ⇒ 同样是线脉搏 / 战术事件的上游
    # (集成评审 N13 · 此前只登了常规那两条)。间隔按真实触发时刻登:比常规轮紧,读到上一拍不算错。
    Dep(
        "intraday_readings_open",
        "line_pulse",
        "开盘两轮读数(09:31:00 / 09:33:00)落 line_tick_5min 与 line_member_tick → 线脉搏第一拍 09:33:30"
        "(离 09:31 那轮 150 s · 离 09:33 那轮只有 30 s:09:33 那轮多半没落完 ⇒ 这一拍读到 09:31 那拍,晚一拍不算错 · "
        "线成形要两拍相隔 ≥270 秒 ⇒ 最早 09:40 那拍,开盘轮只影响线起 / 扩散的早晚)",
        "gap",
        min_gap_s=30,
    ),
    Dep(
        "intraday_readings_open",
        "tactic_events",
        "开盘两轮读数(09:31:00 / 09:33:00)→ 战术事件 09:32:00(离 09:31 那轮 60 s · 读数表 p90 51 s 最慢 94 s ⇒ "
        "偶尔读到竞价拍,下一班 09:37 读到开盘两轮)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "evening_backfill",
        "regime_context_rebuild_evening",
        "当天过期表补跑(重跑写方)→ 夜间环境重建",
        "gap",
        min_gap_s=420,
    ),
    Dep(
        "evening_backfill",
        "stock_game_state",
        "当天过期表补跑 → 个股博弈表",
        "gap",
        min_gap_s=420,
    ),
    Dep(
        "evening_backfill",
        "evidence_pack_build",
        "当天过期表补跑 → 证据包",
        "gap",
        min_gap_s=420,
    ),
    Dep(
        "evening_backfill",
        "driver_board_lifecycle_daily",
        "当天过期表补跑 → 主驱动板块态(DEC-292 · 读收盘行 / 涨停池 / 资金流)",
        "gap",
        min_gap_s=420,
    ),
    Dep(
        "main_driver_daily_late",
        "evidence_pack_pre_mr_rebuild",
        "主驱动迟到重算 21:15 → 研判场开工前重建 23:35(研判场读到完整主驱动 · 2026-10-18 A-1)",
        "gap",
        min_gap_s=1800,
    ),
    Dep(
        "stock_game_state_recompute",
        "evidence_pack_pre_mr_rebuild",
        "博弈表重算 22:00 → 研判场开工前重建 23:35",
        "gap",
        min_gap_s=1800,
    ),
    Dep(
        "stock_consensus_recompute",
        "evidence_pack_pre_mr_rebuild",
        "一致看多重算 22:05 → 研判场开工前重建 23:35",
        "gap",
        min_gap_s=1800,
    ),
    Dep(
        "ifind_earnings_forecast_gapfill",
        "evidence_pack_pre_mr_rebuild",
        "业绩预告补源 22:55 → 研判场开工前重建 23:35",
        "gap",
        min_gap_s=1200,
    ),
    Dep(
        "chain_archive_eve",
        "evidence_pack_build",
        "链图草稿 19:55 归档进 KB → 证据包 20:08 方向内成员(读 KB chain.md 全节点 · 2026-10-18)",
        "gap",
        min_gap_s=300,
    ),
    Dep(
        "chain_archive_eve",
        "evidence_pack_build_offday",
        "链图草稿 19:55 归档进 KB → 非交易日证据包 20:08 方向内成员(周日 / 长假最后一夜)",
        "gap",
        min_gap_s=300,
    ),
    Dep(
        "driver_board_lifecycle_daily",
        "evidence_pack_build",
        "主驱动板块态 20:03 → 证据包 20:08 主驱动行(全量约 15 s)",
        "gap",
        min_gap_s=180,
    ),
    Dep(
        "evidence_pack_build",
        "ignition_cluster_leads",
        "证据包按庭日落 shortlist_daily → 点火簇龙头读它(建包 p90 74 s)",
        "gap",
        min_gap_s=180,
    ),
    Dep(
        "exright_shift",
        "sentinel_precheck",
        "除权平移改持仓 kill 条款的价格阈值 → 哨兵机械预核做 kill 隔夜比对读它(06:55 → 06:57 · 平移最慢 0.1 s;"
        "原理由「预核读腿价」随买入腿预核退场已不成立 · W5j)",
        "gap",
        min_gap_s=60,
    ),
    # 🔴 整链(DEC-331 · 2026-11-09)五个新作业的上游
    Dep(
        "market_panorama",
        "market_state",
        "市场全景摘要 20:01 → 市场两层状态 20:04 读它的读数(全景最慢约 60 s)",
        "gap",
        min_gap_s=120,
    ),
    Dep(
        "market_mainline_daily_final",
        "market_state",
        "主线页终值班 20:02 → 市场两层状态 20:04 用它结算上一夜线判断 / 冒头候选(结算一次写定 · 终值班实测 12~16 s;"
        "job 内再等终值页最多 90 s,没落 ⇒ 该日留空下次补,不按 16:20 首班页写定 · 2026-11-11 同分钟依赖审计)",
        "gap",
        min_gap_s=120,
    ),
    Dep(
        "market_state",
        "evidence_pack_build",
        "市场两层状态 20:04 → 证据包 20:08 全景席状态块与结算扩展(状态作业秒级 · 等终值页最多 90 s 仍在 20:06 前收)",
        "gap",
        min_gap_s=120,
    ),
    Dep(
        "ignition_evidence_ledger",
        "emergent_candidates",
        "点火证据账 20:17 → 冒头候选 20:19 研究点火来源",
        "gap",
        min_gap_s=60,
    ),
    # 🪦 design_usage_ledger → ops_digest(「用没用」账 18:15 → 18:20 日报)随旧账作业退役删(W3 · 2026-11-23 · 接替者 reading_usage_ledger 不进日报那一段)
    Dep(
        "auction_panorama",
        "tactic_events",
        "竞价全景行 → 09:27 战术事件读它(全景最慢 10 s)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "market_game_state",
        "regime_context_rebuild_evening",
        "大盘博弈表 → 夜间环境重建(最慢 7 s)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "stock_game_state",
        "revisit_watch",
        "个股博弈表 → 回访巡检(最慢 7 s)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "fetch_ifind_block_trade_recheck",
        "chip_persona_score",
        "大宗 20:00 复核(整日替换)→ 筹码画像读大宗(最慢 2 s)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "sentiment_phase_verify",
        "market_mainline_daily_final",
        "情绪相位复核 → 主线终版读相位",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "market_mainline_daily_final",
        "sector_state_job",
        "主线页终版(成员项 `home_name`)→ 轮动雷达价格腿点火按归属题材分组 `metrics.limit_up_themes`"
        "(2026-10-26 夜 `70bf0dca5` 起读 · 10-27 18:05 同分钟审计首报 · 终版最慢 1.3 s)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "research_layer_fill",
        "segment_lifecycle_daily",
        "研究层机械补位(方向图成员)→ 环节谱读方向图(最慢 4 s)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "market_fuse_verified",
        "evidence_pack_build",
        "熔断复核 → 证据包读熔断表(最慢 2 s)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "ignition_cluster_leads",
        "evidence_pack_render_late",
        "点火簇龙头 20:12 → 20:15 晚渲染进包(渲染头注释「让 20:10 / 20:12 两班的产物赶在研判场之前进包」)",
        "gap",
        min_gap_s=60,
    ),
    Dep(
        "kill_precheck",
        "evidence_pack_render_late",
        "机械预核 20:14 → 20:15 晚渲染(预核最慢 17 s)",
        "gap",
        min_gap_s=40,
    ),
    Dep(
        "index_futures_basis_eod",
        "market_game_state",
        "期指基差 19:10 补拉近月当日行 → 19:54 博弈表读 IM / IC 年化基差(最慢 11 s · 2026-10-26 夜)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "tushare_backup_reconcile_late",
        "forward_returns_daily",
        "tushare 官方复权因子末拍 20:20 → 前向收益 20:35 用因子比值算收益(W1a · 占位因子与官方差 0.01%~0.07%)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "company_announcement_late",
        "hard_facts_nightly",
        "公告晚班 22:40 → 硬事实 23:05 读当晚公告标题(W1a · 次晨 07:10 再跑一次接住晚到的)",
        "gap",
        min_gap_s=900,
    ),
    Dep(
        "disclosure_date_daily",
        "event_calendar_machine",
        "披露日 18:10 → 事件日历机器行 18:27 按 pre_date 计数写「财报预约披露密集日」(W1a)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "tactic_events",
        "line_pulse_close_am",
        "战术事件上午最后一拍(11:32)落的必答事件 → 11:35 上午场收盘补核(W2b 回修 3)",
        "gap",
        min_gap_s=120,
    ),
    Dep(
        "tactic_events",
        "line_pulse_close_pm",
        "战术事件下午最后一拍(14:57)落的必答事件 → 15:02 下午场收盘补核(W2b 回修 3)",
        "gap",
        min_gap_s=120,
    ),
    Dep(
        "hard_facts_nightly",
        "object_cards_night",
        "硬事实 23:05 → 对象卡夜版 23:40 票卡读未过期硬事实(W3 · 只经 hard_facts.latest_facts)",
        "gap",
        min_gap_s=900,
    ),
    Dep(
        "hard_facts_morning",
        "object_cards_morning",
        "硬事实次晨班 07:10 → 对象卡 07:20 再出一次(把隔夜新落的硬事实与公告带进票卡 · W3)",
        "gap",
        min_gap_s=300,
    ),
    Dep(
        "object_cards_night",
        "object_cards_backfill",
        "整份夜版 23:40 先删后建整天的卡 → 夜版票卡补建(每 2 分钟)等它这一轮落库再补 —— 正确性由锁保证(两边写同一服务日前取同一把"
        "事务级咨询锁 object_cards.lock_night_service_date · 任何次序都不撞主键),等待只为省工(它这一轮会把判断栏点到的票一并重建,"
        "先补的转眼被删了重插)· 等满 BUILDER_WAIT_MAX_S 照跑(台账 #1291 · 第二轮 R3)",
        "wait",
        wait_fn="_builder_busy",
    ),
    Dep(
        "object_cards_morning",
        "object_cards_backfill",
        "晨版 07:20 整份重出 → 夜版票卡补建等它这一轮落库(同上:正确性由同一把咨询锁保证,等待只为省工 · "
        "晨版本来就把判断栏点到的票收进名单)",
        "wait",
        wait_fn="_builder_busy",
    ),
    Dep(
        "nav_eod_snapshot",
        "invest_readings_after_nav",
        "净值快照 22:52 落当天那一行 → 投资读数件重出 22:54(回撤读 nav_eod_snapshot 最新一行 · 18:20 那一版永远是上一交易日)"
        "· 等表里有 main 账户当天那一行再重出(最多 NAV_WAIT_MAX_S · 等不到不重出、18:20 那一版留着)· 第二轮 R13",
        "wait",
        wait_fn="wait_nav_snapshot",
    ),
    Dep(
        "forward_returns_daily",
        "opportunity_ledger_refill",
        "前向收益 20:35 → 机会账补算 20:40(W3 · 之后表现只经 forward_from_price · 同一批收盘与复权因子)",
        "gap",
        min_gap_s=240,
    ),
    Dep(
        "etf_daily_quotes",
        "playbook_outcomes_backfill",
        "ETF 场内日线 18:30 → 19:10 回填(三段账与逐腿的之后表现经 forward_from_price · ETF 码读这张表 · W8 回修 H2)",
        "gap",
        min_gap_s=1800,
    ),
    Dep(
        "etf_daily_quotes",
        "opportunity_ledger_refill",
        "ETF 场内日线 18:30 → 机会账补算 20:40(「尾盘买线 ETF」基线与 ETF 腿的之后表现读这张表 · W8 回修 H2)",
        "gap",
        min_gap_s=1800,
    ),
    Dep(
        "intraday_readings_job",
        "opportunity_ledger_close",
        "读数作业末拍 14:55(线 × 时刻 · 成员表 · 逐票快照)→ 机会账 15:10 当日(W3)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "market_mainline_daily_final",
        "night_settlement",
        "主线页终值 20:02 → 夜里结算 20:25(W3 · 结算与读数都对当天收盘那份页)",
        "gap",
        min_gap_s=900,
    ),
    Dep(
        "structure_price_live",
        "line_pulse",
        "结构价现价(:x0:40 / :x5:40)→ 线脉搏(:x3:30)读结构价(DEC-289 新 job · 尚无实测耗时)",
        "gap",
        min_gap_s=120,
    ),
    # DEC-341 包 E1(读数侧 · 2026-11-26):七个新作业对上游的先后
    # 🔴 派工单 E1(DEC-341 · 读数侧 · 2026-11-26)七个新作业的上游
    Dep(
        "fetch_eod_lhb_recheck",
        "market_dims",
        "龙虎榜复核 21:05(整日替换)→ 十维读数 22:10 读当天上榜家数 · 游资派系 / 机构专用净额(读不到 ⇒ 那几格 not_collected 不写 0)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "stock_game_state_recompute",
        "market_dims",
        "资金身份 / 画像 22:00 重算(当天那一版只在这一班写 · 生产 11-24 ~ 11-26 computed_at 都是 22:00:1x)→ 十维读数 22:10 的小市值量化活跃度中位",
        "gap",
        min_gap_s=300,
    ),
    Dep(
        "market_panorama",
        "market_dims",
        "市场全景 20:01 → 十维读数里「已有读数收进来」那 18 条(全景页 readings)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "market_mainline_daily_final",
        "market_dims",
        "主线页终值 20:02 → 十维读数主线结构四条(涨停集中度 · 主线持续天数 · 名次留存率 · 梯队层数)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "sentiment_phase_verify",
        "path_base_rate",
        "情绪五相收盘复算 20:00 → 路径基率 21:25 的情绪分档(当天那一相要进「明天的条件」)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "fetch_benchmark_quotes_eod",
        "path_base_rate",
        "宽基指数日线 15:40 → 路径基率 21:25(指数日线是样本本身)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "fetch_ifind_boards",
        "external_map",
        "同花顺板块日线 17:10(ths_concept_daily 881xxx)→ 外盘映射 21:30 的板块收益与开盘缺口",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "futures_daily_archive_eod",
        "external_map",
        "国内商品期货主连 17:10 → 外盘映射的同日项",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "benchmark_style_indices_eod",
        "reg_line_close",
        "风格 / 分类指数 19:50(399107 深证 A 指 · 399102 创业板综 · tushare)→ 控线证据单 21:45 的偏离值分母(缺 ⇒ 那一板判不了)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "tushare_supplement_completeness_retry",
        "reg_line_close",
        "tushare 补数族最后一班 21:40(exchange_alert_daily 普通异动行)→ 控线证据单 21:45 的 10 日次数线",
        "gap",
        min_gap_s=240,
    ),
    Dep(
        "intraday_readings_job",
        "reg_line_tail",
        "读数作业 14:35 那一拍全 A 快照约 14:36 落库(实测 75 ~ 167 s)→ 控线证据单尾盘版 14:37 取此刻价",
        "gap",
        min_gap_s=120,
    ),
    # ── 派工单 R2(2026-11-27)· 包 B1 / D / B2 / E2 新作业的依赖(登记原文 jobs.md · 上游名按真代码的 operation 对过)──
    # 包 B1:簇提议读当晚主线页(20:02 晚版)· 滚动门槛读簇提议的候选对样本 · 夜版对象卡印门槛现值与簇提议 / 核心池
    Dep(
        "market_mainline_daily_final",
        "cluster_proposals",
        "主线页晚版 20:02 → 簇提议 + 核心池机器初归 20:10(读当晚主线页的线与成员)",
        "gap",
        min_gap_s=300,
    ),
    Dep(
        "cluster_proposals",
        "rolling_thresholds",
        "簇提议 20:10 → 滚动门槛 20:45(cluster.* 三样的样本 = 当晚重算的候选线对 · 派工单 R3 §3 起 20:45 · 原 20:30)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "rolling_thresholds",
        "object_cards_night",
        "滚动门槛现值 20:45 → 夜版对象卡 23:40(卡上印门槛现值)",
        "gap",
        min_gap_s=3600,
    ),
    # 派工单 R3 §3(2026-11-27):tushare 应急复核 20:20 与跷跷板 20:20 原在同一分钟、都碰板块日线 ⇒ 补数那晚跷跷板读到补之前的数;
    #   主会话定:跷跷板挪 20:32(隔 12 分钟 · 与补数 → 前向收益那条同一把尺 600 秒)· 滚动门槛挪 20:45(跷跷板滚动键读当晚的对)
    Dep(
        "tushare_backup_reconcile_late",
        "seesaw_pairs",
        "tushare 应急复核 20:20(补当天板块 / 指数日线)→ 跷跷板对 20:32(读同花顺行业板块指数日涨跌 · 近 20 / 120 日相关)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "seesaw_pairs",
        "rolling_thresholds",
        "跷跷板对 20:32(seesaw_pairs_daily 当晚那一份)→ 滚动门槛 20:45(seesaw.flip_change_pp 的样本按当晚的对取)",
        "gap",
        min_gap_s=600,
    ),
    # 包 E2 第二段(登记原文 jobs-2 ② · 上游名按真写方改):滚动门槛第 4 轮键取样读的当天上游(都远早于 20:45 · 只为登清楚读谁)
    Dep(
        "intraday_readings_job",
        "rolling_thresholds",
        "读数作业(盘中每 5 分钟 · 末拍 14:5x)落 env_live 读数 · line_tick_5min / line_member_tick · market_snapshot_5min"
        " → 滚动门槛 20:45(亏钱闸盘中样本 · 该强不强两项 · 形态四项)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "market_panorama",
        "rolling_thresholds",
        "全景 20:01 写 env_gear_daily(当天收盘读数)→ 滚动门槛 20:45(亏钱闸六项的 close 桶样本)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "fetch_daily_quotes_eod",
        "rolling_thresholds",
        "收盘日线 15:30(daily_quotes)→ 滚动门槛 20:45(形态四项的近 5 日日均量)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "index_option_iv",
        "rolling_thresholds",
        "股指期权隐波 19:25(index_option_iv_daily · IM 当天那一行 · 21:25 再取一班)→ 滚动门槛 20:45(恐慌格隐波日变 z)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "fetch_benchmark_quotes_eod",
        "rolling_thresholds",
        "基准指数收盘 15:40(benchmark_quotes · 中证 1000)→ 滚动门槛 20:45(恐慌格指数当日收益)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "cluster_proposals",
        "object_cards_night",
        "簇提议与核心池 20:10 → 夜版簇卡 23:40(读提议与核心池)",
        "gap",
        min_gap_s=3600,
    ),
    # 包 D:落对象竞价后补资金确认读当天竞价存档(09:26 竞价扳机第一阶段落 auction_snapshot_daily · 本作业 09:27)
    Dep(
        "auction_trigger",
        "catalyst_money_confirm",
        "竞价扳机 09:26 第一阶段落竞价存档(auction_snapshot_daily 当天那一份)→ 落对象竞价后补资金确认 09:27",
        "gap",
        min_gap_s=60,
    ),
    # 包 D:夜里结算的打法表逐行对账读当天环境档机器锚(全景 20:01 写 · 本作业 20:25)
    Dep(
        "market_panorama",
        "night_settlement",
        "全景 20:01 写 env_gear_daily(as_of_date = 当天)→ 夜里结算 20:25 打法表逐行结算的顺势账一行读它",
        "gap",
        min_gap_s=600,
    ),
    # 包 B2(派工单 B2-7.1 · 台账 #1313):线事件落库即发 —— 轮询作业每 15 秒看一次**已提交的**最新一拍,前进了才算(读数作业一拍
    #   整个事务 56 ~ 76 秒才提交 · 11-26 实测)⇒ 读到上一拍不算错,前进那一轮就出;等待标记 = `latest_beat`(作业体调它判前进没有)
    Dep(
        "intraday_readings_job",
        "line_pulse_tick",
        "读数作业(:x0:00 / :x5:00 开跑 · 56 ~ 76 秒后提交)落 line_tick_5min / line_member_tick / S0 板块榜 → 落库即发(每 15 秒轮询"
        "已提交的最新一拍 · 前进了才算线事件 · 离提交 ≤15 秒)",
        "wait",
        wait_fn="latest_beat",
    ),
    Dep(
        "intraday_readings_open",
        "line_pulse_tick",
        "开盘两轮读数(09:31 / 09:33)→ 落库即发(同上 · 轮询已提交的那一拍)",
        "wait",
        wait_fn="latest_beat",
    ),
    # 包 B2(派工单 B2-5.2):14:40 恐慌格事实行(包 A · 14:40:00 起跑 · 取期权链 ≤20 秒)→ 每分钟 :02 复核 ⇒ 14:40:02 多半还没落,
    #   14:41:02 那一轮叫醒(一天一次 · 不成立不叫)· 等待标记 = `_panic_grid_fact`(读截至此刻最近那一行事实)
    Dep(
        "panic_grid_intraday",
        "desk_wake_points",
        "盘中恐慌格事实行(14:40 · intraday_analysis task_id='panic_grid')→ 定点叫醒每分钟复核一次 · 成立即发 panic_grid(一天一次)",
        "wait",
        # 原文写 `_panic_grid_fact`(真正读事实行的那一个)· 它在作业体下两层 ⇒ 守卫只看一层,标记取直接调它的 `write_panic_grid_wake`
        wait_fn="write_panic_grid_wake",
    ),
    # 包 E2(DEC-341 · 记分侧第一段):记分作业 18:05 读当天收盘行与复权因子 · 18:20 日报读它落的表
    Dep(
        "tushare_supplement_eod",
        "scorecards_eod",
        "复权因子 17:00 补数班(约 17:20 落完)→ 记分作业 18:05(尺子与三本账「到收盘」那一格经 forward_from_price · 复权比值)",
        "gap",
        min_gap_s=1800,
    ),
    Dep(
        "scorecards_eod",
        "ops_digest",
        "记分作业 18:05 → 18:20 日报「记分与对账」段(尺子记分卡 · 三本账 · 四本账读得到吗 · 读当天这一版)",
        "gap",
        min_gap_s=600,
    ),
    Dep(
        "opportunity_audit",
        "ops_digest",
        "机会对账 17:35 → 18:20 日报本段第一行(四本账读得到吗读 17:35 这一轮回执的 detail.books_health)",
        "gap",
        min_gap_s=1800,
    ),
    Dep(
        "opportunity_ledger_refill",
        "evidence_pack_pre_mr_rebuild",
        "机会账补算 20:40(没人答名单 refill 版)→ 证据包 23:35 重建(「在视野里没人答」页 · 研判场 00:10 读)",
        "gap",
        min_gap_s=3600,
    ),
    # 主会话 11-27 夜新加:开盘前再刷一拍当前简称(iFinD 专题报表 · 09:05)→ 开盘读数按当前简称判主板 ST 5% 涨跌幅档
    #   (intraday_readings_job._limit_for · board_rules.limit_pct);红旗读口 redflag_gate 退市 / ST 一面按当前简称现判(写口 · 不是作业)
    Dep(
        "refresh_stock_names_preopen",
        "intraday_readings_open",
        "开盘前刷的 stocks.name(09:05 · 摘帽 / 戴帽 / 更名复牌当天才改名)→ 开盘读数 09:31 按当前简称判 ST 5% 涨跌幅档"
        "(红旗读口 redflag_gate 的退市 / ST 一面同样按当前简称 · 写口不是作业)",
        "gap",
        min_gap_s=1200,
    ),
)


@dataclass(frozen=True)
class RefillDep:
    """补数后重算:`table` 越线被 auto_refill 重取成功后,重算 `downstream`(auto_refill `_run_downstream` 认的名字)."""

    table: str
    downstream: str
    what: str


#: 补数后重算谁(原 `config/auto_refill.yaml` tables.<表>.downstream · W1a 2026-11-23 并入 · 顺序 = 重算顺序)
#: etf_daily_quotes / index_option_iv_daily 原来 downstream 为空 ⇒ 这里没有它们的行(补数只重取不重算)
REFILL_RECOMPUTE: tuple[RefillDep, ...] = (
    RefillDep(
        "etf_fund_daily",
        "market_game_state",
        "ETF 份额 / 净值补回 → 市场级博弈七格重算(ETF 申赎格)",
    ),
    RefillDep(
        "etf_fund_daily",
        "sector_accumulation",
        "ETF 份额补回 → 板块吸筹读数重算",
    ),
    RefillDep(
        "margin_detail_daily",
        "sector_accumulation",
        "两融明细补回 → 板块吸筹读数重算(融资腿)",
    ),
    RefillDep(
        "capital_flow_dc_daily",
        "sector_accumulation",
        "东财个股资金流补回 → 板块吸筹读数重算(资金腿)",
    ),
)


def refill_downstream(table: str) -> list[str]:
    """某表补数成功后要重算的下游(按登记顺序 · 没登记 = 空)."""
    return [d.downstream for d in REFILL_RECOMPUTE if d.table == table]


__all__ = ["DEPENDENCIES", "REFILL_RECOMPUTE", "Dep", "RefillDep", "refill_downstream"]
