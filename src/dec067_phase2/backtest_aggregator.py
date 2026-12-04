"""backtest_aggregator · 同类决策 t20 accuracy aggregation(DEC-067 Phase 2.2 Tier B #6)

钦定真核:
- DEC-067 Phase 2.2 Tier B #6(强烈推荐 · quality boost)
- 走 decisions 表 view_*_decisions(0010 ship 真权威)+ query_decisions MCP helper 真核**复用**
- 真核**bayesian prior generator** · 跟 skill-81 Bayesian decision update 真核配套

真核作用:
LLM 真核**新决策前** · prepare 同类决策真核 history → bash invoke 本 script:
- 输入 group_by 维度:scenario_type / action_type / theme / market_cap_bucket / domain
- 输出 per-group t20 alpha avg + win_rate + sample_size + best_quartile + worst_quartile
- LLM 真核读 JSON 真核作为 **prior 输入** 到 skill-81 Bayesian update

真核 grouping 维度(枚举 · 真核 SQL GROUP BY):
- action_type 真核 buy/sell/reduce_30/reduce_50/clear/hold/switch
- domain 真核 stocks / commodity_futures / lh_pig
- confidence_bucket 真核 [1-3 / 4-6 / 7-8 / 9-10]
- source 真核 project_dialogue / scheduled_task / artifact_recorder / user_dialogue / live_trading

真核输出 schema(BacktestAggregateResult):
- groups: list[GroupStat]
  - group_key: str(e.g. "action_type=buy")
  - sample_size: int
  - t1_alpha_avg / t5_alpha_avg / t20_alpha_avg
  - t20_win_rate
  - best_t20_alpha / worst_t20_alpha
  - backfill_coverage
- overall: GroupStat(全样本)
- winrate_priors: dict[str, float|None] · per group t20_win_rate(概率·真贝叶斯 prior·skill-81 用 · DEC-098 P6 task B)
- alpha_edges: dict[str, float|None] · per group t20_alpha_avg(超额收益·informational·非概率·不当 prior)

真核 CLI usage:
  uv run python -m src.dec067_phase2.backtest_aggregator \\
    --domain stocks --group-by action_type --days-back 180

真核 library usage:
  from src.dec067_phase2.backtest_aggregator import aggregate, AggregateInput
  result = aggregate(AggregateInput(domain="stocks", group_by="action_type", days_back=180))
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.sample_size import SMALL_SAMPLE_N_EFF
from src.db.action_semantics import alpha_is_win, win_direction_for_row
from src.mcp_servers.query_decisions import QueryInput, query_decisions_pg

logger = logging.getLogger("dec067_phase2.backtest_aggregator")


DomainLiteral = Literal["stocks", "commodity_futures", "lh_pig"]
GroupByLiteral = Literal[
    "action_type",
    "domain",
    "confidence_bucket",
    "source",
]


# ────────────────────────────────────────────────────────────
# Input / Output schema
# ────────────────────────────────────────────────────────────


class AggregateInput(BaseModel):
    """backtest aggregator 真核 input."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: DomainLiteral | None = Field(
        None,
        description="domain filter · None 真核跨 domain 聚合",
    )
    group_by: GroupByLiteral = Field(
        "action_type",
        description="GROUP BY 维度 · 默认 action_type",
    )
    days_back: int = Field(
        180,
        ge=1,
        le=730,
        description="回溯窗口 · 默认 180 天(6 个月)",
    )
    min_sample_size: int = Field(
        SMALL_SAMPLE_N_EFF,
        ge=1,
        description=(
            "单 group 最小**t20 已成熟**样本数 · 低于不出 stats(防小样本误导)· "
            "默认 = `src/core/sample_size.SMALL_SAMPLE_N_EFF`(DEC-272 全仓唯一小样本线 · 名义 n 比同一条线)"
        ),
    )
    # ⚠️ 批0 0.1(2026-08-09)· 默认只聚合**系统侧**决策 · 重大变更需用户当场拍板
    #
    # 治的病:本聚合器是 `query_decision_prior` 的唯一数据源,而 `query_decision_prior` 又是
    # skill-81(贝叶斯决策更新)取**历史基率先验**的地方。此前它无 source 过滤 ⇒
    # **用户本人的操作被当成系统决策算进系统的先验**。
    # 真核 2026-08-09(domain=stocks / 180 天 / limit 200):200 行里 **15 行(7.5%)是人工侧**。
    #
    # ⚠️ **这条订正了 2026-08-09 审计的一个结论**:当时查了 `fetch/winrate_strata.py:145` 有
    # 硬过滤,就下了「胜率/校准/EV 闸未被污染」的结论 —— 那个结论**只对 EV 闸那条路成立**。
    # 贝叶斯先验走的是本文件这条独立路径,**没有任何过滤**。同一个纪律要在每条路径上各查一遍,
    # 查了一条就宣布全都干净,正是「查不到 ≠ 没有」的反面(铁律:必须写出试过哪些查法)。
    # 当前已实现损害为 0(窗内 t20 成熟样本 n=0),但样本一成熟就会计入 —— 现在修零代价。
    #
    # 传 None 可关掉过滤(唯一正当用途 = `group_by='source'` 做主体对照;
    # 拿它算系统先验 = 自己给自己掺水)。
    actor: Literal["system", "owner", "unknown"] | None = Field(
        "system",
        description=(
            "决策主体过滤 · **默认 'system' 只算系统侧建议** · decisions 表混装两类主体,"
            "系统先验绝不能掺进用户本人的操作 · 传 None 关闭过滤(仅 group_by='source' 对照用)"
        ),
    )


