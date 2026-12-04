"""哨兵机械预核包 05:58(v6 组T · T1-② · 2026-08-27 · 0-LLM)

⚠️ v6 拍板钦定(2026-08-27)· 契约见 INTERFACES §2/§5 [T]
产物:PG `mechanical_precheck_daily(scope='sentinel_am')` +
`var/outputs/sentinel_precheck-<YYYYMMDD>.md`(06:15 哨兵 spec 第 0 步已接读)。

## 干什么(四类白名单中可机械核的三类 + 美股降档,06:15 哨兵前备好)

1. **美股冲击读数**(市场级 `_MARKET_` 行):东财全球期货行情 futures_global_spot_em 读标普/纳指期货,
   与 iFinD 现货上一常规交易日收盘取更差者(DEC-277 ③);DEC-277 ③′ 起**市场级不拦任何腿** ——
   ≤−2.0% / ≤−3.5% 只决定印哪段本档历史读数 + 影子账本(旧闸本会拦哪些腿 · 周会对照);
   同行带方向 β(`us_gap_beta` · 半导体对费城半导体 / 其余对 worst · 滚动 60 日)。
   两边都挂 → no_data(买入腿 fail-closed 的裁量归哨兵,本 job 只如实报)。
   ⚠️ 这是**期货行情**,按 DEC-230 §4(用户2026-09-17(略))保留原源,不是备用源。
2. **停牌**(逐票 · DEC-230 起 iFinD):今日停牌 =(上一交易日收盘仍停牌 − 今日复牌)∪ 今日新停牌。
   - 上一交易日仍停牌 = `ths_rq tradeStatus`(含「停牌」· 盘前读到的是上一交易日快照)
   - 今日新停牌 / 今日复牌 = 问财「{日}停牌」「{日}复牌」(2026-09-17 05:43 盘前真调:
     688516 停牌日期 09-17 · 301390 / 603159 复牌日期 09-17)· -4001 = 当日无此类事件
   ⚠️ 不用 suspend_daily——晨判「今日停牌」必须当日口径。
3. 🪦 **gap 跳空预判(买腿)与 3b 竞价腿对带已删(W5j · 2026-11-23 · 重大修复「夜里不再出买单」)**:
   两段的对象是夜里武装的 armed 买入腿与预案竞价买腿(DEC-277 ③′ · `#529` · `#744`),夜里不再武装买入腿、
   09:00 机械放行档也已删 ⇒ 守的对象没了。观察面里的「预案票」同批只剩活的**卖出**预案;市场级美股读数与方向 β 照印。
4. **kill 隔夜比对**(逐票逐条款):复用 kill_precheck_job.evaluate_kill_items,
   数据面 = 昨日 EOD(隔夜可核口径)。
5. **公告存在性**(逐票):隔夜窗(**上一交易日** 15:00 → 现在 · `#780` 2026-09-28 起 · 此前是自然日「昨 15:00」)
   ∩ 观察面 · **三源并读**(`#704` · 2026-09-18 起):
   iFinD `report_query` 逐窗直查(与哨兵本职 `search_announcement` 同一条腿 · 一次批量调用)+
   PG `company_announcement`(17:15 灌库)+ `cls_telegraph` 快讯;标题列表上桌(llm_required)——
   语义判断永远归哨兵。此前只读快讯 ⇒ 09-18 包对 XXXXXX 写「零命中(本地源)」,而 iFinD 一查两条正式公告;
   报「零命中」时**必须印出实际查了哪几源与窗口起止**,读方看得见覆盖面。

**留给 LLM 的是什么**:公告语义否决(overnight_announcement 四类之一整类)、
veto/shift_anchor/arm 的最终裁量、下注单自带 kill 清单的核对、叙事增量
(隔夜机会/风险旗)。本 job 把「机械可核的事实」备好,哨兵不重判机械三类。
"""

from __future__ import annotations

