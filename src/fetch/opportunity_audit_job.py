"""每日机会捕获对账(v6 核心新件 · RM3 治法 · 2026-08-27 组B)

⚠️ v6 切换批钦定(2026-08-27用户拍板 · 00-PLAN §0 拍板 #18)· 重大变更需用户当场拍板
   施工权威 = docs/audits/v6-construction/04-PROMPT-B-账本评价层.md 任务 1 + 蓝图 §1-L5

## 它治什么(RM3:无目标函数级对账)

系统此前度量**自己的行为**(job 跑没跑 / 卡推没推),不度量「**今天市场最大机会抓没抓到**」。
同飞股份(300990)2026-08-25 +13.56% 穿越确认价 77,全程零机械信号零卡,靠用户盯盘发现
—— 本 job 就是那个检测器:每日收盘后对全市场 top movers 逐只问三问,漏了的**五类归因**落账。

## top movers 口径(写死 · 改动走用户拍板)

🔴 **PLAN 7.4(2026-09-03)· 人群从「当日」换成「承诺窗(近 10 交易日)」**。

**为什么**:当日榜只抓得到「一天走完」的机会。一只票 10 个交易日走 +40%、每天 +3.4%,
**在任何一天的当日涨幅榜上都进不了前 20** —— 而那恰恰是本系统下注要抓的形态
(兑现窗 ≤10 个交易日 · 闸门 15 · DEC-289 P6;7.1 已把尺子统一到承诺窗)。
旧口径量的是「打板抓没抓到」,而我们要问的是「**承诺窗内的机会抓没抓到**」。

现口径:近 **10 交易日**(`WINDOW_TD`)复权涨幅榜 **top 20**,当日成交额 ≥ 3 亿,
**剔一字板**(`open==high==low` —— 全天无低于开盘的成交机会 ⇒ 不是「我们漏了」,是买不进;
判据与 `shadow_nav` 虚拟成交同源,不另造尺),剔 ST/*ST 与上市 < 60 日次新
(`stocks.list_date` 有值才判 · 全 NULL 时不剔)。涨幅读 `daily_quotes_qfq`
—— 窗口涨幅是跨日比价,未复权价会让派息/送转那一截被读成「没涨,不算漏」。
单窗不双窗:10 td 覆盖全部合法承诺窗,5 日窗是它的子集;双窗会撞现表主键
`(trade_date, code)` ⇒ 得为它发一次迁移,不值得。

## 🔴 「窗内曾在视野」= 派生读数,不是把 `status` 改掉

PLAN 原文写「hit 定义改『窗内曾在视野』」。**没有那么做** —— 那会同时抽空
`unseen` / `passed`(在视野里没人答 / 看过并放过:看见了没下注 = 叫醒与判断的问题而非覆盖问题,是全表最值钱的两类)、
撞 `ck_opp_audit_shape`(hit 行禁带归因),
并让同一列 `status='hit'` 在周会 / digest 等读方那里含义整体翻转而各边都不报错。
改成:`status` 一个字不动,另出 `in_view` / `in_view_rate` / `blind_rate` 三个派生读数
(判据现成:归因里只有 `not_in_view`(旧名 `radar_blind`)与 `radar_flip_no_bet` 的语义是「压根没看见」)。

## 随机基线(没有它,同一个 miss 率既能读成「太差」也能读成「还行」)

`baseline_blind_rate = 1 − 视野池 / 合格池`。**首跑真值 @2026-09-02**:
合格池 1,330 · 视野池 834 ⇒ 随机注意力的漏看率 **37.3%**,而实测 `blind_rate` **70%**
⇒ **注意力覆盖没有比掷骰子好**。这个结论旧口径下读不出来(旧榜是当日榜)。

## 归因(判定顺序 = 从「离钱最近」往外推 · 在视野里的三格与机会账执行官那一栏同一优先级:被拦 > 放过 > 没人答)

1. hit(不是漏):当日真实成交 / 已在持仓(🪦 W8 · DEC-338:「当日 fired 腿」这一条删 —— 夜里不再挂买入执行腿,响了的只剩
   持仓的卖出腿〔已算在持仓里〕与研究票的观察腿〔只推信息卡 · 没有仓〕)
2. 🪦 `execution_missed` 执行没成 —— W8 删:它的三样依据(买入腿 · 买单预案 · 庭对候选裁买)随夜里买单退场;旧行照留(卡面照印旧名)
3. `blocked` 被底线拦:证据窗(`_view_lo` ~ 当日)任一天,执行官对这只票的指令被快核 / 写口拒过(`desk_quick_check_rejections`)
   · `detail.desk_window.blocked` 记哪一天、哪几条底线键
4. `passed` 看过并放过 —— 三样任一(`detail.passed_by` 是列表 · 列全部来源 · 取了更前的一格也照列):
   - `desk`:窗内放过账(`desk_pass_ledger`)**带读数**的行点到这只票(`codes` 含它)或点到它那一天所属的线(线 = 机会账取线内成员的
     同一张 `line_member_tick` 里那一天有它的线 · 全部角色都算)—— 判法直接用 `opportunity_ledger.outcome_for`;
     🔴 机器补记的「必答没答」行(`task_id = MACHINE_PASS_TASK`)**不算**放过:那是没答,不是他的判断
   - `decision:<task_id,没有就写 source>`:窗内 `decisions` 非机械、非成交类的 observe / reject / phantom_purge 行(庭与投研对话留下的旧观察 /
     否决行);🔴 庭前机械预裁行(`source='mechanical'`)不算 —— 它只说「上桌了 · 排第几」,算进来会把「放过」灌水、把「没人答」假清零
   - `exited`:窗内持有过、审计当天已不持有(建仓日 ≤ 当日 ∧ 平仓日落在窗内且早于当日)—— 当天还持有的是 hit
5. `unseen` 在视野里没人答:3 / 4 都没有,而在系统视野内(六条:主线页 hit / surge / 龙头 · **F0 候选面在册**(`shortlist_daily` 窗内有行)·
   候选池 · key_stocks 成员 · 红旗 hard flag · 历史行的 shortlist gate=fail)—— **同飞形态**:执行官那一栏空着 ⇒ 看叫醒与盯盘面有没有覆盖到;
   窗内有机器补记的「必答没答」行点到它或它的线 ⇒ `detail.woken_unanswered` 记那几行(被叫醒了没答 ≠ 从没被叫醒)
6. `radar_flip_no_bet` 雷达翻转但没立项:所属**同花顺二级**行业近 3 日雷达翻转(ignite/inflow)
   而该股不在任何视野(sector_state_daily 是 A 组表,未就绪时如实 no_data,不硬判)
7. **`not_in_view` 不在视野**(旧名 `radar_blind`「雷达没看见」):以上全无。视野面早已不止雷达
   (候选池 / 主线页 / key_stocks / 红旗),「雷达没看见」会让人以为治法是加宽雷达。

## 🔴 DEC-340(2026-11-24)· 在视野里的漏票按执行官那一栏归因

原来的两类 `court_rejected`(研判否了)/ `unruled_on_table`(上桌未裁)以夜里庭对候选票的裁决行为依据;DEC-338 起庭不裁候选票
(上线前每夜 8 ~ 23 行候选裁决,上线后第一夜 0 行;11-23 涨幅榜 20 只里「上桌未裁」14 只、「研判否了」5 只),白天的判断记在执行官的
三本账里(指令账 `desk_directives` · 快核拒单 `desk_quick_check_rejections` · 放过账 `desk_pass_ledger`)。不换依据 ⇒ 执行官看过并放过的票
也落进「上桌未裁」,名字还指着「庭裁得不够多」这个已经不存在的治法。
- **证据只走机会账同一个口**:逐日调 `opportunity_ledger.desk_outcomes`(每天一次 · 全部审计票共用 · 过去的日子截到当天日终 ·
  审计当天截到作业运行那一刻与日终取早 · `desk_as_of`),归哪一格用 `outcome_for` —— 不另写一套 SQL(两套口径会让对账与机会账说两句话)。
- **三本账任一张表不存在 / 某天查询失败** ⇒ 那一天按「没有执行官证据」处理,`detail.desk_window.missing` / `errors` 记下,不让整批失败;
  旧裁决行那一路照常判。回放 DEC-338 之前的日子:三本账里没有行 ⇒ 结果由旧裁决行与视野判据决定(= 原来的两类换了新名)· 不回填、不改写旧行。
- **旧行不改写,读方折算**(`canon_category`):`court_rejected` → `passed` · `unruled_on_table` / `gate_blocked` → `unseen` · `radar_blind` → `not_in_view`。
  🔴 `gate_blocked`(「闸拦了」)折成 `unseen`,**不是** `blocked`:那个旧名当年就起错了 —— DEC-233 把涨停池放进视野池后 09-16 起每天
  9~15 只掉进这一类,09-24 那 12 只 detail **全部** `in_market_mainline=true · recent_court_actions=[] · redflag_hard_n=0`,
  没有任何闸拦过它们(AUDIT-2026-09-25 §2.1 · `pending_work #757`);名字错在方向上会把治法带向「放宽闸」。
- **修前修后读数不连续**:新行一律带 `detail.basis = "desk"`(旧行没有这个键 = 庭的裁决行口径);读一段日子的读方先折算再数,
  窗里两种口径都有就印一句「本窗旧口径 n 行 · 新口径 m 行」(`basis_split_line` · 按 `basis` 分,不按日期硬编码)。
- 视野判据问的是「在视野内」这个结构事实,不点名任何一道闸(原写「被档案闸拦在进庭之前」,那道闸随 DEC-218 §4.3 退役 · `pending_work #348`)
  ⇒ 换下注面(DEC-218 D6 · DEC-338)不使本 job 失效;换掉的是「谁该回答它」那个解释,不是「它在视野里」这个观测。

🔴 **2026-10-18 周会 #959(#876 同型复发)· 两处让「看见过」掉成「不在视野」**:① 三面(研判 / 预裁 / 视野)原回看
`lookback_floor(day, 9)`(≈7 个交易日),而涨幅榜量的是 `WINDOW_TD`=10 个交易日 ⇒ 在涨势起点就被看见的票,一周后
看见的那天滑出窗,改判 `not_in_view`(000498 10-12 上桌未裁 → 10-13 不在视野;首见日也跟着往后挪:301218 09-28 → 09-29)
② F0 候选面在册(`shortlist_daily` = 证据包给庭的排序面)只给首见日、不进归因 ⇒ 首见日有值的行照样判 `not_in_view`
(301218 / 301311 10-14 行)。治:三面回看起点 = 涨幅承诺窗起点(`_view_lo`);窗内 F0 在册 ⇒ 在视野。视野池计数同窗;
执行官三本账的证据窗同一个起点。⚠️ 修前修后读数不连续:10-18 起的行 in_view 偏高、「研判否了」吸收原落进「上桌未裁」的「窗前段被否」。

## 🔴 DEC-239 D7(2026-09-25)· 每行加「首见日 · 首见+1 起 t5」,基线换「同日主线页人群 t5 中位 + 同日指数 t5」

**为什么随机基线塌了**:`baseline_blind_rate = 1 − 视野池/合格池` 的前提是视野池 ⊂ 合格池;DEC-233 把主线页(≈250 码/日)
并进视野池后,09-23 / 09-24 视野池 1,391 / 1,375 **>** 合格池 1,297 / 1,248 ⇒ 基线恒 0.0 并照印(「随机也不会漏」这个结论)。
`baseline_from_pools()` 现在在 `view ≥ qual` 时返 None + `unavailable_reason`,卡面印「基线不可用(视野 ⊇ 合格)」不印 0。

**换成什么尺**:机会对账量的对象是「窗内涨幅 top 20」,那是**回看动量**;真正要问的是「**我们看见它的那一天之后**,它涨了多少、
同一天主线页上随便一只涨了多少」。每行加:
- `seen_day` = min(窗内首次进 shortlist 的日子, 窗内首次上主线页的日子)—— 系统第一次看见它;两端都没有 ⇒ None(候选池 / key_stocks
  成员没有日期面,如实印「首见 —」)
- `seen1_t5` = 从 `seen_day` 后第 1 个交易日收盘买入、第 5 个交易日收盘卖出的复权收益(`daily_quotes_qfq`);未满 5 日 ⇒
  `seen1_t5_td` < 5 且 `seen1_t5_matured=false`(印 `t5(3d)`),不硬凑
- `pop_t5_median` = **同一 `seen_day` 主线页全员(hit ∪ surge ∪ 龙头)**按同一入场 / 出场规则的 t5 中位(`pop_t5_n` 分母)
  —— 答「不挑票,那天页上随便拿一只会怎样」;`index_t5` = 中证 1000(`benchmark_quotes` 000852)同窗
- 汇总 `population_baseline`:`unseen`(在视野里没人答 · 折算旧名)行的 `seen1_t5` 中位 vs 各自 `seen_day` 人群中位 vs 指数中位,分母并排
  (n < `SMALL_SAMPLE_N_EFF` 只报方向 · 周会念趋势不裁 · DEC-226)

## 🔴 DEC-272(2026-10-07 量尺体检 ·用户拍板)· 选在结果上的人群要配同日对照

本榜是**按结果选出来的**(10 日涨幅 top 20),而「首见后 t5」量的正是同一个窗里的涨幅 ⇒
「没人答的票首见后 t5 中位 vs 页上人群中位」天然偏高:拿选出来的赢家去比全页,差多少都说明不了「我们漏了多少」。
改成每只入选票对**同一 seen_day、同一张主线页上没入本日榜的票**(同日对照组)算差 `vs_ctrl_pp`,
汇总 `population_baseline.control`(`unseen` / 全榜两段)= 差的均值 · 中位 · 按首见日分簇自助 95% CI。
⚠️ 选择偏差仍在(差是上界);对照组扣掉的是「那天整张页都在涨」那一截。旧三数照印,只作背景。

## 上桌(拍板 #18)

- **命中「漏」独立推卡**(miss>0 当即推,不并卡不降级 —— v7.1 违规 4 对偶:不因「漏太多」不推)
- 平时进 18:20 运维日报段(ops_digest 读 `opportunity_audit_daily`)
- 复盘判读(原 15:50 eod_log 已退役 · 现读方 = 周会与夜链经 `query_intraday(task_id='opportunity_audit')`)读本 job 落的
  intraday_analysis 行(结构化 + 渲染 md 双份)

## 恒 0 计数器(铁律 43.3:恒绿先当死)· PLAN 7.4 起**双向**

HIGH 档恒 0 曾被读成正面确认(RM3 病历)——连续 ≥5 个交易日 miss=0 时本 job **自己报疑**。
另一头是 **`in_view` 恒 0**(不是 `hit` 恒 0):证据收集那一路死掉(表没建 / join 键漂 /
回放日期错)会让每一只都掉进 `not_in_view`,满屏「不在视野」和检测器坏掉长得一模一样。
⚠️ **另一头刻意不用 `hit`** —— 合格池 1,330 只里取 top20 而持仓只有个位数,
`hit=0` **结构上就是常态**,拿它当死亡判据 = 造一条每天都红的告警(DEC-196 常态红死法)。
这一条是真跑之后改的:首版写的正是 `hit=0`,上线前一跑当场就红了。

## 时点(15:55 · 2026-08-28 由 15:40 后移)

`fetch_daily_quotes_eod` 15:30 起跑,5,5xx 只写完实测落在 **~15:41**(08-27 更晚,15:46)
⇒ 原 15:40 仍在灌数窗内,当日 top movers 恒空,**本 job 自上线起从没自动产过一行**。
⚠️ **2026-09-09 订正**:原文这里还写着「15:55 同时晚于 `fetch_individual_cap_flow_eod`(15:45)」
—— 那个 job 已随 `DEC-221` 换付费主源并挪到 **19:35**。核过了:**本 job 不读资金流**
(全文零 `capital_flow` 命中)⇒ 那句话本来就只是顺带一提,不是依赖,删掉不留补丁。
⚠️ `eod_log`(15:30)结构上永远读不到**当日**行 ⇒ 它判读的是**昨日行**(时序事实,非缺陷);
当日行的消费方 = 18:20 ops_digest 段 + 当晚裁决庭 + miss>0 的独立推卡。
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.analytics.cluster_bootstrap import by_day, ci_excludes_zero, cluster_boot_mean_ci
from src.calendar.trade_calendar import lookback_floor
from src.core.logging import get_logger
from src.core.sample_size import SMALL_SAMPLE_N_EFF
from src.core.time_utils import _CN_TZ, now_cn, today_cn  # noqa: PLC2701
from src.db.pool import db_session
from src.fetch.gap_selfheal import GAP_MIN_ROWS
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# ── top movers 口径(模块头文档同步 · 改动走拍板)──────────────────────
MIN_AMOUNT_YUAN = 3e8  # 成交额可承载门(3 亿)
TOP_N = 20  # 涨幅榜取前 20
NEW_LISTING_DAYS = 60  # 上市 < 60 日剔除(list_date 有值才判)
RADAR_FLIP_LOOKBACK_DAYS = 3  # 「雷达翻转」回看窗(自然日近似,查表按交易日行)
ZERO_MISS_SUSPECT_DAYS = 5  # 恒 0 计数器:连续 N 交易日零 miss(**或零 hit**)自报疑

#: 「所属行业雷达翻转」· 个股 → 同花顺二级行业(881 段成分)→ 雷达行(`sector_code` = 行业名)
#: 🔴 2026-09-17 治(DEC-230 口径普查抓到):原写 `stocks.industry = ssd.sector_name` ——
#:    `stocks.industry` 是 baostock 灌的**证监会大类**,雷达行业是**同花顺二级**(90 个名全部对上 881 段),
#:    两套名字只有「教育 / 综合」这类巧合同名 ⇒ 上线(08-25)至今 `radar_flip_no_bet` **0 条**,
#:    按正确映射回放:285 条 `radar_blind` 里 58 条其实是「所属行业近 3 日翻转过」——
#:    把「看见了没下注」记成「没看见」,治法方向会被带到「加宽雷达」上(见模块头第 5 类)。
_SQL_SECTOR_FLIP = """
SELECT ssd.sector_name, ssd.state, ssd.trade_date
FROM ths_concept_member m
JOIN ths_concept_index i
  ON i.ts_code = m.concept_code AND i.type = 'I' AND left(i.ts_code, 3) = '881'
 AND i.source_vendor = 'ifind'
JOIN sector_state_daily ssd
  ON ssd.sector_type = 'industry' AND ssd.sector_code = i.name
WHERE m.code = %(code)s AND m.source_vendor = 'ifind'
  AND ssd.trade_date BETWEEN %(flip_lo)s AND %(day)s
  AND ssd.flipped AND ssd.state IN ('ignite','inflow')
