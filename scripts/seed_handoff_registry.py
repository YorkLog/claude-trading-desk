"""交接边台账首灌(R13 · 2026-08-17)· **登记本身就是审计**.

    uv run python scripts/seed_handoff_registry.py            # dry-run
    uv run python scripts/seed_handoff_registry.py --apply

## 🔴 范围:只登记 `docs/generated/TABLES.md` **结构上看不见**的那些边

`TABLES.md` 已经把「157 表 × 写方 × MCP 读 × 证据包 × L1/L2/L3」全量机器生成,
而且每次 ship 重跑。在这里再抄一遍 PG 表边 = 铁律 40.3 #1「能引用就不要复制」的反面,
必漂。⇒ 入册判据(命中任一即登记):

1. **载体不是 PG 表**(`var/` 文件 / KB markdown / git / `spaces.json` / 沙箱 / 飞书卡 / HTML)
2. **中间有人工动作**(`human_step`)
3. **下游读到旧数据不报错**(`stale_is_silent`)—— 🔴 三条里最毒的一条

机器筛出的候选面(2026-08-17 真跑):146 job / 73 模块中 **29 个模块**产物触及非 PG 载体;
11 个 enabled Cowork 任务全部入册(它们的产物几乎全是文件/卡)。

⚠️ **两条 `handoff_kind='pg'` 的边不违反「不登记 PG 表边」**(2026-08-17 补 · 防被后续会话清掉):
被排除的是**表 → 消费方**那种边(`TABLES.md` 已全量机器生成)。B 段那两条是
**外部供应商 feed → PG** —— `TABLES.md` 答「谁写谁读这张表」,答不了
「iFinD 真给了 151 根而我们解析后剩 0 根」。那正是它结构上看不见的地方。

## 边级五问(每条边登记时逐条答 · 答不出③④ 就先别改那条链)

1. 起点对不对 —— 上游拿到该有的输入了吗
2. 产出真有吗 —— 有产物、且新鲜
3. 🔴 **落点 = 读点吗**
4. **消费真发生吗 —— 读方读到的是最新的吗**
5. 🔴 **断了会有人知道吗**

`chain.md` 那条边 ①② 全绿、③④⑤ 全红,而所有既有自检问的都是 ①②。

## 契约九列(0152 · PLAN 阶段0.2 新增 · **全部必填,没有默认值**)

五问抓的是**断边**;九列抓的是**变形边** —— 边通着,值变了。
`unit` / `kind` / `display_name` / `distribution_check` / `gate_reads_it` /
`coverage_expect` / `missing_semantics` / `calc_method` / `answers_question`。

🔴 **不给默认值是刻意的**:给了,「每行九列非空」这条验收判据就恒真。
写不出的如实写 `'manual'` / `'unknown'` / `'n/a'` —— 那是**考虑过的答案**,
与「没人填过」(NULL)在语义上必须分得开。

⚠️ 大部分边是**载体边**(搬文件 / 搬 spec / 搬指令),它们本来就不产标量 ⇒
`unit='n/a'` · `kind='carrier'` · `distribution_check='manual'` 是**正确答案不是偷懒**。
真正带数值的那几条(下面 6 条)才写得出 `sql:` 分布判据。

## verify 判据

沿用台账那套(`src/fetch/issue_verify.py::run_one`):
`sql:` / `pytest:` / `absent:` / `exists:` / `fresh:` / `manual`。
🔴 **写不出就如实写 `manual`,不许拿恒真判据占位** —— 那会让系统把断掉的边报成健康。

## 分布判据(`distribution_check`)的返回契约

单行 · 列名固定 `lo` / `hi` / `n_distinct` / `n_null` / `n_total`。
🔴 **必须先按业务键去重再算分布** —— 施工当天两条首版判据都因为没去重而会报假红:
「每天 bar 根数」lo=hi=241(**满交易日的健康值**)· `mkt_l` 是市场级量存在个股表里
(同 slot 每只票必然同值)。宽判据误伤比没判据更坏(铁律 38④)。
"""

# ruff: noqa: C408 · 边清单刻意用 dict(k=v) 而非字面量 —— 26 条边逐条带 note + 契约九列,
#                     kwargs 形式与 upsert_edge 签名一一对应,改字面量后可读性明显更差
from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.db.handoff_registry import CONTRACT_COLUMNS, upsert_edge  # noqa: E402
from src.db.pool import db_session  # noqa: E402