import contextlib
import io
import math
import socket
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ as _CN  # noqa: PLC2701
from src.core.time_utils import now_cn, today_cn, trading_day_or_none
from src.db.mechanical_precheck import MARKET_CODE, append_precheck, read_precheck, replace_precheck
from src.db.pool import transactional
from src.fetch.kill_precheck_job import (
    _load_market_data,
    evaluate_kill_items,
    holding_ratio_refs,
)
from src.fetch.us_gap_beta import (
    DIRECTION_LABEL,
    DIRECTIONS,
    US_GAP_BETA_FALLBACK,
    X_LABEL,
    compute_direction_betas,
    expected_gap_pct,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
_OUTPUTS_DIR = _ROOT / "var" / "outputs"

#: 个股对美股指数的映射 β **回落值** —— DEC-277 ③′(2026-10-09)起按方向滚动估(`us_gap_beta`:
#: 半导体对 SOX / AI 硬件链与其它对 worst · 60 日 OLS · 夹 [0.10, 0.80]),本值只在 β 估不出时用
#: (2026-08-19 实测按 β=1 预测跳空 4/4 全错 ⇒ 当年取 0.25 保守 · 全市场全窗中位 0.21)
_DEFAULT_BETA = US_GAP_BETA_FALLBACK
#: 美股冲击读数两档 —— DEC-277 ③′ 起**只印读数、不拦任何腿**(旧语义「≤−2% 竞价腿降档 / ≤−3.5% 全部买入腿
#: 不放行」只留作影子账本口径 `legacy_level`)。回测:两条线拦住了跳空(≤−2% 日个股 gap Δ −0.86% t −4.3),
#: 却拦错了入场(开买 T+5 沪深 300 2010~2026 Δ +0.20pp n=219 · ≤−3.5% 回踩成交率 22% → 47%)
_US_AUCTION_DEGRADE = -2.0
_US_FULL_DEGRADE = -3.5
#: 本档历史读数(只印 · 来源 `docs/audits/evidence/2026-10-09-us-shock-gate/README.md` §0 / 表 1~6)
_US_SHOCK_READING = (
    "本档历史:开盘跳空 Δ −0.86%(个股 t −4.3)· 开买 T+5 Δ 沪深300 +0.20pp(2010~2026 n=219 t 0.8)/ "
    "点火层 −0.06(n=37)· 推到次日开盘多付 0.28%(t 2.1)⇒ 跳空在开盘那一刻定价,市场级拦截不省钱"
)
_US_TAIL_READING = (
    "≤−3.5% 档历史:回踩成交率 22% → 47%(个股)· 回踩 T+5 指数层 Δ +0.90pp(t 1.5 n=49)· "
    "开买 Δ +0.87(t 1.5)· ≤−6% 尾部 n=4 读不出(2020-03 危机串开买 T+5 −3% ~ −10%)"
)
#: futures_global_spot_em 里认的品种名(标普/纳指期货)
_US_INDEX_NAMES = ("标普", "纳斯达克", "纳指")
#: `#634`(2026-09-17)· A50 期指(同一张表 `futures_global_spot_em` · 名 `A50期指当月连续` 等)—— **只读数不参与降档**:
#: 两档降档线(spec §2.F)只按美股 worst;A50 单独收成 `a50_pct`(优先 `当月连续`)供卡一【隔夜】行印,
#: 此前模板要「A50 <%>」而机械包从没产过这个数 ⇒ 卡面每日只能写「未核」。
_A50_NAMES = ("A50",)


def _pct_or_none(v: Any) -> float | None:
    """涨跌幅单元格 → float · 非数 / NaN / inf ⇒ None(远月无成交合约在东财表里是 NaN,不是 0)."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


#: 外盘期货现货接口(akshare · 期货类按 2026-09-17 拍板保持原源)的网络超时 —— 防挂死(DEC-136)
_AK_SOCKET_TIMEOUT = 90


@contextlib.contextmanager
def _quiet_stderr() -> Iterator[None]:
    """ak.* 调用期间:① 吞 stderr(防 stdio 死锁)② 设 socket 超时防网络无限挂死(DEC-136).

    原从 `akshare_adapter` 借用;该适配器随 DEC-230 删除,本模块是这一版(带超时)的唯一使用方。
    """
    old = socket.getdefaulttimeout()
    socket.setdefaulttimeout(_AK_SOCKET_TIMEOUT)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            yield
    finally:
        socket.setdefaulttimeout(old)


#: 美股现货指数(上一常规交易日收盘涨跌 · iFinD `ths_hq` · 与 MCP `get_us_stock_daily` 同一取数函数)
_US_SPOT_INDEXES: tuple[tuple[str, str], ...] = (
    ("^GSPC", "标普500"),
    ("^NDX", "纳指100"),
    ("^SOX", "费城半导体"),
)
#: 现货 worst 集合(与期货降档集合同口径:标普 / 纳指;费城半导体只印读数)
_US_SPOT_WORST_KEYS: tuple[str, ...] = ("标普500", "纳指100")


def _fetch_us_spot() -> dict[str, Any]:
    """美股现货指数上一常规交易日涨跌(`pending_work #855` · 2026-10-09)· 挂了如实返 no_data.

    🔴 为什么要它:`_fetch_us_futures` 读东财「涨跌幅」,对的是**最近一次结算价**;北京 06:00 时结算已在美股收盘后,
    读数只剩盘后波动 —— 10-08 美股现货 NDX −1.39% · SOX −3.39%,期货读数却是 +0.27%。常规时段的崩跌在期货读数里结构上看不见。
    本函数只产读数并排印(降档线仍读期货 · 改不改由用户拍板 · 报告 Q3)。
    """
    try:
        from src.mcp_servers.us_market import ifind_us_daily

        quotes: dict[str, float] = {}
        dates: set[str] = set()
        stale: list[str] = []
        emergency_src: set[str] = set()
        for ticker, name in _US_SPOT_INDEXES:
            try:
                bars = ifind_us_daily(ticker, "5d")
            except Exception:  # noqa: BLE001 · 单个指数缺不毁整行
                continue
            if not bars:
                continue
            last = bars[-1]
            pct = _pct_or_none(last.get("pct_change"))
            if pct is None:
                continue
            # iFinD 行情池烧穿时走 tushare 应急(`us_index_daily_emergency`):源更新时点不由我们定 ⇒
            # 末根早于「上一个工作日」就不进闸(拿前天的跌幅当昨夜读数比没有更坏)· 代用指数如实标进名字
            src_tag = str(last.get("data_source") or "ifind")
            if src_tag != "ifind":
                if str(last.get("date") or "") < _prev_weekday_iso():
                    stale.append(f"{name} 末根 {last.get('date')}")
                    continue
                if last.get("proxy"):
                    name = f"{name}〔{last['proxy']}〕"
                emergency_src.add(src_tag)
            quotes[name] = pct
            dates.add(str(last.get("date") or ""))
        # 🔴 2026-10-23(iFinD 行情池烧穿 · 庭日 10-22):tushare 应急日线与新浪日线早上都只到 10-21 ⇒ 现货「未读到」、
        #    闸只剩期货 −0.03%,而 10-22 美股收盘纳指 −2.57% · 标普 −1.21% · 费城半导体 −6.7% ⇒ 预核写「无冲击」。
        #    标普 / 纳指缺(或只有过期行)⇒ 退东财全球指数实时(收盘后涨跌幅 = 当日收盘涨跌 · 预核期货本来就读东财)。
        _have = {k.split("〔")[0] for k in quotes}
        if any(k not in _have for k in _US_SPOT_WORST_KEYS):
            for name, pct in _fetch_us_spot_em().items():
                if name.split("〔")[0] not in _have:
                    quotes[name] = pct
                    emergency_src.add(US_SPOT_EM_SOURCE)
                    dates.add(_prev_weekday_iso())
        if not quotes:
            why = "iFinD 美股指数无行"
            if stale:
                why += f" · 应急源未更新到上一工作日({' · '.join(stale)})"
            return {"ok": False, "why": why}
        worst_keys = [v for k, v in quotes.items() if k.split("〔")[0] in _US_SPOT_WORST_KEYS]
        return {
            "ok": True,
            "quotes": quotes,
            "date": max(dates) if dates else None,
            "worst_pct": min(worst_keys) if worst_keys else None,
            **({"source": sorted(emergency_src), "stale": stale} if emergency_src or stale else {}),
        }
    except Exception as e:  # noqa: BLE001 · 外部接口:任何失败 = no_data 如实报
        return {"ok": False, "why": f"{type(e).__name__}: {e!s:.120}"}


#: 现货兜底源标签(东财全球指数实时 · akshare `index_global_spot_em`)
US_SPOT_EM_SOURCE = "em_global_index"
#: 东财代码 → 现货名(东财「NDX · 纳斯达克」实为纳斯达克综合 —— 昨收 26,702.86 = IXIC · 如实标代用)
_US_SPOT_EM: dict[str, str] = {"SPX": "标普500", "NDX": "纳指100〔纳斯达克综合 · 东财实时〕"}


def _fetch_us_spot_em() -> dict[str, float]:
    """东财全球指数实时 → {现货名: 涨跌幅%}(烧穿兜底 · 2026-10-23)· 取不到 / 不新 ⇒ {}.

    只认行情时间晚于「上一工作日次日 03:00 北京」的行(= 上一常规交易日美股收盘之后;美国假日那天行情时间更早 ⇒ 不认)。
    费城半导体不在这张表(半导体 β 退 worst · `us_direction_drivers` 已标「SOX 缺」)。
    """
    import time as _time
    from datetime import date, timedelta

    from src.mcp_servers._helpers import no_proxy_env

    df = None
    for attempt in range(2):  # 隔 3 秒再试一次(网络偶发)
        try:
            import akshare as ak

            # 🔴 `#1072`:东财 push2 经本机代理必断(10-30 06:57 两次 ConnectionError · 11-01 实测经代理断、直连 200)⇒
            #    这条兜底上线后第一个烧穿周五就没生效,现货缺、闸只剩期货。国内源摘代理(DEC-129 同款)。
            with no_proxy_env():
                df = ak.index_global_spot_em()
            break
        except Exception as e:  # noqa: BLE001 · 外部接口:失败 = 没有兜底(闸照旧只读期货 · 如实写)
            logger.warning(
                f"sentinel · 东财全球指数兜底第 {attempt + 1} 次失败 · {type(e).__name__}"
            )
            _time.sleep(3)
    if df is None:
        return {}
    floor = f"{date.fromisoformat(_prev_weekday_iso()) + timedelta(days=1)} 03:00"
    out: dict[str, float] = {}
    for _, r in df.iterrows():
        name = _US_SPOT_EM.get(str(r.get("代码") or ""))
        pct = _pct_or_none(r.get("涨跌幅"))
        if name is None or pct is None or str(r.get("最新行情时间") or "") < floor:
            continue
        out[name] = pct
    return out


def _prev_weekday_iso() -> str:
    """北京今天之前最近一个**美股交易日**(美股上一常规交易日 · 扣周末与 NYSE 假日 · `src.core.us_calendar`).

    🔴 台账 #1397(2026-12-03):原只扣周末不扣美国假日 —— 11-26 感恩节休市,11-27 早上 11-25 的现货日线被判「过期」、
    东财兜底按 11-26 收盘后的时刻卡掉 11-25 的行情 ⇒ 预核包印「现货缺」,其实是休市。函数名沿用(三处调用)。
    """
    from src.core.time_utils import today_cn
    from src.core.us_calendar import prev_us_trading_day

    return prev_us_trading_day(today_cn()).isoformat()


def us_holiday_line(today: date | None = None) -> str | None:
    """北京昨天到上一美股交易日之间夹着 NYSE 假日 ⇒ 一行「美股休市」(纯日历 · 没有 ⇒ None)."""
    from datetime import timedelta

    from src.core.time_utils import today_cn
    from src.core.us_calendar import is_us_trading_day, prev_us_trading_day

    t = today or today_cn()
    last = prev_us_trading_day(t)
    gaps = []
    x = t - timedelta(days=1)
    while x > last:
        if x.weekday() < 5 and not is_us_trading_day(x):
            gaps.append(x)
        x -= timedelta(days=1)
    if not gaps:
        return None
    days = "、".join(g.isoformat() for g in sorted(gaps))
    return f"- 🗓 美股 {days} 休市(NYSE 假日)⇒ 下面的现货 / 期货读数是上一常规交易日 {last.isoformat()} 的(休市不是缺数)"


def merge_gate_worst(us: dict[str, Any]) -> dict[str, Any]:
    """降档闸读数 = 期货 worst 与现货 worst **取更差者**(纯函数 · DEC-277 ③ · 2026-10-09用户拍板).

    🔴 为什么:期货涨跌对的是**最近一次结算价**,北京 06:00 读到的只剩美股收盘后的波动 ——
    10-08 现货 NDX −1.39% · SOX −3.39% · SPX −0.47%(iFinD · 与 Yahoo / TradingKey 交叉核过),
    期货读数却是 +0.27%。闸要防的是「美股隔夜大跌」,常规时段的跌幅只在现货里。
    规则:两边都有 ⇒ min;只有一边 ⇒ 用那一边(期货挂了不再 fail-closed 成「无读数」);
    两边都没有 ⇒ 原样返回(`ok=False` · 裁量归哨兵)。期货 / 现货各自的 worst 与取自哪边并排留痕。
    """
    spot = us.get("spot") or {}
    fut = us.get("worst_pct") if us.get("ok") else None
    spt = spot.get("worst_pct") if spot.get("ok") else None
    if fut is None and spt is None:
        return us
    out = dict(us)
    out["futures_worst_pct"] = fut
    out["spot_worst_pct"] = spt
    if fut is None or (spt is not None and spt < fut):
        out["worst_pct"], out["worst_basis"] = spt, "现货"
    else:
        out["worst_pct"], out["worst_basis"] = fut, "期货"
    if not us.get("ok"):
        out["futures_why"] = us.get("why")
        out.setdefault("quotes", {})
    out["ok"] = True
    return out


def _fetch_us_futures() -> dict[str, Any]:
    """标普/纳指期货实时读数 · 挂了如实返 no_data(不猜不编)."""
    try:
        import akshare as ak

        with _quiet_stderr():
            df = ak.futures_global_spot_em()
        rows: dict[str, float] = {}
        name_col, pct_col = None, None
        for c in df.columns:
            if "名称" in str(c):
                name_col = c
            if "涨跌幅" in str(c):
                pct_col = c
        if name_col is None or pct_col is None:
            return {"ok": False, "why": f"列名不识别: {list(df.columns)[:8]}"}
        a50: dict[str, float] = {}
        for _, r in df.iterrows():
            nm = str(r[name_col])
            # 🔴 NaN 不是读数(2026-09-17 真调:`A50期指2706` 等远月合约涨跌幅是 NaN)——
            #    `float(nan)` 不抛异常,不拦就会被当成一个数进卡面 / 进 `min()`。
            pct = _pct_or_none(r[pct_col])
            if pct is None:
                continue
            if any(k in nm for k in _A50_NAMES):
                a50[nm] = pct
                continue  # A50 不进美股降档集合
            if any(k in nm for k in _US_INDEX_NAMES):
                rows[nm] = pct
        if not rows:
            return {"ok": False, "why": "无标普/纳指期货行"}
        out: dict[str, Any] = {"ok": True, "quotes": rows, "worst_pct": min(rows.values())}
        if a50:
            # 优先连续合约(东财表名 `A50期指当月连续` · 2026-09-17 真调无「主连」字样);没有就取第一行
            nm = next((k for k in a50 if "连续" in k or "主连" in k), next(iter(a50)))
            out["a50_pct"], out["a50_name"] = a50[nm], nm
        return out
    except Exception as e:  # noqa: BLE001 · 外部接口:任何失败=no_data 如实报
        return {"ok": False, "why": f"{type(e).__name__}: {e}"}


_SUSPENSION_SOURCE = "ifind:ths_rq.tradeStatus+问财停复牌"


def _wencai_event_codes(d: date, event: str) -> set[str]:
    """问财「{日}停牌」/「{日}复牌」当日事件票(-4001 = 当日无此类事件 ⇒ 空集 · 其余错误上抛)."""
    from src.fetch.ifind_http import IfindAPIError, ths_wc

    try:
        rows, _ = ths_wc(f"{d.year}年{d.month}月{d.day}日{event}", caller="sentinel_suspension")
    except IfindAPIError as e:
        if e.errorcode == -4001:
            return set()
        raise
    return {str(r.get("股票代码") or "").split(".")[0] for r in rows if r.get("股票代码")}


def suspended_codes(
    watch: list[str], status_by_code: dict[str, str], new: set[str], resumed: set[str]
) -> set[str]:
    """今日停牌 =(上一交易日快照仍停牌 − 今日复牌)∪ 今日新停牌(纯函数 · 只答观察面)."""
    carried = {c for c in watch if "停牌" in (status_by_code.get(c) or "")}
    return ((carried - resumed) | new) & set(watch)


def _fetch_suspensions(d: date, codes: list[str]) -> dict[str, Any]:
    """观察面今日停牌(iFinD 实时状态 + 问财当日停复牌事件)· 取不到如实 no_data."""
    try:
        from src.fetch.ifind_realtime import quotes

        status = {
            c: str(q.get("trade_status") or "") for c, q in quotes(codes, "tradeStatus").items()
        }
        new, resumed = _wencai_event_codes(d, "停牌"), _wencai_event_codes(d, "复牌")
        return {
            "ok": True,
            "codes": suspended_codes(codes, status, new, resumed),
            "new": sorted(new & set(codes)),
            "resumed": sorted(resumed & set(codes)),
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": f"{type(e).__name__}: {e}"}


def _watch_faces(conn: psycopg.Connection[Any], d: date) -> dict[str, Any]:
    """观察面:活跃持仓 + 今日活的**卖出**预案票(W5j 起 · 买入预案票与 armed 买入腿明细 / 竞价买腿两面已删)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code FROM holdings WHERE closed_at IS NULL")
        holding_codes = sorted({str(r["code"]) for r in cur.fetchall()})
        cur.execute(
            """
            SELECT DISTINCT code FROM trade_plans
            WHERE status IN ('provisional','born','armed','triggered','partial')
              AND expiry >= %s
              AND side IN ('sell','reduce')
            """,
            (d,),
        )
        plan_codes = sorted({str(r["code"]) for r in cur.fetchall()})
    return {
        "holding_codes": holding_codes,
        "plan_codes": plan_codes,
        "all_codes": sorted(set(holding_codes) | set(plan_codes)),
    }


def _default_report_query(codes: list[str], begin: str, end: str) -> list[dict[str, Any]]:
    from src.fetch.ifind_http import ths_report_query

    return ths_report_query(codes, begin, end)


#: 往回找「上一交易日」的最多步数 —— 超过仍没找到 ⇒ 按日历不可用处理(A 股最长休市 11 个自然日)
_PREV_TD_MAX_BACK = 30
#: 日历不可用时的自然日退路宽度 —— 必须盖住最长休市:2024 / 2026 / 2027 春节最后交易日到节后首日
#: 都隔 **11** 个自然日(`config/trade_calendar_*.yaml` 现算),取 14 = 宁多不漏
#: (多印几条上一晚已看过的旧公告,代价远小于漏一条减持 / 立案)
_WINDOW_FALLBACK_DAYS = 14


def overnight_window_from(
    d: date, *, is_trading_day: Callable[[date], bool | None] | None = None
) -> tuple[date, str | None]:
    """隔夜窗起点日 = **d 之前最近的交易日**(窗 = 该日 15:00 北京 → 现在)· 返 (起点日, 退路说明 | None).

    病(`#780` · 2026-09-28):此前写死 `d - 1 自然日` ⇒ 每个周一 / 节后首日,上一交易日 15:00 之后
    发布的公告与快讯整段落在窗外。实证 09-28(中秋 + 周末后首日)包印「窗 09-27 15:00 起 · XXXXXX
    零命中」,而某股 2026-053 股东减持计划 **09-24 17:32** 发布 —— 正落在真隔夜窗(09-24 15:00 起)里;
    09-21 周一包同样印「窗 09-20 15:00 起」(周五收盘后到周日 15:00 整段不看)。
    收盘后发布的公告全部进来,跨周末 / 长假自动覆盖(周一 ⇒ 上周五 · 10-08 ⇒ 09-30)。

    日历读不出(`trading_day_or_none` 返 None:yaml 缺 / 坏 / 该年没灌)或回看 `_PREV_TD_MAX_BACK` 天找不到交易日
    ⇒ 退 `_WINDOW_FALLBACK_DAYS` 自然日宽窗 + warning,说明句随覆盖句印出(**宁多不漏** · 读方看得见窗是退路)。
    `is_trading_day` 只供单测注入;生产走 `src.core.time_utils.trading_day_or_none`(按需载入该年日历)。
    """
    probe = is_trading_day or trading_day_or_none
    t = d - timedelta(days=1)
    for _ in range(_PREV_TD_MAX_BACK):
        verdict = probe(t)
        if verdict is None:
            break  # 日历答不出 ⇒ 退路(不猜)
        if verdict:
            return t, None
        t -= timedelta(days=1)
    fallback = d - timedelta(days=_WINDOW_FALLBACK_DAYS)
    note = f"⚠️ 交易日历不可用 ⇒ 退自然日 {_WINDOW_FALLBACK_DAYS} 天宽窗(宁多不漏)"
    logger.warning(f"sentinel_precheck · 隔夜窗起点 · {note} · d={d} · 窗起 {fallback}")
    return fallback, note


def merge_overnight_sources(
    codes: list[str],
    *,
    since: datetime,
    window_from: date,
    cls_hits: dict[str, list[str]],
    pg_rows: list[dict[str, Any]],
    ifind_rows: list[dict[str, Any]] | None,
    ifind_err: str | None,
    pg_err: str | None = None,
    window_note: str | None = None,
) -> tuple[dict[str, list[str]], str]:
    """三源并成 `{code: [titles]}` + 一句「查了哪几源 · 窗口起止」· 纯函数(`#704`).

    - iFinD 行:`ctime` 解析得到 ⇒ 按 `since` 截;解析不到 ⇒ 按 `reportDate ≥ window_from` 留(宁多勿漏);
    - PG 行:写方已按 `published_at ≥ since` 取,这里只做同题去重;
    - 快讯行:调用方已带主体 / 提及后缀,原样并入;
    - 同一条公告在 iFinD 与 PG 各来一份 ⇒ 去空白同题即重复(先到先留);
    - **零命中的那句必须说清源与窗**:三源里任一源失败 ⇒ 句子里写明,读方不许把「只剩本地源的零」读成「无公告」;
    - `window_note`(`#780`):窗起点走了日历不可用退路时的说明 —— 紧跟窗起点印,读方看得见这是宽窗不是上一交易日。
    """
    from src.fetch.announcement_job import _parse_ts

    out: dict[str, list[str]] = {}
    seen: dict[str, set[str]] = {}
    want = set(codes)

    def _add(code: str, title: str) -> None:
        key = "".join(str(title).split())
        if not key or code not in want:
            return
        if key in seen.setdefault(code, set()):
            return
        seen[code].add(key)
        out.setdefault(code, []).append(title)

    n_ifind = 0
    for r in ifind_rows or []:
        code = str(r.get("thscode") or "")[:6]
        if code not in want:
            continue  # 批量直查返回体里可能带观察面外的票(同名等)· 不计入覆盖句
        ts = _parse_ts(r.get("ctime"))
        if ts is not None and ts < since:
            continue
        if ts is None and str(r.get("reportDate") or "")[:10] < window_from.isoformat():
            continue
        n_ifind += 1
        _add(code, f"[公告]{r.get('reportTitle') or ''}")
    n_pg = 0
    for r in pg_rows:
        n_pg += 1
        _add(str(r.get("code") or ""), f"[公告]{r.get('title') or ''}")
    n_cls = 0
    for code, titles in cls_hits.items():
        for t in titles:
            n_cls += 1
            _add(code, f"[快讯]{t}")
    bits = [f"窗 {window_from:%m-%d} 15:00 起"]
    if window_note:
        bits.append(window_note)  # 2026-09-28 #780:退路宽窗必须说破(否则读方以为窗起 = 上一交易日)
    if ifind_err:
        bits.append(f"🔴 iFinD report_query 直查失败({ifind_err})⇒ 只剩本地源,零命中不能读成无公告")
    else:
        bits.append(f"iFinD report_query 直查 {n_ifind} 行")
    bits.append(
        f"🔴 PG company_announcement 读取失败({pg_err})"
        if pg_err
        else f"PG company_announcement {n_pg} 行"
    )
    bits.append(f"cls 快讯 {n_cls} 行")
    return out, "源:" + " · ".join(bits)


def _cls_overnight_hits(
    conn: psycopg.Connection[Any], codes: list[str], since: datetime
) -> dict[str, list[str]]:
    """隔夜窗 cls_telegraph 命中标题(带主体 / 提及后缀)· {code: [titles]}."""
    out: dict[str, list[str]] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT title, matched_codes, source FROM cls_telegraph "
            "WHERE publish_ts >= %s AND matched_codes && %s::text[]",
            (since, codes),
        )
        rows = cur.fetchall()
    # AUDIT-2026-09-16 N1(`#647`):标题后缀标「主体 / 被提及」—— 600547 山东黄金被森合高科的
    # 快讯当客户点名,预核包此前把那条标题原样挂在 600547 名下,哨兵据此写错了名。
    from src.fetch.news_entities import foreign_title_codes
    from src.fetch.telegraph_roles import load_names, role_suffix

    names = load_names(conn, [c for r in rows for c in (r["matched_codes"] or [])])
    for r in rows:
        mc = [str(c) for c in (r["matched_codes"] or [])]
        title = str(r["title"] or "")
        # DEC-230 §6.23:外媒行的主体 = 标题英文名点到的票(正文引用 / 顺带 = 提及)
        en_subjects = foreign_title_codes(r.get("source"), title)
        for c in mc:
            if c in codes:
                out.setdefault(c, []).append(
                    title + role_suffix(c, mc, title=title, names=names, en_title_codes=en_subjects)
                )
    return out