ORDER BY ssd.trade_date DESC
LIMIT 1
"""

#: 🔴 PLAN 7.4(2026-09-03)· **人群窗口 = 承诺窗**,不是「当日」。
#:
#: 为什么必须换:当日榜只抓得到「一天走完」的机会。一只票 10 个交易日走 +40%、
#: 每天 +3.4%,**在任何一天的当日涨幅榜上都进不了前 20** —— 而那恰恰是本系统下注
#: 要抓的形态(兑现窗 ≤10 个交易日 · 闸门 15 · DEC-289 P6;7.1 已把尺子统一到承诺窗)。
#: 换句话说,旧口径量的是「打板抓没抓到」,而我们要问的是「**承诺窗内的机会抓没抓到**」。
#:
#: ⚠️ **单窗不双窗**(总控裁定 2026-09-03):PLAN 原文「5/10 日涨幅 top-N」的斜杠没说是
#: 并列还是二选一。取 **10 td 单窗** —— ① 它覆盖全部合法承诺窗(`realize_window_td ≤ 10`),
#: 5 日窗是它的子集;② 双窗会让同一 `(trade_date, code)` 同时进两个榜,撞现表主键
#: `pk_opportunity_audit_daily(trade_date, code)` ⇒ 必须 expand 加列并重建 PK。
#: 一个能回答同一个问题的单窗方案不值得为它发一次迁移。
WINDOW_TD = 10
#: DEC-264 G2 ①(2026-10-03)· 人群闭集(0284 `population` 列 · 迁移镜像单测钉)
POPULATIONS: tuple[str, ...] = ("top_movers", "research_face")
#: 第二人群:研究票 ∪ 候选面票 · 承诺窗(10 td)涨幅 ≥ 此(%)⇒ 「我们看过的票里真走出来的」
RESEARCH_FACE_MIN_PCT = 10.0

_TOP_MOVERS_SQL = """
WITH cal AS (
    -- 承诺窗的起点:含当日在内往回数 WINDOW_TD 个交易日
    SELECT min(trade_date) AS d0 FROM (
        SELECT trade_date FROM trade_calendar
        WHERE is_trading_day AND trade_date <= %(d)s
        ORDER BY trade_date DESC LIMIT %(window_td)s
    ) t
),
d AS (
    -- 🔴 读复权视图:窗口涨幅是**跨日比价**,窗内派息/送转会让未复权价凭空掉一截,
    --    而那一截会被读成「这只票没涨,不算漏」(3.2 建 daily_quotes_qfq 正为此)。
    --    成交额门读原始 amount(金额不复权)。
    SELECT q.code, q.close, r.amount, r.open, r.high, r.low
    FROM daily_quotes_qfq q
    JOIN daily_quotes r ON r.code = q.code AND r.trade_date = q.trade_date
    WHERE q.trade_date = %(d)s
),
p AS (
    -- 窗口起点收盘(同一复权口径)
    SELECT DISTINCT ON (code) code, close AS base_close
    FROM daily_quotes_qfq, cal
    WHERE trade_date >= cal.d0 AND trade_date <= %(d)s
    ORDER BY code, trade_date ASC
),
r AS (
    SELECT d.code,
           round((d.close / p.base_close - 1) * 100, 2) AS pct_chg,
           round((d.amount / 1e8)::numeric, 2) AS amount_yi
    FROM d JOIN p USING (code)
    -- 🔴 **算不出涨幅的行不许上榜**(2026-09-09 ·用户看卡面(略)抓到)
    --   `d.close` 是复权收盘;当日 `adj_factor` 未落库时视图的 `qfq_ratio` 为 NULL
    --   ⇒ 复权四列整列 NULL ⇒ `pct_chg` 为 NULL。而下面 `ORDER BY pct_chg DESC` 在 PG 里
    --   **默认 NULLS FIRST** ⇒ 一整榜「今日最大机会」变成**按代码序的前 20 只**
    --   (实测 2026-09-09 15:55 那张卡:000001 平安银行 / 000002 万科A … 涨幅全印 None),
    --   而「漏 N 只」这个数、以及 D6 判据要看的 `radar_blind` 占比,全部由它算出来。
    --   ⇒ 判据层直接排除(`AND d.close IS NOT NULL`),下面再加 `NULLS LAST` 双保险:
    --     **「我不知道它涨了多少」永远不能等于「它是今天最大的机会」**。
    WHERE p.base_close > 0 AND d.amount >= %(min_amount)s AND d.close IS NOT NULL
      -- 🔴 剔一字板:全天无低于开盘的成交机会 ⇒ 这不是「我们漏了」,是买不进。
      --    判据与 `shadow_nav.py` 的虚拟成交口径同源(open==high==low),不另造一把尺。
      AND NOT (d.open = d.high AND d.high = d.low)
)
SELECT r.code, s.name, r.pct_chg, r.amount_yi,
       row_number() OVER (ORDER BY r.pct_chg DESC NULLS LAST) AS rank_liq
FROM r LEFT JOIN stocks s ON s.code = r.code
WHERE (s.name IS NULL OR s.name NOT LIKE %(st1)s AND s.name NOT LIKE %(st2)s)
  AND (s.list_date IS NULL OR s.list_date <= %(d)s::date - %(new_days)s)
ORDER BY r.pct_chg DESC NULLS LAST
LIMIT %(top_n)s
"""

#: DEC-264 G2 ① · 第二人群的码集:研究票(active 方向 key_stocks ∪ 窗内方向快照 key_stocks)∪ 候选面(窗内 shortlist_daily)
_RESEARCH_FACE_CODES_SQL = """
WITH cal AS (
    SELECT min(trade_date) AS d0 FROM (
        SELECT trade_date FROM trade_calendar
        WHERE is_trading_day AND trade_date <= %(d)s
        ORDER BY trade_date DESC LIMIT %(window_td)s
    ) t
)
SELECT DISTINCT code, src FROM (
    SELECT ks->>'code' AS code, 'research' AS src FROM active_directions, jsonb_array_elements(COALESCE(key_stocks, '[]'::jsonb)) ks
     WHERE status = 'active'
    UNION ALL
    SELECT ks->>'code', 'research' FROM direction_stage_daily dsd, cal, jsonb_array_elements(COALESCE(dsd.key_stocks, '[]'::jsonb)) ks
     WHERE dsd.trade_date BETWEEN cal.d0 AND %(d)s
    UNION ALL
    SELECT s.code, 'candidate_face' FROM shortlist_daily s, cal WHERE s.trade_date BETWEEN cal.d0 AND %(d)s
) u WHERE code IS NOT NULL AND code <> ''
"""
#: 第二人群的窗口涨幅(与 `_TOP_MOVERS_SQL` 同一复权口径与一字板剔除 · 只对给定码 · 只取 ≥ min_pct)
_RESEARCH_FACE_MOVERS_SQL = """
WITH cal AS (
    SELECT min(trade_date) AS d0 FROM (
        SELECT trade_date FROM trade_calendar
        WHERE is_trading_day AND trade_date <= %(d)s
        ORDER BY trade_date DESC LIMIT %(window_td)s
    ) t
),
d AS (
    SELECT q.code, q.close, r.amount, r.open, r.high, r.low
    FROM daily_quotes_qfq q
    JOIN daily_quotes r ON r.code = q.code AND r.trade_date = q.trade_date
    WHERE q.trade_date = %(d)s AND q.code = ANY(%(codes)s)
),
p AS (
    SELECT DISTINCT ON (code) code, close AS base_close
    FROM daily_quotes_qfq, cal
    WHERE trade_date >= cal.d0 AND trade_date <= %(d)s AND code = ANY(%(codes)s)
    ORDER BY code, trade_date ASC
)
SELECT d.code, s.name,
       round((d.close / p.base_close - 1) * 100, 2) AS pct_chg,
       round((d.amount / 1e8)::numeric, 2) AS amount_yi
FROM d JOIN p USING (code) LEFT JOIN stocks s ON s.code = d.code
WHERE p.base_close > 0 AND d.close IS NOT NULL
  AND NOT (d.open = d.high AND d.high = d.low)
  AND (d.close / p.base_close - 1) * 100 >= %(min_pct)s
ORDER BY pct_chg DESC
"""


def fetch_research_face_movers(conn: Any, day: _dt.date) -> list[dict[str, Any]]:
    """DEC-264 G2 ① · 第二人群:研究票 ∪ 候选面票里承诺窗涨幅 ≥ RESEARCH_FACE_MIN_PCT 的(带 `face_src`)."""
    with conn.execute(_RESEARCH_FACE_CODES_SQL, {"d": day, "window_td": WINDOW_TD}) as cur:
        src_rows = [dict(r) for r in cur.fetchall()]
    if not src_rows:
        return []
    src_of: dict[str, set[str]] = {}
    for r in src_rows:
        src_of.setdefault(str(r["code"])[:6], set()).add(str(r["src"]))
    codes = sorted(src_of)
    with conn.execute(
        _RESEARCH_FACE_MOVERS_SQL,
        {"d": day, "window_td": WINDOW_TD, "codes": codes, "min_pct": RESEARCH_FACE_MIN_PCT},
    ) as cur:
        out = [dict(r) for r in cur.fetchall()]
    for i, r in enumerate(out, start=1):
        r["rank_liq"] = i
        r["face_src"] = sorted(src_of.get(str(r["code"]), set()))
    return out


def research_face_universe(conn: Any, day: _dt.date) -> dict[str, int]:
    """第二人群两个分母(`#829` ②):研究票 / 候选面独有各几只(与 `fetch_research_face_movers` 同一条宇宙 SQL)."""
    with conn.execute(_RESEARCH_FACE_CODES_SQL, {"d": day, "window_td": WINDOW_TD}) as cur:
        rows = [dict(r) for r in cur.fetchall()]
    src_of: dict[str, set[str]] = {}
    for r in rows:
        src_of.setdefault(str(r["code"])[:6], set()).add(str(r["src"]))
    return {
        "research": sum(1 for v in src_of.values() if "research" in v),
        "candidate_only": sum(1 for v in src_of.values() if v == {"candidate_face"}),
        # 台账 #1134 ②:并集总数(日报「分母 = 10 日 F0 并集」那个数)随 17:35 快照落库 —— 18:20 / 周日日报读快照,不现算
        "all": len(src_of),
    }


def face_universe_snapshot(conn: Any, day: _dt.date) -> dict[str, Any]:
    """第二人群分母 · 先读 17:35 落库快照(`intraday_analysis.data_layer.research_face_universe` · 台账 #1134 ②).

    快照缺(旧行 / 判读副本没落)⇒ 退回现算并标 `snapshot=False`(卡面明说「现算 · 会漂」)——
    现算的分母含之后才落的 F0 与方向表变化,同一数据日两份日报会印出两个数(11-06:1,419 vs 1,464)。
    """
    with conn.execute(
        "SELECT data_layer->'research_face_universe' AS u FROM intraday_analysis "
        "WHERE date = %s AND task_id = 'opportunity_audit' ORDER BY created_at DESC LIMIT 1",
        (day,),
    ) as cur:
        row = cur.fetchone()
    snap = (row or {}).get("u") if row else None
    if isinstance(snap, dict) and snap.get("all") is not None:
        return {**snap, "snapshot": True}
    with conn.execute(_RESEARCH_FACE_CODES_SQL, {"d": day, "window_td": WINDOW_TD}) as cur:
        _src = [dict(r) for r in cur.fetchall()]
    return {
        "research": len({r["code"] for r in _src if r["src"] == "research"}),
        "all": len({r["code"] for r in _src}),
        "snapshot": False,
    }


def research_face_split(
    face_rows: list[dict[str, Any]], universe: dict[str, int]
) -> dict[str, dict[str, Any]]:
    """纯函数(`#829` ②):第二人群按来源拆两段 —— 研究票(face_src 含 research)/ 候选面独有(只有 candidate_face).

    每段:只数 · 零腿只数 · 零腿码 · 分母(宇宙只数)。两段分母不同,**不相加**(DEC-264 G2 ①)。
    """
    out: dict[str, dict[str, Any]] = {}
    for key, pick in (
        ("research", lambda src: "research" in src),
        ("candidate_only", lambda src: set(src) == {"candidate_face"}),
    ):
        rows = [r for r in face_rows if pick(list(r.get("face_src") or []))]
        zl = [str(r["code"]) for r in rows if (r.get("ev") or {}).get("zero_leg")]
        out[key] = {
            "n": len(rows),
            "zero_leg_n": len(zl),
            "zero_leg_codes": zl,
            "universe_n": universe.get(key),
        }
    return out


def zero_leg(ev: dict[str, Any]) -> bool:
    """第二人群的「零腿」判据(纯函数):当日无成交 · 无持仓 · 窗内无 armed / fired 腿 · 无活预案 ·
    窗内旧裁决行没有判买(`court_bought` · 照留给旧行)· **窗内执行官没有买过也没有被拦过**(DEC-340 · 三本账).

    放过不算腿:看过并放过是判断,不是「上了腿」。
    """
    return not (
        ev.get("executed_today")
        or ev.get("holding")
        or ev.get("leg_fired_today")
        or ev.get("leg_armed")
        or ev.get("live_plans_now")
        or ev.get("court_bought")
        or ev.get("desk_bought")
        or ev.get("desk_blocked")
    )


#: 合格池规模(随机基线的分母)· 与 `_TOP_MOVERS_SQL` **同一套过滤**,只是不取 top-N。
#: 两处过滤必须逐字同源,否则基线的分母和实测的分母不是一个池子,比出来的数没有意义。
_QUALIFIED_POOL_SQL = """
WITH cal AS (
    SELECT min(trade_date) AS d0 FROM (
        SELECT trade_date FROM trade_calendar
        WHERE is_trading_day AND trade_date <= %(d)s
        ORDER BY trade_date DESC LIMIT %(window_td)s
    ) t
),
d AS (
    SELECT q.code, q.close, r.amount, r.open, r.high, r.low
    FROM daily_quotes_qfq q
    JOIN daily_quotes r ON r.code = q.code AND r.trade_date = q.trade_date
    WHERE q.trade_date = %(d)s
),
p AS (
    SELECT DISTINCT ON (code) code, close AS base_close
    FROM daily_quotes_qfq, cal
    WHERE trade_date >= cal.d0 AND trade_date <= %(d)s
    ORDER BY code, trade_date ASC
)
SELECT count(*) AS n
FROM d JOIN p USING (code) LEFT JOIN stocks s ON s.code = d.code
WHERE p.base_close > 0 AND d.amount >= %(min_amount)s
  AND NOT (d.open = d.high AND d.high = d.low)
  AND (s.name IS NULL OR s.name NOT LIKE %(st1)s AND s.name NOT LIKE %(st2)s)
  AND (s.list_date IS NULL OR s.list_date <= %(d)s::date - %(new_days)s)
"""

#: 视野池规模(随机基线的分子)· 「机器这一刻盯着的全部标的」。
#: 四源并集与 `_gather_evidence` 的视野面**逐条对应** —— 那边判单只票在不在视野,
#: 这边数视野一共有多大。两处不同源就会算出一个和实测不可比的基线。
_VIEW_POOL_SQL = """
SELECT count(*) AS n FROM (
    SELECT DISTINCT code FROM shortlist_daily
      WHERE trade_date BETWEEN %(d_lo9)s AND %(d)s
    UNION
    SELECT DISTINCT ks->>'code' FROM active_directions d,
         LATERAL jsonb_array_elements(COALESCE(d.key_stocks, '[]'::jsonb)) AS ks
      WHERE d.status = 'active' AND d.retired_at IS NULL AND ks->>'code' IS NOT NULL
    UNION
    SELECT DISTINCT code FROM candidate_pool WHERE removed_at IS NULL
    UNION
    SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL
    {mainline_union}
) v
"""

#: DEC-233(2026-09-19)· 第五源:市场主线簇的 hit 码(窗内)—— 这些票在证据包「市场主线页」上,系统看得见。
#: DEC-234 A3:页上「簇内未涨停强候选」段(`surge_codes` · 0255)同样是看见了 ⇒ 一并进视野池。
#: 只在表存在时拼进去(`_table_exists`);与 `_gather_evidence` 的 `in_market_mainline` 逐条对应。
_VIEW_POOL_MAINLINE_UNION = """
    UNION
    SELECT DISTINCT h->>'code' FROM market_mainline_daily m,
         LATERAL jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb) || COALESCE(m.surge_codes, '[]'::jsonb)) AS h
      WHERE m.trade_date BETWEEN %(d_lo9)s AND %(d)s
"""

#: DEC-233 · 单只票窗内首次出现在市场主线簇的日子(先手日差的市场侧)
_SQL_MAINLINE_FIRST_DAY = """
SELECT min(m.trade_date) AS d
FROM market_mainline_daily m,
     LATERAL jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb) || COALESCE(m.surge_codes, '[]'::jsonb)) AS h
