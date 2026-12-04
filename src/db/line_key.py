"""「同一线」口径的单一出处(DEC-289 P2 / P3 · 2026-10-16 · W3 · DEC-301 A1 · 2026-10-22).

⚠️ DEC-289 钦定(2026-10-16)· DEC-301 A1 订正(2026-10-22用户拍板(略))·
同一线 = 归属线(DEC-306 一票一源)∪ 同日同线的簇 ∪ 主驱动相同 ∪ 扣大盘后走势同涨同跌 · 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-301-*.md

## 为什么要有它(10-16 v1 实例)

作战清单(已随 DEC-338 退役)「同一线最多 `SAME_LINE_MAX` 只」原来按庭手写的 `main_line` 文本分组 —— 301282 / 002134 写 `market_mainline:PCB#467`,
XXXXXX 写 `ai_compute_chain`,三只的主驱动都是印制电路板(20 日 ρ N / N / N),同一条线进了三只。
标签可以换着写,票的联动换不掉 ⇒ 线的身份交给机器按三种关系并,再加一层逐对的走势关系:

1. **缝合主线**:票在同一个跨日缝合的市场主线簇里(`market_mainline_daily.cluster_id` · W2 去同名前提后的 id)。
   🔴 **一票只认一条线**(DEC-306 一票一源 · 取代 M-1「当龙头的簇,否则名次最好」):`home_line.load_homes` 认出的那条
   (涨停原因 → 主驱动 → 无线 · 夜里预裁 / 写口 / 夜闸 / 白天快核同一份);无线 ⇒ 这一种关系不并。
   概念聚簇里一只涨停票常同时命中三五个簇,原来逐个都并 ⇒ 每只多归属的票在簇与簇之间搭一座桥:2026-10-20 夜
   19 个簇(百度概念 · 机器人 · 端侧AI · 数据安全 · 电力物联网 · 军工「羊」字辈 · 中俄贸易 …)经它们并成一条线 20 只,
   清单只容 2 只、7 张条件买被迫改观察 —— 与 ③ 主驱动近义「逐对判、不并节点」是同一种桥接病(W1 · 10-16)。
2. **同日同线的多个簇**:同一天两个簇龙头相同或涨停成员重叠过半(`stitch_score` 的档 3 / 档 1 · 跨日才有意义的档 2「换龙接棒」不用)⇒ 一条线被两个标签拆开(文化传媒概念 / IP 经济)
3. **主驱动相同**:`stock_main_driver_daily` 最新一行(≤14 自然日内)`has_driver` ∧(同码 ∨ 互在近义集 · W1 `same_driver` 口径)
4. **走势同涨同跌**(DEC-301 A1):扣掉中证1000 后近 `COMOVE_WINDOW_TD` 个交易日的日收益相关 ≥ `COMOVE_RHO_MIN`。
   同线上限防的是「同涨同跌的集中风险」,名字与题材簇都只是它的近似:10-21 夜研判场缝成一条「AI 应用 / 数据要素」的
   清单两只 603138 × 002929 扣大盘相关只有 0.19(不是一注),而 601999 × 603999 0.80、002835 × 301159 0.74
   (是一注,且 002835 / 301159 不在同一簇 —— 只按簇会漏)。
   🔴 **这一层只逐对数、不并线**(`comove_peers` · `battle_plan.same_line_errs` · 执行官写口):10-21 夜回放按并查集并,
   ρ 0.61~0.63 的几座桥(002929 ~ 600178 · 002368 ~ 600178)把华为汽车龙头、出版两只一路串进数据安全那条线(10 只一线)
   —— 与模块头第 1 条的多归属桥接同病。⇒ 一只票只有和**已选的 `SAME_LINE_MAX` 只都直接**同线(同一机器线 key 或直接走势相关)
   才算「同一线的第三只」,线 key 本身仍只由前三种关系定。

🔴 **庭手写的 `main_line` 不再并线**(DEC-301 A1):研判场把多个题材簇缝成一条主攻线是「钱往哪迁」的判断(授权单位 ·
`lines[]` 的名字),不是「会不会一起跌」;10-21 夜它把 6 个簇缝成一条,写口照名字只放进 2 只,同夜被「程序底线」类挡下的
那批次日均 +1.37%(与判买组 +1.49% 差不多)。`main_line` 只当卡面分组与授权单位的名字。

读不到主线页 / 主驱动表 / 走势(新表首夜空 · 读库失败)⇒ 那一种关系不并,`inputs` 如实标缺 —— 不猜。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

#: 🔴 DEC-301 A1(2026-10-22 · 判据五件登记 `constant_registry` `line_key.COMOVE_*`):走势同线的基准 / 窗口 / 门槛 / 最少观测
#:   基准 = 中证1000(候选面主体是中小盘 · 10-21 并线核实用的同一把尺)· 40 个交易日 · ρ ≥ 0.6 · 两只共同交易日 ≥ 20 才判
COMOVE_BENCH = "000852"
COMOVE_WINDOW_TD = 40
COMOVE_RHO_MIN = 0.6
COMOVE_MIN_OBS = 20


@dataclass
class LineInfo:
    """一只票所在的线 · `line_key` 稳定可比(同一线的票 key 相同) · `reasons` 人话说明为什么并在一起."""

    line_key: str
    members: list[str]
    reasons: list[str] = field(default_factory=list)
    #: 🔴 2026-10-26 · 这条线包含的主线页簇号(并查集组里全部 `k:` 节点 · 升序)—— 线不止一个簇时(主驱动相同 / 近义把两条归属线连成一组)
    #:    读方按这一组认(作战计划 `lines[].cluster_ids` · 线脉搏种子 / 昨夜龙头 / 盘中簇认领 / 线规模峰值 / 授权线判定〔旧计划行 · 已随 DEC-338 退役〕)
    clusters: list[int] = field(default_factory=list)


class _UF:
    def __init__(self) -> None:
        self.p: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def _hits(row: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for e in row.get("hit_codes") or []:
        c = e.get("code") if isinstance(e, dict) else e
        if c:
            out.add(str(c))
    if row.get("leader_code"):
        out.add(str(row["leader_code"]))
    return out


def primary_cluster(
    code: str, clusters: list[dict[str, Any]], homes: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, int]:
    """一只票的线(纯函数)· 返 (簇行 | None, 命中簇数)。

    🔴 DEC-306:`homes` 给了 ⇒ 就是它的归属线(`home_line.Home.cluster_key` 对上的那一行 · 无线 / 那一行不在 ⇒ None);
    不给 ⇒ 旧口径(它当龙头的簇优先,否则名次最好)—— **生产调用方一律传 `homes`**(读失败传 `{}` = 不认线),
    旧口径只留给纯函数单测;`tests/unit/fetch/test_dec306_home_line.py` 钉生产读方不传 None。
    """
    hits = [r for r in clusters if code in _hits(r)]
    if homes is not None:
        h = homes.get(code)
        ck = h.cluster_key if h is not None else None
        row = next((r for r in clusters if ck and str(r.get("cluster_key") or "") == ck), None)
        return row, len(hits)
    if not hits:
        return None, 0
    led = [r for r in hits if str(r.get("leader_code") or "") == code]
    pool = led or hits

    def _rk(r: dict[str, Any]) -> tuple[int, int]:
        raw_rank = r.get("rank")
        try:
            rank = int(raw_rank) if raw_rank is not None else 10**6
        except (TypeError, ValueError):
            rank = 10**6
        return rank, int(r["cluster_id"])

    return min(pool, key=_rk), len(hits)


def line_groups(
    codes: list[str],
    *,
    clusters: list[dict[str, Any]] | None = None,
    drivers: dict[str, dict[str, Any]] | None = None,
    comove: dict[tuple[str, str], float] | None = None,
    homes: dict[str, Any] | None = None,
) -> dict[str, LineInfo]:
    """纯函数:每只票 ⇒ 它所在的线(`homes` = DEC-306 归属表 · 给了 ⇒ 第 1 条按它).

    `clusters` = 同一数据日的主线页行(`cluster_id` · `cluster_name` · `leader_code` · `hit_codes`);
    `drivers` = {code: {has_driver, driver_code, driver_name}};
    `comove` 只用来在 `reasons` 里印走势读数,**不并线**(模块头第 4 条 · 逐对数见 `comove_peers`)。
    庭手写的 `main_line` 不进来(DEC-301 A1 · 模块头)。
    """
    from src.fetch.market_mainline_daily import stitch_score

    uf = _UF()
    why: dict[tuple[str, str], str] = {}
    nodes = [f"c:{c}" for c in codes]
    for n in nodes:
        uf.find(n)
    # ② 同日同线的多个簇先并成一个簇组 —— 同日只认「龙头相同」(档 3)或「成员过半」(档 1 · 小集合口径 · 共享 ≥ 下限);
    #    跨日的「换龙接棒」档(A 的龙头是 B 的成员)放到同一天就是多归属搭桥,不用(模块头第 1 条)
    cl = [r for r in clusters or [] if r.get("cluster_id") is not None]
    views = [_same_day_view(r) for r in cl]
    for i, a in enumerate(views):
        for b in views[i + 1 :]:
            s = stitch_score(a, b)
            if s is not None and s[0] in (1, 3):
                uf.union(f"k:{a['cluster_id']}", f"k:{b['cluster_id']}")
                why.setdefault(
                    (f"k:{a['cluster_id']}", f"k:{b['cluster_id']}"),
                    f"{a.get('cluster_name') or a['cluster_id']} 与 {b.get('cluster_name') or b['cluster_id']} 同日同线(龙头相同或涨停成员过半)",
                )
    # ① 票 ↔ 归属线(一票一源 · DEC-306 · 不按多归属逐个并 —— 见模块头第 1 条)
    prim_cid: dict[str, str] = {}
    for c in codes:
        prim, n_hit = primary_cluster(c, cl, homes)
        if prim is None or prim.get("cluster_id") is None:
            continue
        prim_cid[c] = str(prim["cluster_id"])
        uf.union(f"c:{c}", f"k:{prim['cluster_id']}")
        why.setdefault(
            (c, f"k:{prim['cluster_id']}"),
            (
                f"缝合主线 #{prim['cluster_id']} {prim.get('cluster_name') or ''}".strip()
                + (f"(归属线 · 另挂名 {n_hit - 1} 簇不并)" if n_hit > 1 else "")
            ),
        )
    # ③ 主驱动相同(W1 `same_driver` 口径:同码 ∨ 一方主驱动在另一方近义集里)—— **逐对**判,不把近义集并成节点:
    #    节点并法会经第三块宽板块把互不近义的两条线桥接起来(W1 独立评审 10-16:锂电池 ⊃ 储能 ⊂ 逆变器 ⇒ 24 只一线)
    from src.analytics.main_driver import same_driver

    dd = {
        c: (drivers or {}).get(c) or {}
        for c in codes
        if ((drivers or {}).get(c) or {}).get("has_driver")
        and ((drivers or {}).get(c) or {}).get("driver_code")
    }
    for c, d in dd.items():
        uf.union(f"c:{c}", f"d:{d['driver_code']}")
        why.setdefault(
            (c, f"d:{d['driver_code']}"), f"主驱动 {d.get('driver_name') or d['driver_code']}"
        )
    dcs = sorted(dd)
    for i, ca in enumerate(dcs):
        for cb in dcs[i + 1 :]:
            da, db = dd[ca], dd[cb]
            if str(da["driver_code"]) != str(db["driver_code"]) and same_driver(da, db):
                uf.union(f"c:{ca}", f"c:{cb}")
                why.setdefault(
                    (ca, f"c:{cb}"),
                    f"主驱动近义 {da.get('driver_name') or da['driver_code']} ~ {db.get('driver_name') or db['driver_code']}",
                )
    groups: dict[str, list[str]] = {}
    for c in codes:
        groups.setdefault(uf.find(f"c:{c}"), []).append(c)
    nodes_of: dict[str, list[str]] = {}
    for n in list(uf.p):
        nodes_of.setdefault(uf.find(n), []).append(n)
    out: dict[str, LineInfo] = {}
    for root, members in groups.items():
        reasons = sorted(
            {
                w
                for (a_, node), w in why.items()
                if uf.find(node) == root
                and (a_ in members or (a_.startswith("k:") and uf.find(a_) == root))
            }
        )
        key = _stable_key(nodes_of.get(root, [root]), members, prim_cid)
        cl_ids = sorted(
            int(n.split(":", 1)[1])
            for n in nodes_of.get(root, [])
            if n.startswith("k:") and n.split(":", 1)[1].lstrip("-").isdigit()
        )
        for c in members:
            out[c] = LineInfo(
                line_key=key, members=sorted(members), reasons=list(reasons), clusters=cl_ids
            )
    # ④ 走势只印读数(不并线 · 模块头第 4 条)
    cs = set(codes)
    for (ca, cb), rho in sorted((comove or {}).items()):
        if ca in cs and cb in cs and rho is not None and float(rho) >= COMOVE_RHO_MIN:
            txt = f"走势同涨同跌 {ca}~{cb} ρ={float(rho):.2f}(扣中证1000 · {COMOVE_WINDOW_TD} 日)"
            for c in (ca, cb):
                if txt not in out[c].reasons:
                    out[c].reasons.append(txt)
    return out


def comove_peers(
    code: str, others: list[str], comove: dict[tuple[str, str], float] | None
) -> dict[str, float]:
    """纯函数(DEC-301 A1):`others` 里与 `code` 扣大盘后走势直接相关 ≥ `COMOVE_RHO_MIN` 的票 ⇒ {码: ρ}(只逐对 · 不传递)."""
    out: dict[str, float] = {}
    for o in others:
        if o == code:
            continue
        k = (code, o) if code < o else (o, code)
        rho = (comove or {}).get(k)
        if rho is not None and float(rho) >= COMOVE_RHO_MIN:
            out[o] = float(rho)
    return out


# rule:line.same_line_max
def same_line_peers(
    code: str,
    others: list[str],
    infos: dict[str, LineInfo],
    comove: dict[tuple[str, str], float] | None = None,
) -> dict[str, str]:
    """纯函数(DEC-301 A1 · 「同一线」唯一判法):`others` 里与 `code` 同一线的票 ⇒ {码: 为什么}。
    同一线 = 同一机器线 key(归属线 ∪ 同日同线簇 ∪ 主驱动)∨ 扣大盘后走势直接相关 ≥ `COMOVE_RHO_MIN`(逐对 · 不传递)."""
    me = infos.get(code)
    out: dict[str, str] = {}
    for o in others:
        if o == code:
            continue
        oi = infos.get(o)
        if me is not None and oi is not None and oi.line_key == me.line_key:
            out[o] = f"同一机器线 {me.line_key}"
    for o, rho in comove_peers(code, others, comove).items():
        out.setdefault(o, f"走势同涨同跌 ρ={rho:.2f}")
    return out


def _same_day_view(row: dict[str, Any]) -> dict[str, Any]:
    """同日同线比较用的行(纯函数 · DEC-306):行带归属键 ⇒ 成员只留归属本线的票;旧行(没有 `home` 键)原样."""
    from src.fetch.home_line import HOME_KEY

    hc = row.get("hit_codes") or []
    if not any(isinstance(e, dict) and HOME_KEY in e for e in hc):
        return row
    ck = str(row.get("cluster_key") or "")
    return {
        **row,
        "hit_codes": [e for e in hc if isinstance(e, dict) and str(e.get(HOME_KEY) or "") == ck],
    }


def _stable_key(
    nodes: list[str], members: list[str], prim_cid: dict[str, str] | None = None
) -> str:
    """线 key(按组里**锚节点**取 · 不随并查集根漂):有缝合主线簇 ⇒ `mainline:<簇 id>`;否则有主驱动 ⇒ `driver:<最小码>`;
    否则 ⇒ `solo:<组内最小码>`(只靠走势并起来的组也落这一档 · W1 评审 ⑤:原按根取,根恒是票节点 ⇒ 分支从没走到)。

    🔴 2026-10-26 · 簇 id 取**组里成员归属最多的那个簇**(并列取小号 · 没有成员归属其中任何一簇才退回最小号):
    读方把 `mainline:<id>` 当「这条线的簇」用(线脉搏种子 / 昨夜龙头 / 线规模峰值 / 盘中簇认领),
    取最小号会指到并进来的别的簇(10-26 作战计划主攻线「工业机器人」= `mainline:525` 数据安全)."""
    by: dict[str, list[str]] = {}
    for n in nodes:
        kind, _, val = n.partition(":")
        by.setdefault(kind, []).append(val)
    if by.get("k"):
        ks = by["k"]
        cnt: dict[str, int] = {}
        for m in members:
            v = (prim_cid or {}).get(m)
            if v is not None and v in ks:
                cnt[v] = cnt.get(v, 0) + 1
        if cnt:
            return f"mainline:{min(cnt, key=lambda v: (-cnt[v], len(v), v))}"
        return f"mainline:{min(ks, key=lambda v: (len(v), v))}"
    if by.get("d"):
        return f"driver:{min(by['d'])}"
    return f"solo:{min(members)}"


# ════════════════════ 规范线键(W2a · W0-SPEC §1.2 · DEC-338)════════════════════
#
# 规范线键 = 主线页的 `cluster_key`(`reason:<题材词>`);盘中临时簇本来就是同形。取键**只经** `canonical_line_key`。
# 旧键空间(八种 · `inventory/B1` §5a)不再产出,读旧数据时由它映射到规范键:
#   簇号(`#492` / 492)· `mainline:<簇号>` → 页上那一簇的 `cluster_key`
#   `home:<ck>` · `emergent:<键>` → 剥掉前缀再认
#   `intraday:<簇名>` · `court:<线名>` · 盘中簇名 → 先拿成员用现成缝合尺缝到页上(`market_mainline_daily.stitch_score` ·
#      与线脉搏 `_stitcher` 同一把尺)· 缝不上再按名字对页上的线 · 都不上:盘中簇 ⇒ `reason:<簇名>`(新线)· `court:` ⇒ None(不凭名字造线)
#   `driver:<码>` · `solo:<码>` → 成员的归属线(`homes`)里最多的那条 · 认不出 ⇒ None
#   `off_main` / 空 ⇒ None(不是一条线)
# 「线起」的板块键 `board:<板块名>` 不是线键(W0-SPEC §1.2)⇒ 原样返回、不映射。

LINE_KEY_PREFIX = "reason:"
BOARD_KEY_PREFIX = "board:"
_OLD_CID_RE = re.compile(r"^(?:mainline:|#)?(\d+)$")


def _norm_name(s: Any) -> str:
    return "".join(str(s or "").split()).lower()


def _page_by_cid(page_rows: Any) -> dict[int, str]:
    out: dict[int, str] = {}
    for r in page_rows or []:
        cid, ck = r.get("cluster_id"), r.get("cluster_key")
        if cid is not None and ck:
            out.setdefault(int(cid), str(ck))
    return out


def stitch_to_page(
    name: str,
    members: Any,
    page_rows: Any,
    *,
    leader: str | None = None,
) -> str | None:
    """一个盘中簇(名 + 成员 + 可选龙头)缝到页上哪一条线 ⇒ 那条线的 `cluster_key` · 缝不上 ⇒ None(纯函数).

    尺 = `market_mainline_daily.stitch_score`(同龙头 > 换龙接棒 > 成员过半且共享 ≥2)· 多条都缝得上取分最高的(同分取页上名次靠前的)·
    与线脉搏 `_stitcher` 同一把尺(那里返 `mainline:<簇号>`,这里返规范键)。"""
    from src.fetch.market_mainline_daily import stitch_score

    mem = sorted({str(c) for c in (members or ()) if c})
    if not mem and not leader:
        return None
    r = {"cluster_name": name, "hit_codes": mem, "leader_code": leader}
    best: tuple[tuple[int, float], int, str] | None = None
    for i, p in enumerate(page_rows or []):
        ck = p.get("cluster_key")
        if not ck:
            continue
        sc = stitch_score(r, p)
        if sc is None:
            continue
        cand = (sc, -i, str(ck))
        if best is None or (cand[0], cand[1]) > (best[0], best[1]):
            best = cand
    return best[2] if best else None


def _page_by_name(name: str, page_rows: Any) -> str | None:
    n = _norm_name(name)
    if not n:
        return None
    for r in page_rows or []:
        ck = str(r.get("cluster_key") or "")
        word = ck[len(LINE_KEY_PREFIX) :] if ck.startswith(LINE_KEY_PREFIX) else ""
        if n in (_norm_name(r.get("cluster_name")), _norm_name(word)):
            return ck or None
    return None


def _home_key(h: Any) -> str | None:
    if h is None:
        return None
    if isinstance(h, str):
        return h or None
    ck = getattr(h, "cluster_key", None)
    if ck is None and isinstance(h, dict):
        ck = h.get("cluster_key")
    return str(ck) if ck else None


def canonical_line_key(
    raw: Any,
    *,
    page_rows: Any = None,
    members: Any = None,
    homes: Any = None,
    leader: str | None = None,
) -> str | None:
    """任一键空间的线键 / 簇号 / 盘中簇名 ⇒ 规范线键 `reason:<题材词>`(纯函数 · 映射表见本节头)· 认不出 ⇒ None.

    `page_rows` = 昨夜主线页行(`cluster_id · cluster_key · cluster_name · leader_code · hit_codes` · 簇号 / 缝合 / 名字都对它);
    `members` = 这个簇 / 这组票的成员码(缝合与 `driver:` / `solo:` 用);`homes` = {码: Home 或 cluster_key}(`driver:` / `solo:` 用);
    `leader` = 盘中簇的龙头(缝合尺档 3 / 档 2 用 · 可缺)。"""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return _page_by_cid(page_rows).get(raw)
    s = str(raw).strip()
    if not s or s == "off_main":
        return None
    if s.startswith(BOARD_KEY_PREFIX):
        return s  # 线起的板块键不是线键 · 原样
    m = _OLD_CID_RE.match(s)
    if m:
        return _page_by_cid(page_rows).get(int(m.group(1)))
    head, sep, rest = s.partition(":")
    if sep and head in ("home", "emergent"):
        return canonical_line_key(
            rest, page_rows=page_rows, members=members, homes=homes, leader=leader
        )
    if sep and head in ("driver", "solo"):
        mem = [str(c) for c in (members or ()) if c] or ([rest] if head == "solo" else [])
        cnt: dict[str, int] = {}
        for c in mem:
            k = _home_key((homes or {}).get(c))
            if k:
                cnt[k] = cnt.get(k, 0) + 1
        if not cnt:
            return None
        return min(cnt, key=lambda k: (-cnt[k], k))
    page_keys = {str(r.get("cluster_key") or "") for r in page_rows or []}
    if s.startswith(LINE_KEY_PREFIX):
        if s in page_keys:
            return s
        word = s[len(LINE_KEY_PREFIX) :]
        return stitch_to_page(word, members, page_rows, leader=leader) or s
    name = rest if sep and head in ("intraday", "court") else s
    hit = stitch_to_page(name, members, page_rows, leader=leader) if members or leader else None
    if hit:
        return hit
    by_name = _page_by_name(name, page_rows)
    if by_name:
        return by_name
    if sep and head == "court":
        return None  # 庭写的线名对不上页上任何一条 ⇒ 不凭名字造线
    clean = "".join(name.split())
    return f"{LINE_KEY_PREFIX}{clean}" if clean else None


_SQL_CLUSTERS = """
SELECT trade_date, cluster_id, cluster_key, cluster_name, labels, n_up, leader_code, hit_codes, rank FROM market_mainline_daily
WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s)
  AND cluster_id IS NOT NULL
