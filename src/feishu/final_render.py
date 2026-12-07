"""终稿 → HTML 渲染(DEC-218 D13 · 阶段 2 步 11 · 2026-09-05).

## 它在链里的位置

每个 Cowork 任务收尾只写一份终稿 `<task>-<庭日>-final.md`(⑧ 两槽:`endgame_plan-<日>-am-final.md` 是第二份),
推送器扫到终稿 ⇒ 渲染成一页网页(🔴 全盘复盘 12-03 · 路 D 起:五类终稿各一套骨架 `final_pages` · 视觉系统 `page_kit` ·
手机优先 · 单文件无脚本无外链 · 每页先讲结果〔一分钟看懂〕再讲过程、原文一字不删在最后的折叠里)⇒ 网页先上传飞书云盘
(`drive_upload` · 读回核权限)⇒ 推摘要卡(「看全文」按钮打开云盘里的网页 · 上传不成 ⇒ 网页附件兜底)。

## 纪律

- 原文一字不删:终稿全文经 markdown-it(`html=False` ⇒ 原文里的 HTML 一律转义 · 不执行、不注入)放进页尾折叠;
  页面上部的「一分钟看懂」读终稿固定段落 `## 一分钟看懂`(没写 ⇒ 印「本场终稿没有写这一段」· 不编)· 数字从库里读。
- 推送器 marker(`<!-- pushed: … -->` / `<!-- cowork_rejected: … -->`)在渲染前剥掉 —— 它是推送器的账,不是终稿内容。
- 终稿的判定只看**文件名契约**(`src/core/output_naming` 单一真相 · suffix ∈ `FINAL_SUFFIXES`),不猜内容。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.output_naming import parse_output_filename

#: 终稿后缀(`<task>-<YYYYMMDD>-final.md` · ⑧ am 槽 `-am-final.md`)
FINAL_SUFFIXES: tuple[str, ...] = ("final", "am-final")

_MARKER_LINE_RE = re.compile(r"^<!--\s*(?:pushed|cowork_rejected):[^\n]*-->\s*\n?", re.MULTILINE)

#: 版面住 `final_pages`(五类骨架)与 `page_kit`(视觉系统 · 全盘复盘 12-03 路 D);本模块只管终稿识别、分段落盘附录与落盘


def is_final_name(filename: str) -> bool:
    """`<task>-<YYYYMMDD>-final.md` / `-am-final.md` ⇒ True(按文件名契约 · 不猜内容)."""
    parsed = parse_output_filename(filename)
    return bool(parsed.is_canonical and parsed.suffix in FINAL_SUFFIXES)


def slot_label(suffix: str) -> str:
    """终稿后缀 → 槽标签(⑧ 两槽:`am-final` = am 槽 10:00[DEC-234 C4b 前移] · `final` = 该任务的常规槽)."""
    return "am 槽 10:00" if suffix == "am-final" else ""


def strip_pusher_markers(md_text: str) -> str:
    return _MARKER_LINE_RE.sub("", md_text)


_STATUS_RE = re.compile(r"^\s*(?:SEG_STATUS|MR_STATUS):\s*([A-Za-z_]+)", re.MULTILINE)


def final_status_token(md_text: str) -> str | None:
    """终稿首屏(前 5 行)`SEG_STATUS:` / `MR_STATUS:` 后的第一个词(`DONE` / `WRITING` …)· 没有返 None.

    🔴 首夜实证(2026-09-07 · pending_work #444):终稿分节 append 期间就被推送器扫到并推卡,
    哨兵先写 `SEG_STATUS: WRITING` 占位又被推了一次 ⇒ 推送器只推首行 DONE 的终稿(判据由 LLM 自己的
    首行说了算,不用「N 秒不变」猜完成)。
    """
    head = "\n".join(strip_pusher_markers(md_text).splitlines()[:5])
    m = _STATUS_RE.search(head)
    return m.group(1).upper() if m else None


#: 分段落盘附录的上限(单文件 / 总量 · 字符数)· 超出截断并明写,不静默
SEGMENT_MAX_CHARS = 120_000
APPENDIX_MAX_CHARS = 1_500_000
#: 不进附录的过程件:一行退 / 草稿(ckpt **进**附录 —— 它就是按时间排的过程结论)
_SEGMENT_SKIP_RE = re.compile(r"-(retreat-\d{4}|final\.draft|draft)$")
#: 同一任务同一天多份终稿时的场次段(盘中作战台 · DEC-279)· 终稿后缀以它开头 ⇒ 附录只收同场次过程件
_SLOT_TOKENS: tuple[str, ...] = ("am", "pm")


def collect_segment_files(md_path: Path, *, work_dir: Path) -> list[Path]:
    """终稿对应的分段落盘文件:`_work/<task>-<ymd>-*.md`(排除一行退 / 草稿)· 按 mtime 升序 = 落盘顺序.

    用户 2026-09-07:「飞书推送的 HTML 是完整的报告,中间的分段落盘的过程结论按合理顺序一起放进去,
    我好知道结果是怎么来的」—— 六节终稿之后按落盘顺序附每份分段文件原文(ckpt 排最后 = 进度账)。
    """
    parsed = parse_output_filename(md_path.name)
    if not (parsed.is_canonical and parsed.ymd):
        return []
    prefix = f"{parsed.task_id}-{parsed.ymd}-"
    try:
        cands = [
            q
            for q in work_dir.glob(f"{prefix}*.md")
            if q.is_file() and not _SEGMENT_SKIP_RE.search(q.stem)
        ]
    except OSError:
        return []
    # 🔴 2026-10-11(全量复审 R8 · 同前缀两份交付物的第五处):盘中上午场 / 下午场共用 `endgame_plan-<d>-` 前缀,
    #   过程件带场次段(`-am-ckpt` / `-pm-desk-log`)⇒ 上午场终稿只收 `am-` 件;下午场终稿(名字不带场次)
    #   不收 `am-` 件 —— 否则下午场附录混进整上午的事件纪要,还会把下午场自己的过程挤出总量上限。
    slot = next((s for s in _SLOT_TOKENS if parsed.suffix.startswith(f"{s}-")), None)
    if slot is not None:
        cands = [q for q in cands if q.stem[len(prefix) :].startswith(f"{slot}-")]
    else:
        cands = [
            q
            for q in cands
            if not any(q.stem[len(prefix) :].startswith(f"{s}-") for s in _SLOT_TOKENS if s != "pm")
        ]
    ckpt = [q for q in cands if q.stem.endswith("-ckpt")]
    rest = [q for q in cands if not q.stem.endswith("-ckpt")]
    return sorted(rest, key=lambda q: (q.stat().st_mtime, q.name)) + sorted(
        ckpt, key=lambda q: q.name
    )


def build_appendix(files: list[Path]) -> list[tuple[str, str]]:
    """[(标题, markdown 原文)] · 单文件 / 总量超上限时截断并在正文里明写(原文仍在 `_work/`)."""
    out: list[tuple[str, str]] = []
    total = 0
    for i, q in enumerate(files, 1):
        try:
            text = q.read_text(encoding="utf-8", errors="replace")
            mt = datetime.fromtimestamp(q.stat().st_mtime).strftime("%H:%M")
        except OSError:
            continue
        note = ""
        if len(text) > SEGMENT_MAX_CHARS:
            text = text[:SEGMENT_MAX_CHARS]
            note = f"\n\n> ⚠️ 本段超过 {SEGMENT_MAX_CHARS:,} 字符已截断,原文在 `_work/{q.name}`\n"
        if total + len(text) > APPENDIX_MAX_CHARS:
            out.append(
                (
                    f"⚠️ 附录总量已达上限,其余 {len(files) - i + 1} 份未附",
                    "\n".join(f"- `_work/{r.name}`" for r in files[i - 1 :]),
                )
            )
            break
        total += len(text)
        out.append((f"{i} · {q.name} · 落盘 {mt} · {len(text):,} 字", text + note))
    return out


#: 🔴 **推送器(生产)只给这里的任务读库出数**(网页骨架的数字格 · 时间线 · 线卡墙 …);不在名单的任务页面只用终稿原文那一路。
#:   样张 / 测试走 `write_final_html` 默认 `with_dashboard=True`(真读库 · 测试里由用例注入 `data`)。
DASHBOARD_LIVE: frozenset[str] = frozenset(
    {"daily_council", "mainline_review", "overnight_sentinel", "endgame_plan", "weekly_review"}
)
#: 任务键 → 中文名(推送器卡标题用 · 与 `final_pages.TASK_ZH` 同一份)
from src.feishu.final_pages import TASK_ZH  # noqa: E402


def render_final_page(
    md_text: str,
    *,
    title: str,
    task_id: str,
    court_day: str,
    generated_at: datetime,
    slot: str = "",
    appendix: list[tuple[str, str]] | None = None,
    data: dict[str, Any] | None = None,
) -> Any:
    """终稿 markdown ⇒ `final_pages.FinalPage`(网页 + 摘要卡用的几样)· `title` 只作兜底(页标题由骨架按任务 / 日期起)."""
    from src.feishu.final_pages import PageInput, build_page

    _ = title
    return build_page(
        PageInput(
            md=strip_pusher_markers(md_text),
            task_id=task_id,
            day=court_day,
            slot=slot,
            generated_at=generated_at,
            appendix=list(appendix or []),
            data=dict(data or {}),
        )
    )


def render_final_html(
    md_text: str,
    *,
    title: str,
    task_id: str,
    court_day: str,
    generated_at: datetime,
    slot: str = "",
    appendix: list[tuple[str, str]] | None = None,
    data: dict[str, Any] | None = None,
) -> str:
    """终稿 markdown ⇒ 自包含网页(`render_final_page(...).html`)."""
    return render_final_page(
        md_text,
        title=title,
        task_id=task_id,
        court_day=court_day,
        generated_at=generated_at,
        slot=slot,
        appendix=appendix,
        data=data,
    ).html


def write_final_page(
    md_path: Path,
    *,
    out_dir: Path,
    title: str,
    task_id: str,
    court_day: str,
    generated_at: datetime,
    slot: str = "",
    work_dir: Path | None = None,
    with_dashboard: bool = True,
    data: dict[str, Any] | None = None,
) -> tuple[Path, dict[str, Any]]:
    """渲染并落盘 `<out_dir>/<stem>.html`(同名覆盖 · 幂等)⇒ (路径, 摘要).

    `work_dir` 给了就把 `_work/<task>-<ymd>-*.md` 分段落盘按序附在终稿之后(用户 2026-09-07);
    `with_dashboard`:为 True 且没给 `data` ⇒ 按任务读库(`final_pages_data.gather` · 只读 · 读挂只少那一段)。
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{md_path.stem}.html"
    text = md_path.read_text(encoding="utf-8")
    appendix = (
        build_appendix(collect_segment_files(md_path, work_dir=work_dir)) if work_dir else None
    )
    if data is None and with_dashboard:
        from src.feishu.final_pages_data import gather

        data = gather(task_id, court_day, slot)
    page = render_final_page(
        text,
        title=title,
        task_id=task_id,
        court_day=court_day,
        generated_at=generated_at,
        slot=slot,
        appendix=appendix,
        data=data,
    )
    out.write_bytes(page.html.encode("utf-8"))
    return out, page.summary


def write_final_html(md_path: Path, **kw: Any) -> Path:
    """`write_final_page` 只要路径的那一半(旧调用方)."""
    return write_final_page(md_path, **kw)[0]


__all__ = [
    "DASHBOARD_LIVE",
    "FINAL_SUFFIXES",
    "TASK_ZH",
    "build_appendix",
    "collect_segment_files",
    "final_status_token",
    "is_final_name",
    "render_final_html",
    "render_final_page",
    "slot_label",
    "strip_pusher_markers",
    "write_final_html",
    "write_final_page",
]
