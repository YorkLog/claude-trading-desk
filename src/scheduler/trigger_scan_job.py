"""DEC-128 A4/N6 · 盘中 armed_triggers 触发扫描(纯 SQL+行情 · 0 LLM · 哲学 3)

治什么(2026-06-11 实证 · 施工单 N6):某股 add 触发条件(竞价无大卖压/超大单≥N万/
放量破84.29)被 evening→morning→endgame→次日 evening 连续 3-4 个任务各自人肉重新推导一遍
"未触发"。治本 = 触发条件一次落 `trigger_ledger`(权威台账 · `candidate_pool.armed_triggers` 只是 `sync_mirror` 镜像 · DEC-158 B6;写方 = 夜庭 `record_trade_plan` / 盘中执行官 / 各 armer · 原 evening / r1_leader 已退役)·
本 job 盘中每 5 分钟纯机器扫描匹配 · 触发即时飞书 C 类机会卡(分钟级响应 · 不等任务时点)。

## 设计(PD6 ·用户授权预决)

- 频率:5 分钟(09:30-11:30 / 13:00-15:00 · 时段外 early-return)· 批量报价单次 ≤50 codes
- 报价源:iFinD 实时行情 `ths_rq`(`src/fetch/ifind_realtime.py` · DEC-230 单一主源 · 按字段名取不按下标)
- 匹配语义:type='above' → last_price >= value;type='below' → last_price <= value;
  type='event' → 跳过(事件类触发是 LLM 域 · 留给任务时点判)
- 过期:expiry < today → 跳过(不清除 · 周度 weekly_review armed 对账统一处置)
- 已触发:fired_at 非空 → 跳过(一次性触发 · 防重复推卡)
- 触发动作:① 飞书 C 类机会卡(_safe_send · 1h 同 key 节流防同股重复)② 写 intraday_analysis
  (task_id='trigger_scan' · category='anomaly' · 728af1e 修:'opportunity' 不在
  ck_intraday_category 12 值 CHECK 内 · evening/endgame 经 query_intraday 按 task_id 读)
  ③ 标记 fired_at 写回 candidate_pool
- 红线 7/8:0 LLM 0 API · 纯行情比对;红线 9:触发即推不静默;哲学 1:卡片是提醒 · 决策仍用户

⚠️ DEC-128 钦定(2026-06-12 ·用户拍板施工单 §9 + PD6)
详见 docs/decisions/DEC-128-three-track-ev-machine-2026-06-12.md

🪦 **可执行买入腿已退场(W5j · 2026-11-23 · 重大修复「夜里不再出买单」)**:三档扫描面先筛掉 executable 买腿
(`_is_executable_buy_leg` · 文案显式判买才算)—— 它们不再到价、不再出执行卡 / 复核卡;「到过未触发」卡与
执行卡 / 复核卡的买入行(入场带 / 重算资格 / RR / 现金 / 流动性 / 已持对目标)一并删。`open_hold` / `above_target_hold` /
`band_hold` 三种买入侧按住态**保留**:它们从 2026-10-04 起就也管观察档买入腿,删了观察档买入腿行为会变。`exec_only` 与 `auction` 两档的扫描面只剩可执行卖出腿。**留**:卖出侧全部(收盘口径止损闸 ·
浮盈保护刷新 · 清仓收口 · 保护位退让型再到价 · 卖出执行卡 / 复核卡);买入方向的研究票观察腿(观察档)照旧 5 分钟档开火、
照旧推信息卡(`_push_advisory_info_card` 与 `_dispatch_fired` 的分流结构未动)。
"""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from src.core.exec_card import (
    BOARD_INDEX,
    cycle_lines_for_decision,
    render_board_distance_line,
    render_entry_below_stop_line,
    render_gap_open_above_line,
    render_market_context_line,
    render_order_limit_line,
    render_protective_gap_line,
    render_ref_line,
    render_window_line,
)
from src.core.logging import get_logger
from src.core.position_format import sell_shares
from src.core.time_utils import _CN_TZ, injected_clock, now_cn, today_cn
from src.db.pool import db_session
from src.fetch.intraday_readings import (  # DEC-218 ⑧-4 · 读数腿词表单一真相
    READING_METRICS as _READING_METRICS,
)
from src.fetch.news_attribution import attribute_negative  # DEC-223 · 句级利空归因
from src.fetch.plan_card_blocks import render_trigger_condition  # 条件怎么念 · 单一真相
from src.scheduler.registry import scheduled_job

logger = get_logger("rule_engine")

# 盘中连续竞价时段(同 intraday_jobs 口径 · 午休不扫)
_MORNING = (time(9, 30), time(11, 30))
_AFTERNOON = (time(13, 0), time(15, 0))


def _is_continuous_trading(now: datetime) -> bool:
    """连续竞价判断 · 午休/盘外返 False(job 内 early return · 不在 cron 表达式做)"""
    t = now.time()
    return (_MORNING[0] <= t <= _MORNING[1]) or (_AFTERNOON[0] <= t <= _AFTERNOON[1])


#: 竞价结果窗:09:25 撮合完成 → 09:30 连续竞价开始之间,实时现价 = 撮合价(DEC-225 · 竞价价也算到价)
_AUCTION_RESULT = (time(9, 25, 30), time(9, 29, 59))


def _is_auction_result_window(now: datetime) -> bool:
    """09:25:30–09:29:59 · 竞价撮合价已定、连续竞价未开 —— executable 腿按撮合价核一次到价."""
    t = now.time()
    return _AUCTION_RESULT[0] <= t <= _AUCTION_RESULT[1]


#: DEC-225 · executable 腿 1 分钟扫的分钟表 = 全部分钟 **减去** `*/5`(与 5 分钟主扫错开,不同 job 不并发同一腿)
_EXEC_1MIN_MINUTES = ",".join(f"{b}-{b + 3}" for b in range(1, 60, 5))  # 1-4,6-9,…,56-59


def _fetch_last_prices(codes: list[str]) -> dict[str, float]:
    """iFinD 批量现价(DEC-230)· 返 {code: last_price}.

    整批失败 / 缺价的码 ⇒ 不在结果里(诚实降级 · 缺价的 trigger 本轮不判 · 下轮 5 分钟后重试);
    不降级到任何别的源(DEC-230 原则 2)。
    """
    if not codes:
        return {}
    from src.fetch.ifind_realtime import last_prices

    try:
        return last_prices(codes)
    except Exception as e:  # noqa: BLE001 · 取价失败本轮不判(扳机 5 分钟后重扫)
        logger.warning(f"trigger_scan · iFinD 现价取数失败 · {type(e).__name__}: {str(e)[:120]}")
        return {}


_ADVISORY_INTERVAL_TAG = "1m区间"
_ADVISORY_SAMPLED_TAG = "采样·无分钟线"


def _leg_since(trig: dict[str, Any], today: date) -> datetime | None:
    """武装时刻(当日武装的腿只看武装之后的 bar;更早武装 ⇒ 全天)· 返北京 naive 时刻或 None."""
    raw = trig.get("armed_at")
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(_CN_TZ).replace(tzinfo=None)
    return dt if dt.date() == today else None


def interval_extreme(
    bars: list[dict[str, Any]], ttype: str, since: datetime | None
) -> float | None:
    """`below` ⇒ min(low) · `above` ⇒ max(high),只看 `datetime >= since` 的 bar · 纯函数 · 无 bar ⇒ None."""
    key = "low" if ttype == "below" else "high" if ttype == "above" else None
    if key is None:
        return None
    vals: list[float] = []
    since_s = since.strftime("%Y-%m-%d %H:%M:%S") if since is not None else ""
    for b in bars:
        if since_s and str(b.get("datetime") or "") < since_s:
            continue
        v = _num(b.get(key))
        if v is not None and v > 0:
            vals.append(v)
    if not vals:
        return None
    return min(vals) if key == "low" else max(vals)


def _is_advisory_price_leg(trig: dict[str, Any]) -> bool:
    return (
        str(trig.get("tier") or "advisory") != "executable"
        and trig.get("type") in ("above", "below")
        and not trig.get("fired_at")
        and trig.get("valid_window") not in ("t+1_auction", "t+1_tail")
    )


def _advisory_bars_for(codes: list[str], today: date) -> dict[str, list[dict[str, Any]]]:
    """当日 1 分钟 K 线(增量取 · 与盘中读数同一条口)· 取失败的码不在结果里(调用方退回采样现价)."""
    out: dict[str, list[dict[str, Any]]] = {}
    if not codes:
        return out
    try:
        from src.fetch.ifind_adapter import get_ifind

        router = get_ifind()
    except Exception as e:  # noqa: BLE001 · 适配器都拿不到 ⇒ 全部退回采样现价(不阻断扫描)
        logger.warning(f"trigger_scan · 分钟线适配器不可用 · {type(e).__name__}: {str(e)[:100]}")
        return out
    for code in codes:
        try:
            bars = router.fetch_intraday_incremental(code, today, "1min")
        except Exception as e:  # noqa: BLE001 · 单码取失败隔离
            logger.warning(
                f"trigger_scan · {code} 1 分钟线取失败 · 退回采样现价 · {type(e).__name__}: {str(e)[:80]}"
            )
            continue
        if bars:
            out[code] = [dict(b) for b in bars]
    return out


def _settle_premise_gone_safe() -> dict[str, Any] | None:
    """DEC-278 ⑬ · `plan_survival.settle_premise_gone` 的扫描侧壳 · 不抛."""
    try:
        from src.db.pool import db_session
        from src.fetch.plan_survival import settle_premise_gone

        with db_session() as conn:
            return settle_premise_gone(conn)
    except Exception as e:  # noqa: BLE001 · 收口失败不阻断扫描(15:25 / 20:14 存活核兜底)
        logger.warning(f"trigger_scan · 持仓已清收口失败(本轮跳过)· {type(e).__name__}: {e!s:.160}")
        return None


def _refresh_profit_guards_safe() -> dict[str, Any] | None:
    """R1 浮盈保护腿盘中刷新(DEC-278 ④)· 持仓码的 1 分钟线 + 现价 → `profit_guard.refresh_profit_guards` · 不抛."""
    try:
        from src.db import holdings as _hdb
        from src.db.pool import db_session
        from src.fetch.profit_guard import refresh_profit_guards

        codes = sorted({str(h["code"]) for h in _hdb.list_active() if h.get("quantity_shares")})
        if not codes:
            return None
        bars = _advisory_bars_for(codes, today_cn())
        prices = _fetch_last_prices(codes)
        with db_session() as conn:
            return refresh_profit_guards(conn, today_bars=bars, prices=prices)
    except Exception as e:  # noqa: BLE001 · 保护腿刷新失败不阻断扫描(已挂的腿照常被核)
        logger.warning(
            f"trigger_scan · R1 浮盈保护刷新失败(本轮跳过)· {type(e).__name__}: {e!s:.160}"
        )
        return None


def advisory_probe_price(
    trig: dict[str, Any],
    bars: list[dict[str, Any]] | None,
    today: date,
    last_price: float,
) -> tuple[float, str]:
    """advisory 价格腿本轮拿什么价去核:(区间极值, `1m区间`)· 无 bar ⇒ (采样现价, `采样·无分钟线`)· 纯函数."""
    if bars:
        ext = interval_extreme(bars, str(trig.get("type")), _leg_since(trig, today))
        if ext is not None:
            return ext, _ADVISORY_INTERVAL_TAG
    return last_price, _ADVISORY_SAMPLED_TAG


#: 指数盘面的进程内短 TTL 缓存(同一轮多张卡复用一次请求 · 下一轮自然过期)
_IDX_CACHE: dict[str, Any] = {"at": 0.0, "data": {}}
_IDX_TTL_SEC = 60.0


def _index_ctx_cached() -> dict[str, float | None]:
    """带 60s TTL 的指数盘面 · 一轮扫描内多张卡只发一次实时行情请求."""
    import time as _t

    now = _t.monotonic()
    if now - float(_IDX_CACHE["at"]) < _IDX_TTL_SEC and _IDX_CACHE["data"]:
        return dict(_IDX_CACHE["data"])
    data = fetch_index_context()
    if data:  # 取失败不覆盖旧值(宁可用 60s 前的数,也不让卡上少一行)
        _IDX_CACHE["at"], _IDX_CACHE["data"] = now, data
    return data or dict(_IDX_CACHE["data"])


def fetch_index_context() -> dict[str, float | None]:
    """四个指数的当前涨跌幅 {裸码: change_pct}(DEC-176 §6.6)· 失败返 {} 不冒泡.

    一轮扫描只取一次(fired 才取 · 每轮 fired 通常 0-2 只)。
    ⚠️ 走**显式 prefix 码**(`sh000300` 等):6 位裸码会被 `_market_prefix` 猜错市场
    (历史 bug:`000001` 猜成 sz → 平安银行而非上证综指 · DEC-056 注释有记)。
    """
    codes = sorted({c for c, _ in BOARD_INDEX.values()})
    try:
        rows = _fetch_quote_fields(codes)
    except Exception as e:  # noqa: BLE001 · 盘面行取不到 ⇒ 卡上少一行,绝不阻断推卡
        logger.warning(f"trigger_scan · 指数盘面取失败 · {type(e).__name__}: {str(e)[:100]}")
        return {}
    return {k: v.get("change_pct") for k, v in rows.items()}


# rule:desk.stop_one_effective
def _trigger_matches(trigger: dict[str, Any], last_price: float, today_iso: str) -> bool:
    """单 trigger 匹配判定(纯函数 · 单测覆盖)

    - fired_at 非空 → False(一次性)
    - expiry < today → False(过期 · 周度对账处置)
    - 生效日 > today → False(派工单 C 组 C1 · 当天买入的仓当天没有可执行的卖出腿 · 生效日空 = 已生效)
    - type above/below 价格比对;event → False(LLM 域)
    """
    if trigger.get("fired_at"):
        return False
    expiry = trigger.get("expiry")
    if expiry and str(expiry) < today_iso:
        return False
    from src.db.trigger_ledger import effective_on

    if not effective_on(trigger.get("effective_from"), today_iso):
        return False
    ttype = trigger.get("type")
    raw_value = trigger.get("value")
    if raw_value is None:
        return False
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return False
    if ttype == "above":
        return last_price >= value
    if ttype == "below":
        return last_price <= value
    return False  # 'event' 等非价格类 → LLM 任务时点判




def _write_trigger_event_pg(fired: list[dict[str, Any]]) -> int:
    """触发事件写 intraday_analysis(task_id='trigger_scan' · category='anomaly')

    evening/endgame 经 query_intraday(task_id='trigger_scan') 读当日触发史(S8 disposition 对账)。
    ⚠️ DEC-128 STEP 10 验收抓 bug 修正(2026-06-12):原写 'opportunity' 不在
    ck_intraday_category 12 值 CHECK 内(auction/open/theme/capital_flow/limit_up/anomaly/
    lhb/endgame/news/research/overseas/summary)· 首次真 fire 即 CheckViolation → 改 'anomaly'
    (盘中异动语义最贴)· 读侧用 task_id='trigger_scan' 过滤不受影响。
    """
    if not fired:
        return 0
    data_layer = {"fired_triggers": fired}
    analysis_layer = {
        "fired_count": len(fired),
        "codes": sorted({f["code"] for f in fired}),
    }
    meta_layer = {
        "version": "v1",
        "dec": "DEC-128 A4/N6",
        "purpose": "armed_triggers 盘中机器触发 · 替代条件单人肉多轮重查 · 分钟级响应",
        "semantics": "触发=条件满足提醒 · confirm 字段未核 · 决策仍用户(哲学 1)",
    }
    sql = """
        INSERT INTO intraday_analysis
            (date, task_id, category, scope, themes, stock_codes,
             data_layer, analysis_layer, meta_layer, confidence,
             data_freshness, source_type, written_at)
        VALUES (%(date)s, 'trigger_scan', 'anomaly', 'global',
                NULL, %(codes)s,
                %(data)s, %(analysis)s, %(meta)s,
                8, 'L1', 'local_fetch', COALESCE(%(w)s::timestamptz, clock_timestamp()))
    """
    with db_session() as conn:
        conn.execute(
            sql,
            {
                "date": today_cn(),
                "w": injected_clock(
                    now_cn()
                ),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
                "codes": Jsonb(analysis_layer["codes"]),
                "data": Jsonb(data_layer),
                "analysis": Jsonb(analysis_layer),
                "meta": Jsonb(meta_layer),
            },
        )
    return 1


# ── P3-9(DEC-144 · 2026-06-20)· 时间衰减 + event 类触发器开盘窗批量提醒 ──────────────────
#   治"risk_off 窄市 trigger_scan 0 命中 → observe 池胜率 63%>trial 46% 从不变现":auto-fire
#   只认 above/below 价格触发(_trigger_matches 不变 · D4「绝不走 event」依赖此),但 event 类
#   (催化落地/竞价条件)+ 已武装久未触发(时间衰减·窄市未到价)的触发器会被晾死从不变现。
#   治本 = 每交易日开盘窗(09:30-09:40)推 **1 张** 低优先级批量提醒卡(列 event + stale 触发器 ·
#   提醒人/LLM 复核 · 非 auto-fire)· date-key 节流保证每日至多 1 张 · 红线9 提醒非静默 · 哲学1 决策仍用户。
_REMINDER_STALE_DAYS = 7
_REMINDER_WINDOW = (time(9, 30), time(9, 40))  # 开盘窗推一次(自然每日 1 次 · date-key 再保险)
_REMINDER_MAX_LINES = 12


def _days_armed(armed_at: Any, today: date) -> int | None:
    """armed_at(ISO date/datetime str)距今日历日数 · 不可解析返 None(纯函数)."""
    if not armed_at:
        return None
    try:
        d = date.fromisoformat(str(armed_at)[:10])
    except ValueError:
        return None
    return (today - d).days


def _collect_pending_reminders(armed: list[dict[str, Any]], today_iso: str) -> list[dict[str, Any]]:
    """纯函数 · 收集需提醒触发器(event 类 + stale 时间衰减 · 未 fire 未过期).

    返 [{code, name, type, value, reason, armed_at, confirm}] · 供开盘窗批量提醒卡。
    auto-fire 的 above/below 实时命中不在此(那条由 _trigger_matches + _dispatch_fired 走)。
    """
    try:
        today = date.fromisoformat(today_iso)
    except ValueError:
        return []
    out: list[dict[str, Any]] = []
    for cand in armed:
        code = cand.get("code")
        triggers = cand.get("armed_triggers") or []
        if not code or not isinstance(triggers, list):
            continue
        for trig in triggers:
            if not isinstance(trig, dict) or trig.get("fired_at"):
                continue  # 已 fire 不提醒(本轮刚 fire 的也已置 fired_at → 排除)
            if trig.get("armed_by") == "position_guard":
                continue  # DEC-158 C8 · trailing 保护触发器 = 长期武装为设计 · 不算 stale
            expiry = trig.get("expiry")
            if expiry and str(expiry) < today_iso:
                continue  # 过期不提醒(周度对账处置)
            ttype = trig.get("type")
            days = _days_armed(trig.get("armed_at"), today)
            is_event = ttype == "event"
            is_stale = (
                ttype in ("above", "below") and days is not None and days >= _REMINDER_STALE_DAYS
            )
            if not (is_event or is_stale):
                continue
            reason = (
                "event 类(trigger_scan 无法 auto-fire · 需人工/LLM 评估催化是否落地)"
                if is_event
                else f"已武装 {days} 天未触发(时间衰减 · 窄市未到价 · 复核是否仍有效)"
            )
            out.append(
                {
                    "code": str(code),
                    "name": cand.get("name") or str(code),
                    "type": ttype,
                    "value": trig.get("value"),
                    "reason": reason,
                    "armed_at": trig.get("armed_at"),
                    "confirm": trig.get("confirm"),
                }
            )
    return out


def _in_reminder_window(now: datetime) -> bool:
    """纯函数 · 是否在开盘提醒窗(09:30-09:40 · 自然每日推一次)."""
    return _REMINDER_WINDOW[0] <= now.time() < _REMINDER_WINDOW[1]


def _push_reminder_card(pending: list[dict[str, Any]], today_iso: str) -> bool:
    """开盘窗批量提醒卡(1 张 · 低优先级 · date-key 节流每日至多 1 张)· 返是否真推送."""
    from src.feishu.alerts import _safe_send, _should_send
    from src.feishu.cards import CardPayload

    alert_key = f"trigger_reminder:{today_iso}"
    if not _should_send(alert_key):
        return False
    shown = pending[:_REMINDER_MAX_LINES]
    # 🔴 条件怎么念走 `render_trigger_condition` 单一真相(2026-09-09)——
    #   原写法 `f"{type} {value}"` 对 event 腿印出「**event None**」(飞书实测 09-01/09-04),
    #   与 `#481`(券商块印「价 ≥ 0.00」)、`#448`(就绪包)是同一个病的第三次发作。
    info_lines = [
        f"{p['name']}({p['code']})· {render_trigger_condition(p['type'], p['value'])} · "
        f"{p['reason']}"
        for p in shown
    ]
    if len(pending) > _REMINDER_MAX_LINES:
        info_lines.append(f"…另有 {len(pending) - _REMINDER_MAX_LINES} 个(详见 candidate_pool)")
    payload = CardPayload(
        template="D",  # 台账维护提醒=系统类(与 orphan/merge 同族 · DEC-200 §5.6 终审轮补)
        urgency="low",
        title=f"⏳ 武装触发器复核提醒 · {len(pending)} 个 event/久未触发(DEC-144 P3-9)",
        info_lines=info_lines,
        guidance=[
            "每日开盘 1 张批量提醒(机器 · 0 LLM · 非 auto-fire)· 腿的去留归当晚庭 · 到价先交执行官裁(DEC-332)",
            "event 类:催化/竞价条件 trigger_scan 判不了 → 你/Claude 评估催化是否落地",
            "久未触发(时间衰减):窄市未到价 · 复核论点是否仍成立 · 失效则 weekly_review 撤防",
        ],
        project_action_block=(
            "⚡ 进 Claude Code「投研对话」(Code 标签页新会话说「开投研对话」) · 输入「复核以下武装触发器是否仍有效:"
            + "、".join(p["code"] for p in shown)
            + "」"
        ),
        priority="normal",
    )
    _safe_send(payload, alert_key)
    return True


def _maybe_push_pending_reminder(
    armed: list[dict[str, Any]], now: datetime, today_iso: str
) -> bool:
    """P3-9 · 开盘窗推 event/stale 触发器批量提醒(每日至多 1 张 · 非 auto-fire · 失败不冒泡)."""
    if not _in_reminder_window(now):
        return False
    pending = _collect_pending_reminders(armed, today_iso)
    if not pending:
        return False
    try:
        return _push_reminder_card(pending, today_iso)
    except Exception as e:  # noqa: BLE001 · 提醒卡失败不阻断主扫描(辅助路)
        logger.warning(f"trigger_scan · 提醒卡推送失败 · {type(e).__name__}: {str(e)[:120]}")
        return False


# ── DEC-150(2026-06-24)· 盘中催化打板支撑(纯 SQL+行情 0 LLM · 施工单 §9 C)─────────────
#   ① catalyst feed:读财联社 cls_telegraph(5min job 落库 · 治 §6 E5 坐实的孤儿表 0 消费方)·
#      按 config/intraday_catalyst_keywords.yaml 分级 → 写 intraday_analysis(task_id='intraday_catalyst_feed')
#      供 4 轮 query_intraday 读催化候选(不写 candidate_pool · 因 PK=code 单行会抢主仓候选 source · 治本避让)。
#   ~~② 持仓退潮:读打板 sleeve holdings~~ **已随打板线整段删除**(2026-09-03用户拍板)——
#      墓碑与功能迁移清单见本文件下方「打板持仓退潮监控已整段删除」那一段。
#   反懦弱无关:本层是喂料支撑 · 不碰买入闸(买由裁决庭裁 · 绝不在此加刹车)。
#
# 🔴 **① 现在喂的是谁,和「打板」已经没有关系**(2026-09-03 订正 · 别再照旧名读):
#   `intraday_analysis(task_id='intraday_catalyst_feed')` 的消费者是
#   **`src/db/t1_fast_lane.py::_news_side_candidates`** —— t1 当日资格单的**新闻侧点火源**
#   (high_tier 有码直入 + `theme_keys` 反查同题材成员)。表名里的 `intraday_catalyst`
#   只是历史留下的名字。⚠️ **别因为「打板退役了」就去关它** —— 关掉 = t1 少一个点火源,
#   而且是静默少(详见 `_catalyst_feed_enabled` 的 docstring,那里记着本轮差点犯两次的经过)。
_CATALYST_KEYWORDS_PATH = "config/intraday_catalyst_keywords.yaml"
# cls_telegraph 回看窗 · 🔴 2026-08-15 起口径 = **到达时刻 `created_at`**,不是发布时刻
# (阶段 0 E · 治外媒「入库即出窗」· 实测见 RESULT-2026-08-15-E-cls-telegraph-loss-channels.md)
_CATALYST_FEED_WINDOW_MIN = 15
# 限龄护栏 · 与到达窗配套:按到达取窗后须拒绝发布过久的行,否则外媒 hourly 补进来一批
# 昨夜旧闻会被当成盘中催化。90min 按外媒到达延迟 p90=66.8min 定(与哨兵 _MAX_AGE_MIN 同源)
_CATALYST_MAX_AGE_MIN = 90
_CATALYST_FEED_MAX = 30  # 单次 feed 最多带几只(防爆量)

