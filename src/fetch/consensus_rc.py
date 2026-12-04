"""券商盈利预测明细(tushare `report_rc`)· 一致预期上修的真时序源(2026-08-11)

## 它解决什么(设计意图 · 别只当"又一张表")

🔴 **DEC-263 E2(2026-10-03)已证伪「上修 = 早期信号」**:本库检验首家上修后 20 日 −1.27% vs 基准 −0.53%(n=1,367)——
上修 / 下修是**叙事成熟度**(卖方温度计 `sellside_stage`),不是早期信号;早期信号引 `accumulate_sig` 机构脚印。
本模块仍产券商级上修 / 下修读数(温度计的料),下面是建表时的原始动机(当时把它列为头号早期信号),留作背景:数据层此前只有
`consensus_history` 的**每周自拍快照**(2026-05-06 起 · 3 个月 · 314 票 · 无券商维)。
自拍快照只能回答「本周均值比上周高了吗」;**回答不了**:
- **哪一家券商先动的**(当时假设首家上修领先一致预期均值 2-6 周 —— 已被 DEC-263 E2 证伪,不当领先信号用)
- 上修幅度在该票历史上的分位
- 上修后 t5/t20 超额是多少 ⇒ **这是把它从"信息面"变成"可验证闸门"的唯一路径**

## 真调实测(2026-08-11 · 决定本模块的架构)

| 项 | 实测 | 对架构的含义 |
|---|---|---|
| 单次行数上限 | 跨 30 天全市场 → **5,000 行**(948 票) | **必须分片**,否则静默截断 |
| 按日拉 | `report_date=20260807` → 195 行 / 47 票 | 日更一次即可,量很小 |
| 历史深度 | XXXXXX 2022-07 → 253 行 | 可回补 ≥4 年 |
| 限频 | 🔴 **2026-08-11 当时的实测是 10 次/天(账户积分档低)· 现状(2026-10-30 真调):10000 积分以上无总量限,`report_rc` 当日连调 14/14 全通** | 下面「回补架构」的 10 次/天前提**已失效**(drip 的片数 / sleep 是保守旧值,补深度另批做)|
| 历史深度 | 2022 / 2023 / 2024 单日真调**都有数**(2026-10-30);表最早 2025-08-01 是**回补边界**(`BACKFILL_START`),不是源端能力边界 | 回补可一次补深 —— 一致预期补 4 年 |

🔴 **限频读了四次才读对(本模块最贵的一条 · 以下是 2026-08-11 当时的读法,留作方法教训,数字已被现状取代)**:
1. 首轮探针 → `频率超限(1次/分钟)` —— 那是**分钟级限流器**先响
2. 连续调用 → `频率超限(10次/小时)` —— 以为找到真值,把分片从 7 天改 14 天
3. 20 分钟内 3 次仍全拒 → 直调看完整回执:**`频率超限(10次/天)`**
4. ⇒ 当时的结论「一次性长跑回补在架构上不成立」:1 年 = 26 片 ÷ 10/天 = 3 天(原定 4 年 = 105 片 = 11 天)—— **该结论的前提(10 次/天)已于积分升级后消失**

**每一层限流器都会先于更紧的那层响应,所以读到的第一个数字几乎必然是错的。**
正确做法:**连续施压直到报数稳定**,再定架构。🔑 **反面教训(2026-10-30)**:稳定报数也有保质期 —— 账户积分档一变,
「限频」就从能力边界变回了可忽略的约束,而架构、常量与注释还按旧数字运行。这条已写进
`docs/audits/PAID-SOURCE-INTERFACE-MATRIX-2026-08-11.md` 复查清单。

## 回补架构(2026-08-11 被 10 次/天 逼出来的形态 · 该前提已失效,见上表)

**不是一次性长跑,是自管理的日度 drip**:`job_consensus_rc_backfill_drip`(每日 20:10)
每天推进 `BACKFILL_DRIP_CHUNKS` 片、**从近往远**,直到起点。约 **4 个自然日**跑完 1 年。
- 断点续跑靠**表自身**(查 `min(report_date)` 就知道补到哪了),**不需要额外的进度表**
- 日更 job 占 1 次/天 ⇒ drip 只用 8 片,留 1 次余量给 ad-hoc 排查
- 幂等 ⇒ 重复跑零副作用;跑完自动空转(检测到已达起点即 no-op)

⚠️ **5,000 行是"疑似上限"**:tushare 不返回截断标记。故本模块**分片 + 两级抬旗**
(≥4,500 warning / ≥5,000 error),不假装拉全了 —— 静默截断比拿不到更坏(DEC-173 §16 同族)。

## 谁写 / 谁读 / 怎么用

- 写 = 本模块:`job_consensus_rc_daily`(北京 19:50 · LHB 等 EOD 数据齐之后)+ `backfill_range`
- 读 = MCP `query_consensus_revision`(query-intraday)· 覆盖流水线档案估值锚 ·
       周日 `industry_chain_research` Phase 0a
- 用 = 叙事温度计(2026-10-03 按 DEC-263 E2 改读法 · DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367 ⇒ 卖方追认已发生的价格,不是早期信号);
       原「资金流入 ∧ 上修 = 吸筹」读法作废,吸筹 / 派发看博弈表建仓 / 派发签名。

🔴 **纪律**:本表**只进信息面,不进任何闸** —— 直到双集合检验做完(见 DEC-177 验收判据)。
"""

