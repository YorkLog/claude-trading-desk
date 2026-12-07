"""跨纪元 0-LLM 对照基线 · 选票 + 回填(DEC-203 第 4 步④ · 用户 2026-08-29 拍板(略))

## 这个模块存在的唯一理由

系统重构过六次(DEC-128 三轨 → DEC-163 裁决庭 → DEC-171 v4 → DEC-202/203 v6),
每一次都改了选票逻辑、闸门、信封、排序。于是**每一版的战绩只在它自己的口径下成立**,
而「**这一版比上一版好吗**」这个问题,**没有任何一条现存序列能回答**。

本模块每交易日产一条**永不改的机械基线**,只当尺子:
**不下注、不进任何闸、不喂任何判断、不产生任何 LLM 输入。**

## 🔴 「永不改」是本模块的**全部价值**,所以它被设计成不依赖任何会演进的东西

四条规则的输入只有 `daily_quotes`(价格 + 成交额)与交易日历 —— 市场事实,
不会因为我们改系统而改变。**刻意不用**:红旗门 / 闸门 18 / F0 排序 / 轨 / `realize_basis` /
概念 / 资金流 / `daily_basic_daily` / `constant_registry` 任何阈值。
理由不是保守:上面每一样在过去三个月里**都改过至少一次**,而一条会跟着系统演进的基线,
在需要它的那一刻会告诉你「两版都是它自己」——那等于没有基线。

⚠️ 改本模块的规则前请先读这一段。**要改就新增 `v2` 并两版并行,`v1` 一行不动。**

## 与 `shadow_*` 的分工(不重叠,不合并)

`shadow_nav` 跟的是**系统真实下注单** ⇒ 它应该跟着系统演进(v6 就改过执行日归属与悲观成交)。
本模块跟的是**市场本身** ⇒ 它必须不变。刻意**不复用**影子那套机制,正是因为那套会改。

## 入场口径:结构上不可能前视

D 日收盘后选票 → **D+1 开盘价**入场。D 日的收盘数据在 15:00 后才存在,而 D+1 开盘发生在
之后 ⇒ 不存在「拿明天的信息选今天」。t1/t5/t20 = 从 `entry_price` 到 D+1/D+5/D+20 收盘,
alpha = 同期沪深 300 的对应收益之差。

## 一个 job 做两件(选票 + 回填),回填走「扫所有未满」不是「只填今天」

只填当天 = 错过就是**永久**错过(`t_card_job` 已经栽过一次,`hypo_pnl_bp` 结构性恒 NULL,
连带冻住三条 `pending_work`)。本 job 每次扫全部 `t20_ret IS NULL` 的历史行,
谁的窗口到了填谁 ⇒ **任何一天漏跑都会在下一次自愈**。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 规则版本 —— 🔴 **永不改**。要改就加 `v2` 并两版并行,v1 一行不动。
BASELINE_RULE_VERSION = "v1"

#: 每条规则每日存到第几名。**刻意不是「每天选 N 只」的那个 N** ——
#: N 一旦冻进表就是永远改不了的参数,而它的合理值取决于将来拿它跟什么比。
#: 存深一点,分析时 `WHERE rank <= 10/20/50` 自己切:**存得下的东西不该变成参数**。
BASELINE_DEPTH = 50

#: alpha 基准 = 沪深 300(`benchmark_quotes` 里 2002 年起全历史 · 5,981 行)
BASELINE_BENCHMARK = "000300"

_RULES: dict[str, str] = {
    "random_seeded": "md5(code || %(td_text)s)",
    "amount_top": "amount DESC",
    "gain_top": "(close / prev_close) DESC",
    "loss_top": "(close / prev_close) ASC",
}

_PICK_SQL_TMPL = """
WITH win AS (
    SELECT code, trade_date, close, amount,
           LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
    FROM daily_quotes
    WHERE trade_date BETWEEN %(td)s - INTERVAL '15 days' AND %(td)s
), today AS (
    SELECT code, close, amount, prev_close
    FROM win
    WHERE trade_date = %(td)s
      AND amount > 0
      AND prev_close IS NOT NULL AND prev_close > 0
      AND close > 0
)
INSERT INTO baseline_picks_daily (trade_date, rule_key, rank, code, rule_version)
SELECT %(td)s, %(rule)s,
       ROW_NUMBER() OVER (ORDER BY {order_expr}, code),
       code, %(ver)s
FROM today
ORDER BY {order_expr}, code
LIMIT %(depth)s
ON CONFLICT (trade_date, rule_key, rank) DO UPDATE SET
    code = EXCLUDED.code,
    computed_at = now()
