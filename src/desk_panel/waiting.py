"""作战台面板与作战台终稿网页**共用的词表与清洗**(本地面板进程不许 import 飞书栈 ⇒ 放在这里,两边都从这里 import).

| 名字 | 是什么 | 谁在用 |
|---|---|---|
| `STATUS_ZH` | 预案状态 → 中文(`src/feishu/dash_kit.STATUS_ZH` 同表 · 单测钉住一致)| 面板 · 收盘一页(`plan_status_text`)|
| `DESK_ACTION_ZH` · `DESK_BUY_ACTIONS` · `BASIS_KIND_ZH` · `FILL_ZH` · `LEG_KIND_ZH` · `UNRULED_SELL_TASK` | 指令账 / 到价账的中文 | 面板 · 作战台网页 · `lines.py` |
| `parse_ts` · `when` | 时间戳 → 北京时刻 / `HH:MM` | 同上 |
| `scrub_text(s, limit)` · `texts` | LLM 写进 PG 的一句话印上卡面 / 面板前删掉 confidence 子句(v7.1 第 4 条 · 卡面禁显)| 全部文本格(规则登记的执行点是 `src/feishu/dash_endgame_data.py::scrub_text` · 它调这里)|

🔴 DEC-338(重大修复 W7a · 2026-11-23):原来这里还住着「授权线 → 清单 / 梯队 / 冒头票此刻在等什么」那一套状态机
(分组骨架 · 本线确认门 · 只放弃今天 · 到价放弃 · 否决未放行 · 转正 · 冒头确认)—— 夜里不再出买单,那几样对象都没了,
整套删掉;两屏现在画的是「当下最强的线 → 线内成员表」,推导在 `src/desk_panel/lines.py`(唯一一处)。

纯函数 · 不连库 · 不写库 · 不判断 · 读不到写「—」不猜 · 不读也不印任何 confidence。
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from src.core.time_utils import _CN_TZ

# ════════════════════════════════════ 两边共用的词表 ════════════════════════════════════

#: 预案状态 → 中文(`src/feishu/dash_kit.STATUS_ZH` 同表 · 不 import 它:那会把飞书推送栈整包拉进只读面板 ·
#: 两处一致由 `tests/unit/test_desk_panel.py::test_status_labels_match_dash_kit` 钉住)
STATUS_ZH: dict[str, str] = {
    "armed": "已武装",
    "pending_arm": "待武装",
    "born": "待放行",
    "fired": "已触发",
    "executed": "已成交",
    "expired": "已过期",
    "vetoed": "已否决",
    "disarmed": "已撤防",
    "cancelled": "已撤销",
    "draft": "草案",
    "superseded": "已被取代",
    "replaced": "已被替换",
    "provisional": "轻档案待核",
    "triggered": "已响待成交",
    "partial": "部分成交",
    "unchecked": "扳机未核",
    "expired_recourt_pending": "到期待裁",
}
#: 卖出腿到价执行官没裁 ⇒ 机器照腿代卖的指令行 task_id(2026-11-12 用户拍板 · `desk_fill.UNRULED_SELL_TASK_ID` 同值)
UNRULED_SELL_TASK = "desk_unruled_auto_sell"
#: 买入侧动作(指令账 `action`)· 其余按卖出侧
DESK_BUY_ACTIONS = frozenset(
    {"buy", "add", "add_50", "add_100", "conditional_buy", "strong_buy", "add_position"}
)
#: 指令动作 → 中文(查不到原样印)
DESK_ACTION_ZH: dict[str, str] = {
    "buy": "买入",
    "add": "加仓",
    "add_50": "加仓",
    "add_100": "加仓",
    "conditional_buy": "条件买入",
    "sell": "卖出",
    "trim": "减仓",
    "reduce": "减仓",
    "reduce_50": "减半",
    "reduce_30": "减三成",
    "clear": "清仓",
    "sell_all": "清仓",
}
#: 指令依据类(`desk_act.BASIS_KINDS` · DEC-287 D-1 / DEC-332 §5.4)→ 中文
BASIS_KIND_ZH: dict[str, str] = {
    "hard_clause": "硬条款",
    "discretion": "裁量",
    "reading_shift": "读数变化",
    "user_insist": "用户坚持",
}
#: 成交状态(`desk_directives.fill_status` · DEC-332 §5.1)→ 中文
FILL_ZH: dict[str, str] = {
    "filled": "已成交",
    "resting": "挂单中",
    "expired_unfilled": "当日未成交",
    "withdrawn": "撤回",
    "voided": "成交已冲正",
}
LEG_KIND_ZH: dict[str, str] = {"entry": "买入腿", "realize": "兑现腿", "protect": "保护腿"}
# ════════════════════════════════════ 小工具 ════════════════════════════════════


def _js(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _dict(v: Any) -> dict[str, Any]:
    v = _js(v)
    return dict(v) if isinstance(v, Mapping) else {}


def _list(v: Any) -> list[Any]:
    v = _js(v)
    return list(v) if isinstance(v, list) else []


def _int(v: Any) -> int | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _cn(v: datetime) -> datetime:
    return v.astimezone(_CN_TZ) if v.tzinfo else v.replace(tzinfo=_CN_TZ)


def parse_ts(v: Any) -> datetime | None:
    """时间戳 / JSONB 里的时间文本(`now()::text` · isoformat)→ 北京 aware datetime · 解析不了 ⇒ None."""
    if isinstance(v, datetime):
        return _cn(v)
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return _cn(datetime.fromisoformat(s))
    except ValueError:
        return None


def when(v: Any, day: date) -> str | None:
    """同一交易日印 `HH:MM`,别的日子印 `MM-DD HH:MM`(回看时把截点后的事写清是哪天)."""
    ts = parse_ts(v)
    if ts is None:
        return None
    return ts.strftime("%H:%M") if ts.date() == day else ts.strftime("%m-%d %H:%M")


# 🔴 卡面禁显 confidence(CLAUDE.md v7.1 第 4 条):LLM 写进 PG 的依据 / 裁定文本常带「置信 6→5」「(置信 5)」——
#    印上卡面之前删掉那一个子句(从关键词删到下一个分隔符)。「信心」只在紧跟数字时才算(「市场信心修复」是行情描述)。
_CONF_RE = re.compile(
    r"(?:置信度?|信心(?:度|值|分)?(?=\s*[:：=]?\s*[0-9])|confidence)[^,，;；。)）\]】·\n]*",
    re.IGNORECASE,
)
_EMPTY_PAREN_RE = re.compile(r"[(（]\s*[)）]")
_PAREN_LEAD_SEP_RE = re.compile(r"([(（])\s*[·,，;；]\s*")
_SPACE_BEFORE_SEP_RE = re.compile(r"[\s·]+([,，;；])")  # 删掉子句后留下的「 · ,」
_DOUBLE_SEP_RE = re.compile(r"([,，;；])\s*[,，;；]")


def scrub_text(s: Any, limit: int | None = None) -> str | None:
    """LLM 写进 PG 的一句话 → 卡面可印形态:删掉 confidence 子句 · 折叠空白 · 超长截断加「…」· 空 ⇒ None.

    规则登记的执行点是 `src/feishu/dash_endgame_data.py::scrub_text`(它调这里 · 判法只此一处)。"""
    if s is None:
        return None
    t = _CONF_RE.sub("", str(s))
    t = _EMPTY_PAREN_RE.sub("", t)
    t = _PAREN_LEAD_SEP_RE.sub(r"\1", t)
    t = re.sub(r"\s+", " ", t)
    t = _SPACE_BEFORE_SEP_RE.sub(r"\1", t)
    t = _DOUBLE_SEP_RE.sub(r"\1", t).strip(" ,，;；·")
    if limit is not None and len(t) > limit:
        t = t[: max(limit - 1, 1)].rstrip(" ,，;；·") + "…"
    return t or None


def texts(v: Any, limit: int = 200) -> list[str]:
    """字符串数组 → 过 `scrub_text` 的非空句子列表(非数组 ⇒ [])."""
    return [t for x in _list(v) if (t := scrub_text(x, limit)) is not None]


__all__ = [
    "BASIS_KIND_ZH",
    "DESK_ACTION_ZH",
    "DESK_BUY_ACTIONS",
    "FILL_ZH",
    "LEG_KIND_ZH",
    "STATUS_ZH",
    "UNRULED_SELL_TASK",
    "parse_ts",
    "scrub_text",
    "texts",
    "when",
]
