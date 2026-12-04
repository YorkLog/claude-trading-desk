"""四价读数两件 —— 锚早于最新业绩披露(ISSUE-0823C)· 同环倍数一致性(ISSUE-0816O)· 0-LLM

## 共同纪律

- 🔴 **只印读数,不改价、不落选、不进任何闸或排序键**(DEC-227「证据不设闸,闸只设在动作上」)——
  四价是研判场 / ICR 的研究判断;机器只负责让「这组四价与披露时点 / 同环同伴对不上」**看得见**,
  改不改、为什么不改归研究层(哲学 3:判断归 LLM,核对归机器)。
- 缺数据与「没问题」分开说(铁律 43.1):取数失败 / 无锚日戳 / 缺目标价 / 缺一致预期各自单列,
  不混进「✅ 无」—— 「没核成」与「核了没有」在卡面上必须长得不一样。

## ① 锚早于最新业绩披露(ISSUE-0823C · 2026-09-18)

**病**:四价锚按旧利润建,票随后发了预告 / 快报 / 定期报告(利润大变)⇒ 按旧分母算出的「合理价」
恰好贴着现价 ⇒ 被读成「已涨到位 · 空间不足 · observe」,而这正是基本面拐点最陡的时刻(偏在漏机会一侧)。
XXXXXX 实证:预告 +43~65% 之后,旧锚 N ÷ 旧 EPS_ttm = Nx,恰贴当日 PE_ttm Nx;按新 TTM 重算差 N。
锚刷新流水线已随 DEC-202 退役,四价现由研判场逐链 / ICR 维护 —— **维护方是 LLM,更需要机器标出时点错位**。

**判据**:`key_stocks[].anchor_as_of` **严格早于**该票最近一次披露公告日(同日不算:同日建锚可能已纳入)。
披露三源:`earnings_forecast.ann_date`(预告)· `earnings_express.ann_date`(快报)·
`financial_statements.announcement_date`(定期报告)。🔴 条目原文只点名预告 / 快报;定期报告**同样换掉利润分母**
(XXXXXX 那次的第二个事件就是 08-20 半年报),故并入、**分开标名**,读的人能分清是哪一种。
无锚日戳 ⇒ **不可判**(方向页 🕗 已把「无 as_of 戳」算作 stale,这里不重复下结论)。

## ② 同环倍数一致性(ISSUE-0816O · 2026-09-18)

**病**:同一卡点环的一供 / 二供(601208 东材 vs 605589 圣泉)四价由不同子代理在不同轮次建,
隐含倍数差 2.5 倍,而**跨标的一致性从来没有检查环节**(那次发现纯属偶然)。

**口径**(条目「为什么判不出」= 先定哪个 forward PE 口径是对的 —— 在这里写死,不留给读的人猜):
- **倍数 = 目标价 ÷ FY1 一致预期 EPS**。EPS 取 `db.consensus_forward`(全系统单一口径,与证据包 seg5
  「前瞻 PE」**同一段 SQL**:每家券商最新一篇取中位 · 年份从数据日推 · eps≤0 剔)。
  🔴 不用 `stocks.consensus_eps_2027`(同花顺聚合列 = 另一个口径,`consensus_forward` 模块头明写不许混)。
  FY1 而不是 FY2:与 seg5 PEG / 行业溢价的主口径一致,覆盖家数也更稳。
- **分组 = 同方向 × 同 `link_role` × 同 `sector` 环标签**(条目原提案「同一 link_role + 同一卡点环」;
  `sector` 是 key_stocks 里唯一写着「环」的结构化字段 —— 只按 link_role 分会把玻纤布和树脂比在一起)。
  环标签写法不同 ⇒ 分到两组;**分组本身也是读数**(组名照印)。
- **极差 = 组内可算成员的最高 ÷ 最低**(组小 2~5 只,不用分位);**卡面精度**(一位小数)> 1.5 标 ⚠️
  —— 条目原提案线,与 `scripts/exp1_mech_anchor_flip.GAP_RATIO_THRESHOLD` 同数;**标记不是闸**。
- **并印现价倍数极差**(现价 ÷ 同一 EPS · 同一批成员):两个极差相近 ⇒ 离散是市场定价给的、四价跟着走;
  目标极差明显大于现价极差 ⇒ 离散是四价自己造的。哪个算「不一致」是判断,归研究层。

**与已有检查器的分工**(铁律 36.3 · `SYSTEM_SELF_CHECKS`「同环倍数极差缺口检查器」):
`scripts/exp1_mech_anchor_flip.py --gap-check` 量的是**全行业现价**倍数 p90/p10、人工按需跑、源是同花顺聚合列;
本读数量的是**同环四价隐含**倍数、每晚随证据包进方向页(四价维护方研判场 / ICR 的读物)。两者不互相替代。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime
from typing import Any

#: 四价键名单一真相(`active_directions` 模块头明写「复用既有常量,不另立一份」)
from src.db.active_directions import _KEY_STOCK_NUMERIC_KEYS as FOUR_PRICE_KEYS
from src.db.consensus_forward import FRESH_MIN_ORGS

#: 披露类型 → 卡面短名(键 = `SQL_LATEST_DISCLOSURES` 里的 kind 字面量)
DISCLOSURE_KIND_CN: dict[str, str] = {"forecast": "预告", "express": "快报", "report": "定期报告"}

#: 同一天多种披露并列时取哪个名(实际报表 > 快报 > 预告 · 只影响标名,不影响「是否早于」)
_KIND_RANK: dict[str, int] = {"forecast": 0, "express": 1, "report": 2}

#: 卡面字形:「披露在锚之后」(F0 锚日标签 / F0 目标价格 / 方向页四价格共用一个字形)
MARK_DISCLOSURE_AFTER_ANCHOR = "📢"

#: 同环倍数极差标记线(ISSUE-0816O 原提案 · 按卡面一位小数比 · **标记不是闸**)
RING_SPREAD_MARK = 1.5

#: 最近一次披露(三源各取最近公告日 · ≤ 数据日)
SQL_LATEST_DISCLOSURES = """
SELECT code, kind, max(ann_date) AS ann_date FROM (
    SELECT code, ann_date, 'forecast' AS kind FROM earnings_forecast
    WHERE code = ANY(%(codes)s) AND ann_date <= %(d)s
    UNION ALL
    SELECT code, ann_date, 'express' AS kind FROM earnings_express
    WHERE code = ANY(%(codes)s) AND ann_date <= %(d)s
    UNION ALL
    SELECT code, announcement_date AS ann_date, 'report' AS kind FROM financial_statements
    WHERE code = ANY(%(codes)s) AND announcement_date <= %(d)s
) t
GROUP BY code, kind
"""

#: 现价(原始收盘 · `daily_quotes.close` 是原价列)· 限 20 天窗:长停牌票的旧价不当现价
SQL_RING_CLOSE = """
SELECT DISTINCT ON (code) code, close, trade_date FROM daily_quotes
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(d)s::date - 20 AND close IS NOT NULL AND close > 0
ORDER BY code, trade_date DESC
"""


def parse_date(v: Any) -> date_type | None:
    """date / datetime / ISO 串(取前 10 位)→ date;缺 / 不可解析 ⇒ None(不猜)."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date_type):
        return v
    if not v:
        return None
    try:
        return date_type.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _pos_float(v: Any) -> float | None:
    """正数才算数(目标价 / EPS / 现价 ≤0 或非数 ⇒ None:亏损 EPS 下倍数无意义)."""
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


