"""触发器条件 lint 的**单一真相**(DEC-173 批3 A2 · ISSUE-13 + 08-04 组 ISSUE-C · 0 LLM)

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §12 A2

## 病灶(08-04 双踏空 · 最贵的一类失效)

08-03 研究会给 XXXXXX 沪电(#1293)、XXXXXX 胜宏(#1292)各武装一张**买入**执行腿,条件写反:

| 腿 | 触发 | 确认条款 | 后果 |
|---|---|---|---|
| #1293 | `below 120` | `close_price >= 120` + `ai_hardware_direction_weight <= 0.25` | 09:30 @104 必 fired · 确认永不通过 |
| #1292 | `below 199` | `price >= 199` + 同款方向权重条款 | 同上 |

两类错各自独立、都致命:
1. **kill 侧语义误挂 entry 侧**:`direction_weight <= 0.25` 意思是「这个方向被我们自己降级了」,
   那是**退出**条款。把它挂在买入腿上 = 要求「方向先垮掉才准买这个方向的重点票」——
   逻辑上永远不会发生(当时权重 0.35)。它伪装成「纪律严格」,实际把机会永久锁死。
2. **触发与确认方向相反**:`below V` 触发 + 同 metric `>= V` 确认 = 必 fired + 必不通过的空转腿,
   还占着「已触发待处置」的红区名额。

**实际代价**:当日 XXXXXX 收 N(涨停)· XXXXXX 收 N,两张单一股没买到。
按「载体不静默 · 买点与卖点同为机会」这是最贵的一类。

## 为什么必须在**写入侧**拦

08-08 真核:两张腿的实例都已 fired+disposed,体检项 `trigger_contra`(ledger_health ⑥)
现在零命中 —— 但那只是检测面。**写入侧一行校验都没有,下次照样写得进去。**
本模块 = 写入侧闸(`trigger_ledger._arm_one` 调),与体检项共用同一份判据常量。

## 打击面真核(2026-08-08 · 上线前拿存量跑)

全量 574 行 trigger_ledger(32 行有 mechanical_checks):
- 规则① 命中 2 条腿(#1292/#1293)· 规则② 命中 3 条腿(#1291/#1292/#1293)
- 去重 **3 个触发器 / 574**(0.5%)· **其中仍 armed 的 = 0** ⇒ 上线零打断存量
- 其余 571 行零误伤(规则只认结构化 `all/any/checks` 列表条款 · 不碰扁平键)
"""

from __future__ import annotations

import re
from typing import Any

# 「方向被降级」类 metric —— 这是 kill 侧语义,买入腿上出现 <= / < 一律拒。
# ⚠️ 用正则而非白名单:真实写入用过 `ai_hardware_direction_weight` 这种**历史别名**
#   (真 direction_key 是 `ai_compute_chain`)· 白名单永远追不上别名,认后缀才拦得住。
DIRECTION_WEIGHT_METRIC_RE = re.compile(
    r"(direction_weight|direction_conviction|方向权重|方向信心)", re.IGNORECASE
)
_DOWNWARD_OPS = ("<=", "<")
_UPWARD_OPS = (">=", ">")

# 结构化条款的容身键(LLM 写入 shape · 扁平键如 vol_ratio_min/exclude_announcement 不在此列)
_CHECK_LIST_KEYS = ("all", "any", "checks")


def iter_structured_checks(mechanical_checks: Any) -> list[dict[str, Any]]:
    """从 mechanical_checks 里取出结构化条款 [{metric, op, value}, ...](非列表形态返空)."""
    if not isinstance(mechanical_checks, dict):
        return []
    out: list[dict[str, Any]] = []
    for key in _CHECK_LIST_KEYS:
        v = mechanical_checks.get(key)
        if isinstance(v, list):
            out.extend(x for x in v if isinstance(x, dict))
    return out


def _as_float(v: Any) -> float | None:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


