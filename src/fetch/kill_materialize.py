"""论点 kill 条件 → advisory 机械腿(DEC-173 收尾批 ·用户2026-08-08 拍板方案 A · 0 LLM)

⚠️ 重大变更需用户当场拍板 · 不允许凭感觉删除

## 为什么(拍板经过)

用户问:(略)
四个方案里选了 A:**把论点自己的证伪条件物化成 advisory 腿**。

关键在于这不破 core 的退出铁律:挂上去的**不是外加的价格线**,是这只票
`holding_thesis.kill_conditions` 里写好的证伪条件。而且一律 **advisory(信息卡)**,
永不 executable(照做卡)—— 决策仍在人手上(哲学1)。

## 病灶(2026-08-08 真核 · 3 只持仓 15 条 kill)

**一条都没有物化成机械腿。** 每晚持仓法庭(当时 20:30 · 现夜链庭段 A)靠 LLM 逐条人工核 ——
任务哪天断了、或者盘中崩了,这 15 条就整天没人看。真实代价见 XXXXXX:
论点 kill② 写「跌破 443.52」,而 position_guard 现值 **416.74** ——
两把尺子差 6%,没有任何机器在对照这个分歧。

## 边界(不许越)

- **只产 advisory**:`tier='advisory'` 硬编码,不接受入参
- **不产新判断**:阈值/方向全部来自 thesis 原文,机器不改一个数(红线8)
- **不可机械化的如实点名**:公告类/事件类 kill 物化不了就登记在回执里,
  **不静默**(红线9)· 它们由 event_sentinel 关键词面兜(见 `announcement_keywords`)
- **比值条款(`metric_ref` · ISSUE-0823C2 · 2026-09-18)不物化价格腿**:分母(筹码成本 / WAC / 均线)
  逐日重取,腿没有固定价位;它由 20:14 `kill_precheck` 按当日分母求值上桌(`kill_ratio` 行)。
  这里同样登记在 `unmaterialized`(带 `metric_ref`),不是静默跳过
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.core.veto_class import REGULATORY_LETTER_TERMS, hard_fact_title_terms
from src.db import trigger_ledger as tl_db
from src.db.pool import transactional
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ARMED_BY = "kill_materialize"

# 方向词 → trigger_type(取自 thesis 原文 · 机器不猜:一个都不命中就不武装)
# ⚠️ 顺序有意义:先扫「跌破」类再扫「站上」类,因为「跌破 X 后站上 Y」这种复合句
#   前半句才是 kill 语义。复合句本身会被 `_infer_direction` 的多命中检查挡掉。
_BELOW_WORDS = ("跌破", "失守", "下破", "低于", "跌至", "降至", "降到", "回落至", "<", "≤")
_ABOVE_WORDS = ("站上", "突破", "升破", "高于", "超过", "涨至", "以上", ">", "≥")

# 价格型 metric(trigger_scan 原生比价 · 别名归一)
_PRICE_METRICS = {"price", "close_price", "closing_price", "last_price", "current_price"}

# 公告/事件型 kill 的盯词**词表**(不是分词器)
#
# ⚠️ 首版拿正则 `[一-龥]{2,6}` 从 kill 原文里切词,切出来的是「或显著低于收」「购对赌口径」
# 「务收入连续两」这种**半个词** —— 拿去匹配新闻标题要么永不命中、要么随机命中,
# 比没有更坏。不自造分词器:改成拿一份**真词表**去 kill 原文里认词,
# 认不出来就如实说「该条无可用盯词」,不编。
#: 🔴 W1a 回修 2(2026-11-23):盯词表里与硬事实唯一词表(`veto_class.hard_fact_title_terms`)重合的词一律经 `_vc` 取 ——
#: 词不在 veto_class 那张表里 ⇒ import 当场失败,本表不许自己另长一份;集合与顺序与改前逐个相同(测试钉)。
_VC_TERMS = frozenset(hard_fact_title_terms())


def _vc(*words: str) -> tuple[str, ...]:
    missing = [w for w in words if w not in _VC_TERMS]
    if missing:
        raise ImportError(
            f"kill 盯词 {missing} 不在 veto_class 硬事实唯一词表里(先加进 veto_class 再用)"
        )
    return words


_WATCH_VOCAB = (
    # 融资/项目类
    *_vc("定增"),
    "非公开发行",
    "可转债",
    "终止",
    "撤回",
    "中止",
    "延期",
    "缩减",
    "转让",
    "剥离",
    "募投项目",
    "变更用途",
    "对赌",
    "业绩承诺",
    # 监管/审计类 · 监管函族从 `veto_class.REGULATORY_LETTER_TERMS` import(W1a · 2026-11-23 · 词表只留一份 · 原四词 + 工作函)
    *REGULATORY_LETTER_TERMS,
    *_vc("立案"),
    "调查",
    *_vc("处罚"),
    *_vc("审计意见"),
    *_vc("保留意见"),
    *_vc("无法表示意见"),
    *_vc("非标"),
    # 治理/股东类
    *_vc("减持"),
    "增持",
    *_vc("质押"),
    "平仓",
    *_vc("控制权变更"),
    *_vc("实际控制人变更"),
    "一致行动",
    *_vc("股权转让"),
    *_vc("要约收购"),
    *_vc("破产"),
    *_vc("重整"),
    # 解禁族(G-1 · AUDIT-2026-08-21 §2:40,955 行未来解禁在库而 kill 盯词零命中)
    # ⚠️ 语义层自查(「涨停」教训 #239 的对偶):这里是**风险侧事实播报**词表,
    #   「解禁」公告 = 客观抛压事实 ⇒ 语义吻合;与 catalyst high-tier(前瞻催化)
    #   词表里混入「涨停」(事实播报借新闻管道)是相反方向,不会复发同型错。
    *_vc("解禁"),
    "限售",
    # 经营/业绩类
    "业绩预亏",
    "业绩预减",
    "业绩预告修正",
    "商誉减值",
    "计提减值",
    *_vc("退市风险"),
    *_vc("停牌"),
    "复牌",
    "重大诉讼",
    *_vc("重大合同"),
    *_vc("中标"),
    *_vc("订单"),
)


def _num(v: Any) -> float | None:
    try:
        return float(str(v).strip().replace("%", ""))
    except (TypeError, ValueError):
        return None


def _unique_direction(text: str) -> str | None:
    below = any(w in text for w in _BELOW_WORDS)
    above = any(w in text for w in _ABOVE_WORDS)
    if below == above:  # 都有(复合句)或都没有(无方向词)
        return None
    return "below" if below else "above"


def _infer_direction(condition_text: str, threshold_raw: str) -> str | None:
    """从 thesis 原文推方向 · 先看阈值**近旁**,再看全句;仍不唯一 → None(不武装).

    机器不替人判方向。宁可少挂一条并在回执里点名,也不挂一条方向可能反的腿 ——
    方向反的腿 = 必 fired + 必不通过的空转(DEC-173 批3 A2 治过的那一类)。

    先看近旁的理由(实测):「反弹纪律位:站上 195(…)…向 swing 信封(**≤**20%)收敛」——
    全句里 `站上` 与 `≤` 各一次 ⇒ 全句法判「不唯一」而漏掉;而 195 近旁只有 `站上`,
    方向其实毫不含糊。反过来「放量(量比 **≥**1.2)收盘**跌破** …443.52」近旁无方向词,
    退回全句仍不唯一 ⇒ 照样不武装(它本来就是复合条件,单腿表达不了)—— 保守侧不变。
    """
    text = condition_text or ""
    pos = text.find(str(threshold_raw).strip())
    if pos >= 0:
        window = text[max(0, pos - 15) : pos + 15]
        if (near := _unique_direction(window)) is not None:
            return near
    return _unique_direction(text)


def extract_watch_keywords(kill: dict[str, Any]) -> list[str]:
    """公告/事件型 kill 的盯词(交 event_sentinel 逐码盯 · 物化不了价格腿的那一半)

    **认词不切词**:拿 `_WATCH_VOCAB` 去 kill 原文里认,认不到就返空(如实说没有)。
    """
    text = f"{kill.get('metric') or ''} {kill.get('threshold') or ''} {kill.get('condition') or ''}"
    return [w for w in _WATCH_VOCAB if w in text][:10]


def _covering_court_leg(
    direction: str, threshold: float, court_legs: list[dict[str, Any]] | None
) -> dict[str, Any] | None:
    """同向同价 ±2% 的庭 executable 活腿(有就返它 · PLAN 1.8 / DEC-210).

    判据与 16:20 合并提醒 `trigger_ledger._is_price_clustered` **同一个常量、同一个公式**
    (`(大−小)/小 × 100 < 2.0`)—— 两处各写一个数,写入侧就会漏掉提醒侧正在报的那些组
    (而这一步的关账判据恰恰是「提醒侧不再报」)。
    """
    from src.db.trigger_ledger import _MERGE_MIN_GAP_PCT

    for leg in court_legs or []:
        if str(leg.get("trigger_type")) != direction:
            continue
        cv = _num(leg.get("value"))
        if cv is None or cv <= 0 or threshold <= 0:
            continue
        lo, hi = sorted((float(cv), float(threshold)))
        if (hi - lo) / lo * 100.0 < _MERGE_MIN_GAP_PCT:
            return leg
    return None


#: 🔴 DEC-213 §1.1 / PLAN 4.6 · 「同一个锚」的判据容差(相对)· 阈值在这个范围内算没改锚
_REACHED_MATCH_TOL = 0.001


def reached_realize_anchors(conn: psycopg.Connection[Any], code: str) -> dict[float, str]:
    """本 armer 已经**响过**的兑现锚 → `reached_at`(DEC-213 §1.1 / PLAN 4.6 · 2026-09-03).

    ## 治什么(lane-L2 F-05「兑现 advisory 腿生命周期病」)

    persistent 的**兑现条款**(「站上 X」= 兑现议案)一旦到价:
    `fired` → 15:25 `eod_sweep:not_executed` → 次日本 job 原样重挂 → 再 fire。
    于是同一件事(「它到过 X 了」)每天被当成新事件报一次,而**第一次报的时候就该有终态**。
    反事实台账还会给这条信息腿记一笔「卖出滑点」—— 它根本不是执行腿。

    ## 判据

    「响过」= 本 armer 名下、`trigger_type='above'`、`fired_at` 非空的腿
    (**不限 status**:fired / disposed / replaced 都算响过 —— 响过就是响过,
    被 15:25 扫成 disposed 不代表这件事没发生)。返 `{阈值: fired_at ISO}`。

    ## 「直到庭改锚」怎么表达

    key 是**阈值本身**。庭把兑现锚从 135 改成 150 ⇒ 新阈值不在这张表里 ⇒ 照常物化。
    锚没改 ⇒ 命中 ⇒ 不重挂(`plan_kill_legs` 把它登记进未物化清单并带上 `reached_at`,
    红线 9:不静默)。⚠️ 只管 `above`:**止损条款(跌破)响过之后仍必须重挂** ——
    风险还在账上,不挂等于把保护撤了,方向正好反了。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT value, max(fired_at) AS fired_at FROM trigger_ledger "
            "WHERE code = %s AND armed_by = %s AND trigger_type = 'above' "
            "  AND fired_at IS NOT NULL AND value IS NOT NULL "
            "GROUP BY value",
            (code, _ARMED_BY),
        )
        rows = [dict(r) for r in cur.fetchall()]
    out: dict[float, str] = {}
    for r in rows:
        v = _num(r.get("value"))
        if v is None:
            continue
        at: Any = r.get("fired_at")
        if at is None:
            continue  # SQL 已过滤 NULL,这里只是不让类型面靠 SQL 保证(读方换了也不炸)
        out[float(v)] = at.isoformat(timespec="seconds") if hasattr(at, "isoformat") else str(at)
    return out