EDGES: list[dict[str, Any]] = [
    # ── 总设计师三条产出线(交接件的核心)────────────────────────────
    dict(
        edge_key="industry_chain_research→chain_drafts→KB",
        producer="industry_chain_research(周锚日下午 · 接力第二棒 · DEC-315)",
        consumer="knowledge-base/industry-supply-chain/*/chain.md → 下游 sub-agent Read",
        artifact="var/cowork_outputs/chain_drafts/*_draft.md → knowledge-base/industry-supply-chain/",
        handoff_kind="kb",
        human_step=False,  # 2026-08-17 已改机器(chain_archive job 06:00)
        stale_is_silent=True,
        expected_freshness_days=8,
        verify="fresh: knowledge-base/industry-supply-chain/*/chain.md @ 10",
        unit="n/a",
        kind="carrier",
        display_name="产业链链图 chain.md",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="11 条 active 方向各一份 · 归档链修好后覆盖 8/11",
        missing_semantics="not_applicable",
        calc_method="LLM 深研产草稿 → chain_archive 结构校验(锚定头)→ 搬 KB",
        answers_question="research_input",
        note=(
            "🔴 本条是全部教训的原型:断 44 天而所有自检全绿。三层真因 —— ① 归档是人工环节;"
            "② 07-19 拍板⑫ 改文件名 `_draft` 后缀而归档器锚在 stem 上(即使有人跑也归 0 份);"
            "③ spill 落盘那行没写锚定头要件(spill 稿系统性缺头)。三层已全治。"
            "五问:①✅ ②✅ ③❌→✅ ④❌→✅ ⑤❌→✅(进 18:20 日报 + STALE 不变量)"
        ),
    ),
    dict(
        edge_key="industry_chain_research→key_stocks→覆盖面",
        producer="industry_chain_research(record_active_direction 写 key_stocks)",
        consumer="事件扫描 / 证据包度量 / 筹码画像 / 日内回补(四读方**直读** key_stocks)",
        artifact="active_directions.key_stocks",
        handoff_kind="spec",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=8,
        # ⭐ 2026-08-29(#268)· 判据从 `coverage_universe` 改锚到**源表** `active_directions`。
        # 🔴 不改会造出一条**我自己制造的假红**:同步写方本轮撤下,而这条判据核的是
        #    同步表的 `added_at` ⇒ 2026-09-05(最后一次入册 08-27 + 8 天)必然转红,
        #    而那时系统一切正常。**删一个写方,要顺手 grep 谁在期望它有值**
        #    —— 本条就是那个「期望它有值」的东西。
        # 语义没变:这条边问的一直是「研究判断有没有真的传导到产能」,
        # 只是中间那张同步表没了,现在直接问源表。
        verify="sql: SELECT max(updated_at)::date > CURRENT_DATE - 8 FROM active_directions "
        "WHERE status = 'active'",
        unit="days",
        kind="fact",
        display_name="研究名单(active_directions.key_stocks)更新天龄",
        # 🔑 分布判据锚**每链的重点票条数**,不锚更新日期。
        #
        # ⚠️ 首版(2026-08-29)锚的是 `count(DISTINCT updated_at::date)`,当场变红 ——
        #    而那是**我自己造的恒红**:主线研判场每晚**同批**更新全部 active 链,
        #    ⇒ 12 条的 updated_at 结构上必然同日 ⇒ `n_distinct` 永远 = 1。
        #    旧判据锚在 `coverage_universe.added_at` 上不红,只是因为那张同步表的行
        #    是**跨多天累积**的;换了对象却照抄形状 = 把一个恰好成立的巧合当成了判据。
        # 🔑 本检查器自己的文档早写了正解:「**先按业务键去重再判分布**」——
        #    对这条边,业务键是**链**不是日期。
        #
        # 换成条数之后它抓的是真病:**名单空掉 / 冻成同一个值**。
        # @2026-08-29 实测 12 条链的 key_stocks 条数 = 0,0,3,3,3,4,5,5,7,8,10(+1 retired)
        # ⇒ lo=0 hi=10 分布健康;而「全部为 0」或「全部同值」会当场变红,那才是该红的。
        # ⚠️ 顺带记一个真读数:`precious_metals_chain` 与 `defense_military_chain`
        #    当前 key_stocks **为 0** —— 两条 active 链没有任何重点票(lo=0 的来源)。
        distribution_check=(
            "sql: SELECT min(jsonb_array_length(COALESCE(key_stocks,'[]'::jsonb))) lo, "
            "max(jsonb_array_length(COALESCE(key_stocks,'[]'::jsonb))) hi, "
            "count(DISTINCT jsonb_array_length(COALESCE(key_stocks,'[]'::jsonb))) n_distinct, "
            "count(*) FILTER (WHERE key_stocks IS NULL) n_null, count(*) n_total "
            "FROM active_directions WHERE status = 'active'"
        ),
        gate_reads_it=True,  # 事件扫描面 / 证据包度量 / persona 打分宇宙都读它
        coverage_expect="全部 active 方向的 key_stocks 并集(@2026-08-29 真值 50 只 · "
        "并入持仓与候选池后事件扫描面 260 只)",
        missing_semantics="not_collected",
        calc_method="record_active_direction 写 key_stocks → 四读方直读(无中间表)",
        answers_question="research_input",
        note=(
            "🔴 **本条的历史值得留**:2026-08-17 之前判断落在 `active_directions`、产能读 "
            "`coverage_universe`,而**两表之间没有任何东西** —— 名单 32 行全部 "
            "added_at=2026-08-02 此后零写入,51 只 key_stocks 里 21 只产能看不见,"
            "`design_A §层4` 写的「周会裁定 Tier A 名单进出」**一次都没发生过**,"
            "因为没有任何机器在核它有没有发生(铁律 43.2:靠人记得 ⇒ 换载体)。"
            "⚠️ 2026-08-17 R1 建同步线接上(名单 32→53)· "
            "⚠️ 2026-08-29(#268)四读方改**直读源表**,同步线撤下 —— "
            "断点用更直接的方式治好了,中间表转为只读归档。本判据同批改锚到源表,"
            "否则会在 09-05 自己变红(而系统正常)。"
        ),
    ),
    dict(
        edge_key="industry_chain_research→HTML深度报告→用户",
        producer="industry_chain_research",
        consumer="用户(飞书终稿卡后的 HTML 附件 · 深度表并进过程附录 · 2026-11-01)",
        artifact="var/cowork_outputs/_work/industry_chain_research-<YYYYMMDD>-depth.md",
        handoff_kind="file",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=8,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="产业方向深度表",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每次深研一份",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · 深度表并进终稿 HTML 过程附录)",
        answers_question="research_input",
        note=(
            "人读的东西没有机器判据能证明「读了」。⚠️ 曾因写 `outputs/` 而非 "
            "`var/cowork_outputs/` 造成零人可见(ISSUE-0814A2),现由 `orphan_output_patrol` "
            "每 60s 巡检归位 —— 那是本条边的⑤。"
        ),
    ),
    # ── 月度/季度知识资产(E2/E3 · 与 chain.md 完全同型且更隐蔽)──────
    dict(
        edge_key="weekly_review月末档→monthly-attribution",
        producer="weekly_review(当月最后一个周日)",
        consumer="knowledge-base/monthly-attribution/<YYYY-MM>.md",
        handoff_kind="kb",
        artifact="knowledge-base/monthly-attribution/*.md",
        human_step=False,
        stale_is_silent=True,
        expected_freshness_days=40,
        verify="fresh: knowledge-base/monthly-attribution/[0-9]*.md @ 40",
        unit="n/a",
        kind="carrier",
        display_name="月度归因档",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每月一份",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · LLM 写 KB markdown)",
        answers_question="research_input",
        note=(
            "E2:目录 06-10 起零更新,全仓 grep 零引用。**月度董事会确实在做**"
            "(Agent 调 review-attribution-comprehensive),但**没有任何可执行指令要求写进这个目录** "
            "⇒ 做了,没落地。2026-08-17 已在 INSTRUCTIONS 补硬落点指令 + `read_monthly_actions` 机器账。"
            "⚠️ 2026-07 之前的缺口是判据造成的(旧月末判据 2026 全年只触发 1 次),用户拍板不补。"
            "⚠️ **本条会持续报 BROKEN 到 2026-08-30**(第一次能满足判据的月末档)—— 要看的是那天之后还红不红。"
        ),
    ),
    dict(
        edge_key="weekly_review月末档→competence_circle",
        producer="weekly_review(当月最后一个周日 · Agent 调 review-attribution-comprehensive 能力圈 reference)",
        consumer="knowledge-base/user_personal_decisions/competence_circle/evolution.md",
        artifact="knowledge-base/user_personal_decisions/competence_circle/evolution.md",
        handoff_kind="kb",
        human_step=False,
        stale_is_silent=True,
        expected_freshness_days=40,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="能力圈演化档",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每月追加一段",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边)",
        answers_question="research_input",
        note=(
            "E3:06-20 起零更新。落点写在 **skill 描述**里(「写 evolution.md」),而 "
            "**skill 是方法论不是执行指令** ⇒ 没有任何 spec 要求写。"
            "判据写 manual 是因为 `fresh:` 只看 mtime,而 mtime 会被 git checkout 重置 —— "
            "真判据在 `ops_digest::read_monthly_actions`(查正文里有没有该年月段)。"
        ),
    ),
    dict(
        edge_key="weekly_review季末档→quarterly-attribution",
        producer="weekly_review(3/6/9/12 月的月末档)",
        consumer="knowledge-base/quarterly-attribution/<YYYY-QX>.md",
        artifact="knowledge-base/quarterly-attribution/*.md",
        handoff_kind="kb",
        human_step=False,
        stale_is_silent=True,
        expected_freshness_days=100,
        verify="fresh: knowledge-base/quarterly-attribution/[0-9]*.md @ 100",
        unit="n/a",
        kind="carrier",
        display_name="季度归因档",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每季一份",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边)",
        answers_question="research_input",
        note=(
            "与 E2 同型 · 目录只有 06-10 的 README。"
            "⚠️ **登记时自纠**:判据首版写 `*.md`,把 README.md 也算成归因档 ⇒ 季度这条读成 ok = **假绿**"
            "(月度那条只因 README 68 天 > 门 40 才碰巧报红)。已改 `[0-9]*.md` 只认日期命名的档。"
            "⚠️ **本条会持续报 BROKEN 到 2026-09-27**(第一个季末档)—— 预期红,别去修。"
        ),
    ),
    dict(
        edge_key="weekly_review产物里的待拍板结论→pending_work",
        producer="weekly_review(任何产出「建议改 spec / 缺口 / 待拍板」的段落)",
        consumer="PG pending_work → daily_council 段1 必办队列",
        artifact="manage_pending_work 一条",
        handoff_kind="spec",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="待拍板结论 → pending_work",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="产物里每一条「该登记」的结论",
        missing_semantics="unknown",  # 🔴 漏登记的那些,系统结构上看不见 ⇒ 如实标 unknown
        calc_method="n/a(LLM 判断 → MCP 写表)",
        answers_question="infra",
        note=(
            "🔴 E8 的通用形:07-26 那份产物正文里写着「登记一个 spec 缺口给用户拍板」"
            "(就是月末判据那条),而**没有任何机制把它捞出来 ⇒ 静默躺 22 天,7 月月度动作整月丢失**。"
            "2026-08-17 已在 INSTRUCTIONS 加硬出口条款。判据只能 manual —— "
            "机器判不出「这份产物里有没有该登记而没登记的结论」。"
        ),
    ),
    # ── 每日执行链的文件交接(全部 stale_is_silent)──────────────────
    # 🔴 DEC-218 D13 / D5(2026-09-05 · 阶段 3 第 3 批 b):「daily_council→seg文件→次日执行层」边已删 ——
    #    消费方 intraday_t_plan / dossier_pipeline_rush 均已退役,seg 文件改住 `_work/`(推送器不扫);
    #    庭的对外终态只剩 `daily_council-<庭日>-final.md`(下方「三份终稿→哨兵/night_chain_status」边)。
    dict(
        edge_key="endgame_plan→尾盘预案文件→14:48扳机",
        producer="endgame_plan(北京 14:00)",
        consumer="close_trigger 14:48 机械扳机 + 卡三",
        artifact="var/cowork_outputs/endgame_plan-<YYYYMMDD>-plan.md + PG trade_plans",
        handoff_kind="file",
        human_step=False,
        stale_is_silent=False,
        expected_freshness_days=2,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="尾盘预案",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每交易日一份(无预案时可为空)",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · 扳机真源在 PG trade_plans)",
        answers_question="when_to_buy",
        note="扳机走 PG `trade_plans`(武装时参数冻结),文件只是留痕 ⇒ 读到旧文件不会影响执行。",
    ),
    # ── DEC-218 D4(2026-09-04)· 夜链死活这条边(接替已删的四个看门 + 冻结的 cowork_task_runs)──
    dict(
        edge_key="LLM终稿首行→night_chain_status→night_chain_runs",
        producer="mainline_review / daily_council / overnight_sentinel(LLM 任务自己写终稿首行 MR_STATUS:/SEG_STATUS: 的 DONE 行 + ts)",
        consumer="night_chain_status 08:50(读首行 · summary_ts_fresh 单一判据 · 各槽一行退 · 会话死因串)→ night_chain_runs 一槽一行 + 一张 D 类卡",
        artifact="var/cowork_outputs/<task>-<日>-final.md(哨兵 -card1*.md / 尾盘 -plan.md 仍兼容 · -summary.md 已退役)+ _work/<task>-<庭日>-retreat-<HHMM>.md + PG night_chain_runs",
        handoff_kind="file",
        human_step=False,
        stale_is_silent=False,
        expected_freshness_days=2,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="夜链终态 → 死活账本",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每开庭夜三任务各 ≥1 行(槽数 = Layer 2 cron 小时列表 · 首夜 N5)",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · 0-LLM 只读终稿不写终态 · D14 #4)",
        answers_question="infra",
        note=(
            "🔴 「读到旧的不报错」正是这条边的病:STALE_SUMMARY(补跑写了旧 ts)不当 DONE;"
            "会话停了、无终稿、无一行退 = `silent`,与 `done` 必须分得开。"
            "写方永不写终态(`tests/unit/test_no_fabricated_terminal_state.py`)。"
        ),
    ),
    # (night_chain_runs → ops_digest 是表→读方的管道边,归 docs/generated/TABLES.md;本台账只收「值有风险」的 pg 边)
    dict(
        # edge_key 沿用旧名(历史核对结果按它挂;生产方两次换了,名字没跟 —— 看 producer 不看 key)
        edge_key="eod_log→用户回答→decisions",
        # 🔴 2026-10-18(审计 D-7):producer 原「eod_log(北京 15:30 提问)」已退役;成交事实入口改为作战台 / 投研对话的
        #    `record_execution`(decision_class=execution)。
        # 🔴 2026-11-23(台账 #1263 · 清旧台账):DEC-332 执行官直接成交期(11-12 起)成交改由机器按执行官指令记
        #    (`desk_fill` 即时成交 / `desk_auto_fill` 每分钟挂单扫 → `execution_book.book_execution` · fill_source=auto),
        #    记在**指令那一条决策行**(actually_executed=TRUE · decision_class 是指令自己的类)+ `desk_directives` 成交四列;
        #    「用户报成交」那条路随之退役,`record_execution` 只剩应急更正。旧判据只数 decision_class='execution' 的行
        #    (11-06 后一行没有)⇒ 11-17 起天天 broken,而机器 11-18 记的那笔成交它看不见 = 测的是已退役的那条路(铁律 45.3)。
        #    ⇒ 判据改核现役这条边会怎么断:**直接成交期内,今天以前的指令有没有停在「在途」过夜**(收盘那拍 / 次日首拍没跑 ⇒
        #    挂单永远不终态、面板一直显示挂单中)、**标了成交的指令决策行有没有记上 actually_executed**(两本账对不上)。
        producer="作战台执行官指令(DEC-332 直接成交期 · 2026-11-12 起)→ desk_fill 即时成交 / desk_auto_fill 挂单扫(0-LLM · 每分钟)· 应急更正 = record_execution(fill_source=user_report)",
        consumer="PG decisions.actually_executed(指令那一条决策行)+ desk_directives 成交四列 → 账本 / 三段账 / 自评 / 学习闭环",
        artifact="PG decisions · desk_directives",
        handoff_kind="spec",
        human_step=False,  # DEC-332 起机器记成交;人只在应急更正时介入
        stale_is_silent=True,  # 挂单扫没跑 ⇒ 指令一直「挂单中」,不报错
        expected_freshness_days=7,
        verify=(
            "sql: SELECT NOT EXISTS (SELECT 1 FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
            "WHERE dd.trade_date >= DATE '2026-11-12' AND dd.trade_date < CURRENT_DATE AND d.voided_at IS NULL "
            "AND COALESCE(dd.user_response, '') <> 'vetoed' "
            "AND ((d.actually_executed IS NOT TRUE AND (dd.fill_status IS NULL OR dd.fill_status = 'resting')) "
            "OR (dd.fill_status = 'filled' AND d.actually_executed IS NOT TRUE)))"
        ),
        unit="n/a",
        kind="fact",
        display_name="成交事实(执行官指令 → 机器记成交)",
        distribution_check="manual",
        gate_reads_it=True,  # 账本 / 学习闭环 / 校准全靠它
        coverage_expect="直接成交期内每条执行官指令当日落终态(filled / expired_unfilled / withdrawn)· 成交的指令决策行 actually_executed=TRUE",
        missing_semantics="not_collected",  # 🔴 指令停在在途 ≠ 那天没成交,是「没记」—— 两者绝不能混
        calc_method="n/a(0-LLM 记账 · desk_fill / desk_auto_fill → execution_book.book_execution · 15:00 后 expire_unfilled · 次日首拍 expire_overdue 补标)",
        answers_question="infra",
        note=(
            "🔴 系统账本里唯一的成交事实入口(DEC-332 · 系统不下真实委托,账本记的是机器按指令记下的成交)。"
            "挂单扫不跑(电脑没开 / 调度停)⇒ 指令停在「挂单中」而不报错;本判据核今天以前的在途指令与两本账是否一致。"
            "⚠️ 没有指令的日子判真 —— 执行官整天不下指令不是断边(作战台停着时也是这样)。"
        ),
    ),
    # ── 载体层(spec / 指令 / skill 的交接 · 全是跨载体高危)──────────
    dict(
        edge_key="INSTRUCTIONS(git)→spaces.json→LLM系统提示",
        producer="cowork-projects-source/<project>/INSTRUCTIONS.md(git)",
        consumer="Cowork LLM 的 system prompt",
        artifact="%APPDATA%/Claude/.../spaces.json 的 instructions 字段",
        handoff_kind="layer2",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="pytest: tests/unit/test_instructions_drift.py",
        unit="n/a",
        kind="carrier",
        display_name="Project INSTRUCTIONS(第9层载体)",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="10 space 全量",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · Claude 原子注入 + 用户重启)",
        answers_question="infra",
        note=(
            "Claude 可原子注入,**但必须用户重启 Cowork 才生效**,且 daemon 内存态会回写。"
            "⑤ 由 `instructions_drift_check`(每日 16:40)兜 —— 这条边**有**告警,是少数五问全绿的。"
            "⚠️ 2026-07-05 曾 10 space 全漂,真教训是**当时没有对账机制**,不是「只能人工粘贴」。"
        ),
    ),
    dict(
        edge_key="Layer3spec(git)→Layer1stub→daemon",
        producer="cowork-projects-source/scheduled-tasks/<task>/SKILL.md(git)",
        consumer="Cowork daemon cron fire 时读的 Layer1 stub → LLM 初始 prompt",
        artifact="C:/Users/you/Documents/Claude/Scheduled/<task>/SKILL.md",
        handoff_kind="layer2",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="任务 spec(三层 storage)",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="全部 enabled task",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边)",
        answers_question="infra",
        note="⑤ 由 `ops_digest::read_layer1_stub_drift` 兜(缺失拉 urgent / 不一致只报)。",
    ),
    dict(
        edge_key="skills源(git)→repackage→沙箱plugin",
        producer="backups/skills_global/**(git)",
        consumer="Cowork 沙箱 skills-plugin(LLM `Skill(...)` 真加载的那份)",
        artifact="沙箱 skills-plugin/<ws>/<space>/skills/<skill>/SKILL.md",
        handoff_kind="sandbox",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="投资类 skill 方法论",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="29 投资类 skill",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · 人工 repackage + 传沙箱)",
        answers_question="infra",
        note=(
            "🔴 **高危三特征全中**:跨载体 + 人工动作(用户手传沙箱)+ 旧的不报错。"
            "改了 skill 源却没 repackage/重传,LLM 会**加载到旧方法论且一切正常**。"
            "全仓没有任何机器在对账这一条 —— 登记时暴露的新缺口,判据写 manual 不硬凑。"
        ),
    ),
    # ── job 侧非 PG 载体的边 ────────────────────────────────────────
    # 🔴 DEC-218(2026-09-04 · 步 6-A/6-B/6-C):做T 三条 / 档案两条 / `anchor_daily_recalib` /
    #   `funnel_weekly_metrics` 七条边已随退役从本清单删除,`--apply` 时机械清成孤儿边。
    dict(
        edge_key="cowork产物→pusher→飞书",
        producer="全部 Cowork 任务(写 var/cowork_outputs/)",
        consumer="用户(飞书卡)",
        artifact="var/cowork_outputs/*.md → 飞书",
        handoff_kind="feishu",
        human_step=False,
        stale_is_silent=False,
        expected_freshness_days=2,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="Cowork 产物推送",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="全部写进 var/cowork_outputs 的产物",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · 60s 轮询推送)",
        answers_question="infra",
        note=(
            "⑤ 双保险:`cowork_outputs_pusher` 每 60s 推 + `orphan_output_patrol` 巡检误投目录。"
            "⚠️ 曾两周复发两次「写对了目录以外的地方 ⇒ 零人可见」,已刻意做成机械层"
            "(改规则文本只降低概率,机械层让写错目录不再有后果)。"
        ),
    ),
    dict(
        edge_key="direction_health→var/outputs→无固定读方",
        producer="direction_health(北京 18:20)",
        # 🔴 「无固定读方」这四个字必须落在 **consumer** 字段里,不能只写在 edge_key/note 上 ——
        #    判据 3 读的是 consumer。首版把标记写在 edge_key 里,机器面直接**零命中**
        #    (2026-08-17 施工当天实测:零消费方报 0,而这条边正是它唯一该命中的对象)。
        #    这是「我加了数据却没核消费方读不读得到」的又一例(铁律 36.2/36.4)。
        consumer="飞书告警(有读方)+ var/outputs 留痕(**无固定读方**)",
        artifact="var/outputs/direction_health_*.json",
        handoff_kind="file",
        human_step=False,
        stale_is_silent=True,
        expected_freshness_days=2,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="方向健康度留痕",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每日一份",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边)",
        # 🔑 `infra` 不是 `none`:它是运维自检的留痕,本来就不回答投资五问。
        #    零消费方由 consumer 文本那条路径如实报出,**不拉红**(它是设计观察不是破损)。
        answers_question="infra",
        note=(
            "它的检查⑤「chain.md 覆盖审计」在 KB 只有 3 份链图时对 8/11 条链失效;"
            "归档链修好后覆盖 8/11。留痕文件本身**没有固定读方** —— 登记如实标。"
        ),
    ),
    dict(
        edge_key="probe_ev_term_discrimination→pending_work→weekly_review",
        producer="scripts/probe_ev_term_discrimination.py(**按需跑 · 刻意不注册 job**)",
        consumer="weekly_review(经 pending_work #135/#136 的机器可判触发条件)",
        artifact="docs/audits/RESULT-2026-08-16-phase3-feasibility.md",
        handoff_kind="file",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="EV 分辨力探针结论",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="样本量跨门槛时才重跑",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边)",
        answers_question="infra",
        note=(
            "刻意不挂 job:结论只在样本量跨门槛时才变,天天跑 = 天天产同一句话。"
            "⇒ 这条边的⑤ 挂在 `pending_work` 的到期触发上,而不是 watchdog。"
        ),
    ),
    dict(
        edge_key="SYSTEM_ISSUES_BACKLOG→issue_verify→18:20日报",
        producer="任何会话写的 ISSUE 条目(纯 markdown 台账)",
        consumer="issue_verify(18:10)→ ops_digest(18:20)",
        artifact="docs/SYSTEM_ISSUES_BACKLOG.md 的 【verify】 行",
        handoff_kind="file",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        # ⚠️ 2026-11-12:原判据是「台账文件 30 天内动过」(fresh: docs/SYSTEM_ISSUES_BACKLOG.md @ 30)——
        #    一份空的、健康的台账会被判成断了(11-11 18:27 实测「距今 30.7 天(门 30)」⇒ broken,
        #    此前靠往台账里写清账记录让它回绿)。这条边要核的是「判据体检有没有按天跑」,不是「台账有没有人写」
        #    ⇒ 改核 18:10 体检落的结果文件(src/fetch/issue_verify.py::save_result);
        #    4 天 = 跨得过一个周末停机窗(DEC-290)。用例 tests/unit/test_handoff_edge_issue_verify.py 钉。
        verify="fresh: .state/issue_verify_result.json @ 4",
        unit="n/a",
        kind="carrier",
        display_name="欠账台账判据",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="全部未结 ISSUE",
        missing_semantics="not_collected",
        calc_method="n/a(载体边 · 逐条跑 verify: 判据)",
        answers_question="infra",
        note=(
            "台账**零机器面**是它必漏的结构性理由;2026-08-16 加了判据 runner 之后才有⑤。"
            "真值 @2026-08-17:未结 26 · 带判据 6 · 没写判据 20 · manual 4。"
        ),
    ),
    dict(
        edge_key="gen_system_map→docs/generated→下一个会话",
        producer="scripts/gen_system_map.py(**手动 · 刻意不注册 cron**)",
        consumer="下一个会话 Claude / 三份地图的引用式数字",
        artifact="docs/generated/{JOBS,TABLES,MCP_TOOLS,DEC_XREF,ALERTS}.md",
        handoff_kind="git",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="机器生成系统地图",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="全部 @scheduled_job / 表 / MCP 工具",
        missing_semantics="not_applicable",
        calc_method="n/a(载体边 · 自动扫 @scheduled_job)",
        answers_question="infra",
        note=(
            "刻意不挂 cron:job 改文件不 commit 会让工作区常态脏(DEC-178 §8)。"
            "⇒ 靠铁律 40.1 触发式清单。⚠️ 它自己也栽过同型:原来手写模块清单,"
            "新 job 不手动加就永远不进地图**而且不报错**(0128 实证)· 2026-08-15 改自动扫 `@scheduled_job`。"
        ),
    ),
    # ════════════════════════════════════════════════════════════════════
    # B · 2026-08-17 晚新增两条(PLAN 阶段0.4)· **它们就是本次扩九列的理由**
    #     两条都是「边通着、值变形」,0150 的五问一条都抓不到。
    # ════════════════════════════════════════════════════════════════════
    dict(
        edge_key="指数分钟线→intraday_bars_daily→做T基线",
        producer="job_intraday_bars_index_daily(16:45 · iFinD 口径 · 2026-08-17 新建)",
        consumer="broad_pulse 宽基脉搏 + query_intraday_path(指数 / ETF 分钟线读方 · 原 t_card 随 DEC-218 / DEC-288 退役)",
        artifact="PG intraday_bars_daily(8 个带后缀指数码)",
        handoff_kind="pg",
        human_step=False,
        stale_is_silent=True,
        expected_freshness_days=2,  # 🔴 刻意早于失效线 5,留 3 天处置窗
        verify=(
            # 0155:判据从**码形**换成**显式列** —— ETF 分钟线落库后,
            # `position('.' in code) > 0` 只在「ETF 存带后缀」时才出错,而我们选了裸码存;
            # 但判据仍要换,因为它表达的意思本来就是「指数」不是「带点的码」。
            "sql: SELECT max(trade_date) >= CURRENT_DATE - 5 FROM intraday_bars_daily "
            "WHERE instrument_kind = 'index'"
        ),
        unit="index_point",
        kind="fact",
        display_name="指数分钟收盘点位",
        distribution_check=(
            "sql: SELECT min(close) lo, max(close) hi, count(DISTINCT close) n_distinct, "
            "count(*) FILTER (WHERE close IS NULL) n_null, count(*) n_total "
            "FROM intraday_bars_daily WHERE instrument_kind = 'index' "
            "AND trade_date > CURRENT_DATE - 7"
        ),
        gate_reads_it=False,
        coverage_expect="8 个指数 × 每交易日 241 根",
        missing_semantics="not_collected",
        calc_method=(
            "iFinD 分钟线直取 close · ⚠️ 相对强度类计算必须**统一起点 + 完整序列 + 报形状**,"
            "两点法与序列法在同一天可以**符号相反**(实测 −0.11pp vs +0.028pp · 链F)"
        ),
        answers_question="how_to_buy",
        note=(
            "🔴 8 个指数自 **08-11** 起再没更新(53,261 行全码同步 = 一次性灌注),"
            "而三条既有路径**结构性**全排除带后缀码:16:40 gapfill 被 `^[0-9]{6}$` 筛掉 / "
            "16:25 archive 只有持仓∪armed / `backfill_indices()` **零调用方** ⇒ "
            "08-19 就会越过 `BASELINE_MAX_STALE_DAYS=5`。首跑补 13,496 行,stale 4→0。"
            "⚠️ **别拿「每天 bar 根数」当分布判据** —— 实测 lo=hi=241 · n_distinct=1,"
            "而 241 根/天正是**满交易日的健康值**,那样写会永久假红(施工当天真踩)。"
        ),
    ),
    # ════════════════════════════════════════════════════════════════════
    # M · 镜像对(2026-08-19 · AUDIT-2026-08-19 议题4 换载体③ · 铁律 40.2 那张表入机器面)
    #     镜像对 = 同一事实写在 ≥2 处,改一处必改另一处。40.2 在 development.md 里只是
    #     一张 md 表(零机器面),而本轮审计 9 例失同步里 6 例的镜像**不在那张表上**。
    #     入本台账后:每日 18:12 handoff_check 把 manual 边列在日报,「靠人记得」变「有人天天问」。
    #     ⚠️ 语义一致性大多机器判不了 ⇒ verify=manual 是如实标注不是偷懒(恒真判据更坏)。
    # ════════════════════════════════════════════════════════════════════
    dict(
        edge_key="mirror:DEC-supersede三格",
        producer="任何写新 DEC 的会话",
        consumer="下一个读被改方 DEC / DEC_INDEX 的会话",
        artifact="被 supersede 方档案横幅 ⊕ DEC_INDEX 对应行 ⊕ 新 DEC 自身登记",
        handoff_kind="spec",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="DEC supersede 的三格镜像",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每次 supersede 三格全走(40.1 已扩)",
        missing_semantics="not_applicable",
        calc_method="人工三格:被改方横幅 + INDEX 行 + 新 DEC 登记",
        answers_question="infra",
        note=(
            "2026-08-19 审计 R1-2:26 份 DEC 主动方登记全对、被动方回写系统性缺失 ×6"
            "(181/128§18/150/171/176§6/163)。先例 = DEC-128 头部的 DEC-132 横幅。"
        ),
    ),
    dict(
        edge_key="mirror:规则语义上位镜像(CLAUDE.md↔development.md)",
        producer="改铁律语义的会话",
        consumer="每个新会话(CLAUDE.md 权威最高 · 载错的语义影响所有轮)",
        artifact="CLAUDE.md 真不动清单/铁律引用 ⊕ development.md 对应条款",
        handoff_kind="spec",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="absent: 超预算只删不加 @ CLAUDE.md",
        unit="n/a",
        kind="carrier",
        display_name="铁律语义的上位镜像",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="36.0 改判后 CLAUDE.md 同步(2026-08-19 已修);后续每次改判同步",
        missing_semantics="not_applicable",
        calc_method="改 development.md 铁律语义时 grep CLAUDE.md 同一概念",
        answers_question="infra",
        note=(
            "实证 C2:N 改判「审计触发线」8-18 拍板,CLAUDE.md 真不动清单载着被推翻的"
            "「只删不加」一整天 —— 权威最高的文件错,所有会话跟着错。verify 钉旧语义不复活。"
        ),
    ),
    dict(
        edge_key="mirror:指标有效性四处(模块注释/MCP-description/证据包/地图)",
        producer="证伪或推翻一个指标的会话",
        consumer="ad-hoc 深究走 MCP 的会话(description 是它唯一读到的契约)",
        artifact="产它的 src 模块注释 ⊕ MCP description ⊕ 证据包注释 ⊕ MAP-DATA/CARRIER",
        handoff_kind="spec",
        human_step=True,
        stale_is_silent=True,
        expected_freshness_days=None,
        verify="manual",
        unit="n/a",
        kind="carrier",
        display_name="指标有效性的四处镜像",
        distribution_check="manual",
        gate_reads_it=False,
        coverage_expect="每次证伪四处全改(40.1 已有触发行)",
        missing_semantics="not_applicable",
        calc_method="40.3#2:grep 那个结论自己(「零区分度」「已证伪」),所有副本一次改完",
        answers_question="research_input",
        note=(
            "实证:low_before_high_pct 证伪只同步了卡面没同步产它的模块(N 触发行的原始案例);"
            "MCP description 漂了没有任何测试会红(40.3#4 · 565deedd 同型第三次)。"
        ),
    ),
]


