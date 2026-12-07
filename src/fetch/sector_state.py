"""v6 轮动雷达 · sector_state_daily(2026-08-27 · v6-construction 组A · 蓝图 §1-L1 ②)

同花顺行业(881 二级 + 884 三级)+ 概念(885 / 886)每日五态(inflow/outflow/quiet/ignite/narrowing)+ 连续天数 + 翻转标记,
翻转推汇总卡。表契约 = INTERFACES §2(migration 0163)。板块范围 = 当前目录 ∩ `ifind_boards.TI_SEGMENTS`
(`_radar_universe` · 与写方 `ifind_capflow` 求和同一真相;退出目录的旧名字不进雷达)。

## 复用不重造(提示词钦定)

- z 双榜(08-19 拍板,query_flow_accumulated 同构):20 日主力净额窗和,相对**自身**
  窗和历史分布 z 化;industry_flow_history / concept_flow_history(period='day' · DEC-230 D2 起 iFinD 成分净额求和)。
- limit_cpt_daily 天梯自带连续天数(概念侧 ignite 加强腿 · DEC-230 D4 起天梯就是同花顺概念聚合,与概念资金流同名);
- 涨停密度:「行业当日涨停数自我相对化」(P99=6,含零展开)· DEC-230 D4 起 `limit_list_daily.industry`
  = 同花顺二级行业名(与本表 90 个行业同名 · 此前 em 行业名只重合 47/123,当时因此判分母不可用);
- sector_spike 盘中兜底照旧(event_inbox,本 job 不碰)。

## 五态判据(z 阈值 2026-08-27 定标 · 🔴 方向条件 DEC-301 A4 · 2026-10-22 用户(略))

优先级 ignite > outflow > inflow > narrowing > quiet:
- ignite:匹配腿涨停数 ≥ 6(P99 · 价格事实)或 [z ≥ 1.45(P95)∧ 20 日净额 > 0 ∧ 当日横截面分位 ≥ `RADAR_FLOW_ZP_MIN`];
- outflow:z ≤ −0.95(P20 对称);
- inflow:z ≥ 0.95(P80)∧ 20 日净额 > 0 ∧ 当日横截面分位 ≥ `RADAR_FLOW_ZP_MIN`;
- narrowing(流出收窄):z ≥ 0.95 而 20 日净额 ≤ 0 —— 比自己历史流出得少,钱还在走;
- quiet:其余(含净额 > 0 但横截面分位不够 · 净额 / 分位缺)。
🔴 为什么加方向条件:z 只相对该板块**自身**历史、不剔市场项 ⇒ 全市场净流出时排出来的是「跌得最少」;名字却断言方向。
回放 10-14 ~ 10-21(6 个 eod 日):原 inflow 529 行 ⇒ 226 留 inflow · 302 改 narrowing · 1 改 quiet;原 ignite 201 行 ⇒ 171 留 · 30 改 narrowing。
当年「并进分类先走预注册」(DEC-204)在预注册 09-11 取消后没人推进 ⇒ 直接上线 + 判据五件(铁律 50)。

## partial-day 守卫(08-26 晚间链整批缺位实测)

当日行数 < 应到板块数(目录 ∩ 表里出现过的名字)× 0.9 或最新快照日 < as_of ⇒ partial 模式:
state 沿用前日、flipped=false、data_time_point='partial'——半天资金流判翻转 = 假翻转。
晨间读方注意:行标「数据时点=昨日 EOD」语义由 data_time_point + trade_date 表达。
"""

from __future__ import annotations

import contextlib
import json
from datetime import date
from typing import Any

from src.core.const_probe import probe_gate
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# 实验② 定标值(2026-08-27 · 历史分布 n=4860 行业窗/20785 概念窗 · 登 constant_registry)
RADAR_Z_INFLOW = 0.95  # P80
RADAR_Z_OUTFLOW = -0.95  # P20(对称)
RADAR_Z_IGNITE = 1.45  # P95(行业 1.450 / 概念 1.473,取同一组写明)
RADAR_IGNITE_LIMIT_COUNT = 6  # P99(行业-日含零展开)
RADAR_FUND_WIN_D = 20  # 资金窗(与红旗 swing_fund_leg 同口径)
RADAR_PARTIAL_MIN_COVERAGE = 0.9  # partial 守卫:当日行覆盖率下限
#: 🔴 DEC-301 A4(2026-10-22 · 判据五件登记 `radar.FLOW_ZP_MIN`):点火 / 流入要求当日 z 在同类板块横截面里的分位下限
#:   (横截面分位天然约掉打在所有板块上的市场项 · 0.8 = 同类前 20% · 与 inflow 的 P80 同档)
RADAR_FLOW_ZP_MIN = 0.8

_STATE_PRIORITY = ("ignite", "outflow", "inflow", "narrowing", "quiet")
#: 卡面 / 读口的中文名(名字跟判据一致 · DEC-301 A4)
STATE_CN = {
    "ignite": "点火",
    "inflow": "流入",
    "outflow": "流出",
    "narrowing": "流出收窄",
    "quiet": "安静",
}


#: 绝对窗和规模档的分位切点(**当日横截面现算,不硬写亿元数** —— 硬写会随行情漂)
_SCALE_TIER_CUTS: tuple[tuple[float, str], ...] = ((0.10, "micro"), (0.25, "small"), (0.75, "mid"))


def _pctile(sorted_vals: list[float], v: float) -> float:
    """v 在升序 sorted_vals 中的分位(0-1)· 空表返 0.5(不伪造极端)"""
    if not sorted_vals:
        return 0.5
    lo = 0
    for x in sorted_vals:
        if x < v:
            lo += 1
        else:
            break
    return round(lo / len(sorted_vals), 3)


