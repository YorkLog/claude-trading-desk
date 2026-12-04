"""kill 条款「动态量冻成静态价」读侧标记(ISSUE-0823C2 · 2026-09-18 · 0-LLM · 只印读数不设闸)

## 病

300395 v2 头号 kill 写「收盘价跌破 cost_50pct 88.80」—— cost_50pct 是**每天在动**的筹码中位成本,
条款把它冻成了 88.80。三天后它已上移到 89.60,同一条 kill 出现两种读法:冻结读法「已收回」、
动态读法「窗口未走完」,结论相反而条款没说用哪种。**一条会漂的 kill = 一条随时间自己失效的止损,
而它失效时没有任何告警。** 现役同型:XXXXXX kill①「收盘跌破 WAC N 的 −15% = N」——
持仓加减仓后 WAC 会变,372.30 不会跟。

## 本模块只治「看不见」这一半

价格型 kill(`kill_precheck` 机械会拿收盘价与 `threshold` 比、`kill_materialize` 会按它挂 advisory 腿)的
条款原文里出现**动态参照量**(筹码成本 `cost_Npct` / `weight_avg` · 持仓成本 WAC · 均线 MA/EMA · VWAP ·
动态保护位 / 移动止盈止损)⇒ 返回命中的那个词,渲染方印 `⚠️动态量冻结「WAC」`:
阈值是落库那天按动态量算出来的静态价,动态量之后漂了阈值不跟,**用它之前先按今天的动态量重算**。

## 另一半(比值表达)为什么不在这里做

条目修法 ① `metric_ref`(`close / cost_50pct < 1.000`)存储上**不需要迁移**(`kill_conditions` 是 JSONB),
但求值口要先认它:🔴 **求值口没接之前先落比值条款,`kill_precheck` 会拿收盘价(几十上百)去比 1.0 ⇒
「跌破」类永远 clear,`kill_materialize` 会在 1.0 元挂腿 ⇒ 永不触发 —— 比冻结更坏的静默失效。**
⇒ 顺序必须是「求值口 → 写口 → spec」;改动面在 `db/holding_thesis` · `fetch/kill_precheck_job` ·
`fetch/kill_materialize` · `record_decision` 描述 · 庭 spec。

## 比值表达 `metric_ref`(2026-09-18 下午接全 · 本模块是它的**语法与求值的唯一住址**)

- 条款形态:`{"condition": "收盘 ÷ 当日筹码平均成本 < 1.00 连续 3 日", "metric_ref": "close/weight_avg",
  "direction": "below", "threshold": 1.0}` —— `threshold` 是**无量纲比值**,机械照样查表比大小,但**不随时间漂**。
  写口也接受长形式 `"close/weight_avg < 1.0"`(op 与数翻成 `direction` / `threshold`,`metric_ref` 落规范形 `close/weight_avg`)。
- 分子只认 `close`(收盘价 · 与 `kill_precheck` 价格型条款同一个 `daily_quotes.close`);
  分母只认 **每日真有读数的动态量**(`RATIO_DENOMINATORS`):筹码成本五档 + 平均成本 + 历史高低(`chip_cost_tushare_daily`)、
  本账户持仓加权成本 `wac`(`holdings.cost_price`)、N 日均线 `maN`(`daily_quotes` 原价收盘均值)。
  🔴 2026-11-06 筹码换源(用户11-06 拍板 · tushare `cyq_perf` 单写):`cost_50pct` / `his_low` / `his_high` 回到词表
  (DEC-230 iFinD 问财时代三列恒 NULL 才不收 · 300395 那条「收盘 ÷ cost_50pct」现在可以照字面落库)。
  ⚠️ 换源后同名分母的数变了(两家是两套近似模型 · 10-09 ~ 11-06 同日中位相对差:平均成本 −0.6% · 5 / 95 分位 −1.0% / −1.5%):
  存量比值条款按当日 tushare 读数求值(换源时现役条款 0 条用筹码分母 · 现查 @2026-11-06)。
- 求值:`kill_precheck`(20:14)每晚拿当日 close ÷ 当日分母读数得比值,与 `threshold` 比;分母缺读数 ⇒ `no_data`
  并写明缺的是哪个分母(**不报 clear**)。`kill_materialize` 对比值条款**不物化价格腿**(分母每天变,腿没有固定价位)
  并在回执 `unmaterialized` 里登记原因。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

#: 动态参照量词表(价格锚会随时间变的那一类 · 刻意不收「成本」单字 —— 「封板成本 0.94 亿」不是价格锚)
#: 🔴 **一串两用**:Python 侧编成 `DYNAMIC_REF_RE`;`pending_rulings.LEDGER_CHECKS['kill_frozen_dynamic_ref']` 把
#:    同一串嵌进 PostgreSQL `~*`(ARE 与 Python 在这一串用到的语法上等价:`\d` / `\s` / 前后视 / 量词;
#:    真库 parity 测试 `tests/integration/test_issue0823c2_metric_ref_pg.py` 拿同一组样本两边各跑一遍)。
#:    改词表只改这里 —— 两份词表从写下第二份那一刻起就开始漂。
DYNAMIC_REF_PATTERN = (
    r"cost_?\d{1,2}pct"
    r"|weight_avg"
    r"|筹码[^,,。;;\s]{0,4}成本"
    r"|平均成本|持仓成本|加权成本|成本均价"
    r"|(?<![A-Za-z])WAC(?![A-Za-z])"
    r"|(?<![A-Za-z])E?MA\d{1,3}(?!\d)"
    r"|均线"
    r"|(?<![A-Za-z])VWAP(?![A-Za-z])"
    r"|动态保护位|移动止盈|移动止损"
)
DYNAMIC_REF_RE = re.compile(DYNAMIC_REF_PATTERN, re.IGNORECASE)

#: 机械会拿收盘价比阈值的那一类(`kill_precheck_job._classify` → `kill_price`)
PRICE_CHECK_KIND = "kill_price"


def _is_number(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return True
    try:
        float(str(v))
    except (TypeError, ValueError):
        return False
    return True


def frozen_dynamic_ref(check_kind: str | None, detail: Mapping[str, Any] | None) -> str | None:
    """价格型 kill 的阈值是不是从动态量冻出来的 ⇒ 返命中的词(原文大小写),否则 None(纯函数).

    三个「不标」:① 非价格型(逻辑 / 公告类机械不比价,冻不冻都不产生静默失效);
    ② 阈值不是纯数(机械本来就判不了,已进 llm_required);③ 条款已带 `metric_ref`(已是比值表达)。
    """
    if str(check_kind or "") != PRICE_CHECK_KIND or not isinstance(detail, Mapping):
        return None
    if detail.get("metric_ref"):
        return None
    if detail.get("threshold") is None or not _is_number(detail.get("threshold")):
        return None
    m = DYNAMIC_REF_RE.search(str(detail.get("condition") or ""))
    return m.group(0) if m else None


def frozen_ref_note(term: str, threshold: Any) -> str:
    """逐条后缀(卡面一句 · 说清是什么、为什么危险、该怎么用)."""
    return (
        f"⚠️动态量冻结「{term}」:阈值 {threshold} 是落库那天按「{term}」算出的静态价,"
        f"{term} 之后漂了它不跟 —— 按今天的 {term} 重算再用(ISSUE-0823C2)"
    )


def frozen_ref_summary(n_price: int, n_frozen: int, n_ratio: int = 0) -> str:
    """页尾汇总一行(空也印 · 0 是读数)· `n_ratio` = 已用比值表达的条款数(治好的那一半也要看得见)."""
    head = "🧊 **动态量冻结核**(ISSUE-0823C2 · 只印读数不设闸)"
    ratio_txt = f" · 比值条款 {n_ratio} 条(`metric_ref` · 分母逐日重取,不漂)" if n_ratio else ""
    if n_price == 0:
        return f"- {head}:本晚无价格型条款可核{ratio_txt}"
    if n_frozen == 0:
        return (
            f"- ✅ {head}:价格型条款 {n_price} 条 · 原文里无动态参照量(筹码成本 / WAC / 均线 / VWAP / 动态保护位)"
            f"{ratio_txt}"
        )
    return (
        f"- {head}:价格型条款 {n_price} 条里 **{n_frozen} 条的阈值由动态量冻出** —— 机械照旧拿收盘价比那个静态价,"
        "动态量漂走后该条会**静默失效**;处置 = 持仓法庭把它**改写成比值条款**(`upsert_holding_thesis` 该条带 "
        "`metric_ref`(如 `close/weight_avg`)+ `direction` + 比值 `threshold`;文本变了 = 新条款);"
        "这几条同时以 `kill_frozen_dynamic_ref` 行进庭必办队列,改写前每晚都在"
        f"{ratio_txt}"
    )


# ══ 比值表达 `metric_ref`(ISSUE-0823C2 修法 ① · 2026-09-18 下午接全)══════════════════════

#: 分子词表:只认收盘价(与价格型条款同一个 `daily_quotes.close`)
RATIO_NUMERATORS: tuple[str, ...] = ("close",)

#: 均线可选窗(`maN` · `daily_quotes` 原价收盘算术均值 · 不复权:与 `kill_precheck` 比价的 close 同坐标系)
MA_WINDOWS: tuple[int, ...] = (5, 10, 20, 30, 60, 120, 250)

#: 筹码类分母 = `chip_cost_tushare_daily` 的列名(`kill_precheck_job` 按这一组取 · 下方词表与它同名 · 守卫钉两者 ⊆)
CHIP_REF_COLS: tuple[str, ...] = (
    "weight_avg",
    "cost_5pct",
    "cost_15pct",
    "cost_50pct",
    "cost_85pct",
    "cost_95pct",
    "his_low",
    "his_high",
)

#: 分母词表 = **每日真有读数的动态量** · 值 = 卡面 / 拒收文案里怎么称呼它 + 读数从哪来
#: (筹码八列 = tushare `cyq_perf` · 2026-11-06 换源 · `kill_precheck_job` 按同一组列取当日 / 最近一日读数)
RATIO_DENOMINATORS: dict[str, str] = {
    "weight_avg": "筹码平均成本(`chip_cost_tushare_daily.weight_avg` · tushare cyq_perf)",
    "cost_5pct": "筹码 5 分位成本(`chip_cost_tushare_daily.cost_5pct` · 90% 筹码区间下沿)",
    "cost_15pct": "筹码 15 分位成本(`chip_cost_tushare_daily.cost_15pct` · 70% 筹码区间下沿)",
    "cost_50pct": "筹码中位成本(`chip_cost_tushare_daily.cost_50pct`)",
    "cost_85pct": "筹码 85 分位成本(`chip_cost_tushare_daily.cost_85pct` · 70% 筹码区间上沿)",
    "cost_95pct": "筹码 95 分位成本(`chip_cost_tushare_daily.cost_95pct` · 90% 筹码区间上沿)",
    "his_low": "筹码模型历史最低价(`chip_cost_tushare_daily.his_low`)",
    "his_high": "筹码模型历史最高价(`chip_cost_tushare_daily.his_high`)",
    "wac": "本账户持仓加权成本(`holdings.cost_price`)",
    **{f"ma{n}": f"{n} 日收盘均线(`daily_quotes.close` 原价算术均值)" for n in MA_WINDOWS},
}

#: 明确**不收**的分母与理由(拒收文案指到替代品 · 不让写的人猜)
UNAVAILABLE_DENOMINATORS: dict[str, str] = {
    "vwap": "无日频 VWAP 落库列 ⇒ 用 `weight_avg` 或 `maN`",
}

#: 语法:`<num>/<den>` 或长形式 `<num>/<den> <op> <数>`(op ∈ < <= > >=)· 大小写不敏感 · 空白随意
METRIC_REF_RE = re.compile(
    r"^\s*(?P<num>[A-Za-z_][A-Za-z_0-9]*)\s*/\s*(?P<den>[A-Za-z_][A-Za-z_0-9]*)"
    r"\s*(?:(?P<op><=|>=|<|>)\s*(?P<val>[0-9]*\.?[0-9]+))?\s*$"
)

#: 求值上桌时的 `check_kind`(与 `kill_price` 并列 · 预核页 / `mechanical_precheck_daily` 同名)
RATIO_CHECK_KIND = "kill_ratio"


@dataclass(frozen=True)
class MetricRef:
    """一条解析过的比值表达(纯值对象)."""

    numerator: str
    denominator: str
    #: 长形式里写的比较符;短形式为 None(方向由条款 `direction` 给)
    op: str | None = None
    #: 长形式里写的阈值;短形式为 None(阈值由条款 `threshold` 给)
    value: float | None = None

    @property
    def canonical(self) -> str:
        """落库的规范形:`close/weight_avg`(op 与数**不**落在这里 —— 它们是 `direction` / `threshold` 两格)."""
        return f"{self.numerator}/{self.denominator}"

    @property
    def direction(self) -> str | None:
        """长形式的 op 翻成腿方向;短形式 None."""
        if self.op in ("<", "<="):
            return "below"
        if self.op in (">", ">="):
            return "above"
        return None


def parse_metric_ref(raw: Any) -> MetricRef:
    """`metric_ref` 文本 → `MetricRef`;语法错 / 分子不认 / 分母不在词表 ⇒ ValueError(文案指到替代品)."""
    if isinstance(raw, bool) or not isinstance(raw, str) or not raw.strip():
        raise ValueError(
            f"metric_ref 必须是形如 `close/weight_avg` 的比值表达字符串 · 收到 {raw!r}"
        )
    m = METRIC_REF_RE.match(raw)
    if m is None:
        raise ValueError(
            f"metric_ref={raw!r} 语法不合法 · 只接受 `<分子>/<分母>`(如 `close/weight_avg`)"
            "或长形式 `<分子>/<分母> < 1.0`(op ∈ < <= > >=)"
        )
    num = m.group("num").lower()
    den = m.group("den").lower()
    if num not in RATIO_NUMERATORS:
        raise ValueError(
            f"metric_ref 分子只认 {RATIO_NUMERATORS}(收盘价 · 与价格型条款同一个 close)· 收到 {num!r}"
        )
    if den in UNAVAILABLE_DENOMINATORS:
        raise ValueError(f"metric_ref 分母 {den!r} 不可用:{UNAVAILABLE_DENOMINATORS[den]}")
    if den not in RATIO_DENOMINATORS:
        raise ValueError(
            f"metric_ref 分母 {den!r} 不在词表 · 可用:{', '.join(RATIO_DENOMINATORS)}"
            "(词表 = 每日真有读数的量:筹码八列取 tushare `chip_cost_tushare_daily`(2026-11-06 换源)· "
            "持仓成本 · 原价均线;词表外的量没有日频落库列,机械不假装能核)"
        )
    op = m.group("op")
    val_raw = m.group("val")
    value = float(val_raw) if val_raw is not None else None
    if value is not None and value <= 0:
        raise ValueError(f"metric_ref 长形式的比值阈值必须 >0 · 收到 {val_raw}")
    return MetricRef(numerator=num, denominator=den, op=op, value=value)


def evaluate_metric_ref(
    ref: MetricRef,
    close: float | None,
    refs: Mapping[str, Any] | None,
) -> tuple[float | None, str | None]:
    """(比值, 算不出的原因)· 纯函数:`refs` = 调用方备好的当日分母读数 `{name: value}`.

    分母缺 / ≤0 ⇒ `(None, 原因)` —— 原因点名分母与它的来源,**调用方据此报 `no_data` 不报 clear**。
    """
    if close is None or close <= 0:
        return None, "无收盘价"
    den_val = (refs or {}).get(ref.denominator)
    if den_val is None:
        return None, (
            f"分母 {ref.denominator} 当日无读数({RATIO_DENOMINATORS.get(ref.denominator, '?')})"
        )
    try:
        d = float(den_val)
    except (TypeError, ValueError):
        return None, f"分母 {ref.denominator} 读数非数值:{den_val!r}"
    if d <= 0:
        return None, f"分母 {ref.denominator} 读数 ≤0({d})· 比值无意义"
    return close / d, None


def ratio_note(ref: MetricRef, ratio: float, den_value: Any, den_as_of: Any, threshold: Any) -> str:
    """预核页 / md 逐条后缀:把「比值怎么算出来的」印全(分母值与它的日期 —— 那正是它不漂的证据)."""
    asof = f"@{str(den_as_of)[5:]}" if den_as_of else ""
    return (
        f"比值 {ratio:.4f} vs 阈 {threshold}({ref.canonical} · 分母 {den_value}{asof} · "
        "分母逐日重取,阈值不漂)"
    )


__all__ = [
    "CHIP_REF_COLS",
    "DYNAMIC_REF_PATTERN",
    "DYNAMIC_REF_RE",
    "MA_WINDOWS",
    "METRIC_REF_RE",
    "PRICE_CHECK_KIND",
    "RATIO_CHECK_KIND",
    "RATIO_DENOMINATORS",
    "RATIO_NUMERATORS",
    "UNAVAILABLE_DENOMINATORS",
    "MetricRef",
    "evaluate_metric_ref",
    "frozen_dynamic_ref",
    "frozen_ref_note",
    "frozen_ref_summary",
    "parse_metric_ref",
    "ratio_note",
]
