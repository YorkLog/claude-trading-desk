"""点火线索簇面 —— DEC-203 反馈回路的落点(2026-08-30 ·用户(略))

## 它补的是哪条断腿

DEC-203 的 F0 设计是**三段**,系统只实现了前两段:

| 段 | 内容 | 状态 |
|---|---|---|
| 研究池 | 主线直通 / user_self · **入围权归产业研究**(信号不能提名也不能踢出) | ✅ |
| 点火池 | 点火席 / 涨停结构 / LHB聚焦 / 建仓签名(DEC-263 起 · 原「足迹」)· 信号自己入围(`资金z证据` 已随 DEC-212 §1.1 退役)| ✅ |
| **反馈回路** | **点火池 − 研究池 = 研究线索 → 触发口①「进研究池」** | 🔴 **空的** |

实测 @2026-08-28:研究池 54 只 · 点火池 228 只 · **差集 215 只没有任何去处** ——
既不能买(要研究背书),又不回流给研究。

于是长出了 `f0_nomination._mechanical_rows` 这个**第三池**:用三道机械闸自己挑 12 只
直接塞进庭的桌面,绕过研究背书。那正是用户说的(略)——
**补丁修好了症状(庭有票可看),把病治坏了(机械信号获得了买入通道)**。本模块接回正路。

## 为什么聚成「簇」而不是给一串票

研判场的**新簇立项位** ≤3/晚,它要决定的是「今晚给哪个**新簇**立项深研」——
它要的是**簇不是票**。215 只散票对它没用;
「今天 `TOF镜头`(11 只成员)里点了 5 只、而它不在任何**已认识的**主线里」才是一条线索
(已认识 = `active` ∪ `parked`,见 `_SQL_KNOWN_MEMBERS` 的极性说明 · DEC-220)。

⇒ 这也是上一轮接进来的 **363 个 iFinD 环节级板块**(成员数中位 11 · 比 tushare 细 9 倍)
的第一个真消费方,而且是**会改变买什么**的消费方(哪个簇被立项 → 谁成为 key_stock → 买谁)。

## 🔴 不否决、不提权(结构保证,不是承诺)

- **两个读方(DEC-227 · 2026-09-11用户拍板):研判场(新簇立项位)+ 裁决庭** —— 簇的上桌成员是候选面第三项,**上桌 ≠ 资格**:三道动作闸(红旗 hard / D0 / T≤10)一条不动;本表任何一行都不构成买入资格,只是庭必答的证据。
- **不截断**:全量落库(数据供应);排序只决定**呈现顺序**,挑哪 ≤3 个是研判场的判断。
- **已在已认识主线(`active` ∪ `parked`)里的簇照样落库**,只是标 `in_active_direction`
  —— 不删行,让读方自己看。
- ⚠️ **`n_ignited` 是四类来源的并集,不是「涨停了几只」**(`_IGNITION_SRC`)——
  证据包那一页已按 `pending_work #465` 拆成两栏并改叫「入池」,并按 `#495` 把栏名订正为
  **「涨停结构入池」**(= 入池来源分类)+ 另开一栏 **「当日真涨停」**(直取 `limit_list_daily`);
  本表的列名 `n_ignited` / `ignite_ratio` **没改**(改列名要迁移 + 全链读方同步),
  **裸引这两列之前先看那一页的口径行**。
- 🔴 成员两列(A4 · `#566` ② · 0249 expand / 0251 contract):`hit_codes` = 入池码(`lead_score` 的分子);
  `all_member_codes` = 20:12 那一刻的板块**全体成员**快照(`ths_concept_member` 是覆盖写快照,不落这里历史就没了)。
  旧列 `member_codes` 名为成员实为入池码,0249 起停写、0251 删。
- 🔴 簇页去重(`#620`):同两只票常同时挂在几个宽窄不一的概念上(液冷服务器 / 东数西算入池码完全相同)⇒
  `dedup_cluster_rows` 让后簇并入前簇,不另占 top-N 的席位(分不叠加 · 读方印「并入」)。
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 点火池的来源标记(与 `evidence_pack_render` 的 `_tag()` 字面量同源 —— 改那边必须改这里)
# 🔴 ISSUE-0823B(2026-08-31):`资金分位` → `资金z证据`(口径从 em/ths 源值分位换成四档合成 z)
# 🔴 DEC-212 §1.1 / PLAN 3.10(2026-09-03 · W3-B 退役第九源 · 本行由 W3-A 同批删):
#    `资金z证据` **已从 F0 的 `_tag` 里退役** —— 资金 z 在 1/5/10/20 日窗零增量,
#    与当日涨跌 ρ=0.354、与次日 ρ=0.009,是价格的**同期镜像**不是前瞻量(lane-L11 F-03)。
#    留着这个字面量 = 一个永远匹配不到的死判据(九源已变八源),而它长得像还在生效。
#    ⚠️ 合并序 W3-B 先于本工单 ⇒ 落 main 时上游已不再产这个标。
_IGNITION_SRC = ("点火席", "涨停结构", "LHB聚焦", "建仓签名")  # DEC-263:足迹 → 建仓签名
#: 研究池的来源标记(入围权归产业研究)
_RESEARCH_SRC = ("主线直通", "user_self")
#: 一只票不成簇 —— 至少两只同概念才叫「这个环节在点」
_MIN_IGNITED = 2
#: 簇页去重(`#620`):后簇入池码有 ≥ 这个比例已在前面保留簇的桌上 ⇒ 并入,不另占一席
DEDUP_OVERLAP_MIN = 0.5
#: 每簇上桌成员上限(DEC-227 · 并入后仍 ≤ 这个数)
SEATS_PER_CLUSTER = 5

_SQL_DAY_STRENGTH = """
WITH q AS (
  SELECT code, trade_date, close,
         LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
    FROM daily_quotes
   WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
     AND trade_date >= %(d)s::date - 20 AND close IS NOT NULL
), last AS (
  SELECT DISTINCT ON (code) code, trade_date, close, prev_close
    FROM q ORDER BY code, trade_date DESC
)
SELECT l.code, l.trade_date,
       CASE WHEN l.prev_close > 0 THEN (l.close / l.prev_close - 1.0) * 100.0 END AS pct,
       EXISTS (SELECT 1 FROM limit_list_daily u
                WHERE u.code = l.code AND u.trade_date = l.trade_date AND u.limit_status = 'U') AS limit_up
  FROM last l
