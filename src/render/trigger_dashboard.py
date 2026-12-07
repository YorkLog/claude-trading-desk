"""触发器台账本地静态页(DEC-158 B7 · 零 LLM 零服务器零新依赖 · 红线 1/7/8 合规)

⚠️ DEC-158 钦定(2026-07-04 · 用户拍板 12/14)· 本地 HTML = 触发器指挥舱的主力兜底
(Cowork Artifact 指挥舱 B8 为正式前台 · 双保险)。

- 渲染方(现查 @2026-11-23 · `inventory/A2` §5 P33):trigger_scan(盘中每 5 分钟)/ position_guard(19:05)/
  record_decision 武装路径 —— 只写不读,读的人是用户(2026-11-23 07:19(略)· `DECISIONS.md` C5 ⇒ 留)
- 产物:var/outputs/trigger_dashboard.html(数据内嵌 + <meta refresh 60> 自刷新 ·
  用户浏览器收藏直开)
- 五区块:①今日 fired 待处置(红区)②持仓保护(现价 / 止损 / 动态保护位)③武装中 · 卖出侧的腿(止损 / 保护 / 兑现 / 上沿)
  ④武装中 · 研究票观察腿(观察档 · 买入方向 · 只提示)⑤方向健康快照(C5 接入后填充 · 当前占位)
- 🔴 DEC-338(重大修复 W7a):夜里不再武装可执行买入腿 ⇒ 武装清单按买卖方向分两栏(判法只经 `trigger_ledger.judge_leg_side`),
  可执行买入腿那一类不再有新行(还挂着的旧行只计数、不列 —— 三个扫描器都不让它到价)
- 🔴 DEC-341(派工单 F2-3 · 2026-11-27):卖出侧的腿标类别与口径(结构止损:跌破后 15 分钟没收回 / 收盘在其下 / 盘中一碰 ·
  灾难止损:盘中一碰 · 复核点:到了必答重判)—— 类别只经 `arrival_router.arrival_category`(到价行与唤醒卡同一个判法);
  生效日晚于今天的腿(当天买入的仓 · 包 C `trigger_ledger.effective_from`)单列「今天不会触发」一栏;
  到价没裁怎么办一律印 `dash_cards.UNRULED_LEG_RULE`(止损类代卖 · 复核点兜底卖三分之一)
- 纯模板字符串(零 jinja 零 CDN)· 失败不冒泡(渲染是旁路 · 绝不阻塞主 job)
"""

from __future__ import annotations

import html
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from src.core.logging import get_logger
from src.core.position_format import format_position_pct
from src.core.time_utils import now_cn
from src.db.pool import db_session
from src.feishu.dash_cards import UNRULED_LEG_RULE

logger = get_logger("rule_engine")  # 渲染归规则引擎域(0 LLM 本地产物 · 复用既有日志通道)

_OUT_PATH = Path(__file__).resolve().parents[2] / "var" / "outputs" / "trigger_dashboard.html"

# 持仓 + 最近一次带止损的决策 + MA20/60日峰值(展示参考)+ position_guard 动态保护位
# (DEC-158 C8 · 已武装 trailing 真值 · armed_by='position_guard' · 只升不降)
_HOLDINGS_SQL = """
SELECT h.account_id, h.code, COALESCE(s.name, h.name, h.code) AS name,
       -- 🔴 DEC-215 §1.3 / PLAN 6.6:`position_size` 原本只当**排序键**用(表里不显示它),
       --    但那是 raw 意图列 ⇒ 排出来的「谁仓位大」永远停在建仓当天。
       --    改由 python 侧按 `holdings.exposure_map()` 的派生真占比排序。
       h.holding_horizon, h.cost_price, h.current_price,
       d.stop_loss_trigger, d.stop_decision_at,
       q.ma20, q.peak60,
       g.guard_value, g.guard_status
FROM holdings h
LEFT JOIN stocks s ON s.code = h.code
LEFT JOIN LATERAL (
    SELECT stop_loss_trigger, created_at AS stop_decision_at FROM decisions
    WHERE stock_code = h.code AND stop_loss_trigger IS NOT NULL
    ORDER BY created_at DESC LIMIT 1
) d ON TRUE
LEFT JOIN LATERAL (
    SELECT AVG(t.close) FILTER (WHERE t.rn <= 20) AS ma20,
           MAX(t.close) FILTER (WHERE t.rn <= 60) AS peak60
    FROM (SELECT close, ROW_NUMBER() OVER (ORDER BY trade_date DESC) AS rn
          FROM daily_quotes WHERE code = h.code
          ORDER BY trade_date DESC LIMIT 60) t
) q ON TRUE
LEFT JOIN LATERAL (
    SELECT value AS guard_value, status AS guard_status FROM trigger_ledger
    WHERE code = h.code AND armed_by = 'position_guard' AND trigger_type = 'below'
      AND (status = 'armed' OR (status = 'fired' AND disposed_at IS NULL))
    ORDER BY trigger_id DESC LIMIT 1
) g ON TRUE
WHERE h.closed_at IS NULL
ORDER BY h.account_id, h.code
"""