def _reached_at_for(threshold: float, reached: dict[float, str] | None) -> str | None:
    """该阈值是否已响过(±0.1% 容差 —— 浮点回写不算改锚)· 返 `reached_at` 或 None."""
    for v, at in (reached or {}).items():
        if v <= 0:
            continue
        if abs(threshold / v - 1.0) <= _REACHED_MATCH_TOL:
            return at
    return None


def plan_kill_legs(
    code: str,
    kills: list[dict[str, Any]],
    *,
    court_legs: list[dict[str, Any]] | None = None,
    reached: dict[float, str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """纯函数:kill 清单 → (可物化的价格腿, 未物化的如实登记)· 单测覆盖.

    `court_legs` = 该 code 已有的**庭 executable 卖出活腿**(`{trigger_id, trigger_type, value}`)。
    同向同价 ±2% 的条款**跳过物化**,并在未物化清单里写明「已由 #id 承接」(带 `covered_by`)——
    治 09-01 那组:XXXXXX `kill_materialize` advisory below N 与 `research_court`
    executable below 372.30 并存 ⇒ 到价那分钟两张卡同时到,而后者是照做卡、前者是信息卡。
    🔑 **写入侧消灭优于 16:20 提醒**:提醒只是告诉人「这里有两条」,人还得去合;
    不挂那一条,重复从一开始就不存在。16:20 提醒保留为兜底(advisory×advisory 等它管不到的组)。
    """
    from src.fetch.plan_triggers import METRIC_ALIASES

    legs: list[dict[str, Any]] = []
    unmaterialized: list[dict[str, Any]] = []
    #: 同 (code, trigger_type, arm_side) 已出过几条 —— kill 腿 arm_side 恒 sell,故只按方向数
    _dir_seen: dict[str, int] = {}
    for i, k in enumerate(kills or []):
        if str(k.get("status") or "pending") != "pending":
            continue
        # ISSUE-0823C2(2026-09-18)· 比值条款(`metric_ref`)**不物化价格腿**:分母是当日动态量,腿没有固定价位;
        #   它每晚由 20:14 `kill_precheck` 按当日分母求值上桌(`kill_ratio` 行)。这里如实登记,不静默跳过(红线 9)。
        #   ⚠️ 必须排在价格型判定**之前**:比值条款的 metric 多半也写着 close_price,不先拦会被当静态价挂在 1.0 元。
        _mr = str(k.get("metric_ref") or "").strip()
        if _mr:
            unmaterialized.append(
                {
                    "code": code,
                    "idx": i,
                    "metric": str(k.get("metric") or ""),
                    "metric_ref": _mr,
                    "reason": (
                        f"比值条款 `{_mr}` 不物化价格腿(分母逐日重取,无固定价位 · "
                        "由 kill_precheck 20:14 逐日求值上桌 · ISSUE-0823C2)"
                    ),
                    "watch_keywords": [],
                }
            )
            continue
        metric = str(k.get("metric") or "").strip()
        norm = METRIC_ALIASES.get(metric, metric)
        threshold = _num(k.get("threshold"))
        cond = str(k.get("condition") or "")
        if norm not in _PRICE_METRICS and metric not in _PRICE_METRICS:
            unmaterialized.append(
                {
                    "code": code,
                    "idx": i,
                    "metric": metric,
                    "reason": "非价格型(公告/事件/组合事实)",
                    "watch_keywords": extract_watch_keywords(k),
                }
            )
            continue
        if threshold is None:
            unmaterialized.append(
                {
                    "code": code,
                    "idx": i,
                    "metric": metric,
                    "reason": "threshold 非纯数值",
                    "watch_keywords": [],
                }
            )
            continue
        _explicit = k.get("direction")
        direction = (
            str(_explicit)
            if _explicit in ("above", "below")
            else _infer_direction(cond, str(k.get("threshold") or ""))
        )
        if direction is None:
            unmaterialized.append(
                {
                    "code": code,
                    "idx": i,
                    "metric": metric,
                    "reason": "原文无唯一方向词(机器不替人判方向)",
                    "watch_keywords": [],
                }
            )
            continue
        # 🔴 DEC-213 §1.1 / PLAN 4.6(2026-09-03)· **兑现条款响过一次就不再重挂**。
        #   `above` = 兑现议案(「站上 X」)· 它到过价这件事**第一次报的时候就该有终态**;
        #   原来每天重挂 ⇒ 同一件事天天当新事件报(lane-L2 F-05)。
        #   ⚠️ 只管 `above`:止损(`below`)响过之后仍必须重挂 —— 风险还在账上。
        #   ⚠️ 庭改锚(阈值变了)⇒ 新阈值不在 `reached` 里 ⇒ 照常物化(这就是「直到庭改锚」)。
        if direction == "above" and (_at := _reached_at_for(threshold, reached)) is not None:
            unmaterialized.append(
                {
                    "code": code,
                    "idx": i,
                    "metric": metric,
                    "reason": (
                        f"兑现条款已到价(reached_at={_at})⇒ 不重挂,直到裁决庭改锚"
                        f"(DEC-213 §1.1 · 同一件事不每天当新事件报)"
                    ),
                    "reached_at": _at,
                    "watch_keywords": [],
                }
            )
            continue
        # 🔴 PLAN 1.8 / DEC-210(L3 F-09)· 同向同价 ±2% 已有庭 executable 活腿 ⇒ 不重复挂
        if (covering := _covering_court_leg(direction, threshold, court_legs)) is not None:
            unmaterialized.append(
                {
                    "code": code,
                    "idx": i,
                    "metric": metric,
                    "reason": (
                        f"已由 #{covering.get('trigger_id')} 承接"
                        f"(庭 executable 活腿 {covering.get('trigger_type')} "
                        f"{covering.get('value')} · 同向同价 ±2%)"
                    ),
                    "covered_by": covering.get("trigger_id"),
                    "watch_keywords": [],
                }
            )
            continue
        # 🔴 pending_work #326 / migration 0210 · **幂等键第 5 维**:台账幂等键是
        #   `(code, armed_by, trigger_type, arm_side, COALESCE(leg,''))`,而 kill 腿此前
        #   `leg` 恒 NULL、`arm_side` 恒 sell ⇒ 同一只票**两条同向 kill 条款**(比如两条
        #   「跌破」)撞同一把钥匙,后写的原地覆写先写的:**台账只剩一条而 thesis 里有两条**。
        #   口径(0210 docstring 钦定):同 (type, side) 的**第一条留 NULL**——现役
        #   #1616/#1617/#1618 的幂等身份不变,PLAN 1.8 的关账判据「kill armed 腿 id
        #   连续 5 日不变」不被打破;第二条起按 thesis 条款顺序写 `kill_2` / `kill_3`。
        #   `kill_1` 刻意不用:它留给「将来若要统一编号」,现在用了就等于改现役腿的钥匙。
        _dir_seen[direction] = _dir_seen.get(direction, 0) + 1
        _leg = None if _dir_seen[direction] == 1 else f"kill_{_dir_seen[direction]}"
        # DEC-218 D0(2026-09-04 · 步 10)· 条款自带的离场证据类随腿走(命中时议案按它填 evidence_tag)
        _et = str(k.get("evidence_tag") or "")
        _et_txt = f" · evidence_tag={_et}" if _et else ""
        _et_hint = (
            "派发段离场议案(第五类离场证据 distribution · 减仓 / 兑现腿上移 · DEC-218 D0)"
            if _et == "distribution"
            else "跌破=止损议案 / 站上=兑现议案"
        )
        legs.append(
            {
                "type": direction,
                "value": threshold,
                # None 时**不写这个键**(下游 `trig.get("leg")` 取不到 = 老行为,零影响)
                **({"leg": _leg} if _leg else {}),
                "confirm": (
                    f"[thesis_kill#{i}{_et_txt}] {cond[:180]} · 阈值与方向**全部取自论点原文**,"
                    f"机器未改动(kill_materialize · {today_cn().isoformat()})"
                ),
                # ⚠️ 措辞不是修辞:`_dispatch_fired` / `_is_sell_action` 按 action_on_fire 里的
                # 「减仓/卖」等词判卖出侧。活跃持仓的论点 kill **全部是退出侧监控**
                # (跌破=止损议案 / 站上=兑现议案),所以这里必须带得出卖出侧语义,
                # 否则会被当成买入侧信号推错方向的卡。
                "action_on_fire": (
                    "论点证伪条件命中 → 推信息卡供复核(**advisory 信息卡 · 机器不代卖**)· "
                    f"属退出侧监控({_et_hint})· "
                    "盘中交作战台执行官按持仓剧本当场裁 · 盘后由次夜持仓法庭(段 A)补终态(哲学1 人在环中 · DEC-289 P8)"
                ),
                "armed_by": _ARMED_BY,
            }
        )
    return legs, unmaterialized


#: 兑现单键(`decisions.target_prices.realize_target` · DEC-213 §1.2)· 与 `pending_rulings`
#  `realize_target_split` 的 `key` CTE **同一份 SQL 语义**(那边是全表 DISTINCT ON,这边单 code)
_REALIZE_KEY_SQL = """
SELECT (d.target_prices->>'realize_target')::numeric AS tgt
  FROM decisions d
 WHERE d.stock_code = %s AND d.domain = 'stocks' AND d.voided_at IS NULL
   AND d.target_prices ? 'realize_target'
   AND (d.target_prices->>'realize_target') ~ '^[0-9.]+$'
 ORDER BY d.decision_date DESC, d.created_at DESC
 LIMIT 1
"""


def read_realize_key(conn: psycopg.Connection[Any], code: str) -> float | None:
    """该 code 的兑现单键 · 没有返 None(不猜)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_REALIZE_KEY_SQL, (code,))
        row = cur.fetchone()
    return _num(row.get("tgt")) if row else None


def apply_realize_key(
    legs: list[dict[str, Any]],
    key: float | None,
    *,
    reached: dict[float, str] | None = None,
    tol_pct: float = 0.1,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """兑现腿(above)按单键重挂 · 纯函数(AUDIT-2026-09-16 N4 · `pending_work #650`).

    🔴 它治的病:裁决庭 09-15 早按 `realize_target_split` 处置,`manage_trigger(update_price)`
    把 XXXXXX #1618 由论点原文的 N 改成单键 N(回执 armed);当晚 19:20 / 23:45 本模块
    按 `holding_thesis` 原文重新物化,`_arm_one` 的 ON CONFLICT `value = EXCLUDED.value`
    **把它写回 21.30**,`confirm` 也被模板覆盖(审计段消失)⇒ 次日体检照报、庭说已办库里没变。
    DEC-213 §1.2:单键是兑现价的唯一真源,兑现腿只读它 —— 所以物化器**先按单键校腿**,
    再交给幂等 upsert;论点原文里的那个数留在 `confirm` 里作可溯痕迹。

    只改**离单键最近的那一条 above 腿**(论点若列了三个锚位,另两个不是兑现价);
    单键已在 `reached`(该价位兑现腿已响过 · DEC-213 §1.1 不重挂)⇒ 不改并如实登记。
    """
    if key is None or key <= 0:
        return legs, None
    aboves = [(i, leg) for i, leg in enumerate(legs) if str(leg.get("type")) == "above"]
    if not aboves:
        return legs, None
    i, leg = min(aboves, key=lambda t: abs(float(_num(t[1].get("value")) or 0.0) - key))
    old = _num(leg.get("value"))
    if old is not None and abs(old - key) <= key * tol_pct / 100.0:
        return legs, None
    note: dict[str, Any] = {"leg_index": i, "old": old, "key": key}
    if reached and any(abs(float(k) - key) <= key * tol_pct / 100.0 for k in reached):
        note["skipped"] = "单键价位兑现腿已响过(DEC-213 §1.1 不重挂)"
        return legs, note
    new_leg = dict(leg)
    new_leg["value"] = key
    new_leg["confirm"] = (
        f"{leg.get('confirm') or ''} · [realize_target 单键 {key:g} 覆盖论点原文 {old:g} · "
        f"DEC-213 §1.2 · AUDIT-2026-09-16 N4]"
        if old is not None
        else f"{leg.get('confirm') or ''} · [realize_target 单键 {key:g} · DEC-213 §1.2]"
    )[:2000]
    out = list(legs)
    out[i] = new_leg
    return out, note


@transactional(operation="kill_materialize_run")
def run_kill_materialize(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """活跃持仓的论点 kill → advisory 腿(幂等 · 每交易日重扫)· 返如实清单."""
    # 2026-10-14 `#929`:先把「持仓已平而论点仍 active」收成 closed(eod_log 退役后丢掉的那一步 · 见函数头)
    from src.db.holding_thesis import close_theses_of_closed_holdings

    theses_closed = close_theses_of_closed_holdings(conn)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT t.code, t.kill_conditions FROM holding_thesis t "
            "JOIN holdings h ON h.code = t.code AND h.closed_at IS NULL "
            "WHERE t.status = 'active'"
        )
        rows = [dict(r) for r in cur.fetchall()]

    armed: list[str] = []
    unmaterialized: list[dict[str, Any]] = []
    covered: list[dict[str, Any]] = []
    #: DEC-213 §1.1 / PLAN 4.6 · 已到价的兑现条款(不重挂 · 红线 9:登记不静默)
    already_reached: list[dict[str, Any]] = []
    collided: list[dict[str, Any]] = []
    #: N4(`#650`)· 兑现腿按单键校过的记录(周会 / 日报可读:哪只票的论点原文与单键不一致)
    realize_key_overrides: list[dict[str, Any]] = []
    retired_numbered = 0
    for r in rows:
        code = str(r["code"])
        # DEC-213 §1.1 / PLAN 4.6 · 已响过的兑现锚(fire 一次即置,不再重挂直到庭改锚)
        reached = reached_realize_anchors(conn, code)
        legs, un = plan_kill_legs(
            code,
            r.get("kill_conditions") or [],
            court_legs=_court_executable_legs(conn, code),
            reached=reached,
        )
        # 🔴 AUDIT-2026-09-16 N4:兑现腿先按单键校,再交幂等 upsert(否则每晚把庭改的价写回论点原文)
        legs, _rk = apply_realize_key(legs, read_realize_key(conn, code), reached=reached)
        if _rk:
            realize_key_overrides.append({"code": code, **_rk})
        for u in un:
            if u.get("reached_at"):
                already_reached.append(u)
            elif u.get("covered_by"):
                covered.append(u)
            else:
                unmaterialized.append(u)
        collided.extend(_detect_key_collisions(code, legs))
        tl_db.replace_for_armer(conn, code=code, armed_by=_ARMED_BY, triggers=legs)
        # 🔴 #326 下半身:`replace_for_armer` 的退役判据**不看 leg**(只按 type|side),
        #   撤掉第二条同向条款时 `kill_2` 那行会活着 ⇒ 这里补一道 armer 自扫。
        retired_numbered += _retire_stale_kill_legs(conn, code, legs)
        # ⚠️ 硬编码 advisory:core 轨绝不出照做卡(拍板 A 的边界 · 不接受入参覆盖)。
        # `leg` 刻意**留 NULL**:该列的枚举描述的是执行窗口(竞价/回调/尾盘/隔夜/盘中止损/
        # 条件退出),而论点 kill 是**监控**不属于任何执行窗 —— 为它硬加一个枚举值等于
        # 为了填格子改生产 schema(铁律35 要走非交易日窗)。识别面走 armed_by 足够且更准。
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE trigger_ledger SET tier = 'advisory' "
                "WHERE code = %s AND armed_by = %s AND status = 'armed'",
                (code, _ARMED_BY),
            )
        if legs:
            armed.append(f"{code}×{len(legs)}")
    logger.info(
        f"kill_materialize · 物化 {armed or '0'} · 不可机械化 {len(unmaterialized)} 条"
        f"(公告/事件类交 event_sentinel 关键词面 · 如实登记不静默)"
        f" · 已由庭腿承接 {len(covered)} 条(不重复挂)"
        f" · 兑现条款已到价 {len(already_reached)} 条(DEC-213 §1.1:不重挂,直到庭改锚)"
    )
    return {
        "date": today_cn().isoformat(),
        "armed": armed,
        "unmaterialized": unmaterialized,
        "covered_by_court": covered,
        # DEC-213 §1.1 / PLAN 4.6 · 每条带 `reached_at`(周会 KPI 与体检都读得到)
        "already_reached": already_reached,
        "key_collisions": collided,
        "retired_numbered_legs": retired_numbered,
        "realize_key_overrides": realize_key_overrides,
        "theses_scanned": len(rows),
        "theses_closed": theses_closed,
    }


def _court_executable_legs(conn: psycopg.Connection[Any], code: str) -> list[dict[str, Any]]:
    """该 code 已有的 executable 卖出活腿(本 armer 自己的不算)· PLAN 1.8 承接判据的输入."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trigger_id, trigger_type, value FROM trigger_ledger "
            f"WHERE code = %s AND {tl_db.LIVE_OR_PENDING_SQL} AND tier = 'executable' "
            "  AND arm_side = 'sell' AND value IS NOT NULL AND armed_by <> %s "
            "ORDER BY trigger_id",
            (code, _ARMED_BY),
        )
        return [dict(r) for r in cur.fetchall()]


def _detect_key_collisions(code: str, legs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """**编号之后仍撞**的条款如实点名(红线 9:不静默 · pending_work #326 修后口径).

    🔴 台账幂等键是 `(code, armed_by, trigger_type, arm_side, COALESCE(leg,''))`,而 kill 腿
    此前 `leg` 恒 NULL、方向恒 sell ⇒ **同一只票的两条同向 kill(比如两条「跌破」)撞同一把
    钥匙**,后写的原地覆写先写的 —— 台账上只剩一条,而论点里明明有两条。
    **migration 0210 已放行 `^kill_[1-9][0-9]*$`**,`plan_kill_legs` 从第二条起写
    `kill_2`/`kill_3` ⇒ 键自然分开。本函数因此从「同向就报」收成「**编号后仍撞才报**」——
    正常的两条同向条款不再每轮假红(一个每天报同一件已修好的事的告警 = 没人看的常态红)。
    ⚠️ 判据仍留着而不是删掉:它现在守的是「编号逻辑本身漏了一条」(比如将来有人给
    kill 腿引入 buy 侧、或 `_dir_seen` 的分组维度写漏),那时它会重新响。
    """
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for leg in legs:
        key = (str(leg.get("type")), str(leg.get("leg") or ""))
        if key in seen:
            out.append(
                {
                    "code": code,
                    "trigger_type": key[0],
                    "leg": key[1] or None,
                    "kept": seen[key].get("value"),
                    "dropped": leg.get("value"),
                    "reason": (
                        "同 code 同向**同 leg 编号**多条 kill ⇒ 仍会撞台账幂等键"
                        "(0210 编号后本项应恒 0 · 命中 = 编号逻辑漏了一维)"
                    ),
                }
            )
        else:
            seen[key] = leg
    return out


def _retire_stale_kill_legs(
    conn: psycopg.Connection[Any], code: str, legs: list[dict[str, Any]]
) -> int:
    """退役本 armer 自己 armed 行中 **leg 编号不在本轮腿集**的那些(#326 的下半身).

    🔴 **为什么 `replace_for_armer` 管不到这一半**:它的退役 SQL 按
    `trigger_type || '|' || arm_side` 判「新组里有没有这个方向」——**不看 leg**。
    于是 thesis 后来撤掉第二条同向条款时,`kill_2` 那行的 type|side 仍在新组里
    ⇒ 它不会被退役,留下一条**没有论点依据的幽灵腿**(正是 `replace_for_armer` docstring
    自己说要避免的形态,只是它的判据维度不够)。
    ⚠️ 只动**自己**(`armed_by=kill_materialize`)且**只动 leg 非 NULL** 的行:
    leg 为 NULL 的第一条腿归 `replace_for_armer` 按方向管,两边不重叠。
    """
    keep = [str(leg["leg"]) for leg in legs if leg.get("leg")]
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE trigger_ledger SET status='replaced' "
            "WHERE code=%s AND armed_by=%s AND status='armed' "
            "  AND leg IS NOT NULL AND leg LIKE 'kill\\_%%' "
            "  AND NOT (leg = ANY(%s)) RETURNING trigger_id",
            (code, _ARMED_BY, keep or [""]),
        )
        n = len(cur.fetchall())
    if n:
        logger.warning(
            f"kill_materialize · {code} 退役 {n} 条编号 kill 腿(论点里已无对应条款 · #326 下半身)"
        )
    return n


# ════════════════ 解禁日历腿(G-1 · AUDIT-2026-08-21 §2 · 2026-08-21)════════════════
#
# 病:40,955 行未来解禁在库(share_float_unlock),而 kill 侧零腿 —— 大比例解禁只以
# 证据包日历段两字符出现,持仓法庭(夜链庭段 A)的 S2 kill 核对面(list_trigger_ledger)看不见它。
#
# 形态:**event 型 advisory 腿**(trigger_scan 对 event 型跳过比价、永不 fire)——
# 它不是行动信号,是把「T-14 内有大解禁」物化进法庭每晚必读的台账面。
# 哨兵白名单「kill 命中」判 fired 腿 ⇒ event 腿永不 fire ⇒ 不会误触哨兵否决。
#
# 🔴 只挂**持仓票**,候选票走证据包旗标不挂腿(铁律 36.2:候选票的 armed 腿零消费方 ——
#   段1 持仓法庭只读持仓票的 ledger;候选票的上桌面在 F0/证据包,旗标已覆盖)。
#
# 🔴 口径(MAP-DATA 陷阱类):`share_float_unlock.float_ratio` 是**占总股本 %**(0060 真测),
#   而判据是「>15% **流通**」⇒ 流通占比现算 = float_share × close / (circ_mv_yi × 1e8)。
#   circ 数据缺时 fallback 总股本口径 float_ratio > 15 —— 方向保守安全:流通 ≤ 总股本
#   ⇒ 占总股本 15% 的解禁在流通口径必然 ≥15%,fallback 只会少报不会错报。

_UNLOCK_ARMED_BY = "unlock_materialize"
#: 占流通 % 阈值(AUDIT-2026-08-21 G-1 判据 · 实现层可调)
_UNLOCK_CIRC_PCT_MIN = 15.0
#: 前瞻窗(自然日 · ≈10 个交易日,审计「T-10 内」的日历近似;SQL 层算交易日不值得)
_UNLOCK_AHEAD_DAYS = 14

# 持仓票未来解禁聚合(同 code 同解禁日多股东行 SUM)+ 流通占比现算
# ⚠️ 分母走 daily_basic_daily 最新行(EOD 底座 · DEC-117 双口径),close 走 daily_quotes
_UNLOCK_SQL = """
WITH u AS (
    SELECT s.code, s.float_date,
           SUM(NULLIF(s.float_share, 'NaN'))  AS float_share,
           SUM(NULLIF(s.float_ratio, 'NaN'))  AS total_ratio,  -- 2026-10-31 NaN 当 NULL(存量 NaN 会把整组 SUM 变 NaN)
           COUNT(DISTINCT s.holder_name) AS holder_n,
           ARRAY_AGG(DISTINCT s.share_type) FILTER (WHERE s.share_type IS NOT NULL) AS share_types
    FROM share_float_unlock s
    JOIN holdings h ON h.code = s.code AND h.closed_at IS NULL AND h.quantity_shares > 0
    WHERE s.float_date >= %(today)s AND s.float_date <= %(end)s
    GROUP BY s.code, s.float_date
)
SELECT u.code, u.float_date, u.float_share, u.total_ratio, u.holder_n, u.share_types,
       q.close, db.circ_mv_yi,
       CASE WHEN db.circ_mv_yi IS NOT NULL AND db.circ_mv_yi > 0 AND q.close IS NOT NULL
            THEN u.float_share * q.close / (db.circ_mv_yi * 1e8) * 100.0 END AS circ_pct
FROM u
LEFT JOIN LATERAL (
    SELECT close FROM daily_quotes q WHERE q.code = u.code ORDER BY trade_date DESC LIMIT 1
) q ON TRUE
LEFT JOIN LATERAL (
    SELECT circ_mv_yi FROM daily_basic_daily b WHERE b.code = u.code
    ORDER BY trade_date DESC LIMIT 1
) db ON TRUE
ORDER BY u.code, u.float_date
"""


def unlock_hits(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """纯函数:解禁聚合行 → 逐码达标场次(circ_pct>阈 或 fallback 总股本口径)· 单测覆盖."""
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        circ = _num(r.get("circ_pct"))
        total = _num(r.get("total_ratio"))
        if circ is not None:
            hit, basis, pct = circ > _UNLOCK_CIRC_PCT_MIN, "circ", circ
        elif total is not None:
            # fallback 总股本口径(保守:达标者流通口径必然更高)
            hit, basis, pct = total > _UNLOCK_CIRC_PCT_MIN, "total_fallback", total
        else:
            continue
        if hit:
            out.setdefault(str(r["code"]), []).append(
                {
                    "float_date": r.get("float_date"),
                    "pct": round(pct, 1),
                    "basis": basis,
                    "holder_n": r.get("holder_n"),
                    "share_types": list(r.get("share_types") or []),
                }
            )
    return out


@transactional(operation="unlock_materialize_run")
def run_unlock_materialize(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """持仓票大解禁日历 → event 型 advisory 腿(幂等 · 每交易日重扫)· 每 code 一条."""
    today = today_cn()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _UNLOCK_SQL,
            {"today": today, "end": today + timedelta(days=_UNLOCK_AHEAD_DAYS)},
        )
        rows = [dict(r) for r in cur.fetchall()]
    hits = unlock_hits(rows)

    # 幂等走 `replace_for_armer`(复核轮 agent A MINOR 改法):同 type+方向**原地刷新**
    # (trigger_id 稳定 · 不产生每日 disarmed 噪声,armed_at 语义类提醒不被重置);
    # 跌出窗口/阈值的 code 传空组 → 自己全部 armed 行转 replaced(归档不删)。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT code FROM trigger_ledger WHERE armed_by = %s AND status = 'armed'",
            (_UNLOCK_ARMED_BY,),
        )
        old_codes = {str(r["code"]) for r in cur.fetchall()}
    for gone in sorted(old_codes - set(hits)):
        tl_db.replace_for_armer(conn, code=gone, armed_by=_UNLOCK_ARMED_BY, triggers=[])

    armed: list[str] = []
    for code, events in hits.items():
        parts = []
        for e in events[:2]:
            basis_cn = "占流通" if e["basis"] == "circ" else "占总股本(流通数据缺·保守替代)"
            d = e["float_date"]
            d_s = d.isoformat() if hasattr(d, "isoformat") else str(d)
            parts.append(f"{d_s} 解禁{basis_cn} {e['pct']}%(股东{e['holder_n']}家)")
        last = max(e["float_date"] for e in events)
        leg = {
            "type": "event",
            "value": None,
            "confirm": (
                f"[unlock_calendar] 大解禁临近:{' / '.join(parts)} · "
                f"阈值>{_UNLOCK_CIRC_PCT_MIN:.0f}% 流通(G-1 · 数据源 share_float_unlock 交易所披露,"
                f"机器未改动 · {today.isoformat()})"
            ),
            "action_on_fire": (
                "解禁抛压日历事实 → 法庭 S2 kill 核对材料(**advisory 信息卡 · 机器不代卖**)· "
                "属退出侧风险监控 · 盘中交作战台执行官按持仓剧本当场裁 · 盘后由次夜持仓法庭(段 A)补终态(哲学1 人在环中 · DEC-289 P8)"
            ),
            "expiry": (last + timedelta(days=1)).isoformat()
            if hasattr(last, "isoformat")
            else None,
            "armed_by": _UNLOCK_ARMED_BY,
        }
        tl_db.replace_for_armer(conn, code=code, armed_by=_UNLOCK_ARMED_BY, triggers=[leg])
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE trigger_ledger SET tier = 'advisory' "
                "WHERE code = %s AND armed_by = %s AND status = 'armed'",
                (code, _UNLOCK_ARMED_BY),
            )
        armed.append(f"{code}×{len(events)}场")
    logger.info(
        f"unlock_materialize · 持仓解禁扫描 {len(rows)} 行 · 达标挂腿 {armed or '0'}"
        f"(>15% 流通 · T-{_UNLOCK_AHEAD_DAYS}d 窗)"
    )
    return {"date": today.isoformat(), "armed": armed, "scanned": len(rows)}


