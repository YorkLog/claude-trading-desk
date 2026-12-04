"""方向内点火榜 + 今日点火共振(DEC-218 D6 · 2026-09-04)—— **点火是验证与选载体,不是追板**.

## 它答的两个问题(用户原话 · DEC-218 §0.3)

> 「机械抓完这些以后**反向看一下**,这些点火的或者封板首板的票**是不是我们产业链深研定的方向**,
> 来反向验证方向对不对,而不是要做追板买入;目的是找到**方向内的强势票**作为参考,
> 甚至改变产业链深研给的标的。」

1. **方向内点火榜**:每条 active 方向下,当日首板 / 连板 / 炸板 / 资格单直入 / 放量突破 / 催化落地的成员,
   逐票印基因四件(流通盘 · 实测封板成本 · 最高连板 · 涨停次数)、上压(= 100 − 获利盘)、获利盘、
   筹码宽度、距点火天数、位置三态、D0 读数行。**只摆事实**:方向内最强 1~2 只是谁、要不要替换
   key_stocks,是研判场必答的判断(D6「`hot_money_vehicle` 改回必答」)。
2. **今日点火共振**:全市场点火票落在 active 方向内的比例 + 每方向点火密度对成员数。
   方向外的点火票只进新簇线索(`ignition_cluster_leads` 现有通道),**不进候选面**。

## 方向内 = 三条边(D6 原文 · 单一真相在 `load_direction_members`)

`key_stocks` ∪ 链图 `knowledge-base/industry-supply-chain/<key>/chain.md` 全节点(6 位码 ∩ `stocks`)
∪ 映射概念成员(`parallel_sectors[].concept_code` → `ths_concept_member`)。
每只成员带来源集合 —— 「它是研究点名的票、链图上的节点、还是仅仅同概念」对庭是三种不同分量。

## 「今日点火」的机械定义(与 `src.db.ignition.IGNITION_SOURCES` 同族 · 不新造判据)

- `limit_list_daily` 当日 `U`(涨停 · `limit_times` = 连板数 · `first_time` = 首封)与 `Z`(炸板);
- `t1_qualifier_daily` 当日 `qualified` 的直入类(ladder / limit_wave / catalyst_direct);
- `market_mainline_daily.surge_codes` 当日簇内未涨停强候选(DEC-234 A3 · `IGNITION_SOURCES.mainline_member_surge` 同族 ·
  kind「主线强候选」· 列未建(0255 未跑)⇒ 本源留空并 warning);
- `EntryContext.ignition_date == 当日`(放量突破 / 催化落地 / 首板 · 只对调用方已加载 ctx 的票 —— 即 F0 面;
  方向成员可达数千只,不为它们全量拉 K 线,**边界写明**:方向内但不在 F0、且当日既非涨停也非资格单的
  放量突破票不上榜,它们由 `event_sentinel` 5 分钟盘中扫描接住)。

## 候选面接缝(D6):裁决庭候选面 = 研判场当晚建议 ∪ 本榜上的票,`candidate_verdict` 的 code 集合
   ⊆ 两者之并是首夜判据 N3 —— 本榜就是那个「点火榜」的机械定义。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date as date_type
from pathlib import Path
from typing import Any

from src.core.capital_flow import (  # 主力口径单一真相(超大+大)· 断供日东财补位(DEC-254)
    FLOW_READ_VENDORS_SQL,
    MAIN_NET_INFLOW_SQL,
    dc_fill_note,
)
from src.core.logging import get_logger
from src.core.reading_calibers import CHIP_RANGE_PCT_SQL, LABEL_FUND_Z_BOARD, open_times_label
from src.core.stage_words import relations_text
from src.db.ignition import BREAKOUT_RET_MIN_PCT, BREAKOUT_VOL_RATIO_MIN

logger = get_logger("fetch")

#: 链图根(与 `src.kb.chain_graph.CHAIN_GRAPH_ROOT` 同值 · 本模块只读文件不校验结构)
CHAIN_ROOT = Path("knowledge-base/industry-supply-chain")
#: 6 位代码 · 前后不能紧邻数字或小数点(排除 `885877.TI` 概念码与 `1,450` 这类数)
_CODE_RE = re.compile(r"(?<![\d.])(\d{6})(?![\d.])")
#: A 股代码首位(0/3 深 · 6 沪 · 4/8/9 北)—— 第二道过滤,最终以 `stocks` 表为准
_A_SHARE_HEAD = ("0", "3", "6", "4", "8", "9")

#: 🔗 异名链图映射(2026-09-06 · DEC-218 KB 体检第 1 批):`active_directions.direction_key` 与 KB 目录名
#  是两个命名空间(INDEX.md §1 对照表 2026-08-18 已登记,但登记不等于机器读得到)。实测 4 条 active 方向
#  的链图挂在别的 key 下,点火榜此前只拿到它们的 key_stocks。与 `knowledge-base/industry-supply-chain/INDEX.md`
#  §1 的 🔗 行一一对应(tests 钉平价);新增异名 = 两处同批改。
CHAIN_KEY_ALIASES: dict[str, str] = {
    "copper_supply_chain": "nonferrous_metals_chain",
    "battery_material_repricing": "battery_solidstate_chain",
}

CHAIN_KEY_SCOPED_ALIASES: dict[str, str] = {
    "poultry_supply_gap": "livestock_protein_chain",
    "agrochem_supply_reset": "agri_supply_chain",
}


def scoped_member_anchor(key: str) -> str:
    """母文档里「这一节是 `key` 方向的成员名单」的机器锚(`#521`)."""
    return f"<!-- chain-members-authoritative:{key} -->"


#: 🔴 `#636`(2026-09-17)· **「方向内」的唯一口径 = 研究面**:`key_stocks` ∪ 链图节点(D6 单一真相)。
#: 概念映射(`concept`)成员是**方向外**,只作反向验证 —— 就绪包⑤ / `redflag_daily.direction_context`
#: / pm §4 方向闸三处都按这一个集合判,谁也不许自己再定义一遍。
RESEARCH_FACE_SRCS: frozenset[str] = frozenset({"key_stocks", "chain"})


def chain_path_for(key: str, root: Path | None = None) -> Path:
    """direction_key → 链图路径(异名 / 母文档两张映射表 · 纯函数)."""
    base = root if root is not None else CHAIN_ROOT
    target = CHAIN_KEY_ALIASES.get(key) or CHAIN_KEY_SCOPED_ALIASES.get(key) or key
    return base / target / "chain.md"


_SQL_DIRECTIONS = """
SELECT direction_key, direction_name, tier, line_relations, relations_as_of, key_stocks, parallel_sectors
FROM active_directions
WHERE status = 'active' AND retired_at IS NULL
ORDER BY CASE tier WHEN 'main' THEN 0 WHEN 'watch' THEN 1 ELSE 2 END,
         weight DESC NULLS LAST, direction_key
"""
_SQL_CONCEPT_MEMBERS = """
SELECT concept_code, code FROM ths_concept_member WHERE concept_code = ANY(%(codes)s)
"""
_SQL_STOCKS_EXIST = "SELECT code FROM stocks WHERE code = ANY(%(codes)s)"
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
#: 点火面的**数据日** = `limit_list_daily` 里 ≤ 庭日的最近交易日(周日开庭 ⇒ 周五)
_SQL_LATEST_DATA_DAY = "SELECT max(trade_date) AS d FROM limit_list_daily WHERE trade_date <= %(d)s"
_SQL_LIMIT_TODAY = """
SELECT code, limit_status, limit_times, first_time, open_times, pct_chg, fd_amount
FROM limit_list_daily
WHERE trade_date = %(d)s AND limit_status IN ('U', 'Z')
"""
_SQL_CHIP_TODAY = f"""
SELECT code, winner_rate, {CHIP_RANGE_PCT_SQL} AS chip_range_pct
FROM chip_cost_tushare_daily
WHERE code = ANY(%(codes)s) AND trade_date = %(d)s
"""
_SQL_QUALIFIER_TODAY = """
SELECT code, ignition_kind, boards, first_limit_time, qualified
FROM t1_qualifier_daily
WHERE trade_date = %(d)s AND ignition_kind <> 'theme_news'
"""
_SQL_GENES = """
SELECT DISTINCT ON (code) code, trade_date, circ_mv_yi, seal_cost_yi, winner_rate,
       chip_range_pct, hot_money_gene