_catalyst_kw_cache: dict[str, Any] | None = None


def _load_catalyst_keywords() -> dict[str, Any]:
    """加载打板催化关键词库(yaml · 进程内 cache · 改后 scheduler 重启生效).

    返 5 键 —— **前三键与后两键服务的是两件不同的事,别混用**(DEC-223 治的正是那次混用):
      · `high` / `mid` / `exclude` —— **feed 噪声档**,只服务 `_classify_catalyst` 的分级。
        `exclude` 判错只损失一条催化,零成本。
      · `hard_negative` / `hard_negative_exemptions` —— **强利空档**(前者是 `exclude` 的真子集),
        服务 `_compute_hard_negative_hits`(机械核对 ③)与 `council_watchdog`(born 单放行)。
        判错就**拦住一张买单 / 让执行卡降级**,成本完全不同。
    文件缺失/解析错 → 空库(降级 · feed 静默不崩;强利空档空 ⇒ 上游按「未确认无利空」处理)。
    """
    global _catalyst_kw_cache
    if _catalyst_kw_cache is not None:
        return _catalyst_kw_cache
    from pathlib import Path

    import yaml

    try:
        raw = yaml.safe_load(Path(_CATALYST_KEYWORDS_PATH).read_text(encoding="utf-8")) or {}
        tiers = raw.get("tiers") or {}
        _catalyst_kw_cache = {
            "high": list(tiers.get("high") or []),
            "mid": list(tiers.get("mid") or []),
            "exclude": list(raw.get("exclude") or []),
            # DEC-223 · 强利空档 + 语义反转豁免({词: [豁免搭配]})
            "hard_negative": list(raw.get("hard_negative") or []),
            "hard_negative_exemptions": dict(raw.get("hard_negative_exemptions") or {}),
        }
    except Exception as e:  # noqa: BLE001 · 库缺失/坏 → 空库降级(不阻塞 trigger_scan 主扫描)
        logger.warning(f"trigger_scan · 催化关键词库加载失败 · 降级空库 · {type(e).__name__}: {e}")
        _catalyst_kw_cache = {
            "high": [],
            "mid": [],
            "exclude": [],
            "hard_negative": [],
            "hard_negative_exemptions": {},
        }
    return _catalyst_kw_cache


def _classify_catalyst(text: str, kw: dict[str, Any]) -> tuple[str | None, list[str]]:
    """纯函数 · title+content → (tier|None, hit_keywords)· **整条口径**.

    exclude 命中(利空后缀)→ (None, []) 丢弃(利空优先 · 即便同条含 high 词 · 对齐 DEC-135 噪声护栏)。
    high 命中 → ('high', hits) · 仅 mid → ('mid', hits) · 无 → (None, [])。

    ⚠️ **DEC-223 起它只服务两条路**:① `overnight_scan` 的整条分级
    ② feed 里的**无码线索**(没有 code 可归因,只能整条判)。
    **有码行改走 `_classify_catalyst_for_code`** —— 整条口径在有码行上会把
    「同比扭亏为盈」这类利好整条吃掉(正文必写「上年同期亏损」)。
    """
    if not text:
        return None, []
    if any(x in text for x in kw.get("exclude", [])):
        return None, []
    high_hits = [k for k in kw.get("high", []) if k in text]
    if high_hits:
        return "high", high_hits
    mid_hits = [k for k in kw.get("mid", []) if k in text]
    if mid_hits:
        return "mid", mid_hits
    return None, []


def _classify_catalyst_for_code(
    text: str, code: str, name: str | None, n_codes: int, kw: dict[str, Any]
) -> tuple[str | None, list[str]]:
    """**逐票**分级(DEC-223)· 利空句级归因到本票才丢它,不再整条连坐.

    与 `_classify_catalyst` 的唯一差别在**丢弃判据**:
      整条口径:`exclude`(feed 噪声档 · 14 词)命中文本任何位置 ⇒ 整条 `matched_codes` 全丢
      逐票口径:`hard_negative`(强利空档)**句级归因到这只票**才丢**这一只**

    🔴 **为什么必须逐票(2026-09-09 实测)**:
    · 近 14 天 `exclude` 丢掉 1,754 条(18.1%),其中 **335 条同时含 high 催化词**
      ⇒ 连带丢掉 **605 code-day**;
    · 逐词存活率最低的是 **「扭亏」15%**(命中 158 / 被杀 135)——
      任何说「同比扭亏为盈」的业绩利好,正文必写「上年同期亏损 X 万」,
      于是**一条利好公告被自己描述的对比基期判成了利空**。
      而 `high` 词库里明明白白列着「扭亏」「预盈」:**系统想抓的正是这批票**。
    · 午评里「亚星锚链涨停」与「出版传媒跌停」同条 ⇒ 整条口径下两边一起消失。

    ⚠️ **本函数只放宽丢弃,不动 high/mid 的判法**(仍按整条给 tier)——
    把 high 也改成句级会**减少** t1 合格票,那是收紧方向,与哲学 7「载体不静默 · 买点与卖点同为机会」相反,
    要动得另有依据(见 `docs/decisions/DEC-223-*.md` §7)。
    """
    if not text:
        return None, []
    if attribute_negative(
        text,
        code,
        name,
        n_codes,
        kw.get("hard_negative") or [],
        kw.get("hard_negative_exemptions") or {},
    ):
        return None, []
    high_hits = [k for k in kw.get("high", []) if k in text]
    if high_hits:
        return "high", high_hits
    mid_hits = [k for k in kw.get("mid", []) if k in text]
    if mid_hits:
        return "mid", mid_hits
    return None, []


def _stock_names_for(codes: set[str]) -> dict[str, str | None]:
    """code → `stocks.name`(句级归因认票用 · 读失败返空 dict 而不是抛).

    读不出来时**退化成「只按代码认票」**:多股快讯里归因会失败 ⇒ 不剔除 ⇒
    与 DEC-162 P3-6 同向(判不准就别拦),不会因为查不到名字而误杀催化。
    """
    if not codes:
        return {}
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT code, name FROM stocks WHERE code = ANY(%s)", (sorted(codes),)
            ) as cur,
        ):
            return {str(r["code"]): r["name"] for r in (dict(x) for x in cur.fetchall())}
    except Exception as e:  # noqa: BLE001 · 名字查不到不阻塞 feed(退化为只按代码认票)
        logger.warning(
            f"trigger_scan · stocks 名称读取失败(归因退化为按代码)· {type(e).__name__}: {e}"
        )
        return {}


def _catalyst_feed_enabled() -> bool:
    """catalyst feed 该不该扫 · **恒 True**(2026-09-03 解耦 · 原名 `_intraday_sleeve_exists`).

    ## 🔴 它原来是什么,以及为什么必须解耦

    原实现:`SELECT 1 FROM accounts WHERE account_id='intraday_catalyst'` ——
    **feed 的存活取决于打板 sleeve 账户行在不在**。
    那在 DEC-150 时代是对的:go-live(0088 seed)前返 False ⇒ feed 全 inert，
    不写 `category='news'` 行、不漏进主仓 lineage 读路径(Step G 审计的 additive 安全)。

    🔴 **但 feed 的消费者已经换人了,而这条耦合没跟着换**:
    现在读 `intraday_analysis(task_id='intraday_catalyst_feed')` 的是
    **`src/db/t1_fast_lane.py::_news_side_candidates`** —— t1 当日资格单的**新闻侧点火源**
    (high_tier 有码直入 + `theme_keys` 反查同题材成员)。它和打板 sleeve 没有任何关系。

    🔴 **它占多大 —— 现查,别按「一个源」读轻了**:t1 资格单 `ignition_kind` 四类里
    **两类是新闻侧**(`catalyst_direct` 有码直入 / `theme_news` 同题材反查),
    两类是价格侧(`limit_wave` / `ladder`)。近 6 个交易日 `qualified` 的真实占比:

        09-03 212/247=86% · 09-02 166/200=83% · 09-01 520/558=93%
        08-31 378/424=89% · 08-28 377/419=90% · 08-27 367/383=96%

    ⇒ **新闻侧稳定占 t1 合格票的 83%~96%(中位 ~89%)**。
    关掉这条 feed **不是「少一个源」,是 t1 资格单少掉近九成**。

    ⇒ 现状是一颗哑雷:**打板 sleeve 已随 DEC-183 退役**(现查 `accounts` 那一行
    `cash=0.00` · name 里写着「已退役」· 零持仓 · 2026-07-31 后零决策),
    而只要有人顺手把那一行从 `accounts` 删掉 —— 一个「清理退役账户」的动作再自然不过 ——
    **t1 资格单会当场少掉 83%~96% 的合格票**(新闻侧近 6 日实测占比 · 见 `_scan_catalyst_feed`
    上方那段),没有报错、没有告警,只有 `t1_qualifier_daily` 的合格数悄悄变少。
    ⚠️ 本轮施工者自己就差点做了这个动作(先想删 `accounts` 行,后想让本函数返 False),
    两次都是因为**「intraday_catalyst」这个名字同时指着三件事**:
    ① 已退役的 sleeve 账户 ② **在役的 feed 数据通道**(本函数管的这个)③ 候选来源标签。

    ## 现在的判据

    **恒 True** —— feed 服务的是 `t1_fast_lane`,而它无条件在役。
    原来那道 go-live 闸的历史使命已经完成(0088 早已 seed · feed 现有 1,528 行 · 每日在写)。
    ⚠️ **要关掉 feed,加一个显式开关,不要再把它挂回 `accounts`** ——
    「A 的存活取决于一个跟 A 无关的 B 还在不在」正是这一整轮在治的那种病。
    """
    return True


def _scan_catalyst_feed(now: datetime) -> int:
    """catalyst 候选读(§9 C)· 读 cls_telegraph 近窗 → 分级聚合 → 写 intraday_analysis feed.

    连接 §6 E5 坐实的孤儿表(cls_telegraph 5min job 写但 0 消费方)· 供 4 轮读催化候选。
    0 LLM · 只粗筛分级(L1)· 真催化判定/资金确认留 4 轮 L2/L3 skill-82。
    无命中 → 不写(返 0)· 读/写失败不冒泡(辅助路 · 不阻塞 armed 主扫描)。
    ⭐ DEC-150 Step G:打板 sleeve 上线前全 inert(additive 安全 · 不污染主仓 lineage)。
    """
    if not _catalyst_feed_enabled():  # 2026-09-03 解耦:不再挂在 accounts 行上(见该函数 docstring)
        return 0
    kw = _load_catalyst_keywords()
    if not (kw["high"] or kw["mid"]):
        return 0
    # ⚠️ DEC-161 D3 消费端松(2026-07-11)· 移除 matched_codes 非空硬条件(此前把 99.5% 盘中快讯筛掉)·
    # 拉全部近窗快讯:有码 → 升级-eligible 催化;tier=high 无码 → "无码线索"事实行(进哨兵短卡 ·
    # 不进升级判定 · 防误升 · §5 D3)。重大变更需用户当场拍板 · 不允许凭感觉删除。
    try:
        with (
            db_session() as conn,
            # 🔴 2026-08-15(阶段 0 E)· 窗口筛选键 `publish_ts` → `created_at`,与
            # `event_sentinel._scan_cls_urgent` 同一处治本(那里有完整论证与实测数)。
            # 一句话:旧写法假设「发布即入库」,而外媒是 60min 一拉、到达延迟 p50=31.7min ⇒
            # **入库时已在 15min 窗外,永远选不中**。本 feed 的窗比哨兵还窄(15 vs 20),
            # 外媒进不来的程度只会更重。限龄护栏同步加上,防按到达取窗后把隔夜旧闻当盘中催化。
            conn.execute(
                "SELECT publish_ts, title, content, matched_codes, source FROM cls_telegraph "
                "WHERE created_at >= %(arrived)s AND publish_ts >= %(min_pub)s "
                "ORDER BY publish_ts DESC",
                {
                    "arrived": now - timedelta(minutes=_CATALYST_FEED_WINDOW_MIN),
                    "min_pub": now - timedelta(minutes=_CATALYST_MAX_AGE_MIN),
                },
            ) as cur,
        ):
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读失败跳过 feed(不阻塞主扫描)
        logger.warning(
            f"trigger_scan · catalyst feed 读 cls_telegraph 失败 · {type(e).__name__}: {e}"
        )
        return 0

    # 🔴 DEC-223 · 逐票分级要按名字认票(`matched_codes` 只给代码,正文写的是简称)
    names = _stock_names_for({str(c) for r in rows for c in (r.get("matched_codes") or [])})
    # 按 code 聚合(有码 · 一只票一条 · 取最高 tier + 合并关键词/标题)+ tier=high 无码线索另收
    by_code: dict[str, dict[str, Any]] = {}
    codeless_leads: list[dict[str, Any]] = []  # DEC-161 D3 · tier=high 无码事实行(不进升级判定)
    vetoed: dict[str, str] = {}
    from src.core.news_bilingual import foreign_codeless_ok, match_text
    from src.fetch.news_entities import attribution_n, foreign_title_codes

    for r in rows:
        # 🔴 DEC-230 §6.23:外媒行匹配文本 = 英文原文 + 中文规范词;认票只认标题主体
        text = match_text(r.get("title"), r.get("content"), r.get("source"))
        codes_in = r.get("matched_codes") or []
        if codes_in:
            subjects = foreign_title_codes(r.get("source"), r.get("title"))
            # 🔴 DEC-223 · 逐票判(原为整条 `_classify_catalyst` + 全员连坐 · 见该函数 docstring)
            for code in codes_in:
                code = str(code)
                if subjects is not None and code not in subjects:
                    continue  # 外媒正文里只是被提及 ⇒ 不进升级 eligible 催化
                n_attr = attribution_n(r.get("source"), r.get("title"), code, codes_in)
                tier, hits = _classify_catalyst_for_code(text, code, names.get(code), n_attr, kw)
                if tier is None:
                    neg = attribute_negative(
                        text,
                        code,
                        names.get(code),
                        n_attr,
                        kw.get("hard_negative") or [],
                        kw.get("hard_negative_exemptions") or {},
                    )
                    if neg and code not in vetoed:
                        vetoed[code] = neg
                    continue
                entry = by_code.setdefault(
                    code, {"code": code, "tier": tier, "keywords": set(), "titles": []}
                )
                if tier == "high":  # high 优先(已存 mid 升 high)
                    entry["tier"] = "high"
                entry["keywords"].update(hits)
                if r.get("title"):
                    entry["titles"].append(r["title"])
        else:
            # 无码线索:没有 code 可归因 ⇒ 只能整条判(沿用 exclude 噪声档)
            if not foreign_codeless_ok(r.get("title"), r.get("content"), r.get("source")):
                continue  # 外媒无码线索只收涉华的(否则全球「收购 / 获批」新闻挤占线索位)
            tier, hits = _classify_catalyst(text, kw)
            if tier == "high" and len(codeless_leads) < _CATALYST_FEED_MAX:
                codeless_leads.append({"title": r.get("title") or "", "keywords": sorted(hits)})
    if not by_code and not codeless_leads:
        return 0

    catalysts = sorted(by_code.values(), key=lambda c: (c["tier"] != "high", -len(c["keywords"])))
    catalysts = catalysts[:_CATALYST_FEED_MAX]
    for c in catalysts:
        c["keywords"] = sorted(c["keywords"])
        c["titles"] = c["titles"][:3]
    codes = [c["code"] for c in catalysts]
    # 包 B2(派工单「补」第 1 条):硬催化 ∧ 此刻买得到 ⇒ 事件账叫醒(`catalyst_hit` · 自己一个连接 · 失败不挡下面的催化流行)
    _emit_catalyst_hits(catalysts, names, now)
    data_layer = {
        "catalysts": catalysts,
        "window_min": _CATALYST_FEED_WINDOW_MIN,
        # DEC-161 D3 · 无码线索(tier=high 抽码失败)· 事实行供哨兵短卡 · 明确不进升级判定
        "codeless_leads": codeless_leads,
        # 🔴 DEC-223 三件套之「否决留痕」· {code: 强利空命中词} · 本轮被这道闸剔掉的票
        "hard_negative_vetoed": vetoed,
    }
    analysis_layer = {
        "catalyst_count": len(catalysts),
        "high_tier_codes": [c["code"] for c in catalysts if c["tier"] == "high"],
        # DEC-161 D3 · 无码线索计数(独立于升级判定 · high_tier_codes 只含有码升级-eligible 催化)
        "codeless_lead_count": len(codeless_leads),
        # DEC-223 · 否决计数(留痕的可聚合面 —— 日报/检查器按它看这道闸每天剔了多少)
        "hard_negative_vetoed_count": len(vetoed),
    }
    meta_layer = {
        "version": "v3",  # DEC-223 · 有码行改逐票分级 + 否决留痕
        "dec": "DEC-150+DEC-161+DEC-223",
        "purpose": "盘中催化粗筛 feed(财联社四源 cls_telegraph)· 供 4 轮 L2/L3 深挖",
        "semantics": (
            "关键词分级 L1 · 非真催化判定 · 0 LLM · 决策留轮次;"
            "codeless_leads=tier=high 抽码失败的无码事实行 · 进哨兵短卡 · 不进升级判定(防误升);"
            "DEC-223:**有码行逐票判**(利空句级归因到本票才剔它,不再整条 matched_codes 连坐)· "
            "hard_negative_vetoed=本轮被剔票及命中词(否决留痕 · 这道闸的可复核面)"
        ),
    }
    sql = """
        INSERT INTO intraday_analysis
            (date, task_id, category, scope, themes, stock_codes,
             data_layer, analysis_layer, meta_layer, confidence,
             data_freshness, source_type)
        VALUES (%(date)s, 'intraday_catalyst_feed', 'news', 'global',
                NULL, %(codes)s, %(data)s, %(analysis)s, %(meta)s,
                5, 'L1', 'local_fetch')
    """
    try:
        with db_session() as conn:
            conn.execute(
                sql,
                {
                    "date": today_cn(),
                    "codes": Jsonb(codes),
                    "data": Jsonb(data_layer),
                    "analysis": Jsonb(analysis_layer),
                    "meta": Jsonb(meta_layer),
                },
            )
    except Exception as e:  # noqa: BLE001 · 写失败不冒泡(辅助路)
        logger.warning(
            f"trigger_scan · catalyst feed 写 intraday_analysis 失败 · {type(e).__name__}: {e}"
        )
        return 0
    return len(catalysts)


# ── 盘中硬催化 → 事件账叫醒(包 B2 · 派工单「补」第 1 条 · R-P6-01 / R-4B5-08 / R-4B8-07 · 主稿 L161 / L257 / L295)──────
#   催化流(上面那一段 · 财联社四源关键词分级)命中**硬催化**(`tier='high'` · 有码 · 逐票归因没被强利空剔掉)∧ 那只票此刻
#   买得到(没封死在涨停价 · 没停牌 · 读全 A 快照最近一拍)⇒ 一条 `catalyst_hit` 叫醒事件行(事件流 `WAKE catalyst_hit …`)。
#   答法按叫醒面名单:打法表事件账开着(或打法表读不到 · 不静默降级)⇒ 必答;关着 ⇒ 必读。关键词命中不是事实 —— 执行官先核原文。
#   买不买得到判不出(全 A 快照没有这只 / 过期)⇒ 照出但按必读(不说「买得到」)。封死 / 停牌 ⇒ 不出(催化流那一行照留)。
#   同一只票同一条标题一天一次。本段只写事件行,不改候选池、不碰打法表(写打法表是执行官的事)。

CATALYST_HIT_EVENT = "catalyst_hit"
#: 高档关键词里只描述盘面、不是催化的那几个(行情播报「XX 板块异动 · 某某涨停」)· 只命中它们的不算硬催化
#:   依据:11-26 催化流 10:00 那一轮 29 只「高档」票全是「板块异动 · 涨停」播报;去掉这三个词后全天 11 只(订单 · 获批 ·
#:   中标 · 投产 · 收购 —— 主稿 L256 硬催化的口径:订单 · 重组 · 业绩超预期 · 政策点名 · 产业级媒体稿)
CATALYST_MOVE_WORDS: frozenset[str] = frozenset({"涨停", "大单", "突破"})
#: 全 A 快照最近一拍最多旧几分钟还算「此刻」(与线表涨停池快照的新鲜度同一个数 · 连续竞价分钟 · `intraday_limit_watch.SNAP_STALE_MIN`)
CATALYST_SNAP_FRESH_MIN = 12
#: 价离涨停价不足这么多元 ⇒ 当作封在涨停价(一分钱以内 · 与成交侧「涨停价可成交」口径同一个精度)
_LIMIT_EPS = 0.005
#: 标题去重键取前多少个字(同一条快讯各源转发时尾部常不同)
_TITLE_KEY_CHARS = 40

_SQL_SNAP_LATEST = """
SELECT DISTINCT ON (code) code, tick_ts, price::float8 AS price, limit_up::float8 AS limit_up, trade_status, source
  FROM market_snapshot_5min
 WHERE trade_date = %(d)s AND code = ANY(%(c)s) AND tick_kind = 'regular' AND tick_ts <= %(t)s
 ORDER BY code, tick_ts DESC
"""
_SQL_HIT_SEEN = (
    "SELECT data_layer->>'code' AS code, data_layer->>'title_key' AS tk FROM intraday_analysis "
    "WHERE date = %s AND task_id = 'trigger_scan' AND category = 'anomaly' "
    "AND analysis_layer->>'event_type' = 'catalyst_hit'"
)
_SQL_HOME_LINE = """
SELECT DISTINCT ON (code) code, line_key FROM line_member_tick
 WHERE trade_date = %(d)s AND code = ANY(%(c)s) AND tick_ts <= %(t)s AND line_key IS NOT NULL
 ORDER BY code, tick_ts DESC
"""


# rule:book.event
def is_hard_catalyst(c: dict[str, Any]) -> bool:
    """催化流一条(逐票)算不算硬催化(纯函数):高档 ∧ 有码 ∧ 命中的关键词里至少一个不是盘面描述词(`CATALYST_MOVE_WORDS`)."""
    kws = {str(k) for k in (c.get("keywords") or [])}
    return c.get("tier") == "high" and bool(c.get("code")) and bool(kws - CATALYST_MOVE_WORDS)


