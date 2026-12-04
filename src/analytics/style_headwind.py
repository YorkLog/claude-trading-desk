"""持仓风格逆风判定(DEC-270 ③ · 2026-10-04用户拍板(略))· 只读 · 不是闸.

## 判据

**量能轴缩量持续**(`market_game_state_daily.label_basis.volume_axis.state = '缩量持续'` · 近 20 日非增量普涨 ≥75%)
**∧ 持仓所在申万一级行业公募超配 ≥ `HEADWIND_OVERWEIGHT_X`**(`fund_sector_allocation_quarterly` 最新期 · 默认全持仓期)
⇒ 持仓法庭对该仓**必答**「现在谁是它的边际买家」+ ≥2 条读数(写进 `cycle_phase_basis`,以 `边际买家:` 开头);
答不出写 `边际买家:unknown`。**不是闸、不自动减仓**(答案决定什么归庭)。

## 为什么(并排读数,不是因果)

7 / 8 / 9 月 main 账户通信 + 电子(公募超配 N× / N×)占持仓 82% / 69% / 65%;XXXXXX 07-01 → 09-29 N
(沪深 300 同期 −12.4%)。超配倍数 10-02 才首次计算,7~9 月系统里没有这个读数;它只作用过「新买减档」与方向论点,
**从没对着已持仓问过**(讨论稿 `DISCUSSION-2026-10-04-intraday-and-style-switch.md` §2.4)。
"""

from __future__ import annotations

from typing import Any

from src.core.capital_sponsor import FUND_OVERWEIGHT_CROWD_X
from src.core.logging import get_logger

logger = get_logger("db")

#: 行业公募超配倍数线 = 拥挤读数同一条线(只印 · 不减档 · DEC-287 E-3 · 单一真相 `capital_sponsor.FUND_OVERWEIGHT_CROWD_X`)
HEADWIND_OVERWEIGHT_X = FUND_OVERWEIGHT_CROWD_X
#: 必答答案在 `cycle_phase_basis` 里的前缀
MARGINAL_BUYER_PREFIX = "边际买家"


def volume_state(conn: Any) -> dict[str, Any] | None:
    """最近一行市场级表的量能轴读数(`label_basis.volume_axis` + 日期)· 无行 / 无读数 ⇒ None."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT trade_date, label_basis->'volume_axis' AS ax FROM market_game_state_daily "
            "ORDER BY trade_date DESC LIMIT 1"
        )
        row = cur.fetchone()
    if not row:
        return None
    d, ax = (row[0], row[1]) if isinstance(row, tuple) else (row["trade_date"], row["ax"])
    if not ax:
        return None
    return {**dict(ax), "trade_date": str(d)}


def industry_overweight(conn: Any, code: str) -> dict[str, Any] | None:
    """该票申万一级行业 + 最新期公募超配倍数 · 无归属 / 无超配表 ⇒ None."""
    from src.fetch.fund_sector_allocation import latest_allocation

    with conn.cursor() as cur:
        cur.execute(
            "SELECT l1_name FROM sw_industry_member WHERE code = %s AND out_date IS NULL "
            "ORDER BY in_date DESC NULLS LAST LIMIT 1",
            (code,),
        )
        row = cur.fetchone()
    l1 = (row[0] if isinstance(row, tuple) else row["l1_name"]) if row else None
    if not l1:
        return None
    alloc = latest_allocation(conn).get(str(l1))
    if not alloc or alloc.get("overweight_x") is None:
        return {"l1_name": str(l1), "overweight_x": None}
    return {
        "l1_name": str(l1),
        "overweight_x": float(alloc["overweight_x"]),
        "end_date": alloc.get("end_date"),
        "scope": alloc.get("scope"),
    }


def headwind_for(conn: Any, code: str, *, swallow: bool = True) -> dict[str, Any] | None:
    """命中 ⇒ {l1_name, overweight_x, end_date, volume: {...}};不命中 / 读不到 ⇒ None(不施 · 读失败 warning).

    `swallow=False`:读错直接抛 —— 写口在事务里用,须包在 savepoint 里自己接(吞掉会让外层事务停在 INERROR,
    后面的 INSERT 全挂)。
    """
    try:
        vol = volume_state(conn)
        if not vol or vol.get("state") != "缩量持续":
            return None
        ow = industry_overweight(conn, code)
        if not ow or ow.get("overweight_x") is None or ow["overweight_x"] < HEADWIND_OVERWEIGHT_X:
            return None
        return {**ow, "volume": vol}
    except Exception as e:  # noqa: BLE001 · 读数缺位不施,不拦
        if not swallow:
            raise
        logger.warning(f"style_headwind · {code} 读取失败 · {type(e).__name__}: {e!s:.120}")
        return None


def headwind_line(h: dict[str, Any]) -> str:
    """证据包持仓页 / 写口回执共用的一句."""
    v = h.get("volume") or {}
    share = v.get("non_incr_share")
    since = v.get("days_since_incr")
    vol_txt = (
        f"近 {v.get('window')} 日非增量 {float(share) * 100:.0f}%"
        if share is not None
        else "样本不足"
    ) + (f" · 距最后增量普涨 {since} 日" if since is not None else "")
    return (
        f"🧭 **风格逆风必答**:量能缩量持续({vol_txt})∧ 所在行业「{h.get('l1_name')}」公募超配 "
        f"{h.get('overweight_x'):.2f}×({h.get('end_date')} · 公募没有增量只有减量)⇒ `cycle_phase_basis` 必含一条 "
        f"「{MARGINAL_BUYER_PREFIX}:<现在谁在买它 · 读数>」+ 另 ≥1 条读数(`query_game_state` buyer_20d / 被动盘 / "
        "两融 / 龙虎榜);答不出写「边际买家:unknown」· 不是闸、不自动减仓(DEC-270 ③)"
    )


__all__ = [
    "HEADWIND_OVERWEIGHT_X",
    "MARGINAL_BUYER_PREFIX",
    "headwind_for",
    "headwind_line",
    "industry_overweight",
    "volume_state",
]