FROM t1_gene_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
ORDER BY code, trade_date DESC
"""


@dataclass
class DirectionMembers:
    key: str
    name: str
    tier: str | None
    #: DEC-313 · 方向答它和市场线的关系(取代方向级段位)· 跨多条线多行 · 判断日期 3 个交易日没重判 ⇒ 过期
    line_relations: list[dict[str, Any]] = field(default_factory=list)
    relations_as_of: date_type | None = None
    #: code → 来源集合(`key_stocks` / `chain` / `concept:<code>`)
    members: dict[str, set[str]] = field(default_factory=dict)
    #: 链图是否带 `CHAIN_MEMBER_ANCHOR`(`#466` 机理③)· False = 走全文近似口径,页面要标出来
    #: (母文档方向 = 是否带**本键**作用域锚 · `#521`)
    chain_anchored: bool = False
    #: `#521`:链图读自母文档(`CHAIN_KEY_SCOPED_ALIASES`)时的目录名 · None = 本键自己的 / 异名整份链图
    chain_doc: str | None = None
    #: 是否真读到一份链图文件 —— False 时页面印「无链图文件」,别再印成「链图 0⚠近似」
    chain_file: bool = False
    #: `#519`:声明 `radar_only` 的映射概念码(只喂雷达 · 成员**不计**入本方向)
    radar_only_concepts: list[str] = field(default_factory=list)

    @property
    def n_key_stocks(self) -> int:
        return sum(1 for s in self.members.values() if "key_stocks" in s)

    @property
    def n_chain(self) -> int:
        return sum(1 for s in self.members.values() if "chain" in s)

    @property
    def n_concept(self) -> int:
        return sum(1 for s in self.members.values() if any(x.startswith("concept:") for x in s))

    @property
    def n_research(self) -> int:
        """**研究面** = `key_stocks` ∪ 链图节点(这条链自己点过名的票).

        🔴 `pending_work #466`(2026-09-08 现查):三条边的量级差两三个数量级 ——
        实测 10 条 active 方向,`概念` 边贡献 **97%** 的成员
        (`ai_compute` 1,195 总成员里 1,172 只**仅**来自概念,`key_stocks` 只有 12、链图 23;
        `domestic_compute` 1,517 里 1,470 仅来自概念),而**链图独有成员全域合计只有 24 只**。
        ⇒ 拿 `n_members` 当分母算「点火密度」,量的几乎全是**并列板块**的成员。

        ⚠️ 而 `parallel_sectors` 是**轮动分析**字段(取值 `已涨` / `正涨` / `待涨`),
        它答的是「隔壁板块热到哪了」,不是「谁是这条链的成员」——
        拿它的概念全员当分母,就是本仓反复发作的那一族:**一个字段同时承担两种含义**。
        实证污染:`885530.TI 黄金概念`(85 只)进贵金属、`700680.TI 冶炼`(97 只)、
        `885973.TI 铜金伴生`(98 只)—— 都不是链成员。

        🔑 **本文件的 docstring 早就写着「它是研究点名的票、链图上的节点、还是仅仅同概念,
        对庭是三种不同分量」**(D6 原文),表头也一直在印三档拆分、每行也印 `来源` ——
        **唯独产生排序数的那一行(共振页的 `n_ignited/n_members`)把三条边压成了一个数**。
        ⇒ 本属性只是把已经写下的设计意图补到那一行上,**不改任何数据、不改任何闸**。
        """
        return sum(1 for s in self.members.values() if "key_stocks" in s or "chain" in s)


CHAIN_MEMBER_ANCHOR = "<!-- chain-members-authoritative -->"

#: 方向级点火代理的 `kinds` 值(`#466` 机理②)—— 它答的是「这条**方向**今天多了一条新证据」,
#: 不是「这只**票**今天点火了」。`n_ignited_research_self` 把只有它的那些行排除掉。
_DIRECTION_PROXY_KIND = "ctx:direction_delta"
_HEADING_RE = re.compile(r"^(#{1,6})\s")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")


def _heading_mask(lines: list[str]) -> list[bool]:
    """逐行:是不是 Markdown 标题 —— **围栏代码块里的 `#` 行不算**(纯函数).

    🔴 2026-10-14(`pending_work #924` ①):dye / organosilicon / ai_optical 三份链图把成员表放在 ``` 块里,
    块内用 `# 上游 · …` 作分组注释 ⇒ 旧判据把它当一级标题,锚节(`## 1 · 链结构`)在代码块第一行就截断 ⇒
    成员 0 ⇒ 603980 吉华 10-13 首板被算「研究面 0 点火」、主线页标染料簇「研究面之外」。
    """
    out: list[bool] = []
    fenced = False
    for ln in lines:
        if _FENCE_RE.match(ln):
            fenced = not fenced
            out.append(False)
            continue
        out.append((not fenced) and bool(_HEADING_RE.match(ln)))
    return out


_HIST_CITE = "[HIST:"
#: `#754`:全文抽码时,带这个词的行是跨链引用(「兆易 603986 教训」),不是成员行
_LESSON_MARK = "教训"

#: 🔴 `#938` ①②(2026-10-15 夜 · 研判场席位报):**锚内也有不是成员的行**,作者负责 ≠ 作者每行都写成员 ——
#:   ① 引用块(`>` 开头)= 节内元说明:「> 名实溢出剔除(不是成员):600812 … 300006 …」(innovative_drug 53 → 48,
#:      与作者自记「本节 48 码」一致)· 「> 本节 … 18 个成员码 + 2 个引用码 …;600487 …」(offshore_wind 21 → 19)
#:   ② 带明确否定词的行:「- 参照与排除(引用 · 非成员):600596 / 603810 / 300505 …」(agrochem 11 → 8)
#:   ③ 列表项里以文字标签开头的正文句:「- 断供:… 科新机电 300092 / 华自科技 300490 / 荣旗科技 301360「等亦有布局」」
#:      (solid_state 13 → 10 · 与席位实核「链内 10」一致)
#:   ⚠️ **表格行与 ``` 代码块行一律不动**:ai_compute / aidc / agrochem 的成员表第一列是环节文字、码在后列 ——
#:      「码必须在行首」这种更紧的判据会把三条链清零(10-15 夜真跑:59 码误杀)。全 25 份链图真跑:三条规则只剔上面 13 码,
#:      其余 18 条带锚链图零变化(battery_cell / ai_compute / aidc / semiconductor …)。
_NON_MEMBER_MARKS: tuple[str, ...] = ("非成员", "不是成员", "非链成员", "不入链", "名实溢出")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.*)$")
_CODE_LEAD_RE = re.compile(r"^[`*\[(（]*\d{6}(?![\d.])")


def _anchored_member_line(ln: str) -> bool:
    """锚内一行(代码块外)算不算成员行 —— 见 `_NON_MEMBER_MARKS` 上方三条(纯函数)."""
    s = ln.strip()
    if s.startswith(">"):
        return False
    if any(k in s for k in _NON_MEMBER_MARKS):
        return False
    m = _LIST_ITEM_RE.match(ln)
    return not (m and not _CODE_LEAD_RE.match(m.group(1).strip()))


def extract_codes(
    text: str,
    *,
    anchored_only: bool = False,
    anchor: str = CHAIN_MEMBER_ANCHOR,
    require_anchor: bool = False,
) -> set[str]:
    """chain.md 文本 → 6 位候选码集合(纯函数 · 只做形态过滤,存在性由调用方对 `stocks` 核).

    `anchored_only=True` 且文件带 `anchor` ⇒ 只抽**锚所在那一节**的码;没有锚就照旧抽全文
    (调用方用 `chain_anchored` 把走的是哪条路印到页面上,别静默)。
    `require_anchor=True`(母文档 · `#521`)⇒ 没有 `anchor` 就返空集,**不退回全文** ——
    母文档的全文是几条方向的并集,退回全文 = 把隔壁方向的票算进来。
    所有路径都先剔掉历史决策引用行(`_HIST_CITE` · `#515`)。
    """
    t = text or ""
    anchored = (anchored_only or require_anchor) and has_member_anchor(t, anchor)
    if anchored:
        t = _anchored_section(t, anchor)
    elif require_anchor:
        return set()
    lines = [ln for ln in t.splitlines() if _HIST_CITE not in ln]
    if anchored:
        _kept: list[str] = []
        _fenced = False
        for ln in lines:
            if _FENCE_RE.match(ln):
                _fenced = not _fenced
                continue
            if _fenced or _anchored_member_line(ln):
                _kept.append(ln)
        lines = _kept
    if not anchored:
        _hm = _heading_mask(lines)
        lines = [ln for ln, h in zip(lines, _hm, strict=True) if not h and _LESSON_MARK not in ln]
    t = chr(10).join(lines)
    return {m for m in _CODE_RE.findall(t) if m[0] in _A_SHARE_HEAD}


def _anchor_line_index(lines: list[str], anchor: str) -> int | None:
    """锚所在行号 —— **只认独立成行的锚**(整行去空白后恰好等于锚).

    🔴 `#670`(2026-09-17):`superhard_materials_chain/chain.md` 第 8 行正文写「本文件 §1 带
    `<!-- chain-members-authoritative -->` 锚」—— 那是**引用**锚,不是锚。旧判据 `anchor in ln` 取第一次出现
    ⇒ 从文件标题起整篇被当成成员节:研究面 31 只 = 全文码(§5.5 排除名单 8 只全进来),真成员 9 只;
    09-16 点火密度印 30.0%(真值 11.1%),当日两只首板全是排除码。
    """
    return next((i for i, ln in enumerate(lines) if ln.strip() == anchor), None)


def has_member_anchor(text: str, anchor: str = CHAIN_MEMBER_ANCHOR) -> bool:
    """链图是否带(独立成行的)成员锚 · 正文里提到锚字符串不算(`#670`)."""
    return _anchor_line_index((text or "").splitlines(), anchor) is not None


def _anchored_section(text: str, anchor: str = CHAIN_MEMBER_ANCHOR) -> str:
    """锚所在的那一节 = 从锚**往上最近的标题**起,到**下一个同级或更高级标题**止."""
    lines = text.splitlines()
    ai = _anchor_line_index(lines, anchor)
    if ai is None:
        return text
    # 🔴 `#924` ①(2026-10-14):锚后第一个非空行是围栏 ⇒ **成员 = 这个代码块**(作者把成员表放进 ``` 块,
    #    块后同节常跟「概念面非链成员:301190 / 603968 —— 不入链」这类排除说明;按整节抽会把排除码抽进来)。
    k = ai + 1
    while k < len(lines) and not lines[k].strip():
        k += 1
    if k < len(lines) and _FENCE_RE.match(lines[k]):
        for e in range(k + 1, len(lines)):
            if _FENCE_RE.match(lines[e]):
                return chr(10).join(lines[k + 1 : e])
        return chr(10).join(lines[k + 1 :])  # 未闭合 ⇒ 到文末(降级 · 不吞报错)
    hm = _heading_mask(lines)
    hi, level = None, 6
    for i in range(ai, -1, -1):
        m = _HEADING_RE.match(lines[i]) if hm[i] else None
        if m:
            hi, level = i, len(m.group(1))
            break
    if hi is None:
        return text
    end = len(lines)
    for j in range(hi + 1, len(lines)):
        m = _HEADING_RE.match(lines[j]) if hm[j] else None
        if m and len(m.group(1)) <= level:
            end = j
            break
    return chr(10).join(lines[hi:end])


def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    real = getattr(conn, "connection", conn)
    cur = real.execute(sql, params) if params is not None else real.execute(sql)
    return [dict(r) if not isinstance(r, dict) else r for r in cur.fetchall()]


def chain_member_candidates(
    key: str, root: Path | None = None
) -> tuple[set[str], bool, str | None] | None:
    """一条方向的链图候选码(**未核 `stocks` 存在性**)· 返 `(codes, anchored, chain_doc)` · 无链图文件 ⇒ None.

    `#521` 母文档:只认本键作用域锚那一节,无锚 ⇒ 空集(不退回全文);普通链图:带锚 ⇒ 只认锚那一节,
    无锚 ⇒ 退回全文(`anchored=False` 让调用方把口径标出来)。读失败 ⇒ 记 warning 返 None(降级可见)。
    `load_direction_members` 与 `active_directions.upsert_active_direction`(`#612` 移出前核链图)共用。
    """
    p = chain_path_for(key, root)
    if not p.is_file():
        return None
    try:
        t = p.read_text(encoding="utf-8")
    except OSError as e:  # 链图读不到只少一条边(降级可见)
        logger.warning(f"direction_ignition · 链图读取失败 {p} · {type(e).__name__}: {e}")
        return None
    if key in CHAIN_KEY_SCOPED_ALIASES:
        anc = scoped_member_anchor(key)
        return (
            extract_codes(t, anchor=anc, require_anchor=True),
            has_member_anchor(t, anc),
            CHAIN_KEY_SCOPED_ALIASES[key],
        )
    return extract_codes(t, anchored_only=True), has_member_anchor(t), None


def load_direction_members(conn: Any, *, chain_root: Path | None = None) -> list[DirectionMembers]:
    """active 方向 → 三条边的成员并集(每只带来源)· 方向序 = tier(main 先)→ weight."""
    root = chain_root if chain_root is not None else CHAIN_ROOT
    dirs = _rows(conn, _SQL_DIRECTIONS)
    out: list[DirectionMembers] = []
    concept_codes: set[str] = set()
    chain_candidates: dict[str, set[str]] = {}
    for d in dirs:
        dm = DirectionMembers(
            key=str(d["direction_key"]),
            name=str(d.get("direction_name") or ""),
            tier=d.get("tier"),
            line_relations=[x for x in (d.get("line_relations") or []) if isinstance(x, dict)],
            relations_as_of=d.get("relations_as_of"),
        )
        for ks in d.get("key_stocks") or []:
            if isinstance(ks, dict) and ks.get("code"):
                dm.members.setdefault(str(ks["code"]), set()).add("key_stocks")
        for ps in d.get("parallel_sectors") or []:
            if isinstance(ps, dict) and ps.get("concept_code"):
                if ps.get("radar_only") is True:
                    dm.radar_only_concepts.append(str(ps["concept_code"]))
                    continue
                concept_codes.add(str(ps["concept_code"]))
        _cc = chain_member_candidates(dm.key, root)
        if _cc is not None:
            dm.chain_file = True
            chain_candidates[dm.key], dm.chain_anchored, dm.chain_doc = _cc
        out.append(dm)
    # 链图节点 ∩ stocks(一次批量核存在性)
    cand_all = sorted(set().union(*chain_candidates.values())) if chain_candidates else []
    exist: set[str] = set()
    if cand_all:
        exist = {str(r["code"]) for r in _rows(conn, _SQL_STOCKS_EXIST, {"codes": cand_all})}
    for dm in out:
        for c in chain_candidates.get(dm.key, set()) & exist:
            dm.members.setdefault(c, set()).add("chain")
    # 概念成员
    if concept_codes:
        by_concept: dict[str, list[str]] = {}
        for r in _rows(conn, _SQL_CONCEPT_MEMBERS, {"codes": sorted(concept_codes)}):
            by_concept.setdefault(str(r["concept_code"]), []).append(str(r["code"]))
        for d, dm in zip(dirs, out, strict=True):
            for ps in d.get("parallel_sectors") or []:
                if isinstance(ps, dict) and ps.get("radar_only") is True:
                    continue  # `#519`:同一个码可能被别的方向正常映射过,这里仍不贡献成员
                cc = str((ps or {}).get("concept_code") or "") if isinstance(ps, dict) else ""
                for c in by_concept.get(cc, []):
                    dm.members.setdefault(c, set()).add(f"concept:{cc}")
    return out


_SQL_RESEARCH_VOL_BREAKOUT = """
WITH b AS (
  SELECT code, trade_date, close, volume,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
  FROM daily_quotes_qfq
  WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
), cur AS (SELECT code, close, volume FROM b WHERE rn = 1),
   prv AS (SELECT code, close FROM b WHERE rn = 2),
   ma  AS (SELECT code, avg(volume) mv FROM b WHERE rn BETWEEN 2 AND 21 GROUP BY code)
