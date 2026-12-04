"""涨跌幅边界的单一真相(PLAN 1.14 · DEC-210 · 审计 L5 F-07)

## 为什么需要它

2026-09-02 现查:「这只票今天最多能涨多少」在系统里有**六处六个版本**,互相不一致 ——

| 处 | 北交所 92 号段 | 判据 |
|---|---|---|
| `daily_quotes._is_high_limit_board` | 认,却按 **19.85** 判(真值 30) | 前缀 8/43/92 |
| `record_decision._limit_up_threshold` | **漏 92** ⇒ 按 9.8 判 | 前缀 30/68 与 4/8 |
| `plan_triggers.board_limit` | 认且 0.30 ✅ | 前缀白名单 |
| `exec_card.board_of` | **漏 92** | 前缀 8/4 |
| `intel_jobs._classify_board` | **漏 92** | 前缀 4/8 |
| `china_market_traders.classify_stage` | 按 19.85 判 | 前缀 3/688/8/43 |

而**北交所现役票全是 920 号段**(`code_normalize.py` 同源),近 60 天北交所单日
|涨跌| >20% 出现 **86 次**、>29% **53 次** ⇒ 漏 92 的那三处会把一次正常波动判成涨跌停,
按 19.85 判的那两处会把一次 25% 的上涨判成「封住了」。

## 三条本模块负责的规则

1. **板别** —— 前缀分类(主板 / 创业板 / 科创板 / 北交所);认不出返 `None`(**不猜**)。
2. **ST 按生效日期分段**(2026-10-12用户拍板(略)· `pending_work` 补缺):主板风险警示股
   **2026-07-06 前 ±5%,当日起 ±10%**(沪深北三所新版交易规则 · 与主板普通股一致);**未股改公司**(简称
   `S*ST` / `SST` 开头)调入风险警示板**仍 ±5%**;创业板/科创板/北交所的风险警示股**一直是本板幅度**
   (2020 注册制后 ±20% 不因 ST 收窄)。分段而不是直接改常量:历史回放 / 回补仍按当时的规则算。
3. **新股窗口无涨跌幅限制** —— 创业板/科创板上市**前 5 个交易日**、北交所**上市首日**、
   **主板 2023-04-10(注册制主板首批上市日)及之后上市的新股前 5 个交易日**不设限(此前主板首日 44% / −36%,
   本模块不编码那一档,按 0 天处理)。
   返 `NO_LIMIT`(= `inf`)而不是 `None`:两者语义不同 ——
   `None` = 「我不知道这票属于哪个板」,`NO_LIMIT` = 「我知道,且今天没有上限」。
   用 `inf` 的好处是调用方的比较式**不用改**就得到正确行为(任何涨幅都 `< inf` ⇒ 不判涨停)。
   ⚠️ 窗口只在调用方**给得出 `list_date`** 时生效 —— 纯函数不去查库,给不出就不猜。

⚠️ 重大变更需用户当场拍板 · 不允许凭感觉改前缀表或阈值(铁律 11)。
"""

from __future__ import annotations

import re
from datetime import date

__all__ = [
    "MAIN_NEW_LISTING_NO_LIMIT_SINCE",
    "ST_MAIN_10PCT_SINCE",
    "BOARD_BSE",
    "BOARD_CHINEXT",
    "BOARD_MAIN",
    "BOARD_STAR",
    "MAIN_BOARD_DETECT_PCT",
    "NO_LIMIT",
    "board_of",
    "etf_board",
    "etf_settle",
    "is_etf_code",
    "limit_detect_pct",
    "limit_pct",
    "new_listing_window",
]

BOARD_MAIN = "主板"
BOARD_CHINEXT = "创业板"
BOARD_STAR = "科创板"
BOARD_BSE = "北交所"

#: 今天没有涨跌幅限制(新股窗口)· 与「认不出板」(`None`)是两回事
NO_LIMIT = float("inf")

#: 板别 → 名义涨跌幅(小数)
_BOARD_LIMIT: dict[str, float] = {
    BOARD_MAIN: 0.10,
    BOARD_CHINEXT: 0.20,
    BOARD_STAR: 0.20,
    BOARD_BSE: 0.30,
}