_ARMED_SQL = """
SELECT tl.trigger_id, tl.code, COALESCE(s.name, tl.code) AS name, tl.trigger_type,
       tl.value, tl.confirm, tl.expiry, tl.action_on_fire, tl.armed_by, tl.armed_at,
       tl.tier, tl.track, tl.suggested_position_pct, tl.stop_price, tl.valid_window,
       tl.arm_side, tl.leg, tl.effective_from, tl.mechanical_checks,
       q.close AS last_close
FROM trigger_ledger tl
LEFT JOIN stocks s ON s.code = tl.code
LEFT JOIN LATERAL (
    SELECT close FROM daily_quotes WHERE code = tl.code
    ORDER BY trade_date DESC LIMIT 1
) q ON TRUE
WHERE tl.status = 'armed'
ORDER BY tl.code, tl.trigger_id
"""

_FIRED_SQL = """
SELECT tl.trigger_id, tl.code, COALESCE(s.name, tl.code) AS name, tl.trigger_type,
       tl.value, tl.confirm, tl.action_on_fire, tl.armed_by, tl.fired_at, tl.fired_price,
       tl.tier, tl.track, tl.suggested_position_pct, tl.stop_price, tl.valid_window
FROM trigger_ledger tl
LEFT JOIN stocks s ON s.code = tl.code
WHERE tl.status = 'fired' AND tl.disposed_at IS NULL
ORDER BY tl.fired_at DESC
"""

# DEC-163 批 3 · 当日情绪相位(chips 展示 · 表缺/无行 → None 不占位)
# 0162(DEC-199)· 槽过滤 + verified 偏好:原 SQL 无槽偏好,盘中会拿到 rt 粗估行(phase=NULL)
_PHASE_SQL = """
SELECT date, phase, slot FROM sentiment_phase_daily
WHERE slot IN ('intraday','verified')
ORDER BY date DESC, (slot = 'verified') DESC, computed_at DESC LIMIT 1
"""

_PHASE_CN = {"ice": "冰点", "repair": "修复", "ferment": "发酵", "climax": "高潮", "ebb": "退潮"}

