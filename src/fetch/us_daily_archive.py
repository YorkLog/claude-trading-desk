"""美股日线落档 job(0-LLM · 每 61 分钟翻一页 tushare `us_daily` · 2026-10-18 夜 · 周会 #965 ① 顺带)

## 为什么

美股日线主源 = iFinD 行情池(DEC-230)。行情池周配额被回测 / 终端取数用尽(-4302)时个股 / ETF 没有应急源。
tushare `us_daily` 能补,但 10-18 夜实测:单次最多 8,000 行(按交易日拉不全美股)· 首调后 1 次 / 分钟、连调两次后
1 次 / 小时 ⇒ 现查不够用。⇒ 平时就慢慢落档:**每 61 分钟一次、一次一页**(恰好越过小时限额,不和别处抢)·
每个美国交易日 2 ~ 3 页拉全 · 先补最近的日子,再一天天往回补到 `BACKFILL_CALENDAR_DAYS`。读方见 `src/db/us_daily_archive.py`。

## 判据(纯函数 `pick_target` 可单测)

- 候选日 = 北京今天前一天起往回 `BACKFILL_CALENDAR_DAYS` 个自然日里的周一~周五(美国交易日近似;休市日查无行会自己结掉)
- 从最近的往回挑第一个没拉全的:没进度 ⇒ 从第 0 行开始;拉过一部分 ⇒ 从已落行数接着翻(offset);
  上一次试过却 0 行且不到 `RETRY_EMPTY_HOURS` 小时(多半是还没发布)⇒ 先跳过它补更早的
- 末页不足 `PAGE_MAX` 行 = 当天拉全;从第 0 行起就 0 行且已过 `HOLIDAY_AFTER_DAYS` 天 ⇒ 当休市结掉
- 撞频率限额 ⇒ 本轮跳过(不报错 · 下一轮再来);其余异常 ⇒ `error` 键(软失败卡)

⚠️ 已知局限(如实写):按交易日翻页依赖 tushare 返回顺序稳定;顺序若变,相邻页会重叠(upsert 去重 · 无害)或漏几只
(进度表 `rows_fetched` 与表里实际行数对不上即为信号 · `coverage` 读口可核)。

## ETF 单独按代码取(台账 #1119 · 2026-11-11)

美国交易日 11-02 起按 `trade_date` 翻页返回的面里**没有 ETF 了**(现查:10-22 ~ 10-30 每天 ~17,600 行、SPY / QQQ / SOXX / SMH / VIXY
俱在 → 11-02 起每天 ~11,400 行、五只为 0 · 11-10 起回补的 10-08 / 10-09 / 10-12 同样只剩 ~11,600 行 ⇒ 是供应商返回面变了,
不是哪一天漏了;本仓 10-20 后没改写方)。断供日 `us_market.us_daily_emergency` 拿 SOXX / SMH 代 SOX、VIXY 代 VIX
(`US_ARCHIVE_PROXY`)⇒ 这几只取不到就两个代指数一起断。⇒ **ETF 走单独一条道**(`ETF_CODES` ⊇ 代用表全部码 · 单测钉):
- 锚 = 最近一个**个股已拉全**的美国交易日(证明那天开市;休市日不会让 ETF 道天天空调);ETF 最新日早于锚的代码 ⇒ 要补,
  区间 = (该码最新日, 锚];一个额度日最多 `ETF_ATTEMPTS_PER_DAY` 次、算进 `MAX_ATTEMPTS_PER_DAY`;当天个股最新日没拉全时先翻个股页。
- 先试一次调用带全部要补的码(`ts_code` 逗号拼接 · `ETF_MODE_MULTI`);返回 ≤ 1 只 ⇒ 判供应商不认多码,改**逐码轮换**
  (`ETF_MODE_SINGLE` · 落状态文件 · 每次挑最旧的一只)。某码 0 行 ⇒ 按 (码, 锚日) 冷却(锚日推进就再试 · 同锚日最多 `ETF_EMPTY_COOLDOWN_DAYS` 个额度日);连续 `ETF_EMPTY_ERROR_MISSES` 个锚日都 0 行 ⇒ `error`(供应商可能不再提供该 ETF · 软失败卡可见)。
- 供应商口径没真调核实(本次施工不调实时接口):部署后先跑 `--etf --dry-run` 看计划,再真调一次看 `codes_returned`。

## 2026-11-16 真调核实:供应商按代码也不给 ETF 了(台账 #1223 ① · 11-16 周一修复批 D1)

- 真调 `us_daily(ts_code="SPY,QQQ,SOXX,SMH,VIXY", 2026-10-26 ~ 11-13)` ⇒ **0 行**;本仓自己的 ETF 道 11-12 / 11-13 / 11-15 三个锚日逐码(SOXX)调也 0 行。
  落档里 ETF 恰在 10-15 ~ 10-30 这批(11-03 06:54 前取的)有、11-04 03:14 起取的批次(含补取的 10-14 及更早日子)全没有 ⇒
  **切点跟「取数时刻」走,不跟交易日走 = 供应商把 ETF 整类从 `us_daily` 拿掉了**(按日、按代码都拿不到),不是本仓漏取。
- 所以 ETF 道**拿不到**。它每次真调还要吃一次每日 5 次额度里的一次(本 job 当日预算 3 次)⇒ 此前每个额度日「最新日 2 页 + ETF 1 次」
  把预算占满,旧日(如 11-10)从没轮到。改:某码连续 `ETF_EMPTY_ERROR_MISSES` 个锚日 0 行 ⇒ 整条 ETF 道**暂停 `ETF_LANE_PAUSE_DAYS` 个额度日**
  (期间不调、不占预算 · 暂停结束试最旧的一只,供应商恢复就自动回到常态)。SOX / VIX 代用(SOXX / SMH / VIXY)在恢复前取不到 ⇒
  断供日读方如实抛错(`us_market.us_daily_emergency` 的报错里会说「ETF 类供应商已不提供」),替代方案见台账 #1223 回执。

## 翻页漏行的识别与重翻(台账 #1223 ② · 2026-11-16)

按交易日翻页依赖供应商返回顺序稳定;顺序一变,相邻页重叠(upsert 去重 · 表里行数 < 取到行数)= 那几只当天漏取而不报错
(现查:11-09 少 1,276 只、11-11 少 1,351 只、10-15 ~ 10-30 每天约少 1,300 只)。⇒ 判「拉全」时核两个数:**本轮可用行数**(`to_rows` 后 · 跨页累计,
记在状态文件)与**落档不重复代码数**(PG 现数);差 > `GAP_RATIO` 不判拉全,进度清零、**下一个额度日**重翻(已落的行不删 · 重翻只补不丢),
最多重翻 `REFLIP_MAX` 次,仍有缺口就如实收下并报 `error`(软失败卡可见),不无限烧额度。
进度表只记取到的原始行数(含无收盘价被丢的 0.2% ~ 1%),所以「可用行数」另记在状态文件;状态文件丢了就退回用原始行数核(只会多重翻、不会漏判)。

## 每一轮跳过 / 选日都写日志(台账 #1223 ③)

11-10 整日 0 行的真因不是「那天没数据」:进度表里**根本没有 11-10 这一行 = 从没试过**。11-11 起每个额度日的 3 次预算 = 最新日 2 页 + ETF 道 1 次,
ETF 道又排在补旧日之前,11-10 一直轮不到;而「被谁抢了、跳过了谁」当时不进日志。现在每轮把「挑了哪天 / 之前几天各因什么被跳过 / ETF 道是否抢了额度 /
为什么这一轮没调(退避 · 当日预算 · 间隔)」写成一行 INFO。
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.db.us_daily_archive import (
    PAGE_MAX,
    distinct_codes,
    etf_latest,
    gap_audit,
    progress_of,
    record_page,
    reset_progress,
    upsert_rows,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 往回补多深(自然日)· ≈ 70 个美国交易日 ⇒ 盖住 `get_us_stock_daily` 默认 3mo 窗;稳态每天 2 ~ 3 次调用
BACKFILL_CALENDAR_DAYS = 100
#: 上一次 0 行(多半未发布)之后隔多久再试
RETRY_EMPTY_HOURS = 3
#: 从第 0 行起就 0 行、且日子已过这么多天 ⇒ 当休市结掉
HOLIDAY_AFTER_DAYS = 3
#: 🔴 撞限额后退避(小时 · 第 k 次连续被拦取第 min(k, 末位) 档 · 成功复位)—— 10-18 夜实测:23:25 成功后 00:26 / 01:27 / 02:28
#:   三轮隔 61 分钟都被拦(本账号美股日线未单独开通 · 官方 doc_id=290:开通后 500 次/分钟),被拦的请求很可能也在延长限流 ⇒ 不再按 61 分钟硬试
BACKOFF_HOURS: tuple[int, ...] = (2, 4, 6)
MAX_ATTEMPTS_PER_DAY = 3
#: 🔴 2026-10-20:美国交易日 d 的日线最早在北京 d+1 日这个钟点后才去取 —— 美股收盘 = 北京 04:00(夏令时)/ 05:00,
#:   10-20 当天三次额度 00:40 / 03:43 / 06:46 全打在 10-19 上(前两次还没收盘 · 第三次 0 行),当天额度用光、一行没落。
#:   这之前轮到它就先补更早的日子(本 job 的本职就是往回补)。逻辑初值 10:00(收盘后约 6 小时)。
US_PUBLISH_BJ_HOUR = 10
#: 🔴 2026-11-11(台账 #1121 ③):**每日额度从这个钟点起算**(额度日 = 北京时刻 − `US_PUBLISH_BJ_HOUR` 小时的日期)。
#:   此前额度按北京自然日 00:00 复位 ⇒ 三次额度 00:xx / 03:xx / 06:xx 用在补旧日上,美国交易日 d 在北京 d+1 10:00 发布后
#:   当天已无额度、要等 d+2 00:xx 才取 ⇒ 落档恒滞后 2 个交易日(`data_vitals` 按表自己 1 天的节奏天天报整日缺席)。
#:   现在额度日一开始就在发布时点之后 ⇒ 当天第一次调用就取刚发布的 d(10:xx / 13:xx 两页取全),剩下的才补旧日。
MIN_GAP_HOURS = 3
DAILY_CAP_BACKOFF_HOURS = 12
#: 退避 / 预算状态:进程内一份 + 落 `STATE_PATH`(10-19 早上四次部署各清一次进程状态 ⇒ 各多吃一次每日 5 次的额度 ⇒ 改成重启不丢)
_BACKOFF: dict[str, Any] = {"n": 0, "until": None, "day": None, "attempts": 0, "last_attempt": None}
STATE_PATH = Path(__file__).resolve().parents[2] / "var" / "state" / "us_daily_archive_backoff.json"
_STATE_LOADED = {"done": False}

#: ETF 单独一条道(台账 #1119):代用表 `us_market.US_ARCHIVE_PROXY` 的全部码(SOXX / SMH 代 SOX · VIXY 代 VIX)在前,
#:   再加宽基 SPY / QQQ(`tests/unit/test_us_daily_archive.py` 钉「⊇ 代用表全部码」)
ETF_CODES: tuple[str, ...] = ("SOXX", "VIXY", "SMH", "SPY", "QQQ")
#: 一个额度日 ETF 道最多真调几次(算进 `MAX_ATTEMPTS_PER_DAY`;个股最新日两页 + ETF 一次 = 3)
ETF_ATTEMPTS_PER_DAY = 1
ETF_MODE_MULTI = "multi"  # 一次调用带全部要补的码(ts_code 逗号拼接)
ETF_MODE_SINGLE = "single"  # 供应商不认多码 ⇒ 逐码轮换(每次挑最旧的一只)
#: 0 行冷却(第三轮评审中 2 · 2026-11-11):键 = (码, 锚日)—— 某码对某个锚日真调 0 行 ⇒ **同一锚日**里最多这么多个额度日
#:   不再请求它(锚日一推进就解冷:新的一个美国交易日总要试一次 · 供应商 ETF 只是比个股晚一天出时不会隔一周才再试);
#:   连续 `ETF_EMPTY_ERROR_MISSES` 个不同锚日都 0 行才报 error(供应商可能真不给了)。
ETF_EMPTY_COOLDOWN_DAYS = 2
ETF_EMPTY_ERROR_MISSES = 2
#: 🔴 2026-11-16:供应商按代码也不给 ETF(见模块头)⇒ 某码连续 `ETF_EMPTY_ERROR_MISSES` 个锚日 0 行 = 整类没了 ⇒
#:   整条 ETF 道暂停这么多个额度日(不占预算 · 旧日补取得以轮到)· 到期试最旧一只 · 回来了就恢复常态
ETF_LANE_PAUSE_DAYS = 7
GAP_RATIO = 0.01
REFLIP_MAX = 2
#: ETF 道状态(落同一个状态文件的 `etf` 键 · 重启不丢):多码 / 逐码 · 额度日 · 当日已用次数 ·
#:   0 行冷却 {码: {"anchor": 锚日, "at": 额度日, "misses": 连续几个锚日 0 行}}
_ETF: dict[str, Any] = {
    "mode": ETF_MODE_MULTI,
    "day": None,
    "attempts": 0,
    "empty": {},
}
#: 翻页过程状态(落同一个状态文件 `pass` 键 · 重启不丢):{交易日 ISO: {"usable": 本轮跨页累计可用行数,
#:   "next_offset": 下一页 offset(对不上 ⇒ 状态断了 · 退回用原始行数核), "reflips": 已重翻次数, "not_before": 额度日 ISO}}
_PASS: dict[str, dict[str, Any]] = {}


def _load_state() -> None:
    """进程内第一次跑时从状态文件恢复(读坏 / 没有 ⇒ 用默认 · 不毁 job)."""
    if _STATE_LOADED["done"]:
        return
    _STATE_LOADED["done"] = True
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for k in ("until", "last_attempt"):
        v = raw.get(k)
        raw[k] = _dt.datetime.fromisoformat(v) if v else None
    d = raw.get("day")
    raw["day"] = _dt.date.fromisoformat(d) if d else None
    _BACKOFF.update({k: raw.get(k, _BACKOFF[k]) for k in _BACKOFF})
    etf = raw.get("etf") if isinstance(raw.get("etf"), dict) else {}
    if etf.get("mode") in (ETF_MODE_MULTI, ETF_MODE_SINGLE):
        _ETF["mode"] = etf["mode"]
    if etf.get("day"):
        _ETF["day"] = _dt.date.fromisoformat(str(etf["day"]))
        _ETF["attempts"] = int(etf.get("attempts") or 0)
    if isinstance(etf.get("empty"), dict):
        _ETF["empty"] = {str(k): dict(v) for k, v in etf["empty"].items() if isinstance(v, dict)}
    if isinstance(raw.get("pass"), dict):
        _PASS.clear()
        _PASS.update({str(k): dict(v) for k, v in raw["pass"].items() if isinstance(v, dict)})


def _iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, _dt.date | _dt.datetime) else v


def _prune_pass(keep: int = 40) -> dict[str, dict[str, Any]]:
    """翻页过程状态只留最近 `keep` 个交易日(状态文件不无限长)· 返要落盘的那份.

    🔴 还在重翻中的旧日(`reflips > 0` 或 `not_before` 未清)**不裁**:按键数裁会把重翻计数丢掉 ⇒ 满 `REFLIP_MAX` 次后
    收不了口、又从 0 开始重翻(烧额度)。重翻收口(`full` / 如实收下)后 `not_before` 清空、`reflips` 留着只作记录 ⇒ 之后照常被裁。"""
    for k in sorted(_PASS, reverse=True)[keep:]:
        rec = _PASS.get(k) or {}
        if int(rec.get("reflips") or 0) > 0 and rec.get("not_before"):
            continue
        _PASS.pop(k, None)
    return {k: dict(v) for k, v in _PASS.items()}


def _save_state() -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(
            json.dumps(
                {
                    **{k: _iso(v) for k, v in _BACKOFF.items()},
                    "etf": {k: _iso(v) for k, v in _ETF.items()},
                    "pass": _prune_pass(),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError as e:
        logger.warning(f"us_daily_archive · 退避状态写盘失败(只影响重启后多试一次)· {e!s:.120}")


def candidate_days(today_bj: _dt.date, back: int = BACKFILL_CALENDAR_DAYS) -> list[_dt.date]:
    """北京今天前一天起往回 `back` 个自然日里的周一 ~ 周五(新 → 旧 · 纯函数)."""
    out: list[_dt.date] = []
    for i in range(1, back + 1):
        d = today_bj - _dt.timedelta(days=i)
        if d.weekday() < 5:
            out.append(d)
    return out


def pick_target(
    days_desc: list[_dt.date], progress: dict[_dt.date, dict[str, Any]], now: _dt.datetime
) -> tuple[_dt.date, int] | None:
    """挑这一轮要翻的那一天与 offset(纯函数)· 全拉全 ⇒ None."""
    for d in days_desc:
        ready_at = _dt.datetime.combine(
            d + _dt.timedelta(days=1), _dt.time(US_PUBLISH_BJ_HOUR), tzinfo=now.tzinfo
        )
        if now < ready_at:
            continue  # 还没到发布时点 ⇒ 先补更早的(不白烧每天的额度)
        p = progress.get(d)
        if p is None:
            return d, 0
        if p.get("complete"):
            continue
        tried = p.get("last_try_at")
        if (
            int(p.get("rows_fetched") or 0) == 0
            and tried is not None
            and now - tried < _dt.timedelta(hours=RETRY_EMPTY_HOURS)
        ):
            continue
        return d, int(p.get("rows_fetched") or 0)
    return None


def newest_ready_day(days_desc: list[_dt.date], now: _dt.datetime) -> _dt.date | None:
    """候选日里最近一个已过发布时点(北京 d+1 `US_PUBLISH_BJ_HOUR` 点)的美国交易日(纯函数)."""
    for d in days_desc:
        ready_at = _dt.datetime.combine(
            d + _dt.timedelta(days=1), _dt.time(US_PUBLISH_BJ_HOUR), tzinfo=now.tzinfo
        )
        if now >= ready_at:
            return d
    return None


def explain_pick(
    days_desc: list[_dt.date],
    progress: dict[_dt.date, dict[str, Any]],
    now: _dt.datetime,
    *,
    deferred: frozenset[_dt.date] = frozenset(),
    limit: int = 6,
) -> list[str]:
    """`pick_target` 走到选中的那一天之前,每个被跳过的日子**为什么**被跳过(纯函数 · 只给日志用 · 台账 #1223 ③).

    原因词:未到发布时点 / 已拉全 / 刚试过 0 行等重试 / 重翻等下一个额度日;**没有进度行 = 从没试过 = 选它**(停在这里)。
    """
    out: list[str] = []
    for d in days_desc:
        ready_at = _dt.datetime.combine(
            d + _dt.timedelta(days=1), _dt.time(US_PUBLISH_BJ_HOUR), tzinfo=now.tzinfo
        )
        p = progress.get(d)
        if d in deferred:
            out.append(f"{d.isoformat()[5:]} 重翻等下一个额度日")
        elif now < ready_at:
            out.append(f"{d.isoformat()[5:]} 未到发布时点")
        elif p is None:
            out.append(f"{d.isoformat()[5:]} 从没试过 ⇒ 选它")
            break
        elif p.get("complete"):
            out.append(f"{d.isoformat()[5:]} 已拉全")
        else:
            tried = p.get("last_try_at")
            if (
                int(p.get("rows_fetched") or 0) == 0
                and tried is not None
                and now - tried < _dt.timedelta(hours=RETRY_EMPTY_HOURS)
            ):
                out.append(f"{d.isoformat()[5:]} 刚试过 0 行 · 等重试")
            else:
                out.append(
                    f"{d.isoformat()[5:]} 翻到 {int(p.get('rows_fetched') or 0)} 行 · 接着翻 ⇒ 选它"
                )
                break
        if len(out) >= limit:
            out.append("…")
            break
    return out


def judge_pass(usable: int, distinct: int, reflips: int) -> dict[str, Any]:
    """一天翻到末页后判「真拉全了没有」(纯函数 · 台账 #1223 ②).

    `usable` = 本轮跨页累计的可用行数(`to_rows` 后)· `distinct` = 落档里这一天不重复代码数(主键,行数即不重复数 · 含更早一轮已落的)。
    差(usable − distinct)> `GAP_RATIO` × usable ⇒ 翻页有重叠、漏了几只:`reflip`(清零重翻 · 下一个额度日)· 已重翻 `REFLIP_MAX` 次仍如此 ⇒ `accept_gap`(如实收下并报错)。
    distinct 比 usable 多(更早一轮补上了 / ETF 道落过行)⇒ 差为负 ⇒ 视为齐。
    """
    gap = usable - distinct
    ratio = gap / usable if usable > 0 else 0.0
    base = {"usable": usable, "distinct": distinct, "gap": gap, "gap_ratio": round(ratio, 4)}
    if ratio <= GAP_RATIO:
        return {"verdict": "full", **base}
    if reflips < REFLIP_MAX:
        return {"verdict": "reflip", **base}
    return {"verdict": "accept_gap", **base}


def deferred_days(bday: _dt.date) -> frozenset[_dt.date]:
    """重翻等「下一个额度日」的那些交易日(额度日 < not_before ⇒ 本额度日不翻)."""
    out: set[_dt.date] = set()
    for k, rec in _PASS.items():
        nb = rec.get("not_before")
        try:
            if nb and bday < _dt.date.fromisoformat(str(nb)):
                out.add(_dt.date.fromisoformat(k))
        except ValueError:
            continue
    return frozenset(out)


def etf_anchor_day(
    days_desc: list[_dt.date], progress: dict[_dt.date, dict[str, Any]]
) -> _dt.date | None:
    """ETF 道的锚:最近一个**个股已拉全且有行**的美国交易日(证明那天开市 · 休市日不让 ETF 道空调)."""
    for d in days_desc:
        p = progress.get(d) or {}
        if p.get("complete") and int(p.get("rows_fetched") or 0) > 0:
            return d
    return None


def plan_etf_lane(
    anchor: _dt.date | None,
    latest: dict[str, _dt.date | None],
    mode: str,
    *,
    codes: tuple[str, ...] = ETF_CODES,
    skip: frozenset[str] = frozenset(),
) -> dict[str, Any] | None:
    """ETF 道这一轮补什么(纯函数)· 都不旧于锚 ⇒ None.

    要补 = 最新日早于锚(或从没有过)的码;区间 = (最旧那只的最新日, 锚];从没有过的从锚往前 `BACKFILL_CALENDAR_DAYS` 天起。
    逐码模式只挑最旧的一只(同旧按 `codes` 顺序 · 代用表码在前)。`skip` = 最近真调过却 0 行、还在冷却期的码
    (供应商不给的码永远最旧 ⇒ 不跳过就天天只打它、别的码饿死 · 评审 2026-11-11 中 2)。
    """
    if anchor is None:
        return None
    floor = anchor - _dt.timedelta(days=BACKFILL_CALENDAR_DAYS)
    stale = [c for c in codes if c not in skip and (latest.get(c) or _dt.date.min) < anchor]
    if not stale:
        return None
    if mode == ETF_MODE_SINGLE:
        stale = [min(stale, key=lambda c: (latest.get(c) or _dt.date.min, codes.index(c)))]
    start = min(max(latest.get(c) or floor, floor) for c in stale) + _dt.timedelta(days=1)
    return {"codes": stale, "start": start, "end": anchor, "mode": mode}


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN


def to_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """tushare `us_daily` 一页 → 落档行(纯函数 · 无代码 / 无日期 / 无收盘的行丢掉)."""
    out: list[dict[str, Any]] = []
    for r in records:
        code = str(r.get("ts_code") or "").strip().upper()
        td = str(r.get("trade_date") or "").strip()
        if not code or len(td) != 8 or _f(r.get("close")) is None:
            continue
        out.append(
            {
                "ts_code": code,
                "trade_date": _dt.date(int(td[:4]), int(td[4:6]), int(td[6:8])),
                **{
                    k: _f(r.get(k))
                    for k in (
                        "open",
                        "high",
                        "low",
                        "close",
                        "pre_close",
                        "pct_change",
                        "vol",
                        "amount",
                        "vwap",
                    )
                },
            }
        )
    return out


def budget_day(now: _dt.datetime) -> _dt.date:
    """额度日(纯函数):北京时刻往前推 `US_PUBLISH_BJ_HOUR` 小时的日期 ⇒ 每个额度日从美股日线发布时点开始."""
    return (now - _dt.timedelta(hours=US_PUBLISH_BJ_HOUR)).date()


def _is_rate_limited(e: BaseException) -> bool:
    return "频率超限" in str(e) or "每分钟" in str(e) or "每小时" in str(e)


def _call_failed(e: BaseException, now: _dt.datetime, what: str) -> dict[str, Any]:
    """一次 `us_daily` 调用抛了:撞限额 ⇒ 退避并返 skipped(不报错);其余 ⇒ `error`(软失败卡)."""
    if _is_rate_limited(e):
        _BACKOFF["n"] = int(_BACKOFF["n"]) + 1
        hours = (
            DAILY_CAP_BACKOFF_HOURS
            if "次/天" in str(e)
            else BACKOFF_HOURS[min(_BACKOFF["n"], len(BACKOFF_HOURS)) - 1]
        )
        _BACKOFF["until"] = now + _dt.timedelta(hours=hours)
        _save_state()
        logger.info(
            f"us_daily_archive · {what} 撞频率限额(连续第 {_BACKOFF['n']} 次 · 退避 {hours} 小时)"
            f" · 原话:{e!s:.160}"
        )
        return {"skipped": "rate_limited", "backoff_hours": hours, "vendor_msg": str(e)[:160]}
    return {"error": f"us_daily {what} · {type(e).__name__}: {e!s:.200}"}


def _etf_plan_if_due(
    conn: Any, days: list[_dt.date], prog: dict[_dt.date, dict[str, Any]], bday: _dt.date
) -> dict[str, Any] | None:
    """本额度日 ETF 道还有额度 ⇒ 按锚与各码最新日出计划;读不成 ⇒ None(不拖个股道 · 记日志)."""
    if _ETF.get("day") != bday:
        _ETF.update(day=bday, attempts=0)
    if int(_ETF.get("attempts") or 0) >= ETF_ATTEMPTS_PER_DAY:
        return None
    if etf_lane_paused(bday):
        return None  # 供应商整类不给 ETF ⇒ 暂停期内不调(不占预算 · 旧日补取得以轮到)
    try:
        latest = etf_latest(conn, list(ETF_CODES))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"us_daily_archive · 读 ETF 最新日失败(本轮不走 ETF 道)· {e!s:.120}")
        return None
    anchor = etf_anchor_day(days, prog)
    return plan_etf_lane(anchor, latest, str(_ETF.get("mode")), skip=etf_cooling(bday, anchor))


def etf_lane_paused(bday: _dt.date) -> bool:
    """ETF 道整条暂停中?(纯读 `_ETF["empty"]`:某码连续 `ETF_EMPTY_ERROR_MISSES` 个锚日 0 行 = 供应商整类不给 ⇒ 从那次起暂停
    `ETF_LANE_PAUSE_DAYS` 个额度日 · 暂停到期后试一次、仍 0 行就从新的那天再停 · 有行了 `empty` 被清 ⇒ 自动恢复)."""
    for rec in (_ETF.get("empty") or {}).values():
        try:
            if (
                isinstance(rec, dict)
                and int(rec.get("misses") or 0) >= ETF_EMPTY_ERROR_MISSES
                and (bday - _dt.date.fromisoformat(str(rec.get("at")))).days < ETF_LANE_PAUSE_DAYS
            ):
                return True
        except ValueError:
            continue
    return False


def etf_cooling(bday: _dt.date, anchor: _dt.date | None) -> frozenset[str]:
    """还在 0 行冷却里的 ETF 码:同一锚日 0 行过 ∧ 距那次 < `ETF_EMPTY_COOLDOWN_DAYS` 个额度日 · 锚日变了 ⇒ 不冷却."""
    out: set[str] = set()
    a = anchor.isoformat() if anchor else None
    for c, rec in (_ETF.get("empty") or {}).items():
        try:
            if (
                isinstance(rec, dict)
                and rec.get("anchor") == a
                and (bday - _dt.date.fromisoformat(str(rec.get("at")))).days
                < ETF_EMPTY_COOLDOWN_DAYS
            ):
                out.add(str(c))
        except ValueError:
            continue
    return frozenset(out)


def _mark_empty(empty: dict[str, Any], code: str, anchor: _dt.date, bday: _dt.date) -> int:
    """记一次 (码, 锚日) 0 行 · 返连续几个不同锚日 0 行(同一锚日再 0 行不重复计)."""
    raw = empty.get(code)
    prev: dict[str, Any] = raw if isinstance(raw, dict) else {}
    a = anchor.isoformat()
    misses = int(prev.get("misses") or 0) + (0 if prev.get("anchor") == a else 1)
    empty[code] = {"anchor": a, "at": bday.isoformat(), "misses": max(misses, 1)}
    return max(misses, 1)


def fetch_etf_range(
    codes: list[str], start: _dt.date, end: _dt.date
) -> tuple[list[dict[str, Any]], list[str]]:
    """一次 `us_daily(ts_code=逗号拼接, start_date, end_date)` → (落档行, 实际返回的码) · 调用异常原样抛."""
    from src.fetch.tushare_backup import _pro

    df = _pro().us_daily(
        ts_code=",".join(codes),
        start_date=start.strftime("%Y%m%d"),
        end_date=end.strftime("%Y%m%d"),
    )
    rows = to_rows(df.to_dict("records") if df is not None else [])
    return rows, sorted({r["ts_code"] for r in rows})


def _run_etf_lane(plan: dict[str, Any], now: _dt.datetime, bday: _dt.date) -> dict[str, Any]:
    """ETF 道一次真调(算进当日总额度)· 多码只回 ≤1 只 ⇒ 改逐码;逐码 0 行 ⇒ error(供应商可能不再提供)."""
    codes, start, end, mode = plan["codes"], plan["start"], plan["end"], plan["mode"]
    _BACKOFF.update(attempts=int(_BACKOFF.get("attempts") or 0) + 1, last_attempt=now)
    _ETF.update(day=bday, attempts=int(_ETF.get("attempts") or 0) + 1)
    _save_state()
    base = {
        "lane": "etf",
        "codes_requested": codes,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "mode": mode,
    }
    try:
        rows, returned = fetch_etf_range(codes, start, end)
    except Exception as e:  # noqa: BLE001
        res = base | _call_failed(e, now, f"ETF {','.join(codes)} {start}~{end}")
        if "error" in res and mode == ETF_MODE_MULTI and len(codes) > 1:
            # 评审中 2(a):供应商对逗号拼接的 ts_code 直接报错(不是限频)⇒ 也改逐码,否则每天烧一次额度永远 multi
            _ETF["mode"] = ETF_MODE_SINGLE
            res["etf_mode_switched"] = ETF_MODE_SINGLE
            _save_state()
        return res
    _BACKOFF.update(n=0, until=None)
    with db_session() as conn:
        written = upsert_rows(conn, rows)
    res = base | {"codes_returned": returned, "written": written}
    empty: dict[str, Any] = dict(_ETF.get("empty") or {})
    for c in returned:
        empty.pop(c, None)  # 有行了 ⇒ 出冷却 · 连续 0 行计数清零
    if mode == ETF_MODE_MULTI and len(codes) > 1 and len(returned) <= 1:
        _ETF["mode"] = ETF_MODE_SINGLE  # 供应商不认多码(或都没有)⇒ 之后逐码轮换核实
        res["etf_mode_switched"] = ETF_MODE_SINGLE
    elif len(codes) == 1 and not rows:
        # 评审中 2(b) · 第三轮中 2:只剩一只要补仍 0 行 ⇒ 按 (码, 锚日) 冷却(锚日推进就再试);
        #   连续 ETF_EMPTY_ERROR_MISSES 个不同锚日都 0 行才报 error(只晚一天出的不报)
        misses = _mark_empty(empty, codes[0], end, bday)
        res["empty_wait"] = {"code": codes[0], "anchor": end.isoformat(), "misses": misses}
        if misses >= ETF_EMPTY_ERROR_MISSES:
            until = bday + _dt.timedelta(days=ETF_LANE_PAUSE_DAYS)
            res["etf_lane_paused_until"] = until.isoformat()
            res["error"] = (
                f"us_daily ts_code={codes[0]} 连续 {misses} 个锚日 0 行(区间 {start}~{end} 已有个股日线)"
                " ⇒ 供应商可能不再提供这只 ETF · 断供日 SOX / VIX 代用会取不到"
                f" · ETF 道暂停到额度日 {until.isoformat()}(不占预算)"
            )
    missing = [c for c in codes if c not in returned]
    if missing and mode == ETF_MODE_MULTI and len(returned) > 1:
        res["codes_missing"] = missing
        for c in missing:
            _mark_empty(empty, c, end, bday)  # 多码能用、这几只这个锚日没给 ⇒ 同锚日冷却,锚推进再试
    _ETF["empty"] = empty
    _save_state()
    logger.info(f"us_daily_archive · ETF 道 · {res}")
    return res


def _skip(res: dict[str, Any], why: str) -> dict[str, Any]:
    """没真调的轮次:返回值照旧,**原因同时写日志**(此前只返字典 · 日志里一行都没有 ⇒ 11-10 为什么没被取无从查起 · 台账 #1223 ③)."""
    logger.info(f"us_daily_archive · 本轮不调 · {why}")
    return res


def run_us_daily_archive(today_bj: _dt.date | None = None) -> dict[str, Any]:
    """翻一页(一次调用)· 返本轮做了什么."""
    today_bj = today_bj or today_cn()
    now = now_cn()
    _load_state()
    until = _BACKOFF.get("until")
    if until is not None and now < until:
        return _skip(
            {"skipped": "backoff", "until": until.isoformat(), "rate_limited_n": _BACKOFF["n"]},
            f"撞限额退避中,到 {until.isoformat()}(连续 {_BACKOFF['n']} 次)",
        )
    bday = budget_day(now)  # 额度日从发布时点起算(#1121 ③)
    if _BACKOFF.get("day") != bday:
        _BACKOFF.update(day=bday, attempts=0)
    if int(_BACKOFF.get("attempts") or 0) >= MAX_ATTEMPTS_PER_DAY:
        return _skip(
            {"skipped": "daily_budget", "attempts": _BACKOFF["attempts"]},
            f"额度日 {bday} 的 {MAX_ATTEMPTS_PER_DAY} 次已用完",
        )
    last = _BACKOFF.get("last_attempt")
    if last is not None and now - last < _dt.timedelta(hours=MIN_GAP_HOURS):
        return _skip(
            {"skipped": "min_gap", "last_attempt": last.isoformat()},
            f"距上次真调 {last.isoformat()} 不足 {MIN_GAP_HOURS} 小时",
        )
    days = candidate_days(today_bj)
    defer = deferred_days(bday)
    with db_session() as conn:
        prog = progress_of(conn, days)
        target = pick_target([d for d in days if d not in defer], prog, now)
        etf_plan = _etf_plan_if_due(conn, days, prog, bday)
    newest = newest_ready_day(days, now)
    # 个股最新日还没拉全 ⇒ 先翻个股页;否则 ETF 落后于锚 ⇒ 先补 ETF(#1119);再否则才往回补旧日
    if etf_plan is not None and (target is None or target[0] != newest):
        if target is not None:
            logger.info(
                f"us_daily_archive · ETF 道先于补旧日(本轮占一次额度)· 被挤后面的是 {target[0]} offset={target[1]}"
            )
        return _run_etf_lane(etf_plan, now, bday)
    if target is None:
        return _skip(
            {"skipped": f"近 {BACKFILL_CALENDAR_DAYS} 天已全部拉全"},
            f"近 {BACKFILL_CALENDAR_DAYS} 天已全部拉全"
            + (f"(重翻等下一个额度日的有 {sorted(d.isoformat() for d in defer)})" if defer else ""),
        )
    day, offset = target
    logger.info(
        f"us_daily_archive · 挑 {day} offset={offset} · 之前的日子:"
        + (
            " · ".join(
                explain_pick([d for d in days if d not in defer], prog, now, deferred=frozenset())
            )
            or "无"
        )
        + (f" · 重翻等下一个额度日:{sorted(d.isoformat() for d in defer)}" if defer else "")
        + (" · ETF 道暂停中" if etf_lane_paused(bday) else "")
    )
    from src.fetch.tushare_backup import _pro

    _BACKOFF.update(attempts=int(_BACKOFF.get("attempts") or 0) + 1, last_attempt=now)
    _save_state()
    try:
        df = _pro().us_daily(trade_date=day.strftime("%Y%m%d"), offset=offset, limit=PAGE_MAX)
    except Exception as e:  # noqa: BLE001 · 撞限额是常态(别处调过 / 刚重启)· 其余如实报
        return _call_failed(e, now, f"{day} offset={offset}") | {
            "trade_date": day.isoformat(),
            "offset": offset,
        }
    _BACKOFF.update(n=0, until=None)  # 调通了 ⇒ 退避复位
    _save_state()
    records = df.to_dict("records") if df is not None else []
    rows = to_rows(records)
    n = len(records)
    if n == 0 and offset == 0:
        holiday = (today_bj - day).days >= HOLIDAY_AFTER_DAYS
        note = "查无行 · 当休市结掉" if holiday else "暂无行 · 未发布或休市 · 稍后再试"
        complete = holiday
    else:
        complete = n < PAGE_MAX
        note = f"第 {offset // PAGE_MAX + 1} 页 {n} 行" + (" · 拉全" if complete else "")
    # 翻页过程状态:offset 0 = 新一轮起点;下一页 offset 对不上 = 状态断了(状态文件丢 / 别处改过进度)
    rec = _PASS.setdefault(day.isoformat(), {"usable": 0, "reflips": 0})
    if offset == 0 or rec.get("next_offset") != offset:
        rec["usable"] = (
            0 if offset == 0 else None
        )  # None = 前几页的可用行数不可知 ⇒ 完成时退回原始行数
    if rec.get("usable") is not None:
        rec["usable"] = int(rec["usable"]) + len(rows)
    rec["next_offset"] = offset + n
    verdict: dict[str, Any] | None = None
    with db_session() as conn:
        written = upsert_rows(conn, rows)
        if complete and (n > 0 or offset > 0):  # 空的头一页 = 休市结掉 · 不判
            distinct = distinct_codes(conn, day)
            # 状态断了 ⇒ 用进度表的原始累计行数(含无收盘价的行 · 只会多重翻、不会漏判)
            raw_total = offset + n
            usable = int(rec["usable"]) if rec.get("usable") is not None else raw_total
            verdict = judge_pass(usable, distinct, int(rec.get("reflips") or 0))
            if verdict["verdict"] == "reflip":
                note = (
                    f"第 {offset // PAGE_MAX + 1} 页 {n} 行 · 末页但去重 {distinct} / 可用 {usable}"
                    f"(差 {verdict['gap']} 行 = {verdict['gap_ratio']:.1%} > {GAP_RATIO:.0%})· 翻页有重叠 ⇒ 不判拉全 · 清零,下一个额度日重翻"
                )
                reset_progress(conn, day, note=note)
                complete = False
            else:
                note += f" · 去重 {distinct} / 可用 {usable}"
                if verdict["verdict"] == "accept_gap":
                    note += f"(差 {verdict['gap']} 行 = {verdict['gap_ratio']:.1%} · 已重翻 {REFLIP_MAX} 次仍有缺口 · 如实收下)"
                record_page(conn, day, page_rows=n, complete=complete, note=note)
        else:
            record_page(conn, day, page_rows=n, complete=complete, note=note)
    res: dict[str, Any] = {
        "trade_date": day.isoformat(),
        "offset": offset,
        "page_rows": n,
        "written": written,
        "complete": complete,
    }
    if verdict is not None:
        res["distinct_codes"] = verdict["distinct"]
        res["usable_rows"] = verdict["usable"]
        if verdict["verdict"] == "reflip":
            rec.update(
                reflips=int(rec.get("reflips") or 0) + 1,
                usable=0,
                next_offset=0,
                not_before=(bday + _dt.timedelta(days=1)).isoformat(),
            )
            res["reflip"] = {
                "gap": verdict["gap"],
                "gap_ratio": verdict["gap_ratio"],
                "not_before": rec["not_before"],
            }
        elif verdict["verdict"] == "accept_gap":
            rec["not_before"] = None  # 收口了 ⇒ 不再算「重翻中」(`_prune_pass` 之后可裁)
            res["error"] = (
                f"us_daily {day} 翻页有重叠:去重 {verdict['distinct']} / 可用 {verdict['usable']}"
                f"(差 {verdict['gap']} 行 = {verdict['gap_ratio']:.1%})· 已重翻 {REFLIP_MAX} 次仍有缺口 ⇒ 如实收下,"
                "这一天有几只当天漏取(供应商返回顺序不稳)"
            )
        else:
            rec["not_before"] = None
    _save_state()
    logger.info(f"us_daily_archive · {res}")
    return res


@scheduled_job(
    trigger="interval",
    operation="us_daily_archive",
    trading_day_only=False,  # 美国交易日与 A 股不同 · 周末也要补周五的
    minutes=61,  # tushare us_daily 连调两次后 1 次 / 小时 ⇒ 61 分钟一轮恰好越过
)
def job_us_daily_archive() -> dict[str, Any]:
    """每 61 分钟 · tushare `us_daily` 翻一页落 `us_daily_archive`(iFinD 行情池烧穿时美股日线读档 · 0-LLM)."""
    return run_us_daily_archive()


def _audit_gaps(since: _dt.date) -> int:
    """只读:已标拉全的日子里「取到行数 vs 落档不重复代码数」的差(重翻前先看现状 · 台账 #1223 ②)."""
    with db_session() as conn:
        rows = gap_audit(conn, since)
    out = [
        {
            "trade_date": r["trade_date"].isoformat(),
            "pages": r["pages"],
            "rows_fetched": r["rows_fetched"],
            "distinct_codes": r["distinct_codes"],
            "gap_rows": r["gap_rows"],
            "gap_ratio": round(r["gap_ratio"], 4),
            "reflip_candidate": r["gap_ratio"] > GAP_RATIO,
        }
        for r in rows
    ]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def _reflip(days: list[_dt.date], apply: bool) -> int:
    """把指定交易日的翻页进度清零 ⇒ 调度器按「最新未拉全日优先」自己重翻(已落的行不删 · 只补不丢)· 默认只印计划."""
    plan = [d.isoformat() for d in days]
    if not apply:
        print(json.dumps({"dry_run": True, "would_reset": plan}, ensure_ascii=False))
        return 0
    with db_session() as conn:
        for d in days:
            reset_progress(conn, d, note="人工清零重翻(--reflip · 台账 #1223 ②)")
    print(
        json.dumps(
            {"reset": plan, "hint": "下一个额度日起由调度器自己翻(每页吃一次额度)"},
            ensure_ascii=False,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """ETF 缺口补数 / 真调核口径(台账 #1119)· 翻页缺口审计与重翻(台账 #1223 ②):

        uv run python -m src.fetch.us_daily_archive --etf --dry-run                      # 只印计划(读库 · 不调)
        uv run python -m src.fetch.us_daily_archive --etf --start 2026-11-02             # 真调一次(全部 ETF · 逗号拼接)
        uv run python -m src.fetch.us_daily_archive --etf --codes SOXX --start 2026-11-02 # 逐只
        uv run python -m src.fetch.us_daily_archive --audit-gaps --since 2026-10-15      # 只读:各日取到行数 vs 落档不重复代码数
        uv run python -m src.fetch.us_daily_archive --reflip 2026-11-09,2026-11-11        # 只印将清零的进度(干跑)
        uv run python -m src.fetch.us_daily_archive --reflip 2026-11-09,2026-11-11 --apply # 真清零(写进度表 · 不调供应商)

    ⚠️ `--etf` 每次真调吃本账号 `us_daily` 每日 5 次额度里的一次(并计入本 job 当日额度 · 状态文件同一份);
       2026-11-16 真调核实供应商按代码也不给 ETF 了(见模块头)⇒ 除非要核供应商是否恢复,别手跑。
    """
    import argparse

    p = argparse.ArgumentParser(description="美股日线落档 · ETF 按代码补数 / 翻页缺口审计与重翻")
    p.add_argument("--etf", action="store_true")
    p.add_argument("--codes", help="逗号分隔(缺省 = ETF_CODES 全部)")
    p.add_argument("--start", type=_dt.date.fromisoformat)
    p.add_argument("--end", type=_dt.date.fromisoformat)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--audit-gaps", action="store_true")
    p.add_argument("--since", type=_dt.date.fromisoformat, default=_dt.date(2026, 10, 1))
    p.add_argument("--reflip", help="逗号分隔交易日 · 清零这些日的翻页进度")
    p.add_argument("--apply", action="store_true", help="配 --reflip:真写(默认干跑)")
    a = p.parse_args(argv)
    if a.audit_gaps:
        return _audit_gaps(a.since)
    if a.reflip:
        return _reflip(
            [_dt.date.fromisoformat(x.strip()) for x in a.reflip.split(",") if x.strip()], a.apply
        )
    if not a.etf:
        p.error("要给 --etf / --audit-gaps / --reflip 之一")
    codes = [c.strip().upper() for c in (a.codes or ",".join(ETF_CODES)).split(",") if c.strip()]
    now = now_cn()
    _load_state()
    days = candidate_days(today_cn())
    with db_session() as conn:
        latest = etf_latest(conn, codes)
        anchor = etf_anchor_day(days, progress_of(conn, days))
    end = a.end or anchor or newest_ready_day(days, now)
    plan = plan_etf_lane(anchor, latest, ETF_MODE_MULTI, codes=tuple(codes)) or {}
    start = a.start or plan.get("start")
    out: dict[str, Any] = {
        "codes": codes,
        "start": _iso(start),
        "end": _iso(end),
        "latest": {k: _iso(v) for k, v in latest.items()},
        "anchor": _iso(anchor),
        "etf_mode": _ETF.get("mode"),
        "budget_attempts_today": _BACKOFF.get("attempts")
        if _BACKOFF.get("day") == budget_day(now)
        else 0,
    }
    if start is None or end is None:
        out["note"] = "没有要补的(各码最新日不早于锚)· 要强补就给 --start / --end"
        print(json.dumps(out, ensure_ascii=False))
        return 0
    if a.dry_run:
        out["dry_run"] = True
        print(json.dumps(out, ensure_ascii=False))
        return 0
    bday = budget_day(now)
    if _BACKOFF.get("day") != bday:
        _BACKOFF.update(day=bday, attempts=0)
    _BACKOFF.update(attempts=int(_BACKOFF.get("attempts") or 0) + 1, last_attempt=now)
    _save_state()
    try:
        rows, returned = fetch_etf_range(codes, start, end)
    except Exception as e:  # noqa: BLE001
        out |= _call_failed(e, now, f"ETF {','.join(codes)} {start}~{end}")
        print(json.dumps(out, ensure_ascii=False))
        return 1
    with db_session() as conn:
        out["written"] = upsert_rows(conn, rows)
    out["codes_returned"] = returned
    if len(codes) > 1 and len(returned) <= 1:
        _ETF["mode"] = ETF_MODE_SINGLE
        out["etf_mode_switched"] = ETF_MODE_SINGLE
        out["hint"] = (
            "供应商不认多码(或都没有)⇒ 改 --codes 逐只跑;逐只仍 0 行 = 供应商不再提供该 ETF"
        )
    _save_state()
    print(json.dumps(out, ensure_ascii=False))
    return 0 if rows else 1


__all__ = [
    "BACKFILL_CALENDAR_DAYS",
    "ETF_CODES",
    "budget_day",
    "candidate_days",
    "etf_anchor_day",
    "etf_lane_paused",
    "explain_pick",
    "fetch_etf_range",
    "job_us_daily_archive",
    "judge_pass",
    "main",
    "newest_ready_day",
    "pick_target",
    "plan_etf_lane",
    "run_us_daily_archive",
    "to_rows",
]


if __name__ == "__main__":
    raise SystemExit(main())
