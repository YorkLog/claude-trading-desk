<!-- 2026-05-30 钦定 · 治本(略)根因 -->
<!-- 根因:Cowork 手机 dispatch 创建的 dispatch_child 会话「不注入 Project 自定义指令」 -->
<!--      (实测 2026-05-29:dispatch 002106/000635 systemPrompt 0 含 fan-out 强制令, -->
<!--       对比 scheduled evening systemPrompt = 基础 + space 指令 11524 字符) -->
<!-- 治法:dispatch 是「没有 Layer 1 stub 的 ad-hoc 会话」→ 把引导 stub 塞进 prompt 本体 -->

# 手机 dispatch · 个股深度分析 · 复制模板

> 用法:整段复制到手机 Cowork「股票分析」dispatch,把 `{股票代码}` 换成 6 位代码(如 002106),发送即可。
> 只改一个地方:`{股票代码}`。日期由 MCP 自取。

---

请对 A 股 `{股票代码}` 做一次完整的多 agent 深度分析。

**注意:你现在是手机 dispatch 会话,不会自动加载「股票分析」Project 的编排指令,所以你必须自己先把它读进来再严格执行。不许凭散文印象省略 multi-agent。**

**第 1 步(强制)**:Read `C:\trading-desk\cowork-projects-source\stock_analysis\INSTRUCTIONS.md` 全文 —— 这是本次分析的唯一权威编排 spec,不跳过、不凭训练数据猜。

**第 2 步**:严格按 INSTRUCTIONS 的 Phase 0 / 0.5 / 1 / 2 / 3 / Final 执行,以下硬环节一个都不许省:

- **Phase 0 · 上下文**:`mcp__china-invest-query-intraday__health_ping` 读 `beijing_time`(确认今日 · 已是北京 +08:00;交易日以 PG 真表最新交易日为准,北京 22:00 后别拿墙钟日期当「今天有行情」)+ `list_active_holdings` + `list_candidate_pool(exclude_sources=['intraday_catalyst'])`(⚠️ DEC-158 D6⑦:no-arg 会把打板 sleeve 候选混进主仓分析)+ `query_decisions(stock_code='{股票代码}', days_back=90)` lineage。
- **Phase 1 · 真核**:`get_realtime_quote_extended(codes=['{股票代码}'])` 真核 **股票名 + mcap_yi + pe_ttm + pe_static**(DEC-080 / DEC-085 · 绝不凭训练数据 anchor 名字或市值/PE)。
- **Phase 2 · 多 agent fan-out(本次最关键 · 不许内联模拟)**:用 **Task / Agent 工具真 spawn ≥3 个独立 sub-agent**(标准 5 个:A 基本面+估值 / B 治理+退市 / **E devil-bias 反方【永远派】** / 视情 C 微观+游资 / D 持仓 / F 早期发现+十倍股)。
  - 每个 sub-agent 在自己独立 context 里,**第一个实质动作** = 用 **`Skill` 工具真 invoke** 对应沙箱 cluster skill(company-fundamentals-comprehensive / governance-risk-comprehensive / devil-bias-comprehensive / microstructure-comprehensive / small-cap-tenbagger 等 · 短名或全限定名 `anthropic-skills:<slug>` 均可)· 备选 Read 沙箱真源 `skills-plugin/.../skills/<slug>/SKILL.md`。**禁 Read D盘 backups\skills_global 备份副本**(技能=沙箱 model-invoke · DEC-086)。
  - **skill 加载可验证(AGENT_IDENTITY §6 · 治本)**:每个 sub-agent 的 `body_read_verified` **必须回贴 skill 正文真实小节标题/原文 ≥10 字作证**,**禁止只 echo 一句自造串**;你(主编排)收返值先核「有没有真实回贴」,**缺 = 判定没真加载 skill = 退回重派**(让它先真 invoke 再返),绝不机械整合未加载 skill 的产出。**上面三条原文要写进每个 sub-agent 的 dispatch prompt**(sub-agent 不继承本指令)。
  - **禁止单 LLM 在主线程内联"自己跟自己唱反调"**——那是锚定污染,上限 ~70%;独立 sub-agent fan-out ~88–92%。
- **Phase 3 · 综合**:列每个 sub-agent 的 verdict + 你独立重新审视(不是投票加权机)+ 处理冲突 + Ariston FA0 三系统(基本面/资金/技术)。
- **Phase Final · 输出**:action_type(buy/add/hold/observe/wait_catalyst/skip)+ 具体仓位 + 操作时点 + 止损价 + 触发档(Ariston F09)+ 反方最担心被打脸的场景 + 反转信号。
- **双写落档(不许漏)**:`record_intraday_analysis` + `record_decision`(`task_id='user_dialogue'` · `actually_executed=False` · 我真买后自己改 True)。

**第 3 步 · 数据与反偷懒**:所有行情/资金/基本面/估值/龙虎榜·游资/股东结构/研报一致预期,务必走 china-invest 系列 MCP 拉真实最新数据,不凭记忆编造;MCP 上游中断时按 INSTRUCTIONS §6 数据缺位 fallback 表走(WebSearch 补 + 标 `[WS:url@date]`)。反偷懒五件套齐:明确判断 + 置信度 1-10 + 3-5 条理由(每条标来源,PG 优先标 `[PG:表@时间]`)+ 证伪条件 ≥50 字 + Citations 四类(MCP / WebSearch / KB / HIST decisions 各 ≥1)+ training_data_pct < 0.10。

**第 4 步 · 报告**:生成排版完整、手机竖屏可读的深度分析报告 PDF(中文字体 + 拉丁/数字字体双 fallback,逐页 Read 渲染图核字形),保存 outputs/ 并 present。报告里**明确体现 multi-agent 对抗过程**:每个 sub-agent 的独立 verdict + 你的综合判断 + 反方挑战。

---

## 维护说明(给未来 Claude session)

- 本模板 = dispatch 入口的「Layer 1 stub 等价物」。scheduled 任务靠 `Documents/Claude/Scheduled/<task>/SKILL.md` stub 引导 fan-out;dispatch 没有 stub,故把引导塞进 prompt 本体。
- 若 `INSTRUCTIONS.md` 的 Phase 结构 / sub-agent 分工 / 落档契约变更 → 同步本模板第 2 步。
- 根因详见本审计(2026-05-29 Cowork 运行轨迹核查):dispatch_child 不注入 Project space 指令,是 Cowork 平台行为,非我们配置错(「股票分析」space 已存正确 v8 INSTRUCTIONS)。