"""


def kb_known_chain_dirs(
    dirs: list[str], *, active: set[str], aliases: set[str], retired: set[str]
) -> list[str]:
    """KB 链图目录里哪些算「已认识」的 (b) 段(纯函数 · `#464` ① · `#924` ④).

    (a) 段已覆盖的(active 方向 · 异名 / 母文档目标)不重复;**已退役方向不算** —— (b) 段原意是
    「parked / 未落库」(研判场那一席已经花过了),退役 = 研究判过「这条死了」,市场重新点火正是新证据,该上桌。
    """
    return [d for d in dirs if d not in active and d not in aliases and d not in retired]


def load_day_strength(
    conn: Any, codes: list[str], as_of: date
) -> dict[str, tuple[bool, float | None]]:
    """`{code: (当日真涨停, 当日涨跌幅%)}` · 取 ≤ as_of 的最近一根日线(周日庭 = 周五)· 读不到的码不在返回里."""
    if not codes:
        return {}
    out: dict[str, tuple[bool, float | None]] = {}
    for r in conn.execute(_SQL_DAY_STRENGTH, {"codes": sorted(codes), "d": as_of}).fetchall():
        pct = r.get("pct")
        out[str(r["code"])] = (bool(r.get("limit_up")), float(pct) if pct is not None else None)
    return out


def order_by_strength(
    codes: set[str] | list[str], strength: dict[str, tuple[bool, float | None]]
) -> list[str]:
    """入池码 → 按当日强度降序(真涨停 → 当日涨幅 → 代码)· 无强度读数的排最后 · 纯函数(`#701`)."""

    def _key(c: str) -> tuple[int, int, float, str]:
        s = strength.get(c)
        if s is None:
            return (1, 1, 0.0, c)
        limit_up, pct = s
        return (0, 0 if limit_up else 1, -(pct if pct is not None else float("-inf")), c)

    return sorted({str(c) for c in codes}, key=_key)


_SQL_SHORTLIST = "SELECT code, sources FROM shortlist_daily WHERE trade_date = %(d)s"

_SQL_CONCEPTS = """
SELECT i.ts_code, i.name, i.specificity, count(m.code) AS n_members,
       array_agg(m.code) AS members