from __future__ import annotations

import time
from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: tushare `report_rc` 单次疑似行数上限(真测跨 30 天全市场恰好 5,000)
CHUNK_ROW_CAP = 5000

#: 分片跨度(天)· 真测 30 天 = 5,000 行触顶;14 天 ≈ 2,730 行(1.8 倍余量)
#: 取 14 而不是 7:限频是 10 次/小时,片越碎总时长越长(7 天 → 21h / 14 天 → 10.8h)
CHUNK_DAYS = 14

#: 限频 **10 次/天** 是 2026-08-11 的旧报数 —— 2026-10-30 现状:10000 积分以上无总量限(当日真调 14/14)· 下面三个常量按旧数字写,
#: 补深度时直接放大 `BACKFILL_DRIP_CHUNKS` / 缩 `CHUNK_DAYS` 即可(见模块头注)· drip 模式下片间不需要长 sleep
RATE_SLEEP_S = 5

#: drip 每日推进片数(日更 job 占 1 次,留 1 次余量给 ad-hoc 排查 ⇒ 10 − 2 = 8)
# 🔴 2026-08-19 B4 治本:8→7。原「8 片 + 日更 1 = 9 ≤ 10」按自然日算,而 tushare 限频是
#   **滚动 24h 窗** ⇒ 昨晚 drip(20:10 起)的调用在今天 19:50 日更时仍在窗内,叠加即超限
#   (08-11 / 08-18 两个真实撞限:日更 19:50 连续被拒)。7 片 ⇒ 窗内最坏 7+1+1(ad-hoc)= 9。
BACKFILL_DRIP_CHUNKS = 7

BACKFILL_START = date_type(2025, 8, 1)

#: 命中此行数即认为分片过大(距 CHUNK_ROW_CAP 留 10% 预警带)· 抬旗提示缩片重拉
CHUNK_WARN_ROWS = 4500

_PRO: Any = None

_INSERT = """
    INSERT INTO consensus_report_rc
        (ts_code, report_date, org_name, quarter, stock_name, author_name, report_title,
         report_type, classify, eps, np, op_rt, op_pr, tp, max_price, min_price,
         pe, roe, ev_ebitda, rd, rating, source_vendor)
    VALUES (%(ts_code)s, %(report_date)s, %(org_name)s, %(quarter)s, %(stock_name)s,
            %(author_name)s, %(report_title)s, %(report_type)s, %(classify)s, %(eps)s,
            %(np)s, %(op_rt)s, %(op_pr)s, %(tp)s, %(max_price)s, %(min_price)s,
            %(pe)s, %(roe)s, %(ev_ebitda)s, %(rd)s, %(rating)s, 'tushare')
    ON CONFLICT (ts_code, report_date, org_name, quarter) DO UPDATE SET
        eps = EXCLUDED.eps, np = EXCLUDED.np, op_rt = EXCLUDED.op_rt, op_pr = EXCLUDED.op_pr,
        tp = EXCLUDED.tp, max_price = EXCLUDED.max_price, min_price = EXCLUDED.min_price,
        pe = EXCLUDED.pe, roe = EXCLUDED.roe, ev_ebitda = EXCLUDED.ev_ebitda,
        rd = EXCLUDED.rd, rating = EXCLUDED.rating, report_title = EXCLUDED.report_title
"""