# ══ ① 锚早于最新业绩披露(ISSUE-0823C)══════════════════════════════════════


def has_any_price(item: Mapping[str, Any]) -> bool:
    """这一项 key_stock 至少有一个四价(正数)· 四价全空 ⇒ 锚日戳管的对象不存在,📢 不判(不是「没问题」)."""
    return any(_pos_float(item.get(k)) is not None for k in FOUR_PRICE_KEYS)


@dataclass(frozen=True)
class AnchorDisclosure:
    """一只 key_stock 的锚日早于它最近一次业绩披露(纯事实 · 无判断)."""

    anchor_as_of: date_type
    kind: str
    ann_date: date_type

    @property
    def kind_cn(self) -> str:
        return DISCLOSURE_KIND_CN.get(self.kind, self.kind)

    def tag(self) -> str:
        """并进 F0 锚日标签 `〔研判场文@MM-DD · …〕`(锚日已在标签头,不重复)."""
        return f"{MARK_DISCLOSURE_AFTER_ANCHOR}锚早于{self.kind_cn}@{self.ann_date:%m-%d}"

    def short(self) -> str:
        """F0 目标价格 / 方向页汇总行(自带锚日)."""
        return (
            f"{MARK_DISCLOSURE_AFTER_ANCHOR}锚@{self.anchor_as_of:%m-%d}"
            f"<{self.kind_cn}@{self.ann_date:%m-%d}"
        )


