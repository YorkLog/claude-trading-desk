"""P3 三源合一 regime feed · 纯合成逻辑(DEC-091 · 2026-05-30)

模块定位:
- 本模块 = **可单测纯逻辑**(akshare 宏观解析 + 汇金代理 + 三源 blend)· 不依赖 intel_jobs。
- cron 编排(`job_regime_context_build`)+ breadth gather 在 intel_jobs(复用 regime_check 助手)·
  调本模块的 gather_macro_snapshot / compute_national_team_signal / blend_regime_sources。

三源(用户 2026-05-30 拍板:三源 · 两融延 P5):
1. breadth(战术·PG 真)· intel_jobs 侧复用 _compute_regime
2. four-box(战略·孤儿归宿)· akshare PMI/CPI/PPI → classify_regime · **best-effort + freshness/sanity 守卫**
3. 汇金 ETF(国家队·代理)· 沪深300 涨跌 vs 个股 breadth 护盘背离 → accumulate/neutral/distribute

⚠️ four-box 诚实降级(零号铁律 · 不 ship 可能喂错的 stale 宏观):
- akshare 宏观月度数据 + 发布滞后 · 超 MACRO_FRESHNESS_DAYS(100d)stale → macro=None(four-box dormant)
- pmi/cpi/ppi 任一缺 / sanity 越界 → macro=None · source_presence 标缺位(红线 9 不静默 + D8.5)
- 孤儿 classify_regime 接线达成"归宿" · 宏观数据新鲜即自动生效(P5 可补 PG 宏观 fetch 治本新鲜度)

⚠️ DEC-091 钦定(2026-05-30)· 触 DEC-085 哲学层(拍板-1)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-091-winrate-p3-regime-prepend-2026-05-30.md
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from src.core.logging import get_logger
from src.dec067_phase2.regime_classifier import MacroSnapshot, RegimeResult, classify_regime

logger = get_logger("fetch")

# 宏观超期阈值 · 月度数据 + 发布滞后(CPI/PPI 滞后 ~10-40d)· 100d 容忍约 3 月
MACRO_FRESHNESS_DAYS = 100

# sanity 边界(防列错位 / 单位错喂 classify_regime)
_PMI_RANGE = (30.0, 70.0)
_CPI_RANGE = (-20.0, 30.0)
_PPI_RANGE = (-20.0, 30.0)


# ============================================================
# 1 · 宏观(PG `china_macro_monthly` · DEC-230 起只读 PG)
# ============================================================


def _to_date(v: Any) -> _dt.date | None:
    """datetime.date / pandas Timestamp(有 year/month/day)→ date · 否则 None"""
    if isinstance(v, _dt.date) and not isinstance(v, _dt.datetime):
        return v
    if isinstance(v, _dt.datetime):
        return v.date()
    if hasattr(v, "year") and hasattr(v, "month") and hasattr(v, "day"):
        try:
            return _dt.date(int(v.year), int(v.month), int(v.day))
        except (TypeError, ValueError):
            return None
    return None


def _build_macro_result(
    today: _dt.date,
    pmi: tuple[float, _dt.date] | None,
    cpi: tuple[float, _dt.date] | None,
    ppi: tuple[float, _dt.date] | None,
) -> tuple[RegimeResult, dict[str, Any]] | None:
    """pmi/cpi/ppi = (value, period_date)|None → (RegimeResult, meta)|None

    守卫(零号铁律 · 不喂错):任一缺 / sanity 越界 / 最老源 >100d → None(four-box dormant)。
    ⚠️ DEC-117 抽出(2026-06-05)· 守卫 + classify 逻辑一字不动 · 重大变更需用户拍板。
    DEC-230(2026-09-17):akshare 宏观兜底删除,只剩 PG 一路(`gather_macro_snapshot_pg`)。
    """
    if pmi is None or cpi is None or ppi is None:
        logger.info(
            f"regime_context · four-box dormant · macro 缺(pmi={pmi is not None} "
            f"cpi={cpi is not None} ppi={ppi is not None})"
        )
        return None

    pmi_v, pmi_d = pmi
    cpi_v, cpi_d = cpi
    ppi_v, ppi_d = ppi

    # sanity 边界
    if not (_PMI_RANGE[0] <= pmi_v <= _PMI_RANGE[1]):
        logger.warning(f"regime_context · four-box dormant · PMI {pmi_v} 越界")
        return None
    if not (_CPI_RANGE[0] <= cpi_v <= _CPI_RANGE[1]):
        logger.warning(f"regime_context · four-box dormant · CPI {cpi_v} 越界")
        return None
    if not (_PPI_RANGE[0] <= ppi_v <= _PPI_RANGE[1]):
        logger.warning(f"regime_context · four-box dormant · PPI {ppi_v} 越界")
        return None

    # freshness 守卫 · 最老源
    oldest = min(pmi_d, cpi_d, ppi_d)
    age_days = (today - oldest).days
    if age_days > MACRO_FRESHNESS_DAYS:
        logger.info(
            f"regime_context · four-box dormant · 宏观最老源 {oldest} stale {age_days}d "
            f">{MACRO_FRESHNESS_DAYS}d(数据更新即自动生效)"
        )
        return None

    try:
        snap = MacroSnapshot(
            pmi=pmi_v,
            cpi_yoy=cpi_v,
            ppi_yoy=ppi_v,
            gdp_yoy=None,
            industrial_value_yoy=None,
            m2_yoy=None,
            bond_10y_yield=None,
            vix=None,
        )
        result = classify_regime(snap)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"regime_context · classify_regime failed · {type(e).__name__}: {e}")
        return None

    return result, {
        "pmi": pmi_v,
        "cpi_yoy": cpi_v,
        "ppi_yoy": ppi_v,
        "oldest_source_date": oldest.isoformat(),
        "age_days": age_days,
    }


def _read_macro_from_pg(today: _dt.date) -> dict[str, tuple[float, _dt.date]] | None:
    """从 china_macro_monthly 读最新 PMI/CPI_yoy/PPI_yoy(CPI / PPI = iFinD EDB · PMI = tushare 单源 · DEC-230 §8.2)

    返 {'pmi':(v,d), 'cpi':(v,d), 'ppi':(v,d)} 或 None(任一缺 / DB 错)· today 参数留作签名一致。
    ⚠️ 局部 import db_session:本模块定位「可单测纯逻辑」· PG 读隔离在此 + gather_macro_snapshot_pg。
    """
    from src.db.pool import db_session

    wanted = {"PMI": "pmi", "CPI_yoy": "cpi", "PPI_yoy": "ppi"}
    out: dict[str, tuple[float, _dt.date]] = {}
    try:
        with db_session() as conn:
            for indicator, key in wanted.items():
                with conn.execute(
                    "SELECT value, period_date, report_date FROM china_macro_monthly "
                    "WHERE indicator = %s ORDER BY report_date DESC LIMIT 1",
                    (indicator,),
                ) as cur:
                    row = cur.fetchone()
                if row is None or row["value"] is None:
                    return None
                period = row["period_date"] or row["report_date"]
                pd = _to_date(period)
                if pd is None:
                    return None
                out[key] = (float(row["value"]), pd)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"regime_context · PG macro read failed · {type(e).__name__}: {e!s:.120}")
        return None
    return out


def gather_macro_snapshot_pg(
    today: _dt.date, *, pg_values: dict[str, tuple[float, _dt.date]] | None = None
) -> tuple[RegimeResult, dict[str, Any]] | None:
    """PG 源 four-box(tushare 灌 china_macro_monthly · DEC-117 激活 · 治 akshare stale dormant)

    pg_values 可注入测试 · None → _read_macro_from_pg 真读 PG · 守卫 + classify 复用 _build_macro_result。
    cron 用法:gather_macro_snapshot_pg(rd)(DEC-230:唯一一路 · 宏观缺位 ⇒ four-box dormant,不去免费源补)。
    """
    vals = pg_values if pg_values is not None else _read_macro_from_pg(today)
    if vals is None:
        return None
    return _build_macro_result(today, vals.get("pmi"), vals.get("cpi"), vals.get("ppi"))


def _safe_macro(fn: Any) -> tuple[float, _dt.date] | None:
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"regime_context · macro fetch failed · {type(e).__name__}: {e!s:.120}")
        return None


# ============================================================
# 2 · 汇金 ETF / 国家队代理(沪深300 vs breadth 护盘背离)
# ============================================================


def compute_national_team_signal(
    index_ret_pct: float | None, breadth_up_pct: float | None
) -> tuple[str, str] | None:
    """国家队护盘代理 · 沪深300 涨跌 vs 个股 breadth 背离(诚实标 proxy · 非真持仓增持额)

    护盘签名(指数红 / 个股绿):指数涨但多数股跌 → 国家队托权重指数 = accumulate(政策底 risk-on)
    普跌无托底:指数跌 + 多数股跌 → distribute(无国家队介入)
    其余:neutral

    返 (signal, reason) 或 None(指数/breadth 数据缺)
    """
    if index_ret_pct is None or breadth_up_pct is None:
        return None
    if index_ret_pct > 0.3 and breadth_up_pct < 0.45:
        return (
            "accumulate",
            f"沪深300 +{index_ret_pct:.2f}% 但仅 {breadth_up_pct:.0%} 个股上涨 · "
            f"指数与广度背离(指数红 / 个股绿 · 代理读数不是真申赎)",
        )
    if index_ret_pct < -0.3 and breadth_up_pct < 0.40:
        return (
            "distribute",
            f"沪深300 {index_ret_pct:.2f}% + 仅 {breadth_up_pct:.0%} 个股上涨 · 普跌无托底",
        )
    return (
        "neutral",
        f"沪深300 {index_ret_pct:+.2f}% · {breadth_up_pct:.0%} 个股上涨 · 无明显护盘/出货背离",
    )


# ============================================================
# 2.5 · 两融 margin 信号(P3-3 接入 · 信息性 · DEC-124 底座 → 消费)
# ============================================================
# ⚠️ P3-3(历史负面自检 2026-06-24)· 接入【信息性】margin_signal(填 regime_context.margin_signal
#    + source_presence.margin)· 治 DEC-091 §6 承诺的 P5「两融 fetch 后接入」+ DEC-124 已建
#    margin_summary_daily 底座却 0 reader 的断层(grep regime_context_build 0 命中 margin 表)。
# ⚠️ 只做信息性接入:margin **不折进加权 composite_stance(blend terms)** · 不改核心 regime 数学。
#    把 margin 纳入加权合成 = 改核心决策信号 + 权重 DEC-091 未指定 + 数据仅 ~13 交易日未成熟 →
#    属黄层设计变更 · 留用户拍板 follow-up(见 SYSTEM_NOW §5 + 审计处置附录)· 本批不做。
_MARGIN_FRESHNESS_DAYS = 7  # 两融 EOD 19:40 灌 · regime 18:00 build → 最新通常 today-1 · 7d 容忍
_MARGIN_WINDOW = 6  # 取最近 N 个交易日(latest vs ~5 日前)算环比趋势
_MARGIN_CHG_THRESHOLD = 0.5  # 两融余额窗口环比 ±0.5% 才给方向 · 否则 None(不强行二分)


def _margin_signal_from_rows(rows: list[dict[str, Any]], today: _dt.date) -> dict[str, str] | None:
    """纯逻辑:rows=[{'trade_date','total'}...] DESC → 趋势信号(可单测 · 不碰 PG)。

    返 {'signal': 'risk_on'|'risk_off', 'reason': str} 或 None
    (数据不足 / stale / 变动不显著 → None · 诚实缺位 · DB CHECK 仅 risk_on/risk_off)。
    """
    if len(rows) < 2:
        return None
    latest_date = rows[0]["trade_date"]
    if (today - latest_date).days > _MARGIN_FRESHNESS_DAYS:
        return None  # stale · 诚实缺位(红线9 不静默 · 上游 reader 不喂旧数据)
    latest_total = float(rows[0]["total"])
    prior_total = float(rows[-1]["total"])
    if prior_total <= 0:
        return None
    chg_pct = (latest_total - prior_total) / prior_total * 100.0
    span = len(rows) - 1
    if chg_pct > _MARGIN_CHG_THRESHOLD:
        return {
            "signal": "risk_on",
            "reason": (
                f"[两融] SSE+SZSE 两融余额近 {span} 交易日 +{chg_pct:.2f}% "
                f"(杠杆资金加速流入 · 风险偏好上升 · 截至 {latest_date.isoformat()})"
            ),
        }
    if chg_pct < -_MARGIN_CHG_THRESHOLD:
        return {
            "signal": "risk_off",
            "reason": (
                f"[两融] SSE+SZSE 两融余额近 {span} 交易日 {chg_pct:.2f}% "
                f"(去杠杆 · 风险偏好下降 · 截至 {latest_date.isoformat()})"
            ),
        }
    return None  # 变动不显著 · 不强行二分(neutral 归 None)


def gather_margin_signal_pg(today: _dt.date) -> dict[str, str] | None:
    """两融余额趋势 → 信息性 risk_on/risk_off(P3-3 · 读 DEC-124 margin_summary_daily)。

    口径:SSE+SZSE 合计两融余额(rzrqye)最近窗口环比 · 纯趋势判定委托 _margin_signal_from_rows。
    ⚠️ 信息性:不参与加权 composite_stance · 仅填 regime_context.margin_signal 供 query_regime → LLM 读。
    ⚠️ 局部 import db_session:本模块定位「可单测纯逻辑」· PG 读隔离在此(同 _read_macro_from_pg)。
    """
    from src.db.pool import db_session

    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT trade_date, SUM(rzrqye) AS total FROM margin_summary_daily "
                "WHERE trade_date <= %s AND rzrqye IS NOT NULL "
                # 2026-10-19:只认沪深两所都到的日子(10-16 一度只到上交所 ⇒ 半份余额会被读成两融骤降 · 同 game_state 两融格)
                "GROUP BY trade_date HAVING bool_or(exchange_id = 'SSE') AND bool_or(exchange_id = 'SZSE') "
                "ORDER BY trade_date DESC LIMIT %s",
                (today, _MARGIN_WINDOW),
            ) as cur,
        ):
            rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"regime_context · PG margin read failed · {type(e).__name__}: {e!s:.120}")
        return None
    return _margin_signal_from_rows([dict(r) for r in rows], today)


def margin_source_present_pg(today: _dt.date) -> bool:
    """当日(容忍窗内)`margin_summary_daily` 有没有行 —— **源在不在场,与有没有方向无关**。

    🔴 `pending_work #385` 治本(2026-09-08):`source_presence['margin']` 原来写的是
    `margin is not None`,而 `margin` 是**信号**(risk_on / risk_off);
    `_margin_signal_from_rows` 在「**变动不显著**」时刻意返 None(不强行二分,这是对的)
    ⇒ 于是「两融变动小」被记成「**两融源缺位**」。

    实测(2026-09-08):`regime_context` 全史 69 天里 **27 天** `margin=false`,
    而 `margin_summary_daily` 2026-06-08 起一直有数 —— 典型的 09-04:该表当天**有 3 行**,
    而 `source_presence.margin='false'`、`margin_signal=NULL`。
    ⚠️ 登记原文写「恒 False」**不准**(42/69 天是 true);错的不是频率,是**语义**:
    「没变化」与「没数据」被混成同一个字段,而研判场 / 庭读背景时会把前者读成后者。

    ⇒ 两件事分两个字段答:**在场** = 本函数(有行就 true)· **方向** = `margin_signal`(可为 NULL)。
    """
    from src.db.pool import db_session

    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT max(trade_date) AS d FROM margin_summary_daily "
                "WHERE trade_date <= %s AND rzrqye IS NOT NULL",
                (today,),
            ) as cur,
        ):
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"regime_context · margin presence read failed · {type(e).__name__}: {e!s:.120}"
        )
        return False  # 读不出来就说读不出来 —— 不冒充在场
    d = (dict(row).get("d") if row else None) if row else None
    if d is None:
        return False
    # 与信号侧同一把新鲜度尺(_MARGIN_FRESHNESS_DAYS)· 陈旧 = 不算在场
    return (today - d).days <= _MARGIN_FRESHNESS_DAYS


# ============================================================
#: 🔴 全盘复盘 12-03 · A4 / M046:显示名改成它真量的东西(库里的列名 / 枚举值不改 · 读方多 · 只改显示层)·
#:   「国家队信号」量的是沪深300 涨跌与个股广度的背离 ⇒ 「指数与广度背离」;「攻防档」= 宏观象限换名 ⇒ 「宏观象限档」
DISPLAY_NAMES: dict[str, str] = {
    "national_team_signal": "指数与广度背离",
    "offensive_defensive": "宏观象限档",
}
DISPLAY_NOTE = "背景 · 不进打法表开关"


# 3 · 三源 blend(纯函数 · 核心攻防档合成)
# ============================================================

# 权重(汇金 = A 股最强 regime 信号 · breadth 噪声偏高 · macro 战略背景)
_W_NATIONAL_TEAM = 0.45
_W_BREADTH = 0.25
_W_MACRO = 0.30

_BREADTH_RISK = {"bull": 1.0, "sideways": 0.0, "bear": -1.0, "unknown": 0.0}
# accumulate=2.0(非 1.0)是有意非对称:汇金护盘背离 = A 股最强政策底信号(提案 $41-200B 级)·
# 比 distribute(-1.0)/breadth bull(1.0)权重更重 · 单 accumulate(weight 0.45)即足以推 risk_on。
# ⚠️ 勿"归一化成 {1,0,-1}" · 会抹掉 accumulate=强 risk_on 设计(code-review MEDIUM-2)。
_NT_RISK = {"accumulate": 2.0, "neutral": 0.0, "distribute": -1.0}


def blend_regime_sources(
    breadth: dict[str, Any] | None,
    macro_result: RegimeResult | None,
    national_team: dict[str, Any] | None,
    margin: dict[str, str] | None = None,
    margin_source_present: bool | None = None,
) -> dict[str, Any]:
    """三源加权 + margin 信息性 → insert_regime_context kwargs(不含 date)

    composite_stance(风险方向)= 加权 national_team(0.45)+ breadth(0.25)+ macro 增长轴(0.30)
    offensive_defensive(攻防档)= 宏观风格(Q1 攻 / Q2 均衡 / Q3Q4 守)叠加 stance
    composite_confidence = present 源信心均值 · 按缺位源数 D8.5 降级
    ⚠️ P3-3:margin 为【信息性】breakdown · 填 margin_signal + presence.margin · 但**不进加权 terms**
       (不改 composite_stance 核心数学 · 加权整合属黄层待拍板 · 见 gather_margin_signal_pg 注释)。
    """
    presence = {
        "breadth": breadth is not None,
        "macro": macro_result is not None,
        "national_team": national_team is not None,
        # 🔴 `#385` 治本(2026-09-08):**在场 ≠ 有方向**。
        #    原写 `margin is not None`,而 `margin` 是信号 —— 「变动不显著」时它刻意为 None
        #    ⇒ 「没变化」被标成「源缺位」,而研判场 / 庭读背景时会把前者读成后者。
        #    传入 `margin_source_present` 才是「当日有 `margin_summary_daily` 行」;
        #    ⚠️ 不传(None)时**回退旧行为**是刻意的:本函数是纯函数、有单测直调,
        #    强制必填会让那些用例炸,而回退值与它们的原语义一致。生产路径必传(见 intel_jobs)。
        "margin": (margin is not None) if margin_source_present is None else margin_source_present,
    }
    reasons: list[str] = []
    terms: list[tuple[float, float]] = []  # (risk_value, weight)

    if national_team is not None:
        terms.append((_NT_RISK.get(national_team["signal"], 0.0), _W_NATIONAL_TEAM))
        reasons.append(f"[指数与广度背离] {national_team['reason']}")
    if breadth is not None:
        terms.append((_BREADTH_RISK.get(breadth["regime"], 0.0), _W_BREADTH))
        reasons.append(f"[breadth战术] {breadth['regime']} · up_pct {breadth['up_pct']:.0%}")
    if macro_result is not None:
        terms.append((macro_result.growth_axis_score / 10.0, _W_MACRO))
        reasons.append(
            f"[four-box战略] {macro_result.current_regime} {macro_result.regime_label} · "
            f"增长轴 {macro_result.growth_axis_score:+d} · 通胀轴 {macro_result.inflation_axis_score:+d}"
        )
    if margin is not None:
        reasons.append(margin["reason"])  # P3-3 信息性(不进 terms · 不影响 composite_stance)

    missing = sum(1 for k in ("breadth", "macro", "national_team") if not presence[k])

    if not terms:
        reasons.append("加权三源全缺 · 中性兜底(D8.5 高度缺位)")
        return _assemble(
            "neutral",
            "balanced",
            1,
            breadth,
            macro_result,
            national_team,
            margin,
            presence,
            reasons,
        )

    total_w = sum(w for _, w in terms)
    risk = sum(v * w for v, w in terms) / total_w
    if risk > 0.33:
        stance = "risk_on"
    elif risk < -0.33:
        stance = "risk_off"
    else:
        stance = "neutral"

    # 攻防档 · 宏观风格(找十倍股力度)叠加风险方向
    style = 0
    if macro_result is not None:
        if macro_result.current_regime == "Q1":
            style = 1  # 理想·成长 → 攻
        elif macro_result.current_regime == "Q2":
            style = 0  # 过热·周期 → 均衡
        else:
            style = -1  # Q3 滞胀 / Q4 衰退 → 守
    stance_tilt = 1 if stance == "risk_on" else -1 if stance == "risk_off" else 0
    posture = style + stance_tilt
    if posture >= 1:
        offdef = "offensive"
    elif posture <= -1:
        offdef = "defensive"
    else:
        offdef = "balanced"

    # confidence · present 源信心均值 + D8.5 缺位降级
    confs: list[float] = []
    if national_team is not None:
        confs.append(7.0 if national_team["signal"] != "neutral" else 4.0)
    if breadth is not None:
        confs.append(float(breadth.get("confidence", 5)))
    if macro_result is not None:
        confs.append(float(macro_result.confidence))
    # confs 与 terms 同步填充(三个 `if not None` 块)· 上方 `if not terms` 已早返 →
    # 到这里 confs 必非空 · `else 1` 是防御兜底(code-review MEDIUM-1 · 不可达但留作不变式守护)
    base = round(sum(confs) / len(confs)) if confs else 1
    if missing >= 2:
        base = min(base, 3)
    elif missing == 1:
        base = max(1, base - 2)
    conf = max(1, min(10, base))
    reasons.append(
        f"合成 risk={risk:+.2f} → {stance} · 宏观象限档 {offdef}(背景 · 不进打法表开关)· 信心 {conf}/10(缺 {missing} 源)"
    )

    return _assemble(
        stance, offdef, conf, breadth, macro_result, national_team, margin, presence, reasons
    )


def _assemble(
    stance: str,
    offdef: str,
    conf: int,
    breadth: dict[str, Any] | None,
    macro_result: RegimeResult | None,
    national_team: dict[str, Any] | None,
    margin: dict[str, str] | None,
    presence: dict[str, bool],
    reasons: list[str],
) -> dict[str, Any]:
    return {
        "composite_stance": stance,
        "offensive_defensive": offdef,
        "composite_confidence": conf,
        "breadth_regime": breadth["regime"] if breadth is not None else None,
        "breadth_up_pct": breadth["up_pct"] if breadth is not None else None,
        "macro_quadrant": macro_result.current_regime if macro_result is not None else None,
        "macro_label": macro_result.regime_label if macro_result is not None else None,
        "macro_growth_score": macro_result.growth_axis_score if macro_result is not None else None,
        "macro_inflation_score": (
            macro_result.inflation_axis_score if macro_result is not None else None
        ),
        "national_team_signal": national_team["signal"] if national_team is not None else None,
        # P3-3 接入:信息性 margin 方向(DEC-124 底座 → 消费)· DB CHECK 仅 risk_on/risk_off/NULL
        "margin_signal": margin["signal"] if margin is not None else None,
        "source_presence": presence,
        "reasons": reasons,
    }


__all__ = [
    "MACRO_FRESHNESS_DAYS",
    "blend_regime_sources",
    "compute_national_team_signal",
    "gather_macro_snapshot_pg",
    "gather_margin_signal_pg",
]