#: 主板风险警示股:2026-07-06 前 ±5%,当日起与主板一致 ±10%(见模块 docstring 规则 2)
_ST_MAIN_LIMIT = 0.05
_ST_MAIN_LIMIT_SINCE_2026_07_06 = 0.10
ST_MAIN_10PCT_SINCE = date(2026, 7, 6)
#: 主板注册制新股前 5 日不设限的起点(注册制主板首批上市日)
MAIN_NEW_LISTING_NO_LIMIT_SINCE = date(2023, 4, 10)

#: 判「今天是不是封住了」时留的滑点余量(百分点)。
#: 收盘价算出的涨幅几乎不会正好等于名义幅度(除权、四舍五入、集合竞价撮合),
#: 历史上两处用 0.15pp(19.85 / 9.85)、一处用 0.2pp(19.8 / 29.8)——
#: 统一取 **0.15pp**(多数派)。对 `record_decision` 的连板判定是 0.05pp 的收紧,
#: 影响面 = 涨幅落在 [19.80, 19.85) 的那一档,可忽略;换来的是只剩一个定义。
_DETECT_SLACK_PCT = 0.15

#: 新股无涨跌幅限制的交易日数(自上市日起算 · 含上市日)· 主板只对 `MAIN_NEW_LISTING_NO_LIMIT_SINCE` 起上市的生效
_NEW_LISTING_NO_LIMIT_DAYS = {BOARD_CHINEXT: 5, BOARD_STAR: 5, BOARD_BSE: 1, BOARD_MAIN: 5}

#: ST / *ST / S*ST 前缀(名字**开头**才算)。
#: `(?![A-Za-z])` 是防御性的:A 股简称是中文,理论上不会出现 `STAR…` 这种拉丁词开头,
#: 但一旦出现,把它当风险警示股会让阈值从 10% 掉到 5% ⇒ 一次正常上涨被判成涨停。
_ST_RE = re.compile(r"^\s*(?:S\*ST|SST|\*?\s*ST)(?![A-Za-z])", re.I)
#: 未股改公司(简称以 `S` 打头的 `S*ST` / `SST`)· 2026-07-06 后仍 ±5%
_NON_REFORM_ST_RE = re.compile(r"^\s*S\s*\*?\s*ST(?![A-Za-z])", re.I)
#: 未股改但不带 ST 的票(简称 `S` + 中文 · 如 600182「S佳通」)· 交易所一直 ±5%(2026-10-12 回补调查用 `stk_limit_daily` 核实)
_NON_REFORM_PLAIN_RE = re.compile(r"^\s*S(?=[一-鿿])")


#: 认不出板时的保守兜底(= 主板判停线)· 调用方**不许再自己写一遍这个数**:
#: 取主板是因为它最窄 —— 用更宽的档兜底会把一次普通上涨判成涨停,那是无中生有;
#: 用最窄的档兜底最多是漏判一次涨停,而漏判在下游只是少一个标签。
MAIN_BOARD_DETECT_PCT = round(_BOARD_LIMIT[BOARD_MAIN] * 100 - _DETECT_SLACK_PCT, 4)


def board_of(code: str | None) -> str | None:
    """代码 → 板别;认不出返 `None`(**不猜**,猜出来会让阈值静默错档)。"""
    c = str(code or "").strip()
    if len(c) < 3:
        return None
    if c.startswith(("688", "689")):
        return BOARD_STAR
    if c.startswith(("300", "301", "302")):
        return BOARD_CHINEXT
    # 🔴 北交所:**现役全部 920 号段**(`code_normalize` 同源),历史与预留段
    #    43/83/87/88/889/400 一并认;漏 92 正是本轮抓到的三处犯案。
    if c.startswith(("92", "43", "83", "87", "88", "40")):
        return BOARD_BSE
    if c.startswith(("600", "601", "603", "605", "000", "001", "002", "003")):
        return BOARD_MAIN
    return None


def _is_st(name: str | None) -> bool:
    return bool(name) and bool(_ST_RE.match(str(name)))


def _main_st_limit(name: str | None, ref: date) -> float:
    """主板风险警示股在 `ref` 那天的幅度(按生效日期分段 · 未股改公司恒 5%)."""
    if ref < ST_MAIN_10PCT_SINCE or _NON_REFORM_ST_RE.match(str(name or "")):
        return _ST_MAIN_LIMIT
    return _ST_MAIN_LIMIT_SINCE_2026_07_06