# ══ 规则② 只在「同一个价格量」上成立(`pending_work #527` · 2026-09-10)══════════════
#
# 病:原规则拿确认条款的 value 直接跟触发价比,**不看条款量的是什么** ⇒ 2026-09-09 庭给
#   002155 湖南黄金突破腿写 `above 29.72` + `pct_chg <= 7.0`(只在温和放量突破时买、一字高开 >7%
#   不追),被拒成「必 fired + 必不通过」—— 而 29.72 是**价格**、7.0 是**涨跌幅 %**,两个数不在一条轴上,
#   无从「方向相反」。删掉那条后腿虽落库(#2009),却丢了追高上限。
# 🔑 矛盾是**数学事实**,只在同一个量上成立:
#   · `below V` 触发时现价 < V;确认 `price ≥ X` 或 `low_price ≥ X` 且 X ≥ V ⇒ 当日最低 ≤ 现价 < V ≤ X,
#     两条不可能同时为真(#1291/#1292/#1293 的真形态)
#   · `above V` 触发时现价 > V;确认 `price ≤ X` 且 X ≤ V ⇒ 不可能同时为真
#   · `above V` + `low_price ≤ X`:当日最低可以远低于现价(先砸后拉)⇒ **不矛盾,放行**
#   · 其余 metric(涨跌幅 / 量比 / 读数列 / 时间)与触发价**不在一条轴上** ⇒ 规则② 不适用
# 名字归一走 `plan_triggers.METRIC_ALIASES`(求值器用的同一张表 · close_price / day_low 等别名)——
# 不另起一份价格名单(本仓已有 holding_thesis / kill_materialize 两份,再加一份就是第三个漂移源)。
_PRICE_QUANTITIES = ("price", "low_price")


def _price_quantity(metric: str) -> str | None:
    """条款 metric → 它量的价格量(`price` 现价 / `low_price` 当日最低)· 其余返 None."""
    from src.fetch.plan_triggers import METRIC_ALIASES

    m = METRIC_ALIASES.get(metric, metric)
    return m if m in _PRICE_QUANTITIES else None


def _price_metric_names(quantity: str) -> list[str]:
    """归一到 `quantity` 的全部写法(含本名)· 体检 SQL 用(排序 ⇒ SQL 文本稳定)."""
    from src.fetch.plan_triggers import METRIC_ALIASES

    return sorted({quantity} | {k for k, v in METRIC_ALIASES.items() if v == quantity})


# ══ `#625` · 价格腿的触发价与触发方向**同源**(2026-09-16)════════════════════════════
#
# 病:09-14 603267 `#2141` 突破腿 `mechanical_checks={all:[price>=50.5, pct_chg<=6]}` 而顶层
#   `value=NULL`、`trigger_type='above'`;价格自 09:40 起持续满足,`trigger_scan` 每 5 分钟仍写
#   `no_match@N`,50 分钟零响应 —— 那是 09-14 全账户唯一一张 executable 买入单。
# 根因在**写入侧的取值口径分裂**:`_infer_trigger_type` 读 `mechanical_checks` 的算子推方向
#   (description 当时写「触发方向由 mechanical_checks 的实际算子推导」· 2026-10-04 改为腿型定方向 · 见下方修复项 1 段),
#   而 `value` 只读腿顶层 `trigger_price` —— 庭按 description 把价写进条款、省掉 trigger_price,
#   于是得到一条「有方向没有价」的腿;`_trigger_matches` 对 `value is None` 恒返 False,
#   卡面又把它渲染成「事件型腿 · 人工盯盘」。**方向从条款取、价不从条款取**,这就是分裂。
# 治:方向能从哪儿推,价就从哪儿取 —— 缺顶层 value 时取**唯一一条同向 `price` 条款**的值并留痕
#   `value_derived_from`;取不到(无条款 / 多条不同值)⇒ 硬拒(价格腿没有价 = 永不 fire 的腿,
#   降级 advisory 救不了它 —— 与上面的方向 lint 同一条理由)。
# ⚠️ 只认 `price`(现价)不认 `low_price`:后者是「回踩不破位」的下沿保护,不是触发线。
_PRICE_LINE_OPS: dict[str, tuple[str, ...]] = {"above": _UPWARD_OPS, "below": _DOWNWARD_OPS}


