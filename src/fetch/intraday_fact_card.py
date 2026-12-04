"""盘中事实卡宿主 —— 四段写方(入场带段 DEC-342 已删),**只把和你的盘子 / 研究面相关的新事件拼成一张卡**(0-LLM · 只印不武装)

DEC-245 D8.1(2026-09-26)把四张 5 分钟事实卡合成一张;DEC-275(2026-10-08用户拍板)把卡面口径从(略)
改成「盘子 + 研究面」。

## 它治的是哪条病

- DEC-245 之前:09-21 ~ 09-24 四族 5 分钟卡每日 55 ~ 74 张,各自推卡、各自去重 ⇒ 合一张(D8.1)。
- DEC-275:合并后仍每日 33 ~ 48 张。10-08 全天 48 张 · 262 条内容里 **187 条(71%)是与持仓 / 预案 / 方向研究面
  都无关的全市场涨停炸板**(同花顺涨停池 / 炸板池 / 连板天梯直接可见),涨停池 199 条里 127 条「原因未出」;
  入场带搭车 232 行只有 5 行是新落带;异动存量榜复读 85 行。用户:(略)。
  回放(`scratchpad fact_analysis.py` · 09-28 / 29 / 30 / 10-08):33 / 35 / 41 / 48 张 → 12 / 11 / 19 / 26 张。

## 🔴 改的是卡面,不是写方(红线 9 · v7.1 #3 · DEC-171 决议 7 / 12)

- 四段**各自的判据 / 去重 / 结果账一个字不动**:`run_intraday_limit_watch(push=False)` / `run_volume_surge_watch(push=False)` /
  `run_event_sentinel(push=False)` / `run_fetch_anomaly_5min(now, push=False)` 照旧写 `intraday_analysis` 快照、
  `volume_surge_daily`、`event_inbox`、t1 资格单 —— 两槽就绪包 / 作战台 / 晚上证据包照读全量。
- 卡面只收**盘子**(持仓 ∪ 未终结的卖出预案 · W5j 起买入预案与梯队摘掉)与**研究面**(方向图研究面 key_stocks ∪ 链图 ∪ armed 买入观察腿 ——
  与同花顺「方向图 / 观察」两个机器板块同一口径)的新事件;全市场的那部分压成卡头一行盘面数
  (涨停 N · 炸板 M · 簇 top),市场级事件(涨停潮加速 / 政策加急 / 市场级快讯)照旧上卡并可单独触发出卡。
- 有任一条盘子 / 研究面 / 市场级新事件才出卡;没有就不出(事件驱动 · 不是按数量截断)。
- 异动只印新事件,不复读强 / 中档存量榜。
- 异动「新进强档」首见行:该票已在涨停池段报过封板(本轮或更早一轮 · `sealed_codes`)就不再印
  (DEC-283 第二档 G14 起晚封首板封板后才进读数桶 ⇒ 每天约多 15 行与「新首板」同一件事 · `dedupe_anomaly_vs_limit_pool`)。
- 范围读不出 ⇒ **全量照推**并在卡头写明(fail-open · 宁多推不静默)。
- 事件哨兵段:盘子 / 研究面 / 市场级事件 ⇒ 整卡 `urgent`(原 C 卡就是 urgent);被筛掉的事件不标 `card_sent`(如实 = 没上卡),
  全量仍在 `event_inbox`(两槽强制消化不受影响)。
- 段级失败隔离:一段抛异常只印「本段没跑成(异常名)· 不是「没有」」,失败计入 job 返回值。

## 时刻 / 去重键

每 5 分钟 **:02 档**(`minute="2-59/5"` · hour 9-14 · 交易日)—— 读数 job(`*/5`)先写本 tick 的读数。
`intraday_fact:<日>:<HHMM>` 一槽一键;异动段沿用 `anomaly_alert_key` 600s 指纹防抖。
"""

from __future__ import annotations

import re
import time as _time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, cast

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "intraday_fact_card"
ALERT_KEY_PREFIX = "intraday_fact"
#: 段的固定顺序与卡面名(四段)· 卡内同一节里按此序排
SEGMENTS: tuple[tuple[str, str], ...] = (
    ("event_sentinel", "事件哨兵"),
    ("limit_pool", "涨停池"),
    ("anomaly", "异动"),
    ("volume_surge", "放量"),
)
#: 盘子 / 研究面范围的进程内缓存秒数(5 分钟一卡 · 方向图日内几乎不变 · 预案 / 持仓变化 ≤ 一个 tick 可见)
SCOPE_TTL_SEC = 240
_CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")


