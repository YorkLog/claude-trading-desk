"""红旗门读判据 · **全部消费方的同一个判据**(v6-C 闸门 18 语义翻转 · 2026-08-27 · 🔴 DEC-341 2026-11-26 硬旗只留走不掉类)

## 🔴 DEC-341 现行口径(规则 `redflag.hard_no_bet` · 下面「语义」一节是 v6 旧口径的沿革,判据以本节为准)

| 一面旗 | 归哪一类 | 四态 `hit` / `clear` / `missing` / `not_applicable` |
|---|---|---|
| `st_delist` 退市 / ST 类 | **硬旗**(走不掉 · 命中不可买 · 推翻协议碰不到)| 🔴 **按当前简称现判**(`stocks.name` · `board_rules.is_risk_warning_name`):带标记 ⇒ hit · 不带 ⇒ clear;简称读不到才看批里那一行(flag ⇒ hit · pass ⇒ clear · 没行 / no_data / 批次缺 ⇒ missing)。另:`goodwill` 行 `basis=insolvent`(净资产 ≤0 · 退市风险警示的触发条件)归这一面 ⇒ hit |
| `investigation` 立案 | **硬旗** | `audit_opinion` 行带立案腿(`detail.filing_leg`)∨ 硬事实表未过期的 `investigation` 行 ⇒ hit · 审计行在且两样都没有 ⇒ clear · 审计行缺且硬事实表没有 ⇒ missing |
| `audit_opinion` 审计意见 | 「无法表示 / 否定」(`detail.audit_opinion_tier='hard'` · ST 代理 `proxy_hit`)= **硬旗**;其余非标(保留 · 强调事项 · 认不出)= **必答读数** | flag 硬档 ⇒ hit · flag 其余非标 ⇒ 必答 · pass / 只因立案腿亮 ⇒ clear · no_data / 批次缺 ⇒ missing |
| `pledge` 质押 · `goodwill` 商誉 | **必答读数**(不拦 · 买入带一句怎么看) | flag(不论原 severity)⇒ 必答 · no_data ⇒ 缺维如实标 |
| 其余旗 | advisory 照旧(上桌必答 · 放行带标注)· informational / swing_gate 不进买入闸 | — |

- **为什么退市 / ST 那一面不读批里的行**(三天真数据重放第 5 条 · 002872 11-24 摘帽复牌当天照拦):批是前一晚 20:05 按当时的简称算的,
  摘帽 / 戴帽在复牌当天才改名 ⇒ 批里那一行在这两种日子正好是反的(摘帽当天还拦 · **戴帽当天不拦**)。名字就是状态本身,
  所以读口另取当前简称(开盘前 `refresh_stock_names_preopen` 再刷一拍 · 收盘后 17:30 那拍照旧),判据拿它现判;
  只对「今天」的读生效(`today` 早于今天 = 回看 / 重放 ⇒ 照批里那一行 · 不拿今天的名字判过去)。
  分不开的:数据商开盘前还没换成新简称 ⇒ 那天上午照旧状态判,17:30 那拍之后才对(如实 · 不另加兜底)。
- **ETF**(`board_rules.is_etf_code` / 三只恐慌宽基):五面旗一律 `not_applicable`(不算缺 · 批次过期 / 整表空也不拦)。
- **缺数据 = 必答**(不是终点):硬旗处在 `missing` ⇒ 买入带 `flag_answers=[{flag_id, answer, source}]`(写口闸门 18 核),答 `clear` 带出处 ⇒ 过;
  答 `hit` ⇒ 照拦;没答 ⇒ 拒并点名。必答读数 ⇒ `flag_answers=[{flag_id, note}]` 一句怎么看。判据(哪面旗什么态)全在 `redflag_verdict`,
  作答的核在写口(`record_decision._gate_redflag_bet_gate`)。稳定 code 不变(读方照旧按 code 渲染):硬旗命中 `hard_flag` ·
  硬旗行级缺 `hard_no_data` · 批次级缺 `no_daily_data` / `data_stale` / `no_rows_for_code`;必答读数并进 `advisory_hits`(读方照印「须答」)。

⚠️ v6 拍板钦定(2026-08-27 · 00-PLAN §0 #3/#5 + AUDIT §2)· 重大变更需用户当场拍板
读法契约权威源 = `docs/audits/v6-construction/INTERFACES.md` §2 [A] 登记段。

## 语义(闸门 18 翻转:「无档案不得下注」→「机械红旗不得下注」)

任何票任何时刻都是「已筛」态(redflag_daily 每日全市场),不存在排队;
机械门只排雷不判贵贱(估值高低/拥挤归裁决庭判断项)。判定(INTERFACES §2 契约):

- `severity='hard'` ∧ `state='flag'`     ⇒ 不可下注(四种客观雷:ST/立案审计/质押爆/商誉;几何矛盾 `rr_geometry` 随 DEC-218 D7 降 informational)
- `severity='hard'` ∧ `state='no_data'`  ⇒ 不可下注(三态铁规:no_data 折叠成 pass = RM2 自我复刻)
- `state='uncomputable'`(仅 rr_geometry)⇒ **不拦**(缺三价独立态 ≠ no_data · 全市场 5.5k 票
  平时无目标/止损价 · 闸内由 `_compute_rr_advisory` 用提交三价现算兜底)
- `severity='advisory'` ∧ `state='flag'` ⇒ 放行带标注(上桌必答 · 庭可举证推翻 ·
  **推翻必附反证入账** = 拍板 #12,与反向证据门对称)
- `severity='advisory'` ∧ `state='no_data'` ⇒ 放行 + 如实标缺维
- `severity ∈ ('informational','swing_gate')` ⇒ 不进买入闸(swing_gate 由 swing 轨资格逻辑读)
- **排序禁读旗扣分**(DEC-198 排序只读 RR;advisory 进 F0 排序扣分 = hard 软形态,违契约)

## 为什么必须是同一个函数(继承 `dossier_layers.bet_ready` 的防回归设计 · ISSUE-0815X)

消费方 ≥3:闸门 18(record_decision)/ 哨兵 provisional 激活核(trade_plan_tools)/
F0 渲染红旗列(evidence_pack_render)/ size_hint core 轨资格(#120)。
各写一遍「hard flag 或 no_data 拦」= 同一概念 N 份实现 —— 提名一只闸随后硬拒的票,
且看不出是提名错还是闸错。判据返 **稳定 code 不返散文**(调用方按 code 渲染各自文案)。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from src.core.board_rules import BETA_REBOUND_ETFS, is_etf_code, is_risk_warning_name
from src.core.logging import get_logger

logger = get_logger("db")

# uncomputable 仅 rr_geometry 合法(INTERFACES §2 DDL CHECK 同源 · 此处防御性复述)
RR_GEOMETRY_FLAG_ID = "rr_geometry"
#: 🔴 DEC-341 · 硬旗(走不掉类)· 命中不可买入 · 缺数据 ⇒ 必答(`flag_answers` 带 answer + source)
HARD_FLAGS: tuple[str, ...] = ("st_delist", "investigation", "audit_opinion")
#: 🔴 DEC-341 · 必答读数(命中 ⇒ 买入带一句怎么看 · 不拦)· audit_opinion 只有「无法表示 / 否定」之外的非标进这里
MUST_ANSWER_FLAGS: tuple[str, ...] = ("audit_opinion", "pledge", "goodwill")
#: 作答里认的 flag_id 闭集(硬旗 ∪ 必答读数)
ANSWER_FLAG_IDS: tuple[str, ...] = (
    "st_delist",
    "investigation",
    "audit_opinion",
    "pledge",
    "goodwill",
)
#: 每面旗四态
FLAG_STATES: tuple[str, ...] = ("hit", "clear", "missing", "not_applicable")
#: 立案在硬事实表里的类名(`hard_facts.FACT_KINDS` 里现有的那一个)
INVESTIGATION_FACT_KIND = "investigation"
#: 商誉旗里「净资产 ≤0」那一支的依据名(`redflag_daily` 商誉旗写的 `detail.basis`)· 归退市 / ST 那一面硬拦
INSOLVENT_BASIS = "insolvent"
#: 退市 / ST 那一面按当前简称现判时写进明细的依据名
ST_BASIS_CURRENT_NAME = "current_name"


@dataclass(frozen=True)
class RedflagReadout:
    """`read_redflags` 的返回 · 一次读全该票旗行 + 表级时效状态."""

    status: str
    """'ok' / 'empty_table'(红旗门无任何数据)/ 'stale'(最新批早于上一交易日)/
    'no_rows'(表有当日批但该票零行 = hard 缺判)"""
    as_of: date | None = None
    rows: list[dict[str, Any]] = field(default_factory=list)
    """[{flag_id, state, severity, detail}] · 仅 status='ok' 时非空"""
    code: str | None = None
    """🔴 DEC-341 · 这是哪只票(判 ETF 不适用 · 旧调用方不给 = 按个股判)"""
    investigation_facts: list[dict[str, Any]] = field(default_factory=list)
    """🔴 DEC-341 · 硬事实表里这只票截至今天未过期的立案行(`hard_facts.fact_kind='investigation'` · 立案腿没进红旗批时也认)"""
    current_name: str | None = None
    """🔴 DEC-341 · 这只票此刻的简称(`stocks.name`)· 退市 / ST 那一面拿它现判;None = 读不到 / 回看过去的日子 ⇒ 照批里那一行"""
    investigation_unread: bool = False
    """硬事实表的立案行这次**读失败**(不是没有)⇒ 立案那一面没命中时记 missing(必答),不当 clear"""
    name_unread: bool = False
    """当前简称这次**读失败**(不是回看 · 不是表里没有)⇒ 批里那一行说干净也记 missing(戴帽当天批里正是干净的)"""


# rule:etf.wide_line_leg
# rule:etf.beta_rebound
def _no_rows_readout(code: str, latest: date) -> RedflagReadout:
    """批内无行 ⇒ hard 缺判;恐慌腿三只宽基 ETF 例外:红旗批只算个股,四种客观雷(ST / 立案 / 质押 / 商誉)对它们不存在.

    # rule:etf.beta_rebound · 11-01 夜恐慌格成立,512100 被闸门 18 按「无行 = 缺判」拒,恐慌腿首夜落不了单(#1081)。
    🔴 2026-11-09 宽线 ETF 腿(整链设计稿 §1.12 · 同 #1081 修法):四种客观雷对**任何场内 ETF** 都不存在 ⇒ 全部 ETF 无行不当缺判
    (规则待登记(P4):宽线 ETF 腿 · 执行点本函数)。
    批次过期 / 整表空照样按原判(那是排雷链没跑,不是这只票的事)。
    """
    if is_etf(code):
        return RedflagReadout(status="ok", as_of=latest, rows=[], code=str(code))
    return RedflagReadout(status="no_rows", as_of=latest, code=str(code))


def is_etf(code: Any) -> bool:
    """场内 ETF(三只恐慌宽基 ∪ `board_rules.is_etf_code`)⇒ 五面旗不适用."""
    return str(code or "") in BETA_REBOUND_ETFS or bool(is_etf_code(str(code or "")))


# rule:redflag.hard_no_bet
def _investigation_rows(
    conn: Any, codes: list[str], today: date
) -> dict[str, list[dict[str, Any]]] | None:
    """硬事实表里截至今天未过期的立案行(可见性同 `hard_facts.latest_facts`)· **读失败 ⇒ None**(与「没有」分开:
    调用方把立案那一面记成缺数据必答 —— 当天新披露、只在硬事实表里的立案不能因为一次读库抖动被当成干净 · 整体评审甲第 2 条)."""
    if not codes:
        return {}
    try:
        from src.db.hard_facts import _asof_pair  # noqa: PLC2701 · 与 latest_facts 同一个可见性截点

        day, ts = _asof_pair(today)
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "SELECT id, code, event_date, title FROM hard_facts WHERE code = ANY(%s) AND fact_kind = %s "
                "AND (valid_until IS NULL OR valid_until >= %s) "
                "AND (announced_at <= %s OR (announced_at IS NULL AND event_date <= %s))",
                (list(codes), INVESTIGATION_FACT_KIND, day, ts, day),
            )
            raw = cur.fetchall()
    except Exception as e:  # noqa: BLE001 · 立案的第二路读不到 ⇒ None(调用方记缺数据必答 · 如实 warning)
        logger.warning(f"redflag_gate · 硬事实表立案行读不到 · {type(e).__name__}: {e!s:.80}")
        return None
    out: dict[str, list[dict[str, Any]]] = {}
    for r in raw:
        d = (
            dict(r)
            if isinstance(r, dict)
            else {"id": r[0], "code": r[1], "event_date": r[2], "title": r[3]}
        )
        out.setdefault(str(d["code"]), []).append(d)
    return out


# rule:redflag.hard_no_bet
def _current_names(conn: Any, codes: list[str], today: date) -> dict[str, str] | None:
    """这些票此刻的简称(`stocks.name`)· 只在读「今天」时取(回看过去的日子不拿今天的名字判 ⇒ {})· **读失败 ⇒ None**
    (调用方:批里说干净的也记缺数据必答 —— 戴帽当天批里正是干净的)."""
    if not codes:
        return {}
    try:
        from src.core.time_utils import today_cn

        if today < today_cn():
            return {}
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (list(codes),))
            raw = cur.fetchall()
    except Exception as e:  # noqa: BLE001 · 简称读不到 ⇒ None(调用方记缺数据必答 · 如实 warning)
        logger.warning(f"redflag_gate · 当前简称读不到 · {type(e).__name__}: {e!s:.80}")
        return None
    out: dict[str, str] = {}
    for r in raw:
        c, n = (r["code"], r["name"]) if isinstance(r, dict) else (r[0], r[1])
        if c and n:
            out[str(c)] = str(n)
    return out


def read_redflags(conn: Any, code: str, *, today: date) -> RedflagReadout:
    """读该票最新批红旗行(全部消费方的唯一取数口 · 可被测试 patch).

    时效判定(ISSUE-0824A 机械治):
    最新 as_of < previous_trading_day(today) ⇒ stale(拿旧旗装新 = data_as_of 三态铁规反面)。
    trade_calendar 查不到 today(节假日/表缺行)⇒ 不做 stale 判(放过,由 as_of 如实带出)。
    """
    # conn-or-cursor 归一(渲染链把 cursor 当 conn 转手是既有形态 · Cursor.connection 回指)
    conn = getattr(conn, "connection", conn)
    etf = is_etf(code)
    inv_map = {} if etf else _investigation_rows(conn, [str(code)], today)
    ro = _read_one(conn, code, today)
    names = {} if etf else _current_names(conn, [str(code)], today)
    return RedflagReadout(
        status=ro.status,
        as_of=ro.as_of,
        rows=ro.rows,
        code=str(code),
        investigation_facts=(inv_map or {}).get(str(code), []),
        current_name=(names or {}).get(str(code)),
        investigation_unread=inv_map is None,
        name_unread=names is None,
    )


def _read_one(conn: Any, code: str, today: date) -> RedflagReadout:
    with conn.cursor() as cur:
        # 🔴 2026-10-13 · 取「不晚于 today」的最新批(point-in-time):全表 max 会被晚于 today 的批顶掉 ——
        #    生产里批次从不晚于今天所以没出过事;测试把 today 钉在过去、别的测试按真日期写了新批时,
        #    闸门 18 就把种好的票判成「当日批无该票行」(10-13 凌晨 test_dec283_gapfill_desk 4 例随时钟失败)。
        cur.execute("SELECT max(as_of) FROM redflag_daily WHERE as_of <= %s", (today,))
        row = cur.fetchone()
        latest = (row[0] if not isinstance(row, dict) else row.get("max")) if row else None
        if latest is None:
            return RedflagReadout(status="empty_table")
        cur.execute(
            "SELECT previous_trading_day FROM trade_calendar WHERE trade_date=%s",
            (today,),
        )
        cal = cur.fetchone()
        prev_td = (
            (cal[0] if not isinstance(cal, dict) else cal.get("previous_trading_day"))
            if cal
            else None
        )
        if prev_td is not None and latest < prev_td:
            return RedflagReadout(status="stale", as_of=latest)
        cur.execute(
            "SELECT flag_id, state, severity, detail FROM redflag_daily "
            "WHERE as_of=%s AND code=%s ORDER BY flag_id",
            (latest, code),
        )
        raw = cur.fetchall()
    if not raw:
        return _no_rows_readout(code, latest)
    rows = [
        (
            dict(r)
            if isinstance(r, dict)
            else {"flag_id": r[0], "state": r[1], "severity": r[2], "detail": r[3]}
        )
        for r in raw
    ]
    return RedflagReadout(status="ok", as_of=latest, rows=rows)


def read_redflags_bulk(conn: Any, codes: list[str], *, today: date) -> dict[str, RedflagReadout]:
    """批量读多票最新批红旗行(渲染侧用 · 一次查全 · 判据与单票 read_redflags 同源).

    返 {code: RedflagReadout}:表空/批次过期 ⇒ 全部 code 同态(empty_table/stale);
    批内无行的 code ⇒ no_rows。语义与逐票调用逐格一致(测试钉)。
    """
    conn = getattr(conn, "connection", conn)  # conn-or-cursor 归一(同 read_redflags)
    inv = _investigation_rows(conn, [c for c in codes if not is_etf(c)], today)
    raw_map = _read_bulk(conn, codes, today)
    names = _current_names(conn, [c for c in codes if not is_etf(c)], today)
    return {
        c: RedflagReadout(
            status=ro.status,
            as_of=ro.as_of,
            rows=ro.rows,
            code=str(c),
            investigation_facts=(inv or {}).get(str(c), []),
            current_name=(names or {}).get(str(c)),
            investigation_unread=inv is None and not is_etf(c),
            name_unread=names is None and not is_etf(c),
        )
        for c, ro in raw_map.items()
    }


def _read_bulk(conn: Any, codes: list[str], today: date) -> dict[str, RedflagReadout]:
    with conn.cursor() as cur:
        # 🔴 2026-10-13 · 取「不晚于 today」的最新批(point-in-time):全表 max 会被晚于 today 的批顶掉 ——
        #    生产里批次从不晚于今天所以没出过事;测试把 today 钉在过去、别的测试按真日期写了新批时,
        #    闸门 18 就把种好的票判成「当日批无该票行」(10-13 凌晨 test_dec283_gapfill_desk 4 例随时钟失败)。
        cur.execute("SELECT max(as_of) FROM redflag_daily WHERE as_of <= %s", (today,))
        row = cur.fetchone()
        latest = (row[0] if not isinstance(row, dict) else row.get("max")) if row else None
        if latest is None:
            return {c: RedflagReadout(status="empty_table") for c in codes}
        cur.execute(
            "SELECT previous_trading_day FROM trade_calendar WHERE trade_date=%s",
            (today,),
        )
        cal = cur.fetchone()
        prev_td = (
            (cal[0] if not isinstance(cal, dict) else cal.get("previous_trading_day"))
            if cal
            else None
        )
        if prev_td is not None and latest < prev_td:
            return {c: RedflagReadout(status="stale", as_of=latest) for c in codes}
        cur.execute(
            "SELECT code, flag_id, state, severity, detail FROM redflag_daily "
            "WHERE as_of=%s AND code = ANY(%s) ORDER BY code, flag_id",
            (latest, list(codes)),
        )
        raw = cur.fetchall()
    by_code: dict[str, list[dict[str, Any]]] = {}
    for r in raw:
        d = (
            dict(r)
            if isinstance(r, dict)
            else {
                "code": r[0],
                "flag_id": r[1],
                "state": r[2],
                "severity": r[3],
                "detail": r[4],
            }
        )
        by_code.setdefault(str(d.pop("code")), []).append(d)
    return {
        c: (
            RedflagReadout(status="ok", as_of=latest, rows=by_code[c])
            if c in by_code
            else _no_rows_readout(c, latest)
        )
        for c in codes
    }


@dataclass(frozen=True)
class RedflagVerdict:
    """`redflag_verdict` 的返回 · 稳定 code + 分类旗清单(调用方按 code 渲染文案)."""

    ok: bool
    code: str
    """""            清洁(hard 全 pass · 可下注)
    no_daily_data    红旗门无任何数据(就绪链未过)
    data_stale       最新批早于上一交易日(拿旧旗装新)
    no_rows_for_code 当日批无该票行(hard 缺判 = 不可下注 · 三态铁规)
    hard_flag        hard 旗命中(detail 见 hard_hits)
    hard_no_data     hard 旗数据缺位(不可证清白)"""
    hard_hits: list[dict[str, Any]] = field(default_factory=list)
    hard_no_data: list[dict[str, Any]] = field(default_factory=list)
    advisory_hits: list[dict[str, Any]] = field(default_factory=list)
    """advisory ∧ flag · 上桌必答 · 推翻必附反证入账(拍板 #12)"""
    advisory_no_data: list[dict[str, Any]] = field(default_factory=list)
    rr_uncomputable: bool = False
    """rr_geometry 缺三价(平时态)· 闸内用提交三价现算兜底,不拦"""
    states: dict[str, str] = field(default_factory=dict)
    """🔴 DEC-341 · 五面旗(`ANSWER_FLAG_IDS`)各自的四态 hit / clear / missing / not_applicable"""
    missing: list[str] = field(default_factory=list)
    """🔴 DEC-341 · 处在 missing 的**硬旗**(买入要带 `flag_answers` 作答:answer clear / hit + source)"""
    must_answer: list[dict[str, Any]] = field(default_factory=list)
    """🔴 DEC-341 · 命中的必答读数(质押 · 商誉 · 审计意见其余非标)· 买入要带 `flag_answers` 一句 note · 不拦"""


def _audit_tier(r: dict[str, Any]) -> str | None:
    """`audit_opinion` 行 ⇒ 审计那一格:'hard'(无法表示 / 否定 · ST 代理)· 'advisory'(其余非标)· None(干净 / 只因立案腿亮)."""
    det: dict[str, Any] = r["detail"] if isinstance(r.get("detail"), dict) else {}
    if det.get("proxy_hit"):
        return "hard"
    tier = str(det.get("audit_opinion_tier") or "")
    if tier in ("hard", "advisory"):
        return tier
    if str(r.get("state") or "") == "flag" and not det.get("filing_leg"):
        # 旧批没有 tier 字段:flag 而没有立案腿 ⇒ 按原 severity 认(hard = 无法表示 / 否定)
        return "hard" if str(r.get("severity") or "") == "hard" else "advisory"
    return None


# rule:redflag.hard_no_bet
def _st_row_by_name(r: dict[str, Any] | None, name: str | None) -> dict[str, Any] | None:
    """退市 / ST 那一面按当前简称现判(纯函数)· `name` 读不到 ⇒ 原样返批里那一行(可能是 None).

    与批里那一行一致 ⇒ 原样返;不一致 / 批里没行 ⇒ 按简称出一行,明细带当前简称、批里的简称与状态(读方看得出是现判的)。
    """
    if name is None:
        return r
    want = "flag" if is_risk_warning_name(name) else "pass"
    if r is not None and str(r.get("state") or "") == want:
        return r
    det: dict[str, Any] = r["detail"] if r is not None and isinstance(r.get("detail"), dict) else {}
    return {
        "flag_id": "st_delist",
        "state": want,
        "severity": "hard",
        "detail": {
            "name": name,
            "basis": ST_BASIS_CURRENT_NAME,
            "batch_name": det.get("name"),
            "batch_state": None if r is None else r.get("state"),
        },
    }


def redflag_verdict(readout: RedflagReadout) -> RedflagVerdict:
    """机械红旗判定(纯函数可单测 · 红线 8)· 现行判据见模块 docstring「DEC-341 现行口径」表."""
    if readout.code is not None and is_etf(readout.code):
        # ETF:审计意见 / 商誉 / 质押 / 退市类 / 立案一律不适用(不算缺 · 批次过期也不拦)
        return RedflagVerdict(
            ok=True, code="", states=dict.fromkeys(ANSWER_FLAG_IDS, "not_applicable")
        )
    inv_hits = [
        {
            "flag_id": "investigation",
            "state": "flag",
            "severity": "hard",
            "detail": {"hard_fact": f},
        }
        for f in readout.investigation_facts
    ]
    if readout.status in ("empty_table", "stale", "no_rows"):
        code = {
            "empty_table": "no_daily_data",
            "stale": "data_stale",
            "no_rows": "no_rows_for_code",
        }[readout.status]
        # 批次缺 ⇒ 立案那一面没命中本来就是 missing(读失败不另改);简称读失败 ⇒ `current_name` 是 None ⇒ 退市那一面也是 missing
        st_only = _st_row_by_name(None, readout.current_name)
        st_hits = [st_only] if st_only is not None and st_only["state"] == "flag" else []
        miss_states = {
            "st_delist": "missing"
            if st_only is None
            else ("hit" if st_only["state"] == "flag" else "clear"),
            "audit_opinion": "missing",
            "investigation": "hit" if inv_hits else "missing",
            "pledge": "missing",
            "goodwill": "missing",
        }
        missing = [f for f in HARD_FLAGS if miss_states[f] == "missing"]
        if inv_hits or st_hits:
            return RedflagVerdict(
                ok=False,
                code="hard_flag",
                hard_hits=inv_hits + st_hits,
                states=miss_states,
                missing=missing,
            )
        return RedflagVerdict(ok=False, code=code, states=miss_states, missing=missing)
    hard_hits: list[dict[str, Any]] = list(inv_hits)
    hard_nodata: list[dict[str, Any]] = []
    adv_hits: list[dict[str, Any]] = []
    adv_nodata: list[dict[str, Any]] = []
    must: list[dict[str, Any]] = []
    rr_uncomp = False
    states: dict[str, str] = {}
    by_flag = {str(r.get("flag_id") or ""): r for r in readout.rows}
    insolvent = False
    rows = list(readout.rows)
    st_now = _st_row_by_name(by_flag.get("st_delist"), readout.current_name)
    if st_now is not None and st_now is not by_flag.get("st_delist"):
        # 当前简称与批里那一行不一致 / 批里没有那一行 ⇒ 按简称现判的那一行顶替
        rows = [x for x in rows if str(x.get("flag_id") or "") != "st_delist"] + [st_now]
        by_flag["st_delist"] = st_now
    for r in rows:
        fid = str(r.get("flag_id") or "")
        sev = str(r.get("severity") or "")
        state = str(r.get("state") or "")
        if state == "uncomputable":
            # DDL CHECK 限 rr_geometry;防御:任何旗给出 uncomputable 都按「现算兜底」处理不拦
            rr_uncomp = True
            continue
        if fid == "st_delist":
            states[fid] = {"flag": "hit", "pass": "clear"}.get(state, "missing")
            if state == "flag":
                hard_hits.append(r)
            elif state != "pass":
                hard_nodata.append(r)
        elif fid == "audit_opinion":
            adet: dict[str, Any] = r["detail"] if isinstance(r.get("detail"), dict) else {}
            if adet.get("filing_leg") and state == "flag":
                hard_hits.append({**r, "flag_id": "investigation"})
            if state == "no_data":
                states[fid] = "missing"
                hard_nodata.append(r)
                continue
            tier = _audit_tier(r)
            if tier == "hard":
                states[fid] = "hit"
                hard_hits.append(r)
            elif tier == "advisory":
                states[fid] = "clear"  # 不是硬旗命中 · 必答读数
                must.append(r)
                adv_hits.append(r)
            else:
                states[fid] = "clear"
        elif fid in ("pledge", "goodwill"):
            gdet: dict[str, Any] = r["detail"] if isinstance(r.get("detail"), dict) else {}
            if fid == "goodwill" and state == "flag" and gdet.get("basis") == INSOLVENT_BASIS:
                # 净资产 ≤0 不是「商誉占比高」:它是退市风险警示的触发条件 ⇒ 归退市 / ST 那一面硬拦(降成必答的是商誉与质押)
                states[fid] = "hit"
                insolvent = True
                hard_hits.append(
                    {**r, "flag_id": "st_delist", "detail": {**gdet, "from_flag": "goodwill"}}
                )
            elif state == "flag":
                states[fid] = "hit"
                must.append(r)
                adv_hits.append(r)
            elif state == "no_data":
                states[fid] = "missing"
                adv_nodata.append(r)
            else:
                states[fid] = "clear"
        elif sev == "hard":
            # 别的旗给了 hard(新旗 / 旧批)⇒ 不是走不掉类 ⇒ 必答读数
            if state == "flag":
                must.append(r)
                adv_hits.append(r)
            elif state == "no_data":
                adv_nodata.append(r)
        elif sev == "advisory":
            if state == "flag":
                adv_hits.append(r)
            elif state == "no_data":
                adv_nodata.append(r)
        # informational / swing_gate:不进买入闸(swing_gate 归 swing 轨资格逻辑)
    if insolvent:
        states["st_delist"] = "hit"
    elif readout.name_unread and states.get("st_delist") == "clear":
        # 当前简称这次读失败:批里说干净不作数(戴帽当天批里正是干净的)⇒ 缺数据必答
        states["st_delist"] = "missing"
    states.setdefault("st_delist", "missing")
    states.setdefault("audit_opinion", "missing")
    states.setdefault("pledge", "clear")
    states.setdefault("goodwill", "clear")
    if any(h.get("flag_id") == "investigation" for h in hard_hits):
        states["investigation"] = "hit"
    elif readout.investigation_unread:
        # 硬事实表的立案行这次读失败:红旗批那一路没亮不等于干净(当天新披露的只在硬事实表里)⇒ 缺数据必答
        states["investigation"] = "missing"
    else:
        states["investigation"] = "clear" if "audit_opinion" in by_flag else "missing"
    missing = [f for f in HARD_FLAGS if states.get(f) == "missing"]
    for f in missing:
        if f == "st_delist" and readout.name_unread and f in by_flag:
            hard_nodata.append(
                {
                    "flag_id": f,
                    "state": "no_data",
                    "severity": "hard",
                    "detail": {"basis": "current_name_unread"},
                }
            )
        if f not in by_flag and f != "investigation":
            hard_nodata.append(
                {"flag_id": f, "state": "no_data", "severity": "hard", "detail": None}
            )
    if hard_hits:
        code = "hard_flag"
    elif missing:
        code = "hard_no_data"
    else:
        code = ""
    return RedflagVerdict(
        ok=not hard_hits and not missing,
        code=code,
        hard_hits=hard_hits,
        hard_no_data=hard_nodata,
        advisory_hits=adv_hits,
        advisory_no_data=adv_nodata,
        rr_uncomputable=rr_uncomp,
        states=states,
        missing=missing,
        must_answer=must,
    )


def is_mainline_or_held(conn: Any, code: str, account_id: str = "main") -> bool:
    """主线外票护栏的「已深研面」判定(拍板 #11 · 闸门 18 v6 附属护栏).

    已深研面 = active 主线 key_stocks(研判场逐链深研对象)∪ 该账户活跃持仓
    (持仓法庭对象 · 有 holding_thesis 与 kill 腿)。候选池**不算**(池是观察面非深研面)。
    面外票 = 机械发现面票:庭只有两动作 —— 当晚新簇立项(走 record_active_direction
    进研判场)或 provisional ≤3% 试探仓;未深研票直接正常仓位 = 闸门拒。
    """
    conn = getattr(conn, "connection", conn)  # conn-or-cursor 归一(同 read_redflags)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT EXISTS ("
            "  SELECT 1 FROM active_directions, jsonb_array_elements(key_stocks) ks "
            "  WHERE status='active' AND ks->>'code' = %s"
            ") OR EXISTS ("
            "  SELECT 1 FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL"
            ")",
            (code, code, account_id),
        )
        row = cur.fetchone()
    val = (row[0] if not isinstance(row, dict) else next(iter(row.values()))) if row else False
    return bool(val)


__all__ = [
    "ANSWER_FLAG_IDS",
    "FLAG_STATES",
    "INSOLVENT_BASIS",
    "ST_BASIS_CURRENT_NAME",
    "HARD_FLAGS",
    "INVESTIGATION_FACT_KIND",
    "MUST_ANSWER_FLAGS",
    "RR_GEOMETRY_FLAG_ID",
    "is_etf",
    "RedflagReadout",
    "RedflagVerdict",
    "is_mainline_or_held",
    "read_redflags",
    "read_redflags_bulk",
    "redflag_verdict",
]
