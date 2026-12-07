"""市场全景页渲染(DEC-270 ⑤)· 证据包整页 + 就绪包一行 · 纯函数(输入 = `market_panorama.latest_panorama()` 的返回)."""

from __future__ import annotations

from typing import Any

from src.fetch.market_panorama import COND_KEYS, HEALTHY_KEY, PLAYBOOKS


def _p(v: Any, nd: int = 1, *, signed: bool = False, pct: bool = True) -> str:
    """数值 → 文本;pct=True 把小数乘 100 加 %."""
    if v is None:
        return "—"
    try:
        x = float(v) * (100 if pct else 1)
    except (TypeError, ValueError):
        return "—"
    s = f"{x:+.{nd}f}" if signed else f"{x:.{nd}f}"
    return s + ("%" if pct else "")


def _pp(v: Any) -> str:
    """小数差 → 百分点(缺印 —)."""
    x = _p(v, 1, signed=True)
    return x if x == "—" else x[:-1] + "pp"


def _vol_axis(game: dict[str, Any] | None) -> str:
    ax = ((game or {}).get("label_basis") or {}).get("volume_axis") if game else None
    if not ax:
        return "量能轴 —"
    share = ax.get("non_incr_share")
    since = ax.get("days_since_incr")
    return (
        f"量能轴 **{ax.get('state') or '不判'}**(近 {ax.get('window')} 日非增量 "
        f"{_p(share, 0) if share is not None else '样本不足'}"
        + (
            f" · 距最后增量普涨 {since} 日"
            if since is not None
            else f" · 近 {ax.get('window')} 日无增量普涨"
        )
        + ")"
    )


def leader_fast_text(r: dict[str, Any]) -> str:
    """龙头接力快读数一句(DEC-270 ④ · 全景页与预裁留席行共用 · 缺印 —)."""
    prom = r.get("昨龙头晋级")
    big = r.get("高位大面数")
    d5 = r.get("最高板Δ5")
    n = r.get("龙头近5笔已成熟n")
    return (
        f"昨日龙头今日 {_p(r.get('昨龙头今日%'), 2, signed=True, pct=False)}%"
        f"({'有晋级' if prom == 1 else ('未晋级' if prom == 0 else '晋级 —')})· "
        f"昨日高位(≥3 板)今日 {_p(r.get('昨高位今日%'), 2, signed=True, pct=False)}% · "
        f"高位大面 {_p(big, 0, pct=False)} 只 · 空间板 {_p(r.get('最高板'), 0, pct=False)} 板"
        f"(5 日 {_p(d5, 0, signed=True, pct=False) if d5 is not None else '—'})· "
        f"近 {n if n else '—'} 笔龙头已成熟 5 日均 {_p(r.get('龙头近N笔已成熟%'), 2, signed=True, pct=False)}%"
    )


#: 快读数的读法(全景页与预裁页共用 · 证据见 `market_panorama` 模块头)
LEADER_FAST_CAVEAT = (
    "这几个数**不当开关**:2024-01 ~ 2025-05 它们和随后龙头 5 日收益同向,2025-05 起多处反向"
    "(龙头 5 日非重叠自相关四段 +0.26 / +0.28 / +0.04 / −0.18)—— 当作今天接力环境的事实,结合题材与消息判"
)


