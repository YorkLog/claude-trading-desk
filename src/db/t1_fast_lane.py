"""t1 快道数据层(DEC-199 · PLAN-2026-08-20 §4.1/§4.2/§4.2b · 2026-08-21 晚 3)

三件东西:
1. `upsert_t1_gene_for_date` —— 全市场基因表单条 INSERT..SELECT(0-LLM 秒级 SQL)。
   **只放事实不算总分**:分是判断,归庭(PLAN §4.1 原文)。
2. `materialize_t1_qualifier` —— 双源点火 → 资格单(PLAN §4.2b):
   价格侧 = event_inbox 当日 sector_spike(ladder_leader / limit_wave);
   新闻侧 = intraday_analysis catalyst feed high-tier 有码直入 + theme_keys 反查同题材成员。
   **新闻是点火原因,基因是选择标准,判断在庭。**
   事件哨兵每 5min 调它增量物化(幂等 UPSERT)⇒ 14:00 endgame 会话盘中就读得到
   (PLAN 失败模式 #7:15:35 终版是补版不是首版)。
3. `read_t1_qualified` —— 闸门 18 t1 分流的唯一取数口(record_decision tuple conn 侧)。

铁律 26 对偶条款:本模块被 MCP `psycopg.connect` 直连(tuple)与 scheduler `db_session`
pool(dict_row)双端消费 ⇒ 全部函数体 cursor 级 `row_factory=dict_row` 收口。
红线 8:纯规则 0-LLM,只做事实合成,永不产生判断、永不下单。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.calendar.trade_calendar import lookback_floor
from src.core.logging import get_logger
from src.core.reading_calibers import CHIP_RANGE_PCT_SQL, holders_trend_sql

logger = get_logger("db")

#: theme_news 反查的单题材成员上限 —— 超过 = 概念过宽(「人工智能」式大帽子),
#: 点火指向性差,跳过反查并记日志(防资格单爆量的机械边界 · 不是按数量截断推送 ——
#: 被跳过的题材在日志与 gene_note 可见,DEC-199 登记,周会可调)
#:
#: ⚠️ **这个 120 是在开盘啦的分布上标定的,而 2026-08-29 题材源已换成同花顺** ——
#:    换源必然改变它落在分布的哪个位置,所以两边的实测都记在这里,**不凭印象调**:
#:
#:      源                当日概念数   ≤120(可用)   >120(跳过)   中位   p90   最大
#:      开盘啦(旧)          50        45 (90%)      5 (10%)      35    107    376
#:      同花顺 type='N'(新) 407       231 (57%)    176 (43%)     97    452   3,973
#:
#: 🔑 **换源后本常量刻意不动**,理由是读数而不是保守:跳过率虽从 10% 升到 43%,
#:    但**可用题材数从 45 涨到 231(5 倍)** ⇒ 换源本身已是大幅净改善,
#:    没有任何需要靠调这个数才能拿到的收益。而 3,973 成员的「概念」显然是全A 式
#:    大帽子,cap 的原始语义在同花顺体系里**更成立**,不是更不成立。
#: ⇒ 真要调它必须先有「被跳过的 176 个题材里,点火后 t1 收益是否显著」的分布证据
#:    (`SAME_INDUSTRY_CAP` 先例:定值需分布证据,拍一个数 = 开新怯懦闸)。
THEME_FANOUT_CAP = 120

#: 点火候选的 ignition_kind 枚举(镜像 0259 CHECK · 0162 四值 + DEC-237 ② 第五值)
IGNITION_KINDS = ("ladder", "limit_wave", "catalyst_direct", "theme_news", "mainline_member_surge")
SURGE_KIND = "mainline_member_surge"

# ── 1. 基因表 ────────────────────────────────────────────────────────

# 全市场单条 INSERT..SELECT:daily_basic_daily 当日为左表(全市场 + 当日真有数),
# LEFT JOIN 其余源。窗口收紧防全表扫:chip 10 天 / pledge 90 天 / 股东 400 天。
# ⚠️ negative_flags 三态:true=命中 / false=查过未命中 / null=无数据源。
#    major_violation 全市场无数据表(2026-08-21 侦察坐实)⇒ 恒 jsonb null,
#    不许写 false 冒充「查过没有」(数据缺位 C 折中分级 · 诚实缺位)。
# ⚠️ is_st 判定依赖 stocks.name(17:30 refresh_stock_names 后才是当日真值)——
#    job 必须排在它之后(现 19:50 `t1_gene_daily` · 其余输入的落库时刻与排班理由见
#    `src/fetch/t1_fast_lane.py` 模块头 · DEC-199 / `pending_work #484`)。
#: 筹码宽度派生式 —— **单一真相在 `src.core.reading_calibers.CHIP_RANGE_PCT_SQL`**
#: (2026-09-08 `#474` 从这里提出来给点火榜用;2026-09-17 A4 迁到口径模块,D0 / F0 也 import 它 ——
#:  F0 此前自己算了一份 70% 区间的「宽」,同名不同义 `#632`)。本模块 re-export 保留旧 import 路径。
#: 🔴 2026-11-06 筹码换源(用户 11-06 拍板):表 = tushare `chip_cost_tushare_daily`,宽 = (95−5)÷50 分位;
#:    此前(DEC-230 D7 · iFinD 问财)= 90% 区间宽 ÷ 区间中点 —— 历史行不回算,`gene_note` 写明这条分界(#180 教训)。
#: 股东户数趋势同理:`holders_trend_sql`(基档 = 间隔 ≥30 天里离 60 天最近的一档 · `#585`)。

# ⚠️ 用 `.replace` 占位而不是 f-string:本 SQL 里有 `'{}'::jsonb` 字面量,
#    f-string 会把它当成格式占位符解析(整个模块直接 SyntaxError)。同 `pending_rulings`
#    的 `__TERMINAL_IN__` 先例 —— 那里也是这个理由。
_GENE_UPSERT_SQL = """
WITH chip AS (
    -- `chip_as_of` = 这一行的筹码两列**真正取自哪一天**(`pending_work #484` · 0231)。
    -- 10 天回看窗是**有意**的容错(当日 chip 缺位时不至于整列 NULL),但它同时让
    -- 「今天的数」和「10 天前的数」在下游长得一模一样 ⇒ 必须把取数日带出去。
    SELECT DISTINCT ON (code) code,
           __CHIP_RANGE__ AS chip_range_pct,
           winner_rate,
           trade_date AS chip_as_of
    FROM chip_cost_tushare_daily
    WHERE trade_date BETWEEN %(td)s - INTERVAL '10 days' AND %(td)s
    ORDER BY code, trade_date DESC
), sh_trend AS (
    -- 户数趋势(A4 · `#585` · 2026-09-17 起):基档 = 间隔 ≥30 天里离 60 天最近的一档,
    -- 不再是「最近两期」单步差(同月可有 3 个快照 ⇒ 单步差与长窗方向相反)。
    -- 🔴 口径分界写进行里(`gene_note`),历史行不回算(#180 教训)。
    SELECT code,
           (cur_count - base_count)::numeric * 100.0 / NULLIF(base_count, 0) AS holders_chg_pct
    FROM (__HOLDERS_TREND__) ht
), pledge AS (
    SELECT DISTINCT ON (code) code, pledge_ratio
    FROM pledge_stat_weekly
    WHERE end_date >= %(td)s - INTERVAL '90 days'
    ORDER BY code, end_date DESC
), kpl AS (
    -- ⭐ 2026-08-29 · 题材源 开盘啦 → **同花顺**(用户拍板(略))
    --
    -- 🔴 换源前的实测(三个数都改变了处置):
    --   ① 开盘啦链**每次只拿到 3,000 行**(tushare `kpl_concept_cons` 单次硬顶,而
    --      `full_market_by_date` 分支当时无分页)—— 真实全量 13,463 行 / 249 概念,
    --      **实到手 45 概念**;38 个采集日里 15 天恰好撞顶。
    --   ② 该链**隔日才有数据**:只有 21:30「新鲜度兜底」补它,而兜底判据是
    --      「落后 ≤1 交易日算新鲜」⇒ 补完当天次日即被判「不 stale」跳过,后天再补。
    --      实测近 33 个交易日**严格交替**,而日志每天照打「0 stale · 正常日已补齐」。
    --   ③ 后果可量化:`theme_keys` 覆盖 2,134 → **427** ⇒ theme_news 侧 t1 合格票
    --      2026-08-26/27/28 = **1 / 0 / 0**(正常 30-95 只/日)。
    --
    -- 换到同花顺的三个理由(不只是「更大」):
    --   · **口径统一**:轮动雷达 `sector_state.py` 早就在读这两张表 ⇒ 换完之后
    --     「雷达用同花顺、t1 用开盘啦」这个系统内部两套题材语言的分裂消失。
    --   · **量**:`type='N'`(概念/题材)407 概念 / 5,827 只 vs 实到手的 45 概念。
    --   · **节奏**:`ths_concept_member` 每交易日 17:10 由 iFinD 问财整类快照替换(DEC-230 D3 ·
    --     一次全市场、无分页上限)⇒ 结构上不会被截断,退出板块的票当天就不在表里。
    --
    -- ⚠️ `type` 必须过滤:该表同时装着同花顺概念(N)与同花顺行业(I · 二级 881 / 三级 884)。
    --   只有 **N = 概念题材**(3D打印 / 6G概念 / AI PC / 2026中报预增)是我们要的;
    --   不过滤会把「半导体设备」「氮肥」这类行业分类当成题材去反查同题材成员。
    -- ⚠️ 该表是**快照**(无 trade_date · 全量覆盖写)⇒ 时点还原由 `t1_gene_daily`
    --   自己每日存一份负责,与原 kpl 路径的时点语义一致。
    SELECT m.code, jsonb_agg(DISTINCT i.name) AS themes
    FROM ths_concept_member m
    -- 🔴 2026-08-30 · `theme_class='industry'`(用户拍板(略)):
    --   `type='N'` 里混着 **24.4 pct 的成分关系不是产业题材** —— 标的池(融资融券 3,973 只
    --   = 全市场 71.6 pct / 深股通 / 沪深300样本股)· 财务状态(中报预增 / 高股息)·
    --   地域政策宽概念(国企改革 1,494 / 专精特新 1,325)。不滤 ⇒ **几乎任意两只流动性好的
    --   票都「共享题材」= 假共振**(现查宁德时代题材里就有「融资融券」「深股通」)。
    --   分类由 `concept_taxonomy` job 每日重算(判据是函数不是黑名单),vendor 原值 `type` 不动。
    --   ⚠️ 严格等于 `'industry'` 不写 COALESCE 兜底 —— 兜底会在归类 job 挂掉时
    --   **静默退回有 bug 的旧行为**;严格写法会让 theme_keys 掉到 0,那是看得见的。
    JOIN ths_concept_index i ON i.ts_code = m.concept_code
        AND i.type = 'N' AND i.theme_class = 'industry'
    WHERE i.name IS NOT NULL
    GROUP BY m.code
), dirs AS (
    SELECT ks->>'code' AS code,
           jsonb_agg(DISTINCT ('direction:' || direction_key)) AS dthemes
    FROM active_directions, jsonb_array_elements(key_stocks) ks
    WHERE status = 'active' AND COALESCE(ks->>'code', '') <> ''
    GROUP BY ks->>'code'
), lim AS (
    -- 🔴 **DEC-208 · 游资拉板基因(半年窗 · 客观记录零判断)**
    --
    -- 判据来源 = 用户 2026-08-31 的画像原文:「小市值 · 筹码结构干净 · 上方压力位小 ·
    -- 当前热门题材 · **有游资点火拉涨停基因**」。前四条本表已有原料
    -- (`circ_mv_yi` 新增 / `chip_range_pct` + `winner_rate` 已有[上方压力 = 100−winner_rate,
    -- **不另建列**,见 0204] / `theme_keys` 已有),缺的就是这一条。
    --
    -- ⚠️ **只放事实不算总分**(0162 原则原样继承):`limit_n`(涨停次数)、`max_boards`(最高连板)、
    --   `first_seal_hhmm_median`(首封时刻中位 · 越早越强)、`open_times_median`(开板次数中位 ·
    --   越少越硬)—— 哪个组合算「有基因」是**判断,归研判场**,机器不打分。
    -- ⚠️ 窗口 180 自然日:半年是游资风格的合理记忆长度;更短会把「只在某一波炒过」的票漏掉,
    --   更长会把两年前的旧故事当成当前基因。**这个数改了要记口径变更日期**(#180 教训)。
    SELECT code,
           count(*)                                          AS limit_n,
           -- 🔴 连板数 = `limit_times`(值域 1~14 · 中位 1),**不是 `up_stat`**。
           --    `up_stat` 是 "N/T" 形态(T 天内 N 次涨停,如 `3/6`)⇒ 去掉斜杠拼成整数
           --    会得到「36 板」这种荒谬值。首版真这么写了,靠真跑一眼看出来的
           --    (「最高 1223 板」)—— **判据跑通了不等于判据是对的**(铁律 43)。
           max(limit_times)                                   AS max_boards,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY fd_amount)   AS seal_amt_med,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY open_times)  AS open_times_med,
           -- ⚠️ `first_time` 真实存的是 **HHMMSS 无分隔字符串**,且 10 点前只有 5 位
           --    (真值样例 `93633` = 09:36:33)⇒ 直接 `::time` 抛 InvalidDatetimeFormat。
           --    ⇒ 左补零到 6 位再按 HH24MISS 解析;取秒数中位后还原成 HH:MM。
           to_char(
               make_time(0, 0, 0) + make_interval(
                   secs => percentile_cont(0.5) WITHIN GROUP (
                       ORDER BY EXTRACT(EPOCH FROM to_timestamp(lpad(first_time, 6, '0'),
                                                                'HH24MISS')::time)
                   )
               ), 'HH24:MI'
           )                                                  AS first_seal_hhmm
    FROM limit_list_daily
    WHERE limit_status = 'U'
      AND trade_date BETWEEN %(td)s - INTERVAL '180 days' AND %(td)s
      -- 只收纯数字 5-6 位的行 —— 其余形态如实排除(**不猜**),它们只影响首封时刻这一格
      AND first_time ~ '^[0-9]{5,6}$'
    GROUP BY code
), lhb AS (
    -- 龙虎榜出现次数(同窗)· 席位身份的判读归庭,这里只报「上过几次榜」
    SELECT code, count(DISTINCT trade_date) AS lhb_n
    FROM lhb_list
    WHERE trade_date BETWEEN %(td)s - INTERVAL '180 days' AND %(td)s
    GROUP BY code
)
INSERT INTO t1_gene_daily (
    trade_date, code, name, mcap_yi, circ_mv_yi, turnover_rate, chip_range_pct, winner_rate,
    chip_as_of, holders_chg_pct, seal_cost_yi, hot_money_gene, negative_flags, theme_keys,
    gene_note
)
SELECT
    %(td)s, db.code, s.name, db.total_mv_yi, db.circ_mv_yi, db.turnover_rate,
    chip.chip_range_pct, chip.winner_rate, chip.chip_as_of, sh_trend.holders_chg_pct,
    -- 实测封板成本(亿):`fd_amount` 单位是元 ⇒ ÷1e8。**无涨停史 ⇒ NULL 不猜**
    -- (「没被拉过板」与「拉板要花多少钱」是两件事,给估算值会让它们看起来一样)。
    ROUND((lim.seal_amt_med / 1e8)::numeric, 3),
    -- 三态:有涨停史 ⇒ 事实包;查过无记录 ⇒ `{}`;上游整源缺 ⇒ 由 job 侧留 NULL
    CASE WHEN lim.code IS NULL AND lhb.code IS NULL THEN '{}'::jsonb
         ELSE jsonb_strip_nulls(jsonb_build_object(
             'limit_n', lim.limit_n,
             'max_boards', lim.max_boards,
             'first_seal_hhmm_median', lim.first_seal_hhmm,
             'open_times_median', ROUND(lim.open_times_med::numeric, 1),
             'lhb_n', lhb.lhb_n
         ))
    END,
    jsonb_build_object(
        'is_st', (s.name LIKE 'ST%%' OR s.name LIKE '*ST%%'),
        'delist_risk', (s.name LIKE '退%%' OR s.name LIKE '%%退'
                        OR s.delist_date IS NOT NULL),
        'pledge_high', COALESCE(pledge.pledge_ratio >= 50, false),
        'major_violation', NULL
    ),
    CASE WHEN kpl.themes IS NULL AND dirs.dthemes IS NULL THEN NULL
         ELSE COALESCE(kpl.themes, '[]'::jsonb) || COALESCE(dirs.dthemes, '[]'::jsonb)
    END,
    %(note)s
