"""level2-book-mcp · L2 委托簿 MCP Server

⚠️ DEC-109 Phase 1e 钦定(2026-06-02)· 3 工具 stub → 真接 iFinD 盘口数据
   重大变更需用户当场拍板 · 不允许凭感觉回退
   详见 docs/decisions/DEC-109-v9-comprehensive-upgrade-blueprint-2026-06-02.md
   + docs/proposals/UPGRADE_PLAN_three_funnel_ambush_2026-06-01.md(Phase 1e)

3 业务工具(+ health_ping · make_mcp_server 自动注入):

| 工具 | 数据源(iFinD) | 用途 |
|---|---|---|
| get_order_book_5levels | real_time_quotation(THS_RQ)| 买卖十档深度(价+量)+委比/委差/量比 |
| get_large_order_tick | real_time_quotation(THS_RQ)| 大单/主动资金流方向(主买/主卖总额)|
| get_auction_cancel_rate | snap_shot(日内快照序列)| 集合竞价撤单率(9:15-9:20 委托量 delta 近似)|

⚠️ DEC-109 关键校正(L2 盘口【不采购】· 2026-06-01 iFinD 手册核实 + 2026-06-02 live 取证):
- iFinD「实时行情」已有买卖十档(价+量)+委比/委差/量比 → 此前付着 iFinD 钱却返 stub
- iFinD「日内快照」按时间窗查 ~3 秒级序列 · 覆盖 09:15-09:25 集合竞价窗口
- 撤单率 = 从竞价快照十档委托量序列 delta【近似】· 诚实标"非交易所逐笔撤单原始流"
- 逐笔委托/撤单原始流 iFinD HTTP 无(策略不需要 · 不硬造)→ get_large_order_tick 重定义为
  "大单资金流方向"(主买/主卖总额 · real_time_quotation ·用户2026-06-02 拍板)· 非逐笔成交流

降级契约(L6 黄金范式 query_intraday · DEC-109):
- 真数据 OR 真 ToolError · iFinD 报错/空窗口/停牌 → 抛 DataSourceError(wrap 转 ToolError)
- 不裸返 []/空 dict 伪装"无盘口"(载体不静默 · 买点与卖点同为机会 · 哲学 7)

DEC-101 防御:ifind_http import 放模块顶(主线程 startup · 非 worker-thread 首次 import)·
  ifind_http 仅依赖 requests(非 C 扩展重模块)· 死锁风险低 · 仍按铁律模块顶 import。

跟 Skill 80/85/86(微观结构)+ skill-27/28(big-order/liquidity)+ 5 project 配套
(endgame_strategy / intraday_postclose / premarket_intel / funnel_decision / holding / stock_analysis)。
顶级心智:Citadel 微观结构 · 徐翔 game theory。
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.fetch.ifind_http import ths_rq, ths_snap_shot
from src.mcp_servers._code_param import Code
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")

_COMPONENT = "mcp/level2-book"

# 十档 indicator 串(import 时构造一次 · DRY)
_BID_PRICE_INDS = ",".join(f"bid{i}" for i in range(1, 11))
_ASK_PRICE_INDS = ",".join(f"ask{i}" for i in range(1, 11))
_BID_SIZE_INDS = ",".join(f"bidSize{i}" for i in range(1, 11))
_ASK_SIZE_INDS = ",".join(f"askSize{i}" for i in range(1, 11))


# ────────────────────────────────────────────────────────────
# Helpers(模块级 · 纯函数 · 可单测)
# ────────────────────────────────────────────────────────────


def main_direction(fine_grained: dict[str, Any]) -> tuple[str | None, float | None]:
    """主力方向(纯函数 · `pending_work #917` · 2026-10-14):系统权威口径「超大 + 大」=
    iFinD 实时 `largeNetInflow`(特大单)+ `bigNetInflow`(大单)· 两项都缺 ⇒ (None, None) · `mainNetInflow`(同花顺净额)不用."""
    super_large_net_inflow = fine_grained.get("large_net_inflow")
    large_net_inflow = fine_grained.get("big_net_inflow")
    if super_large_net_inflow is None and large_net_inflow is None:
        return None, None
    total = (super_large_net_inflow or 0.0) + (large_net_inflow or 0.0)
    return ("buy" if total > 0 else "sell" if total < 0 else "neutral"), round(total, 2)


def _readings_main_net(code6: str) -> tuple[str | None, float | None]:
    """读数表当日最新一行的 `big_net_day`(亿 · 问财 dde大单净额 = 特大 + 大 · 每 5 分钟)→ (ts, 亿) · 读不到 (None, None)."""
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            r = conn.execute(
                "SELECT ts, big_net_day FROM intraday_readings_5min "
                "WHERE code = %s AND trade_date = %s AND big_net_day IS NOT NULL "
                "ORDER BY ts DESC LIMIT 1",
                (code6, today_cn()),
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 主力那一半缺不阻断全档那一半
        logger.warning(
            f"get_large_order_tick 应急 · 读数表读取失败 · {type(e).__name__}: {e!s:.100}"
        )
        return None, None
    if not r:
        return None, None
    row = dict(r) if not isinstance(r, tuple) else {"ts": r[0], "big_net_day": r[1]}
    v = row.get("big_net_day")
    return str(row.get("ts")), (float(v) if v is not None else None)


def large_order_tick_emergency(code: str, thscode: str, threshold_amount: float) -> dict[str, Any]:
    """行情池烧穿时的 `get_large_order_tick`(同键 · 口径如实换).

    - `direction` / 主动买卖额 = 腾讯 3 秒成交窗全档主动(`tx_tick` · 与 iFinD `activebuy_amt − activesell_amt` 同义:外盘 − 内盘)
    - `direction_main` / `main_net_two_tier` = 读数表 `big_net_day`(问财 dde大单净额 = 特大 + 大 · 系统主力口径 · ≤5 分钟旧)
    - `fine_grained` 全空:🔴 3 秒窗**分不出委托档** —— 10-15 实测 XXXXXX N 窗里 N 窗 ≥N 万,
      按窗额分档 = 全档本身(+11.3 亿),而委托分档的主力是 −19.3 亿(tushare moneyflow),方向相反 ⇒ 不出
    """
    from src.fetch import tx_tick

    code6 = thscode.split(".")[0]
    try:
        flow = tx_tick.active_flow(tx_tick.windows(thscode))
    except DataSourceError:
        raise
    except Exception as e:  # noqa: BLE001
        raise DataSourceError(
            component=_COMPONENT,
            operation="get_large_order_tick",
            root_cause=f"iFinD 行情池烧穿 · 腾讯成交窗也取不到 · {thscode} · {type(e).__name__}: {e!s:.100}",
        ) from e
    ab, asl = flow["active_buy_amount"], flow["active_sell_amount"]
    net, total = ab - asl, ab + asl
    ts, main_yi = _readings_main_net(code6)
    main_yuan = round(main_yi * 1e8, 2) if main_yi is not None else None
    return {
        "code": code,
        "thscode": thscode,
        "timestamp": flow["time"],
        "latest": flow["latest"],
        "active_buy_amount": ab,
        "active_sell_amount": asl,
        "active_net_amount": round(net, 2),
        "active_buy_ratio": round(ab / total, 4) if total > 0 else None,
        "direction": "buy" if net > 0 else "sell" if net < 0 else "neutral",
        "direction_main": (
            None
            if main_yuan is None
            else ("buy" if main_yuan > 0 else "sell" if main_yuan < 0 else "neutral")
        ),
        "main_net_two_tier": main_yuan,
        "caliber": {
            "direction": "全档主动净额 = 腾讯 3 秒成交窗 B 额 − S 额(整窗按性质归一侧 · 09:25 撮合按中性)",
            "direction_main": f"主力净额 = 读数表 big_net_day(问财 dde大单净额 = 特大 + 大 · 读数表 ts={ts})· 与 direction 相反 = 中小单与主力反向",
            "fine_grained": "空:3 秒窗分不出委托档(按窗额分档 = 全档本身 · 与委托分档方向可相反)",
        },
        "active_buy_volume": flow["active_buy_volume"],
        "active_sell_volume": flow["active_sell_volume"],
        "outer_volume": flow["active_buy_volume"],
        "inner_volume": flow["active_sell_volume"],
        "fine_grained": {
            "main_net_inflow": None,
            "large_net_inflow": None,
            "big_net_inflow": None,
            "active_buy_large_amt": None,
            "active_sell_large_amt": None,
            "active_buy_main_amt": None,
            "active_sell_main_amt": None,
        },
        "fine_grained_present": False,
        "threshold_amount_note": f"入参 threshold_amount={threshold_amount} informational(应急口不按阈值分档)",
        "data_quality_tag": tx_tick.SOURCE_TX,
        "caveat": tx_tick.CALIBER + f" · 窗数 {flow['n_windows']}",
    }


def _normalize_thscode(code: str) -> str:
    """6 位 A 股代码 → iFinD thscode(带交易所后缀)· 已带后缀则原样大写。

    6xx → .SH(沪)· 0xx/3xx → .SZ(深)· 4xx/8xx/920xxx → .BJ(北交所)。

    ⚠️ P1-10('920' 窄修 · 2026-07-19 修复批3):北交所 2025-10-09 起存量已全部切换
    920 号段 · '920' 前缀 → .BJ;900xxx(沪B)/999999 等其余 '9' 开头保持 raise
    (窄修不误伤 · iFinD L2 盘口不覆盖沪B)。
    """
    c = code.strip().upper()
    if "." in c:
        return c
    if not (len(c) == 6 and c.isdigit()):
        raise DataSourceError(
            component=_COMPONENT,
            operation="_normalize_thscode",
            root_cause=f"code {code!r} 非法 · 需 6 位 A 股代码或带交易所后缀(如 600519.SH)",
        )
    if c.startswith("920"):
        return f"{c}.BJ"
    if c[0] in ("6", "5"):  # 5 开头 = 沪市 ETF
        return f"{c}.SH"
    if c[0] in ("0", "3") or c.startswith("15"):  # 15 开头 = 深市 ETF
        return f"{c}.SZ"
    if c[0] in ("4", "8"):
        return f"{c}.BJ"
    raise DataSourceError(
        component=_COMPONENT,
        operation="_normalize_thscode",
        root_cause=f"code {code!r} 无法识别交易所(首位 {c[0]!r})",
    )


def _safe_float(value: Any) -> float | None:
    """iFinD 值 → float · NA 字符串('--')/非数值/None → None(不崩)。

    ⚠️ code-review HIGH 治本(DEC-109 Phase 1e):iFinD 非交易时段返 '--' NA 标记 ·
    `float('--')` 抛 ValueError(不被 wrap_data_source_error 捕获 · 绕过 ToolError 契约)·
    所有数值字段统一过此 helper coerce · 失败返 None(对齐 ifind_http._coerce_numeric 范式)。
    """
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _sum_levels(row: dict[str, Any], prefix: str, depth: int = 10) -> float:
    """Σ(prefix{1..depth}) · None/NA('--') 当 0 · 用于十档委托量求和。"""
    return sum(_safe_float(row.get(f"{prefix}{i}")) or 0.0 for i in range(1, depth + 1))


def _compute_cancel_from_series(rows: list[dict[str, Any]], prefix: str) -> dict[str, float]:
    """从竞价快照序列算单侧撤单 delta 近似(prefix='bidSize' or 'askSize')。

    每快照委托量 = Σ(prefix{1..10})· 遍历相邻时点 delta:
      - delta < 0(委托回落)→ 撤单量 cancel += -delta
      - delta > 0(委托新增)→ 申报增量 submit_inc += delta
    申报总量 = 首快照委托量 + Σ正向delta · cancel_rate = cancel / 申报总量。

    ⚠️ 近似口径:仅十档范围内可见委托(超十档挂单不可见)· 非交易所逐笔撤单原始流。
    """
    vols = [_sum_levels(r, prefix) for r in rows]
    if not vols:
        return {"cancel_volume": 0.0, "submit_volume": 0.0, "cancel_rate": 0.0, "peak_volume": 0.0}
    cancel = 0.0
    submit_inc = 0.0
    for prev, cur in zip(vols, vols[1:], strict=False):
        delta = cur - prev
        if delta < 0:
            cancel += -delta
        else:
            submit_inc += delta
    submit_total = vols[0] + submit_inc
    cancel_rate = cancel / submit_total if submit_total > 0 else 0.0
    return {
        "cancel_volume": round(cancel, 2),
        "submit_volume": round(submit_total, 2),
        "cancel_rate": round(cancel_rate, 4),
        "peak_volume": round(max(vols), 2),
    }


#: 委比按几档算(A 股通行口径 = 买卖五档)—— 与 iFinD 直给的 `commission_diff`(委差)同口径
COMMITTEE_DEPTH = 5


def _committee_from_levels(row: dict[str, Any], depth: int = COMMITTEE_DEPTH) -> float | None:
    """委比 = (买 depth 档量 − 卖 depth 档量) ÷ (两者之和) × 100 · 两侧全空 ⇒ None.

    🔴 #900(2026-10-13 · 下午场执行官登记 · ③ 场监控现场验算):iFinD `committee` 与同一返回体的档量对不上 ——
    13:19 同一行:002441 `commission_diff` +1701 恰 = 五档买量 − 五档卖量,五档委比 +66.7、十档 +42.8,
    而 `committee` 给 N(**符号相反**);XXXXXX 五档买卖相等(委差 0)而 `committee` N;
    XXXXXX / 601811 两者接近。⇒ `committee` 不是近端盘口的委比(疑为全簿总委买 / 总委卖 · 未核实),
    拿它生成「强势卖盘」解读会把买盘厚读成卖压(执行官 13:13 现场读到)。改为按同一返回体自算五档委比。
    """
    b = _sum_levels(row, "bidSize", depth)
    a = _sum_levels(row, "askSize", depth)
    if b + a <= 0:
        return None
    return round((b - a) / (b + a) * 100, 2)


def _interpret_imbalance(committee: Any, imbalance: float | None) -> str:
    """委比(committee · -100~100)优先 · 缺则用 imbalance(委买量/委卖量)派生买卖力道。"""
    if committee is not None:
        try:
            cv = float(committee)
        except (TypeError, ValueError):
            cv = None
        if cv is not None:
            if cv >= 20:
                return "强势买盘(委比 + 强)"
            if cv <= -20:
                return "强势卖盘(委比 - 强)"
            return "中性(委比平衡)"
    if imbalance is not None:
        if imbalance >= 1.5:
            return "强势买盘(委买量 >> 委卖量)"
        if imbalance <= 0.67:
            return "强势卖盘(委卖量 >> 委买量)"
        return "中性"
    return "数据不足"


def _interpret_cancel_rate(rate: float) -> str:
    """竞价撤单率解读 · 高 = 主力试探/虚假挂单(假买真撤)· 低 = 委托意图真实。"""
    if rate >= 0.5:
        return "高撤单率(≥50% · 主力试探/虚假挂单嫌疑 · 警惕假买真撤/假卖真买)"
    if rate >= 0.3:
        return "中等撤单率(30-50% · 部分试探)"
    if rate >= 0.1:
        return "偏低撤单率(10-30% · 较真实)"
    return "低撤单率(<10% · 委托意图真实)"


# ────────────────────────────────────────────────────────────
# Server
# ────────────────────────────────────────────────────────────


def register_level2_book_tools(server: FastMCP) -> None:

    @server.tool(
        name="get_order_book_5levels",
        description=(
            "获取个股买卖十档委托深度 · iFinD real_time_quotation 实时。"
            " code 6 位股票代码(或带交易所后缀)。"
            " 返回 dict · 字段 code/thscode/timestamp/latest/"
            " bid_levels(list · 含 level/price/volume · 最多 10 档)/ ask_levels /"
            " bid_volume_total / ask_volume_total / imbalance_ratio(委买量/委卖量 · 十档)/"
            " committee(委比 · 买卖五档按本返回体档量自算 · −100~100)/ commission_diff(委差 · iFinD · 五档买量 − 五档卖量)/"
            " committee_ifind_raw(iFinD 直给的委比 · 口径未核实 · 与同一返回体档量常对不上甚至反号 · 不作解读依据)/"
            " vol_ratio(量比)/ interpretation(按自算委比)。"
            " ⚠️ iFinD 给十档(优于原 5 档)· 收盘后返收盘静态盘口 · 停牌/空盘口抛 ToolError 不裸返。"
            " 🔴 iFinD 行情池周配额烧穿(-4302)⇒ tushare 新浪**五档**应急(`data_quality_tag`=`tushare_sina_emergency` ·"
            " 六~十档 / commission_diff / committee_ifind_raw / vol_ratio 为空 · 委比按五档自算照出)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_order_book_5levels")
    def get_order_book_5levels(code: Code) -> dict[str, Any]:
        thscode = _normalize_thscode(code)
        inds = (
            f"latest,tradeTime,{_BID_PRICE_INDS},{_ASK_PRICE_INDS},"
            f"{_BID_SIZE_INDS},{_ASK_SIZE_INDS},committee,commission_diff,vol_ratio"
        )
        from src.fetch.quote_emergency import rq_or_emergency

        # 🔴 2026-10-15 夜:行情池周配额烧穿(-4302)⇒ tushare 新浪五档应急(十档无替代 · 委差 / 量比为空)
        rows, _emergency = rq_or_emergency(lambda: ths_rq(thscode, inds), [thscode])
        if not rows:
            raise DataSourceError(
                component=_COMPONENT,
                operation="get_order_book_5levels",
                root_cause=f"iFinD 实时行情无数据 · thscode={thscode}",
            )
        r = rows[0]
        # NA('--')/None 过滤(code-review MEDIUM 治本:非数值 price 不透传伪装真盘口)
        bid_levels: list[dict[str, Any]] = []
        ask_levels: list[dict[str, Any]] = []
        for i in range(1, 11):
            bp = _safe_float(r.get(f"bid{i}"))
            if bp is not None:
                bid_levels.append(
                    {"level": i, "price": bp, "volume": _safe_float(r.get(f"bidSize{i}"))}
                )
            ap = _safe_float(r.get(f"ask{i}"))
            if ap is not None:
                ask_levels.append(
                    {"level": i, "price": ap, "volume": _safe_float(r.get(f"askSize{i}"))}
                )
        if not bid_levels and not ask_levels:
            raise DataSourceError(
                component=_COMPONENT,
                operation="get_order_book_5levels",
                root_cause=f"iFinD 实时行情十档全空 · thscode={thscode} · 停牌/非交易?",
            )
        bid_vol_total = _sum_levels(r, "bidSize")
        ask_vol_total = _sum_levels(r, "askSize")
        imbalance = (bid_vol_total / ask_vol_total) if ask_vol_total > 0 else None
        # 🔴 #900:委比自算(五档 · 同一返回体)· iFinD 原值另列、不作解读依据
        committee = _committee_from_levels(r)
        return {
            "code": code,
            "thscode": thscode,
            "timestamp": r.get("tradeTime") or r.get("time"),
            "latest": _safe_float(r.get("latest")),
            "bid_levels": bid_levels,
            "ask_levels": ask_levels,
            "bid_volume_total": bid_vol_total,
            "ask_volume_total": ask_vol_total,
            "imbalance_ratio": round(imbalance, 4) if imbalance is not None else None,
            "committee": committee,
            "committee_basis": f"买卖{COMMITTEE_DEPTH}档 · 按本返回体档量自算(与 iFinD 委差同口径)",
            "committee_ifind_raw": _safe_float(r.get("committee")),
            "commission_diff": _safe_float(r.get("commission_diff")),
            "vol_ratio": _safe_float(r.get("vol_ratio")),
            "interpretation": _interpret_imbalance(committee, imbalance),
            "data_quality_tag": str(r.get("_source") or "ifind_realtime"),
        }

    # rule:reading.active_diff_not_big_order
    @server.tool(
        name="get_large_order_tick",
        description=(
            "获取个股**主动买卖差(内外盘)** + 主力净额方向 · iFinD real_time_quotation 实时(工具名沿用 · 全档主动净额不是大单)。 code 6 位股票代码 · threshold_amount "
            "入参保留(informational · iFinD 大单按固定分档非自定义阈值)。 返回 dict · 字段 code/thscode/timestamp/latest/ "
            "active_buy_amount(主买总额)/ active_sell_amount(主卖总额)/ active_net_amount(主动净额)/ "
            "active_buy_ratio / direction(buy/sell/neutral · 🔴 只按全档主动净额)/ direction_main + main_net_two_tier(主力净额 = 特大单 + 大单 · 系统口径「超大+大」· 与 direction 相反 = 中小单与主力反向 · #917)/ caliber(五个口径说明 · large=特大单 · big=大单 · mainNetInflow 是同花顺净额只作附列)/ active_buy_volume / active_sell_volume "
            "/ outer_volume(外盘)/ inner_volume(内盘)/ fine_grained(超大单/大单细分 · best-effort)/ caveat。 ⚠️ "
            "非交易所逐笔成交流(iFinD HTTP 无逐笔)· 主买/主卖总额 = 全盘主动买卖差(含中小单 · 不是大单);要看按单笔金额分档的主力方向读 `direction_main` · 细分分档盘中实时有值。"
            " 🔴 iFinD 行情池烧穿(-4302)期间:全档主动 = 腾讯 3 秒成交窗(data_quality_tag=tx_tick_emergency)·"
            " direction_main = 读数表 big_net_day(问财 特大+大)· fine_grained 全空(3 秒窗分不出委托档)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_large_order_tick")
    def get_large_order_tick(code: Code, threshold_amount: float = 1000000.0) -> dict[str, Any]:
        thscode = _normalize_thscode(code)
        inds = (
            "latest,tradeTime,activebuy_amt,activesell_amt,activebuy_volume,activesell_volume,"
            "buyVolume,sellVolume,mainNetInflow,largeNetInflow,bigNetInflow,"
            "activeBuyLargeAmt,activeSellLargeAmt,activeBuyMainAmt,activeSellMainAmt"
        )
        from src.fetch.quote_emergency import or_emergency

        # 2026-10-15 夜:行情池烧穿(-4302)⇒ 腾讯 3 秒成交窗全档主动 + 读数表主力(问财 · 不占行情池)
        rows, emergency = or_emergency(lambda: ths_rq(thscode, inds), lambda: None)
        if emergency:
            return large_order_tick_emergency(code, thscode, threshold_amount)
        if not rows:
            raise DataSourceError(
                component=_COMPONENT,
                operation="get_large_order_tick",
                root_cause=f"iFinD 实时行情无数据 · thscode={thscode}",
            )
        r = rows[0]
        # NA('--') 安全 coerce(code-review HIGH 治本:float('--') ValueError 绕过 ToolError 契约)
        active_buy = _safe_float(r.get("activebuy_amt"))
        active_sell = _safe_float(r.get("activesell_amt"))
        if active_buy is None and active_sell is None:
            raise DataSourceError(
                component=_COMPONENT,
                operation="get_large_order_tick",
                root_cause=(
                    f"iFinD 无主动成交资金流(主买/主卖总额空或 NA)· thscode={thscode} · 停牌/非交易时段?"
                ),
            )
        ab = active_buy or 0.0
        asl = active_sell or 0.0
        net = ab - asl
        total = ab + asl
        fine_grained = {
            "main_net_inflow": _safe_float(r.get("mainNetInflow")),
            "large_net_inflow": _safe_float(r.get("largeNetInflow")),
            "big_net_inflow": _safe_float(r.get("bigNetInflow")),
            "active_buy_large_amt": _safe_float(r.get("activeBuyLargeAmt")),
            "active_sell_large_amt": _safe_float(r.get("activeSellLargeAmt")),
            "active_buy_main_amt": _safe_float(r.get("activeBuyMainAmt")),
            "active_sell_main_amt": _safe_float(r.get("activeSellMainAmt")),
        }
        return {
            "code": code,
            "thscode": thscode,
            "timestamp": r.get("tradeTime") or r.get("time"),
            "latest": _safe_float(r.get("latest")),
            "active_buy_amount": ab,
            "active_sell_amount": asl,
            "active_net_amount": round(net, 2),
            "active_buy_ratio": round(ab / total, 4) if total > 0 else None,
            "direction": "buy" if net > 0 else "sell" if net < 0 else "neutral",
            "direction_main": main_direction(fine_grained)[0],
            "main_net_two_tier": main_direction(fine_grained)[1],
            "caliber": {
                "direction": "全档主动净额(activebuy_amt − activesell_amt · 含中小单)",
                "direction_main": "主力净额 = 特大单 + 大单(largeNetInflow + bigNetInflow · 与系统主力口径「超大+大」同 · capital_flow.MAIN_NET_INFLOW_SQL)· 与 direction 相反 = 中小单与主力反向",
                "main_net_inflow": "iFinD mainNetInflow = 同花顺净额(与「超大+大」可能反号)· 只作附列,别拿它当主力",
                "large_net_inflow": "特大单净额",
                "big_net_inflow": "大单净额",
            },
            "active_buy_volume": _safe_float(r.get("activebuy_volume")),
            "active_sell_volume": _safe_float(r.get("activesell_volume")),
            "outer_volume": _safe_float(r.get("buyVolume")),
            "inner_volume": _safe_float(r.get("sellVolume")),
            "fine_grained": fine_grained,
            "fine_grained_present": any(v is not None for v in fine_grained.values()),
            "threshold_amount_note": (
                f"入参 threshold_amount={threshold_amount} informational · "
                "iFinD 大单按固定分档(特大/大/中/小单)· 非自定义金额阈值"
            ),
            "data_quality_tag": "ifind_realtime_capital_flow",
            "caveat": (
                "iFinD 实时主动成交资金流聚合(主买/主卖总额 = 全盘主动买卖差 · 内外盘 · 不是大单)· "
                "非交易所逐笔成交流(iFinD HTTP 无逐笔)· "
                "细分超大单/大单分档 fine_grained 盘中实时有值、收盘后/午休返 None"
            ),
        }

    @server.tool(
        name="get_auction_cancel_rate",
        description=(
            "获取个股 9:15-9:20 集合竞价撤单率(可撤单窗口)· iFinD snap_shot 竞价快照序列 delta 近似。 code 6 位股票代码 · date "
            "可选(ISO YYYY-MM-DD · 默认今日 · 可查历史日复盘)。 返回 dict · 字段 "
            "code/thscode/date/window/snapshot_count/ bid_cancel_rate / ask_cancel_rate / "
            "overall_cancel_rate(0-1)/ bid_cancel_volume / ask_cancel_volume / bid_peak_volume / "
            "ask_peak_volume / interpretation。 ⚠️ 近似:3 秒级快照十档委托量序列 delta · 非交易所逐笔撤单原始流 · 仅十档范围内委托可见。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_auction_cancel_rate")
    def get_auction_cancel_rate(code: Code, date: str | None = None) -> dict[str, Any]:
        thscode = _normalize_thscode(code)
        d = (date or today_cn().isoformat()).strip()
        inds = f"tradeTime,latest,{_BID_SIZE_INDS},{_ASK_SIZE_INDS},totalBuyVolume,totalSellVolume"
        # 9:15-9:20 可撤单窗口(9:20 后不可撤 · 9:25 撮合成交吸收非撤单 → 不取)
        rows = ths_snap_shot(thscode, inds, f"{d} 09:15:00", f"{d} 09:20:05")
        if not rows:
            raise DataSourceError(
                component=_COMPONENT,
                operation="get_auction_cancel_rate",
                root_cause=(
                    f"iFinD 竞价快照无数据 · thscode={thscode} date={d} · 非交易日或竞价窗口无快照?"
                ),
            )
        bid = _compute_cancel_from_series(rows, "bidSize")
        ask = _compute_cancel_from_series(rows, "askSize")
        total_cancel = bid["cancel_volume"] + ask["cancel_volume"]
        total_submit = bid["submit_volume"] + ask["submit_volume"]
        overall_rate = round(total_cancel / total_submit, 4) if total_submit > 0 else 0.0
        snapshot_count = len(rows)
        # code-review MEDIUM 治本:单快照无法算 delta · cancel_rate=0 非"真无撤单"(诚实标不足 · 不伪装正面信号)
        if snapshot_count < 2:
            interpretation = "快照数不足(<2)· 撤单率 delta 无法可靠计算 · 数据不足非真无撤单"
        else:
            interpretation = _interpret_cancel_rate(overall_rate)
        return {
            "code": code,
            "thscode": thscode,
            "date": d,
            "window": "09:15-09:20(可撤单窗口)",
            "snapshot_count": snapshot_count,
            "bid_cancel_rate": bid["cancel_rate"],
            "ask_cancel_rate": ask["cancel_rate"],
            "overall_cancel_rate": overall_rate,
            "bid_cancel_volume": bid["cancel_volume"],
            "ask_cancel_volume": ask["cancel_volume"],
            "bid_peak_volume": bid["peak_volume"],
            "ask_peak_volume": ask["peak_volume"],
            "interpretation": interpretation,
            "data_quality_tag": "ifind_snapshot_delta_approx",
            "caveat": (
                "基于 iFinD 3 秒级竞价快照十档委托量序列 delta 近似 · "
                "非交易所逐笔撤单原始流 · 仅覆盖十档范围内委托(超十档挂单不可见)· "
                "9:15-9:20 可撤单窗口(9:20 后不可撤 / 9:25 撮合成交吸收已排除)"
            ),
        }


def build_level2_book_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_level2_book_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="level2-book-mcp",
        instructions=(
            "L2 委托簿 MCP · 买卖十档深度 + 大单资金流方向 + 集合竞价撤单率。 数据源 iFinD(real_time_quotation 十档实时 + snap_shot "
            "竞价快照序列 · DEC-109 Phase 1e)。 撤单率为竞价快照十档委托量序列 delta 近似(非交易所逐笔)· 大单为主动成交资金流方向(非逐笔)。"
        ),
    )
    register_level2_book_tools(server)
    return server


__all__ = ["register_level2_book_tools", "build_level2_book_server"]