SELECT cur.code FROM cur JOIN prv USING (code) JOIN ma USING (code)
WHERE 100.0*(cur.close/NULLIF(prv.close,0) - 1) >= %(ret)s
  AND cur.volume / NULLIF(ma.mv,0) >= %(vol)s
"""

_SQL_ACCUM_FLOW = f"""
WITH f AS (
  SELECT code, source_vendor, {MAIN_NET_INFLOW_SQL} AS main_unified,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
  FROM ifind_individual_capital_flow_daily
  WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date > %(d)s::date - 20
    AND {FLOW_READ_VENDORS_SQL}
)
SELECT code,
       bool_and(main_unified > 0) FILTER (WHERE rn <= 3) AS in3,
       bool_and(main_unified > 0) FILTER (WHERE rn <= 5) AS in5,
       count(*) FILTER (WHERE rn <= 3 AND source_vendor IN ('dc_fill', 'dc_bj')) AS dc3,
       count(*) FILTER (WHERE rn <= 5 AND source_vendor IN ('dc_fill', 'dc_bj')) AS dc5
FROM f WHERE rn <= 5 GROUP BY code
"""

#: 吸筹面的两档窗口(交易日 · 与 `_SQL_ACCUM_FLOW` 的 `rn` 同源,改一处要改两处 ⇒ 写在这里)
ACCUM_FLOW_DAYS = (3, 5)

#: 🟢 **DEC-227(2026-09-11用户拍板:`#455` 与 `#511` 同时放开 · 不等 20 个交易日)**
#:  「不给证据 = 证据缺失,和预注册是一个概念」—— 证据不设闸,闸只设在动作上。
#:  方向内三种「拉升早段」证据 kind 全部只印读数上榜(上桌):
#:  ① `资金z5d/60d{+x.x}`:5 日主力净流入合计相对该票 60 日日均的 z(≥ `FLOW_Z_ON_BOARD` 上榜 · 值印在 kind 里;
#:     窗口后缀是 A4 `#619` 加的 —— F0 那一格是 `资金z20d/全史`,两个合法读数曾同名「资金z」、同票同晚符号相反);
#:  ② `{N}日新高`:收盘创 `NEW_HIGH_DAYS` 个交易日新高(需 ≥20 根 K 线);
#:  ③ 方向级 breadth 行(研究面成员当日上涨占比 / 涨幅中位 / 站上 MA20 占比)—— 印在方向头下一行。
#:  ⚠️ 阈只定「上不上榜」,不是判据;三道动作闸(红旗 hard / D0 `early_markup` / 闸门 15 `T≤10`)一条不动;
#:  全市场点火数 `market` 不含它们(与吸筹面同规);`#455` 的 M2 / M3 周会照读,不再是放开前置。
#:  🔴 DEC-212 §1.1 证伪的是「资金 z **单独提名** F0」(与次日 ρ=0.009);这里问的是「这条链的研究面成员
#:  资金有没有异常」,答案摆给庭与 D0 那一格,不是提名 —— 同 `#471` 那条 44.1 边界。
FLOW_Z_ON_BOARD = 1.0
NEW_HIGH_DAYS = 60
_SQL_FLOW_Z = f"""
WITH f AS (
  SELECT code, source_vendor, {MAIN_NET_INFLOW_SQL} AS main_unified,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
  FROM ifind_individual_capital_flow_daily
  WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date > %(d)s::date - 100
    AND {FLOW_READ_VENDORS_SQL}
)
SELECT code,
       count(*) FILTER (WHERE rn <= 60 AND source_vendor IN ('dc_fill', 'dc_bj')) AS dc60,
       sum(main_unified) FILTER (WHERE rn <= 5) AS sum5,
       avg(main_unified) FILTER (WHERE rn <= 60) AS mean60,
       stddev_samp(main_unified) FILTER (WHERE rn <= 60) AS sd60,
       count(*) FILTER (WHERE rn <= 60) AS n60
