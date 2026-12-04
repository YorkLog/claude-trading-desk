"""回放构建函数登记表(重大修复 W9 · DEC-338 · W0-SPEC §0 第 2 条 · §8.6 · 主会话 2026-11-23 订正 ⑤).

🔑 **签名固定**:`build(conn, trade_date: date, as_of: datetime) -> dict`
  - `conn` 是回放库或生产库的连接(函数自己不关心是哪个 · 照它在生产里的写法读写自己的表);
  - 只读时间戳 ≤ `as_of` 的行(`as_of` 带北京时区);
  - 函数体内**不调实时行情口、不读墙钟**(取实时数据只发生在作业层:把这一拍的数据落库;构建层只读库)。
  - 返回 dict;想进每拍摘要的读数放进这几个键(`SUMMARY_KEYS`):`lines`(此刻各线一行)· `members_front`(成员表前排)·
    `wake_events`(叫醒事件)· `sample_buy_floor`(这张样例买单底线拦不拦)。

登记:W2 · W3 · W4 各自在下面 `BUILDERS` 里加一行(名字 → 可调用对象 · 名字 `<包>.<读数>`),或在自己的模块里
`from scripts.replay.builders import register` 后 `@register("w2.lines")`(那个模块要被 `builders.py` 末尾 import 到才生效)。
`run_replay.py` 调每个构建函数之前先过 `purity_problems`(源码里直接写了读墙钟 / 实时行情口 ⇒ 不调、记一条错)。
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

Builder = Callable[[Any, date, datetime], dict[str, Any]]

#: 名字 → 构建函数(登记顺序 = 每拍调用顺序)
BUILDERS: dict[str, Builder] = {}

#: 每拍摘要收的键 → 人话(构建函数返回里有哪个键就收哪个;没人供 ⇒ 摘要里写「没有构建函数供这一项」,不写成空列表)
SUMMARY_KEYS: dict[str, str] = {
    "lines": "此刻各线一行",
    "members_front": "成员表前排",
    "wake_events": "叫醒事件",
    "sample_buy_floor": "这张样例买单底线拦不拦",
}

#: 构建函数源码里不许直接出现的东西(墙钟 · 实时行情口)—— 静态核,间接调用核不到(见 run_replay 头注)
_IMPURE_RE = re.compile(
    r"\b(?:datetime\.now|datetime\.today|datetime\.utcnow|date\.today|time\.time|time\.localtime|"
    r"get_realtime\w*|ifind_http|realtime_quote\w*|akshare|tushare)\b"
)


def register(name: str) -> Callable[[Builder], Builder]:
    """`@register("<包>.<读数>")` 把函数登进 `BUILDERS`(重名 ⇒ ValueError · 不许静默覆盖)."""

    def deco(fn: Builder) -> Builder:
        if name in BUILDERS:
            raise ValueError(f"回放构建函数重名:{name}")
        BUILDERS[name] = fn
        return fn

    return deco


def purity_problems(fn: Builder) -> list[str]:
    """构建函数源码里直接写了读墙钟 / 实时行情口的地方(纯函数 · 取不到源码 ⇒ 一条问题 · 读不到按红算)."""
    try:
        src = inspect.getsource(fn)
    except (OSError, TypeError):
        return [f"{getattr(fn, '__name__', fn)!r} 取不到源码,核不了是不是纯函数"]
    return sorted({m.group(0) for m in _IMPURE_RE.finditer(src)})


@register("example.wake_events")
def wake_events_as_of(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """示例构建函数:截至 `as_of` 这一刻,`event_inbox` 里这一天已经到达的叫醒事件(只读 · 时间戳 ≤ as_of)."""
    rows = conn.execute(
        "SELECT event_id, detected_at, event_type, code, sector, direction FROM event_inbox "
        "WHERE trade_date = %s AND detected_at <= %s ORDER BY detected_at, event_id",
        (trade_date, as_of),
    ).fetchall()
    keys = ("event_id", "detected_at", "event_type", "code", "sector", "direction")
    events = []
    for r in rows:
        d = dict(r) if isinstance(r, dict) else dict(zip(keys, r, strict=True))
        d["detected_at"] = d["detected_at"].isoformat()
        events.append(d)
    return {"wake_events": events, "n": len(events)}


# ── W2a · 盘中事实层(登记顺序 = 每拍调用顺序:先线表、后成员表 —— 成员表按这一拍的线表排最强线)─────────────
# 构建函数本体 `src.fetch.line_facts.build_line_ticks` · `src.fetch.member_facts.build_member_ticks`(截至某一刻的纯函数 ·
# 写自己的表);这里登的是只回摘要键的薄包装(`replay_build`)。逐票快照的历史行由 `synth_snapshot_from_1min.py` 先合成。
from src.fetch import line_facts as _w2a_line_facts  # noqa: E402
from src.fetch import member_facts as _w2a_member_facts  # noqa: E402

register("w2a.lines")(_w2a_line_facts.replay_build)
register("w2a.members")(_w2a_member_facts.replay_build)
# 🔴 12-03 B-2:成员表这一拍写完补两列(`sealed_recent` · `entry_fit` · 读数作业里同一个函数紧跟成员表)⇒ 回放的 ② 买点范围与生产同口径
from src.fetch import member_entry_fit as _b2_member_entry_fit  # noqa: E402

register("w2a.member_entry_fit")(_b2_member_entry_fit.replay_build)


# ── 重大修复 W3(2026-11-23)· 夜里机器底图 · 机会账 · 夜里结算(签名同上 · trade_date = 服务日 / 交易日)──
def _register_w3() -> None:
    from src.fetch import night_settlement as _ns
    from src.fetch import object_cards as _oc
    from src.fetch import opportunity_ledger as _ol

    # trade_date = 这批卡服务的交易日 · 写 object_card_night
    register("w3.night_cards")(_oc.build_night_cards)
    # 写机会账与四条基线 · 返回里带 lines(当天最强的线)
    register("w3.opportunity_ledger")(_ol.build)
    # 回写 card_judgement.settlement
    register("w3.night_settlement")(_ns.settle)


_register_w3()