def derive_price_line_value(
    trigger_type: str | None, mechanical_checks: Any
) -> tuple[float | None, str]:
    """价格腿(above / below)缺顶层 `value` ⇒ 从结构化条款取**唯一一条同向 `price` 条款**当触发价.

    返 `(value, 说明)`:取到 ⇒ `(50.5, "mechanical_checks.all price >= 50.5")`;
    取不到 ⇒ `(None, 为什么)`。非价格腿(event)一律 `(None, ...)`,调用方不该对它调本函数。
    """
    ops = _PRICE_LINE_OPS.get(str(trigger_type or ""))
    if ops is None:
        return None, f"trigger_type={trigger_type!r} 不是价格腿"
    hits: list[tuple[float, str]] = []
    for c in iter_structured_checks(mechanical_checks):
        metric = str(c.get("metric") or "")
        op = str(c.get("op") or "")
        cv = _as_float(c.get("value"))
        if cv is None or op not in ops or _price_quantity(metric) != "price":
            continue
        hits.append((cv, f"mechanical_checks price {op} {c.get('value')}"))
    distinct = sorted({round(v, 4) for v, _ in hits})
    if len(distinct) == 1:
        return hits[0][0], hits[0][1]
    if not hits:
        return None, "条款里没有同向的 `price` 条款"
    return None, "同向 `price` 条款不止一个值 " + " / ".join(f"{v:g}" for v in distinct)


def price_leg_no_value_sql() -> str:
    """体检项 `price_leg_no_value` 的 SQL(与 `derive_price_line_value` 同源 · 兜底探针).

    写入侧 `_arm_one` 已拦新写的;本项扫存量 —— **恒 0 是预期读数**,长期 0 时先核判据还活着
    (反向自测见 `tests/integration/test_leg_terminal_family_0916.py`)。
    """
    return """
        SELECT t.code AS code,
               '#' || t.trigger_id || ' ' || COALESCE(t.leg, '?') || ' ' || t.trigger_type ||
               ' [' || COALESCE(t.tier, 'advisory') || '] side=' || COALESCE(t.arm_side, '?') ||
               ' 顶层 value 为 NULL ⇒ 扳机 `_trigger_matches` 永不为真 · 条款=' ||
               COALESCE(t.mechanical_checks->>'all', '(无)') AS details
        FROM trigger_ledger t
        WHERE t.status IN ('armed', 'pending_arm')
          AND t.trigger_type IN ('above', 'below')
          AND t.value IS NULL
        ORDER BY t.code, t.trigger_id
    """


# ══ 2026-10-04 全链演练修复项 1 · 腿型自带方向(单一真相)════════════════════════════════
#
# 病:写口 `_infer_trigger_type` 原先「条款算子 > 腿型」—— 腿上的**护栏条款**被当成触发方向。
#   603538 #2694 突破腿(庭意「站上 29.40 才买」· 护栏 `pct_chg <= 6`)落成 `below 29.40` ⇒ 开盘即买;
#   601118 #2697 甜点腿(庭意「回落到 6.30 才买」· 下限护栏 `price >= 6.06`)落成 `above 6.30` ⇒ 追高。
#   存量全表零条矛盾(上线前现查)⇒ 这是护栏条款第一次写上这两类腿时才暴露的。
# 治:A 股只做多 ⇒ 腿型本身就定了方向。腿型自带方向的腿**以腿型为准**,条款只是护栏;
#   显式 trigger_type 与腿型矛盾 ⇒ 硬拒(写反的腿 = 开盘误买 / 追高,降级 advisory 救不了)。
#   `conditional_exit`(止盈 / 止损两用)方向随条款 ⇒ 不在表里。
LEG_INTRINSIC_TRIGGER_TYPE: dict[str, str] = {
    "sweet": "below",  # 甜点:回落到价才买
    "pullback_entry": "below",  # 回踩:回到价才买
    "retest_entry": "below",  # 突破后回踩确认(DEC-262 C5 ②)
    "intraday_stop": "below",  # 止损
    "breakout_entry": "above",  # 突破:站上才买
    "strength_exit": "above",  # 冲高兑现
    "relay_exit": "above",  # 中继兑现(0285)
    "profit_guard": "below",  # R1 浮盈保护(DEC-278 ④ · 跌破保护位卖一半)
    "disaster_stop": "below",  # 派工单 C 组 C2 · 灾难止损(成交价 − k × ATR20 · 盘中一碰)
}


