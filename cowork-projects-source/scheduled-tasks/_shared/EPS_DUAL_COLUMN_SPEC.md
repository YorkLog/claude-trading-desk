# _shared/EPS_DUAL_COLUMN_SPEC.md · 独立 EPS 系统自测 vs 券商共识双栏(人在环中)· DEC-144 1d/D2/D3

> ⭐ **DEC-144 钦定(2026-06-20 · 用户拍板双栏人在环中方向)· 权威档案 `docs/decisions/DEC-144-funnel-skill-eps-upgrade-2026-06-20.md`**(原施工单已归档 `docs/archive/proposals/FUNNEL-SKILL-EPS-UPGRADE-PROPOSAL-2026-06-20.md` · 只存档不维护)
> ⭐ **使用方(按需 inline Read · 不进 task 顶部常驻 anchor 省 live-read 税)**:
> 夜链重研位(`_shared/CHAIN_RESEARCH_RECIPE.md` 估值建模)+ **`daily_council`**(持仓判断与票卡论点的双栏 · 夜里裁决庭)。
>
> ⭐ **定位**:系统侧 `expected_profit` + `consensus_gap`(`active_directions`)已存在;本 spec 把埋在自由文本里的系统侧 EPS 判断升级为**可读 / 可对账 / 可裁决的双栏点估计**(`system_eps_forward` typed 落库 · DRIFT-01)。
> ⭐ **关联**:`_shared/AGENT_IDENTITY.md` §2(研究层 / 下注层两分 · RR 只印卡面与兑现腿 · DEC-218 D7)· DEC-134(反向证据门)· DEC-132 §19(source='scheduled_task' 纯度)· DEC-143(系统推荐 vs 个人失败隔离)· DEC-119(双门槛)· 哲学7(北极星)· 红线8(人在环中)

---

## 1 · 何时触发(按需 · 不全市场逐股)

对**带研究论点**的票触发(持仓 · 研判场交庭的票 · 方向内点火榜上有方向图论点的票 · 不全市场逐股)。周末 chain.md 已有估值锚的票引用继承,缺则现做。题材点火型短窗单**不消费**(EPS 与其时间尺度无关)。

---

## 2 · 输入维度(自下而上 build-up · 复用现成 skill · 不另起炉灶)

- `valuation-comprehensive`(reference `skill-17-dcf`)的 `fcff_forecast`(5y 增速 + 行业景气 + 公司 alpha)
- `earnings-comprehensive`(reference `skill-14-earnings-preview`)的 `preview_grade` + `surprise%`
- `industry_chain` Phase3 预期利润推算(涨价空间 / 毛利提升 / 产能 / 市占率渗透 / 单吨净利弹性 / BOM 占比 / 订单 forward)
- `valuation-comprehensive`(reference `skill-93-fcf-valuation-deep`)的 FCF / Owner Earnings

每条 build-up 假设**逐项标数据时效层**(L1-L9)。

---

## 3 · 输出结构 · 系统自测 vs 券商共识双栏并排(人在环中核心)

呈现层(industry_chain HTML 估值锚表 + 庭终稿「论据与数据」节)新增双栏:

| 列 | 内容 |
|---|---|
| **system_eps_forward** | bear/base/bull 三档 EPS + build-up 假设逐项(每条假设标数据时效层) |
| **consensus_eps** | `get_consensus_eps` 机构一致预期(覆盖券商数 + 上修/下修斜率;**空覆盖诚实标不伪造**) |
| **gap%** | system vs consensus 偏差 |
| **系统赌的关键假设 + kill_signal** | 这个 gap 押的核心假设是什么、什么信号一出就证伪 |

🔴 **落库结构逐字模板(ISSUE-0816G · 2026-08-17 补)** —— 写入端有 typed 守卫(DRIFT-01),
**下面三处不写就必被拒**:`fy` / `as_of` 必填、EPS 三档必须**嵌套在 `eps` 里**(禁顶层 `eps_base`):

```json
"system_eps_forward": {"fy": "2026", "as_of": "2026-08-17",
  "eps": {"bear": 1.2, "base": 1.8, "bull": 2.4},
  "method": "earnings", "key_assumption": "…", "kill_signal": "…"}
```
`method` 可省,给则 ∈ {dcf, earnings, chain}。三档可为 null 但**键必须在**。
*(为绕过 reject 而改塞自由文本 `basis` 会直接断掉 DEC-144 的 typed 落库,正是 DRIFT-01 要防的事。)*

