# Mental Models · 跨学科思维模型 INDEX(R29 v7.1 落地)

> **触发**:Phase AA v7.1 R29 钦定 · Munger lattice of mental models · 50+ models 涵盖心理学 / 物理学 / 进化论 / 博弈论 / 概率论 / 经济学 / 哲学
> **使用约定**:Skill 49 偏见检查升级 + Skill 38 / Skill 59 主决策可选引用 · 每决策强制对照 ≥ 3 模型(R29 钦定)
> **凭感觉立即落定**(L-B2-14):本 INDEX 列 50+ models · 仅 10 个核心 model 详细 · 其他 40+ 仅简介 · 月度审计用户反馈"想看 X model 详细" >3 次 → 触发 RFC ship 该 model 详细 md
> **永久无 EMBA**(C-铁律 5):本知识库收 Munger 推荐 + Kahneman / Taleb / Howard Marks 等顶级投资人推荐 model · 不收 EMBA 课件 / 商业教学 SWOT 五力等

---

## 0 · Skill 49 引用机制(R29 钦定)

每次 Skill 49 偏见检查输出时:
1. 强制读本 INDEX.md 找匹配的 mental model
2. 至少引用 3 个 model · 标注:`[KB:mental-models/<model_name>.md]` 或 `[KB:mental-models/INDEX.md:<model_name>]`(若仅 INDEX 简介)
3. 反偷懒五件套 reasons 字段中显式标 mental model 名称

---

## 1 · 心理学 / 行为金融(投资最高频用 · 15 model)

### 1.1 ⭐⭐⭐ 损失厌恶(Loss Aversion)· Kahneman & Tversky 1979

**Definition**:损失带来的痛苦 ≈ 同等收益快乐的 2 倍。

**投资应用**:
- 核心场景:浮亏不卖(死扛)/ 浮盈早卖(锚定回本)
- 反死扛挑战的主驱动偏见(`position-health-comprehensive` skill-61 · 评分是信号源不是裁决阈值)
- Skill 49 偏见检查 4 类之一(处置效应根源)

**A 股实证(PG · `skill-recompute-baselines.md` §1)**:回撤桶 ≤−30% 的票 t20 +3.2% / 58.6%(全市场 `daily_quotes` 2024-01 ~ 2026-09 · n=325,913)—— 市场不惩罚回撤本身;所以损失厌恶要防的是「因浮亏本身而动」:浮亏不是卖出理由(闸门 14),也不是死扛理由,kill 只对照 `holding_thesis`(position-health)。周会 / 月度审计(review-attribution)在反思库跟踪「死扛 vs 砍仓」。

**反例 / 边界**:某些情境下损失厌恶反而正确(thesis intact 的短期波动 · 不该因厌恶损失而过早止损)。

---

### 1.2 ⭐⭐⭐ 锚定偏见(Anchoring Bias)· Tversky & Kahneman 1974

**Definition**:决策被无关的初始信息(buy 价 / 历史高点 / 心理目标价)锚定。

**投资应用**:
- "再涨到 X 我就卖" / "等回到 X 元" / "上次 X 元没卖现在涨这么多"
- Skill 49 偏见检查 4 类之一
- 反贪婪 / 反死扛挑战(position-health)都涉及;兑现的轴是目标达成度,不是成本的分数(DEC-213 §1.3)

**A 股案例**:茅台投资者锚定 2200 元高点 · 跌到 1700 元仍守"等回 2200"。

**反例**:有时锚定是合理的(如 thesis intact + IV 锚定 = 价值锚)。

---

### 1.3 ⭐⭐⭐ 确认偏差(Confirmation Bias)· Wason 1960

**Definition**:倾向寻找支持已有观点的证据 · 忽略反向证据。

**投资应用**:
- Skill 39 魔鬼代言人核心防御机制(强制反方论点)
- 机会评估(theme skill-38)后**强制**过反方(devil-bias skill-39)= 反确认偏差系统设计
- 研判场 → 裁决庭的 1 路综合挑战 agent(反方 + 勇气对称质询 · DEC-171 收敛)= 反确认偏差架构