def _scale_tier(sorted_abs: list[float], v: float) -> str:
    """|窗和| 在当日同类板块里的规模档 · micro/small/mid/large"""
    pct = _pctile(sorted_abs, v)
    for cut, name in _SCALE_TIER_CUTS:
        if pct < cut:
            return name
    return "large"


def _radar_universe(conn: Any, stype: str) -> set[str] | None:
    """雷达的「应到」板块名 = 当前板块目录里 `ifind_boards.TI_SEGMENTS` 段、该类、有成员的板块.

    🔴 **为什么覆盖率的分母不能再用「资金流表历史上出现过的全部名字」**(2026-09-17 切换夜现查):
    资金流重建按当时的目录把 tushare 遗留的 700 段(432 码 · 62 个重名)也求和写进了
    `industry_flow_history`(行业名 714 个);DEC-230 板块换源(`ifind_boards --blocks`)删掉这些段后,
    每日只写 881 / 884 段约 347 个 ⇒ 旧分母下覆盖率 ≈ 347 / 714 = 0.49 < 0.9 ⇒ **行业雷达每天被判
    partial、永久沿用前态不再翻转**,而且不报错。目录是写方(`ifind_capflow`)求和的同一个真相,
    读方用它当应到集合,目录一换两边同步换。读失败返 None ⇒ 调用方退回旧口径(宁可多判 partial)。
    """
    from src.fetch.ifind_boards import TI_SEGMENTS

    typ = "I" if stype == "industry" else "N"
    segs = [seg for seg, t in TI_SEGMENTS.items() if t == typ]
    try:
        with conn.transaction():
            rows = conn.execute(
                "SELECT DISTINCT i.name FROM ths_concept_index i"
                " WHERE right(i.ts_code, 3) = '.TI' AND i.type = %(typ)s"
                "   AND left(i.ts_code, 3) = ANY(%(segs)s)"
                "   AND EXISTS (SELECT 1 FROM ths_concept_member m WHERE m.concept_code = i.ts_code)",
                {"typ": typ, "segs": segs},
            ).fetchall()
    except Exception as e:  # noqa: BLE001 · 读不到目录不阻断雷达,退回旧分母
        logger.warning(
            f"sector_state · {stype} 目录读取失败 · 退回全史分母 · {type(e).__name__}: {e}"
        )
        return None
    names = {str(r["name"]) for r in rows}
    return names or None


def _summarize_z(
    rows: list[dict], hist_names: set[str], universe: set[str] | None
) -> tuple[dict[str, dict], date | None, float]:
    """纯函数:z 行 → (map, 最新快照日, 覆盖率).

    - `universe` 非空 ⇒ 只留目录里的板块;覆盖率分母 = 目录 ∩ 表里出现过的名字
      (有成员但从没写出过资金流的板块不拖分母;退出目录的旧名字不进雷达)
    - `universe` 为 None ⇒ 旧口径:全部板块、分母 = 表里出现过的全部名字
    """
    out: dict[str, dict] = {}
    latest: date | None = None
    for r in rows:
        name = r["sector"]
        if universe is not None and name not in universe:
            continue
        out[name] = {"z": r["z"], "win20_yi": r["w"], "snap": r["snapshot_date"]}
        if latest is None or (r["snapshot_date"] and r["snapshot_date"] > latest):
            latest = r["snapshot_date"]
    expected = hist_names & universe if universe is not None else hist_names
    n_total = len(expected) or 1
    on_latest = sum(1 for v in out.values() if v["snap"] == latest)
    return out, latest, on_latest / n_total


def _z_today(
    table: str, name_col: str, as_of: date, stype: str | None = None
) -> tuple[dict[str, dict], date | None, float]:
    """每板块当日 z(20 日窗和相对自身全历史窗和分布)。返回 (map, 最新快照日, 覆盖率)。

    🔴 2026-09-21:窗口锚在 `as_of`(`snapshot_date <= as_of`)—— 此前不带上界,回补历史日
    (如 09-17)时读到的是表里**最新**一天(09-18)的窗,两天的 z 逐位相同、翻转全记在前一天。
    夜间正常跑 as_of=今天时行为不变。守卫 `tests/integration/test_sector_state_z_anchor.py`。
    """
    sql = f"""
    WITH daily AS (
        SELECT {name_col} AS sector, snapshot_date, main_net_inflow_yi AS v
        FROM {table} WHERE period = 'day' AND snapshot_date <= %(as_of)s
    ), win AS (
        SELECT sector, snapshot_date,
               sum(v) OVER (PARTITION BY sector ORDER BY snapshot_date
                            ROWS BETWEEN {RADAR_FUND_WIN_D - 1} PRECEDING AND CURRENT ROW) w,
               row_number() OVER (PARTITION BY sector ORDER BY snapshot_date) rn
        FROM daily
    ), stats AS (
        SELECT sector, avg(w) mu, stddev_samp(w) sd, max(snapshot_date) last_d
        FROM win WHERE rn >= {RADAR_FUND_WIN_D} GROUP BY sector
    )
    SELECT w.sector, w.snapshot_date, w.w,
           CASE WHEN s.sd > 0 THEN (w.w - s.mu) / s.sd END AS z
    FROM win w JOIN stats s ON s.sector = w.sector AND s.last_d = w.snapshot_date
    WHERE w.rn >= {RADAR_FUND_WIN_D}
    """  # noqa: S608 · 内部常量表名列名
    with db_session() as conn:
        rows = [dict(r) for r in conn.execute(sql, {"as_of": as_of}).fetchall()]
        hist_names = {
            str(r["n"])
            for r in conn.execute(
                f"SELECT DISTINCT {name_col} AS n FROM {table} WHERE period='day'"  # noqa: S608
            ).fetchall()
        }
        universe = _radar_universe(conn, stype) if stype else None
    return _summarize_z(rows, hist_names, universe)