FROM ths_concept_index i
JOIN ths_concept_member m ON m.concept_code = i.ts_code
WHERE i.type = 'N' AND i.theme_class = 'industry'
GROUP BY i.ts_code, i.name, i.specificity
"""

#: 🔴 **本查询是「反向极性」的读方 —— 它问的不是「哪些方向在服役」,而是「这个簇是不是已经认识」**
#  ⇒ 判据必须是 `status <> 'retired'`,**不是** `status = 'active'`。
#  DEC-220 §1.4 写「读侧零改动是刻意的:全仓读方一律 `status='active'` ⇒ 加 `parked` 后自动排除」——
#  那句话对**正向**读方(点火榜 / 候选面 / 事件哨兵 / 证据包:「今天该看哪些方向」)全部成立,
#  唯独漏了这一处**反向**读方:对它,「自动排除 parked」等于**每晚把一条周日刚降级的方向
#  重新当成全新簇推给研判场**,而研判场的新簇立项位只有 ≤3/晚(浪费一个满血席位)。
#  🔑 `parked` 的语义是「论点没死、只是这周排不进前 10」⇒ **它当然是「已经认识的」**。
#  ⚠️ 这不是过滤:命中的簇**照样落库**,只是 `in_active_direction` 有值(见下面 `in_dir` 的注释)。
#  同族先例:`pending_work #464`(KB 里已深研但未落 PG 的方向被当成全新簇重推)。
#
# 🔴 **「方向内」在这个反向读方里,不能照抄 D6 的那个并集**(2026-09-09 · `#496` 核后订正)
#
# DEC-218 **D6** 写「方向内 = `key_stocks` ∪ 链图全节点 ∪ 映射概念成员
# (`parallel_sectors.concept_code` → `ths_concept_member`)」。`#496` 据此报本查询漏了第三段。
# **照字面补上之后现查一遍,发现补错了方向** —— 数字在这里:
#
# | 判据 | 「方向内」去重票数 | @2026-09-08 线索页「新簇候选」 |
# |---|---|---|
# | 只读 `key_stocks`(原实现) | 66 | 258 / 356 |
# | 并上全部映射概念成员(照 D6 字面) | **3,399**(全市场 61%) | **6 / 356** |
#
# 翻面的 252 个里肉眼可见地错:「食用油」「白糖」→ `poultry_supply_gap`、「铜冶炼」→
# `precious_metals_chain`、「玉米」「粮食概念」→ `agrochem_supply_reset`。
# 根因不在实现,在**同一句话在两个方向上代价相反**:
#
# 🔑 **D6 的「方向内」是给候选面用的**(哪些票**可以**上庭)—— 那里多收一只的代价是庭多看一眼;
#    本查询是**反向**读方(这个簇**是不是已经认识**)—— 这里多收一只的代价是
#    **一条真线索被藏掉,研判场根本看不到它**,而新簇立项位只有 ≤3/晚。
#    (本文件头部那句「偏向不标已覆盖」说的就是这个,`#496` 之前它只被写成了一句注释。)
#
# 而映射概念的宽度现查是 **1 ~ 1,035 成员、中位 71**(`华为产业链 885806.TI` 一个就 1,035 只);
# 那些行自己的 `concept_code_basis` 还写着「**映射只为让雷达对本环可见,禁作本环资金确认**」
# 「101 成员是全市场预制菜口径,绝大多数与禽无关」—— **研究层写映射时就没打算拿它当成员集**。
#
# ⇒ 本查询取两段,**不取概念成员**:
#   ① `key_stocks`(方向自己点名的 66 只 · 高精度)· 成员重叠 ≥2 才算覆盖(原门槛不变);
#   ② **概念代码本身相等**(见 `_SQL_KNOWN_CONCEPTS`)—— 这个簇**就是**该方向的某一环,
#      是定义级判定不是统计推断,不受「≥2 只」管,也不受宽度影响。
# ⚠️ 「链图全节点」仍读不到(住在 KB 散文里,本 job 是 0-LLM)· 已知边界,不硬解析自由文本。
_SQL_KNOWN_MEMBERS = """
SELECT direction_key, status, ks->>'code' AS code, 'key_stocks' AS via
FROM active_directions, jsonb_array_elements(key_stocks) ks
WHERE status <> 'retired' AND retired_at IS NULL AND COALESCE(ks->>'code', '') <> ''
"""


#: 成员重叠算「已在方向内」的最少只数(原门槛不变 · 1 只重叠不算)
MEMBER_COVER_MIN = 2
MEMBER_COVER_KEY_MIN = 2


def member_coverage(
    members: set[str], hit: set[str], known_map: dict[str, tuple[str, str]]
) -> tuple[str | None, str | None]:
    """靠成员重叠判「这个簇是不是已经被某条方向认识」(纯函数)· 返 (direction_key | None, basis | None).

    ≥ `MEMBER_COVER_MIN` 只成员落在同一条方向上,**且**(其中至少一只今天就在本簇点火名单里〔`hit` · 同向〕,
    或其中 ≥ `MEMBER_COVER_KEY_MIN` 只是该方向的 `key_stocks`)才算覆盖。
    🔴 `pending_work #975` ②(2026-10-19):只挂在链图上、今天也没跟着动的两只成员,不足以说「这个簇已经认识」——
       「飞行汽车(eVTOL)886066.TI」138 只成员 17 只真涨停,只因 002074 / 688559 两只链图成员(都不是 key、当日不同向)
       就被标「已在 solid_state_battery_chain 内」,进不了新簇候选(研判场三席同报)。错标覆盖 = 把一条真线索藏掉,
       与本文件「偏向不标已覆盖」同一个方向。
    🔴 同日夜首跑(20:12)同形复发:「key ≥1」放进了同一种弱覆盖 —— 飞行汽车(eVTOL)19 只点火只凭电芯材料方向 1 只
       核心股(当日没动 · 19 只里没有该方向成员)被标「已在 battery_cell_material_repricing 内」,量子科技 13 只 / 独角兽 12 只
       同样只凭 1 只 key ⇒ 宽概念里含某方向一只核心股是常态,不说明这次点火是那条方向在动;key 门改 ≥2(毫米波雷达 key 7 ·
       数据存储 key 3 · 信创 / 文化传媒 key 2 照旧算覆盖)。
    """
    covered = [known_map[x][0] for x in members if x in known_map]
    if not covered:
        return None, None
    top_dir = max(set(covered), key=covered.count)
    n = covered.count(top_dir)
    if n < MEMBER_COVER_MIN:
        return None, None
    mine = [x for x in members if x in known_map and known_map[x][0] == top_dir]
    key_n = sum(1 for x in mine if known_map[x][1] == "key_stocks")
    hit_n = sum(1 for x in mine if x in hit)
    if hit_n == 0 and key_n < MEMBER_COVER_KEY_MIN:
        return None, None
    # 凭几只成员重叠算进去的 —— 印出来才知道这条覆盖标硬不硬;来源可能是 key_stocks / chain / kb_chain:<目录>
    vias = sorted({known_map[x][1] for x in mine})
    return top_dir, f"members:{n}@{'+'.join(vias) or 'key_stocks'}(key {key_n} · 今日同向 {hit_n})"


#: `#719`(2026-09-23 · 尿素簇 000912 泸天化 = 2026-09 退役方向 nitrogen_fert_export_reset 的 key_stock):
#: 退役方向**不算覆盖**(它已不在研究面),但它是「认识过又放弃的」—— 不标出来,研判场会把刚退役的论点当新发现重新立项。
#: 只看近 `RETIRED_LOOKBACK_DAYS` 天退役的(更早的退役与今天的簇多半已无关)。
RETIRED_LOOKBACK_DAYS = 120
#: 🔴 2026-11-12(研判场 11-04 夜首见 · 钨簇标成 copper_supply_chain):「曾属退役方向」只按**当晚真点火的票**(`hit`)数交集,
#:   且至少这么多只点火票落在**同一条**退役方向才标 —— 原按概念全体成员数、1 只重叠就标,标出来的多是不相干的方向
RETIRED_HINT_MIN_HITS = 2
#: 退役方向里排除「市场主线簇激活」空壳(`campaign_type='market_mainline'` · DEC-233 Q2 激活≠下注 · 11-11 #1139 ② 批量清掉的那批):
#:   它们不是「认识过又放弃的论点」,提示给立项席只会误导(11-11 行:智谱AI → metaverse_concept_cluster 等)
_SQL_RETIRED_MEMBERS = """
SELECT direction_key, retired_at::date AS retired_on, ks->>'code' AS code
FROM active_directions, jsonb_array_elements(key_stocks) ks
WHERE status = 'retired' AND retired_at >= now() - (%(days)s || ' days')::interval
  AND campaign_type IS DISTINCT FROM 'market_mainline'
  AND COALESCE(ks->>'code', '') <> ''
