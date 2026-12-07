"""iFinD 配额可见性(DEC-161 E2 起源 · 2026-08-29 夜 A3 重写)· **对实盘取数是信号灯,不是闸;对历史回补有一条上限**

## 本模块 2026-08-29 夜发生了什么(读这一段就够)

A3「6 个 API 的配额池归属」原计划是**各真调一次看服务器扣哪个池**。真调时先 dump 了
原始响应头与 body,顺手发现两件此前全系统都不知道的事,而它们把本模块**整个前提**推翻了:

1. **服务器每条响应都自带 `dataVol`** = 该次调用的真实计费单元格数;
2. **存在 `get_data_volume` 接口**,返回**账号六个配额池**各自的 usage / limit / ratio,
   **自身零消耗**(实测:调用前后六池全零变动)。

拿它做受控实验(调用前读六池 → 调一次 → 再读六池 → 看哪个池动了多少),
A3 当场全部定死,同时测出三条推翻旧认知的事实:

| 旧认知 | 实测 |
|---|---|
| 池有 **2** 个(行情 1.5 亿 / 基础 500 万) | **6** 个 —— EDB / 公告 / 公告下载 / 专题各有独立池,`noticeDownLoadStat` 仅 **100/日**(2026-10-04 订正 · 读数同周内会下降 = 日窗口)、`SpecialDataStat` 仅 **2 万/周** |
| `_AMPLIFY=220`:ths_rq 服务器侧放大 220 倍计费 | **测伪** · THS_RQ 单码单指标 → `QuotesDataStat` 恰好 **+1** |
| 本地账本 27.5M / 1.5 亿 = **17.7%**,余量充足 | 服务器同一时刻 **134,491,876 / 150,000,000 = 89.66%** |

🔴 **最后一行是本轮最贵的一条**:本地账本比真值**低 5 倍**,而**偏差方向永远是偏低** ——
一盏为「额度快见底了」而建的信号灯,结构上只会告诉你「还早得很」。

**真因不是系数不准,是账本本身在丢写**:文件账本走 read-modify-write + last-writer-wins,
且 Windows 上并发 `os.replace` 会抛 `PermissionError`,被 `except Exception: warning` 咽掉。
定向实测(16 线程 × 400 次 ×1 cell):**账本只记到 24,丢 94%**。
🔑 这是本轮反复在治的那个形态的极端样本:**没有任何一次报错,日志只是 warning,
数就那么低下去了** ——「这段代码失败的时候,谁会知道?」答案是:没有人。

⇒ **本地估算账本已整条删除**(物理删除,不是标退役 —— 同 `is_quota_tripped` 的先例:
留一个坏掉的计数器,下一轮会有人把它重新读起来)。配额用量的**唯一真相 = 服务器**
(`ifind_http.ths_get_data_volume()`),18:20 运维日报直接报它。

## 本模块现在还剩什么

- `API_POOL` —— A3 的**实测结论表**(哪个 API 扣哪个池 · 受控实验得出,不是猜)
- `server_pool_usage` —— 服务器六池用量(唯一真相)
- `live_reserve_points` / `history_spend_ceiling` —— 历史回补上限 = 周配额 − 到下周一 00:00 实盘预留(`#693`)
- `_quota_week_start` —— DEC-162 P3-8 钦定的(略)(周一 00:00)

「endgame iFinD 接管次数」日计数与它的 JSON 账本文件已随 DEC-230 D1 删除(2026-09-17):
尾盘快照改 iFinD 单源后不再有「免费链全挂才接管」这件事,计数没有主语。

## 用量高 / 烧穿时的现行处置(DEC-230 iFinD 唯一主源 · §8.2 `#686` 账户不升级)

用户 2026-08-29 拍板(略)**不变** ⇒
**不收紧实盘取数、没有预先熔断**(那道闸 2026-08-29 夜已整条删除:跳过 iFinD ⇒ 落免费源 ⇒ 换口径,
方向与单一主源治理相反)。变的是「烧穿之后怎么办」—— 已经没有可换之源,账户也不升级:
- **基础池**(500 万/周)真断供:15:30 收盘写方照写收盘行、估值两表整表不写;17:20 / 19:20
  `job_basic_pool_fallback` 用 tushare **只写认证列**回落(行标 tushare · 拉红),周一重置后 06:30
  `morning_backfill` 按 iFinD 覆盖(DEC-231)。
- **行情池**(N 亿/周)不设备用:盘中报价 / 扳机只走 iFinD,靠历史回补让出「到下周一实盘预留」保护
  (`#693` · 本模块 `live_reserve_points`)。
- **没有比例封顶**(用户 2026-09-17:(略)是自己压低上限)—— 回补用到「周配额 − 实盘预留」才停。
真烧穿是服务器侧的事实(基础池 -4301 · -4302 时 `ifind_http._log_quota_reconciliation` 摆六池真值),不是预判。
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn

logger = get_logger("fetch")

# ══════════════════════════════════════════════════════════════════════════
# A3 实测结论 · API → 配额池(2026-08-29 夜 · 受控实验:调用前后读服务器六池计数器)
#
# 🔑 **这张表是「测出来的」不是「猜出来的」** —— 每一行都对应一次
#    「读六池 → 调一次 → 再读六池 → 看哪个池动了多少」,且变动量恰好等于响应里的 `dataVol`。
#    此前 6 个 API 归 `unknown` 而被「同时压两个池」保守处理,现在全部定死。
#
# ⚠️ 两个 **零消耗** 的意外发现:
#    · `THS_WC`(问财)dataVol=246 而**六池全零变动** ⇒ 不计任何数据池;
#      🔴 2026-11-06 订正(审计 `AUDIT-2026-11-06-data-fetch-inventory.md` §3.1):**不是所有问法都零变动** ——
#      筹码分布 / 龙虎榜两类问法实扣行情池(dataVol 的 160~700 倍 · 本周约 6,727 万点);A3 当年测的那条恰是不扣的那类。
#      ⇒ 下表 `THS_WC: FREE` 只是「不知道问法时」的默认归池,**台账不按它记**:`ifind_http.ths_wc` 每次调用前后读六池记差值。
#    · `THS_GET_TRADE_DATES` dataVol=0,485 行也零变动 ⇒ 交易日历免费。
#    ⇒ 「换 iFinD 主源会不会烧配额」这个顾虑,对**交易日历**这一条**结构上不存在**。
# ══════════════════════════════════════════════════════════════════════════

#: 服务器侧六个池的键名 —— **唯一词汇表**(别在别处另起中文别名)
QUOTE_POOL = "QuotesDataStat"
BASIC_POOL = "BasicDataStat"
EDB_POOL = "EDBDataStat"
NOTICE_POOL = "noticeData"
NOTICE_DOWNLOAD_POOL = "noticeDownLoadStat"
SPECIAL_POOL = "SpecialDataStat"

#: 池 → 中文标签(只用于卡面显示 · 键名仍以服务器为准)
POOL_LABELS: dict[str, str] = {
    QUOTE_POOL: "行情",
    BASIC_POOL: "基础数据",
    EDB_POOL: "经济数据库",
    NOTICE_POOL: "公告",
    NOTICE_DOWNLOAD_POOL: "公告PDF下载",
    SPECIAL_POOL: "专题数据",
}

#: 零消耗哨兵 —— 实测不计入任何池
FREE = "free"

#: API → 池(A3 实测 · 2026-08-29)
API_POOL: dict[str, str] = {
    # 行情池(1.5 亿/周)
    "THS_RQ": QUOTE_POOL,
    "THS_HQ": QUOTE_POOL,
    "THS_DS": QUOTE_POOL,
    "THS_SNAP_SHOT": QUOTE_POOL,
    # 基础数据池(500 万/周)—— ⚠️ `THS_DP` 实测走这里,**不是** `SpecialDataStat`
    "THS_BD": BASIC_POOL,
    "THS_DR": BASIC_POOL,
    "THS_DP": BASIC_POOL,
    # 独立池
    "THS_EDB": EDB_POOL,  # 500 万/周 · **不占基础数据池**
    "THS_REPORT_QUERY": NOTICE_POOL,  # 100 万/周 · 17:15 公司公告 job
    # 零消耗(= 不扣这六个 API 可见池)
    # ⚠️ 问财不是没有额度:它另有按次计的网页池(15,000 次/周 · DEC-230 §6.1),
    #    `get_data_volume` 结构上照不到那个池(B4-8)⇒ 用量读数是本仓自计的 `ifind_wc_call_daily`。
    # 🔴 2026-11-06(审计 A12 / B1):问财是**按问法**计费,不是按 API 名 —— 这里的 FREE 只是默认归池(回补预算闸据它不拦问财);
    #    逐调用台账按服务器六池调用前后差值记(`ifind_http.ths_wc` → `_meter_wc` · 行上 `metering` / `attribution`)。
    "THS_WC": FREE,
    "THS_GET_TRADE_DATES": FREE,
}

#: 任一池用量达此比例即卡面拉红(沿用 18:20 卡原有的 80% · 不是新拍的数)
POOL_HOT_RATIO = 0.80


#: 行情池每个剩余**交易日**的实盘预留(点)· 判据登记 `quote_quota_guard.LIVE_RESERVE_QUOTE_PER_TRADING_DAY`(铁律 50)
#: 🔴 2026-11-06 重算(审计 A13 · 台账 `var/outputs/ifind_usage-2026110[2-5].jsonl` 现算 · 11-06 池已烧穿不计):
#:   实盘面最大日 7,180,018(11-05 台账行情池合计 20,393,512 − 盘后大单 11,222,352 − 分钟线回补 1,991,142;
#:     11-02 / 03 / 04 = 6,460,964 / 6,829,370 / 6,341,356 · 其中盘中报价单出口每天约 510 万)
#:   + 盘后主动买卖差新取数面 88 只 × 17,737 = 1,560,856(16:30 就绪包要印的票约 73 只〔11-06 现查〕+ 开盘前补约 15 只;
#:     每只每日 17,737 点 = 本周 43,029,352 ÷ 2,426 票日)
#:   + 台账外未归因日均 1,028,371(审计 §3.1 ④ 5,141,857 ÷ 5)
#:   = 9,769,245 ⇒ 取整 **10,000,000**。筹码 / 龙虎榜问财随 11-06 拍板换 tushare ⇒ 不再扣行情池(其余问法逐窗对平)、不计;
#:   16:40 分钟线补缺属回补、自己受本判据管,不计入。实际读数看 18:20 日报【iFinD 配额】预留行。
#:   旧值 8,000,000(2026-09-17 `#693`:按当时落库行数估 scheduler 实盘面约 300 万点 × 2 + 余量 —— 没有逐调用账,
#:   漏了盘中报价单出口每天约 510 万,也不知道筹码 / 龙虎榜问财实扣)
LIVE_RESERVE_QUOTE_PER_TRADING_DAY = 10_000_000
#: 每个剩余**交易日**给日更与盘中实盘预留的点数(按池 · 没列的池不预留)
#: - 行情池:见上 `LIVE_RESERVE_QUOTE_PER_TRADING_DAY`
#: - 基础池 15 万:收盘估值约 6 万 + 资金流个股约 5 万 + 板块 / 申万目录与宽基成分
LIVE_RESERVE_PER_TRADING_DAY: dict[str, int] = {
    QUOTE_POOL: LIVE_RESERVE_QUOTE_PER_TRADING_DAY,
    BASIC_POOL: 150_000,
}
#: 每个剩余**非交易日**的预留:周日产业链深研 11:00 / 周会 20:30 调 iFinD 报价工具(铁律 12 市值 / PE 真核)·
#: 每日 18:05 MCP 工具真调探针(概念板块成分 `p03291` 2026-09-27 起改周一 00:40 · 配额重置后跑 ⇒ 不再占本周预留)
LIVE_RESERVE_PER_OFF_DAY: dict[str, int] = {QUOTE_POOL: 1_000_000, BASIC_POOL: 100_000}
#: 交易日当天的实盘面在收盘后基本花完(盘中各槽 09:15~15:00)⇒ 这之前开跑的回补要把今天也算进预留
LIVE_DAY_DONE_AT = time(15, 5)


def _is_trading_day_or_weekday(d: date) -> bool:
    """交易日历读不到(CLI 进程未加载)⇒ 按周一至周五算 —— 节假日多留预留,是护实盘的方向."""
    try:
        from src.calendar import is_trading_day

        return bool(is_trading_day(d))
    except Exception:  # noqa: BLE001 · 读不到日历不许让回补崩,也不许少留预留
        return d.weekday() < 5


def _remaining_days(now: datetime) -> tuple[int, int]:
    """到下周一 00:00(配额重置)为止还要预留的 `(交易日数, 非交易日数)`.

    今天:交易日且未收盘(`LIVE_DAY_DONE_AT` 前)算一个交易日;非交易日整天都算(周日深研 / 周会在白天到晚上)。
    """
    today = now.date()
    trading = off = 0
    if _is_trading_day_or_weekday(today):
        trading += now.time() < LIVE_DAY_DONE_AT
    else:
        off += 1
    d = today + timedelta(days=1)
    while d.weekday() != 0:  # 到下周一为止(不含)
        if _is_trading_day_or_weekday(d):
            trading += 1
        else:
            off += 1
        d += timedelta(days=1)
    return trading, off


def live_reserve_days(now: datetime | None = None) -> int:
    """本配额周还要给实盘预留的**交易日**数(卡面「本周剩余 N 个交易日」读它)."""
    return _remaining_days(now or now_cn())[0]


def live_reserve_points(pool: str, now: datetime | None = None) -> int:
    """到下周一 00:00 为止本池还要留给实盘的点数 = 剩余交易日 × 交易日预留 + 剩余非交易日 × 非交易日预留."""
    trading, off = _remaining_days(now or now_cn())
    return trading * LIVE_RESERVE_PER_TRADING_DAY.get(pool, 0) + off * LIVE_RESERVE_PER_OFF_DAY.get(
        pool, 0
    )


def history_spend_ceiling(pool: str, limit: int, *, reserve: int) -> int:
    """历史回补在本池最多用到的**累计用量**(纯函数)= 周配额 − 实盘预留;不为负 · **没有比例封顶**(用户 09-17)."""
    return max(int(limit) - max(int(reserve), 0), 0)


def pool_of(api_name: str) -> str:
    """API → 配额池(A3 实测表)· 认不出返 `unknown`.

    ⚠️ 调用点会传 `"THS_DP p03425"`(`ifind_supplement`)、`"dp_quota_probe"` 这类**带后缀**
    的名字 —— 按第一个空格前的 token 归一化,否则它们会全落 `unknown`
    (那正是 2026-08-29 之前 `by_pool` 里 `unknown` 一直不为零的原因之一)。
    """
    raw = str(api_name or "").strip()
    key = raw.split(" ", 1)[0].upper()
    if key in API_POOL:
        return API_POOL[key]
    if raw.lower().startswith("dp_quota_probe"):
        return BASIC_POOL
    if raw.lower().startswith("quote_quota_probe"):
        return QUOTE_POOL
    return "unknown"


def server_pool_usage() -> dict[str, dict[str, Any]]:
    """**配额用量唯一真相** = 服务器侧六池(零消耗一次调用).

    返回 `{pool: {"usage", "limit", "ratio", "pct"}}`;拿不到时返 `{}` ——
    🔴 **返空表示「读不到」,绝不返回一个本地估的数冒充它**:
    上一版就是拿本地估算冒充用量,结果 89.66% 被显示成 17.7%。
    **一个读不到的数要看起来像读不到。**
    """
    from src.fetch.ifind_http import ths_get_data_volume

    pools = ths_get_data_volume()
    out: dict[str, dict[str, Any]] = {}
    for k, v in pools.items():
        limit = int(v.get("limit") or 0)
        usage = int(v.get("usage") or 0)
        out[k] = {
            "usage": usage,
            "limit": limit,
            "ratio": v.get("ratio") or "",
            "pct": (usage / limit * 100) if limit else 0.0,
        }
    return out


def _quota_week_start(today: date | None = None) -> str:
    """quote 周配额窗起点 = 最近一个**周一**(同花顺官网明文:每周一 00:00 清零).

    ## 为什么 2026-08-17 从周六锚改成周一锚(ISSUE-0813F ① · 三重证据)

    1. **官网明文**(2026-08-13 用户提供用量页截图):「试用和正式账号:数据统一会在
       **每周周一的 00:00** 进行清零」⇒ likely → **confirmed**,悬了一个多月的 E3 就此结清,
       **无需致电 952555**。
    2. **代码自带的定案实验真跑出了结果**,只是没人回头读:台账写「周六探针通过 ⇒ 周六锚成立;
       周六仍 -4302、周一通过 ⇒ 周一重置」。`alert_history` 真值 —— 08-14 / 08-15(周六)/
       08-16(周日)三次 08:00 探针**全部 -4302**,而 2026-08-17 02:22 真调返 `ok`。
    3. **错的方向最坏**(不是"早晚半天"):周六 00:00 把账本清零、而真实配额要到周一才恢复
       ⇒ **周六周日两天的用量被记进一个"假新窗"**,熔断闸在最该护盘的窗口完全失明。
       实证:2026-08-15~16 账本显示 N cells(阈值的 N)= 一切正常,
       而服务器同一时刻在回「本周已超 1.5 亿」。**账本与服务器差 40 倍以上,
       而账本是熔断闸的唯一输入。**

    ⚠️ 这条曾被 ISSUE-0813F 结案时连带埋掉:结案只处理了 ③(致电)④(L2 独立配额)两条撤销项,
    而 ① 是一条**已 confirmed 的待改项**,随着标题划线一起消失。
    更要命的是结案理由引用的「本周 3.5% / 阈值」**正是这个 bug 产出的数** ——
    用错窗口的读数,论证了"用量没问题、可以结案"。

    weekday(): Mon=0..Sun=6 ⇒ 最近周一 = d - weekday()。
    ⚠️ DEC-162 P3-8 曾钦定(略)——**该地位不变**,
    变的只是锚点本身;`ifind_token_monitor._alert_quote_quota_exhausted` 卡文案同批改周一。
    ⚠️ DEC-195 钦定(2026-08-17)· 锚点周六 → 周一 · 官网明文 + 双向探针实证
    重大变更需用户当场拍板 · 不允许凭感觉改回
    详见 docs/decisions/DEC-195-weekend-full-audit-and-false-green-sweep-2026-08-17.md
    """
    d = today or today_cn()
    return (d - timedelta(days=d.weekday())).isoformat()


# ══════════════════════════════════════════════════════════════════════════
# 🔴 **本地单元格账本已整条删除**(2026-08-29 夜 A3 · 物理删除不是标退役)
#
# 删的是:`_AMPLIFY` / `estimate_rq_cells` / `record_rq_cells` /
#        `record_measured_cells` / `estimated_weekly_cells` / `pool_usage` /
#        `QUOTE_WEEKLY_QUOTA` / `BASIC_WEEKLY_QUOTA` / `BASIC_QUOTA_THRESHOLD` /
#        `DEFAULT_QUOTA_THRESHOLD` / `POOLS` / `by_pool` 账本字段。
#
# 两条独立的死因,任何一条单独成立都足以删:
#   ① **测伪** —— `_AMPLIFY=220` 假设 ths_rq 服务器侧放大 220 倍计费;真调实测
#      单码单指标 `QuotesDataStat` **恰好 +1**。系数不是不准,是不存在。
#   ② **结构性丢写** —— 文件账本 read-modify-write + last-writer-wins,
#      Windows 并发 `os.replace` 抛 `PermissionError` 被 `except` 咽掉;
#      16 线程 ×400 次 ×1 cell 实测**只记到 24(丢 94%)**。
#      ⇒ 它记出来的永远是一个**偏低且不可知偏多少**的数。
#
# ⚠️ **不要因为「留个本地兜底更稳妥」把它加回来**:配额用量读不到时,
#    正确表现是**说读不到**(`server_pool_usage()` 返 `{}`),不是给一个估的数 ——
#    上一版正是拿估算冒充真值,把 89.66% 显示成了 17.7%。
#
# 想要「哪个 API 烧的」这一维:服务器不给分 API,但**每条响应自带 `dataVol`**,
# `ifind_http._call_api` 已按 `api_name` + `dataVol` 打 debug 日志(无状态 · 无竞态)。
# 真要做持久归因,载体应当是 PG 追加写,**不是这个 JSON 文件**。
# ══════════════════════════════════════════════════════════════════════════




__all__ = [
    "API_POOL",
    "BASIC_POOL",
    "EDB_POOL",
    "FREE",
    "LIVE_DAY_DONE_AT",
    "LIVE_RESERVE_PER_OFF_DAY",
    "LIVE_RESERVE_QUOTE_PER_TRADING_DAY",
    "LIVE_RESERVE_PER_TRADING_DAY",
    "NOTICE_DOWNLOAD_POOL",
    "NOTICE_POOL",
    "POOL_HOT_RATIO",
    "POOL_LABELS",
    "QUOTE_POOL",
    "SPECIAL_POOL",
    "history_spend_ceiling",
    "live_reserve_days",
    "live_reserve_points",
    "pool_of",
    "server_pool_usage",
]