# rule:redflag.hard_no_bet
#: 恐慌腿只许这三只宽基 ETF(设计稿 2026-11-01 §4 ·用户拍板)· 代码 → 涨跌幅
def is_risk_warning_name(name: str | None) -> bool:
    """简称带风险警示 / 退市整理标记(`ST` · `*ST` · `S*ST` · `SST` 前缀 ∨ 含「退」)· 纯函数.

    红旗批退市 / ST 那一面(`redflag_daily._flag_st_delist`)与买入当刻的再核(`redflag_gate.redflag_verdict`)同一把尺 ——
    交易所风险警示改名制度下名字就是状态本身。与 `_is_st`(只为涨跌幅认 ST 前缀 · 不含「退」)不是一回事。
    """
    n = (name or "").strip().upper()
    return n.startswith(("ST", "*ST", "S*ST", "SST")) or "退" in n


BETA_REBOUND_ETFS: dict[str, float] = {"512100": 0.10, "510300": 0.10, "159915": 0.20}


#: 场内 ETF 号段(沪 51 / 56 / 58 · 深 15)· 深 16 号段是 LOF(上市开放式基金)不是 ETF ⇒ 不算
ETF_PREFIXES: tuple[str, ...] = ("51", "56", "58", "15")


def is_etf_code(code: str | None) -> bool:
    """场内 ETF 代码(沪 51 / 56 / 58 · 深 15 · 深 16 号段是 LOF 不算)· 日线在 `etf_daily_quotes`,不在 `daily_quotes`.

    🔴 2026-11-11 统一口径(总控转办):原 `etf_line_map.is_etf_code` 另写一份且认 16 号段 ⇒ 同一只码两处判法相反;
    现在只有这一处实现,`etf_line_map` 引用它。码可带 `.SZ` 后缀或 `sz` 前缀(按 6 位数字核)。
    """
    c = str(code or "").strip()
    if "." in c:
        c = c.split(".", 1)[0]
    elif len(c) == 8 and c[:2].lower() in ("sh", "sz"):
        c = c[2:]
    return len(c) == 6 and c.isdigit() and c.startswith(ETF_PREFIXES)


#: 🔴 宽线 ETF 腿(2026-11-09用户拍板 · 整链设计稿 §1.12 运行侧):ETF 的涨跌幅按**跟踪市场**认 ——
#:   跟踪创业板 / 科创板指数(或双创)的 = ±20%;其余股票型(含主板行业 / 宽基)= ±10%;跨境 / 债券 / 商品 / 货币型交易所同为 ±10%。
#:   名字认跟踪市场(简称里写的就是跟踪指数 · `config/etf_index_map.yaml` 规则同口径);588 号段 = 科创板 ETF 系列(无名字也认)。
_ETF_GEM_STAR_RE = re.compile(r"科创|创业板|创业ETF|双创|创成长|创业", re.I)
#: T+0 品种(交易所规则:跨境 / 债券 / 黄金等商品 / 货币型 ETF 当日买当日可卖)· 简称认(与 `etf_index_map` rules 同口径)
_ETF_T0_RE = re.compile(
    r"恒生|港股|香港|纳斯达克|纳指|标普|日经|德国|法国|美国|海外|中概|亚太|越南|印度|沙特|东南亚|QDII|"
    r"国债|债|信用|政金|地方债|可转债|转债|黄金|白银|豆粕|商品|货币|现金|短融",
    re.I,
)
#: 名字像商品其实是股票型的(黄金股 / 白银股 · 有色矿企)⇒ T+1(「港」单字会撞「港口」⇒ 只认 港股 / 香港 / 恒生)
#: 🔴 2026-11-12 傍晚批(增量评审真调):「现金流」是股票型选股因子(自由现金流 / 现金流 · 现金流量)不是现金管理 ⇒ T+1 ——
#:   原先 T+0 词「现金」把 `159201 华夏国证自由现金流ETF` 等判成 T+0(写口闸门 7 与成交侧 `_sellable` 都放它当天卖);
#:   货币 / 现金管理类(「现金添益」「现金增益」「货币」)名里没有「现金流」⇒ 照旧 T+0
_ETF_T0_EXCLUDE_RE = re.compile(r"黄金股|白银股|贵金属股|矿业|现金流")


