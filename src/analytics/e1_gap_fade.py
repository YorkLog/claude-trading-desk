"""E1 高开走弱 —— **机械读数**(`pending_work #494` · 2026-09-08 夜)

## 它为什么从「等裁定」变成「现在就上线」

`#456` 的预注册原文写着「**裁 SUPPORTED 前不上线任何腿**;裁后才进 `endgame_plan_am`
的收紧依据词表」。两条理由让这道前置门作废:

1. **§0.2 已废除「先观察 / 先检验再上线」这个前置等待**(用户 2026-09-08 拍板),
   `PLAN-2026-09-08-full-remediation` §5 **点名** `#456`「今天就解开,直接上线」;
2. 🔑 **更硬的一条(用户 2026-09-09)**:信号不上线 ⇒ 攒到的样本全是**没有它参与的决策**
   ⇒ 拿那批样本检验它,检验的是**一个它从未影响过的世界**。
   **缺数据的样本检验数据,结论恒错**(铁律 N「对谁」错配的实例)。

🔴 **完整形态就是现在这样**(DEC-301 A5 · 2026-10-22):盘中就绪包上的卖出侧读数,执行官在程序底线之内自己读(原写「线级授权内」· 线级授权已随 DEC-338 退役 · DEC-289 P8 ·
没有「收紧依据词表」这个东西了);`PREREG-2026-09-07-E1-gap-fade-v2.md` 只作判据出处留档(预注册制度 DEC-226 已取消 ·
`#456` 写的「进不进收紧依据由用户看读数拍板」随之落定为:不另设收紧闸)。原 E1 结论(`INCONCLUSIVE`)一个字不撤。

## 为什么走机械层而不是往 spec 里加词表(铁律 36.1)

`endgame_plan/SKILL.md` 当时 **7,724 字符**,规则预算触发线 **8,000** ⇒ 只剩 276 字符(预算线 2026-10-11 已取消 · DEC-279 ⑨;放机械层的理由现在是「机器算比 LLM 记可靠」)。
铁律 36.1 对这种情形给的菜单里有一条:「把新内容放进**机械层**(证据包字段 / 卡面渲染)
**零预算落地**」。而 E1 的条件**完全是机械的** ——
⇒ 它比词表更强:**不依赖 LLM 记得住**,09:55 盘中就绪包里直接摆事实(DEC-234 前是 10:25)。

## 判据(逐字取自预注册 §1 A1 · 不自行放宽)

* **人群**:持仓票 ∪ 当日 armed **卖出侧**腿的票(**不是全市场** —— 原 E1 用全市场 763 事件,
  v2 缩到「系统真在看的人群」)
* **事件**:当日**开盘涨幅 ≥ +5%** ∧ **10:00 前**某一时点**跌破开盘价**
* **每票每日首次触发一次**(不重复计)

## 🔑 §0.2 新闸三件(E1 是**否决侧** —— 这一点决定了它必须带三件)

一道错的闸如果是「放行」,你会看到亏损;**如果是「收紧」,你永远看不见那笔没被止损出局的交易**。

| # | 三件 | 落在哪 |
|:-:|---|---|
| 1 | **留痕** | 命中逐条印进 09:55 盘中就绪包(落盘)· 两个读数(gap% / 破开盘时刻)一起印,不只印结论 |
| 2 | **进 18:20 运维日报** | `ops_digest` 的 E1 行:今天几只命中、其中几只在持仓 |
| 3 | **「如果这道闸是错的会长什么样」** | **被 E1 标注的那批 t5 若系统性跑赢没被标注的那批 ⇒ 闸方向反了**(E1 说的是「高开走弱该卖」,跑赢即证伪)· 可从 `intraday_readings_5min` 历史逐日复算 |

⚠️ **它是读数不是闸**:am 槽权限是棘轮,E1 只作「取两条为据」里的一条,
**不单独成腿**、不自动收紧 —— 收紧仍由 am 槽裁并带 `reason_class='distribution'`。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

#: 预注册 §1 A1 逐字:开盘涨幅门槛(%)· **不自行放宽**
E1_GAP_PCT = 5.0
#: 「10:00 前」—— 读数表 ts 的时分上界(含 10:00 那一槽)
E1_CUTOFF_HHMM = "10:00"

_SQL = """
WITH pool AS (
    SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL
    UNION
    SELECT DISTINCT code FROM trigger_ledger
    WHERE status = 'armed' AND arm_side = 'sell'
),
r AS (
    SELECT i.code, i.ts, i.price, i.lvl_open, i.lvl_prev_close
    FROM intraday_readings_5min i
    JOIN pool p ON p.code = i.code
    WHERE i.trade_date = %(d)s
      AND i.lvl_open IS NOT NULL AND i.lvl_prev_close IS NOT NULL
      AND i.lvl_prev_close > 0
),
gapped AS (
    SELECT DISTINCT code, lvl_open, lvl_prev_close,
           (lvl_open / lvl_prev_close - 1) * 100.0 AS gap_pct
    FROM r
    WHERE (lvl_open / lvl_prev_close - 1) * 100.0 >= %(gap)s
)
SELECT g.code, g.gap_pct, g.lvl_open,
       min(r.ts) FILTER (WHERE r.price < g.lvl_open) AS first_break_ts,
       min(r.price) AS low_price
FROM gapped g
JOIN r ON r.code = g.code
WHERE to_char(r.ts AT TIME ZONE 'Asia/Shanghai', 'HH24:MI') <= %(cutoff)s
GROUP BY g.code, g.gap_pct, g.lvl_open
HAVING min(r.ts) FILTER (WHERE r.price < g.lvl_open) IS NOT NULL
ORDER BY g.gap_pct DESC
"""


def e1_hits(conn: psycopg.Connection[Any], d: date_type) -> list[dict[str, Any]]:
    """当日 E1 命中(人群 = 持仓 ∪ armed 卖腿票)· 取不到返空 list(**不造行**)。"""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL, {"d": d, "gap": E1_GAP_PCT, "cutoff": E1_CUTOFF_HHMM})
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 单源失败不拖垮就绪包
        logger.warning(f"e1_gap_fade {d} 读取失败 · {type(e).__name__}: {e!s:.120}")
        return []


def e1_lines(hits: list[dict[str, Any]], held: set[str] | None = None) -> list[str]:
    """就绪包 / 日报文案(纯函数 · 单测钉住每一格)。

    ⚠️ **空命中如实印「0 只」**,不返空 list —— 「今天没有高开走弱」与「这段没算」
    在版面上必须分得开(铁律 43.3)。
    """
    held = held or set()
    head = (
        f"## ⑦ E1 高开走弱(开盘 ≥+{E1_GAP_PCT:g}% ∧ {E1_CUTOFF_HHMM} 前破开盘 · "
        f"人群 = 持仓 ∪ armed 卖腿票 · **读数不是闸**:作「取两条为据」的一条,不单独成腿)"
    )
    if not hits:
        return [head, "(今日 0 只命中)"]
    out = [head]
    for h in hits:
        ts = str(h.get("first_break_ts") or "")[11:16]
        mark = "【持仓】" if str(h["code"]) in held else ""
        out.append(
            f"- {mark}{h['code']} · 开盘 {float(h['gap_pct']):+.2f}% "
            f"(开盘价 {float(h['lvl_open']):g})· 破开盘 {ts} · 最低 {float(h['low_price'] or 0):g}"
        )
    return out