**A 股案例**:看好茅台的投资者只读看多研报 · 忽略行业增速放缓数据。

---

### 1.4 ⭐⭐ 处置效应(Disposition Effect)· Shefrin & Statman 1985

**Definition**:倾向卖出盈利股("锁定盈利")· 持有亏损股("等回本")· 跟最优策略相反。

**投资应用**:
- 反死扛 + 反贪婪双重挑战(position-health)
- Skill 49 偏见检查 4 类之一

**A 股实证(PG 2026-09-05 · 见 §13)**:系统 sell 决策后 20 日标的仍涨 69%(n=62)= 卖飞形;hold 923 条 t20 <−20% 占 23% = 死扛形。周会 / 月度审计(review-attribution)发现「卖飞优质股 + 死扛劣质股」记反思库,不再走 RFC(流程已废)。

---

### 1.5 ⭐⭐ 过度自信(Overconfidence)· Kahneman 2011

**Definition**:对自己的判断 / 知识 / 控制力过度自信。

**投资应用**:
- 连续盈利后加大仓位 / 短线频繁交易
- Skill 49 偏见检查 4 类之一
- 反贪婪挑战偏见之一(position-health)

---

### 1.6 ⭐⭐ FOMO(Fear of Missing Out)

**Definition**:害怕错过机会的焦虑。

**投资应用**:
- 题材热炒时追高 · 主线退潮时不卖
- Skill 49 偏见检查 4 类之一
- 情绪镜子 5 类之一(`sentiment-style-comprehensive` §1.6 读本条)· PG 实证:近 30 日涨幅 >50% 后买入 t20 −5.6% / 38.1%(见 §13)

---

### 1.7 ⭐⭐ 双系统理论(Dual System Theory)· Kahneman 2011

**Definition**:System 1 快思考(直觉)+ System 2 慢思考(理性)· System 1 主导决策。

**投资应用**:
- 高频决策 / 异动后冲动 = System 1 主导 · 容易错
- 重大决策强制走 System 2(裁决庭:每票先答 `cycle_phase`、过挑战 agent · `docs/MAP-DECISION.md`)
- 情绪镜子 5 类情绪都属 System 1 反应(sentiment-style §1.7 读本条)

---

### 1.8 ⭐ 沉没成本(Sunk Cost Fallacy)

**Definition**:已投入的成本不该影响未来决策 · 但人会被锁定。

**投资应用**:
- 浮亏 +长持仓时间 · "已经亏 30% 了 · 不卖就不算亏"
- 反死扛挑战 5 死扛偏见之一(position-health skill-61)
- Skill 62 反贪婪反向版"卖了我之前的浮盈就锁定了"

---

### 1.9 ⭐ 可得性启发(Availability Heuristic)

**Definition**:容易回忆的信息被高估概率。

**投资应用**:
- 最近热点新闻 / 最近大涨故事 / 最近朋友推荐 → 高估概率
- 信息分类与真实性核查(macro-info)处理粘进来的新闻 / 喊单时识别此偏见

---

### 1.10 ⭐ 代表性启发(Representativeness Heuristic)

**Definition**:用相似性判断概率(如把"看起来像茅台的酒企" 当下一个茅台)。

**投资应用**:
- 题材股估值 = 龙头估值 × X · X 凭感觉
- 龙头识别 4 铁律(theme)防御

---

### 1.11 ⭐ 后悔规避(Regret Aversion)· Loomes & Sugden 1982

**Definition**:害怕做出会后悔的决策 · 倾向不动 / 跟随主流。

**投资应用**:
- "我卖了又涨 / 我买了又跌 多后悔" → 不做决策
- 情绪镜子(sentiment-style)焦虑情绪根源

---

### 1.12 ⭐ 处置效应 vs 持有效应不对称

(已合并到 1.4)

---

