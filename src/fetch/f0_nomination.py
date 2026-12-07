"""🔴 **本模块的「主线外机械发现面」已于 2026-08-30 退役**(用户当场拍板)

> 说明:(略)更早一次:「F0 已经降级到给定时任务和大模型
> 提供数据了,**不作为否决或者提权的功能**了。」
> ⇒ 判据七个字:**不否决、不提权**。

## 为什么它是「闸」

它用三道机械闸(①十旗全无 ②资金/席位证据 ③机械锚 RR top12)从主线外自己挑 12 只票
**直接塞进裁决庭的桌面** —— 那是在替产业研究行使「哪些主线外票值得看」的裁定权,
而第③闸的判据(同行业共识 forward PE)**与产业逻辑毫无关系**。
实测漏斗:3,692 → 1,015 → 923 → **锚丢 912** → 11 只 ⇒
决定发现面宽度的是**券商共识 EPS 的覆盖率**,而共识覆盖天然偏向大票。

## 功能迁移清单(铁律 31 v4 硬条款 · 每条标去向)

| 原功能 | 去向 |
|---|---|
| 主线外票的**发现** | **迁移** → `ignition_cluster_leads`:点火池 − 研究池 差集按**环节级概念**聚类,产「新簇立项线索」给**研判场**(≤3/晚),**不进庭的买入清单**(DEC-203 反馈回路的落点) |
| 闸②的**资金证据腿**(`swing_fund_leg_mkt` · PLAN 1.13 起唯一一条) | 🔴 **2026-09-02 DEC-212 §1.1 / E-1 起:本模块内整条删除**(判据蓝图不留)· 数据供应照旧由 `redflag_daily` 生产,消费方只剩**证据包事实列**(`fund_z` 格)—— 点火池那个消费方也同批退役 |
| 闸③的**机械锚 RR** | **有意废止**:判据与产业逻辑无关;且庭侧 RR 几何由 DEC-198 用真实三价现算,本来就不依赖它 |
| `_mainline_rows` 纯函数 | **保留**(本来就不写库 · 供对账) |

## 还留着什么

`_mainline_rows` / `_mechanical_rows` 作为**纯函数**保留,供对账与回溯;
`run_f0_nomination` 保留但**不再写 `shortlist_daily`** —— 它现在只返回漏斗读数(数据供应)。
🔴 **不要因为「它现在什么都不写」就把它删掉再造一个** —— 漏斗计数是我们唯一
能回答「机械面今天有多少票」的读数,而那个问题在复盘时会被问到。

---

## (历史)原 docstring —— v6 F0 提名源 · 通道②机械发现面(2026-08-27 · v6-construction 组A · 拍板 #11)

挂 redflag_daily_job 尾步串行跑(20:05 红旗完 → 提名 → 20:08 证据包渲染读到,
零时序竞态)。**分工(主持 08-27 对齐)**:

1. **通道①主线直通 = C 组**(evidence_pack_render 内:active key_stocks ∧ 红旗
   hard 全绿)——本模块曾实现过一份,已按主持裁定撤掉(同概念两份实现 = v4 病史
   第一复发点);`_mainline_rows` 保留为纯函数供对账,不写库。
2. **通道②主线外机械发现面三道闸 = 本模块**(拍板 #11 原文):
   ① 十旗全无(当日无 hard/advisory flag,hard no_data 也排除——闸门语义不可下注不提名);
   ② 当日真实资金/席位证据(**两条腿取并集**):
      `lhb_list` 当日席位净买 >0 ∨ `swing_fund_leg_mkt` z ≥ 0.95
      (tushare **全市场** · 主力 = 超大+大 · PLAN 1.13 起是唯一一条资金腿);
      —— em 观察面腿已退役(序列中途换过定义 · 详见闸②处注释)。
      🔴 **2026-09-02 DEC-212 §1.1 起资金腿也已删,闸② 只剩席位腿**(见闸②处删除疫苗)。
   ③ 按 RR 排序每日 top 12 截断(F0 总规模不变)。
   RR 三价:entry=最新收盘;stop=1×ATR20 地板;target=机械锚(主持 08-27 裁定口径:
   同行业共识 forward PE 中位 × 2027E 共识 EPS;三弃权:亏损/无共识/行业样本 <3
   → no_anchor 落选,如实计数)。sources='mechanical'。

**庭对 mechanical 票只有立项/provisional 两动作**——闸在 C 组 record_decision 层
enforce(sources 值即区分标记,复用现有列不加新列防同概念两份实现);本模块只负责
生产与标记。护栏(用户拍板 #11 附加):不挤占深研票——已在主线/已在当日 F0 的票
不重复提名。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("fetch")

F0_MECH_TOP_N = 12  # 拍板 #11:每日 top 10-15 截断,取中值
# 🔴 **`F0_MECH_FUND_Z_MIN = 0.95` 已删**(DEC-212 §1.1 / DEC-210 E-1 · 2026-09-02 用户拍板)
#    它是闸② 资金腿的 z 线,也是渲染侧「资金z证据」入围券的同一判据(两处共用一个常量)。
#    E-1 把资金流整个撤出「方向依据」⇒ 两处的**消费**同批删,常量随之删干净。
#    ⚠️ 删除疫苗:别看到「闸② 只剩席位腿」就以为漏了一条,那是拍板删的;
#    z 的**数据供应**没停(`redflag_daily.swing_fund_leg_mkt` 照产),
#    只是它现在只能当事实印,不能当入围判据。翻案门:恢复须拿反证推翻同期镜像实测(ρ 当日 0.354 · 次日 0.0085)。
F0_ANCHOR_MIN_INDUSTRY_N = 3  # 机械锚行业样本下限(主持锚口径三弃权之「行业分类可疑」代理)


def _mainline_rows(as_of: date) -> list[dict[str, Any]]:
    with db_session() as conn:
        dirs = conn.execute(
            "SELECT direction_key, key_stocks FROM active_directions"
            " WHERE status = 'active' AND retired_at IS NULL"
        ).fetchall()
        quotes = {
            r["code"]: r
            for r in conn.execute(
                "SELECT DISTINCT ON (code) code, close, trade_date FROM daily_quotes"
                " ORDER BY code, trade_date DESC"
            ).fetchall()
        }
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for d in dirs:
        for ks in d["key_stocks"] or []:
            code = ks.get("code")
            if not code or code in seen:
                continue
            seen.add(code)
            q = quotes.get(code)
            entry = float(q["close"]) if q and q["close"] else None
            target = ks.get("target_price")
            stop = ks.get("exit_price")
            rr = None
            if entry and target and stop and entry > stop:
                rr = round((float(target) - entry) / (entry - float(stop)), 3)
            out.append(
                {
                    "code": code,
                    "name": ks.get("name"),
                    "sources": "mainline_key_stock",
                    "rr": rr,
                    "entry_ref": entry,
                    "target_ref": float(target) if target else None,
                    "direction_key": d["direction_key"],
                    "link_role": ks.get("link_role"),
                }
            )
    return out


def _mechanical_rows(as_of: date) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """三道闸。返回 (rows, 漏斗计数——无声截断禁令:每道闸淘汰数如实报)。"""
    # 2026-08-30:`gate2_by_leg` 是嵌套 dict(三条证据腿各自贡献)⇒ 值类型放宽
    funnel: dict[str, Any] = {}
    with db_session() as conn:
        # 闸①:十旗全无(当日 hard/advisory 无 flag,且 hard 无 no_data)
        clean = {
            r["code"]
            for r in conn.execute(
                """
                SELECT code FROM redflag_daily WHERE as_of = %s
                GROUP BY code
                HAVING count(*) FILTER (
                    WHERE state = 'flag' AND severity IN ('hard','advisory')
                ) = 0
                AND count(*) FILTER (
                    WHERE state = 'no_data' AND severity = 'hard'
                ) = 0
                """,
                (as_of,),
            ).fetchall()
        }
        funnel["gate1_clean_flags"] = len(clean)
        # 闸②:当日席位证据(**DEC-212 §1.1 起只剩这一条腿**)
        # 🔴 2026-11-23(台账 #1250 ①):「当日净买 > 0」只看算数的榜(`lhb_pg.counted_lhb_rows`)—— 原式任一行 > 0 即入,
        #    同日两榜同在时单日榜净卖、三日累计榜净买的票也被放进来
        from src.db.lhb_pg import counted_lhb_rows, load_counted_lhb

        lhb_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT code, trade_date, net_amount, reason FROM lhb_list WHERE trade_date = %s",
                (as_of,),
            ).fetchall()
        ]
        if lhb_rows:
            _keys, _days = load_counted_lhb(conn, {r["code"] for r in lhb_rows}, as_of, as_of)
            lhb_rows = counted_lhb_rows(lhb_rows, _days, as_of=as_of, keys=_keys)[0]
        _net: dict[str, float] = {}
        for r in lhb_rows:
            _net[str(r["code"])] = _net.get(str(r["code"]), 0.0) + float(r.get("net_amount") or 0)
        lhb = {c for c, v in _net.items() if v > 0}
        # 🔴 **DEC-212 §1.1 / DEC-210 E-1(2026-09-02 用户拍板)· 闸② 的资金 z 腿已整条删除**
        #    (删除疫苗 · DEC-183 式 —— 写清删了什么、为什么,别当成漏了再接回来)
        #
        # 删的是:`swing_fund_leg_mkt` 的 z ≥ 0.95 当**入围证据**这一支
        # (`fund_z_mkt` 取数 + `fund_mkt_hit` + 并集 + `gate2_by_leg.fund_tushare_market` 计数),
        # 以及模块常量 `F0_MECH_FUND_Z_MIN`。
        #
        # 为什么(L11 F-03 · F-L11-07):资金 z 在 117k 标的日 1/5/10/20 日窗**零增量**,
        # 机制是 EOD 主力净流入与**当日**涨跌 ρ=0.354、与**次日** ρ=0.0085 —— 同期镜像。
        # 系统过去两个月**四次**撞同一堵墙,每次只换载体(席位跟随退役 ⇒「资金z证据」入围券
        # ⇒「主20」兑现线索 ⇒ 闸② 这条腿),从没问过「这个量到底有没有前瞻性」。
        # ⇒ E-1 的出口是**把「入围/方向依据」这个角色整个撤掉**,不是再换一次口径。
        #
        # ⚠️ **本模块的机械发现面 2026-08-30 已整体退役**(`run_f0_nomination` 不再写
        #    `shortlist_daily`,只返漏斗读数)⇒ 删这条腿在生产上不改变任何提名结果,
        #    改变的只是漏斗计数与**留在代码里的判据蓝图**。后者正是要删的东西:
        #    留着它,下一次「资金证据入围」就会从这里被复活。
        # ⚠️ 数据供应不变:`redflag_daily.swing_fund_leg_mkt` 照产,证据包按事实印
        #    (`evidence_pack_render` 的 `fund_z` 事实格)。
        # ⚠️ 席位腿保留:它不在 E-1 的裁定范围内(E-1 只裁资金流);
        #    席位当**入场依据**的问题另有出口(DEC-163 批 4 / DEC-200 G-2 已判「跟随入场维持否决」)。
        # rule:hot_money.seat_buy_intent_only
        evidenced = lhb & clean
        funnel["gate2_capital_evidence"] = len(evidenced)
        # 各腿贡献分开记 —— 合成一个数就看不出「哪条腿在供血、哪条腿死了」。
        # 🔴 资金腿那一格随腿删除,**不留恒 0 的桶**(留恒 0 = 让人以为腿还在只是没命中,
        #    与 em 腿退役时的处置同一条:「留一个恒 0 的桶比没有更坏」)。
        funnel["gate2_by_leg"] = {"lhb_seat": len(lhb & clean)}
        # 护栏:剔主线票与当日已在 F0 的票(不挤占)
        mainline = set()
        for d in conn.execute(
            "SELECT key_stocks FROM active_directions WHERE status='active' AND retired_at IS NULL"
        ).fetchall():
            mainline |= {ks.get("code") for ks in (d["key_stocks"] or []) if ks.get("code")}
        existing = {
            r["code"]
            for r in conn.execute(
                "SELECT DISTINCT code FROM shortlist_daily WHERE trade_date = %s", (as_of,)
            ).fetchall()
        }
        pool = evidenced - mainline - existing
        funnel["gate2b_after_dedup"] = len(pool)
        if not pool:
            return [], funnel
        # 闸③:机械锚 RR 排序 top N(主持锚口径:行业共识 forward PE 中位 × eps_2027)
        candidates = conn.execute(
            """
            WITH latest_q AS (
                SELECT DISTINCT ON (code) code, close, high, low, trade_date
                FROM daily_quotes WHERE code = ANY(%s) ORDER BY code, trade_date DESC
            ), atr AS (
                SELECT code, avg(high - low) / NULLIF(avg(close), 0) * 100 atr20_pct
                FROM (
                    SELECT code, high, low, close,
                           row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
                    FROM daily_quotes WHERE code = ANY(%s)
                ) t WHERE rn <= 20 GROUP BY code
            )
            SELECT q.code, s.name, s.industry, q.close, a.atr20_pct,
                   s.consensus_eps_fy2
            FROM latest_q q
            JOIN stocks s ON s.code = q.code
            LEFT JOIN atr a ON a.code = q.code
            """,
            (list(pool), list(pool)),
        ).fetchall()
        # 行业 forward PE 中位(全市场共识覆盖票 price/eps_2027)
        ind_pe = {
            r["industry"]: (float(r["med"]), int(r["n"]))
            for r in conn.execute(
                """
                SELECT s.industry,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY q.close / s.consensus_eps_fy2) med,
                       count(*) n
                FROM stocks s
                JOIN (SELECT DISTINCT ON (code) code, close FROM daily_quotes
                      ORDER BY code, trade_date DESC) q ON q.code = s.code
                WHERE s.consensus_eps_fy2 > 0 AND s.industry IS NOT NULL
                  AND s.delist_date IS NULL AND q.close > 0
                GROUP BY s.industry
                """
            ).fetchall()
        }
    scored: list[dict[str, Any]] = []
    n_no_anchor = 0
    # 🔴 `pending_work#289` 治本(2026-08-30)· **一个计数把六件不同的事混在一起**
    #
    # 原来 `n_no_anchor` 同时装着:缺现价 / 缺 ATR / 无共识 / 亏损 / 无行业锚 / 行业样本<3
    # / **锚在现价下方**。而 `#289` 问的正是「那 912 只按弃权原因怎么分布 ——
    # 三种原因的处置完全不同」,拿现在这个数**根本答不出来**。
    # ⚠️ 最后那一档尤其不该混进来:`target <= entry` 是**锚算出来了但没有上行空间**,
    #    与「拿不到锚」是两回事,处置也完全不同(前者是估值判断,后者是数据缺口)。
    #
    # 现查全市场(5,570 只 · 2026-08-30)已经把答案指出来了:
    #   **无共识 `consensus_eps_2027` = 5,206 只(93.5%)** ← 压倒性大头
    #   亏损(eps<=0)**4 只** · 无行业 370 只(与无共识高度重叠)
    #   行业样本 <3:49 个行业里 29 个 —— 但那个分母**本身已被无共识先筛过一遍**,
    #   所以它是无共识的下游后果,不是独立原因。
    # ⇒ **决定机械发现面宽度的是共识 EPS 覆盖率(6.5%)**,不是资金、不是亏损、不是行业分类。
    #   `#289` 列的三选一里有两个不成立。逐桶计数落进 funnel,让下一轮不用再重查一遍。
    drop: dict[str, int] = {
        "no_price": 0,
        "no_atr": 0,
        "no_consensus_eps": 0,
        "loss_making": 0,
        "no_industry_anchor": 0,
        "thin_industry": 0,
        "anchor_below_price": 0,
    }
    for r in candidates:
        entry = float(r["close"]) if r["close"] else None
        atr = float(r["atr20_pct"]) if r["atr20_pct"] else None
        # 次年一致预期 EPS(W1a · 2026-11-23 起读相对年列 consensus_eps_fy2 · 原列 consensus_eps_2027 年份写死)
        eps27 = float(r["consensus_eps_fy2"]) if r["consensus_eps_fy2"] else None
        ind = ind_pe.get(r["industry"]) if r["industry"] else None
        # 三弃权(主持锚口径):亏损(eps<=0)/无共识/行业样本不足 · **逐桶计数**
        reason: str | None = None
        if not entry:
            reason = "no_price"
        elif not atr:
            reason = "no_atr"
        elif eps27 is None:
            reason = "no_consensus_eps"
        elif eps27 <= 0:
            reason = "loss_making"  # ⚠️ 与「无共识」分开:亏损是判断,缺数是数据缺口
        elif not ind:
            reason = "no_industry_anchor"
        elif ind[1] < F0_ANCHOR_MIN_INDUSTRY_N:
            reason = "thin_industry"
        if reason:
            drop[reason] += 1
            n_no_anchor += 1
            continue
        assert entry is not None and atr is not None and eps27 is not None and ind is not None
        target = round(ind[0] * eps27, 2)
        stop_pct = atr  # 1×ATR20 地板
        if target <= entry:
            # 锚算出来了、只是没有上行几何 —— **不是「拿不到锚」**,处置完全不同
            drop["anchor_below_price"] += 1
            n_no_anchor += 1
            continue
        rr = round((target - entry) / (entry * stop_pct / 100.0), 3)
        scored.append(
            {
                "code": r["code"],
                "name": r["name"],
                "sources": "mechanical",
                "rr": rr,
                "entry_ref": entry,
                "target_ref": target,
                "stop_distance_pct": round(stop_pct, 3),
                "atr20_pct": round(atr, 3),
                "anchor_basis": f"industry_fwd_pe_median({r['industry']},n={ind[1]})*eps2027",
            }
        )
    funnel["gate3_no_anchor_dropped"] = n_no_anchor
    # `#289` · 逐桶明细随行 —— 总数答不出「该怎么处置」,分桶才能
    funnel["gate3_drop_by_reason"] = dict(drop)
    scored.sort(key=lambda x: x["rr"], reverse=True)
    funnel["gate3_final"] = min(len(scored), F0_MECH_TOP_N)
    return scored[:F0_MECH_TOP_N], funnel


def run_f0_nomination(as_of: date) -> dict[str, Any]:
    """🔴 **2026-08-30 起不再写 `shortlist_daily`** —— 只返回机械面漏斗读数(数据供应)。

    退役理由与功能迁移清单见模块 docstring。写库那一段被删除,不是被注释掉:
    注释掉的代码会在下一轮被人「顺手恢复」,而这是一条用户反复拍过板的设计。
    """
    mech, funnel = _mechanical_rows(as_of)
    written = 0  # 恒 0 · 保留字段是为了让历史 job 结果的形状不变(读方不必改)
    stats = {
        "mechanical": len(mech),
        "written": written,
        "funnel": funnel,
    }
    logger.info(f"f0_nomination: {stats}")
    return stats