def panorama_page_lines(p: dict[str, Any] | None, game: dict[str, Any] | None = None) -> list[str]:
    """证据包「市场全景页」· 六轴读数 + 状态档 × 打法历史表现 · 读不到如实一行."""
    head = "## 市场全景页(DEC-270 ⑤ · 机器读数 · **不是开关** · 总仓位上限另由其中的环境档信号机械算成 · 见「🎚 环境档锚页」· DEC-283 R1)"
    if not p:
        return [
            head,
            "- —(`market_panorama_daily` 无行 · 20:01 job 未产 · 调 `query_intraday(task_id='market_panorama_daily')`)",
            "",
        ]
    r = p.get("readings") or {}
    a = p.get("analysis") or {}
    out = [
        f"{head} @{p.get('date')}",
        "> 读法:2024-01 ~ 2026-09 回测里这些读数**没有一个能稳定预测**大盘 / 大小盘 / 科技的后 20 日方向(|t| < 2)⇒ "
        "不据单个读数改方向;下表「当前档位下各打法的表现」与龙头接力快读数都是背景事实,也都不是开关 —— "
        "它们和打法的关系 2025 年起多处反向。赚钱效应日值近白噪声 —— 看 20 日均与 1 年分位。",
        f"- **量能**:全 A 成交额 {_p(r.get('成交额_亿'), 0, pct=False)} 亿 · 20/60 日 {_p(r.get('成交额20/60'), 2, pct=False)} · "
        f"1 年分位 {_p(r.get('成交额1年分位'), 0)} · {_vol_axis(game)}",
        f"- **趋势广度**:沪深300 今 {_p(r.get('沪深300_1日'), 2, signed=True)} · 20 日 {_p(r.get('沪深300_20日'), 1, signed=True)} · "
        f"距 MA60 {_p(r.get('沪深300距MA60'), 1, signed=True)} · 站上 MA20 {_p(r.get('站上MA20占比'), 0)}"
        f"(1 年分位 {_p(r.get('站上MA20占比1年分位'), 0)})· 上涨占比 {_p(r.get('上涨占比'), 0)}"
        f"(5 日均 {_p(r.get('上涨占比5日均'), 0)})· 60 日新高占比 5 日均 {_p(r.get('60日新高占比5日均'), 1)}",
        f"- **赚钱效应**:涨停 {_p(r.get('涨停家数'), 0, pct=False)} / 跌停 {_p(r.get('跌停家数'), 0, pct=False)}"
        f"(涨停 20 日均 {_p(r.get('涨停家数20日均'), 0, pct=False)})· 炸板率 {_p(r.get('炸板率'), 0)}"
        f"(20 日均 {_p(r.get('炸板率20日均'), 0)})· 昨停溢价 {_p(r.get('昨停溢价'), 2, signed=True, pct=False)}%"
        f"(20 日均 {_p(r.get('昨停溢价20日均'), 2, signed=True, pct=False)}% · 1 年分位 {_p(r.get('昨停溢价20日均1年分位'), 0)})· "
        f"最高板 {_p(r.get('最高板'), 0, pct=False)}(20 日均 {_p(r.get('最高板20日均'), 1, pct=False)})· "
        f"1→2 晋级 {_p(r.get('1→2晋级率'), 0)}(20 日均 {_p(r.get('1→2晋级率20日均'), 0)})",
        f"- **资金**:宽基 ETF 20 日净申购 {_p(r.get('宽基ETF20日净申购_亿'), 0, signed=True, pct=False)} 亿 · "
        f"融资余额 20 日 {_p(r.get('融资余额20日变化%'), 1, signed=True, pct=False)}%",
        f"- **风格**:中证2000 − 沪深300(20 日){_pp(r.get('中证2000−沪深300_20日'))} · "
        f"科技(电子 + 通信)− 沪深300(20 日){_pp(r.get('科技−沪深300_20日'))}",
        f"- **估值**:沪深300 PE 1 年分位 {_p(r.get('沪深300PE1年分位'), 0)}",
    ]
    healthy = a.get("breadth_trend_healthy")
    out.append(
        f"- **广度 / 趋势健康**:{'✅ 是' if healthy else ('❌ 否' if healthy is False else '—')}"
        f"({a.get('healthy_rule') or ''})· 环境读数,**不当开关**(下表那一行是它的档位下各打法的表现)"
    )
    out.append(f"- **龙头接力快读数**(1~5 日 · 庭前预裁留席龙头逐票同印):{leader_fast_text(r)}")
    out.append(f"  - 读法:{LEADER_FAST_CAVEAT}")
    cond = a.get("conditional") or {}
    if cond:
        rtd = next((c.get("recent_td") for c in cond.values() if c.get("recent_td")), None)
        out += [
            "",
            "**当前档位下各打法的表现**(2024-01 起 · 只用当时已知的档与已成熟的结果 · 格 = 中位 % · 胜率 % · n"
            + (f" · 每格两组:全史 / 近 {rtd} 个交易日" if rtd else "")
            + ")",
            "> 龙头这类打法的有效期以周 / 月计,全史均值会把它抹平 —— 两组方向不一致时,以近期为准、并看上面快读数。",
            "",
            "| 状态读数 | 当前档 | " + " | ".join(PLAYBOOKS) + " |",
            "|---|---|" + "---|" * len(PLAYBOOKS),
        ]
        for k in COND_KEYS:
            c = cond.get(k)
            if c is None:
                continue
            if not c.get("label"):
                out.append(f"| {k} | 样本不足 | " + " | ".join("—" for _ in PLAYBOOKS) + " |")
                continue
            cells = []
            for pb in PLAYBOOKS:
                s = (c.get("playbooks") or {}).get(pb) or {}
                rs = (c.get("recent") or {}).get(pb) if c.get("recent") is not None else None
                full = (
                    "—"
                    if not s.get("n")
                    else f"{s.get('median_pct'):+.2f} · {s.get('win_pct'):.0f} · {s.get('n')}"
                )
                if rs is None:
                    cells.append(full)
                else:
                    near = (
                        "—"
                        if not rs.get("n")
                        else f"{rs.get('median_pct'):+.2f} · {rs.get('win_pct'):.0f} · {rs.get('n')}"
                    )
                    cells.append(f"{full} / {near}")
            out.append(f"| {k} | {c['label']} | " + " | ".join(cells) + " |")
        out.append(
            "- 打法口径:"
            + " · ".join(f"`{k}` = {v}" for k, v in PLAYBOOKS.items())
            + "(一字 / 开盘封死买不进的剔除)"
        )
    out.append("")
    return out


def panorama_one_line(p: dict[str, Any] | None) -> str:
    """就绪包首屏一行(T-1 · 盘中只作底图)."""
    if not p:
        return "🧭 市场全景:—(market_panorama_daily 无行)"
    r = p.get("readings") or {}
    a = p.get("analysis") or {}
    st = a.get("states") or {}
    healthy = a.get("breadth_trend_healthy")
    return (
        f"🧭 市场全景(@{p.get('date')} · T-1 底图):沪深300 20 日 {_p(r.get('沪深300_20日'), 1, signed=True)} · "
        f"站上 MA20 {_p(r.get('站上MA20占比'), 0)} · 成交额 20/60 {_p(r.get('成交额20/60'), 2, pct=False)} · "
        f"昨停溢价 20 日均 {_p(r.get('昨停溢价20日均'), 2, signed=True, pct=False)}% · 最高板 20 日均 "
        f"{_p(r.get('最高板20日均'), 1, pct=False)} · 档位 "
        + " / ".join(f"{k}{v or '—'}" for k, v in st.items() if k != HEALTHY_KEY)
        + f" · 广度 / 趋势健康 {'✅' if healthy else ('❌' if healthy is False else '—')}"
        + f" · 龙头接力:{leader_fast_text(r)}(证据包「市场全景页」有各打法档位表现 · 都不是开关;总仓位上限看首屏「🎚 环境档」· DEC-283)"
    )


__all__ = ["LEADER_FAST_CAVEAT", "leader_fast_text", "panorama_one_line", "panorama_page_lines"]