def main() -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description="交接边台账首灌")
    ap.add_argument("--apply", action="store_true", help="真写 PG(默认 dry-run)")
    args = ap.parse_args()

    high_risk = [e for e in EDGES if e.get("human_step") and e.get("stale_is_silent")]
    no_crit = [e for e in EDGES if e.get("verify") in (None, "manual")]
    print(f"待登记 {len(EDGES)} 条边")
    print(f"  🔴 高危(人工环节 ∧ 旧数据不报错)= {len(high_risk)} 条:")
    for e in high_risk:
        print(f"     {e['edge_key']}")
    print(f"  ⚠️ 无机器判据(manual)= {len(no_crit)} 条 —— 如实标,不硬凑恒真判据")
    kinds: dict[str, int] = {}
    for e in EDGES:
        kinds[e["handoff_kind"]] = kinds.get(e["handoff_kind"], 0) + 1
    print(f"  载体分布:{kinds}")

    # 🔴 契约九列的**登记期**自检 —— 「每行九列非空」不能只在日跑核里查:
    #    那时候已经写进库了,而这里还能拦住。
    missing = [(e["edge_key"], c) for e in EDGES for c in CONTRACT_COLUMNS if e.get(c) is None]
    if missing:
        print(f"\n🔴 契约九列有 {len(missing)} 处未填 —— 拒绝写库:")
        for k, c in missing[:20]:
            print(f"     {k} · 缺 {c}")
        return 1
    real_dist = [e for e in EDGES if str(e["distribution_check"]).startswith("sql:")]
    print(f"  分布判据:真 SQL {len(real_dist)} 条 / manual {len(EDGES) - len(real_dist)} 条")
    for e in real_dist:
        print(f"     📊 {e['edge_key']} · unit={e['unit']}")

    if not args.apply:
        # dry-run 也要把「会删掉什么」摆出来 —— 不然 dry-run 只覆盖了写、没覆盖删,
        # 而删才是不可逆的那一半(2026-08-29 教训)。
        keys = [str(e["edge_key"]) for e in EDGES]
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT edge_key, status FROM handoff_registry "
                "WHERE edge_key <> ALL(%s) ORDER BY edge_key",
                (keys,),
            )
            doomed = cur.fetchall()
        if doomed:
            print(f"\n🔴 DRY-RUN · --apply 会**删掉** {len(doomed)} 条不在本清单里的孤儿边:")
            for d in doomed:
                ek = d["edge_key"] if isinstance(d, dict) else d[0]
                st = d["status"] if isinstance(d, dict) else d[1]
                print(f"     − {ek}  (status={st})")
        print("\nDRY-RUN · 未写库(加 --apply 真写)")
        return 0
    with db_session() as conn:
        for e in EDGES:
            upsert_edge(conn, **e)
        # 🔴 **2026-08-29 补:清掉本清单里已经没有的边**(#268 施工当场踩出来的)
        #
        # 本脚本原来只 upsert 从不删 ⇒ **任何一次改名都会留下一条孤儿边,而它会一直报**。
        # 实测:把 `…→key_stocks→coverage_universe` 改名成 `…→key_stocks→覆盖面` 之后,
        # 旧边原封不动留在表里,判据仍指向已撤写方的 `coverage_universe.added_at`
        # ⇒ 它会在 2026-09-05 自己变红,而系统一切正常 —— 一条**我自己制造的假红**,
        #   而且长得跟真问题一模一样。
        # 🔑 这是「删一个写方,要顺手 grep 谁在期望它有值」的第二层:
        #   期望它有值的不只是代码,**还有登记表**;而登记表不会因为改名就自动收口。
        # ⚠️ **删之前必须先把要删的列出来**(2026-08-29 当场教训):
        #    首版直接 `DELETE ... WHERE edge_key <> ALL(...)` 就跑了,一次删掉 31 条,
        #    而我**事前没看过它们是什么** —— 事后从 git 反查才确认那些是同一脚本
        #    迭代过程中改名留下的孤儿(全仓只有本脚本这一个写方,git 里出现过的
        #    edge_key 去重恰好 29 个且现全部在册)。**结论对,过程错。**
        # 🔑 破坏性动作要有「先看后删」这一步 —— 事后从 git 反查能不能补上,
        #    取决于运气;而运气不是设计。
        keys = [str(e["edge_key"]) for e in EDGES]
        with conn.cursor() as cur:
            cur.execute(
                "SELECT edge_key, status, updated_at FROM handoff_registry "
                "WHERE edge_key <> ALL(%s) ORDER BY edge_key",
                (keys,),
            )
            doomed = cur.fetchall()
            if doomed:
                print(f"\n🔴 将清理 {len(doomed)} 条不在本清单里的孤儿边:")
                for d in doomed:
                    ek = d["edge_key"] if isinstance(d, dict) else d[0]
                    st = d["status"] if isinstance(d, dict) else d[1]
                    print(f"     − {ek}  (status={st})")
            cur.execute("DELETE FROM handoff_registry WHERE edge_key <> ALL(%s)", (keys,))
            pruned = int(cur.rowcount or 0)
    print(f"\nAPPLY · 已登记 {len(EDGES)} 条" + (f" · 清理孤儿边 {pruned} 条" if pruned else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