def _day_vendor(table: str, name_col: str, as_of: date) -> dict[str, str]:
    """当日板块行的写方(DEC-252):`{板块名: source_vendor}` —— 只返**非 iFinD** 的行(iFinD 是默认,不占字典).

    东财成分求和行(`dc_sum`)照常参与 z 与四态(板块级对账 ρ≥0.96 · 量级中位比 0.94~1.18),
    但 metrics 带 `flow_vendor` ⇒ 卡面 / 雷达格印「东财」,读方知道这一格当天是第二家的数。
    """
    sql = (
        f"SELECT {name_col} AS n, source_vendor AS v FROM {table} "  # noqa: S608 · 内部常量
        "WHERE period = 'day' AND snapshot_date = %(d)s AND source_vendor <> 'ifind'"
    )
    try:
        with db_session() as conn:
            return {str(r["n"]): str(r["v"]) for r in conn.execute(sql, {"d": as_of}).fetchall()}
    except Exception as e:  # noqa: BLE001 · 列未建(迁移前)⇒ 当作全 iFinD,不阻断雷达
        logger.warning(f"sector_state · 写方读取失败 · 按 iFinD · {type(e).__name__}: {e!s:.120}")
        return {}


def _limit_counts(as_of: date) -> dict[str, int]:
    """行业**当日**涨停数(U · `trade_date = as_of`)· `limit_list_daily.industry` = 同花顺二级行业名(DEC-230 D4)。

    🔴 2026-10-26 夜:原来取 `max(trade_date)`(全表最新一天),与 09-21 修过的 `_z_today` 同病没一起修 ——
    补算历史日(19:50 `fill_board_flow_dc` 补前一交易日 · 08:40 补洞 · 手动回补)会拿补算当天的涨停数判那一天的价格腿点火;
    现查 09-17 / 09-23 两个补算日只因这一项判错 3 个行业日(电网设备误判点火 · 汽车零部件 / 通用设备漏判)。
    当日无行 ⇒ {}(价格腿不成立 · 不拿别的日子凑)。守卫 `tests/integration/test_sector_state_z_anchor.py`。
    """
    with db_session() as conn:
        rows = conn.execute(
            "SELECT industry, count(*) c FROM limit_list_daily"
            " WHERE trade_date = %s AND limit_status = 'U' AND industry IS NOT NULL"
            " GROUP BY industry",
            (as_of,),
        ).fetchall()
    return {r["industry"]: r["c"] for r in rows}


def _ladder_days(as_of: date) -> dict[str, int]:
    """概念天梯连续天数(`limit_cpt_daily.days` · `trade_date = as_of` · 同花顺概念名 · DEC-230 D4 · 同上锚在 as_of)。"""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT name, max(days) days FROM limit_cpt_daily WHERE trade_date = %s GROUP BY name",
            (as_of,),
        ).fetchall()
    return {r["name"]: r["days"] for r in rows}


#: 行业当日涨停票按归属题材分组(DEC-307 题材 = 线 · 归属取当日主线页成员项的 `home_name` · 一票一源 DEC-306)
_SQL_LIMIT_UP_THEMES = """
WITH h AS (
    SELECT DISTINCT ON (e->>'code') e->>'code' AS code, e->>'home_name' AS home_name
      FROM market_mainline_daily m, jsonb_array_elements(m.hit_codes) e
     WHERE m.trade_date = %(d)s
     ORDER BY e->>'code', m.rank
)
SELECT l.industry, COALESCE(NULLIF(h.home_name, ''), '未入线') AS theme, count(*) AS n
  FROM limit_list_daily l LEFT JOIN h ON h.code = l.code
 WHERE l.trade_date = %(d)s AND l.limit_status = 'U' AND l.industry IS NOT NULL
 GROUP BY 1, 2
"""


def _limit_up_themes(as_of: date) -> dict[str, list[list[Any]]]:
    """行业 → [[题材名, 家数], …](家数降序 · 未归属的记「未入线」)· 读失败 ⇒ {}(只少这一句 · 不毁雷达).

    2026-10-26 夜用户(略):价格腿点火(匹配涨停 ≥6)是行业镜头,题材是线的镜头 —— 同一批涨停票。
    10-26「通用设备 点火」6 家里 4 家归机器人、1 家羊字辈、1 家未入线;不拆开读,会把机器人线当成一股新的行业资金。
    20:04 跑时用 20:02 主线页终版的归属(研判场裁定之后的重建不回写雷达)。
    """
    try:
        with db_session() as conn:
            rows = conn.execute(_SQL_LIMIT_UP_THEMES, {"d": as_of}).fetchall()
    except Exception as e:  # noqa: BLE001 · 拆分只是读数旁注
        logger.warning(f"sector_state · 涨停题材拆分读取失败 · {type(e).__name__}: {e!s:.120}")
        return {}
    out: dict[str, list[list[Any]]] = {}
    for r in rows:
        out.setdefault(str(r["industry"]), []).append([str(r["theme"]), int(r["n"])])
    for v in out.values():
        v.sort(key=lambda x: (x[0] == "未入线", -x[1], x[0]))
    return out


def price_leg_text(state: Any, metrics: dict[str, Any] | None) -> str:
    """价格腿点火一句(纯函数 · 雷达卡 / 就绪包 / 证据包方向页同一读口)· 不是价格腿点火 ⇒ 空串.

    「匹配涨停 6 家(价格腿 · 不看资金方向 · 其中 机器人 4 · “羊”字辈 1 · 未入线 1)」。
    """
    m = metrics or {}
    lim = m.get("limit_up_count")
    if state != "ignite" or not isinstance(lim, int) or lim < RADAR_IGNITE_LIMIT_COUNT:
        return ""
    th = m.get("limit_up_themes") or []
    parts = [f"{x[0]} {x[1]}" for x in th if isinstance(x, (list, tuple)) and len(x) == 2]
    tail = f" · 其中 {' · '.join(parts)}" if parts else ""
    return f"匹配涨停 {lim} 家(价格腿 · 不看资金方向{tail})"