WHERE h->>'code' = %(code)s AND m.trade_date BETWEEN %(d_lo9)s AND %(d)s
"""


def _table_exists(conn: Any, table: str) -> bool:
    with conn.execute("SELECT to_regclass(%s) AS t", (f"public.{table}",)) as cur:
        row = cur.fetchone()
    return bool(row and row["t"])


#: `_TOP_MOVERS_SQL` / `_QUALIFIED_POOL_SQL` 共用的过滤参数 —— **一份**,不许两处各写各的
#: (两处过滤一旦分叉,随机基线的分母和实测的分母就不是一个池子,比出来的数没有意义)。
def _pool_params(day: _dt.date) -> dict[str, Any]:
    return {
        "d": day,
        "window_td": WINDOW_TD,
        "min_amount": MIN_AMOUNT_YUAN,
        "st1": "%ST%",
        "st2": "%退%",
        "new_days": NEW_LISTING_DAYS,
    }


def fetch_top_movers(conn: Any, day: _dt.date) -> list[dict[str, Any]]:
    """承诺窗(近 `WINDOW_TD` 交易日)涨幅 top movers(口径见模块头)· 无行 → [](诚实空)"""
    with conn.execute(_TOP_MOVERS_SQL, {**_pool_params(day), "top_n": TOP_N}) as cur:
        return [dict(r) for r in cur.fetchall()]


def _random_baseline_miss_rate(conn: Any, day: _dt.date) -> dict[str, Any]:
    """随机基线:**如果我们的注意力是随机撒的**,会有多大比例的机会落在视野外?

    🔴 它治什么:`miss 率 = 40%` 这个数单独看不出好坏 —— 全市场 5,500 只而视野池 300 只时,
    随机注意力的漏看率是 **94.5%**;此时 40% 说明系统的注意力**远好于随机**。
    没有基线,同一个数既可以被读成「漏得太多要整改」也可以被读成「还行」,
    而两种读法都不是从数据里来的。

    基线 = `1 − 视野池 / 合格池`(视野池四源与 `_gather_evidence` 的视野面逐条对应)。
    对照的是实测 **`not_in_view` 率**(含旧名 `radar_blind`),不是总 miss 率 —— 只有它才是
    「压根没看见」;`blocked` / `passed` / `unseen` 是**看见了之后的事**(底线 / 判断 / 叫醒),
    不是注意力覆盖问题(铁律 44.1:两个问题不许用一个数回答)。

    算不出(任一池为 0)⇒ 返 None,**不返 0** —— 0 是「随机也不会漏」的结论。
    🔴 DEC-239 D7:**视野池 ⊇ 合格池时同样返 None**(`unavailable_reason`),卡面印「基线不可用」——
    DEC-233 起主线页并进视野池后这是常态(09-23 1,391 > 1,297),这把尺已死,主尺换成 `population_t5`。
    """
    try:
        # 存档点:这一段查询失败只退回这一段 —— 不存档点时事务进入 aborted 态,退出 db_session 会把当日已落的对账行一起回滚
        with conn.transaction():
            with conn.execute(_QUALIFIED_POOL_SQL, _pool_params(day)) as cur:
                qual = int((cur.fetchone() or {}).get("n") or 0)
            _union = (
                _VIEW_POOL_MAINLINE_UNION if _table_exists(conn, "market_mainline_daily") else ""
            )
            with conn.execute(
                _VIEW_POOL_SQL.format(mainline_union=_union),
                {"d": day, "d_lo9": _view_lo(conn, day)},
            ) as cur:
                view = int((cur.fetchone() or {}).get("n") or 0)
    except Exception as e:  # noqa: BLE001 · 基线算不出不阻塞对账主体
        logger.warning(f"opportunity_audit · 随机基线算不出 · {type(e).__name__}: {e}")
        return {"baseline_blind_rate": None, "qualified_pool_n": None, "view_pool_n": None}
    return baseline_from_pools(qual, view)


def baseline_from_pools(qual: int, view: int) -> dict[str, Any]:
    """随机基线的纯函数部分(可单测)· 池为 0 或 视野 ⊇ 合格 ⇒ None + 原因,**不返 0**(DEC-239 D7)."""
    if qual <= 0:
        return {
            "baseline_blind_rate": None,
            "qualified_pool_n": qual,
            "view_pool_n": view,
            "unavailable_reason": "合格池为空",
        }
    if view >= qual:
        return {
            "baseline_blind_rate": None,
            "qualified_pool_n": qual,
            "view_pool_n": view,
            "unavailable_reason": (
                f"视野池 {view} ⊇ 合格池 {qual}(DEC-233 起主线页并进视野池 ⇒ 「随机注意力」这把尺结构上失效 · "
                "主尺换 population_t5)"
            ),
        }
    return {
        "baseline_blind_rate": round(max(0.0, 1.0 - view / qual), 4),
        "qualified_pool_n": qual,
        "view_pool_n": view,
        "note": (
            "随机注意力下的「压根没看见」率 = 1 − 视野池/合格池 · "
            "对照实测 not_in_view 率(不是总 miss 率:blocked/passed/unseen 是看见了之后的事)"
        ),
    }


# ── DEC-239 D7 · 首见起算的前瞻收益 + 同日主线页人群基线 ─────────────────────

#: 首见+1 起 N 个交易日的复权收益(批量 · `codes` 数组)· 入场 = 首见后第 1 个交易日收盘,出场 = 第 N+1 个交易日收盘
#: (未满 ⇒ 取 ≤ day 的最后一日 · `td` 记实际经过的交易日数);`td` = 0 表示连入场日都没有 ⇒ 调用方按 None 处理。
_FWD_TN_SQL = """
WITH cal AS (
    SELECT trade_date, row_number() OVER (ORDER BY trade_date) AS rn
    FROM trade_calendar
    WHERE is_trading_day AND trade_date > %(seen)s AND trade_date <= %(day)s
),
e AS (SELECT trade_date AS entry_day FROM cal WHERE rn = 1),
x AS (
    SELECT trade_date AS exit_day, rn - 1 AS td
    FROM cal WHERE rn = LEAST((SELECT max(rn) FROM cal), %(n)s + 1)
)
SELECT q1.code, e.entry_day, x.exit_day, x.td,
       round((((q2.close / q1.close) - 1) * 100)::numeric, 2) AS ret_pct
FROM e CROSS JOIN x
JOIN daily_quotes_qfq q1 ON q1.trade_date = e.entry_day AND q1.code = ANY(%(codes)s)
JOIN daily_quotes_qfq q2 ON q2.trade_date = x.exit_day AND q2.code = q1.code
WHERE q1.close IS NOT NULL AND q1.close > 0 AND q2.close IS NOT NULL
"""

#: 指数同窗(`benchmark_quotes` · 无复权语义)
_FWD_TN_INDEX_SQL = """
WITH cal AS (
    SELECT trade_date, row_number() OVER (ORDER BY trade_date) AS rn
    FROM trade_calendar
    WHERE is_trading_day AND trade_date > %(seen)s AND trade_date <= %(day)s
),
e AS (SELECT trade_date AS entry_day FROM cal WHERE rn = 1),
x AS (
    SELECT trade_date AS exit_day, rn - 1 AS td
    FROM cal WHERE rn = LEAST((SELECT max(rn) FROM cal), %(n)s + 1)
)
SELECT x.td, round((((b2.close / b1.close) - 1) * 100)::numeric, 2) AS ret_pct
FROM e CROSS JOIN x
JOIN benchmark_quotes b1 ON b1.trade_date = e.entry_day AND b1.code = %(code)s
JOIN benchmark_quotes b2 ON b2.trade_date = x.exit_day AND b2.code = %(code)s
WHERE b1.close IS NOT NULL AND b1.close > 0 AND b2.close IS NOT NULL
"""

#: 某个 seen_day 主线页全员:hit ∪ surge ∪ 龙头(与 `_VIEW_POOL_MAINLINE_UNION` 同一张页,只取那一天)
_POPULATION_CODES_SQL = """
SELECT DISTINCT c FROM (
    SELECT h->>'code' AS c
    FROM market_mainline_daily m,
         LATERAL jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb) || COALESCE(m.surge_codes, '[]'::jsonb)) AS h
    WHERE m.trade_date = %(seen)s
    UNION
    SELECT leader_code FROM market_mainline_daily WHERE trade_date = %(seen)s AND leader_code IS NOT NULL
) t WHERE c IS NOT NULL
"""

#: 人群 / 指数基线的默认窗与指数(中证 1000 · 本 job 自选的小盘参照:合格池以中小盘为主)
#: ⚠️ 2026-10-07 订正(DEC-272 量尺体检):此处原写「与 `winrate_strata` 的小盘基准同码」—— **不对**。
#:    分层胜率的 alpha 一直是「个股 − 沪深300」(`benchmark_jobs.ALPHA_BENCHMARK_CODE` = 000300),
#:    DEC-272 起改按市值匹配(`src/core/size_benchmark.py` · 大盘 000300 / 中盘 000905 / 小盘 000852);
#:    两处不是同一把尺,跨表比较前先对齐基准。
FWD_WINDOW_TD = 5
BASELINE_INDEX_CODE = "000852"


def seen_day_of(ev: dict[str, Any]) -> _dt.date | None:
    """首见日 = min(窗内首次进 shortlist, 窗内首次上主线页)· 两端都没有 ⇒ None(纯函数)."""
    ds: list[_dt.date] = []
    for k in ("view_first_day", "mainline_first_day"):
        v = ev.get(k)
        if not v:
            continue
        try:
            ds.append(v if isinstance(v, _dt.date) else _dt.date.fromisoformat(str(v)))
        except ValueError:
            continue
    return min(ds) if ds else None


def _median(vals: list[float]) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    mid = len(s) // 2
    return round(s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2, 2)


def fwd_tn_from_seen(
    conn: Any, codes: list[str], seen_day: _dt.date, day: _dt.date, n: int = FWD_WINDOW_TD
) -> dict[str, dict[str, Any]]:
    """批量:每只 code → {ret_pct, td, matured, entry_day, exit_day} · 算不出的 code 不在返回里(不填 0)."""
    if not codes:
        return {}
    out: dict[str, dict[str, Any]] = {}
    with conn.execute(
        _FWD_TN_SQL, {"seen": seen_day, "day": day, "n": n, "codes": list(codes)}
    ) as cur:
        for r in cur.fetchall():
            td = int(r["td"] or 0)
            if td < 1:
                continue  # 连入场后的第一个交易日都没到 ⇒ 没有收益可言
            out[str(r["code"])] = {
                "ret_pct": float(r["ret_pct"]),
                "td": td,
                "matured": td >= n,
                "entry_day": r["entry_day"].isoformat(),
                "exit_day": r["exit_day"].isoformat(),
            }
    return out


def population_t5(
    conn: Any, seen_day: _dt.date, day: _dt.date, n: int = FWD_WINDOW_TD
) -> dict[str, Any]:
    """同一 seen_day 主线页全员(hit ∪ surge ∪ 龙头)按同一入场 / 出场规则的 t_n 中位 · 分母并排 · 算不出 None."""
    if not _table_exists(conn, "market_mainline_daily"):
        return {"pop_t5_median": None, "pop_t5_n": 0, "pop_codes_n": 0, "why": "主线表未建"}
    with conn.execute(_POPULATION_CODES_SQL, {"seen": seen_day}) as cur:
        codes = [str(r["c"]) for r in cur.fetchall()]
    if not codes:
        return {
            "pop_t5_median": None,
            "pop_t5_n": 0,
            "pop_codes_n": 0,
            "why": f"{seen_day} 主线页无行",
        }
    fwd = fwd_tn_from_seen(conn, codes, seen_day, day, n)
    matured = [v["ret_pct"] for v in fwd.values() if v["matured"]]
    return {
        "pop_t5_median": _median(matured),
        "pop_t5_n": len(matured),
        "pop_codes_n": len(codes),
        "pop_t5_partial_n": sum(1 for v in fwd.values() if not v["matured"]),
        # DEC-272 · 同日对照组要「页上其余的票」逐只收益(只在内存里用,不进每行 detail —— 那会让每行多两百个码)
        "pop_rets": {c: v["ret_pct"] for c, v in fwd.items() if v["matured"]},
    }


def same_day_control(
    own_t5: float | None,
    own_matured: bool,
    pop_rets: dict[str, float],
    selected: set[str],
) -> dict[str, Any]:
    """DEC-272 · 同日对照组(纯函数):同一 seen_day 主线页里**不在本日入选名单**的票的已满 t5.

    `vs_ctrl_pp` = 本票首见后 t5 − 对照组均值(本票未满 5 日 / 对照组空 ⇒ None,不填 0)。
    🔴 选择偏差没有因此消失:入选看的是窗口涨幅榜,首见后 t5 落在同一个窗里 ⇒ 这个差仍偏高(是上界);
    对照组只扣掉了「那天整张页都在涨」的那一截。
    """
    ctrl = [float(v) for c, v in pop_rets.items() if c not in selected]
    mean = round(sum(ctrl) / len(ctrl), 2) if ctrl else None
    vs = (
        round(float(own_t5) - mean, 2)
        if (own_matured and own_t5 is not None and mean is not None)
        else None
    )
    return {
        "ctrl_t5_n": len(ctrl),
        "ctrl_t5_mean": mean,
        "ctrl_t5_median": _median(ctrl),
        "vs_ctrl_pp": vs,
    }


def control_diff(rows: list[dict[str, Any]], category: str | None = None) -> dict[str, Any]:
    """DEC-272 · 入选票 − 同日对照组 的汇总(纯函数):n · 首见日数 · 均值 / 中位差 · 按首见日分簇自助 95% CI.

    `category` 给定 ⇒ 只算该归因(折算旧名);None ⇒ 全榜。n < SMALL_SAMPLE_N_EFF ⇒ `small`(只报方向)。
    """
    pairs: list[tuple[_dt.date, float]] = []
    for r in rows:
        if category is not None and canon_category(r.get("miss_category")) != category:
            continue
        ev = r.get("ev") or {}
        v, sd = ev.get("vs_ctrl_pp"), ev.get("seen_day")
        if v is None or not sd:
            continue
        try:
            d = sd if isinstance(sd, _dt.date) else _dt.date.fromisoformat(str(sd))
        except ValueError:
            continue
        pairs.append((d, float(v)))
    vals = [v for _, v in pairs]
    ci = cluster_boot_mean_ci(by_day(pairs)) if pairs else None
    return {
        "n": len(vals),
        "seen_days": len({d for d, _ in pairs}),
        "mean_pp": round(sum(vals) / len(vals), 2) if vals else None,
        "median_pp": _median(vals),
        "ci_pp": [round(ci[0], 2), round(ci[1], 2)] if ci else None,
        "separable": ci_excludes_zero(ci),
        "small": len(vals) < SMALL_SAMPLE_N_EFF,
    }


def index_t5(
    conn: Any,
    seen_day: _dt.date,
    day: _dt.date,
    n: int = FWD_WINDOW_TD,
    code: str = BASELINE_INDEX_CODE,
) -> dict[str, Any]:
    """指数同窗收益(中证 1000 默认)· 未满 n 日如实带 td · 算不出 None."""
    try:
        # 存档点放在自己的 try 里:本函数吞掉查询错误后正常返回,若只有调用方那一层存档点,它退出时 RELEASE 会撞上
        #   失败态事务 ⇒ 下一只票的 INSERT 照样失败、当天整批回滚(DEC-340 独立评审实测 · 连库用例钉)
        with (
            conn.transaction(),
            conn.execute(
                _FWD_TN_INDEX_SQL, {"seen": seen_day, "day": day, "n": n, "code": code}
            ) as cur,
        ):
            r = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 基准表缺不阻塞对账
        logger.warning(f"opportunity_audit · 指数同窗算不出 · {type(e).__name__}: {e}")
        return {"index_t5": None, "index_t5_td": None, "index_code": code}
    if not r or int(r["td"] or 0) < 1:
        return {"index_t5": None, "index_t5_td": None, "index_code": code}
    return {"index_t5": float(r["ret_pct"]), "index_t5_td": int(r["td"]), "index_code": code}


def population_baseline(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总(纯函数 · 可单测):`unseen`(在视野里没人答 · 旧名折算)行的首见后 t5 中位 vs 各自人群中位 vs 指数中位 ·
    分母并排 · 不填 0。返回键带 `unseen` 前缀(DEC-340 · 旧落库行是 `unruled_*` 键 · 原样留着不改写)."""
    unseen = [r for r in rows if canon_category(r.get("miss_category")) == "unseen"]
    own = [
        float(r["ev"]["seen1_t5"]) for r in unseen if (r.get("ev") or {}).get("seen1_t5_matured")
    ]
    pop = [
        float(r["ev"]["pop_t5_median"])
        for r in unseen
        if (r.get("ev") or {}).get("pop_t5_median") is not None
    ]
    # 指数同窗只取已满 n 日的行(与 own / pop 同口径 · 未满的 index_t5 是部分窗,不进中位)
    idx = [
        float(r["ev"]["index_t5"])
        for r in unseen
        if (r.get("ev") or {}).get("index_t5") is not None
        and int((r.get("ev") or {}).get("index_t5_td") or 0) >= FWD_WINDOW_TD
    ]
    all_own = [
        float(r["ev"]["seen1_t5"]) for r in rows if (r.get("ev") or {}).get("seen1_t5_matured")
    ]
    return {
        "window_td": FWD_WINDOW_TD,
        "index_code": BASELINE_INDEX_CODE,
        "unseen_n": len(unseen),
        "unseen_seen1_t5_median": _median(own),
        "unseen_seen1_t5_matured_n": len(own),
        "pop_t5_median": _median(pop),
        "pop_rows_n": len(pop),
        "index_t5_median": _median(idx),
        "all_rows_seen1_t5_median": _median(all_own),
        "all_rows_matured_n": len(all_own),
        # 🔴 DEC-272(2026-10-07 量尺体检)· 同日对照:入选票 − 同一 seen_day 页上**未入选**的票(每行先算差,再按首见日分簇)
        "control": {
            "unseen": control_diff(rows, "unseen"),
            "all": control_diff(rows),
            "note": (
                "差 = 首见后 t5 − 同一 seen_day 主线页未入本日榜的票的 t5 均值(pp)· CI = 按首见日分簇自助 95% · "
                "⚠️ 入选看的是 10 日涨幅榜,首见后 t5 落在同一窗内 ⇒ 差仍偏高(上界),对照组只扣掉「整页都在涨」那一截"
            ),
        },
        "note": (
            "首见+1 起 5 个交易日复权收益 · 人群 = 各行各自 seen_day 主线页全员(hit ∪ surge ∪ 龙头)同规则中位 · "
            f"指数 = 中证 1000 同窗 · n<{SMALL_SAMPLE_N_EFF} 只报方向不念倍数(DEC-226)· "
            "🔴 三数并排是选出来的赢家对全页 —— 选在结果上,必然偏高;判读看 `control`(同日对照差 + CI)"
        ),
    }


# ── 三问证据收集(全部相对 target_date · 回放语义正确)─────────────────


_MOVE_WINDOW_D0_SQL = """
SELECT min(trade_date) AS d0 FROM (
    SELECT trade_date FROM trade_calendar
    WHERE is_trading_day AND trade_date <= %(d)s
    ORDER BY trade_date DESC LIMIT %(window_td)s
) t
"""


def _view_lo(conn: Any, day: _dt.date) -> _dt.date:
    """研判 / 预裁 / 视野三面的回看起点 = **涨幅承诺窗起点**(与 `_TOP_MOVERS_SQL` 的 `cal.d0` 同一条 SQL · 同一天).

    🔴 2026-10-18 周会 #959:原 `lookback_floor(day, 9)` 只盖约 7 个交易日,而本 job 审的是 `WINDOW_TD` 个交易日的涨幅 ⇒
    涨势起点被看见 / 被否的票,一周后那条记录滑出窗,改判「不在视野」(审的那段涨幅里明明看见过)。
    长假盲区(2026-10-09 A12)照旧由 `lookback_floor` 兜:两条下沿取更早;日历表无行 ⇒ 退回 `lookback_floor`(不更差)。
    """
    lo = lookback_floor(day, 9)
    with conn.execute(_MOVE_WINDOW_D0_SQL, {"d": day, "window_td": WINDOW_TD}) as cur:
        row = cur.fetchone()
    d0 = row.get("d0") if row else None
    return min(lo, d0) if d0 else lo