# rule:book.event
def catalyst_buyable(snap: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    """一只票此刻买不买得到(纯函数)⇒ `{ok: True / False / None, why, price, limit_up, trade_status, tick_ts, source}`.

    `ok=None` = 判不出(全 A 快照没有这只 / 那一拍超过 `CATALYST_SNAP_FRESH_MIN` 分钟 / 价读不到)。"""
    if not snap:
        return {"ok": None, "why": "全 A 快照里没有这只"}
    out = {
        "price": snap.get("price"),
        "limit_up": snap.get("limit_up"),
        "trade_status": snap.get("trade_status"),
        "tick_ts": str(snap.get("tick_ts")),
        "source": snap.get("source"),
    }
    ts = snap.get("tick_ts")
    if not isinstance(ts, datetime) or (now - ts) > timedelta(minutes=CATALYST_SNAP_FRESH_MIN):
        return {**out, "ok": None, "why": f"全 A 快照那一拍超过 {CATALYST_SNAP_FRESH_MIN} 分钟"}
    st = str(snap.get("trade_status") or "")
    if st and st != "交易":
        return {**out, "ok": False, "why": f"不在交易({st[:20]})"}
    px, up = _num(snap.get("price")), _num(snap.get("limit_up"))
    if px is None or px <= 0:
        return {**out, "ok": None, "why": "价读不到"}
    if up is not None and px >= up - _LIMIT_EPS:
        return {**out, "ok": False, "why": "封在涨停价"}
    return {**out, "ok": True, "why": "没封死 · 在交易"}


def event_book_state(conn: Any, d: date) -> str:
    """打法表事件账今天开没开(包 D `playbook.current` · `books.event.open` ∈ on / half / off)· 读不到 ⇒ `unknown`."""
    try:
        from src.db.playbook import current

        with conn.transaction():
            pb = current(conn, d)
    except Exception:  # noqa: BLE001 · 打法表读口不可用 ⇒ 判不出(按开着算 · 不静默降级)
        return "unknown"
    if not pb:
        return "unknown"
    st = str((((pb.get("body") or {}).get("books") or {}).get("event") or {}).get("open") or "")
    return st if st in ("on", "half", "off") else "unknown"


def catalyst_hit_row(
    c: dict[str, Any],
    name: str | None,
    buy: dict[str, Any],
    book_state: str,
    line_key: str | None,
    now: datetime,
) -> dict[str, Any]:
    """一条硬催化命中 → 叫醒事件行的两层(纯函数 · 只带读数 · 不是指令)."""
    from src.fetch.line_pulse import ANSWER_MUST, SCOPE_EVENT_BOOK, answer_of

    scope = [SCOPE_EVENT_BOOK] if buy.get("ok") is True and book_state != "off" else []
    ans = answer_of(CATALYST_HIT_EVENT, scope)
    titles = [str(t) for t in (c.get("titles") or []) if t]
    title_key = (titles[0] if titles else "")[:_TITLE_KEY_CHARS]
    code = str(c["code"])
    px = buy.get("price")
    buy_txt = (
        f"此刻买得到(现价 {px} · 涨停价 {buy.get('limit_up')})"
        if buy.get("ok") is True
        else f"买不买得到判不出({buy.get('why')})"
    )
    book_txt = {
        "on": "事件账开着",
        "half": "事件账半开",
        "off": "事件账关着",
        "unknown": "打法表读不到",
    }[book_state if book_state in ("on", "half", "off") else "unknown"]
    summary = (
        f"盘中硬催化:{name or code}({code})· 关键词 "
        f"{' / '.join(k for k in (c.get('keywords') or []) if k not in CATALYST_MOVE_WORDS)} · "
        f"「{(titles[0] if titles else '标题缺')[:80]}」· {buy_txt} · {book_txt}"
        " —— 先核原文与来源;高开之后不追,等第一次回踩承接"
    )
    return {
        "data_layer": {
            "at": now.isoformat(timespec="seconds"),
            "code": code,
            "tier": c.get("tier"),
            "keywords": list(c.get("keywords") or []),
            "titles": titles,
            "title_key": title_key,
            "buyable": buy,
            "feed_window_min": _CATALYST_FEED_WINDOW_MIN,
        },
        "analysis_layer": {
            "event_type": CATALYST_HIT_EVENT,
            "state": str(c.get("tier") or "high"),
            "label": "盘中硬催化",
            "name": name or code,
            "line_key": line_key,
            "codes": [code],
            "summary": summary,
            "wake": {
                "event": CATALYST_HIT_EVENT,
                "object": {
                    "kind": "stock",
                    "key": code,
                    "name": name or code,
                    "line_key": line_key,
                },
                "must_answer": ans == ANSWER_MUST,
                "answer": ans,
                "scope": scope,
                "buyable": buy.get("ok"),
                "book_state": book_state,
                "rearm": "同一只票同一条标题一天一次",
            },
            "semantics": "关键词命中的硬催化 · 只带读数 · 不是真催化判定也不是指令(执行官先核原文 · DEC-338)",
        },
    }


# rule:book.event
def _emit_catalyst_hits(
    catalysts: list[dict[str, Any]], names: dict[str, str | None], now: datetime
) -> int:
    """催化流这一轮的硬催化 ⇒ 买得到(或判不出)的那几只各落一条 `catalyst_hit`(同票同标题一天一次)· 返落了几条 · 失败只记日志."""
    hard = [c for c in catalysts if is_hard_catalyst(c)]
    if not hard:
        return 0
    d = now.date()
    t = now.astimezone(_CN_TZ) if now.tzinfo else now.replace(tzinfo=_CN_TZ)
    codes = sorted({str(c["code"]) for c in hard})
    n = 0
    try:
        with db_session() as conn:
            seen = {
                (str(r["code"]), str(r["tk"])) for r in conn.execute(_SQL_HIT_SEEN, (d,)).fetchall()
            }
            snap = {
                str(r["code"]): dict(r)
                for r in conn.execute(_SQL_SNAP_LATEST, {"d": d, "c": codes, "t": t}).fetchall()
            }
            home = {
                str(r["code"]): r["line_key"]
                for r in conn.execute(_SQL_HOME_LINE, {"d": d, "c": codes, "t": t}).fetchall()
            }
            book = event_book_state(conn, d)
            for c in hard:
                code = str(c["code"])
                buy = catalyst_buyable(snap.get(code), t)
                if buy.get("ok") is False:
                    continue  # 封死 / 停牌 ⇒ 不叫(催化流那一行照留)
                row = catalyst_hit_row(c, names.get(code), buy, book, home.get(code), t)
                key = (code, row["data_layer"]["title_key"])
                if key in seen:
                    continue
                conn.execute(
                    "INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer, "
                    "analysis_layer, meta_layer, confidence, data_freshness, source_type, created_at, written_at) VALUES "
                    "(%s, 'trigger_scan', 'anomaly', 'individual', NULL, %s, %s, %s, '{}'::jsonb, NULL, 'L1', "
                    "'local_fetch', %s, COALESCE(%s::timestamptz, clock_timestamp()))",
                    (
                        d,
                        Jsonb([code]),
                        Jsonb(
                            json.loads(
                                json.dumps(row["data_layer"], ensure_ascii=False, default=str)
                            )
                        ),
                        Jsonb(row["analysis_layer"]),
                        t,
                        injected_clock(t),  # 评审 events S8
                    ),
                )
                seen.add(key)
                n += 1
            conn.commit()
    except Exception as e:  # noqa: BLE001 · 事件行写失败不挡催化流本身(下一轮照写)
        logger.warning(
            f"trigger_scan · 盘中硬催化叫醒事件行写失败 · {type(e).__name__}: {e!s:.120}"
        )
    return n




# ── DEC-161 B3(2026-07-11 · 拍板1)· executable fired 分流:机械核对 → 执行卡 ──────────────
#   前提:武装时真正沉淀了完整分析(executable 档带 触发价+仓位+止损+有效窗+机械核对项+轨道 +
#   source_decision_id)· fired 即执行(不再「回 project 重新分析」= 错过窗口 · §1.3 根因)。
#   保持 0 LLM(哲学3):机械核对全用在手数据(iFinD 实时量比 / EOD 资金流代理 / cls exclude / direction_health)。
_EXEC_VOL_RATIO_MIN_DEFAULT = 1.0  # 量比默认阈(mechanical_checks.vol_ratio_min 覆盖)
_EXEC_MAX_NET_OUTFLOW_PCT_DEFAULT = -20.0  # 主力净流入净占比 ≤ 此 = 大幅流出(默认保守 · mc 可覆盖)
# ⚠️ 批1 1.5 钦定(2026-08-09 ·用户拍板)· 重大变更需当场拍板 · 不允许凭感觉改回
#
# 原值 `{"t1": "intraday_catalyst"}` 是 DEC-150 打板 sleeve 时代的映射。
_DIRECTION_HEALTH_PATH = (
    Path(__file__).resolve().parents[2] / "var" / "outputs" / "direction_health.json"
)


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _num_or(v: Any, default: float) -> float:
    n = _num(v)
    return n if n is not None else default


def _fetch_quote_fields(codes: list[str]) -> dict[str, dict[str, float | None]]:
    """iFinD 批量富行情(DEC-230)· {code:{price,change_pct,vol_ratio,open,high,low,limit_up,limit_down,amount_wan}}.

    键名沿用旧契约(fired executable 机械核对 / 放量卡 / 距板行三个读方零改动);
    `amount_wan` = 当日累计成交额(万元)= `volume_surge_watch` 的分子(用户口径(略))。
    失败返 {}(机械核对量比项 skip · 不阻断)。
    """
    if not codes:
        return {}
    from src.fetch.ifind_realtime import quotes

    keys = (
        "price",
        "change_pct",
        "vol_ratio",
        "open",
        "high",
        "low",
        "limit_up",
        "limit_down",
        "amount_wan",
    )
    try:
        got = quotes(codes)
    except Exception as e:  # noqa: BLE001 · 富字段取失败 → 机械核对量比项 skip(不阻断)
        logger.warning(
            f"trigger_scan · executable 富行情取失败 · {type(e).__name__}: {str(e)[:120]}"
        )
        return {}
    return {code: {k: q.get(k) for k in keys} for code, q in got.items()}


def _latest_capital_flow(code: str) -> tuple[float | None, bool]:
    """最新 主力净流入净占比 %(EOD 代理 · 0 外部调用 · 无行返 None)+ 该行是不是东财补位行(DEC-254).

    ⚠️ 诚实标注:EOD 日频(非盘中实时 · 本处仍用 EOD 作方向性代理;盘中日内累计主力净额另见读数表 `intraday_readings.big_net_day`)·
    卡上注明「EOD 代理」· 只在明确大幅流出时 fail(默认阈保守 · 防假降级 · 哲学「漏机会>骚扰」)。

    DEC-230 D2(2026-09-17):读 `ifind_individual_capital_flow_daily` 的 iFinD 行(全市场单一序列 · 占比 = 主力净额 ÷ 成交额)。
    DEC-254(2026-09-27):iFinD 断供日读东财补位行(同式占比)· 卡上印「东财替代日」。
    """
    from src.core.capital_flow import DC_READ_VENDORS, FLOW_READ_VENDORS_SQL

    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT main_net_inflow_pct, source_vendor FROM ifind_individual_capital_flow_daily"
                f" WHERE code = %s AND {FLOW_READ_VENDORS_SQL} AND main_net_inflow_pct IS NOT NULL"
                " ORDER BY trade_date DESC LIMIT 1",
                (code,),
            ) as cur,
        ):
            row = cur.fetchone()
        if row is None:
            return None, False
        rd = dict(row)
        return _num(rd.get("main_net_inflow_pct")), rd.get("source_vendor") in DC_READ_VENDORS
    except Exception as e:  # noqa: BLE001 · 资金流代理取失败 → 机械核对该项 skip(不阻断)
        logger.warning(f"trigger_scan · 资金流代理读失败 · {code} · {type(e).__name__}: {e}")
        return None, False


def _direction_health_status(direction_key: Any) -> str:
    """读 var/outputs/direction_health.json 某方向健康状态 · 缺 key/文件/方向返 'unknown'(纯降级)."""
    if not direction_key:
        return "unknown"
    try:
        data = json.loads(_DIRECTION_HEALTH_PATH.read_text(encoding="utf-8"))
        for d in data.get("directions") or []:
            if str(d.get("direction_key")) == str(direction_key):
                return str(d.get("health") or "unknown")
    except (OSError, ValueError, TypeError):
        return "unknown"
    return "unknown"


# DEC-162 P3-6 · exclude 扫描不可用哨兵(区别于 None=已核无命中 / str=命中关键词)
_EXCLUDE_SCAN_UNAVAILABLE = "__exclude_scan_unavailable__"


def _is_sell_leg(ftrig: dict[str, Any]) -> bool:
    """卖出侧的腿(纯函数)· W5j 回修 1 起 = 台账层共用判法 `judge_leg_side` 的求值方向(三个扫描器同一个函数)."""
    from src.db import trigger_ledger as _tl

    return _tl.judge_leg_side(ftrig).eval_side == "sell"


def _stop_line(stop: float | None, ftrig: dict[str, Any]) -> str:
    """执行卡的止损那一句 · 必须把**口径**说出来(DEC-173 批4 F3(b))

    ISSUE-19 ② 原文:止损口径丢失后「若被按盘中口径执行会造成**不该发生的止损**」。
    卡是用户照着做的那张纸 —— 只写一个数字 178 而不说(略),
    等于把这个生死判断留给执行的人临场猜。
    未声明时明写兜底口径(卖出腿兜底盘中 · DEC-328 ①;其余兜底收盘),**不假装是作者选的**。
    """
    if stop is None:
        return "未写"
    from src.core.exec_card import render_stop_basis_label

    # DEC-245 8.2:口径标签走 `exec_card.render_stop_basis_label` 单一渲染口(卡二 / 卡三同一份)
    line = f"{stop}({render_stop_basis_label(ftrig.get('mechanical_checks'), sell_down=_is_sell_leg(ftrig))})"
    # 🔴 DEC-308 ①(2026-10-27):买腿止损被 DEC-291 放宽到下限 ⇒ 并印庭结构位(只作读数)—— 面板 / 剧本印的是庭价,
    #    卡上只印下限价 ⇒ 同一只票你看到两个止损对不上;仓位与离场按下限,庭价跌破是资金假设读数(执行官裁量)
    _mc = ftrig.get("mechanical_checks")
    _svf = _mc.get("stop_vol_floor") if isinstance(_mc, dict) else None
    if isinstance(_svf, dict) and _svf.get("reason") == "widened_to_floor":
        _cs = _svf.get("court_stop", _svf.get("original_stop"))
        if _cs is not None:
            line += f" · DEC-291 下限 · 庭结构位 {_cs}(跌破只作读数 · DEC-308)"
    return line


def _stop_head(ftrig: dict[str, Any]) -> str:
    """止损行的行首词 · 持仓止损腿印「🛡️ 持仓止损」,其余照旧「止损」(2026-10-09 ⑥(c)).

    卖出侧审视 §1:XXXXXX 的「止损 N」与尾盘买单卡三上的「隔夜止损 −6%」同叫止损,读的人分不清;
    判据单一渲染口 `exec_card.sell_stop_tag`(卡三同一份)。
    """
    from src.core.exec_card import sell_stop_tag

    return sell_stop_tag(ftrig) or "止损"


def _realize_pair_line(ftrig: dict[str, Any]) -> str | None:
    """兑现腿卡面一行「🎯 兑现腿:目标 44.00 · 到 43.78 即卖」· 非兑现腿 ⇒ None.

    2026-10-09 检查优化官 ⑥(b)(卖出侧审视 §1):触发价 = 目标 ×(1−ε)(DEC-213 §1.1 回让),
    卡上只印触发价,同花顺 / 卡一印的是目标 ⇒ 读的人看到「两个兑现价」。两个数都读腿上的
    (`exec_card.realize_price_pair` 单一渲染口),不在卡面重算 ε。
    """
    from src.core.exec_card import realize_price_pair

    pair = realize_price_pair(ftrig.get("mechanical_checks"), ftrig.get("value"))
    if pair is None:
        return None
    return f"🎯 兑现腿:{pair}(触发价 = 目标回让 ε · DEC-213 §1.1 · 防限价挂在目标上方卖不掉)"


def _evaluate_mechanical_checks(
    mc: dict[str, Any] | None,
    *,
    vol_ratio: float | None,
    capital_flow_pct: float | None,
    capital_flow_dc_fill: bool = False,
    exclude_hit: str | None,
    direction_status: str,
    quote_facts: dict[str, float | None] | None = None,
    stop_price: float | None = None,
    is_sell: bool = False,
) -> dict[str, Any]:
    """DEC-161 B3 · 4 项旋钮 + 裁决庭条件语言核对(纯函数 · 单测).

    返 {passed, results[], first_fail, skipped[], unchecked[]}。每项 status:
      pass / fail / skip(**旋钮**数据缺 → skip · 不误判失败致假降级 · 哲学「漏机会 > 骚扰」)
      / **unchecked**(批2 B-2 · **裁决庭写的条件**盘中扳机核不了 —— 如实记,绝不静默跳过)
    passed = 无任一 fail(unchecked 不算 fail:核不了 ≠ 不通过,那是替人否决)。
    is_sell:四项旋钮问的是「现在买不买得」,卖出腿上未达线只记 `note`(印读数 · 不算 fail);庭写的条件照核。
    """
    mc = mc or {}
    results: list[dict[str, str]] = []

    def add(name: str, status: str, detail: str) -> None:
        results.append({"name": name, "status": status, "detail": detail})

    # ① 量比 ≥ 阈值(在手 · iFinD `vol_ratio`)
    # ⚠️ DEC-173 批3 A2 顺手治(2026-08-08 真核 · 与 ISSUE-11「双键名」同族):
    #   32 条带 mechanical_checks 的存量里 **13 条写的是 `volume_ratio_min`**,而本处只认
    #   `vol_ratio_min` ⇒ LLM 写的阈值被静默丢弃、悄悄退回默认 1.0(比写的更松,
    #   方向上偏「多放行」不偏「多拦截」,所以从没炸出来过 —— 正是最难发现的那类)。
    #   治法同 ISSUE-11:双键名都认,不改写入侧(旧行不用回填)。
    vmin = _num_or(
        mc.get("vol_ratio_min")
        if mc.get("vol_ratio_min") is not None
        else mc.get("volume_ratio_min"),
        _EXEC_VOL_RATIO_MIN_DEFAULT,
    )
    if vol_ratio is None:
        add("量比", "skip", "量比数据缺(实时行情未返)")
    elif vol_ratio <= 0:
        add("量比", "skip", f"量比 {vol_ratio:.2f} = 未就绪哨兵值(开盘瞬间尚未算出 · 非真值)")
    elif vol_ratio >= vmin:
        add("量比", "pass", f"量比 {vol_ratio:.2f} ≥ {vmin:.2f}")
    else:
        add("量比", "fail", f"量比 {vol_ratio:.2f} < 阈值 {vmin:.2f}")
    # ② 主力资金流非大幅流出(EOD 代理 · 净占比 %)
    omax = _num_or(mc.get("max_net_outflow_pct"), _EXEC_MAX_NET_OUTFLOW_PCT_DEFAULT)
    # DEC-254:iFinD 断供日该行是东财补位行 ⇒ 口径写在脸上(阈值照用 · 个股层对账符号一致 91%)
    _cf_tag = " · 东财替代日" if capital_flow_dc_fill else ""
    if capital_flow_pct is None:
        add("主力资金流", "skip", "个股资金流(EOD)无数据")
    elif capital_flow_pct <= omax:
        add(
            "主力资金流",
            "fail",
            f"主力净流入净占比 {capital_flow_pct:.1f}% ≤ 大幅流出阈 {omax:.1f}%(EOD 代理{_cf_tag})",
        )
    else:
        add(
            "主力资金流",
            "pass",
            f"主力净流入净占比 {capital_flow_pct:.1f}%(EOD 代理{_cf_tag} · 非大幅流出)",
        )
    # ③ 当日无 exclude 级公告(cls_telegraph exclude 词库 · 平移打板 feed 复用)
    # ⚠️ DEC-162 P3-6(2026-07-12)· exclude 扫描失败(cls_telegraph 读错)传 sentinel → skip · 不假称「无利空」:
    #   旧:读失败 _compute_exclude_frozen 返 {} → 非冻结 code exclude_hit=None → ③ 恒 pass「无利空」·
    #   监控故障日给执行卡虚假「无利空」保证。治本:读失败传 _EXCLUDE_SCAN_UNAVAILABLE → ③ skip(未确认)。
    # 🔴 DEC-223:本项从「冻结的补充说明」升为**唯一的利空闸**(整 code 冻结已退役)。
    #   词表由 `exclude`(feed 噪声档)换成 `hard_negative`(强利空档),归因由整条改**句级**。
    if exclude_hit == _EXCLUDE_SCAN_UNAVAILABLE:
        add("利空公告", "skip", "强利空扫描本轮不可用(快讯/公告读失败 · 未确认无利空)")
    elif exclude_hit:
        add("利空公告", "fail", f"当日强利空命中「{exclude_hit}」(句级归因 · 快讯+公告)")
    else:
        add("利空公告", "pass", "当日无强利空命中(hard_negative 词表 · 句级归因 · 已核)")
    # ④ 方向结构完整(读 direction_health.json · 10-18 起只核 ⓪ key_stocks / weight 缺失 · ② 资金流告警撤 · 审计 D-1)
    if direction_status == "alert":
        add(
            "方向结构完整",
            "fail",
            "所属方向结构缺失(key_stocks 为空 / weight 为 NULL · direction_health ⓪)",
        )
    elif direction_status in ("ok", "warn"):
        add("方向结构完整", "pass", f"所属方向结构完整(direction_health={direction_status})")
    else:
        add("方向结构完整", "skip", "方向结构状态未知(无 direction_key / 无对账文件)")

    if is_sell:
        for _knob in results:
            if _knob["status"] == "fail":
                _knob["status"] = "note"

    # ⑤ 裁决庭写的条件语言 `all`(批2 B-2 ·用户2026-08-09 拍板 ③′)
    _eval_court_conditions(mc, quote_facts or {}, stop_price, add)

    first_fail = next((r["detail"] for r in results if r["status"] == "fail"), None)
    skipped = [r["name"] for r in results if r["status"] == "skip"]
    unchecked = [r["name"] for r in results if r["status"] == "unchecked"]
    return {
        "passed": first_fail is None,
        "results": results,
        "first_fail": first_fail,
        "skipped": skipped,
        "unchecked": unchecked,
        "quote_facts": dict(quote_facts or {}),  # 渲染层复用(距板行)· 不再发一次实时行情请求
    }


_SCAN_EVALUABLE_METRICS = {
    "price": "price",
    "low_price": "low",
    # 🔴 `#527`(2026-09-10)· 当日涨跌幅 —— 突破腿的**追高上限**(`above V` + `pct_chg <= X`:一字高开不追)。
    #   此前不在本表 ⇒ 这类条款一律 `unchecked`,而 `unchecked` **不算 fail** ⇒ 上限写了等于没写,
    #   突破腿照样在一字板上 fire。事实本来就在同一次实时行情里(`change_pct` 涨跌幅 %),
    #   与 `plan_triggers.TAIL_METRICS_LIVE` 的 `pct_chg` 同义同单位(%)。
    "pct_chg": "change_pct",
    # DEC-273 Q3(2026-10-08):当日开盘价(原为现价别名)· 派发时机械核对也按开盘价核
    "open_price": "open",
    "days_since_arm": "days_since_arm",
    "bars_since_fire": "bars_since_fire",
    **{m: m for m in _READING_METRICS},
}  # metric → quote_facts 键
_COND_OPS = {">", ">=", "<", "<="}


def _has_open_gate(mechanical_checks: Any) -> bool:
    """腿的条件里有没有 `open_price` 条款(DEC-273 Q3 · 纯函数)."""
    conds = (mechanical_checks or {}).get("all") if isinstance(mechanical_checks, dict) else None
    return isinstance(conds, list) and any(
        isinstance(c, dict) and str(c.get("metric") or "") == "open_price" for c in conds
    )


def open_gate_violations(mechanical_checks: Any, open_px: float | None) -> list[str]:
    """`open_price` 条款逐条按**当日开盘价**核 · 返不满足的条款串(纯函数 · DEC-273 Q3).

    开盘价取不到(None / ≤0 未就绪)⇒ 返 [](不拦 · 交派发时机械核对如实记 unchecked)。
    """
    if open_px is None or float(open_px) <= 0:
        return []
    conds = (mechanical_checks or {}).get("all") if isinstance(mechanical_checks, dict) else None
    bad: list[str] = []
    for c in conds if isinstance(conds, list) else []:
        if not isinstance(c, dict) or str(c.get("metric") or "") != "open_price":
            continue
        op, v = str(c.get("op") or ""), _num(c.get("value"))
        if v is None or op not in _COND_OPS:
            continue
        ok = {">": open_px > v, ">=": open_px >= v, "<": open_px < v, "<=": open_px <= v}[op]
        if not ok:
            bad.append(f"开盘 {open_px:g} 不满足 open_price {op} {v:g}")
    return bad


#: 灾难保护闸门槛 = 该票涨跌停幅度 × 此系数(DEC-175 §6.4 ·用户2026-08-11 拍板 80%)
DISASTER_FUSE_LIMIT_RATIO = 0.80


# rule:trigger.sell_down_basis_default
def stop_basis_gate(
    ftrig: dict[str, Any],
    quote_facts: dict[str, float | None],
    code: str,
    *,
    name: str | None = None,
) -> tuple[bool, str]:
    """止损双闸的**消费侧**判据(DEC-175 §6.4)· 返 (盘中是否放行, 说明)· 纯函数.

    ## 双闸是一条腿 + 两种口径,不是两条腿

    「止损」底下压着两件用途不同、频率差几个数量级的事:**论点证伪闸**(判断对不对 ·
    收盘口径 · 常态)与**灾难保护闸**(还活不活得下来 · 盘中口径 · 极罕见)。
    初版实现给每条止损腿自动补一条灾难闸腿,被端到端验证推翻:
    `uq_trigger_ledger_armed_identity` = (code, armed_by, trigger_type, arm_side)
    ⇒ 两条腿身份相同,灾难闸**覆盖**常规闸,常规止损被吃掉 —— 比不修更糟。
    ⇒ 正确形态 = **一条腿**,消费侧按 `stop_basis` 用不同口径:
      - 盘中扫描(本函数):`close` 口径的腿**不因现价跌破就触发**,须同时满足灾难条件
      - 14:48 尾盘扳机:那时 price 已接近收盘 ⇒ 常规口径自然生效(不经本闸)

    ## 合取条件是核心

    灾难条件 = `当日最低 ≤ 止损位` **AND** `当日跌幅 ≤ −(涨跌停幅度 × 80%)`。
    **单纯插针不会伴随接近跌停的日跌幅,真正的崩塌一定会** —— 这一条把「针」和「塌」
    分开了,不需要拍任何主观阈值。接近跌停还意味着流动性正在消失,那正是收盘口径
    唯一救不了的场景。

    `intraday` 口径(作者显式声明盘中触及即算)与非止损腿一律直接放行,不受本闸约束。
    数据缺失时**放行**(与 low_price 棘轮同纪律:核不了不替人否决 · 漏机会 > 骚扰)。
    """
    from src.mcp_servers.trade_plan_tools import effective_stop_basis

    stop = _num(ftrig.get("stop_price"))
    _mc0 = (
        ftrig.get("mechanical_checks") if isinstance(ftrig.get("mechanical_checks"), dict) else {}
    )
    if stop is None and str((_mc0 or {}).get("stop_basis") or "").lower() != "close":
        return (
            True,
            "",
        )  # 不是止损腿(没有止损价也没明写收盘口径 · DEC-328 ① 明写 close 的卖腿往下走收盘闸)
    from src.db import trigger_ledger as _tl_gate

    # ⚠️ fail-closed:`_is_buy_side("")` 默认返 True(无卖出标记=买),而缺 action 文本的
    #   腿多为卖出保护腿 —— 空文本放行 = 保护闸裸奔。故必须**判得清是买**才放行。
    # W5j 回修 1:判法换成台账层共用的 `judge_leg_side`(腿型 / 写方 / arm_side 压过文案)·
    #   只认 `side == 'buy'`(判不清 `unknown` 照旧不放行 = 原 fail-closed)
    if _tl_gate.judge_leg_side(ftrig).side == "buy":
        return True, ""  # 买入侧进场腿 · 即时触发(本闸只管卖出/止损侧)
    if str(ftrig.get("type") or "").lower() == "above":
        return True, ""  # 上穿卖腿 = 兑现 / 中继 · 到价即响(本闸只管下穿止损)
    # 🔴 DEC-328 ①(2026-11-06):走到这里的都是**卖出侧下穿腿** ⇒ 未声明口径兜底盘中(只有庭明写 close 才进收盘闸)
    basis, _declared = effective_stop_basis(ftrig.get("mechanical_checks"), sell_down=True)
    if basis != "close":
        return True, ""  # 盘中口径(声明的或卖出下穿腿的兜底)· 即时触发
    _lvl = _num(ftrig.get("value"))
    if _lvl is not None and _lvl > 0:
        stop = _lvl
    if stop is None:
        return True, ""  # 明写收盘但没有线可量 ⇒ 不替人否决
    from src.core.board_rules import limit_pct

    # 11-07 收尾:板幅认 ST / 未股改要名字(S 字头恒 5% · 按 10% 算 ⇒ 跌幅到不了 −8% ⇒ 这只的灾难闸永远不响)
    lim = limit_pct(code, name)
    low, pct = quote_facts.get("low"), quote_facts.get("change_pct")
    if not lim or low is None or pct is None:
        return True, ""  # 核不了不替人否决(数据缺失放行 · 与 low_price 棘轮同纪律)
    threshold = -lim * DISASTER_FUSE_LIMIT_RATIO * 100
    if low <= stop and pct <= threshold:
        return True, f"灾难闸命中:当日最低 {low} ≤ 止损 {stop} 且跌幅 {pct:.2f}% ≤ {threshold:.1f}%"
    return False, (
        f"止损口径=收盘 ⇒ 盘中不触发(当日最低 {low} vs 止损 {stop} · 跌幅 {pct:.2f}% vs "
        f"灾难闸 {threshold:.1f}%)· 收盘是否真跌破由 14:48 尾盘扳机判"
    )


