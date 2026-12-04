# 地图② · 数据链 —— 数据从哪来,怎么走到判断里

> **这份文件回答**:一份数据从采集到影响决策要经过什么 / **判断「这张表有没有人用」的正确方法** / 口径陷阱 / 已知边界。
> **不回答**:每张表几行、谁写谁读的**清单**、**一共几张表**(→ 机器生成的 [generated/TABLES.md](generated/TABLES.md) 全量)/ 一天的时刻轴(→ [MAP-DECISION.md](MAP-DECISION.md))。
>
> 🔴 **本文件不写行数、不写表清单**。清单在机器附录里,跑一次 `uv run python scripts/gen_system_map.py` 就是最新的。
>
> 🧭 **手里拿着「问题」而不是「载体」时,先开 [MAP-INSTRUMENTS.md](MAP-INSTRUMENTS.md)**(问题 → 正确仪器 路由表 · DEC-191)
> —— 三份地图都按**载体**切,得先猜「这属于哪一份」才能开始找,**猜错就重造一个更差的版本**(机器⑥)。
>
> 🗄️ **按日期记的接线流水**(2026-08-12 ~ 09-11 · DEC-178 ~ DEC-227 各批「当时怎么接上的 / 当时的真数」)与已退役段落
> → [archive/MAP-DATA-retired-sections-2026-09-18.md](archive/MAP-DATA-retired-sections-2026-09-18.md)(逐字 · 只存档不维护 · 首页有「原节 → 现状去哪了」对照表)。

---

## 1 · 从数据到判断,只有四条路径

这是本文件最重要的一节。**「三层消费方」这个说法不够用** —— 真实路径是四条,而且日常主通道不是 MCP:

```
                                 ┌─────────────────────────────────────┐
  采集 job ──→ PG 表 ──┬────────→│ ① 证据包(20:08 机械渲染 markdown) │──→ 夜链(研判场 → 庭)
  (数量走 JOBS.md)     │         └─────────────────────────────────────┘   ★ 日常主通道
                       │         ┌─────────────────────────────────────┐
                       ├────────→│ ② MCP 工具(LLM 主动调)            │──→ ad-hoc 深究 / 部分日常
                       │         └─────────────────────────────────────┘
                       │         ┌─────────────────────────────────────┐
                       ├────────→│ ③ 本地 job 直读(规则层 · 0 LLM)   │──→ 扳机/哨兵/precompute
                       │         └─────────────────────────────────────┘
                       │         ┌─────────────────────────────────────┐
                       └────────→│ ④ 飞书卡(机械渲染)                │──→ 人
                                 └─────────────────────────────────────┘
```

