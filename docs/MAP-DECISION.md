# 地图① · 决策链 —— 一天怎么跑,谁能决定什么

> **这份文件回答**:系统一天在干什么 / 每个环节的输入输出 / **谁有权决定什么、谁禁止决定什么** / 一个下注从判断到成交怎么走完。
> **不回答**:数据从哪来(→ [MAP-DATA.md](MAP-DATA.md))/ 改哪个文件生效(→ [MAP-CARRIER.md](MAP-CARRIER.md))/ 系统在自己看什么(→ [SYSTEM_SELF_CHECKS.md](SYSTEM_SELF_CHECKS.md))。
>
> 🔴 **本文件不写会变的数字**(持仓、行数、任务数)。写了就会漂 —— 这是本项目反复实证过的。
> 要数字请走:持仓/候选池 → MCP `list_active_holdings`(DEC-265 · 2026-10-03 起 MCP 进程 5 个 · 工具名不变 · 前缀 `ledger-read` / `external-markets` 等见 `src/mcp_servers/__init__.py`);job/表/工具清单 → `docs/generated/*.md`(机器生成);当前 ship 状态 → `SYSTEM_NOW.md`。
>
> 🧭 **手里拿着「问题」而不是「载体」时,先开 [MAP-INSTRUMENTS.md](MAP-INSTRUMENTS.md)**(问题 → 正确仪器 路由表 · DEC-191)
> —— 三份地图都按**载体**切,得先猜「这属于哪一份」才能开始找,**猜错就重造一个更差的版本**(机器⑥)。

---

## 1 · 一句话

**夜里备底图、定战略,白天定战术并执行**(DEC-283 K1 · DEC-338 · DEC-341 · 契约使命段 · 规则键 `plan.night_strategy_day_execute` · `plan.base_map`):
夜链收成一份**作战计划 = 底图**,机器那一半(收盘后 0-LLM · 夜链跑不跑都出)= 对象卡夜版(账户 · 市场 · 簇 · 线 · 板块 · 票 · `object_card_night` · `src/fetch/object_cards.py`)· 硬事实表 `hard_facts` · 十维市场读数与路径基率 · 簇提议 · 跷跷板对 · 外盘映射 · 四张记分卡;判断那一半 = **研判场**写市场状态句 → **打法表第一版与明日路径预案**(`playbook.table` · `playbook.path_plan` · 住 `playbook_versions`)→ 认题材簇与状态裁定(`cluster.theme_cluster`)→ 线卡 / 簇卡判断栏(明天怎样算强 · **复核点**〔线卡 · 怎样算坏〕· `night.review_point`)→ 三本账的候选池(对象,不是买单);**庭**写持仓法庭(每仓明日剧本 = **次日预期表三支** + 两种止损 · `holding.next_day_three_branches`)· 环境档(= **顺势账的预算表** · `env.gear_system_new_only`)· 候选票的硬事实与线级最强票的一句论点与复核点(`court.hard_fact_and_thesis`)。🔴 **夜里不出任何买入决定**(DEC-341 · 夜里场次的买入类裁决一律拒并指路 · `plan.night_buy_only_panic_leg` · 现行键 · 键名沿用):恐慌日的宽基改由执行官当天尾盘按逆向账买(`etf.beta_rebound` · §3.7 末段)。随 DEC-338 / DEC-341 退役的旧件(作战清单 · 梯队 · 冒头预案 · 线级授权 · 买区栏杆 · 庭腿形机器 · 夜里写恐慌腿 · 论点死线)墓碑 → `MAP-CARRIER` §3。
交易时段**盘中 AI 执行官**(作战台上午场 / 下午场常驻)= 交易员,**程序底线之内全权**(`desk.full_discretion`):带着打法表开**三本账**(顺势 = 赚主线的钱:主线走强、票还买得到时买进线里最强最有弹性的票,拿到它或它的线转弱为止 · 封板只是「强」的读数 · `book.trend_mainline` · 逆向 · 事件 · `book.three_books`;行业 ETF 三本账都可用 · `etf.wide_line_leg`),买哪只、何时、何价、哪种买法、买多少、何时卖,都按当天盘面定;每笔买入先答哪本账、**说得出谁在推**(题材簇 / 原因词线 / 板块 / 单票事件 · `desk.who_is_pushing`),再写**五行必答**(`reason_class='desk_entry'` · §3.2),机器核他引的每个数是不是事实;固定的**主动出手时点**必答三本账各自此刻最值得买的一只(`desk.initiative_points`),想等的条件登记给机器盯(`desk.registered_conditions`);被机器叫醒而此刻不买,写一行为什么并引读数(放过账 `desk_act(op='pass')`),放过买得到的买点另写哪条读数变了就买(`desk.pass_must_record` · 同一拍同一对象同一理由的多条一次批量放过 `desk_act(op='pass_batch')` · 每条照单条核 · 那一拍读数机器预填);买与不买对着当天盘面同样记账(机会账 · `score.opportunity_ledger`);每笔买入的**第一把尺** = 从买到卖按实际成交价赚了多少,并排买入那一拍冻结的成员篮子与中证1000(`score.four_scorecards` ① · 当天封没封 · 买时已涨多少只作读数)。卖出侧:到价腿(含止损)先交执行官裁,没裁 ⇒ 机器照腿办(止损类代卖 · 复核点兜底卖三分之一 · DEC-332 · DEC-334 · `arrival.ai_first`);**止损两种**(`stop.two_kinds`):结构止损(执行官写 · 认「跌破后 15 分钟没收回」或收盘)与灾难止损(机器挂 · 永远在结构止损下方至少 0.5 × ATR20 · 宽度 = max(2 × ATR20, 结构止损宽度 + 0.5 × ATR20) · 股数按它算 · 到价执行官只能提前卖、不能裁暂不卖 · `src/analytics/volatility.py:155`);当天买入的仓这些腿次一交易日才生效;止损盘中只收紧;浮盈保护只把结构止损往上抬(不另成一条代卖的腿);**持仓的所属对象 = 首笔买入成交那一拍冻结的成员篮子**(`holding.basket` · 每晚在篮子上算状态 · 盘中算篮子中位与落后拍数),拿与走对着篮子(转弱必答走或留 · 不设默认走 · `holding.basket_weak`);持仓的下行保护腿在仓未了结期间逐日顺延到期日、不因到期失效(`holding.protection_rolls_daily`)。
叫醒面是「盘面变了」,不是「剧本的格子成立了」,而**必答只留五种**(`desk.pass_must_record`):① 持仓的事(风险 · 确认 · 到价 · 复核点 · 篮子 / 票转弱〔篮子进待分流只提醒 · 必读〕)② 形态圈里打法表点名对象的龙头前排走到它那类买法的买点(`entry_fit` 含这一类 · 先分候选不合格 / 今天装不下两桶)③ 执行官明说「盯」与主动出手时点登记的条件成立 ④ 固定的主动出手时点(含 14:30 尾盘窗三件事 · `desk.tail_must_answer`)与恐慌仓补另一半 ⑤ 恐慌格 · 事件账硬催化 · 研究观察腿到价且形态成立 · 逆向候选止跌与跷跷板大翻转;其余强弱事件(其余对象的成形 / 扩散 / 分歧 / 退 · 龙头首封 / 回封 …)汇成**定时一页**(必读 · `desk.patrol_cadence`)。事件流 `WAKE` 行的对象 = 盯盘面(两张榜前列对象的核心池 ∪ 持仓 ∪ 打法表候选池 ∪ 执行官点名 ∪用户提示的对象 · `readings.line_confirm_expand` · 不由夜里的名单定)。
LLM 在夜链与盘中两场里做判断;**机器给事实与初判,模型最终裁定**(归属与状态可带 ≥2 条当下读数改写 · 留痕 · 机器不悄悄改回 · `judge.machine_initial_model_final` · `desk.home_line_override`);**每条指令记成交之前过本地 0-LLM 快核**(程序底线 · 盘中谁都改不了 · 按指令的哪本账过闸 · 挂着的买单可成交那一拍再重核新增敞口底线 · DEC-334 B · `floors.quick_check_buy_side`);**执行窗前最后一步永远是本地 0-LLM 机械核对**;🔴 **执行官直接成交期(2026-11-12 起 · DEC-332)**:过了快核的指令当作真实限价单,行情可成交就由机器记成交(同一账本 · 即时 + 每分钟挂单扫 `desk_auto_fill` · 挂着的单被行情穿过按指令自己的限价记 · DEC-334 B · 当日未成交 15:00 失效 · 不等用户确认);全部持仓由系统管,不分自主仓 / 系统仓;用户可随时在作战台提意见(执行官先判断 · 一致即执行 · 分歧先说建议 · 他坚持即照办),他的盘中提示记一笔账、进盯盘面与下一个主动出手时点的提名(`hint.user_as_input`);**现在是记账期**(`era.bookkeeping_stage`)—— 机器按指令记成交,真实下单在用户;接券商接口做真实交易是已定的方向,切换那一步由用户当场拍板。

判断归 LLM,核对与记账归机器,真实下单归人。这三句是整条链的骨架,下面所有细节都是它的展开。

---

## 2 · 时刻轴(北京时间 · **现行 = DEC-260 夜链主干合一 + DEC-279 作战台两场常驻 + DEC-318 夜链主干单槽(03:30 重试槽 2026-10-30 退役)** · 时刻现查 `config/schedule_expected.yaml` 与 `generated/JOBS.md` @2026-10-14)

⚠️ **两套 cron 用两个时区,这是本系统最容易读错的一件事**:

| 谁 | 配置在哪 | cron 用的时区 | 单一真相 |
|---|---|---|---|
| **LLM 定时任务**(**DEC-258 起 = Claude Code Desktop 本地任务**;Cowork 本机任务 10-06 起官方移除 · **无回滚窗**(2026-10-03用户:有问题修复,不退回)) | `config/schedule_expected.yaml`(runner / cron / tz 单一真相)→ 对应 runner 的注册表 `scheduled-tasks.json` | **本地墙钟**(UTC+10/UTC+11) | [generated/TASKS.md](generated/TASKS.md) |
| **本地 0-LLM job** | `@scheduled_job` 装饰器 | **北京**(`timezone="Asia/Shanghai"`) | [generated/JOBS.md](generated/JOBS.md) |

🔴 **同一条 cron 在一年里对应两个北京时刻**:全部 LLM 任务的 cron **按 UTC+11 墙钟写**(yaml `tz: UTC+11` · DEC-258 · 治 `#377`),**海外夏令时期间(UTC+11 · UTC+11 · 10 月初 ~ 次年 4 月初)= 下表时刻**;
**次年 4 月回 UTC+10(UTC+10)时全部在北京晚 1 小时**(作战台上午场 09:40 · 哨兵 08:30 · 夜链主槽 01:01 · 周会 20:30 撞证据包)⇒ 切换日按 `dst_cron_reminders` 卡把全部 cron −1 小时(提醒卡现算「不改将在几点跑」· 时点是最早线不是死线 · DEC-218 D1)。下表 0-LLM job 的北京时刻不受 DST 影响。
🔴 **槽可能被调度器并发上限跳过**(两套都会 · 注册表 `recordedSkips`)⇒ 账本 `skipped_limit` 合法、看门狗不推 P0(DEC-258 A2)。

🔴 **北京晚间的任务在本地会翻日,星期字段跟着 +1**(UTC+11 期间北京 ≥21:00 · UTC+10 期间 ≥22:00)—— 本系统第二容易读错的地方。
`dow=*` 的任务无感(夜链主干 / 哨兵都是 `*`);**dow 非 `*` 的踩到就是错一整天** ——
周任务(`system_maintenance` / `industry_chain_research` / `weekly_review`)2026-10-16 起 cron 写 `* * *` 每天触发、由 stub 第 0 步周锚日门判今天跑不跑(DEC-290 A-5)⇒ 不受翻日影响;只有 dow 非 `*` 的任务要先算本地日期。**排新任务时先算本地日期,再写 dow。**

### 2.1 · 夜链(事件驱动三段 · 庭日闸)

> **庭日 ≠ 交易日 · 开庭夜 = 庭日的次一日历日是交易日**(DEC-239 D11 / **DEC-240** · 2026-09-25 落地):夜链按 `court_day()` 命名庭日,
> **开不开由 `time_utils.is_council_night(庭日)` 一处判**:周日夜开(周一开市 = 拍板夜),周一~周四夜开,**周五夜 / 节前夜 / 假日夜 / 周六夜不开**
> (次日不开市 ⇒ 只会重裁同一份最后交易日数据;09-18 周五夜与 09-24 节前夜按旧判据「周六以外」各开过一次全套 LLM 链 · `night_chain_runs` 实证)。
> 五个 0-LLM 前置 job(就绪守卫 / 增量包 / 点火簇线索 / kill 预核 / 证据包重渲 · 簇派发降腿那一件随买腿退 · W5j 第 2 组)与三份 LLM spec §0 同源(LLM 读 `config/trade_calendar_<年>.yaml` 自判庭日 +1);
> 非交易日 ∧ 次日开市的夜由 `evidence_pack_build_offday`(原 `_sunday`)建包 ⇒ 周日夜与长假最后一夜都有包,消息段覆盖整个假期。
> 交易日限的 0-LLM 前置件(雷达 / 红旗)非交易日不产 ⇒ 周日庭首行会标缺件,那是设计不是故障;**非开庭夜 08:50 无夜链卡、账本三任务 `absent` 同样是设计**。