### 1.13 ⭐ 心理账户(Mental Accounting)· Thaler 1985

**Definition**:把金钱按来源 / 用途分类对待 · 违反"金钱可替代性"。

**投资应用**:
- "这是赚来的 · 可以激进点"vs "这是本金 · 要保守"
- 月度审计风格漂移检测

---

### 1.14 ⭐ 框架效应(Framing Effect)

**Definition**:同样的信息以不同方式呈现 · 决策不同。

**投资应用**:
- "10% 概率亏 50%" vs "90% 概率赚 10%" 同样数学但反应不同
- 卡面 RR / 保本胜率统一框架

---

### 1.15 ⭐ Hindsight Bias(后见之明)

**Definition**:事后觉得"早就该看出来"。

**投资应用**:
- 月度审计反偷懒 · 警示"事后觉得自己早看出"陷阱

---

## 2 · 价值投资(Buffett / Munger / Graham)· 12 model

### 2.1 ⭐⭐⭐ 安全边际(Margin of Safety)· Graham 1934

**Definition**:买入价 ≤ 内在价值 × (1 - 安全边际 %) · Graham 推荐 ≥ 30%。

**投资应用**:
- 安全边际进估值锚三档(low / mid / high · `valuation-comprehensive`)与卡面 RR,**不是闸**:DEC-163 批 4 废「≥30% 否则强制 observe」;DEC-218 D7 起 EV / RR 只印卡面与兑现腿,不是闸也不是排序键(旧文「达标 + EV>0」句已随之退役)
- 达标却 observe 仍必附 disconfirming_evidence(反向证据门 · DEC-134)

**示例(数字是教学示例,不是现价)**:IV 估算 2000 元 · 现价 1500 元 ⇒ 安全边际 25%;它进估值锚与卡面,「不达 30% 门槛」的判法已废。

---

### 2.2 ⭐⭐⭐ 能力圈(Circle of Competence)· Buffett / Munger

**Definition**:只投自己懂的 · 不懂不投。

**投资应用**:
- 能力圈按方向 / 候选源分层标注(`review-attribution-comprehensive` 周会 · 温度计不是闸 · 数字在该 cluster 读数表)
- 不再是决策前硬读的 `user_competence_grade`(v1 机制已退役)

---

### 2.3 ⭐⭐⭐ 护城河(Moat)· Buffett 5 类

**Definition**:品牌 / 网络效应 / 转换成本 / 成本优势 / 监管壁垒。

**投资应用**:
- 机会评估 14 维(theme skill-38)之一;Buffett 5 类护城河的持续性判法在 `valuation-comprehensive` skill-55

---

### 2.4 ⭐⭐⭐ Mr. Market(市场先生)· Graham

**Definition**:市场是情绪化的 "市场先生" · 每天报价 · 你可以接受或忽略。

**投资应用**:
- 不要被短期波动主导决策 · 看 IV vs Price gap
- 估值锚三档(valuation)+ 资金曲线回撤档反方挑战(position-health)协同

---

### 2.5 ⭐⭐ 集中持仓(Concentrated Portfolio)· Munger / 林园

**Definition**:Munger / 林园 / 段永平 都倾向集中持仓 high conviction · 不分散到 30+ 只。

**投资应用**:
- 单股上限(数字见 `SYSTEM_NOW` §2 · 凯利链已随 DEC-198 退役,仓位 = 风险预算 ÷ 止损宽度;「持仓上限」整条已删 DEC-206)· 允许集中(不阻断)
- 跟现代组合理论(MPT)分散投资矛盾 · 用户选 Munger 派

---

### 2.6 ⭐⭐ 长期持有(Long-term Holding)· Buffett

**Definition**:"我们偏爱的持仓期是 forever"。

**投资应用**:
- D13 护城河强 + 财务质量好 → 研究层论据(进方向图 · 不进下注退出纪律 · DEC-283 K4;原「Skill 38」已并入 theme 簇)
- 周会 / 月度审计(review-attribution)跟踪持仓时长 vs 收益对照