def _gather_evidence(conn: Any, day: _dt.date, code: str) -> dict[str, Any]:
    """对单只 top mover 收集三问证据(执行面 / 研判面 / 视野面)· 全部机械查询"""
    ev: dict[str, Any] = {}
    lo9 = _view_lo(conn, day)  # 涨幅承诺窗起点(三面同窗 · 长假不漏 · 见 `_view_lo`)

    # 执行面:当日真实成交
    with conn.execute(
        "SELECT count(*) AS n FROM decisions WHERE stock_code = %s "
        "AND decision_class = 'execution' AND actually_executed "
        "AND (decision_date AT TIME ZONE 'Asia/Shanghai')::date = %s",
        (code, day),
    ) as cur:
        ev["executed_today"] = int(cur.fetchone()["n"])

    # 执行面:持仓中(entry 在 day 之前;回放时按当时状态近似 —— closed_at 晚于 day 也算当时持有)
    with conn.execute(
        "SELECT count(*) AS n FROM holdings WHERE code = %s "
        "AND first_added_at::date <= %s AND (closed_at IS NULL OR closed_at::date >= %s)",
        (code, day, day),
    ) as cur:
        ev["holding"] = int(cur.fetchone()["n"])
    # 执行面:买过已离场(DEC-340 A6 · 证据窗内平仓且早于当日 ⇒ `passed` · `passed_by` 记 `exited`;当日还持有的是上面那条 = hit)
    with conn.execute(
        "SELECT closed_at::date AS d FROM holdings WHERE code = %s "
        "AND first_added_at::date <= %s AND closed_at IS NOT NULL "
        "AND closed_at::date >= %s AND closed_at::date < %s ORDER BY closed_at",
        (code, day, lo9, day),
    ) as cur:
        ev["exited_in_window"] = [r["d"].isoformat() for r in cur.fetchall()]

    # 执行面:当日腿状态(fired / armed)
    # 回放语义近似:armed 判定用「armed_at ≤ day 且(现仍活 或 处置时刻 ≥ day)」——
    # 台账无 disarm 时刻独立列,disposed_at 为最近处置时刻;精度足够五归因(detail 留痕)
    with conn.execute(
        "SELECT count(*) FILTER (WHERE status = 'fired' AND fired_at::date = %s) AS fired_n, "
        "count(*) FILTER (WHERE armed_at::date <= %s "
        "                 AND (status IN ('armed','pending_arm') "
        "                      OR (disposed_at IS NOT NULL AND disposed_at::date >= %s))) "
        "  AS armed_n "
        "FROM trigger_ledger WHERE code = %s",
        (day, day, day, code),
    ) as cur:
        row = cur.fetchone()
    ev["leg_fired_today"] = int(row["fired_n"])
    ev["leg_armed"] = int(row["armed_n"])

    # 执行面:活预案(当时活着的 born/armed/triggered)
    with conn.execute(
        "SELECT count(*) AS n FROM trade_plans WHERE code = %s "
        "AND created_at::date <= %s "
        "AND status IN ('provisional','born','armed','triggered','partial')",
        (code, day),
    ) as cur:
        ev["live_plans_now"] = int(cur.fetchone()["n"])

    # 研判面:涨幅承诺窗内旧裁决行 observe / reject(`_view_lo` · 2026-10-18 #959 起与涨幅榜同窗)· 命中 ⇒ `passed`(DEC-340 A5)
    #   `court_rejected` 是证据键(旧行 detail 同名 · 两段可比),不是归因名;`court_rejected_by` 记来源(task_id,没有就写 source)
    with conn.execute(
        "SELECT action_type::text AS a, (decision_date AT TIME ZONE 'Asia/Shanghai')::date AS d, "
        "task_id, source "
        "FROM decisions WHERE stock_code = %s AND voided_at IS NULL "
        "AND decision_class IS DISTINCT FROM 'execution' "
        # 🔴 DEC-243 D1(2026-09-25):庭前机械预裁行(source='mechanical' · action=observe)**不是一次裁决** ——
        #   它只说「上桌了 · 排第几」;算进来会把「放过」灌水、把「在视野里没人答」假清零(交接件 §段一 明写)。
        "AND COALESCE(source, '') <> 'mechanical' "
        "AND (decision_date AT TIME ZONE 'Asia/Shanghai')::date "
        "    BETWEEN %s AND %s "
        "ORDER BY decision_date DESC LIMIT 10",
        (code, lo9, day),
    ) as cur:
        recent = [dict(r) for r in cur.fetchall()]
    # DEC-243 D1 读数:该票在研判窗内(与上面旧裁决行同窗)**最好的**机械预裁名次(None = 窗内没预裁过 / 不在候选面)。
    #   🔴 只作读数,没有目标值(DEC-340 · 庭不再裁候选票 · 机器不排名 `prerank.no_stage_prior`):原来周会把
    #   「上桌未裁里名次 ≤ N 的只数」当应为 0 的验收数念,那是冲着「庭必裁完前 N 名」定的,那条已随 DEC-327 / DEC-338 退场。
    #   🔴 2026-10-07(周会 `#829` ①):原写法只认 `data_date = 审计日` ⇒ 审计 17:35 跑、当日预裁 20:10 才落,
    #   非开庭日根本无预裁 ⇒ 09-28/29/30 共 28 行全 null(实有 688185 rank 9)—— 读数恒空和「没有」长得一样。
    #   🔴 2026-11-11(台账 #1134 ① · 周会 11-08 D2):原不滤 `voided_at` ⇒ 同庭日后一班候选面里已没有它、
    #   被 DEC-243 幂等重跑作废的旧名次(「预裁下桌」)仍当最好名次 —— 000701 rank 18 / 603006 rank 4(10-29 班 · 10-30 02:27 下桌)
    #   连续第 2 周读成假阳性。与 `court_face_check._SQL_PRERANK_TOP` 同口径只认在用行。
    with conn.execute(
        "SELECT (e->>'rank')::int AS rank, (e->>'in_top_n')::bool AS in_top_n, "
        "       (e->>'data_date')::date AS dd "
        "FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
        "WHERE d.stock_code = %s AND d.source = 'mechanical' AND d.task_id = 'court_prerank' "
        "AND d.voided_at IS NULL "
        "AND e->>'audit' = 'dec243_prerank' AND e->>'rank' IS NOT NULL "
        "AND (e->>'data_date')::date BETWEEN %s AND %s "
        "ORDER BY (e->>'rank')::int ASC, (e->>'data_date')::date ASC LIMIT 1",
        (code, lo9, day),
    ) as cur:
        _pr = cur.fetchone()
    ev["prerank_rank"] = int(_pr["rank"]) if _pr and _pr.get("rank") is not None else None
    ev["prerank_in_top_n"] = (
        bool(_pr["in_top_n"]) if _pr and _pr.get("in_top_n") is not None else None
    )
    ev["prerank_date"] = _pr["dd"].isoformat() if _pr and _pr.get("dd") is not None else None
    ev["recent_court_actions"] = [f"{r['a']}@{r['d']}" for r in recent]
    _rej = [r for r in recent if r["a"] in _DECISION_PASS_ACTIONS]
    ev["court_rejected"] = bool(_rej)
    ev["court_rejected_by"] = sorted(
        {str(r.get("task_id") or r.get("source") or "unknown") for r in _rej}
    )
    ev["court_bought"] = any(r["a"] in ("buy", "conditional_buy") for r in recent)

    # 视野面:shortlist 近 5 日(gate 状态)
    with conn.execute(
        "SELECT trade_date, gate FROM shortlist_daily WHERE code = %s "
        "AND trade_date BETWEEN %s AND %s ORDER BY trade_date DESC LIMIT 3",
        (code, lo9, day),
    ) as cur:
        sl = [dict(r) for r in cur.fetchall()]
    ev["shortlist_recent"] = [f"{r['gate']}@{r['trade_date']}" for r in sl]
    # 🔴 v6-C(2026-08-27 · C 组交叉修)· 本项降为**历史行兼容判据**:
    #   它匹配的是 v6 前的英文门文案(…fail…);v6 起 gate 列是红旗**中文文案**
    #   (红旗✓/红旗✗:<flag_id>/红旗缺数/…),`in "fail"` 对新行恒 False。
    #   ⚠️ 这不是缺口:v6 现役的「被闸拦」判据 = 上面的 `redflag_hard_n`(直查
    #   redflag_daily 同一 hard∧flag/no_data 口径),两者在视野判据(`_in_view_evidence`)里并联。
    #   ⇒ 保留本项只为**回放 v6 前的历史日**;新行走红旗直查,不解析文案
    #   (quality_tier:`shortlist.gate` gate_role=display,判定位是 `rf_ok`)。
    ev["shortlist_gate_fail"] = any("fail" in str(r["gate"] or "").lower() for r in sl)

    # 视野面:主线 key_stocks 成员(active_directions 现状 · 回放时如实标「现状近似」)
    with conn.execute(
        "SELECT direction_key FROM active_directions WHERE status = 'active' "
        "AND key_stocks::text LIKE %s LIMIT 1",
        (f"%{code}%",),
    ) as cur:
        row = cur.fetchone()
    ev["mainline_member_of"] = str(row["direction_key"]) if row else None

    # 视野面:红旗 hard flag(A 组表 · 未就绪如实 no_data)
    if _table_exists(conn, "redflag_daily"):
        with conn.execute(
            "SELECT count(*) AS n FROM redflag_daily WHERE code = %s "
            "AND as_of = (SELECT max(as_of) FROM redflag_daily WHERE as_of <= %s) "
            "AND severity = 'hard' AND state IN ('flag','no_data')",
            (code, day),
        ) as cur:
            ev["redflag_hard_n"] = int(cur.fetchone()["n"])
    else:
        ev["redflag_hard_n"] = None  # 表未建 · no_data

    # 视野面:候选池(#206 拍板语义 = **机器盯盘宇宙** · removed_at IS NULL 即 active)
    # 🔴 PLAN 7.4 补入:此前三源视野面(shortlist / key_stocks / redflag)**不含候选池**,
    #    于是一只早就在池子里被机器每天扫的票,漏了会被归成 `not_in_view`(当时叫 `radar_blind` 雷达没看见)——
    #    那是错的归因,而且方向最贵:它把「看见了没下注」说成「没看见」,
    #    治法会朝「加宽雷达」走,而真正该问的是「为什么看见了不下注」。
    with conn.execute(
        "SELECT 1 FROM candidate_pool WHERE code = %s AND removed_at IS NULL LIMIT 1", (code,)
    ) as cur:
        ev["in_candidate_pool"] = cur.fetchone() is not None

    # 视野面:市场主线簇(DEC-233 · 2026-09-19)—— 证据包「市场主线页」印过它 = 系统看得见;
    #   同时记窗内**首次**上主线页的日子与首次进 shortlist 的日子,两者之差 = 先手日差
    #   (正 = 我们比市场晚看见;None = 任一端没有)。表未建 ⇒ 两格 None,不算 in_view。
    ev["in_market_mainline"] = False
    ev["mainline_first_day"] = None
    ev["view_first_day"] = None
    if _table_exists(conn, "market_mainline_daily"):
        with conn.execute(_SQL_MAINLINE_FIRST_DAY, {"code": code, "d": day, "d_lo9": lo9}) as cur:
            _row = cur.fetchone()
        _mfd = _row.get("d") if _row else None
        if _mfd is not None:
            ev["in_market_mainline"] = True
            ev["mainline_first_day"] = _mfd.isoformat()
    with conn.execute(
        "SELECT min(trade_date) AS d FROM shortlist_daily WHERE code = %s "
        "AND trade_date BETWEEN %s AND %s",
        (code, lo9, day),
    ) as cur:
        _row = cur.fetchone()
    _vfd = _row.get("d") if _row else None
    if _vfd is not None:
        ev["view_first_day"] = _vfd.isoformat()

    # 视野面:所属行业雷达翻转(A 组表 · 未就绪如实 no_data)
    ev["sector_flip"] = None
    if _table_exists(conn, "sector_state_daily"):
        with conn.execute(
            _SQL_SECTOR_FLIP,
            {
                "code": code,
                "day": day,
                "lookback": RADAR_FLIP_LOOKBACK_DAYS,
                "flip_lo": lookback_floor(day, RADAR_FLIP_LOOKBACK_DAYS),
            },
        ) as cur:
            row = cur.fetchone()
        if row:
            ev["sector_flip"] = f"{row['sector_name']}→{row['state']}@{row['trade_date']}"
    return ev


# ── DEC-340 · 执行官那一栏(三本账 · 证据只走机会账同一个口 `opportunity_ledger.desk_outcomes` / `outcome_for`)──────
# 机会账的规则键(`score.opportunity_ledger`)登在机会账自己的执行点上;本段只复用它的取数与判法、不另立口径
# (两套口径 = 对账与机会账说两句话)· 对账本身是读数,不是规则执行点。

#: 新行 `detail.basis`(旧行没有这个键 = 庭的裁决行口径 · 读方按它分段,不按日期硬编码)
DESK_BASIS = "desk"
#: 在视野里的三格(与机会账 `opportunity_ledger.OUTCOMES` 去掉 `bought` 同名 · 迁移 0344 的 CHECK 收它们)
DESK_CATEGORIES: tuple[str, ...] = ("blocked", "passed", "unseen", "unattended")
#: 三本账(任一张表不存在 ⇒ 那一天按「没有执行官证据」处理 · `detail.desk_window.missing` 记缺哪张)
DESK_LEDGER_TABLES: tuple[str, ...] = (
    "desk_directives",
    "desk_quick_check_rejections",
    # DEC-341 派工单 E2:被拦一格并进写口闸拒表(`desk_rejections.rejections_of` 两表并一列 · 迁移 0345)
    "desk_gate_rejections",
    "desk_pass_ledger",
)
#: 旧裁决行里算「放过」的动作(原 `court_rejected` 判据 · 一个字没动)
_DECISION_PASS_ACTIONS: tuple[str, ...] = ("observe", "reject", "phantom_purge")
#: 这只票那一天不在任何线上时传给 `outcome_for` 的线键 —— 放过账的线键非空,这个值不会等于任何真线键 ⇒ 只认点票的行
_NO_LINE = "\x00"
#: 放过账一行里点到的票最多留几只进 `detail.desk_window.passed[].codes`(只为看得见「它点的是谁」)
PASS_CODES_KEEP = 8


def desk_as_of(d: _dt.date, audit_day: _dt.date, now: _dt.datetime) -> _dt.datetime:
    """某一天三本账截到哪一刻(纯函数):过去的日子 = 当天日终(收盘后补记的行也收);审计当天 = 作业运行那一刻与日终取早."""
    eod = _dt.datetime.combine(d, _dt.time.max, tzinfo=_CN_TZ)
    return min(now, eod) if d >= audit_day else eod


_SQL_WINDOW_DAYS = (
    "SELECT trade_date FROM trade_calendar WHERE is_trading_day "
    "AND trade_date BETWEEN %s AND %s ORDER BY trade_date"
)


def _window_days(conn: Any, lo: _dt.date, day: _dt.date) -> list[_dt.date]:
    """证据窗里的交易日(日历表没有这一段 ⇒ 退回自然日:三本账只在交易日有行,多查几天不改结果)."""
    try:
        with conn.transaction(), conn.execute(_SQL_WINDOW_DAYS, (lo, day)) as cur:
            days = [r["trade_date"] for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 日历读不到不阻塞(退回自然日)
        logger.warning(f"opportunity_audit · 证据窗交易日读不到 · {type(e).__name__}: {e!s:.120}")
        days = []
    if days:
        return days
    return [lo + _dt.timedelta(days=i) for i in range((day - lo).days + 1)]


def load_desk_window(
    conn: Any, lo: _dt.date, day: _dt.date, now: _dt.datetime | None = None
) -> dict[str, Any]:
    """证据窗内逐日三本账(每天调一次 `desk_outcomes` · 全部审计票共用)· 返 {lo, hi, days: {日: 三本账}, missing, errors}.

    三本账任一张表不存在 ⇒ 每一天都记进 `missing`(不查);某一天查询失败 ⇒ 记进 `errors`(存档点退回 · 不连累别的天与已落的行)。
    """
    from src.fetch.opportunity_ledger import desk_outcomes

    now = now or now_cn()
    days = _window_days(conn, lo, day)
    absent = [t for t in DESK_LEDGER_TABLES if not _table_exists(conn, t)]
    out: dict[str, Any] = {"lo": lo, "hi": day, "days": {}, "missing": {}, "errors": {}}
    # 🔴 全盘复盘 12-03 C-2(M098 · M121):审计那一天两场执行官在不在(缺席日不拿前几天的放过把窗填满)
    try:
        from src.fetch.opportunity_ledger import desk_presence

        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            out["presence"] = desk_presence(cur, day)
    except Exception as e:  # noqa: BLE001 · 座位读不到 ⇒ 判不了(不当缺席)
        out["presence"] = {"day": "unknown", "why": f"{type(e).__name__}"}
    for d in days:
        if absent:
            out["missing"][d.isoformat()] = list(absent)
            continue
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                out["days"][d] = desk_outcomes(cur, d, desk_as_of(d, day, now))
        except Exception as e:  # noqa: BLE001 · 那一天按「没有执行官证据」处理(A14)
            out["errors"][d.isoformat()] = f"{type(e).__name__}: {e!s:.120}"
            logger.warning(f"opportunity_audit · {d} 三本账读不到 · {type(e).__name__}: {e!s:.120}")
    return out


_SQL_LINES_BY_DAY = """
SELECT DISTINCT trade_date, code, line_key FROM line_member_tick
WHERE trade_date BETWEEN %(lo)s AND %(hi)s AND code = ANY(%(codes)s)
  AND line_key IS NOT NULL AND tick_ts <= %(as_of)s
"""


def load_lines_by_day(
    conn: Any, codes: Iterable[str], lo: _dt.date, day: _dt.date, as_of: _dt.datetime
) -> tuple[dict[str, dict[_dt.date, set[str]]], str | None]:
    """每只票每一天所属的线(机会账取线内成员的同一张成员表 · 全部角色都算)· 返 ({code: {日: {线键}}}, 读不到的原因 | None)."""
    cs = sorted({str(c) for c in codes})
    out: dict[str, dict[_dt.date, set[str]]] = {}
    if not cs:
        return out, None
    if not _table_exists(conn, "line_member_tick"):
        return out, "line_member_tick 表不存在 ⇒ 只认点票的放过行"
    try:
        with (
            conn.transaction(),
            conn.execute(
                _SQL_LINES_BY_DAY, {"lo": lo, "hi": day, "codes": cs, "as_of": as_of}
            ) as cur,
        ):
            for r in cur.fetchall():
                out.setdefault(str(r["code"]), {}).setdefault(r["trade_date"], set()).add(
                    str(r["line_key"])
                )
    except Exception as e:  # noqa: BLE001 · 成员表读不到 ⇒ 只认点票的放过行(如实记)
        return {}, f"{type(e).__name__}: {e!s:.120}"
    return out, None


def _jsonable(x: Any) -> Any:
    """desk 证据里的时间 / 小数 → 能进 jsonb 的值."""
    if isinstance(x, Mapping):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple | set):
        return [_jsonable(v) for v in x]
    if isinstance(x, _dt.datetime | _dt.date):
        return x.isoformat()
    if isinstance(x, Decimal):
        return float(x)
    return x


