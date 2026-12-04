"""尾盘扳机(14:48)+ 预案清扫(15:25)+ 反事实回填(19:10)· 0-LLM 本地 job 三件

⚠️ DEC-171 钦定(2026-08-01)· 施工权威 = design_B §8 + design_C §3/§4 + review_R1
- 14:48 扳机:读 trade_plans close 腿 + trigger_ledger t+1_tail 腿 → eval_tail_checks →
  14:48:15 开跑(错开挂单扫 :00 那一拍 · P5a 评审)· 卡三约 14:48:45 送达 · **14:50:00 硬 deadline**(超时发「部分核对」卡 · R1 §1.5-4)。
  扳机不依赖尾盘预案存在(下午场 14:30 §4 缺席 → 头行声明,存量腿照当晚庭落的版本 eval · R1 §1.5-1)。
- 15:25 清扫(R1 矛盾 #12 合并裁定):单事务先处置 fired 再 expire;扳机没跑过的 armed 腿
  记 **unchecked**(区别于 expired=条件未满足 · R1 §1.5);ledger 联动 disarm。
- 19:10 回填:playbook_outcomes 唯一写方(补写终态行 + tN 增量 + executed 修正),
  ON CONFLICT DO NOTHING 幂等(design_C §4.2)。
- vol_ratio 口径声明:首版以「今日成交额/昨日全天成交额」代量比(稳健可得);
  super_large_net/blowup_cnt 两 metric 首发数据未接 → data_missing 诚实降级(plan_triggers)。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb as Json

from src.core.exec_card import SLIP_BUY, SLIP_SELL, cycle_lines_for_decision
from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pending_rulings import PLAN_SELL_SIDES
from src.db.pool import db_session
from src.db.trade_plans import (
    FILL_CONSUMED_PREFIX,
    LIVE_STATUS,
    list_plans_for_date,
    record_leg_check,
    sync_plan_expiry,
    transition_plan,
)
from src.db.trigger_ledger import (
    HELD_CURRENT_CYCLE_SQL,  # W5n S1(C13)· 持有期保护腿判据与 16:20 腿视角共用
    HELD_NOT_ONE_WINDOW_SQL,
    HELD_SELL_LEG_SQL,
    LIVE_OR_PENDING_SQL,
    _arm_one,  # DEC-211 §1.2 日终复位:腿原价重武装(写入侧唯一入口 · 不绕过 lint/白名单)
    judge_leg_side,
    mark_disposed,
    mark_fired,
    record_check,
    sync_mirror,
)
from src.fetch.market_fuse import _fetch_quote_rows
from src.fetch.plan_triggers import (
    TAIL_WINDOW_LEG_KINDS,
    LegVerdict,
    board_limit,
    build_time_facts,
    eval_tail_checks,
    limit_prices,
    now_hhmmss,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_HARD_DEADLINE_HHMMSS = 145000  # 14:50:00(深市 14:57 收盘集合竞价前留 7 分钟人工窗)

_COWORK_OUT = Path(__file__).resolve().parents[2] / "var" / "cowork_outputs"
#: 周会 §3「放量 T1 卡结果账」读方表(`#770` ① · 2026-09-28)· 19:10 回填提交后由 `run_outcomes_backfill` 池路径写。
#: **模块级常量**:测试 monkeypatch 到 tmp_path —— 测试进程写生产 `var/outputs` 是缺陷(#771 d)。
VOLUME_SURGE_MD_PATH = (
    Path(__file__).resolve().parents[2] / "var" / "outputs" / "volume_surge-latest.md"
)


# ════════════════════ 尾盘 facts 组装 ════════════════════


#: DEC-074 T+1 硬闸 —— **复用**执行卡层那一份判据(单一真相 · 两处各写一份必然只改一处)
#: PLAN 4.9 起同时复用「今日可卖 N 股」的份额行渲染(同一口径,卡三与执行卡不许各印一套)
from src.scheduler.trigger_scan_job import (  # noqa: E402
    _t1_quota_line,
    _t1_sell_blocked,
    sell_quantity_segment,
    t1_sell_quota,
)


def _prev_day_amounts(codes: list[str], today: date_type) -> dict[str, float]:
    if not codes:
        return {}
    sql = """
        SELECT DISTINCT ON (code) code, amount::float8 AS amount
        FROM daily_quotes
        WHERE code = ANY(%(codes)s) AND trade_date < %(today)s AND amount > 0
        ORDER BY code, trade_date DESC
    """
    with db_session() as conn, conn.execute(sql, {"codes": codes, "today": today}) as cur:
        return {str(r["code"]): float(r["amount"]) for r in cur.fetchall()}


def _avg5_amounts(codes: list[str], today: date_type) -> dict[str, float]:
    """前 5 个交易日**均额**(元)· DEC-173 批4 E2 `amount_ratio` 的分母

    与 `_prev_day_amounts`(前一日)刻意分开:单日基数会被前一天的异动带偏,
    「放量」的常用口径是对均额。不足 5 天就按**实际有的天数**平均(如实,不补零不外推);
    一天都没有 → 该 code 不入结果 ⇒ amount_ratio=None ⇒ eval 侧 data_missing 保持武装。
    """
    if not codes:
        return {}
    sql = """
        SELECT code, avg(amount)::float8 AS avg_amt FROM (
            SELECT code, amount,
                   row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
            FROM daily_quotes
            WHERE code = ANY(%(codes)s) AND trade_date < %(today)s AND amount > 0
        ) t WHERE rn <= 5 GROUP BY code
    """
    with db_session() as conn, conn.execute(sql, {"codes": codes, "today": today}) as cur:
        return {str(r["code"]): float(r["avg_amt"]) for r in cur.fetchall() if r["avg_amt"]}


def _circ_mv_yi(codes: list[str]) -> dict[str, float]:
    if not codes:
        return {}
    sql = """
        SELECT DISTINCT ON (code) code, circ_mv_yi::float8 AS mv
        FROM daily_basic_daily
        WHERE code = ANY(%(codes)s) AND circ_mv_yi > 0
        ORDER BY code, trade_date DESC
    """
    with db_session() as conn, conn.execute(sql, {"codes": codes}) as cur:
        return {str(r["code"]): float(r["mv"]) for r in cur.fetchall()}


def _active_position_sizes(codes: list[str]) -> dict[str, float]:
    """活跃持仓当前权重(组合事实 · 仓位纪律闸类 kill 的输入)

    ⚠️ 只取 `closed_at IS NULL` 的行:已清仓的票不该再被纪律闸判「仓位超标」。
    不在持仓里的 code 不入结果 ⇒ facts 里为 None ⇒ eval 侧 data_missing 保持武装
    (对**买入**侧预案这是正确的:还没建仓,仓位闸本来就不适用)。

    🔴 PLAN 1.15(DEC-210 · L4 F-03)· 原来直读 `holdings.position_size` 这个**意图列**:
    它是「最后一笔加仓时打算占多少」的累加,**不随行情变**。后果 ——
    XXXXXX 的 kill⑥「收盘仓位 >14%」对着一个 08-07 之后再没动过的 N,
    该票涨跌 30% 它都不动 ⇒ 那条纪律闸在结构上**永远不会触发**,
    而持仓法庭的纪律是「无信号 = 维持」⇒ 这只票的集中度风险在庭前永远沉默。
    ⇒ 改走 `list_active()` 的读时派生(市值 ÷ 账户权益,与证据包集中度行同一份口径)。

    🔴 `basis='fallback'` 的行(账户 cash 为 NULL / 缺股数现价 / short)**不入结果** ——
    那时派生不出来,拿意图值顶上就是在用一个假数判纪律闸。缺 ⇒ facts 里为 None ⇒
    eval 侧 `data_missing` 保持武装(而不是「判过了,没超」)。被跳过的票**记 warning**,
    否则这条降级会静默 —— 静默的降级与没有降级在日志上长得一样。
    """
    if not codes:
        return {}
    from src.db import holdings as _holdings_db

    want = set(codes)
    out: dict[str, float] = {}
    skipped: list[str] = []
    for r in _holdings_db.list_active(account_id="main"):
        code = str(r.get("code") or "")
        if code not in want:
            continue
        if str(r.get("position_size_basis") or "") != "derived":
            skipped.append(code)
            continue
        ps = r.get("position_size")
        if ps is None:
            skipped.append(code)
            continue
        out[code] = float(ps)
    if skipped:
        logger.warning(
            f"close_trigger · 仓位纪律闸缺派生占比 {sorted(skipped)}(position_size_basis "
            f"非 derived ⇒ 缺账户 cash / 真股数 / 现价)· 这些票的 metric=position_size 类 kill "
            f"本轮判 data_missing 保持武装,**不拿意图列顶替**(PLAN 1.15)"
        )
    return out


def build_tail_facts(
    code: str,
    quote: dict[str, Any] | None,
    prev_amt: float | None,
    circ_mv_yi: float | None,
    avg5_amt: float | None = None,
    position_size: float | None = None,
) -> dict[str, float | None]:
    """尾盘条件语言 facts(纯函数 · eval_tail_checks 消费)

    ⚠️ `position_size` 是**组合事实**不是行情事实:行情缺(quote 空)时它照样成立 ——
    「仓位纪律闸」这类 kill 跟当天有没有报价无关。所以它在 quote 空的分支里也要返回,
    否则一个停牌日就能让纪律闸静默一天。
    """
    if not quote:
        return {"position_size": position_size} if position_size is not None else {}
    price = quote.get("price")
    prev_close = quote.get("last_close")
    pct_chg = (
        (float(price) / float(prev_close) - 1) * 100
        if price and prev_close and prev_close > 0
        else None
    )
    lim = board_limit(code)
    seal_amount: float | None = None
    seal_ratio: float | None = None
    if price and prev_close and lim:
        limit_up, _ = limit_prices(float(prev_close), lim)
        if float(price) >= limit_up * 0.998:
            b1p, b1h = quote.get("bid1_price"), quote.get("bid1_hand")
            if b1p and b1h:
                seal_amount = float(b1p) * float(b1h) * 100  # 手→股
                if circ_mv_yi:
                    seal_ratio = seal_amount / (circ_mv_yi * 1e8)
        else:
            seal_amount, seal_ratio = 0.0, 0.0
    amount_wan = quote.get("amount_wan")
    vol_ratio = (
        (float(amount_wan) * 1e4 / prev_amt) if amount_wan is not None and prev_amt else None
    )
    # DEC-173 批4 E2:amount(亿元)与 amount_ratio(对前 5 日均额)· 见 TAIL_METRICS_LIVE 注释
    amount_yi = float(amount_wan) / 1e4 if amount_wan is not None else None
    amount_ratio = (
        (float(amount_wan) * 1e4 / avg5_amt)
        if amount_wan is not None and avg5_amt and avg5_amt > 0
        else None
    )
    low = quote.get("low")
    opn = quote.get("open")
    return {
        "pct_chg": pct_chg,
        "price": float(price) if price else None,
        # DEC-273 Q3:当日开盘价(原为现价别名 · 尾盘腿写「开盘 ≥X」从此按开盘价核)
        "open_price": float(opn) if opn else None,
        # 批2 B-1:`low_price` = 当日最低(`_fetch_quote_rows` 的 `low` · 一直在取,只是没接进来)
        "low_price": float(low) if low else None,
        "seal_amount": seal_amount,
        "seal_ratio": seal_ratio,
        "vol_ratio": vol_ratio,
        "amount": amount_yi,
        "amount_ratio": amount_ratio,
        "position_size": position_size,
    }


# 🪦 W5j(2026-11-23):`blown_board`(尾盘买入腿 `tail_entry` 的反炸板防呆)随尾盘买入腿退场删


#: 🔴 2026-10-09 · 成交回报 `decisions.action_type`(execution 类)按方向分组 —— 与 `record_decision._FILL_SIDE_GROUP`
#:   同一张表(买:buy / conditional_buy / add · 卖:sell / clear / reduce_* / residual / trim);`hold` 等不算成交方向。
#:   清扫 ①(当日处置章)与 ④(日终复位)都只认**同方向**成交(「腿 × 情况」矩阵 G11)。
EXEC_BUY_ACTIONS: tuple[str, ...] = ("buy", "conditional_buy", "add")
EXEC_SELL_ACTIONS: tuple[str, ...] = (
    "sell",
    "clear",
    "reduce_30",
    "reduce_50",
    "residual",
    "trim",
    "reduce",
)
#: 当日同方向成交(子查询模板 · `{code}` / `{side}` 由调用方填列名 · 参数 `%(d)s` / `%(buy_acts)s` / `%(sell_acts)s`)
_SQL_SAME_SIDE_EXEC_ON_DAY = (
    "SELECT 1 FROM decisions d WHERE d.stock_code = {code} AND d.decision_class = 'execution' "
    "AND d.actually_executed AND d.decision_date::date = %(d)s "
    "AND d.action_type::text = ANY(CASE WHEN {side} = 'buy' THEN %(buy_acts)s::text[] ELSE %(sell_acts)s::text[] END)"
)


# ════════════════════ 14:48 尾盘扳机 ════════════════════

# 14:48 取腿 SQL(模块常量:守卫判据必须可被单测直接读到 · 藏在函数体里的 SQL 无法自证)
#
# 两条支路语义**不同**,过滤强度也不同:
#  ① `valid_window='t+1_tail'` = **显式**武装给尾盘窗的腿(生产方明确说了「这条归 14:48」)
#     ⇒ 照收;advisory 腿在卡面走「📍 观察腿到价(信息)」而不是执行行(见 `_push_verdict_row`)。
#  ② close-basis **增补**支路 = 本 job **推断**接管的腿(2026-08-20 P0 修补的死区)
#     ⇒ 只收 `tier='executable' AND arm_side='sell'`(见下方 🔴 PLAN 1.5 段)。
_SQL_TAIL_LEDGER_LEGS = """
    SELECT trigger_id, code, mechanical_checks, leg, value, track,
           overnight_risk, action_on_fire, armed_at, fired_at,
           trigger_type, stop_price, valid_window, tier, arm_side,
           -- W5j 回修 1:写方进 SELECT(共用判法 `judge_leg_side` 认「只产卖出侧的写方」)
           armed_by,
           -- #451(2026-09-08):卡三三行要印「主力周期段」,段来自这条腿的武装决策
           source_decision_id
    FROM trigger_ledger
    WHERE status='armed'
      -- 派工单 C 组 C1(0346):生效日晚于今天的腿不响(当天买入成交挂的卖出腿 · 生效日空 = 已生效)
      AND (effective_from IS NULL OR effective_from <= %(today)s::date)
      AND (
            valid_window = 't+1_tail'
            -- ⭐ 2026-08-20 · P0 修:收盘口径(close-basis)的**卖出侧**腿此前是
            -- 结构性无人判的死区 —— 盘中 trigger_scan 的 stop_basis_gate 把它拦下
            -- 并注释承诺「收盘是否真跌破由 14:48 尾盘扳机判」,而本 SQL 只取
            -- t+1_tail ⇒ 承诺的执行者不存在(与 R1-1 shift_anchor 同族:注释声明
            -- 的设计,实现漏了半边)。实证:#1389(XXXXXX 保护腿 · 08-19 收 11.67
            -- < 触发 11.86 仍 armed)· #1365(688008 保护线同型裸奔)· 全库 8 条。
            -- 竞价窗腿仍归 09:26 扳机(不取);买入侧腿已由 trigger_scan 方向判
            -- 放行为即时触发(同批修),不进本扳机。python 侧再按
            -- effective_stop_basis 复核(与盘中 gate 同一函数,防口径分裂)。
            --
            -- 🔴 2026-09-02 · PLAN 1.5 / DEC-210(AUDIT-2026-09-02 L3 F-04)· 硬过滤补齐:
            -- 增补支路的**全部目的**是接管「executable 卖出保护腿」的收盘口径判定,
            -- 而原口径只按 stop_basis/stop_price 取,tier 与 arm_side 一个字都没查。
            -- 实害:#1548 688578 / #1552 300285(advisory · arm_side=buy ·
            -- action_on_fire NULL · 带 stop_price)09-01 14:48 被当卖出保护腿求值并
            -- `mark_fired`,卡三(H=执行卡 · 照做级)印「✅【激活】买入」——
            -- 而 688578 的预案两天前刚被庭 `court_dispose`。
            -- ⇒ 增补支路加 `tier='executable' AND arm_side='sell'`;python 侧同判据复核
            -- (两处同改 = 一处漏改仍拦得住;单测 `test_plan1_5_tail_advisory_guard`)。
            OR (
                COALESCE(valid_window, 'session') IN ('session', 'today')
                AND tier = 'executable'
                AND arm_side = 'sell'
                -- 🔴 DEC-328 ①(2026-11-06):卖出腿未声明口径兜底盘中(trigger_scan 即时管)⇒ 本支路只接**明写** close 的
                AND mechanical_checks->>'stop_basis' = 'close'
            )
          )
