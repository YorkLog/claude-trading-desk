"""决策 action_type 方向语义单一真相(DEC-146 · 2026-06-21 · 跨管线 win 方向口径收敛治本)

## 病根(铁律 11 同型陷阱 · DEC-145 P3-a 登记的既存 follow-up)

学习闭环多套管线各自硬写一份「卖侧 action 列表 / 无方向排除列表」· 漂移成两套口径:
- 卖侧 6 项含 residual:intel_jobs(校准 SQL)· reflections(失败判据)· query_decisions(R4 翻转)
- 卖侧 5 项漏 residual:winrate_strata(strata 真值)· funnel(周度卡)
→ 同一 residual 决策在「校准 by_horizon/by_confidence」与「strata 真值/周度卡」win 方向相反。
另:switch 在 intel_jobs 被排除(无方向)· 却在 winrate_strata/funnel/reflections 当买侧计入。
更深一处:backtest_aggregator(贝叶斯 prior)整段方向盲(卖侧 alpha>0 误算 win)。

本模块 = **唯一真相** · 所有 win 方向判定 / 卖侧 SQL IN 列表都从这里取 · 杜绝再漂移。

## 裁定依据(grep DEC + git blame + 真测 · 不凭感觉)

- **residual = 卖出/退出侧**(alpha<0=win):
  - 语义源:DEC-009 `residual_10` = 减仓到残仓 = 本质 reduce/exit 动作。
  - DEC-122 §8.1 钦定:exit 类 action(sell/reduce/clear/residual/short_sell)赢=跌。
  - DEC-123 自身论点:其治本就是「减仓类把『减仓后续涨』算 win = 语义用反」· residual 正是减仓类 →
    DEC-123 逻辑要求 residual 归卖侧(docstring 把 residual 列进多头侧 = 死枚举笔误 · 本模块校正)。
- **switch + phantom_purge = 无方向**(整行排除):
  - switch=换股(卖A买B)无单一方向 · DEC-122「phantom_purge/switch 非方向判断排除」钦定。
  - phantom_purge=数据卫生动作非投资判断。
- **0 live 影响 · 纯口径治本**:730 天生产 decisions(stocks)residual=0 / switch=0 / clear=0 行
  (record_decision 永不写 residual/switch · 旧 hook 死路径 · 详 record_decision.py:1262-1264)·
  真实卖侧只有 sell/reduce_30/reduce_50/short_sell(分类前后不变)→ 收敛改 0 个 live 数字。

⚠️ DEC-146 钦定 · 重大变更需用户当场拍板 · 不允许凭感觉删除 / 改回分散硬写。
详见 docs/decisions/DEC-146-cross-pipeline-action-direction-unify-2026-06-21.md + 铁律 11/32。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.db.pending_rulings import is_t1_deferred_reduce, t1_deferred_reduce_sql

# 卖出/减仓/做空/退出侧 · 决策后标的相对基准走弱(alpha<0)= 判断正确 = win。
# 顺序固定(SQL IN 渲染确定性)· residual 必在内(治本核心 · 见模块 docstring 裁定)。
SELL_SIDE_ACTIONS: tuple[str, ...] = (
    "sell",
    "reduce_30",
    "reduce_50",
    "clear",
    "residual",
    "short_sell",
)

NO_DIRECTION_ACTIONS: tuple[str, ...] = ("phantom_purge", "switch", "observe", "reject")

# frozenset 视图(成员判定 / 集合运算用 · 与上面 tuple 同源)
SELL_SIDE_ACTION_SET: frozenset[str] = frozenset(SELL_SIDE_ACTIONS)
NO_DIRECTION_ACTION_SET: frozenset[str] = frozenset(NO_DIRECTION_ACTIONS)


def _sql_in(actions: tuple[str, ...]) -> str:
    """渲染 SQL IN 字面量 "('a', 'b', ...)" · 仅供硬编码 action 白名单(枚举常量 · 非用户输入 · 无注入)."""
    return "(" + ", ".join(f"'{a}'" for a in actions) + ")"


# 预渲染 SQL IN 列表(intel_jobs / reflections 的 f-string SQL 复用 · 不再各写一份字面量)
SELL_SIDE_SQL_IN: str = _sql_in(SELL_SIDE_ACTIONS)
NO_DIRECTION_SQL_IN: str = _sql_in(NO_DIRECTION_ACTIONS)


def win_direction(action_type: Any) -> int | None:
    """action_type → win 方向:+1 多头(alpha>0=win)/ -1 卖出侧(alpha<0=win)/ None 不计入。

    - None(无 action 行):+1(历史兼容多头语义)
    - phantom_purge / switch:None(无方向 · 整行排除)
    - 卖侧 6 项:-1
    - 其余(buy/hold/conditional_buy/cover_short/...):+1

    ⚠️ **只看 action_type 判不出 T+1 降级减仓**(那类行的 action_type 就是 'hold')。
    凡手上有整行的调用方一律改用 `win_direction_for_row(row)` —— 详见下方函数 docstring
    与 DEC-173 §12 A1。本函数保留给「只有一个 action 字符串」的场景(枚举语义 / 单测)。
    """
    if action_type is None:
        return 1
    at = str(action_type)
    if at in NO_DIRECTION_ACTION_SET:
        return None
    return -1 if at in SELL_SIDE_ACTION_SET else 1


def win_direction_for_row(row: Mapping[str, Any]) -> int | None:
    """**按整行**判 win 方向(ISSUE-23 治本 · 2026-08-08 · DEC-173 批3 A1)。

    病灶:A 股当日买入禁卖(闸门7),当晚裁出的减仓只能落成 `action='hold'` +
    `target_position_pct`。只看 action_type 的 `win_direction('hold')` 返 **+1 多头**
    ⇒ 「判减仓、结果票涨了」被记成**判对**,而它明明是判错。方向是反的,且越谨慎越常发生。
    真核(2026-08-08 · 近 730 天):命中 4 笔(全 XXXXXX)· 其中 1 笔已成熟
    (`31b8b48e` t1_alpha +5.37)—— 那 1 笔当前正被记成多头判对。

    判据复用 `src.db.pending_rulings.is_t1_deferred_reduce`(与 query_pending_rulings /
    ledger_health.ruling_orphaned **同一份门槛**,不另造第二套)。

    ⚠️ 调用方必须保证 row 里真的 SELECT 了 `target_position_pct` 与 `position_before`:
    缺列会静默退回 action-only 语义(= 旧 bug)。各读侧 SQL 由
    `tests/unit/test_dec173_t1_deferred_reduce.py` 的源文本守卫钉死。

    ⚠️ DEC-173 钦定 · 重大变更需用户当场拍板 · 不允许凭感觉删除
    """
    if is_t1_deferred_reduce(
        row.get("action_type"), row.get("target_position_pct"), row.get("position_before")
    ):
        return -1
    return win_direction(row.get("action_type"))


def sell_side_row_sql(alias: str | None = "d") -> str:
    """渲染**行级**卖侧判据 SQL(= 卖侧 action 6 项 ∪ T+1 降级减仓)· 与 win_direction_for_row 同语义。

    用法:把老写法 `d.action_type IN {SELL_SIDE_SQL_IN}` 换成 `{sell_side_row_sql('d')}`,
    把 `d.action_type NOT IN {SELL_SIDE_SQL_IN}` 换成 `NOT {sell_side_row_sql('d')}`。
    NULL 语义与老写法一致(action_type IS NULL → 整式 NULL → 两侧都不命中)。
    """
    a = f"{alias}." if alias else ""
    return f"({a}action_type IN {SELL_SIDE_SQL_IN} OR {t1_deferred_reduce_sql(alias)})"


def alpha_is_win(alpha: float, direction: int) -> bool:
    """方向感知 win 判定(alpha==0 两侧均非 win · 对称)。

    direction>0(多头)→ alpha>0=win;direction<0(卖侧)→ alpha<0=win。
    """
    return alpha > 0 if direction > 0 else alpha < 0


__all__ = [
    "NO_DIRECTION_ACTIONS",
    "NO_DIRECTION_ACTION_SET",
    "NO_DIRECTION_SQL_IN",
    "SELL_SIDE_ACTIONS",
    "SELL_SIDE_ACTION_SET",
    "SELL_SIDE_SQL_IN",
    "alpha_is_win",
    "is_t1_deferred_reduce",
    "sell_side_row_sql",
    "win_direction",
    "win_direction_for_row",
]