#: `confirm` 的机器审计尾(`[YYYY-MM-DD ...]` 方括号段 · trigger_ledger 契约 3)
#: 抽盯词前先剥掉它 —— 那一段是降级/改价的机器留痕,不是「这条腿在等什么」
_CONFIRM_AUDIT_TAIL_RE = re.compile(r"\[\d{4}-\d{2}-\d{2}[^\]]*\]")

#: 🟢 买入侧 event 腿的**看多**事实播报词(`pending_work #332` · 2026-09-11)—— 与 `_WATCH_VOCAB`(风险侧)
#: **分道**:两张表永不合并进同一个逐码盯词字典,否则一条利好会推风险卡(`#239`「涨停」教训的镜像)。
#: 认词不切词:只认这些词在 confirm / 快讯里的字面出现;认不出就如实 `covered=False`,不硬凑。
_BULL_VOCAB = (
    # 价格 / 供给侧
    "涨价函",
    "提价",
    "涨价",
    "调价",
    "减产",
    "停产检修",
    "限产",
    "库存下降",
    # 订单 / 合同
    "中标",
    "签订",
    "订单",
    "框架协议",
    "战略合作",
    "供货",
    # 审批 / 里程碑
    "获批",
    "批准",
    "通过审评",
    "上市许可",
    "许可证",
    "投产",
    "达产",
    "量产",
    "首台",
    "交付",
    # 资本动作
    "回购",
    "增持",
    "业绩预增",
    "扭亏",
)


