"""市场全景读数(DEC-270 ⑤ · 2026-10-04 用户(略))· 0-LLM.

## 存哪

`intraday_analysis(task_id='market_panorama_daily', category='summary', scope='global')` 每个交易日一行(删后插 · 幂等):
- `data_layer.readings` —— 当日值与持续读数(N 日均 / 1 年分位)· 六条轴:量能 / 趋势广度 / 赚钱效应 / 资金 / 风格 / 估值
  + **龙头接力快读数**(1~5 日 · `LEADER_FAST_KEYS` · 预裁留席行逐票印 · DEC-270 ④)
- `analysis_layer` —— 状态档(低 / 中 / 高 · 按截至当日的近 250 日分布 · 只用当时已知数据)+ `breadth_trend_healthy`
  + `conditional`(当日所处档位下,历史上各打法的中位收益 / 胜率 / n · 只用已成熟的结果)
- `meta_layer.outcomes` —— 当日起四类打法的结果(成熟后回填:首板 / 二板 / 最高板龙头 次日开盘买持 5 日 · 市值前 300 创 60 日新高 次日开盘买持 20 日)
读口:MCP `query_intraday(task_id='market_panorama_daily', days_back=N)`;证据包「市场全景页」;三份就绪包一行;庭前预裁留席行。

## 读法(2024-01 ~ 2026-09 · `docs/audits/evidence/2026-10-04-intraday-style/` 下 `regime_backtest.py` / `leader_fast.py`)

- **16 个读数没有一个能稳定预测大盘 / 大小盘 / 科技的后 20 日方向**(最高 |t| 1.75 < 2 · 约 30 个独立窗)⇒ 读数不是**预测**。
  🔴 DEC-283(2026-10-11 用户拍板)起,其中的读数组成**环境档**的信号(DEC-312 起 11 个)(`src/analytics/env_gear.py` · 本 job 尾部写
  `env_gear_daily`):**环境档 = 风险上限,不是预测** —— 只管「今天总仓位最多多少、能不能新开仓」(亏钱效应扩散时少暴露),
  不择时、不改本页任何读数的含义;它也不是 DEC-212 §1.5 否掉的「情绪五相调仓」(判据与五相无关)。
- **龙头打法有没有用是一周到一个月的事,而且这层关系最近一年半变了**(用户 2026-10-04「龙头可能有效也就半个月 / 一个月 / 一周 ·
  拿两年数据看均值不对 · 不要盲目相信回测」)。四段核(各约 130 个交易日):龙头 5 日收益的非重叠自相关
  +0.26 / +0.28 / +0.04 / −0.18;「广度 + 趋势健康」分化 +3.38 vs −3.77 / +9.27 vs −4.60 / +1.35 vs +0.98 / −2.71 vs +0.62;
  快读数(昨龙头今日 / 空间板 5 日变化 / 昨龙头晋级 / 近 N 笔实现)前两段同向、后两段反向 ⇒ **慢的快的都不当开关**,
  快读数逐票摆给庭(庭再加题材与消息判),留席常开(用户二次拍板(略))。
  「广度 / 趋势健康」保留为环境读数(条件表一行 · 用户拍板保留):它描述环境是如实的,只是和打法的关系会变 ——
  机构 20 日在前半段 −1.16 vs −0.10、后半段 +4.44 vs +1.04(胜率 76% vs 55%)。条件表每格并印全史与近 `RECENT_TD` 日。
- 赚钱效应五数(昨停溢价 / 首板溢价 / 晋级 / 大面 / 炸板)**日值近白噪声**(lag-1 自相关 −0.05 ~ 0.16)⇒ 页上一律配 20 日均。
- 首板 / 二板无差别次日买在任何档位都是负的(中位 −0.5% ~ −2.7%)。

## 🔴 红线 8

只算读数与历史统计,不产判断、不下单;状态档是机械定义(判据五件登记 `constant_registry`)。
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import psycopg
import yaml

from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
TASK_ID = "market_panorama_daily"

#: 状态档的参照窗(交易日)· 档 = 当日值在截至当日近 N 日分布里的三分位(只用当时已知数据)
STATE_WINDOW_TD = 250
#: 参照窗至少多少天才分档(不足 ⇒ 档 = None · 读数如实标「样本不足」)
STATE_MIN_TD = 60
#: 「广度 / 趋势健康」:站上 MA20 占比 ≥ 近 250 日中位 ∧ 沪深 300 近 20 日涨跌 ≥ 此
HEALTHY_INDEX_20D_MIN = 0.0
#: 市值前 N 只算「大市值」(机构趋势打法的宇宙)
INST_TOP_N = 300
#: 最高板龙头打法:当日最高连板 ≥ 此才算(1~2 板的「最高板」不是龙头)· 预裁留席「最高板」同一条线(DEC-270 ④)
LEADER_MIN_BOARDS = 3
BIG_LOSS_BOARD_FRAC = 0.5
#: 「近 N 笔龙头已成熟结果」的 N(龙头 5 日结果在入场后第 5 个交易日收盘才成熟)
LEADER_RECENT_N = 5
#: 龙头接力快读数(DEC-270 ④ · 1~5 日 · 不当开关 · 预裁留席行逐票印)
LEADER_FAST_KEYS = (
    "昨龙头今日%",
    "昨龙头晋级",
    "昨高位今日%",
    "高位大面数",
    "最高板Δ5",
    "龙头近N笔已成熟%",
)

#: 状态读数(条件统计按它们分档)· 打法结果列
STATE_KEYS = ("站上MA20占比", "沪深300_20日", "成交额20/60", "昨停溢价20日均")
#: 「广度 / 趋势健康」作环境读数进条件表的那一行(档 = 是 / 否 · 2026-10-04 用户拍板保留 · 不当开关)
HEALTHY_KEY = "广度/趋势健康"
COND_KEYS = (*STATE_KEYS, HEALTHY_KEY)
#: 条件表「近期」列的窗口(交易日)· 龙头等打法的有效期以周 / 月计,全史均值会把它抹平(用户 2026-10-04)
RECENT_TD = 120
PLAYBOOKS = {
    "龙头5日": "最高板(≥3)龙头 次日开盘买 持 5 日",
    "首板5日": "首板 次日开盘买 持 5 日",
    "二板5日": "二板 次日开盘买 持 5 日",
    "机构20日": "市值前 300 创 60 日新高 次日开盘买 持 20 日",
}

_WARM_CAL_DAYS = 420  # 拉多少自然日的历史给窗口(250 交易日 + 60 日新高 + 余量)


def _db_name() -> str:
    """库名(A20 唯一读口)· 新旧混跑:进程里已载入的旧 `db_safety` 没有读口 ⇒ 生产库(生产进程本来就连它)."""
    from src.db import db_safety as _dbs

    reader = getattr(_dbs, "db_name_from_env", None)
    return reader() if reader else _dbs.PROD_DB_NAME


def _raw_conn() -> psycopg.Connection[Any]:
    dbname = _db_name()  # A20 · 库名唯一读口
    # ⚠️ DEC-132 Phase A 防呆 · 台账 #1181 ①(2026-11-12):直连之前过测试期守卫(pytest 期只许连本检出的测试库 · 生产运行时 inert)——
    #   原先只靠 conftest 强制环境变量;新旧混跑(进程里已载入没有守卫函数的旧 `db_safety`)⇒ 跳过(生产进程本来就连生产)
    from src.db import db_safety as _dbs

    guard = getattr(_dbs, "guard_not_prod_during_pytest", None)
    if guard is not None:
        guard(dbname)
    return psycopg.connect(
        host="127.0.0.1",
        port=5432,
        user="china_invest",
        password=get_secret("pg_password"),
        dbname=dbname,
    )


def _q(conn: psycopg.Connection[Any], sql: str, params: tuple = ()) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d.name for d in cur.description or []]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def _lim_pct(code: str) -> float:
    return (
        0.2
        if code.startswith(("30", "68"))
        else (0.3 if code.startswith(("8", "4", "92")) else 0.1)
    )


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def big_loss_line(code: str, name: str | None = None, on: Any = None) -> float | None:
    """这只票的大面线(小数 · 负值 = −半个板幅)· `on` = 那一天(ST 板幅按生效日期分段)· 板幅认不出 ⇒ None(纯函数)."""
    from src.db.ignition import board_limit_pct_from_code

    bp = board_limit_pct_from_code(str(code), str(name or ""), on)
    return None if bp is None else -bp * BIG_LOSS_BOARD_FRAC


def leader_fast_readings(
    lu_by: dict[Any, pd.DataFrame], ret1: pd.Series, alld: list[Any]
) -> dict[str, pd.Series]:
    """龙头接力快读数(DEC-270 ④ · 纯函数)· 每个交易日 b 看「昨日 a 的龙头 / 高位票今天怎么样」· 收盘可知.

    `lu_by` = {日: 当日涨停池(code, lt=连板数 · 可带 stock_name 认 ST 板幅)};`ret1` = (trade_date, code) → 复权日涨跌(小数);`alld` 升序交易日。
    龙头 = 当日最高连板 ≥ LEADER_MIN_BOARDS 的那几只;高位 = 当日连板 ≥ LEADER_MIN_BOARDS 的全部。
    晋级 = 昨龙头里有一只今天连板数更高(1.0)/ 都没有(0.0)。前一日无龙头 ⇒ 当日缺(不猜)。
    """
    yl: dict[Any, float] = {}
    ylp: dict[Any, float] = {}
    yh: dict[Any, float] = {}
    ybig: dict[Any, float] = {}
    for a, b in zip(alld[:-1], alld[1:], strict=False):
        fa = lu_by.get(a)
        if fa is None or fa.empty:
            continue
        lt_a = dict(zip(fa["code"], fa["lt"], strict=False))
        top = int(fa["lt"].max())
        if top < LEADER_MIN_BOARDS:
            continue
        leaders = [c for c, n in lt_a.items() if int(n) == top]
        r = ret1.reindex([(b, c) for c in leaders]).dropna()
        if len(r):
            yl[b] = float(r.mean() * 100)
        fb = lu_by.get(b)
        lt_b = dict(zip(fb["code"], fb["lt"], strict=False)) if fb is not None else {}
        ylp[b] = float(any(int(lt_b.get(c, 0)) > int(lt_a[c]) for c in leaders))
        high = [c for c, n in lt_a.items() if int(n) >= LEADER_MIN_BOARDS]
        rh = ret1.reindex([(b, c) for c in high]).dropna()
        if len(rh):
            yh[b] = float(rh.mean() * 100)
            names = (
                dict(zip(fa["code"], fa["stock_name"], strict=False))
                if "stock_name" in fa.columns
                else {}
            )
            big = 0
            for (_d, c), v in rh.items():
                line = big_loss_line(str(c), names.get(c), b)
                big += 1 if (line is not None and v <= line) else 0
            ybig[b] = float(big)
    return {
        "昨龙头今日%": pd.Series(yl, dtype=float).reindex(alld),
        "昨龙头晋级": pd.Series(ylp, dtype=float).reindex(alld),
        "昨高位今日%": pd.Series(yh, dtype=float).reindex(alld),
        "高位大面数": pd.Series(ybig, dtype=float).reindex(alld),
    }


def recent_matured_mean(
    outcome: pd.Series, d: Any, n: int = LEADER_RECENT_N, lag: int = 5
) -> tuple[float | None, int]:
    """截至 d 收盘已成熟的最近 n 笔结果均值(% · 纯函数)· 入场日 ≤ d 往前第 `lag` 个交易日才算成熟.

    `outcome` 的 index = 入场信号日(升序交易日);返 (均值% | None, 实际笔数)。
    """
    s = outcome.sort_index()
    idx = list(s.index)
    if d not in idx:
        return None, 0
    pos = idx.index(d) - lag
    if pos < 0:
        return None, 0
    v = s.iloc[: pos + 1].dropna().tail(n)
    return (round(float(v.mean()) * 100, 2) if len(v) else None), int(len(v))


def compute_frame(start: date, end: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """[start, end] 每个交易日的读数表 X 与打法结果表 Y(index = trade_date)· 只读."""
    warm = start - timedelta(days=_WARM_CAL_DAYS)
    fwd = end + timedelta(days=45)  # 结果要往后看 20 个交易日
    conn = _raw_conn()
    try:
        dq = _q(
            conn,
            "SELECT code, trade_date, open::float8 o, close::float8 c, adj_factor::float8 af, amount::float8 amt "
            "FROM daily_quotes WHERE trade_date BETWEEN %s AND %s",
            (warm, fwd),
        )
        mv = _q(
            conn,
            "SELECT code, trade_date, total_mv_yi::float8 mv FROM daily_basic_daily WHERE trade_date BETWEEN %s AND %s",
            (start, end),
        )
        bq = _q(
            conn,
            "SELECT code, trade_date, close::float8 c FROM benchmark_quotes "
            "WHERE code IN ('000300','932000') AND trade_date BETWEEN %s AND %s",
            (warm, fwd),
        )
        sw = _q(
            conn,
            "SELECT name, trade_date, close::float8 c FROM sw_industry_daily "
            "WHERE name IN ('电子','通信') AND trade_date BETWEEN %s AND %s",
            (warm, fwd),
        )
        ll = _q(
            conn,
            "SELECT code, trade_date, limit_status st, COALESCE(limit_times, 1)::int lt, stock_name FROM limit_list_daily "
            "WHERE limit_status IN ('U','D','Z') AND trade_date BETWEEN %s AND %s",
            (warm, fwd),
        )
        m = yaml.safe_load((ROOT / "config" / "etf_index_map.yaml").read_text(encoding="utf-8"))
        broad = sorted(
            {
                k
                for k, v in (m.get("manual") or {}).items()
                if isinstance(v, dict) and v.get("category") == "broad"
            }
        )
        ef = _q(
            conn,
            "SELECT fund_code, snapshot_date d, unit_nav::float8 nav, fund_scale_yuan::float8 sc FROM etf_fund_daily "
            "WHERE fund_code = ANY(%s) AND snapshot_date BETWEEN %s AND %s ORDER BY fund_code, snapshot_date",
            (broad, warm, end),
        )
        mg = _q(
            conn,
            "SELECT trade_date d, sum(rzye)::float8 rz FROM margin_summary_daily WHERE trade_date BETWEEN %s AND %s "
            # 2026-10-19:只认沪深两所都到的日子(T+1 早上深交所未到时半份余额会当成全市场 · 同 game_state 两融格)
            "GROUP BY 1 HAVING bool_or(exchange_id = 'SSE') AND bool_or(exchange_id = 'SZSE') ORDER BY 1",
            (warm, end),
        )
        iv = _q(
            conn,
            "SELECT trade_date d, pe_ttm::float8 pe FROM index_valuation_daily WHERE ts_code='000300.SH' "
            "AND trade_date BETWEEN %s AND %s ORDER BY 1",
            (warm, end),
        )
    finally:
        conn.close()

    dq["af"] = dq["af"].fillna(1.0)
    dq["oa"], dq["ca"] = dq["o"] * dq["af"], dq["c"] * dq["af"]
    dq = dq.sort_values(["code", "trade_date"])
    g = dq.groupby("code", sort=False)
    dq["ret1"] = dq["ca"] / g["ca"].shift(1) - 1
    dq["ma20"] = g["ca"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    dq["hi60"] = g["ca"].transform(lambda s: s.rolling(60, min_periods=60).max())
    dq["next_oa"] = g["oa"].shift(-1)
    dq["next_o"] = g["o"].shift(-1)
    dq["c5a"] = g["ca"].shift(-5)
    dq["c20a"] = g["ca"].shift(-20)
    dq["lim"] = dq["code"].map(_lim_pct)
    dq = dq.merge(mv, on=["code", "trade_date"], how="left")

    alld = sorted(dq["trade_date"].unique())
    days = [d for d in alld if start <= d <= end]
    by = dq.groupby("trade_date")
    feat = pd.DataFrame(index=pd.Index(alld, name="d"))

    amt = by["amt"].sum()
    feat["成交额_亿"] = amt / 1e8
    feat["成交额20/60"] = amt.rolling(20).mean() / amt.rolling(60).mean()
    feat["成交额1年分位"] = amt.rolling(250, min_periods=120).rank(pct=True)
    up = by.apply(lambda f: (f["ret1"] > 0).mean())
    feat["上涨占比"] = up
    feat["上涨占比5日均"] = up.rolling(5).mean()
    feat["站上MA20占比"] = by.apply(lambda f: (f["ca"] > f["ma20"]).mean())
    nh = by.apply(lambda f: (f["ca"] >= f["hi60"]).mean())
    feat["60日新高占比5日均"] = nh.rolling(5).mean()

    bqp = (
        bq.pivot(index="trade_date", columns="code", values="c").sort_index().reindex(alld).ffill()
    )
    swp = (
        sw.pivot_table(index="trade_date", columns="name", values="c")
        .sort_index()
        .reindex(alld)
        .ffill()
    )
    tech = (
        swp["电子"] / swp["电子"].dropna().iloc[0] + swp["通信"] / swp["通信"].dropna().iloc[0]
    ) / 2
    feat["沪深300_1日"] = bqp["000300"].pct_change()
    feat["沪深300_20日"] = bqp["000300"].pct_change(20)
    feat["沪深300距MA60"] = bqp["000300"] / bqp["000300"].rolling(60).mean() - 1
    feat["中证2000_20日"] = bqp["932000"].pct_change(20)
    feat["中证2000−沪深300_20日"] = feat["中证2000_20日"] - feat["沪深300_20日"]
    feat["科技−沪深300_20日"] = tech.pct_change(20) - feat["沪深300_20日"]

    # 赚钱效应(直接由涨停池 × 日 K 算 · 不依赖情绪表)
    lu = ll[ll["st"] == "U"]
    cnt = ll.groupby(["trade_date", "st"]).size().unstack(fill_value=0).reindex(alld, fill_value=0)
    feat["涨停家数"] = cnt.get("U", 0)
    feat["跌停家数"] = cnt.get("D", 0)
    zz = cnt.get("Z", 0)
    feat["炸板率"] = (zz / (feat["涨停家数"] + zz)).where((feat["涨停家数"] + zz) > 0)
    feat["最高板"] = lu.groupby("trade_date")["lt"].max().reindex(alld)
    # 🔴 DEC-312 · 环境档赚钱侧「≥4 板家数」(全市场高位梯队 · 取代单只「最高板 ≥7」)
    _h4 = lu[lu["lt"] >= 4].groupby("trade_date").size().reindex(alld)
    _lu_days = set(lu["trade_date"].unique())
    feat["≥4板家数"] = [  # 有涨停池那天没 ≥4 板 = 0(事实);那天整池缺 = 缺(不当 0)
        (float(v) if v == v else 0.0) if d in _lu_days else float("nan")
        for d, v in zip(alld, _h4.tolist(), strict=True)
    ]
    ret1 = dq.set_index(["trade_date", "code"])["ret1"]
    prem: dict[Any, float] = {}
    prom: dict[Any, float] = {}
    lu_by = dict(list(lu.groupby("trade_date")))
    for a, b in zip(alld[:-1], alld[1:], strict=False):
        fa = lu_by.get(a)
        if fa is None or fa.empty:
            continue
        r = ret1.reindex([(b, c) for c in fa["code"]]).dropna()
        if len(r):
            prem[b] = float(r.mean() * 100)
        firsts = set(fa.loc[fa["lt"] == 1, "code"])
        fb = lu_by.get(b)
        if firsts and fb is not None:
            prom[b] = len(firsts & set(fb.loc[fb["lt"] == 2, "code"])) / len(firsts)
    feat["昨停溢价"] = pd.Series(prem).reindex(alld)
    feat["1→2晋级率"] = pd.Series(prom).reindex(alld)
    # 龙头接力快读数(DEC-270 ④ · 昨日 → 今日 · 收盘可知 · 不当开关)
    for k, v in leader_fast_readings(lu_by, ret1, alld).items():
        feat[k] = v
    feat["最高板Δ5"] = feat["最高板"] - feat["最高板"].shift(5)
    for k in ("涨停家数", "炸板率", "昨停溢价", "最高板", "1→2晋级率"):
        feat[f"{k}20日均"] = feat[k].rolling(20, min_periods=10).mean()

    ef["sh"] = ef["sc"] / ef["nav"]
    ef["flow"] = ef.groupby("fund_code")["sh"].diff() * ef["nav"]
    # 🔴 2026-10-31:没有 ETF 行的日子是「缺」不是「净申购 0」(10-30 烧穿日 etf_fund_daily 无行,原 fillna(0) 把缺数印成 0 亿)
    flow = ef.groupby("d")["flow"].sum(min_count=1).reindex(alld)
    feat["宽基ETF净申购_亿"] = flow / 1e8
    feat["宽基ETF20日净申购_亿"] = flow.rolling(20, min_periods=15).sum() / 1e8
    rz = mg.set_index("d")["rz"].reindex(alld).ffill()
    feat["融资余额20日变化%"] = rz.pct_change(20) * 100
    pe = iv.set_index("d")["pe"].reindex(alld).ffill()
    feat["沪深300PE1年分位"] = pe.rolling(250, min_periods=120).rank(pct=True)
    for k in ("站上MA20占比", "昨停溢价20日均", "涨停家数20日均"):
        feat[f"{k}1年分位"] = feat[k].rolling(250, min_periods=120).rank(pct=True)

    # 打法结果(t+1 开盘进 · 一字 / 涨停开盘买不进的剔除)
    key = dq.set_index(["trade_date", "code"])
    outc = pd.DataFrame(index=pd.Index(days, name="d"))

    def _strat(pick: dict[Any, set[str]], hold_col: str, min_n: int) -> pd.Series:
        out: dict[Any, float] = {}
        for d, codes in pick.items():
            idx = [(d, c) for c in codes if (d, c) in key.index]
            if not idx:
                continue
            f = key.loc[idx]
            ok = (
                (f["next_o"] < f["c"] * (1 + f["lim"] - 0.002))
                & (f["next_oa"] > 0)
                & (f[hold_col] > 0)
            )
            f = f[ok]
            if len(f) >= min_n:
                out[d] = float((f[hold_col] / f["next_oa"] - 1).mean())
        return pd.Series(out).reindex(days)

    first = {d: set(f.loc[f["lt"] == 1, "code"]) for d, f in lu_by.items() if d in set(days)}
    second = {d: set(f.loc[f["lt"] == 2, "code"]) for d, f in lu_by.items() if d in set(days)}
    leader = {}
    for d, f in lu_by.items():
        if d in set(days) and len(f) and int(f["lt"].max()) >= LEADER_MIN_BOARDS:
            leader[d] = set(f.loc[f["lt"] == f["lt"].max(), "code"])
    inst = {}
    for d in days:
        if d not in key.index.get_level_values(0):
            continue
        f = key.loc[d]
        if f["mv"].isna().all():
            continue
        top = f.nlargest(INST_TOP_N, "mv")
        inst[d] = set(top.index[top["ca"] >= top["hi60"]])
    outc["龙头5日"] = _strat(leader, "c5a", 1)
    outc["首板5日"] = _strat(first, "c5a", 3)
    outc["二板5日"] = _strat(second, "c5a", 3)
    outc["机构20日"] = _strat(inst, "c20a", 3)
    return feat, outc


def state_labels(feat: pd.DataFrame) -> pd.DataFrame:
    """每个状态读数的当日档(低 / 中 / 高)· 参照 = 截至当日近 STATE_WINDOW_TD 日分布(point-in-time)."""
    labels_df = pd.DataFrame(index=feat.index)
    for k in STATE_KEYS:
        s = feat[k]
        lo = s.rolling(STATE_WINDOW_TD, min_periods=STATE_MIN_TD).quantile(1 / 3)
        hi = s.rolling(STATE_WINDOW_TD, min_periods=STATE_MIN_TD).quantile(2 / 3)
        lab = pd.Series(None, index=s.index, dtype=object)
        lab[s <= lo] = "低"
        lab[(s > lo) & (s < hi)] = "中"
        lab[s >= hi] = "高"
        lab[lo.isna() | s.isna()] = None
        labels_df[k] = lab
    med = feat["站上MA20占比"].rolling(STATE_WINDOW_TD, min_periods=STATE_MIN_TD).median()
    healthy = (
        (feat["站上MA20占比"] >= med) & (feat["沪深300_20日"] >= HEALTHY_INDEX_20D_MIN)
    ).where(med.notna() & feat["沪深300_20日"].notna())
    labels_df["breadth_trend_healthy"] = healthy
    labels_df[HEALTHY_KEY] = healthy.map(
        lambda v: None if pd.isna(v) else ("是" if bool(v) else "否")
    ).astype(object)
    return labels_df


def _cell(v: pd.Series) -> dict[str, Any]:
    return {
        "median_pct": round(float(v.median()) * 100, 2) if len(v) else None,
        "win_pct": round(float((v > 0).mean()) * 100, 0) if len(v) else None,
        "n": int(len(v)),
    }


def conditional_stats(
    labels: pd.DataFrame, outcomes: pd.DataFrame, d: Any, *, recent_td: int = RECENT_TD
) -> dict[str, Any]:
    """当日 d 所处各档下,各打法的中位 / 胜率 / n · 全史 + 近 `recent_td` 个交易日两组(只用 d 之前、结果已成熟的日子).

    「近期」= d 之前最近 `recent_td` 个有档位的交易日里同档的那些天(结果未成熟的自然是缺,不补)。
    """
    out: dict[str, Any] = {}
    hist = outcomes[outcomes.index < d]
    prior = labels.loc[labels.index < d].sort_index()
    recent_idx = set(prior.index[-recent_td:])
    for k in COND_KEYS:
        lab = labels.at[d, k] if (d in labels.index and k in labels.columns) else None
        if lab is None or (isinstance(lab, float) and math.isnan(lab)) or k not in prior:
            out[k] = {"label": None}
            continue
        same = prior[k] == lab
        same_days = same[same].index
        rows: dict[str, Any] = {}
        recent: dict[str, Any] = {}
        for p in PLAYBOOKS:
            v = (
                hist.loc[hist.index.isin(same_days), p].dropna()
                if p in hist
                else pd.Series(dtype=float)
            )
            rows[p] = _cell(v)
            recent[p] = _cell(v[v.index.isin(recent_idx)])
        out[k] = {"label": lab, "playbooks": rows, "recent": recent, "recent_td": recent_td}
    return out


_SQL_DEL = "DELETE FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s"
_SQL_INS = """
INSERT INTO intraday_analysis
    (date, task_id, category, scope, themes, stock_codes,
     data_layer, analysis_layer, meta_layer, confidence, data_freshness, source_type)