"""


def retired_hint(
    hit: Iterable[str], retired_map: Mapping[str, list[tuple[str, str]]]
) -> str | None:
    """曾属退役方向的提示(纯函数)· `hit` = 当晚点火进池的成员 · `retired_map` = {码: [(退役方向 key, 退役日)…]}.

    至少 `RETIRED_HINT_MIN_HITS` 只点火票落在同一条退役方向才标;多条方向都够数 ⇒ 取点火票最多的(同数按 key 排序取第一)。
    """
    groups: dict[tuple[str, str], list[str]] = {}
    for x in hit:
        for dk, ron in retired_map.get(str(x), []):
            groups.setdefault((str(dk), str(ron)), []).append(str(x))
    ok = {k: v for k, v in groups.items() if len(set(v)) >= RETIRED_HINT_MIN_HITS}
    if not ok:
        return None
    (dk, ron), xs = min(ok.items(), key=lambda kv: (-len(set(kv[1])), kv[0]))
    xs = sorted(set(xs))
    return f"retired_hint:{dk}@{ron}·hits:{len(xs)}({'+'.join(xs[:3])})"


#: 方向的映射概念代码集(`concept_code` → direction_key)· **定义级**覆盖判定:
#: 本簇的 `concept_code` 本身就是某条方向的一环 ⇒ 它当然在那条方向内(不需要数成员,
#: 也不受该概念有多宽影响 —— 判的是「这一环有没有人在做」,不是「这些票算不算数」)。
#: 🔴 `#519`(2026-09-10):声明 `radar_only` 的映射**不算**定义级覆盖 —— 研究层写映射时已声明它只喂雷达、
#:    成员绝大多数与本链无关(poultry「预制菜 885951.TI」101 只,禽相关 0 只);把它当「这个簇已认识」
#:    会把一条真线索藏掉,与 `#496` 同一个代价方向。
_SQL_KNOWN_CONCEPTS = """
SELECT DISTINCT ps->>'concept_code' AS concept_code, ad.direction_key
FROM active_directions ad,
     jsonb_array_elements(COALESCE(ad.parallel_sectors, '[]'::jsonb)) ps