def event_leg_watch_rows() -> list[dict[str, Any]]:
    """armed `event` 腿 → 逐腿盯词覆盖回执(PLAN 2.13 · DEC-211 §1.5 · lane-L3 F-13).

    ## 它治什么

    `event` 型腿**没有任何判方**:`trigger_scan_job._trigger_matches` 对 event 直接返 False;
    `close_trigger` 的 SQL 要求 `stop_price` ⇒ event 腿被排除;而 `event_sentinel._scan_cls_urgent`
    的逐码盯词此前**只来自持仓 `holding_thesis`** ⇒ 观察票上的 event 复活腿
    (`#1609` 300750「涨价函出现」· confirm 写着「交哨兵盯词」)**根本没人盯**,
    唯一出口是 09:30 那张 digest_only 提醒卡,每天把它列一遍而已。

    ## 怎么补

    把 `confirm` 里的 basis 关键词按 `_WATCH_VOCAB` **认词不切词**地认出来,
    并进逐码盯词 ⇒ 观察票也进 `event_sentinel` 词表(它的消息面范围 `_news_scope_codes()`
    本来就含候选池与 key_stocks,缺的只是词)。

    ## 认不出词的那些怎么办

    **如实标 `研判场事件插队承接`**(`covered=False`)—— 不编一个词硬凑:
    凑出来的词会在无关语境里命中,那比没人盯更坏(ISSUE-0816A 的形态)。
    """
    from src.db.pool import db_session

    try:
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trigger_id, code, confirm, armed_by, playbook_id, arm_side "
                "FROM trigger_ledger WHERE status='armed' AND trigger_type='event'"
            )
            legs = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 旁路范式:取不到就当零腿,不阻断哨兵
        logger.warning(f"kill_materialize · event 腿盯词取用失败 · {type(e).__name__}: {e}")
        return []
    rows: list[dict[str, Any]] = []
    for leg in legs:
        text = _CONFIRM_AUDIT_TAIL_RE.sub(" ", str(leg.get("confirm") or ""))
        # `#332`:买入侧腿按**看多词表**认,卖出侧按风险词表认 —— 两张表分道,认出来的词也带极性
        is_buy = str(leg.get("arm_side") or "") == "buy"
        vocab = _BULL_VOCAB if is_buy else _WATCH_VOCAB
        words = [w for w in vocab if w in text][:10]
        rows.append(
            {
                "trigger_id": leg.get("trigger_id"),
                "code": str(leg.get("code")),
                "armed_by": leg.get("armed_by"),
                "arm_side": leg.get("arm_side"),
                "polarity": "bull" if is_buy else "risk",
                "keywords": words,
                "covered": bool(words),
                "note": None if words else "研判场事件插队承接(confirm 认不出词表内的词)",
                "confirm": text.strip()[:160],
            }
        )
    return rows