def read_latest_disclosures(
    conn: Any, codes: Iterable[str], d: date_type
) -> dict[str, dict[str, date_type]]:
    """`{code: {kind: 最近公告日}}` · **失败直接抛** —— 调用方各自降级并把失败印出来(不在这里吞成空)."""
    code_list = sorted({str(c) for c in codes if c})
    if not code_list:
        return {}
    out: dict[str, dict[str, date_type]] = {}
    for r in conn.execute(SQL_LATEST_DISCLOSURES, {"codes": code_list, "d": d}).fetchall():
        dd = parse_date(r["ann_date"])
        if dd is None:
            continue
        out.setdefault(str(r["code"]), {})[str(r["kind"])] = dd
    return out


def anchor_vs_disclosures(
    anchor_as_of: Any, latest: Mapping[str, date_type] | None
) -> AnchorDisclosure | None:
    """锚日 **严格早于** 最近一次披露 ⇒ 返那次披露;否则 None(纯函数).

    None 有两种来源,调用方要分开计数:锚日戳缺 / 不可解析(不可判)· 锚日之后没有披露(判了,没有)。
    """
    anchor = parse_date(anchor_as_of)
    if anchor is None or not latest:
        return None
    # 值统一过 `parse_date`:datetime 是 date 的子类,但 datetime 与 date 直接比大小会抛 TypeError
    after = [
        (dd, k) for k, v in latest.items() if (dd := parse_date(v)) is not None and dd > anchor
    ]
    if not after:
        return None
    dd, kind = max(after, key=lambda t: (t[0], _KIND_RANK.get(t[1], -1)))
    return AnchorDisclosure(anchor_as_of=anchor, kind=kind, ann_date=dd)


def anchor_disclosure_lines(
    flagged: Sequence[tuple[str, AnchorDisclosure]],
    *,
    judgeable: int,
    no_stamp: int,
    no_price: int = 0,
    error: str | None = None,
) -> list[str]:
    """方向页汇总行 · 三态分开说:取数失败 / 核了没有 / 核出 N 只(**空也印一行 · 0 是读数**)."""
    head = f"{MARK_DISCLOSURE_AFTER_ANCHOR} **锚 vs 最新业绩披露**(ISSUE-0823C · 只印读数不设闸)"
    rule = (
        "判据:锚日 `anchor_as_of` **严格早于**该票最近一次预告 / 快报 / 定期报告公告日(同日不算)"
        " ⇒ 四价的利润分母可能还是披露前的,「距锚很近 ⇒ 空间不足」可能是假信号"
        "(XXXXXX:预告 +43~65% 后旧锚 PE 恰贴现价 PE)"
    )
    if error:
        return [
            f"- 🔴 {head}:披露表取数失败({error})⇒ 本晚**没核成**,"
            "不是「锚都比披露新」;要用锚论证贵贱的票请现查 `query_earnings_forecast` / "
            "`query_earnings_express` / 定期报告披露日"
        ]
    stamp_txt = (
        f"可判 {judgeable} 只(不可判:无锚日戳 {no_stamp} 只 · 四价全空 {no_price} 只 · 均已计入 🕗)"
    )
    if not flagged:
        return [f"- ✅ {head}:{stamp_txt} · 无一只锚日早于最近一次业绩披露 · {rule}"]
    seen: list[str] = []
    for code, ad in flagged:
        cell = f"{code}({ad.short()})"
        if cell not in seen:
            seen.append(cell)
    return [
        f"- {head}:**{len(flagged)}/{judgeable} 只锚日早于最近一次业绩披露**({stamp_txt}):"
        + " · ".join(seen),
        f"　· {rule}。**只印不改价、不落选、不是闸** —— 重定四价,或维持并写明「这次披露为什么不改锚」,"
        "归研判场逐链 / ICR;庭拿带 📢 的锚论证「已越目标 / 空间不足」前须先看这一行",
    ]


# ══ ② 同环倍数一致性(ISSUE-0816O)══════════════════════════════════════════


