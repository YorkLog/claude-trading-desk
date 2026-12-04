"""一票一源 —— 一只票属于哪条线,机器只认一次、全系统读同一份(DEC-306 · 2026-10-26用户拍板(略)).

⚠️ DEC-306 钦定(2026-10-26)· 重大变更需用户当场拍板 · 设计稿 `docs/audits/DESIGN-2026-10-26-one-stock-one-source.md`

## 为什么

用户10-26 原话:(略)。改之前系统里有六把尺子各认各的线(设计稿 §1):
主线页一票一主线 · 预裁挂簇 · 夜里派发主簇 · 白天快核主簇(还多一条挂名退路)· 同线上限线键 · 主驱动;
线的龙头又是第七把(簇里全部挂名成员里连板最高的)。10-23 数据日:600178(原因「飞行汽车」)当了人形机器人簇的龙头、
一断板连坐 58 只;002354 段位读云计算、派发看具身智能;原因对不上任何簇的票夜里可买、白天被拦。

## 认法(本模块 `home_of` · 全系统唯一)

一只票的线 = **钱推它的那条线**。证据是「市场说它为什么动」的全部落库文本,外加「它跟谁一起动」:

1. **文本证据**(近 `HOME_EVIDENCE_LOOKBACK_TD` 个数据日 · 截至数据日收盘 15:00 · `load_evidence`):
   - 档 0 · **涨停 / 炸板原因**(`limit_list_daily.reason` · 盘中 = 问财池当天原因):编辑整理的题材标签,按 `_split_reason` 拆词;
   - 档 1 · **板块异动快讯**(`cls_telegraph` · 标题「X板块 / 概念 + 拉升 / 走强 / 走弱 / 下挫 …」且本票在 `matched_codes`):
     盘中「哪个板块在动、谁在里面」的直播,原因没出之前就有(10-26 上午 开普云 10:21「数据要素概念逆势走强 开普云触及20cm涨停」);
   - 档 2 · **自家消息**(标题以本票名开头的快讯 · `company_announcement` 公告):标题里点到的线名 / 词族词(`mention_words`)·
     🔴 **只作旁证、单独不定线**(DEC-310 · 2026-10-28):与主驱动 / 更早的裁定或涨停原因首词同线 ⇒ 认;只有它 ⇒ 无线 + 待裁
     (公司名撞线名 · 交易对手「向银行申请授信」· 券商研报快讯 · 否认句「未从事固态电池」都会被查字认成线)。
   研报不进:它写的是业务敞口(和「挂名」同一类),不是这几天钱为什么推它。
   **最新的说法定线**:按场次(收盘前 = 当天 · 收盘后 = 下一场)从新到旧,取**最新一个有题材说法的场次**;
   同一场次里 档 0 → 档 1(档 2 不参与定线 · 只在定好之后当旁证 / 待裁说明挂上 · `_with_news`),每条证据的词从前往后逐词对
   当天主线页各条线(`word_match`),第一个对得上的定线。
   最新场次的说法一条线都对不上(它的来源今天不是线)⇒ 不再翻更旧的说法(旧说法已被新说法取代),直接看第 2 步。
   非题材词(业绩 / 资本运作类 · `token_kind = non_theme`)不算说法;属性词(地域 / 所有制)只在首因时定线。
   同一个词对上几条 ⇒ 词完全相同的优先 → 对上的名字更长的优先 → 概念当日涨停家数多的 → 簇码。
2. **主驱动**(`stock_main_driver_daily` · **数据日之前**最近一行 · `has_driver`):簇码 = 主驱动码 / 落在近义集 / 主驱动名按原因词同一把尺对上
   (词簇线没有板块码 —— 「工业机器人」主驱动要能归到 `reason:机器人`)。用「数据日之前」:主驱动 20:05 / 21:15 才写当天行,
   16:20 建主线页与夜里 / 次日白天各读方必须读到同一行。
3. **都没有 ⇒ 无线**(`BASIS_NONE` · 个股行情):不归任何线,任何线的派发 / 待分流都不管它(只印读数)。

「名次」不当归属依据;同波重叠不进(没落库 ⇒ 日夜复算不出同一个答案)。**一把尺子在每个读它的地方算出同一个数**:
夜里 16:20 / 20:10 / 00:01 与次日白天快核读同一份(数据日主线页 + 截至数据日 15:00 的文本 + 数据日之前的主驱动);
盘中涨停快照在这份之上只多今天的新证据(当天原因 · 今天的快讯 / 公告),新证据更强才换线(`strength` · 当日只升不跳)。

## 线的龙头

`home_leader` = 归这条线的当日真涨停票里的龙头(`market_mainline_daily.leader_of` 同一把尺:连板 → 首封 → 封单 / 流通);
挂名成员不当龙头 ⇒ 一只票只归一条线 ⇒ 天然只领一条线。

## 判据无法区分的情况(如实)

- 原因笼统(「业绩预增」)且主驱动不明 ⇒ 无线 ⇒ 派发管不到它 —— 「不知道它属于哪条线」的诚实结果。
- 原因 / 快讯用词与概念名不一致(「AI眼镜」vs「智能眼镜」)⇒ 第 1 步对不上 ⇒ 落到主驱动;别名越全越准。
- 板块异动快讯写的常是行业指数名(「机械设备板块」「电机板块」)⇒ 当天没有同名线就对不上,落到主驱动;同一场次有涨停原因时原因优先。
- 近 10 个数据日都没有说法、主驱动又不明 ⇒ 无线;只有新的说法才改它的线(「短期同源 · 不换来换去」的代价)。
- 主驱动只给持仓与当晚候选算 ⇒ 别的票走不到第 2 步。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date as date_type
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.core.logging import get_logger

logger = get_logger("fetch")
CN_TZ = ZoneInfo("Asia/Shanghai")

#: 🔴 DEC-306 判据五件(`constant_registry` `home_line.HOME_EVIDENCE_LOOKBACK_TD`)
#:   ① 定义:认线的文本证据(涨停 / 炸板原因 · 板块异动快讯 · 自家快讯 / 公告)往回看几个数据日
#:   ② 口径:`limit_list_daily` 的数据日(含数据日)· 文本证据按发布时刻截至数据日 15:00
#:   ③ 初值来源:下注窗 ≤10 个交易日(闸门 15 · DEC-289 P6)—— 「短期同源」的「短期」与兑现窗同长;非回测
#:   ④ 修正触发:周会念归属页附表「候选面未入线占比」(真候选面 · 每庭日最后一班预裁行 · 市场源 / 研究源两行 · DEC-333)的
#:      市场源那一行与「说法已过时」误归(研判场 / 庭在页上标出的错归)连续 2 周 >10% ⇒ 复审(研究源的未入线是设计内的,不进这条触发)
#:      · 2026-11-11 B3 复审(#1142):五个庭日候选面 372 行未入线 ① 没涨停原因 294 · ② 过窗 78 · ③ 窗内有原因认不出 0;扩到 20 日只多认 21 行且 3 行错归 ⇒ 不改本值
#:   ⑤ 变更日志 `constant_registry`
HOME_EVIDENCE_LOOKBACK_TD = 10
#: 文本证据截至数据日几点(北京 · 收盘)—— 夜里各读方与次日白天快核读同一份
EVIDENCE_CUTOFF = time(15, 0)
#: 快讯 / 公告还要**入库**早于数据日几点(后来回补进库的不算 ⇒ 16:20 / 20:10 / 00:01 / 次日快核读到同一份)
INGEST_CUTOFF = time(15, 30)

BASIS_RULED = "ruled"
BASIS_REASON = "reason"
BASIS_FLASH = "flash"
BASIS_NEWS = "news"
BASIS_DRIVER = "driver"
BASIS_NONE = "none"
#: 文本证据档(同一场次里越小越先认)
TIER_RULING, TIER_REASON, TIER_FLASH, TIER_NEWS = -1, 0, 1, 2
_TIER_BASIS = {
    TIER_RULING: BASIS_RULED,
    TIER_REASON: BASIS_REASON,
    TIER_FLASH: BASIS_FLASH,
    TIER_NEWS: BASIS_NEWS,
}
#: 证据强弱(越小越强):文本 = (−场次序数, 档, 第几个词);主驱动 / 无线排在一切文本之后
_DRIVER_STRENGTH = (0, 9, 0)
_NONE_STRENGTH = (1, 0, 0)

#: 主线页 `hit_codes[]` 项上的归属键(DEC-306)· 值 = 归属线的 `cluster_key`(None = 无线)· 旧行无此键
HOME_KEY = "home"
HOME_NAME_KEY = "home_name"


@dataclass(frozen=True)
class Evidence:
    """一条「它为什么动」的落库说法(纯数据)· `words` 空 ⇒ 自家消息,词按当天的线从 `text` 里找(`mention_words`)."""

    day: date_type
    tier: int
    words: tuple[str, ...] = ()
    text: str | None = None
    ts: datetime | None = None
    #: 档 −1 · 模型裁定(研判场 / 执行官 · `stock_line_ruling`):裁到的线(簇码 + 名)或「个股行情」
    ruled_key: str | None = None
    ruled_name: str | None = None
    ruled_none: bool = False
    ruled_by: str | None = None


@dataclass(frozen=True)
class Home:
    """一只票的线(全系统唯一的一份)."""

    cluster_key: str | None
    cluster_id: int | None
    cluster_name: str | None
    basis: str
    word: str | None = None
    reason_day: date_type | None = None
    strength: tuple[int, int, int] = _NONE_STRENGTH
    source: str | None = None
    #: 待裁原因(None = 确定:当场涨停原因首个题材词定的 / 有旁证 / 模型裁过)· 研判场市场主线席逐只裁待裁的票
    pending: str | None = None
    ruled_by: str | None = None

    def text(self) -> str:
        """人话一句(卡面 / 页面 / 回执用)."""
        at = f" @{self.reason_day.isoformat()}" if self.reason_day else ""
        if self.cluster_key is None:
            if self.basis == BASIS_RULED:
                return f"无线({self.ruled_by or '模型'}裁定个股行情{at} ⇒ 不归任何线管)"
            if self.basis == BASIS_NEWS:
                return f"无线(只有公告 / 快讯点到「{(self.word or '')[:20]}」{at} · 机器不认线 · 待研判场裁)"
            if self.word:
                return f"无线(最新涨停原因「{self.word}」{at} 今天不是线 ⇒ 不归任何线管)"
            return "未入线(近 10 个数据日没有对得上线的说法 · 主驱动不明 ⇒ 不归任何线管)"
        name = self.cluster_name or self.cluster_key
        if self.basis == BASIS_RULED:
            return f"归「{name}」({self.ruled_by or '模型'}裁定{at})"
        if self.basis == BASIS_REASON:
            return f"归「{name}」(涨停原因「{self.word}」{at})"
        if self.basis == BASIS_FLASH:
            return f"归「{name}」(板块异动快讯「{self.word}」{at})"
        if self.basis == BASIS_NEWS:
            return f"归「{name}」(公告 / 快讯点到「{self.word}」{at})"
        return f"归「{name}」(主驱动 {self.word})"


NONE_HOME = Home(None, None, None, BASIS_NONE)

#: 主线页成员读数(`member_readings[]`)上的归属标签键(DEC-306 · 旧行只有 DEC-264 G1 的 `assign_basis`)
MEMBER_HOME_TAG_KEY = "home_tag"
#: 裁定来源场次 → 人话
_RULER_CN = {
    "mainline_review": "研判场",
    "endgame_plan_am": "作战台上午场",
    "endgame_plan": "作战台下午场",
    "adhoc": "对话",
}
_HOW = {
    BASIS_RULED: "裁定",
    BASIS_REASON: "原因",
    BASIS_FLASH: "板块异动",
    BASIS_NEWS: "公告 / 快讯",
}


def member_tag(h: Home | None, cluster_key: Any) -> str:
    """一只票在某条线的成员格里怎么标(纯函数):归属本线(依据)/ 挂名 · 归「X」/ 挂名 · 无线;没认过 ⇒ 空串."""
    if h is None:
        return ""
    if h.cluster_key is not None and h.cluster_key == str(cluster_key or ""):
        how = (
            f"{h.ruled_by or '模型'}裁定"
            if h.basis == BASIS_RULED
            else (f"{_HOW[h.basis]}「{h.word}」" if h.basis in _HOW else f"主驱动 {h.word}")
        )
        return f"归属本线({how})"
    if h.cluster_key is None:
        return "挂名 · 无线"
    return f"挂名 · 归「{h.cluster_name or h.cluster_key}」"


# ════════════════════ 文本证据怎么读(纯函数) ════════════════════

#: 快讯标题里板块名前面的修饰(去掉再认)
_FLASH_PREFIXES = ("A港股", "A股", "港股", "早盘", "午后", "盘中", "尾盘", "今日", "盘初", "开盘")
#: 板块异动快讯标题:「<板块名>(板块|概念股|概念|题材|产业链|赛道)」后 10 字内跟一个动作词(全角标点一律转义 · 铁律 regex 全角守卫)
_FLASH_SUBJECT_RE = re.compile(
    r"^(?P<w>[^\s,.:;!?()%\u3001\uff0c\u3002\uff1a\uff1b\uff01\uff1f\uff08\uff09\u3010\u3011\u201c\u201d]{2,16}?)"
    r"(?:板块|概念股|概念|题材|产业链|赛道)"
    r"(?=.{0,10}?(?:拉升|走强|走高|异动|涨停|大涨|活跃|爆发|反弹|冲高|反复|震荡|延续|集体|逆势|表现|再度|探底|走低|走弱"
    r"|下挫|跳水|下跌|大跌|回升|上扬|调整|拉涨|涨超|跌超|领涨|领跌|强势|持续|午后|盘初|早盘|尾盘|短线))"
)
#: 自家消息标题切词的分隔(空格与常见全角 / 半角标点)
_TEXT_SPLIT_RE = re.compile(
    r"[\s,.:;!?()%\u3001\uff0c\u3002\uff1a\uff1b\uff01\uff1f\uff08\uff09\u3010\u3011\u201c\u201d\u300a\u300b]+"
)


def headline(title: Any) -> str:
    """快讯标题的主句:「【…】正文」取括号里那句;否则原标题(纯函数)."""
    t = str(title or "").strip()
    if t.startswith("\u3010") and "\u3011" in t:
        return t[1 : t.index("\u3011")].strip()
    return t


def flash_words(title: Any) -> list[str]:
    """板块异动快讯标题 → 它说的板块名(纯函数 · 不是板块异动标题 ⇒ 空)· 「A股短剧游戏板块盘初走弱」⇒ ["短剧游戏"]."""
    h = headline(title)
    changed = True
    while changed:
        changed = False
        for pre in _FLASH_PREFIXES:
            if h.startswith(pre):
                h = h[len(pre) :]
                changed = True
    m = _FLASH_SUBJECT_RE.match(h)
    if not m:
        return []
    w = m.group("w").strip()
    return [w] if len(w) >= 2 else []


def is_own_headline(title: Any, name: str | None) -> bool:
    """快讯主句以本票名开头(「上纬新材盘中涨超17% …」「林州重机:…」)⇒ 这是它自家的消息(纯函数)."""
    n = str(name or "").replace(" ", "").strip()
    return bool(n) and headline(title).replace(" ", "").startswith(n)


def mention_words(text: Any, rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """自家消息标题里**点到当天某条线**的词(纯函数 · 保序):标题按标点 / 空格切块,块里含某条线的名字 / 别名 / 词簇锚词
    (去「概念」后 ≥2 字)或某个词族的触发词 ⇒ 这块就是一个说法词,交 `word_match` 按原因词同一把尺认。"""
    from src.fetch.market_mainline_daily import REASON_TOKEN_FAMILIES, anchor_of

    names: set[str] = set()
    for r in rows:
        a = anchor_of(str(r.get("cluster_key") or ""))
        for n in [a] if a else row_names(r):
            base = str(n or "").replace("概念", "").strip()
            if len(base) >= 2:
                names.add(base)
    for trig in REASON_TOKEN_FAMILIES.values():
        names.update(t for t in trig if len(t) >= 2)
    out: list[str] = []
    for chunk in _TEXT_SPLIT_RE.split(str(text or "")):
        c = chunk.strip()
        if c and c not in out and any(n in c for n in names):
            out.append(c)
    return out


def evidence_day(ts: datetime) -> date_type:
    """一条带时刻的说法属于哪一场(纯函数):北京时间收盘(15:00)前 = 当天 · 收盘后 = 下一天(周末 / 节假日按日历日排在下一场之前)."""
    t = ts.astimezone(CN_TZ) if ts.tzinfo else ts
    return t.date() if t.time() <= EVIDENCE_CUTOFF else t.date() + timedelta(days=1)


def reason_evidence(reason: Any, day: date_type | None) -> list[Evidence]:
    """一句涨停原因 → 证据(纯函数 · 旧调用形态 `home_of(rows, "A+B", …)` 走这里)."""
    from src.fetch.market_mainline_daily import _split_reason

    words = tuple(_split_reason(reason))
    return [Evidence(day or date_type.min, TIER_REASON, words)] if words else []


def row_names(row: Mapping[str, Any]) -> list[str]:
    """一条线的**直接名字**:簇名 + 〔概念:…〕别名(只用落库字段)."""
    out: list[str] = []
    for n in [str(row.get("cluster_name") or "")] + [
        str(lab)[len("概念:") :] for lab in row.get("labels") or [] if str(lab).startswith("概念:")
    ]:
        n = n.strip()
        if n and n not in out:
            out.append(n)
    return out


#: 行标签里的读数标签(不是原因词)· 其余不带「:」与空格的标签 = 簇内 ≥2 只票共同写的题材词(`build_clusters` 补 label 段)
_READING_LABELS = frozenset({"成员原因各异", "宽概念背景", "题材线"})


def row_vocab(row: Mapping[str, Any]) -> list[str]:
    """一条线的**原因词表**:行标签里簇内 ≥2 只当日涨停票共同写的题材词(每行前 4 个 · 市场自己的话 · 已落库)。

    10-23 实证:「数据安全」行标签 = 人形机器人 / 数据要素 / 具身智能 / AI安全(理由一致 7/8)—— 002076 原因「数据要素+信息安全」
    的线就是它,而簇名「数据安全」对不上。只认与原因词**完全相同**(档 0 · 排在簇名 / 别名之后)。
    """
    from src.fetch.market_mainline_daily import token_kind

    out: list[str] = []
    for lab in row.get("labels") or []:
        t = str(lab or "").strip()
        if (
            not t
            or ":" in t
            or "\uff1a" in t
            or " " in t
            or t.startswith("⚠")
            or t in _READING_LABELS
            or token_kind(t) == "non_theme"
        ):
            continue
        if t not in out:
            out.append(t)
    return out


def merged_names(row: Mapping[str, Any]) -> list[str]:
    """一条线**并入**的概念名(标签 `并入:A/B/C…+N` · 60% 重叠去重时并进来的 · 末尾「…+N」截掉的那几个读不到)。

    第二档:同一个原因词对不上直接名字时才看它(10-23 实证:原因「AI眼镜」的票,「智能穿戴」簇并入了 AI眼镜)。
    并入的词簇写成 `reason:<词>`,原样留着(`word_match` 按词簇锚词认)。
    """
    out: list[str] = []
    for lab in row.get("labels") or []:
        t = str(lab)
        if not t.startswith("并入:"):
            continue
        for part in t[len("并入:") :].split("/"):
            part = part.split("…", 1)[0].strip()
            if part and part not in out:
                out.append(part)
    return out


def _name_score(names: list[str], w: str) -> tuple[int, int] | None:
    """一组名字里与原因词 `w` 对得上的最好一个 ⇒ (是否不完全相同, −名字长度);都对不上 ⇒ None."""
    from src.fetch.market_mainline_daily import _anchor_in

    best: tuple[int, int] | None = None
    for n in names:
        if n.startswith("reason:"):  # 并入的词簇:按锚词认(词族内任一词也算)
            a = n[len("reason:") :].split("@", 1)[0]
            if a and _anchor_in(a, [w]):
                sc = (0 if a == w else 1, -len(a))
                best = sc if best is None or sc < best else best
            continue
        base = n.replace("概念", "").strip()
        if len(base) < 2:
            continue
        if base == w:
            sc = (0, -len(base))
        elif base in w:
            sc = (1, -len(base))
        else:  # 只认「名字被原因词包含」一个方向:原因词「军工」不归「军工信息化」、「机器人」不归「人形机器人」(泛词不挂到具体线上)
            continue
        if best is None or sc < best:
            best = sc
    return best


def word_facts(word: Any, idx: int) -> tuple[str, str | None] | None:
    """一个原因词与线无关的那一半(纯函数 · W2a 回修 10):⇒ (词, 词族名 | None);这个词定不了线(空 · 非题材词 ·
    属性词不在首位)⇒ None。对每条线都一样 ⇒ `_match` / `_driver_home` 逐词算一次再逐行比,不在每一行重算
    (盘中一拍要认两千多只票 × 几十条线,`reason_family` 逐行重算占了线表构建的大头)。"""
    from src.fetch.market_mainline_daily import reason_family, token_kind

    w = str(word or "").strip()
    if not w:
        return None
    kind = token_kind(w)
    if kind == "non_theme" or (kind == "attribute" and idx != 0):
        return None
    return w, reason_family(w)


def word_match(
    row: Mapping[str, Any],
    word: str,
    idx: int,
    *,
    facts: tuple[str, str | None] | None = None,
) -> tuple[int, int, int] | None:
    """一个原因词(在原因里排第 `idx` 位)对不对得上这条线 ⇒ 平手键 (档, 是否不完全相同, −对上的名字长度);对不上 ⇒ None(纯函数).

    - 档 −1 · 词族:原因词属于一个词族(`REASON_TOKEN_FAMILIES` · 「这些词是同一条线」是系统已有的定义 · 2026-10-04
      全史 52,235 行回放定的)且这条线承载该族(`carries_family`)⇒ 先归族线 —— 否则一条机器人线按用词拆成
      人形 / 工业 / 具身 / 泛机器人四条,泛机器人那条的 2 板龙头一断就把 32 只同族票全判待分流(10-23 回放),
      而族里真正的龙头 603278 六连板没断;
    - 档 0 · 名字:词簇锚词(词族内任一词也算)/ 簇名 / 〔概念:…〕别名 等于说法词或被说法词包含;
      其后是这条线的原因词表(`row_vocab` · 簇内 ≥2 只票共同写的词)与原因词完全相同;
    - 档 1 · 并入名:并入的概念名(`merged_names`)等于原因词或被原因词包含。
    非题材词不定线;属性词(地域 / 所有制)只在首因(`idx == 0`)时定线。
    `facts` = `word_facts(word, idx)` 已算好的那一半(逐行比同一个词时传进来 · 不传就现算 · 结果相同)。
    🔴 不做「同线别的票也写了这个词」一档(2026-10-26 回放:「军工」这类排在后面的泛词在高度重叠的大簇里处处共现,
    002724 / 600303 互相把对方拉进「长安汽车概念」「智慧灯杆」—— 比无线更错)。
    """
    from src.fetch.market_mainline_daily import _anchor_in, anchor_of

    wf = facts if facts is not None else word_facts(word, idx)
    if wf is None:
        return None
    w, fam = wf
    anchor = anchor_of(str(row.get("cluster_key") or ""))
    if fam is not None and carries_family(row, fam):
        return (-1, 0 if anchor == fam else 1, 0)
    if anchor:
        if _anchor_in(anchor, [w]):
            return (0, 0 if anchor == w else 1, -len(anchor))
        if (
            len(anchor) >= 2 and anchor in w
        ):  # 与概念名同一方向:锚词被说法词包含(「AI漫剧」⊂「AI漫剧短剧」)
            return (0, 1, -len(anchor))
    else:
        sc = _name_score(row_names(row), w)
        if sc is not None:
            return (0, *sc)
    if w in row_vocab(row):
        return (0, 2, -len(w))
    sc = _name_score(merged_names(row), w)
    return (1, *sc) if sc is not None else None


def carries_family(row: Mapping[str, Any], fam: str) -> bool:
    """这条线是不是词族 `fam` 的那条线:词簇锚词就是族名 ∨ 簇名 / 别名就是族名 ∨ 并入了族名词簇 `reason:<族名>`(纯函数)."""
    from src.fetch.market_mainline_daily import anchor_of

    if anchor_of(str(row.get("cluster_key") or "")) == fam:
        return True
    if any(n.replace("概念", "").strip() == fam for n in row_names(row)):
        return True
    return any(n.split("@", 1)[0] == f"reason:{fam}" for n in merged_names(row))


def _rank_key(row: Mapping[str, Any]) -> tuple[int, str]:
    """认线平手键:概念当日涨停家数多的优先 → 簇码(**不看名次**:名次按归属家数排,而归属要先认出来 —— 看名次就成了循环;
    家数与簇码建页时与落库后一样 ⇒ 建页与各读方认出同一份)."""
    try:
        n = int(row.get("n_up") or 0)
    except (TypeError, ValueError):
        n = 0
    return -n, str(row.get("cluster_key") or "")


def rerank_by_home(
    rows: list[dict[str, Any]], homes: Mapping[str, Home], by_code: Mapping[str, Mapping[str, Any]]
) -> dict[str, int]:
    """主线页名次改按**归属涨停家数**排(就地改 `rows` 的顺序与 `rank` · 纯函数 · DEC-306)· 同数按原名次(概念家数 → 连板 → 密度)· 返 {cluster_key: 归属家数}.

    10-23 实证:机器人线归属 41 家、龙头 603278 六连板,而「机器人」这个概念自己的成员当天只涨停 3 家 ⇒ 按概念家数排第 29,
    页面只印前 12 ⇒ 真主线上不了页。名次只决定呈现顺序与前 N 行读数(成员读数 / 强候选)算给谁,不是判断。
    """
    n_home: dict[str, int] = {}
    for c, lr in by_code.items():
        h = homes.get(str(c))
        if h is not None and h.cluster_key and lr.get("limit_status") == "U":
            n_home[h.cluster_key] = n_home.get(h.cluster_key, 0) + 1
    rows.sort(
        key=lambda r: (-n_home.get(str(r.get("cluster_key") or ""), 0), int(r.get("rank") or 10**6))
    )
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    return n_home


def _home(
    row: Mapping[str, Any],
    basis: str,
    word: str | None,
    day: date_type | None,
    strength: tuple[int, int, int],
    source: str | None = None,
    pending: str | None = None,
    ruled_by: str | None = None,
) -> Home:
    cid = row.get("cluster_id")
    return Home(
        str(row.get("cluster_key")),
        int(cid) if cid is not None else None,
        str(row.get("cluster_name") or "") or None,
        basis,
        word,
        day if day and day != date_type.min else None,
        strength,
        source,
        pending,
        ruled_by,
    )


#: 🔴 DEC-307 · 题材行标签里记「这条题材包着的概念码」(主驱动按板块码认线用 · 不进认线词表:带「:」的标签 `row_vocab` 不读)
CONCEPT_CODES_LABEL = "概念码:"


def row_concept_codes(row: Mapping[str, Any]) -> list[str]:
    """一条线包着的板块码(纯函数):标签「概念码:A/B」∪ 强概念行的 `concept_code`."""
    out: list[str] = []
    cc = row.get("concept_code")
    if cc:
        out.append(str(cc))
    for lab in row.get("labels") or []:
        t = str(lab)
        if t.startswith(CONCEPT_CODES_LABEL):
            for p in t[len(CONCEPT_CODES_LABEL) :].split("/"):
                p = p.strip()
                if p and p not in out:
                    out.append(p)
    return out


def _driver_home(
    rows: Sequence[Mapping[str, Any]], driver: Mapping[str, Any] | None
) -> Home | None:
    """第 2 步 · 主驱动:簇码相同 → 近义集 → 主驱动名按说法词同一把尺(词簇线没有板块码)."""
    from src.analytics.main_driver import synonym_codes

    if not (driver and driver.get("has_driver") and driver.get("driver_code")):
        return None
    dc = str(driver["driver_code"])
    dn = str(driver.get("driver_name") or dc)
    # 🔴 DEC-307:题材行的键不是板块码 ⇒ 板块码对「这条题材包着的概念码」(`row_concept_codes`)· 旧概念行照旧对簇码
    same = [r for r in rows if dc == str(r.get("cluster_key") or "") or dc in row_concept_codes(r)]
    if not same:
        syn = synonym_codes(driver)
        same = [
            r
            for r in rows
            if str(r.get("cluster_key") or "") in syn or (set(row_concept_codes(r)) & set(syn))
        ]
    if same:
        return _home(min(same, key=_rank_key), BASIS_DRIVER, dn, None, _DRIVER_STRENGTH)
    wf = word_facts(dn, 0)
    cands = (
        [(m, _rank_key(r), r) for r in rows if (m := word_match(r, dn, 0, facts=wf)) is not None]
        if wf is not None
        else []
    )
    if cands:
        _m, _rk, r = min(cands, key=lambda x: (x[0], x[1]))
        return _home(r, BASIS_DRIVER, dn, None, _DRIVER_STRENGTH)
    return None


def _match(
    e: Evidence, rows: Sequence[Mapping[str, Any]]
) -> tuple[Mapping[str, Any], str, int, tuple[int, int, int]] | None:
    """一条说法对上了哪条线 ⇒ (行, 定线的词, 第几个词, `word_match` 平手键);对不上 ⇒ None(纯函数).

    档 −1 裁定:簇码相同的行 → 簇码变了按裁定的线名同一把尺认(跨日缝合换了 id 的同一条线)· 裁「个股行情」⇒ None。"""
    if e.tier == TIER_RULING:
        if e.ruled_none:
            return None
        row = next(
            (r for r in rows if str(r.get("cluster_key") or "") == str(e.ruled_key or "")), None
        )
        nm = str(e.ruled_name or "")
        if row is None and nm:
            wf = word_facts(nm, 0)
            cands = (
                [
                    (m, _rank_key(r), r)
                    for r in rows
                    if (m := word_match(r, nm, 0, facts=wf)) is not None
                ]
                if wf is not None
                else []
            )
            row = min(cands, key=lambda x: (x[0], x[1]))[2] if cands else None
        return (row, nm or str(e.ruled_key or ""), 0, (-2, 0, 0)) if row is not None else None
    words = list(e.words) or mention_words(e.text, rows)
    for idx, w in enumerate(words):
        wf = word_facts(w, idx)  # 与线无关的那一半逐词算一次(回修 10)
        if wf is None:
            continue
        cands = [
            (m, _rank_key(r), r) for r in rows if (m := word_match(r, w, idx, facts=wf)) is not None
        ]
        if cands:
            m, _rk, r = min(cands, key=lambda x: (x[0], x[1]))
            return r, w, idx, m
    return None


def _first_theme(words: Sequence[str]) -> int | None:
    """原因里第一个题材词的位置(非题材词跳过 · 属性词只在首位算)."""
    from src.fetch.market_mainline_daily import token_kind

    for i, w in enumerate(words):
        k = token_kind(w)
        if k == "theme" or (k == "attribute" and i == 0):
            return i
    return None


def _blocks(e: Evidence) -> bool:
    """这条说法对不上线时,挡不挡住更旧的说法:只有**涨停原因**(编辑整理的题材标签 · 市场最明确的那句)与「个股行情」裁定挡;
    板块异动快讯常写行业大名(「机械设备板块」)、自家消息点到的线不一定是来源 ⇒ 对不上就当没说,接着读更旧的。"""
    if e.tier == TIER_RULING:
        return e.ruled_none
    return e.tier == TIER_REASON and _first_theme(e.words) is not None


def _anchor_line(
    evs: Sequence[Evidence], rows: Sequence[Mapping[str, Any]], before: date_type
) -> tuple[Evidence, Mapping[str, Any], str, int] | None:
    """`before` 那场之前最近一条**强**说法定的线(纯函数 · `evs` 已按新 → 旧):模型裁到线 ·
    或涨停原因首个题材词对上线(不是只在成员原因里出现过的词)· 更早那场说得很明白不是线 / 裁了个股行情 ⇒ None(没有旧线可守)."""
    for o in evs:
        if o.day >= before:
            continue
        if o.tier == TIER_RULING:
            if o.ruled_none:
                return None
            m = _match(o, rows)
            if m is not None:
                return o, m[0], m[1], m[2]
            continue
        if o.tier == TIER_REASON:
            m = _match(o, rows)
            if m is not None and m[2] == _first_theme(o.words) and m[3][:2] != (0, 2):
                return o, m[0], m[1], m[2]
            if _blocks(o):
                return None
    return None


# rule:line.one_stock_one_source
def home_of(
    rows: Sequence[Mapping[str, Any]],
    evidence: Any,
    driver: Mapping[str, Any] | None = None,
    *,
    reason_day: date_type | None = None,
) -> Home:
    """一只票的线(纯函数 · 模块头三步)· `rows` = **同一数据日**的线 · `evidence` = 这只票的说法
    (`Evidence` 列表 · 或旧形态一句涨停原因 + `reason_day`)· `driver` = 那天之前最近一行主驱动(`stock_main_driver_daily` 行形态).

    返回的 `Home.pending` = 待裁原因(None = 确定):① 当场涨停原因首个题材词定的 ∨ 模型裁过 ∨ 有旁证(主驱动 / 更早的涨停原因
    指向同一条线)⇒ 确定;② 只有快讯、原因靠后面的词或成员共同写的词定的、同一场同档说法指向两条线、
    新说法与之前的裁定不一致、最新原因对不上线而主驱动在线上 ⇒ 待裁(研判场市场主线席逐只裁)。
    🔴 评审修(2026-10-26):同一场裁了「个股行情」先于同场其它说法生效(H1);无旁证的快讯 / 公告不把票挪出更早由涨停原因
    或裁定定下的线 —— 暂按旧线、标待裁(M2 · 一条公告不能把票带出正在派发的线);最新原因对不上线而之前裁过线 ⇒ 待裁(M10)。
    🔴 DEC-310(2026-10-28):自家消息不参与定线 —— 其余证据定了线 ⇒ 照用(自家消息同线 = 旁证;更新的自家消息点到别的线 ⇒ 待裁 · 暂按旧线);
    其余证据什么都没有 ⇒ **无线** + 待裁(`basis=news` · 点到的线写进待裁原因)。"""
    evs: list[Evidence]
    if evidence is None or isinstance(evidence, str):
        evs = reason_evidence(evidence, reason_day)
    else:
        evs = list(evidence)
    evs.sort(
        key=lambda e: (-e.day.toordinal(), e.tier, -(e.ts.timestamp() if e.ts is not None else 0.0))
    )
    drv = _driver_home(rows, driver)
    news = [
        (e, m[0], m[1]) for e in evs if e.tier == TIER_NEWS and (m := _match(e, rows)) is not None
    ]
    got = _with_news(_home_core(rows, [e for e in evs if e.tier != TIER_NEWS], drv), news)
    if got.cluster_key is None and got.pending is None and not evs:
        # 🔴 全盘复盘 12-03 · B2 ②:没有涨停 / 炸板原因、没有模型裁定、没有快讯,主驱动也对不上页上的线 ⇒ 机器初判归它的主驱动板块
        #   (不涨停的强票经板块进来 · 挂名的概念成分不作依据 · DEC-306 不变)
        bh = driver_board_home(driver, _data_day_of(rows))
        if bh is not None:
            return bh
    return got


#: B2 · 主驱动兜底归板块:回归样本至少几天(行为表 B2 边界「<20 日 ⇒ 不给兜底」· 与主驱动窗口同一个数)
DRIVER_BOARD_MIN_DAYS = 20
#: B2 · 主驱动那一行最多旧几天还给兜底(行为表 B2「超过 3 个交易日 ⇒ 不再兜底」· 按自然日 5 天近似 3 个交易日)
DRIVER_BOARD_MAX_AGE_DAYS = 5


def _data_day_of(rows: Sequence[Mapping[str, Any]]) -> date_type | None:
    ds: list[date_type] = [
        d for d in (r.get("trade_date") for r in rows) if isinstance(d, date_type)
    ]
    return max(ds) if ds else None


def driver_board_home(driver: Mapping[str, Any] | None, data_day: date_type | None) -> Home | None:
    """B2 ② 主驱动兜底归板块(纯函数)⇒ `Home(board:<主驱动板块名>, basis=driver)` · 样本不足 / 主驱动太旧 / 没有 ⇒ None(照现行无归属).

    `source` 写「main_driver@<那一行的日期>」· 沿用了前几晚的那一行 ⇒ `word` 末尾带「主驱动沿用 N 日前」。"""
    if not (driver and driver.get("has_driver") and driver.get("driver_name")):
        return None
    try:
        nd = int(driver.get("n_days") or 0)
    except (TypeError, ValueError):
        nd = 0
    if "n_days" in driver and nd < DRIVER_BOARD_MIN_DAYS:
        return None
    dd = driver.get("trade_date")
    age = (data_day - dd).days if isinstance(dd, date_type) and data_day is not None else 0
    if age > DRIVER_BOARD_MAX_AGE_DAYS:
        return None
    name = str(driver["driver_name"])
    word = name + (f" · 主驱动沿用 {age} 日前" if age > 1 else "")
    return Home(
        f"board:{name}",
        None,
        name,
        BASIS_DRIVER,
        word,
        dd if isinstance(dd, date_type) else None,
        _DRIVER_STRENGTH,
        f"main_driver@{dd}",
    )


def _home_core(rows: Sequence[Mapping[str, Any]], evs: list[Evidence], drv: Home | None) -> Home:
    """`home_of` 的定线本体(纯函数 · `evs` 已按新 → 旧排好、不含自家消息 · `drv` = 主驱动认到的线)."""
    hit: tuple[Evidence, Mapping[str, Any], str, int, tuple[int, int, int]] | None = None
    blocked: Evidence | None = None
    session: list[tuple[Evidence, Mapping[str, Any]]] = []
    i = 0
    while i < len(evs):
        day = evs[i].day
        group = [e for e in evs[i:] if e.day == day]
        i += len(group)
        rn = next((e for e in group if e.tier == TIER_RULING and e.ruled_none), None)
        if rn is not None:  # 同一场裁了「个股行情」⇒ 终态(先于同场的涨停原因 / 快讯)
            blocked = rn
            break
        for e in group:
            m = _match(e, rows)
            if m is not None:
                session.append((e, m[0]))
                if hit is None:
                    hit = (e, m[0], m[1], m[2], m[3])
        if hit is not None:
            break
        blocked = next((e for e in group if _blocks(e)), None)
        if blocked is not None:  # 最新一场的明确说法对不上线(它的来源今天不是线)⇒ 不翻更旧的说法
            break
    if hit is None:
        if blocked is not None and blocked.tier == TIER_RULING:
            return Home(
                None,
                None,
                None,
                BASIS_RULED,
                None,
                blocked.day,
                (-blocked.day.toordinal(), TIER_RULING, 0),
                blocked.text,
                None,
                blocked.ruled_by,
            )
        if blocked is not None:
            said = "+".join(blocked.words[:3])
            rule = next(
                (
                    o
                    for o in evs
                    if o.tier == TIER_RULING
                    and not o.ruled_none
                    and o.day < blocked.day
                    and _match(o, rows) is not None
                ),
                None,
            )
            clash = (
                f" · 与 {rule.day.isoformat()} 裁定「{rule.ruled_name or rule.ruled_key}」不一致"
                if rule is not None
                else ""
            )
            if drv is not None:  # 市场说的题材今天不是线,它却跟某条线一起动 ⇒ 两条证据打架
                return Home(
                    **{
                        **drv.__dict__,
                        "pending": f"最新涨停原因「{said}」对不上线 · 主驱动却在「{drv.cluster_name}」{clash}",
                    }
                )
            # 它的来源今天不是线(市场说得很明白)⇒ 无线;之前裁过线 ⇒ 待裁
            return Home(
                None,
                None,
                None,
                BASIS_NONE,
                said,
                blocked.day,
                (-blocked.day.toordinal(), TIER_REASON, 0),
                said,
                f"最新涨停原因「{said}」对不上线{clash}" if clash else None,
            )
        if drv is not None:  # 没有对得上的说法 · 跟这条线一起动(行为证据)⇒ 确定
            return drv
        return NONE_HOME  # 近 10 日没有对得上线的说法 · 主驱动不明 ⇒ 未入线
    e, row, word, idx, mkey = hit
    key = str(row.get("cluster_key") or "")
    day = e.day
    ruled_by = e.ruled_by if e.tier == TIER_RULING else None
    pending: str | None = None
    if e.tier != TIER_RULING:
        older_reason_same = any(
            o.tier == TIER_REASON
            and o.day < day
            and (m := _match(o, rows)) is not None
            and str(m[0].get("cluster_key") or "") == key
            and m[3][:2] != (0, 2)  # 也只是「成员原因里出现过」的词 ⇒ 不算旁证
            for o in evs
        )
        corroborated = (drv is not None and drv.cluster_key == key) or older_reason_same
        if e.tier in (TIER_FLASH, TIER_NEWS) and not corroborated:
            anc = _anchor_line(evs, rows, day)
            if anc is not None and str(anc[1].get("cluster_key") or "") != key:
                o, orow, oword, oidx = anc
                what = "裁定" if o.tier == TIER_RULING else "涨停原因"
                kind = "板块异动快讯" if e.tier == TIER_FLASH else "公告 / 快讯"
                return _home(
                    orow,
                    _TIER_BASIS[o.tier],
                    oword,
                    o.day,
                    (-o.day.toordinal(), o.tier, oidx),
                    o.text,
                    f"新说法({kind}「{word[:20]}」@{day.isoformat()})指向「{row.get('cluster_name')}」· "
                    f"与 {o.day.isoformat()} {what}「{orow.get('cluster_name')}」不一致 · 暂按旧线",
                    o.ruled_by if o.tier == TIER_RULING else None,
                )
        if e.tier == TIER_REASON and idx != _first_theme(e.words) and not corroborated:
            first = e.words[_first_theme(e.words) or 0] if e.words else "?"
            pending = f"原因首个题材词「{first}」对不上线 · 靠后面的「{word}」定的"
        elif mkey[:2] == (0, 2) and not corroborated:
            pending = f"「{word}」不是线名 · 只在「{row.get('cluster_name')}」成员的原因里出现过"
        elif e.tier == TIER_FLASH and not corroborated:
            pending = f"只有板块异动快讯「{word}」"
        other = sorted(
            {
                str(r.get("cluster_name") or r.get("cluster_key"))
                for o, r in session
                if str(r.get("cluster_key") or "") != key and o.tier <= e.tier and o is not e
            }
        )
        if other:
            pending = f"同一场说法指向两条线:「{row.get('cluster_name')}」/「{'」「'.join(other)}」"
        last_rule = next((o for o in evs if o.tier == TIER_RULING and o.day < day), None)
        if last_rule is not None:
            lm = _match(last_rule, rows)
            lk = str(lm[0].get("cluster_key") or "") if lm is not None else None
            if lk != key:
                was = "个股行情" if last_rule.ruled_none else (last_rule.ruled_name or lk or "?")
                pending = f"新说法与 {last_rule.day.isoformat()} 裁定「{was}」不一致"
    return _home(
        row,
        _TIER_BASIS[e.tier],
        word,
        day,
        (-day.toordinal(), e.tier, idx),
        e.text,
        pending,
        ruled_by,
    )


def _with_news(h: Home, news: Sequence[tuple[Evidence, Mapping[str, Any], str]]) -> Home:
    """DEC-310 · 把自家消息挂到其余证据定好的线上(纯函数 · `news` 新 → 旧 · (说法, 对上的线行, 对上的词)).

    ① 其余证据定了线 K:最新自家消息也指 K ⇒ 旁证、不改;指别的线且比定线那句新(主驱动定的算最旧)⇒ 加待裁「暂按旧线」;
    ② 裁了「个股行情」/ 最新原因明说不是线:自家消息更新 ⇒ 仍无线,加待裁(交研判场看是不是来了新题材);
    ③ 其余证据什么都没有 ⇒ 无线 + 待裁(点到的线写进待裁原因 · 证据强弱 = 无线档 · 盘中不会把票从上一快照的线上摘下)。"""
    if not news:
        return h
    e, row, word = news[0]
    name = str(row.get("cluster_name") or row.get("cluster_key") or "?")
    said = f"公告 / 快讯「{word[:20]}」@{e.day.isoformat()}"
    newer = h.reason_day is None or e.day > h.reason_day
    if h.cluster_key is not None:
        if str(row.get("cluster_key") or "") == h.cluster_key or not newer:
            return h
        note = f"新说法({said})指向「{name}」· 与「{h.cluster_name or h.cluster_key}」不一致 · 暂按旧线"
        return replace(h, pending=f"{h.pending} · {note}" if h.pending else note)
    if h.basis == BASIS_RULED or h.word:
        if not newer:
            return h
        was = "裁定「个股行情」" if h.basis == BASIS_RULED else f"原因「{h.word}」明说不是线"
        note = f"新说法({said})指向「{name}」· 与 {h.reason_day.isoformat() if h.reason_day else '?'} {was}不一致 · 机器不认线 · 待裁"
        return replace(h, pending=f"{h.pending} · {note}" if h.pending else note)
    return Home(
        None,
        None,
        None,
        BASIS_NEWS,
        word,
        e.day,
        _NONE_STRENGTH,
        e.text,
        f"只有自家快讯 / 公告点到「{name}」(「{word[:20]}」)· 机器不认线 · 待裁",
        None,
    )


def homes_for(
    rows: Sequence[Mapping[str, Any]],
    codes: Iterable[str],
    evidence: Mapping[str, Any],
    drivers: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Home]:
    """批量版(纯函数)· `evidence` = {码: [Evidence]}(`load_evidence`)或旧形态 {码: (原因, 那次涨停的数据日)} · 缺 ⇒ 只走主驱动 / 无线."""
    out: dict[str, Home] = {}
    for c in sorted({str(x) for x in codes if x}):
        ev = evidence.get(c)
        if isinstance(ev, tuple):
            ev = reason_evidence(ev[0], ev[1])
        out[c] = home_of(rows, ev or [], (drivers or {}).get(c))
    return out


def home_members(row: Mapping[str, Any], homes: Mapping[str, Home]) -> set[str]:
    """归这条线的票(在 `homes` 已算过的票里)."""
    ck = str(row.get("cluster_key") or "")
    return {c for c, h in homes.items() if h.cluster_key == ck}


def hit_code_list(row: Mapping[str, Any]) -> list[str]:
    """一行 `hit_codes[].code`(保序 · 兼容旧行纯码形态)."""
    out: list[str] = []
    for e in row.get("hit_codes") or []:
        c = e.get("code") if isinstance(e, dict) else e
        if c and str(c) not in out:
            out.append(str(c))
    return out


def row_codes(row: Mapping[str, Any]) -> set[str]:
    """一行里出现的全部票(`hit ∪ first ∪ second ∪ high ∪ surge ∪ 龙头` · 要给它们认线)."""
    out = set(hit_code_list(row))
    for k in ("first_boards", "second_boards", "high_boards", "surge_codes", "blowup_codes"):
        for e in row.get(k) or []:
            c = e.get("code") if isinstance(e, dict) else e
            if c:
                out.add(str(c))
    if row.get("leader_code"):
        out.add(str(row["leader_code"]))
    return out


# ════════════════════ 读库(唯一的输入口 · 建主线页与全部读方共用) ════════════════════

_SQL_WINDOW_START = """
SELECT min(trade_date) AS w FROM (
    SELECT DISTINCT trade_date FROM limit_list_daily
    WHERE trade_date <= %(d)s ORDER BY trade_date DESC LIMIT %(n)s
) x
"""

_SQL_EV_REASONS = """
SELECT code, reason, trade_date FROM limit_list_daily
WHERE code = ANY(%(codes)s) AND limit_status IN ('U', 'Z')
  AND reason IS NOT NULL AND reason <> '' AND trade_date >= %(w)s AND trade_date <= %(d)s
