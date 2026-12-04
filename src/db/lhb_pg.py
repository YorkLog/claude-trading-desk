"""DEC-117 阶段B 域① · 龙虎榜 raw feed 读取(写方 = `src/fetch/tushare_lhb.py` · tushare top_list / top_inst · 2026-11-06 起;
2026-06-05 ~ 11-06 的历史行是问财写的 · `source_vendor` 区分)

龙虎榜个股净额(每股净买入 + 买卖额 + 上榜原因)+ 营业部席位明细(席位级买/卖/净买 · 含 side)。
**raw feed · 与策展 actions(trader_id UUID 画像)干净分离**(exalter 自由串)。
喂 lhb_eod_decode / endgame_strategy / r4 Agent C / skill-11/26/65/66 席位追踪。

单位:amount/l_buy/l_sell/net_amount/buy/sell/net_buy = 元(真测精确对账 daily_quotes · 守恒)。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.db.pool import db_session

# ════════════════════ 席位行去重 + 身份分类(纯函数 · 2026-10-08 检查优化官)════════════════════
# 🔴 同一席位同日**既在买入前五又在卖出前五** ⇒ `lhb_inst` 存两行(side=buy / sell)、买额 / 卖额 / 净额一模一样
#    (09-30 一天 144 个席位;000560 机构专用 实 +3,511 万,逐行相加成 +7,126 万)⇒ 求和前必须先去重。
#    「机构专用」同名多席是不同机构,金额不同 ⇒ 去重键带上买额 / 卖额,不会把两家机构并成一家。
# 🔴 游资身份两家派系表叠加(iFinD `hot_money_detail` 09-30 认 23 只 · tushare `hot_money_detail_ts` 认 66 只),
#    两家表里都混着**不是游资**的派系名:境外机构(iFinD 最多的一个 · 906 行)/ 量化基金 · 量化打板 / 机构专用 /
#    沪深股通专用 —— 它们不许算进「游资」(C8「卖方游资 ∧ 接盘度升 ⇒ 买腿拒收」读的就是这一格)。
_SEAT_SUFFIX_RE = re.compile(r"股份有限公司|有限责任公司|有限公司")
_SEAT_TAIL_RE = re.compile(r"(证券)?营业部$")
INST_SEAT = "机构专用"
HK_SEAT_RE = re.compile(r"沪股通|深股通")
HM_FOREIGN = frozenset({"境外机构"})
HM_QUANT = frozenset({"量化基金", "量化打板", "量化抢筹"})
HM_NOT_HOT = frozenset({"机构专用", "深股通专用", "沪股通专用"})
#: 🔴 2026-10-08(L2 回测同批):tushare「T王」= 东方财富拉萨各营业部(散户大本营),不是游资 —— 回测把它单列为散户对照
#:   (拉萨散户净卖 vs 净买 D+5 +1.12pp,方向与游资相反);两家叠加后它曾被算进游资(D0 游资出口 09-30 有 6 只是它)。
HM_RETAIL = frozenset({"T王"})
#: 非游资派系名(SQL `NOT IN (...)` 用 · 与上面三个集合同源)
HM_NON_HOT_SQL = ", ".join(f"'{n}'" for n in sorted(HM_FOREIGN | HM_QUANT | HM_NOT_HOT | HM_RETAIL))


#: 全角括号 → 半角(`seat_key` / `seat_sql` 同一张表)。🔴 2026-11-06 龙虎榜换 tushare 时同日对照查出:同一营业部两家写法不同 ——
#:   问财「高盛（中国）证券有限责任公司…」全角、tushare「高盛(中国)证券有限责任公司…」半角(11-05 / 11-06 各 34 行席位只差这一处);
#:   问财自己也混用(「中信证券(山东)」「中信证券（山东）」两写都有 · `seats` 表因此已有成对的重复席位),
#:   tushare 派系表认 高盛 / 摩根 用半角 ⇒ 不折叠的话,换源后这两家量化通道认不出、游资库 `actions` 给它们另建新席位。
_PAREN_FOLD = str.maketrans({"（": "(", "）": ")"})


def seat_sql(col: str) -> str:
    """营业部名列的 SQL 归一式(与 `seat_key` 同式:全角括号折半角 · 去空白 · 剥公司后缀 · 剥尾部「(证券)营业部」)."""
    return (
        f"regexp_replace(regexp_replace(regexp_replace(translate({col}, '（）', '()'), '[[:space:]]+', '', 'g'), "
        "'股份有限公司|有限责任公司|有限公司', '', 'g'), '(证券)?营业部$', '')"
    )


#: 派系表 `hm_orgs` 的 SQL 归一式(缺营业部退派系名)
HM_SEAT_SQL = seat_sql("COALESCE(hm_orgs, hm_name)")

HM_ROUND_TRIP_MIN_RATIO = 0.3
THREE_DAY_REASON = "连续三个交易日"


def hm_round_trip(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """游资双向命中(纯函数)· rows = 同一票最近上榜日的 `lhb_inst` 席位行(带 `hm_name`:两家派系表按归一席位名认出的派系).

    只认派系名判为游资的席位(`seat_identity(None, hm_name) == 'hotmoney'` · 不用问财 `dept_type`:回测里它与派系口径
    方向一致率只有 0.45);同席同额两行先去重。返 [{hm_name, buy, sell, three_day}](按大边降序)。
    """
    out: list[dict[str, Any]] = []
    for r in dedupe_seat_rows(rows):
        name = str(r.get("hm_name") or "")
        if (
            not name or seat_identity(None, name) != "hotmoney"
        ):  # rule:data.lhb_seat_identity_by_faction
            continue
        try:
            b, s_ = float(r.get("buy") or 0), float(r.get("sell") or 0)
        except (TypeError, ValueError):
            continue
        big, small = max(b, s_), min(b, s_)
        if big > 0 and small >= HM_ROUND_TRIP_MIN_RATIO * big:
            out.append(
                {
                    "hm_name": name,
                    "buy": b,
                    "sell": s_,
                    "three_day": THREE_DAY_REASON in str(r.get("reason") or ""),
                }
            )
    return sorted(out, key=lambda x: -max(x["buy"], x["sell"]))


def seat_key(name: Any) -> str:
    """营业部名归一:去空格 + 剥公司后缀 + 剥尾部「(证券)营业部」.

    iFinD `lhb_inst.exalter` / `hot_money_detail.hm_orgs` 是全称(「中信建投证券股份有限公司北京朝外大街证券营业部」),
    tushare `hot_money_detail_ts.hm_orgs` 是简称(「中信建投证券北京朝外大街」)—— 归一后两边对得上
    (09-24~30 实测:tushare 997 行 912 行对上 lhb_inst · iFinD 110 / 110)。
    全角括号先折半角(`_PAREN_FOLD` · 2026-11-06 · 两家同一营业部括号写法不同)。
    """
    t = re.sub(r"\s+", "", str(name or "").translate(_PAREN_FOLD))
    return _SEAT_TAIL_RE.sub("", _SEAT_SUFFIX_RE.sub("", t))


def dedupe_seat_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """`lhb_inst` 行去重:(code, trade_date, 席位, 买额, 卖额) 相同 = 同一席位在买卖两张榜上各出现一次,只留一行(先到先留)."""
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for r in rows:
        k = (
            r.get("code"),
            r.get("trade_date"),
            seat_key(r.get("exalter")),
            _ser(r.get("buy")),
            _ser(r.get("sell")),
        )
        if k in seen:
            continue
        seen.add(k)
        out.append(dict(r))
    return out


def merge_seat_amounts(rows: Iterable[tuple[str, float, float]]) -> list[dict[str, Any]]:
    """单票单日席位 (名, 买, 卖) → `actions` 行(纯函数 · 问财写入与 `lhb_inst` 历史重建同一份 ·用户2026-10-30).

    - 普通席位:同名只一家,买卖两榜金额相同 ⇒ 取大、不相加(与旧 `seats_for_actions` 同)。
    - 🔴「机构专用」同名多家是**不同机构**(现查近 30 日 820 个票日里 586 个多家 · 最多 8 家),`actions` 主键
      `(trade_date, stock_code, seat_id)` 一席一行 ⇒ 按 (买, 卖) 去重后金额降序编号:`机构专用` · `机构专用#2` · `机构专用#3`;
      排序确定 ⇒ 重跑幂等。并成一行(旧写法取 max)会把 8 家机构记成 1 家,稀释度与当日净额全错。
    """
    plain: dict[str, dict[str, float]] = {}
    inst: set[tuple[float, float]] = set()
    for name, buy, sell in rows:
        if name == INST_SEAT:
            inst.add((buy, sell))
            continue
        cur = plain.setdefault(name, {"buy": 0.0, "sell": 0.0})
        cur["buy"] = max(cur["buy"], buy)
        cur["sell"] = max(cur["sell"], sell)
    out = [{"seat_name": n, "buy": v["buy"], "sell": v["sell"]} for n, v in plain.items()]
    for i, (b, s_) in enumerate(sorted(inst, key=lambda x: (-x[0], -x[1])), start=1):
        out.append({"seat_name": INST_SEAT if i == 1 else f"{INST_SEAT}#{i}", "buy": b, "sell": s_})
    return out


#: 窗口累计榜(三日 · 严重异常期间)的上榜原因特征(`actions` 只收单日榜 · 窗口榜金额是累计 · 混进「席位 × 日」净额就是重复计)。
#: 🔴 2026-11-06 拿 tushare 原文核过(11-05 / 11-06 两天全部原因):窗口榜四种写法 ——「非S证券连续三个交易日内收盘价格涨幅偏离值累计
#:   达到20%的证券」「连续三个交易日内，涨幅偏离值累计达到20%的证券」(全角逗号)「有价格涨跌幅限制的连续3个交易日内…累计达到30%的证券」
#:   「北交所股票连续3个交易日内…累计达到+40%(-40%)」—— 全含「累计」;严重异常期间榜(10-30 002724)同样含「累计」;
#:   单日榜十几种写法(「日涨幅偏离值达到7%的前5只证券」「当日换手率达到20%的前5只股票」「退市整理期」…)一个都不含。
#:   问财历史原文(「连续三个交易日内,涨幅偏离值累计达20%的证券」等)同样全含「累计」⇒ 新旧两段同一判法。
#:   用例 `tests/unit/fetch/test_tushare_lhb.py::test_window_reason_regex_on_tushare_texts` 逐条钉住。
THREE_DAY_REASON_PATTERN = r"累计|连续三个交易日|连续3个交易日"
_THREE_DAY_REASON_RE = re.compile(THREE_DAY_REASON_PATTERN)


def is_three_day_reason(reason: Any) -> bool:
    """`lhb_list` / `lhb_inst.reason` 是不是窗口累计榜(纯函数 · 只能按原因文本认 · 两家原文见上)."""
    return bool(_THREE_DAY_REASON_RE.search(str(reason or "")))


# ════════════════════ 哪些榜单行算数(同一天的买卖额只算一次 · 台账 #1250 ① · 2026-11-23)════════════════════
#: 标准窗口榜(连续三个交易日)= 当天 + 前 2 个交易日 ⇒ 读方取榜单行时起点往前**多取**这么多个交易日(覆盖期里有没有单日榜要看得见)。
#:   这是交易所规则的事实(窗口长度),不是可调判据;更长的窗口榜(连续 10 / 30 个交易日 · 严重异常期间)覆盖期超出读方所取 ⇒ 证明不了、不算。
WINDOW_LOOKBACK_TD = 2
_WINDOW_COVER_RE = re.compile(r"连续\s*(\d+|[一二三四五六七八九十]+)\s*个交易日")
_CN_NUM = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


def window_cover_td(reason: Any) -> int | None:
    """窗口累计榜覆盖几个交易日(纯函数 · 按原因文本「连续 N 个交易日」认 · 三 / 3 / 十 / 30 都认)· 认不出 ⇒ None.

    「严重异常期间日收盘价格涨幅偏离值累计达到100%」这类没写天数的 ⇒ None(覆盖期不知道 ⇒ 证明不了它是唯一记录 ⇒ 不算)。
    """
    m = _WINDOW_COVER_RE.search(str(reason or ""))
    if not m:
        return None
    s = m.group(1)
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if len(s) == 2 and s[0] == "十":
        return 10 + _CN_NUM.get(s[1], 0)
    if len(s) >= 2 and s[-1] == "十":
        return _CN_NUM.get(s[0], 0) * 10
    return _CN_NUM.get(s)


def counted_lhb_keys(
    rows: Iterable[Mapping[str, Any]],
    trade_days: Sequence[Any],
    *,
    as_of: Any = None,
) -> set[tuple[str, Any, bool]]:
    """给定若干只票一段日期的龙虎榜行(`lhb_inst` 席位行或 `lhb_list` 个股行 · 要 code / trade_date / reason)⇒ **哪几张榜算数**
    —— 返 `{(code, trade_date, 是不是窗口累计榜)}`(纯函数 · 全系统读龙虎榜金额的唯一判法 · 台账 #1250 ① · 2026-11-23 主会话定案).

    原则:**同一天的买卖额只算一次**。窗口累计榜(三日榜)金额 = 覆盖那几个交易日的累计,已含当天。三条口径:

    1. **单日榜照算**;同票同日两榜同在 ⇒ 只算单日榜(000595 新能股份 @2026-11-16:国泰海通上海江苏路 单日 −40,615,636.86 ·
       三日 +18,991,006.14,旧写法相加 −21,624,630.72 落进博弈表 20 日游资净额;深股通 单日 −13,220,277.12 + 三日 +7,596,068.88)。
    2. **三日榜只在它覆盖的那几个交易日里这只票没有任何单日榜时才算**(它是这几天唯一的龙虎榜记录);覆盖期里有单日榜
       (前几天或当天)⇒ 不算(那几天已由单日榜算过)。现查 10-19 ~ 11-20 共 1,673 个上榜票日,只上三日榜的 338 个:
       覆盖期前两天无单日榜 235 个(算)· 有 103 个(不算)。覆盖期超出 `trade_days` 头部 / 原因里认不出天数 ⇒ 证明不了 ⇒ 不算。
    3. **连续几天的三日榜互相重叠**(后一张的覆盖期起点不晚于前一张那天 · 都已过第 2 条)⇒ 一条重叠链只算**最新那一张**
       (同窗 338 个里 20 个与前两天的三日榜重叠)。「最新」以 `as_of` 为准(只看 ≤ as_of 的行 ⇒ 逐日回算没有前视)。

    `trade_days` = 升序交易日序列(至少盖住 rows 的最早日往前 `WINDOW_LOOKBACK_TD` 天 · 读方用 `lhb_trade_days` 取)。
    同票同日几张窗口榜都算(没有单日榜 · 现查从未出现)⇒ 只留一张由 `counted_lhb_rows` 处理。
    """
    days = sorted(set(trade_days))
    idx = {d: i for i, d in enumerate(days)}
    single: dict[str, set[Any]] = {}
    wins: dict[str, dict[Any, int | None]] = {}
    for r in rows:
        d = r.get("trade_date")
        if as_of is not None and d is not None and d > as_of:
            continue
        c = str(r.get("code"))
        if is_three_day_reason(r.get("reason")):
            cov = window_cover_td(r.get("reason"))
            prev = wins.setdefault(c, {}).get(d, 0)
            # 同日几张窗口榜:取覆盖最长的那张判(覆盖认不出 ⇒ None 压过一切 · 证明不了)
            wins[c][d] = None if (cov is None or prev is None) else max(prev, cov)
        else:
            single.setdefault(c, set()).add(d)
    out: set[tuple[str, Any, bool]] = {(c, d, False) for c, ds in single.items() for d in ds}
    for c, wd in wins.items():
        sd = single.get(c, set())
        ok: list[tuple[int, Any, int]] = []
        for d in sorted(wd):
            cov = wd[d]
            i = idx.get(d)
            if d in sd or cov is None or i is None or i - cov + 1 < 0:
                continue
            if any(x in sd for x in days[i - cov + 1 : i + 1]):
                continue
            ok.append((i, d, cov))
        for k, (i, d, _cov) in enumerate(ok):
            nxt = ok[k + 1] if k + 1 < len(ok) else None
            if nxt is not None and nxt[0] - nxt[2] + 1 <= i:
                continue  # 被更新的一张盖住(重叠链只算最新那一张)
            out.add((c, d, True))
    return out


def counted_lhb_rows(
    rows: Iterable[Mapping[str, Any]],
    trade_days: Sequence[Any],
    *,
    as_of: Any = None,
    keys: set[tuple[str, Any, bool]] | None = None,
) -> tuple[list[dict[str, Any]], set[tuple[str, Any, str]]]:
    """按 `counted_lhb_keys` 留下算数的行(纯函数)· 返 `(算数的行〔原序〕, 不算数的榜上才有的席位键 {(code, trade_date, seat_key)})`.

    - `keys` 可由读方另给(例:席位行只取了最近一天,覆盖期要看 `lhb_list` 的前几天 ⇒ 拿 `lhb_list` 行算 keys 再传进来)。
    - **必须在 `dedupe_seat_rows` 之前调**:同一席位两张榜金额恰好相同(000595 @11-16 国新证券北京分公司 两榜都是 7,679.04 万),
      先去重会按先到先留把单日榜那一行当重复删掉、再被这里剔掉 ⇒ 这一席整个丢了。
    - 第二个返回值:那几席只出现在不算数的榜上 —— 读方**不许再拿派系表的净额把它们补回来**(派系表一席一日一行,
      两榜同在的日子它的净额有时取三日榜那一份:@10-19 ~ 11-20 两榜金额不同的席位,派系表 120 次取三日额、129 次取单日额)。
    - 同票同日几张窗口榜都算 ⇒ 只留原因排序最前的那一张(`lhb_list` 窗口榜各自一行 · 同额相加会翻倍)。
    """
    src = [
        dict(r)
        for r in rows
        if as_of is None or r.get("trade_date") is None or r["trade_date"] <= as_of
    ]
    k = keys if keys is not None else counted_lhb_keys(src, trade_days, as_of=as_of)
    first_win: dict[tuple[str, Any], str] = {}
    for r in src:
        if is_three_day_reason(r.get("reason")):
            ck = (str(r.get("code")), r.get("trade_date"))
            rs = str(r.get("reason") or "")
            if ck not in first_win or rs < first_win[ck]:
                first_win[ck] = rs
    kept: list[dict[str, Any]] = []
    dropped_seats: set[tuple[str, Any, str]] = set()
    kept_seats: set[tuple[str, Any, str]] = set()
    for r in src:
        c, d = str(r.get("code")), r.get("trade_date")
        w = is_three_day_reason(r.get("reason"))
        ok = (c, d, w) in k and (not w or str(r.get("reason") or "") == first_win.get((c, d)))
        sk = (c, d, seat_key(r.get("exalter"))) if r.get("exalter") else None
        if ok:
            kept.append(r)
            if sk:
                kept_seats.add(sk)
        elif sk:
            dropped_seats.add(sk)
    return kept, dropped_seats - kept_seats


def lhb_trade_days(
    conn: Any, start: Any, end: Any, *, lookback: int = WINDOW_LOOKBACK_TD
) -> list[Any]:
    """`start` 往前 `lookback` 个交易日 ~ `end` 的交易日(升序 · `trade_calendar`)· 读方取榜单行从 `[0]` 起取(只读).

    日历读不到 ⇒ 空列表 ⇒ `counted_lhb_keys` 里窗口榜一律证明不了、不算(单日榜照算)· 不猜日历。
    """
    rows = conn.execute(
        "SELECT trade_date FROM ("
        "  (SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date < %(s)s "
        "   ORDER BY trade_date DESC LIMIT %(n)s)"
        "  UNION ALL"
        "  SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date BETWEEN %(s)s AND %(e)s"
        ") t ORDER BY trade_date",
        {"s": start, "e": end, "n": lookback},
    ).fetchall()
    return [r["trade_date"] if isinstance(r, Mapping) else r[0] for r in rows]


_SQL_LIST_KEYS = (
    "SELECT code, trade_date, reason FROM lhb_list "
    "WHERE code = ANY(%(c)s) AND trade_date BETWEEN %(s)s AND %(e)s"
)


def load_counted_lhb(
    conn: Any, codes: Iterable[str], start: Any, end: Any
) -> tuple[set[tuple[str, Any, bool]], list[Any]]:
    """[start, end] 这些票**哪几张榜算数**(读 `lhb_list` 的榜别 · 起点往前多取覆盖期 · as_of = end · 只读)· 返 (keys, 交易日).

    给只取了一部分日子 / 只取了席位行的读方用(证据包最近上榜日 · 主线页首棒 · 周期读数 · 画像):
    拿它的 keys 传给 `counted_lhb_rows(..., keys=keys)`,与博弈表 / 一致看多同一个判法。
    """
    days = lhb_trade_days(conn, start, end)
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return set(), days
    got = conn.execute(
        _SQL_LIST_KEYS, {"c": cs, "s": days[0] if days else start, "e": end}
    ).fetchall()
    rows = [
        r
        if isinstance(r, Mapping)
        else dict(zip(("code", "trade_date", "reason"), r, strict=False))
        for r in got
    ]
    return counted_lhb_keys(rows, days, as_of=end), days


#: 派系表一席的金额(取自龙虎榜明细算数行):买 / 卖 / 净(元)
SeatAmount = dict[str, float]


def faction_seat_amounts(
    seat_rows: Iterable[Mapping[str, Any]],
    inst_rows: Iterable[Mapping[str, Any]],
    trade_days: Sequence[Any],
    *,
    as_of: Any = None,
    keys: set[tuple[str, Any, bool]] | None = None,
) -> tuple[dict[tuple[str, Any, str], SeatAmount | None], set[tuple[str, Any, str]]]:
    """**派系表只认人 · 金额取龙虎榜明细里算数的那些行**(纯函数 · 台账 #1250 第三轮 · 2026-11-23 主会话定案).

    派系表(`hot_money_detail` / `_ts`)一席一日一行、没有榜别列:单日榜与三日累计榜同在的日子它的净额可能是三日累计那一份
    (000595 @11-16 国泰海通上海江苏路「章盟主」派系表 +1,899 万 · 单日榜实为 −4,062 万 · 方向相反)。
    `seat_rows` = 派系表认出的席位行(code / trade_date / `seat` 归一名,或 `hm_orgs` / `hm_name` 现归一);
    `inst_rows` = 同票同期 `lhb_inst` 原始行(带 reason · 起点往前多取覆盖期 · 由 `counted_lhb_rows` 判哪几张榜算数)。

    返 `({(码, 日, 席位): {buy, sell, net} | None}, 缺位集合)`:
    - 这一席当天在**算数的榜**上 ⇒ 金额取那一行(买卖两侧同额两行先去重);
    - 这一席当天只在**不算数的榜**上(三日榜已由单日榜算过)⇒ None(不计金额 · 不是缺位);
    - 派系表有、明细这一天没有这一席 ⇒ 进缺位集合 —— **不拿派系表金额兜底**,读方记缺位并在读数里写明
      (现查 11-02 ~ 11-20 派系席位 4,146 个,对不上明细 64 个:票当天上榜而这一席不在 6 · 票当天不在明细里 58)。
    """
    src = [
        dict(r)
        for r in inst_rows
        if as_of is None or r.get("trade_date") is None or r["trade_date"] <= as_of
    ]
    kept, _ = counted_lhb_rows(src, trade_days, as_of=as_of, keys=keys)
    amt: dict[tuple[str, Any, str], SeatAmount] = {}
    for r in dedupe_seat_rows(kept):
        k = (str(r.get("code")), r.get("trade_date"), seat_key(r.get("exalter")))
        a = amt.setdefault(k, {"buy": 0.0, "sell": 0.0, "net": 0.0})
        a["buy"] += float(r.get("buy") or 0)
        a["sell"] += float(r.get("sell") or 0)
        a["net"] += float(r.get("net_buy") or 0)
    present = {(str(r.get("code")), r.get("trade_date"), seat_key(r.get("exalter"))) for r in src}
    out: dict[tuple[str, Any, str], SeatAmount | None] = {}
    gaps: set[tuple[str, Any, str]] = set()
    for sr in seat_rows:
        seat = str(sr.get("seat") or "") or seat_key(sr.get("hm_orgs") or sr.get("hm_name"))
        k = (str(sr.get("code")), sr.get("trade_date"), seat)
        if k in amt:
            out[k] = amt[k]
        elif k in present:
            out[k] = None
        else:
            gaps.add(k)
    return out, gaps


# rule:data.lhb_seat_identity_by_faction
def seat_identity(exalter: Any, hm_name: Any) -> str | None:
    """一个龙虎榜席位算谁:`inst` / `foreign` / `hotmoney` / `quant` / `retail`(拉萨散户 · T王)/ None(普通营业部 · 不归任何一方).

    判序:机构专用 → 股通 / 境外机构 → 派系表点名的非游资名 → 量化 → 拉萨散户 → 派系表点了游资名。
    `hm_name` = 两家游资派系表(iFinD `hot_money_detail` ∪ tushare `hot_money_detail_ts` · iFinD 优先)按归一席位名(`seat_key`)认出的派系名。
    🔴 2026-11-06 起**不再看问财「营业部类型」`lhb_inst.dept_type`**:龙虎榜换 tushare 单写后新行这一列恒空;而它本来就宽 ——
       10-20 ~ 11-06 问财行里标「游资营业部」的非股通 / 非机构席位 2,638 行,派系名判游资的只有 762 行,947 行没有任何派系名
       (问财把沪深股通、瑞银上海花园石桥路、量化通道都打成「游资营业部」)。留着它兜底 ⇒ 历史行比新行多认出一截游资、
       60 日窗口读数随旧行滚出慢慢漂,而没人说 ⇒ 新旧行同一判法:只认派系名(规则 `data.lhb_seat_identity_by_faction`)。
    """
    ex = str(exalter or "")
    hm = str(hm_name or "")
    if ex == INST_SEAT or hm == INST_SEAT:
        return "inst"
    if HK_SEAT_RE.search(ex) or HK_SEAT_RE.search(hm) or hm in HM_FOREIGN:
        return "foreign"
    if hm in HM_NOT_HOT:
        return None
    if hm in HM_QUANT:
        return "quant"
    if hm in HM_RETAIL:
        return "retail"
    if hm:
        return "hotmoney"
    return None


#: 身份 → 人话名(卡面 / 读数行用 · None = 普通营业部:认不出派系名的券商营业部,**不是机构**)
IDENTITY_CN: dict[str | None, str] = {
    "inst": "机构",
    "foreign": "股通/境外",
    "hotmoney": "游资",
    "quant": "量化",
    "retail": "拉萨散户",
    None: "普通营业部",
}


def identity_label(who: str | None, hm_name: Any = None) -> str:
    """`seat_identity` 结果 → 人话(纯函数)· 游资 / 量化 / 散户带派系名(「游资·温州帮」)."""
    base = IDENTITY_CN.get(who, IDENTITY_CN[None])
    hm = str(hm_name or "").strip()
    return f"{base}·{hm}" if hm and who in ("hotmoney", "quant", "retail") else base


def faction_names(conn: Any, pairs: Iterable[tuple[str, Any]]) -> dict[tuple[str, Any, str], str]:
    """(code, trade_date) 集合 → {(code, trade_date, 归一席位名): 派系名}(两家派系表 · iFinD 优先 · 只读)."""
    want = sorted({(str(c), d) for c, d in pairs})
    if not want:
        return {}
    codes = sorted({c for c, _ in want})
    d0, d1 = min(d for _, d in want), max(d for _, d in want)
    rows = conn.execute(
        "SELECT code, trade_date, hm_name, hm_orgs, 0 AS pri FROM hot_money_detail "
        "WHERE code = ANY(%(c)s) AND trade_date BETWEEN %(d0)s AND %(d1)s "
        "UNION ALL SELECT code, trade_date, hm_name, hm_orgs, 1 AS pri FROM hot_money_detail_ts "
        "WHERE code = ANY(%(c)s) AND trade_date BETWEEN %(d0)s AND %(d1)s ORDER BY pri",
        {"c": codes, "d0": d0, "d1": d1},
    ).fetchall()
    out: dict[tuple[str, Any, str], str] = {}
    for r in rows:
        r = dict(r)
        k = (str(r["code"]), r["trade_date"], seat_key(r.get("hm_orgs") or r.get("hm_name")))
        out.setdefault(k, str(r.get("hm_name") or ""))
    return out


_LIST_COLS = (
    "code, trade_date, stock_name, close, pct_change, turnover_rate, amount, "
    "l_sell, l_buy, l_amount, net_amount, net_rate, amount_rate, float_values, "
    "reason, source_vendor"
)
_INST_COLS = (
    "code, trade_date, exalter, side, buy, buy_rate, sell, sell_rate, net_buy, "
    "reason, source_vendor"
)


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_lhb_list(
    stock_code: str | None = None,
    days_back: int = 30,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """龙虎榜个股净额日表(trade_date DESC · |净买入| 降序 · 单位元)

    Args:
        stock_code: 6 位代码(None=不按股过滤)
        days_back: trade_date 回溯天数(默认 30 · 上限 365)
        limit: 返回上限(默认 200 · 上限 1000)
    Returns:
        list[dict]。空 list = 窗口内无龙虎榜(非故障 · 非龙虎榜日)。
    """
    days_back = max(1, min(days_back, 365))
    limit = max(1, min(limit, 1000))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    where = ["trade_date >= %(cutoff)s"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    sql = (
        f"SELECT {_LIST_COLS} FROM lhb_list "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY trade_date DESC, ABS(net_amount) DESC NULLS LAST LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


def query_lhb_day(trade_date: Any, stock_code: str | None = None) -> list[dict[str, Any]]:
    """单日龙虎榜上榜行(`lhb_list` · |净买入| 降序 · 单位元)· MCP `get_lhb_detail` 的读口(2026-11-06 起读库,不再现场问财).

    空 list = 那一天库里没有行(未发布 / 19:00 还没写 / 非交易日)—— 由调用方决定怎么说,本函数不猜。
    """
    where = ["trade_date = %(d)s"]
    params: dict[str, Any] = {"d": trade_date}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    sql = (
        f"SELECT {_LIST_COLS} FROM lhb_list "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} ORDER BY ABS(net_amount) DESC NULLS LAST"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


def has_lhb_day(trade_date: Any) -> bool:
    """那一天 `lhb_list` 有没有任何行(区分「这只票没上榜」与「当日榜还没进库」)."""
    with db_session() as conn:
        row = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM lhb_list WHERE trade_date = %s) AS x", (trade_date,)
        ).fetchone()
    return bool(row and (row["x"] if isinstance(row, dict) else row[0]))


#: DEC-230 起 `lhb_inst.side` 真值 = 'buy' / 'sell'(2026-11-06 起写方 `src/fetch/tushare_lhb.py` 把 tushare 0 / 1 映射成同一对值);旧调用方仍传 '0'/'1'
_LEGACY_SIDE: dict[str, str] = {"0": "buy", "1": "sell"}


def query_lhb_inst_detail(
    stock_code: str | None = None,
    exalter: str | None = None,
    side: str | None = None,
    days_back: int = 30,
    limit: int = 300,
) -> list[dict[str, Any]]:
    """龙虎榜营业部席位明细(trade_date DESC · |净买入| 降序 · 单位元)

    Args:
        stock_code: 6 位代码(None=不按股过滤)
        exalter: 营业部名模糊匹配(None=不按席位过滤)
        side: 'buy'(买方席位)/'sell'(卖方席位)精确过滤(None=两侧)·
              兼容旧口径 '0'→'buy' / '1'→'sell'(DEC-230 起表内真值是 buy / sell ·
              2026-09-19 现查:旧口径直传返空而不报错,与证据包 `_SQL_LHB_SEATS` 同病同治)
        days_back: trade_date 回溯天数(默认 30 · 上限 365)
        limit: 返回上限(默认 300 · 上限 1000)
    Returns:
        list[dict]。空 list = 窗口内无席位明细(非故障)。
    """
    days_back = max(1, min(days_back, 365))
    limit = max(1, min(limit, 1000))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    where = ["trade_date >= %(cutoff)s"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    if exalter:
        where.append("exalter ILIKE %(exalter)s")
        params["exalter"] = f"%{exalter}%"
    if side is not None:
        # 🔴 旧口径兼容(tushare 时代 '0'/'1')⇒ 映射到 iFinD 单写后的真值;其他串原样精确过滤
        side_norm = _LEGACY_SIDE.get(str(side).strip(), str(side).strip())
        where.append("side = %(side)s")
        params["side"] = side_norm
    sql = (
        f"SELECT {_INST_COLS} FROM lhb_inst "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY trade_date DESC, ABS(net_buy) DESC NULLS LAST LIMIT %(limit)s"
    )
    with db_session() as conn:
        with conn.execute(sql, params) as cur:
            rows = [dict(r) for r in cur.fetchall()]
        # 2026-11-06:每行带 `hm_name`(两家派系表按归一席位名认出的派系 · 认不出 = null)与 `identity`
        #   (`seat_identity` · 只认派系名 · 不看问财营业部类型)—— 读方不必自己拿营业部全称去对派系表的简称
        hm = faction_names(conn, ((r["code"], r["trade_date"]) for r in rows))
    out: list[dict[str, Any]] = []
    for r in rows:
        name = hm.get((str(r["code"]), r["trade_date"], seat_key(r.get("exalter")))) or None
        r["hm_name"] = name
        r["identity"] = seat_identity(
            r.get("exalter"), name
        )  # rule:data.lhb_seat_identity_by_faction
        out.append({k: _ser(v) for k, v in r.items()})
    return out


__all__ = [
    "faction_names",
    "has_lhb_day",
    "identity_label",
    "query_lhb_day",
    "query_lhb_inst_detail",
    "query_lhb_list",
    "seat_identity",
]