---

### 2.7 ⭐⭐ 复利(Compounding)· Buffett

**Definition**:小幅持续 alpha 长期复利效应巨大。

**投资应用**:
- alpha 归因长期跟踪(review-attribution · Brinson-Fachler 与因子代理)
- 月度审计 alpha 衰退趋势

---

### 2.8 ⭐⭐ 反向思考(Inversion)· Munger

**Definition**:"反过来想 always invert"· 不问"如何成功"问"如何失败"。

**投资应用**:
- 反方挑战(devil-bias skill-39)本质就是 inversion
- 证伪条件强制(五件套第 4 件 · `_shared/AGENT_IDENTITY.md` §4)= inversion 落地

---

### 2.9 ⭐⭐ 多元思维模型(Latticework)· Munger

**Definition**:用多学科思维模型互相印证决策。

**投资应用**:
- 本 INDEX 知识库本身 = Munger latticework 落地
- Skill 49 偏见检查升级强制对照 ≥ 3 model

---

### 2.10 ⭐ 二级思维(Second-order Thinking)· Howard Marks

**Definition**:不止想"会怎样" · 想"市场已经预期到什么 · 我的差异化判断是什么"。

**投资应用**:
- 赔率与兑现两问(`realize_basis` / `realize_window_td`)必须基于市场预期 vs 你的差异预期;共识 priced-in 扫描在 devil-bias skill-83
- 防"看似显然" 的机会(已被市场 priced in)

---

### 2.11 ⭐ 风险 vs 不确定性(Risk vs Uncertainty)· Knight

**Definition**:风险 = 已知概率分布 · 不确定性 = 未知概率分布。

**投资应用**:
- 不要把不确定性当风险定价
- A 股政策催化剂 = 不确定性 · 不是可量化风险

---

### 2.12 ⭐ Mr. Market 双面(贪婪 + 恐惧)· Buffett "be fearful when others are greedy"

**Definition**:别人贪婪我恐惧 · 别人恐惧我贪婪。

**投资应用**:
- 散户情绪反向读数翻成主力周期段:极端狂热 = `distribute` · 极度悲观 = `accumulate` 候选(`sentiment-style-comprehensive` · 人气榜前 10 名 t20 −13.83% / 24.7% · PG 2026-09-05)
- 是 `cycle_phase` 读数不是买卖令,需结合 thesis

---

## 3 · 物理学 / 系统论 · 8 model

### 3.1 ⭐⭐ 临界质量(Critical Mass)

**Definition**:超过临界点 · 系统状态突变(题材主升 → 退潮)。

**投资应用**:题材生命周期阶段切换识别(`theme-comprehensive`)。

### 3.2 ⭐⭐ 反馈循环(Feedback Loops)· Soros 反身性

**Definition**:正反馈(自我强化)+ 负反馈(自我修正)。

**投资应用**:
- 涨停板梯队 = 正反馈(资金涌入 → 涨停 → 更多资金)
- 跌停闷杀 = 正反馈反向
- 龙虎榜接力链识别(`hot-money-comprehensive` · 连续上榜第 2 / 3 天 t1 胜率逐日衰减,见 `skill-recompute-baselines.md` §1)

### 3.3 ⭐ 熵增(Entropy)

**Definition**:封闭系统熵总增 · 需要外部能量维持有序。

**投资应用**:护城河维持需要持续投入 · 静止 = 衰退。

### 3.4 ⭐ 平衡 vs 失衡(Equilibrium vs Disequilibrium)

**Definition**:经济系统多数时间在动态平衡附近 · 偶尔失衡(危机 / 主升)。

**投资应用**:阶段判断(平衡时震荡 · 失衡时趋势)。

### 3.5 ⭐ 临界点(Tipping Point)· Gladwell

**Definition**:小幅改变累积超过临界点 · 引发大变化。

### 3.6 ⭐ 杠杆点(Leverage Point)· Donella Meadows

