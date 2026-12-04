"""夜里每票一行资金假设(DEC-289 P4-D / P7-5 · 2026-10-16 · W9)· 纯函数格式核.

⚠️ DEC-289 钦定(2026-10-16)· 持仓 / 清单 / 梯队前排每票必写 · 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-289-*.md

## 为什么

资金身份的信息在 5 日尺度(设计稿 §13.3:散户主导 5 日超额 −1.30% t −2.76 · 冷门 +0.55% t 3.71),而盘中验证有代价
(开盘 30 分钟内出现全天最高价的票日 53.9% · 最低价 51.7%)⇒ 夜里先把「谁在里面 · 成本在哪 · 明天卖压来自谁」写成假设,
**开盘 15 分钟按写好的读数验证**,执行官照验证结果动作(设计稿 §16-5)。没有它,换车 / 观察单转正(两样都已随 DEC-338 退役)时执行官手里没有验证读数。

格式:`{who, cost_band, pnl_pct, form, sell_pressure, verify_confirm[], verify_refute[]}`
- who:谁在里面(20 日净买方身份 + 金额)· cost_band:强手成本带(价位区间)· pnl_pct:强手浮盈(%)
- form:一致看多形态(lock / absorb / diverge / distribute / none · 与 `stock_consensus_daily.form` 同词)
- sell_pressure:明天最可能的卖压来自谁、在什么价位
- verify_confirm / verify_refute:开盘 15 分钟的确认 / 推翻读数(盘中已有的:5 分钟大单净额 · 主动大单方向 · 分时 vs 均价 · 五档承接 · 板块强度)
"""

from __future__ import annotations

import re
from typing import Any

MONEY_FORMS: frozenset[str] = frozenset({"lock", "absorb", "diverge", "distribute", "none"})
#: 一句读数最少字数(`len()` 口径)· 短于它 = 没写读数(与 PORTFOLIO_LINE_MIN_CHARS 同尺)
MONEY_TEXT_MIN_CHARS = 6

_HAS_NUM = re.compile(r"\d")


def money_hypothesis_errors(who: str, mh: Any) -> list[str]:
    """`who` = 报错前缀(如「605058」「持仓 XXXXXX」)· 返拒收原因(空 = 合格)."""
    if not isinstance(mh, dict):
        return [
            f"{who} · money_hypothesis 必填(DEC-289 P4-D · 夜里每票一行资金假设):"
            "{who, cost_band, pnl_pct, form, sell_pressure, verify_confirm[], verify_refute[]}"
        ]
    errs: list[str] = []
    for k in ("who", "cost_band", "sell_pressure"):
        v = str(mh.get(k) or "").strip()
        if len(v) < MONEY_TEXT_MIN_CHARS or not _HAS_NUM.search(v):
            errs.append(
                f"{who} · money_hypothesis.{k} 要一句带数字的读数(≥{MONEY_TEXT_MIN_CHARS} 字)· 收到 {v!r}"
            )
    p = mh.get("pnl_pct")
    if p is not None:
        try:
            float(p)
        except (TypeError, ValueError):
            errs.append(
                f"{who} · money_hypothesis.pnl_pct 要数字(强手浮盈 %;算不出写 null 并在 cost_band 说明缺什么)"
            )
    if str(mh.get("form") or "") not in MONEY_FORMS:
        errs.append(
            f"{who} · money_hypothesis.form ∈ {sorted(MONEY_FORMS)} · 收到 {mh.get('form')!r}"
        )
    for k in ("verify_confirm", "verify_refute"):
        rows = mh.get(k)
        good = [x for x in (rows or []) if isinstance(x, str) and _HAS_NUM.search(x)]
        if not isinstance(rows, list) or not good:
            errs.append(
                f"{who} · money_hypothesis.{k} 要 ≥1 条开盘 15 分钟可验证的读数(带数字或时点 · 如「09:45 前 5 分钟大单净额 > +3000 万」)"
            )
    return errs


#: 测试与说明书用的合格样例(澳弘电子 10-14 形态 · 只作格式示范 · 不是读数)
EXAMPLE: dict[str, Any] = {
    "who": "20 日净买方 = 机构 +2.1 亿 · 5 日游资 −0.3 亿",
    "cost_band": "强手成本带 58.0~61.5",
    "pnl_pct": 14.6,
    "form": "absorb",
    "sell_pressure": "67~68 是 10-13 放量套牢区 · 融资盘 5 日 +0.8 亿",
    "verify_confirm": ["09:45 前 5 分钟大单净额 > +3000 万且分时在均价上"],
    "verify_refute": ["开盘 15 分钟跌破 63.5 且主动卖大单占比 > 60%"],
}