"""


def _is_time_leg(mechanical_checks: Any) -> bool:
    """时间腿(DEC-213 §1.1 腿 C · 兑现窗到期)· 认 `exit_structure.role='time'`,或条件全是 `days_since_arm` · 纯函数."""
    if not isinstance(mechanical_checks, dict):
        return False
    es = mechanical_checks.get("exit_structure")
    role = str(es.get("role") or "") if isinstance(es, dict) else ""
    if role:
        # 有 role 就认 role:C7 尾盘分批腿(`retail_takeover_tail`)条件也只有 days_since_arm,
        # 不是时间腿(DEC-262 C7 · 按形状判会被 DEC-314 A-7 的跳过吃掉,永不触发)
        return role == "time"
    conds = mechanical_checks.get("all")
    return (
        isinstance(conds, list)
        and bool(conds)
        and all(isinstance(c, dict) and c.get("metric") == "days_since_arm" for c in conds)
    )


def _is_batch_exit_leg(mechanical_checks: Any) -> bool:
    """C7 尾盘分批腿(DEC-262):按时间卖一部分,没有止损概念 ⇒ 卡面不印止损口径 · 纯函数."""
    if not isinstance(mechanical_checks, dict):
        return False
    es = mechanical_checks.get("exit_structure")
    return isinstance(es, dict) and es.get("role") == "retail_takeover_tail"


# rule:trigger.sell_down_basis_default
def filter_tail_ledger_legs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """14:48 ledger 腿的 python 侧过滤(纯函数 · 与 `_SQL_TAIL_LEDGER_LEGS` 同判据).

    close-basis 增补腿:①只留 executable 卖出腿(PLAN 1.5 · 买入侧归盘中即时)
    ②effective basis 必须真为 close ③无 all 条件数组的纯价格线腿,按 trigger_type/value
    合成等价条件 —— 复用 eval_tail_checks,不另起一套判定(同一个 EV/判定概念两份实现
    是本项目反复栽的形态)。

    ⚠️ 提纯成模块级函数的理由(铁律 38⑤):守卫要有反向自测,而闭在
    `run_close_trigger` 里的过滤段只能靠**再抄一份**来测(`test_close_basis_leg_pickup`
    的 `_filter_kept` 就是那份抄件)—— 抄件测不出真实现的漂移。
    """
    from src.db import trigger_ledger as _tl  # noqa: F401 · 见下方 arm_side 兜底
    from src.mcp_servers.trade_plan_tools import effective_stop_basis as _esb

    kept: list[dict[str, Any]] = []
    for leg in rows:
        if leg.get("valid_window") == "t+1_tail":
            kept.append(leg)  # 显式尾盘窗腿 · 照收(advisory 的卡面文案在 _push_verdict_row 降格)
            continue
        if str(leg.get("tier") or "") != "executable":
            continue  # advisory 腿不进增补支路(它的载体是信息卡,不是执行卡)
        side = leg.get("arm_side")
        if side is None:  # 兜底:读方没取 arm_side 时按 action 文本反推(与写入侧同判据)
            side = _tl.arm_side_of(leg.get("action_on_fire"))
        if str(side) != "sell":
            continue  # 买入侧 · 盘中即时触发(trigger_scan 方向判已放行)
        basis, _ = _esb(leg.get("mechanical_checks"), sell_down=True)  # DEC-328 ①:与盘中闸同一判法
        if basis != "close":
            continue  # 盘中口径(声明的或卖出腿未声明的兜底)· trigger_scan 即时管
        mc = leg.get("mechanical_checks")
        if not (isinstance(mc, dict) and isinstance(mc.get("all"), list) and mc["all"]):
            val = leg.get("value")
            op = ">=" if str(leg.get("trigger_type")) == "above" else "<="
            if val is None:
                continue  # 无价无条件 · 判不了,如实跳过(下轮 sweep/体检可见)
            leg["mechanical_checks"] = {
                "all": [{"metric": "price", "op": op, "value": float(val)}],
                "stop_basis": "close",
                "synthesized": "close_basis_priceline_2026-08-20",
            }
        kept.append(leg)
    return kept


def _routed_close_row(
    row: str,
    *,
    code: str,
    names: dict[str, str],
    side: str,
    mechanical_checks: object,
    trigger_id: object,
    route_ctx: dict[str, Any] | None,
) -> str:
    """🔴 DEC-283 R9 · 14:48 尾盘到价的一行过同一张路由表(`arrival_router.defer_row`)· 返卡三里该印的那一行."""
    if route_ctx is None:
        return row
    from src.core.arrival_router import defer_row, exit_role, routed_row_text

    role = exit_role({"mechanical_checks": mechanical_checks}) if side == "sell" else None
    _route, _aid = defer_row(
        path="close",
        code=code,
        name=names.get(code, ""),
        lines=[row],
        action_on_fire="buy" if side == "buy" else "sell",
        origin=route_ctx.get("origin"),
        armed_by=route_ctx.get("armed_by"),
        role=role,
        trigger_id=int(str(trigger_id)) if trigger_id is not None else None,
        plan_id=route_ctx.get("plan_id"),
        leg=route_ctx.get("leg"),
        # W4d 回修二 G6(评审 R1-8):judge_leg_side 的两层依据一并给
        tier=route_ctx.get("tier"),
        arm_side=route_ctx.get("arm_side"),
    )
    # 🔴 12-03 B-8:同一仓同一天只执行一条卖出 ⇒ 先到那条已卖出去 ⇒ 这一行印「已由 #x 处理」(不交裁 · 不代卖)
    return routed_row_text(_route, code, names.get(code, ""), _aid, row)


def _push_verdict_row(
    v: LegVerdict,
    code: str,
    side: str,
    suffix: str = "",
    *,
    tier: str = "executable",
    names: dict[str, str],
    stats: dict[str, int],
    card_rows: list[str],
    source_decision_id: object = None,
    stop_basis_label: str = "",
    leg_tag: str = "",
    mechanical_checks: object = None,
    trigger_id: object = None,
    route_ctx: dict[str, Any] | None = None,
) -> None:
    """一条腿的判定 → 卡三行 + 计数(纯逻辑 · 外部依赖 `_t1_sell_blocked` / `sell_quantity_segment` 可打桩).

    `route_ctx`(DEC-283 R9):{origin, armed_by, plan_id, leg} —— 买入腿 / 向上兑现腿到价走同一张路由表先交执行官
    (`arrival_router.defer_row`),卡三这一行改写成「已交执行官」;DEC-332 §5.2 起保护腿同样先交执行官。

    ⚠️ 模块级(原为 `run_close_trigger` 内闭包):卡三是 H 类**执行卡**,它印什么字
    属铁律 46 的「守卫/判据/告警文案」三类之一,必须能被单测直接调 —— 闭包只能靠
    测试里再抄一份(`test_close_trigger_t1_gate` 旧版就是抄件),抄件永远测不出真实现。

    `leg_tag`(2026-10-09 ⑥(c)):腿角色前缀(`exec_card.sell_stop_tag` · 如「🛡️ 持仓止损」)印在票名前。
    """
    label = f"{code} {names.get(code, '')}".rstrip()
    if leg_tag:
        label = f"{leg_tag} · {label}"
    # DEC-245 8.2:卡三每腿印止损**口径**(调用方按腿的 mechanical_checks 经 `exec_card.render_stop_basis_label` 算)
    if stop_basis_label:
        suffix = f"{suffix} · 止损口径 {stop_basis_label}"
    _buy = side not in ("sell", "reduce", "trim")
    if v.outcome == "fire":
        if str(tier or "") == "advisory":
            stats["advisory_noted"] = stats.get("advisory_noted", 0) + 1
            card_rows.append(
                f"📍【观察腿到价(信息)】{label} · {v.detail}{suffix} · "
                "advisory 腿无执行包 · **不预授权任何买卖** · 交 daily_council 机会法庭重评"
            )
            return
        if side in ("sell", "reduce"):
            # 🔴 DEC-074 T+1 硬闸补在尾盘链(2026-08-30 · AUDIT §1.7 造反例查出)
            #
            # 病:`trigger_scan_job` 的执行卡层**有**这道闸(`_t1_sell_blocked`),
            # 而 14:48 尾盘扳机这条路**一处都没有** —— 全仓 grep `close_trigger.py`
            # 里的 "T+1" 只有两处**卡面文案**(「卖昨仓 · 今仓不可卖」),
            # 零判据。⇒ 今日买入的票若挂着满足条件的卖出腿,本 job 会照常
            # `mark_fired` 并在**卡三**上印「🔴【卖出激活】」。
            # 🔑 卡三是**执行卡**(H=⚡[执行] · 照做级 · 「不需要任何重新分析」),
            #    在它上面印一条 A 股规则不允许的卖出,不是噪声是**错指令**。
            # ⚠️ 判据**复用** `trigger_scan_job._t1_sell_blocked`,不另写一份 ——
            #    两处各写一份 T+1 判据,迟早只改一处(本病就是这么来的)。
            if _t1_sell_blocked(code):
                stats["t1_blocked"] = stats.get("t1_blocked", 0) + 1
                card_rows.append(
                    # PLAN 4.9:整仓封锁改份额口径后,只有「今日可卖 0 股」才走这一支
                    f"⛔【T+1 禁售】{label} · **今日可卖 0 股**(全部持仓皆今日买入 · DEC-074)· "
                    f"腿条件已满足但**不可执行**{suffix} · 次日仍武装"
                )
                return
            # 🔴 DEC-213 §1.1 / PLAN 4.9 · 部分可卖 ⇒ 卡三印「今日可卖 N 股」而不是整仓拦。
            #   旧口径下今日加仓 100 股会让昨仓 N 股一起被标「不可执行」,
            #   而同一张卡的 guidance 写着「卖昨仓 · 今仓不可卖」(lane-L2 F-10 自相矛盾)。
            if (_q := _t1_quota_line(t1_sell_quota(code))) is not None:
                suffix = f"{suffix} · {_q}"
            # 2026-10-11 检查优化官:卡三卖出行补「卖多少」(与执行卡同一渲染口 · 只给出场结构腿)
            if (_qty := sell_quantity_segment(code, mechanical_checks, trigger_id)) is not None:
                suffix = f"{suffix} · {_qty}"
            stats["sell_fired"] += 1
            card_rows.append(
                _routed_close_row(
                    f"🔴【卖出激活】{label} · {v.detail}{suffix}",
                    code=code,
                    names=names,
                    side="sell",
                    mechanical_checks=mechanical_checks,
                    trigger_id=trigger_id,
                    route_ctx=route_ctx,
                )
            )
            card_rows.extend(cycle_lines_for_decision(source_decision_id, buy_side=_buy))
        else:
            # 🔴 W5j(2026-11-23):真正的 executable 买腿(尾盘买入腿 `tail_entry` · 买入预案 · 台账买腿)在调用方已筛掉;
            #    W5j 回修 1 起方向只认 `judge_leg_side`:「台账写着卖出而文案缺旧标记」的腿走上面卖出那支(过 T+1 闸),
            #    判不清的 executable 腿也按卖出求值 ⇒ 这一支对 executable 腿结构上已到不了(观察档在上面先降成信息行);留着防御。
            stats["fired"] += 1
            card_rows.append(
                _routed_close_row(
                    f"✅【激活】{label} · {v.detail}{suffix}",
                    code=code,
                    names=names,
                    side="buy",
                    mechanical_checks=mechanical_checks,
                    trigger_id=trigger_id,
                    route_ctx=route_ctx,
                )
            )
            card_rows.extend(cycle_lines_for_decision(source_decision_id, buy_side=_buy))
    elif v.outcome == "reject":
        stats["rejected"] += 1
        card_rows.append(f"·【未触发】{label} · {v.detail}{suffix}")
        card_rows.extend(cycle_lines_for_decision(source_decision_id, buy_side=_buy))
    else:
        stats["missing"] += 1
        card_rows.append(f"⚠️【数据缺失】{label} · {v.detail}{suffix} · 保持武装")


def ledger_row_suffix(row: dict[str, Any]) -> str:
    """卡三台账腿行的尾注「(ledger#id)」· 兑现腿并排印「🎯 兑现腿 目标 X · 到 Y 即卖」.

    2026-10-09 检查优化官 ⑥(b)(卖出侧审视 §1):兑现腿触发价 = 目标 ×(1−ε),卡三原来只印
    `price=…(需>=43.78)`,同花顺 / 卡一印的是目标 44.00 ⇒ 读的人看到两个兑现价。两个数都读腿上的
    (`exec_card.realize_price_pair` 单一渲染口 · 执行卡同一份),不重算 ε。
    """
    from src.core.exec_card import realize_price_pair

    rp = realize_price_pair(row.get("mechanical_checks"), row.get("value"))
    return f"(ledger#{row.get('trigger_id')})" + (f" · 🎯 兑现腿 {rp}" if rp else "")


# 🪦 W5j:`tail_entry_overnight_suffix`(卡三尾盘买单激活行的隔夜三项)随尾盘买入腿退场删


#: 14:48 主循环真正核对的腿型(自检分母必须与它同源 · PLAN 1.18 · 写口形状闸也读这一份)
_TAIL_WINDOW_LEG_KINDS = TAIL_WINDOW_LEG_KINDS


def _tail_window_legs_after_first(legs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """第 1 腿之后、且**归 14:48 管**的那些腿(多腿单自检的分母 · 纯函数).

    分母与主循环的腿型判据同源 —— 两处各写一份,自检迟早在「另一处改了」之后恒红。
    """
    return [lg for lg in legs[1:] if str(lg.get("leg", "")) in _TAIL_WINDOW_LEG_KINDS]


def _leg_passed_today(leg: dict[str, Any], today: date_type) -> bool:
    """该腿今天是否已被核过且 pass(= 已 fire)· 防同日重复触发.

    仅用于「plan 处于 triggered/partial 时仍要核其余腿」这条路径:同一交易日内一条腿
    fire 过就不再重复;跨日多日腿(trade_date<today ∧ expiry≥today)照常重核。
    """
    lc = leg.get("last_check")
    if not isinstance(lc, dict):
        return False
    if not str(lc.get("result", "")).startswith("pass"):
        return False
    return str(lc.get("at", ""))[:10] == today.isoformat()


def _endgame_artifact_exists(today: date_type) -> bool:
    """当日 endgame_plan 产物是否已落盘(卡三头行「未产」判据的单一真相).

    走 `output_globs_for` —— cowork_stuck watchdog 判「产物送达没」用的就是它
    (三形态 glob · 前缀碰撞已在那里治过),这里不另写一份 pattern(铁律 36.3 / 40.2)。
    """
    from src.core.output_naming import output_globs_for

    ymd = today.strftime("%Y%m%d")
    # 🔴 2026-10-11:上午场终稿 `endgame_plan-<d>-am-final.md` 也命中 `endgame_plan-<d>-*.md` ⇒ 下午场(尾盘预案)
    #   缺席被上午场产物掩盖,卡三「未产」从来报不出(DEC-279 接缝盘点抓到)。本判据问的是**下午场**,上午场产物不算。
    return any(
        "-am-" not in p.name
        for g in output_globs_for("endgame_plan", ymd)
        for p in _COWORK_OUT.glob(g)
    )


def _pm_desk_alive(today: date_type, now_bj: datetime | None = None) -> bool:
    """下午场执行官在不在场:当日 pm ckpt 最后一次 `HEARTBEAT` 在 `HEARTBEAT_STALE_MIN` 分钟内.

    🔴 2026-10-13(③ 场监控):DEC-283 起下午场是常驻执行官,终稿在尾盘确认之后才写(10-13 14:48:44 · 10-12 14:44)
    ⇒ 14:48:07 建卡时它正在收尾,只认「终稿已落盘」就把在场的执行官印成「尾盘预案(14:00)未产」。
    与夜链状态卡 / 补位槽「主场在跑」同一条线(`night_chain_status.HEARTBEAT_STALE_MIN`)。
    """
    from src.fetch.night_chain_status import HEARTBEAT_STALE_MIN, heartbeat_last_on

    last = heartbeat_last_on("endgame_plan", today, outputs_dir=_COWORK_OUT)
    if last is None:
        return False
    now = now_bj or now_cn()
    return timedelta(0) <= now - last <= timedelta(minutes=HEARTBEAT_STALE_MIN)


# rule:desk.stop_one_effective
def run_close_trigger() -> dict[str, Any]:
    today = today_cn()
    with db_session() as conn:
        all_plans = list_plans_for_date(
            conn, today, statuses=("armed", "triggered", "partial"), include_open_expiry=True
        )
    # 🪦 W5j(2026-11-23):尾盘买入腿 `tail_entry` 与买入预案的尾盘腿不再求值 —— 只剩卖出预案(close / tail_exit 腿)
    plans = [p for p in all_plans if str(p.get("side")) in ("sell", "reduce")]
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_TAIL_LEDGER_LEGS, {"today": today.isoformat()})
        ledger_legs = [dict(r) for r in cur.fetchall()]
    ledger_legs = filter_tail_ledger_legs(ledger_legs)
    _n_ledger = len(ledger_legs)
    # 显式尾盘窗(`t+1_tail`)里的 executable 买腿同样不再求值;观察档买腿照旧出「📍 观察腿到价(信息)」行
    ledger_legs, buy_leg_detail, unknown_side_detail = _split_tail_ledger_legs(ledger_legs)
    buy_ignored = (len(all_plans) - len(plans), len(buy_leg_detail))

    from src.fetch.desk_seat import seat_line, seat_readings

    with db_session() as _sc:
        _seat = seat_readings(_sc, today, "pm")
    seat_row, seat_warn = seat_line(_seat, "下午场")
    endgame_present = not seat_warn

    # ⭐ 2026-08-19 · #76-11 后半补齐:尾盘扳机读**当日 14:33 槽**保险丝(竞价扳机早有,
    #   尾盘一直没有;且尾盘读到的是当日新鲜值,防呆价值更高)。判据单一真相 = auction 的
    #   `_latest_fuse_stampede`(两扳机必须同一个读法,不另抄一份)。
    from src.fetch.auction_trigger import _latest_fuse_stampede

    fuse_stampede = _latest_fuse_stampede()

    codes = sorted({str(p["code"]) for p in plans} | {str(x["code"]) for x in ledger_legs})
    quotes = _fetch_quote_rows(codes) if codes else {}
    prev_amt = _prev_day_amounts(codes, today)
    avg5_amt = _avg5_amounts(codes, today)  # DEC-173 批4 E2 · amount_ratio 分母
    mv = _circ_mv_yi(codes)
    # ⚠️ DEC-173 收尾批 · `position_size` 组合事实(仓位纪律闸类 kill 的唯一输入)。
    # 与行情无关 ⇒ 单独取一次,停牌/无报价日照样能判(否则纪律闸会被一个停牌日静默掉)。
    pos_size = _active_position_sizes(codes)
    from src.fetch.auction_trigger import stock_names

    names = stock_names(codes)

    card_rows: list[str] = []
    stats = {
        "fired": 0,
        "rejected": 0,
        "missing": 0,
        "sell_fired": 0,
        "t1_blocked": 0,
        "advisory_noted": 0,
    }
    card_rows.append(seat_row)

    from src.core.exec_card import render_stop_basis_label, sell_stop_tag
    from src.mcp_servers.trade_plan_tools import leg_checks_with_basis

    def _push_row(
        v: LegVerdict,
        code: str,
        side: str,
        suffix: str = "",
        *,
        tier: str = "executable",
        source_decision_id: object = None,
        mechanical_checks: object = None,
        leg_tag: str = "",
        trigger_id: object = None,
        route_ctx: dict[str, Any] | None = None,
    ) -> None:
        _push_verdict_row(
            v,
            code,
            side,
            suffix,
            tier=tier,
            names=names,
            stats=stats,
            card_rows=card_rows,
            source_decision_id=source_decision_id,
            # DEC-245 8.2 · 卡三每腿印止损口径(有止损价的腿才有意义;无 stop 的价格线腿也印其求值口径)
            # 2026-10-09(检查优化官):时间腿(兑现窗到期 · 只有 days_since_arm 条件)没有止损概念 ⇒ 不印
            #   (原来印「⚠️ 口径未声明 · 按收盘价」= 噪声,读的人会以为那条腿缺了止损声明)
            stop_basis_label=(
                ""
                if _is_time_leg(mechanical_checks) or _is_batch_exit_leg(mechanical_checks)
                else render_stop_basis_label(
                    mechanical_checks, sell_down=side in ("sell", "reduce", "trim")
                )
            ),
            leg_tag=leg_tag,
            mechanical_checks=mechanical_checks,
            trigger_id=trigger_id,
            route_ctx=route_ctx,
        )

    partial = False
    for plan in plans:
        code = str(plan["code"])
        for i, leg in enumerate(plan.get("legs") or []):
            if str(leg.get("leg", "")) not in _TAIL_WINDOW_LEG_KINDS:
                continue
            if _leg_passed_today(leg, today):
                continue  # 同日已 fire 过的腿不重复触发(跨日多日腿仍重核 · 见上方 statuses 注)
            if _is_time_leg(leg.get("mechanical_checks")):  # rule:holding.no_calendar
                with db_session() as conn:
                    record_leg_check(
                        conn,
                        str(plan["plan_id"]),
                        i,
                        result="skip:time_leg_court_only",
                        checked_at_iso=now_cn().isoformat(),
                    )
                continue
            if now_hhmmss() > _HARD_DEADLINE_HHMMSS:
                partial = True
                break
            q = quotes.get(code)
            # 🪦 W5j:`tail_entry` 反炸板防呆(只施于尾盘买入腿)随尾盘买入腿退场删 —— 本循环只剩卖出预案
            facts = build_tail_facts(
                code,
                q,
                prev_amt.get(code),
                mv.get(code),
                avg5_amt.get(code),
                pos_size.get(code),
            )
            # 🔴 DEC-213 §1.1 / PLAN 4.3-4.5(2026-09-03)· **plan 腿也要给时间事实**。
            #   出场结构的**时间腿**(`tail_exit` · `days_since_arm >= realize_window_td`)
            #   住 plan.legs,而这一支原来只喂 `build_tail_facts`(纯行情)——
            #   ⇒ 时间腿会恒 `data_missing`「days_since_arm 实时值缺失」,**到期日永不出卡**。
            #   ledger 腿那一支早就在合并 `build_time_facts`(DEC-175 §6.2),两支口径不一致。
            #   合并是**纯增键**:既有 close 腿的条件一个都不读这两个 metric,行为不变。
            #   `armed_at` 用 plan 的 `trade_date`(= 出场结构随成交落库那天,正是「持有第几天」的零点)。
            v = eval_tail_checks(
                dict(leg.get("mechanical_checks") or {}),
                {**facts, **build_time_facts(plan.get("trade_date"), None, today)},
                fuse_stampede=fuse_stampede,
            )
            with db_session() as conn:
                record_leg_check(
                    conn,
                    str(plan["plan_id"]),
                    i,
                    result=("pass" if v.outcome == "fire" else f"{v.outcome}:{v.reason_code}"),
                    checked_at_iso=now_cn().isoformat(),
                )
            suffix = ""
            if v.outcome == "fire":
                with db_session() as conn:
                    transition_plan(
                        conn, str(plan["plan_id"]), to_status="triggered", actor="close_trigger"
                    )
            _push_row(
                v,
                code,
                str(plan["side"]),
                suffix,
                # #451 · D0 卡面段:段来自这条腿的武装决策
                source_decision_id=plan.get("source_decision_id") or leg.get("source_decision_id"),
                mechanical_checks=leg_checks_with_basis(leg),
                # DEC-283 R9 · 尾盘到价同一张路由表(买入 / 兑现 / 保护卖出腿都先交执行官 · DEC-332 §5.2)
                route_ctx={
                    "origin": str(plan.get("origin") or ""),
                    "plan_id": str(plan.get("plan_id") or ""),
                    "leg": str(leg.get("leg") or ""),
                    "tier": str(leg.get("tier") or "executable"),
                    "arm_side": "buy"
                    if str(plan["side"]) == "buy"
                    else "sell",  # 与 defer_row 的方向文案同口径
                },
            )

    for row in ledger_legs:
        code = str(row["code"])
        q = quotes.get(code)
        facts = build_tail_facts(
            code, q, prev_amt.get(code), mv.get(code), avg5_amt.get(code), pos_size.get(code)
        )
        checks = dict(row.get("mechanical_checks") or {})
        price_fact = facts.get("price")
        if not checks and row.get("value") is not None and price_fact is not None:
            # 纯价格线尾盘腿:below 型 → price ≤ value 触发
            hit = float(price_fact) <= float(row["value"])
            v = LegVerdict(
                "fire" if hit else "reject",
                "price_line",
                f"现价 {price_fact} vs 线 {row['value']}",
            )
        else:
            # ⚠️ DEC-175 §6.2:per-trigger 的时间事实与 per-code 的行情事实合并后再 eval。
            #   T+N 强制回补闸(`days_since_arm >= N`)靠这两个 metric,它们是台账事实,
            #   停牌/无报价日照样成立 —— 与 position_size 同类,不能只在有行情时给。
            v = eval_tail_checks(
                checks,
                {**facts, **build_time_facts(row.get("armed_at"), row.get("fired_at"), today)},
                fuse_stampede=fuse_stampede,
            )
        # W5j 回修 1:方向只认台账层共用判法(与 09:26 · 盘中到价同一个函数 · 「离场」等文案也认 · 「买卖」先剔)
        side = judge_leg_side(row).eval_side
        # 2026-10-09(矩阵 G15):台账腿 14:48 的核对结论落账(没响的那条也看得见「核过 · 为什么没响」)
        with db_session() as conn:
            record_check(
                conn,
                int(row["trigger_id"]),
                f"tail1448_{v.outcome}:{v.reason_code}@{price_fact if price_fact is not None else '—'}",
            )
        if v.outcome == "fire":
            with db_session() as conn:
                # 载体单 armed → triggered 由 `mark_fired` 内统一做(2026-10-09 · 唯一开火函数)
                mark_fired(conn, trigger_id=int(row["trigger_id"]), fired_price=facts.get("price"))
                sync_mirror(conn, code)
        _push_row(
            v,
            code,
            side,
            ledger_row_suffix(row),  # 2026-10-09 ⑥(b):兑现腿并排「目标 X · 到 Y 即卖」
            # PLAN 1.5:tier 从台账原样带上卡面判定层(advisory ⇒ 信息行,不出执行语气)
            tier=str(row.get("tier") or "advisory"),
            # #451 · D0 卡面段(台账腿这一路的武装决策)
            source_decision_id=row.get("source_decision_id"),
            mechanical_checks=row.get("mechanical_checks"),
            # 2026-10-09 ⑥(c):持仓止损腿行首加「🛡️ 持仓止损」(与尾盘买单的「🌙 隔夜止损」分开)
            leg_tag=sell_stop_tag(row) or "",
            trigger_id=row.get("trigger_id"),
            route_ctx={  # DEC-283 R9 · 同一张路由表
                "armed_by": str(row.get("armed_by") or ""),
                "plan_id": str(row["playbook_id"]) if row.get("playbook_id") else None,
                "leg": str(row.get("leg") or ""),
                "tier": str(row.get("tier") or "") or None,
                "arm_side": str(row.get("arm_side") or "") or None,
            },
        )

    try:
        card_rows.extend(_zheng_t_unflattened_rows(today, names))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"close_trigger · 正T 未平仓核对降级 · {type(e).__name__}: {e!s:.120}")
        card_rows.append("⚠️ 正T 未平仓核对失败 · **请手动核对今日是否有日内买入未平**")

    try:
        _multi_ids = [
            str(p["plan_id"])
            for p in plans
            if len(_tail_window_legs_after_first(p.get("legs") or [])) >= 1
        ]
        _fresh: list[dict[str, Any]] = []
        if _multi_ids:
            with db_session() as _c, _c.cursor(row_factory=dict_row) as _cur:
                _cur.execute(
                    "SELECT plan_id, legs FROM trade_plans WHERE plan_id::text = ANY(%s)",
                    (_multi_ids,),
                )
                _fresh = [dict(r) for r in _cur.fetchall()]
        _multi = _fresh
        _checked = [
            p
            for p in _multi
            if any(
                isinstance(lg.get("last_check"), dict)
                and str(lg["last_check"].get("at", ""))[:10] == today.isoformat()
                for lg in _tail_window_legs_after_first(p.get("legs") or [])
            )
        ]
        stats["multileg_plans"] = len(_multi)
        stats["multileg_2nd_leg_checked"] = len(_checked)
        if not _multi:
            card_rows.append(
                "🔎 **多腿单第 2 腿自检:今日无「第 2 腿是尾盘窗腿」的多腿单 ⇒ 本判据无分母**"
                "(这**不等于**修复有效 —— 08-28 那个 P0 至今没有一次生产样本)"
            )
        elif len(_checked) == len(_multi):
            card_rows.append(
                f"✅ **多腿单第 2 腿自检通过**:{len(_multi)} 张多腿单的尾盘窗第 2 腿今日全部被核对过"
                "(08-28 P0 修复首次得到生产验证)"
            )
        else:
            card_rows.append(
                f"🔴 **多腿单第 2 腿自检失败**:{len(_multi)} 张多腿单里只有 {len(_checked)} 张的"
                f"尾盘窗第 2 腿被核对过 ⇒ **08-28 那个 P0 可能回来了**(拆腿防单点执行失败的治法"
                "被状态机抵消 · 见本文件 `run_close_trigger` 抬头)"
            )
    except Exception as e:  # noqa: BLE001 · 自检失败不阻断卡三
        logger.warning(f"close_trigger · 多腿自检降级 · {type(e).__name__}: {e!s:.120}")
        card_rows.append("⚠️ 多腿单第 2 腿自检失败(本日缺位 · 如实报,不是「通过」)")

    card3_ok = _push_card3(today.isoformat(), card_rows, stats, partial)
    logger.info(f"close_trigger · {today} · {stats} partial={partial} · card={card3_ok}")
    result: dict[str, Any] = {
        **stats,
        "partial": partial,
        "endgame_present": endgame_present,
        # W5j · 不再求值的买入预案 / executable 买入尾盘腿条数(如实进回执 · 不上卡)
        "buy_plans_ignored": buy_ignored[0],
        "buy_tail_legs_ignored": buy_ignored[1],
        # W5j 回修 1 · 筛掉的可执行买腿逐条明细 · 方向判不清、按卖出保护腿照常求值的 executable 腿
        "buy_tail_legs_ignored_detail": buy_leg_detail,
        "executable_unknown_side_legs": unknown_side_detail,
    }
    if not card3_ok:
        # AUDIT-2026-08-20 B5:卡三推送失败进 job 返回值 → registry 软失败告警(同卡二)
        result["card3_push_failed"] = True
    return result


#: 🔴 2026-10-18(旧设计残留审计 C-5):正T「当日必平」改读执行官做T 腿 —— DEC-218 D5 删固定价做T 子系统、DEC-288 做T 全交执行官
#:    (两腿走 `record_decision(t_isolated=true)` → `desk_directives`)之后,原读的 `trade_plans.pipeline='intraday_t'` 写方已死
#:    (最后一行 2026-08-25)⇒ 14:30 就绪包 ② 与 14:48 卡三恒报「无未平」(假绿),当日必平这条底线没有任何 0-LLM 兜底。
#: 判据:当日做T **开仓买腿**(同票当日更早没有做T 卖腿 —— 有就是倒T 的接回腿,本身就是平)已有买入成交 ∧ 那笔成交之后当日没有同票卖出成交。
#: 🔴 #1017 评审 M1:作废的指令(执行官撤回 / 被改挂取代)两头都不算 —— 撤回的买腿不列 · 撤回的卖腿不让后来的买腿变成「接回腿」。
#: 🔴 2026-11-11(P5a 评审 · 与 #1158 同病):作战台指令的成交是把**指令自己那条决策**标已执行(`execution_book` 写
#:    `update_log` 的 `dec128_execution` 条目 · 不另起 `decision_class='execution'` 行)⇒ 原来只认另起成交行,直接成交期
#:    (以及 #1158 以来的人工回报)这条提醒看不见任何成交。买腿成交时刻 / 卖腿是否已平都**同时认指令自身成交**
#:    (表达式与 `v_desk_directive_ledger.first_fill_at` 的指令自身那一支同一份 · 被冲正的条目不算)。
_SELF_FILL_AT = (
    "(SELECT min(COALESCE(x->>'executed_at', x->>'recorded_at')::timestamptz) "
    "FROM jsonb_array_elements(COALESCE({d}.update_log, '[]'::jsonb)) x "
    "WHERE {d}.actually_executed IS TRUE AND x->>'audit' = 'dec128_execution' "
    "AND COALESCE(x->>'executed_at', x->>'recorded_at') IS NOT NULL AND x->>'voided_at' IS NULL)"
)
ZHENG_T_OPEN_SQL = f"""
SELECT dd.code, dd.decision_id::text AS decision_id, dd.quick_check, fb.fill_at, h.quantity_shares
FROM desk_directives dd
JOIN decisions d ON d.decision_id = dd.decision_id AND d.t_isolated IS TRUE AND d.voided_at IS NULL
JOIN LATERAL (
    SELECT LEAST(
      (SELECT min(f.created_at) FROM decisions f
        WHERE f.stock_code = dd.code AND f.decision_class = 'execution' AND f.actually_executed IS TRUE
          AND f.action_type::text IN ('buy', 'add', 'add_50', 'add_100', 'conditional_buy')
          AND f.created_at >= dd.created_at AND f.created_at::date = dd.trade_date),
      {_SELF_FILL_AT.format(d="d")}
    ) AS fill_at
) fb ON fb.fill_at IS NOT NULL
LEFT JOIN holdings h ON h.code = dd.code AND h.closed_at IS NULL
WHERE dd.trade_date = %s
  AND dd.action IN ('buy', 'add', 'add_50', 'add_100')
  AND COALESCE(dd.user_response, '') <> 'vetoed'
  AND NOT EXISTS (
    SELECT 1 FROM desk_directives s JOIN decisions sd ON sd.decision_id = s.decision_id AND sd.t_isolated IS TRUE
      AND sd.voided_at IS NULL  -- 🔴 #1017 评审 M1:撤回 / 改挂掉的做T 卖腿不算「更早有卖腿」(否则正T 开仓买腿被当成倒T 接回腿 · 当日必平不提醒)
    WHERE s.trade_date = dd.trade_date AND s.code = dd.code
      AND s.action IN ('sell', 'trim', 'reduce_30', 'reduce_50', 'clear') AND s.created_at < dd.created_at
  )
  AND NOT EXISTS (
    SELECT 1 FROM decisions f2
    WHERE f2.stock_code = dd.code AND f2.decision_class = 'execution' AND f2.actually_executed IS TRUE
      AND f2.action_type::text IN ('sell', 'trim', 'reduce_30', 'reduce_50', 'clear', 'stop_loss')
      AND f2.created_at > fb.fill_at AND f2.created_at::date = dd.trade_date
  )
  AND NOT EXISTS (
    -- 同票当日卖出指令自身已成交(直接成交期的平仓腿 · 不另起成交行)
    SELECT 1 FROM desk_directives s2 JOIN decisions sd2 ON sd2.decision_id = s2.decision_id
    WHERE s2.trade_date = dd.trade_date AND s2.code = dd.code
      AND s2.action IN ('sell', 'trim', 'reduce_30', 'reduce_50', 'clear', 'stop_loss')
      AND {_SELF_FILL_AT.format(d="sd2")} > fb.fill_at
  )
ORDER BY dd.code
"""


def zheng_t_open_rows(conn: Any, today: date_type) -> list[dict[str, Any]]:
    """当日执行官正T 开仓腿已成交而未平的行(14:30 就绪包 ② 与 14:48 卡三同源)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(ZHENG_T_OPEN_SQL, (today,))
        return [dict(r) for r in cur.fetchall()]


def _zheng_t_unflattened_rows(today: date_type, names: dict[str, str]) -> list[str]:
    """今日执行官正T 开仓腿已成交未平 → 逐条上卡三提醒平仓(当日必平 · DEC-288 收口 · 源 `ZHENG_T_OPEN_SQL`)."""
    with db_session() as conn:
        rows = zheng_t_open_rows(conn, today)
    if not rows:
        return []
    # 🔴 2026-09-02 · PLAN 1.18 / DEC-210 · **首元素不能是 `""`**:`CardPayload` 对 `info_lines` 每行硬拒空串,
    #    这个列表会被 `card_rows.extend(...)` 拼进卡三 ⇒ 只要今天有一条正T 腿,整张卡三(14:48 执行卡)推不出去。
    out = ["──── 正T 当日必平核对(执行官做T 腿 · DEC-288)────"]
    for r in rows:
        code = str(r["code"])
        facts = (r.get("quick_check") or {}).get("facts") or {}
        px = facts.get("ref_price")
        sh = facts.get("shares")
        qty = r.get("quantity_shares")
        got = f"@{float(px):.2f}" if px is not None else "价未回填"
        size = f" · 买腿 {float(sh):.0f} 股" if sh is not None else ""
        hold = f" · 现持 {float(qty):.0f} 股" if qty is not None else ""
        out.append(
            f"🔻【必平】{code} {names.get(code, '')} · 今日正T 已买入 {got}{size}{hold}\n"
            f"   → **15:00 前卖出等量**(卖昨仓 · T+1:今日买入的那部分不可卖)"
            f" · 不平则日内成本优化变隔夜加仓,尾部翻倍(指令 {str(r['decision_id'])[:8]})"
        )
    return out


def _is_executable_buy_tail_leg(row: dict[str, Any]) -> bool:
    """14:48 台账腿里要退场的 executable **买入**腿(W5j · 纯函数)= 台账层共用判法 `judge_leg_side(row).retired_buy`.

    W5j 回修 1:原 `_sell_leg`(文案判法不剔「买卖」、不认「离场」)删,三个扫描器同一个函数;观察档腿不算(照旧出信息行)。"""
    return bool(judge_leg_side(row).retired_buy)


def _split_tail_ledger_legs(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """14:48 台账腿分三份(纯函数 · W5j 回修 1):(照常求值的, 筛掉的可执行买腿明细, 方向判不清的 executable 腿明细).

    写方已不产 executable 买腿 ⇒ 出现即异常:每条一行 warning 进明细(取的都是 `status='armed'` · 没有已 fired 的)。
    方向判不清(文案与 `arm_side` 都缺)的 executable 腿不筛,按卖出保护腿求值(过 T+1 闸),同样一行 warning。
    """
    keep: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    for row in rows:
        v = judge_leg_side(row)
        brief = {
            "trigger_id": row.get("trigger_id"),
            "code": str(row.get("code") or ""),
            "armed_by": str(row.get("armed_by") or ""),
            "leg": str(row.get("leg") or ""),
            "action": str(row.get("action_on_fire") or "")[:40],
        }
        if v.retired_buy:
            dropped.append(brief)
            logger.warning(
                f"close_trigger · 筛掉可执行买腿 #{brief['trigger_id']} {brief['code']} armed_by={brief['armed_by']} "
                f"leg={brief['leg'] or '—'} 文案「{brief['action']}」(写方已不产 executable 买腿 ⇒ 出现即异常 · W5j)"
            )
            continue
        if v.side == "unknown" and str(row.get("tier") or "advisory") == "executable":
            unknown.append(brief)
            logger.warning(
                f"close_trigger · executable 腿方向判不清 #{brief['trigger_id']} {brief['code']} "
                f"armed_by={brief['armed_by']}(文案与 arm_side 都缺)⇒ 不筛 · 按卖出保护腿求值(W5j 回修 1)"
            )
        keep.append(row)
    return keep, dropped, unknown


def _push_card3(today_iso: str, rows: list[str], stats: dict[str, int], partial: bool) -> bool:
    # 2026-08-20(AUDIT B1/B5):改走 send_card_with_history 落 alert_history 台账(同卡二)
    try:
        from src.feishu.alerts import send_card_with_history
        from src.feishu.cards import CardPayload

        n_act = stats["fired"] + stats["sell_fired"]
        tag = " · ⚠部分核对(14:50 deadline)" if partial else ""
        payload = CardPayload(
            template="H",  # 执行类(卡三=照做窗口 · DEC-200 §5.6b)
            urgency="urgent" if n_act else "normal",
            title=f"🔔 尾盘扳机 14:48 · {today_iso} · 激活 {n_act}{tag}"[:200],
            info_lines=rows[:40] if rows else ["今日无尾盘窗预案 · 0 条腿核对(如实)"],
            guidance=[
                "到价腿(含止损)一律先交执行官裁(DEC-332)· 深市 14:57 起收盘集合竞价不可撤单",
                "买入行已附隔夜三项(止损线/事件旗/历史隔夜溢价)· 卖出行注意 T+1:昨仓可卖今仓不可",
                "执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332) · 当日未成交 15:00 失效 · 现在是记账期 —— 真实下单在用户",
            ],
            project_action_block=(
                "⚡ 有疑问进 Claude Code「盘中作战台」(Code 标签页新会话说「开作战台」) · 输入「尾盘扳机结果核对:"
                "对激活/未触发行给出预案 decision_id 级追溯与执行官裁定复核」(用户在作战台提意见:执行官先自己判断 · 一致即执行 · 分歧先说建议 ·用户坚持即照办)"
            ),
            priority="urgent" if n_act else "normal",
        )
        return send_card_with_history(payload, f"trigger_card3:{today_iso}") == "sent"
    except Exception as e:  # noqa: BLE001
        logger.error(f"close_trigger · 卡三推送失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


#: 第几次响仍未成交 ⇒ 进庭必办(🔴 DEC-211 §1.2)。
#: 为什么是 3:复位是**机械**动作(把腿放回去等下一次),它治的是「响过一次就被判死」;
#: 但连续三次响到价而没成交,说明问题不在机械层而在判断层(价写错了 / 前提没了 /
#: 人根本不想执行这一笔)—— 那是庭的活,机器再复位第四次只是把同一个问题推到明天。
#: ⚠️ 阈值改动 = 改「机器什么时候闭嘴、让人来」这条边界,需当场拍板(铁律 11)。
_REARM_COURT_THRESHOLD = 3


def _note_rearm_failed(swept: dict[str, Any], p: dict[str, Any], seg: str, e: Exception) -> None:
    """W5n 第二轮 S3 · ④ / ④b 逐单复位失败的留痕:CRITICAL 一行 + 计进清扫回执(该单已回滚到复位前)."""
    swept["rearm_failed"] += 1
    swept["rearm_failed_plans"].append(f"{p.get('code')}:{str(p.get('plan_id'))[:8]}")
    logger.critical(
        f"plan_sweep {seg} 复位失败 · {p.get('code')} {p.get('side')} plan={p.get('plan_id')} · 本单回滚到复位前"
        f"(腿未重挂 · 单状态不变)· 其余单与后续各段照跑 · {type(e).__name__}: {e!s:.200}"
    )


def _rearm_plan_legs(
    conn: Any, plan_id: str, today: date_type, *, since: date_type | None = None
) -> dict[str, int]:
    """日终复位:把 plan 名下**本轮已 fired** 的腿按原价重武装成新腿,并把 `legs[].trigger_id` 指过去.

    🪦 W5j(2026-11-23):调用方 ④ / ④b 的选单只取**卖出单**(买入单不再复位 · 夜里不再出买单)⇒ 本函数只剩卖出半在调。

    🔴 2026-10-09(「腿 × 情况」矩阵 G8)· 只复位**本轮**响过、且**没被人 / 庭裁成不重挂**的腿:
    ① `since`(本轮触发日)给了 ⇒ 只取 `fired_at::date >= since` 的腿 —— 原写法取这张单名下**全部历史上**
       fired 的腿,前几轮早已被复位过(新腿接班)的老腿每轮都被翻出来再 `_arm_one` 一遍;
    ② `court_ruling_kind ∈ {dispose, hold_as_is}` 的腿不复位 —— 人裁章写着「销账 / 维持不产生新腿」,
       复位它 = 把一条人已撤掉的腿复活(10-08 夜用户撤 XXXXXX #1603(略)· 同单 #2331 若哪天
       响了没卖,原写法会把 #1603 一起重挂回去)。
    ③ 成交消耗过的腿(处置章 `fill:` 前缀 · 矩阵 G13)不复位 —— 那一份已经买到 / 卖掉了,复活它 = 对同一份再推一张执行卡。

    🔴 DEC-211 §1.2 / PLAN 2.6 · 治「死腿活单」的另一半。

    ## 为什么是**新腿**而不是把老腿改回 armed

    老腿 `fired` 是**既成事实**:它响过、响在哪个价、当天没成交,这一行是反事实账本
    (`playbook_outcomes` 的 `not_executed` / `fired_price_slip` 都靠它)。把它改回 armed
    等于篡改历史,而且 `fired_at` / `disposed_at` 两格会自相矛盾。
    ⇒ 老腿留在原地当历史,新腿承接下一次盯盘,`rearm_count` 记这是第几次
    (`last_fired_on` 记老腿响在哪天 —— 新腿的 `fired_at` 是 NULL,不留这一格就查不出
    「它上次是什么时候响的」)。

    ## 幂等键不会撞

    唯一键 `uq_trigger_ledger_armed_identity` 是 **partial index `WHERE status='armed'`**,
    老腿已是 `fired` ⇒ 不在索引里 ⇒ `_arm_one` 走 INSERT 出新 `trigger_id`(正是要的)。

    🔴 **但同身份可能被别的单占着**:若另一张单已有一条 `armed` 腿身份完全相同
    (code, armer, type, side, leg),`_arm_one` 会 ON CONFLICT **改写那一行的价与到期**
    —— 那是偷别人的腿,比不复位坏得多。故先查一次,身份被别的 plan 占用就**跳过**并计数,
    交给 `dup_carrier_same_source` / `orphan_leg` 那两项去报(宁可少复位一条,不许改写别人的腿)。

    返回 {rearmed, identity_taken, max_rearm}。
    """
    import json as _json

    out = {"rearmed": 0, "identity_taken": 0, "max_rearm": 0}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT trigger_id, code, trigger_type, value, confirm, expiry, action_on_fire,
                   armed_by, source_decision_id, tier, suggested_position_pct, stop_price,
                   valid_window, mechanical_checks, track, leg, arm_side, template_id,
                   pipeline, rearm_count, fired_at::date AS fired_on
            FROM trigger_ledger
            WHERE playbook_id = %s::uuid AND status = 'fired'
              AND (%s::date IS NULL OR fired_at::date >= %s::date)
              AND COALESCE(court_ruling_kind, '') NOT IN ('dispose', 'hold_as_is')
              AND COALESCE(disposed_action, '') NOT LIKE %s
            ORDER BY trigger_id
            """,
            (plan_id, since, since, f"{FILL_CONSUMED_PREFIX}%"),
        )
        fired_legs = [dict(r) for r in cur.fetchall()]
    if not fired_legs:
        return out

    for g in fired_legs:
        with conn.cursor(row_factory=dict_row) as cur:
            # 身份占用预检(见 docstring):同身份的 armed 行若属于**别的** plan,一律不碰
            cur.execute(
                """
                SELECT trigger_id, playbook_id FROM trigger_ledger
                WHERE status = 'armed' AND code = %s AND armed_by = %s
                  AND trigger_type = %s AND arm_side = %s AND COALESCE(leg, '') = COALESCE(%s, '')
                """,
                (g["code"], g["armed_by"], g["trigger_type"], g["arm_side"], g["leg"]),
            )
            taken = cur.fetchone()
        if taken is not None and str(taken.get("playbook_id") or "") != plan_id:
            out["identity_taken"] += 1
            logger.warning(
                f"rearm_identity_taken · {g['code']} #{g['trigger_id']} 的身份被 "
                f"#{taken['trigger_id']}(plan={taken.get('playbook_id')})占着 ⇒ 跳过复位 · "
                "偷别人的腿比不复位坏(DEC-211 §1.2 · 交 dup_carrier_same_source 报)"
            )
            continue
        new_id = _arm_one(
            conn,
            code=str(g["code"]),
            trigger_type=str(g["trigger_type"]),
            value=float(g["value"]) if g.get("value") is not None else None,
            confirm=g.get("confirm"),
            # 腿 expiry := plan.expiry 由 2.7 的寿命合一保证;这里原样沿用老腿那一格
            expiry=g["expiry"].isoformat() if g.get("expiry") else None,
            action_on_fire=g.get("action_on_fire"),
            armed_by=str(g["armed_by"]),
            source_decision_id=(
                str(g["source_decision_id"]) if g.get("source_decision_id") else None
            ),
            tier=str(g.get("tier") or "advisory"),
            suggested_position_pct=(
                float(g["suggested_position_pct"])
                if g.get("suggested_position_pct") is not None
                else None
            ),
            stop_price=float(g["stop_price"]) if g.get("stop_price") is not None else None,
            valid_window=g.get("valid_window"),
            mechanical_checks=(
                g["mechanical_checks"] if isinstance(g.get("mechanical_checks"), dict) else None
            ),
            track=g.get("track"),
            leg=g.get("leg"),
            # DEC-211 §1.2 / PLAN 2.7:复位出来的仍是**本单的腿**,寿命归 plan
            # (不加这一句会被 5 交易日上限截短 ⇒ 腿又比单先死)
            plan_governed=True,
            # DEC-278 ⑭:同一张单同一条腿的复位,继承原档位、不占 executable 买腿上限(上限只管新信号)
            cap_exempt=True,
        )
        n = int(g.get("rearm_count") or 0) + 1
        out["max_rearm"] = max(out["max_rearm"], n)
        with conn.cursor() as cur:
            # 血缘四格随腿走(同 `record_trade_plan_impl` 落腿后那条 UPDATE 的形制)
            cur.execute(
                "UPDATE trigger_ledger SET playbook_id=%s::uuid, leg=%s, template_id=%s, "
                "pipeline=%s, rearm_count=%s, last_fired_on=%s WHERE trigger_id=%s",
                (
                    plan_id,
                    g.get("leg"),
                    g.get("template_id"),
                    g.get("pipeline") or "v3",
                    n,
                    g.get("fired_on"),
                    new_id,
                ),
            )
            # `legs[].trigger_id` 指新腿 —— 不改这一格,plan 就带着一条死腿显示 armed
            # (`dead_leg_live_plan` 那一项治的正是这个形态)。
            cur.execute(
                "UPDATE trade_plans SET legs = %s::jsonb, updated_at=now() WHERE plan_id=%s::uuid",
                (
                    _json.dumps(
                        _repoint_leg(conn, plan_id, int(g["trigger_id"]), int(new_id)),
                        ensure_ascii=False,
                    ),
                    plan_id,
                ),
            )
        out["rearmed"] += 1
    return out


def _repoint_leg(conn: Any, plan_id: str, old_id: int, new_id: int) -> list[dict[str, Any]]:
    """把 `trade_plans.legs` 里指向 `old_id` 的那一项改指 `new_id`(纯读改 · 调用方负责写回)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT legs FROM trade_plans WHERE plan_id=%s::uuid", (plan_id,))
        row = cur.fetchone()
    legs = list((row or {}).get("legs") or [])
    for leg in legs:
        if isinstance(leg, dict) and int(leg.get("trigger_id") or -1) == old_id:
            leg["trigger_id"] = new_id
            # 留痕:这一格被复位改指过(审计从 plan 侧也看得见,不用去翻 ledger)
            leg["rearmed_from"] = old_id
    return legs


def _push_rearm_court_card(today: date_type, rows: list[dict[str, Any]]) -> bool:
    """第 3 次响仍未成交 ⇒ 进庭必办卡(🔴 DEC-211 §1.2 · 机器闭嘴让人来的那条边界).

    复位是机械动作,它治的是「响过一次就被判死」;但连续三次响到价而没成交,问题不在机械层
    —— 价写错了 / 前提没了 / 人根本不想执行这一笔,三种都只有庭能裁。
    ⚠️ 本卡**不撤单**(撤销权在庭 · 哲学 1):它只把「机器已经复位三次了」这个事实推到眼前。
    """
    try:
        from src.feishu.alerts import _safe_send, _should_send
        from src.feishu.cards import CardPayload

        alert_key = f"rearm_court_escalate:{today.isoformat()}"
        if not _should_send(alert_key):
            return False
        lines = [
            f"{r['code']} · {r['side']} · plan {str(r['plan_id'])[:8]} · "
            f"第 {r['rearm_count']} 次响仍未成交 · 首次触发 {r['td']} · 单到期 {r['expiry']}"
            for r in rows[:20]
        ]
        if len(rows) > 20:
            lines.append(
                f"……共 {len(rows)} 张("
                f"`SELECT * FROM trade_plans WHERE ring_count >= {_REARM_COURT_THRESHOLD}` 可查全量)"
            )
        payload = CardPayload(
            template="D",  # 台账/纪律类(非到价机会卡 · DEC-200 §5.6)
            urgency="normal",
            title=f"⚖️ 复位 {_REARM_COURT_THRESHOLD} 次仍未成交 · {len(rows)} 张进庭必办(DEC-211)",
            info_lines=lines
            + [
                "── 为什么推这张 ──",
                "15:25 日终复位把「响过没成交」的单放回 armed 等下一次(DEC-211 撤了「当日判死」);"
                f"但连续 {_REARM_COURT_THRESHOLD} 次响到价都没成交,问题不在机械层。",
            ],
            guidance=[
                "庭三选一:改价重挂(触发价写错了)/ court_dispose 收口(前提没了)/ "
                "显式认定「就是不打算执行这一笔」并写进 court_ruling",
                "机器不会替你撤(撤销权在庭 · 哲学 1)· 不处置就继续每天复位到单子到期",
            ],
            project_action_block=(
                "⚖️ **复位三次仍未成交**(DEC-211 §1.2)· 打开 Claude Code「投研对话」(Code 标签页新会话说「开投研对话」) · "
                "输入「列出 trade_plans.ring_count>=3 的预案并逐张给三选一处置(改价 / court_dispose / 显式不执行)」"
            ),
            priority="normal",
        )
        return _safe_send(payload, alert_key) == "sent"
    except Exception as e:  # noqa: BLE001 · 推卡失败不拖垮清扫主体(同 _push_card3 纪律)
        logger.error(f"close_trigger · 复位进庭卡推送失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


# ════════════════════ 15:25 清扫(单事务 · R1 矛盾 #12 合并) ════════════════════


def run_plan_sweep(injected_conn: Any | None = None) -> dict[str, Any]:
    """injected_conn 仅供集成测试注入 china_invest_test 直连(铁律 26 同构);生产走 pool"""
    today = today_cn()
    if injected_conn is not None:
        return _sweep_with_conn(injected_conn, today)
    with db_session() as conn:
        return _sweep_with_conn(conn, today)


def _sweep_with_conn(conn: Any, today: date_type) -> dict[str, Any]:
    swept: dict[str, Any] = {
        "fired_disposed": 0,
        "unchecked": 0,
        "expired": 0,
        "legs_disarmed": 0,
        # 0140 阶段 2 线A · 回收 job 两项(见 §④ §⑤)
        "stuck_triggered_expired": 0,
        "expiry_resynced": 0,
        # 🔴 DEC-211 §1.2 日终复位(§④)· 修了要能看见(机器①):复位几张 / 重武装几条 /
        #    身份被占跳过几条 / 第 3 次响进庭几张
        "triggered_reset": 0,
        # 2026-10-09 · 「腿 × 情况」矩阵:同向成交盖章 · 观察腿复位(G2)
        "fired_disposed_executed": 0,
        "armed_plan_legs_rearmed": 0,
        "legs_rearmed": 0,
        "rearm_identity_taken": 0,
        "rearm_escalated": 0,
        # W5n 第二轮 S3:④ / ④b 逐单复位失败(该单回滚到复位前 · 其余单与后续各段照跑)
        "rearm_failed": 0,
        "rearm_failed_plans": [],
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT tl.trigger_id, tl.code,
                   EXISTS ({_SQL_SAME_SIDE_EXEC_ON_DAY.format(side="tl.arm_side", code="tl.code")})
                   AND NOT EXISTS (
                       SELECT 1 FROM trigger_ledger o
                       WHERE tl.playbook_id IS NOT NULL AND o.playbook_id = tl.playbook_id
                         AND o.trigger_id <> tl.trigger_id
                         AND ((o.disposed_action LIKE %(fill_like)s AND o.disposed_at::date = %(d)s)
                              OR (o.status = 'disarmed' AND o.disarm_reason LIKE %(fill_like)s
                                  AND o.last_check_at::date = %(d)s))) AS executed
            FROM trigger_ledger tl
            WHERE tl.status='fired' AND tl.disposed_at IS NULL
              AND tl.fired_at::date = %(d)s
            """,  # noqa: S608 · 拼接项是模块级常量模板(无用户输入)
            {
                "d": today,
                "buy_acts": list(EXEC_BUY_ACTIONS),
                "sell_acts": list(EXEC_SELL_ACTIONS),
                "fill_like": f"{FILL_CONSUMED_PREFIX}%",
            },
        )
        fired_rows = [dict(r) for r in cur.fetchall()]
    for r in fired_rows:
        tag = "eod_sweep:executed" if r.get("executed") else "eod_sweep:not_executed"
        if mark_disposed(conn, trigger_id=int(r["trigger_id"]), disposed_action=tag):
            swept["fired_disposed"] += 1
            if r.get("executed"):
                swept["fired_disposed_executed"] += 1
            sync_mirror(conn, str(r["code"]))

    # ② plans 到期:armed 且全腿无核对痕迹 → unchecked;其余 → expired
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT tp.plan_id, tp.status, tp.legs FROM trade_plans tp
            WHERE tp.expiry <= %s
              AND tp.status IN ('provisional','born','armed','triggered','partial')
              -- 🔴 W5n 回修 R7(C11)/ S1(C13):持有期保护腿不过期 ⇒ 卖出侧单 ∧ 名下有持有期保护腿(armed,或今天响了
              --    没成交)⇒ 不选(不判 expired · 也不判 unchecked · 撤腿段因此不碰它的腿 · 16:20 逐日顺延)
              AND NOT {_held_sell_plan_sql(_day_literal(today))}
            """,  # noqa: S608 · 拼接项是模块级常量与 date 字面量(无用户输入)
            (today,),
        )
        due = [dict(r) for r in cur.fetchall()]
    for p in due:
        legs = p.get("legs") or []
        never_checked = all("last_check" not in (leg or {}) for leg in legs)
        if p["status"] == "armed" and never_checked and _has_trigger_window_leg(legs):
            ok = transition_plan(conn, str(p["plan_id"]), to_status="unchecked", actor="eod_sweep")
            swept["unchecked"] += 1 if ok else 0
        else:
            ok = transition_plan(conn, str(p["plan_id"]), to_status="expired", actor="eod_sweep")
            swept["expired"] += 1 if ok else 0

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT plan_id, code, side, expiry, triggered_at::date td,
                   COALESCE(ring_count, 0) AS ring_count,
                   -- 🔴 W5n 回修 R7(C11):持有期保护腿不过期 ⇒ 到期的 triggered 单若豁免,不判 expired(照常复位)
                   (SELECT {_held_sell_plan_sql(_day_literal(today))} FROM trade_plans tp
                     WHERE tp.plan_id = trade_plans.plan_id) AS held_exempt
            FROM trade_plans
            WHERE status = 'triggered'
              -- 🪦 W5j(2026-11-23):买入单不再日终复位(夜里不再出买单 · 夜链停摆的 11-19、11-20 买腿照旧被复位到价)
              AND side IN ('sell', 'reduce')
              AND triggered_at IS NOT NULL AND triggered_at::date <= %s
              -- 🔴 2026-10-09(矩阵 G11):只认**同方向**成交 —— 原判据「这只票有任何成交」会让当日反方向成交
              --    (卖腿响了、人当天在买)把这张单卡在 triggered 直到到期、腿不复位
              AND NOT EXISTS (
                  SELECT 1 FROM decisions d
                  WHERE d.stock_code = trade_plans.code
                    AND d.decision_class = 'execution' AND d.actually_executed
                    AND d.decision_date::date >= trade_plans.triggered_at::date
                    AND d.action_type::text = ANY(CASE WHEN trade_plans.side IN ('buy', 'add')
                                                 THEN %s::text[] ELSE %s::text[] END))
            """,
            (today, list(EXEC_BUY_ACTIONS), list(EXEC_SELL_ACTIONS)),
        )
        stuck = [dict(r) for r in cur.fetchall()]
    escalate: list[dict[str, Any]] = []
    reset_ids: set[str] = set()  # ④ 本轮已复位的单 ⇒ ④b 不再碰(否则同一次响被数两遍)
    for p in stuck:
        # 🔴 W5n 第二轮 S3:逐单 savepoint —— 一张单复位炸了(如遗留买入腿型的可执行腿被 `_arm_one` 拒收)只回滚这一张
        #    (单留在复位前的状态),CRITICAL 留痕并计进回执 `rearm_failed`;其余单与后续各段(④.5 · 撤腿 · ⑤ …)照跑。
        #    原来一张单抛错 ⇒ 整趟 15:25 清扫中断、全部回滚。
        try:
            with conn.transaction():
                # ⚠️ 不叫 `due` —— §② 已用它装「到期待处理的单」那个 list(同名会静默换掉类型)
                is_due = (
                    p.get("expiry") is not None
                    and p["expiry"] <= today
                    and not p.get("held_exempt")
                )  # W5n 回修 R7:持有期保护腿豁免的单不判到期(照常复位)
                if is_due:
                    # 寿命到了 —— 这才是 expired 该发生的时候。
                    # ⚠️ **正常情况下走不到这里**:②(`expiry <= today` ∧ status 含 triggered)跑在前面,
                    #    已经把到期的单收成 expired 了。留这一支是**兜底 + 判据自洽**:
                    #    ① `expiry IS NULL` 的行 ② 不选(`NULL <= today` 是 NULL),本支也不会误复位它;
                    #    ② 万一将来有人改窄了 ②,本支保证「到期的单绝不会被复位续命」这条不塌。
                    #    ⇒ `stuck_triggered_expired` 长期读 0 是**预期**;读到非 0 说明 ② 漏了,该去看 ②。
                    if transition_plan(
                        conn, str(p["plan_id"]), to_status="expired", actor="eod_sweep"
                    ):
                        swept["stuck_triggered_expired"] += 1
                        logger.warning(
                            f"stuck_triggered_expired · {p['code']} {p['side']} plan={p['plan_id']} "
                            f"({p['td']} 触发未成交 · expiry {p['expiry']} 已到)→ expired"
                        )
                    continue
                if not transition_plan(
                    conn, str(p["plan_id"]), to_status="armed", actor="eod_sweep"
                ):
                    continue
                reset_ids.add(str(p["plan_id"]))
                rearmed = _rearm_plan_legs(conn, str(p["plan_id"]), today, since=p.get("td"))
                ring = int(p.get("ring_count") or 0) + 1
                with conn.cursor() as _cur:
                    _cur.execute(
                        "UPDATE trade_plans SET ring_count = %s WHERE plan_id = %s",
                        (ring, str(p["plan_id"])),
                    )
                swept["triggered_reset"] += 1
                swept["legs_rearmed"] += rearmed["rearmed"]
                swept["rearm_identity_taken"] += rearmed["identity_taken"]
                sync_mirror(conn, str(p["code"]))
                logger.warning(
                    f"triggered_reset · {p['code']} {p['side']} plan={p['plan_id']} "
                    f"({p['td']} 触发未成交 · expiry {p['expiry']} 未到)→ armed · "
                    f"腿重武装 {rearmed['rearmed']} 条 · 单级第 {ring} 次响 "
                    f"(腿级 max_rearm={rearmed['max_rearm']} · 窗口腿无台账行时恒 0,故阈值读单级)"
                    f"(DEC-211 §1.2 日终复位 · 撤 DEC-187 §④「当日判死」)"
                )
                if ring >= _REARM_COURT_THRESHOLD:
                    escalate.append({**p, "rearm_count": ring})
        except Exception as e:  # noqa: BLE001 · 逐单隔离:一张单的失败不拖垮整趟清扫
            _note_rearm_failed(swept, p, "④", e)
    # ══ ④b 单仍 armed、名下腿今天响了没成交 ⇒ 同样复位(2026-10-09 ·「腿 × 情况」矩阵 G2)═══════════
    #   ④ 只找 `triggered` 的单,而单只在 **executable** 腿响时翻 triggered(`mark_fired` · 信息卡不动单)。
    #   庭的腿被降成 advisory(DEC-272 ③ 只挂突破 / DEC-273 Q2 ≥3 板回踩 / 夜闸簇判派发 / D2 不合格)之后响了:
    #   单仍 armed、腿 fired → ① 盖 not_executed → 无人复位 ⇒ 这张单带着死腿挂到到期(10-08 002866 #2702 ·
    #   19:15 `dead_leg_live_plan` 报的正是这个形状)。DEC-211 §1.2「plan 未到期 ⇒ 腿原价重武装」不分 tier。
    #   单状态不动(不冒充「响过执行卡」)· 响数照记在单上(≥3 次同样推庭必办)。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT DISTINCT tp.plan_id, tp.code, tp.side, tp.expiry, COALESCE(tp.ring_count, 0) AS ring_count
            FROM trade_plans tp
            JOIN trigger_ledger tl ON tl.playbook_id = tp.plan_id
            -- 🔴 2026-10-09(矩阵 G13):partial 单(分批单成交了一份)的余腿响了没成交,同样复位
            WHERE tp.status IN ('armed', 'partial') AND tp.expiry > %s
              -- 🪦 W5j:买入单名下响了没成交的腿不再复位(同 ④)
              AND tp.side IN ('sell', 'reduce')
              AND tl.status = 'fired' AND tl.fired_at::date = %s
              AND tl.disposed_action = 'eod_sweep:not_executed'
              AND COALESCE(tl.court_ruling_kind, '') NOT IN ('dispose', 'hold_as_is')
            """,
            (today, today),
        )
        armed_fired = [dict(r) for r in cur.fetchall()]
    for p in armed_fired:
        if str(p["plan_id"]) in reset_ids:
            continue
        try:  # W5n 第二轮 S3:逐单 savepoint(同 ④)
            with conn.transaction():
                rearmed = _rearm_plan_legs(conn, str(p["plan_id"]), today, since=today)
                if not rearmed["rearmed"]:
                    continue
                ring = int(p.get("ring_count") or 0) + 1
                with conn.cursor() as _cur:
                    _cur.execute(
                        "UPDATE trade_plans SET ring_count = %s WHERE plan_id = %s",
                        (ring, str(p["plan_id"])),
                    )
                swept["armed_plan_legs_rearmed"] += rearmed["rearmed"]
                swept["rearm_identity_taken"] += rearmed["identity_taken"]
                sync_mirror(conn, str(p["code"]))
                logger.warning(
                    f"armed_plan_rearm · {p['code']} {p['side']} plan={p['plan_id']} · 单仍 armed、名下腿今日响未成交 ⇒ "
                    f"腿重武装 {rearmed['rearmed']} 条 · 单级第 {ring} 次响(DEC-211 §1.2 · 矩阵 G2)"
                )
                if ring >= _REARM_COURT_THRESHOLD:
                    escalate.append({**p, "td": today, "rearm_count": ring})
        except Exception as e:  # noqa: BLE001 · 逐单隔离:一张单的失败不拖垮整趟清扫
            _note_rearm_failed(swept, p, "④b", e)
    swept["rearm_escalated"] = len(escalate)
    if escalate:
        _push_rearm_court_card(today, escalate)

    # ══ ④.5 DEC-214 C-4(2026-09-03 · PLAN 5.5)· 庭缺席日机械终态 ══════════════
    #   承诺已到期而今日无人裁 ⇒ 载体单收成 `expired_recourt_pending`(**是终态**)。
    # 🔴 **必须排在 ③ 撤腿之前**,理由与下面 ③ 那段一字不差:排在后面的话,
    #   今天新收成终态的单,它名下的活腿要等到**明天**才 disarm —— 中间隔着一整个夜链
    #   与次日竞价窗,一条承诺已经失败的腿还在扫描面上继续推卡。
    #   (`expired_recourt_pending` 已进 ③ 的状态列表,所以放这里就能当天撤干净。)
    # ⚠️ 失败不阻断 sweep 主体,但必须留痕 —— 静默失败的机械终态与「今天没有到期的」
    #   在账面上长得一模一样(铁律 43.1 最毒形态)。
    try:
        swept.update(sweep_expired_recourt_pending(conn, today))
    except Exception as e:  # noqa: BLE001
        swept["expired_recourt_pending_error"] = f"{type(e).__name__}: {e!s:.150}"
        logger.error(
            f"expired_recourt_pending sweep 失败(不阻断 sweep 主体 · **本日机械终态缺位**)· "
            f"{type(e).__name__}: {e}"
        )

    # ③ ledger 联动:expired 预案名下的活腿 → disarmed
    # 🔴 DEC-211 §1.2 / PLAN 2.6(2026-09-02)· **本段从 ④ 之前挪到 ④ 之后**:
    #   ④ 现在会把「到期的 triggered 单」判 expired(复位只给未到期的),
    #   ③ 若仍跑在前面,那批当天新 expired 的单名下活腿要等到**明天**才 disarm
    #   —— 中间隔着一整个夜链与次日竞价窗,腿还在扫描面上 = 授权链已断的单继续推卡。
    #   反方向没有代价:被 ④ 复位回 armed 的单不在 ('expired','unchecked','vetoed') 里,
    #   本段一个字都不会碰它们。
    # ⚠️ 批2 B-4:含 `pending_arm`(未放行预案的腿)—— 漏掉它 = 那条腿永远到不了终态,
    #   直接违反「决议必达终态」。读方仍只认 'armed',终态写方必须两个都收。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            UPDATE trigger_ledger tl
            SET status='disarmed', disarm_reason='eod_sweep:plan_expired(DEC-171 批2)'
            WHERE tl.{LIVE_OR_PENDING_SQL} AND tl.playbook_id IS NOT NULL
              -- 🔴 DEC-214 C-4(2026-09-03):加 expired_recourt_pending ——
              --    承诺到期 = 兑现失败,那条腿**不该再 fire**;不加的表现是
              --    「到期了还在推卡」,与 C-4 直接矛盾。
              -- ⚠️ 这里**故意没有 `executed`**(成交单的腿另有归宿),别顺手补齐成全终态集。
              AND EXISTS (SELECT 1 FROM trade_plans tp
                          WHERE tp.plan_id = tl.playbook_id
                            AND tp.status IN ('expired','unchecked','vetoed',
                                              'expired_recourt_pending'))
            RETURNING tl.code
            """  # noqa: S608 · 拼接项是本仓模块级常量(非用户输入 · 无注入面)
        )
        touched = sorted({str(r["code"]) for r in cur.fetchall()})
    swept["legs_disarmed"] = len(touched)
    for code in touched:
        sync_mirror(conn, code)

    # ══ ⑤ 载体单不得死在活腿之前(0140 不变量① · 收盘兜底断言)═══════════════
    #
    # 写入点已经在同步(`amend_armed` 改期后调 `sync_plan_expiry`),本条是**兜底 + 可观测**:
    # 修了要能看见(机器①)。
    #
    # 🔴 **只查 `g.expiry > p.expiry` 这一个方向。** 反方向(腿短于单)是
    #    `_cap_executable_expiry` 的 `min(武装方给的, 武装日 + 5 交易日)` 上限,**正常形态** ——
    #    真核 @2026-08-16 那「5 条不一致」全部是它(executable 腿 armed+5 交易日),
    #    把它当漂移去「对齐」,等于把法庭定到 09-11 的预案砍成 08-19。
    #    ⚠️ 我的第一版就是双向的,ship 前被实测拦下。**别改回去。**
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT DISTINCT p.plan_id, p.code, p.expiry::date p_exp, max(g.expiry)::date g_exp
            FROM trade_plans p JOIN trigger_ledger g ON g.playbook_id = p.plan_id
            WHERE p.status = ANY(%s) AND g.status IN ('armed','pending_arm')
              AND g.expiry > p.expiry
            GROUP BY p.plan_id, p.code, p.expiry
            """,
            (list(LIVE_STATUS),),
        )
        drifted = [dict(r) for r in cur.fetchall()]
    for p in drifted:
        newv = sync_plan_expiry(conn, str(p["plan_id"]))
        if newv:
            swept["expiry_resynced"] += 1
            logger.warning(
                f"plan_outlived_by_leg · {p['code']} plan={p['plan_id']} "
                f"单 {p['p_exp']} < 活腿 {p['g_exp']} ⇒ 已抬至 {newv} · "
                f"不阻止 ISSUE-46 那种「单先死、腿被连带 disarm」(XXXXXX core 仓半天无保护)"
            )

    swept["superseded_marked"] = mark_superseded_duplicate_plans(conn)


    # ══ ⑨ DEC-203 时间止损:兑现承诺到期 → 按 basis 分流推 event_inbox(**只推不卖**)══
    #    失败不阻断 sweep 主体,但**必须留痕** —— 静默失败的时间止损与「没有到期的」
    #    在账面上长得一模一样(铁律 43.1 最毒形态:读不到会报错,读到旧的不会)。
    try:
        swept.update(sweep_realize_deadline(conn, today))
    except Exception as e:  # noqa: BLE001
        swept["realize_deadline_error"] = f"{type(e).__name__}: {e!s:.150}"
        logger.error(
            f"realize_deadline_sweep 失败(不阻断 sweep 主体 · **本日时间止损缺位**)· "
            f"{type(e).__name__}: {e}"
        )

    # ══ ⑧ 推荐 vs 实买日对账(机械落库供 15:30 eod_log echo)══════════════════════
    #    ⚠️ 2026-08-31(DEC-209)原名 `归因缺失率 + 推荐 vs 实买对账` —— 归因缺失率那一半
    #    已随 §⑦ 一并拆除(零读方 · 详见 §⑦ 留痕)。**对账这一半留着**:它答的是
    #    「系统今天推了什么 / 实际成交了什么 / 重合几只」= 事实陈述,不是催办。
    swept.update(_recon_and_attribution_gap(conn, today))

    # ══ ⑩ 存活核(🔴 DEC-211 §1.3 / PLAN 2.8 · 0-LLM · 模块由 W2-B 提供)═══════════
    #
    # 🪦 W5j(2026-11-23):买单存活核撤单(红旗 / 方向退役 / 证伪命中 ⇒ vetoed + 撤销卡)随夜里买单退场,删在存活核本体
    #    (`plan_survival` · 第 7 组);**本段调用照留** —— 它对卖出单有作用(持仓已清 ⇒ `survival_premise_gone` 收口 ·
    #    已被成交了结 ⇒ 只报),删整段 = 卖出侧 15:25 这一轮收口没了(连库钉子
    #    `test_w5j_sell_half_pins_pg.py::test_sweep_section10_settles_sell_plan_on_cleared_holding`)。
    # 原设计:只按**三类硬事实**撤单(买入侧硬红旗 / 方向 retired / 前提消失),其余一律进庭必办 ——
    # 「资金轮出」「论点看着弱了」这种要判断的,机器一个字都不许裁(哲学 1 / 红线 8)。
    #
    # 🔴 **try-import 不是偷懒,是接缝纪律**:本段与 `src/fetch/plan_survival.py` 分属两个工单,
    #   合并顺序不确定。硬 import 会让「模块还没到」变成**整个 15:25 清扫崩掉** ——
    #   而清扫崩掉的代价是当天全部预案不复位、不到期、腿不 disarm(比少跑一次存活核重得多)。
    #   ⚠️ 缺模块必须**在回执里说出来**(`survival_skipped`),不许静默跳过:
    #     静默跳过时「今天没有该撤的单」与「今天根本没核」在账面上长得一模一样
    #     (铁律 43.1 最毒形态)。合并后模块在场,这一格自然变成 `run_plan_survival_check` 的回执。
    #
    # 🔴 **回执挂一格,不摊平**(2026-09-03 · 总控现查 W2-B 实现后改):
    #   `run_plan_survival_check` 返的是一份**自带通名键**的回执(`status` / `reason` /
    #   `started_at` …),`swept.update()` 会让它与清扫自己的返回值**互相覆盖**——
    #   而 `status` 恰好是 job 回执的通用键,覆盖它等于把整个 15:25 的成败标签改写掉。
    #   挂成 `swept['plan_survival']` 一格:两份回执各自完整,日报侧也只需读这一格。
    try:
        from src.fetch.plan_survival import run_plan_survival_check

        # 🔴 挂在自己的键下,不 `.update()` 摊平(W2-B 合并后现查):存活核回执带 `status` / `ok` /
        #   `rows` / `trade_date` 这类**通名键**,摊进 `swept` 会让读清扫返回值的人把「存活核跑过了」
        #   读成「这次清扫没问题」、把 `ok: 3`(三张单没事)读成清扫成功计数;今天没真撞键,
        #   但下一个给 swept 加 `status` 的人会静默互覆。`ops_digest` 读的是回执文件,不受影响。
        swept["plan_survival"] = run_plan_survival_check(conn, today)
    except ImportError:
        swept["survival_skipped"] = "plan_survival 模块未就位(W2-B)· 本日未做存活核"
        logger.warning(
            "plan_sweep · 段⑩ 存活核跳过:src.fetch.plan_survival 尚未就位(W2-B 提供)· "
            "**本日无 0-LLM 撤单** —— 回执已标 survival_skipped(DEC-211 §1.3)"
        )
    except Exception as e:  # noqa: BLE001 · 存活核失败不阻断清扫主体,但必须留痕
        swept["survival_error"] = f"{type(e).__name__}: {e!s:.150}"
        logger.error(
            f"plan_sweep · 段⑩ 存活核失败(不阻断清扫主体 · **本日存活核缺位**)· "
            f"{type(e).__name__}: {e}"
        )

    logger.info(f"plan_sweep · {today} · {swept}")
    return swept


# ══ DEC-203 · 时间止损(#276 ② · wire `dec198.deadline_sweep`)══════════════════
#
# 🔴 **它治的是「承诺写下来了,没有任何东西读它」** —— DEC-119 §100 那条线躺了 82 天,
#    死因不是有人反对,是**没人建兑现它的载体**。`realize_deadline` 若无人扫,
#    「兑现窗口」就退化成一个只在下注那一刻被填一次的装饰字段。
#
# 🔴 **机械层只推不卖**(红线 8 + 哲学第 1 条):`theme_ignition` 到期的**处置**与
#    其余三类的**强制重审**都是**裁决**,归段1 持仓法庭。本函数只做三件机械事:
#    ① 算出到期了没有 ② 按 basis 分流出应做的动作 ③ 写进裁决庭当晚**必须逐条消化**的
#    `event_inbox`。判据单一真相 = `analytics.realization.DEADLINE_ACTION`(改它 = 改哲学层)。
#
# ⚠️ 幂等:`event_inbox` 的 `uq_event_inbox_dedupe (trade_date, event_type, code, sector,
#    direction)` 天然按天去重 ⇒ 同一天重跑 sweep 不会重复推;**跨天会再推一次,那是对的**
#    —— 到期未处置的承诺**每天都该出现在庭前**,直到有人裁掉它。
_SQL_REALIZE_DEADLINE_DUE = """
SELECT h.code,
       d.decision_id, d.decision_date, d.realize_window_td,
       d.realize_basis, d.realize_deadline, d.target_prices,
       -- 🔴 DEC-215 §1.3 / PLAN 6.6:占比不在 SQL 里读 raw 意图列(见下方 payload 侧补派生)。
       --   ⚠️ 本处**不在 PLAN 点名的 12 处之内**,是切 6.6 时守卫扫出来的第 13 处
       --   —— 同一文件 :120 的 `_active_position_sizes` 早已按 PLAN 1.15 改派生,
       --   而这条到期事件的 payload 没跟上:庭读到的「这仓占 20.4pct」真值是 14.9pct。
       h.cost_price, h.current_price
FROM holdings h
JOIN LATERAL (
    SELECT decision_id, decision_date, realize_window_td, realize_basis,
           realize_deadline, target_prices
    FROM decisions
    WHERE domain = 'stocks' AND stock_code = h.code AND voided_at IS NULL
      AND action_type IN ('buy', 'conditional_buy')
      AND realize_deadline IS NOT NULL
      -- 🔴 做T 腿不算母单的承诺(#276④ 隔离契约):它平掉的不是这个 thesis
      AND (t_isolated IS NOT TRUE)
    ORDER BY decision_date DESC, created_at DESC LIMIT 1
) d ON TRUE
WHERE h.closed_at IS NULL AND d.realize_deadline <= %(today)s
"""


#: 🔴 basis → **裁终态之前该查什么**(DEC-214 C-4:basis 不再决定卖不卖,只决定查什么)
#: 词表与 `realization.REALIZE_BASES` 同源;缺 basis 走 `deadline_action() is None` 那条路。
_BASIS_CHECK_HINT: dict[str, str] = {
    "theme_ignition": "点火逻辑本身是否已失效(第几天 / 第几棒 / 板块梯队还在不在)",
    "earnings_window": "预告/业绩是否延期,窗口是否顺延到一个**新的**确切日期",
    "chain_leadlag": "上游 / 龙头还动不动,传导中位天数是否已被证伪",
    "capital_accumulation": "**筹码脚印**还在不在(获利盘 / 筹码宽度 / 股东户数 / 缩量箱体"
    " · 查筹码不查资金流 · DEC-212 §1.3)",
}


def sweep_realize_deadline(conn: Any, today: date_type) -> dict[str, Any]:
    """兑现承诺到期 → 按 `realize_basis` 分流写 `event_inbox`(**只推不卖**)。

    返回 `{'due_n', 'dispose_n', 'recourt_n', 'pushed_n', 'unknown_basis_n'}`。

    🔴 **DEC-214 C-4(2026-09-03 · 拍板 DEC-210 §1 C-4)**:四类一律 `settle` = **必办终态**
    (`exit` 离场 / `renew_with_new_thesis` 以新判断续期 —— DEC-289 P5:带新确认〔一致看多仍在 · 引读数〕不记失败)。
    旧的 `dispose` / `recourt` 二分退役 —— `recourt`(「可能只是慢了 ⇒ 重审不是卖」)的前提
    在 T≤10 的世界不成立:承诺 10 天内兑现而到期没兑现,「慢了」就是兑现失败。
    🔴 「浮亏 X%」**不是理由**照旧(反怯懦第③条不动)—— 必办终态要的是**二选一**,不是必须卖;
    「绝不因近期没翻倍砍仓」移到研究层(它守的是方向图论点,不是一笔 ≤10 天的下注)。
    ⚠️ **basis 仍进 `court_instruction`**:它决定裁终态时该查什么(点火逻辑 / 预告延期 /
    上游传导 / 筹码脚印),只是不再决定卖不卖。

    ⚠️ 本函数失败**不阻断 sweep 主体**(调用方 try 包)—— 但失败要留痕,不许静默:
    一个「没推成」的时间止损与「没有到期的」在账面上长得一模一样,那正是 43.1 的最毒形态。
    """
    from src.analytics.realization import DEADLINE_TERMINAL_OUTCOMES, deadline_action
    from src.db.holdings import exposure_map

    out = {"due_n": 0, "settle_n": 0, "pushed_n": 0, "unknown_basis_n": 0}
    _expo = exposure_map()  # DEC-215 §1.3 · 派生真占比一处收口(payload 里印给庭看的那个数)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_REALIZE_DEADLINE_DUE, {"today": today})
        rows = [dict(r) for r in cur.fetchall()]
    out["due_n"] = len(rows)
    for r in rows:
        basis = str(r.get("realize_basis") or "")
        action = deadline_action(basis)
        if action is None:
            # 🔴 有到期日却没有 basis ⇒ **判不出该怎么处置**,如实计数并仍然推给庭
            #    (漏推比误推严重 —— 一个到期未裁的承诺在账上看不出任何异常)
            out["unknown_basis_n"] += 1
        else:
            out["settle_n"] += 1
        overdue = (today - r["realize_deadline"]).days
        payload = {
            "reason": "realize_deadline_due",
            "decision_id": str(r["decision_id"]),
            "decision_date": str(r["decision_date"]),
            "realize_window_td": r["realize_window_td"],
            "realize_basis": basis or None,
            "realize_deadline": str(r["realize_deadline"]),
            "overdue_days": overdue,
            "deadline_action": action,
            # DEC-215 §1.3 · 派生真占比 + basis(算不出就给 None,**不回落成意图值冒充真占比**)
            "exposure_pct": (_expo.get(str(r["code"])) or {}).get("exposure_pct"),
            "exposure_basis": (_expo.get(str(r["code"])) or {}).get("basis"),
            "target_prices": r["target_prices"],
            "terminal_outcomes": list(DEADLINE_TERMINAL_OUTCOMES),
            "court_instruction": (
                (
                    "🔴 到期未兑现 = **兑现失败** ⇒ **必办终态**(DEC-214 C-4),二选一:"
                    "`exit` 离场 / `renew_with_new_thesis` 以新判断续期(🔴 DEC-289 P5:写明新确认 —— 一致看多仍在〔锁仓 / 承接 · 零失效信号 · 引 stock_consensus_daily 读数〕⇒ **不记失败**;无新确认 = 记一次失败)。 "
                    f"裁之前先查这一类该查的:{_BASIS_CHECK_HINT[basis]} "
                    "🔴 「浮亏 X%」**不是理由**(哲学 7 反怯懦③)—— 必办终态要的是二选一,"
                    "不是必须卖;「绝不因近期没翻倍砍仓」守的是方向图论点,不是这笔 ≤10 天的下注。"
                )
                if action
                else "🔴 有到期日却无兑现依据 ⇒ 先补 basis 再裁(判不出该查什么)"
            ),
        }
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO event_inbox
                    (trade_date, event_type, code, direction, payload, card_sent)
                VALUES (%(d)s, 'realize_deadline', %(code)s, %(dir)s, %(payload)s, FALSE)
                ON CONFLICT (trade_date, event_type, COALESCE(code, ''),
                             COALESCE(sector, ''), direction) DO NOTHING
                """,
                {
                    "d": today,
                    "code": str(r["code"]),
                    "dir": action or "unknown_basis",
                    "payload": Json(payload),
                },
            )
            out["pushed_n"] += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    if out["due_n"]:
        logger.warning(
            f"realize_deadline_sweep · {today} · 到期 {out['due_n']} 笔"
            f"(必办终态 {out['settle_n']} / 无依据 {out['unknown_basis_n']})"
            f" ⇒ 已推 {out['pushed_n']} 条进 event_inbox,裁决庭当晚必须逐条给终态"
        )
    return out


# ══════════════════════════════════════════════════════════════════════════
# 🔴 5.5 · 庭缺席日机械终态(DEC-214 C-4 · migration 0218)
# ══════════════════════════════════════════════════════════════════════════
#
# 病(审计 lane-L6 §3 预判):T≤10 的世界里 `sweep_realize_deadline` 会**高频**触发,
# 而裁决庭是限额周最先死的任务之一 ⇒ **到期未兑现的单在庭缺席日没有任何机械终态**
# (旧行为只推 event_inbox,推完就没人管了)⇒ 限额周会攒一堆到期无人裁的单,
# 而它们的腿**照常 armed、照常 fire**。
#
# 🔴 机器做什么、不做什么(哲学 1 的边界,写死在这里):
#   做   —— 不让一条**承诺已经到期**的腿继续 armed(到期 = 兑现失败,这是事实不是判断);
#   不做 —— 永不替用户在 `exit` / `renew_with_new_thesis` 之间选(那是终态,归庭)。
# ⇒ 状态名叫 `expired_recourt_pending` 而不是 `expired`:它明说「还欠一个人裁的终态」。


# rule:holding.protection_rolls_daily
def _held_sell_plan_sql(day_sql: str) -> str:
    """🔴 W5n 回修 R7(C11)/ 第二轮 S1(C13)· 持有期保护腿不过期的**单视角**豁免判据(SQL 片段 · 表别名 `tp`).

    卖出侧载体单(`PLAN_SELL_SIDES`)∧ 名下有一条**持有期保护腿**:below ∧ 卖出方向(`HELD_SELL_LEG_SQL`)∧
    该票当前这段持仓未了结且腿是这段持仓里武装的(`HELD_CURRENT_CYCLE_SQL`)∧ 腿还活着 —— 「活着」认两种:
      · `armed`;
      · **今天响了没成交**:`fired` ∧ `fired_at` 是今天 ∧ 尚未处置,或已被本扫描 ① 盖了 `eod_sweep:not_executed`
        (① 跑在 ② 之前,到这里「今天 fired ∧ disposed_at IS NULL」的腿已全部盖过章 ⇒ 只认 `disposed_at IS NULL`
        会让这一种永远落空;`eod_sweep:executed` / `fill:` 章 = 这一份已经卖掉,不算)。
      这条腿随后由 ④ 复位回 `armed`,16:20 `expire_stale` 照常把它顺延到下一个交易日。
    `pending_arm` 腿不豁免。15:25 三处共用:② 到期单(不判 expired / unchecked)· ④ 到期的 triggered 单(不判
    `stuck_triggered_expired`,照常复位)· ④.5 到期未裁收口。16:20 `_HELD_PROTECTION_SQL` 是同一件事的腿视角。

    `day_sql` = 「今天」的 SQL 表达式(调用方给字面量 `'YYYY-MM-DD'::date` 或具名占位 `%(today)s::date`)。
    """
    return (
        "(tp.side IN (" + ", ".join(f"'{s}'" for s in PLAN_SELL_SIDES) + ")"
        " AND EXISTS (SELECT 1 FROM trigger_ledger t WHERE t.playbook_id = tp.plan_id"
        f" AND t.trigger_type = 'below' AND {HELD_SELL_LEG_SQL} AND {HELD_NOT_ONE_WINDOW_SQL}"
        f" AND {HELD_CURRENT_CYCLE_SQL}"
        " AND (t.status = 'armed' OR (t.status = 'fired'"
        f" AND t.fired_at::date = {day_sql}"
        " AND (t.disposed_at IS NULL OR t.disposed_action = 'eod_sweep:not_executed')))))"
    )


def _day_literal(d: date_type) -> str:
    """`date` → SQL 日期字面量(`date.isoformat()` 只含数字与连字符 · 无注入面)."""
    return f"'{d.isoformat()}'::date"


_SQL_EXPIRED_RECOURT_PENDING = f"""
SELECT DISTINCT tp.plan_id
FROM trade_plans tp
JOIN decisions d ON d.decision_id = tp.source_decision_id
WHERE tp.status = ANY(%(live)s)
  AND d.domain = 'stocks' AND d.voided_at IS NULL
  AND d.action_type IN ('buy', 'conditional_buy')
  AND (d.t_isolated IS NOT TRUE)
  AND d.realize_deadline IS NOT NULL
  AND d.realize_deadline <= %(today)s
  -- 🔴 W5n 回修 R7(主会话裁定 C11 · 持有期保护腿不过期)/ S1(C13):卖出侧载体单 ∧ 名下有持有期保护腿
  --    (判据 `_held_sell_plan_sql`)⇒ 不收终态(单留着 · 保护腿留着 · 16:20 逐日顺延);「兑现到期没人裁」照旧进必办(15:25 `sweep_realize_deadline` 按持仓 + 到期日推
  --    event_inbox · 不看单的状态;09:00 兜底卡另按同一判据点名这类单 · `council_watchdog._SQL_RECOURT_PENDING`)
  AND NOT {_held_sell_plan_sql("%(today)s::date")}
"""


def sweep_expired_recourt_pending(conn: Any, today: date_type) -> dict[str, Any]:
    """15:25 · 承诺已到期而当日无人裁 ⇒ 载体单机械收成 `expired_recourt_pending`.

    幂等:只动仍在 `LIVE_STATUS` 的单;已被庭裁成别的终态的一个都不碰
    (**庭裁过的不许被机器改写** —— 那才是替人做决定)。

    🔴 W5n 回修 R7(C11):卖出侧单 ∧ 仍持仓 ∧ 名下有活的下行保护腿 ⇒ 不收(判据在 `_SQL_EXPIRED_RECOURT_PENDING`)。

    ⚠️ 本函数**不推卡**:点名归次日 09:00 `council_watchdog.run_sentinel_card_guard`。
    两件事分开是刻意的 —— 15:25 是账本动作(状态是事实),09:00 是推送职责;
    把两者绑一起就是拿账本状态当待办清单(DEC-209 §根因第一层点名的老病)。
    """
    from src.db.trade_plans import LIVE_STATUS, transition_plan

    out: dict[str, Any] = {"recourt_pending_n": 0, "recourt_pending_plans": []}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_EXPIRED_RECOURT_PENDING, {"live": list(LIVE_STATUS), "today": today})
        plan_ids = [str(r["plan_id"]) for r in cur.fetchall()]
    for pid in plan_ids:
        try:
            if transition_plan(conn, pid, to_status="expired_recourt_pending", actor="eod_sweep"):
                out["recourt_pending_n"] += 1
                out["recourt_pending_plans"].append(pid)
        except Exception as e:  # noqa: BLE001 · 单张失败不拖垮整趟 sweep,但必须留痕
            logger.error(
                f"expired_recourt_pending 迁移失败(不阻断 sweep)· plan={pid[:8]} · "
                f"{type(e).__name__}: {e!s:.150}"
            )
    if out["recourt_pending_n"]:
        logger.warning(
            f"expired_recourt_pending · {today} · {out['recourt_pending_n']} 张载体单"
            f"承诺已到期且今日无人裁 ⇒ 已机械收成终态(腿随 §④ 撤防)· "
            f"次日 09:00 兜底卡逐只点名,庭补 exit / renew_with_new_thesis 二选一"
        )
    return out


def _recon_and_attribution_gap(conn: Any, today: date_type) -> dict[str, Any]:
    """推荐 vs 实买对账(日频)+ 归因缺失率(30 日窗)· 落 intraday_analysis 供 eod_log echo

    此前对账只有 LLM 侧一行(eod_log spec 3.7 E4①:LLM 自己调 query_decisions 拼)——
    机械版落库后 spec 改「读 + echo」,拼表漂移面归零。失败不阻塞 sweep 主体。

    🔴 2026-10-04 全链演练修复项 10(`#799`):实买一侧原用 `NOT LIKE '%sell%'` 反向排除,
    reduce_30 / reduce_50 / clear / trim / hold / phantom_purge 全被当成「买」⇒ 改正向白名单 buy / conditional_buy(PG 枚举里加仓已映射为 buy · 没有 add* 值)。
    """
    out: dict[str, Any] = {}
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                  array_agg(DISTINCT stock_code) FILTER (
                    WHERE decision_class IS DISTINCT FROM 'execution'
                      AND action_type IN ('buy','conditional_buy')) AS rec_codes,
                  array_agg(DISTINCT stock_code) FILTER (
                    WHERE decision_class = 'execution' AND actually_executed
                      AND action_type IN ('buy','conditional_buy')) AS exec_codes
                FROM decisions
                WHERE domain = 'stocks' AND voided_at IS NULL
                  AND (decision_date AT TIME ZONE 'Asia/Shanghai')::date = %s
                """,
                (today,),
            )
            r = dict(cur.fetchone() or {})
        rec = set(r.get("rec_codes") or [])
        exe = set(r.get("exec_codes") or [])
        out["recon_recommended_n"] = len(rec)
        out["recon_executed_n"] = len(exe)
        out["recon_overlap_n"] = len(rec & exe)
        out["recon_executed_not_recommended"] = sorted(exe - rec)[:10]

        # ⚠️ 2026-08-31(DEC-209)· 原此处算 `attribution_gap_pct`(30 日未回填原因占比),
        #    已随 §⑦ 一并拆除:该指标**零读方**(写进 intraday_analysis 后 grep 全仓无人读),
        #    且它度量的是「未成交该不该被归因」——而未成交是常态不是异常(详 §⑦ 留痕)。
        from psycopg.types.json import Jsonb as _Jsonb

        conn.execute(
            "DELETE FROM intraday_analysis WHERE date = %s AND task_id = 'eod_sweep_recon'",
            (today,),
        )
        conn.execute(
            """
            INSERT INTO intraday_analysis
                (date, task_id, category, scope, themes, stock_codes,
                 data_layer, analysis_layer, meta_layer, confidence,
                 data_freshness, source_type)
            VALUES (%(d)s, 'eod_sweep_recon', 'summary', 'global', NULL, %(codes)s,
                    %(data)s, %(analysis)s, %(meta)s, 10, 'L1', 'local_fetch')
            """,
            {
                "d": today,
                "codes": _Jsonb(sorted(rec | exe)),
                "data": _Jsonb(
                    {
                        "recommended": sorted(rec),
                        "executed": sorted(exe),
                        "overlap": sorted(rec & exe),
                        "executed_not_recommended": sorted(exe - rec),
                    }
                ),
                "analysis": _Jsonb(
                    {
                        "summary_md": (
                            f"系统今日买侧 {len(rec)} 只 · 实买 {len(exe)} 笔 · "
                            f"重合 {len(rec & exe)}"
                        )
                    }
                ),
                "meta": _Jsonb({"version": "v7_dec209", "spec": "eod_log 3.7 机械版(对账)"}),
            },
        )
    except Exception as e:  # noqa: BLE001 · 对账副本失败不阻塞 sweep 主体
        logger.warning(f"eod_sweep_recon 落库失败 · {type(e).__name__}: {e}")
    return out


def mark_superseded_duplicate_plans(conn: Any) -> int:
    """同 (code,side,pipeline) 跨日多条 born/armed → 老单活腿打机械标记(幂等)· 返标记腿数

    「老单」= 同组内 created_at 非最新的全部;标记写进腿的 mechanical_checks
    (0093 · fired 机械核对项同载体 —— 它就是给 0-LLM 机械事实留痕用的)。
    不改 plan 状态、不改腿状态(dispose 权在庭 · 决议必达终态由庭走 court_dispose)。
    """
    # 🔴 分区必须含 account_id(08-21 复核轮 MAJOR-1):UNIQUE 真约束是
    # (trade_date, account_id, code, side, pipeline),且 DEC-150 sleeve 隔离下
    # main 与 intraday_catalyst 对同票同向**合法并存** —— 缺 account_id 会把跨账户
    # 并存误标 superseded 并让庭错误处置另一账户的真实预案。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            WITH dup AS (
                SELECT plan_id, account_id, code, side, pipeline, created_at,
                       max(created_at) OVER (PARTITION BY account_id, code, side, pipeline)
                           AS newest,
                       count(*) OVER (PARTITION BY account_id, code, side, pipeline) AS n
                FROM trade_plans WHERE status IN ('born','armed')
            )
            SELECT d.plan_id, d.code, d.side, d.pipeline,
                   (SELECT d2.plan_id FROM dup d2
                     WHERE d2.account_id=d.account_id AND d2.code=d.code
                       AND d2.side=d.side AND d2.pipeline=d.pipeline
                       AND d2.created_at=d.newest LIMIT 1) AS newer_plan
            FROM dup d WHERE d.n > 1 AND d.created_at < d.newest
            """
        )
        old_plans = [dict(r) for r in cur.fetchall()]
    marked = 0
    for p in old_plans:
        with conn.cursor(row_factory=dict_row) as cur:
            # 老单活腿(armed/pending_arm)· 已带标记的不重打(幂等)
            cur.execute(
                """
                UPDATE trigger_ledger
                SET mechanical_checks = COALESCE(mechanical_checks, '{}'::jsonb)
                    || jsonb_build_object('superseded_pending_court', jsonb_build_object(
                           'newer_plan', %(newer)s::text, 'marked_at', NOW()::text))
                WHERE playbook_id = %(pid)s AND status IN ('armed','pending_arm')
                  AND NOT (COALESCE(mechanical_checks, '{}'::jsonb) ? 'superseded_pending_court')
                RETURNING trigger_id
                """,
                {"pid": p["plan_id"], "newer": str(p["newer_plan"])},
            )
            legs = [r["trigger_id"] for r in cur.fetchall()]
        if legs:
            marked += len(legs)
            logger.warning(
                f"superseded_pending_court · {p['code']} {p['side']}({p['pipeline']})"
                f"老单 {p['plan_id']} 活腿 {legs} 已标记(新单 {p['newer_plan']} 并存)· "
                f"dispose 权在庭 —— 今晚段1 必办队列见行必 court_dispose(DEC-199 · 同标同向唯一)"
            )
        else:
            # 🔴 无活腿可标也必须留痕(2026-08-21 首晚清实测:存量两组老单的腿一条 disarmed、
            # 一条 playbook_id 失联 ⇒ 腿级标记 0 条 —— 静默 0 = 假绿)。庭的处置入口不靠本标记
            # (query_pending_rulings 读侧无状态检测按 plan 状态出行),本函数只是审计尾。
            logger.warning(
                f"superseded_pending_court · {p['code']} {p['side']} 老单 {p['plan_id']} "
                f"重复但名下无活腿可标(腿已死单还活)· 读侧 pending_rulings 照常出行交庭 dispose"
            )
    return marked


def _has_trigger_window_leg(legs: list[dict[str, Any]]) -> bool:
    return any(
        str((leg or {}).get("leg", ""))
        in ("auction", "auction_exit", "close", "tail_entry", "tail_exit")
        for leg in legs
    )


# ════════════════════ 19:10 反事实回填(playbook_outcomes 唯一写方) ════════════════════

# ⚠️ 批2 A-1(2026-08-09)· 滑点常量搬去 `src.core.exec_card` = **单一真相**:
#   执行卡的挂单限价与本处反事实基准价必须是同一个数,否则会出现
#   「台账按 +0.2% 记账、卡让你挂 +0.5%」这种没人会发现的口径分裂(同一概念两处定义)。
#   本模块保留同名别名,调用点与 SQL 参数名不动(diff 最小)。
_SLIP = SLIP_BUY  # 买入 +0.2% 滑点(design_C §4.1 · 20 笔真实成交后校准)
_SLIP_SELL = SLIP_SELL  # 卖出 −0.2%(原为 SQL 里的裸字面量 0.998 · 一并收口)


def _plan_side_group(plan_side: Any) -> str | None:
    """`trade_plans.side` → `playbook_outcomes.side`(buy / sell)· 判不出返 None.

    🔴 DEC-213 §1.1 / PLAN 4.6 · 卖出侧词表走 `pending_rulings.PLAN_SELL_SIDES` 单一真相
    (`trade_plan_tools` 也是从那里取)—— 在这里另抄一份枚举,下次加一个卖出动作
    就会出现「这边算卖、那边算买」而两边都不报错。
    判不出 ⇒ **NULL 不猜**(与 0213 迁移对 NULL 的口径一致:上线前旧行读方按旧口径归类)。
    """
    from src.db.pending_rulings import PLAN_SELL_SIDES

    s = str(plan_side or "").strip().lower()
    if not s:
        return None
    if s in PLAN_SELL_SIDES:
        return "sell"
    return "buy" if s in ("buy", "add") else None


#: ④a 换尺后三段行的补算回看(日历日):第 5 个交易日收盘最晚 D+5 落;再长的长假也盖住 · 更早的空格是终值(停牌那一格)
SECTION_TN_LOOKBACK_DAYS = 40


def backfill_section_tn(conn: Any, today: date_type) -> int:
    """④a · 三段账行(section 非空 · 基准日 ≥ `fill_facts.SCORE_RULER_SINCE`)的 t1 / t3 / t5 只经前向收益助手补(W8 第 3 组换尺).

    只补空格(已算出的格不重算)· 回看 `SECTION_TN_LOOKBACK_DAYS` 个日历日 · 助手算不出的格(没到日子 / 停牌 / 因子缺)留空,
    下一班再补(停牌那一格永远空 —— 不顺延到下一个有行的日子)· 返更新行数。
    """
    from src.db.fill_facts import SCORE_RULER_SINCE, after_returns

    lo = max(SCORE_RULER_SINCE, today - timedelta(days=SECTION_TN_LOOKBACK_DAYS))
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT outcome_id, code, basis_price, basis_date, t1_ret, t3_ret, t5_ret FROM playbook_outcomes "
            "WHERE section IS NOT NULL AND basis_price IS NOT NULL AND basis_date >= %s AND basis_date <= %s "
            "AND (t1_ret IS NULL OR t3_ret IS NULL OR t5_ret IS NULL)",
            (lo, today),
        )
        rows = [dict(r) for r in cur.fetchall()]
    n = 0
    for r in rows:
        fw = after_returns(conn, str(r["code"]), r["basis_date"], r["basis_price"])
        new = {
            k: (r[f"{k}_ret"] if r[f"{k}_ret"] is not None else fw.get(k))
            for k in ("t1", "t3", "t5")
        }
        if all(new[k] == r[f"{k}_ret"] for k in new):
            continue
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE playbook_outcomes SET t1_ret = %s, t3_ret = %s, t5_ret = %s, backfilled_at = now() "
                "WHERE outcome_id = %s",
                (new["t1"], new["t3"], new["t5"], r["outcome_id"]),
            )
            n += cur.rowcount
    return n


def run_outcomes_backfill(injected_conn: Any | None = None) -> dict[str, Any]:
    """injected_conn 仅供集成测试注入(铁律 26 同构);生产走 pool

    🔴 #771 d(2026-09-28)· 周会 §3 两份读方表(`entry_band-latest.md` / `volume_surge-latest.md`)**只在池路径写**:
    注入连接 = 测试库 ⇒ 只回填、不写文件(09-27 22:41 一次全量测试经 `_backfill_with_conn` 把生产 entry_band 表
    覆盖成了测试库内容)。写在回填**提交之后**、另开会话:读的是已提交的账;写失败只记 `*_failed`,不回滚回填。
    """
    today = today_cn()
    if injected_conn is not None:
        return _backfill_with_conn(injected_conn, today)
    with db_session() as conn:
        stats = _backfill_with_conn(conn, today)
    stats.update(write_weekly_read_slices(today))
    return stats


def _outcomes_floor(today: date_type) -> date_type:
    """结果账「近 3 日」补跑窗的起点(🔴 2026-10-09 长假普查 A11:原 `today − 3 自然日` 在节后首日盖不住 09-30 ⇒
    那天的补跑 / 晚录修正永远不会发生)· `lookback_floor`:3 自然日与 2 交易日取更早。"""
    from src.calendar.trade_calendar import lookback_floor

    return lookback_floor(today, 3)


def _backfill_with_conn(conn: Any, today: date_type) -> dict[str, Any]:
    """⚠️ 批2 C-1 钦定(2026-08-09 ·用户拍板)· 重大变更需当场拍板 · 不允许凭感觉改回

    ## ① 段的 outcome 默认值:`ELSE 'executed'` → `ELSE 'not_executed'`

    **真根因比「默认值写反了」深一层:判据是在 LLM 自由文本里 `LIKE '%not_executed%'`。**

    生产真核 @2026-08-09 17:26-17:31:
        playbook_outcomes  executed 50 / not_executed 27 / expired 8
        50 条 executed 的 basis_date **全部集中在 07-30(32)与 07-31(18)两天**
        而 13 组真成交(code,date)**没有一组落在这两天** ⇒ 50 条全是错标
        50 条的 `disposed_action` 全是 LLM 手写的中文长销账理由
            (「某股above515…追高档销账放弃」「300408 三环集团…销账」…)
            —— 里面没有 `not_executed` 这个英文串 ⇒ 落进 ELSE ⇒ 标成「已成交」
        而 08-03 起的 15 条全是机械 job 打的 `eod_sweep:not_executed` ⇒ **已自然变对**

    ⇒ 只翻默认值是**止血不是治本**:判据仍是「LIKE 自由文本」,下次 LLM 写
      「已成交,销账」照样读错(只是方向变保守)。故本次同时把判据改成:
      **只有机械 job 前缀(`eod_sweep:` / `legacy_sweep:`)才按标签解析;
        LLM 自由文本一律记 not_executed**,`executed` 只由 ③ 段「存在真成交」升级。

    ## 为什么这不影响任何价格数据

    50 条的 `basis_kind` 一直是 `fired_price_slip`(反事实价),不是 `exec_price`
    ⇒ **标签错不是数据错**,没有假成交价被灌进任何地方(R5 从 P0 降 P1 的依据成立)。
    被污染的是**自我认知**:8 周 KPI 会算出「执行率 65%」而真值 0%。
    """
    stats: dict[str, Any] = {"ledger_rows": 0, "plan_rows": 0, "tn_updated": 0, "exec_fixed": 0}
    if True:  # noqa: SIM108 · 保持原 with 块缩进(diff 最小 · 无逻辑分支)
        # ① ledger fired 已处置(not_executed)→ fired_price_slip 行
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO playbook_outcomes
                    (trigger_id, plan_id, code, leg, template_id, track, outcome,
                     basis_price, basis_kind, basis_date, source_decision_id, side)
                SELECT tl.trigger_id, tl.playbook_id, tl.code, tl.leg, tl.template_id, tl.track,
                       -- ⚠️ 批2 C-1(2026-08-09)· 默认值从 'executed' 翻成 'not_executed'。
                       -- 判据只认**机械 job 打的标签前缀**;LLM 手写的自由文本一律按保守侧
                       -- (= 没成交)记 —— 详见本函数上方的长注释。
                       CASE WHEN tl.disposed_action LIKE 'eod_sweep:%%'
                                  OR tl.disposed_action LIKE 'legacy_sweep:%%'
                             THEN CASE WHEN tl.disposed_action LIKE '%%not_executed%%'
                                       THEN 'not_executed' ELSE 'executed' END
                            ELSE 'not_executed' END,
                       CASE WHEN tl.fired_price IS NOT NULL
                            THEN round(tl.fired_price * CASE WHEN COALESCE(tl.action_on_fire,'') ~* 'sell|reduce|清|减|卖'
                                                             THEN %(slip_sell)s::numeric ELSE %(slip)s::numeric END, 4) END,
                       CASE WHEN tl.fired_price IS NOT NULL THEN 'fired_price_slip' ELSE 'none' END,
                       tl.fired_at::date, tl.source_decision_id,
                       -- 🔴 DEC-213 §1.1 / PLAN 4.6(0213 `playbook_outcomes.side`)· 腿方向。
                       --   病(lane-L2 F-05):一张表里买卖两向的 t1/t3/t5 混在同一列 ——
                       --   卖出腿的 +5 个点是「卖早了」,买入腿的 +5 个点是「买对了」,
                       --   混在一起取平均 ⇒ 周会 KPI 读不出腿型的真实赔率。
                       --   取值直接用台账的 `arm_side`(武装时就写死的事实,不从文本反推);
                       --   为空则留 NULL = 上线前旧行口径,读方按旧口径归类**不猜**。
                       --   ⚠️ tN **不在写入侧取反号** —— 那会静默改掉一个已有列的含义,
                       --     而 NULL-side 的旧行没法跟着改 ⇒ 新旧不可比。分号归读方(W4-B)。
                       tl.arm_side
                FROM trigger_ledger tl
                WHERE tl.status='fired' AND tl.disposed_at IS NOT NULL
                  AND tl.fired_at::date >= %(d3)s
                  -- 🔴 #862(2026-10-12):② 已按「单已成交而台账腿没响」给这条腿记过单行 ⇒ 不再记第二行
                  AND NOT EXISTS (SELECT 1 FROM playbook_outcomes po2
                                  WHERE po2.trigger_id IS NULL AND po2.plan_id = tl.playbook_id
                                    AND po2.leg = tl.leg)
                ON CONFLICT (trigger_id) WHERE trigger_id IS NOT NULL DO NOTHING
                """,
                {"slip": _SLIP, "slip_sell": _SLIP_SELL, "d3": _outcomes_floor(today)},
            )
            stats["ledger_rows"] = cur.rowcount

        # ② plan 终态腿(近 3 日)→ 每腿一行(expired: near_miss;vetoed: open_sim;unchecked: none)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT tp.plan_id, tp.code, tp.track, tp.status, tp.trade_date,
                       tp.source_decision_id, tp.side AS plan_side,
                       -- #862 · 单转终态那天(北京日)· 成交价在 trade_date 取不到时再按这一天找一次
                       (tp.updated_at AT TIME ZONE 'Asia/Shanghai')::date AS status_day,
                       leg.value AS leg_obj, leg.ordinality - 1 AS idx
                FROM trade_plans tp,
                     LATERAL jsonb_array_elements(tp.legs) WITH ORDINALITY AS leg(value, ordinality)
                -- 🔴 DEC-214 C-4:到期失败这一类必须进度量面,否则 C-4 的效果永远量不出来
                WHERE tp.status IN ('executed','expired','vetoed','unchecked',
                                    'expired_recourt_pending')
                  AND tp.updated_at::date >= %(d3)s
                  AND (
                      (leg.value->>'trigger_id') IS NULL  -- ledger 腿走 ①,不双记
                      -- 🔴 #862(2026-10-12):单**已成交**而它的台账腿**从没响过**(人提前 / 盘外执行)⇒ ① 结构上收不到
                      --    (① 只收 fired)· 原写法两头都不收 ⇒ 真成交在结果账里消失
                      --    (实证 XXXXXX 某股 10-09 竞价 @N · plan a404eb45 · 回踩腿 #2797 vetoed 未响 · 该腿型 DEC-338 已退役)。
                      --    响过的腿仍只走 ①(不双记);① 另有反向护栏:单行已记的腿不再记台账行。
                      OR (tp.status = 'executed'
                          AND (leg.value->>'trigger_id') ~ '^[0-9]+$'
                          AND NOT EXISTS (SELECT 1 FROM trigger_ledger tl
                                          WHERE tl.trigger_id = (leg.value->>'trigger_id')::bigint
                                            AND tl.status = 'fired'))
                  )
                """,
                {"d3": _outcomes_floor(today)},
            )
            plan_legs = [dict(r) for r in cur.fetchall()]
        for r in plan_legs:
            leg = r["leg_obj"] or {}
            outcome = {
                "executed": "executed",
                "expired": "expired",
                "vetoed": "vetoed",
                "unchecked": "unchecked",
                # 🔴 DEC-214 C-4:归到 `expired` 桶(条件没满足 · near_miss 口径一致),
                #    差别在**为什么**没满足 —— 那由 plan 的 status 自己记着,不必再造一个桶。
                "expired_recourt_pending": "expired",
            }[str(r["status"])]
            basis_price, basis_kind, near_miss, min_gap = None, "none", None, None
            basis_date = r["trade_date"]
            if outcome == "executed":
                fill, fill_day = None, None
                for day in dict.fromkeys(x for x in (r["trade_date"], r.get("status_day")) if x):
                    fill = _exec_fill_price(
                        conn,
                        str(r["code"]),
                        day,
                        side=_plan_side_group(r.get("plan_side")),
                        source_decision_id=r.get("source_decision_id"),
                    )
                    if fill is not None:
                        fill_day = day
                        break
                if fill is not None:
                    basis_price, basis_kind, basis_date = fill, "exec_price", fill_day
                elif leg.get("trigger_id") is not None:
                    stats["ledger_leg_exec_no_fill"] = stats.get("ledger_leg_exec_no_fill", 0) + 1
                    continue
                else:
                    stats["exec_no_fill"] = stats.get("exec_no_fill", 0) + 1
            elif outcome == "vetoed":
                sim = _veto_open_sim(conn, str(r["code"]), r["trade_date"], leg)
                if sim is not None:
                    basis_price, basis_kind = sim, "open_sim"
            elif outcome == "expired":
                near_miss, min_gap = _near_miss(conn, str(r["code"]), r["trade_date"], leg)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO playbook_outcomes
                        (plan_id, code, leg, template_id, track, outcome,
                         basis_price, basis_kind, basis_date, near_miss, min_gap_pct,
                         source_decision_id, side)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (plan_id, leg) WHERE trigger_id IS NULL DO NOTHING
                    """,
                    (
                        r["plan_id"],
                        r["code"],
                        str(leg.get("leg") or "?"),
                        (leg.get("mechanical_checks") or {}).get("template_id"),
                        r["track"],
                        outcome,
                        basis_price,
                        basis_kind,
                        basis_date,  # #862 · 成交日(取到真成交价时)· 否则 = 单的 trade_date(原口径)
                        near_miss,
                        min_gap,
                        r["source_decision_id"],
                        # DEC-213 §1.1 / PLAN 4.6 · plan 腿没有 `arm_side`(它不在台账里)⇒
                        # 用**单的方向**(`trade_plans.side`)归一;`PLAN_SELL_SIDES` 是卖出侧
                        # 词表的单一真相,不在这里另抄一份枚举。
                        _plan_side_group(r.get("plan_side")),
                    ),
                )
                stats["plan_rows"] += cur.rowcount

        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE playbook_outcomes po
                SET outcome='executed'
                WHERE po.outcome='not_executed' AND po.basis_date >= %(d3)s
                  -- DEC-283 D7 三段账行(section 非空)outcome 是本段语义,不参与逐腿晚录修正(写方 ③c)
                  AND po.section IS NULL
                  AND EXISTS (SELECT 1 FROM decisions d
                              WHERE d.stock_code = po.code AND d.decision_class='execution'
                                AND d.actually_executed
                                -- 🔴 2026-10-09:按**日**比(原 `decision_date = basis_date` 拿时间戳比日期,只配零点
                                --    ⇒ 这条晚录修正从没生效过 · 8 月起 3 行同日同向真成交仍记 not_executed)·
                                --    只认同方向成交(side 为空的旧行不限方向 · 与 15:25 ① 同一张动作表)
                                AND d.decision_date::date = po.basis_date
                                AND (po.side IS NULL OR d.action_type::text = ANY(
                                     CASE WHEN po.side = 'buy' THEN %(buy_acts)s::text[]
                                          ELSE %(sell_acts)s::text[] END)))
                """,
                {
                    "d3": _outcomes_floor(today),
                    "buy_acts": list(EXEC_BUY_ACTIONS),
                    "sell_acts": list(EXEC_SELL_ACTIONS),
                },
            )
            stats["exec_fixed"] = cur.rowcount

        # ③b #862 · 近 3 日 executed 行里基准还不是真成交价的(③ 刚翻的 · ② 当时没取到成交价的 · ① 机械标 executed 的)
        #     ⇒ 逐行取真成交价;取到 ⇒ 换价 + 标 exec_price + 清 tN(④ 按真价重算);取不到 ⇒ 原样(不编)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT outcome_id, code, basis_date, side, source_decision_id FROM playbook_outcomes "
                "WHERE outcome = 'executed' AND basis_date >= %(d3)s "
                "AND basis_kind IS DISTINCT FROM 'exec_price' "
                # DEC-283 D7:三段账的反事实行(`executed` = 照做可成交)不许被换成真成交价(写方 ③c)
                "AND section IS NULL",
                {"d3": _outcomes_floor(today)},
            )
            pending_fill = [dict(x) for x in cur.fetchall()]
        stats["exec_price_fixed"] = 0
        for p in pending_fill:
            fill = _exec_fill_price(
                conn,
                str(p["code"]),
                p["basis_date"],
                side=p.get("side"),
                source_decision_id=p.get("source_decision_id"),
            )
            if fill is None:
                continue
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE playbook_outcomes SET basis_price = %s, basis_kind = 'exec_price', "
                    "t1_ret = NULL, t3_ret = NULL, t5_ret = NULL WHERE outcome_id = %s",
                    (fill, p["outcome_id"]),
                )
                stats["exec_price_fixed"] += cur.rowcount

        # ③c DEC-283 D7 三段账(夜里清单照做 / 盘中指令照做 / 实际成交)· 写方 `three_section_ledger`
        #     放在 ④ 之前:窗内早几天的三段行与逐腿行同一班补 tN · savepoint 包住,失败只回滚它自己(同 ⑤⑥ 口径)
        try:
            from src.fetch.three_section_ledger import backfill_three_sections

            with conn.transaction():
                stats["three_section"] = backfill_three_sections(conn, today)
        except Exception as e:  # noqa: BLE001
            stats["three_section_failed"] = True
            logger.warning(f"outcomes_backfill · 三段账写失败 · {type(e).__name__}: {e!s:.160}")

        # ④ tN 增量回填(t1/t3/t5)
        #   🔴 W8 第 3 组换尺:三段账行(section 非空)基准日 ≥ `fill_facts.SCORE_RULER_SINCE` ⇒ 只经前向收益助手(④a · 复权比值 ·
        #      交易日历数日 · 停牌那一格空不顺延);之前的三段行与全部逐腿行(section 空)照旧下面这一句(未复权 · 这只票自己的行序 ·
        #      逐腿行要不要换由主会话定 · W8 回执)· 历史行不重算(只补空格)
        from src.db.fill_facts import SCORE_RULER_SINCE

        # 🔴 W8 回修 H3(评审 R3):④a 是每天跑、逐行 6 ~ 8 次查询的新路径,挂在卖出侧不许悄悄变的这条事务上 ⇒ 包 savepoint + 接异常:
        #    它失败只回滚它自己(三段账 tN 这一班少补 · 下一班再补),前面 ①~③c 与下面 ④ 原算式(逐腿反事实卖出腿)照样提交;
        #    修前它裸跑,抛数据库错会冒出本函数 ⇒ 整班回填(含逐腿卖出腿与三段账写入)跟着回滚。`*_failed` 置 True(registry C7 只认 is True)。
        try:
            with conn.transaction():
                stats["tn_ruler_rows"] = backfill_section_tn(conn, today)
        except Exception as e:  # noqa: BLE001
            stats["tn_ruler_failed"] = True
            logger.warning(
                f"outcomes_backfill · 三段账 tN(④a · 前向收益助手)补失败 · 只少这一段 · {type(e).__name__}: {e!s:.160}"
            )
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH cal AS (
                    SELECT po.outcome_id, po.code, po.basis_price, po.basis_date,
                           ARRAY(SELECT dq.close FROM daily_quotes dq
                                 WHERE dq.code = po.code AND dq.trade_date > po.basis_date
                                 ORDER BY dq.trade_date LIMIT 5) AS closes
                    FROM playbook_outcomes po
                    WHERE po.basis_price IS NOT NULL
                      AND (po.t1_ret IS NULL OR po.t3_ret IS NULL OR po.t5_ret IS NULL)
                      AND (po.section IS NULL OR po.basis_date < %(ruler)s)
                )
                UPDATE playbook_outcomes po SET
                    t1_ret = COALESCE(po.t1_ret,
                        CASE WHEN array_length(c.closes,1) >= 1
                             THEN round((c.closes[1]/po.basis_price - 1) * 100, 4) END),
                    t3_ret = COALESCE(po.t3_ret,
                        CASE WHEN array_length(c.closes,1) >= 3
                             THEN round((c.closes[3]/po.basis_price - 1) * 100, 4) END),
                    t5_ret = COALESCE(po.t5_ret,
                        CASE WHEN array_length(c.closes,1) >= 5
                             THEN round((c.closes[5]/po.basis_price - 1) * 100, 4) END),
                    backfilled_at = now()
                FROM cal c WHERE c.outcome_id = po.outcome_id
                """,
                {"ruler": SCORE_RULER_SINCE},
            )
            stats["tn_updated"] = cur.rowcount

        # ⑤ DEC-239 G12(2026-09-25)· 放量 T1 卡结果账 `volume_surge_daily` 的 tN 回填 —— **同一班同一算式**
        #    (basis = 首次命中现价 · daily_quotes 交易日序 close);失败只记键不打翻 ①~④
        # 🔴 2026-09-28(#770 同批)· 「不打翻 ①~④」此前只在 Python 层成立:⑤⑥ 抛的若是 DB 错,整个事务
        #    进 aborted 态,出块时 psycopg 的 commit **静默变 ROLLBACK**(测试库实测:commit 正常返回、前面的写全没了)
        #    ⇒ ①~④ 连同 playbook_outcomes 补行一起蒸发,而 stats 照报成功。⇒ ⑤⑥ 各包一层 savepoint(`conn.transaction()`),
        #    失败只回滚它自己。`*_failed` 置 **True**(registry C7 软失败只认 `is True` · DEC-117;原来写 1 = 永不告警)。
        try:
            from src.fetch.volume_surge_watch import backfill_volume_surge_tn

            with conn.transaction():
                stats["volume_surge_tn"] = backfill_volume_surge_tn(conn)
        except Exception as e:  # noqa: BLE001
            stats["volume_surge_tn_failed"] = True  # 错因进日志 · registry C7 据此推软失败卡
            logger.warning(
                f"outcomes_backfill · volume_surge_daily tN 回填失败 · {type(e).__name__}: {e!s:.120}"
            )
        # 🪦 W5j(2026-11-23):⑥ 弹性入场带 `entry_band_daily` tN 回填随 executable 买腿退场删(带只对 executable 买腿算)
    logger.info(f"outcomes_backfill · {today} · {stats}")
    return stats


