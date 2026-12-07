"""交易日整日缺口 · 启动自愈(2026-08-27 · v6 组A · 主持裁定③ 治本项)

## 为什么装在「进程启动」这个时刻

**缺口的唯一成因是运行环境中断**(主持 08-27 现查铁证:alert_history 逐日末条
08-26 13:06 → 08-27 首条 10:12,21 小时无任何告警痕迹 = 进程不在),而
**重启是停机的必然终点** ⇒ 启动时检查恰好卡在缺口产生后的第一时间,不需要任何人
记得。这是铁律 43.2 的直接应用:一个动作若「高频 + 低注意力 + 零机器面」,漏是必然的
—— 治法是**换载体**(给它一个机器面),不是再加一条纪律。

反例(本项要替代的现状):08-26 六张表整日零行,**BACKLOG 与 pending_work 均无登记**,
直到 2026-08-27 深夜有人做别的事时偶然撞见 —— 期间所有「近 N 日窗口」类读数
(20 日资金窗 / ATR20 / 估值分位 / 筹码序列)静默少一天。
**读不到会报错,读到旧的不会**(铁律 43.1 最毒形态)。

## 三层防线中的第三层

① 补数动作本身(本模块 + `python -m src.fetch.ifind_eod --start/--end` · DEC-230 iFinD 单写方同一个函数)· ② ISSUE verify 判据
(30 天滚动窗 · ⚠️ 缺口若一直不补,30 天后判据会自己变绿而问题仍在 = **时间窗自愈假绿**,
故不许只靠判据兜)· ③ 本模块(启动自愈)。

## 自动补 vs 只报

- **自动补**:`daily_quotes` / `daily_basic_daily`(DEC-230 · 与 15:30 写方**同一个函数**
  `src.fetch.ifind_eod.write_eod` 按日重跑 · iFinD `ths_hq`/`ths_bd` 支持历史日期,全A成份按日取当日在市宇宙)。
- **只报不补**:其余表 —— 逐条理由写在 `REPORT_ONLY_TABLES` 的值里(给读告警的人看)。
  🔑 判「补不了」之前,先真调一次它到底有没有 —— 个股资金流曾被写成「永久的洞」,
  真调 iFinD p02026 历史日即返全市场(DEC-221 · DEC-230 D2 起它是唯一序列,可按日回补)。

## 纪律

失败不阻断启动(照 `main.py::_verify_no_unregistered_jobs` 既有纪律:自检不许拖垮主服务)。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("fetch")

SELFHEAL_LOOKBACK_DAYS = 30
SELFHEAL_MAX_AUTOFILL_DAYS = 5  # 单次启动最多自动补几天(防长停机时启动阻塞过久)

# 只报不补的表(缺口点名进告警)· 值 = 不自动补的原因(写给读告警的人看)
#: 🔴 2026-08-30 · **系统自己算出来的决策面日频表**(飞书告警体检时抓到的一整类)
#
# 病:新鲜度监控(`intel_jobs._build_freshness_specs`)是 **yaml 驱动**的 ——
# 它从 tushare / ifind 的 `target_table` 派生,**只覆盖「从供应商取的表」**。
# 而下面这几张是**本地 job 算出来的**,结构上从来不在任何监控面里。
# 实测 @2026-08-30:12 张决策面表里 **11 张无人看**,其中包括
# `redflag_daily`(闸门 18 的判据面)/ `evidence_pack_daily`(庭读的证据包)/
# `t1_qualifier_daily`(t1 资格单)。
#
# 🔑 这一类的失效形态,`t1_gene_daily` 那条注释已经写透了:
# 「缺一天 ⇒ 当日资格单全体回退到 T-1 ……**它不会报错,只会悄悄用昨天的题材判今天的资格**」。
# **读不到会报错,读到旧的不会**(铁律 43.1 最毒的失效形态)。
#
# ⚠️ 只放**实测 100 pct 或接近 100 pct 日频**的表(2026-08-30 逐张量过近 10 交易日覆盖)。
#
# 🔴 **2026-08-31 订正 —— 上一版把 `direction_stage_daily` 排除在外,理由已被同一批改动推翻。**
# 原文写「它是事件驱动(写 `lifecycle_stage` 才落),现查 0 行 —— 放进来会天天报假红」。
# 那句话在写下的**当天**就不再成立:`src/fetch/direction_snapshot.py`(0198 · 16:10 · 0-LLM)
# 把它变成了**每交易日必落**的表(现查 12 行 · `min(trade_date)=2026-08-30`)。
# ⇒ 一张「单向门」存档表(名单一改历史**永久不可回补**)就这样带着**零缺口监控**上线,
#   而它自己的 docstring 还写着「本 job 今天没有读方」—— 没有读方 = **静默停摆也无人发现**。
# ⚠️ 「会天天假红」这一层现在由本模块**既有的**起始日保护接住:缺口窗带
#   `AND c.trade_date >= min(<日期列>)` ⇒ 只从该表第一行那天算起,不会追溯报历史。
# ⚠️ 刻意**不设 `GAP_MIN_ROWS`**(即只判整日零行):本表每日行数 = 当前 active 主线条数,
#   它本来就会随立项/退役变动 ⇒ 设行数下限等于给一个合法的变化装一个假故障。
_COMPUTED_DAILY_TABLES: dict[str, str] = {
    "direction_stage_daily": (
        "🔴 主线名单逐日快照(0198 · 16:10 · 0-LLM)· **实测 @2026-08-31**:12 行 · "
        "`min(trade_date)=2026-08-30`(= 0-LLM job 上线首日 · 此前该表 0 行)· "
        "每日行数 = 当前 active 主线条数(现查 12,随立项/退役浮动 ⇒ 不设行数下限,只判整日零行)。"
        "—— **单向门**:`active_directions` 是当前态表,名单一改历史永久不可回补,"
        "缺一天就是**永久少一天样本**,不像 RR/红旗/alpha 可以事后重算;"
        "且本表今日无读方 ⇒ 停了不会有任何别的东西报错"
    ),
    # ⚠️ 下面三条原文写「实测 9/10 交易日(**缺的正是 08-26**)」—— 那个 9/10 是 2026-08-30
    #   量的,而括号里那句指的缺口已由 `GAP_ADJUDICATED_BEFORE` 人裁掉、以后不会再渲染。
    #   一句冻在代码里的旧读数会**跟着下一次真缺口一起推出去**,把人指回一个已销的老账
    #   ⇒ 改成带日期戳的观测(测过什么、什么时候测的),不再指向具体那一天。
    "shortlist_daily": "F0 表(庭的机会清单底稿)· 证据包渲染时落 · 实测 @2026-08-30 近 10 交易日 9/10",
    "chip_persona_daily": "五主体筹码 · 20:03 · 实测 @2026-08-30 近 10 交易日 9/10",
    "redflag_daily": "🔴 闸门 18 的判据面 —— 缺一天 = 当日全市场没有排雷读数 · 20:05 · 实测 100 pct",
    "sector_state_daily": "板块相位/雷达 · 20:10 · 实测 100 pct",
    "mechanical_precheck_daily": "机械预核 · 实测 100 pct",
    "t1_qualifier_daily": "t1 当日点火资格单 · 实测 100 pct",
    "evidence_pack_daily": "裁决庭读的证据包 · 实测 @2026-08-30 近 10 交易日 9/10",
}

#: 日期列不是 `trade_date` 的表(默认按 trade_date 判)
_DATE_COL_OVERRIDE: dict[str, str] = {"redflag_daily": "as_of"}

REPORT_ONLY_TABLES: dict[str, str] = {
    "limit_list_daily": (
        "可自动补(06:30 morning_backfill · `python -m src.fetch.ifind_limit_pool --prev-trading-day` · 问财历史日期可取)· "
        "仍出现在这里 = iFinD 那一天回补也没拿到涨停池 ⇒ 看该任务日志"
    ),
    "lhb_list": (
        "可重跑(`python -m src.fetch.tushare_lhb --date <日>` 整日替换 · tushare 历史日期可取 · 次晨 morning_backfill 按 actions 判缺同批补)· "
        "仍出现在这里 = tushare 那一天的龙虎榜也没取到(2026-06-05 前本表本来就没有行 · 起始日保护不追溯)"
    ),
    # 2026-09-27 改口(DEC-252 §8c 同批):原文只写 06:30 晨补,而晨补 `--prev-trading-day` 只补上一个交易日 ——
    # 09-23 / 24 这种隔了几天的缺口照原文去查会查错地方,真正补它们的是 21:10 drip(新的在前)。
    "ifind_individual_capital_flow_daily": (
        "可自动补:上一个交易日 = 06:30 morning_backfill(`python -m src.fetch.ifind_capflow --prev-trading-day`);"
        "更早的日子 = 21:10 `ifind_history_drip`(05-06 起 iFinD 不齐的交易日 · 新的在前 · 受周配额余量约束 · "
        "基础池烧穿的那周要等周一 00:00 重置后)· 断供日读方已由东财补位三层兜住"
        "(个股 `dc_fill` · 大盘 / 板块 `dc_sum` · 19:50 + 08:40 补漏 · DEC-252 / DEC-254)· "
        "本表缺口只数 iFinD 行 ⇒ 仍出现在这里 = iFinD 那一天回补也没拿齐(读方在用东财口径)⇒ 看该任务日志里的 p02026 行数"
    ),
    # 2026-11-06 筹码换源(用户 11-06 拍板):原 `chip_distribution_daily`(iFinD 问财 · 写方停用)换成 tushare 那张
    "chip_cost_tushare_daily": (
        "可补(零 iFinD 配额 · `uv run python -m src.fetch.tushare_supplement --backfill-dates chip_cost_tushare_daily "
        "--from <YYYYMMDD> --to <YYYYMMDD>` · tushare cyq_perf 历史日期可取 · upsert 幂等)· 当晚缺由 21:30 / 21:40 两班自补 · "
        "仍出现在这里 = tushare 那一天整日没发或两班都没拿到(看 `tushare_supplement` 日志)"
    ),
    # 🔴 2026-08-29 加(`pending_work#239` 治本 · 现查 08-26 整日 0 行而**没有任何东西报过**):
    # 它喂闸门 18 的 t1 资格判定(`negative_pass` + `theme_keys`),缺一天 ⇒ 当日资格单
    # 全体回退到 T-1 基因(`read_gene_rows` 取 `trade_date <= td` 最新 · **这是有意设计**,
    # `gene_date` 列如实记 stale 天数)—— 所以它不会报错,只会**悄悄用昨天的题材判今天的资格**。
    "t1_gene_daily": (
        "🔴 **不可自动补**:`upsert_t1_gene_for_date` 本身幂等可重跑,但它的题材源 "
        "`ths_concept_member` 是**无 trade_date 的全量覆盖快照** ⇒ 今天补 08-26 会把"
        "**今天的题材归属写成 08-26 的时点真相**,而这张表存在的全部理由就是替那张快照做时点还原。"
        "补 = 悄悄毁掉时点性;不补 = 缺口如实可见且下游已有 `gene_date` 诚实回退。"
        "⇒ 只报不补:时点真相只存一份,「混写比缺一天更坏」。"
    ),
}


GAP_ADJUDICATED_BEFORE = date(2026, 8, 27)

#: 🔴 **逐条人裁 —— 精确到「表 × 那一天」**(2026-09-08 加 · 补日期线缺的那个粒度)
#
# 为什么不是把 `GAP_ADJUDICATED_BEFORE` 往后推:那条线是为**一批**停机老账设计的
# (08-26 那次一次带走五张表),推到 09-08 会连带吞掉 30 天回看窗里**所有表**的历史缺口
# —— 包括还没被人看见的那些。要销的只有一条,却让十天的窗口一起静音,
# 副作用大于裁定本身,而且不可见(被吞的东西不会有人再提起它)。
# ⇒ 单点账走单点裁:裁了哪张表的哪一天,这里逐条写得出名字。
#
# 与日期线共享同一套语义:**老账销掉,新账照记**;被裁的仍留在
# `find_gaps()` 与 `result["adjudicated"]` 里(收敛的是卡面不是真相 · 红线 9)。
#
# ── 在册裁定 ──────────────────────────────────────────────────────────
# 🔴 **2026-09-09 撤销唯一一条在册裁定**(`individual_capital_flow_daily @2026-09-07`):
#
# 那条裁定当时写的是「这一天是**永久的一个洞**」,理由是「唯一历史源 tushare moneyflow 与
# 现役 em 口径不同,混写会污染 `swing_fund_leg` 的 20 日 z」。**三句话现在三句都不成立**:
#   ① 真正的同口径源是**付费全市场镜像** `ifind_individual_capital_flow_daily`
#      —— 2026-09-09 真调 iFinD `p02026`:09-07 返 **6,291 行**、09-08 返 **6,231 行**,
#      五档非空各 5,284 ⇒ 数一直都在,只是被 tushare 的 21:30 那班整片覆盖了(`DEC-221`);
#   ② 「现役 em 口径」早已不在:本表自 2026-08-17 起 ≈100% 是 ths 兜底行;
#   ③ `swing_fund_leg`(em 腿)已随 DEC-210 / PLAN 1.13 整条退役。
#
# ⇒ 两天都已按 `DEC-221` 用付费镜像投影补齐(09-07 / 09-08 各 117/117 只 · 收盘价齐)。
# 🔑 **留这段空 dict 而不是删掉它**:这个机制本身没错(单点账走单点裁),
#    错的是那一条裁定的**前提**。下次真有补不回来的一天,还得靠它。
#    ⚠️ 但下次往里加之前,先答一句:「这个源真的没有吗?**今天真调过吗?**」——
#    这一条就是没真调就写下「永久」换来的。
GAP_ADJUDICATED_ENTRIES: dict[str, frozenset[date]] = {}


#: 只数主源行的表(JOIN 条件追加 · 模块内常量)· DEC-254:个股资金流表断供日有东财补位行(`dc_fill`),
#: 它们让读方不缺数,但**不算 iFinD 已补** ⇒ 本自检照报「iFinD 那一天还没回补」(不数的话缺口会被补位行盖住)
_GAP_ROW_FILTER: dict[str, str] = {
    "ifind_individual_capital_flow_daily": "AND t.source_vendor = 'ifind'",
}

# 每表「当日健康行数下限」· 低于它即判缺口
# 🔴 **为什么不统一用「=0」**(2026-08-27 反向自测当场抓到):首版判据写的是「整日零行」,
# 它抓得住本次的停机型缺口,却**抓不到「抓了一半崩了」的部分缺失** —— 而后者更常见也更隐蔽
# (一天只入库 300 行,所有查询照常返数、无人报错)。阈值取「正常量级的零头」:远低于真实
# 值不会误报,又能让部分缺失当场变红(铁律 42.2:判据要写明自己的分辨率,写不出=没想清楚)。
GAP_MIN_ROWS: dict[str, int] = {
    "daily_quotes": 1000,  # 正常 ~5,547
    "daily_basic_daily": 1000,  # 正常 ~5,547
    "chip_cost_tushare_daily": 1000,  # 正常 ~5,570(2026-11-06 换源 · 原 chip_distribution_daily)
    "ifind_individual_capital_flow_daily": 1000,  # 正常 ~5,270(沪深 A 有五档的票)
    # 事件表:行数天然波动(全市场零涨停/零上榜虽罕见但合法)⇒ 只认整日零行
    "limit_list_daily": 0,
    "lhb_list": 0,
    # 🔴 2026-08-27 切换夜补(主持核出):`benchmark_quotes` 缺一天 ⇒ regime_context 的
    # `national_team_signal` 直接返 None(它 = 沪深300 涨跌 × breadth 背离,缺任一输入即 None),
    # 而**这张表不在 EOD fetch health 的 13 task 覆盖面里** ⇒ 断供无人知,
    # 只能靠人在研判场启动卡上看见「国家队缺源」四个字才发现(实测就是这么发现的)。
    # 正常 8 指数 × 当日 = 8 行(job 每次 upsert 近 9 个交易日,故当日 ≥8 即健康)。
    "benchmark_quotes": 8,
    # 正常 ~5,547(全 A 每票一行)· 取零头 1000:部分缺失也要红(见本 dict 头注)
    "t1_gene_daily": 1000,
}


def find_gaps(lookback_days: int = SELFHEAL_LOOKBACK_DAYS) -> dict[str, list[date]]:
    """按表列出近 N 天内行数低于健康线的交易日(排除今天:当日 job 尚未跑)。

    🔴 **窗口下界 = 该表自己的首行日期**(2026-08-29 加 · 加 `t1_gene_daily` 时当场抓到):
    不设下界的话,**一张新表会把它出生之前的所有交易日全报成缺口** —— `t1_gene_daily`
    首行 2026-08-20,而 30 天回看窗当场吐出 07-30~08-19 共 15 个「缺口」。
    那不是缺口,是**这张表当时还不存在**。一条会稳定吐十几条假红的判据,两周内就会被
    读成「这格一直红」,真缺口(08-26)跟着被埋掉 —— 与本轮反复抓到的假红同型
    (铁律 46.2① ⓑ「它问的那个对象在不在」)。

    ⚠️ **整表空** ⇒ 首行日期为 NULL ⇒ 本函数**不静默跳过**,单独记一条 `warning` 点名
    (空表被窗口下界吞掉 = 用一条防假红的规则制造一个真假绿)。

    **本判据无法区分的情况**(铁律 42.2):① 行数够但内容错(如全表同一只票重复);
    ② 停牌潮等真实低量日(会误报为缺口 —— 宁可误报,由人一眼排除,也不放过静默缺失);
    ③ 阈值以上的部分缺失(如 5,547 → 4,000,少 1,500 只仍判健康);
    ④ **表出生日之前的真实缺口**(结构上看不见 —— 那本来就不是缺口)。
    """
    tables = {
        "daily_quotes": "trade_date",
        "daily_basic_daily": "trade_date",
        **dict.fromkeys(REPORT_ONLY_TABLES, "trade_date"),
        # 🔴 2026-08-30 · 本地算出来的决策面日频表(此前整类无人看 · 见 _COMPUTED_DAILY_TABLES)
        **{t: _DATE_COL_OVERRIDE.get(t, "trade_date") for t in _COMPUTED_DAILY_TABLES},
    }
    out: dict[str, list[date]] = {}
    with db_session() as conn:
        for tbl, col in tables.items():
            min_rows = GAP_MIN_ROWS.get(tbl, 0)
            # DEC-254:只数主源行的表(补位行不算缺口已补)· 模块内常量 ⇒ 拼进 JOIN 条件
            row_filter = _GAP_ROW_FILTER.get(tbl, "")
            try:
                born = conn.execute(
                    f"SELECT min({col}) AS d FROM {tbl}"  # noqa: S608 · 表名列名为模块内常量
                ).fetchone()
                first_date = (born or {}).get("d")
                if first_date is None:
                    # 整表空:不是「无缺口」,是更坏的一种 —— 点名,别被窗口下界吞掉
                    logger.warning(f"gap_selfheal: {tbl} **整表零行** · 不是缺口是断供,需人裁")
                    out[tbl] = []
                    continue
                rows = conn.execute(
                    f"""
                    SELECT c.trade_date FROM trade_calendar c
                    LEFT JOIN {tbl} t ON t.{col} = c.trade_date {row_filter}
                    WHERE c.is_trading_day
                      AND c.trade_date BETWEEN CURRENT_DATE - %s AND CURRENT_DATE - 1
                      AND c.trade_date >= %s
                    GROUP BY c.trade_date HAVING count(t.*) <= %s
                    ORDER BY c.trade_date
                    """,  # noqa: S608 · 表名列名为模块内常量
                    (lookback_days, first_date, min_rows),
                ).fetchall()
            except Exception as e:  # noqa: BLE001 · 单表查失败不影响其余表体检
                logger.warning(f"gap_selfheal: 查 {tbl} 缺口失败 · {type(e).__name__}: {e}")
                continue
            if rows:
                out[tbl] = [r["trade_date"] for r in rows]
    return out


#: 板块覆盖对账 —— 🔴 **基准来自 `stocks`(该日在市家数),不是行情表自己的近期中位数**
#
# 首版我写的是「低于近 20 日中位数的 50%」,而那有一个**自我归一化**的致命缺陷:
# 缺口一旦持续超过窗口长度,**塌陷本身就变成了新基准**,判据从此永远安静 ——
# 而北交所那次正好缺了 18 个月。用一个会被病灶污染的基准去测病灶,是本轮反复在治的形态。
# ⇒ 改锚到 `stocks` 的上市/退市日:它是**另一条链上的事实**,不会跟着行情表一起塌。
_BOARD_SQL = """
WITH cal AS (
    SELECT trade_date FROM trade_calendar
    WHERE is_trading_day AND trade_date BETWEEN CURRENT_DATE - %(lb)s AND CURRENT_DATE - 1
), listed AS (
    SELECT c.trade_date, s.board, count(*) AS expected
    FROM cal c JOIN stocks s
      ON s.list_date IS NOT NULL AND s.list_date <= c.trade_date
     AND (s.delist_date IS NULL OR s.delist_date > c.trade_date)
    GROUP BY 1, 2
), got AS (
    SELECT c.trade_date, s.board, count(DISTINCT q.code) AS actual
    FROM cal c
    JOIN daily_quotes q ON q.trade_date = c.trade_date
    JOIN stocks s ON s.code = q.code
    GROUP BY 1, 2
)
SELECT l.trade_date, l.board, l.expected, COALESCE(g.actual, 0) AS actual
FROM listed l LEFT JOIN got g ON g.trade_date = l.trade_date AND g.board = l.board
WHERE l.expected >= %(min_expected)s
  AND COALESCE(g.actual, 0) < l.expected * %(ratio)s