# ── 范围:盘子 / 研究面 ─────────────────────────────────────────


@dataclass
class Scope:
    """code → 卡面标签 · `degraded=True` ⇒ 范围读不出,全部照推(fail-open)."""

    book: dict[str, str] = field(default_factory=dict)
    research: dict[str, str] = field(default_factory=dict)
    degraded: bool = False

    def bucket(self, code: Any) -> tuple[str, str] | None:
        c = str(code or "")[:6]
        if c in self.book:
            return "book", self.book[c]
        if c in self.research:
            return "research", self.research[c]
        if self.degraded and c:
            return "research", "未分类"
        return None


_SCOPE_CACHE: dict[str, Any] = {}


def load_scope(d: date) -> Scope:
    """持仓 ∪ 未终结的卖出预案 → 盘子;方向图研究面(key_stocks ∪ 链图)∪ armed 买入观察腿 → 研究面.

    🪦 W5j(2026-11-23 · 重大修复「夜里不再出买单」):盘子里的买入预案(`buy` / `add`)与线内梯队(`BENCH_CODES_SQL`)摘掉;
    研究票观察腿(买入方向 · 观察档)照旧进研究面。
    """
    hit = _SCOPE_CACHE.get("v")
    if hit and hit[0] == d and _time.monotonic() - hit[1] < SCOPE_TTL_SEC:
        return cast(Scope, hit[2])
    from psycopg.rows import dict_row

    from src.fetch.direction_ignition import load_direction_members

    sc = Scope()
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code FROM holdings WHERE closed_at IS NULL")
        for r in cur.fetchall():
            sc.book[str(r["code"])] = "持仓"
        cur.execute(
            "SELECT DISTINCT code FROM trade_plans "
            "WHERE status IN ('born', 'armed', 'triggered', 'partial') AND side IN ('sell', 'reduce')"
        )
        for r in cur.fetchall():
            sc.book.setdefault(str(r["code"]), "卖出预案")
        # 🪦 W5j:线内梯队(DEC-289 W17 · 预授权买入面)那一路删 —— 梯队不再是夜里的买单面
        for dm in load_direction_members(conn):
            for c, srcs in dm.members.items():
                if srcs & {"key_stocks", "chain"}:
                    sc.research.setdefault(str(c), f"方向·{dm.key}")
        cur.execute(
            "SELECT DISTINCT code FROM trigger_ledger WHERE status = 'armed' AND arm_side = 'buy'"
        )
        for r in cur.fetchall():
            sc.research.setdefault(str(r["code"]), "观察腿")
    _SCOPE_CACHE["v"] = (d, _time.monotonic(), sc)
    return sc


# ── 段 ─────────────────────────────────────────────────────


@dataclass
class Segment:
    """一段的收段结果 · `items` = (盘子|研究面, 标签, 正文) · `market` = 市场级新事件行(可单独触发出卡)."""

    key: str
    items: list[tuple[str, str, str]] = field(default_factory=list)
    market: list[str] = field(default_factory=list)
    summary: str = ""
    note: str = ""
    urgent: bool = False
    failed: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def n_new(self) -> int:
        return len(self.items) + len(self.market)

    @property
    def has_new(self) -> bool:
        return self.n_new > 0


def _cn(key: str) -> str:
    return dict(SEGMENTS).get(key, key)


def _failed(key: str, e: BaseException) -> Segment:
    logger.error(f"{TASK_ID} · {key} 段没跑成 · {type(e).__name__}: {e!s:.150}")
    return Segment(
        key,
        note=f"⚠️ {_cn(key)}段没跑成({type(e).__name__})· 不是「没有」· 看 job 日志",
        failed=True,
    )


#: 涨停池段里「这只票封板了」的三类事件(新首板 / 新二板 / 新高位板)· 异动段去重认它们
_BOARD_KINDS = frozenset({"first_board", "second_board", "high_board"})


