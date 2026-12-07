"""真实赔率 / 账户胜率 —— 从**已平仓周期的真金白银**算,不是从反事实价算。

## 为什么建这个模块(2026-08-16 · 全链量化后拍板)

真核链条,每一格都验过:

| 环节 | 状态 | 真值 @2026-08-16 |
|---|---|---|
| ① 建议 | ✅ | v4 窗买入侧 41 只 |
| ② 执行率 | ✅ 已有 `funnel_weekly_metrics.compute_execution_rate` | **5.26%**,且 **5/6** 实际交易的票系统**从没推荐过** |
| ③ 成交流水 | ✅ 完整 | `cash_ledger` N 笔真金额 · 93% 挂 decision |
| ④ 逐日持仓 | ✅ 完整 | `holdings_eod_snapshot` 48 天 |
| ⑤ **真实盈亏** | ✅ **完整** | `holding_cycles` 26 周期 · N 笔可算真 ROI |
| ⑥ **学习闭环读它们** | 🔴 **零** | 校准链只读 `decisions.t_alpha` |

🔴 **结论:数据一条都不缺,缺的是最后一根线。**
校准链读的 `t_alpha` 是「建议之后价格怎么走」——
**一条从没被执行的建议,只要方向对就算 win**。那度量的是**意见**,不是**钱**。
本模块度量钱。

## 与 `expected_value.ODDS` 的关系(不替换 · 并列)

`ODDS` 是**先验常数**(`swing (12.0, 8.0)` / `t1 (5.0, 3.5)`,`quality_tier` 标 `design_constant`)。
本模块产**实证读数**,两者并列显示,**差额本身就是信息**。
⚠️ **不自动替换先验** —— 样本还太小(见 `min_n` 门),且替换赔率会直接改变下注量,
属已拍板事项(DEC-128/DEC-181),要走用户拍板(铁律 41.6 边界1)。

## 🔴 守恒校验必须先于接线(否则是把脏数据接进校准)

实证:`XXXXXX` 周期 `ledger_gap_n=0`(代码认为账本完好)而 **ROI = N**。
真相 —— `cost_basis_history` 只有一笔买入(07-27 @N × **N 股** = 34,640),
而卖出收回 **176,000** ⇒ 隐含卖价 44 元,一天内从 8.66 涨到 44 不可能
⇒ **买入漏记了,只有最后一笔进账本**。

**现行 `ledger_gap_n` 只检「缺价 / 缺股数」,不检守恒** ——
它回答「这笔流水字段全不全」,不回答「这个周期加起来讲不讲得通」。
⇒ 本模块自带周期级守恒门:**违反的一律不参与赔率统计**,并如实列出来。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.core.const_probe import probe_gate

ROI_TRUST_ABS_MAX = 150.0

#: 能出报表的最小可信周期数(低于此连读数都不报 —— 2 个周期画不出分布)。
MIN_TRUSTED_N = 6

#: 🔴 **`conclusive` 要求赢/亏两侧各自都够,不是总数够**(2026-08-16 首跑当场自曝)。
#:
#: 首跑读数 trusted_n=6 ≥ MIN_TRUSTED_N ⇒ 旧判据标「样本够给结论」,
#: 而其中 **win_n 只有 2** —— 用 2 个样本估 `win_avg_pct`,而它要去当 EV 里的 `win_pct`。
#: 口径:σ(单周期 ROI)实测约 17pp ⇒ 想把单侧均值估到 SE ≤5pp 需 n ≥ (17/5)² ≈ **12**。
#: n=2 时 SE≈12pp,**比先验 win_pct(12.0)本身还大** ⇒ 那不叫结论,叫巧合。
#:
#: ⚠️ 定成 12 会让现在长期显示「不足以给结论」——**那是对的**,不是判据太严。
#: 一个总是说「够了」的门等于没有门(与 `calibration_metrics` 刻意不设告警阈值同理)。
MIN_SIDE_N = 12

#: 🔴 `holding_cycles.origin` 为 NULL 的历史周期归这一档 —— **不摊进任何一桶**。
#:
#: 0216 之前归档的周期没有来源快照(现查 26 个周期 origin 全 NULL)。把它们默认塞进
#: `system` 会让「系统赔率」继续包含自主成交(**正是 DEC-215 要治的那个病**);塞进 `owner`
#: 则是另一个方向的编造。⇒ 单列一档,读方照印,**它自己就是「这段历史分不开」的读数**。
ORIGIN_LEGACY = "legacy_pre_dec215"

#: 守恒不通过的稳定 code(返 code 不返散文 —— 同 `dossier_layers.bet_ready` 手法)
TRUST_OK = ""
TRUST_NO_INVEST = "no_invest"  # total_invested<=0:买入侧完全没入账
TRUST_LEDGER_GAP = "ledger_gap"  # 代码自己标了缺口
TRUST_ROI_OUTLIER = "roi_outlier"
TRUST_OPEN = "still_open"  # 未平仓,不参与已实现统计


@dataclass(frozen=True)
class OddsReading:
    """一个轨(或全账户)的真实赔率读数。"""

    track: str
    trusted_n: int
    excluded_n: int
    win_n: int
    loss_n: int
    win_rate: float | None
    win_avg_pct: float | None  # 赢的周期平均 ROI(对应先验 win_pct)
    loss_avg_pct: float | None  # 输的周期平均 ROI(负数 · 对应先验 −loss_pct)
    roi_min: float | None
    roi_max: float | None
    #: 够不够格去替换先验赔率。🔴 **两侧各自都要 ≥ MIN_SIDE_N**(见该常量注释:
    #: 只看总数会把 win_n=2 标成「样本够」,而那 2 个样本正要去当 EV 里的 win_pct)。
    conclusive: bool

    def as_dict(self) -> dict[str, Any]:
        def _r(x: float | None) -> float | None:
            return None if x is None else round(x, 4)

        return {
            "track": self.track,
            "trusted_n": self.trusted_n,
            "excluded_n": self.excluded_n,
            "win_n": self.win_n,
            "loss_n": self.loss_n,
            "win_rate": _r(self.win_rate),
            "win_avg_pct": _r(self.win_avg_pct),
            "loss_avg_pct": _r(self.loss_avg_pct),
            "roi_min": _r(self.roi_min),
            "roi_max": _r(self.roi_max),
            "conclusive": self.conclusive,
        }


def cycle_roi(cycle: dict[str, Any]) -> float | None:
    """周期 ROI% = realized_pnl / total_invested × 100。投入 ≤0 → None(算不出不猜)。"""
    inv = cycle.get("total_invested")
    pnl = cycle.get("realized_pnl")
    if inv is None or pnl is None:
        return None
    try:
        inv_f, pnl_f = float(inv), float(pnl)
    except (TypeError, ValueError):
        return None
    if inv_f <= 0:
        return None
    return pnl_f / inv_f * 100.0


def cycle_trust(cycle: dict[str, Any]) -> tuple[bool, str]:
    """周期能不能进赔率统计 → (可信, 稳定 code)。

    🔴 **守恒门在这里,不在 `ledger_gap_n`**:后者只检「字段全不全」,
    答不了「这个周期加起来讲不讲得通」。XXXXXX 就是 `gap=0` 而 ROI N
    —— 买入只记了一笔 N 股,卖出却收回 176,000。
    """
    if cycle.get("closed_at") is None:
        return False, TRUST_OPEN
    roi = cycle_roi(cycle)
    if roi is None:
        return False, TRUST_NO_INVEST
    if int(cycle.get("ledger_gap_n") or 0) > 0:
        return False, TRUST_LEDGER_GAP
    probe_gate(  # ISSUE-0817C 轨2(hit = 离群被剔)
        "realized_odds.ROI_TRUST_ABS_MAX",
        value=abs(roi),
        threshold=ROI_TRUST_ABS_MAX,
        hit=abs(roi) > ROI_TRUST_ABS_MAX,
    )
    if abs(roi) > ROI_TRUST_ABS_MAX:
        return False, TRUST_ROI_OUTLIER
    return True, TRUST_OK


def realized_odds(cycles: list[dict[str, Any]], *, track: str = "all") -> OddsReading:
    """从已平仓周期算真实赔率。**只用可信周期**,被剔除的计入 `excluded_n`。

    win/loss 口径与 `expected_value.expected_value` 对齐:
    `win_avg_pct` 对应先验的 `win_pct`,`loss_avg_pct` 是负数(先验的 `loss_pct` 是正数,取绝对值比)。
    """
    rois = [cycle_roi(c) for c in cycles if cycle_trust(c)[0]]
    kept = [r for r in rois if r is not None]
    excluded = len(cycles) - len(kept)
    if not kept:
        return OddsReading(track, 0, excluded, 0, 0, None, None, None, None, None, False)
    wins = [r for r in kept if r > 0]
    losses = [r for r in kept if r <= 0]
    probe_gate(  # ISSUE-0817C 轨2:两侧各自够不够(hit = 够 ⇒ 可替换先验赔率)
        "realized_odds.MIN_SIDE_N",
        value=float(min(len(wins), len(losses))),
        threshold=float(MIN_SIDE_N),
        hit=(len(wins) >= MIN_SIDE_N and len(losses) >= MIN_SIDE_N),
        wins=len(wins),
        losses=len(losses),
    )
    return OddsReading(
        track=track,
        trusted_n=len(kept),
        excluded_n=excluded,
        win_n=len(wins),
        loss_n=len(losses),
        win_rate=len(wins) / len(kept),
        win_avg_pct=(sum(wins) / len(wins)) if wins else None,
        loss_avg_pct=(sum(losses) / len(losses)) if losses else None,
        roi_min=min(kept),
        roi_max=max(kept),
        conclusive=(
            len(kept) >= MIN_TRUSTED_N and len(wins) >= MIN_SIDE_N and len(losses) >= MIN_SIDE_N
        ),
    )


def realized_odds_by_origin(cycles: list[dict[str, Any]]) -> dict[str, OddsReading]:
    """按 `holding_cycles.origin` 分桶的真实赔率(DEC-215 §1.4 · PLAN 6.9).

    ## 它答的是哪个问题

    「**系统的**真实赔率」这个数**从来没有被算对过** —— 证据包把 26 个已平仓周期
    (现查 100% 用户自主成交)当作系统赔率印。分桶之后,`system` 那一行才是系统的成绩单,
    `owner` 那一行是自主仓的成绩单,**两行都要印**(某股是自主仓,它的出场效率正是被点名
    的问题 —— 分开算不是为了给谁免责)。

    🔴 **`origin` 与买卖 side 是两个正交维度,别混成一个。** `playbook_outcomes.side`
    分的是「这条兑现记录属于买腿还是卖腿」;`origin` 分的是「这个仓位当初是谁决定买的」。
    同一个周期同时有 side 和 origin,任何一处把它们并成一列都会让两个问题一起答不出来。

    ⚠️ 桶键 = 每行的 `origin`(`system` / `owner` / `mixed` / `unlinked`),仍为空的归
    `ORIGIN_LEGACY` 单列。**不做任何归并** —— `mixed` 不许摊进 system/owner 两边
    (它的意思正是「摊不开」),`unlinked` 不许当成 owner。

    🔴 调用前先过一遍 `holdings.fill_cycle_origin(conn, cycles)`:0216 之前归档的周期没有
    `origin` 快照,但它们的归档账本还在、判据也还在 ⇒ **读时现算**。不过那一步就会全部落进
    `ORIGIN_LEGACY`,而那正是把一个**算得出来的答案**说成算不出。

    返回 `{桶: OddsReading}`,只含**有周期**的桶(空桶不造行 —— 造出来的 n=0 行会被读成
    「这一档没赚到钱」而不是「这一档没有样本」)。
    """
    by_bucket: dict[str, list[dict[str, Any]]] = {}
    for c in cycles:
        key = str(c.get("origin") or ORIGIN_LEGACY)
        by_bucket.setdefault(key, []).append(c)
    return {k: realized_odds(v, track=k) for k, v in sorted(by_bucket.items())}


def realized_odds_origin_lines(by_origin: dict[str, OddsReading] | None) -> list[str]:
    """周会 / 证据包「真实赔率」的 **system / owner 分行**(文案单一生成口 · 由读方接线).

    🔴 **`system` 桶为空时必须印出来,不许静默省略** —— 「系统的赔率算不出」和
    「系统赔率还行」在卡面上必须长得完全不一样。现状(2026-09-03)正是前者:
    全部已平仓周期都在 `legacy_pre_dec215` 档,系统那一行的样本数是 0。
    """
    if not by_origin:
        return ["⚠️ **真实赔率按来源分行:未跑成** —— 本行缺位是如实报告,不是「两边一样」"]
    label = {
        "system": "系统建议仓",
        "owner": "自主仓",
        "mixed": "混合仓(摊不开 · 不并入任何一边)",
        "unlinked": "归不了因",
        ORIGIN_LEGACY: "0216 之前归档(**无来源快照** · 这段历史分不开)",
    }
    out: list[str] = []
    for bucket in ("system", "owner", "mixed", "unlinked", ORIGIN_LEGACY):
        r = by_origin.get(bucket)
        name = label.get(bucket, bucket)
        if r is None:
            if bucket == "owner":
                # 🔴 DEC-332 ③:2026-11-12 起新周期全部是系统仓 ⇒ 自主仓这一档只会越来越空(不是 0 赔率 · 也不再有新样本)
                out.append(
                    f"· **{name}**:窗内无已平仓周期 · 直接成交期(2026-11-12)起不再有新的自主仓周期(DEC-332 · 只剩历史)"
                )
            elif bucket == "system":
                out.append(
                    f"· **{name}**:可信已平仓周期 **0 个** ⇒ 这一档**算不出赔率**(不是 0 赔率)"
                )
            continue
        d = r.as_dict()
        w, ll = d.get("win_avg_pct"), d.get("loss_avg_pct")
        if w is None or ll is None or not ll:
            out.append(
                f"· **{name}**:可信周期 {d['trusted_n']}(剔除 {d['excluded_n']})⇒ "
                "赢/亏均值算不出(单侧无样本)"
            )
            continue
        rr = round(float(w) / abs(float(ll)), 2)
        out.append(
            f"· **{name}**:可信周期 {d['trusted_n']}(剔除 {d['excluded_n']})· "
            f"赢均 +{round(float(w), 2)}% / 亏均 −{round(abs(float(ll)), 2)}% ⇒ 实测 RR {rr} · "
            f"胜率 {d['win_rate']} · "
            + ("**样本够给结论**" if d["conclusive"] else "⚠️ **样本不足,只作对照不作结论**")
        )
    out.append(
        "口径:来源标签自 **2026-09-03** 起生效(DEC-215 §1.4)· 该日之前归档的周期没有快照,"
        "由 `holdings.fill_cycle_origin` 按同一套判据**从归档账本现算**;算不出的(归档账本里"
        "没有任何建仓 entry)才落最后一档 —— **那一档不是「系统的」也不是「自主的」,是分不开的**。"
        "⚠️ 切换日之前的历史读数是**混在一起**的那个数,与本表两行不可直接比。"
    )
    return out


def excluded_detail(cycles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """被剔除的周期逐条列出 —— **剔除必须可见**,否则「样本少」和「被静默丢掉」分不开。"""
    out = []
    for c in cycles:
        ok, code = cycle_trust(c)
        if ok:
            continue
        out.append(
            {
                "code": c.get("code"),
                "cycle_seq": c.get("cycle_seq"),
                "reason": code,
                "roi_pct": (lambda v: None if v is None else round(v, 2))(cycle_roi(c)),
                "total_invested": c.get("total_invested"),
                "total_recovered": c.get("total_recovered"),
            }
        )
    return out


__all__ = [
    "MIN_SIDE_N",
    "ORIGIN_LEGACY",
    "MIN_TRUSTED_N",
    "ROI_TRUST_ABS_MAX",
    "TRUST_LEDGER_GAP",
    "TRUST_NO_INVEST",
    "TRUST_OK",
    "TRUST_OPEN",
    "TRUST_ROI_OUTLIER",
    "OddsReading",
    "cycle_roi",
    "cycle_trust",
    "excluded_detail",
    "realized_odds",
    "realized_odds_by_origin",  # DEC-215 §1.4 · 系统 / 自主 分行
    "realized_odds_origin_lines",
]