**路径① 证据包是日常主通道,不是 MCP。** 20:08 建包(`evidence_pack_build`)读的表**不在这里写死** ——
现查 = [`generated/TABLES.md`](generated/TABLES.md) 里带 `📦` 的行(`grep -c '| 📦 |'`)。
⚠️ **这一行自己漂过三次,三次都是低报**(`pending_work #460` · 2026-09-08):
2026-08-18 逐句审计发现原写「约 48 张」而当时真值 **56**;那次订正**又写死了一个新数字**,
2026-09-08 现查真值已是 **66**。⇒ 三个数(48 / 56 / 66)**都是历史,不是现值**,
留在这里只为说明一件事:**一个带「约」字的数字照样会漂,而「订正成新数字」只是把下一次漂推迟**
(铁律 40.3 #1:能引用就不要复制)。**要现值请跑上一行那条 `grep -c`。** 渲染成
`var/evidence_pack/evidence_pack-<日期>.md` + 逐票深页 `tape/`,这是 `daily_council` **唯一的读包通道**。

🔴 **包一晚跑两遍**(DEC-208 · DEC-218 D1):20:08 建包给研判场;研判场终稿首行 `MR_STATUS: DONE` 之后,
`evidence_pack_refresh`(22:00 起每 5 分钟轮询到次日 17:55 = 庭日翻日前 · 2026-10-14 由 06:55 延窗 · 现查 `src/fetch/night_chain_jobs.py` 头注)**重建 + 重渲**给庭 —— 因为**研判场会改变庭的输入集**
(它产的新 `key_stocks` 正是包宇宙的第三源)。庭首行标 `F0_STALE_GEOMETRY` = 第二遍没跑成,
**照常开庭**,目标价源以研判场当晚结论为准。

🔴 **D10「资料准备了就必须送到桌上」**(DEC-218):输入覆盖表 / 方向信号页 / 方向内点火榜与点火共振这几件机械产物,
逐项的数据源与「为什么落这里」见 §1.5.1。

为什么慢变量走证据包而不是给 LLM 一个 MCP 工具 —— `src/fetch/evidence_pack.py` 的代码注释写得很清楚:

> 慢变量应当由**机械层预计算好摆上桌**,而不是让 LLM 每天多调一次工具去搬 ——
> 那既拉长规则文本又多一道每次都要调的工具,还必然有人忘记调。MCP 保留给 **ad-hoc 深究**,不是日常通道。

**样板案例 —— `intraday_bars_daily`(全系统行数最多的表 · 行数现查 `TABLES.md`)**,把四条路径走了一遍:

| 环节 | 谁 |
|---|---|
| 写 | `intraday_bars_archive`(16:25 当日增量 · iFinD `ths_ds` 单源 · DEC-230)+ `intraday_bars_gapfill`(16:40 观察面补齐,新票进池次日自动补) |
| **日常读(路径①)** | `evidence_pack.py` 的 **Q1b 日内节律段** → 20:08 渲染进证据包 → 夜链研判场与庭 |
| 用来算什么 | `low_time_median`(日内低点常出现在几点)/ `low_before_high_pct`(先低后高的比例)—— 该票的**慢变量节律**,几十个交易日才变一点 |
| ad-hoc 读(路径②) | MCP `query_intraday_path` —— 人问的时候用 |
| 数据边界 | 只有 **1 年**深度(iFinD `ths_ds` 单次回溯恰好 1 年);tushare `stk_mins` 未开通(试用档 1 次/小时 · §5) |
| ⚠️ 已证伪 | `low_before_high_pct` 实测 244 只 = **50.1% ± 5.6pp**,噪声下限 6.5pp ⇒ **零区分度,已撤出卡面**。别再把它当信号重新接一次 |

**读矩阵的正确姿势**:`generated/TABLES.md` 里这张表的 `L1` / `L2` 是 `—`、`L3` 只有打包 skill 里零星提及,`📦` 有标记。
只看 L1/L2/L3 会得出「几乎没人用」的错误结论 —— **📦 才是它的主通道**。

---

## 1.5 · 现役接线:每类数据落在哪、为什么落这里

> **读法**:下面五张表只列**现在还在走**的接线;价值在「**为什么落这里**」那一列(那是判断,机器附录答不了)。
> **谁在读它 = 现查** [`generated/TABLES.md`](generated/TABLES.md)(每晚 18:05 重生成);两者不一致**以机器附录为准**,并回来改这里 ——
> 本节与 §2「真无读方」是镜像对(铁律 40.2),改一处必改另一处。
> 表内时刻只在「时刻本身就是理由」时写,其余时刻 → [`generated/JOBS.md`](generated/JOBS.md)。
> 接线**当时的来龙去脉与真数** → 顶部档案(按原标题里的日期 / DEC 号 grep);通用教训已提到 §1.8。

### 1.5.1 · 证据包(路径① · 研判场与庭的夜链读物)

| 数据 | 落哪 | 为什么落这里 |
|---|---|---|
| **点火前安静期吸筹脚印**(2026-10-27 夜用户拍板 · `src/db/pre_ignition_footprint.py` · 现算 · 不落表)| 预裁行机械依据第二行「距点火 Ntd(点火前吸筹脚印 …)」+ `update_log.dec243_prerank.readings.pre_ign_fp` · 证据包「机械预裁榜」距点火格「前脚印」+ 图例 · 深页 ■历史 行末 · **执行官快审包 `clock.pre_ignition_footprint`** | 本轮首次点火日前 20 个交易日里某天「票自己安静(前 20 日无涨停 / 无半板幅大涨)∧ 横盘或缩量回踩 ∧ 户数降 ∧ 调研升(公告日)」· **只印读数 · 不进排序 · 不是闸** · 执行官读法:第一次拉起来的票有脚印可优先、没脚印要多一条本票资金意图读数 · 🔴 不是博弈表「建仓签名」(生产判据按有 / 无分组无差别 · 研究 V4)· 研究与历史基率 `docs/audits/evidence/2026-10-27-accumulate-preignition/` · 重跑 `scripts/research/pre_ignition_footprint_baserate.py` |
| **票级博弈状态** `stock_game_state_daily`(DEC-261 · 0280 + 0281 · 19:57 · 十列组:有效流通 / 真强手成本带 ‖ 筹码均价带(0327 · 2026-10-30 拆开)/ 20 日身份 / 被动盘 / 弱手接盘度 / 量化参与度 / 上方下方筹码密度 / 回踩支撑方 + 融资强平带 / 供给日历 / 派发建仓签名 · 全是读数)| F0「博弈」格(换手ᶠ · 强手±% · 筹码均价±% · X买/Y卖 · 弱手分 · 压5 · 签 派✔✘? 建✔✘?)+ 深页「博弈」一行 + 回踩窗页两格 + MCP `query_game_state`(concise 12 键 / detailed 全列)+ 分层两维(`eff_turnover_bucket` / `buyer_20d`)· 文案单一出处 `game_state_lines.py` | 比散户深一层的「真筹码 / 真成本 / 真买方」—— 段位依据优先引日级身份列,五主体 `chip_persona` 降为背景(F2);`eff_float_basis` 必须随数一起读(234/339 退 iFinD 自由流通) |
| **市场级资金主导方** `market_game_state_daily`(DEC-261 · 19:54 · 七格 ⇒ 当日标签〔只作读数〕· 量能轴持续度 `label_basis.volume_axis` 只作读数 · 🔴 **市场级仓位系数 DEC-283 R8 起退役**:恒 1.0 的读口与系数形参 DEC-342 死件确认删)| 证据包首屏「资金主导方」行 + 两份盘中就绪包首屏同款行 + MCP `query_market_game_state` + `regime_context` 国家队格 + `night_readiness` game_state 项 | 当日标签与量能轴**都不改仓位**、不定段不当闸(DEC-253 P1 · DEC-283 R8:DEC-270 ② 的量能系数与环境档管的是同一件事 = 双计 ⇒ 撤系数,环境只由环境档管一次);国家队格从「背离代理」换成「真申赎」(七只旗舰 ETF) |
| **市场全景读数** `intraday_analysis(task_id='market_panorama_daily')`(DEC-270 ⑤ · 20:01 · 六轴〔量能 / 趋势广度 / 赚钱效应 / 资金 / 风格 / 估值〕+ 龙头接力快读数 + 「广度 / 趋势健康」+ 状态档 × 四类打法表现 全史 / 近 120 日 · 2024-01 起回填)| 证据包包头「市场全景页」+ 三份就绪包首屏一行 + 庭前预裁留席行(快读数 · DEC-270 ④)+ 庭 / 研判场 / 周会 spec 各一行 + MCP `query_intraday` | **六轴与打法表现全部是背景不是开关**:16 个读数对后 20 日方向无一稳定(最高 abs t 1.75);打法表现与读数的关系 2025 年起多处反向 ⇒ 条件表并印近期列,两组相反以近期为准(证据 `docs/audits/evidence/2026-10-04-intraday-style/`)· 🎚 **其中一部分读数组成环境档信号**(五亏钱 · 六赚钱 · DEC-283 R1 · DEC-312 · 同一 job 尾部写 `env_gear_daily` · 下一行)—— 环境档用它们定**顺势账的预算表**(顺势账的买入:全部持仓 + 在途买入 + 本单 ≤ 档 · DEC-332 · DEC-341 起逆向账 / 事件账不受它约束 · `env.gear_system_new_only` · 亏钱效应扩散时少暴露),不是拿它们预测后市,两句不矛盾 |
| 🎚 **环境档机器锚** `env_gear_daily`(DEC-283 R1 · 0292 · 写方 `market_panorama` 20:01 尾部 · 判据单一真相 `src/analytics/env_gear.py::evaluate` · 一日一行 `as_of_date` → `for_trade_date` = 下一交易日 · 列:五亏钱 / 六赚钱命中(DEC-312 · 昨龙头并入高位亏钱 · 最高板 ≥7 换 ≥4 板家数 ≥4)· 近 5 日均 `loss5` / `win5` · `machine_gear` / `machine_cap_pct` · `quick_gate_close` 收盘亏钱信号 ≥3(次日开盘锁 · 市场亏钱闸) · `readings`)| 证据包「🎚 环境档锚页」(`battle_plan_lines.env_gear_page_lines`)· 三份就绪包首屏 · 庭 `record_battle_plan`(夜里定档只能在锚上调一档)· 快核开盘锁(`desk_floors.load_context` 读 `quick_gate_close` · 市场亏钱闸)· `query_battle_plan` | **风险上限,不是预测**,也**不是情绪五相**(判据与五相无关 · DEC-212 §1.5 五相那半句照旧);写死值来源 = 全市场 2024-01 ~ 2026-10 共 668 日分布(复现 `scripts/env_gear_replay.py` import 同一模块);🎚 DEC-341 起亏钱信号门槛按滚动口径逐日取(含慢档 5 日均的暖窗 · `market_panorama._loss_thresholds_by_day` → `rolling_thresholds.loss_threshold_entry` 收盘那一桶 · 出处落 `readings['亏钱闸门槛']`)· 读不到 ⇒ 与原写死值逐位相同并印「写死值(读不到)」(`meta.rolling_thresholds`);🔴 昨停溢价按 `market_panorama` **绝对收盘口径**标定,不是 DEC-272 ②「簇 − 全市场」口径 —— 两个同名量不许互比;写失败不拖垮全景页,job 结果带 `error`(软失败可见) |
| 🗂 **庭对候选的旧裁定**(`ISSUE-0824D` · 2026-10-12 · 读 `decisions`〔`daily_council` 的 candidate_verdict / portfolio_action 证伪段 `falsification` / `observe_resolver` / `unknown_resolver` / `verdict_falsifier` + 20:14 机械判定〕∪ `trade_plans.court_ruling` ∪ `trigger_ledger.court_ruling` · 窗 = 近 20 交易日〔按 `trade_calendar` · 今夜不算〕)| 证据包「近 20 交易日庭对候选的旧裁定」页(`evidence_pack_render._render_court_history` · 紧跟「昨庭 observe / reject 复核」页)· 庭 spec 段 B 读法一句 | 治「同票隔周再上桌重新推导 / 漏看旧反证」;🔴 **不读 `disposed_action`**(DEC-173 起是纯机械章)· 机械收口章(被换单取代 / 腿级联动 / `dec283_cutover`)不印;读失败 / 日历缺拉红不冒充「无旧裁定」· 交接边 `HANDOFF_SEMANTICS` §3.40 · wiring 两线 |
| **个股热搜概念热度** `hot_keywords_daily`(AKShare `stock_hot_keyword_em` · 19:52 · 宇宙 ≤120 只)| 弱手接盘度第 ④ 件 · MCP `query_hot_keywords`(PG 读口) | 它是**个股 → 概念热度**不是全市场热词榜;原现抓工具 `get_xueqiu_hot_keywords` 随 DEC-265 alt_data server 退役(退役源一律「job 落表 + PG 读口」· 现查 `generated/MCP_TOOLS.md` 零命中 @2026-10-14) |
| **东财个股人气榜** `hot_rank_em_daily`(DEC-287 F-3 · W2-5 · 迁移 0307· 东财榜单前 100〔`emappdata` getAllCurrentList〕+ AKShare `stock_hot_rank_latest_em` 单票口 · 17:16 · 宇宙 = 榜单前 100 ∪ 证据包宇宙)| 证据包「■情绪」行(`hot_em` 输入类 · 并排同花顺 `人气#`:`人气#48(20d最好#12)/东财#37(近5日最好#9)`)· D0 拥挤读数(`cycle_readings` 可选源 `hot_em` · `东财人气#n`)· 就绪包「盘中人气 · 东财」段(现抓:榜单前 10 + 清单 ∪ 持仓逐只名次) | 🔴 **拥挤读数 · 只进仓位与止损 · 不定段**(DEC-253 · 哲学 7);**与同花顺是两套榜**(东财 5574 只 / 同花顺 5000 只),名次不互换不相减。独立表而非 `hot_rank_daily` 加 `market='em'`:后者的新鲜度断言 / 06:30 过期判定都是 `max(trade_date)`(东财行一落,同花顺断供也显新鲜)、MCP `query_hot_rank` 不带 market 按名次混排两家 — 四处读方不分来源。**无行 = 未采,不是榜外**(宇宙外的票没有行);17:16 是盘后时点榜不是收盘榜;单票口 `calcTime` 非当日不写。表未建(迁移未批)⇒ job 返 `error` 走软失败告警,证据包 / D0 跳过该输入不毁包 |
| **个股主力资金** `ifind_individual_capital_flow_daily`(iFinD `p02026` 主源 · 北交所票 iFinD 无行 ⇒ 东财行标 `dc_bj`〔19:50 · 回看 3 日 · 卡面印「含东财替代」· DEC-321〕· 主力 = 超大 + 大,两档任一缺 ⇒ NULL · DEC-230 D2)· 🔴 **DEC-254(2026-09-27)**:iFinD 断供日东财个股行按 iFinD 同一批票补位(`source_vendor='dc_fill'` · 19:50 + 08:40 补漏 · iFinD 回补同事务删)⇒ 十个读方读 `FLOW_READ_VENDORS_SQL`(iFinD + 补位行)、每个读数印「含东财替代 N 日」;证据包资金段当日行是补位行 ⇒ 覆盖态 `dc_fill`(1d / 5d / 60d 分位各报窗里几天)· W2 的 `dc_only`(`capital_flow_dc_daily` 当日独立读数一行)只在补位行还没写时出现 | seg2 资金(`evidence_pack._SQL_FLOW` 与 `evidence_tape._SQL_FLOW` 同一序列)· `主力1d` 每行印 `@MM-DD` | 按单子大小的资金流只剩**事实与否决**两个角色(DEC-212 §1.1 · 那组 n=351,429 只量过单子大小);资金身份读数(画像 / 20 日买方身份 / 龙虎榜强手席位)另读前瞻校准表 `forward_calibration_daily`(5 日尺度 · 证据包「同类历史 T+5 超额」徽章 · 先验不是闸 · DEC-289 P6)。🔴 当日未出印「主力1d—(当日未出 · 该源最新@MM-DD)」,**不用 `MISSING_MARK`** —— 那个的语义是「源缺」,这里是「源有、但不是当日」,两者处置相反(旧读法取「最新可得行」:20.5% 的票没有当日行时静默交出上一日值,600183 印 +3.96 亿而当日真值 −1.86 亿,连符号都反) |
| **L2 四档买卖毛额** `moneyflow_l2_daily`(W3-1 · DEC-246 · 2026-09-26 · tushare `moneyflow` 沪深 L2 · 万元→元 · 独立量)| seg2 资金 `_SQL_FLOW_L2`(多行 · 本票近 30 天)→ 「L2特大 买/卖 · 对倒比 · 卖>买连 N 日【派发读数·advisory】【对倒读数】」· 18:20 日报印全市场候选计数 | 阈值只在本票自身序列内算(与 iFinD 主力不互换);**只印不闸**;历史回补 2026-01 起零配额 |
| **通达信个股口径** `tdx_stock_daily`(W3-3 · `bak_daily` · 强弱度 / 活跃度 / 攻击波 / 内外盘 / 笔换手 · 原单位)| seg1 价格 `_SQL_TDX` → 「通达信:外/内盘 x 攻击波 y%(自身分位 p·n)强弱度 s」 | 分位在本票 400 日自身历史内(`PERCENT_RANK`);n<`TDX_PCTILE_MIN_DAYS`=20 印「分位待积累」不印 0 · 🆕 2026-11-06 内外盘另进**就绪包**「昨主动买卖差(内外盘)」的**全天**那一半((外盘 − 内盘)手 × 100 × 均价 · 读口 `large_order_flow.t1_active_diff` · 见下「主动买卖差」行) |
| **交易所异动 / 严重异动 / 重点监控** `exchange_alert_daily`(W3-2 · `stk_shock` / `stk_high_shock` / `stk_alert` 三源一表)| seg1 价格 `_SQL_EXCH_ALERT` 一句 + 红旗 advisory `exchange_alert`(闸门 18 上桌必答 · F0 红旗列)+ 日报「持仓 ∪ 候选命中」 | 同一把尺 `EXCHANGE_ALERT_LOOKBACK_TD`=5(近 5 交易日公告 / as_of 在榜窗内);**不设 hard**(异动公告 = 价格已动的事实 · 派发方向由庭判) |
| **定增 / 增发** `seasoned_offering`(W3-8 · `stk_seasoned` · ann_date 回看 5 天)| seg1 价格 `_SQL_SEASONED` → 「定增锚 X(实际发行价 / 预计下限 · 阶段@日)现价/锚 ±%」 | 多数项目无锚(9 月 81 行只 15 行有预计下限 · 2 行有实际价)⇒ 如实不印 |
| **通达信板块日线 + 名录** `tdx_board_daily` / `tdx_board_index`(W3-4 · `tdx_daily` / `tdx_index`)| 证据包**市场主线页**尾「通达信板块横截面」(`tushare_dimensions.render_tdx_board_lines` · 剔地区 / 风格 · 涨停家数 ↓ 主力净额 ↓ top 8)| **旁证不进簇判据**;`bm_net` 供应商未标单位只作同日排序 |
| **旗舰 ETF 篮子** `etf_basket_daily`(W3-7 · `etf_sh_cons` / `etf_sz_cons` · 只取 `ETF_TS_CODES` 五只)| `chip_persona` nt `etf_heat.value.basket_passive_5d_yuan`(Δ份额 × 篮子权重 · 元)| 只进读数不改分不改权重;全市场篮子 >6 万行/日不取 |
| **同花顺涨停榜 / tushare 游资明细** `limit_list_ths_daily` / `hot_money_detail_ts`(W3-5 / W3-6)| 涨停榜**只核对不替换**:18:20 日报「W3 校准」段(涨停榜 vs iFinD 池 封单额 / 板数 / 开板次数 · 游资交集净额);游资四年史 → `scripts/skill_recompute/b10_hm_pg_ts_winrate.py`;🔴 **游资明细 2026-10-08 起读时两家叠加认人**(DEC-273 L1 · 证据包 seg2 `_SQL_HOT_MONEY` / 博弈表 `game_state.lhb_identity_nets` / 派系周画像 `trader_stats` / MCP `query_hot_money_detail` 带 `identity`)| iFinD 涨停池仍是唯一主源;游资存储仍分表、金额与同席冲突以 iFinD 为准;两家派系词表不同(tushare 独有 T王 / 三板组 …)原样带 `source_vendor`;两家派系表都混着境外机构 / 量化 / 机构专用 / 股通 ⇒ 读「游资」按 `lhb_pg.seat_identity` 剔除 |
| **筹码(唯一一套)** `chip_cost_tushare_daily`(tushare `cyq_perf` 全市场 · 19:40 evening 槽 · 2019 起 · W5 DEC-247 建;🔴 **2026-11-06 起全系统唯一筹码表** ·用户11-06 拍板换源 · iFinD 问财 `chip_distribution_daily` 18:40 / 21:40 两班停用)+ `chip_dist_tushare_daily`(`cyq_chips` 每价位明细 · **只存观察面** `observation_ts_codes` ≈1,900 码)| 证据包 seg3 筹码句(获利盘 · 价 vs 均成本 · 宽 = (95−5)÷50 · 250 日宽度分位)+ 分位句「■筹码分位 5/50/95 · 现价/95 分位」· 深页 20 日筹码表 · 点火榜获利 / 筹宽(钉当日)· 主线页卡位票 · D0 读数 · 基因表 · 红旗 B 筹码格 · kill 比值条款筹码八列分母 · MCP `query_chip_distribution` / `query_stock_dimensions.chip_ts` · 做T 卡卖出锚 · `record_decision` 筹码锚 · 博弈表 | 只此一套 ⇒ 卡面只有一处叫「获利盘」;当日行 19:40~19:43 才有(源端偶尔晚到 21:40 / 19:40 只发一部分 ⇒ 21:30 / 21:40 两班补 · 23:35 研判场前重建读补齐后的);换源前 iFinD 历史 2025-01-02 ~ 2026-11-06 留在旧表(零读方 · 回滚期至 12-06)· 不进闸 |
| **技术因子(风险读数)** `tech_factor_daily`(🆕 DEC-256:入库核「当日行数 ≥0.97×daily_quotes」未齐记 partial · 21:40 补齐班重拉并重算 `tech_chase`)(W7 · 拍板 9 · DEC-248 · tushare `stk_factor_pro` 不复权 40 列 · both)| seg1 价格「技术因子:RSI24 / MTM / AR 当日截面分位 · 追高读数 n/3(只印不闸 · DEC-289 P6)」(`SQL_TECH_PR`)· 红旗 advisory `tech_chase`(≥2/3 高分位)· D1 预裁 `risk_penalty` 追高读数(只印在机器依据行 · 不进排序 · DEC-289 P6)(第 5 项 · 不否决)· 日报计数 | IC 全负 ⇒ **只印风险读数**(不加分也不减分 · DEC-289 P6);MTM 原单位价差(与 IC 研究同列);KDJ / MACD 落表**不进做T**(拍板 8) |
| **控股股东 / 大股东持股口径质押** `pledge_holder_latest`(tushare `pledge_detail` 每票每股东最新公告行 · 17:35 `tushare_pledge_holder` · 研究面宇宙 · 0257) | 20:05 红旗 `_flag_pledge` **第二腿**(实控人整词命中 ∧ ≥80% ⇒ advisory `controller_pledge_pct` 进 `redflag_daily.detail`)→ 证据包红旗段 / 庭红旗复核;股东 MCP `get_share_pledge_status.controller_pledge_pct` 实时直调同口径 | 平仓风险看**持股口径**不看总股本(603636 同日 66.27% vs 22.11%);第一腿(总股本 · hard 50 / advisory 30)不动,两个量并排印(§3.2 口径行);此前系统里没有任何一处算这个数,挑战 agent 09-22 引的 79.50% 是它的旧值 |
| **一致预期上修 / 深下修** `consensus_report_rc`(`_SQL_CONSENSUS_RC` · **np 净利润口径** · 深下修 `down_warn` / `worst_down`) | seg2,与资金流**同一行** | 🔴 **叙事温度计**(2026-10-03 按 DEC-263 E2 改读法:DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367 ⇒ 卖方追认已发生的价格,不当早期信号 / 不当 T≤10 反证;原 DEC-178「资金流入 ∧ 上修 = 吸筹坐实」作废,吸筹 / 派发看博弈表签名)。深下修是 kill 对照材料不是闸:≤−10% 档踩雷率 48.9% vs 对照 34.7%,−5~−10% 档 23.5% **反而更安全**(R-2 · 单 regime 探索档 · DEC-200)。⚠️「上修 ∧ 资金流」双集合假说当时检验 INCONCLUSIVE(资金流覆盖 8% 测不动),**勿当已证** |
| **增持 / 回购 90d**(`_SQL_ACCUMULATION`:insider IN + holder IN + repurchase 实施中 / 完成) | seg2 双侧行 + `accumulation_90d` | 与减持对称的承接侧。🔴 增持**已验证不是机会侧信号**(RESULT-0818:只降尾部风险不抬均值)⇒ 上桌身份 = 尾部风险证据,**禁当买入加分**(DEC-200) |
| **游资出口 + 游资意图** `trader_stats_weekly`(游资 30d 画像 · 周频 · 10-08 起两家叠加、同派系同日同票合成一个事件) | seg2 `_SQL_HOT_MONEY`「⚠游资出口」点名 + 「派系:」名单(两侧前 3 · 一日游率 / t3 / 样本 n · DEC-273 L2 庭 C6 q1/q2 必答「出货 / 接力 / 锁仓 / 无榜不可辨」)+ 「⚠游资双向」(`_SQL_HM_ROUND_TRIP` → `lhb_pg.hm_round_trip` · 只印 · 回测唯一有区分力的游资读数 · 净买 / 一日游 / 接机构无区分力 · T王 = 拉萨散户不算游资)| 画像只答「卖的人成色如何」;席位**跟随入场维持否决**(DEC-163 批4),禁反向读成买入理由(DEC-200) |
| **季频真持仓** `top10_floatholders_periodic` | seg3 筹码,与 `chip_persona_daily` 五主体打分并列 | 打分是日频**代理**,这里是季频**真值**,并列才知道代理准不准(DEC-178)· 找私募的陷阱见 §3.1 |
| **估值面**:三档锚 + 卖方目标价 `sell_side_target`(`consensus_report_rc.min_price / max_price`)+ 前瞻估值 `forward_valuation` + 重复下注诊断 `bias_diagnosis` + AH 溢价 `ah_premium_daily`(iFinD 单写) · 反向 DCF `key_stocks[].reverse_dcf`(DEC-271 G2 · 20:03 `research_layer_fill` 写 · 现价隐含 EPS 对齐 NTM 后与系统 EPS 比,差 >30% 标红) | seg5 估值 · 卡面「前瞻:」「重复下注N次」· 研究层页每方向行尾「反向 DCF」格 | 算 PE 是**核对不是判断** ⇒ 机械层算好摆上桌,不往 spec 加规则文本(DEC-189 · 哲学第 3 条);前瞻估值 = 一致预期 EPS 中位,**券商数随行上卡面**(1 家和 25 家的中位数长得一样而可信度差一个量级);**只取该票最近一次业绩披露后的报告**(ISSUE-0903M · XXXXXX 全窗 39 家隐含 EPS N 印成折价 N,披露后 8 家 N 实为溢价 —— 旧预测不是多几个样本,是另一个世界的数),披露后更新 <3 家回退全窗并印 `⚠️混旧`、披露日未知印出来不当没混旧;「已同向下注 N 次」是纯计数、零成熟样本可得,而它才是承诺升级的核心信号(趋势需 ≥3 个成熟样本才说)。AH 只有两地票有值,多数票这行空是正常的 · 目标价口径陷阱见 §3.1 · **票级系统自测 EPS 回退**(DEC-144 票级接全 · 2026-09-18):`key_stocks[].system_eps_forward`(票级 typed · 与方向级同 DRIFT-01 守卫)经 `_SQL_SYS_EPS` 进 seg5 `forward_valuation.system_eps`,卡面印「系统自测 FY PE(base · 票级/方向级@as_of · vs券商中位 gap%)」,券商同财年覆盖 <3 家标「孤证」;方向页同环倍数 / F0 目标价格对券商 <3 家的票同规回退;没有票级数印「无系统自测」不猜。**永不进 RR**(DEC-144 §5)· 影子对账 `eps_shadow_ledger`(18:12 · migration 0253)让「方法对不对」开始有数 |
| **大解禁** `share_float_unlock` | seg6「⚠️大解禁」+ `kill_materialize` 解禁 event 腿(持仓 T-14 · >15% **流通**) | kill 侧台账面,不是行动信号 · `float_ratio` 口径见 §3.1 |
| **早期脚印明细** `early_footprint_scores.signals` · 历史面 `seg7_history`(`my_decisions` + `reflections_top3` · 同票决策记录与定性教训) | seg7 + `footprint_signals` | sub_scores 曾长期只折 composite 一个数上桌;引用纪律照 `query_early_footprint` description:**sub_score>0 才是正向,present ≠ 方向**(DEC-200)。`seg7_history` 是同票历史与定性教训的**数据面**;🔴 DEC-272 ① 起不再带本系统 setup 胜率(判断类任务不读本系统历史胜率) |
| **当期质押快照** `pledge_stat_weekly` | 证据包 · `early_footprint` | 🔴 **零质押的票不在表里** ⇒ 读方必须 LEFT JOIN 语义;历史累计 ledger `share_pledge_history` **不能当快照求和**(三路曾读 ledger:5 票 5/5 偏高、4/5 真值 0,含持仓票 XXXXXX 伪值 N · DEC-194) |
| **包头两行**:输入覆盖表 `evidence_pack_manifest.input_coverage`(0223)· 持仓 pairwise 相关(`daily_quotes_qfq` 60d · ≥0.7 标⚠) | 证据包包头 · 覆盖表同时进 18:20 日报与 09:55 就绪包(同一渲染函数 · 原 10:25 包随 DEC-234 C4b 前移) | D10:此前 manifest 只有 `degraded_n`,超 30% 写一句没人读 ⇒ 现在「缺的是哪类、影响哪几只上桌」第一次上桌面,**不停开**(DEC-218);新买入与在场仓位高相关 = 集中度实质抬升,方向集中度量不了(方向内残差相关中位 0.014 · DEC-200) · 🗓️ **性质列(DEC-238 ⑤ · 2026-09-24)**:日历类 `cal_earnings` / `cal_unlock` / `cal_dividend` 每行带 `nature`(有事件 / 窗内无事件 ≠ 源缺 / 季节性 · 下期预约表未发布 —— `calendar_nature_state` 现查 `disclosure_date` 有无下季末行),0% 不再与源缺同印 |
| **F0 表**:现价与 ATR20 同一次取数(`px_basis`)· 资金z 事实列(`redflag_daily.swing_fund_leg_mkt` z · 带符号印,缺则不印)· 主力周期读数 · 兑现线索 `筹` 格(`shortlist_daily.realize_clues.chips`)· 行业(主营)(`industry.py::resolve` 唯一出口)· 整表落 `shortlist_daily`(整日覆盖写) | F0 表 · `record_decision._attach_size_hint` | 几何不依赖富信息包(§2.9);「没读到」≠「z=0」;`shortlist_daily` 是 F0 **唯一结构化副本**,下游别再正则解析 markdown(DEC-185)。「独立仓位 `solo_size`」与「今日可装下」两列的语义 → [`MAP-DECISION.md` §3.2](MAP-DECISION.md) + `docs/HANDOFF_SEMANTICS.md`(「今天没空间」曾被读成「不看好」的全案在那里) |
| **D0 拥挤读数**(DEC-253 起进仓位与止损 · 不单独定段)`analytics/cycle_readings`(10 源批量 + 1 个可选源〔东财人气 `hot_rank_em_daily` · 表未建整源跳过〕:`hot_rank_daily` / `margin_detail_daily` / `limit_list_daily` / `hot_money_detail` + `trader_stats_weekly` / `ifind_individual_capital_flow_daily` / `shareholders_history`(户数趋势 · 基档 = 间隔 ≥30 天里离 60 天最近一档)/ `chip_cost_tushare_daily`((95−5)÷50 宽 · 2026-11-06 换源 · 原 iFinD `chip_distribution_daily` 90% 区间宽)/ `daily_quotes_qfq` 箱体与 `20d额比` / `research_reports` / `institution_survey` + `stk_surv_records`) | F0「主力周期读数」+ 兑现线索 `筹` 格(同源同数)· 点火榜 · 持仓页(`_holding_cycle_lines`)· 方向页「方向级读数」 | D0 的段是 LLM 判断(票级 · 方向一级不判段位 · DEC-313),依据 ≥2 条读数从这里取;🔴 **派发 / 待分流按这条线自己的状态判**(DEC-312:H 高度断层 · B 广度收缩过半 · L 亏钱效应 · M 昨停股今日亏钱,当日 ≥2 类 = 线待分流写 `unknown`,连续两日 = 派发确认 · 写口 `distribute_signal='line_state_confirmed'`;单独一类的 `leader_break` / `limit_premium_negative` 写口拒收;跟风补涨 `follower_catchup` 须同带本线待分流 / 派发确认读数;龙头断板只是 H 里的一个事实),这一行的拥挤读数只进仓位与止损;**缺项不印、不打分、不设阈值**。口径与标签单一真相 `src/core/reading_calibers.py`;同票两页数不等 ⇒ `analytics/pack_consistency` 页尾印 `⚠️包内不一致[…]`(`#632`) |
| **方向页**:风格面一行(`benchmark_style_indices.style_rotation_lines` · 小盘 vs 大盘 · 成长 vs 价值 · 北证 50 vs A500 的 5 / 20 日相对收益 · 研判场答「钱往哪迁」· 只印 · DEC-321)· 雷达五态(DEC-301 A4 起 · `sector_state.radar_rows` · `concept_code → ths_concept_index.name → sector_state_daily.sector_name` · 覆盖面见 §5)· `active_directions.tier / cycle_phase / retire_review_due`(快照 `direction_stage_daily`)· v6 五列(`lifecycle_stage` / `dominant_force` / `campaign_type` / `capital_evidence` / `kill_conditions`)· 上游期货读数(`_DIRECTION_FUTURES` · `futures_daily_archive` / `futures_basis_daily`)· 上游现货价(`#949` · 2026-10-22 · `ifind_chem_price_edb.DIRECTION_SPOT` · `chem_price_daily` 18:07 · iFinD 经济数据库的生意社基准价 / 同花顺周度市场价:有机硅 DMC · 萤石 · R32 · R134a · 氢氟酸 · 二氯甲烷;`#992` 2026-10-23 起加 港口动力煤指数(印 CCTD 推算价)· 鄂尔多斯坑口 · DRAMexchange 512Gb 晶圆 / DDR4 / DDR5 现货 · 停放方向的炭黑 / 草甘膦) | 证据包方向页 · `query_active_directions` | D10:雷达态每晚产而 LLM 曾结构上读不到;快照两列**有意先落后读**(记分要从快照日起算,晚落就永远补不回);`concept_code` 必填,「THS 无对应概念」也合法但须显式声明 `no_ths_concept:<为什么>`;期货读数账户无通道 ⇒ **只作上游读数不进闸**(`#411`);现货价同列只印数不进闸,H酸 / 还原物 / 分散黑 iFinD 全部停更、六氟磷酸锂国内价无权限、tushare 无化工现货(现查见写方模块头 · 别再去找);v6 五列的教训见 §1.8 ③ |
| **市场主线页** `market_mainline_daily`(🔴 DEC-307 起一行 = 一个题材:当日切簇只出候选题材与别名,行的读数按归属票算 · 当日真涨停池按同花顺概念 ≤250 成员 + 涨停原因词聚簇 · **龙头另按同波首封 + 涨停原因认**(DEC-257 ⑧ · `hit_codes[].wave_rank` + 摘要行 `data_layer.wave_leaders` · 预裁「龙头」档 / 高潮通道读它,派发读「龙头」列 = 归属这个题材的龙头 · DEC-307)· 词簇成员按当天原因词逐日数 · 家数 / 炸板 / 最高板 / 龙头辨识度 / 第几天 / 昨停溢价 / 情绪周期读数 / 研究重叠 · DEC-233 · **DEC-234 三列**:`member_readings`(龙头 + 卡位票 筹码 / 户数 / 主力 5d / 首棒席位 / 3 日催化)· `cluster_history`(近 30 日簇档案)· `surge_codes`(簇内未涨停强候选 = 第五点火源)· 页印「激活」列) | 证据包「市场主线页」(`_render_market_mainline` · 印在方向内点火榜之前)· 包宇宙第四层(含强候选 · 320)· `opportunity_audit` 第五源 · `query_intraday(task_id='market_mainline_daily')` · `src/db/ignition.py`(surge 日 = 第五驱动源)· F0 第十源「市场主线」· `direction_ignition` 当日点火集合 · 研判场市场主线席六格 ③④ | 候选面第一项的读数面:庭先读「钱在哪、第几天、龙头是谁」再读方向内谁点火;`limit_list_daily.reason` 这一列此前零消费方,这里是它第一个消费方;宽概念 / 属性标签型概念只作背景(09-19 首跑实测它们把当日七成涨停吸进一簇)· 🔑 **DEC-242(2026-09-25)**:`cluster_id` 跨日整数句柄(0265 · 同 key 继承 · 零误链 · 段一验证见 `RECEIPT-2026-09-25-batch2-d3-d4` §2 · 🔑 `#874`〔DEC-283 · 2026-10-11〕加一条窄的**换码续接** `rename_inherit_id`:概念换码而真名相同 ∧〔同龙头 / 接棒龙头在昨日涨停成员 / 成员过半重叠〕⇒ 续用旧 id,线状态才接得上前一天)· `cluster_history` 对全部簇算(线状态的高度读数读它 · 龙头断板只是其中一个事实 · DEC-312)· 簇不立方向 · 改写登记表 `cluster_phase_override`(0266 · 写 `record_cluster_phase_override` · 读 `query_cluster_phase_overrides` · **DEC-277 ② 起第二个读方 = `court_prerank.apply_phase_overrides`**:研判场改写进当夜预裁排序与机械段位默认)· 🔑 **2026-10-07 相位读数两处订正**(检查优化官 F1 / G3 ·用户拍板):(略)的峰值只取**本波**连续在点的那几天(窗内更早一波的峰值曾把 000011 深物业A 首板日判成退潮)· 昨停溢价 < `PREMIUM_MIN_N`(2)只昨日涨停 ⇒ 印「—」不参与判段(单票次日涨跌曾把 63 个第 1 天簇判成分歧)· 🔑 **DEC-272 ②(0287 四列 `premium_n` / `market_premium` / `market_premium_sd` / `premium_negative_sig`)**:「昨停溢价转负」= 簇溢价 − 全市场溢价 < −2 × sd / √n 且 n ≥5(单票次日涨跌横截面 sd ≈7 个点 ⇒ n ≤3 的簇差 −8 个点都还在噪声里);不显著只印读数不定段、不降腿;炸板率 ≥30% 要分母 ≥5;主线页与预裁行并印 n 与全市场溢价 |
| **主线页次日开盘入场读数 + 高潮龙头读数记分** `mainline_entry_score`(DEC-253 · DEC-298 起高潮龙头是庭必答读数、不默认否决;机器预裁仍不自动给它 `early_markup` 默认段位 · 周日 18:50 · 0 LLM:主线 rank ≤10 龙头 / 成员 × 簇读数 · 同波龙头并排(DEC-257 ⑧)· 通道人群 = 预裁行 `channel ∈ {climax_leader, climax_leader_shadow}` · `daily_quotes` 次日开盘入场 → t1/t3/t5 收盘 · 开盘涨停剔除 · 减同口径全 A 中位) | `intraday_analysis(task_id='mainline_entry_score')` → 周会(`query_intraday` 读 · 首屏念)· 回执 `var/outputs/mainline_entry_score-<日>.json` | 只读方向与 n、不标定阈值;庭买了的与没买的分开念;默认段位通道关着(`CLIMAX_LEADER_CHANNEL_OPEN=False`)时 `verdict.red` 恒假,读法反过来:t5 样本 ≥30 ∧ 中位 >0 才提请复核重开(判据照算 · 只报) |
| **方向内点火榜 + 今日点火共振** `direction_ignition.build_board`(行源 = 方向内 · 研究面〔key_stocks ∪ 链图权威锚节成员〕∪ 方向映射〔概念映射命中 · 方向外 · 只作反向验证 · `#636`〕,`radar_only` 的不进;点火 = `limit_list_daily` U/Z ∪ `t1_qualifier_daily` 直入 ∪ `market_mainline_daily.surge_codes`(主线强候选 · DEC-234 A3)∪ F0 `EntryContext.ignition_date`;另印 kind `吸筹N日` / `资金z5d/60d` / `60日新高` + 方向 breadth 行) | 证据包两页(点火席附表之后)· 每行带基因 / 上压 / 获利 / 筹宽 / 距点火 / 位置 / D0 读数 | D6:点火是**验证方向与选载体**,不是追板;庭候选面 = 研判场建议 ∪ 本榜 ∪ 方向外簇上桌成员。DEC-226 §6 + DEC-227:**只印读数**,三道动作闸不动;DEC-212 §1.1 证伪的是「资金 z 单独提名 F0」,这里问的是「研究面成员资金异常否」(铁律 44.1)· 🔑 **前向收益账**:三种证据 kind 每晚 20:17 由 `ignition_evidence_ledger`(同函数重算 · 研究面全员含无证据同侪)落表,tN 由 16:05 `payoff_ledger` 回填,读口 `query_evidence_kind_ledger`(`paired_vs_peers` = kind 票 − 同方向同晚无证据票 · 周会 §4 ⑥b · `#827`) |
| **研究选票回踩窗** `research_window.load_research_window`(DEC-257 ① · active 方向 key_stocks × `ignition.load_entry_contexts`:本轮有点火〔60 个交易日内有驱动源点火〕、已过点火当日的研究选票都上桌 · 距点火天数与离点火位只印读数〔DEC-298 · DEC-314 A-1 撤「1~10 日 ∧ 未离开点火位」准入〕· 量比 = 当日量 ÷ 前 5 日均量 · 流通盘 `daily_basic_daily.circ_mv_yi`)| 证据包「研究选票回踩窗」页(紧跟点火榜)+ 预裁 `face_sources='pullback_window'` + 庭后覆盖核必答源 | 点火榜只列当天点火 ⇒ 回踩那几天票下榜;同一函数三处调,不许各算各的;庭挂的回踩腿 06:50 `pullback_reprice` 改价只有没价才撤(DEC-314 A-1 · 🪦 夜里买入腿 2026-11-23 起已退役 · DEC-338,这条改价作业随之退场) |
| **昨庭 unknown 解判读数** `decisions.update_log.dec257_unknown_resolver`(闸门 20c · 庭写)| 证据包「昨庭 unknown 解判读数」页(上一开庭夜 · 旁印收盘变化与回踩窗状态)| unknown 的出口:次晚庭先核解开没有;机器不替它判 |
| 🪞 **庭自评 · 近 10 晚**(DEC-300 C-1 · 读 `decisions` 的庭前预裁行 `task_id='court_prerank'`〔名次 · `in_top_n` · 自带 t1 / t5 超额〕× 同夜 `daily_council` 裁定 × reasons 首条【否决类:…】· 渲染 `src/fetch/court_selfcheck.py` · 无新表)| 证据包「🪞 庭自评 · 近 10 晚」页(`evidence_pack_render._render_court_selfcheck` · 挂在「庭对候选的旧裁定」页前)· 庭段 B 首行必答 | 原立项读数「机器预裁排序有效、庭的叠加在反向」(旧尺 · DEC-301 A7 已订正:新尺下庭判买 > 判观察 · 前 N 名判否 T+5 均 +7.81% · 判买 −0.50% · 前 N 外硬买 −9.21%)三周没人看见:现成的无后见尺子躺在库里、庭每晚读不到自己的结果(⚠️ 这组立项数字是旧尺 `t1_alpha` / `t5_alpha` 量的;2026-10-21 夜起本页改读 DEC-272 新尺 `*_x` 并按 `court_day` 切夜 · `7c7d28d8a` —— 同窗 09-28 ~ 10-20 新尺:前 N 内 否 T+5 均 +6.68 / 中位 −0.33 · 买 +3.33 / +1.37 · T+1 中位 买 +2.01 vs 否 −2.31)。只印读数(均值 · 中位并排 · 前 N 内否 / 观察好于买 ⇒ 页尾点名),不是闸 |
| **强概念 · 大涨不封板**(候选面第六项 · 设计稿 DESIGN-2026-10-20 M4-5)`ths_concept_daily` 2 日复合涨幅 × `ths_concept_index`(成员数)× `ths_concept_member` × `daily_quotes` 当日涨幅;同批预裁行读数 `daily_basic_daily.circ_mv_yi`(同簇 / 候选面分位)× `stock_main_driver_daily.beta / rho` | 预裁行 `face_sources=board_movers` + `update_log.readings.mover_line / size_line` · 证据包预裁页「流通 · 分位 · β」列与表下「强概念 · 大涨不封板」单列 · `court_face_check` 许可面 | 候选面主体靠涨停聚簇,创业板 / 科创板涨 8~15% 不进涨停池 ⇒ 结构盲区(10-19 口径选出 8~9 只、5 只当晚不在候选面);市值 / 弹性只印不排序(弱市里资金抱团热点题材的小中市值弹性票是给庭看的事实)|
| **长假跳空基率**(`holiday_gap.BASE_RATE_LINES` · 常量 · 出处 `bt_holiday.py`)| 证据包头(长假前两夜才印)| 庭拿「长假裸持」当最强反方时没有读数撑;印出来当读数用 |
| **方向外机械点火簇** `ignition_cluster_leads`(top-5 · `t1_qualifier_daily.qualified` · 红旗 · `daily_quotes_qfq` 10d 涨幅 · `mainline_scout_ledger` 近 45 天裁定 · 成员 `hit_codes` / `all_member_codes` · `dedup_cluster_rows`) | 证据包簇页「上桌成员」+ scout 并列块 + 庭必答句 | DEC-227 候选面第三项;`mainline_scout_ledger` 与 `t1_qualifier_daily` 由此进庭的输入面。🔴 这是**反向读方**,「方向内」不照抄 D6 的并集(§1.8 ②) |
| **重组 / 资产注入 / 控制权变更线索** `restructuring_scan`(近 5 日 `cls_telegraph` 五类词 · 主体码 `telegraph_roles.subject_codes` · 财务顾问与交易对手不算)→ `intraday_analysis` | 证据包线索页(`_render_restructuring_leads`)· 研判场新簇立项位读 | DEC-229 ③:快讯是全市场的,而事件哨兵 / 隔夜扫描 / 公告 job 只覆盖观察集 ⇒ 翻倍股高发区此前对系统不可见;只摆事实 |
| **孤儿观察面** `revisit_watch` / `missed_opportunity_watch` | 证据包观察面 | 读方原写在 `enabled=false` 的宿主里 ⇒ 渲染进庭的读物,零规则预算(DEC-194) |
| **盘后交易所正式公告** `company_announcement`(iFinD `report_query`) | 22:50 `evening_delta_pack` 段4 | 段名写「公告」就要真读公告:该段曾只读快讯,周五晚主线面正式公告 83 条(000938 占 8 条)而快讯口径 000938 **0 条**(AUDIT-2026-08-31 批5)· 取时点口径见 §5 公告行 |
| **催化事实表** `catalyst_facts`(DEC-287 L-4 · 0302 · 写方唯一 `src/fetch/catalyst_facts.py` 每天 19:58 + 23:58 · 归并 公告 / 快讯 / 政策 / 研报 / 龙虎榜 × 强中弱 × 时效 · 窗口 = 上次 build → 今天 ≥4 自然日 · 幂等 `(source, source_ref, code)`)| 证据包 F0「兑现线索」格的「催」子格(`evidence_pack_render._build_realize_clues` 第 ⑤ 类 · 保存点内降级印「催—」)· 今日作战面清单行 · 周会按 `kind` 分列 | 🔴 **只作读数不加权**(用户2026-10-13 拍板:市值不进排序 · 催化不进权重 · 一个月后按 kind 分列记分再议)· 表不在 / 读失败 ⇒ 「催—」= 缺位看得见 ≠ 无催化 · 周末公告进周一包(D.12 H2 修「只收当天」假阴性)|

> 🔴 **研究类 MCP 读口(DEC-252 · 2026-09-27 · 路径② ad-hoc)**:上表第 6 批新表(L2 / 通达信个股 / 异动 / 定增 / tushare 筹码 / 技术因子 / 东财资金流 / 游资四年史)此前**只进证据包** ⇒ 研究类子代理结构上查不到(`#766` · ICR 09-27 十六路零触及)⇒ `query_stock_dimensions(stock_codes, dims, days_back)` 一站式逐票读;通达信板块横截面 → `query_tdx_board`;轮动雷达 → `query_sector_radar`(**无方向锚** · ICR 0a 主读源 · `#764`)。实现单一家 `src/db/research_dimensions.py`;口径 / 单位仍以 `config/data_dictionary.yaml` 为准。
> 🔴 **票级博弈表的筹码分布是「≤ td 最近一行」不是「当日」**(2026-10-03 收尾):观察面扩到 ≈1,900 码后 19:40 晚间槽 ~20:01 才落当日行,19:57 第一遍读上一日(as_of `chip_dist_stale_n`),22:00 `stock_game_state_recompute` 换当日行;庭(pack_refresh 后)读到的是当日,20:08 第一版证据包 / 研判场读到的是上一日 —— 深页「博弈」行印 as_of,别把两版当两个数。
> 🔴 **MCP 进程面(DEC-265 · 2026-10-03)**:数据经 MCP 进 LLM 的口只剩 5 个进程(`query_intraday` PG 读 · `china_market` iFinD 实时 / 披露事实 / 公告 / 快讯 + L2 + 股东现抓 + 大宗 · `ledger_read` 账本与档案 · `record_decision` 唯一写口 · `external_markets` 期货 / 港股 / 美股 / 宏观);工具名不改只换前缀;退役源一律「job 落表 + PG 读口」(人气榜 `query_hot_rank` · 热搜词 `query_hot_keywords`),不再做现抓工具 —— 清单在 `src/mcp_servers/__init__.py`,表 × 工具在 `generated/MCP_TOOLS.md`。

### 1.5.2 · 盘中 / 哨兵 / 卡面(路径③④ · 0-LLM)

> 🔴 DEC-264 G3(2026-10-03)· 事件哨兵新信源 **盘中公告流**:每 5 分钟班拉 iFinD `report_query`(原 15 分钟档 ·用户2026-10-03(略)改每班)(消息面范围 · `seq` 幂等落 `company_announcement` · 与 17:15 job 同口径不重复),新到且标题命中 `kill_materialize._WATCH_VOCAB` ⇒ `event_inbox(event_type='announcement')` + 事实卡 📄 行;其余只印 ≤8 行不进箱。
> DEC-264 G1 · 盘中涨停池行带票级 `reason` / `assign_basis`(`intraday_analysis(task_id='intraday_limit_watch').data_layer.snapshot` 多两键)。🔴 **`reason` 盘中逐步补**:10-21 / 22 / 23 三天 09:37 首次快照全空、09:42 起部分到(10-22 28 家里 12 家)⇒ 按原因关键词数家数的转正条件(DEC-302 ③ `line_reason_kw`)原因未到报未知、部分到数下限 · 带它的 `by` 别早于 09:45。
> 🆕 **分钟盯盘**(2026-10-14用户拍板 · `src/fetch/minute_watch.py` · 交易时段每分钟 · iFinD `ths_rq` 一次批量):持仓 ∪ 盯盘面 ∪ 在途指令快照落 `intraday_analysis(task_id='minute_watch', category='summary')`(`data_layer.per_code`);持仓炸板 / 高开走弱 / 到剧本价位(2026-10-18 加 · 当晚剧本止损与 `sell_plan` 价位线被穿越)事件落同表 `category='anomaly'` ⇒ 作战台事件流 `desk_events` 与战术事件同一游标读成 `TACTIC holding_*` 唤醒执行官(读方 = 执行官 spec §1.6 · 技能 `shortterm-playbook-comprehensive` 的 reference `desk-t-trading` / `readings-intraday`)· 不推卡 · 判据三常量登 `constant_registry`。

| 数据 | 落哪 | 为什么 / 口径 |
|---|---|---|
| **盘中 5 分钟读数表** `intraday_readings_5min`(0224 · 写方唯一 `intraday_readings_job` · 四类票 = 持仓 ∪ 活预案票[含 fired 未处置 executable 腿的票 · W1-4] ∪ 方向内当日点火桶[进桶即留到收盘 · `#689`] ∪ 🔴 盯盘面成员[桶 `line` · DEC-338 起由盯盘面定 · 买单来源那一半随买单退] · 🔴 09:31 / 09:33 开盘两轮 `intraday_readings_open` 起有行[头两轮 5 分钟 bar 是半根 · DEC-303 S2] · 每拍落市场亏钱闸这一拍怎么走 `analysis_layer.env_live.loss_gate`[2026-11-16 R1 · `env.loss_gate` · 旧键 `ice_release` / `quick_gate_release` 停写]) | ① `trigger_scan` 读数腿(`_SCAN_EVALUABLE_METRICS` 镜像 `READING_METRICS` · 缺行 ⇒ `unchecked`)② 09:55 / 13:55 就绪包(时刻 → `JOBS.md`)③ `fetch_anomaly_5min` 上游快照 | 白天的新信息进卖出侧规则的数据面(成交腿原本全是价格线与日期)。最新行 `stale_minutes ≥15` = 停更:扳机不求值 / 就绪包标出 / 异动快照剔除。🔴 口径:`big_net_day` = 问财 `dde大单净额` = `p02026.f007`(与 `main_net_inflow` 同口径)· `big_net_5m` = 相邻快照精确差分 · `buy_sell_ratio` = **DDE 主力口径,与前两列不是同一套,符号可相反,不许交叉校验** · 问财单侧退化编码 ⇒ 任一侧为 0 写 None 不写 0 · 十档委托量与 `ths_rq.volume` 单位都是**手** · 涨停池 = `fetch_limit_up_15min` 最新槽(**部分覆盖**,`limit_list_daily` 盘后才有)· 🎚 **市场组**(涨停 / 跌停 / 涨跌家数 / 炸板率)DEC-283 S0 起盘中有源(全 A 快照 · 最新涨停池槽 · 原写死 NULL · 取不到 ⇒ None 不当 0),同一轮喂市场亏钱闸盘中锁(`env_intraday_state`)· 占位文案的教训见 §1.8 ⑩ |
| **方向资金温度** `intraday_analysis(task_id='direction_flow_5min')`(DEC-270 3.1-C ① · 2026-10-04 · 写方 `intraday_readings_job` 每 5 分钟同一次 iFinD 问财全市场快照〔原先取到即丢〕· 按 active 方向研究面 / 映射板块 / 昨日主线前 10 簇聚合主力净额 + 近 30 分钟 Δ + 净流入占比 · 当日一行 series 追加)| am / pm 两份就绪包「方向资金温度」段 ⇒ 作战台两场读 · MCP `query_intraday` | 问财「主力」按单笔金额分档不是账户身份 ⇒ 答「大单在买还是在卖」不答「谁在买」(谁在买读身份 · 5 日先验看前瞻校准表 · DEC-289 P6);资金流只做事实与否决(DEC-212 E-1)|
| **S0 盘中读数**(DEC-283 第二档 · 2026-10-12)`intraday_analysis(task_id='s0_readings_5min')`(写方 = 读数 job ③e 步 · 每轮一行 · 板块强度榜〔同花顺二级行业 881 / 概念 885·886 · 成分等权〕· 个股相对强度〔板指数 / 行业中位 / 方向中位 · 行业名次 · 最强概念名次 · 5 分钟涨速〕· 主力与主动大单增量 · 中证500 ETF 10:30 相对强度〔只印不用〕)| 读数表每行 `s0` 段(`query_intraday_readings` · `include_s0` 默认开 · 缺数给 `s0_missing` · 读数表没有行而 S0 面有的票回 `s0_only`;原写「清单外」,夜里清单 2026-11-23 起已退役 · DEC-338)· 板块榜 `query_intraday(task_id='s0_readings_5min', limit=1)` · 就绪包 ⑨ / ④ 段尾 · 执行官 spec §A 事件执行读法 · 方法家 theme / microstructure / limit-move 读法 | 字段口径单一真相 `src/fetch/intraday_s0.FIELD_DOC`(涨幅 % · 相对强度百分点 · 资金亿元);**主力资金历史分钟序列 iFinD 拿不到**(当天不存事后补不回)· 主动大单是 iFinD 固定分档 **不是 DEC-026 50 万线**(全天 DEC-026 序列见下一行)· S0 读数**不进扳机条件语言** |
| **G14 晚封首板并池**(2026-10-12 · `intraday_readings.late_seal_pool` / `merge_pools`)| 点火桶 · 涨停结构组 · **方向内涨停家数 `dir_limit_cnt`**(用户拍板同批改) | 原池(略)漏 10 点后才封的首板(09-29 ~ 10-09 每天 15~19 只);合并池 = 15 分钟槽 ∪ 涨停池快照 st=U ∪ 本轮快照封板态 · 原池格优先(首封时间 / 封单比只有它有)· ⚠️ 10-12 起 `dir_limit_cnt` 比同形状旧日偏大,跨日比较先标口径断点 |
| **战术事件**(DEC-283 第二档 S4 · 2026-10-12)`intraday_analysis(task_id='tactic_events')`(写方 `src/fetch/tactic_events.py` · 交易时段每 5 分钟 · 清单 ∪ 持仓 · 事件行 + 每轮摘要行)| `desk_events` 第 4 源唤醒执行官(`TACTIC <类>:<状态>`)· 执行官 spec §1.6 · 方法家 microstructure / limit-move 读法 | 6 类:龙头分歧 / LPS 缩量回踩 / Spring 弱转强 / 尾盘确认 / SOW 放量破位 / 竞价不及预期(⑥ 优先读剧本 `auction.miss_below_pct`)+ 维科夫两读数;**程序算事件、执行官判成立** —— 回放看不出预测力,只是剧本条款的机械触发器(模块 docstring 有逐类回放数)· 不推飞书新卡类 |
| **主动买卖差(内外盘)全天序列** `large_order_flow_5m`(表名沿用「大单」· 2026-10-30 改叫法:占成交额中位 75% · 与主力净额符号一致 56% ⇒ 不是大单 · 主力方向读三家现成值 · DEC-283 第二档 G10 · 0296 · 写方 16:30 `fetch_large_orders_eod` + 次日开盘前 08:30 / 09:05 `fetch_large_orders_preopen*`(补次日要印而当日没取的票):iFinD 3 秒档按 5 分钟槽聚合 · 🔴 **2026-11-09 起取数面 = 盯盘面**(持仓 ∪ armed 腿 ∪ 作战计划 ∪ `watch_surface` 的面 · `large_orders_job.print_universe` · 11-06 ~ 11-08 曾收窄到就绪包要印的票 · 原持仓 ∪ 候选池约 600 只 · 每周约 4,300 万点 = 行情池 29%)· 烧穿日腾讯 3 秒窗兜底(`source_vendor` 逐票照实写 · 北交所无应急源)· 整票整日替换 · 聚合与读口单一真相 `src/fetch/large_order_flow.py`)| 就绪包「昨主动买卖差(内外盘)」的**尾盘 30 分**那一半(`money_t1_cell` · 读口 `t1_active_diff`;**全天**那一半读 tushare 内外盘 `tdx_stock_daily` · 两半各标来源)· MCP `query_individual_capital_flow(large_order_5m_days=N)`(路径② ad-hoc · 每日行挂槽序列 + 全天合计 + 尾盘 14:30 起占比 `tail_share` · 缺位五因不混成「无数据」)· 技能 `microstructure-comprehensive` 读法 | iFinD 主动买卖分类只给最近一个交易日 ⇒ 当日不存永久丢(§5「iFinD 大单」行)。🔴 口径 = DEC-026 每档额 ≥50 万元 ∨ 量 ≥N 股 · 整档金额归主动量大的一侧(主动买卖股数另列精确拆分)· 与 S0 主动大单(`s0.lb / ls` · iFinD 固定分档实时累计)、读数表 `big_net_*`(问财 dde = 主力)**三套不互相校验** · 对账 = 每票 Σ槽三额 ≡ 同日汇总行 `per_stock`(不等进汇总行 `flow_5m.parity_mismatch`)· 写失败只进 `flow_5m.error`,汇总照写 |
| **影子做T** `shadow_t_signals`(0225 · 写方唯一 `intraday_readings_job` → `shadow_t.run_shadow` · **只对持仓票** · 四类信号 · 回合去重唯一键 `(code, trade_date, signal_kind, round_no)`) | 🔴 **DEC-288 ②(2026-10-14)起不推卡**:执行官巡检行 `READINGS` 末段「影子做T(机器读数)」(`tactic_digest.shadow_t_line` · 势 + 当日最近 6 条信号)· `scripts/review_shadow_t.py` 回看 · 就绪包「压力位 / 承接位 / 突破勿T」 | 做T 换代:形态腿 A / B 判死,事件腿 D 为正;**做T 全交执行官盘中定**(DEC-288 ①),机器信号照算照记,是执行官的第二意见与并排记分的对照账,不是指令。升格判据与回看口径以 `shadow_t.py` 模块头为准(执行差在回看脚本里算 · 原读口 `query_execution_shortfall` 已随 D9 退役) · **W6(DEC-249 · 2026-09-26)**:+ `regime` 列(沪深 300 十点市场势 · `shadow_t_regime_daily`)+ 两条时点腿 `t1_sell / t1_rebuy`(弱势日十点档冲高 ≥1.5%)/ `t2_buy / t2_sell`(中性日急跌 ≥1.5%)· 强势日只放 D · 回看按 regime × 腿分桶 · 卖出锚含 W5 筹码 85% / 95% |
| **盘中量价信息卡** `volume_surge_watch`(分子 = iFinD `ths_rq amount` 当日累计 · 分母 = `daily_quotes` 前 20 日全天日均 · 唯一算式 `src/analytics/volume_surge.py`) | T1 信息卡(带箱底 / 中位 / 高位桶 + 赔率句) | DEC-229 ④:回测「全天翻倍」成立、「明确拉升」不成立 ⇒ 只作信息卡;**T2 量条件腿已撤**(量作触发无 edge、作确认不增益)⇒ 庭预裁 `breakout_entry` 只按价格线 |
| **隔夜机会粗筛** `overnight_opportunity_scan`(06:50 · `cls_telegraph` 隔夜窗 · `created_at` 到达口径 · 外媒按标题主体认票 · DEC-230 §6.23) | `intraday_analysis` → 哨兵卡一【隔夜机会】 | R5-4:公告高峰 19-23 点在 20:08 建包之后,当晚庭看不见、次晨哨兵只管否决 ⇒ 池内晚间利好要等 24h;纯信息面不新增裁决权。⚠️ 源 = 快讯转播,**非公告全量**,如实标在行 meta |
| **t1 全市场基因** `t1_gene_daily`(`daily_basic` × `chip_cost_tushare_daily`(2026-11-06 换源 · 此前 iFinD `chip_distribution`)× `shareholders_history` × `pledge_stat_weekly` × `ths_concept_member` × `key_stocks` + DEC-208 事实面) | qualifier 合成 / F0 点火席附表 / 庭 · endgame t1 判读 | **只放事实不算总分**(分是判断归庭)· 事实面与口径陷阱见 §2.9 与 §3.1 |
| **t1 资格** `t1_qualifier_daily`(双源点火 `event_inbox(sector_spike)` ∪ `intraday_analysis(catalyst feed)` · 15:35 `t1_qualifier_final` 补版) | 闸门 18 点火资格分流 · `query_t1_qualifier` · 点火榜 / 簇页 | ⚠️ **同票多源 = 多行**(UNIQUE(day, code, kind)),读方按 code DISTINCT;theme_news 行有共振门 ⇒ `negative_pass=true ∧ qualified=false` = **未共振观察名单不是数据错**;`seal_ratio` 恒 null(采集层无封单额,如实缺位) · 🔥 **第五类 `mainline_member_surge`(DEC-237 ② · 2026-09-24)**:昨日 `market_mainline_daily.surge_codes` ∩ 今日价(`intraday_readings_5min` 最新 → `daily_quotes` 当日收盘 → **iFinD 实时兜底** `_live_quotes`;读数表当日只覆盖持仓 / 候选池 / 在途腿 ≈ 11 码,盘中不兜底第五类恒 0 行 · 09-24 实证)≥ MA20 ∧ 未涨停 ⇒ 资格候选,负面核照旧 —— 此前四种 kind 让两槽 §4 唯一有价位面的候选支进不了闸门 18(08-01 起 `origin='endgame_plan'` 买入单 0 张) |
| **盘中相位三档粗估** `sentiment_phase_daily` rt1000 / rt1330 槽 | 只喂 t1 面(`qualifier.phase_rt` + endgame 判读) | 🔴 rt 行 `phase=NULL`,三档(hot / normal / ice)不冒充五相 ⇒ 五相读方一律加 `slot IN ('intraday','verified')`,**新读方照抄这个过滤**。五相本身 = **显示标签**(DEC-212 §1.5)· 🎚 盘中「今天能不能再开仓」看的是市场亏钱闸(开盘锁 · 盘中锁 · `env_intraday_state` · §1.5.5 · `env.loss_gate`),**不是**这里的三档粗估 —— 环境档不借五相实现 |
| 🪦 **已删表 · DEC-338 → DEC-342** · **弹性入场带** `entry_band_daily`(DEC-244 D12 · 0268 建 · 0358 删 · 写方随夜里买入腿退场 · 写方模块与最后一个读段 DEC-342 死件确认删) | 无 | 132 行存量(09-30 ~ 11-20)导出留底 `docs/audits/review-1203/evidence/entry_band_daily-20261204.csv` |
| **W4 备源核对账** `tushare_backup_daily`(🆕 DEC-256:大宗备源行由 06:30 晨补 `vendor_heal` 按 vendor 认出后 iFinD 换回 · 拉到才删)(DEC-245 §6 · 0270 · 写方唯一 `src/fetch/tushare_backup.py` 17:20 / 20:20 · 一日一项一行:收盘行情 / 大宗 / 板块日 K / 宇宙 的 iFinD 行数 · tushare 行数 · 比过 / 不一致 / 缺 / 补 · note · sample) | 18:20 日报「W4 备源核对」段(`render_lines` · 备源未到 🔴 · 陈旧 >4 天 ⚠️)· 主表备源行 `source_vendor='tushare'`(`daily_quotes` / `block_trade_history`[0270 新列] / `ths_concept_daily`)· 汇总表 `block_trade_daily_summary` 缺行时由逐笔算出补 | 🟢 新建 09-26 · `tushare_rows` NULL = 备源没到(不许读成 0)· `filled_rows` >0 的日子 = iFinD 缺过(与 `daily_fetch_health` 对得上)· 主源回来备源行自然退(整日替换 / DO NOTHING) |

### 1.5.3 · 下注到出场(DEC-212 入场 · DEC-213 出场 · 路径③)

| 数据 | 落哪 | 为什么 / 口径 |
|---|---|---|
| **点火时点 + 位置** `trigger_ledger.ignition_date / ignition_ref_price`(买腿武装时 `src/db/ignition.py` 从 `daily_quotes_qfq` 现算 · 驱动源 = 首板 / 放量突破 / 研究锚位到价 `anchor_reached`[DEC-229 ②] / 市场主线簇内强候选日 `mainline_member_surge`[DEC-234 A3];方向图新证据日 δ 与**催化落地日**(`candidate_pool.last_catalyst_at` 的语义是「系统对该票有活动」—— 庭 reject / hold 落库也刷它 · `#753` 2026-09-24 退出驱动)只并列落 `by_source`,不驱动) | `mechanical_checks.ignition` → 突破腿资格 / F0 `chase` 列 / strata `dist_ignition_bucket` | 🪦 夜里买入腿 2026-11-23 起已退役(DEC-338)⇒ 「买腿武装时现算」与突破腿资格这一路不再有新行(突破腿资格〔价 < MA20 · pre5 低于下限〕当时是 B 类默认先验);白天距点火读数由成员表「距点火位」出(§1.5.6 `line_member_tick`)· 距点火天数与离点火位是必答读数(庭 · 执行官五行),不默认否决、不降腿(DEC-298 · DEC-314 A-1 · 现行说法 `generated/RULES.md`)。🔴 口径:pre5 / pre20 / MA20 / 量比读**前复权 `close`**,点火位与现价比价读**原价 `close_raw`**;`ignition_ref_price` 非正 ⇒ NULL(降级不崩);全窗没有驱动源 ⇒ 距点火如实 None,不是 0 |
| **strata 三维** `decision_winrate_strata`(`pre5_bucket` / `pre20_bucket` / `dist_ignition_bucket` · `population` = `all` / `buy_side` 两面都存) | `winrate_strata`(按决策日 point-in-time)→ 周会表⑦ | 追高读数 / 距点火读数的常驻量尺,桶边界按板幅同一份常量(§3.1);输入缺 ⇒ 该维不点亮(「从没点过火」与「点过火已过月」是相反两桶)。读口必须显式选人群面 —— 证据见 §1.8 ⑦ |
| **ATR20 → 止损宽度 → 仓位** `daily_quotes_qfq` → `analytics.volatility.atr_pct` | `trade_plan_tools` 止损下限闸 · `position_sizing` 仓位分母 · `shortlist_daily.atr20_pct / stop_distance_pct` | **同一把尺子两个消费方**(DEC-193)⇒ 卡面算的仓位与预案真挂的止损天然自洽;必须前复权(DEC-212 §1.6),否则除权被当暴跌 · 🔴 DEC-341 起股数分母 = 灾难止损宽度(`volatility.disaster_width_pct` = max(2 × ATR20, 结构止损宽度 + 0.5 × ATR20) · 落腿 · 快核 · 执行官试算同一个取口 · `stop.two_kinds`) |
| **出场结构**(买入成交 ⇒ 同事务 `trade_plans(side='sell')`:A 兑现位 = 复核点〔`holding.realize_checkpoint`〕· B 止损 = DEC-341 起两条〔结构止损 + 灾难止损 · 次一交易日开盘起生效 · §1.5.7〕· 时间腿 C 随 DEC-314 A-7 撤,到期只进庭必办)`trade_plan_tools.build_exit_structure_on_fill` | `record_decision` execution 通道 + `record_execution` 两条写路 · 寿命 = `decisions.realize_deadline` · 🧷 加仓成交(出场结构已在):结构腿只收紧,灾难腿按加仓价单调上调(`_add_fill_stops` · 留痕 `mechanical_checks.raised_by_fill`)、名下没有活的可执行止损腿 ⇒ 同事务补挂两条(WO-CFIX 第 6 条) | DEC-213 §1.1:全史 executable 上行卖腿 0 条 ⇒ 到目标位从没有机械载体。🔴 兑现价**单键** `decisions.target_prices.realize_target`(买入落库时锁定;本周期上修 >0.5% 须显式 supersede 并记一次兑现失败)· 三件套全缺时读父裁决补,仍缺止损用最小纪律版 —— **永不因缺输入拒成交** |
| **残仓 trailing** `position_guard`(`max(峰 × (1 − k×ATR20%), 成本)` · 峰与 ATR 读前复权 · k 按 `realize_window_td`) | `trigger_ledger(armed_by='position_guard')` below 腿 · `retreat_log` | DEC-213 §1.3 **替代**了 15% 固定回撤 / MA20 / 浮盈阶梯(三者都是数周尺度,与 T≤10 错配);MA20 只进对照栏;除权检测 = 因子腿 ∪ 公告腿 |
| **T+1 份额** `holdings.sellable_shares_today`(`cost_basis_history` 今日买入条目) | 闸门 7 `_validate_t1_enforce` · 卡面「今日可卖 N 股」 | DEC-213 4.9:分母从整仓改成今日买入份额(DEC-074 不变);今日买入条目缺股数 ⇒ **fail-closed 整仓拦** |
| **出场质量** `exit_quality_daily`(开仓中每日一行 + 归档终态) | 证据包持仓段一行(`render_exit_quality_line` 单一生成口)· 周会表⑥ · 反思卖出臂第二判据 | 🔴 口径:capture / giveback 主口径取 **close 峰**(插针不算到过),high 口径并列 `meta.*_by_high`;`measurable=false` 带原因**不静默跳过**;`adj_factor` 缺 ⇒ `price_basis='raw'`。出场系数复核 = 周会每周念 capture / giveback 与 n(DEC-226 §5),不登记到期裁定 |
| **kill 条款三类**(`holding_thesis._RETIRED_CAPITAL_KILL_RE` 写侧硬拒资金型条款 · `kill_precheck` capital 型整类退役) | `upsert_holding_thesis` · `kill_precheck` | DEC-212 §1.2 / E-2:资金流不再是 kill 证据;闸门 19 = 「连续 2 日收盘破位」(锚 = 保护位[原价] · 缺回落 MA20[前复权]) |
| **反思词表 12 值** `reflections.FAILURE_PATTERNS` ↔ CHECK ↔ MCP Literal ↔ **MCP description** | `record_reflection` / `query_reflections` | 🔴 `Literal` 与 `description` 是两个面,**description 才是 LLM 真读的那一面**:0214 之后 Literal 全绿而五处 description 仍写旧值(PLAN 7.5) |
| **`playbook_outcomes.side`**(0213 · 回填按 `trigger_ledger.arm_side` / `trade_plans.side`) | 周会 KPI「advisory fired → 处置分布」按 side 分号 | 卖出腿 +5% 是「卖早了」,买入腿 +5% 是「买对了」—— tN **不在写入侧取反号**(会静默改旧列含义),分号归读方;旧行 NULL 见 §3.1 |
| **预案存活核** `plan_survival` 回执 + `direction_phase_leg_guard`(🪦 降腿作业 2026-11-23 已退场 · 夜里不再武装买入腿 · DEC-338 · `src/fetch/direction_phase_leg_guard.py:3`;模块只剩线状态纯函数与读口 —— 线状态对买入的作用改在快核于执行官下单那一刻按同一把尺判(DEC-341:派发确认 = 默认拦、可改判 · 待分流 = 必答不拦 · `phase.line_state` · `desk_floors.line_state_live`);下面 DEC-229 ~ DEC-312 的降腿句是那个作业的沿革) | 18:20 日报一行 · 撤销即时 F 卡 · 进庭必办 `event_inbox(plan_review)` → `query_pending_rulings` | DEC-211 §1.3:0-LLM 只撤三类硬事实;DEC-229 ①:D0「派发段禁新买」此前只管庭不管腿 —— 降级不是终态 · 🧷 **DEC-235(2026-09-24)**:存活核第四行 = 下单夜 `trade_plans.falsifier`(price 读 `daily_quotes.close` / leader_break 读 `limit_list_daily.limit_status` / cluster_count 读 `market_mainline_daily.n_up` · 数据日 ≥ 执行日)⇒ `survival_falsifier:<kind>`;🎯 方向级 `cycle_phase` 不再降腿(DEC-237 ③)· 留痕带 `cluster_id` · 作战台 `distribution:<cluster_id>` 写口硬核整数 id 在近 7 日主线表 · 🔴 **DEC-312(2026-10-28)**:降腿判据 = 线状态三态(`split_states` · 读数 `build_line_days`:`market_mainline_daily` 涨停行 + `limit_list_daily` Z / D 行 + 昨日本线涨停今日行情 · 线待分流 / 派发确认两态都降;再吸筹不自动升回)· `#873` 日线最高触涨停价而收盘未封同样算炸板(问财 Z 池漏行也认 · 炸板**率**读数仍用 Z 池,环境档阈值按它标定)|

### 1.5.4 · 运维日报面(路径④ · 18:20)

> 🔴 **DEC-258(2026-10-02)两处新读数**:① 账本 `night_chain_runs` 加 `runner`(cowork / claude_code · 0278 · 存量回填 cowork)与两值 verdict `skipped_limit`(调度器并发上限跳过 · 合法)/ `voided_carrier_incident`(载体事故人工终态);周表 `night_chain_week-latest.md` 加「载体」列,周会出勤表按它念。② 日报【技能插件】段换靶:三方 = git 源 ↔ `cowork-marketplace` 插件目录 ↔ `~/.claude/plugins` 已装缓存(Claude Code 定时会话真读的那份),两半分开报(重建 / 更新)。期望槽与 enabled 的数据流:`config/schedule_expected.yaml`(cron)→ `task_runner_registry`(两套注册表 enabled / lastRunAt / recordedSkips)→ `night_chain_status` / 看门狗 / 对账。

| 数据 | 落哪 | 为什么 / 口径 |
|---|---|---|
| **MCP 工具真调健康** `mcp_tool_probe_log`(`mcp_tool_probe`) | 18:20 日报一段 | 🔴 它记「**工具调不调得通**」,不是「数据对不对」(后者是 `verify_data_contracts` / `constants_job` 的活;`health_ping` 只测 server 起没起)。`last_ok_at` 只在 ok 时前进 ⇒「坏了多久」只有这一列答得了;`consecutive_broken` 分开「抖了一下」与「真断了」;三态里 **`skipped` 在任何读方都不许渲染成 `ok`** |
| **字段质量层 + 契约四问** `data_quality_tier`(`src/core/quality_tier.py` 为真相 · 表是落库镜像) | 日报「L3 单独作闸」清单 | 那里的 L1/L2/L3 与本文件「规则文本层」的 L1/L2/L3 **不是同一义**(§1.8 之后那一节) |
| **告警两维台账** `alert_history.priority`(0160)· 读口 `query_pushed_cards` | `ops_digest.read_alerts` 同读 urgency + priority | 颜色 = urgency · 前缀 = priority,台账只存一维会与卡面相反;`alert_history` 为何不是基础设施见 §2 |
| **当日关键列非空率** `_check_critical_column_nulls`(声明面 `CRITICAL_COLUMN_FILL`) | 日报 urgent 段 | 「行在、值空」的机器面(§1.8 ①);⚠️ `daily_basic_daily.pe_ttm` 刻意不放 —— 非空率基线随来源变(tushare 亏损股存空 / iFinD 存负),历史统一前任何固定线都会在某一段假红 |
| **保护位退让型再到价** `trigger_ledger.mechanical_checks.retreat_refire` · **07:25 机械放行档回执**(🪦 夜里买单的放行档 2026-11-23 起已退役 · DEC-338) | 日报各一段(无则不印 · 放行档三档盖不全升 urgent) | DEC-213 §6 附 / `#340`:同周期线退让后再穿过不单推卡 = 载体合并不是静默;`#333`:验收自动发生,不等人到缺席日翻 JSON |
| **断流可见性**:`ops_pause(declared_by='quota_parser')` · `STALE_SUMMARY` · `scheduler_restart_in_window` | 日报「人为暂停」/「夜链时钟对账」段 · 卡面停摆横幅 | PLAN Phase 8:断流是周期天气,让它可见 / 可补 / 不误报 |
| **组合 β + 敞口**(`daily_quotes` × `benchmark_quotes` 60d 现算) | 日报 hedge 段 | 对冲手数公式的两个入参,首算前全史从没被算过;固定权重口径 = 「今天这个组合」的敏感度 |
| **终稿 → 一张摘要卡 + 云盘网页 + 次日归档** `src/feishu/final_render` · 网页骨架 `final_pages*`(五类各一套 · 页上数字由 `final_pages_data.gather` 从 PG 读 · 推送器只给 `final_render.DASHBOARD_LIVE` 名单里的任务读库)| 飞书卡(「看全文」打开云盘网页 · 上传不成 ⇒ 网页附件兜底)· `archived/<YYYY-MM>/` | 卡有 30KB 上限而终稿几万字 ⇒ 摘要卡 + 全文网页成对到达。页上的数**只从 PG 读**(`final_pages_data` 各读段 · 作战台数据层 `dash_endgame_data` 模块头逐格写 表.列 与截点 · 缺值印「—」· 不印置信度)⇒ 正文是 LLM 写的数、页上是账本数,两者并排,对不上一眼看得见 —— DEC-255 上线当晚实证:周会终稿「合计 ≈ N」,而它自己列的三行权重合计 N(`holdings_eod_snapshot` 同值 · 周会 spec 已改为合计读 `query_exposure_series`,不手加)· 某一段读挂只少那一段并在页尾写明,不丢正文 |

### 1.5.5 · 作战计划与盘中执行官(DEC-283 · 2026-10-11 · 迁移 0292 · 路径③ 新面)

> 一天怎么用这些表 → [`MAP-DECISION.md`](MAP-DECISION.md) §3.6 / §3.7;交接语义 → `HANDOFF_SEMANTICS.md` §3.39。环境档机器锚 `env_gear_daily` 在 §1.5.1(它是证据包的读物)。

| 数据 | 落哪 | 为什么 / 口径 |
|---|---|---|
| **全市场集合竞价存档**(2026-11-01)`auction_snapshot_daily`:09:26 `auction_archiver` 存覆盖集(约 320 只 · 带价 · 撤单率)+ 15:40 `auction_history` 问财补其余全市场(`source='wencai_hist'` · 只有额与涨幅 · 真实存档优先)| 读方 `desk_jobs.auction_panorama` 本票历史分位(≥20 日才算 · 第一次上清单的票也有历史)· 证据包按码读 | 问财不占数据池 · 对账 10-29 / 10-15 各 318 只额相差 >1% 为 0 |
| **作战计划** `battle_plan_daily`(交易日主键 `plan_date` · 写方 MCP `record_battle_plan`〔只认 `task_id='daily_council'` · 夜庭段 B 收尾 · 覆盖写版本 +1〕+ `desk_act(op='set_gear')` 追加盘中改档日志 · 开盘锁放行记录 `ice_lock` 由读数作业写)· 🔴 DEC-338 起只装 **环境档各列 · 持仓剧本 `holdings_scripts` · 账户回撤格 `portfolio_line`**(DEC-341 起环境档 = 顺势账的预算表 · 持仓剧本 = 次日预期表三支 + 两种止损);🪦 恐慌腿(旧叫法 · 夜里那条买单)`panic_legs`(迁移 0341 那一列)DEC-341 起进停收入参、列照写空数组(`src/db/battle_plan.py:255` · 恐慌日的宽基由执行官当天尾盘买 · `etf.beta_rebound`);打法表不住这一行(住 `playbook_versions` · §1.5.7);`items` · `lines` · `emergent` · `pick_skips` · `demoted` 等已退役入参停收停写(落空值 · 列留作历史 · contract 迁移另批)· 清单剧本镜像进 `trade_plans.playbook` 那一条随清单退 | 快核(有效档 `gear_effective` · 计划行缺 ⇒ 取机器锚 `env_gear_daily.machine_gear` · 来历进 `gear_source` · 档位只拦顺势账的买入 · DEC-341)· 三份就绪包首屏 · 作战台 · 段 C 复盘 —— 读口一处 MCP `query_battle_plan`(`ledger_read` · 档位三层 · 持仓剧本 · 底线现状 · 待裁到价 · 指令账 · 竞价全景 · `court_day` / `version`;DEC-341 加块 `playbook` · `conditions` · `initiative` · `catalyst_disposals` · `user_hints` · `fact_disputes` · `rejections` · 原 `panic_legs` 块恒空) | 夜里不出任何买入决定(`plan.base_map`);写口机械核 环境档一档 + ≥2 条理由 / 持仓剧本缺一只拒;停收入参(含 `panic_legs`)传了真值整单拒收;🔴 **没有当日行 ≠ 买入一律拒**:有效档回退机器锚,两样都读不到才是未知态 ⇒ 买入拒(卖出照常 · `night.missing_forms`) |
| **盘中环境状态** `env_intraday_state`(交易日一行 · 写方 `intraday_readings_job` 每 5 分钟〔`env_gear_live.update_quick_gate` · 与夜里同一信号函数 · 放行 `desk_act.loss_gate_tick` → `env_gear_store.release_loss_gate`〕+ `auction_panorama` 09:25:40〔竞价全景摘要 · 只印读数 · 开盘锁着写明最早 09:40 放 · 逐只行另落 `intraday_analysis(task_id='auction_panorama')`〕)| 快核(市场亏钱闸盘中锁 · 开盘锁的放行记录)· `query_battle_plan().floors.loss_gate_text` / `auction` · 作战台 09:26 开盘指令表 | 🔴 **市场亏钱闸**(2026-11-16 R1 · `env.loss_gate`):盘中锁 = 某一拍亏钱信号 ≥3 ⇒ **锁存**(不改档);锁着(盘中锁 ∨ 开盘锁未放)时相邻两拍五个亏钱信号都是 0 个且读数无缺 ⇒ 机器放(`quick_gate_hit` 改 false · 记录追加进 `quick_gate_readings.releases` · 开盘锁的放行也记这里 `open_lock=true`),再 ≥3 再锁(`quick_gate_at` 改记这一次的时刻);09:45 后仍无当日行 ⇒ 盘中锁按未知(买入侧拒 · `desk_floors.QUICK_GATE_EXPECT_HHMM`);开盘锁 = 昨日收盘亏钱信号 ≥3 ⇒ 今日新开默认锁,竞价不放行 |
| **到价待判** `desk_arrival_pending`(写方 `src/core/arrival_router.py::route_card` · 三条到价路径共用 · 每次到价一行 + `alert_history` 一行〔红线 9:到价一律进台账〕· `status='awaiting_ai'` → 看 / 裁定 / 超时 · 五态见本表「到价两段窗」行)| `desk_arrival_timeouts`(每 15 秒 · 第一段 90 秒或「看」窗到期仍未裁 ⇒ 卖出腿机器照腿办(止损类代卖 · 复核点兜底卖三分之一)· DEC-332 · DEC-334 · DEC-341 · 到期之后的回答落回 `facts.late_answers`(DEC-337 R3 ②))· `scripts/desk/desk_events.py`(有待判 ⇒ 轮询降到 5 秒 · 事件 `desk_arrival` 唤醒执行官)· `desk_act(op='arrival_verdict')` / `record_decision(arrival_id=…)` 结行 | 只收**卖出腿**(DEC-332 起含止损 · 规则 `arrival.ai_first`:复核点 · 结构止损 · 灾难止损 · 证伪 · 庭写死的卖出档 · 14:48 尾盘腿 · 浮盈保护 · 隔夜低开离场腿);买入腿到价只推信息卡、不进这张表(DEC-338 · `src/core/arrival_router.py:749`);灾难止损那一行执行官只能提前卖、不能裁暂不卖或看,窗过机器全清(DEC-341 · `stop.two_kinds`)—— 结行只认卖完且不挂高于现价的卖单(先卖一部分 / 挂高价限价单 ⇒ 不结行、窗到机器照腿清剩下的 · `desk_act.disaster_arrival_close_problem` · 事实追加 `facts.disaster_not_closed`);止损腿到价以扫描那一拍的价为准,派发时不拿新报价重核(腿上非价格条款没过 ⇒ 不开火、腿保持在位 · 台账记 `stop_cond_hold` · `trigger_scan_job._dispatch_verdict`);推卡节流只管推不推飞书卡,到价行照写(同票同型同价一小时内第二次开火照样交裁、窗到照代卖 · `trigger_scan_job._throttled_send`);复核点没裁机器兜底卖持仓的三分之一(`holding.realize_checkpoint`);计时按**每次到价**,不按会话心跳(判活测不出「活着但在忙」);开关 `config/desk_guards.yaml routes.ai_first=false` ⇒ 全部直推(应急) |
| **指令账** `desk_directives` + 视图 `v_desk_directive_ledger`(× `decisions`)· 写方 `record_decision`(执行官指令落库后 · 送达时刻 · 快核结果)+ `desk_act(op='directive_response')`(用户回应:照做 / 否决 / 未回)| 段 C 当晚逐条复盘 · 周会(略)记账 · 快核现金占用(当日已发未回应未成交的买入指令金额)· `query_battle_plan().directives` | 不是第四条账:指令本身是 `decisions` 的行(带 `playbook_ref` · `reason_class`),这张薄表只记「送到没有 · 快核怎么判 ·用户怎么回」;**聊天口头指令不进账 = 不算指令** |
| **标准基率** MCP `query_form_base_rate`(DEC-309 · 2026-10-27 · 只读 · `src/db/form_base_rate.py` 取数 × `src/analytics/base_rate.py` 统计)· 读 `daily_quotes`(前复权 · 2024-01 起)× `limit_list_daily`(D 封板 · D−1 连板 / 跌停 · D−2 连板)× `stock_consensus_daily`(形态)× 事件反应日(`event` · 2026-10-28 #1020:`financial_statements` 财报最早公告日 · `earnings_forecast` 预告类型 / 区间 2026-06 起 · `company_announcement` 监管工作函 2026-08-24 起 ⇒ 后两类样本短、工具亮 `small_sample`)· 聚合在 SQL 端(只回按信号日的几百行)· 一次约 15~60 秒 · 同条件当日缓存 | 庭 / 研判场 / 作战台 / 投研对话的同形态 / 入场腿 / 次日分布基率**只认它**(`adhoc_readonly_sql` 算的不作依据);执行官盘中买单把它的 `card_line` 抄进 `desk_directives.price_trace.next_day_plan.base_rate`(写口核两个锚)⇒ 指令卡「🌙 次日预期表」行(复核点 · 次日低开离场 · 三支 · `src/db/desk_act.py:2550`;DEC-338 起没有清单,原「非清单」限定随之退);同一 `next_day_plan.gap_stop_pct` 由 19:05 `overnight_guard` 挂次日竞价离场腿。口径:独立单位 = 信号日 · T+3 / T+5 扣持有期重叠的校正 t · 有效样本 <10 只报方向 · 入场 = D 收盘近似 |
| **周会读数正式读口** MCP `query_weekly_readings(kind=…)`(ledger-read · DEC-334 §6 · DEC-335 D7 · 台账 #1164 · 2026-11-12 · 只读 0-LLM · `src/db/weekly_readings.py`)· 读 `desk_directives`(成交价 · 成交时刻)· `desk_arrival_pending`(`facts.auto_sell` · 暂不卖再交链)· `desk_pass_ledger`(尾盘没买 `tail#`)· `battle_plan_daily` · `intraday_bars_daily`(1 分钟线:事件那一分钟 / 成交后 30 分钟)· `daily_quotes` · `etf_daily_quotes`(ETF 场内收盘)· `stk_limit_daily`(那一刻在涨停价 = 买不进)· `env_gear_daily` · `benchmark_quotes`(中证1000)· `account_equity_daily` · `v_holding_origin` / `holding_cycles`(现查 @2026-11-12 模块 SQL) | 周会 `weekly_review` §2b(账户归因 · 环境档检验 · 冰点修复抬档日)与 §3(机器代卖与暂不卖后再交 · 机会账 · 入场类别 · 读数用没用账 · 底图覆盖率 · 宽线 ETF 腿;原「清单票等到确认买入对等到尾盘没买」一组已退役 · DEC-338)· ⚠️ DEC-341 机会账扩成七类之后 `kind='opportunity'` 把七类混在一起数(`weekly_readings.py:1383` · 包 E2 第二段改 · 周会规格暂改读证据包两页与真表按周合计)· 九个 `kind`(2026-11-23 W8 换尺后 · `src/db/weekly_readings.py` `KINDS`):`attribution / gear_check / auto_sell / ice_fast_lane / etf_line / opportunity / entry_classes / reading_usage / base_map`(原 `list_buy_groups` 与 `cluster_seats` 两个 kind 已退役 · DEC-338) | 取代周会照抄长 SQL 现算(口径散在规格散文里、抄一遍漂一次 · inner join 把读不到的格静默丢成 0);同一口径只此一处,返回带样本量 n 与口径一句,读不到返回 None 并写原因;基价 = 买得到 / 卖得到那一刻的价(有成交用成交价 · 放过 / 暂不卖用事件那一分钟的价 · 次日 / 持有窗 = 该码自己行情行序第 1 / 第 5 个交易日收盘);ETF 收盘读场内成交价,不用 `etf_fund_daily` 单位净值(只取名称);只念不裁(DEC-226);§2b ③ 竞价低开卖出读数不在这里,周会仍现算 |
| 🪦 **梯队与转正条件 · 停写 · DEC-338 梯队退场**(原 DEC-289 W17 · DEC-299 · 2026-10-20 · 🔴 DEC-303 B3:区间 / 强度两路径 · 截止 max(by, 14:30) · 线家数当天峰值存分钟盯盘摘要行 `analysis_layer.line_up_peak` · 事件带 `path`)`battle_plan_daily.lines[].bench[].script.conversion` 文字 + `conversion_rule` 机器可判 · `lines[].off_main` 主攻线外可转正组(额度 `OFF_MAIN_QUOTA` = 1)| 写口 MCP `record_battle_plan(lines=…)`(🔴 10-16 ~ 10-19 工具签名缺参、梯队静默丢失 · #981 · 端到端测试钉生产入口)· 读方:执行官父项 `desk_act.bench_member_for_decision` · 分钟盯盘 `minute_watch` 判 `conversion_rule` ⇒ `bench_ready:met` 事件 · 作战面卡印梯队 ⏰ · 08:50 夜链卡「有主攻却无梯队」即红 · 转正账 `query_conversion_ledger`(只读拼 · 周会念) |
| **作战台身份读数**(#983 · 2026-10-20)`stock_game_state_daily.quant_participation`(盘中量化交易活跃度 · 分钟形态)+ 当日全宇宙分位 · `chip_persona_daily`(主体画像 · 其 `quant` 是量化**持仓 / 控盘**分,与前者不是一回事)× `forward_calibration_daily`(persona_label · T+5 · 2026-10-20 迁移 0312 起徽章三栏:全期 · 近 20 / 60 日 · 同市况〔强 / 震荡 / 弱 = 前 20 日全市场等权累计涨跌三分位〕× 均值 / 中位 / 右尾 · 近期 / 同市况栏只看方向、和全样本冲突时以全样本校正 t 为准 · DEC-309)· `margin_detail_daily`(融资余额 Δ1d / Δ5d · 比博弈表融资列新一天)· T-1 主动买卖差〔内外盘〕两半(全天 = tushare `tdx_stock_daily` 外盘 − 内盘 × 100 × 均价 · 尾盘 30 分 = `large_order_flow_5m` 14:30 起 · 2026-11-06 换源)· `exit_quality_daily`(持仓本周期浮盈浮亏回吐)| 快审包 `query_quick_review` money 段 · 就绪包「博弈价位」行尾 · 分档日频净额(`l2_flow` 小+中 vs 大+特大)两侧严格镜像 ⇒ 只算一条证据(读法注在快审包 `notes`) |
| 🪦 **清单外凭据** `desk_directives.user_ack`(DEC-287 D-2 · 0297)| **停写**:DEC-289 P8 起 `reason_class='offlist_approved'` 被闸门 21 拒收,清单外的机会改走线级授权表(`initiative_kind` 落 `desk_directives` · 新主线首笔 `line_new_first`)—— 🪦 那一代也随 DEC-338 退了:买入只走白天 `desk_entry` 五行(`desk.buy_five_lines`)| 列只剩历史行(零读方是预期);更早的 6 位拍板码表已随 DEC-315 迁移 0320 删(删前导出 JSON 到 `var/backups/`);`normalize_user_ack` 已删 |
| **日终权益** `account_equity_daily`(写方 `account_equity_eod` 15:45 + `account_equity_late_refresh` 收盘后补录即重算(审计 F20)· 现金 + Σ股数 × 当日收盘价 · 当日本金流另记一列 · 缺收盘价退持仓表现价并带 `error`)| 快核停手线(`desk_floors.equity_baselines`:昨收权益 · 上周最后交易日收盘权益 · 其间本金流)· 周会 | 当日亏损 = (盘中权益 − 昨收权益 − 今日本金流)÷ 昨收权益;本周 = 对上周末收盘权益、剔本金流;🔴 只对「当日收盘后、次日开盘前」有效(用此刻现金与持仓),**历史日不能用它回补**;昨收行缺 ⇒ 停手线判不出 ⇒ 快核未知态拒买 |
| 🪦 **作战清单口径 · `items` 停收停写 · DEC-338**(原 DEC-287 C-1 · 2026-10-14)`battle_plan_daily.items`(= 当晚**全部**买单按优先序 · 同线 ≤ `SAME_LINE_MAX`=2 · `leader_first` 排前 · `strongest_pick` / `why_not_strongest`)· `demoted` 列改存 `not_carried` 在途单(买腿降 advisory · 留痕 `NOT_CARRIED_KEY` · 续列复原)| 写口 `validate_items_shape` / `_missing_buy_errs`(缺一张拒 · 分母 = 同码最新一行)· `battle_plan_snapshot` · 执行官 · 段 C | 「清单外」集合不存在:不买就对同票再写 observe / reject(回执 `superseded_buys`);`EXECUTABLE_ARMED_CAP` 12 退役 —— 当时可买面由清单 + 快核守;DEC-338 起没有清单,买入由执行官五行 + 快核(`desk.full_discretion`)· 接缝 `HANDOFF_SEMANTICS` 已退役交接边节 |
| **执行官指令依据类**(DEC-287 D-1 · 0297)`desk_directives.basis_kind / basis_readings / hard_condition / timing_only / response_scope`| 写口 `desk_act.validate_directive_basis`(hard_clause 只配剧本条款 ∧ observed 对照快核 `price_now / day_low / day_high` · discretion 四样含数字 / 时点 · reading_shift ≥ `READING_SHIFT_MIN`〔现 1〕条时间戳 · DEC-289 P8)· H-3 `h3_verdict` / `vetoed_all_reduce_today` · `v_desk_directive_ledger` · 段 C 打分 | 快核 facts 键 `system_pct / user_pct / system_cap_pct`(DEC-287 H-2 当年的分开算口径 · 🔴 DEC-332 起全部持仓同一种仓:档位对全部持仓 + 在途买入 + 本单 · 这三键随 P5a 退役或改义,以合入后代码为准)· `price_now / day_low / day_high`;盘面读不到 ⇒ 硬条款 `market_checked=False` 不拦卖出(R6)|
| **到价两段窗**(DEC-287 D-5 · 0297)`desk_arrival_pending.status` 五态 awaiting_ai / watching / ai_resolved / timeout_pushed / expired · `watch_until`| `arrival_router.push_timeouts`(到期卖出腿先处理 ⇒ 机器照腿办〔止损类代卖 · 复核点兜底卖三分之一〕+ P0 卡;买入侧只剩 DEC-338 之前的遗留行 ⇒ 推到价信息卡一次、不成交 · `src/core/arrival_router.py:1293`)· `desk_events`(`WATCH_DUE #id` 提前 30 秒)· 面板 / 段 C / `query_battle_plan.arrivals` | `wait` 退役;看 ≤ `WATCH_MAX_MIN`=5,引带 HH:MM 放弃条款且未到点可看到该时点(≤60)· 腿不消耗 · 每次到价只看一次 |
| **飞书三档路由**(DEC-287 G-1 · 0301)`alert_history.delivery_status` +`routed_panel` / `routed_file` · 词表 `src/feishu/tiers.py`(未登记 = phone)| 手机 = 作战面 / 首屏 / 指令卡 / 保护腿 / 收盘一页 / 庭结论 / P0;面板 = 盘中事实 / 到价待判 / 裁定 / 锚位到价 / 行动面 / 影子T(面板「盘中事件」区 + 事件流);文件 = 日报 / 遥测 / 对账 / 夜链状态 / IPO / 四任务终稿全文 | 换载体不砍数量(红线 9):每张照落台账;送达判据一律 `tiers.delivered_ok` / `attempts_today`;0301 未迁回落 `digest_only` 行不丢 |
| **三张新手机卡 + P0**(DEC-287 L-5 / G-1 ①)`battle_face:<日>:(sentinel\|mech)` · `mainline_headline:<庭日>` · `council_headline:<庭日>` · `close_page:<日>`(15:10 job)· `p0_now:<类>:<日>`(每 30 分钟 · 类见 `p0_now.scan`)| 写方 `src/fetch/desk_face_cards.py`(推送器终稿 DONE 时 / 09:00 哨兵缺席机械版兜底)· `src/fetch/p0_now.py`;终稿首屏契约 `src/feishu/headline.py`(`## 首屏` 三槽 · `PORTFOLIO_LINE:`)| 首屏只写判断,数字一律机器从 PG 印;首屏缺 ⇒ 机械骨架 + 「终稿未写 ## 首屏」不退回前 6 行;研判场 / 庭 / 哨兵三份终稿已带 `## 首屏`(现查庭日 10-13 三份各 1 处 @2026-10-14),其 HTML 跟在各自手机卡后发附件(`cowork_outputs_pusher.HEADLINE_HTML_TASKS`) |
| **盘中读数段 + 投资读数文件**(DEC-287 F-1 / F-2 / L-8)`tactic_digest.readings_block`(#901 四样读数键 = W1-A discretion 四样 · 竞价额占昨日全天成交 · #902~#910 指针)· `intraday_readings_5min` +`committee_native / total_bid_vol / total_ask_vol`(0303 · 同一次十档调用多带)· `var/outputs/invest_readings-<日>.md`(18:20 日报投资读数段整段移出 + 指针摘要带 urgent · 交易日 22:54 `invest_readings_after_nav` 在净值快照 22:52 落当天那一行后用同一个组行写件函数 `ops_digest.write_invest_readings_file` 重出一次〔件头一句「22:5x 净值快照落库后重出」〕· 18:20 那一版回撤是上一交易日 ⇒ 那一行行尾 ⚠️ · 净值快照没落 ⇒ 不重出 · 第二轮 R13)| 三份就绪包 + 巡检 `READINGS ` 行(执行官裁量依据 · 读数不是闸)· 投资读数文件的读方 = 庭段 A 第 0 格(账户回撤 · L-8)+ 周会(两份 spec 已接 · 现查 grep `invest_readings` @2026-10-14)| 两源对照 `two_source_parity`(`#917` 大单对同号 60~61% = 两套口径常态读数);委比分母是全量委托不是十档(`#900` 真因);集中度判不了 ⇒ 日报拉红 + 作战面「要你先定」不丢 |
| **快核拒绝留痕** `desk_quick_check_rejections`(W1-E E.5 · 迁移 0304 · 2026-10-14)| `query_battle_plan.rejections`(当日 · 执行官开场「今天哪条底线在拦」)· `constant_registry` `quick_check.SYSTEM_NEW_CAP`(常量已随 DEC-332 ③ 退役)探针(近 14 日 · 按 (日 · 码 · 动作) 去重计条)· 周会「哪条底线拦得最多」| 被本地 0-LLM 快核拒的 AI 买入指令一次一行(此前不落任何表 ⇒ 「gear_cap 占比」结构上算不出);`reasons` = 快核 fails `[{key, msg}]` · `facts` 原样 · `pct` = intent **增量**权重;写方 `record_decision._desk_quick_check` 用独立 autocommit 连接(拒收走 ValueError ⇒ 主事务整个回滚);同一指令反复被拒各落一行(不幂等 · 读方去重);**不进证据包**(执行官走 MCP 读)|
| **板块吸筹页** `sector_accumulation_daily`(W1-F M-3 · 迁移 0305 · 2026-10-14)| 证据包「板块吸筹页」(主线页之后 · 前 20 · 只印不排)· 三份就绪包段「板块吸筹 · 昨日 EOD」(前 10)· 研判场结论首屏卡机械骨架前 5 行 · ICR Phase 0 | 每个同花顺板块 × 交易日:雷达态 + 连续天数 · 成员 `accumulate_sig` 占比 · 主力净买 vs 涨幅(区间按 `snapshot_date` 自己累加)· 融资 / 户数 / ETF / 公募超配 / 大宗 / 热词 / 人气 · 当日 / 5 / 10 / 20 日窗;吸筹态 = 20 日净流入同类分位 ≥0.70 ∧ 涨幅分位 ≤0.50 ∧ 雷达非点火非流出;**回放 06-04~10-13 命中 6.0% vs 基率 9.8% ⇒ 只印不排**(研究层方向线索 · 不是下注口径)· 20:06 job · 按日整写 · 18:20 运维日报【板块吸筹页】一行(W2-1 · 文件档) |
| **三套分类对照表** `sector_taxonomy_map`(W1-F M-2 · 迁移 0305)| 证据包主线页「裁对照」块 · 雷达 / 主线表 / 方向图同一个对照名(`display_name_map`)· 吸筹页公募超配列 | 一行一个同花顺板块锚(881/884/885/886)→ 申万一级 / 二级 · 通达信板块 · 方向图 `direction_key` · 重叠 ≥60% 自动对上,否则待裁(研判场当晚 `rule_sector_taxonomy` 裁)· 17:20 job · 首算 锚 736 · 自动 338 · 待裁 398 · 一对多 52 · 18:20 运维日报【板块对照表】一行(W2-1 · 文件档) |
| **主驱动板块** `stock_main_driver_daily`(DEC-289 W1 · 迁移 0308 · 20:05 / 21:15 写)| 证据包「主驱动 · 敞口组」页(持仓 + 今晚候选)· 作战计划首屏「敞口组」· 快核 facts 与指令卡敞口行 · `line_key` 同一线并线(逐对 `same_driver`)· 执行官快审包 `driver` 段 · 18:20 日报一行 · 夜就绪 warnings | 票近 20 交易日与哪个同花顺板块联动最紧(ρ / β · 涨停原因优先)· **只印不拦**;「主驱动相同」必须用 `same_driver`(同码 ∨ 互在近义集),别只比 `driver_code`;读口缺行现算不写库(标「现算」)|
| **主驱动板块态** `driver_board_lifecycle_daily`(DEC-292 · 迁移 0309 · 交易日 20:03 写)| 证据包主驱动行「板块态」· 执行官快审 `line_state` · `record_decision` 推翻单 `override_basis.machine_line_state` · 持仓法庭必办项 `driver_weak_break`(queue)· 环节谱小样本环节的成员行 · 夜就绪 warnings | 每个可当主驱动的同花顺板块 × 交易日:情绪轴 × 趋势轴确认态与显示态(与环节谱同一套纯函数)· `weak` = 下行 ∨ 退潮 ∨ 沉寂 · `wide` = 成员 >250 只当背景 · 读口 `src/db/board_lifecycle.py`;无明确驱动的个股行情票没有板块态;普跌期弱占比很高(10-15 / 10-16 试算 82% / 92%)|
| **结构价(夜价 ‖ 现价)** `stock_structure_price`(DEC-289 W21 · 迁移 0308 · 20:06 夜价 / 盘中每 5 分钟现价)| 执行官快审包 `price` 段 · 写口价位留痕 `desk_directives.price_trace.live` · 指令卡「夜价买点 ‖ 现结构价」行 · 线脉搏排名 · 夜就绪 warnings | 甜点 / 确认与 `research_layer_fill` 同一公式;盘中按当日读数(均价 · 开盘 · 封板价 · 今低)重算;止损锚候选标「几个 ATR · 是否窄于 A 类下限」只印 |
| **线脉搏** `intraday_analysis(task_id='line_pulse')`(DEC-289 W18 · 每 5 分钟 · 状态变了才落事件行)+ **放过账** `desk_pass_ledger`(W20 · 迁移 0308)| `scripts/desk/desk_events.py` 读成 `LINE_PULSE <线> <态>` 唤醒执行官 · 执行官 `desk_act(op='pass')` 写 explained · 机器写 unexplained · 段 C / 周会放过账反事实 | 线 = 盘中涨停池里认出的线(线的集合与家数读 `line_tick_5min` · DEC-338;原「授权线(`battle_plan_daily.lines`)∪ 盘中新线」的说法已退役);判据 `PULSE_*` 五件在 `constant_registry`;不推飞书、不产判断 · 🔴 DEC-303:每轮摘要 `data_layer.lines[*]` 带 `n_up` / `n_z`(线内封板 / 炸板家数 · `n_codes` 是成员数)⇐ 原宽线 ETF 腿读它判本线封板家数(🪦 DEC-341 起「封板 ≥10 家 ∧ 14:30 之后」两条门槛退成背景读数 · 行业 ETF 三本账都可用 · `etf.wide_line_leg`);授权线封板首次过庭写门槛 ⇒ `confirm` 事件(🪦 这一路 2026-11-23 起已退役 · DEC-338 · `data_layer.front` 未封前排 + 意图卡一句 · `expand_codes` 扩容名单 ⇐ 读数作业 / 分钟盯盘 / 战术事件 / 写口授权线归属读它 · 确认后每拍新封 / 新炸的成员增量并入、`expand_added` 记哪拍加了谁 · 封顶 30);14:45 起核尾盘必答 ⇒ 放过账 `tail#日期:码` unexplained |
| **宽基脉搏** `intraday_analysis(task_id='broad_pulse')`(`#948` · 2026-10-16 · 交易时段每分钟 · 摘要每拍一行 · 状态变了才落事件行)| `scripts/desk/desk_events.py` 读成 `BROAD_PULSE <态>` 唤醒执行官 · `tactic_digest.broad_line` 进 PATROL `READINGS` 行「宽基」段与三份就绪包 · 执行官 `query_intraday(task_id='broad_pulse', category='summary')` 读分钟路径 | 篮子 = 国家队七只(`config/etf_index_map.yaml` national_team · 与博弈表国家队格同一份)· 量能倍数 = 两拍累计额之差 ÷ `intraday_bars_daily` 20 日同时段均值(该表 ETF 名单 `instrument_kind.ETF_CODES` 同批 +4)· 沪深300 拐点 / 翻红翻绿 · 护盘读数 = `market_fuse.judge_rescue` 14:30 后滚动(14:33 D 卡不变)· 次日确认读七只净申赎(`etf_fund_daily` · 与国家队格同口径);判据 `broad_pulse.*` 在 `constant_registry`;只印读数不进闸、不推飞书 |
| **钱的结构一行 · 恐慌格 · 高隐波**(DEC-323 · 2026-11-01) | `src/fetch/money_structure.py` 读 `etf_fund_daily` · `index_option_iv_daily` · `benchmark_quotes` · 融资 | 证据包市场段 · 恐慌日的宽基核「上一交易日恐慌格」那一支(`battle_plan.beta_rebound_panic_errs` → `money_structure.panic_reading` · 当天那一拍读 14:40 事实行 · §1.5.7 · `etf.beta_rebound`);门槛按滚动口径(`panic_grid.*` · 读不到用写死值并印出处);只印不进闸 |
| **自动补数 · 重置后补缺**(设计稿 A8 / A9)| `config/auto_refill.yaml` 21:50 判红后重取并重算下游 · `post_quota_reset` 周一 00:03 补上周烧穿的估值、概念成交额、指数分钟线 | 下游读到的是补过的数;周一 00:03 晚于夜链起跑,当夜证据包读不到那次补的数 |
| **板块成交额 · 通达信主力净额的缺口**(DEC-323 J)| tushare 板块行不给成交额 ⇒ `vol × 100 × avg_price`;通达信隔天缺 `bm_net` ⇒ `bm_ratio × amount ÷ 100`(现查 @2026-11-01 相关 1.0)| 仍缺印「—」,不印 0 |
| **两融沪市先到**(DEC-323 H)| 沪市 T+1 07:40 发(周五的周日就有 · 上交所 xls 文件头)· 深市到下个交易日才发(官网 10-30 空 · 10-29 有 · 现查 @2026-11-01)· `margin_first_ready` 每 15 分钟自量,结果进日报额度段 | 全市场读数只认两所都到的日子(`margin_delta_pct` · 板块页 `_margin` · 市场格);钱的结构行另印沪市当日与估算深市,标估算 |
| **ETF 日线** `etf_daily_quotes`(DEC-323) | tushare `fund_daily` 全量 · 18:30 / 21:30 · 回填 2024-01 起 · 涨跌停价写这里不写 `stk_limit_daily` | 恐慌日宽基(恐慌半仓)的 ATR 与成交读价(`board_rules.quote_table`) |
| **指数期权隐波** `index_option_iv_daily`(DEC-323) | `src/fetch/index_option_iv.py` 19:25 / 21:25 · 平值隐波 + 60 日 z | 恐慌格 · 高隐波提示 |
| **公告事件历史** `announcement_event_history`(`#1022` · 2026-11-01) | 巨潮 20:50 回看 7 天 · 全市场控股股东增持四段与终止定增 · 2024-01 起 · `company_announcement` 只抓在看的票且 2026-08-24 才起才单立 | 基率工具 `query_form_base_rate(event=holder_buy_plan …)`;巨潮无时刻 ⇒ 反应日 = 不早于披露日的第一个交易日 |
| 🪦 **主攻线与梯队 · `lines` 停收停写 · DEC-338**(明日主攻改成线卡判断栏的 `attack` 标记)`battle_plan_daily.lines`(DEC-289 W17 · 迁移 0308)+ 指令账三新列 `initiative_kind` / `price_trace` / `rotation_of` | `query_battle_plan` · 作战计划首屏「主攻线与梯队」· 写口 `desk_buy_checks`(线额度 · 换车)· 周会主动性分类 | 梯队 = 该线清单票之外的前排替补(当晚 observe 裁决 + 条件剧本 + 资金假设);线额度 = `SAME_LINE_MAX` 机器写 |
| **研究预判机器账** `research_call_ledger`(DEC-293 · 迁移 0310 · 每日 19 ~ 22 点每小时写 · 0-LLM)+ **研究层视图**(读口 `src/db/research_view.py` · 不落表)| 证据包「研究层记分」行与「持仓 × 研究链」页 · 执行官快审 `research` 段 · 写口 `record_battle_plan` 持仓研究链格 · MCP `query_research_scorecard` · 周会方向预判记分卡 | 机器账:研判场最强票(对同链 key_stocks 其余成员)· 主攻线(`battle_plan_daily.lines` 篮子对全 A 中位)· `PREDICT:` 行(研判场分链 / 终稿 + ICR 终稿)· 庭买入(分挂研究链 / 不挂)按 `close × adj_factor` 结算 T+1 / T+w · 只是量尺;视图:码在哪条研究链(**active ∪ parked 的 key_stocks 口径** · 窄于 D6「方向内」)· 档位 · 角色 · 研究四价 · 该线最强票 · 分链指针 · 研判场 `HOLDING_NOTE` |
| 🔴 **执行官直接成交**(DEC-332 · 2026-11-12 起 · 迁移 0331 · P5a)`desk_directives.fill_status`(`resting` / `filled` / `expired_unfilled` / `withdrawn`)· `filled_at` · `fill_price` · `fill_source`(`auto` / `user_report`)· 写方 0-LLM `desk_auto_fill`(即时 + 交易时段每分钟挂单扫)+ 同一条记账路径(`record_execution` 核心抽到 `src/db/`) | `query_battle_plan` 指令账 · 事件流 `DIRECTIVE_FILLED` / `DIRECTIVE_RESTING`(`scripts/desk/desk_events.py`)· 发出时挂着、后来被挂单扫记成交的指令推一张「挂单成交」卡(`desk_auto_fill.push_resting_fills` · 键 `desk_resting_fill:<指令决策号>` · 一张只推一次 · 推送失败不影响已落库的成交 · `exec.desk_auto_fill`)· 段 C / 周会三段账 / 执行官自评(按 `score.data_era='auto_fill'` 分段) | 指令当真实限价单:买 = 现价 ≤ 上限价 ∧ 非涨停封死 ∧ 未停牌 · 卖 = 现价 ≥ 下限价 ∧ 非跌停封死 ∧ T+1 可卖够 ⇒ 按那一刻现价、指令股数全额记(不模拟滑点 ·用户(略));挂着的限价单之后被行情穿过 ⇒ 成交价 = 指令自己的限价(买 = 上限价 · 卖 = 下限价 · 集合竞价按撮合价 · DEC-334 B-1),挂着的买单可成交那一拍先重核新增敞口底线、不过继续挂(DEC-334 B-2);挂着的买单可成交价 ≤ 它的止损 ⇒ 不成交、当日失效(`stop_breached` · DEC-338);夜里买单的否决撤单随夜里买单一起退(DEC-338);🔴 记账不是下单(现在是记账期:真实下单在用户· 接券商接口是已定方向 · 切换由用户当场拍板 · `era.bookkeeping_stage` · DEC-341);`user_response` 新指令留空(历史值保留);列与作业以 P5a 合入后的迁移与 `generated/TABLES.md` / `JOBS.md` 为准 |
| 🪦 **09:26 线竞价确认表 · 停写 · DEC-338**(竞价三个数改进 `line_tick_5min` 竞价行 · 不出结论)`line_auction_confirm_daily`(DEC-331 N3 · 迁移 0330 · 写方 `line_auction_confirm` 09:25:40 与竞价全景同一次快照 · 09:26:30 兜底作业表里有今天就跳过)| `query_battle_plan().auction_confirm[]` · 作战台 09:26 开盘指令表 · 快核首笔 × 0.5(`desk_act.auction_confirm_effect`)· 防守档门(`b5_passed_by_auction`)| 名单 = 作战计划 `lines[]` ∪ `emergent[]` ∪ 哨兵催化线(`var/outputs/sentinel_catalyst_lines-<日>.json` · 缺文件当空)∪ 竞价涨停 ≥2 只的任何线;判据五件登 `constant_registry`;庭按线覆写只认 `auction_ruler_override`(落 `override` 列);确认的是线收盘强不强,不是开盘买入信号 |
| **市场两层状态** `market_state_daily`(DEC-331 N1 · 0330 · 写方 `market_state` 20:04 · 读 20:01 全景读数 · 近 10 日平滑)+ 研判场裁定 `record_market_state_ruling`(同意 / 反驳只落 `ruling` · 机器标签留 `ruling.machine` · 传 `emergent_slots` / `watch_breadth` 拒收)| 证据包全景席状态块(20:08)· 研判场全景席 ①′ 状态句与研判场看板 · 对象卡市场卡 · `query_battle_plan` 的市场状态格(只带标签与裁定)| 不直接改任何闸、不直接改仓位上限(顺势账预算只归环境档 · 其余上限归程序底线 · DEC-341 起环境档只管顺势账 · `env.gear_system_new_only`);研判场的状态句之后**必须接打法表**(DEC-341 · 规则 `state.two_layer` · `playbook.table`);DEC-342 起状态句按市场卡三行写(主线度 · 赚亏效应 · 多周市道),三本账开 / 半开 / 关按这三行读数判,十维标签与情绪五相只作背景;十维读数另落 `market_dims_daily`(§1.5.7);标签是「这一段谁的钱在主导」,不是明天 · 🪦 **冒头名额 `emergent_slots` 与盯盘宽度 `watch_breadth` 两列 DEC-338 起停算停写**(迁移 0343 放开非空 · 新行为空 · 历史值不动 · `src/fetch/market_state.py:9`);盯盘面改由当下最强的线定(`src/fetch/watch_surface.py:16`) |
| **冒头候选**(DEC-338 起 = 线卡的一个来源 · 冒头预案退)`emergent_candidates_daily`(DEC-331 N4 · 0330 · 写方 `emergent_candidates` 20:19 · 研究点火来源读 20:17 点火证据账)| 证据包「冒头候选」页(每条印来源与查准)· 研判场全景席点名 `EMERGENT:` · 排席 `line_seats.py --emergent <line_key>` 开冒头席(`LINE_R_<词>`)· 庭 `emergent[]` 预案 · 冒头线前排进候选面(`emergent_candidates.load_emergent_fronts` · 许可面 · 研判场收工后那班 `evidence_pack_refresh` 才有票)| 候选不是结论:点名哪几条、写不写预案是研判场 / 庭的判断;最好的一格查准约一成 · 覆盖约 9%(大头仍靠白天认新线) |
| **事件日历** `event_calendar`(DEC-331 · 0330 · 写方 MCP `record_event_calendar`〔研判场当晚新增 · 必带来源〕)| 证据包「未来 1~5 日」页 · 研判场状态句 / 线席入席「事件日历点名」(`line_seats.py --named`)| 只作判断输入,不加权、不进仓位 |
| 🪦 **旧「用没用」账 · 作业停用 · DEC-338**(换成 `reading_usage_ledger` · §1.5.6)`design_usage_ledger`(DEC-331 V2-b · 0330 · 写方 `design_usage_ledger` 18:15 · 每个新元素每晚记改了几个动作)| 18:20 日报「用没用」段 · 连续 10 个交易日 `n=0` ⇒ 死件候选交周日系统维护会(只提议 ·用户一句话确认后删 · 铁律 53)· 自查清单见 `SYSTEM_SELF_CHECKS` | 规则 `meta.usage_ledger`;只念读数不裁 |
| **线席读数四行**(DEC-331 V2-c · 证据包 / `line_seats.py` 排席输出)· 在榜天数档 · 龙头开板次数 · 新爆线标记(今天涨停 ≥ 自身 20 日均值 × 6 · DEC-338 起只印读数 · `DECISIONS.md` C9)· 线内成员位置与获利盘分布 | 研判场线卡判断栏(判断输入)· 线卡机器栏 · 执行官五行第 ① 行的读法 | 历史同档读数只作背景(群体基率 · DEC-316);线内分布不当某一只票买不买的理由 |


### 1.5.6 · 底图与盘中事实层(DEC-338 · 迁移 0340 ~ 0342 · 生产库上线时迁)

> 一天怎么用这些表 → [`MAP-DECISION.md`](MAP-DECISION.md) §1 / §3.2 / §3.7;每格的名字 · 单位 · 截点 · 缺位怎么写 → 读数字典 `config/reading_dictionary.yaml`;列定义 → 迁移 `COMMENT` 与 `config/data_dictionary.yaml`。
> 盘中与对象卡的构建函数一律是**截至某一刻的纯函数**(入参带 `trade_date` 与 `as_of`,只读时间戳 ≤ `as_of` 的行,不调实时行情、不读墙钟);取实时数据只发生在作业层(把这一拍落库)—— 所以三天盘面能原样回放(`scripts/replay/`)。

| 数据 | 落哪 · 写方 | 为什么 / 口径 |
|---|---|---|
| **逐票快照** `market_snapshot_5min`(0341) | 主键 `(trade_date, tick_ts, code)` · `tick_kind` ∈ `auction`(09:25:40 那一份)/ `regular` · 列 = 快照统一键(价 · 昨收 · 开高低 · 涨幅 · 量额 · 换手 · 量比 · 涨跌停价 · 交易状态 · `source`)· 写方 = 读数作业拿到全市场快照那一刻整批写 + 竞价全景(不另调行情口 · 不多花额度) | 盘中构建函数的原料;每天约 28 万行,有意不设清理(体积进 18:20 日报);回放库里的合成行 `source='synth_from_1min'` 只进回放库 |
| **线 × 时刻** `line_tick_5min`(0341) | 主键 `(trade_date, line_key, tick_ts)` · 对**每一条线**出行(昨夜主线页上的线 ∪ 当天盘中成簇的线 · 不由夜里的名单定)· 成员数(裁定 / 推断)· 封板 / 炸板 / 回封 / 近 15 分钟新增封板 / 线内跌停 · 成员涨幅中位与上涨占比 · 成交额对 20 日同刻(`amount_ratio_basis`)· 龙头与状态 · 映射 ETF 相对强弱与 5 分钟额 · 竞价三个数(只在竞价行 · 不出「确认」结论)· 线状态四类与 `line_state` · `cell_missing` · DEC-341 包 B1(迁移 0347)起同一张表另出题材簇与板块的行(`object_kind` ∈ `reason` / `cluster` / `board` · 缺省 `reason`)与机器初判 `machine_state` + 依据 `machine_basis`(两条防抖 · 门槛按滚动口径)· 模型裁定后的 `state` / `state_source` / `state_ruling_id` | 线读数必答 · 叫醒(对象事件)· 快核对象状态 · 机会账 · 夜里结算都读它;原因词线的线键只有一套 = 主线页 `cluster_key`;簇键 `cluster:<簇码>`(`theme_cluster`)· 板块键 `board:<板块名>`;🔴 按行数原因词线的读方要加 `object_kind='reason'`(线表多了簇 / 板块行 · `STATE.md` 02:0x 接缝第 1 条 · 交包 B2 第二段)(`reason:<词>` · `src/db/line_key.py::canonical_line_key`);两拍口径 = 相隔 ≥270 秒的两张涨停池快照;涨停池快照缺或过期 ⇒ `null` + `not_collected`,**不写 0**;「当下最强的若干条线」只有 `src/fetch/line_facts.py::strongest_lines` 一个取法 |
| **线内成员** `line_member_tick`(0341 · 0342 补 `cum_vol_ratio_basis`) | 主键 `(trade_date, tick_ts, code)` · 对象 = 盯盘面(当下最强的若干条线的成员 ∪ 持仓 ∪ 执行官点名的票 · DEC-341 包 B1 起另收板块与题材簇核心池的成员 `surface_reason` ∈ `board` / `cluster_pool` · `src/fetch/member_facts.py:468`)· `line_key` · `cluster_key` · `board_keys` · `role`(夜里线卡写了就用夜里的 `role_basis='night'`,否则机器按首封名次与成交额排 · 0347 起角色加 `elastic` / `catch_up` · `role_basis` 加 `model` / `pool`)· 不创新低 `form_no_new_low`(逆向账事件读)· 位置(距涨停 · 相对线中位 · 首封名次 · 距均价 · 距昨收 · 距点火位)· 可买性 `sealed` / `open` / `reseal_window` / `limit_down` / `suspended` / `unknown` · 分时 · 五个买点形态格 + `form_detail` · 一手金额 · 以损定仓上限股数 · 生效止损 | 线内选谁、买多少;五行第 ② 行与 `distance` 三个数的核对出处;归属只经 `src/fetch/home_line.py::homes_asof`(执行官当天改的归属对每个读方生效) |
| **点名** `desk_watch_names`(0341) | 写方 `desk_act(op='watch_name')` · 同日不重复 | 进盯盘面 |
| **对象卡夜版** `object_card_night`(0341) | 主键 `(service_date, kind, object_key)` · `cells`(每格一个读数格)· `built_at` · `inputs`(用到的上游作业回执号)· 写方 `object_cards_night` 23:40 / `object_cards_morning` 07:20(`src/fetch/object_cards.py`)+ 补建 `object_cards_backfill` 北京 20:00 ~ 次日 09:20 每 2 分钟(判断栏点到的票〔线卡 `roles` ∪ 票卡〕缺夜版票卡就逐只补 · 研判场写了线卡判断栏的线缺夜版线卡就补〔线卡在前 · 第二轮 R11〕· 整份没建的服务日不补 · `src/fetch/object_cards_backfill.py` · 台账 #1291:判断栏写口不再当场建,一只约 25 秒会让写口超时)· 线卡名单 = 主线页前十 ∪ 升温线 ∪ 有线卡判断栏的线(`night_line_set` 第三路 · R11 · 票卡名单不跟着扩)| 读口 MCP `query_object_card`(判断栏点到而缺的票卡 / 写了判断栏而缺的线卡〔R11〕⇒ `missing_note` 一句:整份没建 / 补建失败 / 作业此刻不补 / 在队列里 · 与写口回执同一个出字函数 `missing_card_note`);此刻版不落表,读口现拼(账户卡读持仓 · 现金 · 指令账 · 快核上下文;市场卡读 `env_intraday_state` 与快照聚合;线卡读线表最新一拍;票卡读成员表最新一拍 + 硬事实 + 事件日历);群体基率在票卡上分栏标「背景」(只走 `query_form_base_rate`);红旗表寄存的筹码 / 方向背景 / 几何三栏迁进票卡,旗表只留真正的旗 |
| **判断栏** `card_judgement`(0341) | 主键 `(service_date, kind, object_key)` · `fields`(线卡 `strong_if` / `weak_if` / `counter` / `roles` / `attack`;票卡 `thesis` / `review_point` / `line_key` —— DEC-341 由 `dead_line`「论点死线」改名「复核点」:写口两个键都收、只许带一个、存新键 · 读口与夜里结算两个键都出 · `card_judgement.STOCK_FIELDS` · 到了是必答重判不是到了就弃 · `night.review_point`)· `by_task` · `written_at` · 结算格 · 写方 `record_card_judgement`(线卡只收 `mainline_review` · 票卡只收 `daily_council`)| 条件句只许「字典键 比较符 值 [@HH:MM]」且键能对两张按拍表结算(`src/db/card_judgement.py::compile_condition`);同一主键重写 = 覆盖并留 `written_at`;次日 20:25 夜里结算逐条对按拍表 |
| **机会账** `opportunity_ledger_daily` · **朴素基线** `opportunity_baseline_daily`(0341 · 0351 扩) | 主键 `(trade_date, line_key, code, moment, source_class)`(0351 起加来源类 · 一只票从几类进名单 = 几行 · 旧行缺省 `core_pool`)/ `(trade_date, line_key, baseline)` · 15:10 写 · 20:40 回看近 `REFILL_TD` 个交易日只补收益格(`src/fetch/opportunity_ledger.py:73`)· 七类建表状态 `opportunity_class_build_daily`(上游没接的那一类记没建 · 不写成 0 行) | 名单七类(`score.opportunity_ledger`:① 两张榜前列对象的核心池 `core_pool`〔第一段 = 原「当天最强的线 × 线内前排」〕② 实际买入的票 ③ 板块强度榜前列而没涨停 ④ 逆向候选 ⑤ 隔夜催化指向的票 ⑥ 主动出手提名与登记的条件 ⑦用户的提示)· 时刻加 `fill` / `listed` · 另记 `sealed_close` · `buyable` · 执行官那一栏五选一(含 `unattended` 无人值守)· 四条基线;**按行数数的读方要按 `source_class` 分开数**;之后表现只经 `forward_from_price`;读数不是闸,记分页注「未扣费,是上界」 |
| **读数用没用账** `reading_usage_ledger`(0341) | 18:15 · 读 `desk_directives.price_trace.cited` 与拒单留痕 | 近几周没人引的读数列成死件候选;旧 `design_usage_ledger` 作业停用、表留作历史 |
| **硬事实** `hard_facts`(0340) | 一行一件事:`code` · `fact_kind`(闭集十七类 · `src/db/hard_facts.py::FACT_KINDS`)· `polarity` · `event_date` · `announced_at` · `title` · `excerpt` · `source` / `source_ref` · `valid_until` · `detected_by` · 唯一键 `(code, fact_kind, event_date, source_ref)` · 23:05 / 07:10 · 原料只用库里现成的表 · 公告标题词表只留一份(`src/core/veto_class.py`) | 票卡 · 首封硬催化核 · 庭核候选票 · 隔夜事实清单的一个来源(`fact_ref='hf:<id>'`)· 事件账核对器 `book_basis.check_hard_fact`(DEC-341 · 只认首日〔`book_basis.hard_fact_first_day` · 日历读不到不认 · 认推手即第 ① 行「谁在推」不受首日限制〕· 要是推力:模型裁成正面,或没裁过而机器初判是硬催化四类 `hard_facts.CATALYST_KINDS` ∧ 标题极性正面;异动 / 监管函 / 问询 / 立案这类核不过 ⇒ 按顺势账过闸 · 重放 `COVERAGE-ACTIONS.md` §H 第 2 条);🪦 原「交易时段改归属的硬事实门」随改写三规矩退(改归属现带 ≥2 条当下读数 · `desk.home_line_override`);**质押平仓线库里没有** ⇒ `pledge_high` 只按质押比例出行,平仓线那一格写 `not_collected`,不编 |
| **前向收益** `forward_returns_daily`(0340) | 主键 `(trade_date, code)` · 当日收盘 → 次日开盘 / 收盘 / 第 3 · 5 日 · 次日开盘起算三格 · `c0_sealed`(收盘封死 = 收盘价买不到)· `o1_buyable` · `gaps` · 20:35 · 助手 `src/db/forward_returns.py::forward_from_price` | 「之后表现」只有这一把尺(§3.1「之后表现换尺」)|
| **作业回执** `job_run_receipts`(0340) | 调度器装饰器每个作业结束写一行(起止 · `status` ok / soft_fail / fail / skipped · `rows_written` · `covers_date` · `degraded` · `source` · `detail`)· 写回执失败不连累作业本身 | 读数格的陈旧判定 · 对象卡 `inputs` · 18:20 日报「没跑」与「跑了零发现」从此分得开 |

**读数格 · 缺失语义**(每个读口返回的每一格都是这个形状 · 构造与校验 `src/mcp_shared/cells.py`):`{v, unit, data_date, as_of, source, missing, stale}`。读数格里 `missing` ∈ `not_applicable`(不适用)· `no_event`(没发生)· `not_collected`(没采到)· `unknown`(判不出)四值(`cells.CELL_MISSING` = 交接边台账五值 `src/db/handoff_registry.py::MISSING_SEMANTICS` 去掉 `true_zero` · 从那里 import 不重抄);`true_zero` 只在交接边台账上描述「整条边全覆盖且为零」,落到一格上写 `v=0, missing=null`。`missing` 非空 ⇒ `v` 必为 `null`;**「0 家」与「数不出」是两个值**,任何读方不许把 `null` 当 0 加总或比较;`stale=true`(夜版卡数据日不是上一交易日 · 盘中格超过字典里的保鲜分钟数)照印照标,不当 0、不当否定;`source` 写真实来源(行情走应急口的那一拍写应急口的名字)。三张按拍表的 `cell_missing` = 列名 → 缺失语义,唯一保留键 `_why`(列名 → 一句原因 · 0342 · 读方遍历时跳过下划线开头的键)。

**读数字典** `config/reading_dictionary.yaml`:一张表管所有给模型看的数 —— 格名(= 对象卡的格名 = 写口所引读数的键)· 单位与分母 · 截点 · 缺位怎么写 · 容差(家数类 0 · 百分比 ±0.5 个百分点 · 价格 ±0.5% · 时刻 ±5 分钟 · 可逐键覆盖)· 保鲜分钟数 · 出处 · 它不能判什么。买入写口的所引读数核对只认这里登过、且出处在两张按拍表里的键;要引新读数先登字典。

### 1.5.7 · 整体修复的新表与新读数(DEC-341 · 迁移 0345 ~ 0351 · 集成分支 `fix/rd-fix` @2026-11-27 · 生产库上线时迁)

> 一天怎么用这些表 → [`MAP-DECISION.md`](MAP-DECISION.md);跨部件交接的读法与「读成另一个意思」的坑 → [`HANDOFF_SEMANTICS.md`](HANDOFF_SEMANTICS.md) §3.63;规则说法按键查 [`generated/RULES.md`](generated/RULES.md);各包接口原文 `docs/audits/redesign/receipts/WO-*-interfaces.md`。写方模块均按 `grep "INSERT INTO <表>" src` 现查(@2026-11-27);作业时刻以 [`generated/JOBS.md`](generated/JOBS.md) 为准(新作业要等它下一次重生成才进表)。

| 数据 | 落哪 · 写方 | 为什么 / 口径 |
|---|---|---|
| **哪本账与结构止损口径** `desk_directives.book` / `book_effective` / `book_basis` / `stop_basis`(0345) | 写 `desk_act.record_directive`(买入那一刻)· 机器核引用的结论住 `price_trace.book` | `book` = 执行官写的账(`trend` / `contra` / `event`);`book_effective` = 引用核过之后真正按哪本账过闸(核不过 ⇒ `trend` · 不拒单 · 原因写 `price_trace.book.why` · `book.three_books`;核法:逆向账依据要当下读数〔`cited_readings.current_age_limit`〕且是跌、量级落在该键近 120 个交易日最差 10% · 恐慌格依据只给三只宽基 · 事件账的硬事实只认首日且要是推力 · 控线依据要控线证据单 + ≥2 个不同键 · 第 ① 行「谁在推」不受首日限制 · `src/core/book_basis.py`)—— 快核在途口径与记分都读 `book_effective`,不读 `book`;`stop_basis` ∈ `hold_15m`(缺省)/ `close`,写 `touch` 拒(`stop.two_kinds`)|
| **写口闸拒单** `desk_gate_rejections`(0345) | 写 `src/db/desk_rejections.py::record_gate_rejection`(`record_decision` 写口闸拒作战台两场的买卖指令那一刻 · 独立 autocommit 连接 · 落失败只 warning)· 读 `desk_rejections.rejections_of`(与快核拒表并一列) | 被拦一律留痕(`gates.rejections_logged`);机会账「被拦」· `query_battle_plan().rejections` · 日报记分段读同一份 |
| **恐慌格事实行** `intraday_analysis(task_id='panic_grid')`(无迁移) | 写作业 `panic_grid_intraday` 交易日 14:40(`src/fetch/panic_grid_intraday.py`)· 一天一行(重入先删后插)· `created_at` = 判定那一拍 · `data_layer` 带中证1000 涨跌 · 隐波日变 z · 隐波来源与合约 · 门槛 · 为什么 · 读 `panic_grid_today(conn, d, now)`(只认 `created_at ≤ now`)| 恐慌日的宽基叫醒与写口核对器读同一行(`etf.beta_rebound` · `book_basis.check_panic_grid` · 恐慌格依据只给 512100 / 159915 / 510300 三只宽基);门槛按滚动口径(`panic_grid.*` · 事实行带 `thresholds{…, basis, source}`);恐慌仓离场:买入后第 3 个交易日 14:30 是复核点(`desk_jobs.write_panic_review_points` 读 `panic_positions_open` · 先交执行官裁 · 窗内没裁机器兜底卖三分之一 · 只这一次 · 账户卡一格 `account.panic_half` · 原到期必答叫醒 `panic_exit_due` 12-03 B-9 退场);隐波 = 新浪中金所 MO 近月链**最新价**反推,日表是**结算价** ⇒ 日变 z 混了两种价口径(主会话口径 6 · `receipts/WO-A.md` 九第 1 条) |
| **两条止损腿与生效日** `trigger_ledger.effective_from` · 腿名 `disaster_stop`(0346) | 买入成交钩子挂腿(`effective_from` = 次一交易日)· 16:20 / 08:50 顺延与补挂(`holding_stops.ensure_two_stops`) | 结构止损(`conditional_exit` · 执行官写)与灾难止损(`disaster_stop` · 机器挂)各一条;灾难止损宽度 = max(2 × ATR20, 结构止损宽度 + 0.5 × ATR20),股数也按它算(`src/analytics/volatility.py:155` `disaster_width_pct` · 主会话口径 17 · 迁移 0346 注释里「成交价 − 2 × ATR20」是并入时的旧口径);当天买入的仓当天没有可执行的卖出腿 · 🔧 止损与代卖回修(`receipts/WO-CFIX.md` 逐条):结构止损「跌破后 15 分钟没收回」的计时存腿上 `mechanical_checks.struct_hold`,开火即清、复位 / 补腿 / 换单带进来的一律剥掉(`_arm_one`)、昨天的时点今天重计,断拍超过 `STRUCT_HOLD_MAX_GAP_MIN`(3 个交易分钟)从这一拍重计;08:50 补腿只认 `tier='executable'` 的腿算在位(血缘退到最近一笔买入成交 → 持仓论点 `holding_thesis.source_decision_id` · 补不上推 P0)、逐票保存点、先补腿后同步、失败的票 P0 点名;冲正一笔卖出后持仓仍在 ⇒ 同事务重挂两条(`ensure_two_stops(codes=…)`)· 冲正加仓不回退收紧过的腿;换单带入的腿保留原角色与分腿比例、条款原样,腿上股数取整到 0 ⇒ 写口拒收(不当全清)· 腿上原写股数 ≥ 现持 ⇒ 零股随整仓一次卖;盘中换单不许放宽保护腿(撤腿 / 线下调 / 口径放宽一律拒 · `supersede_loosen_problem`)· `tighten` 到期日不得早于今天 |
| **持有期读数** `holding_readings_tick`(0346) | 写 `src/analytics/holding_readings.py`(每拍每只持仓一组)| 相对簇里**同角色**中位 · 相对大盘 · 均价上方时间占比 · 自高点回撤 · 大单方向 · 所属对象封板与状态 · 「该强不强」连续计数(`holding.underperform_peers` · 差距与连续拍数两个门槛按滚动口径 `holding.underperform_gap_pp` / `_ticks` · 事件带 `extra.thresholds{gap_pp, ticks, source}` · 读不到与原写死值逐位相同);「相对大盘」用算那一行时的实时宽基涨幅,不是线表那一拍的(`receipts/WO-C.md` §5.5 第 1 条)|
| **次日预期表与结算** `holding_next_day_expect` · `holding_expect_settlement`(0346) | 写 `src/db/expect_settlement.py`(成交钩子存第一版 · 庭写了剧本以剧本为准 · 09:25 竞价后 · 10:00 · 夜里定格三次结算)| 三支 `beat` / `inline` / `miss` 各判 成立 / 不成立 / 判不出(`holding.next_day_three_branches`),再定**一个**结果(`expect_outcome` · 写进每行 `detail.outcome`):不及成立 ⇒ 不及(超预期也成立时注明「按不及」)· 不及判不出 ⇒ 判不出(不硬凑成符合)· 超预期成立 ⇒ 超预期 · 否则符合;10:00 那一次只按结果发事件(不及 / 超预期各至多一次 · 符合只落库);编得成条件而判成 unknown 的那几只 10:30(`UNKNOWN_REJUDGE_UNTIL`)前每拍重判、改判留痕 `detail.rejudged`;成交钩子存第一版失败不拖垮记账、推 P0(`fill_expect_missing:<决策号>` · WO-CFIX 第 11 条);只有写成「字典键 比较符 值 [@HH:MM]」的支机器判得了,人话写的一律「判不出」(`receipts/WO-C.md` §5.5 第 2 条)|
| **对象状态 · 角色 · 归属的模型裁定** `line_state_ruling` · `object_role_ruling` · `stock_line_ruling` 加列 · 重判触发 `object_rejudge_facts`(0347) | 写 `src/db/line_state_ruling.py`(`record_line_ruling` 状态项 / 角色项 / 归属项 · 线表每拍扫重判触发)· 读 `desk_floors.object_state` / `object_state_strict` | 机器初判 → 模型裁定(`judge.machine_initial_model_final`):每次改写 ≥2 条当下读数 + 一句证伪 · 管到模型自己再改 / 当晚复盘 / 写明的新硬事实出现,机器不悄悄改回(`desk.home_line_override`);快核取「第 ① 行对象 ∪ 归属线 ∪ 所在簇」里最严的(重放 §H 第 1 条);改判后 30 分钟内买入在指令账留标记 `rejudged_within_30m` |
| **题材簇** `theme_cluster_proposal_daily` · `theme_cluster` · `theme_cluster_pool` · `theme_cluster_ruling_log`(0347) | 提议写作业 `cluster_proposals` 20:10(`src/fetch/cluster_proposals.py`)· 认定 / 核心池写 `record_cluster_ruling`(`src/db/theme_cluster.py`)| 提议只是机器初判(共现 · 重合 · 20 日相关);认下的有效 3 个交易日(`cluster.theme_cluster`);核心池收龙头 · 前排 · 中军 · 弹性 · 补涨候选,不只收涨停的(`cluster.core_pool`);同线计数把同一簇的成员线并成一个对象(`line.same_line_max`)|
| **跷跷板对 · 滚动门槛** `seesaw_pairs_daily` · `rolling_threshold_daily`(0347) | 写作业 `seesaw_pairs` 20:32 · `rolling_thresholds` 20:45(`src/fetch/seesaw_pairs.py:289` / `:309` · 原 20:20 / 20:30 · `receipts/WO-R3.md` §3:跷跷板排在 tushare 应急复核 20:20 补板块日线之后,滚动门槛排在跷跷板之后 ⇒ `seesaw.flip_change_pp` 按当晚的对取样;20:45 之后读当晚门槛的是夜版对象卡 23:40 与 23:35 证据包重建)· 读 `seesaw_pairs.live_spread` · `rolling_thresholds.current` / `current_with_basis`(另回口径 short / long / default / unread)| 关系不写死、每晚滚动算(`seesaw.rolling_pairs`);进闸 / 进叫醒 / 进状态判定的阈值按相对自身近期分布(短窗 20 日与长窗 120 日并排 · 样本不足退回长窗 · 读不到落键级默认值并标 `basis='default'` · `meta.rolling_thresholds`)· 🔴 **读方已全部换成滚动**(`receipts/WO-E2.md` 第十五节 · 一律读 calc_date < 当天那一行):盘中亏钱闸 · 夜里环境档(逐日按那天的门槛 · §1.5.1 `env_gear_daily` 行)· 该强不强(`holding_readings`)· 维科夫四门槛(`tactic_events.wyckoff_readings`)· 恐慌格(夜里 `money_structure.is_panic` 与盘中 `panic_grid_intraday` · §1.5.7 恐慌格行)· 跷跷板大翻转(`seesaw.flip_change_pp`);读不到或样本不够 ⇒ 与原写死值逐位相同,出处印在卡上(`basis_zh`:滚动 / 写死值〔样本不够 / 读不到〕/ 部分滚动)|
| **打法表** `playbook_versions` · **逐行结算** `playbook_row_settlement`(0348) | 写 `src/db/playbook.py`(研判场夜版 · 修表 · 复核 · 自写简版 · 哨兵并池)· 逐行结算 = `night_settlement` 20:25 · 读 `query_battle_plan().playbook`(`playbook.snapshot_block`)| 打法表**不住** `battle_plan_daily`(研判场在庭之前写 · 那时计划行还不存在 · `receipts/WO-D.md` 六第 1 条);当前版 = 这一天版本号最大的那一行;每行引一条机器核得了的读数,能引的源只有线表 · 成员表 · 板块强度榜 · 十维 · 环境档机器锚 · 情绪五相 · 市场状态标签七类(`receipts/WO-D.md` 八第 2 条)|
| **登记的条件 · 主动出手答案** `desk_conditions` · `desk_initiative_answers`(0348) | 写 `desk_act`(`register_condition` · `initiative_answer` · 放过时的 `buy_if`)· 盯条件作业 `desk_conditions_watch` 盘中每分钟 · 成立写 `intraday_analysis(task_id='desk_conditions')` | `desk.registered_conditions` · `desk.initiative_points`;只盯线表 / 成员表常规拍 ⇒ 成立最晚比真实时刻晚 5 ~ 6 分钟 |
| **隔夜事实清单 · 落对象** `overnight_fact_list` · `catalyst_disposals`(0348) | 清单写哨兵预核作业 `sentinel_precheck` 06:57 全量 + 增量 · 落对象写 `desk_act(op='catalyst_dispose')`(哨兵)/ `catalyst_polarity`(执行官改正负面)· 资金确认作业 `catalyst_money_confirm` 09:27(`src/db/catalyst_disposals.py`)· 落对象之外的硬事实正负面裁定(庭夜里 · 执行官改裁今天没落对象的)落 `fact_polarity_rulings`(0354 · `desk_act(op='fact_polarity')`)—— 读正负面只有 `book_basis.model_polarity_of`(两张表一起读 · 谁最后裁谁算 · `judge.fact_polarity`)| 清单来源三种 `hard_facts` / `event_inbox` / `cls_telegraph`;漏写分 `missing_refs` / `late_refs`(`sentinel.catalyst_disposal`);资金确认用当天全市场竞价存档的 0.9 分位(写死方法不写死数 · `receipts/WO-D.md` 六第 10 条) |
| **用户提示 · (略)** `user_hints` · `fact_disputes`(0348) | 写 `desk_act(op='user_hint')` / `desk_act(op='fact_dispute')`(`src/db/user_hints.py` · `src/db/fact_disputes.py`)| 提示是输入不是买单(`hint.user_as_input`);事实归机器、模型不改数只登记(`judge.machine_initial_model_final` ①);日报读 `fact_disputes.of_day` |
| **市场十维 · 路径基率 · 外盘映射** `market_dims_daily` · `path_base_rate_daily` · `external_link_daily`(0350) | 写作业 `market_dims` 22:10 · `path_base_rate` 21:25 · `external_map` 21:30(`src/fetch/market_dims.py` · `path_base_rate.py` · `external_map.py`)· 读口 `query_market_dims` · `query_path_base_rate` · `query_external_map`(ledger-read) | 十维读数进市场状态句与打法表(`state.two_layer`);路径基率进明日路径预案(`playbook.path_plan`);外盘映射给哨兵落对象当原料;都只作背景读数,群体基率不单独构成买卖理由(`reading.base_rate_background_only`)|
| **控线证据单 · 控线历史回看** `reg_line_evidence` · `reg_line_backdrop`(0350) | 写作业 `reg_line_close` 21:45 · `reg_line_tail` 14:37 · `reg_line_backdrop` 周六(`src/fetch/reg_line.py`)· 读口 `query_reg_line` | 事件账「控线腾空间」的读数(`book.event` · 战法簇 `reference/playbook-21-line-control.md`);回看只作背景 |
| **记分卡与机会账七类** `ruler_event_daily` · `ruler_scorecard_daily` · `book_ledger_daily` · `unanswered_in_view_daily` · `opportunity_class_build_daily`(0351)· `opportunity_ledger_daily` 扩列(见 §1.5.6)| 写 `src/fetch/scorecards_job.py`(作业 `scorecards_eod` 交易日 18:05)· `src/fetch/unanswered_in_view.py` · `src/fetch/opportunity_ledger_classes.py` · 读 日报记分段 · 证据包两页(`scorecard_pages.render_score_pages`)· 收盘一页 | 四张记分卡是每天滚动的对账读数,不当开关(`score.four_scorecards`);第一段只有尺子记分卡出数,其余三张页上照印「第二段接」(`receipts/WO-E2.md` 三);周会还没有专用周汇总读口(`HANDOFF_SEMANTICS.md` §3.63 记分卡那一行)|


### 1.5.8 · 全盘复盘的新表与新读数(DEC-342 · 迁移 0355 ~ 0357 · 生产库上线时迁)

> 一天怎么用这些表 → [`MAP-DECISION.md`](MAP-DECISION.md) §2 / §5;跨部件交接的读法 → [`HANDOFF_SEMANTICS.md`](HANDOFF_SEMANTICS.md) §3.64;规则说法按键查 [`generated/RULES.md`](generated/RULES.md)(`book.trend_mainline` · `holding.basket` · `holding.basket_weak` · `score.four_scorecards` · `phase.line_state`)。全部只出读数、不进闸(程序底线照旧只在快核)。

| 数据 | 落哪 · 写方 | 为什么 / 口径 |
|---|---|---|
| **持仓的冻结篮子** `holding_basket`(0355)· **篮子每晚一行** `holding_basket_daily` | 冻结 = 成交钩子 `desk_fill.fill_row` 买入记账成功之后调 `holding_basket.freeze_basket_safe`(保存点 · 失败只记日志、不挡记账 · 唯一键 `account_id + code + cycle_seq` ⇒ 一个持仓周期只冻一次);每晚 = 作业 `holding_basket_daily` 20:20(只追加)· 盘中 `holding_basket.basket_tick` 读 5 分钟全市场快照(不新取分钟线)| 持仓的所属对象 = 首笔买入那一拍第 ① 行对象的**全部成员**(线 / 簇 = 成交之前最近一拍成员表;板块 = 那一刻全部成分〔成分表没有历史 ⇒ 当时存〕;单票事件 = 所属行业板块;宽基只并排中证1000);退路:当天现算 → 主驱动板块 → 只基准(`member_source`)。状态与线状态同一个函数(`line_state.judge_state`)· 有效成员 <3 ⇒ `unknown`;读方 = 持仓卡 · 篮子转弱叫醒 · 确认叫醒 · 第一把尺 · 次日预期表 |
| **票与板块跨日读数** `stock_cross_day_daily` · `board_cross_day_daily`(0355) | 作业 `cross_day_readings` 19:45 交易日(前复权 `daily_quotes_qfq` · 只追加)· 白天成员表只拼当日部分(`line_member_tick.rel_obj_now_pct` 等 · 跨日部分最多沿用 1 个交易日)| 5 / 20 / 60 日涨幅 · 相对所属对象与中证1000 · 新高 · 均线 · 离波段起点(三种锚)· 弹性标签(只印 · 不当排序键);上市不足 N 日 ⇒ 对应列空。读方:20:05 主驱动的跨日强势层(读 `stock_cross_day_daily`)· 19:50 主线度的板块趋势度与板块对象的跨日强势(读 `board_cross_day_daily`) |
| **主线度** `market_mainline_degree`(0355 · `kind` ∈ `tick` / `close`)| 盘中拍随线表写 · 收盘行 = 作业 `mainline_close` 19:50(算法 `src/analytics/mainline_degree.py::build_close`)| 市场卡第一行(最宽题材对象宽度 · 前三延续 · 三档);**只作读数**(三年系统对象回放没复现「越宽越好」· 打法表开 / 半开 / 关由研判场与执行官按市场卡三行判 · `playbook.table`);第一把尺「买入那一刻的主线度档」与记分卡 ① 的分组读它;收盘行是 20:45 滚动门槛 `market.mainline_width_*` 的取样源 |
| **市场博弈晚版** `market_game_state_versions`(0355) | 作业 `market_game_state_late` 23:35(23:20 ETF 份额晚班之后补算当日行 · 旧版留档)| 市场博弈表当日行在份额晚到时被重算;读口照取最新一版 |
| **第一把尺** `trade_ruler_daily`(0357)| 作业 `scorecards_eod` 18:05 交易日(`src/fetch/trade_ruler.py::build_ruler`)| 一行 = 一个持仓周期一晚:`row_kind` ∈ `open`(在持每晚一行 · 不覆盖)/ `closed`(了结那晚的终行)/ `post_exit`(卖后第 5 个交易日);收益按实际成交价 · 未扣费 · 除权按复权因子;篮子 = 冻结篮子同窗等权(没冻过的历史周期按首笔那一拍成员现取 · `basket_source='reconstructed'`);中证1000 按首笔买入那一分钟到最后一笔卖出那一分钟;成交价缺 ⇒ `status='incomplete'` 不进小计;同晚重跑另起一行(读口取最新 `computed_at`)· 历史永不改写 |
| **出场质量的篮子版** `exit_quality_daily.capture_vs_basket` · `basket_max_pct` · `mfe_mae_basis`(0357)| 作业 `exit_quality` 16:10(读第一把尺)| 已了结的周期只认第一把尺的**终行**(16:10 早于当天 18:05 ⇒ 了结当天这一格空、次日重发自愈 · 不拿前一晚的在持行冒充)· 在持周期读最近一晚的在持行;窗口只取买后卖前 |
| **回看表只追加** `ledger_row_versions`(0357)· `env_gear_daily.served_basis` · `market_mainline_daily.page_version` / `built_at` | `src/db/ledger_versions.py`(各表照旧写最新一版,写完把这一版追加进版本表 · 与上一版逐字相同不追加)| 环境档历史 · 簇核心池机器行 · 主线页 · 三本账的账 · 改写对错 · 在视野里没人答 每晚重算后「当时是什么」原来复原不了(27 个计划日里 13 天环境档与当时服务的对不上);读口 `rows_asof(conn, ledger, trade_date, as_of)` 取那一刻的版本;机会账缺席日按那一刻落在的那一场判「无人值守」 |
| **形态圈的分钟买点** `intraday_analysis(task_id='minute_watch')` 买点事件行 · `written_at`(0356)| 分钟盯盘同一进程 `minute_forms.run_minute_forms`(形态圈 `form_circle.circle_now` · 用当天每分钟快照拼分钟线)| ⑥ 承接 · ⑩ 趋势回踩日内一半 · 回踩判定 · 逆向候选止跌 · 回封窗;`written_at` = 写完那一刻(生产取库钟 `clock_timestamp()` · 回放 / 用例注入模拟时刻 · `time_utils.injected_clock`)—— 不再记作业开跑那一刻;某拍报价缺 ⇒ 各格 `unknown`,不印「否」 |
| **成员表新格** `line_member_tick.entry_fit` · `sealed_recent` · 跨日格(0355 / 0356)| 线表那一拍成员表同写方 | `entry_fit` = 这只票此刻配哪几类买法(必答 ② 的范围收窄读它)· `sealed_recent` = 近 1 ~ 3 日封过板(09:35 候选与「没封过板的前排只走趋势回踩」读它) |
| **放过账批量与那一刻的价** `desk_pass_ledger.batch_ref` · `price_at_pass`(0356)· 写口拒单一次列全 `desk_gate_rejections.items` | `desk_act(op='pass_batch')` → `record_pass_batch`(逐条照 `record_pass` 核 · 同一批同一个 `batch_ref`)· 写口拒一张买入时一次返回全部缺项 | 放过之后表现按放过那一刻的价算(分钟盯盘最近一拍 · 读不到为空) |
| **持有期读数加篮子** `holding_readings_tick.basket_id` · `basket_readings` · `confirm_hit` · `lag_hit`(0356)| `src/analytics/holding_readings.py` 每拍 | 确认四条与落后篮子的命中记在这一拍;确认 / 转弱叫醒读它 |
| **板块派发确认之后 5 日** | 不落表 · 18:20 日报记分与对账段现算(`src/fetch/board_dist_after.py`)| 板块对象收盘那一拍机器初判进入派发确认 = 一次;之后 5 个交易日全部成分等权 − 中证1000;按事件日聚类的区间(事件日 <2 不印)· 当天第 ① 行认它照买了几笔;群体读数只作背景(读数字典 `market.board_dist_after5_*`)|

---

## 1.6 · 快讯里的利空,判给谁 —— **句级归因**取代整条连坐(`DEC-223` · 2026-09-09)

**这条路以前是断的**:`cls_telegraph` 一行有 `matched_codes`(这条快讯提到哪些票)+ 一段正文,
旧判据对**整条全文**找利空词,命中就把该行**全部** `matched_codes` 连坐。
而盘面综述(午评 / 收评 / 一览)天生「多股 + 涨的跌的都提」⇒ 一命中必然误伤一片。
实证:内蒙一机 600967 当日 **N**(盘中最高 N / 涨停 N)被 11:31 午评冻了一整天,
而它在文中是「**涨幅居前**」,「跌停」说的是隔着两个句号的三人行 / 出版传媒。

| 面 | 旧口径 | 新口径(DEC-223) |
|---|---|---|
| **词表** | `exclude` 一张表四个消费方 | 拆两档:`exclude`(**feed 噪声** · 判错零成本)/ `hard_negative`(**强利空** · 判错拦买单 · **是前者真子集**) |
| **归因** | 整条命中 ⇒ `matched_codes` 全员连坐 | **句级**(`src/fetch/news_attribution.py`):综述护栏 `codes≥8` / 单股整条 / 多股同句;豁免按整条判 |
| **源** | 只读 `cls_telegraph`(**快讯**) | + `company_announcement`(**公告**)—— 卡面说「公告」就要真读公告 |
| **消费方** | 冻结(整 code 短路)· born 单放行 · feed 分级 | 冻结**动作退役**(改由机械核对 ③ 出复核卡)· 放行同步换判据 · feed **逐票**分级 |

🔑 **两处改动都只放宽、不新增任何拦截**(这是本档最要紧的一句):
冻结侧「消除连坐 1,860 · **新增 0**」· feed 侧「进 feed 8,144→8,941 · high 5,918→6,432 · **新增剔除 0**」。

⚠️ **口径陷阱(同族第三次复发)**:卡面/注释写「利空**公告**」而实际读快讯 ——
`HANDOFF_SEMANTICS` 那条边前两次已在证据包侧与 `council_watchdog` 侧修过,**只有 trigger_scan 漏了**。
⇒ 凡看到文档/卡面说「公告」,先 grep 它读的是哪张表。

**否决留痕**:feed 每轮把被剔的票写进 `intraday_analysis.data_layer.hard_negative_vetoed`
{code: 命中词} + `analysis_layer.hard_negative_vetoed_count` —— 没有它,这道闸每天剔了谁事后无从复核。
**健康面**:`scripts/check_catalyst_keyword_health.py`(`--days` 报告 / `--threshold-sweep` 重算综述阈值 /
`--selftest` 反向自测)· 详 `docs/decisions/DEC-223-*.md`。

🆕 **外媒进同一条触发链**(`DEC-230` §6.23 · 2026-09-17):入库认票原来按**中文简称**在英文报道里找,
近 30 天 26,372 行外媒 `matched_codes` **0 行非空** ⇒ 按代码 / 中文词匹配的机器读方对外媒全盲
(「命中回填中文原词,消费方零改动」的前提不成立)。现:`src/fetch/news_entities.py` 按 iFinD「公司英文名称」多词全名
+ 审核简称表 `config/news_entity_aliases.yaml` 认票,**只认标题主体**(正文顺带提及的票只进阅读列表,不封竞价腿、不冻结);
`src/core/news_bilingual.py` 让外媒行的读方匹配文本 = 英文原文 + 中文规范词,触发词一律词边界 + 结构化短语(降息 / 加息不收)。
⚠️ 股价 / 业绩叙事类外媒不在强利空与加急词表里 ⇒ **不会被机械冻结**,只进夜链增量段 / 哨兵预核包 / 放行档「隔夜有公告条目」供人读。
快讯检索 `get_cls_telegraph` 另有**库存档腿**(各源现拉只回最近几十条 ⇒ 「7 天新闻」原本实际只看得到几小时)。

---

## 1.7 · 新股怎么进系统(`DEC-222` · 此前没写在任何地图里)

上市当日 15:30 收盘写方(`ifind_eod`)全市场拉到它 ⇒ `ifind_eod.ensure_stocks` 建 `stocks` 占位行,**名字取当日行情名**(含 `N` 前缀);
次日起靠 17:30 `refresh_stock_names`(`IfindAdapter.fetch_stock_basic` · 全 A 成份 + 上市 / 退市日)刷成真名 —— **那一步的源必须覆盖它**:
当时的链头 baostock 真调 **8,945 只 / 920 开头 0 只** ⇒ 343 只北交所票的 `stocks.name` 冻在上市日(`N杰锋` / `N双英`),而行情返真名
⇒ **闸门 12 当场拒掉它们的裁决**(DEC-222 把 iFinD 换到链头、闸门 12 归一层补 `N/XD/XR/DR`;DEC-230 起不再有链,iFinD 单源)。
2026-09-09 现查新股到达面:`daily_quotes` / `daily_basic_daily` / `t1_gene_daily` / `redflag_daily` **6/6 全到**;
`t1_qualifier_daily` 1/6、`shortlist_daily` 0/6 —— 那是**筛选**不是覆盖(缺的 5 只各只有 2~6 根 K,算不出 MA / ATR / pre5;够 11 根的那只进得去)。

---

## 1.8 · 接线时学到的通用教训(流水已外迁 · 教训与证据数字留在这里)

> 每条都是**会再犯**的形状,不是某次事故的流水;事故全过程在顶部档案里对应的原节。

### ① 「有没有行」答不了「值在不在」,也答不了「主源还在不在」(DEC-221 · DEC-222 · 2026-09-03 资金流)

同一族三种形态,共同点是**行数正常 / 日期新鲜 / job 返回 ok,而内容是空的或是错的**:
- **问「有没有」不问「齐不齐」**:iFinD 全市场资金流 42 个交易日从没抓齐(日均 ~1,013 / 6,426 票),根因是**时点**
  (16:00 开跑时 `p02026` 只出了 1,867 票、19:30 才齐),而兜底判据是 `SELECT 1 … LIMIT 1` ⇒ 把一次残缺抓取当成新鲜,永不重跑。
- **行在、值空**:`daily_quotes.adj_factor` 2026-09-08 整日 5,552 行全 NULL(写它那班被重启杀在半路、从没返回 ⇒ 软失败检测看不见);
  已有的「复权覆盖率」判据用 **365 天窗平均**,整日全缺代进去 = **0.419% ⇒ 全绿**。代价链:复权四列 NULL ⇒ `breakout_quality` 返 `unknown`
  ⇒ 一条 executable 买腿带着未核资格进执行窗(`unknown` 不降级是 DEC-222 §7 的拍板,病在数据面)。⇒ 判据从年窗平均改**当日**(§1.5.4)。
- **免费链「成功返回 0 行」**:2026-09-08 15:45 两个免费源同一分钟双双 ConnectionError ⇒ 池表整日 0 行,**而那一刻 iFinD 手里有当天完整的 6,231 行**;
  job 返回 `ok`(无 `error` / `*_failed` / `skipped_reason` ⇒ 软失败判据全不命中)。
- **次源覆盖主源**:同一主键两家写方谁最后跑谁赢 ⇒ 当日 6,291 行付费主源被整片盖掉,近 63 个有行日「两家同时齐 0 天」,
  而表级新鲜度全绿(**覆盖成功也是成功**)。DEC-230 起一类一源、一表一写方,这个形态结构上不再有;判据教训照旧:**次源填得越满,主源掉得越隐蔽**。
- ⚠️ **判据首版写错过一次**:拿「主源 vs 当日最大那家」比,在粒度不同的两家(19 行门类 vs 90 行行业)上假红 ⇒ **跟自己近 N 天中位数比**。

### ② 改一个 job 的取数源,必须重算它最早能跑的时刻 · 同一句口径在正向 / 反向读方上代价相反(`DEC-224` · 2026-09-09 清账轮)

- **时刻**:`opportunity_audit` 换读 `daily_quotes_qfq` 之后**多了一个上游**(`adj_factor`),换源那次没有重算起跑时刻 ⇒ 复权四列整列 NULL
  ⇒ `pct_chg` NULL ⇒ PG `ORDER BY … DESC` 默认 **NULLS FIRST** ⇒ 榜单实为按代码序前 20 只。排班改 **17:35**,判据层排除算不出涨幅的行,
  就绪守卫从「有没有行」补到「**值在不在**」。现行 `adj_factor` 由 15:30 `ifind_eod` 优先写 tushare 官方值(DEC-321),17:35 仍在它之后。
- **查表键**:F0 `size_hint` 按 `today_cn()` 查,而 F0 表按**庭日**落库、庭 01:30 开 ⇒ 每次都查不到(11/11 有 vs 0/3 有,断点在午夜)
  ⇒ 下偏闸对夜链买入侧 **100% fail-open** ⇒ 改 `court_day()`;**不加 `max(trade_date)` 兜底**(那会把「庭日没 build」与「读到别天的表」压成一件事)。
- **正向 / 反向读方**:D6 的「方向内」是给**候选面**用的(多收一只 = 庭多看一眼),而簇线索页是**反向读方**(多收一只 = 一条真线索被藏掉,立项位 ≤3/晚)。
  照字面并上映射概念成员实测:方向内 **66 → 3,399(全市场 61%)**、新簇候选 **258 → 6**,且「食用油」「白糖」被判进 `poultry_supply_gap`
  ⇒ 取 `key_stocks` 重叠 ≥2 + **概念代码本身相等(定义级)**,258 → 248 且 10 条逐条对得上。
  映射概念宽度现查 1 ~ 1,035 成员、中位 71,那些行自己的 `concept_code_basis` 写着「映射只为让雷达对本环可见,**禁作本环资金确认**」
  (名窄码宽的映射设 `radar_only=true`,成员不进点火榜 / 候选面,雷达照读 · 要换更窄的码由 ICR 判断,加环节走 `record_active_direction` 整块写口)。
- 🔑 两条可复用的:**改取数源 ⇒ 重算最早能跑的时刻**(铁律 36.4「改一个数前 grep 消费方」的对偶);**抄口径之前先问「这一处多收一只的代价是什么」**。详 `docs/decisions/DEC-224-*.md`。

### ③ 「写口通 + 读口无」与「整个功能不存在」在所有读数上一模一样(DEC-204)

`active_directions` v6 五列 08-27 建列 → 当晚补写口 → 08-30 审计仍归因「LLM 记得写」;现查两个读口一列都不含 ⇒ 写满也没有读方看得见,
LLM 第二晚读不回自己写的值,填充实测 **0/12**。**病根在读端,而它被修过两次都修在写端**,每轮归因都停在写入端。
防复发:`tests/unit/db/test_active_directions_read_write_parity.py`(从源码解析 INSERT 列,不硬写第二份名单)+ `scripts/audit_write_only_columns.py` 全库同型扫描。
⚠️ 两个 jsonb 列同批进 `compact` 截断链(`_KILL_COMPACT_N` / `_CAPITAL_EVIDENCE_VAL_LEN`),不进就是把 DEC-172 治过的上下文膨胀种回一半。

### ④ 看到 `low_conf` / `percentile_reliable=false` / `stale_flag` / 某列恒 NULL —— 先查有没有人真在看它,再谈修数值(DEC-194)

一轮九例全是「如实记了 + 没有任何环节因此改变行为」;最讽刺的一例是 `constant_registry` 的状态机结构上不看轨1
⇒ 20 条明明测了却显示「没测」—— **用来诊断这族病的机制自己得了这族病**。

### ⑤ 「永久空」不是「暂时空」· 省略 ≠ None(DEC-189 · `#275`)

前瞻估值 / 重复下注两条通道原挂在档案 `dims` 上,v6 之后唯一还在产的档案类型明写「dims 可空」⇒ 两条取数路径**结构上永远取不到值**,
而「取不到就整键省略」⇒ 不报错(实测当日 200 份证据包带 `fwd_pe` 的 **0 份**)。判据是「**它有没有可能再变成非 0**」。
⇒ 改机械算(§1.5.1 估值面),五个死符号当场删 —— 一个永远返空的函数和一个坏掉的函数,在代码里长得一模一样。
⚠️ **省略 ≠ None**:取不到整键省略(= 没算),不返 `{k: None}` —— 那会让卡面出现一排「—」,读者以为「算过但没值」= **造一个假的已知**。

### ⑥ 一个判据、多处共用(DEC-186)

「够不够格下注」曾收成 `dossier_layers.bet_ready` 一个判据(返稳定 code 不返散文)三处共用 —— 那三个消费方已随 DEC-218 §4.3 档案家族退役,
现行买入闸见 [`MAP-DECISION.md` §3.2](MAP-DECISION.md)。**做法本身是对的,换了内容照办**:同一个问题的判据只许有一份字面量
(当时顺手删掉了快层新鲜度的第三份字面量,48 格全矩阵测钉三处同答案)。

### ⑦ 一把尺子量错了人群,读数会把结论反过来(DEC-220 ② · strata `population`)

同批 `pre5>+15%` vs `<−5%` 的 t20 alpha 差:`all`(全部决策类型 · 含 observe / forecast / 卖出侧)**1.87pp**(≪ MDE 17.1 ⇒ 会把追高闸拆掉)·
`buy_side`(系统买入 = 立闸时那群样本)**23.62pp**(≫ MDE ⇒ 闸保住)。追高闸后来先退成默认先验(DEC-289 P6)、再改只印读数(DEC-298),这里留的是量尺教训 ⇒ 读 strata 必须显式选 `population`;
这类读数由周会念趋势与 n,不自动裁 SUPPORTED / NOT_SUPPORTED(DEC-226)。

### ⑧ 补的不是覆盖率,是粒度(2026-08-30 iFinD 板块)

「题材面只看到不到 1/5」对**概念成分**这一层当时已不成立(A 股覆盖 94.9%),真缺口是**产业链环节粒度**:
iFinD 板块成分数**中位 11** vs tushare **97**(细 9 倍),363 个里 340 个 ≤50 只(MDI 2 / GPU 6 / EDA 14 / IGBT 39)——
题材共振用 97 只的板块判几乎没有信息量,lead-lag 也只有在细粒度上谈得上。
🔴 **不另建题材表是设计决定**:新建 = 造第三套题材语言,而病正是「雷达用同花顺、t1 用开盘啦」两套语言(`DESIGN-2026-08-29` §2.2)。
⚠️ 纯标的池(融资融券 / 沪股通 / 深股通 …)由 `concept_taxonomy` 标 `theme_class='pool'`:题材共振读方(`t1_fast_lane` / 证据包 / 簇线索)只认 `industry`,
**雷达刻意不滤**(板块轮动问「钱往哪走」,池板照样是真读数)—— 同一张表两个问题,别把过滤机械推广到第三个读方(`#287`)。

### ⑨ 同一份清单有三份,就一定不一致 · 数「监控覆盖几张表」也要走真代码(2026-08-30 资金 / 指数层)

- ETF 旗舰码表曾有三份:抓取端有 159919 而无 512100,两个消费方都要 512100 ⇒ 宽基「50/300/500/1000」四档里 1000 那一档从上线起是空的
  ⇒ 收成单一真相 `etf_quote_fetch.NT_FLAGSHIP_CODES`,守卫钉「要的必须全在抓取面里」。
- 数新鲜度监控覆盖:grep `"table":` 数出「9 张无监控」是**错的**,真实 `_build_freshness_specs()` 从 yaml 驱动 ——
  读方最多的 `etf_quote_daily` 恰恰不在监控面,「只有 4 只 + 512100 缺失 + 份额稀疏」三条长期无人发现,根因就是**没有任何东西在看它**。
- 两家资金流口径不同、z 不可比:同码同日**符号会反**(000009 akshare −525.9 万 vs tushare +672.5 万)——
  混写会污染 20 日 z,「污染 z 比缺一天更坏」;这也是 DEC-230 之后资金流不回落、不拼行的理由。

### ⑩ 占位文案会被当成「已知设计态」引用(2026-09-08 · 盘中读数表)

`intraday_readings_5min` 的 `sources["book"]` 曾是一句无条件写死的占位符,原措辞「L2 配额闸后」里那个闸**不存在**,
而它被本地图 / 就绪包 / 两槽终稿当成设计态引用了一个多月(真实配额:行情池 14.8%、实时行情仅调用 122 次 —— 从来不是配额问题);
同表大单组旧主源结构上给不出当日盘中逐笔、返 `[]` 不抛异常 ⇒ 备源永不被调 ⇒ **217/217 次 rows=0、零告警**。
⇒ 没接线就写「未接线」,**不写一个听起来合理的原因**;`sources` 不许写 `ok:0` —— 「我没取到」与「我知道是零」必须分得开。

---

### 那「L1/L2/L3 三层」是什么?

> ⚠️ **本项目 `L1/L2/L3` 是五义词**,本节讲的是其中一义(规则文本层)。
> 另外四义 + 完整对照表见 `src/core/quality_tier.py` 模块头。
> **最容易撞的**:本节的 L3 = 「打包 skill」(2026-08 快照约 414 万字符);
> `quality_tier` 的 L3 = 「LLM 产的判断」——**同一份地图里的两个 L3**。

它们是**规则文本层**,不是消费路径:

| 层 | 是什么 | 体量 |
|---|---|---|
| **L1** 任务 spec | `cowork-projects-source/scheduled-tasks/<task>/SKILL.md` | 各任务预算档不同(周频深研与日链差一个数量级)· 现值 → `rule_budget_audit` 周日快照 |
| **L2** Project INSTRUCTIONS | `cowork-projects-source/<project>/INSTRUCTIONS.md` —— 🪦 Cowork Project 载体随 DEC-266 退役,只剩封存期货三份与指路语;对话面(作战台 / 投研对话)已迁成插件角色卡,住 L3 | 同上 |
| **L3** 打包 skill | `backups/skills_global/clusters/`(打包单位 = cluster · 发版 = 插件 `china-invest-skills` · 名单以 `docs/SKILL_NAMING_AUTHORITY.md` 为准) | 比 L2 大一个数量级以上 · 现值用 `len()` 现查,别引用写死的字符数 |

它们决定 **LLM 会不会想到去调某个工具、看某段数据**。所以「某表在 L1/L2/L3 零提及」= 没有任何规则文本会引导 LLM 用它,
**但不等于没人消费** —— 它可能走证据包(路径①)或本地 job(路径③)。这个区分是判断孤儿表的关键。

⚠️ **L3 的机器面只管「引用活不活 / 数对不对 / 包传没传」,不管「方法论本身对不对」**:
`scripts/audit_spec_dead_refs.py`(引用的任务 / 表 / 工具还活着吗 · 人跑)· `sandbox_skill_drift`(git 源 ↔ 市场插件目录 ↔ 已装插件缓存三方 SHA · 每日 19:48 · DEC-258 起)·
`scripts/skill_recompute/`(skill 里的 PG 复算数 · 每季重跑)。方法论内容层至今没有机器面。

---

## 1.9 · 已裁定「不接 / 不改」的四条(2026-08-29 从 `pending_work` 搬入 · 它们是**结论不是欠账**)

> 放这里的理由:这四条原本躺在 `pending_work` 里,而它们**已经裁完了** ——
> 留在台账上只会让「未清条数」永远下不去,而真正需要它们的人(下一个想接这份数据的人)
> 反而在地图里找不到。**结论归地图,欠账归台账。**

| 数据 / 对象 | 裁定 | 复查触发条件(**不是「以后再说」**) |
|---|---|---|
| **南向资金** `southbound_flow_daily`(原 `#200`)| 🔴 **本轮不接** —— 独立性预检已跑(n=614 · 2024-01-03~2026-08-14):① ρ(南向净买, 同期000300) = **−0.1258**(p=0.0018)⇒ \|ρ\|≪0.5,**不是价格镜像,它有独立信息**,且方向为负(资金南下 = 流出 A 股,符合直觉);② 前瞻 t+1 ρ=−0.0137 **低于 Bonferroni MDE 0.1011** ⇒ 结论是「**测不出**」不是「无效应」——真效应若 <0.10 现在读不出来。t+5 附注 ρ=−0.0343(重叠窗 n_eff≈122 · p_eff=0.708)| **换用法就要重测**:它**有独立性、缺前瞻力** ⇒ 若将来拿它当 **regime 判定的输入**(而不是方向预测),那是另一个问题,要另做一次检验(用户委托时按铁律 42/44 写法 · DEC-226 后不走预注册)。🔴 **换源也要重测**:这批样本来自换源前的写方,DEC-230 §8.1 把南向换成 iFinD 单写之后是另一条序列 |
| **`consensus_rc` drip 死循环**(原 `#102`)| **登记不改**:若某轮 8 片全部真 0 行(长假窗),`frontier=min(report_date)` 不动 ⇒ 次日重取同一 112 天,永远原地。1 年回补窗内基本不会发生 | 回补窗跑完 / 出现连续 ≥3 轮 0 行时重看 |
| **`shortlist_daily` 整日覆盖写**(原 `#121`)| **有意取舍,不改**:同日多次 build 只留最后一次 ⇒「今晚这版和上一版差在哪」不可回溯。改成逐行 upsert 会留下**看不出是残的**残行(重跑时上游名单本身会变) | 🔴 **真需要 build 间差异时(如排查「为什么这只票掉出名单」),正解是加一张 append-only 的 build 事件表,不是把覆盖改成 upsert** |
| **`ISSUE-46` 编号重复**(原 `#123`)| **维持重复,不改编号**:`@1826` 是 plan/trigger 双层 expiry(已修 DEC-187)· `@1867` 是 `share_pledge_history` 被当快照求和。改编号会让所有既有引用失效 | ⚠️ **引用纪律**:后续引用 `ISSUE-46` **必须带上下文词**(「预案 expiry」/「质押 ledger」),**只写编号会指向错的那条** |

---

## 2 · 怎么判断「这张表有没有人用」

机器扫描给出的「零读方」是**线索,不是结论**。把它解构成七类,只有最后一类需要行动:

| 类别 | 怎么认 | 要不要管 |
|---|---|---|
| **基础设施表** | `alembic_version` / `apscheduler_jobs` / `system_config` / `rule_registry` | 不管。LLM 本来就不该读 |
| 🔴 **`alert_history` 已移出上一行**(2026-08-31 · DEC-209) | 它不是基础设施,是**「系统对用户说过什么」的唯一台账** | **要管,而且已经补了读口** `query_pushed_cards`(当时在 holdings_read · DEC-265 起 ledger_read)。<br>🔴 **「LLM 本来就不该读」这句被一次真实事故推翻**:它此前在**全部 MCP server 里零读口** ⇒ 任何 Cowork 任务都**只能读 PG 台账**,而台账 15:25 刚被 `eod_sweep` 改写。2026-08-31 `eod_log` 因此写下「XXXXXX 减仓裁决**在系统里没有任何载体承接**…这是系统的问题不是你的」,而当天 09:26 / 14:48 **各推过一张卖出激活卡** —— **执行缺口被写成系统缺口,方向正好反了**。<br>⚠️ 读口刻意**不返 `body`**(单日 75 张卡正文会灌爆上下文) |
| **镜像表** | `ifind_*` 前缀,**且**存在不带前缀的同名主表(如 `ifind_ah_premium_daily` ↔ `ah_premium_daily`) | 不管。读方读主表。⚠️ **前缀不等于镜像**:DEC-230 删掉池表与空镜像之后,`ifind_individual_capital_flow_daily`(个股资金流)与 `ifind_small_cap_ranking_daily`(小盘榜)**本身就是唯一的表**;主表已删、自己零行无写方的 `ifind_*` 残表不属本类,按「真无读方」看 |
| **备份表** | `*_bak_<日期>` | 不管 |
| **有意停采** | 代码/配置里有 `retired: true` 或 `eod_slot: none` | 不管。**用户2026-06-17 拍板(略)· 0 reader 省 quota** |
| **走证据包** | `src/fetch/evidence_pack.py` 里能 grep 到 | 不管。这是主通道 |
| **本地 job 读** | 被 `src/fetch/*.py` / `src/scheduler/*.py` 读 | 不管。规则层数据本就不该进 LLM。⚠️ 判这一类先确认是真 `SELECT`,不是注释 / docstring 里提到表名 —— 读方随宿主退役之后只剩注释提及的表,会被扫描归进这一类 |
| 🔴 **真无读方** | 以上都不是,且有数据在增长 | **要管** |

**当前哪些是真无读方 = 现查** `generated/TABLES.md` 主表里带 🔴 的行(`grep '^| 🔴 ' docs/generated/TABLES.md`),**不在这里写张数**;
冻结的校准 / 源竞赛 / 影子账本 / 覆盖流水线 / 做T 参考卡类表与 `cowork_task_runs`、6 位拍板码表共 15 张,已随 DEC-315 迁移 0320 删(删前逐表导出 JSON · 原 DEC-218 §4.6 排期 12-04 的 contract 提前执行)。
⚠️ **`ifind_industry_index_history`**:0 行、无写方,用户2026-10-14 拍板登记不接(不删 · `TABLES.md` 现查 ⚪)。🔴 那句(略)是错的(现查 @2026-10-14:`ths_concept_daily` 1,661 个 `.TI` 日 K · 2025-01 起 · DEC-230 D3 起 `query_industry_index` 就读它)⇒ 吸筹页「板块涨幅」**不改用**指数 K 线(「价平」问多数成员动没动 = 等权平均正对题 · 指数是权重口径的另一把尺)。

> ⚠️ **本节与 §1.5 是镜像对**(铁律 40.2):「表有没有消费方」写在两处,改一处必须改另一处。
> 实证:2026-08-12 复查时 §1 说 AH 已接线、§2 说它零读方待处理 —— 相隔 38 行互相打脸
> (地图 23:25 写完、AH 接线 00:00 才落,§2 没回改)。

### 机器扫描的已知失败模式(改扫描方法前必读)

`scripts/gen_system_map.py` 内置了已知案例反验(`--verify` · 含反向案例),但它仍有边界。**早期两版审计脚本结论完全不可用,就是踩了前三个**:

| # | 失败模式 | 后果 | 现状 |
|---|---|---|---|
| 1 | MCP 工具是**薄封装**,SQL 在 `src/db/*.py` | 假阴性 | 已治(AST 展开调用链深度 2) |
| 2 | SQL 写在**模块级常量**里,函数体只引用常量名 | 假阴性 | 已治(索引并入模块级字符串常量) |
| 3 | **同名函数合并**污染 —— `_f` 在 17 个模块各一份,合并后 6.4 万字符含全部表 | 假阳性(所有表都显示被读) | 已治(只索引同名唯一 + 名长 >4) |
| 4 | **动态表名**:表名作函数参数传入,如 `_valuation_series("index_valuation_daily", …)` | 假阴性 | **未治** · 已知会漏,判定孤儿前必须人工复核一次 |
| 5 | 🔴 **数离开表之后的去向**:值被当**函数参数**传下去,消费方与表再无文本关联 | **答错问题**(不是假阴/假阳) | **结构性 · 不打算治** · 见下 |
| 6 | 🔴 **原料不是表,是文件名** —— 指标按**产出文件名前缀**取材,宿主任务退役后前缀永远匹配不上 | **假绿**:零命中返 `{files:0, rate:null}`,与「本周真的是 0」在 JSON 里长得一模一样 | ⚪ 当时加的通用告警已随宿主一并退役 · **新造同类指标须自带** · 见下 |
| 7 | 🔴 **粒度失配**:表按 vendor / 口径 / 分区分叉之后,判据仍按表粒度问「有没有读方」 | **假阴性**:新写的那一支零读方,而表显示「有读方」 | **结构性 · 暂不硬做**:判「哪一支该有读方」要先知道那一支是干什么的 · 见下 |

#### 🔴 失败模式 6:表级索引根本看不见它(2026-08-17 · ISSUE-0817H 实证)

`contract_adoption` / `fanout_degradation` 两个 funnel 周表 KPI 的原料是
`var/cowork_outputs/*.md`,**不是任何一张 PG 表** ⇒ `TABLES.md` 的消费方矩阵结构上扫不到它们。
它们筛的三个前缀 `r4_*` / `evening_recommendation` / `morning_position_review` **已于 2026-07-31 随 DEC-171 v4 全部退役**
(此处是**教训的举证**,不是还在用的清单),此后每周 **206 份**真实产出零命中,
两个指标各返一个 `null`,`weekly_review` 读了 **17 天**没人发现。

⇒ 当时补的通用告警(「本周有原料、而某个按文件名取材的指标分母为 0 ⇒ 当解析器失配 WARNING」)住在 `funnel_weekly_metrics` 里,
**已随该模块在 DEC-218 一并退役**(`src/fetch/winrate_strata.py` 模块注释)⇒ 现在按文件名取材的指标**没有通用机器面**,新造一个就得自带这条告警。
🔑 判读纪律:**「没有原料」与「有原料但一个都对不上」必须分开** —— `0` 把两者说成了同一件事。

#### 🔴 失败模式 5 是另一类:它答的问题就不是你要问的那个(2026-08-16 · DEC-193 P4 实证)

`TABLES.md` 那一列答的是「**谁读这张表**」。而你改一个数时真正要问的是「**谁用这个数**」——
两者在这个系统里差得很远,因为决策面的数几乎都是**被算好之后当参数传下去**的。

实测(当时 · 举证用的 `query_calibration` 已随 D9 于 2026-09-04 退役):`model_calibration` 的表级消费方只有 `query_calibration` / `record_decision` **2 个**;
而按字段名 `grep calibrated_prob` 得到 **12 个模块**,其中 `position_sizing` / `expected_value` /
`quality_tier` / `evidence_pack_render` 全都在表级索引里看不见 —— **它们拿到的是入参,不读表。**

⇒ **改任何流到决策面的数,按字段名 grep,不要指望反向索引**(完整硬条款见 `development.md` 铁律 36.4)。
2026-08-16 我就是漏了这一步,把 `calibrated_prob` 改了之后断言「仓位会上升」,
而 `compute_position_size` 的主路径 `风险预算 ÷ 止损宽度` **根本没有 p** —— 靠用户当场反问才拦下。

⚠️ **同一个 grep 还必须扫 spec 层**(`cowork-projects-source/**` + `backups/skills_global/**`):
同一个口径常常同时写在代码和 LLM 规则文本里,只改代码 = **人机两套口径分裂**,
而**全量 pytest 全绿也拦不住** —— 没有任何测试测 MCP description 与 spec 正文。

#### 🔴 失败模式 7:粒度失配(2026-09-03 实证)

2026-09-03 给 `ifind_individual_capital_flow_daily` 接了 `source_vendor='ifind'` 的写方,而 `evidence_pack._SQL_FLOW` 当时仍只读 `'tushare'`
⇒ **这一整个 vendor 分区一度有写方、零读方**;「这张表有没有读方」在表粒度上答案仍是「有」⇒ 本节七类判据结构上看不见它
(09-04 切 iFinD 主源 · DEC-230 起表里只剩 iFinD 一家)。
🔑 **推论**:孤儿判据的粒度必须跟得上写入的粒度 —— 一张表按 vendor / 口径 / 分区分叉之后,「表有读方」就不再蕴含「你新写的那一支有读方」。

**纪律**:改了扫描方法,必须重跑 `uv run python scripts/gen_system_map.py --verify`。不过就别信输出。

---

## 2.9 · **现价的来源**:F0 几何不再走证据包(DEC-208 · 2026-08-31)

病、实证与解法的全文住在 [`MAP-DECISION.md` §N ②](MAP-DECISION.md),本节不复制(铁律 N #1)。数据侧只记一句判据:
🔑 **几何输入(价)不该依赖判断素材(富信息包)** —— `close` 与 ATR20 同一次取数(`_SQL_ATR_BARS` 首行),
结构上不可能「现价今天、ATR 昨天」;回落留痕 `shortlist_daily.px_basis`(pack / quotes / none)。

### 顺带新增的全市场事实面(`t1_gene_daily` · DEC-208)

`circ_mv_yi`(流通市值 · 原表只有总市值)/ `seal_cost_yi`(**实测**封板成本 = 近 180 天涨停日
`fd_amount` 中位 · **无涨停史 = NULL 不猜**)/ `hot_money_gene`(`limit_n`/`max_boards`/
首封时刻中位/开板次数中位/`lhb_n`)。**并进既有的 `t1_gene_daily` 那一趟(时刻见 `JOBS.md`),零新 job、零新数据源。**

⚠️ **口径陷阱两条(都靠真跑才现形)**:
- **上方套牢占比 ≡ `100 − winner_rate`**,是恒等式 ⇒ **不建列**(0203 建过、0204 撤掉)。
  同 `breakeven_p` 先例:纯派生建列 = 复制数字会漂。
- **连板数是 `limit_times`(1~14),不是 `up_stat`** —— 后者是 `"N/T"`(`3/6` = 6 天 3 次涨停),
  去掉斜杠拼成整数会得到「**最高 1223 板**」。它不报错,只是答错。

---

### 2.10 · 观察腿的「已到达」判据用哪根价(DEC-228 ② · 2026-09-11)

`ignition_watch_materialize` 06:30 判「昨收 ≥ 触发价」用 `daily_quotes` **今日之前最近一根**的 `close`(与 F0 现价同源 · 原价不复权),`query_pending_rulings.ignition_reached_await_court` 用同一根;昨收缺 ⇒ 判不出 ⇒ 照挂(不猜)。庭已否集 = `decisions(candidate_verdict, reject)` ∪ `trigger_ledger(court_ruling_kind='dispose')` 近 5 个交易日(`trade_calendar` 回推,不是 7 个自然日)。
除权:挂腿前先跑 `reconcile_key_stock_exright`(因子腿 = `adj_factor` 锚日 vs 今日跳变 · 公告腿 = 今日除权且已实施、日线未落)把方向图四价按交易所前收盘公式折算,再在同一坐标上比「已到达」(`#575` · 幂等:次晨不二次折)。持仓侧 `kill_conditions` 无时点戳不折,归 `position_guard` 与持仓法庭。

---

## 3 · 口径陷阱(踩过、会再踩的)

这几条是**唯一一处写明的口径**(`CLAUDE.md` 铁律 12 指向这里),别处没有权威源,删了就会有人凭印象用错:

### 3.1 · 通用

- 🔴 **问财带日期的查询,行情列是查询日的值,不是那一天的**(2026-09-18 · ISSUE-0823G ② 治本时查出):「{d}龙虎榜 … 收盘价 涨跌幅 成交额 换手率 流通市值」里买卖额 / 净额 / 上榜原因是 {d} 的,**收盘价 / 涨跌幅 / 成交额 / 换手率 / 流通市值是发起查询那天的**。09-17 切换夜整表回补后历史行 5,425 条 `amount` / `close` 全等于 09-17 值(与同日值相等只有 16 / 66 条)⇒ `net_rate` / `amount_rate` 全错。治法:行情类列一律从本库 iFinD 同日行取(`daily_quotes` / `daily_basic_daily`),本库缺行写空、不冒充;只有 trade_date == 查询日才允许用问财的行情列(原 `ifind_lhb` 模块头 · 2026-11-06 龙虎榜换 tushare 单写后写方 `src/fetch/tushare_lhb.py` 照旧「本库同日行优先」,tushare 给的是那一天的值,只有窗口榜 `amount` 是区间累计、不回退)。**任何用问财做历史回补的写方都要按这条自查**(它对 `ths_wc` 是通病,不是龙虎榜专属)。存量已 `--repair-quotes` 重算;台账存档 ISSUE-0823G 的 verify SQL 每日对账。

| 字段 | 陷阱 | 正确做法 |
|---|---|---|
| 🔴 **「之后表现」换尺**(DEC-338 · 前向收益表 `forward_returns_daily` · 2026-11-23) | 换尺之前全仓有 16 处各算各的「之后表现」,其中五处用未复权价(周会读口 · 执行官自评 · 三段账 · 放量哨 · 对照基线 · `inventory/B2` §6),基价时刻也各有各的定义;更隐蔽的一层:按**买不到的价**(收盘封死的涨停价 · 次日一字开盘价)算出来的优势不是优势 | 机会账 · 夜里结算 · 执行官读数复核 · 周会的「之后表现」**只经** `src/db/forward_returns.py::forward_from_price`(复权只用 `adj_factor` 比值 · 第 N 日按交易日历数、停牌那格空并记进 `gaps` · 带 `c0_sealed` / `o1_buyable`);换尺那天记进各读方的列说明,**历史行不重算** —— 读跨换尺日的序列先看列说明是哪把尺 |
| **「换手」三口径**(DEC-261 · 2026-10-02) | 名义换手 `daily_basic_daily.turnover_rate`(÷ 流通股)· iFinD 自由流通换手 `turnover_rate_f`(÷ `free_share`)· **有效换手** `stock_game_state_daily.eff_turnover_pct`(÷ 流通股 − 锁定类持股 · F1 口径)三个数三个分母;002487 09-30:15.1% / 25.0% / 25.04%(`top10_locked`)| 读有效换手先看 `eff_float_basis`:`free_share_fallback` 的行 = 第二个数,不是第三个;跨 basis 不比;前十大只有 531 只 × 2 季,多数票就是回退口径 |
| **`consensus_report_rc.tp`**(DEC-263 · 2026-10-03 干跑抓到) | 列注释原写「目标价」,**实为 tushare report_rc 的利润总额(万元)**(000733 一行 tp=151,500 vs np=128,700);第一版卖方目标价中位把它印成 N 元 | 券商目标价读 `max_price / min_price`(每份取中点 · 近 90 日 38,362 份里 9,144 份有 · 按票算近 180 天覆盖 61.2% · **只有 `min_price` = 单点目标价**,最大宗形态);`tp` 表列名没改,读口返回时改名 `total_profit`(`tp/np` 全表中位 1.1833 = 1/(1−所得税率));`orgs_n=0` 是低覆盖小盘的常态**不是故障**;同一研报按预测年度拆多行 ⇒ 每家券商只取**最新一份**,不去重会把一家数三遍;两库列注释已订正;任何「目标价」读数先核量级是不是股价量级 |
| **业绩预告类型 / 预告净利**(2026-10-12 · iFinD 补源真调) | 问财「业绩预告类型」是同花顺词表不是交易所标准词:同一事件 tushare「预增 / 预减 / 首亏 / 续亏」= iFinD「大幅上升 / 大幅下降 / 预亏 / 增亏」(688177 上年亏、本期亏更多:tushare 续亏 · iFinD 增亏 —— 同一个词「增亏」两家用法不同);问财预告净利与上年同期单位**元**,表里**万元** | 补源行入库前映射(`ifind_earnings_forecast.map_forecast_type` · 认不出或缺符号留 NULL)并 ÷1e4;按类型分组的读数照用 `forecast_type` 不必分供应商,要看原词去问财现查 |
| **iFinD `report_query` 同日窗 `-4001 no data`**(DEC-264 · 2026-10-03) | 五只票查当日公告返 `errorcode=-4001 errmsg=no data`,`ths_report_query` 按故障抛 ⇒ 盘中公告流第一版把「今天没公告」记成「拉取失败」 | 读层对 `-4001 / no data` 当**空结果**(debug 不 warning);17:15 `announcement_job` 回看 5 日窗很少撞到,盘中同日窗是常态 |
| **`mcap` / 市值** | 两种「总市值」长得一样:① 旧码按腾讯报文**下标**取数,`vals[44]` 其实是**流通**市值(DEC-230 §6.3 下标取数已全删,同型错位在任何按位置取数的地方都会复发);② iFinD 日 K `ths_hq totalCapital` 把 H / B 股按各自股价**求和**(CATL 14,411 亿 vs 14,135 亿) | `mcap_yi` = **总股本 × A 股价**(= 实时 `ths_rq totalCapital` 口径,与 `daily_quotes.mcap_yi` 同口径)。iFinD 实时口**没有流通市值** ⇒ 流通只有收盘口径 `daily_basic_daily.circ_mv_yi`(`query_daily_basic`)。任何输出含市值 → 先走 `get_realtime_quote_extended` 真核 |
| **`pe_static`** | 名字叫「静态」,实为「**市盈率-动态**」= 最新报告期净利年化(iFinD `ths_hq pe`),不是上年净利、不是真 trailing;DEC-230 切换前的历史值两种口径混写,已**置空**(口径起点 = 切换日) | 判贵/便宜**只能用 `pe_ttm` + forward EPS**。`pe_static` 只读方向。⚠️ 峰值季年化 = 假便宜;`pe_ttm < pe_static` 会被误读成「改善」,那正是 XXXXXX 那次判错的读法。实时工具里的 `pe_static` 是昨收值按现价等比换算,带 `pe_static_as_of` |
| **PE / PB 估值底座与分位** | ① iFinD `ths_hq` 的估值列按**报告期末**对齐 ⇒ 查历史日期会用上当时还没披露的报表(look-ahead · 披露窗口内 300 票抽样几乎全不一致);② **亏损股 PE 存负值**(DEC-230 D1 · tushare 时代存空)⇒ 空 = 无数据、负 = 亏损;③ `daily_basic_daily` 现查最早 **2019-01-02**(DEC-321 T-7 · 现查 @2026-11-01:2019~2023 行 `source_vendor='tushare'` · 2024 起 `local` · 近段 `ifind`)⇒ 跨段算分位先标 vendor(tushare 与 iFinD 的 PE 时点值有差 · §5);④ **DEC-241(2026-09-25)起估值历史 = 本地复算**(`source_vendor='local'` · 公告日时点 · 与 iFinD 真日更行逐列对账 pe 99.8 / pb 99.9 / ps 99.6 / dv 99.8),iFinD 只写 15:30 日更行;iFinD 21:10 回补过的 07-07 ~ 09-16 行里 `dv_ttm` 是回补当时已知的分红(**非时点**),pe / pb / ps 是时点值 | 估值列只认**时点指标**:iFinD 行 = `ths_bd` 日更,local 行 = `valuation_local` 按 `announcement_date`(缺则法定截止日)复算,同一口径(DEC-241 §2);读方一律「≤0 = 亏损」;分位走 `query_daily_basic(mode='percentile')`,比率类只取 >0 ⇒ 亏损股当期分位返 **`None` 不是 0**(返 0 会被读成「一年最便宜」),返回体带 `window_requested_days` vs `window_actual_days`;`daily_quotes.pe_static` 不能当 trailing PE 用 |
| 🔴 **`quantity_pct`(成交回报 / 减仓决策的「量」)**(2026-09-16 · XXXXXX 卖出登记事故) | 同一个字段名两种口径:买入类 = **账户权益占比**,减仓类 = **占现持仓的比例**;LLM 周围所有数(目标权重 / `position_before` / 卡面)都是权重口径,它自然把「15.35% → 7.67%」填成 0.0768,`record_execution` 按「占持仓 7.68%」结算成 N 股(真实 2754)。裁决庭两个月里从对口径漂到权重差再漂到不传(PG 只读扫 27 条 reduce:10 / 3 / 8),`_map_action_to_pg` 的派生兜底把漂移**遮住了** | **卖出侧股数为主**:成交回报与执行类 trim 一律传 `quantity_shares` = 券商成交股数,`quantity_pct` 只作核对(缺股数即拒,回执把三种口径各折成股数印出);减仓冲正 = 精确逆运算;买入冲正 WAC 只取能精确的口径,判不出保持现值。审计件 `docs/audits/AUDIT-2026-09-16-fill-ledger-unit-defects.md` · 交接边 `HANDOFF_SEMANTICS.md` §3 |
| 🔴 **`daily_quotes.close` vs `daily_quotes_qfq.close`**(2026-09-02 · DEC-212 §N) | 底表不复权:除权日在系统眼里是一根真实暴跌(XXXXXX 除权后 ATR20 N → N · 688267 一日 N 超科创板限);两处**同名 `close` 不同物**。复权因子 = tushare 官方 `adj_factor` 单源(DEC-321 · 全史已回写);旧 iFinD 后复权口径**基数不同**(600018 iFinD 20.85 vs tushare 1.737) | 跨日比价(涨跌幅 / 位阶 / MA / ATR / t_n alpha / 振幅 / 涨跌面 / 溢价 / 相关)读 **`daily_quotes_qfq`**;现价(卡面 / `entry_ref`→RR→仓位 / 筹码成本档 / 公告日折算)读原价 **`close_raw`**;复权侧 NULL 时**禁 COALESCE 回原价**(未知不许冒充已知);**两家因子禁混写** —— 混写会让前复权价错整倍(写方入口有基数闸 · DEC-321) |
| **股票名** | 凭训练数据/拼音相近写名会错(科华→沪电、双乐→双杰) | 任何输出含 code+name → 真核 `get_realtime_quote_extended` 或 grep PG `stocks.name`。`record_decision` 闸门 12 已代码层 enforce |
| **持仓** | 文档里的持仓代码只是写文档时的快照 | 永远走 MCP `list_active_holdings`(PG `holdings` = 单一真相) |
| 🔴 **`daily_quotes.adj_factor` 供应商基数会翻面**(2026-09-23 · `#748` · ISSUE-0831D 第三次转假 · 🔴 **DEC-321 起因子整段单源 tushare,全程连续,翻面机制不存在了;下面是换源前的病历,写方入口另有基数闸**) | iFinD 对重整转增股(600734 / 603030)的后复权基数**隔日翻面**(09-14~18 = 6.53 · 09-21/22 = 10.51 · 09-23 = 6.53),`daily_quotes_qfq` 以最新行因子做分母 ⇒ 历史行出现 ±40%~70% **幻影跳变**(原价一天只动 −10%~+3%);DEC-230 切换日 09-18 的接缝同型 ⇒ 「因子 ≠ 昨天」对全市场成立,XXXXXX 被按除权重置保护位 | **因子跳变 ≠ 除权**:真除权原价与因子**同跳**(`abs(ln(close/prev_close) − ln(prev_af/af)) ≤ 0.30`),基数翻面只有因子跳;15:30 写方 `repair_adj_factor_seams` 每晚把跳变码近 45 日按 iFinD 当下序列重取(幻影最多活一天),`position_guard` 因子腿 / `ISSUE-0831D` 判据都要原价缺口互证 |
| 🔴 **问财两融按 T+1 增量放出**(2026-09-23 · `margin_detail_daily`) | 09-18 06:31 取到 2,002 行、09-22 09:20 取到 3,872 行,当日下午再问同一天各返 4,448 / 4,450;「有 iFinD 行 = 已写过」把半张表当整张 ⇒ 两融汇总偏低;06:30 `morning_backfill` 早于发布 ⇒ 每天「假成功检出」ERROR | 完整性按**窗内最大行数 × 0.9**判(`ifind_margin.is_partial`),部分发布日下一班(09:20 / 19:40)重取;两融不在 06:30 判 stale(`available_after=09:25`)|
| 🔴 **质押比两个口径**(`#747` ② · 2026-09-23) | `pledge_stat_weekly.pledge_ratio` = 全公司质押 ÷ **总股本**(红旗第一腿 hard 50 / advisory 30 —— 档名是旗表里的分档;DEC-341 起质押这面旗不论哪一档都只是票卡必答读数、不拦买入,硬旗只留走不掉类:退市 / ST 类〔按当天简称判 · 资不抵债同属这一面〕· 立案 · 审计意见无法表示或否定;读库失败 = 缺数据 ⇒ 必答,不是直接拒也不是放行 · `redflag.hard_no_bet`);`pledge_holder_latest.pledge_pct_of_holder` = 某股东累计质押 ÷ **该股东持股**(tushare `pledge_detail` 最新公告行 · 平仓风险看这个)—— 603636 同日 22.11% vs 66.27%,挑战 agent 引的 79.50% 是后者的旧值 | 两个量并排印、detail 写口径;**不许拿持股口径去比总股本的线** |
| 🔴 **strata 桶名是分位位置 · 边界按板幅**(2026-09-23) | `pre5_bucket / pre20_bucket` 的 `stratum_value` 09-23 起是 `>p90` / `p75~p90` / `p10~p75` / `<p10`(pre20 下两桶 `-p75~p75` / `<-p75`),百分比边界按该票板幅查 `ignition.BOARD_STRUCTURE`(主板 −9/+6/+13 · 20 板 −9/+10/+19 · 30 板 −8/+13/+25 ·用户拍板 A);之前 score_date 行是旧字面 `>+15%` …(主板口径) | 跨 score_date 比较先对齐边界;周会念返回体里的值,不按记忆写;要知道百分比看 `board_thresholds` |
| 🔴 **资金流累加窗跨 2026-09-17 换源日 ≠ 混口径**(`#737` 曾误判 · DEC-252 撤回) | 两张板块表 05-06 起已在 09-17 切换夜 + 09-21 回补**整段按 iFinD 成分求和重算**(created_at 全部 ≥ 09-17 · 半导体 09-16 行 = 135.9 即 iFinD 值)⇒ 跨 09-17 的窗**不是**混口径;「207 亿 vs 135.9 亿」说的是 09-17 前写的**旧报告**里的数字。`#737` 把工具描述里那句读成表内容,加了假标记,ICR 09-27 因此把全部 10 / 20 日窗降格为「只作方向」 | 现行 `mixed_caliber=true` 只表示**窗内有东财成分求和兜底日**(`dc_fill_days` 点名 · DEC-252)⇒ 方向与排序照读,**贴阈值(±15% 内)的条款结算等 iFinD 回补** |
| 🔴 **资金流 z 榜的「本窗」**(`query_industry_flow` / `query_concept_flow` `order_by='zscore'` · 2026-09-21 · `#707`) | 窗尾此前锚在**日历**最后交易日,写方停更(基础池烧穿 / 混跑缺口)那几天 `snapshot_date = 日历日` 一行都没有 ⇒ 四种参数组合全返空,ICR 把「发现腿失效」误归因为 baseline 不足 | 窗尾回退到**表内最新日**、窗首按交易日历同宽重取;行必带 `window_end_source`(`calendar` / `table_latest`)+ `calendar_window_end` + `stale_trading_days` —— `table_latest` 就是「旧窗」,读方按缺位标,不当没有 |
| 🔴 **兑现价 vs 前复权最高价不同基**(`exit_quality_daily.target_touched` · 2026-09-21 · `#715`) | `realize_target` 是**锁价那天的原价**,`daily_quotes_qfq.high` 是**前复权价**;锁价后一次除权(10 送 10 差一倍 · XXXXXX 07-29 小分红差 N)就把「到过」判错 | 目标价 × 锁价日 `qfq_ratio` 换到同基再比(`meta.target_qfq` / `target_qfq_ratio` 留痕);`price_basis='raw'` 时 ratio=1 同口径 |
| 🔴 **股东户数的「户」**(`shareholders_history.shareholders_count` · 2026-09-21 · `#710` ⑤) | 新股上市后首期,东财 `stock_zh_a_gdhs` 把**发行前股东名册**(几十名法人 / 持股平台)当户数返回(XXXXXX 08-29「60 户 · 户均 N 亿股」,真值 N)⇒ 「户数回升 / 骤降」读数全是假的 | 写方 `plausible_holder_count`:<200 不入库、计数 `skipped_implausible`;读到几十户的行先当名册口径,不当持股集中 |
| **雷达 z 的窗与 `as_of`**(`sector_state._z_today` · 2026-09-21) | 回补历史日时 SQL 曾不带上界,读到表里**最新**一天的窗 ⇒ 09-17 与 09-18 的 z 逐位相同、翻转全记在前一天 | `snapshot_date <= as_of`;回补顺序按日升序跑,`flipped` 才是真翻转 |
| **筹码五主体的 `nt`** | 宽基成分读 `index_membership_monthly`(周一 18:45 tushare · 四个指数都有快照才用 · 否则退 `config/index_membership.yaml` · DEC-321);旧中文名叫「国家队」,**与数据方向相反** —— 它是宽基 ETF 活跃度,不是汇金持仓;实证 2026 年高分位可能正对应**净赎回**(基金季报:核心宽基份额回落 −N 亿) | 中文名 = **宽基ETF**(DEC-177 改)· 卡面**禁写「国家队在买/护盘中」** · `nt=0` 意思是「不在四大宽基」,不是「国家队没买」 |
| **`cls_telegraph.publish_ts` vs `created_at`** | `publish_ts`=**发布**、`created_at`=**到达**,两者在外媒上差一个数量级:外媒(bloomberg/reuters)60min 抓一次,到达延迟 **p50=31.7min · 68.1% 超过 20min**;中文源 p50=3.1min。⇒ **任何用 `publish_ts` 取近窗的读法,对外媒等于结构性看不见** —— 仿真实测盘中外媒 **76.3%** 从未进过哨兵候选集 | **「最近有什么新闻」= 按 `created_at` 取窗**(读「我还没看过的」),再用 `publish_ts` 做**限龄护栏**(现 90min,按外媒到达 p90=66.8min 定)。只有做「某时点的历史还原」才按 `publish_ts` 筛。实测见 `docs/audits/RESULT-2026-08-15-E-cls-telegraph-loss-channels.md` |
| **快讯截断:全局 LIMIT vs 分源/分票配额** | 全局 `ORDER BY … LIMIT N` = **跨实体挤兑**:量大的源/票会吃掉量小的。2026-08-04 路透光模块禁令独家消失就是这么来的;`evidence_pack` 08-14 实测 551 行 > LIMIT 500,4 只票的快讯被别的票挤成空 | 截断一律做成**分实体配额**(`event_sentinel` 按 `source` / `evidence_pack` 按 `code`),全局 LIMIT 只留 runaway 硬顶。**「空」必须真的等于「没有」** |
| **`holder_type` 找私募** | 23 种真实取值里**根本没有「私募」**(自然人 / 一般企业 / 开放式投资基金 / 其他金融产品 / 投资公司 / …)⇒ 按 `holder_type='私募'` 过滤 = **零命中且不报错**;「香港中央结算」是**陆股通通道不是机构** | 私募只能靠 `holder_name` 形态识别;机构增减持统计排除香港中央结算,否则会把北向算成机构(两条有测试钉住) |
| **一致预期修正方向** | 按 `eps` 绝对值同比 —— **送转即被读成下修**(已实证造成一次错误减仓:XXXXXX · 2026-08-14 · 受害面 **248 只** = 有券商覆盖 ∧ 近 180 天股本变动 >15%) | 方向 / 幅度 / 上下修家数一律按 **`np` 净利润(股本中性)** · 旧值留 `change_pct_eps` 供审计;MCP 与证据包 seg2 **必须同口径**(只改一处,两条路会给出相反结论) |
| **行业:两根轴** | 「行业」与 `direction_key` 混成一根轴 ⇒ 按叙事邻接扩张,任意两票之间 ≤3 跳可达(六度分隔);`stock_benchmark_map.bench_level='none'`(不跟申万同行同步走)**不等于「没有行业」** | **行业按主营**(客观 · 稳定 · 闸门分母:敞口 / 集中度 / 分析口径)一律走 `src/core/industry.py::resolve`(申万 L3 · **唯一出口**)· `direction_key` 按叙事(主观 · 机会发现)。反例 XXXXXX 某股:主营环境监测、thesis 算力租赁 —— **两个都对,回答的不是同一个问题**。⚠️ **别自己 join `sw_industry_member`**(两套口径并存正是本项目反复栽的形态:`position_discount` 曾两份实现量纲不同、EV 曾两份实现差值足以翻转符号) |
| **公司资料 `industry`** | `company_profile.industry` 大量为空(iFinD 行业指标真调返空串 ⇒ 刻意未接,接了会把旧值整列抹空,比缺更坏);而 `stocks.industry` 是一次性灌的**证监会大类**,与同花顺行业(`sector_state_daily.sector_name`)按名 join 只有巧合同名命中(机会审计「所属行业雷达翻转」因此从上线起 0 条 · DEC-230 §6.20 改按 881 段成分连) | `query_company_profile` **读时 COALESCE 回退到 `stocks.industry`** · 不复制列 · 另出 `industry_source`(`company_profile` / `stocks_fallback`)自报来自哪一边;要同花顺行业走成分表,不按名字 join |
| **`share_float_unlock.float_ratio`** | 是**占总股本 %**(0060 真测),而抛压判据是**流通**口径 | 流通占比现算 `float_share × close / (circ_mv_yi × 1e8)`;流通缺 fallback 总股本口径(占总股本 15% 的解禁在流通口径必然 ≥15%,只会少报不会错报) |
| **`t1_gene_daily.negative_flags`** | 三态:true = 命中 / false = 查过未命中 / **null = 无数据源**(major_violation 全库零违规表 · delist_risk 名字前缀近似) | 把 null 读成 false = 把「没查过」当「查过没事」 |
| **`playbook_outcomes.side`** | 0213 建列,回填 `ON CONFLICT DO NOTHING` 且只碰近 3 日 ⇒ 存量旧行永远 NULL(2026-09-03 实测 169/169 为 NULL)⇒ 按 `po.side` 过滤的判据**恒 0** | 一律 `COALESCE(po.side, tl.arm_side)` |
| **`decisions.target_position_pct`** | 列名带 `_pct`,值却是 **0–1 小数**(0094 CHECK) | 与百分数比较前先换算 |
| **`decisions.decision_date`** | 列名叫 date 实为 **timestamptz** ⇒ `decision_date = 'YYYY-MM-DD'` 串等比较**恒假**(等于和当日 00:00:00 精确时刻比)· 2026-08-19 审计当场踩过一次,差点把「裁决庭没开庭」当发现报 | 按日查一律 `decision_date::date = 'YYYY-MM-DD'` |
| 🔴 **`decisions.decision_class`**(2026-09-07 · 0226) | 三值 `analysis` / `execution` / `forecast`。**读口默认排除 `forecast`** —— 不传类时它不在结果里 | 要历史胜率 / 分层读数 ⇒ 用默认(自动干净);要看猜测行 ⇒ **显式传类**。⚠️ 拿默认读数去说「档案里一共有 N 条决策」会少算猜测行 |
| **`sector_state_daily` 的 `ignite` / `inflow`** | 🔴 **DEC-301 A4(2026-10-22)起 = 真净流入**:20 日净额 > 0 ∧ 当日横截面分位 ≥0.8(点火另有匹配涨停 ≥6 一路);z 比自身历史好而 20 日仍净流出 ⇒ `narrowing`(流出收窄)。⚠️ **2026-10-21 及以前的行是旧口径**(只看 z 相对自身历史 · 10-21 inflow 116 个里 68 个 20 日净流出) | 跨这一天比状态先对齐口径 |
| **实控人 `controller_status`** | 「**无实际控制人**」曾被表达成「没有数据」:iFinD 真调成功且明确返空,而「全空内容行不写」守卫把整行丢掉 ⇒ 与「没取到」在读方眼里一模一样(红旗门宇宙 5,570 只里 367 只如此) | 三态 known / none / unknown;供应商确认返空 ⇒ 标在该 code 现有最新行上(不新写空行)+ `controller_verified_at`;`no_actual_controller` 是 **advisory 双向**旗(控制权可争夺 = 举牌 / 重组土壤 vs 治理真空),不是排雷旗 |
| **字符数** | 中文 1 字 = 3 字节,`wc -c` 与 `len()` 差 1.5-3 倍;规则文本字数读数全用字符口径 | 一律 `len(text)`,引用必须标口径 |
| **三个账本口径** | 账记真 / 胜率走 decisions / 报警档读未实现浮亏 | 三者**都不含费用与分红**,引用必标是哪一个 |
| 🔴 **「今天」在非交易日的两个含义**(2026-09-07 · 首夜实证) | `today_cn()` 是**日历日**;`limit_list_daily` / `sector_state_daily` 等按**交易日**落库 ⇒ 周日庭用 `t=today_cn()` 去查,读到的是 **0 行**,而它在终端上**与「今天全市场真的没有点火」长得一模一样** | 夜链侧任何按日取行情类表的查询,一律取 **`≤ 庭日的最近交易日`**(`latest_ignition_day` 先例),并**把用到的数据日印在产物上**;交易日限的机械产物若要服务庭,改**庭日闸**(`day_of_week=*` + 函数内 `_is_council_night`),不是靠 `trading_day_only` |

**SQL 里的裸 `%`**:psycopg 在 **SQL 注释里照样解析占位符**,裸 `%` 抛 `incomplete placeholder`,要写百分号得 `%%`。
(实证:同一次施工连踩两次,第二次是在写「禁写百分号」这句警告时又用了一个。)

### 3.2 · DEC-230 口径切换(iFinD 为准 · 读跨 2026-09-17 的序列前先看这里)

> DEC-230 原则 4:iFinD 给得了历史就**整段回补**,给不了就在表上标**口径起点日**;回补进度看行级 `source_vendor`
> (估值已补的日子 = `ifind` · 21:10 `ifind_history_drip` 每晚从新到旧往前走)。**没补到的日子仍是切换前口径**,跨段比较先看 vendor。

| 字段 / 表 | 切换带来的口径差 | 正确读法 |
|---|---|---|
| **分层胜率** `decision_winrate_strata.data_era`(DEC-259 · 0279 · 2026-10-02) | 09-17 晚切 iFinD 之前的决策是缺陷期样本;每笔决策按**庭日**(18:00 北京翻转)标 `pre_0917` / `post_0917`,并**同时**落 `all`(历史语义);10-02 之前的 score_date 快照只有 `all` 段 | 读口 `query_winrate_strata` 默认 `data_era='post_0917'`;跨段比较分两行念、**不相加**;要老序列显式传 `all`;传 post 读老快照得空表 = 口径起点不是丢数 |
| **自由流通股 / 自由换手** `daily_basic_daily` | iFinD 定义不同(与此前逐票一致率 71.6%) | 跨切换日比较先确认 `source_vendor`;🔴 DEC-321 起烧穿日 tushare 补这两列的 NULL 格(同定义 · 差在股东名单批次 · ±5% 内 86%),跨源不比小差异 |
| **股息率** | TTM 定义不同(一致率 47.1%);静态股息率 iFinD 无等价 ⇒ 写 NULL,读口不再输出 `dv_ratio` | 用 `dv_ttm` |
| **个股主力净流入** | iFinD 主力 = 特大单 + 大单(`p02026`);**不是**同花顺数据中心「资金流向净额」(第三代半导体:数据中心 +124 亿 vs iFinD 主力 +87.6 亿) | 口径以 iFinD 为准;北交所无分档;大资金流入 / 流出毛额 iFinD 不给 ⇒ NULL |
| **东财口径个股主力**(W2 · 拍板 2 · 2026-09-25 · `capital_flow_dc_daily` · tushare `moneyflow_dc`) | 东财主力 = 超大 + 大(与 iFinD 同定义不同源):09-24 对账 5,209 码相关 **0.973** · 秩相关 0.950 · 符号一致 91.1% · \|净额\| > 5,000 万的 586 码符号一致 99.0% · 量级差约 9% | **非断供日是独立量**(DEC-230 原则 1):自己的表、`source_vendor='tushare'`、卡面标「东财口径」,iFinD 当日在时**不并排印**、不进阈值与分位。🔴 **iFinD 断供日例外**(DEC-252 板块 · DEC-254 个股 / 大盘 ·用户2026-09-27 拍板 A):`ifind_capflow.fill_flow_dc`(19:50 + 08:40 补漏)按上一 iFinD 齐日同一批票把本表补进 `ifind_individual_capital_flow_daily`(`dc_fill`)与大盘 / 板块(`dc_sum`)⇒ 断供日点火榜 / 周期读数 / 主线页 / 红旗资金腿 / `chip_persona` / 扳机 / MCP 个股工具**都读到它**,每个读数印「含东财替代 N 日」,iFinD 回补自动换回;证据包 `dc_only` 当日独立读数只在补位行还没写时出现 |
| **L2 四档毛额 / 通达信口径 / 同花顺涨停榜 / tushare 游资**(W3 · 拍板 5 · 2026-09-26 · DEC-246) | L2 `moneyflow` 是沪深主动买卖四档**买卖分开**的毛额(iFinD 只给净额)· 通达信 `bak_daily` 原单位(手 / 万元 / 亿 · 强弱度 % · 攻击波 %)· 同花顺涨停榜封单额 09-24 与 iFinD `fd_amount` 51/51 一致、开板次数只 23/29 一致(口径不同)· tushare 游资同日 244 行 vs iFinD 28 行,交集 15 净额 ±1% 一致 14 | **全部独立量 · 新表新列**(DEC-230 原则 1):阈值 / 分位只在各自序列内算;涨停池 / 派系表**只核对不替换**;篮子读数不改 `chip_persona` 权重 |
| **筹码换源**(2026-11-06 · DEC-329 ·用户11-06 拍板 · 审计 AUDIT-2026-11-06 §3.1② / §3.3 · W5 DEC-247 起两套并存) | 与 iFinD 筹码是两套近似模型:09-24 同日 5,557 码 获利盘相关 **0.918** · 中位差 +1.3pp;换源前最后 21 个交易日(10-09 ~ 11-06 · 116,922 对)相关 0.896 · tushare 高 2.7pp(中位)· \|差\| 中位 5.2pp · **逐日中位差 0.8~9.5pp,涨势日差得大**(11-05 9.5);宽度新式 (95−5)÷50 与 iFinD 旧式(九成区间宽 ÷ 中点)同日相关只有 0.52 | **换源 = 换口径**:跨 2026-11-06 读获利盘 / 宽度序列先看是哪张表(`t1_gene_daily.gene_note` 写明分界);分位 / 阈值只在 tushare 序列内算(代码里没有拿获利盘比的机器门槛 · 现查 @2026-11-06);明细只存观察面 |
| **技术因子截面分位**(W7 · 拍板 9 · 2026-09-26 · DEC-248) | tushare `stk_factor_pro` 与通达信公式逐位一致;截面分位是**当日全市场** PERCENT_RANK(不是自身历史分位)—— 与 IC 研究的截面口径同向;MTM 为价差原单位(高价股偏高 · 与 IC 研究同列) | 三处读方同一把尺;09-24 全市场 ≥2/3 高分位 379 只(6.8%)· 3/3 99 只;要换 `mtm ÷ close` 归一化先重跑 IC |
| **大盘 / 行业 / 概念资金流**(🔴 DEC-252 / DEC-254:iFinD 当日个股行缺 ⇒ 19:50(+ 08:40 补漏)板块行 = 东财个股按同一 iFinD 成员求和、大盘行 = 补位行全 A 求和 · 都标 `source_vendor='dc_sum'` · 雷达格印「东财」· 大盘只读方向(n=4 量级 0.70~1.55 倍)· iFinD 回补覆盖回主源) | = 成分股 iFinD 个股净额**求和**(板块数 ≡ 成分个股之和 · 大盘 = 全 A 求和,不是东财口径大盘资金流)· 历史用**当前成分**回算(iFinD 无历史成分 ⇒ 幸存者偏差) | 旧表口径完全不同(半导体 09-16:数据中心 207 亿 vs 求和 135.9 亿),切换前后不可混比 |
| **申万 / 宽基估值** `sw_industry_daily` · `index_valuation_daily` | **DEC-241(2026-09-25)起 = 财报直算**:Σ市值 ÷ Σ TTM 归母净利 · Σ市值 ÷ Σ 普通股股东权益(输入 `valuation_local_daily` · 亏损如实进分母)· 当日本地行 < 5,000 退回旧 Σ(市值 ÷ PE_TTM)· 行上 `valuation_basis`(`local_ttm_sum` / `pe_sum`)· 不用 iFinD 指数估值指标(报告期按查询当下固定 ⇒ look-ahead · 无 TTM 档)· 历史按当前成分回算;静态 PE(LYR)仍旧式 | 🔴 旧式 Σ(市值 ÷ PE) 在 tushare 段把亏损股(PE 空)整个剔掉(同一天全 A 整体 PE iFinD 21.36 vs 用 tushare 个股值算 17.08;钢铁 76 vs 21)—— 这正是改财报直算的理由;2024-01-02 起全段已按本地口径重算,**读方辨口径看 `valuation_basis`,不再按日期段** |
| **龙虎榜** `lhb_inst.side` · `actions` | `side` 存 `buy` / `sell`(tushare 曾存 0 / 1,而 `cycle_readings` 一直按 buy / sell 计数 ⇒ 游资 / 机构席位数**自上线起恒 0**);上榜原因文本 2026-09-17 ~ 11-06 按 iFinD 措辞。🔴 **2026-11-06 起换回 tushare 单写**(`src/fetch/tushare_lhb.py` · 见下一行)| `actions` **只收单日榜**(三日榜是三天累计额,混进「席位 × 日」净额就是重复计);`营业部类型` NULL ≠ 机构(§5 龙虎榜行) · 🔴 `actions` 席位归属(2026-10-30用户拍板):三层严格匹配(原名 · 别名 · `seat_key` 归一相等),去掉前 8 字 ILIKE(10-26~30 共 755 个名字 95.5% 错配);同票同日「机构专用」多家按金额编号各一行(`机构专用#2`);历史由 `scripts/rebuild_actions_from_lhb_inst.py` 从 `lhb_inst` 重建(2026-06-05 起)|
| **龙虎榜换 tushare**(2026-11-06 · DEC-329 ·用户拍板 · 读跨首个 tushare 数据日的序列前看这一行)| 写方 `src/fetch/tushare_lhb.py`:19:00 `top_list` / `top_inst` 全市场各一次整日替换 + 21:05 同源复取重写(与 19:00 的上榜只数 · 席位行数 · 净额差记 `tushare_backup_daily` 的 `lhb_recheck` 行 → 18:20 日报 W4 段 ·「19:00 是否发全」每日读数)· **原因文本 = tushare 原文**(「日涨幅偏离值达到7%的前5只证券」vs 问财「…达7%的证券」)· tushare 一个原因一行 ⇒ 同票单日原因按 (买额, 卖额, 净额) 相同**并成一行、「;」拼接**(与问财段同粒度 · 否则同日相加 / 席位计数翻倍)· `dept_type` 新行恒空 · 席位营业部名括号全 / 半角两写(问财全角、tushare 半角)⇒ `seat_key` / `seat_sql` 折叠 | 席位身份**新旧行同一判法 = 只认派系名**(规则 `data.lhb_seat_identity_by_faction` · `lhb_pg.seat_identity`):周期读数「游资买N卖M」· 博弈表身份净额 · 主线卡位票首棒都不再读问财营业部类型 ⇒ 读数整体比 11-06 以前印的小(10-20 ~ 11-06 问财标游资 2,638 席 vs 派系名 762 席 · 口径变了不是游资变少)· 窗口榜占比主写方直接取 tushare(原 20:20 `fix_window_rates` 退役)· `get_lhb_detail` 改读库(18:05 探针不再扣行情池)|
| **两融汇总** `margin_summary_daily` | = iFinD 逐只(股票 + ETF)按交易所**求和**,**比 tushare 口径的交易所汇总低约 2.35%**(2026-10-30 数据彻查实测 · 旧文写的「0.72%」已过期;已知缺口之一:`margin_detail_daily` 缺 259 只深市 ETF · 公布额另含债券)= **另一个量** | 不与交易所公布总额混比;引用这个差别前先现查 |
| **筹码** `chip_distribution_daily`(🪦 2026-11-06 写方停用 · 只剩 2025-01-02 ~ 2026-11-06 历史 · 零读方) | 两家筹码模型不同(XXXXXX @09-16 获利盘 N vs N);iFinD 不给中位成本与历史高低 ⇒ 空 | 换源后宽度单一真相 = `reading_calibers.CHIP_RANGE_PCT_SQL` = (95−5)÷50 分位(原「分母 = 90% 区间中点」随 DEC-230 D7 筹码项退役);`realize_clues.chips` 旧子键 `chip_range_pct` 是 70% 区间,读方不读旧子键 |
| **宏观** `china_macro_monthly` | `GDP_q_yoy` = **当季**同比,tushare `GDP_yoy` 是**累计**同比 = 另一个量(换名 · 同一键两义禁止);PMI 留 tushare 单源;社融 / SHIBOR / LPR 停写清出 | 按 `source` 分类读(`query_china_macro` 描述) |
| **AH 溢价** `ah_premium_daily` | 旧写方汇率 0.91 自 2026-05 写死、只 29 对 ⇒ 溢价率低估约 (1+溢价)×5.6%(600028 @09-16 旧 24.19% vs iFinD 31.24%) | 汇率 = iFinD 人民币价 ÷ 港币收盘;切换时整段重灌 |
| **大宗** `block_trade_history.premium_rate` | 列是**小数**(−8% 存 `-0.08`)· `deal_volume` 股 · `deal_amount` 元 | 🔴 拿 `-8.0` 比小数列 = 命中 0 笔且不报错(`early_footprint` 深折价腿 07-04 上线起每月真实 800~1,900 笔全漏) |
| **ETF 份额** `etf_fund_daily` · `etf_quote_daily.fd_share` | 旧 `fd_share` **整体晚一天**(裁判 = 2025-04-07 / 08 汇金放量:问财份额 +47.4 / +44.4 亿份落在成交 6,561 / 5,854 万手那两天)⇒ `chip_persona` 近 5 日申赎 / 证据包 nt 段此前读的都是前一天 | 问财第 D 天 = 第 D 天收盘后份额;切换时整段重写 |

---

## 3.9 · 🧭 认线的数据(DEC-306 一票一源 · 2026-10-26)

| 证据档 | 表 | 口径 | 截止 |
|---|---|---|---|
| −1 模型裁定 | `stock_line_ruling`(0316 · 写方 MCP `record_line_ruling`)| 一行 = 一次裁定 · 同数据日几场都裁 ⇒ 最后裁的那场 | 数据日(盘中 = 今天) |
| 0 涨停 / 炸板原因 | `limit_list_daily.reason`(盘中 = 问财池当天原因)| `_split_reason` 拆词 · 第一个题材词最强 · 词先按词族归一(`REASON_TOKEN_FAMILIES` · 2026-10-28 起 43 族 · 一个词沾几族按最靠右的触发词归 · 审过不并的泛词见 `REASON_FAMILY_NOT_MERGED` · 新的「同线写法不同」由 18:20 日报【切簇词族 · 候选】列出 · 证据 `docs/audits/evidence/2026-10-28-word-families/`)| 近 10 个数据日 |
| 1 板块异动快讯 | `cls_telegraph`(`matched_codes` 含本票 · 标题「X板块 / 概念 + 动作词」)| `flash_words` 读出板块名 | 发布 ≤ 数据日 15:00 · 入库 ≤ 15:30 |
| 2 自家消息(**只作旁证 · 单独不定线** · DEC-310)| `cls_telegraph`(主句以本票名开头)· `company_announcement` | `mention_words`:标题里点到的线名 / 词族词 —— **不参与定线**(`_with_news`):其余证据定了线 ⇒ 同线 = 旁证 · 更新且指别的线 ⇒ 待裁「暂按旧线」;其余证据什么都没有 ⇒ 无线 + 待裁(点到的线写进待裁原因交研判场)| 同上 |
| 兜底 主驱动 | `stock_main_driver_daily` | 板块码 / 近义 / 名字按说法词同一把尺 | 数据日之前最近一行 |

🔴 口径陷阱:① 研报不进(业务敞口 = 挂名同类)② 快讯常写行业大名(「机械设备板块」)⇒ 对不上就当没说,不挡更旧的原因 ③ 收盘后发的说法归下一场(`evidence_day`)④ 回补进库的快讯不算(入库截止)⇒ 夜里各读方与次日快核读到同一份。读口 MCP `query_line_attribution` = 证据包「🧭 归属页」同一函数。

🆕 **DEC-333(2026-11-11)· 归属页「待裁」多一类,读数不进认线证据链**:候选面里未入线的票另读 `decisions`(`court_prerank` 预裁行 · 庭日最新那批 · 未作废)的 `face_sources` · `daily_quotes` 数据日收盘 ÷ 上一行收盘(与大涨不封板同一把尺)· `stock_main_driver_daily` **数据日那一行**(认线兜底照旧读数据日之前那行)· 窗外最近一次 `limit_list_daily` 原因 / `stock_line_ruling` 裁定 —— 只决定交不交研判场裁(`line_attribution.unlined_review` · 规则 `line.one_stock_one_source`),归属不改;读失败 ⇒ 这一类照旧未入线、归属页如实印一行。⚠️ 口径陷阱:20:08 建包时「候选面」还是昨夜那批预裁行(今夜预裁 20:10 才跑),23:35 研判场前重建才是今夜那批。周会读归属页附表「候选面未入线占比」(分母 = 每庭日最后一班预裁行 · 未作废 · 市场源 / 研究源两行)—— 不读归属页全表的比例(全表含研究关键票 / 主线页成员 / 龙头 · 铁律 51)。

## 4 · 数据源与应急

- 🔴 **iFinD = 唯一主数据源**(`DEC-230` · 2026-09-17 拍板 · **当晚已切换**:scheduler 跑新代码、生产库迁到 `0251`;
  DEC-230 §7 余下几步〔板块存量切换 / 复权因子历史 / 申万 / 大宗 / 机会审计回放 / skill 复算〕于 09-21 基础池重置后执行完 · `pending_work #688` resolved 2026-09-21 · 现查):
  **一类数据一个源、一张表一个写方**,读口不再在多家之间选源;口径以 iFinD 为准,我们的表跟着改(列名 / 单位 / 定义 · 切换差异见 §3.2)。
  - **没有 fallback 链**:原 `fallback._CHAINS`(日线 / 分钟线 / 大单 / 股票列表)与 AKShare / BaoStock / mootdx / Tushare
    四个适配器已删除;盘中报价唯一出口 `ifind_realtime`,日频由各 `src/fetch/ifind_*.py` 单写方写。逐表写方 → `generated/TABLES.md`「写方」列;yaml 补数链 → `generated/DATA_SOURCES.md` §1。
  - 🔴 **DEC-321(2026-10-31)**:额度卡住以 tushare 为主、填满并标来源 —— 烧穿日 `tushare_eod_fill` 补 `mcap_yi` / `total_shares` / `pb` / `pe_ttm` / `pe_static` 与非 iFinD 行的 `free_share` / `turnover_rate_f`(只补 NULL 格 · 周一 iFinD 覆盖不变);复权因子整段单源 tushare(15:30 优先官方值 · 17:00 / 19:40 / 20:20 换官方值 · 基数闸)。
  - **tushare = 认证列应急**(`DEC-231` 修订 DEC-230 原则 2):只写列字典 `config/data_dictionary.yaml` `tables.<表>.emergency.columns` 列出的认证列(与 iFinD 口径逐位一致或对账 ≥98.8% · W8 DEC-250 起从 yaml `emergency_columns` 搬入),未认证列留空不补;行标 `source_vendor='tushare'`、拉红。基础池两表(`daily_basic_daily` / `stk_limit_daily`)真断供时 17:20 / 19:20 `job_basic_pool_fallback` **自动**回落;其余应急表(`margin_detail_daily`)手动 `python -m src.fetch.tushare_supplement --emergency <表> --date <日>`。基础池恢复后 06:30 `morning_backfill` 按近 10 天 tushare 行用 iFinD 重跑覆盖。龙虎榜不作应急(2026-11-06 起 tushare 是它的**单一写方**,专用模块 `tushare_lhb`,不是应急认证列);复权因子已单源 tushare(DEC-321);行情池烧穿走 `quote_emergency`(下表「盘中报价」行)。
  - **tushare = 四项事实类日更备源核对 + 补缺**(`DEC-245` §6 W4 · 拍板 6 · 2026-09-26):收盘行情 / 大宗逐笔 / 同花顺板块日 K / 全 A 宇宙 每交易日 17:20 与 20:20 由 `src/fetch/tushare_backup.py` 与 iFinD 当日行逐列对账,**只在 iFinD 缺行时**按认证列补(行标 `source_vendor='tushare'` · `ON CONFLICT DO NOTHING` 永不覆盖主源;大宗只在整日 0 行时整日补;板块只认 iFinD 目录码;宇宙不写表,`ifind_eod` 取宇宙失败先退 tushare 再退本地)· 账 `tushare_backup_daily` → 18:20 日报「W4 备源核对」段每项印数(备源未到与 0 分开)· 历史日 K 缺行零配额回补 `--fill-history`。**主源不换、yaml `emergency_only` 语义不改**(备源改成 yaml kind 是 W8 接缝)。首跑抓到 09-23 / 24 大宗 iFinD 整日 0 行(`p02152` 走基础池 · −4301)。
  - **tushare = 八项独有维度的唯一源**(`DEC-246` W3 · 拍板 5 · 2026-09-26):L2 四档毛额 / 交易所异动 · 重点监控 / 通达信个股 · 板块 / 同花顺涨停榜(只核对)/ 游资明细四年史 / 旗舰 ETF 篮子 / 定增 —— iFinD 没有同一个量,不与任何 iFinD 表争写(九张新表 0271 · yaml 十二条目进 17:00 / 19:40 两班 · 更新时点未标的表 `both` + `freshness_lag_td 1`);首版全部只印读数进 advisory,18:20 日报「W3 校准」段每表每日行数 = 期望。
  - **iFinD = 业绩预告补源**(2026-10-12用户拍板 · DEC-230 §9(略)不变 · 与上面 W4 方向相反):`src/fetch/ifind_earnings_forecast.py` 问财按报告期全市场取,**只补 tushare 缺的行**(同 (code, end_date) 已有公告日 ≥ iFinD 公告日 − 3 天的任何行即不写 · `ON CONFLICT DO NOTHING` 永不覆盖 · 行标 `source_vendor='ifind'`;tushare 后到同主键行按 do_update 接管)· 每日 09:55 / 19:55 / 22:55 含非交易日(tushare 两班与补拉班之后、20:05 红旗 / 20:08 证据包之前)· 治源端缺数(603228 10-09 17:54 三季报预告 tushare 至 10-12 未收录;时窗另由 `#870` 修)· 对账 `test_vendor_parity_earnings_forecast.py` · 类型词表差见 §3.1。
  - **免费源已下线**(akshare / baostock / mootdx / 东财 / 新浪 / 腾讯 / 巨潮 / yfinance / 外挂 `akshare-one-mcp`),
    例外只有**无替代的新闻 / 期货类**(快讯 / 外媒 / 期货行情持仓库存生猪 · DEC-230 §4)—— 它们是该类的唯一源,不是备用。
    另有**一条人气榜例外**(`DEC-287 F-3` · 2026-10-13用户拍板 · W2-5 落地):东财个股人气榜经 AKShare 单源落 `hot_rank_em_daily`(`src/fetch/em_hot_rank.py` 17:16),
    只作拥挤读数进仓位与止损、不定段;它不是 iFinD 同花顺人气的备用、也不替它(两套榜并排印);**别的东财接口不借此重开**(守卫 `test_em_hot_rank::test_no_other_eastmoney_door_reopened` 钉只许这三条人气榜入口)。
  - **iFinD 给不了的类别**(用户09-17 按用量拍板 · DEC-230 §8.2):**保留为唯一源** —— 研报(东财)· IR 问答(互动易 / e 互动)·
    FRED / SEC(官方)· 东财热搜词 · PMI(tushare 单源)· EIA / USDA(期货 · 🪦 DEC-265 起它们的 MCP server 退役 ⇒ 零消费低频事实改联网现查,要常用再按「job 落表 + PG 读口」接);**停了** —— 筹码每价位明细(与 iFinD 筹码模型不是同一个量)·
    经济日历(日程联网查官方页)· 静态股息率输出 · 北交所资金流分档 · 社融 / SHIBOR / LPR 入库(无流程读);16 张无读写表随迁移 **0250** 删(删前整表导出)。
  - **披露事实类不换源**(DEC-230 §9 · 2026-09-23 补记 · 取代 §8.1「周一换 iFinD」):财报 / 预告 / 主营 / 分红 / 股东 / 增减持 / 质押 / 解禁 / 调研 / 南向 / 基金持仓 /
    券商逐家预测 / 期权 / 转债(= §8.1 四类全部)⇒ **tushare(或既有源)为主**(§9 核的理由:财报 / 股东 / 质押 / 解禁 / 南向等是交易所与公司披露的事实,各源一致,不一致的只有派生比率与及时性 · `#679` ~ `#682` 已按此销账);原则 1(模型类与行情类以 iFinD 为准)一字不变。
    它们由现写方排班写:tushare 17:00 / 19:40 / 21:30 三班只补 yaml 里**非** `emergency_only` / `retired` 的表(应急表不进排班;基础池两表的自动回落是 DEC-231 的专门 job,不是这三班);
    高管增减持与南向是 **tushare 头源 + akshare 备源**(DEC-339 · 2026-11-23 起:增减持的 akshare 那一路只补行与名字、不写职务 / 金额 / 均价;南向的 akshare 只补净额 / 累计,买卖额与恒指四列停写 · 列与历史值不动)、质押周快照仍 akshare 单源 —— 仍调免费源的 job 清单与处置 → `generated/DATA_SOURCES.md` §2
    「tushare = 认证列应急」说的是**已换 iFinD 的表**。
  - 🔴 **两个取数形态坑**(都不报错、行数看着正常):① `ths_hq` 多码一次取**多日区间**时整批时间轴从第一个码的首个有数日开始 ⇒
    指数 / 板块 / ETF 多日区间一律逐码(`ifind_eod.HQ_INDEX_RANGE_BATCH`);② 问财在当日数据未出时会把返回日期改成上一交易日、
    并把上一日的值原样放进来 ⇒ 写方一律核「返回日期 = 请求日」再写(ETF 净值 / 两融 / 预约披露日 / 涨跌停池同一纪律)。

**现役写方(按类 · 逐批事实与对账数 → DEC-230 §6)**:

| 类 | 写方(模块 / job) | 要知道的 |
|---|---|---|
| **收盘行情** | `ifind_eod`(`fetch_daily_quotes_eod`)→ `daily_quotes`(含 `pe_static`;`adj_factor` 取 tushare 官方值 · DEC-321)· `daily_basic_daily` · `stk_limit_daily` | 一次全市场调用三表同批;基础池断供 ⇒ 后两表 17:20 / 19:20 回落认证列(tushare `daily_basic` 下午晚些才发布,15:30 当场回落多半 0 行 · DEC-231);换手率单一真相在 `daily_basic_daily`(`#400`) |
| **估值本地复算**(DEC-241 · 2026-09-25) | `valuation_local`(每交易日 19:25)→ `valuation_pit_fundamentals`(时点财报底座 · 全量重建)· `valuation_local_daily`(每票每日四个估值 + 分子分母 + 用了哪一期)· 写回 `daily_basic_daily` 估值四列(**只碰非 iFinD 行 · 标 `local`**)· `daily_quotes.pe_ttm / pb` 同步 · 写回过的日子重算申万 / 宽基聚合 | **零 iFinD 配额**(修订 DEC-230 原则 4);输入 = tushare 财报四表(17:00 槽 · 上年同期按最新报告比较数反推)+ `dividend_events` 全史 + `daily_basic_daily` 收盘 × 总股本;当日与 iFinD 日更行对账 <98.8% ⇒ 软失败进日报;`ifind_history_drip` 估值段已停(只剩资金流段);周一 heal 判据认 `local` |
| **盘中报价** | `ifind_realtime`(`ths_rq` 单出口) | 扳机现价 / 放量卡 / 竞价存档 / MCP `get_realtime_quote_extended` 共用;取不到本轮不更新,不降级到任何别的源 —— **唯一例外**(DEC-230 应急条款 · 2026-10-15 夜启用):行情池周配额烧穿 `-4302` ⇒ `quote_emergency` 接管(tushare `realtime_quote` 新浪 · 失败退 Pro `rt_min` · 行带 `source` / `data_source` = `tushare_*_emergency` · 闩 30 分钟再试 iFinD)· 分钟线走腾讯 3 秒窗聚合(当日 · 无北交所 · 🔴 2026-11-06 起不再退 `rt_min`:10 次 / 天,当日空撞 187 次,且只有当下这一分钟 · 报价那一路的 `rt_min` 兜底加了进程内日额度闩 · 现查 2026-11-06)· 五档走新浪(十档读数标 `:5levels`)· 换手 / 量比 / 5 分钟涨速由 PG 基数与进程内留样派生 · 港股走 `rt_hk_k` · 板块 `.TI` = 成分等权合成(= 同花顺板块口径 · 10-15 全量核差值中位 0.00pp · tushare 无任何板块实时口)· 涨跌停价 = tushare 官方 `stk_limit`· 主动大单 / 大单档走腾讯 3 秒成交窗 `tx_tick`(全档主动;主力方向取读数表问财口径)· 竞价撤单率 / 十档 6~10 档 / 逐笔委托 / 期货期权实时无应急;全盘点 `docs/audits/IFIND-QUOTA-OUT-2026-10-15.md` |
| **分钟线 / 大单 / 盘中读数** | `intraday_bars_archive` · `intraday_bars_backfill`(`ths_ds` 1min)· `large_orders_job`(`ths_snap_shot` 3 秒档 · **盘后 16:30 + 次日开盘前 08:30 / 09:05 补 · 取数面 = 就绪包要印的票**(2026-11-06 收窄)· 不是盘中写方 · 0296 起同一批档按 5 分钟槽落 `large_order_flow_5m`)· `intraday_readings`(盘中每 5 分钟)(问财 DDE 快照 + `ths_rq` 十档) | 主动买卖分类只有最近一个交易日(下一交易日开盘前还能取 · §5)· 两张表的 `source` / `source_vendor` 照实际供数源写(烧穿日 = `tx_tick_emergency` · 2026-11-06 前那几天的 ifind 标签实为腾讯) |
| **名录 / 日历 / 基准 / 新股 / 历史段** | `refresh_stock_names` · `trade_calendar_sync` · `benchmark_jobs` · `ipo_calendar` · `ifind_history_drip` | 历史段(个股估值自 2024-01-02 · 资金流缺口)每晚从新到旧补,预算闸见下 |
| **资金流** | `ifind_capflow`(`fetch_ifind_capflow`)→ 个股 / 大盘 / 行业 / 概念四张 | **19:30**:`p02026` 16:00 只回 1,867 票、19:30 才齐 |
| **板块** | `ifind_boards`(同花顺概念 / 行业目录 · 成员 · 日 K · 周日另刷 iFinD 独有板块 · 写完当场调 `concept_taxonomy`)· `ifind_sw_index`(申万成员 / 日线 · 申万与宽基估值) | 存量切换(备份 → 重灌 → 清旧行 → 方向图按名重解析 · DEC-230 §7 第 3 步)已做完:`ths_concept_index` 全部 `source_vendor='ifind'`(1,149 行 · `adhoc_readonly_sql` 现查 @2026-10-14;09-18 切换前曾是 tushare 1,732 / ifind 363 混放) |
| **涨跌停 / 龙虎榜 / 人气** | `ifind_limit_pool`(收盘池 + 天梯 · 盘中 `fetch_limit_up_15min` 用同一份字段表)· `tushare_lhb`(`fetch_eod_lhb` 19:00 + `fetch_eod_lhb_recheck` 21:05 · 2026-11-06 起 tushare `top_list` / `top_inst` 单写 · 原问财那一问实扣行情池)· `fetch_hot_rank_ifind`(同花顺人气 17:15 → `hot_rank_daily`)· `em_hot_rank`(东财人气 17:16 → `hot_rank_em_daily` · DEC-287 F-3 单源例外) | 开盘啦已停采;涨停原因读 `limit_list_daily.reason`;天梯 = 同花顺产业题材类概念聚合;两张人气表**分表不混写** |
| **披露与公告** | `disclosure_date`(问财)· `announcement_job`(`report_query`)· `holder_transfer_scan`(`report_query`)· `ifind_earnings_forecast`(问财 · 业绩预告**补源** · 主写仍 tushare) | 财务 / 股东治理的其余项见上「还没换完的」 |
| **两融 / 大宗 / AH / 筹码 / 一致预期快照** | `ifind_margin` · `ifind_block_trade`(16:30 未出跳过 · 20:00 复核)· `ifind_ah_premium` · ~~`ifind_chips`(含 21:40 复核)~~(2026-11-06 停用 · 筹码换 tushare `cyq_perf` 19:40)· `update_consensus_tracking`(问财三年度) | 口径差见 §3.2 |
| **宏观 / ETF / 港美股** | `ifind_macro_edb` · `macro_leverage_edb` · `etf_quote_fetch` · `ifind_etf_fund` · MCP 港 / 美股日线(`ths_hq`) | PMI 留 tushare 单源 · 🔴 iFinD 行情池烧穿时美股日线应急:指数 = tushare `index_global` 现查;个股 / ETF = 读 `us_daily_archive`(`us_daily_archive` job 每 61 分钟翻一页 tushare `us_daily` 落档 · 不复权 · 2026-10-18 夜 · tushare 单次 8,000 行上限 + 1 次 / 小时限额 ⇒ 现查不够用,只能平时落档);SOX / VIX 用 ETF 代(SOXX 或 SMH / VIXY · 行带 `proxy`;🔴 供应商 tushare 2026-11-04 起整类不再给 ETF · 落档只到 10-30 ⇒ 断供日这两个代用读数取不到,`proxy` 里写明是旧档 · 台账 #1223) |
| **yaml 补充槽** | `ifind_supplement`(slot1 / slot3) | `ifind_small_cap_ranking_daily` · `actual_controller_snapshot` · `company_profile` · 清单 `config/ifind_field_mapping.yaml` |
| **新闻 / 期货(非 iFinD · 唯一源)** | `fetch_cls_telegraph_5min` · `fetch_foreign_news_hourly` · `refresh_company_english_names` · `scheduler.runtime_jobs` 期货各档 · `index_futures_basis` | DEC-230 §4 拍板保持不动 |

- 🔴 **日常取数没有预熔断**(2026-08-29 夜用户拍板(略)):
  `is_quota_tripped()` 与三处调用点已**物理删除** —— 那道闸跳过 iFinD ⇒ 落免费源 ⇒ **换口径**,而且只在大回补那种真正需要数据的时刻触发。
  真烧穿看服务器侧返回的超限错误码(那是事实,不是预判)。
  **多日回补例外有闸**:`ifind_http.enable_history_budget`(只在多日回补入口开)· 所属池用量 ≥ **周配额 − 到下周一 00:00 实盘预留**
  (`quote_quota_guard.history_spend_ceiling`)即抛停,**不设比例封顶**(用户2026-09-17:(略)是自己压低上限 · `#693`);
  18:20 日报【iFinD 配额】印「本周剩余 N 个交易日 · 余量 ≈ 可撑几日」,撑不到本周最后一个交易日即拉红。
  🔴 **用户2026-10-03:(略)** —— 自设的配额闸只剩上面这道**回补窗预算**(日常增量从不触发);任何以「配额」为由缩小**分析面**(拉取宇宙 / 扫描频率 / 候选面)的设计一律不成立(实例:公告流 15 分钟档改每班 · `#789` 前十大流通股东扩面)。真上限是 iFinD 周池(现查 10-03 周六:行情池 79% · 基础池 19% · 公告池 2.5%),紧的只有行情池,看 18:20 日报那一格,不预先缩面。
  ⚠️ 这道闸是 2026-09-17 大宗逐笔 dry-run 叫停后**孙进程继续跑**、把基础池烧到 100.3% 换来的(DEC-230 §6.10)·
  **停后台任务要核孙进程已退出**,闸管不到进程泄漏。
  **真烧穿之后**:免费源已下线、账户不升级(DEC-230 §8.2)⇒ 基础池两表走 DEC-231 自动回落认证列;行情池靠实盘预留保护,真烧穿走 `quote_emergency`(本节「盘中报价」行);
  其余类当周如实缺,周一重置后回补。⚠️ **快照类表(板块成分 / 名称)不按日期落行 ⇒ 按日期回补结构上看不见它们** ——
  周度快照 job 排在重置**之后**(iFinD 独有概念板块成分 周一 00:40 · 原周日 18:30 两班 -4301 · DEC-252 §8c)。
- 🔴 **配额账的唯一真相 = 服务器 `get_data_volume`**(2026-08-29 夜 A3 真调发现 · 零消耗):
  **六个池**不是两个 —— 行情 1.5 亿/周(RQ/HQ/DS/SNAP_SHOT)· 基础数据 500 万(BD/DR/**DP**)·
  经济数据库 **独立** 500 万(EDB)· 公告 100 万(REPORT_QUERY)· 公告 PDF 下载 **仅 100/日**(服务器读数按**日**窗口:10-03 读 39 → 10-04 读 3,同一周内会下降 ⇒ 不是周累计;逐日读数 = 当日 `get_announcement_body` 下载次数 · 2026-10-04 现查订正原「100/周」· 触顶是否硬拦未见过)·
  专题数据 **仅 2 万/周**;**问财(`THS_WC`)与交易日历(`THS_GET_TRADE_DATES`)调用前后六池计数器零变动**。周一 00:00 重置。
  🔴 **例外(2026-11-06 现查 · 审计 `AUDIT-2026-11-06-data-fetch-inventory.md` §3.1 · 记账改法 DEC-329 ⑤)**:问财的**筹码分布**与**龙虎榜**两类问法**实扣行情池**,扣量是 `dataVol` 的 160~700 倍 —— 11-02 ~ 05 服务器 30 分钟快照 × 本系统逐次台账窗口对齐:18:16~18:46 窗(唯一的 iFinD 调用 = 18:40 筹码问财 · dataVol 44,648)服务器增量 894 / 1,643 / 1,643 / 729 万;18:46~19:16 窗(唯一 = 19:00 龙虎榜问财两次)491 / 490 / 669 万;同周其余问法(两融 / 业绩预告 / 游资派系)逐窗对平⇒ 本周行情池台账外 7,241 万里约 6,727 万是本系统自己的这两类问财(被记成 free、被日报说成「外部账号」)。这是窗口对齐证据,不是受控实验(周一 00:20 重置后照 A3 原法再核一次)· 问财**不被行情池封顶拦**(池满后照常返回、不再记)。⇒ 记账改法(2026-11-06):每次问财调用前后各读一次 `get_data_volume`(零消耗)、把六池差值记进台账(`ifind_http.ths_wc` · 同进程问财串行 · 窗内别的调用按台账扣掉 · 池满 / 读不到如实标),不再按 API 名一律记零;筹码 / 龙虎榜两路随 11-06 拍板换 tushare。
  ⚠️ 措辞刻意是「**六池零变动**」不是「免费」—— 我只测得到 `get_data_volume` 暴露的这六个计数器,**测不出服务器有没有第七个不暴露的账**。把「我看不到」写成「不存在」正是本轮反复在治的那个形态。
  🔴 **后来真测到了**(2026-09-08 · B4-8):网页控制台另有「期股联动」(1 万)与「智能选股」(1.5 万次 · 问财烧的就是它)两个池,
  `get_data_volume` 一个都不返 ⇒ **问财用量的唯一读数是本仓自数的 `ifind_wc_call_daily`**(`ifind_http` 每次调用原子累加),别把「六池全绿」读成「配额全绿」。
  ⚠️ 本地估算账本**已整条删除**:并发下 read-modify-write 丢写(实测 **94%**),
  同一时刻账本报 17.7% 而服务器真值 **89.66%** —— **偏差方向永远偏低**。
  ⇒ **任何「配额还剩多少」的问题一律现查服务器,别引用任何写下来的百分比。**
- **不同接口的限频差几个数量级**:
  - tushare `stk_mins` 实测 **1 次/小时**(2026-08-11 · 报错文案写的「1 次/分钟」不是真实频率);09-24 账号升 15000 积分后探针仍被限频、报错文案照旧写「1 次/分钟」、真实频率未重测(`docs/audits/evidence/2026-09-24-tushare-15000-capability-probe.md`)⇒ 分钟线回补走这条路已封死(改 iFinD `ths_ds` · §5)
  - tushare `report_rc`:2026-08-11 当时读出 10 次/天(四次才读对:1/分钟 → 10/小时 → 10/天),🔴 **该前提已失效 —— 2026-10-30 真调:10000 积分以上无总量限,`report_rc` 当日连调 14/14 全通**(账号 15000 积分)· 产 `consensus_report_rc` 表;
    **iFinD 没有 `report_rc` 接口**(真调 `POST /api/v1/report_rc` 返 404 · 接口面盘点见 §5),别去 iFinD 找它
  - ⇒ **凡是「限频多少」的结论,引用前重新真测**。这一类前提的错误率历史上非常高。
- **token 到期监控**:`ifind_token_monitor`(5/3/1 天预警)+ `tushare_token_monitor`(每日 08:05 · tushare 是认证列应急源 · DEC-231)

数据完整性日检 `daily_freshness_check` 已于 2026-10-14 停用(DEC-287 G-2 / D.11 · 报告零读方),停用满回滚期后 2026-11-16 删代码(台账 #1211 · 脚本与单测一并删);软失败检测在 `@scheduled_job` 装饰器里(job 不抛异常但返 error-ish 结果也会告警)。

---

- 📖 **列字典 = 表性质 / 认证写方 / 口径起点 / 对账数 / 认证列 / 单位 / 人话名的单一真相**(`DEC-250` W8 · 拍板 10 · 2026-09-26):`config/data_dictionary.yaml`(读口 `src/core/data_dictionary.py`),生成件 `generated/TABLES.md`「列字典覆盖」段 + `generated/DATA_SOURCES.md` 应急表认证列 / §1b 直连 iFinD 计数。
  **列的定义不在字典里**:migration `COMMENT`(PG `col_description`)是单一真相,字典只补机器可读 `unit` / 口径修正 `def` / 人话名;守卫钉两边单位不许说两种。新表落地 = 字典加一条(收尾清单 40.1)。
  - **写方分层样板**(W8 · 存量不重构 · 碰到哪张改哪张):**供应商客户端**(`tushare_supplement._ensure_pro` / `ifind_http` · 批量 / 分页 / 探针复核截断)→ **归一化行**(yaml `field_map` 列名 · `unit_conversions` 单位 · `strip_suffix_fields` 剥后缀 · `_NA_MARKERS` 空值 · `iso_date_fields` 日期)→ **写表**(`_upsert_rows` 按 PG 主键 · `source_vendor` 行标 · `ON CONFLICT` 模式由表定)。W1 估值 / W2 东财资金流 / W3 八项 / W5 筹码 / W7 技术因子全走这条;19 个手写 `ifind_*` 写方(1.4 万行)是存量,新供应商接入 = 对账测试过线(`tests/unit/fetch/test_vendor_parity_<table>.py` · 三例)才准写。
  - **实时口单出口**:MCP server 直连 iFinD 的引用按 `ifind_realtime` 样板收口 —— 不专门开工,`DATA_SOURCES.md` §1b 每次生成印行数(首值 23 · 期望下降),动到那个 server 时顺手收。
  - 边界如实:解耦不省一分配额;模型类换源仍等于换口径,字典的 `since` + 行标只保证「换得可见、阈值可重算(`scripts/skill_recompute`)」。

- 🔧 **期货持仓榜 / ETF 期权链的源**(`DEC-251` 段四 · 2026-09-26):DCE 榜与四所榜汇总 = tushare `fut_holding`(MCP `get_dce_position_rank` / `get_position_rank_sum` · akshare 交易所文件 09-08 起 36 连败);SHFE / CZCE 两榜仍 akshare(在用 · 字段与 DCE 不同别并表 · 碰到哪张改哪张);ETF 期权近月链 / PCR 原 = tushare `opt_basic` + `opt_daily`(MCP `get_etf_option_chain`),🪦 **随 DEC-265 options_market server 退役**(零消费低频事实 ⇒ 联网现查 · `generated/MCP_TOOLS.md` 现查零命中 @2026-10-14);盘中期权读数改走 iFinD `ths_rq` 实时(§5「股指期货 / 沪深 300 期权实时」行)。`get_cftc_cot` / `query_china_macro` 没坏 —— 是探针参数漂(`mcp_tool_probe.PROBE_ARGS_BY_TOOL`)。

## 5 · 能力边界:哪些数据真的拿不到

> 🔴 **外资读数(DEC-261 F3 A-4 · 2026-10-02)**:北向日度 2024-08 已停 ⇒ 系统里「外资」= 股通席位 LHB 净额(`lhb_inst` 沪股通 / 深股通专用 · `stock_game_state_daily.identity_net_yuan.foreign`)+ 季度持股变化(`top10_floatholders_periodic` HKSCC 行 · 按自由流通算不锁)+ AH 溢价(`ah_premium_daily`);任何写「北向净流入 / 北向日度」的读数都是旧能力,不许再引(`cross-market-comprehensive` skill 头部同句)。

🔴 **「拿不到」有保质期。** 本项目实证:三条「拿不到」的断言在同一天被真调全部推翻。
**引用本节任何一行前,先看真调日期;超过 3 个月的,重测再引用。**

> 🔑 **被推翻的方式值得记**(期指基差 · 2026-08-18 移出「拿不到」):登记里三条欠账有两条(期货腿、现货腿)**早就不成立了** ——
> 期货腿一直在库、现货腿当天已回补,而登记里还写着「拿不到」;真正的阻塞只有第三条(主连有换月假跳),而那是**方法问题不是数据问题**。
> ⇒ 本节的条目**要定期拿去现查**,否则「拿不到」会从一个事实退化成一句没人复核的口号。
>
> 🔑 **「拿不到」最常见的出生地是一个歧义错码**(2026-09-08 真调 · `docs/audits/PLAN-2026-09-08-data-source-remediation.md` §0.1):
> iFinD 对「报表不存在 / 根本不是报表名 / 报表存在但参数写错 / 参数对但当日尚无数据」**四种情况返回同一个 `-4001 no data.`**。
> 同日被推翻的三条旧结论(龙虎榜席位明细 / 大宗交易 / 概念资金流)全是拿到 `-4001` 就写下「能力边界」,
> 而改一句 searchstring、`FindKey`→`IFindKey`、`YYYYMMDD`→`YYYY-MM-DD` 就都有数。
> ⇒ **往本表写「拿不到」前,先排除前三种**;错误消息现在自带确切参数值、四义对照与下一步试法(`src/fetch/ifind_http.py` `_AMBIGUOUS_ERRORCODE` 段)。

| 数据 | 结论 | 真调日期 |
|---|---|---|
| 日内分钟线历史回补 | **拿得到**。改走 iFinD `ths_ds`:单次 240 交易日 / 57,840 行 / 3s,回溯**恰好 1 年**(账号档位自 08-11 后可能变 ⇒ 边界待重测:`ths_ds` 取 2024-11-01 / 2025-02-03 二分 · 行情池 11-02 重置后 · 台账 `#1057`)。tushare `stk_mins`「1 次/小时」是**试用档**限频(该接口是「A 股历史分钟」单独开通的权限,买权限可解),不是能力边界 | 2026-08-11 · 2026-10-30 订正 |
| tushare 实时分钟 `rt_min` | **拿得到当下这一分钟**(10-14 11:20 盘中真调 `rt_min(ts_code='600000.SH', freq='1MIN')` 返 11:20 那一根)· 🔴 **每天只给 10 次**(2026-11-06 现查 `vendor_call_failure_daily`:当日失败 187 次「频率超限(10次/天)」)⇒ 烧穿日分钟线**不再退它**(只剩腾讯 3 秒窗聚合 · 当日 · 无北交所),只留作报价应急的末位兜底(进程内日额度闩 `quote_emergency.RT_MIN_DAILY_CALLS`);`rt_min_daily`(当日累计分钟)/ `rt_k` / `stk_auction*` **无权限**(`stk_auction` 全市场竞价 10-14用户拍不买:iFinD 已覆盖作战台要用的竞价读数)| 2026-10-14 |
| **ETF 申赎方向(全市场)** | **拿得到,已接线**:问财「场内 ETF 单位净值 / 累计净值 / 基金规模 / 基金份额」全部场内 ETF(`ifind_etf_fund` · 每次刷新最近 5 个交易日)→ `etf_fund_daily`(`fund_scale_yuan` 单位元 · `fund_share_wan` 单位万份)+ 旗舰码 `etf_quote_daily.fd_share` ⇒ Δ份额 = 净申购 / 净赎回;读口 `query_etf_fund_daily` · `chip_persona` 第五主体 · 证据包 nt 段。🔑 旧结论「只有 4 只票有值」错在入口不在能力(指标名 `ths_unit_nv_fund` 被写成 `ths_unit_nav_fund`,差一个字母)。⚠️ 问财当日未出时返回上一交易日的值 ⇒ 返回日期 ≠ 请求日不写;旧 `fd_share` 整体晚一天(§3.2) | 2026-09-17 |
| 一致预期真时序 | **拿得到,且限频不再是约束**(tushare `report_rc` 券商盈利预测明细)。🔴 旧结论「10 次/天 ⇒ 只能 drip 回补 · 1 年」是 2026-08-11 低积分档的实测,账号 09-24 升到 15000 积分后没重测:2026-10-30 连续真调 `report_rc(report_date=D)` 14 个交易日 **14/14 成功**(2.05~2.7 秒/次 · 无限频报错 · 文档原文「10000 积分以上无总量限」),2022 / 2023 / 2024 单日真调都有数 ⇒ 已补 4 年(DEC-321 T-7 · `scripts/deepen_tushare_history.py --task report_rc` · 表现查最早 2022-08-01 @2026-11-01)· 不换 iFinD(iFinD 无 `report_rc`:真调 404 · DEC-230 §9) | 2026-10-30 · 2026-11-01 现查 |
| 私募基金持仓 | **部分可得**(推翻旧结论「无源」)。`top10_floatholders_periodic` 里 68 个私募产品 / 48 只票有私募进前十大。有 `hold_amount` + `hold_float_ratio` + **`hold_change`(环比增减)= 真金额真变动**。⚠️ **下界不是全貌**:只看得到进前十大流通股东的部分,季度频率 | 2026-08-12 |
| **快讯按时间段回溯**(补停机 / 睡眠断档) | **东财拿得到,tushare 拿不到**。东财 7×24 `getFastNewsList` 带 `sortEnd` 游标往回翻页(真调往回 30 小时 6 页 1,200 条)⇒ 快讯任务断档 > 20 分钟自动翻页补齐(DEC-290 A-6);tushare `news`(cls / sina / eastmoney 三源)本账号**无接口权限**;各源平时一次只回看:同花顺 31 分钟 · 东财 200 条 ≈ 3.5 小时 · 富途 1 小时 · 新浪 10 分钟 | 2026-10-16 |
| **化工中间体一手价**(H酸 / 还原物 / 分散黑 ECT / 六氟磷酸锂 / DMC 等 · `#949`)| **部分拿得到**:iFinD 经济数据库「现货价:XX」= **生意社基准价**(超级命令元数据「来源 = 生意社」)—— 有机硅 DMC · 萤石 · R134a · 氢氟酸 · 二氯甲烷 日频、R32 周频(同花顺)都在更 ⇒ 已接 `chem_price_daily`(18:07 · 方向信号页「上游读数」列);**拿不到**:H酸 / 分散黑 ECT / 活性黑 / 对位酯 iFinD 全部「(停)」· 还原物 iFinD 无 · 间苯二胺 2025-07-31 后不更新 · 六氟磷酸锂国内价在「动力电池原材料 > 电解液:国内价格(日)」节点、本账号点开弹「权限申请」= 无权限 · tushare 官方接口目录无化工现货 · 生意社**网站**是商家挂牌价(H酸 两年挂 3.5 万 vs 百川 9 月中约 13 万 ⇒ 失真)· 财联社 120 天只 3 条带价 ⇒ 染料三品只剩百川盈孚付费源。⚠️ iFinD 行业库代码接口没有目录,只能在超级命令(桌面或网页版 · 要用户登录)里点节点拿 —— 网页版登录后可在页内直接调 `POST /quantapigw/macro_service/search/associate`(表单 `keyword=`)批量搜代码,比逐个点节点快得多。**2026-10-23 扩项**(`#992`):动力煤 CCTD 现货 iFinD 没有(港口现货平仓价 2022-03 全停;在更的「环渤海动力煤价格:秦皇岛 5500」是长协权重大的指数 · 10-21 745 vs CCTD 现货 10-16 1,025 ⇒ 别当现货用),改接生意社港口动力煤指数(与 CCTD 四个公开点比值 8.29~8.33 ⇒ 推算折算)+ 鄂尔多斯坑口价;存储现货接 DRAMexchange(512Gb 晶圆 10-05 18.833 与条款原文一致);**拿不到**:华东高温煤焦油(07-23 起不变 = 停更)· 7628 电子布 · 有机硅开工率 · 85% 磷酸 · G.652.D 裸纤 · 克拉克森(iFinD 没有 ⇒ 军工方向改接中国新造船价格指数 CNPI · 月频 · 0315 放宽 `freq` ·用户10-23(略)) | 2026-10-23 |
| 私募**整体仓位/全部持仓** | **拿不到**。A 股私募不公开披露持仓,只在举牌或进前十大时露出 | 2026-08-12 |
| **彭博快讯正文** | **拿得到**(推翻旧结论「RSS description 常为空」——那是**当初没试**)。两个 feed 40/40 条 `description` 全非空,len median 231。已接进 `cls_telegraph.content` | 2026-08-15 |
| **路透快讯正文** | **真拿不到**。文章页对未登录请求 **401 × 3/3**;`news:keywords` 是内部 GUID 不是主题词;`news:stock_tickers` 仅 5/50 且多非 A 股。⇒ 路透**只有标题**,与彭博**非对称**,`source` 列让下游看得出是哪家 | 2026-08-15 |
| **外媒报道认 A 股票** | **拿得到**(推翻「外媒只能靠人读」的隐含前提)。iFinD 问财「公司英文名称」全 A 5,569 家 → 多词全名自动别名 + 审核简称 124 家;30 天回放认出 119 条、抽样全为真公司。⚠️ **只认标题主体**做机器判定(正文引用的券商 / 顺带提及的票只进阅读列表);股价 / 业绩叙事类外媒不在中文强利空词表里,不会被机械冻结 —— DEC-230 §6.23 | 2026-09-17 |
| **全量公司公告** | **拿得到**。iFinD `report_query` → `company_announcement`(17:15 + **22:40 当晚补抓**〔2026-10-09 加 · 宇宙 = 持仓 ∪ 候选池 ∪ 证据包宇宙 ∪ 当日 F0 ∪ 活腿 / 活预案 ∪ 方向研究票 · 原只抓持仓 ∪ 候选池、只在 17:15 ⇒ 10-08 夜段4 只命中 5 条〕)→ 夜链 22:50 `evening_delta_pack` 段4;ad-hoc 读口 MCP `search_announcement` = iFinD 直查 + 本表(DEC-230 起外部腿只剩 iFinD)。⚠️ 取时点走 `published_at` 不走 `ann_date` —— 周五 16:11 盘后发布的公告 `ann_date` 记周六,按 `ann_date` 读会把它们误判成「周末公告」(审计自己误读过一次)。🔑 旧结论「真正想要而拿不到…不是设计疏漏,是能力边界」(`PAID-SOURCE-INTERFACE-MATRIX` §4)**是从「我们的接线」推出来的,不是从 iFinD 的能力推的** —— 12 个接口只接了 10 个,没接的两个正是 `report_query` 与 `get_trade_dates` | 2026-08-29 |
| **同花顺板块目录 / 概念板块成分**(目录已落 `config/ifind_block_ids.csv` · 取数方法见 Memory `feedback_ifind_params_only_from_desktop_client`)| **拿得到,且可程序化取** —— 报表 **`p03291`**(板块成份 · 须带 `iv_type=allcontract`)+ **`p03321`**(板块ID查询报表本身)。遍历得 **22,009 个节点**(手工导出只有 964)。🔑 2026-05 「扫 1,300 个 ID 全 -4203 ⇒ 猜不出来」的结论**成立**,但结论是「**别猜,去客户端拿**」而不是「拿不到」——用户2026-08-30 一次导出就解开了。⚠️ 同批修出真 bug:`ths_dp()` 走错 parser **把 N 行压成 1 行且不报错**(与 `report_query` 同病,上一轮修了实例没修类)| 2026-08-30 |
| **iFinD 接口面与配额池归属** | **接口不止 13 个 —— 「盘点完整」不成立**:官方文档 12 个 + `get_data_volume`(零消耗返六个配额池的 usage / limit / ratio)· 2026-10-30 空体探针又摸到第 14 个口 `/api/v1/get_thscode`(HTTP 200 · `errorcode -4210` = 口存在;带 `{"seccode":"XXXXXX","functionpara":{"mode":"seccode","sectype":"stock"}}` 返 0 · 是**代码转换口**,`mode=secname` / A50 / CN00Y 返 -6100 或空串 ⇒ 能否解 A50 / 板块码待用正确 `sectype` 重试,不耗行情池);另猜 45 个常见命名只有 3 个返 200(`get_thscode` 与已接的 `smart_stock_picking` / `report_query`)。12 个官方接口已全部接通(2026-08-29 补齐 `report_query` + `get_trade_dates`)。**池归属已由受控实验定死**(单一真相 `quote_quota_guard.API_POOL`):行情 = RQ / HQ / DS / SNAP_SHOT · 基础 = BD / DR / **DP**(不是专题池)· EDB 独立 · 公告 = REPORT_QUERY · 问财与交易日历不动六池(问财另有网页池 · §4)。🔑 接口面的「完整」是**靠猜名字猜出来的**,猜不出完整性 —— 08-29 的「全部 404 ⇒ 盘点完整」依据错 | 2026-08-29 · 2026-10-30 订正 |
| **iFinD 大单(L1 3 秒档)** | **拿得到,是 `fetch_large_orders` 唯一源**(`#540` · DEC-216 ① · DEC-230 起单源)。`ths_snap_shot(code,'volume,amount,buyVolume,sellVolume','<D> 09:24:00','<D> 15:01:00')` 返当日**累计量**序列,相邻两档之差 = 这几秒的真实成交,按构造精确:2026-09-09 三票全天合计与 PG `daily_quotes.volume` 逐股相等(000009 N · XXXXXX N · 920187.BJ N),逐分钟与 `ths_ds` 1min bar 一致 238/238 · 237/238 · 114/114。🔑 **旧结论「3 秒档还原不出单笔 ⇒ 该链只能留 mootdx」错在前提**:通达信的「逐笔」本身就是 L1 3 秒档(000009 同日 mootdx 分笔与 iFinD 差分逐分钟多重集一致 236/252,余下是竞价零量行与不足一手的尾数)⇒ **两家同一档,换源不换大单口径**;真逐笔是 L2(iFinD HTTP 官方 FAQ 指向 datafeed 产品)。⚠️ 边界:**只有最近一个交易日**带主动买卖分类(09-10 收盘后查 09-09 全 None;10-12 开盘前查上一交易日 10-09 有值 ⇒ 下一交易日开盘前还能取 · 2026-11-06 起开盘前补跑靠它);mootdx 随 DEC-230 下线后(它的分笔本身也是盘中 0 行、收盘后才落历史口),**沪深与北交所历史日的大单主动买卖方向在系统内都无来源** —— 换源的已知代价(🆕 2026-10-12 · 0296:取数面内的票当日序列按 5 分钟槽落 `large_order_flow_5m` ⇒ **从首跑日起、只限取数面**有了历史;2026-11-06 起取数面 = 就绪包要印的票;更早的日子与面外的票仍无来源 · §1.5.2 · 就绪包要的**全天**主动买卖差改读 tushare 内外盘,全市场都有);停牌票当日返 0 行(`ths_rq(code,'tradeStatus')` 含「停牌」即真零)。别拿 `latestVolume` 求和:北交所没成交的档会保留上一笔的值,求和即重复计 | 2026-09-10 |
| **龙虎榜席位明细** | 🔴 **旧结论「iFinD 拿不到」已推翻(2026-09-08 真调)** —— 问财 `ths_wc("<YYYYMMDD>龙虎榜营业部席位明细")` 单日返 **649 行席位明细**(⚠️ **不带「买入/卖出」才返双侧**:带方向词只返 323)。列含 `营业部名称` / **`营业部类型`** / 买入额 / 卖出额 / 净额 / 上榜原因 / 买卖方向。**旧结论错在查询词**,不是接口没能力。⇒ DEC-230 D4 起龙虎榜曾由问财 19:00 单写(2026-09-17 ~ 11-06 · 取代东财逐票 + tushare 备链 + 19:52 `dept_type` 独立补写);🔴 **2026-11-06 换回 tushare 单写**(`src/fetch/tushare_lhb.py`)—— 能力没问题,是这一问**实扣行情池**(11-02 ~ 11-04 每晚 490 ~ 670 万点 · 台账按免费记 · AUDIT-2026-11-06 §3.1 ② / §3.4)。⚠️ 那一列是**游资单侧打标**不是「游资/机构」二分类:实测 159 行「机构专用」席位类型**全为 NULL**,非空率仅 **42%** ⇒ `NULL` 不可读成「这是机构」 | 2026-09-08 |
| **公告正文**(PDF 原件 · `#528`) | **拿得到**。iFinD `report_query` 每条公告带 `pdfURL`(短时效签名链接 · **不落库**,要用时按日重取)→ `pypdf` 抽文本;实测 301071 公告号 1225554160 与巨潮原件是**同一份**(103,721 字节 · 4 页 · 抽出 2,818 字逐字相同),减持明细表(五位股东逐人股数 / 均价 / 区间 · 合计 N 股)完整 ⇒ 「哨兵结构上只能标未核」的前提不成立 · MCP `get_announcement_body`。⚠️ 扫描件 PDF 抽不出字(`chars_total=0`)≠ 公告无内容 | 2026-09-10 |
| **期指近月基差** | **拿得到**:`index_futures_basis_daily`(IF / IH / IC / IM)· MCP `get_index_futures_basis`。市场格的年化离到期 ≤5 天改读次月(`BASIS_READING_ROLL_DTE`),表里照存近月事实。🔴 **近月合约不是主力合约** —— 主力换月会造与真实贴水剧变**分不开**的假跳;原始腿逐合约存 `futures_daily_archive`,派生量单独一张表 ⇒ 换年化口径只需重算。⚠️ 到期日当天 `annualized_pct` NULL = 该量无定义,不是缺数。这张日表**零判断消费方**(只落库 + ad-hoc · 现查 `TABLES.md` 读方只有脚本与 MCP @2026-10-14)是设计如此 —— 要接进决策面先答铁律 44 三问(对谁 / 干什么 / 和什么一起用),变更提案交用户;盘中**实时**基差另走 iFinD `ths_rq`,已进就绪包(略)段(只读数 · 见下「股指期货 / 沪深 300 期权实时」行) | 2026-08-18 |
| **板块雷达覆盖面**(`sector_state_daily` · `#518`) | **范围 = 当前板块目录 ∩ `ifind_boards.TI_SEGMENTS`**:同花顺二级行业 881 + 三级行业 884 + 概念 885 / 886(有成员的)—— 资金流由 `ifind_capflow` 按这四段成分求和写 `industry_flow_history` / `concept_flow_history`,雷达 `sector_state._radar_universe` 读同一份段表当应到集合;700 / 703 / 883 等 tushare 遗留段不求和、不进雷达(DEC-230 板块换源后从目录删除)。方向映射到覆盖外的码时方向页雷达列印「雷达不覆盖」;映射只为雷达、成员与本链无关时标 `radar_only`(`#519`),成员不进点火榜与候选面。⚠️ 覆盖率分母是目录里的应到板块,不是资金流表里出现过的全部名字 —— 后者在目录换源后会让雷达永久判 partial(09-17 现查 · ae5beda4) | 2026-09-17 |
| **港股实时**(H 股联动条款) | **拿得到**。iFinD `ths_rq` 收 `6127.HK`(四位 · 五位前导零 `06127.HK` 报 -4210)· MCP `get_realtime_quote_extended` 2026-10-14 起收 `06127.HK` / `hk06127`(返 `6127.HK` · market=HK · 无涨跌停)· 此前「H 股无实时读口」是 A 股归一化把港股码丢了,不是源没有 | 2026-10-14 |
| **A50 期指**(新加坡富时中国 A50) | **拿得到**:东财 `futures_global_spot_em`「A50期指当月连续」(期货类 DEC-230 豁免)· 06:45 预核存隔夜涨跌(09-17 起)· MCP `get_global_futures_spot` 默认返各品种连续合约(含 A50)· iFinD `ths_rq` 试 15 种代码写法**无此代码**(`.SG` 后缀认但 -4001)| 2026-10-14 |
| **股指期货 / 沪深 300 期权实时**(IF / IH / IC / IM · IO) | **拿得到**:iFinD `ths_rq('IM2611.CFE', 'latest,preClose')` · 期权 `IO2611-C-4250.CFE` 带 `impliedVolatility` · 🔴 指标名**逗号**分隔,分号写法报 -4001(看着像不可得)· 就绪包「期指基差 · 期权波动」段已接 | 2026-10-14 |
| **问财盘中人气** | **拿得到**:`ths_wc('热门20股票')` 返当日实时热度(10-14 第一名 = 当天冰雪线涨停票)· 按代码查 `'<码 码…> 个股热度排名'` 返整数名次 · 与 17:15 `fetch_hot_rank_ifind` 同源 ⇒ 不需要 DEC-230 例外(原 #913 记的 tushare `ths_hot` 盘中 4 次不必接)· 就绪包「盘中人气」段已接 | 2026-10-14 |
| **东财个股人气榜** | **拿得到**(2026-10-14 北京时间真调 · 本机经代理):① **榜单前 100** = `POST emappdata.eastmoney.com/stockrank/getAllCurrentList`(`ak.stock_hot_rank_em` 的第一跳)返 `{sc, rk, rc, hisRc}`,接口硬顶 `pageNo × pageSize ≤ 100`(pageSize=101 或第 2 页 × 100 均 0 行),**无日期无计算时刻**;🔴 `ak.stock_hot_rank_em()` 本体的**第二跳**(`push2.eastmoney.com/api/qt/ulist.np/get` 补价格 / 涨跌幅)14:13 **连续 8/8 ProxyError**(13:46 通过一次;09-08 旧记录「3/3 失败」同源) ⇒ 不用它,榜单口只走第一跳(8/8 通 · 0.2~0.3s);② `stock_hot_rank_latest_em(symbol)` 单票名次 **1 ~ 5574**(`marketAllCount`)+ `calcTime`(东财计算时刻 · 带日期 · 分钟级刷新)+ `rankChange` / `hisRankChange`(`hisRankChange` = 昨日名次 − 当前名次,三票核一致);**北交所 / 指数 / 无效码返全空值(不是报错)**;③ `stock_hot_rank_detail_em(symbol)` 近 366 个自然日(含周末)日名次(**当天取 = 实时值;事后取 = 东财定稿日值,≠ 17:16 时点榜**:2026-10-15 抽 60 只取 10-14 日值对 10-14 17:16 落库值 0 相等 · \|差\|中位 48 · 相对 18.9% · 前 100 内 20 只仅 4 只差 ≤5 ⇒ 历史补数行与时点行不同口径,证据包 / D0 读数的「近 N 日最好」窗里含补数行时印「其中 k 日历史日值口径」)。同一时刻同花顺(问财热门100)vs 东财前 100:**重合 72 只 · 重合票内 Spearman 0.754** ⇒ 相近但不同,名次不互换。盘后(15:03 / 15:35 两次):`calcTime` 15:00:00 → 15:32:00,**收盘后名次仍在动**(000001 584→575 · 300750 105→100 · 601091 91→87 · 榜首五只同一批第 2~4 名换序)⇒ 没有冻结的收盘榜,17:16 行叫「盘后时点榜」。落 `hot_rank_em_daily`(17:16 · 迁移 0307)· DEC-230 单源例外只为人气榜开 | 2026-10-14 |
| 南向资金**盘中实时** | **拿得到(东财口 · akshare)**,只是「问财这条路」拿不到。`ak.stock_hsgt_fund_min_em(symbol='南向资金')` 返 **1 分钟序列**(2026-10-30 实测 371 行 · 09:30~16:10 · 港股通(沪)/港股通(深)/南向资金 · 末行 −356,004.33 万元)· `ak.stock_hsgt_fund_flow_summary_em()` 汇总 −35.6 亿,两路吻合;问财 4 种写法仍给不出市场级序列(「今日南向资金净买入」返的是个股层资金流)。🔴 **用户2026-11-08 系统维护会拍板(略)**(原待取舍:DEC-230 §4 东财已下线 vs §9 南向 = 既有源 · 价值中低 · 盘中南向风险偏好只作大盘背景)⇒ `get_southbound_flow` 不加分钟档;能力事实照留,别再当待办提 | 2026-10-30 · 2026-11-08 拍板 |
| **估值 / 日线长史(五年分位)** | **拿得到,已补**:`daily_basic_daily` / `daily_quotes` 现查最早 2019-01-02(DEC-321 T-7 · tushare · `scripts/deepen_tushare_history.py`)。旧结论「表最早 2024-01-02 ⇒ 五年分位给不了」把**回补边界读成了能力边界**。⚠️ DEC-230 记过 tushare 与 iFinD 的 PE 时点值 300 票 × 8 日有 167 处不同 ⇒ 分位只在**同一口径序列内**算并标 vendor | 2026-10-30 · 2026-11-01 现查 |
| **北交所资金流分档** | **拿得到,已接**:iFinD 无行的北交所票由 tushare `moneyflow_dc` 写 `source_vendor='dc_bj'`(19:50 · 回看 3 日 · 卡面印「含东财替代」· DEC-321 · §1.5.1 个股主力资金行 · 现查自 2026-09-17 起 9,074 行 @2026-11-01)。问财分档那条路(`920002 主力净流入 特大单净额 大单净额`)仍 -4001。⚠️ 东财 DC 口径与 iFinD 同花顺口径**不混序列**(范式同 DEC-252 `dc_fill`) | 2026-10-30 · 2026-11-01 现查 |
| **风格 / 规模指数日线** | **拿得到,已接**:`src/fetch/benchmark_style_indices.py`(DEC-321 · `benchmark_quotes` 现查 17 码 @2026-11-01 · 方向页风格面一行见 §1.5.1)。⚠️ 中证 A500 tushare 码是 `000510.SH`,`000510.CSI` 返 0 行(后缀歧义,与 -4001 同型 —— 别据此写「没有」) | 2026-10-30 · 2026-11-01 现查 |
| **员工人数 / capex** | **员工人数已接**:`company_employees_monthly`(每月 2 日 · tushare `stock_company`)写 `company_profile.employees`(5,582 / 5,582 非空 · 现查 @2026-11-01);**capex 已接**(台账 #1127 ·用户11-08 拍板 · 迁移 0337 · 2026-11-12):`financial_statements.capex`(万元 · 与 `ocf` 同一张现金流量表同一行 = 报告期年初至今累计,不是单季)由每晚 `cashflow_vip` 同一次请求带回 `c_pay_acq_const_fiolta`(购建固定资产、无形资产和其他长期资产支付的现金 · XXXXXX 2026-06-30 = N.77 元 = N.15 万元);`free_cashflow` 源里为 nan ⇒ MCP `query_financial_statements` 现算 `fcf = ocf − capex`(任一为空即空 · 不当 0);更早报告期由 `scripts/backfill_financial_capex.py` 只补 capex(部署后跑 · 回填前历史期 capex 为空) | 2026-10-30 · 2026-11-01 现查 · 2026-11-12 接 |
| **全市场集合竞价历史** | **拿得到,已接**:15:40 `auction_history` 问财补全市场进 `auction_snapshot_daily`(`source='wencai_hist'` · 现查 2025-10-17 起约 136 万行 @2026-11-01 · §1.5.5)· 问财不动六池。`stk_auction_c` 无权限属实,但「必然只有 16 票」不成立:`ths_wc('20240910 集合竞价成交额 竞价涨幅')` / 20250915 / 20260915 / 20261030 各 **5,580 行**;`ths_wc('今日集合竞价 竞价涨幅 竞价量比 竞价成交额 排名')` 也是 5,580 行,含分时量比 | 2026-10-30 · 2026-11-01 现查 |
| tushare `limit_cpt_list` / `hm_detail` | **有数,已采用**(DEC-246 W3):旧矩阵 `PAID-SOURCE-INTERFACE-MATRIX-2026-08-11 §4` 写「无权限」已过期(2026-10-30 全量矩阵二者 `trade_date=20261029` 均有数)⇒ 矩阵该两行应标「已推翻」 | 2026-10-30 |
| ETF **实时申赎** | **拿不到盘中值**:申赎份额由交易所 / 基金公司日终公布(`etf_fund_daily` 走问财基金份额 · 日频);问财 `510300 今日申购赎回份额` -4001 | 2026-10-14 |
| 指数**实时贡献度** | **问财这条路拿不到贡献值**:`沪深300成分股今日指数贡献点数排名` 只返成分名单 300 行、无贡献字段;要用得自己算(权重 × 涨跌 · 需成分权重表)| 2026-10-14 |
| tushare **期权分钟** `opt_mins` | **无权限**(10-14 真调报无权访问 · doc_id=108);期权盘中读数改走 iFinD `ths_rq` 实时(见上「股指期货 / 沪深 300 期权实时」)| 2026-10-14 |

---

## 6 · 研究资产层(慢变量)

```
方向图 active_directions(研究层资产 · 只产地图,不直接出买入建议)
  周锚   industry_chain_research   周锚日下午(接在系统维护会后 · DEC-315)· 周锚轻会(DEC-287 C′-1):无锚全市场扫 + 新主线表 · 全三态排序截断 · 预判轮动 + 上周打分 · 软退役 / 覆盖债核漏
  日增量 mainline_review           每晚逐链研判(普通位只做增量 + kill + 四价 · 底稿另五项按触发 + 底稿龄轮转全项 · DEC-330 B7)+ 市场主线席按线拆三类(线席 3~5 · 全景席 · 归属席)+ 重研位(按底稿龄轮转 · 不封顶 · 逐链深研从周日移到这里)+ 新簇立项位(≤3/晚)+ 压测席(按需 · C′-2 · 只给研究方向席、市场主线席不派 · 逐句标层〔研究〕/〔下注读数〕/〔记分口径〕· DEC-313)
  快照   direction_snapshot        → direction_stage_daily(记分从快照日起算)
        ↓
  证据包方向页 / 方向内点火榜(方向成员 = key_stocks ∪ 链图节点 ∪ 映射概念成员)→ 裁决庭候选面
  🔴 DEC-263(2026-10-03)· 四价拆两层:腿价(甜点 / 确认)**20:03 `research_layer_fill` 机器兜底必有**(`*_price_source` mechanical / research · 研判场只在结构变了时覆盖),
        研究目标(目标 / 离场)三源并排 `target_price_sources`(系统 EPS × 近 250 日有效 pe_ttm 中位〔0<pe≤100 · 周期股常算不出 · #823〕/ 券商目标价中位〔叙事上限〕/ 几何)· 目标低于现价照写标 `below_price`;
        每条方向 `capital_sponsor` 画像格(行业公募超配 ← `fund_sector_allocation_quarterly` 周日 09:30 · 票级公募占流通中位 · 建仓签名成员 · 供给日历 · 宽基篮子占比)20:03 机器写 · 作方向关系与研究判断的读数(方向一级不判段位 · DEC-313);
        早期信号 = `stock_game_state_daily.accumulate_sig` 六条机构脚印(`early_footprint` 池内打分 2026-10-03 停写 · 表留读 · consensus 权重 0 · 卖方研报降为 `sellside_stage` 温度计)。
```

🔴 **覆盖档案家族已退役**(DEC-202 v6 · DEC-218 §4.3):覆盖档案 `coverage_dossier` / F1 档案门 / F0 档案提名 / `dossier_queue` / `deep_memo_batch` 深备忘批均已退役
(清单 → `MAP-CARRIER.md` §3),「先覆盖后下注」是幽灵规则 —— 闸门 13 现为 `direction_key` 产业方向血缘校验(DEC-111 U3),
闸门 18 现为红旗 hard 门(`redflag_daily` · v6-C 语义翻转);候选资格见 [`MAP-DECISION.md` §3.1](MAP-DECISION.md)。
中间表 `coverage_universe` 随 DEC-202 退役,原四个读方(事件扫描面 / 证据包度量 / 筹码画像 / 日内回补)改**直读**
`active_directions.key_stocks ∪ 持仓 ∪ 候选池` —— 源表本来就有维护者(研判场)。

**⭐ DEC-201 双腿发现 + 出口兜底**:方向图的入口不是单腿资金榜,是 `industry_chain_research` Phase 0a 的**三源** ——
研报标题流 / 点火题材聚类 / 覆盖债清单(`weekly_review` 主线级漏机会对账:20 日涨幅榜 vs 方向覆盖 · 漏机会的机械检测器)。
0a **先无锚扫、后读 active**(上下文物理上不含现有方向列表),雷达读法的三条语义见 §3.1 `ignite` 行。

---

## 7 · 学习闭环(**DEC-218 D9 收敛后的现行版**)

```
decisions ──→ t1/t5/t20 回报回填(16:00 refresh_tn_returns)──→ **视图 `decision_observations`(DEC-232 · 一笔只算一次:账户 × 票 × 沪日 × 方向 × 系统/人工 末版代表)**──→ decision_winrate_strata(16:15)
                                                                     │
reflections(教训库 · 三态 active / observation / falsified)          └──→ 周会五把尺(D9)
   读侧默认只出 active                                                     ★ 唯一消费方
```

> 🔴 **方向列 `side` 认「持有 ∧ 目标低于原仓位 = 推迟的减仓」**(DEC-173 判据 · 读 `position_before`):庭的持有行从 10-19 起由写口按当前持仓补原仓位(DEC-297 · 此前庭从不传 ⇒ 分歧期「该减到 5%」一直被当持有 · XXXXXX 九行实证);隔夜复述照旧不进视图,上一庭没写目标、今夜写了不算复述。

🔴 **度量层 = 五把核心尺**(DEC-218 D9:反事实 / 出场质量 / 机会捕获 / 分层胜率 / 人机分歧)**+ 之后各 DEC 加的读数尺**(清单 = 周会 spec §1~§4)。
它们的读方**只有周会**,不进任何闸、不进任何排序。
🔴 **DEC-272 ①(2026-10-07)把这条落到判断材料上**:庭 / 研判场 / 哨兵 / 作战台两场**不读本系统自己的历史胜率**(分层胜率 / 实测赔率 / 历史先验 / setup 胜率)—— 证据包 seg7 setup 胜率、来源实测赔率两段已撤(那段还取错过格:某来源庭看到 6 笔 67%,同一格全人群全纪元是 111 笔 41%);照用同票决策记录、反思库定性教训、**全市场结构基率**(不是本系统的成绩)、游资席位历史。样本跨策略更替与缺陷期,拿它定今天的裁决 = 用旧尺子量新东西。

🔴 **校准链与源竞赛已删**(随 DEC-198 温度计化 → DEC-218 §4.6 冻结 → DEC-315 迁移 0320 整表删 · 删前导出 JSON):
`model_calibration` / `calibration_metrics_daily` / `source_contest_ledger` 现查已不存在(@2026-11-01)。
⇒ **别再照「源竞赛周日结算」「校准概率」找读数**。

🔑 **为什么撤的是消费方不是数据**:一个统计上不显著的 `p` 一旦进了仓位公式,
它会把每票压到零点几个百分点(实证 N),而这个数**看起来完全正常**。
⇒ 概率判断权交回给人:卡面印 RR 与保本胜率 `1/(1+RR)`,**不印 confidence、不用 p 定仓**。
仓位公式的主路径 `风险预算 ÷ 止损宽度` **根本没有 p**。

🔴 **`decision_class` 三值决定谁进读数**(2026-09-07 · 0226):
`analysis`(默认)/ `execution`(成交事实回报 · 五件套唯一豁免)/ **`forecast`(猜测行)**。
(🔴 DEC-283 K6:执行官的盘中指令**不是第二个豁免** —— 写口按 `parent_decision_id` 从父裁决继承五件套,行仍是判断类,照进读数。)
`query_decisions` **不传类时默认排除 `forecast`**,`query_winrate_strata` 同排除;🔴 **`decisions` 有了第二个写方(DEC-243 · 2026-09-25)**:0-LLM `court_prerank` 每开庭夜直写 `source='mechanical'` / `task_id='court_prerank'` 的一行式预裁行(每票一行 · observe · 幂等键按庭日 · 不经 MCP 五道闸 · `stock_name` 自己从 `stocks` 抄),**它们不是判断**:视图 `decision_observations` 排除(0267),`query_decisions` 默认排除(`include_mechanical`),七个直读原表的读方加 `<> 'mechanical'`(待裁队列 / 机会对账 / 候选池休眠 / pool_gc / revisit),只有 strata 人群 `mechanical_prerank` 单独取行量「预裁名次桶 × tN」;庭行的机械默认行与名次引用落 `update_log[dec218_cycle_phase_basis].machine_n` / `[dec243_prerank_ref]`,`unknown` 两义落 `[dec243_unknown_kind]`(键 = 证据包覆盖表 · `coverage_keys`)。🔴 **胜率 / alpha / 校准 / 反思类读方一律读 `decision_observations` 不读原表**(DEC-232 · 守卫 `test_dec232_*`)—— 原表按行只用于「系统说过什么」的列表、按 id 取单条、存在性核与 R4 翻转检测
⇒ 猜测行**不会污染任何历史胜率读数**;要看它走周会「猜测行记分卡」(T+1 / T+5 vs 下注面与随机基线)。

🔴 **DEC-219(2026-09-07)改了「数据类陈述」的判据本身**:五件套的最后一条从
「训练数据占比 <10%」改写为 **「数据类事实句零训练数据 + 推理句自由」** ——
**数据类**陈述必须带源,机制 / 类比 / 判断**不计占比**。
🔑 原意(铁律 12)= 数据类事实必须现查;副作用 = 方法论 / 类比 / 机制推理本来就是模型的知识,
被迫标 <10% 要么虚报要么自缩。**改的是语义,不是松绑现查要求。**
🔴 **DEC-287 E-2(2026-10-14)再把五件套从数量格改内容门**:引用 ≥1 条归四类即过(原「四类各 ≥1 / ≥2 类」撤 · 真伪由闸门 8b 核)·
`record_decision` 与 `record_intraday_analysis` 的 `training_data_pct` 都**照存不核**(后者可选 · 给了只核是 0~1 的数 · 现查闸门 1 @2026-11-01 · DEC-219 零训练数据不动 · A2 机器算)。

---

**维护义务**:新增数据源 / 消费路径变化 / 口径踩坑 / 能力边界被推翻时,更新本文件。
**清单和数字不写这里** —— 跑 `uv run python scripts/gen_system_map.py`。