ORDER BY l.trade_date, l.board
"""

#: 单板当日覆盖低于「该日在市家数」的这个比例即报 —— **一个板块一天少掉一半上市公司**不是正常波动
BOARD_COLLAPSE_RATIO = 0.5
#: 在市家数低于这个数的板块不参与对账(样本太小时比例判据噪声大)
BOARD_MIN_EXPECTED = 20


def find_board_gaps(lookback_days: int = SELFHEAL_LOOKBACK_DAYS) -> dict[str, list[str]]:
    """按**板块**查覆盖塌陷 —— 治「整板块消失而按全表行数的判据看不见」.

    ## 它补的洞是实测出来的,不是假想

    2026-08-29 换源比对时撞到:**北交所日线 2025-01-01 ~ 2026-07-22 连续 18 个月零行**
    (前有 256~262 只、后有 332~339 只,中间一行都没有),而**没有任何东西报过**。

    🔑 原因很具体:`find_gaps` 判 `daily_quotes` 用的是**当日总行数 ≥1000**(正常 ~5,547)。
    北交所 341 只全缺,总数从 5,547 掉到 ~5,200 —— **离 1000 还差得远,判据看不见**。
    **整板块缺失在「按全表行数」的判据下是隐形的**:它测的是「这天有没有数据」,
    不是「这天**该有的**都在不在」。

    ## 基准锚在 `stocks`,不锚在行情表自己

    每个板块的当日期望 = `stocks` 里**该日在市**(`list_date <= 日 < delist_date`)的家数,
    实际 < 期望 × `BOARD_COLLAPSE_RATIO` 即报。
    🔴 **刻意不用「近 N 日中位数」当基准** —— 那会自我归一化:缺口一旦持续超过窗口长度,
    塌陷本身就变成新基准,判据从此永远安静,而北交所那次正好缺了 18 个月。
    用比例而不是绝对数的理由:四个板块规模差一个数量级(主板 ~3,300 / 北交所 ~340),
    任何绝对数都只保护得了大的那几个 —— **那正是这次要治的病**。

    **本判据无法区分的情况**(铁律 42.2):① `stocks.list_date` 缺失的票不进期望
    (期望偏低 ⇒ 偏向漏报,方向保守);② 板块内不足一半的缺失;
    ③ 真实退市潮/长期停牌潮(会误报,人一眼可排除)。
    """
    out: dict[str, list[str]] = {}
    try:
        with db_session() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    _BOARD_SQL,
                    {
                        "lb": lookback_days,
                        "ratio": BOARD_COLLAPSE_RATIO,
                        "min_expected": BOARD_MIN_EXPECTED,
                    },
                ).fetchall()
            ]
    except Exception as e:  # noqa: BLE001 · 单查失败不影响其余体检
        logger.warning(f"gap_selfheal: 板块覆盖对账失败 · {type(e).__name__}: {e}")
        return out
    for r in rows:
        out.setdefault(str(r["board"]), []).append(str(r["trade_date"]))
    for board, days in out.items():
        logger.error(
            f"gap_selfheal: **板块 {board} 覆盖塌陷** {len(days)} 天(近 {lookback_days} 天窗)· "
            f"{days[:5]} · 整板块缺失按全表行数看不见,必须人裁"
        )
    return out


def run_gap_selfheal(auto_fill: bool = True) -> dict[str, Any]:
    """启动自愈主流程:补齐已验证同口径的两张表,其余缺口点名推卡。"""
    result: dict[str, Any] = {"gaps": {}, "filled": {}, "report_only": {}}
    try:
        gaps = find_gaps()
    except Exception as e:  # noqa: BLE001 · 自检不许拖垮主服务
        logger.warning(f"gap_selfheal: 缺口体检失败 · {type(e).__name__}: {e}")
        return {"error": f"{type(e).__name__}: {e}"}
    result["gaps"] = {k: [str(d) for d in v] for k, v in gaps.items()}
    # 板块级覆盖塌陷(2026-08-29 · 北交所 18 个月空洞的治本面)· 只报不补:
    # 补哪个板块、补多长,是要人看过缺口形状才能定的(北交所那次是 341 只 × 359 天)
    result["board_gaps"] = find_board_gaps()
    if not gaps:
        logger.info("gap_selfheal: 近 30 交易日无整日缺口")
        return result

    autofill_days = sorted(set(gaps.get("daily_quotes", []) + gaps.get("daily_basic_daily", [])))
    if auto_fill and autofill_days:
        capped = autofill_days[-SELFHEAL_MAX_AUTOFILL_DAYS:]
        if len(autofill_days) > len(capped):
            # 无声截断禁令:补不完的如实报,别让「补过了」盖住剩下的
            logger.warning(
                f"gap_selfheal: 缺口 {len(autofill_days)} 天 > 单次上限"
                f" {SELFHEAL_MAX_AUTOFILL_DAYS},本次只补最近 {len(capped)} 天,"
                f"其余需手动跑 uv run python -m src.fetch.ifind_eod --start <日> --end <日>"
            )
        try:
            from src.fetch.ifind_eod import write_eod

            for d in capped:
                result["filled"][str(d)] = write_eod(d)
                logger.info(f"gap_selfheal: 自动补 {d} 完成 · {result['filled'][str(d)]}")
        except Exception as e:  # noqa: BLE001 · 补数失败不阻断启动,降级为报
            logger.warning(f"gap_selfheal: 自动补失败(降级为只报)· {type(e).__name__}: {e}")
            result["autofill_error"] = f"{type(e).__name__}: {e}"

    # 🔴 卡面必须**两族都报** —— 只报 REPORT_ONLY 那一族正是 2026-08-30 那张卡
    #   「说 2 表而实际 4 表有缺口」的原因(漏报,不是错报)。
    _reportable = {**REPORT_ONLY_TABLES, **_COMPUTED_DAILY_TABLES}
    live, adjudicated = _strip_adjudicated({t: gaps[t] for t in _reportable if t in gaps})
    result["adjudicated"] = adjudicated
    if adjudicated:
        _n = sum(len(v) for v in adjudicated.values())
        logger.info(
            f"gap_selfheal: {_n} 条缺口早于人裁线 {GAP_ADJUDICATED_BEFORE} · "
            f"用户 2026-09-02 裁定不补不报,不再点名 · "
            f"真相仍在 result['gaps'] 与 BACKLOG 0827A · {adjudicated}"
        )
    report = {t: [str(d) for d in v] for t, v in live.items()}
    result["report_only"] = report
    if report:
        _push_gap_card(report, result.get("filled", {}))
    return result


def _strip_adjudicated(
    gaps: dict[str, list[date]],
) -> tuple[dict[str, list[date]], dict[str, list[str]]]:
    """剥掉已人裁的 表×日 · 返回(仍需点名的, 已裁掉的).

    两条裁定出口,语义相同(老账销掉,新账照记),只差粒度:
    `GAP_ADJUDICATED_BEFORE`(整条日期线 · 治「一批停机老账」)与
    `GAP_ADJUDICATED_ENTRIES`(表 × 那一天 · 治单点账,不牵连整个回看窗)。

    ⚠️ **空 list 一律留下** —— 那是「整表零行 = 断供」的信号(见 `find_gaps` 里
    `first_date is None` 分支),它跟日期无关,人裁线管不到它。把它一起吞掉,
    等于用一条防噪声的规则制造一个真假绿(与本模块反复在治的形态同型)。
    """
    kept: dict[str, list[date]] = {}
    dropped: dict[str, list[str]] = {}
    for tbl, days in gaps.items():
        if not days:
            kept[tbl] = days
            continue
        ruled = GAP_ADJUDICATED_ENTRIES.get(tbl, frozenset())
        if live := [d for d in days if d >= GAP_ADJUDICATED_BEFORE and d not in ruled]:
            kept[tbl] = live
        if old := [str(d) for d in days if d < GAP_ADJUDICATED_BEFORE or d in ruled]:
            dropped[tbl] = old
    return kept, dropped


def _push_gap_card(report: dict[str, list[str]], filled: dict[str, Any]) -> None:
    """缺口点名卡(只报不补的表)· 推卡失败不阻断启动。"""
    try:
        from src.feishu.cards import CardPayload
        from src.feishu.dispatch import send_card

        lines = [f"已自动补:{', '.join(filled) or '无'}"]
        for tbl, days in report.items():
            # 🔴 2026-08-31 · 「整表零行」与「缺 N 日」要分开说。
            #    零行走的是 `first_date is None` 那条分支,它**刻意**把表放进 report(空 list)
            #    以免被窗口下界吞掉 —— 但照原文案渲染出来是「🔴 缺 0 日()」,
            #    一条读不通的红行,而它想说的其实是**断供**(比缺几天更重)。
            if not days:
                lines.append(f"🔴 {tbl} **整表零行 · 断供**(不是缺口,需人裁:是没上线还是写方死了)")
            else:
                lines.append(f"🔴 {tbl} 缺 {len(days)} 日({', '.join(days[:5])})")
            _why = {**REPORT_ONLY_TABLES, **_COMPUTED_DAILY_TABLES}.get(tbl, "")
            lines.append(f"    └ {_why}")
        payload = CardPayload(
            template="A",
            urgency="urgent",
            title=f"🕳️ 交易日整日数据缺口 · {len(report)} 表待裁"[:200],
            info_lines=lines,
            # 🔴 **原来这里写的是「根因通常是 scheduler 停机(缺口成因唯一)」——
            #    那句话连着三次都是错的**(2026-09-09 订正):
            #    · 09-07:scheduler 全天在跑,只是重启窗口吃掉了 15:45 那一枪(misfire 跨重启失效);
            #    · 09-08:job 准点跑满 70 秒,em 与 ths **同一分钟双双 ConnectionError**;
            #    · 08-26:才是真停机。
            #    ⇒ 一个写死的「根因」会**把读卡的人直接送错方向**,而它自己永远不会报错。
            #    卡面只说「有缺口」,根因交给三个真读得出来的面。
            guidance=[
                "本卡由启动自愈产出 · **根因不写死**:先看当日 job 日志(它跑没跑 / 跑了拿到几行)"
                "→ 再看 18:20 运维日报(iFinD 配额六池 · 写方软失败)"
                "→ 最后才怀疑 scheduler 停机",
                "能同口径补的表由 06:30 morning_backfill 自动补;补不了的表下面逐条写了为什么",
            ],
            project_action_block=(
                "EXISTING · 行情类走 `uv run python -m src.fetch.ifind_eod --date "
                "<YYYY-MM-DD>`;资金流走 `uv run python -m src.fetch.ifind_capflow --date <YYYY-MM-DD>`"
                "(DEC-230 iFinD 单写方同一个函数)"
            ),
            priority="high",
        )
        # 🔴 本卡由 **scheduler 每次启动**产出 ⇒ 一天重启 N 次就推 N 张一字不差的卡
        #   (2026-08-30 实测:当天 4 张,3 张是重启噪声)。同日重复进 18:20 日报,
        #   **缺口本身照常首推** —— 收敛的是重复不是事件(红线 9)。
        #   语义键(2026-10-14 · W2-1 交回):自检告警进【自检上次真响】分母;同日去重同键查(dispatch `_ledger_key`)
        send_card(payload, dedupe_same_day=True, history_alert_key="gap_selfheal")
    except Exception as e:  # noqa: BLE001 · 卡是通知,表是真相
        logger.warning(f"gap_selfheal: 缺口卡推送失败 · {type(e).__name__}: {e}")
