"""仓位百分比 → 可下单表述(批1 1.1 · 2026-08-09)· 纯函数零 IO

⚠️ 批1 钦定(2026-08-09 ·用户拍板(略))· 重大变更需当场拍板
   施工单 = docs/FIXPLAN-2026-08-09.md §1.1 · 上游 = HANDOFF §1-V1(B-2)

## 口径唯一真相:`suggested_position_pct` 是 **0-1 小数**,不是 0-100

三处权威互证(不是我推的,是逐条查出来的):
- `design_C §2.4 规则③`:「仓位金额 = suggested_position_pct × 账户权益」—— **直接相乘,无 /100**
- `record_decision.py` 字段说明:「同 **DEC-159 qty_pct 口径**」,而 DEC-159 §24 钦定
  「qty_pct 单位统一 = 权益绝对占比」,其例证 `XXXXXX trim N→N = N×N`
  —— 0.32 是 32% 不是 0.32%,**是小数**
- 生产真核 @2026-08-09:`trigger_ledger` 34 行带该字段,值域 **0.000~0.250,`>1` 的 0 行**

## 被治的病:同一个字段,两套读法并存

    _ref_shares (trigger_scan_job:872)   eq * (pct / 100.0) / price   ← 当 0-100 读 ⇒ 股数少 100 倍
    执行卡 / 仪表盘  f"{pct:.1f}%"                                     ← 当 0-100 读 ⇒ 1.8% 印成 "0.0%"
    auction_trigger:429                  f"仓位 {pct * 100:.1f}%"      ← 当小数读 ⇒ **这个是对的**

**同一份数据被两种写法消费,而正确的那个是少数派** —— 所以修法不是「把错的改对」,
是**把三处全部改成调同一个函数**:消灭「两种写法并存」本身才是治本,否则下次新增读方
仍然是掷硬币。对照组 `auction_trigger` 虽然写法正确也一并改调,理由同上。

## A 股整手规则(卡上给「可直接下单」的股数)

- 沪深主板 / 中小板 / 创业板(60/00/30 开头):买入须 **100 股整数倍**
- 科创板(688/689):买入 **200 股起**,超出部分可 1 股递增
- 北交所(43/83/87/92 开头):**100 股起**,超出部分可 1 股递增

⚠️ 向下取整不向上:卡是给人照着下单的,**宁可少买不可超预算**(超了会顶到信封上限)。
⚠️ 算不出整手数(资金不够一手)→ 返 0 并让调用方如实说「资金不足一手」,不四舍五入凑一手。

## 卖出申报规则(按比例卖 · `sell_shares` · 2026-10-11 检查优化官补)

- 零股(沪深主板 / 创业板不足 100 股的部分)**可以单独一次卖出,也可以并入整手一起卖,但不得拆分**
  (上交所官方说明:持 299 股可拆 100 + 199 或 99 + 200,不可 198 + 101)⇒ 持 N 股「卖一半 = N 股」
  是**无效委托**,券商端直接拒;按板块整手向下取整成 N 股。零股余额由「卖出剩余全部」那一腿一次卖完。
- 科创板 / 北交所:最小申报量起步后可 1 股递增(200 / 100 股起),余额不足起步量的部分一次卖出。
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "format_position_pct",
    "lot_round_shares",
    "lot_size_for",
    "position_shares",
    "render_position_line",
    "sell_lot_shares",
    "sell_shares",
]


def format_position_pct(pct: float | None, *, digits: int = 1) -> str | None:
    """0-1 小数 → 展示用百分比字符串(0.030 → "3.0%")· None → None(不臆造)."""
    if pct is None:
        return None
    return f"{float(pct) * 100:.{digits}f}%"


def lot_size_for(code: str) -> tuple[int, int]:
    """(最小买入股数, 递增步长)· A 股分板块整手规则.

    科创板 200 股起后可 1 股递增;北交所 100 股起后可 1 股递增;其余 100 股整数倍。
    """
    c = str(code or "").strip()
    if c.startswith(("688", "689")):  # 科创板
        return 200, 1
    if c.startswith(("43", "83", "87", "92")):  # 北交所
        return 100, 1
    return 100, 100  # 沪深主板 / 创业板


def position_shares(
    code: str, pct: float | None, price: float | None, equity: float | None
) -> int | None:
    """参考股数 = 权益 × pct(小数)÷ 现价,再按板块整手**向下**取整.

    返回 None = 缺任一输入(卡上退化为「% 为准 · 股数自算」· 不臆造);
    返回 0    = 资金不足一手(如实,不四舍五入凑一手)。
    """
    if pct is None or price is None or equity is None:
        return None
    if price <= 0 or equity <= 0 or pct <= 0:
        return None
    raw = equity * float(pct) / float(price)  # ⚠️ 直接相乘 · 无 /100(design_C §2.4 规则③)
    lot_min, step = lot_size_for(code)
    if raw < lot_min:
        return 0
    return lot_min + int((raw - lot_min) // step) * step


def sell_lot_shares(code: str, raw: float, held: float, *, under_lot: str = "min_lot") -> int:
    """卖出股数按板别最小申报单位取整的**唯一函数**(纯函数 · 派工单 C 组 C4.3:卡面量行 · 机器代卖 · 腿武装同调).

    - `raw` = 想卖的股数(可带小数 · 先按 6 位小数规整,1,100 × 1/3 这类浮点误差不再少卖一手)· `held` = 现持;
    - `raw ≥ held` ⇒ 卖完(零股随整仓一次卖);
    - 沪深主板 / 创业板:整百向下取整;科创板 / 北交所:1 股递增,向下取整到整数股;
    - 取整后不足最小申报量:`under_lot='min_lot'` ⇒ 卖最小申报量(现持更少 ⇒ 一次卖完)· `under_lot='none'` ⇒ 0(不足一手不卖)。
    现持 ≤0 或 `raw` ≤0 ⇒ 0。
    """
    held_i = int(held or 0)
    if held_i <= 0 or raw is None or float(raw) <= 0:
        return 0
    r = round(float(raw), 6)
    if r >= held_i:
        return held_i
    lot_min, step = lot_size_for(code)
    q = int(r) if step == 1 else int(r // step) * step
    if q < lot_min:
        if under_lot == "none":
            return 0
        q = min(held_i, lot_min)
    return min(q, held_i)


def lot_round_shares(code: str, shares: Any) -> tuple[int, str | None]:
    """腿 / 剧本上写的卖出股数按板别最小申报单位**向下**取整(纯函数 · #1307 / #1333 · 武装时核整手)→ (整手股数, 留痕一句 | None).

    已是整手 ⇒ (原数, None);非整手 ⇒ (向下取整后的数, 「N 股非整手(100 股整数倍)⇒ 按 N 股挂」)。
    不足一手 / 股数读不出 / ≤0 ⇒ (0, 说明)。
    """
    try:
        s = float(shares)
    except (TypeError, ValueError):
        return 0, f"股数读不出({shares!r})"
    if s <= 0:
        return 0, f"股数 {shares} ≤ 0"
    lot_min, step = lot_size_for(code)
    si = int(round(s, 6))
    q = si if step == 1 else (si // step) * step
    if q < lot_min:
        return 0, f"{si:,} 股不足最小申报量 {lot_min} 股"
    if q == si and abs(s - si) < 1e-6:
        return si, None
    unit = f"{step} 股整数倍" if step > 1 else f"≥{lot_min} 股、1 股递增"
    return q, f"{s:,.0f} 股非整手({unit})⇒ 按 {q:,} 股挂"


def sell_shares(code: str, held: float, frac: float) -> int:
    """按比例卖出时卡上该印的**可申报股数** · 现持 × 比例按板块卖出申报规则向下取整.

    - 沪深主板 / 创业板:整百向下取整(零股不得拆分卖出 · 见模块头);
    - 科创板 / 北交所:1 股递增,向下取整到整数股;
    - 取整后不足最小申报量 ⇒ 卖最小申报量(现持更少 ⇒ 只能一次卖完全部)。
    现持 ≤0 ⇒ 0。比例按 0-1 小数读。取整经 `sell_lot_shares`(与代卖同一个函数 · 派工单 C 组 C4.3)。
    """
    held_i = int(held or 0)
    if held_i <= 0 or frac <= 0:
        return 0
    return sell_lot_shares(code, held_i * float(frac), held_i, under_lot="min_lot")


def render_position_line(
    code: str, pct: float | None, price: float | None, equity: float | None
) -> str:
    """执行卡/仪表盘的仓位行 —— 三处读方共用这一份,禁止各自拼字符串.

    形如:`仓位 3.0%(≈N 股 · 11 手 · 参考 · 按最新价折算)`
    """
    pct_s = format_position_pct(pct)
    if pct_s is None:
        return "仓位:武装未写(见依据)"
    shares = position_shares(code, pct, price, equity)
    if shares is None:
        return f"仓位 {pct_s}(权益/现价未取到 · 股数 = %×权益÷现价 自算)"
    lot_min, _ = lot_size_for(code)
    if shares == 0:
        return f"仓位 {pct_s}(⚠️ 折算不足最小买入量 {lot_min} 股 · 该档位买不进)"
    # ⚠️ A 股惯例 **1 手恒 = 100 股**(科创板 200 股起 = 2 手起,不是「1 手 = 200 股」)。
    #   用板块最小量当手基会把 688 的 N 股印成「5.83 手」—— 下单框里没有这个单位。
    lots = shares / 100
    lot_s = f"{lots:.0f} 手" if float(lots).is_integer() else f"{lots:.2f} 手"
    return f"仓位 {pct_s}(≈{shares:,} 股 · {lot_s} · 参考 · 按最新价折算)"