FROM daily_basic_daily db
LEFT JOIN stocks s ON s.code = db.code
LEFT JOIN chip ON chip.code = db.code
LEFT JOIN sh_trend ON sh_trend.code = db.code
LEFT JOIN pledge ON pledge.code = db.code
LEFT JOIN kpl ON kpl.code = db.code
LEFT JOIN dirs ON dirs.code = db.code
LEFT JOIN lim ON lim.code = db.code
LEFT JOIN lhb ON lhb.code = db.code
WHERE db.trade_date = %(td)s
ON CONFLICT (trade_date, code) DO UPDATE SET
    name = EXCLUDED.name,
    mcap_yi = EXCLUDED.mcap_yi,
    circ_mv_yi = EXCLUDED.circ_mv_yi,
    turnover_rate = EXCLUDED.turnover_rate,
    chip_range_pct = EXCLUDED.chip_range_pct,
    winner_rate = EXCLUDED.winner_rate,
    chip_as_of = EXCLUDED.chip_as_of,
    holders_chg_pct = EXCLUDED.holders_chg_pct,
    seal_cost_yi = EXCLUDED.seal_cost_yi,
    hot_money_gene = EXCLUDED.hot_money_gene,
    negative_flags = EXCLUDED.negative_flags,
    theme_keys = EXCLUDED.theme_keys,
    gene_note = EXCLUDED.gene_note,
    computed_at = NOW()