"""


def pick_baseline_for_date(conn: Any, trade_date: _dt.date) -> dict[str, int]:
    """四条规则各选 rank 1..BASELINE_DEPTH(幂等 · 重跑同结果).

    ⚠️ 过滤条件刻意只有三条(有当日行 / 有前收 / 成交额>0)。**不排除 ST、不排除次新** ——
    那些是判断,而判断会演进;ST 和次新也是真实市场的一部分,基线要量的就是真实市场。
    """
    written = 0
    per_rule: dict[str, int] = {}
    with conn.cursor() as cur:
        for rule, order_expr in _RULES.items():
            cur.execute(
                _PICK_SQL_TMPL.format(order_expr=order_expr),
                {
                    "td": trade_date,
                    "td_text": trade_date.isoformat(),
                    "rule": rule,
                    "ver": BASELINE_RULE_VERSION,
                    "depth": BASELINE_DEPTH,
                },
            )
            n = int(cur.rowcount or 0)
            per_rule[rule] = n
            written += n
    logger.info(f"baseline_pick · {trade_date} · 写 {written} 行 · {per_rule}")
    return {"written": written, **per_rule}


#: 回填:一次 SQL 把 entry_price 与三档收益/alpha 全算出来。
#:
#: 🔴 `entry_date` 用「该票在选票日之后**有行的第一天**」而不是日历次日 ——
#:    停牌/节假日自然顺延,不需要交易日历表参与(少一个依赖 = 少一处会演进的东西)。
#: 🔴 t1/t5/t20 用「entry 之后该票**第 1/5/20 个有行日**」的收盘 —— 同理。
#:    停牌股会把窗口拉长,这是有意的:基线量的是「持有 N 个交易日」而不是「N 个日历日」。
_FILL_SQL = """
WITH pending AS (
    SELECT trade_date, rule_key, rank, code
    FROM baseline_picks_daily
    WHERE t20_ret IS NULL AND rule_version = %(ver)s
), seq AS (
    SELECT p.trade_date AS pick_date, p.rule_key, p.rank, p.code,
           q.trade_date, q.open, q.close,
           ROW_NUMBER() OVER (PARTITION BY p.trade_date, p.rule_key, p.rank
                              ORDER BY q.trade_date) AS n
    FROM pending p
    JOIN daily_quotes q ON q.code = p.code AND q.trade_date > p.trade_date
), pick AS (
    SELECT pick_date, rule_key, rank,
           max(trade_date)  FILTER (WHERE n = 1)  AS entry_date,
           max(open)        FILTER (WHERE n = 1)  AS entry_price,
           max(close)       FILTER (WHERE n = 1)  AS c1,
           max(close)       FILTER (WHERE n = 5)  AS c5,
           max(close)       FILTER (WHERE n = 20) AS c20
    FROM seq WHERE n <= 20 GROUP BY 1,2,3
), bseq AS (
    SELECT p.pick_date, b.trade_date, b.open, b.close,
           ROW_NUMBER() OVER (PARTITION BY p.pick_date ORDER BY b.trade_date) AS n
    FROM (SELECT DISTINCT pick_date FROM pick) p
    JOIN benchmark_quotes b ON b.code = %(bench)s AND b.trade_date > p.pick_date
), bench AS (
    SELECT pick_date,
           max(open)  FILTER (WHERE n = 1)  AS b_entry,
           max(close) FILTER (WHERE n = 1)  AS b1,
           max(close) FILTER (WHERE n = 5)  AS b5,
           max(close) FILTER (WHERE n = 20) AS b20
    FROM bseq WHERE n <= 20 GROUP BY 1
)
UPDATE baseline_picks_daily t SET
    entry_date  = pk.entry_date,
    entry_price = pk.entry_price,
    t1_ret  = CASE WHEN pk.c1  IS NOT NULL AND pk.entry_price > 0
                   THEN (pk.c1  / pk.entry_price - 1) * 100 END,
    t5_ret  = CASE WHEN pk.c5  IS NOT NULL AND pk.entry_price > 0
                   THEN (pk.c5  / pk.entry_price - 1) * 100 END,
    t20_ret = CASE WHEN pk.c20 IS NOT NULL AND pk.entry_price > 0
                   THEN (pk.c20 / pk.entry_price - 1) * 100 END,
    t1_alpha  = CASE WHEN pk.c1  IS NOT NULL AND pk.entry_price > 0 AND bh.b1  IS NOT NULL
                     THEN (pk.c1 /pk.entry_price - 1) * 100 - (bh.b1 /bh.b_entry - 1) * 100 END,
    t5_alpha  = CASE WHEN pk.c5  IS NOT NULL AND pk.entry_price > 0 AND bh.b5  IS NOT NULL
                     THEN (pk.c5 /pk.entry_price - 1) * 100 - (bh.b5 /bh.b_entry - 1) * 100 END,
    t20_alpha = CASE WHEN pk.c20 IS NOT NULL AND pk.entry_price > 0 AND bh.b20 IS NOT NULL
                     THEN (pk.c20/pk.entry_price - 1) * 100 - (bh.b20/bh.b_entry - 1) * 100 END,
    filled_at = now()
FROM pick pk LEFT JOIN bench bh ON bh.pick_date = pk.pick_date
WHERE t.trade_date = pk.pick_date AND t.rule_key = pk.rule_key AND t.rank = pk.rank
  AND pk.entry_price IS NOT NULL
"""


def fill_baseline_returns(conn: Any) -> dict[str, int]:
    """回填所有 t20 未满的历史行(不只今天 · 漏跑自愈)."""
    with conn.cursor() as cur:
        cur.execute(_FILL_SQL, {"ver": BASELINE_RULE_VERSION, "bench": BASELINE_BENCHMARK})
        touched = int(cur.rowcount or 0)
    logger.info(f"baseline_fill · 回填 {touched} 行")
    return {"filled": touched}


@scheduled_job(
    trigger="cron",
    operation="frozen_baseline",
    trading_day_only=True,
    hour=18,
    minute=0,
    day_of_week="mon-fri",
)
def job_frozen_baseline() -> dict[str, Any]:
    """每交易日 18:00 · 跨纪元 0-LLM 对照基线(选票 + 回填 · 红线 8 纯规则零 LLM).

    排 18:00 的理由:`fetch_daily_quotes_eod` 15:30 起跑约 11 分钟 ⇒ 15:45 后当日行已落库;
    18:00 留足余量,且在 18:20 运维日报之前 ⇒ 当晚日报就能摆出读数。
    """
    td = today_cn()
    with db_session() as conn:
        picked = pick_baseline_for_date(conn, td)
        filled = fill_baseline_returns(conn)
    return {"status": "success", "trade_date": td.isoformat(), **picked, **filled}