# ════════════════════ 周会 §3 读方表(19:10 回填提交后 · 只在生产入口写)════════════════════


def write_weekly_read_slices(today: date_type) -> dict[str, Any]:
    """回填提交后写周会 §3 读方表 · 各开一个会话(只读)· 失败只记 `*_failed=True`(读口不是主链 · registry C7 报).

    🪦 W5j(2026-11-23):`entry_band-latest.md`(弹性入场带记分)随 executable 买腿退场停写,只剩放量 T1 那一份。
    """
    out: dict[str, Any] = {}
    writers: tuple[tuple[str, Any], ...] = (
        ("volume_surge_md", lambda c: write_volume_surge_md(c, today=today)),
    )
    for key, writer in writers:
        try:
            with db_session() as conn:
                out[key] = str(writer(conn))
        except Exception as e:  # noqa: BLE001 · 一份写不成不拖另一份
            out[f"{key}_failed"] = True
            logger.warning(
                f"outcomes_backfill · 读方表 {key} 写失败 · {type(e).__name__}: {e!s:.120}"
            )
    return out


#: 放量结果账读方表两窗(交易日)· 周会 §3 念近 7 个交易日;近 30 个交易日给趋势(与 entry_band 表两窗同型)
VOLUME_SURGE_MD_WINDOWS_TD: tuple[int, ...] = (7, 30)
#: 第 k 个最近交易日(含 today)· `trade_calendar` 只存交易日(`is_trading_day` 恒真 · 仍按列过滤,不赌写方口径)
_SQL_KTH_TRADING_DAY = """
SELECT trade_date FROM trade_calendar
WHERE trade_date <= %(d)s AND is_trading_day
ORDER BY trade_date DESC OFFSET %(off)s LIMIT 1
"""
_SQL_VOLUME_SURGE_ROWS = """
SELECT trade_date, code, box, early, chase, redflag_hard, t1_ret, t5_ret
FROM volume_surge_daily
WHERE trade_date >= %(since)s AND trade_date <= %(d)s
"""


