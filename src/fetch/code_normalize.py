"""股票代码规范化 util(A-6 阶段 1 · DEC-036 + RFC 2026-04-25-001)

三聚合器格式差异 · 本模块做统一转换:

| 家 | 格式 | 示例 |
|---|---|---|
| AKShare | 6 位裸码 | `000001` |
| Tushare | NNNNNN.XX | `000001.SZ` |
| BaoStock | xx.NNNNNN | `sz.000001` |
| 腾讯行情 | xxNNNNNN(**无点**) | `sh510300` | ← ISSUE-0813E 2026-08-17 补

市场推断(首位数字 · A 股规则 · **仅对 6 位裸码生效**;带前缀的三种形状市场由前缀显式给出):
- 6 → SH 沪市(含 688 科创板)
- 0 / 2 / 3 → SZ 深市(主板 + 中小板 + 创业板)
- 4 / 8 / 920 → BJ 北交所
- 其他首位 → ValueError(1/5/7/9 开头非 A 股**股票**代码)
  · ⚠️ **ETF/基金(5xx 沪 / 1xx 深)刻意不在推断规则内** —— 那两段还住着沪B 900xxx、
    中证指数 93xxxx 与多个债券号段;正解是带显式前缀,报错文案会直接印出该写什么。

反偷懒硬门:
- 空串 / None / 全空白 → ValueError
- 非 6 位数字或非 4 种识别格式之一 → ValueError
- 首位无法判断市场 → ValueError
- **禁 silent fallback 到默认市场**(防呆)
"""

from __future__ import annotations

import re
from enum import Enum


class Market(Enum):
    """A 股三大市场枚举"""

    SH = "SH"  # 沪市(主板 600/601/603/605 + 科创板 688/689)
    SZ = "SZ"  # 深市(主板 000/001 + 中小板 002/003 + 创业板 300/301)
    BJ = "BJ"  # 北交所(430/83/87/88/92)


_RAW_6 = re.compile(r"^\d{6}$")
_BAOSTOCK = re.compile(r"^(sh|sz|bj)\.(\d{6})$", re.IGNORECASE)
_TUSHARE = re.compile(r"^(\d{6})\.(SH|SZ|BJ)$", re.IGNORECASE)
# 🔴 ISSUE-0813E 治本(2026-08-17)· 无点前缀 `sh510300` —— 腾讯行情口径,也是
#    `get_realtime_quote_extended` **唯一认的 ETF 形状**。本模块此前不认它,
#    于是两个行情工具的可用形状**没有交集**:`sh510300` 只有前者认、`sh.510300` 只有后者认、
#    纯 6 位 ETF 两个都不认(前者**静默返 `[]`**,后者报错)。
#    ⇒ 补第 4 形状,交集立刻存在:`shNNNNNN` 两边通吃。**市场由显式前缀给出,不走推断**,
#    因此不碰下面那条「首位无法判断市场就 raise」的防呆(那是 LHB 批处理跳非 A 股行的语义)。
_PREFIX_NODOT = re.compile(r"^(sh|sz|bj)(\d{6})$", re.IGNORECASE)


def extract_raw_code(code: str) -> tuple[str, Market]:
    """解析任意支持格式 → (6 位裸码, Market 枚举)

    支持输入:
    - `000001` / `600000`(6 位裸码 · 从首位推市场)
    - `sz.000001` / `sh.600000` / `bj.430017`(BaoStock 风格 · 大小写不敏感)
    - `000001.SZ` / `600000.SH` / `430017.BJ`(Tushare 风格 · 大小写不敏感)

    返回:
        (raw_6_digit, Market) · 如 ("000001", Market.SZ)

    抛 ValueError:
    - 空 / None / 空白
    - 非 3 种识别格式之一
    - 首位无法判断市场
    """
    if not code or not code.strip():
        raise ValueError("code 不能为空 · extract_raw_code")

    s = code.strip()

    # 格式 1 · BaoStock 风格
    m = _BAOSTOCK.match(s)
    if m:
        market_str, raw = m.group(1).upper(), m.group(2)
        return raw, _market_from_str(market_str)

    # 格式 2 · Tushare 风格
    m = _TUSHARE.match(s)
    if m:
        raw, market_str = m.group(1), m.group(2).upper()
        return raw, _market_from_str(market_str)

    # 格式 3 · 无点前缀(腾讯口径 `sh510300`)· ISSUE-0813E 补 —— 市场由前缀显式给出
    m = _PREFIX_NODOT.match(s)
    if m:
        market_str, raw = m.group(1).upper(), m.group(2)
        return raw, _market_from_str(market_str)

    # 格式 4 · 6 位裸码
    if _RAW_6.match(s):
        return s, _infer_market_from_raw(s)

    raise ValueError(f"code '{code}' 格式非法 · 识别格式: 6位 / shNNNNNN / sh.NNNNNN / NNNNNN.SH")


