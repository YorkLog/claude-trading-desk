# 在用规则总表 · 在用 201 条 · 退役 26 条

> 🤖 **机器生成 · 请勿手改** —— 单一真相 = `config/rule_registry.yaml`(DEC-314 B-1:规则只有一个家)。
> 生成命令 `uv run python scripts/gen_rules_doc.py` · 核 `--check`。改规则 = 改登记表 → 重生成 → `gen_rule_blocks.py` 刷各载体生成块。
> 「最新设计是什么」读这里;为什么这么定读 `dec` 链上的 DEC 档案。执行点 = 代码里挂 `# rule:<key>` 的函数(`audit_rule_registry` 核)。

| 组 | 管什么 | 条数 |
|---|---|--:|
| 下注 | 夜里裁决:候选面 · 段位 · 庭的举证 · 腿型 · 仓位 · 五件套 · 兑现窗 · 红旗 · 追高 | 56 |
| 执行 | 白天执行官:授权 · 到价 · 快核底线 · 环境档 · 止损 / 卖出 · 哨兵 · T+1 | 85 |
| 研究与线 | 研判场 / 方向图 / 线状态 / 尺度 / 点火触发器 / 知识库 | 39 |
| 记分与元规则 | 周会读数 · 数据纪元 · 判据五件 · 数据源 · 载体与拓扑 · 哲学层落点 | 47 |

## 下注

> 夜里裁决:候选面 · 段位 · 庭的举证 · 腿型 · 仓位 · 五件套 · 兑现窗 · 红旗 · 追高

### `bclass.ignition_distance_climax` · 距点火天数 · 离点火位 · 高潮龙头 = 必答读数(五行 distance · 不默认否决)

- **现行说法**:兑现窗 ≤10(闸门 15 · 打法定义)与游资出口日(C8)是 **B 类默认先验**:照印读数 + 校准表(`forward_calibration_daily`),默认按它裁,可按推翻协议推翻; 🔴 **距点火天数 · 离点火位 · 高潮龙头 = 必答读数,不默认否决(DEC-298)**:执行官每笔买入的 `distance.vs_ignition_pct`(距点火位)与 `distance.ignition_td`(距点火几个交易日)必填(`desk.buy_five_lines`),读数进仓位与止损,**不单独构成不买的理由**(不必走推翻协议); 突破腿资格(价 ≤ MA20 · pre5 低于下限 · `breakout_qualification`)只作研究观察腿的判读留痕,不降腿、不拦买。
- **DEC 链**:DEC-212 §1.4 → DEC-214 C-1 → DEC-253 P3 → DEC-257 ④ → DEC-272 ⑦ → DEC-289 P5 / P6 → DEC-298(2026-10-19 · 改必答读数)→ DEC-300 A-2 / A-4 → DEC-314 A-1(2026-10-29 · 06:50 改价与回踩窗准入同口径) → DEC-338(2026-11-23 · 栏杆退 · 距点火并进五行 distance)
- **执行点**:`src/db/ignition.py::breakout_qualification` · `src/db/ignition.py::dist_ignition_bucket` · `src/db/ignition.py::breakout` · `src/fetch/court_prerank.py::build_readings` · `src/fetch/research_window.py::load_research_window`
- **原语**:`left_ignition_seat` · `BREAKOUT_DIST_MAX_TD` · `breakout_qualification`
- **退役说法** 32 句 · **退役句式** 2 条 · **复审**:2026-11-23

### 🪦 `buy.method_by_form` · 🪦 买法按当天一致看多形态选(剧本 tactic 六选一 · DEC-338 退役)

- **现行说法**:🪦 DEC-338 退役:夜里不写买单剧本,也就没有「剧本 `tactic` 六选一按形态选」这条写法;入场类别由执行官当场按盘面定(闭集十五类 · `desk.entry_classes`),每类怎么读住战法簇(`shortterm-playbook-comprehensive`)。 执行点(`battle_plan.validate_playbook` · `line_authorization.validate_bench_script`)已是空壳,最后一轮清扫删。恢复条件:无(入场类别闭集接替)。
- **DEC 链**:DEC-300 B-1 / B-3(2026-10-20)· 锁仓型排队单照 DEC-289 P5 → DEC-334 I(2026-11-12 北京 02:4x · 用户(略)) → 🪦 DEC-338(2026-11-23 · 夜里不写买单剧本)
- **执行点**:—(未登记代码执行点)
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `buy.six_methods` · 六种买法(①~④ + ⑤ 锁仓 / ⑥ 承接)

- **现行说法**:① 龙头分歧低吸 ② 首板缩量回踩 ③ 弱转强 ④ 尾盘确认 ⑤ 一致看多·锁仓(首次分歧换手回封)⑥ 一致看多·承接(盘中分歧承接确认); 按当天一致看多形态选:锁仓 ⑤ · 承接 ⑥ · 分歧 ①②③ · ④ 任何形态 · 派发不买。
- **DEC 链**:DEC-289 P7-1(2026-10-16)· 2026-10-20 落地执行官战法
- **执行点**:—(未登记代码执行点)
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `chase.must_answer` · 追高 = 必答读数 · 五行买入由第 ⑤ 行与 distance 承接 · 腿不因追高降级

- **现行说法**:买入命中 🔴追高(pre5 > 该板幅首板 p90 ∨ pre20 > p90 ∨ 现价 > 点火日收盘 ×(1 + 板幅) · 阈值按板幅分组 · `chase_level`)是必答读数,不是否决:执行官的五行买入由第 ⑤ 行反向读数与 `distance` 四个数(三个距离 + 距点火几个交易日)承接 —— 追高读数照记账(`dec212_chase_gate` · `rebuttal_len` 取第 ⑤ 行),不另要一句、不因此拒; 其余系统买入(没有五行的买入)照旧在 `disconfirming_evidence` 写一句为什么这个位置仍下,不写拒收;腿不因追高降级;成交回报 / 做T / 账本记账只记不拦;追高读数只印、不减分、不进排序。
- **DEC 链**:DEC-212 §1.4 → DEC-234 C1 → DEC-253 P3 → DEC-289 P6(追高减分只印)→ DEC-298 R-2(追高门改必答 · 腿不降级) → DEC-338 C9(2026-11-23 · 主会话裁定) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/ignition.py::chase` · `src/fetch/volume_surge_watch.py::_enrich` · `src/mcp_servers/record_decision.py::_gate_chase_advisory`
- **原语**:`chase_level`
- **退役说法** 7 句 · **退役句式** 1 条 · **复审**:2026-11-26

### `confidence.input_only` · 信心只是写口输入 · 不进仓位、不上卡面、不做阈值

- **现行说法**:概率校准链整链退役;confidence 1~10 只是写口输入:不进仓位、不上卡面、不做阈值(不写「信心 ≥X 才 …」);卡面不印本系统历史胜率当可靠度。
- **DEC 链**:DEC-198(降为记录)→ DEC-218 D9 / ⑨ #4(校准链退役)· DEC-171(卡面禁显)
- **执行点**:`src/feishu/dash_endgame_data.py::scrub_text`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `content.data_gap_tiering` · 数据缺位分级 · 中度缺位标 data_gap 点名缺的源

- **现行说法**:数据缺位分级:高度缺位 ⇒ 诚实 skip;中度 ⇒ 标 `unknown_kind='data_gap'` 并点名缺的源(进台账、周会数得出来);齐全 ⇒ 正常报。不报低信心、不「降准确度档」。
- **DEC 链**:DEC-287 E-4(2026-10-14 · 取代「报低信心 3-5」)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `content.five_piece_gate` · 反偷懒五件套 = 内容门(不再是数量格)

- **现行说法**:分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。
- **DEC 链**:DEC-287 E-2 / M-4(2026-10-14)→ DEC-327 A-3(2026-11-05 · 庭的观察 / 否适用面)→ DEC-328 ⑥(2026-11-06 用户(略)· 证伪写在等的条件) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/mcp_servers/record_decision.py::is_court_light_verdict` · `src/fetch/intel_jobs.py::_build_meta_layer` · `src/mcp_servers/record_decision.py::_gate_1_five_piece_conditional` · `src/mcp_servers/record_decision.py::_five_piece_from_five_lines` · `src/mcp_servers/record_intraday_analysis.py::_gate_1_anti_lazy` · `src/mcp_servers/record_decision.py::_gate_20d_verdict_falsifier`
- **原语**:`FALSIFICATION_MIN_CHARS`
- **退役说法** 14 句 · **退役句式** 5 条 · **复审**:2026-11-26

### 🪦 `court.burden_of_proof` · 🪦 前 N 名逐只必裁 · 否 / 观察写否决类(DEC-327 退役 · 注意力交还给庭)

- **现行说法**:🪦 DEC-327 退役:机器不再给名次、不设「必裁前 N」,庭的观察 / 否不写否决类标签;庭的注意力怎么分见 `court.self_select_attention`, 观察 / 否的写法见 `content.five_piece_gate`(一句带来源的因果 + 一条结构化证伪)。
- **DEC 链**:2026-10-20 用户拍板(DEC-300 A-1)· 2026-10-22 DEC-301 A7 订正(用户(略)· 立项数字是旧尺 · 新尺下庭判买 > 判观察)· 2026-10-27 DEC-308 ② 读数判断须带本票筹码 / 资金意图读数(用户(略)) → 🪦 DEC-327(2026-11-05 · 用户选(略)「观察不过格式闸」)
- **执行点**:—(未登记代码执行点)
- **退役说法** 11 句 · **退役句式** 2 条 · **复审**:2026-11-05

### 🪦 `court.buy_is_tomorrow` · 🪦 庭判买 = 明天有资格买 · 本线开盘确认门(DEC-338 退役 · 庭不判买 · 线与票续强的原则进五行)

- **现行说法**:🪦 DEC-338 退役:庭不判买、不写剧本与本线开盘确认门;「线和票都续强才买」(2026-11-12 用户的原意)是原则,留在执行官每笔买入的五行必答里 —— 第 ① 行本线此刻的读数、第 ② 行这只票此刻的确认形态,机器核所引读数是事实、不替他判够不够强(`desk.buy_five_lines` · `desk.cited_readings_checked`);机器阈值门(到点本线封板 < N 家 · 两拍到数才放 · 09:26 确认表当场放行)退场。 执行点留成空壳(最后一轮清扫删)。恢复条件:机会账显示「线没确认就买」这一类明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复本线确认门的保守版(线键读当下归属 · 对每条线生效 · 门槛不由夜里写 · 另起新键)。
- **DEC 链**:DEC-301 A2(2026-10-22 用户(略)· 取代「确认写三遍 + 读数保守放弃」的叠层)→ DEC-330 B5(2026-11-06 用户(略))→ DEC-331 C1(2026-11-09 用户(略)· 剧本模板改回本条原意:低开只认论点死线)→ DEC-334 C-3(2026-11-12 用户当场拍板 · 本线开盘确认门改全部档位)→ DEC-334 C-5(2026-11-12 用户当场拍板 · 线和票都确认续强才买) → 🪦 DEC-338(2026-11-23 · 原则留、闸退 · 设计稿 §14.7 第 3 / 4 条)
- **执行点**:`src/db/battle_plan.py::record_battle_plan_impl`
- **退役说法** 19 句 · **退役句式** 1 条 · **复审**:2026-11-23

### 🪦 `court.challenge_one_road` · 逐票挑战子代理(🪦 DEC-316 退役 · 对抗改由庭主会话的反向最强证据承担)

- **现行说法**:🪦 DEC-316 退役:庭不再给候选票 / 持仓逐票派反方子代理,买单写口不再核留痕文件与前后信心,作战清单不再标「有没有经过独立对抗」; 对抗改由庭主会话对每只要给结论的票自写反向最强证据(`court.counter_case`),只认硬事实与本票日尺度读数(`reading.base_rate_background_only`); 研究层压测照旧只给研判场研究方向席(`stress.scope_by_layer`)。
- **DEC 链**:DEC-171(D8.1 收一路)→ DEC-287 C-3 / J-2 → 闸门 20f → 2026-10-19 挑战不谈现金 → DEC-313 ⑥ → 🪦 DEC-316(2026-10-29 · 用户(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 21 句 · **退役句式** 7 条 · **复审**:2026-10-29

### `court.counter_case` · 庭主会话的反向最强证据(持仓与夜里的买入类裁决 · 只认硬事实与本票日尺度读数)

- **现行说法**:庭对每只持仓(段 A)自做两步,不派反方子代理:① **必查硬事实** —— `query_redflags` + 近 7 日公告(立案 / 减持计划 / 解禁 / 停牌 / 澄清 / 财报事件); ② 写一条**与自己倾向相反的最强证据**:倾向买 ⇒ 最强反方写进 `disconfirming_evidence`(写口必填);庭对候选票的观察 / 否与票卡判断栏不写这一步(DEC-327 A-3);执行官白天的买入由五行第 ⑤ 行写最强的一条反向读数(`desk.buy_five_lines`)。 两侧都只认硬事实与这只票自己的日尺度读数(筹码 / 资金意图 · 价量 · 板), 找不到写「已查 X 未见 Y」;群体基率只作背景(`reading.base_rate_background_only`),写进仓位与止损的理由。段 A 持仓:倾向卖 ⇒ 卖出理由里要有一条非基率读数(kill 命中 · 止损 / 兑现腿到价 · 线状态 · 本票读数 · 硬事实 · 结论句不算);倾向持有 ⇒ kill 逐条(S2)就是反方。
- **DEC 链**:DEC-316(2026-10-29 · 用户拍板撤逐票挑战子代理 · 取代闸门 20f)· 2026-10-20(略)由挑战改为主会话写 → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_counter_case` · `src/mcp_servers/record_decision.py::_gate_disconfirming_evidence` · `src/mcp_servers/record_decision.py::_gate_sell_reason_not_base_rate_only`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `court.disconfirming_evidence` · 反向证据门 · 达标却缩手必附反证(缩手对称)

- **现行说法**:自判 early_markup 却 observe / reject ⇒ 必附 `disconfirming_evidence`(按三个机械事实达标开口的那一支 DEC-338 最后一轮清扫已删:预裁行只有庭读得到,而庭的观察 / 否已不施本门); 附的反证 ≥1 条是硬事实或本票筹码 / 资金 / 价量读数,只有群体基率 ⇒ 拒收(`reading.base_rate_background_only`),同时必附 `buy_case`(最强加强 · `court.counter_case`); 机器段 early_markup 被改 unknown / accumulate 而缩手 ⇒ 必附且不能全是慢尺度(闸门 20g); 缩手对称:写 unknown / 不建议进庭也要点名改判读数。 无证据的「达标却缩手」= 系统性怯懦。 🔴 DEC-327 A-3 起庭对候选票的观察 / 否不施本门(只要一句带来源的因果 + 一条证伪);余下适用面 = 其余任务的观察 / 否;执行官盘中被叫醒而不买走放过账(`desk.pass_must_record` · 必带一条带数字的读数)。
- **DEC 链**:DEC-134 → DEC-163 Q2c → DEC-218 D7 / D0 → DEC-287 C-4 → DEC-300 A-4(三个机械事实)→ 闸门 20g(2026-10-07)→ DEC-316(2026-10-29 · 反证内容口径 + 最强加强)→ DEC-317(同一达标判据定梯队观察票转正条件带走强路径)→ DEC-327 A-3(庭的观察 / 否不施) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_disconfirming_evidence`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `court.falsified_digest` · 上行证伪改汇总两问 · 不逐行答(DEC-327 A-4)

- **现行说法**:庭的观察 / 否写过的 `verdict_falsifier` 每晚 20:14 照判;🔴 价格型(`close_above` / `close_below`)按**扣中证1000 的超额**判 —— 证伪线先换成相对庭日收盘的幅度,与「本票自庭日收盘的涨幅 − 中证1000 同期涨幅」比(普涨日不再整片触发 · DEC-330 A8);`leader_break` / `cluster_count` 不变。 首次命中的票进证据包「昨庭 observe / reject 复核」页首的上行证伪汇总表(表上印超额口径),也进必办队列 `verdict_falsified`。庭不逐只答、不必逐只落新行:终稿写一节 `## 上行证伪汇总`,只答两问 —— ① 这批有没有共同的错法 ② 有没有哪只今天仍值得买(值得就当普通候选正常裁);postflight 检查 19 核这一节两问都有字。
- **DEC 链**:DEC-262 C1(结构化证伪 · 20:14 求值)→ DEC-327 A-4(2026-11-05 · 用户拍板(略)· 取代 C1 的复核格逐行作答)→ DEC-330 A8(2026-11-06 · 价格型按扣大盘的超额判)
- **执行点**:`src/fetch/research_window.py::render_falsified_digest` · `src/db/pending_rulings.py` · `src/fetch/verdict_falsifier_eval.py::judge_price_excess` · `src/fetch/verdict_falsifier_eval.py::evaluate_verdicts`
- **原语**:`verdict_falsified_where_sql`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `court.falsifier_cluster_direction` · 家数证伪分方向 · 上行型只给庭的观察 / 否(R6)

- **现行说法**:`cluster_count` 证伪分两个方向:跌破型(默认 · 不写 `direction`)= 本线封板 < `min_n_up` 家即命中;上行型(`direction:'up'`)= 本线封板 ≥ `min_n_up` 家即命中。 观察 / 否在等线走强 ⇒ 写上行型(等的事来了 = 观察错了);上行型只给观察 / 否类裁决的 `verdict_falsifier` 用(DEC-338 起庭不再对候选票写观察 / 否 ⇒ 上行型没有新写方,只剩历史行照旧求值与记分),买入类决策 / 卖出预案 / 持仓的证伪是「论点被破」、只认跌破型,写上行型 ⇒ 拒收。 写口活性核按方向:跌破型当晚已 < N 家、上行型当晚已 ≥ N 家 ⇒ 当晚已成立的死证伪,拒收;20:14 求值与记分读口按同一方向判。
- **DEC 链**:DEC-235(预案证伪三选一)→ DEC-262 C1(观察 / 否带结构化证伪 · 同一求值器)→ DEC-328 ⑥(证伪写在等的条件)→ 2026-11-16 周一修复批 R6(台账 #1204 · 用户拍板(略)) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/db/plan_falsifier.py::normalize_falsifier` · `src/db/plan_falsifier.py::cluster_direction` · `src/db/plan_falsifier.py::falsifier_brief` · `src/db/plan_falsifier.py::judge_falsifier` · `src/db/plan_falsifier.py::check_falsifier_liveness` · `src/mcp_servers/record_decision.py::_gate_20d_verdict_falsifier`
- **原语**:`cluster_direction` · `CLUSTER_UP`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `court.hard_fact_and_thesis` · 庭对候选票:核硬事实 + 线级最强票一句论点与复核点

- **现行说法**:庭对候选票只做两件:核硬事实(票卡的硬事实格 · `hard_facts` · 红旗 · 近 7 日公告 · 正负面由你读正文后裁,机器按标题只标「可能正面 / 可能负面」;核过哪条硬事实就裁哪条 `desk_act(op='fact_polarity', task_id='daily_council', items=[…])` · `judge.fact_polarity`)+ 给线级最强票写一句论点与**复核点**(必答对象 = 研判场今晚核心池里 `leader` 角色的票 · 加证据包预裁页的主线龙头留席;其余票庭自己挑 · 机器不排名) —— `record_card_judgement(kind='stock', object_key=<6 位码>, fields={thesis, review_point, line_key?})`:论点一句带来源标签;复核点是机器可判的条件句(只引读数字典里的键 · 例 `line.n_sealed < 3 @10:00`),编不成条件的句子拒收并点名;**复核点到了 ⇒ 机器叫醒执行官必答重判(引当下读数),不是到了就弃**(`night.review_point`);次日机器对着读数逐条结算。 庭不裁买 / 观察 / 否、不出买单、不写买法买区、不排先后;票卡判断栏供白天参考,不是授权。庭夜里还做:持仓法庭 · 顺势账的预算表 · 复盘记分(昨天的打法表逐行 · 预判 · 改写 · 提名 · 放过与买入各对了几成 · 只出读数,不改任何档位)· 给已买的恐慌仓补离场剧本。
- **DEC 链**:DEC-338 ⑤(2026-11-23 · 设计稿 §14.6 B4 · §14.7 第 2 / 4 条) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/mcp_servers/record_decision.py::build_record_decision_server` · `src/db/card_judgement.py::write_judgement` · `src/fetch/night_settlement.py::settle`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `court.override_research_scale` · 换掉研判场最强票要日尺度读数

- **现行说法**:研判场终稿里的「订正」是输入不是裁决;庭给线级最强票写论点时不同意研判场的线卡判断,理由须含 ≥1 条日尺度读数或硬事实 (研究层理由只进仓位 / 止损)。DEC-338 起这是庭规格里的写法要求,没有机器核:写口的自动标注长在作战清单项上,清单停写后不再触发,终稿后核那一支已删(10928d683)。
- **DEC 链**:DEC-313(2026-10-29 · 用户 Q4(略)· Q5「只标注」)→ DEC-316(清单项 `challenge` 标注随挑战子代理撤) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `court.self_select_attention` · 🪦 庭自选深裁 · 线级最强票默认可买 · 落清单 / 梯队 / 跳过(DEC-338 退役 · 庭不出买单)

- **现行说法**:🪦 DEC-338 退役:庭不出买单 —— 线级最强票不再落清单 / 梯队 / 明确跳过,`pick_skips` 停收;庭对候选票的必答换成 `court.hard_fact_and_thesis`(核硬事实 + 线级最强票的一句论点与论点死线 · 票卡判断栏); 「机器不排名」照旧(预裁名次只进读数 · `prerank.no_stage_prior`)。执行点里的四个函数留成空壳(最后一轮清扫删)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-327 A-1 / A-2(2026-11-05 · 用户选(略)· 原话 11-04(略))→ DEC-330 B1(2026-11-06 · 用户(略)· 必答的最强票只留线级)→ DEC-331 N4(2026-11-09 · 用户(略)· 冒头线进必答面)→ 2026-11-12 用户当场拍板(线级最强票默认可买 · 三处之一 · 跳过只认四类硬依据 + 研判场线判断转弱) → 🪦 DEC-338(2026-11-23 · 庭对候选票改核硬事实 + 论点 · `court.hard_fact_and_thesis`)
- **执行点**:`src/fetch/evidence_pack_render.py::_render_court_prerank` · `src/db/battle_plan.py::record_battle_plan_impl`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `court.stubborn_grade_tag_only` · 持仓两档必填 · 死扛命中只贴档 · 不强制议案(闸门 22 不因缺议案拒收)

- **现行说法**:段 A hold 行必填 `stubborn_grade` 与 `greed_grade`(各四档 · 缺一写口拒收);中 / 重(强烈 / 顶部)= 命中,连续两庭命中只贴档、回执建议出议案、`motion_missing` 留痕 —— 缺议案不拒收、不强制议案;议案率是读数,<100% 是常态不是闸坏。
- **DEC 链**:DEC-244 D6 → DEC-287 §7 6a / W1-E E.1(2026-10-14 · 只贴档不强制议案)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_hold_grades_required`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `crowding.reading_only` · 拥挤读数只印 · 可作推翻依据之一

- **现行说法**:拥挤读数(炸板 / 游资出口 / 融资 / 户数 / 人气)照印,可作推翻依据之一;仓位不由反证条数或拥挤分位换算。
- **DEC 链**:DEC-287 E-3(2026-10-14)· DEC-289 P6
- **执行点**:—(未登记代码执行点)
- **退役说法** 61 句 · **退役句式** 4 条 · **复审**:2026-10-29

### `face.candidate_surface` · 候选面 = 庭的读数面(证据不设闸 · 闸只在动作)

- **现行说法**:候选面 = 市场主线龙头(按同波首封认 · 簇外高标与不在任何行的同波龙头也上桌)与卡位票(含簇内未涨停强候选)∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗(`face.research_window`)∪ 强概念 · 大涨不封板 —— 这是庭的读数面(票卡夜版盖持仓 ∪ 各线前排 ∪ 有夜里论点的票);白天的盯盘面另由当下最强的线定(`readings.line_confirm_expand`),不由候选面定; 庭的必答 = 持仓 · 线级最强票的一句论点与复核点 · 硬事实(`court.hard_fact_and_thesis`),其余候选票可写可不写; 证据不设闸,闸只在动作(DEC-227);没点火的研究票不进庭,只挂 advisory 观察腿。
- **DEC 链**:DEC-218 D6 → DEC-227(方向外机械点火簇)→ DEC-233 Q1(主线龙头第一项)→ DEC-257 ①⑧ → DEC-276(簇外高标)→ DEC-300(强概念许可面)→ DEC-314 A-1(回踩窗不按距点火 / 离点火位准入)→ DEC-331 N4(2026-11-09 · 冒头线上桌) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/court_prerank.py::load_face`
- **退役说法** 7 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `face.form_circle` · 形态圈 = 谁有分钟级买点读数:持仓 ∪ 点名 ∪ 两张榜对象的龙头前排中军 ∪ 三本账候选池 ∪ 逆向候选;分钟形态由分钟盯盘每拍按快照判

- **现行说法**:**形态圈** = 谁有分钟级买点读数:持仓 ∪ 执行官点名与用户提示 ∪ 两张榜(强度 · 容量)每张线 / 簇前 `CIRCLE_TOP_K_THEME`(8)· 板块前 `CIRCLE_TOP_K_BOARD`(8)个对象的龙头 / 前排 / 中军 ∪ 三本账候选池(点名的票 · 点名对象的龙头前排中军)∪ 逆向候选(前一交易日跌幅进全市场后 `CONTRA_DROP_SHARE`(10%)、近 `CONTRA_LOOKBACK_TD`(20)个交易日在成员表里当过龙头或前排)。不按打法表档位取;形态圈 ⊂ 分钟报价圈(不在的并进去);当天两张榜还排不出时用上一交易日收盘那一拍的两张榜;必答范围按核心池角色认的票也并进圈(范围 ⊆ 形态圈)。 分钟形态判据(分钟盯盘每拍按全市场快照拼的分钟线判 · 形态圈全部票):**⑥ 承接** = 开盘后第一次回踩:上冲段(09:31 起到日内高点 · 至少 3 拍 · 竞价额不算)之后第一次回到分时均价 ×(1 ± 0.6%)以内或其下 → 下一拍收在均价之上 → 回踩那几拍成交额增量均值 < 上冲段 × 缩量比(起步 0.6 · 滚动键 `form.absorb_shrink_ratio`);**⑩ 趋势回踩**(事件 `trend_pullback` · 不限中军)错了在哪认 = 收盘跌破回踩那条线;**突破格** 分钟线不足 20 根 ⇒ 判不了、量比门槛 = 放量不涨同一个滚动键;**逆向止跌** 只给真跌过的候选、先过候选不合格 / 今天装不下两桶。新进圈前 `FORM_MIN_TICKS` 拍判不了。快照拼出来的分钟线只答形状(日内最高在哪拍 · 回踩后几分钟没创新低 · 涨跌分钟量 · 分时均价路径),价位类判据(不破昨低 · 不破点火位 · 关键位)用快照累计日低(真日低)。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 2 路 B · 行为表 B-1 · B-5 · B-12)
- **执行点**:`src/fetch/form_circle.py::circle_now` · `src/fetch/form_circle.py::assemble_circle` · `src/fetch/form_circle.py::contra_candidates` · `src/fetch/form_circle.py::board_objects_now` · `src/fetch/form_circle.py::pool_members_in` · `src/fetch/minute_watch.py::run_minute_watch` · `src/fetch/minute_forms.py::run_minute_forms` · `src/fetch/minute_forms.py::snap_true_lows` · `src/fetch/minute_forms.py::contra_wake_fields` · `src/fetch/tactic_events.py::_above_prev_low`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `face.research_surface` · 方向内 / 研究面 = key_stocks ∪ 链图权威锚节成员 · 概念映射 = 方向映射(方向外)

- **现行说法**:「方向内 / 研究面」= `key_stocks` ∪ 链图权威锚节成员;概念映射命中 = 方向映射(方向外 · 只作反向验证);移出 `key_stocks` 前核链图(`research_face_lost`)。
- **DEC 链**:DEC-218 D6 → #466 / #519 / #612 → #636(研究面收窄 · 概念映射改方向外)
- **执行点**:`src/fetch/intraday_readings_job.py::run_intraday_readings` · `src/fetch/intraday_s0.py::record_round` · `src/fetch/readiness_packs_job.py::run_intraday_readiness` · `src/fetch/redflag_daily.py::research_face_membership`
- **原语**:`RESEARCH_FACE_SRCS`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `face.research_window` · 研究选票回踩窗 · 本轮有点火、已过点火当日的研究选票都上桌(距点火 / 离点火位只印)

- **现行说法**:研究选票回踩窗:active 方向 `key_stocks` 里本轮有点火(60 个交易日内有驱动源点火)、已过点火当日的研究选票都上桌(点火当日在方向内点火榜上); 距点火天数与离点火位只印读数(DEC-298 · DEC-314 A-1),不决定上不上桌;每行印回踩限价(回踩支撑方最近一档优先 · 支撑缺位才退前收 × N · DEC-257 ② → DEC-262 C5 ③ · `research_window.pullback_limit`)与回踩量能读数;是许可面(可裁、不必答 · DEC-327 A-2)。
- **DEC 链**:DEC-257 ①(2026-09-29 立)→ DEC-298(距点火 / 离点火位改必答读数)→ DEC-314 A-1(2026-10-29 用户(略)· 准入不再按这两条)
- **执行点**:`src/fetch/research_window.py::load_research_window` · `src/fetch/research_window.py::render_unknown_resolvers` · `src/fetch/court_prerank.py::load_face` · `src/fetch/evidence_pack_render.py::render_pack_file`
- **原语**:`load_research_window` · `WINDOW_MIN_TD`
- **退役说法** 3 句 · **退役句式** 1 条 · **复审**:2026-11-12

### `facts.three_mechanical` · 机械事实三条(在桌 · 本轮有点火 · 红旗干净)· 距点火 / 离点火位 / 段位只是必答读数

- **现行说法**:三个机械事实 = 在桌(方向内或主线上桌)∧ 本轮有点火 ∧ 红旗干净;距点火天数与离点火位是必答读数,不是达标条件 (DEC-298),段位必答不是闸(自己答了 `distribute` 的票不新买(自洽核 · 对象的派发确认另是默认拦、先改判再买 · `gates.default_block_overridable`) · DEC-287 E-1)。机械落选只剩 红旗 hard / 派发段 / 窗内未点火 / 兑现窗 >10 且无推翻依据;庭的必答对象(在场持仓 · 线级最强票的一句论点与复核点 · `court.hard_fact_and_thesis`)不走一行式机械落选。 反向证据门不再按这三条开口(那一支 DEC-338 最后一轮清扫已删 · 现只看自判 `early_markup` 却缩手 · `court.disconfirming_evidence`)。
- **DEC 链**:DEC-300 A-4(2026-10-20 · 用户(略))→ DEC-327 A-1 → DEC-338(2026-11-23) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 14 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `gates.buy_hard_three` · 买入的闸分四档:硬拦两类 · 默认拦可带证据推翻 · 必答读数 · 只印

- **现行说法**:买入的闸分四档(`config/desk_guards.yaml` 逐条有开关 · 快核与写口执行): **硬拦(程序 · 没人能改)** = 程序底线(单只上限 · 持仓只数 · 日与周停手线 · T+1 · 涨跌停能否成交 · 亏损仓不加)与走不掉类硬旗(退市 / ST 类 · 立案 · 审计意见「无法表示 / 否定」· `redflag.hard_no_bet`); **默认拦、可带证据推翻** = 模型已裁定为「派发确认」的簇 / 原因词线(板块不在此列 · 要买先改判状态 · `gates.default_block_overridable`)· 兑现窗超 10 日 · 游资出口日(后两条照推翻协议); **必答读数(不拦)** = 待分流 · 板块的派发确认 · 质押 · 商誉 · 缺数据(当场查实写出处)· 距点火与高潮龙头 · 这只票的类型与今天的打法表配不配; 其余读数只印。研究覆盖(档案)不是下注资格。闸重排的目的是去噪与纠错(状态乱翻 · 把 ETF 当个股拦 · 归属打架),不是为了多买。
- **DEC 链**:DEC-198 / 199(只裁有档案)→ v6-C 闸门 18 翻转(2026-08-27)→ DEC-218 D2 / §4.6(档案家族退役)→ DEC-287 E-1 → DEC-289 P6 → DEC-298 → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `gates.default_block_overridable` · 默认拦、可带证据推翻:派发确认先改判再买(题材簇 / 原因词线 · 板块的派发确认是必答读数)

- **现行说法**:模型裁定(或未被改写的机器初判)为「派发确认」的簇 / 原因词线,新开与加仓默认被拦(板块的派发确认是必答读数、不拦 · `phase.line_state` · DEC-342 A-10)(快核键 `leader_break`);执行官判断它仍可做 ⇒ 先用 `record_line_ruling` 改判状态(≥2 条当下读数 · 机器核事实 · 留痕),改判之后同一张单再下即过; 「改判之后 30 分钟内在同一对象上买入」在指令账记 `price_trace.rejudged_within_30m=true` 与改判过的对象 `rejudged_objects`(`desk_floors.rejudged_objects` · 名单与快核取最严状态同一份:第 ① 行认的 ∪ 归属线 ∪ 所在题材簇 · 换个对象认绕不开 · 读失败当没有),每日对账单列一类,只作读数。兑现窗超 10 日与游资出口日照旧按推翻协议(`override_of` + `override_basis`)。 快核看的对象 = 第 ① 行认的 ∪ 归属线 ∪ 所在题材簇里最严的那个(`desk_floors.object_state_strict` · 换个对象认不绕过 · 回执点名触发对象)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_floors.py::object_state` · `src/core/quick_check.py::quick_check` · `src/db/desk_floors.py::object_state_strict` · `src/db/desk_floors.py::rejudged_objects` · `src/db/desk_floors.py::_object_candidates` · `src/core/quick_check.py::distribution_must_answer` · `src/db/desk_act.py::_board_distribution_part` · `src/db/desk_act.py::distribution_ack_problems` · `src/db/desk_floors.py::_severity_of` · `src/fetch/tactic_events.py::buyable_of` · `src/fetch/object_wakes.py::initial_state_wakes` · `src/fetch/tactic_events.py::wake_block` · `src/db/desk_act.py::desk_buy_checks`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `gates.ev_geometry_retired` · RR 只印卡面与兑现腿 · 不是闸不是排序键

- **现行说法**:RR 只印卡面与兑现腿,不是闸也不是排序键;「EV>0」「几何」两道闸已退役。
- **DEC 链**:DEC-218 D7(2026-09-04)
- **执行点**:—(未登记代码执行点)
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `gates.g20_family` · 闸门 20 系列 · 段位必答与证据尺度(只打标不减档)

- **现行说法**:闸门 20 段位必答(自答 `distribute` 不新买 · 追高必答)· 20b `unknown` 两义(`unknown_kind` = data_gap / judgment)· 20c `unknown_resolver`(哪条读数成立就改判)· 20d 证据尺度(反证按 d / w / m / q 打字母、只印不减档;theme_ignition / chain_leadlag 单的反证不收研报 / 一致预期类读数〔硬事实例外〕)· 20e 博弈四问(庭 `candidate_verdict` / `portfolio_action` 答了段就每问必答 · 持仓法庭每仓同样 · 无配额)· 20g 机器 early_markup 被改判须附反证;庭对候选票的观察 / 否不过 20 / 20b / 20c / 20e / 20g(DEC-327 A-3);庭买入类的最强反方由 `court.counter_case` 核(DEC-316);没有任何一道按反证条数或拥挤分位减仓 / 减档。
- **DEC 链**:DEC-218 D0 → DEC-262 C1 / C2 / C6 → DEC-257 ⑦ → DEC-287 E-3 / M-4 → 闸门 20g(2026-10-07)→ DEC-298(追高必答)→ DEC-327 A-3 → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_20_cycle_phase_consistency` · `src/mcp_servers/record_decision.py::_gate_20b_unknown_kind` · `src/mcp_servers/record_decision.py::_gate_20c_resolver_at_write` · `src/mcp_servers/record_decision.py::_gate_20d_evidence_scale` · `src/mcp_servers/record_decision.py::_gate_20e_game_q` · `src/mcp_servers/record_decision.py::_gate_20g_machine_markup_override`
- **退役说法** 3 句 · **退役句式** 1 条 · **复审**:2026-11-26

### `gates.rejections_logged` · 被拦一律留痕:快核拒 · 写口闸拒 · 试算被拦没发指令

- **现行说法**:任何一道闸拦下买卖,都落一行机器留痕:快核拒 ⇒ `desk_quick_check_rejections`;写口闸拒(快核之前被拒的指令 · 含用户坚持的单)⇒ `desk_gate_rejections`(时刻 · 任务 · 票 · 方向 · 闸的键 · 回执 · 依据类);快核拒单表那一行没写成(连接抖动 · 只 warning)⇒ 由写口闸拒单表接住(认法 = 快核前缀 ∧ 回执里真带留痕号 `desk_rejections.QUICK_CHECK_TRACE_MARK` · 两张表不会都漏);执行官试算被拦而没发指令 ⇒ 放过账记 `kind='blocked'`(带闸的键 · 写法 `desk_act(op='pass', …, blocked_by=<闸的键>)`)。 **写口(买入五行 · 卖出依据 · 放过 · 条件)一次把全部缺项与错项一并拒回**(每项:哪个字段 · 为什么 · 正确写法一句 · 拒绝那一行 `desk_gate_rejections.items` 存同一份;放过与条件被拒也落这张表〔票码空 · 不算那只票被拦〕;形状 → 写口事实 → 快核底线三步,每一步内一次全报)。 三处并进 `query_battle_plan().rejections`,夜里庭与机会账读同一份;机会账「底线拦」一格按它数。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_rejections.py::gate_key_of` · `src/db/desk_rejections.py::record_gate_rejection` · `src/db/desk_rejections.py::rejections_of` · `src/mcp_servers/record_decision.py::_log_desk_gate_rejection` · `src/db/desk_act.py::record_pass` · `src/fetch/opportunity_ledger.py::desk_outcomes` · `src/db/desk_rejections.py::is_quick_check_receipt` · `src/db/desk_rejections.py::record_desk_act_rejection` · `src/db/desk_rejections.py::items_for` · `src/db/desk_rejections.py::note_items` · `src/db/desk_act.py::_log_desk_act_rejection` · `src/db/desk_act.py::register_condition` · `src/db/desk_act.py::cancel_condition`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `hot_money.exit_day_prior` · 游资出口日 = B 类默认先验 · 可按推翻协议推翻

- **现行说法**:游资出口日照印读数 + 校准表,是默认先验(B 类):庭的观察 / 否与执行官的五行买入同一口径,不推翻照旧拒,可按推翻协议(`override_of=['hot_money_exit']` + ≥2 类结构读数)推翻;追高只印读数不减分。
- **DEC 链**:DEC-289 P6(2026-10-16) → DEC-338 C9(2026-11-23 · 主会话裁定 · 对执行官的五行买入照旧)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_override_protocol` · `src/mcp_servers/record_decision.py::_gate_c8_no_retail`
- **退役说法** 3 句 · **退役句式** 3 条 · **复审**:2026-11-23

### `hot_money.seat_buy_intent_only` · 席位买入只作资金意图读数之一 · 不单独构成买入理由(跟随入场维持否决的现行边界)

- **现行说法**:**席位买入只作资金意图读数之一**:龙虎榜 / 派系席位在买侧(净买 · 抱团 · 头部派系现身)读成这只票的资金意图(接力 / 锁仓),和本线状态(DEC-312)、次日承接、强手成本带一起读,进四问与仓位 · 止损;**不能单独构成买入理由** —— 「他买我也买」的跟随入场维持否决(DEC-163 批 4 · DEC-200 G-2),买谁按资金假设逐条核(`desk.money_intent_decides` · DEC-303)。 席位在卖侧(游资出口 · 锁仓型高溢价席位在卖 · 头部撤散户接)是出口确认证据;游资出口日怎么读见 `hot_money.exit_day_prior`。
- **DEC 链**:DEC-163 批 4(2026-07-12 · 席位跟随入场框架退役 · 游资价值转向出口确认 + 定量画像)→ DEC-200 G-2(2026-08-21 · 周度画像接出口确认 · 跟随入场维持否决)→ DEC-303 B1(2026-10-23 · 数据提醒看谁 · 资金意图决定买谁)→ DEC-312(2026-10-28 · 派发看本线状态 · 单子大小的资金流是意图读数之一)→ DEC-315 B7(2026-10-29 · 用户(略))
- **执行点**:`src/fetch/evidence_pack.py` · `src/fetch/f0_nomination.py::_mechanical_rows`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-12

### 🪦 `leg.by_consensus_form` · 🪦 进场跟当天一致看多形态走(庭腿形机器 · DEC-338 退役)

- **现行说法**:🪦 DEC-338 退役:庭不出买单,也就没有腿型(突破腿 / 回踩腿 · 双挂 · 只挂回踩时自动补突破腿 · 回踩腿降观察);按当天形态选买法交执行官当场定(入场类别 `desk.entry_classes` · 读法住战法簇)。 唯一执行点 `trade_plan_tools._apply_court_leg_shape` 留成空壳(最后一轮清扫删)。恢复条件:机会账连续若干周显示某类入场明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键)。
- **DEC 链**:2026-10-20 用户拍板(取代 DEC-272 ③(略))· 锁仓型排队单照 DEC-289 P5 / P7-6(10-20 14:4x 用户选(略))→ DEC-330 B9(2026-11-06 · 用户(略)· 撤 DEC-257 ② 研究票默认回踩)· DEC-330 B1(双挂的最强票只认线级)→ DEC-334 I(2026-11-12 北京 02:4x · 用户(略)· 一字板隔夜排队单停用) → 🪦 DEC-338(2026-11-23 · 庭腿形机器退场)
- **执行点**:—(未登记代码执行点)
- **退役说法** 21 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `night.missing_forms` · 夜里产物的五种形态 · 缺哪一样各自怎么办(不合并成「夜链没跑」总开关)

- **现行说法**:夜里产物按形态各有机器行为(研判场 · 庭 · 哨兵缺席是独立的格子,不合并成一个总开关):① 齐(当日计划行在 ∧ 打法表在 ∧ 线卡判断栏在 ∧ 持仓剧本盖住每只持仓)⇒ 正常;② 缺判断栏(当日没有线卡行)⇒ 不因此拒,线卡判断栏整格写「夜里判断缺」,执行官以盘面认对象; ③ 缺打法表(计划行里没有 `playbook` 块或版本日期不是当日)⇒ 不因此拒,执行官开场按机器底图自己写一份简版并标「无夜版」(`playbook.table`); ④ 缺持仓剧本(当日计划行里没有某只持仓)⇒ 买入正常,卖出 / 做T / 加仓挂父项时回退到最近一份带这只票剧本的计划行(往回至多 `HOLDING_SCRIPT_LOOKBACK_TD` 个交易日 · 指令里记剧本日期),保护腿沿用上一夜的、止损只收紧,持有期保护腿不因到期失效(`holding.protection_rolls_daily`),P0 卡与账户卡标剧本日期; ⑤ 机器底图也缺(当日缺夜版卡,或机器锚读不到)⇒ 顺势账的档位读不到 ⇒ 顺势账买入拒(程序底线要用的数读不到),逆向账 · 事件账 · 卖出与机器代卖照常。 有效档:计划行在 ⇒ 用庭定的;计划行不在 ⇒ 用机器锚 `env_gear_daily.machine_gear`(回执与卡上写明「环境档取机器锚」);两样都读不到才拒顺势买入。任何一张卡的数据日不是上一交易日 ⇒ 那一格标陈旧并印数据日,陈旧不当 0、不当否定。
- **DEC 链**:DEC-338 ⑧(2026-11-23 · 设计稿 §14.6 B8 · W0-SPEC §3 行为表二) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/desk_floors.py::load_context` · `src/db/desk_floors.py::effective_gear_of` · `src/db/desk_floors.py::holding_scripts_asof` · `src/fetch/object_cards.py::gear_cells` · `src/db/holding_stops.py::_script_of`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `night.review_point` · 夜里的条件是复核点:到了必答重判,不是到了就弃

- **现行说法**:线卡的「怎样算坏」(`weak_if`)与票卡的复核点(`review_point`)到了 ⇒ 机器发 `WAKE review_point`,执行官必答重判(引当下读数:这个对象 / 这只票此刻还成不成立),可以继续做、可以放弃;**不是到了就弃**。夜里的方向是昨天盘面的外推,白天的认线与弃线由执行官按当下读数写。写口键 `review_point`(改名前的写法 `dead_line` 照收 · 两个只许带一个 · 读口与夜里结算两个键都出)。 依据:N 流感线 N:N 只封 1 家,研判场的坏条件与庭给 XXXXXX 写的条件同时到,执行官据此放弃弱转强预案,该票收盘 N。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/card_judgement.py::_validate_stock` · `src/fetch/night_settlement.py::settle` · `src/db/card_judgement.py::with_review_point_alias` · `src/fetch/object_wakes.py::review_point_wakes`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `phase.distribute_primary_cluster` · 派发 / 待分流 ⇒ 禁新买只认票的归属线(一票一源 · 日夜同一口径)

- **现行说法**:派发确认的默认拦(`phase.line_state` · `gates.default_block_overridable`)**只认买入第 ① 行所认的那个对象**(题材簇 / 原因词线 / 板块)此刻的状态:有模型裁定按裁定,没有按机器初判; 一只票短期只有一个来源(`line.one_stock_one_source`),挂名的线 / 簇(票只是概念成员)的状态只印读数、不拦;认单票事件(`event:`)的买入没有簇状态可拦,必答一句「所属板块此刻的强弱读数」。 行业 ETF 的归属对象 = 映射表 `config/etf_line_map.yaml` 映射的簇 / 板块(`etf.wide_line_leg`)。夜里预裁 · 写口 · 白天快核读同一份归属与同一份状态。
- **DEC 链**:DEC-306(2026-10-26 用户(略)· 取代 DEC-302 ② 主簇判法)· DEC-312(2026-10-28 · 判据换成线状态 · 归属口径不变) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/direction_phase_leg_guard.py::split_states` · `src/db/desk_floors.py::line_state_live`
- **退役说法** 10 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `phase.line_state` · 线 / 簇的状态:机器给初判(带防抖)· 模型裁定 · 待分流必答不拦 · 派发确认默认拦可改判(题材簇 / 原因词线 · 板块的派发确认 = 必答读数)

- **现行说法**:线 / 簇的状态分两步:**机器初判**(标「机器初判」带依据读数)→ **模型裁定**(研判场夜里 · 执行官盘中 · `judge.machine_initial_model_final`)。 机器初判按这条线自己的读数(都按归属这条线的票):H 高度断层(今日线内最高封板 < 昨日且昨日 ≥2 板 · 有人接上高度 = 换龙 ⇒ 不成立 · 今日 0 封板只算 B · 按同一时刻比:这个时刻的高度进度对近期同一时刻的分布(早盘不拿收盘口径套))· B 广度收缩(封板 ≤ 昨日一半且昨日 ≥3 家 · 盘中另比今日峰值)· L 亏钱效应(线内炸板率与线内跌停 · 门槛按这条线自身近期分布的滚动口径 · `meta.rolling_thresholds`)· M 昨停股今日亏钱(昨停溢价显著转负 / 昨日本线涨停今日大面)· **价**(P 价格广度转弱(中位 <0 ∧ 上涨占比 < 这个对象自己近 20 日同一时刻的下尾)∧ T 跨日破位(等权指数 < 5 日线 ∨ 自近 10 日高回撤 > k × ATR20)两条同时成立才算一类 · 题材线与簇共五类);板块与当天 0 封 0 炸(且无跌停 / 大面 / 溢价转负)的对象只看价(价成立 = 待分流 · 次日仍成立 = 派发确认 · 价不成立且站回 5 日线 = 再吸筹);依据句印这一拍真用的门槛;读不到的类记「缺」,不当不成立; 当日 ≥2 类 = **待分流** · 连续两日 ≥2 类 = **派发确认** —— 盘中:昨夜待分流、今天连续两拍 ≥2 类即翻派发确认;日尺度上 <2 类而封板少于昨日或为 0 ⇒ 维持原态(不当恢复)· 待分流后 <2 类且封板不少于昨日 = 再吸筹。夜里与盘中用**同一把尺、同一份成员归属**(`line_state.judge_state` · 夜里一天一拍 · 盘中 5 分钟一拍 · 一个函数出状态 · 卡面与闸读同一个值)。 **两条防抖**:进待分流要连续两拍 ≥2 类;出待分流也要连续两拍 <2 类,且封板不少于进入时并大于 0(封板归零之后不算恢复);连续两拍一类都没成立(没有亏钱)⇒ 出待分流(即使封板为 0)。当天成立过的新线当天不撤。 **待分流 = 必答读数,不拦**:买入第 ① 行所认的对象处在待分流 ⇒ 五行里多答一句「分流往哪边走的读数」(第 ① 行 `readings` 要 ≥2 个不同的键 · 不够 ⇒ 快核拒这一张、补一条再下 · `desk.buy_five_lines`)。 **派发确认 = 默认拦(题材簇与原因词线)· 板块的派发确认 = 必答读数(不拦)**:机器初判或模型裁定为派发确认的簇 / 原因词线,新开与加仓被拦;第 ① 行所认的对象是板块而它处在派发确认 ⇒ 不拦,五行里多答一句「已判派发确认 · 为什么还买」(依据 = 路 A 板块 60 天重放:派发确认后 5 日对中证1000 超额 −0.52% 区间跨 0 · 对象集内全在跨日强势前列 · 用户 12-03 拍板 · DEC-342 A-10),派发确认后 5 日超额进每日对账读数;要买,先改判这个簇的状态(`record_line_ruling` 的 `state` · 引 ≥2 条当下读数 · 留痕),改判后放行,改判后 30 分钟内的同簇买入在每日对账里单列。持仓在模型裁定为派发确认的簇里 ⇒ 仍必出终态。 机器初判为派发确认而模型还没裁 ⇒ 对持仓所在簇与打法表点名的簇,机器发必答「先裁状态」。龙头断板 / 换龙只是 H 里的一个事实。票级派发 / 建仓签名只并排印,作票级卖出与拥挤读数。
- **DEC 链**:DEC-312(2026-10-28 用户(略)「这个方向就对了」· 取代 DEC-283 R3 判据对象 · DEC-274 D · DEC-273 Q4 · DEC-253 P1 三判据 · 恢复 DEC-272 ②)→ DEC-314 A-2(2026-10-29 用户(略)· 取代 DEC-262 C6)→ DEC-326(2026-11-02 用户(略)· 补次日不在主线页的线) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/fetch/line_state.py::line_classes` · `src/fetch/line_state.py::judge_state` · `src/fetch/direction_phase_leg_guard.py::split_states` · `src/fetch/direction_phase_leg_guard.py::build_line_days` · `src/db/desk_floors.py::line_state_live` · `src/mcp_servers/record_decision.py::_gate_distribute_signal` · `src/core/quick_check.py::quick_check` · `src/fetch/court_prerank.py::apply_game_signature` · `src/fetch/court_prerank.py::build_readings` · `src/db/desk_floors.py::etf_home_key` · `src/fetch/line_facts.py::compute_line_rows_ex` · `src/fetch/line_facts.py::map_line_state` · `src/db/desk_floors.py::object_state` · `src/db/desk_floors.py::object_state_strict` · `src/fetch/direction_phase_leg_guard.py::prior_memos_of` · `src/fetch/line_state.py::price_class` · `src/fetch/line_state.py::classes_missing` · `src/fetch/line_state.py::rule_set_for` · `src/fetch/holding_basket.py::daily_state` · `src/fetch/line_facts.py::object_price_day` · `src/analytics/object_price.py::attach_line_prices` · `src/fetch/line_state.py::class_values` · `src/core/quick_check.py::distribution_must_answer` · `src/fetch/board_dist_after.py::board_dist_after` · `src/fetch/scorecards_job.py::render_digest_section`
- **原语**:`line_classes` · `judge_state` · `apply_game_signature` · `price_class`
- **退役说法** 44 句 · **退役句式** 3 条 · **复审**:2026-12-04

### `phase.must_answer_not_gate` · 段位是必答判断不是买入闸 · 只有派发禁新买

- **现行说法**:段位(主力周期哪一段)是必答判断,不是买入闸:自己答了 `distribute` 的票不新买(自洽核 · 对象的派发确认另是默认拦、先改判再买 · `gates.default_block_overridable`);`unknown` 必附 `unknown_kind` + `unknown_resolver`,`accumulate` 下注须写清为什么现在就是买点(≥2 条读数)。 庭对候选票的观察 / 否与票卡判断栏不答段位(DEC-327 A-3);执行官每笔买入(五行第 ② 行 `stock.cycle_phase` · `desk.buy_five_lines`)、持仓法庭每仓照旧必答。
- **DEC 链**:DEC-287 E-1(2026-10-14)→ DEC-327 A-3(2026-11-05 · 适用面收窄) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 19 句 · **退役句式** 1 条 · **复审**:2026-11-26

### 🪦 `plan.all_buys_by_funding` · 🪦 作战清单 = 当晚全部买单按资金优先序(DEC-338 退役 · 买哪只、先后由执行官当场定)

- **现行说法**:🪦 DEC-338 退役:夜里不再出买单 —— 没有作战清单;买哪只、先买谁由执行官白天当场定(`desk.full_discretion`),每笔写五行(`desk.buy_five_lines`); 夜里唯一的买入决定是恐慌腿(`plan.night_buy_only_panic_leg`)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-287 C-1 / D-2(2026-10-14) → 🪦 DEC-338(2026-11-23 · 夜里不再出买单)
- **执行点**:—(未登记代码执行点)
- **退役说法** 10 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `plan.base_map` · 夜里的产物 = 底图(机器四张对象卡 · 线卡判断栏 · 每仓明日剧本 · 环境档 · 硬事实)· 不出买单

- **现行说法**:夜里的产物是底图,不是指令。机器那一半(收盘后 0-LLM · 夜链跑不跑都出):对象卡夜版(账户 · 市场 · 簇 · 线 · 板块 · 票 · 读口 `query_object_card(kind, key, when='night')`)· 硬事实表 · 前向收益表 · 当天机会账结算 · 十维市场读数与路径基率 · 簇提议 · 跷跷板对 · 外盘映射 · 四张记分卡; 判断那一半:**研判场**写市场状态句 → **打法表第一版**与**明日路径预案**(`playbook.table` · `playbook.path_plan` · 落 `record_battle_plan(playbook=…)`)→ 簇的认定与状态裁定(`cluster.theme_cluster`)→ 线卡判断栏(明天怎样算强、怎样算坏 = 复核点 · `night.review_point`)→ 三本账的候选池(对象,不是买单); **庭**写持仓法庭(每仓明日剧本 = 次日预期表三支 + 两种止损 · 终态 · 论点还在不在)· 顺势账的预算表(环境档 · 机器锚上下一档 + 理由)· 候选票的硬事实与线级最强票的一句论点(带复核点 · `court.hard_fact_and_thesis`)· 复盘记分(只出读数)。 作战计划写口 `record_battle_plan` 收:打法表块 `playbook`(研判场)· 环境档 · 持仓剧本 · 账户回撤格 · `portfolio_line`(庭);停收的入参传了整单拒收并逐条指路。夜里不写买哪只、买法、买区、首笔与先后。 缺了哪一样各自怎么办见 `night.missing_forms`;白天怎么用底图见 `desk.full_discretion`。
- **DEC 链**:DEC-338 ①(2026-11-23 · 设计稿 §14.1 / §14.6 B · 用户 11-18 / 11-22) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/battle_plan.py::record_battle_plan_impl` · `src/fetch/object_cards.py::build_night_cards` · `src/mcp_servers/record_decision.py::_gate_night_no_buy_class`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### 🪦 `plan.carry_over` · 🪦 在途买单续列不重裁(DEC-338 退役 · 没有夜里的在途买单)

- **现行说法**:🪦 DEC-338 退役:夜里不出买单,也就没有要续列的在途买单;「在途」只指执行官已发未成交的买入指令(当日有效 · `exec.desk_auto_fill`); 持仓剧本的延续不受影响(当日缺剧本回退最近一份 · `night.missing_forms`)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-286 ② → DEC-287 C-1 → 🪦 DEC-338(2026-11-23)
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `plan.dead_line_above_limit_down` · 复核点与止损不落跌停价(只提示 · 照收)

- **现行说法**:复核点与止损不落跌停价(只提示 · 照收):明天价格最低只到跌停价 ——「跌破 / < X」X ≤ 跌停价、「≤ X」X < 跌停价都不可能成立(N XXXXXX 写的 N 正好等于跌停价)。 跌停价 = 服务日上一个交易日的收盘 × (1 − 板幅) 四舍五入到分(板幅按 `board_rules`);库里最近的收盘不是上一交易日的 ⇒ 当作读不到。 持仓剧本的 `stop` 与 `sell_plan[]` 跌破价 · 持仓 kill 条款 · 卖出侧预案的 `close_below` · 票卡复核点服务日碰不到 ⇒ 回执 `limit_down_hints` 点出碰不到的那一支、照收 —— 持仓的线是多日线 / 分层线,跌停那天本来也卖不出,拒收会逼庭把止损收到一个板幅以内;一句里读出几个价逐支核;最近收盘读不到 ⇒ 照收,回执印一句未核。
- **DEC 链**:DEC-235(死证伪拒收 · 下单夜已成立的证伪不收)→ DEC-331 整链 1.11(竞价死线 = 论点死线)→ 2026-11-16 周一修复批 R5(台账 #1222 ① · 用户拍板(略)) → DEC-338(2026-11-23 · 买入剧本 / 买入预案退场 ⇒ 拒收那一半没有对象) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/limit_down_guard.py::serving_limit_down` · `src/db/limit_down_guard.py::break_clause_prices` · `src/db/limit_down_guard.py::holding_script_lines` · `src/db/limit_down_guard.py::dead_line_hints` · `src/db/limit_down_guard.py::load_serving_floors` · `src/db/limit_down_guard.py::kill_floor_hints` · `src/db/battle_plan.py::dead_line_floor_errs` · `src/mcp_servers/trade_plan_tools.py::falsifier_limit_down_errs` · `src/mcp_servers/record_decision.py::_kill_floor_hints_for`
- **原语**:`dead_line_hints` · `kill_floor_hints`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-26

### 🪦 `plan.emergent_slot` · 🪦 冒头预案 · 研判场点名 ⇒ 庭必答 · 盘中两拍成簇叫醒(DEC-338 退役 · 新线由机器认线 + 执行官当场判)

- **现行说法**:🪦 DEC-338 退役:夜里不写冒头预案,没有冒头名额与冒头首笔;新线由白天机器认线(线 × 时刻表 `line_tick_5min` · 线起 `line_rise` / 线成形 `line_formed` / 扩散 `line_spread` 叫醒)+ 执行官当场判(`desk.full_discretion` · `desk.buy_five_lines`); 冒头候选页(`emergent_candidates_daily`)留作研判场线卡的一个来源。执行点里的五个函数留成空壳(最后一轮清扫删)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-331 N4(2026-11-09 用户 16:5x(略)→ 19:1x 确认 v2:补载体 + 叫醒 + 必答 · 底线照拦) → 🪦 DEC-338(2026-11-23 · 冒头预案 / 名额 / 冒头首笔退场)
- **执行点**:`src/db/battle_plan.py::record_battle_plan_impl`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `plan.night_buy_only_panic_leg` · 夜里场次的买入类裁决一律拒并指路(恐慌日的宽基也由执行官白天按逆向账买)

- **现行说法**:夜里场次(决策写口白名单里除作战台两场与用户对话之外的任务:裁决庭 · 隔夜哨兵 · 周会 …)写股票的买入类裁决**一律拒并指路**(不论恐慌格成不成立):票的论点与硬事实写票卡判断栏(`court.hard_fact_and_thesis`),买入由执行官白天按五行下(`desk.buy_five_lines`);恐慌日的宽基由执行官当天尾盘按逆向账买(`etf.beta_rebound` · `book='contra'` + `book_basis.kind='panic_grid'`)。成交事实回报是记账,不在此列。
- **DEC 链**:DEC-338(2026-11-23 · 主会话裁定 C10 · 设计稿 §14.4 第 1 条 · §14.6 B5) → DEC-341(2026-11-26 · 整体修复 · 恐慌腿那一支退场 · 键名沿用)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_night_no_buy_class`
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-11-27

### `plan.night_strategy_day_execute` · 夜里备底图、定战略,白天定战术并执行(作战计划 = 底图 · 哨兵报隔夜事实 · 执行官直接成交)

- **现行说法**:夜里备底图、定战略,白天定战术并执行:夜链(机械就绪 → 研判场 → 裁决庭)收成一份作战计划 = 底图(打法表与明日路径预案 · 簇的认定与状态裁定 · 三本账的候选池 · 顺势账的预算表〔环境档〕· 每仓明日剧本 · 硬事实 · `plan.base_map`),夜里不出任何买入决定(恐慌日的宽基由执行官当天尾盘买 · `etf.beta_rebound`); 隔夜哨兵把每条隔夜事实落到对象并修打法表(`sentinel.catalyst_disposal`),不重裁;白天执行官带着打法表在程序底线之内全权定战术(`desk.full_discretion`),竞价后修表,固定时点主动出手(`desk.initiative_points`); 执行官直接成交期(2026-11-12 起 · DEC-332):指令在行情可成交时由机器直接记成交(同一账本 · `exec.desk_auto_fill`),不等用户确认;全部持仓由系统管;现在是记账期(`era.bookkeeping_stage`)。
- **DEC 链**:DEC-283 K1 → DEC-289 P8(白天执行官 = 交易员)→ DEC-332 ①(2026-11-11 · 执行官直接成交期)· 取代 DEC-163 Q1 / DEC-171「全链唯一裁决庭」· DEC-218 ⑧ 两槽棘轮 · DEC-199 / DEC-244 D5 窄口 → DEC-338 ①(2026-11-23 · 夜里只产底图与恐慌腿 · 白天执行官在底线之内全权) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 7 句 · **退役句式** 2 条 · **复审**:2026-11-26

### `prerank.no_stage_prior` · 预裁排序不按段位 / 距点火先验(名次只进读数 · DEC-327)

- **现行说法**:预裁排序键 = 否决档 → 派发档(机械段位 distribute 排后、不占主线龙头留席 · `no_new_buy` · 只管预裁排序与留席;线待分流照排照留席,依据句照印「线待分流…」只作读数)→ 主线页角色 → D2 资格 → 昨停溢价 → 簇名次; 段位(早段 / 分歧 / 高潮 / 吸筹 / 无簇读数)与距点火**只印不排**;名次只进读数(周会检验排序有没有区分力),证据包与看板不印名次(DEC-327 A-1),排序不替任何人先验「只买早的」;庭不裁买单,预裁行只作票卡与证据包的读数。
- **DEC 链**:DEC-300 同批(2026-10-20 · 用户(略))→ DEC-327 A-1(2026-11-05 · 名次不再定庭的必裁面) → DEC-338(2026-11-23 · 二阶键改写) → DEC-342(2026-12-04 · 收尾 A · 线待分流不再排后、照进留席)
- **执行点**:`src/fetch/court_prerank.py::prerank_key` · `src/fetch/court_prerank.py::seat_picks` · `src/fetch/court_prerank.py::assign_ranks` · `src/fetch/court_prerank.py::upsert_rows` · `src/fetch/court_prerank.py::run_court_prerank` · `src/fetch/evidence_pack_render.py::_render_court_prerank`
- **原语**:`prerank_key` · `no_new_buy` · `COURT_RULE_TOP_N`
- **退役说法** 9 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `prior.new_burst_follower` · 新爆线跟风 = 线卡上的标记 + 买入必答里的读法(只印 · 不默认否决)

- **现行说法**:**新爆线跟风只印读数**:所属线当晚 `new_burst=true`(今天涨停数 ≥ 这条线自身 20 日均值 × 6 · 线卡与证据包印)且这只票不是该线龙头 / 前排 ⇒ 写口照收,回执 `advisory_notes` 印一行读数;不默认否决、不要推翻依据(`override_of=['new_burst_follower']` 带不带都不报错)。 读法:新爆线次日家数中位只剩 31%,龙头次日中位 +9.94%(收盘到收盘 · 含次日跳空 · 多数开盘一字买不到 —— 不是「龙头开盘可买」的依据 · 两段同向 · `tomorrow-strength-evidence.md` Q1 ①)—— 冷线一次性冲击,跟风掉队、龙头独活;买跟风要在五行第 ⑤ 行把这条写成反向读数来答。
- **DEC 链**:DEC-331 v2 新增(2026-11-09 用户 19:1x 确认 v2 四件 · 评审 §11.2) → DEC-338 C9(2026-11-23 · 主会话裁定 · 改成只印)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_new_burst_follower` · `src/core/override_protocol.py`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `realize.window_default_prior` · 兑现窗 ≤10 = B 类默认先验(闸门 15)· 买入类必带兑现两问

- **现行说法**:买入类必带 `realize_window_td` + `realize_basis`(四选一:`earnings_window` 业绩窗 · `chain_leadlag` 链传导 · `capital_accumulation` 主力建仓完成〔筹码脚印 · 不含净流入〕· `theme_ignition` 题材点火),缺任一拒收; 兑现窗 ≤ `BET_WINDOW_MAX_TD` 是打法定义的 B 类默认先验(闸门 15 · 默认否决 · 可按推翻协议 `override_of=['bet_window']` + 依据推翻); >10 且无推翻依据的论点是研究层资产 ⇒ 进方向图并武装点火触发器(advisory 观察腿);到期必办终态。
- **DEC 链**:DEC-203 → DEC-212 §1.3(basis 证据)→ DEC-214 C-1 / C-4 → DEC-289 P5 / P6(「无例外」改默认先验 · 可推翻)→ DEC-298(入场新鲜度改必答读数 · 兑现窗 ≤10 不变)
- **执行点**:`src/analytics/realization.py` · `src/mcp_servers/trade_plan_tools.py::build_exit_structure_on_fill` · `src/mcp_servers/record_decision.py::_gate_15_horizon_envelope`
- **原语**:`BET_WINDOW_MAX_TD`
- **退役说法** 3 句 · **退役句式** 1 条 · **复审**:2026-11-12

### `redflag.hard_no_bet` · 硬旗只留走不掉类 · 缺数据是必答不是终点 · ETF 等标「不适用」

- **现行说法**:硬旗(命中 ⇒ 不可买入 · 执行官的买入指令与任何买入类裁决同一道 · 推翻协议碰不到)只留**走不掉类**:`st_delist` 退市 / ST 类 · `investigation` 立案 · `audit_opinion` 审计意见为「无法表示意见 / 否定意见」; 质押 `pledge` · 商誉 `goodwill` · 审计意见的其余非标类型降为票卡必答读数(买入五行第 ⑤ 行或理由里答一句 · 不拦)。 每面旗四态:`hit` 命中 · `clear` 干净 · `missing` 缺数据 · `not_applicable` 不适用(ETF 没有审计意见与商誉这类 —— 不算缺)。 退市 / ST 那一面按**当前简称**现判(`stocks.name` · `board_rules.is_risk_warning_name` · 红旗批与买入当刻的再核同一把尺 · 只对读「今天」生效,回看过去的日子照那天批里那一行);开盘前 09:05 多刷一拍简称(作业 `refresh_stock_names_preopen` · 摘帽 / 戴帽在复牌当天才改名 —— 数据商 09:05 还没换成新简称的那一天,上午照旧名判);商誉行里资不抵债(`basis=insolvent` · 净资产 ≤0)归退市 / ST 那一面硬拦。**读库失败不当干净**:硬事实表的立案行读失败 ⇒ 立案那一面记 `missing`(必答);当前简称读失败 ⇒ 批里说干净的也记 `missing`(戴帽当天批里正是干净的)。 **缺数据 = 必答,不是终点**:硬旗 `missing` 时买入指令带 `basis_readings.flag_answers=[{flag_id, answer: 'clear' | 'hit', source: '出处 · 日期'}]`(当场查实 · 公告号 / 披露日 / 工具名写进 `source`),答 `clear` 且带出处 ⇒ 过(留痕 · 次日机器能核的核);答 `hit` 照拦;没答 ⇒ 拒并点名缺哪面旗。 advisory 旗上桌必答;informational 只进判读;预裁排序不读旗扣分。
- **DEC 链**:DEC-202 → v6 拍板 #3(闸门 18 不得下注)→ DEC-218 D2(档案门退役 · 闸门 18 = 机械红旗)→ DEC-289 P6(买入硬闸三道之一) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/desk_quick_review.py::review_one` · `src/fetch/court_prerank.py::build_readings` · `src/fetch/evidence_pack_render.py::build_shortlist` · `src/fetch/volume_surge_watch.py::_enrich` · `src/mcp_servers/record_decision.py::_gate_redflag_bet_gate` · `src/db/desk_act.py::flag_answers_shape` · `src/mcp_servers/record_decision.py::_flag_answers_of` · `src/core/board_rules.py::is_risk_warning_name` · `src/db/redflag_gate.py::_st_row_by_name` · `src/db/redflag_gate.py::_current_names` · `src/db/redflag_gate.py::_investigation_rows` · `src/fetch/intel_jobs.py::job_refresh_stock_names_preopen`
- **原语**:`redflag_verdict`
- **退役说法** 2 句 · **退役句式** 4 条 · **复审**:2026-11-26

### `sizing.first_tranche_one_lot` · 股数按板别最小申报单位取整 · 一手装不下对以损定仓上限判

- **现行说法**:**股数按板别的最小申报单位取整**(主板 / 创业板 100 股整数倍 · 科创板 ≥200 股、之上 1 股递增 · 北交所 ≥100 股、之上 1 股递增); **装不下对上限判**:一个最小单位的金额 > 以损定仓上限 ⇒ 写口拒并印「装不下:最小单位 X 股 = 权益 Y%」;上限装得下一手、执行官写的几成不足一手 ⇒ 按一手(最大亏损仍在风险预算内)。 依据(11-09 拍板时的读数 · 当时风险预算 N、权益约 N 万 · 那时还按首笔一半算):止损 15% 时主板一手 >284 元 / 科创 >142 元装不下(近两周庭裁 338 只里 13 只);现行风险预算以 `position_sizing.RISK_BUDGET_PCT` 为准(上调后同一止损下装不下的价位线随之抬高,取整与「不足一手按一手」判法不变);快核原先一律按 100 股取整,给科创板算出过不合法的 100 股(#1155)。
- **DEC 链**:DEC-331 ④(2026-11-09 用户 15:0x(略)· 作战台稿 §F2)· #1155 → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/core/quick_check.py::first_tranche_lot`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `sizing.holdings_count_dynamic` · 持仓只数上限随资金与个股容量动态算(最少 4 · 最多 10)

- **现行说法**:持仓只数上限 = ceil(当拍生效档上限 ÷ 全部持仓的**实际**平均仓位),夹在 `MAX_HOLDINGS_MIN`(4)与 `MAX_HOLDINGS_MAX`(10)之间 · A 类底线 · 全部按比例算(不出现绝对金额);平均仓位按市值算、不含正在核的这一单、在途未成交不算、三本账的仓都算;空仓 ⇒ 取本单的单只上限(权益 25% 与该票 20 日日均成交额 2% 取小);某只持仓市值读不到 ⇒ 那只按成本算并印「按成本算」;权益读不到 ⇒ 按本单的单只上限算并印「权益缺」。快核回执印「只数上限 N(档位 X% ÷ 平均仓位 Y%)」。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/fetch/ops_digest_desk.py::cash_concentration_lines` · `src/analytics/position_sizing.py::max_holdings_actual`
- **退役说法** 8 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `sizing.no_discount` · 建议侧永不打折 · 独立仓位与今日可装下并排

- **现行说法**:目标权重 = 对最优的无偏估计:不因「用户可能不照做」也不因「今天没位置」打折;建议侧(值不值得买、该买多大)与组合侧(今天能不能装下)并排,第二个答案由执行官当场回答:用以损定仓上限的几成,写一句为什么(五行第 ④ 行 `risk.size_note` 必填 · 不是打折 · 写口把它留进 `size_deviation_reason`);没有下偏闸(说明靠 `risk.size_note` 与读数 · 不拦);现金只印缺口(`cash.not_a_floor`)。
- **DEC 链**:DEC-181 → DEC-206 → DEC-283 K5 → DEC-296 → 2026-10-19 挑战不谈现金 → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/db/desk_act.py::validate_buy_five_lines` · `src/mcp_servers/record_decision.py::_desk_entry_size_note`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `sizing.no_leverage` · 账户全现金 · 无杠杆

- **现行说法**:账户全现金、无杠杆:总敞口 ≤100% 权益(现金线)且 ≤ 当日环境档上限;单票占比 ≤1.0(杠杆已整条移除 · DEC-214 C-3b)。
- **DEC 链**:DEC-214 C-3b · DEC-283
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `sizing.portfolio_heat` · 组合热度:全部持仓打到灾难止损合计亏权益的百分之几(只印不拦)

- **现行说法**:组合热度 = 全部持仓各自「现价到灾难止损的距离 × 市值」合计 ÷ 权益,印在账户卡上,让「满不满」有一个按风险计的数;不设闸。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/object_cards.py::portfolio_heat` · `src/fetch/object_cards.py::account_now` · `src/fetch/object_cards.py::account_night`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `sizing.risk_budget_only` · 单笔股数上限 = 四个数取最小 · 用几成由执行官按最优估计定

- **现行说法**:单笔股数上限 = 下面四个数里**最小**的:① 风险预算(权益的 `RISK_BUDGET_PCT`)÷ 灾难止损宽度(`stop.two_kinds` · = max(2 × ATR20, 执行官写的结构止损宽度 + 半个 ATR20)· 单一取口 `volatility.disaster_width_pct` · 落腿与快核同一个数)② 单只上限(`sizing.single_cap`)扣掉这只票已有持仓与在途买入 ③ 这本账的预算余量(顺势账 = 环境档余量;逆向账 · 事件账没有这一项)④ 按板别最小申报单位取整(`sizing.first_tranche_one_lot`);快核回执把四个数与「哪个在起作用」都印出来。 用上限的几成由执行官按**对最优的无偏估计**定(`risk.size_note` 一句为什么 · 不因「今天没位置」「怕错」打折 · `sizing.no_discount`);把握三档(`desk.conviction_tiers`)只是说法,不强制从小仓起。 加仓 = 补到上限以内 · 只加盈利仓(亏损仓不加 · 快核 `no_add_on_loss`)· 正面持仓事件出现时机器叫醒答加不加(`holding.positive_events`)。组合热度(`sizing.portfolio_heat`)只印不拦。
- **DEC 链**:DEC-193 P3 → DEC-198(凯利摘除)→ DEC-214 C-3 → DEC-283 D4-2 / K7 → DEC-289 P9-c → DEC-314 A-3(2026-10-29 用户(略)· 取代 DEC-170 U3 位置折价 D 压仓位)→ DEC-331 ④(2026-11-09 · 首笔不足一手按一手 · 最小单位按板别) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/evidence_pack_render.py::compute_window_bands` · `src/fetch/evidence_pack_render.py::position_discount` · `src/fetch/evidence_pack_render.py::build_shortlist` · `src/analytics/position_sizing.py::share_cap` · `src/analytics/volatility.py::disaster_width_pct` · `src/db/desk_act.py::_sizing_stop_width` · `src/db/desk_quick_review.py::_sizing`
- **原语**:`position_discount` · `_position_discount_factor`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `sizing.single_cap` · 单只上限 = 权益 25% 与该票 20 日日均成交额 2% 取小 · 持仓只数随资金 4 ~ 10

- **现行说法**:永久程序底线(A 类 · 快核守买入侧 · 数全部持仓 · 全部按比例算):**单只上限** = 权益的 25%(`SINGLE_CAP`)与「该票 20 日日均成交额的 2%」(`SINGLE_CAP_ADV_PCT`)两者取小;**持仓只数上限** = ceil(档位上限 ÷ 全部持仓的实际平均仓位),夹在 4 ~ 10 只(`sizing.holdings_count_dynamic`)。本票 20 日日均成交额**读失败** ⇒ 成交额那一半算不出 ⇒ 买入侧按未知态拒(快核 `data_unknown` · 重发一次即重读);历史不足(新股不满最少根数)照旧只用权益那一半。 资金大到个股容量起约束时,单只自动变小;只数上限随实际平均仓位走(平均仓位小 ⇒ 只数多 · 夹在 4 ~ 10)。股数由以损定仓机器算(`sizing.risk_budget_only`)。
- **DEC 链**:DEC-283 K7(2026-10-11)· DEC-198 凯利退役 → DEC-332 ③(2026-11-11 · 数全部持仓) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/analytics/position_sizing.py::compute_position_size` · `src/core/quick_check.py::quick_check` · `src/db/battle_plan.py::holding_stop_ratchet_errs` · `src/fetch/ops_digest_desk.py::cash_concentration_lines` · `src/mcp_servers/trade_plan_tools.py::_court_stop_sizing` · `src/mcp_servers/record_decision.py::_gate_15_horizon_envelope` · `src/analytics/position_sizing.py::single_cap_pct` · `src/db/desk_floors.py::adv20_of`
- **原语**:`SINGLE_CAP`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `track.three_tracks_retired` · 三轨(core / swing / t1)退净

- **现行说法**:core / swing / t1 一切派生退净;`holding_horizon` 冻结为历史列(新仓 NULL),卡面只显 `T=<n>`。
- **DEC 链**:DEC-203 → DEC-214 → DEC-218 D5
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

## 执行

> 白天执行官:授权 · 到价 · 快核底线 · 环境档 · 止损 / 卖出 · 哨兵 · T+1

### `arrival.ai_first` · 到价扳机 · 卖出腿(含止损)到价先交执行官 · 没裁机器照腿代卖 · 买入腿只推信息卡

- **现行说法**:盘中到价扳机(分钟级 · 竞价价也算到价)的**卖出腿先交执行官**:复核点 · 结构止损(按腿上的口径认:收盘在其下 / 跌破后 15 分钟没收回 / 盘中一碰)· 灾难止损 · 证伪 · 庭写死的卖出档 · 14:48 尾盘腿 · 浮盈保护 · 隔夜低开离场腿一律进 `desk_arrival_pending`,执行官在 `AI_TIMEOUT_S` 窗内裁(卖 / 看 N 分钟 / 暂不卖〔带读数〕)⇒ 指令 ⇒ 行情可成交即由机器记成交; 窗内没裁 ⇒ **机器照腿办**:止损类照腿上写的比例代卖(缺省全清);复核点兜底卖持仓的三分之一(`holding.realize_checkpoint`);对手价 · 同一成交判据与记账 · 跌停封死挂着 · 当日 15:00 失效 · 同一次到价只卖一次(腿上没写卖多少 / 庭写的条件没过 / 执行官已有卖出指令在途 / 往日到价行 ⇒ 不代卖),P0 卡标题直接说结果。 **当天买入的仓当天没有可执行的腿**(`desk.stop_one_effective`)⇒ 不出到价卡、不交裁、不代卖,只出读数「已破结构位」。清仓后的票不再有腿、不再到价(`holding.protection_rolls_daily`)。 **同一仓同一天只执行一条卖出**(`sell.one_per_position_day`):先到的那条卖出到价已成交且今日可卖清零 ⇒ 后到的卖出腿落一行「已由 #x 处理」、不再交裁、不再代卖; 买卖方向只经台账一个判法(`trigger_ledger.judge_leg_side`);执行官不在场时卖出腿到价由机器照腿办(当真实仓管理)。 买入腿(研究方向的观察腿)到价不交裁、不代买:推「不是指令」信息卡;到价且当天买点形态成立 ⇒ 进事件账的候选并叫醒执行官(`book.event`),买不买按五行当场判。
- **DEC 链**:DEC-225 → DEC-283 D5-2 / R9 → DEC-295 → DEC-304 ① → DEC-332 ②(2026-11-11 用户(略)· 保护腿直推撤)→ DEC-334 A-1(2026-11-12 用户当场拍板 · 卖出腿没裁机器照腿代卖) → DEC-338(2026-11-23 · 买入腿那一半退场 · 研究观察腿开火改叫醒执行官) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/core/arrival_router.py::route_card` · `src/core/arrival_router.py::push_timeouts` · `src/core/arrival_router.py::leg_route` · `src/core/arrival_router.py::unruled_sell_card` · `src/core/arrival_router.py::_unruled_auto_sell` · `src/core/arrival_router.py::auto_sell_card` · `src/db/desk_act.py::arrival_verdict` · `src/db/desk_act.py::auto_sold_today` · `src/scheduler/trigger_scan_job.py::_push_exec_review_card` · `src/scheduler/trigger_scan_job.py::_push_execution_card` · `src/scheduler/trigger_scan_job.py::_throttled_send` · `src/db/desk_act.py::disaster_arrival_kept` · `src/fetch/auction_trigger.py::run_auction_trigger` · `src/core/arrival_router.py::handled_by_sell_today`
- **退役说法** 14 句 · **退役句式** 1 条 · **复审**:2026-12-04

### `auction.exceed_by_intent` · 09:26 竞价超预期按意图卡判(不默认不追)

- **现行说法**:**竞价超预期不默认「不追」,也不在开盘那一下追**:竞价强 + 意图卡支持(锁仓 / 吸筹形态 · 强手没在走 · 上方抛压小)⇒ 等这只票开盘后的**第一次回踩承接**确认(回落站回分时均价承接 · 入场类别 `absorb`)再按五行下 —— 09:25 竞价后到 09:35 是顺势账最值钱的时点(`desk.initiative_points` 的开盘提名);竞价强但意图卡显示派发 / 上方抛压大 ⇒ 不追。催化带来的高开同理:**高开之后不追公告**(重组类开盘平均高开 2.69%、开盘到收盘 −0.86% · 硬事实表 09-01 ~ 11-23)。 庭写持仓剧本的卖出竞价档不写买入句;高开 ≥5% 的追高读数由五行第 ⑤ 行与 `distance` 承接(`chase.must_answer` · 照记账)。高开档不另设价格回落幅度的门(等的是承接确认,不是回落到某个价 · 连板高开回落再进 −2.58% · 胜率 31% · 比开盘买更差)。
- **DEC 链**:DEC-303 B2(2026-10-23)→ DEC-331 C1(2026-11-09 · 只补说明 · 高开档不改)→ DEC-334 C-5(2026-11-12 用户当场拍板 · 线和票都确认续强才买 ⇒ 高开不在开盘那一下追 · 等承接确认) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 7 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `auction.line_confirm_table` · 竞价三个数是每条线的事实(进线 × 时刻表的竞价行 · 不出确认结论 · 不当门)

- **现行说法**:09:25:40 每一个对象(簇 · 原因词线 · 板块)的竞价强度进「对象 × 时刻」表的竞价行(`tick_kind='auction'`):竞价涨停家数 · 竞价涨幅 ≥5% 的家数 · 成员竞价涨幅中位(成员不足 3 只 ⇒ `null` + `not_collected`);同一拍出板块竞价榜与外盘商品映射一行。 它不出「确认 / 未确认」结论、不当买入的门;它是两件事的输入:① **顺势账今天开不开**(昨停竞价溢价 · 竞价涨停与跌停家数 · 指数高开低开 · 路径预案命中哪一支 ⇒ 执行官 09:26 修打法表时定 开 / 半开 / 关 · 弱日三条只是读数、开关由他写进打法表并引读数 · `book.trend_mainline` ③)② **09:35 开盘提名**(`desk.initiative_points`)。 读法依据(长史代理口径 2024-01 ~ 2026-11 · 群体基率只作背景):昨天前三的线竞价 ≥2 只成员涨停 ⇒ 收盘仍前三 71%,竞价弱 30%;竞价强的线里高开 ≥5% 的票开盘买历史更差。
- **DEC 链**:DEC-331 N3 瘦身(2026-11-09 用户 16:5x(略)→ 19:1x「瘦身版(推荐)」) → DEC-334 C-4(2026-11-12 用户当场拍板 · 全部档位本线确认了才能买 · 撤首笔减半) → DEC-338(2026-11-23 · 确认表与计划线名单退场 · 三个数对每一条线都算) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘第 0 层)
- **执行点**:`src/fetch/desk_jobs.py::_build_auction_lines` · `src/fetch/line_facts.py::compute_line_rows_ex` · `src/fetch/desk_jobs.py::_auction_events` · `src/db/cited_readings.py::check_one`
- **退役说法** 8 句 · **退役句式** 0 条 · **复审**:2026-12-04

### 🪦 `bench.buy_ready` · 🪦 梯队 / 可转正票照买单写(DEC-338 退役 · 没有梯队)

- **现行说法**:🪦 DEC-338 退役:庭不出梯队与可转正组,没有「照买单写」的对象;段位必答留在执行官每笔买入的五行第 ② 行(`desk.buy_five_lines` · `phase.must_answer_not_gate`)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-327 补记(2026-11-06 · 用户(略)· 补齐 DEC-327 §2「梯队剧本与买单照旧」的原意) → 🪦 DEC-338(2026-11-23)
- **执行点**:`src/db/desk_act.py::prefill_from_parent`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `bench.conversion_money_hypothesis` · 🪦 梯队转正 = 线强度确认后核资金假设(DEC-338 退役 · 没有梯队)

- **现行说法**:🪦 DEC-338 退役:没有梯队转正与三条叫醒路径(`bench_ready:met`);「核资金意图」住在 `desk.money_intent_decides`(留)。执行点留成空壳 / 占位,原语 `OFF_MAIN_QUOTA` 与它们一起在最后一轮清扫删。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-303 B3(2026-10-23 · 改 2026-10-20 转正规则的作用方式)→ DEC-317(2026-10-29 · 第三条走强路径) → 🪦 DEC-338(2026-11-23)
- **执行点**:`src/db/battle_plan.py::record_battle_plan_impl`
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `bench.conversion_own_readings` · 🪦 梯队转正条件只用本票读数与本线强度(DEC-338 退役 · 键退、原则进五行)

- **现行说法**:🪦 DEC-338 退役:没有梯队转正条件;原则「龙头是走出来的 —— 只用本票与本线的读数,不绑别的某一只票的价格」并进买入五行(`desk.buy_five_lines`)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-301 A2(2026-10-22 · 「龙头是走出来的」并入) → 🪦 DEC-338(2026-11-23 · 原则并进 `desk.buy_five_lines`)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `bench.conversion_strong_path` · 🪦 达标观察票的转正条件必须带走强路径(DEC-338 退役 · 读法并进战法簇)

- **现行说法**:🪦 DEC-338 退役:没有梯队与夜里写进剧本的预授权;回封 · 封板质量 · 弱转强的读法并进战法簇(`shortterm-playbook-comprehensive` · 设计稿 §20.4),入场类别见 `desk.entry_classes`。 原语(`strong_path_errs` · `judge_strong` · `strong_conversion_today` · `strong_authorization_now`)与空壳 / 占位执行点最后一轮清扫删;转正账读口(`conversion_ledger`)随记分换尺停用。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-317(2026-10-29 · 用户(略)「可以,算预授权(推荐)」)→ DEC-331 C2(2026-11-09 · 叫醒去重:失效后重新成立可再叫) → 🪦 DEC-338(2026-11-23)
- **执行点**:`src/db/desk_act.py::desk_buy_checks` · `src/fetch/minute_watch.py::rearm_step`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `book.contra` · 逆向账:只做跌出来的 · 主力是恐慌日的指数反弹 · 个股抄底要答「砸的是情绪还是逻辑」

- **现行说法**:逆向账只做跌出来的(趋势还在时的回踩归顺势账):主力 = 恐慌日的指数反弹(宽基 ETF · 尾盘先买一半、次日补 · `etf.beta_rebound`);个股与板块侧的买法同样可用 —— 恐慌日逆势抗跌的主线核心(尾盘)· 前主线核心超跌后止跌且有新催化 · 跷跷板另一头(行业 ETF 或板块核心)。 叫醒事件(逆向账开着时必答 · `desk.pass_must_record` ⑤):恐慌格盘中成立 · 逆向候选止跌(形态圈里的逆向候选 · 分钟形态「逆向止跌」只给真跌过的候选、先过候选不合格 / 今天装不下两桶 · `face.form_circle`)· 跷跷板强弱差的大翻转(换了符号且一拍挪进近期对拍最上 5% · 滚动键 `seesaw.flip_change_pp`);成员表的「回落守住」(原「不创新低」· 那一格 `form_no_new_low` · `tactic_events.member_form_hits` · 每一段起点出一次)只是读数、进定时一页,不是逆向信号。依据(`drawdown` · 恐慌格)引的读数要是当下那一拍(`book.three_books`)。 每次用个股与板块侧的买法,必答一句「砸的是情绪还是逻辑」并引读数(有没有新催化 · 是不是簇里最抗跌的);卡上同时印这类形态的历史基率当背景(个股当日跌 5% ~ 10% 而收在振幅上半:次日收盘 −0.74% · 5 日 −0.45% —— 剔掉一字日之后的订正值;大跌次日全市场各组一起反弹、抗跌与超跌没有差别;行业一天的强弱没有延续也没有明显反转 · 主稿 §4D R2 / R4 / R5),用不用、用几成由执行官按当下读数判。 止损与离场:灾难止损照挂;结构止损锚止跌那天的低点(再创新低 = 错了 · 认法由执行官写 `stop_basis`);次日预期表「不及」⇒ 10:00 必答走或留(不设默认走 · `holding.basket_weak`)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘 · 回落守住只作读数 · 逆向止跌进形态圈 · 错基率订正)
- **执行点**:`src/core/book_basis.py::check_panic_grid` · `src/core/book_basis.py::check_drawdown` · `src/fetch/tactic_events.py::member_form_hits`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `book.event` · 事件账:催化用来提早提名 · 高开之后不追 · 管没有簇只有单票催化的买入

- **现行说法**:事件账管「没有簇、只有单票催化」的买入:硬催化首日(订单 · 重组 · 业绩超预期 · 政策点名 · 产业级媒体稿 · 首日 = 公开时刻晚于上一交易日 15:00 · `book_basis.hard_fact_first_day` · 没有公开时刻按事件日 ≥ 今天认 · 交易日历读不到 ⇒ 判不出、不认)· 控线腾空间(五条指纹 · 三选一判断 · 两个买点 · 出场读法 → 战法簇 `reference/playbook-21-line-control.md` · 要有机器的控线证据单 `reg_line_evidence` 不早于上一交易日的那一版 ∧ 依据里 ≥2 个**不同键**的当下读数逐条相符 · `book_basis.check_line_control` · 同一条写两遍不算两条)· 控线开盘名单按腾出的空间认(窗口日历第一天的上限价 − 前一收盘版的上限价)÷ 前一收盘 ≥ `RELEASE_WAKE_MIN_PP`(`reg_line.released_pp` · ST 的涨跌停三日线按 20%〔07-07 起 · `reg_line.ST_DEV3_MAIN_PCT`〕)· 研究观察腿到价且当天买点形态成立(到价那一刻成员表不旧于 `RESEARCH_FORM_FRESH_MIN` 分钟的最近一拍、买点形态格任一成立 ⇒ 机器单独发必答 `research_ignition` · 事件账候选;形态没成立 / 那一拍太旧 ⇒ 写原因、可不答)· 用户点名。 它不是(略):催化是顺势账的候选来源,用来**提早提名**;买法同顺势账(开盘后的第一次回踩承接),**高开之后不追**(重组类开盘平均高开 2.69%、开盘到收盘 −0.86%;业绩预增公告后首日买,次日 −1.77% · 5 日 −4.60%)。记分照第一把尺(每笔从买到卖并排篮子与中证1000 · `score.four_scorecards` ①)。 监管是风险读数:交易所异动公告(09-01 ~ 11-23 共 995 次)当日开盘到收盘 −1.15%、到次日收盘 −1.40% ⇒ 票卡的监管距离(第几份异动 · 离停牌核查线还差多少)买前必读。 硬事实当依据要是推力:模型裁过(庭 / 哨兵 / 执行官最近一次 · `judge.fact_polarity`)只认裁成正面的,裁定读不到 ⇒ 判不出、不认;没裁过只认机器初判正面的硬催化四类;交易所异动 · 监管函 · 问询 · 立案 · 风险提示这类默认按顺势账过闸(核不过 · 不拒单)· 第 ① 行认 `event:<id>` 同一条推力规矩,但**不受首日限制**(事件第二天还在推的票仍可认它为推手 · 只是不再进事件账、按顺势账过闸 · `desk.who_is_pushing`)。依据引的读数要是当下那一拍(`book.three_books` · 太旧 `cited_stale`)。 盘中:催化流命中硬催化(高档有码 · 去掉「涨停 · 大单 · 突破」这类盘面描述词)∧ 那只票此刻买得到(没封死 · 没停牌)⇒ 机器发 `WAKE catalyst_hit`(事件账开着 ⇒ 必答 · 关着 ⇒ 必读 · 打法表读不到按开着算)· 买不买得到判不出 ⇒ 照发按必读。 止损与离场:结构止损锚事件日低点(`event_day_low` · 认法由执行官写 `stop_basis`);所引催化被推翻(硬事实失效 / 模型裁负面)或收盘破事件日最低 ⇒ 次日 09:35 机器叫醒必答走或留(`holding.basket_weak` · 不设默认走)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/fetch/reg_line.py::evaluate_stock` · `src/fetch/reg_line.py::wake_candidates` · `src/fetch/stock_card_cells.py::reg_cells` · `src/fetch/stock_card_cells.py::catalyst_cells` · `src/db/catalyst_disposals.py::check_catalyst_ref` · `src/core/book_basis.py::check_hard_fact` · `src/scheduler/trigger_scan_job.py::is_hard_catalyst` · `src/scheduler/trigger_scan_job.py::catalyst_buyable` · `src/scheduler/trigger_scan_job.py::_emit_catalyst_hits` · `src/core/book_basis.py::hard_fact_first_day` · `src/core/book_basis.py::check_line_control` · `src/scheduler/trigger_scan_job.py::research_forms` · `src/scheduler/trigger_scan_job.py::research_ignition_row` · `src/fetch/reg_line.py::released_pp`
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `book.three_books` · 三本账:顺势 · 逆向 · 事件(凭什么买不同 · 管它的闸不同 · 各记各的账)

- **现行说法**:每笔买入先答属于哪本账(`basis_readings.book`):**顺势账** `trend` 赚主线的钱(已确认的题材簇与强板块 · `book.trend_mainline`),受环境档(顺势账的预算表)· 开盘锁 · 盘中亏钱闸管;**逆向账** `contra` 只做跌出来的,买入必须引当下的大跌 / 恐慌读数;**事件账** `event` 做个股自己的硬逻辑,买入必须引一条催化或硬事实记录。机器核这条引用是不是事实 —— 引不出来的买入归顺势账、受环境档管(回执写明 · 指令账记 `book_effective`)。依据里引的读数要是**当下**那一拍(上限 = 读数字典里这个键的保鲜分钟 `cited_readings.current_age_limit` · 量表里真取到的那一拍离此刻的交易分钟 · 午休不计 · 太旧 ⇒ 这条依据核不过 `cited_stale` · 按顺势账过闸);事件账的硬事实只认首日、控线要机器证据单与 ≥2 个不同键的读数(`book.event`);恐慌格依据只给三只宽基(`etf.beta_rebound`)。逆向账 `drawdown` 依据另核**量级**:所引读数须落在这个键自己近 120 个交易日分布最差的 10% 以内(`book_basis.DRAWDOWN_QUANTILE` · `DRAWDOWN_WINDOW_TD` · 算不出分布用键级默认值并留痕 `basis='default'`)· 不达 ⇒ 按顺势账过闸,留痕写明没达到的是量级;恐慌格那两种依据不受这条影响。 逆向账与事件账**不设预算上限**、不受环境档与亏钱闸限制、不设强制小仓、不设连亏自动收紧;三本账都守程序底线:单只上限 · 持仓只数 · 日与周停手线 · T+1 · 走不掉类硬旗。单笔仓位在机器股数上限之内由执行官按最优估计定。 每本账各记自己的账(笔数 · 盈亏 · 次日表现 · 每笔从买到卖并排篮子与中证1000 · `score.four_scorecards` ①),每天印在日报里,只作读数。持续亏损时由用户与模型主动分析原因,方法要改由用户拍板。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘第 0 层)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/db/desk_act.py::_book_part` · `src/core/book_basis.py::check_book` · `src/core/book_basis.py::validate_book_shape`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `book.trend_mainline` · 顺势账赚主线的钱:主线走强、票还买得到时买线里最强最有弹性的票 · 拿到它或它的线转弱为止 · 第一把尺 = 每笔收益并排篮子与中证1000

- **现行说法**:**目标一句话:赚主线的钱** —— 主线(题材簇 / 强板块)走强、票还买得到的时候,买进这条线里最强、最有弹性的票,拿到它或它的线(买入那一拍冻结的篮子)转弱为止;封板只是「强」的一种读数,用来挑票,不是目标(排板 · 秒级回封 · 按涨停价买进次日卖给追涨的人 —— 那一天的钱我们够不着)。**第一把尺** = 每笔从买到卖按实际成交价赚了多少,并排它买入那一拍冻结的篮子同期与中证1000(三种分组:三本账 · 买入那一刻的主线度档 · 入场类别 · `score.four_scorecards` ①);当天封没封 · 买时较昨收已涨多少 · 第 3 日收盘都只是每笔的读数。依据(只作背景 · 粗量 · 未扣费):首板次日开盘买进去、拿 1 日,各年各组均值都 ≤0(−0.73% ~ −0.06%);强线里的首板拿 10 日,2024 / 2025 均值 +1.67% / +2.61%、中位为负、90 分位 +20% 上下(钱在少数一直走的票里),下跌市里不成立(强线组 −3.48%)。 ① **线内买谁**(战法簇 `pick-within-line`):先挑打法表允许、按宽度排在前面的题材线或跨日走强的板块;题材线里先买近 1 ~ 3 日封过板的龙头与前排,在回踩类买点处买(① 分歧低吸 · ② 首板后回踩 · ③ 弱转强 · ⑥ 开盘后第一次回踩承接 · ⑯ 突破后回踩);**没封过板的前排只走趋势回踩 ⑩**(自己有多日趋势、回踩均线缩量),不在扩散日追同线没封的次强票(两年回放 n=N · 5 日超额 −0.12% · 读法卡并排写着);板块的前排与有趋势的中军走趋势回踩 ⑩;行业 ETF 是载体之一(⑭ · `etf.wide_line_leg` · 不当作「分散持有这条线」);中军在题材线里排最后、不默认买;跟风不买;同一对象最多 2 只(`line.same_line_max`)。 ② **提早提名**:09:35 开盘提名(`desk.initiative_points`)的候选 = 两张榜前几名里近 1 ~ 3 日封过板、还买得到的龙头与前排 ∪ 隔夜催化落到对象的票 ∪ 昨天最强对象的核心池 ∪ 竞价榜前列;有主线时买点 = 开盘后的第一次回踩承接。 ③ **开不开由执行官读了竞价当场定**:弱日三条(开盘锁 · 昨停竞价溢价为负 · 竞价跌停)只是读数,要不要把顺势改成「只管持仓」由他写进打法表并引读数,机器不替他开关;突破在弱日是最差的买点、尾盘买强势票没有平均优势 —— 冲高回落结构的日子买点放回踩。 ④ **拿与走对着篮子**(不看格子 · 不挂日历):出现确认的仓才谈升档与加仓(`holding.positive_events` · 加在回踩守住再起处);持仓转弱按篮子读数必答走或留(`holding.basket_weak` · 不设默认走)。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘第 0 层 A-1 / A-2 · 用户 12:1x(略)· 取代 book.trend_seal_before)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-04

### 🪦 `book.trend_seal_before` · 🪦 顺势账的旧目标「封板之前买到当天会封板的票」(DEC-342 退役 · 由 book.trend_mainline 取代)

- **现行说法**:🪦 DEC-342 退役:顺势账的目标改成赚主线的钱、第一把尺改成每笔从买到卖并排篮子与中证1000 —— 现行说法见 `book.trend_mainline`(本键取代); 确认的定义见 `holding.positive_events`,持仓转弱见 `holding.basket_weak`,线内买谁见 `book.trend_mainline` ①。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B) → 🪦 DEC-342 第 0 层(用户 2026-12-03 12:1x(略)· 顺势账改赚主线的钱 · 第一把尺改每笔收益)
- **执行点**:—(未登记代码执行点)
- **退役说法** 10 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `cash.not_a_floor` · 现金只印缺口不拦

- **现行说法**:现金不足 / 取不到:快核只回提示 `cash` + `facts.cash_gap`,指令照发(不拦);机器记成交时以可用现金为上限,不记负现金 (股数 = min(指令股数, 现金买得起的最大合法申报量) · 一手都买不起 ⇒ 不成交「现金不足 · 缺口 X」· `exec.desk_auto_fill`); 执行官在同一条指令里答先卖哪只或另发换仓卖单;总仓已受环境档仓位总上限约束(全部持仓 + 在途买入 · `env.gear_system_new_only`)。
- **DEC 链**:DEC-296(2026-10-19)→ DEC-332(2026-11-11 · 执行官直接成交期)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/db/desk_fill.py::judge_fill`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-12

### 🪦 `desk.abandon_two_kinds` · 🪦 放弃分两类(DEC-338 退役 · 买入没有「放弃」这个动作,只有此刻不买 + 理由)

- **现行说法**:🪦 DEC-338 退役:买入没有「放弃」这个动作,只有「此刻不买 + 理由」(放过账 `desk.pass_must_record`),下一刻可以重新判断;放弃四类(当场放弃 · 只放弃今天 · 保守放弃 · 放弃后回来的条件)随夜里买单剧本失去对象。 卖出侧的「暂不卖」不是它(`desk.two_stage_window`)。线家数类读数照旧两拍口径(`desk.line_count_two_snaps`)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-286 ③④ → DEC-303 B5 → DEC-320 C → DEC-331 C1(2026-11-09 · 线家数两拍 · miss 只认死线) → 🪦 DEC-338(2026-11-23 · 设计稿 §14.7 第 5 条)
- **执行点**:`src/mcp_servers/trade_plan_tools.py::review_trade_plan_impl`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `desk.bench_swap_is_suspension` · 🪦 梯队换车 = 暂停(DEC-338 退役 · 没有梯队)

- **现行说法**:🪦 DEC-338 退役:没有梯队,也就没有换车、暂停与复位;换仓买腿照旧(`desk.rotation_exempt`);用户的(略)走三步法(`desk.user_insist` · `withdraw_directive`)。 执行点里的两个函数留成空壳(最后一轮清扫删)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-289 P8 → DEC-320 B → 🪦 DEC-338(2026-11-23)
- **执行点**:`src/db/desk_act.py::withdraw_directive` · `src/db/desk_act.py::directive_response`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `desk.buy_five_lines` · 买入必答五行(本线读数 · 本票角色与确认形态 · 入场类别 · 错了在哪认与谁来推 · 最强反向读数)

- **现行说法**:盘中买入(新开与加仓 · 非做T)= `record_decision(reason_class='desk_entry', basis_kind='discretion', basis_readings=五行)`,不挂父决策、不引剧本条款,必带申报价 `price` 与结构止损 `stop_loss_trigger`(带口径 `stop_basis` · `desk.stop_one_effective`),五件套都在五行里(`content.five_piece_gate`):置信度必答(顶层 `confidence` 或五行里 `confidence` 给一处);`reasons` / `citations` / `falsification` 没写由写口从五行回填(证伪 = 结构止损那一句),写了照收照核。 先答**哪本账** `book` ∈ `trend` 顺势 · `contra` 逆向 · `event` 事件(逆向带 `book_basis` 引当下的大跌 / 恐慌读数,事件带 `book_basis` 引一条催化或硬事实记录 —— 机器核引用是事实,核不过 ⇒ 回执写明并按顺势账过闸 · `book.three_books`),再写五行: ① `line` —— **谁在推**:`line_key` ∈ `cluster:<簇码>` 题材簇 · `reason:<词>` 原因词线 · `board:<板块>` 板块 · `event:<硬事实记录 id>` / `event:research_leg:<研究观察腿 id>` 单票事件(`desk.who_is_pushing`)+ 这个对象此刻的读数;所认对象处在待分流(或状态读不到)⇒ 多答一句分流往哪边走的读数 —— 第 ① 行 `readings` 要 ≥2 个**不同的键**(同一条写两遍只算一条 · 不够 ⇒ 快核 `leader_break` 拒这一张); ② `stock` —— 这只票在对象里的角色 `role`(龙头 · 前排 · 中军 · 跟风 · unknown · 弹性是读数 `elastic_tags`、补涨是入场类别 ⑪ · `desk.who_is_pushing`)+ 段位 `cycle_phase`(哲学层第 7 条必答一格)+ 此刻的确认形态与本票读数 + 一句「这只票的类型和今天的打法表配不配」(`stock.fit` · ≥6 字 · 必答读数不是闸); ③ `entry_class` —— 入场类别(闭集 `desk.entry_classes`); ④ `risk` —— 谁来推 `driver` · 多久兑现 `window_td` · 止损锚 `stop_anchor={kind, atr_multiple}`(`desk.stop_anchor_strong_cost` · 窄于 `STOP_ANCHOR_NARROW_ATR`(1.5 倍日波幅)加 `stop_note` · `risk.stop_anchor.atr_multiple` 机器按 (申报价 − 结构止损) ÷ ATR20 核 · 差 >0.1 拒并回真值)· 把握档 `conviction` ∈ `probe` / `confirm` / `full`(说法 · `desk.conviction_tiers`)· `size_note` 用机器股数上限的几成 + 一句为什么;**上午(09:30 ~ 11:30)买入多答** `hold_today`:今天卖不了,靠什么扛到收盘; ⑤ `counter` —— 最强的一条反向读数(必须是读数 · 套话拒)。 另必填 `distance` 四个数(距今日均价 · 距昨收 · 距点火位 + `ignition_td` · 数不出写 null 并在 `gaps` 写缺位)与次日预期表三支 `next_day_plan`(`holding.next_day_three_branches`);硬旗缺数据时带 `flag_answers`(`redflag.hard_no_bet`);首封另答 `first_seal`;缺位写 `gaps`。每条读数 = `{key, v, as_of, stance}`,机器核事实不核强弱。 「对象和票都续强才买」是原则:第 ① 行写推它的东西此刻在不在走,第 ② 行写这只票此刻接不接得住。顺势账另守两条:线内买谁按序、不默认买中军(`book.trend_mainline` ①)· 买入时较昨收已涨多少、当天最后封没封只是每笔的读数,每日对账的第一把尺是每笔从买到卖按实际成交价赚了多少并排篮子与中证1000(`score.four_scorecards`)。 缺一行 / 闭集外 / 第 ⑤ 行没有读数 ⇒ 拒并点名;读数再弱也不拒。用户坚持的买入(`basis_kind='user_insist'`)不要求五行(`desk.user_insist`)。
- **DEC 链**:DEC-338 ③(2026-11-23 · 设计稿 §14.6 C2 · W0-SPEC §1.7) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 C)
- **执行点**:`src/db/desk_act.py::validate_buy_five_lines` · `src/db/desk_act.py::desk_buy_checks` · `src/mcp_servers/record_decision.py::_gate_21_intraday_reason_class` · `src/mcp_servers/record_decision.py::_five_piece_from_five_lines`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.capability_boundary` · 能力边界:做得了的买法与做不了的买法(机器只为做得了的叫醒)

- **现行说法**:对象读数 5 分钟一拍、事件读数落库即发、模型作答一两分钟(A 类 · 物理边界)。⇒ **做得了的买法** = 回踩低吸 · 承接(开盘后第一次回踩)· 趋势回踩 · 弱转强 · 突破后的回踩确认 · 回封窗 · 尾盘确认 · 竞价与开盘的预期差 · 恐慌尾盘 · 事件首日;**做不了的** = 排板 · 首封 · 只靠秒级的回封(成员表给了「回封窗」那一格的算买得到 · 该拍成员表离此刻超 `RESEAL_TICK_FRESH_MIN` 分钟 ⇒ 判不了 ⇒ 不放行涨停价排队;封死不买、不挂排队单照旧)。「买得到」= 可买性 ∈ open / reseal_window(`scorecards.BUYABLE_STATES` 同一份 · 不在涨停价封死 · 不跌停 · 不停牌)∧ 卖一有量(读不到不拦 · 写明)∧ 所认对象此刻不是派发确认(有效的模型裁定优先 · `tactic_events.buyable_of`);买得到的买点落在必答范围(形态圈里、打法表当拍没关的那几本账点名对象的龙头与前排 ∧ 成员表 `entry_fit` 含这一类 · 范围由 `tactic_events.pool_scope` 牵出再收窄 · `desk.pass_must_record` ②)⇒ 必答(事件行 `wake.buyable=true`);范围外 ⇒ 进定时一页。 做不了的不发必答,只进对象的读数与定时一页(11-26 的 18 条龙头回封必答全是「封死不排队」)。事件名不在任何一张名单里 ⇒ 按必读处理、事件流打 `EVENT_UNLISTED` 告警(不许静默降级成可不答)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/fetch/line_pulse.py::answer_of` · `src/fetch/line_pulse.py::is_listed` · `scripts/desk/desk_events.py::digest_only` · `scripts/desk/desk_events.py::unlisted_line` · `src/fetch/tactic_events.py::wake_block` · `src/fetch/tactic_events.py::wake_scope` · `src/fetch/tactic_events.py::pool_scope` · `src/fetch/tactic_events.py::buyable_of` · `src/fetch/line_pulse.py::object_scope` · `src/fetch/line_pulse.py::playbook_named` · `src/fetch/tactic_events.py::judge_candidates` · `src/fetch/tactic_events.py::unqualified_of` · `src/fetch/tactic_events.py::no_room_of` · `src/fetch/tactic_events.py::floors_of` · `src/fetch/minute_forms.py::run_minute_forms` · `src/fetch/minute_forms.py::judge_absorb_first` · `src/fetch/minute_forms.py::judge_trend_pullback` · `src/fetch/minute_forms.py::judge_contra_stop_fall` · `src/fetch/minute_forms.py::reseal_window_now` · `src/fetch/form_circle.py::circle_now` · `src/db/desk_act.py::desk_buy_checks`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.cited_readings_checked` · 机器核所引读数是事实(取那一拍的真值比容差 · 不评价强弱 · 缺位写 gaps)

- **现行说法**:执行官买入五行里每条所引读数 `{key, v, as_of, stance}`,写口按读数字典(`config/reading_dictionary.yaml`)找出处,取那个键在 `as_of` 那一拍(取不到取之前最近一拍)的真值比:差在字典容差内 ⇒ 收;超出 ⇒ 拒,回真值与截点(拒单留痕 `reasons[].key='cited_mismatch'` + `facts.cited`);**不评价够不够强**。调用方要的是**当下**读数时(哪本账的依据 `book_basis` · 盘中改写状态与归属的依据)另核新鲜:表里真取到的那一拍离此刻超过读数字典里这个键的保鲜分钟(`current_age_limit` · 交易分钟 · 午休不计 · 量的是真取到的那一拍,不是他写的截点)⇒ `cited_stale`(依据那一路 ⇒ 核不过按顺势账过闸 · 改写那一路 ⇒ 拒);五行本身引的读数自带截点,不核新鲜(只拦未来的一拍)。 能引的键 = 字典里登记了机器出处的键:线表 `line_tick_5min` · 成员表 `line_member_tick` · 簇与核心池 · 板块强度表 · 市场卡(含跷跷板对与市场级读数)· 持有期读数;`book_basis` 与 `line_key='event:…'` 引的硬事实 / 催化 / 提示记录按记录 id 核「存在 · 属于这只票或这个对象 · 截至此刻已公开、未过期」。 字典里没有的键 ⇒ 拒(要引新读数先登字典);那一拍这一格缺位 ⇒ 不拒,要求 `v: null` 且 `gaps` 写「缺 X · 改读 Y」;引了值而真值是缺位 ⇒ 拒;`distance` 四个数同样核(三个距离按成员表 · `ignition_td` 按日 K 数交易日)。 核对结果记进指令账 `price_trace.cited`,供读数用没用账与尺子记分卡(`score.four_scorecards`)。容差缺省:家数类 0 · 百分比类 ±0.5 个百分点 · 价格类 ±0.5% · 时刻类 ±5 分钟,字典可逐键覆盖。
- **DEC 链**:DEC-338 ③(2026-11-23 · 设计稿 §14.6 C3 · W0-SPEC §4) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/cited_readings.py::check_basis` · `src/db/cited_readings.py::check_one` · `src/db/cited_readings.py::check_ignition_td` · `src/mcp_servers/record_decision.py::_desk_quick_check` · `src/db/cited_readings.py::current_age_limit`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `desk.conviction_tiers` · 把握三档只是说法:试错约三分之一 · 确认约三分之二 · 主升满(不强制从小仓起)

- **现行说法**:试错(论点成立而未确认)约机器上限的三分之一 · 确认(买入那一拍冻结的篮子正常或再吸筹 ∧ 篮子强于中证1000 ∧ 票领先篮子 ∧ 有浮盈 · 封板与次日超预期是确认的一种 · `holding.positive_events`)约三分之二 · 主升(篮子没转弱、它是龙头或前排)满 —— 这是执行官说仓位时用的词与加仓的台阶(`risk.conviction`),**不是约束**:第一笔用几成由他按对最优的无偏估计定,不强制从小仓起、不设连亏自动收紧。确认出现时机器叫醒他答升不升档(加在回踩守住再起处 · `holding.positive_events`)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘 · 「确认」改定义)
- **执行点**:`src/db/desk_act.py::validate_buy_five_lines`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.directive_basis` · 指令依据类四选一(hard_clause 只在卖出侧 / discretion 买入五行 · 卖出四样读数 / reading_shift / user_insist)

- **现行说法**:指令依据类 `basis_kind` 四选一:`hard_clause`(只给卖出侧 · 引持仓剧本那一条硬条款 · `desk.hard_clauses`)/ `discretion`(买入 = 五行 `desk.buy_five_lines`;卖出 = 四样读数 + `intent` 一句 ≥20 字带数字)/ `reading_shift`(剧本外持仓卖减 · ≥ `READING_SHIFT_MIN` 条带时点读数 · 只许卖减)/ `user_insist`(用户坚持 · 分歧已先说过建议 · `basis_readings` 带 `user_words` 他的原话与 `desk_view` 执行官的不同意见 · 不要求五行 · 程序底线照拦 · `desk.user_insist`)。 指令依据大类 `reason_class`:盘中买入(新开与加仓 · 非做T)只收 `desk_entry`(`basis_kind` ∈ discretion / user_insist · 不挂父决策 · 不引剧本条款 · 必带申报价 `price` 与止损 `stop_loss_trigger`); `playbook_clause` 挂夜里那一条(持仓剧本的卖出 · 做T 两腿 · 缺的五件套从父继承);`reading_shift` 给剧本外的持仓卖减(被拒时提示末尾给全最小写法 `READING_SHIFT_MIN_WRITE` · 模型校验先拒时也一并核出写口那一道)。
- **DEC 链**:DEC-287 D-1 → DEC-289 P4-B / P8(READING_SHIFT_MIN 3 → 1)→ DEC-303 B1 / B6 → DEC-338(2026-11-23 · 盘中买入只收 desk_entry) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::validate_directive_basis` · `src/mcp_servers/record_decision.py::_gate_21_intraday_reason_class` · `src/mcp_servers/record_decision.py::build_record_decision_server`
- **原语**:`READING_SHIFT_MIN`
- **退役说法** 9 句 · **退役句式** 1 条 · **复审**:2026-12-04

### `desk.directive_price_range` · 指令给区间 · 区间内成交算照做 · 股数按上沿定 · 止损 / 证伪仍是一条线

- **现行说法**:**指令给区间**:买入指令写「可下区间 a ~ b + 一次 / 分两笔」(方向键 `range_direction` ∈ `buy_once` 一次 · `buy_split2` 分两笔 · `sell_rebound` 反抽卖 · `sell_spike` 冲高卖)(a、b 由执行官按盘口定 · 宽度不设固定值);卖出指令写「卖区 a ~ b + 方向(反抽卖 / 冲高卖)」;止损 / 证伪价仍是一条线、不给区间:到线先交执行官裁(默认卖 · `desk.sell_by_intent`)。 **以损定仓按上沿 b 到止损的宽度算股数**,涨跌停可成交按 b 核;机器按区间记成交(买:现价 ≤ 上沿 b · 卖:现价 ≥ 下沿 a · 成交价 = 那一刻的现价 · `exec.desk_auto_fill`);历史 `user_report` 成交在区间内算照做、区间外按离最近一端算偏离(段 C 同口径)。 依据:N XXXXXX N 卖、指令「≥N」被记偏离 N;单一价在快票上必然一个太宽一个太窄,盘口是执行官看得见的东西。
- **DEC 链**:DEC-331 作战台 ⑤(2026-11-09 用户 15:0x(略)· 作战台稿 §G · #1154) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/db/desk_act.py::normalize_price_range` · `src/db/desk_act.py::directive_card` · `src/db/desk_act.py::range_follow_deviation` · `src/db/desk_fill.py::directive_limit` · `src/fetch/three_section_ledger.py::collect_sections`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `desk.directive_range` · 🪦 指令给区间(改名 → `desk.directive_price_range`)

- **现行说法**:🪦 改名:指令给区间的现行说法住 `desk.directive_price_range`。
- **DEC 链**:DEC-331 G(2026-11-09)→ 同夜改名 `desk.directive_price_range`(与 P1 代码里的规则名对齐 · 说法不变)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-09

### `desk.entry_classes` · 入场类别闭集二十一类(哪本账由 book 写明 · 类别不绑死账 · 回封与首封留在闭集但做不了)

- **现行说法**:买入五行第 ③ 行 `entry_class` 只收闭集(二十一类 · 唯一一份在 `opportunity_ledger.ENTRY_CLASSES` · 与库里的 CHECK 同 · 中文名唯一一份 `opportunity_ledger.ENTRY_CLASS_ZH`): 顺势账常用 —— `leader_dip` 龙头分歧低吸(含首次分歧的回踩)· `first_board_pullback` 首板后回踩 · `weak_to_strong` 弱转强 · `absorb` 承接(含开盘后第一次回踩承接)· `breakout_midway` 半路 · `breakout_pullback` 突破后回踩确认 · `tail_confirm` 尾盘确认 · `launch_second` 启动日第二身位 · `leader_second_wave` 龙头二波 · `catch_up` 补涨 · `core_trend` 趋势回踩(⑩ · 不限中军:自己有多日趋势、站上上行 MA20、回踩均线缩量;没封过板的前排与板块前排只走这一类)· `line_basket_etf` 行业 ETF; 逆向账常用 —— `panic_index_etf` 恐慌日宽基 ETF · `panic_resilient_core` 恐慌日逆势抗跌的主线核心 · `oversold_reversal` 前主线核心超跌后止跌且有新催化 · `seesaw_other_side` 跷跷板另一头 · `ice_repair_first` 冰点修复首笔; 事件账常用 —— `event_first_day` 事件首日 · `line_control` 控线腾空间; `reseal` 回封与 `first_seal` 首封留在闭集(能下),但属于系统做不了的买法(`desk.capability_boundary`),机器不为它们发必答。 哪本账由 `book` 写明,类别不绑死账。每类怎么读(逻辑在哪 · 看什么确认 · 错了在哪认 · 这类形态的历史基率)住战法簇 `shortterm-playbook-comprehensive`,数只作参照、不当闸;**尾盘确认不是默认买法**(`desk.tail_must_answer`)。
- **DEC 链**:DEC-338 ③(2026-11-23 · 设计稿 §20.4 / §20.5 · W0-SPEC §1.7 / §4) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:`src/db/desk_act.py::validate_buy_five_lines` · `src/db/desk_act.py::entry_classes`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-12-04

### 🪦 `desk.execute_night_buy` · 🪦 执行官到价执行庭的买入(DEC-338 退役 · 没有夜里的买单)

- **现行说法**:🪦 DEC-338 退役:没有夜里的买单要执行 —— 买入由执行官在底线之内当场定(`desk.full_discretion`),每笔写五行(`desk.buy_five_lines`);被叫醒而此刻不买记放过账(`desk.pass_must_record`); 恐慌腿照夜里那一条下(`playbook_clause` · `plan.night_buy_only_panic_leg`);买入腿到价只推信息卡、不交执行官裁(`arrival.ai_first`)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-301 A2(2026-10-22 用户(略)· 停用 DEC-289 P4-B / P8「保守放弃」)· DEC-303 B5(2026-10-23 用户(略)· 放弃只认证伪 / 事件 / 派发 / 红旗 · 价位往上离开不算) · DEC-314 A-8(2026-10-29 用户(略)· 盘中读数只找价 / 尾盘必答可凭反证不买 / 底线在拦写底线)→ DEC-330 B5(2026-11-06 用户(略))→ DEC-331 C1(2026-11-09 用户(略))→ DEC-334 C-4 / C-5(2026-11-12 用户当场拍板 · 本线确认 ∧ 本票续强才下 · 清单不是到点必买) → 🪦 DEC-338(2026-11-23)
- **执行点**:`src/db/desk_act.py::arrival_verdict`
- **退役说法** 16 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `desk.first_seal_three_kinds` · 首封交执行官裁量 · 必答哪一种(情绪 · 游资一日游 · 硬催化)· 封死不排队

- **现行说法**:首封(价到涨停、板上还有卖单时买进 · `entry_class='first_seal'`)不设禁令、由执行官看情况定:五行另答 `first_seal.kind` 三选一 —— `emotion` 情绪 · `one_day_hot_money` 游资一日游 · `hard_catalyst` 硬催化; 选硬催化必带 `first_seal.hard_fact_id` = 硬事实表 `hard_facts` 里这只票未过期的一行(重组 · 收购 · 重大合同 · 业绩预告 · 控股权转让的正面行),查不到 ⇒ 拒;情绪与一日游两种在五行里写清为什么仍值得(换手 · 时点 · 线在哪一步),仓位按试错仓。 快核 `limit_sealed`:涨停 ∧ 板上没有卖单(`ask1_hand`)= 封死 ⇒ 不挂涨停价(成员表回封窗那一格成立〔`minute_forms.reseal_window_now` · 不是只靠秒级的回封〕⇒ `queue_limit` 照旧可挂);首封单若板封死时仍未成交 ⇒ 当日失效(不排队 · `expired_unfilled`)。
- **DEC 链**:DEC-338 ③(2026-11-23 · 设计稿 §20.5 · 用户 11-22)
- **执行点**:`src/db/desk_act.py::_first_seal_check` · `src/core/quick_check.py::quick_check` · `src/db/desk_fill.py::fill_row`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `desk.full_discretion` · 盘中执行官是交易员:带着打法表找机会 · 程序底线之内全权

- **现行说法**:盘中执行官是交易员:程序底线之内全权 —— 开哪本账 · 买哪只 · 何时 · 何价 · 哪种买法(`desk.entry_classes`)· 买多少(机器股数上限之内按最优估计定 · `sizing.risk_budget_only`)· 何时卖,都按当天盘面定;夜里的产物是底图不是指令(`plan.base_map`):打法表与候选池告诉他今天往哪找,不规定他只能买谁,对不上盘面就改表(带读数 · 留痕)。 **他是带着打法表主动找机会的人,不是逐条答题的人**:固定的主动出手时点必答「三本账此刻各自最值得买的一只」(`desk.initiative_points`);想等的条件登记给机器盯(`desk.registered_conditions`);放过一个买得到的买点要写哪条读数变了就买(`desk.pass_must_record`)。 每笔买入写五行(`desk.buy_five_lines`)、机器核他引的读数是事实(`desk.cited_readings_checked`),读数再弱也不因此拒单。程序怎么拦见 `gates.buy_hard_three`(硬拦两类 · 默认拦可改判 · 必答读数);归属与状态他有最终改写权(`desk.home_line_override`)。 指令过快核后行情可成交即由机器记成交(`exec.desk_auto_fill`);用户在作战台提意见走三步法(`desk.user_insist`),他的盘中提示记一笔账(`hint.user_as_input`);卖出侧到价先交他裁、没裁机器照腿办(`arrival.ai_first`)。
- **DEC 链**:DEC-289 P8(执行官 = 交易员)→ DEC-338 ②(2026-11-23 · 设计稿 §14.6 C1) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/core/quick_check.py::quick_check`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `desk.hard_clauses` · 剧本硬条款只在卖出侧 = 持仓剧本的止损 / 证伪 + 庭写死价量的卖出档与卖出竞价档(没有时间止损)

- **现行说法**:剧本硬条款只在卖出侧:持仓剧本的止损 / 证伪(机器核)+ 庭在持仓剧本里写死价位与股数的卖出档 `sell_plan[i]` 与卖出竞价档 `auction.*`(如「竞价 <7.28 ⇒ 开盘后看本线 15~30 分钟:线续弱卖 30,800 · 线回升等首次反抽卖 · DEC-330 B4-②」): 原样预挂 / 执行标 `hard_clause` 是执行庭的条款,不是错标;偏离剧本档(多卖 / 少卖 / 换价)才走 `discretion` 写四样读数。庭段 C 对这类核「价位 / 股数与剧本是否一致」。 买入没有硬条款(盘中买入一律 `desk_entry` 五行 · `desk.directive_basis`);剧本里没有时间止损(`holding.no_calendar` · DEC-314 A-5)。
- **DEC 链**:DEC-287 D-1 / L-3(2026-10-14)· DEC-302 ①(2026-10-23 用户(略))→ DEC-314 A-5(2026-10-29 用户(略)· 硬条款去掉时间止损一类)→ DEC-328 ②(2026-11-06 用户(略)· 卖出竞价档补进来) → DEC-338(2026-11-23 · 买入剧本退场 ⇒ 放弃线没有对象)
- **执行点**:`src/db/desk_act.py` · `src/db/desk_act.py::validate_directive_basis`
- **原语**:`_HARD_REF_RE`
- **退役说法** 7 句 · **退役句式** 2 条 · **复审**:2026-11-23

### `desk.home_line_override` · 归属与状态的最终改写权在模型 · 改写三规矩 · 机器不悄悄改回

- **现行说法**:一票归哪个对象只经一个函数 `home_line.homes_asof(conn, codes, as_of)`(模型裁定 > 机器初归 · 带截点);快核 · 同线上限 · 放过账 · 盯盘面 · 面板都读它 ⇒ 改写当下对每个读方生效。 **改写权**:研判场夜里、执行官盘中都可改归属(`record_line_ruling` 的 `rulings[i].code` + 去向)、状态(`rulings[i].state` ∈ `normal` · `pending_split` · `distribution` · `reaccumulate` · 对象 = 原因词线 / 簇 / 板块)与龙头和角色(`role` 项); **三规矩**:① 改写(归属 · 状态 · 龙头与角色)一律带 `evidence` ≥2 条**本对象**当下读数(`{key, v, as_of}` · 机器核是不是事实 · 只引市场级读数拒)+ 一句 `falsifier` —— 依据按键加对象去重、要 ≥2 个不同的键;盘中引的读数要当下那一拍(读数字典保鲜分钟 · 夜里研判场引收盘那一拍不核);改到的簇 / 板块要真存在(簇 = 此刻有效 · 板块 = 票在它成分里且当天有它的对象行);改成无归属线、或从待分流 / 派发确认的线改出去,依据里至少一条是原线的读数;② 一次裁定有效到当晚复盘(或模型自己再改 / 写明的新硬事实出现:封板归零 · 龙头跌停 · 这只票或这条线的新公告)—— 有效期内机器当天的归属计算不覆盖;重判触发只标待重判并发 `WAKE state_rejudge` 叫醒重判,除此之外**机器不改回**(已裁定归属的票当天不被机器换线 · 夜里的裁定次日继续有效直到被改);③ 次日给「机器初判」与「模型改写」各记一次对错(只作读数 · `score.four_scorecards`)。 买入第 ① 行所认原因词线 ≠ 此刻归属 ⇒ 写口拒并指路先改归属再下同一张单(板块对象按「它所属、且此刻在板块强度榜上」认 · 不是改归属能改的 · `desk.who_is_pushing`);卡上两个都印:机器初判 X · 模型裁定 Y(谁 · 何时 · 依据)。
- **DEC 链**:DEC-338 ③(2026-11-23 · 设计稿 §14.6 C7 · W0-SPEC §1.2) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/home_line.py::homes_asof` · `src/db/desk_act.py::_attribution_check` · `src/db/desk_floors.py::home_line_of` · `src/db/desk_floors.py::line_state_live` · `src/db/desk_floors.py::same_line_codes` · `src/db/line_ruling.py::record_line_ruling` · `src/fetch/night_settlement.py::home_consistency` · `src/db/line_ruling.py::record_rulings` · `src/db/desk_floors.py::object_state_strict` · `src/db/line_ruling.py::group_target_check` · `src/fetch/home_line.py::_live_group_targets`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `desk.initiative_points` · 主动出手时点:每点必答三本账各自此刻最值得买的一只(09:35 = 开盘提名)

- **现行说法**:固定的主动出手时点(`INITIATIVE_POINTS` · 起步 09:35 · 10:00 · 10:30 · 13:05 · 14:00 · 14:30 · B 类)机器发 `WAKE initiative_point`,必答 `desk_act(op='initiative_answer', point, picks=[…])` 三句:① 三本账各自此刻最值得买的一只(可以答「没有」并写缺哪条读数)② 买不买、用哪一档(`act='buy'` ⇒ 紧接着发五行买入)③ 想等的那一只答 `act='wait'` 并写条件(`condition` · 机器自动登记由它盯 · `desk.registered_conditions`)。提名的票次日记分(机会账 · `score.opportunity_ledger`)。 **09:35 那一次 = 开盘提名**(顺势账最值钱的时点):候选 = 两张榜前几名里近 1 ~ 3 日封过板、还买得到的龙头与前排(板块看趋势前排)∪ 隔夜催化落到对象的票(哨兵 `pool` / `watch` / `map`)∪ 昨天最强对象的核心池 ∪ 竞价榜与板块竞价榜前列;有主线时买点 = 开盘后的第一次回踩承接(`book.trend_mainline` ②)。10:00 与 13:05 同时复核打法表(可以不改,但要答「还成立」并引读数);14:30 并进尾盘窗(`desk.tail_must_answer`)。 名单从两张榜各取前几名(`rank.two_boards`),被硬闸拦的不占名额。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:`src/db/desk_act.py::initiative_answer` · `src/db/desk_initiative.py::answer` · `src/db/desk_initiative.py::unanswered` · `src/fetch/initiative_wake.py::emit_due` · `src/fetch/initiative_wake.py::build` · `src/fetch/line_pulse.py::answered_at` · `scripts/desk/desk_events.py::tick_waits_for_page`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-04

### 🪦 `desk.late_confirm` · 🪦 时点确认门放弃后走庭写的晚确认路(DEC-338 退役 · 本线确认门与晚确认整套退场)

- **现行说法**:🪦 DEC-338 退役:本线开盘确认门、晚确认、`line_open:met` / `list_ready:met` / `line_wait_tail:due` 叫醒随夜里买单剧本退场;「本线续强才买」的原则在五行第 ① 行(`desk.buy_five_lines`); 线成形 / 扩散由线事件叫醒(`readings.line_confirm_expand`),尾盘窗对当天最强的几条线逐条答(`desk.tail_must_answer`)。执行点里的空壳与占位最后一轮清扫删。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-320 A → DEC-328 ③(2026-11-06 用户(略)· 到价时门还判不了 ⇒ 等到时点再判)→ DEC-331 C1(2026-11-09 · 只留给弱档 B5 门 · 09:26 确认表可当场放行) → DEC-334 C-3(2026-11-12 · 本线开盘确认门不分档位) → 🪦 DEC-338(2026-11-23 · 原则留、闸退 · 设计稿 §14.7 第 3 条)
- **执行点**:`src/db/desk_act.py::confirm_gate_due` · `src/db/desk_act.py::confirm_gate_clause` · `src/fetch/line_pulse.py::check_tail_unanswered` · `src/db/desk_act.py::desk_buy_checks`
- **退役说法** 7 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `desk.line_authorization` · 🪦 执行官 = 交易员 · 线级授权内全面裁量(DEC-338 退役 · 换成底线之内全权 `desk.full_discretion`)

- **现行说法**:🪦 DEC-338 退役:没有夜里的线级授权、主攻线额度、线内梯队与授权等级;执行官在程序底线之内全权(`desk.full_discretion`)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-289 P8 / P9(2026-10-16 · 取代 DEC-283 R7「清单外只提议」与 DEC-287 D-2 拍板码) → 🪦 DEC-338(2026-11-23 · 设计稿 §14.6 C1)
- **执行点**:—(未登记代码执行点)
- **退役说法** 15 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `desk.line_count_two_snaps` · 线家数两拍口径(两张相隔 ≥270 秒的涨停池快照)· 线状态底线照旧两拍

- **现行说法**:线家数读数按两拍口径:「线 × 时刻」表(`line_tick_5min`)的封板 / 炸板 / 回封 / 线内跌停家数与线状态都取相隔 ≥ `SNAP_PAIR_MIN_GAP_SEC`(N 秒)的两张涨停池快照;开盘第一张快照原因常不全,不单独作判定; 涨停池快照缺或过期 ⇒ 那一格 `null` + `not_collected`(不写 0 · 「0 家」与「数不出」是两个值);成员读得到且快照到了 ⇒ 0 家就是读数 0。对象状态的机器初判(待分流 / 派发确认 · `phase.line_state`)照旧要两拍都成立; 线成形 / 扩散叫醒同样要两拍到线规模门槛(`readings.line_confirm_expand`)。执行官在五行里引线家数,机器按那一拍的线表核(`desk.cited_readings_checked`)。 依据:N N:N XXXXXX 凭 N:N 那张涨停池快照(光伏归属 1 家 · 原因不全)被判死,N:N 起一直 2 家;开盘段首拍家数只有 N:N 的 50% ~ 75%(N ~ N 六天现查)。
- **DEC 链**:DEC-331 C1(2026-11-09 · #1152 并入 · 用户 19:1x(略)) → DEC-338(2026-11-23 · 两拍从条款判定换成线读数的口径) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/line_facts.py::compute_line_rows_ex` · `src/db/desk_floors.py::line_state_live` · `src/db/desk_floors.py::object_state` · `src/fetch/line_pulse.py::_pair_tick` · `src/db/cited_readings.py::check_one`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-26

### 🪦 `desk.line_new_first` · 🪦 新主线首笔 / 授权线内首笔(DEC-338 退役 · 没有授权等级)

- **现行说法**:🪦 DEC-338 退役:没有授权等级 —— 首笔上限(以损定仓 × 首笔比例)、一票一天一张、第二笔由当晚庭给、不在涨停价附近追(快核 `first_tranche` / `chase_limit` 两键)一并退; 盘中买入只收 `reason_class='desk_entry'`(`desk.buy_five_lines`),股数上限 = 以损定仓全额、用几成由执行官写(`sizing.risk_budget_only`);封死不排队、回封事件之后可挂涨停价住在快核 `limit_sealed`(`desk.first_seal_three_kinds`);一手取整留(`sizing.first_tranche_one_lot`)。 原语 `LINE_NEW_FIRST_SHARE` 已无读方,与空壳执行点一起在最后一轮清扫删。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-289 P8 → DEC-300 B-3(六种买法)→ DEC-303 R3(线内首笔)/ R4(回封排队) → 🪦 DEC-338(2026-11-23 · 首笔上限 · 第二笔过夜庭 · 一票一天一张一并退)
- **执行点**:`src/db/desk_act.py::desk_buy_checks` · `src/db/desk_act.py::directive_intent` · `src/db/desk_quick_review.py::_sizing` · `src/core/quick_check.py::quick_check`
- **退役说法** 9 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `desk.money_intent_decides` · 数据提醒看谁 · 筹码结构与资金意图决定买谁(买入依据 = 资金假设逐条核 + 意图读数)

- **现行说法**:**数据提醒你看谁,筹码结构与资金意图决定买谁**:任何买入的依据 = 资金假设(这只票里谁在推 · 当场写进五行 · 持仓剧本里夜里写好的照核)逐条核 + 盘中意图读数 —— 谁在里面 · 强手成本带与浮盈 · 上方抛压 · 形态(锁 / 吸 / 分歧 / 派发)· 今天的大单与承接是不是同一路资金在加,每条带读数与来源,缺就写缺;裁量卖出必带 `basis_readings.intent` 一句(≥20 字带数字 · 写口核);买入的意图读数里线表 / 成员表没有的(席位身份 · 强手成本带 · 筹码)写进五行第 ② 行的 `confirm_form` / `fit` 文字或另写 `reasons`(带来源标签 · 五行各行的 `readings` 只收读数字典里线表 / 成员表的键)。 涨速 / 量比 / 资金流这类读数只负责排序与叫醒,不单独构成买入理由(全样本批量统计只作背景 · 用户 10-23(略)· 设计件 v2 §4 L1)。**读数缺位不等于否定**(2026-11-12):资金意图读数拿不到(没上龙虎榜 · 筹码模型缺 · 题材没有基本面)⇒ 写明缺什么,用拿得到的盘中读数判(分时承接 · 十档 · 大单方向 · 封单比 · 本线强度);读数缺位本身不作放过的理由,放过要写与买入倾向相反的读数。
- **DEC 链**:DEC-303 B1 / L4(2026-10-23 · 用户(略)) → DEC-334 C-6(2026-11-12 · 读数缺位不作放过理由) → DEC-338(2026-11-23 · 二阶键改写) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:`src/db/desk_act.py::validate_directive_basis`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.pass_must_record` · 被叫醒而此刻不买要记一行(放过账 · 事件号或线键 + 一条带数字的读数)

- **现行说法**:被机器必答事件叫醒而此刻不买 ⇒ `desk_act(op='pass')` 记放过账一行(`desk_pass_ledger`):对象 = 叫醒事件号或规范对象键(`cluster:` / `reason:` / `board:` · 只点到一只票的叫醒〔事件行没有线键、票也没有归属线〕线键记占位 `single_stock_event`〔`desk_act.EVENT_PASS_LINE_KEY`〕—— 不逼他编一条线 · 算不算答了按事件号认),必带 `readings` 至少一条带数字的读数,同一事件一场一次;可带 `book`(哪本账 ∈ trend / contra / event · 不写按事件推 `desk_act.infer_pass_book` · 推不出留空 · 迁移 0353)。 `readings` 的键必须在读数字典里(十档 / 委比这类现取不落库的写进理由)。 **举证对等**:事件行里机器标了 `buyable=true`(`analysis_layer.wake.buyable` · 此刻买得到、没被硬闸拦的买点)的,放过时才必带 `buy_if={metric, op, value}` —— 哪条读数变了就买;不许只写一句「再看看」;放过账里的 `buy_if` 照写,只有同一条里写 `watch=true`(明说盯)才登记成条件由机器盯(`desk.registered_conditions`)。同一拍 · 同一对象 · 同一理由的多条走批量放过(`desk_act(op='pass_batch')` · 每条照单条的核 · 机器预填那一拍读数 · 逐条落库同一 `batch_ref`;批级线键只给读不出自己线键的事件补位 · 事件自己的线与批级不同 ⇒ 整批拒收 · 批量放过的行只答它自己列出的事件)。买入的五行不加码。 **必答只留五种**:① 持仓的事(到价腿 · 复核点只对持仓 · 篮子 / 票转弱〔篮子进待分流只是提醒 · 必读〕· 确认 · 该强不强 · 次日不及 · 持仓所在对象状态变 · 持仓所在对象的状态重判与先裁状态)② 形态圈里、打法表当拍没关的那几本账点名要做的对象的龙头与前排出现买点(承接 · 趋势回踩 · 弱转强 · 突破后回踩与半路 · 回封窗),且 `entry_fit` 含这一类,先过候选不合格 / 今天装不下两桶 ③ 执行官明说「盯」登记的与主动出手时点 `wait` 自动登记的条件成立 ④ 主动出手时点(`desk.initiative_points`)· 恐慌仓次日补另一半 ⑤ 恐慌格 · 事件账开着的硬催化 · 研究观察腿到价且形态成立 · 逆向账开着的逆向候选止跌与跷跷板大翻转;其余(范围外的买点 · 尾盘确认 · 线成形 / 扩散 / 分歧 / 退 · 非持仓对象的重判与先裁状态 · 回落守住 · 不合格的买点)全部进定时一页、照推不静默。 **叫醒的买点先分两桶**:走不掉类硬旗(退市 / ST〔当天简称〕/ 净资产为负 / 立案 / 审计意见无法表示或否定)与封死 = 候选不合格,不推必答、进定时一页写哪面旗;只数上限已满 / 同一对象已 2 只 = 今天装不下,照推必答标「值得买 · 今天装不下」,一句换不换仓答完(放过账 `kind='no_room'` · 这一句只盖同一对象〔同一线键 ∨ 同一只票〕到持仓变化前);硬旗缺数据不算不合格;既不合格又装不下按不合格。② 里「`entry_fit` 含这一类」= 成员表这只票当下能走的入场类别:题材线(原因词线 · 簇)近 3 个已收盘交易日收盘封过涨停的龙头前排 ⇒ 分歧低吸 · 首板后回踩 · 弱转强 · 承接 · 突破后回踩;没封过的前排、板块前排、站上上行 MA20 的中军 ⇒ 趋势回踩;龙头与前排另一律并回封窗;跟风 ⇒ 无;角色判不了 ⇒ 不限。当天否过的票只压同一类买点的再叫(`desk.rearm_dedupe`)。 必答没答,机器记「未解释」—— 只认推出时离本场收工至少 `PASS_EXPLAIN_MIN`(10)分钟的必答;收盘前最后那几分钟才推出的 = 收盘拍 · 交下一场,不记未解释(上午 → 下午场开场 `HANDOVER` 一行;下午 → 当晚复盘只读)· 持仓的事答减 / 留 / 清任一方向的指令都算答了。必答从事件写完那一刻起算(`intraday_analysis.written_at`),换场空档里写完的在下午场开场清单里先答。试算被闸拦而没发指令 ⇒ 记 `kind='blocked'` 带闸的键(`gates.rejections_logged`)。可不答的事件有没有被看见由机会账体现(`score.opportunity_ledger`)。 注意力读数(不是闸):每天必答条数、每条从叫醒到作答的分钟数、必答里「买得到的买点」占比印在收盘一页。
- **DEC 链**:DEC-338 ③(2026-11-23 · 设计稿 §14.6 C4 · W0-SPEC §4 / §5) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::record_pass` · `src/db/desk_act.py::wake_event_for_pass` · `src/fetch/line_pulse.py::check_unexplained` · `src/db/desk_act.py::pass_buy_if_condition` · `src/fetch/line_pulse.py::answered_at` · `src/fetch/attention_budget.py::counts_for_unexplained` · `src/fetch/attention_budget.py::wake_ledger` · `src/fetch/tactic_events.py::buyable_of` · `src/fetch/tactic_events.py::wake_block` · `src/db/desk_act.py::infer_pass_book` · `src/fetch/tactic_events.py::judge_candidates` · `src/fetch/line_pulse.py::no_room_answered_at` · `src/db/desk_act.py::no_room_answer_of` · `src/fetch/tactic_events.py::scope_fit` · `src/fetch/tactic_events.py::split_pool` · `src/fetch/line_pulse.py::entry_classes_of` · `src/fetch/line_pulse.py::entry_fit_classes` · `src/fetch/line_pulse.py::playbook_books` · `src/fetch/line_pulse.py::book_on` · `src/db/desk_act.py::record_pass_batch` · `src/db/desk_act.py::buy_if_watched` · `src/db/desk_act.py::prefill_pass_readings` · `src/db/desk_act.py::pass_prices` · `src/fetch/attention_budget.py::handover_of` · `src/fetch/minute_forms.py::run_minute_forms` · `src/fetch/member_entry_fit.py::judge_entry_fit` · `src/fetch/member_entry_fit.py::fill_member_entry_fit` · `src/fetch/intraday_readings_job.py::build_tick_facts` · `src/fetch/form_circle.py::circle_now`
- **退役说法** 9 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.patrol_cadence` · 巡检节拍 · 关键窗 5 分钟 · 其余 10 分钟 · 机器先算「上一拍以来变了什么」

- **现行说法**:**巡检与定时一页**:关键窗 09:30 ~ 10:30 与 14:30 ~ 15:00 每 5 分钟、其余每 10 分钟一拍巡检(钟点以事件流 `PATROL_HM` 为准),每拍机器先算好「上一拍以来变了什么」(`patrol_delta`:两张榜的名次变化 · 新对象 · 机器初判状态变化 · 宽基 / 行业 ETF 异动 · 持仓位),执行官先读变化、有变化才逐只看。 开盘 30 分钟 · 10:00 · 午后 · 尾盘另出**定时一页**(`PAGE digest` · 必读):强度榜与容量榜(`rank.two_boards`)+ 这一段的强弱事件汇总(成形 · 扩散 · 分歧 · 退 · 回封)+ 跷跷板对强弱差(`seesaw.rolling_pairs`)。事件叫醒照旧是主路(必答四种情形 · `desk.pass_must_record`),巡检与定时一页是兜底与全景。
- **DEC 链**:DEC-331 C4(2026-11-09 · 作战台稿 §C3 / C4 · 15:0x 收盘讨论随四问一并定 · 实现层) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`scripts/desk/desk_events.py` · `src/fetch/patrol_delta.py::patrol_delta` · `src/fetch/digest_page.py::build_page` · `src/fetch/digest_page.py::emit_due` · `scripts/desk/desk_events.py::tick_waits_for_page` · `src/fetch/patrol_delta.py::object_name`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-26

### 🪦 `desk.plan_gate_vetoed_unreleased` · 🪦 夜里买单被否决 = 今天出局 · 还没放行 = 放行后再下(DEC-338 退役 · 没有夜里买单)

- **现行说法**:🪦 DEC-338 退役:没有夜里买单,也就没有否决与未放行拦法、09:00 机械放行档与否决后的机器撤回;隔夜发生的硬事实由票卡的硬事实格(`hard_facts` · `court.hard_fact_and_thesis`)与红旗闸(`redflag.hard_no_bet`)拦; 哨兵只报隔夜事实增量(`sentinel.execution_wrap_only`)。执行点里的六个函数留成空壳、`plan_survival._veto_one` 那一支已空(最后一轮清扫删)。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-335 B(2026-11-12 用户 07:2x(略)· 推荐 = 被否决的拒、没放行的也拒、他明确坚持照办但指令卡与留痕写明 · 台账 #1173)→ DEC-335 B′(评审后主会话定 · 否决之后挂着的也不成交 · 没有清单项的买入按同码夜里买单判)· 设计原句早在哨兵规格「否决作战清单那只的买单 = 那只今天出局」(DEC-283 对齐时写入) → 🪦 DEC-338(2026-11-23 · 否决与未放行拦法 · 09:00 机械放行档 · 否决后机器撤回一并退)
- **执行点**:`src/db/desk_act.py::desk_buy_checks` · `src/db/battle_plan.py::battle_plan_snapshot` · `src/mcp_servers/trade_plan_tools.py::review_trade_plan_impl` · `cowork-projects-source/scheduled-tasks/overnight_sentinel/SKILL.md`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-23

### 🪦 `desk.price_rail` · 🪦 价位是栏杆不是买入条件(DEC-338 退役 · 换成五行必答的三个距离)

- **现行说法**:🪦 DEC-338 退役:没有夜里的买区,也就没有栏杆(买区上沿 + 半个板幅);换成五行必答的三个距离 `distance`(距今日均价 · 距昨收 · 距点火位 · 机器按成员表核 · `desk.buy_five_lines`),机会账按入场类别与距离分组记结果。 原语 `entry_deviation` 留给仍在读它的读方,最后一轮清扫随读方删。恢复条件:机会账(`score.opportunity_ledger`)连续若干周显示这一类判断明显劣于并排的朴素基线、且读数复核指向同一处 ⇒ 只恢复那一小件(另起新键),不恢复整套(设计稿 §21.1)。
- **DEC 链**:DEC-303 R1(2026-10-23 · DEC-295 同一把尺)→ DEC-317(2026-10-29 · 走强路径预授权不受栏杆上限 · 范围订正) → 🪦 DEC-338(2026-11-23 · 买区与栏杆随夜里买单退场)
- **执行点**:`src/db/desk_act.py::desk_buy_checks` · `src/mcp_servers/trade_plan_tools.py::review_trade_plan_impl` · `src/core/arrival_router.py::route_card` · `src/core/arrival_router.py::push_timeouts`
- **退役说法** 16 句 · **退役句式** 1 条 · **复审**:2026-11-23

### `desk.rearm_dedupe` · 叫醒去重 · 离开过再回来且距上次叫醒 ≥15 分钟可再叫(线事件 · 票事件)

- **现行说法**:**叫醒去重**:同一条线 / 同一只票的同一事件离开过(读数齐的一拍不成立)再回来、且距上次叫醒 ≥ `minute_watch.REARM_MIN_GAP_MIN` 分钟 ⇒ 可再叫醒执行官 —— 线事件(线起 · 线成形 · 扩散 · 分歧 · 退)与票事件(龙头首封 · 炸板 · 回封 · 承接 · 弱转强 · 突破启动 · 尾盘确认 · 研究票点火 · 分钟形态买点 · 持仓确认〔篮子四条 · 封板 = 开过板再回封〕)同一个判法(`minute_watch.rearm_step` · 持仓封板确认 `minute_watch.seal_rearm_fires`); 逆向候选止跌(`contra_stop_fall`)同一只票一天只必答一次:之后再成立照推、进定时一页(想等就登记条件盯 · 条件成立再叫 · `minute_forms.contra_wake_fields`); 线状态变化一次叫一次;当天否过的票只压同一类买点的再叫(另一类照叫 · #1414);状态重判同一对象同一次变化只叫一次(并条 · #1405);读数缺位那一拍不算离开(涨停池快照过期那一拍不算;线规模峰值读失败照兜底门槛判,不算缺位);叫醒不是指令,买不买仍按五行当场判。 依据:11-09 下午送到执行官的事件 分歧 118 → 65,而市场涨停池新事件下午只少 12% —— 大半是上午叫过就不再叫(`tactic_events.py:29` · `minute_watch.py:1523`)。
- **DEC 链**:DEC-331 C2′(2026-11-09 · 作战台稿 §C2 · 实现层 · 改了 DEC-317「走强路径自己一天一次」与 DEC-303 S3「当天一次叫醒」) → DEC-338(2026-11-23 · 二阶键改写) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B · 12-04 A-13 逆向止跌同票一天必答一次)
- **执行点**:`src/fetch/tactic_events.py::rearm_dedupe` · `src/fetch/minute_watch.py::rearm_step` · `src/fetch/tactic_events.py::gap_blocked` · `src/fetch/tactic_events.py::veto_blocks` · `src/fetch/tactic_events.py::vetoed_kinds` · `src/fetch/line_pulse.py::merge_rejudge_events` · `src/fetch/minute_forms.py::run_minute_forms` · `src/analytics/holding_readings.py::rearm_fires` · `src/fetch/minute_watch.py::seal_rearm_fires` · `src/fetch/minute_forms.py::contra_wake_fields`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.registered_conditions` · 执行官写下的条件由机器盯:成立即必答并带回他当时那句话

- **现行说法**:执行官写「回落到 X 不破就买」「封板回到 2 家再谈」「10:30 封 3 家且守住 11.25」这类话时,同时登记成一条结构化条件:`desk_act(op='register_condition', target={kind, key}, cond={metric: <读数字典的键>, op, value}, valid_until, on_met, words)`(哪只票或哪个对象 · 哪个读数 · 比较 · 值 · 有效到几点 · 成立后要答什么 · 当时那句话);只许用读数字典里机器核得了的键。 成立 ⇒ 机器发 `WAKE condition_met`(必答 · 带回 `words`);到 `valid_until` 没成立 ⇒ 过期,尾盘窗第 ③ 件逐条答「放到明天 / 不要了」。放过买得到的买点时写的 `buy_if` 只有同一条里写 `watch=true`(明说盯)才登记成条件(来源 pass);主动出手时点里答 `wait` 登记的条件自动成立登记(来源 initiative);条件按分钟报价算得出的成员表列在分钟盯盘里每拍核(`desk_conditions_watch.minute_tick`),同一条两路读到同一份 active 快照只发一次(先改状态再落事件行)。条件语言与夜里线卡条件句、结算机制是同一套。簇 / 板块对象这一天线表里还没有行 ⇒ 拒(读不到它的读数)· 不设条数上限。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::register_condition` · `src/db/desk_conditions.py::register` · `src/fetch/desk_conditions_watch.py::watch_tick` · `src/fetch/desk_conditions_watch.py::minute_tick` · `src/fetch/desk_conditions_watch.py::_fire` · `src/fetch/minute_watch.py::run_minute_watch` · `src/db/desk_act.py::cancel_condition`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.rotation_exempt` · 换仓豁免当日 / 周停手线与档位上限(其余底线照拦)

- **现行说法**:**换仓 = 卖一只庭判要清的仓(持仓剧本 `thesis_holds=false` · 剧本按缺省回退找 · `night.missing_forms` · 全部持仓同一种仓)、钱买确认的强线**:买腿带 `rotation_of` = 配对卖单(今天 · 未作废 · 未撤回 · 申报价 ≤ 现价 × 1.01),本单金额 ≤ 卖单金额(股数 × min(申报价, 现价);申报价已高于现价 ×1.01 而这只票今天已有卖出成交 ⇒ 改按到手金额减已用,同一笔钱只当一次)⇒ 净敞口不增,买腿**不受当日 / 周停手线与档位上限拦**(空仓档不开新仓同样豁免 · 三本账同一口径:逆向账 / 事件账的换仓买腿同样不被周停手线拦);单只 ≤25% · 持仓只数上限(按全部持仓实际平均仓位算 · `sizing.holdings_count_dynamic` · 整仓换出按换完之后数)· 快闸 · 冰点锁 · 红旗 · 派发照拦(所属线待分流是必答读数、不拦 · `phase.line_state`);先下卖单、卖单成交(行情可成交即由机器记 · `exec.desk_auto_fill`)后再下买单;买单卡首句印「组合单」:先卖哪只多少股、这张卖单是不是刚改的价,两张一起看(为配买单改低卖单价是裁量,不是硬条款)。
- **DEC 链**:DEC-303 M1(2026-10-23)→ DEC-332 ① / ③(2026-11-11 · 全系统仓 · 卖单可成交即由机器记成交) → DEC-338(2026-11-23 · 二阶键改写) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/db/desk_act.py::rotation_funding` · `src/db/desk_act.py::rotation_sells_for_trial` · `src/db/battle_plan.py::battle_plan_snapshot` · `src/db/desk_quick_review.py::_trial` · `src/db/desk_act.py::floor_pass_rotation_ok`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.sell_by_intent` · 卖出同原则(卖点按强手是否在走核 · 止损到价默认卖 · 先交执行官裁)

- **现行说法**:**卖出同原则**:持仓剧本的裁量卖点(冲高减多少 · 提前还是等 · 收盘价型条款代判)同样核筹码与资金意图 —— 强手成本带被跌破 · 大单持续净卖 · 派发签名(本票炸板不回 · 放量滞涨 · 所属簇派发确认)⇒ 多减 / 走;强手没动 · 承接住 ⇒ 按卖出读法的默认(次日预期表 · 复核点 · `sell.discipline_defaults`);裁量卖出同样带 `basis_readings.intent` 一句(写口核)。 **止损 / 证伪价到了默认卖,先交执行官裁**(2026-11-12 用户(略)):到价后执行官在第一段窗(`AI_TIMEOUT_S`)内三选一 —— 卖(`hard_clause` · 默认)· 看(≤ `WATCH_MAX_MIN` 分钟)· 暂不卖(必带当时的读数:本线状态 · 本票承接 · 资金假设是否仍成立 —— 写口核 reason 里有数字或时点);向下的保护腿裁「暂不卖」后,`WATCH_MAX_MIN`(现 5)分钟后现价仍 ≤ 触发价就再交一次(连续竞价段 · 可反复 · 每次重新给读数 · 价回到触发价之上这一拍不交、之后再跌破照交);任何一次没裁(超时 / 看窗到期)⇒ 机器照腿代卖(对手价 · 同一成交判据 · 跌停封死挂着 · 当日 15:00 失效 · T+1 不可卖不成交;腿上没写卖多少 / 庭写的条件没过 / 执行官已有卖出指令在途 ⇒ 不代卖 · P0 卡说清)。 止损价本身盘中只收紧、不下移(剧本没有时间止损 · DEC-314 A-5);**例外(DEC-308 ①)**:持仓剧本里比本仓下限更窄、又在入场价之下的证伪 / 止损价只算读数 —— 写口拒它作 `hard_clause`,跌破了要卖就按上面的意图读数裁量卖(`discretion`);本仓的生效止损腿到价照上面先交执行官裁(`desk.stop_one_effective`)。
- **DEC 链**:DEC-303 B6(2026-10-23 · 设计件 v2 L2 · 随四层分工一并拍板)· DEC-308 ①(2026-10-27 · 比本仓 DEC-291 下限更窄的证伪 / 止损价只作读数)→ DEC-314 A-5(2026-10-29 · 栏杆里去掉时间止损)→ DEC-334 A-2 / A-3(2026-11-12 用户当场拍板 · 止损也让他裁 · 暂不卖后再交 · 没裁机器照腿代卖) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/desk_act.py::validate_directive_basis` · `src/db/desk_act.py::narrow_exit_note` · `src/db/desk_act.py::arrival_verdict`
- **退役说法** 6 句 · **退役句式** 1 条 · **复审**:2026-11-26

### `desk.sell_inflight_marked` · 同票卖出指令在途时,卖出腿到价交执行官的待判行附「同票已有卖出指令在途」

- **现行说法**:执行官对一只持仓发出的卖出指令还在途(发出 · 未作废 · 未撤回 · 未成交)时,这只的卖出腿(保护 / 条件清仓)到价交执行官的待判行里附「同票已有卖出指令在途」: 在途指令号、股数与时刻;合计 ≥ 持仓 ⇒「已有卖完指令在途 · 别再卖」;不足 ⇒「两张合计别超持仓」(执行官据此裁卖 / 看 / 暂不卖 · `arrival.ai_first`)。
- **DEC 链**:DEC-328 ④(2026-11-06 用户(略))→ DEC-332 ②(2026-11-11 · 卖出腿到价一律先交执行官)
- **执行点**:`src/core/arrival_router.py::inflight_sell_lines` · `src/core/arrival_router.py::route_card` · `src/core/arrival_router.py::unruled_sell_card`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `desk.stop_anchor_strong_cost` · 止损锚优先真强手成本带下沿 · 没有真来源走结构位(股数随止损宽度自动缩)

- **现行说法**:**结构止损放在「这笔买点错了」的那个位置**,和入场类别配套:回踩买 = 支撑下沿(`support_low`)· 突破买 = 突破位(`breakout_level`)· 弱转强 = 当日低点(`day_low`)· 事件 = 事件日低点(`event_day_low`)· 回踩点火位(首板后回踩 · 龙头二波)= 点火位(`ignition`)· 趋势回踩 = 回踩的那条均线(`ma5` / `ma10` / `ma20`)· 承接 = 分时均价(`vwap`)· 有真强手来源的 = 强手成本带下沿(`strong_cost` · 真强手 = 机构席 / 大宗 / 定增 / 增持 / 回购;筹码均价是模型估算,不算强手,没有真来源不选这个锚)。 买入五行第 ④ 行必答 `risk.stop_anchor = {kind, atr_multiple}`(哪一种结构位 · 离入场几个日波幅 · 机器核倍数),窄于 `STOP_ANCHOR_NARROW_ATR`(1.5 倍日波幅 · 内部报告赢家 MAE 收盘口径 p90 取整)写一句为什么(`risk.stop_note`);另每笔回执印「按内部报告这个宽度在持有 10 日的样本里约先扫掉 X% 的最终赢家(收盘 / 盘中口径)」(必答读数 · 不改写 · 不拦 · 读数 `stop.sweep_winners`)。点火位 / 均线 / 分时均价三种锚机器取价(点火日收盘按前复权折到今天的价 · 截至上一交易日的前复权 N 日收盘均值 · 今天分钟盯盘最近一拍的分时均价),回执印「锚价 · 截点 · 结构止损在锚下多少」;取不到照印「读不到 · 为什么」,止损写在锚上方照收、只印对不上(必答读数 · 不改写 · 不拦)。 止损离得近是「买在高位」的后果,不是独立的毛病:追在比昨收高 6% 的地方买,最近的结构位在脚下 5% 之外 ⇒ 出场要和入场配套定,不是单独把止损放宽;T+1 当天卖不了的风险由股数承担(按灾难止损宽度算),不靠把止损收窄。
- **DEC 链**:DEC-303 R2(2026-10-23 · 设计件 v2 L3)· DEC-308 ①(2026-10-27 · 窄于下限的结构位持有后只作读数)· 数据彻查 C1(2026-10-30 用户(略)· 强手与筹码拆开) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/analytics/structure_price.py::preferred_stop_anchor` · `src/analytics/structure_price.py::night_structure` · `src/analytics/structure_price.py::live_overlay` · `src/db/battle_plan.py::record_battle_plan_impl` · `src/fetch/game_state.py::split_cost_sources` · `src/fetch/game_state.py::compute_stock_rows` · `src/fetch/structure_price_job.py::run_structure_night` · `src/db/desk_act.py::_stop_anchor_check` · `src/db/desk_act.py::stop_sweep_winners` · `src/db/desk_act.py::stop_anchor_price`
- **原语**:`preferred_stop_anchor` · `split_cost_sources`
- **退役说法** 10 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.stop_one_effective` · 止损两条各管各的:结构止损(执行官写)· 灾难止损(机器挂)· 盘中只收紧

- **现行说法**:一仓两条止损,各管各的(`stop.two_kinds`):**结构止损** = 执行官在买入指令里写的 `stop_loss_trigger`(须低于申报价与此刻现价 · 带口径 `stop_basis` ∈ `hold_15m` 跌破后 15 分钟没收回〔缺省〕· `close` 收盘在其下 · 写口不收 `touch`:一碰就走的是灾难止损);**灾难止损** = 机器按成交价 − 灾难止损宽度挂(宽度 = max(2 × ATR20, 结构止损宽度 + 半个 ATR20) · 永远低于结构止损 · `volatility.disaster_width_pct` · 盘中到价即走)。证伪句与腿同口径(结构止损写「收盘 / 15 分钟不收回」,腿也这样挂)。 **当天买入的仓,当天不挂可执行的卖出腿**:腿从次一交易日开盘起生效(`effective_from`);当天价破结构位只出一条必读读数 `holding_structure_broken`(只比成交之后的最低价 · `holding.low_after_fill`),不出到价卡、不消耗腿;闸门 19 的谓词看生效日(`effective_from` ≤ 今天)。 加仓带了更紧的结构止损 ⇒ 改旧腿的价、不并存两条;更宽的不放宽。挂着的买单可成交那一拍价已到结构止损之下 ⇒ 不成交、当日失效(`stop_breached`)。 止损盘中只收紧:盘中对卖出预案只许 `review_trade_plan(tighten)`;要收口走当晚持仓法庭 `court_dispose`。
- **DEC 链**:DEC-289 P9(止损只收紧)→ DEC-338 ④(2026-11-23 · 用户(略)· 主会话裁定 C7) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::_sizing_stop_width` · `src/db/desk_act.py::desk_buy_checks` · `src/core/quick_check.py::quick_check` · `src/db/desk_fill.py::fill_row` · `src/mcp_servers/trade_plan_tools.py::_tighten_live_stop_leg` · `src/mcp_servers/trade_plan_tools.py::build_exit_structure_on_fill` · `src/mcp_servers/trade_plan_tools.py::review_trade_plan_impl` · `src/db/trigger_ledger.py::effective_on` · `src/db/trigger_ledger.py::_arm_one` · `src/scheduler/trigger_scan_job.py::_trigger_matches` · `src/fetch/auction_trigger.py::_ledger_auction_legs` · `src/fetch/close_trigger.py::run_close_trigger` · `src/fetch/minute_watch.py::judge_structure_broken` · `src/fetch/minute_watch.py::run_minute_watch` · `src/db/execution_book.py::restate_stop_clauses` · `src/db/board_lifecycle.py::line_state_reading` · `src/mcp_servers/trade_plan_tools.py::tighten_check` · `src/mcp_servers/trade_plan_tools.py::supersede_loosen_problem` · `src/mcp_servers/trade_plan_tools.py::stop_basis_looseness` · `src/mcp_servers/trade_plan_tools.py::record_trade_plan_impl` · `src/mcp_servers/trade_plan_tools.py::_add_fill_stops` · `src/mcp_servers/record_decision.py::_void_stop_leg_notes` · `src/fetch/minute_watch.py::low_since_fill` · `src/fetch/minute_watch.py::snaps_since`
- **原语**:`STOP_BASIS_LOOSENESS`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.t_trading` · 做T 全交执行官 · 底线 t_buy_first / t_exit_holding

- **现行说法**:做T 全交执行官(哪只 · 正 / 倒 · 何时 · 多少);夜里不写 `can_t`;两腿各一条指令(`t_isolated`);做T 指令不推手机; 底线 = `t_buy_first`(先买腿超单只 25% ⇒ 只许先卖后买 · 现金只印)+ `t_exit_holding`(庭判要清的仓拒做T 买腿)。
- **DEC 链**:DEC-283 D4-4 → DEC-288 → DEC-296(现金只印)→ DEC-303 L5
- **执行点**:`src/core/quick_check.py::quick_check`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `desk.tail_must_answer` · 14:30 尾盘窗只做三件事:持仓去留与次日预期表 · 恐慌日的宽基 · 已提名而全天没给买点的票

- **现行说法**:14:30 尾盘窗(`WAKE tail_window` · 逐条必答 · 也是当天最后一个主动出手时点)只做三件事: ① **每只持仓答留 / 减 / 清,并写次日预期表三支**(`holding.next_day_three_branches` · 不及 ⇒ 次日 10:00 必答走或留); ② **恐慌日的宽基**:14:40 那一拍恐慌格成立则照 `etf.beta_rebound` 答; ③ **当天已提名而全天没给买点的票**(主动出手时点答过 `wait` 而到 14:30 它登记的条件一条都没成立 ∪ 答过 `buy` 却一张买单都没下 · 两样都没下过买入 · 持仓那几只另在 ① · `line_pulse.nominated_without_buypoint`;执行官直接登记的条件与放过账 `buy_if` 登记的条件不进这张清单 · 过期只落账):逐只答「放到明天(写明天看什么)/ 不要了」。 **尾盘确认不是默认买法**:尾盘窗不再要求对最强的若干条线逐条答买不买;尾盘出现打法表里的买点照常按五行买(必答五种照旧 · `desk.pass_must_record`)。 必答不是必买;14:45 起仍有未答的再叫一次,机器把没答的记「未解释」;持仓数 / 档位 / 停手线撞线先读快核试算的 `rotation_trial`(换仓买腿 · `desk.rotation_exempt`)。
- **DEC 链**:DEC-303 B4(2026-10-23) · DEC-314 A-8(2026-10-29 用户(略)· 盘中读数只找价 / 尾盘必答可凭反证不买 / 底线在拦写底线) → DEC-338(2026-11-23 · 对象换成当天最强几条线 + 每只持仓) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/fetch/line_pulse.py::check_tail_unanswered` · `src/db/desk_act.py::record_pass` · `src/fetch/line_pulse.py::build_tail_window` · `src/fetch/line_pulse.py::nominated_without_buypoint` · `src/fetch/line_pulse.py::tail_unanswered` · `scripts/desk/desk_events.py::tail_window_lines`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.two_stage_window` · 到价两段窗只管卖出侧(卖 / 看 / 暂不卖)· 卖出腿没裁机器照腿代卖 · 暂不卖后再交 · 「等」已退役

- **现行说法**:到价两段窗(只管次日起生效的卖出腿):`AI_TIMEOUT_S` 内三选一 —— 卖 / 看 N 分钟 / 暂不卖(带读数)(看 ≤ `WATCH_MAX_MIN`;带 HH:MM 条款可看到该时点 · ≤60);看不消耗腿; 第一段无裁定超时或看窗到期没再裁 ⇒ 机器照腿办(止损类代卖 · 复核点兜底卖三分之一 · `arrival.ai_first`),P0 卡标题说结果; 向下的保护腿裁「暂不卖」后 `WATCH_MAX_MIN` 分钟现价仍 ≤ 触发价 ⇒ 再交一次(只在连续竞价段 · 当天可反复 · 每次重新给读数;价回到触发价之上这一拍不交、之后再跌破当新的到价;复核点与向上的卖出档不再交 · 没持仓了不再看); 买入腿到价不进两段窗。
- **DEC 链**:DEC-283 §1.3 → DEC-287 D-5 → DEC-328 ③(2026-11-06 用户(略)· 确认门等到时点再判)→ DEC-332 ②(2026-11-11 · 全部到价腿先交执行官 · 超时不成交)→ DEC-334 A-1 / A-3(2026-11-12 用户当场拍板 · 卖出腿没裁机器照腿代卖 · 暂不卖后再交) → DEC-338(2026-11-23 · 买入腿那一半退场) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/core/arrival_router.py::defer_card` · `src/core/arrival_router.py::_timeout_header` · `src/core/arrival_router.py::push_timeouts` · `src/core/arrival_router.py::verdict_card` · `src/core/arrival_router.py::deferred_row_text` · `src/core/arrival_router.py::late_answer` · `src/core/arrival_router.py::timeout_status_text` · `src/core/arrival_router.py::rehand_held_protects` · `src/core/arrival_router.py::protect_line` · `src/db/desk_act.py::timed_clause_watch_cap` · `src/db/desk_act.py::watch_deadline` · `src/db/desk_act.py::arrival_verdict` · `src/desk_panel/view.py::arrival_status_text` · `src/mcp_servers/record_decision.py::build_record_decision_server`
- **原语**:`AI_TIMEOUT_S` · `WATCH_MAX_MIN`
- **退役说法** 12 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `desk.who_is_pushing` · 必须说得出谁在推:题材簇 / 板块 / 单票事件三者之一

- **现行说法**:每笔买入的第 ① 行认一个推它的对象:题材簇或原因词线(`cluster:` / `reason:`)· 板块(`board:` · 行业 / 概念强度榜上的强,不要求有涨停)· 单票事件(`event:` · 一条截至此刻已公开、未过期的硬事实或研究观察腿记录 · `book_basis.EVENT_OBJECT_KINDS`)。三者都说不出 ⇒ 不下这一笔(写口拒并点名)。 认簇 / 线 / 板块 ⇒ 引这个对象此刻的读数(机器核)(板块的读数 = `market.board_strength_top` · 按 S0 那一拍核在不在榜);认单票事件 ⇒ `event:<硬事实记录 id>`(或 `event:research_leg:<腿 id>`)· 机器用事件账同一批核对器核存在、时效与是不是推力(硬事实**不要求首日**:事件第二天还在推的票仍说得出谁在推 · 只是不再进事件账、按顺势账过闸 · `book.event`)· 催化与用户提示两种有表、有核对器(`catalyst_disposals` · `user_hints`),只当事件账的依据(`book_basis` 引),第 ① 行的事件键不收它们;并答一句所属板块此刻的强弱。所认原因词线 ≠ 机器此刻的归属 ⇒ 先改归属再下(`desk.home_line_override`);板块要是它所属、且此刻在板块强度榜上 ∨ 跨日强势前列(`board_objects.cross_day_strong`)的那一块(两样都认 · 读不到跨日强势 ⇒ 不扩 · 照旧拒)。第 ② 行票的角色 `role` 闭集 = 龙头 · 前排 · 中军 · 跟风 · unknown(写 `elastic` / `catch_up` 拒并指路:弹性是读数 `elastic_tags` · 补涨是入场类别 ⑪)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_floors.py::object_keys_of` · `src/db/cited_readings.py::check_board_strength` · `src/core/book_basis.py::check_event_object` · `src/db/desk_act.py::validate_buy_five_lines` · `src/db/desk_act.py::_attribution_check` · `src/db/desk_act.py::_cross_day_board_hit` · `src/db/desk_act.py::stock_role_problems`
- **退役说法** 7 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `desk.user_insist` · 用户在作战台的口头指示 · 三步法(执行官先判断 · 一致即执行 · 分歧先说建议 · 用户坚持即照办)

- **现行说法**:用户在作战台说买 / 卖 / 加 / 减 / 撤:① 执行官先独立判断(写一句判断 + 读数);② 与用户一致 ⇒ 直接出指令(照常过快核 · 可成交即成交 · `exec.desk_auto_fill`); ③ 有分歧 ⇒ 先说出自己的建议与理由、等用户一句 —— 用户坚持 ⇒ 照办:指令 `basis_kind='user_insist'`(`basis_readings` 带用户原话与执行官的不同意见一句)· 快核底线照拦 · 记分单列(略)组; 用户坚持不做(不买 / 不卖 / 撤)⇒ 执行官不发或撤回(`withdraw_directive` · `user_words` 写用户原话 · `reason` 写执行官自己的不同意见带读数),同仓同条款当天不再发第二条(H-3 · 规则里「当天被用户否决」即指这一类)。 「看一下 / 能不能买」= 问分析,只答不落单;用户自主单(报了股数价位直接落单)的路径已撤 —— 全部持仓由系统管。
- **DEC 链**:DEC-332 ④(2026-11-11 用户(略))
- **执行点**:`src/db/desk_act.py::user_insist_readings` · `src/db/desk_act.py::validate_directive_basis` · `src/db/desk_act.py::directive_intent` · `src/db/desk_act.py::withdraw_directive` · `src/db/desk_act.py::directive_response` · `src/fetch/desk_selfcheck.py::_group`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `desk.user_response` · 用户意见 · 改挂 · 撤回(指令成交不等用户回应)

- **现行说法**:指令的成交不等用户回应(`exec.desk_auto_fill` · `user_response` 新指令留空 · 历史值保留);用户在作战台的意见走三步法(`desk.user_insist`); 用户坚持不做而撤回的,同仓同条款当天不发第二条(H-3);(略)= `timing_only` 轻记账(D-8);「今天不考虑减仓」= `scope='all_reduce_today'`; 改价 / 改挂走 `supersedes`(被取代的作废、并进新指令一起看);执行官撤回自己今天发、未成交的指令走 `withdraw_directive`(理由带数字或时点读数)。
- **DEC 链**:DEC-287 H-3 / D-8 · 2026-10-23 改挂(supersedes)· #1017 撤回(withdraw_directive)→ DEC-332 ① / ④(2026-11-11 · 成交不等用户 · 用户意见走三步法)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-11

### `env.gear_system_new_only` · 环境档 = 顺势账的预算表(四档 · 只管顺势账)

- **现行说法**:环境档 = **顺势账的预算表**(四档:进攻 100% · 正常 70% · 防守 30% · 空仓 10% 不开顺势新仓 · `GEAR_CAP_PCT`):顺势账的买入要过「全部持仓市值 + 在途买入 + 本单 ≤ 档」;逆向账与事件账**不受环境档约束、不设预算上限**,只受程序底线(`book.three_books`)⇒ 大跌之后顺势账被压到最低的同时,逆向账是开着的。 全部持仓由系统管;档位低于实仓不强制减;它不是任何买法的开关(今天顺势账开不开由打法表当场定 · `playbook.table`)。
- **DEC 链**:DEC-283 D3-1 / R1 / K8 → DEC-287 H-2 / L-9(曾只管系统新仓)→ DEC-300 B-4 → DEC-314 A-6(契约句对齐)→ DEC-328 ⑤(2026-11-06 用户(略))→ DEC-332 ③(2026-11-11 用户(略)· 全系统仓) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/analytics/position_sizing.py::headroom_pct` · `src/core/quick_check.py::quick_check` · `src/fetch/desk_face_cards.py::position_readings` · `src/fetch/ops_digest_desk.py::cash_concentration_lines`
- **原语**:`GEAR_NEW_OPEN_MAX`
- **退役说法** 12 句 · **退役句式** 1 条 · **复审**:2026-11-26

### 🪦 `env.ice_release_intraday` · 冰点次日锁 · 竞价放行之外盘中机器放行

- **现行说法**:🪦 2026-11-16 R1 退役:冰点次日锁(现称开盘锁)不再有竞价放行三项与盘中放行旧四项(跌停减半 · 不在扩大 · 宽基脉搏或上涨占比回升 · 主攻线封板), 也没有执行官放行口;放行与盘中锁同一把尺 —— 相邻两拍五个亏钱信号都是 0 个且读数无缺 ⇒ 机器放(`env.loss_gate`)。
- **DEC 链**:DEC-303 M2(2026-10-23)· DEC-312(2026-10-28)· DEC-325(2026-11-02)→ 🪦 2026-11-16 周一修复批 R1(用户(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 9 句 · **退役句式** 0 条 · **复审**:2026-11-16

### `env.ice_repair_fast_lane` · 冰点修复快通道 · 剔冰点日重算且不低于防守 · 冰点锁放行当天空仓直升防守

- **现行说法**:**冰点修复快通道**(修复过的冰点不再压均值):近 5 个数据日里有冰点日(收盘快闸命中 · 亏钱信号 ≥3),而**最后一个**冰点日之后出现过修复日(收盘亏钱信号 0 ∧ 赚钱信号 ≥2 ∧ 亏钱信号无缺)⇒ 服务下一交易日的机器锚按**剔除窗口内冰点日之后的均值**重算一档(非冰点日的亏钱 / 赚钱信号均值走同一套慢档线;非冰点日不足 2 个 ⇒ 不重算、只留防守地板;**重算档最高到正常**,进攻只由原 5 日均值自己给),机器锚 = 原 5 日均档 · 防守地板 · 剔冰点重算档**三者取高**(修复后又出新冰点 ⇒ 快通道不成立 · 照原 5 日均;夜庭照旧可在机器锚上上下一档); 开盘锁当天已放行(市场亏钱闸 · `env.loss_gate`)⇒ 盘中**空仓 → 防守**这一档不受「当天第一次」限制、也不占当天那一次上调(仍须 ≥2 条带数字的读数 · 只升一档 · 本周停手线未触发);其余升档照 `env.signals_5_6`。
- **DEC 链**:DEC-330 B2(2026-11-06 用户(略))→ 2026-11-12 用户当场拍板(略)(快通道成立时均值剔除冰点日重算) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/analytics/env_gear.py::is_repair_day` · `src/analytics/env_gear.py::ice_excluded_gear` · `src/analytics/env_gear.py::ice_repair_floor` · `src/analytics/env_gear.py::ice_fast_lane_step` · `src/analytics/env_gear.py::intraday_change_violation` · `src/db/env_gear_store.py::build_daily_rows` · `src/db/desk_act.py::set_gear` · `src/db/battle_plan.py::upgrades_today` · `src/fetch/battle_plan_lines.py::env_gear_lines` · `src/fetch/battle_plan_lines.py::env_gear_page_lines`
- **原语**:`ice_repair_floor` · `ice_excluded_gear` · `ICE_REPAIR_FLOOR` · `ICE_REPAIR_MIN_CLEAN_DAYS` · `ICE_REPAIR_RECALC_CAP` · `ICE_FAST_LANE_VIA`
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `env.loss_gate` · 市场亏钱闸 · 一把闸一把尺(开盘锁与盘中锁按同一组亏钱信号锁与放 · 锁上和解开都推卡叫醒执行官)

- **现行说法**:**市场亏钱闸**(一把闸 · 只管顺势账):锁着 = **开盘锁**(昨日收盘亏钱信号 ≥3 ⇒ 今天开盘就锁 · 快核键 `ice_lock`)没放 ∨ **盘中锁**(今天某一拍亏钱信号 ≥3 · 快核键 `quick_gate`)没解;锁着时停顺势账的新开与加仓(逆向账 · 事件账 · 卖出不受它管;顺势账的换仓买腿照拦 —— 换仓只豁免停手线与档位上限 · `desk.rotation_exempt` · `quick_check` 亏钱闸那一段)。 **盘中口径**:五个亏钱信号在盘中每一拍的门槛 = 这个信号在**同一时刻**自身近期分布的位置(近 20 个交易日够 15 个样本先用 · 否则近 60 个交易日够 40 个 · 再不够用写死的起步值 · `meta.rolling_thresholds` · 例:09:35 的跌停家数与它自己 09:35 的历史比),不拿收盘口径的固定数量盘中;卡上逐项印「此刻值 · 所在分位 · 门槛」;说明行印当拍真用的滚动门槛(不印写死数)与「起步值下亮 x / 5 · 滚动值下亮 y / 5」,缺的写「(缺 y)」(`env_gear.two_counts`)。 读数作业 09:35 起每 5 分钟一拍(09:31 / 09:33 开盘轮只出读数):锁着时相邻两拍五个亏钱信号都是 0 个、五项读数都读到 ⇒ 机器自动放(最早 09:40);只有一拍是 0 · 两拍不相邻 · 任一拍读数缺 · 作业没跑或补跑 ⇒ 不放;1 ~ 2 个 ⇒ 原状态不动;没锁时任一拍 ≥3 ⇒ 锁上(同一天可多次)。 锁上和解开都推卡并叫醒执行官(`loss_gate_lock` · `loss_gate_release` · 逐项读数 · 派生读数照实印值不印「缺」);竞价不放行;执行官没有放行动作;没有作战计划的交易日照常算、照常推卡。
- **DEC 链**:2026-11-16 周一修复批 R1(用户当场拍板(略)· `docs/audits/receipts/2026-11-16-monday-fix-batch/RULINGS.md`)· 取代 DEC-283 R2 竞价放行 · DEC-303 M2 / M3 · DEC-312 / DEC-325 的放行条件(台账
- **执行点**:`src/analytics/env_gear.py::loss_gate_release_ok` · `src/analytics/env_gear.py::loss_gate_step` · `src/db/env_gear_store.py::release_loss_gate` · `src/db/env_gear_store.py::open_lock_released` · `src/db/env_gear_store.py::open_lock_release` · `src/db/env_gear_store.py::quick_gate_status_text` · `src/db/env_gear_store.py::loss_gate_text` · `src/db/desk_act.py::prev_gate_beat` · `src/db/desk_act.py::loss_gate_tick` · `src/db/desk_act.py::release_ice_lock` · `src/db/desk_act.py::set_gear` · `src/db/desk_floors.py::load_context` · `src/db/battle_plan.py::battle_plan_snapshot` · `src/fetch/env_gear_live.py::update_quick_gate` · `src/fetch/env_gear_live.py::auction_summary` · `src/fetch/intraday_readings_job.py::_market_release_ticks` · `src/core/quick_check.py::quick_check` · `src/desk_panel/view.py::floor_cards` · `src/feishu/dash_endgame_data.py::loss_gate_story` · `src/fetch/object_cards.py::account_now` · `src/fetch/env_gear_live.py::evaluate_live` · `src/analytics/env_gear.py::two_counts` · `src/fetch/object_cards.py::market_night` · `src/fetch/object_cards.py::market_now`
- **原语**:`loss_gate_release_ok` · `loss_gate_step` · `open_lock_released` · `LOSS_GATE_RELEASE_BEATS` · `LOSS_GATE_RELEASE_LOSS_MAX` · `LOSS_GATE_BEAT_MAX_GAP_MIN` · `LOSS_GATE_BEAT_MIN_GAP_MIN` · `LOSS_GATE_BEAT_STEP_MIN`
- **退役说法** 20 句 · **退役句式** 0 条 · **复审**:2026-12-04

### 🪦 `env.quick_gate_intraday_release` · 盘中快闸锁存后可由机器按修复读数解锁(再 ≥3 个亏钱信号重锁)

- **现行说法**:🪦 2026-11-16 R1 退役:盘中快闸(现称盘中锁)的解锁不再量「亏钱信号 < 3 ∧ 跌停较峰值过半回落 ∧ 宽基或上涨占比 ∧ 主攻线封板」; 与开盘锁同一把尺 —— 相邻两拍五个亏钱信号都是 0 个且读数无缺 ⇒ 机器放,再 ≥3 再锁,锁上和解开都推卡(`env.loss_gate`)。
- **DEC 链**:DEC-303 M3(2026-10-23 夜)· DEC-312(2026-10-28)→ 🪦 2026-11-16 周一修复批 R1(用户(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-16

### `env.signals_5_6` · 环境档机器锚 = 11 个收盘信号(五亏钱 · 六赚钱)

- **现行说法**:环境档机器锚 = 11 个收盘信号近 5 日均:五亏钱(跌停 ≥40 · 昨停溢价 <0 · 高位亏钱 · 炸板率 ≥40% · 上涨占比 <20%)· 六赚钱(涨停 ≥90 · ≥4 板家数 ≥4 · 昨停溢价 ≥3% · 一进二 ≥22% · 炸板率 ≤23% · 成交额 20/60 ≥1.05)—— 五个亏钱信号的门槛按滚动口径(`meta.rolling_thresholds` · 键 `env.loss_gate.*` · 夜里逐日按那天的滚动门槛求值 · 判法不变 · `env_gear_store.build_daily_rows`),括号里的数是写死的起步值与读不到时的退路;用了滚动门槛时信号标签印这一次真用的门槛(`env_gear._rolling_loss_labels`),一行人话前缀「亏钱信号(滚动门槛)」,说明行印当拍真用的滚动门槛(不印写死数)与「起步值下亮 x / 5 · 滚动值下亮 y / 5」,缺的写「(缺 y)」(`env_gear.two_counts`); 窗口里的冰点已被修复、之后没有新冰点 ⇒ 均值剔除冰点日重算一档,机器锚取原 5 日均档 · 防守地板 · 重算档三者最高(`env.ice_repair_fast_lane`); 夜庭可调一档(≥2 理由带数字或时点);盘中降随时、升须 ≥2 读数 ∧ 当天第一次 ∧ 一档 ∧ 本周停手线未触发(开盘锁当天已放行的空仓 → 防守除外 · `env.ice_repair_fast_lane`)。
- **DEC 链**:DEC-283 R1 / D3-2 → DEC-312 ⑤(2026-10-28 · 「昨龙头 ≤−5%」并进高位亏钱 · 赚钱侧「最高板 ≥7」换「≥4 板家数」· 铁律 51)→ DEC-330 B2(2026-11-06 · 冰点修复快通道)→ 2026-11-12 用户拍板(快通道成立时剔冰点日重算) → DEC-338(2026-11-23 · 二阶键改写) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/analytics/env_gear.py::loss_labels` · `src/analytics/env_gear.py::win_labels` · `src/analytics/env_gear.py::evaluate` · `src/analytics/env_gear.py::missing` · `src/analytics/env_gear.py::loss_n` · `src/analytics/env_gear.py::_beat_line` · `src/analytics/env_gear.py::gate_lines` · `src/analytics/env_gear.py::describe` · `src/desk_panel/view.py::gear_cards` · `src/desk_panel/view.py::floor_cards` · `src/fetch/battle_plan_lines.py::env_gear_lines` · `src/fetch/battle_plan_lines.py::env_gear_page_lines` · `src/fetch/intraday_readings_job.py::_env_live_layer` · `src/fetch/ops_digest_desk.py::floor_lines` · `src/fetch/sentiment_phase.py::_loss_today` · `src/db/env_gear_store.py::build_daily_rows` · `src/analytics/env_gear.py::two_counts`
- **原语**:`LOSS_SIGNALS` · `WIN_SIGNALS`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-12-03

### `etf.beta_rebound` · 恐慌日的宽基:执行官尾盘先买一半 · 次日竞价至 10:00 视高开幅度补另一半

- **现行说法**:**恐慌日的宽基**(逆向账的主力 · `book.contra`):盘中恐慌格成立(14:40 那一拍 · 宽基单日大跌 ∧ 中证1000 隐波跳升 · 判法 `money_structure.is_panic`(盘中 = `panic_grid_intraday.judge_panic_grid` · 隐波 = 新浪中金所 MO 近月链按日表同一把尺反推 · 上一交易日 = `battle_plan.beta_rebound_panic_errs`)· 门槛按滚动口径 · 隐波读不到 ⇒ 不成立)⇒ 机器发 `WAKE panic_grid` 叫醒执行官必答:买 = 512100 / 159915 / 510300 三选一的五行买入(`book='contra'` · `book_basis` 引恐慌格读数 —— 恐慌格依据只给这三只宽基认〔`book_basis.check_panic_grid` · 个股与板块侧的逆向买入引它自己或它的线的大跌读数 `drawdown`〕· `entry_class='panic_index_etf'` · 不挂父决策),**尾盘先买计划仓位的一半**;次日 09:25:40 机器发 `WAKE panic_topup`(昨天买了一半的才发 · 必答 ·「买了一半」= 昨天那张恐慌日宽基买单〔`entry_class='panic_index_etf'` · 逆向账〕成交了且今天还持有 · 09:30 仍未答再叫一次):竞价至 10:00 视高开幅度补另一半或不补(写读数)。写口对「上一交易日恐慌格成立」那一支加时窗核:此刻在 09:25 ~ 10:00(含两端 · `book_basis.PANIC_TOPUP_WINDOW`)才按逆向账收,窗外按顺势账过闸并留痕。 离场:反抽到次日预期表写的复核点先交执行官;**买入后第 3 个交易日 14:30 是复核点**(`desk_jobs.PANIC_REVIEW_TD` / `PANIC_REVIEW_AT` · 买入日 = 这一轮持仓里最早那笔恐慌买入的成交日 · 四问 · 先交执行官裁 · 窗内没裁机器兜底卖持仓的三分之一〔一手取整 · 不足一手不卖〕· 只这一次 · 之后不按日历叫 · 同 `holding.realize_checkpoint`)· 灾难止损照挂;庭当晚只给已买的恐慌仓补离场剧本,不写买入腿。账户卡恐慌仓一格 = `account.panic_half`(读 `desk_jobs.panic_positions_open` · 每行带复核日 `review_on`(买入后第 `PANIC_REVIEW_TD` 个交易日)· 已持交易日 `td_held` · 是否等着补另一半 `topup_due`)。 快核:它属逆向账 —— 环境档 · 空仓档 · 开盘锁 · 盘中亏钱闸不拦;单只上限 · 持仓只数 · 日 / 周停手线照拦;红旗对 ETF 的审计意见与商誉标「不适用」(`redflag.hard_no_bet`)。大跌次日是全市场一起反弹(2025 年起中证1000 单日跌 ≥2.5% 的 29 天:按当日涨跌分五组,次日各组 +0.75% ~ +1.12% 没有差别)⇒ 这是指数的钱,用宽基吃就够。 这条规律带活的记分卡(自采用以来实际对预期 · `score.four_scorecards`)。
- **DEC 链**:DEC-323(2026-11-01 用户(略)· 设计稿 full-system-remediation §4) → DEC-338(2026-11-23 · 恐慌腿换载体:`panic_legs` 专列 + 09:25:40 叫醒执行官 · 资格与豁免不变) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/battle_plan.py::beta_rebound_panic_errs` · `src/core/quick_check.py::quick_check` · `src/db/redflag_gate.py::_no_rows_readout` · `src/core/board_rules.py::etf_board` · `src/core/board_rules.py::limit_pct` · `src/db/battle_plan.py::record_battle_plan_impl` · `src/db/desk_act.py::_panic_index_etf_check` · `src/core/book_basis.py::check_panic_grid` · `src/fetch/panic_grid_intraday.py::judge_panic_grid` · `src/fetch/desk_jobs.py::write_panic_grid_wake` · `src/fetch/desk_jobs.py::panic_half_positions` · `scripts/desk/desk_events.py::panic_recall_lines` · `src/fetch/object_cards.py::panic_half_cell` · `src/fetch/desk_jobs.py::panic_positions_open` · `src/fetch/money_structure.py::is_panic` · `src/fetch/money_structure.py::panic_reading` · `src/fetch/desk_jobs.py::write_panic_review_points` · `src/db/desk_fill.py::unruled_leg_source`
- **退役说法** 10 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `etf.wide_line_leg` · 行业 ETF 作载体:三本账都可用 · 机器核映射、对象与新鲜度

- **现行说法**:**行业 ETF 是三本账都可用的载体**(入场类别 `line_basket_etf` · 买对象不买票):顺势账里它是线或板块走强而前排买不到、ETF 有放量时的载体(全市场级催化日落到最强板块的 ETF · 与线内涨停票的相关只有约 0.38 · 不当作「分散持有这条线」· `book.trend_mainline` ①);逆向账里它是跷跷板另一头与被砸板块的载体;事件账里它承接产业级催化。 写口机器核三样:① 是映射表 `config/etf_line_map.yaml` 里的行业 ETF(三只恐慌宽基不走这条路 · `etf.beta_rebound`);② 买入第 ① 行认的对象(簇 / 原因词线 / 板块)就是它映射的那个;③ 对象的读数那一拍新鲜(保鲜 `line.line_state.fresh_minutes` 个连续竞价分钟 · 超龄按读不到数拒)。五行里必引 ETF 自己的两条读数之一:5 分钟成交额 ÷ 20 日同时段(`line.etf_amount_ratio_5m`)或相对宽基强弱(`line.etf_rel_strength`)。 底线照算:算一只持仓 · 单只上限 · 以损定仓用 ETF 自身 ATR · 归属对象 = 映射对象(派发确认的默认拦照认 · 计入同线上限)· 板别与涨跌幅按跟踪市场认 · 红旗对 ETF 标「不适用」;离场跟对象的状态走。 背景读数(只印 · 规律记分卡逐笔记):旧条件「线当日封板 ≥10 家 ∧ 14:30 之后买」下,前三名线日 n=N · 封板 ≥10 家 n=N 次日超额均 +0.61% · 1 ~ 3 日 +1.11%,窄线为负(手配映射 · 7 周 · 只看形状)。
- **DEC 链**:DEC-331 作战台 ③(2026-11-09 用户 15:0x(略)· 哲学层变更流程第 3 步 · 作战台稿 §E①) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:`src/core/board_rules.py::etf_board` · `src/core/board_rules.py::limit_pct` · `src/db/redflag_gate.py::_no_rows_readout` · `src/db/desk_floors.py::etf_home_key` · `src/db/desk_act.py::etf_wide_line_checks`
- **退役说法** 10 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `exec.desk_auto_fill` · 执行官直接成交 · 指令当真实限价单 · 行情可成交即记成交(同一账本 · 当日有效)

- **现行说法**:执行官的指令(买 / 加 / 卖 / 减 / 做T)过快核后当作真实限价单,行情可成交就由机器记成交(同一账本 · 同一条记账路径 · 成交行 `fill_source ∈ {auto, user_report}`),不等用户确认;卖出腿到价执行官没裁时机器照腿发的代卖单(`arrival.ai_first` · 对手价 · 股数按腿上写的口径)走同一条路径: 即时 —— 出指令那一刻取实时价,可成交就记;挂单扫 —— 0-LLM 作业 `desk_auto_fill` 交易时段每分钟一拍扫当日在途指令(未作废 · 未撤回 · 未成交 · 09:25 ~ 09:30 发出的 09:30 第一拍起核 · 09:25 前竞价段发出的按竞价撮合价核 · 14:57 后发出的按收盘集合竞价结果核一次)。 可成交判据:买 = 现价 ≤ 指令上限价(区间上沿 / 单价 · 对手价类 = 现价)∧ 非涨停封死 ∧ 未停牌;卖 = 现价 ≥ 指令下限价(区间下沿 / 单价 · 对手价类 = 现价)∧ 非跌停封死 ∧ T+1 可卖股数够;挂着的买单可成交那一拍先重核新增敞口底线(`floors.quick_check_buy_side` · 不过 ⇒ 不成交继续挂),可成交价已到止损之下 ⇒ 不成交、当日失效(`stop_breached`);首封单板封死仍未成交 ⇒ 当日失效(不排队); 成交价 = 那一刻的现价(在限价以内);**挂着的限价单被行情穿过**(上一拍没到价 / 封死 / 行情不新鲜挂着 · 本拍可成交 · 连续竞价段)⇒ 成交价 = 指令自己的限价(买 = 上限价 · 卖 = 下限价 · DEC-334 B-1;集合竞价按撮合价;出指令当拍即成 · 对手价类 · 开盘前发出的照旧按当时价)· 数量 = 指令股数(现金只够一部分 ⇒ 现金买得起的最大合法申报量 · 一手都不够 ⇒ 不成交「现金不足 · 缺口 X」· 账本现金不记负)· 不模拟滑点与成交量上限 · 费用按现有记账路径;封死 / 未到价 ⇒ 挂着(`fill_status='resting'`),当日 15:00 后标 `expired_unfilled`(指令当日有效 · 收盘那几拍没跑的,次日第一拍补标);执行官可随时撤回(`withdraw_directive` ⇒ `withdrawn`)。发出时挂着的指令后来被挂单扫记成交 ⇒ 推一张「挂单成交」卡(`desk_auto_fill.push_resting_fills` · 告警键 `desk_resting_fill:<指令决策号>` · 一张指令只推一次 · 推送失败不影响已落库的成交)。 成交记账锁账户行;现金流水写不进 ⇒ 机器入口整笔不记并推 P0(DEC-334 B-3)。 报价要新鲜才拿来成交:实时口报价时刻(快照刷新时刻)须落在当前这一段(上午 ≥ 09:30 · 下午 ≥ 13:00 · 09:25 前发出的认竞价撮合价 · 收盘那一拍 ≥ 15:00)且不旧于 `QUOTE_MAX_AGE_SEC`,口没报时点同样挂着(原因「行情不新鲜」· 下一拍再核)。 `user_response` 不再是成交前提;MCP `record_execution` 只作应急更正与将来券商回报,作战台不再日常调用。现在是记账期(`era.bookkeeping_stage`):机器按指令记成交,真实下单在用户;接券商做真实交易是已定方向,切换由用户当场拍板。可成交判定 · 涨停封死算不算成交 · 按最新价即时成交只住在成交这一层,判断与闸不依赖它;0-LLM 作业按已发出的指令记账(含照腿代卖),不产新判断。
- **DEC 链**:DEC-332 ① / ⑥(2026-11-11 用户(略)「滑点问题可以忽略不记」· 起 2026-11-12)→ DEC-334 A-1 / B-1 / B-3(2026-11-12 用户当场拍板 · 当真实仓管理 · 卖出腿没裁机器照腿代卖 · 挂单被穿过按限价 · 记账两处硬伤) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/execution_book.py::book_execution` · `src/db/desk_fill.py::judge_fill` · `src/db/desk_fill.py::quote_time_check` · `src/db/desk_fill.py::expire_overdue` · `src/db/desk_fill.py::fill_one` · `src/db/desk_fill.py::run_fill_tick` · `src/fetch/desk_auto_fill.py::job_desk_auto_fill` · `src/mcp_servers/record_decision.py::_desk_fill_now` · `src/db/desk_fill.py::auto_sell_unruled` · `src/db/desk_fill.py::unruled_leg_shares` · `src/fetch/desk_auto_fill.py::push_resting_fills` · `src/fetch/desk_auto_fill.py::resting_fill_card`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `floors.new_exposure` · 底线管新增敞口 · 快闸 / 冰点锁 / 当日停手线 / 所属线待分流拦新开与加仓

- **现行说法**:底线管的是新增敞口(新开与加仓同拦):当日停手线三本账都拦;市场亏钱闸(开盘锁 · 盘中锁 · `env.loss_gate`)只拦顺势账;所属簇派发确认是默认拦(改判后放行 · `gates.default_block_overridable`);待分流是必答读数、不拦。 换仓买腿的豁免照旧(只豁免停手线与档位上限 · `desk.rotation_exempt`);卖出一律放行。
- **DEC 链**:DEC-283 R6(底线约束买入 / 加仓 / 做T 先买腿)→ DEC-303 M1(换仓豁免)→ DEC-312(线待分流)→ DEC-314 A-4(2026-10-29 用户(略)· 取代 DEC-283 K9「停开新仓」字面) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/desk_panel/view.py::floor_cards` · `src/fetch/day_stop_attribution.py::compute` · `src/fetch/ops_digest_desk.py::floor_lines` · `src/fetch/p0_now.py::scan` · `src/db/desk_act.py::floor_state_now`
- **原语**:`DAY_STOP_PCT`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `floors.quick_check_buy_side` · 每条指令到人之前过本地 0-LLM 快核 · 底线只约束买入侧

- **现行说法**:每条指令记成交之前过本地 0-LLM 快核(`quick_check` · 过了才进 `exec.desk_auto_fill`);底线只约束买入侧(新开 / 加仓 / 做T 先买腿),卖出一律放行只提示。 快核按指令的**哪本账**过闸(`book.three_books`):程序底线(单只上限 · 持仓只数 · 停手线 · T+1 · 涨跌停可成交 · 亏损仓不加 · 以损定仓股数上限 · 走不掉类硬旗)三本账都拦;环境档 · 开盘锁 · 盘中亏钱闸**只拦顺势账**;派发确认的默认拦三本账都认(改判后放行)。 读不到数:程序底线要用的数(权益 · 持仓 · 价 · 涨跌停)读不到 ⇒ 买入拒(`data_unknown`);判断类读数(线状态 · 硬旗缺数据)读不到 ⇒ 必答,不拒。 挂着的买单可成交那一拍用出指令时同一个快核重核新增敞口底线,不过 ⇒ 不成交、继续挂;换仓买腿与做T 先买腿照出指令时的结论;用户坚持的单底线照拦。 **被拦一律留痕**(`gates.rejections_logged`):快核拒落 `desk_quick_check_rejections`,写口闸拒落 `desk_gate_rejections`,都带闸的键。盘中不可临时改(开关只作应急)。
- **DEC 链**:DEC-283 K3 / R6 / R10 → DEC-287 W1-E E.5(拒绝留痕表)→ DEC-289 P8 → DEC-296(现金不拦)→ DEC-332 ① / ④(2026-11-11 · 快核在记成交之前 · 用户坚持的单底线照拦)→ DEC-334 B-2(2026-11-12 用户当场拍板 · 挂着的买单成交前重核新增敞口底线) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/db/desk_fill.py::fill_floor_recheck`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `floors.stop_lines` · 停手线 · 当日 −5% 停新开与加仓(实时)· 本周 −12% 降一档(收盘碰到锁到周末)

- **现行说法**:停手线:当日权益 ≤ `DAY_STOP_PCT`(−5%)⇒ 停新开仓与加仓(`floors.new_exposure`)· **按实时权益判、回到线内即恢复**(不锁存); 本周累计 ≤ `WEEK_STOP_PCT`(−12%)⇒ 有效档降一档(`effective_gear`)· **收盘碰到才锁到周末**、盘中触及按实时; 每次翻转都由读数作业推卡唤醒执行官:回到线内推「停手线回到线内」,当天放开过又越线推「停手线再次触及」 (当天第一次越线归 P0 卡 · P0 同日只推一张、不分日线周线 ⇒ P0 已用掉时的越线也由读数作业推「触及」卡);换仓买腿豁免两条停手线与档位上限(`desk.rotation_exempt`)。 **周停手基准缺 ⇒ 与当日停手线同一处置**:判未知、买入侧拒;账户本周才有权益行 ⇒ 周基准取本周最早那一行(不算缺);持仓股数缺不当 0(快核 `holdings_shares_unknown`)。
- **DEC 链**:DEC-283 D3-3 / K9 → DEC-294(四档 auto-fallback 退役 · 不再并存)→ DEC-303 M1(换仓豁免)→ DEC-314 A-4(也拦加仓)→ DEC-320 F(写明实时口径 · 回到线内推卡) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/core/quick_check.py::quick_check` · `src/db/desk_floors.py::week_stop_active` · `src/desk_panel/view.py::floor_cards` · `src/desk_panel/view.py::gear_cards` · `src/fetch/ops_digest_desk.py::floor_lines` · `src/db/desk_act.py::floor_state_now` · `src/db/desk_act.py::floor_release_tick` · `src/db/desk_floors.py::week_stop_state` · `src/db/desk_floors.py::equity_baselines`
- **原语**:`WEEK_STOP_PCT` · `effective_gear`
- **退役说法** 2 句 · **退役句式** 1 条 · **复审**:2026-12-04

### `hint.user_as_input` · 用户的盘中提示是输入:记一笔账 · 进盯盘面与下一个出手时点的提名 · 同样记分

- **现行说法**:用户在作战台点一个板块或一只票((略)「看一下 XX」)⇒ 执行官用写口记一笔 `desk_act(op='user_hint', target={kind, key}, words, at)`(对象 · 他的原话 · 时刻),当场答分析(照铁律 15 给最强反方,不附和),并把它放进盯盘面与下一个主动出手时点的提名里;次日与其它提名一样记分。 提示不是买单:买不买仍由执行官按五行判(他要买走三步法 · `desk.user_insist`);事件账买入可引这条提示记录作 `book_basis`。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/desk_act.py::user_hint` · `src/db/user_hints.py::record` · `src/db/user_hints.py::check_user_hint_ref`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `holding.basket` · 持仓的所属对象 = 首笔买入那一拍冻结的成员篮子:每晚算五类读数与状态 · 盘中算篮子中位与落后拍数(只出读数)

- **现行说法**:持仓的所属对象 = 一个持仓周期首笔买入成交那一拍冻结的成员篮子:原因词线 / 簇取成交之前最近一拍成员表这个对象的全部成员,板块取那一刻的全部成分(成分表没有历史 ⇒ 当时存),单票事件取所属行业板块全部成分,宽基只并排中证1000;成员表那一拍没有 ⇒ 当天现算 ⇒ 主驱动板块成分 ⇒ 只基准。同一周期只冻一次(加仓不重冻 · 清仓再买新篮子)。 每晚在篮子上算五类读数与状态(与线状态同一个函数 · `phase.line_state` · 板块 / 事件 / 当天 0 封 0 炸的篮子只看价)· 票对篮子差 · 连续弱于篮子天数;盘中按 5 分钟全市场快照算篮子中位、上涨占比与「落后中位没收回」的拍数(不新取分钟线)。只出读数。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 1 路 A · 行为表 B4)
- **执行点**:`src/fetch/holding_basket.py::freeze_basket` · `src/fetch/holding_basket.py::basket_members_for` · `src/fetch/holding_basket.py::basket_tick` · `src/fetch/holding_basket.py::build_basket_daily` · `src/fetch/holding_basket.py::daily_state` · `src/db/desk_fill.py::fill_row` · `src/fetch/member_facts.py::basket_lag` · `src/fetch/holding_basket.py::backfill_basket` · `src/fetch/holding_basket.py::freeze_basket_safe` · `src/analytics/holding_readings.py::basket_context` · `src/db/expect_settlement.py::_basket_verdict` · `src/fetch/object_cards.py::_now_basket_cells`
- **原语**:`freeze_basket` · `basket_tick`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `holding.basket_weak` · 持仓转弱 ⇒ 必答走或留(不设默认走):篮子昨收派发确认 · 票落后篮子没收回 · 连续弱于篮子 · 待分流提醒 · 事件账催化被推翻

- **现行说法**:持仓转弱 ⇒ 机器发 `WAKE holding_basket_weak`(① 持仓的事 · 必答走或留 · **不设默认走**):篮子昨收派发确认(次日 09:35)· 票落后篮子中位超过 `holding.expect_miss_gap_pp`(滚动口径 · 起步 2 个点 · 同次日预期表「不及」那一个门槛)且跨两拍没收回(盘中 · `behind_ticks ≥ 2`)· 票连续 2 个交易日弱于篮子过同一门槛(收盘口径 · 次日 09:35)· 篮子昨收进待分流(只是提醒 · 必读 · 不记未解释:不加仓 · 非前排可减)· 事件账:所引催化被推翻(硬事实失效 / 模型裁负面)或收盘破事件日最低(次日 09:35)。同一持仓同一条理由一天叫一次(离开过再回来 ≥15 分钟可再叫)。**买入当天(今日可卖 N 股)不叫「走或留」、只印读数**(待分流提醒照发)。篮子派发确认时票封板也不发确认。结构止损与灾难止损照到价腿。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 2 路 B · 行为表 B-9 · M018 · 评审 §10 裁定 7)
- **执行点**:`src/analytics/holding_readings.py::daily_weak_reasons` · `src/analytics/holding_readings.py::event_book_reasons` · `src/analytics/holding_readings.py::run_basket_daily_wakes` · `src/analytics/holding_readings.py::emit_basket_weak` · `src/analytics/holding_readings.py::run_holding_readings` · `src/analytics/holding_readings.py::weak_gap` · `src/analytics/holding_readings.py::weak_gap_ok` · `src/fetch/minute_watch.py::run_minute_watch`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `holding.cost_line_reading` · 残仓保护腿(保护位 ≥ 成本)= 成本线读数:只作读数,不交裁、不代卖、不进终态队列计数

- **现行说法**:残仓保护腿(`position_guard` · 保护位 ≥ 成本)= **成本线读数**:只作读数,不进到价路由、不交裁、不代卖(原「保护线反复击穿必有终态」队列随之恒空,已删)。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 2 路 B · 行为表 B-8 ②)
- **执行点**:`src/fetch/position_guard.py::job_position_guard`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `holding.next_day_three_branches` · 次日预期表三支:超预期 · 符合 · 不及(每支一句能核对的读数与动作)

- **现行说法**:每笔买入(`next_day_plan`)与每晚的持仓剧本都写次日预期表三支,**每支只写机器编译得了的条件**:`conds` = `[{key: 读数字典的键, op, value(可带正负号), at?}]`,几条全部成立才算这一支成立,自然语言写进 `note`(写口拒「或」、拒写今天的事、拒夹人话并给正确写法;夜里剧本写口只收 `conds` 一支 · 写人话的一支整张拒并点名)。三支对着买入那一拍冻结的篮子:`beat` 超预期 = 票强于篮子中位且篮子不弱 ⇒ 持有、可升档;`inline` 符合 = 跟着篮子走 ⇒ 持有、带一个复核点;`miss` 不及 = 票弱于篮子中位超过 `holding.expect_miss_gap_pp`(滚动口径 · 收盘拍成员涨幅 − 对象中位的下尾 · 起步 2 个点)或篮子出现新一类转弱读数 ⇒ 10:00 必答走或留(带读数 · **不设默认走** · `holding.basket_weak`);机器把写下的条件与篮子口径合起来定一个结果(保守的那支先认)。竞价低开只作读数(低开 + 篮子续弱 ⇒ 倾向走 · 低开 + 篮子不弱 ⇒ 看)。 上午买入另答一句「今天卖不了,靠什么扛到收盘」(`risk.hold_today` · 这只票日内的支撑读数 · 今天的路径预案是不是冲高回落)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::validate_buy_five_lines` · `src/db/desk_act.py::validate_next_day_plan` · `src/db/expect_settlement.py::normalize_script_expect` · `src/db/expect_settlement.py::store_fill_expect` · `src/db/expect_settlement.py::settle` · `src/db/expect_settlement.py::settle_if_due` · `src/db/battle_plan.py::record_battle_plan_impl` · `src/db/expect_settlement.py::expect_outcome` · `src/db/expect_settlement.py::_push_fill_expect_p0` · `src/db/expect_settlement.py::normalize_branch` · `src/db/expect_settlement.py::compile_if_strict` · `src/db/expect_settlement.py::cond_from_item` · `src/db/expect_settlement.py::basket_expect_outcome` · `src/db/expect_settlement.py::merge_expect_outcomes` · `src/db/expect_settlement.py::auction_gap_reading` · `src/db/expect_settlement.py::validate_expect` · `src/analytics/holding_readings.py::weak_gap`
- **退役说法** 7 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `holding.night_stop_ratchet` · 夜里持仓止损只升不降 · 超上限 ∧ 破位先按现价降到上限内(DEC-330 A1 / A2)

- **现行说法**:夜里持仓止损只升不降:本仓昨夜剧本的 `stop` 被今天收盘击穿 ⇒ 今晚三选一 —— 清(`thesis_holds=false`)· 超单只上限的仓按现价降到上限内 · 续持并写一条新确认读数 `new_confirm`(回踩再起 / 持续加速 / 一致看多仍在 · 带数字 · 与 DEC-289 P5 续持同口径);不许换一个更低的 `stop` 同时 `thesis_holds=true` 而不写新确认。 超单只上限 ∧ 破位(`driver_weak_break` 命中或收破剧本里写的结构位)的仓:`sell_plan[0]` = 开盘按现价(对手价)降到单只上限以内、不晚于下一个交易日,反抽 / 冲高档只管上限内的余仓。 这是庭写进持仓剧本的卖出档,盘中由执行官照剧本裁、可成交即由机器记成交(底线不逼卖 · R6 · `exec.desk_auto_fill`)。写口核:昨夜 `stop` 被收盘击穿 ∧ `thesis_holds=true` ⇒ 超上限的仓 `sell_plan[0]` 不是降到上限内 / 上限内的仓 `stop` 下移而没写 `new_confirm` ⇒ 拒收;判不出(昨夜无剧本 / 收盘缺)不拦。
- **DEC 链**:DEC-283 保留清单「止损只升不降」(盘中)→ DEC-330 A1 / A2(2026-11-06 用户(略)· 夜里重写持仓剧本同一把尺)
- **执行点**:`src/db/battle_plan.py::holding_stop_ratchet_errs` · `src/db/battle_plan.py::record_battle_plan_impl`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `holding.no_calendar` · 持有不挂日历 · 剧本不设时间止损(唯一例外:短窗点火单到期默认卖出档 · DEC-330 B6)

- **现行说法**:持有不挂日历:持有论点钟只挂「一致看多是否失效」与 A 类底线,每晚重判;带新确认(回踩再起 / 持续加速)的续持不记兑现失败; 剧本不设时间止损 —— 持仓剧本不写 `time_stop`(恐慌日买的宽基同一把尺)、卖出档不写「N 日不按剧本走就走」类时间条款(写口拒收 · 天数写阿拉伯数字或中文数字都认 · 「次一 / 前一 / 最后一个交易日」这类说的是哪一天、不算天数 · 白天盘中买入的次日剧本 次日预期表三支同一把尺、同一句报错)。 🔴 唯一例外 · 短窗点火单(DEC-330 B6):`realize_basis='theme_ignition'` 且兑现窗 ≤5 的仓,兑现窗到期那晚(`realize_deadline_due`)收盘未到 `realize_target` ∧ 当天一致看多不是锁仓 / 承接 ⇒ 庭的持仓剧本 `sell_plan` 默认写「次日竞价不及预期 ⇒ 开盘后按本线走(线续弱卖 · 线回升等首次反抽卖)· 否则冲高减」(执行官按剧本文本核 · 不是机器硬止损 · 低开读法同 `sell.discipline_defaults`);要续持就写 `new_confirm`(一条带数字的新确认读数 · 同 DEC-289 P5); 写口对这一种放行到期类卖出档,既没写默认档也没写新确认 ⇒ 拒收。 其余持仓照旧不挂日历。 兑现窗到期只进庭必办(离场 / 以新判断续期 · `realize_deadline_due`),不推卖出卡 —— 成交不再建到期时间腿,旧仓已挂的到期跳过不推(DEC-314 A-7)。 方向图的 `time_stop_date`(研究方向到期 · 研判场去留)是另一件事,照旧。
- **DEC 链**:DEC-289 P5(2026-10-16 · 持有论点钟不挂日历)→ DEC-314 A-5(2026-10-29 用户(略)· 取代 DEC-283 D4-3 · DEC-287 D-1 里的时间止损一类)→ DEC-314 A-7(2026-10-29 用户(略)· 取代 DEC-213 §1.1 腿 C)→ DEC-330 B6(2026-11-06 用户(略)· A-5 只对这一类收回) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/battle_plan.py::time_stop_errs` · `src/db/battle_plan.py::time_stop_clause_err` · `src/db/desk_act.py::validate_next_day_plan` · `src/db/battle_plan.py::expiry_exit_errs` · `src/db/battle_plan.py::record_battle_plan_impl` · `src/fetch/close_trigger.py::run_close_trigger`
- **原语**:`TIME_STOP_CLAUSE_RE` · `RETIRED_TIME_STOP_KEYS`
- **退役说法** 15 句 · **退役句式** 3 条 · **复审**:2026-11-26

### `holding.positive_events` · 持仓出现确认也叫醒:篮子四条同时成立 · 封板 · 次日超预期 ⇒ 必答升不升档

- **现行说法**:持仓出现**确认** ⇒ 机器发 `WAKE holding_positive`,必答「升不升档」(加到确认档 / 满档 · 不加并写读数 · 加仓放在回踩守住再起处 · 照常过快核 · 只加盈利仓)。确认 = 四条同时成立的那一拍:① 买入那一拍冻结的篮子昨收状态是正常或再吸筹 ② 篮子此刻等权涨幅强于中证1000 ③ 票此刻领先篮子成员中位 ④ 这一仓有浮盈;次日预期表「超预期」与封板都是确认的一种(封板那一拍照发;篮子昨收派发确认时封板也不发确认,改发 `holding_basket_weak`)。篮子四条确认与封板确认照同一条再叫规矩(`desk.rearm_dedupe` · `minute_watch.rearm_step`):同一持仓同一种确认离开过(读数齐的一拍不成立 · 封板 = 开过板)再回来、且距上次叫醒 ≥ `REARM_MIN_GAP_MIN`(15)分钟可再叫,读数缺位那一拍不算离开,状态每拍从落表行重放;次日超预期按结算点各叫一次。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/analytics/holding_readings.py::run_holding_readings` · `src/fetch/minute_watch.py::run_minute_watch` · `src/db/expect_settlement.py::_emit_expect_events` · `src/fetch/line_pulse.py::answered_at` · `src/analytics/holding_readings.py::judge_confirm` · `src/analytics/holding_readings.py::rearm_fires` · `src/analytics/holding_readings.py::basket_distribution_now` · `src/fetch/minute_watch.py::seal_rearm_fires`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `holding.protection_rolls_daily` · 持有期保护腿逐日顺延(仓未了结 ⇒ 止损腿不因到期失效 · 出场单同步顺延)

- **现行说法**:持有期保护腿(卖出方向 ∧ 向下触发 ∧ 这一段持仓里武装的 ∧ 该票仍持仓)不因到期失效:16:20 那一班把「到期日 ≤ 今天」的这种腿 `expiry` 顺延到下一个交易日(原到期日记在 `held_over.original_expiry`),所属出场单同步顺延;交易日 08:50 另有开盘前补顺延。15:25 日终清扫对持有中的卖出侧出场单豁免。 **当天买入成交挂的腿 `effective_from` = 次一交易日**:当天不武装、不触发、不被日终清扫处置;次日 08:50 那一班核「每只持仓开盘前有一条生效的结构止损与一条灾难止损」,缺就补挂并推卡。 **仓了结即关腿**:一只票清仓那一刻,它名下全部卖出腿(含观察档保护腿)同事务关闭,之后不再对它发持仓事件、哨兵与卡面不再复述。腿上的股数按板别最小申报单位核整手。 兑现承诺的到期日不动 ⇒「到期没人裁」照旧进庭必办。
- **DEC 链**:DEC-338(2026-11-23 · 主会话裁定 C11 / C13 · W0-SPEC §3 行为表二「会失效就修」) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/trigger_ledger.py::_roll_held_protection` · `src/db/trigger_ledger.py::roll_held_protection_catchup` · `src/db/trigger_ledger.py::expire_stale` · `src/fetch/close_trigger.py::_held_sell_plan_sql` · `src/scheduler/trigger_scan_job.py::job_held_protection_roll_am` · `src/fetch/council_watchdog.py::run_sentinel_card_guard` · `src/db/holding_stops.py::ensure_two_stops` · `src/db/holding_stops.py::sync_structure_stops_from_scripts` · `src/db/holding_stops.py::arm_stop_leg` · `src/db/trigger_ledger.py::close_legs_on_position_closed` · `src/db/trigger_ledger.py::_lot_rounded_shares` · `src/db/execution_book.py::book_execution` · `src/fetch/line_pulse.py::_holdings_on_line` · `src/fetch/position_guard.py::job_position_guard` · `src/db/holding_stops.py::_ensure_one` · `src/db/holding_stops.py::_sync_one` · `src/db/holding_stops.py::_lineage_for` · `src/db/holding_stops.py::_record` · `src/db/holding_stops.py::push_no_exec_stop_p0` · `src/db/holding_stops.py::push_failed_p0` · `src/mcp_servers/record_decision.py::_void_stop_leg_notes` · `src/mcp_servers/record_decision.py::_undo_fill_plan_effects`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `holding.realize_checkpoint` · 兑现位 = 复核点 · 不默认卖一半 · 没裁机器兜底减三分之一

- **现行说法**:兑现位是**复核点**,不是卖出指令,也不默认卖一半:到位先交执行官 —— 簇还在、它还是簇里的强者 ⇒ 不卖,把结构止损抬到成本上方;势头在衰(冲高回落 · 量价背离 · 簇在分歧)⇒ 减三分之一到一半(比例由他写);他没裁 ⇒ 机器兜底卖持仓的三分之一(`REVIEW_POINT_DEFAULT_SELL_FRAC` · 一手取整 · 不足一手不卖)。 复核点按执行官在指令里写的次日预期表与 `realize_target`(没写不挂);必答四句照旧(线 / 簇还在不在 · 角色变没变 · 上方空间与抛压 · 换成别的是不是明显更好);继续拿 = 一次新判断,要带新确认(`holding.no_calendar`)。 **拿到主升的路**:试错仓 → 出现确认(见 `holding.positive_events` 四条)且有浮盈 ⇒ 可加到确认档(加在回踩守住再起处 · 承接 / 趋势回踩成立 · 不只在封板处)、结构止损抬到成本 → 簇进主升、它是龙头或前排 ⇒ 满档,此后只按「簇的状态」与「它的角色」出,不按日内波动出。**持仓转弱**:按篮子读数必答走或留(`holding.basket_weak` · 不设默认走);恐慌日买的宽基第 3 个交易日 14:30 也是一个复核点(`etf.beta_rebound` · 四问 · 先交执行官裁 · 窗内没裁机器兜底卖持仓的三分之一 · 只这一次 · 之后不按日历叫)。 成交那一刻机器必种论点行(论点 = 五行第 ① ② 行合成一句 · 证伪 = 结构止损那一句 · 已有论点不覆盖)。
- **DEC 链**:DEC-338 ⑥(2026-11-23 · 设计稿 §20.2 · W0-SPEC §4「成交之后」) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::_seed_thesis_fields` · `src/mcp_servers/trade_plan_tools.py::build_exit_structure_on_fill` · `src/fetch/object_cards.py::realize_review_cell` · `src/db/desk_fill.py::unruled_leg_shares` · `src/core/arrival_router.py::arrival_category` · `src/scheduler/trigger_scan_job.py::_sell_quantity_line` · `src/scheduler/trigger_scan_job.py::_exec_card_title_action` · `src/fetch/object_cards.py::_sell_legs` · `src/fetch/desk_jobs.py::write_panic_review_points`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `holding.underperform_peers` · 该强不强:按同角色比 · 连续弱于同角色中位即必答减 / 留

- **现行说法**:机器给每只持仓每拍出一组持有期读数:相对**买入那一拍冻结的篮子里同角色**的票的强弱(篮子成员此刻与本票同角色的中位 · 角色空或同角色不足 3 只 ⇒ 篮子中位;中军比中军 · 前排比前排 —— 大市值天然落后小票的中位,拿篮子中位比会冤枉它)· 相对大盘 · 均价上方时间占比 · 自高点回撤 · 大单方向 · 簇的封板与状态。 篮子在涨而它连续 `UNDERPERFORM_TICKS` 拍弱于同角色中位 `UNDERPERFORM_GAP_PCT` 个百分点以上(两个数按滚动口径 · 起步 3 拍 · 2 个点)⇒ 机器发 `WAKE holding_underperform`,必答「减 / 留」并引读数。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/analytics/holding_readings.py::run_holding_readings` · `src/analytics/holding_readings.py::judge_tick` · `src/analytics/holding_readings.py::peer_stats` · `src/fetch/line_pulse.py::answered_at` · `src/analytics/holding_readings.py::basket_peer_stats`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `playbook.path_plan` · 明日路径预案:写可核对的预判并记分(只管买在哪一刻、卖在哪一刻、下多重)

- **现行说法**:机器每晚出**路径基率**(滚动):按「怎么开 × 量能 × 情绪 × 昨天的形状」分组,给当天冲高回落的概率、日内高点与低点常出现的时段、回吐幅度、尾盘走强的概率;个股侧给突破后回踩、首板次日这类同法的数。 研判场夜里写**明日路径预案**:主情形 + 一两个备选,每个带「看到什么读数就算确认」(时刻 + 数 · 机器可判)和「对应买在哪一刻 / 持仓怎么处理」(例:小盘高开超 1% 而量不放大 ⇒ 不追开盘与第一波拉升,等回落企稳或尾盘;持仓冲高先减一部分做T)。竞价后、10:00、13:00 各修一次。 每条预判是能核对的句子,次日对账(**路径预案结算只从这一版写入之后起算**:写表前已成立的不算命中 · 条件截点早于写入 ⇒ 判不出;主情形与备选互斥,至多一支成立 · 先成立的那支 · 同一拍都成立 ⇒ 后一支判不出),命中率印在下一晚的开场材料里,由写的人自己掂量用多少。预判只管买在哪一刻、卖在哪一刻、下多重,**不当闸、不替代盘面**。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/fetch/path_base_rate.py::compute_index` · `src/fetch/path_base_rate.py::for_open` · `src/db/playbook.py::settle_day` · `src/fetch/night_settlement.py::settle_playbooks` · `src/fetch/scorecards_cards.py::regularity_cells` · `src/db/playbook.py::eval_cond` · `src/db/playbook.py::exclusive_paths` · `src/db/playbook.py::_settle_paths`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `playbook.table` · 打法表:市场状态之后必接的一张结构化的表(每行引读数 · 次日逐行记分)

- **现行说法**:打法表是一张结构化的表(存在 `playbook_versions` · 每一版一行 · 当前版 = 当天最大版本 · 不住计划行:研判场在庭之前写 · 读口 `query_battle_plan().playbook`):市场一句话 + 十个维度里今天最要紧的三条读数 · 三本账各自 开 / 半开 / 关与为什么(按市场卡三行判 · 主线度三档只是读数、不照档位换算格子 · 弱日三条只是读数、开不开由执行官 09:26 读了定)· 今天偏好的票型(市值段 · 谁在推 · 位置)· 优先的买法与回避的买法(从入场类别清单里点名)· 买在哪一刻(竞价 / 开盘半小时 / 回踩 / 尾盘)· 路径预案(`playbook.path_plan` · 冲高回落结构的日子点名做T 写进 `holdings_do`)· 三本账的候选池(对象,不是买单)· 换表条件(什么读数出现就改这张表)。 **谁写**:研判场夜里写第一版 → 哨兵按隔夜事实修 → 执行官竞价后(09:26)修(只改变了的行)· 10:00 与 13:00 各复核一次(可以不改,但要答「还成立」并引读数);夜链没跑的那天执行官开场按机器底图自己写一份简版,标「无夜版」。 **防填空**:每一行必须引一条机器核得了的读数(`{key, v, as_of}` · 没引写口拒)· 机器按那一拍 / 那一日的真值核(线表 / 成员表 / 板块强度榜 / 十维读数 / 环境档机器锚 / 情绪五相 / 市场状态标签)· 别的源写口取不到真值 ⇒ 拒;与前一天逐字相同的行机器标出来;次日逐行记分(这一行说的偏好 / 预判对了没有),印在下一晚的开场材料里。 打法表管「今天往哪找、买在哪一刻」,不是闸、不是名单,也不写持有风格、不定仓位 / 名额 / 止损口径 / 拿与走(股数上限机器算 · 用几成执行官写一句为什么 · 拿与走跟篮子与票的状态 · `book.trend_mainline` ④):对不上盘面就改表,改要带读数并留痕。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘第 2 层 · 三本账按市场卡三行判 · 不写持有风格)
- **执行点**:`src/db/desk_act.py::revise_playbook` · `src/mcp_servers/record_decision.py::build_record_decision_server` · `src/db/battle_plan.py::record_playbook_impl` · `src/db/playbook.py::check_reading` · `src/db/playbook.py::write_night` · `src/db/playbook.py::revise` · `src/db/playbook.py::settle_day` · `src/db/playbook.py::normalize` · `src/db/playbook.py::apply_change`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `sell.discipline_defaults` · 卖出纪律默认(持仓剧本 sell_plan 的默认 · 没有时间止损)

- **现行说法**:卖出读法的默认(持仓剧本与次日预期表的缺省 · 减多少 / 提前还是等归执行官裁量): ① **次日预期表是第一出场依据**(`holding.next_day_three_branches` · 三支对着买入那一拍冻结的篮子):超预期(票强于篮子中位且篮子不弱)⇒ 持有、可升档;符合(跟着篮子走)⇒ 持有、带一个复核点;不及 ⇒ 10:00 必答走或留(带读数 · 不设默认走 · `holding.basket_weak`)。竞价低开只是读数,不在竞价那一下卖:开盘后看篮子 15 ~ 30 分钟 —— 低开 + 篮子续弱 ⇒ 倾向走(或等首次反抽 ≥ 当日新低 × 1.02 卖)· 低开 + 篮子不弱 ⇒ 看;跌停开 / 破灾难止损立刻走。 ② **「该强不强」是第二出场依据**(`holding.underperform_peers`):篮子在涨而它连续弱于篮子里**同角色**的票(中军比中军 · 前排比前排)⇒ 必答减 / 留。 ③ **拿与走对着篮子**(不看格子 · 不挂日历 · 封没封板只是读数):篮子正常 / 再吸筹 / 待分流、票没有连续 2 日弱于篮子、结构止损没破 ⇒ 拿;持仓转弱按篮子读数必答走或留(`holding.basket_weak` · 不设默认走);确认的仓才谈升档与加仓(`holding.positive_events`)。 ④ 炸板不回 · 尾盘开板 · 冲高回落都是读数(减多少由执行官定 · 没有缺省的一半);所属篮子待分流 ⇒ 不加、非前排可减;模型裁定派发确认 ⇒ 必出终态;放量破关键位 → 走;一致看多失效信号 1 条警示、2 条离场。 ⑤ 冲高回落结构的日子(路径预案判定 · 打法表点名)持仓有可卖份额 ⇒ 冲高先卖一部分、回落接回(做T 规则不变)。 ⑥ 灾难止损永远挂、盘中只升不降;收盘价型条款 14:57 前走 `discretion`;没有时间止损(`holding.no_calendar`)。 依据(竞价低开):真单核对 n=N(10-12 起 · 09:35 前发出 · 当天低开):开盘后簇继续走弱的 2 次开盘卖对了,簇回升的 7 次里 6 次收在卖价之上(均 +2.06%),9 次里 7 次「首次反抽卖」比开盘卖好(`docs/audits/RESULT-2026-11-06-relay-exit-k.md` §7 · 样本小,做法的理由是「开盘那一下不知道篮子接下来走不走弱」)。背景(没封板次日 · 只作读数 · 不构成卖的理由):主板约 700 个交易日 · 涨 3% ~ 9% 没封板收在日内高位,次日收盘中位 0.00%、5 日中位 −0.15%,次日最高中位 +1.9% ~ +3.4%(`query_form_base_rate` · 主稿 §4D R2)。
- **DEC 链**:DEC-283 D4 → DEC-287 D-1 / D-7 → DEC-289 P7-2 / P9(止损只收紧)→ DEC-312(线内其它持仓读线状态)→ DEC-314 A-5(撤时间止损)→ DEC-330 B4-②(2026-11-06 用户(略)· 竞价低开不在竞价卖) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::judge_hard_condition`
- **原语**:`CLOSE_CLAUSE_EARLIEST_HHMM`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `sell.one_per_position_day` · 同一仓同一天只执行一条卖出:先到的卖出到价已成交且今日可卖清零 ⇒ 后到的卖出腿不再交裁、不再代卖

- **现行说法**:同一仓同一天只执行一条卖出:先到的那条卖出到价**已成交**(执行官裁卖的指令 `fill_status='filled'` ∨ 没裁机器代卖 `auto_sell.status='filled'`;挂着没成交 · 撤回都不算)**且今日可卖已清到 0** ⇒ 后到的卖出腿(盘中 · 竞价 · 14:48)不再交裁、不再代卖,落一行留痕「已由 #x 处理」(`desk_arrival_pending.status='expired'` ∧ `facts.handled_by`);先到的那条被裁暂不卖 · 只成交一部分 · 可卖读不到 ⇒ 后到的照常交裁、没裁照腿办(与 `desk_act.disaster_arrival_kept` 的「先卖一部分 · 灾难止损到价行不结」同一契约)。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 2 路 B · 行为表 B-8 · 评审 money M1 12-04)
- **执行点**:`src/core/arrival_router.py::handled_by_sell_today` · `src/core/arrival_router.py::defer_card` · `src/core/arrival_router.py::route_card` · `src/core/arrival_router.py::defer_row` · `src/core/arrival_router.py::routed_row_text`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `sentinel.catalyst_disposal` · 哨兵的每条隔夜事实必须落到四选一 + 三格(机器核条数对得上)

- **现行说法**:每条隔夜事实落到四选一(`desk_act(op='catalyst_dispose', task_id='overnight_sentinel', items=[…])`):`pool` 进某本账的候选池 · `watch` 点名盯盘 · `map` 映射到某个板块或簇 · `skip` 写明不做及原因;机器核「落了的条数 = 当晚收到的隔夜事实条数」。 每条带三格:级别 `level`(宏观 `macro` · 产业 `industry` · 公司 `company`)· 新鲜度 `freshness`(首次 `first` · 再确认 `reconfirm`)· 指向的票有没有被资金确认(竞价后机器补)。不是条条能做(收购 / 回购 / 配额类当天多无行情),产业级的那一条往往就是当天最强的对象 —— 筛出来的进开盘提名(`desk.initiative_points`)。 机器清单 = 昨收之后的硬事实(持仓 ∪ 盯盘面 ∪ 打法表候选池)∪ 收件箱政策 / 快讯急件 ∪ 点到这些票的财联社快讯(同票同题多条各自一行)· 每条 `fact_ref`(`hf:` / `inbox:` / `cls:`)· 漏的照收、回执与读口点名(`missing_refs` · 哨兵之后才进清单的另列 `late_refs`)· 竞价后资金确认 = 当天全市场竞价分位口径 · 盘中执行官读正文后可改正负面(`catalyst_polarity` · 留痕)。 庭夜里已裁的硬事实正负面印在清单那一行(谁 · 几点 · 为什么 · `judge.fact_polarity`):落对象时不同意就改,why 写为什么(≥8 字);沿用还是改判都记进那一行的 `prior_ruling`。庭的裁定不算落对象 —— 庭裁过而哨兵没落的照样点名漏了。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/external_map.py::overnight_lines` · `src/fetch/external_map.py::rows` · `src/db/desk_act.py::catalyst_dispose` · `src/db/playbook.py::merge_pool_item` · `src/db/catalyst_disposals.py::dispose` · `src/db/catalyst_disposals.py::build_fact_list` · `src/fetch/readiness_sentinel_job.py::overnight_fact_section` · `src/fetch/readiness_sentinel_job.py::external_map_section`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `sentinel.execution_wrap_only` · 隔夜哨兵:隔夜事实增量 → 每条落到对象 → 修打法表与路径预案(不重裁)

- **现行说法**:隔夜哨兵 = 隔夜事实增量,不重裁:核持仓与各对象前排的隔夜客观事件(公告 · 停牌 · 问询 · 立案 · 交易所异动 · 外盘读数),写进终稿【隔夜事实】段;**每条隔夜事实必须落到对象**(`sentinel.catalyst_disposal` 四选一 + 三格),再据此**修打法表与路径预案**(`desk_act(op='revise_playbook')` · 只改变了的行 · 每处带读数);外盘隔夜大动的那几项读外盘映射底图列出对应板块与成分,隔夜单边重挫进打法表的读数。 硬事实的正负面由你读正文后裁(机器按标题只标可能正面 / 可能负面)。四类白名单否决只作用于持仓的卖出侧预案(`veto_rule` 四类前缀 · 个股自身事实);三禁照旧(不重排序 · 不重赋权重 · 不在白名单外裁量);没有买单可放行或否决。已清仓的票不再有腿可复述(`holding.protection_rolls_daily`)。
- **DEC 链**:DEC-171 → DEC-283 D5 → DEC-287 C-1 / L-5(今日行动面停产)→ DEC-331 N5 瘦身(2026-11-09 · 只补说明 · 三禁不变) → DEC-338(2026-11-23 · 哨兵不再放行 / 否决买单 · 改报隔夜事实增量) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `stop.floor_atr` · 止损下限(A 类底线)· 2 × ATR20 只用来算仓位 · 生效止损 = 执行官写的那条

- **现行说法**:止损下限(A 类底线):`STOP_FLOOR_ATR_K` × ATR20 = **灾难止损宽度的下限**,也是算仓位用的最小宽度 —— 灾难止损宽度 = max(下限宽度, 执行官写的结构止损宽度 + `DISASTER_BELOW_STRUCTURE_ATR` × ATR20 · 半个日波幅),买入的股数上限按这个宽度算(单一取口 `volatility.disaster_width_pct` · 落腿 · 快核 · 执行官试算同一个数);执行官写的结构止损窄于下限照收、不改写(回执印一句「结构止损窄于 2 × ATR · 股数已按灾难止损宽度算」),窄于 1.5 倍日波幅(`desk_act.STOP_ANCHOR_NARROW_ATR`)⇒ 必带一句为什么(`risk.stop_note` · 回执印「这个宽度大约先扫掉几成最终赢家」· 与 `desk.stop_anchor_strong_cost` 同一个门槛)。 ATR20 读不到时宽度按兜底:全市场 k × ATR20 的滚动中位(`stop.atr_fallback_pct` · 近 20 个交易日每日中位再取中位 · 不低于 `STOP_FLOOR_FALLBACK_PCT` 8%)。 成交后机器另挂一条灾难止损腿(价 = 成交价 − 灾难止损宽度 · 永远低于结构止损 · 盘中到价即交执行官 —— 他只能提前卖,不能裁「暂不卖」或「再看几分钟」;窗过机器全清)。夜里持仓剧本的止损棘轮照旧(`holding.night_stop_ratchet`);卖出保护腿豁免。
- **DEC 链**:DEC-193 → DEC-228 ①(只提示)→ DEC-291(四处改写)→ DEC-308 ①(比下限更窄的证伪 / 止损价只作读数) → DEC-338 ④(2026-11-23 · 用户(略)· 下限只算仓位 · 不再改写止损) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-04 · 收尾 A · 必答门槛半句跟上 1.5)
- **执行点**:`src/analytics/structure_price.py::_stop_rows` · `src/analytics/volatility.py::stop_floor_k` · `src/db/desk_act.py::_sizing_stop_width` · `src/fetch/evidence_pack_render.py::build_shortlist` · `src/fetch/evidence_pack_render.py::_band_budget_lines` · `src/fetch/evidence_pack_render.py::render_pack_file` · `src/mcp_servers/trade_plan_tools.py::_stop_with_vol_floor` · `src/mcp_servers/trade_plan_tools.py::build_exit_structure_on_fill` · `src/fetch/member_facts.py::compute_member_rows` · `src/mcp_servers/trade_plan_tools.py::disaster_stop_price` · `src/analytics/volatility.py::disaster_width_pct` · `src/db/desk_quick_review.py::_sizing` · `src/analytics/volatility.py::fallback_pct` · `src/analytics/rolling_thresholds.py::_sample_stop_fallback`
- **原语**:`STOP_FLOOR_ATR_K` · `apply_stop_floor`
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `stop.two_kinds` · 止损两种:灾难止损(盘中到价即走 · 算股数)与结构止损(认收盘或 15 分钟不收回 · 触发减仓或清)

- **现行说法**:**灾难止损**:宽度 = max(`STOP_FLOOR_ATR_K` × ATR20〔约 2 倍日波幅 · 滚动量〕, 结构止损宽度 + `DISASTER_BELOW_STRUCTURE_ATR` × ATR20)—— 永远在结构止损下方至少留半个日波幅(两条腿同价时一碰先响的是灾难腿,结构止损「15 分钟不收回 / 收盘」的口径就轮不到),盘中到价即走(仍先到执行官,但他只能提前卖、不能裁「暂不卖」或「再看几分钟」,窗过机器全清 —— 它是算股数用的那条底);股数按它算(止损价与股数上限同一个取口 `volatility.disaster_width_pct` · 落腿 · 快核 · 执行官试算 `desk_quick_review._sizing` 同一个数)。**结构止损**:这笔买点错了的那个位置(`desk.stop_anchor_strong_cost`),不按盘中一碰算,按「收盘在其下」或「跌破后 15 分钟没收回」认(口径写在 `stop_basis` ∈ `hold_15m` 缺省 / `close` · 写口不收 `touch`:结构止损不按盘中一碰认,一碰就走的是机器挂的灾难止损 · 腿引擎照旧认得 `touch` 给历史腿);触发的动作 = 减到试错仓以下或清,由执行官裁,没裁机器照腿办(腿上写的比例 · 缺省全清)。 **浮盈保护只把结构止损往上抬**(只升不降 · 价已在保护位下方或周期内跌穿过不抬 · 现价读不到本拍不抬、在结构止损腿 `mechanical_checks.lift_skipped` 留痕),不另成一条生效止损、不再有「跌破卖一半」的腿;没有结构止损腿的老仓不另建保护(只出读数 `no_structure_leg`)。 两条都从买入的次一交易日开盘起生效(`desk.stop_one_effective`)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/desk_act.py::five_line_falsification` · `src/mcp_servers/trade_plan_tools.py::build_exit_structure_on_fill` · `src/mcp_servers/trade_plan_tools.py::structure_stop_basis` · `src/mcp_servers/trade_plan_tools.py::disaster_stop_price` · `src/db/trigger_ledger.py::hold_minutes_of` · `src/db/trigger_ledger.py::hold_gate_step` · `src/db/trigger_ledger.py::struct_hold_step` · `src/scheduler/trigger_scan_job.py::_run_trigger_scan` · `src/db/desk_fill.py::unruled_leg_shares` · `src/core/arrival_router.py::arrival_category` · `src/core/exec_card.py::render_stop_basis_label` · `src/db/desk_act.py::disaster_stop_verdict_block` · `src/analytics/volatility.py::disaster_width_pct` · `src/scheduler/trigger_scan_job.py::_is_stop_leg` · `src/scheduler/trigger_scan_job.py::_dispatch_verdict` · `src/scheduler/trigger_scan_job.py::_dispatch_fired` · `src/db/desk_act.py::disaster_arrival_close_problem` · `src/db/desk_act.py::disaster_arrival_kept` · `src/db/desk_act.py::push_directive` · `src/mcp_servers/trade_plan_tools.py::_add_fill_stops` · `src/db/trigger_ledger.py::mark_fired` · `src/fetch/profit_guard.py::_lift_structure_stop`
- **原语**:`STRUCT_HOLD_MAX_GAP_MIN`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `t1.share_based` · T+1 按当日买入份额核

- **现行说法**:A 股当日买入的份额禁卖:按份额核(拟卖股数 > 今日可卖股数才拒 · `sellable_shares_today`);写口(`record_decision` 闸门 7)算不出可卖股数 ⇒ 退回整仓拦,扳机 / 卡片层读失败不拦(卡上照印 T+1 纪律);预案 / 扳机 / 卡片层带 T+1 cooldown。T+0 交收的 ETF(跨境 / 债券 / 商品 / 货币 · `board_rules.etf_settle` 按名认)写口不核 T+1(股票型 ETF 照旧 T+1);作战台指令记成交(`desk_fill._sellable`)用同一判法(这类 ETF 不在 `config/etf_line_map.yaml`、系统现不交易;名字带「现金流」的股票型 ETF 照旧 T+1)。
- **DEC 链**:DEC-074 → DEC-079 P0-10 → DEC-213 §1.1(按份额核)
- **执行点**:`src/mcp_servers/record_decision.py::_validate_t1_enforce` · `src/scheduler/trigger_scan_job.py::t1_sell_quota` · `src/db/desk_fill.py::_sellable` · `src/fetch/object_cards.py::pos_sellable`
- **原语**:`sellable_shares_today`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `tail_confirm.gear_not_switch` · ④ 尾盘确认不看环境档 · 档位只管顺势账的钱

- **现行说法**:环境档 = 顺势账的预算表(顺势账的买入:全部持仓 + 在途买入指令 + 本单 ≤ 档 · `env.gear_system_new_only`),不是任何买法的开关:尾盘确认(`tail_confirm`)与顺势账其余入场类别一样只受这张预算表与程序底线约束;逆向账与事件账不受环境档约束。
- **DEC 链**:2026-10-20 用户拍板 → DEC-332 ③(2026-11-11 · 全部持仓由系统管) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 环境档 = 顺势账的预算表) → DEC-342(2026-12-04 · 收尾 A 说法订正 ·
- **执行点**:—(未登记代码执行点)
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `trigger.sell_down_basis_default` · 卖出下穿腿没声明口径 = 盘中触及即算 · 庭明写收盘才等 14:48

- **现行说法**:卖出侧的下穿腿(持仓止损 · 庭写的条件清仓)没声明 `stop_basis` ⇒ 盘中到价即响(trigger_scan 每分钟采样); 庭在剧本里明写 `stop_basis='close'` 的照收盘口径(14:48 尾盘扳机核 · 盘中只有「最低破这条腿的线 ∧ 跌幅近跌停」的灾难闸响); 买入腿没声明照旧按收盘。卡面「口径未声明」照印兜底口径,不假装是作者选的。
- **DEC 链**:DEC-175 §6.4 / ISSUE-19(b)(未声明默认收盘)→ DEC-328 ①(2026-11-06 用户(略)·「明写收盘照收盘」· 只改卖出侧)
- **执行点**:`src/mcp_servers/trade_plan_tools.py::effective_stop_basis` · `src/scheduler/trigger_scan_job.py::stop_basis_gate` · `src/fetch/close_trigger.py::filter_tail_ledger_legs` · `src/mcp_servers/trade_plan_tools.py::build_exit_structure_on_fill` · `src/mcp_servers/trade_plan_tools.py::_carry_over_protection_legs`
- **原语**:`SELL_DOWN_STOP_BASIS_DEFAULT`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

## 研究与线

> 研判场 / 方向图 / 线状态 / 尺度 / 点火触发器 / 知识库

### `board.first_class_object` · 板块是一等对象:强度榜前列的板块有自己的卡、成员与读数(不靠涨停)

- **现行说法**:板块对象集 = 板块强度榜前 `BOARD_CARD_TOP_N`(8)名 ∪ 跨日强势前 8(5 / 20 日成分等权涨幅都在全部板块前 10%)∪ 打法表候选池 / 用户提示点名的板块 ∪ 当天成立过的;集合里的板块有自己的卡(`query_object_card(kind='board')`)、成员(对象成员 = 全部成分,成员表展示按强度的前排 15)、读数(上涨占比 · 成员涨幅中位 · 行业 ETF 强弱与放量 · 竞价榜名次)与事件(板块起 · 翻转);它的前排进盯盘面,它可以作买入第 ① 行所认的对象(`desk.who_is_pushing`)。 依据:11-26 贵金属 09:28 行业榜第 1(+2.5% · 14 涨 0 跌),因为没有涨停成员 10:30 才成线,认出时那只票已经封板。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/fetch/line_facts.py::compute_line_rows_ex` · `src/fetch/board_objects.py::board_objects` · `src/fetch/board_objects.py::cross_day_strong` · `src/fetch/board_objects.py::all_constituents` · `src/fetch/cross_day_readings.py::build_board_cross_day`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-03

### `cluster.core_pool` · 簇的核心池不只收涨停的:龙头 · 前排 · 中军(弹性与补涨是进池标签,不是角色)

- **现行说法**:成员表角色闭集(`member_facts.machine_roles`)= `leader` 龙头 · `front` 前排(线内强度前 30% 且 ≥ 线中位 · 封没封都行)· `core` 中军(成交额前 2 · 不论强弱)· 跟风(弱于线中位)· `unknown`;弹性改读数 `elastic_tags`(只印 · 不排序);补涨是入场类别不是角色。核心池角色(写口 `pool_add` 收的闭集 · 与成员表同一套)= `leader` 龙头(高度)· `front` 前排 · `core` 中军(没封板的成员里成交额靠前);机器初归另带两种**进池标签**(只说为什么进池 · 不是角色 · 成员表不出):`elastic`(所属板块当天涨幅靠前的 20 厘米与小市值票)· `catch_up`(与簇龙头近 20 日同涨跌最紧)。机器初归 = 涨停原因成员 ∪ 所属板块里当天涨幅靠前或与簇龙头近 20 日同涨跌最紧的若干只;研判场与执行官可增删(改写三规矩)。 ⇒ 对象一成形,池里就有买得到的票(N 黄金线 N:N 成形时线里只有两只封死的,某股 · 山东黄金不在线里)。核心池成员每拍进成员表、算形态与可买性、进盯盘面。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/db/theme_cluster.py::refresh_machine_pool` · `src/fetch/member_facts.py::machine_roles`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `cluster.theme_cluster` · 题材簇:机器每晚提议哪几条原因词线是同一件事 · 研判场逐个认 · 认下的有效 3 个交易日

- **现行说法**:机器每晚按三样提议「哪几条原因词线是同一件事」:原因词共现 · 成员重合 · 近 20 日一起涨跌的程度(滚动 · 短窗长窗并排);研判场逐个认(`record_cluster_ruling`:并 / 拆 / 改名 / 不认)。成员重合度 = 两条线的涨停 / 炸板原因原文里同时出现两条线词的票数 ÷ 两条线原文票数的较小者(近 5 个数据日 · 归属之前 · 不用概念成分交集);回执写候选对数 · 过各门的对数 · 写入几行,0 行写「0 提议 · 最紧的一样是 X」。认下的簇有效到认定日(服务日)起第 3 个交易日收盘 · 一条线也可以认成簇(给它核心池),没重认即过期、回到机器提议(沿用标签 3 日过期)。执行官盘中可增删簇的成员线与核心池(改写三规矩 · `desk.home_line_override`)。 簇有自己的卡(`query_object_card(kind='cluster')`)、状态(`phase.line_state`)、核心池(`cluster.core_pool`)与两张榜上的名次。手写词族表不再作为并线的依据(走死件提议)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/db/theme_cluster.py::record_cluster_ruling` · `src/fetch/cluster_proposals.py::propose` · `src/fetch/cluster_proposals.py::raw_overlap` · `src/fetch/cluster_proposals.py::status_line`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-03

### `direction.attack_unit` · 主攻单位 = 缝合主线 · 研究链是纵深 · 先买谁由执行官当场定

- **现行说法**:主攻单位 = 跨日缝合的在场市场主线(主线页题材行 · 题材号跨日不变即缝合);研究链是纵深,各带它和这条线的关系(`direction.relation`); 明日主攻 0~3 条(允许本夜无主攻 + 写哪条读数翻转就有);所属市场线被裁定派发确认 ⇒ 不列主攻(待分流的可以列 · 写清分流方向的读数);研究层退役不挡短线主攻(`direction.retired_not_block_attack`); 方向内最强票每链必答(研判场写);先买谁、买谁由执行官白天当场定(`desk.full_discretion` · 按本票筹码与资金意图 · DEC-303);「明日主攻」是研判场写在线卡判断栏里的一个标记(明天的主战场 · 是判断不是授权 · 次日照样结算)。
- **DEC 链**:DEC-218 D8 → DEC-238 ② → DEC-289 P2 / P3 → DEC-300 A-6 → DEC-301 A1 → DEC-307 → DEC-313 A-4 → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 12 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `direction.dominant_force_label` · dominant_force 是方向级描述标签 · 不是闸

- **现行说法**:`dominant_force`(logic / sentiment)是方向级描述标签(判错比不判更坏 · 拿不准维持并写分歧),不是闸 —— 买入的闸分四档(`gates.buy_hard_three`)。
- **DEC 链**:DEC-202 / DEC-204 → DEC-287 E-1 → DEC-289 P6(买入硬闸三道) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `direction.dominant_segment` · 研判场答主导环节 + 双轴生命周期 + 钱往哪迁(显示态不是闸)

- **现行说法**:研判场每链答主导环节 + 环节生命周期(情绪 × 趋势双轴 · 5~20 日 · 只对不同意机器的说 · 成员 <5 只不出环节态)+ 钱往哪迁(相对强弱换位 ≠ 资金流入); 显示态是描述标签不是闸;主导环节写进这条线线卡的角色栏(`roles`);主导环节在 ebb 的研究链不挂进主攻线作纵深(tier 留 watch)。
- **DEC 链**:DEC-289 P1 → DEC-292 → DEC-311 ③ → DEC-312(W5 环节退潮下限) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `direction.four_prices` · 研究四价拆两层(腿触发价 / 研究目标)

- **现行说法**:甜点 / 确认 = 腿触发价(20:03 机器兜底 `mechanical` · 结构变了才由研判场覆盖 `research`);目标 / 离场 = 研究目标(机器三源 `target_price_sources` 选一 · 低于现价标 `below_price`); `exit_price` = 上方离场价、不是止损;研究四价归研判场,交易价按锚分工。
- **DEC 链**:DEC-173 → DEC-263 E1 → DEC-289 P9
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `direction.relation` · 方向答它和市场线的关系(不判段位)· 所属线派发确认 ⇒ 不列主攻(待分流可以列)

- **现行说法**:方向一级不判主力周期段;方向答它和市场线的关系 —— `record_active_direction(line_relations=[{cluster_id, relation ∈ lead 先手 / resonate 共振 / follow 跟随补涨 / detached 脱节 / independent 独立行情 / no_line 无市场线, basis=[≥1 条日尺度读数 · 同一行带来源标]}])`, 跨多条线分行写;线的状态看线(生命周期 + 线状态),环节的早晚写在环节上,票的段位写在票上。 所属市场线被裁定派发确认 ⇒ 不列主攻(待分流的可以列 · 写清分流方向的读数);观察腿按每只关键票所属市场线是否派发确认剔除,不再按方向级段位整条不挂。
- **DEC 链**:DEC-313(2026-10-29 · 用户 Q1(略)) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:`src/db/active_directions.py::prepare_line_relations` · `src/fetch/ignition_watch_materialize.py::run_ignition_watch_materialize`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `direction.retired_not_block_attack` · 研究方向 retired 只撤研究来源的预案 · 不挡短线主攻

- **现行说法**:研究方向 retired = 研究论点死,不挡短线:DEC-338 起夜里不再出买入预案(原来「只撤研究来源的预案、别的来源的短线单不撤」那套撤单机器已随买单退场、执行点已清空),执行官白天按盘面认线、每笔写五行,买不买与研究方向是否 retired 无关;研究方向的观察腿随方向 retired 照旧停。
- **DEC 链**:DEC-289 P2(2026-10-16 · 研究层退役不挡短线主攻)· 规则时效审计 T3 C-4 补执行点(2026-10-29)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `direction.three_states` · 方向三态 active / parked / retired(只有 retired = 论点死)

- **现行说法**:方向三态:`retired` = 论点死(逻辑证伪 · `time_stop_date` 到期 · `retire_review_due`〔ebb_tail 连续 10 个新鲜交易日〕);`parked` = 排序截断第 11 名起 / R7 软退役(资金面为负 ≠ 论点死); parked 全保留、不进点火榜 / 候选面,点火当晚由研判场复位;只有 `retired` 撤研究来源的预案(`direction.retired_not_block_attack`)。
- **DEC 链**:DEC-218 D8 → #424(0227 三态)→ DEC-242(簇不立方向)→ DEC-279 ①(日清复位)→ DEC-289 P7-7(R7 写 parked)→ DEC-313 A-3(D8 只数新鲜日)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `direction.tier_by_mainline_review` · tier 只由每晚研判场写 · 周锚轻会不写 main

- **现行说法**:`tier` 只由每晚研判场写:main = 明日主攻线挂的研究链(纵深)· watch = 照常维护不上桌;周锚轻会写 main 拒收(它只出「研究面排序前三」)。
- **DEC 链**:DEC-218 D8 → DEC-289 P2 + 2026-10-18 施工补记
- **执行点**:`src/db/active_directions.py::upsert_active_direction`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `icr.weekly_anchor_light` · 周锚轻会只做四件独有事 · 不写 tier、不定主攻

- **现行说法**:周锚轻会(`industry_chain_research`)只做四件独有事:无锚全市场扫 + R6 表(新题材立项的第二道网)· 全三态排序截断(前 10 active · 第 11 起 parked · 距点火只印不当排序键)· 预判下周 + 上周打分 · 软退役 / 覆盖债核漏;逐链深研交夜链重研位;不写 tier、不定主攻;周锚日 = 含周日休市段的复市前一天。
- **DEC 链**:DEC-218 D8 → DEC-287 C′-1 → DEC-289 P2 / P7-7 → DEC-290 A-5(周日 → 周锚日)→ 2026-10-23 用户(略)
- **执行点**:—(未登记代码执行点)
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `ignition.watch_leg_advisory` · 点火触发器 / 观察腿只产 advisory · 按所属市场线派发确认剔除

- **现行说法**:点火 = 时点 + 位置,距点火按本轮首次点火计;直挂 `armed_triggers` 只产 advisory 观察腿(executable 只经预案 · DEC-211);观察腿开火 ⇒ 叫醒事件 `research_ignition` 叫醒执行官(不是指令 · 买不买按五行当场判);到价记「已到达」、不抬价,庭当晚写这只票的票卡判断栏或给观察 / 否即清除,庭 reject 过的不挂; 观察腿按每只关键票所属市场线是否派发确认剔除(不再按方向段位整条不挂);寿命 ≤5 个交易日。
- **DEC 链**:DEC-211 → DEC-212 → DEC-228 ② → DEC-229 ② → DEC-234 → DEC-257 ④ → DEC-262 C4 → DEC-313 A-4 → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/db/active_directions.py::ignition_watch_legs`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `judge.fact_polarity` · 硬事实的正负面:机器按标题初判,庭 / 哨兵 / 执行官读正文后裁,谁最后裁谁算(每次改裁留痕)

- **现行说法**:机器按标题只标「可能正面 / 可能负面」(`hard_facts.polarity` · 隔夜事实清单 `polarity_hint`);正负面由模型读正文后裁,三个裁的人:**庭**夜里核硬事实时,核过哪条就裁哪条(`desk_act(op='fact_polarity', task_id='daily_council', items=[{fact_ref: 'hf:<硬事实 id>', polarity ∈ positive / negative / neutral, why}])` · 从庭日之后第一个交易日起算数 · 只裁正负面,不落对象)· **哨兵**落对象时裁(`catalyst_dispose` 每条的 `polarity`)· **执行官**盘中改裁(今天已落对象的用落对象号 `catalyst_polarity`,没有落对象的用 `fact_polarity`)。 谁最后裁谁算;读正负面只有一个读口 `book_basis.model_polarity_of`(事件账核对 `check_hard_fact` · 展示面「模型裁定」一格 · 哨兵预核包都读它),读不到如实报读不到、不退回机器初判。`fact_ref` 必须是硬事实表里查得到的一行;`why` 一句为什么(≥8 字 · 带来源标签);同一写方同值重写不另起一行。 每次改裁留痕(谁 · 何时 · 从什么改成什么 · 为什么):庭与执行官的裁定一次一行、带改之前的那一条(没人裁过 = 机器初判)· 哨兵落对象时这条已有庭 / 执行官的裁定 ⇒ 沿用还是改判都记在那一行(改判 why ≥8 字写为什么)· 执行官改落对象记在它的改写记录里(改之前是庭的裁定照记)。庭的裁定不算落对象:哨兵漏的 / 晚到的照样点名。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)· 用户 2026-11-27 当场拍板给庭开写口
- **执行点**:`src/core/book_basis.py::model_polarity_of` · `src/db/catalyst_disposals.py::rule_fact_polarity` · `src/db/catalyst_disposals.py::_prior_rulings` · `src/db/catalyst_disposals.py::rejudge_polarity` · `src/db/desk_act.py::fact_polarity` · `src/fetch/readiness_sentinel_job.py::overnight_fact_section` · `src/fetch/readiness_sentinel_job.py::_ruled_cell`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-27

### `judge.machine_initial_model_final` · 机器与模型的分工五层:事实 · 初判归机器,判断归模型,核对与记分归机器,底线归程序

- **现行说法**:五层各管各的:① **事实 —— 机器**(可重复算出同一个数的:封板家数 · 涨跌幅 · 成交额 · 价到没到 · 公告原文 · 成交记账;模型不改事实,只能指出「这个数取错了」并登记)② **初判 —— 机器**(按固定方法给的分类:票归哪个对象 · 线 / 簇的状态 · 龙头 · 角色 · 资金画像 · 形态成没成立 · 市场状态标签;一律标「机器初判」,带依据读数与「这把尺最近准不准」)③ **判断 —— 模型**(采纳或改写初判 · 定簇的边界与合并 · 定状态 · 写打法表与预判 · 选票 · 买卖 · 论点)④ **核对与记分 —— 机器**(模型引的每个数是不是事实 · 每次改写留痕 · 次日给机器初判与模型改写各记一次对错)⑤ **底线 —— 程序**(模型改不了,也不由滚动校准改)。 改写对错的裁判:状态格 = 改写那一拍对象成员之后 1 日(主判)与 3 日相对中证1000 的等权涨跌(`score.four_scorecards` ② · `scorecards.state_right_by_excess`)。 改写三规矩见 `desk.home_line_override`(写口 `record_line_ruling` · 三选一项:归属 / 状态 / 角色 · 簇 `record_cluster_ruling`)。哪一类里模型的改写长期不如机器初判、或者反过来,都印在每日对账里;要不要因此改规矩或改机器的方法由用户看了定,系统不自动收紧。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 C)
- **执行点**:`src/db/line_ruling.py::record_rulings` · `src/fetch/line_facts.py::rejudge_scan` · `src/db/line_state_ruling.py::record_state_ruling` · `src/db/line_state_ruling.py::scan_rejudge_triggers` · `src/db/desk_floors.py::object_state` · `src/db/fact_disputes.py::record` · `src/db/line_state_ruling.py::check_object_evidence` · `src/fetch/object_wakes.py::rejudge_wakes` · `src/fetch/object_wakes.py::initial_state_wakes` · `src/fetch/scorecards_cards.py::judge_rulings` · `src/fetch/scorecards_cards.py::_judge_state_rows` · `src/fetch/scorecards_cards.py::state_after_facts` · `src/analytics/scorecards.py::state_right_by_excess`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `kb.research_asset_only` · 知识库与 60 个十倍案例 = 研究层资产 · 不进票级段位与买卖

- **现行说法**:知识库(7 类 + 60 个真十倍股案例)是研究层资产:只给方向图、立项与点火触发器作研究类比,不进票级段位与买卖、不是下注口径; KB 必引只在夜链裁决段(庭 / 周会 · `_KB_REQUIRED_TASKS`),在庭上引 KB 是系统教训 / 研究类比、不作下注依据。
- **DEC 链**:DEC-283 K4 → DEC-287 KB 回收 / E-5 ② → DEC-314 A-6(「夜链研究层」改称「夜链裁决段」)
- **执行点**:—(未登记代码执行点)
- **退役说法** 5 句 · **退役句式** 1 条 · **复审**:2026-10-29

### `label.as_of_expiry` · 方向 / 环节标签带判断日期 · 3 个交易日没重判 ⇒ 过期(只印 · 不进规则)

- **现行说法**:方向 / 环节标签带判断日期(关系 `relations_as_of` · 研究生命周期 `lifecycle_as_of` · 写口自动记数据日), `LABEL_STALE_TD` = 3 个交易日没重判 ⇒ 过期:读方印「过期 · 未重判」,过期标签不参与任何规则 (D8「ebb_tail 连续 10 交易日」只数新鲜日 · 过期日不计也不断)。
- **DEC 链**:DEC-313(2026-10-29 · 用户 Q2(略))
- **执行点**:`src/core/stage_words.py::label_expired` · `src/fetch/direction_snapshot.py::stage_streaks` · `src/fetch/direction_snapshot.py::run_direction_snapshot`
- **原语**:`LABEL_STALE_TD`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `line.leader_judged_branch` · 线龙头由研判场裁(只作读数)· 主导环节写在线卡角色栏

- **现行说法**:龙头与线内角色 = 机器初认(板高 → 首封 → 封单 / 流通)+ 模型裁定:研判场线席裁线龙头(`record_line_leader` · 须是那天归本线的真涨停、板数 ≥ 最高板 − 1)与核心池角色(`cluster.core_pool`),执行官盘中可改(引 ≥2 条读数); 龙头是读数与环节点名,**不进闸**(状态看 `phase.line_state`);研判场全景席做前提自审。
- **DEC 链**:DEC-311(2026-10-28 用户(略))· DEC-312(同日 · 断板分支与「断板当天粘住」撤销 · 龙头裁定不再进闸) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/db/line_leader_ruling.py::record_line_leader` · `src/fetch/direction_phase_leg_guard.py::line_leaders` · `src/db/line_state_ruling.py::record_role_ruling`
- **退役说法** 12 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `line.one_stock_one_source` · 一票一源 —— 一只票只归一条线(市场把它当什么标的交易)· 机器按说法认 · 待裁由研判场裁 · 裁了就是全系统的标准

- **现行说法**:一只票短期只有一个来源(钱推它的那条线)· 全系统(主线页龙头 · 预裁 · 写口 · 夜闸 · 次日快核 · 同线上限 · 盘中线脉搏 / 涨停快照 · 执行官线内额度)读同一份: 机器按「市场说它为什么动」的落库说法认 —— 模型裁定 > 涨停 / 炸板原因 > 板块异动快讯(自家快讯 / 公告只作旁证 · 单独不定线 · DEC-310)(近 10 个数据日 · 截至数据日 15:00 · 最新一场的说法定线 · 只有涨停原因与「个股行情」裁定挡住更旧的说法)→ 主驱动 → 都没有 = 无线;可归的线 = 主线页的线 ∪ 当天强概念;挂名(概念成员)不是来源。 拿不准的(只有快讯 · 只有自家消息〔机器判无线〕· 原因靠后面的词或成员共同写的词定的 · 同一场说法打架 · 与之前的裁定不一致)标待裁,研判场市场主线席第 7 格逐只裁(`record_line_ruling`); 候选面里机器「未入线」、但来源含主线页成员 / 龙头留席 / 大涨不封板且当日涨幅 ≥N,或当天主驱动已对上页上某条线的票,也列待裁(待裁原因以「市场在交易 · 机器没认出」打头 · 只改去向不改归属 · 当天主驱动只决定交不交人裁 · DEC-333),其余未入线不进待裁; 裁了就是标准、往后照用到市场给出更新的说法;盘中只多今天的新说法、当日只升不跳,模型裁定过的票当天不被机器换线、裁定管到被改或新硬事实出现(`desk.home_line_override`),夜里与盘中读同一份归属;开盘段原因还没出的封板票按昨夜那份认线(卡面标「原因未出 · 按昨夜归属」);涨停池首个原因词同一写法 ≥ `MIN_TOKEN_CLUSTER` 家 ⇒ 词簇;首个原因词前两字相同 ≥ `TEMP_CLUSTER_MIN_UP` 家且写法 ≥2 种 ⇒ 盘中临时簇 `reason:<组内共同前缀>`(泛前缀 / 已有线名的半截 / 同一词族等不成簇 · 排除项见 `intraday_limit_watch.temp_reason_clusters`)—— 两者都进线脉搏新线判定,簇内成员只是候选,谁真归它仍按本条认(DEC-331 · #1157)。没有涨停 / 炸板原因、没有裁定、没有快讯,主驱动也对不上页上的线 ⇒ 机器初判归它的主驱动板块 `board:<板块名>`(回归样本 ≥20 日 · 主驱动那一行不旧于约 3 个交易日)。
- **DEC 链**:DEC-306 · DEC-310 → DEC-331(2026-11-09 · 原因未出按昨夜归属 · 盘中临时簇)→ DEC-333(2026-11-11 · 候选面未入线的一部分改列待裁)· 原拍板(2026-10-26 用户(略)「市场把这个票当作什么标的在交易 · 机械判断不出来就让 AI 模型判断作为标准」「强势票或者其他研究的票是不是也要提前分清楚」) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/fetch/home_line.py::home_of` · `src/fetch/home_line.py::load_homes` · `src/db/line_ruling.py::record_line_ruling` · `src/fetch/line_attribution.py::build_sheet` · `src/fetch/line_attribution.py::unlined_review` · `src/fetch/intraday_limit_watch.py::home_now` · `src/fetch/intraday_limit_watch.py::temp_reason_clusters` · `src/fetch/intraday_limit_watch.py::night_home` · `src/fetch/home_line.py::driver_board_home`
- **原语**:`unlined_review` · `UNLINED_REVIEW_MIN_DAY_PCT`
- **退役说法** 8 句 · **退役句式** 0 条 · **复审**:2026-12-03

### `line.same_line_max` · 同一线最多 SAME_LINE_MAX 只(只认机器一个判法)

- **现行说法**:同一线 = 同一机器线 key(归属线 ∪ 同日同线簇〔只数归属成员 · 挂名空壳行不搭桥〕∪ 主驱动 · 线键指组里成员归属最多的那个簇)∨ 扣中证1000 后走势直接相关 ≥0.6(逐对 · 不传递);归属线 = 一票一源认出的那一条(DEC-306);对每一笔新开买入核(快核键 `same_line`):对象取指令第 ① 行认的对象与此刻归属线(`home_line.homes_asof` · 执行官当天改的归属当下生效 · `desk.home_line_override`),数这个对象上的持仓 + 在途买入指令 + 今日已买,已有 `SAME_LINE_MAX` 只 ⇒ 拒;加仓不数;行业 ETF 没有涨停原因,按 `config/etf_line_map.yaml` 归映射线、同样计入同线上限(`desk_act.etf_rekey`)。 题材簇认下之后(`cluster.theme_cluster`),归属线在一个有效题材簇里 ⇒ 簇内各成员线合并成一个对象计数(`desk_floors.same_line_codes` 返回的对象键是簇键 `cluster:…` · 回执记一句「按题材簇合并」;簇读不到 ⇒ 按线各算各的并记一句 · 不拦);同一对象 = 指令第 ① 行认的对象(题材簇 / 板块 / 原因词线 · 原因词线在有效题材簇里 ⇒ 簇内成员线并成一个);其它票(持仓 + 在途 + 今日已买)按各自最近一张五行买入的第 ① 行认(持仓只认本持仓周期)· 没有五行买入 / 单票事件 ⇒ 它此刻的归属线(ETF 按映射表)。**按并集认**:本票的键 = {第 ① 行认的对象 · 此刻归属线(线键归到簇)},别的持仓的键 = {它买入时第 ① 行认的 · 此刻所在题材簇 · ETF 归属},两边任一相同即同一对象(与快核 `object_state_strict` 同一取法 · 换个对象认绕不开)。
- **DEC 链**:DEC-287 C-1(2026-10-14)· DEC-289 P2 / P3 · DEC-301 A1(2026-10-22 · 两道检查合一 · 加扣大盘后走势逐对同线) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/db/line_key.py::same_line_peers` · `src/db/battle_plan.py::record_battle_plan_impl` · `src/db/desk_act.py::desk_buy_checks` · `src/db/desk_floors.py::same_line_codes` · `src/core/quick_check.py::quick_check` · `src/db/theme_cluster.py::cluster_of_line` · `src/db/desk_floors.py::_same_object_key`
- **原语**:`SAME_LINE_MAX`
- **退役说法** 7 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `line.theme_is_the_line` · 认知对象四层:题材簇 · 板块 · 跷跷板对 · 单票事件(原因词线是簇的成员线)

- **现行说法**:认知对象四层:① **题材簇** `cluster:<簇码>`(同一件事的几条原因词线并成一个 · `cluster.theme_cluster` · 成员 = 核心池 ∪ 机器按原因词现归的)② **板块** `board:<板块>`(行业 / 概念强度榜前列 · 不靠涨停 · `board.first_class_object`)③ **跷跷板对**(滚动算出的反向与同向关系 · `seesaw.rolling_pairs`)④ **单票事件** `event:<记录 id>`(公告 / 新闻 / 异动首日 · 不要求有线)。 原因词线 `reason:<题材词>`(市场自己的话 · 词族归一 · 簇号跟题材走、跨日不变)是簇的成员线:没被并进任何簇的原因词线自己就是一个对象。 主线页一行 = 一个题材当天的样子(家数 / 炸板 / 最高板 / 龙头 / 第几天 / 峰值 / 昨停溢价全按归属这个题材的票算);同花顺概念板块作别名与包装,也是板块对象的来源;主驱动 / 概念指数 / 资金流是读数与兜底证据。
- **DEC 链**:DEC-307(2026-10-26 夜用户(略)「还有市场交易给他按照什么题材」「都按照推荐定吧,执行的施工想全影响面 … 不要有遗漏」) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/market_theme.py::theme_key_of_row` · `src/fetch/market_mainline_daily.py::_theme_rows` · `src/fetch/direction_phase_leg_guard.py::compute_split_states`
- **退役说法** 10 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `line.to_stock_default` · 线状态翻成票级默认段只是背景 · 依据句写明来源线与日期

- **现行说法**:预裁机械默认段由所属线的生命周期 / 线状态翻成,只是背景:依据句写明来源线与日期(「线级默认(来源 #492 机器人 @10-28 …)」), 判票级段位(执行官五行第 ② 行 · 持仓法庭每仓)用本票读数确认或推翻。
- **DEC 链**:DEC-313(2026-10-29) → DEC-338(2026-11-23)
- **执行点**:`src/fetch/court_prerank.py::line_source_tail` · `src/mcp_servers/record_decision.py::_gate_prerank_soft_ratchet`
- **退役说法** 22 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `mainline.baseline_check_by_trigger` · 研究普通位每晚只核增量 + kill + 四价 · 底稿其余五项按触发做 + 底稿龄轮转全项

- **现行说法**:研究方向普通位每晚做增量(资金与雷达 · 龙头与成员 · 证据增量)+ kill 条款逐条 + 四价对账(三答 · 便签 · 轮出照旧);深研底稿另五项按触发做、一项不删: 卡点 / 皇冠明珠 ← 卡点环节结构事件或 kill 被触碰 · 架构四问 ← 链结构变或技术代际事件 · 共识差 ← 共识修订拐点 / 研报密度突变 / 业绩披露 · EPS 双栏与弹性 ← 业绩披露 / 一致预期修正 / 越目标或破离场 · lead-lag 与并列板块 ← 雷达翻转 / 主导环节换位 / 关系改判; 底稿龄 ≥ `FULL_CHECK_TD` 个交易日、之后还没做过全项的链当晚做全项(`scripts/chain_baseline_ages.py`「今晚全项」列 · 一周一次),超 `STALE_TD` 照旧走重研位; 分链文件写一行 `BASELINE_CHECK:` 记今晚做了哪几项、因为什么触发。
- **DEC 链**:DEC-279 ⑧(2026-10-11 方案 1 · 底稿 + 逐项核对)→ DEC-330 B7(2026-11-06 · 用户(略))
- **执行点**:`scripts/chain_baseline_ages.py::full_check_due`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `mainline.line_seats` · 研判场线卡 · 主线页前十与升温线各一席 · 全景席 · 归属席

- **现行说法**:研判场按对象开席:**线席**盖强度榜与容量榜各前几名与升温线(`rank.two_boards` · 排席跑 `scripts/night_chain/line_seats.py`,席位以脚本打印的 `LINE_SEATS:` 为准),每席写这个对象的线卡判断栏(`record_card_judgement(kind='line')`):明天怎样算强、怎样算坏(机器可判的条件句 · `strong_if` / `weak_if` · 坏条件是复核点 · 到了重看一遍、不自动离场 · `night.review_point`)· 核心池角色(`cluster.core_pool` · 龙头 / 前排 / 中军 · 含不涨停的中军 · 弹性只是读数)· 一条最强反方(`counter`)· 是不是明日主攻(`attack` · 判断不是授权)· **状态裁定**(同意或改写机器初判 · 改写引 ≥2 条读数 · 机器初判为待分流 / 派发确认的对象照开席、必答这一格)· 这个对象进哪本账的候选池、偏好的买法与买在哪一刻。 **全景席**一席答跨对象的事:十维读数与市场状态句(`state.two_layer`)→ 打法表第一版与明日路径预案(`playbook.table`)· 簇认定(机器提议逐个认:并 / 拆 / 改名 / 不认 · `cluster.theme_cluster`)· 钱往哪迁(读跷跷板对 · `seesaw.rolling_pairs`)· 逆向与事件两本账的候选池 · 没开线席的对象一行六格 · 上一夜结算(线卡 · 打法表逐行 · 预判 · 改写 · 提名)与自审 · 当晚新增的重大事件(`record_event_calendar`)· 「在视野里没人答」名单;认为没开席的对象明天可能最强 ⇒ 写 `LINE_SEAT_REQUEST:`,主会话当晚补派。 **归属席**一席做归属裁定与核心池增删(`record_line_ruling` · `record_cluster_ruling`)。线龙头照旧走 `record_line_leader`。
- **DEC 链**:DEC-233 / DEC-234(市场主线席每晚必开)→ DEC-306(第 7 格归属)→ DEC-311(第 8 格线龙头)→ DEC-330 B7(2026-11-06 · 用户(略))→ DEC-331 N2(2026-11-09 · 用户(略)· 入席来源五源 · 线判断三值)→ 2026-11-12 用户当场拍板(线判断(略)= 庭跳过本线线级最强票的依据) → DEC-338(2026-11-23 · 线席盖到主线页前十与升温线 · 冒头名单与线级最强票退场) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`scripts/night_chain/line_seats.py::pick_line_seats` · `src/db/line_leader_ruling.py::record_line_leader` · `scripts/night_chain/line_seats.py::board_seats`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `mainline.review_scope` · 研判场零裁决权 · 写口出口限定 · 每链必答

- **现行说法**:研判场零裁决权(不出买卖 · 不武装腿);写口出口限定(方向图 · 四价 · 便签 · 归属 / 状态 / 龙头裁定 · 簇认定与核心池 · 线卡 · 打法表块 · 市场状态句 · 日清三件)。 每晚交六样:十维读数的解读 → **打法表第一版** → **明日路径预案** → **簇的认定与状态裁定** → **三本账的候选池**(对象,不是买单)→ 钱往哪迁。每链必答 主导环节 + 生命周期 + 钱往哪迁 + 和市场线的关系 + 方向内最强票。 市场主线席每晚必开、按对象拆成线席 / 全景席 / 归属席三类(`mainline.line_seats`);研究方向普通位每晚只做增量 + kill + 四价,底稿其余五项按触发做(`mainline.baseline_check_by_trigger`);缩手对称证据门照旧;关系改判走软棘轮。
- **DEC 链**:DEC-218 → DEC-228 ③ → DEC-233 / DEC-234(市场主线席)→ DEC-279 → DEC-287 C-4 → DEC-289 P1 → DEC-306(第 7 格归属)→ DEC-311(第 8 格)→ DEC-313 → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `mainline.strongest_pick_kinds` · 最强票分三类 · 研究方向席最强票照印 · 照结算 · 庭自己挑

- **现行说法**:`STRONGEST_PICK:` 行首段认类:`main:<簇 id>` = 明日主攻线的最强票(主会话在终稿把该线线席那几行改前缀)· `line:<簇 id>` = 线席的最强票 · `<direction_key>` = 研究方向席的最强票; 庭给线级两类(`main` / `line` · `LINE_PICK_KINDS`)写一句论点与复核点(`court.hard_fact_and_thesis`);研究方向席的最强票照印(终稿最强票块 · 首屏②)、 照结算(机器账按对同链其余 key_stocks · `tag='research'`)、庭自己挑(要看它照走许可面:点火榜 / 回踩窗)。
- **DEC 链**:DEC-218 D6 → DEC-287 C-4 / C-2 → DEC-327 A-2 → DEC-330 B1(2026-11-06 · 用户(略)) → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/feishu/headline.py::strongest_pick_kind` · `src/fetch/research_call_ledger.py::calls_from_mainline`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `market.mainline_degree` · 主线度只作读数:题材对象的宽度 · 涨停家数 · 前三 · 名次留存 · 最宽那条连续在前三天数 · 三档(不进榜排序 · 不改闸不改上限)

- **现行说法**:主线度只作读数:题材对象(簇 · 没入簇的原因词线 · 成员 >250 与属性概念不排)的宽度(成员里当日涨幅过线家数 · 含涨停)· 涨停家数 · 前三 · 名次留存 · 最宽那条连续在前三天数 · 三档(滚动门槛 · 起步 15 / 8 · `market.mainline_width_wide` / `market.mainline_width_rotating` · `meta.rolling_thresholds`)· 板块趋势度另算;不进两张榜排序、不当打法表行轴、不改闸不改上限。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 1 路 A · 行为表 A1)
- **执行点**:`src/analytics/mainline_degree.py::degree_from` · `src/analytics/mainline_degree.py::tier_of` · `src/analytics/mainline_degree.py::compute_degree` · `src/analytics/mainline_degree.py::tick_hook` · `src/analytics/mainline_degree.py::build_close` · `src/analytics/mainline_degree.py::multiweek` · `src/fetch/line_facts.py::width_readings` · `src/fetch/game_state.py::sellside_readings`
- **原语**:`degree_from` · `tier_of`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-03

### `radar.state_names_match_flow` · 轮动雷达五态名与资金方向一致

- **现行说法**:**五态名与资金方向一致(DEC-301 A4 · 2026-10-22 起)**:`ignite` / `inflow` = 20 日净额 > 0 ∧ 当日横截面分位 ≥ 0.8(`ignite` 另有「匹配涨停 ≥6」一路);z 比板块自身历史好而 20 日仍净流出的叫 `narrowing`(流出收窄 · 不是资金涌入);规模档 micro / small 读数打折;跨板块比强弱用 `z_pctile_today` 不用裸 z。
- **DEC 链**:DEC-301 A4(2026-10-22 用户(略)· 取代 DEC-204「四态名不等于资金方向 · 先看净额」的读法警告)
- **执行点**:`src/fetch/sector_state.py::_classify`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `rank.two_boards` · 对象怎么排名:强度榜与容量榜两张(被硬闸拦的不占名额)

- **现行说法**:两张榜(对象 = 簇 ∪ 板块 ∪ 没入簇的原因词线 · 都滚动):**强度榜**入榜要活跃成员(当日有成交且涨幅 >0)≥ `rank.strength_min_active`(起步 3 · 下限夹 3 · 读不到的不拦、排后标读数缺);线 / 簇一张、板块一张各排各的 —— 线 / 簇:封板占比 → 成员涨幅中位 → 上涨占比 → 近 10 日峰值;板块:成员涨幅中位 → 上涨占比 → 近 10 日峰值;**容量榜** = 封板家数 · 成交额 · 成员数;宽度 · 涨停家数 · 连续在前列天数只作读数列;盯盘面取线(`line_facts.rank_lines`)与强度榜同一把尺。成员少于 5 只的小簇只在强度榜上排。 主动出手时点、定时一页、研判场排席与机会账都从两张榜各取前几名(`line_facts.strength_board` · `line_facts.capacity_board`);被拦的(派发确认 · 模型裁定或没被改写的机器初判)另列 · 不占名额;入榜门槛 `rank.strength_entry_pct` / `rank.strength_min_active` / `rank.capacity_entry_sealed` 走滚动口径(`meta.rolling_thresholds`)。只按封板家数排的旧取法(小线永远进不了 · 被拦的线占满名额)不再用于这些名单。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/fetch/line_facts.py::strength_board` · `src/fetch/line_facts.py::capacity_board` · `scripts/night_chain/line_seats.py::board_seats` · `src/fetch/initiative_wake.py::build` · `src/fetch/line_facts.py::strength_key` · `src/fetch/line_facts.py::assign_board_ranks` · `src/fetch/line_facts.py::rank_lines` · `src/fetch/member_facts.py::surface_objects`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-03

### `readings.cross_day` · 票的跨日读数:5 / 20 日相对所属对象与中证1000 · 新高 · 站上上行 MA20 · 离这一波起点 · 距 MA20 · 20 日位阶 · 弹性标(距离类是必答读数不默认否决)

- **现行说法**:票的跨日读数(5 / 20 日相对所属对象与中证1000 · 20 / 60 日新高 · 站上上行 MA20 · 离这一波起点 · 距 MA20 · 20 日位阶 · 弹性标)夜里全市场前复权算一次只追加;白天成员表拼当拍相对所属对象与按此刻价重算的距离,最多沿用 1 晚。距离类是必答读数不默认否决(`bclass.ignition_distance_climax`)。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 1 路 A · 行为表 A1 / C1)
- **执行点**:`src/fetch/cross_day_readings.py::build_cross_day` · `src/fetch/cross_day_readings.py::cross_day_for` · `src/fetch/member_facts.py::r1203_fill` · `src/fetch/member_facts.py::ignition_anchor` · `src/fetch/member_facts.py::compute_member_rows` · `src/fetch/member_entry_fit.py::_cross_day_fallback` · `src/fetch/minute_forms.py::daily_ctx`
- **原语**:`cross_day_for`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-03

### `readings.line_confirm_expand` · 线成形 · 扩散出事件(门槛由线规模给 · 不由夜里写 · 进定时一页)· 三个圈:成员圈 = 盯盘面 · 形态圈 · 必答圈

- **现行说法**:对象事件对每一个对象都出(簇 · 原因词线 · 板块 · 不由夜里的名单定):成形 `line_formed` = 封板家数在两拍(相隔 ≥270 秒)都到规模门槛(这个对象近 5 个数据日归属涨停峰值 × 0.3 × 此刻累积系数 · 新对象兜底 6 家 · `line_scale.need`);扩散 `line_spread` = 15 分钟内新增封板 ≥2;板块起 `line_rise` = 板块分钟强度连续两拍排进前列且成员上涨占比高。读数落库即发,不再等下一个作业班次(读数作业那一拍提交之后 ≤15 秒写出 · 11-26 重放离提交 0.3 ~ 15 秒)。 **答法**:线成形 / 扩散 / 分歧 / 退一律进定时一页(`desk.patrol_cadence` · 照推不静默);持仓所在对象的状态变化与重判是「持仓的事」必答(`desk.pass_must_record` ①)。票上的买点(承接 · 趋势回踩 · 弱转强 · 突破后回踩与半路 · 回封窗)只在形态圈里、打法表点名对象的龙头与前排且成员表 `entry_fit` 含这一类时必答(`desk.pass_must_record` ②),每条旁边印这把尺近期的表现(`score.four_scorecards`)。 **三个圈**:**成员圈** = 盯盘面(契约原文 · 进成员表)= 两张榜(`rank.two_boards` · 强度 · 容量 · 线 / 簇与板块各取前 K · 起步 5)上的对象的成员(原因词线全部 · 簇成员线与**核心池**〔`cluster.core_pool`〕· 板块按强度前排 15)∪ 持仓所在线 ∪ 持仓 ∪ 打法表三本账候选池(当日最新版 · 票与对象)∪ 执行官点名的票(`watch_name`)∪ 用户提示的对象(`hint.user_as_input` · 对象整体 · 票并票),成员每拍进成员表与分钟报价;读数 09:31 起。**形态圈** = 成员圈里有分钟级读数、能判买点的那一部分(`face.form_circle` · 不按打法表档位取);**必答圈** = `desk.pass_must_record` 的五种。
- **DEC 链**:DEC-303 S1 / S2 / S3(2026-10-23)→ DEC-331 C1′(2026-11-09 · 作战台设计 C1 / C2 · 去每线 30 只上限 · 叫醒去重) → DEC-338(2026-11-23 · 线确认叫醒对每一条线 · 门槛不由夜里写) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/fetch/line_pulse.py::run_line_pulse` · `src/fetch/intraday_readings_job.py::collect_codes` · `src/fetch/line_pulse.py::run_line_pulse_tick` · `src/fetch/line_pulse.py::emit_new_events` · `src/fetch/line_pulse.py::object_scope` · `src/fetch/member_facts.py::surface_of` · `src/fetch/member_facts.py::surface_objects` · `src/fetch/line_facts.py::playbook_pool_asof` · `src/fetch/line_facts.py::user_hints_asof`
- **退役说法** 11 句 · **退役句式** 1 条 · **复审**:2026-12-04

### `readings.line_etf_pulse` · 线 ETF 读数 · 每条线的映射行业 ETF · 并进线 × 时刻表的一列(只随线事件一起带出)

- **现行说法**:**线 ETF 读数**(不是交易标的时也照读):每条线的映射行业 ETF(映射表 `config/etf_line_map.yaml` · 概念类线没有映射 ⇒ `not_applicable`)的 5 分钟成交额 ÷ 20 日同时段 · 相对宽基强弱,并进「线 × 时刻」表的两列(`etf_amount_ratio_5m` · `etf_rel_strength`); 放大 ≥×3 不再单独叫醒,只在同一拍这条线另有线成形 / 扩散 / 线状态变时随那条事件一起带出 —— 读作「这条线的钱在不在」,和线成员读数一起看;读数不是指令,不进快核、不武装腿。
- **DEC 链**:DEC-331 E②(2026-11-09 · 实现层随批做 · 作战台稿 §E② / C6 Q4)· 2026-11-12 评审建议立规则名(原只有一行普通注释、登记表无 key) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/fetch/broad_pulse.py::line_etf_flow` · `src/fetch/broad_pulse.py::line_etf_line` · `src/fetch/broad_pulse.py::run_broad_pulse`
- **原语**:`LINE_ETF_SURGE_RATIO` · `LINE_ETF_BASE_MIN_DAYS`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `readings.line_pulse_flow` · 线分歧 / 线退是 15 分钟流量读数,不是线的退潮(两类都必答)

- **现行说法**:**分歧 `line_diverge`**(近 15 分钟新炸多于新封且新炸 ≥2)与 **退 `line_fade`**(封板家数较今日峰值少 ≥2)是 15 分钟窗的流量读数,**不是**对象的退潮 / 派发(状态看机器初判与你的裁定 · `phase.line_state`)⇒ 先读这一拍的存量(当前封板对今日峰值 · 炸板率 · 龙头此刻封没封 · 同刻沪深300 / 中证1000):对象内持仓复核卖出条款;不凭这一个读数宣布整个对象停手。
- **DEC 链**:台账 #1015(2026-10-26 用户(略)· 随 DEC-306 批) → DEC-338(2026-11-23) → DEC-341(2026-11-26 · 整体修复)
- **执行点**:`scripts/desk/desk_events.py::tactic_line`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `readings.sentiment_phase_label` · 情绪五相 = 全市场短线情绪周期的显示标签(只作背景 · 判据按赚钱 / 亏钱效应)

- **现行说法**:情绪五相**只作背景**(不是打法表的开关 · 不直接调任何闸 / 档位 / 兑现窗 · 顺势账的预算归环境档),量全市场涨跌停 · 连板高度 · 昨停溢价 · 炸板率 · 高位梯队:冰点 · 退潮 · 修复 · 发酵 · 高潮五相,判据表在 `src/fetch/sentiment_phase.py` 模块头(门槛按滚动口径复核 · `meta.rolling_thresholds`)。 研判场写打法表时三本账开不开按市场卡三行判(`state.two_layer`);五相照印,引用时写全名与数据日:冰点后是试错与反弹的窗口,高潮是接力最顺也最该想清楚退路的时候 —— 读法归模型,机器只给相位与依据读数。
- **DEC 链**:DEC-163 批 3 → DEC-212 §1.5 / DEC-210 E-5(退成显示标签)→ DEC-312(退潮辅路径改量高位梯队)→ DEC-330 A5(2026-11-06 · 判据按赚钱 / 亏钱效应重排 · 08-01 起历史标签重算) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:`src/fetch/sentiment_phase.py::judge_phase`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `research.revision_is_lead_reading` · 盈利上修 / 首家上修是研究层线索读数 · 不定买卖

- **现行说法**:盈利上修 / 首家上修 / 一致预期修正是研究层线索读数(方向图与立项用),不定买卖、不当早期 / 领先信号;研报与一致预期类读数是叙事温度计。
- **DEC 链**:DEC-109 → DEC-263 E2(首家上修不是早期信号)→ DEC-312
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `scale.no_upward_label` · 段位只在票级 · 下级状态不上移成上级状态

- **现行说法**:「段位 / 主力周期段」只指**票级**(吸筹 / 拉升早段 / 派发 / unknown);线 / 环节 / 方向说「生命周期 / 相位」,线另有线状态(DEC-312 四态)。 **下级状态不上移成上级状态**:环节启动 ≠ 线启动 · 票拉升早段 ≠ 方向拉升;引用上级状态作背景时写明量级与日期(例「所属线 #492 · 分歧第 9 天 · 10-28」)。 方向写口不收 `cycle_phase` / `cycle_phase_basis` / `game_q`(传了拒收);票级依据引方向级段位拒收(DEC-253 P2 扩到全部取值 · 庭对候选票的观察 / 否不施 · DEC-327 A-3)。
- **DEC 链**:DEC-313(2026-10-29 · 用户 Q7(略)· Q1「换关系」)
- **执行点**:`src/mcp_servers/record_decision.py::_gate_direction_phase_cite` · `src/db/active_directions.py::upsert_active_direction`
- **退役说法** 77 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `seesaw.rolling_pairs` · 跷跷板对不写死:机器每晚滚动算反向最明显的几对与同向几组 · 盘中出强弱差与翻转

- **现行说法**:机器每晚从板块与风格指数里滚动算出当下反向最明显的几对与同向最明显的几组(短窗 20 日 · 长窗 120 日并排 · 两个窗口对不上本身是一条读数:关系在变),落 `seesaw_pairs_daily`;盘中出这几对的强弱差与「翻转」事件(进定时一页;大的翻转必答 `WAKE seesaw_flip`)。 它用来认出钱在哪、当天怎么做与判断钱往哪迁;「买今天最强的板块」或「买跷跷板另一头」作为隔夜买法没有平均优势(申万一级 31 个行业 · 125 日:当日最强 5 个次日 −0.29%,最弱 5 个次日 −0.19%)—— 用它要答砸的是情绪还是逻辑(`book.contra`)。不把「谁对谁」写进规则(这半年贵金属与科技同向 +0.39,与直觉相反)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/fetch/seesaw_pairs.py::run_seesaw_pairs` · `src/fetch/seesaw_pairs.py::live_spread` · `src/fetch/object_wakes.py::seesaw_wakes` · `src/fetch/object_wakes.py::is_big_flip`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `state.two_layer` · 市场状态:十维读数 → 状态句 → 进打法表(不直接改任何闸)

- **现行说法**:**市场状态**(`market_state_daily` · 0-LLM 收盘后 · 证据包全景席页 · 并进市场卡)读十个维度:指数趋势与位置 · 流动性 · 短线情绪周期 · 风格 · 资金主体(游资 / 机构 / 托底 / 量化 / 散户 · 龙虎榜类是昨收口径、盘中只有代理读数,分开标)· 波动与避险需求 · 主线结构(涨停集中度 · 线名次日间留存率)· 跷跷板 · 外部与日历 · 日内结构(路径基率)。机器给候选标签与近 10 个交易日平滑标签 —— 标签是周 / 月级慢变量。 研判场全景席答一句**状态句**,用**市场卡三行**读数写(主线度 · 赚亏效应 · 多周市道各一句带数 · 这一段钱在做什么 · 被拉的票是什么类型 · 一条证伪;写口 `record_market_state_ruling` 仍要一格 `stance` 对机器平滑标签照实填 · 反驳带 ≥1 条页上读数),状态句之后**必须接打法表**(`playbook.table`):三本账开 / 半开 / 关按三行判、每本写一句为什么,再写顺势账倾向做哪类对象与哪几类买法、买在哪一刻。 十维状态标签与情绪五相(`readings.sentiment_phase_label`)**只作背景**:不是打法表的开关,不直接改任何闸、不直接改仓位上限,也不按它改止损口径或出场;写死方法不写死结论(谁和谁是跷跷板、哪类票在这种市里好做都是滚动读数 · `meta.rolling_thresholds`)。标签里的「冰点 / 修复」与情绪五相、亏钱闸是三套判据,引用时写全名;其中「冰点」读环境档收盘快闸(同日两处结论一致 · 不再写死跌停 ≥40 ∧ 上涨 <20%)。
- **DEC 链**:DEC-331 N1 瘦身(2026-11-09 用户 16:5x(略)→ 19:1x「同意瘦身」) → DEC-338(2026-11-23 · 不再产冒头名额与盯盘宽度) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A)
- **执行点**:`src/fetch/market_state.py::compute_state` · `src/fetch/market_state.py::slot_label` · `src/fetch/chain_night_pages.py::render_state_block` · `src/fetch/market_dims.py::compute` · `src/fetch/market_dims.py::render_page` · `src/fetch/market_state.py::classify` · `src/fetch/market_state.py::label_series`
- **退役说法** 4 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `stress.scope_by_layer` · 压测只审研究层 · 订正逐句标层 · 主会话按层采纳

- **现行说法**:压测只给研究方向席派(普通位 / 重研位 / 新簇立项位),审研究层结论(卡点真伪 · 定价权 · 替代进度 · 治理暗雷 · 研究面成员去留 · 方向 tier / 去留 / 关系);**市场主线席不派研究层压测**(它的最强反方一条自己答,下注层的对抗归庭主会话的反向最强证据 · `court.counter_case`)。 压测节每句订正行首标层〔研究〕/〔下注读数〕/〔记分口径〕;主会话逐句裁「采纳 / 不采纳 / 降为读数」,研究层 → 下注层默认降为读数, 要改选票必须写出日尺度读数或硬事实;上一夜条件主攻按当时写死的条件字面求值,压测不改结算。
- **DEC 链**:DEC-313(2026-10-29 · 用户 Q3(略))→ DEC-316(下注层对抗改归庭主会话反向最强证据)
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

## 记分与元规则

> 周会读数 · 数据纪元 · 判据五件 · 数据源 · 载体与拓扑 · 哲学层落点

### `aggressive.retired` · 激进期这一层已退役 · 当前无临时阈值

- **现行说法**:激进期(DEC-071 / DEC-165)整层退役,当前无临时阈值;现行阈值与程序底线见 SYSTEM_NOW §2。
- **DEC 链**:DEC-294(2026-10-18)
- **执行点**:—(未登记代码执行点)
- **退役说法** 7 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `carrier.card_no_confidence` · 卡面不印 confidence · 中间过程落盘一键可达

- **现行说法**:卡面不印 confidence、不印本系统历史胜率当可靠度;中间过程(辩论 · 挑战 · 证据链)完整落盘且一键可达,卡片层可以摘要化。
- **DEC 链**:DEC-163 Q2a · DEC-171 决议 12 · DEC-272 ① · v7.1 #5
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `carrier.no_silence` · 载体不静默 · 不按数量 / 时段 / 置信度截断

- **现行说法**:任何判断都推,不按数量 / 时段 / 置信度截断;合并运维告警为日报 = 载体收敛不是静默(P0 即时推);`digest_only` 与 `sent` 同侧。 休市段停机窗(DEC-290)属时段管理不是静默:窗内作业按政策表跳过 / 开机补跑 / 停机前先跑,开着机时判断类载体照旧 24/7 全推。
- **DEC 链**:红线 9 · v7.1 #3 / #4 · DEC-171 决议 7 · DEC-218 追加拍板 ⑨ · DEC-315 B3(2026-10-29 · 停机窗澄清)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `carrier.remote_control_on_demand` · Remote Control 不在定时任务开场开 · 用户说要离席时当场开

- **现行说法**:定时任务开场不调 `set_remote_control`(无人值守会话开不了:10-12 ~ 10-29 共 48 场开场调用 32 次被拒、4 次打开);用户在会话里说要在手机上跟 / 要离席时当场开一次,被拒照实说、不重试。
- **DEC 链**:DEC-285 ⑧(2026-10-12 · 开场自开)→ DEC-287 H-4(作战台改离席才开)→ DEC-315 B6(2026-10-29 · 用户(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `carrier.three_tier_routing` · 推送三档路由(手机 / 面板 + 作战台 / 文件 + 日报)

- **现行说法**:推手机(作战面〔晨间底图〕· 研判场首屏 · 庭结论 · 收盘一页 · 执行官指令 · 保护 / 止损 / 到期执行卡 · 两场作战台终稿与周会各一张摘要卡〔带「看全文」打开云盘网页 · 云盘没放成时网页作附件跟发〕· P0)/ 面板 + 作战台(盘中事实 · 到价 · 裁定 · 影子做T …)/ 文件 + 日报(运维 · 遥测 · 对账 · 夜链状态 · 研判场 / 庭 / 哨兵三份终稿卡 —— 手机上由研判场首屏 · 庭结论 · 晨间底图三张卡代替,全文网页挂在那三张卡上);全部照落 `alert_history`。
- **DEC 链**:DEC-287 G-1 · DEC-288(做T 指令不推手机) → DEC-342 A-8(2026-12-03 · 终稿网页进飞书云盘)→ 用户 2026-12-04 00:47(两场作战台终稿进手机)
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `challenge.single_agent` · D8.1 挑战 = 1 路综合挑战 agent · 机械核对归本地 0-LLM 层

- **现行说法**:主分析后派 1 路综合挑战 agent(反方 + 勇气对称质询);条件核对、预案状态转移与推卡归本地 0-LLM 快核与到价扳机 —— 两者不是同一路。
- **DEC 链**:DEC-171 决议(1 路收敛)· DEC-067 Tier A codify 模块 2026-06-17 退役 → DEC-315 B2(2026-10-29 · 用户(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `data.dictionary_single_truth` · 列字典 = 表性质 / 写方 / 口径 / 单位的单一真相

- **现行说法**:`config/data_dictionary.yaml` = 表性质 / 写方 / 口径起点 / 对账数 / 认证列 / 人话名 / 单位 / 口径修正的单一真相;列定义只在 migration COMMENT。
- **DEC 链**:DEC-250
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `data.ifind_single_writer` · 一类一源 · 一表一写方(行情 / 资金 / 板块等以 iFinD 为准 · 龙虎榜与筹码 tushare 单写)

- **现行说法**:一类一源 · 一表一写方:行情 / 资金 / 板块 / 两融 / 大宗等以 iFinD 为准;**龙虎榜(`lhb_list` / `lhb_inst` / `actions`)与筹码(`chip_cost_tushare_daily`)= tushare 单写** (问财那两问实扣行情池 · 每周约 6,700 万点 · DEC-329);盘后内外盘差全天那一半读 tushare 内外盘;免费源代码已删(iFinD 断时盘中报价 / 3 秒档的腾讯应急路照实标来源); 无替代的新闻 / 期货类保留为唯一源;iFinD 给不了的交用户定删或唯一源;没有 fallback 链、读时选源与多写方 COALESCE。
- **DEC 链**:DEC-230(修订 014 / 035 / 036 / 056 / 059 …)· DEC-287 F-3(人气榜单源例外)→ DEC-329(2026-11-06 用户 · 龙虎榜(略)· 筹码「按你的建议」)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-06

### `data.independent_volume` · 独立量自有表 · 不 COALESCE · 只在断供日补位

- **现行说法**:独立量(东财资金流等)自有表、自标口径、不 COALESCE、不进阈值;只在 iFinD 断供日按上一齐日同批票补位(同 (码, 日) 永远一家)。
- **DEC 链**:DEC-246 W2 · DEC-252 / 254
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `data.lhb_seat_identity_by_faction` · 龙虎榜席位身份只按游资派系名认 · 不看问财营业部类型

- **现行说法**:龙虎榜席位身份:席位名「机构专用」= 机构 · 「沪股通专用 / 深股通专用」= 股通(外资)· 其余只按两家游资派系表(iFinD `hot_money_detail` ∪ tushare `hot_money_detail_ts` · iFinD 优先)按归一席位名认出的派系名判 —— 境外机构 / 量化 / T王(拉萨散户)/ 机构专用 / 股通专用 不算游资; 问财「营业部类型」`lhb_inst.dept_type` 不参与(2026-11-06 起新行恒空 · 历史行同样不用);认不出派系名 = 普通营业部,不是机构。
- **DEC 链**:DEC-273 L1(两家派系表叠加认人)→ DEC-329 ①(2026-11-06 用户(略)· 龙虎榜换 tushare 单写 · 新旧行同一把尺)
- **执行点**:`src/db/lhb_pg.py::seat_identity` · `src/db/lhb_pg.py::hm_round_trip` · `src/db/lhb_pg.py::query_lhb_inst_detail` · `src/db/hot_money.py::query_hot_money_detail` · `src/fetch/game_state.py::lhb_identity_nets` · `src/fetch/game_state.py::compute_market_cells` · `src/fetch/consensus_job.py::seat_nets_on` · `src/fetch/market_mainline_daily.py::_member_readings` · `src/analytics/cycle_readings.py`
- **原语**:`seat_identity`
- **退役说法** 6 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `data.low_freq_table_first` · 低频事实一律 job 落表 + PG 读口(退役 server 不再调)

- **现行说法**:低频事实一律「job 落表 + PG 读口」;不为同一事实开第二 / 第三个口;options / alt_data / eia / usda 独立 server 已退役,引用写现役读口。
- **DEC 链**:DEC-265 · MAP-CARRIER §3(DEC-259 条)
- **执行点**:—(未登记代码执行点)
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `data.tushare_emergency` · tushare 只作应急认证列

- **现行说法**:tushare 只写与 iFinD 口径一致的认证列;基础池两表真断供时自动回落、行标 tushare、06:30 iFinD 覆盖;复权因子、龙虎榜、筹码是 tushare 单写(不是应急 · DEC-329);认证列单一真相在 `config/data_dictionary.yaml`。
- **DEC 链**:DEC-231(修订 DEC-230 原则 2)· DEC-250(认证列搬进列字典)→ DEC-329(龙虎榜 / 筹码改 tushare 单写 · 不再是应急)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `data.unavailable_has_expiry` · 「拿不到」有保质期 · 推翻后同步全部副本

- **现行说法**:写「拿不到」必写问的是哪个接口 family + 真调日期;超 3 个月重测;推翻后同步产它的模块注释 · MCP 说明 · 证据包读法 · 技能簇 · `MAP-DATA` §5 · `MAP-CARRIER` §3。
- **DEC 链**:MAP-DATA §5 · 铁律 40.1 · DEC-222 · DEC-230
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `era.bookkeeping_stage` · 记账期:现在机器按指令记成交 · 接券商做真实交易是已定方向 · 切换由用户当场拍板

- **现行说法**:现在是**记账期**:执行官的指令在行情可成交时由机器记成交(同一账本 · `exec.desk_auto_fill`),真实下单在用户;接入券商接口做真实交易是已定的方向,切换那一步由用户当场拍板、单独立项(数据库与调度器的稳定 · 成交按盘口 · 与券商持仓对账 · 券商侧的限额与一键停)。 这是阶段说明,不是程序底线:代码里「记账」只住在成交那一层(可成交判定 · 涨停封死算不算成交 · 按最新价即时成交),判断与闸不依赖「现在是不是记账」。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `identity.mainline_no_horizon` · 身份:三本账(顺势 · 逆向 · 事件)· 必须说得出谁在推 · 周期是结果不是规矩

- **现行说法**:三本账(`book.three_books`):**顺势账**赚主线的钱(主线〔题材簇 / 强板块〕走强、票还买得到的时候买进线里最强最有弹性的票,拿到它或它的线转弱为止 · `book.trend_mainline`)· **逆向账**只做跌出来的(恐慌日的指数反弹为主 · `book.contra`)· **事件账**做个股自己的硬逻辑(`book.event`)。行业 ETF 可作三本账的载体(`etf.wide_line_leg`)。 入场要有近期看得见的推动 —— 下注 = 兑现窗 ≤10 个交易日的论点(`realize.window_default_prior` · 默认否决、可带证据推翻);进去之后拿多久,跟它的篮子(买入那一拍冻结的所属对象成员)和这只票的状态走,不设上下限;第一把尺 = 每笔从买到卖赚了多少,并排篮子与中证1000。 三种持有状态只是说法(`desk.conviction_tiers`):试错 → 确认(篮子正常或再吸筹 ∧ 篮子强于中证1000 ∧ 票领先篮子 ∧ 有浮盈 · 封板与次日超预期是确认的一种 · `holding.positive_events`)→ 主升持有。 四条禁令守住身份:① 亏损的短线单不许改口叫波段(持有的理由只能是簇与票的状态);② 亏损仓不加(程序底线);③ **必须说得出谁在推**(`desk.who_is_pushing`:题材簇 / 板块 / 单票事件三者之一)—— 只靠估值或长期故事、说不出近期谁在推的票不下注(归研究层方向图,点火了再来);④ 不卖强留弱。
- **DEC 链**:DEC-338 ⑦(2026-11-23 · 设计稿 §20.2 · 用户 11-22 · 契约改写稿 P5 · 用户 11-22 23:51(略)) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘第 0 层)
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `lookback.append_only` · 回看用的历史一律只追加:读口默认读当时那一版 · 重算版进版本库 · 环境档分「当时服务」与「最新重算」两种读口

- **现行说法**:回看用的表只追加、带算出时刻,读口默认读当时那一版:环境档机器锚服务日 `SERVE_FREEZE_AT`(08:30)起不再被整窗重算覆盖(重算版进版本库 `ledger_row_versions`)· 当时服务的档 = 机器锚服务版 ∪ 作战计划 `gear_log`(读口 `served_gear`);簇核心池机器行 / 主线页被重建的旧版 / 三本账 / 改写对错 / 没人答每算一版追加;机会账两张表与 17:35 对账表(含判读副本)整天重建之前,现行行逐行留进版本库(`archive_before_rewrite` · 与随后的 DELETE 同一事务);第一把尺本身只追加(同晚重跑另起一行 · 补算按每一笔每一种行核缺补缺 · 已有的不重写)。 环境档两种读口,一张表不同时扮两种角色:`env_gear_daily` 本表 = **当时服务的那一版**(正在 / 将要服务的读方读它:快核机器锚 · 开盘锁 · 对象卡 · 日报明日锚);拿市场事实量「昨晚那张表对不对」的读方(打法表结算 · 周会昨停溢价 · 滚动门槛取样 · 情绪五相当日亏钱 · 近 n 日档位翻转 · 证据包环境档锚页)读**最新重算版**(`recomputed_latest` / `recomputed_recent` · 0357 之前的日子没有版本 ⇒ 退本表那一行并标 `version_basis`)。服务日 08:30 后补跑不覆盖服务版、只在作业回执 `env_gear_frozen_n` / `env_gear_frozen_diff` 里看得见(盘中纠正今天的档走执行官改档 `gear_log`,不开「显式覆盖服务版」的写口)。
- **DEC 链**:DEC-342(2026-12-03 · 全盘复盘批 2 路 C · 行为表 C-3 · 评审必改 1 / 建议 4)
- **执行点**:`src/db/env_gear_store.py::write_daily_rows` · `src/db/env_gear_store.py::served_gear` · `src/db/env_gear_store.py::recomputed_latest` · `src/db/env_gear_store.py::recomputed_recent` · `src/db/ledger_versions.py::append_versions` · `src/db/ledger_versions.py::rows_asof` · `src/db/ledger_versions.py::archive_before_rewrite` · `src/db/theme_cluster.py::refresh_machine_pool` · `src/db/theme_cluster.py::machine_pool_asof` · `src/fetch/market_mainline_daily.py::archive_page` · `src/fetch/market_mainline_daily.py::mainline_page_asof` · `src/fetch/scorecards_job.py::build_book_ledger` · `src/fetch/scorecards_cards.py::judge_rulings` · `src/fetch/unanswered_in_view.py::rebuild_for_day` · `src/db/weekly_readings.py::_absent_plan_days` · `src/fetch/opportunity_ledger.py::_write` · `src/fetch/opportunity_audit_job.py::run_opportunity_audit` · `src/fetch/opportunity_audit_job.py::_persist_intraday_analysis`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `meta.constant_retire_explicit` · 删常量必须显式退役

- **现行说法**:代码里删常量必须进 `seed_constant_registry.RETIRED` 显式退役(写理由),同名接线边一并退。
- **DEC 链**:2026-09-18 ISSUE-0817C · 2026-10-18 retire_const_wires
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `meta.criteria_five_parts` · 判据五件 · 新判据直接上线

- **现行说法**:新判据带五件(定义 · 口径 · 初值来源 · 修正触发 · 变更日志 · 登 `constant_registry`)直接上线;不「先印 N 夜 / 先观察 / 等样本」。
- **DEC 链**:DEC-259 · 铁律 50
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `meta.dead_items_lifecycle` · 死件必须删 · 不算砍(v7.1 第 2 条的边界 · 开发铁律 53)

- **现行说法**:不许砍在用的任务与功能;守的对象已退役、零读方、或停用满回滚期(默认 30 天)的 job / 检查器 / 测试 / 表是死件,必须删 —— 周锚日系统维护会列清单交用户一句话确认后删(删除只提议不自动做)。
- **DEC 链**:v7.1 第 2 条(2026-04-29)· DEC-171(载体合并非功能削减)→ DEC-315 B9(2026-10-29 · 用户(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `meta.ledger_only_if_blocked` · 登记台账前先答能不能当场办 · 不登到期裁定 / 攒样本

- **现行说法**:登记台账前先答「现在能不能当场办」(被什么阻塞 · 何时解除 · 由谁产生 · `blocked_by` ≥15 字);能办就办、不登记;不登记「到期裁定 / 攒样本」类;`research` 类只用于用户委托的一次检验或等外部事实。
- **DEC 链**:DEC-226 §5 ⑤ · 铁律 49(2026-09-18 · 2026-10-18 扩到定时任务)
- **执行点**:`src/mcp_servers/record_decision.py::manage_pending_work_tool`
- **原语**:`needs_blocked_by`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `meta.no_observation_no_backstop` · 全部直接上线 · 不设观察期 · 不硬加兜底

- **现行说法**:新规则、新判据、新读数一律直接上线并留痕,日报每天对账;不写「先观察 / 等样本 / 先只印读数 / 转正再放大」。记分卡只是对账读数,不当开关,不自动缩放仓位、不自动收紧、不自动改档。 不在系统里硬加兜底(强制小仓 · 连亏自动收紧 · 预算上限):亏了看得见,由用户与模型主动分析原因;留下的硬约束只有程序底线。上线后发现哪条不对,当场修。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复)
- **执行点**:`src/analytics/scorecards.py` · `src/fetch/scorecards_cards.py::label_cells` · `src/fetch/scorecards_cards.py::form_separable_cells` · `src/fetch/scorecards_job.py::ruler_recent`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `meta.param_change_log` · 改参合法 · 必留痕(变更日志 · 修前后并排)

- **现行说法**:改参合法、必留痕:同一提交跑 `register_constant_change.py --trigger`(触发改参的读数 · 带数字);机器 17:50 补 `prev_value` / `last_changed_on`;读数先印「现值 · 上次修改日」,修前后并排,不拿修后的数顶替修前的。 滚动校准的阈值(`meta.rolling_thresholds` · B 类)不逐次登记数值变化:登记的是**方法**(窗口 · 口径 · 分母 · 分位)与它的变更,机器每晚落现值与所在分位;A 类底线与写死的计算方法照本条改参留痕。
- **DEC 链**:DEC-259 B1 · 铁律 44.3 改口 · 铁律 50 → DEC-341(2026-11-26 · 整体修复)
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-26

### `meta.reading_usage_ledger` · 读数用没用账 · 执行官引了哪些读数 · 近 N 周没人引的读数是死件候选

- **现行说法**:读数用没用账(`reading_usage_ledger` · 0-LLM 每个交易日 18:15):把当天指令账所引读数的核对结果(`price_trace.cited`)、五行里的读数、放过账带的读数与「所引不符」拒单留痕汇成一行一键 —— 被引作支持 / 反对的次数 · 与事实不符的次数 · 被写成缺位的次数; 读函数 `unused_readings(conn, as_of, weeks)` = 近 `UNUSED_WEEKS` 周字典里有、账里一次都没出现的读数 ⇒ 死件候选:只提议,用户一句话确认后删(铁律 53 · `meta.dead_items_lifecycle`);只念读数不裁。
- **DEC 链**:DEC-338 ⑨(2026-11-23 · 设计稿 §14.6 F11 · 取代 DEC-331 的十元素用没用账)
- **执行点**:`src/fetch/reading_usage.py::build` · `src/fetch/reading_usage.py::unused_readings`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `meta.readings_not_verdicts` · 读数天天念 · 裁决不自动出 · 要改什么人拍板

- **现行说法**:读数天天念,只报趋势与 n,不裁 SUPPORTED / NOT_SUPPORTED、不自动改阈值;要改阈值 / 换定义 / 进候选面 ⇒ 一句提案交用户拍板;证据一律摆全,不为攒样本扣着不给(已退役机制族见本文件 `retired_mechanisms`)。
- **DEC 链**:DEC-223 ② → DEC-226(预注册整体取消)→ DEC-227(证据不扣)→ DEC-301 A5 / M1(挂起承诺族)
- **执行点**:`src/fetch/scorecards_cards.py::label_cells` · `src/fetch/scorecards_cards.py::form_separable_cells` · `src/fetch/scorecards_job.py::ruler_recent`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `meta.rolling_thresholds` · 写死方法,不写死结论:进闸、进叫醒、进状态判定的阈值按滚动口径

- **现行说法**:数与规律分三类:**A · 写死的**(少)= 程序底线与风控(单只上限 · 只数 · 停手线 · T+1 · 走不掉类硬旗)和计算方法(口径 · 分母 · 窗口怎么取)· **B · 滚动校准的** = 凡进闸、进叫醒事件、进状态判定的阈值,写成「相对自己近期分布的位置」(分位 / z),机器每晚按短窗(约 20 日)与长窗(约 120 日)重算现值,卡上印「现值 · 所在分位 · 两个窗口差多少 · 上次变动」,样本不足退回长窗 · **C · 模型当天判断的** = 关系 · 状态 · 打法(读 B 类读数当天写,次日记分)。 取数窗口与只作展示的常数不是这条的对象。拍板的是方法,数随市场走:变更日志改记**方法的变更**与每晚的现值(`meta.param_change_log`);每条「发现的规律」带活的记分卡(`score.four_scorecards`)。A 类不受任何滚动影响。 已接的键:线状态四类(`line_state.*`)· 簇提议三项 · 两张榜入榜线(含强度榜成员下限 `rank.strength_min_active`)· 主线度三档门槛(`market.mainline_width_wide` / `market.mainline_width_rotating`)· 亏钱闸六项(`env.loss_gate.*` · 五个信号 · 高位亏钱一票两读数)· 该强不强两项(`holding.underperform_*`)· 次日预期表「不及」与持仓转弱叫醒的落后幅度(`holding.expect_miss_gap_pp`)· 形态五项(`form.*` · 含承接缩量比 `form.absorb_shrink_ratio`)· 恐慌格两项(`panic_grid.*`)· 跷跷板大翻转(`seesaw.flip_change_pp`);分位 = 原写死值在那条读数历史里的亮灯频率(上尾键取 1 − 频率 ⇒ 长期亮灯频率不变 · 门槛跟着近期分布走)· 家数 / 拍数类上尾键按超过占比取整数门槛(`rolling_thresholds.exceed_k`:最小的整数 k 使样本 ≥ k 的占比 ≤ 1 − 分位)。读方全部换成滚动(盘中亏钱闸 · 夜里环境档逐日按那天的门槛 · 该强不强 · 维科夫四门槛 · 恐慌格 · 跷跷板大翻转 · `current_with_basis` 另回口径)· 读不到或样本不够 ⇒ 用写死值并印出处(`basis_zh`:滚动 / 写死值〔样本不够 / 读不到〕/ 部分滚动)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 1 路 A) → DEC-342(2026-12-03 · 全盘复盘批 2 路 B)
- **执行点**:`src/analytics/rolling_thresholds.py::current` · `src/fetch/market_dims.py::window_stats` · `src/analytics/rolling_thresholds.py::loss_thresholds` · `src/analytics/rolling_thresholds.py::side_by_side` · `src/analytics/rolling_thresholds.py::exceed_k` · `src/fetch/env_gear_live.py::evaluate_live` · `src/fetch/scorecards_cards.py::build_rolling` · `src/analytics/rolling_thresholds.py::current_with_basis` · `src/analytics/rolling_thresholds.py::loss_threshold_entry` · `src/fetch/market_panorama.py::_loss_thresholds_by_day` · `src/analytics/holding_readings.py::underperform_thresholds` · `src/fetch/tactic_events.py::wyckoff_thresholds` · `src/fetch/money_structure.py::panic_thresholds` · `src/fetch/minute_forms.py::run_minute_forms` · `src/fetch/tactic_events.py::collect_hits`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `meta.rule_single_home` · 规则只有一个家(登记表)· 其余载体只引用

- **现行说法**:规则正文只在 `config/rule_registry.yaml` 的 `text` 一处;任务 spec / 身份件 / MCP 说明写跨载体规则走生成块(`<!-- rule:<key> -->`);技能簇与 evals 生成块外不写判定句 (闸 / 拒收 / 禁买 / 降腿 / 默认否决 / 数量门 / 阈值),只写读法与指针;现状 / 地图 / SOUL / 说明书写解释,闸门全文用生成块或指针;已归档的规则件(`HARD_RULES` / `SOFT_GATES` 等)不是现行文。
- **DEC 链**:DEC-218 D11 → DEC-300 D-1(登记表 + 生成块)→ DEC-314 B-1 / B-2(登记表 = 在用规则总表 · 载体分工写成机器边界)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-10-29

### 🪦 `meta.usage_ledger` · 🪦 「用没用」账 · DEC-331 的十个元素(DEC-338 退役 · 接替者 = 读数用没用账)

- **现行说法**:🪦 DEC-338 退役:旧账数的十个设计元素(确认表过门 · 冒头槽 · 冒头叫醒 · 新爆线先验 …)全挂在退场的对象上 ⇒ 作业停跑(在册 `enabled=False` · 表留作历史);接替者 = 读数用没用账(`meta.reading_usage_ledger`)。 读函数(`compute_counts` · `usage_ledger_lines`)还被 18:20 日报与用例 import,随读方在最后一轮清扫删。恢复条件:无(接替者已上线)。
- **DEC 链**:DEC-331 v2 新增(2026-11-09 用户 19:1x(略)) → 🪦 DEC-338(2026-11-23 · 元素随夜里买单退场 · 作业 enabled=False)
- **执行点**:`src/fetch/design_usage_ledger.py::compute_counts` · `src/fetch/design_usage_ledger.py::run_design_usage_ledger` · `src/fetch/design_usage_ledger.py::usage_ledger_lines`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `philosophy.opportunity_symmetry` · 买点与卖点同为机会 · 判断不硬凑

- **现行说法**:买点与卖点同为机会:任何判断都推(`carrier.no_silence`);判断不硬凑,答不出写 `unknown`(附哪条读数成立就改判)。
- **DEC 链**:DEC-218 追加拍板 ⑨(2026-09-04 · 取代(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `philosophy.quality_gate_convergence` · 哲学 6 · 质量门 + 收敛 = 达标即进下一步 · 不镀金

- **现行说法**:达标即进下一步,不追求超过质量门的完美;质量门 = 这一步自己的验收判据(测试 · 检查器 · 写口闸 · 五步验收);收敛 = 不镀金,不是修几轮就停(已知缺陷照铁律 32 当场治本)。
- **DEC 链**:哲学层第 6 条 → DEC-315 B4(2026-10-29 · 用户(略))
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `reading.active_diff_not_big_order` · 「大单」3 秒档序列量的是全盘主动买卖差(内外盘)· 主力方向读三家现成值 · 就绪包那一格两半分来源

- **现行说法**:**`large_order_flow_5m` / `get_large_orders` / `get_large_order_tick` 全档主动净额 / `large_order_5m` / 就绪包「昨主动买卖差(内外盘)」读作「主动买卖差(内外盘)」,不是大单**:现查 10-28(n=N)3 秒档序列占成交额中位 75%、与 iFinD 主力净额符号一致 56% ⇒ 量的是全盘主动买卖差。 就绪包那一格**两半各标来源**:**全天** = tushare 内外盘 `tdx_stock_daily`(全市场 · 外盘 − 内盘 手 × 100 × 均价);**尾盘 30 分** = `large_order_flow_5m` 14:30 起的槽(取数面 = 盯盘面:当下最强的线的成员 ∪ 持仓 ∪ 点名 · `watch_surface` 的面,汇总行标 `universe_source` 与缺了哪几类来源 · iFinD 3 秒快照 · iFinD 断或开盘前补跑方向全空时腾讯 3 秒窗兜底 · 北交所无应急源);哪一半缺就照印「缺 · 原因」,不拿更早的一天顶。 **主力方向**读现成三家:`ifind_individual_capital_flow_daily` · `moneyflow_l2_daily` · `capital_flow_dc_daily`(盘中读 `big_net_5m` / `big_net_day`,问财 dde 大单净额 = 特大 + 大,这才是按单笔金额分档的大单)。 两者反号是常态,写清读的哪个。
- **DEC 链**:数据彻查 C2(2026-10-30 用户(略)· DEC-026 表名不动 · 文字改名)→ 取数盘点 C1(2026-11-06 用户(略)+「就这样」· 全天读 tushare 内外盘 · 尾盘只对就绪包要印的票取 iFinD 3 秒快照 · 腾讯兜底) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/fetch/readiness_packs_job.py::money_t1_cell` · `src/fetch/large_order_flow.py` · `src/mcp_servers/level2_book.py` · `src/mcp_servers/china_market.py`
- **退役说法** 9 句 · **退役句式** 2 条 · **复审**:2026-11-23

### `reading.base_rate_background_only` · 群体基率只作背景 · 买卖两侧都不单独构成理由

- **现行说法**:**群体基率只作背景**(DEC-316):同形状 / 同信号 / 同组的历史统计(样本量 · 胜率 · T+N 中位 · 回测 · 同类历史徽章 · 拥挤基率表)对买卖两侧都只进仓位 / 止损 / 印读数, **不单独构成买、不买、卖、不卖的理由**;能改变买不买的只有**硬事实**(红旗 · 近 7 日公告:立案 / 减持 / 解禁 / 停牌 / 澄清 / 财报事件 · 确实发生了的事 · `reading.fact_must_have_happened`)与**这只票自己的日尺度读数** (筹码 / 资金意图 · 价量 · 板)。 写口按子句核格式:反向证据门的缩手反证(庭以外的观察 / 否)、夜里买入类裁决的反向最强证据,只有基率子句 ⇒ 拒收;执行官五行第 ⑤ 行要的是这只票或这条线此刻的读数; 段 A 卖出理由里没有一条非基率读数(结论句 / 动作词不算读数)⇒ 拒收;证据包与基率工具印的基率行带「背景 · 不作单票买卖理由」。 判不出的形态见 `src/core/veto_class.py` 基率词表注释(判不出的子句买卖两侧都不算读数)。
- **DEC 链**:DEC-308 ②(2026-10-27 · 读数判断须带本票读数)→ DEC-309(基率只认标准工具)→ DEC-316(2026-10-29 · 用户(略)· 两侧都只作背景) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/core/veto_class.py::has_own_or_hard_reading` · `src/core/veto_class.py::base_rate_only` · `src/mcp_servers/record_decision.py::_gate_counter_case` · `src/mcp_servers/record_decision.py::_counter_evidence_problems` · `src/mcp_servers/record_decision.py::_gate_disconfirming_evidence` · `src/mcp_servers/record_decision.py::_gate_sell_reason_not_base_rate_only` · `src/analytics/forward_calibration.py::render_badge` · `src/db/form_base_rate.py::render_lines` · `src/db/form_base_rate.py::compact_line` · `src/fetch/court_prerank.py` · `src/fetch/evidence_pack_render.py::_render_market_mainline` · `src/fetch/evidence_pack_render.py::_render_driver_exposure` · `src/fetch/holiday_gap.py::holiday_gap_lines` · `src/fetch/evidence_pack.py::_disposal_block` · `src/fetch/evidence_pack.py::_accumulation_block` · `src/fetch/evidence_pack.py::build_seg_capital` · `src/fetch/court_prerank.py::machine_phase_hint` · `src/fetch/path_base_rate.py::render_page`
- **原语**:`has_own_or_hard_reading` · `base_rate_only` · `BASE_RATE_BACKGROUND_TAG`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `reading.base_rate_standard_tool` · 基率只认标准工具(临时 SQL 算的不作依据)

- **现行说法**:**基率只认标准工具**(DEC-309):同形态 / 入场腿 / 次日分布这类「历史上这种票怎么走」的读数一律走 `query_form_base_rate` (独立单位 = 信号日 · T+3 / T+5 是扣持有期重叠的校正 t · 有效样本 <10 标「样本不足 · 只报方向」),引用时原样抄它的 `lines` / `card_line`; `adhoc_readonly_sql` 算出的基率不作买卖依据(一次性探查可以用,要写进依据就换标准工具);工具条件覆盖不了的形态 ⇒ 写 `unknown · 缺 <哪类基率>` 并在未完成清单交 Code 会话加条件,不自己写 SQL 补。基率只作背景,买谁卖谁按这只票自己的资金意图读数定(DEC-308 ②)。 技能簇里内嵌的 PG 复算基率表是背景读法,下单依据的同类基率仍只认 `query_form_base_rate`(规则时效审计 T4 C-09)。
- **DEC 链**:DEC-309(2026-10-27 · 用户拍板(略))
- **执行点**:`src/db/form_base_rate.py::form_base_rate` · `src/db/desk_act.py::validate_next_day_plan` · `src/mcp_servers/record_decision.py` · `src/fetch/path_base_rate.py::compute_stock`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `reading.calibration_recent_columns` · 同类历史徽章 · 近期 / 同市况栏只看方向

- **现行说法**:「同类历史」徽章(`forward_calibration_daily`)三栏:**近期 / 同市况栏只看方向,和全样本冲突时以全样本校正 t 为准** (DEC-309 · 近 20 日最多 20 个信号日、T+5 互不重叠的只有 4 段);样本量读「独立 N 日」不读行数;t 为空 = 有效样本不足 ⇒ 只报方向。
- **DEC 链**:DEC-309(2026-10-27 · 用户拍板(略))
- **执行点**:`src/analytics/forward_calibration.py::render_badge`
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `reading.fact_must_have_happened` · 硬事实 = 这只票身上确实发生了的事 · 条件 / 推测句不是读数(R3 · 2026-11-12)

- **现行说法**:写口认「硬事实」看这件事**确实发生了**,三态:**算** = 有出处(〔公告 MM-DD〕· 公告 / 函 / 财报期别 · 证监会 / 交易所 / 法院 · 公告与红旗类工具) 或词表认得出的事件(没有出处时靠词表 ·「被实施退市风险警示 11-05」)∧ 有落点(日期或数字 · 工具标签里 `@` 后的查询时刻不算)∧ 不是清楚的否定 / 假设; **拿不准就收** = 有出处有落点、不是清楚的拒,但机器没认出是哪类事件 —— 照收,回执注明「机器没认出事件类别,按带出处与日期的事实收」并印原句; **只拒清楚的四种**:① 否定 —— 否定词直接管着事件或文书(「没有减持计划」「近 7 日公告无重大事项」「公告 10 条全是现金管理」「快讯 / 公告 / 研报 0」「红旗干净」); ② 假设 / 担忧(「若商誉减值」「可能停牌」「存在减持压力」· 「退市风险警示」「风险提示公告」是事实);③ 没有落点(既无日期也无数字 · 来源标签本身不算); ④ 红旗句 —— 红旗在自由文本里一律不算事实(「红旗」二字 · 旗码 · adv / advisory · 不分 hard / adv);庭要用红旗跳过走 `hard_redflag`(机器核), 要引红旗背后的事就写那件事本身(「审计意见非标〔出处 MM-DD〕」按普通事实判)。 「拿不准」要标签之外的正文里有数字或引号 / 书名号原文(标签里的日期只证明出处), 两样都没有归「没有落点」,回执「机器没认出这是哪类事件:请引公告标题原文(加引号),或写出数字」;「监管函:0」「公告无立案 / 减持 / 解禁」「公告全部为例行」= 否定。 判否定 / 假设时括号里的注释、引号原文、书名号、公司名不参与(「论点失效(无新确认)」 「质押给 XX 股份有限公司」是事实);「否定即事实」的说法照算(未能 / 无法 / 逾期未 按期披露 · 无法表示意见 · 非标 · 立案调查尚无结论)。 机械事实(止损到价 · 派发确认 · 证伪命中 · 一致看多失效 · 数据缺位 …)不要求落点,否定只认紧贴的。 本票读数同一把尺的另一半:条件句(以 若 / 如果 / 一旦 … 起头)与不带数字的推测句(可能 / 或将 / 担心 …)不是读数;否定的价量读数(「炸板未回封」「未站上 MA5」)照算; 来源标签里的字与日期不算读数的数。 写口只核「发生了没有」,不核「够不够当理由」(够不够仍归 `court.burden_of_proof` 由庭判)。 执行点:换人理由尺度 `why_not_scale` · 夜里买入类裁决的最强反方 · 反向证据门 · 段 A 卖出理由 · 闸门 20d / 20g 的硬事实例外 · 派发引线状态类数 · 方向关系依据;拒收回执点名哪一句、属于哪一种,给占位形状「〔出处〕日期 · 这只票发生了什么(数字)」, 不给能照抄过门的完整例句;首封选硬催化的那件事查硬事实表(`hard_facts` · `desk.first_seal_three_kinds`),不靠这里的散文判。 判不出的形态见 `src/core/veto_class.py` R3 段注释。
- **DEC 链**:DEC-316(硬事实与本票日尺度读数才算)→ DEC-334 C-1(线级最强票跳过只认本票硬事实等五种)→ 2026-11-12 R3 用户当场拍板(略) → DEC-338(2026-11-23 · 二阶键改写)
- **执行点**:`src/core/veto_class.py::fact_status` · `src/core/veto_class.py::hard_fact_clause_status` · `src/core/veto_class.py::_is_hard_fact_clause` · `src/core/veto_class.py::is_hypothetical_reading` · `src/core/veto_class.py::factual_hard_fact_clauses` · `src/core/veto_class.py::not_fact_clauses` · `src/core/veto_class.py::unsure_fact_clauses` · `src/core/veto_class.py::classify_clauses` · `src/core/veto_class.py::clause_rows` · `src/core/evidence_scale.py::is_hard_fact` · `src/mcp_servers/record_decision.py::_line_state_classes_cited` · `src/db/active_directions.py::prepare_line_relations`
- **原语**:`fact_status` · `is_hypothetical_reading` · `factual_hard_fact_clauses`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-23

### `reading.liquidity_share` · 流动性读数 · 拟买金额占近 20 日日均成交额 · 只印不拦

- **现行说法**:**流动性读数** = 拟买金额 ÷ 近 20 个已收盘交易日日均成交额(`daily_quotes.amount` · 元)· **只印不拦**(与 DEC-296 现金缺口同一套 · 执行官直接成交期机器按指令全额记成交、不模拟冲击 · `exec.desk_auto_fill`)· 占比越高冲击成本越大、越难一笔成交;算不出(新股 · 停牌 · 缺日线)不印。仓位仍只由风险预算 ÷ 止损宽度与程序底线定。
- **DEC 链**:DEC-027(流动性系数 · 无对象)→ DEC-315 B8(2026-10-29 · 用户(略))
- **执行点**:`src/core/liquidity_share.py::liquidity_share` · `src/core/quick_check.py::quick_check`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `reading.no_own_winrate_prior` · 判断类任务不读本系统胜率当依据

- **现行说法**:判断类任务(庭 / 研判场 / 作战台两场 / 哨兵)不读本系统分层胜率、实测赔率、历史先验当依据 —— 那些只归周会评估系统;先验用全市场结构基率(`reading.base_rate_standard_tool`)。
- **DEC 链**:DEC-272 ① → DEC-309 ②(取数通道改口)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `score.data_era` · 分层胜率 / 段 C / 执行官自评按数据纪元分段 · 各段不相加

- **现行说法**:分层胜率按庭日切两条轴:数据源轴 `pre_0917` / `post_0917`(庭日 ≥ 09-17 一直往后)· 执行轴 `auto_fill`(庭日 ≥ 2026-11-11 = 2026-11-12 起第一个执行官直接成交的交易日 · DEC-332); 两条轴段可重叠(庭日 ≥ 11-11 的行同时进 post_0917 与 auto_fill · 与 `all` 同一种重叠)· 段与段不相加 · 记分默认 `data_era='post_0917'`,看直接成交期单独传 `auto_fill`; 段 C · 执行官自评 · 三段账按执行纪元(`src/core/exec_era.py`)分段不相加,表头标纪元;缺陷期系统样本不作规则依据。
- **DEC 链**:DEC-233 Q4(缺陷期样本不作规则依据)→ DEC-259 → DEC-332 ⑤(2026-11-11 · 加 `auto_fill` 纪元)
- **执行点**:`src/db/decision_winrate_strata.py::data_era_of` · `src/db/decision_winrate_strata.py::in_auto_fill_era` · `src/fetch/winrate_strata.py::_split_by_era` · `src/db/decision_winrate_strata.py` · `src/fetch/winrate_strata.py::_compute_strata_all_eras` · `src/mcp_servers/query_decisions.py` · `src/core/exec_era.py::exec_era_of_trade_date` · `src/fetch/desk_selfcheck.py::fetch_rows` · `src/fetch/desk_selfcheck.py::selfcheck_head` · `src/fetch/desk_selfcheck.py::_group` · `src/mcp_servers/holdings_read.py::query_three_section_ledger_pg`
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-11-12

### `score.four_scorecards` · 四张记分卡:每天滚动的对账读数(不当开关 · 不自动做任何事)

- **现行说法**:四张记分卡(每天滚动 · 都印样本数 · 样本不足不下结论):① **第一把尺**(每笔从买到卖按实际成交价赚了多少,并排所属篮子与中证1000 · 三种分组:三本账 · 买入那一刻的主线度档 · 入场类别;当天封没封 · 买时已涨 · 第 3 日收盘降为读数;只算已了结的笔进小计 · 补算按每一笔每一种行核缺补缺)② **机器初判对模型改写**(按对象类别:归属 · 状态 · 龙头 · 簇 · 硬事实正负面 · 派发确认改判后 30 分钟内买入单列 · 次日判对错三种判法写死:状态 = 改写那一拍对象成员之后 1 日(主判)与 3 日相对中证1000 的等权涨跌· 归属 = 这只票次日涨跌离哪个对象的成员中位更近〔一样近两个都算对〕· 角色 = 次日成员表里它的角色 · 落 `ruling_judgement_daily`)③ **尺子记分卡**(每把机器读数在它被使用的场合的分辨力,印在读数旁边一句;分不开的降成背景,不得再当买或不买的理由;昨晚的标签用在今天盘中的标「昨收口径」· 场合 = 这把尺这一拍成立且这一拍买得到 · 一票一天一把尺算一次 · 之后 N 拍 / 到收盘 / 次日开 / 次日收 · 两窗 20 / 120 · 同一天多只票按交易日聚类 · 某天的卡只用那天之前到期的格 · 执行官用没用 = 五行与放过账引过几次)④ **规律记分卡**(恐慌日宽基 · 行业 ETF · 各条写进规则的发现,自采用以来实际对预期;效果消失时机器标出来)。**三本账各记自己的账**(买入笔数 · 当天封板 · 实现与浮盈 · 持有天数 · 复核点裁了什么 · 两种止损触发几次与之后走势 · 若按上限买并排 · `book_ledger_daily`)。 它们全部是读数:印在日报、收盘一页与夜里的开场材料里;持续亏损时由用户与模型主动分析原因,方法要改由用户拍板(`meta.no_observation_no_backstop`)。
- **DEC 链**:DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 C)
- **执行点**:`src/analytics/scorecards.py::first_fires` · `src/analytics/scorecards.py::recent_text` · `src/analytics/scorecards.py::cap_compare` · `src/fetch/scorecards_job.py::build_ruler_events` · `src/fetch/scorecards_job.py::build_ruler_scorecard` · `src/fetch/scorecards_job.py::ruler_recent` · `src/fetch/scorecards_job.py::build_book_ledger` · `src/fetch/scorecards_cards.py::build_cards` · `src/fetch/scorecards_cards.py::build_entry_state` · `src/fetch/scorecards_cards.py::judge_rulings` · `src/fetch/scorecards_cards.py::build_rewrite` · `src/fetch/scorecards_cards.py::build_regularity` · `src/fetch/scorecards_cards.py::build_ruler_labels` · `src/fetch/scorecards_cards.py::card_lines` · `src/fetch/scorecards_cards.py::six_numbers` · `src/fetch/scorecards_cards.py::read_scorecards` · `src/mcp_servers/holdings_read.py::query_scorecards_tool` · `src/fetch/trade_ruler.py::build_ruler` · `src/fetch/trade_ruler.py::subtotals` · `src/fetch/trade_ruler.py::latest_rows` · `src/fetch/trade_ruler.py::rows_present` · `src/fetch/trade_ruler.py::expected_for_day` · `src/fetch/scorecards_cards.py::entry_state_items` · `src/fetch/scorecards_cards.py::_judge_state_rows` · `src/fetch/scorecards_cards.py::state_after_facts` · `src/analytics/scorecards.py::state_right_by_excess` · `src/fetch/desk_selfcheck.py::_ruler_first_screen` · `src/fetch/scorecards_job.py::render_digest_section`
- **退役说法** 5 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `score.opportunity_ledger` · 机会账 · 当天盘面给过什么 对 执行官做了什么(买和不买同样记 · 只念读数)

- **现行说法**:机会账(`opportunity_ledger_daily` · 0-LLM 收盘后 · 主键 交易日 × 对象键 × 票 × 时刻 × 来源类)的名单七类:① 当天强度榜与容量榜前列的簇与板块的核心池 ② **实际买入的票**(无论在不在别的名单里)③ 板块强度榜前列而没有涨停的 ④ 逆向候选(前一日被砸的核心 · 恐慌日的宽基)⑤ 隔夜催化指向的票(哨兵落到对象的)⑥ 主动出手时点的提名与登记的条件 ⑦ 用户的提示。 **七类各建各的**:输入读不到的那一类不删不建、记 `opportunity_class_build_daily` 的状态 · 不把没建印成 0;**在视野里没人答**(名单里执行官那一栏一格都没有的票 · `unanswered_in_view_daily` · 当晚研判场逐只一句)。 每格记「当时买得到的价 → 当日收盘 / 次日开盘 / 次日收盘 / 第 3 日收盘」(放过那一刻**这只票**的价:只点它一只 = 放过账 `price_at_pass` · 点了几只 = 每只按分钟盯盘那一刻之前最近一拍各取 `pass_prices_at` · 旧过 `PASS_PRICE_MAX_AGE_MIN` 分钟或取不到印「—」;被放过的主线龙头前排之后 5 日的票与篮子 `fwd5_stock_pct` / `fwd5_basket_pct`)(只经前向收益助手 `forward_from_price`)与当天最后封没封板;全天买不到记 `moment='none'`、不算收益;那一刻在涨停价 ⇒ 买不到(不算收益)· 15:10 那一版到收盘印「待补」、20:40 补算后重推收盘一页。 执行官那一栏五选一 —— `bought`(当天这只票任何一笔买入侧成交)· `passed`(放过账里点到本票的 · 带读数;线级放过〔那一行没点任何票〕不算本票、另出 `line_pass_n` 按线计)· `blocked`(快核或写口闸拦过 · 或试算被拦 · 记哪一条 · `gates.rejections_logged`)· `unseen`(那一刻那一场有人值守而以上都没有)· `unattended`(无人值守:那一刻落在的那一场〔上午场 / 下午场〕指令 · 到价裁定 · 放过 · 主动出手时点作答一样都没有 ⇒ 记无人值守、不记没看见;全天买不到的行按两场都无人值守才算;不拿回看窗里前几天的放过填 · `opportunity_ledger.desk_presence` / `apply_unattended`);17:35 对账的 `passed` 同样只认点到本票的放过;并排朴素基线(`opportunity_baseline_daily`)。 它是对账读数不是闸:每天印进日报与收盘一页,不自动改任何规则;口径改动走判据变更日志;记分页注「未扣费,是上界」。
- **DEC 链**:DEC-338 ⑨(2026-11-23 · 设计稿 §14.6 H1 · W0-SPEC §1.9) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 C)
- **执行点**:`src/fetch/opportunity_ledger.py::build` · `src/fetch/opportunity_ledger.py::outcome_for` · `src/fetch/opportunity_ledger.py::_baselines` · `src/fetch/opportunity_ledger.py::desk_outcomes` · `src/fetch/opportunity_ledger.py::etf_price_at` · `src/fetch/opportunity_ledger.py::_refill_sealed` · `src/fetch/opportunity_ledger_classes.py::bought_rows` · `src/fetch/opportunity_ledger_classes.py::board_top_rows` · `src/fetch/opportunity_ledger_classes.py::sealed_close_map` · `src/fetch/unanswered_in_view.py::rebuild_for_day` · `src/fetch/unanswered_in_view.py::unanswered_codes` · `src/fetch/close_page_ledger.py::ledger_summary` · `src/fetch/close_page_ledger.py::ledger_lines` · `src/fetch/close_page_ledger.py::repush_close_page` · `src/fetch/scorecards_cards.py::blocked_by_gate` · `src/fetch/scorecards_job.py::passes_by_book` · `src/fetch/close_page_ledger.py::_passes_by_book` · `src/fetch/opportunity_ledger.py::desk_presence` · `src/fetch/opportunity_ledger.py::apply_unattended` · `src/fetch/opportunity_ledger.py::pass_price_for` · `src/fetch/opportunity_ledger.py::pass_prices_at` · `src/fetch/opportunity_ledger.py::refill_fwd5` · `src/fetch/opportunity_ledger.py::line_passes_of` · `src/fetch/opportunity_ledger.py::apply_line_passes` · `src/fetch/opportunity_audit_job.py::classify` · `src/fetch/opportunity_audit_job.py::desk_window_evidence`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `score.sell_win_direction_only` · 卖侧 win 只判方向 · 永不单独念

- **现行说法**:卖侧 win 只判方向,永远不单独念;并列 capture / giveback / post_exit。
- **DEC 链**:DEC-123 · DEC-213 §1.4
- **执行点**:`src/analytics/winrate_verdict.py::derive_exit_quality`
- **原语**:`DIRECTION_ONLY_WIN_CAVEAT`
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `topology.cluster_slugs` · 技能簇入口名单 = CLUSTER_SLUGS

- **现行说法**:技能簇入口名单 = `scripts/build_skill_zips.py::CLUSTER_SLUGS`;regulatory-specialty / sentiment-style / derivatives-hedging / daily-workflow 四簇已拆并(留档不打包),引用写现役簇名。
- **DEC 链**:DEC-287 L-6 · K-1(加短线战法簇)
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `topology.dialogue_surfaces` · 作战台 / 投研对话 = Claude Code 会话 + 插件角色 skill

- **现行说法**:作战台 / 投研对话 = Claude Code 会话 + 插件角色 skill(`intraday-ops-desk` / `research-dialogue`);成交由机器按执行官指令直接记(`exec.desk_auto_fill` · 用户不用回报),应急更正(`record_execution` / `void_execution`)走作战台会话。
- **DEC 链**:DEC-266(部分取代 DEC-218 D12)→ DEC-332(2026-11-11 · 成交由机器记)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `topology.local_scheduled_tasks` · LLM 定时任务 = Claude Code 本地任务 · 技能走已装插件

- **现行说法**:LLM 定时任务 = Claude Code 桌面本地任务;单一真相 `config/schedule_expected.yaml` + `task_runner_registry`;技能走已装插件(`china-invest-skills:<slug>`)。
- **DEC 链**:DEC-258 · 铁律 31 v5 · 铁律 34
- **执行点**:—(未登记代码执行点)
- **退役说法** 0 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `topology.night_chain_trunk` · 夜链合一(研判场 → 等重建 → 庭 一会话)

- **现行说法**:`night_chain_trunk` = 研判场 → 等重建 → 庭一会话;主槽 00:10 单槽;断流按 ckpt 续跑。
- **DEC 链**:DEC-260 → DEC-269 ① → DEC-287 C′-4
- **执行点**:—(未登记代码执行点)
- **退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `weekly.core_rulers` · 度量层 = 五把核心尺(第一把尺 · 右尾捕获与卖早 · 机会账 · 改写对错 · 档位检验)+ 之后各 DEC 加的读数尺

- **现行说法**:度量层 = 五把核心尺,周会按这个顺序先念(设计稿第 6 层 5.2):① **第一把尺**(每笔从买到卖按实际成交价赚了多少 · 并排篮子与中证1000 · 三种分组 · `score.four_scorecards` ①)② **右尾捕获与卖早了多少**(篮子在持有期内涨过门槛的那些笔拿到了篮子涨幅的几成 · 卖出之后 5 日篮子与票又走了多少)③ **机会账**(被放过的主线龙头与前排之后 5 日它与篮子走了多少 · `score.opportunity_ledger`)④ **改写对错**(机器初判与模型改写各自次日对了几次 · `score.four_scorecards` ②)⑤ **档位检验**(只念 · 档位是风险上限不是预测);其余读数尺排在五把之后照念 —— 反事实 `playbook_outcomes` · 出场质量 · 机会捕获 · 分层胜率 · 人机分歧 · 成员账 · 三段账 · 研究记分 · 冻基线 · 证伪记分 · 机会账周汇总 · 夜里结算 · 读数用没用账 …(清单 = 周会 spec §1~§4)。 出场质量读数尺:MFE / MAE 只取买入成交之后、卖出成交之前,另出篮子版「拿到几成」(已了结的只认第一把尺终行,没有就空 · 批次尺峰值窗 = 开仓日 → 卖出日前一天的收盘 · 卖出那天收盘不进)。 DEC-341 起另有四张每天滚动的记分卡(`score.four_scorecards`)与三本账各自的账(`book.three_books`),周会按它们读;都是读数。
- **DEC 链**:DEC-218 D9 → DEC-203 ④ / DEC-235 / DEC-283 D7 / DEC-293 / DEC-300 M3(逐个加尺)· 规则时效审计 T4 C-05 → DEC-338(2026-11-23 · 二阶键改写) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘批 2 路 C)
- **执行点**:`src/fetch/trade_ruler.py::build_ruler` · `src/fetch/trade_ruler.py::subtotals` · `src/fetch/trade_ruler.py::latest_rows` · `src/fetch/trade_ruler.py::rows_present` · `src/fetch/trade_ruler.py::expected_for_day` · `src/fetch/exit_quality.py::window_extremes` · `src/fetch/exit_quality.py::_build_row` · `src/fetch/exit_quality.py::_ruler_basket` · `src/fetch/exit_quality.py::sell_batch_rows`
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-12-04

### `weekly.coverage_debt` · 覆盖债由当晚研判场新簇位处置 · 周会只念读数

- **现行说法**:覆盖债(连续在榜的覆盖盲点)由当晚研判场新簇位处置(DEC-279 ③);周会只念读数与清单,不派给周锚轻会。
- **DEC 链**:DEC-279 ③
- **执行点**:—(未登记代码执行点)
- **退役说法** 3 句 · **退役句式** 0 条 · **复审**:2026-10-29

### `weekly.four_things` · 周会 = 四件事 + 两张读方表 + 拍板清单(周锚日 19:30)

- **现行说法**:周锚日 19:30 周会读五样:买法 × 买入那一刻的主线度档的记分 · 机器初判对模型改写 · 尺子记分卡 · 规律记分卡 · 三本账各自的盈亏(`score.four_scorecards`),加研究记分与欠账;拍板清单置顶;不下 buy / sell、不写方向图;只把(略)的提成议案,要改什么用户拍板(`meta.readings_not_verdicts`)。对账不自动做任何事(`meta.no_observation_no_backstop`)。
- **DEC 链**:DEC-218 D2 / D8 / D13 → DEC-279 ⑦(拍板清单)→ DEC-290 A-5(周日 → 周锚日) → DEC-341(2026-11-26 · 整体修复) → DEC-342(2026-12-03 · 全盘复盘)
- **执行点**:—(未登记代码执行点)
- **退役说法** 1 句 · **退役句式** 0 条 · **复审**:2026-12-04

## 已退役机制族(承诺句挂在这些制度上即红 · `audit_rule_registry` ⑤)

| key | 制度 | 退役于 | 现在由 |
|---|---|---|---|
| mech.preregistration | 预注册制度(到期裁定 · 裁 SUPPORTED / NOT_SUPPORTED · 上线前置检验) | DEC-226(2026-09-11) | 判据五件直接上线 + 否决留痕 + 18:20 日报校准;周会念读数只提案,要改什么人拍板(DEC-259 · 铁律 50) |
| mech.observe_first | 先观察 N 天 / 先印 N 夜 / 攒够样本再上线 | PLAN-2026-09-08 §0.2 / DEC-227 / DEC-259 | 直接上线 + 否决留痕 + 18:20 日报校准(证据摆全 · 闸只拦动作) |
| mech.weekly_adjudication | 周会裁决(裁实验 · 裁影子账本 · 周会裁定名单进出) | DEC-226 | 周会念读数 · 只提案,用户拍板 |
| mech.cowork_project | Cowork Project 载体(裁决庭 Project · 作战台 Project · spaces.json 注入) | DEC-266 | Claude Code 本地定时任务(夜链主干 · 作战台两场)+ 投研对话 |
