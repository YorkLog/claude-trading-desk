"""`record_decision` 写库形状卡 —— 从 pydantic 模型机器生成,单一处落 `_shared/AGENT_IDENTITY.md` §4(DEC-238 ① · 2026-09-24)

## 治什么

一周 6 份裁决庭终稿登记 30 余条「执行偏差」,**全部**是「spec 写法 vs MCP 真实签名」
(`citations` 要 dict 不是 list · `cycle_phase_basis` 要 list · `data_source` 枚举 · `training_data_pct` 必填 · `reasons` ≤5)。
同一批错每晚重踩,AGENT_IDENTITY §4 写「拒收按 root_cause 改一次即过」,于是没人改 spec ——
**把偏差登记当成了修复**。三份 spec 各贴一份形状 = 三份镜像必漂(DEC-218 D11 一条规则一个家),
所以形状卡只有一处,而且由本脚本从 `DecisionInput.model_fields` 生成,`--check` 钉住「卡 = 当前模型」:
改了 MCP 签名没重生成 ⇒ 测试红(`tests/unit/test_record_decision_shape_card.py`)。

## 用法

    uv run python scripts/gen_record_decision_shape_card.py            # 写回 AGENT_IDENTITY §4 标记块
    uv run python scripts/gen_record_decision_shape_card.py --check    # 只核(漂 ⇒ exit 1 · 打印 diff 摘要)
    uv run python scripts/gen_record_decision_shape_card.py --print    # 只打印生成块

⚠️ 标记 `<!-- RD_SHAPE_CARD:BEGIN -->` / `<!-- RD_SHAPE_CARD:END -->` 之间由本脚本独占,手改会被下次覆盖。
「一句」列住 `CARD_HINTS`(人工精选 · 改提示改这里,不改 description 截断长度)。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, get_args, get_origin

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # 仓库根引导(scripts/ 直跑时 `src` 不在 path 上)
    sys.path.insert(0, str(ROOT))
TARGET = ROOT / "cowork-projects-source" / "scheduled-tasks" / "_shared" / "AGENT_IDENTITY.md"
BEGIN = "<!-- RD_SHAPE_CARD:BEGIN -->"
END = "<!-- RD_SHAPE_CARD:END -->"

#: 上卡的字段(spec 落库段真用到 + 有硬闸的)· 顺序即卡面顺序 · 加字段往这里加一行
CARD_FIELDS: tuple[str, ...] = (
    "action",
    "data_source",
    "source",
    "domain",
    "task_id",
    "stock_code",
    "stock_name",
    "decision_class",
    "confidence",
    "reasons",
    "falsification",
    "citations",
    "training_data_pct",
    "falsification_clauses",
    "disconfirming_evidence",
    "buy_case",  # DEC-316
    "incremental_evidence",
    "cycle_phase",
    "cycle_phase_basis",
    "game_q",  # DEC-262 C6
    "verdict_falsifier",  # DEC-262 C1
    "observe_resolver",
    "unknown_kind",
    "unknown_gap_sources",
    "realize_basis",
    "realize_window_td",
    "stop_loss_basis",
    "stop_loss_trigger",
    "stop_basis",  # DEC-341 结构止损口径(闭集 · touch 拒)
    "next_day_plan",  # DEC-341 次日预期表三支(盘中买入必带)
    "target_position_pct",
    "target_prices",
    "candidate_source",
    "direction_key",
    "parent_decision_id",
    "armed_triggers",
    "evidence_tag",
    "reason_class",
    "playbook_ref",  # DEC-283 K6
    "arrival_id",
    "offlist_code",
    "user_ack",  # DEC-287 D-2
    "basis_kind",  # DEC-287 D-1
    "basis_readings",
    "override_of",  # DEC-289 P6
    "override_basis",
    "substitute_of",  # DEC-289 P8
    "rotation_of",
    "hard_condition",
    "stubborn_grade",
    "greed_grade",
    "stubborn_score",
    "thesis_statement",
    "captured_from",
    "raw_dialogue_excerpt",
    "actually_executed",
    "quantity_pct",
    "quantity_shares",
    "price",
    "skills_invoked",
)

# 🪦 DEC-338 退场的取值名 —— 拼着写,免得把退场名当现行词留在生成器源码里(生成出的卡面文字不变)
_RET_OFFLIST = "offlist_" + "approved"
_RET_NEWFIRST = "line_new" + "_first"
_RET_BUYZONE = "buy_" + "zone"

#: 「一句」列 = **人工精选提示**(2026-09-24 40.4 审计:此前取 description 前 90 字截断,25 行里一半在句中被「…」掐断,
#:   读者拿到的是残句;description 全文 LLM 在工具面本来就看得到,卡上只放**会改变写法的那一句**)· 没写的字段留空
CARD_HINTS: dict[str, str] = {
    "armed_triggers": "只产 advisory 观察腿(executable 只经 `record_trade_plan`)· 每项键名是 **`type`**(above / below / event)**不是** `trigger_type` + `value` + `confirm` + `expiry`(2026-10-04 演练被拒两次)",
    "data_source": "本轮现调 MCP = `mcp_real` · 主要依据当日证据包 = `evidence_pack` · 禁自造字符串",
    "task_id": "cron 任务名 · 白名单闸门 10",
    "stock_name": "闸门 12 与 `stocks.name` 真核 · 禁凭 code 反推",
    "decision_class": "不传由代码推导;`execution` 只用于成交事实回报(必 `actually_executed=True`)",
    "confidence": "五件套之一 · 必答 · 1-10 整数(五行买入:顶层或 `basis_readings.confidence` 给一处 · 两处不一致拒 · 都没给拒 · C14)· 不进仓位",
    "reasons": "≥1 条 · **每条同一行带来源标签** `[MCP:…]` / `[PG:…]` / `[KB:…]` / `[HIST:…]` / `[WebSearch…]`(DEC-287 E-2 内容门 · 与 A2 同一把尺 · 无源的再多也不算)· 盘中五行买入(`desk_entry`)不传由写口从第 ① ② 行读数回填(C14 · 传了照收照核)",
    "falsification": "≥1 句(≥`FALSIFICATION_MIN_CHARS` 字)**或**给结构化 `verdict_falsifier`(DEC-287 E-2)· 可机器判的另走 `falsification_clauses` · 盘中五行买入不传由写口回填结构止损那一句、带 `stop_basis` 口径(缺省「跌破结构止损 X 后 15 分钟没收回 ⇒ 这笔的论点失效」· C14 订正:第 ⑤ 行反方是入场那一刻的反方,不进证伪)",
    "citations": "dict · 键按前缀归四类 · ≥1 条任一类(DEC-287 E-2)· **KB 只在夜链裁决段必含**(daily_council 的持仓判断 · weekly_review · 闸门 8)· 盘中五行买入不传由写口按所引读数回填(C14)· 值要真:KB = 真 knowledge-base 文件 · HIST = 真 decision_id(闸门 8b)",
    "training_data_pct": "可选(DEC-287 E-2 · 照存不核 · A2 机器算 · B.12-7 放掉 <0.10);传了须是 0~1 小数",
    "falsification_clauses": "每条 `{clause_no, text, due_days, condition:{metric, op, value, …}}` · 判不了的给 `mechanical:false` 照传",
    # DEC-262 批 4(2026-10-02)· C1 / C6 三件
    "verdict_falsifier": "observe / reject 候选裁决的结构化证伪(DEC-262 C1 · 闸门 20d' · 🔴 DEC-338 起庭不再裁候选 · 历史行 20:14 照旧求值、命中进庭的「上行证伪汇总」):与预案 falsifier 同形 `{kind:'price',op:'close_above'|'close_below',value,consecutive_days?,text}` / `leader_break{leader_code:6 位}` / `cluster_count{cluster_key,min_n_up,direction?}`(不写 direction = 跌破型 · `direction:'up'` = 上行型 · 只候选裁决收)· 求值严格:`close_above` 收盘 > value · `close_below` 收盘 < value(等于不算)",
    "observe_resolver": "可选(🔴 DEC-327 A-3 撤 DEC-262 C1 的必填与字数):出现什么读数就该改判 · unknown 行可与 `unknown_resolver` 同句(漏传自动沿用)",
    "game_q": "🔴 DEC-287 M-4 · daily_council 票级裁决(持仓行)答了 `cycle_phase` 就必答(闸门 20e):四键 `q1_who_made_this / q2_who_sells_to_me / q3_who_is_with_me / q4_who_takes_over` 每问一句带读数 · 答不出写 `unknown · 缺 <哪条读数>`(裸 unknown / 缺键拒)· 无「≥2 问」配额 · 只在票级",
    "disconfirming_evidence": "daily_council 买入类必带最强反方(DEC-341 起夜里场次不收买入类 · `_gate_night_no_buy_class` ⇒ 这一支不再出现) · 其余任务的达标却 `observe` / 降级时必带缩手反证 · DEC-316:≥1 条硬事实或本票筹码 / 资金 / 价量读数 · 只有群体基率拒收 · 盘中五行买入的反方写在第 ⑤ 行 `counter`",
    "buy_case": "反向证据门开口的 observe / reject 必带最强加强证据(同一把尺 · 找不到写「已查 X 未见 Y」· DEC-316)",
    "incremental_evidence": "同标的当日第 2 次及以上买入侧决策必传(闸门 17)· 并指 `parent_decision_id` 到前次",
    "cycle_phase": "D0 必答(五行买入 = 第 ② 行的段)· 🔴 DEC-287 E-1:只有 `distribute` 拒新买;`accumulate` / `unknown` 可买(unknown 必带 `unknown_kind` + `unknown_resolver`)",
    "cycle_phase_basis": "≥2 条 · 每条一句带读数 · 庭(`daily_council`)的票在当夜预裁榜上:写口自动前置两条机械读数,你传新增读数;机器段位 ≠ 你的段 ⇒ 至少 1 条(DEC-243 D2.1 软棘轮 · 只施于庭)· 盘中五行买入不必传(段的依据在第 ② 行 `stock.readings`)",
    "unknown_kind": "DEC-243 D2.2 闸门 20b · `cycle_phase='unknown'` 必填;段 ≠ unknown 时忽略不落账",
    "stubborn_grade": "DEC-244 D6 · 段 A hold 行必填(skill-61 四档);中 / 重 = 命中 · 连续 2 庭命中 ⇒ 闸门 22 贴档(只贴档不强制议案 · DEC-244 D6 · W1-E E.1)",
    "greed_grade": "DEC-244 D6 · 段 A hold 行必填(skill-62 四档 · 按目标达成度);强烈 / 顶部 = 命中",
    "stubborn_score": "DEC-244 D6 · skill-61 5 偏见综合 0~10(可选);≥ HOLD_MOTION_SCORE_MIN(5.0)= 命中",
    "unknown_gap_sources": "缺的输入源键 · 与证据包包头「输入覆盖表」的「输入类」列同名(`coverage_keys.COVERAGE_INPUT_KEYS`)· data_gap 必填 ≥1 · judgment 不点源",
    "realize_basis": "买入类必填 · 四选一(闸门 15)",
    "realize_window_td": "买入类必填 · ≤ `BET_WINDOW_MAX_TD`(闸门 15)· `1` = 买入次日",
    "stop_loss_basis": "`close` = 日收盘跌破 · `intraday` = 盘中触及 · 散文拒收",
    "stop_loss_trigger": "止损价(元)",
    "target_position_pct": "目标总权重 · 小数 0-1 **不是百分比** · 单只 ≤ `SINGLE_CAP` · 五行买入的股数上限由机器以损定仓算",
    "target_prices": "jsonb · 兑现腿 / 度量只读 `realize_target` 单键 · 三价必须是终裁值",
    "candidate_source": "市场主线票填 `market_mainline`(0256 起)· `r1_early`(写方 08-28 已停)/ `narrative_radar` / `sunday_briefing` 是已退役任务的历史值(CHECK 仍收 · 新决策别填)",
    "direction_key": "方向 slug · FK `active_directions`",
    "parent_decision_id": "上游决策 UUID · 议案答复 / 作战台卖出 · 做T 指令(= 段 A 持仓决策 · 写口据它预填五件套 DEC-283 K6)/ 当日第 N 次买入必带 · 五行买入(`desk_entry` · 含恐慌日的宽基)不挂父",
    "evidence_tag": "trim / reduce 必填四选一(闸门 14)· 其他 action 必须 None",
    "reason_class": "作战台两场每个动作必带(闸门 21):`desk_entry` = 盘中买入(新开与加仓)唯一依据类 · 五行 · 不挂父 · `basis_kind` ∈ discretion / user_insist;`playbook_clause` = 卖出 / 做T(引持仓剧本条款 · 带 `playbook_ref` · 挂段 A 父)· 买入一律 `desk_entry`(恐慌日的宽基也是 · 逆向账五行);`reading_shift` = 剧本外持仓卖出(只许卖减 · DEC-287 D-1);`"
    + _RET_OFFLIST
    + "` / `"
    + _RET_NEWFIRST
    + "` 🪦 DEC-338 退役 · 传了拒并指路 `desk_entry`;非指令动作五选一不带 · 其他 task 传了拒收",
    "playbook_ref": "🔴 DEC-283 K6 · `playbook_clause` 必带:触发了持仓剧本哪一条(如 `stop` / `falsification` / `sell_plan[1]` / `auction.miss`) · 写口核它在当日(或回退的最近一份)作战计划里 · `desk_entry` 不带",
    "arrival_id": "到价裁定回填(`desk_arrival_pending.id`)· 指令由到价引起时带,写口据它把待裁行结为已裁",
    "offlist_code": "⛔ 已退役(DEC-287 D-2 拆 6 位拍板码 · DEC-289 P8 清单外通道整体退役)· 传了忽略",
    "user_ack": "🪦 已退役(DEC-289 P8 · 随 `" + _RET_OFFLIST + "`)· 传了忽略",
    "basis_kind": "🔴 DEC-287 D-1 · 执行官指令必带:`discretion`(买入 = 五行;卖出 = 四样读数 + `intent`)/ `hard_clause`(只配 playbook_clause 卖出 ∧ 条款在剧本 · stop / falsification 另带 `hard_condition` 机器核)/ `reading_shift`(剧本外卖出 · ≥ READING_SHIFT_MIN 条 HH:MM 读数)/ 🔴 `user_insist`(DEC-332 §5.4 · 用户坚持而你有分歧 · 买卖都收 · 买入不带五行、五件套照写 · 快核底线照拦)",
    "override_of": "🔴 DEC-289 P6 · 推翻 B 类默认先验 ⊆ `override_protocol.OVERRIDE_KINDS`(执行官的五行买入还用得上的是 `hot_money_exit` · `bet_window`;`"
    + _RET_BUYZONE
    + "` 🪦 DEC-338 退役 · `climax_channel` · `new_burst_follower` 不必推翻)· 只对买入类 · 必与 `override_basis` 同带",
    "override_basis": "≥2 类独立筹码 / 资金结构读数(每条带数字)+ 一句主驱动或缝合主线不在退潮的读数(≥8 字 · 引证据包主驱动行的板块态 / `query_quick_review.line_state` · 写口自动附机器读数 `machine_line_state`,冲突照收、周会单列 · DEC-292)· 写口核 · 周会单列推翻单",
    "substitute_of": "🪦 已退役(DEC-338 · 梯队换车随替补名单退场)· 写口不读",
    "rotation_of": "🔴 DEC-289 P8 · 换仓:买腿带配对卖单决策 id(完整 UUID 或 ≥8 位前缀 · 落库解析成完整号)· 🔴 DEC-303 M1:卖的是庭判要清的仓 ∧ 卖单可成交 ∧ 本单金额 ≤ 卖单金额 ⇒ 买腿豁免当日 / 周停手线与档位上限(整仓换出时持仓数按换完后数);单只 / 快闸 / 冰点锁 / 所属线待分流 / 红旗 / 派发照拦",
    "stop_basis": "🔴 DEC-341 · 盘中买入的结构止损口径:`hold_15m` 跌破后 15 分钟没收回(缺省)/ `close` 收盘在其下;`touch` 拒并指路(结构止损不按盘中一碰认 · 一碰就走的是机器挂的灾难止损)· 落指令账 `desk_directives.stop_basis` · 规则 `stop.two_kinds`",
    "next_day_plan": "🔴 DEC-341 · 盘中买入(五行与用户坚持)必带次日预期表 `{beat:{if, do}, inline:{if, do}, miss:{if, do}, realize_target, gap_stop_pct, base_rate}` · 每支 `if` ≥8 字带数字或时点(写成 `<字典键> <比较符> <值> [@HH:MM]` 的机器编成条件存 `if_compiled`)· `realize_target` 高于申报价 · 只写旧的 `sell_rule` 拒 · 规则 `holding.next_day_three_branches`",
    "basis_readings": "随 `basis_kind`:买入 `discretion` ⇒ **五行** `{book, book_basis?, entry_class, line{line_key ∈ reason:/cluster:/board:/event:, readings}, stock{role, cycle_phase, confirm_form, fit, readings}, risk{driver, window_td, stop_anchor{kind, atr_multiple}, stop_note?, conviction, size_note, hold_today?}, counter{reading{key,v,as_of}}, distance{vs_vwap_pct, vs_prev_close_pct, vs_ignition_pct, ignition_td, as_of? 读这三格的那一拍 HH:MM}, flag_answers?, confidence?, first_seal?, gaps?}`(每条读数 `{key, v, as_of 'HH:MM', stance}` 机器按线表 / 成员表 / 板块强度榜核 · 规则 `desk.buy_five_lines`);卖出 `discretion` ⇒ `{tape_absorb, big_order_dir, sector_strength, order_book}` 每样一句含数字或时点 + `intent` 一句(≥20 字带数字);reading_shift ⇒ 列表 ≥ `READING_SHIFT_MIN` 条带 HH:MM;hard_clause ⇒ 可带 `condition_met`;user_insist ⇒ `{user_words, desk_view}`(可带 `book` / `book_basis` / `flag_answers`)",
    "hard_condition": "`hard_clause` 引 stop / falsification 必带 `{op ∈ below / above / close_below / close_above, value, observed, at}` · 写口对照快核 price_now / day_low / day_high(容差 HARD_CONDITION_TOL_PCT)· close_* 只在 ≥ CLOSE_CLAUSE_EARLIEST_HHMM 收",
    "thesis_statement": "1~2 句核心论点",
    "raw_dialogue_excerpt": "≤500 字 · 超长服务端截断留痕",
    "actually_executed": "定时任务一律 **False**(不传由写口改写 False 并回执 · 传 True 拒收 · 成交只走作战台 `record_execution`)· None 会走持仓分发(DEC-081)",
    "quantity_pct": "小数 0-1 **不是百分比** · 买入类 = 权益占比 · trim / reduce = 本次减幅(减半 → 0.50)· >1 直接拒",
    "quantity_shares": "真实成交股数 · 供持仓占比派生",
    "price": "盘中买入指令 = 申报价(必带 · 申报价 > 止损 > 0 · 止损须低于现价);成交事实回报 = 成交价;夜里不出买单,别为过闸硬填",
}

#: 模型之外的**硬闸事实**(代码里的判据 · 与 `record_decision.py` 同源 · 改闸要改这里)
GATE_NOTES: tuple[str, ...] = (
    "闸门 1 · 五件套**内容门**(🔴 口径变更 2026-10-14 · DEC-287 E-2):`decision_class != 'execution'`(含不传 = 分析判断类)⇒ "
    "`confidence` + `reasons`(≥1 条 · 每条带来源标签)+ 证伪(`falsification` 一句 **或** `verdict_falsifier` 结构化)+ `citations`(≥1 条)必填;"
    "`training_data_pct` 可选。只有 `decision_class='execution'`(成交事实回报 · 必 `actually_executed=True` · source ∈ user_dialogue / live_trading)豁免;"
    "盘中五行买入(`reason_class='desk_entry'`)的 `reasons` / `citations` / `falsification` 没传由写口从五行回填(裁定 C14 · 传了照收照核)。",
    "闸门 8 · `citations` 是 **dict**(键 = 来源类,值 = 引用列表 / 串),键按前缀归四类:"
    "`mcp` / `mcp_*` / `pg_*` ⇒ MCP;`ws` / `websearch*` / `*web_search*` ⇒ WebSearch;"
    "`kb` / `kb_*` / `knowledge*` ⇒ KB;`hist` / `historical*` / `*decision*` ⇒ 历史决策。"
    "**≥1 条归得进四类即过**(DEC-287 E-2);**KB 类只在研究层必含**(task_id ∈ daily_council / weekly_review 的候选裁决 / 持仓判断 · E-5 ②),"
    "作战台两场 / 哨兵 / 投研对话 / 成交回报免。别传 list,别用大写缩写当唯一键。",
    "闸门 8b · **值的真伪**(A1 · 2026-09-28 拍板 · 成交回报豁免):KB 类每条文本必须指向 `knowledge-base/` 下**存在的文件**"
    "(前缀可省 · 可带 `#锚点` / `:L12` / ` · 备注` · 大小写与磁盘一致 · 目录要引到具体文件);skill 名 / spec / `_shared/…` / "
    "证据包 / 终稿**不是 KB** ⇒ 挪到不计类的键(`skill` / `spec` / `report`)或证据包进 `pg_evidence_pack`;"
    "HIST 类每条引 `decisions.<decision_id>`(完整 UUID 或唯一 ≥8 位前缀 · 写口连库核存在);"
    "本类确实无可引 ⇒ 一条 `该类无可引 · <原因>`,不拿别类引用凑。",
    "`training_data_pct` 可选(DEC-287 E-2 · 照存不核;DEC-219「数据类陈述零训练数据」由 A2 机器读数守)· 传了须是 **0~0.10 的小数**不是百分数。",
    "`reasons` **≥1 条且每条同一行带来源标签**(`[MCP:…]` / `[PG:…]` / `[KB:…]` / `[HIST:decisions.…]` / `[WebSearch…]` · 无源的再多也不算 · DEC-287 E-2);`falsification` **≥1 句** 或 `verdict_falsifier` 结构化;可机器判的 1~2 条另走 `falsification_clauses`(list[dict] · `{metric, op, value}`)。",
    "`cycle_phase_basis` 是 **list[str]**(每条一句带读数),不是一段散文;传了 `cycle_phase` 就该传它(盘中五行买入除外:段的依据在第 ② 行)。",
    "写口拒收按回执 `root_cause` 改一次即过;**同一参数第二次被拒 = 本卡漂了**(改了 MCP 签名没重生成)⇒ 登 `manage_pending_work`(defect)交 Code 会话,不在终稿反复登记「执行偏差」。",
)


def _literal_values(ann: Any) -> list[str] | None:
    """Literal[...] / Optional[Literal[...]] ⇒ 值列表;其余 None."""
    origin = get_origin(ann)
    if origin is None:
        return None
    args = get_args(ann)
    if str(origin).endswith("Literal") or getattr(origin, "__name__", "") == "Literal":
        return [str(a) for a in args]
    # Optional[Literal[...]] / Union
    for a in args:
        vals = _literal_values(a)
        if vals is not None:
            return vals
    return None


def _type_label(ann: Any) -> str:
    vals = _literal_values(ann)
    if vals is not None:
        return "枚举 " + " / ".join(f"`{v}`" for v in vals)
    s = str(ann).replace("typing.", "").replace("<class '", "").replace("'>", "")
    s = s.replace("Optional[", "").rstrip("]") if s.startswith("Optional[") else s
    s = s.replace(" | None", "")
    return f"`{s}`"


def _constraints(field: Any) -> str:
    out: list[str] = []
    for m in field.metadata:
        t = type(m).__name__
        v = getattr(m, "min_length", None)
        if t == "MinLen":
            out.append(f"≥{v}")
        elif t == "MaxLen":
            out.append(f"≤{getattr(m, 'max_length', '?')}")
        elif t in ("Ge", "Gt", "Le", "Lt"):
            sym = {"Ge": "≥", "Gt": ">", "Le": "≤", "Lt": "<"}[t]
            out.append(f"{sym}{getattr(m, t.lower())}")
        elif t == "_PydanticGeneralMetadata" and getattr(m, "pattern", None):
            out.append(f"pattern `{m.pattern}`")
    return " · ".join(out) if out else "—"


def build_card() -> str:
    from src.mcp_servers.record_decision import DecisionInput  # noqa: PLC0415 · 只在生成时导入

    fields = DecisionInput.model_fields
    missing = [f for f in CARD_FIELDS if f not in fields]
    if missing:
        raise SystemExit(
            f"CARD_FIELDS 里有模型没有的字段:{missing} —— 字段被删 / 改名了,先改本脚本"
        )
    lines = [
        BEGIN,
        "#### 4.x · `record_decision` 写库形状卡(**机器生成 · 唯一一处** · `scripts/gen_record_decision_shape_card.py` · DEC-238 ①)",
        "",
        "> 三份 spec 的落库段**只引用本卡不另抄**;工具名 / 签名以 MCP description 为准,本卡是它的**形状摘录**,"
        "由 pydantic 模型生成,`--check` 钉住「卡 = 当前模型」;「一句」列是人工精选提示(只写会改变写法的那一句 · 全文看工具 description)。",
        "",
        "| 字段 | 类型 | 必填 | 约束 | 一句 |",
        "|---|---|:-:|---|---|",
    ]
    for name in CARD_FIELDS:
        f = fields[name]
        req = "✅" if f.is_required() else "—"
        lines.append(
            f"| `{name}` | {_type_label(f.annotation)} | {req} | {_constraints(f)} | {CARD_HINTS.get(name, '')} |"
        )
    lines.append("")
    lines.append("**硬闸(代码判据 · 与卡面同源)**:")
    for n in GATE_NOTES:
        lines.append(f"- {n}")
    lines.append(END)
    return "\n".join(lines)


def _splice(text: str, block: str) -> str:
    if BEGIN not in text or END not in text:
        raise SystemExit(f"{TARGET} 缺标记 {BEGIN} / {END} —— 先在 §4 末尾放一对标记")
    head, rest = text.split(BEGIN, 1)
    _old, tail = rest.split(END, 1)
    return head + block + tail


def current_block(text: str) -> str | None:
    if BEGIN not in text or END not in text:
        return None
    return BEGIN + text.split(BEGIN, 1)[1].split(END, 1)[0] + END


def check(text: str | None = None) -> tuple[bool, str]:
    """卡是否与当前模型一致 · 返 (ok, 摘要)."""
    text = text if text is not None else TARGET.read_text(encoding="utf-8")
    cur = current_block(text)
    new = build_card()
    if cur is None:
        return False, "AGENT_IDENTITY 缺形状卡标记块"
    if cur.strip() == new.strip():
        return True, "形状卡与当前模型一致"
    cur_l, new_l = cur.splitlines(), new.splitlines()
    diff = [ln for ln in new_l if ln not in set(cur_l)][:6]
    return False, "形状卡漂了 · 模型侧多出 / 改动的行(前 6):\n  " + "\n  ".join(diff)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--print", action="store_true", dest="print_only")
    a = ap.parse_args(argv)
    if a.print_only:
        print(build_card())
        return 0
    if a.check:
        ok, msg = check()
        print(("✅ " if ok else "🔴 ") + msg)
        return 0 if ok else 1
    text = TARGET.read_text(encoding="utf-8")
    new_text = _splice(text, build_card())
    TARGET.write_text(new_text, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.relative_to(ROOT)} · {len(build_card())} 字符")
    return 0


if __name__ == "__main__":
    sys.exit(main())