def leg_type_conflict(leg: str | None, trigger_type: str | None) -> str | None:
    """腿型自带方向 vs 给定触发方向 · 矛盾返拒收说明,否则 None(纯函数 · event / 无腿型不判)."""
    want = LEG_INTRINSIC_TRIGGER_TYPE.get(str(leg or ""))
    tt = str(trigger_type or "")
    if want is None or tt not in ("above", "below") or tt == want:
        return None
    return (
        f"腿型与触发方向矛盾:`{leg}` 腿只能是 `{want}`,收到 `{tt}`"
        f"(2026-10-04 全链演练 #2694 / #2697:护栏条款被当成触发方向 ⇒ 开盘误买 / 追高)。"
        f"条款里的涨幅上限 / 价格下限是护栏,不决定方向;方向由腿型决定。"
    )


def price_clause_direction(mechanical_checks: Any, value: float | None) -> str | None:
    """方向不定的腿(`conditional_exit` / 未知腿型)从**现价条款**推方向 · 推不出返 None.

    只看 `price`(现价)条款 —— 涨跌幅 / 量比 / `low_price` 下沿是护栏,与触发价不在一条轴上。
    优先与腿价同值(±0.1%)的那条(它就是触发线);否则按**条款值相对腿价的位置**投票(评审补 · 2026-10-04):
    值在腿价上方的条款(上限 `<=` 或更严的 `>=`)只与 above 腿相容,值在下方的(下限 `>=` 或更严的 `<=`)只与 below 腿相容
    —— 原「全部算子是否单向」会把止损腿 9.5 + 下限护栏 `price >= 9.0` 推成 above(现价高于 9.5 立刻卖)。
    没有腿价时退回算子单向判。
    """
    price_cs = [
        c
        for c in iter_structured_checks(mechanical_checks)
        if _price_quantity(str(c.get("metric") or "")) == "price"
    ]
    tv = _as_float(value)
    if tv:
        for c in price_cs:
            cv = _as_float(c.get("value"))
            if cv is not None and abs(cv - tv) <= abs(tv) * 0.001:
                op = str(c.get("op") or "")
                if op in _UPWARD_OPS:
                    return "above"
                if op in _DOWNWARD_OPS:
                    return "below"
        votes = {
            "above" if cv > tv else "below"
            for c in price_cs
            if (cv := _as_float(c.get("value"))) is not None
            and str(c.get("op") or "") in (*_UPWARD_OPS, *_DOWNWARD_OPS)
        }
        return votes.pop() if len(votes) == 1 else None
    ops = {str(c.get("op") or "") for c in price_cs}
    up, down = bool(ops & set(_UPWARD_OPS)), bool(ops & set(_DOWNWARD_OPS))
    if up and not down:
        return "above"
    if down and not up:
        return "below"
    return None