def _eval_court_conditions(
    mc: dict[str, Any],
    facts: dict[str, float | None],
    stop_price: float | None,
    add: Any,
) -> None:
    """把 `mechanical_checks.all` 逐条核一遍;核不了的如实记 `unchecked`(绝不静默跳过)."""
    from src.fetch.plan_triggers import METRIC_ALIASES

    conds = mc.get("all")
    if not isinstance(conds, list):
        return
    for c in conds:
        if not isinstance(c, dict):
            continue
        raw = str(c.get("metric") or "")
        metric = METRIC_ALIASES.get(raw, raw)  # 求值前归一(批2 B-1 · 与 kill_materialize 同法)
        op, value = c.get("op"), _num(c.get("value"))
        label = f"条件 {raw}{op}{c.get('value')}"
        fact_key = _SCAN_EVALUABLE_METRICS.get(metric)
        if fact_key is None or op not in _COND_OPS or value is None:
            add(label, "unchecked", f"{label} · 盘中扳机核不了(非价格域 / 写法不可读)· 未否决")
            continue
        actual = facts.get(fact_key)
        if actual is None:
            add(label, "unchecked", f"{label} · 实时行情未返该值 · 未否决")
            continue
        ok = (
            (op == ">" and actual > value)
            or (op == ">=" and actual >= value)
            or (op == "<" and actual < value)
            or (op == "<=" and actual <= value)
        )
        basis = (
            "盘中最低口径"
            if metric == "low_price"
            else (
                "读数口径(intraday_readings_5min 最新行)"
                if metric in _READING_METRICS
                else (
                    "当日涨跌幅口径(%)"
                    if metric == "pct_chg"
                    # DEC-273 Q3(2026-10-08):open_price = 当日开盘价(不再是现价别名)· 标签跟着改
                    else ("当日开盘价口径" if metric == "open_price" else "现价口径")
                )
            )
        )
        detail = f"{raw}={actual:g}({basis})· 需{op}{value:g}"
        if ok:
            add(label, "pass", detail)
            continue
        same_line = stop_price is not None and abs(float(stop_price) - value) < 1e-9
        extra = (
            " · ⚠️ 与止损同为一条线,但**止损走收盘口径、本项走盘中最低口径**"
            "(瞬时下影 wick 还是趋势破位,执行官判断)"
            if same_line and metric == "low_price"
            else ""
        )
        add(label, "fail", detail + extra)


def _checks_summary_line(verdict: dict[str, Any]) -> str:
    """核对结论行 —— **「机械核对全过」只在真全过时才印**(批2 B-2 · R1 §1 指出的文案问题).

    原文案对 4 项旋钮成立、对裁决庭写的条件不成立,而看卡的人分不出来。
    """
    results = verdict.get("results") or []
    passed = [r for r in results if r["status"] == "pass"]
    unchecked = [r for r in results if r["status"] == "unchecked"]
    # 🔴 2026-09-02 · PLAN 1.16 / DEC-210(L1 F-10)· `skip` 也算「没核成」。
    #   原判据只数 `unchecked` ⇒ 09-01 那张卡 2 项 skip(量比 / 方向健康)照印
    #   「机械核对全过」,而同一张卡下面又写着「⚠️ 跳过:量比 / 方向健康」——
    #   **卡自己跟自己打架**,而看卡的人只会记住「全过」两个字。
    #   两者的区别(unchecked = 庭写的条件盘中核不了 / skip = 数据缺)对**看卡的人**
    #   不改变任何动作:都是「这一项没有人替你看过」。⇒ 文案层合并计数,明细仍分开列。
    missed = unchecked + [r for r in results if r["status"] == "skip"]
    body = " / ".join(r["detail"] for r in passed) or "(无可核项)"
    if notes := [r["detail"] for r in results if r["status"] == "note"]:
        body += " · 读数(卖出腿不拦):" + " / ".join(notes)
    if not missed:
        return "机械核对全过:" + body
    # 名字不在这一行列(下面「⚠️ 跳过…」那行会逐个列出)—— 同一份名单印两遍是噪声,
    # 而这里要的是**一眼看得见的分子分母**:核了几项、有几项没人替你看过。
    return (
        f"⚠️ 本卡核了 {len(passed)} 项 · **跳过 {len(missed)} 项(缺数 / 核不了)**"
        "· 未否决,执行官判断:" + body
    )


# 🪦 W5j(2026-11-23):买腿执行卡的权益折股(`_account_equity_for`)与现金可行性核对(DEC-215 §1.2 · `_cash_check_line` /
#    `_cash_facts_for_buy_leg` / `_SQL_FIRED_UNBOOKED_TODAY`)随 executable 买腿退场删。


# 🪦 W5j:买腿执行卡 / 复核卡的「RR 按现价」行(`_rr_at_fire_line_safe`)随 executable 买腿退场删
# 🪦 DEC-338 最后一轮清扫:执行卡流动性读数行(`_liquidity_line`)与上破买腿按现价重算资格行(`requalify_line` ·
#    `_REQUALIFY_MIN_MOVE`)已无生产调用方,连登记表执行点一起删


# 🪦 W5j:买腿执行卡 / 复核卡的「已持 vs 预案目标」行(`_held_vs_target_line_safe`)随 executable 买腿退场删


# 🔴 `_decision_cycle_context` 已于 2026-09-08 提升到 `core.exec_card.decision_cycle_context`
#    (`pending_work #451`)—— 它原是本模块私有函数,于是 D0 卡面段**只长在执行卡与就绪包上**,
#    两条扳机卡(09:26 卡二 / 14:48 卡三)印不出主力周期段(首夜 N8 只半绿)。
#    **这里不留第二份实现**(同一概念两份实现,本项目已栽过四次)。


def _latest_reading_facts(code: str) -> dict[str, float | None]:
    """当日读数表最新行的九个读数(⑧-4 词表)· 读失败 ⇒ 空(条件 unchecked · 留 warning)."""
    from src.fetch.intraday_readings import latest_facts

    try:
        with db_session() as conn:
            return latest_facts(conn, code, today_cn())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"trigger_scan · 读数表取数失败 · {code} {type(e).__name__}: {e!s:.100}")
        return {}


def _cycle_lines_for(ftrig: dict[str, Any]) -> list[str]:
    """执行卡 / 复核卡的「主力周期段」+「证伪条款」+「兑现依据 + T」行 —— 走**共用**渲染口(#451 · DEC-245 8.2)."""
    from src.db import trigger_ledger as tl_db

    return cycle_lines_for_decision(
        ftrig.get("source_decision_id"),
        buy_side=tl_db.judge_leg_side(ftrig).eval_side == "buy",  # W5j 回修 1 · 共用判法
    )


# 🪦 W5j:买腿成交优先级 `#k`(`_fill_priority_for` · 只给现金核对行用)随 executable 买腿退场删


# rule:t1.share_based
def t1_sell_quota(code: str, account_id: str = "main") -> dict[str, float | None]:
    """🔴 DEC-213 §1.1 / PLAN 4.9 · 该票**今日可卖份额**(执行卡层的 T+1 口径 · 2026-09-03).

    返回 `{'held', 'locked', 'sellable'}`;判据本体在 `holdings.sellable_shares_today`
    ——**不在这里另写一份**(两处各写一份 T+1 判据,迟早只改一处;2026-08-30 卡三那次
    漏闸就是这么来的)。

    读失败 / 无持仓行 ⇒ 三个键全 None ⇒ 调用方按「不拦、卡上仍印 T+1 纪律」处理
    (诚实降级 · 与旧行为一致:执行权在人,机器查不动时不替人否决)。
    """
    from src.db.holdings import sellable_shares_today

    try:
        with db_session() as conn:
            return sellable_shares_today(conn, code=code, account_id=account_id)
    except Exception as e:  # noqa: BLE001 · T+1 查询失败 → 不拦(诚实 · 卡上仍提示 T+1 纪律)
        logger.warning(f"trigger_scan · T+1 份额查询失败 · {code} · {type(e).__name__}: {e}")
        return {"held": None, "locked": None, "sellable": None}


def _t1_sell_blocked(code: str, account_id: str = "main") -> bool:
    """DEC-074 T+1 硬闸(执行卡层保持)· **整仓不可卖**才为真(PLAN 4.9 改份额口径).

    🔴 变的是分母不是纪律:旧口径 `last_buy_date >= today` 是持仓级 ⇒ 今日加仓 100 股
    会让昨仓 N 股在卡上一起被标「不可执行」,而同一张卡的 guidance 又写着
    「卖昨仓 · 今仓不可卖」(lane-L2 F-10:**卡面与判据自相矛盾**)。
    现在只有 `sellable <= 0` 才算整仓封锁;部分可卖时卡上印「今日可卖 N 股」(见 `_t1_quota_line`)。
    """
    q = t1_sell_quota(code, account_id)
    sellable = q.get("sellable")
    if sellable is None:
        return False  # 查不动 ⇒ 不拦(诚实降级 · 与旧行为一致)
    return sellable <= 0


def _t1_quota_line(q: dict[str, float | None]) -> str | None:
    """卡面「今日可卖 N 股」行(PLAN 4.9)· 无今日买入 / 判不了 ⇒ None(不制造噪声)."""
    locked, sellable, held = q.get("locked"), q.get("sellable"), q.get("held")
    if locked is None or sellable is None:
        return None
    if locked == float("inf"):
        return (
            "⛔ T+1:今日有买入但**该笔条目没记股数** ⇒ 算不出今日可卖多少 · "
            "整仓按不可卖处理(fail-closed · DEC-074)· 回报成交时补 quantity_shares 可解"
        )
    if locked <= 0:
        return None  # 今天没买过 ⇒ 整仓可卖,不需要这一行
    held_txt = f" / 持有 {held:,.0f} 股" if held is not None else ""
    return (
        f"⚠️ T+1 份额:**今日可卖 {sellable:,.0f} 股**(今日买入锁定 {locked:,.0f} 股{held_txt})"
        f" · 昨仓照常可卖(DEC-074 enforce 不变 · 分母按份额 · DEC-213 §1.1)"
    )


def _compute_hard_negative_hits(
    armed: list[dict[str, Any]], kw: dict[str, Any]
) -> dict[str, str] | None:
    """窗内(上一交易日 15:00 → 现在)**强利空**命中的 armed code → {code: 命中词}(DEC-223 · 原 `_compute_exclude_frozen`).

    窗口 2026-10-31 起不再是「今天这一个自然日」:周五盘后与整个周末发的公告 / 快讯,周一也要进窗(见函数体注释)。

    ## 它和旧版差在哪(三处 · 每一处都有实测)

    | | 旧(DEC-161 B4) | 新(DEC-223) |
    |---|---|---|
    | 词表 | `exclude`(**feed 噪声档** · 14 词) | `hard_negative`(**强利空档** · 11 词 · 真子集) |
    | 归因 | 整条全文命中 ⇒ 该行 `matched_codes` **全部**连坐 | 句级归因(`news_attribution`) |
    | 源 | 只读 `cls_telegraph`(**快讯**) | + `company_announcement`(**公告**) |

    🔴 **第三处是同族缺陷的第三次复发**:卡面与本函数原注释都写「利空**公告**」,
    读的却是快讯。`docs/HANDOFF_SEMANTICS.md` §「段3 名字说公告、实际只读 cls_telegraph」
    登记过一次并修过(新增段4 读 `company_announcement`),`council_watchdog._read_overnight_facts`
    也已补读(它的注释写着「`readiness_sentinel_job` 只读了快讯,这里补上」)——
    **只有这条路径漏修了**。

    ## 实测(2026-09-09 · 54 张历史冻结卡全量重放)

    仍命中 **3** 张(全部「解禁」· 真利空)· 不再命中 **51** 张(94%),其中:
    · 「跌停」48 张 —— 午评/收评综述连坐(内蒙一机 600967 在文中是「涨幅居前」,
      而「跌停」说的是隔着两个句号的三人行 / 出版传媒)
    · 「减持」1 张 —— 欧科亿 688308 实为「社保基金新进股…持股量居前」(**利好**)
    · 「亏损」1 张 —— 宁德时代 300750 实为「宁德时代日赚 2.4 亿」(**在夸它**,亏损说的是下游车企)

    Returns:
        {code: 命中词};无命中 → {}(已核)。
        ⚠️ 读错 → None(扫描不可用 · ≠「已核无命中」· DEC-162 P3-6 语义不变)——
        caller 据此让机械核对 ③ skip,不因监控故障给执行卡假「无利空」保证。
    """
    words = kw.get("hard_negative") or []
    exemptions = kw.get("hard_negative_exemptions") or {}
    if not armed or not words:
        return {}
    names: dict[str, str | None] = {}
    for a in armed:
        c = str(a.get("code") or "")
        if c and c not in names:
            names[c] = a.get("name")
    codeset = set(names)
    # 🔴 2026-10-31 · 数据彻查 T8 · 窗口 = **上一交易日 15:00(北京)到现在**,不是「今天这一个自然日」:
    #   旧口径 `publish_ts::date = 今天` / `ann_date = 今天` ⇒ 周一看不到周五盘后与整个周末发的利空公告 / 快讯(周五盘后公告
    #   `ann_date` 记周六 · 周一盘中冻结腿时它们已在库里却被排除在窗外),平日同理看不到昨天盘后的。
    #   窗起点复用 `overnight_scan._overnight_window_start`(隔夜扫描 / 09:00 放行档同一把尺 · 不另立第二个窗口定义);
    #   公告时刻取 `COALESCE(published_at, ann_date)`(与 `council_watchdog._read_overnight_facts` 同写法)。
    from src.fetch.overnight_scan import _overnight_window_start

    since = _overnight_window_start(now_cn())
    try:
        with db_session() as conn:
            with conn.execute(
                "SELECT title, content, matched_codes, source FROM cls_telegraph "
                "WHERE publish_ts >= %s AND matched_codes IS NOT NULL "
                "  AND array_length(matched_codes, 1) > 0",
                (since,),
            ) as cur:
                cls_rows = [dict(r) for r in cur.fetchall()]
            # 🔴 DEC-223 · 补交易所正式公告(卡面说「公告」就要真读公告 · 见 docstring 第三处)
            with conn.execute(
                "SELECT code, title FROM company_announcement "
                "WHERE code = ANY(%s) AND COALESCE(published_at, ann_date::timestamptz) >= %s",
                (list(codeset), since),
            ) as cur:
                ann_rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读失败 → 返 None 标不可用(P3-6 语义不变)
        logger.warning(f"trigger_scan · 强利空扫描读库失败 · {type(e).__name__}: {e}")
        return None
    from src.core.news_bilingual import match_text
    from src.fetch.news_entities import attribution_n, foreign_title_codes

    hits: dict[str, str] = {}
    for r in cls_rows:
        # 🔴 DEC-230 §6.23:外媒行 = 英文原文 + 中文规范词 · 只认标题主体(正文被提及不冻结)
        text = match_text(r.get("title"), r.get("content"), r.get("source"))
        mc = r.get("matched_codes") or []
        subjects = foreign_title_codes(r.get("source"), r.get("title"))
        for c in mc:
            if c not in codeset or c in hits:
                continue
            if subjects is not None and c not in subjects:
                continue
            n = attribution_n(r.get("source"), r.get("title"), c, mc)
            hit = attribute_negative(text, c, names.get(c), n, words, exemptions)
            if hit:
                hits[c] = hit
    for r in ann_rows:  # 公告天然单股 ⇒ matched_codes_n=1(整条归因)
        c = str(r.get("code") or "")
        if c in hits:
            continue
        hit = attribute_negative(str(r.get("title") or ""), c, names.get(c), 1, words, exemptions)
        if hit:
            hits[c] = hit
    return hits




#: 「卖一半」语义的出场角色:兑现腿(DEC-213 §1.1)与 R1 浮盈保护腿(DEC-278 ④)· 卡标题印「卖出 50%」、量行印股数
_HALF_SELL_ROLES: frozenset[str] = frozenset({"realize", "profit_guard"})
#: 按比例卖的出场角色(量行印「卖出 N 股」)= 「卖一半」两条 + 尾盘分批腿(DEC-262 C7 · 卖 25% · 14:48 卡三)
_PARTIAL_SELL_ROLES: frozenset[str] = _HALF_SELL_ROLES | {"retail_takeover_tail"}
#: 全清语义的出场角色:止损腿 / 到期腿(DEC-213 §1.1 B / C · 10-09 回测基线 B0「止损 / 时间腿全清」)· 量行印「卖出全部 N 股」
_FULL_EXIT_ROLES: frozenset[str] = frozenset({"stop", "time", "disaster"})
_PARTIAL_ROLE_WORD = {
    "profit_guard": "浮盈保护",
    "realize": "兑现",
    "retail_takeover_tail": "尾盘分批",
}


def _exit_role(ftrig: dict[str, Any]) -> str | None:
    """这条腿在出场结构里的角色(`realize` / `stop` / `time`)· 非出场结构腿返 None.

    读的是落库时写进 `mechanical_checks.exit_structure.role` 的那一格
    (`trade_plan_tools.build_exit_structure_on_fill` 唯一写方)——
    **不从腿名反推**:`strength_exit` 也可能是做T 的冲高卖出腿,两者卡面语气不同。
    """
    mc = ftrig.get("mechanical_checks")
    if not isinstance(mc, dict):
        return None
    es = mc.get("exit_structure")
    if not isinstance(es, dict):
        return None
    role = str(es.get("role") or "").strip()
    return role or None


#: 结构止损 / 灾难止损的腿名(派工单 CFIX 第 2 条 · 与 `holding_stops.STRUCTURE_LEG_NAMES` + 灾难腿同一组)
_STOP_LEG_NAMES: tuple[str, ...] = ("conditional_exit", "intraday_stop", "disaster_stop")


# rule:stop.two_kinds
def _is_stop_leg(ftrig: dict[str, Any]) -> bool:
    """这条腿是不是结构止损 / 灾难止损(纯函数 · 派工单 CFIX 第 2 条)= 卖出侧下穿腿 ∧(角色 `stop` / `disaster` ∨ 止损腿名).

    它们「到价」的事实以扫描那一拍为准:派发时不再拿新取的报价重核价格条款;非价格条款没过 ⇒ 腿不消耗(保持在位 · 下一拍再核)。
    """
    from src.db.trigger_ledger import DISASTER_ROLE

    if str(ftrig.get("type") or ftrig.get("trigger_type") or "") != "below":
        return False
    if _leg_side(ftrig).eval_side != "sell":
        return False
    return _exit_role(ftrig) in ("stop", DISASTER_ROLE) or str(ftrig.get("leg") or "") in (
        _STOP_LEG_NAMES
    )


def _half_leg_sibling_filled(ftrig: dict[str, Any]) -> bool:
    """同一张卖出单里**另一条**「卖一半」腿(兑现 / R1 浮盈保护)已被成交逐腿记账(`fill:` 章)⇒ True · 读失败 ⇒ False.

    🔴 DEC-278 ⑧(2026-10-09用户拍板(略)):两条腿谁先成交卖一半,另一条再响时卖光剩下的 ——
    回测(报告 §8 补跑)持有 40 日 +2.54pp vs「每次卖现持一半」+2.05pp(全样本差 0.49pp · t 4.5)。
    """
    if _exit_role(ftrig) not in _HALF_SELL_ROLES:
        return False
    tid = ftrig.get("trigger_id")
    if tid is None:
        return False
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            row = conn.execute(
                "SELECT 1 FROM trigger_ledger s JOIN trigger_ledger me ON me.trigger_id = %(tid)s "
                "WHERE s.playbook_id = me.playbook_id AND me.playbook_id IS NOT NULL AND s.trigger_id <> me.trigger_id "
                "AND s.disposed_action LIKE 'fill:%%' "
                "AND s.mechanical_checks->'exit_structure'->>'role' = ANY(%(roles)s) LIMIT 1",
                {"tid": int(tid), "roles": sorted(_HALF_SELL_ROLES)},
            ).fetchone()
        return row is not None
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 按「卖一半」印(保守 · 少卖不多卖)
        logger.warning(f"trigger_scan · 同单卖一半腿成交核对失败 · {type(e).__name__}: {e!s:.100}")
        return False


# rule:holding.realize_checkpoint
def _exec_card_title_action(ftrig: dict[str, Any], side: str, sibling_filled: bool = False) -> str:
    """卡标题里的动作词 · 兑现腿 / R1 浮盈保护腿印「卖出 50%」(DEC-213 §1.1 / PLAN 4.5 · DEC-278 ④);
    同单另一条已成交 ⇒「卖出剩余」(DEC-278 ⑧)."""
    if _exit_role(ftrig) == "realize":
        return "复核点到了"  # 派工单 C 组 C3:兑现位 = 复核点(先交执行官 · 没裁兜底卖三分之一)
    if _exit_role(ftrig) not in _HALF_SELL_ROLES:
        return side
    if sibling_filled:
        return "卖出剩余"
    mc = ftrig.get("mechanical_checks")
    es = (mc or {}).get("exit_structure") if isinstance(mc, dict) else None
    split = _num((es or {}).get("split_pct")) if isinstance(es, dict) else None
    return f"卖出 {split * 100:.0f}%" if split else side