def _seg_limit_pool(now: datetime, scope: Scope) -> Segment:
    from src.fetch.intraday_limit_watch import _KIND_CN, format_event_line, run_intraday_limit_watch

    try:
        r = run_intraday_limit_watch(now, push=False)
    except Exception as e:  # noqa: BLE001
        return _failed("limit_pool", e)
    if r.get("skipped"):
        return Segment("limit_pool")
    seg = cast(dict[str, Any], r.get("segment") or {})
    n_up, n_z = seg.get("n_up", r.get("n_up", 0)), seg.get("n_z", r.get("n_z", 0))
    top = list(seg.get("top") or [])
    out = Segment(
        "limit_pool", summary=f"涨停 {n_up} · 炸板 {n_z} · 簇 top:{' · '.join(top) or '—'}"
    )
    # 已报过涨停板事件的票(当前快照封住的 ∪ 本轮的板事件)· 异动段据它去重(`dedupe_anomaly_vs_limit_pool`)
    out.extra["sealed_codes"] = {str(c) for c in seg.get("sealed_codes") or []} | {
        str(ev.get("code"))
        for ev in seg.get("events") or []
        if ev.get("kind") in _BOARD_KINDS and ev.get("code")
    }
    for ev in seg.get("events") or []:
        b = scope.bucket(ev.get("code"))
        if b:
            out.items.append(
                (b[0], b[1], f"{_KIND_CN.get(ev['kind'], ev['kind'])} · {format_event_line(ev)}")
            )
    return out


def _seg_volume_surge(now: datetime, scope: Scope) -> Segment:
    from src.fetch.volume_surge_watch import format_hit_line, run_volume_surge_watch

    try:
        r = run_volume_surge_watch(now, push=False)
    except Exception as e:  # noqa: BLE001
        return _failed("volume_surge", e)
    out = Segment("volume_surge")
    for h in r.get("new_hits") or []:
        b = scope.bucket(h.get("code"))
        if b:
            out.items.append((b[0], b[1], f"放量 · {format_hit_line(h).lstrip('- ')}"))
    return out


#: 事件哨兵里不属于任何一只票、讲整个盘面的事件(可单独触发出卡)
_MARKET_EVENT = ("limit_wave", "policy_urgent")


def _seg_event_sentinel(now: datetime, scope: Scope) -> Segment:  # noqa: ARG001 · 签名对齐
    from src.fetch.event_sentinel import render_event_lines, run_event_sentinel

    try:
        r = run_event_sentinel(push=False)
    except Exception as e:  # noqa: BLE001
        return _failed("event_sentinel", e)
    out = Segment("event_sentinel")
    if r.get("status") == "skip":
        return out
    kept_ids: list[Any] = []
    for ev in r.get("events") or []:
        et = str(ev.get("event_type") or "")
        kind = str((ev.get("payload") or {}).get("kind") or "")
        line = render_event_lines([ev])[0]
        if et in ("position_move", "plan_move"):
            out.items.append(("book", "持仓" if et == "position_move" else "预案", line))
        elif kind in _MARKET_EVENT or et in _MARKET_EVENT or not ev.get("code"):
            out.market.append(line)
        else:
            b = scope.bucket(ev.get("code"))
            if not b:
                continue
            out.items.append((b[0], b[1], line))
        if ev.get("event_id") is not None:
            kept_ids.append(ev.get("event_id"))
    out.urgent = out.has_new
    # DEC-264 G3 · 只印的盘中公告(不进箱 · 不升 urgent)
    for ln in r.get("announcement_lines") or []:
        m = _CODE_RE.search(str(ln))
        b = scope.bucket(m.group(1)) if m else None
        if b:
            out.items.append((b[0], b[1], str(ln)))
    out.extra = {"event_ids": kept_ids}
    return out


def _seg_anomaly(now: datetime, scope: Scope) -> Segment:
    from src.feishu.alerts import _fmt_anomaly_line, _should_send_with_window, anomaly_alert_key
    from src.fetch.intel_jobs import run_fetch_anomaly_5min

    try:
        r = run_fetch_anomaly_5min(now, push=False)
    except Exception as e:  # noqa: BLE001
        return _failed("anomaly", e)
    out = Segment("anomaly")
    if r.get("skipped_reason"):
        return out
    seg = cast(dict[str, Any], r.get("segment") or {})
    new_events = list(seg.get("new_events") or [])
    if not new_events:
        return out
    # §2.C ③ 同批指纹 600s 防抖(与独立卡同一把尺 · 指纹按全量新事件算,不随卡面筛选变)
    key = anomaly_alert_key(new_events, now.strftime("%Y-%m-%d"))
    if not _should_send_with_window(key, window_sec=600):
        return out
    holding = set(seg.get("holding_codes") or set())
    meta: list[tuple[str, str]] = []  # 与 items 平行:(code, event)· 去重用
    for ev in new_events:
        b = scope.bucket(ev.get("code"))
        if b:
            kind = "方向翻转" if ev.get("event") == "flip" else "新进强档"
            text = _fmt_anomaly_line(ev, holding).lstrip("- ")
            out.items.append((b[0], b[1], f"异动 · {text} · {kind}"))
            meta.append((str(ev.get("code") or ""), str(ev.get("event") or "")))
    out.extra["item_meta"] = meta
    return out