@dataclass(frozen=True)
class RingMember:
    """同环一个成员的倍数原料(纯事实)."""

    code: str
    target: float | None
    close: float | None
    eps_fy1: float | None
    n_org: int | None = None
    #: ISSUE-0903M · 新鲜度(`consensus_forward` 第 5 条):True = 披露后更新不足 3 家、回退全窗 ·
    #: False = 用的披露后子集 · None = 披露日未知(或调用方没传)
    stale_mix: bool | None = None
    #: 选用集里最旧一篇报告日(ISO 串或 date · 卡面印 YY-MM-DD)
    oldest_rd: Any = None
    #: DEC-144 票级(2026-09-18)· `eps_fy1` 来自哪:`consensus`(券商中位)/ `system`(券商 <3 家时回退
    #: `key_stocks[].system_eps_forward` 的 base · 卡面标「系统自测·孤证」· 永不进 RR)
    eps_source: str = "consensus"
    #: 2026-10-31 · 券商同财年 EPS 中位 ≤ 0(转亏)且没有系统自测可回退 ⇒ `eps_fy1` 为 None 的原因是「转亏」不是「缺一致预期」
    #: (`consensus_forward` 口径第 4 条 · 转亏不算倍数,但卡面要说是转亏)
    turned_loss: bool = False

    @property
    def target_pe(self) -> float | None:
        """目标价隐含倍数 = 目标价 ÷ FY1 一致预期 EPS(任一缺 / ≤0 ⇒ None)."""
        if self.target is None or self.eps_fy1 is None:
            return None
        return self.target / self.eps_fy1

    @property
    def market_pe(self) -> float | None:
        """现价倍数 = 现价 ÷ 同一 EPS(对照用)."""
        if self.close is None or self.eps_fy1 is None:
            return None
        return self.close / self.eps_fy1


def _spread(vals: Sequence[float]) -> float | None:
    return (max(vals) / min(vals)) if len(vals) >= 2 and min(vals) > 0 else None


@dataclass(frozen=True)
class RingGroup:
    """同方向 × 同 link_role × 同 sector 环标签的一组(≥2 个成员才成组)."""

    direction_key: str
    link_role: str
    sector: str
    members: tuple[RingMember, ...]

    @property
    def comparable(self) -> tuple[RingMember, ...]:
        return tuple(m for m in self.members if m.target_pe is not None)

    @property
    def spread(self) -> float | None:
        """目标隐含倍数极差(最高 ÷ 最低)· 组内可算 <2 只 ⇒ None(不可比 ≠ 一致)."""
        return _spread([m.target_pe for m in self.comparable if m.target_pe is not None])

    @property
    def market_spread(self) -> float | None:
        """**同一批可比成员**的现价倍数极差(换一批成员比就不是对照了)."""
        return _spread([m.market_pe for m in self.comparable if m.market_pe is not None])

    @property
    def flagged(self) -> bool:
        """按卡面精度比(印 `1.5x` 的组不标 ⚠️ —— 与 `pack_consistency` 同一条「只比印出来的精度」)."""
        s = self.spread
        return s is not None and round(s, 1) > RING_SPREAD_MARK


@dataclass(frozen=True)
class RingScan:
    groups: tuple[RingGroup, ...]
    singletons: int
    unlabeled: int
    fy_year: int | None


def read_ring_inputs(
    conn: Any, codes: Iterable[str], d: date_type
) -> tuple[dict[str, dict[str, Any]], dict[str, float]]:
    """(前瞻 EPS `{code: consensus_forward 行}`, 现价 `{code: close}`)· 失败直接抛(调用方降级并印出失败).

    🔴 EPS 只走 `consensus_forward.forward_eps`(单一口径 · 需要真连接:它自己开 dict_row 游标)。
    """
    from src.db.consensus_forward import forward_eps

    code_list = sorted({str(c) for c in codes if c})
    if not code_list:
        return {}, {}
    fwd = forward_eps(conn, code_list, d)
    closes: dict[str, float] = {}
    for r in conn.execute(SQL_RING_CLOSE, {"codes": code_list, "d": d}).fetchall():
        c = _pos_float(r["close"])
        if c is not None:
            closes[str(r["code"])] = c
    return fwd, closes


def system_base_for_fy(sef: Any, fy: int | None) -> float | None:
    """`key_stocks[].system_eps_forward` 里与 fy 同财年的 base(>0)· 财年对不上 / 缺 ⇒ None(纯函数)."""
    if not isinstance(sef, dict) or fy is None:
        return None
    try:
        if int(str(sef.get("fy")).strip()) != int(fy):
            return None
    except (TypeError, ValueError):
        return None
    _e = sef.get("eps")
    eps: dict[str, Any] = _e if isinstance(_e, dict) else {}
    return _pos_float(eps.get("base"))


