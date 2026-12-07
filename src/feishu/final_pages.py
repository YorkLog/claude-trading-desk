"""五类终稿的网页骨架(全盘复盘 12-03 · 路 D · 规范 `HTML-STYLE.md` §4 · 行为表 D-3「网页版面重做」).

## 每页三段:结果 → 过程 → 原文

| 终稿 | 一分钟看懂(结果) | 过程那一段 | 专属零件 |
|---|---|---|---|
| 作战台(上午场 / 下午场) | 市场 · 主线 · 做了 · 放过 · 手里 · 接下来 | 一场的时间线(每笔成交 / 到价裁定 / 主动出手时点 / 放过) | 成交票 · 止损量尺 · 第一把尺 · 手里的票 · 市场在炒什么 |
| 夜链(研判场 · 庭) | 市场 · 主战场 · 三本账 · 持仓 · 要你知道 | 推理链:市场三行 → 线卡墙 → 打法表 → 每仓剧本 → 线级最强票 | 线卡墙 · 每仓剧本卡 |
| 隔夜哨兵 | 隔夜 · 落到 · 改了 · 持仓 · 开盘先看 | 事实 → 对象 → 改动 | 外盘映射小表 · 改动前后并排 |
| 周会 | 赚了 · 在赚 · 在亏 · 放过 · 规则 · 要你拍板 | 记分 → 归因 → 提案 | 第一把尺分组横条 · 权益与中证1000 两条线 · 拍板清单 |
| 周锚轻会 · 维护会 | 前三 / 修了 · 下周 / 没修 · 欠账 · 要你 | 扫描 → 排序 → 结论 / 分诊 → 根因 → 去向 | 排序表 · 欠账表 |

## 「一分钟看懂」与「说明」从终稿原文的固定段落来(契约 · 规格由主会话改 · 本模块只读不编)

    ## 一分钟看懂
    - 一句话:<页头那句结论 · 关键短语用 **粗体** 标出 ⇒ 网页里划重点>
    - 市场:<…>                     (键按任务 · `BRIEF_KEYS`)
    - 说明 · 时间线:<这一块的数说明什么>   (块名按任务 · `SAY_KEYS`)

原文没有那一段 / 那一键 ⇒ 那一块印「本场终稿没有写这一段」(不自己编);页头那一句没写 ⇒ 退到 `## 首屏` 的首屏①(终稿自己的判断句 ·
标「取自首屏①」)· 都没有 ⇒ 印缺。数字一律从库里读(`gather` · 只读会话 · 每段读挂只少那一段并在页尾写明)。

## 纪律

- 原文一字不删:终稿全文与分段落盘原文在最后的折叠里(`raw_fold` · 单页 ≤1 MB:超了把**最晚的分段落盘**换成「原文在 _work/<名>」一行 · 终稿本身永不截)。
- 卡面 / 页面禁显 confidence:原文照登(那是任务写的原文),页面零件不读也不印任何置信度字段。
- 没数印「—」不补 0;颜色永远配正负号或文字。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from src.core.logging import get_logger
from src.feishu import page_kit as pk

logger = get_logger("feishu")

#: 单页上限(规范 §2 · 1 MB)
PAGE_MAX_BYTES = 1_000_000
#: 原文折叠的占位(外来文本都经转义 · 不可能出现 `<!--`)
_RAW_SLOT = "<!--raw-fold-slot-7c1e-->"
#: 原文没有那一段时印的话(规范 §1 · 派工单 D §1)
MISSING_TEXT = "本场终稿没有写这一段"

#: 任务 → 骨架类
KIND_OF_TASK: dict[str, str] = {
    "endgame_plan": "endgame",
    "mainline_review": "night",
    "daily_council": "night",
    "overnight_sentinel": "sentinel",
    "weekly_review": "weekly",
    "industry_chain_research": "anchor",
    "system_maintenance": "maint",
}
TASK_ZH: dict[str, str] = {
    "endgame_plan": "作战台",
    "mainline_review": "研判场",
    "daily_council": "裁决庭",
    "overnight_sentinel": "隔夜哨兵",
    "weekly_review": "周会",
    "industry_chain_research": "周锚轻会",
    "system_maintenance": "系统维护会",
}
#: 「一分钟看懂」每类的键(顺序 = 页面顺序)
BRIEF_KEYS: dict[str, tuple[str, ...]] = {
    "endgame": ("市场", "主线", "做了", "放过", "手里", "接下来"),
    "night": ("市场", "主战场", "三本账", "持仓", "要你知道"),
    "sentinel": ("隔夜", "落到", "改了", "持仓", "开盘先看"),
    "weekly": ("赚了", "在赚", "在亏", "放过", "规则", "要你拍板"),
    "anchor": ("前三", "下周", "欠账", "要你"),
    "maint": ("修了", "没修", "欠账", "要你"),
}
#: 每类「说明」条认的块名
SAY_KEYS: dict[str, tuple[str, ...]] = {
    "endgame": ("时间线", "第一把尺", "手里", "市场"),
    "night": ("市场", "线卡", "打法表", "剧本", "最强票"),
    "sentinel": ("事实", "外盘", "改动"),
    "weekly": ("第一把尺", "归因", "提案"),
    "anchor": ("排序", "欠账"),
    "maint": ("清单", "欠账"),
}

_WEEKDAY = "一二三四五六日"

# ════════════════════════════════════════ 契约读法(纯函数)════════════════════════════════════════

BRIEF_HEADER_RE = re.compile(r"^##\s*一分钟看懂(?:\s*[··\-—|].*)?\s*$")
#: 🔴 接口冻结(主会话 12-03 · 路 F 照这里写规格):行格式 `- 键:一句`(冒号全角半角都收 · 键可加粗)· 键长 1 ~ 24 字 ·
#:   「一句话」另一行 · 「说明 · <块>」给每块下面那条说明;键名只许加别名、不许删旧键(`BRIEF_KEYS` · `SAY_KEYS`)
_BRIEF_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s*|\d{1,3}[.)\u3001]\s*)?\**\s*([^:\uff1a*]{1,24}?)\s*\**\s*[:\uff1a]\s*(.+?)\s*$"
)
_SAY_KEY_RE = re.compile(r"^说明\s*[··\-—]?\s*(.+)$")


def brief_section(md: str) -> str | None:
    """`## 一分钟看懂` 整节(不含节头 · 节头变体照认 · #1472 续)· 没有 ⇒ None."""
    return _find_section(md, ("一分钟看懂",)) or None


def parse_brief(md: str) -> dict[str, Any]:
    """⇒ {headline, rows: {键: 句}, says: {块: 句}, present: 节在不在}."""
    sec = brief_section(md)
    out: dict[str, Any] = {"headline": None, "rows": {}, "says": {}, "present": sec is not None}
    if not sec:
        return out
    for ln in sec.splitlines():
        m = _BRIEF_LINE_RE.match(ln)
        if not m:
            continue
        k, v = m.group(1).strip(), m.group(2).strip()
        if k in ("一句话", "一句"):
            out["headline"] = v
            continue
        sm = _SAY_KEY_RE.match(k)
        if sm:
            out["says"][sm.group(1).strip()] = v
            continue
        out["rows"][k] = v
    return out


def headline_of(md: str, brief: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """页头那一句 ⇒ (句子, 出处注) · 一分钟看懂「一句话」优先 · 退首屏① · 都没有 ⇒ (None, None)."""
    if brief.get("headline"):
        return str(brief["headline"]), None
    from src.feishu.headline import parse_headline

    h = parse_headline(md or "")
    if h.get("①"):
        return str(h["①"]), "取自首屏①"
    return None, None


def _heads(md: str) -> tuple[list[str], list[tuple[int, int, str]]]:
    """⇒ (行, [(行号, 级别, 名字)])· 代码块(``` / ~~~)里的 `#` 行不算节头."""
    from src.feishu.headline import heading_parts

    lines = str(md or "").splitlines()
    heads: list[tuple[int, int, str]] = []
    is_fence = [ln.strip().startswith(("```", "~~~")) for ln in lines]
    use_fence = sum(is_fence) % 2 == 0  # 没闭合的代码块 ⇒ 不按代码块跳(免得吞掉后面整篇真节)
    fence = False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if is_fence[i] and use_fence:
            fence = not fence
            continue
        if fence:
            continue
        hp = heading_parts(s)
        if hp:
            heads.append((i, hp[0], hp[1]))
    return lines, heads


def _find_section(md: str, names: Sequence[str]) -> str | None:
    """名字以 `names` 之一开头的节原文 · 先找 `##` 级(原口径),找不到再认 `#` / `###` 级
    (#1472 续 · 节头写成 `### 结论` / `# 结论` 不再整块印「没写」)· 到同级或更高级节头为止 · 没有 ⇒ None."""
    from src.feishu.headline import name_hits

    lines, heads = _heads(md)
    for levels in ((2,), (1, 3)):
        for k, (i, lv, name) in enumerate(heads):
            if lv in levels and name_hits(name, names):
                end = next((j for j, lv2, _ in heads[k + 1 :] if lv2 <= lv), len(lines))
                return "\n".join(lines[i + 1 : end]).strip()
    return None


def md_sections(md: str) -> list[tuple[str, str]]:
    """`## 标题` 切节 ⇒ [(去序号 / 前缀符号的标题, 节内原文)](纯函数 · 代码块里的 `##` 不切)."""
    lines, heads = _heads(md)
    h2 = [(i, name) for i, lv, name in heads if lv == 2]
    out: list[tuple[str, str]] = []
    for k, (i, name) in enumerate(h2):
        end = h2[k + 1][0] if k + 1 < len(h2) else len(lines)
        out.append((name, "\n".join(lines[i + 1 : end]).strip()))
    return out


def md_section(md: str, *names: str) -> str | None:
    """第一个标题以 `names` 之一开头的节原文(节头变体照认)· 没有 ⇒ None."""
    return _find_section(md, names)


# 列表头认 `- ` / `* ` / `1. ` / `1、` / `1) `(#1472 同型 · 编号列表不再丢)
_HHMM_LINE_RE = re.compile(
    r"^\s*(?:[-*]|\d{1,3}[.)、])\s*\**\s*((?:[01]\d|2[0-3]):[0-5]\d)\s*\**\s*(.+)$"
)


def md_timed_lines(text: str | None) -> list[tuple[str, str]]:
    """节里以「HH:MM」开头的条目 ⇒ [(时刻, 那一行)](作战台时间线的原文那一路 · 库里读不到时用)."""
    out: list[tuple[str, str]] = []
    for ln in str(text or "").splitlines():
        m = _HHMM_LINE_RE.match(ln)
        if m:
            out.append((m.group(1), m.group(2).strip()))
    return out


def md_table_rows(text: str | None) -> tuple[list[str], list[list[str]]]:
    """节里第一张 markdown 表 ⇒ (表头, 行)· 没有 ⇒ ([], [])."""
    lines = [ln.strip() for ln in str(text or "").splitlines()]
    for i in range(len(lines) - 1):
        if lines[i].startswith("|") and re.match(r"^\|\s*:?-{2,}", lines[i + 1]):
            head = [c.strip() for c in lines[i].strip("|").split("|")]
            rows = []
            for ln in lines[i + 2 :]:
                if not ln.startswith("|"):
                    break
                rows.append([c.strip() for c in ln.strip("|").split("|")])
            return head, rows
    return [], []


def md_bullets(text: str | None, *, limit: int | None = None) -> list[str]:
    """节里顶层的列表条目(去掉 markdown 粗体记号).

    认 `- ` / `* ` 与编号条目 `1. ` / `1、` / `1) `(#1472 · 终稿常写编号列表,
    只认 `- ` 会把整块读成 0 条);`1.5 亿` 这类正文因序号后不跟空白不误判。
    """
    out = []
    for ln in str(text or "").splitlines():
        m = re.match(r"^(?:[-*]\s+|\d{1,3}(?:[.)]\s+|、\s*))", ln)
        if m:
            out.append(re.sub(r"\*\*", "", ln[m.end() :].strip()))
    return out[:limit] if limit else out


# ════════════════════════════════════════ 名词小抄(主会话给原文前的起步词表 · 只列页面上出现的词)════════════════════════════════════════

GLOSSARY: tuple[tuple[str, str], ...] = (
    (
        "待分流",
        "这条线出现了两类转弱的迹象(比如封板变少、炸板变多)。只是提醒多看一眼,不拦买入;第二天还这样才叫「派发确认」。",
    ),
    ("派发确认", "转弱的迹象第二天还在。默认不新买这条线,执行官可以带着读数改判。"),
    ("再吸筹", "派发之后转弱的迹象退到一类以内、封板不少于前一天:钱又回来了。"),
    (
        "篮子",
        "买入那一刻这只票所在那条线(或板块)的全部成员。之后每天拿它当参照:票比篮子强就拿,篮子转弱或票掉队就考虑走。",
    ),
    (
        "主线度",
        "今天最宽的那条线有多宽、在前三待了几天。有宽主线 / 有线不持续 / 无主线三档,只是读数,不当开关。",
    ),
    ("结构止损", "执行官按图形写的认错位置(到了先交他裁)。"),
    ("灾难止损", "机器挂的最后一道保险,永远在结构止损下方至少半个日波幅;到了只能卖。"),
    ("日波幅", "这只票最近 20 天平均一天的波动幅度。止损离入场不到一个日波幅,正常一晃就可能碰到。"),
    (
        "三本账",
        "顺势账赚主线的钱(主线走强、票还买得到时买线里最强最有弹性的票,拿到它或它的线转弱为止)· 逆向账做跌出来的(恐慌日的宽基为主)· 事件账做没有线、只有单票催化的。",
    ),
    ("环境档", "顺势账的预算表:全部持仓加在途买入加这一单,不超过这一档的上限。"),
    ("亏钱闸", "市场亏钱信号成片时锁住顺势账的新开与加仓(开盘锁 · 盘中锁),信号退了机器放。"),
    ("次日预期表", "每只持仓明天怎样算超预期 / 符合 / 不及,三支各对应一个动作。"),
    ("复核点", "到了要重判的价位,不是到了就卖;执行官没裁,机器兜底卖三分之一。"),
    ("第一把尺", "每一笔这一仓赚了多少,和同期篮子、中证1000 比。"),
    ("无人值守", "那一场执行官不在场,机会账不记成「没看见」。"),
    ("承接", "等票开盘后第一次回踩、又站回分时均价时买。"),
    ("突破半路", "票正往上冲的时候买。"),
)


def glossary_for(text: str) -> list[tuple[str, str]]:
    return [(t, d) for t, d in GLOSSARY if t in text]


# ════════════════════════════════════════ 一页的骨架件 ════════════════════════════════════════


@dataclass
class PageInput:
    """一页要的东西(纯数据 · 用例直接构造)."""

    md: str
    task_id: str
    day: str  # 文件名日期(庭日 / 交易日 / 周会日)
    slot: str = ""
    generated_at: datetime | None = None
    appendix: list[tuple[str, str]] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)  # `gather` 的结果(dash · 各段读数 · errors)


@dataclass
class FinalPage:
    """渲染结果:网页本身 + 给摘要卡的几样(页头那句 · 数字格 · 一分钟看懂)."""

    html: str
    summary: dict[str, Any]


def _date_parts(day: str) -> tuple[str, str]:
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return day, ""
    return f"{d.month:02d}.{d.day:02d}", f"周{_WEEKDAY[d.weekday()]}"


def slot_zh(task_id: str, slot: str) -> str:
    if task_id == "endgame_plan":
        return "上午场" if "am" in str(slot or "") else "下午场"
    return ""


def brief_block(kind: str, b: Mapping[str, Any]) -> str:
    rows = [(k, (b.get("rows") or {}).get(k)) for k in BRIEF_KEYS[kind]]
    extra = [(k, v) for k, v in (b.get("rows") or {}).items() if k not in BRIEF_KEYS[kind]]
    return pk.brief(rows + extra, missing=MISSING_TEXT)


def say_of(b: Mapping[str, Any], key: str) -> str:
    return pk.say((b.get("says") or {}).get(key))


def raw_fold(md: str, appendix: Sequence[tuple[str, str]], *, budget: int) -> str:
    """完整纪要:终稿全文(一字不删)+ 分段落盘原文按序 · 超出 `budget` 字节 ⇒ 最晚的那几份换成一行指针(原文在 _work/)."""
    from src.feishu.final_render import strip_pusher_markers

    main = f'<div class="raw">{pk.md_html(strip_pusher_markers(md))}</div>'
    segs: list[str] = []
    used = len(main.encode("utf-8"))
    cut: list[str] = []
    for title, seg in appendix:
        h = f'<section class="seg"><h3>{pk.esc(title)}</h3>{pk.md_html(strip_pusher_markers(seg))}</section>'
        n = len(h.encode("utf-8"))
        if cut or used + n > budget:
            cut.append(title)
            continue
        used += n
        segs.append(h)
    body = main
    if segs or cut:
        tail = "".join(segs)
        if cut:
            tail += (
                '<p class="say">网页单页上限 1 MB:下面这几份分段落盘原文没放进来(原文在 <code>var/cowork_outputs/_work/</code> · 一字未删):'
                + " · ".join(pk.esc(c) for c in cut)
                + "</p>"
            )
        body += pk.fold(
            f"过程附录 · 分段落盘原文 {len(appendix)} 份",
            f'<div class="raw">{tail}</div>',
            sub="每一路 / 每一段的原文 · 最后一份是进度账",
        )
    return pk.fold("完整纪要(原文 · 一字不删)", body, sub="终稿全文在这里 · 默认收起")


def data_notes(data: Mapping[str, Any]) -> str:
    errs = [f"{k}:{v}" for k, v in (data.get("errors") or {}).items() if v]
    if not errs:
        return ""
    return pk.fold(
        f"这一页有 {len(errs)} 段读数没读成",
        '<div class="raw"><ul>'
        + "".join(f"<li>{pk.esc(e)}</li>" for e in errs)
        + "</ul><p>读不成的那几格印「—」,不当 0。</p></div>",
    )


# ════════════════════════════════════════ 小工具 ════════════════════════════════════════


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _m(v: Any) -> Mapping[str, Any]:
    return v if isinstance(v, Mapping) else {}


def _l(v: Any) -> list[Any]:
    return list(v) if isinstance(v, list | tuple) else []


def _state_word(v: Any) -> str | None:
    from src.feishu.card_kit import LINE_STATE_ZH

    s = str(v or "").strip()
    if not s:
        return None
    return LINE_STATE_ZH.get(s, s if s in ("正常", "待分流", "派发确认", "再吸筹") else None)


def _cell_v(cells: Mapping[str, Any], key: str) -> Any:
    return _m(cells.get(key)).get("v")


def _line_name(key: str, cells: Mapping[str, Any] | None = None) -> str:
    nm = _cell_v(cells or {}, "line.name") or _cell_v(cells or {}, "line.display_name")
    if nm:
        return str(nm)
    k = str(key or "")
    return k.split(":", 1)[1] if ":" in k else k


def _builders() -> dict[str, Any]:
    """骨架在 `final_pages_kinds`(避免单文件过长 · 懒加载防循环导入)."""
    from src.feishu import final_pages_kinds as k

    return {
        "endgame": k.page_endgame,
        "night": k.page_night,
        "sentinel": k.page_sentinel,
        "weekly": k.page_weekly,
        "anchor": k.page_anchor,
        "maint": k.page_maint,
    }


def build_page(inp: PageInput) -> FinalPage:
    """一份终稿 ⇒ 网页 + 摘要(页头那一句 · 数字格 · 一分钟看懂)· 单页超 1 MB 时先挤分段落盘(终稿全文永不截)."""
    kind = KIND_OF_TASK.get(inp.task_id, "anchor")
    b = parse_brief(inp.md)
    head, head_note = headline_of(inp.md, b)
    parts = _builders()[kind](inp, b)
    big, wk = _date_parts(inp.day)
    gen = inp.generated_at
    task_zh = TASK_ZH.get(inp.task_id, inp.task_id)
    sz = slot_zh(inp.task_id, inp.slot)
    hero = pk.hero(
        over_left=f"{task_zh}{(' · ' + sz) if sz else ''}",
        over_tag=parts.get("tag") or (head_note or "终稿"),
        date_big=big,
        weekday=wk,
        sub=parts.get("sub") or (f"渲染 {gen:%m-%d %H:%M}" if gen else ""),
        headline=head,
        headline_missing="本场终稿没有写「一分钟看懂 · 一句话」(规格要求首屏写这一句)",
        chips=parts.get("chips") or [],
        headline_note=head_note,
    )
    body_wo_raw = "\n".join(
        x
        for x in (
            pk.kpis(parts.get("kpis") or []),
            pk.section("一分钟看懂", "clock", brief_block(kind, b)),
            *parts.get("sections", []),
            data_notes(inp.data),
        )
        if x
    )
    text_for_gloss = body_wo_raw + inp.md
    gloss = pk.glossary(glossary_for(text_for_gloss))
    foot = (
        f"数据截至 {parts.get('as_of') or '—'} · 来源:{task_zh}终稿"
        + (f"({sz})" if sz else "")
        + " · 数字从库里读(缺印「—」)· 原文在最后的折叠里"
        + (f" · 渲染 {gen:%Y-%m-%d %H:%M}" if gen else "")
    )
    title = f"{task_zh}{(' ' + sz) if sz else ''} {big.replace('.', '-')}"
    shell = pk.page(
        title=title,
        hero_html=hero,
        main_html=body_wo_raw + "\n" + gloss + "\n" + _RAW_SLOT,
        footer_text=foot,
    )
    budget = PAGE_MAX_BYTES - len(shell.encode("utf-8")) - 2_000
    doc = shell.replace(_RAW_SLOT, raw_fold(inp.md, inp.appendix, budget=max(budget, 50_000)), 1)
    summary = {
        "kind": kind,
        "headline": head,
        "headline_note": head_note,
        "brief": [(k, (b.get("rows") or {}).get(k)) for k in BRIEF_KEYS[kind]],
        "brief_present": b.get("present"),
        "kpis": parts.get("card_kpis") or [],
        "tags": parts.get("card_tags") or [],
        "card_blocks": parts.get("card_blocks") or [],
        "card_folds": parts.get("card_folds") or [],
        "as_of": parts.get("as_of"),
        "title": title,
    }
    return FinalPage(html=doc, summary=summary)


__all__ = [
    "BRIEF_KEYS",
    "FinalPage",
    "GLOSSARY",
    "KIND_OF_TASK",
    "MISSING_TEXT",
    "PAGE_MAX_BYTES",
    "PageInput",
    "SAY_KEYS",
    "brief_section",
    "build_page",
    "headline_of",
    "md_section",
    "md_sections",
    "md_table_rows",
    "md_timed_lines",
    "parse_brief",
    "raw_fold",
]
