"""盘中机械事件哨兵(5 分钟 · 0-LLM · P0-4「22 小时盲区」修复 · 红线 8 安全)

⚠️ DEC-171 钦定(2026-08-01)· PROPOSAL §4.2 P0-4:砍 R123 后盘中重大事件由本 job 承接,
写 event_inbox + 推 C 类信息卡;14:00 endgame_plan 强制消化,20:30 研究会段0 读未消化行。

三类触发(P0-4 钦定)与首发范围(诚实降级声明):
① position_move / plan_move:持仓 ∪ 当日卖出预案票(W5j 起买入预案码摘掉 ⇒ 实际 = 持仓)盘中 |涨跌| ≥5%(iFinD 实时批量现价 · `market_fuse._fetch_quote_rows`)✅ 首发
② sector_spike:✅ 2026-08-20 首接(AUDIT-2026-08-20 执行卡静默审计 · 机会侧感知盲区治本)
   —— v0 用已落库的 `fetch_limit_up_15min` 数据(零新增拉取)做两个机械检测:
   `limit_wave` 涨停潮(45min 净增 ≥15 且总数 ≥30 · 市场级)+ `ladder_leader` 高标晋级
   (leaders_top10 内连板 ≥2 · `_LADDER_MIN_BOARDS` · 个股级)。⚠️ 原设计「板块 5 分钟涨幅分位 ≥97」仍未接
   (分位底座未积累);v0 只做告知面 + 进 event_inbox 交裁决庭,不产生任何买入判断。
③ cls_urgent:cls_telegraph 增量加急关键词命中 ✅ 首发
⑤ announcement:iFinD `report_query` 盘中 / 午间公告(DEC-264 G3 · 2026-10-03)· **每班(5 分钟)拉**(用户10-03:配额不是理由 · 原 15 分钟档)· 盯词命中进箱 · 其余只印进事实卡

去重:event_inbox 表达式唯一键(同日同类型同标的同方向一次)+ ON CONFLICT DO NOTHING,
5 分钟轮重复检测零重复写。卡失败不阻断落库(card_sent=false 留痕)。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from datetime import time as dtime
from typing import Any

from psycopg.rows import dict_row

from src.core.const_probe import probe_limit
from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.fetch.market_fuse import _fetch_quote_rows

logger = get_logger("fetch")

_MOVE_THRESHOLD_PCT = 5.0  # 持仓/预案票急动阈(P0-4 钦定 ±5%)
# cls 加急关键词(exclude 级事件词库子集 · 盘中即时性优先,全词库归研究会公告段)
_CLS_URGENT_KEYWORDS = (
    "立案",
    "调查",
    "留置",
    "逮捕",
    "停牌",
    "终止上市",
    "退市风险",
    "重大资产重组",
    "要约收购",
    "实际控制人变更",
    "业绩预告修正",
    "商誉减值",
    "对赌",
    "爆仓",
    "平仓",
    "违约",
    "债务逾期",
    # G-1(2026-08-21 · AUDIT-2026-08-21 §2):解禁公告 = 风险侧客观事实播报,与本表
    # 其余 17 词同语义层(「涨停」教训 #239 是催化词表混入事实播报 —— 方向相反不复发)
    "解禁",
)


def _watch_codes() -> set[str]:
    """监控集 = active 持仓 ∪ 当日活跃的**卖出**预案票(卖出侧预案要求该票仍在持仓)

    🪦 W5j(2026-11-23 · 重大修复「夜里不再出买单」):买入预案码那一半摘掉 —— 下面「反向面」那段说的
    「买入侧预案挂在无持仓票上是正常且必要的」随夜里买单退场不再成立(研究票观察腿不经 `trade_plans`,不受影响);
    卖出侧预案又要求仍持仓 ⇒ 监控集实际 = 持仓,`plan_move` 不再产生(事件类与渲染分支照留,历史行照读)。

    ⚠️ DEC-173 批4 E 组(2026-08-08)· ISS-A 归因订正 —— **台账写的原因不成立**:
    本函数不是一张存下来的「白名单」,是每轮实时查 —— 持仓那一半**本来就随清仓同步**。
    真因在**预案那一半**:
      - XXXXXX `0a18fe28` reduce 卡在 `triggered`(仓 08-06 15:48 已清)→ 该票永远留在监控集
        (08-07 14:05 事件 738 即此)· 这是 E1 的下游症状,不是独立故障;
      - XXXXXX `a6afa7ad` sell 仍 `armed`(仓 08-06 15:49 已清)。
    ⇒ 卖出侧预案的前提就是「有仓」,仓没了它客观不可执行,不该再拉动监控。

    🔴 **反向面(照台账「清仓即从哨兵名单划掉」原文修必踩)**:买入侧预案挂在无持仓票上是
    **正常且必要**的 —— XXXXXX 早在 06-30 清仓,现在挂着 executable 进场腿 #1317(below N);
    XXXXXX 同理。一刀切会把这两票的买入侧监控一起砍掉 = 直接漏机会
    (载体不静默 · 买点与卖点同为机会 · 哲学 7)。所以这里只收窄卖出侧,买入侧一个字不动。
    """
    with db_session() as conn:
        with conn.execute("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL") as cur:
            holding = {str(r["code"]) for r in cur.fetchall()}
        with conn.execute(
            "SELECT DISTINCT tp.code FROM trade_plans tp "
            "WHERE tp.status IN ('provisional','born','armed','triggered','partial') AND tp.expiry >= %s "
            "  AND tp.side IN ('sell','reduce') "
            "  AND EXISTS (SELECT 1 FROM holdings h "
            "              WHERE h.code = tp.code AND h.closed_at IS NULL)",
            (today_cn(),),
        ) as cur:
            plans = {str(r["code"]) for r in cur.fetchall()}
    return holding | plans


def _news_scope_codes() -> set[str]:
    """**消息面**的覆盖范围 = `_watch_codes()` ∪ 候选池 active ∪ 方向地图 key_stocks.

    ⚠️用户2026-08-16 拍板:(略)。

    ## 为什么单独一个函数,而不是把 `_watch_codes()` 直接放宽

    `_watch_codes()` 同时喂两个消费方,它们对「范围」的容忍度**完全相反**:

    - `_scan_moves`(价格异动)→ 写 `event_inbox` → **endgame_plan spec 强制消化**。
      对一只我们既没持仓、也没挂预案的票报「盘中急动」,产生的是一条**必须被裁定的噪声**
      (2026-08-03 已实证过一次:假 position_move 进 inbox 后被当真实急动裁)。
    - `_scan_cls_urgent`(利空关键词)→ 告知面。候选池里的票爆出「立案/爆仓/债务逾期」,
      **我们本来就该知道** —— 那正是「漏机会/漏风险比骚扰严重」的那一侧。

    ⇒ 放宽 `_watch_codes()` 会把两者一起放宽,**把告知面的收益和否决面的噪声绑在一起**。
    故只给消息扫描单开一个更宽的范围,价格异动那条一个字不动。

    ## 范围为什么是这三块

    持仓/预案(已有)+ 候选池(我们判定过「值得研究」)+ key_stocks(方向地图点名的龙头
    —— 它出事直接改方向判断,而它**未必在候选池里**)。
    """
    codes = _watch_codes()
    with db_session() as conn:
        with conn.execute("SELECT code FROM candidate_pool WHERE removed_at IS NULL") as cur:
            codes |= {str(r["code"]) for r in cur.fetchall()}
        # key_stocks 是 jsonb 数组(元素含 code/name/link_role)· 只取 active 方向
        with conn.execute(
            "SELECT jsonb_array_elements(key_stocks) ->> 'code' AS code "
            "FROM active_directions WHERE status = 'active' AND key_stocks IS NOT NULL"
        ) as cur:
            codes |= {str(r["code"]) for r in cur.fetchall() if r["code"]}
    return codes


def _insert_event(
    conn: Any,
    *,
    event_type: str,
    code: str | None,
    sector: str | None,
    direction: str,
    payload: dict[str, Any],
) -> int | None:
    """写 event_inbox(去重 ON CONFLICT DO NOTHING)· 返 event_id(重复=None)"""
    import json

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            INSERT INTO event_inbox (trade_date, event_type, code, sector, direction, payload)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING
            RETURNING event_id
            """,
            (
                today_cn(),
                event_type,
                code,
                sector,
                direction,
                json.dumps(payload, ensure_ascii=False),
            ),
        )
        row = cur.fetchone()
        return int(row["event_id"]) if row else None