""".replace("__CHIP_RANGE__", CHIP_RANGE_PCT_SQL).replace(
    "__HOLDERS_TREND__", holders_trend_sql(date_param="td", codes_param=None)
)


def upsert_t1_gene_for_date(conn: Any, trade_date: _dt.date) -> int:
    """全市场基因表 UPSERT(幂等 · 重跑刷新)· 返写入行数"""
    # ⚠️ 口径变更必须写进**行里**,不能只写进代码注释(pending_work#180 教训:
    #    「改了算法之后,历史复算会用**新公式**而非当时决策真看到的值 ⇒ 改算法时要记
    #     一笔口径变更日期」)。`theme_keys` 的源 2026-08-29 由开盘啦换成同花顺 ⇒
    #    **该日之前的 theme_keys 与之后不同源**,回补过的历史日也带的是新源快照。
    #    ⇒ 任何拿 theme_keys 做回测/分层的人,必须能从行里自己看出这条分界。
    note = (
        "口径:**chip=(95−5)÷50 分位宽 + 获利盘(tushare cyq_perf · ≤10d 最新 · 2026-11 换源起;此前=iFinD 问财 90%区间宽/区间中点 + 收盘获利 · 两套模型不可跨分界比)** · "
        "**股东=户数趋势 · 基档=间隔≥30天里离60天最近一档(2026-09-17 起 · 此前=最近两期单步差)** · "
        "质押=周频最新"
        "(不在表=无质押) · **题材=同花顺概念 type='N'(2026-08-29 起 · 原开盘啦 kpl)**"
        " · major_violation 无数据源恒 null"
        # 🔴 DEC-208(2026-08-31)· 游资载体三列的口径必须写进**行里**不能只写注释
        #    (#180 教训:改算法后历史复算会用新公式,得能从行自己看出分界)
        " · **circ_mv_yi/seal_cost_yi/hot_money_gene 自 2026-08-31 起(DEC-208)**:"
        "封板成本=近 180 天涨停日 fd_amount 中位(元→亿 · 无涨停史=NULL 不猜) · "
        "拉板基因=同窗 limit_n/max_boards/首封时刻中位/开板次数中位/lhb_n(**只放事实不算总分**) · "
        "上方压力**不建列**:≡ 100−winner_rate 纯派生(0204 撤 overhead_supply_pct)"
    )
    with _cur(conn) as cur:
        cur.execute(_GENE_UPSERT_SQL, {"td": trade_date, "note": note})
        return int(cur.rowcount or 0)


def _cur(conn: Any) -> Any:
    """接受 Connection 或 Cursor,统一给出一个可 `.execute` 的游标(ISSUE-0821IG 治本).

    ## 为什么需要它

    `evidence_pack_render.render_pack_file` 手上是 **cursor**
    (`with db_session() as conn, conn.cursor() as cur:` → `build_shortlist(cur, t)`),
    而本模块两个读口原来直接写 `conn.cursor(row_factory=dict_row)`
    ⇒ 传进来的是 Cursor 时抛 `AttributeError: 'Cursor' object has no attribute 'cursor'`。

    🔴 **后果不是「少一列」,是 t1 轨每天丢掉自己的 F0 入口**:
    第九源(点火席)整源降级退回八源,附表渲染成
    「⚠️ 点火席读取失败 —— **不是「今日无点火」**」。
    现查 `logs/fetch-*.log`:08-21 / 08-23 / 08-24 / 08-25 / 08-27 / **08-28** 逐日复发,
    即**自 DEC-199 上线起就没成功过一次**。

    ⚠️ 判据也曾被写窄:第一版 verify 写「`t1_qualifier_daily` 近 5 日有行」——
    上游一直有 466 行,于是它把一个仍在发作的问题报成「疑似已修」。
    判据已改为扫渲染产物本身(`absent: 点火席读取失败 @ …`)。

    口径安全:`db_session` 的 pool 已 `row_factory=dict_row`(`src/db/pool.py:85`),
    转手过来的 cursor 天然是 dict 行 ⇒ 不需要也不应该再包一层。
    """
    return conn.cursor(row_factory=dict_row) if hasattr(conn, "cursor") else _NullCtx(conn)


class _NullCtx:
    """把一个已存在的 cursor 包成 `with` 可用的对象(不接管它的生命周期)。"""

    def __init__(self, cur: Any) -> None:
        self._cur = cur

    def __enter__(self) -> Any:
        return self._cur

    def __exit__(self, *exc: Any) -> None:
        return None  # 不吞异常,也不关闭别人的 cursor


def read_gene_rows(conn: Any, codes: list[str], trade_date: _dt.date) -> dict[str, dict[str, Any]]:
    """各票 ≤trade_date 最新基因行(盘中点火时今日行还没灌 ⇒ 天然取 T-1,gene_date 如实记)"""
    if not codes:
        return {}
    with _cur(conn) as cur:
        cur.execute(
            """
            SELECT DISTINCT ON (code) code, trade_date, name, mcap_yi, turnover_rate,
                   chip_range_pct, winner_rate, holders_chg_pct, negative_flags, theme_keys
            FROM t1_gene_daily
            WHERE code = ANY(%(codes)s) AND trade_date <= %(td)s
            ORDER BY code, trade_date DESC
            """,
            {"codes": codes, "td": trade_date},
        )
        return {str(r["code"]): dict(r) for r in cur.fetchall()}


def negative_pass_of(gene_row: dict[str, Any] | None) -> bool:
    """负面清单干净判定:gene 行存在且 negative_flags 无 true 命中(null=无数据源,不挡)"""
    if not gene_row:
        return False
    flags = gene_row.get("negative_flags") or {}
    if not isinstance(flags, dict):
        return False
    return not any(v is True for v in flags.values())


# ── 2. 资格单合成(双源点火)──────────────────────────────────────────


_SQL_SEAL_RATIO = """
SELECT code, fd_amount, float_mv FROM limit_list_daily
WHERE trade_date = %(d)s AND limit_status = 'U' AND fd_amount IS NOT NULL AND float_mv > 0
"""


def _seal_ratio_map(conn: Any, trade_date: _dt.date) -> dict[str, float]:
    """当日涨停票 封单比 = 封单额 ÷ 流通市值(`limit_list_daily` · iFinD 问财单写)· 读失败返 {} 留痕(`#730`)."""
    try:
        with _cur(conn) as cur:
            cur.execute(_SQL_SEAL_RATIO, {"d": trade_date})
            rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"t1_fast_lane · 封单比读取失败(该格留 NULL)· {type(e).__name__}: {e!s:.100}"
        )
        return {}
    out: dict[str, float] = {}
    for r in rows:
        d = r if isinstance(r, dict) else dict(r)
        try:
            fd, fmv = float(d["fd_amount"]), float(d["float_mv"])
        except (TypeError, ValueError, KeyError):
            continue
        if fmv > 0:
            out[str(d["code"])] = round(fd / fmv, 6)
    return out


def _board_map(conn: Any, trade_date: _dt.date) -> dict[str, dict[str, Any]]:
    """当日最新涨停池槽 → {code: {boards, first_limit_time}}(ladder_2plus ∪ leaders_top10)"""
    with _cur(conn) as cur:
        cur.execute(
            "SELECT analysis_layer FROM intraday_analysis "
            "WHERE date = %(d)s AND task_id = 'fetch_limit_up_15min' "
            "ORDER BY created_at DESC LIMIT 1",
            {"d": trade_date},
        )
        row = cur.fetchone()
    lay = (row or {}).get("analysis_layer") or {}
    out: dict[str, dict[str, Any]] = {}
    for src in ("leaders_top10", "ladder_2plus"):  # ladder 靠后 = 同码时以真梯队为准
        items = lay.get(src)
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            code = str(it.get("code") or "").strip()
            if not code:
                continue
            try:
                boards = int(it.get("consecutive_boards") or 0)
            except (TypeError, ValueError):
                boards = 0
            out[code] = {
                "boards": boards or None,
                "first_limit_time": str(it.get("first_limit_time") or "") or None,
                "name": str(it.get("name") or "") or None,
            }
    return out


def _price_side_candidates(
    conn: Any, trade_date: _dt.date, board_map: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """价格侧:event_inbox 当日 sector_spike → ladder 直入;limit_wave → 真梯队成员"""
    with _cur(conn) as cur:
        cur.execute(
            "SELECT code, payload FROM event_inbox "
            "WHERE trade_date = %(d)s AND event_type = 'sector_spike'",
            {"d": trade_date},
        )
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    wave_seen = False
    for r in rows:
        payload = r.get("payload") or {}
        kind = str(payload.get("kind") or "")
        if kind == "ladder_leader" and r.get("code"):
            code = str(r["code"])
            out.append(
                {
                    "code": code,
                    "ignition_kind": "ladder",
                    "boards": payload.get("boards"),
                    "first_limit_time": payload.get("first_limit_time") or None,
                }
            )
        elif kind == "limit_wave":
            wave_seen = True
    if wave_seen:
        # 涨停潮成员 = 当日真梯队(ladder_2plus · 有界 ≤30)—— 潮是市场级事件无 code,
        # 成员从梯队取:潮里有板数结构的票才是可判读的「潮成员」(首板噪声不进)
        for code, info in board_map.items():
            if info.get("boards"):
                out.append(
                    {
                        "code": code,
                        "ignition_kind": "limit_wave",
                        "boards": info["boards"],
                        "first_limit_time": info.get("first_limit_time"),
                    }
                )
    return out


def surge_candidate_ok(*, price: float | None, ma20: float | None, limit_up_today: bool) -> bool:
    """强候选今日是否仍合资格(纯函数 · DEC-237 ②):有价 ∧ 有 MA20 ∧ 价 ≥ MA20 ∧ 今日未涨停(涨停了归 limit_wave / ladder)."""
    if price is None or ma20 is None:
        return False
    return (not limit_up_today) and float(price) >= float(ma20)


def _live_quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    """盘中缺读数表价 / 收盘价时的兜底:iFinD 实时批量行情 `{code: {"price", "limit_up"}}` · 失败返 {}(只 warning · 不阻断).

    09-24 生产首跑实证(DEC-237 ② 收尾):`intraday_readings_5min` 当日只覆盖 11 个码(它记的是持仓 / 候选池
    / 在途腿,不是全市场),`daily_quotes` 当日行 15:30 才有 ⇒ 哨兵 09:00~14:55 每 5 分钟物化时,
    46 个昨日强候选**全部无价**,第五点火源盘中恒 0 行 —— 两槽 §4 ① 又回到「候选面物理不可产」。
    走扳机同一条取数路(`ifind_realtime.quotes` · 行情池 · 用户 2026-08-29(略)),
    涨停判据用交易所涨停价(`limit_state`),不用「涨幅 ≥ 9.95%」。
    """
    if not codes:
        return {}
    try:
        from src.fetch.ifind_realtime import limit_state, quotes

        got = quotes(codes)
    except Exception as e:  # noqa: BLE001 · 实时价取失败 ⇒ 这些码本轮不判(下一轮重取),其余来源照常
        logger.warning(f"t1_qualifier · 强候选实时价取失败 · {type(e).__name__}: {e!s:.120}")
        return {}
    out: dict[str, dict[str, Any]] = {}
    for code, q in got.items():
        p = q.get("price")
        if p is None or float(p) <= 0:
            continue
        out[str(code)] = {"price": float(p), "limit_up": limit_state(q) == "up_sealed"}
    return out


def pick_surge_members(
    raw: list[dict[str, Any]], homes: dict[str, str | None]
) -> dict[str, dict[str, Any]]:
    """强候选行 → {码: {cluster_key, prev_pct}}(纯函数)· 🔴 DEC-306 一票一源(N-10-27 研判场未完成清单 · XXXXXX).

    强候选是按**概念成员**挑的(`market_mainline_daily.select_surge`),一只票可在几行里各出现一次。
    归属已认到某条线(`homes[码]` 非空 · 含研判场 / 执行官裁定)⇒ 只认那条线那一行;它不在任何一行的强候选里 ⇒ 不入格
    (归「游戏」的票不能借「机器人」的强候选进资格单)· 认不出(未涨停的票多半没说法)⇒ 照旧取首见那一行。
    """
    out: dict[str, dict[str, Any]] = {}
    for r in raw:
        e = r.get("member") or {}
        code = str(e.get("code") if isinstance(e, dict) else e or "")
        ck = str(r.get("cluster_key") or "")
        if not code:
            continue
        home = homes.get(code)
        if home and home != ck:
            continue
        if code not in out:
            out[code] = {
                "cluster_key": ck,
                "prev_pct": (e.get("pct") if isinstance(e, dict) else None),
            }
    return out


def _surge_home_keys(
    conn: Any, trade_date: _dt.date, raw: list[dict[str, Any]]
) -> dict[str, str | None]:
    """昨日主线页强候选的归属线键(`home_line.load_homes` · 读不到返 {} ⇒ 照旧按页行认 · warning 留痕)."""
    codes = {
        str(e.get("code") if isinstance(e, dict) else e or "")
        for e in (r.get("member") or {} for r in raw)
    } - {""}
    if not codes:
        return {}
    try:
        from src.fetch.home_line import LINE_ROW_COLUMNS, load_homes

        with _cur(conn) as cur:
            cur.execute(
                f"SELECT trade_date, {LINE_ROW_COLUMNS} FROM market_mainline_daily "
                "WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date < %(td)s)",
                {"td": trade_date},
            )
            rows = [dict(r) for r in cur.fetchall()]
        if not rows:
            return {}
        homes = load_homes(conn, rows, codes, rows[0]["trade_date"])
        return {c: h.cluster_key for c, h in homes.items()}
    except Exception as e:  # noqa: BLE001 · 认线失败只少一道归属核,不挡资格单
        logger.warning(f"t1_qualifier · 强候选认线失败(按页行认)· {type(e).__name__}: {e!s:.120}")
        return {}


def _mainline_surge_candidates(
    conn: Any, trade_date: _dt.date, board_map: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """第五点火源:昨日主线页 surge_codes ∩ 今日价 ≥ MA20 ∧ 未涨停(DEC-237 ②).

    今日价三级取:读数表最新一根 → 当日收盘(15:35 终版)→ **iFinD 实时**(盘中前两者都缺时 · `_live_quotes`);
    三级都缺的码如实不入格(不拿昨日收盘冒充 —— 读到旧的不报错,是铁律 43.1 那种最毒的失效)。
    """
    with _cur(conn) as cur:
        cur.execute(
            """
            WITH prev AS (SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date < %(td)s)
            SELECT m.cluster_key, e AS member
            FROM market_mainline_daily m, prev, jsonb_array_elements(COALESCE(m.surge_codes, '[]'::jsonb)) e
            WHERE m.trade_date = prev.d
            """,
            {"td": trade_date},
        )
        raw = [dict(r) for r in cur.fetchall()]
    homes = _surge_home_keys(conn, trade_date, raw)
    members = pick_surge_members(raw, homes)
    if not members:
        return []
    codes = sorted(members)
    with _cur(conn) as cur:
        # 今日价:盘中读数表最新一根;15:35 终版或读数表缺时退回当日收盘
        cur.execute(
            """
            SELECT code, price FROM (
              SELECT code, price, row_number() OVER (PARTITION BY code ORDER BY ts DESC) rn
              FROM intraday_readings_5min WHERE trade_date = %(td)s AND code = ANY(%(codes)s) AND price IS NOT NULL
            ) x WHERE rn = 1
            """,
            {"td": trade_date, "codes": codes},
        )
        price = {str(r["code"]): float(r["price"]) for r in cur.fetchall()}
        cur.execute(
            "SELECT code, close FROM daily_quotes WHERE trade_date = %(td)s AND code = ANY(%(codes)s) AND close IS NOT NULL",
            {"td": trade_date, "codes": codes},
        )
        for r in cur.fetchall():
            price.setdefault(str(r["code"]), float(r["close"]))
        n_table = len(price)
        cur.execute(
            """
            SELECT code, avg(close) AS ma20 FROM (
              SELECT code, close, row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
              FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date < %(td)s AND close IS NOT NULL
            ) x WHERE rn <= 20 GROUP BY code HAVING count(*) >= 15
            """,
            {"td": trade_date, "codes": codes},
        )
        ma20 = {str(r["code"]): float(r["ma20"]) for r in cur.fetchall()}
    # 第三级:盘中缺价的码走 iFinD 实时(只取缺的那些 · 15:35 终版收盘齐全时零调用)
    live = _live_quotes([c for c in codes if c not in price])
    live_limit_up: set[str] = set()
    for code, q in live.items():
        price.setdefault(code, q["price"])
        if q.get("limit_up"):
            live_limit_up.add(code)
    logger.info(
        f"t1_qualifier · 强候选 {len(codes)} · 表价 {n_table} · 实时价 {len(live)} · 无价 {len(codes) - len(price)}"
    )
    out: list[dict[str, Any]] = []
    for code in codes:
        if surge_candidate_ok(
            price=price.get(code),
            ma20=ma20.get(code),
            limit_up_today=code in board_map or code in live_limit_up,
        ):
            out.append(
                {
                    "code": code,
                    "ignition_kind": SURGE_KIND,
                    "boards": None,
                    "first_limit_time": None,
                    "theme_key": members[code]["cluster_key"] or None,
                }
            )
    return out


def pick_theme_key(gene_themes: Any, theme_limit_n: dict[str, int]) -> str | None:
    """价格侧点火票的主题材(纯函数 · `#709` ③):基因 theme_keys 里**今日涨停成员最多**的那个;平手取基因序首个;基因无题材 ⇒ None."""
    themes = [t for t in (gene_themes or []) if isinstance(t, str) and t]
    if not themes:
        return None
    best, best_n = themes[0], -1
    for t in themes:
        n = int(theme_limit_n.get(t, 0))
        if n > best_n:
            best, best_n = t, n
    return best


def _news_side_candidates(
    conn: Any, trade_date: _dt.date, gene_lookup_date: _dt.date
) -> list[dict[str, Any]]:
    """新闻侧:catalyst feed high-tier 有码直入 + theme_keys 反查同题材成员(PLAN §4.2b)"""
    with _cur(conn) as cur:
        cur.execute(
            "SELECT data_layer, analysis_layer FROM intraday_analysis "
            "WHERE date = %(d)s AND task_id = 'intraday_catalyst_feed' "
            "ORDER BY created_at DESC",
            {"d": trade_date},
        )
        rows = [dict(r) for r in cur.fetchall()]
    high_codes: set[str] = set()
    kw_by_code: dict[str, list[str]] = {}
    for r in rows:
        lay = r.get("analysis_layer") or {}
        for c in lay.get("high_tier_codes") or []:
            if c:
                high_codes.add(str(c))
        for cat in (r.get("data_layer") or {}).get("catalysts") or []:
            if not isinstance(cat, dict):
                continue
            c = str(cat.get("code") or "")
            if c and str(cat.get("tier") or "") == "high" and c not in kw_by_code:
                kws = [str(k) for k in (cat.get("keywords") or [])][:5]
                kw_by_code[c] = kws
    if not high_codes:
        return []
    out: list[dict[str, Any]] = [
        {
            "code": c,
            "ignition_kind": "catalyst_direct",
            "theme_key": None,
            "catalyst_keywords": kw_by_code.get(c) or None,
        }
        for c in sorted(high_codes)
    ]
    # theme_keys 反查:催化码的题材 → 同题材成员(题材内谁最适合被炒 = 庭按基因事实判)
    genes = read_gene_rows(conn, sorted(high_codes), gene_lookup_date)
    themes: set[str] = set()
    for g in genes.values():
        for t in g.get("theme_keys") or []:
            if isinstance(t, str) and t:
                themes.add(t)
    for theme in sorted(themes):
        with _cur(conn) as cur:
            cur.execute(
                """
                SELECT DISTINCT ON (code) code, trade_date
                FROM t1_gene_daily
                WHERE theme_keys @> %(theme)s AND trade_date <= %(td)s
                  AND trade_date >= %(lo)s
                ORDER BY code, trade_date DESC
                """,
                # 🔴 2026-10-09(长假普查 A2):下沿原是 `td − 5 自然日` ⇒ 国庆后首日基因行停在 09-30、成员一个都取不到
                #    (10-08 theme_news 资格行 0 · 平日 3,530~4,358)· 改交易日回看下沿(平常周与原口径相同)
                {
                    "theme": Jsonb([theme]),
                    "td": gene_lookup_date,
                    "lo": lookback_floor(gene_lookup_date, 5),
                },
            )
            members = [str(r["code"]) for r in cur.fetchall()]
        if len(members) > THEME_FANOUT_CAP:
            logger.info(
                f"t1_qualifier · 题材「{theme}」成员 {len(members)} > {THEME_FANOUT_CAP} 上限,"
                f"概念过宽指向性差 · 跳过反查(DEC-199 机械边界)"
            )
            continue
        for m in members:
            if m in high_codes:
                continue  # 催化码自己已 catalyst_direct
            out.append(
                {
                    "code": m,
                    "ignition_kind": "theme_news",
                    "theme_key": theme,
                    "catalyst_keywords": None,
                }
            )
    return out


_QUALIFIER_UPSERT_SQL = """
INSERT INTO t1_qualifier_daily (
    trade_date, code, ignition_kind, name, boards, first_limit_time, seal_ratio,
    theme_key, catalyst_keywords, gene_date, phase_rt, negative_pass, qualified
) VALUES (
    %(trade_date)s, %(code)s, %(ignition_kind)s, %(name)s, %(boards)s,
    %(first_limit_time)s, %(seal_ratio)s, %(theme_key)s, %(catalyst_keywords)s,
    %(gene_date)s, %(phase_rt)s, %(negative_pass)s, %(qualified)s
)
ON CONFLICT (trade_date, code, ignition_kind) DO UPDATE SET
    name = COALESCE(EXCLUDED.name, t1_qualifier_daily.name),
    boards = COALESCE(EXCLUDED.boards, t1_qualifier_daily.boards),
    first_limit_time = COALESCE(EXCLUDED.first_limit_time, t1_qualifier_daily.first_limit_time),
    seal_ratio = COALESCE(EXCLUDED.seal_ratio, t1_qualifier_daily.seal_ratio),
    theme_key = COALESCE(EXCLUDED.theme_key, t1_qualifier_daily.theme_key),
    catalyst_keywords = COALESCE(EXCLUDED.catalyst_keywords, t1_qualifier_daily.catalyst_keywords),
    gene_date = EXCLUDED.gene_date,
    phase_rt = COALESCE(EXCLUDED.phase_rt, t1_qualifier_daily.phase_rt),
    negative_pass = EXCLUDED.negative_pass,
    qualified = EXCLUDED.qualified,
    computed_at = NOW()