def bull_keywords_by_code() -> dict[str, list[str]]:
    """买入侧 event 腿的**看多**逐码盯词(`#332`)· `event_sentinel._scan_cls_urgent` 读 · 与风险词表分道.

    只含 `covered=True` 的 buy 腿;命中走 `bull_catalyst` 事件 → C 类信息卡(advisory · 不预授权买入)。
    """
    out: dict[str, list[str]] = {}
    for leg in event_leg_watch_rows():
        if leg.get("polarity") != "bull" or not leg.get("covered"):
            continue
        cur = out.setdefault(str(leg["code"]), [])
        for w in leg["keywords"]:
            if w not in cur:
                cur.append(w)
    return out


def watch_keywords_by_code() -> dict[str, list[str]]:
    """逐码额外关键词 · `event_sentinel._scan_cls_urgent` 读 · **两个来源合流**

    ① 活跃持仓论点里公告/事件型 kill 的词(拍板 A 的另一半:价格型 kill 物化成腿,
       **公告型 kill 变成该码的专属盯词**)。XXXXXX 的 5 条 kill(定增终止/项目延期/
       问询函/质押减持/分部收入)全在这一半 —— 它们物化不成价格腿,但绝不该因此就没人盯。
    ② 🔴 **armed `event` 腿 confirm 里的 basis 词**(PLAN 2.13 · lane-L3 F-13 · 本轮新加)——
       ① 只覆盖**持仓**票,而 event 腿大量挂在**观察票**上(`#1609` 300750),
       那些腿此前一个盯词都没有。

    ⚠️ 任何一半取不到都不阻断另一半(旁路范式);两半都空就返 {},哨兵退回全局词库。
    """
    from src.db.pool import db_session

    out: dict[str, list[str]] = {}
    try:
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT t.code, t.kill_conditions FROM holding_thesis t "
                "JOIN holdings h ON h.code = t.code AND h.closed_at IS NULL "
                "WHERE t.status = 'active'"
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 旁路范式:取不到就退回全局词库,不阻断哨兵
        logger.warning(f"kill_materialize · 逐码盯词取用失败 · {type(e).__name__}: {e}")
        rows = []
    for r in rows:
        _, un = plan_kill_legs(str(r["code"]), r.get("kill_conditions") or [])
        words: list[str] = []
        for u in un:
            for w in u.get("watch_keywords") or []:
                if w not in words:
                    words.append(w)
        if words:
            out[str(r["code"])] = words[:20]
    # ── ② event 腿(PLAN 2.13)· 合流不覆盖:同码两半的词取并集 ──
    n_cov = 0
    uncovered: list[str] = []
    for leg in event_leg_watch_rows():
        if leg.get("polarity") == "bull":
            continue  # `#332`:看多词走 `bull_keywords_by_code`,**永不**并进风险词字典
        if not leg["covered"]:
            # 🔴 `pending_work #332`(2026-09-08)· **未覆盖的腿以前在这里被静默跳过**:
            #    零日志、零告警、零卡 ⇒ 「这条 event 腿没有盯词」这件事**没有任何出口**,
            #    而 `#332` 自己的结束条件正是「任一 armed event 腿 covered=False 且该事件
            #    真发生而无卡」—— 判据挂在一个**没人看得见的量**上,结构上不可触发。
            #    ⇒ 至少让它出现在日志里(纯观测 · 不改任何 fire / 物化行为)。
            uncovered.append(f"{leg.get('code')}#{leg.get('trigger_id')}")
            continue
        n_cov += 1
        cur_words = out.setdefault(str(leg["code"]), [])
        for w in leg["keywords"]:
            if w not in cur_words:
                cur_words.append(w)
        out[str(leg["code"])] = cur_words[:20]
    if n_cov:
        logger.info(f"kill_materialize · event 腿盯词并入 {n_cov} 条(PLAN 2.13 · F-13)")
    if uncovered:
        # 🔴 `#332`:**未覆盖 ≠ 出错**,但它必须可见 —— 这些腿真触发时不会有卡
        #    (风险侧词表 `_WATCH_VOCAB` 装不下买入侧看多词 · 往里塞会让利好推风险卡 · #239 镜像)。
        logger.warning(
            f"kill_materialize · event 腿**无盯词** {len(uncovered)} 条 · {' | '.join(uncovered[:8])}"
            f" —— 这些腿的事件真发生时不会有卡(`pending_work #332`:买入侧看多词道未建)"
        )
    return out