_CSS = """
*{box-sizing:border-box}
body{font-family:'Microsoft YaHei','PingFang SC',sans-serif;background:#0b0f14;color:#e2e8f0;margin:0;padding:18px 26px;max-width:1500px}
h1{font-size:20px;margin:0;letter-spacing:.5px}
h2{font-size:14px;margin:0 0 10px;color:#93c5fd;letter-spacing:1px}
.meta{color:#64748b;font-size:12px;margin:4px 0 14px}
.chips{margin:10px 0 18px}
.chip{display:inline-block;background:#151d29;border:1px solid #223047;border-radius:20px;padding:5px 16px;margin-right:10px;font-size:13px;color:#cbd5e1}
.chip b{font-size:16px;margin-left:4px}
.chip.alarm{border-color:#7f1d1d;background:#1f1113}.chip.alarm b{color:#f87171}
section{background:#101722;border:1px solid #1c2736;border-radius:10px;padding:14px 18px;margin-bottom:16px}
table{border-collapse:collapse;width:100%;font-size:13px}
th{color:#64748b;text-align:left;font-weight:500;font-size:12px;padding:6px 10px;border-bottom:1px solid #223047}
td{padding:9px 10px;border-bottom:1px solid #17202e;vertical-align:middle}
tr:last-child td{border-bottom:0}tr:hover td{background:#141c29}
.big{font-size:16px;font-weight:600}.name{font-size:14px;font-weight:600}
.code{color:#64748b;font-size:12px}
.red{color:#f87171}.green{color:#34d399}.amber{color:#fbbf24}.dim{color:#64748b;font-size:12px}
.pill{display:inline-block;padding:2px 10px;border-radius:12px;font-size:12px;font-weight:600}
.pill.buy{background:#0c2a1e;color:#34d399;border:1px solid #14532d}
.pill.sell{background:#2a1414;color:#f87171;border:1px solid #7f1d1d}
.pill.event{background:#1e293b;color:#93c5fd;border:1px solid #334155}
.pill.near{background:#450a0a;color:#fecaca;border:1px solid #b91c1c}
.pill.warn{background:#3a2b0a;color:#fcd34d;border:1px solid #92400e}
.track{display:inline-block;padding:1px 8px;border-radius:4px;font-size:11px;background:#1e293b;color:#93c5fd}
.firedcard{border:1px solid #7f1d1d;background:#180e10;border-radius:8px;padding:10px 14px;margin:6px 0;font-size:13px;line-height:1.7}
.empty{color:#475569;font-size:13px;padding:6px 0}
.sub{color:#64748b;font-size:11px}
"""


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _esc(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def _pct(a: float | None, b: float | None) -> float | None:
    """(a-b)/b × 100 · 任一缺/b=0 → None."""
    if a is None or b is None or b == 0:
        return None
    return (a - b) / b * 100


def _fmt_pct(v: float | None, *, signed: bool = True) -> str:
    if v is None:
        return "—"
    sign = "+" if signed and v > 0 else ""
    return f"{sign}{v:.1f}%"


def _fetch_all(sql: str) -> list[dict[str, Any]]:
    with db_session() as conn, conn.execute(sql) as cur:
        return [dict(cast(dict, r)) for r in cur.fetchall()]


def _holdings_rows(prices: dict[str, float]) -> str:
    """持仓保护区:现价/浮盈 + 决策止损(带日期 · 陈旧警示)+ 动态参考位(MA20/峰值回撤).

    动态参考位 = 展示性参考(哲学1 不决策):止损价远低于现价或决策超 14 天 → ⚠️ 待提损
    (动态止盈机制拍板前 · 提损动作走 evening/morning manage_trigger)。
    """
    rows = _fetch_all(_HOLDINGS_SQL)
    if not rows:
        return '<div class="empty">当前无持仓</div>'
    # DEC-215 §1.3 · 排序键换成**派生真占比**(原按 raw 意图列排 ⇒ 永远停在建仓当天的次序)
    try:
        from src.db.holdings import exposure_map

        _expo = exposure_map()
        rows.sort(
            key=lambda r: (
                str(r.get("account_id") or ""),
                -float((_expo.get(str(r["code"])) or {}).get("exposure_pct") or 0.0),
            )
        )
    except Exception as e:  # noqa: BLE001 · 排序失败保持 SQL 的 code 序(不掀掉整块)
        logger.warning(f"trigger_dashboard · 持仓排序取派生占比失败 · {type(e).__name__}: {e}")
    out = [
        "<table><tr><th>标的</th><th>轨道</th><th>现价</th><th>成本 / 浮盈</th>"
        "<th>决策止损</th><th>动态保护位(C8 trailing)</th>"
        "<th>动态参考(MA20 · 峰值回撤)</th><th>状态</th></tr>"
    ]
    today = now_cn().date()
    for r in rows:
        live = prices.get(str(r["code"])) or _f(r.get("current_price"))
        cost = _f(r.get("cost_price"))
        stop = _f(r.get("stop_loss_trigger"))
        ma20 = _f(r.get("ma20"))
        peak60 = _f(r.get("peak60"))
        pnl = _pct(live, cost)
        pnl_cls = "green" if (pnl or 0) >= 0 else "red"
        # 决策止损陈旧判定:决策 >14 天 或 现价已高出止损 25%+(保护意义失效 · 待提损)
        stop_at = r.get("stop_decision_at")
        stop_days = (today - stop_at.date()).days if stop_at is not None else None
        stale = stop is not None and (
            (stop_days is not None and stop_days > 14) or (live is not None and live >= stop * 1.25)
        )
        stop_cell = "—"
        if stop is not None:
            note = f"{stop_days} 天前决策" if stop_days is not None else ""
            stop_cell = f"{stop} <span class='sub'>{note}</span>"
            if stale:
                stop_cell += " <span class='pill warn'>⚠️ 陈旧 · 待提损</span>"
        # 动态参考:MA20 + 距峰值回撤(负数=从峰回落)
        dd = _pct(live, peak60) if (live and peak60) else None
        ref_bits = []
        if ma20 is not None:
            below = live is not None and live < ma20
            ref_bits.append(
                f"MA20 {ma20:.2f}" + (" <span class='pill sell'>已跌破</span>" if below else "")
            )
        if dd is not None:
            dd_cls = "red" if dd <= -10 else ("amber" if dd <= -5 else "dim")
            ref_bits.append(f"距 60 日峰 <span class='{dd_cls}'>{_fmt_pct(dd)}</span>")
        # DEC-158 C8 · position_guard 动态保护位(真武装 trailing · 只升不降 · swing 轨)
        guard = _f(r.get("guard_value"))
        guard_status = r.get("guard_status")
        if guard is not None:
            guard_dist = _pct(live, guard) if live is not None else None
            if guard_status == "fired":
                guard_cell = f"<span class='pill sell'>🔴 已触发 {guard}</span>"
            else:
                guard_cell = (
                    f"<b>{guard}</b> <span class='dim'>距 {_fmt_pct(guard_dist)}</span> "
                    "<span class='pill buy'>🛡 已武装</span>"
                )
        else:
            hz = str(r.get("holding_horizon") or "")
            guard_cell = (
                "<span class='dim'>core 轨不适用(动态估值退出)</span>"
                if hz == "core"
                else (
                    "<span class='dim'>t1 走打板 ebb 监控</span>"
                    if hz == "t1"
                    else "<span class='dim'>待 19:05 position_guard 武装</span>"
                )
            )
        status = "🟢 持有中"
        if guard_status == "fired":
            status = "<span class='pill sell'>保护位触发 · 待处置</span>"
        elif live is not None and stop is not None and live <= stop:
            status = "<span class='pill sell'>跌破止损 · 重审</span>"
        elif stale:
            status = "<span class='pill warn'>止损待提</span>"
        out.append(
            f"<tr><td><span class='name'>{_esc(r['name'])}</span> "
            f"<span class='code'>{_esc(r['code'])} · {_esc(r['account_id'])}</span></td>"
            f"<td><span class='track'>{_esc(r.get('holding_horizon') or '—')}</span></td>"
            f"<td class='big'>{live if live is not None else '—'}</td>"
            f"<td>{cost if cost is not None else '—'} <span class='{pnl_cls}'>{_fmt_pct(pnl)}</span></td>"
            f"<td>{stop_cell}</td>"
            f"<td>{guard_cell}</td>"
            f"<td class='dim'>{' · '.join(ref_bits) or '—'}</td>"
            f"<td>{status}</td></tr>"
        )
    out.append("</table>")
    out.append(
        "<div class='sub' style='margin-top:6px'>动态保护位 = position_guard trailing"
        "(峰值-15%/MA20 取高 · 每日 19:05 只升不降 · 盘中 5 分钟盯 · DEC-158 C8 拍板17)· swing 轨专属 · "
        f"到价腿(含止损)一律先交执行官裁 · {UNRULED_LEG_RULE}(DEC-334 · DEC-341)</div>"
    )
    return "".join(out)


#: (方向, 触发类型) → (标签, 样式, 一句) —— 方向只经 `trigger_ledger.judge_leg_side`(DEC-338 · 原来 below / above 一律标成买)
#: 卖出侧再按类别细分(结构止损 / 灾难止损 / 复核点 · `leg_category`)· 认不出类别的旧腿照这张表
_SEMANTIC: dict[tuple[str, str], tuple[str, str, str]] = {
    ("sell", "below"): ("⬇ 止损 / 保护位", "sell", "跌破就交执行官裁(没裁 ⇒ 机器照腿办)"),
    ("sell", "above"): ("⬆ 兑现 / 上沿", "sell", "涨到就交执行官裁(没裁 ⇒ 机器照腿办)"),
    ("buy", "below"): ("⬇ 观察 · 回落到价", "event", "只提示 · 不是买单"),
    ("buy", "above"): ("⬆ 观察 · 点火 / 到确认位", "event", "只提示 · 不是买单"),
}
_SEMANTIC_EVENT = ("📅 事件触发", "event", "LLM 任务时点判")


def semantic_of(side: str, trigger_type: str) -> tuple[str, str, str]:
    """一条腿的语义标签(纯函数 · 按方向标 · 事件型 / 认不出的方向 ⇒ 事件标签)."""
    if str(trigger_type) == "event":
        return _SEMANTIC_EVENT
    return _SEMANTIC.get((str(side), str(trigger_type)), ("?", "event", ""))


#: 卖出侧腿的类别 → (标签, 一句)(`arrival_router.arrival_category` 的 `facts.category` · 包 C)
_CATEGORY: dict[str, tuple[str, str]] = {
    "structure_stop": (
        "⬇ 结构止损",
        "按口径到价 ⇒ 交执行官裁 · 没裁 ⇒ 照腿上写的比例代卖(没写 ⇒ 全清)",
    ),
    "disaster_stop": ("⬇ 灾难止损", "盘中一碰 ⇒ 交执行官裁 · 没裁 ⇒ 全清"),
    "review_point": (
        "⬆ 复核点",
        "到了必答重判(先重判一次 · 不是自动卖)· 没裁 ⇒ 兜底卖持仓的三分之一(一手取整 · 不足一手不卖)",
    ),
}
#: 结构止损口径(`mechanical_checks.stop_basis`)→ 三种说法(WO-F F2-3:15 分钟不收回 / 收盘 / 一碰)
_BASIS_SHORT: dict[str, str] = {
    "hold_15m": "跌破后 15 分钟没收回",
    "close": "收盘在其下",
    "intraday": "盘中一碰",
    "touch": "盘中一碰",
}


def leg_category(r: dict[str, Any]) -> tuple[str | None, str, str]:
    """一条卖出侧腿的类别(纯函数 · 判法只经 `arrival_router.arrival_category` · 到价行与唤醒卡同一个)⇒ (类别键, 标签, 一句) ·
    认不出(旧腿 · 观察档保护位)⇒ (None, 按方向的旧标签, 一句)."""
    from src.core.arrival_router import arrival_category

    try:
        facts, _lines = arrival_category(dict(r))
    except Exception:  # noqa: BLE001 · 腿上 mechanical_checks 畸形 ⇒ 当认不出(不掀整块)
        facts = {}
    cat = str(facts.get("category") or "") or None
    if cat in _CATEGORY:
        label, hint = _CATEGORY[str(cat)]
        if cat == "structure_stop":
            basis = _BASIS_SHORT.get(str(facts.get("stop_basis") or ""), "口径未声明 ⇒ 盘中一碰")
            label = f"{label} · {basis}"
        return cat, label, hint
    label, _cls, hint = semantic_of(str(r.get("_side") or "sell"), str(r.get("trigger_type") or ""))
    return None, label, hint


def not_effective_today(r: dict[str, Any], today: date) -> bool:
    """这条腿今天还没生效(生效日晚于今天 · 当天买入的仓 · 次一交易日才生效)· 生效日空 = 已生效
    (纯函数 · 判法 `trigger_ledger.effective_on`)."""
    from src.db.trigger_ledger import effective_on

    eff = r.get("effective_from")
    if eff is None or eff == "":
        return False
    return not effective_on(eff, today.isoformat())


def split_armed(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """武装中的腿按方向分栏(纯函数 · 判法只经 `trigger_ledger.judge_leg_side`):
    sell = 卖出侧的腿 · watch = 研究票观察腿(观察档买入方向)· retired_buy = 夜里武装的可执行买入腿(DEC-338 起不再武装 · 只计数不列)。"""
    from src.db.trigger_ledger import judge_leg_side

    out: dict[str, list[dict[str, Any]]] = {"sell": [], "watch": [], "retired_buy": []}
    for r in rows:
        v = judge_leg_side(dict(r))
        if v.retired_buy:
            out["retired_buy"].append({**r, "_side": "buy"})
        elif v.eval_side == "sell":
            out["sell"].append({**r, "_side": "sell"})
        else:
            out["watch"].append({**r, "_side": "buy"})
    return out


def _armed_rows(
    prices: dict[str, float],
    *,
    part: str = "sell",
    rows_in: list[dict[str, Any]] | None = None,
    today: date | None = None,
) -> str:
    """武装清单一栏(`part` ∈ sell 卖出侧〔今天生效的〕/ not_effective 卖出侧次一交易日才生效 / watch 研究票观察腿):
    按「距触发」排序 · 卖出侧按类别与口径标(`leg_category`)· 近触发红显 · `rows_in` 给了 ⇒ 不查库(一次渲染三栏共用一份)."""
    groups = split_armed(_fetch_all(_ARMED_SQL) if rows_in is None else rows_in)
    day = today or now_cn().date()
    if part in ("sell", "not_effective"):
        later = [r for r in groups["sell"] if not_effective_today(r, day)]
        groups["not_effective"] = later
        groups["sell"] = [r for r in groups["sell"] if r not in later]
    rows = groups[part]
    note = ""
    if part == "sell" and groups["retired_buy"]:
        note = (
            f"<div class='sub' style='margin-top:6px'>另有 {len(groups['retired_buy'])} 条夜里武装的可执行买入腿还挂着"
            "(DEC-338 起不再武装 · 三个扫描器都不让它到价、不求值)· 不列</div>"
        )
    if not rows:
        empty = {
            "sell": "当前没有今天生效的卖出侧腿",
            "not_effective": "没有生效日晚于今天的腿(今天没有新买入的仓 · 或都已生效)",
        }.get(part, "当前没有武装中的研究票观察腿")
        return f'<div class="empty">{empty}</div>' + note
    enriched = []
    for r in rows:
        live = prices.get(str(r["code"])) or _f(r.get("last_close"))
        value = _f(r.get("value"))
        # 距触发%:above = 还差多少涨到 · below = 还差多少跌到(绝对值越小越近)
        dist = _pct(value, live) if (value and live) else None
        enriched.append({**r, "live": live, "dist": dist})
    enriched.sort(key=lambda x: abs(x["dist"]) if x["dist"] is not None else 999.0)
    out = [
        "<table><tr><th>标的</th><th>档位</th><th>语义</th><th>触发价</th><th>现价</th>"
        "<th>距触发</th><th>执行包(仓位% · 止损 · 窗)</th>"
        "<th>确认条件(触发后人工/LLM 复核)</th><th>武装方 · 到期 · 生效日</th></tr>"
    ]
    for r in enriched:
        dist = r["dist"]
        near = dist is not None and abs(dist) <= 3
        if part in ("sell", "not_effective"):
            _cat, label, hint = leg_category(r)
            pcls = "sell"
        else:
            label, pcls, hint = semantic_of(str(r.get("_side") or ""), str(r["trigger_type"]))
        eff = r.get("effective_from")
        eff_html = (
            f"<br><span class='pill warn'>次一交易日才生效 · 生效日 {_esc(_iso_date(eff))}</span>"
            if part == "not_effective"
            else (f"<br>生效日 {_esc(_iso_date(eff))}" if eff else "<br>已生效")
        )
        dist_html = (
            f"<span class='pill near'>{_fmt_pct(dist)} 🔥</span>"
            if near
            else f"<span class='dim'>{_fmt_pct(dist)}</span>"
        )
        # DEC-163 批 3 · 武装档位 + 执行包列(executable = 到价先交执行官裁 · advisory = 只提示)
        tier = str(r.get("tier") or "advisory")
        track = str(r.get("track") or "")
        tier_html = (
            f"<span class='pill near'>⚡ executable</span>"
            f"{f'<br><span class="track">{_esc(track)}</span>' if track else ''}"
            if tier == "executable"
            else "<span class='pill event'>advisory</span>"
        )
        spp = _f(r.get("suggested_position_pct"))
        stop = _f(r.get("stop_price"))
        vw = r.get("valid_window")
        pkg_bits = []
        if spp is not None:
            pkg_bits.append(format_position_pct(spp) or "")  # 批1 1.1 · 0-1 小数口径
        if stop is not None:
            pkg_bits.append(f"止损 {stop}")
        if vw:
            pkg_bits.append(_esc(vw))
        pkg_html = " · ".join(pkg_bits) if pkg_bits else "<span class='dim'>—</span>"
        out.append(
            f"<tr><td><span class='name'>{_esc(r['name'])}</span> "
            f"<span class='code'>{_esc(r['code'])}</span></td>"
            f"<td>{tier_html}</td>"
            f"<td><span class='pill {pcls}'>{label}</span> <span class='sub'>{hint}</span></td>"
            f"<td class='big'>{_f(r.get('value')) if r.get('value') is not None else '—'}</td>"
            f"<td>{r['live'] if r['live'] is not None else '—'}</td>"
            f"<td>{dist_html}</td>"
            f"<td class='dim'>{pkg_html}</td>"
            f"<td class='dim'>{_esc((r.get('confirm') or '')[:46])}</td>"
            f"<td class='sub'>{_esc(r.get('armed_by'))}<br>至 {_esc(r.get('expiry') or '—')}{eff_html}</td></tr>"
        )
    out.append("</table>")
    return "".join(out) + note


def _fired_rows() -> str:
    """fired 待处置红区:近 3 天醒目卡片 · **按 tier 分流**(DEC-163 批 3)· 存量债折叠计数.

    executable fired = 到价已交执行官裁(作战台到价账 · 卖出侧没裁 ⇒ 机器照腿办 · DEC-334 · 这里显示执行包);
    advisory fired = 只提示(研究票观察腿开火叫醒执行官 · 处置走 manage_trigger)。
    """
    rows = _fetch_all(_FIRED_SQL)
    if not rows:
        return '<div class="empty">✅ 无 fired 待处置</div>'
    cutoff = (now_cn().date() - timedelta(days=3)).isoformat()
    recent = [r for r in rows if str(_iso_date(r.get("fired_at")))[:10] >= cutoff]
    legacy = len(rows) - len(recent)
    out = []
    for r in recent:
        tier = str(r.get("tier") or "advisory")
        head = (
            f"🔴 <span class='name'>{_esc(r['name'])}</span> "
            f"<span class='code'>{_esc(r['code'])}</span> · "
            f"<b>{_esc(r['trigger_type'])} {_f(r.get('value')) or ''}</b> 已触发 · "
            f"fired @ {str(_iso_date(r.get('fired_at')))[:16]} 价 {_f(r.get('fired_price')) or '—'} · "
            f"武装方 {_esc(r.get('armed_by'))}"
        )
        if tier == "executable":
            spp = _f(r.get("suggested_position_pct"))
            stop = _f(r.get("stop_price"))
            bits = [
                "<span class='pill near'>⚡ executable · 已交执行官裁</span>",
                f"轨 {_esc(r.get('track') or '—')}",
                f"仓位 {format_position_pct(spp) or '—'}",  # 批1 1.1 · 0-1 小数口径
                f"止损 {stop if stop is not None else '—'}",
                f"窗 {_esc(r.get('valid_window') or 'session')}",
            ]
            tail = (
                f"{' · '.join(bits)}<br><span class='dim'>到价腿(含止损)一律先交执行官裁 · "
                f"{UNRULED_LEG_RULE}(DEC-334 · DEC-341)· 到价与裁定在作战台到价账"
                f"(desk_arrival_pending · trigger_id={r['trigger_id']})</span>"
            )
        else:
            tail = (
                f"<span class='pill event'>advisory · 只提示</span> "
                f"腿上写的:{_esc(r.get('action_on_fire') or '—')}<br>"
                f"<span class='dim'>只提示、不是买单 · 研究票观察腿开火 ⇒ 叫醒执行官(research_ignition · 买不买归执行官)· "
                f"处置走 manage_trigger(trigger_id={r['trigger_id']})</span>"
            )
        out.append(f"<div class='firedcard'>{head}<br>{tail}</div>")
    if not recent:
        out.append('<div class="empty">✅ 近 3 天无新 fired</div>')
    if legacy:
        out.append(
            f"<div class='sub'>另有存量 fired 未处置 {legacy} 条(0090 回灌历史债 · "
            "16:20 升级告警 + 周度清算 · 台账 status='fired' 可查全量)</div>"
        )
    return "".join(out)


def _iso_date(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.isoformat(timespec="minutes")
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def _direction_block() -> str:
    """方向健康快照 · C5 direction_health job 接入后读其输出填充 · 当前诚实占位."""
    snap = _OUT_PATH.parent / "direction_health.json"
    if not snap.exists():
        return (
            '<div class="empty">方向健康快照待 C5 direction_health job 接入(DEC-158 Batch C)</div>'
        )
    try:
        data = json.loads(snap.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return '<div class="empty">direction_health.json 读取失败</div>'
    items = data.get("directions") or []
    if not items:
        return '<div class="empty">无 active 方向</div>'
    out = ["<table><tr><th>方向</th><th>状态</th><th>健康</th><th>备注</th></tr>"]
    for d in items:
        cls = {"ok": "green", "warn": "amber", "alert": "red"}.get(str(d.get("health")), "dim")
        out.append(
            f"<tr><td>{_esc(d.get('direction_key'))}</td><td>{_esc(d.get('rotation_status'))}</td>"
            f"<td class='{cls}'>{_esc(d.get('health'))}</td><td class='dim'>{_esc(d.get('note') or '')}</td></tr>"
        )
    out.append("</table>")
    return "".join(out)


def render_trigger_dashboard(prices: dict[str, float] | None = None) -> Path | None:
    """渲染台账页 → var/outputs/trigger_dashboard.html · 失败返 None 不冒泡(旁路纪律).

    prices:盘中 trigger_scan 已有的 live 报价(复用不重拉)· 其他渲染方传 None →
    现价用 holdings.current_price / daily_quotes 最新 close(EOD 语义 · 页面标注口径)。

    ⚠️ pytest 哨兵护栏:本机 = 生产机 · 测试库数据绝不许覆盖生产 dashboard.html
    (同 conftest push_card 护栏范式)→ 测试期直接跳过(测试直接调 _fired_rows/_armed_rows
    等内部块断言 HTML 片段 · 不落生产文件)。
    """
    import os as _os

    from src.db.db_safety import PYTEST_RUN_ENV

    if _os.environ.get(PYTEST_RUN_ENV) == "1":
        return None
    try:
        px = prices or {}
        ts = now_cn().strftime("%Y-%m-%d %H:%M:%S")
        price_note = "盘中 live(腾讯批量)" if prices else "EOD/最近收盘(daily_quotes · 非实时)"
        with (
            db_session() as conn,
            conn.execute(
                "SELECT count(*) FILTER (WHERE status='armed') AS armed, "
                "count(*) FILTER (WHERE status='fired' AND disposed_at IS NULL) AS fired, "
                "(SELECT count(*) FROM holdings WHERE closed_at IS NULL) AS holds "
                "FROM trigger_ledger"
            ) as cur,
        ):
            c = dict(cast(dict, cur.fetchone() or {}))
        fired_n = int(c.get("fired") or 0)
        fired_chip = (
            f"<span class='chip alarm'>🔴 fired 待处置<b>{fired_n}</b></span>" if fired_n else ""
        )
        # DEC-163 批 3 · 当日情绪相位 chip(缺行不占位 · 读侧降级不冒泡)
        # 🔴 **DEC-212 §1.5 / DEC-210 E-5 明令保留**(2026-09-02):相位到了这里之后**只被印出来给人看**,不参与任何计算 —— 这正是 E-5 保留的「显示与记录」那一类。
        #    指挥舱本来就只是看板(零判据),所以本处一个字没改。
        phase_chip = ""
        armed = _fetch_all(_ARMED_SQL)
        try:
            with db_session() as conn2, conn2.execute(_PHASE_SQL) as pcur:
                prow = pcur.fetchone()
            if prow is not None:
                p = dict(cast(dict, prow))
                pname = _PHASE_CN.get(str(p.get("phase")), str(p.get("phase")))
                phase_chip = (
                    f"<span class='chip'>🌡 情绪相位<b>{pname}</b>"
                    f"<span class='sub'> {p.get('date')}·{p.get('slot')}</span></span>"
                )
        except Exception:  # noqa: BLE001 · 相位 chip 旁路(0096 未迁时页面照渲)
            phase_chip = ""
        body = f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="60">
<title>触发器指挥舱 · China-Invest</title><style>{_CSS}</style></head><body>
<h1>🎯 触发器指挥舱</h1>
<div class="meta">更新 {ts}(北京)· 现价口径:{price_note} · 60 秒自刷新 · 执行官的指令在行情可成交时由机器直接记成交(同一账本),不等用户确认 · 现在是记账期:机器按指令记成交,真实下单在用户(DEC-332 · DEC-341)</div>
<div class="chips">{fired_chip}{phase_chip}<span class="chip">💼 持仓<b>{c.get("holds") or 0}</b></span>
<span class="chip">📌 武装中<b>{c.get("armed") or 0}</b></span></div>
<section><h2>🔴 FIRED 待处置(近 3 天 · executable = 已交执行官裁 · advisory = 只提示)</h2>{_fired_rows()}</section>
<section><h2>💼 持仓保护(现价 · 止损 · 动态参考)</h2>{_holdings_rows(px)}</section>
<section><h2>📌 武装中 · 卖出侧的腿 · 今天生效(结构止损 / 灾难止损 / 复核点 / 保护位 · 按距触发排序 · {_esc(UNRULED_LEG_RULE)})</h2>{_armed_rows(px, part="sell", rows_in=armed)}</section>
<section><h2>⏸ 今天不会触发 · 次一交易日才生效的腿(当天买入的仓 · 当天只出「已破结构位」读数)</h2>{_armed_rows(px, part="not_effective", rows_in=armed)}</section>
<section><h2>👀 武装中 · 研究票观察腿(观察档 · 买入方向 · 只提示 · 不是买单)</h2>{_armed_rows(px, part="watch", rows_in=armed)}</section>
<section><h2>🧭 方向健康快照</h2>{_direction_block()}</section>
</body></html>"""
        _OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        _OUT_PATH.write_text(body, encoding="utf-8")
        return _OUT_PATH
    except Exception as e:  # noqa: BLE001 · 渲染旁路 · 绝不阻塞主 job
        logger.warning(f"trigger_dashboard render failed · {type(e).__name__}: {e}")
        return None


__all__ = [
    "leg_category",
    "not_effective_today",
    "render_trigger_dashboard",
    "semantic_of",
    "split_armed",
]