class GroupStat(BaseModel):
    """单 group 真核 stat."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    group_key: str
    sample_size: int
    #: DEC-272 · t20 已成熟的样本数(先验 = t20 胜率,分母是它不是 sample_size)
    t20_matured_n: int = 0
    t1_alpha_avg: float | None
    t5_alpha_avg: float | None
    t20_alpha_avg: float | None
    t20_win_rate: float | None
    best_t20_alpha: float | None
    worst_t20_alpha: float | None
    backfill_coverage: float
    insufficient_sample: bool = Field(
        ...,
        description=(
            "t20_matured_n < min_sample_size ⇒ True(stats 全 None · sample_size / t20_matured_n 仍出)· "
            "DEC-272 前按 sample_size(含未成熟行)判 ⇒ 300 行里 4 行成熟也照出先验"
        ),
    )


class BacktestAggregateResult(BaseModel):
    """backtest aggregator 真核 output."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    domain_filter: str
    group_by: str
    days_back: int
    total_decisions: int
    groups: list[GroupStat]
    overall: GroupStat
    # ⚠️ DEC-098 P6 task B 拆名(2026-05-31)· 防未来误用 alpha 当概率 prior · 不允许凭感觉删除
    # 旧 recommended_priors=t20_alpha_avg 误标"prior"(alpha 是超额收益 · 非概率 · 贝叶斯 prior 必须 P∈[0,1])
    # 详见 docs/decisions/DEC-099-winrate-p6-secondary-2026-05-31.md + DEC-094 §3(skill-81 用 t20_win_rate)
    winrate_priors: dict[str, float | None]  # group → t20_win_rate(概率·真贝叶斯 prior·skill-81 用)
    alpha_edges: dict[str, float | None]  # group → t20_alpha_avg(超额收益·informational·非概率)
    summary: str


# ────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────


def _confidence_bucket(c: int | None) -> str:
    """confidence → bucket str."""
    if c is None:
        return "unknown"
    if c <= 3:
        return "1-3"
    if c <= 6:
        return "4-6"
    if c <= 8:
        return "7-8"
    return "9-10"


def _group_key_for_row(row: dict[str, Any], group_by: str) -> str:
    """根据 group_by 真核 column 真核提取 key."""
    if group_by == "confidence_bucket":
        return f"confidence={_confidence_bucket(row.get('confidence'))}"
    val = row.get(group_by)
    return f"{group_by}={val if val is not None else 'null'}"