"""
_SQL_DRIVERS = """
SELECT DISTINCT ON (code) code, has_driver, driver_code, driver_name, rho, beta, trade_date, inputs_presence
FROM stock_main_driver_daily WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(d)s::date - 14
ORDER BY code, trade_date DESC
"""


#: 走势同线(DEC-301 A1):基准近 W+1 个交易日 · 个股前复权收盘 · 日收益减基准日收益后逐对相关(SQL 里不写百分号 · 铁律 38③)
_SQL_COMOVE = """
WITH days AS (
  SELECT trade_date FROM benchmark_quotes WHERE code = %(bench)s AND trade_date <= %(d)s
  ORDER BY trade_date DESC LIMIT %(w1)s
), b AS (
  SELECT trade_date, close / NULLIF(lag(close) OVER (ORDER BY trade_date), 0) - 1 AS rb
  FROM benchmark_quotes WHERE code = %(bench)s AND trade_date IN (SELECT trade_date FROM days)
), s AS (
  SELECT code, trade_date, close / NULLIF(lag(close) OVER (PARTITION BY code ORDER BY trade_date), 0) - 1 AS r
  FROM daily_quotes_qfq WHERE code = ANY(%(codes)s) AND close IS NOT NULL
    AND trade_date IN (SELECT trade_date FROM days)
), e AS (
  SELECT s.code, s.trade_date, s.r - b.rb AS x FROM s JOIN b USING (trade_date)
  WHERE s.r IS NOT NULL AND b.rb IS NOT NULL
)
SELECT a.code AS ca, c.code AS cb, count(*) AS n, corr(a.x, c.x) AS rho
FROM e a JOIN e c ON a.trade_date = c.trade_date AND a.code < c.code
GROUP BY 1, 2 HAVING count(*) >= %(min_obs)s
"""


def load_comove(conn: Any, codes: list[str], as_of: date) -> dict[tuple[str, str], float] | None:
    """走势相关(DEC-301 A1)· 返 {(a, b): ρ}(a<b · 只含共同交易日 ≥ `COMOVE_MIN_OBS` 的对)· 读失败返 None(= 这一种关系不并)."""
    uniq = sorted({str(c) for c in codes if c})
    if len(uniq) < 2:
        return {}
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                _SQL_COMOVE,
                {
                    "bench": COMOVE_BENCH,
                    "d": as_of,
                    "w1": COMOVE_WINDOW_TD + 1,
                    "codes": uniq,
                    "min_obs": COMOVE_MIN_OBS,
                },
            )
            return {
                (str(r["ca"]), str(r["cb"])): float(r["rho"])
                for r in cur.fetchall()
                if r.get("rho") is not None
            }
    except Exception as e:  # noqa: BLE001 · 读不到 = 不并 · 不反噬写口
        logger.warning(f"line_key · 走势相关读失败(本次不按走势并)· {type(e).__name__}: {e!s:.120}")
        return None


def load_line_context(
    conn: Any, codes: list[str], as_of: date
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, bool]]:
    """读主线页(≤ as_of 最近一个数据日)与主驱动最新行 · 每一读包保存点,失败 = 那一种关系不并(如实标缺)."""
    inputs = {"mainline": False, "main_driver": False}
    clusters: list[dict[str, Any]] = []
    drivers: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_CLUSTERS, {"d": as_of})
            clusters = [dict(r) for r in cur.fetchall()]
            inputs["mainline"] = bool(clusters)
    except Exception as e:  # noqa: BLE001 · 读不到 = 不并 · 不反噬写口
        logger.warning(
            f"line_key · 主线页读失败(本次不按缝合主线并)· {type(e).__name__}: {e!s:.120}"
        )
    if codes:
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_DRIVERS, {"codes": list(codes), "d": as_of})
                drivers = {str(r["code"]): dict(r) for r in cur.fetchall()}
                inputs["main_driver"] = bool(drivers)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"line_key · 主驱动读失败(本次不按主驱动并)· {type(e).__name__}: {e!s:.120}"
            )
    return clusters, drivers, inputs


def lines_for(
    conn: Any, codes: list[str], as_of: date
) -> tuple[dict[str, LineInfo], dict[str, bool]]:
    """DB 版:读上下文 + 纯函数分组 · 返 ({code: LineInfo}, inputs 缺位标记)。
    走势逐对关系另由 `load_comove` 取(数「同一线第三只」的调用方自己取 · DEC-301 A1)."""
    clusters, drivers, inputs = load_line_context(conn, codes, as_of)
    homes = load_line_homes(conn, clusters, codes)
    inputs["home_line"] = homes is not None
    return line_groups(codes, clusters=clusters, drivers=drivers, homes=homes or {}), inputs


def load_line_homes(
    conn: Any, clusters: list[dict[str, Any]], codes: list[str]
) -> dict[str, Any] | None:
    """主线页那一数据日的归属表(DEC-306 · `home_line.load_homes` 唯一入口)· 读失败 ⇒ None(第 1 条不并 · 如实标缺)."""
    if not clusters or not codes:
        return {}
    try:
        from src.fetch.home_line import load_homes

        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            return load_homes(cur, clusters, codes, clusters[0]["trade_date"])
    except Exception as e:  # noqa: BLE001 · 读不到 = 不并 · 不反噬写口
        logger.warning(
            f"line_key · 归属表读失败(本次不按缝合主线并)· {type(e).__name__}: {e!s:.120}"
        )
        return None