def desk_window_evidence(
    code: str,
    lines_of_day: Mapping[_dt.date, Iterable[str]],
    win: Mapping[str, Any],
) -> dict[str, Any]:
    """一只票证据窗内三本账的命中(纯函数 · A3 / A4 / A7 / A8)· 判法全走 `opportunity_ledger.outcome_for`.

    每一格单独喂 `outcome_for`(只放那一本账),这样被拦 / 放过 / 买过三样同时有时都收得下 —— 归因按优先级取一个是 `classify` 的事。
    放过账逐行喂:那一天它所属的每条线都试一遍(点线的行),不在任何线上只认点票的行(`_NO_LINE`)。
    """
    from src.fetch.opportunity_ledger import line_passes_of, outcome_for

    blocked: list[dict[str, Any]] = []
    passed: list[dict[str, Any]] = []
    bought: list[dict[str, Any]] = []
    woken: list[dict[str, Any]] = []
    days: Mapping[_dt.date, Mapping[str, Any]] = win.get("days") or {}
    for d in sorted(days):
        desk = days[d]
        iso = d.isoformat()
        o, ref, _ec = outcome_for(
            code, _NO_LINE, {"bought": desk.get("bought") or {}, "blocked": {}, "passes": []}
        )
        if o == "bought":
            bought.append({"day": iso, **_jsonable(ref)})
        o, ref, _ec = outcome_for(
            code, _NO_LINE, {"bought": {}, "blocked": desk.get("blocked") or {}, "passes": []}
        )
        if o == "blocked":
            blocked.append({"day": iso, **_jsonable(ref)})
        lines = sorted({str(x) for x in (lines_of_day.get(d) or ())}) or [_NO_LINE]
        for p in desk.get("passes") or []:
            one = {"bought": {}, "blocked": {}, "passes": [p]}
            # 🔴 续做二:线级放过(那一行没点任何票)不经 outcome_for 认成本票的「放过」—— 照收进证据(via=line · 按线计那一列的来源)
            lp = next((lk for lk in lines if line_passes_of(one, lk)), None)
            if lp is not None:
                passed.append(
                    {
                        "day": iso,
                        "pass_id": p.get("id"),
                        "kind": p.get("kind"),
                        "reason": p.get("reason"),
                        "via": "line",
                        "line_key": lp,
                        "codes": [],
                    }
                )
                continue
            row_codes0 = [str(c) for c in (p.get("codes") or [])]
            if (
                row_codes0
                and code not in row_codes0
                and str(p.get("line_key") or "") in lines
                and str(p.get("task_id") or "") != "line_pulse"
            ):
                # 只点到同线别的票 ⇒ 照收进证据(读方能看见这条线被叫醒并放过过)· 不算本票、也不算线级
                passed.append(
                    {
                        "day": iso,
                        "pass_id": p.get("id"),
                        "kind": p.get("kind"),
                        "reason": p.get("reason"),
                        "via": "line_other_codes",
                        "line_key": p.get("line_key"),
                        "codes": row_codes0[:PASS_CODES_KEEP],
                    }
                )
                continue
            for lk in lines:
                o, ref, _ec = outcome_for(code, lk, one)
                if o == "passed":
                    row_codes = [str(c) for c in (p.get("codes") or [])]
                    # 放过账每一行都带线键(写口必填)⇒ 点别的票的行也会按「点线」认到同线的票,三种分开记:
                    #   code = 这一行点到了它 · line = 这一行没点任何票(线级)· line_other_codes = 点的是同线别的票
                    #   (后一种只说明这条线被叫醒并放过过,不是对这只票的判断 · 读方分开念 · `passed_kind`)
                    via = (
                        "code"
                        if code in row_codes
                        else ("line_other_codes" if row_codes else "line")
                    )
                    passed.append(
                        {
                            "day": iso,
                            **_jsonable(ref),
                            "via": via,
                            "line_key": p.get("line_key"),
                            "codes": row_codes[:PASS_CODES_KEEP],
                        }
                    )
                    break
                if ref:  # 机器补记的「必答没答」点到它或它的线 —— 被叫醒了没答,不是放过
                    woken.append({"day": iso, **_jsonable(ref), "line_key": p.get("line_key")})
                    break
    window: dict[str, Any] = {
        "lo": _jsonable(win.get("lo")),
        "hi": _jsonable(win.get("hi")),
        "days_n": len(days),
        "blocked": blocked,
        "passed": passed,
        "bought": bought,
        "missing": dict(win.get("missing") or {}),
        "errors": dict(win.get("errors") or {}),
    }
    if win.get("lines_error"):
        window["lines_error"] = win["lines_error"]
    # 🔴 全盘复盘 12-03 C-2(M098)· 续做二:「看过并放过」只认**点到本票**的放过(via=code);线级放过(那一行没点票 · via=line)
    #    另出一列按线计(`line_pass_keys`)· 只点到同线别的票(via=line_other_codes)照收进证据但哪边都不算
    own = [p for p in passed if p.get("via") == "code"]
    line_keys = sorted(
        {str(p.get("line_key")) for p in passed if p.get("via") == "line" and p.get("line_key")}
    )
    return {
        "desk_blocked": bool(blocked),
        "desk_passed": bool(own),
        "desk_bought": bool(bought),
        "woken_unanswered": woken,
        "desk_window": window,
        "day_unattended": (win.get("presence") or {}).get("day") == "unattended",
        "line_pass_keys": line_keys,
    }


def passed_by(ev: Mapping[str, Any]) -> list[str]:
    """「看过并放过」的全部来源(纯函数 · A4 / A5 / A6 · 可多值):`desk` · `decision:<task_id | source>` · `exited`."""
    out: list[str] = []
    if ev.get("desk_passed"):
        out.append(DESK_BASIS)
    if ev.get("court_rejected"):
        out += [f"decision:{s}" for s in (ev.get("court_rejected_by") or ["unknown"])]
    if ev.get("exited_in_window"):
        out.append("exited")
    return out


#: 「看过并放过」一行只取一个主来源(多样证据时的先后 · 卡面与周会按它分拆 · 不合成一个数):
#:   点到本票 > 线级放过 > 只点到同线别的票 > 旧裁决行 > 买过已离场
PASSED_KINDS: tuple[str, ...] = ("desk_code", "desk_line", "desk_line_other", "decision", "exited")
_PASSED_KIND_CN: dict[str, str] = {
    "desk_code": "点到本票",
    "desk_line": "线级放过",
    "desk_line_other": "只点到同线别的票",
    "decision": "旧裁决行",
    "exited": "买过已离场",
}


def passed_kind(ev: Mapping[str, Any]) -> str | None:
    """「看过并放过」的主来源(纯函数 · 一行一个 · 值 ∈ `PASSED_KINDS`)· 没有任何放过证据 ⇒ None."""
    vias = {str(p.get("via")) for p in ((ev.get("desk_window") or {}).get("passed") or [])}
    for via, kind in (
        ("code", "desk_code"),
        ("line", "desk_line"),
        ("line_other_codes", "desk_line_other"),
    ):
        if via in vias:
            return kind
    if ev.get("court_rejected"):
        return "decision"
    if ev.get("exited_in_window"):
        return "exited"
    return None


def slim_desk_fields(r: Mapping[str, Any]) -> dict[str, Any]:
    """判读副本每行带的执行官那一栏读数(纯函数)· **只在对应的格上填**,读方不用再按格筛.

    周会与周面板读的是 `intraday_analysis.data_layer.rows`(`query_intraday`),不是 `opportunity_audit_daily.detail` ——
    谁放过的 / 哪条底线 / 被叫醒了没答 这三样不放进副本,读方就拿不到(DEC-340 独立评审必改 1)。
    `passed_by` / `woken_unanswered` 在 detail 里每行都有(证据照收),命中行上也可能非空(还持有、又曾离场的票)⇒
    副本里只让 `passed` 行带来源、`blocked` 行带底线键、`unseen` 行带被叫醒没答的条数。
    """
    ev = r.get("ev") or {}
    cat = canon_category(r.get("miss_category")) if r.get("status") == "miss" else None
    win = ev.get("desk_window") or {}
    floor = sorted(
        {str(k) for b in (win.get("blocked") or []) for k in (b.get("floor_keys") or [])}
    )
    return {
        "passed_by": list(ev.get("passed_by") or []) if cat == "passed" else [],
        "passed_kind": passed_kind(ev) if cat == "passed" else None,
        "blocked_floor_keys": floor if cat == "blocked" else [],
        "woken_n": len(ev.get("woken_unanswered") or []) if cat == "unseen" else 0,
    }


def _in_view_evidence(ev: Mapping[str, Any]) -> bool:
    """视野判据六条(纯函数 · 判据一个字没动 · 与 `_VIEW_POOL_SQL` 视野池逐条对应)."""
    return bool(
        ev.get("shortlist_gate_fail")
        or ev.get("mainline_member_of")
        or (ev.get("redflag_hard_n") or 0) > 0
        or ev.get("in_candidate_pool")  # PLAN 7.4:候选池 = 机器盯盘宇宙(#206)
        or ev.get("in_market_mainline")  # DEC-233:市场主线页印过它 = 看见了
        or ev.get("view_first_day")  # #959:窗内进过 F0 候选面(证据包的排序面)= 在视野里
    )


# rule:score.opportunity_ledger
def classify(ev: dict[str, Any]) -> tuple[str, str | None]:
    """归因纯函数(可单测)· 返 (status, miss_category)

    判定顺序 = 模块头钦定:hit → blocked → passed → unseen → radar_flip_no_bet → not_in_view
    (在视野里的三格与机会账执行官那一栏同一优先级:被拦 > 放过 > 没人答 · DEC-340 起只落新名)。
    🪦 W8(DEC-338):hit 不再认「当日 fired 腿」、`execution_missed` 一类删(依据是买入腿 / 买单预案 / 庭判买 · 都随夜里买单退场);
    腿 / 预案 / 庭判买(🪦 判据已删)三样证据照收进 detail(第二人群的「零腿」读数还要它们 · `zero_leg`)。
    """
    if ev.get("executed_today") or ev.get("holding"):
        return "hit", None
    if ev.get("desk_blocked"):
        return "miss", "blocked"
    # 🔴 全盘复盘 12-03 C-2(M098 · M121):审计那一天两场都无人值守 ⇒ 在视野里的票记「无人值守」——
    #    不拿窗里前几天的放过把缺席日填满,也不记「在视野里没人答」(那是叫醒的事)
    if ev.get("day_unattended") and (passed_by(ev) or _in_view_evidence(ev)):
        return "miss", "unattended"
    if passed_by(ev):
        return "miss", "passed"
    if _in_view_evidence(ev):
        # 在视野内(主线页 / F0 候选面 / 主线成员 / 红旗 / 候选池在册 / 历史行 shortlist gate)而执行官那一栏空着
        return "miss", "unseen"
    if ev.get("sector_flip"):
        return "miss", "radar_flip_no_bet"
    return "miss", "not_in_view"


def merge_desk_evidence(
    ev: dict[str, Any],
    code: str,
    lines_by_code: Mapping[str, Mapping[_dt.date, Iterable[str]]],
    win: Mapping[str, Any],
) -> dict[str, Any]:
    """把一只票的三本账证据并进 ev(就地)· 补 `passed_by` 与 `basis`(新行一律 `desk`)· 返 ev."""
    ev.update(desk_window_evidence(code, lines_by_code.get(code) or {}, win))
    ev["passed_by"] = passed_by(ev)
    ev["basis"] = DESK_BASIS
    return ev


#: 🔴 PLAN 7.4(2026-09-03)· **「窗内曾在视野」是派生读数,不是把 `status` 列的含义改掉**。
#:
#: PLAN 原文写「hit 定义改『窗内曾在视野』」。**没有那么做**,理由是那会同时踩两个坑:
#: ① 「在视野里没人答」(`unseen`)与「看过并放过」(`passed`)整体变成 hit,**这两类会被抽空** ——
#:    而它们恰恰是最值钱的两类(看见了没下注 = 叫醒 / 判断问题,而不是覆盖问题;抽空它们等于把判断质量信号删掉);
#: ② DB 层 `ck_opp_audit_shape` 规定 hit 行 `miss_category IS NULL` ⇒ 归因存不下,
#:    要改就得放宽约束 + 加列,一次 expand/contract 迁移。
#: ③ 更贵的是语义面:同一列 `status='hit'` 在周会 / digest 等读方
#:    那里含义整体翻转,而各边都不会报错(HANDOFF_SEMANTICS 记的最贵一类缺陷)。
#:
#: 改成:`status` 一个字不动(hit = 真下注/成交/持仓),另出一个**派生**的覆盖读数。
#: 判据现成 —— 归因里只有这两类的语义是「压根没看见」(含旧名 · 09-25 前的行不改写):
_NOT_IN_VIEW_CATEGORIES = ("not_in_view", "radar_flip_no_bet", "radar_blind")

#: 旧名 → 现名(旧行不改写,读方折算;DEC-239 D7 那一批 + DEC-340 那一批 · 写方只落现名)
#: 🔴 `gate_blocked` → `unseen`,**不是** `blocked`:那个旧名当年就起错了,没有闸拦过它们(见模块头 DEC-340 段)。
_LEGACY_CATEGORY: dict[str, str] = {
    "court_rejected": "passed",
    "unruled_on_table": "unseen",
    "gate_blocked": "unseen",
    "radar_blind": "not_in_view",
}


def canon_category(cat: str | None) -> str | None:
    """归因名折算到现名(纯函数)· `court_rejected` → `passed` · `unruled_on_table` / `gate_blocked` → `unseen` ·
    `radar_blind` → `not_in_view` · `execution_missed` 不折(旧类照印旧名)."""
    if cat is None:
        return None
    return _LEGACY_CATEGORY.get(str(cat), str(cat))


def names_folding_to(cat: str) -> tuple[str, ...]:
    """折算到 `cat` 的全部名字(现名 + 旧名 · 纯函数)—— SQL 按归因筛行时用它,不手写 IN 列表(新旧两套各写一份必漂)."""
    return (cat, *sorted(k for k, v in _LEGACY_CATEGORY.items() if v == cat))


def _row_basis(r: Mapping[str, Any]) -> str | None:
    if r.get("basis"):
        return str(r["basis"])
    d = r.get("ev") if isinstance(r.get("ev"), Mapping) else r.get("detail")
    return str(d["basis"]) if isinstance(d, Mapping) and d.get("basis") else None


