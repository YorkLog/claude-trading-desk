"""主力资金口径的单一真相(PLAN 1.13 · DEC-210 · 审计 L5 F-01)

## 为什么需要这个模块

2026-09-02 开放审计现查:`individual_capital_flow_daily.main_net_inflow` 这一列里
**同时躺着两种定义** —— 东财 em 的「主力净额」与同花顺的「净额」兜底值
(写口 `intel_jobs.py` ths 兜底分支只写这一列,判据 `close_price IS NULL`)。
自 2026-08-17 起该表**≈100% 是 ths 兜底行**(08-21~09-02 逐日 100%)。

它与「超大+大」的关系不是精度问题,是**两个不同的量**。
🔑 **「分歧有多大」这个数的单一真相就在下面这三行**(此前 `evidence_pack` 写 23.1%、
本处写 25.5%,窗口不同各写各的 ⇒ 已把别处全部改成指向这里,别再复制):
- 近 60 交易日 13,895 行:与「超大+大」**符号相反 25.5%**(@2026-09-02 现查)
- 近 30 日与 tushare 镜像同码同日 4,302 行:**符号相反 34.5%**;
  而「超大+大」vs tushare 只有 5.8%
- 单例:XXXXXX @2026-08-14 两档和 **N 亿** 而源值 **N 亿**(同一天,符号完全相反)

而四处读方(红旗 em 腿 20 日窗 z / F0「兑现线索·筹·主20」/ kill④ 资金腿 /
做T 参数包)都在读这一列,并各自以为自己读的是「主力」。

## 唯一定义

> **主力 = 超大单 + 大单**(DEC-173 批4 拍板 · 数据 = iFinD p02026 特大单净额 + 大单净额 · DEC-230 D2)

**缺档就缺(`NULL`),不许退回源值** —— 退回去就等于把两种定义又拼回同一列,
而下游没有任何东西看得出这一行走的是哪一种。

现查支撑(2026-09-17 · 只读生产):iFinD「大单净额(DDE)」与「特大 + 大」逐行相等
(09-01 起 63,410 / 63,410 行差 ≤1 元、符号相反 0)⇒ 在 iFinD 上本定义与源值是同一个数,
显式两档相加是**把口径写明白**。唯一写方 `src/fetch/ifind_capflow.py`;北交所 / 老三板 iFinD 不给分档 ⇒ 不落行。

⚠️ 重大变更需用户当场拍板 · 不允许凭感觉改回源值(铁律 11)。

## 不属于本口径的同名列(铁律 36.4 #4:同名不同物)

`concept_flow_history` / `industry_flow_history` 的 **`main_net_inflow_yi`** 是**板块级**
读数(成分股 iFinD 主力净额求和 · 单位亿元),另一张表、另一批读方
(`direction_health` / `sector_state` / `query_intraday` 板块段)。**不在本模块管辖内**,
按命中数批量替换它才是回归。
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "DC_FILL_CALIBER_NOTE",
    "DC_FILL_COUNT_SQL",
    "DC_FILL_VENDOR",
    "DC_BJ_VENDOR",
    "DC_READ_VENDORS",
    "FLOW_READ_VENDORS_SQL",
    "MAIN_NET_INFLOW_SQL",
    "MAIN_NET_UNIFIED_COL",
    "dc_fill_note",
]

#: 「主力净额」的唯一 SQL 表达式(两档任一为 NULL ⇒ 整体 NULL = 诚实缺位)。
#: 用法:f-string 插进读方 SQL,不要就地重写 —— 重写一次就是又一个口径。
MAIN_NET_INFLOW_SQL = "(super_large_net_inflow + large_net_inflow)"

#: 对外(MCP / 卡面 / 证据包)统一的列名 —— 与源值列 `main_net_inflow` 并排出现时,
#: 读的人必须一眼看出哪个是权威口径。
MAIN_NET_UNIFIED_COL = "main_net_unified"


#: 补位行的行标
DC_FILL_VENDOR = "dc_fill"
#: 北交所票的东财行行标(2026-10-31 · 数据彻查 T4):iFinD 这张表**常年没有北交所行**(现查 10-20~30 0 行 vs 354 只有行情)⇒ 北交所票每天由东财写。
#: 🔴 不能借 `dc_fill`:`upsert_individual` 落 iFinD 整日行时按日整删 `dc_fill`,而北交所没有 iFinD 行可换回,借用 = 每天被删光;
#:    `dc_fill` 还进大盘求和与「断供补位」判据,北交所行不是断供。
DC_BJ_VENDOR = "dc_bj"
#: 读方判「这一行是东财口径」(卡面印「含东财替代」)—— 两种行都算
DC_READ_VENDORS: frozenset[str] = frozenset({DC_FILL_VENDOR, DC_BJ_VENDOR})

#: 个股资金流**读方**的来源条件(iFinD 行 + 断供日东财补位行)· f-string 插进读方 SQL(表不带别名时用)
FLOW_READ_VENDORS_SQL = "source_vendor IN ('ifind', 'dc_fill', 'dc_bj')"

#: 读方数「窗口里东财补位几天」的聚合式(配 GROUP BY 或窗口用)
DC_FILL_COUNT_SQL = "count(*) FILTER (WHERE source_vendor IN ('dc_fill', 'dc_bj'))"

#: 补位行的口径说明(MCP 逐行附 · 证据包 / 深页同一句的长版)
DC_FILL_CALIBER_NOTE = (
    "东财口径补位行(iFinD 断供日 · 同一批票 · 个股层对账相关 0.973 / 符号一致 91% / 量级差约 9% · "
    "iFinD 回补后自动换回 · DEC-254;北交所票 iFinD 无此数据 · 常年东财口径 `dc_bj`)"
)


def dc_fill_note(n: Any) -> str:
    """「含东财替代N日」—— 全系统同一句(证据包 / 主线页 / 点火榜 / 周期读数 / 红旗 / 扳机卡);0 或 None ⇒ 空串."""
    try:
        k = int(n or 0)
    except (TypeError, ValueError):
        return ""
    return f"含东财替代{k}日" if k > 0 else ""