WHERE ad.status <> 'retired' AND ad.retired_at IS NULL
  AND COALESCE(ps->>'concept_code', '') <> ''
  AND (ps -> 'radar_only') IS DISTINCT FROM 'true'::jsonb
"""


def lead_score(n_ignited: int, n_members: int, specificity: float | None) -> float:
    """点火**密度** × 信息量 × 规模的对数.

    🔑 **为什么不是「点火只数」排序**:1,000 只的宽概念随便都有 20 只在点(ratio 0.02),
    而 11 只的环节板块点了 5 只(ratio 0.45)才是真信号。只按只数排,宽板块永远赢,
    而宽板块**恰恰是最没有立项价值的**(它不指向一个可深研的环节)。

    实算对照:11 只板块点 5 只 → 5.0 · 1,000 只板块点 20 只 → 0.10(差 50 倍)。
    """
    if not n_members or n_ignited < 1:
        return 0.0
    ratio = n_ignited / n_members
    spec = float(specificity) if specificity is not None else 0.0
    return round(ratio * spec * math.log1p(n_ignited), 4)


def dedup_cluster_rows(rows: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
    """纯函数:已按 `lead_score` 降序的簇行 → 去重后 ≤ top_n 簇(`pending_work #620` · A4).

    并入判据(任一即并):
    ① 本簇入池码(`hit_codes`)≥ `DEDUP_OVERLAP_MIN` 已在前面保留簇的桌上 ⇒ 并进重叠最多的那个保留簇;
    ② 与某个保留簇同属一条已知方向(`in_active_direction` 相等且非空)⇒ 并进它。
    并入 = **不另占一席**:本簇记进保留簇的 `merged`(带并入理由与它自己的分),入池码并进 `hit_union`,
    上桌成员 `seat_codes` 仍 ≤ `SEATS_PER_CLUSTER`(保留簇自己的先上,再按并入顺序补)。
    `lead_score` **不叠加** —— 分只属于它自己那个簇,叠加就是 `#620` 说的「重叠成员被重复计入」。
    保留满 top_n 之后仍继续看后面的行:重叠的照样并入(读方要知道它被并了),不重叠的就是排不上。
    """
    kept: list[dict[str, Any]] = []
    for r in rows:
        hit = [str(c) for c in (r.get("hit_codes") or [])]
        target: dict[str, Any] | None = None
        reason = ""
        seated = {c for k in kept for c in k["seat_codes"]}
        if hit and seated:
            overlap = sum(1 for c in hit if c in seated) / len(hit)
            if overlap >= DEDUP_OVERLAP_MIN:
                target = max(kept, key=lambda k: sum(1 for c in hit if c in k["seat_codes"]))
                reason = f"入池码 {overlap:.0%} 已在桌上"
        _dir = r.get("in_active_direction")
        if target is None and _dir:
            target = next((k for k in kept if k.get("in_active_direction") == _dir), None)
            reason = f"同属方向 {_dir}"
        if target is not None:
            target["merged"].append(
                {
                    "concept_code": r.get("concept_code"),
                    "concept_name": r.get("concept_name"),
                    "lead_score": r.get("lead_score"),
                    "reason": reason,
                }
            )
            for c in hit:
                if c not in target["hit_union"]:
                    target["hit_union"].append(c)
                if c not in target["seat_codes"] and len(target["seat_codes"]) < SEATS_PER_CLUSTER:
                    target["seat_codes"].append(c)
            continue
        if len(kept) >= top_n:
            continue
        kept.append(
            {**r, "seat_codes": hit[:SEATS_PER_CLUSTER], "hit_union": list(hit), "merged": []}
        )
    return kept


def run_ignition_cluster_leads(as_of: date) -> dict[str, Any]:
    """0-LLM · 幂等(按 (trade_date, concept_code) upsert)· 只读 shortlist 不写 shortlist。"""
    with db_session() as conn:
        rows = conn.execute(_SQL_SHORTLIST, {"d": as_of}).fetchall()
        if not rows:
            logger.info(f"ignition_cluster_leads · {as_of} 无 shortlist 行,跳过")
            return {"as_of": str(as_of), "skipped": "no_shortlist"}
        ignited: set[str] = set()
        research: set[str] = set()
        for r in rows:
            src = str(r["sources"] or "")
            code = str(r["code"])
            if any(k in src for k in _IGNITION_SRC):
                ignited.add(code)
            if any(k in src for k in _RESEARCH_SRC):
                research.add(code)
        # 🔴 差集:点火了、但研究池没有它 —— 这才是「研究还没看过的东西」
        lead_codes = ignited - research
        # `#719` · 近 RETIRED_LOOKBACK_DAYS 天退役方向的 key_stocks → {code: [(direction_key, retired_on)]}
        #   读失败只丢「曾属退役方向」提示,不丢簇(留痕)
        retired_map: dict[str, list[tuple[str, str]]] = {}
        try:
            with conn.cursor() as cur_r:
                cur_r.execute(_SQL_RETIRED_MEMBERS, {"days": str(RETIRED_LOOKBACK_DAYS)})
                for rr in cur_r.fetchall():
                    d_ = (
                        rr
                        if isinstance(rr, dict)
                        else {"direction_key": rr[0], "retired_on": rr[1], "code": rr[2]}
                    )
                    retired_map.setdefault(str(d_["code"]), []).append(
                        (str(d_["direction_key"]), str(d_["retired_on"]))
                    )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"ignition_cluster_leads · 退役方向成员读取失败(提示缺位)· {type(e).__name__}: {e!s:.100}"
            )
        # `#701` · 上桌成员按当日强度截断(读失败只丢排序依据,不丢簇;如实登记)
        strength: dict[str, tuple[bool, float | None]] = {}
        strength_err: str | None = None
        try:
            strength = load_day_strength(conn, sorted(lead_codes), as_of)
        except Exception as e:  # noqa: BLE001 · 排序依据读不到 ⇒ 退回代码序并留痕,不让簇页空
            strength_err = f"{type(e).__name__}: {e!s:.80}"
            logger.warning(
                f"ignition_cluster_leads · 当日强度读取失败(上桌成员退回代码序)· {strength_err}"
            )
        # ⚠️ 变量名保持 `known_map`(不是 `active_map`)—— 它现在含 `parked`,
        #   叫 active 会让下一个人以为「只有服役中的方向在这里」。
        # {code: (direction_key, via)} —— `via` 记「凭什么算这条方向的成员」,
        # 落进 `in_direction_basis`(0240)让覆盖标的硬度每晚可见,不必等下一次审计。
        known_map: dict[str, tuple[str, str]] = {
            str(r["code"]): (str(r["direction_key"]), str(r["via"]))
            for r in conn.execute(_SQL_KNOWN_MEMBERS).fetchall()
        }
        # 🔴 `#464` ①(2026-09-11):D6 的第二段「链图全节点」—— 头注原写「住在 KB 散文里读不到」,
        #   而 `direction_ignition` 早已按锚解析链图(`#466` / `#515` / `#521` 三条把口径钉死)⇒ 直接复用,
        #   不另写第二份解析。活标本:2026-08-30 ICR 深研过的 seed_gmo_food_security 只在 KB 链图里
        #   (「未落库」),09-07 被当成全新簇再推一遍,浪费研判场一个满血席位。
        #   两段:(a) active 方向链图节点(via='chain');(b) **KB 里有链图目录、PG 里没有对应方向**的
        #   (parked / 未落库)—— 同样算「已认识」(研判场那一席已经花过了),via 记 `kb_chain:<目录>`。
        #   任何一段读失败只少那一段,不动 key_stocks 那一段(旁路范式)。
        try:
            from src.fetch.direction_ignition import (
                CHAIN_KEY_ALIASES,
                CHAIN_KEY_SCOPED_ALIASES,
                CHAIN_ROOT,
                extract_codes,
                load_direction_members,
            )

            _active_keys: set[str] = set()
            for dm in load_direction_members(conn):
                _active_keys.add(dm.key)
                for _code, _srcs in dm.members.items():
                    if "chain" in _srcs and _code not in known_map:
                        known_map[_code] = (dm.key, "chain")
            _pg_keys = {
                str(r["direction_key"])
                for r in conn.execute(
                    "SELECT direction_key FROM active_directions WHERE status <> 'retired'"
                ).fetchall()
            }
            # 🔴 2026-10-14(`pending_work #924` ④):(b) 段原意是「parked / 未落库」,而补集写成了「PG 里 ≠ retired 之外」
            #    ⇒ **已退役**方向的 KB 链图成员也被算「已认识」:10-13 新簇线索页把「预警机」标「已在方向
            #    kb_chain:defense_military_chain 内」,而该方向 10-07 已 retired。退役 = 研究判过「这条死了」,
            #    市场重新点火正是新证据 —— 该上桌(多上桌是安全方向 · 证据摆全)。
            _retired_keys = {
                str(r["direction_key"])
                for r in conn.execute(
                    "SELECT direction_key FROM active_directions WHERE status = 'retired'"
                ).fetchall()
            }
            _alias_targets = set(CHAIN_KEY_ALIASES.values()) | set(
                CHAIN_KEY_SCOPED_ALIASES.values()
            )
            _kb_dirs = kb_known_chain_dirs(
                [p.parent.name for p in sorted(CHAIN_ROOT.glob("*/chain.md"))],
                active=_active_keys,
                aliases=_alias_targets,
                retired=_retired_keys,
            )
            for _d in _kb_dirs:
                _p = CHAIN_ROOT / _d / "chain.md"
                try:
                    _codes = extract_codes(_p.read_text(encoding="utf-8"), anchored_only=True)
                except OSError as e:
                    # 这条链的成员会被当成「方向外」⇒ 多上桌,不是少 · 仍要留痕
                    logger.warning(
                        f"ignition_cluster_leads · 链图读不出 {_d} · {type(e).__name__}: {e}"
                    )
                    continue
                _via = "chain" if _d in _pg_keys else f"kb_chain:{_d}"
                _key = _d if _d in _pg_keys else f"kb:{_d}"
                for _code in _codes:
                    if _code not in known_map:
                        known_map[_code] = (_key, _via)
        except Exception as e:  # noqa: BLE001 · 链图段读不到只少这一段
            logger.warning(f"ignition_cluster_leads · 链图已知面读取失败 · {type(e).__name__}: {e}")
        # 🔴 `#566` ③(A4):同一个概念码可以挂在**多条**方向上 —— 原来 dict 推导「后写静默胜出」,
        #   读方只看得见其中一条;改成 list,`in_active_direction` 取排序第一条,依据里把全部方向印出来。
        known_concepts: dict[str, list[str]] = {}
        for r in conn.execute(_SQL_KNOWN_CONCEPTS).fetchall():
            _dirs = known_concepts.setdefault(str(r["concept_code"]), [])
            if str(r["direction_key"]) not in _dirs:
                _dirs.append(str(r["direction_key"]))
        for _dirs in known_concepts.values():
            _dirs.sort()
        out: list[tuple[Any, ...]] = []
        for c in conn.execute(_SQL_CONCEPTS).fetchall():
            members = {str(x) for x in (c["members"] or [])}
            # `#701`:入池码按当日强度排(真涨停 → 当日涨幅 → 代码),`seat_codes = hit[:5]` 才截得对
            hit = order_by_strength(members & lead_codes, strength)
            if len(hit) < _MIN_IGNITED:
                continue
            n_mem = int(c["n_members"] or 0)
            sc = lead_score(len(hit), n_mem, c["specificity"])
            # 该簇是否已被某条**已认识的**主线覆盖(`active` ∪ `parked` · 见 `_SQL_KNOWN_MEMBERS`
            #   头部的极性说明)—— 按**板块全体成员**与主线 key_stocks 的重叠判。
            # 🔴 首版拿 `hit`(点火差集)去比,那是**结构上恒假的判据**:差集的定义就是
            #   「减掉了研究池」,而研究池 ⊇ 主线直通 ⇒ hit ∩ 主线 必然为空,
            #   于是 `in_active_direction` 永远是 NULL,而它长得像「一条也没被覆盖」。
            #   (铁律 46.2①ⓒ:判据结构上恒真/恒假 —— 跑通了,只是它永远给同一个答案。)
            #   正确的问题是「**这个板块**是不是已经在某条主线的视野里」。
            covered = [known_map[x][0] for x in members if x in known_map]
            # ⚠️ **偏向「不标已覆盖」**:两类误判代价不对称 —— 错标已覆盖会**把一条真线索藏掉**
            #   (研判场根本看不到它);错标未覆盖只是让研判场多看一眼、自己认出来。
            #   ⇒ 至少 2 只成员落在同一条主线上才算覆盖,1 只重叠不算
            #   (实测:「染料」整板点火 8 只却因单只重叠被标 ai_compute_chain,那是错的)。
            in_dir = None
            basis = None
            # 🔴 **定义级覆盖先判**(`#496`):本簇的 `concept_code` 本身就是某条方向的一环 ⇒
            #   按 D6 它整条就在那条方向内,这不是统计推断,不受「≥2 只」那条门槛管。
            ts = str(c["ts_code"])
            if ts in known_concepts:
                in_dir = known_concepts[ts][0]
                basis = f"concept:{ts}@{'+'.join(known_concepts[ts])}"
            elif covered:
                in_dir, basis = member_coverage(members, set(hit), known_map)
            if in_dir is None and retired_map:
                # `#719`:不在已知方向内,但当晚点火票里 ≥2 只是近期**退役**方向的 key_stock ⇒ 写进 basis 提示
                #   (不改 `in_active_direction`:退役 = 不在研究面,新簇候选身份不变;只是让「认识过」可见)
                #   🔴 2026-11-12:按 `hit` 数(原按概念全体成员 · 1 只重叠就标 ⇒ 钨簇标成 copper_supply_chain)
                basis = retired_hint(hit, retired_map) or basis
            out.append(
                (
                    as_of,
                    str(c["ts_code"]),
                    str(c["name"]),
                    n_mem,
                    len(hit),
                    round(len(hit) / n_mem, 4) if n_mem else 0,
                    c["specificity"],
                    sc,
                    json.dumps(hit, ensure_ascii=False),
                    json.dumps(sorted(members), ensure_ascii=False),
                    in_dir,
                    basis,
                )
            )
        cur = conn.cursor()
        cur.execute("DELETE FROM ignition_cluster_leads WHERE trade_date = %s", (as_of,))
        cur.executemany(
            "INSERT INTO ignition_cluster_leads (trade_date, concept_code, concept_name,"
            " n_members, n_ignited, ignite_ratio, specificity, lead_score, hit_codes,"
            " all_member_codes, in_active_direction, in_direction_basis)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            out,
        )
        conn.commit()
    fresh = [o for o in out if o[10] is None]
    stats = {
        "as_of": str(as_of),
        "ignited_pool": len(ignited),
        "research_pool": len(research),
        "lead_codes": len(lead_codes),
        "clusters": len(out),
        "clusters_outside_mainline": len(fresh),
        "top": [(o[2], o[4], float(o[7])) for o in sorted(fresh, key=lambda x: -x[7])[:5]],
        # `#701` · 上桌成员排序依据的覆盖面(缺 = 那些码退回代码序)
        "strength_missing": sorted(c for c in lead_codes if c not in strength),
        "strength_err": strength_err,
    }
    logger.info(f"ignition_cluster_leads: {stats}")
    return stats


@scheduled_job(
    trigger="cron",
    operation="ignition_cluster_leads",
    # 🔴 pending_work #454(用户2026-09-07 拍板 B):庭**周日照开**(D1),本页此前 mon-fri + 交易日闸 ⇒
    #    每个周日庭「新簇线索」空、研判场只能标缺;改成**庭日闸**(与 `evidence_pack_refresh` 同款 · 周六不跑),
    #    读的 `shortlist_daily` 由 20:08 建包按庭日落库,周日也有行。
    trading_day_only=False,
    hour=20,
    minute=12,
    day_of_week="*",
)
def job_ignition_cluster_leads() -> dict[str, Any]:
    """每个开庭夜 20:12 · 点火线索簇面(0-LLM)· 开庭夜 = 次一日历日是交易日(DEC-239 D11)。

    ⚠️ **必须晚于 `evidence_pack_build` 20:08** —— 它读的 `shortlist_daily`
    正是那个 job 落的库(`persist_shortlist`)。早跑会读到昨天的池,
    而**读到旧的不会报错**(铁律 43.1 最毒的失效形态)⇒ 无 shortlist 行时如实 skip 不静默产空。
    消费方:研判场 `mainline_review` 的新簇立项位(夜链主干 00:01 起)。
    """
    from src.fetch.night_chain_jobs import _is_council_night

    d = today_cn()
    if not _is_council_night(d):
        logger.info(
            f"ignition_cluster_leads · {d} 非开庭夜(次一日历日非交易日 · DEC-239 D11)· skip"
        )
        return {"as_of": str(d), "skipped": "not_council_night"}
    return run_ignition_cluster_leads(d)