def _compute_group_stat(group_key: str, rows: list[dict[str, Any]], min_n: int) -> GroupStat:
    """计算单 group 真核 stat(t20_win_rate 方向感知 · DEC-146)。

    ⚠️ DEC-146(2026-06-21)· 治本:原「正超额一刀切」判 win 对卖侧方向盲 —— 卖出/减仓决策后
    标的跑赢被误算 win(应算 loss · 卖飞),污染 winrate_priors → skill-81 贝叶斯 prior 反向。
    win 方向走 src.db.action_semantics 单一真相(卖侧 alpha<0=win · 买侧 alpha>0=win)·
    phantom_purge/switch 无方向整行排除(对齐 winrate_strata/intel_jobs)·
    alpha 均值仍保留原始值(卖侧负=卖对 · 不翻转 · 与 winrate_strata avg_alpha 同口径)。
    """
    # 无方向(phantom_purge/switch)整行排除 · 其余按各自 win 方向计 t20_wins
    # ⚠️ DEC-173 批3 A1(ISSUE-23)· 按整行判方向(T+1 降级减仓 = action 'hold' + 目标权重下调,
    #   只看 action_type 会当多头计分 · query_decisions 的 _scalar_cols 已配套补 target_position_pct)
    directional = [(r, d) for r in rows if (d := win_direction_for_row(r)) is not None]
    n = len(directional)

    t1_vals: list[float] = []
    t5_vals: list[float] = []
    t20_vals: list[float] = []
    t20_wins = 0

    def _alpha(row: dict[str, Any], k: str) -> Any:
        # 🔴 DEC-272 ④⑤(0288):读新尺 `*_x`(开盘入场 · 市值匹配);新尺格未回填才退回旧尺(决策日收盘 · 沪深300)
        v = row.get(f"{k}_x")
        return v if v is not None else row.get(k)

    for row, direction in directional:
        if (v := _alpha(row, "t1_alpha")) is not None:
            t1_vals.append(float(v))
        if (v := _alpha(row, "t5_alpha")) is not None:
            t5_vals.append(float(v))
        if (v := _alpha(row, "t20_alpha")) is not None:
            t20_v = float(v)
            t20_vals.append(t20_v)
            if alpha_is_win(t20_v, direction):
                t20_wins += 1

    backfill = len(t20_vals) / n if n else 0.0
    # 🔴 DEC-272(2026-10-07 量尺体检):够不够格看 **t20 已成熟**的样本数 —— 先验就是 t20 胜率,
    #    未成熟行(t20_alpha 为空)一行都没贡献;旧写法按含未成熟行的 n 判,样本「够」而分子只有几行。
    insufficient = len(t20_vals) < min_n

    if insufficient:
        return GroupStat(
            group_key=group_key,
            sample_size=n,
            t20_matured_n=len(t20_vals),
            t1_alpha_avg=None,
            t5_alpha_avg=None,
            t20_alpha_avg=None,
            t20_win_rate=None,
            best_t20_alpha=None,
            worst_t20_alpha=None,
            backfill_coverage=backfill,
            insufficient_sample=True,
        )

    return GroupStat(
        group_key=group_key,
        sample_size=n,
        t20_matured_n=len(t20_vals),
        t1_alpha_avg=(sum(t1_vals) / len(t1_vals)) if t1_vals else None,
        t5_alpha_avg=(sum(t5_vals) / len(t5_vals)) if t5_vals else None,
        t20_alpha_avg=(sum(t20_vals) / len(t20_vals)) if t20_vals else None,
        t20_win_rate=(t20_wins / len(t20_vals)) if t20_vals else None,
        best_t20_alpha=max(t20_vals) if t20_vals else None,
        worst_t20_alpha=min(t20_vals) if t20_vals else None,
        backfill_coverage=backfill,
        insufficient_sample=False,
    )


# ────────────────────────────────────────────────────────────
# Main aggregate logic
# ────────────────────────────────────────────────────────────