"""

_SQL_EV_FLASH = """
SELECT publish_ts, title, matched_codes FROM cls_telegraph
WHERE publish_ts >= %(t0)s AND publish_ts <= %(t1)s AND created_at <= %(ti)s
  AND matched_codes && %(codes)s::text[]
"""

_SQL_EV_ANN = """
SELECT code, title, coalesce(published_at, ann_date::timestamptz) AS ts FROM company_announcement
WHERE code = ANY(%(codes)s)
  AND coalesce(published_at, ann_date::timestamptz) >= %(t0)s
  AND coalesce(published_at, ann_date::timestamptz) <= %(t1)s
  AND coalesce(fetched_at, published_at) <= %(ti)s
"""

#: 模型裁定(档 −1)· 同一数据日几场都裁了 ⇒ 最后裁的那一场算(研判场在作战台之后裁 ⇒ 研判场的为准)
_SQL_EV_RULINGS = """
SELECT DISTINCT ON (trade_date, code) trade_date, code, source_task, cluster_key, cluster_name, is_none,
       evidence, created_at
FROM stock_line_ruling
WHERE code = ANY(%(codes)s) AND trade_date >= %(w)s AND trade_date <= %(d)s
ORDER BY trade_date, code, created_at DESC
"""

_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"

#: 主驱动取**数据日之前**最近一行(≤14 自然日 · 与线键第 3 条同窗)—— 见模块头第 2 步为什么不取当天
_SQL_HOME_DRIVERS = """
SELECT DISTINCT ON (code) code, has_driver, driver_code, driver_name, inputs_presence, trade_date, n_days
FROM stock_main_driver_daily
WHERE code = ANY(%(codes)s) AND trade_date < %(d)s AND trade_date >= %(d)s::date - 14
ORDER BY code, trade_date DESC
"""


def _fetch(cur: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """兼容 dict_row 游标与 psycopg 连接(连接 ⇒ 开一个 dict_row 游标)· 铁律 26 对偶条款."""
    from psycopg.rows import dict_row

    if hasattr(cur, "cursor") and not hasattr(cur, "fetchall"):
        with cur.cursor(row_factory=dict_row) as c:
            c.execute(sql, params)
            return [dict(r) for r in c.fetchall()]
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _cn_dt(d: date_type, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=CN_TZ)


@contextmanager
def _savepoint(cur: Any) -> Iterator[None]:
    """可选读包一层保存点(评审 M4):读失败只回滚这一步 —— 否则外层事务进 aborted,调用方后面的读写全失败
    (建主线页 / 庭单落库 / 裁定写口都在同一连接上)。`cur` = 游标或连接。"""
    conn = cur if hasattr(cur, "transaction") else getattr(cur, "connection", None)
    if conn is None or not hasattr(conn, "transaction"):
        yield
        return
    with conn.transaction():
        yield


def _ruling_evidence(r: Mapping[str, Any]) -> Evidence:
    ev = r.get("evidence") or []
    return Evidence(
        r["trade_date"],
        TIER_RULING,
        (),
        "; ".join(str(x) for x in ev[:2]) if isinstance(ev, list) else None,
        r.get("created_at"),
        ruled_key=r.get("cluster_key"),
        ruled_name=r.get("cluster_name"),
        ruled_none=bool(r.get("is_none")),
        ruled_by=_RULER_CN.get(str(r.get("source_task") or ""), str(r.get("source_task") or "")),
    )


def _has_ruling_table(cur: Any) -> bool:
    """裁定表在不在(迁移前先探 —— 直接查会让外层事务中止 · 10-26 回放实证)."""
    got = _fetch(cur, "SELECT to_regclass('public.stock_line_ruling') IS NOT NULL AS ok", {})
    return bool(got and got[0].get("ok"))


def load_evidence(
    cur: Any, codes: Iterable[str], d: date_type, *, until: datetime | None = None
) -> dict[str, list[Evidence]]:
    """{码: 认线说法}(纯读 · 近 `HOME_EVIDENCE_LOOKBACK_TD` 个数据日 · 截至数据日 `d` 收盘 15:00).

    `until` 给了(盘中)⇒ 快讯 / 公告 / 裁定读到 `until` 为止(`d` = 上一数据日 · 今天的涨停原因由调用方从问财池补)。
    裁定 / 快讯 / 公告 / 股票名读失败 ⇒ 那一档不认(如实 warning · 涨停原因照认 · 每档一层保存点)。"""
    cs = sorted({str(c) for c in codes if c})
    out: dict[str, list[Evidence]] = {c: [] for c in cs}
    if not cs:
        return out
    w_rows = _fetch(cur, _SQL_WINDOW_START, {"d": d, "n": HOME_EVIDENCE_LOOKBACK_TD})
    w = (w_rows[0] if w_rows else {}).get("w") or d
    for r in _fetch(cur, _SQL_EV_REASONS, {"codes": cs, "w": w, "d": d}):
        out[str(r["code"])] += reason_evidence(r["reason"], r["trade_date"])
    t0, t1 = _cn_dt(w, time(0, 0)), until or _cn_dt(d, EVIDENCE_CUTOFF)
    ti = until or _cn_dt(d, INGEST_CUTOFF)
    rd = until.astimezone(CN_TZ).date() if until is not None else d
    try:
        if _has_ruling_table(cur):
            with _savepoint(cur):
                rulings = _fetch(cur, _SQL_EV_RULINGS, {"codes": cs, "w": w, "d": rd})
            for r in rulings:
                out[str(r["code"])].append(_ruling_evidence(r))
    except Exception as e:  # noqa: BLE001 · 裁定表读不到(断连)⇒ 只按机器认(如实 warning)
        logger.warning(
            f"home_line · 归属裁定读失败(本次只按机器认线)· {type(e).__name__}: {e!s:.120}"
        )
    want = set(cs)
    try:
        with _savepoint(cur):
            names = {
                str(r["code"]): str(r["name"] or "") for r in _fetch(cur, _SQL_NAMES, {"codes": cs})
            }
            flashes = _fetch(cur, _SQL_EV_FLASH, {"t0": t0, "t1": t1, "ti": ti, "codes": cs})
            anns = _fetch(cur, _SQL_EV_ANN, {"t0": t0, "t1": t1, "ti": ti, "codes": cs})
        for r in flashes:
            ts = r["publish_ts"]
            day = evidence_day(ts)
            sector = flash_words(r["title"])
            for c in want & {str(x) for x in r.get("matched_codes") or []}:
                if sector:
                    out[c].append(
                        Evidence(day, TIER_FLASH, tuple(sector), headline(r["title"]), ts)
                    )
                elif is_own_headline(r["title"], names.get(c)):
                    out[c].append(Evidence(day, TIER_NEWS, (), headline(r["title"]), ts))
        for r in anns:
            ts = r["ts"]
            out[str(r["code"])].append(
                Evidence(evidence_day(ts), TIER_NEWS, (), str(r["title"] or ""), ts)
            )
    except Exception as e:  # noqa: BLE001 · 快讯 / 公告只是档 1 / 档 2:读不到就只按涨停原因认
        logger.warning(
            f"home_line · 快讯 / 公告读失败(本次只按涨停原因 / 主驱动认线)· {type(e).__name__}: {e!s:.120}"
        )
    return out


def load_drivers(cur: Any, codes: Iterable[str], d: date_type) -> dict[str, dict[str, Any]]:
    """{码: d 之前最近一行主驱动}(读失败 ⇒ {} · 那一步不认 · 如实 warning · 保存点)."""
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    try:
        with _savepoint(cur):
            got = _fetch(cur, _SQL_HOME_DRIVERS, {"d": d, "codes": cs})
        return {str(r["code"]): r for r in got}
    except Exception as e:  # noqa: BLE001 · 主驱动只是第 2 步:读不到就只按说法认(不阻断派发 / 主线页)
        logger.warning(
            f"home_line · 主驱动读失败(本次只按说法认线)· {type(e).__name__}: {e!s:.120}"
        )
        return {}


def line_rows(cur: Any, rows: Sequence[Mapping[str, Any]], d: date_type) -> list[Mapping[str, Any]]:
    """可归的线 = 数据日主线页的线 ∪ 当天强概念(DEC-300 · 不在页上的 · 没有龙头 ⇒ 不判派发)· 强概念读不到 ⇒ 只用页上的线.

    🔴 DEC-307 题材 = 线:强概念也换成题材键 `reason:<题材词>`(概念码不当线身份 · 码留在行的 `concept_code`);
    它的名字已是页上某条线的名字 / 别名 ⇒ 不另立(那条题材已经包着它)。"""
    out: list[Mapping[str, Any]] = list(rows)
    have = {str(r.get("cluster_key") or "") for r in rows}
    try:
        from src.fetch.board_movers import strong_concept_rows
        from src.fetch.market_theme import strip_concept, theme_key, theme_word

        with _savepoint(cur):
            strong = strong_concept_rows(cur, d)
        names: set[str] = set()
        for r in rows:
            for n in row_names(r) + merged_names(r):
                if not n.startswith("reason:"):
                    names.add(strip_concept(n))
            a = str(r.get("cluster_key") or "")
            if a.startswith("reason:"):
                names.add(a[len("reason:") :].split("@", 1)[0])
        for r in strong:
            code = str(r["cluster_key"])
            nm = str(r.get("cluster_name") or code)
            tk = theme_key(theme_word(nm))
            if code in have or tk is None or tk in have or strip_concept(nm) in names:
                continue
            out.append({**r, "cluster_key": tk, "concept_code": code, "labels": [f"并入:{nm}"]})
            have.add(tk)
    except Exception as e:  # noqa: BLE001 · 强概念只是补充的线
        logger.warning(
            f"home_line · 强概念读失败(本次只按主线页的线认)· {type(e).__name__}: {e!s:.120}"
        )
    return out


#: 认线结果的进程内记忆(评审 M9):快核 3 秒预算内每张指令卡都要认一次线(MCP 进程常驻)⇒ 同一输入只算一次。
#: 键 = (数据日, 码集, 线的签名, 涨停原因戳, 裁定戳) —— 文本说法有入库截止(冻结),主驱动取数据日之前那行(冻结);
#: 涨停池补写(19:35 重试 / 20:20 补写)与新裁定会改戳 ⇒ 自然失效;再加 `HOMES_MEMO_TTL_S` 兜底时效。
HOMES_MEMO_TTL_S = 300.0
_HOMES_MEMO: dict[tuple[Any, ...], tuple[float, dict[str, Home]]] = {}
_HOMES_MEMO_MAX = 32

_SQL_REASON_STAMP = """
SELECT count(*) AS n, md5(string_agg(code || ':' || limit_status || ':' || coalesce(reason, ''), ',' ORDER BY trade_date, code)) AS h
FROM limit_list_daily WHERE code = ANY(%(codes)s) AND trade_date >= %(w)s AND trade_date <= %(d)s
"""


def _rows_sig(rows: Sequence[Mapping[str, Any]]) -> tuple[Any, ...]:
    return tuple(
        sorted(
            (
                str(r.get("cluster_key") or ""),
                str(r.get("cluster_name") or ""),
                int(r.get("n_up") or 0),
                tuple(str(x) for x in (r.get("labels") or [])),
            )
            for r in rows
        )
    )


def _stamps(cur: Any, cs: list[str], d: date_type) -> tuple[Any, ...] | None:
    """涨停原因戳 + 裁定戳(读失败 ⇒ None = 不记忆 · 每次现算)."""
    try:
        with _savepoint(cur):
            w_rows = _fetch(cur, _SQL_WINDOW_START, {"d": d, "n": HOME_EVIDENCE_LOOKBACK_TD})
            w = (w_rows[0] if w_rows else {}).get("w") or d
            rs = _fetch(cur, _SQL_REASON_STAMP, {"codes": cs, "w": w, "d": d})
        rr = rs[0] if rs else {}
        rule: tuple[Any, ...] = ("no_table",)
        if _has_ruling_table(cur):
            with _savepoint(cur):
                got = _fetch(
                    cur,
                    "SELECT count(*) AS n, max(created_at) AS m FROM stock_line_ruling WHERE trade_date <= %(d)s",
                    {"d": d},
                )
            g = got[0] if got else {}
            rule = (int(g.get("n") or 0), str(g.get("m")))
        return (int(rr.get("n") or 0), str(rr.get("h")), *rule)
    except Exception:  # noqa: BLE001 · 戳读不到 ⇒ 不记忆
        return None


# rule:line.one_stock_one_source
def load_homes(
    cur: Any, rows: Sequence[Mapping[str, Any]], codes: Iterable[str], d: date_type
) -> dict[str, Home]:
    """读库版:数据日 `d` 的线(主线页 ∪ 强概念)+ 截至 d 收盘的说法(含模型裁定)+ d 之前的主驱动 ⇒ {码: Home}
    (建主线页与全部读方同一入口 · 同一输入进程内只算一次 · 戳变即重算)."""
    import time as _time

    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    lines = line_rows(cur, rows, d)
    st = _stamps(cur, cs, d)
    key = (d, tuple(cs), _rows_sig(lines), st) if st is not None else None
    now = _time.monotonic()
    if key is not None:
        got = _HOMES_MEMO.get(key)
        if got is not None and now - got[0] <= HOMES_MEMO_TTL_S:
            return dict(got[1])
    out = homes_for(lines, cs, load_evidence(cur, cs, d), load_drivers(cur, cs, d))
    if key is not None:
        if len(_HOMES_MEMO) >= _HOMES_MEMO_MAX:
            _HOMES_MEMO.pop(next(iter(_HOMES_MEMO)))
        _HOMES_MEMO[key] = (now, dict(out))
    return out


#: 🔴 W2a(W0-SPEC §1.2 · DEC-338):「截至某一刻」的归属 —— 页取截至那一刻已落库的最近一页(盘中 = 昨夜页)
_SQL_PAGE_DAY_ASOF = """
SELECT max(trade_date) AS d FROM market_mainline_daily
WHERE trade_date <= %(d)s AND created_at <= %(t)s
"""
#: 页行 SQL(列 = `LINE_ROW_COLUMNS` · 那个常量定义在本节之后 ⇒ 用时拼)
_SQL_PAGE_ROWS_ASOF_TMPL = (
    "SELECT trade_date, {cols} FROM market_mainline_daily "
    "WHERE trade_date = %(d)s AND created_at <= %(t)s ORDER BY rank"
)
#: 裁定按**写入时刻**卡截点(`_SQL_EV_RULINGS` 只卡数据日 ⇒ 当天 10:30 的裁定在 10:00 也读得到 · 不是截至某一刻)
_SQL_EV_RULINGS_ASOF = """
SELECT DISTINCT ON (trade_date, code) trade_date, code, source_task, cluster_key, cluster_name, is_none,
       evidence, created_at