def _breadth(as_of: date) -> dict[tuple[str, str], dict]:
    """板块 breadth 成员级聚合(蓝图改造件三之一 · 治 up/down_count 恒 NULL)。

    2026-08-27 订正:先前判「概念表无成员映射 ⇒ 归后续」**是没查就下的错前提**
    (铁律 43.3:「拿不到」多半是过期前提,真调即推翻)。真值 —— 同花顺成员表
    经 `ths_concept_index` 名映射与雷达板块名对得上:**行业 90/90(type='I')·
    概念 390/392**;采集侧修不通才是真阻塞(akshare `stock_fund_flow_industry`
    实测只返「公司家数」无涨跌家数,源头无此字段)。

    涨跌口径:`daily_quotes` 最近两条已有报价 close 对比(全市场 5,547 只覆盖),
    不用 individual_capital_flow_daily.change_pct(仅 ~550 只跟踪面)。

    🔴 **对比区间必须自报**(2026-08-27 施工当场实测):daily_quotes **整日缺 08-26**
    (trade_calendar 判其为交易日 = 那次「晚间链整批缺位」),⇒ 当日 breadth 实际比的是
    08-27 vs 08-25 的**两日累计**。静默跨日比 = 读者按「当日涨跌」解读 —— 正是
    「读不到会报错,读到旧的不会」那类失效(铁律 43.1)。故 detail 带 `from_date`/
    `to_date`/`spans_missing_days`,缺日时读方自己就能看见。

    🔴 **只进 metrics 不进 state 分类**:五态的方向条件用 20 日净额符号 + 横截面分位(DEC-301 A4);
    涨跌家数要并进分类走判据五件(铁律 50)+ 真数据回放新旧并排,不另设前置门。
    """
    with db_session() as conn:
        dates = conn.execute(
            "SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= %s"
            " ORDER BY trade_date DESC LIMIT 2",
            (as_of,),
        ).fetchall()
        if len(dates) < 2:
            logger.warning("breadth: daily_quotes 不足两日,本轮如实缺位")
            return {}
        to_d, from_d = dates[0]["trade_date"], dates[1]["trade_date"]
        # 区间内被跳过的交易日(缺数据日)——有则本次是多日累计,不是当日涨跌
        gap = conn.execute(
            "SELECT count(*) n FROM trade_calendar WHERE is_trading_day"
            " AND trade_date > %s AND trade_date < %s",
            (from_d, to_d),
        ).fetchone()
    missing_days = (gap["n"] if gap else 0) or 0
    span = {
        "from_date": str(from_d),
        "to_date": str(to_d),
        "spans_missing_days": missing_days,  # >0 = 多日累计口径,非当日
    }

    sql = """
    WITH chg AS (
        SELECT c.code,
               CASE WHEN p.close > 0 THEN (c.close - p.close) / p.close ELSE NULL END AS pct
        -- 🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3 · lane-L5 F-03):两日收盘比价
        --    必须前复权 —— 不复权时**每一只除权股都被记成一根大阴线**,直接压低它所在
        --    板块的涨跌面(全市场 60 天实测 55 个超板限日、50 个是跌 ⇒ 分红季的板块
        --    breadth 会被系统性带偏)。因子缺位 ⇒ pct 为 NULL ⇒ 上下两个 FILTER
        --    都不计它(如实缺位,不当成「平」也不当成「跌」)。
        FROM daily_quotes_qfq c JOIN daily_quotes_qfq p ON p.code = c.code
        WHERE c.trade_date = %(to_d)s AND p.trade_date = %(from_d)s
    ), sect AS (
        SELECT CASE WHEN i.type = 'I' THEN 'industry' ELSE 'concept' END AS stype,
               i.name AS sector, m.code
        FROM ths_concept_member m
        JOIN ths_concept_index i ON i.ts_code = m.concept_code
        -- 🔴 **本处刻意不加 `theme_class='industry'` 过滤**(2026-08-30 · 别当缺陷修):
        --   同批给 `t1_fast_lane` 与 `evidence_pack` 的题材归因加了该过滤(治假共振),
        --   但**雷达要的正是全部板块的资金与涨跌面** —— 「融资融券」「北京市」「高股息」
        --   在板块轮动里是有用的流动性/风格读数,滤掉等于自断一维。
        --   🔑 题材共振问「这两只票是不是同一件事」(池会造假共振);
        --      板块轮动问「钱在往哪块走」(池照样是真读数)。**同一张表,两个问题。**
        -- DEC-230 D3(2026-09-17):目录只剩 iFinD 维护的同花顺概念 N 与行业 I(tushare 时代的 TH 地域 / S 特色榜不再入表)
        WHERE i.type IN ('I', 'N')
    )
    SELECT s.stype, s.sector,
           count(*) FILTER (WHERE g.pct > 0) up_count,
           count(*) FILTER (WHERE g.pct < 0) down_count,
           count(g.pct) rated_members,
           count(*) member_count
    FROM sect s LEFT JOIN chg g ON g.code = s.code
    GROUP BY s.stype, s.sector
    """
    with db_session() as conn:
        rows = conn.execute(sql, {"to_d": to_d, "from_d": from_d}).fetchall()
    out: dict[tuple[str, str], dict] = {}
    for r in rows:
        rated = r["rated_members"] or 0
        out[(r["stype"], r["sector"])] = {
            "up_count": r["up_count"],
            "down_count": r["down_count"],
            "member_count": r["member_count"],
            "rated_members": rated,
            # 分母用真有报价的成员数(成员表含港美股/退市码 ⇒ 拿总成员当分母会系统性低估)
            "up_ratio": round(r["up_count"] / rated, 3) if rated else None,
            **span,
        }
    return out