def raw6(code: str) -> str:
    """任意支持格式 → 6 位裸码,**不推断市场**(台账 #1323).

    只要裸码的调用方用它:`extract_raw_code(code)[0]` 会顺带从首位推市场,而 ETF / 基金号段(沪 5xx · 深 1xx)
    刻意不进推断规则(见 `_infer_market_from_raw`)⇒ 裸码 `159516` 明明只是要取 6 位数,却死在「首位 '1' 无法判断市场」
    (11-24 16:30 盘后大单作业对四只深市行业 ETF 各失败一次 —— 市场其实由后面的 `_to_ths_code` 定,用不着这里推)。
    格式非法(不是 6 位 / shNNNNNN / sh.NNNNNN / NNNNNN.SH)照旧抛 ValueError。
    """
    if not code or not code.strip():
        raise ValueError("code 不能为空 · raw6")
    s = code.strip()
    for rx, grp in ((_BAOSTOCK, 2), (_TUSHARE, 1), (_PREFIX_NODOT, 2)):
        m = rx.match(s)
        if m:
            return str(m.group(grp))
    if _RAW_6.match(s):
        return s
    raise ValueError(f"code '{code}' 格式非法 · 识别格式: 6位 / shNNNNNN / sh.NNNNNN / NNNNNN.SH")


def _market_from_str(s: str) -> Market:
    try:
        return Market(s)
    except ValueError:
        raise ValueError(f"unknown market suffix '{s}'") from None


def _infer_market_from_raw(raw: str) -> Market:
    """6 位裸码首位/前缀 → 市场(保守规则)

    ⚠️ P1-10(2026-07-19):北交所 920 新号段(920000-920999 · 2024-04-22 上线新股 ·
    2025-10-09 存量 242+6 只全部切换完成 → 现北交所全域 920 码,43/83/87/88 旧号段已清空)。
    '920' 窄前缀判 BJ:900xxx(沪B)/93x(中证指数号段)/999999 保持 raise——LHB 批处理靠
    ValueError 跳非 A 股行的语义不破(反偷懒禁 silent fallback · DEC-036)。
    未来北交所若扩 921-925 号段需再扩本前缀。
    """
    if raw.startswith("920"):
        return Market.BJ
    first = raw[0]
    if first == "6":
        return Market.SH
    if first in ("0", "2", "3"):
        return Market.SZ
    if first in ("4", "8"):
        return Market.BJ
    # 🔴 ISSUE-0813E:ETF/基金(5xx 沪 / 1xx 深)**刻意不进推断规则** —— 5 与 1 打头还住着
    #    沪B 900xxx、中证指数 93xxxx、多个债券号段,加进去会把 LHB 批处理靠 ValueError
    #    跳非 A 股行的语义打掉(DEC-036 禁 silent fallback)。
    #    ⇒ 正解是**带显式前缀**(`sh510300` / `sh.510300` 两种都已支持),报错文案直接给出路。
    hint = ""
    if first in ("1", "5"):
        mkt = "sh" if first == "5" else "sz"
        hint = (
            f" · ⚠️ `{raw}` 像是 ETF/基金 —— 本函数**不对基金段做市场推断**(5/1 打头还有沪B/指数/债)"
            f",请带显式前缀:`{mkt}{raw}` 或 `{mkt}.{raw}`,两种本模块都认"
        )
    raise ValueError(
        f"code '{raw}' 首位 '{first}' 无法判断市场 · A 股规则: 6→SH / 0,2,3→SZ / 4,8,920→BJ{hint}"
    )


def normalize_to_akshare(code: str) -> str:
    """AKShare 接口接受 6 位裸码"""
    raw, _ = extract_raw_code(code)
    return raw


def normalize_to_tushare(code: str) -> str:
    """Tushare 接口接受 NNNNNN.XX 格式(如 000001.SZ)"""
    raw, market = extract_raw_code(code)
    return f"{raw}.{market.value}"


__all__ = [
    "Market",
    "extract_raw_code",
    "normalize_to_akshare",
    "normalize_to_tushare",
]
