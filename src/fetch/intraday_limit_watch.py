"""盘中涨停池事实卡 —— 首板 / 二板 / 炸板 / 龙头封板变化(DEC-233 Q4 · 2026-09-19 · 0-LLM · 只印不武装)

## 它补的是哪条断腿

主线在盘中形成,系统在 23:00 后读日线、次日 09:26 竞价买首板 —— 到手已是 T+1(首板 T+1 涨停率 17.5%)。
盘中两槽只有价格腿与 ±5% 异动卡,没有一个 0-LLM 面在盘中把「今天哪个题材在点、谁是首板 / 二板、龙头封没封住」
端给盘中作战台(DEC-283 起 = 执行官:清单内按剧本 · 清单外按线级授权表直接下 · DEC-289 P8 · 原 DEC-199 pm 窄口退役)。本 job 每 5 分钟拉 iFinD 今日涨停 / 炸板池(与 15:12
`sentiment_phase` 实时槽同一取数 `ifind_limit_pool.fetch_pools(live=True)`),用 `market_mainline_daily.build_clusters`
同一套聚簇,与当日上一快照比出**新事件**,推一张信息卡并落 `intraday_analysis(task_id='intraday_limit_watch')`。

## 🔴 只印不武装(结构保证)

- 不武装腿、不下单、不产判断(红线 8 · 哲学 1 / 3);卡是事实通报,买不买归作战台执行官(程序底线之内全权 · 每笔买入五行必答 · DEC-338)。
- 同码同事件当日只报一次(去重靠当日快照);问财今日池未就绪 ⇒ skip 留痕,不产空卡。
- 簇口径与夜里的市场主线页完全同源(`build_clusters` · `STOP_TOKENS` · `ATTRIBUTE_CONCEPT_PATTERNS` · `MAX_CLUSTER_MEMBERS`),
  盘中看到的簇名和晚上包里的一致。

## 🔴 票归哪簇 = 一票一源(DEC-306 · 2026-10-26)

票级认线与夜表同一把尺 `home_line.home_of`(读同一份认线标签 `market_mainline_daily.home_view`):
昨夜那份说法(近 10 个数据日的涨停原因 · 板块异动快讯 · 自家快讯 / 公告 · 研判场裁定)+ 今天的新说法(盘中原因 · 今天的快讯 / 公告 ·
作战台当场裁定 · 自家快讯 / 公告只作旁证 · 不单独定线 · DEC-310)· 最新一场的说法定线 → 主驱动(昨夜那行)→ 都没有 ⇒ **无线**(只印挂名的簇,不算进任何簇)。
簇龙头 = 归这簇的涨停票里的龙头(挂名成员不当);簇的先后按归属涨停家数排。当日只升不跳:证据更强(当天原因 > 前次原因 > 主驱动 ·
原因里更靠前的词 · 新的快讯 / 裁定)才换簇。取代 DEC-264 G1「原因含簇名 > 含题材词 > 概念兜底」—— 10-26 12:07 快照 63 只里 26 只靠概念兜底,
林州重机 / 华阳智能(原因写机器人)被挂进「安防」「家用电器」、中广天择(AI语料)挂进「体育产业」:挂名不是来源。
代价(如实):原因未出、近 10 日没涨停过、主驱动又不明的新首板,原因出来之前不进任何簇的家数(卡面印「无线 · 挂名「X」」)。

## 🔴 盘中临时簇 = 同一首个原因词打头 ≥3 家(台账 #1157 · 2026-11-09)

11-09 13:27 快照 5 只涨停的首个原因词都以「冰雪」打头(冰雪产业 / 冰雪经济 ×2 / 冰雪旅游保障 / 冰雪工程),而写法各不相同 ⇒
词簇要同一个词 ≥3 家(`MIN_TOKEN_CLUSTER`)一个都凑不到 ⇒ 被拆进商业航天 / 旅游 / 液冷 / 无线,没有「冰雪」这条线 ⇒ 线脉搏认不出新线,
执行官「等线脉搏再判」永远等不来,002639 还撑高了商业航天的家数。⇒ `temp_reason_clusters`:涨停票的**首个题材词**按前两个字分组,
≥ `TEMP_CLUSTER_MIN_UP` 家、写法 ≥2 种 ⇒ 一条盘中临时簇,键 `reason:<组内共同前缀>`(与主线页 / 题材键同一形态 · 线脉搏按快照 `cluster_of`
认新线 · 线裁定 `line_ruling.resolve_line` 读快照 `clusters` 认得到它)。**一票只归一处**:临时簇只是多一条可归的线,归哪条照旧由
`home_now`(一票一源同一把尺)定 —— 首个原因词对上它、别的线又没有更强的对法才归它;归不满 `TEMP_CLUSTER_MIN_UP` 家的临时簇当轮撤掉、
票重认(两遍)· 别的线照旧只在挂名格里印它(多归属只印)。快照 `temp_clusters` 列出这一拍成了哪几条。
评审 M(同日):锚词是泛前缀(`TEMP_ANCHOR_GENERIC` · 电子布 / 电子特气 / 电子商务 ⇒「电子」)或已有线名的半截(「商业」⊂「商业航天」)⇒ 不成簇;
当天成过的临时簇一时归属不满门槛(炸板)⇒ 撑满两拍且满 10 分钟才撤(`TEMP_HOLD_BEATS` / `TEMP_HOLD_MIN` · 票不来回跳线)。

## 🔴 开盘段快拍 + 原因未出按昨夜归属(#1151 · 2026-11-09)

- 节拍:宿主 `intraday_fact_card` 每 5 分钟 :02 档调本模块;开盘段另有 `job_intraday_limit_watch_open`(09:30 ~ 09:45 宿主不拍的那几分钟
  每分钟一拍 · 只落快照不推卡)—— 原 09:35 起 5 分钟一拍、首拍 09:37 原因多半还没出。快拍那几拍的新事件由宿主下一拍一并端上卡
  (`_carried_open_events` · 宿主之前的快拍里出现过的事件不丢 · 快拍之间照常差分去重)。
- 原因未出(封板 ∧ 问财还没给原因)时,只靠今天的板块异动快讯 / 公告就把票从**昨夜那份说法认的线**挪走 ⇒ 暂不挪,按昨夜归属认线,
  卡面簇名后标「(原因未出 · 按昨夜归属)」、快照 `held` 写快讯指向哪条线。11-09 09:37 实证:XXXXXX 原因未出,当天「商业航天」板块快讯 +
  10-29 旧原因旁证把它挪进商业航天(光伏 1 家),09:42 原因「太空光伏+…」一到又回光伏(2 家)—— 执行官 09:38 据前一份引放弃条款,
  同一时刻按后一份就是另一个答案。昨夜那份没认出任何线(无线)的票照旧由快讯认线(DEC-306 开普云那类 · 原因没出之前就有的直播);
  裁定(研判场 / 作战台)照旧最先;炸板票不等原因(炸板行没有原因)。
"""