FROM stock_line_ruling
WHERE code = ANY(%(codes)s) AND trade_date >= %(w)s AND trade_date <= %(rd)s AND created_at <= %(t)s
ORDER BY trade_date, code, created_at DESC
"""


def page_rows_asof(cur: Any, as_of: datetime) -> list[dict[str, Any]]:
    """截至 `as_of` 已落库的最近一页主线页行(纯读 · 盘中 = 昨夜页 · 收盘后当晚页落库之后 = 当天页)· 没有 ⇒ []."""
    t = as_of.replace(tzinfo=CN_TZ) if as_of.tzinfo is None else as_of.astimezone(CN_TZ)
    got = _fetch(cur, _SQL_PAGE_DAY_ASOF, {"d": t.date(), "t": t})
    d = (got[0] if got else {}).get("d")
    if d is None:
        return []
    return _fetch(cur, _SQL_PAGE_ROWS_ASOF_TMPL.format(cols=LINE_ROW_COLUMNS), {"d": d, "t": t})


# rule:line.one_stock_one_source
# rule:desk.home_line_override
def homes_asof(
    conn: Any,
    codes: Iterable[str],
    as_of: datetime,
    *,
    rows: Sequence[Mapping[str, Any]] | None = None,
    today_layer: bool = True,
) -> dict[str, Home]:
    """一票归哪条线 · 截至 `as_of` 这一刻(W2a · W0-SPEC §1.2 · 全部盘中读方的唯一入口)⇒ {码: Home}.

    = `load_homes` 同一把尺(页上的线 ∪ 强概念 · `homes_for`),只是说法读到 `as_of` 为止(`load_evidence(until=as_of)`):
    快讯 / 公告按发布与入库都 ≤ `as_of`;**裁定按写入时刻 ≤ `as_of`**(执行官当天写的裁定在那一刻之后读到新归属、之前读到旧的)。
    `rows` 不给 ⇒ 取截至 `as_of` 已落库的最近一页(`page_rows_asof`)。

    🔴 与派工单的出入(以代码为准 · 回执写明):`load_homes` 本身不收 `until`,且带进程内记忆(`_HOMES_MEMO`)——
    本函数不经它、直接组 `line_rows` + `load_evidence(until=)` + `load_drivers` + `homes_for`,不读进程缓存;
    `load_evidence` 的裁定查询只卡数据日(`_SQL_EV_RULINGS`),这里换成按写入时刻卡的那一条(`_SQL_EV_RULINGS_ASOF`)。

    🔴 W2a 回修 2(主会话 11-23:归属的唯一取法是本函数 · 成员表与线表的 `line_key` 就是它那一拍的结果):
    `today_layer=True`(缺省)⇒ 在「昨夜那份 + 读到 as_of 的说法」之上再叠**当天层**(`today_home_layer`):
    当天裁定(写入 ≤ as_of · 页上线或当天盘中临时簇都认 · 直接用裁定行的键)> 当天最近一张涨停池快照的 `cluster_of`
    (盘中原因 · 一票一源同一把尺 · 簇名 → 规范键经 `line_key.canonical_line_key`)> 昨夜那份。
    页已经是当天的(收盘后当晚页落库)⇒ 不叠当天层(页已消化了这一天)。`today_layer=False` = 只要昨夜那份(夜里线状态那一半用)。"""
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    t = as_of.replace(tzinfo=CN_TZ) if as_of.tzinfo is None else as_of.astimezone(CN_TZ)
    page = list(rows) if rows is not None else page_rows_asof(conn, t)
    if not page:
        night0 = dict.fromkeys(cs, NONE_HOME)
        if not today_layer:
            return night0
        return {**night0, **today_home_layer(conn, cs, t, rows=[]), **locked_layer(conn, cs, t)}
    d = page[0]["trade_date"]
    lines = line_rows(conn, page, d)
    ev = load_evidence(conn, cs, d, until=t)
    ev = {c: [e for e in (v or []) if e.tier != TIER_RULING] for c, v in ev.items()}
    try:
        if _has_ruling_table(conn):
            w_rows = _fetch(conn, _SQL_WINDOW_START, {"d": d, "n": HOME_EVIDENCE_LOOKBACK_TD})
            w = (w_rows[0] if w_rows else {}).get("w") or d
            with _savepoint(conn):
                rulings = _fetch(
                    conn, _SQL_EV_RULINGS_ASOF, {"codes": cs, "w": w, "rd": t.date(), "t": t}
                )
            for r in rulings:
                ev.setdefault(str(r["code"]), []).append(_ruling_evidence(r))
    except Exception as e:  # noqa: BLE001 · 裁定读不到 ⇒ 只按机器认(同 load_evidence)
        logger.warning(
            f"home_line · 截至 {t:%H:%M} 的归属裁定读失败(本次只按机器认线)· {type(e).__name__}: {e!s:.120}"
        )
    night = homes_for(lines, cs, ev, load_drivers(conn, cs, d))
    if not today_layer:
        return night
    out = night if d >= t.date() else {**night, **today_home_layer(conn, cs, t, rows=page)}
    # 🔴 DEC-341 · 包 B1 组 B3(台账 #1315):有效期内的模型归属裁定压在最上层 —— 机器当天的归属计算(更新场次的涨停原因 ·
    #    盘中涨停池快照 · 临时簇)不覆盖它;碰到重判触发只标待重判(`Home.pending`)、仍不自动换线
    return {**out, **locked_layer(conn, cs, t)}


# rule:desk.home_line_override
def _live_group_targets(conn: Any, keys: set[str], as_of: datetime) -> set[str]:
    """一批去向键里此刻还存在的簇 / 板块(簇 = 有效题材簇 · 板块 = 当天线表有它的对象行)· 读失败 ⇒ 空集(不锁)."""
    want = {k for k in keys if k.startswith(("cluster:", "board:"))}
    if not want:
        return set()
    out: set[str] = set()
    try:
        with _savepoint(conn):
            if any(k.startswith("cluster:") for k in want):
                from src.db.theme_cluster import valid_clusters

                out |= {c["cluster_key"] for c in valid_clusters(conn, as_of)} & want
            boards = sorted(k for k in want if k.startswith("board:"))
            if boards:
                rows = _fetch(
                    conn,
                    "SELECT DISTINCT line_key FROM line_tick_5min WHERE line_key = ANY(%(k)s) AND object_kind = 'board' "
                    "AND trade_date = %(d)s AND tick_ts <= %(t)s",
                    {"k": boards, "d": as_of.astimezone(CN_TZ).date(), "t": as_of},
                )
                out |= {str(r["line_key"]) for r in rows}
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 这几条不锁(如实记)
        logger.warning(f"home_line · 去向对象存在性读不到 ⇒ 不锁 · {type(e).__name__}: {e!s:.80}")
        return set()
    return out


# rule:desk.home_line_override
def locked_layer(conn: Any, codes: Iterable[str], as_of: datetime) -> dict[str, Home]:
    """有效期内的归属裁定 ⇒ {码: Home(basis=ruled)}(`line_state_ruling.effective_home_rulings` · 读失败 ⇒ {} · 不毒化外层事务)."""
    from src.db.line_state_ruling import effective_home_rulings

    try:
        with _savepoint(conn):
            got = effective_home_rulings(conn, codes, as_of)
    except Exception as e:  # noqa: BLE001 · 裁定读不到 ⇒ 按机器认(如实记日志)
        logger.warning(
            f"home_line · 有效归属裁定读失败(本次按机器认)· {type(e).__name__}: {e!s:.120}"
        )
        return {}
    out: dict[str, Home] = {}
    alive = _live_group_targets(
        conn, {str(r.get("cluster_key") or "") for r in got.values()}, as_of
    )
    for c, r in got.items():
        tk = str(r.get("cluster_key") or "")
        if tk.startswith(("cluster:", "board:")) and tk not in alive:
            continue  # 🔴 评审回修 2:去向簇已失效 / 板块当天没有对象行 ⇒ 不锁(按机器认 · 不让票挂在幽灵对象上)
        due = bool(r.get("rejudge_due"))
        out[c] = Home(
            cluster_key=None
            if r.get("is_none")
            else (str(r["cluster_key"]) if r.get("cluster_key") else None),
            cluster_id=int(r["cluster_id"]) if r.get("cluster_id") is not None else None,
            cluster_name=r.get("cluster_name"),
            basis=BASIS_RULED,
            reason_day=r.get("trade_date"),
            strength=(0, TIER_RULING, 0),
            source=f"stock_line_ruling#{r.get('id')}",
            pending=(
                f"待重判:{r.get('rejudge_trigger')}(裁定仍有效 · 不自动换线)" if due else None
            ),
            ruled_by=r.get("source_task"),
        )
    return out


#: 当天涨停池快照(`intraday_limit_watch` 落库 · created_at 是不带时区的北京时刻)
#: 回修 6:当天全部涨停池快照的簇(时间升序 · 只取认线要的三格)—— 一个盘中簇当天第一次得到的键就是它当天的键
_SQL_TODAY_LIMIT_SNAPS = """
SELECT created_at, data_layer->'snapshot'->'cluster_of' AS cluster_of,
       data_layer->'snapshot'->'assign_basis' AS assign_basis,
       data_layer->'snapshot'->'temp_clusters' AS temp_clusters, data_layer->'clusters' AS clusters
