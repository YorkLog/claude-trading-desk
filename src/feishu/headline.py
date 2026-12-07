"""终稿「首屏」契约(DEC-287 L-5 · 2026-10-13 用户拍板)—— 推送器 / 三张新卡读终稿判断句的唯一口.

🔴 契约(W1-C 三份终稿按这个写 · 字段名原文):

    ## 首屏
    首屏①:<一句判断>
    首屏②:<一句判断>
    首屏③:<一句判断>

- 节头只认 `## 首屏`(后面可跟 ` · 任意说明`);三槽键 `首屏①` / `首屏②` / `首屏③`,冒号全角半角都收;
- 槽里只写**判断与引用**,数字(价位 / 仓位 / 股数)由卡的机械骨架从 PG 印(L3 §4.1)——
  槽缺 / 节头不对 ⇒ 卡退回机械骨架,**不退回「前 6 行」**(10-13 研判场卡第一行印的是 `MR_STATUS: DONE …`)。
- 庭终稿段 A 的账户回撤格(L-8)用一行 `PORTFOLIO_LINE: <从高点跌 x% · 总仓 y% · 建议降不降 / 减哪只 / 为什么>`
  ⇒ 「今日作战面」首屏「要你先定的事」读它(键名大小写不敏感 · 前面可有 `- ` / `**`)。
- 研判场终稿每线最强票一行 `STRONGEST_PICK: <主体> · <6 位码 name> · <一句依据>`(DEC-287 C-4 · 每线 1~2 行)
  ⇒ `parse_strongest_picks` 机器读(W1-E E.6):`record_battle_plan` 收尾核「最强票既不在清单、当晚也无裁决」只提示不拒;
  行里找不到 6 位码的那一行读不出来、跳过(不猜)。
  🔴 **DEC-330 B1(2026-11-06 · 用户(略))起主体分三类**(`strongest_pick_kind` 认 · 返回体带 `pick_kind` / `cluster_id`):
  `main:<簇 id>[ <线名>]` = 明日主攻线的最强票 · `line:<簇 id>[ <线名>]` = 线席(市场主线席按线拆)的最强票 ·
  `<direction_key>` = 研究方向席的最强票(照印 · 照结算 · 庭自己挑);旧写法 `market_mainline:<名>` / `mainline_<簇号>_<名>` 认作 `line`。
  庭必答 / 清单默认首位 / 双挂面只认线级两类(`LINE_PICK_KINDS`);同一只票两类都写了 ⇒ `parse_strongest_picks` 留级别高的那一行
  (main > line > 研究方向),机器账与研究视图读 `parse_strongest_pick_rows`(每个「主体 × 码」一行 · 研究方向那一行照结算)。
- 研判场普通位对本链 key_stocks 里的持仓各落一行 `HOLDING_NOTE: <direction_key> · <6 位码 name> · <一句:本链今夜结论对这只仓意味着什么>`
  (2026-10-18 · `docs/audits/DESIGN-2026-10-18-research-to-trade.md` §6 A · 格式同上)⇒ `parse_holding_notes` 机器读:
  证据包「持仓 × 研究链」页摆到持仓旁边、庭段 A 逐仓答「研究链:一致 / 冲突」(`holdings_scripts[].research_view`)。

另:摘要器的结论节头扩成同时认 `## 结论` 与 `## 一 · 结论`(研判场 / 哨兵 / 两场作战台的现行写法)·
机器标记行(`SEG_STATUS:` / `MR_STATUS:` / pusher marker / H1)永不进卡面。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any

#: 首屏节头
HEADLINE_HEADER_RE = re.compile(r"^##\s*首屏(?:\s*[··\-—|].*)?\s*$")
#: 三槽
HEADLINE_SLOT_RE = re.compile(
    r"^\s*(?:[-*]\s*|\d{1,3}[.)、]\s*)?\**\s*首屏\s*([①②③])\s*\**\s*[:：]\s*(.+?)\s*$"
)
SLOT_KEYS: tuple[str, str, str] = ("①", "②", "③")
#: 段 A 账户回撤格
PORTFOLIO_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s*)?\**\s*portfolio_line\s*\**\s*[:：]\s*\**\s*(.+?)\s*$", re.IGNORECASE
)
#: 研判场每线最强票(DEC-287 C-4 · W1-E E.6 机器读方)
STRONGEST_PICK_RE = re.compile(
    r"^\s*(?:[-*]\s*)?\**\s*strongest_pick\s*\**\s*[:：]\s*\**\s*(.+?)\s*$", re.IGNORECASE
)
#: 🔴 最强票三类(DEC-330 B1 · 2026-11-06):行首段(主体)认类 —— 研究方向席最强票没有日尺度选股力
#:   (`research_call_ledger` 10-13 ~ 11-05:对同链同伴 5 日超额 −0.82pp · n 163 · 跑赢 48% · AUDIT-2026-11-06 发现 3;
#:   线级最强票按判断当晚收盘价算次日超额 +4.29pp,按买得到的次日开盘价买 n 40 次日 −0.10pp、持有窗 −1.07pp ·
#:   另 N 笔开盘一字买不到 · 现查 @2026-11-12 —— 看对不等于买得到)⇒ 庭必答 / 清单默认首位 / 双挂面只给线级两类
PICK_KIND_MAIN = "main"
PICK_KIND_LINE = "line"
PICK_KIND_RESEARCH = "research"
#: 线级最强票(庭侧读口按它过滤必答面与默认首位)
LINE_PICK_KINDS: tuple[str, str] = (PICK_KIND_MAIN, PICK_KIND_LINE)
#: 同码两类都写了时留哪一行(小 = 优先)
_PICK_KIND_RANK = {PICK_KIND_MAIN: 0, PICK_KIND_LINE: 1, PICK_KIND_RESEARCH: 2}
#: 合入评审第二轮 M1:行首 `main:` / `line:` 即认线级 —— 后面写的是线名而不是簇号(`main:光伏`)也照认,簇号可选
#:   (原正则要求数字 ⇒ LLM 一写线名就静默降成研究席、线级最强票整批掉出必答面而不报错)
#:   簇号后面紧跟字母 / 汉字(「5G通信」)不是簇号 ⇒ 不吃(复评 LOW)
_PICK_SUBJECT_RE = re.compile(
    r"^\s*(main|line)\s*[:：]\s*(?:#?(\d+)(?![0-9A-Za-z一-鿿]))?", re.IGNORECASE
)
#: 旧写法(10-13 ~ 11-05 市场主线席):`market_mainline:<名>` / `mainline_<簇号>_<名>`
_PICK_LEGACY_LINE_RE = re.compile(
    r"^\s*(?:market_mainline\s*[:：]|mainline_(\d+)(?:_|\s|$))", re.IGNORECASE
)
_PICK_CID_RE = re.compile(r"#(\d+)")
#: 研判场普通位持仓提示(2026-10-18 · 研究 → 持仓接缝 · 同 STRONGEST_PICK 格式)
HOLDING_NOTE_RE = re.compile(
    r"^\s*(?:[-*]\s*)?\**\s*holding_note\s*\**\s*[:：]\s*\**\s*(.+?)\s*$", re.IGNORECASE
)
#: 研究层可结算预判(2026-10-18 · 研究预判机器账 · `research_call_ledger`)
PREDICT_RE = re.compile(
    r"^\s*(?:[-*]\s*)?[`*]*\s*predict\s*\**\s*[:：]\s*\**\s*(.+?)[`\s]*$", re.IGNORECASE
)
#: 预判窗口上限(交易日 · 与表约束 ck_research_call_window 同值)
PREDICT_WINDOW_MAX = 20
_STRONGEST_SEP_RE = re.compile(r"\s*[··•|]\s*")
_CODE6_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_NAME_TRIM_RE = re.compile(r"^[\s·:：\-—()\uff08\uff09]+|[\s·:：\-—()\uff08\uff09]+$")
#: 结论节头:`## 结论` / `## 一 · 结论` / `## 一、结论` / `## 1. 结论`
CONCLUSION_HEADER_RE = re.compile(
    r"^##\s*(?:[一二三四五六七八九十\d]+\s*[··.、\-—]\s*)?(?:结论|总结|摘要|TL;DR|Conclusion|Summary)\b",
    re.IGNORECASE,
)
#: 机器标记行(永不进卡面)
MACHINE_LINE_RE = re.compile(
    r"^\s*(?:<!--|SEG_STATUS\s*:|MR_STATUS\s*:|COURT_STATUS\s*:|[A-Z_]{3,}_STATUS\s*:|# )"
)

# ── 节头读法(#1472 续 · 2026-12-06)──────────────────────────────────────────
# 终稿节头常见变体:`## 🔴 结论` · `### 结论` · `## **结论**` · `## ① 要修清单` · `## 一 · 结论` · `## 3.1 记分卡`
# 原各处只认 `## 名` 一种写法 ⇒ 网页印「本场终稿没有写这一段」、卡退兜底。统一在这里去掉
# 粗体记号 · 前缀表情 / 符号 · 前缀序号,再按名字比;「一分钟看懂」「三本账」这类名字开头的数字字不当序号吃掉。
_HEADING_RE = re.compile(r"^(#{1,6})(?:\s+|(?=[^\s#0-9A-Za-z]))(.*?)\s*#*\s*$")
_ORD_LEAD_RE = re.compile(
    r"^(?:[一二三四五六七八九十]{1,3}(?:\s*[·、.．:：\-—)）]\s*|\s+)"
    r"|\d{1,2}\s*[·、.．)）]\s*(?!\d)"
    r"|\d{1,2}(?:\.\d{1,2})+\s+"
    r"|[①-⑳]\s*)"
)


def _is_lead_mark(c: str) -> bool:
    """节头名字前面可以去掉的字符:表情 / 符号(含变体选择符)/ 空白 / 分隔点 —— 引号括号删除线不动."""
    return unicodedata.category(c) in ("So", "Cf", "Mn", "Zs") or c in " \t·•|-—:："


def heading_parts(line: str) -> tuple[int, str] | None:
    """markdown 节头 ⇒ (级别, 去粗体 / 前缀符号 / 前缀序号后的名字) · 不是节头 ⇒ None."""
    m = _HEADING_RE.match(str(line or "").strip())
    if not m:
        return None
    t = re.sub(r"\*\*|__", "", m.group(2)).strip()
    for _ in range(4):
        k = 0
        while k < len(t) and _is_lead_mark(t[k]):
            k += 1
        t2 = _ORD_LEAD_RE.sub("", t[k:], count=1).lstrip()
        if t2 == t:
            break
        t = t2
    return len(m.group(1)), t


def name_hits(title: str, names: Sequence[str]) -> bool:
    """节名以 `names` 之一开头(也认 `1 结论` 这种只隔空格的数字序号 —— 只在比名字时去,节名本身不动)."""
    bare = re.sub(r"^\d{1,2}\s+", "", title)
    return any(title.startswith(n) or bare.startswith(n) for n in names)


def heading_named(line: str, *names: str, max_level: int = 3) -> int | None:
    """这一行是不是以 `names` 之一开头的节头(级别 ≤ max_level)⇒ 级别 · 否则 None."""
    hp = heading_parts(line)
    if hp and hp[0] <= max_level and name_hits(hp[1], names):
        return hp[0]
    return None


def section_ends(line: str, level: int) -> bool:
    """节内遇到同级或更高级的节头 ⇒ 这一节结束."""
    hp = heading_parts(line)
    return bool(hp and hp[0] <= level)


def parse_headline(md: str) -> dict[str, str]:
    """终稿 → `{①: 句, ②: 句, ③: 句}`(只收 `## 首屏` 节内的槽 · 缺槽不补)· 没有该节 ⇒ {}."""
    out: dict[str, str] = {}
    level: int | None = None
    for raw in str(md or "").splitlines():
        line = raw.rstrip()
        if level is None:
            level = heading_named(line, "首屏")
            continue
        if section_ends(line, level):
            break
        m = HEADLINE_SLOT_RE.match(line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2).strip()
    return out


def parse_portfolio_line(md: str) -> str | None:
    """庭终稿里第一行 `PORTFOLIO_LINE: …`(段 A 账户回撤格)· 没有 ⇒ None."""
    for raw in str(md or "").splitlines():
        m = PORTFOLIO_LINE_RE.match(raw)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return None


def _split_keyed_code_line(body: str) -> dict[str, str] | None:
    """`<direction_key> · <6 位码 name> · <其余>` → {direction_key, code, name, basis} · 找不到 6 位码 ⇒ None(不猜)."""
    parts = [p.strip() for p in _STRONGEST_SEP_RE.split(body.strip()) if p.strip()]
    if not parts:
        return None
    direction_key = parts[0]
    rest = parts[1:]
    tail = " · ".join(rest) if rest else ""
    cm = _CODE6_RE.search(tail) if rest else _CODE6_RE.search(direction_key)
    if not cm:
        return None
    code = cm.group(1)
    name = ""
    basis = ""
    if rest:
        # 码所在的那一段 = 「<码> <name>」;其后各段 = 依据
        idx = next((i for i, p in enumerate(rest) if code in p), 0)
        name = _NAME_TRIM_RE.sub("", _CODE6_RE.sub("", rest[idx]))
        basis = " · ".join(rest[idx + 1 :]).strip()
    return {"direction_key": direction_key, "code": code, "name": name, "basis": basis}


def parse_holding_notes(md: str) -> list[dict[str, str]]:
    """研判场终稿 / 分链文件里全部 `HOLDING_NOTE: <direction_key> · <6 位码 name> · <一句>` 行 → [{direction_key, code, name, note}].

    同 (方向, 码) 只留第一行(分链文件与终稿「持仓提示」块各一行是契约);找不到 6 位码 ⇒ 跳过(不猜)。
    """
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for raw in str(md or "").splitlines():
        m = HOLDING_NOTE_RE.match(raw)
        if not m:
            continue
        got = _split_keyed_code_line(m.group(1))
        if got is None or (got["direction_key"], got["code"]) in seen:
            continue
        seen.add((got["direction_key"], got["code"]))
        out.append(
            {
                "direction_key": got["direction_key"],
                "code": got["code"],
                "name": got["name"],
                "note": got["basis"],
            }
        )
    return out


def parse_predicts(md: str) -> list[dict[str, Any]]:
    """`PREDICT: <主体标签> · <码[,码…]> · <up | down | beat:<码[,码…]> | beat:all_a> · <N 交易日> · <一句依据>` → 可结算预判.

    返回 [{subject, codes, direction, bench_codes(None = 全 A 中位), window_td, basis}];码 = 该段里全部 6 位码(可带名字);
    方向不认 / 窗口不在 1~`PREDICT_WINDOW_MAX` / 无码 / beat 指定篮子却无码 ⇒ 该行跳过(不猜)· 完全相同的一行只留一次。
    """
    out: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in str(md or "").splitlines():
        m = PREDICT_RE.match(raw)
        if not m:
            continue
        parts = [p.strip() for p in _STRONGEST_SEP_RE.split(m.group(1).strip()) if p.strip()]
        if len(parts) < 4:
            continue
        subject = parts[0]
        codes = _CODE6_RE.findall(parts[1])
        dir_raw = parts[2].strip()
        low = dir_raw.lower()
        bench: list[str] | None = None
        if low.startswith("up"):
            direction = "up"
        elif low.startswith("down"):
            direction = "down"
        elif low.startswith("beat"):
            direction = "beat"
            tail = re.split(r"[:：]", dir_raw, maxsplit=1)
            target = tail[1].strip() if len(tail) > 1 else ""
            if target.lower() not in ("", "all_a"):
                bench = _CODE6_RE.findall(target)
                if not bench:
                    continue
        else:
            continue
        wm = re.search(r"\d+", parts[3])
        window = int(wm.group(0)) if wm else 0
        if not codes or not (1 <= window <= PREDICT_WINDOW_MAX):
            continue
        key = (subject, tuple(codes), direction, tuple(bench or ()), window)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "subject": subject,
                "codes": codes,
                "direction": direction,
                "bench_codes": bench,
                "window_td": window,
                "basis": " · ".join(parts[4:]).strip(),
            }
        )
    return out


# rule:mainline.strongest_pick_kinds
def strongest_pick_kind(subject: str) -> tuple[str, int | None]:
    """`STRONGEST_PICK` 行首段(主体)→ (类, 簇 id) · 纯函数(DEC-330 B1).

    `main:<簇 id>` ⇒ ('main', id) · `line:<簇 id>` ⇒ ('line', id) · 旧写法 `mainline_<簇号>_<名>` ⇒ ('line', 簇号) ·
    `market_mainline:<名>` ⇒ ('line', 名里第一个 `#号` 或 None) · 其余(`direction_key`)⇒ ('research', None)。
    """
    s = str(subject or "")
    m = _PICK_SUBJECT_RE.match(s)
    if m:
        if m.group(2):
            return m.group(1).lower(), int(m.group(2))
        cm = _PICK_CID_RE.search(s)
        return m.group(1).lower(), (int(cm.group(1)) if cm else None)
    lm = _PICK_LEGACY_LINE_RE.match(s)
    if lm:
        if lm.group(1):
            return PICK_KIND_LINE, int(lm.group(1))
        cm = _PICK_CID_RE.search(s)
        return PICK_KIND_LINE, (int(cm.group(1)) if cm else None)
    return PICK_KIND_RESEARCH, None


def _strongest_rows(md: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in str(md or "").splitlines():
        m = STRONGEST_PICK_RE.match(raw)
        if not m:
            continue
        got: dict[str, Any] | None = _split_keyed_code_line(m.group(1))
        if got is None:
            continue
        kind, cid = strongest_pick_kind(got["direction_key"])
        out.append({**got, "pick_kind": kind, "cluster_id": cid})
    return out


def parse_strongest_pick_rows(md: str) -> list[dict[str, Any]]:
    """全部 `STRONGEST_PICK` 行,每个(主体 × 码)一行 → [{direction_key, code, name, basis, pick_kind, cluster_id}].

    机器账(`research_call_ledger`)与研究视图读它:同一只票既是研究方向席最强票、又是线席 / 主攻线最强票时两行都留
    (研究方向那一行照对同链结算 · DEC-330 B1「照结算」);完全相同的(主体, 码)只留第一行。
    """
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for r in _strongest_rows(md):
        k = (str(r["direction_key"]), str(r["code"]))
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def parse_strongest_picks(md: str) -> list[dict[str, Any]]:
    """研判场终稿里全部 `STRONGEST_PICK: <主体> · <6 位码 name> · <依据>` 行 → 每码一行
    [{direction_key, code, name, basis, pick_kind, cluster_id}](`direction_key` = 行首段原文 · 线级为 `main:` / `line:` 主体).

    分隔符认 `·` / `•` / `|`;6 位码取第一段之后出现的第一个;同码只留一行(分链文件与终稿「最强票」块各一行是契约)——
    🔴 DEC-330 B1:同码两类都写了 ⇒ 留级别高的那一行(main > line > 研究方向 · 位置按首次出现);找不到 6 位码 ⇒ 该行跳过(不猜)。
    庭必答 / 清单默认首位按 `pick_kind in LINE_PICK_KINDS` 过滤(研究方向席最强票照印 · 照结算 · 庭自己挑)。
    """
    out: list[dict[str, Any]] = []
    at: dict[str, int] = {}
    for r in _strongest_rows(md):
        code = str(r["code"])
        if code not in at:
            at[code] = len(out)
            out.append(r)
        elif _PICK_KIND_RANK[r["pick_kind"]] < _PICK_KIND_RANK[out[at[code]]["pick_kind"]]:
            out[at[code]] = r
    return out


def is_machine_line(line: str) -> bool:
    return bool(MACHINE_LINE_RE.match(str(line or "")))


_CONCLUSION_NAME_RE = re.compile(r"^(?:结论|总结|摘要|TL;DR|Conclusion|Summary)\b", re.IGNORECASE)


def is_conclusion_header(line: str) -> bool:
    """`## 结论` 及其变体(序号 · 前缀表情 · 粗体 · `#` / `###` 级 · #1472 续)."""
    s = str(line or "").strip()
    if CONCLUSION_HEADER_RE.match(s):
        return True
    hp = heading_parts(s)
    return bool(hp and hp[0] <= 3 and _CONCLUSION_NAME_RE.match(re.sub(r"^\d{1,2}\s+", "", hp[1])))


__all__ = [
    "CONCLUSION_HEADER_RE",
    "HEADLINE_HEADER_RE",
    "HEADLINE_SLOT_RE",
    "PORTFOLIO_LINE_RE",
    "SLOT_KEYS",
    "HOLDING_NOTE_RE",
    "LINE_PICK_KINDS",
    "PICK_KIND_LINE",
    "PICK_KIND_MAIN",
    "PICK_KIND_RESEARCH",
    "PREDICT_RE",
    "PREDICT_WINDOW_MAX",
    "STRONGEST_PICK_RE",
    "is_conclusion_header",
    "is_machine_line",
    "parse_headline",
    "parse_holding_notes",
    "parse_predicts",
    "parse_portfolio_line",
    "parse_strongest_pick_rows",
    "parse_strongest_picks",
    "strongest_pick_kind",
]