def _overnight_announcements(
    conn: psycopg.Connection[Any],
    codes: list[str],
    d: date,
    *,
    report_query: Any = None,
) -> tuple[dict[str, list[str]], str]:
    """隔夜窗(上一交易日 15:00 → 现在)三源并读 · 返 ({code: [titles]}, 源覆盖一句)(`#704` · 2026-09-18).

    此前只读 `cls_telegraph` ⇒ 2026-09-18 包对 XXXXXX 写「零命中(本地源)」,而哨兵本职
    `search_announcement(XXXXXX, days=3)` 走 iFinD `report_query` 现查返 5 条(两条落在隔夜窗)。
    公告存在性这一格若漏的是减持 / 立案 / 预亏类,四类白名单 `overnight_announcement` 整类失明。
    ⇒ 主源改 iFinD `report_query` 逐窗直查(同 `search_announcement` 那条腿 · 观察面一次批量调用 · 公告池),
    PG `company_announcement`(17:15 灌库)与快讯并读;三源各自失败只少那一源,并写进覆盖句。
    `-4001`(歧义码:窗内无公告 / 参数错)按「iFinD 0 行」读并在句子里标出 —— PG 与快讯仍在。
    窗起点 = `overnight_window_from(d)`(`#780` · 2026-09-28:上一交易日,不是自然日昨天)。
    """
    if not codes:
        return {}, "观察面为空"
    tz = now_cn().tzinfo
    window_from, window_note = overnight_window_from(d)
    since = datetime.combine(window_from, datetime.min.time(), tzinfo=tz).replace(hour=15)
    cls_hits = _cls_overnight_hits(conn, codes, since)
    pg_rows: list[dict[str, Any]] = []
    pg_err: str | None = None
    try:
        # savepoint:表缺 / 列缺不毒化外层事务
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT code, title, published_at, ann_date FROM company_announcement "
                "WHERE code = ANY(%s::text[]) AND published_at >= %s",
                (codes, since),
            )
            pg_rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 单源失败只少这一源(写进覆盖句)
        pg_err = f"{type(e).__name__}: {e!s:.80}"
        logger.warning(f"sentinel_precheck · company_announcement 读取失败 · {pg_err}")
    ifind_rows: list[dict[str, Any]] | None = None
    ifind_err: str | None = None
    try:
        from src.fetch.code_normalize import normalize_to_tushare

        rq = report_query or _default_report_query
        ifind_rows = rq(
            [normalize_to_tushare(c) for c in codes], window_from.isoformat(), d.isoformat()
        )
    except Exception as e:  # noqa: BLE001
        if "errorcode=-4001" in str(e):
            ifind_rows = []  # 歧义码:窗内无公告 / 参数错 —— 按 0 行读,PG 与快讯仍在
            logger.info("sentinel_precheck · iFinD report_query 隔夜窗 -4001(按 0 行读)")
        else:
            ifind_err = f"{type(e).__name__}: {e!s:.80}"
            logger.warning(f"sentinel_precheck · iFinD report_query 隔夜窗直查失败 · {ifind_err}")
    return merge_overnight_sources(
        codes,
        since=since,
        window_from=window_from,
        cls_hits=cls_hits,
        pg_rows=pg_rows,
        ifind_rows=ifind_rows,
        ifind_err=ifind_err,
        pg_err=pg_err,
        window_note=window_note,
    )