_MOVE_SCAN_FROM = dtime(9, 25)


def _scan_moves(
    holding_set: set[str], plan_codes: set[str], *, now: datetime | None = None
) -> list[dict[str, Any]]:
    codes = sorted(holding_set | plan_codes)
    if not codes:
        return []
    if (now or now_cn()).time() < _MOVE_SCAN_FROM:
        return []
    quotes = _fetch_quote_rows(codes)
    events: list[dict[str, Any]] = []
    for code in codes:
        q = quotes.get(code)
        price, prev = (q or {}).get("price"), (q or {}).get("last_close")
        if not price or not prev or prev <= 0:
            continue
        pct = (float(price) / float(prev) - 1) * 100
        if abs(pct) < _MOVE_THRESHOLD_PCT:
            continue
        events.append(
            {
                "event_type": "position_move" if code in holding_set else "plan_move",
                "code": code,
                "sector": None,
                "direction": "up" if pct > 0 else "down",
                "payload": {"pct_chg": round(pct, 2), "price": price},
            }
        )
    return events


#: 到达窗宽(分钟)· = 2 × job 间隔(5min)+ 1 缓冲 —— 重叠刻意保留(漏跑一轮可补)
_ARRIVAL_WINDOW_MIN = 11
#: 限龄护栏(分钟)· 按外媒到达延迟 p90=66.8min 定,留余量到 90 —— 隔夜要闻归 06:15 哨兵
_MAX_AGE_MIN = 90
#: SQL runaway 硬顶 · **不是业务截断**(业务截断走分源配额)· 只防失控读
_SCAN_HARD_CAP = 2000
#: 每源保留条数 · 治「一个源的洪水挤掉另一个源的独家」· 分源后单源上限远高于其真实到量
#: 2026-10-14 60 → 150(用户当场拍板):近 10 天每源 11 分钟到量 东财最大 69 · 新浪 58 · 路透 50;
#:   10-14 东财冷却 1h 后一次补进 67 条(发布 10:07~11:30)⇒ 两次触顶丢 4 + 11 条没进加急扫描。
#:   150 ≥ 观测峰值 2 倍;失控防线仍是 `_SCAN_HARD_CAP`。
_PER_SOURCE_QUOTA = 150
#: 宏观/政策 · 无条件即时推 —— **中国限定 · 无歧义**(30 天回放合计 ≈15 条 = 0.5/天)
#
# 🔴 第一版写的是 `("降准", "降息")`,**30 天回放当场证伪**:「降息」17 条命中
# **全部是美联储 / 罗马尼亚央行 / 大华银行预测**,一条中国政策都没有;加中国限定后归零。
# 而「降准」30 天 **0 条** —— 它是真正罕见的高信号词(本窗口内央行没降准),留着正确。
# ⇒ 教训与本轮 E 项同型:**词表也要回放验证,不能凭它"听起来像宏观"就放进去**。
_POLICY_CN_UNAMBIGUOUS = ("降准", "存款准备金", "LPR", "MLF", "国常会", "国务院常务会议")
#: 有歧义的词 —— 必须同时命中中国限定词才算(否则「美联储降息」会天天弹卡)
_POLICY_CN_AMBIGUOUS = ("降息", "加息")
#: 中国限定词 · ⚠️ 刻意**不含「央行」** —— 「欧洲央行 / 罗马尼亚央行 / 日本央行」都带这两个字
_POLICY_CN_MARKERS = ("中国", "人民银行", "国务院", "发改委", "财政部", "证监会", "LPR", "MLF")
#: 宏观/政策 · **命中我们的票才推**(按词全推 18.6 条/天,抽样大半是加美关税、印度出口税)
_POLICY_SCOPED_KEYWORDS = ("出口管制", "实体清单", "制裁", "关税")


def _policy_topic(title: str, *, has_our_code: bool) -> str | None:
    """返回该标题触发的政策主题(无则 None)· 纯函数,便于回放验证词表。

    三档,按严格度递减:
    ① 中国限定无歧义词 → 无条件即时(降准 / LPR / 国常会 …)
    ② 有歧义词 ∧ 中国限定词同时在标题里 → 即时(挡掉「美联储降息」)
    ③ 管制类(出口管制/实体清单/制裁/关税)**∧ 该条已命中我们的持仓或预案票** → 即时
       (不命中我们的票就不推 —— 那 18.6 条/天大半是国际贸易新闻,进材料面即可)
    """
    for k in _POLICY_CN_UNAMBIGUOUS:
        if k in title:
            return k
    if any(m in title for m in _POLICY_CN_MARKERS):
        for k in _POLICY_CN_AMBIGUOUS:
            if k in title:
                return k
    if has_our_code:
        for k in _POLICY_SCOPED_KEYWORDS:
            if k in title:
                return k
    return None