VALUES (%(d)s, %(t)s, 'summary', 'global', NULL, NULL,
        %(data)s, %(analysis)s, %(meta)s, NULL, 'L3_today', 'local_fetch')
"""


def _row_payload(
    feat: pd.DataFrame,
    outc: pd.DataFrame,
    labels_df: pd.DataFrame,
    d: Any,
    *,
    with_conditional: bool,
) -> tuple[dict, dict, dict]:
    readings = {k: _f(feat.at[d, k]) for k in feat.columns}
    analysis: dict[str, Any] = {
        "states": {k: (v if isinstance(v := labels_df.at[d, k], str) else None) for k in COND_KEYS},
        "breadth_trend_healthy": (
            bool(labels_df.at[d, "breadth_trend_healthy"])
            if pd.notna(labels_df.at[d, "breadth_trend_healthy"])
            else None
        ),
        "healthy_rule": f"站上MA20占比 ≥ 近 {STATE_WINDOW_TD} 日中位 ∧ 沪深300 近 20 日 ≥ {HEALTHY_INDEX_20D_MIN:.0%}",
    }
    if with_conditional:
        analysis["conditional"] = conditional_stats(labels_df, outc, d)
    meta = {
        "outcomes": {p: _f(outc.at[d, p]) if d in outc.index else None for p in PLAYBOOKS},
        "playbook_defs": PLAYBOOKS,
        "version": "DEC-270 ⑤ v2(快读数 + 健康行 + 近期列)",
    }
    return {"readings": readings}, analysis, meta


def _stored_history(before: Any) -> tuple[pd.DataFrame, pd.DataFrame]:
    """已落库各日的状态档与打法结果(< before)· 夜跑只重算近 30 日,历史从这里拼(不每晚全量重算)."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ON (date) date, analysis_layer, meta_layer FROM intraday_analysis "
            "WHERE task_id = %s AND date < %s ORDER BY date, id DESC",
            (TASK_ID, before),
        ).fetchall()
    lab: dict[Any, dict[str, Any]] = {}
    out: dict[Any, dict[str, Any]] = {}
    for r in rows:
        r = dict(r)
        al = r.get("analysis_layer") or {}
        st = dict(al.get("states") or {})
        h = al.get("breadth_trend_healthy")
        st.setdefault(HEALTHY_KEY, None if h is None else ("是" if h else "否"))
        lab[r["date"]] = st
        out[r["date"]] = ((r.get("meta_layer") or {}).get("outcomes")) or {}
    labels_df = pd.DataFrame.from_dict(lab, orient="index").reindex(columns=list(COND_KEYS))
    outc = (
        pd.DataFrame.from_dict(out, orient="index").reindex(columns=list(PLAYBOOKS)).astype(float)
    )
    return labels_df, outc