@scheduled_job(
    trigger="cron",
    operation="kill_materialize",
    trading_day_only=True,
    hour=19,
    minute=20,
    day_of_week="mon-fri",
)
def job_kill_materialize() -> dict[str, Any]:
    """每交易日 19:20(position_guard 19:05 / 体检 19:15 之后 · 20:08 证据包之前)."""
    return _kill_materialize_job_body()


@scheduled_job(
    trigger="cron",
    operation="kill_materialize_0620",
    trading_day_only=True,
    hour=6,
    minute=20,
    day_of_week="mon-fri",
)
def job_kill_materialize_0620() -> dict[str, Any]:
    """每交易日 06:20 第二班(PLAN-2026-09-02 1.19 · L8 P-01 · DEC-210 拍板后施工 · 2026-10-04 由 23:45 挪来).

    `daily_council/SKILL.md` S4 承诺「当晚新 thesis 的 kill 留第二班复跑物化」,而代码里原只有 19:20 一班。
    🔴 2026-10-04用户拍板:23:45 → **06:20**(全链演练修复项 17 同批)—— 23:45 无论 23:00 还是 00:00 起跑都在庭写 kill
    **之前**,当晚新 kill 实际要到次日 19:20 才有腿;06:20 在庭(约 02:30 收工)与重试槽之后、06:45 哨兵预核与开盘之前,
    且周日庭日的次晨(周一)也跑得到(原 23:45 周日不跑)。
    与 19:20 班同一个 body;同条款重跑的幂等由 `replace_for_armer`(PLAN 1.8)保证 trigger_id 不变。
    """
    return _kill_materialize_job_body()