# rule:holding.realize_checkpoint
def _sell_quantity_line(
    ftrig: dict[str, Any],
    pct: float | None,
    held_shares: float | None,
    sibling_filled: bool = False,
    code: str | None = None,
    *,
    sellable: float | None = None,
) -> str:
    """卖出侧的「量」行(PLAN 4.5)· 兑现腿印**卖出 N 股**,其余卖腿沿旧语义.

    🔑 为什么不复用 `render_position_line`:那一份算的是「要建这么大的仓 ⇒ 买几股」,
    而卖侧 `suggested_position_pct` 是 DEC-163 的**终点权重**(「减到 X%」)。
    拿终点权重去折算股数,印出来的数既不是要卖的量也不是要留的量。
    """
    role = _exit_role(ftrig)
    if role == "realize":
        # 🔴 派工单 C 组 C3(规则 `holding.realize_checkpoint`):复核点到了 ⇒ 先交执行官;没裁兜底卖持仓的三分之一(与代卖同一个取整函数)
        from src.core.position_format import sell_lot_shares
        from src.db.trigger_ledger import REVIEW_POINT_DEFAULT_SELL_FRAC

        if held_shares is None:
            return "量:复核点 · 先交执行官(必答四句)· 没裁兜底卖持仓的三分之一(持仓股数未记 ⇒ 股数算不出)"
        _rq = sell_lot_shares(
            code if code is not None else str(ftrig.get("code") or ""),
            held_shares * REVIEW_POINT_DEFAULT_SELL_FRAC,
            held_shares,
            under_lot="none",
        )
        return (
            "量:复核点 · 先交执行官(必答四句)· 没裁兜底卖持仓的三分之一 = "
            + (f"**{_rq:,} 股**" if _rq > 0 else "**不足一手 ⇒ 不卖**")
            + f"(现持 {held_shares:,.0f})"
        )
    if role in _PARTIAL_SELL_ROLES:
        mc = ftrig.get("mechanical_checks")
        es = (mc or {}).get("exit_structure") if isinstance(mc, dict) else None
        split = _num((es or {}).get("split_pct")) if isinstance(es, dict) else None
        split = split if split and 0 < split <= 1 else 0.5
        tail = ""
        if sibling_filled:
            # DEC-278 ⑧ · 两条「卖一半」腿各管原仓位一半:另一条已成交 ⇒ 本腿卖光剩下的
            _held = (
                f"{held_shares:,.0f} 股"
                if held_shares is not None
                else "现持全部(股数未记 · 按券商端持仓)"
            )
            return f"量:**卖出剩余全部 {_held}**(同单另一条「卖一半」腿已成交 · 两腿各管原仓位一半 · DEC-278 ⑧){tail}"
        if held_shares is None:
            return f"量:**{_PARTIAL_ROLE_WORD.get(role or '', '兑现')} {split * 100:.0f}%**(持仓股数未记 ⇒ 股数算不出,按券商端持仓自算){tail}"
        _what = _PARTIAL_ROLE_WORD.get(role or "", "兑现")
        _q = sell_shares(
            code if code is not None else str(ftrig.get("code") or ""), held_shares, split
        )
        _round = "" if abs(_q - held_shares * split) < 1e-6 else " · 按整手向下取整"
        return f"量:**卖出 {_q:,} 股**(现持 {held_shares:,.0f} × {_what} {split * 100:.0f}%{_round}){tail}"
    if role in _FULL_EXIT_ROLES:
        _what = {"stop": "止损", "disaster": "灾难止损"}.get(str(role), "到期")
        if held_shares is None:
            return f"量:**卖出全部**({_what}全清 · 持仓股数未记 ⇒ 按券商端持仓)"
        if sellable is not None and 0 <= sellable < held_shares:
            return (
                f"量:**卖出全部可卖 {sellable:,.0f} 股**({_what}全清 · 现持 {held_shares:,.0f} · "
                f"今日买入 {held_shares - sellable:,.0f} 股 T+1 锁定 · 次一交易日再卖)"
            )
        return f"量:**卖出全部 {held_shares:,.0f} 股**({_what}全清 · DEC-213)"
    if pct is None:
        return "量:减至预案目标权重(按现值即时推 · 卖侧腿)"
    return f"量:减至目标权重 {pct * 100:.1f}%(终点权重 · DEC-163 · 按现持股数自算卖出量)"


def sell_quantity_segment(
    code: str, mechanical_checks: object, trigger_id: object = None
) -> str | None:
    """卡三(14:48)卖出行的量段 · 与执行卡同一个渲染口 · 只给出场结构腿(比例腿 / 全清腿)· 其余 None.

    2026-10-11 检查优化官:卡三卖出行此前只印「🔴【卖出激活】票名 · 条件明细」,不印卖多少 —— 到期腿该全清、
    尾盘分批腿只卖 25%,卡上都不说。庭写的终点权重腿语义有歧义(见 `_sell_quantity_line` 末段),不在此折股数。
    """
    ftrig = {"code": code, "mechanical_checks": mechanical_checks, "trigger_id": trigger_id}
    role = _exit_role(ftrig)
    if role not in _PARTIAL_SELL_ROLES and role not in _FULL_EXIT_ROLES:
        return None
    q = t1_sell_quota(code)
    sib = trigger_id is not None and _half_leg_sibling_filled(ftrig)
    return _sell_quantity_line(
        ftrig, None, q.get("held"), sibling_filled=sib, code=code, sellable=q.get("sellable")
    )


# rule:arrival.ai_first
def _throttled_send(payload: Any, alert_key: str) -> str:
    """到价卡的飞书推送 · 一小时内同 key 只推第一次(`alerts._should_send`)· 被节流 ⇒ 不推、返 'throttled'(派工单 CFIX 补修).

    只管**推不推飞书卡**:交给 `route_card` 当 `send` 用 —— 先交执行官那条路(写到价行 · 窗到代卖)不经过它,一小时内第二次到价照样有到价行。
    """
    from src.feishu.alerts import _safe_send, _should_send

    if not _should_send(alert_key):
        logger.info(
            f"trigger_scan · 到价卡飞书推送节流(一小时内同 key 已推过)· {alert_key} · 到价行照写"
        )
        return "throttled"
    return str(_safe_send(payload, alert_key))


# rule:arrival.ai_first
def _push_execution_card(
    code: str, name: str, ftrig: dict[str, Any], last_price: float, verdict: dict[str, Any]
) -> None:
    """DEC-161 B3 · 执行卡(executable 机械核对全过 · fired 即执行 · 不要求任何重新分析).

    🔴 DEC-213 §1.1 / PLAN 4.5(2026-09-03)· **兑现腿到价 = ⚡ 卖出执行卡 · 卖出 50%**:
    标题印动作与比例、量行印「卖出 N 股」、T+1 按份额印「今日可卖 N 股」。
    这是 lane-L2 F-01 的出口 —— 在此之前「到目标位」在机械层没有任何 executable 载体,
    全史 executable **上行**卖腿 0 条,某股 07-03 盘中到 135 一张卡都没有。
    """
    from src.feishu.cards import CardPayload

    alert_key = f"trigger_exec:{code}:{ftrig.get('type')}:{ftrig.get('value')}"
    # 🔴 派工单 CFIX 补修:节流只管推不推那张飞书卡(`_throttled_send`)—— 到价行照写、照交执行官、窗到照代卖。
    #    修前这里 `if not _should_send(alert_key): return` 在 `route_card` 之前 ⇒ 同票同型同价一小时内第二次开火(腿复位后再响 ·
    #    同价两条腿)不写到价行、执行官不被叫醒、机器也不代卖(漏卖)
    # 🪦 W5j:executable 买腿已不进扫描面(`_is_executable_buy_leg`)⇒ 本卡只剩卖出侧;万一有一条显式买腿漏进来,留痕不出卡
    _side_v = _leg_side(ftrig)
    if _side_v.retired_buy:
        logger.warning(
            f"trigger_scan · {code} #{ftrig.get('trigger_id')} executable 买腿到了执行卡 —— 应在扫描面被筛掉(W5j)· 不出卡"
        )
        return
    # W5j 回修 1:方向取共用判法(判不清的 executable 腿按卖出保护腿 · `eval_side`)
    is_sell = _side_v.eval_side == "sell"
    side = "卖出"
    pct = _num(ftrig.get("suggested_position_pct"))
    stop = _num(ftrig.get("stop_price"))
    track = ftrig.get("track") or "?"
    # 批1 1.1:仓位行收进 `position_format.render_position_line` 单一真相
    # (原地拼 f"{pct:.1f}%" 把 0-1 小数当 0-100 印 ⇒ 1.8% 印成 "0.0%")
    # DEC-198/#230:卖侧腿仓位可为空(豁免 · 量按预案目标权重即时推)—— 显语义,不显「武装未写」
    # 🔴 DEC-213 §1.1 / PLAN 4.5(2026-09-03)· **兑现腿要印「卖出 N 股」而不是「仓位 X%」**:
    #   `render_position_line` 把 pct 当成「要建这么大的仓」折算股数,对卖出侧是**反的**
    #   (卖侧 `suggested_position_pct` 是 DEC-163 的**终点权重**「减到 X%」,不是这次卖多少)。
    #   兑现腿的量是可机械算的:现持股数 × 兑现比例;算不出就如实说算不出,不印一个假数。
    _t1q: dict[str, float | None] = t1_sell_quota(code)
    _sib = _half_leg_sibling_filled(ftrig)
    pos_line = _sell_quantity_line(
        ftrig,
        pct,
        _t1q.get("held"),
        sibling_filled=_sib,
        code=code,
        sellable=_t1q.get("sellable"),
    )
    t1_block = _t1_sell_blocked(code)
    # ⚠️ 批2 A-1(2026-08-09)· `design_C §2.4 规则②` 四要素:限价 / 仓位折算 / 止损 / 距板。
    #   原卡只有仓位与止损,**限价与距板整个没有**,有效期印英文枚举 `session`。
    #   真核 @2026-08-09:近 40 天 23 条 executable 腿 limit_price 字段 0/23 ⇒ 不能靠写入侧补,
    #   限价由「计划价 + 已有滑点常量」推导(见 src/core/exec_card 模块 docstring)。
    qf = verdict.get("quote_facts") or {}
    info_lines = [
        f"{side} {name}({code}) · 现价 {last_price} · {pos_line}",
        render_order_limit_line(_num(ftrig.get("value")), last_price, is_sell=is_sell),
        f"{_stop_head(ftrig)} {_stop_line(stop, ftrig)} · 轨道 {track}",  # 2026-10-09 ⑥(c) 持仓止损前缀
        render_window_line(ftrig.get("valid_window"), ftrig.get("expiry")),
    ]
    if (rp_line := _realize_pair_line(ftrig)) is not None:
        info_lines.insert(2, rp_line)  # 2026-10-09 ⑥(b) · 紧跟限价行:目标与触发两个数同屏
    if (
        pg_line := render_protective_gap_line(
            str(ftrig.get("type") or ""), _num(ftrig.get("value")), last_price, is_sell=is_sell
        )
    ) is not None:
        info_lines.insert(2, pg_line)  # 2026-10-11用户拍板 · 紧跟限价行:保护腿跳空击穿的纪律口径
    # DEC-198 A6(2026-08-21 复核补):庭在 ebb/ice 相挂的腿把「🌊 退潮相…」写进 confirm 顶行
    # (daily_council spec F2)—— 执行卡把它带出为顶行,帮人理解「为什么这腿是折半档」。
    # 警示的决策价值在挂单时已消费(target_position_pct 已折半),这里是解释价值,不改行为。
    _confirm_txt = str(ftrig.get("confirm") or "")
    if "🌊" in _confirm_txt or "退潮相" in _confirm_txt or "冰点相" in _confirm_txt:
        info_lines.insert(0, "🌊 本腿为退潮/冰点相折半腿(仓位已按 §4.05 折半 · 次日庭重估)")
    # `#854` 同族:入场 ≤ 止损 ⇒ 醒目一行(只标不拦 · 任何写口漏进来的都在这里被说清)
    if (
        _below_stop := render_entry_below_stop_line(
            is_sell=is_sell, entry_price=last_price, stop_price=stop
        )
    ) is not None:
        info_lines.insert(0, _below_stop)
    if (
        board := render_board_distance_line(last_price, qf.get("limit_up"), qf.get("limit_down"))
    ) is not None:
        info_lines.append(board)
    # 🔴 PLAN 1.16 / DEC-210(L1 F-10)· 跳空上穿标记 —— #1604 那种「首扫对开盘价 fire」
    #   在卡上此前一个字都没有,而它与「盘中突破确认」是两笔不同的下注。只标不拦。
    if (
        gap_line := render_gap_open_above_line(
            str(ftrig.get("type") or ""), _num(ftrig.get("value")), qf.get("open"), is_sell=is_sell
        )
    ) is not None:
        info_lines.append(gap_line)
    # ⚠️ DEC-176 §6.6(2026-08-11用户拍板)· 盘面上下文 = **信息不是闸**。
    #   实测大盘状态压倒性地决定做T 结果(全天 <−2.5% 那档正T 胜率 16~20%),但开盘看不出来
    #   ⇒ 做不了机械闸;而扳机是盘中触发的,碰线那刻大盘走了多少是**已知事实** ⇒ 印上去零成本。
    #   刻意不写「建议放弃/执行」——那会变成没有证据的软闸(哲学 1:判断留给人)。
    if (
        mkt := render_market_context_line(code, qf.get("change_pct"), _index_ctx_cached())
    ) is not None:
        info_lines.append(mkt)
    # 🪦 W5j:买入行(入场带 · 开火价重算资格 · RR · 现金 · 流动性 · 已持对目标)随 executable 买腿退场删
    info_lines.append(_checks_summary_line(verdict))
    # PLAN 1.16:明细行同时列 skip(数据缺)与 unchecked(庭写的条件盘中核不了)——
    # 两者对看卡的人是同一件事(没人替你看过),只列一半会让人以为另一半核过了。
    if _missed := [*verdict["skipped"], *verdict.get("unchecked", [])]:
        info_lines.append(f"⚠️ 跳过(数据缺 / 核不了 · 不阻断):{' / '.join(_missed)}")
    if t1_block:
        info_lines.append(
            "⛔ T+1 禁售:**今日可卖 0 股**(全部持仓都是今日买入 · DEC-074)· 仅提示 · 卖出侧不可执行"
        )
    elif (quota := _t1_quota_line(_t1q)) is not None:
        # PLAN 4.9:部分可卖 —— 昨仓照常可卖,只有今日买入的那部分锁着(旧口径整仓封锁,
        # 与本卡 guidance「卖昨仓 · 今仓不可卖」自相矛盾 · lane-L2 F-10)
        info_lines.append(quota)
    # 🔴 DEC-218 D0(2026-09-04 · 步 10)· 每张下注单印「主力周期段:X · 依据 n 条」+ 证伪条款
    info_lines.extend(_cycle_lines_for(ftrig))
    info_lines.append(render_ref_line(ftrig.get("source_decision_id"), ftrig.get("playbook_id")))
    payload = CardPayload(
        template="H",  # 执行类(照做卡本尊 · DEC-200 §5.6b)
        urgency="urgent",
        title=(
            f"⚡ 执行卡 · {_exec_card_title_action(ftrig, side, sibling_filled=_sib)} {name}({code}) 现价 {last_price}"
        ),
        info_lines=info_lines,
        guidance=[
            "机械核对全过 · 武装时已沉淀完整分析 · 到价先交执行官裁(DEC-332 · 卖出腿执行官没裁 ⇒ 机器照腿代卖 · DEC-334)",
            "执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332) · 你不用下单、不用回报;要提意见在作战台说",
            # PLAN 4.9:原文「今日买入今日不可卖」在整仓口径下与「卖昨仓」矛盾,改份额口径表述
            "T+1:**今日买入的那部分份额**今日不可卖,昨仓照常可卖(DEC-074 · 份额口径 DEC-213)",
            *(
                [
                    "🎯 **这是兑现腿**(DEC-213 §1.1):价格到了买入当刻锁定的兑现价 ⇒ 按纪律落袋 50%,"
                    "残仓保护位随之上抬;剩下那一半今晚持仓法庭 S2/S5 复核。"
                    "「赚够了走」是理由 —— 回报时 `evidence_tag='target_reached'`(不需要反证)"
                ]
                if _exit_role(ftrig) == "realize"
                else []
            ),
            *(
                [
                    "🛡️ **这是浮盈保护腿**(R1 · DEC-278 ④):本周期盘中高点曾到成本 +3% 以上,现回落到保护位"
                    "(峰值 − 2×ATR20,不低于成本)⇒ 按纪律先卖一半,锁住「涨过就不亏回成本」;另一半仍由兑现 / 止损 / 时间腿管。"
                    "全历史回测:真实持仓 + 庭可执行买单 48 个周期,持有 40 日配对 +2.54pp(t 3.1)· 卖后 10 日内又涨过 1×ATR 的约 43%"
                ]
                if _exit_role(ftrig) == "profit_guard"
                else []
            ),
            *(
                [
                    "⏳ **这是时间腿**(DEC-213 §1.1):兑现窗口到期 ⇒ 承诺没兑现,今晚必须有终态"
                    "(离场 / 以新判断续期二选一 · DEC-214 C-4)· 不许无终态续期"
                ]
                if _exit_role(ftrig) == "time"
                else []
            ),
        ],
        project_action_block=(
            "⚡ **执行卡**(DEC-161 B3 · 机械核对全过 · 武装即预授权 · 无需重新分析)\n\n"
            f"执行后回报:record_execution(decision_id 见 source · {side} {code} · 实际价/量)· "
            "然后 manage_trigger(operation=dispose)销账。"
        ),
        priority="urgent",
    )
    # 🔴 DEC-283 R9 · 到价路由单一出口(全部到价腿先交 AI 执行官 · DEC-332 §5.2 起含保护卖出腿 · 三条到价路径同一个函数)
    from src.core.arrival_router import route_card

    route_card(
        payload,
        alert_key,
        ftrig={**ftrig, "code": code},
        path="intraday",
        fired_price=last_price,
        facts={"card": "execution", "checks": _checks_summary_line(verdict)},
        send=_throttled_send,
    )


# rule:arrival.ai_first
def _push_exec_review_card(
    code: str,
    name: str,
    ftrig: dict[str, Any],
    last_price: float,
    verdict: dict[str, Any],
    *,
    leg_kept: bool = False,
) -> None:
    """DEC-161 B3 · 执行复核卡(executable 机械核对任一不过 · 首行写明哪项没过 + 数字 · 非否决).

    `leg_kept`(派工单 CFIX 第 2 条):止损腿到线但腿上非价格条款没过 ⇒ 腿**没开火、不消耗**(保持在位 · 下一拍照常再核)·
    卡照推(不静默)· 卡头与到价行 `facts.leg_kept` 写明;条款全成立那一拍照常到价交执行官(没裁 ⇒ 机器照腿代卖)。
    """
    from src.feishu.alerts import _safe_send, _should_send
    from src.feishu.cards import CardPayload

    alert_key = f"trigger_exec_review:{code}:{ftrig.get('type')}:{ftrig.get('value')}"
    # 🔴 派工单 CFIX 补修:开了火的腿 ⇒ 节流只管推不推飞书卡,到价行照写(同执行卡);没开火、保持在位的止损腿(`leg_kept` ·
    #    每拍都会再核)⇒ 整张(含到价行)一小时一次,不每拍叫醒
    if leg_kept and not _should_send(alert_key):
        return

    pct = _num(ftrig.get("suggested_position_pct"))
    stop = _num(ftrig.get("stop_price"))
    track = ftrig.get("track") or "?"
    # 🪦 W5j:executable 买腿已不进扫描面 ⇒ 复核卡只剩卖出侧(显式买腿漏进来 ⇒ 留痕不出卡)
    _side_v = _leg_side(ftrig)
    if _side_v.retired_buy:
        logger.warning(
            f"trigger_scan · {code} #{ftrig.get('trigger_id')} executable 买腿到了复核卡 —— 应在扫描面被筛掉(W5j)· 不出卡"
        )
        return
    # W5j 回修 1:方向取共用判法(同执行卡)
    is_sell = _side_v.eval_side == "sell"
    # ⚠️ 批2 A-1/B-2:复核卡与执行卡**给同一套执行参数**。
    #   复核卡是「你判断要不要仍执行」,那就必须给得起判断所需的全部要素 ——
    #   原来复核卡比执行卡还少(没限价、没股数、没有效期),等于让人拿更少的信息做更难的决定。
    # 🔴 2026-10-11 检查优化官:复核卡卖腿此前仍走买入语义的 `render_position_line`(把卖侧终点权重当「要建的仓」
    #   折股数)—— 09-03 PLAN 4.5 只修了执行卡这一处,复核卡「同一套执行参数」没跟上(兄弟病)⇒ 卖腿与执行卡同口径。
    _q1 = t1_sell_quota(code)
    pos_line = _sell_quantity_line(
        ftrig,
        pct,
        _q1.get("held"),
        sibling_filled=_half_leg_sibling_filled(ftrig),
        code=code,
        sellable=_q1.get("sellable"),
    )
    info_lines = [
        f"❌ 未过:{verdict['first_fail']}",  # 首行 = 哪项没过 + 数字(拍板)
        f"{name}({code}) · 现价 {last_price} · {pos_line}",
        render_order_limit_line(_num(ftrig.get("value")), last_price, is_sell=is_sell),
        f"{_stop_head(ftrig)} {_stop_line(stop, ftrig)} · 轨道 {track}",  # 2026-10-09 ⑥(c) 持仓止损前缀
        render_window_line(ftrig.get("valid_window"), ftrig.get("expiry")),
        "全部核对:" + " / ".join(f"{r['name']}={r['status']}" for r in verdict["results"]),
        *_cycle_lines_for(ftrig),  # DEC-218 D0 · 复核卡同印主力周期段 + 证伪条款
        render_ref_line(ftrig.get("source_decision_id"), ftrig.get("playbook_id")),
    ]
    if leg_kept:
        info_lines.insert(
            1,
            f"🧱 止损腿 #{ftrig.get('trigger_id')} 到线但腿上条件没全过 ⇒ 腿**保持在位、没消耗**(下一拍照常再核)· "
            "条件全成立那一拍照常到价交执行官 · 那时窗内没裁 ⇒ 机器照腿代卖(派工单 CFIX 第 2 条)",
        )
    if (rp_line := _realize_pair_line(ftrig)) is not None:
        info_lines.insert(3, rp_line)  # 2026-10-09 ⑥(b) · 紧跟限价行(复核卡与执行卡同一套执行参数)
    if (
        pg_line := render_protective_gap_line(
            str(ftrig.get("type") or ""), _num(ftrig.get("value")), last_price, is_sell=is_sell
        )
    ) is not None:
        info_lines.insert(3, pg_line)  # 2026-10-11用户拍板 · 同执行卡
    if (
        _below_stop := render_entry_below_stop_line(
            is_sell=is_sell, entry_price=last_price, stop_price=stop
        )
    ) is not None:
        info_lines.insert(1, _below_stop)  # `#854` 同族 · 紧跟「未过」首行
    # DEC-176 §6.6 · 复核卡**更需要**盘面上下文:这张卡的语义就是「你自己判断要不要仍执行」,
    #   而大盘/板块/相对强弱正是判断所需、系统又拿得到的事实。
    qf_r = verdict.get("quote_facts") or {}
    if (
        mkt := render_market_context_line(code, qf_r.get("change_pct"), _index_ctx_cached())
    ) is not None:
        info_lines.insert(-1, mkt)
    # 🪦 W5j:复核卡买入行(入场带 · 已持对目标 · 开火价重算资格 · RR)随 executable 买腿退场删
    from src.core.exec_era import auto_fill_on

    if auto_fill_on(now_cn().date()):
        # 🔴 2026-11-16(B 路评审小收口 6):直接成交期用户不下单、不回报 ⇒ 复核卡说现行口径(先交执行官 · 执行官下指令才成交);
        #    卖出侧:复核腿(机械核对没过)执行官没裁时机器**不**代卖(`desk_fill.auto_sell_unruled` 的 exec_review 分支 ·
        #    条件没过不是这条腿的卖点)—— 不能照「卖出腿没裁 ⇒ 机器照腿代卖」那句写
        review_guidance = [
            "到价了但机械核对有项未过(降级复核 · 非否决)· 先交执行官裁:执行官下指令才成交"
            "(过快核即按行情记成交 · 你不用下单、不用回报 · DEC-332)",
            "卖出腿:这是复核腿 ⇒ 执行官没裁时机器不代卖(条件没过不是卖点)· 卖不卖由执行官裁,结果看指令账",
            "T+1:今日买入的那部分今日不可卖(DEC-074 · 快核照拦)",
        ]
        review_block = (
            "⚠️ **执行复核**(机械核对未过 · 非否决 · 先交执行官裁 · 本卡不是指令 · DEC-332)\n\n"
            f"首因:{verdict['first_fail']}。"
        )
    else:
        review_guidance = [
            "executable 到价但机械核对有项未过 · 降级复核(非否决)· 先交执行官裁(DEC-332)",
            "执行官下指令 ⇒ 过快核、行情可成交即由机器记成交 · 不下 ⇒ manage_trigger 处置(dispose/改期)",
            "T+1:今日买入今日不可卖(DEC-074)· 现在是记账期 · 真实下单在用户(哲学 1)",
        ]
        review_block = (
            "⚠️ **执行复核**(DEC-161 B3 · 机械核对未过 · 非否决 · 先交执行官裁 · DEC-332)\n\n"
            f"首因:{verdict['first_fail']}。执行官下指令 → 机器按行情记成交;不下 → manage_trigger dispose。"
        )
    payload = CardPayload(
        template="H",  # 执行类(执行窗降级复核 · 非机会线索 · DEC-200 §5.6b)
        urgency="urgent",
        title=(
            f"⚠️ 执行复核 · {name}({code}) 止损到线 · 腿上条件没全过 · 腿保持在位"
            if leg_kept
            else f"⚠️ 执行复核 · {name}({code}) 机械核对未过"
        ),
        info_lines=info_lines,
        guidance=review_guidance,
        project_action_block=review_block,
        priority="urgent",
    )
    from src.core.arrival_router import route_card  # DEC-283 R9 · 复核卡同一出口

    route_card(
        payload,
        alert_key,
        ftrig={**ftrig, "code": code},
        path="intraday",
        fired_price=last_price,
        facts={
            "card": "exec_review",
            "first_fail": verdict.get("first_fail"),
            **({"leg_kept": True} if leg_kept else {}),
        },
        send=_safe_send if leg_kept else _throttled_send,
    )


def _leg_side(trig: dict[str, Any]) -> Any:
    """本扫描器的买卖判法 = 台账层共用的 `judge_leg_side`(W5j 回修 1 · 三个扫描器只这一个函数)."""
    from src.db import trigger_ledger as _tl

    return _tl.judge_leg_side(trig)


def _is_executable_buy_leg(trig: dict[str, Any]) -> bool:
    """已退役的可执行买入腿(W5j · DEC-338 · 纯函数)· 三档扫描面都先筛掉它 —— 夜里不再武装买入腿,已挂的也不再到价."""
    return bool(_leg_side(trig).retired_buy)


