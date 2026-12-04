"""日内路径特征读侧(`intraday_bars_daily` 的消费入口 · 2026-08-11)

## 为什么读的是"路径特征"而不是原始分钟线

原始 1min 行 = 241 行/票/日 · 一年 57,840 行 ⇒ 直接给 LLM 是 token 灾难,而且**判断不需要它**。
做T 的期望值有一半住在**日内路径顺序**里(DEC-176 §6):

> 倒T = 先卖高、后买低。若当日**最低价出现在最高价之前**,这一笔当天**物理上不可能完成**。

DEC-176 首日只有 9 个样本(9 只里 8 只 low 在 high 之前),那是**示例不是证据**。
本模块把它变成**可统计的量** —— 有了 1 年日内数据,`low_before_high_pct` 是每只票都能算的真数。

🔴🔴 **而算出来的结论是:它零区分度(2026-08-11 全量实测 · 已证伪)**

244 只 × 各 60 交易日 —— 均值 **50.1%** · 标准差 **5.6pp**,而纯随机(p=0.5 · n=60)应有的
标准差是 **6.5pp** ⇒ **实测离散度比二项噪声还小 = 个票之间没有区分度,它对所有票都是 50%**。
⇒ **不存在「某票 `low_before_high_pct` 高」这回事**,因此也不存在「该票倒T 闭环概率低」这个推论
—— 那个读法**已被本模块自己的数据推翻**,DEC-176 §6 首日那个「9 只里 8 只 = 89%」是纯噪声。

它唯一活下来的价值是一条**全局结论**:「倒T 当日闭环概率 ≈ 50%,与个股无关」,
那条支持 DEC-176 的倒T 降级,已写进 DEC-177。**已撤出证据包卡面**(`evidence_pack._rhythm_block`
拒绝它并写明理由)。⚠️ **别再把它当个票级信号接回去** —— 它长得像信号,但是噪声。

## 谁写 / 谁读 / 怎么用

- 写 = `intraday_bars_archive`(16:25 当日)+ `intraday_bars_backfill`(16:40 增量补历史)
- 读 = 本模块 → MCP `query_intraday_path`
- 用 =
  ① ~~倒T 可行性(个票级)~~ **已证伪,见上**。字段仍返回,是为了让人能自己复核那条全局结论,
     **不是**给个票判读用的
  ② **正T 触发时点预期**:`low_time_median` 告诉你买入线通常几点被打到 ⇒ 07:00 战术层写预案时
     知道该等到几点,而不是全天盯 —— **这一条没有被证伪,是本模块当前的主用途**
  ③ **盘中大盘闸的原料**(DEC-176 §6.5 · 指数码同样可查)—— ⚠️ **闸未实装**,本工具只供研究

🔴 **纪律**:本工具输出**不是闸**。DEC-176 §6.5 明写「在重测出结论之前不许把它做成闸」。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.db.pool import db_session

#: 单日聚合:开/高/低/收 + 最高最低各自出现的时刻 + bar 数(完整性判据)
_SQL_PATH = """
SELECT trade_date,
       min(low)  AS day_low,
       max(high) AS day_high,
       (array_agg(bar_time ORDER BY high DESC, bar_time))[1] AS high_time,
       (array_agg(bar_time ORDER BY low  ASC,  bar_time))[1] AS low_time,
       (array_agg(open  ORDER BY bar_time))[1]      AS day_open,
       (array_agg(close ORDER BY bar_time DESC))[1] AS day_close,
       count(*) AS bars_n
FROM intraday_bars_daily
WHERE code = %(code)s AND granularity = %(gran)s
  AND trade_date BETWEEN %(start)s AND %(end)s
GROUP BY trade_date
ORDER BY trade_date DESC
LIMIT %(limit)s
"""

#: 一个交易日的完整 1min 序列应有 241 根(09:30~15:00)· 低于此视为不完整日,统计时排除
FULL_DAY_BARS = 200


def _pct(a: Any, b: Any) -> float | None:
    """(a/b - 1) * 100 · 任一为空或 b=0 返 None(不伪造 0)。"""
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if fb == 0:
        return None
    return round((fa / fb - 1.0) * 100.0, 3)


def query_intraday_path(
    code: str, days_back: int = 120, limit: int = 250, granularity: str = "1min"
) -> dict[str, Any]:
    """单码日内路径特征 + 汇总统计。

    Args:
        code: 6 位裸码(个股)**或**带后缀指数码(`000300.SH`)—— 见 intraday_bars_backfill 代码约定
    """
    end = date_type.today()
    start = end - timedelta(days=max(1, days_back))
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(
            _SQL_PATH,
            {"code": code, "gran": granularity, "start": start, "end": end, "limit": limit},
        )
        raw = [dict(r) for r in cur.fetchall()]

    rows: list[dict[str, Any]] = []
    for r in raw:
        ht, lt = r["high_time"], r["low_time"]
        complete = int(r["bars_n"]) >= FULL_DAY_BARS
        rows.append(
            {
                "trade_date": str(r["trade_date"]),
                "open": float(r["day_open"]),
                "high": float(r["day_high"]),
                "low": float(r["day_low"]),
                "close": float(r["day_close"]),
                "high_time": str(ht),
                "low_time": str(lt),
                # 🔴 核心量:最低价先出现 ⇒ 当日「先卖高再买低」的倒T 物理不可行
                "low_before_high": (lt < ht) if (ht and lt) else None,
                "range_pct": _pct(r["day_high"], r["day_low"]),
                "open_to_close_pct": _pct(r["day_close"], r["day_open"]),
                "bars_n": int(r["bars_n"]),
                "complete_day": complete,
            }
        )

    usable = [x for x in rows if x["complete_day"] and x["low_before_high"] is not None]
    n = len(usable)
    lbh = sum(1 for x in usable if x["low_before_high"])
    times = sorted(x["low_time"] for x in usable)
    summary: dict[str, Any] = {
        "days_n": len(rows),
        "usable_days_n": n,
        "low_before_high_n": lbh,
        "low_before_high_pct": round(lbh / n * 100.0, 1) if n else None,
        "low_time_median": times[n // 2] if n else None,
        "avg_range_pct": (
            round(sum(x["range_pct"] for x in usable if x["range_pct"] is not None) / n, 3)
            if n
            else None
        ),
    }
    notes = [
        "low_before_high=True ⇒ 当日最低先于最高出现 ⇒ 「先卖高后买低」的倒T 当日物理不可闭环",
        # 🔴 这条 note 必须紧跟上一条一起返回 —— 上一条是**单日事实**(对的),
        #    但读者极易把它外推成「该票该值高 ⇒ 该票倒T 难」,而那个个票级推论已被证伪。
        "⛔ 但 low_before_high_pct **零区分度**(244 只实测 50.1%±5.6pp · 噪声下限 6.5pp)"
        "⇒ 禁止拿它做个票判读 / 禁止接回卡面;只剩「全域 ≈50%,与个股无关」这一条全局结论",
        "🔴 本工具只供研究与信息面 · DEC-176 §6.5 明令「重测出结论前不许做成闸」",
        f"complete_day 判据 = bars_n ≥ {FULL_DAY_BARS}(整日 1min 应 241 根)· 不完整日不进汇总",
    ]
    if n == 0:
        notes.append(
            "⚠️ 可用样本 0 —— 该码日内历史尚未回补(观察面票由 16:40 `intraday_bars_gapfill` 增量补齐;"
            "新进候选池的票次日自动排上)"
        )
    return {
        "code": code,
        "granularity": granularity,
        "rows": rows,
        "summary": summary,
        "notes": notes,
    }