# 🪦 W5j:`classify_gap`(armed 买入腿跳空分类 · `#529`)随买腿跳空面删


def _fmt_pct(v: Any) -> str:
    """百分数两位小数带号 · 读不懂原样."""
    try:
        return f"{float(v):+.2f}%"
    except (TypeError, ValueError):
        return f"{v}%"


def us_shock_band(worst: float | None) -> str:
    """美股冲击读数档(纯函数 · DEC-277 ③′):`none` / `shock`(≤−2%)/ `tail`(≤−3.5%)· 只决定印哪段读数."""
    if worst is None:
        return "none"
    if worst <= _US_FULL_DEGRADE:
        return "tail"
    return "shock" if worst <= _US_AUCTION_DEGRADE else "none"


def legacy_degrade_level(worst: float | None) -> str:
    """旧闸会给的档(影子账本口径 · 纯函数):`none` / `auction_degrade` / `full_degrade`."""
    band = us_shock_band(worst)
    return {"tail": "full_degrade", "shock": "auction_degrade"}.get(band, "none")


def direction_xs(us: dict[str, Any]) -> dict[str, tuple[float | None, str | None]]:
    """各方向的美股自变量(纯函数):半导体 = 费城半导体现货;其余 = 闸读数 worst(期货与现货更差者).

    半导体读不到 SOX ⇒ 退 worst 并标 `worst(SOX 缺)`;worst 也没有 ⇒ (None, None)。
    """
    worst = us.get("worst_pct") if us.get("ok") else None
    spot = us.get("spot") or {}
    sox = (spot.get("quotes") or {}).get("费城半导体") if spot.get("ok") else None
    out: dict[str, tuple[float | None, str | None]] = {}
    for dk in DIRECTIONS:
        if dk == "semi" and sox is not None:
            out[dk] = (float(sox), "sox")
        elif worst is not None:
            out[dk] = (float(worst), "worst" if dk != "semi" else "worst(SOX 缺)")
        else:
            out[dk] = (None, None)
    return out