🔴 **票级(2026-09-18 接全 · 用户拍板)**:同一结构也落 `key_stocks[].system_eps_forward` —— **每只拟入 key_stock 各一份**(写口同一 DRIFT-01 守卫,拒收文案带 `key_stocks[i](code)` 定位;方向级那份加 `code` 表明它是锚票的镜像)。机械层读票级:证据包 seg5 印「系统自测 FY PE(base · vs券商中位 gap%)」、方向页同环倍数与 F0 目标价格对券商同财年覆盖 <3 家的票回退票级 base 并标「系统自测·孤证」,没有票级数印「无系统自测」不猜;`eps_shadow_ledger`(18:12 日跑 · migration 0253)按 (code, fy, as_of) 快照做 §5 ② 的影子对账(周会 §3 读方表)。**§5「永不进自动数值项」不变**:三处回退都只上卡面。

用户在卡上裁:**采信系统 / 采信券商 / 存疑**(Authority B · 红线8 人在环中 · 系统从不自动下单)。

⭐ **D3 透明可分离(硬要求 · DEC-144)**:EPS 对推荐排序/标 buy 的影响必须**透明、可分离** —— 卡上显式标「本只排前/标 buy 因系统自测 EPS 比券商乐观 X% · 赌的关键假设=___ · 证伪信号=___」,使用户的拦截**精准**(针对具体逻辑而非黑箱分数)。用户看到系统决策逻辑/推理觉得有问题**主动拦截**即可。

---

## 4 · 防 LLM 瞎编假设(红队 M2:reverse-DCF 升为前置硬闸 · 非四闸平级)

build-up EPS 最大风险 = LLM 顺 thesis 编高 EPS(确认偏误)。匿名去锚/三态/共识当上限**治不了根本**(无券商覆盖标的护栏失效)。故重排:

1. **【前置硬闸】reverse-DCF 乐观体检** —— 用当前市值反推市场隐含 EPS/增速,**system_eps 显著高于隐含值 → 不进双栏主位,降为附注 + 强制 `Skill(skill="china-invest-skills:devil-bias-comprehensive")` (skill-39 魔鬼代言)复核**。🔴 **公式写死、机器算、读它不自算(2026-10-07 用户拍板 · 检查优化官 G2)**:每晚 20:03 `research_layer_fill` 落 `key_stocks[].reverse_dcf` —— 隐含 NTM EPS = 现价 ÷ 本票近 250 日有效 pe_ttm 中位(0<pe≤100 · ≥120 日);系统 NTM EPS = TTM EPS 按几何增速折到 12 个月(TTM → `system_eps_forward` 的 fy 年末;不足 1 年直接用 fy EPS)—— **不拿 TTM 倍数直比两年后的 EPS**(10-07 自造口径把高增速票按构造判未过,7 只里 4 只是假象);系统高出隐含 > 30%(`REVERSE_DCF_GAP_MAX`)⇒ `passed=false` = 未过;算不出(TTM 亏损 / 有效 PE 不足)如实 `passed=null` 不猜。证据包方向页「研究层」行印「reverse-DCF 未过 n/m」。⚠️ 倍数压缩中的高增速票(现 PE 远低于 250 日中位)会稳定判未过 —— 那正是「市场不信增速能延续」的读数,按本条降附注 + 复核,不是公式错。**这是唯一不靠 LLM 自报、有市场价当外部锚的真约束。**
2. 【辅助】匿名去锚:先不看券商目标价/现价 build-up。
3. 【辅助】三态:必出 bear/base/bull,非单点。
4. 【辅助】共识当上限:超券商 max X% 标「激进·需额外催化证据」。
5. **【红队 M2】0 券商覆盖标的**:`system_eps` 标注「**无外部锚·孤证**」,在卡上**视觉降权而非加分**(纠正"0 覆盖=加分"在估值数字上的误用 —— 加分只适用于"被忽视的发现价值",不适用于"无锚的 EPS 点估计可信度")。
6. **【红队 M2 边界·防误用】**:系统对未过 reverse-DCF / 0 覆盖无验证的 EPS 做降级标注,是**客观质量门,不是代入用户认知负担(v7.1 铁律1)**。铁律1 禁的是 Claude 主观替用户判断"他能不能承受信息",不禁系统做客观过滤。把系统**最不可靠**的点估计**最显眼**地推给用户裁判,才真违反铁律1精神。