FROM intraday_analysis
WHERE task_id = 'intraday_limit_watch' AND date = %(d)s AND created_at <= %(t)s
ORDER BY created_at
"""
#: 当天的裁定(作战台 / 研判场 · 写入 ≤ as_of · 每只票取最后写的那一条)
_SQL_TODAY_RULINGS = """
SELECT DISTINCT ON (code) code, source_task, cluster_key, cluster_name, is_none, created_at
FROM stock_line_ruling
WHERE trade_date = %(d)s AND created_at <= %(t)s AND code = ANY(%(codes)s)
ORDER BY code, created_at DESC
"""


def snapshot_cluster_keys(
    snap: Mapping[str, Any] | None,
    clusters: Sequence[Mapping[str, Any]] | None,
    page_rows: Sequence[Mapping[str, Any]],
) -> dict[str, str | None]:
    """一张涨停池快照里 簇名 → 规范线键(纯函数 · `line_key.canonical_line_key` · 簇自带键优先 · 缝合用这一张里归这簇的票)."""
    from src.db.line_key import LINE_KEY_PREFIX, canonical_line_key

    name_key: dict[str, str] = {}
    for e in [*(clusters or []), *((snap or {}).get("temp_clusters") or [])]:
        if isinstance(e, Mapping) and e.get("name") and e.get("key"):
            name_key.setdefault(str(e["name"]), str(e["key"]))
    by_name: dict[str, set[str]] = {}
    for c, nm in ((snap or {}).get("cluster_of") or {}).items():
        if nm:
            by_name.setdefault(str(nm), set()).add(str(c))
    out: dict[str, str | None] = {}
    for nm, mem in by_name.items():
        raw = name_key.get(nm) or (nm if nm.startswith(LINE_KEY_PREFIX) else f"intraday:{nm}")
        out[nm] = canonical_line_key(raw, page_rows=page_rows, members=mem)
    return out


def sticky_day_keys(
    snaps: Sequence[Mapping[str, Any]], page_rows: Sequence[Mapping[str, Any]]
) -> dict[str, str | None]:
    """当天各张涨停池快照(时间升序)⇒ 簇名 → 当天的键(纯函数 · 回修 6):一个盘中簇**第一次**出现那张快照缝出来的键就是它当天的键,
    之后成员数在缝合门槛上下摆动(`stitch_score` 档 1 要共享 ≥3 只)也不再改 —— 按键做差分的读方(线事件 · 机会账 · 夜里结算)不断档。
    并线(一个已经有了自己键的盘中簇后来缝得上页上的线)当天不并:两个键并存到收盘,夜里主线页按跨日缝合再认一次。"""
    out: dict[str, str | None] = {}
    for sn in snaps:
        snap = {
            "cluster_of": sn.get("cluster_of") or {},
            "temp_clusters": sn.get("temp_clusters") or [],
        }
        clusters = sn.get("clusters") if isinstance(sn.get("clusters"), list) else []
        for nm, k in snapshot_cluster_keys(snap, clusters, page_rows).items():
            out.setdefault(nm, k)
    return out


def today_home_layer(
    conn: Any,
    codes: Iterable[str],
    as_of: datetime,
    *,
    rows: Sequence[Mapping[str, Any]],
) -> dict[str, Home]:
    """当天层(W2a 回修 2 · 只读 ≤ as_of)⇒ {码: Home}(只含当天有说法的票):当天裁定 > 当天最近一张涨停池快照 `cluster_of`.

    裁定指向当天盘中临时簇(`line_ruling.resolve_line` 许可)⇒ 照认(页上没有这条线也认 · 不经页行匹配);裁成「个股行情」⇒ 无线。
    快照 / 裁定读不到 ⇒ 那一层不叠(如实 warning · 每层一个保存点)。"""
    from src.db.line_key import canonical_line_key

    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    t = as_of.replace(tzinfo=CN_TZ) if as_of.tzinfo is None else as_of.astimezone(CN_TZ)
    d = t.date()
    page_cid = {
        str(r.get("cluster_key") or ""): r.get("cluster_id") for r in rows if r.get("cluster_key")
    }
    page_name = {
        str(r.get("cluster_key") or ""): r.get("cluster_name") for r in rows if r.get("cluster_key")
    }
    out: dict[str, Home] = {}
    want = set(cs)
    try:
        with _savepoint(conn):
            got = _fetch(conn, _SQL_TODAY_LIMIT_SNAPS, {"d": d, "t": t.replace(tzinfo=None)})
        if got:
            keys = sticky_day_keys(got, rows)  # 当天第一次得到的键(回修 6)
            last = got[-1]  # 归属看最近一张快照
            basis_of = dict(last.get("assign_basis") or {})
            for c, nm in (last.get("cluster_of") or {}).items():
                c = str(c)
                k = keys.get(str(nm)) if nm else None
                if c not in want or not k:
                    continue
                nm_s = str(nm)
                out[c] = Home(
                    k,
                    page_cid.get(k),
                    page_name.get(k)
                    or (nm_s[len("reason:") :] if nm_s.startswith("reason:") else nm_s),
                    str(basis_of.get(c) or BASIS_REASON),
                    source="limit_snapshot",
                )
    except Exception as e:  # noqa: BLE001 · 快照读不到 ⇒ 不叠这一层
        logger.warning(
            f"home_line · 当天涨停池快照读不到(不叠当天层)· {type(e).__name__}: {e!s:.120}"
        )
    try:
        if _has_ruling_table(conn):
            with _savepoint(conn):
                ruled = _fetch(conn, _SQL_TODAY_RULINGS, {"d": d, "t": t, "codes": cs})
            for r in ruled:
                c = str(r["code"])
                by = _RULER_CN.get(str(r.get("source_task") or ""), str(r.get("source_task") or ""))
                if r.get("is_none"):
                    out[c] = Home(None, None, None, BASIS_RULED, source="ruling", ruled_by=by)
                    continue
                k = canonical_line_key(r.get("cluster_key"), page_rows=rows) or str(
                    r.get("cluster_key") or ""
                )
                if not k:
                    continue
                out[c] = Home(
                    k,
                    page_cid.get(k),
                    page_name.get(k) or r.get("cluster_name") or k,
                    BASIS_RULED,
                    source="ruling",
                    ruled_by=by,
                )
    except Exception as e:  # noqa: BLE001 · 裁定读不到 ⇒ 不叠这一层
        logger.warning(f"home_line · 当天裁定读不到(不叠这一层)· {type(e).__name__}: {e!s:.120}")
    return out


#: 读方把 `load_line_members` 的结果挂回页行时用的键(行内临时键 · 不落库)· 缺 = 没算 ⇒ 读方退回名单
HOME_MEMBERS_ROW_KEY = "_home_members"
#: 认线要用的页行列(读方 SELECT 至少带上这些 + 成员列 · `word_match` / `_rank_key` / `line_rows` / `row_codes`)
LINE_ROW_COLUMNS = (
    "cluster_id, cluster_key, cluster_name, labels, n_up, rank, leader_code, "
    "hit_codes, first_boards, second_boards, high_boards, blowup_codes, surge_codes"
)


def load_line_members(
    cur: Any, rows: Sequence[Mapping[str, Any]], d: date_type
) -> dict[str, set[str]]:
    """读库版 `home_members`(评审 L4 · 读方共用):{线 cluster_key: 页上出现过的票里**归属本线**的}——
    主线页的成员名单(`hit / 首二高位板 / 炸板 / 强候选`)是「概念成员表里谁今天动了」,不是「谁归这条线」;
    同一把 `load_homes`(数据日 `d` 的线 + 截至 d 收盘的说法 + 模型裁定)认每只票的线 ⇒ 一只票最多归一行,挂名剔掉。
    `rows` = 数据日 `d` 的页行(至少带 `LINE_ROW_COLUMNS`)· 读失败抛给调用方."""
    universe: set[str] = set()
    for r in rows:
        universe |= row_codes(r)
    with _savepoint(cur):
        homes = load_homes(cur, rows, universe, d)
    return {str(r.get("cluster_key") or ""): home_members(r, homes) for r in rows}


def load_line_members_or_listed(
    cur: Any, rows: Sequence[Mapping[str, Any]], d: date_type, *, who: str = ""
) -> tuple[dict[str, set[str]], str | None]:
    """`load_line_members` · 读失败 ⇒ 退回各行名单原样(旧口径 · 挂名也算)+ 一句原因(调用方如实印 / 记 · 不静默)."""
    try:
        return load_line_members(cur, rows, d), None
    except Exception as e:  # noqa: BLE001
        why = f"归属读失败 ⇒ 按名单(挂名也算)· {type(e).__name__}: {e!s:.100}"
        logger.warning(f"{who or 'load_line_members'} · {why}")
        return {str(r.get("cluster_key") or ""): row_codes(r) for r in rows}, why


__all__ = [
    "BASIS_DRIVER",
    "BASIS_FLASH",
    "BASIS_NEWS",
    "BASIS_NONE",
    "BASIS_REASON",
    "BASIS_RULED",
    "EVIDENCE_CUTOFF",
    "HOME_EVIDENCE_LOOKBACK_TD",
    "HOMES_MEMO_TTL_S",
    "HOME_KEY",
    "INGEST_CUTOFF",
    "HOME_MEMBERS_ROW_KEY",
    "HOME_NAME_KEY",
    "LINE_ROW_COLUMNS",
    "MEMBER_HOME_TAG_KEY",
    "NONE_HOME",
    "TIER_FLASH",
    "TIER_NEWS",
    "TIER_REASON",
    "TIER_RULING",
    "Evidence",
    "Home",
    "carries_family",
    "evidence_day",
    "flash_words",
    "headline",
    "hit_code_list",
    "home_members",
    "home_of",
    "homes_asof",
    "snapshot_cluster_keys",
    "sticky_day_keys",
    "today_home_layer",
    "homes_for",
    "is_own_headline",
    "load_drivers",
    "load_evidence",
    "load_homes",
    "load_line_members",
    "load_line_members_or_listed",
    "line_rows",
    "page_rows_asof",
    "member_tag",
    "mention_words",
    "merged_names",
    "reason_evidence",
    "rerank_by_home",
    "row_codes",
    "row_names",
    "row_vocab",
    "word_match",
]