def _prev_states(as_of: date) -> dict[tuple[str, str], dict]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ON (sector_type, sector_code) sector_type, sector_code,"
            " state, streak_days, trade_date FROM sector_state_daily"
            " WHERE trade_date < %s ORDER BY sector_type, sector_code, trade_date DESC",
            (as_of,),
        ).fetchall()
    return {(r["sector_type"], r["sector_code"]): dict(r) for r in rows}


# rule:radar.state_names_match_flow
def _classify(
    z: float | None,
    limit_c: int | None,
    net20: float | None = None,
    zp: float | None = None,
) -> str:
    """五态(纯函数 · DEC-301 A4):z 阈值管「比自己历史好多少」,20 日净额符号 + 当日横截面分位管「钱是不是真在进」.

    `net20` / `zp` 缺 ⇒ 方向判不了 ⇒ 不给点火 / 流入(落 narrowing 或 quiet · 不猜)。
    """
    # ISSUE-0817C 轨2:两条点火线各自「命没命中」(hit = 达到点火线)
    if z is not None:
        probe_gate(
            "radar.Z_THRESHOLDS", value=float(z), threshold=RADAR_Z_IGNITE, hit=z >= RADAR_Z_IGNITE
        )
    if limit_c is not None:
        probe_gate(
            "radar.IGNITE_LIMIT_COUNT",
            value=float(limit_c),
            threshold=float(RADAR_IGNITE_LIMIT_COUNT),
            hit=limit_c >= RADAR_IGNITE_LIMIT_COUNT,
        )
    flowing_in = net20 is not None and net20 > 0 and zp is not None and zp >= RADAR_FLOW_ZP_MIN
    if limit_c is not None and limit_c >= RADAR_IGNITE_LIMIT_COUNT:
        return "ignite"
    if z is not None and z >= RADAR_Z_IGNITE and flowing_in:
        return "ignite"
    if z is not None and z <= RADAR_Z_OUTFLOW:
        return "outflow"
    if z is not None and z >= RADAR_Z_INFLOW:
        if flowing_in:
            return "inflow"
        if net20 is not None and net20 <= 0:
            return "narrowing"
    return "quiet"


def run_sector_state(as_of: date | None = None, *, push_card: bool = True) -> dict[str, Any]:
    """`push_card=False`:补算历史日(DEC-252 板块兜底后重算前一交易日)不推翻转卡 —— 那是过去的事,推了是噪声."""
    as_of = as_of or today_cn()
    prev = _prev_states(as_of)
    limit_c = _limit_counts(as_of)
    limit_themes = _limit_up_themes(as_of)
    ladder = _ladder_days(as_of)
    breadth = _breadth(as_of)
    stats: dict[str, Any] = {"as_of": str(as_of)}
    flips: list[dict] = []

    for stype, table, name_col in (
        ("industry", "industry_flow_history", "sector_name"),
        ("concept", "concept_flow_history", "concept_name"),
    ):
        zmap, latest_snap, coverage = _z_today(table, name_col, as_of, stype)
        vendors = _day_vendor(table, name_col, as_of)
        partial = (
            latest_snap is None or latest_snap < as_of or coverage < RADAR_PARTIAL_MIN_COVERAGE
        )
        rows_out = []
        n_flip = 0
        # DEC-204 · 当日横截面分布(z 分位 = 便宜的 beta 中性化;|窗和| 分位 = 规模档)
        _zs = sorted(float(x["z"]) for x in zmap.values() if x["z"] is not None)
        _abs_w = sorted(
            abs(float(x["win20_yi"])) for x in zmap.values() if x["win20_yi"] is not None
        )
        for sector, v in zmap.items():
            key = (stype, sector)
            p = prev.get(key)
            z = float(v["z"]) if v["z"] is not None else None
            metrics: dict[str, Any] = {
                "z": round(z, 3) if z is not None else None,
                "win20_net_yi": float(v["win20_yi"]) if v["win20_yi"] is not None else None,
                "snap_date": str(v["snap"]),
            }
            if sector in vendors and str(v["snap"]) == str(as_of):
                metrics["flow_vendor"] = vendors[sector]  # DEC-252 · 当日是东财成分求和
            # ⭐ DEC-204 · 只报不判(见文件头两段) · 两格都可能是 None,None ≠ 0
            metrics["z_pctile_today"] = _pctile(_zs, z) if z is not None else None
            _w = metrics["win20_net_yi"]
            metrics["flow_scale_tier"] = _scale_tier(_abs_w, abs(_w)) if _w is not None else None
            if stype == "industry":
                metrics["limit_up_count"] = limit_c.get(sector)  # None = 名字口径未匹配(47/123)
                if (
                    limit_c.get(sector) or 0
                ) >= RADAR_IGNITE_LIMIT_COUNT and sector in limit_themes:
                    metrics["limit_up_themes"] = limit_themes[
                        sector
                    ]  # 价格腿点火的题材拆分(读数旁注)
            else:
                metrics["ladder_days"] = ladder.get(sector)  # None = 名字口径未匹配(75/213)
            # breadth 成员级聚合(治 up/down_count 恒 NULL)· 只出数不进 state 分类
            metrics["breadth"] = breadth.get(key)  # None = 成员映射未命中(行业 0/90 · 概念 2/392)
            if partial:
                # partial 守卫:沿用前态不判翻转(半天资金流判翻转 = 假翻转)
                state = p["state"] if p else "quiet"
                streak = (p["streak_days"] if p else 0) + 1 if p else 1
                flipped, prev_state = False, None
                metrics["partial_reason"] = {
                    "latest_snap": str(latest_snap),
                    "coverage": round(coverage, 3),
                }
            else:
                state = _classify(
                    z,
                    metrics.get("limit_up_count"),
                    metrics["win20_net_yi"],
                    metrics["z_pctile_today"],
                )
                if p and p["state"] == state:
                    streak, flipped, prev_state = p["streak_days"] + 1, False, None
                elif p:
                    streak, flipped, prev_state = 1, True, p["state"]
                    n_flip += 1
                    flips.append(
                        {
                            "type": stype,
                            "sector": sector,
                            "from": p["state"],
                            "to": state,
                            "z": metrics["z"],
                            # DEC-204 · 卡面必须带净额与规模档 —— 只给 z 会让「流出得比自己
                            # 历史少」被读成「资金在涌入」(实测 ignite 91 pct 净额为负)
                            "net_yi": metrics["win20_net_yi"],
                            "tier": metrics["flow_scale_tier"],
                            "zp": metrics["z_pctile_today"],
                            "vendor": metrics.get("flow_vendor"),
                            # 点火的价格腿(匹配涨停 ≥ RADAR_IGNITE_LIMIT_COUNT · 不看资金方向)卡面要印出来
                            "limit_up": metrics.get("limit_up_count"),
                            "limit_themes": metrics.get("limit_up_themes"),
                        }
                    )
                else:
                    streak, flipped, prev_state = 1, False, None  # 首日不算翻转
            rows_out.append(
                (
                    as_of,
                    stype,
                    sector,
                    sector,
                    state,
                    streak,
                    flipped,
                    prev_state,
                    json.dumps(metrics, ensure_ascii=False, default=str),
                    "partial" if partial else "eod",
                )
            )
        with db_session() as conn:
            cur = conn.cursor()
            cur.executemany(
                "INSERT INTO sector_state_daily"
                " (trade_date, sector_type, sector_code, sector_name, state, streak_days,"
                "  flipped, prev_state, metrics, data_time_point)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)"
                " ON CONFLICT (trade_date, sector_type, sector_code) DO UPDATE SET"
                " state=EXCLUDED.state, streak_days=EXCLUDED.streak_days,"
                " flipped=EXCLUDED.flipped, prev_state=EXCLUDED.prev_state,"
                " metrics=EXCLUDED.metrics, data_time_point=EXCLUDED.data_time_point,"
                " computed_at=now()",
                rows_out,
            )
        from collections import Counter

        dist = Counter(r[4] for r in rows_out)
        stats[stype] = {
            "rows": len(rows_out),
            "flips": n_flip,
            "partial": partial,
            "dc_sum_rows": sum(1 for x in vendors.values() if x == "dc_sum"),
            **dict(dist),
        }
        logger.info(f"sector_state {stype}: {stats[stype]}")

    if flips and push_card:
        _push_flip_card(as_of, flips)
        stats["card_pushed"] = len(flips)
    elif flips:
        stats["card_suppressed"] = len(flips)
    return stats


