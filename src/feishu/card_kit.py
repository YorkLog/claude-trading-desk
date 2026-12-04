"""飞书卡片 JSON 2.0 共用零件(全盘复盘 12-03 · 路 D · 行为表 D-1 · 设计稿第 7 部分 4 / 4.1).

## 它是什么

一套零件,把每张卡拼成同一种样子:**标题条 → 第一屏(一行结论 · 数字格)→ 表格 / 小图 → 折叠面板 → 「看全文」「看看板」按钮 → 页脚**。
`cards.render_card_content` 只走这里出卡(卡片 JSON 2.0 · `schema: "2.0"`);卡片 1.0(一个彩色标题 + 一整块文字)已整体退场。

- 主卡(晨间底图 · 指令卡 · 研判场线卡首屏 · 庭结论 · 收盘一页 · 周会摘要 · 终稿摘要)由各自的读法拼一个 **view**(结构化的字典:
  数字格 · 表格 · 折叠 · 链接)挂在 `CardPayload.view` 上,渲染时由 `build_view_card` 出卡;
- 其余卡(运维告警 · 盘中事实 · 到价 · 代卖 · 挂单成交 · 亏钱闸 · 改档 …)走 `build_generic_card`:一行结论 + 状态标签 · 前几行在第一屏 ·
  其余行与指引、处置在折叠里(信息 + 指引 + 处置 三层照旧 · 一字不删)。

## 纪律(每条都有落点)

- **标题颜色按卡的类别固定**(`category_of` · 卡键族 → 类别 → 颜色 · 同一类卡永远同一个颜色):晨间底图与首屏 = 蓝 · 收盘一页与周会 = 靛 ·
  指令与成交 = 买红 / 卖绿(A 股色义)· 到价 / 代卖 / 风险 = 橙 · 止损执行与 P0 = 深红 · 运维 = 灰 · 盘中事实 = 青。
- **颜色永远配正负号或文字**:数字一律经 `signed_md`(红 = 带「+」与 ▲ · 绿 = 带「−」与 ▼);`check_color_sign` 是用例与渲染末端的守卫。
- **不印置信度**(`carrier.card_no_confidence`):`CardPayload.confidence_score` 不进卡面(本模块不读它)。
- **不截断、不静默**:超 30 KB 先把折叠里的明细换成「已移到全文」一行(`fit_card`)· 不拆成几张零碎卡;还超才报错(调用方原契约)。
- **没数印「—」不补 0**(`num_text`)。
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

#: 单卡上限(飞书 JSON 2.0 · 30 KB · 与 `cards.CARD_CONTENT_MAX_BYTES` 同一个数)
CARD_MAX_BYTES = 30 * 1024
#: 一行数字格最多几格(手机竖屏 · 设计稿 4.1)
KPI_PER_ROW = 3
#: 表格最多几列(设计稿 4.1)
TABLE_MAX_COLS = 5
#: 表格第一屏最多几行 · 多出的进折叠(设计稿 4.1「超过 8 行的放进折叠面板」)
TABLE_FIRST_ROWS = 8
#: 标题条右侧状态标签最多几个
TAGS_MAX = 2
#: 通用卡第一屏放几行(其余进折叠「明细」)
GENERIC_FIRST_LINES = 6
#: 事件卡族(挂单成交 · 代卖 · 到价执行 · 亏钱闸锁 / 放 · 改档 …):第一屏 = 一行结论(标题)+ 状态标签 + 头一行事实,
#: 其余整段进折叠「触发它的读数」(行为表 D-2 表第 3 行)
EVENT_FAMILIES: tuple[str, ...] = (
    "desk_resting_fill",
    "desk_unruled_sell",
    "trigger_exec",
    "desk_gear",
    "loss_gate_lock",
    "loss_gate_release",
    "desk_verdict",
    "trigger_card2",
    "trigger_card3",
    "trigger_advisory_sell",
    "auto_sell_withdrew",
)

# ════════════════════════════════════════ 类别与颜色 ════════════════════════════════════════

#: 类别 → 飞书 header.template 颜色(设计稿 4.1 · 同一类卡永远同一个颜色)
CATEGORY_COLOR: dict[str, str] = {
    "morning": "blue",  # 晨间底图 · 研判场线卡首屏 · 庭结论(首屏类)
    "review": "indigo",  # 收盘一页 · 周会 · 周锚轻会
    "buy": "red",  # 指令与成交 · 买(A 股色义)
    "sell": "green",  # 指令与成交 · 卖
    "risk": "orange",  # 到价 · 代卖 · 亏钱闸 · 改档 · 风险
    "stop": "carmine",  # 止损执行 · P0
    "ops": "grey",  # 运维
    "fact": "turquoise",  # 盘中事实 / 研究锚位(面板档)
    "info": "wathet",  # 其余信息卡
}
CATEGORY_ZH: dict[str, str] = {
    "morning": "首屏",
    "review": "复盘",
    "buy": "指令 · 买",
    "sell": "指令 · 卖",
    "risk": "风险",
    "stop": "止损 / P0",
    "ops": "运维",
    "fact": "盘中事实",
    "info": "信息",
}

#: 卡键族(`tiers.TIER_RULES` 的前缀 + 运维卡族)→ 类别 · 🔴 用例逐个核:`tiers.TIER_RULES` 的每个前缀都在这里(不落兜底)
FAMILY_CATEGORY: tuple[tuple[str, str], ...] = (
    # 指令与成交(买卖由标题 / 动作判 · 这里先记「trade」)
    ("desk_directive_t", "trade"),
    ("desk_directive", "trade"),
    ("desk_resting_fill", "trade"),
    # 到价 · 代卖 · 亏钱闸 · 改档 · 执行卡
    ("desk_gear", "risk"),
    ("loss_gate_lock", "risk"),
    ("loss_gate_release", "risk"),
    ("trigger_exec", "stop"),
    ("desk_unruled_sell", "risk"),
    ("desk_unfilled_summary", "risk"),
    ("trigger_card2", "risk"),
    ("trigger_card3", "risk"),
    ("trigger_advisory_sell", "risk"),
    ("desk_arrival", "risk"),
    ("desk_verdict", "trade"),
    ("auto_sell_withdrew", "risk"),
    ("holder_transfer", "risk"),
    # 首屏类
    ("battle_face", "morning"),
    ("mainline_headline", "morning"),
    ("council_headline", "morning"),
    # 复盘类
    ("close_page", "review"),
    ("weekly_summary", "review"),
    # 盘中事实(面板档)
    ("intraday_fact", "fact"),
    ("limit_watch", "fact"),
    ("volume_surge", "fact"),
    ("anomaly_intraday", "fact"),
    ("board_refresh", "fact"),
    ("trigger_advisory", "fact"),
    ("shadow_t", "fact"),
    ("tactic_event", "fact"),
    # 文件档 · 运维
    ("ops_digest", "ops"),
    ("skills_transcript_audit", "ops"),
    ("opportunity_audit", "review"),
    ("night_chain_status", "ops"),
    ("ipo_calendar", "info"),
    ("cowork_final", "morning"),
    ("drive_upload", "ops"),
)

#: 卡片模板字母 → 类别(键没登记时的兜底 · `cards._TEMPLATE_TO_LABEL` 同一套字母)
TEMPLATE_CATEGORY: dict[str, str] = {
    "A": "fact",
    "B": "info",
    "C": "morning",
    "D": "ops",
    "E": "review",
    "F": "risk",
    "G": "info",
    "H": "risk",
}

#: 终稿摘要卡按任务定类别(推送器按 task_id 传 · 同一类终稿同一个颜色)
TASK_CATEGORY: dict[str, str] = {
    "mainline_review": "morning",
    "daily_council": "morning",
    "overnight_sentinel": "morning",
    "endgame_plan": "review",
    "weekly_review": "review",
    "industry_chain_research": "review",
    "system_maintenance": "ops",
}


def _family_category(card_key: str | None) -> str | None:
    k = str(card_key or "")
    best: tuple[int, str] | None = None
    for prefix, cat in FAMILY_CATEGORY:
        if k.startswith(prefix) and (best is None or len(prefix) > best[0]):
            best = (len(prefix), cat)
    return best[1] if best else None


def trade_side_of(title: str | None, lines: Iterable[str] = ()) -> str | None:
    """指令 / 成交卡的买卖方向(标题优先)· 判不了 ⇒ None(不猜)."""
    t = str(title or "")
    for probe in (t, *[str(x) for x in lines][:3]):
        b = any(w in probe for w in ("买入", "执行官:买", " 买 ", "已成交 买", "· 买"))
        s = any(
            w in probe
            for w in ("卖出", "执行官:卖", " 卖 ", "已成交 卖", "· 卖", "代卖", "清仓", "减仓")
        )
        if b and not s:
            return "buy"
        if s and not b:
            return "sell"
    return None


def category_of(
    card_key: str | None,
    *,
    template: str | None = None,
    title: str | None = None,
    lines: Iterable[str] = (),
    explicit: str | None = None,
) -> str:
    """卡 → 类别(显式 > 卡键族 > 模板字母 > info)· 指令 / 成交族按买卖分红绿,判不了方向按风险橙(不猜买卖)."""
    cat = (
        explicit or _family_category(card_key) or TEMPLATE_CATEGORY.get(str(template or ""), "info")
    )
    if cat == "trade":
        side = trade_side_of(title, lines)
        return {"buy": "buy", "sell": "sell"}.get(side or "", "risk")
    return cat if cat in CATEGORY_COLOR else "info"


# ════════════════════════════════════════ 状态标签 ════════════════════════════════════════

#: 状态标签词表 → 标签颜色(与作战台指令账 / 线卡同一口径 · 行为表 D-1)
STATUS_TAG_COLOR: dict[str, str] = {
    "已成交": "red",  # 卖出的「已成交」由调用方按方向改绿(`status_tag`)
    "挂单中": "yellow",
    "当日未成交": "neutral",
    "已撤回": "neutral",
    "成交已冲正": "neutral",
    "正常": "blue",
    "待分流": "orange",
    "派发确认": "carmine",
    "再吸筹": "turquoise",
    "有宽主线": "violet",
    "有线不持续": "indigo",
    "无主线": "neutral",
    "主线度读数": "neutral",
    "今天装不下": "orange",
    "不合格": "carmine",
    "紧急": "carmine",
    "样张": "purple",
    "机械版": "neutral",
}

#: 指令卡标题前缀(`desk_fill.fill_title_prefix` 写的那几种)→ 状态词
#: 撤回后指令卡标题前缀(`card_update.title_prefix_for` 写这个 · 这里认这个 · 一个常量两处用 · 评审 12-04 M-2)
WITHDRAWN_TITLE = "↩ 已撤回"
_TITLE_STATUS: tuple[tuple[str, str], ...] = (
    (WITHDRAWN_TITLE, "已撤回"),
    ("✅ 已成交", "已成交"),
    ("⏳ 挂单中", "挂单中"),
    ("⌛ 当日未成交", "当日未成交"),
    ("⊘ 成交已冲正", "成交已冲正"),
    ("↩ 撤回", "已撤回"),
    ("↩️ 撤回", "已撤回"),
)
#: 线状态机器键 → 状态词(`line_state` 四态 · 与面板同一口径)
LINE_STATE_ZH: dict[str, str] = {
    "normal": "正常",
    "pending_split": "待分流",
    "pending_divergence": "待分流",
    "diverging": "待分流",
    "distribution": "派发确认",
    "distribute": "派发确认",
    "distribution_confirmed": "派发确认",
    "reaccumulation": "再吸筹",
    "re_accumulate": "再吸筹",
    "reaccumulate": "再吸筹",
}
#: 主线度三档 → 状态词(主线度只作读数 · 标签写档名 · 不当开关)
MAINLINE_TIER_ZH: dict[str, str] = {
    "wide": "有宽主线",
    "rotating": "有线不持续",
    "none": "无主线",
    "unknown": "主线度读数",
}


def status_of_title(title: str | None) -> str | None:
    t = str(title or "").lstrip()
    for prefix, st in _TITLE_STATUS:
        if t.startswith(prefix):
            return st
    return None


def status_tag(word: str, *, side: str | None = None) -> dict[str, Any]:
    """状态词 → 标题条标签(卖出的「已成交」绿 · A 股色义)."""
    color = STATUS_TAG_COLOR.get(word, "neutral")
    if word == "已成交" and side == "sell":
        color = "green"
    return {"tag": "text_tag", "text": {"tag": "plain_text", "content": word}, "color": color}


# ════════════════════════════════════════ 数字 ════════════════════════════════════════

_DASH = "—"


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def num_text(v: Any, nd: int = 2, *, unit: str = "") -> str:
    """数字 → 文本(统一小数位 · 没数印「—」不补 0)."""
    x = _f(v)
    if x is None:
        return _DASH
    return f"{x:,.{nd}f}{unit}"


def signed_text(v: Any, nd: int = 2, *, unit: str = "%") -> str:
    """带正负号与箭头的涨跌文本(不带颜色)· 0 无箭头 · 没数「—」."""
    x = _f(v)
    if x is None:
        return _DASH
    if x > 0:
        return f"+{x:,.{nd}f}{unit} ▲"
    if x < 0:
        return f"−{abs(x):,.{nd}f}{unit} ▼"
    return f"{0:.{nd}f}{unit}"


def signed_md(v: Any, nd: int = 2, *, unit: str = "%", bold: bool = False) -> str:
    """带颜色的涨跌(A 股色义:涨红跌绿)· 颜色永远配正负号与箭头(`check_color_sign` 钉)."""
    x = _f(v)
    txt = signed_text(v, nd, unit=unit)
    if x is None or x == 0:
        return f"**{txt}**" if bold else txt
    color = "red" if x > 0 else "green"
    inner = f"<font color='{color}'>{txt}</font>"
    return f"**{inner}**" if bold else inner


def side_md(side: str | None, text: str | None = None) -> str:
    """买 / 卖字样(买红卖绿 · 颜色配文字)."""
    if side == "buy":
        return f"<font color='red'>{text or '买'}</font>"
    if side == "sell":
        return f"<font color='green'>{text or '卖'}</font>"
    return text or _DASH


_FONT_RE = re.compile(r"<font color='(red|green)'>(.*?)</font>", re.DOTALL)


def check_color_sign(card: Mapping[str, Any]) -> list[str]:
    """红 / 绿字必带正负号、箭头或文字(纯数字不算)· 返回违规片段(空 = 合规)."""
    s = json.dumps(card, ensure_ascii=False)
    bad: list[str] = []
    for color, inner in _FONT_RE.findall(s.replace('\\"', '"')):
        txt = re.sub(r"<[^>]+>", "", inner).strip()
        has_sign = any(ch in txt for ch in "+−-▲▼")
        has_word = bool(re.search(r"[A-Za-z一-鿿]", txt))
        if not (has_sign or has_word):
            bad.append(f"{color}:{txt}")
    return bad


# ════════════════════════════════════════ 零件 ════════════════════════════════════════


def md(content: str, *, size: str | None = None, align: str | None = None) -> dict[str, Any]:
    el: dict[str, Any] = {"tag": "markdown", "content": content}
    if size:
        el["text_size"] = size
    if align:
        el["text_align"] = align
    return el


def hr() -> dict[str, Any]:
    return {"tag": "hr"}


def header(
    title: str,
    *,
    category: str,
    subtitle: str | None = None,
    tags: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """标题条:主标题 · 副标题(日期 · 场次 · 数据截至几点)· 右侧状态标签 ≤2 个 · 颜色按类别固定."""
    h: dict[str, Any] = {
        "title": {"tag": "plain_text", "content": str(title)[:200]},
        "template": CATEGORY_COLOR.get(category, "wathet"),
        "padding": "12px 12px 12px 12px",
    }
    if subtitle:
        h["subtitle"] = {"tag": "plain_text", "content": str(subtitle)[:120]}
    tl = [dict(t) for t in tags][:TAGS_MAX]
    if tl:
        h["text_tag_list"] = tl
    return h


def kpi_cell(
    label: str,
    value: Any,
    *,
    sign: bool = False,
    nd: int = 2,
    unit: str = "",
    note: str | None = None,
) -> dict[str, Any]:
    """一格数字的描述(纯数据 · `kpi_rows` 出元素)· `sign=True` ⇒ 涨跌数字(带正负号 · 红绿 · 箭头)."""
    return {"label": label, "value": value, "sign": sign, "nd": nd, "unit": unit, "note": note}


def _kpi_value_md(c: Mapping[str, Any]) -> str:
    v = c.get("value")
    if isinstance(v, str):
        return f"**{v or _DASH}**"
    if c.get("sign"):
        return signed_md(v, int(c.get("nd") or 0), unit=str(c.get("unit") or ""), bold=True)
    return f"**{num_text(v, int(c.get('nd') or 0), unit=str(c.get('unit') or ''))}**"


def kpi_rows(cells: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """数字格:一行最多 3 格(多了换行)· 每格上面一行小灰字说「这是什么」,下面一个大号数字."""
    out: list[dict[str, Any]] = []
    cs = list(cells)
    for i in range(0, len(cs), KPI_PER_ROW):
        cols = []
        for c in cs[i : i + KPI_PER_ROW]:
            els = [
                md(f"<font color='grey'>{c.get('label') or ''}</font>", size="notation"),
                md(_kpi_value_md(c), size="heading"),
            ]
            if c.get("note"):
                els.append(md(f"<font color='grey'>{c['note']}</font>", size="notation"))
            cols.append(
                {
                    "tag": "column",
                    "width": "weighted",
                    "weight": 1,
                    "background_style": "grey",
                    "padding": "8px 10px 8px 10px",
                    "vertical_spacing": "2px",
                    "elements": els,
                }
            )
        out.append(
            {
                "tag": "column_set",
                "horizontal_spacing": "8px",
                "horizontal_align": "left",
                "columns": cols,
            }
        )
    return out


def col(name: str, kind: str = "text", *, align: str | None = None) -> dict[str, str]:
    """表格一列:`kind` ∈ text / md(带颜色的数字 · 右对齐)/ status(彩色小标签)."""
    return {"name": name, "kind": kind, "align": align or ("right" if kind == "md" else "left")}


def _cell(kind: str, v: Any) -> Any:
    if kind == "status":
        words = [v] if isinstance(v, str) else list(v or [])
        return [
            {"text": str(w), "color": STATUS_TAG_COLOR.get(str(w), "neutral")}
            for w in words
            if str(w or "").strip()
        ] or [{"text": _DASH, "color": "neutral"}]
    if v is None or v == "":
        return _DASH
    return str(v)


def _table_el(
    columns: Sequence[Mapping[str, str]], rows: Sequence[Sequence[Any]]
) -> dict[str, Any]:
    cols = list(columns)[:TABLE_MAX_COLS]
    spec = []
    for i, c in enumerate(cols):
        kind = c.get("kind") or "text"
        spec.append(
            {
                "name": f"c{i}",
                "display_name": c.get("name") or "",
                "data_type": {"status": "options", "md": "lark_md", "text": "lark_md"}.get(
                    kind, "text"
                ),
                "horizontal_align": c.get("align") or "left",
                "width": "auto",
            }
        )
    data = [
        {
            f"c{i}": _cell(cols[i].get("kind") or "text", (list(r) + [None] * len(cols))[i])
            for i in range(len(cols))
        }
        for r in rows
    ]
    return {
        "tag": "table",
        "page_size": max(1, min(len(data), 10)),
        "row_height": "low",
        "freeze_first_column": True,
        "header_style": {
            "text_align": "left",
            "text_size": "normal",
            "background_style": "grey",
            "text_color": "default",
            "bold": True,
            "lines": 1,
        },
        "columns": spec,
        "rows": data,
    }


def table(
    columns: Sequence[Mapping[str, str]],
    rows: Sequence[Sequence[Any]],
    *,
    title: str | None = None,
    empty: str = "(这一表今天没有行)",
) -> list[dict[str, Any]]:
    """表格:≤5 列 · 第一列票名或对象名 · 状态列彩色小标签 · 数字列右对齐统一小数位 · 超 8 行的进折叠(不删)."""
    out: list[dict[str, Any]] = []
    if title:
        out.append(md(f"**{title}**"))
    rs = list(rows)
    if not rs:
        out.append(md(f"<font color='grey'>{empty}</font>", size="notation"))
        return out
    out.append(_table_el(columns, rs[:TABLE_FIRST_ROWS]))
    if len(rs) > TABLE_FIRST_ROWS:
        # 飞书不收「折叠面板里放表格」(12-04 晨间底图机械版被拒 · 错误码 200621
        # `type of element is not supported tag: table` · 路径 collapsible_panel → body)
        # ⇒ 其余行在折叠里写成文字行(列名一行 + 每行一句 · 一字不删)
        out.append(
            collapsible(
                f"其余 {len(rs) - TABLE_FIRST_ROWS} 行",
                [md(_rows_md(columns, rs[TABLE_FIRST_ROWS:]))],
            )
        )
    return out


def _rows_md(columns: Sequence[Mapping[str, str]], rows: Sequence[Sequence[Any]]) -> str:
    """表格行写成文字行(给折叠面板用 · 飞书折叠面板里不能放表格):列名一行 + 每行「格 · 格」."""
    cols = list(columns)[:TABLE_MAX_COLS]

    def _txt(kind: str, v: Any) -> str:
        c = _cell(kind, v)
        if isinstance(c, list):  # 状态列 = 彩色小标签 ⇒ 文字
            return "/".join(str(t.get("text") or _DASH) for t in c)
        return str(c)

    head = " · ".join(str(c.get("name") or "") for c in cols)
    body = [
        " · ".join(
            _txt(cols[i].get("kind") or "text", (list(r) + [None] * len(cols))[i])
            for i in range(len(cols))
        )
        for r in rows
    ]
    return lines_md([f"<font color='grey'>{head}</font>", *body])


def nested_table_paths(c: Mapping[str, Any]) -> list[str]:
    """找出放在折叠面板里的表格(飞书拒收 · 200621)· 返回路径;空 = 没有."""
    bad: list[str] = []

    def _walk(els: Any, path: str, in_fold: bool) -> None:
        for i, e in enumerate(els or []):
            if not isinstance(e, Mapping):
                continue
            p = f"{path}[{i}]({e.get('tag')})"
            if in_fold and e.get("tag") == "table":
                bad.append(p)
            fold = in_fold or e.get("tag") == "collapsible_panel"
            _walk(e.get("elements"), p, fold)
            for col in e.get("columns") or []:
                if isinstance(col, Mapping):
                    _walk(col.get("elements"), p, fold)

    _walk((c.get("body") or {}).get("elements"), "body", False)
    return bad


def bar_chart(
    groups: Sequence[str],
    series: Sequence[str],
    values: Mapping[tuple[str, str], Any],
    *,
    title: str | None = None,
) -> dict[str, Any] | None:
    """小柱图(只给收盘一页「这笔 vs 篮子 vs 中证1000」与周会分组小计)· 一组一个对象,一色一条参照 · 缺值不画(不补 0)."""
    vals = [
        {"x": g, "s": s, "y": round(float(_f(values.get((g, s))) or 0.0), 2)}
        for g in groups
        for s in series
        if _f(values.get((g, s))) is not None
    ]
    if not vals:
        return None
    spec: dict[str, Any] = {
        "type": "bar",
        "data": [{"id": "d", "values": vals}],
        "xField": ["x", "s"],
        "yField": "y",
        "seriesField": "s",
        "legends": {"visible": True, "orient": "bottom"},
        "label": {"visible": True},
        "color": ["#5b4ff5", "#2f6fed", "#878ea4", "#c0892a"],
    }
    if title:
        spec["title"] = {"text": title}
    return {"tag": "chart", "aspect_ratio": "4:3", "chart_spec": spec}


def line_chart(
    points: Sequence[tuple[str, str, Any]], *, title: str | None = None
) -> dict[str, Any] | None:
    """两条线(周会:权益 vs 中证1000)· points = (x, 系列, y) · 缺值不画."""
    vals = [
        {"x": x, "s": s, "y": round(float(_f(y) or 0.0), 2)}
        for x, s, y in points
        if _f(y) is not None
    ]
    if not vals:
        return None
    spec: dict[str, Any] = {
        "type": "line",
        "data": [{"id": "d", "values": vals}],
        "xField": "x",
        "yField": "y",
        "seriesField": "s",
        "legends": {"visible": True, "orient": "bottom"},
        "color": ["#5b4ff5", "#878ea4"],
    }
    if title:
        spec["title"] = {"text": title}
    return {"tag": "chart", "aspect_ratio": "16:9", "chart_spec": spec}


def collapsible(
    title: str, elements: Sequence[Mapping[str, Any]], *, expanded: bool = False
) -> dict[str, Any]:
    """折叠面板(默认收起 · 一点就开 · 内容不删)."""
    return {
        "tag": "collapsible_panel",
        "expanded": expanded,
        "header": {
            "title": {"tag": "markdown", "content": f"**{title}**"},
            "vertical_align": "center",
            "icon": {
                "tag": "standard_icon",
                "token": "down-small-ccm_outlined",
                "size": "16px 16px",
            },
            "icon_position": "right",
            "icon_expanded_angle": -180,
        },
        "border": {"color": "grey", "corner_radius": "5px"},
        "vertical_spacing": "8px",
        "padding": "8px 8px 8px 8px",
        "elements": [dict(e) for e in elements],
    }


def lines_md(lines: Iterable[str]) -> str:
    return "\n".join(str(x) for x in lines if str(x).strip())


def buttons(links: Sequence[tuple[str, str | None]]) -> dict[str, Any] | None:
    """底部按钮(打开链接 · 不用回调)· 没有链接的那颗不出."""
    cols = []
    for i, (label, url) in enumerate(links):
        if not url:
            continue
        cols.append(
            {
                "tag": "column",
                "width": "weighted",
                "weight": 1,
                "elements": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": label},
                        "type": "primary_filled" if i == 0 else "default",
                        "width": "fill",
                        "behaviors": [{"type": "open_url", "default_url": url}],
                    }
                ],
            }
        )
    if not cols:
        return None
    return {"tag": "column_set", "horizontal_spacing": "8px", "columns": cols}


def footer(*, as_of: str | None, source: str | None, key: str | None) -> dict[str, Any]:
    """页脚一行小灰字:数据截至 · 来源作业 · 卡键(出事时能对上是哪个作业发的)."""
    bits = [f"数据截至 {as_of or _DASH}", f"来源 {source or _DASH}", f"卡键 {key or _DASH}"]
    return md(f"<font color='grey'>{' · '.join(bits)}</font>", size="notation")


def card(
    header_el: Mapping[str, Any],
    elements: Sequence[Mapping[str, Any]],
    *,
    summary: str | None = None,
) -> dict[str, Any]:
    """整张卡(JSON 2.0 · `update_multi` 开 ⇒ 指令卡可原地更新标签)."""
    cfg: dict[str, Any] = {"update_multi": True, "width_mode": "fill"}
    if summary:
        cfg["summary"] = {"content": str(summary)[:100]}
    c = {
        "schema": "2.0",
        "config": cfg,
        "header": dict(header_el),
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 12px 12px",
            "elements": [dict(e) for e in elements],
        },
    }
    bad = nested_table_paths(c)
    if bad:  # 飞书必拒(200621)· 在这里响,不等发出去才知道
        raise ValueError(f"折叠面板里放了表格(飞书不收):{bad}")
    return c


def card_bytes(c: Mapping[str, Any]) -> int:
    return len(json.dumps(c, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


#: 挪走明细时留的那一行(默认 · 卡上有「看全文」时说去全文)
MOVED_TO_FULL = "这一段明细超出卡片 30 KB 上限,已移到全文(点下面「看全文」)· 一字不删"


def fit_card(
    c: dict[str, Any], *, pointer: str = MOVED_TO_FULL, limit: int = CARD_MAX_BYTES
) -> dict[str, Any]:
    """超 30 KB ⇒ 从后往前把折叠面板里的明细换成一行指针(不拆卡 · 不静默);全挪完还超 ⇒ ValueError(调用方原契约)."""
    if card_bytes(c) <= limit:
        return c
    els = c["body"]["elements"]
    for i in range(len(els) - 1, -1, -1):
        e = els[i]
        if e.get("tag") == "collapsible_panel":
            e["elements"] = [md(f"<font color='grey'>{pointer}</font>", size="notation")]
            if card_bytes(c) <= limit:
                return c
    # 第一屏的超长表格也挪(只留前 3 行 + 指针)
    for e in els:
        if e.get("tag") == "table" and len(e.get("rows") or []) > 3:
            e["rows"] = e["rows"][:3]
            e["page_size"] = 3
            if card_bytes(c) <= limit:
                els.append(md(f"<font color='grey'>{pointer}</font>", size="notation"))
                return c
    size = card_bytes(c)
    if size > limit:
        raise ValueError(
            f"卡片 content 超 30KB · size={size}B max={limit}B(明细已全部挪出仍超 · 请缩短第一屏)"
        )
    return c


# ════════════════════════════════════════ 通用卡 · 主卡 ════════════════════════════════════════


def subtitle_now(extra: str | None = None) -> str:
    from src.core.time_utils import now_cn

    n = now_cn()
    return f"{n:%m-%d} · 推送 {n:%H:%M}" + (f" · {extra}" if extra else "")


def build_generic_card(
    *,
    title: str,
    template: str,
    urgency: str,
    info_lines: Sequence[str],
    guidance: Sequence[str],
    action_block: str,
    data_quality_tag: str | None = None,
    priority: str = "normal",
    card_key: str | None = None,
    links: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """没挂 view 的卡:一行结论(标题)+ 状态标签 · 前几行在第一屏 · 其余行与「指引 · 处置」进折叠(一字不删)."""
    cat = category_of(card_key, template=template, title=title, lines=info_lines)
    side = trade_side_of(title, info_lines) if cat in ("buy", "sell") else None
    tags: list[dict[str, Any]] = []
    st = status_of_title(title)
    if st:
        tags.append(status_tag(st, side=side))
    if urgency == "urgent" and cat in ("ops", "stop", "risk"):
        tags.append(status_tag("紧急"))
    if priority == "urgent":
        tags.append(
            {"tag": "text_tag", "text": {"tag": "plain_text", "content": "持仓"}, "color": "red"}
        )
    elif priority == "high":
        tags.append(
            {"tag": "text_tag", "text": {"tag": "plain_text", "content": "候选"}, "color": "yellow"}
        )
    lines = [str(x) for x in info_lines if str(x).strip()]
    els: list[dict[str, Any]] = []
    if data_quality_tag:
        els.append(md(f"<font color='grey'>数据质量 {data_quality_tag}</font>", size="notation"))
    is_event = any(str(card_key or "").startswith(f) for f in EVENT_FAMILIES)
    n_first = 1 if is_event else GENERIC_FIRST_LINES
    first, rest = lines[:n_first], lines[n_first:]
    els.append(md(lines_md(first)))
    if rest:
        els.append(
            collapsible(
                "触发它的读数" if is_event else f"明细(其余 {len(rest)} 行)", [md(lines_md(rest))]
            )
        )
    fold_title = "怎么处置" if cat == "ops" else "指引与来源"
    fold_lines = [f"{i + 1}. {g}" for i, g in enumerate(guidance)] + (
        [action_block] if action_block else []
    )
    els.append(collapsible(fold_title, [md(lines_md(fold_lines))]))
    lk = links or {}
    bt = buttons(
        [
            (str(lk.get("full_label") or "看全文"), lk.get("full")),
            (str(lk.get("board_label") or "看看板"), lk.get("board")),
        ]
    )
    if bt:
        els.append(hr())
        els.append(bt)
    els.append(footer(as_of=None, source=CATEGORY_ZH.get(cat, cat), key=card_key))
    c = card(header(title, category=cat, subtitle=subtitle_now(), tags=tags), els, summary=title)
    if card_bytes(c) <= CARD_MAX_BYTES:
        return c
    # 没挂全文网页的卡:挪出去的明细只在送达台账 `alert_history.body` 里(那一列按 `_BODY_MAX_CHARS` 存前 N 字)⇒ 指针照实写
    from src.feishu.alerts import (
        _BODY_MAX_CHARS,
    )  # 局部 import:alerts 依赖 cards → card_kit(防循环)

    return fit_card(
        c,
        pointer=f"这一段超出卡片 30 KB 上限 · 正文存在送达台账 alert_history(单条存前 {_BODY_MAX_CHARS:,} 字)",
    )


def build_view_card(
    view: Mapping[str, Any],
    *,
    title: str,
    template: str,
    card_key: str | None = None,
    info_lines: Sequence[str] = (),
    guidance: Sequence[str] = (),
    action_block: str = "",
) -> dict[str, Any]:
    """挂了 view 的主卡:标题条 → 一行结论 → 数字格 → 表格 / 小图 → 折叠 → 按钮 → 页脚.

    view 键(全部可选):`category` · `subtitle` · `tags`(状态词列表)· `side` · `lead`(markdown)· `kpis`(`kpi_cell` 列表)·
    `blocks`(按序:`{"table": {...}}` / `{"chart": {...}}` / `{"md": "..."}`)· `folds`(`{"title", "lines"}`)·
    `links`(`{"full", "full_label", "board"}`)· `footer`(`{"as_of", "source"}`)· `overflow_pointer` ·
    `info_fold`(折叠标题 · 给了 ⇒ 卡的原文行 `info_lines` 整段进这个折叠 · 一字不删 · 成交回写插在行首的事实行也在里面)·
    `guide_fold`(折叠标题 · 给了 ⇒ 指引与来源进折叠)。
    标题前缀里的成交状态(`✅ 已成交` …)优先成为第一个标签(原地更新时只改标题前缀即可)。
    """
    cat = category_of(
        card_key,
        template=template,
        title=title,
        lines=info_lines,
        explicit=(str(view.get("category")) if view.get("category") else None),
    )
    side = view.get("side") or (
        trade_side_of(title, info_lines) if cat in ("buy", "sell") else None
    )
    if cat in ("buy", "sell") and side in ("buy", "sell"):
        cat = side
    words: list[str] = []
    st = status_of_title(title)
    if st:
        words.append(st)
    words += [str(w) for w in view.get("tags") or [] if str(w) and str(w) not in words]
    tags = [status_tag(w, side=side) for w in words[:TAGS_MAX]]
    els: list[dict[str, Any]] = []
    if view.get("lead"):
        els.append(md(str(view["lead"])))
    if view.get("kpis"):
        els += kpi_rows(list(view["kpis"]))
    for b in view.get("blocks") or []:
        if "table" in b:
            t = b["table"]
            els += table(
                t.get("columns") or [],
                t.get("rows") or [],
                title=t.get("title"),
                empty=t.get("empty") or "(这一表今天没有行)",
            )
        elif "chart" in b and b["chart"]:
            els.append(dict(b["chart"]))
        elif "md" in b and str(b["md"]).strip():
            els.append(md(str(b["md"])))
        elif "note" in b and str(b["note"]).strip():
            els.append(md(f"<font color='grey'>{b['note']}</font>", size="notation"))
    for f in view.get("folds") or []:
        ls = [str(x) for x in f.get("lines") or [] if str(x).strip()]
        els.append(
            collapsible(str(f.get("title") or "明细"), [md(lines_md(ls) or "(这一段今天没有内容)")])
        )
    if view.get("info_fold"):
        els.append(
            collapsible(str(view["info_fold"]), [md(lines_md(info_lines) or "(没有原文行)")])
        )
    if view.get("guide_fold"):
        gl = [f"{i + 1}. {g}" for i, g in enumerate(guidance)] + (
            [action_block] if action_block else []
        )
        els.append(collapsible(str(view["guide_fold"]), [md(lines_md(gl) or "—")]))
    links = view.get("links") or {}
    bt = buttons(
        [
            (str(links.get("full_label") or "看全文"), links.get("full")),
            (str(links.get("board_label") or "看看板"), links.get("board")),
        ]
    )
    if bt:
        els.append(hr())
        els.append(bt)
    ft = view.get("footer") or {}
    els.append(footer(as_of=ft.get("as_of"), source=ft.get("source"), key=card_key))
    sub = view.get("subtitle") or subtitle_now()
    c = card(header(title, category=cat, subtitle=str(sub), tags=tags), els, summary=title)
    pointer = str(
        view.get("overflow_pointer")
        or (
            MOVED_TO_FULL
            if links.get("full")
            else "这一段明细超出卡片 30 KB 上限 · 在本地作战面板与 query_object_card 现查"
        )
    )
    return fit_card(c, pointer=pointer)


__all__ = [
    "CARD_MAX_BYTES",
    "CATEGORY_COLOR",
    "FAMILY_CATEGORY",
    "LINE_STATE_ZH",
    "MAINLINE_TIER_ZH",
    "STATUS_TAG_COLOR",
    "TASK_CATEGORY",
    "bar_chart",
    "build_generic_card",
    "build_view_card",
    "buttons",
    "card",
    "card_bytes",
    "category_of",
    "check_color_sign",
    "col",
    "collapsible",
    "fit_card",
    "footer",
    "header",
    "kpi_cell",
    "kpi_rows",
    "line_chart",
    "md",
    "num_text",
    "side_md",
    "signed_md",
    "signed_text",
    "status_of_title",
    "status_tag",
    "table",
    "trade_side_of",
]