def run_market_panorama(
    end: date | None = None, *, recompute_days: int = 30, start: date | None = None
) -> dict[str, Any]:
    """重算 [end − recompute_days 个交易日, end](回填:传 start)· 最后一天附条件统计 · 删后插幂等.

    条件统计要全段历史:窗口内用新算的档 / 结果,窗口前用已落库的行(回填时窗口即全段)。
    """
    end = end or today_cn()
    st = start or (end - timedelta(days=int(recompute_days * 1.6) + 5))
    feat, outc = compute_frame(st, end)
    days = [d for d in outc.index if d >= st]
    if not days:
        return {"error": f"market_panorama · {st}~{end} 无交易日数据"}
    labels_df = state_labels(feat).reindex(feat.index)
    hist_labels, hist_outc = _stored_history(days[0])
    all_labels = pd.concat([hist_labels, labels_df.loc[days, list(COND_KEYS)]])
    all_outc = pd.concat([hist_outc, outc.loc[days, list(PLAYBOOKS)]])
    last = days[-1]
    lead_outc = all_outc["龙头5日"]
    written = 0
    with db_session() as conn:
        for d in days:
            data, analysis, meta = _row_payload(feat, outc, labels_df, d, with_conditional=False)
            m, m_n = recent_matured_mean(lead_outc, d)
            data["readings"]["龙头近5笔已成熟%"] = m
            data["readings"]["龙头近5笔已成熟n"] = m_n
            if d == last:
                analysis["conditional"] = conditional_stats(all_labels, all_outc, d)
            conn.execute(_SQL_DEL, {"d": d, "t": TASK_ID})
            conn.execute(
                _SQL_INS,
                {
                    "d": d,
                    "t": TASK_ID,
                    "data": json.dumps(data, ensure_ascii=False, default=str),
                    "analysis": json.dumps(analysis, ensure_ascii=False, default=str),
                    "meta": json.dumps(meta, ensure_ascii=False, default=str),
                },
            )
            written += 1
        # 🔴 DEC-283 R1 · 环境档机器锚(同一份读数表 · 同一信号函数 `env_gear.evaluate` · 夜里与盘中共用)
        #    写失败不拖垮全景页(全景页是 20:08 证据包的上游),但必须软失败可见(结果带 error)。
        env_rows_n = 0
        env_err = None
        env_rep: dict[str, Any] = {}
        try:
            from src.db.env_gear_store import build_daily_rows, write_daily_rows

            with conn.transaction():  # 保存点:锚写失败只回滚它自己,全景页照常提交
                env_rows_n = write_daily_rows(
                    conn,
                    build_daily_rows(feat, days, _loss_thresholds_by_day(conn, list(feat.index))),
                    report=env_rep,
                )
        except Exception as e:  # noqa: BLE001
            env_err = f"env_gear_daily 写入失败 · {type(e).__name__}: {e!s:.160}"
            logger.error(f"market_panorama · {env_err}")
        conn.commit()
        if env_rep.get("frozen_diff"):
            # 评审建议 4(12-03):服务日已开始的行没被这一次重算覆盖、而档位不同 ⇒ 看得见(服务版照旧 · 重算版在版本库)
            logger.warning(
                f"market_panorama · 环境档服务版没覆盖(服务日已开始)而这一次重算档位不同:{env_rep['frozen_diff']}"
            )
    res = {
        "trade_date": str(last),
        "rows_written": written,
        "history_rows": int(len(hist_labels)),
        "env_gear_rows": env_rows_n,
        "env_gear_frozen_n": env_rep.get("frozen"),
        "env_gear_frozen_diff": env_rep.get("frozen_diff") or None,
        "breadth_trend_healthy": bool(labels_df.at[last, "breadth_trend_healthy"])
        if pd.notna(labels_df.at[last, "breadth_trend_healthy"])
        else None,
    }
    if env_err:
        res["error"] = env_err
    logger.info(f"market_panorama · {res}")
    return res