---

## 5 · 🔴 与机器数值链 + 影子回测对接(红队评"整个 EPS 方案最对的地方"·必守 · DEC-198 后对接对象从 EV 换 RR,分层原则不变)

> 红队/基线结论(原 EV 时代 · 原理通用):**naive 把系统自建 EPS 直接喂进机器自动数值项 = 把"券商有偏低方差"换成"LLM 无方向高方差",标定前更不稳。** DEC-218 后机器数值项 = 卡面 RR 的目标价(取方向地图 `target_price`,缺则庭按 D7 默认目标:点火票一个板幅 / 方向票十日可达位),EPS 原始点估计**不直接**进 RR —— **分层仍然成立,不要破坏。**

**三道处置分层:**
1. **展示侧(双栏+人裁判)立即接** —— `system_eps` **永不直接进机器自动数值项**(原 EV · 现 RR 目标价),只供用户裁决。
2. **落库 + 事后对账(批3)** —— system_eps 落库(`active_directions.valuation_anchor` / `record_intraday_analysis.analysis_layer` · 🔴 typed 守卫见 DRIFT-01 防字段漂移),matured 后比 system_eps / consensus_eps / actual 三者偏差;**复用 `winrate_strata.py source='scheduled_task'` 过滤**(DEC-132 §19 纯度)跑影子回测,用券商覆盖足的标的标定 LLM EPS 系统性偏差(bias+方差)。
3. **回测达标才提权(批3·硬依赖回测达标)** —— 影子回测达标(LLM EPS 偏差收敛到券商同档)**前**,system_eps 不得作为方向地图目标价的**独立**输入(只能作背书之一);达标后才按校准后偏差逐步提权。

⭐ **D3 影子回测角色(DEC-144 v2)**:从"准入门槛(达标才让进)"→ **"信心计"**(后台持续记录系统自测 EPS vs 真实业绩偏差,告诉用户历史准度/偏乐观幅度)· 用"透明 + 人在环中"建战绩,不雪藏能力。
⭐ **键区分(防混淆)**:影子回测纯度键 = `source='scheduled_task'`;K7 失败沉淀落盘键 = `actually_executed`。两套不同维度键。

---

## 6 · 与研究层 / 下注层 + DEC-119 对接(DEC-218 D6 / D7)

- **研究层 · 方向图**:双门槛② "长期十倍跑道" 用 system_eps base/bull 档作**独立背书**。
- **下注层 · 机会法庭**:`realize_basis = earnings_window` / `chain_leadlag` 的单用 gap% 佐证兑现依据。
- **题材点火型短窗单**:不消费(EPS 与其时间尺度无关)。
- **DEC-119**:双栏"系统赌的关键假设"正是方向图论点"业绩兑现催化剂临界点"的可证伪表达。

---

## 7 · 🔴 D3 source / K7 分流声明(DEC-143 对账 · 禁污染个人库)

- system_eps 驱动的推荐 `source` **恒 `scheduled_task`**(系统漏斗产出 · 非用户执行)· `actually_executed=False`(AI 推荐 · 真买永远用户手动)。
- system_eps 相关的**失败反思**走 `knowledge-base/system-decision-lessons/`(带数据性质溯源横幅)· 🔴 **禁入 `knowledge-base/user_personal_decisions/`**(DEC-143:个人库只收 `actually_executed=True`/`user_dialogue` 真执行亏损 · 系统推荐冒充个人失败 = 反向污染防污染目录)。
- system_eps 落 `active_directions.valuation_anchor` / `record_intraday_analysis.analysis_layer`(系统研究表 · 无 `actually_executed` 列)· 与个人库**物理隔离**。

---

**本 spec = DEC-144 1d/D2/D3 独立 EPS 双栏人在环中 · system_eps 永不入机器数值项(卡面 RR 目标价 · 影子回测达标前)· reverse-DCF 前置硬闸 = 唯一外部锚真约束 · 任何修订同步 DEC-144 档案**