FROM f WHERE rn <= 60 GROUP BY code
"""
_SQL_NEW_HIGH = """
WITH b AS (
  SELECT code, trade_date, close,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
  FROM daily_quotes_qfq
  WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
)
SELECT code
FROM b GROUP BY code
HAVING count(*) FILTER (WHERE rn <= %(n)s) >= 20
   AND max(trade_date) = %(d)s
   AND max(close) FILTER (WHERE rn = 1) >= max(close) FILTER (WHERE rn <= %(n)s)
"""
_SQL_BREADTH = """
WITH b AS (
  SELECT code, trade_date, close,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
  FROM daily_quotes_qfq
  WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
), cur AS (SELECT code, close, trade_date FROM b WHERE rn = 1),
   prv AS (SELECT code, close FROM b WHERE rn = 2),
   ma  AS (SELECT code, avg(close) AS ma20 FROM b WHERE rn <= 20 GROUP BY code)
SELECT cur.code,
       100.0 * (cur.close / NULLIF(prv.close, 0) - 1) AS chg_pct,
       (cur.close >= ma.ma20) AS above_ma20
FROM cur JOIN prv USING (code) JOIN ma USING (code)
WHERE cur.trade_date = %(d)s
"""


def flow_z_of(row: dict[str, Any]) -> float | None:
    """纯函数(DEC-227 ①):5 日合计相对 60 日日均的 z = (sum5 − 5·mean60) / (sd60·√5)· 样本 <20 或 sd=0 ⇒ None."""
    try:
        n = int(row.get("n60") or 0)
        if n < 20:
            return None
        sd = float(row.get("sd60") or 0)
        if sd <= 0:
            return None
        return round((float(row["sum5"]) - 5.0 * float(row["mean60"])) / (sd * 5.0**0.5), 2)
    except (TypeError, ValueError, KeyError):
        return None


def direction_breadth(codes: list[str], quotes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """纯函数(DEC-227 ③):研究面成员当日 breadth —— 上涨占比 / 涨幅中位 / 站上 MA20 占比 / n(缺行如实)."""
    chg: list[float] = []
    above = 0
    for c in codes:
        q = quotes.get(c)
        if not q or q.get("chg_pct") is None:
            continue
        try:
            chg.append(float(q["chg_pct"]))
        except (TypeError, ValueError):
            continue
        if q.get("above_ma20"):
            above += 1
    n = len(chg)
    if not n:
        return {
            "n": 0,
            "n_total": len(codes),
            "up_pct": None,
            "median_chg": None,
            "above_ma20_pct": None,
        }
    srt = sorted(chg)
    med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
    return {
        "n": n,
        "n_total": len(codes),
        "up_pct": round(100.0 * sum(1 for x in chg if x > 0) / n, 1),
        "median_chg": round(med, 2),
        "above_ma20_pct": round(100.0 * above / n, 1),
    }


def breadth_text(bd: dict[str, Any] | None) -> str:
    """breadth 行文案(缺 = 「读数未算」,不是 0)."""
    if not bd or not bd.get("n"):
        return "breadth 读数未算(研究面当日行情缺)"
    return (
        f"研究面 breadth(n={bd['n']}/{bd.get('n_total', bd['n'])}):上涨 {bd['up_pct']:.0f}% · "
        f"涨幅中位 {bd['median_chg']:+.2f}% · 站上 MA20 {bd['above_ma20_pct']:.0f}%"
    )


#: DEC-234 A3 · 当日簇内未涨停强候选(top 簇 · 与 F0 / `ignition.py` 同一列)
_SQL_SURGE_TODAY = """
SELECT DISTINCT e->>'code' AS code, m.cluster_name
FROM market_mainline_daily m, jsonb_array_elements(m.surge_codes) e
WHERE m.trade_date = %(d)s
"""


def latest_ignition_day(conn: Any, d: date_type) -> date_type:
    """点火面数据日:`limit_list_daily` 里 ≤ d 的最近交易日 · 读不到退回 d(如实印在榜头).

    🔴 首夜实证(2026-09-06 周日庭 ·用户2026-09-07 ⑦):榜按**庭日**查 ⇒ 全市场点火 0 只、十条方向
    「今日点火 0」,而 09-04(周五)全场 40 只涨停 ⇒ 候选面第二源被日历清零,研判场与庭都写成
    「周日无交易 ⇒ 空」。非交易日开庭时点火面必须取**上一交易日**,与证据包其余页的 D_data 同口径。
    """
    try:
        rows = _rows(conn, _SQL_LATEST_DATA_DAY, {"d": d})
    except Exception as e:  # noqa: BLE001 · 读不到就按 d,榜头会印出来
        logger.warning(
            f"direction_ignition · 数据日读取失败 · 按庭日 {d} · {type(e).__name__}: {e!s:.120}"
        )
        return d
    v = rows[0].get("d") if rows else None
    return v if isinstance(v, date_type) else d


def load_market_ignitions(conn: Any, d: date_type) -> dict[str, dict[str, Any]]:
    """当日全市场机械点火集合:`{code: {kinds: set, boards, first_time, blowup}}`."""
    out: dict[str, dict[str, Any]] = {}
    for r in _rows(conn, _SQL_LIMIT_TODAY, {"d": d}):
        c = str(r["code"])
        cell = out.setdefault(c, {"kinds": set(), "boards": None, "first_time": None})
        # 🔴 `open_times`(当日开板次数)此前**取了却被丢掉**,一行代码都没印出去。
        #    代价很具体:002916 @09-07 真值 `open_times=3`(盘中炸板三次),而榜上只有
        #    「1板/首封10:14」⇒ 研判场据此写下「极致惜售无派发形状」。
        #    封板**质量**与封板**与否**是两件事,少这一列 = 把烂板印成硬板(pending_work #474)。
        if r.get("open_times") is not None:
            cell["open_times"] = int(r["open_times"])
        if r.get("limit_status") == "U":
            lt = int(r["limit_times"]) if r.get("limit_times") is not None else None
            cell["kinds"].add("首板" if (lt or 1) == 1 else f"{lt}板")
            cell["boards"] = lt if lt is not None else cell["boards"]
            cell["first_time"] = r.get("first_time") or cell["first_time"]
            # 当日真封单(元 → 亿)· 与基因列那个 180 天中位是**两个量**,见 _gene_txt 注释
            if r.get("fd_amount") is not None:
                cell["fd_yi"] = float(r["fd_amount"]) / 1e8
        elif r.get("limit_status") == "Z":
            cell["kinds"].add("炸板")
            cell["blowup"] = True
    for r in _rows(conn, _SQL_QUALIFIER_TODAY, {"d": d}):
        if not r.get("qualified"):
            continue
        c = str(r["code"])
        cell = out.setdefault(c, {"kinds": set(), "boards": None, "first_time": None})
        cell["kinds"].add(f"资格:{r.get('ignition_kind')}")
        if cell["boards"] is None and r.get("boards") is not None:
            cell["boards"] = int(r["boards"])
    # DEC-234 A3 · 簇内未涨停强候选 = 当日点火(没涨停的票从此也能上方向内点火榜)· 列未建只 warning
    try:
        with conn.transaction():
            _surge_rows = _rows(conn, _SQL_SURGE_TODAY, {"d": d})
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"direction_ignition · 主线强候选读取失败(0255 未跑?)· {type(e).__name__}: {e!s:.100}"
        )
        _surge_rows = []
    for r in _surge_rows:
        c = str(r["code"])
        cell = out.setdefault(c, {"kinds": set(), "boards": None, "first_time": None})
        cell["kinds"].add(f"主线强候选:{r.get('cluster_name') or ''}")
        if cell["first_time"] is None and r.get("first_limit_time"):
            cell["first_time"] = r.get("first_limit_time")
    return out


def _opt_float(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _gene_txt(g: dict[str, Any] | None) -> str:
    if not g:
        return "基因缺位"
    bits = []
    if g.get("circ_mv_yi") is not None:
        bits.append(f"流通{float(g['circ_mv_yi']):.0f}亿")
    if g.get("seal_cost_yi") is not None:
        # 🔴 改名(pending_work #474 · 2026-09-08):这个数是 **180 天窗内涨停日 fd_amount 的中位**
        #    (`t1_fast_lane` 建列注释原文),**不是今天的封单**。原文案「封板1.69亿」被读成后者 ——
        #    002916 @09-07 今日真封单 **2.04 亿**,而这一格印的 1.689 亿是 **08-04** 那一板的值
        #    (窗内唯一一次涨停 ⇒ 中位 = 它自己)。两个数都对,错的是**标签**。
        #    今日真封单另有一列(`_b` 里的「今封」),两者并排才读得出「今天比常态封得更狠」。
        bits.append(f"封板成本{float(g['seal_cost_yi']):.2f}亿")
    hmg = g.get("hot_money_gene") or {}
    if isinstance(hmg, dict):
        if hmg.get("max_boards"):
            bits.append(f"最高{hmg['max_boards']}板")
        if hmg.get("limit_n"):
            bits.append(f"涨停{hmg['limit_n']}次")
    return "·".join(bits) if bits else "基因缺位"


def build_board(
    members: list[DirectionMembers],
    ignitions: dict[str, dict[str, Any]],
    *,
    chips: dict[str, dict[str, Any]] | None = None,
    d: date_type,
    names: dict[str, str] | None = None,
    genes: dict[str, dict[str, Any]] | None = None,
    entry_ctx: dict[tuple[str, date_type], Any] | None = None,
    reading_lines: dict[str, str] | None = None,
    accum: dict[str, int] | None = None,
    flow_z: dict[str, float] | None = None,
    flow_dc: dict[str, dict[str, int]] | None = None,
    new_high: set[str] | None = None,
    breadth_quotes: dict[str, dict[str, Any]] | None = None,
    court_vetoed: set[str] | None = None,
    concept_purity: dict[str, Any] | None = None,
    main_biz: dict[str, str] | None = None,
) -> dict[str, Any]:
    """纯函数:成员 × 点火 → 榜 + 共振(单测钉判据 · 不连库).

    `main_biz`(`#645` 机械面 · A4 · 2026-09-17):`{code: 「申万L3 · 主营前 2 项(占比)」}` —— 只挂在**仅凭概念**
    入榜的行上(研究面的票是这条链自己点过名的,不需要再核);只印不判,重定概念码是研判场的判断。

    `concept_purity`(`#591` · 2026-09-17):`{direction_key: [ConceptPurity]}` —— 映射概念成员落在研究面
    申万 L3 里的比例,只印一行读数(`concept_purity.purity_line`),不改成员、不改任何计数。

    `court_vetoed`(W1-8 · DEC-228 ②):近 5 个交易日庭已否(reject / dispose)的 code —— 行照印
    (证据不设闸 · DEC-227),但位置列标「庭已否·不挂」:`ignition_watch_materialize` 不会再给它挂观察腿。

    `flow_z` / `new_high` / `breadth_quotes`(DEC-227 · 2026-09-11用户拍板):方向内三种拉升早段证据,
    只对研究面成员;kind `资金z5d/60d{+x.x}`(≥ `FLOW_Z_ON_BOARD`)/ `{N}日新高`;breadth 落在方向字典 `breadth`。
    三者都不进 `market`;三道动作闸不动。

    `flow_dc`(DEC-254):`{code: {"accum": n, "z": n}}` —— 两个资金读数各自窗口里的东财补位天数(iFinD 断供日)·
    >0 ⇒ kind 后缀「·含东财替代N日」(读数照出,只把口径写在脸上)。

    `accum`:`{code: 连续主力净流入天数}`(**吸筹面** · `pending_work #471` → DEC-226 §6)——
    研究面成员以 kind `吸筹N日` **进榜、进候选面**(2026-09-11用户拍板);不进 `market`
    (全市场点火数只数拉升段信号)。`accum_rows` 只剩「有资金但不是研究面成员」之外的空集,留作兼容。
    """
    names = names or {}
    genes = genes or {}
    chips = chips or {}
    entry_ctx = entry_ctx or {}
    reading_lines = reading_lines or {}
    accum = accum or {}
    flow_z = flow_z or {}
    flow_dc = flow_dc or {}

    def _dc_tag(code: str, key: str) -> str:
        note = dc_fill_note((flow_dc.get(code) or {}).get(key))
        return f"·{note}" if note else ""

    new_high = new_high or set()
    breadth_quotes = breadth_quotes or {}
    court_vetoed = court_vetoed or set()
    main_biz = main_biz or {}
    all_members: set[str] = set()
    for dm in members:
        all_members |= set(dm.members)
    # 当日点火 = 市场机械集合 ∪(调用方已加载 ctx 且 ignition_date == 当日 的成员)
    ctx_ignited: dict[str, str] = {}
    for (code, as_of), ctx in entry_ctx.items():
        if as_of == d and getattr(ctx, "ignition_date", None) == d:
            ctx_ignited[str(code)] = str(
                getattr(getattr(ctx, "ignition", None), "source", "") or "ctx"
            )
    market = {c for c, cell in ignitions.items() if set(cell.get("kinds") or set()) - {"炸板"}}
    in_dir = market & all_members
    directions: list[dict[str, Any]] = []
    for dm in members:
        rows: list[dict[str, Any]] = []
        for code, srcs in dm.members.items():
            kinds = set((ignitions.get(code) or {}).get("kinds") or set())
            if code in ctx_ignited:
                kinds.add(f"ctx:{ctx_ignited[code]}")
            # DEC-226 §6(2026-09-11用户拍板):吸筹面进点火榜 —— 只认研究面成员(key_stocks ∪ 链图),
            # 并列板块成员不算这条链的票;kind 明写「吸筹N日」,庭按 D0 判 accumulate 只挂观察腿
            if code in accum and ("key_stocks" in srcs or "chain" in srcs):
                kinds.add(f"吸筹{int(accum[code])}日{_dc_tag(code, 'accum')}")
            # DEC-227(2026-09-11用户拍板):方向内拉升早段证据 —— 只对研究面成员,只印读数
            if "key_stocks" in srcs or "chain" in srcs:
                _z = flow_z.get(code)
                if _z is not None and _z >= FLOW_Z_ON_BOARD:
                    kinds.add(f"{LABEL_FUND_Z_BOARD}{_z:+.1f}{_dc_tag(code, 'z')}")
                if code in new_high:
                    kinds.add(f"{NEW_HIGH_DAYS}日新高")
            if not kinds:
                continue
            cell = ignitions.get(code) or {}
            ctx = entry_ctx.get((code, d))
            g = genes.get(code)
            # 🔴 筹码两列钉在**数据日 d**(pending_work #474):基因表那两列内容是 T−1
            #    (17:40 跑时当日 chip 还没落库)⇒ 与同一行的 D0 读数差一天。
            #    取不到就 None,**不回退基因**——回退等于把旧值重新印成今天的。
            chip = chips.get(code) or {}
            wr = chip.get("winner_rate")
            crp = chip.get("chip_range_pct")
            chase = ctx.chase()[0] if ctx is not None and hasattr(ctx, "chase") else None
            _research = "key_stocks" in srcs or "chain" in srcs
            rows.append(
                {
                    "code": code,
                    "name": names.get(code, ""),
                    "court_veto": code in court_vetoed,  # W1-8 · 庭已否 ⇒ 不挂观察腿(行照印)
                    "kinds": sorted(kinds),
                    "boards": cell.get("boards"),
                    "first_time": cell.get("first_time"),
                    "member_sources": sorted(srcs),
                    "gene": _gene_txt(g),
                    # 包内自洽核(`pack_consistency` · A4 `#632`)要的原始数 —— 与 F0 行同量比对,不解析文案
                    "circ_mv_yi": _opt_float((g or {}).get("circ_mv_yi")),
                    "seal_cost_yi": _opt_float((g or {}).get("seal_cost_yi")),
                    "gene_date": (g or {}).get("trade_date"),
                    "chip_date": d if chip else None,
                    "overhang_pct": (100.0 - float(wr)) if wr is not None else None,
                    "winner_rate": float(wr) if wr is not None else None,
                    # 90% 区间宽 ÷ 中点(%)· 同式 `CHIP_RANGE_PCT_SQL`(键名带单位:行里是百分数,基因表列是比值)
                    "chip_width_pct": (float(crp) * 100.0 if crp is not None else None),
                    "main_biz": None if _research else main_biz.get(code),
                    "open_times": cell.get("open_times"),
                    "fd_yi": cell.get("fd_yi"),
                    "dist_ignition_td": (
                        None if ctx is None else getattr(ctx, "dist_ignition_td", None)
                    ),
                    "chase": chase,
                    "reading": reading_lines.get(code),
                }
            )
        rows.sort(
            key=lambda r: (-(r["boards"] or 0), "key_stocks" not in r["member_sources"], r["code"])
        )
        n_mem = len(dm.members)
        n_res = dm.n_research
        # 吸筹面:研究面成员里**今天没点火**但资金在连续进的 —— 与点火面互斥,故意的
        ignited_codes = {r["code"] for r in rows}
        # ⚠️ 排序键直接读 `accum`(`dict[str, int]`),不从行里再取一次 ——
        #    行是 `dict[str, object]`(混了 str 与 int),`int(x["days"])` 过不了类型检查,
        #    而加 `cast` 只是把类型问题藏起来:真正的类型来源本来就在 `accum` 手里。
        accum_codes = sorted(
            (
                c
                for c, srcs in dm.members.items()
                if ("key_stocks" in srcs or "chain" in srcs)
                and c in accum
                and c not in ignited_codes
            ),
            key=lambda c: (-accum[c], c),
        )
        accum_rows: list[dict[str, Any]] = [
            {"code": c, "days": accum[c], "name": names.get(c, "")} for c in accum_codes
        ]
        # 研究面点火 = 落在 `key_stocks` ∪ 链图 上的那几只(行上的 `member_sources` 已带边)
        res_rows = [
            r for r in rows if "key_stocks" in r["member_sources"] or "chain" in r["member_sources"]
        ]
        n_ig_res = len(res_rows)
        # 🔴 **本票自身点火**(`#466` 机理② · 2026-09-08)——
        #    `ctx:direction_delta` 是**方向级代理**:`_SQL_DIRECTION_CATALYST` 把该方向的
        #    `key_stocks` × `provisional_deltas` 做叉乘 ⇒ **方向图上记了一条新证据,
        #    这条方向的每一只 key_stock 当天都算「点火」**,而那不是这只票自己的事实。
        #    实测 2026-09-08:重锚修好后 `ctx:direction_delta` 一家就 **124** 行
        #    (fluorspar 研究面从 0/5 变 5/5 —— 5 只全是被同一条方向级新证据点亮的)。
        #    ⚠️ **不删它**(同 `#466` 机理① 的处置):方向级新证据是**真读数**,
        #    删了就是把一个真读数换成另一个真读数。⇒ **并排印**,各自标清问的是什么。
        n_ig_res_self = sum(
            1 for r in rows if r in res_rows and set(r["kinds"]) - {_DIRECTION_PROXY_KIND}
        )
        directions.append(
            {
                "key": dm.key,
                "name": dm.name,
                "tier": dm.tier,
                "line_relations": dm.line_relations,
                "relations_as_of": dm.relations_as_of,
                "n_members": n_mem,
                "n_key_stocks": dm.n_key_stocks,
                "n_chain": dm.n_chain,
                "n_concept": dm.n_concept,
                "n_ignited": len(rows),
                "density": (len(rows) / n_mem) if n_mem else None,
                # `#466`:研究面(key_stocks ∪ 链图)单列 —— 全量密度的分母 97% 是并列板块成员
                "chain_anchored": dm.chain_anchored,
                "chain_doc": dm.chain_doc,
                "chain_file": dm.chain_file,
                "n_radar_only": len(dm.radar_only_concepts),
                "n_research": n_res,
                "n_ignited_research": n_ig_res,
                "density_research": (n_ig_res / n_res) if n_res else None,
                "n_ignited_research_self": n_ig_res_self,
                "rows": rows,
                # `#471` 吸筹面 —— **单独一格**,不并进 n_ignited / density(那样就成了偷偷改判据)
                "accum_rows": accum_rows,
                # DEC-227 ③ 方向级 breadth(研究面成员当日)· 只印数
                "breadth": direction_breadth(
                    [c for c, s_ in dm.members.items() if "key_stocks" in s_ or "chain" in s_],
                    breadth_quotes,
                ),
                # `#591` 映射概念纯度(只印读数)
                "concept_purity": (concept_purity or {}).get(dm.key) or [],
            }
        )
    return {
        "date": d.isoformat(),
        "market_ignited_n": len(market),
        "in_direction_n": len(in_dir),
        "in_direction_share": (len(in_dir) / len(market)) if market else None,
        "directions": directions,
    }


def _chain_cell(dd: dict[str, Any]) -> str:
    """方向头行里「链图 N」那一格 —— 四种状态分开印(`#466` 机理③ · `#521`)."""
    n = dd.get("n_chain", 0)
    doc = dd.get("chain_doc")
    if doc:
        if dd.get("chain_anchored"):
            return f"链图 {n}(母文档 `{doc}/chain.md` 本键节)"
        return f"链图 0(母文档 `{doc}/chain.md` 无本键锚 ⇒ 不抽成员 · 正文可引)"
    if dd.get("chain_file") is False:
        return "链图 —(无链图文件 · 见 KB `industry-supply-chain/INDEX.md` §1)"
    return f"链图 {n}{'' if dd.get('chain_anchored') else '⚠近似'}"


def render_board(board: dict[str, Any]) -> list[str]:
    """榜 + 共振两页(markdown · 只摆事实不打分 · 空也印)."""
    lines: list[str] = [
        "## 方向内点火榜(DEC-218 D6 · 机械产 · **反向验证方向 + 选载体,不是追板名单**)",
        "- 判读纪律:每条研究链**必答**(主攻线挂的与 watch 都算)「方向内最强 1~2 只是谁、是不是 key_stocks 里的,不是就替换或并列」"
        "(`campaign_role='hot_money_vehicle'` 必答 · DEC-212 §1.4 改判);每票先答 `cycle_phase`,"
        "段位必答但不是买入闸(DEC-287 E-1:只有 `distribute` 禁新买 · `accumulate` 下注写清为什么现在就是买点 · `unknown` 附改判读数);方向外的点火票走「方向外机械点火簇」页(DEC-227 起庭也读,"
        "上桌成员是候选面第三项)。",
        "- 列:点火 = 当日机械判据(首板 / N板 / 炸板 / 资格单直入 / `ctx:` 放量突破·催化)"
        f"+ 三种证据 kind(DEC-227 · 只印读数:`吸筹N日` 连续主力净流入 / `{LABEL_FUND_Z_BOARD}±x.x` "
        f"5 日主力净额合计相对该票 60 日的 z(≥{FLOW_Z_ON_BOARD} 上榜 · 🔴 F0「资金角色」格那个是 "
        f"`资金z20d/全史`,两个量同票可以符号相反)/ `{NEW_HIGH_DAYS}日新高`)· 来源 = 它凭什么算方向内"
        "(key_stocks / chain 链图节点 / concept:码 · 仅凭概念的行后缀〔主营核:申万L3 · 主营前 2 项〕只印不判 · #645)· "
        "板/首封/开板 = 连板数 / 首封时刻 / **当日**开板次数(D0 读数里的 `14d炸板N日` 是 14 天炸板**日数**,两个量)· "
        "基因四件(流通 / 封板成本 = 180 天涨停日封单中位 / 最高板 / 涨停次)· "
        "上压 ≡ 100 − 获利盘 · 获利 / 筹宽取榜当天的筹码、不回退 T−1(tushare 筹码 · 筹宽 = (95−5)÷50 分位)· "
        "位置 = 追高三色 · 读数 = D0 拥挤与派发读数行(缺项不印)。",
    ]
    court_day, data_day = board.get("court_day"), board.get("data_day")
    # DEC-313 · 关系格的过期尾巴按数据日算(缺 ⇒ 今日)
    try:
        _age_day = date_type.fromisoformat(str(data_day or court_day))
    except ValueError:
        from src.core.time_utils import today_cn

        _age_day = today_cn()
    if court_day and data_day and court_day != data_day:
        lines.append(
            f"- 🗓 **数据日 {data_day}**(庭日 {court_day} 非交易日 · 点火面取 ≤ 庭日的最近交易日,"
            "与证据包其余页 D_data 同口径 · 首夜 2026-09-07 修)"
        )
    # 🔴 当日筹码未齐必须看得见(2026-11-06 换源 · 见 `_SQL_CHIP_TODAY` 头注):「—」是没到,不是没有
    _gap = board.get("chip_gap")
    if _gap:
        lines.append(
            f"- ⏳ **当日筹码未齐**(tushare `cyq_perf` @{data_day or court_day}:库里 {_gap.get('rows')} 行 < "
            f"{_gap.get('ratio')} × 当日日线 {_gap.get('quotes')} 行 · 19:40 档源端未发全)⇒ 本页 "
            f"{board.get('chip_missing_n', 0)} 只获利 / 筹宽印「—」是**没到**不是没有(不回退 T−1);"
            "21:30 / 21:40 两班补齐后,23:35 研判场开工前的重建会重算本页。"
        )
    # 🔴 ctx 重锚必须看得见(`#466` 第四条机理 · 2026-09-08):此前重锚发生时
    #    ctx 点火面**恒空且不报错**,读方会把它读成「今天没有 ctx 类点火」。
    rebased = board.get("ctx_rebased")
    if rebased == "failed":
        lines.append(
            "- ⚠️ **ctx 点火面本页缺位**(按数据日重取 `entry_ctx` 失败)—— "
            "**不是「今天没有 ctx 类点火」**,是这一类没取到;`首板 / N板 / 放量突破` 等机械类不受影响。"
        )
    elif rebased:
        lines.append(
            f"- 🗓 ctx 点火面已按**数据日**重取({rebased})—— "
            "调用方按庭日建的 `entry_ctx` 与本页数据日不同日,原样用会让 ctx 类点火恒空(`#466`)。"
        )
    dirs = board.get("directions") or []
    if not dirs:
        lines.append("- (无 active 方向 · 非故障)")
    for dd in dirs:
        # `#520`:研究面点火数旁并印「本票自身点火」—— 研究面那个数含 `ctx:direction_delta`(方向级代理:
        #    昨夜研判场给方向图记一条新证据,这条方向每只 key_stock 次日都算点火)⇒ 只看它,量到的是
        #    「昨夜有没有子代理写库」而不是行情。实测 poultry 09-08 → 09-09 研究面 0/5 → 5/5,
        #    而五只的板 / 首封 / 炸板列全是「—」。共振页早有 `[自身 N]`,但每条方向的席位读的是这一行。
        _ig_res = int(dd.get("n_ignited_research", 0) or 0)
        _ig_self = int(dd.get("n_ignited_research_self", 0) or 0)
        _n_ro = int(dd.get("n_radar_only", 0) or 0)
        head = (
            f"### {dd['key']} {dd.get('name') or ''} · tier {dd.get('tier') or '—'} · "
            f"和市场线 {relations_text(dd.get('line_relations'), dd.get('relations_as_of'), _age_day)} · 成员 {dd['n_members']}"
            f"(**研究面 {dd.get('n_research', 0)}** = key_stocks {dd['n_key_stocks']} ∪ "
            f"{_chain_cell(dd)} · 概念面 {dd['n_concept']}"
            + (f"(另 {_n_ro} 个映射只喂雷达 · 不计成员)" if _n_ro else "")
            + f")· 今日点火 **{dd['n_ignited']}**"
            + f"(其中研究面 **{_ig_res}** · 本票自身点火 **{_ig_self}**"
            + (
                f" · 余 {_ig_res - _ig_self} 只仅凭方向级新证据 `ctx:direction_delta`"
                if _ig_res > _ig_self
                else ""
            )
            + ")"
        )
        lines.append(head)
        lines.append(f"- 📐 {breadth_text(dd.get('breadth'))}(DEC-227 ③ · 只印数)")
        from src.fetch.concept_purity import purity_line

        _pl = purity_line(dd.get("concept_purity") or [])
        if _pl:
            lines.append(_pl)

        def _accum_line(dd_: dict[str, Any]) -> str | None:
            ar = dd_.get("accum_rows") or []
            if not ar:
                return None
            txt = "、".join(
                f"{r['code']}{('·' + r['name']) if r.get('name') else ''}(连{r['days']}日)"
                for r in ar[:8]
            )
            return (
                f"- 🟡 **吸筹面 {len(ar)} 只**(研究面成员 · 今日**未**点火但主力资金连续净流入):{txt}"
                + (f" …共{len(ar)}只" if len(ar) > 8 else "")
            )

        _al = _accum_line(dd)
        if not dd["rows"]:
            lines.append("- 今日方向内无点火(如实 · 不是故障)")
            if _al:
                lines.append(_al)
                lines.append(
                    "  ↳ 🔴 **「无点火」不等于「没动静」** —— 吸筹面行已并入点火榜(DEC-226 §6),"
                    "这里还印说明它不在研究面(仅并列板块成员);它是给票级 `cycle_phase` 那一格的读数,不是买入信号。"
                )
            continue
        # 🔴 表头两处变更(pending_work #474 · 2026-09-08):
        #   ① 「板/首封」→「板/首封/开板」—— `open_times` 此前取了却没印,烂板与硬板长得一样
        #      (A4 `#576` ①:原印「炸N次」与 D0「炸N」同字不同量 ⇒ 改印 `当日开板N次`);
        #   ② 新增「今封」= **当日**真封单(亿),与「基因」列里的 180 天中位分开摆
        #      —— 后者已改名「封板成本」,此前都叫「封板」,读的人无从分辨。
        #   「获利 / 筹宽」两列改钉数据日 d(基因表那两列是 T−1),取不到印「—」不回退。
        lines.append(
            "| code | name | 点火 | 板/首封/开板 | 今封 | 来源 | 基因 | 上压 | 获利 | 筹宽 "
            "| 距点火 | 位置 | 主力周期读数 |"
        )
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in dd["rows"]:
            _b = f"{r['boards']}板" if r.get("boards") is not None else "—"
            if r.get("first_time"):
                _b += f"/{r['first_time']}"
            if r.get("open_times") is not None:
                _b += "/" + open_times_label(r["open_times"])
            _fd = f"{r['fd_yi']:.2f}亿" if r.get("fd_yi") is not None else "—"
            _ov = f"{r['overhang_pct']:.0f}%" if r.get("overhang_pct") is not None else "—"
            _wr = f"{r['winner_rate']:.0f}%" if r.get("winner_rate") is not None else "—"
            _cw = f"{r['chip_width_pct']:.0f}%" if r.get("chip_width_pct") is not None else "—"
            _di = f"{r['dist_ignition_td']}td" if r.get("dist_ignition_td") is not None else "—"
            lines.append(
                f"| {r['code']} | {r.get('name') or '—'} | {'+'.join(r['kinds'])} | {_b} "
                f"| {_fd} | {'+'.join(r['member_sources'])}"
                f"{('〔主营核:' + r['main_biz'] + '〕') if r.get('main_biz') else ''} "
                f"| {r['gene']} | {_ov} | {_wr} | {_cw} "
                f"| {_di} | {(r.get('chase') or '—') + (' · 庭已否·不挂' if r.get('court_veto') else '')} "
                f"| {r.get('reading') or '—'} |"
            )
        if _al:
            lines.append(_al)
    lines.append("")
    lines.append("## 今日点火共振(DEC-218 D6 · 全市场点火落在 active 方向内的比例 · 方向密度)")
    share = board.get("in_direction_share")
    lines.append(
        f"- 全市场机械点火 **{board.get('market_ignited_n', 0)}** 只(涨停 U ∪ 资格单直入 · 炸板不计),"
        f"落在 active 方向内 **{board.get('in_direction_n', 0)}** 只"
        + (f" = **{share:.0%}**" if share is not None else " = —(今日无点火 · 是读数不是缺陷)")
        + " · 方向外的进新簇线索页(`ignition_cluster_leads`),不进候选面"
    )
    # 🔴 `#466`(2026-09-08):两个密度**并排印**,不再只印全量那个 ——
    #    全量分母里 **97%** 是 `parallel_sectors` 的概念成员(实测 10 条方向;`ai_compute`
    #    1,195 只成员里 1,172 只**仅**来自概念,而链图独有全域合计只有 24 只),
    #    而 `parallel_sectors` 是**轮动**字段(已涨/正涨/待涨),答的是「隔壁板块热到哪了」。
    #    ⇒ 拿它当「这条链在不在点火」的分母,量的是另一件事。
    #    ⚠️ **不删全量那个** —— 它是「这条方向的势力范围有多热」的合法读数,
    #    删了就把一个真读数换成另一个真读数(本仓禁「静默剔除」那一族)。两个都印,标清各自问什么。
    dens = [
        f"{dd['key']} 研究面 {dd.get('n_ignited_research', 0)}/{dd.get('n_research', 0)}"
        + (f"({dd['density_research']:.1%})" if dd.get("density_research") is not None else "(—)")
        + f"[自身 {dd.get('n_ignited_research_self', 0)}]"
        + f" · 含概念面 {dd['n_ignited']}/{dd['n_members']}"
        + (f"({dd['density']:.1%})" if dd.get("density") is not None else "(—)")
        for dd in dirs
    ]
    if dens:
        lines.append("- 每方向点火密度:" + " · ".join(dens))
    lines.append(
        "- 🔴 **两个密度问的不是同一件事(`pending_work #466` · 2026-09-08 拆开)**:"
        "`研究面` = `key_stocks` ∪ 链图节点 = **这条链自己点过名的票**;"
        "`含概念面` 的分母还含 `parallel_sectors` 映射出的概念全员 —— 而 `parallel_sectors` 是"
        "**轮动**字段(已涨 / 正涨 / 待涨),答的是「隔壁板块热到哪了」。"
        "实测 10 条方向里概念边贡献 **97%** 的成员(`ai_compute` 1,195 只里 1,172 只仅来自概念,"
        "`key_stocks` 只有 12),⇒ **只看后一个数,量的几乎全是并列板块**。"
        "**判「这条链在不在点火」读前一个;判「这条方向的势力范围有多热」读后一个。**"
    )
    lines.append(
        "- 🔴 **`[自身 N]` = 研究面里「这只**票**自己点了火」的只数(`#466` 机理② · 2026-09-08 拆开)**:"
        "`研究面` 那个数含 `ctx:direction_delta` —— 它是**方向级代理**"
        "(方向图上记一条新证据,该方向**每一只** `key_stocks` 当天都被标成点火),"
        "不是这只票自己的事实。实测 2026-09-08 全域 `ctx:direction_delta` **124** 行,"
        "`fluorspar` 研究面 5/5 里 5 只**全部**只有这一条依据。"
        "⇒ **要「今天哪些票真动了」读 `[自身]`;要「这条方向今天有没有新证据」读研究面那个数。**"
    )
    lines.append(
        "- 读法:比例高 = 今天点火的落在我们看着的方向里(方向对);某方向密度高而它不是主攻 = "
        "研判场跨链裁定该答的题(D8「明日主攻」)。**这两个数是验证读数,不是买入信号。**"
    )
    lines.append("")
    return lines


def load_main_biz_lines(conn: Any, codes: list[str]) -> dict[str, str]:
    """`{code: 「申万L3 · 主营前 2 项(占比)」}`(`#645` · 只印不判).

    行业走 `src.core.industry.resolve`(行业轴唯一出口),主营走 `main_business.load_latest_segments`
    (剔结构性小计 + 同额别名去重,与 `get_company_profile` 同一套 · 不另抄)。两样都缺 ⇒ 不给该码。
    """
    from src.core.industry import resolve
    from src.db.main_business import load_latest_segments

    tags = resolve(codes)
    segs = load_latest_segments(conn, codes)
    out: dict[str, str] = {}
    for c in codes:
        tag = tags.get(c)
        parts: list[str] = []
        if tag is not None and tag.known:
            parts.append(str(tag.primary))
        top = [
            f"{r['bz_item']}{r['revenue_pct']:.0f}%"
            if r.get("revenue_pct") is not None
            else str(r["bz_item"])
            for r in (segs.get(c) or [])[:2]
        ]
        if top:
            parts.append("/".join(top))
        if parts:
            out[c] = " · ".join(parts)
    return out


def direction_ignition_board(
    conn: Any,
    d: date_type,
    *,
    entry_ctx: dict[tuple[str, date_type], Any] | None = None,
    readings: dict[str, Any] | None = None,
    chain_root: Path | None = None,
) -> dict[str, Any]:
    """编排:取成员 / 点火 / 基因 / 名字 → `build_board`(读数行由调用方按需传入,缺则不印)."""
    members = load_direction_members(conn, chain_root=chain_root)
    court_d = d
    d = latest_ignition_day(conn, d)  # 非交易日开庭 ⇒ 上一交易日(首夜 ⑦)
    ignitions = load_market_ignitions(conn, d)
    all_members: set[str] = set()
    for dm in members:
        all_members |= set(dm.members)

    # ── `#466` / `#471`:研究面(`key_stocks` ∪ 链图)才算得起逐票 K 线 —— 实测全域 206 只
    research = sorted(
        {c for dm in members for c, s in dm.members.items() if "key_stocks" in s or "chain" in s}
    )
    accum: dict[str, int] = {}
    flow_z: dict[str, float] = {}
    flow_dc: dict[str, dict[str, int]] = {}
    new_high: set[str] = set()
    breadth_quotes: dict[str, dict[str, Any]] = {}
    if research:
        # ① 放量突破补进点火面(**已有判据** `IGNITION_SOURCES.volume_breakout`,不是新造)
        try:
            for r in _rows(
                conn,
                _SQL_RESEARCH_VOL_BREAKOUT,
                {
                    "codes": research,
                    "d": d,
                    "ret": BREAKOUT_RET_MIN_PCT,
                    "vol": BREAKOUT_VOL_RATIO_MIN,
                },
            ):
                cell = ignitions.setdefault(
                    str(r["code"]), {"kinds": set(), "boards": None, "first_time": None}
                )
                cell["kinds"].add("放量突破")
        except Exception as e:  # noqa: BLE001 · 补算失败只少一类点火,不阻断本页
            logger.warning(
                f"direction_ignition · 研究面放量突破补算失败 · {type(e).__name__}: {e!s:.120}"
            )
        # ② 吸筹面(**不进点火面**)
        try:
            for r in _rows(conn, _SQL_ACCUM_FLOW, {"codes": research, "d": d}):
                if r.get("in5"):
                    accum[str(r["code"])] = ACCUM_FLOW_DAYS[1]
                    flow_dc.setdefault(str(r["code"]), {})["accum"] = int(r.get("dc5") or 0)
                elif r.get("in3"):
                    accum[str(r["code"])] = ACCUM_FLOW_DAYS[0]
                    flow_dc.setdefault(str(r["code"]), {})["accum"] = int(r.get("dc3") or 0)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"direction_ignition · 吸筹面读取失败 · {type(e).__name__}: {e!s:.120}")
        # ③ DEC-227 · 方向内三种拉升早段证据(资金 z / N 日新高 / breadth 行情)—— 各自兜底,缺一类不阻断
        try:
            for r in _rows(conn, _SQL_FLOW_Z, {"codes": research, "d": d}):
                _z = flow_z_of(r)
                if _z is not None:
                    flow_z[str(r["code"])] = _z
                    flow_dc.setdefault(str(r["code"]), {})["z"] = int(r.get("dc60") or 0)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"direction_ignition · 资金 z 读取失败 · {type(e).__name__}: {e!s:.120}")
        try:
            new_high = {
                str(r["code"])
                for r in _rows(conn, _SQL_NEW_HIGH, {"codes": research, "d": d, "n": NEW_HIGH_DAYS})
            }
        except Exception as e:  # noqa: BLE001
            logger.warning(f"direction_ignition · 新高读取失败 · {type(e).__name__}: {e!s:.120}")
        try:
            breadth_quotes = {
                str(r["code"]): dict(r)
                for r in _rows(conn, _SQL_BREADTH, {"codes": research, "d": d})
            }
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"direction_ignition · breadth 行情读取失败 · {type(e).__name__}: {e!s:.120}"
            )
    ctx_rebased: str | None = None
    if entry_ctx and court_d != d and not any(as_of == d for (_c, as_of) in entry_ctx):
        try:
            from src.db.ignition import load_entry_contexts

            entry_ctx = load_entry_contexts(conn, [(c, d) for c in research])
            ctx_rebased = f"{court_d.isoformat()}→{d.isoformat()}"
        except Exception as e:  # noqa: BLE001 · 重取失败 ⇒ 少一类点火,但必须看得见
            logger.warning(
                f"direction_ignition · ctx 重锚失败(ctx 点火面本页为空)· "
                f"{type(e).__name__}: {e!s:.120}"
            )
            ctx_rebased = "failed"
    ctx_hits = {
        str(c)
        for (c, as_of), ctx in (entry_ctx or {}).items()
        if as_of == d and getattr(ctx, "ignition_date", None) == d
    }
    _z_hits = {c for c, z in flow_z.items() if z >= FLOW_Z_ON_BOARD}
    hit_codes = sorted((set(ignitions) | ctx_hits | set(accum) | _z_hits | new_high) & all_members)
    names: dict[str, str] = {}
    genes: dict[str, dict[str, Any]] = {}
    chips: dict[str, dict[str, Any]] = {}
    if hit_codes:
        names = {
            str(r["code"]): str(r.get("name") or "")
            for r in _rows(conn, _SQL_NAMES, {"codes": hit_codes})
        }
        try:
            genes = {
                str(r["code"]): r for r in _rows(conn, _SQL_GENES, {"codes": hit_codes, "d": d})
            }
        except Exception as e:  # noqa: BLE001 · 基因读不到只少一列
            logger.warning(f"direction_ignition · 基因读取失败 · {type(e).__name__}: {e!s:.120}")
        try:
            # 当日筹码(钉死 d)· 读不到 ⇒ 获利/筹宽两列印「—」,**不回退基因的 T−1 值**
            chips = {
                str(r["code"]): r
                for r in _rows(conn, _SQL_CHIP_TODAY, {"codes": hit_codes, "d": d})
            }
        except Exception as e:  # noqa: BLE001 · 同上,少两列不阻断本页
            logger.warning(
                f"direction_ignition · 当日筹码读取失败 · {type(e).__name__}: {e!s:.120}"
            )
    # 当日筹码齐没齐(依赖核 · 见 `_SQL_CHIP_TODAY` 头注)· 核不了 ⇒ None(不造假红)
    chip_gap: dict[str, Any] | None = None
    try:
        from src.fetch.tushare_supplement import completeness_gap

        chip_gap = completeness_gap("chip_cost_tushare_daily", d, conn=conn)
    except Exception as e:  # noqa: BLE001 · 核不了只少一行提示
        logger.warning(f"direction_ignition · 当日筹码齐否核不了 · {type(e).__name__}: {e!s:.120}")
    reading_lines = {
        c: (r.line() if hasattr(r, "line") else str(r))
        for c, r in (readings or {}).items()
        if c in set(hit_codes)
    }
    # `#645` 机械面:仅凭概念入榜的票(任一方向下无研究面来源)· 读失败 ⇒ 不印这一段,不阻断本页
    main_biz: dict[str, str] = {}
    _concept_only = sorted(
        {
            c
            for dm in members
            for c, s_ in dm.members.items()
            if c in set(hit_codes) and not ({"key_stocks", "chain"} & set(s_))
        }
    )
    if _concept_only:
        try:
            main_biz = load_main_biz_lines(conn, _concept_only)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"direction_ignition · 主营核读取失败 · {type(e).__name__}: {e!s:.120}")
    # W1-8(DEC-228 ②):庭已否集与观察腿物化同源(近 5 个交易日 reject / dispose)· 读失败 = 空集不阻断
    from src.fetch.ignition_watch_materialize import court_vetoed_codes as _court_vetoed_codes

    _court_vetoed = _court_vetoed_codes(conn)
    # `#591` 映射概念纯度(读失败 ⇒ 空 · 少一行读数不阻断本页)
    try:
        from src.fetch.concept_purity import load_concept_purity

        _purity = load_concept_purity(conn, members)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"direction_ignition · 概念纯度读取失败 · {type(e).__name__}: {e!s:.120}")
        _purity = {}
    board = build_board(
        members,
        ignitions,
        chips=chips,
        d=d,
        names=names,
        genes=genes,
        entry_ctx=entry_ctx,
        reading_lines=reading_lines,
        accum=accum,
        flow_z=flow_z,
        flow_dc=flow_dc,
        new_high=new_high,
        breadth_quotes=breadth_quotes,
        court_vetoed=_court_vetoed,
        concept_purity=_purity,
        main_biz=main_biz,
    )
    board["court_vetoed_n"] = len(_court_vetoed)
    board["chip_gap"] = chip_gap
    board["chip_missing_n"] = len([c for c in hit_codes if c not in chips])
    board["court_day"] = court_d.isoformat()
    board["data_day"] = d.isoformat()
    board["ctx_rebased"] = ctx_rebased
    return board


__all__ = [
    "CHAIN_KEY_ALIASES",
    "chain_path_for",
    "CHAIN_ROOT",
    "DirectionMembers",
    "build_board",
    "direction_ignition_board",
    "extract_codes",
    "latest_ignition_day",
    "load_direction_members",
    "load_main_biz_lines",
    "load_market_ignitions",
    "render_board",
]