# rule:meta.rolling_thresholds
def _loss_thresholds_by_day(conn: Any, idx: list[Any]) -> dict[Any, dict[str, Any]]:
    """派工单 E2 读方换滚动:读数表每一天(含暖窗)的亏钱闸门槛 = `rolling_thresholds.loss_threshold_entry`(收盘那一桶 ·
    读 calc_date < 那天的那一行 · 读不到 ⇒ 写死值并标出处)⇒ 交给 `env_gear_store.build_daily_rows`(判法不变只换门槛)."""
    from src.analytics.rolling_thresholds import CLOSE_BUCKET, loss_threshold_entry

    out: dict[Any, dict[str, Any]] = {}
    for d in idx:
        day = d.date() if isinstance(d, datetime) else d
        out[d] = loss_threshold_entry(conn, day, bucket=CLOSE_BUCKET)
    return out


def latest_panorama(as_of: date | None = None) -> dict[str, Any] | None:
    """≤ as_of 最近一行(读口 · 证据包 / 就绪包 / 预裁共用)."""
    with db_session() as conn:
        row = conn.execute(
            "SELECT date, data_layer, analysis_layer, meta_layer FROM intraday_analysis "
            "WHERE task_id = %s AND date <= COALESCE(%s, date) ORDER BY date DESC, id DESC LIMIT 1",
            (TASK_ID, as_of),
        ).fetchone()
    if not row:
        return None
    r = dict(row)
    return {
        "date": r["date"],
        "readings": (r.get("data_layer") or {}).get("readings") or {},
        "analysis": r.get("analysis_layer") or {},
        "meta": r.get("meta_layer") or {},
    }


@scheduled_job(
    trigger="cron",
    operation="market_panorama",
    trading_day_only=True,
    hour=20,
    minute=1,
    day_of_week="mon-fri",
)
def job_market_panorama() -> dict[str, Any]:
    """交易日 20:01 · 市场全景读数(六轴 + 状态档 + 各打法条件统计)+ 环境档机器锚(DEC-283)· 20:08 证据包读 · 次日就绪包读."""
    return run_market_panorama()


__all__ = [
    "BIG_LOSS_BOARD_FRAC",
    "big_loss_line",
    "COND_KEYS",
    "HEALTHY_INDEX_20D_MIN",
    "HEALTHY_KEY",
    "LEADER_FAST_KEYS",
    "LEADER_MIN_BOARDS",
    "PLAYBOOKS",
    "RECENT_TD",
    "STATE_KEYS",
    "TASK_ID",
    "compute_frame",
    "conditional_stats",
    "latest_panorama",
    "leader_fast_readings",
    "recent_matured_mean",
    "run_market_panorama",
    "state_labels",
]