def basis_split(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """行按口径分(纯函数 · A10):新口径 = `basis == 'desk'`(执行官三本账)· 其余 = 旧口径(庭的裁决行 · DEC-340 前落的)."""
    n = new = 0
    for r in rows:
        n += 1
        new += _row_basis(r) == DESK_BASIS
    return {"court": n - new, "desk": new}


def category_groups(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """漏票按**折算后**的归因分组(纯函数 · A10 先折算再数)· 返 [{category, n, codes}](只数降序 · 码保持来行顺序)."""
    g: dict[str, list[str]] = {}
    for r in rows:
        c = str(canon_category(r.get("miss_category")) or "unknown")
        g.setdefault(c, []).append(str(r.get("code") or ""))
    return [
        {"category": c, "n": len(cs), "codes": cs}
        for c, cs in sorted(g.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]


def basis_split_line(split: Mapping[str, int]) -> str | None:
    """窗里两种口径都有 ⇒ 一句分段说明;只有一种 ⇒ None(不印)."""
    old, new = int(split.get("court") or 0), int(split.get("desk") or 0)
    if not (old and new):
        return None
    return (
        f"本窗旧口径 {old} 行 · 新口径 {new} 行(旧 = 庭的裁决行 · 新 = 执行官三本账 · 两段不连续)"
    )


def in_view(status: str, miss_category: str | None) -> bool:
    """窗内曾在视野?(纯函数可单测)· hit 与看见了之后的三格(被拦 / 放过 / 没人答 · 含旧名)都算在视野内.

    `radar_flip_no_bet` 算**不在**视野:那一类的语义是「所属行业翻转了,而**该股**
    不在任何视野」—— 被看见的是行业,不是这只票。
    """
    if status == "hit":
        return True
    return str(miss_category or "") not in _NOT_IN_VIEW_CATEGORIES


#: 归因名 → 卡面中文(写方单一真相 · 周面板 / 日报 / 推卡都引这里)
_MISS_CN = {
    "blocked": "被底线拦",
    "passed": "看过并放过",
    "unseen": "在视野里没人答",
    "unattended": "无人值守(那天两场执行官都不在 · C-2)",
    "not_in_view": "不在视野",
    "execution_missed": "执行没成(旧类 · W8 起不再判)",
    "radar_flip_no_bet": "雷达翻转但没立项",
    # 旧名(不改写 · 卡面标旧名让读的人知道口径分段 · 汇总前一律先 `canon_category` 折算)
    "court_rejected": "研判否了(旧名 · 庭裁候选票时期 · 折算 = 看过并放过)",
    "unruled_on_table": "上桌未裁(旧名 · 庭裁候选票时期 · 折算 = 在视野里没人答)",
    "gate_blocked": "上桌未裁(旧名 gate_blocked · 庭裁候选票时期 · 那名字错了:没有闸拦过它们 · 折算 = 在视野里没人答)",
    "radar_blind": "不在视野(旧名 radar_blind)",
}


# rule:lookback.append_only
def run_opportunity_audit(
    target_date: _dt.date | None = None, *, push_card: bool = True
) -> dict[str, Any]:
    """主流程:top movers → 逐只三问 + 执行官三本账 → 归因 → 落表 + intraday_analysis + 推卡(幂等)

    target_date 回放:证据窗全部相对 target_date(变红演示 = 2026-08-25 必报同飞 miss);
    回放时 push_card 默认仍推 —— 演示时传 False。三本账截点见 `desk_as_of`(回放旧日子 ⇒ 截到那天日终)。
    """
    day = target_date or today_cn()
    run_at = now_cn()
    movers: list[dict[str, Any]] = []
    rows_out: list[dict[str, Any]] = []
    # 🔴 DEC-341 派工单 E2 · E2-5(台账 #1317):先核执行官的四本账读不读得到(指令账 · 放过账 · 出手答复 · 条件)·
    #    读不到的那一本进回执 `detail.books_health`(18:20 日报本段第一行标红点名 · 不印成 0)· 只是读数,不拦对账主体
    try:
        from src.db.job_receipts import note_receipt
        from src.fetch.scorecards_job import books_health

        with db_session() as _hc:
            note_receipt(books_health=books_health(_hc, day))
    except Exception as e:  # noqa: BLE001 · 核不成 ⇒ 日报那一行照现查(如实)
        logger.warning(f"opportunity_audit · 四本账可读性核不成 · {type(e).__name__}: {e!s:.120}")
    with db_session() as conn:
        movers = fetch_top_movers(conn, day)
        if not movers:
            with conn.execute(
                "SELECT count(*) AS n, count(adj_factor) AS nn "
                "FROM daily_quotes WHERE trade_date=%s",
                (day,),
            ) as _cur:
                _row = _cur.fetchone()
            quotes_n = int(_row["n"]) if _row else 0
            adj_n = int(_row["nn"]) if _row else 0
            # 🔴 **「有没有行」答不了「值在不在」**(2026-09-09 · DEC-221/222 同族第四例)
            #
            # 上面那道判据(2026-08-28 建)问的是「EOD 灌完没有」,而 PLAN 7.4(09-03)
            # 把本 job 的取数从原始价改成了 `daily_quotes_qfq` —— **它从那天起多了一个上游**:
            # `daily_quotes.adj_factor`。2026-09-09 实测 15:55 跑时 close 5,554 行齐、adj_factor 当日 0 行
            # (当时因子由另一班晚于收盘行写入)⇒ 复权四列全 NULL,而行数判据全绿 ⇒ 一整榜假数照常推卡。
            # 现写方 = 15:30 `fetch_daily_quotes_eod`(`ifind_eod` · 行情池 `ths_hq` CPS=3 后复权收盘 ÷ 原价收盘 ·
            # 与收盘行同批写 · DEC-230 D1);本判据是它的守卫:那一班的后复权批次没取到(整批失败 / 当日未就绪)时
            # 收盘行照样在,这里**如实报没查成**,不产任何行,而不是产一榜 `+None%`。
            if quotes_n >= GAP_MIN_ROWS.get("daily_quotes", 1000) and adj_n == 0:
                logger.critical(
                    f"opportunity_audit · {day} daily_quotes {quotes_n} 行齐而 "
                    f"**adj_factor 当日 0 行** ⇒ 复权视图整列 NULL ⇒ 窗口涨幅算不出 · "
                    "本 job 不产行(不是「今天没有机会」,是没查成)· "
                    "查 15:30 fetch_daily_quotes_eod(ifind_eod 后复权收盘批)那一班 · "
                    f"只补因子:`uv run python -m src.fetch.ifind_eod --backfill-af --start {day} --end {day}`"
                    "(行情池)后重跑本 job"
                )
                return {
                    "date": day.isoformat(),
                    "movers": 0,
                    "quotes_rows": quotes_n,
                    "adj_factor_rows": 0,
                    "dep_missing_failed": True,
                    "error": (
                        f"daily_quotes {day} adj_factor 当日 0 行(close {quotes_n} 行齐)⇒ "
                        "`daily_quotes_qfq` 复权四列 NULL ⇒ 窗口涨幅结构上算不出 · "
                        "本 job 未产任何行 —— **没查成,不是今天没有** · "
                        "因子写方 = 15:30 fetch_daily_quotes_eod(ifind_eod 后复权收盘批)"
                    ),
                }
            if quotes_n < GAP_MIN_ROWS.get("daily_quotes", 1000):
                logger.warning(
                    f"opportunity_audit · {day} 上游 daily_quotes 仅 {quotes_n} 行 ⇒ 依赖未就绪"
                )
                return {
                    "date": day.isoformat(),
                    "movers": 0,
                    "quotes_rows": quotes_n,
                    "dep_missing_failed": True,
                    "error": (
                        f"daily_quotes {day} 仅 {quotes_n} 行(< 就绪阈值)⇒ EOD 未灌完就跑了"
                        "机会捕获对账,当日 top movers 结构性为空 · 本 job 未产任何行"
                    ),
                }
            # 上游已就绪却零 movers:全市场无一只成交额 ≥3 亿的上涨股 —— 交易日几乎不可能。
            # 与其静默返回,不如报出来让人核口径(过滤条件是不是把全表滤光了)。
            logger.warning(
                f"opportunity_audit · {day} daily_quotes {quotes_n} 行已就绪但 top movers 为空"
                " —— 疑口径/过滤条件异常(铁律 43.3:恒 0 先当死)"
            )
            return {
                "date": day.isoformat(),
                "movers": 0,
                "quotes_rows": quotes_n,
                "empty_movers_failed": True,
                "error": f"daily_quotes 已就绪({quotes_n} 行)而 top movers=0 · 疑过滤口径异常",
            }

        # 🔴 评审必改 1(12-03):整天重写之前先把现行行留旧版进版本库(内容没变不追加 · 同一事务 · 重跑不再丢旧标签与 detail)
        from src.db.ledger_versions import archive_before_rewrite

        archive_before_rewrite(
            conn,
            "opportunity_audit_daily",
            day,
            ("population", "code"),
            source="opportunity_audit:before_rebuild",
        )
        conn.execute("DELETE FROM opportunity_audit_daily WHERE trade_date = %s", (day,))
        _pop_cache: dict[_dt.date, dict[str, Any]] = {}
        _idx_cache: dict[_dt.date, dict[str, Any]] = {}
        # DEC-272 · 本日入选名单(同日对照组从页上**剔除**这些票 —— 对照组 = 同一天页上没入选的)
        _selected = {str(m["code"]) for m in movers}
        # DEC-340 · 执行官三本账:证据窗逐日读一次(两个人群共用)· 每只票那一天所属的线按人群批量读
        _lo = _view_lo(conn, day)
        _desk_win = load_desk_window(conn, _lo, day, run_at)
        _lines_as_of = desk_as_of(day, day, run_at)
        _lines, _lines_err = load_lines_by_day(conn, _selected, _lo, day, _lines_as_of)
        _win = {**_desk_win, "lines_error": _lines_err} if _lines_err else _desk_win
        for m in movers:
            code = str(m["code"])
            ev = merge_desk_evidence(_gather_evidence(conn, day, code), code, _lines, _win)
            status, miss_cat = classify(ev)
            # 🔴 DEC-239 D7 · 首见日 + 首见+1 起 t5 + 同日主线页人群 t5 + 同窗指数(每行 · 算不出 None 不填 0)
            sd = seen_day_of(ev)
            ev["seen_day"] = sd.isoformat() if sd else None
            ev["seen1_t5"] = None
            ev["seen1_t5_td"] = None
            ev["seen1_t5_matured"] = False
            ev.update({"pop_t5_median": None, "pop_t5_n": 0, "index_t5": None, "index_t5_td": None})
            ev.update(
                {"ctrl_t5_n": 0, "ctrl_t5_mean": None, "ctrl_t5_median": None, "vs_ctrl_pp": None}
            )
            if sd is not None:
                try:
                    # 🔴 存档点(DEC-340 同批治):原写 `conn.rollback()` ⇒ 一只票算不出就把当日 DELETE 与之前已落的行一起回滚
                    #   (首跑丢行 · 重跑撞主键)· 存档点只退回这一只票的读数查询
                    with conn.transaction():
                        own = fwd_tn_from_seen(conn, [code], sd, day).get(code)
                        if own:
                            ev["seen1_t5"] = own["ret_pct"]
                            ev["seen1_t5_td"] = own["td"]
                            ev["seen1_t5_matured"] = bool(own["matured"])
                        if sd not in _pop_cache:
                            _pop_cache[sd] = population_t5(conn, sd, day)
                            _idx_cache[sd] = index_t5(conn, sd, day)
                    ev.update(
                        {k: v for k, v in _pop_cache[sd].items() if k not in ("why", "pop_rets")}
                    )
                    ev.update(_idx_cache[sd])
                    ev.update(
                        same_day_control(
                            ev["seen1_t5"],
                            bool(ev["seen1_t5_matured"]),
                            _pop_cache[sd].get("pop_rets") or {},
                            _selected,
                        )
                    )
                except Exception as e:  # noqa: BLE001 · 读数面算不出不阻塞归因主体(行照落 · 该格 None)
                    logger.warning(
                        f"opportunity_audit · {code} 首见后 t5 / 人群基线算不出 · {type(e).__name__}: {e}"
                    )
            rows_out.append({**m, "status": status, "miss_category": miss_cat, "ev": ev})
            conn.execute(
                """
                INSERT INTO opportunity_audit_daily
                    (trade_date, code, name, pct_chg, amount_yi, rank_liq,
                     status, miss_category, detail, population, line_pass_keys)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'top_movers',%s)
                """,
                (
                    day,
                    str(m["code"]),
                    m.get("name"),
                    m.get("pct_chg"),
                    m.get("amount_yi"),
                    m.get("rank_liq"),
                    status,
                    miss_cat,
                    Jsonb(ev),
                    list(ev.get("line_pass_keys") or []),
                ),
            )

        # ── DEC-264 G2 ①(2026-10-03)· 第二人群:研究票 ∪ 候选面票 · 承诺窗 ≥ +10% · 零腿才算「我们看过却没上腿」──
        #    与 top movers 分表行(`population='research_face'`),不进 top movers 的五归因统计(两套人群两套分母 · 铁律 44.1)。
        face_rows: list[dict[str, Any]] = []
        face_universe: dict[str, int] = {}
        face_failed: str | None = None
        try:
            # 存档点:第二人群失败只退回第二人群(不存档点时事务 aborted ⇒ 主人群已落的行在退出时一起回滚)
            with conn.transaction():
                with conn.execute(
                    "DELETE FROM opportunity_audit_daily WHERE trade_date = %s AND population = 'research_face'",
                    (day,),
                ):
                    pass
                face_universe = research_face_universe(conn, day)
                _face_movers = fetch_research_face_movers(conn, day)
                _face_lines, _face_lines_err = load_lines_by_day(
                    conn, [str(m["code"]) for m in _face_movers], _lo, day, _lines_as_of
                )
                _face_win = (
                    {**_desk_win, "lines_error": _face_lines_err} if _face_lines_err else _desk_win
                )
                for m in _face_movers:
                    code = str(m["code"])
                    ev = merge_desk_evidence(
                        _gather_evidence(conn, day, code), code, _face_lines, _face_win
                    )
                    status, miss_cat = classify(ev)
                    ev["face_src"] = m.get("face_src")
                    ev["zero_leg"] = zero_leg(ev)
                    face_rows.append({**m, "status": status, "miss_category": miss_cat, "ev": ev})
                    conn.execute(
                        """
                        INSERT INTO opportunity_audit_daily
                            (trade_date, code, name, pct_chg, amount_yi, rank_liq,
                             status, miss_category, detail, population, line_pass_keys)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'research_face',%s)
                        ON CONFLICT (trade_date, code, population) DO UPDATE SET
                            status = EXCLUDED.status, miss_category = EXCLUDED.miss_category, detail = EXCLUDED.detail,
                            line_pass_keys = EXCLUDED.line_pass_keys
                        """,
                        (
                            day,
                            code,
                            m.get("name"),
                            m.get("pct_chg"),
                            m.get("amount_yi"),
                            m.get("rank_liq"),
                            status,
                            miss_cat,
                            Jsonb(ev),
                            list(ev.get("line_pass_keys") or []),
                        ),
                    )
        except Exception as e:  # noqa: BLE001 · 第二人群失败不拖垮主人群(如实留痕)
            face_rows = []
            # 行已随存档点退回 ⇒ 分母也不落真值(否则读方会念成「0 只 / 一百多只」· 那是没算成,不是没有)
            face_universe = {}
            face_failed = f"{type(e).__name__}: {e!s:.120}"
            logger.error(
                f"opportunity_audit · 第二人群(研究面)失败 · {type(e).__name__}: {e!s:.160}"
            )
        face_zero_leg = [r for r in face_rows if r["ev"].get("zero_leg")]
        logger.info(
            f"opportunity_audit · 研究面第二人群 {len(face_rows)} 只 ≥+{RESEARCH_FACE_MIN_PCT:.0f}% · 零腿 {len(face_zero_leg)}:"
            f"{[r['code'] for r in face_zero_leg][:12]}"
        )

        # 恒 0 计数器(铁律 43.3)· 🔴 PLAN 7.4 改**双向**。
        #
        # 另一头不是 `hit`,是 **`in_view`** —— 这一点是真跑之后改的,值得记下来:
        #   `hit` 要求「当日成交 / 当日 fired 腿 / 已在持仓」。合格池 1,330 只里取 top20,
        #   而持仓只有个位数 ⇒ **`hit=0` 结构上就是常态**,拿它当死亡判据 = 造一条
        #   每天都红的告警(DEC-196 的常态红死法:天天红等于没有红)。
        #   真正指示「证据收集那一路死了」的是 **`in_view` 恒 0**:表没建 / join 键漂 /
        #   回放日期错会让每一只都掉进 `radar_blind`,而那是结构上**不该**发生的
        #   —— 视野池现有 800+ 只,top20 里一只都不在视野是个真信号。
        with conn.execute(
            "SELECT trade_date, count(*) FILTER (WHERE status='miss') AS miss_n, "
            "       count(*) FILTER (WHERE status='hit' "
            "         OR miss_category NOT IN ('radar_blind','radar_flip_no_bet','not_in_view')) AS in_view_n "
            "FROM opportunity_audit_daily "
            "WHERE trade_date <= %s GROUP BY trade_date ORDER BY trade_date DESC LIMIT %s",
            (day, ZERO_MISS_SUSPECT_DAYS),
        ) as cur:
            recent_days = [dict(r) for r in cur.fetchall()]
        baseline = _random_baseline_miss_rate(conn, day)
    miss_rows = [r for r in rows_out if r["status"] == "miss"]
    _enough = len(recent_days) >= ZERO_MISS_SUSPECT_DAYS
    zero_miss_suspect = _enough and all(int(r["miss_n"]) == 0 for r in recent_days)
    zero_view_suspect = _enough and all(int(r["in_view_n"]) == 0 for r in recent_days)
    zero_streak_suspect = zero_miss_suspect or zero_view_suspect
    if zero_miss_suspect:
        logger.warning(
            f"opportunity_audit · 连续 {len(recent_days)} 交易日 miss=0 —— "
            "先怀疑检测器死了,再庆祝(铁律 43.3 恒 0 报疑 · RM3 病历:HIGH 档恒 0 被读成正面确认)"
        )
    if zero_view_suspect:
        logger.warning(
            f"opportunity_audit · 连续 {len(recent_days)} 交易日 **in_view=0** —— "
            "证据收集那一路很可能死了(表未建 / join 键漂 / 回放日期错会让每只都掉进 not_in_view)。"
            "满屏「不在视野」和检测器坏掉长得一模一样 —— 视野池有 800+ 只,"
            "top20 里一只都不在视野是个真信号(铁律 43.3 恒 0 报疑**双向**)"
        )

    _mainline_stats = mainline_stats(rows_out)
    _pop_baseline = population_baseline(rows_out)
    _blind_n = sum(1 for r in miss_rows if str(r.get("miss_category")) in _NOT_IN_VIEW_CATEGORIES)
    _blind_cmp = blind_vs_baseline(
        _blind_n, len(rows_out), (baseline or {}).get("baseline_blind_rate")
    )
    _extras = {
        "window_td": WINDOW_TD,
        # DEC-340 · 本行口径(新 = 执行官三本账;旧落库行没有这个键 = 庭的裁决行口径 · 读方按它分段)
        "basis": DESK_BASIS,
        "random_baseline": baseline,
        "population_baseline": _pop_baseline,  # DEC-239 D7 · 主尺
        "mainline": _mainline_stats,
        "in_view_n": sum(1 for r in rows_out if in_view(str(r["status"]), r.get("miss_category"))),
        "research_face_n": len(face_rows),  # DEC-264 G2 ①
        "research_face_zero_leg": [r["code"] for r in face_zero_leg],
        # 🔴 `#829` ②(2026-10-07):周会 spec 要求研究票与候选面独有**分开念**(两套分母),此前只落合并数
        "research_face_split": research_face_split(face_rows, face_universe),
        # 🔴 台账 #1134 ②(2026-11-11):第二人群分母的 17:35 快照(研究票 / 候选面独有 / 并集)。
        #   原日报 18:20 现算 ⇒ 当晚 20:08 才落的当日 F0 与之后方向表的变化都会进分母,
        #   同一数据日 11-06 两份日报印成 1,419(当晚)与 1,464(周日退回该日重算)。
        "research_face_universe": face_universe,
        # 第二人群那一段当天没算成 ⇒ 这里是原因(读方见它非空就说「没算成」,不念 0)
        "research_face_failed": face_failed,
        "blind_n": _blind_n,
        # `#769`(2026-09-28)· 周会 §5.6 ③ 那三键此前只进了 job 返回值,没进落库的 `_extras` ⇒ 周会经 MCP
        #   读 `intraday_analysis` 永远看不见。⚠️ 09-23 起视野池 ⊇ 合格池(DEC-233 主线页并进视野 · DEC-239 D7)
        #   ⇒ 随机基线常态 None ⇒ `expected_blind_n` / `baseline_inside_ci` 通常也是 None,**有信息的只剩
        #   `blind_ci95`**(实测 not_in_view 率的 Wilson 95% 区间 · n=20 一格 5%);None 照落,不填 0。
        **_blind_cmp,
        "zero_miss_suspect": zero_miss_suspect,
        "zero_view_suspect": zero_view_suspect,
    }
    summary = _render_summary(
        day, rows_out, miss_rows, zero_streak_suspect, baseline=baseline, extras=_extras
    )
    _persist_intraday_analysis(day, rows_out, summary, zero_streak_suspect, extras=_extras)
    card_sent = False
    if push_card and (miss_rows or zero_streak_suspect):
        card_sent = _push_miss_card(day, miss_rows, zero_streak_suspect)

    by_cat: dict[str, int] = {}
    for r in miss_rows:
        _c = str(canon_category(r["miss_category"]))
        by_cat[_c] = by_cat.get(_c, 0) + 1
    _in_view_n = sum(1 for r in rows_out if in_view(str(r["status"]), r.get("miss_category")))
    result = {
        "date": day.isoformat(),
        "window_td": WINDOW_TD,
        "movers": len(rows_out),
        "hit": len(rows_out) - len(miss_rows),
        "miss": len(miss_rows),
        "by_category": by_cat,
        # 🔴 PLAN 7.4 · 覆盖面与下注面**两个数并排给**,别用一个数回答两个问题:
        #   `in_view_rate` 答「看见了没」(注意力覆盖)· `hit` 答「下注了没」(判断+执行)
        "in_view_n": _in_view_n,
        "in_view_rate": (round(_in_view_n / len(rows_out), 4) if rows_out else None),
        "blind_n": _blind_n,
        "blind_rate": (round(_blind_n / len(rows_out), 4) if rows_out else None),
        "random_baseline": baseline,
        # 2026-09-23 周会 §5.6 ③(用户拍板)· 基线与实测的分母**并排写明**,并给实测一个区间:
        #   基线 = 合格池上「随机注意力漏看率」;实测 = top movers(n 只)里 not_in_view 占比 ——
        #   两者在期望上可比(top mover 若是合格池的随机样本),但 n=20 一格 5%,倍数不能裸念。
        #   `expected_blind_n` = 基线 × n(随机会漏几只)· `blind_ci95` = 实测 Wilson 95% 区间;区间含基线 ⇒ 只报方向。
        #   与落库 `_extras` 同一份(`#769`:两处各算一次 = 返回值与账本可能说两句话)。
        **_blind_cmp,
        "population_baseline": _pop_baseline,
        "mainline": _mainline_stats,
        "zero_streak_suspect": zero_streak_suspect,
        "zero_miss_suspect": zero_miss_suspect,
        "zero_view_suspect": zero_view_suspect,
        "card_sent": card_sent,
        "miss_codes": [f"{r['code']} {r.get('name') or ''} {r['pct_chg']}%" for r in miss_rows][
            :20
        ],
    }
    logger.info(f"opportunity_audit · {json.dumps(result, ensure_ascii=False, default=str)[:500]}")
    return result


def mainline_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """DEC-233 · top movers 里窗内曾在市场主线簇的只数 + 先手日差中位(纯函数 · 可单测).

    先手日差 = 首次进 shortlist 的日子 − 首次上市场主线页的日子(自然日);正 = 我们比市场晚,负 = 比市场早;
    两端任一缺 ⇒ 不计入。`n_lag` 是分母,分母为 0 时中位 None(不填 0 —— 0 是「同一天」这个结论)。
    """
    seen = 0
    lags: list[int] = []
    for r in rows:
        ev = r.get("ev") or {}
        if ev.get("in_market_mainline"):
            seen += 1
        a, b = ev.get("view_first_day"), ev.get("mainline_first_day")
        if a and b:
            try:
                lags.append((_dt.date.fromisoformat(str(a)) - _dt.date.fromisoformat(str(b))).days)
            except ValueError:
                continue
    lags.sort()
    med = None
    if lags:
        mid = len(lags) // 2
        med = lags[mid] if len(lags) % 2 else (lags[mid - 1] + lags[mid]) / 2
    return {
        "mainline_seen_n": seen,
        "mainline_seen_rate": (round(seen / len(rows), 4) if rows else None),
        "lead_lag_days_median": med,
        "n_lag": len(lags),
    }


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """二项比例 Wilson 95% 区间(纯函数)· n=0 ⇒ None."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def blind_vs_baseline(blind_n: int, n: int, baseline_rate: float | None) -> dict[str, Any]:
    """实测「压根没看见」vs 随机基线 —— 分母并排 · 期望漏看只数 · 区间是否含基线(纯函数 · 周会 §5.6 ③)."""
    ci = wilson_interval(blind_n, n)
    out: dict[str, Any] = {
        "blind_denominator": f"top_movers(n={n})",
        "baseline_population": "qualified_pool",
        "blind_ci95": ci,
        "expected_blind_n": (
            round(baseline_rate * n, 1) if (baseline_rate is not None and n) else None
        ),
        "baseline_inside_ci": None,
    }
    if ci is not None and baseline_rate is not None:
        out["baseline_inside_ci"] = bool(ci[0] <= baseline_rate <= ci[1])
    return out


def _render_summary(
    day: _dt.date,
    rows: list[dict[str, Any]],
    miss_rows: list[dict[str, Any]],
    zero_suspect: bool,
    *,
    baseline: dict[str, Any] | None = None,
    extras: dict[str, Any] | None = None,
) -> str:
    """15:50 eod_log 判读用 markdown(LLM echo 形态 · 不需要 LLM 重算)"""
    ex = extras or {}
    bl = (baseline or {}).get("baseline_blind_rate")
    _blind_n = int(ex.get("blind_n") or 0)
    _blind_rate = (_blind_n / len(rows)) if rows else None
    if bl is None:
        _why = (baseline or {}).get("unavailable_reason") or "池为空"
        _bl_line = f"· 随机基线:**不可用**({_why})· 不填 0 —— 0 是「随机也不会漏」这个结论"
    else:
        _verdict = (
            "实测优于随机 ✅"
            if (_blind_rate is not None and _blind_rate < bl)
            else "**实测不优于随机 —— 注意力覆盖没有比掷骰子好** 🔴"
        )
        _cmp = blind_vs_baseline(_blind_n, len(rows), bl)
        _ci = _cmp.get("blind_ci95")
        _ci_txt = f"{_ci[0]:.0%}~{_ci[1]:.0%}" if _ci else "—"
        if _cmp.get("baseline_inside_ci"):
            _verdict = (
                f"区间含基线 ⇒ **只报方向不念倍数**(n={len(rows)} · 一格 {1 / len(rows):.0%})"
            )
        _bl_line = (
            f"· **随机基线**:注意力若随机撒,压根没看见率 ≈ **{bl:.0%}**"
            f"(视野池 {(baseline or {}).get('view_pool_n')} / "
            f"合格池 {(baseline or {}).get('qualified_pool_n')})· 折到本榜 n={len(rows)} ⇒ 随机预期漏看 ≈ "
            f"**{_cmp.get('expected_blind_n')}** 只 · 实测 {_blind_n} 只(95% 区间 {_ci_txt})· {_verdict}"
        )
    lines = [
        f"## 机会捕获对账 · {day.isoformat()}",
        f"承诺窗 top movers(近 **{WINDOW_TD} 交易日**涨幅 · 成交≥3亿 · 剔一字板 · top{TOP_N}):"
        f"{len(rows)} 只 · 命中 {len(rows) - len(miss_rows)} · **漏 {len(miss_rows)}**",
        # 🔴 覆盖面与下注面分两行念 —— 一个数回答不了两个问题(铁律 44.1)
        f"· **看见了** {ex.get('in_view_n', '—')}/{len(rows)} · "
        f"**压根没看见(not_in_view + radar_flip_no_bet)** {_blind_n}"
        + (f"({_blind_rate:.0%})" if _blind_rate is not None else ""),
        _desk_cells_line(miss_rows),
        _bl_line,
        _population_line(ex.get("population_baseline")),
        _mainline_line(ex.get("mainline"), len(rows)),
        "",
        "| 排名 | 代码 | 名称 | 涨幅% | 成交(亿) | 结果 | 归因 | 首见 | 首见后 t5 | 同日人群 t5 中位 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        cat = _MISS_CN.get(str(r.get("miss_category")), "") if r["status"] == "miss" else "✓"
        mark = "🔴 漏" if r["status"] == "miss" else "命中"
        ev = r.get("ev") or {}
        lines.append(
            f"| {r['rank_liq']} | {r['code']} | {r.get('name') or '?'} | {r['pct_chg']} "
            f"| {r['amount_yi']} | {mark} | {cat} | {_fmt_seen(ev)} | {_fmt_own_t5(ev)} | {_fmt_pop_t5(ev)} |"
        )
    if zero_suspect:
        lines.append("")
        if ex.get("zero_view_suspect"):
            lines.append(
                f"⚠️ **连续 {ZERO_MISS_SUSPECT_DAYS} 交易日 in_view=0 —— 证据收集那一路很可能死了**"
                "(表未建 / join 键漂 / 回放日期错会让每只都掉进 not_in_view;满屏「不在视野」"
                "和检测器坏掉长得一模一样)· 铁律 43.3 恒 0 报疑**双向**"
            )
        if ex.get("zero_miss_suspect") or not ex:
            lines.append(
                f"⚠️ **连续 {ZERO_MISS_SUSPECT_DAYS} 交易日 miss=0 —— 恒 0 先当检测器死了查**"
                "(铁律 43.3)"
            )
    return "\n".join(lines)


def _desk_cells_line(miss_rows: list[dict[str, Any]]) -> str:
    """在视野里的三格一行(DEC-340 · 先折算再数):被底线拦 · 看过并放过 · 没人答(其中被叫醒了没答几只)."""
    n = dict.fromkeys(DESK_CATEGORIES, 0)
    kinds = dict.fromkeys(PASSED_KINDS, 0)
    woken = 0
    # 续做二:线级放过按线计(不算到成员头上 · 不进上面三格)
    line_keys = {
        str(k) for r in miss_rows for k in ((r.get("ev") or {}).get("line_pass_keys") or [])
    }
    for r in miss_rows:
        c = canon_category(r.get("miss_category"))
        if c in n:
            n[c] += 1
            woken += bool(c == "unseen" and (r.get("ev") or {}).get("woken_unanswered"))
        if c == "passed":
            k = passed_kind(r.get("ev") or {})
            if k:
                kinds[k] += 1
    split = " · ".join(f"{_PASSED_KIND_CN[k]} {v}" for k, v in kinds.items() if v)
    passed_txt = f"{_MISS_CN['passed']} {n['passed']}" + (f"({split})" if split else "")
    return (
        f"· **在视野里(执行官那一栏)**:{_MISS_CN['blocked']} {n['blocked']} · {passed_txt} · "
        f"{_MISS_CN['unseen']} {n['unseen']}(其中被叫醒了没答 {woken})"
        + (f" · 无人值守 {n['unattended']}" if n.get("unattended") else "")
        + (f" · 线级放过 {len(line_keys)} 条线(按线计 · 不算本票)" if line_keys else "")
    )


def _fmt_pct(v: Any) -> str:
    try:
        return f"{float(v):+.1f}%" if v is not None else "—"
    except (TypeError, ValueError):
        return "—"


def _fmt_seen(ev: dict[str, Any]) -> str:
    sd = ev.get("seen_day")
    return str(sd)[5:] if sd else "—"


def _fmt_own_t5(ev: dict[str, Any]) -> str:
    """首见后 t5 · 未满 5 日印 `+x.x%(3d)`,没有入场日印 `—`(不填 0)."""
    v = ev.get("seen1_t5")
    if v is None:
        return "—"
    td = ev.get("seen1_t5_td")
    return _fmt_pct(v) if ev.get("seen1_t5_matured") else f"{_fmt_pct(v)}({td}d)"


def _fmt_pop_t5(ev: dict[str, Any]) -> str:
    v = ev.get("pop_t5_median")
    if v is None:
        return "—"
    return f"{_fmt_pct(v)}(n={ev.get('pop_t5_n')})"


def _population_line(pb: dict[str, Any] | None) -> str:
    """DEC-239 D7 · 主尺一行:在视野里没人答(`unseen`)行的首见后 t5 中位 vs 各自 seen_day 人群中位 vs 指数 ·
    分母并排 · 不填 0。"""
    if not pb:
        return "· **首见后 t5 vs 同日人群(DEC-239 D7)**:未算"
    n = int(pb.get("unseen_n") or 0)
    if n == 0:
        return (
            f"· **首见后 t5 vs 同日人群(DEC-239 D7)**:本榜无「{_MISS_CN['unseen']}」行 · 全榜首见后 t5 中位 "
            f"{_fmt_pct(pb.get('all_rows_seen1_t5_median'))}(n={pb.get('all_rows_matured_n')})"
        )
    tag = (
        f"(n<{SMALL_SAMPLE_N_EFF} 只报方向)"
        if int(pb.get("unseen_seen1_t5_matured_n") or 0) < SMALL_SAMPLE_N_EFF
        else ""
    )
    return (
        f"· **首见后 t5 vs 同日人群(DEC-239 D7)**:{_MISS_CN['unseen']} {n} 只 · 首见+1 起 t5 中位 "
        f"**{_fmt_pct(pb.get('unseen_seen1_t5_median'))}**(已满 5 日 n={pb.get('unseen_seen1_t5_matured_n')})· "
        f"各自 seen_day 主线页人群中位 **{_fmt_pct(pb.get('pop_t5_median'))}**(n={pb.get('pop_rows_n')})· "
        f"中证1000 同窗 {_fmt_pct(pb.get('index_t5_median'))}{tag}"
        + _control_text((pb.get("control") or {}).get("unseen"))
    )


def _control_text(c: dict[str, Any] | None) -> str:
    """DEC-272 · 同日对照一句(入选 − 同日页上未入选 · 按首见日分簇 CI · 上界)· 无读数 ⇒ 如实一句."""
    if not c or not c.get("n"):
        return " · 同日对照差:无已满 5 日的行"
    ci = c.get("ci_pp")
    ci_txt = f"[{ci[0]:+.2f}, {ci[1]:+.2f}]" if ci else "[CI 不可算]"
    read = (
        f"n<{SMALL_SAMPLE_N_EFF} 只报方向"
        if c.get("small")
        else ("CI 不含 0" if c.get("separable") else "CI 含 0 ⇒ 分不开")
    )
    return (
        f" · **同日对照差(DEC-272 · 入选 − 同日页上未入选)均值 {c.get('mean_pp'):+.2f}pp {ci_txt}"
        f" · 中位 {c.get('median_pp'):+.2f}pp**(n={c['n']} · 首见日 {c.get('seen_days')} 天 · {read} · "
        "选在结果上 ⇒ 是上界)"
    )


def _mainline_line(ml: dict[str, Any] | None, n_rows: int) -> str:
    """DEC-233 · 主线覆盖一行(与 in_view / hit 并排 —— 它答的是第三个问题:市场主线层看见了没、比市场晚几天)."""
    if not ml:
        return "· **市场主线覆盖(DEC-233)**:未算(`market_mainline_daily` 未建或本轮无行)"
    seen = ml.get("mainline_seen_n")
    med = ml.get("lead_lag_days_median")
    n_lag = int(ml.get("n_lag") or 0)
    lag_txt = (
        f"先手日差中位 **{med:+.0f} 天**(n={n_lag} · 正 = 我们比市场晚看见)"
        if med is not None
        else "先手日差算不出(两端任一缺 · 不填 0)"
    )
    return f"· **市场主线覆盖(DEC-233)**:窗内曾在市场主线簇 **{seen}/{n_rows}** · {lag_txt}"


def _persist_intraday_analysis(
    day: _dt.date,
    rows: list[dict[str, Any]],
    summary_md: str,
    zero_suspect: bool,
    extras: dict[str, Any] | None = None,
) -> None:
    """落 intraday_analysis(task_id='opportunity_audit')· eod_log/ops_digest 读 · 幂等"""
    try:
        slim = [
            {
                "code": r["code"],
                "name": r.get("name"),
                "pct": float(r["pct_chg"]) if r.get("pct_chg") is not None else None,
                "status": r["status"],
                "miss_category": r.get("miss_category"),
                # DEC-340 · 每行口径(读一段日子的读方按它分段 · 旧落库行没有 = 庭的裁决行口径)
                "basis": (r.get("ev") or {}).get("basis"),
                # DEC-340 · 执行官那一栏四个读数(只在对应的格上有值 · 见 `slim_desk_fields`)
                **slim_desk_fields(r),
                # DEC-239 D7 · 首见起算三格(算不出 None)
                "seen_day": (r.get("ev") or {}).get("seen_day"),
                "seen1_t5": (r.get("ev") or {}).get("seen1_t5"),
                "seen1_t5_matured": bool((r.get("ev") or {}).get("seen1_t5_matured")),
                "pop_t5_median": (r.get("ev") or {}).get("pop_t5_median"),
                "index_t5": (r.get("ev") or {}).get("index_t5"),
            }
            for r in rows
        ]
        with db_session() as conn:
            # 🔴 评审必改 1(12-03):判读副本重写之前留旧版(同一事务 · 内容没变不追加)
            from src.db.ledger_versions import archive_before_rewrite

            archive_before_rewrite(
                conn,
                "intraday_analysis",
                day,
                ("task_id",),
                source="opportunity_audit:before_rebuild",
                date_col="date",
                where={"task_id": "opportunity_audit"},
            )
            conn.execute(
                "DELETE FROM intraday_analysis WHERE date = %s AND task_id = 'opportunity_audit'",
                (day,),
            )
            conn.execute(
                """
                INSERT INTO intraday_analysis
                    (date, task_id, category, scope, themes, stock_codes,
                     data_layer, analysis_layer, meta_layer, confidence,
                     data_freshness, source_type)
                VALUES (%(d)s, 'opportunity_audit', 'summary', 'global', NULL, %(codes)s,
                        %(data)s, %(analysis)s, %(meta)s, 10, 'L1', 'local_fetch')
                """,
                {
                    "d": day,
                    "codes": Jsonb([r["code"] for r in rows]),
                    # 🔴 PLAN 7.4 · 随机基线与覆盖读数落**稳定键名**进 data 层(零迁移),
                    #    验收 SQL 直接读 data_layer->'random_baseline'->>'baseline_blind_rate'。
                    "data": Jsonb(
                        {"rows": slim, "zero_streak_suspect": zero_suspect, **(extras or {})}
                    ),
                    "analysis": Jsonb({"summary_md": summary_md}),
                    "meta": Jsonb(
                        {
                            "version": "dec340_desk_cells_v4",
                            "spec": (
                                "DEC-340 · 在视野里的漏票按执行官那一栏归因(blocked / passed / unseen · 三本账 · "
                                "旧名读方折算)+ DEC-239 D7 首见+1 起 t5 · 同日主线页人群 t5 中位 · 随机基线视野⊇合格印不可用"
                            ),
                            "supersedes": "dec239_d7_seen_t5_population_v3",
                            "window_td": WINDOW_TD,
                        }
                    ),
                },
            )
    except Exception as e:  # noqa: BLE001 · 判读副本失败不阻塞对账主体(表已落)
        logger.warning(f"opportunity_audit · intraday_analysis 副本失败 · {type(e).__name__}: {e}")


def _push_miss_card(day: _dt.date, miss_rows: list[dict[str, Any]], zero_suspect: bool) -> bool:
    """命中「漏」独立推卡(拍板 #18)· 失败不阻塞(表与判读行已落)"""
    try:
        from src.feishu.alerts import send_card_with_history
        from src.feishu.cards import CardPayload

        if miss_rows:
            # ⚠️ 涨幅走带符号格式化,不再手拼 `+` —— 原写法在极端日(前 20 名里出现负数)
            #   会印成「+-3.2%」;`pct_chg` 本身已由 `_TOP_MOVERS_SQL` 保证非 NULL
            #   (2026-09-09「+None%」那一榜的治法在取数侧,不在这里补 `or 0`:
            #    卡面兜底会把「没查成」重新变成一个看着正常的数)。
            info = [
                f"🔴 {r['code']} {r.get('name') or '?'} {float(r['pct_chg']):+.2f}%"
                f"({r['amount_yi']}亿) · {_MISS_CN.get(str(r['miss_category']), '?')}"
                # DEC-239 D7 · 首见日 · 首见+1 起 t5 · 同日主线页人群中位(算不出印 —,不填 0)
                f" · 首见 {_fmt_seen(r.get('ev') or {})} · t5 {_fmt_own_t5(r.get('ev') or {})}"
                f"(人群 {_fmt_pop_t5(r.get('ev') or {})})"
                for r in miss_rows[:15]
            ]
            _pb = population_baseline(miss_rows)
            if int(_pb.get("unseen_n") or 0):
                info.append(
                    f"📐 {_MISS_CN['unseen']} {_pb['unseen_n']} 只 · 首见后 t5 中位 {_fmt_pct(_pb.get('unseen_seen1_t5_median'))}"
                    f"(n={_pb.get('unseen_seen1_t5_matured_n')})vs 同日人群中位 {_fmt_pct(_pb.get('pop_t5_median'))}"
                    f" vs 中证1000 {_fmt_pct(_pb.get('index_t5_median'))} · n<{SMALL_SAMPLE_N_EFF} 只报方向"
                    + _control_text((_pb.get("control") or {}).get("unseen"))
                )
            title = f"📡 机会捕获对账 · {day.isoformat()} · 漏 {len(miss_rows)} 只"
        else:
            info = [
                f"连续 {ZERO_MISS_SUSPECT_DAYS} 交易日 miss=0 —— 恒 0 先当检测器死了查(铁律 43.3)"
            ]
            title = f"📡 机会捕获对账 · {day.isoformat()} · 恒 0 报疑"
        payload = CardPayload(
            template="B",
            urgency="normal",
            title=title[:200],
            info_lines=info,
            guidance=[
                "归因已落 opportunity_audit_daily(在视野里三格 = 执行官那一栏:被拦 / 放过 / 没人答)· 周会聚合",
                "这是同飞 +13.56% 零响铃的检测器(RM3)· 漏 ≠ 错,归因才是产出",
            ],
            project_action_block=(
                "⚡ 深究进 Claude Code「投研对话」(Code 标签页新会话说「开投研对话」) · 输入「机会捕获对账判读:"
                "对今日 miss 行逐条给出归因复核与是否立案」"
            ),
            priority="normal",
        )
        from src.feishu.tiers import delivered_ok

        # DEC-287 G-1:对账卡 = 第 ③ 档(只进文件 / 日报 · routed_file 与 sent 同侧)
        return delivered_ok(send_card_with_history(payload, f"opportunity_audit:{day.isoformat()}"))
    except Exception as e:  # noqa: BLE001
        logger.error(f"opportunity_audit · 推卡失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


_VETO_RE = re.compile(r"否决类:([^】]+)】")


def veto_recheck_rows(conn: Any, day: _dt.date, lookback_td: int = 10) -> list[dict[str, Any]]:
    """涨幅榜看过没买逐只:当时否决类 + 现行线状态规则下还拦不拦(设计稿 C3 · 0-LLM · 只印).

    「还拦」只按线状态判(线待分流 / 派发确认 = 快核仍拦新买 · DEC-312);底线类(档位 · 停手线)是当时的账户状态,不重算。
    """
    from src.fetch.direction_phase_leg_guard import load_split_states

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, pct_chg, miss_category, detail FROM opportunity_audit_daily "
            "WHERE trade_date = %s AND population = 'top_movers' AND status = 'miss' ORDER BY pct_chg DESC",
            (day,),
        )
        movers = [dict(r) for r in cur.fetchall()]
        if not movers:
            return []
        codes = [str(m["code"]) for m in movers]
        # 🔴 2026-11-11(台账 #1134 ② · 周会 11-08 D2:18 行里 6 行印的是理由首句不是否决类名):
        #   ① 原不滤机械预裁行(`source='mechanical'` · 只说「上桌了 · 排第几」,不是庭的裁决 —— DEC-243 D1 同一条)
        #      ⇒ 最后一条常是预裁行,「首句」印成「簇 … 读数 …」;② 原 `reasons::text` 是 text[] 的原样文本(`{"…`);
        #   ③ 被冲正 / 作废的行与成交回报行同样不是裁决。⇒ 只认在用的庭裁决行;理由取数组第一条。
        cur.execute(
            """
            SELECT stock_code AS code, action_type, reasons AS r, created_at
            FROM decisions
            WHERE stock_code = ANY(%(c)s) AND created_at >= %(lo)s
              AND voided_at IS NULL
              AND COALESCE(source, '') <> 'mechanical'
              AND decision_class IS DISTINCT FROM 'execution'
            ORDER BY created_at
            """,
            {"c": codes, "lo": day - _dt.timedelta(days=lookback_td * 2)},
        )
        dec: dict[str, list[dict[str, Any]]] = {}
        for r in cur.fetchall():
            dec.setdefault(str(r["code"]), []).append(dict(r))
        _rows, _q, states = load_split_states(cur, day, codes)
    blocked: dict[str, str] = {}
    for label, key in (("线待分流", "pending"), ("派发确认", "distribute")):
        for _ck, st in (states.get(key) or {}).items():
            for c in st[0]:
                blocked.setdefault(str(c), label)
    out: list[dict[str, Any]] = []
    for m in movers:
        rows = dec.get(str(m["code"]), [])
        vetoes = [v for v in (_VETO_RE.search(_reasons_text(x["r"])) for x in rows) if v]
        last = rows[-1] if rows else None
        out.append(
            {
                "code": m["code"],
                "pct_chg": m["pct_chg"],
                "n_decisions": len(rows),
                "n_buy": sum(1 for x in rows if x["action_type"] in ("buy", "conditional_buy")),
                "last_veto": vetoes[-1].group(1) if vetoes else None,
                # DEC-327 A-3 起庭的观察 / 否不写否决类 ⇒ 印最后一条庭裁决的动作 + 第一条理由(读数 · 不是闸)
                "last_action": str(last["action_type"]) if last else None,
                "last_reason": _first_reason(last["r"]) if last else None,
                "still_blocked": blocked.get(str(m["code"])),
                # DEC-340 · 执行官那一栏(没有旧裁决行的票按它念 · 旧行折算)
                "cell": canon_category(m.get("miss_category")),
                **_recheck_desk(m.get("detail")),
            }
        )
    return out


def _reasons_text(r: Any) -> str:
    """`decisions.reasons`(text[])→ 一段文本(正则找否决类用)· 兼容旧的字符串形态."""
    if isinstance(r, list | tuple):
        return " ".join(str(x) for x in r)
    return str(r or "")


def _first_reason(r: Any, limit: int = 30) -> str | None:
    """理由数组的**第一条**(截 `limit` 字 · `len()` 口径)· 空 ⇒ None."""
    first = (r[0] if r else "") if isinstance(r, list | tuple) else (r or "")
    s = str(first).strip()
    return s[:limit] or None


def _recheck_desk(detail: Any) -> dict[str, Any]:
    """逐只那一段要的执行官那一栏读数(纯函数 · 从对账行的 detail 取 · 旧行没有这些键 ⇒ 空)."""
    d = detail if isinstance(detail, Mapping) else {}
    win = d.get("desk_window") or {}
    return {
        "passed_kind": passed_kind(d),
        "woken": bool(d.get("woken_unanswered")),
        "floor_keys": sorted(
            {str(k) for b in (win.get("blocked") or []) for k in (b.get("floor_keys") or [])}
        ),
    }


def desk_cell_label(r: Mapping[str, Any]) -> str:
    """没有旧裁决行的票,逐只那一格按执行官那一栏念(纯函数 · DEC-340)."""
    cell = r.get("cell")
    if cell == "blocked":
        keys = " / ".join(r.get("floor_keys") or [])
        return _MISS_CN["blocked"] + (f"({keys})" if keys else "")
    if cell == "passed":
        kind = _PASSED_KIND_CN.get(str(r.get("passed_kind")))
        return _MISS_CN["passed"] + (f"({kind})" if kind else "")
    if cell == "unseen":
        return _MISS_CN["unseen"] + ("(被叫醒了没答)" if r.get("woken") else "")
    if cell in _MISS_CN:
        return _MISS_CN[str(cell)]
    return "没有记录(执行官那一栏与旧裁决行都没有)"


def veto_recheck_label(r: dict[str, Any]) -> str:
    """逐只那一格怎么念(纯函数):有否决类印类名;有旧裁决行而没有否决类(DEC-327 A-3 观察 / 否)明说「无否决类」
    再印那条裁决的动作与首条理由;没有旧裁决行 ⇒ 按执行官那一栏念(被底线拦 / 看过并放过 / 在视野里没人答 · DEC-340)."""
    if r.get("last_veto"):
        return f"否决类 {r['last_veto']}"
    if not r.get("n_decisions"):
        return desk_cell_label(r)
    reason = r.get("last_reason")
    return f"无否决类 · 庭 {r.get('last_action') or '?'}" + (f"「{reason}」" if reason else "")


def veto_recheck_lines(conn: Any, day: _dt.date) -> list[str]:
    rows = veto_recheck_rows(conn, day)
    if not rows:
        return []
    # 看过 = 执行官那一栏被拦或放过,或有旧裁决行(庭不再裁候选票 · 原来只数庭裁过的,DEC-338 起恒为 0)
    seen = [r for r in rows if r["n_decisions"] or r.get("cell") in ("blocked", "passed")]
    head = (
        f"　逐只(看过 {len(seen)} / {len(rows)} 只 = 执行官那一栏被拦或放过、或有旧裁决行 · 机械预裁行不算 · "
        f"买入类旧裁决 {sum(r['n_buy'] for r in rows)} 条 · "
        f"现行线状态仍拦 {sum(1 for r in rows if r['still_blocked'])} 只):"
    )
    body = " ∣ ".join(
        f"{r['code']} {float(r['pct_chg'] or 0):+.0f}% "
        + (f"旧裁决行 {r['n_decisions']} · " if r["n_decisions"] else "")
        + f"{veto_recheck_label(r)}"
        + (f" · 现在仍拦({r['still_blocked']})" if r["still_blocked"] else "")
        for r in rows[:20]
    )
    return [head + body]


def books_health_line_for(day: _dt.date) -> str:
    """本段第一行(DEC-341 派工单 E2 · E2-5 · 台账 #1317):17:35 这一轮核到的四本账(回执 `detail.books_health`)·
    这一轮没回执 / 没核 ⇒ 现查一次并标「日报现查」· 任一本读不到 ⇒ 🔴 点名(不印成 0)."""
    from src.analytics.scorecards import books_health_line
    from src.db.job_receipts import latest_receipt
    from src.fetch.scorecards_job import books_health

    with db_session() as conn:
        r = latest_receipt(conn, "opportunity_audit")
        st = (r or {}).get("started_at")
        h = ((r or {}).get("detail") or {}).get("books_health")
        if (
            isinstance(st, _dt.datetime)
            and st.astimezone(_CN_TZ).date() == day
            and isinstance(h, Mapping)
            and h
        ):
            return books_health_line(h, who="17:35 四本账 · ")
        return books_health_line(
            books_health(conn, day), who="四本账(17:35 这一轮没核到 · 日报现查)· "
        )


def render_digest_section(day: _dt.date) -> list[str]:
    """18:20 运维日报段(拍板 #18(略))· ops_digest append 式调用

    读当日 opportunity_audit_daily 汇总一段;表无行(job 未跑/非交易日)如实一行。
    """
    lines: list[str] = ["", "**📡 机会捕获对账(17:35 · RM3)**"]
    try:
        lines.append("　" + books_health_line_for(day))
    except Exception as e:  # noqa: BLE001 · 这一行算不出如实说(不印成全读到)
        lines.append(f"　🔴 四本账读得到吗:没核成({type(e).__name__})—— 下面的数不一定可信")
    try:
        with db_session() as conn:
            with conn.execute(
                "SELECT count(*) AS total, count(*) FILTER (WHERE status='miss') AS miss_n "
                "FROM opportunity_audit_daily WHERE trade_date = %s AND population = 'top_movers'",
                (day,),
            ) as cur:
                row = cur.fetchone()
            total = int(row["total"] or 0) if row else 0
            miss_n = int(row["miss_n"] or 0) if row else 0
            if not total:
                lines.append("　今日无对账行(job 未跑或非交易日 · 如实)")
                # 🔴 C3(2026-11-01 周会):周日这份日报是周会读「逐只」段的那份,当天无行 ⇒ 整段不印,周会念不了
                #    ⇒ 退到最近一个有对账的交易日照印(标明日期 · 7 天内 · 再早算断更,不拿旧的顶)
                with conn.execute(
                    "SELECT max(trade_date) AS d FROM opportunity_audit_daily "
                    "WHERE trade_date < %s AND trade_date >= %s AND population = 'top_movers'",
                    (day, day - _dt.timedelta(days=7)),
                ) as cur:
                    last = cur.fetchone()
                if not last or not last["d"]:
                    return lines
                day = last["d"]
                lines.append(f"　下面是最近一个有对账的交易日 {day}:")
                with conn.execute(
                    "SELECT count(*) AS total, count(*) FILTER (WHERE status='miss') AS miss_n "
                    "FROM opportunity_audit_daily WHERE trade_date = %s AND population = 'top_movers'",
                    (day,),
                ) as cur:
                    row = cur.fetchone()
                total = int(row["total"] or 0) if row else 0
                miss_n = int(row["miss_n"] or 0) if row else 0
            try:
                lines.extend(veto_recheck_lines(conn, day))
            except Exception as e:  # noqa: BLE001 · 只印的读数
                lines.append(f"　逐只读取失败({type(e).__name__})")
            # DEC-340 · 逐行取回、先折算再数(旧名行与新名行同一格 · A10)· `basis` 分段
            with conn.execute(
                "SELECT miss_category, code, detail->>'basis' AS basis "
                "FROM opportunity_audit_daily "
                "WHERE trade_date = %s AND status = 'miss' AND population = 'top_movers' "
                "ORDER BY pct_chg DESC",
                (day,),
            ) as cur:
                miss_list = [dict(r) for r in cur.fetchall()]
            cats = category_groups(miss_list)
            # DEC-264 G2 ① · 第二人群一句(零腿 = detail.zero_leg)
            # 🔴 2026-10-03 升级质量复核:研究票与候选面独有**分开印、带分母**。候选面 = 10 日 F0 并集(09-30 实测 1,402 只),
            #    研究票(key_stocks ∪ 窗内方向快照)只有 129 只;合并成一个数时 301 只里 278 只来自候选面独有、零腿 295 ——
            #    那是在量「F0 有多宽」,分辨不出研究票有没有被漏(铁律 42.2),且把 295 个代码全印进日报。
            with conn.execute(
                "SELECT count(*) AS n, count(*) FILTER (WHERE (detail->>'zero_leg')::boolean) AS zero_n, "
                "count(*) FILTER (WHERE detail->'face_src' ? 'research') AS r_n, "
                "count(*) FILTER (WHERE detail->'face_src' ? 'research' AND (detail->>'zero_leg')::boolean) AS r_zero_n, "
                "string_agg(code, '/' ORDER BY pct_chg DESC) FILTER "
                "  (WHERE detail->'face_src' ? 'research' AND (detail->>'zero_leg')::boolean) AS r_zero_codes "
                "FROM opportunity_audit_daily WHERE trade_date = %s AND population = 'research_face'",
                (day,),
            ) as cur:
                face = cur.fetchone()
            face_den: dict[str, Any] = {}
            try:
                face_den = face_universe_snapshot(conn, day)
            except Exception as e:  # noqa: BLE001 · 分母缺只少两个数(如实)
                logger.warning(
                    f"opportunity_audit · 第二人群分母读取失败 · {type(e).__name__}: {e!s:.100}"
                )
        if face and int(face.get("n") or 0):
            n_all, zero_all = int(face["n"]), int(face.get("zero_n") or 0)
            r_n, r_zero = int(face.get("r_n") or 0), int(face.get("r_zero_n") or 0)
            r_codes = str(face.get("r_zero_codes") or "")
            lines.append(
                f"　研究面第二人群(10 日 ≥+{RESEARCH_FACE_MIN_PCT:.0f}% · DEC-264):"
                f"**研究票 {r_n} 只 / {face_den.get('research', '—')} · 零腿 {r_zero}**"
                + (f":{r_codes[:90]}{'…' if len(r_codes) > 90 else ''}" if r_codes else "")
                + f" · 候选面独有 {n_all - r_n} 只 · 零腿 {zero_all - r_zero}"
                f"(分母 = 10 日 F0 并集 {face_den.get('all', '—')} 只"
                + ("" if face_den.get("snapshot") else " · ⚠️ 17:35 快照缺 ⇒ 现算,会随之后落库漂")
                + " · 只计数不列码)"
            )
        # 🔴 DEC-287 L11(2026-10-13):分母是写死的 `TOP_N`(取涨幅榜前 N)⇒ 「漏 18~20 只」16/16 天饱和在 90~100% ——
        #    数字过整齐先疑分母(铁律 39.2)。分母与口径印在读数行上,读的人自己知道这个比率能分辨多少。
        lines.append(
            f"　top movers {total}(分母 = 近 {WINDOW_TD} 交易日涨幅榜前 TOP_N={TOP_N} · 写死常量)"
            f" · 命中 {total - miss_n} · 漏 {miss_n}({miss_n / total:.0%})"
            f"(独立卡只进文件档 · 判读在周会聚合)"
        )
        _split_line = basis_split_line(basis_split(miss_list))
        if _split_line:
            lines.append(f"　⚠️ {_split_line}")
        for c in cats:
            lines.append(
                f"　- {_MISS_CN.get(str(c['category']), c['category'])} "
                f"×{c['n']}:{'/'.join(c['codes'])[:60]}"
            )
        # 🔴 全盘复盘 12-03 续做二:线级放过按线计(不算到成员头上 · 不进上面的格)
        try:
            with (
                db_session() as conn,
                conn.execute(
                    "SELECT count(DISTINCT k) AS n, string_agg(DISTINCT k, ' / ') AS ks "
                    "FROM opportunity_audit_daily, unnest(COALESCE(line_pass_keys, '{}'::text[])) k "
                    "WHERE trade_date = %s AND population = 'top_movers'",
                    (day,),
                ) as cur,
            ):
                lp = cur.fetchone() or {}
            if int(lp.get("n") or 0):
                lines.append(
                    f"　- 线级放过 {int(lp['n'])} 条线(按线计 · 不算本票):{str(lp.get('ks') or '')[:80]}"
                )
        except Exception as e:  # noqa: BLE001 · 这一行读不到只少这一行
            lines.append(f"　线级放过读取失败({type(e).__name__})")
        # DEC-239 D7 · 主尺一行(读 detail 里落的首见后 t5 / 人群 / 指数 · 分母并排 · 不填 0)
        # 🔴 只数 top movers(原 SQL 没滤 `population` ⇒ 第二人群的行混进来 · 两套人群两套分母 · 铁律 44.1)
        try:
            with (
                db_session() as conn,
                conn.execute(
                    "SELECT count(*) AS n, "
                    "count(*) FILTER (WHERE (detail->>'seen1_t5_matured')::boolean) AS matured_n, "
                    "percentile_cont(0.5) WITHIN GROUP (ORDER BY (detail->>'seen1_t5')::numeric) "
                    "  FILTER (WHERE (detail->>'seen1_t5_matured')::boolean) AS own_med, "
                    "percentile_cont(0.5) WITHIN GROUP (ORDER BY (detail->>'pop_t5_median')::numeric) AS pop_med, "
                    "percentile_cont(0.5) WITHIN GROUP (ORDER BY (detail->>'index_t5')::numeric) AS idx_med "
                    "FROM opportunity_audit_daily WHERE trade_date = %s AND status = 'miss' "
                    "AND population = 'top_movers' AND miss_category = ANY(%s)",
                    (day, list(names_folding_to("unseen"))),
                ) as cur,
            ):
                pb = cur.fetchone()
            if pb and int(pb["n"] or 0):
                lines.append(
                    f"　📐 {_MISS_CN['unseen']} {pb['n']} 只:首见+1 起 t5 中位 {_fmt_pct(pb['own_med'])}"
                    f"(已满 5 日 n={pb['matured_n']})vs 同日主线页人群中位 {_fmt_pct(pb['pop_med'])}"
                    f" vs 中证1000 同窗 {_fmt_pct(pb['idx_med'])}"
                    f"(DEC-239 D7 · n<{SMALL_SAMPLE_N_EFF} 只报方向 · 选在结果上 ⇒ 偏高,判读看同日对照差)"
                )
            # DEC-272 · 同日对照差(入选 − 同一 seen_day 页上未入选 · 按首见日分簇 CI)· 读每行 detail 落的 vs_ctrl_pp
            with (
                db_session() as conn,
                conn.execute(
                    "SELECT miss_category, detail FROM opportunity_audit_daily "
                    "WHERE trade_date = %s AND population = 'top_movers' AND status = 'miss'",
                    (day,),
                ) as cur,
            ):
                _rows = [
                    {"miss_category": r["miss_category"], "ev": r["detail"] or {}}
                    for r in cur.fetchall()
                ]
            _c = control_diff(_rows, "unseen")
            if _c["n"]:
                lines.append(f"　📐 {_MISS_CN['unseen']}" + _control_text(_c))
        except Exception as e:  # noqa: BLE001 · 主尺一行算不出如实说,不毁整段
            lines.append(f"　📐 首见后 t5 vs 人群:本轮没算成({type(e).__name__})")
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡(ops_digest 同款纪律)
        lines.append(f"　段读取失败(降级):{type(e).__name__}")
        logger.warning(f"opportunity_audit digest 段失败 · {type(e).__name__}: {e}")
    return lines


@scheduled_job(
    trigger="cron",
    operation="opportunity_audit",
    trading_day_only=True,
    hour=17,
    minute=35,
    day_of_week="mon-fri",
)
def job_opportunity_audit() -> dict[str, Any]:
    """每交易日 17:35 · 机会捕获对账(top movers 三问五归因 · RM3 · 拍板 #18)"""
    return run_opportunity_audit()


__all__ = [
    "BASELINE_INDEX_CODE",
    "DESK_BASIS",
    "DESK_CATEGORIES",
    "DESK_LEDGER_TABLES",
    "FWD_WINDOW_TD",
    "MIN_AMOUNT_YUAN",
    "TOP_N",
    "baseline_from_pools",
    "basis_split",
    "basis_split_line",
    "canon_category",
    "category_groups",
    "classify",
    "control_diff",
    "desk_as_of",
    "desk_window_evidence",
    "fetch_top_movers",
    "fwd_tn_from_seen",
    "index_t5",
    "job_opportunity_audit",
    "load_desk_window",
    "load_lines_by_day",
    "merge_desk_evidence",
    "names_folding_to",
    "passed_by",
    "population_baseline",
    "population_t5",
    "render_digest_section",
    "run_opportunity_audit",
    "same_day_control",
    "seen_day_of",
]
