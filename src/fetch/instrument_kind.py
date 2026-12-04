"""`intraday_bars_daily.instrument_kind` 的**唯一口径源**(PLAN §2.5 裁定一 · 2026-08-17).

## 它治什么:**用字符串形状推断类型**

全库此前靠 `position('.' in code) > 0`(或它的反面 `code !~ '[.]'`)判「这是指数/这是个股」。
灌 ETF 之前这只是不方便;灌了之后会变成**静默错数据** —— 而且**两种存法都有现役消费方会当场吃错**:

| ETF 存法 | 谁会吃错 | 吃成什么 |
|---|---|---|
| 带后缀 `510300.SH` | `scripts/seed_handoff_registry.py` 那条边的 `verify` 与 `distribution_check` | ETF 被算进「8 个指数」的新鲜度与点位分布 |
| 裸码 `510300` | `src/fetch/benchmark_map_build.py::_SQL_UNIVERSE`(`code !~ '[.]'`) | **ETF 直接被当成个股进基准图谱** |

🔴 **现查订正(2026-08-17)**:PLAN §2.5 与 `pending_work #186` 列的三个消费方
(`t_card._pg_baseline` / `intraday_bars_backfill.index_staleness` / `handoff_registry`)——
**前两个是错的**:`t_card` 用的是 `code = MARKET_INDEX`(显式常量),
`index_staleness` 用的是 `code = ANY(INDEX_CODES)`(显式白名单),**两者都不看码形,ETF 打不中它们**。
真名单是上表两条 + `scripts/audit_intraday_bars_integrity.py`(全表扫无过滤,
且 LEFT JOIN `daily_quotes`,而 ETF 在 `daily_quotes` 里 **0 行** ⇒ 灌了 ETF 会每次报一批假红)。
⇒ **裁定「加列」的结论不变,理由要换**:不是「三处会吃错」,是「**两种存法都有现役消费方会吃错**」。

## 口径(写死 · 别再各自发明)

**码域与类型是两件事,分开表达:**

- **码域**由 `code` 承载,只有两个:**带交易所后缀**(指数)与**裸 6 位码**(个股 ∪ ETF)。
  这条由 DB 层 CHECK `ck_ibd_kind_code_domain` **结构性钉死**(0155)——
  不是靠自觉,是插一条违规行会当场失败。
- **类型**由 `instrument_kind` 承载,有三个:`index` / `etf` / `stock`。

🔑 **码形能做的只有码域那一刀**(指数 vs 其余),它**做不到**把裸码域再切成 ETF 与个股 ——
那一刀只能靠**显式名单**。所以本模块 = 「一条被 CHECK 钉住的不变量 + 一份显式 ETF 名单」,
**不是**「换个地方猜码形」。

## 为什么 ETF 存裸码

`etf_quote_daily` 已经存裸码(0103 钦定 · `etf_quote_fetch.py::_bare` 把 `510300.SH` 剥成 `510300`),
`etf_fund_daily` 同域。ETF 分钟线若存带后缀,**每一次跨表 join 都要现转一次**,
而链F 重测正是要拿分钟价 bar ⋈ 份额数据。**同一个标的在库里只应该有一个身份。**

⚠️ 0155 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

#: 三个合法值(与 DB CHECK `ck_ibd_kind_code_domain` 同源 · 改这里必须同改 migration)
KINDS: tuple[str, ...] = ("index", "etf", "stock")

#: 🔴 **显式 ETF 名单**(裸码)· 落哪几只在 `pending_work #183` 事前定死:
#: 与已有 8 个指数一一配对(原为链F「ETF 相对强度」重测 · 该重测随 #184 / DEC-226 不做;现读方 = 宽基脉搏量能基线 `#948`)。
#: ⚠️ 它是**名单不是判据** —— 加新 ETF 就往这里加一行,**不许**改成 `code LIKE '51%'` 之类的码段猜测
#: (那正是本模块在治的病:`159xxx` 深市 ETF 与 `15xxxx` 其他品种同前缀)。
ETF_CODES: tuple[str, ...] = (
    "510300",  # 沪深300ETF(华泰柏瑞)↔ 000300.SH
    "510500",  # 中证500ETF(南方)     ↔ 000905.SH
    "159915",  # 创业板ETF(易方达)     ↔ 399006.SZ
    "588000",  # 科创50ETF(华夏)       ↔ 000688.SH
    "510050",  # 上证50ETF(华夏)       ↔ 000016.SH(该指数尚未落库 · 如实记)
    # ⬇ `#948`(2026-10-16)宽基脉搏的量能基线:国家队七只旗舰(`config/etf_index_map.yaml` national_team)里
    #   上面没有的四只 —— 不进名单 16:45 日更就不抓,篮子倍数永远只有 3/7 的基线
    "159919",  # 沪深300ETF(嘉实 · 深)↔ 000300.SH
    "510310",  # 沪深300ETF(易方达)   ↔ 000300.SH
    "510330",  # 沪深300ETF(华夏)     ↔ 000300.SH
    "512100",  # 中证1000ETF(南方)    ↔ 000852.SH
)


def resolve_kind(code: str) -> str:
    """→ `'index'` | `'etf'` | `'stock'`.

    两步,**顺序不能反**:
    1. **码域**:带后缀 ⇒ `index`(这条由 DB CHECK 钉死,不是启发式)
    2. **裸码域内**:查显式 `ETF_CODES` 名单 ⇒ `etf`,否则 `stock`

    ⚠️ 写入方**知道自己在写什么**的时候应当直接传 `kind`,不必调本函数
    (`backfill_indices` 写的就是指数、ETF 装载器写的就是 ETF)。
    本函数是给「一批码里混着几种」的入口用的 —— 现在只有 `archive_one`
    (它的取数面 = 持仓 ∪ armed 腿,理论上可以含 ETF)。
    """
    c = str(code or "").strip()
    if "." in c:
        return "index"
    return "etf" if c in ETF_CODES or c in line_etf_codes() else "stock"


def line_etf_codes() -> frozenset[str]:
    """第二份显式 ETF 名单 = 宽线 ETF 映射表(`config/etf_line_map.yaml` · 整链 1.12 · 2026-11-09)—— 这些 ETF 进了
    分钟线归档面(宽基脉搏线 ETF 基线),不认它们就会以 `stock` 落库(本模块头那张表的「ETF 被当成个股」)。
    仍是显式名单(文件里逐只列),不是猜码形;读失败 ⇒ 空(只少这一份 · 照 `ETF_CODES` 判)。"""
    try:
        from src.core.etf_line_map import etf_map

        return frozenset(etf_map())
    except Exception:  # noqa: BLE001
        return frozenset()