from __future__ import annotations

import os
from datetime import datetime, time
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.db.pool import db_session
from src.fetch.market_mainline_daily import (
    _SQL_CONCEPTS,
    Cluster,
    build_clusters,
    leader_of,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "intraday_limit_watch"
#: 🔴 #1151(2026-11-09):09:35 → 09:30(开盘段快拍 `job_intraday_limit_watch_open` 与宿主 09:32 那拍都要落进窗)
SCAN_FROM = time(9, 30)
SCAN_TO = time(14, 55)
#: 开盘段快拍:09:30 ~ 10:00 每分钟一拍,宿主(:02 档 · 09:32 / 09:37 / 09:42 / 09:47 / 09:52 / 09:57)那几分钟不拍(宿主自己会跑本模块)·
#: 🔴 W2b(DEC-338 · W0-SPEC §5 表下第三条):从 09:45 延到 10:00(开盘那波线起 / 线成形多在头半小时)· 10:00 那一拍另一个作业(时字段跨点)
OPEN_FAST_MINUTES = "30,31,33,34,35,36,38,39,40,41,43,44,45,46,48,49,50,51,53,54,55,56,58,59"
#: 开盘段快拍的最后一拍(10:00 · 宿主下一拍 10:02)
OPEN_FAST_TEN = "0"
#: 快照的拍别(落 `data_layer.beat`):宿主那拍推卡;开盘段快拍只落快照,新事件由宿主下一拍一并端上卡
BEAT_HOST = "host"
BEAT_OPEN = "open"

# ── 🔴 #1157 盘中临时簇(判据五件 · `constant_registry` `intraday_limit_watch.TEMP_CLUSTER_MIN_UP`)──
#: ① 定义:同一个两字前缀打头的**首个题材词**(问财盘中原因 `A+B+C` 里第一个题材词)有几家涨停才算一条盘中临时簇
#: ② 口径:当下这一拍的问财今日涨停池(封板 U · 占位原因「其它」已当原因未出)· 写法 ≥2 种(同一个写法 ≥3 家本来就是词簇)·
#:    归属后再数一遍:真归到它的封板票 ≥ 本值才留(`_settle_temp_clusters`)
#: ③ 初值来源:与词簇门槛 `market_mainline_daily.MIN_TOKEN_CLUSTER`(同词 ≥3 家)、线脉搏新线门槛 `line_pulse.PULSE_NEW_LINE_MIN_UP`
#:    同一个数(一条新线 3 家起才进脉搏)· 查全 / 查准用收盘涨停池回放(`limit_list_daily` 2025-11-01 ~ 2026-11-09 · 首个原因词前两字分组 ·
#:    ≥3 家 ∧ ≥2 种写法 ∧ 没有哪个写法单独 ≥3 家):冰雪 2 天(11-09 是其一)· 海南自贸 6 · 存储芯片 6 · 油气 5 · 流感 / 军工 / 玻璃基板 4 …
#:    属同一条线;不同线撞前两字的:电子(电子布 / 电子特气)9 · 数据(数据库 / 数据要素 / 数据中心)6 · 商业(航天 / 零售)4 · 燃气(燃气 / 燃气轮机)4 ·
#:    磷化(磷化工 / 磷化铟)4 · 智能(电网 / 制造)4 等,约占命中天数四分之一 —— 评审 M 起这些泛锚词直接不成簇(`TEMP_ANCHOR_GENERIC`)、
#:    已有线名的半截不成簇;其余多半各有自己的线(词族 / 词簇对法更强)会被归走,归不满 3 家的当拍撤掉;
#:    剩下的误并是「线脉搏多认出一条新线」(读数 · 不拦动作),不是归错线
#: ④ 修正触发:周会念「盘中临时簇当天收盘在主线页成行 / 被研判场裁成同一条线」的比例连续 2 周 <50% ⇒ 复审(改前缀长度或加停词)
#: ⑤ 变更日志 `constant_registry`
TEMP_CLUSTER_MIN_UP = 3
#: 分组用的前缀长度(字)· 组内再取全体写法的最长公共前缀作线名(「固态电池 / 固态电池材料」⇒ 固态电池)
TEMP_PREFIX_LEN = 2
#: 不成临时簇的前缀:资本运作类写法被词性表认成了题材(回放里「拟收购 X」16 天 · 参股 4 · 间接持有 5 · 资产 1 —— 并的是互不相干的公司)
TEMP_PREFIX_STOP = frozenset({"拟收", "收购", "参股", "入股", "间接", "资产"})
#: 🔴 评审 M(2026-11-09):泛前缀 —— 组内写法的公共前缀只剩这些泛词时不成临时簇(它不是一条线的名字,是好几条线共用的修饰):
#: 回放里撞前两字的不同线:电子(电子布 / 电子特气 / 电子商务)9 天 · 数据(数据库 / 数据要素 / 数据中心)6 · 商业(航天 / 零售)4 ·
#: 智能(电网 / 制造)4 · 燃气(燃气 / 燃气轮机)4 · 磷化(磷化工 / 磷化铟)4 · 生物 / 金属 / 绿色 / 高端 / 先进 各 1;
#: 另加评审点名的同类泛修饰(数字 · 新能 · 人工 · 国产 · 新型)· 收口评审再补汽车(汽车车桥 / 汽车电子 / 汽车零部件 / 汽车内饰 / 汽车物流)·
#: 智慧(智慧灯杆 / 智慧水务 / 智慧停车)—— 近 170 日回放各 3 ~ 4 天泛修饰成簇;「高速」不加(高速铜缆 / 高速光模块 / 高速连接是同一条高速互连线)。
#: 比的是**锚词本身**(组内最长公共前缀),
#: 「电子特气 / 电子特种气体」锚词「电子特」不在表里照常成簇。冰雪不在表里(冰雪产业 / 经济 / 旅游 / 工程是同一条线)。
TEMP_ANCHOR_GENERIC = frozenset(
    {
        "电子",
        "数据",
        "商业",
        "智能",
        "燃气",
        "磷化",
        "生物",
        "金属",
        "绿色",
        "高端",
        "先进",
        "数字",
        "新能",
        "人工",
        "国产",
        "新型",
        "汽车",
        "智慧",
    }
)
#: 🔴 评审 M(2026-11-09):当天已成过的临时簇,真归属一时 < `TEMP_CLUSTER_MIN_UP`(多半是炸板)时再撑多久才撤 ——
#: 撑满 `TEMP_HOLD_BEATS` 拍 **或** `TEMP_HOLD_MIN` 分钟(取更长的那个:宿主 5 分钟一拍时 = 两拍 10 分钟;开盘段 1 分钟快拍时按 10 分钟),
#: 免得票跟着一两只炸板在临时簇和别的线之间来回跳(601188 那例)· 回到 ≥ 门槛 ⇒ 计数清零
TEMP_HOLD_BEATS = 2
TEMP_HOLD_MIN = 10
#: 临时簇在标签里的标记(带「:」⇒ 认线词表不读它 · `home_line.row_vocab`)
TEMP_LABEL_PREFIX = "临时簇:"
#: 卡面每类事件最多印几行(其余走 `query_intraday`)
CARD_MAX_PER_KIND = 12

EVENT_KINDS: tuple[str, ...] = (
    "first_board",
    "second_board",
    "high_board",
    "blowup",
    "leader_change",
)
_KIND_CN = {
    "first_board": "新首板",
    "second_board": "新二板",
    "high_board": "新高位板(≥3)",
    "blowup": "新炸板",
    "leader_change": "龙头变化",
}


#: 票级认线依据(DEC-306 · 写进快照 `assign_basis`)· 当天盘中原因 / 前次原因 / 板块异动快讯 / 自家消息 / 模型裁定 / 主驱动
BASIS_LIVE = "reason"
BASIS_PRIOR = "reason_prior"
BASIS_FLASH = "flash"
BASIS_NEWS = "news"
BASIS_RULED = "ruled"
BASIS_DRIVER = "driver"
#: 无线票在卡面上印几个挂名的簇
LISTED_PRINT_MAX = 2

PLACEHOLDER_REASONS = frozenset({"其它", "其他"})


def scrub_placeholder_reasons(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """占位原因 → None(纯函数 · 只动 `reason` · 不改入参 · 其余行原样返回)."""
    return [
        {**r, "reason": None} if str(r.get("reason") or "").strip() in PLACEHOLDER_REASONS else r
        for r in rows
    ]


def first_theme_word(reason: Any) -> str | None:
    """一句涨停原因的**首个题材词**(纯函数 · 与 `home_line._first_theme` 同一口径:非题材词跳过 · 属性词只在首位算)·
    首位是属性词(地域 / 所有制)⇒ None(那只票的首个原因词是属性,不进前缀分组 · 同一个属性词 ≥3 家照旧是词簇)."""
    from src.fetch.market_mainline_daily import _split_reason, token_kind

    for i, w in enumerate(_split_reason(reason)):
        k = token_kind(w)
        if k == "theme":
            return str(w)
        if k == "attribute" and i == 0:
            return None
    return None


# rule:line.one_stock_one_source
def temp_reason_clusters(rows: list[dict[str, Any]], clusters: list[Cluster]) -> list[Cluster]:
    """盘中临时簇(纯函数 · #1157 · 模块头):封板票的首个题材词按前 `TEMP_PREFIX_LEN` 字分组,≥ `TEMP_CLUSTER_MIN_UP` 家 ∧ 写法 ≥2 种 ⇒
    一条 `reason:<组内最长公共前缀>`.

    不成簇:前缀是纯英文 / 数字(「AI」撞所有 AI 写法)· 前缀在 `TEMP_PREFIX_STOP` · 组内写法全属同一个词族(词族线本来就收它们)·
    键或名字已被某条线占了(那条线照旧收)· 锚词是泛前缀(`TEMP_ANCHOR_GENERIC` · 评审 M)· 锚词是某条**已有**线名 / 别名 / 词簇锚词 /
    词族名的前缀(「商业」⊂「商业航天」⇒ 不另起一条「商业」把线拆开,交 `home_now` 按原因里的词认回已有线 · 评审 M)。
    成员(`hit`)= 组内全部封板票,只是**候选** —— 谁真归它由 `home_now` 定(一票一源)。"""
    from src.fetch.market_mainline_daily import (
        REASON_TOKEN_FAMILIES,
        anchor_of,
        reason_family,
        strength_key,
    )

    taken_keys = {cl.key for cl in clusters}
    taken_names = {cl.name for cl in clusters}
    line_names = {
        str(n)
        for cl in clusters
        for n in (cl.name, cl.alias, anchor_of(cl.key))
        if n and len(str(n)) >= TEMP_PREFIX_LEN
    } | set(REASON_TOKEN_FAMILIES)
    by_code = {str(r["code"]): r for r in rows}
    groups: dict[str, dict[str, str]] = {}
    for c, r in by_code.items():
        if r.get("limit_status") != "U":
            continue
        w = first_theme_word(r.get("reason"))
        if not w or len(w) < TEMP_PREFIX_LEN:
            continue
        p = w[:TEMP_PREFIX_LEN]
        if p.isascii() or p in TEMP_PREFIX_STOP:
            continue
        groups.setdefault(p, {})[c] = w
    out: list[Cluster] = []
    for _p, mem in sorted(groups.items()):
        words = sorted(set(mem.values()))
        if len(mem) < TEMP_CLUSTER_MIN_UP or len(words) < 2:
            continue
        fams = {reason_family(w) for w in words}
        if len(fams) == 1 and None not in fams:
            continue
        anchor = os.path.commonprefix(words)
        key = f"reason:{anchor}"
        if key in taken_keys or anchor in taken_names or anchor in TEMP_ANCHOR_GENERIC:
            continue
        if any(n.startswith(anchor) for n in line_names):
            continue  # 已有线名以它打头 ⇒ 它是那条线的半截名字,不另起一条
        hit = sorted(mem, key=lambda c: strength_key(by_code[c]))
        out.append(
            Cluster(
                key=key,
                name=anchor,
                labels=[
                    f"{TEMP_LABEL_PREFIX}首个原因词「{anchor}」打头 {len(hit)} 家(盘中 · {'/'.join(words[:4])})"
                ],
                hit=hit,
                members=set(hit),
                n_members=len(hit),
            )
        )
    return out


def _home_up_counts(cur: dict[str, Any]) -> dict[str, int]:
    """快照 → {簇名: 归这簇的封板家数}(纯函数)."""
    n: dict[str, int] = {}
    for c, name in (cur.get("cluster_of") or {}).items():
        if (cur.get("codes") or {}).get(c, {}).get("st") == "U":
            n[name] = n.get(name, 0) + 1
    return n


def _carried_temp(entry: dict[str, Any], by_code: dict[str, dict[str, Any]]) -> Cluster:
    """上一拍留下的临时簇 → 本拍的 Cluster(纯函数 · 候选按上一拍记的 `cand` · 本拍封板的进 hit、炸板的进 blowup)."""
    cand = [str(c) for c in entry.get("cand") or []]
    hit = [c for c in cand if (by_code.get(c) or {}).get("limit_status") == "U"]
    blow = [c for c in cand if (by_code.get(c) or {}).get("limit_status") == "Z"]
    return Cluster(
        key=str(entry["key"]),
        name=str(entry["name"]),
        labels=[f"{TEMP_LABEL_PREFIX}首个原因词「{entry['name']}」打头(盘中 · 上一拍成簇 · 撑着)"],
        hit=hit,
        blowup=blow,
        members=set(cand),
        n_members=len(cand),
    )


def _minutes_since(since: Any, now: datetime | None) -> float | None:
    if not since or now is None:
        return None
    try:
        t0 = datetime.fromisoformat(str(since))
    except ValueError:
        return None
    if (t0.tzinfo is None) != (now.tzinfo is None):
        t0 = t0.replace(tzinfo=now.tzinfo)
    return (now - t0).total_seconds() / 60.0


def settle_temp_clusters(
    rows: list[dict[str, Any]],
    clusters: list[Cluster],
    prev: dict[str, Any] | None = None,
    *,
    now: datetime | None = None,
    **kw: Any,
) -> tuple[list[Cluster], dict[str, Any], list[Cluster]]:
    """加盘中临时簇 → 认线 → 归不满 `TEMP_CLUSTER_MIN_UP` 家的撤掉再认一遍(纯函数 · 两遍)· 返 (簇, 快照, 留下的临时簇).

    🔴 评审 M(稳):上一拍已成的临时簇(快照 `temp_clusters`),本拍真归属 < 门槛时**撑着不撤**,直到连续低于门槛满
    `TEMP_HOLD_BEATS` 拍且满 `TEMP_HOLD_MIN` 分钟(两者都满才撤);本拍候选凑不够也照上一拍的候选名单撑着(炸板的票没有原因 ⇒ 分不进组)。
    撤掉的临时簇不留痕在快照里(它没成线);留下的写进快照 `temp_clusters`(键 / 名 / 归属封板家数 / 候选 / 低于门槛起点与拍数)。"""
    by_code = {str(r["code"]): r for r in rows}
    taken = {cl.key for cl in clusters} | {cl.name for cl in clusters}
    temps = temp_reason_clusters(rows, clusters)
    prev_temps = {
        str(e.get("key")): e
        for e in (prev or {}).get("temp_clusters") or []
        if isinstance(e, dict) and e.get("key") and e.get("name")
    }
    have = {t.key for t in temps}
    for k, e in prev_temps.items():
        if k not in have and k not in taken and str(e["name"]) not in taken:
            temps.append(_carried_temp(e, by_code))
    if not temps:
        return clusters, _snapshot_from_rows(rows, clusters, prev, **kw), []
    allc = [*clusters, *temps]
    cur = _snapshot_from_rows(rows, allc, prev, **kw)
    n_home = _home_up_counts(cur)
    keep: list[Cluster] = []
    low: dict[str, tuple[str | None, int]] = {}
    for t in temps:
        if n_home.get(t.name, 0) >= TEMP_CLUSTER_MIN_UP:
            keep.append(t)
            continue
        pe = prev_temps.get(t.key)
        if pe is None:
            continue  # 从没成过 ⇒ 当拍撤
        since = pe.get("low_since") or (now.isoformat(timespec="seconds") if now else None)
        beats = int(pe.get("low_beats") or 0) + 1
        mins = _minutes_since(since, now)
        if beats <= TEMP_HOLD_BEATS or (mins is not None and mins < TEMP_HOLD_MIN):
            keep.append(t)
            low[t.key] = (since, beats)
    if len(keep) < len(temps):
        allc = [*clusters, *keep]
        cur = _snapshot_from_rows(rows, allc, prev, **kw)
        n_home = _home_up_counts(cur)
    prev_cand = {k: [str(c) for c in e.get("cand") or []] for k, e in prev_temps.items()}
    cur["temp_clusters"] = [
        {
            "key": t.key,
            "name": t.name,
            "n_home": n_home.get(t.name, 0),
            "n_cand": len(t.members),
            "cand": sorted(set(t.members) | set(prev_cand.get(t.key, []))),
            "low_since": low.get(t.key, (None, 0))[0],
            "low_beats": low.get(t.key, (None, 0))[1],
        }
        for t in keep
    ]
    return allc, cur, keep


# rule:line.one_stock_one_source
def home_now(
    views: list[dict[str, Any]],
    live_reason: Any,
    evidence: list[Any] | None,
    driver: dict[str, Any] | None,
    today: Any = None,
) -> tuple[str | None, str | None, str | None, str | None, list[int] | None]:
    """一只票此刻的线(纯函数 · `home_line.home_of` 同一把尺)· 返 (簇 key, 簇名, 依据, 定线的词, 证据强弱);无线 ⇒ 五个 None.

    `evidence` = 昨夜那份说法(截至上一数据日收盘)+ 收盘后到此刻的快讯 / 公告 + 模型裁定(`home_line.load_evidence(…, until=此刻)`);
    当天盘中原因(问财池给的)在这里补成当天的档 0 说法。"""
    from src.fetch.home_line import BASIS_DRIVER as HL_DRIVER
    from src.fetch.home_line import BASIS_FLASH as HL_FLASH
    from src.fetch.home_line import BASIS_NEWS as HL_NEWS
    from src.fetch.home_line import BASIS_REASON as HL_REASON
    from src.fetch.home_line import BASIS_RULED as HL_RULED
    from src.fetch.home_line import home_of, reason_evidence

    evs = list(evidence or [])
    live = str(live_reason or "").strip()
    if live:
        evs += reason_evidence(live, today)
    h = home_of(views, evs, driver)
    if h.cluster_key is None:
        # 评审 M3:裁了个股行情 / 最新原因明说不是线 ⇒ 带证据强弱(能把票从上一快照的簇上摘下);什么都没说 ⇒ 不带
        said = h.basis == HL_RULED or bool(h.word)
        return None, None, None, None, (list(h.strength) if said else None)
    if h.basis == HL_REASON:
        basis = BASIS_LIVE if (live and h.reason_day == today) else BASIS_PRIOR
    else:
        basis = {
            HL_FLASH: BASIS_FLASH,
            HL_NEWS: BASIS_NEWS,
            HL_RULED: BASIS_RULED,
            HL_DRIVER: BASIS_DRIVER,
        }.get(h.basis, BASIS_DRIVER)
    return h.cluster_key, h.cluster_name, basis, h.word, list(h.strength)


def stay_put(
    new: tuple[str | None, list[int] | None],
    prev: tuple[str | None, list[int] | None],
    names: set[str],
) -> bool:
    """当日只升不跳(纯函数 · DEC-306「短期同源 · 不换来换去」):上一快照认过的簇还在、新认法证据**不更强** ⇒ 留在上一簇.

    `new` / `prev` = (簇名, 证据强弱 `Home.strength` · 越小越强:更新的场次 → 更强的档 → 更靠前的词)。
    升级只有证据真变强:当天原因到了 · 今天有了新的快讯 / 裁定 · 原因里更靠前的词有了簇 · 裁了个股行情 / 新原因明说不是线(摘下)。
    同一个词在两簇间平手翻不算。"""
    p_name, p_rank = prev
    n_name, n_rank = new
    if not p_name or p_name not in names or not p_rank or n_name == p_name:
        return False
    if not n_rank:  # 这一轮认不出、也没有任何说法 ⇒ 留
        return True
    return tuple(n_rank) >= tuple(p_rank)  # 无线也按强弱比:裁了个股行情 / 新原因明说不是线 ⇒ 摘下


def home_cluster_leaders(
    clusters: list[Cluster], by_code: dict[str, dict[str, Any]], cluster_of: dict[str, str]
) -> dict[str, dict[str, Any]]:
    """盘中每簇龙头 = **归这簇的**当日涨停票里的龙头(纯函数 · 与夜表 `apply_home_leaders` 同一原则 · DEC-306).

    挂名成员不当龙头(一只票只归一簇 ⇒ 天然只领一簇);一只归属涨停票都没有 ⇒ 这簇不出龙头(也就不报龙头变化)。
    全部挂名成员里的龙头(旧认法)不是它 ⇒ 印 `listed_leader`(读数)。
    """
    out: dict[str, dict[str, Any]] = {}
    for cl in clusters:
        mem = [
            by_code[c]
            for c, n in cluster_of.items()
            if n == cl.name and c in by_code and by_code[c].get("limit_status") == "U"
        ]
        ld = leader_of(mem)
        if ld is None:
            continue
        entry: dict[str, Any] = {
            "code": str(ld["code"]),
            "name": ld.get("name"),
            "boards": ld.get("boards"),
            "cluster": cl.name,
        }
        listed = leader_of([by_code[c] for c in cl.hit if c in by_code])
        if listed is not None and str(listed["code"]) != entry["code"]:
            entry["listed_leader"] = str(listed["code"])
        out[cl.key] = entry
    return out


def order_by_home(
    clusters: list[Cluster], cluster_of: dict[str, str], cur_codes: dict[str, Any]
) -> list[Cluster]:
    """簇的先后改按**归属涨停家数**排(纯函数 · 与夜表 `rerank_by_home` 同一原则)· 同数保持原序(概念家数 → 连板 → 密度)."""
    n_home: dict[str, int] = {}
    for c, name in cluster_of.items():
        if (cur_codes.get(c) or {}).get("st") == "U":
            n_home[name] = n_home.get(name, 0) + 1
    idx = {id(cl): i for i, cl in enumerate(clusters)}
    return sorted(clusters, key=lambda cl: (-n_home.get(cl.name, 0), idx[id(cl)]))


def _int_or_none(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _seal_ratio(r: dict[str, Any]) -> float | None:
    """封单比 = 封单额 ÷ 流通市值(纯函数 · 只对涨停池 U 行 · 两列同源同单位 · 缺 / 非正 ⇒ None)."""
    if r.get("limit_status") != "U":
        return None
    try:
        fd, fmv = float(r["fd_amount"]), float(r["float_mv"])
    except (TypeError, ValueError, KeyError):
        return None
    return round(fd / fmv, 6) if fmv > 0 and fd >= 0 else None


def _snapshot_from_rows(
    rows: list[dict[str, Any]],
    clusters: list[Cluster],
    prev: dict[str, Any] | None = None,
    *,
    evidence: dict[str, list[Any]] | None = None,
    drivers: dict[str, dict[str, Any]] | None = None,
    today: Any = None,
    night_until: Any = None,
) -> dict[str, Any]:
    """当前池 → 快照(纯函数):每码状态 + 每簇龙头 + **票级认线(一票一源 · 当日只升不跳)+ 票级原因**(DEC-306 · DEC-264 G1 原因分列).

    `evidence` = {码: 说法}(`home_line.load_evidence(…, until=此刻)` · 昨夜那份 + 收盘后到此刻的快讯 / 公告 + 裁定)·
    `drivers` = 昨夜主驱动行 · `today` = 今天(当天盘中原因的场次)·
    `night_until` = 上一数据日(昨夜那份说法截至它收盘 · 给了才做「原因未出按昨夜归属」· #1151 · 模块头)。"""
    by_code = {str(r["code"]): r for r in rows}
    codes = {
        c: {
            "st": str(r.get("limit_status") or ""),
            "boards": int(r.get("limit_times") or 1) if r.get("limit_status") == "U" else 0,
            "name": str(r.get("stock_name") or ""),
            # 🔴 DEC-317(2026-10-29):本票板上读数 —— 开板次数与封单比(原读方梯队走强路径已随 DEC-338 退役 · 读数照落)
            #   (封单比 = 封单额 ÷ 流通市值 · 与 `limit_list_daily` / t1 快车道同口径 · 读数缺 ⇒ None 不猜)
            "open_times": _int_or_none(r.get("open_times")),
            "seal_ratio": _seal_ratio(r),
            "first_time": str(r.get("first_time") or "") or None,
        }
        for c, r in by_code.items()
    }
    # 🔴 DEC-306 · 票级认线 = 一票一源(`home_now`)· 当日只升不跳(读上一快照的簇 / 依据 / 词)
    from src.fetch.market_mainline_daily import home_view

    views = [home_view(cl) for cl in clusters]
    names = {cl.name for cl in clusters}
    p_cluster = (prev or {}).get("cluster_of") or {}
    p_basis = (prev or {}).get("assign_basis") or {}
    p_word = (prev or {}).get("home_word") or {}
    p_rank = (prev or {}).get("home_rank") or {}
    cluster_of: dict[str, str] = {}
    basis_of: dict[str, str] = {}
    word_of: dict[str, str] = {}
    rank_of: dict[str, list[int]] = {}
    listed_of: dict[str, list[str]] = {}
    reasons: dict[str, str] = {}
    held: dict[str, tuple[str, str]] = {}
    for c, r in by_code.items():
        live = str(r.get("reason") or "").strip()
        if live:
            reasons[c] = live
        ev_c = (evidence or {}).get(c)
        drv_c = (drivers or {}).get(c)
        _key, name, basis, word, rank = home_now(views, live, ev_c, drv_c, today)
        # 🔴 #1151:封板 ∧ 原因未出 ∧ 只是今天的快讯 / 公告把它挪离昨夜那份说法认的线 ⇒ 暂按昨夜归属(模块头)
        if (
            night_until is not None
            and name
            and not live
            and r.get("limit_status") == "U"
            and basis in (BASIS_FLASH, BASIS_NEWS)
        ):
            n_name, n_basis, n_word, n_rank = night_home(views, ev_c, drv_c, night_until, today)
            if n_name and n_name != name and n_name in names:
                held[c] = (
                    n_name,
                    f"快讯 / 公告指向「{name}」· 原因未出 ⇒ 暂按昨夜归属「{n_name}」",
                )
                name, basis, word, rank = n_name, n_basis, n_word, n_rank
        if stay_put((name, rank), (p_cluster.get(c), p_rank.get(c)), names):
            name, basis, word, rank = p_cluster.get(c), p_basis.get(c), p_word.get(c), p_rank.get(c)
        if name:
            cluster_of[c] = name
            basis_of[c] = str(basis)
            if word:
                word_of[c] = str(word)
            if rank:
                rank_of[c] = list(rank)
        else:
            listed_of[c] = [cl.name for cl in clusters if c in cl.hit or c in cl.blowup][
                :LISTED_PRINT_MAX
            ]
    leaders = home_cluster_leaders(clusters, by_code, cluster_of)
    return {
        "codes": codes,
        "leaders": leaders,
        "cluster_of": cluster_of,
        "assign_basis": basis_of,
        "home_word": word_of,
        "home_rank": rank_of,
        "listed_of": listed_of,
        "reasons": reasons,
        # #1151 · 原因未出按昨夜归属的票(快讯指向哪条线 · 只在本拍真按昨夜归属认线时出现 · 被「当日只升不跳」留在上一簇的不算)
        "held": {c: note for c, (nm, note) in held.items() if cluster_of.get(c) == nm},
    }


# rule:line.one_stock_one_source
def night_home(
    views: list[dict[str, Any]],
    evidence: list[Any] | None,
    driver: dict[str, Any] | None,
    night_until: Any,
    today: Any = None,
) -> tuple[str | None, str | None, str | None, list[int] | None]:
    """昨夜那份说法认的线(纯函数 · `home_now` 同一把尺 · 只取截至 `night_until` 那场的说法 ∪ 全部裁定)· 返 (簇名, 依据, 词, 强弱)."""
    from src.fetch.home_line import TIER_RULING

    evs = [
        e
        for e in evidence or []
        if getattr(e, "tier", None) == TIER_RULING
        or (getattr(e, "day", None) is not None and e.day <= night_until)
    ]
    _k, name, basis, word, rank = home_now(views, None, evs, driver, today)
    return name, basis, word, rank


def diff_events(prev: dict[str, Any] | None, cur: dict[str, Any]) -> list[dict[str, Any]]:
    """上一快照 → 当前快照 的新事件(纯函数 · 可单测).

    - 首次出现在 U 池 ⇒ 按板数归 first / second / high;上一快照已是 U 且板数相同 ⇒ 不重报
    - U → Z(或首次出现即 Z)⇒ blowup
    - 某簇龙头 code 变了 ⇒ leader_change(含首次出现龙头 · 上一快照无此簇时不报)
    """
    p_codes = (prev or {}).get("codes") or {}
    out: list[dict[str, Any]] = []
    _reasons = cur.get("reasons") or {}
    _basis = cur.get("assign_basis") or {}
    for code, st in sorted(cur["codes"].items()):
        was = p_codes.get(code)
        cluster = cur["cluster_of"].get(code, "")
        _extra = {
            "reason": _reasons.get(code),
            "assign_basis": _basis.get(code),
            "listed": (cur.get("listed_of") or {}).get(code) or [],
            "held": (cur.get("held") or {}).get(code),
        }
        if st["st"] == "U":
            if was and was.get("st") == "U" and int(was.get("boards") or 0) == st["boards"]:
                continue
            b = st["boards"]
            kind = "first_board" if b <= 1 else ("second_board" if b == 2 else "high_board")
            out.append(
                {
                    "kind": kind,
                    "code": code,
                    "name": st["name"],
                    "boards": b,
                    "cluster": cluster,
                    **_extra,
                }
            )
        elif st["st"] == "Z":
            if was and was.get("st") == "Z":
                continue
            out.append(
                {
                    "kind": "blowup",
                    "code": code,
                    "name": st["name"],
                    "boards": int((was or {}).get("boards") or 0),
                    "cluster": cluster,
                    **_extra,
                }
            )
    p_leaders = (prev or {}).get("leaders") or {}
    for key, ld in cur["leaders"].items():
        old = p_leaders.get(key)
        if old and old.get("code") != ld["code"]:
            out.append(
                {
                    "kind": "leader_change",
                    "code": ld["code"],
                    "name": ld["name"],
                    "boards": ld["boards"],
                    "cluster": ld["cluster"],
                    "from": f"{old.get('code')} {old.get('name')}",
                }
            )
    return out


#: 认线依据不是当天原因时,簇名后面的标(DEC-306)
_BASIS_TAG = {
    BASIS_PRIOR: "(按前次涨停原因)",
    BASIS_FLASH: "(按板块异动快讯)",
    BASIS_NEWS: "(按公告 / 快讯)",
    BASIS_RULED: "(按裁定)",
    BASIS_DRIVER: "(按主驱动)",
}


def format_event_line(e: dict[str, Any]) -> str:
    """DEC-264 G1(用户2026-10-02 拍板格式):`〔原因:… ‖ 簇:…〕` —— 票级涨停原因与簇名**分列**,原因缺印「原因未出」,
    **禁用簇名顶替**(09-29 万科A 戴上「拟收购民族出版社」的病 = 簇级字段印成票级语义)。
    DEC-306:簇 = 一票一源认出的那一簇,依据不是当天原因加「(按前次涨停原因)/(按主驱动)」;无线印「无线 · 挂名「X」」。"""
    reason = str(e.get("reason") or "").strip() or "原因未出"
    cluster = str(e.get("cluster") or "").strip()
    if cluster and e.get("held"):
        cluster += "(原因未出 · 按昨夜归属)"  # #1151 · 快讯指向哪条线在快照 `held` 里
    elif cluster:
        cluster += _BASIS_TAG.get(str(e.get("assign_basis") or ""), "")
    else:
        listed = [str(x) for x in e.get("listed") or [] if x]
        cluster = "无线" + (" · 挂名" + "/".join(f"「{x}」" for x in listed) if listed else "")
    cl = f"〔原因:{reason} ‖ 簇:{cluster}〕"
    base = f"{e['code']} {e.get('name') or ''} {cl}"
    if e["kind"] == "leader_change":
        return f"{base} ← 原龙头 {e.get('from')}"
    if e["kind"] == "blowup":
        return f"{base}" + (f"(原 {e['boards']} 板)" if e.get("boards") else "")
    return f"{base} {e['boards']}板"


def _home_inputs(
    conn: Any, rows: list[dict[str, Any]], d: Any, now: Any
) -> tuple[dict[str, list[Any]], dict[str, dict[str, Any]], Any]:
    """认线的库内输入(DEC-306 v2 · 与夜里同一入口 `home_line.load_evidence / load_drivers`):
    说法 = 截至上一数据日收盘那份 + 收盘后到此刻的快讯 / 公告 + 模型裁定(含今天作战台的)· 主驱动 = 上一数据日之前那行(与昨夜同一行)。
    返 (说法, 主驱动, 上一数据日)· 读失败 ⇒ 那一步不认(如实 warning)."""
    from src.fetch.home_line import _fetch, load_drivers, load_evidence

    codes = sorted({str(r["code"]) for r in rows})
    prev_day = None
    try:
        got = _fetch(
            conn,
            "SELECT max(trade_date) AS d FROM limit_list_daily WHERE trade_date < %(d)s",
            {"d": d},
        )
        prev_day = (got[0] if got else {}).get("d")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 上一数据日读失败 · {type(e).__name__}: {e!s:.120}")
    if prev_day is None:
        return {}, {}, None
    try:
        ev = load_evidence(conn, codes, prev_day, until=now)
    except Exception as e:  # noqa: BLE001 · 说法读失败 ⇒ 只按盘中原因认
        logger.warning(
            f"{TASK_ID} · 认线说法读失败(本轮只按盘中原因认线)· {type(e).__name__}: {e!s:.120}"
        )
        ev = {}
    return ev, load_drivers(conn, codes, prev_day), prev_day


def _prev_snapshot(conn: Any, d: Any) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT data_layer FROM intraday_analysis WHERE task_id = %s AND date = %s "
        "ORDER BY created_at DESC LIMIT 1",
        (TASK_ID, d),
    ).fetchone()
    dl = (row or {}).get("data_layer") if row else None
    return (dl or {}).get("snapshot") if isinstance(dl, dict) else None


def render_limit_watch_lines(
    events: list[dict[str, Any]], n_up: int, n_z: int, top: list[str]
) -> list[str]:
    """卡面段(纯函数 · DEC-245 D8.1 起由「盘中事实卡」宿主与本模块独立卡共用 · 不在两处各写一份)."""
    info: list[str] = [
        f"涨停池 {n_up} · 炸板 {n_z} · 当前簇 top(归属涨停家数):{' · '.join(top) or '—'}"
    ]
    for kind in EVENT_KINDS:
        rows = [e for e in events if e["kind"] == kind]
        if not rows:
            continue
        info.append(
            f"【{_KIND_CN[kind]} {len(rows)}】"
            + " / ".join(format_event_line(e) for e in rows[:CARD_MAX_PER_KIND])
        )
        if len(rows) > CARD_MAX_PER_KIND:
            info.append(
                f"(还有 {len(rows) - CARD_MAX_PER_KIND} 只 · `query_intraday(task_id='{TASK_ID}')`)"
            )
    return info


def _push_card(
    events: list[dict[str, Any]], now: datetime, n_up: int, n_z: int, top: list[str]
) -> str:
    from src.feishu.alerts import _safe_send
    from src.feishu.cards import CardPayload

    hhmm = now.strftime("%H:%M")
    info = render_limit_watch_lines(events, n_up, n_z, top)
    payload = CardPayload(
        template="A",
        urgency="normal",
        title=f"🔥 盘中涨停池 · {hhmm} · 新事件 {len(events)}",
        info_lines=info,
        guidance=[
            "1. **这是事实不是指令**(DEC-233 Q4 · 红线 8):买不买由盘中执行官当场判(买入五行 · DEC-338)—— 执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332) · 现在是记账期(真实下单在用户);本卡不武装腿不下单",
            "2. 簇名与晚上证据包「市场主线页」同一套聚簇;首板 T+1 涨停率 17.5% / 2 板 33.1%(全市场基率 · 只印)",
            "3. 龙头变化 = 归这簇的涨停票里连板最高 / 首封最早 / 封单最厚那只换人了(挂名的不当龙头 · DEC-306)—— 原龙头是否断板去 `query_limit_list_daily` 核",
        ],
        project_action_block=(
            "🔥 **盘中涨停池事实卡**(DEC-233 Q4 · 0-LLM · 每 5 分钟 · 同码同事件当日只报一次)\n\n"
            f"全量与快照:`query_intraday(task_id='{TASK_ID}')`"
        ),
        freshness_grade="realtime",
    )
    return _safe_send(payload, f"limit_watch:{now.date().isoformat()}:{now.strftime('%H%M')}")


#: 宿主这一拍之前、上一次宿主拍之后的开盘段快拍(它们的新事件还没上过卡)
_SQL_CARRIED_OPEN = """
SELECT data_layer->'events' AS ev FROM intraday_analysis
WHERE task_id = %(t)s AND date = %(d)s AND data_layer->>'beat' = %(open)s
  AND created_at > COALESCE((
    SELECT max(created_at) FROM intraday_analysis
    WHERE task_id = %(t)s AND date = %(d)s AND COALESCE(data_layer->>'beat', %(host)s) <> %(open)s
  ), '-infinity')
ORDER BY created_at
"""


def merge_carried_events(
    carried: list[list[dict[str, Any]]], events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """开盘段快拍里没上过卡的事件 + 宿主这一拍的新事件 ⇒ 一份(纯函数 · 按发生先后 · 逐字段相同的只留一条)."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    import json as _json

    for e in [x for batch in carried for x in (batch or []) if isinstance(x, dict)] + list(events):
        sig = _json.dumps(e, ensure_ascii=False, sort_keys=True, default=str)
        if sig in seen:
            continue
        seen.add(sig)
        out.append(e)
    return out


def _carried_open_events(conn: Any, d: Any) -> list[list[dict[str, Any]]]:
    """读开盘段快拍里还没上过卡的事件(读失败 ⇒ 空 + warning:只少端上卡的那几条,快照与差分不受影响)."""
    try:
        rows = conn.execute(
            _SQL_CARRIED_OPEN, {"t": TASK_ID, "d": d, "open": BEAT_OPEN, "host": BEAT_HOST}
        ).fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"{TASK_ID} · 开盘段快拍事件读失败(这几条不上卡 · 快照照落)· {type(e).__name__}: {e!s:.120}"
        )
        return []
    return [list((r or {}).get("ev") or []) for r in rows]


def run_intraday_limit_watch(
    now: datetime | None = None, *, push: bool = True, beat: str = BEAT_HOST
) -> dict[str, Any]:
    """一次扫描:今日池 → 聚簇(+ 盘中临时簇)→ 与上一快照比 → 新事件推卡 + 落快照 · 返如实计数.

    `beat=BEAT_OPEN`(开盘段快拍)只落快照;宿主那一拍(`BEAT_HOST`)把上一次宿主拍之后快拍里的新事件一并放进 `segment.events`。"""
    n = now or now_cn()
    if not (SCAN_FROM <= n.time() <= SCAN_TO):
        return {"skipped": "outside_window", "at": n.isoformat(timespec="minutes")}
    d = n.date()
    from src.fetch import ifind_limit_pool as pool

    try:
        pools = pool.fetch_pools(d, live=True, statuses=("U", "Z"))
    except pool.LimitPoolNotReadyError as e:
        logger.info(f"{TASK_ID} · {n:%H:%M} 今日池未就绪 · skip · {e}")
        return {"skipped": "pool_not_ready", "at": n.isoformat(timespec="minutes")}
    rows = scrub_placeholder_reasons(pool.build_rows(d, pools))
    if not rows:
        return {"at": n.isoformat(timespec="minutes"), "n_rows": 0, "events": 0}
    codes = sorted({str(r["code"]) for r in rows})
    with db_session() as conn:
        rows = pool.floor_live_limit_times(rows, pool.load_prev_up(conn, d))
        concept_rows = [dict(r) for r in conn.execute(_SQL_CONCEPTS, {"codes": codes}).fetchall()]
        clusters, _broad = build_clusters(rows, concept_rows)
        # 🔴 DEC-307 题材 = 线:盘中的「簇」也是题材(与夜里主线页同一把尺 · 键 = 题材键 · 昨夜在场的题材照样可归)
        from src.fetch.market_theme import theme_clusters_for

        clusters = theme_clusters_for(conn, d, rows, concept_rows, clusters)
        prev = _prev_snapshot(conn, d)
        evidence, drivers, prev_day = _home_inputs(conn, rows, d, n)
        # 🔴 #1157 盘中临时簇(同一首个原因词打头 ≥3 家)· #1151 原因未出按昨夜归属(`night_until`)
        clusters, cur, _temps = settle_temp_clusters(
            rows,
            clusters,
            prev,
            now=n,
            evidence=evidence,
            drivers=drivers,
            today=d,
            night_until=prev_day,
        )
        clusters = order_by_home(clusters, cur["cluster_of"], cur["codes"])
        carried = _carried_open_events(conn, d) if beat == BEAT_HOST else []
    events = diff_events(prev, cur)
    card_events = merge_carried_events(carried, events) if carried else events
    n_up = sum(1 for r in rows if r.get("limit_status") == "U")
    n_z = sum(1 for r in rows if r.get("limit_status") == "Z")
    n_home: dict[str, int] = {}
    for c, name in cur["cluster_of"].items():
        if cur["codes"].get(c, {}).get("st") == "U":
            n_home[name] = n_home.get(name, 0) + 1
    top = [f"{cl.name} {n_home.get(cl.name, 0)}" for cl in clusters[:5]]
    pushed = None
    if card_events and push and beat == BEAT_HOST:
        try:
            pushed = _push_card(card_events, n, n_up, n_z, top)
        except Exception as e:  # noqa: BLE001 · 推卡失败要留痕
            logger.error(f"{TASK_ID} · 推卡失败 · {type(e).__name__}: {e!s:.150}")
            pushed = "failed"
    try:
        from src.fetch.intel_jobs import insert_local_fetch

        insert_local_fetch(
            date=d,
            task_id=TASK_ID,
            category="limit_up",
            scope="global",
            stock_codes=codes,
            themes=[cl.name for cl in clusters[:8]],
            data_layer={
                "source": "mcp_real",
                "at": n.isoformat(timespec="minutes"),
                # #1151 · 拍别:open = 开盘段快拍(只落快照 · 新事件由宿主下一拍端上卡)· host = 宿主那拍
                "beat": beat,
                "snapshot": cur,
                "events": events,
                "clusters": [
                    {
                        "name": cl.name,
                        "key": cl.key,
                        "n_up": len(cl.hit),
                        "n_z": len(cl.blowup),
                        "n_home": n_home.get(cl.name, 0),
                        "labels": cl.labels[:4],
                    }
                    for cl in clusters[:12]
                ],
            },
            analysis_layer={
                "n_up": n_up,
                "n_z": n_z,
                "n_events": len(events),
                "n_carried_from_open": len(card_events) - len(events),
                "n_temp_clusters": len(cur.get("temp_clusters") or []),
                "pushed": pushed,
            },
            meta_layer={
                "version": "v1",
                "dec": "DEC-233 Q4",
                "semantics": "盘中涨停池事实卡 · 只印不武装不下单 · 簇口径与市场主线页同源 · 票级认线 = 一票一源(DEC-306) · 盘中临时簇 = 同一首个原因词打头 ≥3 家(#1157) · 原因未出按昨夜归属(#1151)",
            },
            data_freshness="L1",
        )
    except Exception as e:  # noqa: BLE001 · 落库失败要说出来(去重靠它)
        logger.error(f"{TASK_ID} · 落库失败 · {type(e).__name__}: {e!s:.150}")
    logger.info(
        f"{TASK_ID} · {n:%H:%M} [{beat}] 池 U{n_up}/Z{n_z} · 簇 {len(clusters)} · 新事件 {len(events)}"
        f"(连同快拍 {len(card_events)})· 临时簇 {[t['name'] for t in cur.get('temp_clusters') or []]} · 推卡 {pushed}"
    )
    return {
        "at": n.isoformat(timespec="minutes"),
        "n_up": n_up,
        "n_z": n_z,
        "clusters": len(clusters),
        "events": len(events),
        "beat": beat,
        "pushed": pushed,
        # DEC-245 D8.1 · 宿主「盘中事实卡」渲染本段用(events 空 = 本轮无新事件 · 池数照给)
        # `sealed_codes` = 当前快照里封住的票(st='U')—— 每只都已在某一轮以 新首板 / 新二板 / 新高位板 报过;
        # 宿主据它不在「异动」段重印同一只票的「新进强档」首见行(DEC-283 第二档 G14 晚封首板进读数桶后的重复)
        # 宿主那拍:`events` = 上一次宿主拍之后开盘段快拍里的新事件 + 本拍新事件(#1151 · 快拍不推卡,事件不丢)
        "segment": {
            "events": card_events,
            "n_up": n_up,
            "n_z": n_z,
            "top": top,
            "sealed_codes": sorted(c for c, st in cur["codes"].items() if st.get("st") == "U"),
        },
    }


@scheduled_job(
    trigger="cron",
    operation="intraday_limit_watch_open",
    trading_day_only=True,
    hour=9,
    minute=OPEN_FAST_MINUTES,
    day_of_week="mon-fri",
)
def job_intraday_limit_watch_open() -> dict[str, Any]:
    """开盘段快拍(#1151 · 09:30 ~ 09:45 宿主不拍的分钟每分钟一拍 · 只落快照不推卡 · 新事件由宿主 :02 档下一拍端上卡).

    原 09:35 起 5 分钟一拍、首拍 09:37 原因常空 ⇒ 开盘那波涨停的归属与家数前 7 分钟没有快照、执行官 / 线脉搏读到的是空或原因未出那版。"""
    return run_intraday_limit_watch(push=False, beat=BEAT_OPEN)


@scheduled_job(
    trigger="cron",
    operation="intraday_limit_watch_open_ten",
    trading_day_only=True,
    hour=10,
    minute=OPEN_FAST_TEN,
    day_of_week="mon-fri",
)
def job_intraday_limit_watch_open_ten() -> dict[str, Any]:
    """开盘段快拍的 10:00 那一拍(W2b · 与 `job_intraday_limit_watch_open` 同一个函数 · 只落快照不推卡)."""
    return run_intraday_limit_watch(push=False, beat=BEAT_OPEN)


__all__ = [
    "BEAT_HOST",
    "BEAT_OPEN",
    "EVENT_KINDS",
    "OPEN_FAST_MINUTES",
    "OPEN_FAST_TEN",
    "TASK_ID",
    "TEMP_CLUSTER_MIN_UP",
    "diff_events",
    "first_theme_word",
    "format_event_line",
    "job_intraday_limit_watch_open",
    "job_intraday_limit_watch_open_ten",
    "merge_carried_events",
    "night_home",
    "render_limit_watch_lines",
    "run_intraday_limit_watch",
    "settle_temp_clusters",
    "temp_reason_clusters",
]