def _kill_materialize_job_body() -> dict[str, Any]:
    """两班共用的 job 本体(19:20 / 06:20)。"""
    result = run_kill_materialize()
    if result["unmaterialized"]:
        # 红线9 不静默:物化不了的每轮如实点名(它们靠 event_sentinel 关键词面兜)
        logger.warning(
            f"kill_materialize · {len(result['unmaterialized'])} 条 kill 无法物化成价格腿 · "
            + " | ".join(
                f"{u['code']}#{u['idx']} {u['metric']}({u['reason']})"
                for u in result["unmaterialized"][:8]
            )
        )
    if result.get("key_collisions"):
        # 🔴 撞幂等键 = **有一条 kill 静默消失了**,比「物化不了」更严重(那一条自认为挂上了)。
        #   ⚠️ **2026-09-03 #326 / migration 0210 之后这一项应恒 0**:条款编号(`kill_2`/`kill_3`)
        #   已经把钥匙分开了。它仍留在告警面上,守的是**编号逻辑本身漏了一维**
        #   (比如将来 kill 腿引入 buy 侧、或 `_dir_seen` 的分组维度写漏)—— 那时它会重新响。
        #   判据没被删,只是从「常态」变成「恒 0 是预期读数」(铁律 38⑤:恒 0 时先核判据还活着,
        #   `tests/integration/test_plan1_8_kill_idempotent.py` 有一条拿掉编号的反向自测钉着它)。
        result["kill_key_collision_failed"] = True
        msg = (
            f"kill_materialize · {len(result['key_collisions'])} 条同向 kill 撞台账幂等键"
            f"(只留下一条):"
            + " | ".join(
                f"{c['code']} {c['trigger_type']} 留 {c['kept']} 丢 {c['dropped']}"
                for c in result["key_collisions"][:5]
            )
        )
        _append_error(result, msg)
        logger.critical(msg)
    # G-1 解禁日历腿(同 job 同跑 · 失败不毁 kill 腿主路:各自独立事务)
    try:
        result["unlock"] = run_unlock_materialize()
    except Exception as e:  # noqa: BLE001 · 解禁腿失败不阻断论点 kill 腿(主职责)
        logger.warning(f"unlock_materialize · 解禁日历腿失败 · {type(e).__name__}: {e}")
        # 🔴 顶层 `unlock_failed` + `error`(复核轮修):`_detect_soft_fail` 只扫**顶层**键,
        #   嵌套 dict 的 error 不入告警面 = 解禁腿失败只剩一行 WARNING(红线 9 边缘)。
        result["unlock_failed"] = True
        _append_error(result, f"unlock_materialize {type(e).__name__}: {e}")
    return result


def _append_error(result: dict[str, Any], msg: str) -> None:
    """把一条失败原因**追加**进顶层 `error`(不是覆盖).

    ⚠️ 本 job 有两个独立失败面(幂等键撞车 / 解禁腿),原来各自 `result["error"] = …` ——
    两者同轮发生时后写的把先写的顶掉,告警卡上只剩一半原因(红线 9:降级点必须说全)。
    """
    old = str(result.get("error") or "")
    result["error"] = f"{old} | {msg}" if old else msg