def dedupe_anomaly_vs_limit_pool(segments: list[Segment]) -> list[str]:
    """异动段「新进强档」首见行 ⇒ 该票已在涨停池段报过封板(本轮或更早一轮)就不再印(纯函数 · 只改卡面).

    DEC-283 第二档 G14(2026-10-12)把晚封首板并进读数点火桶 ⇒ 每天约多 15 只票在封板后才进读数表,
    异动段对它们印一行「+10% · 新进强档」—— 与涨停池段那行「新首板」是同一件事(涨停即 ≥5%)。
    同一轮两行原由 `merge_same_code` 并成一行;跨轮(先报新首板、下一轮读数桶才收进来)并不了 ⇒ 这里按票去掉。
    - 只去 `new_strong`;`flip`(方向翻转 · 例:首板炸开跌回)是新信息,照印
    - 涨停池段没跑成 / 没给封板集 ⇒ 不去重(宁多印不静默)
    - 写方 `fetch_anomaly_5min` 的判据 / 当日已见集 / 落库一字不动;返回被去掉的票(进 job 返回值 · 如实可查)
    """
    lp = next((s for s in segments if s.key == "limit_pool"), None)
    an = next((s for s in segments if s.key == "anomaly"), None)
    sealed = set((lp.extra.get("sealed_codes") if lp else None) or set())
    if not sealed or an is None or not an.items:
        return []
    meta = list(an.extra.get("item_meta") or [])
    if len(meta) != len(an.items):  # 平行表对不上 ⇒ 不敢动(不冤枉)
        return []
    keep: list[tuple[str, str, str]] = []
    dropped: list[str] = []
    for item, (code, event) in zip(an.items, meta, strict=True):
        if event == "new_strong" and code in sealed:
            dropped.append(code)
            continue
        keep.append(item)
    an.items = keep
    an.extra["item_meta"] = [m for m in meta if not (m[1] == "new_strong" and m[0] in sealed)]
    an.extra["deduped_vs_limit_pool"] = dropped
    return dropped


# 🪦 入场带段(`_seg_entry_band` · `band_rows_to_lines` · `_band_is_fresh` · `_trigger_px` · `BAND_EVENT_MAX_AGE_MIN`)
#    随写方退场后恒空(夜里买入腿 DEC-338 起不武装 · 表 `entry_band_daily` 11-20 起零写)⇒ DEC-342 死件确认删(12-03 · 普查第 7 项)


_SEGMENT_FNS = {
    "event_sentinel": _seg_event_sentinel,
    "limit_pool": _seg_limit_pool,
    "anomaly": _seg_anomaly,
    "volume_surge": _seg_volume_surge,
}


# ── 拼卡(纯函数)─────────────────────────────────────────────


def alert_key_for(now: datetime) -> str:
    return f"{ALERT_KEY_PREFIX}:{now.date().isoformat()}:{now.strftime('%H%M')}"


#: 同一只票被几个信号源各报一行时,合并成一行用的连接符(只改卡面 · 各段写方 / 判据 / 结果账一字不动)
MERGE_SEP = " ＋ "