def build_ring_scan(
    directions: Iterable[Mapping[str, Any]],
    fwd: Mapping[str, Mapping[str, Any]],
    closes: Mapping[str, float],
    *,
    fy_year: int | None = None,
) -> RingScan:
    """方向行(带 `direction_key` / `key_stocks`)→ 同环分组(纯函数)."""
    buckets: dict[tuple[str, str, str], list[RingMember]] = {}
    unlabeled = 0
    fy = fy_year
    for dr in directions:
        dk = str(dr.get("direction_key") or "")
        for k in dr.get("key_stocks") or []:
            if not isinstance(k, dict) or not k.get("code"):
                continue
            role = str(k.get("link_role") or "").strip()
            sector = str(k.get("sector") or "").strip()
            if not role or not sector:
                unlabeled += 1
                continue
            code = str(k["code"])
            f = fwd.get(code) or {}
            if fy is None and f.get("fy1_year") is not None:
                try:
                    fy = int(f["fy1_year"])
                except (TypeError, ValueError):
                    fy = None
            n_raw = f.get("n_org_fy1")
            _sm = f.get("stale_mix_fy1")
            eps1 = _pos_float(f.get("eps_fy1"))
            src = "consensus"
            # ⭐ DEC-144 票级(2026-09-18)· 券商覆盖缺或 <3 家 ⇒ 回退该票自己的系统自测 base(同财年)· 标孤证 · 只印不设闸
            if not (isinstance(n_raw, (int, float)) and n_raw >= FRESH_MIN_ORGS):
                _sb = system_base_for_fy(k.get("system_eps_forward"), fy or f.get("fy1_year"))
                if _sb is not None:
                    eps1, src = _sb, "system"
            buckets.setdefault((dk, role, sector), []).append(
                RingMember(
                    code=code,
                    target=_pos_float(k.get("target_price")),
                    close=_pos_float(closes.get(code)),
                    eps_fy1=eps1,
                    n_org=int(n_raw) if isinstance(n_raw, (int, float)) else None,
                    stale_mix=bool(_sm) if _sm is not None else None,
                    oldest_rd=f.get("oldest_rd_fy1"),
                    eps_source=src,
                    turned_loss=bool(f.get("turned_loss_fy1")) and eps1 is None,
                )
            )
    groups = tuple(
        RingGroup(direction_key=dk, link_role=role, sector=sector, members=tuple(ms))
        for (dk, role, sector), ms in buckets.items()
        if len(ms) >= 2
    )
    singletons = sum(1 for ms in buckets.values() if len(ms) < 2)
    return RingScan(groups=groups, singletons=singletons, unlabeled=unlabeled, fy_year=fy)


def _member_cell(m: RingMember) -> str:
    if m.target_pe is None:
        if m.target is None:
            why = "缺目标价"
        elif m.turned_loss:
            why = "券商中位转亏·不算倍数"
        else:
            why = "缺一致预期·无系统自测"
        return f"{m.code}({why})"
    mk = f"{m.market_pe:.0f}x" if m.market_pe is not None else "—"
    if m.eps_source == "system":
        # DEC-144 票级 · 分母是该票自己的系统自测 base(券商 <3 家的回退)· 明标,别让人当成券商中位读
        return f"{m.code} {mk}→{m.target_pe:.0f}x(系统自测·孤证)"
    # ISSUE-0903M · 家数后并印最旧一篇与混旧标:39 家旧口径与 7 家新口径在「n」上看着前者更可信,方向却是反的
    n = f"n{m.n_org}" if m.n_org is not None else ""
    old = parse_date(m.oldest_rd)
    if old is not None:
        n += f"·最旧{old:%y-%m-%d}"
    if m.stale_mix is True:
        n += "⚠️混旧"
    n = f"({n})" if n else ""
    return f"{m.code} {mk}→{m.target_pe:.0f}x{n}"