def _etf_map_limit_pct(code: str) -> float | None:
    """映射表里这只 ETF 的涨跌幅(百分数 · 10 / 20)· 读口未合入 / 文件缺 / 不在表 ⇒ None."""
    try:
        from src.core import etf_line_map as _m  # type: ignore[attr-defined,unused-ignore]

        v = (_m.etf_map().get(str(code)) or {}).get("limit_pct")
        return float(v) if v is not None else None
    except Exception:  # noqa: BLE001 · 映射表读不到 ⇒ 不猜
        return None


# rule:etf.beta_rebound
# rule:etf.wide_line_leg
def etf_board(code: str | None, name: str | None = None) -> str | None:
    """ETF → 按跟踪市场认的板别(纯函数):创业板 / 科创板 / 主板(10% 档)· 不是 ETF 或认不出 ⇒ None(不猜).

    588 号段 = 科创板;名字含 科创 / 创业板 / 双创 ⇒ 创业板或科创板;名字有而不含这些 ⇒ 主板档;没名字又不是 588 ⇒ None。
    恐慌腿三只照 `BETA_REBOUND_ETFS`(159915 创业板 · 其余主板档)。
    """
    c = str(code or "").strip()
    if not is_etf_code(c):
        return None
    if c in BETA_REBOUND_ETFS:
        return BOARD_CHINEXT if BETA_REBOUND_ETFS[c] >= 0.2 else BOARD_MAIN
    if c.startswith("588"):
        return BOARD_STAR
    nm = str(name or "").strip()
    if not nm:
        # 没给简称 ⇒ 退到宽线 ETF 映射表的 `limit_pct`(P2 · `config/etf_line_map.yaml` · 读口有缓存)· 表里没有 ⇒ 不猜
        lp = _etf_map_limit_pct(c)
        if lp is None:
            return None
        return BOARD_STAR if lp >= 20 else BOARD_MAIN
    if _ETF_GEM_STAR_RE.search(nm):
        return BOARD_STAR if "科创" in nm else BOARD_CHINEXT
    return BOARD_MAIN


def etf_settle(code: str | None, name: str | None = None) -> str | None:
    """ETF 交收(纯函数):`T+0`(跨境 / 债券 / 商品 / 货币)· `T+1`(股票型)· 不是 ETF 或没名字 ⇒ None(不猜)."""
    if not is_etf_code(code):
        return None
    nm = str(name or "").strip()
    if not nm:
        return None
    return "T+0" if (_ETF_T0_RE.search(nm) and not _ETF_T0_EXCLUDE_RE.search(nm)) else "T+1"


def quote_table(code: str | None) -> str:
    """这只代码的日线住哪张表(ATR / 止损下限用 · 同列名 high / low / close / trade_date)."""
    return "etf_daily_quotes" if is_etf_code(code) else "daily_quotes"


# rule:etf.beta_rebound
# rule:etf.wide_line_leg
def limit_pct(
    code: str | None,
    name: str | None = None,
    on: date | None = None,
    *,
    list_date: date | None = None,
) -> float | None:
    """这只票在 `on` 那天的涨跌幅上限(小数)。

    - 正常 → 0.10 / 0.20 / 0.30
    - 新股窗口内 → `NO_LIMIT`(需调用方给 `list_date`;给不出就不应用窗口)
    - 认不出板 → `None`

    🔴 2026-11-16(评审 ⑥):新股窗口按**交易日数**(`new_listing_window` · 读本地交易日历 yaml)—— 原按自然日,跨周末的
    第 4、5 个交易日会被当成有涨跌停(11-03 周二上市的主板新股,11-09 周一是第 5 个交易日、无涨跌幅,旧算法给出跌停价)。
    只有「自然日已出窗、交易日还在窗内」那几天结果会变;交易日历读不到 ⇒ 退回自然日(旧行为)并 warning 留痕。
    """
    if str(code or "") in BETA_REBOUND_ETFS:
        return BETA_REBOUND_ETFS[str(code)]
    if is_etf_code(code):
        # 宽线 ETF 腿(2026-11-09):ETF 按跟踪市场认板幅(`etf_board`)· 认不出 ⇒ None(不猜 · 快核按口报价 / 未知态处理)
        eb = etf_board(code, name)
        return None if eb is None else _BOARD_LIMIT[eb]
    board = board_of(code)
    if board is None:
        return None
    ref = on or _today()
    if list_date is not None:
        in_window, basis = new_listing_window(board, list_date, ref)
        if basis == WINDOW_BASIS_FALLBACK:
            _logger().warning(
                f"board_rules · {code} 新股窗口(上市 {list_date} · 判 {ref})交易日历读不到 ⇒ 按自然日近似"
            )
        if in_window:
            return NO_LIMIT
    if board == BOARD_MAIN and _is_st(name):
        return _main_st_limit(name, ref)
    if board == BOARD_MAIN and _NON_REFORM_PLAIN_RE.match(str(name or "")):
        return _ST_MAIN_LIMIT  # 未股改(S 打头 · 不带 ST)恒 ±5%
    return _BOARD_LIMIT[board]


