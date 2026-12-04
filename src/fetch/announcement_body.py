"""公告正文(`pending_work #528` · 2026-09-10)—— 「标题看得出类别、结论取决于数字」的那一层.

## 缺口

`search_announcement` 只返标题 + 巨潮 detail 链接,而那一页要 JS 渲染 ⇒ 减持实施情况(实际减了多少股)/
批复有无限定条款 / 自查有无异常 —— 这类「标题定类、正文定性」的公告,哨兵结构上只能标「未核」推给 am 槽。
实证 2026-09-10:301071 力量钻石 09-08 18:26「减持股份计划期限届满暨实施情况」—— 标题偏正面(减持窗关闭),
而实际减持股数直接决定它推不推翻昨夜庭「筹码收敛 + 成本上移」两条 early_markup 支柱。

## 取法(DEC-230 · iFinD 单源)

**iFinD `report_query`**:按 `code × 公告日` 查,`reportTitle` 定位,下载 `pdfURL`
(`ft.10jqka.com.cn/standardgwapi/…/download/resource` · 带 token 的短时效签名链接 ⇒ **不落库**,
与 `announcement_job` 同一条纪律:要用时按日重取)。

2026-09-10 实测 301071 公告号 1225554160:iFinD 下载的原件与巨潮静态 PDF **逐字节同一份**(103,721 字节 · 4 页 ·
pypdf 抽出 2,818 字)—— 两家给的都是交易所披露原件,所以 DEC-230 下线巨潮应急路不丢任何口径。
正文表格里五位股东逐人的减持区间 / 均价 / 股数与「合计 N 股 · 0.1581%」都在。

⚠️ 扫描件 PDF(图片型)抽不出字 ⇒ `chars_total=0` 并在 `note` 里说明 —— **不许读成「公告无内容」**。
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from typing import Any

from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.fetch.code_normalize import normalize_to_tushare

logger = get_logger("fetch")

#: 默认返回的正文上限(字符)· 调用方可调,夹在 [1000, 60000]
DEFAULT_MAX_CHARS = 12000
_MAX_CHARS_CAP = 60000
_HTTP_TIMEOUT_S = 30
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_COMPONENT = "fetch/announcement_body"
_OP = "fetch_announcement_body"

ReportQuery = Callable[[list[str], str, str], list[dict[str, Any]]]


class AnnouncementBodyError(DataSourceError):
    """取不到 / 定位不唯一 / 不是 PDF —— 一律显式抛(DEC-008:空与错分得开)."""


#: HTML 原件正文至少这么多字才算公告(投关记录表通常数千字;登录页 / 过期签名页几十字)· `#739`
HTML_BODY_MIN_CHARS = 200

#: 抽出文字里「可读字符」占非空白字符的最低比例 · 低于它 ⇒ 判「文字层疑似乱码」(台账 #1138 ③ · 2026-11-11)
#: 定义:可读 = CJK 统一表意(含扩展 A)· CJK 标点 · 全角形 · ASCII 可打印 · 通用标点;乱码典型 = 私用区(字体缺 ToUnicode 映射)·
#:   U+FFFD 替换符 · 控制符 · Latin-1 补充符号(编码错位)。初值来源:正常中英文公告(含港股英文件)可读比 ≈ 0.99+,
#:   字体映射坏掉的扫描 / 图片件抽出的私用区字符占绝大多数 ⇒ 取 0.6(两头都远)。修正触发:真样本正文被判乱码(线太高)或
#:   读方又报「乱码没提示」(线太低)。登记 `constant_registry:announcement_body.READABLE_MIN_RATIO`。
READABLE_MIN_RATIO = 0.6
#: 少于这么多非空白字符不判乱码(太短的比例没意义 · 交「抽不出文字」那一档)
_GARBLE_MIN_CHARS = 50


def _readable(ch: str) -> bool:
    o = ord(ch)
    return (
        0x20 <= o <= 0x7E
        or 0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0x3000 <= o <= 0x303F
        or 0xFF00 <= o <= 0xFFEF
        or 0x2000 <= o <= 0x206F
        or 0x2100 <= o <= 0x22FF  # 字母式符号 · 罗马数字(Ⅱ)· 箭头 · 数学符号
        or 0x2460 <= o <= 0x25FF  # ① 带圈数字 · 制表 · ■□●○
        or 0xFB00 <= o <= 0xFB06  # 英文件 PDF 常见连字 ﬁ ﬂ
        or o in (0x00B7, 0x2014, 0x2026, 0x00A5, 0x00B0, 0x00D7)  # · — … ¥ ° ×(公告常见)
    )


def readable_ratio(text: str) -> float | None:
    """抽出文字里可读字符占非空白字符的比例(纯函数)· 非空白字符太少 ⇒ None(不判)."""
    chars = [c for c in text or "" if not c.isspace()]
    if len(chars) < _GARBLE_MIN_CHARS:
        return None
    return sum(1 for c in chars if _readable(c)) / len(chars)


def html_to_text(content: bytes) -> str:
    """HTML 原件 → 正文(纯函数 · `#739`)· 不是 HTML(前 2KB 无 `<html` / `<body` / `<!doctype`)⇒ 空串."""
    import re as _re

    head = content[:2048].lower()
    if not (b"<html" in head or b"<body" in head or b"<!doctype" in head):
        return ""
    for enc in ("utf-8", "gb18030"):
        try:
            s = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return ""
    s = _re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s)
    s = _re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>|</h\d>", "\n", s)
    s = _re.sub(r"(?s)<[^>]+>", " ", s)
    s = (
        s.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
    )
    lines = [_re.sub(r"[ \t\u3000]+", " ", ln).strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln)


_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_text(content: bytes) -> str:
    """Word `.docx` 原件 → 正文(纯函数 · stdlib zipfile + xml · 零新依赖)· 不是 docx ⇒ 空串.

    2026-10-04 全链演练修复项 5:沪市「投资者关系活动记录表」一整类原件是 **.docx**(ZIP 头 `PK\\x03\\x04`),
    此前既不是 PDF 也不是 HTML ⇒ 判成「HTML 正文 0 字 · 疑似登录页 / 过期签名」——
    演练 5 次失败全是这一类(603127 / 603538 / 605287 ×2 / 600760),37 次 PDF 全成功。
    """
    import zipfile
    from xml.etree import ElementTree as ET

    if not content.startswith(b"PK\x03\x04"):
        return ""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            xml = zf.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError, RuntimeError, OSError):
        # RuntimeError = 加密 docx(评审补 · 2026-10-04:原只接两类,其余漏成裸异常不走 AnnouncementBodyError)
        return ""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return ""
    paras: list[str] = []
    for p in root.iter(f"{_W_NS}p"):
        parts: list[str] = []
        for node in p.iter():
            if node.tag == f"{_W_NS}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_W_NS}tab":
                parts.append("\t")
            elif node.tag in (f"{_W_NS}br", f"{_W_NS}cr"):
                parts.append("\n")
        line = "".join(parts).strip()
        if line:
            paras.append(line)
    return "\n".join(paras)


def pdf_text(content: bytes) -> tuple[int, str]:
    """PDF 字节 → `(页数, 文本)` · 前 1KB 里没有 `%PDF` 文件头 ⇒ `ValueError`."""
    if not content or b"%PDF" not in content[:1024]:
        raise ValueError("不是 PDF(前 1KB 无 %PDF 文件头)")
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    return len(reader.pages), "\n".join((p.extract_text() or "") for p in reader.pages)


def _tidy(text: str) -> str:
    lines = [ln.rstrip() for ln in (text or "").splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _download(get: Callable[..., Any], url: str) -> bytes:
    resp = get(url, timeout=_HTTP_TIMEOUT_S)
    resp.raise_for_status()
    return bytes(resp.content)


def _default_report_query(codes: list[str], begin: str, end: str) -> list[dict[str, Any]]:
    from src.fetch.ifind_http import ths_report_query

    return ths_report_query(codes, begin, end)


def fetch_announcement_body(
    code: str,
    ann_date: str,
    *,
    title_contains: str = "",
    max_chars: int = DEFAULT_MAX_CHARS,
    report_query: ReportQuery | None = None,
    http_get: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """按 `code × 公告日` 取一份公告的 PDF 正文(iFinD `report_query` 单源 · DEC-230).

    定位:当日公告里标题含 `title_contains` 的**恰好一条** ⇒ 取它;0 条 / 多条 / iFinD 故障 ⇒ 抛错,
    并把当日标题列回去让调用方收窄 `title_contains`(DEC-008:空与错分得开)。
    """
    if not _DATE_RE.match(ann_date or ""):
        raise AnnouncementBodyError(
            _COMPONENT, _OP, f"ann_date 必须是 YYYY-MM-DD · 收到 {ann_date!r}"
        )
    if http_get is None:
        import requests

        http_get = requests.get
    rq: ReportQuery = report_query or _default_report_query
    try:
        rows = rq([normalize_to_tushare(code)], ann_date, ann_date)
    except Exception as e:  # noqa: BLE001 · iFinD 故障照实抛(不降级)
        raise AnnouncementBodyError(
            _COMPONENT, _OP, f"ifind report_query 故障 · {type(e).__name__}: {e!s:.200}"
        ) from e
    titles = [str(r.get("reportTitle") or "") for r in rows]
    hits = [r for r in rows if title_contains in str(r.get("reportTitle") or "")]
    if len(hits) != 1 or not hits[0].get("pdfURL"):
        why = (
            f"当日 {len(rows)} 条公告无标题含「{title_contains}」"
            if not hits
            else f"当日 {len(hits)} 条标题都含「{title_contains}」⇒ 定位不唯一"
            if len(hits) > 1
            else "命中的那条没有 pdfURL"
        )
        raise AnnouncementBodyError(_COMPONENT, _OP, f"{why} · 当日标题:{titles[:10]}")
    h = hits[0]
    try:
        content = _download(http_get, str(h["pdfURL"]))
    except Exception as e:  # noqa: BLE001 · 下载失败照实抛
        raise AnnouncementBodyError(
            _COMPONENT, _OP, f"ifind pdfURL 下载失败 · {type(e).__name__}: {e!s:.200}"
        ) from e
    body_format = "pdf"
    if not content:
        # 2026-10-28 哨兵:600838 交易所监管工作函 · 下载 200 但 0 字节 —— 供应商没有这份原件(交易所发函类常见),
        #   此前落进「HTML 正文 0 字 · 疑似登录页 / 过期签名」⇒ 读的人去怀疑凭据。空原件单独说清楚。
        raise AnnouncementBodyError(
            _COMPONENT,
            _OP,
            "ifind 原件下载为空(200 · 0 字节)—— 供应商没有这份公告的原件(交易所发函类常见),"
            "不是凭据 / 签名问题;可得信息只有标题 · 要正文看交易所网站原件",
        )
    try:
        pages, raw = pdf_text(content)
    except ValueError as e:
        # `#739`(2026-09-22 · 600141 投资者关系活动记录表):上交所投关记录等一整类原件是 HTML 不是 PDF,
        #   此前整类抛错 ⇒ 铁律 12「公告 / 投关」那一行的证据源对沪市投关记录结构性不可读。HTML ⇒ 剥标签取正文。
        # 2026-10-04 修复项 5:另一整类是 Word .docx(ZIP 头)⇒ 先试 docx;旧版 .doc(OLE 头)无免依赖解析 ⇒ 说清楚再抛。
        docx = docx_text(content)
        if docx:
            pages, raw, body_format = None, docx, "docx"
            text = _tidy(raw)
            return _assemble(code, ann_date, h, body_format, pages, text, max_chars)
        if content.startswith(b"\xd0\xcf\x11\xe0"):
            raise AnnouncementBodyError(
                _COMPONENT,
                _OP,
                "原件是旧版 Word .doc(OLE 二进制)· 本工具不解析(零新依赖纪律)—— 不是「公告无内容」,要看原件",
            ) from e
        html_text = html_to_text(content)
        if len(html_text) < HTML_BODY_MIN_CHARS:
            # 登录页 / 过期签名也是 HTML,但正文只有几十字 —— 那不是公告原件,照旧抛(test_pw528 钉着这一点)
            raise AnnouncementBodyError(
                _COMPONENT,
                _OP,
                f"ifind 返回的不是 PDF · HTML 正文 {len(html_text)} 字 < {HTML_BODY_MIN_CHARS}(疑似登录页 / 过期签名)· {e}",
            ) from e
        pages, raw, body_format = None, html_text, "html"
    return _assemble(code, ann_date, h, body_format, pages, _tidy(raw), max_chars)


def _assemble(
    code: str,
    ann_date: str,
    h: dict[str, Any],
    body_format: str,
    pages: int | None,
    text: str,
    max_chars: int,
) -> dict[str, Any]:
    cap = max(1000, min(int(max_chars), _MAX_CHARS_CAP))
    out: dict[str, Any] = {
        "code": code,
        "ann_date": ann_date,
        "title": h.get("reportTitle"),
        "seq": h.get("seq"),
        "published_at": h.get("ctime"),
        "source": "ifind_report_query",
        # `#739` · 'pdf' | 'html'(交易所 HTML 件剥标签取正文)| 'docx'(沪市投关记录 Word 件 · 2026-10-04)
        "body_format": body_format,
        "pages": pages,
        "chars_total": len(text),
        "truncated": len(text) > cap,
        "text": text[:cap],
    }
    if not text:
        out["note"] = "原件抽不出文字(多为扫描件)—— 不是「公告无内容」,要看原件"
    else:
        ratio = readable_ratio(text)
        out["readable_ratio"] = None if ratio is None else round(ratio, 3)
        if ratio is not None and ratio < READABLE_MIN_RATIO:
            out["garbled"] = True
            out["note"] = (
                f"原件文字层疑似乱码(可读字符仅 {ratio:.0%} · 多为扫描件或字体缺字符映射)—— "
                "下面的 text 不是公告原文,不许据此下结论;要看原件"
            )
    logger.info(
        f"announcement_body · {code} {ann_date} · ifind · {body_format} · {pages} 页 · {len(text)} 字"
    )
    return out