def ring_multiple_lines(scan: RingScan | None, *, error: str | None = None) -> list[str]:
    """方向页「同环倍数一致性」块 · 三态:取数失败 / 无可比组 / 逐组读数(⚠️ 组在前 · 空也印一行)."""
    head = "🔎 **同环倍数一致性**(ISSUE-0816O · 只印读数不设闸)"
    if error or scan is None:
        return [f"- 🔴 {head}:取数失败({error or '无数据'})⇒ 本晚**没核成**,不是「同环倍数都一致」"]
    fy = f"{scan.fy_year}E" if scan.fy_year else "FY1"
    caliber = (
        f"口径:目标价 ÷ {fy} 一致预期 EPS(`consensus_forward` 单一口径 · 与 seg5 前瞻 PE 同源"
        " · 只取该票最近一次业绩披露后的报告,披露后更新 <3 家回退全窗并标 ⚠️混旧)"
        " · 分组 = 同方向 × 同 `link_role` × 同 `sector` 环标签 · 极差 = 组内最高 ÷ 最低"
        f" · >{RING_SPREAD_MARK:.1f}x 标 ⚠️(**标记不是闸**)· 成员格 `代码 现价倍数→目标倍数(n 家)`"
        " · 括号里的「现价 x」= 同批成员现价倍数极差:与目标极差相近 ⇒ 离散是市场给的、四价跟着走;"
        "目标极差明显更大 ⇒ 离散是四价自己造的(哪个算不一致归研判场 / ICR 判)"
        " · 券商 <3 家的成员回退 `key_stocks[].system_eps_forward` 的 base(格印「系统自测·孤证」· DEC-144 票级 · 永不进 RR)"
    )
    comparable = [g for g in scan.groups if g.spread is not None]
    incomparable = [g for g in scan.groups if g.spread is None]
    tail_bits: list[str] = []
    if incomparable:
        miss_t = sum(1 for g in incomparable for m in g.members if m.target is None)
        miss_e = sum(
            1
            for g in incomparable
            for m in g.members
            if m.target is not None and m.eps_fy1 is None and not m.turned_loss
        )
        loss_n = sum(
            1
            for g in incomparable
            for m in g.members
            if m.target is not None and m.eps_fy1 is None and m.turned_loss
        )
        _loss_txt = f" · 券商中位转亏 {loss_n} 只" if loss_n else ""
        tail_bits.append(
            f"{len(incomparable)} 组组内可算 <2 只(缺目标价 {miss_t} 只 · 缺 {fy} 一致预期 {miss_e} 只{_loss_txt})"
        )
    if scan.singletons:
        tail_bits.append(f"单成员环 {scan.singletons} 个(无同伴可比)")
    if scan.unlabeled:
        tail_bits.append(f"缺 link_role / sector 标签 {scan.unlabeled} 只(分不了组)")
    if not comparable:
        return [
            f"- {head}:**可比组 0 个**"
            + (f"({' · '.join(tail_bits)})" if tail_bits else "")
            + f" · {caliber}"
        ]
    n_flag = sum(1 for g in comparable if g.flagged)
    lines = [
        f"- {head}:可比组 {len(comparable)} 个 · **极差 >{RING_SPREAD_MARK:.1f}x 的 {n_flag} 个** · {caliber}"
    ]
    for g in sorted(comparable, key=lambda x: (not x.flagged, -(x.spread or 0.0))):
        tpes = [m.target_pe for m in g.comparable if m.target_pe is not None]
        ms = g.market_spread
        lines.append(
            f"　· {'⚠️ ' if g.flagged else ''}`{g.direction_key}·{g.link_role}·{g.sector}` "
            f"目标 {min(tpes):.0f}x~{max(tpes):.0f}x **极差 {g.spread:.1f}x**"
            f"(现价 {f'{ms:.1f}x' if ms is not None else '—'})· "
            + " · ".join(_member_cell(m) for m in g.members)
        )
    if tail_bits:
        lines.append(f"　· 不可比:{' · '.join(tail_bits)}")
    return lines


__all__ = [
    "DISCLOSURE_KIND_CN",
    "FOUR_PRICE_KEYS",
    "MARK_DISCLOSURE_AFTER_ANCHOR",
    "RING_SPREAD_MARK",
    "SQL_LATEST_DISCLOSURES",
    "SQL_RING_CLOSE",
    "AnchorDisclosure",
    "RingGroup",
    "RingMember",
    "RingScan",
    "anchor_disclosure_lines",
    "anchor_vs_disclosures",
    "build_ring_scan",
    "has_any_price",
    "parse_date",
    "read_latest_disclosures",
    "read_ring_inputs",
    "ring_multiple_lines",
]