# 🪦 W5j:`is_chase_auction_leg` / `classify_auction_band`(竞价买腿对带 · DEC-277 ③′ 判据 B)随竞价买腿带删


def _beta_line(us: dict[str, Any]) -> str | None:
    """方向 β 一行(卡面 / md 共用口径)."""
    db = us.get("direction_beta") or {}
    if not db:
        return None
    parts = []
    for dk in DIRECTIONS:
        b = db.get(dk) or {}
        beta = b.get("beta")
        if beta is None:
            continue
        tag = "回落" if b.get("fallback") else ("夹值" if b.get("clipped") else f"n{b.get('n')}")
        x = b.get("x_pct")
        exp = b.get("expected_gap_pct")
        xl = X_LABEL.get(str(b.get("x_used") or "").split("(")[0], b.get("x_used") or "—")
        parts.append(
            f"{DIRECTION_LABEL[dk]} β{float(beta):.2f}({tag})× {xl} "
            + ("—" if x is None else f"{float(x):+.2f}%")
            + ("" if exp is None else f" ⇒ 预期跳空 {float(exp):+.2f}%")
        )
    return "- 方向 β(滚动 60 个 A 股日 · 夹 [0.10, 0.80] · DEC-277 ③′):" + " · ".join(parts)


#: 隔夜事实清单那一段最多印几条(全量在 PG `overnight_fact_list` · 读口 `catalyst_disposals.fact_list`)
FACT_LIST_SHOWN = 60
_HINT_CN = {"maybe_positive": "可能正面", "maybe_negative": "可能负面", "unclear": "判不出"}
_POL_CN = {"positive": "正面", "negative": "负面", "neutral": "中性"}


# rule:judge.fact_polarity
def _ruled_cell(conn: psycopg.Connection[Any], f: dict[str, Any], d: date) -> str:
    """硬事实那一行的「已裁」一格(读口 `book_basis.model_polarity_of` · 谁 · 几点 · 为什么)· 不是硬事实 ⇒ 空串."""
    from src.core.book_basis import PolarityReadError, model_polarity_of
    from src.db.catalyst_disposals import COURT_TASK, RULER_ZH

    if f.get("source") != "hard_facts" or f.get("source_id") is None:
        return ""
    try:
        mv = model_polarity_of(conn, int(f["source_id"]), d)
    except PolarityReadError as e:
        return f" · 🔴 正负面裁定读不到({str(e)[:60]})⇒ 不是没人裁过"
    if mv is None:
        return " · 未裁"
    by = str(mv.get("by") or "")
    who = "庭" if by == COURT_TASK else RULER_ZH.get(by, by)
    at = str(mv.get("at") or "")
    when = f"{at[5:10]} {at[11:16]}" if len(at) >= 16 else "—"
    ref = (
        f"裁定 #{mv['ruling_id']}"
        if mv.get("source") == "ruling"
        else f"落对象 #{mv['disposal_id']}"
    )
    cell = f" · {who}已裁 {_POL_CN.get(str(mv['polarity']), mv['polarity'])}({when} · {ref}):{str(mv.get('why') or '')[:60]}"
    pr = mv.get("prior") or {}
    if isinstance(pr, dict) and pr.get("by") and pr.get("by") not in (by, "machine"):
        cell += f"(此前 {RULER_ZH.get(str(pr['by']), pr['by'])} {_POL_CN.get(str(pr.get('polarity')), pr.get('polarity'))})"
    return cell


# rule:sentinel.catalyst_disposal
# rule:judge.fact_polarity
def overnight_fact_section(conn: psycopg.Connection[Any], d: date) -> list[str]:
    """隔夜事实清单(派工单 D 组 D7 第 1 条):机器先出清单并落库(`overnight_fact_list`)⇒ 预核包里印一段 ·
    哨兵每条落到四选一(`desk_act(op='catalyst_dispose')`)· 硬事实那几行印庭 / 执行官已裁的正负面(`_ruled_cell`)·
    读失败 ⇒ 印一行红(不拖垮预核包)."""
    from src.core import time_utils as _tu
    from src.db.catalyst_disposals import build_fact_list, fact_list, write_fact_list

    try:
        with conn.transaction():
            n = _tu.now_cn()
            added = write_fact_list(conn, d, build_fact_list(conn, d, n), now=n)
            facts = fact_list(conn, d)
    except Exception as e:  # noqa: BLE001 · 清单出不来 ⇒ 预核包照出、这一段印红(不是「没有隔夜事实」)
        logger.warning(f"[sentinel_precheck] 隔夜事实清单失败 · {type(e).__name__}: {e!s:.120}")
        return [
            "",
            "## 隔夜事实清单",
            "",
            f"- 🔴 清单没出成({type(e).__name__})⇒ **不是没有隔夜事实** · 直查硬事实表 / 收件箱 / 快讯",
        ]
    lines = [
        "",
        f"## 隔夜事实清单({len(facts)} 条 · 本次新增 {added} · 昨收之后)",
        "",
        "> 每条落到四选一:`desk_act(op='catalyst_dispose', task_id='overnight_sentinel', items=[{fact_ref, level, freshness, polarity, "
        "disposal ∈ pool / watch / map / skip, book?, target?, codes?, why}])` · 机器核条数(漏的回执点名)· 正负面一栏只是机器按标题的初判,读正文后裁。",
        "> 硬事实(`hf:`)那几行末尾印着庭 / 执行官已裁的正负面(谁 · 几点 · 为什么 · 没人裁过印「未裁」):你落对象时不同意就改,"
        "并在那条的 why 里写为什么(≥8 字 · 沿用还是改判都留痕)。",
        "",
    ]
    for f in facts[:FACT_LIST_SHOWN]:
        at = f.get("event_at")
        hm = at.astimezone(_CN).strftime("%m-%d %H:%M") if isinstance(at, datetime) else "—"
        lines.append(
            f"- `{f['fact_ref']}` {hm} · {f['source']} · {_HINT_CN.get(str(f['polarity_hint']), f['polarity_hint'])} · {str(f['summary'])[:120]}"
            + _ruled_cell(conn, f, d)
        )
    if len(facts) > FACT_LIST_SHOWN:
        lines.append(
            f"- … 另 {len(facts) - FACT_LIST_SHOWN} 条(全量 `catalyst_disposals.fact_list` · PG overnight_fact_list)"
        )
    if not facts:
        lines.append("- 昨收之后盯盘票面里没有新出的硬事实 / 急件 / 快讯")
    return lines