def price_band_violations(
    mechanical_checks: Any,
    price: float | None,
    *,
    touch_price: float | None = None,
    trigger_type: str | None = None,
) -> list[str]:
    """到价时用**当前价**核腿上的现价护栏条款 · 返不满足的条款(空 = 全满足或无现价条款 · 纯函数).

    🔴 2026-10-04 全链演练修复项 11(用户拍板(略)):#2632 国轩高科买腿「≥28.97 且 ≤30.40」,
    09-30 开 30.49 超上限 ⇒ 原实现碰线即 fired、机械核对不过只推复核卡、腿被消耗;当天随后价格在区间里待了大半天
    (最低 28.88 · 收 29.50)却再没有执行卡。⇒ 现价护栏不满足 ⇒ 扫描侧不 fire,台账记 `band_hold@价`,腿继续武装。
    只认 `price` 现价条款(`low_price` / 涨跌幅 / 量比等不在一条轴上,仍交派发时的机械核对与复核卡)。

    `touch_price` + `trigger_type`(评审补 · 2026-10-04):与触发**同向**的条款(above 腿的 `>=` / below 腿的 `<=`)
    是「碰线」本身,用碰线价核;反向条款才是区间的另一侧边界,用现价核。advisory 腿按 1 分钟区间极值判碰线,
    其自身条款(`price <= 触发价`)若改用回落后的现价核,碰线就被判成「不在区间」⇒ 信息卡被静默吞掉。
    executable 腿碰线价 = 现价,两者无差别。
    """
    p = _as_float(price)
    if p is None:
        return []
    tp = _as_float(touch_price)
    tt = str(trigger_type or "")
    bad: list[str] = []
    for c in iter_structured_checks(mechanical_checks):
        if _price_quantity(str(c.get("metric") or "")) != "price":
            continue
        cv = _as_float(c.get("value"))
        op = str(c.get("op") or "")
        if cv is None:
            continue
        same_dir = (tt == "above" and op in _UPWARD_OPS) or (tt == "below" and op in _DOWNWARD_OPS)
        px = tp if (same_dir and tp is not None) else p
        ok = {
            ">=": px >= cv,
            ">": px > cv,
            "<=": px <= cv,
            "<": px < cv,
        }.get(op)
        if ok is False:
            bad.append(f"{c.get('metric')} {op} {c.get('value')}")
    return bad


def lint_trigger_conditions(
    *,
    trigger_type: str | None,
    value: float | None,
    arm_side: str,
    mechanical_checks: Any,
) -> list[str]:
    """两条规则跑一遍 · 返违规说明列表(空列表 = 通过)· 纯函数可单测.

    规则①(kill 条款误挂 entry 腿):arm_side='buy' ∧ metric 是方向权重类 ∧ op ∈ {<=, <}
    规则②(触发与确认方向相反 · **只认同一个价格量** · `#527`):
        below V ∧ `price`/`low_price` 的 >= / > 确认且值 ≥ V · above V ∧ `price` 的 <= / < 确认且值 ≤ V

    ⚠️ 两条都**只认结构化条款**;扁平参数键(vol_ratio_min / exclude_announcement / price_below)
    不进 lint —— 它们是评估器的参数不是条件表达式,误拦会打掉正常执行包。
    """
    checks = iter_structured_checks(mechanical_checks)
    if not checks:
        return []
    tt = str(trigger_type or "")
    tv = _as_float(value)
    problems: list[str] = []
    for c in checks:
        metric = str(c.get("metric") or "")
        op = str(c.get("op") or "")
        cv = _as_float(c.get("value"))
        # ① 买入腿上的「方向被降级才准买」
        if arm_side == "buy" and op in _DOWNWARD_OPS and DIRECTION_WEIGHT_METRIC_RE.search(metric):
            problems.append(
                f"方向权重条件方向倒置:买入腿的确认条款写了 `{metric} {op} {c.get('value')}` —— "
                f"这是 kill/降级侧语义(方向垮了才成立),挂在进场腿上等于「方向先被我们自己"
                f"降级才准买这个方向的重点票」= 永不成交单(ISSUE-13 · 08-04 双踏空 "
                f"XXXXXX N / XXXXXX N)。买方向权重条件请改 `>=` 门槛,或整条移到 kill 侧。"
            )
        # ② 触发与确认方向相反(必 fired + 必不通过的空转腿)
        #    —— **只在同一个价格量上判**(`#527` · 见上方 `_PRICE_QUANTITIES` 段)
        q = _price_quantity(metric)
        if tv is None or cv is None or q is None:
            continue
        # 2026-10-08:metric 是别名时点破它比的是哪个量(10-07 夜 `open_price >= 11.87` 被拒,提示没说 open_price = 现价)
        alias_txt = (
            f"(`{metric}` 在扳机里是 `{q}` 的别名 —— 比的是{'现价' if q == 'price' else '当日最低价'},"
            f"不是名字上的那个量;「开盘 ≥ X 才武装」目前没有载体)"
            if metric != q
            else ""
        )
        if tt == "below" and op in _UPWARD_OPS and cv >= tv:
            problems.append(
                f"触发与确认方向相反:`below {value}` 触发,确认却要 `{metric} {op} {c.get('value')}` "
                f"{alias_txt}"
                f"—— 必 fired + 必不通过的空转腿,还占「已触发待处置」名额(08-04 组 ISSUE-C · "
                f"#1292/#1293)。要「回踩后收回」请把触发价与确认价**写成不同的两个价**。"
            )
        elif tt == "above" and q == "price" and op in _DOWNWARD_OPS and cv <= tv:
            problems.append(
                f"触发与确认方向相反:`above {value}` 触发,确认却要 `{metric} {op} {c.get('value')}` "
                f"{alias_txt}"
                f"—— 同 ISSUE-C 的镜像形态(必 fired + 必不通过)。触发价与确认价请写成不同的两个价。"
            )
    return problems