def _window_since(conn: Any, today: date_type, k: int) -> tuple[date_type, bool]:
    """近 k 个交易日的起点 · 返 (起点, 是否交易日历口径)· 日历读不到 ⇒ 退自然日近似并如实标(不假装是交易日)."""
    try:
        # savepoint:日历查询失败不许把本会话拖进 aborted 态(下面还要读结果账)
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_KTH_TRADING_DAY, {"d": today, "off": max(0, k - 1)})
            row = cur.fetchone()
        if row and row.get("trade_date"):
            return row["trade_date"], True
    except Exception as e:  # noqa: BLE001 · 读不到日历只影响窗口口径,不阻塞读方表
        logger.warning(f"outcomes_backfill · trade_calendar 读不到 · {type(e).__name__}: {e!s:.80}")
    return today - timedelta(days=(k * 7 + 4) // 5 + 2), False


def _pct_cell(v: float | None) -> str:
    return "—" if v is None else f"{v:+.2f}%"


def _share_cell(v: float | None) -> str:
    return "—" if v is None else f"{v:.0%}"


def volume_surge_bucket_stats(rows: list[dict[str, Any]]) -> dict[str, float | int | None]:
    """一组结果账行 ⇒ 命中只数 · t1 / t5 各自的 n、中位(百分数)、>0 占比(纯函数 · 单测)· 空 ⇒ None 不填 0."""
    from statistics import median

    out: dict[str, float | int | None] = {"n": len(rows)}
    for col in ("t1_ret", "t5_ret"):
        vals = [float(r[col]) for r in rows if r.get(col) is not None]
        tag = col.split("_")[0]
        out[f"n_{tag}"] = len(vals)
        out[f"{tag}_med"] = round(float(median(vals)), 4) if vals else None
        out[f"{tag}_pos"] = round(sum(1 for v in vals if v > 0) / len(vals), 4) if vals else None
    return out


def volume_surge_buckets(rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """周会 §3 口径的分桶(纯函数 · 单测):① 箱底 / 其余 × 早盘 / 非早盘(主表 · 其余含未分桶)
    ② 🔴追高 / 🚩红旗 hard 单列(与主表重叠 · 周会要单独念)③ 四桶 × 早盘细表(`src/analytics/volume_surge.BOX_BUCKETS`)."""
    from src.analytics.volume_surge import BOX_BUCKETS

    out: list[tuple[str, dict[str, Any]]] = []
    for box_is_bottom, box_label in ((True, "箱底"), (False, "其余")):
        for early, early_label in ((True, "早盘"), (False, "非早盘")):
            sub = [
                r
                for r in rows
                if (r.get("box") == "箱底") == box_is_bottom and bool(r.get("early")) == early
            ]
            out.append((f"{box_label} · {early_label}", volume_surge_bucket_stats(sub)))
    out.append(("🔴 追高(单列)", volume_surge_bucket_stats([r for r in rows if r.get("chase")])))
    out.append(
        (
            "🚩 红旗 hard(单列)",
            volume_surge_bucket_stats([r for r in rows if r.get("redflag_hard")]),
        )
    )
    for box in (*BOX_BUCKETS, None):
        for early, early_label in ((True, "早盘"), (False, "非早盘")):
            sub = [r for r in rows if r.get("box") == box and bool(r.get("early")) == early]
            if sub:
                out.append(
                    (f"细 · {box or '未分桶'} · {early_label}", volume_surge_bucket_stats(sub))
                )
    return out


def render_volume_surge_md(
    windows: list[tuple[int, date_type, bool, list[dict[str, Any]]]], *, today: date_type
) -> str:
    """读方表正文(纯函数 · 单测)· `windows` = [(k 交易日, 起点, 是否交易日历口径, 行)]."""
    from src.fetch.volume_surge_watch import BACKTEST_ODDS_LINE

    lines = [
        f"# 放量 T1 卡结果账 · 读方表(DEC-239 G12 · 生成 {today.isoformat()} · 写方 close_trigger 19:10)",
        "",
        "> `volume_surge_daily` 一票一日一行 = **首次**命中那一刻(basis = 命中现价)· t1 / t5 按 daily_quotes 交易日序"
        "回填(19:10 与 playbook_outcomes 同一班同一算式)· 未满 1 / 5 日的行不进对应列的 n。"
        "**只念趋势与 n,不裁、不改阈值**(阈值住 `src/analytics/volume_surge.py`)。",
        f"> 卡面同一份回测基线:{BACKTEST_ODDS_LINE}",
        "",
    ]
    for k, since, by_calendar, rows in windows:
        span = f"{since.isoformat()} ~ {today.isoformat()}"
        head = (
            f"## 近 {k} 个交易日({span})"
            if by_calendar
            else f"## 近 ≈{k} 个交易日({span} · ⚠️ 交易日历读不到 ⇒ 自然日近似)"
        )
        lines += [
            head,
            "",
            "| 桶 | 命中 | n(t1) | t1 中位 | t1>0 | n(t5) | t5 中位 | t5>0 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        if not rows:
            lines.append("| (无行 · 该窗口放量卡无命中,或写方 / 回填未跑)| | | | | | | |")
            lines.append("")
            continue
        for label, s in volume_surge_buckets(rows):
            t1_med = _pct_cell(s["t1_med"]) if s["n_t1"] else ("样本积累中" if s["n"] else "—")
            t5_med = _pct_cell(s["t5_med"]) if s["n_t5"] else ("样本积累中" if s["n"] else "—")
            lines.append(
                f"| {label} | {s['n']} | {s['n_t1']} | {t1_med} | {_share_cell(s['t1_pos'])} | "
                f"{s['n_t5']} | {t5_med} | {_share_cell(s['t5_pos'])} |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def write_volume_surge_md(conn: Any, *, today: date_type, path: Any = None) -> Path:
    """写 `var/outputs/volume_surge-latest.md`(`#770` ① · 周会 §3 读口 · 与 entry_band-latest 同一路径约定)· 只报不判."""
    out_path = Path(path) if path else VOLUME_SURGE_MD_PATH
    windows: list[tuple[int, date_type, bool, list[dict[str, Any]]]] = []
    for k in VOLUME_SURGE_MD_WINDOWS_TD:
        since, by_calendar = _window_since(conn, today, k)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_VOLUME_SURGE_ROWS, {"since": since, "d": today})
            rows = [dict(r) for r in cur.fetchall()]
        windows.append((k, since, by_calendar, rows))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_volume_surge_md(windows, today=today), encoding="utf-8")
    return out_path


#: #862 · 成交价(真回报)三路 · 优先级 = ① 本单来源决策上的回报 → ② 同票同日同向任一推荐行上的回报 → ③ execution 新行
#:   成交日一律按**北京日**比(回报条目的 `executed_at` 前 10 位 / 决策时刻转北京日)—— 原写法 `decision_date = %s`
#:   拿时间戳比日期只配零点 ⇒ ①② 从没命中,恒落到第三路「当日收盘」却照标 exec_price(#862 · 生产 4 行全错价)。
#:   冲正过的回报(条目带 `voided_at` / 决策 voided)不认;价格非纯数字的条目不认(不让一行脏数据打翻整个事务)。
_SQL_EXEC_FILL = """
SELECT px FROM (
    SELECT 1 AS pri, (e->>'fill_price')::numeric AS px, COALESCE(e->>'executed_at', e->>'recorded_at') AS at
      FROM decisions d2, jsonb_array_elements(COALESCE(d2.update_log, '[]'::jsonb)) e
     WHERE %(sdid)s::uuid IS NOT NULL AND d2.decision_id = %(sdid)s::uuid AND d2.voided_at IS NULL
       AND e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL
       AND e->>'fill_price' ~ '^[0-9]+([.][0-9]+)?$'
       AND left(COALESCE(e->>'executed_at', e->>'recorded_at'), 10) = %(d)s::text
       -- 🔴 2026-10-18(周会 #960):「本单那一笔」也要同方向 —— 卖单 `source_decision_id` 常是它所属的**买入**决策
       --    (成交钩子挂出场卖单 · XXXXXX effb8b96 → 885d8770 conditional_buy)⇒ 原写法卖腿取回买入成交价 36.90
       AND (%(acts)s::text[] IS NULL OR d2.action_type::text = ANY(%(acts)s::text[]))
    UNION ALL
    SELECT 2, (e->>'fill_price')::numeric, COALESCE(e->>'executed_at', e->>'recorded_at')
      FROM decisions d2, jsonb_array_elements(COALESCE(d2.update_log, '[]'::jsonb)) e
     WHERE d2.stock_code = %(code)s AND d2.actually_executed AND d2.voided_at IS NULL
       AND e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL
       AND e->>'fill_price' ~ '^[0-9]+([.][0-9]+)?$'
       AND left(COALESCE(e->>'executed_at', e->>'recorded_at'), 10) = %(d)s::text
       AND (%(acts)s::text[] IS NULL OR d2.action_type::text = ANY(%(acts)s::text[]))
    UNION ALL
    SELECT 3, (d3.source_chain->>'price')::numeric, d3.decision_date::text
      FROM decisions d3
     WHERE d3.stock_code = %(code)s AND d3.decision_class = 'execution' AND d3.actually_executed
       AND d3.voided_at IS NULL
       AND (d3.decision_date AT TIME ZONE 'Asia/Shanghai')::date = %(d)s
       AND d3.source_chain->>'price' ~ '^[0-9]+([.][0-9]+)?$'
       AND (%(acts)s::text[] IS NULL OR d3.action_type::text = ANY(%(acts)s::text[]))
) t
WHERE px > 0
ORDER BY pri, at DESC NULLS LAST
LIMIT 1
"""


def _exec_fill_price(
    conn: Any,
    code: str,
    d: date_type,
    *,
    side: str | None = None,
    source_decision_id: Any = None,
) -> float | None:
    """当日**真成交价**(取不到返 None · 🔴 #862 起不再兜底收盘价 —— 收盘价不是成交价,标 exec_price 就是错标).

    成交价两条真实写入路径(写侧代码真核 record_decision.py):
    ① record_execution 回写推荐行:update_log 数组条目 {"audit":"dec128_execution", "fill_price", "executed_at"}
    ② record_decision(decision_class='execution')新行:价格在 source_chain->>'price'
    `side`('buy' / 'sell' / None)限定同方向回报(None = 不限 · 旧行无 side);`source_decision_id` 给了就先认本单那一笔。
    """
    acts: list[str] | None = None
    if side == "buy":
        acts = list(EXEC_BUY_ACTIONS)
    elif side == "sell":
        acts = list(EXEC_SELL_ACTIONS)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_EXEC_FILL,
            {
                "sdid": str(source_decision_id) if source_decision_id else None,
                "code": code,
                "d": d,
                "acts": acts,
            },
        )
        row = cur.fetchone()
    return float(row["px"]) if row and row["px"] is not None else None


def _veto_open_sim(conn: Any, code: str, d: date_type, leg: dict[str, Any]) -> float | None:
    """否决质量反事实(design_C §4.1):当日竞价实际满足 gap 带 → 当日开盘价;否则 None"""
    band = (leg.get("mechanical_checks") or {}).get("gap_pct")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT gap_pct, auction_price FROM auction_snapshot_daily "
            "WHERE code=%s AND trade_date=%s",
            (code, d),
        )
        snap = cur.fetchone()
    if not snap or snap["gap_pct"] is None:
        return None
    if band and not (float(band["min"]) <= float(snap["gap_pct"]) <= float(band["max"])):
        return None
    return float(snap["auction_price"]) if snap["auction_price"] is not None else None