def _push_flip_card(as_of: date, flips: list[dict]) -> None:
    """翻转汇总一张卡(合并同类为汇总卡 = 载体收敛非静默,DEC-171 决议 7)。"""
    try:
        from src.feishu.cards import CardPayload
        from src.feishu.dispatch import send_card

        # DEC-301 A4:同花顺二级 / 三级同成员的行业(如「中药」与「中药III」)z 与净额完全相同 ⇒ 卡面只留一行、注明同值
        seen: dict[tuple[str, Any, Any, str], str] = {}
        dedup: list[dict] = []
        for f in flips:
            k = (f["type"], f.get("z"), f.get("net_yi"), f["to"])
            if f.get("z") is not None and k in seen:
                for g in dedup:
                    if g["sector"] == seen[k]:
                        g.setdefault("same_as", []).append(f["sector"])
                continue
            seen[k] = f["sector"]
            dedup.append(dict(f))
        flips_shown = dedup
        ignites = [f for f in flips_shown if f["to"] == "ignite"]
        outs = [f for f in flips_shown if f["to"] == "outflow"]
        others = [f for f in flips_shown if f["to"] not in ("ignite", "outflow")]
        lines = []
        # 🔴 **被截数必须印出来**(2026-09-03 · PLAN 9.10)· 原来每组只取前 20 条,
        #    多出来的**静静消失** ⇒ 卡面上「点火 20 个板块」和「点火 47 个板块只印了 20」
        #    长得一模一样,而这两件事在读的人那里意思完全不同。
        #    与 `_gate_waiver_lines` / `_silent_swallow_lines` 同一条纪律:
        #    **截断是载体收敛(合法),不印被截数是信息丢失(不合法)**(v7.1 铁律 3 / 红线 9)。
        _cap = 20
        for label, group in (("🔥 点火", ignites), ("🚪 出逃", outs), ("↔️ 其他", others)):
            if len(group) > _cap:
                lines.append(
                    f"{label} · 共 **{len(group)}** 个 · 下面只印前 {_cap} 条"
                    f"(**另 {len(group) - _cap} 条未印** · 全量见 `sector_state_daily`)"
                )
            for f in group[:_cap]:
                _n = f.get("net_yi")
                _net = f"{_n:+.1f}亿" if isinstance(_n, (int, float)) else "净额缺"
                _src = " · 当日=东财成分求和" if f.get("vendor") == "dc_sum" else ""
                _small = " · ⚠小盘 · 读数打折" if f.get("tier") in ("micro", "small") else ""
                _same = f"(同值:{' / '.join(f['same_as'])})" if f.get("same_as") else ""
                # 价格腿点火(匹配涨停 ≥6 · 不看资金方向)+ 题材拆分印出来:10-26 通用设备「点火」而 20 日净额 −66.1 亿、
                # z −0.256,卡面不印涨停数 ⇒ 读的人以为跟下面「点火 = 真净流入」那句矛盾;6 家里 4 家归机器人 ⇒ 是同一条线
                _pl = price_leg_text(
                    f["to"],
                    {"limit_up_count": f.get("limit_up"), "limit_up_themes": f.get("limit_themes")},
                )
                _price_leg = f" · {_pl}" if _pl else ""
                lines.append(
                    f"{label} · {f['sector']}{_same}({f['type']}):"
                    f"{STATE_CN.get(f['from'], f['from'])}→{STATE_CN.get(f['to'], f['to'])}{_price_leg} · "
                    f"20日净额 **{_net}** · 规模档 {f.get('tier') or '—'}{_small} · "
                    f"z={f['z']}(当日横截面分位 {f.get('zp')}){_src}"
                )
        payload = CardPayload(
            template="A",
            urgency="normal",
            title=f"📡 轮动雷达翻转 · {as_of} · {len(flips)} 板块"[:200],
            info_lines=lines,
            guidance=[
                "翻转 = 状态机变化,非执行指令;方向研判进当晚研判场",
                # 🔴 DEC-204 · 语义警告必须上卡面 —— 名字断言方向,判据只测「相对自身历史」
                f"🔴 **点火 = 匹配涨停 ≥{RADAR_IGNITE_LIMIT_COUNT} 家(价格腿 · 不看资金方向)"
                f"或 [z ≥{RADAR_Z_IGNITE} ∧ 20 日真净流入 ∧ 当日在同类板块里排前 {(1 - RADAR_FLOW_ZP_MIN):.0%}];"
                f"流入 = 20 日真净流入 ∧ 当日排前 {(1 - RADAR_FLOW_ZP_MIN):.0%}**(DEC-301 A4 · 2026-10-22 起);"
                "z 比自己历史好、钱却还在净流出的叫「流出收窄」—— 不是资金涌入。"
                "(此前名字只看 z 相对自身历史:10-21 inflow 116 个里 68 个 20 日净流出。)",
                "🔴 **规模档 micro/small 的 z 要打折看**:盘子小 ⇒ sd 小 ⇒ 轻微绝对变动就推出高 z。"
                "实测同日 ignite 里有 20 日窗和仅 **−0.40 亿** 的板块(转基因)。",
            ],
            project_action_block=(
                "EXISTING · 当晚 mainline_review 研判场自动消费 sector_state_daily 翻转行;"
                "盘中疑问走盘中作战台 ad-hoc 深究(升级权在人)"
            ),
        )
        send_card(payload)
    except Exception as e:  # noqa: BLE001 · 推卡失败不阻塞落库(卡是通知,表是真相)
        logger.warning(f"sector_state flip card push failed: {type(e).__name__}: {e}")