**Definition**:系统中小幅改动产生大影响的关键点。

**投资应用**:政策催化剂 / 龙头股价格突破。

### 3.7 ⭐ 涌现(Emergence)

**Definition**:整体大于部分之和(板块联动 / 题材轮动)。

### 3.8 ⭐ 路径依赖(Path Dependence)

**Definition**:历史路径决定当前状态(为什么 A 股有炒小 / 炒新 / 炒差传统)。

---

## 4 · 进化论 / 生物学 · 5 model

### 4.1 ⭐⭐ 适应性(Adaptation)· Darwin

**Definition**:适者生存 · 不是最强 · 是最适应变化。

**投资应用**:周会风格漂移(review-attribution)+ 风格切换判断(sentiment-style)。

### 4.2 ⭐ 共生(Symbiosis)

**Definition**:互利共生 vs 寄生 vs 竞争。

**投资应用**:产业链上下游关系。

### 4.3 ⭐ 多样性(Diversity)

**Definition**:多样性增强系统鲁棒性。

**投资应用**:多策略组合 vs 单押。

### 4.4 ⭐ 自然选择(Natural Selection)

**Definition**:环境压力筛选适应者。

**投资应用**:行业周期淘汰落后产能。

### 4.5 ⭐ Red Queen(红皇后假说)

**Definition**:"必须不停跑才能停在原地"(竞争中持续创新)。

**投资应用**:科技股估值 = 创新速度 · 不创新即衰退。

---

## 5 · 博弈论 / 战略 · 6 model

### 5.1 ⭐⭐⭐ 纳什均衡(Nash Equilibrium)

**Definition**:每个玩家在其他玩家策略不变时无激励改变策略。

**投资应用**:接力打板游戏 · 龙头识别 · 章建平 vs 赵老哥博弈。

### 5.2 ⭐⭐ Schelling 焦点(Focal Points)· Schelling

**Definition**:多人协调时倾向选择"自然焦点"(整数价 / 龙头股)。

**投资应用**:整数关口 / 整数股价 / 龙一 vs 龙二选择。

### 5.3 ⭐⭐ 囚徒困境(Prisoner's Dilemma)

**Definition**:个人理性 vs 集体理性冲突。

**投资应用**:游资抱团 / 主力出货时点。

### 5.4 ⭐ 信号(Signaling)· Spence

**Definition**:可信信号需要成本(高管增持 / 大额回购)。

**投资应用**:管理层维度(company-fundamentals)+ 龙虎榜解读(hot-money)。⚠️ PG 实测信号弱:回购预案 t20 −0.7% / 47.6% 与同窗基线无差、高管增持 t20 +0.9% / 53.5% 只略正(company-fundamentals 读数表 2026-09-05)⇒ 「成本信号」存在但小,只作事实不当确认。

### 5.5 ⭐ 公地悲剧(Tragedy of the Commons)

**Definition**:共有资源被过度使用。

**投资应用**:行业产能过剩 / 价格战。

### 5.6 ⭐ Stag Hunt(猎鹿博弈)

**Definition**:合作收益 > 单干 · 但需信任。

**投资应用**:游资协同打板。

---

## 6 · 概率论 / 统计 · 5 model

### 6.1 ⭐⭐⭐ 凯利公式(Kelly Criterion)

**Definition**:f = (bp - q) / b · b = 赔率 · p = 胜率 · q = 1-p。

**投资应用**:作思维模型保留(赔率 × 胜率 → 下注比例的直觉);系统侧凯利链已随 DEC-198 退役 —— 仓位 = 风险预算 ÷ 止损宽度(`_shared/AGENT_IDENTITY.md` §5),单股上限见 `SYSTEM_NOW` §2,本条不再是仓位算法。

### 6.2 ⭐⭐ 贝叶斯更新(Bayesian Updating)

**Definition**:新证据更新先验概率。