def _near_miss(
    conn: Any, code: str, d: date_type, leg: dict[str, Any]
) -> tuple[bool | None, float | None]:
    """expired 调参信号:有效窗内价格曾进触发带 ±1%(design_C §4.1 · 无虚拟入场价)"""
    trig = leg.get("trigger_price") or leg.get("stop_price")
    if trig is None:
        return None, None
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT MIN(ABS(LEAST(dq.low, dq.high) / %(trig)s - 1)) * 100 AS min_gap,
                   bool_or(dq.low <= %(trig)s * 1.01 AND dq.high >= %(trig)s * 0.99) AS near
            FROM daily_quotes dq
            WHERE dq.code = %(code)s AND dq.trade_date BETWEEN %(d)s AND CURRENT_DATE
            """,
            {"trig": float(trig), "code": code, "d": d},
        )
        row = cur.fetchone()
    if not row:
        return None, None
    return (
        bool(row["near"]) if row["near"] is not None else None,
        round(float(row["min_gap"]), 4) if row["min_gap"] is not None else None,
    )


# ════════════════════ job 注册 ════════════════════


@scheduled_job(
    trigger="cron",
    operation="close_trigger",
    trading_day_only=True,
    hour=14,
    minute=48,
    # 🔴 P5a 评审(2026-11-11):卡三「正T 当日必平」认指令自身成交 ⇒ 与挂单扫 `desk_auto_fill`(每分钟 :00 一拍)同分钟;
    #    错开 15 秒 = 挂单扫那一拍先落、卡三后读(不把几秒后已平的正T 列成「必平」)· 15 秒而非 30 秒:给 14:50:00 硬 deadline 留余量
    second=15,
    day_of_week="mon-fri",
)
def job_close_trigger() -> dict[str, object]:
    """每交易日 14:48 · 尾盘扳机(close/tail 腿机械核对 → 卡三 · 14:50 硬 deadline)"""
    return run_close_trigger()


@scheduled_job(
    trigger="cron",
    operation="plan_eod_sweep",
    trading_day_only=True,
    hour=15,
    minute=25,
    day_of_week="mon-fri",
)
def job_plan_eod_sweep() -> dict[str, object]:
    """每交易日 15:25 · 预案清扫(先处置 fired 再 expire · unchecked 区分 · ledger 联动)"""
    return run_plan_sweep()


@scheduled_job(
    trigger="cron",
    operation="playbook_outcomes_backfill",
    trading_day_only=True,
    hour=19,
    minute=10,
    day_of_week="mon-fri",
)
def job_playbook_outcomes_backfill() -> dict[str, object]:
    """每交易日 19:10 · 反事实回填(终态行补写 + tN 增量 + executed 修正 · 幂等)"""
    return run_outcomes_backfill()


def _reminder_cash_line(rows: list[dict[str, Any]]) -> str | None:
    """14:35 汇总卡的现金核对行 · 够 / 算不出 ⇒ None(DEC-215 §1.2 · 只报不拦)。

    口径与执行卡侧同一份纯函数(`core.exec_card.render_cash_shortfall_line`)——
    **不在这里另写一套判据**。名义额 = `suggested_position_pct × 账户权益`,与卡上仓位行同源。

    ⚠️ 只统计**买入侧**腿:卖出腿是回笼现金,把它算进「要花的钱」会让这一行反向说谎。
    """
    from src.core.exec_card import render_cash_shortfall_line
    from src.db.accounts import MAIN_ACCOUNT, account_equity, get_account_cash

    try:
        buys = [r for r in rows if _reminder_is_buy(r)]
        if not buys:
            return None
        cash = get_account_cash(MAIN_ACCOUNT)
        eq = account_equity(MAIN_ACCOUNT)
        if cash is None or eq is None or float(eq) <= 0:
            return None
        total = 0.0
        for r in buys:
            # 指令按指令金额算;已有成交的余量算不出 ⇒ 不计(只报不拦的一行 · 宁可少报不虚报)
            if d := r.get("directive"):
                if d.get("amount") and not d.get("fills"):
                    total += float(d["amount"])
                continue
            p = r.get("suggested_position_pct")
            if p is not None:
                total += float(p) * float(eq)
        if total <= 0:
            return None
        # 这批**全部**未回报 ⇒ 整批算 committed、本单额为 0(不重复把某一张再算一遍)
        return render_cash_shortfall_line(
            cash_now=float(cash), committed_notional=total, this_notional=0.0
        )
    except Exception as e:  # noqa: BLE001 · 现金行失败绝不掀掉这张「最后来得及」的卡
        logger.warning(f"close_trigger · 14:35 现金核对失败(略过该行)· {type(e).__name__}: {e}")
        return None


# 14:35 未回报执行卡的取数(模块常量 · 集成测试直接执行它核「执行官已裁的腿不进提醒」)
_UNEXEC_SQL = """
    SELECT t.trigger_id, t.code, t.trigger_type, t.value, t.action_on_fire, t.fired_price,
           t.stop_price, t.suggested_position_pct, t.track, t.leg, t.fired_at
    FROM trigger_ledger t
    WHERE t.status = 'fired' AND t.tier = 'executable'
      AND t.fired_at::date = %s AND t.disposed_at IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM desk_arrival_pending a
          WHERE a.trigger_id = t.trigger_id AND a.status = 'ai_resolved'
            AND a.verdict IN ('wait', 'abandon', 'hold')
      )
      -- DEC-287 G-3:执行官下了指令、用户已在指令账里否了 ⇒ 他回应过了,不再列(略)叫他去做
      -- 🔴 #1017(2026-10-26):执行官自己撤回了那张指令(`void_reason` 前缀 desk_withdraw)同理 —— 已推「↩ 撤回」卡叫他撤单,
      --    再列成「未回报执行」= 叫他去买执行官刚撤回的票
      AND NOT EXISTS (
          SELECT 1 FROM desk_arrival_pending a2
          JOIN desk_directives dd ON dd.decision_id = a2.decision_id
          LEFT JOIN decisions wd ON wd.decision_id = dd.decision_id
          WHERE a2.trigger_id = t.trigger_id
            AND (dd.user_response = 'vetoed'
                 OR (wd.voided_at IS NOT NULL AND starts_with(COALESCE(wd.void_reason, ''), 'desk_withdraw')))
      )
    ORDER BY t.fired_at
    """

# D.12 L6:执行官**没经到价行**直接下的指令(`arrival_id` 空 · 上面 JOIN 抓不到)被用户否了 ⇒ 同票同方向的腿他已回应过
# 🔴 #1017:执行官撤回的同理(`void_reason` 前缀 desk_withdraw · 成交回报会清掉作废 ⇒ 已成交的不在这里)
_VETOED_OFF_ARRIVAL_SQL = """
    SELECT dd.code, dd.action FROM desk_directives dd
    LEFT JOIN decisions wd ON wd.decision_id = dd.decision_id
    WHERE dd.trade_date = %s AND dd.arrival_id IS NULL
      AND (dd.user_response = 'vetoed'
           OR (wd.voided_at IS NOT NULL AND starts_with(COALESCE(wd.void_reason, ''), 'desk_withdraw')))
    """


_TAIL_PASS_SQL = """
    SELECT c.code, max(p.created_at) AS created_at
    FROM desk_pass_ledger p, unnest(p.codes) AS c(code)
    WHERE p.trade_date = %s AND p.task_id <> 'line_pulse' AND p.event_ref LIKE 'tail#%%'
    GROUP BY c.code
    """

_LIVE_DIRECTIVE_SQL = """
    SELECT dd.code, dd.action, dd.created_at, dd.decision_id::text AS decision_id,
           dd.quick_check->'facts'->>'shares' AS shares,
           dd.quick_check->'facts'->>'ref_price' AS ref_price,
           dd.quick_check->'facts'->>'amount' AS amount,
           COALESCE(dv.actually_executed, false) AS self_filled,
           EXISTS (SELECT 1 FROM holdings h WHERE h.code = dd.code AND h.account_id = 'main'
                    AND h.closed_at IS NULL AND COALESCE(h.quantity_shares, 0) > 0) AS holding_live,
           (SELECT count(*) FROM decisions f WHERE f.stock_code = dd.code
             AND f.decision_class = 'execution' AND f.actually_executed IS TRUE AND f.voided_at IS NULL
             AND f.created_at >= dd.created_at
             AND f.action_type::text = ANY(CASE WHEN dd.action = ANY(%s) THEN %s::text[] ELSE %s::text[] END))
           + CASE WHEN COALESCE(dv.actually_executed, false) THEN 1 ELSE 0 END AS fills
    FROM desk_directives dd
    JOIN decisions dv ON dv.decision_id = dd.decision_id AND dv.voided_at IS NULL
    WHERE dd.trade_date = %s AND COALESCE(dd.user_response, '') <> 'vetoed' AND dd.action = ANY(%s)
    ORDER BY dd.created_at
    """


def _reminder_is_buy(r: dict[str, Any]) -> bool:
    """这一行是不是买入:指令按动作集合(`clear` / `stop_loss` 这类英文动作名 `_is_buy_side` 认不出),腿按 `action_on_fire`."""
    from src.db import trigger_ledger as tl_db
    from src.db.desk_act import _BUY_ACTIONS

    d = r.get("directive")
    if d:
        return str(d.get("action")) in _BUY_ACTIONS
    return tl_db._is_buy_side(str(r.get("action_on_fire") or ""))


def drop_cleared_sells(directives: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """纯函数(#1158):卖出侧指令在持仓已清(`holding_live` 为假)时不列 —— 没有可卖的股,「未回报」是误报.

    `holding_live` 缺(旧形态行 / 测试桩)⇒ 照列(宁可多提醒一次,不静默拿掉 · 哲学 7);买入指令不受影响。"""
    from src.db.desk_act import _BUY_ACTIONS

    return [
        d
        for d in directives
        if str(d.get("action")) in _BUY_ACTIONS or d.get("holding_live") is not False
    ]


def merge_desk_answers(
    rows: list[dict[str, Any]],
    tail_passes: list[dict[str, Any]],
    directives: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """纯函数:把执行官今天的回答并进未回报腿 ⇒ (这张卡该列的, 尾盘已判不买而不列的票).

    · 同票同方向有在途指令 ⇒ 腿不再单列,一张指令一行(腿上是早上武装时的价与止损,指令才是现在要下的)
    · 没有腿的在途指令也列(它同样是「今天最后还来得及」的单)
    · 买入腿在尾盘答「不买」之前到价 ⇒ 不列;答完之后才到价的是新事实,照列
    """
    dir_rows = [{"code": str(d.get("code")), "directive": d} for d in directives]
    dir_keys = {(r["code"], _reminder_is_buy(r)) for r in dir_rows}
    passed = {str(p.get("code")): p.get("created_at") for p in tail_passes}
    out: list[dict[str, Any]] = []
    dropped: list[str] = []
    for r in rows:
        code = str(r.get("code"))
        buy = _reminder_is_buy(r)
        if (code, buy) in dir_keys:
            continue
        at, fired = passed.get(code), r.get("fired_at")
        if buy and code in passed and (fired is None or at is None or fired <= at):
            dropped.append(code)
            continue
        out.append(r)
    return out + dir_rows, sorted(set(dropped))


def _reminder_line(r: dict[str, Any]) -> str:
    """14:35 卡的一行:执行官指令印指令的条件,腿印腿的条件."""
    side = "买入" if _reminder_is_buy(r) else "卖出"
    d = r.get("directive")
    if d:
        fills = int(d.get("fills") or 0)
        note = f" · 已回报成交 {fills} 笔,没成交完的余量才要处理" if fills else ""
        return (
            f"{side} {r['code']} · 执行官指令 {d.get('shares') or '—'} 股 · 参考价 {d.get('ref_price') or '—'} · "
            f"以指令卡为准 · 决策 {str(d.get('decision_id') or '')[:8]}{note}"
        )
    stop = r.get("stop_price")
    return (
        f"{side} {r['code']} · {r.get('leg') or r.get('trigger_type')} · "
        f"fired@{r.get('fired_price')} · 止损 {stop if stop is not None else '—'} · "
        f"轨 {r.get('track') or '?'} · #{r['trigger_id']}"
    )


def drop_vetoed_off_arrival(
    rows: list[dict[str, Any]], vetoed: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """纯函数:剔掉「同票 · 同方向」已被用户在指令账里否掉的腿(方向:腿按 `_is_buy_side` · 指令按 `desk_act._BUY_ACTIONS`)."""
    from src.db import trigger_ledger as tl_db
    from src.db.desk_act import _BUY_ACTIONS

    keys = {(str(v.get("code")), str(v.get("action")) in _BUY_ACTIONS) for v in vetoed}
    if not keys:
        return rows
    return [
        r
        for r in rows
        if (str(r.get("code")), tl_db._is_buy_side(str(r.get("action_on_fire") or ""))) not in keys
    ]


def run_unexecuted_exec_reminder() -> dict[str, object]:
    """14:35 · 今日 fired 的 executable 腿未回报执行 → 尾盘窗前汇总重推一张 urgent 卡.

    ⭐ 2026-08-19 全域收益审计 · 治「执行卡一次性推送无当日闭环」:
    近 21 天 fired 的买入侧腿(含 executable 执行卡)**100% eod_sweep:not_executed**,
    反事实 87 条未执行平均 t5 +8.77%(最高 +42.3%)。执行卡 fired 即推一张后就再无声音,
    当天错过 = 15:25 被 sweep 永久销账。本 job 在尾盘窗(14:30-15:00)前把当日仍未回报的
    执行卡汇总重推一次 —— 这是**最后一个还来得及执行的时点**。
    · 增推不是静默(红线 9 同向);汇总不截断逐条列出(v7.1 #3 合规:按信道合并,信息全保留)。
    · 0 条未执行 ⇒ 不发卡(无卡 = 好消息,不是哑火 —— 判据:今日 fired executable 数也一并返回)。
    """
    from src.feishu.alerts import _safe_send, _should_send
    from src.feishu.cards import CardPayload

    today = today_cn()
    from src.core.exec_era import auto_fill_on

    if auto_fill_on(today):
        return run_unfilled_summary(today)
    from src.db.desk_act import _BUY_ACTIONS, _SELL_ACTIONS

    sql = _UNEXEC_SQL
    buy_acts = list(_BUY_ACTIONS)
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (today,))
        rows = [dict(r) for r in cur.fetchall()]
        cur.execute(_VETOED_OFF_ARRIVAL_SQL, (today,))
        rows = drop_vetoed_off_arrival(rows, [dict(r) for r in cur.fetchall()])
        cur.execute(_TAIL_PASS_SQL, (today,))
        passes = [dict(r) for r in cur.fetchall()]
        sell_acts = list(_SELL_ACTIONS)
        cur.execute(
            _LIVE_DIRECTIVE_SQL, (buy_acts, buy_acts, sell_acts, today, buy_acts + sell_acts)
        )
        directives = drop_cleared_sells([dict(r) for r in cur.fetchall()])
    rows, passed_codes = merge_desk_answers(rows, passes, directives)
    if not rows:
        return {"status": "success", "pending_exec": 0, "tail_passed": passed_codes}

    lines = [_reminder_line(r) for r in rows]
    if passed_codes:
        lines.append(f"作战台尾盘已判不买(不再列):{' · '.join(passed_codes)}")
    # 🔴 DEC-215 §1.2 / PLAN 6.5 · 汇总侧现金可行性**事实核对**(只报不拦 · 红线 8 边界)。
    #    这张卡列的**正是**「今日已 fire 且尚未回报」的那一批 —— 它们的名义额加起来能不能
    #    被现金覆盖,是 14:35 这个时点最该看见的事实(审计 Q-A②:真风险不是敞口 103%,
    #    是先到价的单吃掉现金、最好的单没钱买)。
    #    ⚠️ 只 append 一行:**不拦、不改量、不指定卖哪只**(卖什么归段1 kill 语义)。
    if (cash_line := _reminder_cash_line(rows)) is not None:
        lines.append(cash_line)
    alert_key = f"unexec_exec_reminder:{today.isoformat()}"
    # 🔴 PLAN 1.3 / DEC-210:`delivery` 默认 'throttled' —— 只有 `_should_send` 返 False 才留在
    #    这个值上,而节流层**全程 fail-open**(读写失败一律放行),所以 False 是一句肯定断言:
    #    「同 key 一小时内已送达过」= 只可能出现在同小时手动重跑。它仍算未送达并进 soft_fail:
    #    卡的用途是「今天最后一个还来得及执行的时点」,宁可多响一次(哲学 7 · 红线 9),
    #    也不要出现「没送达而返回值是绿的」那一档。
    delivery = "throttled"
    if _should_send(alert_key):
        payload = CardPayload(
            template="H",  # 执行类(未执行重推 · DEC-200 §5.6b)
            urgency="urgent",
            title=f"⏰ 尾盘窗前 · 今日 {len(rows)} 张执行卡 / 指令还没终态",
            # 🔴 PLAN 1.3:这里**不许有空串** —— `CardPayload._check_lines_non_empty_strings`
            #    对 info_lines 的空行硬拒,而构造 payload 在 `_safe_send` 的 try 之外
            #    ⇒ ValidationError 直接把整个 job 掀掉。实测代价:自 2026-08-24 起,
            #    每个有 pending 行的交易日必崩,14 个交易日 0 张送达、0 条告警
            #    (硬崩溃当时也没有 job_fail 告警 —— 那条见 PLAN 1.9)。
            #    要分隔就用 `── 文字 ──` 那种非空分隔行(本仓既有写法),别用 ""。
            info_lines=lines
            + [
                "── 为什么现在推 ──",
                "14:30-15:00 尾盘窗是今天最后的执行时点;15:25 清扫后未执行将销账为 not_executed。",
                "执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332) · 不用回报;没成交的 → 今晚裁决庭(持仓段 A)会要求三选一终态。",
            ],
            guidance=[
                "现在是记账期 —— 真实下单在用户(哲学 1)· 本卡只是把(略)这个事实推到眼前"
            ],
            project_action_block=(
                "⏰ **未执行执行卡尾盘窗前重推**(2026-08-19 执行闭环)\n\n"
                "逐条为今日 fired 而没终态的 executable 腿与在途执行官指令。执行官的指令过快核后由机器记成交(DEC-332)· "
                "腿走 manage_trigger dispose;没成交的今晚 daily_council 持仓段 A 出三选一终态。"
            ),
            priority="urgent",
        )
        delivery = _safe_send(payload, alert_key)
    out: dict[str, object] = {
        "status": "success",
        "pending_exec": len(rows),
        "delivery": delivery,
    }
    if delivery != "sent":
        # `*_failed=True` 是 registry._detect_soft_fail 认的形态(不是自造约定);
        # 同时给 `error` 串,飞书软失败卡上能直接看到未送达的原因,不必翻日志。
        out["reminder_failed"] = True
        out["error"] = (
            f"14:35 未执行提醒未送达 · delivery={delivery} · "
            f"pending_exec={len(rows)}(尾盘窗前最后一次提醒没出去)"
        )
    return out


#: DEC-332 §5.5 · 当日挂单未成交汇总的取数(在途 = 未作废 · 未成交 · 未过期 · 未撤回)
_UNFILLED_SQL = """
    SELECT dd.decision_id::text AS decision_id, dd.code, dd.action, dd.task_id, dd.created_at,
           dd.fill_status, dd.fill_detail ->> 'reason_cn' AS why, dd.fill_detail ->> 'price_now' AS px_now,
           dd.fill_detail ->> 'at' AS checked_at,
           COALESCE(d.source_chain ->> 'quantity_shares', dd.quick_check -> 'facts' ->> 'shares') AS shares,
           COALESCE(d.source_chain ->> 'price', dd.quick_check -> 'facts' ->> 'ref_price') AS limit_px,
           s.name
      FROM desk_directives dd
      JOIN decisions d ON d.decision_id = dd.decision_id
      LEFT JOIN stocks s ON s.code = dd.code
     WHERE dd.trade_date = %s AND d.voided_at IS NULL AND d.actually_executed IS NOT TRUE
       AND COALESCE(dd.user_response, '') <> 'vetoed'
       AND (dd.fill_status IS NULL OR dd.fill_status = 'resting')
     ORDER BY dd.created_at
    """

#: 今天到价、执行官没裁(超时 / 看窗到期)的腿 —— 机器不替执行官买卖 ⇒ 也是「没成交」的一类
_UNRULED_SQL = """
    SELECT a.arrival_id, a.code, a.side, a.leg_kind, a.fired_price, a.fired_at, s.name,
           a.facts -> 'auto_sell' ->> 'note' AS auto_note,
           -- 2026-11-16 R3②:到期之后执行官答过什么(`arrival_router.late_answer` 读这几列 · 与收盘一页同一口径)
           a.status, a.verdict, a.verdict_at, a.verdict_reason, a.pushed_at, a.decision_id, a.facts
      FROM desk_arrival_pending a LEFT JOIN stocks s ON s.code = a.code
     WHERE a.trade_date = %s AND a.status = 'timeout_pushed' AND a.decision_id IS NULL
       -- 2026-11-12:卖出腿没裁 ⇒ 机器已照腿代卖(落了机器指令)⇒ 在上面挂单那一段 / 指令账里,这里不再列「未成交」
       AND (a.facts -> 'auto_sell' ->> 'did') IS NULL
       -- W5j 回修 1(2026-11-23):`side='buy'` 的到价没裁行照列 —— 可执行买腿不再到价,出现它只能是方向误判或异常,要看得见
     ORDER BY a.arrival_id
    """


def unfilled_lines(directives: list[dict[str, Any]], unruled: list[dict[str, Any]]) -> list[str]:
    """纯函数(DEC-332 §5.5):挂着的指令一行一张 · 到价没裁的腿一行一条."""
    from src.db.desk_act import _BUY_ACTIONS

    out: list[str] = []
    for d in directives:
        side = "买" if str(d.get("action")) in _BUY_ACTIONS else "卖"
        px = f" · 现价 {d['px_now']}" if d.get("px_now") else ""
        out.append(
            f"⏳ {side} {d.get('code')} {d.get('name') or ''} · {d.get('shares') or '—'} 股 · 限价 {d.get('limit_px') or '对手价'}"
            f" · 挂着:{d.get('why') or '还没核到'}{px} · 指令 {str(d.get('decision_id') or '')[:8]}"
        )
    from src.core.arrival_router import late_answer, timeout_kind, timeout_status_text

    for a in unruled:
        side = "买入腿" if a.get("side") == "buy" else "卖出腿"
        fa = a.get("fired_at")
        at = fa.astimezone(now_cn().tzinfo).strftime("%H:%M") if isinstance(fa, datetime) else "—"
        # 🔴 2026-11-16 R3②:看窗到期 ≠ 没裁 · 到期之后答过 ⇒ 念那次回答(与收盘一页 / 夜链看板同一句)
        if a.get("status") == "timeout_pushed" and (
            late_answer(a) is not None or timeout_kind(a) == "watch"
        ):
            mark = "·" if late_answer(a) is not None else "⚠️"
            out.append(
                f"{mark} {side}到价到期 {a.get('code')} {a.get('name') or ''} · {at} 到价 {a.get('fired_price')} · "
                f"到价 #{a.get('arrival_id')} · {timeout_status_text(a)}"
            )
            continue
        why = (
            f" · 未成交(机器照腿代卖没成:{a['auto_note']})"
            if a.get("auto_note")
            # W5j 回修 1:可执行买腿已退场(夜里不再武装)⇒ 买入方向到价本身就是异常(方向误判 / 存量腿漏收口)
            else " · 未成交 · ⚠️ 异常:可执行买腿已退场,买入方向不该再到价(多半是方向误判或存量腿 · 查这条腿)"
            if a.get("side") == "buy"
            else " · 未成交"
        )
        out.append(
            f"⚠️ {side}到价没裁 {a.get('code')} {a.get('name') or ''} · {at} 到价 {a.get('fired_price')} · 到价 #{a.get('arrival_id')}"
            + why
        )
    return out


def run_unfilled_summary(today: Any) -> dict[str, object]:
    """14:35 · 当日挂单未成交汇总(DEC-332 §5.5 · 取代「未回报执行卡重推」· 给执行官尾盘必答 · 推面板 · 不催用户).

    0 张挂单且 0 条到价没裁 ⇒ 不发卡(无卡 = 好消息)。挂单 15:01 收盘竞价核一次后未成交即失效(指令当日有效)。
    """
    from src.feishu.alerts import _safe_send
    from src.feishu.cards import CardPayload

    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_UNFILLED_SQL, (today,))
        directives = [dict(r) for r in cur.fetchall()]
        cur.execute(_UNRULED_SQL, (today,))
        unruled = [dict(r) for r in cur.fetchall()]  # W5j 回修 1:买入方向的也照列(出现即异常)
    if not directives and not unruled:
        return {"status": "success", "unfilled": 0, "unruled": 0}
    lines = unfilled_lines(directives, unruled)
    from src.core.arrival_router import late_answer

    # 2026-11-16 R3②:到期之后答过 / 一直没答分开数(SQL 只取到期行 · 与收盘一页同一个 `late_answer`)
    n_ans = sum(1 for a in unruled if late_answer({"status": "timeout_pushed", **a}) is not None)
    payload = CardPayload(
        template="H",
        urgency="normal",
        title=f"⏳ 当日挂单未成交汇总 · 挂单 {len(directives)} 张 · 到价到期没成交 {len(unruled)} 条"
        f"(之后答过 {n_ans} · 一直没答 {len(unruled) - n_ans} · 执行官尾盘必答)",
        info_lines=[
            *lines,
            "── 尾盘必答 ──",
            "每张挂单答一句:继续挂到收盘(15:01 按收盘竞价核一次)/ 改价改挂(record_decision supersedes)/ 撤回(withdraw_directive)",
            "到价到期一直没答的卖出腿:现在补判(走 record_decision 带 arrival_id · 指令过快核即按行情成交)",
        ],
        guidance=["这张给执行官(DEC-332 · 系统账里只有执行官裁过的指令才成交 · 不用用户回报)"],
        project_action_block="⏳ 当日挂单未成交汇总(DEC-332 §5.5)",
        priority="normal",
    )
    delivery = _safe_send(payload, f"desk_unfilled_summary:{today.isoformat()}")
    out: dict[str, object] = {
        "status": "success",
        "unfilled": len(directives),
        "unruled": len(unruled),
        "delivery": delivery,
    }
    from src.feishu.tiers import delivered_ok

    if not delivered_ok(str(delivery)):
        out["reminder_failed"] = True
        out["error"] = f"14:35 当日挂单未成交汇总未送达 · delivery={delivery}"
    return out


@scheduled_job(
    trigger="cron",
    operation="unexecuted_exec_reminder",
    trading_day_only=True,
    hour=14,
    minute=35,
    # 🔴 评审 11-11(同分钟作业依赖):挂单扫 `desk_auto_fill` 每分钟 :00 一拍会把在途指令标成交 ⇒ 汇总与它同秒跑
    #    可能把几秒后就成交的单列成「挂着」(执行官据此重下 = 重复买)⇒ 错开 30 秒,读那一拍落定之后的状态
    second=30,
    day_of_week="mon-fri",
)
def job_unexecuted_exec_reminder() -> dict[str, object]:
    """每交易日 14:35 · 直接成交期 = 当日挂单未成交汇总(DEC-332 §5.5 · 给执行官)· 之前 = 未回报执行卡尾盘窗前重推"""
    return run_unexecuted_exec_reminder()


__all__ = [
    "build_tail_facts",
    "job_close_trigger",
    "job_plan_eod_sweep",
    "job_playbook_outcomes_backfill",
    "job_unexecuted_exec_reminder",
    "run_close_trigger",
    "run_outcomes_backfill",
    "run_plan_sweep",
    "sweep_expired_recourt_pending",
    "sweep_realize_deadline",
    "run_unexecuted_exec_reminder",
]