# ══ 雷达读口(DEC-218 D10 · 2026-09-04)· 唯一渲染函数,就绪包与证据包方向页共用 ═══════════
#
# 「复用 `readiness_packs_job` 里已有的雷达渲染函数,不另写一份」(D10 原文)—— 那个函数原来住在
# 就绪包模块里,证据包要用就得跨模块 import 一个下划线函数;搬到产它的模块这里,两个读方同一份。

_SQL_RADAR_LATEST = """
SELECT sector_type, sector_name, state, streak_days, flipped, prev_state, metrics, trade_date
FROM sector_state_daily
WHERE trade_date = (SELECT max(trade_date) FROM sector_state_daily
                    WHERE trade_date <= %(d)s AND data_time_point = 'eod')
  AND data_time_point = 'eod'
"""


def radar_rows(conn: Any, d: date, *, names: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """≤d 最近一份 EOD 雷达行 → `{sector_name: row}`(可按名过滤)· 表空 ⇒ {} · DB 错传播."""
    real = getattr(conn, "connection", conn)
    out: dict[str, dict[str, Any]] = {}
    want = set(names) if names else None
    # 🔴 2026-10-12(第 ① 场监控 · 庭日 10-11 实测):落后天数按**数据日**(≤d 最近交易日)量,不按 d 本身。
    #    原写 `(d - trade_date).days` ⇒ 周日 / 长假末夜 d 不是交易日,周五那份 eod 行就是最新的却被算成落后 2 天,
    #    方向页每个雷达格都印「⚠沿用10-09」⇒ 当夜庭据此把资金维度整体按缺位处理(终稿「包头 🔴 雷达 partial」——
    #    包里并没有那行横幅)。「沿用」本义只给「数据日只有 partial 行、退回更早 eod 行」那一种。
    data_day = d
    try:
        _dd = real.execute(
            "SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s",
            {"d": d},
        ).fetchone()
        _v = (_dd.get("d") if isinstance(_dd, dict) else _dd[0]) if _dd else None
        if isinstance(_v, date):
            data_day = _v
    except Exception as e:  # noqa: BLE001 · 读不到交易日历 ⇒ 按 d 量(宁可多标沿用,不可漏标)
        logger.warning(f"sector_state · 数据日探测失败,按 {d} 量落后天数 · {type(e).__name__}: {e}")
    for r in real.execute(_SQL_RADAR_LATEST, {"d": d}).fetchall():
        row = dict(r) if not isinstance(r, dict) else r
        nm = str(row.get("sector_name"))
        if want is not None and nm not in want:
            continue
        # 2026-09-18(用户拍板 B):SQL 只取 ≤d 最近一份 **eod** 行,partial 日返回的是更早那天的行 ——
        # 读方此前看不出「这一格是几天前的」。带上落后天数,`radar_cell` 印 `⚠沿用<日>`。
        _td = row.get("trade_date")
        row["asof_gap_days"] = (data_day - _td).days if isinstance(_td, date) else None
        out[nm] = row
    return out


def radar_cell(row: dict[str, Any] | None) -> str:
    """一格文案:`state×streak🔁(z分位·20d净额)` · 无行 ⇒ `未映射`(纯函数)."""
    if not row:
        return "未映射"
    m = row.get("metrics") or {}
    if isinstance(m, str):
        try:
            m = json.loads(m)
        except (TypeError, ValueError):
            m = {}
    s = f"{STATE_CN.get(str(row.get('state')), row.get('state'))}×{row.get('streak_days')}"
    if row.get("flipped"):
        s += f"🔁({STATE_CN.get(str(row.get('prev_state')), row.get('prev_state'))}→)"
    zp = m.get("z_pctile_today")
    win = m.get("win20_net_yi")
    bits = []
    if zp is not None:
        bits.append(f"z分位{float(zp):.2f}")
    if win is not None:
        bits.append(f"20d净{float(win):+.0f}亿")
    if m.get("flow_vendor") == "dc_sum":
        bits.append("东财")  # DEC-252 · 当日板块行是东财口径成分求和(iFinD 当日缺)
    _pl = price_leg_text(row.get("state"), m)
    if _pl:
        bits.append(_pl)
    if bits:
        s += "(" + "·".join(bits) + ")"
    gap = row.get("asof_gap_days")
    if isinstance(gap, int) and gap > 0:
        _td = row.get("trade_date")
        s += f"⚠沿用{_td.strftime('%m-%d') if isinstance(_td, date) else '?'}"
    return s


#: 就绪包雷达晨态列表最多印几行(超出印被截数)
RADAR_MORNING_CAP = 25


def render_radar_lines(conn: Any, d: date) -> list[str]:
    """雷达晨态列表(翻转 + ignite/inflow · ≤25 行)· 表空/无行如实 no_data(原 `_radar_morning`)."""
    try:
        real = getattr(conn, "connection", conn)
        rows = [
            dict(r) if not isinstance(r, dict) else r
            for r in real.execute(
                """
                SELECT sector_type, sector_name, state, streak_days, flipped, prev_state, metrics
                FROM sector_state_daily
                WHERE trade_date = (SELECT max(trade_date) FROM sector_state_daily
                                    WHERE trade_date < %(d)s AND data_time_point='eod')
                  AND data_time_point='eod' AND (flipped OR state IN ('ignite','inflow','narrowing'))
                """,
                {"d": d},
            ).fetchall()
        ]
    except Exception as e:  # noqa: BLE001 · 表不存在等 → no_data
        with contextlib.suppress(Exception):
            getattr(conn, "connection", conn).rollback()
        return [f"⚪ 雷达 no_data({type(e).__name__})"]
    if not rows:
        return ["⚪ 雷达 no_data(sector_state_daily 无昨日 eod 行——A 组件未产或首日)"]
    # 🔴 2026-10-26 夜:原 SQL「翻转在前 → 概念在前 → 按名」取前 25 行、不印被截数 —— 10-26 概念翻转 29 个就把
    #    全部行业行挤掉,两条价格腿点火(通用设备 · 汽车零部件 · 都是机器人线的行业镜头)明早就绪包一行都看不到。
    #    点火排最前、再翻转、再流入 / 收窄;截断印被截数(与翻转卡 PLAN 9.10 同一条纪律:截断合法,不印被截数不合法)。
    _rank = {"ignite": 0, "inflow": 1, "narrowing": 2}
    rows.sort(
        key=lambda r: (
            r["state"] != "ignite",
            not r["flipped"],
            _rank.get(str(r["state"]), 3),
            str(r["sector_type"]),
            str(r["sector_name"]),
        )
    )
    shown, rest = rows[:RADAR_MORNING_CAP], len(rows) - RADAR_MORNING_CAP
    out = []
    for r in shown:
        flip = f" 🔁翻转({r['prev_state']}→)" if r["flipped"] else ""
        _m = r.get("metrics")
        if isinstance(_m, str):
            try:
                _m = json.loads(_m)
            except (TypeError, ValueError):
                _m = None
        _pl = price_leg_text(r["state"], _m if isinstance(_m, dict) else None)
        out.append(
            f"- {r['sector_name']}[{r['sector_type']}] {STATE_CN.get(r['state'], r['state'])} ×{r['streak_days']}日{flip}"
            + (f" · {_pl}" if _pl else "")
        )
    if rest > 0:
        out.append(
            f"- …另 {rest} 条未印(共 {len(rows)} 条 · 全量 `query_sector_radar` / `sector_state_daily`)"
        )
    return out


@scheduled_job(
    trigger="cron",
    operation="sector_state_job",
    trading_day_only=True,
    hour=20,
    minute=4,
    day_of_week="mon-fri",
)
def job_sector_state() -> dict[str, Any]:
    """20:04 轮动雷达四态(chip 20:03 后 · 红旗 20:05 前 · 证据包 20:08 前)。

    🔴 2026-09-02 · PLAN 1.18 / DEC-210(L6 F-07)· **20:10 → 20:04**。
    原时刻排在证据包 build(20:08)**之后** ⇒ 包的雷达面每晚读到的是**昨天**的板块状态,
    要靠研判场之后的一次 refresh 才补上;研判场缺席那几晚就一直是昨日值。
    实证 09-01 db 日志:`job_end evidence_pack_build 22:08:22`(本地)早于
    `sector_state_job 22:10:08`。本 job 实测 8.7s,挪到 20:04 不挤占任何窗口 ——
    这是那一批「上游没落地下游照跑」里**唯一一处改排班就能治**的。
    (⚠️ 关账判据:09-03 起 `sector_state_daily.computed_at` < `evidence_pack_daily.created_at`。)

    cat=radar · scope=global · source_type=local_compute · 0-LLM
    消费方:研判场/裁决庭(经证据包或直读)/ 作战台就绪包(晨态=昨日 EOD)/ 翻转卡。
    """
    return run_sector_state()