#: 外盘映射那一段的标题(十维页「多周市道」行与就绪说明都按这个名指路:`market_dims` 渲染「见哨兵预核包『外盘映射』段」)
EXTERNAL_MAP_TITLE = "外盘映射"


# rule:sentinel.catalyst_disposal
def external_map_section(conn: Any, d: date) -> list[str]:
    """外盘映射(收尾 A ⑪ · 批 0 前置第 11 项 · DEC-341 派工单 E1):隔夜动得大的外盘项 → 联动最强的 A 股板块与成交额靠前的成分
    (`external_map.overnight_lines` · 21:30 作业 `external_map` 落的联动表 · 读 `d` 之前最近一份)⇒ 一段读数。

    只是读数(不拦任何腿 · 不进叫醒条件):哨兵第 4 步把隔夜事实落到对象时,外盘类事实「映射到哪个板块」(`map`)按这一段的联动读数写。
    三种情形分开印:读失败(一行红 · 不是「没有大动」)· 联动表 / 外盘序列这一天读不到(⚪ · 不是没有大动)· 读到了但没有动得大的项。"""
    from src.fetch import external_map

    head = [
        "",
        f"## {EXTERNAL_MAP_TITLE}(隔夜大动的外盘项 → 联动最强的 A 股板块 · 只是读数 · `external_map.overnight_lines`)",
        "",
    ]
    try:
        with conn.transaction():
            rs = external_map.rows(conn, d)
            lines = external_map.overnight_lines(conn, d) if any(r.get("big") for r in rs) else []
    except Exception as e:  # noqa: BLE001 · 这一段读挂 ⇒ 预核包照出、这一段印红(不是「没有大动」)
        logger.warning(f"[sentinel_precheck] 外盘映射读失败 · {type(e).__name__}: {e!s:.120}")
        return [
            *head,
            f"- 🔴 外盘映射没读成({type(e).__name__})⇒ **不是没有大动** · 直查 `query_external_map`",
        ]
    if not rs:
        return [
            *head,
            "- ⚪ 联动表 / 外盘隔夜序列这一天读不到(21:30 `external_map` 没落 · 或外盘没有新的交易日)⇒ 不是没有大动 · "
            "直查 `query_external_map`",
        ]
    if not lines:
        return [
            *head,
            f"- 隔夜 {len(rs)} 项外盘都没有动得大(|涨跌| 自身分位 < {external_map.MOVE_PCTILE})· 联动表 {rs[0].get('calc_date')}",
        ]
    return [
        *head,
        "> 读法:相关是近 20 个配对日的联动(日收益与超额开盘缺口取大者)· 缺口弹性 = 外盘动 1% 板块开盘缺口约动多少 · "
        "样本小(n 小)读数噪声大;把外盘类隔夜事实落到对象(`map`)时引这里的哪一行写进 why",
        "",
        *[f"- {ln}" for ln in lines],
    ]


def _render_md(
    d: date,
    rows: list[dict[str, Any]],
    us: dict[str, Any],
    faces: dict[str, Any],
) -> str:
    icon = {"hit": "🔴", "clear": "✅", "no_data": "⚪", "llm_required": "🟡"}
    lines = [
        # 2026-10-13:原写死「05:58」(早期排班)· 现 06:57 全量 / 07:25 增量 ⇒ 印实际渲染时刻
        f"# 哨兵机械预核包 · {d.isoformat()}({now_cn():%H:%M} · 0-LLM · sentinel_precheck)",
        "",
        "> 四类白名单中可机械核的两类(停牌 / kill)+ 美股冲击读数已核(W5j 起买入腿跳空 / 竞价腿对带两面已删);",
        "> **公告语义否决、veto/shift_anchor 裁量、下注单 kill 核对归哨兵 LLM**。",
        "> 权威数据在 PG `mechanical_precheck_daily(scope='sentinel_am')`。",
        "",
        "## 市场级 · 美股读数",
    ]
    # 台账 #1397:美股前一晚休市 ⇒ 先印一行(读数是上一常规交易日的 · 不是缺)
    if (hl := us_holiday_line()) is not None:
        lines.append(hl)
    if us.get("ok"):
        for nm, pct in us["quotes"].items():
            lines.append(f"- {nm}: {pct:+.2f}%")
        worst = us["worst_pct"]
        fw, sw0 = us.get("futures_worst_pct"), us.get("spot_worst_pct")
        basis = (
            f"(期货与现货取更差者 · 取自{us.get('worst_basis') or '期货'} · "
            f"期货 {'—' if fw is None else f'{fw:+.2f}%'} / 现货 {'—' if sw0 is None else f'{sw0:+.2f}%'})"
            if us.get("worst_basis")
            else ""
        )
        if us.get("futures_why"):
            lines.append(f"- ⚪ 期货读数失败({us['futures_why']})· 降档闸改读现货")
        # DEC-277 ③′(2026-10-09用户拍板):市场级不再拦任何腿 —— 只印本档读数;
        #   (W5j 起竞价买腿对带段已删 · 方向 β 只印读数)
        band = us_shock_band(worst)
        if band == "tail":
            lines.append(
                f"- 🟠 **worst {worst:+.2f}% ≤ −3.5%(冲击读数 · 不拦任何腿)**{basis} · "
                "🛡️ 持仓保护提示:卖出侧保护腿照常 armed,开盘前过一遍持仓止损位"
            )
            lines.append(f"  - {_US_TAIL_READING}")
            lines.append(f"  - {_US_SHOCK_READING}")
        elif band == "shock":
            lines.append(f"- 🟡 **worst {worst:+.2f}% ≤ −2.0%(冲击读数 · 不拦任何腿)**{basis}")
            lines.append(f"  - {_US_SHOCK_READING}")
        elif sw0 is None:
            # 🔴 2026-10-23(`#996` · 哨兵登):现货缺 ⇒ worst 只剩期货,而期货涨跌对收盘后结算价算(#855)⇒
            #    看不见美股当天涨跌(10-22 纳指 −2.57% / 费半 −6.7%,这里却印「✅ −0.03% 无冲击」)⇒ 不给 ✅
            lines.append(
                f"- ⚪ worst {worst:+.2f}% 只按期货(现货缺 · 期货只含收盘后波动,不代表美股当天涨跌 · "
                f"冲击档判不了 —— 以快讯 / 外媒收盘为准){basis}"
            )
        else:
            lines.append(f"- ✅ worst {worst:+.2f}% 无冲击读数{basis}")
        # 🪦 W5j:影子账本「旧闸本会拦哪些买腿」一行随买腿跳空面与竞价买腿带删(对象没了)
        if (bl := _beta_line(us)) is not None:
            lines.append(bl)
    else:
        lines.append(f"- ⚪ 读数失败({us.get('why')})· 冲击档判不了 —— 裁量归哨兵")
    # `#855` / DEC-277 ③:现货指数并排(期货涨跌对的是结算价 ⇒ 美股常规时段跌幅只在现货里)
    #   降档闸读「期货与现货取更差者」(`merge_gate_worst`);费城半导体只印读数,不进 worst 集合
    spot = us.get("spot") or {}
    if spot.get("ok"):
        parts = " · ".join(f"{nm} {pct:+.2f}%" for nm, pct in spot["quotes"].items())
        lines.append(
            f"- 现货指数(上一常规交易日 {spot.get('date') or '—'} 收盘 · 标普 / 纳指进闸读数 · 费城半导体进半导体方向 β):{parts}"
        )
    else:
        lines.append(f"- 现货指数:⚪ 未读到({spot.get('why') or '—'})")
    # `#634`:A50 期指只读数不降档(卡一【隔夜】行的「A50 <%>」格从这里取;无行 ⇒ 写「未核」)
    if us.get("a50_pct") is not None:
        lines.append(
            f"- A50 期指({us.get('a50_name')}):{float(us['a50_pct']):+.2f}%(读数 · 不参与降档)"
        )
    else:
        lines.append("- A50 期指:⚪ 无读数(卡一【隔夜】A50 格写「未核」)")
    lines.append("")
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["code"] == MARKET_CODE:
            continue
        by_kind.setdefault(r["check_kind"], []).append(r)
    order = [
        ("suspension", "停牌核对"),
        # 🪦 W5j:「跳空预判(armed 买入腿)」「竞价腿对带」两段随买入腿退场删
        ("kill_price", "持仓 kill 隔夜比对 · 价格类"),
        ("kill_ratio", "持仓 kill 隔夜比对 · 比值类(close/WAC)"),
        # 🔴 DEC-212 §1.2 / E-2:`kill_capital` 整类退役 —— 段名同批删,**不留恒空的段**
        #    (留一个永远 0 条的段 = 让人以为「今天没有资金类命中」,而真相是这一类已经没有了;
        #     与 F0 那边删「资金z证据」入围源同一条处置)。历史资金条款现落 `kill_logic`。
        ("kill_announcement", "持仓 kill · 公告类"),
        ("kill_logic", "持仓 kill · 逻辑类(归哨兵/庭)"),
        ("announcement_presence", "隔夜公告/快讯存在性"),
    ]
    for kind, title in order:
        krows = by_kind.get(kind, [])
        if not krows:
            continue
        n_hit = sum(1 for r in krows if r["verdict"] == "hit")
        lines.append(f"## {title}({len(krows)} · 命中 {n_hit})")
        for r in krows:
            det = r["detail"]
            brief = det.get("why") or ""
            if kind == "kill_price" and "close" in det:
                brief = (
                    f"收 {det['close']} vs 阈 {det.get('threshold')}(缓冲 {det.get('buffer_pct')}%)"
                )
            elif kind == "kill_ratio":
                brief = det.get("note") or (
                    f"比值 {det.get('ratio')} vs 阈 {det.get('threshold')}(收 {det.get('close')})"
                )
            elif kind == "announcement_presence" and det.get("titles"):
                brief = f"{len(det['titles'])} 条:{det['titles'][0][:44]}"
            lines.append(f"- {icon[r['verdict']]} {r['code']} {r.get('item_key', '')} {brief}")
        lines.append("")
    _listed = {k for k, _ in order}
    for kind in sorted(k for k in by_kind if k not in _listed):
        krows = by_kind[kind]
        n_hit = sum(1 for r in krows if r["verdict"] == "hit")
        lines.append(f"## 其它预核类 `{kind}`({len(krows)} · 命中 {n_hit} · 渲染器未列段)")
        for r in krows:
            det = r["detail"] or {}
            brief = det.get("note") or det.get("why") or ""
            lines.append(
                f"- {icon.get(r['verdict'], '·')} {r['code']} {r.get('item_key', '')} {brief}"
            )
        lines.append("")
    lines.append(
        f"_观察面:持仓 {len(faces['holding_codes'])} · 卖出预案票 {len(faces['plan_codes'])}"
        f"(W5j 起买入腿 / 竞价买腿两面已删)· generated_at={now_cn().isoformat()}_"
    )
    return "\n".join(lines)