**投资应用**:持仓论点 `holding_thesis`(kill 清单)与方向增量 `provisional_deltas` 随新证据更新;先验走历史基率(`query_decision_prior` · devil-bias skill-81)。

### 6.3 ⭐⭐ 黑天鹅(Black Swan)· Taleb

**Definition**:极低概率高影响事件。

**投资应用**:五个指数极端样本压持仓(devil-bias `skill-stress-test` · 2008 / 2015 / 2018 / 2020 / 2024-Q1 · 数字在该 reference 读数表 · PG 收盘口径)。

### 6.4 ⭐ 大数定律(Law of Large Numbers)

**Definition**:样本量足够大时频率收敛于概率。

**投资应用**:分层胜率(review-attribution)按方向 / 候选源分桶,桶内样本小的只作温度计不当闸。

### 6.5 ⭐ 中心极限定理(CLT)

**Definition**:独立同分布随机变量和趋向正态分布。

**投资应用**:组合收益分布 / 风险评估。

---

## 7 · 经济学 · 5 model

### 7.1 ⭐⭐ 机会成本(Opportunity Cost)

**Definition**:选择 A 的成本 = 放弃 B 的收益。

**投资应用**:留底仓 vs 清仓两个目标权重候选值并排(sell-strategy)· 资金切换。

### 7.2 ⭐⭐ 边际效应(Marginal Utility)

**Definition**:边际收益递减。

**投资应用**:单股上限(数字见 `SYSTEM_NOW` §2 · 不在此硬写);边际递减的直觉保留。

### 7.3 ⭐ 供需(Supply & Demand)

**Definition**:价格 = 供需平衡点。

**投资应用**:行业产能 / 终端需求分析。

### 7.4 ⭐ 比较优势(Comparative Advantage)· Ricardo

**Definition**:每个主体专注自己最擅长的。

**投资应用**:能力圈(本 INDEX 第 2.2)。

### 7.5 ⭐ 货币时间价值(Time Value of Money)

**Definition**:今天的钱比明天的钱值钱。

**投资应用**:DCF 估值(valuation skill-17)。

---

## 8 · 哲学 / 决策论 · 4 model

### 8.1 ⭐⭐ 第一性原理(First Principles)· Aristotle / Musk

**Definition**:从基本事实推理 · 不依赖类比。

**投资应用**:从公司基本面推理 · 不基于"看起来像 X"类比。

### 8.2 ⭐ Occam's Razor(奥卡姆剃刀)

**Definition**:简单解释优先。

**投资应用**:复杂故事多 = 警示信号(Buffett "如果你看不懂 · 就别买")。

### 8.3 ⭐ Pre-mortem(事前验尸)· Klein

**Definition**:决策前想象失败 · 反推原因。

**投资应用**:五件套证伪条件 + 落地前自检三死因(devil-bias skill-04)= pre-mortem 落地。

### 8.4 ⭐ 行动 vs 不行动(Action vs Inaction)· Munger

**Definition**:不行动也是决策。

**投资应用**:hold / observe 不是退缩 · 是主动决策。

---

## 9 · 跟 Skill 49 偏见检查的整合(R29 落地)

**Skill 49 升级后行为**(B2-11 落地):
1. Skill 49 主分析 4 类偏见(FOMO/锚定/处置/过度自信)→ 对照本 INDEX 1.1-1.6 + 1.10 + 1.11
2. 每识别 1 类偏见 → 至少引 ≥ 3 个相关 mental model(本 INDEX)
3. 输出反偷懒五件套 reasons 字段必须显式标 mental model 名称
4. Citations 4 类标签:`[KB:mental-models/INDEX.md]`(段内注明 model 名 · 详细单文件未 ship 前不引具体 md 路径)

---

## 10 · 详细 md 渐进 ship 计划(L-B2-14 凭感觉立即落定)