def merge_same_code(rows: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """同一节里同一只票的多行 → 一行(纯函数 · 只改渲染).

    2026-10-09 检查优化官 L4:09:47 卡 002565 印了两行 —— 事件哨兵「📈 预案票 002565 急动 +6.2%」与
    异动段「异动 · 📈 [候选] 002565 · +5.71% · 新进强档」是同一段拉升被两个信号源各报一次。
    合法做法:**首行保位置与标签**,后来的行去掉重复的代码后用「＋」接在首行后面 —— 每个信号源的读数
    一个字不丢(DEC-171 决议 12:卡片层可以摘要化,中间过程不许不可达),只是一只票只占一行。
    认不出代码的行(段失败说明等)原样保留、不参与合并。
    """
    merged: list[list[str]] = []
    pos: dict[str, int] = {}
    for tag, txt in rows:
        m = _CODE_RE.search(txt)
        code = m.group(1) if m else None
        if code is None or code not in pos:
            if code is not None:
                pos[code] = len(merged)
            merged.append([tag, txt])
            continue
        rest = re.sub(rf"(?<!\d){code}(?!\d)\s*", "", txt, count=1)
        rest = re.sub(r"\s{2,}", " ", rest).strip()
        merged[pos[code]][1] += MERGE_SEP + rest
    return [(t, x) for t, x in merged]


def compose_card(
    segments: list[Segment], now: datetime, *, scope_degraded: bool = False
) -> Any | None:
    """段 → 一张卡 · 有任一条盘子 / 研究面 / 市场级新事件才出卡 · 无则返 None."""
    from src.feishu.cards import CardPayload

    if not any(s.has_new for s in segments):
        return None
    order = {k: i for i, (k, _) in enumerate(SEGMENTS)}
    segs = sorted(segments, key=lambda s: order.get(s.key, 99))
    # 同一只票几个信号源各一行 ⇒ 合并成一行(检查优化官 L4 · 节内计数 = 票数)
    book = merge_same_code([(tag, txt) for s in segs for (b, tag, txt) in s.items if b == "book"])
    research = merge_same_code(
        [(tag, txt) for s in segs for (b, tag, txt) in s.items if b == "research"]
    )
    market = [ln for s in segs for ln in s.market]
    urgent = any(s.urgent and s.has_new for s in segs)
    summary = next((s.summary for s in segs if s.summary), "")
    hhmm = now.strftime("%H:%M")
    info: list[str] = []
    if scope_degraded:
        info.append("⚠️ 盘子 / 研究面范围本轮读不出 ⇒ 本卡全量照推(不是「都和你有关」)")
    info.append("盘面:" + " · ".join(x for x in (summary or "涨停池本轮未扫", *market) if x))
    if book:
        info.append(f"【持仓 · 预案 {len(book)}】")
        info.extend(f"[{tag}] {txt}" for tag, txt in book)
    if research:
        info.append(f"【方向研究面 {len(research)}】")
        info.extend(f"[{tag}] {txt}" for tag, txt in research)
    failed = [s.note for s in segs if s.failed]
    info.extend(failed)
    parts = [
        f"盘子 {len(book)}" if book else "",
        f"研究面 {len(research)}" if research else "",
        "市场" if market else "",
    ]
    title = f"{'‼️ ' if urgent else ''}🧭 盘中 · {hhmm} · {' · '.join(p for p in parts if p)}"
    return CardPayload(
        template="A",
        urgency="urgent" if urgent else "normal",
        title=title[:200],
        info_lines=info,
        guidance=[
            "1. **这是事实不是指令**(红线 8 · 哲学 1 / 3):0-LLM 机械读数;买不买、卖不卖由盘中执行官当场判 —— 执行官的指令过快核后,行情可成交即由机器记成交(同一账本 · DEC-332)· 现在是记账期(真实下单在用户);本卡不武装腿不下单不改触发价",
            "2. 只印和你的盘子(持仓 ∪ 未终结的卖出预案)与研究面(方向图研究面 ∪ armed 观察腿)相关的新事件(DEC-275 ·用户2026-10-08 拍板);"
            "全市场涨停 / 炸板 / 异动榜压成卡头「盘面」一行,全量照常落库 —— 同花顺涨停池 / 连板天梯直接看,系统侧作战台就绪包 / 晚上证据包照读全量;"
            "同一只票几个信号源各报的读数合并成一行(「＋」连接 · 读数一个不丢);"
            "已在涨停池段报过新首板 / 新二板 / 新高位板的票,异动段的「新进强档」首见行不再重印(涨停即 ≥5% · 同一件事 · 方向翻转照印)",
            "3. 没有相关新事件就不出卡(事件驱动 · 不是按数量截断 · DEC-245 D8.1 / DEC-275)",
        ],
        project_action_block=(
            "🧭 **盘中事实卡**(DEC-245 D8.1 合一 · DEC-275 只印盘子 + 研究面 · 每 5 分钟 :02 档 · 0-LLM)\n\n"
            "全量与快照:`query_intraday(task_id='intraday_limit_watch')` / `query_intraday(task_id='volume_surge_watch')` / "
            "`query_intraday(task_id='fetch_anomaly_5min')` / `query_event_inbox`;"
            "需要即时深研进 Claude Code「盘中作战台」(Code 标签页新会话说「开作战台」) 输入「异动归因:<代码/事件>」(不产新裁决 · 升级权在人)"
        ),
        priority="high" if urgent else "normal",
        freshness_grade="realtime",
    )


# ── 一轮 ─────────────────────────────────────────────────────


def run_intraday_fact_card(now: datetime | None = None, *, push: bool = True) -> dict[str, Any]:
    """一轮:读范围 → 四段各跑各的 → 拼卡 → 推一次 · 返如实计数(段级失败不阻断其余段)."""
    n = now or now_cn()
    try:
        scope = load_scope(n.date())
    except Exception as e:  # noqa: BLE001 · 范围读不出 ⇒ 全量照推(宁多推不静默)
        logger.error(
            f"{TASK_ID} · 盘子 / 研究面范围读取失败 ⇒ 全量照推 · {type(e).__name__}: {e!s:.150}"
        )
        scope = Scope(degraded=True)
    segments: list[Segment] = []
    for key, _ in SEGMENTS:
        try:
            segments.append(_SEGMENT_FNS[key](n, scope))
        except Exception as e:  # noqa: BLE001 · 段函数自己已隔离,这里是最后一道网
            segments.append(_failed(key, e))
    # 已在涨停池段报过封板的票,异动段不再印「新进强档」首见行(G14 晚封首板进读数桶后的跨轮重复)
    deduped = dedupe_anomaly_vs_limit_pool(segments)
    payload = compose_card(segments, n, scope_degraded=scope.degraded)
    out: dict[str, Any] = {
        "at": n.isoformat(timespec="minutes"),
        "segments": {s.key: {"new": s.n_new, "failed": s.failed} for s in segments},
        "n_new": sum(s.n_new for s in segments),
        "failed_segments": [s.key for s in segments if s.failed],
        "scope_degraded": scope.degraded,
        "anomaly_deduped_vs_limit_pool": deduped,
        "pushed": None,
    }
    if payload is None:
        logger.info(f"{TASK_ID} · {n:%H:%M} 无盘子 / 研究面 / 市场级新事件 · 不出卡")
        return out
    if not push:
        out["pushed"] = "dry_run"
        out["title"] = payload.title
        out["info_lines"] = list(payload.info_lines)
        return out
    from src.feishu.alerts import _safe_send

    try:
        status = _safe_send(payload, alert_key_for(n))
    except Exception as e:  # noqa: BLE001 · 推卡失败要留痕
        logger.error(f"{TASK_ID} · 推卡失败 · {type(e).__name__}: {e!s:.150}")
        status = "failed"
    out["pushed"] = status
    # 事件哨兵段:卡真出去了(sent / queued_*)才标 card_sent · 只标上了卡的那几条(被筛掉的如实 = 没上卡)
    ev_ids = next((s.extra.get("event_ids") for s in segments if s.key == "event_sentinel"), None)
    if ev_ids and str(status).startswith(
        ("sent", "queued", "routed")
    ):  # DEC-287 G-1 面板档也算上了卡
        try:
            from src.fetch.event_sentinel import mark_events_card_sent

            mark_events_card_sent(list(ev_ids))
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"{TASK_ID} · event_inbox card_sent 回写失败 · {type(e).__name__}: {e!s:.100}"
            )
    logger.info(
        f"{TASK_ID} · {n:%H:%M} 新事件 {out['n_new']} · 推卡 {status} · 失败段 {out['failed_segments'] or '无'}"
    )
    return out


@scheduled_job(
    trigger="cron",
    operation="intraday_fact_card",
    trading_day_only=True,
    hour="9-14",
    minute="2-59/5",  # :02 档 · 读数 job(*/5)先写本 tick 的读数与入场带,本卡随后收段
    day_of_week="mon-fri",
)
def job_intraday_fact_card() -> dict[str, Any]:
    """每 5 分钟 :02 档(09:02 ~ 14:57 · 各段自带窗口)· 盘中事实卡宿主(DEC-245 D8.1 · DEC-275 · 0-LLM · 只印不武装)."""
    return run_intraday_fact_card()


__all__ = [
    "ALERT_KEY_PREFIX",
    "MERGE_SEP",
    "SEGMENTS",
    "TASK_ID",
    "Scope",
    "Segment",
    "alert_key_for",
    "compose_card",
    "dedupe_anomaly_vs_limit_pool",
    "job_intraday_fact_card",
    "load_scope",
    "merge_same_code",
    "run_intraday_fact_card",
]