def _apply_source_quota(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 `source` 各留最新 `_PER_SOURCE_QUOTA` 条 · 保持整体按 publish_ts DESC 的原序.

    🔴 为什么不是「调大全局 LIMIT」:全局单队列排序下,**一个源的量大 ⇒ 别的源被挤掉**。
    2026-08-04 路透光模块禁令独家就是这么消失的(中文源当时正常出量,把它排到了后面)。
    分源配额让「财联社今天特别吵」不再有能力吃掉「路透今天只发了一条,但那条是核心仓」。
    ⚠️ 入参已按 publish_ts DESC 排好 ⇒ 各源内取前 N 即最新 N;末尾按原序重排,
    下游对行序的既有假设不变(它们只读内容,不读顺序,但不去动它)。
    `source` 为 NULL 的行(0134 之前的历史行不会进本窗,但防御性处理)归入 `unknown` 档。
    """
    kept: list[dict[str, Any]] = []
    per: dict[str, int] = {}
    total: dict[str, int] = {}
    for r in rows:
        src = str(r.get("source") or "unknown")
        total[src] = total.get(src, 0) + 1
        if per.get(src, 0) >= _PER_SOURCE_QUOTA:
            continue
        per[src] = per.get(src, 0) + 1
        kept.append(r)
    # 轨2 探针(ISSUE-0821H · pending#251 · 2026-08-21):每源每扫一行,记「到量 vs 配额」。
    # 轨1 的 distribution_sql 量的是 11 分钟入库桶(补抓批把 2h 旧闻压进一桶 ⇒ 高估),
    # 本探针量的才是扫描内**真实竞争** —— capped_rate = 触顶频率 · dropped = 真丢弃量。
    for src, n in total.items():
        probe_limit(
            "event_sentinel.PER_SOURCE_QUOTA",
            got=n,
            limit=_PER_SOURCE_QUOTA,
            src=src,
            dropped=max(0, n - _PER_SOURCE_QUOTA),
        )
    if len(kept) < len(rows):
        logger.info(
            f"event_sentinel · 分源配额生效 · {len(rows)} → {len(kept)} 条 · 各源到量 {per}"
        )
    return kept


def _scan_cls_urgent(watch_codes: set[str], now: Any | None = None) -> list[dict[str, Any]]:
    """cls_telegraph **新到达**增量 · 加急关键词命中(matched_codes 有码则逐码事件)

    🔴 2026-08-15(阶段 0 E)· 本函数改了两处口径,两处都有实测支撑,别改回去。
    全部数字与方法见 `docs/audits/RESULT-2026-08-15-E-cls-telegraph-loss-channels.md`。

    ### ① 窗口筛选键 `publish_ts` → `created_at`(**这是大头:外媒 67.3%**)

    旧写法 `WHERE publish_ts >= now()-20min` 的隐含假设是「发布即入库」。中文源基本成立
    (到达延迟 p50=3.1min),**外媒完全不成立**:`fetch_foreign_news_hourly` 是 **60 分钟**
    一拉,外媒到达延迟 **p50=31.7min · 68.1% 超过 20 分钟** ⇒ 那些行**入库时就已经在窗口外**,
    此后任何一次扫描都不可能选中它 —— 它不是被挤掉的,是**从来没进过候选集**。
    仿真(30 天 · 每交易日 09:00-14:55 每 5min · 与生产 job 逐条对齐):
    **盘中外媒 76.3% 从未被本函数看见过**,其中 67.3pp 来自这条窗口口径。

    ⚠️ 这正是 DEC-173 建外媒源要治的那个病(2026-08-04 路透光模块禁令独家被读成「事件不存在」)——
    **fetch 层当时改成了多源并集,读层的窗口口径没跟着改**,于是外媒进了库却进不了哨兵。

    改为按**到达**取窗:`created_at >= now() - _ARRIVAL_WINDOW_MIN`。窗宽 = 2× job 间隔 + 1
    (job 每 5min ⇒ 11min),重叠是刻意的:漏跑一轮仍能补上,而 `event_inbox` 的
    `uq_event_inbox_dedupe(trade_date, event_type, code, sector, …)` 天然折叠重复,不会膨胀。
    **不引入水位表** —— 项目既有惯例是从数据自身推(`consensus_rc._backfill_frontier`),
    多一张状态表就多一处会漂的真相。

    ### ② 限龄护栏(新增 · 与①配套,缺了①就会闯祸)

    按到达取窗后,09:00 首扫会把隔夜积压的外媒一起捞进来。`_MAX_AGE_MIN` 拒绝发布过久的行:
    盘中哨兵报的是**盘中加急**,隔夜要闻归 06:15 隔夜哨兵。阈值按外媒到达延迟 **p90=66.8min**
    定在 90min(覆盖 p90 且留余量;p99=932min 是长尾,追它等于把昨天的新闻当今天报)。

    ### ③ 全局 `LIMIT 60` → 分源配额(**小头:9.0%,但治的是结构**)

    实测 LIMIT 只贡献 9.0pp(外媒)/ 2.4pp(中文)—— 比原先以为的小得多。
    但它的**形状**是危险的:全局单队列排序意味着财联社的洪水可以把当天唯一一条路透独家挤出去,
    而外媒源存在的全部理由就是那条独家。⇒ 按 `source` 各留 `_PER_SOURCE_QUOTA` 条,
    **一个源的量再大也挤不掉另一个源**。SQL 侧只留一个 runaway 硬顶(防失控读),不做业务截断。
    """
    # 🔴 `now` 可注入(`pending_work#279` 治本 · 2026-08-29)—— 病不是「测试忘了冻时钟」,
    #    是**函数第一件事就读挂钟而外面没有任何办法把它按住**:于是测试上午绿、中午红,
    #    而「上午绿中午红」会被读成「刚才那次改动弄坏了什么」,把人引向错误排查方向。
    #    范式同 `intraday_jobs._is_trading_time`。**生产调用不传 = 行为一字不变。**
    now = now or now_cn()
    events: list[dict[str, Any]] = []
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT title, content, matched_codes, source, publish_ts FROM cls_telegraph "
            "WHERE created_at >= %s AND publish_ts >= %s "
            "ORDER BY publish_ts DESC LIMIT %s",
            (
                now - timedelta(minutes=_ARRIVAL_WINDOW_MIN),
                now - timedelta(minutes=_MAX_AGE_MIN),
                _SCAN_HARD_CAP,
            ),
        )
        raw = [dict(r) for r in cur.fetchall()]
    # 0133 轨2 探针(2026-08-15 · 阶段 0 D)· **一行日志,零 SQL,不改异常路径**。
    # E 项是 D 的第一个真实用例:轨1 测出 `CLS_SCAN_LIMIT=60` 对应分布 p95=166,
    # 本轮据此把它拆成「硬顶 + 分源配额」两个常量,两个都登记进注册表继续被盯。
    from src.core.const_probe import probe_limit, probe_value

    # ISSUE-0817C 轨2:年龄窗是否在起作用 —— 记本轮取到的最老一条离 now 多少分钟(贴着 _MAX_AGE_MIN = 窗在裁)
    _ages = [
        (now - r["publish_ts"]).total_seconds() / 60.0
        for r in raw
        if r.get("publish_ts") is not None and getattr(r["publish_ts"], "tzinfo", None) is not None
    ]
    if _ages:
        probe_value(
            "event_sentinel.MAX_AGE_MIN",
            value=round(max(_ages), 2),
            max_age_min=_MAX_AGE_MIN,
            n=len(_ages),
        )
    probe_limit(
        "event_sentinel.CLS_SCAN_HARD_CAP",
        got=len(raw),
        limit=_SCAN_HARD_CAP,
        arrival_window_min=_ARRIVAL_WINDOW_MIN,
        max_age_min=_MAX_AGE_MIN,
    )
    rows = _apply_source_quota(raw)
    from src.fetch.kill_materialize import bull_keywords_by_code, watch_keywords_by_code

    per_code = watch_keywords_by_code()
    # `#332`(2026-09-11):买入侧 event 腿的看多词道 —— 单独一张字典,命中产 `bull_catalyst` 事件
    #   走 C 类信息卡(advisory · 不预授权买入),绝不与风险词混在同一个 `hits` 里。
    try:
        bull_by_code = bull_keywords_by_code()
    except Exception as e:  # noqa: BLE001 · 旁路:看多词取不到只少这一道,不阻断风险侧
        logger.warning(f"event_sentinel · 看多词道取用失败 · {type(e).__name__}: {e}")
        bull_by_code = {}
    from src.core.news_bilingual import gloss_title, match_text
    from src.fetch.news_entities import foreign_title_codes

    for r in rows:
        title = str(r.get("title") or "")
        # 🔴 DEC-230 §6.23:外媒行 = 英文原文 + 中文规范词(加急词 / 政策词是中文)
        text = match_text(title, r.get("content"), r.get("source"))
        en_subjects = foreign_title_codes(r.get("source"), title)
        # 🔴 个股侧只认**我们的票**(watch_codes = 持仓 ∪ 活跃预案票)·用户2026-08-16 拍板。
        # 此前无任何范围过滤 ⇒ 近 30 天 15 条卡 **0 条可执行**(韩国涉毒 / 日本消费 /
        # OpenAI 安全评估 / 纳指ETF停牌 / 玉禾转债停牌),命中的是「调查/停牌」这类词
        # 在完全无关语境里的出现。⚠️ 顺带挡掉一类真错配:「华泰证券:印尼电力保供支撑煤价」
        # 被打上 601688 —— **研报发布方的名字被当成了新闻主体**(`extract_codes_by_name`
        # 的已知缺陷 · ISSUE-0816A 单列)。范围收窄后它落不进我们的卡,但**该缺陷仍在**,
        # 且照样污染 evidence_pack 的逐票快讯,不能当它已修。
        mine = [
            c
            for c in (str(x) for x in (r.get("matched_codes") or []) if x)
            if c in watch_codes and (en_subjects is None or c in en_subjects)
        ]  # 外媒只认标题点名的票(正文引用 / 顺带提及不推卡)
        if mine:
            hits = [k for k in _CLS_URGENT_KEYWORDS if k in text]
            for c in mine:
                hits += [k for k in per_code.get(c, []) if k in text and k not in hits]
            if hits:
                for code in mine[:5]:
                    events.append(
                        {
                            "event_type": "cls_urgent",
                            "code": code,
                            "sector": None,
                            "direction": "",
                            "payload": {"keywords": hits[:5], "title": title[:120]},
                        }
                    )
            for code in mine[:5]:
                bhits = [k for k in bull_by_code.get(code, []) if k in text]
                if bhits:
                    events.append(
                        {
                            "event_type": "bull_catalyst",
                            "code": code,
                            "sector": None,
                            "direction": "up",
                            "payload": {"keywords": bhits[:5], "title": title[:120]},
                        }
                    )
        topic = _policy_topic(gloss_title(title, r.get("source")), has_our_code=bool(mine))
        if topic:
            events.append(
                {
                    "event_type": "policy_urgent",
                    "code": mine[0] if mine else None,
                    # sector 承载政策主题 ⇒ 去重键变成「一天一个主题一张卡」(0135 档案有论证)
                    "sector": topic,
                    "direction": "",
                    "payload": {"topic": topic, "title": title[:120], "scoped_to": mine[:5]},
                }
            )
    return events


#: 涨停潮判定 · 45min 内涨停家数净增阈(2026-08-20 · 近90天日均涨停 60-106 家,
#: 15 家/45min 的净增速率在 8-12 ferment 相实测只在点火加速时段出现;保守首发,观察后调)
_IGNITION_WAVE_DELTA = 15
#: 涨停潮判定 · 最低总数(避免冰点相里 10→25 家的反弹被当点火潮)
_IGNITION_WAVE_MIN_TOTAL = 30
#: 高标晋级事件 · 最低连板数(3板 = 连扳基因确认线 · AUDIT-2026-08-20 画像:
#: ⭐ 2026-08-21用户拍板(PLAN-2026-08-20 §8-③)· 3 → 2 板:2 板 = 最早机械确认点。
#  等 3 板 = 平均晚一天感知,而入场收益从 +8.2%(T0+1 竞价)掉到 +0.3%(二板后)——
#  方向性代价远大于卡量代价(2板 707 条/90d ≈ 日事件量 4-15 张,同批聚合一张卡可承受;
#  且 4.3c 入场纪律「已 2 板以上不新开仓」管住行为侧,感知早 ≠ 追高)。#232 观察窗取消,
#  常规周会覆盖调优。原 v0 取 3 板的顾虑(卡量翻 5 倍)已被拍板吸收。
_LADDER_MIN_BOARDS = 2


_ANN_SCAN_EVERY_MIN = 5
#: 公告发布时刻距现在 ≤ 此(分钟)才算「盘中新到」(昨夜 / 早间公告归 06:15 隔夜哨兵与 17:15 公告 job)
_ANN_FRESH_MIN = 120
#: 单次 report_query 的股票数上限(与 announcement_job.BATCH_CODES 同量级)
_ANN_BATCH = 100
#: 事实卡每轮最多印几条「只印」公告(命中盯词的进事件走 render_event_lines · 不受此限)
ANN_PLAIN_MAX = 8


#: 盘中新到用 INSERT … DO NOTHING RETURNING(与 17:15 job 的 upsert 同列同 seq 幂等 · 这里要知道「这一条是不是本轮新到」)
_ANN_INSERT_SQL = """
INSERT INTO company_announcement
    (seq, code, ann_date, published_at, title, sec_name, source_vendor)
VALUES (%(seq)s, %(code)s, %(ann_date)s, %(published_at)s, %(title)s, %(sec_name)s, %(vendor)s)
ON CONFLICT (seq) DO NOTHING
RETURNING seq
"""


def _ann_due(now: Any) -> bool:
    """按分钟节流:`_ANN_SCAN_EVERY_MIN=5` = 哨兵每班都拉(用户2026-10-03 改口 · 原 15 ⇒ :02 / :17 / :32 / :47);留节流口是为了改参走变更日志而不是改代码."""
    return int(now.minute) % _ANN_SCAN_EVERY_MIN < 5


#: 公告流「全批 -4001 却不像今天没公告」的哨:同一天只报一次(日 ISO)· 只打 warning、不推卡(2026-11-16 评审)
_ANN_ALL_EMPTY_WARNED: dict[str, str | None] = {"day": None}


def _scope_rows_today(codes: list[str], day: str) -> int:
    """库里 `company_announcement` 今天已有的、属于本轮消息面范围内的票的公告行数(别的票的当日公告不算:
    范围外有公告不说明范围内「今天不是没公告」)· 读失败向上冒泡."""
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT count(*) AS n FROM company_announcement WHERE ann_date = %s::date AND code = ANY(%s)",
            (day, codes),
        )
        row = cur.fetchone() or {}
    return int(row.get("n") or 0)


def _warn_if_all_batches_empty_but_db_has_rows(codes: list[str], day: str, n_batches: int) -> bool:
    """本轮**全部批次**都 -4001「无数据」,而库里范围内的票今天已有公告行 ⇒ 不像「今天没公告」,疑似公告查询口坏了。

    -4001 是歧义码(接口名 / 参数写错 / 这次没数据 / 该口不供这个时点):`expect_empty` 把它降成 debug 是对的(绝大多数批次空 = 常态),
    但整条公告流的参数坏了也会全批 -4001 而没人知道 ⇒ 加这一只便宜的哨。同一天只响一次;库读失败 ⇒ 不响(不因哨自己坏而误报)。
    """
    if _ANN_ALL_EMPTY_WARNED.get("day") == day:
        return False
    try:
        n = _scope_rows_today(codes, day)
    except Exception as e:  # noqa: BLE001 · 哨自己读库失败 ⇒ 不响
        logger.debug(f"event_sentinel · 公告流全空哨读库失败(不响)· {type(e).__name__}: {e!s:.100}")
        return False
    if n <= 0:
        return False
    _ANN_ALL_EMPTY_WARNED["day"] = day
    logger.warning(
        f"event_sentinel · 公告流本轮 {n_batches} 批全部 -4001「无数据」,但库里范围内的票今天({day})已有 {n} 条公告行 ⇒ "
        "不像「今天没公告」,疑似公告查询口(接口 / 参数 / 账号 / 时点口径)坏了;-4001 是歧义码,先拿一组已知有数的参数打同一个口对照"
        "(同一天只报这一次 · 不推卡)"
    )
    return True


def _scan_announcements(
    scope_codes: set[str], now: Any | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """DEC-264 G3 · 盘中交易所公告(午间 / 盘中披露)· 返 (盯词命中事件, 只印行).

    - 主源 = iFinD `report_query`(与 17:15 `announcement_job` 同口径 · `seq` 幂等落 `company_announcement`,当晚 job 不重复);
    - **新到** = 本轮 INSERT 成功的 seq(RETURNING)∧ 发布时刻在 `_ANN_FRESH_MIN` 内;
    - 标题命中 `kill_materialize._WATCH_VOCAB`(风险侧事实播报词表 · 与 kill 盯词同源)⇒ `event_type='announcement'` 进箱;
      其余只印一行(不进箱 · 不被强制消化 · 「只印不武装」与涨停池卡同一边界)。
    - 范围 = 消息面范围(持仓 ∪ 预案 ∪ 候选池 ∪ 方向 key_stocks)· 取数失败如实返空并 warning(不等于「没公告」)。
    """
    now = now or now_cn()
    if not scope_codes or not _ann_due(now):
        return [], []
    try:
        from src.fetch.announcement_job import _from_ths, _parse_ts, _to_ths
        from src.fetch.ifind_http import ths_report_query
        from src.fetch.kill_materialize import _WATCH_VOCAB
    except Exception as e:  # noqa: BLE001
        logger.warning(f"event_sentinel · 公告流依赖不可用 · {type(e).__name__}: {e!s:.100}")
        return [], []
    codes = sorted(scope_codes)
    day = now.date().isoformat()
    rows: list[dict[str, Any]] = []
    n_batches = n_empty = 0
    for i in range(0, len(codes), _ANN_BATCH):
        batch = codes[i : i + _ANN_BATCH]
        n_batches += 1
        try:
            # 单日窗 ⇒ 没有当日公告的批常态返 -4001 no data(2026-11-16 真调:夹一只不存在的码整批照返、不连坐;两批的码 11-10 ~ 11-13 在 company_announcement 都有行)
            #   ⇒ `expect_empty` 让 ifind_http 层别为它每 5 分钟刷一条 WARNING;其余错码照旧响
            rows += ths_report_query([_to_ths(c) for c in batch], day, day, expect_empty=True)
        except Exception as e:  # noqa: BLE001 · 单批失败不毁整轮
            # iFinD `-4001 no data` = 这批票今天**没有**公告(同日窗常态 · 2026-10-02 五票实测)—— 是空结果不是故障,只记 debug
            if "-4001" in str(e) or "no data" in str(e).lower():
                logger.debug(
                    f"event_sentinel · 公告流批 {i // _ANN_BATCH} 今日无公告(-4001 no data)"
                )
                n_empty += 1
                continue
            logger.warning(
                f"event_sentinel · 公告流批 {i // _ANN_BATCH} 拉取失败 · {type(e).__name__}: {e!s:.120}"
            )
    if n_batches and n_empty == n_batches:
        _warn_if_all_batches_empty_but_db_has_rows(codes, day, n_batches)
    if not rows:
        return [], []
    events: list[dict[str, Any]] = []
    plain: list[str] = []
    new_n = 0
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        for r in rows:
            seq = str(r.get("seq") or "").strip()
            code = _from_ths(r.get("thscode") or "")
            title = str(r.get("reportTitle") or "").strip()
            ann_date = _parse_ts(r.get("reportDate"))
            if not seq or not code or not title or ann_date is None:
                continue
            published = _parse_ts(r.get("ctime"))
            cur.execute(
                _ANN_INSERT_SQL,
                {
                    "seq": seq,
                    "code": code,
                    "ann_date": ann_date.date(),
                    "published_at": published,
                    "title": title,
                    "sec_name": r.get("secName"),
                    "vendor": "ifind",
                },
            )
            inserted = cur.fetchone() is not None
            if not inserted:
                continue
            new_n += 1
            if published is not None and (now - published).total_seconds() > _ANN_FRESH_MIN * 60:
                continue  # 盘中新到才印(早间 / 昨夜的归隔夜哨兵与 17:15 job)
            kws = [w for w in _WATCH_VOCAB if w in title][:6]
            when = published.strftime("%H:%M") if published is not None else "—"
            if kws:
                events.append(
                    {
                        "event_type": "announcement",
                        "code": code,
                        "sector": None,
                        "direction": "up" if set(kws) <= {"增持", "回购"} else "down",
                        "payload": {
                            "title": title[:120],
                            "seq": seq,
                            "keywords": kws,
                            "published_at": published.isoformat(timespec="minutes")
                            if published
                            else None,
                            "source": "ifind_report_query",
                            "sec_name": r.get("secName"),
                        },
                    }
                )
            else:
                plain.append(f"📄 {code} {r.get('secName') or ''} {when} · {title[:60]}")
        conn.commit()
    if new_n:
        logger.info(
            f"event_sentinel · 盘中公告流 新到 {new_n} 条 · 盯词命中 {len(events)} · 只印 {len(plain)}"
        )
    return events, plain[:ANN_PLAIN_MAX]


def _scan_market_ignition() -> list[dict[str, Any]]:
    """机会侧点火扫描(sector_spike 支路 · 2026-08-20 首接 · 0-LLM 纯读已落库数据)

    背景(AUDIT-2026-08-20):盘中感知面此前只有「自家票的风险侧」——
    `_watch_codes` 刻意不含市场级机会;而全市场涨停池 `fetch_limit_up_15min`
    每 15 分钟在写、**零读方**(ISSUE-0815V 同族:「风险侧是活的、机会侧是死的,
    这不是拍板的取舍,是退役时掉的」)。本函数是那张表的第一个消费方。

    两个检测器(全部 T0 盘中可观察 · 不做任何"该不该买"判断):
    ① `limit_wave`:与 ~45 分钟前(第 4 新的 15min 槽)比,涨停家数净增 ≥15 且
       总数 ≥30 ⇒ 市场级点火潮事件(sector='__market_wave__' · 唯一键天然折叠成每日一条)
    ② `ladder_leader`:真梯队中连板数 ≥ _LADDER_MIN_BOARDS(2026-08-21 拍板 2 板 ·
       最早机械确认点)的高标 ⇒ 个股级事件(同日同码一条)

    ⚠️ v0 诚实边界:梯队覆盖面 = 采集层已有的 top10,不是完整涨停池逐票;
    题材归属/基因分(筹码集中度 × 市值 × 股权风险)归 t1 快道提案(待用户拍板),
    本函数只把「市场在点火 / 谁是高标」这两个客观事实送进裁决链。
    消费方:14:00 endgame_plan 强制消化 + 20:30 daily_council 段0(既有链路,零新增)。
    """
    today = today_cn()
    try:
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT created_at, analysis_layer FROM intraday_analysis "
                "WHERE date=%s AND task_id='fetch_limit_up_15min' "
                "ORDER BY created_at DESC LIMIT 4",
                (today,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 机会侧辅助扫描失败不阻断风险侧主扫描
        logger.warning(f"event_sentinel · 点火扫描读库失败 · {type(e).__name__}: {str(e)[:120]}")
        return []
    if not rows:
        return []
    events: list[dict[str, Any]] = []
    latest = rows[0].get("analysis_layer") or {}
    try:
        total_now = int(latest.get("count_total") or 0)
    except (TypeError, ValueError):
        total_now = 0
    # ① 涨停潮(需要 ≥4 槽 ≈ 45 分钟历史;开盘首小时不足 4 槽则天然不触发)
    if len(rows) >= 4:
        prev_layer = rows[3].get("analysis_layer") or {}
        try:
            total_prev = int(prev_layer.get("count_total") or 0)
        except (TypeError, ValueError):
            total_prev = 0
        if total_now >= _IGNITION_WAVE_MIN_TOTAL and total_now - total_prev >= _IGNITION_WAVE_DELTA:
            events.append(
                {
                    "event_type": "sector_spike",
                    "code": None,
                    "sector": "__market_wave__",
                    "direction": "up",
                    "payload": {
                        "kind": "limit_wave",
                        "from_count": total_prev,
                        "to_count": total_now,
                        "first_board": int(latest.get("count_first_board") or 0),
                        "second_plus": int(latest.get("count_second_plus") or 0),
                    },
                }
            )
    ladder = latest.get("ladder_2plus")
    if not isinstance(ladder, list):
        ladder = latest.get("leaders_top10") or []
    for ld in ladder:
        try:
            boards = int(ld.get("consecutive_boards") or 0)
        except (TypeError, ValueError):
            continue
        code = str(ld.get("code") or "").strip()
        if boards >= _LADDER_MIN_BOARDS and code:
            events.append(
                {
                    "event_type": "sector_spike",
                    "code": code,
                    "sector": None,
                    "direction": "up",
                    "payload": {
                        "kind": "ladder_leader",
                        "boards": boards,
                        "name": str(ld.get("name") or ""),
                        "first_limit_time": str(ld.get("first_limit_time") or ""),
                    },
                }
            )
    return events


#: 卡面每次最多印几条事件(其余在 `event_inbox`)
CARD_MAX_EVENTS = 12


def render_event_lines(new_events: list[dict[str, Any]]) -> list[str]:
    """卡面段(DEC-245 D8.1 起由「盘中事实卡」宿主与本模块独立卡共用)· 每类事件**显式**分支.

    🔴 新事件类必须显式渲染分支(policy_urgent 的教训:走错分支 KeyError 会被外层 except 吞掉
    ⇒ 整张卡连同批其他事件一起丢)。本函数不捕获异常,调用方决定怎么隔离。
    """
    lines: list[str] = []
    for e in new_events[:CARD_MAX_EVENTS]:
        if e["event_type"] in ("position_move", "plan_move"):
            tag = "持仓" if e["event_type"] == "position_move" else "预案票"
            lines.append(
                f"{'📈' if e['direction'] == 'up' else '📉'} {tag} {e['code']} 急动 "
                f"{e['payload']['pct_chg']:+.1f}%(现价 {e['payload']['price']})"
            )
        elif e["event_type"] == "sector_spike":
            p = e["payload"]
            if p.get("kind") == "limit_wave":
                lines.append(
                    f"🔥 涨停潮加速 · 45min {p['from_count']}→{p['to_count']} 家"
                    f"(首板 {p.get('first_board', '?')} / 连板 {p.get('second_plus', '?')})"
                )
            else:
                lines.append(
                    f"🪜 高标晋级 {e['code']} {p.get('name', '')} · {p['boards']} 连板"
                    f"(首封 {p.get('first_limit_time', '—')})"
                )
        elif e["event_type"] == "bull_catalyst":
            lines.append(
                f"🟢 看多事件命中 {e['code']} · "
                f"{'/'.join(e['payload'].get('keywords') or ['—'])} · "
                f"{e['payload'].get('title', '')}(买入侧 event 腿 · 交执行官裁 / 夜里交庭 · 不预授权)"
            )
        elif e["event_type"] == "announcement":
            p = e["payload"]
            lines.append(
                f"📄 公告 {e['code']} {p.get('sec_name') or ''} · {'/'.join(p.get('keywords') or ['—'])} · "
                f"{p.get('title', '')}({(p.get('published_at') or '')[-5:]} 披露 · DEC-264 盘中公告流)"
            )
        elif e["event_type"] == "policy_urgent":
            scope = f" · 命中 {'/'.join(e['payload'].get('scoped_to') or [])}" if e["code"] else ""
            lines.append(f"🏛 政策 {e['payload']['topic']}{scope} · {e['payload']['title']}")
        else:
            lines.append(
                f"⚡ 快讯加急 {e['code'] or '(市场级)'} · "
                f"{'/'.join(e['payload'].get('keywords') or ['—'])} · "
                f"{e['payload'].get('title', '')}"
            )
    if len(new_events) > CARD_MAX_EVENTS:
        lines.append(f"(还有 {len(new_events) - CARD_MAX_EVENTS} 条 · 见 `query_event_inbox`)")
    return lines


def mark_events_card_sent(event_ids: list[Any]) -> None:
    """卡真推出去后把这批事件标 `card_sent=true`(独立卡与宿主卡共用 · 推失败不标 = 下轮仍可见)."""
    if not event_ids:
        return
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("UPDATE event_inbox SET card_sent=true WHERE event_id = ANY(%s)", (event_ids,))


def _push_event_card(new_events: list[dict[str, Any]]) -> bool:
    try:
        from src.feishu.cards import CardPayload
        from src.feishu.dispatch import send_card

        lines = render_event_lines(new_events)
        payload = CardPayload(
            template="A",
            urgency="urgent",
            title=f"📡 盘中事件哨兵 · {now_cn().strftime('%H:%M')} · {len(new_events)} 条"[:200],
            info_lines=lines,
            guidance=[
                "机械检测(0 LLM)· 已入 event_inbox:盘中作战台执行官消化(到价 / 事件先交执行官 · DEC-332)· 当晚夜链复核",
                "需要即时深研 → ad-hoc 对话随叫随到(人在环中本义)",
            ],
            project_action_block=(
                "⚡ 需要即时深研进 Claude Code「盘中作战台」(Code 标签页新会话说「开作战台」) · 输入「异动归因:"
                "<代码/事件>」(实时归因 + 是否触碰 kill + 点火资格快核 · 不产新裁决,升级权在人)"
            ),
            priority="high",
        )
        send_card(payload)
        return True
    except Exception as e:  # noqa: BLE001
        logger.error(f"event_sentinel · C 卡推送失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


def _is_trading_day_today() -> bool:
    """北京今日是否交易日(日历按需载入 · 判定失败 → True 保守继续,不吞真事件)"""
    try:
        from src.calendar import trade_calendar as tc
        from src.core.time_utils import today_cn

        today = today_cn()
        if not tc._CALENDAR_IN_MEMORY:
            tc.load_calendar_into_memory([today.year])
        return tc.is_trading_day(today)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"event_sentinel · 交易日判定失败 · 保守继续 · {type(e).__name__}: {e}")
        return True


# ── 台账 #1332 · 派工单 D 组 D9:过期的行有终态 · 积压看得见 ────────────────────────────
#: 超过这么多个交易日没人消化的收件箱行 ⇒ 机器记过期终态(不删行 · 五件见回执)
EVENT_INBOX_EXPIRE_TD = 2
#: 过期终态的 `consumed_by`(只由本作业写 · `consume_event_inbox` 拒别人写它)
EXPIRED_CONSUMER = "expired"
#: 过期终态的 `payload.disposition`(N 现填)
EXPIRED_DISPOSITION = "超过 {n} 个交易日无人消化 · 机器记过期"


def expire_cutoff(today: Any) -> Any:
    """今天往前第 `EVENT_INBOX_EXPIRE_TD` 个交易日(交易日历 yaml · 读不到 ⇒ None 不扫):`trade_date` 早于它的未消化行算过期."""
    from src.mcp_shared.trading_session import prev_trading_day

    d = today
    for _ in range(EVENT_INBOX_EXPIRE_TD):
        d = prev_trading_day(d)
        if d is None:
            return None
    return d


def sweep_expired(conn: Any, today: Any) -> dict[str, Any]:
    """机械清扫(0-LLM · 不删行):`trade_date` 早于 `expire_cutoff(today)` 的未消化行 ⇒ `consumed_by='expired'` + 一句 disposition.

    ⇒ `{expired_n, cutoff, by_date: {日: 条数}, ids}` · 不提交。日历读不到 ⇒ 不扫(`cutoff=None`)。
    """
    from src.core import time_utils as _tu

    cutoff = expire_cutoff(today)
    if cutoff is None:
        return {"expired_n": 0, "cutoff": None, "by_date": {}, "ids": []}
    why = EXPIRED_DISPOSITION.format(n=EVENT_INBOX_EXPIRE_TD)
    rows = conn.execute(
        "UPDATE event_inbox SET consumed_by = %s, consumed_at = %s, "
        "payload = COALESCE(payload, '{}'::jsonb) || jsonb_build_object('disposition', %s::text, 'disposed_by', %s::text) "
        "WHERE consumed_by IS NULL AND trade_date < %s RETURNING event_id, trade_date",
        (EXPIRED_CONSUMER, _tu.now_cn(), why, EXPIRED_CONSUMER, cutoff),
    ).fetchall()
    by_date: dict[str, int] = {}
    ids: list[int] = []
    for r in rows:
        rid, td = (r["event_id"], r["trade_date"]) if isinstance(r, dict) else (r[0], r[1])
        ids.append(int(rid))
        by_date[str(td)] = by_date.get(str(td), 0) + 1
    return {"expired_n": len(ids), "cutoff": str(cutoff), "by_date": by_date, "ids": sorted(ids)}


def inbox_backlog(conn: Any, today: Any) -> dict[str, Any]:
    """`query_event_inbox().backlog`:今天之前的未消化行 ⇒ `{n, earliest, by_type: {类型: 条数}, expired_today}`(没有 ⇒ n=0 · earliest=None)."""
    rows = conn.execute(
        "SELECT event_type, count(*) AS n, min(trade_date) AS earliest FROM event_inbox "
        "WHERE consumed_by IS NULL AND trade_date < %s GROUP BY event_type",
        (today,),
    ).fetchall()
    by_type: dict[str, int] = {}
    earliest = None
    for r in rows:
        et, n, e = (
            (r["event_type"], r["n"], r["earliest"]) if isinstance(r, dict) else (r[0], r[1], r[2])
        )
        by_type[str(et)] = int(n)
        earliest = e if earliest is None or (e is not None and e < earliest) else earliest
    x = conn.execute(
        "SELECT count(*) AS n FROM event_inbox WHERE consumed_by = %s "
        "AND (consumed_at AT TIME ZONE 'Asia/Shanghai')::date = %s",
        (EXPIRED_CONSUMER, today),
    ).fetchone()
    expired_today = int((x["n"] if isinstance(x, dict) else x[0]) or 0) if x else 0
    return {
        "n": sum(by_type.values()),
        "earliest": str(earliest) if earliest is not None else None,
        "by_type": by_type,
        "expired_today": expired_today,
        "expire_td": EVENT_INBOX_EXPIRE_TD,
    }


def run_event_sentinel(*, push: bool = True) -> dict[str, Any]:
    """一次扫描 · `push=False`(DEC-245 D8.1 宿主调用)= 只入 `event_inbox` 不推卡不标 card_sent,
    新事件随返回值 `events` 交宿主渲染,宿主推出去后调 `mark_events_card_sent`。"""
    if not _is_trading_day_today():
        logger.info("event_sentinel · 非交易日 · 无盘中事件可扫 · skip")
        return {"status": "skip", "reason": "non_trading_day", "scanned": 0, "new": 0}
    # 台账 #1332 · 派工单 D 组 D9:收件箱过期清扫(0-LLM · 不删行 · 每天第一拍做完 · 之后各拍零行)· 失败不拖垮主扫描
    inbox_expired: dict[str, Any] = {"expired_n": 0}
    try:
        with db_session() as conn:
            inbox_expired = sweep_expired(conn, today_cn())
            conn.commit()
        if inbox_expired.get("expired_n"):
            logger.info(
                f"event_sentinel · 收件箱过期 {inbox_expired['expired_n']} 条(截至 {inbox_expired['cutoff']} 之前)"
            )
    except Exception as sw_e:  # noqa: BLE001
        logger.warning(
            f"event_sentinel · 收件箱过期清扫失败 · {type(sw_e).__name__}: {sw_e!s:.120}"
        )
        inbox_expired = {"expired_n": None, "error": f"{type(sw_e).__name__}"}
    with (
        db_session() as conn,
        conn.execute("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL") as cur,
    ):
        holding_set = {str(r["code"]) for r in cur.fetchall()}
    plan_codes = _watch_codes() - holding_set
    _scope = _news_scope_codes()
    # DEC-264 G3 · 盘中公告流(iFinD report_query · 每班拉 · 盯词命中进箱 · 其余只印)
    try:
        ann_events, ann_plain = _scan_announcements(_scope)
    except Exception as _ann_e:  # noqa: BLE001 · 公告路失败不拖垮风险侧主扫描
        logger.warning(
            f"event_sentinel · 公告流扫描失败 · {type(_ann_e).__name__}: {_ann_e!s:.120}"
        )
        ann_events, ann_plain = [], []
    candidates = (
        _scan_moves(holding_set, plan_codes)
        + _scan_cls_urgent(_scope)
        # 机会侧点火扫描(2026-08-20 首接)· 市场级/高标级客观事实 → event_inbox → 裁决庭
        + _scan_market_ignition()
        + ann_events
    )

    new_events: list[dict[str, Any]] = []
    with db_session() as conn:
        for e in candidates:
            eid = _insert_event(
                conn,
                event_type=e["event_type"],
                code=e["code"],
                sector=e["sector"],
                direction=e["direction"],
                payload=e["payload"],
            )
            if eid is not None:
                e["event_id"] = eid
                new_events.append(e)
    card_ok: bool | None = None
    if push:
        card_ok = _push_event_card(new_events) if new_events else True
        if new_events and card_ok:
            mark_events_card_sent([e["event_id"] for e in new_events])
    if new_events:
        logger.info(f"event_sentinel · 新事件 {len(new_events)} · card={card_ok} · push={push}")
    # ── t1 资格单盘中即时物化(DEC-199 · PLAN 失败模式 #7)────────────────
    # 每轮全量重合成幂等 UPSERT(读当日 sector_spike 事件 + catalyst feed,几十行 SQL 秒级)
    # ⇒ 14:00 endgame 会话盘中就读得到 qualifier;15:35 t1_qualifier_final 是补版不是首版。
    # 失败不阻断主链(资格单是机会侧辅助面,风险侧主扫描不能被它拖垮)。
    qualifier_stats: dict[str, int] | None = None
    try:
        from src.db.t1_fast_lane import materialize_t1_qualifier

        with db_session() as conn:
            qualifier_stats = materialize_t1_qualifier(conn, today_cn())
        if qualifier_stats and qualifier_stats.get("written"):
            logger.info(f"event_sentinel · t1 资格单物化 · {qualifier_stats}")
    except Exception as e:  # noqa: BLE001 · 机会侧辅助失败不阻断风险侧主扫描
        logger.warning(f"event_sentinel · t1 资格单物化失败 · {type(e).__name__}: {e!s:.150}")
    return {
        "scanned": len(candidates),
        "new": len(new_events),
        "t1_qualifier": qualifier_stats or {},
        # DEC-245 D8.1 · 宿主渲染用(含 event_id · 宿主推出去后 mark_events_card_sent)
        "events": new_events,
        # DEC-264 G3 · 只印不进箱的盘中公告行(宿主事实卡追加 · 空 = 本轮无新公告或非 15 分钟档)
        "announcement_lines": ann_plain,
        # 台账 #1332:这一拍机器记过期的收件箱行(每天第一拍那一次有数 · 日报读 `inbox_backlog().expired_today`)
        "inbox_expired": inbox_expired,
    }


__all__ = [
    "CARD_MAX_EVENTS",
    "mark_events_card_sent",
    "render_event_lines",
    "run_event_sentinel",
]