def aggregate(input_data: AggregateInput) -> BacktestAggregateResult:
    """主入口 · query_decisions(窗内**全部**合格行 · DEC-272)+ Python group by + stats.

    🔴 DEC-272(2026-10-07 量尺体检):原写法沿用列表工具的 `limit=200` ⇒ 只聚合最近 200 行,
    `days_back=180` 名不副实(先验分母被静默截断)。现走 `query_decisions_pg(..., unlimited=True)`;
    `limit` 只是展示上限,本函数不展示逐行。
    """
    mcp_input = QueryInput(
        stock_code=None,
        symbol=None,
        domain=input_data.domain,
        action_type=None,
        include_mechanical=False,  # DEC-243:回测聚合不吃机械预裁行
        days_back=input_data.days_back,
        min_confidence=None,
        limit=200,  # 只为过校验;聚合不受它限(unlimited=True · DEC-272)
        task_id=None,  # DEC-075 NEW(2026-05-21)· 此 helper 全 task_id 聚合
        holding_horizon=None,  # DEC-128(2026-06-12)· 全轨聚合(先验底座不分轨)
        actor=input_data.actor,  # 批0 0.1(2026-08-09)· 默认 'system' · 见 AggregateInput.actor
        include_full_reasoning=False,  # DEC-154(2026-06-25)· 回测聚合用标量 · 不需大证据包
        decision_class=None,  # 2026-09-07 · 全类聚合(forecast 猜测行不是裁决,由周会另读)
        direction_key=None,  # DEC-252(2026-09-27)· 全方向聚合(先验底座不分方向)
    )
    rows = query_decisions_pg(mcp_input, unlimited=True)
    n_total = len(rows)

    # Group by
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        key = _group_key_for_row(row, input_data.group_by)
        grouped[key].append(row)

    # Per group stat
    groups = [
        _compute_group_stat(key, group_rows, input_data.min_sample_size)
        for key, group_rows in sorted(grouped.items())
    ]

    # overall 不设门(t20 成熟 ≥1 行即出)
    overall = _compute_group_stat("overall=all", rows, min_n=1)

    # DEC-098 P6 task B 拆名(防未来误用):winrate_priors(概率·真贝叶斯 prior) vs alpha_edges(超额·informational)
    # t20_win_rate ∈ [0,1] = 真基率 = 概率 → skill-81 用作贝叶斯 prior(DEC-094 §3 钦定)
    # t20_alpha_avg = 历史超额收益 ≠ 概率 → 仅 informational(预期超额)· 不当 prior
    winrate_priors: dict[str, float | None] = {g.group_key: g.t20_win_rate for g in groups}
    alpha_edges: dict[str, float | None] = {g.group_key: g.t20_alpha_avg for g in groups}

    # Summary
    backfilled_groups = [g for g in groups if not g.insufficient_sample]
    summary_parts = [
        f"窗口 {input_data.days_back} 天 · 共 {n_total} 条决策",
        f"分组 {input_data.group_by} · {len(groups)} 组 · 有效 {len(backfilled_groups)} 组",
    ]
    if overall.t20_alpha_avg is not None:
        win_pct_str = (
            f"{overall.t20_win_rate * 100:.1f}%" if overall.t20_win_rate is not None else "N/A"
        )
        summary_parts.append(
            f"overall t20 alpha {overall.t20_alpha_avg:+.2f}% · 胜率 {win_pct_str}"
        )

    return BacktestAggregateResult(
        domain_filter=input_data.domain or "all",
        group_by=input_data.group_by,
        days_back=input_data.days_back,
        total_decisions=n_total,
        groups=groups,
        overall=overall,
        winrate_priors=winrate_priors,
        alpha_edges=alpha_edges,
        summary=" · ".join(summary_parts),
    )


# ────────────────────────────────────────────────────────────
# CLI entry
# ────────────────────────────────────────────────────────────


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="DEC-067 Phase 2.2 #6 · 同类决策 t20 accuracy aggregation",
    )
    parser.add_argument(
        "--domain",
        choices=["stocks", "commodity_futures", "lh_pig"],
        default=None,
    )
    parser.add_argument(
        "--group-by",
        choices=["action_type", "domain", "confidence_bucket", "source"],
        default="action_type",
    )
    parser.add_argument("--days-back", type=int, default=180)
    parser.add_argument("--min-sample-size", type=int, default=SMALL_SAMPLE_N_EFF)
    # 批0 0.1(2026-08-09)· 默认只算系统侧 · "all" → 不过滤(仅 --group-by source 对照用)
    parser.add_argument(
        "--actor",
        choices=["system", "owner", "unknown", "all"],
        default="system",
    )
    args = parser.parse_args(argv)
    if args.actor == "all":
        args.actor = None
    return args


def main(argv: list[str] | None = None) -> int:
    """CLI · exit 0 / 1(validation) / 2(query/PG error)."""
    args = _parse_args(argv)
    try:
        input_data = AggregateInput(
            domain=args.domain,
            group_by=args.group_by,
            days_back=args.days_back,
            min_sample_size=args.min_sample_size,
            actor=args.actor,
        )
    except ValidationError as e:
        print(
            json.dumps({"error": "validation_error", "detail": str(e)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1

    try:
        result = aggregate(input_data)
    except Exception as e:  # noqa: BLE001
        print(
            json.dumps({"error": "query_error", "detail": str(e)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    logger.info(
        "aggregate group_by=%s n=%d groups=%d",
        args.group_by,
        result.total_decisions,
        len(result.groups),
    )
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