"""


def materialize_t1_qualifier(conn: Any, trade_date: _dt.date) -> dict[str, int]:
    """双源点火 → 资格单(幂等全量重合成 UPSERT · 事件哨兵每 5min 调 + 15:35 终版)

    qualified = negative_pass AND gene 行存在(PLAN「数据齐全」= 基因事实可查;
    seal_ratio 等判断素材缺不挡资格)。gene 行不存在 ⇒ 两者都 False(诚实不给资格)。

    🔴 theme_news 成员额外要**当日资金共振**才 qualified(DEC-199 上线日实测定标:
    纯 negative_pass 语义下 08-20 补跑 qualified=1341 只/日 —— 催化码的全部 kpl 概念
    成员都拿到 t1 开仓资格,「资格 = 稀缺」被冲稀成筛子)。共振 = 成员自身在当日
    涨停池,或该题材当日涨停成员 ≥2 —— 「新闻出现→资金冲向该题材」里**资金冲没冲
    是可观察事实**:共振前是观察名单(行照写 · negative_pass 如实 · 附表可见,庭可
    ad-hoc 深究),共振后才开 t1 资格。t1 是短线弹性轨:资金没动的题材成员今天就开
    t1 仓 = 那是埋伏,归 core/swing 门槛,不归 t1。direct 三源(ladder/limit_wave/
    catalyst_direct)不受此门 —— 它们本身就是资金/新闻的直接点火对象。
    """
    board_map = _board_map(conn, trade_date)
    seal_map = _seal_ratio_map(conn, trade_date)
    candidates = _price_side_candidates(conn, trade_date, board_map)
    candidates += _news_side_candidates(conn, trade_date, trade_date)
    # DEC-237 ②:第五点火源(昨日强候选 · 今日仍在 MA20 上且未涨停)· 读取失败只 warning(其余四源不受影响)
    try:
        candidates += _mainline_surge_candidates(conn, trade_date, board_map)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"t1_qualifier · 强候选(第五点火源)读取失败 · {type(e).__name__}: {e!s:.120}"
        )
    if not candidates:
        return {"candidates": 0, "written": 0, "qualified": 0}

    codes = sorted({str(c["code"]) for c in candidates})
    genes = read_gene_rows(conn, codes, trade_date)

    # theme_news 共振判定素材:各题材当日涨停成员数(board_map ∩ 该题材候选)。
    # ⚠️ 触发码(catalyst_direct)自身涨停也计入其题材(08-21 复核轮 MINOR-3):
    # 它是题材一员,「资金冲向该题材」的证据当然包括触发码自己在涨停池 —— 不计会让
    # 共振门比 docstring 字面(题材涨停成员≥2)更严。direct 码的题材从 gene.theme_keys 取。
    _limit_codes = set(board_map)
    _theme_limit_n: dict[str, int] = {}
    for c in candidates:
        code = str(c["code"])
        if code not in _limit_codes:
            continue
        kind = str(c["ignition_kind"])
        if kind == "theme_news":
            _tk = str(c.get("theme_key") or "?")
            _theme_limit_n[_tk] = _theme_limit_n.get(_tk, 0) + 1
        else:
            # catalyst_direct / ladder / limit_wave 都是真涨停成员,题材从各自基因取(`#709` ③ · 2026-09-21:
            # 原只计 catalyst_direct,梯队与潮成员的题材不入账 ⇒ 「资金冲向该题材」的计数系统性偏低)
            for t in (genes.get(code) or {}).get("theme_keys") or []:
                if isinstance(t, str) and t:
                    _theme_limit_n[t] = _theme_limit_n.get(t, 0) + 1
    # 🔴 `#709` ③(ICR 2026-09-20 现查):ladder / catalyst_direct / limit_wave 三类**真点火票**的 `theme_key`
    #    此前 100% 为 null(只有 theme_news 反查类带题材)⇒ 「点火题材聚类」这一源零发现价值,点火与题材断链。
    #    基因表里这三类 09-18 实测 218/220 只有 theme_keys ⇒ 在这里按「今日涨停成员最多的那个题材」定一个
    #    主题材写进 `theme_key`(纯函数 `pick_theme_key` · 平手取基因序首个)。资格判据一个字不动。
    for c in candidates:
        if c.get("theme_key") is None and str(c["ignition_kind"]) != "theme_news":
            c["theme_key"] = pick_theme_key(
                (genes.get(str(c["code"])) or {}).get("theme_keys"), _theme_limit_n
            )

    # 盘中相位粗估(rt 槽 · 无则 None —— rt job 未跑/未上线都如实留空)
    # 🔴 **相位到了这里之后做什么:只落 `t1_qualifier_daily.phase_rt` 一列供人读** ——
    #    它不参与 `qualified` 的任何一条判据(资格 = negative_pass ∧ theme_news 资金共振)。
    #    ⇒ 本处是 DEC-212 §1.5 / DEC-210 E-5 明令**保留**的那一类(显示与记录),
    #    一个字没撤。⚠️ 别把它接进 `qualified`:那就成了「相位当腿资格」,正是 E-5 撤的东西。
    phase_rt: str | None = None
    try:
        from src.db.sentiment_phase import query_latest_rt_coarse

        rt = query_latest_rt_coarse(trade_date)
        if rt:
            phase_rt = str(rt.get("rt_coarse") or "") or None
    except Exception as e:  # noqa: BLE001 · 相位缺位不阻断资格单
        logger.warning(f"t1_qualifier · rt 相位读取失败(留空)· {type(e).__name__}: {e}")

    written = 0
    qualified_n = 0
    with _cur(conn) as cur:
        for c in candidates:
            code = str(c["code"])
            gene = genes.get(code)
            npass = negative_pass_of(gene)
            qualified = npass  # gene 缺位时 negative_pass_of 已返 False
            if qualified and str(c["ignition_kind"]) == "theme_news":
                # 资金共振门(docstring「🔴 theme_news」段 · DEC-199)
                _resonance = (
                    code in _limit_codes
                    or _theme_limit_n.get(str(c.get("theme_key") or "?"), 0) >= 2
                )
                qualified = _resonance
            binfo = board_map.get(code) or {}
            cur.execute(
                _QUALIFIER_UPSERT_SQL,
                {
                    "trade_date": trade_date,
                    "code": code,
                    "ignition_kind": str(c["ignition_kind"]),
                    "name": (gene or {}).get("name") or binfo.get("name"),
                    "boards": c.get("boards") or binfo.get("boards"),
                    "first_limit_time": c.get("first_limit_time") or binfo.get("first_limit_time"),
                    "seal_ratio": seal_map.get(
                        code
                    ),  # `#730` · 封单额 ÷ 流通市值(limit_list_daily · 缺则 NULL 不猜)
                    "theme_key": c.get("theme_key"),
                    "catalyst_keywords": (
                        Jsonb(c["catalyst_keywords"]) if c.get("catalyst_keywords") else None
                    ),
                    "gene_date": (gene or {}).get("trade_date"),
                    "phase_rt": phase_rt,
                    "negative_pass": npass,
                    "qualified": qualified,
                },
            )
            written += 1
            qualified_n += 1 if qualified else 0
    return {"candidates": len(candidates), "written": written, "qualified": qualified_n}


# ── 3. 读口 ──────────────────────────────────────────────────────────


def read_t1_qualified(conn: Any, code: str, trade_date: _dt.date) -> bool | None:
    """闸门 18 t1 分流的唯一取数口(可被测试 patch)· None = 当日无点火行"""
    with _cur(conn) as cur:
        cur.execute(
            "SELECT bool_or(qualified) AS q FROM t1_qualifier_daily "
            "WHERE trade_date = %(td)s AND code = %(code)s",
            {"td": trade_date, "code": code},
        )
        row = cur.fetchone()
    if row is None or row.get("q") is None:
        return None
    return bool(row["q"])


def read_today_qualifier_rows(conn: Any, trade_date: _dt.date) -> list[dict[str, Any]]:
    """当日资格单全行(F0 点火席 / endgame·council 判读读口)· 按 kind 优先级 + 板数排"""
    with _cur(conn) as cur:
        cur.execute(
            """
            SELECT trade_date, code, ignition_kind, name, boards, first_limit_time,
                   seal_ratio, theme_key, catalyst_keywords, gene_date, phase_rt,
                   negative_pass, qualified
            FROM t1_qualifier_daily
            WHERE trade_date = %(td)s
            ORDER BY CASE ignition_kind
                       WHEN 'ladder' THEN 0 WHEN 'catalyst_direct' THEN 1
                       WHEN 'limit_wave' THEN 2 WHEN 'mainline_member_surge' THEN 3 ELSE 4 END,
                     boards DESC NULLS LAST, code
            """,
            {"td": trade_date},
        )
        return [dict(r) for r in cur.fetchall()]


__all__ = [
    "IGNITION_KINDS",
    "SURGE_KIND",
    "THEME_FANOUT_CAP",
    "surge_candidate_ok",
    "materialize_t1_qualifier",
    "negative_pass_of",
    "read_gene_rows",
    "read_t1_qualified",
    "read_today_qualifier_rows",
    "upsert_t1_gene_for_date",
]