#: `new_listing_window` 的判法留痕:按交易日数 / 交易日历读不到退回自然日 / 不在新股窗口附近(不用查日历)
WINDOW_BASIS_TRADING = "trading_days"
WINDOW_BASIS_FALLBACK = "natural_days_fallback"
WINDOW_BASIS_NA = "not_near_window"


def new_listing_window(board: str, list_date: date, ref: date) -> tuple[bool, str]:
    """`ref` 那天这只新股还在不在「无涨跌幅」窗口里 → (在不在, 判法留痕).

    窗口 = 自上市日起(含)第 1 ~ N 个交易日(N 见 `_NEW_LISTING_NO_LIMIT_DAYS` · 主板只对注册制起上市的生效)。
    只在「自然日已出窗」时才去数交易日(自然日在窗内 ⇒ 交易日一定也在窗内,结果与旧算法同);离上市日很远 ⇒ 直接不在窗口、不查日历。
    交易日历读不到 ⇒ 按自然日(旧行为)并返 `WINDOW_BASIS_FALLBACK`。
    """
    days = _NEW_LISTING_NO_LIMIT_DAYS.get(board, 0)
    if board == BOARD_MAIN and list_date < MAIN_NEW_LISTING_NO_LIMIT_SINCE:
        days = 0  # 注册制前的主板新股:首日 44% / −36% 一档本模块不编码,按有限制处理
    gap = (ref - list_date).days
    if days <= 0 or gap < 0:
        return False, WINDOW_BASIS_NA
    if gap < days:
        return True, WINDOW_BASIS_TRADING
    if gap >= days * 3 + 20:  # 长假最多也补不回这么多自然日 ⇒ 一定出窗
        return False, WINDOW_BASIS_NA
    try:
        from src.calendar import trade_calendar as tc

        need = {list_date.year, ref.year} - set(tc._CALENDAR_IN_MEMORY)  # noqa: SLF001 · 按需补加载
        if need:
            tc.load_calendar_into_memory(sorted(need))
        from datetime import timedelta

        n = sum(1 for i in range(gap + 1) if tc.is_trading_day(list_date + timedelta(days=i)))
    except Exception:  # noqa: BLE001 · 日历读不到 ⇒ 旧行为(自然日)
        return False, WINDOW_BASIS_FALLBACK
    return n <= days, WINDOW_BASIS_TRADING


def _logger():  # noqa: ANN202 · 惰性取(本模块被大量纯函数调用方 import,别在 import 时带出日志配置)
    from src.core.logging import get_logger

    return get_logger("core")


def _today() -> date:
    """北京今天(本机是本地时区 · `date.today()` 晚上会跨到次日)."""
    from src.core.time_utils import today_cn

    return today_cn()


def limit_detect_pct(
    code: str | None,
    name: str | None = None,
    on: date | None = None,
    *,
    list_date: date | None = None,
) -> float | None:
    """判「今天封住了没有」用的百分数(带滑点余量)· 9.85 / 19.85 / 29.85。

    无限制日返 `inf` ⇒ 调用方 `ret >= threshold` 自然恒假(那天本来就没有涨停这回事)。
    """
    lim = limit_pct(code, name, on, list_date=list_date)
    if lim is None:
        return None
    if lim == NO_LIMIT:
        return NO_LIMIT
    return round(lim * 100 - _DETECT_SLACK_PCT, 4)