def trigger_contra_sql() -> str:
    """体检项 ⑥ `trigger_contra` 的 SQL(与上面两条规则**同源** · ledger_health import 用)。

    ⚠️ 写入侧拦新写的、体检面扫存量,两处不许各写各的 ——
    DEC-173 全批在治的病就是「同一概念两处定义」(pe_static / exit_price 都栽在这)。
    ⚠️ 批2 版只扫 `->'all'` 且只扫规则②;本版扩到三个容身键 + 两条规则(与 lint 齐平)。
    """
    up = ", ".join(f"'{o}'" for o in _UPWARD_OPS)
    down = ", ".join(f"'{o}'" for o in _DOWNWARD_OPS)
    # 规则② 只认同一个价格量(`#527`):名字表与 lint 同源(`_price_metric_names` · 走求值器别名表)
    below_names = ", ".join(
        f"'{n}'" for n in _price_metric_names("price") + _price_metric_names("low_price")
    )
    above_names = ", ".join(f"'{n}'" for n in _price_metric_names("price"))
    arrays = "\n                 UNION ALL\n".join(
        f"                 SELECT c FROM jsonb_array_elements("
        f"CASE WHEN jsonb_typeof(t.mechanical_checks->'{k}') = 'array' "
        f"THEN t.mechanical_checks->'{k}' ELSE '[]'::jsonb END) c"
        for k in _CHECK_LIST_KEYS
    )
    return f"""
        SELECT t.code AS code,
               '#' || t.trigger_id || ' ' || t.trigger_type || ' ' || COALESCE(t.value::text, '—') ||
               ' side=' || COALESCE(t.arm_side, '?') ||
               ' 但条款含 ' || COALESCE(ck.c->>'metric', '?') || ' ' ||
               COALESCE(ck.c->>'op', '?') || ' ' || COALESCE(ck.c->>'value', '?') AS details
        FROM trigger_ledger t
        CROSS JOIN LATERAL (
{arrays}
        ) ck
        WHERE t.status = 'armed'
          AND jsonb_typeof(ck.c) = 'object'
          AND (
                -- ① kill 侧「方向被降级」条款误挂买入腿(ISSUE-13)
                (t.arm_side = 'buy' AND ck.c->>'op' IN ({down})
                 AND ck.c->>'metric' ~* '(direction_weight|direction_conviction)')
                -- ② 触发与确认方向相反(08-04 组 ISSUE-C)
             OR (t.value IS NOT NULL
                 AND (ck.c->>'value') ~ '^-?[0-9]+(\\.[0-9]+)?$'
                 AND (
                       (t.trigger_type = 'below' AND ck.c->>'op' IN ({up})
                        AND ck.c->>'metric' IN ({below_names})
                        AND (ck.c->>'value')::numeric >= t.value)
                    OR (t.trigger_type = 'above' AND ck.c->>'op' IN ({down})
                        AND ck.c->>'metric' IN ({above_names})
                        AND (ck.c->>'value')::numeric <= t.value)
                 ))
          )
    """


__all__ = [
    "DIRECTION_WEIGHT_METRIC_RE",
    "derive_price_line_value",
    "iter_structured_checks",
    "lint_trigger_conditions",
    "price_leg_no_value_sql",
    "trigger_contra_sql",
]