_NUM_COLS = (
    "eps",
    "np",
    "op_rt",
    "op_pr",
    "tp",
    "max_price",
    "min_price",
    "pe",
    "roe",
    "ev_ebitda",
    "rd",
)
_TXT_COLS = ("stock_name", "author_name", "report_title", "report_type", "classify", "rating")


def _ensure_pro() -> Any:
    global _PRO
    if _PRO is None:
        from src.fetch.tushare_endpoint import pro_api

        _PRO = pro_api(get_secret("tushare_token"))
    return _PRO


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN → None


def _txt(v: Any) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s or None


def _to_date(v: Any) -> date_type | None:
    s = str(v or "").strip()
    if len(s) != 8 or not s.isdigit():
        return None
    try:
        return date_type(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        return None


def rows_to_payload(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """tushare 行 → INSERT payload · 返 (payload, dropped)。PK 任一为空即丢弃并计数。"""
    payload: list[dict[str, Any]] = []
    dropped = 0
    for r in records:
        code = str(r.get("ts_code") or "").split(".")[0]
        rd = _to_date(r.get("report_date"))
        org = _txt(r.get("org_name"))
        qt = _txt(r.get("quarter"))
        if not (code and rd and org and qt):
            dropped += 1
            continue
        row: dict[str, Any] = {"ts_code": code, "report_date": rd, "org_name": org, "quarter": qt}
        for c in _TXT_COLS:
            row[c] = _txt(r.get(c))
        for c in _NUM_COLS:
            row[c] = _num(r.get(c))
        payload.append(row)
    return payload, dropped


def _write(payload: list[dict[str, Any]]) -> int:
    if not payload:
        return 0
    with db_session() as conn, conn.cursor() as cur:
        cur.executemany(_INSERT, payload)
        conn.commit()
    return len(payload)


#: 限频错误的识别串(tushare 中文回执)· 命中 = 该片**没拉到**,必须重试而不是记账走人
_RATE_LIMIT_MARKERS = ("频率超限", "每分钟", "每小时")

#: 限频重试次数与退避(10 次/小时 ⇒ 退避必须以分钟计,秒级重试只会继续撞墙)
#: 🔴 **退避必须递增**(2026-08-11 施工中实测修正):固定 400s 在**滚动小时窗**下会一直贴着
#:    限流边界打 —— 每次重试自己又占一个槽位,窗口永远清不空(实测连撞 4 次 25 分钟零进展)。
#:    递增退避(400/800/1200/…)保证第 2-3 次重试时已跨过整个小时窗。
RATE_RETRY_MAX = 6
RATE_RETRY_BACKOFF_S = 400


def _is_rate_limited(msg: str) -> bool:
    return any(m in msg for m in _RATE_LIMIT_MARKERS)


def fetch_window(
    start: date_type, end: date_type, *, retry_rate_limit: bool = False
) -> dict[str, Any]:
    """拉 [start, end] 的全市场研报预测明细 · 单片。**不抛**(单片隔离)。

    🔴 `retry_rate_limit=True`(回补时用):撞限频**必须重试** ——
    否则一个 10 小时的长跑会在配额耗尽时**静默留下一串空洞**,而表看起来"有数据"。
    这与「静默截断比拿不到更坏」是同一条纪律(DEC-173 §16 同族)。
    日更(`job_consensus_rc_daily`)不重试:它每天都跑,漏一次明天自然补上(回看 3 天)。
    """
    pro = _ensure_pro()
    attempts = (RATE_RETRY_MAX if retry_rate_limit else 0) + 1
    last_err = ""
    df = None
    for i in range(attempts):
        try:
            df = pro.report_rc(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
            last_err = ""
            break
        except Exception as e:  # noqa: BLE001 — 单片隔离:一片失败不毁整轮回补
            # 🔴 2026-08-19(08-18 整天 0 行复盘)· error 带异常类型 + message 前 200 字:
            #   645ms 快败时告警卡只有布尔旗,连是 token 失效还是网络断都看不出。
            last_err = f"{type(e).__name__}: {e}"[:200]
            if retry_rate_limit and _is_rate_limited(last_err) and i < attempts - 1:
                backoff = RATE_RETRY_BACKOFF_S * (i + 1)  # 递增:400 / 800 / 1200 / …
                logger.warning(
                    f"consensus_rc · {start}~{end} 撞限频(第 {i + 1}/{attempts} 次)· "
                    f"退避 {backoff}s 后重试"
                )
                time.sleep(backoff)
                continue
            break
    if last_err:
        return {
            "start": str(start),
            "end": str(end),
            "rows": 0,
            "dropped": 0,
            "chunk_maxed": False,
            "error": last_err,
        }
    records = [] if df is None else df.to_dict("records")
    payload, dropped = rows_to_payload(records)
    n = _write(payload)
    # 🔴 静默截断防线:tushare 不返回截断标记 ⇒ 只能靠行数逼近上限来推断,并如实抬旗。
    #    命中上限 = 该片**几乎肯定丢了数据**;进预警带 = 下次财报季会丢 ⇒ 两级都要看得见。
    maxed = len(records) >= CHUNK_ROW_CAP
    if maxed:
        logger.error(
            f"consensus_rc · {start}~{end} 返 {len(records)} 行命中疑似上限 {CHUNK_ROW_CAP} "
            f"⇒ **可能被静默截断**,该片需缩短跨度重拉"
        )
    elif len(records) >= CHUNK_WARN_ROWS:
        logger.warning(
            f"consensus_rc · {start}~{end} 返 {len(records)} 行进入预警带 "
            f"(≥{CHUNK_WARN_ROWS}/{CHUNK_ROW_CAP})⇒ CHUNK_DAYS 该调小"
        )
    return {
        "start": str(start),
        "end": str(end),
        "rows": n,
        "dropped": dropped,
        "chunk_maxed": maxed,
        "error": None,
    }


def _windows(
    start: date_type, end: date_type, *, newest_first: bool
) -> list[tuple[date_type, date_type]]:
    out: list[tuple[date_type, date_type]] = []
    cur = start
    while cur <= end:
        stop = min(cur + timedelta(days=CHUNK_DAYS - 1), end)
        out.append((cur, stop))
        cur = stop + timedelta(days=1)
    return list(reversed(out)) if newest_first else out


def backfill_range(
    start: date_type,
    end: date_type,
    *,
    sleep_s: float = RATE_SLEEP_S,
    newest_first: bool = True,
) -> dict[str, Any]:
    """按 `CHUNK_DAYS` 分片回补 [start, end]。限频 10 次/小时 ⇒ 每片之间 sleep。

    1 年 ≈ 26 片。中断安全:ON CONFLICT 幂等,重跑只覆盖不重复。

    🔴 `newest_first=True`(默认):**从近往远拉**。理由 —— 这是个 10 小时的长跑,
    中途被杀/断电是常态(铁律37「断连是环境常量」)。近端数据的决策价值远高于远端,
    先拿近端 ⇒ 任何时刻中断,已落的都是最有用的那一段;远端只影响双集合检验的训练集长度。
    """
    chunks: list[dict[str, Any]] = []
    total = 0
    for i, (c_start, c_end) in enumerate(_windows(start, end, newest_first=newest_first)):
        if i:
            time.sleep(sleep_s)
        res = fetch_window(c_start, c_end, retry_rate_limit=True)
        chunks.append(res)
        total += int(res["rows"])
        logger.info(
            f"consensus_rc backfill · {res['start']}~{res['end']} rows={res['rows']} "
            f"(累计 {total})" + (f" ERROR={res['error']}" if res["error"] else "")
        )
    failed = [c for c in chunks if c["error"]]
    maxed = [c for c in chunks if c["chunk_maxed"]]
    out: dict[str, Any] = {
        "window": [str(start), str(end)],
        "chunks_n": len(chunks),
        "rows": total,
        "failed_n": len(failed),
        # 🔴 失败片的**时间窗**必须原样吐出来 —— 只报个数,没人知道该补哪一段
        "failed_windows": [[c["start"], c["end"], str(c["error"])[:80]] for c in failed],
        "chunk_maxed_n": len(maxed),
        "chunk_maxed_windows": [[c["start"], c["end"]] for c in maxed],
    }
    if failed:
        logger.error(
            f"consensus_rc backfill · {len(failed)}/{len(chunks)} 片失败(重试后仍失败)"
            f"⇒ 表内这些窗口是**空洞**,不是「那段没研报」· 窗口清单见 failed_windows"
        )
    return out


def _backfill_frontier() -> date_type | None:
    """已补到哪了 = 表里最早的 `report_date`。空表返 None(还没开始)。

    🔴 **进度靠表自身,不建进度表** —— 多一张进度表就多一处会漂的真相
    (本项目已有「台账状态标记滞后于真实状态」的先例 · DEC-175 §4.5)。
    """
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("SELECT min(report_date) AS mn FROM consensus_report_rc")
        row = cur.fetchone()
    if row is None:
        return None
    v = list(row.values())[0] if isinstance(row, dict) else row[0]
    return v  # type: ignore[no-any-return]


#: 日更回看窗(天)· job_consensus_rc_daily 与 20:10 late-retry 判定共用同一窗口
DAILY_LOOKBACK_DAYS = 3


def _daily_window_start(today: date_type) -> date_type:
    """日更窗起点 = 「3 个自然日」与「同等交易日数之前」取更早者(长假不漏 · `lookback_floor`).

    🔴 2026-10-09(长假普查 A3):原 `today − 3 天` ⇒ 国庆后首日只拉 10-05 起,10-01~10-04 发布的预测明细(休市日照样
    有研报 · 09-25~27 每天 66~138 行)永久缺:drip 只往表里最早一天之前补,不补中间的洞。
    """
    from src.calendar.trade_calendar import lookback_floor

    return lookback_floor(today, DAILY_LOOKBACK_DAYS)


def _recent_daily_window_rows(today: date_type) -> int | None:
    """日更窗([today-3, today])在表内的行数 · 查询失败返 None(不阻塞 drip 主链).

    与 `_backfill_frontier` 同一条纪律:**判定靠表自身**,不读 job 结果、不建状态表 ——
    19:50 日更成没成,表里有没有行就是唯一真相。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) AS n FROM consensus_report_rc WHERE report_date >= %s",
                (_daily_window_start(today),),
            )
            row = cur.fetchone()
        if row is None:
            return None
        v = list(row.values())[0] if isinstance(row, dict) else row[0]
        return int(v)
    except Exception as e:  # noqa: BLE001 · 前置查询失败只跳过重试,绝不拖垮 drip
        logger.warning(
            f"consensus_rc · late-retry 前置查询失败(跳过重试)· {type(e).__name__}: {e!s:.120}"
        )
        return None


@scheduled_job(
    trigger="cron",
    operation="consensus_rc_backfill_drip",
    trading_day_only=False,
    hour=20,
    minute=10,
)
def job_consensus_rc_backfill_drip() -> dict[str, object]:
    """每日 20:10 · 历史回补的**日度 drip**(DEC-177 · 2026-08-11 被当时的 10 次/天 限频逼出来的架构 · 现无总量限,见模块头注)。

    每天从当前最早日期再往前推 `BACKFILL_DRIP_CHUNKS` 片。约 4 个自然日跑完 1 年。
    非交易日照跑(历史数据与交易日无关,且周末配额闲着也是闲着)。
    **跑完自动空转** —— 到达 `BACKFILL_START` 即 no-op,不需要谁记得关掉它。

    🔴 2026-08-19 · **当晚 late-retry 兜底**(08-18 该表整天 0 行复盘):19:50 日更 645ms
    快败后当晚无任何重试,表整天空洞。本 job 20:10 跑(日更后 20 分钟),先查日更窗
    行数 —— 0 行(⇒ 日更没写进任何东西)则先补当日窗再走 drip。判定靠表自身(同
    `_backfill_frontier` 纪律);重试花 1 次配额,故当晚 drip 片数 −1(保住 B4 的
    滚动 24h 窗预算:6 drip + 1 日更 + 1 重试 + 1 ad-hoc = 9 ≤ 10)。
    """
    out: dict[str, object] = {}
    today = today_cn()
    drip_chunks = BACKFILL_DRIP_CHUNKS
    if _recent_daily_window_rows(today) == 0:
        retry = fetch_window(_daily_window_start(today), today)
        drip_chunks -= 1  # 重试占了 1 次配额 · 当晚 drip 让出 1 片
        out["late_retry"] = {
            "window": [retry["start"], retry["end"]],
            "rows": retry["rows"],
            "error": retry["error"],
        }
        if retry["error"] and _is_rate_limited(str(retry["error"])):
            logger.warning(
                f"consensus_rc late-retry 撞限频(明日日更回看 {DAILY_LOOKBACK_DAYS} 天自愈)· "
                f"{retry['error']}"
            )
        elif retry["error"]:
            # 真故障(token/schema/网络)⇒ error 原文进返回 dict → soft-fail 告警带原文
            out["error"] = str(retry["error"])[:200]
            logger.error(f"consensus_rc late-retry 仍失败 · {retry['error']}")
        else:
            logger.info(
                f"consensus_rc late-retry 补回日更窗 {retry['start']}~{retry['end']} · "
                f"rows={retry['rows']}(19:50 主跑当日 0 行)"
            )
    frontier = _backfill_frontier()
    # 空表 = 还没开始 ⇒ 从今天往前补;否则从已知最早日期的前一天继续
    end = (frontier - timedelta(days=1)) if frontier else today_cn()
    if end < BACKFILL_START:
        out.update(
            {"done": True, "frontier": str(frontier), "note": "已补到目标起点 · 本 job 空转"}
        )
        return out
    start = max(BACKFILL_START, end - timedelta(days=CHUNK_DAYS * drip_chunks - 1))
    res = backfill_range(start, end, newest_first=True)
    out.update(
        {
            "done": False,
            "frontier_before": str(frontier),
            "window": res["window"],
            "rows": res["rows"],
            "failed_n": res["failed_n"],
            "failed_windows": res["failed_windows"],
        }
    )
    if res["failed_n"]:
        # 失败片 = 表里的**空洞**,不是「那段没研报」⇒ 必须看得见
        out["consensus_rc_backfill_gaps"] = True
    return out


@scheduled_job(
    trigger="cron",
    operation="consensus_rc_daily",
    trading_day_only=True,
    hour=19,
    minute=50,
    day_of_week="mon-fri",
)
def job_consensus_rc_daily() -> dict[str, object]:
    """北京 19:50 工作日 · 拉近 3 个交易日的研报预测明细(DEC-177)。

    19:50 = 与 SYSTEM_NOW「19:50 LHB 等 EOD 数据齐」同槽,晚于 tushare 晚间发布窗。
    **回看 3 天**而非仅当日:研报 `report_date` 是发布日,tushare 侧有 D+1/D+2 补录
    (与 `lookback_days` 治「晚间披露 D+1 单日拉永久漏」同一病根 · DEC-122 批1-2)。
    ON CONFLICT 幂等 ⇒ 重复拉零副作用。
    """
    today = today_cn()
    res = fetch_window(_daily_window_start(today), today)
    out: dict[str, object] = {
        "rows": res["rows"],
        "dropped": res["dropped"],
        "window": [res["start"], res["end"]],
    }
    if res["error"]:
        # 🔴 2026-08-19 B4:限频失败单独归类 —— 它是**设计内可自愈态**(本 job 回看 3 天,
        #   明天自然补上,docstring 开宗明义),不是故障。此前它走 failed ⇒ job_soft_fail
        #   每次限频都拉一张「故障」卡(08-11/08-18 两张全是它)⇒ 训练人忽略这个 key。
        #   非限频 error 仍走 failed(那才是真故障:token 失效/schema 变/网络)。
        if _is_rate_limited(str(res["error"])):
            out["consensus_rc_rate_limited"] = True
            logger.warning(f"consensus_rc 日更撞限频(设计内自愈:回看 3 天明日补)· {res['error']}")
        else:
            out["consensus_rc_failed"] = True
            # 🔴 2026-08-19 · error 原文进返回 dict:registry._detect_soft_fail 会把它拼进
            #   告警 reason(异常类型+message 前 200 字)—— 08-18 整天 0 行时告警卡只有
            #   `consensus_rc_failed=True` 布尔旗,排障要人肉翻日志。
            out["error"] = str(res["error"])[:200]
            logger.error(f"consensus_rc 日更失败 · {res['error']}")
    elif res["chunk_maxed"]:
        out["consensus_rc_maybe_truncated"] = True
    elif res["rows"] == 0:
        # 空不等于故障(非研报日/长假),但连续空必须能看见 ⇒ 抬一个软旗给 registry
        out["consensus_rc_empty"] = True
        logger.warning(f"consensus_rc 日更 0 行({res['start']}~{res['end']})· 连续空需查源")
    return out