| 北京(现行) | 环节 | LLM? | 干什么 |
|---|---|:-:|---|
| 19:45 · 19:50 · 20:20 · 23:35(交易日) | `cross_day_readings` · `mainline_close` · `holding_basket_daily` · `market_game_state_late`(DEC-342 · 先后依赖登 `src/scheduler/job_dependencies.py`) | 否 | **底图的四件新读数**(只出读数 · 只追加 · 不进闸):① 19:45 票与板块跨日读数(5 / 20 / 60 日涨幅 · 相对所属对象与中证1000 · 新高 · 离波段起点 · 弹性标签 ⇒ `stock_cross_day_daily`;板块成分等权 ⇒ `board_cross_day_daily`)⇒ 20:05 主驱动的跨日强势层(不涨停的强票经主驱动板块进对象面)· 19:50 主线度的板块趋势度 · 白天成员表只拼当日部分;② 19:50 主线度收盘行(`market_mainline_degree` `kind='close'` · 市场卡第一行 · 只作读数 · 打法表按市场卡三行判)⇒ 20:45 滚动门槛取样 · 次日竞价拍的「昨收」;③ 20:20 持仓篮子每晚一行(`holding_basket_daily` · 在首笔买入那一拍冻结的篮子上算五类读数与状态 · 与线状态同一个函数 · 票对篮子差 · 连续弱于篮子天数)⇒ 持仓卡 · 篮子转弱叫醒 · 第一把尺;④ 23:35 市场博弈晚版(23:20 ETF 份额晚班到齐后补算当日行) |
| 20:01 | `market_panorama` | 否 | **市场全景读数**(DEC-270 ⑤ · 2026-10-04)· 六轴 + 龙头接力快读数 + 「广度 / 趋势健康」+ 状态档 × 四类打法表现(全史 / 近 120 日)⇒ 证据包包头「市场全景页」· 次日三份就绪包一行 · 预裁留席行快读数 · 六轴**全是背景不是开关** · 🎚 **同一 job 尾部写环境档机器锚**(DEC-283 R1 · 同一份读数算 11 个收盘信号〔五亏钱 / 六赚钱 · DEC-312〕· 慢档 = 近 5 日均 · `src/analytics/env_gear.py` ⇒ `env_gear_daily` 服务下一交易日 · 收盘亏钱信号 ≥3〔`quick_gate_close`〕⇒ 次日开盘锁(市场亏钱闸 · `env.loss_gate`))⇒ 证据包「🎚 环境档锚页」· 三份就绪包首屏 · 庭 `record_battle_plan` 定档的锚 · 快核;**环境档 = 顺势账的预算表(顺势账的买入:全部持仓 + 在途买入 + 本单 ≤ 档 · 逆向账 / 事件账不受它约束 · DEC-332 · DEC-341 · `env.gear_system_new_only` · 风险上限不是预测),不是五相** |
| 20:02 | `market_mainline_daily_final` | 否 | **市场主线日表终值**(DEC-233 · 当日真涨停池按概念 + 涨停原因聚簇 · 家数 / 连板 / 龙头辨识度 / 第几天 / 昨停溢价 / 情绪周期读数 / 研究重叠 · 首班 16:20)⇒ 证据包「市场主线页」= 候选面第一项的读数面 |
| 20:04 | `sector_state_job` | 否 | 轮动雷达五态(行业 + 概念 · 翻转推卡 · 🔴 DEC-301 A4:点火 / 流入须 20 日真净流入 ∧ 横截面前 20% · `narrowing` 流出收窄) |
| 20:05 | `redflag_daily_job` | 否 | **机械红旗门全市场**(hard 客观状态 / advisory 上桌必答 / pass·flag·no_data 三态) |
| 20:06 | `sector_accumulation_daily` | 否 | **板块吸筹页**(DEC-287 M-3 · 2026-10-14 · 同花顺概念 / 行业每行:雷达四态 · 成员吸筹占比 · 主力净买 vs 板块涨幅 · 融资 / 户数 / ETF / 公募 / 大宗 / 热词 / 人气 · 当日 · 5 · 10 · 20 日窗)⇒ 证据包新页 + 研判场市场主线席读法 + 作战台就绪包「板块吸筹 · 昨日 EOD」+ 研判场结论首屏卡前 5;**排序 = 吸筹态优先、再按 score 降序**(score = 20 日净流入分位 − 20 日涨幅分位 · 同类内 · 页 / 就绪包 / 首屏卡按 score 截断 · `src/fetch/sector_accumulation.py` `RANK_BY_SCORE = True` · DEC-312 · 现查 @2026-11-12)· 研究层方向线索,不是下注口径(DEC-283 K4);依据 = DEC-312 ⑩ 配对对照回放(安静 ∧ 价不动 ∧ 没钱进 · 20~60 日):20 日进雷达点火 +7.3pp [3.8, 10.8] · 进主线表 +4.0pp [0.3, 7.7],只作周会校准(原 10-14「6.0% vs 基率 9.8%」的基率混进了已在涨的板块 · 已撤) |
| 20:08 | `evidence_pack_build`(交易日)· `evidence_pack_build_offday`(非交易日 ∧ 次日开市 = 周日 ∪ 长假最后一夜 · DEC-239 D11 · 原名 `_sunday`) | 否 | 证据包七段 + 逐票深页 + 红旗列 + **输入覆盖表** + **方向信号页**(雷达列 + 方向级读数 · 作方向与市场线关系的依据 · 方向一级不判段位 · DEC-313) |
| 20:12 | `ignition_cluster_leads` | 否 | 新簇立项线索 top-3 · **开庭夜闸**(`day_of_week=*` + 函数内 `_is_council_night` · 次一日历日是交易日 · DEC-239 D11) |
| 20:10 / 21:10 + **23:35 开工前一班** + **研判场收工后一班** | `court_prerank` | 否 | **庭前机械预裁**(DEC-239 D1 · 开庭夜闸 · 函数内 `is_council_night(court_day())`)· 候选面全员每票一行机械读数行(`decisions` · `source='mechanical'` · observe · 不进胜率分母 · 机械段位照算照印 · 按本票归属线 · 一票一源 DEC-306)⇒ 证据包「机械预裁榜」页 · 回执 `var/outputs/court_prerank-<庭日>.json`;🔴 DEC-338 起庭不裁买单,这张榜只是庭核硬事实与认线级最强票时的读数面,不是必裁面(按预裁名次分桶的那一维停更 · `W0-SPEC` §2.1);作业本身仍在册(`src/fetch/court_prerank.py:1933` · 现查 2026-11-23)· 红线 8:0-LLM · 不写预案 · 不武装腿 |
| 20:14 | `kill_precheck` | 否 | 持仓 kill 机械预核 + 存活核 `plan_survival`(DEC-338 起只剩卖出侧:买入四类判据 · 撤销卡 · 线前提复盘那一段随买单退 · W5j 第 2 / 7 组)· **庭日闸**(同上) |
| 20:25(交易日) | `night_settlement` | 否 | **夜里结算**(只念读数 · `src/fetch/night_settlement.py`):昨夜线卡判断栏的「怎样算强」与复核点(线卡 · 怎样算坏 · `weak_if`)、票卡复核点(`review_point` · DEC-341 起改名 · 读口与结算两个键都出 · `night.review_point`)逐条对今天的 `line_tick_5min` / `line_member_tick` 结算(成立 / 不成立 / 那一拍缺 ⇒ 判不出,不当不成立)· 延续档校准与底图覆盖率三个读数进次日市场卡;只回写判断栏的结算格 |
| 20:35(交易日) | `forward_returns_daily` | 否 | **前向收益表** `forward_returns_daily`:每票每日一行(当日收盘 → 次日开盘 / 次日收盘 / 第 3 · 5 日 · 复权只用 `adj_factor` 比值 · 次日开盘买不买得到)· 机会账 · 夜里结算 · 执行官读数复核的「之后表现」只经助手 `forward_from_price` |
| 20:40(交易日) | `opportunity_ledger_refill` | 否 | 机会账近 4 个交易日重建(之后表现随日子补齐 · 15:10 那一班见 §2.2) |
| 20:10 · 20:32 · 20:45 · 21:25 · 21:30 · 22:10(交易日) | `cluster_proposals` · `seesaw_pairs` · `rolling_thresholds` · `path_base_rate` · `external_map` · `market_dims`(DEC-341 · 时刻现查 `generated/JOBS.md` @2026-11-27) | 否 | **底图机器那一半的新作业**:簇提议(研判场逐个认 · `cluster.theme_cluster`)· 跷跷板对(`seesaw.rolling_pairs` · 原 20:20)· 滚动门槛现值(短窗 / 长窗 · `meta.rolling_thresholds` · 原 20:30 · 两个时刻依 `receipts/WO-R3.md` §3:跷跷板排在 20:20 备源核对之后、门槛排在跷跷板之后)· 路径基率 · 外盘映射 · 十维市场读数;滚动门槛的读方(夜里环境档的亏钱信号门槛 · 该强不强 · 维科夫形态 · 恐慌格 · 跷跷板翻转)一律读前一晚那一行,读不到 ⇒ 用原来写死的值(逐位相同)并把出处印在卡上(`receipts/WO-E2.md` 第十五节) |
| 20:15 / 20:20 | `evidence_pack_render_late` / `evidence_pack_retry` | 否 | 迟到数据补渲(把 20:10 预裁 / 20:12 新簇线索 / 20:14 kill 预核渲进研判场要读的包 · 🔴 2026-10-07 起**交易日 ∨ 开庭夜**都跑:周日夜 / 长假最后一夜此前被交易日闸跳过,研判场读不到这三块)/ 建包重试(只交易日) |
| 21:40 | `tushare_supplement_completeness_retry` | 否 | **tushare 全市场按日表补齐班**(DEC-256 · 2026-09-28):17:00 / 19:40 两班后当日行数 < 0.97 × daily_quotes 的表(L2 / 通达信 / 筹码分位 / 技术因子)重拉一次 · 技术因子补齐 ⇒ 同日 `tech_chase` 旗重算 ⇒ 23:35 / 收工后两班预裁的 `risk_penalty` 读到全市场截面(09-28 实证:19:40 只拿到沪 + 北,42 / 90 票按 0 排序) |
| 20:00 起每 5min 到次日 17:55(就绪就跑 · #1094 放长)| `night_readiness` | 否 | 夜链就绪守卫:雷达 / 红旗 / 证据包三件齐否 ⇒ `ready` / `blocked` + 缺件清单(带警告的 ready 每轮复核 · 警告消退即重写 · 主干等待上限 = 正点起跑等到 01:30 · 人工起跑等到起跑后 60 分钟、不设绝对时刻(#1094 · DEC-331 · 原 04:30 守的是已退役的重试槽) · 2026-10-18 延窗)|
| 22:40 | `company_announcement_late` | 否 | 当晚公告补抓(2026-10-09 加 · 17:15 之后发的公告原要等次日 17:15 · 宇宙与 17:15 那班同 = 持仓 ∪ 候选池 ∪ 证据包宇宙 ∪ F0 ∪ 活腿 / 活预案 ∪ 方向研究票)|
| 22:50 | `evening_delta_pack` | 否 | 增量包:研报 EOD + 投关 delta + 盘后公告 |
| 22:00-次日 17:55 每 5min(庭日翻日前 · 早上 `Run now` 补跑的研判场也接得住 · 2026-10-14) | `evidence_pack_refresh` | 否 | **重建 + 重渲 + 预裁一班 + 再重渲**(不只重渲 · §5.9 · 预裁那班 2026-09-29 补:让晚于 01:10 收工的研判场建议进预裁榜) |
| **23:35**(开庭夜 · 研判场未收工才跑) | `evidence_pack_pre_mr_rebuild` | 否 | **研判场开工前补建证据包**(2026-10-18 · 审计 A-1):20:08 那版建包早于 21:3x~23:0x 的晚到数据(主驱动晚班 · 博弈态 / 一致预期重算 · 业绩预告补漏)⇒ 研判场 00:10 读的是缺这几列的旧包;23:35 用与 `evidence_pack_refresh` 同一份候选面(shortlist ∪ 预裁面)重建 + 重渲。研判场已 DONE 或非开庭夜 ⇒ 跳过;依赖缺口由 `job_dependencies` 盯 |
| 23:05 / 07:10 | `hard_facts_nightly` / `hard_facts_morning` | 否 | **硬事实表** `hard_facts`(`src/fetch/hard_facts_job.py`):监管函 · 立案 · 减持计划 · 解禁 · 财报披露日 · 交易所异动 · 非标审计 · 高比例质押 · ST 风险 · 停牌 · 重组 · 重大合同 · 业绩预告 · 控股权转让 · 资产减值 · 诉讼仲裁 · 资产冻结(十七类 · `src/db/hard_facts.py::FACT_KINDS`),一行一件事带出处与日期 ⇒ 票卡 · 首封硬催化核(`first_seal.hard_fact_id`)· 交易时段改归属的硬事实门 · 庭核候选票 |
| 23:40 / 07:20(交易日) | `object_cards_night` / `object_cards_morning` | 否 | **四张对象卡夜版** `object_card_night`(账户 · 市场 · 线 · 票 · 每格带数据日 · 截点 · 来源 · 缺失语义五值 · 是否陈旧 · `inputs` 记上游作业回执号)· 夜链跑不跑都出;07:20 晨班吃进隔夜数据重出 · 读口 `query_object_card`(§3.7 · `MAP-DATA` 对象卡节) |
| 20:00 ~ 次日 09:20 每 2 分钟 | `object_cards_backfill` | 否 | **夜版票卡 / 线卡补建**:研判场线卡 `roles` 点到的票 ∪ 庭写了票卡判断栏的票,该服务日缺夜版票卡就逐只补;研判场写了线卡判断栏而不在主线页前十 / 升温线的线缺夜版线卡同样补(线卡在前 · 第二轮 R11)(整份建卡那两班在跑时等它落库 · 整份没建的服务日不补)· 判断栏写口不当场建、回执 `stock_cards.queued` 点名排队的票 · 线卡回执 `line_card` = already / queued(台账 #1291 · 当场建一只约 25 秒,缺 4 只就超写口时限) |
| **00:10** 单槽 | **`night_chain_trunk`** | **LLM** | **夜链主干合一(DEC-260 · 2026-10-03 切换生产 · 首个生产夜 10-07)** · 主槽 00:10 北京(2026-11-01用户从 00:01 挪后:周一 00:03 行情池重置补数要先落 · DEC-269 · 原 23:00 时庭段跨 0 点、同夜写库分属两天 ⇒ 00:01 起跑恢复「写库那天 = 执行日」):一个会话顺序跑 研判场(`mainline_review` §1~§3)→ 等 `evidence_pack_refresh` 重建(≤25 分钟 · 超时照开庭标 `F0_STALE_GEOMETRY`)→ 裁决庭(`daily_council` §1~§4)→ 两份终稿按原协议落盘 + `_work/night_chain_trunk-<庭日>-final.md` 收工行;读方零改动(`night_chain_status` 按 yaml `segments` 把槽记在主干、终稿按段核)。🔴 **没有重试槽**(DEC-287 C′-4 撤 05:30 槽与活心跳 / 接管 · DEC-318 撤 03:30 槽 · 25 次真接手 0 次、主干真死的两夜都是额度用完它也跟着失败):主干死在半路 ⇒ 人工 `Run now`(监控会话按额度重置补跑 · 或用户早上点)读同一份 ckpt 从最早未 DONE 段续跑。干跑模式(yaml `dry_run: true`)产物进 `_work/_dryrun/<运行日>/`、写口走纸面调用(trunk spec §5) |
| 主干段 ①(00:10 起) | **`mainline_review`**(段 · 由 `night_chain_trunk` 跑 · 原一比一任务 disabled · yaml `ignore`) | **LLM** | **主线研判场 = 打法表第一版 + 簇的认定 + 线卡的判断栏**(DEC-338 · DEC-341 · 规格 `mainline_review/SKILL.md` L4):全景席先写市场状态句、**状态句之后必接打法表第一版与明日路径预案**(`record_battle_plan(playbook=…)` · 住 `playbook_versions` · `playbook.table` · `playbook.path_plan`)→ 簇的认定与状态裁定(机器提议逐个认 · 机器初判逐个裁 · `record_cluster_ruling` · `record_line_ruling` · `cluster.theme_cluster` · `phase.line_state`)→ 三本账的候选池(对象,不是买单);线席 = 主线页前十与升温线每条一席(`scripts/night_chain/line_seats.py` · 席数随主线页与升温线变),每条写 明天怎样算强 · 复核点(线卡 · 怎样算坏 · 到了机器叫醒执行官必答重判、不是到了就弃 · `night.review_point` · 机器可判的条件 · 只许读数字典里能对 `line_tick_5min` / `line_member_tick` 结算的键 · 次日 20:25 `night_settlement` 逐条结算)· 线内角色(龙头 / 前排 / 中军 / 跟风)· 一条最强反方 · 是不是明日主攻(标记 · 是判断不是授权)⇒ `record_card_judgement(kind='line')`;全景席照旧(市场状态句 `record_market_state_ruling` · 其余簇一行六格 · 上一夜主攻结算 · 分类对照 `rule_sector_taxonomy` · DEC-287 M-2)+ 归属席(`record_line_ruling` · DEC-306)+ 研究方向席(增量 + kill + 四价 · 每方向答它和市场线的关系 `line_relations` · 方向一级不判段位 · DEC-313 · 压力测试只给研究方向席)+ 新簇立项 ≤3/晚 + 重研位按底稿龄(`scripts/chain_baseline_ages.py`);席位闭环只认 `scripts/night_chain/seat_status.py`(DEC-286 ⑥)。不写价位、不写「建议进庭」、不出冒头名单(冒头名额与盯盘宽度已随冒头预案退役 · DEC-338) |
| 主干段 ③(研判场收工 + 等重建后 · 主干 00:10 单槽 · DEC-318) | **`daily_council`**(段 · 由 `night_chain_trunk` 跑 · 原一比一任务 disabled · yaml `ignore`) | **LLM** | **裁决庭 · 夜里备底图**(§3 · DEC-338 · DEC-341):段 A 持仓法庭(第 0 格账户回撤 · 每仓明日剧本 = 次日预期表三支 + 两种止损 · 终态 · 论点还在不在 · 已买的恐慌仓补离场剧本)→ 段 B 环境档(= 顺势账的预算表 · 机器锚上下一档 + 理由)· 候选票只核硬事实 · 线级最强票一句论点与复核点(`record_card_judgement(kind='stock')` · `review_point`)⇒ 收尾 `record_battle_plan`(环境档 · 持仓剧本 · 账户回撤格 · `portfolio_line`;`panic_legs` 已进停收入参 · 传了整单拒收)→ 段 C 行政(当日指令复盘 · 昨日机会账复盘 · 复盘记分只出读数);🔴 夜里场次的买入类裁决一律拒并指路(DEC-341 · `plan.night_buy_only_panic_leg` · 现行键 · 写口原文见 `shape_card.md` 第三节「夜里场次写买入类裁决」);不派逐票反方子代理(DEC-316) |
| 06:00 | `chain_archive` | 否 | 产业链 `chain.md` 归档进 KB(自动 commit)· **兜底一班** —— 主班在研判场收工后、证据包重建之前(`evidence_pack_refresh` 里先归档再重建 ⇒ 庭当晚的「方向内」名单含重研位新链图)+ 19:55 `chain_archive_eve` 赶 20:08 建包(2026-10-18 · 原只 06:00 ⇒ 庭按旧链图裁、白天按新链图算) |
| 06:30 / 06:57 · 07:00~08:55 每 5min | `morning_backfill` / `sentinel_precheck` · `sentinel_precheck_incremental`(数据驱动:有新单才追加 · 全量包缺补跑全量)| 否 | 过期表第二道网(补上一交易日 · 第一道 = 19:47 `evening_backfill`)/ **哨兵机械预核包**(四类白名单中三类 + 美股冲击读数全机械核 · 美股**市场级不拦任何腿** · 06:57 排在 06:55 除权平移之后 · 观察面 = 持仓 ∪ 活的卖出预案票 · 买腿跳空面与竞价买腿对带已随买单退役 · W5j 第 7 组)· 07:25 **庭后增量预核**(06:57 之后才落库的单 / 腿补三类机械项、追加进同一包)|
| 06:55 | `exright_shift` | 否 | **除权日盘前机械平移**(DEC-270 §2 · 2026-10-04)· 当日除权的持仓股数 / 成本、论点价位 kill、活价格腿按交易所公式平移(机械事实 · 不产判断);派息不自动入现金账 ⇒ 18:20 日报【除权平移 · 派息对账】 |
| **07:30** | **`overnight_sentinel`**(一槽 · 第二槽 08:30 已撤 · DEC-287 C′-4 · 没跑成靠用户`Run now`) | **LLM(轻)** | **隔夜事实增量**(DEC-338 · DEC-341):持仓与各线前排的隔夜公告 · 停牌 · 外盘读数写进卡;每条隔夜事实落到对象(四选一 + 三格 · `sentinel.catalyst_disposal`)再修打法表与路径预案(`sentinel.execution_wrap_only` · §3.6 哨兵行);四类客观隔夜事件白名单照旧,对象只剩持仓剧本挂的腿;**读预核包不重判机械三类**;三禁照旧(不重排 · 不重赋权 · 不在白名单外裁量);没有买单可放行或否决(放行方名单已退 `overnight_sentinel` / `sentinel_watchdog` · W5n 第 7 组)⇒ 手机「🗺 今日作战面」卡(卡面逐段 → `src/fetch/desk_face_cards.py`) |
| 08:50 | `night_chain_status` | 否 | **夜链一张对账卡**(第 ③ 档 · 只进文件 / 日报 · DEC-287 G-1 · 末行「🪞 自评」:庭 ∪ 执行官哪类判断在反向 ⇒ 🔴 · 读数不升 urgent):主干 + 哨兵各槽 fire 与终态 + 期望集合差集(账本 `night_chain_runs`) |
| 08:50(交易日) | `held_protection_roll_am` | 否 | **持有期保护腿开盘前补顺延**(接缝批 `c479b0a33` · C13 兜底):到期日早于今天还 armed 的持有期下行保护腿顺延到今天 —— 16:20 那一班漏跑时,当天盘中照样会响;之后**先补腿、后同步**(`src/scheduler/trigger_scan_job.py::job_held_protection_roll_am`):每只持仓核一条会执行的结构止损与一条会执行的灾难止损(只认 `tier='executable'` 的腿算在位 · 缺 ⇒ 按剧本 / 买入指令 / 持仓论点的血缘补挂 · 补出来仍是信息档 ⇒ 当没补上、推 P0)→ 庭昨夜剧本里更紧的结构止损抄到腿上(只收紧 · 口径改了卡上印人话);两步逐票隔离(一只票抛错只回滚它自己 · 失败的推 P0 点名 · `receipts/WO-CFIX.md` 第 3 / 9 条) |
| 09:00 | `sentinel_card_guard` | 否 | 「🗺 今日作战面」**没送达**(读送达账 `alert_history` `battle_face:<日>`)⇒ 哨兵终稿 DONE 则补推、哨兵缺席则推**机械版作战面**(`src/fetch/desk_face_cards.py`);卡一兜底只剩卖出行与到期未裁点名(09:00 机械放行档已随买单退役 · W5j 第 3 组);兑现到期没人裁 ∧ 仓还在 ⇒ 单独一句「出场单与止损腿留着(到期日逐日顺延)· 请持仓法庭裁离场或以新判断续期」(W5n S2) |
| 09:00 | `schedule_reconcile` | 否 | Layer 2 cron 与 `schedule_expected.yaml` 对账(DST 陷阱归它管) |

**🔑 D1 三条骨架**(读旧版最容易错的三处):

1. **无截止时刻 · 下游等上游终态。** 表中时刻是**最早线不是死线**:研判场等 `night_readiness=ready`
   才拉,裁决庭等研判场终稿落盘才开。上一段没跑完,下一段就等。
2. 🔴 **自愈 = ckpt 续跑 + 人工 `Run now`,没有自动重试槽**(DEC-287 C′-4 · 2026-10-13 取代 DEC-218 D1「每段 2~3 槽」与 DEC-280 接管判据;DEC-318 · 2026-10-30 撤最后的 03:30 重试槽)。
   夜链主干死在半路 ⇒ ckpt 停在最早未 `DONE` 的段,人工 `Run now` 同规续跑(监控会话按额度重置时刻挂到点唤醒补跑并推卡 · 或用户早上点)。
   哨兵与作战台两场同样**各一槽、无补位**,挂了靠用户`Run now`(作战台另可手开兜底)。
   为什么撤:重试槽 10-02 ~ 10-29 运行 25 次真接手 0 次;主干真死的两夜(10-21 / 10-28)都是周额度用完,它共用同一个额度跟着失败;又没有「主干还在跑就让路」的判据,晚起跑的夜会并发重跑庭。
3. **一个庭日函数 + 一个开庭夜函数。** 「今晚的庭日是哪天」只有 `court_day()` 一处派生;「今晚开不开」只有
   `time_utils.is_council_night(庭日)` 一处判(DEC-239 D11 / DEC-240 · 次一日历日是交易日),夜链三段的 spec 与五个 0-LLM 前置 job
   (`night_readiness` / `evening_delta_pack` / `evidence_pack_refresh` / `ignition_cluster_leads` / `kill_precheck`)
   共用它;`night_chain_status` 08:50 对账卡与 `court_face_check` 按同一判据决定出不出。cron 的星期字段不再承担任何判据(全 `*`)。

### 2.2 · 交易日盘中与盘后

| 北京(现行) | 环节 | LLM? | 干什么 |
|---|---|:-:|---|
| **09:15** | `ops_desk_readiness` | 否 | 作战台就绪包(🎚 **首屏 = 环境档(顺势账的预算表)+ 作战计划(打法表 · 持仓剧本 · 哨兵落对象)** · 作战计划里的 `panic_legs` 块随写口停收恒空(`receipts/WO-C.md` §5.3 读方清单)· `battle_plan_lines.readiness_block` · 三份包同一函数 · 🪞 紧跟首屏的「执行官自评」页(`desk_selfcheck`)/ 持仓保护位 / 雷达晨态 / 昨夜结论 / 🧮 组合侧四数(「在途」只指执行官已发未成交的买入指令)· `#901` 战术事件摘要 · 竞价快照 · 读数指针 · 板块吸筹 · 昨日 EOD)· 线与票的读数走四张对象卡(`query_object_card`) |
| 09:25 ~ 15:00 每分钟(即时 + 挂单扫) | 🔴 **`desk_auto_fill`**(DEC-332 · 0-LLM · 2026-11-12 起) | 否 | **执行官直接成交**:执行官的指令过快核后当真实限价单 —— 出指令那一刻取实时价可成交就记;之后每分钟扫当日在途指令(09:25 ~ 09:30 发出的 09:30 第一拍起核 · 09:25 前竞价段的按竞价撮合价 · 14:57 后的按收盘集合竞价核一次);买 = 现价 ≤ 上限价 ∧ 非涨停封死 ∧ 未停牌 · 卖 = 现价 ≥ 下限价 ∧ 非跌停封死 ∧ T+1 可卖够 ⇒ 指令股数全额记成交(同一条记账路径 · `fill_source='auto'` · 不另模拟滑点);**成交价**:出指令当拍即成 · 对手价类 · 开盘前发出的按当时价,上一拍挂着(未到价 / 封死)、本拍被行情穿过的按**指令自己的限价**(买 = 上限价 · 卖 = 下限价 · 集合竞价按撮合价 · DEC-334 B-1);**挂着的买单可成交那一拍先重核新增敞口底线**(同一快核:当日新开只数 · 停手线 · 市场亏钱闸(开盘锁 · 盘中锁)· 线待分流 · 未知态;单只 / 总仓 / 持仓数出指令时已含在途核过不重核)· 不过 ⇒ 不成交继续挂(`desk_fill.fill_floor_recheck` · B-2);记账锁账户行,现金流水写不进 ⇒ 整笔不记 + P0(B-3);封死 / 未到价 ⇒ `resting`,15:00 后 `expired_unfilled`;事件流 `DIRECTIVE_FILLED` / `DIRECTIVE_RESTING`(规则 `exec.desk_auto_fill` · 记账不是下单 · 系统不下真实委托) |
| 09:15-15:10 每 15 秒 | `desk_arrival_timeouts` | 否 | **到价先交执行官的超时处理**(DEC-338 起只剩卖出侧):卖出腿(复核点 · 结构止损 · 灾难止损 · 证伪 · 庭写死价量的卖出档 · 14:48 尾盘腿 · 浮盈保护 · 隔夜低开离场腿)到价后 `AI_TIMEOUT_S`(90 秒)内没裁或看窗到期仍没裁 ⇒ **机器照腿办**(止损类照腿上写的比例代卖 · 缺省全清 · 复核点兜底卖持仓的三分之一 · `arrival.ai_first`;灾难止损执行官只能提前卖,他的卖单少于此刻可卖股数或限价高于现价都不结这次到价、窗到机器把剩下的清掉 · `receipts/WO-CFIX.md` 第 5 条)(对手价 · 同一成交判据与记账 · 跌停封死挂着 · 15:00 失效 · T+1 不可卖不成交 · 同一次到价只卖一次 · `desk_fill.auto_sell_unruled`)+ P0 卡标题直接说结果(`arrival_router.auto_sell_card` · DEC-334 A-1);**向下保护腿裁「暂不卖」后 5 分钟(`WATCH_MAX_MIN`)现价仍 ≤ 触发价 ⇒ 再交执行官一次**(`arrival_router.rehand_held_protects` · A-3);「看」期间腿不消耗;买入方向的腿到价只推「不是指令」信息卡(`buy_arrival_info`),不写待判行、不叫醒、不代买 |
| **09:25:40** | `auction_panorama` | 否 | **竞价全景**:快照落 `market_snapshot_5min`(`tick_kind='auction'`)并出 `line_tick_5min` 竞价行(每一条线的竞价三个数:竞价涨停 · 高开 ≥5% 家数 · 中位高开 · 只出数,不出「确认 / 未确认」结论)· 全景 = 市场段 + 持仓与重点票「昨天收成什么 → 今天竞价」+ 各线竞价强度 · 竞价额 / 昨日全天额 · 昨停竞价溢价 · 竞价跌停家数 · 开盘锁着写明 ⇒ 事件 `auction_table`(开盘例行必读)· 昨天按恐慌格买了一半且今天还持有 ⇒ `panic_topup`(必答 · 竞价至 10:00 视高开补另一半或不补 · `etf.beta_rebound` · `src/fetch/desk_jobs.py::PANIC_TOPUP_EVENT`;🪦 夜里恐慌腿的到点事件 `panic_leg_due` 随 `panic_legs` 停收退场 · 同文件 `PANIC_EVENT` 名字留给读旧日子的行)⇒ `query_battle_plan().auction`;`line_auction_confirm_daily` 停写(🪦 夜里点名的线那份名单已退役 · DEC-338) |
| **09:26** | **竞价扳机** `auction_trigger` | **否** | 持仓剧本的竞价档(卖出侧)按竞价价核 ⇒ 卡二 → 09:30 执行;买入腿不求值(`src/fetch/auction_trigger.py:15` · 现查 2026-11-23;夜里不出买单,恐慌仓的补仓走 09:25:40 `panic_topup`)· 撤单率取数面 = 持仓剧本 ∪ 持仓 · 出卡过到价路由 `arrival_router.route_card`:到价的卖出腿 ⇒ 待判行 + 唤醒执行官 |
| 09:25 ~ 14:59 每分钟 :02 | 🆕 `desk_wake_points`(包 B2 · DEC-341) | 否 | **定时叫醒**:到点出定时一页 `PAGE digest`(10:00 · 11:20 · 13:30 · 14:30 · 强度榜与容量榜 · 这一段的强弱事件汇总 · 跷跷板强弱差 · 注意力读数 · `desk.patrol_cadence`)· 14:40 起恐慌格事实行成立 ⇒ `panic_grid`(必答 · 多半 14:41:02 出 · `etf.beta_rebound`)· 主动出手时点 `initiative_point`(必答 · `desk.initiative_points` · 包 B2 第二段接)· 头注表 `src/fetch/desk_jobs.py:7` |
| 9-11 · 13-15 时每分钟 | 🆕 `desk_conditions_watch`(包 D · DEC-341) | 否 | **登记条件盯盘**:执行官 `desk_act(op='register_condition')` 写下的结构化条件(含放过时的 `buy_if` · 主动出手时点里不买的那一条)按线表 / 成员表最新常规拍判,成立 ⇒ `intraday_analysis(task_id='desk_conditions')` 一行 `WAKE condition_met`(必答 · 带回他当时那句话);到有效期没成立 ⇒ 过期,尾盘窗第 ③ 件逐条答(`desk.registered_conditions`) |
| **09:27** | `trigger_scan_auction` | 否 | **只核 executable 卖出腿**(可执行买腿扫描前筛掉 · `_drop_executable_buy` · W5j 第 5 组),现价 = **09:25 撮合价**(DEC-225「竞价价也算到价」)· fire 走与盘中同一条出卡路径(`route_card`);尾盘窗腿仍归 14:48 专属扳机 |
| 连续竞价时段每分钟(避开 */5) | `trigger_scan_exec_1min` | 否 | **只核 executable 卖出腿**(DEC-225「到价的当时」)—— 到价先交执行官(`route_card`);止损腿在开火之前就按到价那一拍核完,派发时不再拿新报价重核(弹回一个价位也照样到价 · 非价格条款没过 ⇒ 腿保持在位);结构止损「跌破后 15 分钟没收回」的计时不带到第二天、相邻两拍断开超过 3 分钟从这一拍重计(`STRUCT_HOLD_MAX_GAP_MIN`);推卡节流只管推不推飞书,到价行照写、照交执行官、窗到照代卖(`trigger_scan_job._throttled_send` · `receipts/WO-CFIX.md` 第 1 / 2 / 8 条与补修);观察腿走下面那条 5 分钟全扫,按**武装后 1 分钟 K 线区间 min/max** 核价(ISSUE-0820K)· 研究票的买入方向观察腿开火 ⇒ 信息卡 + 叫醒事件 `research_ignition`(可不答 · 同一条腿只响一次 · `trigger_scan_job._dispatch_fired`) |
| 09:35-14:55 每 5min | `volume_surge_watch` | 否 | 盘中量价 T1 **信息卡**(DEC-229 ④ · 当日累计成交额 ÷ 前 20 日日均 · 印箱底桶与回测赔率句 · **不武装腿、不下单、不是买入理由**;T2 量价腿已撤)· **结果账 `volume_surge_daily`**(DEC-239 G12 · 首次命中一票一日一行 · t1/t3/t5 以命中现价为 basis 由 19:10 `playbook_outcomes_backfill` 同源回填 · 周会 §3 念命中率与 t5) · 🟡 **DEC-245 D8.1(2026-09-26)起 job `enabled=False` 不删,段并入 `intraday_fact_card` 宿主(:02 档)** |
| 09:00-14:55 每 5min | `trigger_scan` · `intraday_readings_job` | 否 | 🎚 **市场亏钱闸盘中版**(DEC-283 R1 · `env_gear_live.update_quick_gate` 与夜里同一信号函数 ⇒ `env_intraday_state`:某一拍 ≥3 个亏钱信号 ⇒ 锁存停新开仓与加仓〔DEC-314 A-4〕· 不改档 · 快核读;🔴 2026-11-16 R1 `desk_act.loss_gate_tick`:锁着时相邻两拍 0 个且读数无缺 ⇒ 机器放 · 锁上与放开都推卡叫醒执行官)· 🆕 读数表那一轮同时把全市场资金流快照聚合成「方向资金温度」(DEC-270 3.1-C · 作战台两份就绪包读)· 预案条件核对:**价格线 + 读数腿**(⑧-4 · 段 A 每仓可挂 executable 读数腿,条件语言读 `intraday_readings_5min` 最新行 · **天然只收紧** · 缺行 ⇒ 该条 `unchecked`,不臆断不否决)· 同一轮把全市场快照整批落 `market_snapshot_5min`(不另调行情口)并建 `line_tick_5min`(线 × 时刻 · 每一条线)与 `line_member_tick`(盯盘面成员表 · 角色 · 可买性 · 分时 · 五个买点形态格 · 一手金额与以损定仓上限股数)· 读数表 `armed` 桶只剩卖出腿那一半、`line` 桶由盯盘面定(弹性入场带随买腿退)· 🔴 **DEC-223 起没有「整 code 冻结」这一步了**:当日强利空不再让一只票整个跳过 fire 判定,改为 executable fired → 机械核对 ③ `fail` → **执行复核卡**(不是执行卡)· advisory fired → **信息卡并在卡面写明命中词**。两条都不静默、都把判断交回人(哲学 1 / 红线 9);利空归因改**句级**,不再整条 `matched_codes` 连坐(详 `MAP-DATA` 同日节) · **W6(DEC-249)**:10:00 起首次 fire 写 `shadow_t_regime_daily`(沪深 300 十点市场势 ±0.5% 三档)⇒ 影子做T 按势放行:弱势 S + T1 · 中性 T2 · 强势只 D;T 腿只在 10:00 / 10:05 两班开、14:50 后收口 |
| 09:00-14:55 每 5min(读数表同一轮) | `intraday_readings_job` → **S0 读数** `intraday_s0` | 否 | **盘中 S0 其余读数**(DEC-283 第二档 · 2026-10-12):板块分钟强度排序(同花顺二级行业 + 概念 · 成分等权)· 个股相对指数 / 行业 / 方向强度 · 主力与主动大单分钟序列 ⇒ `intraday_analysis(task_id='s0_readings_5min')` · 就绪包每票「↳ S0」行 · 读口 `query_intraday_readings(include_s0=True)` · **只是读数不是开关**,不进任何乘数 |
| 09:31-11:30 · 13:00-14:57 每分钟 | **`minute_watch` 分钟盯盘** | 否 | 持仓 ∪ 盯盘面 ∪ 在途指令的一分钟快照(`intraday_analysis(task_id='minute_watch', summary)` · 分钟线只取 `watch_surface.minute_universe` ∪ 持仓 ∪ 点名)+ **持仓炸板 / 高开走弱 / 到剧本价位 / 板上封单骤减**(`holding_seal_weakening` · 同一只持仓这一类 15 分钟一次)+ `directive_px`(执行官自己已发的买单现价先离开限价再落回)⇒ 一分钟内以事件流 `WAKE` 行唤醒执行官(与战术事件同一游标 · 不推卡);🔴 **形态圈的分钟买点**(DEC-342 · `form_circle.circle_now` = 持仓 ∪ 执行官点名与用户提示 ∪ 两张榜前列对象的龙头 / 前排 / 中军 ∪ 三本账候选池 ∪ 逆向候选 · ⊂ 分钟报价圈 · 不按打法表档位取):同一进程用当天每分钟快照算 ⑥ 承接(开盘后第一次回踩站回分时均价且缩量)· ⑩ 趋势回踩的日内一半 · 回踩判定 · 逆向候选止跌 · 回封窗(`minute_forms` · 写完那一刻记 `written_at`),落在必答 ② 范围(打法表当拍没关的那几本账点名对象的龙头前排 ∧ 成员表 `entry_fit` 含这一类)的买得到的买点必答,候选不合格(走不掉类硬旗 · 封死)进定时一页写哪面旗,合格而今天装不下照推并标「值得买 · 今天装不下」;原「上午场每拍兜底恐慌腿到点事件」(`ensure_panic_leg_due`)随 `panic_legs` 停收退场(已随 DEC-341 死件删除 · 派工单 R4 · 恐慌叫醒现为 14:40 `panic_grid` / 次日 `panic_topup`);DEC-341 起它另出持有期的三类必答(`holding_underperform` 该强不强 · `holding_positive` 正面事件 · `holding_expect_miss` 次日预期表「不及」一支成立 · 包 C)与必读 `holding_structure_broken`(当天买入的仓破结构位);DEC-338 起梯队转正 · 清单到位 · 冒头确认 · 本线确认门开 / 尾盘到点几类叫醒已随买单退役(W2b 第 4 组)—— 治做T 研究两条强实证腿的时效缺口(炸板 2 分钟内卖 Nbp · 等 30 分钟只剩 Nbp)|
| 09:02-14:57 每 5min(2-57/5) | **`tactic_events`** | 否 | **战术事件**(对象 = `line_member_tick` 最新一拍 ∪ 持仓 · 不再限清单与梯队):龙头首封 `leader_first_seal` · 炸板 `leader_blowup` / `member_blowup` · 回封 `leader_reseal`(**必答**)/ `member_reseal` · 承接 `absorb_held` · 弱转强 `weak_to_strong` · 突破 `breakout_start` · 尾盘确认 `tail_confirm` · 持仓放量破位 `holding_sow_break` · 持仓竞价不及 `holding_auction_miss` + 维科夫「努力与结果」两读数 ⇒ `intraday_analysis(task_id='tactic_events')`(事件行带 `wake` 块 · 事件流印 `WAKE …`)· 摘要行算成 `#901` 战术事件摘要 · **程序算事件、执行官判成立** · 不推卡、不武装 |
| 09:03-14:58 每 5min(3-58/5)· 11:35 / 15:02 收盘补核 | **`line_pulse` 线事件** · `line_pulse_close_am` / `_pm` | 否 | **线事件**(读 `line_tick_5min` · W2b):`line_rise` 线起(板块分钟强度连续两拍前 5 ∧ 成员上涨占比 ≥70% · 或同一原因词 2 家封板 · 可不答)· `line_formed` 成形 / `line_spread` 扩散(封板家数两拍相隔 ≥270 秒到线规模门槛 · 新线兜底 6 家 · 老线按峰值 × 0.3 · `line_scale.need` · 或 15 分钟新增封板 ≥2)· `line_diverge` 分歧 / `line_fade` 退 —— 🔴 **答法按范围**(`readings.line_confirm_expand` · 事件名总表 `receipts/WO-B2-interfaces.md` §2):对象是持仓所在的(成形 / 扩散 / 分歧 / 退)或打法表点名的(成形 / 扩散 · 包 B2 第二段接)⇒ 必答,其余对象的这些事件进定时一页(必读)· `line_state_change` 线状态变(必读 · 同时出底线状态卡)· `holding_line_state`(**必答** · DEC-341 起);事件对每一个对象出(簇 · 原因词线 · 板块);🆕 `line_pulse_tick`(交易日每 15 秒 · 读数作业那一拍提交之后立刻算线事件 · 落库即发 · 包 B2);必答事件推出后 `PASS_EXPLAIN_MIN` 分钟内这条线 / 这只票既无指令也无放过 ⇒ 放过账记 `unexplained`(只认推出时离本场收盘还留够这么多分钟的 · `src/fetch/line_pulse.py:74`);14:30 `tail_window` 尾盘窗只做三件事(每只持仓留 / 减 / 清并写次日预期表三支 · 恐慌日的宽基 · 已提名而全天没给买点的票放不放到明天 · `desk.tail_must_answer` · 清单改写归包 B2 第二段 · 14:45 仍未答的再叫);线 ETF 放量不单独叫醒,只随同一拍的线事件带出;`NULL` 家数不出事件、不当 0 |
| 常驻(pm2) | **本地作战面板** `china-invest-desk-panel` | 否 | DEC-283 S3:只读 PG · 自动刷新 · `:8765`(2026-10-12 起监听局域网 · DEC-284 ② · 本机探针仍走回环)· 档位 / 线与票 / 指令账 / 到价待判 · 飞书第 ② 档(盘中事实卡 · 到价待判 · 裁定卡 · 战术事件 · 影子做T)只进面板 + 作战台会话(DEC-287 G-1 · 档位单一真相 `src/feishu/tiers.py`)· pm2 必需进程(挂了自动拉起并告警)|
| 09:02-14:57 每 5min(:02 档) | **`intraday_fact_card`** | 否 | **盘中事实卡**(🔴 DEC-287 G-1 起第 ② 档:只进本地作战面板 + 作战台会话,不推手机 · 照落 `alert_history` · DEC-245 D8.1 四段 + 入场带合一张 · **DEC-275 起卡面只印盘子〔持仓 ∪ 卖出预案 · W5j 第 8 组〕与研究面〔方向图研究面 ∪ armed 观察腿〕的新事件**,全市场涨停 / 炸板 / 异动榜压成卡头「盘面」一行、全量照常落库 · 市场级事件〔涨停潮 / 政策 / 市场级快讯〕照上卡 · 入场带只印首次落带 · 有相关新事件才出卡 · 不截断 · 盘子 / 研究面 / 市场级哨兵事件整卡 urgent · 四段判据 / 去重 / 结果账与原四 job 同一份代码,原四 job `enabled=False` 可回滚 · 回放 09-21~24 合并后每日 48 / 42 / 41 / 37 张 · 探针 `scripts/intraday_card_merge_probe.py`)|
| 盘中 | 机械事件哨兵 5min | 否 | ±5% 急动 / 涨停潮 + 高标晋级(阈值以 `src/fetch/event_sentinel.py` 常量为准 · 板块 5 分钟涨幅分位未接)/ cls 加急词 / 盘中公告盯词(DEC-264 G3)⇒ `event_inbox` · 🟡 **DEC-245 D8.1(2026-09-26)起 job `enabled=False` 不删,段并入 `intraday_fact_card` 宿主(:02 档)**(哨兵有事件整卡 urgent) |
| 09:55 | `intraday_readiness` | 否 | **盘中就绪包**(🎚 首屏环境档 + 作战计划 + 持仓剧本 · DEC-283 · DEC-234:10:25 → 09:55 · 加 ⑦ 盘中涨停池快照 · 读数覆盖行 + 三类票分页 + 🚩 **红旗段**(纯读数 · 盘中否决前缀 `hard_red_flag:` / `distribution:` 已退役 · `DECISIONS.md` C7 · 接缝批 `5c4dc713c`);13:55 那份同一个函数)· 🧮 **组合侧四数段**(2026-09-10 补:此前三份包都不印,pm 槽自己把「实仓 + 在途」比现金线读成「装不下」;算式 `headroom_pct` 一处,作战台两场只抄不算 —— 能不能买由快核按程序底线判,不按四数)|
| 10:00 / 13:20(首个 fire) | `intraday_readings_job` → **影子做T 市场势 + 机器信号(只算不推 · DEC-288 ②)** | 否 | 沪深300 十点 ⇒ 强 / 中 / 弱(±0.5%)⇒ 机器放行哪几条腿(弱 = S 回合 + T1 · 中 = T2 · 强 = 只 D · DEC-249)· 13:20 同一把尺午后复判(`regime_pm` · `#919`);信号与势照落 `shadow_t_signals` / `shadow_t_regime_daily`,**不推任何卡**,只以一行读数进执行官巡检行(`tactic_digest.shadow_t_line`)—— **做T 由执行官盘中按实时读数自定**(DEC-288 ① · 读法 = 战法簇 `reference/desk-t-trading.md`),机器信号是第二意见 |
| **08:40 → 11:31** | **`endgame_plan_am`**(上午场 · 补位已撤 · DEC-287 C′-4) | **LLM(常驻)** | **盘中作战台上午场 = 执行官 = 交易员**(DEC-279 常驻 · DEC-338 · 权限 §3.6):开场 ~ 09:20 只读冷启动(读底图:对象卡 · 作战计划〔打法表与它的版本 · 环境档与来历 · 持仓剧本与日期〕· 隔夜事实与哨兵落对象 · **09:25 撮合前不落写口**;打法表缺 ⇒ 按机器底图自己写一份简版标「无夜版」· `night.missing_forms`)· 09:25:40 竞价表必读 · 恐慌仓补仓 `panic_topup` 必答 · **09:26 修打法表**(只改变了的行 · 定顺势账今天 开 / 半开 / 关 · `desk_act(op='revise_playbook')`)· **主动出手时点**(09:35 开盘提名起 · 每点必答三本账各自此刻最值得买的一只 · `desk.initiative_points`)· 10:00 复核打法表(可不改,要答「还成立」并引读数)· 其余时间被事件流 `WAKE` 行叫醒(必答只留五种 · 其余进定时一页)+ 卖出侧到价两段窗(90 秒内 卖 / 看 ≤5 分钟 / 暂不卖 · 灾难止损只能提前卖、不能裁暂不卖)+ 巡检关键窗每 5 分钟 · 其余每 10 分钟(机器先算「上一拍以来变了什么」)· 买入 = `record_decision(reason_class='desk_entry')` 先答哪本账、谁在推,再五行必答 · 不买 = `desk_act(op='pass')` 带读数(买得到的再带 `buy_if`)· 想等的条件 = `desk_act(op='register_condition')` · 点名 = `desk_act(op='watch_name')` ·用户提示 = `desk_act(op='user_hint')` · 归属 / 状态改判 = `record_line_ruling`(≥2 个不同键的本对象当下读数 · `desk.home_line_override`)· 指令可成交即由机器记成交(DEC-332 ①)+用户对话(三步法 · `desk.user_insist`) |
| 13:55 | `endgame_readiness` | 否 | 尾盘就绪包(首屏环境档 + 作战计划 + 持仓剧本 · 同含 🚩 红旗门段 · 🧮 组合侧四数段 · 与 09:55 那份**共用一个函数**,判据不分叉)|
| **11:50 → 15:06** | **`endgame_plan`**(下午场 · 补位已撤 · DEC-287 C′-4) | **LLM(常驻)** | **盘中作战台下午场 = 执行官**(同上 · DEC-279 · DEC-338):开场 ~ 13:00 只读冷启动(读上午场纪要 · 午间快讯与公告)· 13:05 主动出手时点并复核打法表 · 强制消化 `event_inbox`(读口返回 `{events, backlog}`:`.events` 逐条裁 · `.backlog` 写一行 · 超过 2 个交易日没人消化记过期)· **14:30 尾盘窗只做三件事**(每只持仓答留 / 减 / 清并写次日预期表三支 · 恐慌日的宽基〔14:40 恐慌格〕· 当天已提名而全天没给买点的票放到明天还是不要了 · `desk.tail_must_answer` · 尾盘出现打法表里的买点照常按五行买 · 14:45 仍有未答的再叫)· 行业 ETF 是三本账都可用的载体(入场类别 `line_basket_etf` · 映射表 `config/etf_line_map.yaml` · 五行必引 ETF 自己的读数之一 · 原「封板 ≥10 家 ∧ 14:30 之后」两条门槛 DEC-341 起退成背景读数 · `etf.wide_line_leg`)· 15:01 写下午场纪要交今晚段 C 指令复盘 · 其余同上午场 |
| **14:40** | 🆕 `panic_grid_intraday`(包 A · DEC-341) | 否 | **盘中恐慌格**:宽基单日大跌 ∧ 中证1000 隐波跳升(隐波 = 新浪中金所 MO 近月链按日表同一把尺反推 · 门槛按滚动口径 · 隐波读不到 ⇒ 不成立)⇒ `intraday_analysis(task_id='panic_grid')` 一天一行事实行 ⇒ `desk_wake_points` 出 `WAKE panic_grid`:执行官尾盘先买计划仓位的一半(512100 / 159915 / 510300 三选一 · 逆向账五行 `book='contra'` + `book_basis={kind:'panic_grid'}` · `entry_class='panic_index_etf'`),次日 09:25:40 `panic_topup` 补另一半或不补;离场 = 反抽到复核点先交执行官 · 买入后第 3 个交易日 14:30 是复核点(先交执行官裁 · 没裁机器兜底卖三分之一 · 只这一次)· 灾难止损照挂(`etf.beta_rebound`) |
| 14:35 / **14:48** | `unexecuted_exec_reminder` / **尾盘扳机** `close_trigger` | 否 | 🔴 **当日挂单未成交汇总**(DEC-332 · 推面板给执行官尾盘必答 · 不再催用户)/ 卡三 → **14:50-14:56 执行**(持仓卖出腿到价先交执行官 · DEC-332 ② · `route_card` · `tail_entry` 买入预案与可执行买入尾盘腿不求值 · W5j 第 6 组;卡三头行按执行官留下的账判在场 `desk_seat`,不再按产物 · G-3) |
| **15:10** | `close_page` | 否 | **📕 收盘一页**(DEC-287 L-5 · 手机 · 清单 × 14:55 读数 · 指令账 · 底线 · 纯机械 · `src/fetch/desk_face_cards.py`) |
| **15:10** · 20:40 补 | `opportunity_ledger_close` · `opportunity_ledger_refill` | 否 | **机会账**(`opportunity_ledger_daily` · 读数不是闸 · `score.opportunity_ledger`):名单七类(当天强度榜与容量榜前列的簇与板块的核心池 · 实际买入的票 · 板块强度榜前列而没有涨停的 · 逆向候选〔前一日被砸的核心 · 恐慌日的宽基〕· 隔夜催化落到对象的票 · 主动出手时点的提名与登记的条件 ·用户的提示 · 主键带来源类 `source_class`,周会 / 自评按它分开数)在「买得到的时刻」(`first_open` · `reseal` · `tail`;全天买不到 ⇒ `none`,不算收益)的价 → 之后表现(只经 `forward_from_price`)· 执行官那一栏五选一(`bought` · `passed` · `blocked` · `unseen` · `unattended` 无人值守)· 四条朴素基线(`opportunity_baseline_daily`:尾盘买线内两只 · 尾盘买线 ETF · 龙头首次回封 · 不做)· 记分页注「未扣费,是上界」 |
| **15:45** | `account_equity_eod` | 否 | **日终权益**(DEC-283 停手线基准):现金 + Σ股数 × 当日收盘价(当日本金流另记一列 · 停手线剔本金流)⇒ `account_equity_daily`(15:30 收盘行情落库之后)⇒ 快核算「当日 −5% / 本周 −12%」 |
| 15:25 | `plan_eod_sweep` | 否 | fired 处置 + expire / unchecked 区分 + 未到期腿日终复位回 armed(复位只取卖出侧 · 复位出的腿不带「跌破 15 分钟」的计时 · 逐单保存点:一张单复位抛错只回滚这一张 · W5n S3);🔴 **持仓未了结 ⇒ 卖出侧出场单不因兑现到期收终态、名下下行保护腿不撤**,到期这件事只进庭必办(`DECISIONS.md` C11) |
| **17:35** | `opportunity_audit` | 否 | 每日机会捕获对账(承诺窗近 10 交易日 top movers ∩ 三问 · 在视野里的漏票按执行官那一栏归因 —— `blocked` 被底线拦 / `passed` 看过并放过[旧 `court_rejected`]/ `unseen` 在视野里没人答[🪦 旧名 `unruled_on_table` · `gate_blocked` · 旧行不改写、读方折算]· 证据 = 执行官三本账(复用机会账 `desk_outcomes` / `outcome_for`)+ 旧裁决行 · DEC-340 · 另有 `not_in_view`[旧 `radar_blind`]/ `radar_flip_no_bet`;旧类 `execution_missed` 照读 · **每行首见日 + 首见+1 起 t5 + 同日主线页人群 t5 中位 + 中证1000 同窗** · 随机基线视野 ⊇ 合格时印「不可用」不印 0 · DEC-239 D7 · 2026-09-25)。🔴 **起跑 = 最后一个必需输入落库 + 边际**(DEC-180):DEC-230 起复权因子随 15:30 iFinD 收盘行同批写,最后一个必需输入是 **17:10 `ifind_boards` 整体替换的同花顺成分**(单事务 · 读到的要么旧版要么新版)⇒ 17:35 仍成立(排早了会发生什么:MAP-CARRIER §3 DEC-224 ③)。⚠️ **它的当日行只有 18:20 日报与当晚庭两个消费方** —— 后移零代价。|
| 16:05 / 16:20 | `payoff_ledger` / `trigger_ledger_lifecycle` | 否 | 全谱账本 / 腿生命周期(🔴 持有期保护腿 = 卖出 ∧ below ∧ 该票这段持仓里武装的 armed 腿 ∧ 到期日 ≤ 今天 ⇒ `expiry` 顺延到下一个交易日、所属卖出侧出场单同步顺延,原到期日只写一次进 `held_over.original_expiry`;`decisions.realize_deadline` 不动 ⇒「到期没人裁」照进庭必办;仓了结即停 · `DECISIONS.md` C13 · 规则 `holding.protection_rolls_daily`) |
| 16:30 | `fetch_large_orders_eod` | 否 | 主动买卖差(内外盘 · DEC-026 50 万档线)全天汇总 + 🆕 **全天 5 分钟槽序列** `large_order_flow_5m`(迁移 0296 · DEC-283 第二档)· 槽合计 ≠ 汇总或写失败 ⇒ 18:20 日报对账段 |
| 16:20 | `market_mainline_daily` | 否 | 市场主线日表首班(涨停池 16:05 之后 · 20:02 终值班同函数幂等重写 · DEC-233)|
| 🔴 09:30-09:59 每分钟(`intraday_limit_watch_open` 只落快照 · 避宿主 :02 档)+ 10:00 那一拍(`intraday_limit_watch_open_ten`)· 其后至 14:55 每 5min | `intraday_limit_watch` | 否 | 盘中涨停池事实卡(开盘段原因没出 ⇒ 按昨夜归属认线并标「原因未出 · 按昨夜归属」· 首个原因词前两字相同 ≥3 家且写法 ≥2 种 ⇒ 盘中临时簇 `reason:<组内共同前缀>` 进线脉搏新线判定(同一写法 ≥3 家本来就归词簇) · #1157 · DEC-233 Q4 · iFinD 今日池 → 同一套聚簇 → 新首板 / 二板 / 炸板 / 龙头封板变化 · **只印不武装** · 作战台两场读) · 🟡 **DEC-245 D8.1(2026-09-26)起 job `enabled=False` 不删,段并入 `intraday_fact_card` 宿主(:02 档)** |
| 17:20 / 19:20 | `basic_pool_fallback` | 否 | 基础池真断供 ∧ 估值 / 涨跌停价两表缺当日行 ⇒ tushare **认证列**回落(行标 tushare · 拉红 · DEC-231);不断供什么都不做 · 06:30 `morning_backfill` 基础池恢复后按 iFinD 覆盖 |
| 17:20 / 20:20 | `tushare_backup_reconcile` / `_late` | 否 | **W4 备源核对 + 补缺**(DEC-245 §6 · 拍板 6 · iFinD 主源不动):收盘行情 / 大宗逐笔 + 汇总 / 板块日 K(只认目录码)/ 全 A 宇宙 与 iFinD 当日行逐列对账,只在 iFinD 缺行时按认证列补(行标 tushare · DO NOTHING · 大宗只在整日 0 行时整日补)· 账 `tushare_backup_daily` → 18:20 日报「W4 备源核对」段(备源未到与 0 分开印)· **补进当日收盘行后同晚重算**:主线成员快照 · 日终权益 · T+N 回填 → 赔率账 → 出场质量 → 分层胜率(烧穿日 16:00~16:15 那几班吃不到当日收盘 · `#1009` ②);20:20 复核班补 0 时 note 写明「先前班已补」· 首跑抓到 09-23 / 24 大宗 iFinD 整日 0 行(基础池 −4301) |
| 17:20 | `sector_taxonomy_map` | 否 | **三套分类对照表**(DEC-287 M-2 · 同花顺概念 ↔ 通达信板块 ↔ 申万行业 ↔ `direction_key` · 成员重叠 ≥60% 自动对 · 对不上的印清单由研判场市场主线席 `rule_sector_taxonomy` 当晚裁一次落表 · `ruled` 行不覆盖)⇒ 证据包里雷达 / 主线表 / 方向图印同一个名字 |
| **18:05**(交易日) | `scorecards_eod`(`src/fetch/scorecards_job.py` · 第一把尺 `src/fetch/trade_ruler.py`) | 否 | **第一把尺与记分卡**:每个持仓周期从首笔买入到最后一笔卖出按实际成交价赚了多少(未扣费)· 并排冻结篮子与中证1000 同窗 · 右尾捕获 · 卖后第 5 日补一行(`trade_ruler_daily` · 在持每晚一行 · 了结那晚写终行 · 同晚重跑另起一行 · 只追加)· 按三本账 / 买入那一刻的主线度档 / 入场类别小计(样本少印「样本不足」);同一班出四张记分卡与三本账各记各的账 ⇒ 18:20 日报「记分与对账」段(另念板块派发确认之后 5 日超额 · `board_dist_after`)· 次日 16:10 出场质量只认已了结周期的终行 |
| 18:05 / 18:10 / 18:20 | `system_map_nightly` / `issue_verify` / `ops_digest` | 否 | 生成物刷新 + DEC 三格夜核 / 台账判据 / 运维日报 |
| 18:27 | `event_calendar_machine` | 否 | **事件日历机器行并表**(`src/fetch/event_calendar_machine.py`):股指期货交割日 · 新股申购日 · 财报预约披露密集日 · 指数定期调样生效日(按规则推算)并进 `event_calendar` 的机器行 ⇒ 市场卡 / 线卡的「未来几日」格;个股级的披露日与解禁不进这张表,它们是硬事实表的 `earnings_date` / `unlock` 两类 |
| 18:15(交易日) | `reading_usage_ledger` | 否 | **读数用没用账**(`src/fetch/reading_usage.py`):执行官每笔买入引了哪些读数(`price_trace.cited`)· 核对拒单引了哪些 · 读数字典里近几周没人引的读数列成死件候选;旧 `design_usage_ledger` 作业停用(`enabled=False`) |
| 19:10 / 19:20 · 次晨 06:20 | 反事实回填 / `kill_materialize` ×2(第二班 2026-10-04 由 23:45 挪到 06:20 · 庭写的新 kill 开盘前有腿) | 否 | 「照卡执行会怎样」+ 🆕 **三段账**(DEC-283 D7 · 夜里清单照做 / 盘中指令照做 / 实际成交 · `three_section_ledger` · 读口 `query_three_section_ledger`)/ 论点 kill → advisory 腿 |
| 19:25 | `valuation_local` | 否 | **估值本地复算**(DEC-241 W1 · 2026-09-25):时点底座 `valuation_pit_fundamentals` → `valuation_local_daily`(pe_ttm / pb / ps_ttm / 股息率 · 财报直算)· 只写回非 iFinD 行并标 `local` · 申万 / 宽基估值改 Σ市值 ÷ Σ TTM 净利(行上 `valuation_basis`)· 21:10 历史回补不再用 iFinD 基础池(每周省 500 万点)|
| 16:35 / 17:35 / 19:35 · **19:45** | `fetch_ifind_limit_pool_retry` · `limit_pool_tushare_fallback` | 否 | **涨停池当日未就绪重试 + 备源**(DEC-252 · 2026-09-27):16:05 问财 -4001 后三次重试(已写零消耗);19:45 仍缺 ⇒ tushare `limit_list_d` 整日写入(行标 tushare · iFinD 之后整日替换覆盖)⇒ 20:08 证据包点火面不再退到前一天(09-24 实证 · `#765`)|
| **19:50** | `fill_board_flow_dc` | 否 | **板块资金流东财成分求和兜底**(DEC-252):iFinD 19:30 个股行不齐 ⇒ 东财个股按同一份 iFinD 成员求和写板块行(`source_vendor='dc_sum'` · iFinD 回补覆盖)⇒ 20:04 雷达照常出 eod、格印「东财」· 研判场 / 周日正研不再资金盲 |
| **19:47** | `evening_backfill` | 否 | **过期表第一道网**(2026-10-16):12 张当晚就该有今天行的表(日线 / 每日指标 / 龙虎榜 / 个股资金流 / AH / 筹码 / 同花顺板块 / 涨跌停池 / 申万与宽基估值 / 人气榜 / 游资)缺今天的行 ⇒ 进程内重跑它当天的写方,赶在 20:08 证据包 / 研判场后重建 / 庭之前;仍缺 ⇒ 一张软失败卡,次晨 06:30 晨班再补。入选口径 = `intel_jobs._BACKFILL_TABLES` 的 `evening_op` |
| 19:58 | `restructuring_scan` | 否 | 全市场近 5 日快讯**主体码**的重组 / 资产注入 / 控制权变更线索 ⇒ 证据包「重组 / 资产注入线索」页(DEC-229 ③ · **只摆事实、不设闸**,研判场新簇立项位与 ICR 照 R6 尺判) |
| 19:58 / 23:58 | `catalyst_facts_build` | 否 | **催化事实表**(DEC-287 L-4 · 公告 / 快讯 / 研报 / 政策 / 龙虎榜按票归并 · 强度 + 时效 · 每天跑含周末)⇒ 证据包 F0「催」格与清单理由列 · **只作读数、不加权、不进排序 / 仓位**;周会按 `catalyst_kind` 分列记分 |

**周任务**:周锚日(🔴 DEC-290:含周日的休市段的复市前一天 —— 普通周末 = 周日;长假 = 假期最后一天;周一休市 = 周一)**下午三棒接力**(🔴 DEC-315 · 2026-10-29:开机线 14:00 → 本地作业补跑 `break_catchup` → **系统维护会** `system_maintenance`(槽 14:10 · 开发会话 · 读未结 `defect` 与机器转来的红项 · 只出清单不改代码 · DEC-324 · 一张卡)→ **周锚轻会** `industry_chain_research`(槽 16:20 · 2026-11-08用户从 14:20 挪后 2 小时避开维护会)→ 19:30 周会 → 夜链;钟点只是最早线,先后由 `weekly-gate --task <本棒> --after <前一棒>` 判:前一棒在等 / 在跑 ⇒ 等 · 收棒或终稿 DONE ⇒ 走 · 前一棒没登记 10 分钟 ⇒ 走 · 前一棒 45 分钟没动静 ⇒ 判断了记 `RELAY_DEAD` · 等满 180 分钟照跑记 `RELAY_TIMEOUT` · 维护会过 19:00 还没开 ⇒ 让路 · 过北京 0 点到 04:00 仍认周锚日 · 状态落主检出 `var/state/weekly_relay.json`)· `industry_chain_research`(🔴 DEC-287 C′-1 **周锚轻会**:只做四件独有事 —— 无锚全市场扫 + R6 新主线表 · 全三态排序截断 · 预判下周轮动 + 上周打分 · 软退役 / 覆盖债核漏;逐链深研全交夜链重研位按底稿龄轮研)· 周日 **19:30** `weekly_review`(DEC-279 日清周算:执行面的事 —— 停放方向复位 / 便签消化 / 覆盖债处置 / 概念裁定 / 方向图台账 / 持仓与候选面的失败反思 —— 每晚夜链办;周会 = 周度测量 + 拍板清单) · 周日 18:00 `council_vs_research`(0 LLM · 研究选票 vs 庭:四组收益 / 入场方式并排 / 选择增值 / 距点火分桶 / 右尾左尾名单 · 周会 §4 ⑦ 只念不裁 · DEC-257 ⑤)· 周日 18:50 `mainline_entry_score`(0 LLM · 主线页「角色 × 簇读数」次日开盘入场读数 + 高潮龙头通道影子记分(通道 DEC-272 ⑦ 起关闭)· 周会读 · DEC-253)· 周一 00:40 `ifind_concept_boards`(产业链环节板块成分 · 配额周重置后 · DEC-252 §8c)。

**休市段停机(DEC-290 · 2026-10-16)**:停机窗 = 段前最后交易日 L **20:30** → 复市前一天 P **14:00**(开机线 · DEC-315 ·用户周日下午开机 · 按交易日历算 · `src/core/market_break.py`)。落进窗的定时 job 按政策表 `src/scheduler/market_break_policy.py` 三路:`skip`(每天的复算 / 体检 / 运维 · 非开庭夜空转的夜链 0-LLM 层)· `defer`(周 / 月任务、P 开机前的凌晨任务、L 20:30 后的收尾 → P 开机后 `break_catchup` 先按 L 复检过期表再按表序补一次)· `advance`(持仓 / 净值快照 → L **20:22** `break_eve` 先跑,随后推「可以关机」卡)。窗内错过的触发不恢复、不上「调度器空窗」卡;快讯断档开机后东财往回翻页补齐;系统维护会 / 周锚轻会 / 周会 stub 第 0 步 `weekly-gate`(接力 · 收尾 `weekly-done`)。L 收盘链本身不挪(取数跟数据源发布时刻走)。

⚠️ **EOD 排班的组织原则(DEC-180)**:LLM 任务的起跑时刻 = **它最后一个必需输入落库 + 边际**,
不是从下游倒推留时间。DEC-230 切 iFinD 后数据大致分三个台阶到齐(**逐表时刻以 `generated/JOBS.md` 为准**):
~15:30-16:35(行情 / 涨停池 / 大宗 / 南向)→ ~17:10-18:00(板块成分 / 公告 / 股票名 / 增减持 / 一致预期 / regime)
→ ~18:40-20:03(筹码 / LHB / **资金流 19:30** / 游资 / 两融 / footprint),研报 21:30。

完整的本地 job 时刻表与**总数** → **[generated/JOBS.md](generated/JOBS.md)**(机器生成,勿手抄到这里)。
> ⚠️ 2026-08-12:此处原写死「133 个」,当天新增一个 job 真值即变 —— **两天内就漂了**。
> 已改纯引用式(同 `SYSTEM_NOW` jobstore、`PROJECT_NAMING_AUTHORITY` 先例)。

---

## 3 · 裁决庭(庭日闸 · 三段):夜里备底图 —— 持仓法庭 · 环境档 · 候选票的硬事实与复核点

`daily_council` 分**三段**(DEC-218 D3 · 段序即裁决顺序)。
🔴 **DEC-338(2026-11-23 起)庭不出买单 · DEC-341 起夜里不出任何买入决定**:夜里能定的只有收盘时信息齐、且不依赖次日确认的事 —— 持仓论点(每仓次日预期表三支 + 两种止损)、环境档(顺势账的预算表)、硬事实、线级最强票的一句论点与复核点;打法表第一版、簇的认定、三本账候选池归研判场(§2.1 主干段 ①);买哪只、何时、何价、哪种买法、买多少由白天执行官在程序底线内按当天盘面定(§3.2 · §3.6);恐慌日的宽基由执行官当天尾盘按逆向账买(`etf.beta_rebound` · §3.7 末段),庭当晚只给已买的恐慌仓补离场剧本。庭的名字不改,职责改。

| 段 | 名字 | 裁决权 | 明确禁止 |
|---|---|---|---|
| **段 A** | **持仓法庭** | 🔴 **第 0 格 · 账户回撤每晚必答**(DEC-287 L-8:从高点跌 x% · 总仓 y% · 建议降不降 / 减哪只 / 为什么 ⇒ 一行 `PORTFOLIO_LINE:`)+ **卖出裁决权**(夜里)+ **每仓明日剧本**(持有理由是否成立 · **次日预期表三支**〔超预期 · 符合 · 不及 · 每支一句能核对的读数与动作 · 对着篮子写〔该强不强比篮子同角色〕· 不设「没封板就走」的默认 · `holding.next_day_three_branches`〕· 两种止损〔结构止损只升不降 · `holding.night_stop_ratchet` · 灾难止损机器挂 · `stop.two_kinds`〕· 卖出纪律 `sell_plan` · 资金假设 · 研究链格 `research_view`)· 白天执行官按剧本卖出条款下卖出指令、随时可卖 / 减 / 上移止损;**兑现位是复核点**:到了必答「线还在不在 · 角色变没变 · 上方空间与抛压 · 换成别的是不是明显更好」,继续拿要带新确认;他没裁 ⇒ 机器兜底卖持仓的三分之一(`holding.realize_checkpoint` · 持有不挂日历) | 每仓先答 `cycle_phase`;只核 kill、兑现窗与派发信号(D3);**无 kill 信号 = 维持一句话**,禁重开估值辩论;**「浮亏 X%」永远不是卖出理由**;兑现窗命中 ⇒ 必产终态(`target_reached`);资金流不是 kill 类别(DEC-212 E-2)· 派发段 = 第五类离场证据(`distribution`);兑现到期没人裁而仓还在 ⇒ 出场单与止损腿留着、到期日逐日顺延,当晚必裁离场或以新判断续期(C11 / C13) |
| **段 B** | **底图**(环境档 · 候选票的硬事实与复核点) | ① **环境档 = 顺势账的预算表**:机器锚上可调一档,每条理由带数字或时点(`record_battle_plan` · `gear_reasons` ≥2 条 · 逆向账与事件账不受它约束 · `env.gear_system_new_only`)② **候选票只核硬事实**(`hard_facts` 表 · 走不掉类硬旗 · 近期公告事件 · 正负面:机器按标题初判,庭读正文后裁并落 `desk_act(op='fact_polarity')`(表 `fact_polarity_rulings` · 次晨哨兵看得见、不同意就改判并留痕 · 规则 `judge.fact_polarity` · 回执 `docs/audits/redesign/receipts/WO-COURT.md`),读口只有 `book_basis.model_polarity_of`(庭 / 哨兵 / 执行官谁最后裁谁算))③ **线级最强票**另写一句论点与**复核点**(带来源标签 · 供白天参考 · 不裁买 / 观察 / 否 · `record_card_judgement(kind='stock', fields={thesis, review_point, line_key?})` · 复核点须机器可判 · 到了机器叫醒执行官必答重判、不是到了就弃 · 次日夜里结算 · `night.review_point`)④ 昨日机会账复盘(当天盘面给过什么 × 执行官做了什么 · 七类分开读)| **不出任何买入决定**:夜里场次的买入类裁决一律拒并指路(DEC-341 · 写口原文「DEC-341 · 夜里不收买入类裁决」`src/mcp_servers/record_decision.py:8836` · 闸函数 `_gate_night_no_buy_class`(原名 `_gate_night_buy_only_panic_leg` · 派工单 R4 改名)· 现行键 `plan.night_buy_only_panic_leg`(键名沿用)· 票的论点写 `record_card_judgement`;恐慌日的宽基由执行官当天尾盘买 · `etf.beta_rebound`);`record_battle_plan` 的 `items` · `lines` · `emergent` · `emergent_skips` · `pick_skips` · `not_carried` · `premise_answers` · `research_seat` · `panic_legs` 停收(🪦 这几个入参已退役 · 传了真值整单拒收 · 逐条指路 · `panic_legs` 随 DEC-341);DEC-338 起不写买法、买区、资金优先序;**不派逐票反方子代理**(DEC-316):主会话自写反向最强证据,只认硬事实与本票日尺度读数,群体基率只作背景;段内零现场采集(读证据包 + 增量包 + 研判场终稿 + PG 读口 · 公告类补查除外) |
| **段 C** | 对账行政 | 无买卖裁决权 | 🔴 **当日指令复盘**(DEC-283 D7 · `query_battle_plan` 的 `directives` 与 `arrivals` 逐条答「按当时信息,判断对不对、执行对不对」· 按「入场类别 × 环境档」记账)/ 昨日预案终态对账 / `breached_no_leg` 持仓出终态 / `pending_rulings` 清空 / 教训 / 系统级发现落真载体。**顺延不是降级** —— 没做完的顺延次晚段 C 队头并在终稿点名 |

> 🔴 **读旧版最容易错的地方**:段 B 原叫「机会法庭」(宽裁买入 · 作战清单 · 每只剧本 · 梯队 · 冒头预案 · 本线开盘确认门 · 线级最强票必须落清单 / 梯队 / 跳过 · 资金优先序 · 两笔建仓)—— DEC-338 整体退场,逐条原文与替代物 → `MAP-CARRIER` §3「🪦 2026-11-23 · DEC-338」块;更早的(四段 → 三段 · 漏斗 · 三轨 · RR 闸 · 两槽权限 · 清单形状)→ 同节「🪦 2026-11-12 · 契约与决策地图瘦身迁入的旧口径原文」块 ②。
> 还活着、别连带删掉的:**止损盘中只升不降**;**夜里已答 `distribute` 的票盘中不能降回**(闸门 20 单向面);`query_t1_qualifier`(当日点火资格单 · 读数)。

### 3.1 · 庭夜里看哪些票(票卡 · 候选票的硬事实)

- **票卡覆盖 = 持仓 ∪ 各线前排 ∪ 有夜里论点的票**;**线卡覆盖 = 主线页前十与升温线**(`src/fetch/object_cards.py` 夜版 · 23:40)—— 庭核硬事实、写线级最强票论点的对象就在这张面上。
- 证据包的六页(DEC-233「市场主线页」· 研判场终稿 · 「方向内点火榜」· DEC-227「方向外机械点火簇」· DEC-257「研究选票回踩窗」· DEC-300「强概念 · 大涨不封板」)照出,作票卡与庭核硬事实的来源;它们**不再是买单面** —— 白天买什么由执行官带着打法表在盯盘面上定(两张榜前列对象的核心池 ∪ 持仓 ∪ 打法表三本账的候选池 ∪ 执行官点名 ∪用户提示的对象 · `readings.line_confirm_expand` · §3.2)。原「候选面六项 · `candidate_verdict` ⊆ 候选面机械核」→ `MAP-CARRIER` §3 DEC-338 块。
- 研究票(方向图 `key_stocks`)没点火的只挂 advisory 观察腿等点火;点火或到确认位 ⇒ 白天叫醒执行官(事件 `research_ignition` · 当天买点形态成立的〔范围 `form_ok`〕必答、其余可不答 · 范围标归包 B2 第二段 · 认它买入走事件账 `event:research_leg:<腿 id>` · `book.event`),不再「等当晚庭」。


🔴 **候选池 `candidate_pool` 已不是下注面**(2026-09-07用户拍板):三个来源的 218 只已 soft remove
(`removed_reason='dec218_source_retired'` · 可回滚);池现只喂「持仓+候选异动」卡与 `list_early_candidates`(MCP · 现查 `generated/MCP_TOOLS.md` @2026-10-14 · 旧名 get_early_candidate 已不存在)。
**当前 active 数走 MCP `list_candidate_pool` 现查,不写在这里。**

> ⚠️ **「三个已退役来源」这个说法要拆开读**(`pending_work #426` · 2026-09-08 现查订正 ·
>用户当日拍板(略)):那次是**一次性清扫已在池的行**,**不含停 job** ——
> · `r1_early` / `leader_channel`:**产出 job 真的没了**(`JOBS.md` 零命中)⇒ 名副其实的退役,最后入池 08-28 / 08-17;
> · 🔴 **`footprint_discovery` 的 job 仍在役**(`early_footprint_scoring` · 19:55 mon-fri · `JOBS.md` 在册),
>   **每工作日仍写约 10 条**,且 09-07 清扫之后写的行**不再被清扫、会正常累积**(实测当日已有 2 行在池)。
>   ⇒ 它**继续供料是自洽的**(池仍要喂异动卡与 `list_early_candidates`);不自洽的是把它与另外两个并称「已退役来源」。
> 🔑 **读这一段时的正确问题不是「这个源退役没有」,是「它的 job 还在不在跑」** —— 两者在 09-07 那次拍板里
> 是分开的,而并称一句话会让人以为池里不该再出现 footprint 行(实际会,而且是对的)。

- 🔴 **庭当晚还读两行 0-LLM 队列**(`query_pending_rulings`):`dead_court_inheritance`(上一庭日无 done ⇒ 那夜 fast_track 票端上本庭)与 `ignition_reached_await_court`(研究锚位到价)—— 后者的回答 = 那只票的票卡判断栏(`record_card_judgement(kind='stock')` · 接缝批 `53601006a`),不是买入裁决。

### 3.2 · 买入写口的真实构成(执行官白天的那一笔 · 现行版 · 别记成旧的)

入口只有一个:`record_decision(reason_class='desk_entry')`(盘中新开与加仓 · 不挂父决策 · 恐慌日的宽基也走这里)。核的顺序:形状 → 哪本账(核不过按顺势账过闸)→ 所引读数对事实 → 谁在推 / 归属 → 写口闸 → 快核;**任何一道闸拦下都落一行留痕**(写口闸拒 `desk_gate_rejections` · 快核拒 `desk_quick_check_rejections` · 试算被拦没发指令 ⇒ 放过账 `kind='blocked'` · 三处并进 `query_battle_plan().rejections` · `gates.rejections_logged`)。
🔴 **买入的闸分四档**(DEC-341 · `gates.buy_hard_three` · 开关 `config/desk_guards.yaml`):**硬拦两类** = 程序底线 · 走不掉类硬旗(退市 / ST 类〔按当天简称判 · 净资产为负同属这一面〕· 立案 · 审计意见无法表示或否定 · `redflag.hard_no_bet`);**默认拦、可带证据推翻** = 题材簇 / 原因词线的派发确认(先 `record_line_ruling` 改判再买 · `gates.default_block_overridable`)· 兑现窗超 10 日 · 游资出口日;**必答读数(不拦)** = 待分流 · 板块的派发确认(五行多答一句「已判派发确认 · 为什么还买」· DEC-342 A-10)· 质押 · 商誉 · 硬旗缺数据(当场查实写出处)· 距点火与高潮龙头 · 这只票的类型与今天的打法表配不配;其余只印。**机器核的是事实,不核强弱**(「本线封板 0 家」照收)。

```
desk_entry =
  形状       先答哪本账 book ∈ trend 顺势 / contra 逆向 / event 事件(逆向 / 事件必带 book_basis)· 再五行必答
             (desk_act.validate_buy_five_lines · 缺哪一行回执点名哪一行 · 形状与拒单原文 → receipts/WO-A-registrations/shape_card.md):
             ① line    谁在推:line_key ∈ reason:<词> · cluster:<簇码> · board:<板块名> · event:<硬事实 id> / event:research_leg:<腿 id>
                       + 此刻的读数 [{key, v, as_of, stance}](认板块 / 单票事件 ⇒ 引 market.board_strength_top)· 三者都说不出 ⇒ 不下
             ② stock   role ∈ leader/front/core/follower/unknown(弹性是读数 elastic_tags · 补涨是入场类别 ⑪)· cycle_phase(段位必答 · 哲学 7)· confirm_form ·
                       fit(这只票的类型与今天的打法表配不配 · ≥6 字)· 读数
             ③ entry_class  闭集二十一类(opportunity_ledger.ENTRY_CLASSES · desk.entry_classes · ⑩ core_trend 中文名「趋势回踩」· 不限中军 ·
                            没封过板的前排只走 ⑩ · 回封窗算买得到)
             ④ risk    driver(谁来推)· window_td(兑现窗)· size_note(用机器上限的几成 + 一句为什么)· stop_anchor{kind, atr_multiple}
                       (机器核倍数 · 窄于 STOP_ANCHOR_NARROW_ATR〔1.5 倍日波幅〕写一句 stop_note · 不改写)· conviction ∈ probe/confirm/full(把握三档只是说法 · 确认 = 篮子四条)·
                       上午买入另答 hold_today(今天卖不了,靠什么扛到收盘)
             ⑤ counter 最强的一条反向读数(必须是读数 · 套话拒 · 第 ① 行对象待分流 ⇒ 多答一条分流方向的读数 ·
                       第 ① 行认的板块处在派发确认 ⇒ 多答一句「已判派发确认 · 为什么还买」)
             + distance 四个数(距今日均价 · 距昨收 · 距点火位 · 距点火几个交易日 · 机器按成员表核)· 缺位写 gaps「缺 X · 改读 Y」
             + 次日预期表三支 next_day_plan{beat, inline, miss 各 {if, do}, realize_target, …}(只写旧 sell_rule ⇒ 拒)
             + 结构止损口径 stop_basis ∈ hold_15m(缺省 · 跌破后 15 分钟没收回)/ close(收盘在其下)· touch 拒
             + 硬旗缺数据 ⇒ flag_answers[{flag_id, answer, source}]
             + 首封(entry_class='first_seal')必答 first_seal.kind ∈ emotion / one_day_hot_money / hard_catalyst;
               选 hard_catalyst 必带 hard_fact_id(hard_facts 里这只票的有效行 · 查不到 ⇒ 拒)
             + 半路(breakout_midway)第 ① 行要有「线内近 15 分钟新增封板」或本票「突破带量」读数之一
             + 行业 ETF(line_basket_etf · config/etf_line_map.yaml 里的)五行必引 ETF 自己的读数之一 · 三只恐慌宽基只走 panic_index_etf
  AND 哪本账     book_basis 机器核是不是事实(所引读数要是当下那一拍 · 太旧 cited_stale · 逆向账 drawdown 另核量级:落在该键
                 近 120 日分布最差的 10% 以内 · 恐慌格依据只给 512100 / 159915 / 510300 三只宽基 · 事件账的硬事实只认首日、要是推力
                 〔模型裁成正面或机器初判是硬催化〕· 控线要机器控线证据单 + ≥2 个不同键 · 催化 / 研究腿 /用户提示各有核对器)·
                 核不过 ⇒ 不拒,按顺势账过闸并在回执与
                 指令账 book_effective 写明    ← src/core/book_basis.py · book.three_books
  AND 读数是事实  每条所引读数对读数字典登记了出处的表(线表 line_tick_5min · 成员表 line_member_tick · 簇与核心池 · 板块强度榜 ·
                 市场卡 · 持有期读数)在 as_of 那一拍(取不到取之前最近一拍)的真值,差超过容差 ⇒ 拒并回真值与截点;
                 字典没有的键 ⇒ 拒;那一拍缺 ⇒ v 写 null 且 gaps 必写    ← src/db/cited_readings.py · desk.cited_readings_checked
  AND 谁在推     原因词线须 = 当下归属(home_line.homes_asof)· 不同 ⇒ 先 record_line_ruling 改归属(≥2 个不同键的本对象当下读数 +
                 一句证伪 · 机器不悄悄改回)· 板块须是它所属且此刻在板块强度榜上的 · 单票事件核存在、时效与是不是推力(不受首日
                 限制:事件第二天还在推仍可认 · 只是按顺势账过闸 · desk.who_is_pushing · desk.home_line_override)
  AND 硬旗       走不掉类硬旗 hit ⇒ 拒;missing ⇒ 必答 flag_answers(答 clear 带出处过 · 没答拒 · 读库失败也记 missing,
                 不当干净、也不直接拒)· ETF 的审计意见与商誉 = 不适用
                 (闸门 18 · 「今日点火资格」那一半对执行官买入不施 · 距点火进 distance · DEC-298)
  AND 窗口先验   realize_window_td ≤ BET_WINDOW_MAX_TD    ← 闸门 15 · 默认先验 · 推翻 = override_of=['bet_window'] + override_basis
  AND 兑现依据   realize_basis 四选一(业绩窗 / 产业链传导 / 主力建仓完成 / 题材点火)← 闸门 15
  AND 段位自洽   自答 cycle_phase = distribute ⇒ 不新买(闸门 20)
  AND 对象状态   第 ① 行对象 ∪ 归属线 ∪ 所在簇里最严的状态:题材簇 / 原因词线派发确认 ⇒ 默认拦(快核 leader_break · 先改判再买 ·
                 改判后 30 分钟内在同一对象上买入记 price_trace.rejudged_within_30m)· 板块派发确认 ⇒ 必答一句不拦 · 待分流 ⇒ 必答不拦
                 (phase.line_state · 对象状态五类 H / B / L / M / 价 · 板块与当天 0 封的对象只看价)
  AND 游资出口日 C8 · 默认先验 · 可按推翻协议推翻(DECISIONS.md C9:留)
  读数照记、不因此拒   新爆线跟风(只印一行 · C9)· 追高(由第 ⑤ 行与 distance 承接 · 不另要 disconfirming_evidence)·
                       用上限几成(risk.size_note · 下偏闸 DEC-342 已删)· 质押 / 商誉(必答读数)
  AND 载体门     买入类决策挂任何 executable 腿 ⇒ 拒(闸门 15b · 止损走 stop_loss_trigger · 复核点走 next_day_plan)
  AND 程序底线   quick_check(src/core/quick_check.py · 一个纯函数三处共用 · 按指令的哪本账过闸 · floors.quick_check_buy_side):
                 三本账都拦 —— 整手 · 涨跌停价带 · 封死不排队(limit_sealed:涨停 ∧ 板上无卖单;成员表回封窗那一格成立〔那一拍不旧于 RESEAL_TICK_FRESH_MIN 分钟〕可挂 queue_limit;
                 首封带卖单可挂、板一封死未成交 ⇒ 当日失效)· 单只 ≤25%(与该票 20 日日均成交额 2% 取小 · sizing.single_cap)·
                 持仓只数上限(ceil(档位 ÷ 全部持仓实际平均仓位)· 4 ~ 10 · sizing.holdings_count_dynamic)·
                 当日停手线 · 亏损仓不加 · 止损必须在位且低于此刻现价 · 以损定仓上限 · 同线上限(持仓 + 在途 + 今日已买 ·
                 同一对象 = 指令第 ① 行认的对象,其它票按各自最近一张五行买入的第 ① 行认、键集合任一相同即同一对象 · 同一题材簇的成员线并成一个对象 · line.same_line_max)· 走不掉类硬旗 · 程序底线要用的数读不到 = 拒;
                 只拦顺势账 —— 全部持仓 + 在途买入 + 本单 ≤ 环境档上限 · 空仓档不新开 · 市场亏钱闸(开盘锁 · 盘中锁);
                 本周停手线:顺势账降一档,逆向 / 事件账不新开不加仓;
                 挂着的买单可成交那一拍重核新增敞口底线;可成交价 ≤ 结构止损 ⇒ 不成交、当日失效(stop_breached)
  股数上限       四个数取最小(sizing.risk_budget_only · 回执印四个数与哪个在起作用):风险预算 ÷ 灾难止损宽度 · 单只上限扣已有 ·
                 这本账的预算余量(只顺势账有)· 按板别最小申报单位取整;灾难止损宽度 = max(2 × ATR20, 结构止损宽度 + 0.5 × ATR20)
                 (src/analytics/volatility.py:155 · DISASTER_BELOW_STRUCTURE_ATR)· 结构止损 = 他写的那条,不改写
  内容门         五件套照旧(闸门 1 / 8 / 8b · DEC-287 E-2):判断 · 置信度 · 带源理由 · 证伪都在五行里(哲学 2)——
                 带五行的买入不必另写 reasons / citations / falsification,写口从五行回填(证伪 = 结构止损那一句 · 带口径);
                 置信度顶层或五行里给其一(裁定 C14)
```

- **不走五行的买入**(只有两种):做T 先买腿(`playbook_clause` + `t_isolated` 挂持仓那条段 A 决策)· **用户坚持**(`basis_kind='user_insist'` + 他的原话与执行官的不同意见 · 不要求五行 · 可带 `book` / `book_basis` / `flag_answers` · 次日预期表三支照带 · 底线照拦 · 任何票都走得通)(分流见 `src/db/desk_act.py::validate_directive_basis` · 五行只对 `desk_entry` 的买入)。`line_new_first` · `offlist_approved` · 买入用的 `playbook_clause`(含原恐慌腿那一支 · DEC-341)退役(传了拒并指路 `desk_entry`;恐慌日的宽基 = 逆向账五行 `book='contra'` + `book_basis={kind:'panic_grid'}` + `entry_class='panic_index_etf'`)。
- **换仓买腿照写五行**:`reason_class='desk_entry'` + 五行 + `rotation_of`(配对的那条卖出指令);`rotation_of` 只管底线豁免(当日 / 周停手线与档位上限 · 配对卖单当天成交了才享受 · 豁免资格读持仓剧本,剧本缺按回退找 · `desk.rotation_exempt`),不免五行,顺势账的换仓买腿照受市场亏钱闸(`src/core/quick_check.py:779`)。
- **成交之后**(包 C · `stop.two_kinds` · `holding.realize_checkpoint`):机器挂两条止损腿 —— 结构止损(他写的那条 · 按 `stop_basis` 口径认)与灾难止损(永远在结构止损下方至少 0.5 × ATR20 · 到价他只能提前卖、不能裁暂不卖 · 窗过机器全清),**都从次一交易日开盘起生效**(当天价破结构位只出一条必读 `holding_structure_broken`);首笔买入成交那一拍冻结这一持仓周期的成员篮子(`desk_fill.fill_row` → `holding_basket.freeze_basket` · 保存点里冻 · 失败不挡记账 · 加仓不重冻 · `holding.basket`);浮盈保护只把结构止损往上抬(`stop.two_kinds`);复核位按次日预期表与他写的 `realize_target`(没写不挂 · 到了先交他 · 没裁机器兜底卖三分之一)· 必种论点行(论点 = 第 ① ② 行合成 · 证伪 = 结构止损那一句与失效条件)· 加仓带更紧的结构止损 ⇒ 改旧腿的价、不并存两条;加仓时灾难腿跟着抬(单调上调到「加仓价 − 灾难止损宽度」· 不放宽 · 名下没有活的可执行止损腿 ⇒ 按这张加仓指令补挂)· 入场类别与所引读数进 `price_trace`。
- **止损腿的维护**(`receipts/WO-CFIX.md` 十一条):冲正一笔清仓卖单后持仓回来了 ⇒ 两条止损腿当场重挂(冲正加仓不回退已收紧的腿);换单带入的腿保留原来的止损角色与分腿比例,腿上股数取整到 0 ⇒ 写口拒(不当全清);「只许收紧」补了两个缺口(盘中换单不许放宽口径 / 下调线 / 撤腿 · 到期日不许早于今天);次日预期表三支按「不及 > 判不出 > 超预期 > 符合」定一个结果(两支同时成立按不及 · 10:30 前判不出的每拍重判 · 预期表落不下不挡成交记账、推 P0)。
- **不买也要记**:被机器事件叫醒而不买 ⇒ `desk_act(op='pass')`,对象 = 叫醒事件号(`pulse#` · `tactic#` · `panic#` · `research#` · 尾盘 `tail#YYYYMMDD:<线键或票码>`)或规范对象键(`reason:` · `cluster:` · `board:` · 单票事件没有线 ⇒ 占位线键 `single_stock_event`),必带一条带数字的读数;事件行标了 `buyable=true`(此刻买得到、没被硬闸拦)的,放过时必带 `buy_if={metric, op, value}`(哪条读数变了就买 · 写口自动登记成条件由机器盯 · 举证对等);同一拍(写完时刻跨度 ≤ `PASS_BATCH_TICK_SPAN_MIN` 分钟)· 同一对象 · 同一理由的多条走批量放过 `desk_act(op='pass_batch')`(批这一层核形状 · 理由 · 同拍 · 同对象,不过整批拒;之后逐条照单条核 · 读数没带由机器预填那一拍 · 同一批写同一个 `batch_ref`);必答事件推出后 `PASS_EXPLAIN_MIN`(10)分钟没答记 `unexplained`(`src/fetch/line_pulse.py:74`);必答只留五种,其余进定时一页,没被看见由机会账 `unseen` 一栏体现(`desk.pass_must_record`)。
- 🔴 **RR 只上卡面与兑现腿,不是闸、不是排序键**(DEC-218 D7)—— `rr_gate` / 几何闸 / EV 闸全部退役;`RR = (目标−入场)/(入场−止损)` 与保本胜率照印卡面,概率判断权给人。
- 买入写口的逐行行为与拒收原文以 `docs/generated/RULES.md`(`desk.buy_five_lines` · `desk.cited_readings_checked` · `desk.entry_classes` · `desk.first_seal_three_kinds` · `desk.home_line_override` · `desk.stop_one_effective` · `desk.pass_must_record`)与 `src/db/desk_act.py` 为准;阈值当前值 → `SYSTEM_NOW.md` §2。

🔴 **判断不读本系统历史胜率**(DEC-272 ① · 2026-10-07):庭 / 研判场 / 哨兵 / 作战台两场的材料里没有分层胜率、实测赔率、历史先验
(样本跨策略更替与缺陷期 · 同日查出三处量尺错);这些只归周会评估系统。照用:同票决策记录 · 反思库定性教训 · **全市场结构基率** · 游资席位历史。

- 🔴 **生命周期算在交易分组上(DEC-292 · 2026-10-16)**:主驱动板块双轴态(`driver_board_lifecycle_daily` · 20:03)印在证据包主驱动行与快审 `line_state`;推翻协议「主驱动 / 缝合主线不在退潮」引它(写口自动附 `machine_line_state` · 冲突照收);**持仓法庭必办项 `driver_weak_break`**:主驱动板块弱(下行 / 退潮 / 沉寂)∧ 连续 2 日收盘破关键位(闸门 19 口径)⇒ 当晚必出终态(hold 写理由 / 减 / 清);不足 5 只票的研究环节不出环节态、不进迁移排名,研判场只对不同意的环节说。
- 🔴 **研究 → 交易三条接缝(DEC-293 · 2026-10-18)**:① **持仓接研究链** —— 研判场普通位对本链 key_stocks 里的持仓落 `HOLDING_NOTE:` 一行(零裁决权)→ 证据包「持仓 × 研究链」页 → 段 A 在链上的仓明日剧本必答 `research_view`(一致 / 冲突 + `follows` 听谁的 / 研究层今夜无判断 · 写口不答即拒 · 答什么都收 · 不是闸)→ 执行官冲突仓按 `follows` 执行;② **快审包看得见研究层** —— 执行官买入前读 `query_quick_review` 的 `research` 段(`src/db/desk_quick_review.py:339`);③ **研究预判机器账** `research_call_ledger`(19 ~ 22 点每小时 · `PREDICT:` 行 · 复权收盘 T+1 / T+w)→ 证据包「研究层记分」行 + 周会 + MCP `query_research_scorecard` · 只是量尺不改权重。
- **每条 `record_decision` 还过闸门 1 五件套内容门**(DEC-287 E-2):理由 ≥1 条每条带来源标签 · 证伪一句机器可判(或 `verdict_falsifier`)· 引用 ≥1 条归四类且值要真 · **数据类陈述零训练数据**(DEC-219);唯一豁免 = `decision_class='execution'` 的成交事实回报;**分析判断永不豁免,豁免不得扩类**。盘中买入 = 五行必答(引对象卡上的读数 · 机器逐项核);卖出指令 = 引用式(引持仓剧本那一条,只补「触发了哪一条 + 读数 + 时点」· DEC-283 K6)。

### 3.3 · 猜测行(已随庭不裁买单退 · DEC-338)

庭段 B 收尾的「猜测行」(`decision_class='forecast'`)与庭前机械预裁名次一起随「庭不裁买单」退(`W0-SPEC` §2.1);历史行照存,`query_decisions` 不传类时默认排除 forecast,分层胜率同排除。「当天盘面给过什么」改由机会账回答(15:10 · §2.2)。

### 3.4 · 资金证据的读法(执行官买入与持仓法庭同用 · DEC-212 · `SYSTEM_NOW §0` #21/#27/#28/#29 升格)


- **资金流在全链只有两个合法角色:否决与事实。** 否决 = 扳机机械核对「非大幅流出」+ 方向层「高权重但流出」告警;
  事实 = 证据包资金段 + F0「资金角色·基因·资金z20d/全史」格。**它不给入围券、不当 kill 类别、不当兑现依据的证据**(位置折价 D 自 DEC-314 A-3 起只印读数、不压仓,无「豁免」可言)
  (`capital_accumulation` 的证据 = 筹码脚印:获利盘 / 筹码宽度 / 股东户数下降 / 缩量箱体)。
- **同期镜像检验**(#27):任何资金量要当方向依据,先证明它不是价格的镜像 —— 与当日涨跌 ρ>0.3 且与次日 ρ<0.05 = 镜像
  (EOD 主力净流入实测:当日 0.354 / 次日 0.009 · n=351,429 · `docs/audits/evidence/2026-09-02-open-audit/lane-L11.md` F-L11-03)。
  要恢复任何资金型方向依据 = **翻案门**:拿出能推翻这组数的反证(样本量 + 效应量)交用户重拍(DEC-226 后不走预注册模板)。⚠️ 这组数是**全市场 EOD 口径**(可信),但「资金不能当方向依据」这句推广**问错了对象**(铁律 44.1:它测的是单票次日,不是板块级主线识别);市场主线层用的是涨停家数 / 连板 / 昨停溢价,不用净流入,不受本条约束(DEC-233)。
- **null ≠ 0**(#28):`lhb_inst` / `block_trade_history` / `holder_trade` 只覆盖已异动过的票,把缺失当 0 加总 = 系统性追高。
  主力口径单一真相 = 超大+大(`capital_flow.MAIN_NET_INFLOW_SQL`),两档任一缺 ⇒ NULL,**禁回落 `main_net_inflow` 源值**(符号反 25.5%)。
- **融资净买入大 ≠ 大资金看好**(#21/#29):融资盘是追涨盘(当日 ρ=+0.20);「去杠杆 ∧ 价格不跌」才是好信号
  —— ⚠️ 后一句**未在本地验证**:只当读数,要进闸 = 一句提案交用户拍板,上线带(略)(DEC-226)。
- **游资席位首先是出口读数**:证据包 LHB 段「⚠游资出口」= 卖出侧硬证据;
  禁把「高胜率游资在买」读成买入理由。
- 🔴 **博弈四问 · 读数版(DEC-261 · 2026-10-02 · F0「博弈」列 / `query_game_state` · 全是读数不是闸)**:每票先看 ① **今天换了多少真筹码**(有效换手 · 带 `eff_float_basis`,`free_share_fallback` 的行分母是 iFinD 自由流通不是扣锁定后)② **现价在谁的成本之上**(真强手成本带中枢 = 大宗机构价 / 机构席 VWAP / 定增 / 增持 / 回购的中位 · `px_vs_strong_cost_pct` · 没有真来源 = NULL;筹码均价带 `px_vs_chip_cost_pct` 是模型估算,分开读 ·用户2026-10-30)③ **这一段是谁在推、谁在走**(20 日边际买方 / 卖方:机构 / 游资 / 外资 / 被动 / 融资盘 —— **段位依据优先引它,五主体 `chip_persona` 标签降为背景 · F2**)④ **散户在不在接**(弱手接盘度 0~100 · 户数 / 融资 / 人气 / 热搜,**不是**四档资金流的中小单 · D-6)。市场级一问在首屏「资金主导方」行:今天是谁的市(机构主导 / 游资接力 / 存量博弈 / 增量普涨)⇒ **只作读数**(原 D1 仓位系数随 DEC-283 R8 退役 · 不再乘进风险预算 · 环境由环境档管一次 · 不定段不当闸)。
- 🔴 **研究层四价拆两层 + 资金主体画像(DEC-263 · 2026-10-03)**:腿价(甜点 / 确认)由 20:03 `research_layer_fill` 机器兜底必有(研判场只在结构变了时覆盖并写依据),研究目标(目标 / 离场)三源并排 `target_price_sources` 供研究选、目标低于现价照写标 `below_price`(已透支是读数 · 全序闸放行目标侧);每方向系统 EPS 覆盖格 ≥80%(typed 或 `system_eps_not_computable_reason`)印在方向页;方向页「画像」行 `capital_sponsor`(资金主体读数)作方向关系与研究判断的读数(方向一级不判段位 · DEC-313);**早期信号 = 机构脚印**(`accumulate_sig` 六条 · 新第六条大宗机构接盘),研报 / 一致预期是叙事温度计 `sellside_stage`(过度共识进拥挤)· 停更率 ≥0.5 进 kill 预核 `sellside_abandon`(取代 DEC-109 §1「consensus 上修起点 = 头号早期信号」)。
- 🔴 **盘中事实卡的票级语义(DEC-264 G1 · 2026-10-03)**:涨停池行印 `〔原因:<票自身涨停原因> ‖ 簇:<簇名>〕`,原因缺印「原因未出」**禁用簇名顶替**;票归簇 = 一票一源(昨夜那份说法 + 今天的新说法 · 不按挂名兜底 · DEC-306 取代 G1)且**当日只升不跳**(按证据强弱);簇原因词起名至少 2 票。读卡的人:簇名是「今天的钱在追什么」,原因是「这只票为什么涨停」,两件事分开念。机会对账多一人群 `research_face`(我们看过的票里 10 日 ≥+10% 却零腿)· 事件哨兵多一路盘中公告(📄 · 盯词进箱 · 其余只印)· 周会多块 ⑥ 三组逐周(连续 4 周观察 < 否 ⇒ 复核 C2 提案)。
- 🔴 **博弈四问 · 结构化答题版(DEC-262 C6 · 闸门 20e · DEC-287 M-4 2026-10-14 改口)**:庭每票答了 `cycle_phase` 就必答 `game_q` 四键(方向级四问随方向段位退 · DEC-313) —— `q1_who_made_this` 谁造成现状 / `q2_who_sells_to_me` 谁卖给我 / `q3_who_is_with_me` 谁与我同向 / `q4_who_takes_over` 谁来接(**每问必答、无配额**:答不出写 `unknown · 缺 <哪条读数>` · 裸 `unknown` / 缺键拒收 · 撤「≥2 问非 unknown」配额〔编造的根源〕· unknown 率周会念 · 词表 `src/core/game_questions.py`;游资意图降为可选读数 · E-3);票级身份列(`buyer_20d / seller_20d`)作段位依据的读数;派发 / 建仓签名**只并排印**(票级卖出 / 拥挤读数 · 可作推翻依据),**不改机械段位** —— 机械段位只按本线线状态(DEC-312),庭判这只票派发须引 ≥2 类本线读数(DEC-314 A-2 · 取代 C6「签名直接作段位依据」);预裁第三行就是机器版的四问读数。

### 3.5 · 环境、相位与腿型(腿型与位置门已随庭的买单退 · DEC-338)

庭的买单腿型机器(已退役 · DEC-338 · `leg.by_consensus_form` · 突破腿 D2 资格降 advisory · 回踩限价由支撑方定 · 连板 ≥3 默认突破腿 · 甜点单腿两次 expired)随夜里买单整体退场:白天买入不挂腿,买点由执行官按当天形态与打法表定(入场类别闭集 · `desk.entry_classes` · 战法簇读法),距点火与追高读数并进五行的 `distance` 与第 ⑤ 行。原文与实证(腿型同票反事实 Npp · D2 三条件的来处)→ `MAP-CARRIER` §3 DEC-338 块。下面四条照旧有效:

🔴 **情绪五相 = 显示标签**(DEC-212 §1.5 · DEC-210 E-5):相位**不调仓位、不调兑现窗、不定腿型、不否决进场**;DEC-342 起它与十维状态标签**只作背景**(`state.two_layer` · `readings.sentiment_phase_label`):打法表三本账开 / 半开 / 关由研判场与执行官按市场卡三行读数(主线度 · 赚亏效应 · 多周市道)判并写一句为什么(`playbook.table` · 主线度三档本身也只是读数),不直接改任何闸、不直接改仓位上限。
原调制表已封存 `_shared/_archive/` ⛔ 不许照它执行;`sentiment_phase_daily` 表与卡面显示照旧(撤的是消费方不是数据)。
🎚 **环境档不是五相**(DEC-283 R1 / K8 · 取代 DEC-212 §1.5「市场状态不调仓位」那半句 · 五相那半句照旧):环境档 = 11 个收盘信号(五亏钱 / 六赚钱 · DEC-312 · 近 5 日均)算出的**顺势账的预算表**(DEC-341 · `env.gear_system_new_only`:顺势账的买入要过「全部持仓 + 在途买入 + 本单 ≤ 档」· DEC-332;进攻 100% · 正常 70% · 防守 30% · 空仓 ≤10% 不开顺势新仓;逆向账与事件账不受它约束、不设预算上限,只受程序底线 ⇒ 大跌之后顺势账被压到最低的同时逆向账是开着的),风险上限不是预测;夜庭在机器锚上可调一档(≥2 条读数),盘中降档随时、升档 ≥2 项读数转强 ∧ 一天一次一档(不看钟点 · `env_gear.intraday_change_violation`);它只约束顺势账的新开与加仓(快核守买入侧),档位低于实仓不强制减;它不是任何买法的开关(今天顺势账开不开由打法表当场定)。判据与五相无关,别借五相实现(`test_dec212_phase_is_display_only` 照旧钉五相)。
🔴 **市场级仓位系数退役**(DEC-283 R8):DEC-261 D1 / DEC-270 ② 的量能系数不再乘进风险预算(恒 1.0 的读口与系数形参 DEC-342 死件确认删)—— 环境只由环境档管一次;七格读数与标签照产只印。

### 3.6 · 其他 LLM 环节的裁决权边界

| 环节 | 有什么权 | 没有什么权 |
|---|---|---|
| `mainline_review` 研判场 | **产方向图 + 市场主线块 + 打法表第一版与明日路径预案 + 簇的认定与状态裁定 + 线卡判断栏 + 归属裁定 + 三本账候选池**(DEC-338 · DEC-341):全景席状态句之后必接打法表(`record_battle_plan(playbook=…)` · 每行引一条机器核得了的读数 · 次日逐行记分 · `playbook.table`);机器提议的题材簇逐个认、机器初判的状态逐个裁(`record_cluster_ruling` · `record_line_ruling` · 改写带 ≥2 个不同键的本对象读数 · `judge.machine_initial_model_final`);主线页前十与升温线每条线写 明天怎样算强 · 复核点(线卡 · 怎样算坏 · 到了必答重判 · 机器可判 · `record_card_judgement(kind='line')` · 次日夜里逐条结算)· 线内角色 · 一条最强反方 · 是不是明日主攻(标记 · 夜里结算照样给它记分);🔴 DEC-306:归属席逐只裁证据包「🧭 归属页」的待裁票「市场把它当哪条线交易」(`record_line_ruling` · 裁了就是全系统认线的标准);全景席答市场状态句(`record_market_state_ruling` · 是打法表的输入 · 不直接改任何闸 · `state.two_layer`)与其余簇一行六格;分类对照 `rule_sector_taxonomy`(M-2);改写机器 `phase_reading` 必带 ≥1 条新增读数并 `record_cluster_phase_override`;**簇不立方向**(DEC-239 D3);每条主攻答主导环节 + 各环节双轴生命周期 + 钱往哪迁(DEC-289 P1 · 环节谱由机器写 · 只对不同意的环节说);每条研究方向答它和市场线的关系(`line_relations` · 方向一级不判主力周期段 · DEC-313);压测只给研究方向席 | **不出买卖裁决**;不写价位、不出「建议进庭」名单、不出冒头名单;线卡判断栏是参考不是授权 |
| `overnight_sentinel` 哨兵 | **隔夜事实增量 → 每条落到对象 → 修打法表与路径预案**(DEC-338 · DEC-341):持仓与各对象前排的隔夜公告 · 停牌 · 外盘读数写进卡;隔夜事实清单 `overnight_fact_list` 里的每一条落到四选一(`pool` 进某本账的候选池 · `watch` 点名盯盘 · `map` 映射到板块或簇 · `skip` 写明不做)+ 三格(级别 · 新鲜度 · 资金确认竞价后机器补)· `desk_act(op='catalyst_dispose')` · 机器按清单核漏写(`missing_refs` / `late_refs` · `sentinel.catalyst_disposal`);据此 `desk_act(op='revise_playbook')` 修打法表(只改变了的行 · 每处带读数);四类客观隔夜事件白名单照旧(对象只剩持仓剧本挂的腿) | **不重裁**、不重判机械三类(读预核包);不放行、不否决买单(没有夜里买单);环境档与档位理由不是否决面;零买入(闸门 15c · `_BUY_SIDE_DENY_TASKS`);三禁照旧(不重排 · 不重赋权 · 不在白名单外裁量) |
| `endgame_plan_am`(上午场)/ `endgame_plan`(下午场)· DEC-279 起常驻 · 🔴 **DEC-283 起 = 执行官 · DEC-332 起直接成交 · DEC-338 起底线之内全权** | **底线之内全权** —— 权限边界唯一全文 `endgame_plan/SKILL.md` §1,本行只列名字:开哪本账 · 买哪只 · 何时 · 何价 · 哪种买法(入场类别闭集 · `desk.entry_classes`)· 买多少(用以损定仓上限的几成 · `risk.size_note`)· 何时卖 · 做不做T,直接下指令(过快核即当真实限价单 · 行情可成交由机器记成交 · DEC-332)· 修打法表(09:26 · 10:00 / 13:00 复核 · `desk_act(op='revise_playbook')` · 夜里没表 ⇒ 开场自写简版标「无夜版」)· 主动出手时点必答(`op='initiative_answer'` · 三本账各自此刻最值得买的一只)· 登记想等的条件(`op='register_condition'`)· 买入 = 先答哪本账、谁在推,再五行必答(`desk_entry` · §3.2)· 卖出 = 引用持仓剧本那一条(`hard_clause` 引止损 / 证伪 / 卖出档 · `reading_shift` 剧本外卖减)· 当场改归属与对象状态(`record_line_ruling` · ≥2 个不同键的本对象当下读数 + 一句证伪 · 当天对每个读方生效 · 机器不悄悄改回 · `desk.home_line_override`)· 裁催化正负面(`op='catalyst_polarity'`)· 登记「这个数取错了」(`op='fact_dispute'` · 不改数)· 记用户的盘中提示(`op='user_hint'`)· 点名要盯的票(`op='watch_name'`)· 不买写放过(`op='pass'` · 买得到的带 `buy_if`)· 到价两段窗(卖出侧 · `AI_TIMEOUT_S` · `WATCH_MAX_MIN`)· 改档 `set_gear`(≥2 条带数字的读数 · 一天一次 · 一档 · 盘中上调不再限 10:00 之后)· 做T 全交执行官(DEC-288)· 卖出 / 减仓 / 上移止损随时 ·用户意见走三步法(DEC-332 ④)· 方向对时点不对 `timing_only` 轻记账 | **改不了程序底线**(持仓只数上限〔ceil(档位上限 ÷ 当前全部持仓的实际平均仓位)夹在 4 ~ 10 之间 · 空仓且单只都是 25% 时即持仓 ≤4 · `sizing.holdings_count_dynamic`〕· 单只 ≤25%〔与个股容量取小〕· 当日 −5% 停新开与加仓 · 本周 −12% 有效档降一档〔逆向 / 事件账不新开不加仓〕· 亏损仓不加 · 止损必须在位 · 同线上限 · 整手规则 · 走不掉类硬旗 · 底线要用的数读不到拒买;顺势账另受 **全部持仓 + 在途买入 + 本单 ≤ 档位** 与市场亏钱闸(开盘锁 · 盘中锁)—— `quick_check` 落库前机械核 · **只管买入侧,卖出永不被拦**);对象派发确认是默认拦(先改判再买 · 改判留痕记分)· 待分流是必答读数不拦;**止损盘中只升不降**(`tighten`;盘中否决前缀 `hard_red_flag:` / `distribution:` 已退役,对卖出预案只许收紧,要收口走当晚 `court_dispose` · C7 · `desk.stop_one_effective`);到价止损先交执行官裁 —— 默认卖,暂不卖须带读数、5 分钟后仍在线下会再交,没裁机器照腿代卖(DEC-334 A);灾难止损他只能提前卖、不能裁暂不卖或再看(窗过机器全清 · `stop.two_kinds`);夜里已答 `distribute` 的票盘中不能降回(闸门 20 单向面);每条指令经写口 + 快核留痕 |
| 盘中作战台对话面(DEC-279 起 = 上午场 / 下午场常驻会话加载插件 skill `intraday-ops-desk` · 手开只作主场挂掉时的兜底) |用户对话 · 异动归因 · 🧑 **三步法**(DEC-332 ④ · `desk.user_insist`):用户说买 / 卖 / 加 / 减 / 撤 ⇒ 执行官先独立判断 ⇒ 一致即出指令 ⇒ 分歧先说建议 ⇒用户坚持即照办(`basis_kind='user_insist'` · 记在执行官名下、单列记分)· 机器成交记错了的应急更正(`void_execution` / `record_execution` ·用户确认后) | 🔴 **底线照拦**(用户坚持的单同样过快核 · DEC-283 R10(略)已撤);用户自主单路径(`user_adhoc` 直接落单 · 扳机直推)已撤 —— 全部持仓由系统管;成交不靠用户回报(机器按指令记);状态类强制现查 PG;**用户的观点不作执行官指令的依据**(走完三步法他坚持的那一条除外 · 防串味 · 铁律 15 给最强反方) |
| `weekly_review` 周会 | 五把核心尺 + 之后各 DEC 加的读数尺(清单 = 周会 spec §1~§4)+ DEC-341 起读五样(买法 × 买入那一刻的主线度档的记分 · 机器初判对模型改写 · 尺子记分卡 · 规律记分卡 · 三本账各自的盈亏 · `weekly.four_things` · `score.four_scorecards`)· 机会账按来源类 `source_class` 分开数 · 打法表逐行结算 + 研究记分与欠账 + 提案(只提「方法层面要改」的议案 · 要改什么用户拍板)· 🗳️ **拍板清单置顶**(DEC-279) | **不下 buy / sell、不写方向图**;方向图类欠账留台账交当晚研判场 |
| `industry_chain_research` 周日正研(🔴 DEC-287 C′-1 起 = **周锚轻会**:只做无锚全市场扫 + R6 新主线表 · 全三态排序截断 · 预判下周轮动 + 上周打分 · 软退役 / 覆盖债核漏;逐链深研交夜链重研位) | **方向图重排权**(DEC-220 ①):对 `active` ∪ `parked` ∪ 本周新发现**统一重排**,排序键 =「这条方向现在能供出的最强票有多强」(机器摆事实 + 每名写一句机器读不到的理由)· 前 10 留 `active`、第 11 名起 `parked`(周中点火的停放方向由研判场当晚复位 · 只复位不重排 · DEC-279) | **不下 buy / sell**;`parked` **不是** `retired`(论点没死 · thesis/链图/四价全保留 · 下周排得回来直接改回)—— **退役是判断,截断是排名**,重排永不产生 `retired` |
| `system_maintenance` 系统维护会(🔴 DEC-324 · 2026-11-01 起只出清单 · 周锚日接力第一棒 · **开发会话**,不是投资会话) | 读未结 `defect` 与机器转来的红项(绕路计数 · 日报连红 · 死对象扫描)· 四个检查器 · 零读方表 → 分诊 → 查根因 + 影响面三问 → `pending_work` + 一张清单卡 + 一句开工话(目标 30 分钟 · 最长 60 分钟 · 无红项一行收棒)·用户开 Code 照清单修 | **零投资裁决权**(不调任何投资写口 · 不写方向图);**不改代码、不建工作树、不合入**(周日晚无人盯的合入不划算 · DEC-324 §0);不改 `~/.claude/`、不建改定时任务、不跑生产迁移 |

🔴 **盘中的 LLM = 作战台两场常驻 · 执行官**(DEC-279 常驻 · DEC-338 · DEC-341 · 固定要答的 = 09:26 修打法表 · 主动出手时点〔09:35 开盘提名起 · 时刻以 `desk.initiative_points` 为准 · 14:30 并进尾盘窗三件事〕· 10:00 / 13:00 复核打法表 · 收盘之后复盘;其余只为必答五种被事件叫醒〔其余汇成定时一页〕+ 卖出侧到价裁定 + 巡检 · `desk.pass_must_record` · `desk.patrol_cadence`);
**每条指令记成交之前过本地 0-LLM 快核**:一个纯函数 `src/core/quick_check.py::quick_check`,三处共用 —— `record_decision`(执行官指令落库前 · 买入侧不过即拒收、不成交 ·用户坚持的单底线照拦)/ 到价待判行(印快核一行)/ 挂着的买单可成交那一拍(`desk_fill.fill_floor_recheck` · 不过继续挂 · DEC-334 B-2);上下文由 `src/db/desk_floors.py::load_context` 装:有效档取「当日计划行 → 机器锚 `env_gear_daily`」(来历进 `gear_source` · 两样都读不到 ⇒ 未知态 ⇒ 买入侧拒)· 线状态读 `line_tick_5min` 最新一拍(当天还没有常规拍时到 09:30 + 保鲜分钟数为止取夜里那一半 · 之后仍没有 ⇒ 判不出)· 持仓剧本当日缺 ⇒ 回退最近一份(≤5 个交易日 · 带剧本日期);每条底线一个开关 `config/desk_guards.yaml`(应急用,不是回滚路径);
**到价先交执行官**(只剩卖出侧):三条到价路径(`trigger_scan` / `auction_trigger` / `close_trigger`)共用 `src/core/arrival_router.py::route_card` —— 卖出腿(复核点 · 结构止损〔按腿上的口径认:收盘在其下 / 跌破后 15 分钟没收回〕· 灾难止损 · R1 / 隔夜止损 / kill / 庭写死的卖出档)⇒ `desk_arrival_pending` 待判行 + 事件流唤醒执行官,90 秒内无裁定或看窗到期 ⇒ 机器照腿办(止损类照腿上写的比例代卖 · 缺省全清 · 复核点兜底卖持仓的三分之一)、P0 卡说清结果;向下保护腿裁暂不卖后 5 分钟仍在线下 ⇒ 再交一次(DEC-334 A);灾难止损不收「暂不卖」,小于可卖股数的卖单结不掉这次到价;止损腿按到价那一拍的价派发、不拿新报价重核;推卡被节流也照写到价行(`receipts/WO-CFIX.md`);当天买入的仓这些腿次一交易日才生效(`arrival.ai_first` · `desk.stop_one_effective`);买入方向的腿到价只推信息卡;
**扳机与巡逻是 0-LLM**(只做条件核对与预案状态转移,永不产生新判断、永不下单 · 红线 8 的 0-LLM 例外 · DEC-171);
**执行窗前最后一步永远是本地 0-LLM 机械核对**(哲学 3)。风险侧由程序底线守(盘中执行官与用户都改不了);卖出侧的硬条款(止损 / 证伪 / 庭写死价量的卖出档)按持仓剧本文本核;买入侧没有夜里写的条款可「临时起意重裁」—— 每笔是当场的判断,五行留痕,当晚段 C 逐条复盘、机会账对着当天盘面记分。

### 3.7 · 作战计划 = 底图 —— 夜里交给白天的那一份(DEC-283 D5 · DEC-338 · DEC-341)

| 部分 | 是什么 | 写 / 读 |
|---|---|---|
| **打法表**(DEC-341 · `playbook.table` · `playbook.path_plan`) | 市场一句话(按市场卡三行写:主线度 · 赚亏效应 · 多周市道 · 十维标签与五相只作背景)+ 十维里今天最要紧的三条读数 · 三本账各自 开 / 半开 / 关与为什么 · 今天偏好的票型 · 优先与回避的买法(从入场类别点名)· 买在哪一刻 · 明日路径预案(主情形 + 备选 · 每个带机器可判的确认读数)· 三本账的候选池(对象,不是买单)· 换表条件;**每一行必须引一条机器核得了的读数**,次日逐行记分(`playbook_row_settlement`) | 写:研判场 `record_battle_plan(playbook=…)` 第一版 → 哨兵按隔夜事实修 → 执行官 09:26 修、10:00 与 13:00 复核(`desk_act(op='revise_playbook')` · 只改变了的行 · 每处带读数)· 夜里没表 ⇒ 执行官开场写简版标「无夜版」;住 `playbook_versions`(有版本 · 不住计划行 · `receipts/WO-D.md` §六第 1 条);读:`query_battle_plan().playbook`(`has_playbook=false` = 版本日期不是今天)· 盯盘面与事件流判「打法表点名的对象」读 `playbook.pool_objects` |
| **环境档** | 机器锚(`env_gear_daily` · 20:01 · 慢档 11 信号 · 五亏钱 / 六赚钱 · DEC-312 · 冰点被修复后快通道:原 5 日均档 · 防守地板 · 剔冰点日重算档〔封顶正常〕三者取高,非冰点日不足 2 个只留防守地板 · DEC-330 B2 · DEC-334 E)→ 夜庭定档(可上下调一档 · `gear_reasons` ≥2 条且每条带数字或时点)→ 盘中改档日志 ⇒ **有效档**(本周 −12% 停手线再降一档);档位上限 = **顺势账的预算表**(顺势账的买入:全部持仓 + 在途买入 + 本单 ≤ 档 · DEC-332 ③ · DEC-341 · 逆向账与事件账不受它约束);防守档只剩 30% 的顺势账上限(「当日只做一只」退 · DEC-338)· 空仓档不开顺势新仓;**计划行缺 ⇒ 有效档取机器锚**,回执与卡上写明「环境档取机器锚」 | 写:`record_battle_plan` · `desk_act(set_gear)`;读:快核 · 三份就绪包首屏 · 账户卡 `account.gear_effective`(`basis` = court / machine_anchor)· 执行官 |
| **簇的认定与状态裁定**(DEC-341 · `cluster.theme_cluster` · `phase.line_state`) | 机器每晚提议哪几条原因词线是同一件事(`cluster_proposals` 20:10)· 研判场逐个认(认下的有效 3 个交易日 · 同线计数把簇内成员线并成一个对象)· 线 / 簇状态的机器初判(待分流 / 派发确认 · 带防抖)由研判场夜里、执行官盘中裁定 | 写:`record_cluster_ruling` · `record_line_ruling`;读:快核同线计数与对象状态(取最严)· 对象卡 · 机会账 |
| **线卡 / 簇卡判断栏** | 研判场写:明天怎样算强(`strong_if`)· 复核点(线卡 · 怎样算坏 · `weak_if`:到了机器叫醒执行官必答重判、不是到了就弃 · `night.review_point`)—— 只许 `<字典键> <比较符> <值> [@HH:MM]`,编不成条件的句子拒收并点名第几句 · 核心池角色 · 一条最强反方 · `attack` 明日主攻标记 | 写:`record_card_judgement(kind='line')`(只收 `mainline_review`)⇒ `card_judgement`;读:`query_object_card(kind='line')` 的 `judgement`;20:25 夜里结算 |
| **票卡判断栏** | 庭写线级最强票的一句论点 `thesis` 与**复核点** `review_point`(DEC-341 起改名 · 原叫论点死线 `dead_line` · 读口与夜里结算两个键都出 · 机器可判 · 引 `line.*` 必填 `line_key` · 落不到跌停价以下 · `plan.dead_line_above_limit_down`) | 写:`record_card_judgement(kind='stock')`(只收 `daily_council`);读:`query_object_card(kind='stock')` |
| 🪦 **恐慌腿**(DEC-323 · DEC-338 单列 · **DEC-341 退场**) | 夜里不再写:`record_battle_plan` 的 `panic_legs` 入参停收(传了整单拒收 · `src/db/battle_plan.py:255`)· 块恒空(读方清单 `receipts/WO-C.md` §5.3);恐慌日的宽基改由执行官当天尾盘按逆向账买(本节末段) | 庭当晚只给已买的恐慌仓在持仓剧本里补离场剧本 |
| **每仓明日剧本**(`holdings_scripts` · 段 A S7) | 持有理由是否成立 · 次日预期表三支(超预期 · 符合 · 不及 · `holding.next_day_three_branches`)· 两种止损 · **卖出纪律 `sell_plan`**(执行官持仓卖出指令引 `sell_plan[i]` · DEC-285 ②)· 档位 vs 实仓建议(不写时间止损 · DEC-314 A-5)(**不写做T** · DEC-288:做T 由执行官盘中定;`thesis_holds=false` 的仓快核 `t_exit_holding` 拒做T 买腿)| 每只持仓必有(写口核);哨兵照抄不重判;执行官按它下卖出指令 |

**生命周期**:研判场写打法表第一版(`playbook_versions`)→ 段 B 收尾 `record_battle_plan` 一次写完计划行(停收入参传了整单拒收 · 覆盖写版本 +1)→ 07:30 哨兵把隔夜事实落到对象、修打法表 → 三份就绪包首屏 → 执行官开场读底图、09:26 修打法表、主动出手时点提名 → 盘中卖出侧按持仓剧本、买入侧当场先答哪本账再五行 → 段 C 复盘 · 夜里结算逐行记分。计划行写口只装 环境档 · 持仓剧本 · 账户回撤格 · `portfolio_line`;打法表另住 `playbook_versions`(`plan.night_strategy_day_execute` · `plan.base_map`)。
🔴 **夜里产物的五种形态**(各自独立,不合并成一个「夜链没跑」的总开关 · `night.missing_forms`):

| 形态 | 机器怎么做 | 执行官开场 |
|---|---|---|
| 齐 | 正常 | 读底图,写今日开盘判断 |
| 缺判断栏(研判场没跑 / 没收工) | **不因此拒买**;线卡判断栏整格写「夜里判断缺」(`judgement_missing`);计划行不在 ⇒ 有效档取机器锚 | 写明「今晚没有线判断,以盘面认对象」 |
| 缺打法表(计划行里没有 `playbook` 块或版本日期不是当日 · `has_playbook=false`) | **不因此拒** | 开场按机器底图自己写一份简版并标「无夜版」(`desk_act(op='revise_playbook', base='desk')` · 哨兵当天 pool 的对象自动并进) |
| 缺持仓剧本(庭没跑而有持仓) | 买入正常;卖出 / 做T / 加仓挂父项回退最近一份带这只票剧本的计划行(≤5 个交易日 · 指令记剧本日期);保护腿沿用上一夜的、止损只收紧、到期逐日顺延;账户卡每仓标剧本日期 | 逐仓先答「论点还在不在」 |
| 机器底图也缺(收盘后作业没跑或数据缺) | 顺势账的档位读不到 ⇒ 顺势账买入拒(`data_unknown`);逆向账 · 事件账 · 卖出与机器代卖照常;`missing_cards` 列出缺哪几张卡与对应作业回执 | 可用读口现查;顺势账买不了,逆向 / 事件账照写五行;先报用户|

🔴 **恐慌日的宽基**(DEC-341 · `etf.beta_rebound` · `book.contra` · 取代 DEC-323 夜里写恐慌腿):14:40 `panic_grid_intraday` 判恐慌格(宽基单日大跌 ∧ 中证1000 隐波跳升 · 门槛按滚动口径)⇒ `WAKE panic_grid`(必答 · 多半 14:41:02 出)⇒ 执行官尾盘先买计划仓位的一半(512100 / 159915 / 510300 三选一 · 逆向账五行 · 不挂父决策 · 环境档 / 空仓档 / 开盘锁 / 盘中亏钱闸不拦,单只上限 / 持仓只数 / 停手线照拦)→ 次日 09:25:40 `panic_topup`(昨天买了一半且今天还持有才发 · 必答 · 竞价至 10:00 视高开补另一半或不补 · 写口只在 09:25 ~ 10:00 按逆向账收)→ 庭当晚给已买的恐慌仓写离场剧本(反抽到次日预期表写的复核点先交执行官 · 买入后第 3 个交易日 14:30 是复核点〔先交执行官裁 · 窗内没裁机器兜底卖持仓的三分之一 · 只这一次 · 不是到期走〕· `src/fetch/desk_jobs.py::write_panic_review_points` · 灾难止损照挂);账户卡「恐慌半仓」一格 `account.panic_half`(提交 `b657b8620`)。

任何一张卡的数据日不是上一交易日 ⇒ 那一格 `stale=true` 并印数据日;陈旧不当 0、不当否定。

---

## 4 · 三条账 —— 最容易混的地方

系统里同时跑着三条**互不相干**的账。搞混它们会得出完全错误的结论:

| # | 账 | 是什么 | 谁写 | 查它 |
|---|---|---|---|---|
| ① | **实仓** `holdings` + `accounts` | **真钱**,券商账户在系统里的镜像。**所有比例阈值的分母 = 这里的权益** —— 分母 = **实仓市值面**(`active_exposure()` 一处派生 · DEC-215 D-1),**在途预案不进这条账的任何分母**(只在「全成交最坏敞口」读数里露面)。每仓另带派生标签 `origin`(system / owner / mixed / unlinked · `v_holding_origin`)—— **只用于归因,不用于裁决** | `record_execution`(DEC-157 起自动记账 · **2026-09-16 起卖出侧股数为主**:`quantity_shares` 必传,`quantity_pct` 只作核对;录错冲正后同 decision 直接重报 · 口径陷阱见 `MAP-DATA.md` §3) | MCP `list_active_holdings` / `get_holdings_summary` |
| ② | **决策档案** `decisions` | 每条判断一行。**胜率分层读数走这里**,与成交无关。`decision_class` 四值(单一真相 `record_decision.DecisionClassLiteral` · 不传由代码按映射矩阵推导):`candidate_verdict`(非持仓标的裁决)/ `portfolio_action`(持仓动作)/ `execution`(成交事实回报)/ **`forecast`(猜测行 · 默认被读口排除 · §3.3)** | `record_decision` | MCP `query_decisions` / `query_winrate_strata` |
| ③ | **反事实台账** `playbook_outcomes` | **不是账户,是度量表**:「这条腿如果照卡执行,t1/t3/t5 会怎样」 | 19:10 反事实回填(唯一写方) | MCP `query_playbook_outcomes` |

**为什么必须分三条**:① 是钱,② 是判断质量,③ 是「每条没执行的建议值多少钱」。
混在一起就分不清「**判断错了**」和「**判断对了但没执行**」—— 而后者一直是这个系统最大的损失来源。
🔴 **DEC-283 加的不是第四条账**:执行官的盘中指令本身是 ② 的行(`record_decision` · 带 `playbook_ref` 与父裁决指针);**指令账** `desk_directives`(视图 `v_desk_directive_ledger`)只是挂在 ② 上的一张薄表(送达时刻 · 快核结果 ·用户回应:照做 / 否决 / 未回);③ 扩成**三段账**(`playbook_outcomes` 加 `decision_id` / `section` · 夜里清单照做 / 盘中指令照做 / 实际成交 · 写方 = 19:10 结果账回填 ③c `src/fetch/three_section_ledger.py` · 读口 `query_three_section_ledger`「战法 × 环境档」三段并排 · 逐腿旧读方一律 `section IS NULL`),是扩不是替换。日终权益 `account_equity_daily` 是 ① 的日终快照(停手线基准),不改 ① 的口径。

🔴 **原第 ③ 条「影子仓」已随 DEC-218 D5 / §4.6 退役**:`shadow_plan` / `shadow_positions` /
`shadow_virtual_orders` / `shadow_strategy_epochs` 停写停读(**冻结 90 天,contract 排期 2026-12-04**),
`shadow_nav` job 与 MCP `query_nav_eod_snapshot` 已随之退役、不再存在 —— **别再照它找组合级对照读数**。
组合级归因现由周会五把尺(D9)承担。
> ⚠️ 不要与 **`shadow_t_signals`** 混:那是做T 换代的**影子期信号表**(`shadow_t.py` 写 · `review_shadow_t.py` 读),
> 只产信息卡不产指令,与已退役的影子仓无关。

⚠️ **三个口径都不含费用与分红**(账记真 / 胜率走 decisions / 报警档读未实现浮亏),引用时必须标明用的是哪一个。

🔑 **`holdings.position_size` 已改名 `intent_pct`**(0215 expand + 双写触发器):那是**意图**列,
**永不随行情变**,读它当占比已复发三次。⚠️ **判 `origin` 一律看被指向那条 decision 自己的 `source`**,
不看 `parent_decision_id` 存不存在 —— 按「指针非空 ⇒ system」判会把一只全 `user_dialogue` 建仓的票判成 100% 系统仓。
🔴 **kill / guard / 仓位口径对来源盲**:标签一旦能影响裁决,「那是用户自己买的」就会成为不裁的理由。🔴 DEC-332(2026-11-11)起**没有例外**:全部持仓由系统管,快核档位也对来源盲(全部持仓 + 在途买入 + 本单 ≤ 档);`v_holding_origin` 只留作历史标签(DEC-287 H-2 那一条按来源分开算的口径已撤 · DEC-215 / DEC-287 档案已加横幅)。
> 📌 **仓位硬线现行**(DEC-341 起按指令的哪本账过闸 · `floors.quick_check_buy_side`):**现金线**(总敞口 ≤100% 权益 · 组合侧)· **单只上限**(`position_sizing.SINGLE_CAP` · DEC-283 D2 / K7 起 25% · DEC-341 起与该票 20 日日均成交额 2% 取小 · `sizing.single_cap` · 单只合计含已有仓与加仓 ·
> 闸门 15 本体 enforce · 在 `solo_size` 建议侧就夹 · 快核在买入侧再核)· 🔴 **DEC-283 程序底线**(只管买入侧 · 卖出永不被拦 · `quick_check` 一处):
> 三本账都拦 —— 同时持仓只数上限(按成交后不同代码数 · ceil(档位 ÷ 全部持仓实际平均仓位)· 4 ~ 10 · `sizing.holdings_count_dynamic`)· 当日 −5% 停新开与加仓 · 整手规则 · 走不掉类硬旗 · 底线要用的数读不到拒买;只拦顺势账 —— 全部持仓 + 在途买入 + 本单 ≤ 当日有效环境档上限(顺势账的预算表 · DEC-332 §5.3 · DEC-341 · 换仓豁免照旧)· 市场亏钱闸(开盘锁 · 盘中锁);本周 −12%:顺势账有效档降一档,逆向 / 事件账不新开不加仓。
> 🔴 **作用范围(DEC-303 M1 / M2 · DEC-314 A-4)**:底线管的是**新增敞口** —— 盈利仓加仓也是新增敞口:市场亏钱闸(开盘锁 · 盘中锁 · 只管顺势账)/ 当日停手线同样拦加仓;所属题材簇 / 原因词线派发确认是默认拦(先改判再买)· 板块派发确认与待分流是必答读数不拦(DEC-341 · DEC-342 A-10 · `floors.new_exposure`);换仓买腿(配对卖庭判要清的仓 · 卖单可成交 · 本单金额 ≤ 卖单金额)不受停手线与档位上限拦(单只 / 持仓数〔整仓换出按换完后数〕/ 走不掉类硬旗照拦 · 顺势账的换仓买腿照受市场亏钱闸 · `src/core/quick_check.py:779`);其中市场亏钱闸(开盘锁 · 盘中锁 · 2026-11-16 · DEC-337 R1 `env.loss_gate`)锁着时相邻两拍五个亏钱信号都是 0 个且读数无缺由机器放(开盘锁记 `ice_lock.path='two_beats'`)、再 ≥3 再锁,锁放都推卡叫醒执行官。
> 代码里组合侧还有一格同产业集中度夹取,但 cap **刻意留 `None`**
> (`SAME_INDUSTRY_CAP` · 拍一个数 = 开新怯懦闸 · 占比上卡面、裁量交庭)⇒ 别读成又一条在役的闸。
> **轨级信封已随 DEC-214 C-3 / DEC-218 D5 整删**,「持仓上限 6」随 DEC-206 整删 —— 照旧名去找会找到不存在的闸;
> **持仓只数上限是 DEC-283 K7 另立的新名程序底线**,不是把旧闸装回;只数按当前全部持仓的实际平均仓位算(ceil(档位上限 ÷ 实际平均仓位)· 按市值 · 不含正在核的这一单 · 三本账都算 · 空仓按本单单只上限 · 夹 4 ~ 10 · 快核回执印「只数上限 N(档位 X% ÷ 平均仓位 Y%)」· DEC-342 A-3 · `sizing.holdings_count_dynamic` · 现值见 `SYSTEM_NOW §2`)。
> 🔑 **在途合计 / 全成交最坏敞口 / 现金可买上限仍是读数不是闸**(DEC-215 §1.2):超现金线不撤任何一张、不产「腾仓位」议案 —— 能不能再买由快核按上面几条底线判,不按四数;**现金本身也不是快核底线**(DEC-296 · 2026-10-19):一条指令真有现金缺口 ⇒ 照推、卡上印缺口,执行官在指令里答「先卖哪只」(那是给用户的腾挪建议,不是撤买单)。

---

## 5 · 一个下注的完整生命周期

```
执行官白天判买(DEC-338 · DEC-341 · 夜里不出任何买入决定;恐慌日的宽基也是白天尾盘按逆向账五行买)
   │
   ├─ record_decision(reason_class='desk_entry')  哪本账 → 五行 → 所引读数对事实 → 谁在推 / 归属 → 写口闸 → 快核
   │      ├─ 拒 ⇒ 回执点名(缺哪一行 / 哪条读数与真值差多少 / 哪条底线)· 拒单留痕(写口闸 desk_gate_rejections ·
   │      │        快核 desk_quick_check_rejections · 并进 query_battle_plan().rejections · gates.rejections_logged)
   │      └─ 收 ⇒ decisions 一行(判断 · 五件套 · 永不改写)+ desk_directives 一行(price_trace.entry_class / cited / distance)
   ├─ desk_auto_fill(即时 + 每分钟挂单扫 · DEC-332)可成交即记成交 · 挂着的可成交那一拍重核新增敞口底线
   │      · 首封单板封死未成交 ⇒ 当日失效 · 可成交价 ≤ 止损 ⇒ 当日失效(stop_breached)· 15:00 未成交 ⇒ expired_unfilled
   └─ 成交钩子同事务落卖出侧出场结构(trade_plans side=sell + trigger_ledger):
          · 两条止损腿(stop.two_kinds · 都从次一交易日开盘起生效 · effective_from):结构止损 = 他写的那条
            (conditional_exit below · 按 stop_basis 认)· 灾难止损 disaster_stop(永远在结构止损下方至少 0.5 × ATR20 · 到价只能提前卖)
          · 复核位 = 次日预期表与他写的 realize_target(没写不挂 · 没裁机器兜底卖三分之一 · holding.realize_checkpoint)
          · 加仓带更紧的结构止损 ⇒ 改旧腿的价、不并存两条 · 必种论点行(holding_thesis)· 清仓同事务关全部卖出腿
          · 🧺 冻结成员篮子(首笔买入成交那一拍 · holding_basket · 一个持仓周期只冻一次 · 持仓的所属对象从此读它)
          · 🛡️ 浮盈保护只把结构止损往上抬(只升不降 · 不另成一条生效止损 · 不再有「跌破卖一半」的腿 · DEC-342 · stop.two_kinds)
          · 🌙 尾盘买单隔夜止损 overnight_stop(DEC-278 ⑦ · 19:05 挂次日 09:26 竞价腿 · 只活一档 · 账户卡与生效止损分栏印)

卖出侧到价(唯一还按「夜里写好的腿」响的地方):
  trigger_scan(每分钟 executable 卖出腿 · 09:27 按撮合价核一次)· 09:26 竞价档 · 14:48 尾盘腿
    ⇒ route_card ⇒ desk_arrival_pending ⇒ 执行官 90 秒内裁(卖 / 看 ≤5 分钟 / 暂不卖带读数)
    ⇒ 没裁 ⇒ 机器照腿办(止损类代卖 · 复核点兜底卖三分之一)+ P0 卡;暂不卖 5 分钟后仍在线下 ⇒ 再交一次(DEC-334 A)
    ⇒ 灾难止损不收「暂不卖 / 再看」(只能提前卖 · 窗过机器全清 · DEC-341)

持有期(持仓未了结):
  · 拿与走对着篮子(DEC-342 · holding.basket · holding.basket_weak):20:20 篮子每晚一行(五类读数与状态 · 票对篮子差)·
    盘中篮子中位与落后拍数;确认 = 篮子正常或再吸筹 ∧ 篮子强于中证1000 ∧ 票领先篮子 ∧ 有浮盈(封板与次日超预期是确认的一种)⇒
    叫醒答升不升档;转弱(篮子昨收派发确认 · 落后篮子没收回 · 连续弱于篮子 · 事件账催化被推翻)⇒ 必答走或留(不设默认走)
  · 第一把尺(18:05 scorecards_eod · trade_ruler_daily):在持每晚一行 · 了结那晚写终行 · 卖后第 5 日补一行 ⇒ 日报 · 周会 · 次日出场质量
  · 15:25 卖出侧出场单不因兑现到期收终态、名下下行保护腿不撤 —— 到期只进庭必办(C11)
  · 16:20 持有期保护腿到期日 ≤ 今天 ⇒ expiry 顺延到下一个交易日(原到期日留 held_over · 单同步顺延 · C13)
  · 08:50 补顺延(16:20 漏跑那天盘中照响)+ 每仓核一条会执行的结构止损与一条会执行的灾难止损、缺即补挂
    (信息档不算在位 · 逐票隔离 · 补不上推 P0 · receipts/WO-CFIX.md 第 3 / 9 条)· 仓了结当天两腿归档、单收口
  · 冲正一笔清仓卖单、持仓回来了 ⇒ 两条止损腿当场重挂(CFIX 第 4 条)

状态机(⚠️ 两层各自的枚举不同 · 单一真相 = src/db/trade_plans.py 的 LIVE_STATUS / TERMINAL_STATUS 与两表 CHECK):
  plan 层(trade_plans.status):  活态 armed ──→ triggered/partial(买入侧新行与 born / provisional 起始态拒收 · DEC-338)
                                  终态 executed/expired/vetoed/unchecked/expired_recourt_pending
  腿层(trigger_ledger.status):  pending_arm ──→ armed ──→ fired ──→ (disposed_at 落章)/ disarmed/expired/replaced/vetoed
  拿 plan 层的词(triggered/executed)去查 ledger 会查不到 —— 腿层的「触发」叫 fired。
  没执行 → 15:25 机械补记 not_executed → 19:10 写 playbook_outcomes 反事实行 → 卖出单未到期 ⇒ 日终复位回 armed(逐单保存点)

  🔴 DEC-211 三句(卖出侧照旧):
  · 载体唯一 —— record_decision 直挂路径只产 advisory 观察腿(闸门 15b),executable 卖出腿只经 record_trade_plan;
    可执行买入腿在台账入口拒收并指路(_arm_one · judge_leg_side:腿型 → 写方 → 文案 · C6)
  · 卖出腿写 action_on_fire='sell'(判不清方向的可执行腿拒收并指路)
  · 兑现承诺挂 holdings.realize_* 与 decisions.realize_deadline(到期没人裁 ⇒ 庭必办)
```

**两条契约级铁律**(XXXXXX「25 条卖出令无终态」事故的疫苗):
1. **同标同向唯一**(UNIQUE 约束 · 谓词按 `trade_date` 分席位)—— 同一只票同一方向不能有两套裁决;**定义(用户2026-09-07 拍板)**:同标 · 同向 · **同目标权重** = 一个预案,可挂上下两条互斥腿(两行 plan 是同一预案的两条腿,兜底卡 / 扳机按 (code, side) 合并印一行);目标权重不一致才是真冲突,由 `pending_rulings.same_side_target_conflict` 端进段 C 收口
2. **决议必达终态** —— 任何决议都必须走到 `TERMINAL_STATUS` 之一(上面状态机的终态列),不许悬空。🔴 **终态只由三类硬事实(硬红旗 / 方向 retired / 到期)或庭裁给出;「当日没成交」不是终态**(DEC-211 · 撤 DEC-187 §④)。0-LLM 存活核 `plan_survival`(15:25 段⑩ + 20:14 同批复跑)只撤三类硬事实(**卖出侧另加「持仓已清 ⇒ 收口」· DEC-278 ⑬**) **+ 下单夜庭写死的唯一证伪条件命中(DEC-235 · `trade_plans.falsifier` · `survival_falsifier:<kind>` · 庭自写判断被机器核对)**,轮出 / 资金轮出 / 论点证伪一律进庭必办 `plan_review`;`no_data` 只标不撤。🧷 **`theme_ignition` 买入庭单写口必带 falsifier(缺 / 死证伪拒收),庭次晚对它只答「命中否」不重裁不换尺**(DEC-235 · 治「同一庭两晚两把尺 · 7/8 张活不过 2 天」)。存活核之外唯一的机械动作 = `direction_phase_leg_guard`(DEC-229 ① 机制 · 归属按一票一源 DEC-306):本线线状态判线待分流 / 派发确认(DEC-312)⇒ 线内在途 executable 买腿**降 advisory**(不是终态)+ `plan_review`。🧑 **人机分歧态(DEC-236)是「人不认同庭裁」的席位**:庭段 A S1b 必答格「不接受」⇒ 减仓预案 `court_dispose(hold_as_is)` + `holding_thesis.divergence.state='open'`;open 时 `record_trade_plan(position_court)` 卖出侧写口拒收(`divergence_release ∈ {kill_hit, user_agreed}` 放行并关),不再每晚重挂同一条卖腿(XXXXXX 响 14 次零成交);`hm_divergence_open` 显形不响铃。这不是「决议必达终态」过激,是它缺的那一种终态

**T+1 硬闸**:A 股当日买入的**份额**禁卖(DEC-074 → DEC-213 §1.1 按份额核:拟卖股数 > 今日可卖股数才拒 · `record_decision._validate_t1_enforce` · `holdings.sellable_shares_today` · 算不出退整仓拦),预案/扳机/卡片层都有 cooldown gate。

### 已知的结构性问题(不是新发现,别再当新发现报)

- **`trade_plans.status='executed'` 历史近乎为 0(09-18 现查出现过的个别行也不经扳机路径)—— 定案 = `DEC-209`「预案是参考,不是命令」**。
  🔑 **这一条归因订正过四次,把四代压成一句写在这里,是为了不让第五个人再重推一遍**:
  ① 接线没做 → ② 接线在但钩子挂在没人走的写路上(`src/db/trade_plans.py` 有完整归因 · FIXPLAN H-1,
  2026-08-09 已修)→ ③ 修好之后仍是 0,因为**自 08-07 起零成交回报**(不是接线,是没有输入;
  旁证:`holdings` 最后买入日 08-07 · 近 30 日新开 1 平仓 3 ⇒ 确实没交易,不是漏记)→
  ④ **`DEC-209` 定案:`executed` 本来就不该被当成 KPI** —— 预案是参考,执行与否是用户那一侧的事。
  ⇒ **别再把 `executed=0` 当缺陷去查**;要看「系统的判断值不值钱」,读 `playbook_outcomes` 的反事实。
- **扳机响了没成交 / 指令卡没被照做,不是「转化率问题」** —— advisory 腿本就只提示不催单;
  executable 腿与执行官指令也只是**参考**:`DEC-209` 已定案「**预案 = 参考,他自己决策**」
  ⇒ 低转化不是缺陷,把它当缺陷会一路推出「多发 executable 卡」这种正对着哲学 1 的结论。
  要看的量是**机会账**(当天盘面给过什么 × 执行官做了什么 · 四条朴素基线 · DEC-338)与 `playbook_outcomes` 的**反事实**,不是转化率。
- **执行卡质量**曾出现仓位数字错 100 倍、股数非整手、缺限价 / 有效期 —— 已修;卡面参数块由渲染器从落库腿机械生成,庭只核「与裁决一致」。
  2026-10-08 起作战台首批真成交走过一遍,暴露过买入只报股数时只入账一半(DEC-278 ①)与卖出侧「卖一半」不按整手取整(DEC-282)—— 都已修;
  🔑 **卡面期望值从交易所规则 / 回测执行假设推,不从实现推**(10-11 守它的测试曾从实现推出 N 股当期望 · `AUDIT_PLAYBOOK` §3 10-11 傍晚行)。
- **预案层三不变量 2026-08-16 才上**(DEC-187 / 0140),此前三种形态都可能发生,读旧记录要知道:
  ① 法庭续期了腿、载体单却先到期(XXXXXX 一个 N 的 core 仓**半天无任何机器保护**);
  ② 否掉买回腿而卖腿继续 armed ⇒ 自平衡方案**切成裸减仓单**(08-11 当日价格区间完整覆盖卖腿触发价,
  没成交纯属执行侧暂缓 = **侥幸**);③ 终态单仍占唯一键席位 ⇒「决议必达终态」**没有任何正向激励**。
  🔑 ③ 修好之后前两条才真的闭环:终态**释放席位**,系统第一次有机械理由推动决议走向终态。
- **持仓会落在两个法庭中间 → `pending_kind = holding_bet_ineligible`**(DEC-191 §6-3 立 · v6-C 换判据)。
  排雷面只否决**新**下注,段 A 只核 kill ⇒ 一只**已在手上**、却挂着 redflag **hard 旗**(只 flag · 不含 no_data)的持仓,
  没有任何一段会主动给它终态。这条队列把它端给段 A,要**显式终态**(继续持有[逐旗回应] / 减 / 清),
  🔴 **它不是卖出信号**(hard 旗只裁新下注资格)。立项时首次真核抓到 1 行(一只 13.28% 的仓 · 档案门时代的判据)。
  🔑 **换了漏斗不等于这个缝没了** —— 判据从档案门换成红旗门之后,缝还在同一个位置(`holdings_read.py::_holding_bet_ineligible_rows`)。
- **多腿单第 2 腿的 P0(08-28)修法已落**,判据是**机器面**(不靠人记得去查):
  `close_trigger` 每次跑完自算「今日多腿单里,第 2 腿当日被核对过的比例」并印在**卡三**上,
  **无多腿单时明写「本判据无分母」而不是沉默**(靠人记得某天去查一次 = 铁律 43.2 的必漏形态)。
- **闸逐条过 L3(查判据结构不查计数)**:判据输入侧**没有一道结构性惰性**。
  🟢 **fail-open 无仪表已治(migration `0194`)**:闸门 18(红旗门)与闸门 19
  (减仓破位确认)读失败 / 数据不足仍然**放行**(设计如此,不改),但放行现在**落库留痕** ——
  `decisions.gate_waivers`(`record_decision._record_gate_waiver` 写)+ 18:20 运维日报
  【闸 fail-open】段(`ops_digest.read_gate_waivers` 读)。
  🔑 **原病的形状值得留着**:放行时只写一行 `WARNING`,而 `ops_digest` 的 errors 面只收
  ERROR/CRITICAL、`advisory_notes` 又不落 `decisions` 表 ⇒ **一道闸可以连续 100% fail-open,
  而所有读数、卡面、检查器都完全正常**。那正是「静默失败与『没有事发生』在账面上长得一模一样」。
  ⚠️ **fail-open 率现查,不在这里写死**:各闸的放行占比走 18:20 日报【闸 fail-open】段 /
  `decisions.gate_waivers`(`count(*) FILTER (WHERE gate_waivers ? '<key>') / count(*)`)—— 抄进文档的快照只会被下一个人当成现值(铁律 40.3 #1)。
- **T+1 硬闸此前只在执行卡层,尾盘链(14:48)一处都没有**(2026-08-30 造反例查出 · 已修)。
  `close_trigger.py` 里的 "T+1" 原来**只有两处卡面文案**,零判据 ⇒ 今日买入的票若挂着条件已满足的
  卖出腿,尾盘扳机会照常 `mark_fired` 并在**卡三**印「🔴【卖出激活】」。而卡三是**执行卡**
  (照做级 · 卡面原话(略))⇒ 那是**错指令不是噪声**。
  🔑 **只读代码看不出来**:两个模块都写着 "T+1",一个是判据一个是文案,**在 grep 结果里长得一模一样**。
  修法复用 `trigger_scan_job._t1_sell_blocked` 同一个函数(两处各写一份迟早只改一处)。

---

## 5.9 · 证据包跑两遍 · F0 几何不依赖它(**DEC-208 起 · 现行**)

🔴 **改了「一天怎么跑」的两处,读旧版会得出「新研究的票当晚裁不了」的错误结论。**

**① `evidence_pack_refresh`(22:00 起每 5 分钟轮询到次晨 · 窗口见 §2.1)是「重建 + 重渲」,不只重渲。**
理由:证据包服务两个消费方,而**第一个会改变第二个的输入集** ——
研判场读包 → 产出新 `key_stocks` → 裁决庭要看这些新票,而包的宇宙第三源正是 `key_stocks`。
⇒ **这个 job 本来就该跑两遍**(20:08 给研判场 / 研判场终态后给庭)。
🔴 **它的判据是研判场终稿首行 `MR_STATUS: DONE`** —— 首夜(2026-09-06)实测它整夜每 5 分钟跑、
每次 1~3ms 退出,因为 **pm2 进程内是旧版本的 `night_chain_jobs`,只认已退役的 `-summary.md`**;
庭因此整夜标 `F0_STALE_GEOMETRY`。**改 job 代码必须当场 `pm2 restart china-invest-scheduler`** ——
「代码已合并」与「进程在跑那份代码」是两件事(铁律 43「能跑 ≠ 在起作用」)。

**② F0 的几何三价(entry/stop/target)不再依赖证据包。**
`build_shortlist` 里 `ma5`/`atr20`/`ret5p` 一直直接读 `daily_quotes`,唯独 `close`
(→`entry_ref`→RR→仓位)绕道 `pack.seg1_price` ⇒ 研判场当晚新深研的票在 20:08 建包时
**还不存在** ⇒ 无包 ⇒ `entry_ref=None` ⇒ `rr=None` ⇒ **庭看到一行没有任何数字的票,裁不了**。

**实证(2026-08-30 · 反例 0 个)**:主线 `key_stocks` 66 只 →
有包 54 只**全部**有 `entry_ref`,**无包 12 只全部无**;缺包率 08-27 **24%** / 08-28 12% / 08-30 18%
⇒ **每晚 12~24% 的最新研究结论在这里蒸发**。2026-08-31 点名的 301035 润丰 / 600547 山东黄金
正是这样消失的(四价齐 · 无 hard 旗 · `leader` 研究背书)。

⇒ 现 `close` 与 ATR **同一次取数**(复用 `_SQL_ATR_BARS` 首行 · 零新查询),
回落留痕 `px_basis`(pack/quotes/none),卡面标 `📄缺`。
🔴 **`📄缺` 不构成落选理由** —— 它是我们自己的时序,不是那只票的属性。

🔴 **为什么不是调排班**:包 → 研判场 → `key_stocks` → 包 是**循环依赖**,不是顺序错;
纯时间重排只换断点位置(包挪后 `night_readiness` 直接 blocked;研判场挪前读不到当日红旗雷达),
且现排班本就按 **DEC-180** 排对。**病在耦合,不在时间。**
顺序:**①解耦(fail-safe)必须先于 ②补跑(happy path)** —— 先②不先①,环还在。

**③ 研判场每条研究链必答「方向内最强 1~2 只」(主攻线挂的与 watch 都算 · 主攻 = 缝合主线、研究链是纵深 · DEC-289 P2),写进 `key_stocks[].campaign_role='hot_money_vehicle'`**
(DEC-208 立字段 · DEC-218 D6 定现行口径:对象 = 方向内最强,答「本链无最强票 + 原因」也是答;**画像与载体指认,不是买入资格**)。
立它的理由:`link_role` 五值全是产业链位置语言 ⇒ 从没人被要求回答「这条链的钱在谁身上表达」。
实测研究面 66 只里 <200 亿仅 **17.6%**,而全市场占 **82%**(各链市值中位 230~2559 亿)——
**透镜的成像范围**,不是研究不努力。事实面由 `t1_gene_daily` 机器摆(流通盘/实测封板成本/
最高连板/涨停次数/龙虎次数/上方压力),**只摆事实不打分**;谁是载体是判断,归研判场。
证据包 F0 表「**资金角色·基因·资金z20d/全史**」格端上桌(`evidence_pack_render._campaign_gene_txt`)。

📍 防复发:`ops_digest.read_mainline_geometry_gap`(18:20 日报 · 两层判据)·
`HANDOFF_SEMANTICS` 三行 · `test_dec208_pack_decoupling`(5 例含反向)。

---

## 6 · 兑现窗口与兑现依据(**现行 · DEC-203 骨架 · DEC-214 收窄到 T≤10 · DEC-218 D5/D7 去轨去线**)

**每一笔买入必须回答「谁来推、什么时候推」**,缺任一**拒收**(闸门 15):

| 字段 | 是什么 |
|---|---|
| **`realize_window_td`** | 兑现窗口(交易日 · 从买入日起算)· **默认 `≤ BET_WINDOW_MAX_TD`**(现值 10 · 打法定义 · B 类默认先验 · 超窗默认拒收,推翻走 `override_of=['bet_window']` + `override_basis` · DEC-214 C-1 → DEC-289 P6);拿不出推翻依据的 >窗口论点走方向图 + 点火触发器,**不许把 T 报小** |
| **`realize_basis`** | 兑现依据**四选一**:业绩 / 预告窗 · 产业链传导 · **主力建仓完成** · 题材点火。`capital_accumulation` 的证据 = **筹码脚印**(获利盘 / 筹码宽度 / 股东户数下降 / 缩量箱体),**不含净流入**(DEC-212 §1.3) |

> **病根**:`RR = (目标−入场)/(入场−止损)` **里没有时间**。同一个 RR 4.44,
> 60 天兑现年化 **+57%**、500 天只有 **+6.8%**,而 RR 一动不动。
> ⇒ 这就是为什么下注侧要有一条**时间**的闸(默认先验 · 可带证据推翻),而不是一条更严的 RR 线。
> **答不出窗口与依据就如实标 `observe`,不许凑。**

🔴 **三轨(`core` / `swing` / `t1`)已随 DEC-218 D5 彻底退净** —— 不只是「降为显示标签」:
轨级信封、t1 止损档、T+3 处置、t1 阶梯与熔断、`TRACK_LEDGER_QUICKREF`、卡面与 spec 里的「轨」字**一次退干净**;
`holdings.holding_horizon` / `decisions.holding_horizon` **冻结为历史列**(新行写 NULL · CHECK 放开 NULL),
**卡面只显 `T=<n>`**。`winrate_strata` 的历史三轨分层照存(历史键),新样本只落窗口桶。
⇒ 读到任何「core 轨 / swing 轨 / t1 轨 / 轨级 XX」的旧文,那是 DEC-203 之前的口径,**照它做会用持有周期当退出判据**。

🔴 **RR 的窗口线也一起退了**(DEC-218 D7):`rr_min_for_window(T)` / `_RR_ANCHORS` / `line_override_reason` /
`rr_gate` 全部删除,「锚点 T=1→1.3 / 5→1.5 / 10→2.0」不再是任何东西的线。
**缺研究目标价不再是落选理由**;`rr_geometry` 红旗降为 informational。

**退出纪律跟兑现依据走,不跟持有周期走**:

| 到期(T ≤ 窗口)未兑现 | 必办终态(四类 basis 一律 · DEC-214 C-4) |
|---|---|
| `theme_ignition` | **点火逻辑本身失效 ⇒ 处置** |
| 其余三类 | **兑现失败** ⇒ 离场,或以新判断续期:带新确认(一致看多仍在 · 引读数)**不记**兑现失败,无新确认的「慢了」**记一次失败**(DEC-289 P5 · `renew_confirmed`) |

- 🔴 **必办终态 ≠ 强制卖** —— 卖不卖由庭裁,但**不许无终态挂着**:15:25 到期未裁 ⇒
  `expired_recourt_pending` + 次日兜底卡点名。重审时「浮亏 X%」不是理由。
- 🔴 **「绝不因没翻倍砍仓」在研究层,「到期必办终态」在下注层** —— 方向图论点不因短期没涨退役;
  下注层(T≤窗口)到期必办终态。**两层各守一句**(用户2026-09-03 拍板项 2:两句并列)。
- **改 `realize_basis` = 记一次原 basis 失败 + 走新 basis 的入场门槛重审**(防「短线套牢改口叫长线」)。
- **集中度改按 basis 看**(未拍新 cap · 占比上卡面、裁量交庭,同 `SAME_INDUSTRY_CAP` 先例)。
- **`realize_target` 是单键**(`decisions.target_prices.realize_target`)—— 复核点(旧叫法「兑现腿」· 到位先交执行官 · 没裁机器兜底卖三分之一 · `holding.realize_checkpoint`)/ 度量 / 卡面只读它;
  **目标到达当晚禁上修**,上修 = 显式 supersede + 记一次兑现失败(实证:一只票目标 120→165 一路上修,
  峰 138 到过没卖,峰→卖回吐 18%)。

⭐ **埋伏论点的入口 = 研究层,不是下注表**(DEC-214 C-1 · DEC-218 D0 复述):
**埋伏论点只进方向图 + 点火触发器(advisory 观察腿),不进下注表**;触发才进段 B 按 T≤窗口下注。
`small-cap-tenbagger` 是**研究层入口**,它的发现链终点接研究层承接,不产买入。
🔴 **「三年十倍」与「T≤10」不矛盾**:前者是方向图里那条论点的赔率,后者是这一注的兑现承诺 ——
**同一只票可以两边都在**(方向图挂着触发器 + 点火后按 T≤10 下一注),把它读成「系统只做短线」是误读。

---

## 7 · 反怯懦四条(为什么系统会主动催你)

「载体不静默 · 判断不硬凑」(哲学 7 · DEC-218 ⑨)不是口号,它落成四条可检查的规则(精神层全文 → `SYSTEM_SOUL.md` 哲学第 7 条):

1. **强势不回避** —— 拉升早段的强势不是回避理由;拥挤读数(炸板 / 游资出口 / 融资 / 户数 / 人气)**只进仓位与止损、不定段**(DEC-253);**派发段禁新买**,判据 = 这条线自己的状态(DEC-312 · 段位必答但不是买入闸 · DEC-287 E-1)
2. **回调有预案** —— forward 甜点必须落成触发价,触发即推,不重新犹豫
3. **持仓凭证据离场** —— reduce 必须引用「结构破坏 / 逻辑证伪 / 估值过热 / **目标兑现·窗口到期**(`target_reached` · DEC-213 §N · 对它**不施反证与资金腿**)」四类之一并附数据。**「浮亏 X%」不是理由;「浮盈到目标位」是理由**(「赚够了走」第一次成为合法的离场语言 · 治某股 135→110 回吐 18%)
4. **建议侧无偏**(DEC-181 · DEC-206 扩解)—— 目标权重是对最优的无偏估计:不许因「用户可能不照做」打折,也不许因「今天没位置」打折;机械形态 = `solo_size` / `size` 两列并排(§3.2)

四条之外还有一道**反向证据门**(DEC-134 · §3.2):达标却标 observe / 降级,必附 disconfirming evidence。

配套的禁止项(v7.1 五类违规,触碰即打回):不许按数量截断推送、不许「低胜率区间不推」、不许中间过程不落盘。

---

## 7.5 · 🧭 一票一源 · 票归哪条线(DEC-306 · 2026-10-26)

- **线 = 题材(DEC-307 · 2026-10-26 夜)**:主线页一行 = 一个题材当天的样子(键 `reason:<题材词>` · 号跨日不变 · 家数 / 龙头 / 第几天 / 峰值 / 昨停溢价 / 相位按归属票);概念板块只作别名与包装;跨日读旧页先换成题材(`market_theme.as_theme_rows`)。
- **一份归属,全系统读**:`home_line.load_homes`(数据日的线 = 主线页 ∪ 强概念 · 截至数据日 15:00 的说法 · 数据日之前的主驱动)⇒ 主线页龙头(只认归属票)· 预裁「所属线」· 写口拒派发 / 待分流新买 · 夜闸降腿 · 次日快核线状态底线(DEC-312) · 同线上限线键第 1 条 · 分钟盯盘 / 线脉搏 / 涨停快照 · 执行官线内额度。
- **谁定**:机器按落库说法认(模型裁定 > 涨停原因 > 板块异动快讯(自家快讯 / 公告只作旁证 · 单独不定线 · DEC-310) · 最新一场的说法定线 · 只有涨停原因与「个股行情」裁定挡住更旧的说法)→ 主驱动 → 无线;拿不准的标待裁 ⇒ **研判场市场主线席第 7 格裁**(00:10 起 · 先裁龙头)⇒ 研判场收工后预裁重跑、证据包重建 ⇒ 庭读到的是裁过的;执行官盘中可当场裁(当天的线脉搏 / 线内额度读它 · 当晚研判场复核)。
- **谁禁止决定什么**:研判场只裁「票归哪条线 / 个股行情」,不裁买卖、不立方向、不改派发判据(派发看线状态 · DEC-312);白天硬闸读昨夜那份,日内不改;盘中只多今天的新说法、当日只升不跳。

## 8 · 这一层的常见误读

| 误读 | 真相 |
|---|---|
| 「盘中 LLM 会盯盘」 | **会,而且是执行官 = 交易员**(DEC-279 起作战台上午场 / 下午场常驻 · DEC-338 起底线之内全权 · DEC-341 起带着打法表开三本账、固定时点主动出手 · §3.6):买入当场先答哪本账、谁在推,再五行必答、机器核事实,不买写放过;每条指令先过本地快核,底线盘中谁都改不了,止损只升不降;哨兵与扳机是纯规则本地 job(不产生新判断 ⇒ 不受红线 8 约束);🔴 DEC-332 起执行官的指令可成交即由机器记成交;常驻会话挂了 ⇒ 没有买入(有意的 · 设计稿 §14.9);卖出腿(含止损)无裁定 = 机器照腿办(止损类代卖 · 复核点兜底卖三分之一)+ P0 卡说清结果(DEC-334 A · DEC-341)|
| 「旧文里的『两槽棘轮』『pm 14:00 窄口 ≤2 张』『am 零买入』『全链唯一裁决庭』还生效」 | **已随 DEC-283(2026-10-11)整组取代**(K3 / K10 · DEC-199 / DEC-244 D5 / DEC-279 ③ / DEC-218 ⑧ 加被动横幅);保留的只有「止损盘中只升不降」与「夜里已答 `distribute` 盘中不降回」两半(§3 读旧版易错 ⑤) |
| 「旧文里的『首选 2 + 备选 4』『清单外买腿降 advisory』『6 位拍板码』『到价 90 秒 · 等』『unknown 不下注』『理由 3~5 条 · 证伪 ≥50 字』还生效」 | **已随 DEC-287(2026-10-14 部署)整组取代** —— 每条现在的替代物见 `MAP-CARRIER` §3「2026-10-14 · DEC-287」块;本文件 §3.2 / §3.6 / §3.7 是现行版 |
| 「环境档就是情绪五相」 | **不是**:五相照旧只是显示标签(DEC-342 起只作背景 · 打法表按市场卡三行读数判);环境档是**顺势账的预算表**(顺势账的买入:全部持仓 + 在途买入 + 本单 ≤ 档 · DEC-332 · DEC-341 · 11 个收盘信号 · 五亏钱 / 六赚钱 · 风险上限不是预测 · 逆向 / 事件账不受它约束 · §3.5) |
| 「环境档是全部持仓的仓位总上限 · 空仓档什么都不能买」 | **DEC-341 起只管顺势账**(`env.gear_system_new_only`):逆向账与事件账只受程序底线,大跌之后顺势账被压到最低的同时逆向账是开着的 |
| 「哨兵可以否掉昨晚的买入」 | **夜里没有买单可否**(DEC-338);哨兵把每条隔夜事实落到对象(四选一 + 三格)并修打法表,四类客观事件白名单只对持仓剧本挂的腿;不改档、不重裁 |
| 「夜里还有作战清单 / 梯队 / 冒头预案 / 线级授权 / 买区栏杆 / 恐慌腿」 | **DEC-338 整体退役 · 恐慌腿随 DEC-341 退场**:夜里只备底图(打法表与路径预案 · 簇的认定 · 对象卡 · 线卡 / 票卡判断栏〔复核点〕· 每仓次日预期表三支 + 两种止损 · 环境档 · 硬事实 · 三本账候选池);作战计划写口传了这些入参整单拒收;恐慌日的宽基由执行官当天尾盘买;墓碑 → `MAP-CARRIER` §3 |
| 「派发禁新买 · 待分流不新买 · 红旗 hard 一律不得下注」 | **DEC-341 起闸分四档**(`gates.buy_hard_three`):硬拦只有程序底线与走不掉类硬旗两类;题材簇 / 原因词线派发确认是默认拦、先改判再买;待分流 · 板块派发确认(DEC-342)· 质押 · 商誉 · 硬旗缺数据是必答读数;自答 `distribute` 的票照旧不新买(§3.2) |
| 「顺势账的目标是在封板之前买到当天会封板的票 · 第一把尺是当天封没封 · 没封板次日冲高走」 | **已退役(DEC-342)**:顺势账赚主线的钱(主线走强、票还买得到时买线里最强最有弹性的票 · 拿到它或它的线转弱为止 · `book.trend_mainline`);第一把尺 = 每笔从买到卖按实际成交价的收益并排冻结篮子与中证1000(18:05 `trade_ruler_daily`);当天封没封只是读数;拿与走对着篮子,转弱必答走或留、不设默认走(`holding.basket_weak`) |
| 「只数上限 = 档位 ÷ 单只上限 ⇒ 现在恒为 4 只」 | **已退役(DEC-342)· 现按实际平均仓位算**:ceil(档位上限 ÷ 当前全部持仓的实际平均仓位)夹 4 ~ 10 —— 四只三分之一的试错仓不再一上午锁死一天(`sizing.holdings_count_dynamic`) |
| 「复核点(原论点死线)到了就弃」 | **到了必答重判**,可以继续做、可以放弃(`night.review_point` · 11-26 流感线 10:25 只封 1 家、坏条件与 301211 的条件同时到,执行官据此弃、该票收盘 +7.02% 是这条的来历) |
| 「每个线事件都要逐条答」 | **必答只留五种**(§1 · `desk.pass_must_record`):其余对象的成形 / 扩散 / 分歧 / 退、龙头首封 / 回封汇成定时一页(必读);可不答的有没有被看见由机会账 `unseen` 一栏体现 |
| 「`trigger_scan` 会核所有条件」 | 它核**价格线 + 读数腿 + 买腿开盘门**(`open_price` = 当日开盘价 · 开盘不满足 ⇒ `open_hold@开盘价`,当日不触发不消耗、次日再核 · 卖腿不拦 · DEC-273 Q3)(⑧-4 · 读数腿的条件语言读 `intraday_readings_5min` 最新行)。其余维度仍在扳机的 `mechanical_checks` 里,不在巡逻里;**读数腿缺行 ⇒ 该条 `unchecked`**,不臆断也不否决 |
| 「信心分低就不该推」 | 信心已降级为输入;卡面禁显原始 confidence;「因不确定就不报」是明确禁止的(v7.1 违规 #4) |
| 「LLM 定时任务(Claude Code 本地任务)的 cron 写的是北京时间」 | 是**本地墙钟**:UTC+11 期间(10 月初 ~ 次年 4 月初)差 3h,回 UTC+10 后差 2h —— 七条全按 UTC+11 写,4 月切换日要全部 −1h(§2) |
| 「`executed=0` 说明系统坏了」 | **`DEC-209` 已定案:`executed` 本来就不该被当成 KPI** —— 预案是参考,执行与否是用户那一侧的事。别再把它当缺陷去查;要看(略)读 `playbook_outcomes` 的反事实(§5) |
| 🔴 「夜链主干死在半路有 03:30 重试槽接」 | **没有了**(DEC-318 · 2026-10-30)—— 重试槽 25 次真接手 0 次后退役;死在半路 = 人工 `Run now` 读 ckpt 续跑(§2 D1 骨架 #2) |
| 🔴 「候选池 `candidate_pool` 就是下注面」 | 池自 D6 起**不是下注面**;下注面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗(§3.1 · DEC-227 · DEC-257) ∪ 强概念 · 大涨不封板(DEC-300)。池现只喂异动卡与 `list_early_candidates` |
| 🔴 「RR 不达线所以不能买」 | **RR 已不是任何闸也不是排序键**(D7)。缺目标价也不是落选理由 |
| 🔴 「猜测行是第二条下注通道」 | 它从来不进任何闸与扳机;DEC-338 起随庭不裁买单一起退(§3.3),「当天盘面给过什么」由机会账回答 |
| 🔴 「非交易日庭标 `DEP_MISSING` = 出故障了」 | 那是**设计**:交易日限的 0-LLM 前置件非交易日不产。两页机械产物(点火簇线索 / kill 预核)走**开庭夜闸**(次一日历日是交易日 · DEC-239 D11 · 周日照产、周五夜 / 假日夜不产),不在缺件之列 |
| 🔴 「点火榜是 0 只 = 今天全市场没有点火」 | 先看**榜头印的数据日**。取 ≤ 庭日的最近交易日是 2026-09-07 才修的;在那之前非交易日庭一律读 0,**那是查询口径不是市场读数** |

---

**维护义务**:裁决庭的段结构 / 裁决权边界 / 预案状态机 / 三条账的职责发生变化时,更新本文件。
**不要往这里加数字** —— 数字进 `docs/generated/`(机器生成)或 MCP 查询。

## 恐慌日的宽基(DEC-323 立 · DEC-341 改成白天尾盘买)

🪦 夜里那一支(恐慌格那晚庭写恐慌腿进 `record_battle_plan(panic_legs=…)` · 次日 09:25:40 `panic_leg_due` 叫醒执行官用 `playbook_clause` 挂它下指令)随 DEC-341 退场:`panic_legs` 入参停收、`playbook_clause` 买入一律拒、夜里场次的买入类裁决一律拒。现行 = §3.7 末段「恐慌日的宽基」:14:40 恐慌格成立 ⇒ 执行官尾盘先买一半(逆向账五行)· 次日 09:25:40 `panic_topup` 补另一半或不补;墓碑 → `MAP-CARRIER` §3;规则正文 → `docs/generated/RULES.md` 的 `etf.beta_rebound` · `book.contra`。