**已 ship 详细**:本 INDEX(50+ models 简介)
**待详细 ship**(Phase B 第 4-5 批 / 月度审计用户反馈触发):
- Top 10 投资场景最高频:
  - loss_aversion.md
  - anchoring.md
  - sunk_cost_fallacy.md
  - confirmation_bias.md
  - overconfidence.md
  - margin_of_safety.md
  - circle_of_competence.md
  - moat.md
  - inversion.md
  - second_order_thinking.md
- 其他 40+:Skill 47 月度审计用户 "想看 X model 详细" 反馈频次 >3 次 / 月 → 触发 RFC ship 详细 md

**月度审计 Skill 47 跟踪**:
- mental model 引用频次(哪些 model 实用)
- 用户反馈"想看详细" 频次
- 详细 ship 优先级排序

---

## 11 · 防 EMBA / 防 your-philosophy(C-铁律 5 永久铁律)

**永久不收**:
- ❌ EMBA 课件(SWOT / 五力 / 4P / 麦肯锡 7S 等通用商业框架)
- ❌ 用户个人投资沉淀("your-philosophy/")
- ❌ MBA 决策框架(BCG 矩阵 / Ansoff Matrix)

**只收**:
- ✅ Munger 推荐(Poor Charlie's Almanack)
- ✅ Kahneman 推荐(Thinking Fast and Slow)
- ✅ Taleb 推荐(Black Swan / Antifragile)
- ✅ Howard Marks 推荐(The Most Important Thing)
- ✅ Buffett 推荐(Berkshire 信件)
- ✅ Soros 推荐(反身性)
- ✅ 中国市场特化(章建平 / 赵老哥 / 林园 / 段永平 等顶级实战)

理由:用户已读过 EMBA · 不需补给 Claude(C-铁律 5)· 知识库纯数据型 + 顶级投资人推荐。

---

## 12 · 关联

- **DEC-052** Phase AA v7.1 R29(Munger lattice + 50+ mental models)
- **R29 v7.1**:本知识库落地依据
- **C-铁律 5**:永久无 EMBA / your-philosophy
- **Skill 49** bias-check(B1-5 ship · B2-11 升级强制引本 INDEX)
- **Skill 38** opportunity(可选引本 INDEX 验证)
- **Skill 59** sell-eval(可选引本 INDEX 验证)
- **Skill 47** monthly-audit(B1-6 ship · 跟踪 mental model 引用频次)
- **L-B2-14** 凭感觉立即落定 · 月度审计触发详细 md ship

---

**INDEX 实装版本**:v1.0(Phase B 第 2 批 B2-11 ship · 2026-04-29 · R29 v7.1)
**修订需 RFC + 24h + 用户第三方独立审查**(包含 50+ models 增删 + 详细 md ship 优先级 等)

---

## 13 · 2026-09-05 核(DEC-218 第 6e 批 · devil-bias-comprehensive 消费件核补)

- **逻辑**:§0 / §9 的「Skill 49 每决策对照 ≥3 模型 · reasons 显式标 model 名」仍现役(`devil-bias-comprehensive` SKILL.md「输出结构」引本 INDEX 三个 model);「反偷懒五件套」「Skill 47 月度审计」「修订需 RFC + 24h」是 v1 语言 —— 五件套住在 `_shared/AGENT_IDENTITY.md` §4,月度审计在 `review-attribution-comprehensive`,RFC + 24h 流程已废(CLAUDE.md「哲学层 / 红线变更新流程」:用户当场拍板),本 INDEX 修订只需用户拍板。§6.1 凯利公式:系统侧凯利链已随 DEC-198 退役(仓位 = 风险预算 ÷ 止损宽度 · AGENT_IDENTITY §5),model 本身保留作思维模型,不再是仓位算法。
- **数字可复核**:本 INDEX 无量化数字;§1.6 FOMO 与 §1.4 处置效应的 A 股实证补在 `devil-bias-comprehensive`(PG 2026-09-05:近 30 日涨幅 >50% 后买入 t20 −5.6% / 38.1% · t60 −11.1% / 31.7%,n=83,120 · `daily_quotes` 2024-01 ~ 2026-09;系统 sell 决策后 20 日标的仍涨 69% · 中位 +17.9%,n=62 = 卖飞形;hold 923 条 t20 <−20% 占 23% = 死扛形)。
- **格式与消费约定**:引用格式 `[KB:mental-models/INDEX.md:<model 名>]` 不变;§10「详细 md 渐进 ship」从未 ship(目录里只有本 INDEX 一份),引用一律走 INDEX 段内 model 名,不引不存在的单文件路径。
- **缺口**:§8.3 premortem 只有一句 —— 方法全文在 `devil-bias-comprehensive/reference/skill-04-decision-confirm.md`(三死因 + 概率 + 止损线);无「反怯懦 / 强势回避」的对偶 model(可补:损失厌恶的镜像 = 不行动的后悔),留全域体检。
- **消费方**:`devil-bias-comprehensive`(skill-49 必引 ≥3 model · skill-04 premortem · skill-81 贝叶斯更新 · skill-39 第二层思维 / 反向思考)· skill-38 / `sell-strategy-comprehensive`(可选)· `review-attribution-comprehensive` 月度审计(引用频次)。

## 14 · 2026-09-06 核(DEC-218 KB 体检 · 收口)

- **消费方**:`devil-bias-comprehensive`(SKILL.md 每判断引 ≥3 model · skill-04 premortem · skill-39 反向 / 第二层 · skill-49 · skill-81 贝叶斯 · skill-83 · skill-84 · skill-stress-test)· `position-health-comprehensive`(SKILL.md + skill-61 / 62:处置效应 / 损失厌恶 / 沉没成本)· `sentiment-style-comprehensive`(§1.6 FOMO · §1.7 双系统)· `review-attribution-comprehensive`(skill-44 · 月度审计引用频次)· `daily-workflow-comprehensive` SKILL.md(每次必引);`quant-regime` skill-90 只注明本库无因子内容。无代码读方。
- **读哪段**:§1 心理学 15 条(最高频)· §2 价值投资 · §6 概率 · §8 决策论;引用格式 `[KB:mental-models/INDEX.md:<model 名>]`,不引不存在的单文件(§10 从未 ship)。
- **四问**:① 逻辑 —— 40 处 v1 skill 编号 / ship 批次改成现役 cluster 与机制名(Kelly 半凯利 → 单股上限 · EV>0 句 → D7 卡面 · 5 stages 链式辩论 → 1 路挑战 agent · Stage 1 硬读 competence_grade → 周会分层温度计 · RFC → 拍板 · 权重 35% / 25% 删);② 数字 —— 本 INDEX 原无量化数字,本次补进的都带表源与日期(§1.1 / §1.4 / §1.6 / §2.12 / §3.2 / §5.4);**方向核对 `skill-recompute-baselines.md` §1 九条**:§1.1 损失厌恶与 §1.4 处置效应的旧「浮亏 ≥10% 决策 · 死扛 vs 砍仓」句落在「浮亏 X% = 卖出理由」那条被打反的读数上,已按 PG(回撤桶 ≤−30% t20 +3.2% / 58.6%)改写为「浮亏本身不是理由」;§2.12 情绪反向由「过热 = 卖 / 极冷 = 买」动作句改成 `cycle_phase` 读数;§5.4 信号成本加 PG 实测「信号弱」;其余七条(持仓榜 / 期指 / 基差 / T 字板 / 买一机构 / 接力链 / 资金流)与本库 model 句无交集,§3.2 接力链已带衰减读数;③ 格式与消费约定 —— 引用格式不变,§0 / §9「≥3 model」仍现役;④ 退役词 —— 北向 0 处,凯利 / EV / 持仓上限 / 三轨已改,`Skill 47` / `Skill 38 Dx` 等 v1 编号在 §1 ~ §8 清零(§9 ~ §12 是 2026-04 ship 记录,保留作沿革)。
- **可复核度**:PG(带表源与日期)/ 结构件。