def _leg_brief(code: Any, trig: dict[str, Any]) -> dict[str, Any]:
    """筛掉 / 判不清的腿进回执的那一行(trigger_id · code · armed_by · leg · 文案前 40 字)."""
    return {
        "trigger_id": trig.get("trigger_id"),
        "code": str(code or ""),
        "armed_by": str(trig.get("armed_by") or ""),
        "leg": str(trig.get("leg") or ""),
        "action": str(trig.get("action_on_fire") or "")[:40],
    }


def _drop_executable_buy(
    armed: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """扫描面去掉 executable 买腿 · 一条腿都不剩的 code 整个丢掉 · 返 (新面, 筛掉的明细, 判不清的明细).

    写方已不产 executable 买腿 ⇒ 扫描面再出现它 = 异常:每条打一行 warning 并进明细(已 fired 的照筛、不计不报 ——
    那是退场前就响过的存量)。`judge_leg_side` 判不清方向(文案与 `arm_side` 都缺)的 executable 腿**不筛**,
    按卖出保护腿照常扫,同样一行 warning 进明细。
    """
    out: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    for cand in armed:
        trigs = cand.get("armed_triggers")
        if not isinstance(trigs, list):
            out.append(cand)
            continue
        keep: list[Any] = []
        for t in trigs:
            if not isinstance(t, dict):
                keep.append(t)
                continue
            v = _leg_side(t)
            if v.retired_buy:
                if str(t.get("status") or "") != "fired" and not t.get("fired_at"):
                    b = _leg_brief(cand.get("code"), t)
                    dropped.append(b)
                    logger.warning(
                        f"trigger_scan · 筛掉可执行买腿 #{b['trigger_id']} {b['code']} armed_by={b['armed_by']} "
                        f"leg={b['leg'] or '—'} 文案「{b['action']}」(写方已不产 executable 买腿 ⇒ 出现即异常 · W5j)"
                    )
                continue
            if v.side == "unknown" and str(t.get("tier") or "advisory") == "executable":
                b = _leg_brief(cand.get("code"), t)
                unknown.append(b)
                logger.warning(
                    f"trigger_scan · executable 腿方向判不清 #{b['trigger_id']} {b['code']} armed_by={b['armed_by']} "
                    f"leg={b['leg'] or '—'}(文案与 arm_side 都缺)⇒ 不筛 · 按卖出保护腿照常扫(W5j 回修 1)"
                )
            keep.append(t)
        if keep:
            out.append({**cand, "armed_triggers": keep})
    return out, dropped, unknown


_ADV_BATCH = threading.local()
#: 买入侧研究锚位到价卡的末行(收尾 A ③ · 台账 #1309 · 规则 `arrival.ai_first` / `book.event`):夜里不出买入决定 ⇒ 不再写「今晚庭统一处置」;
#: 到价且当天买点形态成立 ⇒ 进事件账候选并叫醒执行官,买不买由他按五行当场判(DEC-338 · DEC-341)。合并卡按这一句去重
ADV_BUY_TAIL = (
    "信息供参考 · **不是指令**:当天买点形态成立才进事件账候选并叫醒执行官,买不买由执行官按五行当场判"
    "(`book.event` · 夜里不出买入决定)"
)


def _adv_batch_begin() -> None:
    _ADV_BATCH.items = []


def _adv_batch_flush() -> int:
    """发出本轮收集的买入侧到价卡 · 返发出的卡数(0 / 1 / 1 张合并卡)· 失败只记日志."""
    items = getattr(_ADV_BATCH, "items", None)
    _ADV_BATCH.items = None
    if not items:
        return 0
    from src.feishu.alerts import _safe_send

    try:
        if len(items) == 1:
            _safe_send(items[0]["payload"], items[0]["key"])
            return 1
        _safe_send(*_merged_advisory_payload(items))
        return 1
    except Exception as e:  # noqa: BLE001 · 推卡失败留痕(台账 fired 照旧 · 与单卡路径同一失败语义)
        logger.error(f"trigger_scan · 研究锚位到价合并卡推送失败 · {type(e).__name__}: {e!s:.150}")
        return 0


def _merged_advisory_payload(items: list[dict[str, Any]]) -> tuple[Any, str]:
    """≥2 条买入侧到价 → 一张卡(纯函数 · 每只一段:首行 + 武装方 / 到价价 / 利空命中原样)."""
    from src.feishu.cards import CardPayload

    now = now_cn()
    info: list[str] = []
    for it in items:
        lines = list(it["payload"].info_lines or [])
        body = [ln for ln in lines if ln != ADV_BUY_TAIL]
        if body:
            info.append(f"**{body[0]}**")
            info.extend(f"　{ln}" for ln in body[1:])
    names = " · ".join(it["label"] for it in items)
    first = items[0]["payload"]
    payload = CardPayload(
        template="C",
        urgency="normal",
        title=f"📍 研究锚位到价 · {len(items)} 只 · {now:%H:%M} · {names}"[:200],
        info_lines=[
            *info,
            ADV_BUY_TAIL,
        ],
        guidance=list(first.guidance or []),
        project_action_block=first.project_action_block,
        priority="high",
    )
    return payload, f"trigger_advisory_batch:{now:%Y-%m-%d}:{now:%H%M%S}"


def _push_advisory_info_card(
    code: str,
    name: str,
    ftrig: dict[str, Any],
    last_price: float,
    negative_hit: str | None = None,
) -> None:
    """DEC-161 B3 · 观察档到价信息卡 · **按 `arm_side` 分文案**(DEC-213 §1.1 / PLAN 4.7).

    🔴 治 lane-L2 F-06:全库 **38 张卖出侧卡用买入语气** ——「📍 研究锚位到价 …
    evening 将统一处置」。两处都错:
    ① **`evening` 已退役**(v6 起裁决庭 23:00,DEC-202)⇒ 卡在指一个不存在的时点,
       看卡的人按它等,等来的是没有那一场;
    ② 卖出侧的到价说的是「保护位 / 兑现位到了」——**你现在就可以先减**,
       而买入语气把它说成「等统一处置」,等于把一个执行信号讲成了背景资料。

    ⚠️ 卡类由 C(机会线索)改 **F(风险/纪律报告)**:advisory 卖腿到价不是机会线索,
    它是纪律面的事实(DEC-200 §5.6)。买入侧仍是 C —— 那一侧确实是线索。
    """
    from src.db import trigger_ledger as _tl_side
    from src.feishu.alerts import _safe_send, _should_send
    from src.feishu.cards import CardPayload

    arm_side = str(
        ftrig.get("arm_side") or _tl_side.arm_side_of(ftrig.get("action_on_fire")) or "buy"
    )
    is_sell = arm_side == "sell"
    # 🔴 DEC-287 G-1 / D.12 H1:卖侧「保护位 / 兑现位到价」= 保护腿 / 止损语义 ⇒ 手机档;买侧研究锚位 ⇒ 面板。
    #    键带 arm_side(`trigger_advisory_sell:` · tiers 最长前缀先中),标题例外再兜一层。
    _fam = "trigger_advisory_sell" if is_sell else "trigger_advisory"
    alert_key = f"{_fam}:{code}:{ftrig.get('type')}:{ftrig.get('value')}"
    if not _should_send(alert_key):
        return
    common = [
        f"武装方:{ftrig.get('armed_by') or '未知'} · 确认项:{ftrig.get('confirm') or '无'}",
    ]
    if ftrig.get("fired_via") == "1m_interval" and _num(ftrig.get("fired_price")) is not None:
        # ISSUE-0820K · 区间核到价:到价价与现价并印 —— 现价可能早已弹回,看卡的人得知道「到过」不等于「还在」
        _ext_kind = "最低" if ftrig.get("type") == "below" else "最高"
        common.append(
            f"到价价 {ftrig.get('fired_price')}(武装后 1 分钟 K 线区间{_ext_kind} · 到过不等于还在)· 现价 {last_price}"
        )
    if negative_hit:  # DEC-223 · 当日强利空命中 ⇒ 写进卡面(不再整条冻掉这只票)
        common.append(
            f"⚠️ **当日强利空命中「{negative_hit}」**(句级归因 · 0 LLM)· "
            "观察档无执行包,这一条是给你判的背景,不是拦截"
        )
    if is_sell:
        head = f"📍 保护位 / 兑现位到价 · {name}({code}) 现价 {last_price}"
        _rp = _realize_pair_line(ftrig)  # 2026-10-09 ⑥(b) · 兑现腿目标与触发两个数同屏
        # 2026-10-09 ⑥(c):持仓止损腿印「🛡️ 持仓止损」(与尾盘买单的「🌙 隔夜止损」分开)
        _sell_pos = (
            "兑现位"
            if _exit_role(ftrig) == "realize"
            else (_sh if (_sh := _stop_head(ftrig)) != "止损" else "纪律位")
        )
        info = [
            f"{name}({code}) 到{_sell_pos} "
            f"{ftrig.get('value')} · 现价 {last_price} · {ftrig.get('type')} 已满足",
            *([_rp] if _rp else []),
            *common,
            # ⚠️ 卡面**不写**已退役机制的沿革(读卡的人不需要考古;写了还会把守卫自己判红)
            "**今晚夜链(00:10 起)持仓法庭 S2/S5 必裁** · **执行官可以先减** —— "
            "到价先交执行官裁(DEC-332),机器不替执行官等一场会",
        ]
        guidance = [
            "观察档(advisory)到价提醒 · 机器 0 LLM · **无执行包**(没有限价/股数/有效期)",
            "要减:执行官下指令 ⇒ 执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332);要留着:今晚庭会逐条裁",
            "T+1:**今日买入的那部分份额**今日不可卖,昨仓照常可卖(DEC-074 · 份额口径 DEC-213)",
        ]
        action_block = (
            "📍 卖出侧观察腿到价(DEC-161 B2 · advisory 无执行包)· "
            "今晚持仓法庭 S2/S5 必裁 · 执行官可先减"
        )
    else:
        head = f"📍 研究锚位到价 · {name}({code}) 现价 {last_price}"
        info = [
            f"{name}({code}) 到研究锚位 {ftrig.get('value')} · 现价 {last_price} · "
            f"{ftrig.get('type')} 已满足",
            *common,
            ADV_BUY_TAIL,
        ]
        guidance = [
            "观察档触发提醒(机器 · 0 LLM · DEC-161 B2 advisory)· 不是指令 · 到价先交执行官看(DEC-332)",
            "夜里庭只核这条腿的硬事实与复核点、不出买单;形态成立时执行官当场按五行判买不买(DEC-338 · DEC-341)",
            "T+1:**今日买入的那部分份额**今日不可卖,昨仓照常可卖(DEC-074 · 份额口径 DEC-213)",
        ]
        action_block = (
            "📍 观察档到价信息(DEC-161 B2)· 信息供参考 · 形态成立才叫醒执行官 · 买不买当场按五行判"
        )
    payload = CardPayload(
        template="F" if is_sell else "C",
        urgency="normal",
        title=head,
        info_lines=info,
        guidance=guidance,
        project_action_block=action_block,
        priority="high",
    )
    batch = getattr(_ADV_BATCH, "items", None)
    if not is_sell and batch is not None:
        batch.append({"key": alert_key, "payload": payload, "label": f"{name}({code})"})
        return
    _safe_send(payload, alert_key)


#: 🔴 W2b(DEC-338 · 设计稿 §16.1 第 3 行 · W0-SPEC §1.8):研究票观察腿(买入方向)开火 ⇒ 除信息卡外再写一条叫醒事件行,
#:   作战台事件流(`scripts/desk/desk_events.py` 游标只认这个 task 的 `research_ignition` 行)读成
#:   `WAKE research_ignition <码> <名> · …`。事件只叫醒、只带读数(票 · 触发价 · 所属方向),可不答;卖出方向的观察腿不出它。
RESEARCH_IGNITION_EVENT = "research_ignition"
_SQL_RI_DIRECTIONS = (
    "SELECT direction_key, direction_name FROM active_directions "
    "WHERE status = 'active' AND COALESCE(key_stocks, '[]'::jsonb) @> %s::jsonb ORDER BY direction_key LIMIT 5"
)
_SQL_RI_SEEN = (
    "SELECT 1 FROM intraday_analysis WHERE date = %s AND task_id = 'trigger_scan' AND category = 'anomaly' "
    "AND analysis_layer->>'event_type' = 'research_ignition' AND data_layer->>'trigger_id' = %s LIMIT 1"
)


#: 研究票点火那一刻的买点形态格(成员表 · 包 B2 第二段 · 「补」第 3 条):五个形态格(`tactic_events.FORM_KEYS`)∪
#:   不创新低 / 止跌(包 B1 `form_no_new_low` · 逆向账的买点形态)任一 `yes` ⇒ 形态成立
RESEARCH_FORM_COLS: tuple[str, ...] = (
    "form_reseal",
    "form_absorb",
    "form_weak_to_strong",
    "form_breakout",
    "form_tail",
    "form_no_new_low",
)
#: 成员表那一拍多旧还算「此刻」(与盘中硬催化读快照同一个新鲜度 · 读数作业 5 分钟一拍 + 落库延迟)
RESEARCH_FORM_FRESH_MIN = CATALYST_SNAP_FRESH_MIN
_SQL_RI_FORMS = (
    "SELECT tick_ts, " + ", ".join(RESEARCH_FORM_COLS) + " FROM line_member_tick "
    "WHERE trade_date = %s AND code = %s AND tick_ts <= %s AND tick_ts >= %s ORDER BY tick_ts DESC LIMIT 1"
)


# rule:book.event
def research_forms(conn: Any, code: str, now: datetime) -> dict[str, Any]:
    """这只票此刻(成员表 ≤ now 最近一拍 · 不旧于 `RESEARCH_FORM_FRESH_MIN` 分钟)的买点形态格 ⇒
    `{ok, yes: [成立的格], tick_ts, why}` · 不在盯盘面 / 那一拍太旧 ⇒ `ok=False` 并写原因(判不了不当成立)."""
    r = conn.execute(
        _SQL_RI_FORMS,
        (now.date(), code, now, now - timedelta(minutes=RESEARCH_FORM_FRESH_MIN)),
    ).fetchone()
    if not r:
        return {
            "ok": False,
            "yes": [],
            "tick_ts": None,
            "why": f"成员表近 {RESEARCH_FORM_FRESH_MIN} 分钟没有这只票的拍(不在盯盘面 ⇒ 形态判不了)",
        }
    yes = [c for c in RESEARCH_FORM_COLS if r.get(c) == "yes"]
    return {
        "ok": bool(yes),
        "yes": yes,
        "tick_ts": str(r["tick_ts"]),
        "why": None if yes else "那一拍形态格没有一格成立",
    }


# rule:book.event
def research_ignition_row(
    code: str,
    name: str,
    ftrig: dict[str, Any],
    last_price: float,
    directions: list[dict[str, Any]],
    now: datetime,
    forms: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """研究票观察腿开火 → 一条叫醒事件行的三层(纯函数 · 只带读数 · 不是指令).

    答法按叫醒面名单(`line_pulse.answer_of`):观察腿到价且此刻买点形态成立(`forms.ok` ⇒ 范围标 `form_ok` · 包 B2 第二段 ·
    「补」第 3 条 · 事件账候选 `event_candidate=true`)⇒ 必答单独叫醒,否则可不答。"""
    from src.fetch.line_pulse import ANSWER_MUST, SCOPE_FORM_OK, answer_of

    f = dict(forms or {})
    scope: list[str] = [SCOPE_FORM_OK] if f.get("ok") else []
    ans = answer_of(RESEARCH_IGNITION_EVENT, scope)

    px = (
        ftrig.get("fired_price")
        if _num(ftrig.get("fired_price")) is not None
        else ftrig.get("value")
    )
    dir_txt = (
        " / ".join(str(d.get("direction_name") or d.get("direction_key")) for d in directions)
        or "方向读不到"
    )
    form_txt = (
        f"买点形态成立({' / '.join(f.get('yes') or [])} · 成员表 {str(f.get('tick_ts') or '')[11:16]})⇒ 事件账候选"
        if f.get("ok")
        else f"买点形态没成立({f.get('why') or '形态读不到'})"
    )
    summary = (
        f"研究票观察腿开火:{name}({code})到观察位 {ftrig.get('value')}({ftrig.get('type')})"
        f" · 触发价 {px} · 现价 {last_price} · 所属方向 {dir_txt} · {form_txt}"
    )
    return {
        "data_layer": {
            "at": now.isoformat(timespec="seconds"),
            "trigger_id": None if ftrig.get("trigger_id") is None else str(ftrig.get("trigger_id")),
            "trigger_type": ftrig.get("type"),
            "value": ftrig.get("value"),
            "trigger_price": px,
            "last_price": last_price,
            "armed_by": ftrig.get("armed_by"),
            "directions": directions,
            "forms": f,
        },
        "analysis_layer": {
            "event_type": RESEARCH_IGNITION_EVENT,
            "state": "fired",
            "label": "研究票点火",
            "name": name,
            "summary": summary,
            "wake": {
                "event": RESEARCH_IGNITION_EVENT,
                "object": {
                    "kind": "stock",
                    "key": code,
                    "name": name,
                    "directions": [d.get("direction_key") for d in directions],
                },
                "must_answer": ans == ANSWER_MUST,
                "answer": ans,
                "scope": scope,
                "event_candidate": bool(f.get("ok")),
                "rearm": "同一条观察腿只响一次(台账 fired)",
            },
            "semantics": "研究票点火 · 只带读数 · 不是指令(DEC-338)",
        },
    }


def _record_research_ignition(
    code: str,
    name: str,
    ftrig: dict[str, Any],
    last_price: float,
    now: datetime | None = None,
) -> bool:
    """写一条 `research_ignition` 事件行(同一条腿同一天只写一次)· 失败只记日志(信息卡照推)· 返是否写了."""
    n = now or now_cn()
    mc = ftrig.get("mechanical_checks") if isinstance(ftrig.get("mechanical_checks"), dict) else {}
    try:
        with db_session() as conn:
            tid = None if ftrig.get("trigger_id") is None else str(ftrig.get("trigger_id"))
            if tid is not None and conn.execute(_SQL_RI_SEEN, (n.date(), tid)).fetchone():
                return False
            dk = (mc or {}).get("direction_key") or ftrig.get("direction_key")
            directions: list[dict[str, Any]] = (
                [{"direction_key": str(dk), "direction_name": None}]
                if dk
                else [
                    dict(r)
                    for r in conn.execute(
                        _SQL_RI_DIRECTIONS, (json.dumps([{"code": code}]),)
                    ).fetchall()
                ]
            )
            try:
                with conn.transaction():
                    forms = research_forms(conn, code, n)
            except Exception as e:  # noqa: BLE001 · 形态格读不到 ⇒ 按没成立出行(写原因 · 不当成立)
                forms = {
                    "ok": False,
                    "yes": [],
                    "tick_ts": None,
                    "why": f"形态格读不到({type(e).__name__})",
                }
            row = research_ignition_row(code, name, ftrig, last_price, directions, n, forms)
            conn.execute(
                "INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer, "
                "analysis_layer, meta_layer, confidence, data_freshness, source_type, created_at, written_at) VALUES "
                "(%s, 'trigger_scan', 'anomaly', 'individual', NULL, %s, %s, %s, '{}'::jsonb, NULL, 'L1', "
                "'local_fetch', %s, COALESCE(%s::timestamptz, clock_timestamp()))",
                (
                    n.date(),
                    Jsonb([code]),
                    Jsonb(
                        json.loads(json.dumps(row["data_layer"], ensure_ascii=False, default=str))
                    ),
                    Jsonb(row["analysis_layer"]),
                    n,
                    injected_clock(n),  # 评审 events S8
                ),
            )
            conn.commit()
            return True
    except Exception as e:  # noqa: BLE001 · 事件行写失败不挡信息卡(下一条腿照写)
        logger.warning(
            f"trigger_scan · {code} 研究票点火事件行写失败 · {type(e).__name__}: {e!s:.120}"
        )
        return False


_SQL_PREV_GUARD_FIRE = """
SELECT t.trigger_id, t.value, t.fired_at::date AS fired_on,
       (SELECT count(*) FROM trigger_ledger x
         WHERE x.code = t.code AND x.armed_by = 'position_guard' AND x.trigger_type = 'below'
           AND x.status = 'fired' AND x.trigger_id <> %(tid)s
           AND x.fired_at >= COALESCE(h.cycle_opened_at, x.fired_at)) AS n_prev
FROM trigger_ledger t
LEFT JOIN holdings h ON h.code = t.code AND h.closed_at IS NULL
WHERE t.code = %(code)s AND t.armed_by = 'position_guard' AND t.trigger_type = 'below'
  AND t.status = 'fired' AND t.trigger_id <> %(tid)s
  AND t.fired_at >= COALESCE(h.cycle_opened_at, t.fired_at)
ORDER BY t.fired_at DESC LIMIT 1
"""


def _is_retreat_refire(new_value: Any, prev_value: Any) -> bool:
    """同周期内保护线退让后再到价 = 不是新破位(纯函数 · `#340`)· 任一值读不出 ⇒ False(按首破照推)."""
    try:
        return float(new_value) < float(prev_value)
    except (TypeError, ValueError):
        return False


def _prev_guard_fire_in_cycle(code: str, trigger_id: Any) -> dict[str, Any] | None:
    """本周期内(`holdings.cycle_opened_at` 起)上一条已 fired 的 position_guard below 观察腿(不含自己)."""
    try:
        _tid = int(trigger_id) if trigger_id is not None else -1
    except (TypeError, ValueError):
        _tid = -1
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(_SQL_PREV_GUARD_FIRE, {"code": code, "tid": _tid})
            row = cur.fetchone()
            return dict(row) if row else None
    except Exception as e:  # noqa: BLE001 · 读不到就按首破处理(照推 · 宁多推不静默)
        logger.warning(
            f"trigger_scan · {code} 退让型再到价核读失败 · {type(e).__name__}: {e!s:.120}"
        )
        return None


def _mark_retreat_refire(trigger_id: Any, prev: dict[str, Any], new_value: Any) -> None:
    """把「退让型再到价」留在腿上(`mechanical_checks.retreat_refire`)—— 日报读它;不推卡 ≠ 不留痕."""
    if trigger_id is None:
        return
    from psycopg.types.json import Jsonb

    try:
        payload = {
            "retreat_refire": {
                "prev_trigger_id": prev.get("trigger_id"),
                "prev_value": float(prev["value"]),
                "prev_fired_on": str(prev.get("fired_on")),
                "new_value": float(new_value),
                "n_prev": int(prev.get("n_prev") or 0),
            }
        }
        with db_session() as conn:
            conn.execute(
                "UPDATE trigger_ledger SET mechanical_checks = COALESCE(mechanical_checks, '{}'::jsonb) || %(j)s "
                "WHERE trigger_id = %(tid)s",
                {"j": Jsonb(payload), "tid": int(trigger_id)},
            )
            conn.commit()
    except Exception as e:  # noqa: BLE001 · 留痕失败只记日志(卡已决定不推,台账 fired 状态照旧)
        logger.warning(
            f"trigger_scan · 退让型再到价留痕失败 tid={trigger_id} · {type(e).__name__}: {e!s:.120}"
        )


# rule:stop.two_kinds
def _dispatch_fired(
    code: str,
    name: str,
    ftrig: dict[str, Any],
    last_price: float,
    exclude_hit: str | None,
    executable_sides: frozenset[str] = frozenset(),
    stop_verdict: dict[str, Any] | None = None,
) -> None:
    """DEC-161 B3 · fired 触发器按 tier 分流:executable → 机械核对(执行卡/复核卡)· advisory → 信息卡.

    `stop_verdict` = 止损腿在扫描那一拍已做过的机械核对(派工单 CFIX 第 2 条 · 主循环传 · 别的腿 None ⇒ 这里现核)。

    ⚠️ DEC-172(2026-08-04)· executable_sides = 同 code 本轮已出执行卡的**方向集**(buy/sell);
    advisory 若与其中之一**同向**则抑制不推。根因(2026-08-03 09:30 现场实录):某股同一分钟
    先出两张「📍 研究锚位到价」(position_guard 390.14 · 群镜像双发)再出两张「⚡ 执行卡」
    (sentinel_fallback 392.05)—— 四张卡 15 秒内轰进来,前两张说「观察/evening 统一处置」、
    后两张说「可直接执行」,**语气相反**,执行卡被自己的信息卡淹没。
    **只抑同向**:同向 = 讲同一件事讲了两遍还讲拧了;异向(执行卖出腿 fired 的同时买入侧
    研究锚位也到价)是两条**互不替代**的信息,抑掉就是漏机会 —— 买点与卖点同为机会(哲学 7 · 载体不静默)。
    (这是载体收敛,不是按数量截断推送 —— 事实仍全量进台账/仪表盘,v7.1 铁律③ 不触碰)
    """
    from src.db import trigger_ledger as _tl_side

    tier = str(ftrig.get("tier") or "advisory")
    if tier != "executable":
        side = "buy" if _tl_side._is_buy_side(str(ftrig.get("action_on_fire") or "")) else "sell"
        if side in executable_sides:
            logger.info(
                f"trigger_scan · {code} advisory({side}) 信息卡抑制"
                f"(同轮已有同向 executable 执行卡 · DEC-172)"
            )
            return
        # `#340`(2026-09-11用户拍板)· 保护位退让型再到价:不单推,留痕并入 18:20 日报
        if (
            str(ftrig.get("armed_by") or "") == "position_guard"
            and str(ftrig.get("type") or "") == "below"
            and side == "sell"
        ):
            _prev = _prev_guard_fire_in_cycle(code, ftrig.get("trigger_id"))
            if _prev is not None and _is_retreat_refire(ftrig.get("value"), _prev.get("value")):
                _mark_retreat_refire(ftrig.get("trigger_id"), _prev, ftrig.get("value"))
                logger.info(
                    f"trigger_scan · {code} 保护位退让型再到价({_prev.get('value')}→{ftrig.get('value')})"
                    f"· 本周期第 {int(_prev.get('n_prev') or 0) + 1} 次 · 不单推 · 并入 18:20 日报"
                    "(#340 · DEC-213 §6 附)"
                )
                return
        if side == "buy":
            # 🔴 W2b:研究票观察腿(买入方向)开火 ⇒ 再写一条叫醒事件行(卖出方向不出 · 信息卡照推)
            _record_research_ignition(code, name, ftrig, last_price)
        # DEC-223 · 利空透传:advisory 不再被整条冻掉(见 scan 主循环那段墓碑),
        # 改为把命中词写进卡面 —— 「照推 + 说清楚」而不是「不推」(红线 9)。
        _push_advisory_info_card(
            code,
            name,
            ftrig,
            last_price,
            negative_hit=(exclude_hit if exclude_hit != _EXCLUDE_SCAN_UNAVAILABLE else None),
        )
        return
    # 派工单 CFIX 第 2 条:止损腿在扫描那一拍已核过(`stop_verdict` · 腿上非价格条款没过的不会走到这里)⇒ 直接用那一份,
    #   不再拿派发时新取的报价重核(修前 79.60 到价、派发时 79.95 弹回 ⇒ 执行复核 ⇒ 机器不卖、腿已消耗)
    verdict = (
        stop_verdict if stop_verdict is not None else _dispatch_verdict(code, ftrig, exclude_hit)
    )
    if verdict["passed"]:
        _push_execution_card(code, name, ftrig, last_price, verdict)
    else:
        _push_exec_review_card(code, name, ftrig, last_price, verdict)


# rule:stop.two_kinds
def _dispatch_verdict(code: str, ftrig: dict[str, Any], exclude_hit: str | None) -> dict[str, Any]:
    """executable 到价腿的机械核对(取事实 → `_evaluate_mechanical_checks`)· 返 verdict.

    🔴 派工单 CFIX 第 2 条:结构止损 / 灾难止损(`_is_stop_leg`)的价格事实以**扫描那一拍**为准(`ftrig['fired_price']`):
    `price` 用到价价、`low` 不高于到价价 —— 到价的事实不因派发时再取一次报价弹回一个价位就被推翻(灾难止损「一碰即走」同此);
    非价格条款(涨跌幅 · 读数 · 时间)照取新事实核。
    """
    mc = ftrig.get("mechanical_checks") if isinstance(ftrig.get("mechanical_checks"), dict) else {}
    qf = _fetch_quote_fields([code]).get(code) or {}
    _fp = _num(ftrig.get("fired_price"))
    if _fp is not None and _is_stop_leg(ftrig):
        _low = _num(qf.get("low"))
        qf = {**qf, "price": _fp, "low": _fp if _low is None else min(_low, _fp)}
    # DEC-175 §6.2:时间型事实与行情事实合并(台账事实 · 停牌/无报价日照样成立)。
    # ⚠️ 走**交易日**口径 `build_time_facts`,不复用同文件的 `_days_armed`(那是日历日,
    #   T+N 的 A 股口径是交易日 —— 周五武装的腿到周一只能算 T+1 不是 T+3)。
    from src.fetch.plan_triggers import build_time_facts

    qf = {**qf, **build_time_facts(ftrig.get("armed_at"), ftrig.get("fired_at"))}
    # DEC-218 ⑧-4 · 读数腿事实:当日读数表最新行(缺行 ⇒ 不并入 ⇒ 该条 unchecked)
    qf = {**qf, **_latest_reading_facts(code)}
    _cf_pct, _cf_dc = _latest_capital_flow(code)
    verdict = _evaluate_mechanical_checks(
        mc,
        vol_ratio=qf.get("vol_ratio"),
        capital_flow_pct=_cf_pct,
        capital_flow_dc_fill=_cf_dc,
        exclude_hit=exclude_hit,
        direction_status=_direction_health_status((mc or {}).get("direction_key")),
        # 批2 A-1/B-2:同一次实时行情取数复用给「条件求值 + 距板行」· 不为渲染再发一次请求
        quote_facts=qf,
        stop_price=_num(ftrig.get("stop_price")),
        is_sell=_leg_side(ftrig).eval_side == "sell",  # W5j 回修 1 · 共用判法
    )
    return verdict


def _record_checks_pg(checks: list[tuple[int, str]]) -> int:
    """把「本轮真的核对过这条腿、结果是什么」写回台账(`pending_work #449` · 2026-09-08).

    🔴 **为什么非有不可**:`trigger_ledger.last_check_at` / `last_check_result` 两列**建表即有、
    全库零写方**(2026-09-08 现查:任意状态非空行数 **0**)⇒ **「查过但没命中」与「根本没被查」
    在账上完全不可分辨**。`#449` 那次诊断(600760 #1625 日内最低 46.88 破线 46.90 却仍 armed)
    只能靠读源码 + 回放行情才做得出来 —— 根因就是这两列是死的。

    ⚠️ **纯观测,零行为变更**(用户2026-09-08 拍板(略)):
    本函数**不参与任何 fire 判定**,只在判定之后记账;写失败只 warning,绝不影响扫描或推卡。

    ⚠️ 一轮一次批量 UPDATE(约 20 条 armed 腿),不是每腿一次往返。
    """
    if not checks:
        return 0
    from psycopg import sql as _sql  # noqa: F401 · 保持与本文件其余 PG 用法一致

    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.executemany(
                "UPDATE trigger_ledger SET last_check_at = now(), last_check_result = %s "
                "WHERE trigger_id = %s AND ("
                "left(%s, 5) = 'match' OR last_check_result IS NULL "
                "OR left(last_check_result, 9) <> 'tail1448_' "
                "OR (last_check_at AT TIME ZONE 'Asia/Shanghai')::date "
                "<> (now() AT TIME ZONE 'Asia/Shanghai')::date)",
                [(result[:200], tid, result[:200]) for tid, result in checks],
            )
            conn.commit()
            return len(checks)
    except Exception as e:  # noqa: BLE001 · 观测写失败绝不阻断扫描(它不是判定的一部分)
        logger.warning(
            f"trigger_scan · last_check 记账失败(不影响扫描)· {type(e).__name__}: {e!s:.120}"
        )
        return 0


def _mark_fired_pg(
    code: str, matched: list[dict[str, Any]], last_price: float
) -> list[dict[str, Any]]:
    """命中触发器落台账(DEC-158 B6 · status→fired + fired_at/fired_price + 镜像同步)

    返「真持久化成功」的子集(OPS-1:只有它们才推卡/记事件)。
    - 镜像项带 trigger_id(0090 后台账写)→ 按 id fire;
    - 过渡期遗留项无 trigger_id → (code, armed_by|unknown, type) 身份定位(0090 回灌行);
    - 身份也未命中(旧 MCP 只写 JSONB 的错位窗项)→ **收养进台账再 fire**(绝不丢真实触发 ·
      铁律 35)· 收养也失败才作幽灵丢弃 + sync_mirror 自愈。
    """
    from src.db import trigger_ledger as tl_db

    persisted: list[dict[str, Any]] = []
    ghost = 0
    try:
        with db_session() as conn:
            for trig in matched:
                tid = trig.get("trigger_id")
                # ISSUE-0820K · advisory 区间核的到价价随腿走(缺则退回本轮现价)
                _fp = _num(trig.get("fired_price"))
                fired_price = _fp if _fp is not None else last_price
                if tid is not None:
                    fired_id = tl_db.mark_fired(
                        conn,
                        trigger_id=int(tid),
                        fired_price=fired_price,
                        fired_at=trig.get("fired_at"),
                    )
                else:
                    fired_id = tl_db.mark_fired(
                        conn,
                        code=code,
                        armed_by=str(trig.get("armed_by") or "unknown"),
                        trigger_type=str(trig.get("type") or "event"),
                        # DEC-173 · 方向进身份:同键买卖两腿并存时锁定正确那条
                        # (镜像项本就带 action_on_fire · _mirror_item 四代 shape)
                        action_on_fire=trig.get("action_on_fire"),
                        fired_price=fired_price,
                        fired_at=trig.get("fired_at"),
                    )
                    if fired_id is None:
                        # ⚠️ 2026-07-05 统一修改批 · 盘中撤防竞态守卫:同身份存在
                        # disarmed/replaced 终态行 = 疑似陈旧镜像幽灵(刚撤防的触发器
                        # 不得经收养路径复活为 fired)· 弃收养 · 镜像 sync 自愈
                        with conn.execute(
                            "SELECT 1 FROM trigger_ledger WHERE code=%s AND armed_by=%s "
                            "AND trigger_type=%s AND status IN ('disarmed','replaced') LIMIT 1",
                            (
                                code,
                                str(trig.get("armed_by") or "unknown"),
                                str(trig.get("type") or "event"),
                            ),
                        ) as _chk:
                            if _chk.fetchone() is not None:
                                logger.warning(
                                    f"trigger_scan · {code} 无tid镜像项与终态行同身份 · "
                                    f"疑撤防竞态幽灵 · 弃收养(armed_by="
                                    f"{trig.get('armed_by')} type={trig.get('type')})"
                                )
                                ghost += 1
                                continue
                        # 铁律 35 错位窗:旧 MCP 只写 JSONB 未落台账的触发器在此真 fire →
                        # 先收养进台账再 fire(绝不丢真实触发 · app 重启后此路径自然归零)
                        adopted_ids = tl_db.arm_from_jsonb(
                            conn,
                            code=code,
                            triggers=[{k: v for k, v in trig.items() if k != "fired_at"}],
                            default_armed_by=str(trig.get("armed_by") or "unknown"),
                        )
                        if adopted_ids:
                            fired_id = tl_db.mark_fired(
                                conn,
                                trigger_id=adopted_ids[0],
                                fired_price=fired_price,
                                fired_at=trig.get("fired_at"),
                            )
                if fired_id is not None:
                    persisted.append({**trig, "trigger_id": fired_id})
                else:
                    ghost += 1
            if ghost:
                tl_db.sync_mirror(conn, code)  # 幽灵项自愈:镜像重建 · 下轮不再重判
    except Exception as e:  # noqa: BLE001 · 单股写回失败隔离 · 失败则不推卡(OPS-1 防跨重启重复)
        logger.warning(
            f"trigger_scan · {code} 台账 fired 写回失败 · 跳过推卡防重复 · {type(e).__name__}: {e}"
        )
        return []
    if ghost:
        logger.warning(f"trigger_scan · {code} {ghost} 个镜像项台账未命中(已自愈重建镜像)")
    return persisted


# ── ISSUE-0819E2 回归判据的自报(台账 #1123 · 2026-11-11)─────────────────────────────────────────────
# 原判据是一条 18:10 跑的 SQL(收盘价越线 ∧ 腿仍 armed ∧ 不在手抄例外里 ⇒ 疑似回归),按 CURRENT_DATE 锚定、
# 不分买卖侧、例外手抄(只认 open_hold / band_hold)⇒ 与 0825F 同病:11-05 判假报回归、11-06 转绿,而台账没有状态历史、
# 日志只印 ISSUE 号 ⇒ 是哪条腿查不清(11-11 现查能对上 11-05 判据形状的只剩 603198 #4108:买腿 · 11-03 被执行官只放弃今天〔买入放弃已随 DEC-338 退役〕过 ·
# 现 vetoed · last_check 为空 · 当时状态无历史可核)。
# 收盘价越线、扫描 14:59 后才越线的腿与「今天被按住」的各种原因(above_target_hold / touch_hold / 只放弃今天〔已随 DEC-338 退役〕…)
# 本来就不是扫描器的漏。⇒ 改由本扫描**每班自报**,例外只在这里写一次(判据改 manual):
#   ① 本轮到价要开火的 executable 腿,扫完台账上仍是 armed(写回失败 / 幽灵 · 不是被别人改了状态)
#   ② 14:48 尾盘扳机之后的全量档:收盘口径腿今天被 stop_basis_gate 按住(`close_basis_hold@`)却没有任何 14:48 结论
#      —— 0819E2 本体(2026-08-20 修的「交 14:48 判、执行者不存在」死区)
# 非空 ⇒ ERROR 进 errors.db ⇒ 18:20 日报;返回值 `unaccounted` 带码与原因。

#: 收盘口径交接核从几点起(14:48 尾盘扳机之后留两分钟落账)
CLOSE_HANDOFF_CHECK_FROM = time(14, 50)

_SQL_CLOSE_HANDOFF_MISSED = (
    "SELECT trigger_id, code, left(last_check_result, 60) AS r FROM trigger_ledger "
    "WHERE status = 'armed' AND tier = 'executable' "
    "AND coalesce(valid_window, 'session') NOT IN ('t+1_auction', 't+1_tail') "
    "AND left(last_check_result, 17) = 'close_basis_hold@' "
    "AND (last_check_at AT TIME ZONE 'Asia/Shanghai')::date = %s"
)


def _fire_not_persisted(attempted: dict[int, str]) -> list[str]:
    """本轮到价要开火的 executable 腿里,扫完台账仍 `armed` 的(写回失败 / 幽灵)· 读台账实况,不读本轮意图."""
    if not attempted:
        return []
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT trigger_id FROM trigger_ledger WHERE trigger_id = ANY(%s) AND status = 'armed'",
            (sorted(attempted),),
        )
        still = sorted(
            int(r["trigger_id"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()
        )
    return [f"{attempted[t]}#{t}(到价要开火 · 台账仍 armed)" for t in still]


def _close_handoff_missed(today: date) -> list[str]:
    """收盘口径腿今天被盘中按住、14:48 尾盘扳机却没留结论(`tail1448_*`)的腿 = ISSUE-0819E2 本体."""
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL_CLOSE_HANDOFF_MISSED, (today,))
        rows = cur.fetchall()
    out: list[str] = []
    for r in rows:
        tid, code, res = (
            (r["trigger_id"], r["code"], r["r"]) if isinstance(r, dict) else (r[0], r[1], r[2])
        )
        out.append(f"{code}#{tid}(收盘口径腿 · 14:48 尾盘扳机今天没核 · {res})")
    return out


def self_report_unaccounted(
    attempted: dict[int, str], *, mode: str, now: datetime
) -> list[str] | None:
    """本班自报 · 读不成 ⇒ None(回执印「没核成」· 不假装干净)."""
    try:
        out = _fire_not_persisted(attempted)
        if mode == "full" and now.time() >= CLOSE_HANDOFF_CHECK_FROM:
            out += _close_handoff_missed(now.date())
    except Exception as e:  # noqa: BLE001 · 自报失败不拖垮扫描
        logger.warning(f"trigger_scan · 自报核对失败 · {type(e).__name__}: {e!s:.120}")
        return None
    if out:
        logger.error(
            f"trigger_scan · executable 腿该响没响、也没记按住原因 {len(out)} 条 "
            f"{' / '.join(out[:5])} ⇒ 疑似回归(ISSUE-0819E2)"
        )
    return out


_SCAN_MODES = ("full", "auction", "exec_only")


def _executable_only(armed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """非 full 模式的扫描面:每个 code 只留 tier='executable' 的腿,一条都不剩的 code 整个丢掉."""
    out: list[dict[str, Any]] = []
    for cand in armed:
        trigs = [
            t
            for t in (cand.get("armed_triggers") or [])
            if isinstance(t, dict) and str(t.get("tier") or "advisory") == "executable"
        ]
        if trigs:
            out.append({**cand, "armed_triggers": trigs})
    return out


def run_trigger_scan(*, mode: str = "full") -> dict[str, Any]:
    """盘中 armed_triggers 触发扫描 · 外壳:一轮内买入侧研究锚位到价卡合批,扫完统一发(DEC-275 · 见 `_ADV_BATCH`)."""
    _adv_batch_begin()
    try:
        return _run_trigger_scan(mode=mode)
    finally:
        _adv_batch_flush()


# rule:stop.two_kinds
def _run_trigger_scan(*, mode: str = "full") -> dict[str, Any]:
    """盘中 armed_triggers 触发扫描(三个 job 共用一份实现 · 见 `_SCAN_MODES`)

    DEC-128 A4/N6 · 纯 SQL+行情 0 LLM(哲学 3)· 触发即飞书 C 类卡 + intraday_analysis + 标记 fired。
    """
    if mode not in _SCAN_MODES:
        raise ValueError(f"trigger_scan · 非法 mode {mode!r}(合法:{_SCAN_MODES})")
    now = now_cn()
    if mode == "auction":
        if not _is_auction_result_window(now):
            return {"mode": mode, "scanned": 0, "fired": 0, "skipped_reason": "不在竞价结果窗"}
    elif not _is_continuous_trading(now):
        return {"mode": mode, "scanned": 0, "fired": 0, "skipped_reason": "盘外/午休时段"}

    from src.db import candidate_pool as cp_db

    catalyst_feed_n = _scan_catalyst_feed(now) if mode == "full" else 0

    # ⭐ DEC-278 ④ · R1 浮盈保护腿盘中刷新(只在 5 分钟全量档:1 分钟高点 → 峰值 → 首挂 / 只升不降)
    #   放在读 armed 面之前 ⇒ 本轮新挂 / 上移的腿本轮就被核;失败只记日志,不拖垮扫描。
    profit_guard_res = _refresh_profit_guards_safe() if mode == "full" else None
    # ⭐ DEC-278 ⑬ · 持仓清零 ⇒ 卖出侧单与腿收口(全量 / 竞价两档 · 先于读 armed 面 ⇒ 本轮就不再核它们)
    if mode in ("full", "auction"):
        _settle_premise_gone_safe()
    armed = cp_db.list_armed_candidates()
    # ⭐ DEC-158 C8 · 扫描面扩 holdings:持仓 code 不在候选池时(镜像 UPDATE 0 行)
    # position_guard 等台账触发器会成扫描盲区 → 直读台账 JOIN holdings 补面(同形合并 · 去重)
    from src.db import trigger_ledger as _tl_scan

    armed.extend(_tl_scan.list_armed_for_holdings(exclude_codes={a["code"] for a in armed}))
    armed.extend(_tl_scan.list_armed_orphans(exclude_codes={a["code"] for a in armed}))
    # 🪦 W5j:三档都先筛掉 executable 买腿(夜里不再武装买入腿 · 已挂的也不再到价)
    armed, buy_legs_detail, unknown_side_detail = _drop_executable_buy(armed)
    buy_legs_dropped = len(buy_legs_detail)
    if mode != "full":
        armed = _executable_only(
            armed
        )  # DEC-225 · 竞价 / 1 分钟两档只盯执行腿(W5j 起 = 可执行卖出腿)
    if not armed:
        return {
            "mode": mode,
            "scanned": 0,
            "fired": 0,
            "catalyst_feed": catalyst_feed_n,
            "executable_buy_legs_dropped": buy_legs_dropped,
            "executable_buy_legs_dropped_detail": buy_legs_detail,
            "executable_unknown_side_legs": unknown_side_detail,
        }

    today_iso = today_cn().isoformat()
    prices = _fetch_last_prices([a["code"] for a in armed])
    # ISSUE-0820K · advisory 价格腿用 1 分钟区间极值核(只在 full 模式:其余两档只盯 executable)
    _today_d = today_cn()
    adv_bars: dict[str, list[dict[str, Any]]] = {}
    if mode == "full":
        _adv_codes = sorted(
            {
                str(a["code"])
                for a in armed
                if isinstance(a.get("armed_triggers"), list)
                and any(
                    isinstance(t, dict) and _is_advisory_price_leg(t) for t in a["armed_triggers"]
                )
            }
        )
        adv_bars = _advisory_bars_for(_adv_codes, _today_d)

    # ⭐ 当日强利空命中的 armed code(DEC-223 · 判据见 `_compute_hard_negative_hits`)
    # ⚠️ DEC-162 P3-6 · None=扫描不可读(≠ 无命中)· dispatch 传 sentinel 让机械核对 ③ skip
    #
    # 🔴 **DEC-223 · 这里原来还有一段「整 code 冻结」,已删**(supersede DEC-161 B4 的冻结动作):
    #     if code in frozen_codes:
    #         _push_trigger_freeze_card(...); continue   # ← 连 fire 判定都不做
    #   删它的四条理由,每一条都是独立成立的:
    #   ① **它把正确的路短路了** —— `_dispatch_fired` 早就把 `exclude_hit` 传进机械核对 ③,
    #      executable fired 遇利空会出**复核卡**而不是执行卡,B4 要堵的
    #      「fired 即执行遇利空」盲区**由 ③ 堵住的**;冻结跑在 ③ 前面,把它整个跳过。
    #   ② **advisory 腿根本没有那个盲区** —— B3 钦定 advisory fired 只推信息卡、
    #      不预授权任何买卖,冻它纯属漏机会。(600967 那条正是 advisory)
    #   ③ **它冻的常常是冻不动的东西** —— `_trigger_matches` 第一行就是
    #      `if trigger.get("fired_at"): return False`,已 fired 的腿结构上不可能再 fire。
    #      600967 的腿 10:35 已 fired,13:00 却推出一张说「fire 跳过」的卡:
    #      **卡面描述的防御动作在结构上不可能发生**。
    #   ④ **卡面那句「该 code 到价不再推执行/信息卡(今日)」是红线 9 禁止的静默** ——
    #      按条件截断推送。现在改成:照常推,卡面把利空写进去,由人裁(哲学 1)。
    hard_neg_result = _compute_hard_negative_hits(armed, _load_catalyst_keywords())
    exclude_scan_ok = hard_neg_result is not None
    frozen_codes = hard_neg_result or {}

    fired_events: list[dict[str, Any]] = []
    # 🔴 `#449`:本轮真核对过的腿 → (trigger_id, 结果串)· 纯观测,不参与任何判定
    checks_seen: list[tuple[int, str]] = []
    #: 本轮到价要开火的 executable 腿 → 码(ISSUE-0819E2 自报 · 见 `self_report_unaccounted`)
    attempted_exec: dict[int, str] = {}
    #: 止损腿在扫描那一拍做的机械核对(trigger_id → verdict · 派工单 CFIX 第 2 条 · 派发直接用)
    stop_verdicts: dict[int, dict[str, Any]] = {}
    for cand in armed:
        code = cand["code"]
        last_price = prices.get(code)
        if last_price is None:
            # 缺价本轮不判(下轮重试 · 诚实降级)· 🔴 2026-10-09(「腿 × 情况」矩阵 G14):照样记一笔
            #   `no_quote` —— 原来直接跳过,`last_check_result` 停在上一轮的「没到」⇒ 「没到」与「没看见」又分不开
            #   (`#449` 立这两列正是为了把它们分开)。窗口腿归专属扳机,不在这里记。
            for _t in cand.get("armed_triggers") or []:
                if (
                    isinstance(_t, dict)
                    and _t.get("trigger_id") is not None
                    and _t.get("valid_window") not in ("t+1_auction", "t+1_tail")
                ):
                    checks_seen.append((int(_t["trigger_id"]), "no_quote@—(本轮无行情 · 下轮重试)"))
            continue
        triggers = cand.get("armed_triggers") or []
        if not isinstance(triggers, list):
            continue
        matched: list[dict[str, Any]] = []  # 本码本轮命中(快照)· 仅写回 PG 成功后推卡/记事件
        # DEC-175 §6.4:止损双闸要 low/change_pct 富字段 —— **本码只取一次**且仅在真有
        # 止损腿时取(富行情是额外一次实时行情请求,不能每腿发一次)。
        _sb_facts: dict[str, float | None] | None = None
        for trig in triggers:
            if not isinstance(trig, dict):
                continue
            # ⚠️ DEC-171 批2(design_C §5.1 · R1 §1.5-3 前置依赖):竞价/尾盘窗腿由
            #   09:26/14:48 专属扳机 eval(mechanical_checks 全维),trigger_scan 只扫
            #   session/today/NULL 价格线腿——不排除则竞价腿 value 被盘中价格误 fire。
            if trig.get("valid_window") in ("t+1_auction", "t+1_tail"):
                continue
            _tid = trig.get("trigger_id")
            # 🔴 派工单 C 组 C1(#1355):生效日 > 今天的腿(当天买入成交挂的卖出腿)不触发、不进待判、不出到价卡、不被代卖;
            #    台账照记一笔看到的价(「没生效」与「没到」分开 · #449 同理)· 当天价破结构位的读数由分钟盯盘发 `holding_structure_broken`
            if not _tl_scan.effective_on(trig.get("effective_from"), today_iso):
                if _tid is not None:
                    checks_seen.append(
                        (
                            int(_tid),
                            f"not_effective@{last_price}(生效日 {trig.get('effective_from')})",
                        )
                    )
                continue
            # ISSUE-0820K · advisory 价格腿:区间极值(有分钟线)/ 采样现价(无);executable 腿仍按现价
            probe_price, probe_tag = last_price, ""
            if mode == "full" and _is_advisory_price_leg(trig):
                probe_price, probe_tag = advisory_probe_price(
                    trig, adv_bars.get(code), _today_d, last_price
                )
            _matched_now = _trigger_matches(trig, probe_price, today_iso)
            _seen_idx: int | None = None
            if _tid is not None:
                # 记「看到的现价」而不只是「命中与否」—— #449 的诊断卡在这里:
                # 事后没人知道扫描当时看到的是 47.07 还是 46.88。
                # ISSUE-0820K:advisory 腿并记核的是哪种价(`(1m区间)` / `(采样·无分钟线)`),
                # 「没到」与「没看见」在台账上从此长得不一样。
                _seen_idx = len(checks_seen)
                _tag = f"({probe_tag})" if probe_tag else ""
                checks_seen.append(
                    (int(_tid), f"{'match' if _matched_now else 'no_match'}@{probe_price}{_tag}")
                )
            # 🔴 派工单 C 组 C2(规则 `stop.two_kinds`):`hold_15m` 结构止损 = 现价 ≤ 结构位**连续** N 分钟才算到价 ——
            #    每一拍走一次计时(首次跌破记时点 · 收回清零 · 状态住腿上 ⇒ 扫描重启不丢);没满 N 分钟 ⇒ 不开火、腿不消耗
            _hold_n = (
                _tl_scan.hold_minutes_of(trig)
                if str(trig.get("tier") or "advisory") == "executable"
                else None
            )
            if _hold_n and _tid is not None:
                try:
                    with db_session() as _hc:
                        _hold_fire, _hold_why = _tl_scan.struct_hold_step(
                            _hc, trigger_id=int(_tid), below=_matched_now, now=now, hold_min=_hold_n
                        )
                        _hc.commit()
                except Exception as e:  # noqa: BLE001 · 计时读写失败 ⇒ 这一拍不判(下一拍重核 · 不把库错当到价)
                    logger.warning(
                        f"trigger_scan · {code} #{_tid} hold_15m 计时失败 · {type(e).__name__}: {e!s:.100}"
                    )
                    _hold_fire, _hold_why = False, f"计时读写失败 {type(e).__name__}"
                if _matched_now and not _hold_fire:
                    if _seen_idx is not None:
                        checks_seen[_seen_idx] = (
                            int(_tid),
                            f"hold_{_hold_n}m@{probe_price}({_hold_why})",
                        )
                    continue
            # 🪦 W5j:「到过未触发」卡(executable 买腿 · 2026-10-08)随 executable 买腿退场删
            if _matched_now:
                # DEC-175 §6.4 止损双闸(消费侧):`stop_basis='close'` 的腿盘中不因现价
                # 跌破就触发,须同时满足灾难条件(最低破位 ∧ 跌幅近跌停)。收盘是否真跌破
                # 交 14:48 尾盘扳机判 —— 治「日内插针把本不该走的仓扫出去」。
                if _num(trig.get("stop_price")) is not None and _sb_facts is None:
                    _sb_facts = _fetch_quote_fields([code]).get(code) or {}
                ok, why = stop_basis_gate(
                    trig, _sb_facts or {}, code, name=cand.get("name") or None
                )
                if not ok:
                    logger.info(
                        f"trigger_scan · {code} #{trig.get('trigger_id')} 收盘口径闸 · {why}"
                    )
                    # 🔴 W1-2(2026-09-11 · AUDIT-2026-09-11 N18):闸挡从只进日志升到台账列 ——
                    #    此前这里已经写了 `match@价`,台账「match + armed」长得就像哑弹(#573 误登的
                    #    第三个误导源)。改写成 `close_basis_hold@价`:到线了、但按收盘口径盘中不触发。
                    #    ⚠️ 只动 last_check_result 的写法,闸本身一个字不动(段一「不做」)。
                    if _seen_idx is not None and _tid is not None:
                        checks_seen[_seen_idx] = (int(_tid), f"close_basis_hold@{last_price}")
                    continue
                _open_bad: list[str] = []
                # W5j 回修 1:三道按住态只施于共用判法判出的买入侧(executable 买腿已在扫描面筛掉 ⇒ 实际只剩观察档买腿)
                _buy_side_leg = _leg_side(trig).eval_side == "buy"
                if _buy_side_leg and _has_open_gate(trig.get("mechanical_checks")):
                    if _sb_facts is None:
                        _sb_facts = _fetch_quote_fields([code]).get(code) or {}
                    _open_bad = open_gate_violations(
                        trig.get("mechanical_checks"), (_sb_facts or {}).get("open")
                    )
                if _open_bad:
                    _opx = (_sb_facts or {}).get("open")
                    logger.info(
                        f"trigger_scan · {code} #{trig.get('trigger_id')} 开盘闸未满足 · "
                        f"{' / '.join(_open_bad)} ⇒ open_hold(当日不触发 · 腿不消耗)"
                    )
                    if _seen_idx is not None and _tid is not None:
                        checks_seen[_seen_idx] = (int(_tid), f"open_hold@{_opx}")
                    continue
                if _buy_side_leg:
                    from src.core.realize_guard import above_target_violation, realize_target_of

                    _over = above_target_violation(
                        last_price, realize_target_of(trig.get("source_decision_id"))
                    )
                    if _over:
                        logger.info(
                            f"trigger_scan · {code} #{trig.get('trigger_id')} {_over} ⇒ above_target_hold(不触发 · 腿不消耗)"
                        )
                        if _seen_idx is not None and _tid is not None:
                            checks_seen[_seen_idx] = (int(_tid), f"above_target_hold@{last_price}")
                        continue
                from src.db.trigger_lint import price_band_violations

                _band_px = last_price
                _band_bad = (
                    price_band_violations(
                        trig.get("mechanical_checks"),
                        last_price,
                        touch_price=probe_price,
                        trigger_type=str(trig.get("type") or ""),
                    )
                    if _buy_side_leg
                    else []
                )
                if _band_bad:
                    logger.info(
                        f"trigger_scan · {code} #{trig.get('trigger_id')} 现价护栏未满足 · "
                        f"{' / '.join(_band_bad)} @ {_band_px} ⇒ band_hold(腿不消耗)"
                    )
                    if _seen_idx is not None and _tid is not None:
                        checks_seen[_seen_idx] = (int(_tid), f"band_hold@{_band_px}")
                    continue
                # 🔴 派工单 CFIX 第 2 条:结构止损 / 灾难止损在**扫描这一拍**就做机械核对(价格事实 = 这一拍的价 · 派发时不再重核)——
                #    腿上非价格条款没过 ⇒ 不开火、腿不消耗(保持在位 · 下一拍照常再核 · `hold_15m` 计时也不丢)· 台账记
                #    `stop_cond_hold@价` · 复核卡照推(不静默);过了 ⇒ 这一份结论交派发直接用(修前派发时再取报价弹回一个价位 ⇒
                #    执行复核 ⇒ 机器不卖、腿已消耗)
                if str(trig.get("tier") or "advisory") == "executable" and _is_stop_leg(trig):
                    _probe = {
                        **trig,
                        "code": code,
                        "fired_price": probe_price,
                        "fired_at": now.isoformat(timespec="seconds"),
                    }
                    _exclude = (
                        frozen_codes.get(code) if exclude_scan_ok else _EXCLUDE_SCAN_UNAVAILABLE
                    )
                    _sv = _dispatch_verdict(code, _probe, _exclude)
                    if not _sv["passed"]:
                        logger.info(
                            f"trigger_scan · {code} #{_tid} 止损到线但腿上条件没过 · {_sv.get('first_fail')} ⇒ "
                            "stop_cond_hold(腿不消耗 · 下一拍再核)"
                        )
                        if _seen_idx is not None and _tid is not None:
                            checks_seen[_seen_idx] = (
                                int(_tid),
                                f"stop_cond_hold@{probe_price}({str(_sv.get('first_fail') or '')[:80]})",
                            )
                        _push_exec_review_card(
                            code, cand.get("name") or code, _probe, last_price, _sv, leg_kept=True
                        )
                        continue
                    if _tid is not None:
                        stop_verdicts[int(_tid)] = _sv
                trig["fired_at"] = now.isoformat(timespec="seconds")
                # ISSUE-0820K · 到价价 = 核用的那个价(区间极值 / 现价);卡面与台账都印它,并标来源
                trig["fired_price"] = probe_price
                if probe_tag == _ADVISORY_INTERVAL_TAG:
                    trig["fired_via"] = "1m_interval"
                matched.append(dict(trig))
        if not matched:
            continue
        # ISSUE-0819E2 自报(#1123):记下本轮要开火的 executable 腿 · 扫完按台账实况核还 armed 的
        attempted_exec.update(
            {
                int(t["trigger_id"]): code
                for t in matched
                if t.get("trigger_id") is not None
                and str(t.get("tier") or "advisory") == "executable"
            }
        )
        # ⭐ OPS-1(DEC-144 · 2026-06-20):先写回 PG 成功 → 再推卡 + 记事件(治"推卡先于写回 +
        # alerts 进程内 LRU 节流重启即清 = 重复推送向量")。写回失败则跳过(不推卡不记事件)·
        # 下轮 5min fired 未持久化 → 重判重试(诚实 · 不漏不重)。
        # ⚠️ DEC-158 B6:写回从「JSONB 整组覆盖」改「台账 mark_fired(status→fired + fired_at/
        # fired_price)+ 镜像同步」· fired 行进台账受 B4 必处置硬闸管(治 45 fired 未清)。
        matched = _mark_fired_pg(code, matched, last_price)
        if not matched:
            continue
        # ⭐ DEC-172 · 本轮本码 executable 命中的**方向集**(同向 advisory 抑制 · 见 _dispatch_fired)
        exec_sides = frozenset(
            _tl_scan.judge_leg_side(t).eval_side  # W5j 回修 1 · 共用判法
            for t in matched
            if str(t.get("tier") or "advisory") == "executable"
        )
        # executable 先推(执行口径优先落地),advisory 随后(同向被抑制时不推)
        matched.sort(key=lambda t: 0 if str(t.get("tier") or "advisory") == "executable" else 1)
        for ftrig in matched:
            fired_events.append(
                {
                    "code": code,
                    "name": cand.get("name") or code,
                    "trigger": ftrig,
                    "last_price": last_price,
                }
            )
            # ⭐ DEC-161 B3 · 按 tier 分流:executable → 机械核对(执行卡/复核卡)· advisory → 信息卡
            #   (替代旧 _push_trigger_card 的「进 Project 重新分析」· 拍板1 fired 即执行不再重分析)
            # DEC-162 P3-6 · exclude 扫描不可用 → 传 sentinel(③ skip · 非假「无利空」)
            exclude_hit = frozen_codes.get(code) if exclude_scan_ok else _EXCLUDE_SCAN_UNAVAILABLE
            _dispatch_fired(
                code,
                cand.get("name") or code,
                ftrig,
                last_price,
                exclude_hit,
                executable_sides=exec_sides,
                stop_verdict=(
                    stop_verdicts.get(int(ftrig["trigger_id"]))
                    if ftrig.get("trigger_id") is not None
                    else None
                ),
            )

    # 🔴 `#449`:先记账再推事件 —— 记账失败不影响下面任何一步(它只是观测)
    _record_checks_pg(checks_seen)
    # ISSUE-0819E2 回归判据改本班自报(#1123 · 在记账之后核 ⇒ 本轮的按住原因已落账)
    unaccounted = self_report_unaccounted(attempted_exec, mode=mode, now=now)
    inserted = _write_trigger_event_pg(fired_events)
    if fired_events:
        # DEC-158 B4 · fired 未处置快照刷新(沙箱 postflight 文件桥)· 失败不冒泡
        from src.db import trigger_ledger as _tl

        _tl.export_fired_undisposed_snapshot()
    # DEC-158 B7 · 每轮扫完顺手渲染本地台账页(复用本轮 live 报价 · 旁路失败不冒泡)
    if mode == "full":
        from src.render.trigger_dashboard import render_trigger_dashboard

        render_trigger_dashboard(prices=prices)
        _maybe_push_pending_reminder(armed, now, today_iso)  # ⭐ P3-9(DEC-144)· 见下
    if fired_events or catalyst_feed_n or frozen_codes:
        logger.info(
            f"trigger_scan[{mode}] · armed={len(armed)} quoted={len(prices)} "
            # DEC-223:`hard_neg` 是**命中数**不再是冻结数(冻结动作已退役 · 见主循环墓碑)
            f"fired={len(fired_events)} pg={inserted} hard_neg={len(frozen_codes)} "
            f"catalyst_feed={catalyst_feed_n}"
        )
    return {
        "mode": mode,
        "scanned": len(armed),
        "quoted": len(prices),
        "fired": len(fired_events),
        # DEC-223 改名:旧 key `frozen`(冻结了几只)→ `hard_negative`(强利空命中几只 · 不再冻结)
        "hard_negative": len(frozen_codes),
        "catalyst_feed": catalyst_feed_n,
        # ISSUE-0819E2 自报(#1123):该响没响、也没记按住原因的 executable 腿(None = 本班没核成)
        "unaccounted": unaccounted,
        # W5j · 本轮从扫描面筛掉的 executable 买腿条数与明细(不到价 · 不出卡 · 如实进回执 · 不含已 fired 的存量)
        "executable_buy_legs_dropped": buy_legs_dropped,
        "executable_buy_legs_dropped_detail": buy_legs_detail,
        # W5j 回修 1 · 方向判不清、按卖出保护腿照常扫的 executable 腿(每条一行 warning)
        "executable_unknown_side_legs": unknown_side_detail,
        # DEC-278 ④ · R1 浮盈保护腿本轮首挂 / 上移了哪几只(None = 非全量档或刷新失败)
        "profit_guard": (
            None
            if profit_guard_res is None
            else {
                "armed": [x["code"] for x in profit_guard_res.get("armed", [])],
                "raised": [x["code"] for x in profit_guard_res.get("raised", [])],
            }
        ),
    }


@scheduled_job(
    trigger="cron",
    operation="trigger_scan",
    trading_day_only=True,
    hour="9-14",
    minute="*/5",
    day_of_week="mon-fri",
)
def job_trigger_scan() -> dict[str, Any]:
    """盘中 armed_triggers 触发扫描 · 工作日 09:30-15:00 每 5 分钟(午休 early-return)· mode=full"""
    return run_trigger_scan(mode="full")


@scheduled_job(
    trigger="cron",
    operation="trigger_scan_auction",
    trading_day_only=True,
    hour=9,
    minute=27,
    day_of_week="mon-fri",
)
def job_trigger_scan_auction() -> dict[str, Any]:
    """09:27 · executable 腿按 09:25 撮合价核一次到价(DEC-225「竞价价也算到价」)

    与 09:26 `auction_trigger` 分工:那边核**竞价腿 / t+1_auction 腿**的竞价专属条件(撤单率 · 价格带 · 模板);
    这边把 **session 到价腿**的价格条件按撮合价核一次,fire 走同一条 `_dispatch_fired` ⇒ 执行卡与盘中同一张脸。
    """
    return run_trigger_scan(mode="auction")


@scheduled_job(
    trigger="cron",
    operation="trigger_scan_exec_1min",
    trading_day_only=True,
    hour="9-14",
    minute=_EXEC_1MIN_MINUTES,
    day_of_week="mon-fri",
)
def job_trigger_scan_exec_1min() -> dict[str, Any]:
    """盘中每分钟(避开 */5)· 只核 executable 腿(DEC-225「到价的当时」5 分钟 → 1 分钟)"""
    return run_trigger_scan(mode="exec_only")


@scheduled_job(
    trigger="cron",
    operation="held_protection_roll_am",
    trading_day_only=True,
    hour=8,
    minute=50,
    day_of_week="mon-fri",
)
# rule:holding.protection_rolls_daily
def job_held_protection_roll_am() -> dict[str, Any]:
    """持有期保护腿开盘前补顺延 · 交易日 08:50(接缝批 2026-11-23 · DEC-338 C13 的兜底 · 0-LLM)

    逐日顺延靠 16:20 `trigger_ledger_lifecycle`;某天它没跑,当天到期的保护腿次日盘中不响。
    本班把「到期日早于今天还 armed」的持有期保护腿顺延到今天(判据与 16:20 同一句 · `trigger_ledger.roll_held_protection_catchup`)。
    16:20 正常跑过的日子没有行可动。只改到期日与留痕,不产判断、不动价位。

    🔴 派工单 C 组 C1.3 / C2.4(DEC-341):顺延之后 ① 庭昨夜写的剧本结构止损同步到腿(只收紧)② 每只持仓核一条**生效的**
    结构止损与一条**生效的**灾难止损,缺 ⇒ 按最近一份剧本 / 指令补挂并推卡(`src/db/holding_stops.py` · 照抄不产判断)。
    """
    from src.db import holding_stops as hs
    from src.db import trigger_ledger as tl_db

    d = today_cn()
    codes = tl_db.roll_held_protection_catchup(today_iso=d.isoformat())
    # 🔴 派工单 CFIX 第 9 条:先补腿、后同步(补腿是「这只仓今天有没有会执行的止损」· 同步只是把剧本更紧的价抄到腿上)·
    #    两步各自逐票保存点(`holding_stops` 里)⇒ 一只票抛错只回滚它自己、其余照做;失败的提交之后推 P0 点名
    #    (修前两步同一事务、没有保存点 ⇒ 任一票抛错整笔回滚、所有票都不补)
    with db_session() as conn:
        ensured = hs.ensure_two_stops(conn, today=d)
        synced = hs.sync_structure_stops_from_scripts(conn, service_date=d)
        conn.commit()
    failed = [*(ensured.get("failed") or []), *(synced.get("failed") or [])]
    hs.push_failed_p0(failed, d)
    return {
        "rolled_codes": codes,
        "n": len(codes),
        "stops_synced": synced.get("applied") or [],
        "stops_sync_refused": synced.get("refused") or [],
        "stops_backfilled": ensured.get("backfilled") or [],
        "stops_missing": ensured.get("missing") or [],
        "stops_failed": failed,
    }


@scheduled_job(
    trigger="cron",
    operation="trigger_ledger_lifecycle",
    trading_day_only=True,
    hour=16,
    minute=20,
    day_of_week="mon-fri",
)
def job_trigger_ledger_lifecycle() -> dict[str, Any]:
    """触发器台账生命周期 · 工作日 16:20(EOD 后)· DEC-158 B6

    ① 过期归档:armed 且 **expiry ≤ today** → status='expired'(归档不删 · 镜像同步)·
       治「过期未清 24」——跑完后 PG 不变量:**无 expiry≤today 且 status=armed 的行**。
       ⚠️ 边界 2026-08-31 由 `<` 收紧为 `<=`(AUDIT A-14):本 job 跑在 16:20 收盘后,
       「有效期至 D」的腿在 D 收盘时就该归档;原 `<` 让它多活一个交易日,
       期间台账与卡面显示 armed/executable 而它已经死了(实测 002458 `#1479`)。
       判据单一真相在 `src.db.trigger_ledger.expire_stale`,本处只是引述。
       🔴 W5n S1(C13):持有期保护腿(当前这段持仓里武装的 armed 卖出 below 腿)不归档,`expiry` 顺延到下一个
       交易日(`held_over` 记原到期日)—— 不变量照旧成立(顺延后它的 expiry > today)。
    ② fired 陈化升级(DEC-161 B5 收紧 7→3 天 · executable 档 1 天)· fired 无 disposed_at →
       飞书告警卡(B4 postflight 管当日 · 本处管漏网陈化 · 治双环 06-24 fired 无人接 21 天)。
    ③ DEC-161 B5 · 跨 armer 同码同向合并提醒(同 code+type 多武装方 → 提醒夜链庭 / 作战台合并 · evening 已随 v4 退役)。
    """
    from src.db import trigger_ledger as tl_db

    # 铁律 35 错位窗补丁(B9):收养 Cowork app 重启前旧 MCP 整组写的 JSONB-only 触发器
    # (app 重启后自然归零 · contract 收口小 DEC 时随 JSONB 段退役)
    try:
        with db_session() as conn:
            adopted = tl_db.adopt_legacy_mirror_items(conn)
    except Exception as e:  # noqa: BLE001 · 收养失败不阻塞过期归档
        logger.warning(f"trigger_ledger_lifecycle · 收养失败 · {type(e).__name__}: {e}")
        adopted = -1

    today_iso = today_cn().isoformat()
    expired_codes = tl_db.expire_stale(today_iso=today_iso)
    try:
        with db_session() as conn:
            orphan_legs = tl_db.disarm_orphan_protection_legs(conn)
    except Exception as e:  # noqa: BLE001 · 撤防失败不阻塞过期归档主链
        logger.warning(f"trigger_ledger_lifecycle · 孤儿保护腿撤防失败 · {type(e).__name__}: {e}")
        orphan_legs = []

    # DEC-161 B5 · fired 陈化分级:所有档 >3 天 + executable 档 >1 天(执行型不允许久悬)· union 去重
    stale = _collect_stale_fired(tl_db)
    if stale:
        _push_stale_fired_card(stale)
    # DEC-161 B5 · 跨 armer 同码同向合并提醒(提醒不撤防 · evening 处置)
    merge_candidates = _detect_merge_candidates()
    snapshot_n = tl_db.export_fired_undisposed_snapshot()  # B4 文件桥每日兜底刷新
    from src.render.trigger_dashboard import render_trigger_dashboard  # B7 · EOD 渲染

    render_trigger_dashboard()
    logger.info(
        f"trigger_ledger_lifecycle · adopted={adopted} expired_codes={len(expired_codes)} "
        f"stale_fired={len(stale)} merge_candidates={len(merge_candidates)} snapshot={snapshot_n}"
    )
    return {
        "adopted": adopted,
        "expired_codes": expired_codes,
        "orphan_legs_disarmed": len(orphan_legs),
        "stale_fired": len(stale),
        "merge_candidates": len(merge_candidates),
        "snapshot": snapshot_n,
    }


def _collect_stale_fired(tl_db: Any) -> list[dict[str, Any]]:
    """DEC-161 B5 · fired 陈化分级:所有档 >3 天 · executable 档 >1 天 · union 去重(纯组装)."""
    stale_3d = tl_db.list_fired_undisposed(older_than_days=3)
    stale_1d = tl_db.list_fired_undisposed(older_than_days=1)
    by_id: dict[Any, dict[str, Any]] = {r["trigger_id"]: r for r in stale_3d}
    for r in stale_1d:
        if str(r.get("tier")) == "executable":
            by_id[r["trigger_id"]] = r
    return sorted(by_id.values(), key=lambda r: str(r.get("fired_at") or ""))


def _detect_merge_candidates() -> list[dict[str, Any]]:
    """DEC-161 B5 · 跨 armer 同码同向(code+type)多武装方合并提醒(推卡不撤防 · 失败不冒泡)."""
    try:
        from src.db import trigger_ledger as tl_db

        cands = tl_db.list_multi_armer_conflicts()
        if cands:
            from src.feishu.alerts import alert_trigger_merge_candidates

            alert_trigger_merge_candidates(cands)
        return cands
    except Exception as e:  # noqa: BLE001 · 合并提醒失败不阻塞 lifecycle 主流程
        logger.warning(f"trigger_ledger_lifecycle · 合并提醒失败 · {type(e).__name__}: {e}")
        return []


def _push_stale_fired_card(stale: list[dict[str, Any]]) -> None:
    """fired 陈化未处置升级告警(DEC-161 B5 · 所有档 >3 天 / executable 档 >1 天)· 当日 1 次节流"""
    from src.feishu.alerts import _safe_send, _should_send
    from src.feishu.cards import CardPayload

    alert_key = f"trigger_stale_fired:{today_cn().isoformat()}"
    if not _should_send(alert_key):
        return
    lines = [
        f"{r['code']} · [{r.get('tier') or 'advisory'}] "
        f"{render_trigger_condition(r['trigger_type'], r['value'])} · "
        f"fired @ {r['fired_at']} · 武装方 {r['armed_by']}"
        for r in stale[:10]
    ]
    if len(stale) > 10:
        lines.append(f"……共 {len(stale)} 条(台账 status='fired' AND disposed_at IS NULL 可查全量)")
    payload = CardPayload(
        template="D",  # 台账维护提醒=系统类(D 正名 · DEC-200 §5.6;到价机会卡族仍是 C)
        urgency="urgent",
        title=f"⚠️ 触发器 fired 陈化未处置 · {len(stale)} 条(>3天 / executable >1天 · DEC-161 B5)",
        info_lines=lines,
        guidance=[
            "fired 必处置(DEC-158 B4):升级 conditional_buy / 放弃(写理由)/ 重新武装 三选一",
            "处置走 manage_trigger / record_decision · 台账 disposed_at 落库后本告警消失",
        ],
        project_action_block=(
            "⚡ 直接命令:打开 Claude Code「投研对话」(Code 标签页新会话说「开投研对话」) · "
            "输入「列出 fired 未处置触发器并逐个给处置建议(list_trigger_ledger status=fired)」"
        ),
        priority="high",
    )
    _safe_send(payload, alert_key)


__all__ = [
    "job_trigger_ledger_lifecycle",
    "job_trigger_scan",
]