@transactional(operation="sentinel_precheck_run")
def run_sentinel_precheck(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    d = today_cn()
    faces = _watch_faces(conn, d)
    rows: list[dict[str, Any]] = []

    # 1 · 美股读数(市场级)
    us = _fetch_us_futures()
    us["spot"] = _fetch_us_spot()  # `#855` 现货读数
    us = merge_gate_worst(us)  # DEC-277 ③:闸读数 = 期货与现货取更差者
    # DEC-277 ③′:方向 β(半导体对 SOX · 其余对 worst · 60 日滚动)× 各方向美股自变量 ⇒ 预期跳空
    betas = compute_direction_betas(conn, d)
    xs = direction_xs(us)
    us["direction_beta"] = {
        dk: {
            **betas.get(dk, {}),
            "x_pct": xs[dk][0],
            "x_used": xs[dk][1],
            "expected_gap_pct": expected_gap_pct(
                float((betas.get(dk) or {}).get("beta", _DEFAULT_BETA)), xs[dk][0]
            ),
        }
        for dk in DIRECTIONS
    }
    us_detail: dict[str, Any] | None = None
    if us.get("ok"):
        worst = us["worst_pct"]
        band = us_shock_band(worst)
        us_detail = {
            "quotes": us["quotes"],
            "worst_pct": worst,
            # DEC-277 ③′:市场级不拦 ⇒ `degrade_level` 只剩 none / shock_reading;旧档进 `legacy_level`(影子账本)
            "degrade_level": "none" if band == "none" else "shock_reading",
            "shock_band": band,
            "legacy_level": legacy_degrade_level(worst),
            "gate_shape": "dec277_beta_band",
            "direction_beta": us["direction_beta"],
        }
        rows.append(
            {
                "code": MARKET_CODE,
                "check_kind": "us_shock",
                "verdict": "clear",
                "detail": {
                    **us_detail,
                    # `#634`:A50 只读数(不在 worst 集合里)
                    "a50_pct": us.get("a50_pct"),
                    "a50_name": us.get("a50_name"),
                    # `#855` / DEC-277 ③:现货指数上一常规交易日涨跌 · 闸读数取两边更差者
                    "spot": us.get("spot"),
                    "futures_worst_pct": us.get("futures_worst_pct"),
                    "spot_worst_pct": us.get("spot_worst_pct"),
                    "worst_basis": us.get("worst_basis"),
                    "futures_why": us.get("futures_why"),
                },
            }
        )
    else:
        rows.append(
            {
                "code": MARKET_CODE,
                "check_kind": "us_shock",
                "verdict": "no_data",
                "detail": {"why": us.get("why")},
            }
        )

    # 2 · 停牌
    susp = _fetch_suspensions(d, list(faces["all_codes"]))
    for code in faces["all_codes"]:
        if susp.get("ok"):
            hit = code in susp["codes"]
            rows.append(
                {
                    "code": code,
                    "check_kind": "suspension",
                    "verdict": "hit" if hit else "clear",
                    "detail": {"source": _SUSPENSION_SOURCE, "date": d.isoformat()},
                }
            )
        else:
            rows.append(
                {
                    "code": code,
                    "check_kind": "suspension",
                    "verdict": "no_data",
                    "detail": {"why": susp.get("why")},
                }
            )

    # 🪦 W5j:3 · gap 跳空预判(armed 买入腿)/ 3b · 竞价腿对带 / 影子账本(旧闸本会拦哪些买腿)三段随买入腿退场删
    market = _load_market_data(conn, list(faces["all_codes"]), d) if faces["all_codes"] else {}

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT ht.code, ht.kill_conditions, h.cost_price
            FROM holding_thesis ht
            JOIN holdings h ON h.code = ht.code AND h.account_id = ht.account_id
            WHERE ht.status='active' AND h.closed_at IS NULL
            """
        )
        theses = cur.fetchall()
    for t in theses:
        code = str(t["code"])
        md = market.get(code, {})
        _refs, _ref_dates = holding_ratio_refs(md, t.get("cost_price"), d)
        rows.extend(
            evaluate_kill_items(
                code,
                list(t["kill_conditions"] or []),
                close_price=md.get("close"),
                volume_ratio=md.get("volume_ratio"),
                ann_hits=md.get("ann_titles", []),
                ann_formal_error=md.get("ann_formal_error"),
                refs=_refs,
                ref_dates=_ref_dates,
            )
        )

    # 5 · 隔夜公告/快讯存在性(`#704`:iFinD 直查 + PG + 快讯三源 · 覆盖句随行印)
    ann, ann_src = _overnight_announcements(conn, faces["all_codes"], d)
    for code in faces["all_codes"]:
        titles = ann.get(code, [])
        rows.append(
            {
                "code": code,
                "check_kind": "announcement_presence",
                "verdict": "llm_required" if titles else "clear",
                "detail": {
                    "titles": titles[:8],
                    "why": (
                        f"隔夜窗有条目,语义归哨兵({ann_src})"
                        if titles
                        else f"隔夜窗零命中({ann_src})"
                    ),
                },
            }
        )

    replace_precheck(conn, trade_date=d, scope="sentinel_am", rows=rows)
    # 收尾 A ⑪ 外盘映射接进预核包
    fact_md = overnight_fact_section(conn, d) + external_map_section(conn, d)
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out = _OUTPUTS_DIR / f"sentinel_precheck-{d.strftime('%Y%m%d')}.md"
    out.write_text(_render_md(d, rows, us, faces) + "\n".join(fact_md), encoding="utf-8")
    n_hit = sum(1 for r in rows if r["verdict"] == "hit")
    n_nd = sum(1 for r in rows if r["verdict"] == "no_data")
    logger.info(f"[sentinel_precheck] {len(rows)} 行 · hit={n_hit} no_data={n_nd} → {out.name}")
    return {"status": "ok", "rows": len(rows), "hits": n_hit, "no_data": n_nd, "file": str(out)}


@transactional(operation="sentinel_precheck_incremental_run")
def run_sentinel_precheck_incremental(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """W1-6b(2026-09-11 · `#572` · AUDIT-2026-09-11 §3):**庭后增量预核**.

    病:06:45 全量预核包早于庭收工(09-11 庭 06:34 开 07:24 收 · 002636 两腿 07:08 落库)⇒ 当晚新裁的买入预案
    **结构上永远不在预核包**的停牌 / 跳空 / 公告存在性三段里,哨兵只能现场自查。
    做法:读今天 `sentinel_am` 已有行,对**不在其中**的观察面票补跑停牌 / 公告存在性两类机械项
    (🪦 W5j · 2026-11-23:armed 买腿跳空那一类随夜里买入腿退场删),
    `append_precheck` 追加进同一天同一 scope(不清 06:45 那批),并重渲 md。美股读数复用 06:45 那行
    (不再打一次外网)。06:45 全量包不存在 ⇒ 跳过(增量没有基线 · 不冒充全量)。
    """
    d = today_cn()
    existing = read_precheck(conn, trade_date=d, scope="sentinel_am")
    if not existing:
        logger.warning("[sentinel_precheck_incr] 今日无 06:45 全量包 · 增量跳过(不冒充全量)")
        return {"status": "skip", "why": "no_full_pack", "date": d.isoformat()}
    have = {(str(r["code"]), str(r["check_kind"]), str(r.get("item_key") or "-")) for r in existing}
    faces = _watch_faces(conn, d)
    new_codes = [c for c in faces["all_codes"] if (c, "suspension", "-") not in have]
    # 🪦 W5j:新买腿跳空增量随买腿跳空面删 ⇒ 增量只看新票
    if not new_codes:
        logger.info("[sentinel_precheck_incr] 06:45 之后无新票 · 无增量")
        return {"status": "ok", "added": 0, "date": d.isoformat()}
    # 美股读数复用 06:45 那行(detail.worst_pct / quotes)· 不再打外网
    us: dict[str, Any] = {"ok": False, "why": "06:45 行缺"}
    for r in existing:
        if r["code"] == MARKET_CODE and r["check_kind"] == "us_shock":
            det = r.get("detail") or {}
            if r["verdict"] != "no_data" and det.get("worst_pct") is not None:
                us = {
                    "ok": True,
                    "worst_pct": float(det["worst_pct"]),
                    "quotes": det.get("quotes") or {},
                    "a50_pct": det.get("a50_pct"),
                    "a50_name": det.get("a50_name"),
                    "spot": det.get("spot") or {},
                    "futures_worst_pct": det.get("futures_worst_pct"),
                    "spot_worst_pct": det.get("spot_worst_pct"),
                    "worst_basis": det.get("worst_basis"),
                    "futures_why": det.get("futures_why"),
                    "direction_beta": det.get("direction_beta") or {},
                }
            else:
                us = {"ok": False, "why": det.get("why") or "06:45 读数失败"}
            break
    rows: list[dict[str, Any]] = []
    if new_codes:
        susp = _fetch_suspensions(d, list(new_codes))
        for code in new_codes:
            if susp.get("ok"):
                rows.append(
                    {
                        "code": code,
                        "check_kind": "suspension",
                        "verdict": "hit" if code in susp["codes"] else "clear",
                        "detail": {
                            "source": _SUSPENSION_SOURCE,
                            "date": d.isoformat(),
                            "incremental": True,
                        },
                    }
                )
            else:
                rows.append(
                    {
                        "code": code,
                        "check_kind": "suspension",
                        "verdict": "no_data",
                        "detail": {"why": susp.get("why"), "incremental": True},
                    }
                )
    if new_codes:
        ann, ann_src = _overnight_announcements(conn, new_codes, d)
        for code in new_codes:
            titles = ann.get(code, [])
            rows.append(
                {
                    "code": code,
                    "check_kind": "announcement_presence",
                    "verdict": "llm_required" if titles else "clear",
                    "detail": {
                        "titles": titles[:8],
                        "why": (
                            f"隔夜窗有条目,语义归哨兵({ann_src})"
                            if titles
                            else f"隔夜窗零命中({ann_src})"
                        ),
                        "incremental": True,
                    },
                }
            )
    n = append_precheck(conn, trade_date=d, scope="sentinel_am", rows=rows)
    # 收尾 A ⑪ 外盘映射接进预核包
    fact_md = overnight_fact_section(conn, d) + external_map_section(conn, d)
    # 重渲 md(全量 + 增量)· 哨兵第 0 步读的是这份文件
    try:
        all_rows = read_precheck(conn, trade_date=d, scope="sentinel_am")
        _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        out = _OUTPUTS_DIR / f"sentinel_precheck-{d.strftime('%Y%m%d')}.md"
        out.write_text(_render_md(d, all_rows, us, faces) + "\n".join(fact_md), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 · md 重渲失败不影响 PG 追加(权威在 PG)
        logger.warning(f"[sentinel_precheck_incr] md 重渲失败 · {type(e).__name__}: {e!s:.100}")
    logger.info(f"[sentinel_precheck_incr] 新票 {len(new_codes)} → 追加 {n} 行")
    return {
        "status": "ok",
        "added": n,
        "new_codes": new_codes,
        "date": d.isoformat(),
    }


@scheduled_job(
    trigger="cron",
    operation="sentinel_precheck_incremental",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="7-8",
    minute="*/5",
)
def job_sentinel_precheck_incremental() -> dict[str, Any]:
    """07:00~08:55 每 5 分钟 · 庭后增量预核(W1-6b · `#572` · 10-18 改数据驱动):全量包之后新落库的单 / 腿 / 票补三类机械项.

    W5j(2026-11-23):新买腿那一半随买腿跳空面删,只剩新票。
    追加到新行时,同一班把两个早晨物化(kill 腿 06:20 · 方向图观察腿 06:30 · 均幂等)重跑一次,
    让晚收工的庭当晚新写的 kill / 点火位开盘前就有腿(原要等到 19:20 / 次日 06:3x)。
    (原第三个「挑战降档观察腿 06:35」随 DEC-316 挑战子代理退役 · 模块已删)
    """
    res = dict(run_sentinel_precheck_incremental() or {})  # conn 由 @transactional 注入
    if res.get("why") == "no_full_pack":
        logger.warning("[sentinel_precheck_incr] 今日全量包缺 ⇒ 补跑全量预核一次")
        return {"status": "ok", "full_pack_catchup": run_sentinel_precheck()}
    if res.get("added"):
        res["followups"] = _rerun_morning_materializers()
    return res


def _rerun_morning_materializers() -> dict[str, Any]:
    """两个早晨物化重跑一次(幂等 · 各自失败不拖别的 · 结果如实进回执)."""
    out: dict[str, Any] = {}
    try:
        from src.fetch.kill_materialize import _kill_materialize_job_body

        out["kill_materialize"] = _kill_materialize_job_body()
    except Exception as e:  # noqa: BLE001
        out["kill_materialize"] = {"error": f"{type(e).__name__}: {e!s:.150}"}
    try:
        from src.db.pool import db_session
        from src.fetch.ignition_watch_materialize import run_ignition_watch_materialize

        with db_session() as conn:
            out["ignition_watch_materialize"] = run_ignition_watch_materialize(conn)
    except Exception as e:  # noqa: BLE001
        out["ignition_watch_materialize"] = {"error": f"{type(e).__name__}: {e!s:.150}"}
    errs = [k for k, v in out.items() if isinstance(v, dict) and v.get("error")]
    if errs:
        logger.error(f"[sentinel_precheck_incr] 早晨物化重跑失败 {errs}")
    return {
        k: (v if not isinstance(v, dict) else {kk: v[kk] for kk in list(v)[:6]})
        for k, v in out.items()
    }


@scheduled_job(
    trigger="cron",
    operation="sentinel_precheck",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=6,
    minute=57,
)
def job_sentinel_precheck() -> dict[str, Any]:
    """06:57 哨兵机械预核包(06:55 除权平移之后 · 哨兵 07:30 第 0 步读;09:00 卡一兜底读它的美股行与持仓 kill · DEC-218 D1)."""
    return run_sentinel_precheck()
